"""X11 research and open data (Wave 2).

  GET  /oh/opendata                               page
  GET  /api/w2/opendata/summary                   counts, licence, suppression rule (any signed-in role)
  GET  /api/w2/opendata/datasets                  catalogue (any signed-in role)
  PUT  /api/w2/opendata/datasets/{key}            edit entry / set published (admin, coordinator)
  GET  /api/w2/opendata/datasets/{key}/export.csv de-identified ward-level CSV, cells of 1-4 blank (any signed-in role;
                                                  unpublished datasets: admin, coordinator, scientist only)
  GET/POST /api/w2/opendata/requests              research requests (any signed-in role submits; managers see all)
  POST /api/w2/opendata/requests/{id}/decision    governance committee decision (admin, coordinator)
  GET/POST /api/w2/opendata/publications, PUT .../publications/{id}   pipeline register
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue
from .security import Principal, current_user, require
from .wave2 import knowledge_tables, opendata  # noqa: F401 (creates tables)
from .wave2.knowledge_tables import W2OpenDataset, W2OpenPublication, W2OpenRequest

router = APIRouter(tags=["w2-opendata"])
WEB = Path(__file__).resolve().parent.parent / "web"
MANAGERS = ("admin", "coordinator")
EDITORS = ("admin", "coordinator", "scientist")
catalogue.set_href("X11", "/oh/opendata")


def _ds(db: Session, key: str) -> W2OpenDataset:
    d = db.query(W2OpenDataset).filter_by(key=key).first()
    if d is None:
        raise HTTPException(404, "No such dataset.")
    return d


def _seed(db: Session) -> None:
    if db.query(W2OpenDataset).count() == 0:
        opendata.seed_catalogue(db)
        db.commit()


@router.get("/oh/opendata", include_in_schema=False)
def opendata_page():
    return FileResponse(WEB / "oh_opendata.html", headers={"Cache-Control": "no-store"})


@router.get("/api/w2/opendata/summary")
def summary(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _seed(db)
    return {**opendata.summary(db), "me": p.role, "can_manage": p.role in MANAGERS, "can_edit": p.role in EDITORS}


@router.get("/api/w2/opendata/datasets")
def datasets(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    _seed(db)
    return [{"key": d.key, "title": d.title, "description": d.description, "owner": d.owner, "licence": d.licence,
             "update_frequency": d.update_frequency, "columns": d.columns, "doi": d.doi, "exportable": bool(d.builder),
             "published": d.published, "placeholder": d.placeholder} for d in db.query(W2OpenDataset).order_by(W2OpenDataset.id)]


@router.put("/api/w2/opendata/datasets/{key}")
def edit_dataset(key: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    d = _ds(db, key)
    for f in ("title", "description", "owner", "licence", "update_frequency", "doi"):
        if f in body:
            setattr(d, f, body[f])
    for f in ("published", "placeholder"):
        if f in body:
            setattr(d, f, bool(body[f]))
    db.commit()
    return {"ok": True}


@router.get("/api/w2/opendata/datasets/{key}/export.csv")
def export(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    d = _ds(db, key)
    if not d.published and p.role not in EDITORS:
        raise HTTPException(403, "This dataset has not been released by the governance committee yet.")
    try:
        text = opendata.export_csv(db, d, p.username)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return Response(text, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{d.key}.csv"'})


def _r(r: W2OpenRequest, db: Session) -> dict:
    return {"id": r.id, "requester": r.requester, "affiliation": r.affiliation, "purpose": r.purpose,
            "ethics_approval_no": r.ethics_approval_no, "datasets": r.datasets, "status": r.status,
            "decided_by": r.decided_by, "decided_on": r.decided_on.isoformat() if r.decided_on else None,
            "decision_note": r.decision_note, "agreement": opendata.agreement_info(db, r.agreement_id),
            "submitted_at": r.submitted_at.isoformat()}


@router.get("/api/w2/opendata/requests")
def requests_list(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(W2OpenRequest)
    if p.role not in EDITORS:
        q = q.filter_by(submitted_by=p.username)
    return [_r(r, db) for r in q.order_by(W2OpenRequest.id.desc()).limit(300)]


@router.post("/api/w2/opendata/requests")
def submit(body: dict = Body(...), p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        r = opendata.submit_request(db, p.username, requester=body.get("requester", ""), purpose=body.get("purpose", ""),
                                    datasets=body.get("datasets") or [], affiliation=body.get("affiliation"),
                                    contact=body.get("contact"), ethics_approval_no=body.get("ethics_approval_no"))
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    db.commit()
    return _r(r, db)


@router.post("/api/w2/opendata/requests/{rid}/decision")
def decide(rid: int, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    r = db.get(W2OpenRequest, rid)
    if r is None:
        raise HTTPException(404, "No such request.")
    try:
        opendata.decide_request(db, r, p.username, decision=body.get("decision", ""), note=body.get("note"),
                                agreement_id=body.get("agreement_id"))
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    db.commit()
    return _r(r, db)


@router.get("/api/w2/opendata/publications")
def publications(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": x.id, "title": x.title, "authors": x.authors, "venue": x.venue, "status": x.status,
             "datasets": x.datasets, "doi": x.doi, "target_date": x.target_date.isoformat() if x.target_date else None}
            for x in db.query(W2OpenPublication).order_by(W2OpenPublication.id.desc())]


@router.post("/api/w2/opendata/publications")
def add_pub(body: dict = Body(...), p: Principal = Depends(require(*EDITORS)), db: Session = Depends(get_db)):
    if not (body.get("title") or "").strip():
        raise HTTPException(400, "A title is needed.")
    x = W2OpenPublication(title=body["title"].strip(), authors=body.get("authors"), venue=body.get("venue"),
                          datasets=body.get("datasets") or [], doi=body.get("doi"), updated_by=p.username,
                          target_date=date.fromisoformat(body["target_date"]) if body.get("target_date") else None)
    db.add(x)
    db.commit()
    return {"id": x.id}


@router.put("/api/w2/opendata/publications/{pid}")
def update_pub(pid: int, body: dict = Body(...), p: Principal = Depends(require(*EDITORS)), db: Session = Depends(get_db)):
    x = db.get(W2OpenPublication, pid)
    if x is None:
        raise HTTPException(404, "No such publication.")
    if body.get("doi"):
        x.doi = body["doi"]
    try:
        if body.get("status"):
            opendata.set_publication_status(x, body["status"], p.username)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return {"ok": True}
