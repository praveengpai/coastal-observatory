"""Reference language → field language machine translation (optional).

The pair comes from the deployment profile (languages.reference → languages.field; kerala-coastal: English →
Malayalam) and the provider from languages.translation.provider: "sarvam" (Indian languages, OBS_SARVAM_API_KEY)
or "none". to_malayalam() keeps its name for existing callers; it translates into the profile's field language.

Used only for message text written by the team (advisories). Never send names, phone numbers
or other personal data here. Results are cached so the same text is translated once.
Malayalam output is a machine-assisted translation for accessibility; English stays the reference.
"""
import hashlib
import os

import requests
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base

SARVAM_URL = "https://api.sarvam.ai/translate"
MODEL = os.environ.get("OBS_SARVAM_MODEL", "sarvam-translate:v1")
MAX_CHARS = 2000 if MODEL.startswith("sarvam-translate") else 1000
from . import profile as _P  # noqa: E402
PROVIDER = _P.get("languages.translation.provider", "none")
SOURCE_CODE = _P.get("languages.translation.source_code", "en-IN")
TARGET_CODE = _P.get("languages.translation.target_code", "ml-IN")
_DISC = _P.get("languages.translation.disclaimer") or {}
DISCLAIMER_EN = _DISC.get(_P.reference_lang()) or "Translated text is machine-assisted. English is the reference."
DISCLAIMER_ML = _DISC.get(_P.field_lang() or "", "")      # in the field language (historic name)


class Translation(Base):
    __tablename__ = "translation"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(40))


def enabled() -> bool:
    if not _P.field_lang() or PROVIDER == "none":
        return False
    if PROVIDER == "sarvam":
        return bool(os.environ.get("OBS_SARVAM_API_KEY"))
    return False


def _chunks(text: str):
    """Split on sentence ends so each request stays under the model's limit."""
    out, cur = [], ""
    for part in text.replace("\n", " \n").split(". "):
        piece = part if part.endswith((".", "\n")) else part + ". "
        if len(cur) + len(piece) > MAX_CHARS and cur:
            out.append(cur.strip())
            cur = ""
        cur += piece
    if cur.strip():
        out.append(cur.strip().removesuffix(". ").rstrip())
    return out


def to_malayalam(db: Session, text: str) -> str | None:
    """Text in the profile's field language, or None when translation is off, unconfigured or fails."""
    text = (text or "").strip()
    if not text or not enabled():
        return None
    key = hashlib.sha256((f"{MODEL}|{text}" if TARGET_CODE == "ml-IN" else f"{MODEL}|{TARGET_CODE}|{text}").encode()).hexdigest()
    hit = db.get(Translation, key)
    if hit:
        return hit.target
    parts = []
    for chunk in _chunks(text):
        try:
            r = requests.post(SARVAM_URL, timeout=30,
                              headers={"api-subscription-key": os.environ["OBS_SARVAM_API_KEY"],
                                       "Content-Type": "application/json"},
                              json={"input": chunk, "source_language_code": SOURCE_CODE,
                                    "target_language_code": TARGET_CODE, "model": MODEL, "mode": "formal"})
            r.raise_for_status()
            parts.append(r.json()["translated_text"])
        except (requests.RequestException, KeyError, ValueError):
            return None
    result = " ".join(parts)
    db.merge(Translation(key=key, source=text, target=result, model=MODEL))
    db.commit()
    return result
