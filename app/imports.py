"""CSV imports for the household QR module: paper add-on sheets and NIO's app export.

Paper / office entry never sets a household location. NIO records are matched in this order:
(1) bottle code, (2) a household code written in any free-text field, (3) a PROPOSAL from GPS <= 30 m on the
same date (+ phone hash), which a person must confirm in the nio_proposed queue. Proposals are never
auto-confirmed.
"""
import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import config, ids
from . import profile as _P
from .db import get_db
from .ext_contacts import norm_mobile, save_whatsapp
from .households import (FIELD, SOURCE_KINDS, apply_nio_location, clean_symptoms, distance_m, find_or_issue,
                         link_bottle, resolve_bottle, resolve_code, save_addon, save_household_pii,
                         set_site_from_ward)
from .models import AddonResponse, Household, HouseholdPII, NioRecord, SampleLink, Setting, WaterSample
from .queues import close_issues, location_pending, nio_detail, open_issue
from .wash_survey import flag_duplicate
from .security import Principal, require

router = APIRouter(prefix="/api", tags=["imports"])

NIO_ROLES = ("admin", "coordinator", "scientist")
ADDON_COLUMNS = ["hh_code", "collected_on", "collector", "mode", "consent", "head_name", "phone", "whatsapp",
                 "house_name", "landmark", "members_total", "n_under5", "n_over60", "households_sharing", "sampled_source_kind",
                 "bottle_codes", "ill_2wk", "ill_count", "ill_symptoms", "workdays_lost", "schooldays_lost",
                 "nio_record_ref"]
PROPOSE_M = 30.0


async def _read(file: UploadFile) -> str:
    """CSV text from an uploaded CSV, or from the first sheet of an .xlsx (e.g. a Google Forms download)."""
    raw = await file.read(5_000_001)
    if len(raw) > 5_000_000:
        raise HTTPException(413, "File too large (5 MB maximum).")
    if raw[:2] == b"PK":                     # xlsx is a zip file
        import openpyxl
        try:
            ws = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        except Exception:
            raise HTTPException(400, "Could not read this Excel file; save it as CSV UTF-8 and upload again.")
        out = io.StringIO()
        w = csv.writer(out)
        for r in ws.iter_rows(values_only=True):
            w.writerow(["" if v is None else (v.isoformat(sep=" ") if hasattr(v, "isoformat") else v) for v in r])
        return out.getvalue()
    return raw.decode("utf-8-sig")


# ------------------------------------------------------------------ add-on CSV (brief 8.1)

def _yes(v: str):
    v = (v or "").strip().lower()
    if v in ("", None):
        return None
    if v in ("1", "yes", "y", "true"):
        return True
    if v in ("0", "no", "n", "false"):
        return False
    raise ValueError("use 1 or 0")


def _int(v: str, hi: int):
    v = (v or "").strip()
    if not v:
        return None
    if not v.isdigit() or int(v) > hi:
        raise ValueError(f"a whole number 0-{hi}")
    return int(v)


@router.post("/import/addon")
async def import_addon(file: UploadFile = File(...), p: Principal = Depends(require(*FIELD)),
                       db: Session = Depends(get_db)):
    reader = csv.DictReader(io.StringIO(await _read(file)))
    missing = [c for c in ("hh_code", "collected_on") if c not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(422, f"Missing columns: {', '.join(missing)}")
    inserted = updated = 0
    errors = []
    for i, row in enumerate(reader, start=2):
        g = lambda k: (row.get(k) or "").strip()  # noqa: E731
        if not any(g(c) for c in ADDON_COLUMNS):
            continue
        row_err = []

        def err(field, msg):
            row_err.append({"row": i, "field": field, "message": msg})

        code, kind = resolve_code(g("hh_code"))
        hh = None
        if kind == "invalid":
            err("hh_code", "not a valid household code (check the digits)")
        else:
            hh = find_or_issue(db, code, kind)
            if not hh:
                err("hh_code", "household code not issued" if kind == "kl" else "legacy household not on record")
        try:
            on = date.fromisoformat(g("collected_on"))
        except ValueError:
            on = None
            err("collected_on", "date as YYYY-MM-DD")
        mode = g("mode").lower() or "csv"
        if mode not in ("paper", "csv", "phone"):
            err("mode", "paper, csv or phone")
        vals = {"collected_on": on}
        for k, hi in (("members_total", 100), ("n_under5", 50), ("n_over60", 50), ("households_sharing", 500),
                      ("ill_count", 100), ("workdays_lost", 1000), ("schooldays_lost", 1000)):
            try:
                vals[k] = _int(g(k), hi)
            except ValueError as exc:
                err(k, str(exc))
        for k in ("consent", "ill_2wk"):
            try:
                vals[k] = _yes(g(k))
            except ValueError as exc:
                err(k, str(exc))
        if vals.get("consent") is None and not any(e["field"] == "consent" for e in row_err):
            err("consent", "required: 1 (yes) or 0 (no)")
        try:
            vals["ill_symptoms"] = clean_symptoms(g("ill_symptoms"))
        except ValueError as exc:
            err("ill_symptoms", str(exc))
        sk = g("sampled_source_kind")
        if sk and sk not in SOURCE_KINDS:
            err("sampled_source_kind", f"one of {', '.join(SOURCE_KINDS)}")
        vals["sampled_source_kind"] = sk or None
        vals["nio_record_ref"] = g("nio_record_ref") or None
        bottles = []
        for b in g("bottle_codes").split():
            bc, bk = resolve_bottle(b)
            if bk == "invalid":
                err("bottle_codes", f"not a valid bottle code: {b}")
            else:
                bottles.append(bc)
        if len(g("phone")) > 15:
            err("phone", "at most 15 characters")
        wa = g("whatsapp")
        if wa.lower() == "same":                 # WhatsApp is on the phone number above
            wa = g("phone")
        if wa and not norm_mobile(wa):
            err("whatsapp", "10-digit mobile number, or 'same' to use the phone number")
        if row_err:
            errors.extend(row_err)
            continue
        collector = g("collector") or p.username
        if hh.status in (None, "issued", "inactive"):       # visited: active, but no location from paper
            hh.status, hh.activated_at = "active", hh.activated_at or datetime.utcnow()
            hh.code_scheme = hh.code_scheme or kind
        set_site_from_ward(db, hh)
        if location_pending(hh):
            open_issue(db, "location_pending", hh.hh_id, {"since": on.isoformat(), "from": "paper"})
        if vals["consent"] is not False:
            save_household_pii(db, hh.hh_id, head_name=g("head_name"), phone=g("phone"),
                               house_name=g("house_name"), landmark=g("landmark"))
            if wa:
                save_whatsapp(db, hh.hh_id, wa, True)
        _, created = save_addon(db, hh.hh_id, vals, mode, collector)
        inserted += created
        updated += not created
        for bc in bottles:
            link_bottle(db, hh, bc, "this_house", "csv", p.username, sk or None, collected_on=on)
        if vals["nio_record_ref"]:
            rec = db.get(NioRecord, vals["nio_record_ref"])
            if rec and rec.match_status != "matched":
                apply_nio_match(db, rec, hh, reason="add-on reference", by=p.username)
        db.flush()
    db.commit()
    return {"inserted": inserted, "updated": updated, "errors": errors}


# ------------------------------------------------------------------ NIO export

NIO_DEFAULT_MAP = {"id": "id", "date": "date", "time": "time", "lat": "latitude", "lon": "longitude",
                   "bottle": "sample_id", "remarks": "remarks", "phone": "phone"}
NIO_GUESSES = {
    "id": ["id", "record_id", "_id", "instanceid", "key", "uuid", "_uuid", "timestamp"],
    "date": ["date", "collected_on", "sample_date", "collection_date", "today"],
    "time": ["time", "sample_time", "collection_time"],
    "lat": ["latitude", "lat", "gps_lat", "_gps_latitude", "y"],
    "lon": ["longitude", "lon", "lng", "long", "gps_lon", "_gps_longitude", "x"],
    "bottle": ["sample_id", "bottle_code", "bottle", "barcode", "bottle_id", "sample_code"],
    "remarks": ["remarks", "remark", "notes", "comments"],
    "phone": ["phone", "mobile", "phone_no", "contact"],
}
PRIVATE_COL = re.compile(r"(name|phone|mobile|contact|aadhaar|address)", re.I)
PLACE_COL = re.compile(r"(ward|site|village|place|lsgi|panchayat|location|area)\s*name", re.I)   # place names are not PII
BOTTLE_IN_TEXT = re.compile(r"\bW[\s\-]?\d{2}[\s\-]?\d{6}[\s\-]?\d\b", re.I)


def _private(col: str) -> bool:
    return bool(PRIVATE_COL.search(col)) and not PLACE_COL.search(col)
PHONE_IN_TEXT = re.compile(r"(?<![\dA-Za-z.])" + _P.phone_text_regex() + r"(?!\d)")   # Indian mobiles in free text
HH_IN_TEXT = ids.HH_IN_TEXT   # the deployment's household code (profile geography.household_code.prefix)
LEGACY_IN_TEXT = re.compile(r"\b[A-Z]{2,5}-\d{3,4}\b")
SETTING_KEY = "nio_column_map"


def nio_mapping(db: Session) -> dict:
    row = db.get(Setting, SETTING_KEY)
    m = dict(NIO_DEFAULT_MAP)
    if row and row.value:
        try:
            m.update({k: v for k, v in json.loads(row.value).items() if k in NIO_DEFAULT_MAP and v})
        except ValueError:
            pass
    return m


def phone_hash(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")[-10:]
    if len(digits) < 6:
        return None
    return hashlib.sha256((config.SECRET_KEY + ":" + digits).encode()).hexdigest()[:32]


def _parse_dt(d: str, t: str) -> datetime | None:
    d, t = (d or "").strip(), (t or "").strip()
    if not d:
        return None
    day = None
    if "T" in d or (" " in d and ":" in d):
        try:
            return datetime.fromisoformat(d.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            d = d.split("T")[0].split(" ")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            day = datetime.strptime(d, fmt).date()
            break
        except ValueError:
            continue
    if not day:
        return None
    tm = time(0, 0)
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p"):
        try:
            tm = datetime.strptime(t, fmt).time()
            break
        except ValueError:
            continue
    return datetime.combine(day, tm)


def _f(v):
    try:
        return float(v) if (v or "").strip() else None
    except ValueError:
        return None


def apply_nio_match(db: Session, rec: NioRecord, hh: Household, reason: str, by: str | None = None,
                    sample: WaterSample | None = None, score: float = 1.0):
    """Confirmed match: record -> household (and sample); NIO coordinates fill a missing phone location."""
    if sample is None and rec.bottle_code:
        sample = db.get(WaterSample, rec.bottle_code)
    rec.match_status, rec.matched_hh_id, rec.match_score, rec.match_reason = "matched", hh.hh_id, score, reason[:120]
    if sample is not None:
        rec.matched_sample_id = sample.sample_id
        sample.nio_record_id, sample.nio_lat, sample.nio_lon = rec.nio_id, rec.lat, rec.lon
        if sample.collected_on is None and rec.collected_at:
            sample.collected_on = rec.collected_at.date()
        if not db.query(SampleLink).filter_by(sample_id=sample.sample_id, hh_id=hh.hh_id).first():
            link_bottle(db, hh, sample.sample_id, "this_house", "nio_match", by)
    db.flush()
    apply_nio_location(db, hh, rec.lat, rec.lon, rec.nio_id)
    close_issues(db, "nio_unmatched", rec.nio_id, by or "system")
    close_issues(db, "nio_proposed", rec.nio_id, by or "system")
    flag_duplicate(db, rec)


def _hh_for_sample(db: Session, sample: WaterSample) -> Household | None:
    if sample.hh_id:
        return db.get(Household, sample.hh_id)
    links = db.query(SampleLink).filter(SampleLink.sample_id == sample.sample_id, SampleLink.hh_id.isnot(None)).all()
    links.sort(key=lambda l: l.scope != "this_house")
    return db.get(Household, links[0].hh_id) if links else None


def _hh_in_text(db: Session, row: dict) -> Household | None:
    for v in row.values():
        if not isinstance(v, str):
            continue
        for m in HH_IN_TEXT.findall(v):
            code, kind = resolve_code(m)
            if kind == "kl":
                hh = find_or_issue(db, code, kind)
                if hh:
                    return hh
        for m in LEGACY_IN_TEXT.findall(v.upper()):
            hh = db.get(Household, m)
            if hh:
                return hh
    return None


from . import profile as _profile  # noqa: E402
IST = _profile.tz()   # the deployment's local time zone (name kept for existing callers)


def _local_date(dt):
    """Calendar date in Kerala. Stored times are UTC (naive = UTC); field dates (NIO, paper) are local dates."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).date()


def _same_day(db: Session, hh: Household, day: date) -> bool:
    for dt in (hh.located_at, hh.activated_at):
        if dt and _local_date(dt) == day:
            return True
    return db.query(AddonResponse).filter_by(hh_id=hh.hh_id, collected_on=day).first() is not None


def _propose(db: Session, rec: NioRecord):
    """Best household within 30 m with activity on the same date (+ phone hash). A proposal only."""
    if rec.collected_at is None:
        return None
    day = rec.collected_at.date()
    best = None
    phones = {}
    if rec.phone_hash:
        phones = {hp.hh_id: phone_hash(hp.phone) for hp in db.query(HouseholdPII).filter(HouseholdPII.phone.isnot(None))}
    cands = db.query(Household).filter(Household.lat.isnot(None), Household.location_source == "phone")
    for hh in cands:
        if rec.lat is None or rec.lon is None:
            break
        d = distance_m(rec.lat, rec.lon, hh.lat, hh.lon)
        if d > PROPOSE_M or not _same_day(db, hh, day):
            continue
        phone_ok = bool(rec.phone_hash) and phones.get(hh.hh_id) == rec.phone_hash
        score = round(0.5 * (1 - d / PROPOSE_M) + (0.5 if phone_ok else 0.25), 3)
        if best is None or score > best[1]:
            best = (hh, score, d, phone_ok)
    if best is None and rec.phone_hash:      # phone hash and same date, no usable GPS
        for hh_id, h in phones.items():
            hh = db.get(Household, hh_id)
            if h == rec.phone_hash and hh and _same_day(db, hh, day):
                best = (hh, 0.6, None, True)
                break
    return best


@router.post("/import/nio")
async def import_nio(file: UploadFile = File(...), p: Principal = Depends(require(*NIO_ROLES)),
                     db: Session = Depends(get_db)):
    reader = csv.DictReader(io.StringIO(await _read(file)))
    headers = reader.fieldnames or []
    key = lambda h: re.sub(r"[^a-z0-9]+", "_", (h or "").strip().lower()).strip("_")  # noqa: E731  "Sample ID" -> sample_id
    lower = {key(h): h for h in headers}
    mapping = nio_mapping(db)
    col = {}
    for field, name in mapping.items():
        if name and key(name) in lower:
            col[field] = lower[key(name)]
        else:
            col[field] = next((lower[g] for g in NIO_GUESSES[field] if g in lower), None)
    counts = {"inserted": 0, "updated": 0, "matched": 0, "proposed": 0, "unmatched": 0, "columns": col}
    seen = []
    for row in reader:
        g = lambda k: (row.get(col[k]) or "").strip() if col.get(k) else ""  # noqa: E731
        # NIO's raw row without names or phones: drop private columns (incl. the mapped phone column) and blank
        # out mobile numbers typed into free text
        raw = {k: (PHONE_IN_TEXT.sub("[phone removed]", v) if isinstance(v, str) else v) for k, v in row.items()
               if k and not _private(k) and k != col.get("phone")}
        nio_id = g("id") or "row-" + hashlib.sha1(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:24]
        nio_id = nio_id[:64]
        rec = db.get(NioRecord, nio_id)
        if rec is None:
            rec = NioRecord(nio_id=nio_id, match_status="unmatched")
            db.add(rec)
            counts["inserted"] += 1
        else:
            counts["updated"] += 1
        seen.append(rec)
        rec.raw = raw
        rec.collected_at = _parse_dt(g("date"), g("time"))
        rec.lat, rec.lon = _f(g("lat")), _f(g("lon"))
        rec.phone_hash = phone_hash(g("phone")) if col.get("phone") else None
        bcode, bkind = resolve_bottle(g("bottle"))
        rec.bottle_code = bcode if bkind != "invalid" and g("bottle") else None
        if g("bottle") and bkind == "invalid":       # typed with a mistake: the check digit caught it
            open_issue(db, "bad_code", g("bottle")[:40], {"nio_id": nio_id, "field": col.get("bottle"),
                                                          "note": "Sample ID in NIO's record is not a valid bottle code"})
        if not rec.bottle_code:                  # NIO's form has no bottle field: look for a W code typed in any text
            for v in raw.values():
                m = BOTTLE_IN_TEXT.search(v) if isinstance(v, str) else None
                if m and resolve_bottle(m.group(0))[1] == "w":
                    rec.bottle_code = resolve_bottle(m.group(0))[0]
                    break
        db.flush()
        if rec.match_status == "matched":
            counts["matched"] += 1
            continue
        # (1) bottle code
        sample = None
        if rec.bottle_code:
            sample = db.get(WaterSample, rec.bottle_code)
            if sample is None and bkind == "w":
                sample = WaterSample(sample_id=rec.bottle_code, bottle_code=rec.bottle_code, site_code=None,
                                     collected_on=rec.collected_at.date() if rec.collected_at else None)
                db.add(sample)
                db.flush()
                from .households import bottle_issued
                if not bottle_issued(db, rec.bottle_code):
                    open_issue(db, "unknown_bottle", rec.bottle_code, {"nio_id": rec.nio_id})
            if sample is not None:
                sample.nio_record_id, sample.nio_lat, sample.nio_lon = rec.nio_id, rec.lat, rec.lon
                rec.matched_sample_id = sample.sample_id
                hh = _hh_for_sample(db, sample)
                if hh:
                    apply_nio_match(db, rec, hh, "bottle code", p.username, sample)
                    counts["matched"] += 1
                    continue
        # (2) household code in any text field
        hh = _hh_in_text(db, row)
        if hh:
            apply_nio_match(db, rec, hh, "household code in text", p.username, sample, score=0.95)
            counts["matched"] += 1
            continue
        # (3) proposal by GPS + same date (+ phone)
        best = _propose(db, rec)
        if best:
            hh, score, d, phone_ok = best
            rec.match_status, rec.matched_hh_id, rec.match_score = "proposed", hh.hh_id, score
            rec.match_reason = (f"GPS {round(d)} m, same date" if d is not None else "same date") + \
                               (", phone matches" if phone_ok else "")
            close_issues(db, "nio_unmatched", rec.nio_id, "system")
            open_issue(db, "nio_proposed", rec.nio_id, {
                **nio_detail(rec), "hh_id": hh.hh_id, "distance_m": round(d) if d is not None else None,
                "date": rec.collected_at.date().isoformat(), "phone_match": phone_ok})
            counts["proposed"] += 1
            continue
        rec.match_status, rec.matched_hh_id, rec.match_score, rec.match_reason = "unmatched", None, None, None
        open_issue(db, "nio_unmatched", rec.nio_id, nio_detail(rec))
        counts["unmatched"] += 1
    # a record whose bottle already has a MAGICS full survey is kept but marked, so analysis counts the home once
    counts["duplicates_of_magics"] = sum(1 for rec in seen if flag_duplicate(db, rec))
    db.commit()
    return counts


class NioMapping(BaseModel):
    id: str | None = None
    date: str | None = None
    time: str | None = None
    lat: str | None = None
    lon: str | None = None
    bottle: str | None = None
    remarks: str | None = None
    phone: str | None = None


@router.get("/admin/settings/nio-mapping")
def get_nio_mapping(p: Principal = Depends(require(*NIO_ROLES)), db: Session = Depends(get_db)):
    return {"mapping": nio_mapping(db), "defaults": NIO_DEFAULT_MAP}


@router.post("/admin/settings/nio-mapping")
def set_nio_mapping(body: NioMapping, p: Principal = Depends(require("admin", "coordinator")),
                    db: Session = Depends(get_db)):
    m = {k: v.strip() for k, v in body.model_dump().items() if v and v.strip() and v.strip() != NIO_DEFAULT_MAP[k]}
    value = json.dumps(m, separators=(",", ":"))
    if len(value) > 200:
        raise HTTPException(422, "Column names too long (200 characters in all, beyond the defaults).")
    db.merge(Setting(key=SETTING_KEY, value=value))
    db.commit()
    return {"ok": True, "mapping": nio_mapping(db)}
