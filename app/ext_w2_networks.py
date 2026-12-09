"""Wave 2 networks (E7/E8/E9 scale-up) and A8 market and slaughter interface. Auto-registered (ext_* module).
Logic: app/wave2/networks.py and networks_market.py; tables: app/wave2/networks_tables.py; docs/W2_NETWORKS.md.

Pages   GET /oh/networks   network coverage, compliance, overdue, exceedances      GET /oh/market   A8 registry, inspections, scores
Networks (view: ENV / OH view roles + surveyor)
  GET  /api/w2/networks/config                 streams, areas, teams, frequencies, seafood tests and limits, placeholders
  GET  /api/w2/networks/summary?days=90&area=&stream=   cards, coverage per area, compliance, overdue, exceedances
  GET  /api/w2/networks/sites?stream=&area=    registry
  POST /api/w2/networks/sites                  add a site (creates a NEW oh_site / oh_facility row)   admin coordinator scientist
  POST /api/w2/networks/sites/csv              bulk add                                               same
  PATCH /api/w2/networks/sites/{id}            frequency, team, start_date, active (side table only)  same
  GET  /api/w2/networks/compliance?days=&area=&stream=     expected vs done per site;  GET .../overdue
  GET  /api/w2/networks/seafood/results|exceedances        POST .../seafood/results (JSON rows; X-API-Key scope w2_networks or admin/coordinator/scientist/lab)
  POST /api/w2/networks/seafood/results/csv    CSV upload;   GET/POST /api/w2/networks/clam-beds
  POST /api/w2/networks/run                    run the jobs now (admin coordinator)
A8 market (view: OH view roles + surveyor; inspectors: vet jphn scientist surveyor coordinator admin)
  GET  /api/w2/market/config|summary|facilities|scores|inspections|links|reports
  POST /api/w2/market/facilities | inspections | links | reports
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .brain import connectors
from .db import get_db
from .ext_oh_core import ensure_seeded
from .onehealth import catalogue, pilots as P
from .onehealth.common import ENV_VIEW, MANAGERS, OH_VIEW
from .security import Principal, current_user, require
from .wave2 import networks as N, networks_market as M
from .wave2.networks_tables import (ClamBed, MarketSampleLink, NetSite,
                                    SeafoodResult)

router = APIRouter(tags=["w2-networks"])
WEB = Path(__file__).resolve().parent.parent / "web"
NOCACHE = {"Cache-Control": "no-store"}
KEY_SCOPE = "w2_networks"
for _c, _h in (("E7", "/oh/networks"), ("E8", "/oh/networks"), ("E9", "/oh/networks"), ("A8", "/oh/market")):
    catalogue.set_href(_c, _h)

NET_VIEW = tuple(dict.fromkeys(ENV_VIEW + OH_VIEW + ("surveyor",)))
SITE_EDIT = ("admin", "coordinator", "scientist")
SF_RECORD = ("admin", "coordinator", "scientist", "lab")
MKT_VIEW = tuple(dict.fromkeys(OH_VIEW + ("surveyor",)))
INSPECT = ("vet", "jphn", "scientist", "surveyor", "coordinator", "admin")
Q_DAYS = lambda d: max(1, min(int(d), 730))      # noqa: E731


def _bad(e: Exception):
    raise HTTPException(422, str(e))


def _boot(db: Session) -> None:
    ensure_seeded(db)
    N.seed(db)
    db.commit()


@router.get("/oh/networks", include_in_schema=False)
def page_networks():
    return FileResponse(WEB / "oh_networks.html", headers=NOCACHE)


@router.get("/oh/market", include_in_schema=False)
def page_market():
    return FileResponse(WEB / "oh_market.html", headers=NOCACHE)


def pusher(request: Request, db: Session = Depends(get_db), x_api_key: str | None = Header(None)) -> str:
    """Brain ingest API key with scope w2_networks, or a signed-in admin / coordinator / scientist / lab user."""
    if x_api_key:
        row = connectors.check_key(db, x_api_key, "ingest")
        if not row:
            db.rollback()
            raise HTTPException(401, "Missing, wrong or revoked API key.")
        db.commit()
        if KEY_SCOPE not in (row.scopes or []) and "*" not in (row.scopes or []):
            raise HTTPException(403, "This key cannot write to w2_networks.")
        return f"key:{row.id}"
    p = current_user(request, db)
    if p.role not in SF_RECORD:
        raise HTTPException(403, "Your role cannot send results.")
    return p.username


# ---- networks ---------------------------------------------------------------------------------------------

@router.get("/api/w2/networks/config")
def net_config(p: Principal = Depends(require(*NET_VIEW))):
    c = N.cfg()
    return {"streams": c["streams"], "areas": N.areas(), "teams": c.get("teams", {}).get("list", []), "frequencies": c["frequencies"],
            "seafood_tests": [{"code": k, **{x: v[x] for x in ("unit", "kind", "label")}, "limit": v["limit"]} for k, v in N.seafood_tests().items()],
            "matrices": N.MATRICES, "placeholders": N.placeholder_sections(), "can_edit": p.role in SITE_EDIT,
            "can_record": p.role in SF_RECORD}


@router.get("/api/w2/networks/sites")
def net_sites(stream: str | None = None, area: str | None = None, p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    q = db.query(NetSite)
    if stream:
        q = q.filter(NetSite.stream == stream)
    if area:
        q = q.filter(NetSite.area_code == area)
    return {"sites": [N.site_dict(db, n) for n in q.order_by(NetSite.stream, NetSite.ref_code)]}


@router.post("/api/w2/networks/sites")
def net_add(body: dict = Body(...), p: Principal = Depends(require(*SITE_EDIT)), db: Session = Depends(get_db)):
    _boot(db)
    try:
        n = N.add_site(db, body, p.username)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return N.site_dict(db, n)


@router.post("/api/w2/networks/sites/csv")
async def net_add_csv(file: UploadFile = File(...), p: Principal = Depends(require(*SITE_EDIT)), db: Session = Depends(get_db)):
    _boot(db)
    saved, errors = 0, []
    for i, d in enumerate(P.read_csv(await file.read()), 1):
        try:
            with db.begin_nested():
                N.add_site(db, d, p.username)
            saved += 1
        except (ValueError, KeyError) as e:
            errors.append({"row": i, "error": str(e)})
    db.commit()
    return {"saved": saved, "errors": errors}


@router.patch("/api/w2/networks/sites/{site_id}")
def net_patch(site_id: int, body: dict = Body(...), p: Principal = Depends(require(*SITE_EDIT)), db: Session = Depends(get_db)):
    n = db.get(NetSite, site_id)
    if n is None:
        raise HTTPException(404, "No such network site.")
    if "frequency" in body:
        if body["frequency"] not in N.FREQS:
            raise HTTPException(422, f"frequency must be one of {', '.join(N.FREQS)}")
        n.frequency = body["frequency"]
    if "team" in body:
        n.team = (body["team"] or None) and str(body["team"])[:40]
    if "start_date" in body:
        try:
            n.start_date = N._d(body["start_date"]) or n.start_date
        except ValueError as e:
            _bad(e)
    if "active" in body:
        n.active = bool(body["active"])
    db.commit()
    return N.site_dict(db, n)


@router.get("/api/w2/networks/compliance")
def net_compliance(days: int = 90, area: str | None = None, stream: str | None = None,
                   p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    return {"days": Q_DAYS(days), "rows": N.compliance(db, None, Q_DAYS(days), area, stream)}


@router.get("/api/w2/networks/overdue")
def net_overdue(days: int = 90, area: str | None = None, stream: str | None = None,
                p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    return {"overdue": N.overdue(N.compliance(db, None, Q_DAYS(days), area, stream))}


@router.get("/api/w2/networks/summary")
def net_summary(days: int = 90, area: str | None = None, stream: str | None = None,
                p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    days = Q_DAYS(days)
    rows = N.compliance(db, None, days, area, stream)
    exc = N.exceedances(db, days)
    exp, done = sum(r["expected"] for r in rows), sum(r["done"] for r in rows)
    od = N.overdue(rows)
    mods: dict = {}
    for r in rows:
        m = mods.setdefault(r["stream"], {"module": r["module"], "sites": 0, "overdue": 0, "expected": 0, "done": 0})
        m["sites"] += 1
        m["overdue"] += 1 if r["status"] == "overdue" else 0
        m["expected"] += r["expected"]
        m["done"] += r["done"]
    pct = round(100 * done / exp) if exp else None
    head = (f"{len(rows)} network sites, " + (f"{pct}% of scheduled samples done in the last {days} days, " if pct is not None else "no scheduled samples due yet, ") +
            f"{len(od)} overdue, {len(exc)} seafood exceedance(s).")
    return {"days": days, "headline": head, "sites": len(rows), "compliance_pct": pct, "streams": mods,
            "coverage": N.coverage(db, N.compliance(db, None, days)), "overdue": od[:50], "exceedances": exc[:50], "rows": rows,
            "placeholder": bool(N.placeholder_sections()) or any(r["placeholder"] for r in rows)}


@router.post("/api/w2/networks/run")
def net_run(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    return N.run_jobs(db)


# ---- seafood (E9 full) -------------------------------------------------------------------------------------

def _sf_row(r: SeafoodResult) -> dict:
    return {"lot_code": r.lot_code, "test_code": r.test_code, "matrix": r.matrix, "species": r.species, "site": r.oh_site_code,
            "facility": r.facility_code, "clam_bed": r.clam_bed_code, "sampled_on": r.sampled_on.isoformat(), "value": r.value_num,
            "result": r.result, "unit": r.unit, "limit": r.limit_used, "exceeded": r.exceeded, "ratio": r.ratio, "lab": r.lab}


@router.get("/api/w2/networks/seafood/results")
def sf_results(days: int = 180, p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    lo = date.today().toordinal() - Q_DAYS(days)
    rows = db.query(SeafoodResult).filter(SeafoodResult.sampled_on >= date.fromordinal(lo)).order_by(SeafoodResult.sampled_on.desc(), SeafoodResult.id.desc()).limit(500)
    return {"results": [_sf_row(r) for r in rows]}


@router.get("/api/w2/networks/seafood/exceedances")
def sf_exceed(days: int = 90, p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    return {"exceedances": N.exceedances(db, Q_DAYS(days))}


@router.post("/api/w2/networks/seafood/results")
def sf_push(body: dict | list = Body(...), actor: str = Depends(pusher), db: Session = Depends(get_db)):
    _boot(db)
    rows = body if isinstance(body, list) else body.get("rows") if isinstance(body.get("rows"), list) else [body]
    out = N.intake_seafood(db, rows, actor)
    if out["saved"] == 0 and out["errors"]:
        db.rollback()
        raise HTTPException(422, out["errors"][0]["error"])
    db.commit()
    return out


@router.post("/api/w2/networks/seafood/results/csv")
async def sf_csv(file: UploadFile = File(...), p: Principal = Depends(require(*SF_RECORD)), db: Session = Depends(get_db)):
    _boot(db)
    out = N.intake_seafood(db, P.read_csv(await file.read()), p.username)
    db.commit()
    return out


@router.get("/api/w2/networks/clam-beds")
def clam_beds(p: Principal = Depends(require(*NET_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    last = {}
    for r in db.query(SeafoodResult).filter(SeafoodResult.clam_bed_code.isnot(None)).order_by(SeafoodResult.sampled_on):
        e = last.setdefault(r.clam_bed_code, {"n": 0, "exceeded": 0, "last": None})
        e["n"] += 1
        e["exceeded"] += 1 if r.exceeded else 0
        e["last"] = r.sampled_on.isoformat()
    return {"beds": [{"code": b.code, "name": b.name, "area": b.area_code, "lat": b.lat, "lon": b.lon, "classification": b.classification,
                      "status": b.status, "placeholder": b.placeholder, **last.get(b.code, {"n": 0, "exceeded": 0, "last": None})}
                     for b in db.query(ClamBed).filter(ClamBed.active.is_(True)).order_by(ClamBed.code)]}


@router.post("/api/w2/networks/clam-beds")
def clam_add(body: dict = Body(...), p: Principal = Depends(require(*SITE_EDIT)), db: Session = Depends(get_db)):
    name = (body.get("name") or "").strip()[:200]
    if not name:
        raise HTTPException(422, "name is required")
    area = (body.get("area") or "").strip().upper() or None
    if area and N.area_of(area) is None:
        raise HTTPException(422, "unknown area")
    code = N._next_code(db, ClamBed, ClamBed.code, "CLB", 101)
    try:
        lat, lon = P._coord(body.get("lat"), -90, 90, "lat"), P._coord(body.get("lon"), -180, 180, "lon")
    except ValueError as e:
        _bad(e)
    db.add(ClamBed(code=code, name=name, area_code=area, lat=lat, lon=lon))
    db.commit()
    return {"code": code}


# ---- A8 market ---------------------------------------------------------------------------------------------

@router.get("/api/w2/market/config")
def mk_config(p: Principal = Depends(require(*MKT_VIEW))):
    return {"subtypes": M.SUBTYPES, "report_kinds": M.REPORT_KINDS, "species": M.SPECIES, "areas": N.areas(),
            "checklist": M.checklist(), "score_levels": N.cfg()["thresholds"]["score_levels"],
            "placeholders": N.placeholder_sections(), "can_inspect": p.role in INSPECT}


@router.get("/api/w2/market/summary")
def mk_summary(days: int = 90, p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    s = M.summary(db, Q_DAYS(days), p.pii)
    s["headline"] = (f"{s['total']} market and slaughter facilities, {s['never_inspected']} never inspected, {s['poor']} with a poor score, "
                     f"{s['reports']} die-off or sick animal report(s) in the last {s['days']} days.")
    s["placeholder"] = bool(N.placeholder_sections())
    return s


@router.get("/api/w2/market/facilities")
def mk_facilities(subtype: str | None = None, area: str | None = None, p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    return {"facilities": M.scores(db, None, 365, area, subtype)}


@router.get("/api/w2/market/scores")
def mk_scores(days: int = 365, area: str | None = None, subtype: str | None = None,
              p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    _boot(db)
    return {"scores": M.scores(db, None, Q_DAYS(days), area, subtype)}


@router.post("/api/w2/market/facilities")
def mk_register(body: dict = Body(...), p: Principal = Depends(require(*INSPECT)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    try:
        f = M.register_facility(db, body, p.username)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"code": f.code, "kind": f.kind}


@router.get("/api/w2/market/inspections")
def mk_inspections(facility: str | None = None, days: int = 365, p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    return {"inspections": M.inspection_rows(db, facility, Q_DAYS(days), p.pii)}


@router.post("/api/w2/market/inspections")
def mk_inspect(body: dict = Body(...), p: Principal = Depends(require(*INSPECT)), db: Session = Depends(get_db)):
    try:
        i = M.save_inspection(db, body, p.username, p.role)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"id": i.id, "score": i.score, "level": i.level}


@router.get("/api/w2/market/links")
def mk_links(facility: str | None = None, p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    q = db.query(MarketSampleLink)
    if facility:
        q = q.filter(MarketSampleLink.facility_code == facility)
    return {"links": [{"facility_code": l.facility_code, "sample_code": l.sample_code, "note": l.note,
                       "linked_on": l.created_at.date().isoformat()} for l in q.order_by(MarketSampleLink.id.desc()).limit(500)]}


@router.post("/api/w2/market/links")
def mk_link(body: dict = Body(...), p: Principal = Depends(require(*INSPECT)), db: Session = Depends(get_db)):
    try:
        l = M.link_sample(db, (body.get("facility_code") or "").strip(), (body.get("sample_code") or "").strip(), body.get("note"), p.username)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"facility_code": l.facility_code, "sample_code": l.sample_code}


@router.get("/api/w2/market/reports")
def mk_reports(days: int = 90, p: Principal = Depends(require(*MKT_VIEW)), db: Session = Depends(get_db)):
    return {"reports": M.report_rows(db, Q_DAYS(days), p.pii)}


@router.post("/api/w2/market/reports")
def mk_report(body: dict = Body(...), p: Principal = Depends(require(*INSPECT)), db: Session = Depends(get_db)):
    try:
        r, n = M.save_report(db, body, p.username, p.role)
    except ValueError as e:
        db.rollback()
        _bad(e)
    db.commit()
    return {"id": r.id, "severity": r.severity, "signals": n}
