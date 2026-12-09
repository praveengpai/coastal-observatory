"""H11 Mental health and wellbeing after climate events (docs/OH_W3_MENTAL.md). Registered automatically (ext_* module).

  GET   /oh/mental                          page
  GET   /api/oh/mental/instruments          PHQ-4 and PC-PTSD-5 items (English, machine-assisted Malayalam), helpline
  POST  /api/oh/mental/events               register a climate event (admin, coordinator, mo, jphn, doctor)
  GET   /api/oh/mental/events               events register
  POST  /api/oh/mental/screens              record a screen by person sticker code, consent required (SCREEN roles)
  GET   /api/oh/mental/screens              individual results (doctor, mo, admin only)
  GET   /api/oh/mental/followup             open referrals, urgent first (doctor, mo, admin only)
  PATCH /api/oh/mental/referrals/{id}       contacted | completed | declined (doctor, mo, admin)
  GET   /api/oh/mental/summary              ward summary, coverage, referral completion, alerts (aggregates; 1-4 hidden)
  POST  /api/oh/mental/rules/run            run the ward signal rule now (admin, coordinator, mo)
All GET endpoints accept demo=1 (invented data, no DB writes).
"""
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .brain.engine import looks_personal
from .db import get_db
from .onehealth import catalogue, w3_mental as mh
from .onehealth.common import OH_VIEW
from .onehealth.w3_mental_tables import EVENT_KINDS, OhW3MentalEvent, OhW3MentalReferral, OhW3MentalScreen
from .onehealth.zoo import CODE_RE
from .security import Principal, require

router = APIRouter(tags=["oh-w3-mental"])
WEB = Path(__file__).resolve().parent.parent / "web"
catalogue.set_href("H11", "/oh/mental")

SCREEN = ("asha", "jphn", "doctor", "mo", "admin")
INDIVIDUAL = ("doctor", "mo", "admin")                 # may see one person's result
VIEW = tuple(dict.fromkeys(OH_VIEW + ("asha",)))       # aggregates
EVENT_ROLES = ("admin", "coordinator", "mo", "jphn", "doctor")


@router.get("/oh/mental", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_w3_mental.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/mental/instruments")
def instruments(p: Principal = Depends(require(*VIEW, *SCREEN))):
    return mh.instruments()


class EventIn(BaseModel):
    kind: Literal["flood", "cyclone", "storm_surge", "sea_erosion", "evacuation_camp"]
    event_date: date
    name: str | None = Field(None, max_length=80)
    ward_ids: list[int] = []
    households_displaced: int = Field(0, ge=0, le=100000)


@router.post("/api/oh/mental/events")
def add_event(e: EventIn, p: Principal = Depends(require(*EVENT_ROLES)), db: Session = Depends(get_db)):
    if e.event_date > date.today():
        raise HTTPException(422, "Event date is in the future.")
    if e.name and looks_personal(e.name):
        raise HTTPException(422, "Names must not contain phone numbers or email addresses.")
    row = OhW3MentalEvent(kind=e.kind, event_date=e.event_date, name=e.name, ward_ids=sorted(set(e.ward_ids)),
                          households_displaced=e.households_displaced, created_by=p.username)
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.get("/api/oh/mental/events")
def events(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return {"demo": demo, "kinds": list(EVENT_KINDS), "events": mh.demo()[0] if demo else mh.rows(db)[0]}


class ScreenIn(BaseModel):
    event_id: int
    person_id: str
    instrument: Literal["phq4", "pcptsd5"]
    answers: list[int]
    self_harm_risk: bool = False          # screener's safety question, not part of the score
    consent: bool
    hh_id: str | None = None
    ward_id: int | None = None
    screened_on: date | None = None


@router.post("/api/oh/mental/screens")
def add_screen(s: ScreenIn, p: Principal = Depends(require(*SCREEN)), db: Session = Depends(get_db)):
    if not s.consent:
        raise HTTPException(422, "Consent is required before screening. Record it only when the person has said yes.")
    if not CODE_RE.match(s.person_id) or (s.hh_id and not CODE_RE.match(s.hh_id)):
        raise HTTPException(422, "Use the sticker code (letters, digits, dashes), never a name.")
    if db.get(OhW3MentalEvent, s.event_id) is None:
        raise HTTPException(404, "Climate event not found. Register the event first.")
    try:
        total, band, pos = mh.score(s.instrument, s.answers)
    except ValueError as ex:
        raise HTTPException(422, str(ex))
    hh, ward = mh.ward_of(db, s.person_id, s.hh_id)
    ward = s.ward_id or ward
    if ward is None:
        raise HTTPException(422, "Ward not known for this person: add ward_id.")
    day = s.screened_on or date.today()
    if day > date.today():
        raise HTTPException(422, "Screening date is in the future.")
    row = OhW3MentalScreen(event_id=s.event_id, person_id=s.person_id, hh_id=hh, ward_id=ward, screened_on=day,
                           instrument=s.instrument, answers=s.answers, score=total, band=band, positive=pos,
                           self_harm=s.self_harm_risk, consent=True, screener=p.username, screener_role=p.role)
    db.add(row)
    db.flush()
    rule = mh.referral_rule(s.instrument, band, pos, s.self_harm_risk)
    ref = None
    if rule:
        ref = OhW3MentalReferral(screen_id=row.id, event_id=s.event_id, person_id=s.person_id, ward_id=ward,
                                 urgency=rule[0], to=rule[1], reason=rule[2])
        db.add(ref)
        db.flush()
        row.referral_id = ref.id
    mh.run_rules(db)
    db.commit()
    out = {"id": row.id, "referral_created": bool(ref), "urgent": bool(ref and ref.urgency == "urgent"), "helpline": mh.HELPLINE}
    if p.role in INDIVIDUAL:
        out.update(score=total, band=band, positive=pos)
    if out["urgent"]:
        out["message"] = "Urgent referral made to the MO / DMHP. Stay with the person. Tele-MANAS 14416 is free, 24 hours."
    return out


@router.get("/api/oh/mental/screens")
def screens(event_id: int | None = None, demo: bool = False, p: Principal = Depends(require(*INDIVIDUAL)),
            db: Session = Depends(get_db)):
    rows = mh.demo()[1] if demo else mh.rows(db)[1]
    if event_id is not None:
        rows = [r for r in rows if r["event_id"] == event_id]
    return {"demo": demo, "screens": rows[:500]}


@router.get("/api/oh/mental/followup")
def followup(demo: bool = False, p: Principal = Depends(require(*INDIVIDUAL)), db: Session = Depends(get_db)):
    rf = mh.demo()[2] if demo else mh.rows(db)[2]
    rf = [r for r in rf if r["status"] in ("open", "contacted")]
    rf.sort(key=lambda r: (r["urgency"] != "urgent", r["created_at"]))
    return {"demo": demo, "helpline": mh.HELPLINE, "dmhp": mh.DMHP, "followup": rf}


class RefPatch(BaseModel):
    status: Literal["contacted", "completed", "declined"]


@router.patch("/api/oh/mental/referrals/{rid}")
def patch_referral(rid: int, b: RefPatch, p: Principal = Depends(require(*INDIVIDUAL)), db: Session = Depends(get_db)):
    r = db.get(OhW3MentalReferral, rid)
    if r is None:
        raise HTTPException(404, "Referral not found.")
    r.status, r.updated_by = b.status, p.username
    r.completed_on = date.today() if b.status == "completed" else None
    db.commit()
    return {"id": r.id, "status": r.status}


@router.get("/api/oh/mental/summary")
def summary(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    ev, sc, rf = mh.demo() if demo else mh.rows(db)
    full = p.role in INDIVIDUAL               # stricter than names: only these roles see exact small counts
    agg = mh.aggregate(ev, sc, rf, full)
    al = mh.alerts(agg["wards"])
    for w in agg["wards"]:
        w.pop("_n"), w.pop("_share")
    persons = len({s["person_id"] for s in sc})
    ur = agg["referrals"]["urgent_open"]
    head = (f"{persons if full or persons >= 5 else 'Fewer than 5'} people screened after {len(ev)} climate event(s); "
            f"{len(al)} ward(s) above the positive-share threshold." if ev else
            "No climate events registered yet. Register an event, then screen people after it.")
    return {"demo": demo, "headline": head, "helpline": mh.HELPLINE, "dmhp": mh.DMHP,
            "thresholds": {"watch": mh.POSITIVE_SHARE_WATCH, "warning": mh.POSITIVE_SHARE_WARNING, "min_screened": mh.MIN_SCREENED},
            "cards": {"events": len(ev), "people_screened": persons if full or persons >= 5 else None,
                      "urgent_open": ur, "wards_above_threshold": len(al)},
            "alerts": al, "individual_access": full, **agg}


@router.post("/api/oh/mental/rules/run")
def run(p: Principal = Depends(require("admin", "coordinator", "mo")), db: Session = Depends(get_db)):
    n = mh.run_rules(db)
    db.commit()
    return {"signals": n}
