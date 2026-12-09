"""X6 One Health AMR: constants, row validation, intake, indicators (pure functions) and signal rules.

Indicator definition used here (modest reading of the WHO Tricycle approach, to be checked against the current
protocol before publication): the main indicator is the proportion of E. coli that are ESBL-producing, in people,
poultry and water. Isolate rows give a proportion with a Wilson 95% CI; where a lab also reports counts (ESBL E. coli
and total E. coli per 100 mL or per g) the count-based proportion and concentration are shown beside it.
"""
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from .amr_tables import OhAmrIsolate, OhAmrSample, OhAmrUse
from .common import SUPPRESS_BELOW, raise_signal
from .core_tables import AnimalHolding, OhFacility, OhSite

SECTORS = ("human", "animal", "environment")
USE_SECTORS = ("human", "animal", "aquaculture")
SECTOR_LABEL = {"human": "human", "animal": "poultry", "environment": "water"}
MATRICES = {
    "human": ("bloodstream", "faecal_carriage_pregnant", "faecal_carriage_community"),
    "animal": ("poultry_caeca",),
    "environment": ("water_household", "water_canal_wastewater", "water_river_backwater"),
}
ESBL_METHODS = ("chromogenic_agar", "double_disk", "combination_disk", "etest", "pcr", "other")
COUNT_UNITS = ("per_100ml", "per_g")
USE_SOURCES = ("survey", "pharmacy", "vet", "farm")
UNIT_KINDS = ("household", "farm", "facility", "ward", "other")
SIR = ("S", "I", "R")
ECOLI = "Escherichia coli"

# WHO AWaRe group (2023 list, as understood; fosfomycin is Access orally but Reserve intravenously, shown as Reserve).
# code: (name, AWaRe)
ANTIBIOTICS = {
    "ampicillin": ("Ampicillin", "Access"),
    "cefotaxime": ("Cefotaxime", "Watch"),
    "ceftazidime": ("Ceftazidime", "Watch"),
    "cefepime": ("Cefepime", "Watch"),
    "ciprofloxacin": ("Ciprofloxacin", "Watch"),
    "gentamicin": ("Gentamicin", "Access"),
    "amikacin": ("Amikacin", "Access"),
    "meropenem": ("Meropenem", "Watch"),
    "imipenem": ("Imipenem", "Watch"),
    "ertapenem": ("Ertapenem", "Watch"),
    "colistin": ("Colistin", "Reserve"),
    "tigecycline": ("Tigecycline", "Reserve"),
    "nitrofurantoin": ("Nitrofurantoin", "Access"),
    "fosfomycin": ("Fosfomycin", "Reserve"),
    "trimethoprim_sulfamethoxazole": ("Trimethoprim-sulfamethoxazole", "Access"),
    "tetracycline": ("Tetracycline", "Access"),
    "chloramphenicol": ("Chloramphenicol", "Access"),
    "azithromycin": ("Azithromycin", "Watch"),
    "piperacillin_tazobactam": ("Piperacillin-tazobactam", "Watch"),
}
USE_EXTRA = {   # further drugs seen in use surveys (not on the AST panel)
    "amoxicillin": ("Amoxicillin", "Access"), "amoxicillin_clavulanate": ("Amoxicillin-clavulanate", "Access"),
    "penicillin": ("Penicillin", "Access"), "cloxacillin": ("Cloxacillin", "Access"),
    "doxycycline": ("Doxycycline", "Access"), "metronidazole": ("Metronidazole", "Access"),
    "cefalexin": ("Cefalexin", "Access"), "ceftriaxone": ("Ceftriaxone", "Watch"),
    "cefixime": ("Cefixime", "Watch"), "levofloxacin": ("Levofloxacin", "Watch"),
    "norfloxacin": ("Norfloxacin", "Watch"), "enrofloxacin": ("Enrofloxacin", "Watch"),
    "erythromycin": ("Erythromycin", "Watch"), "linezolid": ("Linezolid", "Reserve"),
}
USE_ANTIBIOTICS = {**USE_EXTRA, **ANTIBIOTICS}
CARBAPENEMS = ("meropenem", "imipenem", "ertapenem")   # S/I/R by CLSI breakpoints, as used by the ICMR AMR Surveillance Network; AWaRe groups per WHO 2023
CODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
GENE_RE = re.compile(r"^[A-Za-z0-9._()/-]{1,40}$")


# ---------------------------------------------------------------- small pure helpers
def norm_code(s) -> str:
    return re.sub(r"[\s/\-]+", "_", str(s or "").strip().lower())


def parse_bool(v):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "y", "t", "pos", "positive"):
        return True
    if s in ("0", "false", "no", "n", "f", "neg", "negative"):
        return False
    raise ValueError(f"not a yes/no value: {v!r}")


def parse_num(v, name, minimum=0.0):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} is not a number: {v!r}")
    if x < minimum or math.isnan(x) or math.isinf(x):
        raise ValueError(f"{name} must be >= {minimum:g}")
    return x


def parse_date(v, name):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"{name} must be YYYY-MM-DD")


def quarter_of(d: date) -> str:
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def quarter_start(q: str) -> date:
    y, n = q.split("-Q")
    return date(int(y), (int(n) - 1) * 3 + 1, 1)


def prev_quarter(q: str) -> str:
    y, n = q.split("-Q")
    y, n = int(y), int(n)
    return f"{y}-Q{n - 1}" if n > 1 else f"{y - 1}-Q4"


def wilson(x: int, n: int, z: float = 1.96):
    """Wilson score interval for x of n, as percentages (low, high); None when n = 0."""
    if not n:
        return None
    p = x / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1)


def prop_block(x: int, n: int, pii: bool) -> dict:
    """{n, x, pct, ci_low, ci_high, suppressed}. For roles without names, n or x of 1-4 is hidden entirely."""
    hide = (not pii) and (0 < n < SUPPRESS_BELOW or 0 < x < SUPPRESS_BELOW)
    if hide:
        return {"n": None, "x": None, "pct": None, "ci_low": None, "ci_high": None, "suppressed": True}
    ci = wilson(x, n)
    return {"n": n, "x": x, "pct": round(100 * x / n, 1) if n else None,
            "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None, "suppressed": False}


def sir_of(entry) -> str | None:
    if isinstance(entry, dict):
        return entry.get("sir")
    return entry


def resistant_codes(ast: dict) -> frozenset:
    return frozenset(c for c, e in (ast or {}).items() if sir_of(e) == "R")


def derive_flags(ast: dict, explicit_carb=None, explicit_col=None):
    carb = bool(explicit_carb) or any(sir_of((ast or {}).get(c)) == "R" for c in CARBAPENEMS)
    col = bool(explicit_col) or sir_of((ast or {}).get("colistin")) == "R"
    return carb, col


# ---------------------------------------------------------------- row validation (no DB)
def parse_ast(raw) -> dict:
    """{code: 'R'} or {code: {sir, mic, zone}} (CSV: ast_<code>, mic_<code>, zone_<code>) -> {code: {sir, mic, zone}}.
    Raises ValueError listing every unknown antibiotic code or bad S/I/R value."""
    out, errs = {}, []
    for k, v in (raw or {}).items():
        code = norm_code(k)
        if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, dict) and not any(
                x not in (None, "") for x in v.values())):
            continue
        if code not in ANTIBIOTICS:
            errs.append(f"unknown antibiotic code '{k}'")
            continue
        e = v if isinstance(v, dict) else {"sir": v}
        sir = str(e.get("sir") or "").strip().upper()
        if sir not in SIR:
            errs.append(f"{code}: result must be S, I or R (got '{e.get('sir')}')")
            continue
        try:
            out[code] = {"sir": sir, "mic": parse_num(e.get("mic"), f"{code} mic", 0.0),
                         "zone": parse_num(e.get("zone"), f"{code} zone", 0.0)}
        except ValueError as ex:
            errs.append(str(ex))
    if errs:
        raise ValueError("; ".join(errs))
    return out


def parse_genes(v) -> list:
    if v in (None, ""):
        return []
    items = v if isinstance(v, (list, tuple)) else re.split(r"[;,|\s]+", str(v))
    out = [str(g).strip() for g in items if str(g).strip()]
    bad = [g for g in out if not GENE_RE.match(g)]
    if bad:
        raise ValueError(f"bad gene name: {bad[0]!r}")
    return out


def validate_isolate(raw: dict, sector: str) -> tuple[dict | None, list]:
    errs, d = [], {}
    try:
        d["isolate_no"] = int(raw.get("isolate_no") or 1)
        if d["isolate_no"] < 1:
            raise ValueError
    except (TypeError, ValueError):
        errs.append("isolate_no must be a whole number >= 1")
    d["organism"] = (str(raw.get("organism") or "").strip() or ECOLI)[:60]
    for key, fn in (("esbl", lambda v: parse_bool(v)), ("tested_on", lambda v: parse_date(v, "tested_on")),
                    ("esbl_count", lambda v: parse_num(v, "esbl_count")),
                    ("total_ecoli_count", lambda v: parse_num(v, "total_ecoli_count")),
                    ("genes", parse_genes), ("carb", lambda v: parse_bool(v)), ("col", lambda v: parse_bool(v))):
        src = {"carb": "carbapenem_resistant", "col": "colistin_resistant"}.get(key, key)
        try:
            d[key] = fn(raw.get(src))
        except ValueError as ex:
            errs.append(str(ex))
    m = (str(raw.get("esbl_method") or "").strip().lower()) or None
    if m and m not in ESBL_METHODS:
        errs.append(f"esbl_method must be one of {', '.join(ESBL_METHODS)}")
    d["esbl_method"] = m
    unit = (str(raw.get("count_unit") or "").strip().lower()) or None
    if unit and unit not in COUNT_UNITS:
        errs.append("count_unit must be per_100ml or per_g")
    d["count_unit"] = unit
    if d.get("esbl_count") is not None or d.get("total_ecoli_count") is not None:
        if unit is None:
            d["count_unit"] = "per_100ml" if sector == "environment" else "per_g"
        if d.get("esbl_count") is not None and d.get("total_ecoli_count") is not None \
                and d["esbl_count"] > d["total_ecoli_count"]:
            errs.append("esbl_count cannot exceed total_ecoli_count")
    ast_raw = raw.get("ast") or {}
    if not isinstance(ast_raw, dict):
        errs.append("ast must be an object of antibiotic -> S/I/R")
        ast_raw = {}
    try:
        d["ast"] = parse_ast(ast_raw)
    except ValueError as ex:
        errs.append(str(ex))
    if errs:
        return None, errs
    if d["esbl"] is None and d.get("esbl_count") is not None:        # quantitative result: ESBL E. coli detected or not
        d["esbl"] = d["esbl_count"] > 0
    d["carbapenem_resistant"], d["colistin_resistant"] = derive_flags(d["ast"], d.pop("carb"), d.pop("col"))
    return d, []


def parse_period(s) -> tuple[str, date]:
    s = str(s or "").strip().upper()
    if re.fullmatch(r"\d{4}", s):
        return s, date(int(s), 1, 1)
    m = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", s)
    if m:
        return s, date(int(m[1]), int(m[2]), 1)
    m = re.fullmatch(r"(\d{4})-Q([1-4])", s)
    if m:
        return s, quarter_start(s)
    raise ValueError("period must be YYYY, YYYY-MM or YYYY-Qn")


def validate_use(raw: dict) -> tuple[dict | None, list]:
    errs, d = [], {}
    d["sector"] = str(raw.get("sector") or "").strip().lower()
    if d["sector"] not in USE_SECTORS:
        errs.append("sector must be human, animal or aquaculture")
    d["unit_kind"] = str(raw.get("unit_kind") or "other").strip().lower()
    if d["unit_kind"] not in UNIT_KINDS:
        errs.append(f"unit_kind must be one of {', '.join(UNIT_KINDS)}")
    d["unit_ref"] = str(raw.get("unit_ref") or "").strip()[:40]
    if not d["unit_ref"]:
        errs.append("unit_ref is required (household code, farm or facility code)")
    try:
        d["period"], d["period_start"] = parse_period(raw.get("period"))
    except ValueError as ex:
        errs.append(str(ex))
    code = norm_code(raw.get("antibiotic"))
    if code not in USE_ANTIBIOTICS:
        errs.append(f"unknown antibiotic code '{raw.get('antibiotic')}'")
    else:
        d["antibiotic"], d["aware"] = code, USE_ANTIBIOTICS[code][1]
    d["source"] = str(raw.get("source") or "").strip().lower()
    if d["source"] not in USE_SOURCES:
        errs.append(f"source must be one of {', '.join(USE_SOURCES)}")
    try:
        d["quantity"] = parse_num(raw.get("quantity"), "quantity")
        d["used"] = parse_bool(raw.get("used"))
        d["ward_id"] = int(raw["ward_id"]) if raw.get("ward_id") not in (None, "") else None
    except (ValueError, TypeError) as ex:
        errs.append(str(ex))
    d["quantity_unit"] = (str(raw.get("quantity_unit") or "").strip().lower()[:12]) or None
    if not errs and d["quantity"] is None and d["used"] is None:
        errs.append("give either quantity or used (yes/no)")
    if not errs and d["used"] is None:
        d["used"] = d["quantity"] > 0
    return (None, errs) if errs else (d, [])


# ---------------------------------------------------------------- intake (DB)
def allowed_sectors(role: str, kind: str = "isolate") -> set:
    full = set(SECTORS) if kind != "use" else set(USE_SECTORS)
    if role in ("admin", "lab", "scientist"):
        return full
    if role == "vet":
        return {"animal", "aquaculture"} & full
    if role in ("mo", "doctor"):
        return {"human"}
    return set()


def _resolve_ward(db: Session, d: dict):
    if d.get("ward_id"):
        return d["ward_id"]
    if d.get("hh_id"):
        from ..models import Household
        h = db.get(Household, d["hh_id"])
        if h is not None and (h.current_ward_id or h.issued_ward_id):
            return h.current_ward_id or h.issued_ward_id
    if d.get("oh_site_code"):
        s = db.get(OhSite, d["oh_site_code"])
        if s is not None and s.ward_id:
            return s.ward_id
    if d.get("facility_code"):
        f = db.get(OhFacility, d["facility_code"])
        if f is not None and f.ward_id:
            return f.ward_id
    return None


def _validate_sample(db: Session, raw: dict, role: str):
    errs, d = [], {}
    code = str(raw.get("sample_code") or "").strip()
    if not CODE_RE.match(code):
        errs.append("sample_code is required (letters, digits, . _ -, up to 32)")
    d["sample_code"] = code
    sector = str(raw.get("sector") or "").strip().lower()
    matrix = norm_code(raw.get("matrix"))
    if sector not in SECTORS:
        errs.append("sector must be human, animal or environment")
    elif matrix not in MATRICES[sector]:
        errs.append(f"matrix for {sector} must be one of {', '.join(MATRICES[sector])}")
    elif sector not in allowed_sectors(role):
        errs.append(f"role '{role}' is not permitted to submit {sector} samples")
        d["_role_denied"] = True
    d["sector"], d["matrix"] = sector, matrix
    try:
        d["collected_on"] = parse_date(raw.get("collected_on"), "collected_on")
    except ValueError as ex:
        errs.append(str(ex))
    try:
        d["ward_id"] = int(raw["ward_id"]) if raw.get("ward_id") not in (None, "") else None
    except (TypeError, ValueError):
        errs.append("ward_id must be a number")
    for k, n in (("bottle_code", 12), ("oh_site_code", 16), ("facility_code", 16), ("hh_id", 16), ("site_code", 8),
                 ("lab", 40)):
        v = str(raw.get(k) or "").strip()
        d[k] = v[:n] or None
    if d["bottle_code"]:
        from ..models import WaterSample
        if db.query(WaterSample.sample_id).filter(WaterSample.bottle_code == d["bottle_code"]).first() is None:
            errs.append(f"unknown bottle_code '{d['bottle_code']}'")
    if d["oh_site_code"] and db.get(OhSite, d["oh_site_code"]) is None:
        errs.append(f"unknown oh_site_code '{d['oh_site_code']}'")
    if d["facility_code"] and db.get(OhFacility, d["facility_code"]) is None:
        errs.append(f"unknown facility_code '{d['facility_code']}'")
    if d["hh_id"]:
        from ..models import Household
        if db.get(Household, d["hh_id"]) is None:
            errs.append(f"unknown hh_id '{d['hh_id']}'")
    return (None, errs) if errs else (d, [])


def ingest(db: Session, role: str, username: str, samples=(), isolates=(), use=()) -> dict:
    """Validate every row, save the good ones, return per-row reasons for the rest. Caller commits."""
    out = {"saved": {"samples": 0, "isolates": 0, "use": 0}, "rejected": [], "role_denied": 0}

    def reject(kind, i, key, reasons, denied=False):
        out["rejected"].append({"kind": kind, "row": i, "key": key, "reasons": reasons})
        out["role_denied"] += 1 if denied else 0

    for i, raw in enumerate(samples, 1):
        d, errs = _validate_sample(db, raw or {}, role)
        if errs:
            reject("sample", i, (raw or {}).get("sample_code"), errs, any("not permitted" in e for e in errs))
            continue
        d["ward_id"] = _resolve_ward(db, d)
        row = db.query(OhAmrSample).filter_by(sample_code=d["sample_code"]).first()
        if row is not None and row.sector not in allowed_sectors(role):
            reject("sample", i, d["sample_code"], [f"role '{role}' is not permitted to change {row.sector} samples"], True)
            continue
        if row is None:
            row = OhAmrSample(sample_code=d["sample_code"], submitted_by=username)
            db.add(row)
        for k, v in d.items():
            if not k.startswith("_"):
                setattr(row, k, v)
        db.flush()
        out["saved"]["samples"] += 1
    for i, raw in enumerate(isolates, 1):
        raw = raw or {}
        sc = str(raw.get("sample_code") or "").strip()
        s = db.query(OhAmrSample).filter_by(sample_code=sc).first() if sc else None
        if s is None:
            reject("isolate", i, sc or None, ["sample_code not found: send the sample row first"])
            continue
        if s.sector not in allowed_sectors(role):
            reject("isolate", i, sc, [f"role '{role}' is not permitted to submit {s.sector} isolates"], True)
            continue
        d, errs = validate_isolate(raw, s.sector)
        if errs:
            reject("isolate", i, sc, errs)
            continue
        row = db.query(OhAmrIsolate).filter_by(sample_code=sc, isolate_no=d["isolate_no"]).first()
        if row is None:
            row = OhAmrIsolate(sample_code=sc, isolate_no=d["isolate_no"], submitted_by=username)
            db.add(row)
        for k, v in d.items():
            if k != "isolate_no":
                setattr(row, k, v)
        db.flush()
        out["saved"]["isolates"] += 1
    for i, raw in enumerate(use, 1):
        d, errs = validate_use(raw or {})
        if not errs and d["sector"] not in allowed_sectors(role, "use"):
            errs, denied = [f"role '{role}' is not permitted to submit {d['sector']} use data"], True
        else:
            denied = False
        if errs:
            reject("use", i, (raw or {}).get("unit_ref"), errs, denied)
            continue
        key = {k: d[k] for k in ("sector", "unit_kind", "unit_ref", "period", "antibiotic", "source")}
        row = db.query(OhAmrUse).filter_by(**key).first()
        if row is None:
            row = OhAmrUse(**key, submitted_by=username)
            db.add(row)
        for k, v in d.items():
            if k not in key:
                setattr(row, k, v)
        db.flush()
        out["saved"]["use"] += 1
    return out


def csv_rows(text: str, kind: str) -> list[dict]:
    """CSV text -> row dicts. For isolates, ast_<code> / mic_<code> / zone_<code> columns fold into 'ast'."""
    import csv
    import io
    rdr = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows = []
    for r in rdr:
        r = {(k or "").strip(): (v.strip() if isinstance(v, str) else v) for k, v in r.items()}
        if kind == "isolates":
            ast = defaultdict(dict)
            for k in list(r):
                for pre, fld in (("ast_", "sir"), ("mic_", "mic"), ("zone_", "zone")):
                    if k.startswith(pre):
                        ast[k[len(pre):]][fld] = r.pop(k)
            r["ast"] = dict(ast)
        rows.append(r)
    return rows


# ---------------------------------------------------------------- loading rows for indicators
def load_rows(db: Session, year: int | None = None, since: date | None = None) -> list[dict]:
    q = db.query(OhAmrIsolate, OhAmrSample).join(OhAmrSample, OhAmrSample.sample_code == OhAmrIsolate.sample_code)
    if year:
        q = q.filter(OhAmrSample.collected_on >= date(year, 1, 1), OhAmrSample.collected_on <= date(year, 12, 31))
    if since:
        q = q.filter(OhAmrSample.collected_on >= since)
    rows = []
    for iso, s in q.order_by(OhAmrSample.collected_on, OhAmrIsolate.id):
        rows.append({"id": iso.id, "key": f"{iso.sample_code}-{iso.isolate_no}", "sample_code": iso.sample_code,
                     "sector": s.sector, "matrix": s.matrix, "ward_id": s.ward_id, "site_code": s.site_code,
                     "lab": s.lab, "hh_id": s.hh_id, "collected_on": s.collected_on,
                     "quarter": quarter_of(s.collected_on) if s.collected_on else None,
                     "organism": iso.organism, "esbl": iso.esbl, "esbl_method": iso.esbl_method,
                     "esbl_count": iso.esbl_count, "total_ecoli_count": iso.total_ecoli_count,
                     "count_unit": iso.count_unit, "ast": iso.ast or {}, "genes": iso.genes or [],
                     "carbapenem_resistant": bool(iso.carbapenem_resistant),
                     "colistin_resistant": bool(iso.colistin_resistant)})
    return rows


def load_use(db: Session, year: int | None = None) -> list[dict]:
    q = db.query(OhAmrUse)
    if year:
        q = q.filter(OhAmrUse.period_start >= date(year, 1, 1), OhAmrUse.period_start <= date(year, 12, 31))
    return [{"sector": u.sector, "ward_id": u.ward_id, "aware": u.aware, "antibiotic": u.antibiotic,
             "used": u.used, "source": u.source, "period": u.period} for u in q]


# ---------------------------------------------------------------- indicators (pure)
def _ecoli(rows):
    return [r for r in rows if (r.get("organism") or ECOLI) == ECOLI]


def esbl_by(rows: list[dict], keys: tuple, pii: bool) -> list[dict]:
    """% ESBL among E. coli, grouped by any of sector / matrix / ward_id / quarter. n counts E. coli with a result."""
    groups = defaultdict(lambda: [0, 0])
    for r in _ecoli(rows):
        if r.get("esbl") is None:
            continue
        g = groups[tuple(r.get(k) for k in keys)]
        g[0] += 1
        g[1] += 1 if r["esbl"] else 0
    out = []
    for k, (n, x) in sorted(groups.items(), key=lambda kv: tuple("" if v is None else str(v) for v in kv[0])):
        out.append({**dict(zip(keys, k)), **prop_block(x, n, pii)})
    return out


def esbl_by_count(rows: list[dict], keys: tuple, pii: bool) -> list[dict]:
    """Count-based proportion: sum(ESBL E. coli) / sum(total E. coli) where the lab reported both counts."""
    groups = defaultdict(lambda: [0, 0.0, 0.0])
    for r in _ecoli(rows):
        if r.get("esbl_count") is None or not r.get("total_ecoli_count"):
            continue
        g = groups[tuple(r.get(k) for k in keys)]
        g[0] += 1
        g[1] += r["esbl_count"]
        g[2] += r["total_ecoli_count"]
    out = []
    for k, (n, e, t) in sorted(groups.items(), key=lambda kv: tuple("" if v is None else str(v) for v in kv[0])):
        hide = (not pii) and 0 < n < SUPPRESS_BELOW
        out.append({**dict(zip(keys, k)), "samples": None if hide else n,
                    "pct_by_count": None if hide or not t else round(100 * e / t, 1), "suppressed": hide})
    return out


def water_esbl_concentration(rows: list[dict], pii: bool) -> dict:
    """ESBL E. coli per 100 mL in water samples that carry a count: n, % with any detected, median and max."""
    vals = sorted(r["esbl_count"] for r in rows if r["sector"] == "environment" and r.get("esbl_count") is not None
                  and r.get("count_unit") in (None, "per_100ml"))
    n = len(vals)
    if not n:
        return {"n": 0, "median": None, "max": None, "pct_detected": None, "unit": "per 100 mL", "suppressed": False}
    if not pii and 0 < n < SUPPRESS_BELOW:
        return {"n": None, "median": None, "max": None, "pct_detected": None, "unit": "per 100 mL", "suppressed": True}
    mid = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2
    return {"n": n, "median": round(mid, 1), "max": vals[-1],
            "pct_detected": round(100 * sum(1 for v in vals if v > 0) / n, 1), "unit": "per 100 mL", "suppressed": False}


def carbapenem_resistant_counts(rows: list[dict], keys: tuple, pii: bool) -> list[dict]:
    groups = defaultdict(lambda: [0, 0])
    for r in _ecoli(rows):
        g = groups[tuple(r.get(k) for k in keys)]
        g[0] += 1
        g[1] += 1 if r["carbapenem_resistant"] else 0
    out = []
    for k, (n, x) in sorted(groups.items(), key=lambda kv: tuple("" if v is None else str(v) for v in kv[0])):
        b = prop_block(x, n, pii)
        out.append({**dict(zip(keys, k)), "n": b["n"], "carbapenem_resistant": b["x"], "pct": b["pct"],
                    "suppressed": b["suppressed"]})
    return out


def resistance_by_antibiotic(rows: list[dict], sector: str, pii: bool) -> list[dict]:
    out = []
    for code, (name, aware) in ANTIBIOTICS.items():
        tested = [sir_of(r["ast"].get(code)) for r in _ecoli(rows) if r["sector"] == sector and r["ast"].get(code)]
        if tested:
            out.append({"antibiotic": code, "name": name, "aware": aware,
                        **prop_block(sum(1 for s in tested if s == "R"), len(tested), pii)})
    return out


def watch_reserve_share(use_rows: list[dict], pii: bool) -> list[dict]:
    """Share of antibiotic-use records (used = yes) that are Watch or Reserve, by sector."""
    groups = defaultdict(lambda: [0, 0, 0, 0])
    for u in use_rows:
        if u.get("used") is False:
            continue
        g = groups[u["sector"]]
        g[0] += 1
        g[{"Access": 1, "Watch": 2, "Reserve": 3}[u["aware"]]] += 1
    out = []
    for sector in USE_SECTORS:
        if sector not in groups:
            continue
        n, acc, wat, res = groups[sector]
        b = prop_block(wat + res, n, pii)
        out.append({"sector": sector, "records": b["n"], "watch_or_reserve": b["x"], "pct": b["pct"],
                    "ci_low": b["ci_low"], "ci_high": b["ci_high"], "suppressed": b["suppressed"],
                    "by_class": None if b["suppressed"] else {"Access": acc, "Watch": wat, "Reserve": res}})
    return out


def household_antibiotic_use(db: Session, pii: bool, ward_id: int | None = None) -> dict:
    """animal_holding.antibiotic_use_30d: share of surveyed holdings that used antibiotics in the past 30 days."""
    q = db.query(AnimalHolding.antibiotic_use_30d).filter(AnimalHolding.antibiotic_use_30d.isnot(None))
    if ward_id:
        q = q.filter(AnimalHolding.ward_id == ward_id)
    vals = [v[0] for v in q]
    return prop_block(sum(1 for v in vals if v), len(vals), pii)


def latest_quarter(rows: list[dict], today: date | None = None) -> str:
    qs = sorted({r["quarter"] for r in rows if r.get("quarter")})
    return qs[-1] if qs else quarter_of(today or date.today())


def summary(db: Session, pii: bool, quarter: str | None = None) -> dict:
    rows = load_rows(db)
    quarter = quarter or latest_quarter(rows)
    cur = [r for r in rows if r["quarter"] == quarter]
    by_sector = {b["sector"]: b for b in esbl_by(cur, ("sector",), pii)}
    sectors = {}
    for s in SECTORS:
        b = by_sector.get(s) or prop_block(0, 0, pii)
        sectors[s] = {**{k: b.get(k) for k in ("n", "x", "pct", "ci_low", "ci_high", "suppressed")},
                      "label": SECTOR_LABEL[s]}
    trend = esbl_by(rows, ("sector", "quarter"), pii)
    return {"quarter": quarter, "sectors": sectors, "trend": trend,
            "indicators": {
                "esbl_by_sector_matrix": esbl_by(cur, ("sector", "matrix"), pii),
                "esbl_by_count": esbl_by_count(cur, ("sector",), pii),
                "water_concentration": water_esbl_concentration(cur, pii),
                "carbapenem_resistant": carbapenem_resistant_counts(cur, ("sector",), pii),
                "watch_reserve_share": watch_reserve_share(load_use(db), pii),
                "household_antibiotic_use_30d": household_antibiotic_use(db, pii)},
            "n_isolates": len(rows)}


def annual_report(db: Session, year: int, pii: bool) -> dict:
    from . import config
    rows, use = load_rows(db, year), load_use(db, year)
    sections = []
    for s in SECTORS:
        sr = [r for r in rows if r["sector"] == s]
        sections.append({
            "sector": s, "label": SECTOR_LABEL[s], "matrices": list(MATRICES[s]), "n_isolates": len(sr),
            "esbl_overall": (esbl_by(sr, ("sector",), pii) or [prop_block(0, 0, pii)])[0],
            "esbl_by_matrix": esbl_by(sr, ("matrix",), pii), "esbl_by_quarter": esbl_by(sr, ("quarter",), pii),
            "esbl_by_ward": esbl_by(sr, ("ward_id",), pii),
            "esbl_by_count": esbl_by_count(sr, ("matrix",), pii),
            "carbapenem_resistant": carbapenem_resistant_counts(sr, ("quarter",), pii),
            "resistance_by_antibiotic": resistance_by_antibiotic(sr, s, pii),
            "water_concentration": water_esbl_concentration(sr, pii) if s == "environment" else None})
    kar = (config.partners().get("karsap") or {})
    return {
        "year": year, "title": f"Annual AMR report {year}: ESBL-producing E. coli in water, poultry and people",
        "generated_on": date.today().isoformat(), "sections": sections,
        "indicators": {"esbl_by_sector": esbl_by(rows, ("sector",), pii),
                       "carbapenem_resistant": carbapenem_resistant_counts(rows, ("sector",), pii),
                       "watch_reserve_share": watch_reserve_share(use, pii),
                       "household_antibiotic_use_30d": household_antibiotic_use(db, pii)},
        "methods": METHODS_TEXT,
        "karsap": {"name": "Kerala Antimicrobial Resistance Strategic Action Plan (KARSAP)",
                   "link": kar.get("link"), "status": "to_be_confirmed" if not kar.get("link") else "linked",
                   "note": "Link to the KARSAP document or portal is a placeholder until the department confirms it."},
        "small_numbers_rule": f"For roles without names, counts of 1-{SUPPRESS_BELOW - 1} are hidden.",
    }


METHODS_TEXT = (
    "Samples follow the WHO Tricycle approach to integrated surveillance of ESBL-producing E. coli: human isolates "
    "(bloodstream infections and/or community faecal carriage, including pregnant women), poultry caecal samples at "
    "slaughter or market, and water (household water, canal or wastewater, river or backwater). The headline indicator "
    "is the percentage of E. coli that are ESBL producers, with a Wilson 95% confidence interval. Where a laboratory "
    "reports counts, ESBL E. coli and total E. coli per 100 mL (water) or per g (poultry) are shown as well. "
    "Antibiotic susceptibility is reported as S, I or R with MIC or zone; carbapenem resistance means R to meropenem, "
    "imipenem or ertapenem. Antibiotic use is grouped by the WHO AWaRe classes (Access, Watch, Reserve). "
    "This is a pilot reading of the protocol and has not been checked against the latest WHO text; the project "
    "microbiology lead should confirm the case definitions, panel and breakpoints before this report is circulated.")


# ---------------------------------------------------------------- signals
def detect_signals(rows: list[dict]) -> list[dict]:
    """Pure: list of signal dicts {dedup_key, pillar, kind, title, severity, ward_id, ref_id, detail}."""
    out = []
    # carbapenem / colistin-resistant E. coli -> warning: CLSI breakpoints (ICMR AMRSN); no Indian count threshold, any isolate; proposal, confirm with experts
    for r in _ecoli(rows):
        for flag, tag, label in (("carbapenem_resistant", "carb", "Carbapenem-resistant"),
                                 ("colistin_resistant", "col", "Colistin-resistant")):
            if r[flag]:
                out.append({"dedup_key": f"amr-{tag}-{r['key']}", "pillar": r["sector"], "severity": "warning",
                            "kind": f"amr_{flag}", "ward_id": r["ward_id"], "ref_id": r["key"],
                            "title": f"{label} E. coli in a {r['sector']} sample ({r['matrix']}), ward {r['ward_id'] or '?'}",
                            "detail": {"sample_code": r["sample_code"], "sector": r["sector"], "matrix": r["matrix"]}})
    # rising ESBL proportion, per sector and ward, quarter on quarter: >= 20 isolates in both quarters and a rise of >= 15 points;
    # no Indian standard; proposal, confirm with experts
    for sector in SECTORS:
        by_ward = defaultdict(list)
        for r in rows:
            if r["sector"] == sector:
                by_ward[r["ward_id"]].append(r)
        for ward, wr in by_ward.items():
            blocks = {b["quarter"]: b for b in esbl_by(wr, ("quarter",), True)}
            for q, b in blocks.items():
                p = blocks.get(prev_quarter(q))
                if p and b["n"] >= 20 and p["n"] >= 20 and b["pct"] - p["pct"] >= 15:
                    out.append({"dedup_key": f"amr-rise-{sector}-{ward or 0}-{q}", "pillar": sector, "severity": "watch",
                                "kind": "amr_esbl_rising", "ward_id": ward, "ref_id": f"{sector}:{ward}:{q}",
                                "title": f"ESBL E. coli share in {sector} isolates rose from {p['pct']}% to {b['pct']}% "
                                         f"in {q} (ward {ward or 'all'})",
                                "detail": {"sector": sector, "quarter": q, "pct": b["pct"], "previous_pct": p["pct"],
                                           "n": b["n"], "previous_n": p["n"]}})
    # same resistance pattern in human and animal/environment isolates, same ward, within 90 days (>= 2 resistant classes);
    # no Indian standard; proposal, confirm with experts
    by_ward = defaultdict(list)
    for r in _ecoli(rows):
        if r["ward_id"] and r["collected_on"] and len(resistant_codes(r["ast"])) >= 2:
            by_ward[r["ward_id"]].append(r)
    for ward, wr in by_ward.items():
        humans = [r for r in wr if r["sector"] == "human"]
        others = [r for r in wr if r["sector"] != "human"]
        for h in humans:
            for o in others:
                if resistant_codes(h["ast"]) == resistant_codes(o["ast"]) \
                        and abs((h["collected_on"] - o["collected_on"]).days) <= 90:
                    newest = max((h, o), key=lambda r: (r["collected_on"], r["id"]))
                    ids = sorted((h["key"], o["key"]))
                    out.append({"dedup_key": f"amr-xsec-{ids[0]}-{ids[1]}", "pillar": newest["sector"],
                                "severity": "warning", "kind": "amr_shared_pattern", "ward_id": ward,
                                "ref_id": newest["key"],
                                "title": f"Same resistance pattern in human and {o['sector']} isolates, ward {ward}, within 90 days",
                                "detail": {"pattern": sorted(resistant_codes(h["ast"])), "human": h["sample_code"],
                                           "other": o["sample_code"], "other_sector": o["sector"]}})
    return out


def run_signals(db: Session) -> int:
    """Raise (or refresh) every signal the current data supports. Idempotent: dedup keys stop duplicates. Caller commits."""
    sigs = detect_signals(load_rows(db))
    for s in sigs:
        raise_signal(db, source_module="X6", dedup_key=s["dedup_key"], pillar=s["pillar"], kind=s["kind"],
                     title_en=s["title"], severity=s["severity"], ward_id=s["ward_id"], ref_table="oh_amr_isolate",
                     ref_id=s["ref_id"], detail=s["detail"])
    return len(sigs)


# ---------------------------------------------------------------- Tricycle-style export (no identifiers)
EXPORT_FIELDS = ["record_no", "sector", "matrix", "collected_year", "collected_quarter", "ward_id", "site_code", "lab",
                 "organism", "esbl", "esbl_method", "esbl_count", "total_ecoli_count", "count_unit",
                 "carbapenem_resistant", "colistin_resistant", "genes"] + [f"sir_{c}" for c in ANTIBIOTICS] \
    + [f"mic_{c}" for c in ANTIBIOTICS]


def export_rows(rows: list[dict], pii: bool) -> list[dict]:
    """One row per isolate. No sample_code, hh_id, bottle or site codes. Ward is blank for roles without names."""
    out = []
    for i, r in enumerate(rows, 1):
        d = {"record_no": i, "sector": r["sector"], "matrix": r["matrix"],
             "collected_year": r["collected_on"].year if r["collected_on"] else "",
             "collected_quarter": r["quarter"] or "", "ward_id": (r["ward_id"] or "") if pii else "",
             "site_code": r["site_code"] or "", "lab": r["lab"] or "", "organism": r["organism"],
             "esbl": "" if r["esbl"] is None else int(r["esbl"]), "esbl_method": r["esbl_method"] or "",
             "esbl_count": "" if r["esbl_count"] is None else r["esbl_count"],
             "total_ecoli_count": "" if r["total_ecoli_count"] is None else r["total_ecoli_count"],
             "count_unit": r["count_unit"] or "", "carbapenem_resistant": int(r["carbapenem_resistant"]),
             "colistin_resistant": int(r["colistin_resistant"]), "genes": ";".join(r["genes"])}
        for c in ANTIBIOTICS:
            e = r["ast"].get(c) or {}
            d[f"sir_{c}"] = e.get("sir", "")
            d[f"mic_{c}"] = "" if e.get("mic") is None else e["mic"]
        out.append(d)
    return out
