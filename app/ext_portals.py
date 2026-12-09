"""Stakeholder portals (docs/PORTALS.md): role-routed views over the brain API.

The pages are static (one SPA, web/portal.html + portal.js + explorer.js); sign-in uses the dashboard token in
sessionStorage, so the HTML itself cannot be gated on the server. The gate is the API: every portal page first calls
GET /api/portal/{name}, which answers 403 for roles that may not open it, and every number on the page comes from
endpoints that check the role again (brain query/catalog with per-code visibility and small-cell suppression).

  GET /portal                    the SPA; it sends the user to their own home
  GET /portal/{name}             the SPA for one portal (404 for unknown names)
  GET /api/portal/me             role, home portal and the portals this role may open
  GET /api/portal/{name}         the gate (403 for other roles) and the portal's description
  GET /api/portal/ward/overview  ward / LSGI page: advisories, upcoming events, follow-up coverage counts (no names)
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .db import get_db
from .security import Principal, current_user

router = APIRouter(tags=["portals"])
WEB = Path(__file__).resolve().parent.parent / "web"
SUPPRESS_BELOW = 5

PORTALS = {
    "magics": {"roles": ("admin", "coordinator"), "title_en": "MAGICS operations",
               "title_ml": "മാജിക്സ് പ്രവർത്തനങ്ങൾ", "layout": "desktop"},
    "health": {"roles": ("admin", "mo", "jphn", "doctor", "medcol"), "title_en": "Health department",
               "title_ml": "ആരോഗ്യ വകുപ്പ്", "layout": "desktop"},
    "dso": {"roles": ("admin", "dso"), "title_en": "District surveillance", "title_ml": "ജില്ലാ നിരീക്ഷണം",
            "layout": "desktop"},
    "nio": {"roles": ("admin", "scientist"), "title_en": "CSIR-NIO science", "title_ml": "CSIR-NIO ശാസ്ത്രം",
            "layout": "desktop"},
    "ward": {"roles": ("admin", "coordinator", "ward"), "title_en": "Ward and LSGI", "title_ml": "വാർഡ്, തദ്ദേശ സ്ഥാപനം",
             "layout": "phone"},
}
# Where each role lands. The ASHA keeps the dashboard landing (My households / Follow-ups due); lab has no portal.
HOME = {"admin": "magics", "coordinator": "magics", "mo": "health", "jphn": "health", "doctor": "health",
        "medcol": "health", "dso": "dso", "scientist": "nio", "ward": "ward",
        "vet": "/oh/animal", "citizen": "/oh/citizen"}     # Wave 1 One Health pages (not portals)


def _href(name: str | None) -> str:
    if name and name.startswith("/"):
        return name
    return f"/portal/{name}" if name else "/"


@router.get("/portal", include_in_schema=False)
def portal_root():
    return FileResponse(WEB / "portal.html", headers={"Cache-Control": "no-store"})


@router.get("/portal/{name}", include_in_schema=False)
def portal_page(name: str):
    if name not in PORTALS:
        raise HTTPException(404, "No such portal.")
    return FileResponse(WEB / "portal.html", headers={"Cache-Control": "no-store"})


@router.get("/api/portal/me")
def portal_me(p: Principal = Depends(current_user)):
    home = HOME.get(p.role)
    return {"role": p.role, "pii": p.pii, "suppressed": not p.pii, "home": home, "home_href": _href(home),
            "portals": [{"name": k, "title_en": v["title_en"], "title_ml": v["title_ml"], "href": _href(k)}
                        for k, v in PORTALS.items() if p.role in v["roles"]]}


@router.get("/api/portal/ward/overview")
def ward_overview(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    """Per area (ward, or project site for records without a ward): community advisories and public alerts, upcoming
    events and follow-up coverage counts. No names and no household codes; counts of 1-4 are hidden for roles
    without names (and the total is then hidden too, so it cannot be derived)."""
    if p.role not in PORTALS["ward"]["roles"]:
        raise HTTPException(403, "Your role cannot open this page.")
    from . import public
    from .epidemic_models import EpiTask
    from .models import GeoLsgi, GeoWard, Site
    from .onboarding_scope import ward_scope

    scope = ward_scope(db, p)
    units = []
    for w in db.query(GeoWard).filter(GeoWard.active.isnot(False)).order_by(GeoWard.lsgi_id, GeoWard.ward_no):
        if scope is not None and w.id not in scope:
            continue
        if p.sites is not None and (not w.site_code or w.site_code not in p.sites):
            continue
        lsgi = db.get(GeoLsgi, w.lsgi_id)
        label = " ".join(x for x in [lsgi.name_en if lsgi else "", f"ward {int(w.ward_no)}" if str(w.ward_no).isdigit()
                                     else str(w.ward_no or ""), w.name_en or ""] if x)
        units.append({"key": f"W:{w.id}", "kind": "ward", "ward_id": w.id, "site_code": w.site_code, "label": label,
                      "lsgi_id": w.lsgi_id, "lsgi": lsgi.name_en if lsgi else None})
    if scope is None:
        for s in db.query(Site).filter(Site.active.isnot(False)).order_by(Site.code):
            if s.site_type == "test" or not p.can_see_site(s.code):
                continue
            units.append({"key": f"S:{s.code}", "kind": "site", "ward_id": None, "site_code": s.code,
                          "label": s.label, "lsgi_id": None, "lsgi": None})

    today = date.today()
    tasks = db.query(EpiTask.ward_id, EpiTask.site_code, EpiTask.status, EpiTask.due).filter(
        EpiTask.kind == "followup", EpiTask.status != "cancelled").all()
    hide = not p.pii

    def small(n):
        return None if (hide and 0 < n < SUPPRESS_BELOW) else n

    out = []
    for u in units:
        mine = [t for t in tasks if (u["ward_id"] and t.ward_id == u["ward_id"]) or
                (not u["ward_id"] and not t.ward_id and t.site_code == u["site_code"])]
        done = sum(1 for t in mine if t.status == "done")
        not_done = sum(1 for t in mine if t.status == "not_done")
        open_ = sum(1 for t in mine if t.status == "open")
        overdue = sum(1 for t in mine if t.status == "open" and t.due and t.due < today)
        parts = {"done": small(done), "not_done": small(not_done), "open": small(open_), "overdue": small(overdue)}
        any_hidden = any(v is None for v in parts.values())
        fu = {**parts, "total": None if any_hidden else len(mine),
              "completion": None if (any_hidden or not len(mine)) else round(done / len(mine), 3),
              "suppressed": [k for k, v in parts.items() if v is None]}
        ward = {"ward_id": u["ward_id"], "site_code": u["site_code"]}
        try:
            alerts = public.alerts_for(db, ward, today)
            events = public.events_for(db, ward, today)
        except Exception:          # public module optional pieces (weather, idsp alert flags)
            db.rollback()
            alerts, events = [], []
        out.append({**{k: u[k] for k in ("key", "kind", "ward_id", "site_code", "label", "lsgi_id", "lsgi")},
                    "advisories": [{k: a.get(k) for k in ("level", "title_en", "title_ml", "body_en", "body_ml",
                                                          "source")} for a in alerts],
                    "events": events, "followups": fu})
    return {"units": out, "suppression": {"applies": hide, "threshold": SUPPRESS_BELOW},
            "note_en": "Counts only. Names are held by the ASHA team.",
            "note_ml": "എണ്ണം മാത്രം. പേരുകൾ ആശാ ടീമിന്റെ പക്കലാണ്."}


@router.get("/api/portal/{name}")
def portal_gate(name: str, p: Principal = Depends(current_user)):
    cfg = PORTALS.get(name)
    if not cfg:
        raise HTTPException(404, "No such portal.")
    if p.role not in cfg["roles"]:
        raise HTTPException(403, "Your role cannot open this portal.")
    return {"name": name, **{k: v for k, v in cfg.items() if k != "roles"}, "roles": list(cfg["roles"]),
            "role": p.role, "pii": p.pii, "suppressed": not p.pii, "home": HOME.get(p.role)}
