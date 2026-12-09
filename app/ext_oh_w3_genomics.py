"""Lab and genomics link (docs/OH_W3_GENOMICS.md). Registered automatically (ext_* module). No catalogue code: linked from
the federation page.

  GET  /oh/genomics                          page
  GET  /api/oh/genomics/partners             partner labs (placeholders, "To be confirmed"; connectors disabled)
  POST /api/oh/genomics/referrals            refer an isolate or sample to a partner lab (record roles)
  GET  /api/oh/genomics/referrals            referrals with chain of custody
  POST /api/oh/genomics/referrals/{id}/status  referred -> received -> sequenced -> result (forward only)
  POST /api/oh/genomics/results              sequencing result (lineage / clade / ST, AMR genes, accession)
  GET  /api/oh/genomics/results              results
  GET  /api/oh/genomics/clusters             samples sharing lineage / ST within 30 days across pillars
  POST /api/oh/genomics/rules/run            raise cross-pillar signals for clusters now (record roles)
  GET  /api/oh/genomics/summary              headline and cards
GETs accept demo=1 (invented data, no DB writes).
"""
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .brain.engine import looks_personal
from .db import get_db
from .onehealth import w3_genomics as gx
from .onehealth.common import OH_VIEW
from .onehealth.w3_genomics_tables import STATUSES, OhW3GenReferral, OhW3GenResult
from .security import Principal, require

router = APIRouter(tags=["oh-w3-genomics"])
WEB = Path(__file__).resolve().parent.parent / "web"
RECORD = ("lab", "scientist", "admin")
VIEW = tuple(dict.fromkeys(OH_VIEW + ("lab",)))
Pillar = Literal["human", "animal", "environment"]


@router.get("/oh/genomics", include_in_schema=False)
def page():
    return FileResponse(WEB / "oh_w3_genomics.html", headers={"Cache-Control": "no-store"})


@router.get("/api/oh/genomics/partners")
def partners(p: Principal = Depends(require(*VIEW))):
    return gx.partners()


def _ref(v: str) -> str:
    if not gx.REF_RE.match(v or ""):
        raise HTTPException(422, "Source must look like module:sample-id (for example E1:W260000109), with no spaces or names.")
    return v


class ReferralIn(BaseModel):
    source_ref: str
    pillar: Pillar
    partner_code: str
    pathogen: str | None = Field(None, max_length=80)
    collected_on: date | None = None


@router.post("/api/oh/genomics/referrals")
def add_referral(b: ReferralIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    if b.partner_code not in gx.partner_codes():
        raise HTTPException(422, "Unknown partner lab.")
    if b.pathogen and looks_personal(b.pathogen):
        raise HTTPException(422, "Pathogen must not contain phone numbers or email addresses.")
    r = OhW3GenReferral(source_ref=_ref(b.source_ref), pillar=b.pillar, pathogen=b.pathogen, collected_on=b.collected_on,
                        partner_code=b.partner_code, referred_by=p.username,
                        history=[{"status": "referred", "on": date.today().isoformat(), "by": p.username}])
    db.add(r)
    db.commit()
    return {"id": r.id, "status": r.status}


def _refs(db: Session) -> list[dict]:
    return [{"id": r.id, "source_ref": r.source_ref, "pillar": r.pillar, "pathogen": r.pathogen,
             "collected_on": r.collected_on.isoformat() if r.collected_on else None, "partner_code": r.partner_code,
             "status": r.status, "history": r.history or []} for r in db.query(OhW3GenReferral).order_by(OhW3GenReferral.id.desc())]


@router.get("/api/oh/genomics/referrals")
def referrals(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return {"demo": demo, "statuses": list(STATUSES), "referrals": gx.demo()[0] if demo else _refs(db)}


class StatusIn(BaseModel):
    status: Literal["received", "sequenced", "result"]
    note: str | None = Field(None, max_length=120)


def _advance(r: OhW3GenReferral, status: str, who: str, note: str | None = None) -> None:
    if STATUSES.index(status) != STATUSES.index(r.status) + 1:
        raise HTTPException(409, f"Custody moves one step at a time: now '{r.status}', next is '{STATUSES[STATUSES.index(r.status) + 1] if r.status != 'result' else 'none'}'.")
    r.status = status
    r.history = (r.history or []) + [{"status": status, "on": date.today().isoformat(), "by": who, "note": note}]


@router.post("/api/oh/genomics/referrals/{rid}/status")
def set_status(rid: int, b: StatusIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    r = db.get(OhW3GenReferral, rid)
    if r is None:
        raise HTTPException(404, "Referral not found.")
    if b.note and looks_personal(b.note):
        raise HTTPException(422, "Notes must not contain phone numbers or email addresses.")
    _advance(r, b.status, p.username, b.note)
    db.commit()
    return {"id": r.id, "status": r.status}


class ResultIn(BaseModel):
    source_ref: str | None = None
    referral_id: int | None = None
    pillar: Pillar | None = None
    pathogen: str = Field(max_length=80)
    lineage: str | None = Field(None, max_length=40)
    clade: str | None = Field(None, max_length=40)
    st: str | None = Field(None, max_length=20)
    amr_genes: list[str] = []
    accession_db: Literal["ENA", "NCBI", "pending"] = "pending"
    accession: str | None = None
    collected_on: date | None = None


@router.post("/api/oh/genomics/results")
def add_result(b: ResultIn, p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    ref = None
    if b.referral_id is not None:
        ref = db.get(OhW3GenReferral, b.referral_id)
        if ref is None:
            raise HTTPException(404, "Referral not found.")
    src, pillar = b.source_ref or (ref and ref.source_ref), b.pillar or (ref and ref.pillar)
    when = b.collected_on or (ref and ref.collected_on)
    if not src or not pillar or not when:
        raise HTTPException(422, "Give the source sample (module:id), pillar and collection date, or a referral that has them.")
    if not (b.lineage or b.clade or b.st):
        raise HTTPException(422, "Give at least one of lineage, clade or ST.")
    if b.accession and not gx.ACCESSION_RE.match(b.accession):
        raise HTTPException(422, "Accession should be an ENA/NCBI accession (letters, digits, dots, dashes).")
    if any(looks_personal(x) for x in [b.pathogen, b.lineage or "", b.clade or "", b.st or ""] + b.amr_genes):
        raise HTTPException(422, "Fields must not contain phone numbers or email addresses.")
    row = OhW3GenResult(referral_id=b.referral_id, source_ref=_ref(src), pillar=pillar, pathogen=b.pathogen.strip(), lineage=b.lineage,
                        clade=b.clade, st=b.st, amr_genes=sorted({g.strip() for g in b.amr_genes if g.strip()}),
                        accession_db=b.accession_db if b.accession else "pending", accession=b.accession,
                        collected_on=when, recorded_by=p.username)
    db.add(row)
    if ref is not None:
        while ref.status != "result":
            _advance(ref, STATUSES[STATUSES.index(ref.status) + 1], p.username, "with result")
    db.flush()
    n = gx.run_rules(db)
    db.commit()
    return {"id": row.id, "signals": n}


@router.get("/api/oh/genomics/results")
def results(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    return {"demo": demo, "results": gx.demo()[1] if demo else gx.result_rows(db)}


@router.get("/api/oh/genomics/clusters")
def cluster_view(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    rs = gx.demo()[1] if demo else gx.result_rows(db)
    return {"demo": demo, "window_days": gx.CLUSTER_DAYS, "clusters": gx.clusters(rs)}


@router.post("/api/oh/genomics/rules/run")
def run(p: Principal = Depends(require(*RECORD)), db: Session = Depends(get_db)):
    n = gx.run_rules(db)
    db.commit()
    return {"signals": n}


@router.get("/api/oh/genomics/summary")
def summary(demo: bool = False, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    refs, rs = gx.demo() if demo else (_refs(db), gx.result_rows(db))
    cl = gx.clusters(rs)
    cross = [c for c in cl if c["cross_pillar"]]
    open_ = sum(1 for r in refs if r["status"] != "result")
    head = (f"{len(refs)} samples referred to partner labs, {len(rs)} sequenced results, {len(cross)} cross-pillar genomic cluster(s) in the last "
            f"{gx.CLUSTER_DAYS}-day windows." if refs or rs else
            "No samples referred yet. Refer an isolate to a partner lab to start the chain of custody; sequencing results will appear here.")
    return {"demo": demo, "headline": head, "cards": {"referrals": len(refs), "in_progress": open_, "results": len(rs),
                                                        "cross_pillar_clusters": len(cross)}}
