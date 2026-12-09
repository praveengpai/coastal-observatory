"""One Health animal-side modules A4 rabies and dog bite, A5 avian influenza watch, A6 leptospirosis reservoirs,
A7 aquaculture and fish health, A10 NADRES forecasts (docs/OH_ZOO.md). Registered automatically (ext_* module).

  GET  /oh/zoo                                  page with tabs Rabies, Bird flu, Leptospirosis, Fish health, NADRES
  --- A4 rabies (people appear only by sticker code; vet sees the animal side and counts, not person details)
  POST /api/oh/zoo/bites                        record an exposure (+ biting animal event, PEP dose schedule)
  GET  /api/oh/zoo/bites                        list exposures (person roles: full; vet: animal side only)
  POST /api/oh/zoo/bites/{id}/dose              record a PEP dose given
  POST /api/oh/zoo/bites/{id}/rig               record rabies immunoglobulin given
  GET  /api/oh/zoo/animals                      biting animals with number exposed and 10-day outcome
  POST /api/oh/zoo/animals/{event_id}/outcome   10-day observation outcome (alive|died|killed|lost), rabid suspect
  GET  /api/oh/zoo/rabies/summary               ward counts by category, PEP completion, dog vaccination coverage
  GET  /api/oh/zoo/rabies/followup              overdue PEP doses (follow-up list)
  --- A5 avian influenza
  GET  /api/oh/zoo/ai/mortality                 ward mortality in 7 days with the alert rule result
  POST /api/oh/zoo/ai/zones                     create 1 km infected / 10 km surveillance zones from an epicentre
  GET  /api/oh/zoo/ai/zones, GET /api/oh/zoo/ai/zones/{id}, POST /api/oh/zoo/ai/zones/{id}/recompute
  POST /api/oh/zoo/ai/contacts, PATCH /api/oh/zoo/ai/contacts/{id}, GET /api/oh/zoo/ai/contacts   10-day fever watch
  --- A6 leptospirosis
  POST /api/oh/zoo/rodent, POST /api/oh/zoo/rodent/upload (CSV), GET /api/oh/zoo/rodent
  GET  /api/oh/zoo/lepto/scores                 ward reservoir scores (documented points)
  --- A7 fish health
  POST /api/oh/zoo/fish-kills, GET /api/oh/zoo/fish-kills
  POST /api/oh/zoo/farms/register, GET /api/oh/zoo/farms
  POST /api/oh/zoo/farms/reports, POST /api/oh/zoo/farms/upload (CSV), GET /api/oh/zoo/farms/reports
  --- A10 NADRES
  POST /api/oh/zoo/nadres (manual rows), POST /api/oh/zoo/nadres/upload (CSV), GET /api/oh/zoo/nadres
  POST /api/oh/zoo/nadres/fetch                 disabled-by-default connector stub
  POST /api/oh/zoo/rules/run                    run every rule now (signals A4 A5 A6 A10)
"""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .brain.engine import looks_personal
from .db import get_db
from .ext_oh_core import ensure_seeded
from .onehealth import catalogue, zoo
from .onehealth.common import ANIMAL_RECORD, ANIMAL_VIEW, suppress
from .onehealth.core_tables import AnimalEvent, OhFacility, OhSignal, OhSite
from .onehealth.zoo_tables import (OhZooAiContact, OhZooAiZone, OhZooBite, OhZooFarm, OhZooFishKill,  # noqa: F401
                                   OhZooNadres, OhZooPepDose, OhZooRodentSurvey)
from .security import Principal, current_user, require

router = APIRouter(tags=["one-health-zoo"])
WEB = Path(__file__).resolve().parent.parent / "web"
for _c in ("A4", "A5", "A6", "A7", "A10"):
    catalogue.set_href(_c, "/oh/zoo")

BITE_RECORD = ("admin", "asha", "jphn", "mo", "doctor")             # people side
BITE_PERSON = ("admin", "doctor", "mo", "jphn", "asha")             # may see sticker codes, body site, PEP detail
ANIMAL_SIDE = ("admin", "vet", "mo", "doctor", "jphn", "asha")      # may record the biting animal's outcome
ZOO_VIEW = tuple(dict.fromkeys(ANIMAL_VIEW + ("ward",)))
ZOO_FIELD = tuple(dict.fromkeys(ANIMAL_RECORD + ("scientist",)))
ZOO_MANAGE = ("admin", "coordinator", "vet", "dso", "mo", "scientist")
RUN_RULES = ("admin", "coordinator", "mo", "dso", "vet")
NADRES_LOAD = ("admin", "coordinator", "vet", "scientist", "dso")


@router.get("/oh/zoo", include_in_schema=False)
def zoo_page():
    return FileResponse(WEB / "oh_zoo.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ helpers
def _txt(v: str | None, n: int = 60) -> str | None:
    """Short free text: refuse anything that looks like a phone number or email (no personal details)."""
    if v is None or v == "":
        return None
    if looks_personal(v):
        raise HTTPException(422, "Free text must not contain phone numbers or email addresses.")
    return v.strip()[:n]


def _code(v: str | None, what: str) -> str | None:
    if v is None or v == "":
        return None
    if not zoo.CODE_RE.match(v):
        raise HTTPException(422, f"{what} must be a sticker code (letters, digits, dashes; no spaces or names).")
    return v


def _bite_full(b: OhZooBite, doses: list[OhZooPepDose], ev: AnimalEvent | None = None) -> dict:
    return {"id": b.id, "person_id": b.person_id, "hh_id": b.hh_id, "ward_id": b.ward_id, "bite_date": b.bite_date,
            "species": b.species, "animal_status": b.animal_status, "animal_vaccinated": b.animal_vaccinated,
            "who_category": b.who_category, "body_site": b.body_site, "animal_event_id": b.animal_event_id,
            "outcome": b.outcome, "outcome_date": b.outcome_date, "pep_schedule": b.pep_schedule,
            "rig_given": b.rig_given, "rig_date": b.rig_date,
            "doses": [{"day": d.day, "due_date": d.due_date, "given": d.given, "given_date": d.given_date}
                      for d in sorted(doses, key=lambda x: x.day)]}


def _bite_animal(b: OhZooBite) -> dict:
    return {"id": b.id, "ward_id": b.ward_id, "bite_date": b.bite_date, "species": b.species,
            "animal_status": b.animal_status, "animal_vaccinated": b.animal_vaccinated,
            "animal_event_id": b.animal_event_id, "outcome": b.outcome, "outcome_date": b.outcome_date}


def _since(days: int) -> date:
    return date.today() - timedelta(days=days)


# ------------------------------------------------------------------ A4 rabies
class DoseGiven(BaseModel):
    day: int
    given_date: date | None = None


class BiteIn(BaseModel):
    ref: str | None = Field(None, max_length=64)
    person_id: str | None = None
    hh_id: str | None = None
    ward_id: int | None = None
    site_code: str | None = Field(None, max_length=8)
    bite_date: date | None = None
    species: Literal["dog", "cat", "other"] = "dog"
    animal_status: Literal["owned", "stray", "wild", "unknown"] = "unknown"
    animal_vaccinated: Literal["yes", "no", "unknown"] = "unknown"
    who_category: Literal["I", "II", "III"]
    body_site: str | None = None
    animal_event_id: int | None = None
    pep_schedule: Literal["id", "im"] | None = None
    pep_start: date | None = None
    rig_given: bool = False
    rig_date: date | None = None
    doses_given: list[DoseGiven] = []
    lat: float | None = None
    lon: float | None = None


@router.post("/api/oh/zoo/bites")
def add_bite(b: BiteIn, p: Principal = Depends(require(*BITE_RECORD)), db: Session = Depends(get_db)):
    if b.ref:
        old = db.query(OhZooBite).filter_by(ref=b.ref).first()
        if old:
            return {"id": old.id, "animal_event_id": old.animal_event_id, "duplicate": True}
    day = b.bite_date or date.today()
    if day > date.today():
        raise HTTPException(422, "Bite date is in the future.")
    ev = None
    if b.animal_event_id is not None:
        ev = db.get(AnimalEvent, b.animal_event_id)
        if ev is None:
            raise HTTPException(404, "Biting animal event not found.")
    else:
        ev = AnimalEvent(kind="dog_bite" if b.species == "dog" else "animal_bite_other",
                         species=b.species if b.species in ("dog", "cat") else "other", n_sick=1,
                         reported_on=day, onset=day, ward_id=b.ward_id, site_code=b.site_code, lat=b.lat, lon=b.lon,
                         source="field", reporter=p.username, reporter_role=p.role,
                         data={"animal_status": b.animal_status, "animal_vaccinated": b.animal_vaccinated})
        db.add(ev)
        db.flush()
    sched = b.pep_schedule or ("id" if b.who_category != "I" else None)
    row = OhZooBite(ref=b.ref, person_id=_code(b.person_id, "person_id"), hh_id=_code(b.hh_id, "hh_id"),
                    ward_id=b.ward_id, site_code=b.site_code, bite_date=day, species=b.species,
                    animal_status=b.animal_status, animal_vaccinated=b.animal_vaccinated, who_category=b.who_category,
                    body_site=_txt(b.body_site, 30), animal_event_id=ev.id, pep_schedule=sched,
                    pep_start=b.pep_start or day, rig_given=b.rig_given, rig_date=b.rig_date if b.rig_given else None,
                    reported_by=p.username, reporter_role=p.role)
    if b.rig_given and row.rig_date is None:
        row.rig_date = day
    if ev.ward_id is None and b.ward_id:
        ev.ward_id = b.ward_id
    db.add(row)
    db.flush()
    zoo.make_doses(db, row)
    for g in b.doses_given:
        d = db.query(OhZooPepDose).filter_by(bite_id=row.id, day=g.day).first()
        if d:
            d.given, d.given_date = True, g.given_date or day
    prior = db.query(OhZooBite).filter(OhZooBite.animal_event_id == ev.id, OhZooBite.id != row.id,
                                       OhZooBite.outcome.isnot(None)).first()
    if prior:
        row.outcome, row.outcome_date = prior.outcome, prior.outcome_date
    zoo.run_bite_rules(db)
    db.commit()
    return {"id": row.id, "animal_event_id": ev.id, "duplicate": False}


@router.get("/api/oh/zoo/bites")
def list_bites(ward: int | None = None, days: int = Query(90, ge=1, le=3650),
               p: Principal = Depends(require(*BITE_PERSON, "vet")), db: Session = Depends(get_db)):
    q = db.query(OhZooBite).filter(OhZooBite.bite_date >= _since(days)).order_by(OhZooBite.bite_date.desc())
    if ward is not None:
        q = q.filter(OhZooBite.ward_id == ward)
    bites = q.limit(500).all()
    if p.role == "vet":
        return {"scope": "animal_side", "bites": [_bite_animal(b) for b in bites]}
    by = defaultdict(list)
    for d in db.query(OhZooPepDose).filter(OhZooPepDose.bite_id.in_([b.id for b in bites] or [0])):
        by[d.bite_id].append(d)
    return {"scope": "full", "bites": [_bite_full(b, by[b.id]) for b in bites]}


@router.post("/api/oh/zoo/bites/{bite_id}/dose")
def give_dose(bite_id: int, g: DoseGiven, p: Principal = Depends(require(*BITE_RECORD)), db: Session = Depends(get_db)):
    d = db.query(OhZooPepDose).filter_by(bite_id=bite_id, day=g.day).first()
    if d is None:
        raise HTTPException(404, "No such dose in this schedule.")
    d.given, d.given_date = True, g.given_date or date.today()
    db.commit()
    return {"ok": True, "day": d.day, "given_date": d.given_date}


class RigIn(BaseModel):
    rig_date: date | None = None


@router.post("/api/oh/zoo/bites/{bite_id}/rig")
def give_rig(bite_id: int, r: RigIn, p: Principal = Depends(require(*BITE_RECORD)), db: Session = Depends(get_db)):
    b = db.get(OhZooBite, bite_id)
    if b is None:
        raise HTTPException(404, "Exposure not found.")
    b.rig_given, b.rig_date = True, r.rig_date or date.today()
    db.commit()
    return {"ok": True}


class OutcomeIn(BaseModel):
    outcome: Literal["alive", "died", "killed", "lost"]
    outcome_date: date | None = None
    rabid_suspect: bool = False


@router.post("/api/oh/zoo/animals/{event_id}/outcome")
def animal_outcome(event_id: int, o: OutcomeIn, p: Principal = Depends(require(*ANIMAL_SIDE)),
                   db: Session = Depends(get_db)):
    ev = db.get(AnimalEvent, event_id)
    if ev is None:
        raise HTTPException(404, "Animal event not found.")
    when = o.outcome_date or date.today()
    bites = db.query(OhZooBite).filter_by(animal_event_id=event_id).all()
    for b in bites:
        b.outcome, b.outcome_date = o.outcome, when
    ev.data = {**(ev.data or {}), "outcome": o.outcome, "outcome_date": when.isoformat()}
    if o.outcome == "died":
        ev.n_dead = max(ev.n_dead or 0, 1)
    if o.rabid_suspect:
        ev.kind = "rabid_suspect"
    db.flush()
    res = zoo.run_bite_rules(db)
    db.commit()
    return {"ok": True, "exposures_updated": len(bites), "rules": res}


@router.get("/api/oh/zoo/animals")
def biting_animals(p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    by = defaultdict(list)
    for b in db.query(OhZooBite).filter(OhZooBite.animal_event_id.isnot(None)):
        by[b.animal_event_id].append(b)
    out = []
    for aid, bs in by.items():
        ev = db.get(AnimalEvent, aid)
        out.append({"animal_event_id": aid, "kind": ev.kind if ev else None, "species": bs[0].species,
                    "animal_status": bs[0].animal_status, "animal_vaccinated": bs[0].animal_vaccinated,
                    "ward_id": bs[0].ward_id, "bite_date": min(x.bite_date for x in bs), "outcome": bs[0].outcome,
                    "n_exposed": suppress(len(bs), p.pii)})
    return {"animals": sorted(out, key=lambda r: r["bite_date"], reverse=True)}


@router.get("/api/oh/zoo/rabies/summary")
def rabies_summary(days: int = Query(90, ge=1, le=3650), p: Principal = Depends(require(*ZOO_VIEW)),
                   db: Session = Depends(get_db)):
    bites = db.query(OhZooBite).filter(OhZooBite.bite_date >= _since(days)).all()
    wards = defaultdict(lambda: {"I": 0, "II": 0, "III": 0})
    for b in bites:
        wards[b.ward_id][b.who_category] += 1
    today = date.today()
    od = defaultdict(set)
    for dose, b in zoo.overdue_doses(db, today):
        od[b.ward_id].add(b.id)
    rows = []
    for w, c in sorted(wards.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
        pc, dv = zoo.pep_completion(db, w), zoo.dog_vaccination_coverage(db, w)
        rows.append({"ward_id": w, "cat_I": suppress(c["I"], p.pii), "cat_II": suppress(c["II"], p.pii),
                     "cat_III": suppress(c["III"], p.pii), "pep_completion_pct": pc["pct"] if p.pii or pc["eligible"] >= 5 else None,
                     "overdue_patients": suppress(len(od.get(w, ())), p.pii), "dog_vaccination_pct": dv["pct"],
                     "dogs": dv["dogs"]})
    died = sum(1 for aid in {b.animal_event_id for b in bites if b.outcome == "died"})
    return {"days": days, "total_exposures": suppress(len(bites), p.pii), "animals_died": died, "wards": rows}


@router.get("/api/oh/zoo/rabies/followup")
def rabies_followup(p: Principal = Depends(require(*BITE_PERSON)), db: Session = Depends(get_db)):
    today = date.today()
    rows = [{"bite_id": b.id, "person_id": b.person_id, "hh_id": b.hh_id, "ward_id": b.ward_id, "day": d.day,
             "due_date": d.due_date, "days_overdue": (today - d.due_date).days, "who_category": b.who_category}
            for d, b in zoo.overdue_doses(db, today)]
    return {"overdue": sorted(rows, key=lambda r: -r["days_overdue"]), "grace_days": zoo.PEP_OVERDUE_GRACE}


# ------------------------------------------------------------------ A5 avian influenza
@router.get("/api/oh/zoo/ai/mortality")
def ai_mortality(p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    rows = zoo.ai_mortality(db)
    return {"window_days": 7, "rule": ">= 10 birds dead or >= 20% of the at-risk flock in a ward in 7 days",
            "wards": rows}


class ZoneIn(BaseModel):
    name: str = Field(max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    animal_event_id: int | None = None
    infected_km: float = Field(1.0, gt=0, le=5)
    surveillance_km: float = Field(10.0, gt=0, le=30)


def _zone_out(z: OhZooAiZone, full: bool) -> dict:
    m = z.members or {}
    out = {"id": z.id, "name": z.name, "lat": z.lat, "lon": z.lon, "infected_km": z.infected_km,
           "surveillance_km": z.surveillance_km, "active": z.active, "created_at": z.created_at,
           "source": "Government of India Action Plan for avian influenza: 1 km infected zone, 10 km surveillance zone"}
    if full:
        out["members"] = m
    else:
        out["summary"] = {k: {"wards": [w["ward_id"] for w in m.get(k, {}).get("wards", [])],
                              "households": m.get(k, {}).get("n_households"),
                              "poultry": m.get(k, {}).get("poultry_total")} for k in ("infected", "surveillance")}
    return out


@router.post("/api/oh/zoo/ai/zones")
def create_zone(z: ZoneIn, p: Principal = Depends(require(*ZOO_MANAGE)), db: Session = Depends(get_db)):
    if z.surveillance_km <= z.infected_km:
        raise HTTPException(422, "Surveillance radius must be larger than the infected radius.")
    row = OhZooAiZone(name=_txt(z.name, 80), lat=z.lat, lon=z.lon, infected_km=z.infected_km,
                      surveillance_km=z.surveillance_km, animal_event_id=z.animal_event_id, created_by=p.username)
    row.members = zoo.compute_zone_members(db, z.lat, z.lon, z.infected_km, z.surveillance_km)
    db.add(row)
    db.commit()
    return _zone_out(row, True)


@router.get("/api/oh/zoo/ai/zones")
def list_zones(p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    return {"zones": [_zone_out(z, False) for z in db.query(OhZooAiZone).order_by(OhZooAiZone.id.desc())]}


@router.get("/api/oh/zoo/ai/zones/{zone_id}")
def get_zone(zone_id: int, p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    z = db.get(OhZooAiZone, zone_id)
    if z is None:
        raise HTTPException(404, "Zone not found.")
    return _zone_out(z, True)


@router.post("/api/oh/zoo/ai/zones/{zone_id}/recompute")
def recompute_zone(zone_id: int, p: Principal = Depends(require(*ZOO_MANAGE)), db: Session = Depends(get_db)):
    z = db.get(OhZooAiZone, zone_id)
    if z is None:
        raise HTTPException(404, "Zone not found.")
    z.members = zoo.compute_zone_members(db, z.lat, z.lon, z.infected_km, z.surveillance_km)
    db.commit()
    return _zone_out(z, True)


class ContactIn(BaseModel):
    person_id: str | None = None
    hh_id: str | None = None
    ward_id: int | None = None
    zone_id: int | None = None
    exposure_date: date | None = None
    fever: bool = False
    swab_sent: bool = False


CONTACT_ROLES = ("admin", "asha", "jphn", "mo", "doctor")


@router.post("/api/oh/zoo/ai/contacts")
def add_contact(c: ContactIn, p: Principal = Depends(require(*CONTACT_ROLES)), db: Session = Depends(get_db)):
    pid, hh = _code(c.person_id, "person_id"), _code(c.hh_id, "hh_id")
    if not (pid or hh):
        raise HTTPException(422, "Give a person sticker code or a household code.")
    d = c.exposure_date or date.today()
    row = OhZooAiContact(person_id=pid, hh_id=hh, ward_id=c.ward_id, zone_id=c.zone_id, exposure_date=d,
                         fever=c.fever, swab_sent=c.swab_sent, watch_until=d + timedelta(days=10),
                         reported_by=p.username)
    db.add(row)
    db.flush()
    zoo.contact_signal(db, row)
    db.commit()
    return {"id": row.id, "watch_until": row.watch_until}


class ContactPatch(BaseModel):
    fever: bool | None = None
    swab_sent: bool | None = None


@router.patch("/api/oh/zoo/ai/contacts/{cid}")
def patch_contact(cid: int, c: ContactPatch, p: Principal = Depends(require(*CONTACT_ROLES)),
                  db: Session = Depends(get_db)):
    row = db.get(OhZooAiContact, cid)
    if row is None:
        raise HTTPException(404, "Contact not found.")
    if c.fever is not None:
        row.fever = c.fever
    if c.swab_sent is not None:
        row.swab_sent = c.swab_sent
    zoo.contact_signal(db, row)
    db.commit()
    return {"ok": True}


@router.get("/api/oh/zoo/ai/contacts")
def list_contacts(p: Principal = Depends(require(*CONTACT_ROLES)), db: Session = Depends(get_db)):
    today = date.today()
    rows = [{"id": c.id, "person_id": c.person_id, "hh_id": c.hh_id, "ward_id": c.ward_id, "zone_id": c.zone_id,
             "exposure_date": c.exposure_date, "fever": c.fever, "swab_sent": c.swab_sent, "watch_until": c.watch_until,
             **zoo.watch_status(c, today)} for c in db.query(OhZooAiContact).order_by(OhZooAiContact.id.desc()).limit(300)]
    return {"contacts": rows}


# ------------------------------------------------------------------ A6 leptospirosis
class RodentIn(BaseModel):
    ref: str | None = Field(None, max_length=64)
    ward_id: int
    site_code: str | None = Field(None, max_length=8)
    survey_date: date | None = None
    method: Literal["trap", "sighting", "burrow"]
    traps_set: int | None = Field(None, ge=0)
    rodents_caught: int = Field(0, ge=0)
    species: str | None = None
    lepto_tested: int | None = Field(None, ge=0)
    lepto_positive: int | None = Field(None, ge=0)


def _add_rodent(db: Session, r: RodentIn, p: Principal) -> bool:
    if r.ref and db.query(OhZooRodentSurvey).filter_by(ref=r.ref).first():
        return False
    if r.method == "trap" and not r.traps_set:
        raise HTTPException(422, "Trap surveys need traps_set.")
    if r.lepto_positive and (r.lepto_tested or 0) < r.lepto_positive:
        raise HTTPException(422, "lepto_positive cannot exceed lepto_tested.")
    db.add(OhZooRodentSurvey(ref=r.ref, ward_id=r.ward_id, site_code=r.site_code,
                             survey_date=r.survey_date or date.today(), method=r.method, traps_set=r.traps_set,
                             rodents_caught=r.rodents_caught, species=_txt(r.species, 40), lepto_tested=r.lepto_tested,
                             lepto_positive=r.lepto_positive, reported_by=p.username))
    return True


@router.post("/api/oh/zoo/rodent")
def add_rodent(r: RodentIn, p: Principal = Depends(require(*ZOO_FIELD)), db: Session = Depends(get_db)):
    new = _add_rodent(db, r, p)
    db.flush()
    zoo.run_lepto_rules(db)
    db.commit()
    return {"added": new}


def _csv_rows(upload: UploadFile) -> list[dict]:
    text = upload.file.read(2_000_000).decode("utf-8-sig", "replace")
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]


def _int(v):
    return int(v) if v not in ("", None) else None


@router.post("/api/oh/zoo/rodent/upload")
def upload_rodent(file: UploadFile = File(...), p: Principal = Depends(require(*ZOO_FIELD)), db: Session = Depends(get_db)):
    added, errs = 0, []
    for i, r in enumerate(_csv_rows(file), start=2):
        try:
            item = RodentIn(ref=r.get("ref") or None, ward_id=int(r["ward_id"]), site_code=r.get("site_code") or None,
                            survey_date=date.fromisoformat(r["survey_date"]) if r.get("survey_date") else None,
                            method=r["method"], traps_set=_int(r.get("traps_set")),
                            rodents_caught=_int(r.get("rodents_caught")) or 0, species=r.get("species") or None,
                            lepto_tested=_int(r.get("lepto_tested")), lepto_positive=_int(r.get("lepto_positive")))
            added += _add_rodent(db, item, p)
        except (KeyError, ValueError, HTTPException) as e:
            errs.append({"line": i, "error": str(getattr(e, "detail", e))[:120]})
    db.flush()
    zoo.run_lepto_rules(db)
    db.commit()
    return {"added": added, "errors": errs}


@router.get("/api/oh/zoo/rodent")
def list_rodent(days: int = Query(90, ge=1, le=3650), p: Principal = Depends(require(*ZOO_VIEW)),
                db: Session = Depends(get_db)):
    rows = db.query(OhZooRodentSurvey).filter(OhZooRodentSurvey.survey_date >= _since(days)) \
        .order_by(OhZooRodentSurvey.survey_date.desc()).limit(500).all()
    return {"surveys": [{"id": s.id, "ward_id": s.ward_id, "survey_date": s.survey_date, "method": s.method,
                         "traps_set": s.traps_set, "rodents_caught": s.rodents_caught, "species": s.species,
                         "lepto_tested": s.lepto_tested, "lepto_positive": s.lepto_positive,
                         "trap_success_pct": round(100 * s.rodents_caught / s.traps_set, 1)
                         if s.method == "trap" and s.traps_set else None} for s in rows]}


@router.get("/api/oh/zoo/lepto/scores")
def lepto_scores(p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    return {"scoring": zoo.lepto_score.__doc__, "wards": zoo.lepto_scores(db)}


# ------------------------------------------------------------------ A7 fish health
class FishKillIn(BaseModel):
    ref: str | None = Field(None, max_length=64)
    oh_site_code: str | None = Field(None, max_length=16)
    lat: float | None = None
    lon: float | None = None
    ward_id: int | None = None
    site_code: str | None = Field(None, max_length=8)
    onset: date | None = None
    est_numbers: int | None = Field(None, ge=0)
    fish_species: str | None = None
    water_colour: str | None = None
    odour: str | None = None
    do_mgl: float | None = Field(None, ge=0, le=25)


@router.post("/api/oh/zoo/fish-kills")
def add_fish_kill(f: FishKillIn, p: Principal = Depends(require(*ZOO_FIELD)), db: Session = Depends(get_db)):
    if not f.oh_site_code and (f.lat is None or f.lon is None):
        raise HTTPException(422, "Give a site code (oh_site_code) or lat and lon.")
    ensure_seeded(db)
    if f.ref:
        old = db.query(AnimalEvent).filter_by(ref=f.ref).first()
        if old:
            return {"animal_event_id": old.id, "duplicate": True}
    if f.oh_site_code and db.get(OhSite, f.oh_site_code) is None:
        raise HTTPException(404, "Unknown oh_site_code.")
    day = f.onset or date.today()
    ev = AnimalEvent(ref=f.ref, kind="fish_kill", species="fish_pond", n_dead=f.est_numbers or 0, onset=day,
                     reported_on=date.today(), oh_site_code=f.oh_site_code, ward_id=f.ward_id, site_code=f.site_code,
                     lat=f.lat, lon=f.lon, source="field", reporter=p.username, reporter_role=p.role)
    db.add(ev)
    db.flush()
    fk = OhZooFishKill(animal_event_id=ev.id, est_numbers=f.est_numbers, fish_species=_txt(f.fish_species),
                       water_colour=_txt(f.water_colour, 30), odour=_txt(f.odour, 30), do_mgl=f.do_mgl)
    db.add(fk)
    zoo.fish_kill_signal(db, ev, fk)
    db.commit()
    return {"animal_event_id": ev.id, "duplicate": False, "cell_code": fk.cell_code, "vibrio_index_level": fk.vibrio_level}


@router.get("/api/oh/zoo/fish-kills")
def list_fish_kills(days: int = Query(180, ge=1, le=3650), p: Principal = Depends(require(*ZOO_VIEW)),
                    db: Session = Depends(get_db)):
    rows = (db.query(AnimalEvent, OhZooFishKill).join(OhZooFishKill, OhZooFishKill.animal_event_id == AnimalEvent.id)
            .filter(AnimalEvent.kind == "fish_kill", AnimalEvent.reported_on >= _since(days))
            .order_by(AnimalEvent.id.desc()).limit(300).all())
    return {"fish_kills": [{"animal_event_id": e.id, "onset": e.onset, "oh_site_code": e.oh_site_code, "lat": e.lat,
                            "lon": e.lon, "ward_id": e.ward_id, "est_numbers": k.est_numbers,
                            "fish_species": k.fish_species, "water_colour": k.water_colour, "odour": k.odour,
                            "do_mgl": k.do_mgl, "cell_code": k.cell_code, "vibrio_index_level": k.vibrio_level}
                           for e, k in rows]}


class FarmRegisterIn(BaseModel):
    code: str = Field(max_length=16)
    name: str = Field(max_length=120)
    ward_id: int | None = None
    lat: float | None = None
    lon: float | None = None


@router.post("/api/oh/zoo/farms/register")
def register_farm(f: FarmRegisterIn, p: Principal = Depends(require("admin", "coordinator", "vet", "scientist")),
                  db: Session = Depends(get_db)):
    if db.get(OhFacility, f.code):
        raise HTTPException(409, "Farm code already exists.")
    db.add(OhFacility(code=f.code, kind="aquaculture_farm", name=_txt(f.name, 120) or f.code, ward_id=f.ward_id,
                      lat=f.lat, lon=f.lon))
    db.commit()
    return {"code": f.code}


@router.get("/api/oh/zoo/farms")
def list_farms(p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    return {"farms": [{"code": f.code, "name": f.name, "ward_id": f.ward_id, "lat": f.lat, "lon": f.lon}
                      for f in db.query(OhFacility).filter_by(kind="aquaculture_farm", active=True).order_by(OhFacility.code)]}


class FarmReportIn(BaseModel):
    ref: str | None = Field(None, max_length=64)
    farm_code: str
    species: Literal["shrimp", "fish"]
    report_date: date | None = None
    disease_suspected: str | None = None
    mortality_pct: float | None = Field(None, ge=0, le=100)
    antibiotic_used: bool | None = None
    antibiotic_name: str | None = None


def _add_farm_report(db: Session, r: FarmReportIn, p: Principal) -> OhZooFarm | None:
    if r.ref and db.query(OhZooFarm).filter_by(ref=r.ref).first():
        return None
    fac = db.get(OhFacility, r.farm_code)
    if fac is None or fac.kind != "aquaculture_farm":
        raise HTTPException(404, "Unknown farm code (register the farm first).")
    day = r.report_date or date.today()
    ev = AnimalEvent(kind="shrimp_disease" if r.species == "shrimp" else "sick_animal",
                     species="shrimp" if r.species == "shrimp" else "fish_pond", facility_code=fac.code,
                     ward_id=fac.ward_id, lat=fac.lat, lon=fac.lon, onset=day, reported_on=day, source="field",
                     reporter=p.username, reporter_role=p.role, signs=None,
                     data={"disease_suspected": r.disease_suspected, "mortality_pct": r.mortality_pct})
    db.add(ev)
    db.flush()
    row = OhZooFarm(ref=r.ref, farm_code=fac.code, species=r.species, report_date=day,
                    disease_suspected=_txt(r.disease_suspected, 30), mortality_pct=r.mortality_pct,
                    antibiotic_used=r.antibiotic_used,
                    antibiotic_name=_txt(r.antibiotic_name, 60) if r.antibiotic_used else None,
                    animal_event_id=ev.id, reported_by=p.username)
    db.add(row)
    db.flush()
    zoo.farm_signal(db, row)
    return row


@router.post("/api/oh/zoo/farms/reports")
def add_farm_report(r: FarmReportIn, p: Principal = Depends(require(*ZOO_FIELD)), db: Session = Depends(get_db)):
    row = _add_farm_report(db, r, p)
    db.commit()
    return {"id": row.id if row else None, "duplicate": row is None}


def _tri(v):
    v = (v or "").strip().lower()
    return True if v in ("1", "yes", "y", "true") else False if v in ("0", "no", "n", "false") else None


@router.post("/api/oh/zoo/farms/upload")
def upload_farm(file: UploadFile = File(...), p: Principal = Depends(require(*ZOO_FIELD)), db: Session = Depends(get_db)):
    added, errs = 0, []
    for i, r in enumerate(_csv_rows(file), start=2):
        try:
            item = FarmReportIn(ref=r.get("ref") or None, farm_code=r["farm_code"], species=r["species"],
                                report_date=date.fromisoformat(r["report_date"]) if r.get("report_date") else None,
                                disease_suspected=r.get("disease_suspected") or None,
                                mortality_pct=float(r["mortality_pct"]) if r.get("mortality_pct") else None,
                                antibiotic_used=_tri(r.get("antibiotic_used")),
                                antibiotic_name=r.get("antibiotic_name") or None)
            added += 1 if _add_farm_report(db, item, p) else 0
        except (KeyError, ValueError, HTTPException) as e:
            errs.append({"line": i, "error": str(getattr(e, "detail", e))[:120]})
    db.commit()
    return {"added": added, "errors": errs}


@router.get("/api/oh/zoo/farms/reports")
def list_farm_reports(days: int = Query(365, ge=1, le=3650), p: Principal = Depends(require(*ZOO_VIEW)),
                      db: Session = Depends(get_db)):
    rows = db.query(OhZooFarm).filter(OhZooFarm.report_date >= _since(days)).order_by(OhZooFarm.report_date.desc()).limit(300).all()
    used = sum(1 for r in rows if r.antibiotic_used)
    return {"reports": [{"id": r.id, "farm_code": r.farm_code, "species": r.species, "report_date": r.report_date,
                         "disease_suspected": r.disease_suspected, "mortality_pct": r.mortality_pct,
                         "antibiotic_used": r.antibiotic_used, "antibiotic_name": r.antibiotic_name} for r in rows],
            "antibiotic_use": {"reports": len(rows), "used": used}}


# ------------------------------------------------------------------ A10 NADRES
class NadresRow(BaseModel):
    district: str = Field(max_length=40)
    month: str
    disease: str = Field(max_length=60)
    risk_level: str


@router.post("/api/oh/zoo/nadres")
def add_nadres(rows: list[NadresRow], p: Principal = Depends(require(*NADRES_LOAD)), db: Session = Depends(get_db)):
    lines = "district,month,disease,risk_level\n" + "\n".join(
        ",".join('"' + v.replace('"', '""') + '"' for v in (r.district, r.month, r.disease, r.risk_level)) for r in rows)
    parsed, errs = zoo.parse_nadres_csv(lines)
    n = zoo.upsert_nadres(db, parsed, "manual")
    sig = zoo.run_nadres_rules(db)
    db.commit()
    return {"saved": n, "errors": errs, "signals": sig}


@router.post("/api/oh/zoo/nadres/upload")
def upload_nadres(file: UploadFile = File(...), p: Principal = Depends(require(*NADRES_LOAD)),
                  db: Session = Depends(get_db)):
    text = file.file.read(2_000_000).decode("utf-8-sig", "replace")
    parsed, errs = zoo.parse_nadres_csv(text)
    n = zoo.upsert_nadres(db, parsed, "csv")
    sig = zoo.run_nadres_rules(db)
    db.commit()
    return {"saved": n, "errors": errs, "signals": sig}


@router.get("/api/oh/zoo/nadres")
def list_nadres(all_districts: bool = False, p: Principal = Depends(require(*ZOO_VIEW)), db: Session = Depends(get_db)):
    cfg = zoo.nadres_cfg()
    dists = zoo.configured_districts()
    q = db.query(OhZooNadres).filter(OhZooNadres.month >= date.today().replace(day=1) - timedelta(days=62))
    if dists and not all_districts:
        q = q.filter(OhZooNadres.district.in_(dists))
    rows = q.order_by(OhZooNadres.month, OhZooNadres.district, OhZooNadres.disease).limit(1000).all()
    return {"districts": dists, "placeholder": bool(cfg.get("placeholder")), "enabled": bool(cfg.get("enabled")),
            "source_note": "ICAR-NIVEDI NADRES v2 publishes monthly district-level livestock disease risk forecasts "
                           "(bulletins and web portal); enter or upload them here.",
            "forecasts": [{"district": r.district, "month": r.month, "disease": r.disease, "risk_level": r.risk_level,
                           "sentinel_relevant": zoo.sentinel_relevant(r.disease), "source": r.source} for r in rows]}


@router.post("/api/oh/zoo/nadres/fetch")
def fetch_nadres(p: Principal = Depends(require(*NADRES_LOAD)), db: Session = Depends(get_db)):
    try:
        res = zoo.fetch_nadres(db)
    except OSError as e:
        raise HTTPException(502, f"NADRES fetch failed: {e.__class__.__name__}")
    res["signals"] = zoo.run_nadres_rules(db)
    db.commit()
    return res


@router.post("/api/oh/zoo/rules/run")
def run_rules(p: Principal = Depends(require(*RUN_RULES)), db: Session = Depends(get_db)):
    res = zoo.run_all_rules(db)
    db.commit()
    return res
