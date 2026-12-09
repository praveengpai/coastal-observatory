"""Wave 1 One Health core API (docs/WAVE1_ONE_HEALTH.md). Registered automatically (ext_* module).

  GET /oh                          One Health home: pillars, module catalogue with badges, links to module pages
  GET /api/oh/catalogue            the 46 master-plan modules with status badge, pillar, wave and page link
  GET /api/oh/config               partner placeholders still to confirm, NIO test list, vet partner (no secrets)
  GET /api/oh/places               oh_site + oh_facility (coastal stations and cells, pilot sites, vet hospital)
  GET /api/oh/signals/summary      open signals by pillar and severity (counts only; the Event Desk shows detail)
"""
from collections import Counter
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue, config
from .onehealth.common import OH_VIEW, seed_places
from .onehealth.core_tables import AnimalEvent, AnimalHolding, OhFacility, OhSignal, OhSite  # noqa: F401  (tables)
from .security import Principal, current_user, require

router = APIRouter(tags=["one-health"])
WEB = Path(__file__).resolve().parent.parent / "web"
_seeded = False


def ensure_seeded(db: Session) -> None:
    """Seed places from partners.json once per process (idempotent)."""
    global _seeded
    if not _seeded:
        seed_places(db)
        db.commit()
        _seeded = True


@router.get("/oh", include_in_schema=False)
def oh_home():
    return FileResponse(WEB / "oh_home.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/catalogue")
def oh_catalogue(p: Principal = Depends(current_user)):
    return {"summary": catalogue.summary(), "modules": catalogue.MODULES, "pillar_colours": catalogue.PILLAR_COLOURS}


@router.get("/api/oh/config")
def oh_config(p: Principal = Depends(current_user)):
    pr = config.partners()
    vp = pr.get("vet_partner", {})
    return {"placeholders": config.placeholders(), "test_list": config.test_list(),
            "vet_partner": {k: vp.get(k) for k in ("name", "name_ml", "code", "placeholder", "report_day")},
            "nio_lead": config.nio().get("lead"), "nio_api_enabled": bool(config.nio().get("results_api", {}).get("enabled")),
            "joint_review": pr.get("joint_review", {})}


@router.get("/api/oh/places")
def oh_places(kind: str | None = None, p: Principal = Depends(require(*OH_VIEW, "lab", "surveyor", "citizen", "ward", "asha")),
              db: Session = Depends(get_db)):
    ensure_seeded(db)
    q = db.query(OhSite).filter(OhSite.active.is_(True))
    if kind:
        q = q.filter(OhSite.kind == kind)
    sites = [{"code": s.code, "kind": s.kind, "name": s.name, "name_ml": s.name_ml, "lat": s.lat, "lon": s.lon,
              "ward_id": s.ward_id, "cell_code": s.cell_code, "placeholder": s.placeholder} for s in q.order_by(OhSite.code)]
    fac = [{"code": f.code, "kind": f.kind, "name": f.name, "placeholder": f.placeholder}
           for f in db.query(OhFacility).filter(OhFacility.active.is_(True)).order_by(OhFacility.code)]
    return {"sites": sites, "facilities": fac}


@router.get("/api/oh/signals/summary")
def oh_signal_summary(p: Principal = Depends(require(*OH_VIEW)), db: Session = Depends(get_db)):
    rows = db.query(OhSignal.pillar, OhSignal.severity).filter(OhSignal.status.notin_(("closed", "discarded"))).all()
    return {"open": len(rows), "by_pillar": dict(Counter(r[0] for r in rows)),
            "by_severity": dict(Counter(r[1] for r in rows))}
