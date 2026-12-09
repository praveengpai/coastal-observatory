"""Survey and water analysis engine (docs/ANALYSIS_ENGINE.md). Registered automatically (ext_* module).

  GET  /analysis                      the analysis page
  GET  /api/analysis/meta             variables, outcomes, filter options, data size, whether to offer sample data
  GET  /api/analysis/overview         headline, metric cards with 95% CIs, distributions
  GET  /api/analysis/wards            ward scorecard with risk level
  GET  /api/analysis/water            water quality by source and treatment, histograms, parameters
  GET  /api/analysis/associations     crude 2x2 associations with an outcome (OR, RR, Fisher p, FDR, PAF)
  POST /api/analysis/model            logistic / Poisson / linear regression (Firth option)
  GET  /api/analysis/crosstab         two-way table with chi-square and Cramér's V
  GET  /api/analysis/hotspots         Moran's I and Getis-Ord Gi* by ward or 500 m grid
  GET  /api/analysis/trend            weekly series with Wilson CIs and Mann-Kendall trend
  GET  /api/analysis/quality          completeness, field-team output, survey-sample-lab linkage
  GET  /api/analysis/records.csv      the filtered de-identified frame (export roles)

Every GET takes the filters of docs/ANALYSIS_ENGINE.md and demo=1 for the invented sample dataset.
Read-only: no tables, no writes.
"""
import csv
import io
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .analysis import dataset, demo, reports
from .db import get_db
from .models import SyncState
from .security import Principal, require

router = APIRouter(tags=["analysis"])
WEB = Path(__file__).resolve().parent.parent / "web"

ANALYSIS_ROLES = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "medcol")
EXPORT_ROLES = ("admin", "coordinator", "scientist", "medcol")
SUGGEST_DEMO_BELOW = 30
CACHE_SECONDS = 60
_cache: dict = {}


def _frame(db: Session, p: Principal, demo_on: bool, include_test: bool) -> list[dict]:
    """The analysis frame for this user, cached briefly (the ODK sync runs every 15 minutes)."""
    if demo_on:
        key = ("demo",)
    else:
        key = ("real", tuple(sorted(p.sites)) if p.sites is not None else None, include_test)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    rows = demo.demo_frame() if demo_on else dataset.build_frame(db, p.sites, include_test)
    rows = reports.derive([dict(r) for r in rows])
    _cache[key] = (time.monotonic(), rows)
    return rows


def _flag(v) -> bool:
    return str(v or "").lower() in ("1", "true", "yes")


def _filtered(request: Request, db: Session, p: Principal, extra: dict | None = None):
    q = dict(request.query_params)
    if extra:
        q.update({k: v for k, v in extra.items() if v not in (None, "")})
    demo_on = _flag(q.get("demo"))
    rows = _frame(db, p, demo_on, _flag(q.get("include_test")))
    return reports.apply_filters(rows, q), demo_on


def _bad(e: ValueError):
    raise HTTPException(422, str(e))


@router.get("/analysis", include_in_schema=False)
def analysis_page():
    return FileResponse(WEB / "analysis.html", headers={"Cache-Control": "no-store"})


@router.get("/api/analysis/meta")
def meta(request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    demo_on = _flag(request.query_params.get("demo"))
    include_test = _flag(request.query_params.get("include_test"))
    real = _frame(db, p, False, include_test)
    rows = _frame(db, p, True, False) if demo_on else real
    last = db.query(SyncState.last_run).order_by(SyncState.last_run.desc()).first()
    out = reports.meta(rows)
    out.update(demo=demo_on, real_n=len(real), suggest_demo=len(real) < SUGGEST_DEMO_BELOW,
               last_sync=last[0].isoformat() if last and last[0] else None,
               can_export=p.role in EXPORT_ROLES, role=p.role)
    return out


@router.get("/api/analysis/overview")
def overview(request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    return {**reports.overview(rows), "demo": demo_on}


@router.get("/api/analysis/wards")
def wards(request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    return {**reports.wards(rows), "n": len(rows), "demo": demo_on}


@router.get("/api/analysis/water")
def water(request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    return {**reports.water(rows), "demo": demo_on}


@router.get("/api/analysis/associations")
def associations(request: Request, outcome: str = "ill_2wk", p: Principal = Depends(require(*ANALYSIS_ROLES)),
                 db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    try:
        return {**reports.associations(rows, outcome), "demo": demo_on}
    except ValueError as e:
        _bad(e)


class ModelBody(BaseModel):
    outcome: str
    predictors: list[str] = Field(default_factory=list, max_length=20)
    family: str = "logistic"
    firth: bool = False
    filters: dict = Field(default_factory=dict)


@router.post("/api/analysis/model")
def model(body: ModelBody, request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)),
          db: Session = Depends(get_db)):
    f = {k: (",".join(map(str, v)) if isinstance(v, list) else v) for k, v in body.filters.items()}
    rows, demo_on = _filtered(request, db, p, f)
    try:
        return {**reports.model(rows, body.outcome, body.predictors, body.family, body.firth), "demo": demo_on}
    except ValueError as e:
        _bad(e)


@router.get("/api/analysis/crosstab")
def crosstab(request: Request, row: str = "src_primary", col: str = "ecoli_risk",
             p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    try:
        return {**reports.crosstab(rows, row, col), "demo": demo_on}
    except ValueError as e:
        _bad(e)


@router.get("/api/analysis/hotspots")
def hotspots(request: Request, outcome: str = "ecoli_pos", unit: str = "ward",
             p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    try:
        return {**reports.hotspots(rows, outcome, "grid" if unit == "grid" else "ward"), "demo": demo_on}
    except ValueError as e:
        _bad(e)


@router.get("/api/analysis/trend")
def trend(request: Request, outcome: str = "ecoli_pos", p: Principal = Depends(require(*ANALYSIS_ROLES)),
          db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    try:
        return {**reports.trend(rows, outcome), "n": len(rows), "demo": demo_on}
    except ValueError as e:
        _bad(e)


@router.get("/api/analysis/quality")
def quality(request: Request, p: Principal = Depends(require(*ANALYSIS_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    return {**reports.quality(rows), "demo": demo_on}


@router.get("/api/analysis/records.csv")
def records_csv(request: Request, p: Principal = Depends(require(*EXPORT_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    out = io.StringIO()
    cols = dataset.COLUMNS + ["ecoli_high", "log_ecoli", "tds_high"]
    w = csv.DictWriter(out, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    name = "observatory-analysis-sample.csv" if demo_on else "observatory-analysis.csv"
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={name}"})
