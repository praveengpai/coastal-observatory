"""Optional WhatsApp number per household (side table; household_pii itself is not changed).

`household_contact(hh_id, whatsapp, whatsapp_consent, updated_at)`. A number is stored only with the household's
consent (giving the number for the one-time code is that consent; the forms and the CSV import record it as true).
Only the PII roles can set or read it through the staff endpoint. The public OTP flow reads it server-side only.
"""
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base, get_db
from .security import PII_ROLES, Principal, require

router = APIRouter(prefix="/api", tags=["contacts"])


class HouseholdContact(Base):
    __tablename__ = "household_contact"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    whatsapp: Mapped[str | None] = mapped_column(String(15))
    whatsapp_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def norm_mobile(value: str | None) -> str | None:
    """Last 10 digits of an Indian mobile number (6-9 first digit), or None."""
    d = re.sub(r"\D", "", value or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return d if re.fullmatch(r"[6-9][0-9]{9}", d) else None


def save_whatsapp(db: Session, hh_id: str, whatsapp: str | None, consent: bool = True) -> bool:
    """Store (or clear, when `whatsapp` is empty and consent is False) the household's WhatsApp number.
    Returns False when the number is not a valid 10-digit mobile. Does not commit."""
    if not whatsapp and consent:
        return False
    num = norm_mobile(whatsapp)
    if whatsapp and not num:
        return False
    row = db.get(HouseholdContact, hh_id) or HouseholdContact(hh_id=hh_id)
    row.whatsapp, row.whatsapp_consent, row.updated_at = num, bool(consent and num), datetime.utcnow()
    db.merge(row)
    return True


def save_whatsapp_choice(db: Session, hh_id: str, choice: str | None, whatsapp: str | None, phone: str | None) -> None:
    """From the XLSForms: wa_opt = same (use `phone`) | other (use `whatsapp`) | none (clear)."""
    choice = (choice or "").strip().lower()
    if choice == "same":
        save_whatsapp(db, hh_id, phone, True)
    elif choice == "other":
        save_whatsapp(db, hh_id, whatsapp, True)
    elif choice == "none":
        save_whatsapp(db, hh_id, None, False)


def household_whatsapp(db: Session, hh_id: str) -> str | None:
    """Normalised WhatsApp number when the household consented, else None."""
    row = db.get(HouseholdContact, hh_id)
    return norm_mobile(row.whatsapp) if row and row.whatsapp_consent else None


class WhatsAppBody(BaseModel):
    whatsapp: str | None = Field(default=None, max_length=15)   # empty clears it
    consent: bool = True


@router.get("/households/{hh_id}/whatsapp")
def get_whatsapp(hh_id: str, p: Principal = Depends(require(*PII_ROLES)), db: Session = Depends(get_db)):
    row = db.get(HouseholdContact, hh_id)
    return {"hh_id": hh_id, "whatsapp": row.whatsapp if row else None,
            "whatsapp_consent": bool(row and row.whatsapp_consent)}


@router.put("/households/{hh_id}/whatsapp")
def put_whatsapp(hh_id: str, body: WhatsAppBody, p: Principal = Depends(require(*PII_ROLES)),
                 db: Session = Depends(get_db)):
    """Staff set, change or clear a household's WhatsApp number (the staff activate body is in households.py,
    which this module does not edit, so this is the separate endpoint)."""
    from .models import Household
    if not db.get(Household, hh_id):
        raise HTTPException(404, "Unknown household.")
    if not body.whatsapp:
        save_whatsapp(db, hh_id, None, False)
    elif not save_whatsapp(db, hh_id, body.whatsapp, body.consent):
        raise HTTPException(422, "WhatsApp must be a 10-digit Indian mobile number.")
    db.commit()
    return {"ok": True}
