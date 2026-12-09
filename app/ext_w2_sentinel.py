"""Wave 2 H10 Clinic and lab sentinel network. Registered automatically (ext_* module); tables come from the import.

  GET  /oh/sentinel                          page (static; data calls are role-checked)
  GET  /api/w2/sentinel/summary              headline, cards, rising syndromes (SENTINEL_VIEW)
  GET  /api/w2/sentinel/facilities           facility registry (SENTINEL_VIEW)
  POST /api/w2/sentinel/facilities           add or update a facility (admin, coordinator)
  GET  /api/w2/sentinel/compliance?weeks=8   per facility and week: on_time / late / missing / pending (SENTINEL_VIEW)
  GET  /api/w2/sentinel/trends?syndrome=&weeks=8   weekly totals and per ward (suppressed for roles without names)
  GET  /api/w2/sentinel/lab?days=28          lab-confirmed counts by disease and ward (case rows for PII roles)
  POST /api/w2/sentinel/reports              weekly report(s), JSON object or list (reporter roles, or ingest key w2_sentinel)
  POST /api/w2/sentinel/reports/csv          weekly reports, CSV long form
  POST /api/w2/sentinel/lab                  lab-confirmed case(s), JSON object or list (same access)
  POST /api/w2/sentinel/lab/csv              lab cases CSV
  GET  /api/w2/sentinel/reminders            reminder outbox drafts (admin, coordinator, mo, dso)
  POST /api/w2/sentinel/run                  run the jobs now (admin, coordinator)
  GET  /api/w2/sentinel/intake               intake log

Ingest API key (Brain > Connectors) accepted when its scopes include "w2_sentinel" (or "*"). Header: X-API-Key.
"""
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .brain import connectors
from .db import get_db
from .idsp import P_DISEASES
from .onehealth import catalogue
from .onehealth.common import MANAGERS, OH_VIEW, suppress
from .security import PII_ROLES, Principal, current_user, require
from .wave2 import config, sentinel
from .wave2.sentinel_tables import (AGE_BANDS, FACILITY_KINDS, RESULTS, TESTS, W2SentinelCompliance,
                                    W2SentinelFacility, W2SentinelIntake, W2SentinelLab, W2SentinelReminder)

router = APIRouter(tags=["w2-sentinel"])
WEB = Path(__file__).resolve().parent.parent / "web"
KEY_SCOPE = "w2_sentinel"
REPORT_ROLES = ("doctor", "lab", "mo", "jphn", "admin", "coordinator")
TRUSTED_ROLES = ("admin", "coordinator")
SENTINEL_VIEW = tuple(OH_VIEW) + ("lab",)
catalogue.set_href("H10", "/oh/sentinel")


def pusher(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> tuple[str, bool]:
    """(actor, trusted): an ingest key scoped to w2_sentinel, or a signed-in reporter role. Trusted may backdate."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_sentinel.")
        request.state.username = f"key:{row.id}"
        return f"key:{row.id}", True
    p = current_user(request, db)
    if p.role not in REPORT_ROLES:
        raise HTTPException(403, "Your role cannot send sentinel reports.")
    return p.username, p.role in TRUSTED_ROLES


async def _text(file: UploadFile) -> str:
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Save the file as CSV UTF-8 and upload again.")


def _rows(body) -> list[dict]:
    rows = body if isinstance(body, list) else [body]
    if not all(isinstance(r, dict) for r in rows):
        raise HTTPException(400, "Send an object or a list of objects.")
    return rows


def _numbered(rows: list[dict]) -> list[dict]:
    for i, r in enumerate(rows, start=2):       # row 1 is the CSV header
        r["_row"] = i
    return rows


def _run(fn, db: Session, *a, **kw) -> dict:
    try:
        res = fn(db, *a, **kw)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    db.commit()
    return res


@router.get("/oh/sentinel", include_in_schema=False)
def sentinel_page():
    return FileResponse(WEB / "oh_sentinel.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ writing

@router.post("/api/w2/sentinel/reports")
def post_reports(body=Body(...), who=Depends(pusher), db: Session = Depends(get_db)):
    return _run(sentinel.intake_reports, db, _rows(body), "push" if who[0].startswith("key:") else "form", who[0], who[1])


@router.post("/api/w2/sentinel/reports/csv")
async def upload_reports(file: UploadFile = File(...), who=Depends(pusher), db: Session = Depends(get_db)):
    rows = sentinel.group_long_rows(_numbered(sentinel.read_csv(await _text(file))))
    return _run(sentinel.intake_reports, db, rows, "csv", who[0], who[1])


@router.post("/api/w2/sentinel/lab")
def post_lab(body=Body(...), who=Depends(pusher), db: Session = Depends(get_db)):
    return _run(sentinel.intake_lab, db, _rows(body), "push" if who[0].startswith("key:") else "form", who[0])


@router.post("/api/w2/sentinel/lab/csv")
async def upload_lab(file: UploadFile = File(...), who=Depends(pusher), db: Session = Depends(get_db)):
    return _run(sentinel.intake_lab, db, _numbered(sentinel.read_csv(await _text(file))), "csv", who[0])


@router.post("/api/w2/sentinel/facilities")
def post_facility(body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    f = _run(sentinel.upsert_facility, db, body)
    return {"code": f.code}


@router.post("/api/w2/sentinel/run")
def run_now(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return sentinel.run_jobs(db)


# ------------------------------------------------------------------ reading

def _fac_row(f: W2SentinelFacility) -> dict:
    return {"code": f.code, "kind": f.kind, "name": f.name, "name_ml": f.name_ml, "district_code": f.district_code,
            "lsgi_id": f.lsgi_id, "ward_id": f.ward_id, "report_day": f.report_day, "contact_role": f.contact_role,
            "placeholder": f.placeholder, "active": f.active}


@router.get("/api/w2/sentinel/facilities")
def facilities(p: Principal = Depends(require(*SENTINEL_VIEW)), db: Session = Depends(get_db)):
    return [_fac_row(f) for f in db.query(W2SentinelFacility).order_by(W2SentinelFacility.code)]


def _compliance_rows(db: Session, weeks: int) -> tuple[list[dict], list[date]]:
    today = date.today()
    sentinel.compute_compliance(db, today, weeks)
    db.commit()
    last = sentinel.last_complete_week(today)
    wks = [last - timedelta(days=7 * k) for k in range(weeks - 1, -1, -1)]
    cells: dict = {}
    for c in db.query(W2SentinelCompliance).filter(W2SentinelCompliance.week_start >= wks[0]):
        cells[(c.facility_code, c.week_start)] = c.status
    rows = []
    for f in db.query(W2SentinelFacility).filter_by(active=True).order_by(W2SentinelFacility.code):
        st = {w.isoformat(): cells.get((f.code, w)) for w in wks}
        done = [s for s in st.values() if s in ("on_time", "late", "missing")]
        rows.append({"code": f.code, "name": f.name, "name_ml": f.name_ml, "kind": f.kind, "ward_id": f.ward_id,
                     "placeholder": f.placeholder, "weeks": st, "expected": len(done),
                     "completeness_pct": round(100 * sum(s != "missing" for s in done) / len(done)) if done else None,
                     "on_time_pct": round(100 * sum(s == "on_time" for s in done) / len(done)) if done else None})
    return rows, wks


@router.get("/api/w2/sentinel/compliance")
def compliance(weeks: int = Query(8, ge=1, le=26), p: Principal = Depends(require(*SENTINEL_VIEW)),
               db: Session = Depends(get_db)):
    rows, wks = _compliance_rows(db, weeks)
    return {"weeks": [w.isoformat() for w in wks], "rows": rows}


@router.get("/api/w2/sentinel/summary")
def summary(p: Principal = Depends(require(*SENTINEL_VIEW)), db: Session = Depends(get_db)):
    today = date.today()
    pii = p.role in PII_ROLES
    week = sentinel.last_complete_week(today)
    if sentinel.seed_facilities(db, today):
        db.commit()
    rows, _ = _compliance_rows(db, 8)
    facs = db.query(W2SentinelFacility).filter_by(active=True).count()
    this = [db.query(W2SentinelCompliance).filter_by(facility_code=r["code"], week_start=week).first() for r in rows]
    expected = [c for c in this if c]
    reported = sum(1 for c in expected if c.status in ("on_time", "late"))
    pct = round(100 * reported / len(expected)) if expected else None
    rise = sentinel.rising(db, week)
    syn_rising = sorted({r["syndrome"] for r in rise})
    labs = db.query(W2SentinelLab).filter(W2SentinelLab.result == "positive",
                                          W2SentinelLab.sample_date >= today - timedelta(days=28)).count()
    placeholder = bool(db.query(W2SentinelFacility).filter_by(placeholder=True).count()) or bool(
        config.placeholders("sentinel"))
    if not facs:
        head = "No sentinel facilities are registered yet."
        head_ml = "സെന്റിനൽ സ്ഥാപനങ്ങൾ ഇതുവരെ രജിസ്റ്റർ ചെയ്തിട്ടില്ല."
    else:
        head = (f"{reported} of {len(expected)} sentinel facilities reported for the week of {week.isoformat()}; "
                f"{len(syn_rising)} syndrome(s) rising and {labs} lab-confirmed case(s) in 4 weeks.")
        head_ml = (f"{week.isoformat()} ആഴ്ചയിൽ {len(expected)} സ്ഥാപനങ്ങളിൽ {reported} എണ്ണം റിപ്പോർട്ട് ചെയ്തു; "
                   f"{len(syn_rising)} രോഗലക്ഷണ വിഭാഗങ്ങളിൽ വർധന, 4 ആഴ്ചയിൽ {labs} ലാബ് സ്ഥിരീകരണം.")
    return {"day": today.isoformat(), "report_week": week.isoformat(), "headline": head, "headline_ml": head_ml,
            "cards": {"facilities": facs, "reporting_pct": pct, "reported": reported, "expected": len(expected),
                      "rising_syndromes": len(syn_rising), "lab_confirmed_4wk": labs},
            "rising": [{"facility_code": r["facility_code"], "syndrome": r["syndrome"],
                        "label": sentinel.SYNDROME_LABEL[r["syndrome"]], "n": suppress(r["n"], pii),
                        "mean": None if r["mean"] is None else round(r["mean"], 1), "ratio": r["ratio"],
                        "severity": r["severity"], "reason": r["reason"]} for r in rise],
            "syndromes": [{"code": c, "label": l} for c, l in sentinel.SYNDROMES],
            "placeholder": placeholder, "placeholders": config.placeholders("sentinel")}


@router.get("/api/w2/sentinel/trends")
def trends(syndrome: str | None = None, weeks: int = Query(8, ge=1, le=52),
           p: Principal = Depends(require(*SENTINEL_VIEW)), db: Session = Depends(get_db)):
    if syndrome and syndrome not in sentinel.SYNDROME_LABEL:
        raise HTTPException(400, "Unknown syndrome.")
    pii = p.role in PII_ROLES
    since = sentinel.week_of(date.today()) - timedelta(days=7 * (weeks - 1))
    rows = sentinel.weekly_counts(db, syndrome, since)
    tot: dict = {}
    for r in rows:
        tot[r["week_start"]] = tot.get(r["week_start"], 0) + r["n"]
    series = [{"week_start": (since + timedelta(days=7 * k)).isoformat(),
               "n": tot.get(since + timedelta(days=7 * k), 0)} for k in range(weeks)]
    return {"syndrome": syndrome, "series": series,
            "by_ward": [{"ward_id": r["ward_id"], "week_start": r["week_start"].isoformat(),
                         "n": suppress(r["n"], pii)} for r in rows]}


@router.get("/api/w2/sentinel/lab")
def lab_cases(days: int = Query(28, ge=1, le=365), p: Principal = Depends(require(*SENTINEL_VIEW)),
              db: Session = Depends(get_db)):
    pii = p.role in PII_ROLES
    q = db.query(W2SentinelLab).filter(W2SentinelLab.sample_date >= date.today() - timedelta(days=days),
                                       W2SentinelLab.result == "positive")
    agg: dict = {}
    for r in q:
        k = (r.disease, r.ward_id, r.week_start)
        agg[k] = agg.get(k, 0) + 1
    out = {"summary": [{"disease": d, "ward_id": w, "week_start": s.isoformat(), "n": suppress(n, pii)}
                       for (d, w, s), n in sorted(agg.items(), key=lambda kv: (kv[0][2].isoformat(), kv[0][0]), reverse=True)]}
    if pii:
        out["cases"] = [{"id": r.id, "disease": r.disease, "test": r.test, "sample_date": r.sample_date.isoformat(),
                         "ward_id": r.ward_id, "age_band": r.age_band, "facility_code": r.facility_code}
                        for r in q.order_by(W2SentinelLab.sample_date.desc()).limit(500)]
    return out


@router.get("/api/w2/sentinel/reminders")
def reminders(p: Principal = Depends(require(*MANAGERS, "mo", "dso")), db: Session = Depends(get_db)):
    return [{"id": r.id, "facility_code": r.facility_code, "week_start": r.week_start.isoformat(), "state": r.state,
             "contact_role": r.contact_role, "channel": r.channel, "text_en": r.text_en, "text_ml": r.text_ml,
             "status": r.status, "enabled": bool(config.load("sentinel").get("reminders", {}).get("enabled"))}
            for r in db.query(W2SentinelReminder).order_by(W2SentinelReminder.id.desc()).limit(200)]


@router.get("/api/w2/sentinel/intake")
def intake_log(limit: int = Query(50, ge=1, le=500), p: Principal = Depends(require(*SENTINEL_VIEW)),
               db: Session = Depends(get_db)):
    return [{"id": r.id, "at": r.at.isoformat(), "channel": r.channel, "kind": r.kind, "actor": r.actor,
             "rows_ok": r.rows_ok, "rows_rejected": r.rows_rejected, "errors": r.errors}
            for r in db.query(W2SentinelIntake).order_by(W2SentinelIntake.id.desc()).limit(limit)]


@router.get("/api/w2/sentinel/options")
def options(p: Principal = Depends(require(*SENTINEL_VIEW, *REPORT_ROLES))):
    return {"syndromes": [{"code": c, "label": l} for c, l in sentinel.SYNDROMES], "age_bands": list(AGE_BANDS),
            "diseases": [{"code": c, "label": l} for c, l in P_DISEASES], "tests": list(TESTS),
            "results": list(RESULTS), "kinds": list(FACILITY_KINDS)}
