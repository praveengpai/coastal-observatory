"""Pilot logic: result parsing, signal rules (E7/E8/E9/X9), H9 fisher clusters and the E4 index link.

Signal rules (all through common.raise_signal, deduplicated per sample and test):
  E7 canal      E. coli > CANAL_ECOLI_WATCH watch, >= CANAL_ECOLI_WARNING warning; any pathogen positive warning
  E8 bathing    amoeba (fla_amoeba / naegleria / acanthamoeba) positive -> alert; E. coli > BATHING_ECOLI_WATCH watch,
                > BATHING_ECOLI_WARNING warning
  E9 landing    V. cholerae positive in fish or shellfish -> alert; V. parahaemolyticus / V. vulnificus -> warning
  X9 citizen    nothing is raised until a scientist accepts the sample (qc_status accepted)
  H9 fishers    >= H9_CLUSTER_N reports from one landing centre / cell in 7 days, or any report when the E4 index >= warning
Thresholds follow Indian standards where one exists (docs/OH_THRESHOLDS.md); experts confirm them when each module goes live.
"""
import csv
import io
import re
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config
from .common import SEVERITIES, raise_signal
from .core_tables import OhSignal, OhSite
from .pilots_tables import FisherReport, PilotObservation, PilotResult, PilotSample

MATRICES = ("water", "sediment", "fish", "shellfish")
SITE_KINDS = ("canal", "bathing", "landing_centre")
MODULE_OF_KIND = {"canal": "E7", "bathing": "E8", "landing_centre": "E9"}
STATUSES = ("collected", "received", "tested", "qc_rejected")
ILLNESSES = ("wound_infection", "ear_infection", "diarrhoea", "other_vibrio_like")
OBS_KINDS = ("fish_kill", "foul_water", "algal_bloom", "dead_animal", "bather_illness", "other")
OBS_SIGNAL_KINDS = ("fish_kill", "foul_water", "algal_bloom", "bather_illness")
READING_KEYS = {"tds": "num", "ph": "num", "temp_c": "num", "turbidity": "num", "chlorine": "num", "aquadip": "pn"}

# Pilot-only test codes (not in the NIO test list): "pn" = positive / negative.
PILOT_CODES = {"hep_a": "pn", "hep_e": "pn", "norovirus": "pn", "salmonella_typhi": "pn", "leptospira": "pn",
               "amr_gene": "pn", "naegleria": "pn", "acanthamoeba": "pn"}
AMOEBA_CODES = ("fla_amoeba", "naegleria", "acanthamoeba")
PATHOGEN_CODES = ("hep_a", "hep_e", "norovirus", "salmonella_typhi", "leptospira")      # amr_gene: reference only
VIBRIO_PATHOGENIC = ("v_cholerae", "v_parahaemolyticus", "v_vulnificus")
# E7 canals/drains: no Indian surface-water class for drains; CPCB Primary Water Quality Criteria Class B (outdoor bathing) used as the contact benchmark
CANAL_ECOLI_WATCH, CANAL_ECOLI_WARNING = 2_500, 25_000       # per 100 mL: > Class B maximum permissible 2500 MPN/100 mL watch; >= 10x that warning
# E8 bathing wells/ponds: CPCB Primary Water Quality Criteria, Class B: faecal coliform desirable <= 500, maximum permissible 2500 MPN/100 mL
BATHING_ECOLI_WATCH, BATHING_ECOLI_WARNING = 500, 2_500      # per 100 mL: > 500 watch, > 2500 warning
# H9: IDSP outbreak/cluster definition (2 or more epidemiologically linked cases of similar illness, same area, short period)
H9_CLUSTER_N, H9_CLUSTER_DAYS = 2, 7
WARN_LEVELS = ("warning", "alert")
POS = {"pos", "positive", "detected", "1", "true", "yes", "+"}
NEG = {"neg", "negative", "not detected", "not_detected", "nd", "0", "false", "no", "-"}


def known_tests() -> dict:
    """test_code -> 'num' | 'pn' (NIO list from config, plus the pilot-only codes)."""
    t = {x["code"]: ("num" if x.get("unit") else "pn") for x in config.test_list()}
    t.update(PILOT_CODES)
    return t


def unit_of(code: str) -> str | None:
    for x in config.test_list():
        if x["code"] == code:
            return x.get("unit")
    return None


def to_dt(v) -> datetime:
    if isinstance(v, datetime):
        return v
    if not v:
        return datetime.utcnow()
    s = str(v).strip().replace("Z", "")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        raise ValueError(f"bad date {v!r}")


def to_date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"bad date {v!r}")


def parse_result(test_code: str, value, result) -> tuple[float | None, str | None]:
    """-> (value_num, 'pos'|'neg'|None). Raises ValueError for unknown test or an unusable value."""
    kind = known_tests().get(test_code)
    if kind is None:
        raise ValueError(f"unknown test code {test_code!r}")
    r = None if result in (None, "") else str(result).strip().lower()
    if r is not None:
        if r in POS:
            r = "pos"
        elif r in NEG:
            r = "neg"
        else:
            raise ValueError(f"result must be pos or neg, got {result!r}")
    num = None
    if value not in (None, ""):
        sv = str(value).strip().lower()
        if kind == "pn" and sv in POS | NEG:
            r = "pos" if sv in POS else "neg"
        else:
            try:
                num = float(sv)
            except ValueError:
                raise ValueError(f"value must be a number, got {value!r}")
    if kind == "num" and num is None:
        raise ValueError(f"{test_code} needs a numeric value")
    if kind == "pn" and r is None:
        raise ValueError(f"{test_code} needs a pos / neg result")
    return num, r


def clean_readings(raw: dict | None) -> dict:
    out = {}
    for k, v in (raw or {}).items():
        t = READING_KEYS.get(k)
        if t is None or v in (None, ""):
            continue
        if t == "num":
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"reading {k} must be a number")
        else:
            s = str(v).strip().lower()
            if s not in POS | NEG:
                raise ValueError("aquadip must be pos or neg")
            out[k] = "pos" if s in POS else "neg"
    return out


def evaluate(site_kind: str | None, matrix: str, test_code: str, value_num, result) -> tuple[str, str, str] | None:
    """One result -> (severity, kind, title) when it deserves a signal, else None."""
    pos = result == "pos"
    if test_code in AMOEBA_CODES and pos:
        return "alert", "amoeba_positive", f"Free-living amoeba detected ({test_code}) in bathing / pond water"
    if test_code == "v_cholerae" and pos and matrix in ("fish", "shellfish"):       # FSSAI: V. cholerae O1/O139 absent in 25 g
        return "alert", "vibrio_seafood", f"V. cholerae detected in {matrix} (FSSAI: absent in 25 g)"
    if test_code in VIBRIO_PATHOGENIC and pos and matrix in ("fish", "shellfish"):       # V. parahaemolyticus / V. vulnificus: no fixed FSSAI limit; warning
        return "warning", "vibrio_seafood", f"{test_code.replace('_', '. ', 1).capitalize()} detected in {matrix}"
    if test_code in PATHOGEN_CODES and pos:
        return "warning", "pathogen_detected", f"{test_code} detected in {site_kind or 'pilot'} sample"
    if test_code == "ecoli_cfu" and value_num is not None:
        if site_kind == "canal":
            if value_num >= CANAL_ECOLI_WARNING:
                return "warning", "faecal_indicator_high", f"Very high E. coli in canal water ({value_num:.0f}/100 mL)"
            if value_num > CANAL_ECOLI_WATCH:
                return "watch", "faecal_indicator_high", f"High E. coli in canal water ({value_num:.0f}/100 mL)"
        if site_kind == "bathing" and value_num > BATHING_ECOLI_WARNING:
            return "warning", "faecal_indicator_high", f"E. coli above the CPCB Class B maximum in bathing water ({value_num:.0f}/100 mL)"
        if site_kind == "bathing" and value_num > BATHING_ECOLI_WATCH:
            return "watch", "faecal_indicator_high", f"High E. coli in bathing water ({value_num:.0f}/100 mL)"
    return None


def site_kind(db: Session, code: str | None) -> str | None:
    s = db.get(OhSite, code) if code else None
    return s.kind if s else None


def deferred(sample: PilotSample) -> bool:
    return sample.status == "qc_rejected" or (sample.citizen and sample.qc_status != "accepted")


def _module(kind: str | None, sample: PilotSample) -> str:
    return MODULE_OF_KIND.get(kind or "", "X9")


def raise_for_sample(db: Session, sample: PilotSample) -> int:
    """Raise signals for a sample's results (and an accepted citizen's positive field kit). 0 while deferred."""
    if deferred(sample):
        return 0
    kind = site_kind(db, sample.oh_site_code)
    n, mod = 0, _module(kind, sample)
    site = db.get(OhSite, sample.oh_site_code) if sample.oh_site_code else None
    where = dict(oh_site_code=sample.oh_site_code, lat=sample.lat if sample.lat is not None else (site.lat if site else None),
                 lon=sample.lon if sample.lon is not None else (site.lon if site else None),
                 ward_id=site.ward_id if site else None, ref_table="oh_pilots_sample", ref_id=sample.sample_code)
    for r in db.query(PilotResult).filter_by(sample_code=sample.sample_code):
        ev = evaluate(kind, sample.matrix, r.test_code, r.value_num, r.result)
        if ev:
            sev, k, title = ev
            raise_signal(db, source_module=mod, dedup_key=f"{sample.sample_code}:{r.test_code}", pillar="environment",
                         kind=k, title_en=title, severity=sev, detail={"sample_code": sample.sample_code,
                         "test_code": r.test_code, "citizen": sample.citizen}, **where)
            n += 1
    if sample.citizen and (sample.readings or {}).get("aquadip") == "pos":
        raise_signal(db, source_module="X9", dedup_key=f"{sample.sample_code}:aquadip", pillar="environment",
                     kind="field_kit_positive", title_en="Citizen field kit (Aquadip) positive, accepted by scientist",
                     severity="watch", detail={"sample_code": sample.sample_code}, **where)
        n += 1
    return n


def next_code(db: Session, prefix: str, model, col) -> str:
    yy = date.today().strftime("%y")
    n = db.query(model).count() + 1
    while db.query(model).filter(col == f"{prefix}{yy}-{n:06d}").first():
        n += 1
    return f"{prefix}{yy}-{n:06d}"


def _coord(v, lo, hi, name):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if not lo <= f <= hi:
        raise ValueError(f"{name} out of range")
    return f


def save_sample(db: Session, d: dict, *, user: str, role: str, citizen: bool = False, volunteer_code: str | None = None) -> PilotSample:
    matrix = (d.get("matrix") or "water").strip().lower()
    if matrix not in MATRICES:
        raise ValueError(f"matrix must be one of {', '.join(MATRICES)}")
    site = (d.get("oh_site_code") or "").strip() or None
    if site and site_kind(db, site) not in SITE_KINDS:
        raise ValueError(f"unknown pilot site {site!r}")
    code = (d.get("sample_code") or "").strip() or None
    if code:
        if not re.fullmatch(r"[A-Za-z0-9\-]{4,24}", code):
            raise ValueError("bad sample_code")
        if db.query(PilotSample).filter_by(sample_code=code).first():
            raise ValueError(f"sample_code {code} already exists")
    else:
        code = next_code(db, "P", PilotSample, PilotSample.sample_code)
    s = PilotSample(sample_code=code, oh_site_code=site, matrix=matrix, species=(d.get("species") or None) and str(d["species"])[:60],
                    collected_at=to_dt(d.get("collected_at")), collected_by=(d.get("collected_by") or user) if not citizen else user,
                    by_role=role, citizen=citizen, volunteer_code=volunteer_code,
                    lat=_coord(d.get("lat"), -90, 90, "lat"), lon=_coord(d.get("lon"), -180, 180, "lon"),
                    readings=clean_readings(d.get("readings")), photo_ref=(d.get("photo_ref") or None) and str(d["photo_ref"])[:200],
                    note=(d.get("note") or None) and str(d["note"])[:300],
                    status="collected", qc_status="pending" if citizen else "na")
    if citizen and not (s.lat is not None and s.lon is not None):
        raise ValueError("citizen samples need GPS (lat and lon)")
    db.add(s)
    db.flush()
    return s


def save_result(db: Session, d: dict, *, user: str) -> PilotResult:
    sample = db.query(PilotSample).filter_by(sample_code=str(d.get("sample_code") or "").strip()).first()
    if sample is None:
        raise ValueError(f"unknown sample_code {d.get('sample_code')!r}")
    test = str(d.get("test_code") or "").strip().lower()
    num, res = parse_result(test, d.get("value"), d.get("result"))
    r = db.query(PilotResult).filter_by(sample_code=sample.sample_code, test_code=test).first()
    if r is None:
        r = PilotResult(sample_code=sample.sample_code, test_code=test)
        db.add(r)
    r.value_num, r.result = num, res
    r.unit = (d.get("unit") or unit_of(test))
    r.lab = (d.get("lab") or None) and str(d["lab"])[:40]
    r.tested_on = to_date(d.get("tested_on")) or date.today()
    r.qc, r.entered_by = (d.get("qc") or None) and str(d["qc"])[:20], user
    if sample.status != "qc_rejected":
        sample.status = "tested"
    db.flush()
    return r


def intake_results(db: Session, rows: list[dict], *, user: str) -> dict:
    saved, errors, touched = 0, [], {}
    for i, d in enumerate(rows, 1):
        try:
            r = save_result(db, d, user=user)
            saved += 1
            touched[r.sample_code] = True
        except ValueError as e:
            errors.append({"row": i, "error": str(e)})
    signals = 0
    for code in touched:
        signals += raise_for_sample(db, db.query(PilotSample).filter_by(sample_code=code).one())
    return {"saved": saved, "errors": errors, "signals": signals}


def intake_samples(db: Session, rows: list[dict], *, user: str, role: str) -> dict:
    saved, errors, codes = 0, [], []
    for i, d in enumerate(rows, 1):
        try:
            with db.begin_nested():
                codes.append(save_sample(db, d, user=user, role=role).sample_code)
            saved += 1
        except ValueError as e:
            errors.append({"row": i, "error": str(e)})
    return {"saved": saved, "errors": errors, "sample_codes": codes}


def read_csv(raw: bytes) -> list[dict]:
    text = raw.decode("utf-8-sig", errors="replace")
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(io.StringIO(text))]


def qc_sample(db: Session, sample: PilotSample, accept: bool, user: str, note: str | None) -> int:
    sample.qc_status, sample.qc_by, sample.qc_at, sample.qc_note = ("accepted" if accept else "rejected"), user, datetime.utcnow(), (note or None)
    if not accept:
        sample.status = "qc_rejected"
        return 0
    if sample.status == "qc_rejected":
        sample.status = "tested" if db.query(PilotResult).filter_by(sample_code=sample.sample_code).first() else "collected"
    db.flush()
    return raise_for_sample(db, sample)


def qc_observation(db: Session, o: PilotObservation, accept: bool, user: str, note: str | None) -> int:
    o.qc_status, o.qc_by, o.qc_at, o.qc_note = ("accepted" if accept else "rejected"), user, datetime.utcnow(), (note or None)
    if accept and o.kind in OBS_SIGNAL_KINDS:
        site = db.get(OhSite, o.oh_site_code) if o.oh_site_code else None
        raise_signal(db, source_module="X9", dedup_key=f"obs:{o.obs_code}", pillar="environment", kind=f"citizen_{o.kind}",
                     title_en=f"Citizen observation accepted: {o.kind.replace('_', ' ')}", severity="watch",
                     oh_site_code=o.oh_site_code, lat=o.lat, lon=o.lon, ward_id=site.ward_id if site else None,
                     ref_table="oh_pilots_observation", ref_id=o.obs_code, detail={"obs_code": o.obs_code})
        return 1
    return 0


# ---- site levels (map / cards) -------------------------------------------------------------------

def site_levels(db: Session, days: int = 90) -> dict:
    """oh_site_code -> {level, last, n_samples}. Citizen samples count only when accepted."""
    since = datetime.utcnow() - timedelta(days=days)
    out: dict = {}
    for s in db.query(PilotSample).filter(PilotSample.collected_at >= since, PilotSample.oh_site_code.isnot(None)):
        e = out.setdefault(s.oh_site_code, {"level": "normal", "last": None, "n_samples": 0, "latest": None})
        e["n_samples"] += 1
        if e["last"] is None or s.collected_at > e["last"]:
            e["last"] = s.collected_at
        if deferred(s):
            continue
        kind = site_kind(db, s.oh_site_code)
        for r in db.query(PilotResult).filter_by(sample_code=s.sample_code):
            ev = evaluate(kind, s.matrix, r.test_code, r.value_num, r.result)
            if ev and SEVERITIES.index(ev[0]) > SEVERITIES.index(e["level"]):
                e["level"] = ev[0]
    for e in out.values():
        e["last"] = e["last"].date().isoformat() if e["last"] else None
        e.pop("latest")
    return out


# ---- H9 ------------------------------------------------------------------------------------------

def vibrio_index(db: Session, cell_code: str | None, day: date) -> dict | None:
    """E4 index row for a cell on a day (or the latest within the 3 days before). None = index not available."""
    if not cell_code:
        return None
    try:
        from .env_tables import VibrioIndex
    except ImportError:
        return None
    try:
        row = (db.query(VibrioIndex).filter(VibrioIndex.cell_code == cell_code, VibrioIndex.day <= day,
                                            VibrioIndex.day >= day - timedelta(days=3))
               .order_by(VibrioIndex.day.desc()).first())
    except Exception:
        return None
    return {"day": row.day, "score": row.score, "level": row.level} if row else None


def index_available() -> bool:
    try:
        from .env_tables import VibrioIndex  # noqa: F401
        return True
    except ImportError:
        return False


def save_fisher_report(db: Session, d: dict, *, user: str, role: str) -> tuple[FisherReport, int]:
    illness = (d.get("illness") or "").strip().lower()
    if illness not in ILLNESSES:
        raise ValueError(f"illness must be one of {', '.join(ILLNESSES)}")
    site = (d.get("oh_site_code") or "").strip() or None
    cell = (d.get("cell_code") or "").strip() or None
    if site:
        ob = db.get(OhSite, site)
        if ob is None or ob.kind != "landing_centre":
            raise ValueError("oh_site_code must be a landing centre")
        cell = cell or ob.cell_code
    if not site and not cell:
        raise ValueError("give a landing centre or a coastal cell")
    on = to_date(d.get("reported_on")) or date.today()
    try:
        lost = int(d.get("days_lost") or 0)
    except (TypeError, ValueError):
        raise ValueError("days_lost must be a whole number")
    if not 0 <= lost <= 365:
        raise ValueError("days_lost out of range")
    pid = (d.get("person_id") or "").strip() or None
    if pid and not re.fullmatch(r"[A-Za-z0-9\-]{3,20}", pid):
        raise ValueError("person_id must be a sticker code, not a name")
    ix = vibrio_index(db, cell, on)
    ward = d.get("ward_id")
    r = FisherReport(reported_on=on, onset=to_date(d.get("onset")), illness=illness, oh_site_code=site, cell_code=cell,
                     ward_id=int(ward) if ward not in (None, "") else None, days_lost=lost, person_id=pid,
                     index_day=ix["day"] if ix else None, index_score=ix["score"] if ix else None,
                     index_level=ix["level"] if ix else None, reporter=user, reporter_role=role,
                     note=(d.get("note") or None) and str(d["note"])[:300])
    db.add(r)
    db.flush()
    return r, h9_signals(db, r)


def h9_signals(db: Session, r: FisherReport) -> int:
    n = 0
    where = r.oh_site_code or r.cell_code
    q = db.query(func.count(FisherReport.id)).filter(FisherReport.reported_on > r.reported_on - timedelta(days=H9_CLUSTER_DAYS),
                                                      FisherReport.reported_on <= r.reported_on)
    q = q.filter(FisherReport.oh_site_code == r.oh_site_code) if r.oh_site_code else q.filter(FisherReport.cell_code == r.cell_code)
    count = q.scalar() or 0
    site = db.get(OhSite, r.oh_site_code) if r.oh_site_code else None
    pos = dict(oh_site_code=r.oh_site_code, ward_id=r.ward_id, lat=site.lat if site else None, lon=site.lon if site else None,
               ref_table="oh_pilots_fisher_report", ref_id=str(r.id))
    if count >= H9_CLUSTER_N:
        wk = r.reported_on.isocalendar()
        raise_signal(db, source_module="H9", dedup_key=f"cluster:{where}:{wk[0]}W{wk[1]}", pillar="human",
                     kind="fisher_vibrio_cluster", severity="warning",
                     title_en=f"{count} fishers with Vibrio-type illness in 7 days at {where}",
                     detail={"count": count, "where": where, "days": H9_CLUSTER_DAYS}, **pos)
        n += 1
    if r.index_level in WARN_LEVELS:
        raise_signal(db, source_module="H9", dedup_key=f"index:{where}:{r.reported_on.isoformat()}", pillar="human",
                     kind="fisher_illness_high_index", severity="warning",
                     title_en=f"Fisher Vibrio-type illness reported while the Vibrio index is {r.index_level} at {where}",
                     detail={"index_level": r.index_level, "index_score": r.index_score, "where": where}, **pos)
        n += 1
    return n


def fisher_summary(db: Session, days: int, pii: bool) -> dict:
    from .common import suppress
    today = date.today()
    since = today - timedelta(days=days)
    rows = db.query(FisherReport).filter(FisherReport.reported_on >= since).all()
    avail = index_available()
    centres = []
    for s in db.query(OhSite).filter_by(kind="landing_centre", active=True).order_by(OhSite.code):
        mine = [r for r in rows if r.oh_site_code == s.code]
        ix = vibrio_index(db, s.cell_code, today)
        n = len(mine)
        centres.append({"code": s.code, "name": s.name, "lat": s.lat, "lon": s.lon, "cell_code": s.cell_code,
                        "cases": suppress(n, pii), "days_lost": None if suppress(n, pii) is None else sum(r.days_lost for r in mine),
                        "index_level": ix["level"] if ix else None, "index_score": ix["score"] if ix else None,
                        "index_day": ix["day"].isoformat() if ix else None})
    wards: dict = {}
    for r in rows:
        if r.ward_id is not None:
            wards[r.ward_id] = wards.get(r.ward_id, 0) + 1
    by_ill: dict = {}
    for r in rows:
        by_ill[r.illness] = by_ill.get(r.illness, 0) + 1
    return {"days": days, "index_available": avail, "total": suppress(len(rows), pii),
            "days_lost": None if suppress(len(rows), pii) is None else sum(r.days_lost for r in rows),
            "landing_centres": centres,
            "wards": [{"ward_id": w, "cases": suppress(c, pii)} for w, c in sorted(wards.items())],
            "by_illness": {k: suppress(v, pii) for k, v in by_ill.items()}, "suppressed_below": 5 if not pii else 0}
