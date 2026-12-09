"""X6 One Health AMR (docs/OH_AMR.md). Registered automatically (ext_* module).

  GET  /oh/amr                         page: headline, sector cards, quarterly trend, indicator table, upload forms
  GET  /oh/amr/report                  printable annual report page (same JS, print CSS)
  GET  /api/oh/amr/config              sectors, matrices, antibiotic codes with AWaRe group, what this role may submit
  GET  /api/oh/amr/summary             ?quarter=YYYY-Qn  headline numbers, trend by sector and quarter, indicator tables
  GET  /api/oh/amr/indicators          ?by=sector,matrix,ward_id,quarter &sector= &year=  % ESBL E. coli with n and 95% CI
  GET  /api/oh/amr/isolates            ?sector= &limit=  isolate list (hh_id only for roles that see names)
  POST /api/oh/amr/intake              JSON {samples:[...], isolates:[...], use:[...]}; bad rows rejected with reasons
  POST /api/oh/amr/upload/{kind}       CSV upload, kind = samples | isolates | use
  GET  /api/oh/amr/templates/{kind}.csv  blank CSV templates
  GET  /api/oh/amr/report              ?year=YYYY  annual report as JSON
  GET  /api/oh/amr/export.csv          ?year= &sector=  Tricycle-style isolate CSV, no household/sample/bottle codes
  POST /api/oh/amr/signals/run         re-evaluate the X6 signal rules (admin, coordinator, scientist)

Roles: view = One Health roles + lab. Submit: admin, lab, scientist (all sectors); vet (animal and aquaculture only);
mo, doctor (human only). Signals: source_module "X6".
"""
import csv
import io
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from .db import get_db
from .ext_oh_core import ensure_seeded
from .onehealth import amr, catalogue
from .onehealth.amr_tables import OhAmrIsolate, OhAmrSample, OhAmrUse  # noqa: F401  (tables)
from .onehealth.common import MANAGERS, OH_VIEW
from .security import Principal, require

router = APIRouter(tags=["one-health-amr"])
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
VIEW = (*OH_VIEW, "lab")
SUBMIT = ("admin", "lab", "scientist", "vet", "mo", "doctor")
RUN = (*MANAGERS, "scientist")
MAX_ROWS = 5000
catalogue.set_href("X6", "/oh/amr")


@router.get("/oh/amr", include_in_schema=False)
def amr_page():
    return FileResponse(WEB / "oh_amr.html", headers={"Cache-Control": "no-store"})


@router.get("/oh/amr/report", include_in_schema=False)
def amr_report_page():
    return FileResponse(WEB / "oh_amr.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/amr/config")
def amr_config(p: Principal = Depends(require(*VIEW, *SUBMIT))):
    return {"sectors": amr.SECTORS, "use_sectors": amr.USE_SECTORS, "matrices": amr.MATRICES,
            "esbl_methods": amr.ESBL_METHODS, "count_units": amr.COUNT_UNITS, "use_sources": amr.USE_SOURCES,
            "antibiotics": [{"code": c, "name": n, "aware": a} for c, (n, a) in amr.ANTIBIOTICS.items()],
            "use_antibiotics": [{"code": c, "name": n, "aware": a} for c, (n, a) in amr.USE_ANTIBIOTICS.items()],
            "can_submit": p.role in SUBMIT, "may_submit_sectors": sorted(amr.allowed_sectors(p.role)),
            "may_submit_use_sectors": sorted(amr.allowed_sectors(p.role, "use"))}


@router.get("/api/oh/amr/summary")
def amr_summary(quarter: str | None = Query(None, pattern=r"^\d{4}-Q[1-4]$"),
                p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return amr.summary(db, p.pii, quarter)


@router.get("/api/oh/amr/indicators")
def amr_indicators(by: str = "sector", sector: str | None = None, year: int | None = Query(None, ge=2000, le=2100),
                   p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    keys = tuple(k for k in (x.strip() for x in by.split(",")) if k)
    if not keys or any(k not in ("sector", "matrix", "ward_id", "quarter") for k in keys):
        raise HTTPException(422, "by must be a comma list of sector, matrix, ward_id, quarter")
    rows = amr.load_rows(db, year)
    if sector:
        rows = [r for r in rows if r["sector"] == sector]
    return {"by": keys, "esbl": amr.esbl_by(rows, keys, p.pii), "esbl_by_count": amr.esbl_by_count(rows, keys, p.pii),
            "carbapenem_resistant": amr.carbapenem_resistant_counts(rows, keys, p.pii),
            "water_concentration": amr.water_esbl_concentration(rows, p.pii)}


@router.get("/api/oh/amr/isolates")
def amr_isolates(sector: str | None = None, limit: int = Query(200, ge=1, le=1000),
                 p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    rows = [r for r in amr.load_rows(db) if not sector or r["sector"] == sector][-limit:]
    return {"isolates": [{"sample_code": r["sample_code"], "sector": r["sector"], "matrix": r["matrix"],
                          "collected_on": r["collected_on"].isoformat() if r["collected_on"] else None,
                          "ward_id": r["ward_id"], "organism": r["organism"], "esbl": r["esbl"],
                          "carbapenem_resistant": r["carbapenem_resistant"],
                          "colistin_resistant": r["colistin_resistant"], "genes": r["genes"],
                          "hh_id": r["hh_id"] if p.pii else None} for r in rows]}


def _run_intake(db, p, samples, isolates, use):
    if len(samples) + len(isolates) + len(use) > MAX_ROWS:
        raise HTTPException(413, f"At most {MAX_ROWS} rows per upload.")
    ensure_seeded(db)
    res = amr.ingest(db, p.role, p.username, samples, isolates, use)
    saved = sum(res["saved"].values())
    if not saved and res["role_denied"]:
        db.rollback()
        raise HTTPException(403, "Your role cannot submit these rows: " + res["rejected"][0]["reasons"][0])
    res["signals_evaluated"] = amr.run_signals(db) if res["saved"]["isolates"] else 0
    db.commit()
    res["rejected_count"] = len(res["rejected"])
    return res


@router.post("/api/oh/amr/intake")
def amr_intake(body: dict = Body(...), p: Principal = Depends(require(*SUBMIT)), db: Session = Depends(get_db)):
    parts = {}
    for k in ("samples", "isolates", "use"):
        v = body.get(k) or []
        if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
            raise HTTPException(422, f"'{k}' must be a list of objects")
        parts[k] = v
    return _run_intake(db, p, **parts)


@router.post("/api/oh/amr/upload/{kind}")
async def amr_upload(kind: str, file: UploadFile = File(...), p: Principal = Depends(require(*SUBMIT)),
                     db: Session = Depends(get_db)):
    if kind not in ("samples", "isolates", "use"):
        raise HTTPException(404, "kind must be samples, isolates or use")
    raw = await file.read()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB limit).")
    try:
        rows = amr.csv_rows(raw.decode("utf-8-sig"), kind)
    except (UnicodeDecodeError, csv.Error):
        raise HTTPException(422, "Could not read the file as UTF-8 CSV.")
    return _run_intake(db, p, **{k: (rows if k == kind else []) for k in ("samples", "isolates", "use")})


@router.get("/api/oh/amr/templates/{kind}.csv")
def amr_template(kind: str, p: Principal = Depends(require(*VIEW, *SUBMIT))):
    if kind not in ("samples", "isolates", "use"):
        raise HTTPException(404, "No such template.")
    f = ROOT / "templates" / "csv" / f"oh_amr_{kind}.csv"
    return Response(f.read_text(encoding="utf-8"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="oh_amr_{kind}.csv"'})


@router.get("/api/oh/amr/report")
def amr_report(year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
               p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return amr.annual_report(db, year, p.pii)


@router.get("/api/oh/amr/export.csv")
def amr_export(year: int | None = Query(None, ge=2000, le=2100), sector: str | None = None,
               p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    rows = [r for r in amr.load_rows(db, year) if not sector or r["sector"] == sector]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=amr.EXPORT_FIELDS)
    w.writeheader()
    w.writerows(amr.export_rows(rows, p.pii))
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="amr_tricycle_{year or "all"}.csv"'})


@router.post("/api/oh/amr/signals/run")
def amr_signals_run(p: Principal = Depends(require(*RUN)), db: Session = Depends(get_db)):
    n = amr.run_signals(db)
    db.commit()
    return {"signals_evaluated": n}
