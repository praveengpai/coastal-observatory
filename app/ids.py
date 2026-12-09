"""Identifier formats for the household-QR module (single source of truth).

Household code (permanent, never re-issued, never re-coded when ward boundaries change):
    KL + district(2) + LSGI(3) + ward(3) + house(4) + Verhoeff check digit(1)
    compact: KL0704501202344      display: KL-07-045-012-0234-4
Bottle code (water-sample bottle barcode, printed in pairs: bottle + household slip):
    W + year(2) + serial(6) + Verhoeff check digit(1)
    compact: W260001235           display: W26-000123-5
Legacy IDs (CVB-014 households, WS-000123 samples, OBS-P-000123 persons) remain valid.

The check digit is computed over the digits only (the KL / W prefix is excluded).
"""
import re

from . import profile as _profile

PREFIX = _profile.household_prefix()   # "KL" for kerala-coastal; 2 capital letters from the deployment profile

_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_digit(digits: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


def verhoeff_ok(digits_with_check: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits_with_check)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


_CLEAN = re.compile(r"[\s\-_/.]")
HH_RE = re.compile(rf"^{PREFIX}(\d{{2}})(\d{{3}})(\d{{3}})(\d{{4}})(\d)$")
# Free-text finder for the same code (PII scrubbers, imports): hyphens/spaces allowed between the parts
HH_IN_TEXT = re.compile(rf"{PREFIX}[\s\-]?\d{{2}}[\s\-]?\d{{3}}[\s\-]?\d{{3}}[\s\-]?\d{{4}}[\s\-]?\d", re.I)
BOTTLE_RE = re.compile(r"^W(\d{2})(\d{6})(\d)$")
LEGACY_HH_RE = re.compile(r"^[A-Z]{2,5}-\d{3,4}$")
LEGACY_SAMPLE_RE = re.compile(r"^WS-\d{6}$")


def normalise(code: str) -> str:
    """Upper-case, strip spaces/hyphens. Also accepts a full URL ending in /h/<code>."""
    code = (code or "").strip()
    if "/h/" in code:
        code = code.rsplit("/h/", 1)[1].split("?")[0]
    return _CLEAN.sub("", code).upper()


def make_household(district: int, lsgi: int, ward: int, house: int) -> str:
    if not (1 <= district <= 99 and 1 <= lsgi <= 999 and 1 <= ward <= 999 and 1 <= house <= 9999):
        raise ValueError("district 1-99, lsgi 1-999, ward 1-999, house 1-9999")
    body = f"{district:02d}{lsgi:03d}{ward:03d}{house:04d}"
    return f"{PREFIX}{body}{verhoeff_digit(body)}"


def parse_household(code: str) -> dict | None:
    """Returns {district, lsgi, ward, house} for a valid KL code, else None (bad format or check digit)."""
    c = normalise(code)
    m = HH_RE.match(c)
    if not m or not verhoeff_ok(c[2:]):
        return None
    d, l, w, h, _ = m.groups()
    return {"district": d, "lsgi": l, "ward": w, "house": h, "code": c}


def display_household(code: str) -> str:
    c = normalise(code)
    m = HH_RE.match(c)
    return "-".join((PREFIX,) + m.groups()) if m else c


def make_bottle(year2: int, serial: int) -> str:
    if not (0 <= year2 <= 99 and 1 <= serial <= 999999):
        raise ValueError("year 0-99, serial 1-999999")
    body = f"{year2:02d}{serial:06d}"
    return f"W{body}{verhoeff_digit(body)}"


def parse_bottle(code: str) -> dict | None:
    c = normalise(code)
    m = BOTTLE_RE.match(c)
    if not m or not verhoeff_ok(c[1:]):
        return None
    y, s, _ = m.groups()
    return {"year": y, "serial": s, "code": c}


def display_bottle(code: str) -> str:
    c = normalise(code)
    m = BOTTLE_RE.match(c)
    return f"W{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else c


def household_kind(code: str) -> str:
    """'kl' | 'legacy' | 'invalid'"""
    raw = (code or "").strip().upper()
    if parse_household(raw):
        return "kl"
    if LEGACY_HH_RE.match(raw):
        return "legacy"
    return "invalid"


def bottle_kind(code: str) -> str:
    """'w' | 'legacy' | 'invalid'"""
    raw = (code or "").strip().upper()
    if parse_bottle(raw):
        return "w"
    if LEGACY_SAMPLE_RE.match(raw):
        return "legacy"
    return "invalid"
