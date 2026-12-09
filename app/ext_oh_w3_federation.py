"""X14 Federation, replication and evaluation (docs/OH_W3_FEDERATION.md). Registered automatically (ext_* module).

  GET  /oh/federation                              page
  GET  /api/oh/federation/overview?demo=1          Done-when panel and destination status (OH_VIEW)
  GET  /api/oh/federation/ihip/preview?week=       IHIP Form S/P/L style weekly export preview (OH_VIEW)
  GET  /api/oh/federation/ihip/download?week=&fmt=csv|json&agreement_id=   download, logged (admin, coordinator, dso)
  GET  /api/oh/federation/nohm/catalogue           dataset catalogue with metadata records (OH_VIEW)
  GET  /api/oh/federation/nohm/schema              documented JSON schema of the aggregate export
  GET  /api/oh/federation/nohm/preview?weeks=      aggregate signal counts (OH_VIEW)
  GET  /api/oh/federation/nohm/download?weeks=&agreement_id=     JSON download, logged (export roles)
  GET  /api/oh/federation/state/preview?days=      verified X4 cross-pillar event feed (OH_VIEW)
  GET  /api/oh/federation/state/download?days=&agreement_id=     JSON download, logged (export roles)
  POST /api/oh/federation/push/{ihip|nohm|state}   connector stub: disabled, logs the attempt (export roles)
  GET  /api/oh/federation/ledger?channel=          data-sharing ledger (OH_VIEW)
  GET  /api/oh/federation/replication              LSGI tracker, live LSGIs read from geo_lsgi (OH_VIEW)
  POST /api/oh/federation/replication/stage        {lsgi_key, stage, done, note} (admin, coordinator)
  GET  /api/oh/federation/evaluation               OH-EpiCap rounds, summary, external evaluator (OH_VIEW)
  POST /api/oh/federation/evaluation               {round, scores, assessor, notes, assessed_on} (admin, coordinator, scientist)
  POST /api/oh/federation/evaluation/{id}/publish  {report_ref} external report published (admin, coordinator)
Every GET accepts demo=1: invented sample data, no DB reads or writes.
"""
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from . import analytics, idsp
from .db import get_db
from .onehealth import catalogue
from .onehealth import w3_federation as fed
from .onehealth.common import MANAGERS, OH_VIEW
from .onehealth.w3_federation_tables import OhW3FedEpicap, OhW3FedExport
from .security import Principal, require

router = APIRouter(tags=["oh-w3-federation"])
WEB = Path(__file__).resolve().parent.parent / "web"
EXPORTERS = ("admin", "coordinator", "dso")
EVALUATORS = ("admin", "coordinator", "scientist")
VIEW = Depends(require(*OH_VIEW))
EXPORT = Depends(require(*EXPORTERS))
catalogue.set_href("X14", "/oh/federation")


def _week(week: str | None) -> date:
    if not week:
        return idsp.week_start(date.today()) - timedelta(days=7)
    try:
        return idsp.week_start(date.fromisoformat(week))
    except ValueError:
        raise HTTPException(422, "week must be a date, YYYY-MM-DD.")


def _file(text: str, name: str, mime: str) -> Response:
    return Response(text, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/oh/federation", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_w3_federation.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/federation/overview")
def overview(demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    if demo:
        return {"done_when": fed.demo_done_when(), "destinations": {c: fed.destination(c) for c in fed.CHANNELS}, "placeholder": True,
                "ledger_rows": 3, "demo": True, "note": fed.DEMO_NOTE, "can_export": p.role in EXPORTERS}
    return {**fed.overview(db), "can_export": p.role in EXPORTERS, "can_manage": p.role in MANAGERS}


# ---------------------------------------------------------------- 1 IHIP
def _ihip(db, p, week, demo):
    ws = _week(week)
    if demo:
        return fed.demo_ihip(ws)
    codes = [s.code for s in analytics.site_codes(db, False, p.sites)]
    return fed.ihip_export(db, codes, ws)


@router.get("/api/oh/federation/ihip/preview")
def ihip_preview(week: str | None = None, demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    d = _ihip(db, p, week, demo)
    return {**d, "destination": fed.destination("ihip"), "agreement": fed.agreement_for(db, "ihip") if not demo else {"id": None, "ref": "Sample DSA"}}


@router.get("/api/oh/federation/ihip/download")
def ihip_download(week: str | None = None, fmt: str = Query("csv", pattern="^(csv|json)$"), demo: int = 0,
                  agreement_id: int | None = None, p: Principal = EXPORT, db: Session = Depends(get_db)):
    d = _ihip(db, p, week, demo)
    text = fed.ihip_csv(d) if fmt == "csv" else fed.json_text(d)
    if not demo:
        fed.log_export(db, p, "ihip", "idsp_weekly_sp+l", d["week_start"], fmt, d["row_count"], agreement_id=agreement_id)
        db.commit()
    return _file(text, f"ihip-forms-{d['week_start']}.{fmt}", "text/csv; charset=utf-8" if fmt == "csv" else "application/json")


# ---------------------------------------------------------------- 2 NOHM
@router.get("/api/oh/federation/nohm/catalogue")
def nohm_catalogue(demo: int = 0, p: Principal = VIEW):
    return {"datasets": fed.catalogue(), "never_shared": fed.NEVER, "destination": fed.destination("nohm")}


@router.get("/api/oh/federation/nohm/schema")
def nohm_schema(p: Principal = VIEW):
    return fed.NOHM_SCHEMA


@router.get("/api/oh/federation/nohm/preview")
def nohm_preview(weeks: int = Query(12, ge=1, le=52), demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    d = fed.demo_nohm(weeks) if demo else fed.nohm_export(db, weeks)
    return {**d, "destination": fed.destination("nohm"), "agreement": {"id": None, "ref": "Sample DSA"} if demo else fed.agreement_for(db, "nohm")}


@router.get("/api/oh/federation/nohm/download")
def nohm_download(weeks: int = Query(12, ge=1, le=52), demo: int = 0, agreement_id: int | None = None,
                  p: Principal = EXPORT, db: Session = Depends(get_db)):
    d = fed.demo_nohm(weeks) if demo else fed.nohm_export(db, weeks)
    if not demo:
        fed.log_export(db, p, "nohm", "signals_ward_week", f"{weeks} weeks from {d['period']['from']}", "json", d["row_count"], agreement_id=agreement_id)
        db.commit()
    return _file(fed.json_text(d), f"nohm-signals-{date.today().isoformat()}.json", "application/json")


# ---------------------------------------------------------------- 3 State
@router.get("/api/oh/federation/state/preview")
def state_preview(days: int = Query(30, ge=1, le=365), demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    d = fed.demo_state() if demo else fed.state_feed(db, days)
    return {**d, "destination": fed.destination("state"), "agreement": {"id": None, "ref": "Sample DSA"} if demo else fed.agreement_for(db, "state")}


@router.get("/api/oh/federation/state/download")
def state_download(days: int = Query(30, ge=1, le=365), demo: int = 0, agreement_id: int | None = None,
                   p: Principal = EXPORT, db: Session = Depends(get_db)):
    d = fed.demo_state() if demo else fed.state_feed(db, days)
    if not demo:
        fed.log_export(db, p, "state", "x4_cross_pillar", f"last {days} days", "json", d["row_count"], agreement_id=agreement_id)
        db.commit()
    return _file(fed.json_text(d), f"state-events-{date.today().isoformat()}.json", "application/json")


@router.post("/api/oh/federation/push/{channel}")
def push(channel: str, p: Principal = EXPORT, db: Session = Depends(get_db)):
    """Connector stub. Outside systems are not connected: this records the attempt and sends nothing."""
    if channel not in fed.CHANNELS:
        raise HTTPException(404, "Unknown destination.")
    dest = fed.destination(channel)
    fed.log_export(db, p, channel, "push_attempt", "-", "json", 0, delivery="push_disabled", note="connector disabled; nothing sent")
    db.commit()
    return {"sent": False, "reason": "The connector for " + dest["name"] + " is a disabled stub (no endpoint confirmed). Download the file instead.",
            "connector": dest["connector"]}


# ---------------------------------------------------------------- 4 ledger
@router.get("/api/oh/federation/ledger")
def ledger(channel: str | None = None, demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    if demo:
        return {"rows": fed.demo_ledger(), "demo": True, "note": fed.DEMO_NOTE}
    q = db.query(OhW3FedExport).order_by(OhW3FedExport.at.desc(), OhW3FedExport.id.desc())
    if channel:
        q = q.filter(OhW3FedExport.channel == channel)
    return {"rows": [fed.ledger_dict(r) for r in q.limit(500)]}


# ---------------------------------------------------------------- 5 replication
@router.get("/api/oh/federation/replication")
def replication(demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    return fed.demo_replication() if demo else fed.replication(db)


@router.post("/api/oh/federation/replication/stage")
def stage(body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    on = None
    if body.get("done_on"):
        try:
            on = date.fromisoformat(body["done_on"])
        except ValueError:
            raise HTTPException(422, "done_on must be a date.")
    try:
        fed.set_stage(db, p, str(body.get("lsgi_key", "")), str(body.get("stage", "")), bool(body.get("done")), body.get("note"), on)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return fed.replication(db)


# ---------------------------------------------------------------- 6 evaluation
@router.get("/api/oh/federation/evaluation")
def evaluation(demo: int = 0, p: Principal = VIEW, db: Session = Depends(get_db)):
    return fed.demo_evaluation() if demo else {**fed.evaluation(db), "can_enter": p.role in EVALUATORS, "can_publish": p.role in MANAGERS}


@router.post("/api/oh/federation/evaluation")
def evaluation_save(body: dict = Body(...), p: Principal = Depends(require(*EVALUATORS)), db: Session = Depends(get_db)):
    on = None
    if body.get("assessed_on"):
        try:
            on = date.fromisoformat(body["assessed_on"])
        except ValueError:
            raise HTTPException(422, "assessed_on must be a date.")
    try:
        r = fed.save_epicap(db, p, str(body.get("round", "")), body.get("scores") or {}, body.get("assessor"), (body.get("notes") or None) and str(body["notes"])[:2000], on)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return fed.epicap_dict(r)


@router.post("/api/oh/federation/evaluation/{rid}/publish")
def evaluation_publish(rid: int, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    r = db.get(OhW3FedEpicap, rid)
    if not r or r.round != "external":
        raise HTTPException(404, "No such external evaluation.")
    ref = str(body.get("report_ref") or "").strip()
    if not ref:
        raise HTTPException(422, "Give the link or reference of the published report.")
    r.published, r.report_ref = True, ref[:300]
    db.commit()
    return fed.epicap_dict(r)
