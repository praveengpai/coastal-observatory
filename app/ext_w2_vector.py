"""Wave 2 vector module: E5 vector surveillance (larval surveys, breeding reports, trap counts) and H7 vector-borne
disease case linkage with a ward vector risk. Registered automatically (ext_* module); see docs/W2_VECTOR.md.

  GET  /oh/vector                           page
  GET  /api/oh/vector/summary               headline, cards, ward table (HI/CI/BI + risk), config (VIEW)
  GET  /api/oh/vector/indices?ward=&months= monthly per-ward index table (VIEW)
  GET  /api/oh/vector/cases?weeks=          verified / lab cases per ward and ISO week, counts of 1-4 hidden without names (VIEW)
  POST /api/oh/vector/survey                one survey or a list (RECORD roles, or X-API-Key with scope w2_vector)
  POST /api/oh/vector/survey/csv            CSV upload (templates/csv/w2_vector_larval.csv)
  POST /api/oh/vector/report                breeding-site report, optional photo_b64 + geotag (RECORD)
  GET  /api/oh/vector/report                recent reports (VIEW); GET .../report/{id}/photo the image
  POST /api/oh/vector/traps                 adult trap counts, list (RECORD)
  GET  /api/oh/vector/traps                 per-species counts per trap-night by ward (VIEW)
  GET  /api/oh/vector/playbooks             draft playbooks (approved_by null until the DSO approves)
  POST /api/oh/vector/run                   recompute risk and signals now (admin, coordinator, scientist)
"""
import base64
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from . import config as app_config
from .brain import connectors
from .db import get_db
from .ext_house_photo import RAW_MAX, _clean_image
from .models import GeoWard
from .onehealth import catalogue
from .onehealth.common import ENV_VIEW, MANAGERS, OH_VIEW, suppress
from .onehealth.core_tables import SEVERITIES
from .security import PII_ROLES, Principal, current_user, require
from .wave2 import config, vector
from .wave2.vector_tables import VectorReport, VectorRisk, VectorSurvey, VectorTrap

router = APIRouter(tags=["w2-vector"])
WEB = Path(__file__).resolve().parent.parent / "web"
RECORD = ("admin", "coordinator", "asha", "jphn", "surveyor", "ward")
VIEW = tuple(dict.fromkeys(OH_VIEW + ENV_VIEW + RECORD))
RUN = ("admin", "coordinator", "scientist")
KEY_SCOPE = "w2_vector"
catalogue.set_href("E5", "/oh/vector")
catalogue.set_href("H7", "/oh/vector")


def recorder(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """A Brain ingest key scoped w2_vector, or a signed-in user in RECORD."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_vector.")
        return f"key:{row.id}"
    p = current_user(request, db)
    if p.role not in RECORD:
        raise HTTPException(403, "Your role cannot record vector data.")
    return p.username


def _wards(db: Session) -> dict[int, GeoWard]:
    return {w.id: w for w in db.query(GeoWard)}


def _wname(wards: dict, wid: int) -> dict:
    w = wards.get(wid)
    return {"ward_name": f"{w.ward_no} {w.name_en}" if w else f"Ward {wid}", "ward_name_ml": w.name_ml if w else None}


@router.get("/oh/vector", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_vector.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ intake

@router.post("/api/oh/vector/survey")
def post_survey(body: dict | list = Body(...), actor: str = Depends(recorder), db: Session = Depends(get_db)):
    res = vector.intake_surveys(db, body if isinstance(body, list) else [body], actor)
    db.commit()
    return res


@router.post("/api/oh/vector/survey/csv")
async def post_survey_csv(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)),
                          db: Session = Depends(get_db)):
    raw = await file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise HTTPException(413, "File too large (2 MB maximum).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")
    res = vector.intake_surveys(db, vector.read_csv(text), p.username)
    db.commit()
    return res


@router.get("/api/oh/vector/template.csv", include_in_schema=False)
def template(p: Principal = Depends(require(*RECORD))):
    return FileResponse(WEB.parent / "templates" / "csv" / "w2_vector_larval.csv", media_type="text/csv",
                        filename="w2_vector_larval.csv")


@router.post("/api/oh/vector/report")
def post_report(body: dict = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    try:
        ward_id = int(body.get("ward_id"))
    except (TypeError, ValueError):
        raise HTTPException(422, "ward_id is required.")
    if db.get(GeoWard, ward_id) is None:
        raise HTTPException(422, "Unknown ward.")
    ctype = str(body.get("container_type") or "other")
    if ctype not in vector.container_types():
        raise HTTPException(422, "Unknown container type.")
    cid = str(body.get("client_id") or "").strip() or None
    if cid and not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", cid):
        raise HTTPException(422, "client_id must be 8-64 letters, digits, - or _.")
    old = cid and db.query(VectorReport).filter_by(client_id=cid).first()
    if old:
        return {"ok": True, "duplicate": True, "id": old.id}
    path = None
    b64 = body.get("photo_b64")
    if b64:
        b64 = str(b64).split(",", 1)[-1] if "," in str(b64)[:100] else str(b64)
        try:
            raw = base64.b64decode(b64, validate=False)
        except Exception:
            raise HTTPException(422, "photo_b64 is not base64.")
        if len(raw) > RAW_MAX:
            raise HTTPException(413, "Photo too large.")
        jpeg, _, _ = _clean_image(raw)                        # upright, <=1280 px, JPEG, no EXIF / GPS
        folder = (Path(app_config.UPLOAD_DIR) / "vector").resolve()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}.jpg"
        path.write_bytes(jpeg)
    try:
        lat, lon = (float(body["lat"]), float(body["lon"])) if body.get("lat") not in (None, "") else (None, None)
    except (TypeError, ValueError, KeyError):
        raise HTTPException(422, "lat and lon must be numbers.")
    r = VectorReport(client_id=cid, ward_id=ward_id, container_type=ctype, note=(body.get("note") or None) and str(body["note"])[:300],
                     lat=lat, lon=lon, photo_path=str(path) if path else None, reported_by=p.username)
    db.add(r)
    db.commit()
    return {"ok": True, "duplicate": False, "id": r.id, "photo": bool(path)}


@router.get("/api/oh/vector/report")
def list_reports(days: int = Query(30, ge=1, le=365), p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    wards = _wards(db)
    rows = db.query(VectorReport).filter(VectorReport.created_at >= datetime.utcnow() - timedelta(days=days)) \
        .order_by(VectorReport.created_at.desc()).limit(500).all()
    return [{"id": r.id, "ward_id": r.ward_id, **_wname(wards, r.ward_id), "container_type": r.container_type, "note": r.note,
             "lat": r.lat, "lon": r.lon, "status": r.status, "has_photo": bool(r.photo_path),
             "created_at": r.created_at.isoformat(), "reported_by": r.reported_by if p.role in PII_ROLES else None} for r in rows]


@router.get("/api/oh/vector/report/{rid}/photo")
def report_photo(rid: int, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    r = db.get(VectorReport, rid)
    if r is None or not r.photo_path or not Path(r.photo_path).is_file():
        raise HTTPException(404, "No such photo.")
    return Response(Path(r.photo_path).read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.post("/api/oh/vector/traps")
def post_traps(rows: list[dict] = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    ok, errors = 0, []
    for i, r in enumerate(rows, 1):
        try:
            ward_id = int(r["ward_id"])
            if db.get(GeoWard, ward_id) is None:
                raise ValueError(f"unknown ward_id {ward_id}")
            if r.get("species") not in vector.species_list():
                raise ValueError(f"unknown species '{r.get('species')}'")
            if r.get("trap_type") not in config.load("vector").get("trap_types", []):
                raise ValueError(f"unknown trap_type '{r.get('trap_type')}'")
            nights, count = float(r["trap_nights"]), int(r["count"])
            if nights <= 0 or count < 0:
                raise ValueError("trap_nights must be above 0 and count 0 or more")
            day = date.fromisoformat(str(r["trap_date"])[:10])
            db.add(VectorTrap(ward_id=ward_id, site_label=str(r.get("site_label") or "")[:60], trap_date=day,
                              trap_type=r["trap_type"], trap_nights=nights, species=r["species"], count=count,
                              recorded_by=p.username))
            ok += 1
        except (KeyError, ValueError, TypeError) as e:
            errors.append({"row": i, "reason": f"missing or bad field {e}"})
    db.commit()
    return {"ok": ok, "rejected": len(errors), "errors": errors[:50]}


@router.get("/api/oh/vector/traps")
def traps(days: int = Query(90, ge=1, le=730), p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    wards = _wards(db)
    acc: dict = defaultdict(lambda: [0, 0.0])
    nights: dict = defaultdict(float)
    for t in db.query(VectorTrap).filter(VectorTrap.trap_date >= date.today() - timedelta(days=days)):
        acc[(t.ward_id, t.species)][0] += t.count
        acc[(t.ward_id, t.species)][1] += t.trap_nights
    return [{"ward_id": w, **_wname(wards, w), "species": sp, "count": c, "trap_nights": n,
             "per_trap_night": round(c / n, 2) if n else None} for (w, sp), (c, n) in sorted(acc.items())]


# ------------------------------------------------------------------ reading

@router.get("/api/oh/vector/indices")
def indices(ward: int | None = None, months: int = Query(12, ge=1, le=36), p: Principal = Depends(require(*VIEW)),
            db: Session = Depends(get_db)):
    wards = _wards(db)
    return [{**r, **_wname(wards, r["ward_id"])} for r in vector.ward_months(db, ward, months)]


@router.get("/api/oh/vector/cases")
def cases(weeks: int = Query(4, ge=1, le=26), p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    pii = p.role in PII_ROLES and p.role != "surveyor"
    wards = _wards(db)
    acc: dict = defaultdict(lambda: [0, 0])
    for c in vector.ward_cases(db, date.today() - timedelta(weeks=weeks)):
        a = acc[(c["ward_id"], vector.week_of(c["day"]), c["disease"])]
        a[0] += 1
        a[1] += 1 if c["lab"] else 0
    return [{"ward_id": w, **_wname(wards, w), "week": wk, "disease": d, "cases": suppress(n, pii),
             "lab_confirmed": suppress(lab, pii)} for (w, wk, d), (n, lab) in sorted(acc.items())]


@router.get("/api/oh/vector/summary")
def summary(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    pii = p.role in PII_ROLES and p.role != "surveyor"     # granted surveyors see case counts suppressed
    wards = _wards(db)
    today = date.today()
    risks = {r.ward_id: r for r in db.query(VectorRisk).filter_by(day=today)}
    latest = vector.latest_by_ward(db)
    ids = sorted(set(latest) | set(risks))
    table = []
    for w in ids:
        l, r = latest.get(w), risks.get(w)
        drivers = [dict(d, value=(suppress(d["value"], pii) if str(d["factor"]).startswith("cases_") else d["value"]))
                   for d in (r.drivers if r else [])]
        table.append({"ward_id": w, **_wname(wards, w), "month": l["month"] if l else None,
                      "hi": l["hi"] if l else None, "ci": l["ci"] if l else None, "bi": l["bi"] if l else None,
                      "houses_inspected": l["houses_inspected"] if l else 0, "larval_level": l["level"] if l else None,
                      "level": r.level if r else "normal", "drivers": drivers,
                      "cases_4w": suppress(r.cases_4w, pii) if r else 0})
    bis = sorted(x["bi"] for x in table if x["bi"] is not None)
    median = None if not bis else round((bis[(len(bis) - 1) // 2] + bis[len(bis) // 2]) / 2, 1)
    n_warn = sum(1 for x in table if SEVERITIES.index(x["level"]) >= 2)
    cases4 = sum(c["cases"] or 0 for c in cases(4, p, db))
    if table:
        head = f"{n_warn} of {len(table)} surveyed wards are at warning or above for vector-borne disease risk; median Breteau Index {median}."
        head_ml = f"സർവേ ചെയ്ത {len(table)} വാർഡുകളിൽ {n_warn} എണ്ണം മുന്നറിയിപ്പ് നിലയിലോ അതിന് മുകളിലോ ആണ്; ബ്രെട്ടോ സൂചിക മധ്യമം {median}."
    else:
        head, head_ml = "No larval surveys or vector-borne cases recorded yet.", "ലാർവ സർവേകളോ രോഗബാധിത കേസുകളോ ഇതുവരെ രേഖപ്പെടുത്തിയിട്ടില്ല."
    cfgd = vector.cfg()
    return {"day": today.isoformat(), "headline": head, "headline_ml": head_ml, "wards": table,
            "cards": {"wards_surveyed": len(latest), "bi_median": median, "wards_warning_plus": n_warn,
                      "cases_4w": cases4},
            "config": {"container_types": vector.container_types(), "species": vector.species_list(),
                       "trap_types": cfgd.get("trap_types", []), "thresholds": cfgd.get("larval_thresholds", {}),
                       "can_record": p.role in RECORD, "can_run": p.role in RUN},
            "wards_all": [{"id": w.id, "name": f"{w.ward_no} {w.name_en}"} for w in wards.values() if w.active],
            "placeholder": bool(config.placeholders("vector"))}


@router.get("/api/oh/vector/playbooks")
def get_playbooks(p: Principal = Depends(require(*VIEW))):
    return vector.playbooks()


@router.post("/api/oh/vector/run")
def run(p: Principal = Depends(require(*RUN)), db: Session = Depends(get_db)):
    return vector.run_jobs(db)
