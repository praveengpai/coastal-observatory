"""One Health E10 pollution and land use (docs/OH_W3_POLLUTION.md). Registered automatically (ext_* module).
Every GET accepts demo=1 (invented sample data from code, no DB writes, same shape).

  GET  /oh/pollution                              page
  GET  /api/oh/pollution/summary                  headline, cards, signals that would be raised, partners
  GET  /api/oh/pollution/air?days=                readings, daily AQI per station, signals
  POST /api/oh/pollution/air                      JSON list of readings; POST /api/oh/pollution/air/csv  CSV upload
  POST /api/oh/pollution/air/fetch                CPCB / KSPCB CAAQMS connector stub (disabled)
  GET  /api/oh/pollution/waste                    reports and ward hotspot scores;  POST /waste (report)
  POST /api/oh/pollution/waste/{id}/clear         mark cleared (by lsgi or hks)
  GET  /api/oh/pollution/events                   water pollution events and beach litter;  POST /events
  GET  /api/oh/pollution/land                     land-use shares and change table;  POST /land;  POST /land/csv
  GET  /api/oh/pollution/burden                   ward burden score 0-100
  POST /api/oh/pollution/rules/run                recompute air and waste signals now
Record roles: ENV_RECORD + ward. View roles: ENV_VIEW. Ward counts 1-4 are hidden for roles without names.
"""
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue
from .onehealth import w3_pollution as w
from .onehealth.common import ENV_RECORD, ENV_VIEW, suppress
from .onehealth.w3_pollution_tables import OhW3Air, OhW3Event, OhW3Land, OhW3Waste
from .security import Principal, require

router = APIRouter(tags=["one-health-pollution"])
WEB = Path(__file__).resolve().parent.parent / "web"
catalogue.set_href("E10", "/oh/pollution")
RECORD = tuple(dict.fromkeys(ENV_RECORD + ("ward",)))
EVENT_COLS = ("id", "kind", "ward_id", "lat", "lon", "event_date", "severity", "ref", "litter_category", "litter_count",
              "transect_m", "note")


@router.get("/oh/pollution", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_w3_pollution.html", headers={"Cache-Control": "no-store"})


def _dicts(rows, cols) -> list[dict]:
    return [{c: getattr(r, c) for c in cols} for r in rows]


def _air(db, days):
    q = db.query(OhW3Air).filter(OhW3Air.observed_at >= datetime.utcnow() - timedelta(days=days)).order_by(OhW3Air.observed_at)
    return _dicts(q.limit(20000), ("station", "ward_id", "observed_at") + w.POLLUTANTS)


def _waste(db):
    return _dicts(db.query(OhW3Waste).order_by(OhW3Waste.id.desc()).limit(2000),
                  ("id", "ward_id", "lat", "lon", "kind", "size", "near_water", "burning", "status", "reported_on",
                   "cleared_on", "cleared_by", "note"))


def _events(db, days=730):
    q = db.query(OhW3Event).filter(OhW3Event.event_date >= date.today() - timedelta(days=days)).order_by(OhW3Event.event_date.desc())
    return _dicts(q.limit(2000), EVENT_COLS)


def _land(db):
    return _dicts(db.query(OhW3Land).order_by(OhW3Land.ward_id, OhW3Land.year), ("ward_id", "year", "source") + w.CLASSES)


def _data(db, demo: bool, days: int = 60) -> dict:
    if demo:
        return w.demo()
    return {"air": _air(db, days), "waste": _waste(db), "events": _events(db), "land": _land(db)}


def _iso(rows):
    return [{k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in r.items()} for r in rows]


def _signals(d: dict, today: date) -> list[dict]:
    return w.air_signals(w.daily_air(d["air"]), today) + w.waste_signals(d["waste"])


# ------------------------------------------------------------------ air

@router.get("/api/oh/pollution/air")
def air(days: int = Query(30, ge=1, le=365), demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    rows = w.demo()["air"] if demo else _air(db, days)
    for r in rows:
        r.update({k: v for k, v in w.aqi_of(r).items() if k in ("aqi", "category", "complete")})
    daily = w.daily_air(rows)
    for r in daily:
        r["risk"] = w.risk_of(r["category"])
    return {"demo": bool(demo), "readings": _iso(rows[-500:][::-1]), "daily": daily[-300:][::-1],
            "signals": w.air_signals(daily, date.today()), "pollutants": list(w.POLLUTANTS),
            "connector": {"enabled": False, "stations": w.partners()["air_feed"]["stations"]}}


class AirIn(BaseModel):
    station: str = Field(min_length=1, max_length=60)
    observed_at: datetime
    ward_id: int | None = None
    pm25: float | None = Field(None, ge=0, le=5000)
    pm10: float | None = Field(None, ge=0, le=5000)
    no2: float | None = Field(None, ge=0, le=5000)
    so2: float | None = Field(None, ge=0, le=5000)
    o3: float | None = Field(None, ge=0, le=5000)
    co: float | None = Field(None, ge=0, le=5000)


def _store_air(db: Session, rows: list[dict], source: str) -> dict:
    ok, errs = 0, []
    for i, r in enumerate(rows, 1):
        try:
            r = w.parse_air_row({k: ("" if v is None else v) for k, v in r.items()})
            old = db.query(OhW3Air).filter_by(station=r["station"], observed_at=r["observed_at"]).first()
            if old:
                for k, v in r.items():
                    setattr(old, k, v)
            else:
                db.add(OhW3Air(**r, source=source))
            db.flush()
            ok += 1
        except (ValueError, KeyError, TypeError) as e:
            errs.append({"row": i, "reason": str(e)[:100]})
    return {"ok": ok, "rejected": len(errs), "errors": errs[:20]}


def _after_air(db, res):
    res["signals"] = w.run_signals(db, w.air_signals(w.daily_air(_air(db, 14)), date.today()))
    db.commit()
    return res


@router.post("/api/oh/pollution/air")
def add_air(rows: list[AirIn], p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    return _after_air(db, _store_air(db, [r.model_dump(mode="json") for r in rows], "manual"))


async def _text(file: UploadFile) -> str:
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")


@router.post("/api/oh/pollution/air/csv")
async def air_csv(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    return _after_air(db, _store_air(db, w.read_csv(await _text(file)), "csv"))


@router.post("/api/oh/pollution/air/fetch")
def air_fetch(p: Principal = Depends(require("admin", "coordinator")), db: Session = Depends(get_db)):
    """Disabled-by-default stub for the CPCB / KSPCB CAAQMS feed: the URL is blank and the token is read from the
    environment variable named in w3_pollution_partners.json. Nothing is fetched until a partner confirms the feed."""
    cfg = w.partners()["air_feed"]
    if not cfg["enabled"] or not cfg["url"] or not os.environ.get(cfg["token_env"]):
        return {"enabled": False, "fetched": 0, "message": "CAAQMS feed is not configured (placeholder)."}
    return {"enabled": False, "fetched": 0, "message": "Connector not implemented yet."}


# ------------------------------------------------------------------ waste

def _waste_view(rows: list[dict], p: Principal, today: date) -> dict:
    hot = w.waste_hotspots(rows, today)
    for h in hot:
        h["open"], h["cleared"] = suppress(h["open"], p.pii), suppress(h["cleared"], p.pii)
    return {"reports": _iso(rows[:300]), "hotspots": hot, "signals": w.waste_signals(rows),
            "kinds": list(w.WASTE_KINDS), "partner": w.partners()["waste_partner"]}


@router.get("/api/oh/pollution/waste")
def waste(demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    return {"demo": bool(demo), **_waste_view(w.demo()["waste"] if demo else _waste(db), p, date.today())}


class WasteIn(BaseModel):
    ward_id: int = Field(ge=1)
    kind: Literal["plastic", "mixed", "biomedical", "carcass", "e_waste"]
    size: Literal["small", "medium", "large"] = "small"
    near_water: bool = False
    burning: bool = False
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    note: str | None = Field(None, max_length=160)


@router.post("/api/oh/pollution/waste")
def add_waste(r: WasteIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    row = OhW3Waste(**r.model_dump(), reported_by=p.username, reported_on=date.today())
    db.add(row)
    db.flush()
    n = w.run_signals(db, w.waste_signals(_waste(db)))
    db.commit()
    return {"id": row.id, "signals": n}


class ClearIn(BaseModel):
    cleared_by: Literal["lsgi", "hks"] = "lsgi"


@router.post("/api/oh/pollution/waste/{rid}/clear")
def clear_waste(rid: int, c: ClearIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    row = db.get(OhW3Waste, rid)
    if row is None:
        raise HTTPException(404, "Report not found.")
    row.status, row.cleared_by, row.cleared_on = "cleared", c.cleared_by, date.today()
    db.commit()
    return {"id": rid, "status": "cleared"}


# ------------------------------------------------------------------ water events

@router.get("/api/oh/pollution/events")
def events(demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    rows = w.demo()["events"] if demo else _events(db)
    for r in rows:
        r["per_100m"] = w.per_100m(r)
    litter = [r for r in rows if r["kind"] == "beach_litter"]
    return {"demo": bool(demo), "events": _iso(rows), "kinds": list(w.EVENT_KINDS), "litter_categories": list(w.LITTER),
            "litter_per_100m": round(sum(r["per_100m"] or 0 for r in litter) / max(1, len({(r["ward_id"], str(r["event_date"])) for r in litter})), 1)}


class EventIn(BaseModel):
    kind: Literal["oil_spill", "sewage_outfall", "industrial_discharge", "fish_kill_ref", "beach_litter"]
    ward_id: int | None = Field(None, ge=1)
    event_date: date | None = None
    severity: Literal["minor", "moderate", "major"] | None = None
    ref: str | None = Field(None, max_length=40)
    litter_category: Literal["plastic", "fishing_gear", "foam", "rubber", "glass_metal", "cloth", "paper_wood",
                             "medical_sanitary", "other"] | None = None
    litter_count: int | None = Field(None, ge=0, le=1_000_000)
    transect_m: float | None = Field(None, gt=0, le=10000)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    note: str | None = Field(None, max_length=160)


@router.post("/api/oh/pollution/events")
def add_event(e: EventIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    day = e.event_date or date.today()
    if day > date.today():
        raise HTTPException(422, "Date is in the future.")
    if e.kind == "beach_litter" and (e.litter_count is None or not e.transect_m or not e.litter_category):
        raise HTTPException(422, "Beach litter needs category, count and the length surveyed in metres.")
    row = OhW3Event(**{**e.model_dump(), "event_date": day}, reported_by=p.username)
    db.add(row)
    db.commit()
    return {"id": row.id}


# ------------------------------------------------------------------ land use

@router.get("/api/oh/pollution/land")
def land(demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    rows = w.demo()["land"] if demo else _land(db)
    return {"demo": bool(demo), "rows": rows, "changes": w.land_changes(rows), "classes": list(w.CLASSES),
            "product": w.partners()["land_product"]}


def _store_land(db: Session, rows: list[dict]) -> dict:
    ok, errs = 0, []
    for i, r in enumerate(rows, 1):
        try:
            r = w.parse_land_row(r)
            old = db.query(OhW3Land).filter_by(ward_id=r["ward_id"], year=r["year"]).first()
            if old:
                for k, v in r.items():
                    setattr(old, k, v)
            else:
                db.add(OhW3Land(**r))
            db.flush()
            ok += 1
        except (ValueError, KeyError, TypeError) as e:
            errs.append({"row": i, "reason": str(e)[:100]})
    db.commit()
    return {"ok": ok, "rejected": len(errs), "errors": errs[:20]}


class LandIn(BaseModel):
    ward_id: int = Field(ge=1)
    year: int = Field(ge=1980, le=2100)
    mangrove: float = Field(0, ge=0, le=100)
    wetland: float = Field(0, ge=0, le=100)
    builtup: float = Field(0, ge=0, le=100)
    agriculture: float = Field(0, ge=0, le=100)
    aquaculture: float = Field(0, ge=0, le=100)
    water: float = Field(0, ge=0, le=100)
    source: str = Field("manual", max_length=40)


@router.post("/api/oh/pollution/land")
def add_land(r: LandIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = _store_land(db, [r.model_dump()])
    if res["rejected"]:
        raise HTTPException(422, res["errors"][0]["reason"])
    return res


@router.post("/api/oh/pollution/land/csv")
async def land_csv(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    return _store_land(db, w.read_csv(await _text(file)))


# ------------------------------------------------------------------ burden, summary, rules

def _burden(d: dict, p: Principal) -> list[dict]:
    b = w.burden(w.daily_air(d["air"]), d["waste"], d["events"], d["land"], date.today())
    for r in b:
        r["open_waste"] = suppress(sum(1 for x in d["waste"] if x["ward_id"] == r["ward_id"] and x["status"] == "open"), p.pii)
    return b


@router.get("/api/oh/pollution/burden")
def burden(demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    return {"demo": bool(demo), "wards": _burden(_data(db, bool(demo)), p),
            "method": "air 25 + waste 30 + water events 20 + land 25 = 100; Normal under 25, Watch 25-49, Warning 50-74, Alert 75+"}


@router.get("/api/oh/pollution/summary")
def summary(demo: int = 0, p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    d = _data(db, bool(demo))
    b, sig = _burden(d, p), _signals(d, date.today())
    daily = w.daily_air(d["air"])
    latest = max((x["day"] for x in daily), default=None)
    poor = sorted({x["station"] for x in daily if x["day"] == latest and (x["aqi"] or 0) > 200})
    open_w = sum(1 for x in d["waste"] if x["status"] == "open")
    flags = sum(1 for c in w.land_changes(d["land"]) if c["mangrove_flag"])
    top = b[0] if b else None
    if not (d["air"] or d["waste"] or d["events"] or d["land"]):
        head = "No pollution or land-use data has been entered yet. Add readings, reports or land-use shares in the tabs below."
    else:
        head = (f"{len(b)} wards scored; highest burden is ward {top['ward_id']} at {top['score']} ({top['level']}). "
                f"{len(sig)} signal(s) apply, {open_w} open waste report(s), {flags} ward(s) with mangrove loss.") if top else \
            f"{len(sig)} signal(s) apply, {open_w} open waste report(s); not enough data to score wards yet."
    return {"demo": bool(demo), "headline": head, "signals": sig, "partners": w.partners(),
            "cards": {"wards_scored": len(b), "poor_air_stations": len(poor), "open_waste": suppress(open_w, p.pii),
                      "mangrove_flags": flags, "signals": len(sig)}}


@router.post("/api/oh/pollution/rules/run")
def run_rules(p: Principal = Depends(require("admin", "coordinator", "scientist", "lab")), db: Session = Depends(get_db)):
    n = w.run_signals(db, _signals(_data(db, False, 14), date.today()))
    db.commit()
    return {"signals": n}
