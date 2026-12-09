"""E7 canal water, E8 bathing water, E9 Vibrio in seafood, X9 citizen science, H9 fishers' health (docs/OH_PILOTS.md).
Registered automatically (ext_* module); tables in app/onehealth/pilots_tables.py are created by init_db.

Pages
  GET  /oh/pilots                                   E7-E9 pilot page (cards, map, table, CSV upload of lab results)
  GET  /oh/citizen                                  citizen-science page (mobile) and scientist QC queue
  GET  /oh/fishers                                  H9 report form and landing-centre counts
Pilot samples and results (E7 / E8 / E9)
  GET  /api/oh/pilots/config                        test codes, pilot sites, matrices, thresholds
  GET  /api/oh/pilots/summary?days=90               cards per pilot and sites with latest level
  GET  /api/oh/pilots/samples?site=&matrix=&days=   samples (citizen ones only after QC accept, except QC roles)
  POST /api/oh/pilots/samples                       one sample (JSON)                     admin coordinator scientist lab
  POST /api/oh/pilots/samples/csv                   samples CSV upload                    same
  POST /api/oh/pilots/samples/{code}/status         collected | received                  same
  GET  /api/oh/pilots/results?sample_code=          results
  POST /api/oh/pilots/results                       {rows:[...]} or one result (JSON)     same
  POST /api/oh/pilots/results/csv                   lab results CSV upload                same
X9 citizen science
  POST /api/oh/pilots/citizen/samples               citizen submits a sample (GPS, field kit)   citizen
  POST /api/oh/pilots/citizen/observations          citizen submits an observation               citizen
  GET  /api/oh/pilots/citizen/mine                  the citizen's own submissions with QC status citizen
  GET  /api/oh/pilots/qc                            QC queue (pending samples and observations)  admin coordinator scientist
  POST /api/oh/pilots/qc/{kind}/{code}              {decision: accept|reject, note}; kind sample|observation
  GET  /api/oh/pilots/volunteers                    registry (pseudonymous codes)                admin coordinator scientist
  POST /api/oh/pilots/volunteers                    register (name and phone go to the PII table) admin coordinator
  PATCH /api/oh/pilots/volunteers/{code}            trained / certified / active                 admin coordinator
  GET  /api/oh/pilots/volunteers/{code}/pii         contact details                              admin coordinator
H9 fishers
  POST /api/oh/fishers/reports                      report (no names; linked to the E4 index)    asha mo doctor jphn admin coordinator
  GET  /api/oh/fishers/reports                      report rows (roles with PII only)
  GET  /api/oh/fishers/summary?days=28              landing-centre and ward counts, 1-4 hidden for roles without names
"""
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .db import get_db
from .ext_oh_core import ensure_seeded
from .onehealth import catalogue, config, pilots as P
from .onehealth.common import ENV_VIEW, MANAGERS, SEVERITIES
from .onehealth.core_tables import OhSite
from .onehealth.pilots_tables import (FisherReport, PilotObservation, PilotResult, PilotSample, PilotVolunteer,
                                      PilotVolunteerPII)
from .security import Principal, require

router = APIRouter(tags=["one-health-pilots"])
WEB = Path(__file__).resolve().parent.parent / "web"
for _c, _h in (("E7", "/oh/pilots"), ("E8", "/oh/pilots"), ("E9", "/oh/pilots"), ("X9", "/oh/citizen"), ("H9", "/oh/fishers")):
    catalogue.set_href(_c, _h)

RECORD = ("admin", "coordinator", "scientist", "lab")
QC_ROLES = ("admin", "coordinator", "scientist")
VIEW = tuple(ENV_VIEW)
H9_REPORT = ("admin", "coordinator", "asha", "mo", "doctor", "jphn")
H9_ROWS = ("admin", "coordinator", "doctor", "asha", "jphn", "mo", "medcol")       # roles that see names (PII_ROLES) and rows
H9_VIEW = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "jphn", "asha", "ward", "medcol")
NOCACHE = {"Cache-Control": "no-store"}


def _bad(e: Exception):
    raise HTTPException(422, str(e))


@router.get("/oh/pilots", include_in_schema=False)
def page_pilots():
    return FileResponse(WEB / "oh_pilots.html", headers=NOCACHE)


@router.get("/oh/citizen", include_in_schema=False)
def page_citizen():
    return FileResponse(WEB / "oh_citizen.html", headers=NOCACHE)


@router.get("/oh/fishers", include_in_schema=False)
def page_fishers():
    return FileResponse(WEB / "oh_fishers.html", headers=NOCACHE)


def _sample_row(s: PilotSample, results=None) -> dict:
    d = {"sample_code": s.sample_code, "oh_site_code": s.oh_site_code, "matrix": s.matrix, "species": s.species,
         "collected_at": s.collected_at.isoformat(timespec="minutes"), "by_role": s.by_role, "citizen": s.citizen,
         "lat": s.lat, "lon": s.lon, "readings": s.readings or {}, "status": s.status, "qc_status": s.qc_status,
         "qc_note": s.qc_note, "note": s.note, "photo_ref": s.photo_ref, "volunteer_code": s.volunteer_code}
    if results is not None:
        d["results"] = [{"test_code": r.test_code, "value": r.value_num, "result": r.result, "unit": r.unit,
                         "lab": r.lab, "tested_on": r.tested_on.isoformat() if r.tested_on else None} for r in results]
    return d


def _results_by_sample(db: Session, codes: list[str]) -> dict:
    out: dict = {}
    for r in db.query(PilotResult).filter(PilotResult.sample_code.in_(codes or [""])):
        out.setdefault(r.sample_code, []).append(r)
    return out


@router.get("/api/oh/pilots/config")
def pilots_config(p: Principal = Depends(require(*VIEW, "lab", "citizen"))):
    return {"tests": [{"code": c, "kind": k, "unit": P.unit_of(c)} for c, k in sorted(P.known_tests().items())],
            "pilot_only_tests": sorted(P.PILOT_CODES), "matrices": P.MATRICES, "obs_kinds": P.OBS_KINDS,
            "illnesses": P.ILLNESSES, "reading_keys": list(P.READING_KEYS),
            "thresholds": {"canal_ecoli_watch": P.CANAL_ECOLI_WATCH, "canal_ecoli_warning": P.CANAL_ECOLI_WARNING,
                           "bathing_ecoli_watch": P.BATHING_ECOLI_WATCH, "bathing_ecoli_warning": P.BATHING_ECOLI_WARNING, "h9_cluster": [P.H9_CLUSTER_N, P.H9_CLUSTER_DAYS]},
            "sites_placeholder": bool(config.partners().get("pilot_sites", {}).get("placeholder"))}


@router.get("/api/oh/pilots/summary")
def pilots_summary(days: int = 90, p: Principal = Depends(require(*VIEW, "lab")), db: Session = Depends(get_db)):
    ensure_seeded(db)
    days = max(1, min(days, 730))
    since = datetime.utcnow() - timedelta(days=days)
    levels = P.site_levels(db, days)
    sites = []
    for s in db.query(OhSite).filter(OhSite.kind.in_(P.SITE_KINDS), OhSite.active.is_(True)).order_by(OhSite.code):
        lv = levels.get(s.code, {})
        sites.append({"code": s.code, "kind": s.kind, "module": P.MODULE_OF_KIND[s.kind], "name": s.name, "lat": s.lat,
                      "lon": s.lon, "placeholder": s.placeholder, "level": lv.get("level", "normal"),
                      "last": lv.get("last"), "n_samples": lv.get("n_samples", 0)})
    mods = {m: {"samples": 0, "results": 0, "flagged_sites": 0} for m in ("E7", "E8", "E9")}
    q = db.query(PilotSample).filter(PilotSample.collected_at >= since, PilotSample.oh_site_code.isnot(None))
    kinds = {s["code"]: s["module"] for s in sites}
    codes = []
    for smp in q:
        if P.deferred(smp) and p.role not in QC_ROLES:
            continue
        m = kinds.get(smp.oh_site_code)
        if m:
            mods[m]["samples"] += 1
            codes.append((smp.sample_code, m))
    rs = _results_by_sample(db, [c for c, _ in codes])
    for c, m in codes:
        mods[m]["results"] += len(rs.get(c, []))
    for s in sites:
        if s["level"] in ("warning", "alert"):
            mods[s["module"]]["flagged_sites"] += 1
    amoeba = sum(1 for s in sites if s["module"] == "E8" and s["level"] == "alert")
    n_s = sum(m["samples"] for m in mods.values())
    head = (f"{n_s} pilot samples in the last {days} days; " + (f"{amoeba} bathing site(s) with amoeba positive result, needs attention."
            if amoeba else "no amoeba-positive bathing sites."))
    return {"days": days, "headline": head, "modules": mods, "sites": sites, "placeholder": any(s["placeholder"] for s in sites)}


@router.get("/api/oh/pilots/samples")
def list_samples(site: str | None = None, matrix: str | None = None, days: int = 90,
                 p: Principal = Depends(require(*VIEW, "lab")), db: Session = Depends(get_db)):
    q = db.query(PilotSample).filter(PilotSample.collected_at >= datetime.utcnow() - timedelta(days=max(1, min(days, 730))))
    if site:
        q = q.filter(PilotSample.oh_site_code == site)
    if matrix:
        q = q.filter(PilotSample.matrix == matrix)
    if p.role not in QC_ROLES:
        q = q.filter((PilotSample.citizen.is_(False)) | (PilotSample.qc_status == "accepted"))
    rows = q.order_by(PilotSample.collected_at.desc()).limit(500).all()
    rs = _results_by_sample(db, [s.sample_code for s in rows])
    return {"samples": [_sample_row(s, rs.get(s.sample_code, [])) for s in rows]}


@router.post("/api/oh/pilots/samples")
def add_sample(body: dict = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    try:
        s = P.save_sample(db, body, user=p.username, role=p.role)
    except ValueError as e:
        _bad(e)
    db.commit()
    return {"sample_code": s.sample_code, "status": s.status}


@router.post("/api/oh/pilots/samples/csv")
async def add_samples_csv(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    out = P.intake_samples(db, P.read_csv(await file.read()), user=p.username, role=p.role)
    db.commit()
    return out


@router.post("/api/oh/pilots/samples/{code}/status")
def set_status(code: str, body: dict = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    s = db.query(PilotSample).filter_by(sample_code=code).first()
    if s is None:
        raise HTTPException(404, "No such sample.")
    if body.get("status") not in ("collected", "received"):
        raise HTTPException(422, "status must be collected or received (tested is set by results, qc_rejected by QC).")
    if s.status == "qc_rejected":
        raise HTTPException(409, "Sample was rejected at QC.")
    s.status = body["status"]
    db.commit()
    return {"sample_code": code, "status": s.status}


@router.get("/api/oh/pilots/results")
def list_results(sample_code: str | None = None, p: Principal = Depends(require(*VIEW, "lab")), db: Session = Depends(get_db)):
    q = db.query(PilotResult)
    if sample_code:
        q = q.filter(PilotResult.sample_code == sample_code)
    rows = q.order_by(PilotResult.id.desc()).limit(500).all()
    vis = {s.sample_code for s in db.query(PilotSample).filter(PilotSample.sample_code.in_([r.sample_code for r in rows] or [""]))
           if p.role in QC_ROLES or not s.citizen or s.qc_status == "accepted"}
    return {"results": [{"sample_code": r.sample_code, "test_code": r.test_code, "value": r.value_num, "result": r.result,
                         "unit": r.unit, "lab": r.lab, "tested_on": r.tested_on.isoformat() if r.tested_on else None,
                         "qc": r.qc} for r in rows if r.sample_code in vis]}


@router.post("/api/oh/pilots/results")
def add_results(body: dict = Body(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    rows = body.get("rows") if isinstance(body.get("rows"), list) else [body]
    out = P.intake_results(db, rows, user=p.username)
    if out["saved"] == 0 and out["errors"]:
        db.rollback()
        raise HTTPException(422, out["errors"][0]["error"])
    db.commit()
    return out


@router.post("/api/oh/pilots/results/csv")
async def add_results_csv(file: UploadFile = File(...), p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    out = P.intake_results(db, P.read_csv(await file.read()), user=p.username)
    db.commit()
    return out


# ---- X9 citizen science ---------------------------------------------------------------------------

def _volunteer(db: Session, p: Principal) -> PilotVolunteer | None:
    v = db.query(PilotVolunteer).filter_by(username=p.username).first()
    if v is not None and not v.active:
        raise HTTPException(403, "This volunteer account is switched off. Please contact the coordinator.")
    return v


@router.post("/api/oh/pilots/citizen/samples")
def citizen_sample(body: dict = Body(...), p: Principal = Depends(require("citizen")), db: Session = Depends(get_db)):
    ensure_seeded(db)
    v = _volunteer(db, p)
    try:
        s = P.save_sample(db, {**body, "sample_code": None}, user=p.username, role=p.role, citizen=True,
                          volunteer_code=v.code if v else None)
    except ValueError as e:
        _bad(e)
    db.commit()
    return {"sample_code": s.sample_code, "qc_status": s.qc_status}


@router.post("/api/oh/pilots/citizen/observations")
def citizen_observation(body: dict = Body(...), p: Principal = Depends(require("citizen")), db: Session = Depends(get_db)):
    ensure_seeded(db)
    v = _volunteer(db, p)
    kind = (body.get("kind") or "").strip()
    if kind not in P.OBS_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(P.OBS_KINDS)}")
    site = (body.get("oh_site_code") or "").strip() or None
    if site and P.site_kind(db, site) is None:
        raise HTTPException(422, "Unknown site.")
    try:
        lat, lon = P._coord(body.get("lat"), -90, 90, "lat"), P._coord(body.get("lon"), -180, 180, "lon")
    except ValueError as e:
        _bad(e)
    if lat is None or lon is None:
        raise HTTPException(422, "Observations need GPS (lat and lon).")
    o = PilotObservation(obs_code=P.next_code(db, "O", PilotObservation, PilotObservation.obs_code), kind=kind,
                         oh_site_code=site, lat=lat, lon=lon, note=(body.get("note") or None) and str(body["note"])[:400],
                         photo_ref=(body.get("photo_ref") or None) and str(body["photo_ref"])[:200],
                         collected_by=p.username, volunteer_code=v.code if v else None)
    db.add(o)
    db.commit()
    return {"obs_code": o.obs_code, "qc_status": o.qc_status}


@router.get("/api/oh/pilots/citizen/mine")
def citizen_mine(p: Principal = Depends(require("citizen")), db: Session = Depends(get_db)):
    ss = db.query(PilotSample).filter_by(collected_by=p.username, citizen=True).order_by(PilotSample.id.desc()).limit(200).all()
    rs = _results_by_sample(db, [s.sample_code for s in ss if s.qc_status == "accepted"])
    os_ = db.query(PilotObservation).filter_by(collected_by=p.username).order_by(PilotObservation.id.desc()).limit(200).all()
    return {"samples": [_sample_row(s, rs.get(s.sample_code, []) if s.qc_status == "accepted" else None) for s in ss],
            "observations": [{"obs_code": o.obs_code, "kind": o.kind, "oh_site_code": o.oh_site_code, "note": o.note,
                              "observed_at": o.observed_at.isoformat(timespec="minutes"), "qc_status": o.qc_status,
                              "qc_note": o.qc_note} for o in os_]}


@router.get("/api/oh/pilots/qc")
def qc_queue(status: str = "pending", p: Principal = Depends(require(*QC_ROLES)), db: Session = Depends(get_db)):
    ss = db.query(PilotSample).filter(PilotSample.citizen.is_(True), PilotSample.qc_status == status).order_by(PilotSample.id).limit(300).all()
    rs = _results_by_sample(db, [s.sample_code for s in ss])
    os_ = db.query(PilotObservation).filter_by(qc_status=status).order_by(PilotObservation.id).limit(300).all()
    return {"samples": [_sample_row(s, rs.get(s.sample_code, [])) for s in ss],
            "observations": [{"obs_code": o.obs_code, "kind": o.kind, "oh_site_code": o.oh_site_code, "lat": o.lat, "lon": o.lon,
                              "note": o.note, "volunteer_code": o.volunteer_code,
                              "observed_at": o.observed_at.isoformat(timespec="minutes"), "qc_status": o.qc_status} for o in os_]}


@router.post("/api/oh/pilots/qc/{kind}/{code}")
def qc_decide(kind: str, code: str, body: dict = Body(...), p: Principal = Depends(require(*QC_ROLES)), db: Session = Depends(get_db)):
    decision = body.get("decision")
    if decision not in ("accept", "reject"):
        raise HTTPException(422, "decision must be accept or reject.")
    if kind == "sample":
        row = db.query(PilotSample).filter_by(sample_code=code, citizen=True).first()
    elif kind == "observation":
        row = db.query(PilotObservation).filter_by(obs_code=code).first()
    else:
        raise HTTPException(404, "kind must be sample or observation.")
    if row is None:
        raise HTTPException(404, "Nothing to QC with that code.")
    fn = P.qc_sample if kind == "sample" else P.qc_observation
    n = fn(db, row, decision == "accept", p.username, body.get("note"))
    db.commit()
    return {"code": code, "qc_status": row.qc_status, "signals": n}


def _vol_row(v: PilotVolunteer) -> dict:
    return {"code": v.code, "username": v.username, "ward_id": v.ward_id, "site_code": v.site_code, "trained": v.trained,
            "trained_on": v.trained_on.isoformat() if v.trained_on else None, "certified": v.certified, "active": v.active}


@router.get("/api/oh/pilots/volunteers")
def volunteers(p: Principal = Depends(require(*QC_ROLES)), db: Session = Depends(get_db)):
    return {"volunteers": [_vol_row(v) for v in db.query(PilotVolunteer).order_by(PilotVolunteer.code)]}


@router.post("/api/oh/pilots/volunteers")
def add_volunteer(body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    uname = (body.get("username") or "").strip().lower() or None
    if uname and db.query(PilotVolunteer).filter_by(username=uname).first():
        raise HTTPException(409, "That login is already linked to a volunteer.")
    code = P.next_code(db, "V", PilotVolunteer, PilotVolunteer.code).replace("-00", "-")      # V26-0001
    v = PilotVolunteer(code=code, username=uname, ward_id=body.get("ward_id"), site_code=body.get("site_code"),
                       trained=bool(body.get("trained")), certified=bool(body.get("certified")),
                       trained_on=P.to_date(body.get("trained_on")))
    db.add(v)
    db.add(PilotVolunteerPII(code=code, name=(body.get("name") or None) and str(body["name"])[:120],
                             phone=(body.get("phone") or None) and str(body["phone"])[:20]))
    db.commit()
    return _vol_row(v)


@router.patch("/api/oh/pilots/volunteers/{code}")
def update_volunteer(code: str, body: dict = Body(...), p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    v = db.get(PilotVolunteer, code)
    if v is None:
        raise HTTPException(404, "No such volunteer.")
    for k in ("trained", "certified", "active"):
        if k in body:
            setattr(v, k, bool(body[k]))
    if "trained_on" in body:
        v.trained_on = P.to_date(body["trained_on"])
    db.commit()
    return _vol_row(v)


@router.get("/api/oh/pilots/volunteers/{code}/pii")
def volunteer_pii(code: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    row = db.get(PilotVolunteerPII, code)
    if row is None:
        raise HTTPException(404, "No such volunteer.")
    return {"code": code, "name": row.name, "phone": row.phone}


# ---- H9 fishers -----------------------------------------------------------------------------------

@router.post("/api/oh/fishers/reports")
def fisher_report(body: dict = Body(...), p: Principal = Depends(require(*H9_REPORT)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    if any(k in body for k in ("name", "phone", "full_name")):
        raise HTTPException(422, "Do not send names or phone numbers; use the sticker code (person_id) if needed.")
    try:
        r, n = P.save_fisher_report(db, body, user=p.username, role=p.role)
    except ValueError as e:
        _bad(e)
    db.commit()
    return {"id": r.id, "index_level": r.index_level, "index_score": r.index_score,
            "index_available": P.index_available(), "signals": n}


@router.get("/api/oh/fishers/reports")
def fisher_rows(days: int = 28, p: Principal = Depends(require(*H9_ROWS)), db: Session = Depends(get_db)):
    since = date.today() - timedelta(days=max(1, min(days, 730)))
    rows = db.query(FisherReport).filter(FisherReport.reported_on >= since).order_by(FisherReport.reported_on.desc(), FisherReport.id.desc()).limit(500)
    return {"reports": [{"id": r.id, "reported_on": r.reported_on.isoformat(), "illness": r.illness, "oh_site_code": r.oh_site_code,
                         "cell_code": r.cell_code, "ward_id": r.ward_id, "days_lost": r.days_lost, "person_id": r.person_id,
                         "index_level": r.index_level, "index_score": r.index_score, "reporter_role": r.reporter_role} for r in rows]}


@router.get("/api/oh/fishers/summary")
def fisher_summary(days: int = 28, p: Principal = Depends(require(*H9_VIEW)), db: Session = Depends(get_db)):
    ensure_seeded(db)
    out = P.fisher_summary(db, max(1, min(days, 730)), p.pii)
    out["headline"] = (f"{out['total']} fisher Vibrio-type illness reports in the last {days} days." if out["total"] is not None
                       else f"Fewer than 5 fisher illness reports in the last {days} days (small numbers hidden).")
    return out
