"""Digital Biodiversity Register (docs/BIODIVERSITY_REGISTER.md). Registered automatically (ext_* module); switched by
the profile key modules.biodiversity.

Public (no sign-in, when the profile allows it; rate-limited per IP):
  GET  /biodiversity                               library, "Is this in my area?", contribute, acknowledgements, track
  GET  /api/bdr/meta | stats | species | species/{id} | media/{id} | lookup | acknowledgements
  POST /api/bdr/contributions                      a contribution (never touches the main register)
  GET  /api/bdr/track/{token}, POST .../reply      the contributor follows their contribution and answers questions
Experts (assigned per taxon group and area by an admin or coordinator):
  GET  /biodiversity/review                        expert desk
  GET  /api/bdr/review/queue, GET .../contributions/{id}, POST .../claim, POST .../decide
  POST/PATCH /api/bdr/register/species|records, POST .../retire, POST/DELETE /api/bdr/register/media
  GET  /api/bdr/audit, GET /api/bdr/darwincore.csv
Managers (admin, coordinator): GET/POST /api/bdr/areas, GET/POST /api/bdr/experts
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config
from .biodiversity import core as B
from .biodiversity.tables import (BdrArea, BdrAudit, BdrContribution, BdrExpert, BdrMedia,  # noqa: F401
                                  BdrRecord, BdrSpecies)
from .brain.engine import looks_personal
from .db import SessionLocal, get_db
from .security import Principal, current_user

router = APIRouter(tags=["biodiversity-register"])
from .onehealth import catalogue as _catalogue  # noqa: E402
_catalogue.set_href("E11", "/biodiversity")
WEB = Path(__file__).resolve().parent.parent / "web"
EXPORT = ("admin", "coordinator", "scientist", "vet", "dso", "mo", "doctor", "lab", "medcol")


# ------------------------------------------------------------------ demo register and who is asking
def _is_demo(request: Request) -> bool:
    return request.query_params.get("demo") == "1"


def _db(request: Request):
    """The real register, or (?demo=1) the read-only demo register (app/biodiversity/demo.py)."""
    if _is_demo(request):
        if request.method != "GET":
            raise HTTPException(403, "This is the demo register: nothing can be saved here. Open the real register to contribute.")
        from .biodiversity import demo
        db = demo.session()
    else:
        db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _optional_user(request: Request, db: Session = Depends(get_db)) -> Principal | None:
    if _is_demo(request) or not request.headers.get("authorization", "").lower().startswith("bearer "):
        return None                       # the demo library is always shown as the public sees it
    try:
        return current_user(request, db)
    except HTTPException:
        return None


def _signed_in(request: Request, p: Principal | None = Depends(_optional_user)) -> Principal:
    if _is_demo(request):                 # the demo expert desk can be opened without an account (read-only)
        from .biodiversity import demo
        return demo.VIEWER
    if p is None:
        raise HTTPException(401, "Not signed in.")
    return p


def _viewer(request: Request, p: Principal | None = Depends(_optional_user)) -> Principal | None:
    if p is None and not B.public_library() and not _is_demo(request):
        raise HTTPException(401, "Sign in to open the biodiversity register.")
    return p


LIMITS = {"read": (120, 1.0), "lookup": (30, 4.0), "write": (6, 120.0)}     # burst, seconds per token (per IP)
DEMO_LIMITS = {"write": (30, 10.0)}


def _limited(kind: str):
    def dep(request: Request):
        from .public import _buckets, client_ip
        burst, every = (DEMO_LIMITS.get(kind) if config.DEMO_MODE else None) or LIMITS[kind]
        if not _buckets.take(("bdr", kind, client_ip(request)), burst, every):
            raise HTTPException(429, "Too many requests. Please wait a few minutes and try again.")
    return dep


def _expert_or_manager(db: Session, p: Principal) -> None:
    if p.role in B.MANAGERS or B.expert_row(db, p.username):
        return
    raise HTTPException(403, "Only assigned experts can open the expert desk.")


def _demo_codes():
    from .biodiversity.demo import TRACK_EXAMPLES
    return TRACK_EXAMPLES


def _clean(*vals):
    for v in vals:
        if v and looks_personal(str(v)):
            raise HTTPException(422, "Please do not put phone numbers or email addresses in the text.")


# ------------------------------------------------------------------ pages
@router.get("/biodiversity", include_in_schema=False)
def page():
    return FileResponse(WEB / "bdr.html", headers={"Cache-Control": "no-store"})


@router.get("/biodiversity/demo", include_in_schema=False)
def demo_page():
    return RedirectResponse("/biodiversity?demo=1", status_code=307)


@router.get("/biodiversity/review", include_in_schema=False)
def review_page():
    return FileResponse(WEB / "bdr_review.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ public reading
@router.get("/api/bdr/meta", dependencies=[Depends(_limited("read"))])
def meta(request: Request, p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    demo = _is_demo(request)
    if not demo:
        B.ensure_areas(db)
    areas = db.query(BdrArea).filter_by(active=True).order_by(BdrArea.kind, BdrArea.name_en).all()
    e = B.expert_row(db, p.username) if p else None
    return {"groups": B.GROUPS, "categories": [{"key": k, "en": v[0], "ml": v[1]} for k, v in B.CATEGORIES.items()],
            "iucn": B.IUCN, "origins": B.ORIGINS, "abundance": B.ABUNDANCE, "basis": B.BASIS,
            "media_kinds": B.MEDIA_KINDS, "licences": B.LICENCES, "area_kinds": B.AREA_KINDS,
            "contributor_kinds": B.CONTRIBUTOR_KINDS, "areas": [B.area_dict(a) for a in areas],
            "public_library": B.public_library(), "public_contributions": B.public_contributions(),
            "me": {"signed_in": p is not None, "role": p.role if p else None, "expert": bool(demo or e or (p and p.role == "admin")),
                   "manager": bool(demo or (p and p.role in B.MANAGERS))},
            "demo": demo, "demo_tracking_codes": sorted(_demo_codes()) if demo else []}


@router.get("/api/bdr/stats", dependencies=[Depends(_limited("read"))])
def stats(area: str | None = None, p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    a = B.area_or_422(db, area, required=False)
    rows, total = B.search(db, None, None, a.code if a else None, limit=100000)
    by_cat: dict[str, int] = {}
    for s in rows:
        c = B.group_label(s.taxon_group)["cat"] or "other"
        by_cat[c] = by_cat.get(c, 0) + 1
    rq = db.query(func.count(BdrRecord.id)).filter(BdrRecord.status == "active")
    cq = db.query(BdrContribution).filter(BdrContribution.status == "approved")
    if a:
        rq, cq = rq.filter(BdrRecord.area_code == a.code), cq.filter(BdrContribution.area_code == a.code)
    contributors = {(c.contributor_name or "").strip().lower() + "|" + (c.affiliation or "").lower() for c in cq.all()
                    if c.contributor_name}
    recent = (db.query(BdrSpecies).filter(BdrSpecies.status == "active").order_by(BdrSpecies.created_at.desc())
              .limit(6).all())
    oh = sum(1 for s_ in rows if B.OHL.link(s_.scientific_name))
    return {"species": total, "one_health": oh, "records": rq.scalar() or 0, "contributors": len(contributors), "by_category": by_cat,
            "open_contributions": db.query(func.count(BdrContribution.id)).filter(BdrContribution.status.in_(B.OPEN)).scalar(),
            "recent": B.cards(db, recent)}


@router.get("/api/bdr/species", dependencies=[Depends(_limited("read"))])
def species_list(q: str | None = Query(None, max_length=80), group: str | None = None, area: str | None = None,
                 page: int = Query(1, ge=1, le=1000), retired: int = 0, one_health: int = 0,
                 p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    a = B.area_or_422(db, area, required=False)
    full = bool(p and B.can_review(db, p, None, None))
    rows, total = B.search(db, q, group, a.code if a else None, include_retired=bool(retired) and full,
                           limit=48, offset=(page - 1) * 48, one_health=bool(one_health))
    return {"total": total, "page": page, "pages": max(1, -(-total // 48)), "rows": B.cards(db, rows, full)}


@router.get("/api/bdr/species/{sid}", dependencies=[Depends(_limited("read"))])
def species_detail(sid: int, p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    s = db.get(BdrSpecies, sid)
    full = bool(p and B.can_review(db, p, s.taxon_group if s else None, None))
    if s is None or (s.status != "active" and not full):
        raise HTTPException(404, "No such entry.")
    recs = db.query(BdrRecord).filter_by(species_id=s.id).filter(
        BdrRecord.status.in_(("active", "retired") if full else ("active",))).order_by(BdrRecord.observed_on.desc()).all()
    rm = B.media_for(db, "record", [r.id for r in recs])
    names = {a.code: a for a in db.query(BdrArea).all()}
    records = []
    for r in recs:
        d = B.record_dict(r, s, full) | {"media": rm.get(r.id, [])}
        a = names.get(r.area_code)
        d |= {"area_name_en": a.name_en if a else r.area_code, "area_name_ml": a.name_ml if a else None}
        records.append(d)
    hist = B.history(db, "species", s.id, full)
    return {"species": B.species_dict(s, full), "media": B.media_for(db, "species", [s.id]).get(s.id, []),
            "records": records, "contributors": B.contributors_for(db, s.id), "history": hist, "can_edit": full,
            "merged_into": s.merged_into}


@router.get("/api/bdr/media/{mid}")
def media_file(request: Request, mid: int, thumb: int = 0, p: Principal | None = Depends(_optional_user),
               db: Session = Depends(_db)):
    m = db.get(BdrMedia, mid)
    if m is None or m.status == "removed":
        raise HTTPException(404, "No such file.")
    if m.status != "active" and not _is_demo(request) and not (p and B.can_review(db, p, None, None)):
        raise HTTPException(404, "No such file.")
    if m.status == "active" and p is None and not B.public_library() and not _is_demo(request):
        raise HTTPException(401, "Sign in to open the biodiversity register.")
    path = Path((m.thumb_path if thumb and m.thumb_path else m.path) or "")
    if not path.is_file():
        raise HTTPException(404, "The file is missing.")
    headers = {"Cache-Control": ("public" if m.status == "active" else "private") + ", max-age=86400",
               "X-Content-Type-Options": "nosniff"}
    if m.mime == "application/pdf":
        headers["Content-Disposition"] = f'attachment; filename="biodiversity_{m.id}.pdf"'
    return Response(path.read_bytes(), media_type=m.mime, headers=headers)


@router.get("/api/bdr/lookup", dependencies=[Depends(_limited("lookup"))])
def lookup(area: str, q: str | None = Query(None, max_length=80), group: str | None = None,
           p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    """'Is this in my area?' Manual matching: name search plus a gallery of what is recorded in the area for the
    chosen group, so the person can compare their photo by eye. Nothing is stored."""
    a = B.area_or_422(db, area)
    in_area, elsewhere = [], []
    if q and q.strip():
        rows, _ = B.search(db, q, group, None, limit=40)
        for c in B.cards(db, rows):
            (in_area if a.code in c["areas"] else elsewhere).append(c)
    gallery_rows, gallery_total = B.search(db, None, group, a.code, limit=60)
    return {"area": B.area_dict(a), "query": q, "group": group, "in_area": in_area, "elsewhere": elsewhere,
            "gallery": B.cards(db, gallery_rows), "gallery_total": gallery_total}


@router.get("/api/bdr/acknowledgements", dependencies=[Depends(_limited("read"))])
def acknowledgements(area: str | None = None, p: Principal | None = Depends(_viewer), db: Session = Depends(_db)):
    q = db.query(BdrContribution).filter(BdrContribution.status == "approved", BdrContribution.acknowledge.is_(True))
    if area:
        q = q.filter(BdrContribution.area_code == B.area_or_422(db, area).code)
    people: dict[tuple, dict] = {}
    for c in q.order_by(BdrContribution.decided_at).all():
        if not (c.contributor_name or "").strip():
            continue
        k = (c.contributor_name.strip().lower(), (c.affiliation or "").strip().lower())
        e = people.setdefault(k, {"name": c.contributor_name.strip(), "affiliation": c.affiliation,
                                  "kind": c.contributor_kind, "accepted": 0, "first": None, "last": None})
        e["accepted"] += 1
        d = c.decided_at.date().isoformat() if c.decided_at else None
        e["first"] = e["first"] or d
        e["last"] = d
    rows = sorted(people.values(), key=lambda x: (-x["accepted"], x["name"].lower()))
    schools: dict[str, int] = {}
    for r in rows:
        if r["affiliation"]:
            schools[r["affiliation"]] = schools.get(r["affiliation"], 0) + r["accepted"]
    return {"people": rows, "groups": sorted(({"affiliation": k, "accepted": v} for k, v in schools.items()),
                                             key=lambda x: -x["accepted"])}


# ------------------------------------------------------------------ contributions (public)
class SpeciesIn(BaseModel):
    scientific_name: str | None = Field(None, max_length=160)
    authority: str | None = Field(None, max_length=120)
    common_name_en: str | None = Field(None, max_length=160)
    common_name_ml: str | None = Field(None, max_length=240)
    local_names: str | None = Field(None, max_length=300)
    taxon_group: str | None = Field(None, max_length=20)
    family: str | None = Field(None, max_length=80)
    iucn_status: str | None = Field(None, max_length=4)
    origin: str | None = Field(None, max_length=12)
    description_en: str | None = Field(None, max_length=8000)
    description_ml: str | None = Field(None, max_length=12000)
    uses_en: str | None = Field(None, max_length=4000)
    uses_restricted: bool | None = None
    sensitive: bool | None = None


class RecordIn(BaseModel):
    basis: str | None = Field(None, max_length=16)
    observed_on: date | None = None
    locality: str | None = Field(None, max_length=160)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    habitat: str | None = Field(None, max_length=120)
    abundance: str | None = Field(None, max_length=12)
    accession_no: str | None = Field(None, max_length=40)
    repository: str | None = Field(None, max_length=120)
    collector_credit: str | None = Field(None, max_length=160)
    determined_by: str | None = Field(None, max_length=120)
    reference: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=2000)


class MediaIn(BaseModel):
    b64: str = Field(max_length=20_500_000)
    kind: Literal["photo", "scan", "herbarium_sheet", "drawing", "document"] = "photo"
    caption: str | None = Field(None, max_length=300)
    licence: Literal["CC-BY-4.0", "CC-BY-NC-4.0", "CC0-1.0", "all-rights-reserved"] = "CC-BY-4.0"


class ContributorIn(BaseModel):
    name: str | None = Field(None, max_length=80)
    kind: Literal["public", "student", "teacher", "hobbyist", "researcher", "staff"] = "public"
    affiliation: str | None = Field(None, max_length=120)
    email: str | None = Field(None, max_length=120)
    acknowledge: bool = True


class ContributionIn(BaseModel):
    kind: Literal["new_species", "new_record", "edit_species", "add_media", "identify"]
    area_code: str | None = Field(None, max_length=24)
    taxon_group: str | None = Field(None, max_length=20)
    species_id: int | None = None
    species: SpeciesIn | None = None
    record: RecordIn | None = None
    message: str | None = Field(None, max_length=1000)
    contributor: ContributorIn = ContributorIn()
    media: list[MediaIn] = Field(default_factory=list, max_length=3)
    agree: bool = False


def _sp_fields(m: BaseModel | None) -> dict:
    return {k: v for k, v in (m.model_dump() if m else {}).items() if v not in (None, "")}


@router.post("/api/bdr/contributions", dependencies=[Depends(_limited("write"))])
def contribute(b: ContributionIn, p: Principal | None = Depends(_optional_user), db: Session = Depends(_db)):
    if p is None and not B.public_contributions():
        raise HTTPException(401, "Sign in to contribute to the biodiversity register.")
    if not b.agree:
        raise HTTPException(422, "Please confirm that you may share these pictures and text under the chosen licence.")
    B.ensure_areas(db)
    sp, rec = _sp_fields(b.species), _sp_fields(b.record)
    if b.taxon_group and b.taxon_group not in B.GROUP_KEYS:
        raise HTTPException(422, "Unknown group.")
    if sp.get("taxon_group") and sp["taxon_group"] not in B.GROUP_KEYS:
        raise HTTPException(422, "Unknown group.")
    who = b.contributor
    if who.kind == "student" and who.email:
        raise HTTPException(422, "Students: please leave the email empty. Your teacher or school can follow up.")
    if who.email and "@" not in who.email:
        raise HTTPException(422, "That email address does not look right.")
    _clean(who.name, who.affiliation, b.message, *(v for v in sp.values() if isinstance(v, str)),
           *(v for k, v in rec.items() if isinstance(v, str)), *(m.caption for m in b.media))
    target = None
    if b.species_id:
        target = db.get(BdrSpecies, b.species_id)
        if target is None or target.status != "active":
            raise HTTPException(422, "Unknown register entry.")
    area = B.area_or_422(db, b.area_code, required=b.kind in ("new_record", "identify"))
    named = any(sp.get(k) for k in ("scientific_name", "common_name_en", "common_name_ml", "local_names"))
    if b.kind == "new_species" and not (named or b.media):
        raise HTTPException(422, "Give a name you know it by, or add a photo.")
    if b.kind in ("new_record", "edit_species", "add_media") and target is None:
        raise HTTPException(422, "Choose the register entry this is about.")
    if b.kind == "identify" and not b.media:
        raise HTTPException(422, "Add a photo of what you saw.")
    if b.kind == "add_media" and not b.media:
        raise HTTPException(422, "Add at least one picture or document.")
    if b.kind == "edit_species" and not (sp or b.message):
        raise HTTPException(422, "Say what should be corrected or added.")
    c = BdrContribution(token=B.new_token(), kind=b.kind, area_code=area.code if area else None,
                        taxon_group=b.taxon_group or sp.get("taxon_group") or (target.taxon_group if target else None),
                        species_id=target.id if target else None,
                        payload=json.dumps({"species": sp, "record": rec, "message": b.message}, default=str,
                                           ensure_ascii=False),
                        contributor_name=(who.name or "").strip() or None, contributor_kind=who.kind,
                        affiliation=(who.affiliation or "").strip() or None,
                        contact_email=(who.email or "").strip() or None, acknowledge=who.acknowledge,
                        username=p.username if p else None, user_role=p.role if p else None)
    db.add(c)
    db.flush()
    while db.query(BdrContribution).filter(BdrContribution.token == c.token, BdrContribution.id != c.id).first():
        c.token = B.new_token()
    for m in b.media:
        B.save_media(db, b64=m.b64, kind=m.kind, owner_type="contribution", owner_id=c.id, caption=m.caption,
                     credit_=B.credit(c), licence=m.licence, uploaded_by=p.username if p else None, status="pending",
                     contribution_id=c.id)
    if b.message:
        B.talk(c, "contributor", b.message)
    B.audit(db, "contribution", c.id, "submit", {"kind": (None, c.kind), "area_code": (None, c.area_code)}, p,
            "contribution", c)
    db.commit()
    return {"saved": True, "token": c.token, "track_url": f"/biodiversity#track/{c.token}", "status": c.status}


def _by_token(db: Session, token: str) -> BdrContribution:
    t = (token or "").strip().upper()
    if not (6 <= len(t) <= 24 and t.isalnum()):
        raise HTTPException(404, "No contribution with this code.")
    c = db.query(BdrContribution).filter_by(token=t).first()
    if c is None:
        raise HTTPException(404, "No contribution with this code.")
    return c


@router.get("/api/bdr/track/{token}", dependencies=[Depends(_limited("lookup"))])
def track(token: str, db: Session = Depends(_db)):
    c = _by_token(db, token)
    d = B.contribution_dict(db, c, full=False)
    s = db.get(BdrSpecies, c.result_species_id or c.species_id or 0)
    a = db.query(BdrArea).filter_by(code=c.area_code).first() if c.area_code else None
    d |= {"species": B.species_dict(s, False) if s else None, "area": B.area_dict(a) if a else None,
          "contributor_name": c.contributor_name if c.acknowledge else None, "affiliation": c.affiliation,
          "token": c.token}
    d["media"] = [m for m in d["media"] if m["status"] == "active"]      # pending pictures are not served publicly
    return d


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    media: list[MediaIn] = Field(default_factory=list, max_length=2)


@router.post("/api/bdr/track/{token}/reply", dependencies=[Depends(_limited("write"))])
def reply(token: str, b: ReplyIn, db: Session = Depends(_db)):
    c = _by_token(db, token)
    if c.status not in B.OPEN:
        raise HTTPException(409, "This contribution has already been decided.")
    _clean(b.text, *(m.caption for m in b.media))
    B.talk(c, "contributor", b.text)
    for m in b.media:
        B.save_media(db, b64=m.b64, kind=m.kind, owner_type="contribution", owner_id=c.id, caption=m.caption,
                     credit_=B.credit(c), licence=m.licence, uploaded_by=None, status="pending", contribution_id=c.id)
    old = c.status
    c.status = "pending"
    B.audit(db, "contribution", c.id, "reply", {"status": (old, "pending")}, None, "contribution", c)
    db.commit()
    return {"saved": True, "status": c.status}


# ------------------------------------------------------------------ expert desk
@router.get("/api/bdr/review/queue")
def queue(status: str = "open", mine: int = 0, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    _expert_or_manager(db, p)
    q = db.query(BdrContribution)
    q = q.filter(BdrContribution.status.in_(B.OPEN)) if status == "open" else q.filter(BdrContribution.status == status)
    if mine:
        q = q.filter(BdrContribution.assigned_to == p.username)
    rows = q.order_by(BdrContribution.submitted_at).limit(500).all()
    visible = [c for c in rows if p.role in B.MANAGERS or B.can_review(db, p, c.taxon_group, c.area_code)]
    counts = dict(db.query(BdrContribution.status, func.count(BdrContribution.id)).group_by(BdrContribution.status).all())
    out = []
    for c in visible:
        pl = json.loads(c.payload or "{}")
        sp = pl.get("species") or {}
        out.append({"id": c.id, "kind": c.kind, "status": c.status, "area_code": c.area_code, "taxon_group": c.taxon_group,
                    "title": sp.get("scientific_name") or sp.get("common_name_en") or sp.get("common_name_ml")
                    or sp.get("local_names") or (pl.get("message") or "")[:60] or c.kind,
                    "credit": B.credit(c), "contributor_kind": c.contributor_kind, "submitted_at": c.submitted_at.isoformat(timespec="minutes"),
                    "assigned_to": c.assigned_to, "species_id": c.species_id,
                    "media": db.query(func.count(BdrMedia.id)).filter(BdrMedia.contribution_id == c.id).scalar(),
                    "can_decide": B.can_review(db, p, c.taxon_group, c.area_code)})
    return {"rows": out, "counts": counts}


def _contribution(db: Session, cid: int, p: Principal) -> BdrContribution:
    _expert_or_manager(db, p)
    c = db.get(BdrContribution, cid)
    if c is None:
        raise HTTPException(404, "No such contribution.")
    if p.role not in B.MANAGERS and not B.can_review(db, p, c.taxon_group, c.area_code):
        raise HTTPException(403, "This contribution is outside your groups or areas.")
    return c


@router.get("/api/bdr/review/contributions/{cid}")
def review_one(cid: int, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    c = _contribution(db, cid, p)
    d = B.contribution_dict(db, c, full=True)
    s = db.get(BdrSpecies, c.species_id or 0)
    d["target"] = B.species_dict(s, True) if s else None
    d["can_decide"] = B.can_review(db, p, c.taxon_group, c.area_code)
    d["history"] = B.history(db, "contribution", c.id, True)
    pl = d["payload"].get("species") or {}
    name = pl.get("scientific_name") or pl.get("common_name_en")
    d["suggestions"] = B.cards(db, B.search(db, name, None, None, limit=8)[0]) if name else []
    return d


class ClaimIn(BaseModel):
    username: str | None = Field(None, max_length=60)


@router.post("/api/bdr/review/contributions/{cid}/claim")
def claim(cid: int, b: ClaimIn | None = None, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    c = _contribution(db, cid, p)
    who = (b.username if b and b.username else None) or p.username
    if who != p.username and p.role not in B.MANAGERS:
        raise HTTPException(403, "Only an admin or coordinator can assign to someone else.")
    if who != p.username:
        e = B.expert_row(db, who)
        if e is None:
            raise HTTPException(422, "That person is not an assigned expert.")
    old = c.assigned_to
    c.assigned_to = who
    B.audit(db, "contribution", c.id, "assign", {"assigned_to": (old, who)}, p, "admin" if who != p.username else "expert_edit", c)
    db.commit()
    return {"ok": True, "assigned_to": who}


class MediaDecision(BaseModel):
    id: int
    accept: bool = True
    target: Literal["species", "record"] = "record"
    caption: str | None = Field(None, max_length=300)


class DecideIn(BaseModel):
    action: Literal["approve", "reject", "needs_info", "duplicate"]
    note: str | None = Field(None, max_length=1000)
    internal_note: str | None = Field(None, max_length=1000)
    species_id: int | None = None
    species: SpeciesIn | None = None
    record: RecordIn | None = None
    add_record: bool = True
    media: list[MediaDecision] = Field(default_factory=list, max_length=20)
    duplicate_of: int | None = None


@router.post("/api/bdr/review/contributions/{cid}/decide")
def decide(cid: int, b: DecideIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    c = _contribution(db, cid, p)
    sp = _sp_fields(b.species)
    group = sp.get("taxon_group") or c.taxon_group
    if not B.can_review(db, p, group, c.area_code):
        raise HTTPException(403, "Only an expert assigned to this group and area can decide.")
    sid = b.species_id or (c.species_id if c.kind in ("edit_species", "add_media", "new_record") else None)
    record = (_sp_fields(b.record) if b.record else {}) if b.add_record else None
    return B.decide(db, c, p, b.action, note=b.note, internal_note=b.internal_note, species_id=sid,
                    species=sp or None, record=record, media=[m.model_dump() for m in b.media],
                    duplicate_of=b.duplicate_of)


# ------------------------------------------------------------------ expert edits to the main register
def _src(p: Principal) -> str:
    return "admin" if p.role in B.MANAGERS else "expert_edit"


class NewSpeciesIn(BaseModel):
    species: SpeciesIn
    area_code: str | None = Field(None, max_length=24)
    record: RecordIn | None = None
    reason: str | None = Field(None, max_length=300)


@router.post("/api/bdr/register/species")
def add_species(b: NewSpeciesIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    sp = _sp_fields(b.species)
    B.require_expert(db, p, sp.get("taxon_group"), b.area_code)
    s = B.create_species(db, sp, p, _src(p), None, b.reason)
    r = None
    if b.area_code:
        a = B.area_or_422(db, b.area_code)
        r = B.create_record(db, s, a.code, _sp_fields(b.record), p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True, "species_id": s.id, "record_id": r.id if r else None}


class EditIn(BaseModel):
    species: SpeciesIn | None = None
    record: RecordIn | None = None
    reason: str = Field(min_length=3, max_length=300)
    version: int | None = None              # the version the expert edited; refused if someone saved in between


@router.patch("/api/bdr/register/species/{sid}")
def edit_species(sid: int, b: EditIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    s = db.get(BdrSpecies, sid)
    if s is None:
        raise HTTPException(404, "No such entry.")
    B.require_expert(db, p, s.taxon_group)
    if b.version is not None and b.version != s.version:
        raise HTTPException(409, "Someone else changed this entry while you were editing. Reload and try again.")
    fields = b.species.model_dump(exclude_unset=True) if b.species else {}
    if fields.get("taxon_group"):
        B.require_expert(db, p, fields["taxon_group"])
    ch = B.update_species(db, s, fields, p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True, "changed": sorted(ch), "version": s.version}


class RetireIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    merged_into: int | None = None


@router.post("/api/bdr/register/species/{sid}/retire")
def retire_species(sid: int, b: RetireIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    s = db.get(BdrSpecies, sid)
    if s is None or s.status != "active":
        raise HTTPException(404, "No such active entry.")
    B.require_expert(db, p, s.taxon_group)
    if b.merged_into:
        t = db.get(BdrSpecies, b.merged_into)
        if t is None or t.status != "active" or t.id == s.id:
            raise HTTPException(422, "Choose an active entry to merge into.")
        n = db.query(BdrRecord).filter_by(species_id=s.id).update({"species_id": t.id})
        db.query(BdrMedia).filter_by(owner_type="species", owner_id=s.id).update({"owner_id": t.id})
        B.audit(db, "species", t.id, "merge", {"merged_from": (None, s.id), "records_moved": (None, n)}, p, _src(p),
                None, b.reason)
    s.status, s.merged_into, s.version = "retired", b.merged_into, s.version + 1
    B.audit(db, "species", s.id, "retire", {"status": ("active", "retired"), "merged_into": (None, b.merged_into)},
            p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True}


class NewRecordIn(BaseModel):
    species_id: int
    area_code: str = Field(max_length=24)
    record: RecordIn = RecordIn()
    reason: str | None = Field(None, max_length=300)


@router.post("/api/bdr/register/records")
def add_record(b: NewRecordIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    s = db.get(BdrSpecies, b.species_id)
    if s is None or s.status != "active":
        raise HTTPException(422, "Unknown register entry.")
    a = B.area_or_422(db, b.area_code)
    B.require_expert(db, p, s.taxon_group, a.code)
    r = B.create_record(db, s, a.code, _sp_fields(b.record), p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True, "record_id": r.id}


@router.patch("/api/bdr/register/records/{rid}")
def edit_record(rid: int, b: EditIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    r = db.get(BdrRecord, rid)
    if r is None:
        raise HTTPException(404, "No such record.")
    s = db.get(BdrSpecies, r.species_id)
    B.require_expert(db, p, s.taxon_group if s else None, r.area_code)
    if b.version is not None and b.version != r.version:
        raise HTTPException(409, "Someone else changed this record while you were editing. Reload and try again.")
    ch = B.update_record(db, r, b.record.model_dump(exclude_unset=True) if b.record else {}, p, _src(p), b.reason)
    db.commit()
    return {"saved": True, "changed": sorted(ch), "version": r.version}


@router.post("/api/bdr/register/records/{rid}/retire")
def retire_record(rid: int, b: RetireIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    r = db.get(BdrRecord, rid)
    if r is None or r.status != "active":
        raise HTTPException(404, "No such active record.")
    s = db.get(BdrSpecies, r.species_id)
    B.require_expert(db, p, s.taxon_group if s else None, r.area_code)
    r.status, r.version = "retired", r.version + 1
    B.audit(db, "record", r.id, "retire", {"status": ("active", "retired")}, p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True}


class ExpertMediaIn(MediaIn):
    owner_type: Literal["species", "record"]
    owner_id: int
    credit: str | None = Field(None, max_length=160)
    reason: str | None = Field(None, max_length=300)


@router.post("/api/bdr/register/media")
def add_media(b: ExpertMediaIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    """Experts and staff digitising the collection: scanned herbarium sheets, field notebooks, photos."""
    owner = db.get(BdrSpecies if b.owner_type == "species" else BdrRecord, b.owner_id)
    if owner is None:
        raise HTTPException(404, "No such entry.")
    s = owner if b.owner_type == "species" else db.get(BdrSpecies, owner.species_id)
    B.require_expert(db, p, s.taxon_group if s else None, getattr(owner, "area_code", None))
    m = B.save_media(db, b64=b.b64, kind=b.kind, owner_type=b.owner_type, owner_id=owner.id, caption=b.caption,
                     credit_=b.credit, licence=b.licence, uploaded_by=p.username, status="active")
    B.audit(db, "media", m.id, "create", {"owner": (None, f"{b.owner_type}:{owner.id}"), "kind": (None, m.kind)}, p,
            _src(p), None, b.reason)
    db.commit()
    return {"saved": True, "media": B.media_dict(m)}


class RemoveIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.delete("/api/bdr/register/media/{mid}")
def remove_media(mid: int, b: RemoveIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    m = db.get(BdrMedia, mid)
    if m is None or m.status == "removed":
        raise HTTPException(404, "No such file.")
    _expert_or_manager(db, p)
    if p.role not in B.MANAGERS and not B.can_review(db, p, None, None):
        raise HTTPException(403, "Only experts can remove files.")
    old = m.status
    B.remove_media_files(m)
    m.status = "removed"
    B.audit(db, "media", m.id, "remove", {"status": (old, "removed")}, p, _src(p), None, b.reason)
    db.commit()
    return {"saved": True}


@router.get("/api/bdr/audit")
def audit_log(entity: str | None = None, entity_id: int | None = None, contribution_id: int | None = None,
              limit: int = Query(200, ge=1, le=2000), p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    _expert_or_manager(db, p)
    q = db.query(BdrAudit)
    if entity:
        q = q.filter(BdrAudit.entity == entity)
    if entity_id is not None:
        q = q.filter(BdrAudit.entity_id == entity_id)
    if contribution_id is not None:
        q = q.filter(BdrAudit.contribution_id == contribution_id)
    rows = q.order_by(BdrAudit.id.desc()).limit(limit).all()
    return {"rows": [{"id": r.id, "at": r.at.isoformat(timespec="seconds"), "entity": r.entity, "entity_id": r.entity_id,
                      "action": r.action, "changes": json.loads(r.changes or "{}"), "by_user": r.by_user,
                      "by_role": r.by_role, "source": r.source, "contribution_id": r.contribution_id,
                      "credit": r.credit, "reason": r.reason} for r in rows]}


@router.get("/api/bdr/darwincore.csv")
def darwincore(p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    if p.role not in EXPORT and not B.expert_row(db, p.username):
        raise HTTPException(403, "Your role cannot download the register.")
    return Response(B.dwc_csv(db), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="biodiversity_register_darwincore.csv"'})


# ------------------------------------------------------------------ managers: areas and experts
@router.get("/api/bdr/areas")
def list_areas(p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    _expert_or_manager(db, p)
    B.ensure_areas(db)
    return {"rows": [B.area_dict(a) for a in db.query(BdrArea).order_by(BdrArea.code).all()]}


class AreaIn(BaseModel):
    code: str = Field(min_length=2, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    name_en: str = Field(min_length=2, max_length=120)
    name_ml: str | None = Field(None, max_length=200)
    kind: Literal["panchayat", "ward", "school", "campus", "wetland", "coast", "forest", "other"] = "school"
    parent_code: str | None = Field(None, max_length=24)
    notes: str | None = Field(None, max_length=300)
    active: bool = True


@router.post("/api/bdr/areas")
def save_area(b: AreaIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db)):
    if p.role not in B.MANAGERS:
        raise HTTPException(403, "Only an admin or coordinator can add areas.")
    _clean(b.name_en, b.notes)
    code = b.code.upper()
    if b.parent_code and not db.query(BdrArea).filter_by(code=b.parent_code.upper()).first():
        raise HTTPException(422, "Unknown parent area.")
    a = db.query(BdrArea).filter_by(code=code).first()
    fields = b.model_dump() | {"code": code, "parent_code": b.parent_code.upper() if b.parent_code else None}
    if a is None:
        a = BdrArea(created_by=p.username)
        B.apply_fields(a, fields, tuple(fields))
        db.add(a)
        db.flush()
        B.audit(db, "area", a.id, "create", {k: (None, v) for k, v in fields.items()}, p, "admin")
    else:
        ch = B.apply_fields(a, fields, tuple(fields))
        if ch:
            B.audit(db, "area", a.id, "update", ch, p, "admin")
    db.commit()
    return {"saved": True, "area": B.area_dict(a)}


@router.get("/api/bdr/experts")
def list_experts(request: Request, p: Principal = Depends(_signed_in), db: Session = Depends(_db),
                 users: Session = Depends(get_db)):
    _expert_or_manager(db, p)
    from .models import User
    out = []
    for e in db.query(BdrExpert).order_by(BdrExpert.username).all():
        u = None if _is_demo(request) else users.get(User, e.username)
        out.append({"username": e.username, "full_name": u.full_name if u else e.display_title, "role": u.role if u else None,
                    "display_title": e.display_title, "groups": e.groups, "areas": e.areas, "active": e.active,
                    "assigned_by": e.assigned_by, "assigned_at": e.assigned_at.isoformat(timespec="minutes")})
    return {"rows": out}


class ExpertIn(BaseModel):
    username: str = Field(min_length=2, max_length=60)
    display_title: str | None = Field(None, max_length=160)
    groups: str = Field("*", max_length=300)
    areas: str = Field("*", max_length=300)
    active: bool = True


@router.post("/api/bdr/experts")
def save_expert(b: ExpertIn, p: Principal = Depends(_signed_in), db: Session = Depends(_db),
                users: Session = Depends(get_db)):
    if p.role not in B.MANAGERS:
        raise HTTPException(403, "Only an admin or coordinator can assign experts.")
    from .models import User
    u = users.get(User, b.username.strip().lower()) or users.get(User, b.username.strip())
    if u is None:
        raise HTTPException(422, "No user with this username. Create the account first (role scientist suits most experts).")
    if u.role in ("surveyor", "citizen", "asha"):
        raise HTTPException(422, "This role cannot be a register expert. Give the expert a scientist account.")
    groups = " ".join(b.groups.split()) or "*"
    if any(g not in B.GROUP_KEYS and g != "*" for g in groups.split()):
        raise HTTPException(422, "Unknown group in the list.")
    areas = " ".join(a.upper() if a != "*" else a for a in b.areas.split()) or "*"
    known = {a.code for a in db.query(BdrArea.code).all()}
    if any(a not in known and a != "*" for a in areas.split()):
        raise HTTPException(422, "Unknown area in the list.")
    e = db.query(BdrExpert).filter_by(username=u.username).first()
    fields = {"display_title": b.display_title, "groups": groups, "areas": areas, "active": b.active}
    if e is None:
        e = BdrExpert(username=u.username, assigned_by=p.username)
        db.add(e)
        db.flush()
        ch = {k: (None, v) for k, v in fields.items()}
        B.apply_fields(e, fields, tuple(fields))
        B.audit(db, "expert", e.id, "assign", ch | {"username": (None, u.username)}, p, "admin")
    else:
        ch = B.apply_fields(e, fields, tuple(fields))
        if ch:
            B.audit(db, "expert", e.id, "update", ch, p, "admin")
    db.commit()
    return {"saved": True}
