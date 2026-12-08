"""Household QR module: staff API (brief section 6.1).

The household is the unit: a permanent KL code on a wall sticker, activated on site with one GPS tap.
Water-sample bottles (W codes, printed in pairs) are linked to the household; the bottle code joins our
household to NIO's app record and to the lab result. Names and phones go only to household_pii /
person_pii / casesheet_pii and are shown only to the PII roles (security.PII_ROLES).
"""
import base64
import csv
import io
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config, ids
from .db import get_db
from .models import (SOURCE_KINDS, AddonResponse, BottleBatch, Camp, CampCasesheet, CasesheetPII, DataIssue,
                     GeoDistrict, GeoLsgi, GeoWard, Household, HouseholdBatch, HouseholdPII, HouseholdSource,
                     LabResult, NioRecord, Person, PersonHousehold, PersonPII, SampleLink, WaterSample, WaterSource)
from .onboarding_scope import require_ward
from .queues import close_issues, latest_result, location_pending, open_issue, ward_label
from .security import Principal, current_user, require

router = APIRouter(prefix="/api", tags=["households"])

FIELD = ("admin", "coordinator", "asha", "doctor", "jphn", "mo", "surveyor")
VIEW = FIELD + ("scientist", "medcol", "dso")
MANAGERS = ("admin", "coordinator")
GOOD_GPS_M = 50.0
CONFLICT_M = 50.0
STICKER = ("none", "printed", "pending", "on_wall", "inside_door", "refused")
METHODS = ("scan", "photo", "manual", "nio_match", "form", "csv")
SYMPTOMS = {"diarrhoea", "vomiting", "fever", "jaundice"}
SYSTEM_PERSON_START = 900001     # system-made person IDs stay clear of pre-printed sticker ranges


# ------------------------------------------------------------------ codes

def _unwrap(code: str) -> str:
    raw = (code or "").strip()
    if "/h/" in raw:
        raw = raw.rsplit("/h/", 1)[1].split("?")[0]
    return raw.upper()


def resolve_code(code: str) -> tuple[str, str]:
    """(stored code, kind) where kind is kl | legacy | invalid. KL codes are stored compact; legacy as printed."""
    raw = _unwrap(code)
    if ids.parse_household(raw):
        return ids.normalise(raw), "kl"
    if ids.LEGACY_HH_RE.match(raw):
        return raw, "legacy"
    return ids.normalise(raw), "invalid"


def resolve_bottle(code: str) -> tuple[str, str]:
    """(stored code, kind) where kind is w | legacy | invalid."""
    raw = (code or "").strip().upper()
    if ids.parse_bottle(raw):
        return ids.normalise(raw), "w"
    if ids.LEGACY_SAMPLE_RE.match(raw):
        return raw, "legacy"
    return ids.normalise(raw), "invalid"


def display(code: str) -> str:
    return ids.display_household(code) if ids.parse_household(code) else code


def household_issued(db: Session, code: str) -> bool:
    p = ids.parse_household(code)
    if not p:
        return False
    house = int(p["house"])
    return db.query(HouseholdBatch).filter(
        HouseholdBatch.district_code == p["district"], HouseholdBatch.lsgi_no == p["lsgi"],
        HouseholdBatch.ward_no == p["ward"], HouseholdBatch.start_house <= house,
        HouseholdBatch.end_house >= house).first() is not None


def bottle_issued(db: Session, code: str) -> bool:
    p = ids.parse_bottle(code)
    if not p:
        return False
    serial = int(p["serial"])
    return db.query(BottleBatch).filter(BottleBatch.year2 == p["year"], BottleBatch.start_serial <= serial,
                                        BottleBatch.end_serial >= serial).first() is not None


def ward_id_for(db: Session, district: str, lsgi_no: str, ward_no: str) -> int | None:
    lsgi = db.query(GeoLsgi).filter_by(district_code=district, lsgi_no=lsgi_no).first()
    if not lsgi:
        return None
    w = (db.query(GeoWard).filter(GeoWard.lsgi_id == lsgi.id, GeoWard.ward_no == ward_no,
                                  GeoWard.active.isnot(False)).first())
    return w.id if w else None


def set_site_from_ward(db: Session, hh: Household):
    """KL households take their project site from the ward (geo_ward.site_code), so site-scoped views see them."""
    if hh.site_code:
        return
    w = db.get(GeoWard, hh.current_ward_id or hh.issued_ward_id) if (hh.current_ward_id or hh.issued_ward_id) else None
    if w and w.site_code:
        from .models import Site
        if db.get(Site, w.site_code):
            hh.site_code = w.site_code


def _new_kl_household(db: Session, code: str, status: str = "issued") -> Household:
    p = ids.parse_household(code)
    wid = ward_id_for(db, p["district"], p["lsgi"], p["ward"])
    hh = Household(hh_id=code, site_code=None, code_scheme="kl", issued_ward_id=wid, current_ward_id=wid,
                   status=status, sticker_status="printed", location_source="none")
    db.add(hh)
    db.flush()
    return hh


def find_or_issue(db: Session, code: str, kind: str) -> Household | None:
    """The household row if it exists, or a new one for a KL code in an issued batch. Legacy codes must exist."""
    hh = db.get(Household, code)
    if hh:
        return hh
    if kind == "kl" and household_issued(db, code):
        return _new_kl_household(db, code)
    return None


def bad_code(db: Session, code: str, reason: str, by: str | None, valid: bool) -> JSONResponse:
    open_issue(db, "bad_code", code[:64] or "(blank)", {"reason": reason, "by": by})
    db.commit()
    return JSONResponse({"detail": "unknown", "valid": valid, "reason": reason}, status_code=409)


# ------------------------------------------------------------------ location

def distance_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _nio_points(db: Session, hh_id: str) -> list[tuple]:
    pts = [(r.lat, r.lon, r.nio_id) for r in db.query(NioRecord).filter(
        NioRecord.matched_hh_id == hh_id, NioRecord.match_status == "matched", NioRecord.lat.isnot(None))]
    sample_ids = [l.sample_id for l in db.query(SampleLink).filter(SampleLink.hh_id == hh_id,
                                                                   SampleLink.scope == "this_house")]
    for s in db.query(WaterSample).filter(WaterSample.sample_id.in_(sample_ids or [""]), WaterSample.nio_lat.isnot(None)):
        if s.nio_record_id not in {p[2] for p in pts}:
            pts.append((s.nio_lat, s.nio_lon, s.nio_record_id))
    return pts


def check_conflict(db: Session, hh: Household):
    """Phone location more than 50 m from any NIO coordinate for the same household: location_conflict."""
    if hh.location_source != "phone" or hh.lat is None:
        return
    worst = None
    for lat, lon, nio_id in _nio_points(db, hh.hh_id):
        d = distance_m(hh.lat, hh.lon, lat, lon)
        if d > CONFLICT_M and (worst is None or d > worst[0]):
            worst = (d, lat, lon, nio_id)
    if worst:
        open_issue(db, "location_conflict", hh.hh_id, {
            "phone": {"lat": hh.lat, "lon": hh.lon, "accuracy_m": hh.loc_accuracy_m},
            "nio": {"lat": worst[1], "lon": worst[2], "nio_id": worst[3]}, "distance_m": round(worst[0])})


def apply_phone_location(db: Session, hh: Household, lat, lon, accuracy_m, captured_at=None, by=None) -> dict:
    """On-site GPS from a phone. <= 50 m clears 'pending'; worse is stored (if nothing better) and flagged."""
    if lat is None or lon is None:
        return {"stored": False, "pending": location_pending(hh)}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(422, "lat/lon out of range.")
    when = _when(captured_at)
    good = accuracy_m is not None and 0 <= accuracy_m <= GOOD_GPS_M
    stored = False
    if good:
        hh.lat, hh.lon, hh.loc_accuracy_m, hh.location_source = lat, lon, accuracy_m, "phone"
        hh.located_at, hh.located_by, stored = when, by, True
        close_issues(db, "location_pending", hh.hh_id, by or "system")
        close_issues(db, "gps_poor", hh.hh_id, by or "system")
    else:
        better_exists = hh.lat is not None and not (
            hh.location_source == "phone" and (hh.loc_accuracy_m is None or
                                               (accuracy_m is not None and accuracy_m < hh.loc_accuracy_m)))
        if hh.location_source in (None, "none") or not better_exists:
            hh.lat, hh.lon, hh.loc_accuracy_m, hh.location_source = lat, lon, accuracy_m, "phone"
            hh.located_at, hh.located_by, stored = when, by, True
        open_issue(db, "gps_poor", hh.hh_id, {"lat": lat, "lon": lon, "accuracy_m": accuracy_m, "by": by})
    db.flush()
    check_conflict(db, hh)
    pending = location_pending(hh)
    if pending and hh.status == "active":
        open_issue(db, "location_pending", hh.hh_id, {"since": date.today().isoformat()})
    return {"stored": stored, "pending": pending, "good": good}


def apply_nio_location(db: Session, hh: Household, lat, lon, nio_id: str | None):
    """NIO's app coordinates: used when the household has no phone location; otherwise compared."""
    if lat is None or lon is None:
        return
    if hh.location_source != "phone":
        hh.lat, hh.lon, hh.loc_accuracy_m, hh.location_source = lat, lon, None, "nio"
        hh.located_at, hh.located_by = datetime.utcnow(), "nio"
        close_issues(db, "location_pending", hh.hh_id, "nio")
    else:
        db.flush()
        check_conflict(db, hh)


def _when(v) -> datetime:
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v
    if v:
        try:
            d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
        except ValueError:
            pass
    return datetime.utcnow()


# ------------------------------------------------------------------ PII

def save_household_pii(db: Session, hh_id: str, **fields):
    vals = {k: (v.strip() if isinstance(v, str) else v) for k, v in fields.items()}
    vals = {k: v for k, v in vals.items() if v not in (None, "")}
    if not vals:
        return
    row = db.get(HouseholdPII, hh_id) or HouseholdPII(hh_id=hh_id)
    for k, v in vals.items():
        setattr(row, k, v[:200] if isinstance(v, str) and k != "address" else v)
    db.merge(row)


# ------------------------------------------------------------------ bottles

def _next_source_id(db: Session) -> str:
    n = 0
    for (sid,) in db.query(WaterSource.source_id):
        m = re.match(r"SRC-(\d+)$", sid or "")
        if m:
            n = max(n, int(m.group(1)))
    return f"SRC-{n + 1:06d}"


def attach_source(db: Session, hh: Household, kind: str | None, source_id: str | None, shared: bool) -> WaterSource:
    src = db.get(WaterSource, source_id) if source_id else None
    if source_id and not src:
        raise HTTPException(404, "Unknown water source.")
    if not src:
        src = WaterSource(source_id=_next_source_id(db), kind=kind if kind in SOURCE_KINDS else "other",
                          shared=shared, lat=hh.lat, lon=hh.lon, ward_id=hh.current_ward_id or hh.issued_ward_id)
        db.add(src)
        db.flush()
    if not db.query(HouseholdSource).filter_by(hh_id=hh.hh_id, source_id=src.source_id).first():
        db.add(HouseholdSource(hh_id=hh.hh_id, source_id=src.source_id, use="drinking"))
    return src


def link_bottle(db: Session, hh: Household, bottle: str, scope: str = "this_house", method: str = "manual",
                by: str | None = None, source_kind: str | None = None, source_id: str | None = None,
                photo_path: str | None = None, collected_on: date | None = None) -> dict:
    """Link a bottle to a household. Unknown W codes are linked unverified with an unknown_bottle issue;
    a bottle already linked to another house (this_house) raises bottle_reused."""
    code, kind = resolve_bottle(bottle)
    if kind == "invalid":
        raise ValueError(f"Not a bottle code: {bottle}")
    if scope not in ("this_house", "shared"):
        raise ValueError("scope must be this_house or shared")
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}")
    issues = []
    verified = True
    if kind == "w" and not bottle_issued(db, code):
        verified = False
        open_issue(db, "unknown_bottle", code, {"hh_id": hh.hh_id, "by": by})
        issues.append("unknown_bottle")
    sample = db.get(WaterSample, code)
    if not sample:
        sample = WaterSample(sample_id=code, site_code=hh.site_code, point_type="household" if scope == "this_house"
                             else "source", collected_on=collected_on or date.today())
        db.add(sample)
    if kind == "w":
        sample.bottle_code = code
    others = [l for l in db.query(SampleLink).filter(SampleLink.sample_id == code, SampleLink.hh_id.isnot(None),
                                                     SampleLink.hh_id != hh.hh_id)]
    other_hh = {l.hh_id for l in others}
    if sample.hh_id and sample.hh_id != hh.hh_id:
        other_hh.add(sample.hh_id)
    if other_hh and (scope == "this_house" or any(l.scope == "this_house" for l in others)
                     or (sample.hh_id and sample.hh_id != hh.hh_id)):
        open_issue(db, "bottle_reused", code, {"households": sorted(other_hh | {hh.hh_id}), "by": by})
        issues.append("bottle_reused")
    src = None
    if scope == "shared":
        src = attach_source(db, hh, source_kind, source_id or sample.source_id, shared=True)
        sample.source_id = src.source_id
    else:
        if not sample.hh_id:
            sample.hh_id = hh.hh_id
        if source_id:
            src = attach_source(db, hh, source_kind, source_id, shared=False)
            sample.source_id = src.source_id
    if source_kind and not sample.source:
        sample.source = source_kind[:16]
    link = db.query(SampleLink).filter_by(sample_id=code, hh_id=hh.hh_id).first()
    if not link:
        link = SampleLink(sample_id=code, hh_id=hh.hh_id, linked_at=datetime.utcnow())
        db.add(link)
    link.scope, link.method, link.linked_by, link.verified = scope, method, by, verified
    link.source_id = src.source_id if src else None
    if photo_path:
        link.photo_path = photo_path
    db.flush()
    nio = db.query(NioRecord).filter(NioRecord.bottle_code == code).first()
    if nio and nio.match_status != "matched":
        from .imports import apply_nio_match
        apply_nio_match(db, nio, hh, reason="bottle code", by=by, sample=sample)
    elif nio and scope == "this_house" and nio.matched_hh_id in (None, hh.hh_id):
        sample.nio_record_id, sample.nio_lat, sample.nio_lon = nio.nio_id, nio.lat, nio.lon
        apply_nio_location(db, hh, nio.lat, nio.lon, nio.nio_id)
    return {"sample_id": code, "display": ids.display_bottle(code) if kind == "w" else code, "scope": scope,
            "verified": verified, "source_id": src.source_id if src else None, "issues": issues,
            "nio_record_id": sample.nio_record_id}


# ------------------------------------------------------------------ people

def next_person_id(db: Session) -> str:
    n = SYSTEM_PERSON_START - 1
    for (pid,) in db.query(Person.person_id).filter(Person.person_id.like("OBS-P-9%")):
        m = re.match(r"OBS-P-(\d{6})$", pid)
        if m:
            n = max(n, int(m.group(1)))
    return f"OBS-P-{n + 1:06d}"


def attach_person(db: Session, person: Person, hh: Household, relation: str | None, by: str | None):
    today = date.today()
    for ph in db.query(PersonHousehold).filter(PersonHousehold.person_id == person.person_id,
                                               PersonHousehold.to_date.is_(None)):
        if ph.hh_id != hh.hh_id:
            ph.to_date = today
    if not db.query(PersonHousehold).filter_by(person_id=person.person_id, hh_id=hh.hh_id, to_date=None).first():
        db.add(PersonHousehold(person_id=person.person_id, hh_id=hh.hh_id, from_date=today, relation=relation,
                               verified_by=by))
    person.hh_id = hh.hh_id
    if not person.site_code and hh.site_code:
        person.site_code = hh.site_code


# ------------------------------------------------------------------ add-on

ADDON_INT = ("members_total", "n_under5", "n_over60", "households_sharing", "ill_count", "workdays_lost",
             "schooldays_lost")
ADDON_BOOL = ("consent", "ill_2wk")


def save_addon(db: Session, hh_id: str, values: dict, mode: str, collector: str | None,
               instance_id: str | None = None) -> tuple[AddonResponse, bool]:
    """Insert or update one add-on response. Key: ODK instance_id if given, else (hh, collected_on, collector)."""
    on = values.get("collected_on") or date.today()
    row = None
    if instance_id:
        row = db.query(AddonResponse).filter_by(instance_id=instance_id).first()
    if row is None:
        row = db.query(AddonResponse).filter_by(hh_id=hh_id, collected_on=on, collector=collector).first()
    created = row is None
    if created:
        row = AddonResponse(hh_id=hh_id, collected_on=on, collector=collector, mode=mode, instance_id=instance_id)
        db.add(row)
    row.mode = mode
    for k in ADDON_INT + ADDON_BOOL + ("ill_symptoms", "sampled_source_kind", "nio_record_ref"):
        if k in values:
            setattr(row, k, values[k])
    if values.get("consent") is False:      # no consent: keep the visit, drop the answers
        for k in ADDON_INT + ("ill_2wk", "ill_symptoms", "sampled_source_kind"):
            setattr(row, k, None)
    row.data = {k: v for k, v in (values.get("data") or {}).items()}
    db.flush()
    return row, created


# ------------------------------------------------------------------ GET /api/hh/{code}

def _result_dict(rows):
    r = latest_result(rows)
    if not r:
        return None
    return {"positive": r.positive, "ecoli_cfu": r.ecoli_cfu, "coliform_cfu": r.coliform_cfu,
            "tested_on": r.tested_on.isoformat() if r.tested_on else None, "method": r.method}


def household_view(db: Session, hh: Household, pii: bool) -> dict:
    code = hh.hh_id
    kind = hh.code_scheme or ("kl" if ids.parse_household(code) else "legacy")
    w = ward_label(db, hh.current_ward_id or hh.issued_ward_id)
    p = ids.parse_household(code)
    ward = {"district": w["district"] or (p["district"] if p else None), "district_name": w["district_name"],
            "lsgi_no": w["lsgi_no"] or (p["lsgi"] if p else None), "lsgi_name": w["lsgi_name"],
            "ward_no": w["ward_no"] or (p["ward"] if p else None), "ward_name": w["ward_name"],
            "ward_id": w["ward_id"], "site_code": hh.site_code}
    out = {"code": code, "display": display(code), "kind": kind, "status": hh.status or "active",
           "sticker_status": hh.sticker_status, "premises_id": hh.premises_id, "flat_no": hh.flat_no, "ward": ward,
           "location": {"lat": hh.lat, "lon": hh.lon, "accuracy_m": hh.loc_accuracy_m,
                        "source": hh.location_source or "none", "pending": location_pending(hh),
                        "located_at": hh.located_at.isoformat() if hh.located_at else None},
           "qr_url": f"{config.PUBLIC_BASE_URL}/h/{code}"}
    if pii:
        hp = db.get(HouseholdPII, code)
        out["head"] = {"name": hp.head_name, "phone": hp.phone, "house_name": hp.house_name,
                       "landmark": hp.landmark} if hp else None
    pids = {x.person_id for x in db.query(Person).filter(Person.hh_id == code)}
    pids |= {x.person_id for x in db.query(PersonHousehold).filter(PersonHousehold.hh_id == code,
                                                                   PersonHousehold.to_date.is_(None))}
    members = []
    for person in db.query(Person).filter(Person.person_id.in_(pids or {""})).order_by(Person.person_id):
        m = {"person_id": person.person_id, "age": person.age, "sex": person.sex}
        if pii:
            pp = db.get(PersonPII, person.person_id)
            m["name"] = pp.name if pp else None
        members.append(m)
    out["members"] = members
    src_links = db.query(HouseholdSource).filter(HouseholdSource.hh_id == code).all()
    src_ids = [s.source_id for s in src_links]
    out["sources"] = [{"source_id": s.source_id, "kind": s.kind, "shared": s.shared, "label": s.label}
                      for s in db.query(WaterSource).filter(WaterSource.source_id.in_(src_ids or [""]))]
    scope = {l.sample_id: l.scope for l in db.query(SampleLink).filter(SampleLink.hh_id == code)}
    samples = db.query(WaterSample).filter(
        WaterSample.sample_id.in_(list(scope) or [""]) | (WaterSample.hh_id == code) |
        WaterSample.source_id.in_(src_ids or [""])).order_by(WaterSample.collected_on.desc()).limit(50).all()
    labs = {}
    for r in db.query(LabResult).filter(LabResult.sample_id.in_([s.sample_id for s in samples] or [""])):
        labs.setdefault(r.sample_id, []).append(r)
    out["samples"] = [{"sample_id": s.sample_id, "display": ids.display_bottle(s.sample_id),
                       "collected_on": s.collected_on.isoformat() if s.collected_on else None,
                       "scope": scope.get(s.sample_id) or ("shared" if s.source_id in src_ids and s.hh_id != code
                                                           else "this_house"),
                       "result": _result_dict(labs.get(s.sample_id, []))} for s in samples]
    a = (db.query(AddonResponse).filter(AddonResponse.hh_id == code)
         .order_by(AddonResponse.collected_on.desc(), AddonResponse.id.desc()).first())
    out["addon_latest"] = None if not a else {
        c.name: (getattr(a, c.name).isoformat() if isinstance(getattr(a, c.name), date) else getattr(a, c.name))
        for c in AddonResponse.__table__.columns if c.name not in ("data", "instance_id", "hh_id")}
    out["issues"] = [{"id": i.id, "kind": i.kind, "detail": i.detail}
                     for i in db.query(DataIssue).filter(DataIssue.ref == code, DataIssue.status == "open")]
    return out


@router.get("/hh/{code}")
def get_household(code: str, p: Principal = Depends(require(*VIEW)), db: Session = Depends(get_db)):
    c, kind = resolve_code(code)
    hh = db.get(Household, c)
    if not hh and kind == "kl" and household_issued(db, c):
        hh = _new_kl_household(db, c)
        db.commit()
    if not hh:
        return JSONResponse({"detail": "unknown", "valid": kind != "invalid"}, status_code=404)
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    return household_view(db, hh, p.pii)


# ------------------------------------------------------------------ activate / location

class Activate(BaseModel):
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)
    captured_at: str | None = None
    sticker_status: str | None = None
    head_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=15)
    house_name: str | None = Field(default=None, max_length=200)
    landmark: str | None = Field(default=None, max_length=200)
    flat_no: str | None = Field(default=None, max_length=20)
    premises_id: str | None = Field(default=None, max_length=40)
    whatsapp: str | None = Field(default=None, max_length=20)     # optional; giving it is consent for the OTP


def activate(db: Session, hh: Household, body: dict, by: str | None, set_location: bool = True) -> dict:
    """Shared by the API and the ODK ingesters. Office/paper entry passes set_location=False."""
    st = body.get("sticker_status")
    if st and st not in STICKER:
        raise HTTPException(422, f"sticker_status must be one of {', '.join(STICKER)}.")
    if hh.status in (None, "issued", "inactive"):
        hh.status = "active"
    set_site_from_ward(db, hh)
    hh.activated_at = hh.activated_at or datetime.utcnow()
    if not hh.code_scheme:
        hh.code_scheme = "kl" if ids.parse_household(hh.hh_id) else "legacy"
    if st:
        hh.sticker_status = st
    elif hh.sticker_status in (None, "none", "printed"):
        hh.sticker_status = "on_wall" if set_location else hh.sticker_status
    for k in ("flat_no", "premises_id"):
        if body.get(k):
            setattr(hh, k, str(body[k]).strip())
    save_household_pii(db, hh.hh_id, head_name=body.get("head_name"), phone=body.get("phone"),
                       house_name=body.get("house_name"), landmark=body.get("landmark"))
    loc = {"stored": False, "pending": location_pending(hh)}
    if set_location and body.get("lat") is not None:
        loc = apply_phone_location(db, hh, body.get("lat"), body.get("lon"), body.get("accuracy_m"),
                                   body.get("captured_at"), by)
    if location_pending(hh):
        open_issue(db, "location_pending", hh.hh_id, {"since": date.today().isoformat()})
    close_issues(db, "bad_code", hh.hh_id, by or "system")
    return loc


@router.post("/hh/{code}/activate")
def activate_household(code: str, body: Activate, p: Principal = Depends(require(*FIELD)),
                       db: Session = Depends(get_db)):
    c, kind = resolve_code(code)
    if kind == "invalid":
        return bad_code(db, c, "invalid code (format or check digit)", p.username, valid=False)
    hh = find_or_issue(db, c, kind)
    if not hh:
        return bad_code(db, c, "legacy code not on record" if kind == "legacy" else "code not in an issued batch",
                        p.username, valid=True)
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    from .ext_contacts import norm_mobile, save_whatsapp
    wa = (body.whatsapp or "").strip()
    if wa and not norm_mobile(wa):
        raise HTTPException(422, "WhatsApp must be a 10-digit Indian mobile number.")
    loc = activate(db, hh, body.model_dump(exclude={"whatsapp"}), p.username)
    if wa and p.pii:
        save_whatsapp(db, hh.hh_id, wa, True)
    db.commit()
    return {**household_view(db, hh, p.pii), "location_result": loc}


class Location(BaseModel):
    lat: float
    lon: float
    accuracy_m: float = Field(ge=0, le=100000)
    captured_at: str | None = None


def _existing(db: Session, code: str, p: Principal) -> Household:
    c, kind = resolve_code(code)
    hh = db.get(Household, c)
    if not hh:
        raise HTTPException(404, "Unknown household. Activate it first.")
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    return hh


@router.post("/hh/{code}/location")
def set_location(code: str, body: Location, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _existing(db, code, p)
    loc = apply_phone_location(db, hh, body.lat, body.lon, body.accuracy_m, body.captured_at, p.username)
    conflict = db.query(DataIssue).filter_by(kind="location_conflict", ref=hh.hh_id, status="open").first()
    db.commit()
    return {**loc, "location": household_view(db, hh, False)["location"],
            "conflict": conflict.detail if conflict else None}


# ------------------------------------------------------------------ samples

class SampleBody(BaseModel):
    bottle_code: str = Field(min_length=3, max_length=40)
    method: str = "manual"
    scope: str = "this_house"
    source_kind: str | None = None
    source_id: str | None = None
    photo_b64: str | None = Field(default=None, max_length=7_000_000)    # about 5 MB of image
    collected_on: date | None = None


PHOTO_MAX = 5_000_000
_IMAGE_MAGIC = ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png"))


def image_kind(raw: bytes) -> str | None:
    """jpg | png | webp from the file's first bytes; None for anything else (no SVG, HTML, PDF ...)."""
    for magic, ext in _IMAGE_MAGIC:
        if raw.startswith(magic):
            return ext
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def _save_photo(code: str, b64: str) -> str:
    if "," in b64[:100]:
        b64 = b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:
        raise HTTPException(422, "photo_b64 is not base64.")
    if len(raw) > PHOTO_MAX:
        raise HTTPException(413, "Photo too large (5 MB maximum).")
    ext = image_kind(raw)
    if not ext:
        raise HTTPException(415, "The photo must be a JPEG, PNG or WebP image.")
    if not re.fullmatch(r"[A-Z0-9-]{3,16}", code):          # bottle codes only: nothing else reaches a file name
        raise HTTPException(422, "Bad bottle code.")
    folder = (Path(config.UPLOAD_DIR) / "bottles").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    path = (folder / f"{code}-{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}.{ext}").resolve()
    if path.parent != folder:
        raise HTTPException(422, "Bad file name.")
    path.write_bytes(raw)
    return str(path)


@router.post("/hh/{code}/samples")
def add_sample(code: str, body: SampleBody, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _existing(db, code, p)
    bcode, bkind = resolve_bottle(body.bottle_code)
    if bkind == "invalid":
        raise HTTPException(422, "Not a valid bottle code (check the digits).")
    if body.source_kind and body.source_kind not in SOURCE_KINDS:
        raise HTTPException(422, f"source_kind must be one of {', '.join(SOURCE_KINDS)}.")
    photo = _save_photo(bcode, body.photo_b64) if body.photo_b64 else None
    try:
        res = link_bottle(db, hh, bcode, body.scope, body.method, p.username, body.source_kind, body.source_id,
                          photo, body.collected_on)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    return res


# ------------------------------------------------------------------ members

class MemberBody(BaseModel):
    person_id: str | None = None
    camp_id: str | None = None
    op_no: int | None = Field(default=None, ge=1, le=999)
    age: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = Field(default=None, max_length=2)
    name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=15)
    relation: str | None = Field(default=None, max_length=20)


@router.post("/hh/{code}/members")
def add_member(code: str, body: MemberBody, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _existing(db, code, p)
    if body.person_id:
        person = db.get(Person, body.person_id.strip().upper())
        if not person:
            raise HTTPException(404, "Unknown person.")
        how = "person_id"
    elif body.camp_id and body.op_no:
        cs = db.query(CampCasesheet).filter_by(camp_id=body.camp_id.strip().upper(), op_no=body.op_no).first()
        if not cs:
            raise HTTPException(404, "No case sheet with this camp ID and OP number.")
        person = db.get(Person, cs.person_id) if cs.person_id else None
        if not person:
            camp = db.get(Camp, cs.camp_id)
            person = Person(person_id=next_person_id(db), site_code=hh.site_code or (camp.site_code if camp else None),
                            age=cs.age, sex=cs.sex, registered_on=date.today())
            db.add(person)
            db.flush()
            cpii = db.get(CasesheetPII, cs.id)
            if cpii and (cpii.name or cpii.phone):
                db.merge(PersonPII(person_id=person.person_id, name=cpii.name, phone=cpii.phone))
        cs.person_id, cs.linked_hh_id, cs.link_status = person.person_id, hh.hh_id, "household"
        close_issues(db, "unlinked_casesheet", f"{cs.camp_id}/{cs.op_no:03d}", p.username)
        how = "casesheet"
    elif body.age is not None or body.sex or body.name:
        if body.sex and body.sex not in ("m", "f", "o", "M", "F", "O"):
            raise HTTPException(422, "sex must be m, f or o.")
        person = Person(person_id=next_person_id(db), site_code=hh.site_code, age=body.age,
                        sex=body.sex.lower() if body.sex else None, registered_on=date.today())
        db.add(person)
        db.flush()
        if body.name or body.phone:
            db.merge(PersonPII(person_id=person.person_id, name=(body.name or "").strip() or None,
                               phone=(body.phone or "").strip() or None))
        how = "new"
    else:
        raise HTTPException(422, "Send person_id, or camp_id and op_no, or age/sex/name for a new person.")
    attach_person(db, person, hh, body.relation, p.username)
    db.commit()
    return {"ok": True, "person_id": person.person_id, "how": how, "hh_id": hh.hh_id}


# ------------------------------------------------------------------ add-on (phone)

class AddonBody(BaseModel):
    collected_on: date | None = None
    mode: str = "phone"
    collector: str | None = Field(default=None, max_length=60)
    consent: bool = True
    members_total: int | None = Field(default=None, ge=0, le=100)
    n_under5: int | None = Field(default=None, ge=0, le=50)
    n_over60: int | None = Field(default=None, ge=0, le=50)
    households_sharing: int | None = Field(default=None, ge=0, le=500)
    ill_2wk: bool | None = None
    ill_count: int | None = Field(default=None, ge=0, le=100)
    ill_symptoms: str | None = Field(default=None, max_length=100)
    workdays_lost: int | None = Field(default=None, ge=0, le=1000)
    schooldays_lost: int | None = Field(default=None, ge=0, le=1000)
    sampled_source_kind: str | None = None
    nio_record_ref: str | None = Field(default=None, max_length=64)
    data: dict | None = None


def clean_symptoms(v: str | None) -> str | None:
    if not v:
        return None
    parts = v.lower().replace(",", " ").split()
    bad = [x for x in parts if x not in SYMPTOMS]
    if bad:
        raise ValueError(f"unknown symptom: {' '.join(bad)} (use {' '.join(sorted(SYMPTOMS))})")
    return " ".join(sorted(set(parts)))


@router.post("/hh/{code}/addon")
def add_addon(code: str, body: AddonBody, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    hh = _existing(db, code, p)
    if body.mode not in ("phone", "paper", "csv"):
        raise HTTPException(422, "mode must be phone, paper or csv.")
    if body.sampled_source_kind and body.sampled_source_kind not in SOURCE_KINDS:
        raise HTTPException(422, f"sampled_source_kind must be one of {', '.join(SOURCE_KINDS)}.")
    vals = body.model_dump(exclude_none=True)
    try:
        vals["ill_symptoms"] = clean_symptoms(body.ill_symptoms)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    vals["collected_on"] = body.collected_on or date.today()
    row, created = save_addon(db, hh.hh_id, vals, body.mode, body.collector or p.username)
    if body.nio_record_ref:
        from .imports import apply_nio_match
        rec = db.get(NioRecord, body.nio_record_ref)
        if rec and rec.match_status != "matched":
            apply_nio_match(db, rec, hh, reason="add-on reference", by=p.username)
    db.commit()
    return {"ok": True, "id": row.id, "created": created}


# ------------------------------------------------------------------ bottle photo decode

def decode_image(raw: bytes) -> str | None:
    try:
        import zxingcpp
        from PIL import Image
    except ImportError:
        return None
    try:
        Image.MAX_IMAGE_PIXELS = 50_000_000        # refuse decompression bombs (a phone photo is ~12-50 MP)
        img = Image.open(io.BytesIO(raw))
        img.load()
        for r in zxingcpp.read_barcodes(img):
            if r.text:
                return r.text
    except Exception:
        return None
    return None


@router.post("/bottles/decode")
async def decode_bottle(photo: UploadFile = File(...), p: Principal = Depends(require(*FIELD))):
    raw = await photo.read(8_000_001)          # never read more than the limit into memory
    if len(raw) > 8_000_000:
        raise HTTPException(413, "Photo too large (8 MB maximum).")
    if not image_kind(raw):            # not a JPEG/PNG/WebP: never handed to the image decoder
        return {"code": None, "display": None, "valid": False}
    text = decode_image(raw)
    if not text:
        return {"code": None, "display": None, "valid": False}
    code, kind = resolve_bottle(text)
    if kind == "invalid":
        hcode, hkind = resolve_code(text)
        if hkind != "invalid":
            return {"code": hcode, "display": display(hcode), "valid": True, "kind": "household"}
        return {"code": code, "display": code, "valid": False}
    return {"code": code, "display": ids.display_bottle(code) if kind == "w" else code, "valid": True, "kind": "bottle"}


# ------------------------------------------------------------------ batches

class BottleBatchBody(BaseModel):
    count: int = Field(ge=1, le=20000)
    year2: int | None = Field(default=None, ge=0, le=99)
    note: str | None = Field(default=None, max_length=200)


@router.post("/bottles/batches")
def new_bottle_batch(body: BottleBatchBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    y = body.year2 if body.year2 is not None else date.today().year % 100
    y2 = f"{y:02d}"
    last = db.query(func.max(BottleBatch.end_serial)).filter(BottleBatch.year2 == y2).scalar() or 0
    start, end = last + 1, last + body.count
    if end > 999999:
        raise HTTPException(422, "No serial numbers left for this year.")
    b = BottleBatch(year2=y2, start_serial=start, end_serial=end, printed_on=date.today(), printed_by=p.username,
                    note=body.note)
    db.add(b)
    db.commit()
    first, lastc = ids.make_bottle(y, start), ids.make_bottle(y, end)
    return {"batch_id": b.id, "first": first, "last": lastc, "first_display": ids.display_bottle(first),
            "last_display": ids.display_bottle(lastc), "count": body.count, "year2": y2}


@router.get("/bottles/batches")
def list_bottle_batches(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return [{"batch_id": b.id, "year2": b.year2, "first": ids.make_bottle(int(b.year2), b.start_serial),
             "last": ids.make_bottle(int(b.year2), b.end_serial), "count": b.end_serial - b.start_serial + 1,
             "printed_on": b.printed_on.isoformat() if b.printed_on else None, "printed_by": b.printed_by,
             "note": b.note} for b in db.query(BottleBatch).order_by(BottleBatch.id.desc())]


class HouseholdBatchBody(BaseModel):
    district: str
    lsgi_no: str | int
    ward_no: str | int
    start_house: int | None = Field(default=None, ge=1, le=9999)
    count: int = Field(ge=1, le=2000)
    note: str | None = Field(default=None, max_length=200)


def _pad(v, n) -> str:
    s = str(v).strip()
    if not s.isdigit() or len(s) > n or int(s) < 1:
        raise HTTPException(422, f"Expected a number of up to {n} digits, got {v!r}.")
    return s.zfill(n)


@router.post("/households/batches")
def new_household_batch(body: HouseholdBatchBody, p: Principal = Depends(require(*MANAGERS)),
                        db: Session = Depends(get_db)):
    d, l, w = _pad(body.district, 2), _pad(body.lsgi_no, 3), _pad(body.ward_no, 3)
    if not db.get(GeoDistrict, d):
        raise HTTPException(422, "Unknown district (01-14).")
    last = db.query(func.max(HouseholdBatch.end_house)).filter_by(district_code=d, lsgi_no=l, ward_no=w).scalar() or 0
    start = body.start_house or last + 1
    end = start + body.count - 1
    if end > 9999:
        raise HTTPException(422, "House numbers run out at 9999 for one ward.")
    clash = db.query(HouseholdBatch).filter(HouseholdBatch.district_code == d, HouseholdBatch.lsgi_no == l,
                                            HouseholdBatch.ward_no == w, HouseholdBatch.start_house <= end,
                                            HouseholdBatch.end_house >= start).first()
    if clash:
        raise HTTPException(409, f"House numbers overlap batch {clash.id} ({clash.start_house}-{clash.end_house}).")
    b = HouseholdBatch(district_code=d, lsgi_no=l, ward_no=w, start_house=start, end_house=end,
                       printed_on=date.today(), printed_by=p.username, note=body.note)
    db.add(b)
    wid = ward_id_for(db, d, l, w)
    for house in range(start, end + 1):
        code = ids.make_household(int(d), int(l), int(w), house)
        if not db.get(Household, code):
            db.add(Household(hh_id=code, site_code=None, code_scheme="kl", issued_ward_id=wid, current_ward_id=wid,
                             status="issued", sticker_status="printed", location_source="none"))
    db.commit()
    first, lastc = ids.make_household(int(d), int(l), int(w), start), ids.make_household(int(d), int(l), int(w), end)
    return {"batch_id": b.id, "district": d, "lsgi_no": l, "ward_no": w, "start_house": start, "end_house": end,
            "count": body.count, "first": first, "last": lastc, "first_display": ids.display_household(first),
            "last_display": ids.display_household(lastc), "ward_id": wid}


@router.get("/households/batches")
def list_household_batches(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    return [{"batch_id": b.id, "district": b.district_code, "lsgi_no": b.lsgi_no, "ward_no": b.ward_no,
             "start_house": b.start_house, "end_house": b.end_house,
             "printed_on": b.printed_on.isoformat() if b.printed_on else None, "printed_by": b.printed_by,
             "note": b.note} for b in db.query(HouseholdBatch).order_by(HouseholdBatch.id.desc())]


# ------------------------------------------------------------------ geography

@router.get("/geo")
def get_geo(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    lsgis = {}
    for l in db.query(GeoLsgi).order_by(GeoLsgi.district_code, GeoLsgi.lsgi_no):
        lsgis.setdefault(l.district_code, []).append(l)
    wards = {}
    for w in db.query(GeoWard).order_by(GeoWard.ward_no):
        wards.setdefault(w.lsgi_id, []).append(w)
    return {"districts": [
        {"code": d.code, "name_en": d.name_en, "name_ml": d.name_ml, "lsgis": [
            {"id": l.id, "lsgi_no": l.lsgi_no, "lsgi_type": l.lsgi_type, "name_en": l.name_en, "name_ml": l.name_ml,
             "lgd_code": l.lgd_code, "wards": [
                 {"id": w.id, "ward_no": w.ward_no, "name_en": w.name_en, "name_ml": w.name_ml,
                  "delimitation_year": w.delimitation_year, "active": w.active, "site_code": w.site_code} for w in wards.get(l.id, [])]}
            for l in lsgis.get(d.code, [])]}
        for d in db.query(GeoDistrict).order_by(GeoDistrict.code)]}


GEO_COLUMNS = ["district_code", "lsgi_no", "lsgi_type", "lsgi_name_en", "lsgi_name_ml", "lgd_code", "ward_no",
               "ward_name_en", "ward_name_ml"]          # optional extra column: site_code (ward -> project site)


@router.post("/geo/upload")
async def upload_geo(file: UploadFile = File(...), p: Principal = Depends(require(*MANAGERS)),
                     db: Session = Depends(get_db)):
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    missing = [c for c in GEO_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(422, f"Missing columns: {', '.join(missing)}")
    n_l = n_w = 0
    errors = []
    for i, row in enumerate(reader, start=2):
        g = lambda k: (row.get(k) or "").strip()  # noqa: E731
        try:
            d, l = _pad(g("district_code"), 2), _pad(g("lsgi_no"), 3)
        except HTTPException as exc:
            errors.append({"row": i, "field": "district_code/lsgi_no", "message": exc.detail})
            continue
        if not db.get(GeoDistrict, d):
            errors.append({"row": i, "field": "district_code", "message": "unknown district"})
            continue
        ltype = g("lsgi_type").lower() or "gp"
        if ltype not in ("gp", "municipality", "corporation"):
            errors.append({"row": i, "field": "lsgi_type", "message": "gp, municipality or corporation"})
            continue
        if not g("lsgi_name_en"):
            errors.append({"row": i, "field": "lsgi_name_en", "message": "required"})
            continue
        lsgi = db.query(GeoLsgi).filter_by(district_code=d, lsgi_no=l).first()
        if not lsgi:
            lsgi = GeoLsgi(district_code=d, lsgi_no=l)
            db.add(lsgi)
            n_l += 1
        lsgi.lsgi_type, lsgi.name_en = ltype, g("lsgi_name_en")
        lsgi.name_ml, lsgi.lgd_code = g("lsgi_name_ml") or lsgi.name_ml, g("lgd_code") or lsgi.lgd_code
        db.flush()
        if not g("ward_no"):
            continue
        try:
            w = _pad(g("ward_no"), 3)
        except HTTPException as exc:
            errors.append({"row": i, "field": "ward_no", "message": exc.detail})
            continue
        ward = (db.query(GeoWard).filter(GeoWard.lsgi_id == lsgi.id, GeoWard.ward_no == w,
                                         GeoWard.active.isnot(False)).first())
        if not ward:
            ward = GeoWard(lsgi_id=lsgi.id, ward_no=w, active=True)
            db.add(ward)
            n_w += 1
        ward.name_en = g("ward_name_en") or ward.name_en or f"Ward {int(w)}"
        ward.name_ml = g("ward_name_ml") or ward.name_ml
        if g("site_code"):
            from .models import Site
            sc = g("site_code").upper()
            if db.get(Site, sc):
                ward.site_code = sc
            else:
                errors.append({"row": i, "field": "site_code", "message": "unknown site (ward saved without it)"})
        db.flush()
    # households issued before the ward was known get their ward now
    for hh in db.query(Household).filter(Household.code_scheme == "kl", Household.issued_ward_id.is_(None)):
        pc = ids.parse_household(hh.hh_id)
        wid = ward_id_for(db, pc["district"], pc["lsgi"], pc["ward"]) if pc else None
        if wid:
            hh.issued_ward_id = wid
            hh.current_ward_id = hh.current_ward_id or wid
    for hh in db.query(Household).filter(Household.code_scheme == "kl", Household.site_code.is_(None),
                                         Household.status == "active"):
        set_site_from_ward(db, hh)
    db.commit()
    return {"lsgis_added": n_l, "wards_added": n_w, "errors": errors}
