"""X5 epidemic engine Phases 2-3: forecasts, anomaly flags, stock check, Q&A, learning model (docs/W2_FORECAST.md).
Experimental; roles dso, scientist, mo (view), admin. Registered automatically (ext_* module).

  GET  /oh/forecast                           page
  GET  /api/w2/forecast/meta                  role abilities, diseases, units, placeholders, sentinel context
  GET  /api/w2/forecast/series?unit=&disease= history + forecast with intervals for the chart
  GET  /api/w2/forecast/forecasts             latest forecasts (all units)
  GET  /api/w2/forecast/anomalies             anomaly flags of the latest week
  POST /api/w2/forecast/run                   run forecasts + flags now (admin, dso, scientist)
  GET  /api/w2/forecast/stock/check           forecast-driven shortfall check
  GET  /api/w2/forecast/stock                 stock list;  PUT same path: upsert rows (admin, mo, dso, coordinator)
  POST /api/w2/forecast/qa                    question -> answer (ward-level aggregates only)
  GET  /api/w2/forecast/learning/gate         data sufficiency;  GET /learning/output: approved models only
  GET  /api/w2/forecast/models                registry;  POST /models/train (admin, scientist);
                                              POST /models/{id}/decide  (DSO approves or rejects)
  GET  /api/w2/forecast/accuracy?quarter=     MAE, coverage, flag sensitivity / PPV
  GET/POST /api/w2/forecast/reviews           quarterly reviews (scientist writes); POST /reviews/{id}/ack (DSO)
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import epidemic_rules as rules
from .db import get_db
from .onehealth import catalogue
from .onehealth.common import suppress
from .security import Principal, require
from .wave2 import config
from .wave2 import forecast as fc
from .wave2 import forecast_ops as ops
from .wave2 import forecast_qa as qa
from .wave2.forecast_tables import FcAnomaly, FcForecast, FcModel, FcReview, FcStock  # noqa: F401 (tables)

router = APIRouter(tags=["w2-forecast"])
WEB = Path(__file__).resolve().parent.parent / "web"
VIEW = ("admin", "dso", "scientist", "mo")
RUN = ("admin", "dso", "scientist")
STOCK_EDIT = ("admin", "mo", "dso", "coordinator")
SCI = ("admin", "scientist")
catalogue.set_href("X5", "/oh/forecast")


def _qa_roles() -> tuple:
    return tuple(config.load("forecast").get("qa", {}).get("roles", VIEW))


@router.get("/oh/forecast", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_forecast.html", headers={"Cache-Control": "no-store"})


def _tbc() -> list[str]:
    return config.placeholders("forecast")


@router.get("/api/w2/forecast/meta")
def meta(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    origin = db.query(FcForecast.origin_week).order_by(FcForecast.origin_week.desc()).first()
    units = []
    if origin:
        for key, lvl in db.query(FcForecast.unit_key, FcForecast.level).filter_by(origin_week=origin[0]).distinct():
            units.append({"unit": key, "level": lvl, "label": fc.unit_label(db, key)})
    r = p.role
    return {"role": r, "names": p.pii, "experimental": True, "placeholders": _tbc(), "tbc": bool(_tbc()),
            "origin_week": origin[0].isoformat() if origin else None,
            "units": sorted(units, key=lambda u: (u["level"], u["label"])),
            "diseases": [{"code": d, "en": rules.DISEASES[d][0], "ml": rules.DISEASES[d][1]}
                         for d in rules.diseases(db)["codes"]],
            "can": {"run": r in RUN, "stock_edit": r in STOCK_EDIT, "qa": r in _qa_roles(), "train": r in SCI,
                    "approve_model": r == "dso", "review_write": r in SCI, "review_ack": r == "dso"},
            "stock_items": list(ops.stock_items().values()), "llm_enabled": bool(config.load("forecast").get("llm", {}).get("enabled")),
            "sentinel": fc.sentinel_weekly(db)}


def _hide(n, p: Principal):
    return suppress(int(n), p.pii) if n is not None else None


def _fview(r: FcForecast, p: Principal, label: str) -> dict:
    hidden = not p.pii and r.hi < qa.SMALL
    return {"unit": r.unit_key, "label": label, "level": r.level, "disease": r.disease, "horizon": r.horizon,
            "origin_week": r.origin_week.isoformat(), "target_week": r.target_week.isoformat(),
            "mean": None if hidden else r.mean, "lo": None if hidden else r.lo, "hi": None if hidden else r.hi,
            "small": hidden, "interval": r.interval, "model": r.model, "reason": r.reason,
            "observed": _hide(r.observed, p)}


@router.get("/api/w2/forecast/series")
def series(unit: str, disease: str, weeks: int = Query(52, ge=4, le=156), p: Principal = Depends(require(*VIEW)),
           db: Session = Depends(get_db)):
    s = fc.build_series(db, date.today())
    y = s.data.get((unit, disease))
    hist = []
    if y is not None:
        for i in range(max(0, len(y) - weeks), len(y)):
            hist.append({"week": s.weeks[i].isoformat(), "cases": _hide(y[i], p)})
    origin = db.query(FcForecast.origin_week).order_by(FcForecast.origin_week.desc()).first()
    label = fc.unit_label(db, unit)
    fr = []
    if origin:
        fr = [_fview(r, p, label) for r in db.query(FcForecast).filter_by(origin_week=origin[0], unit_key=unit,
                                                                          disease=disease).order_by(FcForecast.horizon)]
    return {"unit": unit, "label": label, "disease": disease, "history": hist, "forecast": fr, "experimental": True}


@router.get("/api/w2/forecast/forecasts")
def forecasts(disease: str | None = None, level: str | None = None, p: Principal = Depends(require(*VIEW)),
              db: Session = Depends(get_db)):
    origin = db.query(FcForecast.origin_week).order_by(FcForecast.origin_week.desc()).first()
    if not origin:
        return {"origin_week": None, "rows": [], "experimental": True}
    q = db.query(FcForecast).filter_by(origin_week=origin[0])
    if disease:
        q = q.filter_by(disease=disease)
    if level:
        q = q.filter_by(level=level)
    labels: dict = {}
    rows = []
    for r in q.order_by(FcForecast.unit_key, FcForecast.disease, FcForecast.horizon):
        labels.setdefault(r.unit_key, fc.unit_label(db, r.unit_key))
        rows.append(_fview(r, p, labels[r.unit_key]))
    return {"origin_week": origin[0].isoformat(), "rows": rows, "experimental": True}


@router.get("/api/w2/forecast/anomalies")
def anomalies(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    wk = db.query(FcAnomaly.week_start).order_by(FcAnomaly.week_start.desc()).first()
    if not wk:
        return {"week_start": None, "rows": [], "experimental": True}
    grp: dict = {}
    for r in db.query(FcAnomaly).filter_by(week_start=wk[0]):
        g = grp.setdefault((r.unit_key, r.disease), {"count": r.count, "methods": {}})
        g["methods"][r.method] = {"stat": r.stat, "threshold": r.threshold, "flagged": r.flagged, "note": r.note}
    rows = []
    for (key, d), g in grp.items():
        flagged = [m for m, v in g["methods"].items() if v["flagged"]]
        rows.append({"unit": key, "label": fc.unit_label(db, key), "disease": d, "count": _hide(g["count"], p),
                     "flagged": flagged, "severity": fc.severity_for(len(flagged)) if flagged else "normal",
                     "methods": g["methods"]})
    rows.sort(key=lambda r: (-len(r["flagged"]), r["label"]))
    return {"week_start": wk[0].isoformat(), "rows": rows, "experimental": True}


@router.post("/api/w2/forecast/run")
def run_now(p: Principal = Depends(require(*RUN)), db: Session = Depends(get_db)):
    return fc.run_jobs(db)


# ------------------------------------------------------------------ stock

class StockRow(BaseModel):
    scope_kind: str
    scope_key: str = Field(max_length=20)
    item: str
    qty: float
    min_level: float | None = None


@router.get("/api/w2/forecast/stock/check")
def stock_check(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return ops.stock_check(db)


@router.get("/api/w2/forecast/stock")
def stock_list(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return [{"scope_kind": r.scope_kind, "scope_key": r.scope_key, "item": r.item, "qty": r.qty, "min_level": r.min_level,
             "updated_by": r.updated_by, "updated_at": r.updated_at.isoformat()} for r in db.query(FcStock)
            .order_by(FcStock.scope_kind, FcStock.scope_key, FcStock.item)]


@router.put("/api/w2/forecast/stock")
def stock_put(rows: list[StockRow], p: Principal = Depends(require(*STOCK_EDIT)), db: Session = Depends(get_db)):
    try:
        for r in rows:
            ops.upsert_stock(db, r.scope_kind, r.scope_key, r.item, r.qty, r.min_level, p.username)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    return {"saved": len(rows)}


# ------------------------------------------------------------------ Q&A

class Question(BaseModel):
    question: str = Field(max_length=2000)
    ward_id: int | None = None


@router.post("/api/w2/forecast/qa")
def ask(body: Question, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    if p.role not in _qa_roles():
        raise HTTPException(403, "Your role cannot use the Q&A assistant.")
    return qa.answer(db, body.question, body.ward_id, p.username, p.role)


# ------------------------------------------------------------------ learning model

def _model_view(m: FcModel) -> dict:
    return {"id": m.id, "disease": m.disease, "version": m.version, "kind": m.kind, "status": m.status,
            "features": m.features, "train_start": m.train_start.isoformat() if m.train_start else None,
            "train_end": m.train_end.isoformat() if m.train_end else None, "n_weeks": m.n_weeks, "n_events": m.n_events,
            "metrics": m.metrics, "trained_by": m.trained_by, "trained_at": m.trained_at.isoformat(),
            "decided_by": m.decided_by, "decided_at": m.decided_at.isoformat() if m.decided_at else None, "note": m.note}


@router.get("/api/w2/forecast/learning/gate")
def gate(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return ops.sufficiency(db, date.today())


@router.get("/api/w2/forecast/learning/output")
def learning_output(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return ops.learned_risk(db, date.today())


@router.get("/api/w2/forecast/models")
def models(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return {"models": [_model_view(m) for m in db.query(FcModel).order_by(FcModel.disease, FcModel.version.desc())],
            "gate": ops.sufficiency(db, date.today())}


@router.post("/api/w2/forecast/models/train")
def train(p: Principal = Depends(require(*SCI)), db: Session = Depends(get_db)):
    r = ops.train_models(db, date.today(), p.username)
    return {"status": r["status"], "trained": r["trained"], "gate": r["gate"]["message"]}


class Decision(BaseModel):
    approve: bool
    note: str = Field("", max_length=300)


@router.post("/api/w2/forecast/models/{model_id}/decide")
def decide(model_id: int, body: Decision, p: Principal = Depends(require("dso")), db: Session = Depends(get_db)):
    try:
        return _model_view(ops.decide_model(db, model_id, body.approve, p.username, body.note))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ accuracy and review

def _review_view(r: FcReview) -> dict:
    return {"id": r.id, "quarter": r.quarter, "period": [r.period_start.isoformat(), r.period_end.isoformat()],
            "metrics": r.metrics, "scientist_by": r.scientist_by, "scientist_note": r.scientist_note,
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None, "status": r.status,
            "dso_by": r.dso_by, "dso_note": r.dso_note, "dso_at": r.dso_at.isoformat() if r.dso_at else None}


@router.get("/api/w2/forecast/accuracy")
def accuracy(quarter: str | None = None, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    try:
        start, end = ops.quarter_bounds(quarter) if quarter else (None, None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return ops.accuracy(db, start, end)


class ReviewIn(BaseModel):
    quarter: str = Field(max_length=6)
    note: str = Field(max_length=2000)


class AckIn(BaseModel):
    note: str = Field("", max_length=1000)


@router.get("/api/w2/forecast/reviews")
def reviews(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return [_review_view(r) for r in db.query(FcReview).order_by(FcReview.quarter.desc())]


@router.post("/api/w2/forecast/reviews")
def review_submit(body: ReviewIn, p: Principal = Depends(require(*SCI)), db: Session = Depends(get_db)):
    try:
        return _review_view(ops.submit_review(db, body.quarter, p.username, body.note))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/w2/forecast/reviews/{rid}/ack")
def review_ack(rid: int, body: AckIn, p: Principal = Depends(require("dso")), db: Session = Depends(get_db)):
    try:
        return _review_view(ops.acknowledge_review(db, rid, p.username, body.note))
    except LookupError as e:
        raise HTTPException(404, str(e))
