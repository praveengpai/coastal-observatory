import re
"""Camp station import: registration register + per-counter findings (docs/WAVE2_BRIEF.md, docs/SCAN_TO_EXCEL.md).

  POST /api/camp/{camp_id}/import/registration        registration register -> camp_casesheet, person, household link
  POST /api/camp/{camp_id}/import/station/{key}       one counter's sheet rows -> station_record (?dry_run=1 saves nothing)
  GET  /api/camp/{camp_id}/summary                    counts per counter, referrals, abnormal findings (counts only)
  GET  /api/camp/{camp_id}/followup                   referred patients with phone/household/ward (PII roles only)
  GET  /api/camp/templates/{key}.csv | .xlsx          upload templates (xlsx has dropdowns)
  GET  /api/station-import/camps                      camps the user can see (for the page)
  GET  /station-import                                the page

Station rows are keyed idempotently: station_record.instance_id = stn:<camp_id>:<op 3 digits>:<key>. Findings for an
OP that is not yet registered are saved (person_id blank) with a warning and an unlinked_casesheet issue; the
registration upload that follows links them. Counter sheets carry OP numbers and findings, never names.
"""
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Session

from . import ids
from .db import Base, get_db
from .households import attach_person, display, find_or_issue, household_issued, next_person_id, resolve_code
from .models import (GeoLsgi, Camp, CampCasesheet, CasesheetPII, DataIssue, GeoWard, Household, Person, PersonPII,
                     StationRecord)
from .onboarding_models import OnbEvent
from .onboarding_scope import hh_ward, ward_scope
from .queues import close_issues, open_issue
from .security import Principal, current_user, require
from .station_check import FileProblem, check_registration_file, check_station_file, read_table
from .station_spec import KEYS, STATIONS, TYPED, TYPED_COLUMNS, refer_flag
from .station_templates import TEMPLATE_KEYS, build_csv, build_xlsx, filename

router = APIRouter(tags=["station-import"])

IMPORT_ROLES = ("admin", "coordinator", "doctor")
WEB = Path(__file__).resolve().parent.parent / "web"
UNREG_REASON = "station_data_without_registration"


class CasesheetExtra(Base):
    """Registration-register columns with no home on camp_casesheet. Phone/remarks are personal: PII roles only."""
    __tablename__ = "casesheet_extra"
    casesheet_id = Column(Integer, ForeignKey("camp_casesheet.id"), primary_key=True)
    whatsapp = Column(String(15))
    ward_no = Column(String(3))
    remarks = Column(Text)


# ------------------------------------------------------------------ helpers

def _camp(db: Session, camp_id: str, p: Principal) -> Camp:
    camp = db.get(Camp, camp_id.strip().upper())
    if not camp:
        raise HTTPException(404, "Unknown camp ID.")
    if camp.site_code and not p.can_see_site(camp.site_code):
        raise HTTPException(403, "This camp is outside your sites.")
    return camp


def _iid(camp_id: str, op: int, key: str) -> str:
    return f"stn:{camp_id}:{op:03d}:{key}"


def _registered(cs: CampCasesheet | None, pii_ids: set) -> bool:
    return bool(cs and (cs.person_id or cs.id in pii_ids))


def _pii_ids(db: Session, camp_id: str) -> set:
    return {i for (i,) in db.query(CasesheetPII.casesheet_id).join(CampCasesheet, CampCasesheet.id == CasesheetPII.casesheet_id)
            .filter(CampCasesheet.camp_id == camp_id)}


async def _results(file: UploadFile, kind: str, camp_id: str):
    raw = await file.read(5_000_001)
    try:
        header, rows = read_table(raw)
        if kind == "registration":
            return check_registration_file(header, rows, camp_id)
        return check_station_file(kind, header, rows, camp_id)
    except FileProblem as exc:
        raise HTTPException(422, str(exc))


def _report(camp_id, key, dry, results, file_warn, counts):
    errors = [e for r in results for e in r["errors"]]
    warnings = file_warn + [w for r in results for w in r["warnings"]]
    preview = []
    for r in results:
        status = "error" if r["errors"] else "skipped" if r["skipped"] else "warning" if r["warnings"] else "ok"
        preview.append({"row": r["row"], "op_no": r["op_no"], "status": status, "values": r["values"]})
    return {"camp_id": camp_id, "kind": key, "dry_run": dry, "rows": len(results), **counts,
            "warnings": warnings, "errors": errors, "preview": preview}


# ------------------------------------------------------------------ registration

def expand_short_code(db, camp_id: str, text: str) -> str:
    """The camp register records only the LAST 7 DIGITS of the household code (ward's last 2 digits + house 4 +
    check digit). Rebuild the full code from the camp's panchayat: KL + district + LSGI + '0' + those 7 digits.
    Anything else is returned unchanged."""
    t = re.sub(r"[\s\-]", "", text or "")
    if not re.fullmatch(r"\d{7}", t):
        return text
    try:
        from .onboarding_models import OnbEvent
        ev = db.get(OnbEvent, camp_id)
        lsgi = db.get(GeoLsgi, ev.lsgi_ids[0]) if ev and ev.lsgi_ids else None
    except Exception:            # onboarding module not present
        lsgi = None
    return f"{ids.PREFIX}{lsgi.district_code}{lsgi.lsgi_no}0{t}" if lsgi else text


def _house(db, code_text, dry, camp_id=None):
    """(household | 'issued' | None, warning text | None). A dry run never creates the household row."""
    if camp_id:
        code_text = expand_short_code(db, camp_id, code_text)
    code, kind = resolve_code(code_text)
    if kind == "invalid":
        return None, "household code is not valid (check the digits): row saved without a household link"
    hh = db.get(Household, code)
    if hh:
        return hh, None
    if kind == "kl" and household_issued(db, code):
        return ("issued" if dry else find_or_issue(db, code, kind)), None
    return None, "household code is not on record: row saved without a household link"


@router.post("/api/camp/{camp_id}/import/registration")
async def import_registration(camp_id: str, dry_run: int = 0, file: UploadFile = File(...),
                              p: Principal = Depends(require(*IMPORT_ROLES)), db: Session = Depends(get_db)):
    camp = _camp(db, camp_id, p)
    results, file_warn = await _results(file, "registration", camp.camp_id)
    inserted = updated = 0
    pii_ids = _pii_ids(db, camp.camp_id)
    for r in results:
        if r["errors"]:
            continue
        v, op = r["values"], r["op_no"]
        cs = db.query(CampCasesheet).filter_by(camp_id=camp.camp_id, op_no=op).first()
        hh = None
        if v.get("hh_code"):
            hh, why = _house(db, v["hh_code"], bool(dry_run), camp.camp_id)
            if why:
                r["warnings"].append({"row": r["row"], "field": "hh_code", "message": why})
        if _registered(cs, pii_ids):
            updated += 1
        else:
            inserted += 1          # new, or a stub made when this OP's findings arrived first
        if dry_run:
            continue
        if not cs:
            cs = CampCasesheet(camp_id=camp.camp_id, op_no=op, registered_at=datetime.utcnow(), link_status="unlinked")
            db.add(cs)
            db.flush()
        cs.registered_at = cs.registered_at or datetime.utcnow()
        if "age" in v:
            cs.age = v["age"]
        if "sex" in v:
            cs.sex = v["sex"]
        pii = db.get(CasesheetPII, cs.id) or CasesheetPII(casesheet_id=cs.id)
        for k in ("name", "phone"):
            if k in v:
                setattr(pii, k, v[k])
        db.add(pii)
        ex = db.get(CasesheetExtra, cs.id) or CasesheetExtra(casesheet_id=cs.id)
        for k in ("whatsapp", "ward_no", "remarks"):
            if k in v:
                setattr(ex, k, v[k])
        db.add(ex)
        person = db.get(Person, cs.person_id) if cs.person_id else None
        if not person:
            person = Person(person_id=next_person_id(db), site_code=camp.site_code, age=cs.age, sex=cs.sex,
                            registered_on=camp.camp_date or date.today())
            db.add(person)
            db.flush()
            cs.person_id = person.person_id
            if cs.link_status == "unlinked":
                cs.link_status = "person"
        else:
            if "age" in v:
                person.age = v["age"]
            if "sex" in v:
                person.sex = v["sex"]
        ppii = db.get(PersonPII, person.person_id) or PersonPII(person_id=person.person_id)
        for k in ("name", "phone"):
            if k in v:
                setattr(ppii, k, v[k])
        db.add(ppii)
        if isinstance(hh, Household):
            attach_person(db, person, hh, None, p.username)
            cs.linked_hh_id, cs.link_status = hh.hh_id, "household"
        # station findings uploaded before registration now have a person
        for sr in db.query(StationRecord).filter(StationRecord.camp_id == camp.camp_id,
                                                 StationRecord.instance_id.like(f"stn:{camp.camp_id}:{op:03d}:%")):
            sr.person_id, sr.age = person.person_id, cs.age
        for row in db.query(DataIssue).filter_by(kind="unlinked_casesheet", ref=f"{camp.camp_id}/{op:03d}",
                                                 status="open"):
            if (row.detail or {}).get("reason") == UNREG_REASON:
                close_issues(db, "unlinked_casesheet", row.ref, p.username)
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return _report(camp.camp_id, "registration", bool(dry_run), results, file_warn,
                   {"inserted": inserted, "updated": updated, "skipped": 0})


# ------------------------------------------------------------------ station import

def _apply_values(rec: StationRecord, key: str, vals: dict):
    for col in TYPED_COLUMNS.get(key, ()):
        setattr(rec, col, None)
    typed = TYPED.get(key, {})
    data = {}
    for name, v in vals.items():
        if name in typed:
            setattr(rec, typed[name], v)
        else:
            data[name] = v
    if key == "vitals" and "weight_kg" in vals and "height_cm" in vals:
        rec.bmi = round(vals["weight_kg"] / (vals["height_cm"] / 100) ** 2, 1)
    rec.data = data
    flag = refer_flag(key, vals)
    rec.referral = key if flag else None
    rec.followup = True if flag else None


@router.post("/api/camp/{camp_id}/import/station/{key}")
async def import_station(camp_id: str, key: str, dry_run: int = 0, file: UploadFile = File(...),
                         p: Principal = Depends(require(*IMPORT_ROLES)), db: Session = Depends(get_db)):
    if key not in STATIONS:
        raise HTTPException(404, f"Unknown counter '{key}'. Use one of: {', '.join(KEYS)}.")
    camp = _camp(db, camp_id, p)
    results, file_warn = await _results(file, key, camp.camp_id)
    sheets = {c.op_no: c for c in db.query(CampCasesheet).filter_by(camp_id=camp.camp_id)}
    pii_ids = _pii_ids(db, camp.camp_id)
    inserted = updated = skipped = 0
    for r in results:
        if r["errors"]:
            continue
        if r["skipped"]:
            skipped += 1
            continue
        op, vals = r["op_no"], r["values"]
        cs = sheets.get(op)
        if not _registered(cs, pii_ids):
            r["warnings"].append({"row": r["row"], "field": "op_no", "message":
                                  f"OP {op:03d} is not in the registration register yet: saved, and it will link when "
                                  "registration is uploaded"})
            if not dry_run:
                if not cs:
                    cs = CampCasesheet(camp_id=camp.camp_id, op_no=op, registered_at=None, link_status="unlinked")
                    db.add(cs)
                    db.flush()
                    sheets[op] = cs
                open_issue(db, "unlinked_casesheet", f"{camp.camp_id}/{op:03d}",
                           {"camp_id": camp.camp_id, "op_no": op, "person_id": None, "reason": UNREG_REASON})
        iid = _iid(camp.camp_id, op, key)
        rec = db.get(StationRecord, iid)
        if rec:
            updated += 1
        else:
            inserted += 1
        if dry_run:
            continue
        if not rec:
            rec = StationRecord(instance_id=iid, person_id="", site_code=camp.site_code or "", camp_id=camp.camp_id,
                                station=key)
            db.add(rec)
        rec.person_id = (cs.person_id if cs and cs.person_id else "")
        rec.age = cs.age if cs else None
        rec.collected_on = camp.camp_date or date.today()
        _apply_values(rec, key, {k: v for k, v in vals.items() if k not in ("sheet_no", "row_no", "remarks")})
        rec.data = {**rec.data, "op_no": op, "src": "station_import", **{k: vals[k] for k in ("sheet_no", "row_no", "remarks") if k in vals}}
    if dry_run:
        db.rollback()
    else:
        db.commit()
    return _report(camp.camp_id, key, bool(dry_run), results, file_warn,
                   {"inserted": inserted, "updated": updated, "skipped": skipped})


# ------------------------------------------------------------------ summary + follow-up

def _abnormal(rec: StationRecord) -> list[tuple[str, str]]:
    d, out = rec.data or {}, []
    if rec.station == "ecg" and d.get("ecg_result") == "abnormal":
        out.append(("ecg_abnormal", "ECG abnormal"))
    if rec.station == "vitals":
        if (rec.sbp or 0) >= 140 or (rec.dbp or 0) >= 90:
            out.append(("high_bp", f"BP {rec.sbp:g}/{rec.dbp:g}" if rec.sbp and rec.dbp else "high BP"))
        if (rec.glucose or 0) >= 200:
            out.append(("rbs_ge_200", f"RBS {rec.glucose:g}"))
    if rec.station == "eye" and rec.cataract in ("r", "l", "both"):
        out.append(("cataract", f"cataract ({rec.cataract})"))
    if rec.station == "dementia" and rec.minicog is not None and rec.minicog <= 2:
        out.append(("minicog_le_2", f"Mini-Cog {rec.minicog}"))
    if rec.station == "fall" and d.get("fall_risk") == "high":
        out.append(("high_fall_risk", "high fall risk"))
    return out


ABNORMAL_KEYS = ("ecg_abnormal", "high_bp", "rbs_ge_200", "cataract", "minicog_le_2", "high_fall_risk")


def _records(db: Session, camp_id: str) -> list[StationRecord]:
    return db.query(StationRecord).filter(StationRecord.camp_id == camp_id, StationRecord.station.in_(KEYS),
                                          StationRecord.instance_id.like("stn:%")).all()


@router.get("/api/camp/{camp_id}/summary")
def camp_summary(camp_id: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    camp = _camp(db, camp_id, p)
    recs = _records(db, camp.camp_id)
    sheets = db.query(CampCasesheet).filter_by(camp_id=camp.camp_id).all()
    pii_ids = _pii_ids(db, camp.camp_id)
    reg_ops = {c.op_no for c in sheets if _registered(c, pii_ids)}
    counters = {k: {"label": STATIONS[k]["label"], "records": 0, "referrals": 0} for k in KEYS}
    abn = {k: set() for k in ABNORMAL_KEYS}
    referred, ops, unreg = set(), set(), set()
    for r in recs:
        op = (r.data or {}).get("op_no")
        counters[r.station]["records"] += 1
        ops.add(op)
        if op not in reg_ops:
            unreg.add(op)
        if r.referral:
            counters[r.station]["referrals"] += 1
            referred.add(op)
        for code, _ in _abnormal(r):
            abn[code].add(op)
    out = {"camp_id": camp.camp_id, "name": camp.name,
           "registered": len(reg_ops), "patients_with_findings": len(ops),
           "unregistered_ops_with_findings": len(unreg), "counters": counters,
           "referrals": {"patients": len(referred), "records": sum(c["referrals"] for c in counters.values())},
           "abnormal": {k: len(v) for k, v in abn.items()},
           "open_issues": db.query(DataIssue).filter(DataIssue.kind == "unlinked_casesheet",
                                                     DataIssue.status == "open",
                                                     DataIssue.ref.like(f"{camp.camp_id}/%")).count()}
    if p.pii and ward_scope(db, p) is None:   # OP numbers per finding identify people once joined to the register;
        # an ASHA on the roster (ward-scoped) gets her own wards' patients from /followup instead of camp-wide lists
        out["abnormal_ops"] = {k: sorted(v) for k, v in abn.items()}
        out["referred_ops"] = sorted(referred)
        out["unregistered_ops"] = sorted(unreg)
    return out


@router.get("/api/camp/{camp_id}/followup")
def camp_followup(camp_id: str, include_abnormal: int = 0, p: Principal = Depends(current_user),
                  db: Session = Depends(get_db)):
    if not p.pii:
        raise HTTPException(403, "Your role cannot see names and phone numbers.")
    camp = _camp(db, camp_id, p)
    scope = ward_scope(db, p)           # an ASHA on the roster sees only patients of her wards
    sheets = {c.op_no: c for c in db.query(CampCasesheet).filter_by(camp_id=camp.camp_id)}
    by_op: dict[int, dict] = {}
    for r in sorted(_records(db, camp.camp_id), key=lambda x: STATIONS[x.station]["label"]):
        op = (r.data or {}).get("op_no")
        reasons = []
        if r.referral:
            reasons.append(f"{STATIONS[r.station]['label']} referral")
        if r.referral or include_abnormal:
            reasons += [t for _, t in _abnormal(r)]
        if not reasons:
            continue
        e = by_op.setdefault(op, {"counters": [], "reasons": []})
        e["counters"].append(r.station)
        e["reasons"] += reasons
    rows = []
    for op in sorted(by_op):
        cs = sheets.get(op)
        pii = db.get(CasesheetPII, cs.id) if cs else None
        person = db.get(Person, cs.person_id) if cs and cs.person_id else None
        ppii = db.get(PersonPII, person.person_id) if person else None
        ex = db.get(CasesheetExtra, cs.id) if cs else None
        hh_id = (cs.linked_hh_id if cs else None) or (person.hh_id if person else None)
        ward = ex.ward_no if ex and ex.ward_no else None
        if not ward and hh_id and ids.parse_household(hh_id):
            ward = str(int(ids.parse_household(hh_id)["ward"]))
        if scope is not None and _row_ward_id(db, camp, hh_id, ex.ward_no if ex else None) not in scope:
            continue
        rows.append({"op_no": op, "registered": bool(cs and (cs.person_id or pii)),
                     "name": (pii.name if pii and pii.name else ppii.name if ppii else None),
                     "phone": (pii.phone if pii and pii.phone else ppii.phone if ppii else None),
                     "whatsapp": ex.whatsapp if ex else None, "age": cs.age if cs else None,
                     "sex": cs.sex if cs else None, "household": display(hh_id) if hh_id else None,
                     "ward_no": ward, "counters": by_op[op]["counters"], "reasons": by_op[op]["reasons"]})
    return {"camp_id": camp.camp_id, "count": len(rows), "rows": rows}


def _row_ward_id(db: Session, camp: Camp, hh_id: str | None, ward_no: str | None) -> int | None:
    """geo_ward id of a follow-up row: the linked household's ward, else the register's ward number within the
    camp's single LSGI (onboarding registry) or the camp's own ward. None when it cannot be told."""
    if hh_id:
        hh = db.get(Household, hh_id)
        if hh is not None and hh_ward(hh):
            return hh_ward(hh)
    if not ward_no or not str(ward_no).strip().isdigit():
        return None
    ev = db.get(OnbEvent, camp.camp_id)
    lsgi_ids = list(ev.lsgi_ids or []) if ev else []
    if len(lsgi_ids) != 1 and camp.ward_id:
        w = db.get(GeoWard, camp.ward_id)
        lsgi_ids = [w.lsgi_id] if w else []
    if len(lsgi_ids) != 1:
        return None
    w = (db.query(GeoWard).filter(GeoWard.lsgi_id == lsgi_ids[0], GeoWard.ward_no == f"{int(ward_no):03d}",
                                  GeoWard.active.isnot(False)).first())
    return w.id if w else None


# ------------------------------------------------------------------ templates, camps, page

@router.get("/api/camp/templates/{name}")
def template(name: str, p: Principal = Depends(require(*IMPORT_ROLES))):
    key, _, ext = name.rpartition(".")
    if key not in TEMPLATE_KEYS or ext not in ("csv", "xlsx"):
        raise HTTPException(404, f"Templates: {', '.join(TEMPLATE_KEYS)} as .csv or .xlsx.")
    if ext == "csv":
        body, mt = build_csv(key).encode("utf-8"), "text/csv; charset=utf-8"
    else:
        body, mt = build_xlsx(key), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{filename(key, ext)}"'})


@router.get("/api/station-import/camps")
def camps(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    rows = [c for c in db.query(Camp).order_by(Camp.camp_date.desc()) if not c.site_code or p.can_see_site(c.site_code)]
    return {"camps": [{"camp_id": c.camp_id, "name": c.name, "date": c.camp_date.isoformat() if c.camp_date else None}
                      for c in rows],
            "stations": [{"key": k, "label": STATIONS[k]["label"], "ml": STATIONS[k]["ml"]} for k in KEYS],
            "can_import": p.role in IMPORT_ROLES, "pii": p.pii}


@router.get("/station-import")
def station_import_page():
    return FileResponse(WEB / "station_import.html")
