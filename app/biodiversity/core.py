"""Digital Biodiversity Register: vocabularies, settings, areas, audit, media, search and the expert decision.

Deployment values (areas, whether the public may browse and contribute, licences) come from the profile:
modules.biodiversity.settings (docs/DEPLOYMENT_PROFILES.md rule 1 and 3).
"""
from __future__ import annotations

import base64
import csv
import io
import json
import secrets
import uuid
from datetime import date, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import config
from .. import profile as P
from . import onehealth as OHL
from .tables import BdrArea, BdrAudit, BdrContribution, BdrExpert, BdrMedia, BdrRecord, BdrSpecies

# ------------------------------------------------------------------ vocabularies (keys are stored; labels are shown)
# Field-language labels are machine-assisted drafts, to be corrected on the go (as agreed for the other modules).
GROUPS = [
    {"key": "tree", "cat": "plants", "en": "Trees", "ml": "മരങ്ങൾ"},
    {"key": "plant", "cat": "plants", "en": "Herbs, shrubs and climbers", "ml": "ചെടികൾ, കുറ്റിച്ചെടികൾ, വള്ളികൾ"},
    {"key": "grass", "cat": "plants", "en": "Grasses and sedges", "ml": "പുല്ലുകൾ"},
    {"key": "fern_moss", "cat": "plants", "en": "Ferns and mosses", "ml": "പന്നൽച്ചെടികൾ, പായലുകൾ"},
    {"key": "alga", "cat": "plants", "en": "Algae and seaweeds", "ml": "ആൽഗകൾ, കടൽപ്പായൽ"},
    {"key": "fungus", "cat": "fungi", "en": "Fungi and lichens", "ml": "കൂണുകൾ, ലൈക്കനുകൾ"},
    {"key": "butterfly_moth", "cat": "insects", "en": "Butterflies and moths", "ml": "പൂമ്പാറ്റകൾ, നിശാശലഭങ്ങൾ"},
    {"key": "dragonfly", "cat": "insects", "en": "Dragonflies and damselflies", "ml": "തുമ്പികൾ"},
    {"key": "beetle", "cat": "insects", "en": "Beetles", "ml": "വണ്ടുകൾ"},
    {"key": "bee_wasp_ant", "cat": "insects", "en": "Bees, wasps and ants", "ml": "തേനീച്ച, കടന്നൽ, ഉറുമ്പ്"},
    {"key": "insect_other", "cat": "insects", "en": "Other insects", "ml": "മറ്റു പ്രാണികൾ"},
    {"key": "spider", "cat": "invertebrates", "en": "Spiders and other arachnids", "ml": "ചിലന്തികൾ"},
    {"key": "crustacean", "cat": "invertebrates", "en": "Crabs, prawns and other crustaceans", "ml": "ഞണ്ട്, ചെമ്മീൻ"},
    {"key": "mollusc", "cat": "invertebrates", "en": "Snails, clams and other molluscs", "ml": "ഒച്ച്, കക്ക"},
    {"key": "invertebrate_other", "cat": "invertebrates", "en": "Other invertebrates", "ml": "മറ്റ് അകശേരുകികൾ"},
    {"key": "fish", "cat": "vertebrates", "en": "Fish", "ml": "മത്സ്യങ്ങൾ"},
    {"key": "amphibian", "cat": "vertebrates", "en": "Frogs and other amphibians", "ml": "തവളകൾ"},
    {"key": "reptile", "cat": "vertebrates", "en": "Reptiles", "ml": "ഉരഗങ്ങൾ"},
    {"key": "bird", "cat": "vertebrates", "en": "Birds", "ml": "പക്ഷികൾ"},
    {"key": "mammal", "cat": "vertebrates", "en": "Mammals", "ml": "സസ്തനികൾ"},
]
GROUP_KEYS = tuple(g["key"] for g in GROUPS)
CATEGORIES = {"plants": ("Plants", "സസ്യങ്ങൾ"), "fungi": ("Fungi", "കൂണുകൾ"), "insects": ("Insects", "പ്രാണികൾ"),
              "invertebrates": ("Other invertebrates", "മറ്റ് അകശേരുകികൾ"), "vertebrates": ("Animals with backbones", "കശേരുകികൾ")}
IUCN = ("NE", "DD", "LC", "NT", "VU", "EN", "CR", "EW", "EX")
ORIGINS = ("native", "endemic", "introduced", "invasive", "unknown")
ABUNDANCE = ("rare", "occasional", "common", "abundant", "unknown")
BASIS = ("observation", "photo", "specimen", "literature", "survey")
MEDIA_KINDS = ("photo", "scan", "herbarium_sheet", "drawing", "document")
LICENCES = ("CC-BY-4.0", "CC-BY-NC-4.0", "CC0-1.0", "all-rights-reserved")
AREA_KINDS = ("panchayat", "ward", "school", "campus", "wetland", "coast", "forest", "other")
CONTRIB_KINDS = ("new_species", "new_record", "edit_species", "add_media", "identify")
CONTRIBUTOR_KINDS = ("public", "student", "teacher", "hobbyist", "researcher", "staff")
STATUSES = ("pending", "needs_info", "approved", "rejected", "duplicate")
OPEN = ("pending", "needs_info")
MANAGERS = ("admin", "coordinator")

SPECIES_FIELDS = ("scientific_name", "authority", "common_name_en", "common_name_ml", "local_names", "taxon_group",
                  "family", "iucn_status", "origin", "description_en", "description_ml", "uses_en", "uses_restricted",
                  "sensitive")
RECORD_FIELDS = ("basis", "observed_on", "locality", "lat", "lon", "habitat", "abundance", "accession_no", "repository",
                 "collector_credit", "determined_by", "reference", "notes")

IMG_MAX_SIDE = 2400        # scans and herbarium sheets need detail
THUMB_SIDE = 480
RAW_MAX = 12_000_000
PDF_MAX = 15_000_000


def settings() -> dict:
    return P.get("modules.biodiversity.settings") or {}


def public_library() -> bool:
    return bool(settings().get("public_library", True))


def public_contributions() -> bool:
    return bool(settings().get("public_contributions", True))


def group_label(key: str | None) -> dict:
    for g in GROUPS:
        if g["key"] == key:
            return g
    return {"key": key, "cat": None, "en": key or "", "ml": None}


def groups_in(cat_or_group: str | None) -> tuple[str, ...] | None:
    """'insects' -> every insect group; 'beetle' -> ('beetle',); None/'' -> None (all)."""
    if not cat_or_group:
        return None
    if cat_or_group in CATEGORIES:
        return tuple(g["key"] for g in GROUPS if g["cat"] == cat_or_group)
    if cat_or_group in GROUP_KEYS:
        return (cat_or_group,)
    raise HTTPException(422, "Unknown group.")


# ------------------------------------------------------------------ areas
def ensure_areas(db: Session) -> None:
    """Areas listed in the profile are created once (an admin can add more, e.g. schools, on the review page)."""
    want = settings().get("areas") or []
    if not want:
        return
    have = {a.code for a in db.query(BdrArea.code).all()}
    added = False
    for a in want:
        code = str(a.get("code") or "").strip().upper()
        if not code or code in have:
            continue
        row = BdrArea(code=code, name_en=a.get("name_en") or code, name_ml=a.get("name_ml"),
                      kind=a.get("kind") if a.get("kind") in AREA_KINDS else "other", parent_code=a.get("parent_code"),
                      notes=a.get("notes"), created_by="profile")
        db.add(row)
        db.flush()
        audit(db, "area", row.id, "create", {"code": [None, code]}, None, "system", reason="from the deployment profile")
        have.add(code)
        added = True
    if added:
        db.commit()


def area_or_422(db: Session, code: str | None, required: bool = True) -> BdrArea | None:
    if not code:
        if required:
            raise HTTPException(422, "Choose an area.")
        return None
    a = db.query(BdrArea).filter_by(code=code.strip().upper(), active=True).first()
    if a is None:
        raise HTTPException(422, "Unknown area.")
    return a


def area_dict(a: BdrArea) -> dict:
    return {"code": a.code, "name_en": a.name_en, "name_ml": a.name_ml, "kind": a.kind, "parent_code": a.parent_code,
            "notes": a.notes, "active": a.active}


# ------------------------------------------------------------------ audit
def _j(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def audit(db: Session, entity: str, entity_id: int, action: str, changes: dict, p, source: str,
          contribution: BdrContribution | None = None, reason: str | None = None) -> None:
    db.add(BdrAudit(entity=entity, entity_id=entity_id, action=action,
                    changes=json.dumps({k: [_j(a), _j(b)] for k, (a, b) in changes.items()}, ensure_ascii=False),
                    by_user=getattr(p, "username", None), by_role=getattr(p, "role", None), source=source,
                    contribution_id=contribution.id if contribution else None,
                    credit=credit(contribution) if contribution else None, reason=(reason or None) and reason[:300]))


def apply_fields(obj, fields: dict, allowed: tuple) -> dict:
    """Set the given fields; return {field: [old, new]} for the ones that changed."""
    changes = {}
    for k, v in fields.items():
        if k not in allowed:
            continue
        old = getattr(obj, k, None)
        if old != v:
            changes[k] = (old, v)
            setattr(obj, k, v)
    return changes


def history(db: Session, entity: str, entity_id: int, full: bool) -> list[dict]:
    rows = db.query(BdrAudit).filter_by(entity=entity, entity_id=entity_id).order_by(BdrAudit.id).all()
    out = []
    for r in rows:
        ch = json.loads(r.changes or "{}")
        item = {"at": r.at.isoformat(timespec="seconds"), "action": r.action, "source": r.source, "credit": r.credit,
                "fields": sorted(ch), "contribution_id": r.contribution_id if full else None}
        if full:
            item |= {"by_user": r.by_user, "by_role": r.by_role, "changes": ch, "reason": r.reason}
        out.append(item)
    return out


# ------------------------------------------------------------------ experts
def expert_row(db: Session, username: str) -> BdrExpert | None:
    return db.query(BdrExpert).filter_by(username=username, active=True).first()


def _in(spec: str, value: str | None) -> bool:
    items = (spec or "").split()
    return "*" in items or value is None or value in items


def can_review(db: Session, p, group: str | None, area: str | None) -> bool:
    if p is None:
        return False
    if p.role == "admin":
        return True
    e = expert_row(db, p.username)
    return bool(e and _in(e.groups, group) and _in(e.areas, area))


def require_expert(db: Session, p, group: str | None = None, area: str | None = None) -> None:
    if not can_review(db, p, group, area):
        raise HTTPException(403, "Only an expert assigned to this group and area can do this.")


def expert_title(db: Session, username: str | None) -> str | None:
    if not username:
        return None
    e = db.query(BdrExpert).filter_by(username=username).first()
    return (e.display_title if e else None) or "Observatory expert"


# ------------------------------------------------------------------ contributors
def credit(c: BdrContribution | None) -> str:
    if c is None:
        return ""
    if not c.acknowledge or not (c.contributor_name or "").strip():
        return "Anonymous contributor" + (f" ({c.affiliation})" if c.affiliation and c.acknowledge else "")
    return c.contributor_name.strip() + (f" ({c.affiliation})" if c.affiliation else "")


def new_token() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"            # no 0/O, 1/I: easy to read out from a phone
    return "".join(secrets.choice(alphabet) for _ in range(10))


def talk(c: BdrContribution, who: str, text: str) -> None:
    conv = json.loads(c.conversation or "[]")
    conv.append({"at": datetime.utcnow().isoformat(timespec="seconds"), "from": who, "text": text[:1000]})
    c.conversation = json.dumps(conv[-50:], ensure_ascii=False)


# ------------------------------------------------------------------ media
def _decode(b64: str) -> bytes:
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    try:
        return base64.b64decode(b64, validate=False)
    except Exception:
        raise HTTPException(422, "The file is not base64.")


def _image(raw: bytes, side: int) -> tuple[bytes, int, int]:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 60_000_000                      # refuse decompression bombs
    img = Image.open(io.BytesIO(raw))
    img.load()
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((side, side))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=82, optimize=True)          # no exif=: metadata (GPS, phone model) is dropped
    return out.getvalue(), img.width, img.height


def _folder() -> Path:
    f = (Path(config.UPLOAD_DIR) / "biodiversity" / datetime.utcnow().strftime("%Y%m")).resolve()
    f.mkdir(parents=True, exist_ok=True)
    return f


def save_media(db: Session, *, b64: str, kind: str, owner_type: str, owner_id: int, caption: str | None,
               credit_: str | None, licence: str, uploaded_by: str | None, status: str,
               contribution_id: int | None = None, folder: Path | None = None) -> BdrMedia:
    from ..households import image_kind
    raw = _decode(b64)
    if kind not in MEDIA_KINDS:
        raise HTTPException(422, "Unknown media kind.")
    if licence not in LICENCES:
        raise HTTPException(422, "Unknown licence.")
    folder, stem = folder or _folder(), uuid.uuid4().hex
    if raw[:5] == b"%PDF-":
        if len(raw) > PDF_MAX:
            raise HTTPException(413, "The PDF is larger than 15 MB.")
        path = folder / f"{stem}.pdf"
        path.write_bytes(raw)
        row = BdrMedia(owner_type=owner_type, owner_id=owner_id, kind="document", mime="application/pdf", path=str(path),
                       size_bytes=len(raw))
    else:
        if len(raw) > RAW_MAX:
            raise HTTPException(413, "The picture is larger than 12 MB.")
        if not image_kind(raw):
            raise HTTPException(415, "Send a JPEG, PNG or WebP picture, or a PDF.")
        try:
            big, w, h = _image(raw, IMG_MAX_SIDE)
            small, _, _ = _image(raw, THUMB_SIDE)
        except Exception:
            raise HTTPException(415, "Could not read the picture. Try another file.")
        path, thumb = folder / f"{stem}.jpg", folder / f"{stem}_t.jpg"
        path.write_bytes(big)
        thumb.write_bytes(small)
        row = BdrMedia(owner_type=owner_type, owner_id=owner_id, kind=kind if kind != "document" else "scan",
                       mime="image/jpeg", path=str(path), thumb_path=str(thumb), width=w, height=h, size_bytes=len(big))
    row.caption, row.credit, row.licence = caption, credit_, licence
    row.status, row.uploaded_by, row.contribution_id = status, uploaded_by, contribution_id
    db.add(row)
    db.flush()
    return row


def remove_media_files(m: BdrMedia) -> None:
    for p in (m.path, m.thumb_path):
        if p:
            Path(p).unlink(missing_ok=True)
    m.path = m.thumb_path = None


def media_dict(m: BdrMedia) -> dict:
    return {"id": m.id, "kind": m.kind, "mime": m.mime, "caption": m.caption, "credit": m.credit, "licence": m.licence,
            "status": m.status, "width": m.width, "height": m.height, "owner_type": m.owner_type, "owner_id": m.owner_id,
            "url": f"/api/bdr/media/{m.id}", "thumb": f"/api/bdr/media/{m.id}?thumb=1" if m.thumb_path else None}


def media_for(db: Session, owner_type: str, ids: list[int], statuses=("active",)) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    if not ids:
        return out
    q = db.query(BdrMedia).filter(BdrMedia.owner_type == owner_type, BdrMedia.owner_id.in_(ids),
                                  BdrMedia.status.in_(statuses)).order_by(BdrMedia.id)
    for m in q.all():
        out.setdefault(m.owner_id, []).append(media_dict(m))
    return out


# ------------------------------------------------------------------ register views
def species_dict(s: BdrSpecies, full: bool) -> dict:
    g = group_label(s.taxon_group)
    d = {"id": s.id, "scientific_name": s.scientific_name, "authority": s.authority, "common_name_en": s.common_name_en,
         "common_name_ml": s.common_name_ml, "local_names": s.local_names, "taxon_group": s.taxon_group,
         "group_en": g["en"], "group_ml": g["ml"], "category": g["cat"], "family": s.family,
         "iucn_status": s.iucn_status, "origin": s.origin, "description_en": s.description_en,
         "description_ml": s.description_ml, "sensitive": s.sensitive, "status": s.status, "version": s.version,
         "updated_at": s.updated_at.isoformat(timespec="seconds") if s.updated_at else None,
         "uses_restricted": s.uses_restricted,
         "uses_en": s.uses_en if (full or not s.uses_restricted) else None,
         "one_health": OHL.link(s.scientific_name)}
    return d


def record_dict(r: BdrRecord, s: BdrSpecies | None, full: bool) -> dict:
    lat, lon = r.lat, r.lon
    if not full:
        if s is not None and s.sensitive:
            lat = lon = None
        elif lat is not None and lon is not None:
            lat, lon = round(lat, 3), round(lon, 3)          # about 100 m for the public
    return {"id": r.id, "species_id": r.species_id, "area_code": r.area_code, "basis": r.basis,
            "observed_on": r.observed_on.isoformat() if r.observed_on else None, "locality": r.locality, "lat": lat,
            "lon": lon, "habitat": r.habitat, "abundance": r.abundance, "accession_no": r.accession_no,
            "repository": r.repository, "collector_credit": r.collector_credit, "determined_by": r.determined_by,
            "reference": r.reference, "notes": r.notes, "status": r.status, "version": r.version,
            "source_contribution_id": r.source_contribution_id if full else None}


def search(db: Session, q: str | None, group: str | None, area: str | None, include_retired: bool = False,
           limit: int = 60, offset: int = 0, one_health: bool = False) -> tuple[list[BdrSpecies], int]:
    qs = db.query(BdrSpecies)
    if one_health:
        qs = qs.filter(or_(*(BdrSpecies.scientific_name.ilike(f"{n}%") for n in OHL.names())))
    if not include_retired:
        qs = qs.filter(BdrSpecies.status == "active")
    gs = groups_in(group)
    if gs:
        qs = qs.filter(BdrSpecies.taxon_group.in_(gs))
    if q and q.strip():
        like = f"%{q.strip()[:80]}%"
        qs = qs.filter(or_(BdrSpecies.scientific_name.ilike(like), BdrSpecies.common_name_en.ilike(like),
                           BdrSpecies.common_name_ml.ilike(like), BdrSpecies.local_names.ilike(like),
                           BdrSpecies.family.ilike(like)))
    if area:
        sub = db.query(BdrRecord.species_id).filter(BdrRecord.area_code == area, BdrRecord.status == "active")
        qs = qs.filter(BdrSpecies.id.in_(sub))
    total = qs.count()
    rows = qs.order_by(BdrSpecies.taxon_group, BdrSpecies.scientific_name).offset(offset).limit(limit).all()
    return rows, total


def areas_of(db: Session, species_ids: list[int]) -> dict[int, list[str]]:
    out: dict[int, set] = {}
    if species_ids:
        for sid, code in (db.query(BdrRecord.species_id, BdrRecord.area_code)
                          .filter(BdrRecord.species_id.in_(species_ids), BdrRecord.status == "active").distinct()):
            out.setdefault(sid, set()).add(code)
    return {k: sorted(v) for k, v in out.items()}


def cards(db: Session, rows: list[BdrSpecies], full: bool = False) -> list[dict]:
    ids = [s.id for s in rows]
    media = media_for(db, "species", ids)
    rec_media = {}
    recs = db.query(BdrRecord.id, BdrRecord.species_id).filter(BdrRecord.species_id.in_(ids),
                                                              BdrRecord.status == "active").all() if ids else []
    rm = media_for(db, "record", [r.id for r in recs])
    for rid, sid in recs:
        if rm.get(rid):
            rec_media.setdefault(sid, []).extend(rm[rid])
    where = areas_of(db, ids)
    out = []
    for s in rows:
        pics = [m for m in (media.get(s.id, []) + rec_media.get(s.id, [])) if m["thumb"]]
        out.append(species_dict(s, full) | {"thumb": pics[0]["thumb"] if pics else None, "areas": where.get(s.id, []),
                                            "media_count": len(media.get(s.id, [])) + len(rec_media.get(s.id, []))})
    return out


def contributors_for(db: Session, species_id: int) -> list[str]:
    ids = {r.contribution_id for r in db.query(BdrAudit.contribution_id)
           .filter(BdrAudit.entity == "species", BdrAudit.entity_id == species_id, BdrAudit.contribution_id.isnot(None))}
    ids |= {r.source_contribution_id for r in db.query(BdrRecord.source_contribution_id)
            .filter(BdrRecord.species_id == species_id, BdrRecord.source_contribution_id.isnot(None))}
    if not ids:
        return []
    cs = db.query(BdrContribution).filter(BdrContribution.id.in_(ids), BdrContribution.status == "approved").all()
    return sorted({credit(c) for c in cs if c.acknowledge and c.contributor_name})


# ------------------------------------------------------------------ the expert decision
def _parse_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise HTTPException(422, "Dates must look like 2026-12-12.")


def clean_species_fields(f: dict, creating: bool) -> dict:
    out = {k: v for k, v in f.items() if k in SPECIES_FIELDS}
    for k, v in list(out.items()):
        if isinstance(v, str):
            out[k] = v.strip() or None
    if creating:
        if not out.get("scientific_name"):
            raise HTTPException(422, "A new species needs a scientific name.")
        if out.get("taxon_group") not in GROUP_KEYS:
            raise HTTPException(422, "A new species needs a group.")
    if "taxon_group" in out and out["taxon_group"] not in GROUP_KEYS:
        raise HTTPException(422, "Unknown group.")
    if out.get("iucn_status") and out["iucn_status"] not in IUCN:
        raise HTTPException(422, "Unknown IUCN category.")
    if "origin" in out and (out["origin"] or "unknown") not in ORIGINS:
        raise HTTPException(422, "Unknown origin.")
    if "origin" in out:
        out["origin"] = out["origin"] or "unknown"
    for b in ("uses_restricted", "sensitive"):
        if b in out:
            out[b] = bool(out[b])
    return out


def clean_record_fields(f: dict) -> dict:
    out = {k: v for k, v in f.items() if k in RECORD_FIELDS}
    for k, v in list(out.items()):
        if isinstance(v, str):
            out[k] = v.strip() or None
    if "observed_on" in out:
        out["observed_on"] = _parse_date(out["observed_on"])
        if out["observed_on"] and out["observed_on"] > date.today():
            raise HTTPException(422, "The date cannot be in the future.")
    if "basis" in out:
        out["basis"] = out["basis"] or "observation"
        if out["basis"] not in BASIS:
            raise HTTPException(422, "Unknown basis of record.")
    if "abundance" in out:
        out["abundance"] = out["abundance"] or "unknown"
        if out["abundance"] not in ABUNDANCE:
            raise HTTPException(422, "Unknown abundance.")
    for k, lo, hi in (("lat", -90, 90), ("lon", -180, 180)):
        if out.get(k) is not None and not (lo <= float(out[k]) <= hi):
            raise HTTPException(422, "Latitude or longitude is out of range.")
    if ("lat" in out or "lon" in out) and ((out.get("lat") is None) != (out.get("lon") is None)):
        raise HTTPException(422, "Give both latitude and longitude, or neither.")
    return out


def duplicate_species(db: Session, name: str, exclude: int | None = None) -> BdrSpecies | None:
    q = db.query(BdrSpecies).filter(BdrSpecies.scientific_name.ilike(name.strip()), BdrSpecies.status == "active")
    if exclude:
        q = q.filter(BdrSpecies.id != exclude)
    return q.first()


def create_species(db: Session, fields: dict, p, source: str, c: BdrContribution | None, reason: str | None) -> BdrSpecies:
    f = clean_species_fields(fields, True)
    dup = duplicate_species(db, f["scientific_name"])
    if dup:
        raise HTTPException(409, f"{dup.scientific_name} is already in the register (entry {dup.id}). Link to it instead.")
    s = BdrSpecies(created_by=p.username, updated_by=p.username)
    s.uses_restricted, s.sensitive, s.origin = True, False, "unknown"
    apply_fields(s, f, SPECIES_FIELDS)
    db.add(s)
    db.flush()
    audit(db, "species", s.id, "create", {k: (None, v) for k, v in f.items()}, p, source, c, reason)
    return s


def update_species(db: Session, s: BdrSpecies, fields: dict, p, source: str, c: BdrContribution | None,
                   reason: str | None) -> dict:
    f = clean_species_fields(fields, False)
    if f.get("scientific_name") and duplicate_species(db, f["scientific_name"], exclude=s.id):
        raise HTTPException(409, "Another entry already has this scientific name.")
    ch = apply_fields(s, f, SPECIES_FIELDS)
    if ch:
        s.version += 1
        s.updated_at, s.updated_by = datetime.utcnow(), p.username
        audit(db, "species", s.id, "update", ch, p, source, c, reason)
    return ch


def create_record(db: Session, species: BdrSpecies, area: str, fields: dict, p, source: str,
                  c: BdrContribution | None, reason: str | None) -> BdrRecord:
    f = clean_record_fields(fields)
    r = BdrRecord(species_id=species.id, area_code=area, created_by=p.username, updated_by=p.username,
                  source_contribution_id=c.id if c else None)
    r.basis, r.abundance = "observation", "unknown"
    apply_fields(r, f, RECORD_FIELDS)
    if c and not r.collector_credit:
        r.collector_credit = credit(c)
    db.add(r)
    db.flush()
    audit(db, "record", r.id, "create", {"species_id": (None, species.id), "area_code": (None, area)} |
          {k: (None, getattr(r, k)) for k in RECORD_FIELDS if getattr(r, k) is not None}, p, source, c, reason)
    return r


def update_record(db: Session, r: BdrRecord, fields: dict, p, source: str, reason: str | None) -> dict:
    f = clean_record_fields(fields)
    ch = apply_fields(r, f, RECORD_FIELDS)
    if ch:
        r.version += 1
        r.updated_at, r.updated_by = datetime.utcnow(), p.username
        audit(db, "record", r.id, "update", ch, p, source, None, reason)
    return ch


def decide(db: Session, c: BdrContribution, p, action: str, *, note: str | None, internal_note: str | None,
           species_id: int | None, species: dict | None, record: dict | None, media: list[dict],
           duplicate_of: int | None) -> dict:
    """Apply an expert's decision. Only 'approve' changes the main register; every change is audited with the
    contribution as its source."""
    if c.status not in OPEN:
        raise HTTPException(409, "This contribution has already been decided.")
    now = datetime.utcnow()
    result: dict = {"species_id": None, "record_id": None, "media": []}
    if action == "needs_info":
        if not note:
            raise HTTPException(422, "Say what information is needed.")
        c.status = "needs_info"
        talk(c, "expert", note)
    elif action in ("reject", "duplicate"):
        if action == "duplicate":
            target = db.get(BdrSpecies, duplicate_of or 0)
            if target is None:
                raise HTTPException(422, "Choose the existing entry this duplicates.")
            c.result_species_id = target.id
        c.status = "rejected" if action == "reject" else "duplicate"
        for m in db.query(BdrMedia).filter_by(owner_type="contribution", owner_id=c.id, status="pending"):
            remove_media_files(m)
            m.status = "removed"
            audit(db, "media", m.id, "remove", {"status": ("pending", "removed")}, p, "contribution", c,
                  f"contribution {action}")
    elif action == "approve":
        s = None
        if species_id:
            s = db.get(BdrSpecies, species_id)
            if s is None or s.status != "active":
                raise HTTPException(422, "Unknown register entry.")
            if species:
                update_species(db, s, species, p, "contribution", c, note)
        elif species:
            s = create_species(db, species, p, "contribution", c, note)
        if c.kind in ("edit_species", "add_media") and s is None:
            raise HTTPException(422, "Choose the register entry this contribution is about.")
        if s is None:
            raise HTTPException(422, "Link the contribution to an existing entry or fill in the new species.")
        require_expert(db, p, s.taxon_group, c.area_code)
        r = None
        if c.kind in ("new_species", "new_record", "identify") and c.area_code and record is not None:
            r = create_record(db, s, c.area_code, record, p, "contribution", c, note)
        for m_in in media:
            m = db.get(BdrMedia, int(m_in.get("id") or 0))
            if m is None or m.owner_type != "contribution" or m.owner_id != c.id or m.status != "pending":
                continue
            if m_in.get("accept"):
                to_record = m_in.get("target") == "record" and r is not None
                before = (m.owner_type, m.owner_id)
                m.owner_type, m.owner_id = ("record", r.id) if to_record else ("species", s.id)
                m.status = "active"
                if m_in.get("caption") is not None:
                    m.caption = (m_in.get("caption") or "").strip()[:300] or None
                m.credit = m.credit or credit(c)
                audit(db, "media", m.id, "approve", {"owner": (f"{before[0]}:{before[1]}", f"{m.owner_type}:{m.owner_id}"),
                                                     "status": ("pending", "active")}, p, "contribution", c, note)
                result["media"].append(m.id)
            else:
                remove_media_files(m)
                m.status = "removed"
                audit(db, "media", m.id, "remove", {"status": ("pending", "removed")}, p, "contribution", c,
                      "not accepted by the expert")
        # any media the expert did not mention stay pending (visible only to experts) - none are lost
        c.status = "approved"
        c.result_species_id, c.result_record_id = s.id, r.id if r else None
        result |= {"species_id": s.id, "record_id": r.id if r else None}
    else:
        raise HTTPException(422, "Unknown action.")
    if action != "needs_info":
        c.decided_by, c.decided_at = p.username, now
        if note:
            talk(c, "expert", note)
    c.decision_note = note or c.decision_note
    if internal_note:
        c.internal_note = internal_note[:1000]
    if not c.assigned_to:
        c.assigned_to = p.username
    audit(db, "contribution", c.id, action if action != "needs_info" else "ask", {"status": ("open", c.status)}, p,
          "contribution", c, note)
    db.commit()
    return result | {"status": c.status}


def contribution_dict(db: Session, c: BdrContribution, full: bool) -> dict:
    d = {"id": c.id, "kind": c.kind, "area_code": c.area_code, "taxon_group": c.taxon_group, "species_id": c.species_id,
         "payload": json.loads(c.payload or "{}"), "credit": credit(c), "contributor_kind": c.contributor_kind,
         "submitted_at": c.submitted_at.isoformat(timespec="seconds"), "status": c.status,
         "decision_note": c.decision_note, "conversation": json.loads(c.conversation or "[]"),
         "decided_at": c.decided_at.isoformat(timespec="seconds") if c.decided_at else None,
         "verified_by": expert_title(db, c.decided_by) if c.status == "approved" else None,
         "result_species_id": c.result_species_id, "result_record_id": c.result_record_id}
    statuses = ("pending", "active", "removed") if full else ("pending", "active")
    d["media"] = [media_dict(m) for m in db.query(BdrMedia).filter(BdrMedia.contribution_id == c.id,
                                                                    BdrMedia.status.in_(statuses)).order_by(BdrMedia.id)]
    if full:
        d |= {"contributor_name": c.contributor_name, "affiliation": c.affiliation, "contact_email": c.contact_email,
              "acknowledge": c.acknowledge, "username": c.username, "user_role": c.user_role,
              "assigned_to": c.assigned_to, "decided_by": c.decided_by, "internal_note": c.internal_note}
    return d


# ------------------------------------------------------------------ Darwin Core
DWC_BASIS = {"observation": "HumanObservation", "photo": "HumanObservation", "survey": "HumanObservation",
             "specimen": "PreservedSpecimen", "literature": "MaterialCitation"}
DWC_COLS = ["occurrenceID", "basisOfRecord", "scientificName", "scientificNameAuthorship", "vernacularName", "family",
            "eventDate", "countryCode", "locality", "decimalLatitude", "decimalLongitude", "coordinateUncertaintyInMeters",
            "habitat", "recordedBy", "identifiedBy", "catalogNumber", "institutionCode", "associatedReferences",
            "occurrenceRemarks", "informationWithheld", "license"]


def dwc_csv(db: Session) -> str:
    dep = P.deployment_id() or "observatory"
    country = P.get("deployment.country", "")
    licence = settings().get("data_licence", "CC-BY-4.0")
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=DWC_COLS)
    w.writeheader()
    rows = (db.query(BdrRecord, BdrSpecies).join(BdrSpecies, BdrSpecies.id == BdrRecord.species_id)
            .filter(BdrRecord.status == "active", BdrSpecies.status == "active").order_by(BdrRecord.id))
    for r, s in rows:
        hide = s.sensitive
        w.writerow({"occurrenceID": f"urn:{dep}:bdr:record:{r.id}", "basisOfRecord": DWC_BASIS.get(r.basis, "HumanObservation"),
                    "scientificName": s.scientific_name, "scientificNameAuthorship": s.authority or "",
                    "vernacularName": s.common_name_en or "", "family": s.family or "",
                    "eventDate": r.observed_on.isoformat() if r.observed_on else "", "countryCode": country,
                    "locality": r.area_code if hide else (r.locality or r.area_code),
                    "decimalLatitude": "" if hide or r.lat is None else round(r.lat, 3),
                    "decimalLongitude": "" if hide or r.lon is None else round(r.lon, 3),
                    "coordinateUncertaintyInMeters": "" if hide or r.lat is None else 150,
                    "habitat": r.habitat or "", "recordedBy": r.collector_credit or "", "identifiedBy": r.determined_by or "",
                    "catalogNumber": r.accession_no or "", "institutionCode": r.repository or "",
                    "associatedReferences": r.reference or "", "occurrenceRemarks": r.notes or "",
                    "informationWithheld": "Coordinates withheld: sensitive species" if hide else "", "license": licence})
    return out.getvalue()
