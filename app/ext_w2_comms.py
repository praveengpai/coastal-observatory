"""X8 risk communication (Wave 2): advisory templates, approval workflow, WhatsApp outbox (nothing sent), rumour log.

  GET  /oh/comms                              page
  GET  /api/w2/comms/summary                  counts + WhatsApp config state (view roles)
  GET  /api/w2/comms/templates                bilingual template library (view roles)
  PUT  /api/w2/comms/templates/{key}          edit a template; ML edit clears the machine flag (admin, coordinator, scientist, mo)
  GET  /api/w2/comms/messages?status=         messages (view roles)
  POST /api/w2/comms/messages                 create a draft from a template or free text (compose roles)
  PUT  /api/w2/comms/messages/{id}            edit; sends the message back to draft (compose roles)
  POST /api/w2/comms/messages/{id}/approve    MO approval (mo, admin)
  POST /api/w2/comms/messages/{id}/reject     (mo, admin; note needed)
  POST /api/w2/comms/messages/{id}/publish    approved only; household page / ward channel / WhatsApp outbox (mo, admin, coordinator)
  POST /api/w2/comms/messages/{id}/withdraw
  GET  /api/w2/comms/public?ward_id=          PUBLIC read: published household-page messages only
  GET  /api/w2/comms/outbox                   WhatsApp outbox rows; POST .../outbox/{id}/handled marks "sent by hand"
  GET/POST /api/w2/comms/rumours, PUT /api/w2/comms/rumours/{id}
"""
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue
from .onehealth.common import OH_VIEW
from .security import Principal, require
from .wave2 import comms
from .wave2.knowledge_tables import (HAZARDS, W2CommsMessage, W2CommsOutbox, W2CommsRumour,  # noqa: F401 (creates tables)
                                     W2CommsTemplate)
from .wave2 import knowledge_tables  # noqa: F401

router = APIRouter(tags=["w2-comms"])
WEB = Path(__file__).resolve().parent.parent / "web"
VIEW_ROLES = OH_VIEW + ("asha", "ward")
COMPOSE = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "vet")
APPROVE = ("mo", "admin")
PUBLISH = ("mo", "admin", "coordinator")
TEMPLATE_EDIT = ("admin", "coordinator", "scientist", "mo")
RUMOUR_ROLES = VIEW_ROLES + ("surveyor",)
catalogue.set_href("X8", "/oh/comms")


def _bad(e: Exception):
    raise HTTPException(400, str(e))


def _msg(db: Session, mid: int) -> W2CommsMessage:
    m = db.get(W2CommsMessage, mid)
    if m is None:
        raise HTTPException(404, "No such message.")
    return m


def _m(m: W2CommsMessage) -> dict:
    return {"id": m.id, "template_key": m.template_key, "hazard": m.hazard, "audience": m.audience, "ward_id": m.ward_id,
            "lsgi_id": m.lsgi_id, "text_en": m.text_en, "text_ml": m.text_ml, "ml_machine": m.ml_machine,
            "ml_note": comms.ML_NOTE if m.ml_machine else None, "channels": m.channels, "status": m.status,
            "created_by": m.created_by, "approved_by": m.approved_by, "created_at": m.created_at.isoformat(),
            "published_at": m.published_at.isoformat() if m.published_at else None,
            "expires_on": m.expires_on.isoformat() if m.expires_on else None, "note": m.note}


@router.get("/oh/comms", include_in_schema=False)
def comms_page():
    return FileResponse(WEB / "oh_comms.html", headers={"Cache-Control": "no-store"})


@router.get("/api/w2/comms/summary")
def summary(p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    comms.seed_templates(db)
    db.commit()
    return {**comms.summary(db), "hazards": list(HAZARDS), "roles": {"compose": COMPOSE, "approve": APPROVE, "publish": PUBLISH},
            "me": p.role}


@router.get("/api/w2/comms/templates")
def templates(p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    comms.seed_templates(db)
    db.commit()
    return [{"key": t.key, "hazard": t.hazard, "title_en": t.title_en, "text_en": t.text_en, "text_ml": t.text_ml,
             "ml_machine": t.ml_machine, "ml_reviewed_by": t.ml_reviewed_by, "audience": t.audience}
            for t in db.query(W2CommsTemplate).filter_by(active=True).order_by(W2CommsTemplate.id)]


@router.put("/api/w2/comms/templates/{key}")
def edit_template(key: str, body: dict = Body(...), p: Principal = Depends(require(*TEMPLATE_EDIT)),
                  db: Session = Depends(get_db)):
    t = db.query(W2CommsTemplate).filter_by(key=key).first()
    if t is None:
        raise HTTPException(404, "No such template.")
    if body.get("text_en"):
        t.text_en = body["text_en"]
    if body.get("text_ml"):
        t.text_ml = body["text_ml"]
    if body.get("ml_reviewed"):
        t.ml_machine, t.ml_reviewed_by = False, p.username
    db.commit()
    return {"ok": True}


@router.get("/api/w2/comms/messages")
def messages(status: str | None = None, p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    q = db.query(W2CommsMessage)
    if status:
        q = q.filter_by(status=status)
    return [_m(m) for m in q.order_by(W2CommsMessage.id.desc()).limit(300)]


@router.post("/api/w2/comms/messages")
def create_message(body: dict = Body(...), p: Principal = Depends(require(*COMPOSE)), db: Session = Depends(get_db)):
    comms.seed_templates(db)
    try:
        exp = date.fromisoformat(body["expires_on"]) if body.get("expires_on") else None
        m = comms.create_message(db, user=p.username, template_key=body.get("template_key"), hazard=body.get("hazard"),
                                 audience=body.get("audience", "ward"), ward_id=body.get("ward_id"),
                                 lsgi_id=body.get("lsgi_id"), place=body.get("place", ""), text_en=body.get("text_en"),
                                 text_ml=body.get("text_ml"), channels=body.get("channels"), expires_on=exp)
    except (ValueError, KeyError) as e:
        db.rollback()
        _bad(e)
    db.commit()
    return _m(m)


@router.put("/api/w2/comms/messages/{mid}")
def edit_message(mid: int, body: dict = Body(...), p: Principal = Depends(require(*COMPOSE)), db: Session = Depends(get_db)):
    m = _msg(db, mid)
    try:
        comms.edit_message(m, text_en=body.get("text_en"), text_ml=body.get("text_ml"), channels=body.get("channels"))
    except ValueError as e:
        _bad(e)
    db.commit()
    return _m(m)


@router.post("/api/w2/comms/messages/{mid}/approve")
def approve(mid: int, p: Principal = Depends(require(*APPROVE)), db: Session = Depends(get_db)):
    m = _msg(db, mid)
    try:
        comms.approve(m, p.username)
    except ValueError as e:
        _bad(e)
    db.commit()
    return _m(m)


@router.post("/api/w2/comms/messages/{mid}/reject")
def reject(mid: int, body: dict = Body(...), p: Principal = Depends(require(*APPROVE)), db: Session = Depends(get_db)):
    m = _msg(db, mid)
    if not (body.get("note") or "").strip():
        raise HTTPException(400, "Say why the message is rejected.")
    try:
        comms.reject(m, p.username, body["note"])
    except ValueError as e:
        _bad(e)
    db.commit()
    return _m(m)


@router.post("/api/w2/comms/messages/{mid}/publish")
def publish(mid: int, p: Principal = Depends(require(*PUBLISH)), db: Session = Depends(get_db)):
    m = _msg(db, mid)
    try:
        rows = comms.publish(db, m, p.username)
    except ValueError as e:
        raise HTTPException(409, str(e))
    db.commit()
    return {**_m(m), "outbox_rows": len(rows), "whatsapp_enabled": bool(comms.whatsapp_config().get("enabled"))}


@router.post("/api/w2/comms/messages/{mid}/withdraw")
def withdraw(mid: int, p: Principal = Depends(require(*PUBLISH)), db: Session = Depends(get_db)):
    m = _msg(db, mid)
    try:
        comms.withdraw(m)
    except ValueError as e:
        raise HTTPException(409, str(e))
    db.commit()
    return _m(m)


@router.get("/api/w2/comms/public")
def public(ward_id: int | None = None, db: Session = Depends(get_db)):
    """Household page feed. Published and approved messages only; no names of staff."""
    return {"messages": comms.public_messages(db, ward_id)}


@router.get("/api/w2/comms/outbox")
def outbox(p: Principal = Depends(require(*PUBLISH)), db: Session = Depends(get_db)):
    cfg = comms.whatsapp_config()
    rows = db.query(W2CommsOutbox).order_by(W2CommsOutbox.id.desc()).limit(300).all()
    return {"enabled": bool(cfg.get("enabled")), "provider": cfg.get("provider"), "token_env": cfg.get("token_env"),
            "note": "Nothing is sent by the software. Copy the text and send it from the ward channel yourself.",
            "rows": [{"id": o.id, "message_id": o.message_id, "audience_label": o.audience_label, "text": o.text,
                      "status": o.status, "queued_at": o.queued_at.isoformat()} for o in rows]}


@router.post("/api/w2/comms/outbox/{oid}/handled")
def outbox_handled(oid: int, p: Principal = Depends(require(*PUBLISH)), db: Session = Depends(get_db)):
    o = db.get(W2CommsOutbox, oid)
    if o is None:
        raise HTTPException(404, "No such outbox row.")
    o.status, o.handled_by, o.handled_at = "sent_by_hand", p.username, datetime.utcnow()
    db.commit()
    return {"ok": True}


@router.get("/api/w2/comms/rumours")
def rumours(status: str | None = None, p: Principal = Depends(require(*RUMOUR_ROLES)), db: Session = Depends(get_db)):
    q = db.query(W2CommsRumour)
    if status:
        q = q.filter_by(status=status)
    return [{"id": r.id, "heard_at": r.heard_at.isoformat(), "heard_where": r.heard_where, "ward_id": r.ward_id,
             "claim": r.claim, "hazard": r.hazard, "verified": r.verified, "response": r.response,
             "response_message_id": r.response_message_id, "status": r.status}
            for r in q.order_by(W2CommsRumour.id.desc()).limit(300)]


@router.post("/api/w2/comms/rumours")
def add_rumour(body: dict = Body(...), p: Principal = Depends(require(*RUMOUR_ROLES)), db: Session = Depends(get_db)):
    try:
        r = comms.log_rumour(db, p.username, heard_where=body.get("heard_where", ""), claim=body.get("claim", ""),
                             ward_id=body.get("ward_id"), hazard=body.get("hazard") or None,
                             heard_at=date.fromisoformat(body["heard_at"]) if body.get("heard_at") else None)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"id": r.id}


@router.put("/api/w2/comms/rumours/{rid}")
def update_rumour(rid: int, body: dict = Body(...), p: Principal = Depends(require(*COMPOSE)),
                  db: Session = Depends(get_db)):
    r = db.get(W2CommsRumour, rid)
    if r is None:
        raise HTTPException(404, "No such rumour.")
    try:
        comms.update_rumour(db, r, verified=body.get("verified"), response=body.get("response"),
                            status=body.get("status"), response_message_id=body.get("response_message_id"))
    except ValueError as e:
        _bad(e)
    db.commit()
    return {"ok": True}
