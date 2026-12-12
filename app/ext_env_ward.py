"""Ward air quality and environment dashboard (docs/ENV_WARD_DASHBOARD.md). Registered automatically (ext_* module);
switched by the profile key modules.env_ward.

  GET  /environment                    the dashboard page
  GET  /api/env/ward-dashboard         wards (area, air, household environment, waste, weather, satellite, score),
                                       daily series, all-ward median, AOD vs PM2.5 pairs, KPIs, insights
  GET  /api/env/sources                which data comes from satellites / public systems and which from the field
  POST /api/env/remote/csv             upload ward-day satellite values (ward_id, date, indicator, value, source)

Every GET takes days= (7-365), ward= and demo=1 (invented sample data from code, never written to the database),
plus the analysis-engine filters for the household part. Only ward totals leave the server: no household points,
and a ward with fewer than 5 surveyed houses shows no household rates. Air readings are read from oh_w3_air (E10)
and weather from w2_climate_obs (E6); when those modules are off the dashboard says so instead of failing.
"""
import csv
import io
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import profile as P
from .db import get_db
from .environment import ward_env as E
from .environment.tables import EnvwRemote
from .ext_analysis import _filtered
from .security import Principal, require

router = APIRouter(tags=["environment-ward-dashboard"])
WEB = Path(__file__).resolve().parent.parent / "web"
KEY = "env_ward"
VIEW = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol", "jphn", "asha", "lab", "ward", "vet")
UPLOAD = ("admin", "coordinator", "scientist", "lab")
MAX_ROWS = 50000


def _cfg() -> dict:
    return E.cfg_from(P.get("standards.air", {}), P.get(f"modules.{KEY}.settings", {}))


def _air(db: Session, since: datetime) -> tuple[list[dict], bool]:
    try:
        from .onehealth.w3_pollution_tables import OhW3Air
        q = db.query(OhW3Air).filter(OhW3Air.observed_at >= since, OhW3Air.ward_id.isnot(None)).limit(200000)
        return [{"station": r.station, "ward_id": r.ward_id, "observed_at": r.observed_at,
                 **{p: getattr(r, p) for p in E.POLLUTANTS}} for r in q], True
    except Exception:            # pollution module off in this profile: no table
        db.rollback()
        return [], False


def _weather(db: Session, since: date) -> tuple[list[dict], bool]:
    try:
        from .wave2.climate_tables import ClimateObs
        q = db.query(ClimateObs).filter(ClimateObs.day >= since).limit(200000)
        return [{"ward_id": r.ward_id, "day": r.day, "rain_mm": r.rain_mm, "tmax_c": r.tmax_c, "tmin_c": r.tmin_c,
                 "rh_pct": r.rh_pct} for r in q], True
    except Exception:
        db.rollback()
        return [], False


def _waste(db: Session) -> list[dict]:
    try:
        from .onehealth.w3_pollution_tables import OhW3Waste
        return [{"ward_id": w.ward_id, "kind": w.kind, "size": w.size, "near_water": w.near_water, "burning": w.burning,
                 "status": w.status, "reported_on": w.reported_on} for w in db.query(OhW3Waste).limit(5000)]
    except Exception:
        db.rollback()
        return []


def _remote(db: Session, since: date) -> list[dict]:
    return [{"ward_id": r.ward_id, "day": r.day, "indicator": r.indicator, "value": r.value, "source": r.source}
            for r in db.query(EnvwRemote).filter(EnvwRemote.day >= since).limit(200000)]


@router.get("/environment", include_in_schema=False)
def page():
    return FileResponse(WEB / "env_ward.html", headers={"Cache-Control": "no-store"})


@router.get("/api/env/ward-dashboard")
def dashboard(request: Request, days: int = Query(90, ge=7, le=365), p: Principal = Depends(require(*VIEW)),
              db: Session = Depends(get_db)):
    frame, demo_on = _filtered(request, db, p)
    today = date.today()
    start = today - timedelta(days=days - 1)
    feeds = {}
    if demo_on:
        d = E.demo(frame, today, days)
        air, weather, remote, waste = d["air"], d["weather"], d["remote"], d["waste"]
        feeds = {"air": True, "weather": True}
    else:
        air, feeds["air"] = _air(db, datetime.combine(start, datetime.min.time()))
        weather, feeds["weather"] = _weather(db, start)
        remote, waste = _remote(db, start), _waste(db)
    out = E.build(frame, air, weather, remote, waste, _cfg(), today, days)
    ward = request.query_params.get("ward")
    if ward:      # the frame is already cut to the ward; cut the other feeds' wards too
        keep = {w.strip() for w in ward.split(",")}
        out["wards"] = [w for w in out["wards"] if str(w["ward_id"]) in keep]
        out["series"] = {k: v for k, v in out["series"].items() if str(k) in keep}
    out.update(demo=demo_on, feeds=feeds, role=p.role, profile=P.get("deployment.name", ""),
               offer_demo=not demo_on and out["coverage"]["air"] == 0)
    return out


@router.get("/api/env/sources")
def sources(p: Principal = Depends(require(*VIEW))):
    s = P.get(f"modules.{KEY}.settings", {}) or {}
    return {"remote": s.get("remote_sources", []), "field": s.get("field_collection", []),
            "public_ground": s.get("public_ground", []), "note": s.get("sources_note", ""),
            "indicators": E.INDICATOR_LABEL}


@router.post("/api/env/remote/csv")
async def upload_remote(file: UploadFile = File(...), p: Principal = Depends(require(*UPLOAD)), db: Session = Depends(get_db)):
    raw = await file.read()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB at most).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "Save the file as UTF-8 CSV.")
    rows, errors = [], []
    for i, r in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        if i > MAX_ROWS:
            errors.append({"line": i, "error": f"only the first {MAX_ROWS} rows are read"})
            break
        try:
            rows.append(E.parse_remote_row({(k or "").strip().lower(): v for k, v in r.items()}))
        except ValueError as e:
            errors.append({"line": i, "error": str(e)})
    added = updated = 0
    for r in rows:
        hit = db.query(EnvwRemote).filter_by(ward_id=r["ward_id"], day=r["day"], indicator=r["indicator"], source=r["source"]).first()
        if hit:
            hit.value = r["value"]
            updated += 1
        else:
            db.add(EnvwRemote(**r, created_by=p.username))
            added += 1
    db.commit()
    return {"added": added, "updated": updated, "errors": errors[:50], "error_count": len(errors)}
