"""Photo of the house, so that anyone visiting later can recognise it.

Taken from the registration flow (after saving the questionnaire) or from the staff household page at any visit.
The latest photo is shown on the staff household page; older ones are kept as a short history.

    POST   /api/hh/{code}/photos                 {photo_b64, client_id, taken_at?}  (field roles; idempotent by client_id)
    GET    /api/hh/{code}/photos                 list (newest first) with who took each and when
    GET    /api/hh/{code}/photos/{id}            the image (JPEG)
    DELETE /api/hh/{code}/photos/{id}            remove a wrong photo (the person who took it, or admin / coordinator)

Privacy: staff only (field roles and managers who can open the house); never on the public household page or in
exports. Every image is re-encoded on the server: turned upright, at most 1280 px, JPEG, all metadata (EXIF, GPS,
phone model) removed. A removed photo's file is deleted; the record of who removed it and why stays.
"""
from __future__ import annotations

import base64
import io
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import config
from .db import Base, get_db
from .security import Principal, require

router = APIRouter(tags=["house-photo"])

FIELD = ("admin", "coordinator", "asha", "doctor", "jphn", "mo", "surveyor")      # = households.FIELD
MANAGERS = ("admin", "coordinator")
RAW_MAX = 8_000_000          # what a phone may send (the page shrinks it first; this is a safety limit)
MAX_SIDE = 1280
KEEP = 20                    # photos listed per house


class HousePhoto(Base):
    __tablename__ = "house_photo"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(24), index=True)
    client_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    path: Mapped[str | None] = mapped_column(String(400), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)       # phone clock (as reported)
    taken_by: Mapped[str] = mapped_column(String(60))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    status: Mapped[str] = mapped_column(String(10), default="active")               # active | removed
    removed_by: Mapped[str | None] = mapped_column(String(60), nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    removed_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class PhotoIn(BaseModel):
    photo_b64: str = Field(max_length=11_000_000)
    client_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    taken_at: str | None = Field(None, max_length=40)


class RemoveIn(BaseModel):
    reason: str | None = Field(None, max_length=200)


def _house(db: Session, code: str, p: Principal):
    from .households import find_or_issue, resolve_code
    from .onboarding_scope import require_field_access
    c, kind = resolve_code(code)
    if kind == "invalid":
        raise HTTPException(422, "Not a valid household code (check the digits).")
    hh = find_or_issue(db, c, kind)
    if not hh:
        raise HTTPException(404, "Unknown household.")
    require_field_access(db, p, hh)
    return hh


def _clean_image(raw: bytes) -> tuple[bytes, int, int]:
    """Upright, at most MAX_SIDE px, JPEG, no metadata. 415 for anything that is not a photo."""
    from PIL import Image, ImageOps
    from .households import image_kind
    if not image_kind(raw):
        raise HTTPException(415, "The photo must be a JPEG, PNG or WebP image.")
    try:
        Image.MAX_IMAGE_PIXELS = 50_000_000          # refuse decompression bombs
        img = Image.open(io.BytesIO(raw))
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=80, optimize=True)        # no exif= argument: metadata is dropped
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(415, "Could not read the photo. Take it again.")
    return out.getvalue(), img.width, img.height


def _parse_time(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.replace(tzinfo=None) if d.tzinfo is None else datetime.utcfromtimestamp(d.timestamp())


def _row(r: HousePhoto, code: str) -> dict:
    return {"id": r.id, "taken_at": (r.taken_at or r.uploaded_at).isoformat(), "uploaded_at": r.uploaded_at.isoformat(),
            "taken_by": r.taken_by, "width": r.width, "height": r.height,
            "url": f"/api/hh/{code}/photos/{r.id}"}


def _who(db: Session, rows: list[dict]) -> list[dict]:
    from .models import User
    names = {}
    for r in rows:
        u = r["taken_by"]
        if u not in names:
            x = db.get(User, u)
            names[u] = (x.full_name if x else None) or u
        r["taken_by_name"] = names[u]
    return rows


@router.post("/api/hh/{code}/photos")
def add_photo(code: str, body: PhotoIn, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _house(db, code, p)
    old = db.query(HousePhoto).filter_by(client_id=body.client_id).first()
    if old is not None:                               # the phone sent it again (network dropped after saving)
        if old.hh_id != hh.hh_id:
            raise HTTPException(409, "This photo id was already used for another house.")
        return {"ok": True, "duplicate": True, "photo": _who(db, [_row(old, hh.hh_id)])[0]}
    b64 = body.photo_b64
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:
        raise HTTPException(422, "photo_b64 is not base64.")
    if len(raw) > RAW_MAX:
        raise HTTPException(413, "Photo too large.")
    jpeg, w, h = _clean_image(raw)
    if not re.fullmatch(r"[A-Z0-9]{6,24}", hh.hh_id):
        raise HTTPException(422, "Bad household code.")
    folder = (Path(config.UPLOAD_DIR) / "houses" / hh.hh_id).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    path = (folder / f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}.jpg").resolve()
    if path.parent != folder:
        raise HTTPException(422, "Bad file name.")
    path.write_bytes(jpeg)
    row = HousePhoto(hh_id=hh.hh_id, client_id=body.client_id, path=str(path), width=w, height=h,
                     size_bytes=len(jpeg), taken_at=_parse_time(body.taken_at), taken_by=p.username,
                     uploaded_at=datetime.utcnow(), status="active")
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        old = db.query(HousePhoto).filter_by(client_id=body.client_id).first()
        if old is not None and old.hh_id == hh.hh_id:
            return {"ok": True, "duplicate": True, "photo": _who(db, [_row(old, hh.hh_id)])[0]}
        raise
    return {"ok": True, "duplicate": False, "photo": _who(db, [_row(row, hh.hh_id)])[0]}


@router.get("/api/hh/{code}/photos")
def list_photos(code: str, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _house(db, code, p)
    rows = (db.query(HousePhoto).filter_by(hh_id=hh.hh_id, status="active")
            .order_by(HousePhoto.uploaded_at.desc(), HousePhoto.id.desc()).limit(KEEP).all())
    return {"code": hh.hh_id, "photos": _who(db, [_row(r, hh.hh_id) for r in rows]),
            "can_remove_all": p.role in MANAGERS, "me": p.username}


@router.get("/api/hh/{code}/photos/{photo_id}")
def get_photo(code: str, photo_id: int, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _house(db, code, p)
    r = db.get(HousePhoto, photo_id)
    if r is None or r.hh_id != hh.hh_id or r.status != "active" or not r.path:
        raise HTTPException(404, "No such photo.")
    f = Path(r.path)
    if not f.is_file():
        raise HTTPException(404, "The photo file is missing.")
    return Response(f.read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.delete("/api/hh/{code}/photos/{photo_id}")
def remove_photo(code: str, photo_id: int, body: RemoveIn | None = None, p: Principal = Depends(require(*FIELD)),
                 db: Session = Depends(get_db)):
    hh = _house(db, code, p)
    r = db.get(HousePhoto, photo_id)
    if r is None or r.hh_id != hh.hh_id or r.status != "active":
        raise HTTPException(404, "No such photo.")
    if p.role not in MANAGERS and r.taken_by != p.username:
        raise HTTPException(403, "Only the person who took this photo, or a coordinator, can remove it.")
    if r.path:
        Path(r.path).unlink(missing_ok=True)
    r.status, r.removed_by, r.removed_at = "removed", p.username, datetime.utcnow()
    r.removed_reason = (body.reason if body else None) or None
    r.path = None
    db.commit()
    return {"ok": True}
