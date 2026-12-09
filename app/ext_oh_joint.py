"""X3 One Health Event Desk, X4 signal fusion + joint review, X7 governance register (docs/OH_JOINT.md).
Registered automatically (ext_* module). Roles: OH_JOINT triage/edit, OH_VIEW read, MANAGERS edit the register.

Pages
  GET  /oh/desk                          Event Desk inbox (signals, events, map, triage buttons)
  GET  /oh/review                        monthly joint review console (agenda, JRA, minutes)
  GET  /oh/review/minutes                printable minutes (?month=YYYY-MM)
  GET  /oh/gov                           governance register
Event Desk (X3)
  GET  /api/oh/joint/desk                headline, cards by pillar, filtered signals, events, human feed (read-only)
         filters: pillar severity status ward source_module days limit
  GET  /api/oh/joint/routing             pillar -> role routing rules
  POST /api/oh/joint/signals             manual signal (media|rumour|phone|other), source_module X3
  POST /api/oh/joint/signals/{id}/status {to, note}   triage workflow, logged
  POST /api/oh/joint/signals/import-idsp {alert_ids}  explicit import of IDSP alerts, dedup on alert id
  GET  /api/oh/joint/events              list (status, joint)
  POST /api/oh/joint/events              {title, signal_ids, lead_agency, owner_role, owner_user}
  GET  /api/oh/joint/events/{id}         event with signals, JRAs and timeline
  PATCH /api/oh/joint/events/{id}        status / lead agency / owner / title
  POST /api/oh/joint/events/{id}/signals {signal_ids}
Fusion and JRA (X4)
  POST /api/oh/joint/fuse                {days}  run the fusion rules
  GET  /api/oh/joint/risk-matrix         the 4x4 grid (?likelihood=&impact= for one cell)
  GET  /api/oh/joint/jra                 list (status, event_id)
  POST /api/oh/joint/jra                 {event_id, question, likelihood, impact, confidence, rationale, actions[]}
  GET  /api/oh/joint/jra/{id}            ; PATCH edits a draft
  POST /api/oh/joint/jra/{id}/signoff    {sector?}  two different sectors agree it
  POST /api/oh/joint/jra/{id}/actions/{n}/done
  GET  /api/oh/joint/metrics             JRAs from signal to completed action
  GET  /api/oh/joint/review/agenda       ?month=YYYY-MM
  GET  /api/oh/joint/reviews             recorded meetings ; GET /api/oh/joint/reviews/{month}
  POST /api/oh/joint/reviews             record the meeting {month, held_on, attendees[], decisions, minutes}
Governance (X7)
  GET  /api/oh/joint/agreements          ?kind=&status= (also raises expiry signals)
  POST /api/oh/joint/agreements          ; PATCH /api/oh/joint/agreements/{id}   (managers)
  POST /api/oh/joint/agreements/seed     placeholder drafts from config
  POST /api/oh/joint/agreements/check    run the 30-day expiry check
"""
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue, joint as J
from .onehealth.common import MANAGERS, OH_JOINT, OH_VIEW, PILLARS, raise_signal
from .onehealth.core_tables import SEVERITIES, SIGNAL_STATUSES, OhSignal
from .onehealth.joint_tables import (AGREEMENT_KINDS, LEAD_AGENCIES, OhJointAgreement, OhJointEvent, OhJointJra,  # noqa: F401
                                     OhJointLog, OhJointReview)
from .security import Principal, require

router = APIRouter(tags=["one-health-joint"])
WEB = Path(__file__).resolve().parent.parent / "web"
for _c, _h in (("X3", "/oh/desk"), ("X4", "/oh/review"), ("X7", "/oh/gov")):
    catalogue.set_href(_c, _h)

VIEW = require(*OH_VIEW)
JOINT = require(*OH_JOINT)
MGR = require(*MANAGERS)


def _page(name: str):
    return FileResponse(WEB / name, headers={"Cache-Control": "no-store"})


@router.get("/oh/desk", include_in_schema=False)
def page_desk():
    return _page("oh_desk.html")


@router.get("/oh/review", include_in_schema=False)
def page_review():
    return _page("oh_review.html")


@router.get("/oh/review/minutes", include_in_schema=False)
def page_minutes():
    return _page("oh_review.html")


@router.get("/oh/gov", include_in_schema=False)
def page_gov():
    return _page("oh_gov.html")


def _bad(e: Exception):
    raise HTTPException(400, str(e))


# ---------------- X3 desk ----------------
@router.get("/api/oh/joint/routing")
def routing(p: Principal = Depends(VIEW)):
    return {"routing": J.ROUTING, "joint_rule": "An event with signals from 2 or more pillars is joint and goes on the monthly review agenda.",
            "lead_agencies": list(LEAD_AGENCIES), "transitions": J.TRANSITIONS, "needs_note": list(J.NEEDS_NOTE)}


@router.get("/api/oh/joint/desk")
def desk(pillar: str | None = None, severity: str | None = None, status: str | None = None, ward: int | None = None,
         source_module: str | None = None, days: int = 28, limit: int = 300,
         p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 3650)))
    q = db.query(OhSignal).filter(OhSignal.raised_at >= since)
    for col, v in ((OhSignal.pillar, pillar), (OhSignal.severity, severity), (OhSignal.status, status),
                   (OhSignal.ward_id, ward), (OhSignal.source_module, source_module)):
        if v not in (None, ""):
            q = q.filter(col == v)
    sigs = q.order_by(OhSignal.raised_at.desc()).limit(max(1, min(limit, 1000))).all()
    allq = db.query(OhSignal.pillar, OhSignal.status, OhSignal.severity).filter(OhSignal.raised_at >= since).all()
    n_new = sum(1 for r in allq if r[1] == "new")
    n_triage = sum(1 for r in allq if r[1] in ("new", "triage"))
    open_ = [r for r in allq if r[1] in J.OPEN_STATES]
    joint_open = db.query(OhJointEvent).filter(OhJointEvent.joint.is_(True), OhJointEvent.status != "closed").count()
    by_pillar = {pl: {"open": sum(1 for r in open_ if r[0] == pl),
                      "new": sum(1 for r in allq if r[0] == pl and r[1] == "new"),
                      "worst": max((SEVERITIES.index(r[2]) for r in open_ if r[0] == pl), default=0)} for pl in PILLARS}
    for v in by_pillar.values():
        v["worst"] = SEVERITIES[v["worst"]]
    evs = db.query(OhJointEvent).filter(OhJointEvent.status != "closed").order_by(OhJointEvent.id.desc()).limit(100).all()
    return {"headline": f"{n_new} new signals, {n_triage} need triage, {joint_open} joint events open.",
            "counts": {"new": n_new, "need_triage": n_triage, "joint_events_open": joint_open, "open": len(open_)},
            "by_pillar": by_pillar, "signals": [J.signal_dict(s) for s in sigs],
            "events": [J.event_dict(db, e) for e in evs], "human_feed": J.human_feed(db, days),
            "metrics": J.metrics(db), "statuses": list(SIGNAL_STATUSES), "severities": list(SEVERITIES),
            "sources": sorted({r[0] for r in db.query(OhSignal.source_module).distinct()})}


class ManualSignal(BaseModel):
    kind: str
    title: str = Field(min_length=3, max_length=300)
    pillar: str
    severity: str = "watch"
    ward_id: int | None = None
    site_code: str | None = None
    lat: float | None = None
    lon: float | None = None
    note: str | None = Field(None, max_length=1000)
    source_text: str | None = Field(None, max_length=200)      # e.g. "newspaper", "WhatsApp group" (no names)


@router.post("/api/oh/joint/signals")
def add_manual_signal(b: ManualSignal, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    if b.kind not in J.MANUAL_KINDS:
        raise HTTPException(400, f"Kind must be one of {', '.join(J.MANUAL_KINDS)}.")
    if b.pillar not in PILLARS or b.severity not in SEVERITIES:
        raise HTTPException(400, "Unknown pillar or severity.")
    block, warn = J.text_problems(b.title, b.note, b.source_text)
    if block:
        raise HTTPException(400, block[0])
    s = raise_signal(db, source_module="X3", dedup_key=f"manual-{uuid.uuid4().hex[:16]}", pillar=b.pillar, kind=b.kind,
                     title_en=b.title, severity=b.severity, ward_id=b.ward_id, site_code=b.site_code, lat=b.lat,
                     lon=b.lon, detail={"note": b.note, "source": b.source_text, "entered_by_role": p.role})
    J.log(db, p, "signal", s.id, "manual_entry", to_status="new", note=f"{b.kind}: {b.title}")
    db.commit()
    return {**J.signal_dict(s), "warnings": warn}


class Transition(BaseModel):
    to: str
    note: str | None = Field(None, max_length=1000)


@router.post("/api/oh/joint/signals/{sid}/status")
def signal_status(sid: int, b: Transition, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    s = db.get(OhSignal, sid)
    if s is None:
        raise HTTPException(404, "No such signal.")
    try:
        J.transition_signal(db, p, s, b.to, b.note)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.signal_dict(s)


class IdspImport(BaseModel):
    alert_ids: list[int]


@router.post("/api/oh/joint/signals/import-idsp")
def import_idsp(b: IdspImport, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    """Explicit import of IDSP alerts as human signals (source_module X3, kind idsp_alert, dedup key idsp:<id>)."""
    from .models import IdspAlert
    smap = {"immediate": "alert", "high": "warning", "watch": "watch"}
    out = []
    for a in db.query(IdspAlert).filter(IdspAlert.id.in_(b.alert_ids or [0])):
        s = raise_signal(db, source_module="X3", dedup_key=f"idsp:{a.id}", pillar="human", kind="idsp_alert",
                         title_en=a.title[:300], severity=smap.get(a.severity, "watch"), site_code=a.site_code,
                         ref_table="idsp_alert", ref_id=str(a.id), detail={"idsp_kind": a.kind})
        out.append(s)
    db.commit()
    return {"imported": [J.signal_dict(s) for s in out]}


# ---------------- events ----------------
class EventIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    signal_ids: list[int] = []
    lead_agency: str | None = None
    owner_role: str | None = None
    owner_user: str | None = None


@router.post("/api/oh/joint/events")
def new_event(b: EventIn, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    block, _ = J.text_problems(b.title)
    if block:
        raise HTTPException(400, block[0])
    try:
        ev = J.create_event(db, p, b.title, b.signal_ids, b.lead_agency, b.owner_role, b.owner_user)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.event_dict(db, ev, detail=True)


@router.get("/api/oh/joint/events")
def list_events(status: str | None = None, joint: bool | None = None, p: Principal = Depends(VIEW),
                db: Session = Depends(get_db)):
    q = db.query(OhJointEvent)
    if status:
        q = q.filter(OhJointEvent.status == status)
    if joint is not None:
        q = q.filter(OhJointEvent.joint.is_(joint))
    return {"events": [J.event_dict(db, e) for e in q.order_by(OhJointEvent.id.desc()).limit(500)]}


def _event(db, eid) -> OhJointEvent:
    ev = db.get(OhJointEvent, eid)
    if ev is None:
        raise HTTPException(404, "No such event.")
    return ev


@router.get("/api/oh/joint/events/{eid}")
def get_event(eid: int, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return J.event_dict(db, _event(db, eid), detail=True)


class EventPatch(BaseModel):
    status: str | None = None
    lead_agency: str | None = None
    owner_role: str | None = None
    owner_user: str | None = None
    title: str | None = None
    note: str | None = Field(None, max_length=1000)


@router.patch("/api/oh/joint/events/{eid}")
def patch_event(eid: int, b: EventPatch, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    ev = _event(db, eid)
    try:
        J.set_event(db, p, ev, status=b.status, lead_agency=b.lead_agency, owner_role=b.owner_role,
                    owner_user=b.owner_user, title=b.title, note=b.note)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.event_dict(db, ev, detail=True)


class LinkIn(BaseModel):
    signal_ids: list[int]


@router.post("/api/oh/joint/events/{eid}/signals")
def link(eid: int, b: LinkIn, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    ev = _event(db, eid)
    sigs = db.query(OhSignal).filter(OhSignal.id.in_(b.signal_ids or [0])).all()
    if len(sigs) != len(set(b.signal_ids)):
        raise HTTPException(404, "Some signals were not found.")
    try:
        J.link_signals(db, p, ev, sigs)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.event_dict(db, ev, detail=True)


# ---------------- X4 fusion, JRA, review ----------------
class FuseIn(BaseModel):
    days: int = Field(14, ge=1, le=90)


@router.post("/api/oh/joint/fuse")
def run_fuse(b: FuseIn | None = None, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    sigs = J.fuse(db, (b.days if b else 14), actor=p)
    db.commit()
    return {"fused": [J.signal_dict(s) for s in sigs]}


@router.get("/api/oh/joint/risk-matrix")
def matrix(likelihood: int | None = None, impact: int | None = None, p: Principal = Depends(VIEW)):
    out = {"likelihood": J.LIKELIHOOD, "impact": J.IMPACT, "grid": J.matrix_grid()}
    if likelihood and impact:
        try:
            out["overall"] = J.risk_matrix(likelihood, impact)
        except ValueError as e:
            _bad(e)
    return out


class ActionIn(BaseModel):
    action: str
    owner_agency: str = "health"
    due: str | None = None
    done: bool = False


class JraIn(BaseModel):
    event_id: int | None = None
    question: str | None = None
    likelihood: int | None = Field(None, ge=1, le=4)
    impact: int | None = Field(None, ge=1, le=4)
    confidence: str | None = None
    rationale: str | None = None
    actions: list[ActionIn] | None = None


def _jra(db, jid) -> OhJointJra:
    j = db.get(OhJointJra, jid)
    if j is None:
        raise HTTPException(404, "No such assessment.")
    return j


def _data(b: JraIn) -> dict:
    d = b.model_dump(exclude_unset=True)
    if "actions" in d and d["actions"] is not None:
        d["actions"] = [a if isinstance(a, dict) else a.model_dump() for a in d["actions"]]
    return d


@router.post("/api/oh/joint/jra")
def new_jra(b: JraIn, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    if not b.event_id or db.get(OhJointEvent, b.event_id) is None:
        raise HTTPException(400, "Link the assessment to an event.")
    if not (b.question or "").strip():
        raise HTTPException(400, "Write the risk question.")
    try:
        j = J.save_jra(db, p, None, _data(b))
    except (ValueError, TypeError) as e:
        _bad(e)
    db.commit()
    return J.jra_dict(j)


@router.get("/api/oh/joint/jra")
def list_jra(status: str | None = None, event_id: int | None = None, p: Principal = Depends(VIEW),
             db: Session = Depends(get_db)):
    q = db.query(OhJointJra)
    if status:
        q = q.filter(OhJointJra.status == status)
    if event_id:
        q = q.filter(OhJointJra.event_id == event_id)
    return {"jras": [J.jra_dict(j) for j in q.order_by(OhJointJra.id.desc()).limit(500)], "metrics": J.metrics(db)}


@router.get("/api/oh/joint/jra/{jid}")
def get_jra(jid: int, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return J.jra_dict(_jra(db, jid))


@router.patch("/api/oh/joint/jra/{jid}")
def patch_jra(jid: int, b: JraIn, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    j = _jra(db, jid)
    d = _data(b)
    d.pop("event_id", None)
    try:
        J.save_jra(db, p, j, d)
    except (ValueError, TypeError) as e:
        _bad(e)
    db.commit()
    return J.jra_dict(j)


class SignoffIn(BaseModel):
    sector: str | None = None


@router.post("/api/oh/joint/jra/{jid}/signoff")
def signoff(jid: int, b: SignoffIn | None = None, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    j = _jra(db, jid)
    try:
        J.sign_jra(db, p, j, b.sector if b else None)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.jra_dict(j)


class DoneIn(BaseModel):
    note: str | None = Field(None, max_length=300)


@router.post("/api/oh/joint/jra/{jid}/actions/{n}/done")
def action_done(jid: int, n: int, b: DoneIn | None = None, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    j = _jra(db, jid)
    try:
        J.action_done(db, p, j, n, b.note if b else None)
    except ValueError as e:
        _bad(e)
    db.commit()
    return J.jra_dict(j)


@router.get("/api/oh/joint/metrics")
def get_metrics(p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return J.metrics(db)


def _month(m: str | None) -> str:
    m = m or date.today().strftime("%Y-%m")
    try:
        datetime.strptime(m, "%Y-%m")
    except ValueError:
        raise HTTPException(400, "Month must look like 2026-12.")
    return m


@router.get("/api/oh/joint/review/agenda")
def agenda(month: str | None = None, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return J.build_agenda(db, _month(month))


@router.get("/api/oh/joint/reviews")
def reviews(p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    return {"reviews": [J.review_dict(r) for r in db.query(OhJointReview).order_by(OhJointReview.month.desc())]}


@router.get("/api/oh/joint/reviews/{month}")
def review(month: str, p: Principal = Depends(VIEW), db: Session = Depends(get_db)):
    r = db.query(OhJointReview).filter_by(month=_month(month)).first()
    if r is None:
        raise HTTPException(404, "No meeting recorded for that month.")
    return J.review_dict(r)


class ReviewIn(BaseModel):
    month: str
    held_on: str | None = None
    attendees: list[str] = []
    decisions: str | None = Field(None, max_length=5000)
    minutes: str | None = Field(None, max_length=20000)


@router.post("/api/oh/joint/reviews")
def record_review(b: ReviewIn, p: Principal = Depends(JOINT), db: Session = Depends(get_db)):
    month = _month(b.month)
    block, _ = J.text_problems(b.decisions, b.minutes)
    if block:
        raise HTTPException(400, block[0])
    allowed = set(OH_JOINT) | {"doctor", "jphn", "medcol"}
    if any(a not in allowed for a in b.attendees):
        raise HTTPException(400, "Attendees are listed by role (dso, vet, scientist, mo ...), not by name.")
    try:
        held = date.fromisoformat(b.held_on) if b.held_on else date.today()
    except ValueError:
        raise HTTPException(400, "held_on must be a date like 2026-12-10.")
    r = db.query(OhJointReview).filter_by(month=month).first()
    if r is None:
        r = OhJointReview(month=month)
        db.add(r)
    r.held_on, r.attendees, r.decisions, r.minutes = held, sorted(set(b.attendees)), b.decisions, b.minutes
    r.agenda, r.recorded_by, r.recorded_at = J.build_agenda(db, month), p.username, datetime.utcnow()
    db.flush()
    J.log(db, p, "review", r.id, "recorded", note=f"{month}, attendees: {', '.join(r.attendees)}")
    db.commit()
    return J.review_dict(r)


# ---------------- X7 governance ----------------
class AgreementIn(BaseModel):
    kind: str | None = None
    title: str | None = None
    parties: str | None = None
    placeholder: bool | None = None
    status: str | None = None
    signed_on: str | None = None
    valid_until: str | None = None
    doc_ref: str | None = None
    data_scope: str | None = None
    notes: str | None = None


@router.get("/api/oh/joint/agreements")
def agreements(kind: str | None = None, status: str | None = None, p: Principal = Depends(VIEW),
               db: Session = Depends(get_db)):
    J.seed_agreements(db)
    J.check_expiry(db)
    db.commit()
    q = db.query(OhJointAgreement)
    if kind:
        q = q.filter(OhJointAgreement.kind == kind)
    if status:
        q = q.filter(OhJointAgreement.status == status)
    rows = [J.agreement_dict(a) for a in q.order_by(OhJointAgreement.kind, OhJointAgreement.id)]
    return {"agreements": rows, "kinds": list(AGREEMENT_KINDS), "can_edit": p.role in MANAGERS,
            "n_placeholder": sum(1 for r in rows if r["placeholder"])}


@router.post("/api/oh/joint/agreements")
def add_agreement(b: AgreementIn, p: Principal = Depends(MGR), db: Session = Depends(get_db)):
    try:
        a = J.save_agreement(db, p, None, b.model_dump(exclude_unset=True))
        J.check_expiry(db)
    except (ValueError, TypeError) as e:
        db.rollback()
        _bad(e)
    db.commit()
    return J.agreement_dict(a)


@router.patch("/api/oh/joint/agreements/{aid}")
def edit_agreement(aid: int, b: AgreementIn, p: Principal = Depends(MGR), db: Session = Depends(get_db)):
    a = db.get(OhJointAgreement, aid)
    if a is None:
        raise HTTPException(404, "No such record.")
    try:
        J.save_agreement(db, p, a, b.model_dump(exclude_unset=True))
        J.check_expiry(db)
    except (ValueError, TypeError) as e:
        db.rollback()
        _bad(e)
    db.commit()
    return J.agreement_dict(a)


@router.post("/api/oh/joint/agreements/seed")
def seed(p: Principal = Depends(MGR), db: Session = Depends(get_db)):
    n = J.seed_agreements(db)
    db.commit()
    return {"seeded": n}


@router.post("/api/oh/joint/agreements/check")
def check(p: Principal = Depends(MGR), db: Session = Depends(get_db)):
    sigs = J.check_expiry(db)
    db.commit()
    return {"signals": [J.signal_dict(s) for s in sigs]}
