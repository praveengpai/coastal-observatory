"""Risk map on the dashboard (docs/RISK_MAP.md). Registered automatically (ext_* module, profile key geo_map).

  GET /map               full-screen risk map page
  GET /api/geo/map       household, ward, cluster and context layers, cut to the caller's privacy tier

Takes the analysis-engine filters (ward, date range, source ...) and demo=1, like /api/analysis/*. Reuses the
analysis frame and its cache, so the map, the ward scorecard and /analysis always agree. Read-only: no tables.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import config
from .analysis import geomap
from .db import get_db
from .ext_analysis import _filtered
from .models import Camp, Household, Site, WaterSource
from .security import Principal, require

router = APIRouter(tags=["geo-map"])
WEB = Path(__file__).resolve().parent.parent / "web"

# Who sees what. Roles that already see named household data get exact points (still no names on the map);
# analysts without that right get displaced points; everyone else gets ward and cell totals only.
EXACT_ROLES = ("admin", "coordinator", "doctor", "mo", "medcol", "jphn", "asha")
JITTER_ROLES = ("scientist", "dso", "lab")
AGGREGATE_ROLES = ("ward",)
MAP_ROLES = EXACT_ROLES + JITTER_ROLES + AGGREGATE_ROLES


def tier_for(role: str, asked: str | None = None) -> str:
    """The caller's tier; a user may ask for a coarser view (e.g. to present on a projector), never a finer one."""
    base = "exact" if role in EXACT_ROLES else "jitter" if role in JITTER_ROLES else "aggregate"
    if asked in geomap.TIERS and geomap.TIERS.index(asked) > geomap.TIERS.index(base):
        return asked
    return base


def _context(db: Session, p: Principal, rows: list[dict], demo_on: bool) -> dict:
    """Project sites, One Health places, shared water sources and camps the caller may see."""
    cent: dict = {}
    acc: dict = {}
    for r in rows:
        if r.get("lat") is not None and r.get("ward_id") is not None:
            a = acc.setdefault(r["ward_id"], [0.0, 0.0, 0])
            a[0] += r["lat"]
            a[1] += r["lon"]
            a[2] += 1
    for wid, (la, lo, n) in acc.items():
        cent[wid] = (round(la / n, 4), round(lo / n, 4))
    if demo_on:
        return geomap.context_layers([], [], [], [], cent)
    sites = [{"code": s.code, "label": s.label, "site_type": s.site_type, "lat": s.lat, "lon": s.lon}
             for s in db.query(Site) if s.site_type not in config.TEST_SITE_TYPES and p.can_see_site(s.code)]
    places = []
    try:
        from .onehealth.core_tables import OhSite
        places = [{"code": s.code, "kind": s.kind, "name": s.name, "lat": s.lat, "lon": s.lon,
                   "placeholder": bool(s.placeholder)}
                  for s in db.query(OhSite).filter(OhSite.active.is_(True))
                  if s.site_code is None or p.can_see_site(s.site_code)]
    except Exception:          # One Health module switched off in this profile: no table
        db.rollback()
    wards_seen = set(cent)
    sources = [{"id": s.source_id, "kind": s.kind, "label": s.label, "lat": s.lat, "lon": s.lon}
               for s in db.query(WaterSource).filter(WaterSource.shared.is_(True))
               if s.ward_id in wards_seen or p.sites is None]
    camps = [{"id": c.camp_id, "name": c.name, "date": c.camp_date.isoformat() if c.camp_date else None,
              "ward_id": c.ward_id}
             for c in db.query(Camp) if c.site_code is None or p.can_see_site(c.site_code)]
    return geomap.context_layers(sites, places, sources, camps, cent)


def _exact_positions(db: Session, rows: list[dict]) -> dict:
    ids = [r["hh"] for r in rows]
    out = {}
    for i in range(0, len(ids), 500):
        for h in db.query(Household.hh_id, Household.lat, Household.lon).filter(Household.hh_id.in_(ids[i:i + 500])):
            if h.lat is not None and h.lon is not None:
                out[h.hh_id] = (h.lat, h.lon)
    return out


@router.get("/map", include_in_schema=False)
def map_page():
    return FileResponse(WEB / "map.html", headers={"Cache-Control": "no-store"})


@router.get("/api/geo/map")
def geo_map(request: Request, cluster: str = "ill_2wk", view: str | None = None,
            p: Principal = Depends(require(*MAP_ROLES)), db: Session = Depends(get_db)):
    rows, demo_on = _filtered(request, db, p)
    tier = tier_for(p.role, view)
    exact = _exact_positions(db, rows) if tier == "exact" and not demo_on else None
    try:
        out = geomap.build(rows, tier, config.SECRET_KEY, cluster, exact, _context(db, p, rows, demo_on))
    except ValueError as e:
        raise HTTPException(422, str(e))
    out.update(demo=demo_on, role=p.role, max_tier=tier_for(p.role))
    return out
