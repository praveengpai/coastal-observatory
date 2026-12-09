"""One Health environment pillar: E1 NIO results intake, E3 coastal and backwater observations, E4 Vibrio / HAB index.
Registered automatically (ext_* module); tables are created by init_db because this module imports them.

  GET  /oh/env                              page (static; data calls are role-checked)
  GET  /api/oh/env/summary                  headline, cards, cells with today's index and drivers, map points (ENV_VIEW)
  GET  /api/oh/env/index?cell=&days=30      daily index series for one cell, or all cells (ENV_VIEW)
  POST /api/oh/env/index/run                recompute today's index now (admin, coordinator, scientist)
  GET  /api/oh/env/obs?cell=&parameter=&days=   coastal observations (ENV_VIEW)
  POST /api/oh/env/obs                      E3 JSON push, list of rows (X-API-Key ingest key, or admin/coordinator/scientist/lab)
  POST /api/oh/env/obs/csv                  E3 CSV upload (same roles as push)
  POST /api/oh/env/obs/satellite/csv        satellite CSV export (date, site, sst_c, chlorophyll_mg_m3), source=satellite
  POST /api/oh/env/nio/results              E1 partner push: JSON list of NIO household results (X-API-Key or user as above)
  POST /api/oh/env/nio/results/csv          E1 CSV upload of results (same path as the push)
  POST /api/oh/env/nio/poll                 run the NIO API poller (if enabled) and the drop folder now (admin, coordinator)
  GET  /api/oh/env/intake                   intake log (ENV_VIEW; not citizens)

An ingest API key (Brain > Connectors) is accepted when its scopes include "oh_env" (or "*"). Header: X-API-Key.
"""
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .brain import connectors
from .db import get_db
from .models import LabResult
from .onehealth import catalogue, env
from .onehealth.common import ENV_VIEW, MANAGERS
from .onehealth.core_tables import SEVERITIES, OhSite
from .onehealth.env_tables import OhEnvIntake, OhEnvObs, VibrioIndex
from .security import Principal, current_user, require

router = APIRouter(tags=["oh-env"])
WEB = Path(__file__).resolve().parent.parent / "web"
PUSH_ROLES = ("admin", "coordinator", "scientist", "lab")
RUN_ROLES = ("admin", "coordinator", "scientist")
KEY_SCOPE = "oh_env"
for _c in ("E1", "E3", "E4"):
    catalogue.set_href(_c, "/oh/env")


def pusher(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """Who is pushing: a Brain ingest API key scoped to oh_env, or a signed-in lab / scientist / admin user."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to oh_env.")
        request.state.username = f"key:{row.id}"
        return f"key:{row.id}"
    p = current_user(request, db)
    if p.role not in PUSH_ROLES:
        raise HTTPException(403, "Your role cannot send results.")
    return p.username


async def _text(file: UploadFile) -> str:
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")


@router.get("/oh/env", include_in_schema=False)
def env_page():
    return FileResponse(WEB / "oh_env.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ push and upload

@router.post("/api/oh/env/nio/results")
def push_results(rows: list[dict] = Body(...), actor: str = Depends(pusher), db: Session = Depends(get_db)):
    res = env.intake_results(db, rows, "push", actor)
    db.commit()
    return res


@router.post("/api/oh/env/nio/results/csv")
async def upload_results(file: UploadFile = File(...), p: Principal = Depends(require(*PUSH_ROLES)),
                         db: Session = Depends(get_db)):
    res = env.intake_results(db, env.read_csv(await _text(file)), "csv", p.username)
    db.commit()
    return res


@router.post("/api/oh/env/obs")
def push_obs(rows: list[dict] = Body(...), actor: str = Depends(pusher), db: Session = Depends(get_db)):
    res = env.intake_obs(db, rows, "push", actor)
    db.commit()
    return res


@router.post("/api/oh/env/obs/csv")
async def upload_obs(file: UploadFile = File(...), p: Principal = Depends(require(*PUSH_ROLES)),
                     db: Session = Depends(get_db)):
    res = env.intake_obs(db, env.read_csv(await _text(file)), "csv", p.username)
    db.commit()
    return res


@router.post("/api/oh/env/obs/satellite/csv")
async def upload_satellite(file: UploadFile = File(...), p: Principal = Depends(require(*PUSH_ROLES)),
                           db: Session = Depends(get_db)):
    res = env.intake_obs(db, env.parse_satellite_csv(await _text(file)), "csv", p.username, "satellite")
    db.commit()
    return res


@router.post("/api/oh/env/nio/poll")
def poll_now(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return {"api": env.poll_nio_api(db), "drop": env.process_drop_folder(db), "satellite": env.fetch_satellite(db)}


# ------------------------------------------------------------------ reading

def _row(r: VibrioIndex, sites: dict) -> dict:
    s = sites.get(r.cell_code)
    conf = next((d["value"] for d in r.drivers or [] if d.get("factor") == "confidence"), None)
    return {"cell_code": r.cell_code, "name": s.name if s else r.cell_code, "name_ml": s.name_ml if s else None,
            "lat": s.lat if s else None, "lon": s.lon if s else None, "placeholder": bool(s.placeholder) if s else False,
            "day": r.day.isoformat(), "score": r.score, "level": r.level, "hab_level": r.hab_level,
            "confidence": conf, "drivers": r.drivers}


@router.get("/api/oh/env/summary")
def summary(p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    today = date.today()
    sites = {s.code: s for s in db.query(OhSite).filter(OhSite.kind == "coastal_cell")}
    rows = db.query(VibrioIndex).filter_by(day=today).order_by(VibrioIndex.cell_code).all()
    cells = [_row(r, sites) for r in rows]
    n_warn = sum(1 for c in cells if SEVERITIES.index(c["level"]) >= 2)
    week = today - timedelta(days=7)
    labs = db.query(LabResult).filter(LabResult.method == env.LAB_METHOD, LabResult.tested_on >= week).all()
    positives = sum(1 for r in labs if r.positive)
    last = db.query(OhEnvIntake).order_by(OhEnvIntake.at.desc()).first()
    worst = max(cells, key=lambda c: c["score"], default=None)
    if cells:
        common = Counter(c["level"] for c in cells).most_common(1)[0][0]
        head = (f"Vibrio risk is {worst['level']} at worst, and {n_warn} of {len(cells)} coastal cells are at warning or "
                f"above today ({today.isoformat()}); most cells are {common}.")
        head_ml = f"ഇന്ന് {len(cells)} തീരദേശ സെല്ലുകളിൽ {n_warn} എണ്ണം മുന്നറിയിപ്പ് നിലയിലോ അതിന് മുകളിലോ ആണ്."
    else:
        head = "No Vibrio index has been computed for today yet."
        head_ml = "ഇന്നത്തെ വിബ്രിയോ സൂചിക ഇതുവരെ കണക്കാക്കിയിട്ടില്ല."
    return {"day": today.isoformat(), "headline": head, "headline_ml": head_ml, "cells": cells,
            "cards": {"cells_total": len(cells), "cells_warning_plus": n_warn, "samples_week": len(labs),
                      "positives_week": positives, "last_intake": last.at.isoformat() if last else None,
                      "last_intake_channel": last.channel if last else None},
            "placeholder": any(c["placeholder"] for c in cells)}


@router.get("/api/oh/env/index")
def index_series(cell: str | None = None, days: int = Query(30, ge=1, le=365),
                 p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    q = db.query(VibrioIndex).filter(VibrioIndex.day >= date.today() - timedelta(days=days))
    if cell:
        q = q.filter(VibrioIndex.cell_code == cell)
    return [{"cell_code": r.cell_code, "day": r.day.isoformat(), "score": r.score, "level": r.level,
             "hab_level": r.hab_level} for r in q.order_by(VibrioIndex.day, VibrioIndex.cell_code)]


@router.post("/api/oh/env/index/run")
def index_run(p: Principal = Depends(require(*RUN_ROLES)), db: Session = Depends(get_db)):
    rows = env.compute_index(db)
    db.commit()
    return {"cells": len(rows), "levels": dict(Counter(r.level for r in rows))}


@router.get("/api/oh/env/obs")
def observations(cell: str | None = None, parameter: str | None = None, days: int = Query(30, ge=1, le=365),
                 p: Principal = Depends(require(*ENV_VIEW)), db: Session = Depends(get_db)):
    q = db.query(OhEnvObs).filter(OhEnvObs.observed_at >= datetime.utcnow() - timedelta(days=days))
    if cell:
        q = q.filter(OhEnvObs.cell_code == cell)
    if parameter:
        q = q.filter(OhEnvObs.parameter == parameter)
    return [{"oh_site_code": o.oh_site_code, "cell_code": o.cell_code, "observed_at": o.observed_at.isoformat(),
             "parameter": o.parameter, "value": o.value, "source": o.source, "qc": o.qc}
            for o in q.order_by(OhEnvObs.observed_at.desc()).limit(2000)]


@router.get("/api/oh/env/intake")
def intake_log(limit: int = Query(50, ge=1, le=500), p: Principal = Depends(require(*ENV_VIEW)),
               db: Session = Depends(get_db)):
    return [{"id": r.id, "at": r.at.isoformat(), "channel": r.channel, "kind": r.kind, "actor": r.actor,
             "rows_ok": r.rows_ok, "rows_rejected": r.rows_rejected, "errors": r.errors}
            for r in db.query(OhEnvIntake).order_by(OhEnvIntake.at.desc(), OhEnvIntake.id.desc()).limit(limit)]
