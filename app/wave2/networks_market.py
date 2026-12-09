"""A8 Market and slaughter interface: registry (poultry shops, meat stalls, slaughter points, fish markets),
inspection checklist and score, sample links to the Wave 1 pilot samples, die-off / sick bird reports.

Facilities are oh_facility rows (kind market, or slaughter for slaughter points) plus a w2_market_facility side row.
Inspection score = weighted share (0-100) of the answered items that apply to the subtype; items are in
placeholders/networks.json (checklist). Score level: >= normal cut = normal, >= watch cut = watch, >= warning cut =
warning, below = alert (higher risk when the score is lower). Warning or alert raises one A8 signal per facility.
Poultry die-off or sick birds at a market also raises an A5 signal (kind poultry_dieoff_market) so fusion can join it
with the avian influenza watch. Checks in this module never edit an existing row of another module.
"""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..onehealth import pilots as P
from ..onehealth.common import raise_signal, suppress
from ..onehealth.core_tables import OhFacility
from ..onehealth.pilots_tables import PilotSample
from .networks import _d, _next_code, area_of, cfg, register
from .networks_tables import MarketFacility, MarketInspection, MarketReport, MarketSampleLink

SUBTYPES = ("poultry_shop", "meat_stall", "slaughter_point", "fish_market")
PREFIX = {"poultry_shop": "PSH", "meat_stall": "MST", "slaughter_point": "SLP", "fish_market": "MKT"}
REPORT_KINDS = ("poultry_dieoff", "sick_birds", "sick_animals", "other")
POULTRY = ("chicken", "duck", "other_poultry")
SPECIES = POULTRY + ("goat", "cattle", "pig", "other")
LEVELS = ("normal", "watch", "warning", "alert")


def checklist(subtype: str | None = None) -> list[dict]:
    items = cfg().get("checklist", {}).get("items", [])
    return [i for i in items if not subtype or "applies_to" not in i or subtype in i["applies_to"]]


def score_level(score: float) -> str:
    cut = cfg()["thresholds"]["score_levels"]
    return "normal" if score >= cut["normal"] else "watch" if score >= cut["watch"] else "warning" if score >= cut["warning"] else "alert"


def compute_score(subtype: str, answers: dict) -> tuple[float, int, list[str]]:
    """-> (score 0-100, items answered, applicable items not answered). 'na' skips an item."""
    items = {i["key"]: i for i in checklist(subtype)}
    for k, v in answers.items():
        if k not in items:
            raise ValueError(f"item {k!r} does not apply to a {subtype}")
        if v != "na" and v not in items[k]["options"]:
            raise ValueError(f"{k}: choose one of {', '.join(items[k]['options'])} (or na)")
    got = tot = 0.0
    n = 0
    for k, i in items.items():
        v = answers.get(k)
        if v in (None, "", "na"):
            continue
        got += i["weight"] * i["options"][v]
        tot += i["weight"]
        n += 1
    if not tot:
        raise ValueError("answer at least one checklist item")
    return round(100 * got / tot, 1), n, [k for k in items if answers.get(k) in (None, "")]


def facility(db: Session, code: str) -> tuple[OhFacility, MarketFacility]:
    f, m = db.get(OhFacility, code), db.get(MarketFacility, code)
    if f is None or m is None:
        raise ValueError(f"unknown market facility {code!r}")
    return f, m


def register_facility(db: Session, d: dict, user: str) -> OhFacility:
    sub = (d.get("subtype") or "").strip().lower()
    if sub not in SUBTYPES:
        raise ValueError(f"subtype must be one of {', '.join(SUBTYPES)}")
    name = (d.get("name") or "").strip()[:200]
    if not name:
        raise ValueError("name is required")
    area = (d.get("area") or "").strip().upper() or None
    if area and area_of(area) is None:
        raise ValueError(f"unknown area {area!r}")
    code = (d.get("code") or "").strip()
    if code:
        if db.get(OhFacility, code) is not None:
            raise ValueError(f"facility {code} already exists")
    else:
        code = _next_code(db, OhFacility, OhFacility.code, PREFIX[sub], 201 if sub == "fish_market" else 1)
    ward = d.get("ward_id")
    f = OhFacility(code=code, kind="slaughter" if sub == "slaughter_point" else "market", name=name,
                   district_code=(area_of(area) or {}).get("district_code"), ward_id=int(ward) if str(ward or "").isdigit() else None,
                   lat=P._coord(d.get("lat"), -90, 90, "lat"), lon=P._coord(d.get("lon"), -180, 180, "lon"))
    db.add(f)
    db.add(MarketFacility(facility_code=code, subtype=sub, area_code=area, licence_no=(d.get("licence_no") or None) and str(d["licence_no"])[:40],
                          licence_valid_until=_d(d.get("licence_valid_until")),
                          handles_live_birds=bool(d.get("handles_live_birds")) or sub in ("poultry_shop", "slaughter_point"),
                          created_by=user))
    db.flush()
    freq = (d.get("network_frequency") or "").strip()
    if freq and sub == "fish_market":
        register(db, stream="market", ref_code=code, area=area, frequency=freq, team=d.get("team"), start=_d(d.get("start_date")),
                 placeholder=False, user=user)
    return f


def save_inspection(db: Session, d: dict, user: str, role: str) -> MarketInspection:
    f, m = facility(db, (d.get("facility_code") or "").strip())
    ans = {k: v for k, v in (d.get("answers") or {}).items() if v not in (None, "")}
    if not isinstance(d.get("answers"), dict):
        raise ValueError("answers must be an object of item -> option")
    score, n, _ = compute_score(m.subtype, ans)
    on = _d(d.get("inspected_on"), date.today())
    if on > date.today():
        raise ValueError("inspection date is in the future")
    lvl = score_level(score)
    row = MarketInspection(facility_code=f.code, inspected_on=on, inspector=user, inspector_role=role, answers=ans, score=score,
                           level=lvl, n_answered=n, note=(d.get("note") or None) and str(d["note"])[:300])
    db.add(row)
    db.flush()
    if lvl in ("warning", "alert"):
        raise_signal(db, source_module="A8", dedup_key=f"insp:{f.code}", pillar="animal", kind="market_inspection_poor", severity=lvl,
                     title_en=f"Poor inspection score {score:g} at {f.name}", oh_site_code=None, lat=f.lat, lon=f.lon, ward_id=f.ward_id,
                     ref_table="w2_market_inspection", ref_id=str(row.id),
                     detail={"facility_code": f.code, "subtype": m.subtype, "score": score, "failed": [k for k, v in ans.items() if v in ("fail", "none", "not_seen", "open_dump")]})
    return row


def link_sample(db: Session, facility_code: str, sample_code: str, note: str | None, user: str) -> MarketSampleLink:
    facility(db, facility_code)
    if db.query(PilotSample).filter_by(sample_code=sample_code).first() is None:
        raise ValueError(f"unknown pilot sample {sample_code!r}")
    if db.query(MarketSampleLink).filter_by(facility_code=facility_code, sample_code=sample_code).first():
        raise ValueError("that sample is already linked to this facility")
    row = MarketSampleLink(facility_code=facility_code, sample_code=sample_code, note=(note or None) and str(note)[:200], linked_by=user)
    db.add(row)
    db.flush()
    return row


def _int(v, name) -> int:
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number")
    if n < 0 or n > 100000:
        raise ValueError(f"{name} out of range")
    return n


def report_severity(kind: str, n_sick: int, n_dead: int) -> str:
    t = cfg()["thresholds"]["market_dieoff"]
    if n_dead >= t["dead_alert"]:
        return "alert"
    if n_dead >= t["dead_warning"]:
        return "warning"
    return "watch"


def save_report(db: Session, d: dict, user: str, role: str) -> tuple[MarketReport, int]:
    f, m = facility(db, (d.get("facility_code") or "").strip())
    kind = (d.get("kind") or "").strip()
    if kind not in REPORT_KINDS:
        raise ValueError(f"kind must be one of {', '.join(REPORT_KINDS)}")
    sp = (d.get("species") or "").strip() or ("chicken" if kind in ("poultry_dieoff", "sick_birds") else None)
    if sp and sp not in SPECIES:
        raise ValueError(f"species must be one of {', '.join(SPECIES)}")
    sick, dead = _int(d.get("n_sick"), "n_sick"), _int(d.get("n_dead"), "n_dead")
    if kind != "other" and not (sick or dead):
        raise ValueError("give the number of sick or dead animals")
    on = _d(d.get("reported_on"), date.today())
    if on > date.today():
        raise ValueError("report date is in the future")
    sev = report_severity(kind, sick, dead)
    r = MarketReport(facility_code=f.code, reported_on=on, kind=kind, species=sp, n_sick=sick, n_dead=dead, reporter=user,
                     reporter_role=role, note=(d.get("note") or None) and str(d["note"])[:300], severity=sev)
    db.add(r)
    db.flush()
    n = 0
    if kind != "other":
        det = {"facility_code": f.code, "subtype": m.subtype, "species": sp, "n_sick": sick, "n_dead": dead, "report_id": r.id}
        ttl = f"{dead} dead, {sick} sick {(sp or 'animals').replace('_', ' ')} at {f.name}"
        raise_signal(db, source_module="A8", dedup_key=f"rep:{r.id}", pillar="animal", kind="market_dieoff" if dead else "market_sick",
                     title_en=ttl, severity=sev, lat=f.lat, lon=f.lon, ward_id=f.ward_id, ref_table="w2_market_report", ref_id=str(r.id), detail=det)
        n = 1
        if sp in POULTRY and kind in ("poultry_dieoff", "sick_birds"):
            raise_signal(db, source_module="A5", dedup_key=f"mkt:{r.id}", pillar="animal",
                         kind="poultry_dieoff_market" if dead else "poultry_sick_market", title_en=f"Market poultry report: {ttl}",
                         severity=sev, lat=f.lat, lon=f.lon, ward_id=f.ward_id, ref_table="w2_market_report", ref_id=str(r.id),
                         detail={**det, "origin": "A8"})
            n = 2
    return r, n


# ---- read side ---------------------------------------------------------------------------------------------

def licence_state(m: MarketFacility, today: date) -> str:
    if not m.licence_no:
        return "none"
    return "expired" if m.licence_valid_until and m.licence_valid_until < today else "valid"


def scores(db: Session, today: date | None = None, days: int = 365, area: str | None = None, subtype: str | None = None) -> list[dict]:
    today = today or date.today()
    q = db.query(MarketFacility)
    if area:
        q = q.filter(MarketFacility.area_code == area)
    if subtype:
        q = q.filter(MarketFacility.subtype == subtype)
    out = []
    for m in q.order_by(MarketFacility.facility_code):
        f = db.get(OhFacility, m.facility_code)
        if f is None or not f.active:
            continue
        ins = db.query(MarketInspection).filter(MarketInspection.facility_code == m.facility_code,
                                                MarketInspection.inspected_on >= today - timedelta(days=days)
                                                ).order_by(MarketInspection.inspected_on, MarketInspection.id).all()
        last = ins[-1] if ins else None
        prev = ins[-2] if len(ins) > 1 else None
        out.append({"code": f.code, "name": f.name, "subtype": m.subtype, "area": m.area_code, "ward_id": f.ward_id, "lat": f.lat, "lon": f.lon,
                    "placeholder": f.placeholder, "licence": licence_state(m, today),
                    "n_inspections": len(ins), "last_inspected": last.inspected_on.isoformat() if last else None,
                    "days_since": (today - last.inspected_on).days if last else None,
                    "score": last.score if last else None, "level": last.level if last else None,
                    "change": round(last.score - prev.score, 1) if last and prev else None,
                    "history": [{"on": i.inspected_on.isoformat(), "score": i.score, "level": i.level} for i in ins[-12:]]})
    return out


def inspection_rows(db: Session, facility_code: str | None, days: int, pii: bool, today: date | None = None) -> list[dict]:
    today = today or date.today()
    q = db.query(MarketInspection).filter(MarketInspection.inspected_on >= today - timedelta(days=days))
    if facility_code:
        q = q.filter(MarketInspection.facility_code == facility_code)
    return [{"id": i.id, "facility_code": i.facility_code, "inspected_on": i.inspected_on.isoformat(), "score": i.score, "level": i.level,
             "n_answered": i.n_answered, "answers": i.answers, "note": i.note, "inspector": i.inspector if pii else None}
            for i in q.order_by(MarketInspection.inspected_on.desc(), MarketInspection.id.desc()).limit(500)]


def report_rows(db: Session, days: int, pii: bool, today: date | None = None) -> list[dict]:
    today = today or date.today()
    q = db.query(MarketReport).filter(MarketReport.reported_on >= today - timedelta(days=days))
    return [{"id": r.id, "facility_code": r.facility_code, "reported_on": r.reported_on.isoformat(), "kind": r.kind, "species": r.species,
             "n_sick": r.n_sick, "n_dead": r.n_dead, "severity": r.severity, "note": r.note, "reporter": r.reporter if pii else None}
            for r in q.order_by(MarketReport.reported_on.desc(), MarketReport.id.desc()).limit(500)]


def summary(db: Session, days: int, pii: bool, today: date | None = None) -> dict:
    today = today or date.today()
    sc = scores(db, today, 365)
    by_sub: dict = {}
    for s in sc:
        e = by_sub.setdefault(s["subtype"], {"facilities": 0, "inspected": 0, "poor": 0})
        e["facilities"] += 1
        e["inspected"] += 1 if s["score"] is not None else 0
        e["poor"] += 1 if s["level"] in ("warning", "alert") else 0
    reps = db.query(MarketReport).filter(MarketReport.reported_on >= today - timedelta(days=days)).all()
    wards: dict = {}
    for r in reps:
        f = db.get(OhFacility, r.facility_code)
        w = f.ward_id if f else None
        wards[w] = wards.get(w, 0) + r.n_dead + r.n_sick
    return {"days": days, "total": len(sc), "by_subtype": by_sub, "never_inspected": sum(1 for s in sc if s["score"] is None),
            "poor": sum(1 for s in sc if s["level"] in ("warning", "alert")), "reports": len(reps),
            "licence_issues": sum(1 for s in sc if s["licence"] != "valid"),
            "ward_animals_affected": [{"ward_id": w, "n": suppress(n, pii)} for w, n in sorted(wards.items(), key=lambda x: (x[0] is None, x[0]))
                                       if suppress(n, pii) is not None]}


def run_market_jobs(db: Session, today: date) -> dict:
    """Idempotent: nothing is created; counts facilities never inspected or past a 90-day inspection gap."""
    sc = scores(db, today, 365)
    return {"facilities": len(sc), "never_inspected": sum(1 for s in sc if s["score"] is None),
            "stale_90d": sum(1 for s in sc if s["days_since"] is not None and s["days_since"] > 90)}
