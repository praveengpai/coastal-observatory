"""Onboarding (Wave 2): camps/projects registry, geography by LSGD code, ASHA roster, ward-based ASHA access,
custom fields. Page: /onboarding (web/onboarding.html). Logic lives in app/onboarding_core.py; tables in
app/onboarding_models.py; the ward-scope helper used by households.py / queues.py in app/onboarding_scope.py.
"""
import csv
import io
import re
import datetime as dt
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import ids
from .db import get_db
from .models import (Camp, DataIssue, GeoDistrict, GeoLsgi, GeoWard, Household, HouseholdPII, LabResult, SampleLink,
                     Site, User, WardContact, WaterSample)
from .onboarding_core import (OnboardingError, active_fields, active_ward, add_lsgi, asha_username, check_field_def, clean_custom,
                              custom_values, find_lsgi, initial_password, lsgd_code_of, lsgd_to_lsgi,
                              normalise_phone, pad, save_custom, upsert_ward)
from .onboarding_models import CUSTOM_ENTITIES, AshaProfile, AshaWard, CustomField, OnbEvent
from .onboarding_geo import edit_ward, end_assignment, log as geo_log, refresh_user_sites, sync_ward_contact
from .onboarding_scope import hh_ward, ward_scope
from .queues import latest_result, location_pending, ward_label
from .security import Principal, current_user, hash_password, require, verify_password

router = APIRouter(tags=["onboarding"])

MANAGERS = ("admin", "coordinator")
MY_HH_ROLES = ("asha", "admin", "coordinator")
WEB = Path(__file__).resolve().parent.parent / "web"
MAX_UPLOAD = 2_000_000
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
EVENT_ID_RE = re.compile(r"^([CP])-(\d{2})-(\d{6})-(\d{1,3})$")


def _err(exc: OnboardingError):
    raise HTTPException(exc.status, str(exc))


def _read_csv(raw: bytes) -> csv.DictReader:
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (2 MB maximum).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "Save the CSV as UTF-8 (Excel: CSV UTF-8).")
    reader = csv.DictReader(io.StringIO(text))
    reader.fieldnames = [(f or "").strip().lower() for f in (reader.fieldnames or [])]
    return reader


def _g(row: dict, k: str) -> str:
    return (row.get(k) or "").strip()


# ------------------------------------------------------------------ page

@router.get("/onboarding", include_in_schema=False)
def onboarding_page():
    return FileResponse(WEB / "onboarding.html", media_type="text/html")


# ------------------------------------------------------------------ form schemas and templates

def _f(key, en, ml, type_="text", required=False, options=None):
    return {"key": key, "label_en": en, "label_ml": ml, "type": type_, "required": required,
            "options": options or [], "custom": False}


BASE_FIELDS = {
    "camp": [
        _f("kind", "Camp or project", "ക്യാമ്പ് / പ്രോജക്ട്", "select", True, ["camp", "project"]),
        _f("name", "Name", "പേര്", required=True),
        _f("date", "Date", "തീയതി", "date", True),
        _f("venue", "Venue", "സ്ഥലം"),
        _f("start_time", "Starts (HH:MM)", "തുടങ്ങുന്നത്", "text"),
        _f("end_time", "Ends (HH:MM)", "അവസാനിക്കുന്നത്", "text"),
        _f("reg_close", "Registration closes (HH:MM)", "രജിസ്ട്രേഷൻ അവസാനിക്കുന്നത്", "text"),
        _f("lsgd_codes", "LSGI(s) by LSGD code", "തദ്ദേശ സ്ഥാപനം (LSGD കോഡ്)"),
        _f("ward_nos", "Wards covered", "ഉൾപ്പെടുന്ന വാർഡുകൾ"),
        _f("site_code", "Project site code", "പ്രോജക്ട് സൈറ്റ് കോഡ്"),
        _f("contact_name", "Contact person", "ബന്ധപ്പെടേണ്ട ആൾ"),
        _f("contact_phone", "Contact phone", "ഫോൺ"),
    ],
    "ward": [
        _f("ward_no", "Ward no.", "വാർഡ് നമ്പർ", "number", True),
        _f("ward_name_en", "Ward name (English)", "വാർഡിന്റെ പേര് (ഇംഗ്ലീഷ്)"),
        _f("ward_name_ml", "Ward name (Malayalam)", "വാർഡിന്റെ പേര് (മലയാളം)"),
        _f("site_code", "Project site code", "പ്രോജക്ട് സൈറ്റ് കോഡ്"),
    ],
    "asha": [
        _f("lsgd_code", "LSGD code (or lsgi_no)", "LSGD കോഡ്", required=True),
        _f("ward_no", "Ward no.", "വാർഡ് നമ്പർ", "number", True),
        _f("ward_name", "Ward name", "വാർഡിന്റെ പേര്"),
        _f("asha_name", "ASHA name", "ആശയുടെ പേര്", required=True),
        _f("asha_phone", "ASHA phone", "ആശയുടെ ഫോൺ", required=True),
        _f("role", "Role", "ചുമതല", "select", True, ["primary", "backup"]),
    ],
    "household": [
        _f("hh_code", "Household code", "വീട് കോഡ്", required=True),
    ],
}
TEMPLATES = {          # template name -> (entity for custom columns, base columns)
    "wards": ("ward", ["ward_no", "ward_name_en", "ward_name_ml", "site_code"]),
    "asha_roster": ("asha", ["lsgd_code", "ward_no", "ward_name", "asha_name", "asha_phone", "role"]),
    "household_custom": ("household", ["hh_code"]),
    "ward_map": ("ward_map", ["lsgd_code", "old_ward_no", "new_ward_no"]),
}
RESERVED = {e: {f["key"] for f in fs} | {"lsgi_no", "district_code", "ward_name_ml", "camp_id"}
            for e, fs in BASE_FIELDS.items()}


def _custom_defs(db: Session, entity: str) -> list[dict]:
    return [{"key": f.key, "label_en": f.label_en, "label_ml": f.label_ml, "type": f.type, "required": f.required,
             "options": f.options or [], "custom": True} for f in active_fields(db, entity)]


@router.get("/api/onboarding/schema/{form}")
def form_schema(form: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    if form not in BASE_FIELDS:
        raise HTTPException(404, f"form must be one of {', '.join(BASE_FIELDS)}.")
    return {"form": form, "fields": BASE_FIELDS[form] + _custom_defs(db, form)}


@router.get("/api/onboarding/templates/{name}.csv")
def template(name: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    if name not in TEMPLATES:
        raise HTTPException(404, f"template must be one of {', '.join(TEMPLATES)}.")
    entity, base = TEMPLATES[name]
    buf = io.StringIO()
    csv.writer(buf).writerow(base + [f.key for f in active_fields(db, entity)])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


# ------------------------------------------------------------------ custom fields

class FieldDef(BaseModel):
    entity: str
    key: str = Field(min_length=2, max_length=40)
    label_en: str = Field(min_length=1, max_length=120)
    label_ml: str | None = Field(default=None, max_length=240)
    type: str = "text"
    options: list[str] = []
    required: bool = False
    order: int = 0


def _field_out(f: CustomField) -> dict:
    return {"id": f.id, "entity": f.entity, "key": f.key, "label_en": f.label_en, "label_ml": f.label_ml,
            "type": f.type, "options": f.options or [], "required": f.required, "active": f.active,
            "order": f.sort_order}


@router.get("/api/onboarding/custom-fields")
def list_fields(entity: str | None = None, include_inactive: bool = False, p: Principal = Depends(require(*MANAGERS)),
                db: Session = Depends(get_db)):
    q = db.query(CustomField)
    if entity:
        q = q.filter_by(entity=entity)
    if not include_inactive:
        q = q.filter_by(active=True)
    return [_field_out(f) for f in q.order_by(CustomField.entity, CustomField.sort_order, CustomField.id)]


@router.post("/api/onboarding/custom-fields")
def create_field(body: FieldDef, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    key = body.key.strip().lower()
    try:
        opts = check_field_def(body.entity, key, body.type, body.options)
    except OnboardingError as exc:
        _err(exc)
    if key in RESERVED.get(body.entity, set()):
        raise HTTPException(409, f"'{key}' is already a standard column.")
    f = db.query(CustomField).filter_by(entity=body.entity, key=key).first()
    if f and f.active:
        raise HTTPException(409, "A field with this key already exists.")
    if not f:                         # re-creating a deactivated key re-activates it (old values are kept)
        f = CustomField(entity=body.entity, key=key)
        db.add(f)
    f.label_en, f.label_ml, f.type, f.options = body.label_en.strip(), (body.label_ml or "").strip() or None, \
        body.type, opts
    f.required, f.active, f.sort_order = body.required, True, body.order
    db.commit()
    return _field_out(f)


@router.post("/api/onboarding/custom-fields/{field_id}/deactivate")
def deactivate_field(field_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    f = db.get(CustomField, field_id)
    if not f:
        raise HTTPException(404, "No such field.")
    f.active = False
    db.commit()
    return _field_out(f)


class CustomValues(BaseModel):
    values: dict


def _entity_exists(db: Session, entity: str, entity_id: str) -> str:
    if entity == "camp":
        ok = db.get(OnbEvent, entity_id) is not None
    elif entity == "ward":
        ok = entity_id.isdigit() and db.get(GeoWard, int(entity_id)) is not None
    elif entity == "asha":
        u = db.get(User, entity_id)
        ok = u is not None and u.role == "asha"
    elif entity == "household":
        from .households import resolve_code
        entity_id = resolve_code(entity_id)[0]
        ok = db.get(Household, entity_id) is not None
    else:
        raise HTTPException(404, f"entity must be one of {', '.join(CUSTOM_ENTITIES)}.")
    if not ok:
        raise HTTPException(404, f"No such {entity}.")
    return entity_id


@router.get("/api/onboarding/custom-values/{entity}/{entity_id}")
def get_values(entity: str, entity_id: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    entity_id = _entity_exists(db, entity, entity_id)
    return {"entity": entity, "entity_id": entity_id, "values": custom_values(db, entity, entity_id)}


@router.put("/api/onboarding/custom-values/{entity}/{entity_id}")
def put_values(entity: str, entity_id: str, body: CustomValues, p: Principal = Depends(require(*MANAGERS)),
               db: Session = Depends(get_db)):
    entity_id = _entity_exists(db, entity, entity_id)
    vals, errors = clean_custom(db, entity, body.values, check_required=False)
    if errors:
        raise HTTPException(422, errors)
    save_custom(db, entity, entity_id, vals)
    db.commit()
    return {"entity": entity, "entity_id": entity_id, "values": custom_values(db, entity, entity_id)}


@router.post("/api/onboarding/households/custom/upload")
async def upload_household_custom(file: UploadFile = File(...), p: Principal = Depends(require(*MANAGERS)),
                                  db: Session = Depends(get_db)):
    from .households import resolve_code
    reader = _read_csv(await file.read(MAX_UPLOAD + 1))
    if "hh_code" not in reader.fieldnames:
        raise HTTPException(422, "Missing column: hh_code")
    n, errors = 0, []
    for i, row in enumerate(reader, start=2):
        code, kind = resolve_code(_g(row, "hh_code"))
        if kind == "invalid" or not db.get(Household, code):
            errors.append({"row": i, "field": "hh_code", "message": "unknown household code"})
            continue
        vals, errs = clean_custom(db, "household", {k: v for k, v in row.items() if k != "hh_code"},
                                  check_required=False)
        if errs:
            errors += [{"row": i, **e} for e in errs]
            continue
        save_custom(db, "household", code, vals)
        n += 1
    db.commit()
    return {"saved": n, "errors": errors}


# ------------------------------------------------------------------ geography

class LsgiBody(BaseModel):
    lsgd_code: str = Field(min_length=6, max_length=10)
    name_en: str = Field(default="", max_length=120)
    name_ml: str | None = Field(default=None, max_length=200)
    lgd_code: str | None = Field(default=None, max_length=20)
    adopt: bool = False


@router.get("/api/onboarding/lsgd/{code}")
def lsgd_preview(code: str, p: Principal = Depends(require(*MANAGERS))):
    try:
        return lsgd_to_lsgi(code)
    except OnboardingError as exc:
        _err(exc)


@router.post("/api/onboarding/lsgi")
def create_lsgi(body: LsgiBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    try:
        row, action = add_lsgi(db, body.lsgd_code, body.name_en, body.name_ml, body.lgd_code, body.adopt)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"action": action, **_lsgi_out(db, row, False)}


def _lsgi_out(db: Session, l: GeoLsgi, with_wards: bool = True) -> dict:
    out = {"id": l.id, "lsgd_code": lsgd_code_of(db, l.id), "district": l.district_code, "lsgi_no": l.lsgi_no,
           "lsgi_type": l.lsgi_type, "name_en": l.name_en, "name_ml": l.name_ml, "lgd_code": l.lgd_code}
    if with_wards:
        wards = db.query(GeoWard).filter_by(lsgi_id=l.id).order_by(GeoWard.active.desc(), GeoWard.ward_no,
                                                                     GeoWard.id).all()
        out["wards"] = [_ward_out(db, w) for w in wards]
    return out


def _ward_out(db: Session, w: GeoWard) -> dict:
    wc = db.get(WardContact, w.id)
    n_asha = db.query(AshaWard).filter_by(ward_id=w.id).count()
    return {"id": w.id, "ward_no": w.ward_no, "name_en": w.name_en, "name_ml": w.name_ml, "site_code": w.site_code,
            "active": w.active is not False, "delimitation_year": w.delimitation_year,
            "households": db.query(Household).filter(Household.current_ward_id == w.id).count(),
            "issued": db.query(Household).filter(Household.issued_ward_id == w.id).count(),
            "asha_public_ok": bool(wc and wc.asha_public_ok), "ashas": n_asha,
            "custom": custom_values(db, "ward", w.id)}


@router.get("/api/onboarding/lsgi")
def list_lsgi(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return {"lsgis": [_lsgi_out(db, l) for l in db.query(GeoLsgi).order_by(GeoLsgi.district_code, GeoLsgi.lsgi_no)],
            "districts": [{"code": d.code, "name_en": d.name_en, "name_ml": d.name_ml}
                          for d in db.query(GeoDistrict).order_by(GeoDistrict.code)],
            "sites": [{"code": s.code, "label": s.label} for s in db.query(Site).order_by(Site.code)]}


class WardBody(BaseModel):
    ward_no: str = Field(min_length=1, max_length=3)
    name_en: str | None = Field(default=None, max_length=120)
    name_ml: str | None = Field(default=None, max_length=200)
    site_code: str | None = Field(default=None, max_length=8)
    custom: dict = {}


def _lsgi_or_404(db: Session, lsgi_id: int) -> GeoLsgi:
    l = db.get(GeoLsgi, lsgi_id)
    if not l:
        raise HTTPException(404, "No such LSGI.")
    return l


def _refresh_households(db: Session):
    """Households issued before their ward existed get the ward (and site) now. Same rule as /api/geo/upload."""
    from .households import set_site_from_ward, ward_id_for
    for hh in db.query(Household).filter(Household.code_scheme == "kl", Household.issued_ward_id.is_(None)):
        pc = ids.parse_household(hh.hh_id)
        wid = ward_id_for(db, pc["district"], pc["lsgi"], pc["ward"]) if pc else None
        if wid:
            hh.issued_ward_id = wid
            hh.current_ward_id = hh.current_ward_id or wid
            if hh.status == "active":
                set_site_from_ward(db, hh)


@router.post("/api/onboarding/lsgi/{lsgi_id}/wards")
def add_ward(lsgi_id: int, body: WardBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    l = _lsgi_or_404(db, lsgi_id)
    vals, errors = clean_custom(db, "ward", body.custom)
    if errors:
        raise HTTPException(422, errors)
    try:
        w, created = upsert_ward(db, l, body.ward_no, body.name_en, body.name_ml, body.site_code)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    save_custom(db, "ward", w.id, vals)
    if created:
        geo_log(db, p.username, "ward_added", ward_id=w.id, ward_no=w.ward_no, name_en=w.name_en)
    _refresh_households(db)
    db.commit()
    return {"created": created, **_ward_out(db, w)}


@router.post("/api/onboarding/lsgi/{lsgi_id}/wards/upload")
async def upload_wards(lsgi_id: int, file: UploadFile = File(...), p: Principal = Depends(require(*MANAGERS)),
                       db: Session = Depends(get_db)):
    l = _lsgi_or_404(db, lsgi_id)
    reader = _read_csv(await file.read(MAX_UPLOAD + 1))
    if "ward_no" not in reader.fieldnames:
        raise HTTPException(422, "Missing column: ward_no")
    added = updated = 0
    errors, renamed = [], []
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        vals, errs = clean_custom(db, "ward", row, check_required=False)
        if errs:
            errors += [{"row": i, **e} for e in errs]
            continue
        try:
            before = active_ward(db, l.id, pad(_g(row, "ward_no"), 3, "ward_no"))
            old_names = (before.name_en, before.name_ml) if before else None
            w, created = upsert_ward(db, l, _g(row, "ward_no"), _g(row, "ward_name_en"), _g(row, "ward_name_ml"),
                                     _g(row, "site_code"))
        except OnboardingError as exc:
            errors.append({"row": i, "field": "site_code" if "site" in str(exc) else "ward_no", "message": str(exc)})
            continue
        if old_names and old_names != (w.name_en, w.name_ml):       # a corrected name on an existing ward
            changes = {k: [o, n] for k, o, n in zip(("name_en", "name_ml"), old_names, (w.name_en, w.name_ml))
                       if o != n}
            geo_log(db, p.username, "ward_edit", ward_id=w.id, via="wards_csv", **changes)
            renamed.append({"ward_no": w.ward_no, **changes})
        save_custom(db, "ward", w.id, vals)
        added += created
        updated += not created
    _refresh_households(db)
    db.commit()
    return {"lsgi_id": l.id, "wards_added": added, "wards_updated": updated, "wards_renamed": renamed,
            "errors": errors}


class PublicOk(BaseModel):
    ok: bool


_sync_ward_contact = sync_ward_contact


@router.post("/api/onboarding/wards/{ward_id}/asha-public")
def set_asha_public(ward_id: int, body: PublicOk, p: Principal = Depends(require(*MANAGERS)),
                    db: Session = Depends(get_db)):
    if not db.get(GeoWard, ward_id):
        raise HTTPException(404, "No such ward.")
    wc = db.get(WardContact, ward_id)
    if not wc:
        wc = WardContact(ward_id=ward_id, asha_public_ok=False)
        db.add(wc)
    wc.asha_public_ok = body.ok
    db.flush()
    _sync_ward_contact(db, ward_id)
    db.commit()
    return {"ward_id": ward_id, "asha_public_ok": wc.asha_public_ok, "asha_name": wc.asha_name,
            "asha_phone": wc.asha_phone}


# ------------------------------------------------------------------ ASHA roster

ROLES_IN_WARD = ("primary", "backup")


REPLACE_MODES = ("add", "replace")


@router.post("/api/onboarding/asha/upload")
async def upload_asha_roster(file: UploadFile = File(...), mode: str | None = Query(None),
                             mode_form: str | None = Form(None, alias="mode"),
                             p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    """ASHA roster CSV. New accounts get a random initial password, returned ONCE in `credentials`
    (only its hash is stored) and flagged must_change_password.

    mode=replace (query parameter or form field): the file is the full roster for every ward it names. ASHA
    assignments in those wards that are not in the file are ended (kept in the history), changed names / phones are
    applied, a username whose phone changed is treated as a new person (password reset, all devices signed out),
    and ASHA accounts left with no ward anywhere are deactivated. Nothing is applied if any row has a problem."""
    m = (mode_form or mode or "add").strip().lower()
    if m not in REPLACE_MODES:
        raise HTTPException(422, "mode must be add or replace.")
    return import_roster(db, p, _read_csv(await file.read(MAX_UPLOAD + 1)), replace=m == "replace")


def _move_phone(db: Session, by: str, phone: str, to_username: str) -> list[str]:
    """Replace mode: a phone belongs to one ASHA profile. Clear it on any other profile that still holds it."""
    moved = []
    for other in db.query(AshaProfile).filter(AshaProfile.phone == phone, AshaProfile.username != to_username):
        other.phone = None
        moved.append(other.username)
        geo_log(db, by, "asha_phone_moved", username=other.username, to_username=to_username)
    if moved:
        db.flush()
    return moved


def import_roster(db: Session, p: Principal, reader: csv.DictReader, replace: bool = False) -> dict:
    from .ext_devices import revoke_all
    cols = set(reader.fieldnames)
    missing = [c for c in ("ward_no", "asha_name", "asha_phone") if c not in cols]
    if not ({"lsgd_code", "lsgi_no"} & cols):
        missing.insert(0, "lsgd_code (or lsgi_no)")
    if missing:
        raise HTTPException(422, f"Missing columns: {', '.join(missing)}")
    errors, credentials, touched_wards, users_wards = [], [], set(), {}
    created = updated = assignments = added = 0
    seen_new = {}
    # replace-mode bookkeeping
    phones_before = dict(db.query(AshaProfile.username, AshaProfile.phone)) if replace else {}
    file_pairs, file_wards, phone_owner, handled = set(), set(), {}, set()
    rep = {"renamed": [], "rephoned": [], "phone_cleared": [], "passwords_reset": [], "person_changed": [],
           "sessions_revoked": 0, "wards_renamed": []}
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        try:
            lsgi = find_lsgi(db, _g(row, "lsgd_code") or None, _g(row, "lsgi_no") or None,
                             _g(row, "district_code") or None)
            ward_no = pad(_g(row, "ward_no"), 3, "ward_no")
            phone = normalise_phone(_g(row, "asha_phone"))
        except OnboardingError as exc:
            msg = str(exc)
            field = "asha_phone" if "Phone" in msg else "ward_no" if "ward_no" in msg else "lsgd_code"
            errors.append({"row": i, "field": field, "message": msg})
            continue
        name = _g(row, "asha_name")
        if not name:
            errors.append({"row": i, "field": "asha_name", "message": "required"})
            continue
        role = (_g(row, "role") or "primary").lower()
        if role not in ROLES_IN_WARD:
            errors.append({"row": i, "field": "role", "message": "primary or backup"})
            continue
        ward = active_ward(db, lsgi.id, ward_no)
        if not ward:
            errors.append({"row": i, "field": "ward_no",
                           "message": f"ward {int(ward_no)} is not set up for {lsgi.name_en} (Geography tab)"})
            continue
        vals, errs = clean_custom(db, "asha", row, check_required=False)
        if errs:
            errors += [{"row": i, **e} for e in errs]
            continue
        # Optional manager-chosen simple login (columns `username`, `password`): e.g. asha11 / vypin48213.
        # A password given here is the agreed starting password, so no forced change at first sign-in.
        given_user = (_g(row, "username") or "").strip().lower()
        given_pw = (_g(row, "password") or "").strip()
        if given_user and not re.fullmatch(r"[a-z0-9._-]{3,60}", given_user):
            errors.append({"row": i, "field": "username", "message": "use 3-60 of a-z 0-9 . _ -"})
            continue
        if given_pw and len(given_pw) < 10:
            errors.append({"row": i, "field": "password", "message": "at least 10 characters"})
            continue
        username = given_user or asha_username(phone)
        user = db.get(User, username)
        if user and user.role != "asha":
            errors.append({"row": i, "field": "asha_phone",
                           "message": f"username {username} already belongs to a {user.role} account"})
            continue
        if replace:
            if phone_owner.setdefault(phone, username) != username:
                errors.append({"row": i, "field": "asha_phone",
                               "message": f"the same phone is given for {phone_owner[phone]} in this file"})
                continue
            rep["phone_cleared"] += _move_phone(db, p.username, phone, username)
        new_en = _g(row, "ward_name")[:120] or None
        new_ml = _g(row, "ward_name_ml")[:200] or None
        if (new_en and new_en != (ward.name_en or "")) or (new_ml and new_ml != (ward.name_ml or "")):
            old_en = ward.name_en
            ch = edit_ward(db, p.username, ward, name_en=new_en, name_ml=new_ml)      # audit-logged (ward_edit)
            if "name_en" in ch:
                rep["wards_renamed"].append({"ward_no": ward.ward_no, "from": old_en, "to": ward.name_en})
        if not user:
            pw = given_pw or initial_password()
            user = User(username=username, full_name=name[:120], role="asha", sites="NOSITE",
                        password_hash=hash_password(pw), active=True, failed_logins=0)
            db.add(user)
            db.add(AshaProfile(username=username, phone=phone, must_change_password=not given_pw,
                               created_by=p.username))
            seen_new[username] = True
            credentials.append({"username": username, "name": name,
                                "initial_password": "(as given in the file)" if given_pw else pw})
            created += 1
        else:
            prof = db.get(AshaProfile, username)
            old_phone = phones_before.get(username)
            person_changed = (replace and username not in seen_new and username not in handled
                              and old_phone is not None and old_phone != phone)
            if replace and username not in seen_new and username not in handled:
                if (user.full_name or "") != name[:120]:
                    rep["renamed"].append({"username": username, "from": user.full_name, "to": name[:120]})
                if (prof.phone if prof else None) != phone:
                    rep["rephoned"].append(username)
            if person_changed:
                # A different person now holds this username: the old holder's password and devices must stop.
                pw = given_pw or initial_password()
                user.password_hash = hash_password(pw)
                user.failed_logins, user.locked_until = 0, None
                if prof:
                    prof.must_change_password = not given_pw
                if not given_pw:
                    credentials.append({"username": username, "name": name, "initial_password": pw})
                rep["sessions_revoked"] += revoke_all(db, username, p.username, "roster: person changed")
                rep["person_changed"].append(username)
                rep["passwords_reset"].append(username)
                geo_log(db, p.username, "asha_person_changed", ward_id=ward.id, username=username,
                        password="as given in the file" if given_pw else "new one-time password")
            elif given_pw and username not in seen_new and username not in handled:   # new agreed password
                user.password_hash = hash_password(given_pw)
                user.failed_logins, user.locked_until = 0, None
                if replace:
                    rep["passwords_reset"].append(username)
            user.full_name = name[:120]
            user.active = True
            if not prof:
                db.add(AshaProfile(username=username, phone=phone, must_change_password=False, created_by=p.username))
            else:
                prof.phone = phone
            if username not in seen_new and username not in users_wards:
                updated += 1
        handled.add(username)
        db.flush()
        a = db.query(AshaWard).filter_by(username=username, ward_id=ward.id).first()
        if not a:
            a = AshaWard(username=username, ward_id=ward.id)
            db.add(a)
            added += 1
            geo_log(db, p.username, "asha_assigned", ward_id=ward.id, username=username, role=role,
                    new_account=username in seen_new)
        elif a.role != role:
            geo_log(db, p.username, "asha_change", ward_id=ward.id, username=username, role=[a.role, role])
        a.role = role
        assignments += 1
        save_custom(db, "asha", username, vals)
        users_wards.setdefault(username, set()).add(ward.id)
        touched_wards.add(ward.id)
        file_pairs.add((username, ward.id))
        file_wards.add(ward.id)
        db.flush()
    out = {"accounts_created": created, "accounts_updated": updated, "assignments": assignments,
           "credentials": credentials, "errors": errors,
           "note": "Initial passwords are shown only now. Hand each one over in person; the ASHA must change it "
                   "at first sign-in."}
    if replace and errors:
        # An authoritative roster is applied whole or not at all (a half-applied one could empty a ward).
        db.rollback()
        out.update(accounts_created=0, accounts_updated=0, assignments=0, credentials=[], mode="replace",
                   applied=False, note="Nothing was changed: fix the rows listed and upload the whole file again.")
        return out
    ended, deactivated, ended_users = [], [], set()
    if replace:
        for wid in sorted(file_wards):
            for a in db.query(AshaWard).filter_by(ward_id=wid).order_by(AshaWard.id).all():
                if (a.username, wid) in file_pairs:
                    continue
                geo_log(db, p.username, "asha_removed", ward_id=wid, username=a.username, role=a.role,
                        reason="roster replace")
                ended.append({"username": a.username, "ward_no": db.get(GeoWard, wid).ward_no, "role": a.role})
                ended_users.add(a.username)
                end_assignment(db, a, "replaced", p.username)
        for username in sorted(ended_users - set(users_wards)):
            u = db.get(User, username)
            if u and u.role == "asha" and u.active is not False and \
                    not db.query(AshaWard).filter_by(username=username).count():
                u.active = False                     # account kept (history), but it can no longer sign in
                rep["sessions_revoked"] += revoke_all(db, username, p.username, "roster: no ward left")
                geo_log(db, p.username, "asha_deactivated", username=username, reason="roster replace")
                deactivated.append(username)
    for username in set(users_wards) | ended_users:   # site list follows the wards (site-level dashboards)
        refresh_user_sites(db, username)
    for wid in touched_wards:
        _sync_ward_contact(db, wid)
    db.commit()
    if replace:
        out.update(mode="replace", applied=True, wards=[ward_label(db, w) for w in sorted(file_wards)],
                   assignments_added=added, assignments_ended=ended, deactivated=deactivated,
                   users_renamed=rep["renamed"], users_rephoned=rep["rephoned"],
                   phones_cleared_from=sorted(set(rep["phone_cleared"])), person_changed=rep["person_changed"],
                   passwords_reset=rep["passwords_reset"], sessions_revoked=rep["sessions_revoked"],
                   wards_renamed=rep["wards_renamed"])
    return out


class ChangeAsha(BaseModel):
    asha_name: str = Field(min_length=1, max_length=120)
    asha_phone: str = Field(min_length=10, max_length=20)
    username: str | None = Field(None, max_length=60)
    password: str | None = Field(None, max_length=200)
    keep_backups: bool = True


@router.post("/api/onboarding/wards/{ward_id}/change-asha")
def change_ward_asha(ward_id: int, body: ChangeAsha, p: Principal = Depends(require(*MANAGERS)),
                     db: Session = Depends(get_db)):
    """Change the designated (primary) ASHA of ONE ward from the ward's profile.

    The ward's current primary ASHA assignment is ended (kept in the history with today's date and who changed it);
    the new ASHA is assigned (a new account is made if the username/phone is new). Backup ASHAs stay unless
    keep_backups is false. The previous ASHA keeps every answer and visit credited to her; her account is
    deactivated only if she is left with no ward anywhere (and her devices are signed out). The houses, pending
    lists, alerts and queries of the ward move to the new ASHA at once. Same rules as a one-ward roster upload in
    replace mode."""
    w = db.get(GeoWard, ward_id)
    if not w:
        raise HTTPException(404, "No such ward.")
    lsgi = db.get(GeoLsgi, w.lsgi_id)
    cols = ["district_code", "lsgi_no", "ward_no", "asha_name", "asha_phone", "role", "username", "password"]
    rows = [[lsgi.district_code, lsgi.lsgi_no, w.ward_no, body.asha_name.strip(), body.asha_phone.strip(), "primary",
             (body.username or "").strip(), (body.password or "").strip()]]
    if body.keep_backups:
        for a in db.query(AshaWard).filter_by(ward_id=ward_id, role="backup").order_by(AshaWard.id):
            u, prof = db.get(User, a.username), db.get(AshaProfile, a.username)
            if u and prof and prof.phone:
                rows.append([lsgi.district_code, lsgi.lsgi_no, w.ward_no, u.full_name or a.username, prof.phone,
                             "backup", a.username, ""])
    buf = io.StringIO()
    csv.writer(buf).writerows([cols] + rows)
    before = {a.username for a in db.query(AshaWard).filter_by(ward_id=ward_id, role="primary")}
    out = import_roster(db, p, csv.DictReader(io.StringIO(buf.getvalue())), replace=True)
    if out.get("applied") is False:
        raise HTTPException(422, "; ".join(f"{e['field']}: {e['message']}" for e in out.get("errors", []))
                            or "Could not change the ASHA.")
    geo_log(db, p.username, "asha_changed", ward_id=ward_id, previous=sorted(before),
            new=(body.username or "").strip().lower() or None)
    db.commit()
    out["ward"] = ward_label(db, ward_id)
    out["previous"] = sorted(before)
    return out


@router.get("/api/onboarding/asha")
def list_asha(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    out = []
    for a in db.query(AshaWard).order_by(AshaWard.ward_id, AshaWard.role.desc(), AshaWard.username):
        u, prof = db.get(User, a.username), db.get(AshaProfile, a.username)
        row = {"id": a.id, "ward_id": a.ward_id, "username": a.username, "name": u.full_name if u else None, "role": a.role,
               "ward": ward_label(db, a.ward_id), "active": bool(u and u.active),
               "must_change_password": bool(prof and prof.must_change_password),
               "custom": custom_values(db, "asha", a.username)}
        if p.pii:
            row["phone"] = prof.phone if prof else None
        out.append(row)
    return out


@router.delete("/api/onboarding/asha-ward/{assign_id}")
def remove_assignment(assign_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    a = db.get(AshaWard, assign_id)
    if not a:
        raise HTTPException(404, "No such assignment.")
    wid = a.ward_id
    geo_log(db, p.username, "asha_removed", ward_id=wid, username=a.username, role=a.role)
    end_assignment(db, a, "removed", p.username)
    refresh_user_sites(db, a.username)
    _sync_ward_contact(db, wid)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ own account

class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(min_length=10, max_length=200)


@router.get("/api/onboarding/account")
def my_account(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prof = db.get(AshaProfile, p.username)
    return {"username": p.username, "role": p.role, "must_change_password": bool(prof and prof.must_change_password)}


@router.post("/api/onboarding/password")
def change_password(body: PasswordChange, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    u = db.get(User, p.username)
    if not verify_password(body.old_password, u.password_hash):
        raise HTTPException(403, "The current password is wrong.")
    if body.new_password == body.old_password:
        raise HTTPException(422, "Choose a new password different from the old one.")
    u.password_hash = hash_password(body.new_password)
    from .ext_devices import revoke_all
    revoke_all(db, p.username, p.username, "password changed", except_sid=p.sid)     # other phones sign in again
    prof = db.get(AshaProfile, p.username)
    if prof:
        prof.must_change_password = False
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ camps and projects

class EventBody(BaseModel):
    kind: str = "camp"
    name: str = Field(min_length=2, max_length=200)
    date: dt.date
    venue: str | None = Field(default=None, max_length=200)
    start_time: str | None = None
    end_time: str | None = None
    reg_close: str | None = None
    district_code: str | None = None
    lsgd_codes: list[str] = []
    lsgi_ids: list[int] = []
    ward_ids: list[int] = []
    ward_nos: list[str] = []          # with exactly one LSGI: ward numbers instead of ids
    site_code: str | None = None
    contact_name: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = None
    camp_id: str | None = None        # optional: a pre-agreed ID in the C-DD-YYMMDD-N format
    custom: dict = {}


def next_event_id(db: Session, kind: str, district: str, day: date) -> str:
    prefix = f"{'C' if kind == 'camp' else 'P'}-{district}-{day.strftime('%y%m%d')}-"
    used = {e for (e,) in db.query(OnbEvent.event_id).filter(OnbEvent.event_id.like(prefix + "%"))}
    used |= {c for (c,) in db.query(Camp.camp_id).filter(Camp.camp_id.like(prefix + "%"))}
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def _event_out(db: Session, e: OnbEvent, pii: bool) -> dict:
    out = {"camp_id": e.event_id, "kind": e.kind, "name": e.name,
           "date": e.event_date.isoformat() if e.event_date else None, "venue": e.venue, "start_time": e.start_time,
           "end_time": e.end_time, "reg_close": e.reg_close, "district": e.district_code,
           "lsgis": [{"id": l.id, "name_en": l.name_en, "lsgd_code": lsgd_code_of(db, l.id)}
                     for l in db.query(GeoLsgi).filter(GeoLsgi.id.in_(e.lsgi_ids or [0]))],
           "wards": [ward_label(db, w) for w in (e.ward_ids or [])], "site_code": e.site_code,
           "contact_name": e.contact_name, "custom": custom_values(db, "camp", e.event_id)}
    if pii:
        out["contact_phone"] = e.contact_phone
    return out


@router.get("/api/onboarding/camps/next-id")
def preview_event_id(day: date = Query(..., alias="date"), district: str = "07", kind: str = "camp",
                     p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    try:
        d = pad(district, 2, "district")
    except OnboardingError as exc:
        _err(exc)
    return {"camp_id": next_event_id(db, "project" if kind == "project" else "camp", d, day)}


@router.get("/api/onboarding/camps")
def list_events(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return [_event_out(db, e, p.pii) for e in db.query(OnbEvent).order_by(OnbEvent.event_date.desc(),
                                                                          OnbEvent.event_id)]


@router.post("/api/onboarding/camps")
def create_event(body: EventBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    if body.kind not in ("camp", "project"):
        raise HTTPException(422, "kind must be camp or project.")
    for k in ("start_time", "end_time", "reg_close"):
        v = getattr(body, k)
        if v and not TIME_RE.match(v):
            raise HTTPException(422, f"{k} must be HH:MM (24-hour).")
    if body.start_time and body.end_time and body.end_time <= body.start_time:
        raise HTTPException(422, "end_time must be after start_time.")
    if body.reg_close and body.end_time and body.reg_close > body.end_time:
        raise HTTPException(422, "Registration must close before the camp ends.")
    if body.reg_close and body.start_time and body.reg_close < body.start_time:
        raise HTTPException(422, "Registration cannot close before the camp starts.")
    try:
        lsgis = [db.get(GeoLsgi, i) for i in body.lsgi_ids]
        if any(l is None for l in lsgis):
            raise OnboardingError("Unknown lsgi_id.", 404)
        lsgis += [find_lsgi(db, lsgd_code=c) for c in body.lsgd_codes if c.strip()]
        lsgis = list({l.id: l for l in lsgis}.values())
        wards = [db.get(GeoWard, i) for i in body.ward_ids]
        if any(w is None for w in wards):
            raise OnboardingError("Unknown ward_id.", 404)
        if body.ward_nos:
            if len(lsgis) != 1:
                raise OnboardingError("ward_nos needs exactly one LSGI; otherwise send ward_ids.")
            for n in body.ward_nos:
                w = db.query(GeoWard).filter_by(lsgi_id=lsgis[0].id, ward_no=pad(n, 3, "ward_no")).first()
                if not w:
                    raise OnboardingError(f"Ward {n} is not set up for {lsgis[0].name_en}.")
                wards.append(w)
        if lsgis and any(w.lsgi_id not in {l.id for l in lsgis} for w in wards):
            raise OnboardingError("Every ward must belong to one of the chosen LSGIs.")
        district = (lsgis[0].district_code if lsgis else
                    pad(body.district_code, 2, "district_code") if body.district_code else None)
        if not district:
            raise OnboardingError("Choose an LSGI (or give district_code) so the camp ID can be made.")
        phone = normalise_phone(body.contact_phone) if (body.contact_phone or "").strip() else None
    except OnboardingError as exc:
        _err(exc)
    site = (body.site_code or "").strip().upper() or None
    if site and not db.get(Site, site):
        raise HTTPException(422, f"Unknown site code {site}.")
    vals, errors = clean_custom(db, "camp", body.custom)
    if errors:
        raise HTTPException(422, errors)
    if body.camp_id:
        eid = body.camp_id.strip().upper()
        m = EVENT_ID_RE.match(eid)
        want = f"{'C' if body.kind == 'camp' else 'P'}-{district}-{body.date.strftime('%y%m%d')}-"
        if not m or not eid.startswith(want):
            raise HTTPException(422, f"camp_id must look like {want}N for this date and district.")
        if db.get(OnbEvent, eid) or db.get(Camp, eid):
            raise HTTPException(409, f"{eid} is already registered.")
    else:
        eid = next_event_id(db, body.kind, district, body.date)
    ward_ids = [w.id for w in wards]
    e = OnbEvent(event_id=eid, kind=body.kind, name=body.name.strip(), event_date=body.date,
                 venue=(body.venue or "").strip() or None, start_time=body.start_time, end_time=body.end_time,
                 reg_close=body.reg_close, district_code=district, lsgi_ids=[l.id for l in lsgis],
                 ward_ids=ward_ids, site_code=site, contact_name=(body.contact_name or "").strip() or None,
                 contact_phone=phone, created_by=p.username)
    db.add(e)
    if body.kind == "camp":
        db.add(Camp(camp_id=eid, name=e.name, camp_date=body.date, site_code=site,
                    ward_id=ward_ids[0] if len(ward_ids) == 1 else None))
    db.flush()
    save_custom(db, "camp", eid, vals)
    db.commit()
    return _event_out(db, e, p.pii)


# ------------------------------------------------------------------ an ASHA's own households

@router.get("/api/my/households")
def my_households(ward_id: int | None = None, p: Principal = Depends(require(*MY_HH_ROLES)),
                  db: Session = Depends(get_db)):
    """An ASHA's households (her assigned wards): status, location pending, open issues, latest water result.
    Admin/coordinator can look at one ward with ?ward_id= (to see what an ASHA sees)."""
    if p.role == "asha":
        wards = ward_scope(db, p) or set()
        if ward_id is not None:
            if ward_id not in wards:
                raise HTTPException(403, "This ward is not assigned to you.")
            wards = {ward_id}
    else:
        if ward_id is None:
            raise HTTPException(422, "Give ward_id.")
        wards = {ward_id}
    prof = db.get(AshaProfile, p.username)
    out = {"wards": [ward_label(db, w) for w in sorted(wards)],
           "must_change_password": bool(prof and prof.must_change_password), "households": []}
    if not wards:
        out["note"] = "No ward is assigned to you yet. Ask the coordinator to add you to the ASHA roster."
        return out
    hhs = db.query(Household).filter(Household.current_ward_id.in_(wards) |
                                     (Household.current_ward_id.is_(None) & Household.issued_ward_id.in_(wards))).all()
    codes = [h.hh_id for h in hhs] or [""]
    issues = {}
    for i in db.query(DataIssue).filter(DataIssue.ref.in_(codes), DataIssue.status == "open"):
        issues.setdefault(i.ref, []).append(i.kind)
    sample_hh = {}
    for l in db.query(SampleLink).filter(SampleLink.hh_id.in_(codes)):
        sample_hh.setdefault(l.sample_id, set()).add(l.hh_id)
    for s in db.query(WaterSample).filter(WaterSample.hh_id.in_(codes)):
        sample_hh.setdefault(s.sample_id, set()).add(s.hh_id)
    labs = {}
    for r in db.query(LabResult).filter(LabResult.sample_id.in_(list(sample_hh) or [""])):
        labs.setdefault(r.sample_id, []).append(r)
    water = {}
    for sid, rows in labs.items():
        r = latest_result(rows)
        if not r:
            continue
        for code in sample_hh.get(sid, ()):
            cur = water.get(code)
            if cur is None or (r.tested_on or date.min) > (cur.tested_on or date.min):
                water[code] = r
    labels = {w: ward_label(db, w) for w in wards}
    for h in sorted(hhs, key=lambda h: (labels.get(hh_ward(h), {}).get("ward_no") or "", h.hh_id)):
        r = water.get(h.hh_id)
        item = {"code": h.hh_id, "display": ids.display_household(h.hh_id) if ids.parse_household(h.hh_id) else h.hh_id,
                "ward_id": hh_ward(h), "ward_no": labels.get(hh_ward(h), {}).get("ward_no"),
                "status": h.status or "active", "sticker_status": h.sticker_status,
                "location_pending": location_pending(h), "open_issues": sorted(issues.get(h.hh_id, [])),
                "latest_water": None if not r else {
                    "sample_id": r.sample_id, "positive": r.positive, "ecoli_cfu": r.ecoli_cfu, "method": r.method,
                    "tested_on": r.tested_on.isoformat() if r.tested_on else None}}
        if p.pii:
            hp = db.get(HouseholdPII, h.hh_id)
            item["head_name"] = hp.head_name if hp else None
            item["house_name"] = hp.house_name if hp else None
        out["households"].append(item)
    out["summary"] = {"households": len(out["households"]),
                      "active": sum(1 for x in out["households"] if x["status"] == "active"),
                      "location_pending": sum(1 for x in out["households"] if x["location_pending"]),
                      "with_issues": sum(1 for x in out["households"] if x["open_issues"]),
                      "unsafe_water": sum(1 for x in out["households"] if x["latest_water"] and
                                          (x["latest_water"]["positive"] or (x["latest_water"]["ecoli_cfu"] or 0) > 0))}
    return out
