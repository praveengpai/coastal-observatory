"""Wave 2 scale-up: rollout board, readiness, coverage, Kochi flat/colony clusters, NIO server move register and the
X15 MAGICS Project Hub hand-off outbox. Registered automatically; tables created by init_db (imported here).

  GET   /oh/scale                                   page
  GET   /api/w2/scale/summary                       board, coverage, readiness, clusters, outbox counts (VIEW)
  POST  /api/w2/scale/seed                          seed registry from placeholders (managers)
  PATCH /api/w2/scale/units/{code}                  stage / targets / modules / planned date / note (managers)
  PUT   /api/w2/scale/units/{code}/checklist/{item} tick or untick a readiness item (managers)
  GET   /api/w2/scale/clusters, POST /clusters      Kochi flat / colony clusters (managers write)
  GET   /api/w2/scale/nio, PATCH /nio/{key}         NIO server move status register (managers write)
  GET   /api/w2/scale/handoffs                      outbox (VIEW)
  POST  /api/w2/scale/handoffs                      add a hand-off (managers)
  POST  /api/w2/scale/handoffs/from-response/{id}   draft hand-offs from an epidemic response's MAGICS actions (managers)
  POST  /api/w2/scale/handoffs/from-signal/{id}     draft one hand-off from an Event Desk signal (managers)
  PATCH /api/w2/scale/handoffs/{id}                 edit draft, mark ready or cancelled (managers)
  GET   /api/w2/scale/hub/export                    JSON export Project Hub can consume (VIEW); ?mark=1 batch-marks as exported (managers)
  POST  /api/w2/scale/hub/status                    Project Hub status sync-back (X-API-Key with scope w2_scale, or managers)
Nothing is sent to Project Hub by this app.
"""
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import models as m
from .brain import connectors
from .db import get_db
from .onehealth import catalogue
from .onehealth.common import MANAGERS
from .onehealth.core_tables import OhSignal
from .security import Principal, require
from .wave2 import scale
from .wave2.scale_tables import W2Handoff, W2NioStep, W2ScaleCheck, W2ScaleUnit, W2UrbanCluster

router = APIRouter(tags=["w2-scale"])
WEB = Path(__file__).resolve().parent.parent / "web"
VIEW = ("admin", "coordinator", "scientist", "dso", "mo")
KEY_SCOPE = "w2_scale"


def _unit(db: Session, code: str) -> W2ScaleUnit:
    u = db.get(W2ScaleUnit, code)
    if not u:
        raise HTTPException(404, "Unknown rollout unit.")
    return u


def _date(v) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD.")


@router.get("/oh/scale", include_in_schema=False)
def scale_page():
    return FileResponse(WEB / "oh_scale.html", headers={"Cache-Control": "no-store"})


def _handoff_row(r: W2Handoff) -> dict:
    return {"id": r.id, "ref": f"w2h-{r.id}", "sop_id": r.sop_id, "title": r.title, "title_ml": r.title_ml, "team": r.team,
            "due_date": r.due_date.isoformat() if r.due_date else None, "source_kind": r.source_kind,
            "source_key": r.source_key, "unit_code": r.unit_code, "status": r.status, "hub_status": r.hub_status,
            "hub_note": r.hub_note, "hub_updated_at": r.hub_updated_at.isoformat() if r.hub_updated_at else None,
            "export_batch": r.export_batch}


def _checks(db: Session) -> dict:
    items = {r["key"]: r for r in scale.cfg().get("readiness_items", [])}
    out: dict = {}
    for c in db.query(W2ScaleCheck).order_by(W2ScaleCheck.id):
        out.setdefault(c.unit_code, []).append({"item": c.item, "en": items.get(c.item, {}).get("en", c.item),
                                                "ml": items.get(c.item, {}).get("ml"), "done": c.done,
                                                "done_by": c.done_by, "note": c.note,
                                                "done_at": c.done_at.isoformat() if c.done_at else None})
    return out


@router.get("/api/w2/scale/summary")
def summary(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    if db.query(W2ScaleUnit).count() == 0:
        scale.seed(db)
        db.commit()
    units = db.query(W2ScaleUnit).order_by(W2ScaleUnit.kind, W2ScaleUnit.code).all()
    rows = [scale.unit_row(db, u, p.pii) for u in units]
    cov = scale.coverage(db, p.pii)
    out = db.query(W2Handoff)
    pending = out.filter(W2Handoff.status.in_(("draft", "ready"))).count()
    behind = [r["name"] for r in rows if r["overdue"]]
    head = (f"{sum(1 for r in rows if r['stage'] == 'modules_live')} of {len(rows)} rollout units are live; "
            f"{len(behind)} behind plan; {pending} hand-offs waiting for a person to send.")
    return {"headline": head, "headline_ml": f"{len(rows)} റോൾഔട്ട് യൂണിറ്റുകളിൽ {len(behind)} എണ്ണം പദ്ധതിയെക്കാൾ പിന്നിലാണ്.",
            "stages": scale.stages(), "stage_labels": scale.cfg().get("stage_labels", {}), "units": rows, "coverage": cov,
            "checklists": _checks(db), "clusters": [scale.cluster_row(db, c, p.pii) for c in db.query(W2UrbanCluster).order_by(W2UrbanCluster.code)],
            "nio": _nio(db), "handoffs": [_handoff_row(r) for r in out.order_by(W2Handoff.id.desc()).limit(200)],
            "hub": {"enabled": bool(scale.hub_cfg().get("enabled")), "base_url": scale.hub_cfg().get("base_url"),
                    "sops": scale.mappable_sops()},
            "can_edit": p.role in MANAGERS, "placeholder": any(r["placeholder"] for r in rows),
            "placeholders": scale.unconfirmed(), "module_codes": scale.cfg().get("module_codes_wave", [])}


@router.post("/api/w2/scale/seed")
def seed_now(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    res = scale.seed(db)
    db.commit()
    return res


@router.patch("/api/w2/scale/units/{code}")
def patch_unit(code: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    u = _unit(db, code)
    if "stage" in body:
        try:
            scale.set_stage(db, u, str(body["stage"]), p.username, body.get("stage_note"))
        except ValueError as e:
            raise HTTPException(400, str(e))
    if "targets" in body and isinstance(body["targets"], dict):
        u.targets = {**(u.targets or {}), **{k: int(v) for k, v in body["targets"].items() if str(v).lstrip("-").isdigit() and int(v) >= 0}}
    if "modules_live" in body and isinstance(body["modules_live"], list):
        known = {mod["code"] for mod in catalogue.MODULES}
        bad = [c for c in body["modules_live"] if c not in known]
        if bad:
            raise HTTPException(400, f"Unknown module codes: {', '.join(map(str, bad))}.")
        u.modules_live = sorted(set(body["modules_live"]), key=scale._code_key)
    if "planned_date" in body:
        u.planned_date = _date(body["planned_date"])
    if "note" in body:
        u.note = str(body["note"] or "")[:1000] or None
    if "confirmed" in body:
        u.placeholder = not bool(body["confirmed"])
    u.updated_at, u.updated_by = datetime.utcnow(), p.username
    db.commit()
    return scale.unit_row(db, u, True)


@router.put("/api/w2/scale/units/{code}/checklist/{item}")
def tick(code: str, item: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    _unit(db, code)
    c = db.query(W2ScaleCheck).filter_by(unit_code=code, item=item).first()
    if not c:
        raise HTTPException(404, "Unknown checklist item.")
    c.done = bool(body.get("done"))
    c.done_at, c.done_by = (datetime.utcnow(), p.username) if c.done else (None, None)
    if "note" in body:
        c.note = str(body["note"] or "")[:300] or None
    db.commit()
    return {"unit": code, "item": item, "done": c.done}


# ------------------------------------------------------------------ Kochi clusters

@router.get("/api/w2/scale/clusters")
def clusters(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return [scale.cluster_row(db, c, p.pii) for c in db.query(W2UrbanCluster).order_by(W2UrbanCluster.code)]


@router.post("/api/w2/scale/clusters")
def upsert_cluster(body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    code = str(body.get("code", "")).strip().upper()
    if not code or not body.get("name"):
        raise HTTPException(400, "code and name are required.")
    c = db.get(W2UrbanCluster, code) or W2UrbanCluster(code=code, name=body["name"])
    db.add(c)
    c.name, c.name_ml = str(body["name"])[:200], body.get("name_ml")
    c.kind = body.get("kind", c.kind or "flats")
    if c.kind not in ("flats", "colony"):
        raise HTTPException(400, "kind must be flats or colony.")
    if body.get("lsgi_no"):
        c.lsgi_no = str(body["lsgi_no"])
    if int(c.lsgi_no) < 900:
        raise HTTPException(400, "Corporation LSGI numbers are 900 + serial.")
    for k in ("division_nos", "premises_ids"):
        if k in body:
            setattr(c, k, [str(x) for x in body[k]])
    for k in ("households_est", "lat", "lon", "site_code"):
        if k in body:
            setattr(c, k, body[k])
    c.placeholder = not bool(body.get("confirmed", False))
    found = scale.resolve_cluster(db, c)
    db.commit()
    return {**scale.cluster_row(db, c, True), "wards_found": found}


@router.post("/api/w2/scale/clusters/resolve")
def resolve_all(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    res = {c.code: scale.resolve_cluster(db, c) for c in db.query(W2UrbanCluster)}
    db.commit()
    return res


# ------------------------------------------------------------------ NIO server move

def _nio(db: Session) -> dict:
    steps = db.query(W2NioStep).order_by(W2NioStep.seq).all()
    n = {s: sum(1 for x in steps if x.status == s) for s in scale.NIO_STATUSES}
    return {"target_host": scale.cfg().get("nio_server_move", {}).get("target_host"), "counts": n,
            "runbook": "docs/W2_NIO_SERVER_MOVE.md",
            "steps": [{"key": s.key, "seq": s.seq, "phase": s.phase, "title": s.title_en, "title_ml": s.title_ml,
                       "status": s.status, "owner": s.owner, "due": s.due.isoformat() if s.due else None, "note": s.note}
                      for s in steps]}


@router.get("/api/w2/scale/nio")
def nio(p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return _nio(db)


@router.patch("/api/w2/scale/nio/{key}")
def nio_patch(key: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    s = db.get(W2NioStep, key)
    if not s:
        raise HTTPException(404, "Unknown step.")
    if "status" in body:
        if body["status"] not in scale.NIO_STATUSES:
            raise HTTPException(400, f"status must be one of {', '.join(scale.NIO_STATUSES)}.")
        s.status = body["status"]
    for k, n in (("owner", 80), ("note", 400)):
        if k in body:
            setattr(s, k, str(body[k] or "")[:n] or None)
    if "due" in body:
        s.due = _date(body["due"])
    s.updated_at, s.updated_by = datetime.utcnow(), p.username
    db.commit()
    return _nio(db)


# ------------------------------------------------------------------ Project Hub outbox

@router.get("/api/w2/scale/handoffs")
def handoffs(status: str | None = None, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    q = db.query(W2Handoff)
    if status:
        q = q.filter(W2Handoff.status == status)
    return [_handoff_row(r) for r in q.order_by(W2Handoff.id.desc()).limit(500)]


@router.post("/api/w2/scale/handoffs")
def create_handoff(body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    title = str(body.get("title", "")).strip()
    if len(title) < 5:
        raise HTTPException(400, "A title of at least 5 characters is required.")
    try:
        row, new = scale.add_handoff(db, source_kind=body.get("source_kind", "manual"),
                                     source_key=str(body.get("source_key") or f"manual:{datetime.utcnow().timestamp()}"),
                                     title=title, actor=p.username, sop_id=body.get("sop_id"), team=body.get("team"),
                                     due=_date(body.get("due_date")), ward_id=body.get("ward_id"), unit_code=body.get("unit_code"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {**_handoff_row(row), "created": new}


@router.post("/api/w2/scale/handoffs/from-response/{rid}")
def from_response(rid: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    """Read-only on the epidemic response; its MAGICS actions become draft hand-offs (idempotent)."""
    from .epidemic_models import EpiResponse
    r = db.get(EpiResponse, rid)
    if not r:
        raise HTTPException(404, "Unknown response.")
    made = 0
    for a in (r.plan or {}).get("actions", []):
        if a.get("kind") != "magics" or not a.get("include", True):
            continue
        _, new = scale.add_handoff(db, source_kind="response", source_key=f"{rid}:{a.get('key')}", title=a["text_en"],
                                   title_ml=a.get("text_ml"), actor=p.username, ward_id=r.ward_id,
                                   due=_date(str(a.get("due", ""))[:10]))
        made += new
    db.commit()
    return {"response_id": rid, "created": made}


@router.post("/api/w2/scale/handoffs/from-signal/{sid}")
def from_signal(sid: int, body: dict = Body(default={}), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    s = db.get(OhSignal, sid)
    if not s:
        raise HTTPException(404, "Unknown signal.")
    row, new = scale.add_handoff(db, source_kind="signal", source_key=str(sid), title=body.get("title") or s.title_en,
                                 title_ml=s.title_ml, actor=p.username, sop_id=body.get("sop_id"), team=body.get("team"),
                                 due=_date(body.get("due_date")), ward_id=s.ward_id)
    db.commit()
    return {**_handoff_row(row), "created": new}


@router.patch("/api/w2/scale/handoffs/{hid}")
def patch_handoff(hid: int, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    r = db.get(W2Handoff, hid)
    if not r:
        raise HTTPException(404, "Unknown hand-off.")
    if r.status in ("exported",) and set(body) - {"status"}:
        raise HTTPException(409, "An exported hand-off cannot be edited; cancel it and add a new one.")
    if "status" in body:
        if body["status"] not in scale.HANDOFF_STATUSES or body["status"] == "exported":
            raise HTTPException(400, "status must be draft, ready or cancelled (exporting marks it exported).")
        r.status = body["status"]
    if "sop_id" in body:
        if body["sop_id"] not in scale.hub_cfg().get("sop_titles", {}):
            raise HTTPException(400, "Unknown SOP id.")
        r.sop_id = body["sop_id"]
    if "team" in body and str(body["team"]).strip():
        r.team = str(body["team"])[:80]
    if "due_date" in body:
        r.due_date = _date(body["due_date"])
    if "title" in body and len(str(body["title"]).strip()) >= 5:
        r.title = scale.scrub(str(body["title"]).strip())
    r.history = (r.history or []) + [{"at": datetime.utcnow().isoformat(), "by": p.username, "event": "edited:" + ",".join(sorted(body))}]
    db.commit()
    return _handoff_row(r)


@router.get("/api/w2/scale/hub/export")
def hub_export(mark: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    """Ready hand-offs in the Project Hub shape. A person downloads this (or the Hub pulls it); nothing is sent."""
    rows = db.query(W2Handoff).filter_by(status="ready").order_by(W2Handoff.id).all()
    payload = scale.export_payload(db, rows)
    if mark:
        if p.role not in MANAGERS:
            raise HTTPException(403, "Only admin or coordinator can mark a batch as exported.")
        batch = datetime.utcnow().strftime("B%y%m%d%H%M")
        for r in rows:
            r.status, r.export_batch, r.exported_at, r.hub_status = "exported", batch, datetime.utcnow(), "open"
            r.history = (r.history or []) + [{"at": datetime.utcnow().isoformat(), "by": p.username, "event": f"exported:{batch}"}]
        payload["batch"] = batch
        db.commit()
    return payload


def hub_actor(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """Project Hub (ingest key scoped w2_scale) or a signed-in admin / coordinator."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_scale.")
        return f"key:{row.id}"
    from .security import current_user
    p = current_user(request, db)
    if p.role not in MANAGERS:
        raise HTTPException(403, "Your role cannot post status.")
    return p.username


@router.post("/api/w2/scale/hub/status")
def hub_status(body: dict | list = Body(...), actor: str = Depends(hub_actor), db: Session = Depends(get_db)):
    items = body if isinstance(body, list) else body.get("items")
    if not isinstance(items, list):
        raise HTTPException(400, "Send {\"items\": [{\"id\": \"w2h-1\", \"status\": \"done\"}]}.")
    res = scale.apply_status(db, [i for i in items if isinstance(i, dict)], actor)
    db.commit()
    return res
