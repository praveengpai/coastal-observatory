"""Household passcode: a way into the household's own page that does not wait for WhatsApp or SMS.

`household_passcode(hh_id, code_hash, created_at, created_by, last_used_at, failed_count, locked_until)`.

* 8 characters from an alphabet without 0/O/1/I/L, printed in two groups of four (K7QM-3XTP).
* Only a PBKDF2 hash (the same scheme as staff passwords, bound to the household code) is stored. The plain code is
  returned once, by the staff issue/reset endpoint or printed on a card or water report, and exists nowhere else.
* Public sign-in returns the same household token as the OTP flow (scope household:{code}). Every failure answers
  the same neutral 400; 5 wrong tries lock the passcode for 15 minutes; the public rate limiter applies as well.
* Staff (admin, coordinator, doctor, asha; an ASHA only inside her wards) issue or reset one passcode, or a batch.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import ids, otp, passcode_cards, public, security
from .db import Base, get_db
from .models import GeoWard, Household
from .onboarding_scope import hh_in_scope, require_ward, ward_scope
from .security import Principal, require

router = APIRouter(tags=["passcode"])

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # no 0 O 1 I L
LENGTH = 8
MAX_FAILED = 5
LOCK_MINUTES = 15
ISSUERS = ("admin", "coordinator", "doctor", "asha")
BATCH_MAX = 200                                   # each code costs one slow hash
NEUTRAL = "That passcode is not correct, or there were too many wrong tries. Wait 15 minutes or ask your ASHA."
NEUTRAL_ML = "പാസ്കോഡ് തെറ്റാണ്, അല്ലെങ്കിൽ ഒരുപാട് തെറ്റായ ശ്രമങ്ങൾ നടന്നു. 15 മിനിറ്റ് കാത്തിരിക്കുക അല്ലെങ്കിൽ ആശാ പ്രവർത്തകയോട് ചോദിക്കുക."


class HouseholdPasscode(Base):
    __tablename__ = "household_passcode"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str | None] = mapped_column(String(60))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)


# ------------------------------------------------------------------ the code and its hash

def generate() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))


def pretty(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def normalise(raw: str | None) -> str:
    """Tolerant of case, spaces, hyphens and other separators; '' when it cannot be a passcode."""
    c = re.sub(r"[^A-Z0-9]", "", (raw or "").upper())
    return c if len(c) == LENGTH and all(ch in ALPHABET for ch in c) else ""


def _digest(hh_id: str, code: str, salt: bytes, iters: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", f"{hh_id}:{code}".encode(), salt, iters)


def hash_code(hh_id: str, code: str) -> str:
    salt, iters = os.urandom(16), security.ITERATIONS
    return (f"pbkdf2_sha256${iters}${base64.b64encode(salt).decode()}$"
            f"{base64.b64encode(_digest(hh_id, code, salt, iters)).decode()}")


def _verify_hash(hh_id: str, code: str, stored: str) -> bool:
    try:
        _, iters, salt, digest = stored.split("$")
        return hmac.compare_digest(_digest(hh_id, code, base64.b64decode(salt), int(iters)), base64.b64decode(digest))
    except Exception:
        return False


_DUMMY = None


def _burn():
    """Spend the same time as a real check, so an unknown or locked household cannot be told apart by speed."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_code("-", "AAAAAAAA")
    _verify_hash("-", "AAAAAAAA", _DUMMY)


def _ensure_table(db: Session):
    HouseholdPasscode.__table__.create(bind=db.get_bind(), checkfirst=True)


# ------------------------------------------------------------------ issue, check

def issue_passcode(db: Session, hh_id: str, by: str | None) -> str:
    """New passcode for the household (replacing any old one). Returns the plain 8 characters once. No commit."""
    code = generate()
    row = db.get(HouseholdPasscode, hh_id)
    if row is None:
        row = HouseholdPasscode(hh_id=hh_id)
        db.add(row)
    row.code_hash, row.created_at, row.created_by = hash_code(hh_id, code), datetime.utcnow(), by
    row.last_used_at, row.failed_count, row.locked_until = None, 0, None
    db.flush()
    return code


def check_passcode(db: Session, hh_id: str, raw: str) -> bool:
    now = datetime.utcnow()
    row = db.get(HouseholdPasscode, hh_id)
    if row is None or (row.locked_until and row.locked_until > now):
        _burn()
        return False
    code = normalise(raw)
    ok = bool(code) and _verify_hash(hh_id, code, row.code_hash)
    if not code:
        _burn()
    if ok:
        row.failed_count, row.locked_until, row.last_used_at = 0, None, now
    else:
        row.failed_count = (row.failed_count or 0) + 1
        if row.failed_count >= MAX_FAILED:
            row.failed_count, row.locked_until = 0, now + timedelta(minutes=LOCK_MINUTES)
    db.commit()
    return ok


def has_passcode(db: Session, hh_id: str) -> bool:
    return db.get(HouseholdPasscode, hh_id) is not None


def ensure_passcodes(db: Session, hh_ids, by: str | None, reset: bool = False) -> tuple[dict, list]:
    """Issue passcodes for households that have none (all of them when reset). Commits.
    Returns ({hh_id: plain 8 chars}, [hh_ids that already had one and were left alone])."""
    _ensure_table(db)
    issued, kept = {}, []
    for hid in dict.fromkeys(hh_ids):
        if has_passcode(db, hid) and not reset:
            kept.append(hid)
        else:
            issued[hid] = issue_passcode(db, hid, by)
    db.commit()
    return issued, kept


def card_item(hh_id: str, plain: str) -> dict:
    return {"hh_id": hh_id, "display": ids.display_household(hh_id) if ids.household_kind(hh_id) == "kl" else hh_id,
            "passcode": pretty(plain)}


def households_in_ward(db: Session, ward_id: int | None = None, ward_no: int | None = None) -> list[str]:
    """Household codes of one ward: by geo_ward id, or by ward number (every ward with that number, plus codes
    whose own ward part matches)."""
    wids = set()
    if ward_id is not None:
        wids.add(ward_id)
    if ward_no is not None:
        wids |= {w.id for w in db.query(GeoWard) if str(w.ward_no).isdigit() and int(w.ward_no) == int(ward_no)}
    out = []
    for h in db.query(Household).order_by(Household.hh_id):
        if h.status in ("merged", "inactive"):
            continue
        parsed = ids.parse_household(h.hh_id) if ids.household_kind(h.hh_id) == "kl" else None
        by_code = ward_no is not None and parsed and int(parsed["ward"]) == int(ward_no)
        if (h.current_ward_id or h.issued_ward_id) in wids or by_code:
            out.append(h.hh_id)
    return out


# ------------------------------------------------------------------ public sign-in

class PasscodeBody(BaseModel):
    passcode: str = Field(min_length=1, max_length=40)
    phone: str | None = Field(default=None, max_length=20)    # optional: when given it must be the home's number


def phone_matches(db: Session, hh_id: str, raw: str) -> bool:
    """The phone (or WhatsApp number) held for this home, compared on the last 10 digits."""
    from .ext_contacts import HouseholdContact, norm_mobile
    from .models import HouseholdPII
    want = norm_mobile(raw)
    if not want:
        return False
    pii, wa = db.get(HouseholdPII, hh_id), db.get(HouseholdContact, hh_id)
    held = {norm_mobile(pii.phone) if pii else None, norm_mobile(wa.whatsapp) if wa else None}
    return want in held


@router.post("/api/public/h/{code}/passcode", dependencies=[Depends(public._scrub)])
def passcode_login(code: str, body: PasscodeBody, request: Request, _l=Depends(public.limited("verify")),
                   db: Session = Depends(get_db)):
    c = public.public_code(code, request)
    if body.phone is not None and body.phone.strip() and not phone_matches(db, c, body.phone):
        check_passcode(db, c, "")            # counts as a wrong try and spends the same time
        raise HTTPException(400, NEUTRAL)
    if not check_passcode(db, c, body.passcode):
        raise HTTPException(400, NEUTRAL)
    return otp.make_household_token(c, body.phone or "")


# ------------------------------------------------------------------ staff

def _household(db: Session, code: str, p: Principal) -> Household:
    from .households import find_or_issue, resolve_code
    c, kind = resolve_code(code)
    hh = find_or_issue(db, c, kind) if kind != "invalid" else None
    if not hh:
        raise HTTPException(404, "Unknown household.")
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    return hh


@router.get("/api/hh/{code}/passcode")
def passcode_status(code: str, p: Principal = Depends(require(*ISSUERS)), db: Session = Depends(get_db)):
    hh = _household(db, code, p)
    row = db.get(HouseholdPasscode, hh.hh_id)
    now = datetime.utcnow()
    return {"exists": row is not None,
            "created_at": row.created_at.isoformat() if row else None, "created_by": row.created_by if row else None,
            "last_used_at": row.last_used_at.isoformat() if row and row.last_used_at else None,
            "locked": bool(row and row.locked_until and row.locked_until > now)}


@router.post("/api/hh/{code}/passcode")
def passcode_issue(code: str, response: Response, p: Principal = Depends(require(*ISSUERS)),
                   db: Session = Depends(get_db)):
    """Issue, or reset, the household's passcode. The plain code is in this response only."""
    hh = _household(db, code, p)
    existed = has_passcode(db, hh.hh_id)
    plain = issue_passcode(db, hh.hh_id, p.username)
    db.commit()
    item = card_item(hh.hh_id, plain)
    response.headers["Cache-Control"] = "no-store"
    return {"hh_id": hh.hh_id, "display": item["display"], "passcode": item["passcode"], "reset": existed,
            "url": passcode_cards.page_url(hh.hh_id), "card_html": passcode_cards.sheet_html([item])}


class BatchBody(BaseModel):
    codes: list[str] | None = Field(default=None, max_length=1000)
    ward_id: int | None = None               # geo_ward.id
    ward_no: int | None = Field(default=None, ge=1, le=99)
    reset: bool = False                      # also replace passcodes that already exist
    print: bool = False                      # include the A4 sheet of cards as HTML


@router.post("/api/passcodes/batch")
def passcode_batch(body: BatchBody, response: Response, p: Principal = Depends(require(*ISSUERS)),
                   db: Session = Depends(get_db)):
    """Issue passcodes for a list of households, or a ward. Households that already have one are skipped unless
    reset is true. An ASHA's households outside her wards are skipped."""
    if body.codes is None and body.ward_id is None and body.ward_no is None:
        raise HTTPException(422, "Give a list of codes, a ward_id or a ward_no.")
    scope = ward_scope(db, p)
    targets, skipped = [], []
    if body.codes is not None:
        from .households import find_or_issue, resolve_code
        for raw in body.codes:
            c, kind = resolve_code(raw)
            hh = find_or_issue(db, c, kind) if kind != "invalid" else None
            if not hh:
                skipped.append({"code": raw[:30], "reason": "unknown"})
            elif (hh.site_code and not p.can_see_site(hh.site_code)) or not hh_in_scope(hh, scope):
                skipped.append({"hh_id": hh.hh_id, "reason": "out_of_scope"})
            else:
                targets.append(hh.hh_id)
    if body.ward_id is not None or body.ward_no is not None:
        for hid in households_in_ward(db, body.ward_id, body.ward_no):
            hh = db.get(Household, hid)
            if (hh.site_code and not p.can_see_site(hh.site_code)) or not hh_in_scope(hh, scope):
                continue
            targets.append(hid)
    targets = list(dict.fromkeys(targets))
    if len(targets) > BATCH_MAX:
        raise HTTPException(422, f"At most {BATCH_MAX} households per request ({len(targets)} selected).")
    issued, kept = ensure_passcodes(db, targets, p.username, body.reset)
    items = [card_item(h, plain) for h, plain in issued.items()]
    skipped += [{"hh_id": h, "reason": "has_passcode"} for h in kept]
    response.headers["Cache-Control"] = "no-store"
    out = {"issued": items, "skipped": skipped}
    if body.print and items:
        out["sheet_html"] = passcode_cards.sheet_html(items)
    return out
