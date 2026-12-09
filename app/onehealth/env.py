"""E1 NIO results intake, E3 coastal observations, E4 daily Vibrio / HAB index. Pure logic; routes in app/ext_oh_env.py.

E1 reuses the existing household-water tables (water_sample, lab_result) and sync_odk.upsert_lab; no parallel table.
E4 rules are points-based and documented in docs/OH_ENV.md (constants below are the weights and thresholds).
"""
import csv
import io
import os
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from sqlalchemy.orm import Session

from . import config
from .common import raise_signal, seed_places
from .core_tables import SEVERITIES, OhSite
from .env_tables import PARAMETERS, SOURCES, OhEnvIntake, OhEnvObs, VibrioIndex

# ---- E1 constants
ECOLI_WARNING_CFU = 1.0          # BIS IS 10500:2012: E. coli / thermotolerant coliform not detectable in any 100 mL -> warning ("not fit to drink")
ECOLI_ALERT_CFU = 100.0          # WHO Guidelines for Drinking-water Quality, sanitary risk category "high" (>100 CFU/100 mL) -> alert
COLIFORM_WATCH_CFU = 1.0         # BIS IS 10500:2012: total coliform detected with no E. coli -> watch
LAB_METHOD = "nio_lab"
HOUSEHOLD_FIELDS = {"positive", "vibrio", "amr_note"}                 # lab_result columns that are also accepted as codes
HOUSEHOLD_TESTS = {"ecoli_cfu", "coliform_cfu", "vibrio_total", "v_cholerae", "v_parahaemolyticus", "v_vulnificus",
                   "esbl_ecoli"} | HOUSEHOLD_FIELDS
TEST_TO_PARAM = {"chlorophyll_a": "chlorophyll_mg_m3", "vibrio_total": "vibrio_total", "v_cholerae": "v_cholerae",
                 "v_parahaemolyticus": "v_parahaemolyticus", "v_vulnificus": "v_vulnificus", "hab_cells": "hab_cells"}
MAX_ROWS = 5000
META_COLS = {"sample_id", "bottle_code", "method", "tested_on", "test_code", "value", "oh_site_code", "site",
             "observed_at", "parameter", "source", "qc", "unit", "result"}

# ---- E3 constants: absolute plausible range per parameter (outside = rejected); suspect band flagged qc=suspect
RANGES = {"temp_c": (5, 45, 15, 36), "salinity_psu": (0, 45, 0, 40), "chlorophyll_mg_m3": (0, 500, 0, 100),
          "do_mg_l": (0, 20, 0, 14), "turbidity_ntu": (0, 2000, 0, 500), "ph": (0, 14, 5, 10),
          "vibrio_total": (0, 1e7, 0, 1e6), "v_cholerae": (0, 1e6, 0, 1e6), "v_parahaemolyticus": (0, 1e6, 0, 1e6),
          "v_vulnificus": (0, 1e6, 0, 1e6), "hab_cells": (0, 1e9, 0, 1e8)}

# ---- E4 weights and thresholds (points; documented in docs/OH_ENV.md, docs/OH_THRESHOLDS.md)
SST_POINTS = ((30.0, 30), (28.0, 25), (26.0, 15), (24.0, 5))               # (min temp C, points); no Indian standard: published Vibrio ecology, calibrate with CSIR-NIO data
SAL_BAND = (5.0, 25.0)                                                      # Vibrio-favourable salinity, PSU; no Indian standard: published Vibrio ecology, calibrate with CSIR-NIO data
SAL_POINTS_BAND, SAL_POINTS_EDGE, SAL_EDGE = 20, 10, 5.0                    # inside band / within SAL_EDGE of it
CHL_POINTS = ((20.0, 10), (10.0, 7), (5.0, 4))                              # mg/m3; no Indian standard; proposal, confirm with experts
RAIN_DAYS = 7
RAIN_POINTS = ((100.0, 10), (50.0, 6), (20.0, 3))                           # mm over RAIN_DAYS; no Indian standard; proposal, confirm with experts
DETECT_DAYS = 14
VIBRIO_TOTAL_HIGH = 100.0                                                   # CFU/mL; no Indian standard; proposal, confirm with experts
DETECT_POINTS = {"v_cholerae": 40, "v_parahaemolyticus": 25, "v_vulnificus": 25}   # E4 index weights; no Indian standard; proposal, confirm with experts
DETECT_FLOOR = {"v_cholerae": 75, "v_parahaemolyticus": 50, "v_vulnificus": 50}   # score cannot sit below this; no Indian standard; proposal, confirm with experts
VIBRIO_TOTAL_POINTS = 15
LEVEL_MIN = (("alert", 75), ("warning", 50), ("watch", 25))              # no Indian standard; proposal, confirm with experts
HAB_CHL = ((20.0, "alert"), (10.0, "warning"), (5.0, "watch"))          # no Indian standard; proposal, confirm with experts
HAB_CELLS = ((100000.0, "alert"), (10000.0, "warning"), (1000.0, "watch"))   # no Indian standard; proposal, confirm with experts
LOOKBACK_DAYS = 7                                                           # SST / salinity / chlorophyll / HAB cells
CONFIDENCE_WEIGHTS = {"sst": 0.35, "salinity": 0.25, "chlorophyll": 0.15, "rain": 0.15, "vibrio_monitoring": 0.10}
MONITOR_DAYS = 30
LEVEL_ML = {"normal": "സാധാരണ", "watch": "നിരീക്ഷണം", "warning": "മുന്നറിയിപ്പ്", "alert": "അപായം"}


# ================================================================== parsing helpers

def parse_when(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, datetime.min.time())
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


_POS = {"detected", "positive", "pos", "yes", "true", "present", "+"}
_NEG = {"not_detected", "not detected", "negative", "neg", "no", "false", "absent", "nd", "-"}


def parse_value(v) -> float | None:
    """Number, or a detection word (detected -> 1, not detected -> 0). None when it cannot be read."""
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v if v is not None else "").strip().lower()
    if s in _POS:
        return 1.0
    if s in _NEG:
        return 0.0
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _log(db: Session, channel: str, kind: str, actor: str | None, ok: int, rejected: int, errors: list) -> OhEnvIntake:
    row = OhEnvIntake(channel=channel, kind=kind, actor=(actor or "")[:60] or None, rows_ok=ok, rows_rejected=rejected,
                      errors=errors[:50])
    db.add(row)
    db.flush()
    return row


def read_csv(text: str) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        rows.append({(k or "").strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k})
    return rows


# ================================================================== E1 household results

def _tests_of(row: dict) -> list[tuple[str, object]]:
    """(test_code, value) pairs: one pair for a long row (test_code/value), one per filled column for a wide row."""
    if row.get("test_code") not in (None, ""):
        return [(str(row["test_code"]).strip().lower(), row.get("value"))]
    out = []
    for k, v in row.items():
        if v in (None, ""):
            continue
        if k == "result":
            out.append(("positive", v))
        elif k not in META_COLS:
            out.append((k, v))
    return out


def _apply(lab, code: str, value):
    """Set the lab_result column for one test. Returns an error string or None."""
    if code in ("ecoli_cfu", "coliform_cfu"):
        n = parse_value(value)
        if n is None or n < 0:
            return f"{code}: value '{value}' is not a count"
        setattr(lab, code, n)
    elif code == "vibrio_total":
        n = parse_value(value)
        if n is None or n < 0:
            return "vibrio_total: value is not a number"
        if n > 0:
            lab.vibrio = lab.vibrio if lab.vibrio not in (None, "not_detected") else "detected"
        elif lab.vibrio is None:
            lab.vibrio = "not_detected"
    elif code in ("v_cholerae", "v_parahaemolyticus", "v_vulnificus"):
        n = parse_value(value)
        if n is None:
            return f"{code}: value must be detected / not detected or a number"
        if n > 0:
            lab.vibrio = code
        elif lab.vibrio is None:
            lab.vibrio = "not_detected"
    elif code == "vibrio":
        s = str(value).strip().lower().replace(" ", "_")
        lab.vibrio = (s if s else "not_detected")[:20]
    elif code == "esbl_ecoli":
        n = parse_value(value)
        if n is None:
            return "esbl_ecoli: value must be detected / not detected"
        lab.amr_note = ("ESBL E. coli detected" if n > 0 else "ESBL E. coli not detected")
    elif code == "amr_note":
        lab.amr_note = str(value)[:200]
    elif code == "positive":
        n = parse_value(value)
        if n is None:
            return "positive: value must be positive / negative"
        lab.positive = bool(n)
    return None


def check_test(code: str) -> str | None:
    """None if the test code is accepted for a household bottle, else the rejection reason."""
    if code in HOUSEHOLD_TESTS:
        return None
    if code in config.test_codes():
        return f"test '{code}' is not a household-water test (send it with oh_site_code as a coastal observation)"
    return f"unknown test code '{code}'"


def _household_row(db: Session, row: dict, actor: str) -> str | None:
    """Write one household result row through the existing tables. Returns a rejection reason or None."""
    from ..households import resolve_bottle
    from ..models import LabResult, SampleLink, WaterSample
    from ..sync_odk import upsert_lab
    raw = str(row.get("sample_id") or row.get("bottle_code") or "").strip()
    if not raw:
        return "sample_id (bottle code) missing"
    code, kind = resolve_bottle(raw)
    if kind == "invalid":
        return f"'{raw[:20]}' is not a valid bottle code"
    tests = _tests_of(row)
    if not tests:
        return "no test results in row"
    for t, _v in tests:
        why = check_test(t)
        if why:
            return why
    method = (row.get("method") or LAB_METHOD).strip().lower()[:10]
    tested = parse_when(row.get("tested_on"))
    sample = db.get(WaterSample, code)
    if sample is None:
        if kind != "w":
            return f"sample '{code}' is not known"
        sample = WaterSample(sample_id=code, bottle_code=code, site_code=None)       # same as the NIO CSV import
        db.add(sample)
    db.flush()
    lab = db.query(LabResult).filter_by(sample_id=code, method=method).one_or_none()
    scratch = lab or LabResult(sample_id=code, method=method)
    for t, v in tests:
        why = _apply(scratch, t, v)
        if why:
            return why
    if not any(t == "positive" for t, _ in tests):
        scratch.positive = bool((scratch.ecoli_cfu or 0) > 0 or (scratch.vibrio not in (None, "not_detected")))
    vals = {c: getattr(scratch, c) for c in ("positive", "ecoli_cfu", "coliform_cfu", "vibrio", "amr_note")}
    upsert_lab(db, code, method, tested_on=tested.date() if tested else date.today(), **vals)
    db.flush()
    ecoli = vals["ecoli_cfu"]
    coliform = vals["coliform_cfu"]
    if (ecoli is None or ecoli < ECOLI_WARNING_CFU) and coliform is not None and coliform >= COLIFORM_WATCH_CFU:
        raise_signal(db, source_module="E1", dedup_key=f"coliform:{code}", pillar="environment", kind="household_coliform",
                     severity="watch",
                     title_en=f"Household drinking water total coliform detected ({coliform:g} CFU/100 mL), bottle {code}",
                     title_ml=f"വീട്ടിലെ കുടിവെള്ളത്തിൽ ടോട്ടൽ കോളിഫോം കണ്ടെത്തി ({coliform:g} CFU/100 mL), കുപ്പി {code}",
                     ward_id=_hh_ward(db, sample, code), site_code=sample.site_code, ref_table="water_sample", ref_id=code,
                     detail={"bottle": code, "coliform_cfu": coliform, "method": method})
    if ecoli is not None and ecoli >= ECOLI_WARNING_CFU:
        ward = _hh_ward(db, sample, code)
        raise_signal(db, source_module="E1", dedup_key=f"ecoli:{code}", pillar="environment", kind="household_ecoli",
                     severity="alert" if ecoli >= ECOLI_ALERT_CFU else "warning",
                     title_en=f"Household drinking water E. coli positive ({ecoli:g} CFU/100 mL), bottle {code}",
                     title_ml=f"വീട്ടിലെ കുടിവെള്ളത്തിൽ ഇ-കോളി കണ്ടെത്തി ({ecoli:g} CFU/100 mL), കുപ്പി {code}",
                     ward_id=ward, site_code=sample.site_code, ref_table="water_sample", ref_id=code,
                     detail={"bottle": code, "ecoli_cfu": ecoli, "method": method})
    return None


def _hh_ward(db: Session, sample, code: str):
    from ..models import SampleLink
    hh = sample.hh_id
    if not hh:
        ln = db.query(SampleLink.hh_id).filter(SampleLink.sample_id == code, SampleLink.hh_id.isnot(None)).first()
        hh = ln[0] if ln else None
    if not hh:
        return None
    from ..models import Household
    h = db.get(Household, hh)
    return (h.current_ward_id or h.issued_ward_id) if h else None


def _coastal_row(db: Session, row: dict, source_default: str) -> str | None:
    """A row with oh_site_code: one coastal observation (E3), test_code mapped to a parameter."""
    tests = _tests_of(row) if row.get("test_code") else None
    if row.get("parameter") not in (None, ""):
        tests = [(str(row["parameter"]).strip().lower(), row.get("value"))]
    if not tests:
        tests = [(k, v) for k, v in _tests_of(row)]
    errs = []
    for code, v in tests:
        param = code if code in PARAMETERS else TEST_TO_PARAM.get(code)
        if param is None:
            errs.append(f"unknown test code '{code}'" if code not in config.test_codes()
                        else f"test '{code}' is not a coastal parameter")
            continue
        why = put_obs(db, row.get("oh_site_code") or row.get("site"), row.get("observed_at") or row.get("tested_on"),
                      param, v, row.get("source") or source_default, row.get("qc"))
        if why:
            errs.append(why)
    return "; ".join(errs) or None


def intake_results(db: Session, rows: list[dict], channel: str, actor: str | None) -> dict:
    """Process NIO result rows (household bottles; rows with oh_site_code become coastal observations).
    Each row is accepted or rejected whole, with a reason. Writes an intake log row. Caller commits."""
    ok, errors = 0, []
    for i, row in enumerate(rows[:MAX_ROWS], 1):
        row = {str(k).strip().lower(): v for k, v in row.items()}
        try:
            with db.begin_nested():
                if row.get("oh_site_code") or row.get("site"):
                    why = _coastal_row(db, row, "nio_lab")
                else:
                    why = _household_row(db, row, actor or "")
                if why:
                    raise ValueError(why)
            ok += 1
        except ValueError as exc:
            errors.append({"row": i, "reason": str(exc)})
        except Exception as exc:                       # a bad row never stops the batch
            errors.append({"row": i, "reason": f"error: {type(exc).__name__}"})
    if len(rows) > MAX_ROWS:
        errors.append({"row": MAX_ROWS + 1, "reason": f"only the first {MAX_ROWS} rows are processed"})
    log = _log(db, channel, "results", actor, ok, len([e for e in errors if "only the first" not in e["reason"]]), errors)
    return {"ok": ok, "rejected": log.rows_rejected, "errors": errors[:50], "intake_id": log.id}


def poll_nio_api(db: Session) -> dict:
    """Pull results from the NIO results API named in partners.json (disabled by default). Never runs in tests."""
    cfg = config.nio().get("results_api") or {}
    if not cfg.get("enabled") or not cfg.get("url"):
        return {"skipped": "NIO results API is not enabled"}
    token = os.environ.get(cfg.get("token_env") or "", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        r = requests.get(cfg["url"], headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        _log(db, "api", "results", "poll", 0, 0, [{"row": 0, "reason": f"poll failed: {type(exc).__name__}"}])
        db.commit()
        return {"error": f"poll failed: {type(exc).__name__}"}
    rows = data.get("results", []) if isinstance(data, dict) else data
    out = intake_results(db, [r for r in rows if isinstance(r, dict)], "api", "poll")
    db.commit()
    return out


def process_drop_folder(db: Session) -> dict:
    """Read every *.csv in the drop directory (env var named in config), intake it, move it to done/ (or failed/)."""
    var = config.nio().get("results_drop_dir_env")
    folder = os.environ.get(var or "")
    if not folder or not Path(folder).is_dir():
        return {"skipped": "drop folder not configured", "files": 0}
    base, files, ok, rej = Path(folder), 0, 0, 0
    for f in sorted(base.glob("*.csv")):
        stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
        try:
            rows = read_csv(f.read_text(encoding="utf-8-sig"))
            res = intake_results(db, rows, "drop", f.name)
            db.commit()
            dest = base / "done"
            ok, rej = ok + res["ok"], rej + res["rejected"]
        except Exception as exc:
            db.rollback()
            _log(db, "drop", "results", f.name, 0, 0, [{"row": 0, "reason": f"unreadable file: {type(exc).__name__}"}])
            db.commit()
            dest = base / "failed"
        dest.mkdir(exist_ok=True)
        shutil.move(str(f), str(dest / f"{stamp}_{f.name}"))
        files += 1
    return {"files": files, "ok": ok, "rejected": rej}


# ================================================================== E3 coastal observations

def _site(db: Session, code: str | None) -> OhSite | None:
    code = (code or "").strip()
    if not code:
        return None
    site = db.get(OhSite, code)
    if site is None:
        seed_places(db)
        site = db.get(OhSite, code)
    return site if site and site.kind in ("coastal_station", "coastal_cell") else None


def put_obs(db: Session, site_code, observed_at, parameter, value, source, qc=None) -> str | None:
    """Upsert one observation (unique on site, time, parameter, source). Returns a rejection reason or None."""
    site = _site(db, site_code)
    if site is None:
        return f"unknown coastal site '{str(site_code or '')[:20]}'"
    if parameter not in PARAMETERS:
        return f"unknown parameter '{parameter}'"
    source = (source or "manual").strip().lower()
    if source not in SOURCES:
        return f"unknown source '{source}'"
    when = parse_when(observed_at)
    if when is None:
        return "observed_at missing or unreadable"
    num = parse_value(value)
    if num is None:
        return f"{parameter}: value '{str(value)[:20]}' is not a number"
    lo, hi, slo, shi = RANGES[parameter]
    if not lo <= num <= hi:
        return f"{parameter}: {num:g} is outside the possible range {lo:g}-{hi:g}"
    flag = "suspect" if (qc == "suspect" or not slo <= num <= shi) else "ok"
    row = db.query(OhEnvObs).filter_by(oh_site_code=site.code, observed_at=when, parameter=parameter,
                                       source=source).one_or_none()
    if row is None:
        row = OhEnvObs(oh_site_code=site.code, observed_at=when, parameter=parameter, source=source)
        db.add(row)
    row.value, row.qc = num, flag
    row.cell_code = site.code if site.kind == "coastal_cell" else site.cell_code
    db.flush()
    return None


def intake_obs(db: Session, rows: list[dict], channel: str, actor: str | None, default_source: str = "manual") -> dict:
    """Coastal observation rows: oh_site_code, observed_at, parameter, value, source, qc (or wide: one column per parameter)."""
    ok, errors = 0, []
    for i, row in enumerate(rows[:MAX_ROWS], 1):
        row = {str(k).strip().lower(): v for k, v in row.items()}
        site = row.get("oh_site_code") or row.get("site")
        when = row.get("observed_at") or row.get("date")
        if row.get("parameter") not in (None, ""):
            items = [(str(row["parameter"]).strip().lower(), row.get("value"))]
        else:
            items = [(k, v) for k, v in row.items() if k in PARAMETERS and v not in (None, "")]
        if not items:
            errors.append({"row": i, "reason": "no parameter / value in row"})
            continue
        try:
            with db.begin_nested():
                for p, v in items:
                    bad = put_obs(db, site, when, p, v, row.get("source") or default_source, row.get("qc"))
                    if bad:
                        raise ValueError(bad)
            ok += 1
        except ValueError as exc:
            errors.append({"row": i, "reason": str(exc)})
    log = _log(db, channel, "obs", actor, ok, len(errors), errors)
    return {"ok": ok, "rejected": len(errors), "errors": errors[:50], "intake_id": log.id}


def parse_satellite_csv(text: str, site_by_cell: bool = True) -> list[dict]:
    """Simple CSV export of satellite products (Copernicus / INCOIS): columns date, site (or cell), sst_c,
    chlorophyll_mg_m3. Returns obs rows for intake_obs with source=satellite."""
    out = []
    for r in read_csv(text):
        site = r.get("site") or r.get("oh_site_code") or r.get("cell")
        when = r.get("date") or r.get("observed_at")
        for col, param in (("sst_c", "temp_c"), ("temp_c", "temp_c"), ("chlorophyll_mg_m3", "chlorophyll_mg_m3"),
                           ("chl", "chlorophyll_mg_m3")):
            if r.get(col) not in (None, ""):
                out.append({"oh_site_code": site, "observed_at": when, "parameter": param, "value": r[col],
                            "source": "satellite"})
    return out


def fetch_satellite(db: Session) -> dict:
    """Stub connector: disabled unless partners.json nio.satellite_api = {enabled:true, url, token_env}. The URL must
    return the simple CSV described in parse_satellite_csv. No network in tests (mock requests.get)."""
    cfg = config.nio().get("satellite_api") or {}
    if not cfg.get("enabled") or not cfg.get("url"):
        return {"skipped": "satellite connector is not configured"}
    token = os.environ.get(cfg.get("token_env") or "", "")
    try:
        r = requests.get(cfg["url"], headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=60)
        r.raise_for_status()
        rows = parse_satellite_csv(r.text)
    except Exception as exc:
        _log(db, "api", "obs", "satellite", 0, 0, [{"row": 0, "reason": f"fetch failed: {type(exc).__name__}"}])
        db.commit()
        return {"error": f"fetch failed: {type(exc).__name__}"}
    res = intake_obs(db, rows, "api", "satellite", "satellite")
    db.commit()
    return res


# ================================================================== E4 Vibrio / HAB index

def _level(score: float) -> str:
    for name, lo in LEVEL_MIN:
        if score >= lo:
            return name
    return "normal"


def _step(value: float, table) -> int:
    for lo, pts in table:
        if value >= lo:
            return pts
    return 0


def _latest(db: Session, cell: str, param: str, day: date, days: int) -> OhEnvObs | None:
    end = datetime.combine(day + timedelta(days=1), datetime.min.time())
    return (db.query(OhEnvObs).filter(OhEnvObs.cell_code == cell, OhEnvObs.parameter == param,
                                      OhEnvObs.observed_at < end, OhEnvObs.observed_at >= end - timedelta(days=days + 1))
            .order_by(OhEnvObs.observed_at.desc(), OhEnvObs.id.desc()).first())


def _rain(db: Session, day: date) -> float | None:
    from ..models import Weather
    rows = db.query(Weather.rain_mm).filter(Weather.day > day - timedelta(days=RAIN_DAYS), Weather.day <= day,
                                            Weather.rain_mm.isnot(None)).all()
    return sum(r[0] for r in rows) if rows else None


def hab_level_of(chl: float | None, cells: float | None) -> str:
    lv = "normal"
    for val, table in ((chl, HAB_CHL), (cells, HAB_CELLS)):
        if val is None:
            continue
        for lo, name in table:
            if val >= lo:
                if SEVERITIES.index(name) > SEVERITIES.index(lv):
                    lv = name
                break
    return lv


def score_cell(db: Session, cell: str, day: date) -> dict:
    """Points-based Vibrio index for one cell and day. Missing inputs score 0 and lower the confidence."""
    drivers, score, have = [], 0.0, {}
    sst = _latest(db, cell, "temp_c", day, LOOKBACK_DAYS)
    have["sst"] = sst is not None
    if sst:
        p = _step(sst.value, SST_POINTS)
        drivers.append({"factor": "sst_c", "value": round(sst.value, 1), "points": p})
        score += p
    sal = _latest(db, cell, "salinity_psu", day, LOOKBACK_DAYS)
    have["salinity"] = sal is not None
    if sal:
        lo, hi = SAL_BAND
        p = SAL_POINTS_BAND if lo <= sal.value <= hi else (
            SAL_POINTS_EDGE if lo - SAL_EDGE <= sal.value <= hi + SAL_EDGE else 0)
        drivers.append({"factor": "salinity_psu", "value": round(sal.value, 1), "points": p})
        score += p
    chl = _latest(db, cell, "chlorophyll_mg_m3", day, LOOKBACK_DAYS)
    have["chlorophyll"] = chl is not None
    if chl:
        p = _step(chl.value, CHL_POINTS)
        drivers.append({"factor": "chlorophyll_mg_m3", "value": round(chl.value, 2), "points": p})
        score += p
    rain = _rain(db, day)
    have["rain"] = rain is not None
    if rain is not None:
        p = _step(rain, RAIN_POINTS)
        drivers.append({"factor": f"rain_{RAIN_DAYS}d_mm", "value": round(rain, 1), "points": p})
        score += p
    floor = 0
    since = datetime.combine(day + timedelta(days=1), datetime.min.time()) - timedelta(days=DETECT_DAYS)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time())
    for sp, pts in DETECT_POINTS.items():
        hit = (db.query(OhEnvObs).filter(OhEnvObs.cell_code == cell, OhEnvObs.parameter == sp, OhEnvObs.value > 0,
                                         OhEnvObs.observed_at >= since, OhEnvObs.observed_at < end)
               .order_by(OhEnvObs.observed_at.desc()).first())
        if hit:
            drivers.append({"factor": f"detected_{sp}", "value": hit.observed_at.date().isoformat(), "points": pts})
            score += pts
            floor = max(floor, DETECT_FLOOR[sp])
    vt = _latest(db, cell, "vibrio_total", day, DETECT_DAYS)
    if vt and vt.value >= VIBRIO_TOTAL_HIGH:
        drivers.append({"factor": "vibrio_total_cfu_ml", "value": round(vt.value, 1), "points": VIBRIO_TOTAL_POINTS})
        score += VIBRIO_TOTAL_POINTS
        floor = max(floor, 25)
    monitored = db.query(OhEnvObs.id).filter(
        OhEnvObs.cell_code == cell, OhEnvObs.parameter.in_(("vibrio_total", "v_cholerae", "v_parahaemolyticus", "v_vulnificus")),
        OhEnvObs.observed_at >= end - timedelta(days=MONITOR_DAYS), OhEnvObs.observed_at < end).first() is not None
    have["vibrio_monitoring"] = monitored
    if floor and score < floor:
        drivers.append({"factor": "detection_floor", "value": floor, "points": round(floor - score, 1)})
        score = float(floor)
    score = min(100.0, score)
    conf = round(sum(w for k, w in CONFIDENCE_WEIGHTS.items() if have.get(k)), 2)
    drivers.append({"factor": "confidence", "value": conf, "points": 0,
                    "missing": [k for k in CONFIDENCE_WEIGHTS if not have.get(k)]})
    cells = _latest(db, cell, "hab_cells", day, LOOKBACK_DAYS)
    return {"cell_code": cell, "day": day, "score": round(score, 1), "level": _level(score),
            "hab_level": hab_level_of(chl.value if chl else None, cells.value if cells else None),
            "drivers": drivers, "confidence": conf}


def cell_codes(db: Session) -> list[str]:
    seed_places(db)
    return [r[0] for r in db.query(OhSite.code).filter(OhSite.kind == "coastal_cell", OhSite.active.is_(True))
            .order_by(OhSite.code)]


def compute_index(db: Session, day: date | None = None) -> list[VibrioIndex]:
    """Compute and upsert the index for every coastal cell on `day`; raise E4 signals at warning or above.
    Caller commits (run_daily does)."""
    day = day or date.today()
    out = []
    for cell in cell_codes(db):
        r = score_cell(db, cell, day)
        row = db.query(VibrioIndex).filter_by(cell_code=cell, day=day).one_or_none() or VibrioIndex(cell_code=cell, day=day)
        row.score, row.level, row.hab_level, row.drivers, row.computed_at = (
            r["score"], r["level"], r["hab_level"], r["drivers"], datetime.utcnow())
        db.add(row)
        db.flush()
        out.append(row)
        site = db.get(OhSite, cell)
        name, name_ml = (site.name if site else cell), (site.name_ml if site else None)
        for kind, lvl, label, label_ml in (("vibrio_risk", row.level, "Vibrio risk", "വിബ്രിയോ അപകടസാധ്യത"),
                                           ("hab_risk", row.hab_level, "Harmful algal bloom risk", "ആൽഗ പൂക്കൽ അപകടസാധ്യത")):
            if SEVERITIES.index(lvl) >= SEVERITIES.index("warning"):
                raise_signal(db, source_module="E4", dedup_key=f"{kind}:{cell}:{day.isoformat()}", pillar="environment",
                             kind=kind, severity=lvl, oh_site_code=cell, lat=site.lat if site else None,
                             lon=site.lon if site else None,
                             title_en=f"{label} {lvl} at {name} on {day.isoformat()} (score {row.score:g}, "
                                      f"confidence {r['confidence']:.0%})",
                             title_ml=f"{name_ml or name}: {label_ml} {LEVEL_ML[lvl]} ({day.isoformat()})",
                             ref_table="oh_env_vibrio_index", ref_id=f"{cell}:{day.isoformat()}",
                             detail={"score": row.score, "level": row.level, "hab_level": row.hab_level,
                                     "confidence": r["confidence"], "drivers": row.drivers})
    return out


def run_daily(db: Session, day: date | None = None) -> dict:
    """Scheduled job entry point: drop-folder intake, then today's index."""
    drop = process_drop_folder(db)
    rows = compute_index(db, day)
    db.commit()
    return {"day": (day or date.today()).isoformat(), "cells": len(rows), "drop": drop,
            "warning_or_above": [r.cell_code for r in rows if SEVERITIES.index(r.level) >= 2]}
