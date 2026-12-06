"""Data issues (work queues) and ward-level water aggregates.

A data issue is something a person has to look at: a household with no location yet, a phone location that
disagrees with NIO's, a bottle code that was never issued or that turns up at two houses, an NIO record we
could not match. Issues are de-duplicated by (kind, ref) while open.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import config, ids
from .db import get_db
from .models import (CampCasesheet, DataIssue, GeoDistrict, GeoLsgi, GeoWard, Household, ISSUE_KINDS, LabResult,
                     NioRecord, SampleLink, WaterSample, WaterSource)
from .security import Principal, current_user, require
from .onboarding_scope import issue_in_scope, ward_scope

router = APIRouter(prefix="/api", tags=["queues"])

QUEUE_ROLES = ("admin", "coordinator", "asha", "doctor", "jphn", "mo", "scientist")
PERIOD_DAYS = 30
SUPPRESS_BELOW = 5          # fewer tested samples than this: "collecting", no numbers
CASESHEET_DAYS = 30


# ------------------------------------------------------------------ helpers used by households / imports / sync

def open_issue(db: Session, kind: str, ref: str, detail: dict | None = None) -> DataIssue:
    row = db.query(DataIssue).filter_by(kind=kind, ref=ref, status="open").first()
    if row:
        if detail:
            row.detail = {**(row.detail or {}), **detail}
        return row
    row = DataIssue(kind=kind, ref=ref, detail=detail or {}, status="open", created_at=datetime.utcnow())
    db.add(row)
    db.flush()
    return row


def close_issues(db: Session, kind: str, ref: str, by: str | None = None, status: str = "resolved") -> int:
    n = 0
    for row in db.query(DataIssue).filter_by(kind=kind, ref=ref, status="open"):
        row.status, row.resolved_by, row.resolved_at = status, by, datetime.utcnow()
        n += 1
    return n


def location_pending(h: Household) -> bool:
    if h.lat is None or h.lon is None:
        return True
    return h.location_source == "phone" and (h.loc_accuracy_m is None or h.loc_accuracy_m > 50)


def refresh_issues(db: Session, today: date | None = None) -> dict:
    """Open (and close) the issues that follow from the data itself. Idempotent."""
    today = today or date.today()
    out = {"location_pending": 0, "unlinked_casesheet": 0, "nio_unmatched": 0}
    for h in db.query(Household).filter(Household.status == "active", Household.code_scheme == "kl"):
        if location_pending(h):
            open_issue(db, "location_pending", h.hh_id, {"since": (h.activated_at or datetime.utcnow()).date().isoformat()})
            out["location_pending"] += 1
        else:
            close_issues(db, "location_pending", h.hh_id, "system")
    cutoff = datetime.combine(today - timedelta(days=CASESHEET_DAYS), datetime.min.time())
    for cs in db.query(CampCasesheet).filter(CampCasesheet.link_status != "household"):
        ref = f"{cs.camp_id}/{cs.op_no:03d}"
        if cs.registered_at and cs.registered_at < cutoff:
            open_issue(db, "unlinked_casesheet", ref, {"camp_id": cs.camp_id, "op_no": cs.op_no,
                                                       "registered_at": cs.registered_at.date().isoformat(),
                                                       "person_id": cs.person_id})
            out["unlinked_casesheet"] += 1
    for cs in db.query(CampCasesheet).filter(CampCasesheet.link_status == "household"):
        close_issues(db, "unlinked_casesheet", f"{cs.camp_id}/{cs.op_no:03d}", "system")
    for r in db.query(NioRecord):
        if r.match_status == "unmatched":
            open_issue(db, "nio_unmatched", r.nio_id, nio_detail(r))
            out["nio_unmatched"] += 1
        else:
            close_issues(db, "nio_unmatched", r.nio_id, "system")
    db.commit()
    return out


def nio_detail(r: NioRecord) -> dict:
    return {"nio_id": r.nio_id, "collected_at": r.collected_at.isoformat() if r.collected_at else None,
            "lat": r.lat, "lon": r.lon, "bottle_code": r.bottle_code, "match_status": r.match_status,
            "matched_hh_id": r.matched_hh_id, "match_score": r.match_score, "match_reason": r.match_reason}


# ------------------------------------------------------------------ ward water

def latest_result(rows: list[LabResult]) -> LabResult | None:
    """NIO lab first, else Aquadip; among the same method, the latest test."""
    usable = [r for r in rows if r.positive is not None or r.ecoli_cfu is not None]
    if not usable:
        return None
    return sorted(usable, key=lambda r: (r.method == "nio_lab", r.tested_on or date.min))[-1]


def is_unsafe(r: LabResult) -> bool:
    return bool(r.positive) or (r.ecoli_cfu or 0) > 0


def _status(tested: int, unsafe: int) -> str:
    if tested < SUPPRESS_BELOW:
        return "collecting"
    share = unsafe / tested
    return "green" if share < config.POSITIVITY_WATCH else "amber" if share < config.POSITIVITY_HIGH else "red"


def sample_wards(db: Session, samples: list[WaterSample]) -> dict:
    """sample_id -> ward_id, through the household (current ward, else ward at issue) or the water source."""
    hh_of = {s.sample_id: s.hh_id for s in samples if s.hh_id}
    ids_ = [s.sample_id for s in samples] or [""]
    for link in db.query(SampleLink).filter(SampleLink.sample_id.in_(ids_), SampleLink.hh_id.isnot(None)):
        hh_of.setdefault(link.sample_id, link.hh_id)
    hhs = {h.hh_id: (h.current_ward_id or h.issued_ward_id)
           for h in db.query(Household).filter(Household.hh_id.in_(list(hh_of.values()) or [""]))}
    src_ids = [s.source_id for s in samples if s.source_id] or [""]
    srcs = {w.source_id: w.ward_id for w in db.query(WaterSource).filter(WaterSource.source_id.in_(src_ids))}
    out = {}
    for s in samples:
        ward = hhs.get(hh_of.get(s.sample_id)) if s.sample_id in hh_of else None
        if ward is None and s.source_id:
            ward = srcs.get(s.source_id)
        if ward is not None:
            out[s.sample_id] = ward
    return out


def _aggregate(db: Session, today: date | None, ward_filter=None) -> tuple[dict, str]:
    today = today or date.today()
    since = today - timedelta(days=PERIOD_DAYS)
    samples = db.query(WaterSample).filter(WaterSample.collected_on >= since, WaterSample.collected_on <= today).all()
    wards = sample_wards(db, samples)
    labs = defaultdict(list)
    for r in db.query(LabResult).filter(LabResult.sample_id.in_(list(wards) or [""])):
        labs[r.sample_id].append(r)
    agg = defaultdict(lambda: {"tested": 0, "unsafe": 0, "updated": None})
    for sid, ward in wards.items():
        if ward_filter is not None and ward != ward_filter:
            continue
        r = latest_result(labs.get(sid, []))
        if r is None:
            continue
        a = agg[ward]
        a["tested"] += 1
        a["unsafe"] += 1 if is_unsafe(r) else 0
        if r.tested_on and (a["updated"] is None or r.tested_on > a["updated"]):
            a["updated"] = r.tested_on
    return agg, f"{since.isoformat()} to {today.isoformat()}"


def _public_numbers(a: dict | None, period: str) -> dict:
    a = a or {"tested": 0, "unsafe": 0, "updated": None}
    status = _status(a["tested"], a["unsafe"])
    if status == "collecting":
        return {"period": period, "tested": None, "unsafe": None, "status": status, "updated": None}
    return {"period": period, "tested": a["tested"], "unsafe": a["unsafe"], "status": status,
            "updated": a["updated"].isoformat() if a["updated"] else None}


def ward_water_summary(db: Session, ward_id: int, today: date | None = None) -> dict:
    """One ward, past 30 days: {period, tested, unsafe, status, updated}. Used by the public page too."""
    agg, period = _aggregate(db, today, ward_filter=ward_id)
    return _public_numbers(agg.get(ward_id), period)


def ward_label(db: Session, ward_id: int | None) -> dict:
    w = db.get(GeoWard, ward_id) if ward_id else None
    if not w:
        return {"ward_id": ward_id, "district": None, "district_name": None, "lsgi_no": None, "lsgi_name": None,
                "ward_no": None, "ward_name": None}
    l = db.get(GeoLsgi, w.lsgi_id)
    d = db.get(GeoDistrict, l.district_code) if l else None
    return {"ward_id": w.id, "district": l.district_code if l else None, "district_name": d.name_en if d else None,
            "lsgi_no": l.lsgi_no if l else None, "lsgi_name": l.name_en if l else None, "ward_no": w.ward_no,
            "ward_name": w.name_en}


@router.get("/wards/water")
def wards_water(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    agg, period = _aggregate(db, None)
    ward_ids = set(agg) | {w for (w,) in db.query(Household.current_ward_id).filter(
        Household.current_ward_id.isnot(None), Household.status == "active").distinct()}
    rows = [{**ward_label(db, w), **_public_numbers(agg.get(w), period)} for w in ward_ids]
    rows.sort(key=lambda r: (r["district"] or "", r["lsgi_no"] or "", r["ward_no"] or ""))
    return {"period": period, "suppress_below": SUPPRESS_BELOW, "wards": rows}


# ------------------------------------------------------------------ queue endpoints

@router.get("/queues")
def queue_counts(p: Principal = Depends(require(*QUEUE_ROLES)), db: Session = Depends(get_db)):
    refresh_issues(db)
    counts = {k: 0 for k in ISSUE_KINDS}
    scope = ward_scope(db, p)
    if scope is not None:           # ASHA with assigned wards: only issues about her households
        for r in db.query(DataIssue).filter(DataIssue.status == "open"):
            if issue_in_scope(db, r, scope):
                counts[r.kind] = counts.get(r.kind, 0) + 1
        return counts
    for (kind,) in db.query(DataIssue.kind).filter(DataIssue.status == "open"):
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def _ref_display(kind: str, ref: str) -> str:
    if ids.parse_household(ref):
        return ids.display_household(ref)
    if ids.parse_bottle(ref):
        return ids.display_bottle(ref)
    return ref


@router.get("/queues/{kind}")
def queue_list(kind: str, status: str = "open", limit: int = Query(500, le=5000),
               p: Principal = Depends(require(*QUEUE_ROLES)), db: Session = Depends(get_db)):
    if kind not in ISSUE_KINDS:
        raise HTTPException(404, "Unknown queue.")
    q = (db.query(DataIssue).filter(DataIssue.kind == kind, DataIssue.status == status)
         .order_by(DataIssue.created_at.desc(), DataIssue.id.desc()))
    scope = ward_scope(db, p)
    rows = q.limit(limit).all() if scope is None else [r for r in q if issue_in_scope(db, r, scope)][:limit]
    out = []
    for r in rows:
        item = {"id": r.id, "kind": r.kind, "ref": r.ref, "display": _ref_display(kind, r.ref), "detail": r.detail,
                "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None}
        h = db.get(Household, r.ref)
        if h:
            item["household"] = {"code": h.hh_id, "status": h.status,
                                 "ward": ward_label(db, h.current_ward_id or h.issued_ward_id)}
        out.append(item)
    return out


class IssueAction(BaseModel):
    action: str
    hh_id: str | None = None
    note: str | None = None


@router.post("/queues/{issue_id}")
def queue_act(issue_id: int, body: IssueAction, p: Principal = Depends(require(*QUEUE_ROLES)),
              db: Session = Depends(get_db)):
    from . import imports          # avoids a circular import
    row = db.get(DataIssue, issue_id)
    if not row or not issue_in_scope(db, row, ward_scope(db, p)):
        raise HTTPException(404, "No such issue.")
    if row.status != "open":
        raise HTTPException(409, "This issue is already closed.")
    now = datetime.utcnow()
    if body.action in ("resolve", "dismiss"):
        row.status = "resolved" if body.action == "resolve" else "dismissed"
        if body.note:
            row.detail = {**(row.detail or {}), "note": body.note[:300]}
    elif body.action in ("confirm_match", "reject_match"):
        if row.kind not in ("nio_proposed", "nio_unmatched"):
            raise HTTPException(422, "Only NIO match issues can be confirmed or rejected.")
        rec = db.get(NioRecord, row.ref)
        if not rec:
            raise HTTPException(404, "The NIO record is gone.")
        if body.action == "confirm_match":
            target = body.hh_id or rec.matched_hh_id
            if not target:
                raise HTTPException(422, "Say which household (hh_id) this NIO record belongs to.")
            from .households import resolve_code
            code, _kind = resolve_code(target)
            hh = db.get(Household, code)
            if not hh:
                raise HTTPException(404, "Unknown household.")
            imports.apply_nio_match(db, rec, hh, reason=f"confirmed by {p.username}", by=p.username)
            row.status = "resolved"
            close_issues(db, "nio_unmatched", rec.nio_id, p.username)
            close_issues(db, "nio_proposed", rec.nio_id, p.username)
        else:
            rec.match_status, rec.matched_hh_id, rec.match_score = "unmatched", None, None
            rec.match_reason = f"proposal rejected by {p.username}"
            row.status = "dismissed"
            db.flush()
            if row.kind == "nio_proposed":
                open_issue(db, "nio_unmatched", rec.nio_id, nio_detail(rec))
    else:
        raise HTTPException(422, "action must be resolve, dismiss, confirm_match or reject_match.")
    row.resolved_by, row.resolved_at = p.username, now
    db.commit()
    return {"ok": True, "status": row.status}
