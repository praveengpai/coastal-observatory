"""Wave 1 animal health: A1 household animal census, A2 animal event reporting, A3 veterinary sentinel.
Registered automatically (ext_* module). Tables: core_tables.AnimalHolding / AnimalEvent (shared) and
onehealth/animal_tables.py (oh_animal_vet_week / _count / _dx).

  GET  /oh/animal                              Animal health pillar page (vet home)
  GET  /oh/vet                                 vet portal page (weekly report form)
  GET  /api/oh/animal/meta                     constants: species, kinds, syndromes, diseases, housing, vet partner
  GET  /api/oh/animal/overview                 page data: headline numbers, trend, map, events, census, vet status
  POST /api/oh/animal/census                   one household's animals {hh_id, animals:[...], replace?}   (ANIMAL_RECORD)
  POST /api/oh/animal/census/upload            CSV upload (template: templates/csv/oh_animal_census.csv)
  GET  /api/oh/animal/census/template.csv      CSV template
  GET  /api/oh/animal/census/summary           ward x species, small cells hidden for roles without names
  GET  /api/oh/animal/census/households        household codes with animals (PII roles + vet; never names)
  POST /api/oh/animal/events                   report an event, idempotent on ref                          (ANIMAL_RECORD)
  GET  /api/oh/animal/events                   events (hh codes only for PII roles + vet)                  (ANIMAL_VIEW)
  POST /api/oh/animal/events/{id}/review       {action: verify|discard, note}                              (vet, admin, coordinator)
  POST /api/oh/animal/events/ingest            turn obs_report_onehealth reports into events               (managers)
  GET  /api/oh/animal/vet/weeks                weeks submitted + completeness / timeliness                 (vet + viewers)
  GET  /api/oh/animal/vet/weeks/{week_start}   one week (form pre-fill)
  POST /api/oh/animal/vet/weeks                weekly report {week_start, nil, counts, diagnoses}          (vet, admin, coordinator)
  POST /api/oh/animal/vet/upload?kind=counts|dx  CSV upload of weekly counts or diagnoses                  (vet, admin, coordinator)
  GET  /api/oh/animal/vet/template.csv?kind=   CSV templates

Job hook: `python -m app.ext_oh_animal` (or call run_ingest_job()) ingests field reports; idempotent, safe hourly.
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import SessionLocal, get_db
from .ext_oh_core import ensure_seeded
from .onehealth import animal as A
from .onehealth import catalogue, config
from .onehealth.animal_tables import AnimalVetCount, AnimalVetDx, AnimalVetWeek  # noqa: F401  (tables)
from .onehealth.common import ANIMAL_RECORD, ANIMAL_VIEW, MANAGERS
from .onehealth.core_tables import ANIMAL_EVENT_KINDS, SPECIES, AnimalEvent
from .security import Principal, require

router = APIRouter(tags=["one-health-animal"])
WEB = Path(__file__).resolve().parent.parent / "web"
TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "csv"
VET_WRITE = ("vet", "admin", "coordinator")
VET_READ = ("vet", "admin", "coordinator", "scientist", "dso", "mo")
FULL_ROLES = ("vet",)

for _code, _href in (("A1", "/oh/animal"), ("A2", "/oh/animal"), ("A3", "/oh/vet")):
    catalogue.set_href(_code, _href)


def _full(p: Principal) -> bool:
    return p.pii or p.role in FULL_ROLES


def _bad(e: Exception):
    if isinstance(e, LookupError):
        raise HTTPException(404, str(e).strip("'\""))
    raise HTTPException(422, str(e))


@router.get("/oh/animal", include_in_schema=False)
def page_animal():
    return FileResponse(WEB / "oh_animal.html", headers={"Cache-Control": "no-store"})


@router.get("/oh/vet", include_in_schema=False)
def page_vet():
    return FileResponse(WEB / "oh_vet.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/animal/meta")
def meta(p: Principal = Depends(require(*ANIMAL_VIEW, "ward", "surveyor"))):
    vp = config.vet_partner()
    return {"species": SPECIES, "kinds": ANIMAL_EVENT_KINDS, "housing": A.HOUSINGS, "vet_species": A.VET_SPECIES,
            "syndromes": [{"code": c, "en": e, "ml": m} for c, e, m in A.SYNDROMES],
            "diseases": [{"code": c, "en": e, "ml": m, "alert": c in A.ALERT_DISEASES} for c, e, m in A.DISEASES],
            "vet_partner": {"name": vp.get("name"), "name_ml": vp.get("name_ml"), "code": vp.get("code"),
                            "placeholder": bool(vp.get("placeholder")), "report_day": vp.get("report_day")},
            "role": p.role, "can_review": p.role in VET_WRITE, "can_record": p.role in ANIMAL_RECORD,
            "can_ingest": p.role in MANAGERS, "full": _full(p)}


@router.get("/api/oh/animal/overview")
def overview(ward: int | None = None, days: int = Query(28, ge=1, le=365), p: Principal = Depends(require(*ANIMAL_VIEW)),
             db: Session = Depends(get_db)):
    ensure_seeded(db)
    return A.overview(db, _full(p), ward, days)


# ------------------------------------------------------------------ A1

class AnimalIn(BaseModel):
    species: str
    count: int = Field(0, ge=0)
    vaccinated: int | None = Field(None, ge=0)
    vaccine: str | None = None
    last_vaccinated: date | None = None
    housing: str | None = None
    near_water_source_m: int | None = Field(None, ge=0)
    antibiotic_use_30d: bool | None = None


class CensusIn(BaseModel):
    hh_id: str
    animals: list[AnimalIn]
    surveyed_on: date | None = None
    replace: bool = False


@router.post("/api/oh/animal/census")
def census_post(body: CensusIn, p: Principal = Depends(require(*ANIMAL_RECORD)), db: Session = Depends(get_db)):
    place = A.household_place(db, body.hh_id)
    if place is not None and not p.can_see_site(place[1] or ""):
        raise HTTPException(403, "That household is outside your sites.")
    try:
        out = A.upsert_census(db, body.hh_id, [a.model_dump() for a in body.animals], p.username, body.surveyed_on, body.replace)
    except Exception as e:
        db.rollback()
        _bad(e)
    db.commit()
    return out


@router.post("/api/oh/animal/census/upload")
async def census_upload(file: UploadFile = File(...), p: Principal = Depends(require(*ANIMAL_RECORD)),
                        db: Session = Depends(get_db)):
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        out = A.census_csv(db, text, p.username, lambda s: p.can_see_site(s or ""))
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return out


@router.get("/api/oh/animal/census/template.csv")
def census_template(p: Principal = Depends(require(*ANIMAL_RECORD))):
    return Response((TEMPLATES / "oh_animal_census.csv").read_text(encoding="utf-8"), media_type="text/csv")


@router.get("/api/oh/animal/census/summary")
def census_summary(ward: int | None = None, p: Principal = Depends(require(*ANIMAL_VIEW)), db: Session = Depends(get_db)):
    return {"suppress_below": 5, "rows": A.census_summary(db, _full(p), ward)}


@router.get("/api/oh/animal/census/households")
def census_households(ward: int | None = None, species: str | None = None, p: Principal = Depends(require(*ANIMAL_VIEW)),
                      db: Session = Depends(get_db)):
    if not _full(p):
        raise HTTPException(403, "Household lists are for roles that see household codes.")
    return {"households": A.census_households(db, ward, species)}


# ------------------------------------------------------------------ A2

class EventIn(BaseModel):
    ref: str | None = None
    kind: str
    species: str | None = None
    n_sick: int = Field(0, ge=0)
    n_dead: int = Field(0, ge=0)
    n_at_risk: int | None = Field(None, ge=0)
    onset: date | None = None
    hh_id: str | None = None
    oh_site_code: str | None = None
    lat: float | None = None
    lon: float | None = None
    signs: list[str] | str | None = None
    note: str | None = None


@router.post("/api/oh/animal/events")
def event_post(body: EventIn, p: Principal = Depends(require(*ANIMAL_RECORD)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    if body.hh_id:
        place = A.household_place(db, body.hh_id)
        if place is not None and not p.can_see_site(place[1] or ""):
            raise HTTPException(403, "That household is outside your sites.")
    try:
        ev, created = A.create_event(db, body.model_dump(), p.username, p.role, source="vet" if p.role == "vet" else "field")
    except Exception as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"id": ev.id, "ref": ev.ref, "created": created}


@router.get("/api/oh/animal/events")
def event_list(days: int = Query(28, ge=1, le=730), kind: str | None = None, ward: int | None = None,
               status: str | None = None, p: Principal = Depends(require(*ANIMAL_VIEW)), db: Session = Depends(get_db)):
    from datetime import timedelta
    q = db.query(AnimalEvent).filter(AnimalEvent.reported_on >= date.today() - timedelta(days=days))
    if kind:
        q = q.filter(AnimalEvent.kind == kind)
    if ward:
        q = q.filter(AnimalEvent.ward_id == ward)
    rows = [A.event_dict(e, _full(p)) for e in q.order_by(AnimalEvent.reported_on.desc(), AnimalEvent.id.desc()).limit(500)]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return {"events": rows}


class ReviewIn(BaseModel):
    action: str
    note: str | None = None


@router.post("/api/oh/animal/events/ingest")
def event_ingest(since: date | None = None, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    out = A.ingest_reports(db, since)
    db.commit()
    return out


@router.post("/api/oh/animal/events/{event_id}/review")
def event_review(event_id: int, body: ReviewIn, p: Principal = Depends(require(*VET_WRITE)), db: Session = Depends(get_db)):
    ev = db.get(AnimalEvent, event_id)
    if ev is None:
        raise HTTPException(404, "Event not found.")
    try:
        A.verify_event(db, ev, body.action, p.username, body.note)
    except ValueError as e:
        _bad(e)
    db.commit()
    return A.event_dict(ev, True)


def run_ingest_job(db: Session | None = None) -> dict:
    """Hook for the scheduler / a manual run: ingest field reports into animal events (idempotent)."""
    own = db is None
    db = db or SessionLocal()
    try:
        out = A.ingest_reports(db)
        db.commit()
        return out
    finally:
        if own:
            db.close()


# ------------------------------------------------------------------ A3

class VetCountIn(BaseModel):
    species: str
    syndrome: str
    n: int = Field(0, ge=0)


class VetDxIn(BaseModel):
    disease: str
    species: str | None = None
    n: int = Field(1, ge=1)
    note: str | None = None


class VetWeekIn(BaseModel):
    week_start: date
    facility_code: str | None = None
    nil: bool = False
    counts: list[VetCountIn] = []
    diagnoses: list[VetDxIn] = []


@router.get("/api/oh/animal/vet/weeks")
def vet_weeks(facility: str | None = None, weeks: int = Query(8, ge=1, le=52), p: Principal = Depends(require(*VET_READ)),
              db: Session = Depends(get_db)):
    fac = facility or A.vet_facility_code()
    rows = db.query(AnimalVetWeek).filter_by(facility_code=fac).order_by(AnimalVetWeek.week_start.desc()).limit(weeks).all()
    vp = config.vet_partner()
    return {"facility_code": fac, "partner": {"name": vp.get("name"), "name_ml": vp.get("name_ml"),
                                              "placeholder": bool(vp.get("placeholder"))},
            "completeness": A.completeness(db, fac, weeks), "weeks": [A.vet_week_dict(db, w) for w in rows]}


@router.get("/api/oh/animal/vet/weeks/{week_start}")
def vet_week(week_start: date, facility: str | None = None, p: Principal = Depends(require(*VET_READ)),
             db: Session = Depends(get_db)):
    ws = A.week_monday(week_start)
    wk = db.query(AnimalVetWeek).filter_by(facility_code=facility or A.vet_facility_code(), week_start=ws).first()
    return A.vet_week_dict(db, wk) if wk else {"week_start": ws.isoformat(), "submitted": False, "counts": [], "diagnoses": []}


@router.post("/api/oh/animal/vet/weeks")
def vet_submit(body: VetWeekIn, p: Principal = Depends(require(*VET_WRITE)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    fac = body.facility_code or A.vet_facility_code()
    try:
        wk = A.save_vet_week(db, fac, body.week_start, body.nil, [c.model_dump() for c in body.counts],
                             [d.model_dump() for d in body.diagnoses], p.username)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return A.vet_week_dict(db, wk)


@router.post("/api/oh/animal/vet/upload")
async def vet_upload(kind: str = Query("counts"), file: UploadFile = File(...), p: Principal = Depends(require(*VET_WRITE)),
                     db: Session = Depends(get_db)):
    if kind not in ("counts", "dx"):
        raise HTTPException(422, "kind must be counts or dx.")
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    try:
        out = A.vet_csv(db, text, kind, p.username)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return out


@router.get("/api/oh/animal/vet/template.csv")
def vet_template(kind: str = Query("counts"), p: Principal = Depends(require(*VET_WRITE))):
    name = "oh_animal_vet_dx.csv" if kind == "dx" else "oh_animal_vet_counts.csv"
    return Response((TEMPLATES / name).read_text(encoding="utf-8"), media_type="text/csv")


if __name__ == "__main__":
    print(run_ingest_job())
