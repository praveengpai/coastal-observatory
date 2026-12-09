"""H6 nutrition, livelihood and silver economy; X13 economics and equity (docs/W2_LIVELIHOOD.md). Auto-registered.

  GET  /oh/livelihood                              page
  GET  /api/oh/livelihood/summary?days=365         headline, cards, Anganwadi, FIES, fishing, economics, silver (VIEW)
  GET  /api/oh/livelihood/anganwadi?month=         Anganwadi table for a month (VIEW)
  POST /api/oh/livelihood/anganwadi                monthly summary, JSON list (RECORD, or ingest key scope w2_livelihood)
  POST /api/oh/livelihood/anganwadi/csv            same, CSV upload (RECORD)
  POST /api/oh/livelihood/fishing                  fishing days, JSON list (RECORD)
  POST /api/oh/livelihood/fishing/csv              same, CSV upload (RECORD)
  POST /api/oh/livelihood/fies                     FIES responses, JSON list (RECORD)
  POST /api/oh/livelihood/skills                   skills register entries, JSON list (RECORD)
  POST /api/oh/livelihood/profile/csv              household equity profile CSV (RECORD)
  POST /api/oh/livelihood/illness-cost             optional medical / transport split for a report (RECORD)
  POST /api/oh/livelihood/cea                      cost-effectiveness calculator (VIEW)
  POST /api/oh/livelihood/run                      run jobs now (admin, coordinator)
  GET  /api/oh/livelihood/template/{name}          CSV template (anganwadi, fishing, hh_profile)
"""
import csv
import io
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from .brain import connectors
from .db import get_db
from .models import Report
from .onehealth import catalogue
from .onehealth.common import MANAGERS
from .security import Principal, current_user, require
from .wave2 import config as w2config
from .wave2 import livelihood as liv
from .wave2.livelihood_econ import cost_effectiveness
from .wave2.livelihood_tables import LivIllnessCost

router = APIRouter(tags=["w2-livelihood"])
WEB = Path(__file__).resolve().parent.parent / "web"
TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "csv"
RECORD = ("asha", "jphn", "coordinator", "admin", "surveyor")
VIEW = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "jphn", "asha", "ward", "medcol", "surveyor")
KEY_SCOPE = "w2_livelihood"
catalogue.set_href("H6", "/oh/livelihood")
catalogue.set_href("X13", "/oh/livelihood")


def pusher(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """A Brain ingest key scoped w2_livelihood, or a signed-in recording role."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_livelihood.")
        return f"key:{row.id}"
    p = current_user(request, db)
    if p.role not in RECORD:
        raise HTTPException(403, "Your role cannot record this.")
    return p.username


async def _rows(file: UploadFile) -> list[dict]:
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(413, "File too large (2 MB maximum).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")
    return [{(k or "").strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k}
            for r in csv.DictReader(io.StringIO(text))]


@router.get("/oh/livelihood", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_livelihood.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/livelihood/summary")
def summary(days: int = Query(365, ge=7, le=1095), p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    liv.seed_centres(db)
    db.commit()
    return liv.summary(db, date.today(), p.pii, days)


@router.get("/api/oh/livelihood/anganwadi")
def anganwadi(month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"), p: Principal = Depends(require(*VIEW)),
              db: Session = Depends(get_db)):
    return liv.anganwadi_table(db, p.pii, month)


@router.post("/api/oh/livelihood/anganwadi")
def post_anganwadi(rows: list[dict] = Body(...), actor: str = Depends(pusher), db: Session = Depends(get_db)):
    liv.seed_centres(db)
    res = liv.intake_growth(db, rows, "push" if actor.startswith("key:") else "form", actor)
    db.commit()
    return res


@router.post("/api/oh/livelihood/anganwadi/csv")
async def csv_anganwadi(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    liv.seed_centres(db)
    res = liv.intake_growth(db, await _rows(file), "csv", p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/fishing")
def post_fishing(rows: list[dict] = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = liv.intake_fishing(db, rows, "form", p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/fishing/csv")
async def csv_fishing(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = liv.intake_fishing(db, await _rows(file), "csv", p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/fies")
def post_fies(rows: list[dict] = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = liv.intake_fies(db, rows, p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/skills")
def post_skills(rows: list[dict] = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = liv.intake_skills(db, rows, p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/profile/csv")
async def csv_profile(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    res = liv.intake_profile(db, await _rows(file), p.username)
    db.commit()
    return res


@router.post("/api/oh/livelihood/illness-cost")
def post_illness_cost(body: dict = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    iid = str(body.get("instance_id", ""))
    if db.get(Report, iid) is None:
        raise HTTPException(404, "No such report.")
    med, tr = body.get("medical_rs"), body.get("transport_rs")
    if any(v is not None and (not isinstance(v, int) or v < 0) for v in (med, tr)):
        raise HTTPException(422, "Costs are whole rupees, 0 or more.")
    row = db.get(LivIllnessCost, iid) or LivIllnessCost(instance_id=iid)
    db.add(row)
    row.medical_rs, row.transport_rs, row.entered_by = med, tr, p.username
    db.commit()
    return {"ok": True}


@router.post("/api/oh/livelihood/cea")
def cea(body: dict = Body(...), p: Principal = Depends(require(*VIEW))):
    """Cost per case averted and per DALY. daly_per_case may be given, or `condition` picks the placeholder weight."""
    weights = liv.cfg().get("dalys", {}).get("per_case", {})
    daly = body.get("daly_per_case")
    if daly is None:
        daly = weights.get(body.get("condition") or "default", weights.get("default"))
    try:
        res = cost_effectiveness(programme_cost_rs=float(body["programme_cost_rs"]), baseline_cases=float(body["baseline_cases"]),
                                 reduction=float(body["reduction"]), daly_per_case=daly,
                                 saved_per_case_rs=float(body.get("saved_per_case_rs") or 0))
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(422, f"Check the inputs: {e}")
    return {**res, "daly_per_case": daly, "placeholder_weights": "dalys" in w2config.placeholders("livelihood")}


@router.post("/api/oh/livelihood/run")
def run_now(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return liv.run_jobs(db)


@router.get("/api/oh/livelihood/template/{name}")
def template(name: str, p: Principal = Depends(require(*VIEW))):
    if name not in ("anganwadi", "fishing", "hh_profile"):
        raise HTTPException(404, "No such template.")
    f = TEMPLATES / f"w2_livelihood_{name}.csv"
    return PlainTextResponse(f.read_text(encoding="utf-8"), media_type="text/csv")
