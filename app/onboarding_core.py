"""Onboarding logic shared by the API (app/ext_onboarding.py), the seed tool and the tests.

LSGI number convention (docs/WAVE2_BRIEF.md): from the Kerala LSGD code,
    grama panchayat  G07036 -> district 07, LSGI 036          (serial 1-799)
    municipality     M07005 -> district 07, LSGI 800 + 5 = 805 (serial 1-99)
    corporation      C07001 -> district 07, LSGI 900 + 1 = 901 (serial 1-99)
so panchayat, municipality and corporation numbers never collide inside a district.
"""
import re
import secrets
from datetime import date

from sqlalchemy.orm import Session

from .models import GeoDistrict, GeoLsgi, GeoWard, Site
from .onboarding_models import CUSTOM_TYPES, CustomField, CustomValue, OnbLsgi

LSGD_RE = re.compile(r"^([GMC])(\d{2})(\d{3})$")
LSGI_TYPE = {"G": "gp", "M": "municipality", "C": "corporation"}


class OnboardingError(ValueError):
    """A problem the user can fix; status is the HTTP status the API should answer with."""
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ LSGD codes

def normalise_lsgd(code: str) -> str:
    return re.sub(r"[\s\-_/.]", "", code or "").upper()


def lsgd_to_lsgi(code: str) -> dict:
    """{'lsgd_code', 'district', 'lsgi_no', 'lsgi_type', 'serial'} for a Kerala LSGD code, or OnboardingError."""
    c = normalise_lsgd(code)
    m = LSGD_RE.match(c)
    if not m:
        raise OnboardingError("LSGD code must look like G07036 (G panchayat, M municipality, C corporation; "
                              "2-digit district; 3-digit serial).")
    kind, district, serial = m.group(1), m.group(2), int(m.group(3))
    if not 1 <= int(district) <= 14:
        raise OnboardingError("District in the LSGD code must be 01-14.")
    if serial < 1:
        raise OnboardingError("The LSGD serial must be 001 or more.")
    if kind == "G":
        if serial >= 800:
            raise OnboardingError("Panchayat serials 800-999 would collide with the municipality (800+) and "
                                  "corporation (900+) LSGI numbers.")
        no = serial
    else:
        if serial > 99:
            raise OnboardingError(f"{'Municipality' if kind == 'M' else 'Corporation'} serials above 099 do not fit "
                                  f"the {'800' if kind == 'M' else '900'} + serial convention.")
        no = (800 if kind == "M" else 900) + serial
    return {"lsgd_code": c, "district": district, "lsgi_no": f"{no:03d}", "lsgi_type": LSGI_TYPE[kind],
            "serial": serial}


def lsgd_code_of(db: Session, lsgi_id: int) -> str | None:
    row = db.get(OnbLsgi, lsgi_id)
    return row.lsgd_code if row else None


def add_lsgi(db: Session, lsgd_code: str, name_en: str, name_ml: str | None = None, lgd_code: str | None = None,
             adopt: bool = False) -> tuple[GeoLsgi, str]:
    """Create or update the geo_lsgi row for an LSGD code. Returns (row, action: created|updated|adopted).

    Collisions: the (district, LSGI number) is already used by another LSGD code -> 409; by an LSGI of a different
    type with no LSGD code (e.g. a test LSGI) -> 409 unless adopt=True; by an LSGI of the same type with no code ->
    adopted (it was added earlier through the geography CSV)."""
    info = lsgd_to_lsgi(lsgd_code)
    name_en = (name_en or "").strip()
    if not db.get(GeoDistrict, info["district"]):
        raise OnboardingError("Unknown district (seed the districts first).")
    row = db.query(GeoLsgi).filter_by(district_code=info["district"], lsgi_no=info["lsgi_no"]).first()
    action = "updated"
    if row:
        have = db.get(OnbLsgi, row.id)
        if have and have.lsgd_code != info["lsgd_code"]:
            raise OnboardingError(f"LSGI {info['district']}-{info['lsgi_no']} already belongs to {have.lsgd_code}.",
                                  409)
        if not have:
            if row.lsgi_type != info["lsgi_type"] and not adopt:
                raise OnboardingError(
                    f"LSGI number {info['district']}-{info['lsgi_no']} is already used by '{row.name_en}' "
                    f"({row.lsgi_type}). Tick 'adopt' only if it is the same place.", 409)
            db.add(OnbLsgi(lsgi_id=row.id, lsgd_code=info["lsgd_code"]))
            action = "adopted"
    else:
        if not name_en:
            raise OnboardingError("name_en is required for a new LSGI.")
        row = GeoLsgi(district_code=info["district"], lsgi_no=info["lsgi_no"], lsgi_type=info["lsgi_type"],
                      name_en=name_en)
        db.add(row)
        db.flush()
        db.add(OnbLsgi(lsgi_id=row.id, lsgd_code=info["lsgd_code"]))
        action = "created"
    row.lsgi_type = info["lsgi_type"]
    if name_en:
        row.name_en = name_en[:120]
    if name_ml:
        row.name_ml = name_ml.strip()[:200]
    if lgd_code:
        row.lgd_code = lgd_code.strip()[:20]
    db.flush()
    return row, action


def find_lsgi(db: Session, lsgd_code: str | None = None, lsgi_no: str | None = None,
              district: str | None = None) -> GeoLsgi:
    """The LSGI for an LSGD code, or for an LSGI number (with district if the number is not unique)."""
    if lsgd_code:
        info = lsgd_to_lsgi(lsgd_code)
        row = db.query(GeoLsgi).filter_by(district_code=info["district"], lsgi_no=info["lsgi_no"]).first()
        if not row:
            raise OnboardingError(f"LSGI {info['lsgd_code']} is not set up yet (Geography tab).")
        return row
    if not lsgi_no:
        raise OnboardingError("Give lsgd_code (or lsgi_no).")
    no = pad(lsgi_no, 3, "lsgi_no")
    q = db.query(GeoLsgi).filter_by(lsgi_no=no)
    if district:
        q = q.filter_by(district_code=pad(district, 2, "district_code"))
    rows = q.all()
    if not rows:
        raise OnboardingError(f"No LSGI numbered {no}.")
    if len(rows) > 1:
        raise OnboardingError(f"LSGI number {no} exists in several districts: add district_code or use lsgd_code.")
    return rows[0]


def pad(v, n: int, field: str) -> str:
    s = str(v or "").strip()
    if not s.isdigit() or int(s) < 1 or len(str(int(s))) > n:
        raise OnboardingError(f"{field} must be a number with at most {n} digits.")
    return f"{int(s):0{n}d}"


def active_ward(db: Session, lsgi_id: int, ward_no: str) -> GeoWard | None:
    """The ACTIVE ward with this number (retired wards keep their numbers for history)."""
    return (db.query(GeoWard).filter(GeoWard.lsgi_id == lsgi_id, GeoWard.ward_no == ward_no,
                                     GeoWard.active.isnot(False)).first())


def upsert_ward(db: Session, lsgi: GeoLsgi, ward_no, name_en: str | None = None, name_ml: str | None = None,
                site_code: str | None = None, delimitation_year: int | None = None) -> tuple[GeoWard, bool]:
    """Create or update one ward. Blank names never wipe names already filled in."""
    no = pad(ward_no, 3, "ward_no")
    sc = (site_code or "").strip().upper() or None
    if sc and not db.get(Site, sc):
        raise OnboardingError(f"Unknown site code {sc}.")
    w = active_ward(db, lsgi.id, no)
    created = w is None
    if created:
        from .onboarding_models import GeoWardMeta
        for old in db.query(GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=no):
            meta = db.get(GeoWardMeta, old.id)
            if not (meta and meta.retired_set_id):
                raise OnboardingError(f"Ward {int(no)} exists but is deactivated: reactivate it instead "
                                      f"(Geography changes tab).", 409)
        w = GeoWard(lsgi_id=lsgi.id, ward_no=no, name_en="", active=True, delimitation_year=delimitation_year)
        db.add(w)
    if name_en and name_en.strip():
        w.name_en = name_en.strip()[:120]
    if name_ml and name_ml.strip():
        w.name_ml = name_ml.strip()[:200]
    if sc:
        w.site_code = sc
    if delimitation_year and not w.delimitation_year:
        w.delimitation_year = delimitation_year
    db.flush()
    return w, created


# ------------------------------------------------------------------ Edavanakkad seed

EDAVANAKKAD = {"lsgd_code": "G07036", "name_en": "Edavanakkad", "name_ml": "എടവനക്കാട്", "wards": 16,
               "delimitation_year": 2025}
FIRST_CAMP = {"camp_id": "C-07-261213-1", "name": "Vypin health camp", "date": date(2026, 12, 13),
              "venue": "SP Sabha LP School, Edavanakkad", "start_time": "09:00", "end_time": "14:00",
              "reg_close": "12:30"}


def seed_first_camp(db: Session, lsgi: GeoLsgi) -> str:
    """The first camp (C-07-261213-1): registry row + `camp` row, each only if missing. Returns created|exists."""
    from .models import Camp
    from .onboarding_models import OnbEvent
    c = FIRST_CAMP
    made = False
    if not db.get(OnbEvent, c["camp_id"]):
        db.add(OnbEvent(event_id=c["camp_id"], kind="camp", name=c["name"], event_date=c["date"], venue=c["venue"],
                        start_time=c["start_time"], end_time=c["end_time"], reg_close=c["reg_close"],
                        district_code=lsgi.district_code, lsgi_ids=[lsgi.id], ward_ids=[], created_by="seed"))
        made = True
    if not db.get(Camp, c["camp_id"]):
        db.add(Camp(camp_id=c["camp_id"], name=c["name"], camp_date=c["date"]))
        made = True
    db.flush()
    return "created" if made else "exists"


def seed_edavanakkad(db: Session) -> dict:
    """Edavanakkad Grama Panchayat (G07036, Ernakulam), 16 wards numbered 1-16, names blank, and the first camp
    C-07-261213-1 (so station imports find its camp row). Idempotent."""
    from .models import seed_districts
    seed_districts(db)
    e = EDAVANAKKAD
    lsgi, action = add_lsgi(db, e["lsgd_code"], e["name_en"], e["name_ml"])
    added = 0
    for n in range(1, e["wards"] + 1):
        _, created = upsert_ward(db, lsgi, n, delimitation_year=e["delimitation_year"])
        added += created
    camp = seed_first_camp(db, lsgi)
    db.commit()
    return {"lsgi_id": lsgi.id, "district": lsgi.district_code, "lsgi_no": lsgi.lsgi_no, "lsgi": action,
            "wards_added": added, "camp_id": FIRST_CAMP["camp_id"], "camp": camp}


# ------------------------------------------------------------------ phones, passwords

def normalise_phone(v: str) -> str:
    """10-digit Indian mobile number, or OnboardingError. Accepts +91 / 0 prefixes and spaces."""
    d = re.sub(r"\D", "", v or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if not re.fullmatch(r"[6-9]\d{9}", d):
        raise OnboardingError("Phone must be a 10-digit mobile number.")
    return d


def asha_username(phone: str) -> str:
    return f"asha{normalise_phone(phone)}"


_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"     # no 0/o, 1/l/i: easy to read out over the phone


def initial_password(n: int = 12) -> str:
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(n // 4))


# ------------------------------------------------------------------ custom fields

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
YES = {"1", "yes", "y", "true", "ഉണ്ട്", "അതെ"}
NO = {"0", "no", "n", "false", "ഇല്ല"}


def active_fields(db: Session, entity: str) -> list[CustomField]:
    return (db.query(CustomField).filter_by(entity=entity, active=True)
            .order_by(CustomField.sort_order, CustomField.id).all())


def clean_value(f: CustomField, raw) -> str | None:
    """Validated string form of one custom value (None for blank), or OnboardingError."""
    s = "" if raw is None else str(raw).strip()
    if s == "":
        return None
    if f.type == "number":
        try:
            x = float(s)
        except ValueError:
            raise OnboardingError(f"{f.key}: must be a number.")
        return str(int(x)) if x.is_integer() else str(x)
    if f.type == "date":
        try:
            return date.fromisoformat(s).isoformat()
        except ValueError:
            raise OnboardingError(f"{f.key}: date must be YYYY-MM-DD.")
    if f.type == "yes_no":
        if s.lower() in YES:
            return "1"
        if s.lower() in NO:
            return "0"
        raise OnboardingError(f"{f.key}: use 1/0 or yes/no.")
    if f.type == "select":
        if s not in (f.options or []):
            raise OnboardingError(f"{f.key}: must be one of {', '.join(f.options or [])}.")
        return s
    return s[:2000]


def clean_custom(db: Session, entity: str, values: dict | None, check_required: bool = True) -> tuple[dict, list]:
    """(clean values by key, errors). Unknown keys are ignored; blank required fields are errors."""
    values = values or {}
    out, errors = {}, []
    for f in active_fields(db, entity):
        if f.key not in values and not check_required:
            continue
        try:
            v = clean_value(f, values.get(f.key))
        except OnboardingError as exc:
            errors.append({"field": f.key, "message": str(exc)})
            continue
        if v is None and f.required and check_required:
            errors.append({"field": f.key, "message": f"{f.label_en} is required."})
            continue
        if f.key in values:
            out[f.key] = v
    return out, errors


def save_custom(db: Session, entity: str, entity_id: str, values: dict):
    for k, v in values.items():
        row = db.query(CustomValue).filter_by(entity=entity, entity_id=str(entity_id), key=k).first()
        if v is None:
            if row:
                db.delete(row)
            continue
        if not row:
            row = CustomValue(entity=entity, entity_id=str(entity_id), key=k)
            db.add(row)
        row.value = v
    db.flush()


def custom_values(db: Session, entity: str, entity_id) -> dict:
    return {r.key: r.value for r in db.query(CustomValue).filter_by(entity=entity, entity_id=str(entity_id))}


def check_field_def(entity: str, key: str, type_: str, options) -> list:
    from .onboarding_models import CUSTOM_ENTITIES
    if entity not in CUSTOM_ENTITIES:
        raise OnboardingError(f"entity must be one of {', '.join(CUSTOM_ENTITIES)}.")
    if not KEY_RE.match(key or ""):
        raise OnboardingError("key: lower-case letters, digits and _ ; starts with a letter; 2-40 characters.")
    if type_ not in CUSTOM_TYPES:
        raise OnboardingError(f"type must be one of {', '.join(CUSTOM_TYPES)}.")
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if type_ == "select" and not opts:
        raise OnboardingError("A select field needs at least one option.")
    return opts if type_ == "select" else []
