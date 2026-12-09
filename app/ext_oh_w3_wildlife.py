"""One Health A9 wildlife and biodiversity interface (docs/OH_W3_WILDLIFE.md). Registered automatically (ext_* module).

  GET  /oh/wildlife                          page; add ?demo=1 for invented sample data
  GET  /api/oh/w3/wildlife/meta              groups, condition codes, placeholder sites and agencies, connector stubs
  GET  /api/oh/w3/wildlife/summary           headline, cards, rule text, map points (?days=&demo=1)
  GET/POST /api/oh/w3/wildlife/reports       mortality and sick-animal reports (bird cluster and bat rules raise signals)
  GET/POST /api/oh/w3/wildlife/strandings    marine stranding register (condition code 1-5)
  GET/POST /api/oh/w3/wildlife/birds         waterbird counts at sites; GET .../birds/trend for the seasonal trend
  GET/POST /api/oh/w3/wildlife/roosts        bat roost visits (dead bats or human contact raise a Nipah awareness signal)
  GET/POST /api/oh/w3/wildlife/habitats      mangrove and habitat sites (light register; E10 owns land-use change)
  GET  /api/oh/w3/wildlife/darwincore.csv    Darwin Core occurrence export (not citizens)
Record: admin, coordinator, vet, scientist, surveyor, citizen (citizen sees only own). Habitats: admin, coordinator,
vet, scientist. View: ANIMAL_VIEW + scientist.
"""
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .brain.engine import looks_personal
from .db import get_db
from .onehealth import catalogue, w3_wildlife as w
from .onehealth.common import ANIMAL_VIEW
from .onehealth.w3_wildlife_tables import (OhW3BirdCount, OhW3Habitat, OhW3RoostObs,  # noqa: F401
                                           OhW3Stranding, OhW3WildReport)
from .security import Principal, require

router = APIRouter(tags=["one-health-wildlife"])
WEB = Path(__file__).resolve().parent.parent / "web"
catalogue.set_href("A9", "/oh/wildlife")

RECORD = ("admin", "coordinator", "vet", "scientist", "surveyor", "citizen")
HABITAT_RECORD = ("admin", "coordinator", "vet", "scientist")
VIEW = tuple(dict.fromkeys(ANIMAL_VIEW + ("scientist", "citizen", "surveyor")))
EXPORT = tuple(dict.fromkeys(ANIMAL_VIEW + ("scientist",)))
Lat = Field(None, ge=-90, le=90)
Lon = Field(None, ge=-180, le=180)
Txt = Field(None, max_length=80)


def _clean(*vals):
    for v in vals:
        if v and looks_personal(v):
            raise HTTPException(422, "Free text must not contain phone numbers or email addresses.")


def _save(db: Session, row, p: Principal, rules) -> dict:
    row.reporter, row.reporter_role = p.username, p.role
    db.add(row)
    db.flush()
    raised = rules(db, row) if rules else []
    db.commit()
    return {"saved": True, "id": row.id, "signals": raised}


@router.get("/oh/wildlife", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_w3_wildlife.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/w3/wildlife/meta")
def meta(p: Principal = Depends(require(*VIEW))):
    pr = w.partners()
    return {"groups": w.GROUPS, "strand_groups": w.STRAND_GROUPS, "conditions": w.CONDITIONS, "placeholder": True,
            "wetland_sites": pr["wetland_sites"], "bat_roosts": pr["bat_roosts"], "habitat_sites": pr["habitat_sites"],
            "agencies": pr["agencies"], "connectors": pr["connectors"], "can_record_habitat": p.role in HABITAT_RECORD,
            "can_export": p.role in EXPORT}


def _days(days: int = Query(365, ge=1, le=3650)) -> int:
    return days


@router.get("/api/oh/w3/wildlife/summary")
def summary(days: int = Depends(_days), demo: int = 0, p: Principal = Depends(require(*VIEW)),
            db: Session = Depends(get_db)):
    d = bool(demo)
    f = lambda k: w.fetch(db, k, p, days, d)  # noqa: E731
    return w.summary(f("reports"), f("strandings"), f("birds"), f("roosts"), f("habitats"), p.pii, days) | {"demo": d}


# ------------------------------------------------------------------ 1 reports
class ReportIn(BaseModel):
    event_date: date | None = None
    species_group: Literal["wild_bird", "migratory_waterbird", "bat", "marine_mammal", "sea_turtle", "fish_other"]
    species_name: str | None = Txt
    scientific_name: str | None = Txt
    count_dead: int = Field(0, ge=0, le=100000)
    count_sick: int = Field(0, ge=0, le=100000)
    bat_contact: bool = False
    lat: float | None = Lat
    lon: float | None = Lon
    ward_id: int | None = None
    site_name: str | None = Txt
    notes: str | None = Field(None, max_length=200)


@router.post("/api/oh/w3/wildlife/reports")
def add_report(b: ReportIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    if b.count_dead + b.count_sick == 0 and not b.bat_contact:
        raise HTTPException(422, "Give the number of dead or sick animals, or mark a human-bat contact.")
    if (b.lat is None) != (b.lon is None):
        raise HTTPException(422, "Give both latitude and longitude, or neither.")
    _clean(b.species_name, b.scientific_name, b.site_name, b.notes)
    day = b.event_date or date.today()
    if day > date.today():
        raise HTTPException(422, "The date cannot be in the future.")
    row = OhW3WildReport(**b.model_dump(exclude={"event_date"}), event_date=day)
    return _save(db, row, p, w.evaluate_report)


# ------------------------------------------------------------------ 2 strandings
class StrandingIn(BaseModel):
    event_date: date | None = None
    taxon_group: Literal["cetacean", "dugong", "turtle"]
    species_name: str | None = Txt
    scientific_name: str | None = Txt
    condition_code: int = Field(ge=1, le=5)
    individuals: int = Field(1, ge=1, le=1000)
    lat: float | None = Lat
    lon: float | None = Lon
    ward_id: int | None = None
    site_name: str | None = Txt
    samples_taken: bool = False
    sample_types: str | None = Txt
    partner_code: str | None = Field(None, max_length=16)
    notes: str | None = Field(None, max_length=200)


@router.post("/api/oh/w3/wildlife/strandings")
def add_stranding(b: StrandingIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    _clean(b.species_name, b.scientific_name, b.site_name, b.sample_types, b.notes)
    if b.partner_code and b.partner_code not in {a["code"] for a in w.partners()["agencies"]}:
        raise HTTPException(422, "Unknown partner agency code (see /api/oh/w3/wildlife/meta).")
    return _save(db, OhW3Stranding(**b.model_dump(exclude={"event_date"}), event_date=b.event_date or date.today()), p, None)


# ------------------------------------------------------------------ 3 bird counts
class BirdIn(BaseModel):
    count_date: date | None = None
    site_code: str = Field(max_length=16)
    species_name: str = Field(max_length=80)
    scientific_name: str | None = Txt
    count: int = Field(ge=0, le=10_000_000)


@router.post("/api/oh/w3/wildlife/birds")
def add_bird(b: BirdIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    if b.site_code not in {s["code"] for s in w.partners()["wetland_sites"]}:
        raise HTTPException(422, "Unknown wetland site code (see /api/oh/w3/wildlife/meta).")
    _clean(b.species_name, b.scientific_name)
    return _save(db, OhW3BirdCount(**b.model_dump(exclude={"count_date"}), count_date=b.count_date or date.today()), p, None)


@router.get("/api/oh/w3/wildlife/birds/trend")
def bird_trend(days: int = Query(730, ge=1, le=3650), demo: int = 0, p: Principal = Depends(require(*VIEW)),
               db: Session = Depends(get_db)):
    return w.bird_trend(w.fetch(db, "birds", p, days, bool(demo))) | {"demo": bool(demo)}


# ------------------------------------------------------------------ 4 roosts
class RoostIn(BaseModel):
    visit_date: date | None = None
    roost_code: str = Field(max_length=16)
    species_name: str | None = Txt
    approx_count: int | None = Field(None, ge=0, le=10_000_000)
    dead_count: int = Field(0, ge=0, le=100000)
    disturbance: Literal["none", "low", "high"] = "none"
    human_contacts: int = Field(0, ge=0, le=1000)
    lat: float | None = Lat
    lon: float | None = Lon
    ward_id: int | None = None
    notes: str | None = Field(None, max_length=200)


@router.post("/api/oh/w3/wildlife/roosts")
def add_roost(b: RoostIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    if b.roost_code not in {s["code"] for s in w.partners()["bat_roosts"]}:
        raise HTTPException(422, "Unknown roost code (see /api/oh/w3/wildlife/meta).")
    _clean(b.species_name, b.notes)
    return _save(db, OhW3RoostObs(**b.model_dump(exclude={"visit_date"}), visit_date=b.visit_date or date.today()), p,
                 w.evaluate_roost)


# ------------------------------------------------------------------ 5 habitats
class HabitatIn(BaseModel):
    code: str = Field(max_length=16)
    name: str = Field(max_length=80)
    kind: Literal["mangrove", "wetland", "mudflat", "other"] = "mangrove"
    area_ha: float | None = Field(None, ge=0, le=1_000_000)
    condition: Literal["good", "fair", "poor", "degraded"] = "fair"
    lat: float | None = Lat
    lon: float | None = Lon
    ward_id: int | None = None
    assessed_on: date | None = None
    notes: str | None = Field(None, max_length=200)


@router.post("/api/oh/w3/wildlife/habitats")
def add_habitat(b: HabitatIn, p: Principal = Depends(require(*HABITAT_RECORD)), db: Session = Depends(get_db)):
    _clean(b.name, b.notes)
    row = db.query(OhW3Habitat).filter_by(code=b.code).first()
    if row is None:
        return _save(db, OhW3Habitat(**b.model_dump()), p, None)
    for k, v in b.model_dump().items():
        setattr(row, k, v)
    db.commit()
    return {"saved": True, "id": row.id, "signals": []}


def _lister(kind: str):
    @router.get(f"/api/oh/w3/wildlife/{kind}", name=f"list_{kind}")
    def _list(days: int = Depends(_days), demo: int = 0, p: Principal = Depends(require(*VIEW)),
              db: Session = Depends(get_db)):
        rows = w.fetch(db, kind, p, days, bool(demo))
        if kind == "birds":
            for r in rows:
                r["season"] = w.season(r["count_date"])
        return {"demo": bool(demo), "rows": rows}
    return _list


for _k in w.KINDS:
    _lister(_k)


# ------------------------------------------------------------------ 6 Darwin Core
@router.get("/api/oh/w3/wildlife/darwincore.csv")
def darwincore(days: int = Query(3650, ge=1, le=36500), demo: int = 0, p: Principal = Depends(require(*EXPORT)),
               db: Session = Depends(get_db)):
    d = bool(demo)
    rows = w.dwc_rows(*(w.fetch(db, k, p, days, d) for k in ("reports", "strandings", "birds", "roosts")))
    return Response(w.dwc_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="wildlife_darwincore.csv"'})
