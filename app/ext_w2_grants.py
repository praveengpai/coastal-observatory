"""Per-surveyor field permissions (docs/W2_GRANTS.md). Registered automatically (ext_* module).

  GET  /oh/grants                          page (admin, coordinator)
  GET  /api/w2/grants                      surveyors with their capabilities, and the capability list
  PUT  /api/w2/grants/{username}/{cap}     {"on": true|false, "note": "..."}  grant or withdraw (admin, coordinator)
  GET  /api/w2/grants/mine                 the signed-in user's capabilities and their pages
"""
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .db import get_db
from .models import User
from .security import Principal, current_user, require
from .wave2 import grants
from .wave2.grants_tables import W2FieldGrant  # noqa: F401  (table)

router = APIRouter(tags=["w2-grants"])
WEB = Path(__file__).resolve().parent.parent / "web"
MANAGE = ("admin", "coordinator")


@router.get("/oh/grants", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_grants.html", headers={"Cache-Control": "no-store"})


@router.get("/api/w2/grants")
def list_grants(p: Principal = Depends(require(*MANAGE)), db: Session = Depends(get_db)):
    users = db.query(User).filter(User.role == "surveyor").order_by(User.username).all()
    return {"capabilities": [{"key": k, "en": v["en"], "ml": v["ml"], "page": v["page"]}
                             for k, v in grants.CAPABILITIES.items()],
            "surveyors": [{"username": u.username, "full_name": u.full_name, "active": u.active,
                           "capabilities": grants.capabilities_of(db, u.username)} for u in users]}


@router.put("/api/w2/grants/{username}/{cap}")
def put_grant(username: str, cap: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGE)),
              db: Session = Depends(get_db)):
    user = db.get(User, username)
    if user is None or user.role != "surveyor":
        raise HTTPException(404, "No surveyor with that username.")
    if cap not in grants.CAPABILITIES:
        raise HTTPException(404, "Unknown permission.")
    on = bool(body.get("on"))
    grants.set_grant(db, username, cap, on, p.username, (body.get("note") or None))
    db.commit()
    return {"username": username, "capabilities": grants.capabilities_of(db, username)}


@router.get("/api/w2/grants/mine")
def mine(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    caps = grants.capabilities_of(db, p.username)
    return {"capabilities": [{"key": c, "en": grants.CAPABILITIES[c]["en"], "ml": grants.CAPABILITIES[c]["ml"],
                              "page": grants.CAPABILITIES[c]["page"]} for c in caps]}
