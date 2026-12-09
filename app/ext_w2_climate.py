"""Wave 2 E6 ward-level climate and H8 climate-sensitive illness (docs/W2_CLIMATE.md). Auto-registered ext_ module.

  GET  /oh/climate                           page
  GET  /api/oh/climate/summary               headline, cards, ward hazard table, placeholder flag (view roles)
  GET  /api/oh/climate/trend?days=&ward_id=  daily heat index (max over wards, or one ward)
  POST /api/oh/climate/run                   recompute today (admin, coordinator, scientist)
  POST /api/oh/climate/obs | /obs/csv        ward-day rainfall / Tmax / RH / tide (X-API-Key scope w2_climate, or admin/coordinator/scientist)
  POST /api/oh/climate/salinity | /salinity/csv   manual well TDS / conductivity
  POST /api/oh/climate/waterlogging          ward member / ASHA waterlogging or tide-flooding report;  GET lists
  GET  /api/oh/climate/drafts                heat alert drafts (EN + ML), never sent
  POST /api/oh/climate/h8/cases              line-list entry;  GET /h8/cases line list (names for PII roles only)
  GET  /api/oh/climate/h8/weekly             per-ward weekly counts (small cells hidden for non-PII roles)
  GET  /api/oh/climate/h8/export.csv         NPCCHH daily reporting CSV (PLACEHOLDER format)
  GET  /api/oh/climate/template/{name}.csv   CSV templates
"""
import csv
import io
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from .brain import connectors
from .db import get_db
from .models import GeoWard
from .onehealth import catalogue
from .onehealth.common import ENV_VIEW, MANAGERS, suppress
from .onehealth.core_tables import SEVERITIES
from .security import PII_ROLES, Principal, current_user, require
from .wave2 import climate, config
from .wave2.climate_tables import (H8_CATEGORIES, ClimateCase, ClimateHazard, HeatAlertDraft, SalinityReading,
                                   WaterlogReport)

router = APIRouter(tags=["w2-climate"])
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
KEY_SCOPE = "w2_climate"
PUSH_ROLES = ("admin", "coordinator", "scientist")
RUN_ROLES = PUSH_ROLES
WATERLOG_ROLES = ("admin", "coordinator", "doctor", "mo", "jphn", "asha", "ward")
CASE_ROLES = ("admin", "coordinator", "doctor", "mo", "jphn", "asha")
SALINITY_ROLES = ("admin", "coordinator", "scientist", "lab", "surveyor", "mo", "jphn", "asha")
VIEW = tuple(dict.fromkeys(ENV_VIEW + ("asha", "surveyor")))
H8_VIEW = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "jphn", "asha", "medcol")
EXPORT_ROLES = ("admin", "coordinator", "mo", "dso", "doctor")
TEMPLATES = ("w2_climate_obs", "w2_climate_salinity", "w2_climate_waterlog", "w2_climate_cases")
for _c in ("E6", "H8"):
    catalogue.set_href(_c, "/oh/climate")


def pusher(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """A Brain ingest API key scoped to w2_climate, or a signed-in admin / coordinator / scientist."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_climate.")
        request.state.username = f"key:{row.id}"
        return f"key:{row.id}"
    p = current_user(request, db)
    if p.role not in PUSH_ROLES:
        raise HTTPException(403, "Your role cannot send climate data.")
    return p.username


async def _text(file: UploadFile) -> str:
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")


def _wards(db: Session) -> dict:
    return {w.id: w for w in db.query(GeoWard)}


def _wname(w) -> dict:
    return {"ward_no": w.ward_no if w else None, "ward": w.name_en if w else None, "ward_ml": w.name_ml if w else None}


@router.get("/oh/climate", include_in_schema=False)
def climate_page():
    return FileResponse(WEB / "oh_climate.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/climate/template/{name}.csv", include_in_schema=False)
def template(name: str, p: Principal = Depends(require(*VIEW))):
    if name not in TEMPLATES:
        raise HTTPException(404, "No such template.")
    return FileResponse(ROOT / "templates" / "csv" / f"{name}.csv", media_type="text/csv", filename=f"{name}.csv")


# ------------------------------------------------------------------ E6

@router.get("/api/oh/climate/summary")
def summary(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    today = date.today()
    wards = _wards(db)
    rows = db.query(ClimateHazard).filter_by(day=today).all()
    table = [{"ward_id": r.ward_id, **_wname(wards.get(r.ward_id)), "level": r.level, "heat_index_c": r.heat_index_c,
              "heat_wave": r.heat_wave, "rain_mm": (r.inputs or {}).get("rain_mm"), "tmax_c": (r.inputs or {}).get("tmax_c"),
              "drivers": r.drivers} for r in rows]
    table.sort(key=lambda x: (-SEVERITIES.index(x["level"]), x["ward_id"]))
    n = {lv: sum(1 for x in table if x["level"] == lv) for lv in SEVERITIES}
    warn = n["warning"] + n["alert"]
    his = [x["heat_index_c"] for x in table if x["heat_index_c"] is not None]
    wk = date.today() - timedelta(days=7)
    cases = db.query(ClimateCase).filter(ClimateCase.onset_on >= wk).all()
    heat = [c for c in cases if c.category in ("heat_stroke", "heat_exhaustion", "heat_cramps", "heat_death")]
    pii = p.role in PII_ROLES
    if table:
        head = (f"{warn} of {len(table)} wards are at warning or alert for climate hazards today ({today.isoformat()})"
                + (f"; highest heat index {max(his)} C." if his else "."))
        head_ml = f"ഇന്ന് {len(table)} വാർഡുകളിൽ {warn} എണ്ണം കാലാവസ്ഥാ അപകടത്തിൽ മുന്നറിയിപ്പ്/അലേർട്ട് നിലയിലാണ്."
    else:
        head, head_ml = "No ward climate hazard has been computed for today yet.", "ഇന്നത്തെ വാർഡ് കാലാവസ്ഥാ അപകടം ഇതുവരെ കണക്കാക്കിയിട്ടില്ല."
    return {"day": today.isoformat(), "headline": head, "headline_ml": head_ml, "wards": table,
            "cards": {"wards": len(table), "warning_plus": warn, "alert": n["alert"],
                      "max_heat_index_c": max(his) if his else None,
                      "heat_cases_7d": suppress(len(heat), pii), "h8_cases_7d": suppress(len(cases), pii),
                      "waterlog_reports_7d": db.query(WaterlogReport).filter(WaterlogReport.reported_on >= wk).count()},
            "placeholder": bool(config.placeholders("climate")), "placeholder_sections": config.placeholders("climate")}


@router.get("/api/oh/climate/trend")
def trend(days: int = Query(30, ge=1, le=365), ward_id: int | None = None, p: Principal = Depends(require(*VIEW)),
          db: Session = Depends(get_db)):
    q = db.query(ClimateHazard).filter(ClimateHazard.day >= date.today() - timedelta(days=days))
    if ward_id:
        q = q.filter(ClimateHazard.ward_id == ward_id)
    by: dict = {}
    for r in q:
        d = by.setdefault(r.day, {"day": r.day.isoformat(), "heat_index_c": None, "level": "normal"})
        if r.heat_index_c is not None and (d["heat_index_c"] is None or r.heat_index_c > d["heat_index_c"]):
            d["heat_index_c"] = r.heat_index_c
        if SEVERITIES.index(r.level) > SEVERITIES.index(d["level"]):
            d["level"] = r.level
    return [by[k] for k in sorted(by)]


@router.post("/api/oh/climate/run")
def run(p: Principal = Depends(require(*RUN_ROLES)), db: Session = Depends(get_db)):
    out = climate.run_jobs(db)
    return out


@router.post("/api/oh/climate/obs")
def push_obs(rows: list[dict] = Body(...), actor: str = Depends(pusher), db: Session = Depends(get_db)):
    res = climate.intake_obs(db, rows, "push")
    db.commit()
    return res


@router.post("/api/oh/climate/obs/csv")
async def upload_obs(file: UploadFile = File(...), p: Principal = Depends(require(*PUSH_ROLES)), db: Session = Depends(get_db)):
    res = climate.intake_obs(db, climate.read_csv(await _text(file)), "csv")
    db.commit()
    return res


@router.post("/api/oh/climate/salinity")
def add_salinity(rows: list[dict] = Body(...), p: Principal = Depends(require(*SALINITY_ROLES)), db: Session = Depends(get_db)):
    res = climate.intake_salinity(db, rows, "manual", p.username)
    db.commit()
    return res


@router.post("/api/oh/climate/salinity/csv")
async def upload_salinity(file: UploadFile = File(...), p: Principal = Depends(require(*SALINITY_ROLES)),
                          db: Session = Depends(get_db)):
    res = climate.intake_salinity(db, climate.read_csv(await _text(file)), "csv", p.username)
    db.commit()
    return res


@router.post("/api/oh/climate/waterlogging")
def add_waterlog(body: dict = Body(...), p: Principal = Depends(require(*WATERLOG_ROLES)), db: Session = Depends(get_db)):
    try:
        row = climate.add_waterlog(db, body, p.username)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    db.commit()
    return {"id": row.id}


@router.get("/api/oh/climate/waterlogging")
def list_waterlog(days: int = Query(14, ge=1, le=90), p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    wards = _wards(db)
    q = db.query(WaterlogReport).filter(WaterlogReport.reported_on >= date.today() - timedelta(days=days))
    return [{"id": r.id, "ward_id": r.ward_id, **_wname(wards.get(r.ward_id)), "reported_on": r.reported_on.isoformat(),
             "kind": r.kind, "depth_cm": r.depth_cm, "days": r.days, "note": r.note}
            for r in q.order_by(WaterlogReport.reported_on.desc(), WaterlogReport.id.desc()).limit(500)]


@router.get("/api/oh/climate/drafts")
def drafts(p: Principal = Depends(require(*MANAGERS, "mo", "dso", "scientist")), db: Session = Depends(get_db)):
    wards = _wards(db)
    q = db.query(HeatAlertDraft).order_by(HeatAlertDraft.day.desc(), HeatAlertDraft.ward_id).limit(100)
    return [{"ward_id": d.ward_id, **_wname(wards.get(d.ward_id)), "day": d.day.isoformat(), "level": d.level,
             "text_en": d.text_en, "text_ml": d.text_ml, "status": d.status} for d in q]


# ------------------------------------------------------------------ H8

@router.post("/api/oh/climate/h8/cases")
def add_case(body: dict = Body(...), p: Principal = Depends(require(*CASE_ROLES)), db: Session = Depends(get_db)):
    try:
        row = climate.add_case(db, body, p.username, p.role)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    db.commit()
    return {"id": row.id, "hi_onset_c": row.hi_onset_c, "hi_prev3_max_c": row.hi_prev3_max_c}


@router.get("/api/oh/climate/h8/cases")
def line_list(days: int = Query(28, ge=1, le=365), category: str | None = None,
              p: Principal = Depends(require(*H8_VIEW)), db: Session = Depends(get_db)):
    """PII roles get the line list with names. Others get counts per ward and category only, hidden below 5."""
    wards = _wards(db)
    q = db.query(ClimateCase).filter(ClimateCase.onset_on >= date.today() - timedelta(days=days))
    if category:
        if category not in H8_CATEGORIES:
            raise HTTPException(422, "Unknown category.")
        q = q.filter(ClimateCase.category == category)
    rows = q.order_by(ClimateCase.onset_on.desc(), ClimateCase.id.desc()).limit(1000).all()
    if p.role in PII_ROLES:
        return {"pii": True, "rows": [{
            "id": c.id, "ward_id": c.ward_id, **_wname(wards.get(c.ward_id)), "onset_on": c.onset_on.isoformat(),
            "category": c.category, "certainty": c.certainty, "facility": c.facility, "outcome": c.outcome,
            "age_years": c.age_years, "sex": c.sex, "patient_name": c.patient_name,
            "hi_onset_c": c.hi_onset_c, "hi_prev3_max_c": c.hi_prev3_max_c} for c in rows]}
    agg: dict = {}
    for c in rows:
        agg[(c.ward_id, c.category)] = agg.get((c.ward_id, c.category), 0) + 1
    return {"pii": False, "rows": [{"ward_id": w, **_wname(wards.get(w)), "category": cat, "count": suppress(n, False),
                                    "suppressed": suppress(n, False) is None} for (w, cat), n in sorted(agg.items())]}


@router.get("/api/oh/climate/h8/weekly")
def weekly(weeks: int = Query(8, ge=1, le=52), ward_id: int | None = None, p: Principal = Depends(require(*H8_VIEW)),
           db: Session = Depends(get_db)):
    wards, pii = _wards(db), p.role in PII_ROLES
    out = []
    for r in climate.weekly(db, weeks, ward_id):
        row = {**r, **_wname(wards.get(r["ward_id"]))}
        if not pii:
            for k in ("total", *H8_CATEGORIES):
                row[k] = suppress(row[k], False)
        out.append(row)
    return out


@router.get("/api/oh/climate/h8/export.csv")
def export_csv(start: date | None = None, end: date | None = None, p: Principal = Depends(require(*EXPORT_ROLES)),
               db: Session = Depends(get_db)):
    """NPCCHH daily heat-related illness reporting CSV. The column list is a PLACEHOLDER (app/wave2/placeholders/climate.json)."""
    end = end or date.today()
    start = start or end - timedelta(days=7)
    cols, rows = climate.npcch_rows(db, start, end)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="npcch_heat_daily_{start}_{end}_PLACEHOLDER_FORMAT.csv"',
        "X-Format-Placeholder": "true"})


# ------------------------------------------------------------------ CSV bulk entry (same checks as the forms)

async def _bulk(file: UploadFile, db: Session, fn) -> dict:
    ok, errs = 0, []
    for i, r in enumerate(climate.read_csv(await _text(file)), 1):
        try:
            with db.begin_nested():
                fn(r)
            ok += 1
        except (ValueError, TypeError) as e:
            errs.append({"row": i, "reason": str(e)})
    db.commit()
    return {"ok": ok, "rejected": len(errs), "errors": errs[:20]}


@router.post("/api/oh/climate/waterlogging/csv")
async def upload_waterlog(file: UploadFile = File(...), p: Principal = Depends(require(*WATERLOG_ROLES)),
                          db: Session = Depends(get_db)):
    return await _bulk(file, db, lambda r: climate.add_waterlog(db, r, p.username))


@router.post("/api/oh/climate/h8/cases/csv")
async def upload_cases(file: UploadFile = File(...), p: Principal = Depends(require(*CASE_ROLES)),
                       db: Session = Depends(get_db)):
    return await _bulk(file, db, lambda r: climate.add_case(db, r, p.username, p.role))
