"""Geography change management routes (Wave 2 onboarding): ward edits, ward sets (delimitation) with dry run and
apply, ward review queue, ASHA roster edits, history. Logic: app/onboarding_geo.py. Page: the "Geography changes" tab
of /onboarding. admin and coordinator only (the ward review list also serves ASHAs for their own households).
"""
import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import onboarding_geo as geo
from .db import engine, get_db
from .ext_onboarding import MANAGERS, MAX_UPLOAD, MY_HH_ROLES, _g, _read_csv, _ward_out, import_roster
from .models import DataIssue, GeoLsgi, GeoWard, Household, User
from .onboarding_core import OnboardingError, find_lsgi, lsgd_code_of, pad
from .onboarding_models import (AshaProfile, AshaWard, AshaWardHistory, GeoChangeLog, GeoWardMap, GeoWardMeta,
                                GeoWardSet, GeoWardSetWard)
from .onboarding_scope import issue_in_scope, ward_scope
from .queues import ward_label
from .security import Principal, require


def _schema():
    geo.ensure_schema(engine)


router = APIRouter(tags=["onboarding-geo"], dependencies=[Depends(_schema)])


def _err(exc: OnboardingError):
    raise HTTPException(exc.status, str(exc))


def _lsgi(db: Session, lsgi_id: int) -> GeoLsgi:
    l = db.get(GeoLsgi, lsgi_id)
    if not l:
        raise HTTPException(404, "No such LSGI.")
    return l


def _ward(db: Session, ward_id: int) -> GeoWard:
    w = db.get(GeoWard, ward_id)
    if not w:
        raise HTTPException(404, "No such ward.")
    return w


def _set(db: Session, set_id: int) -> GeoWardSet:
    ws = db.get(GeoWardSet, set_id)
    if not ws:
        raise HTTPException(404, "No such ward set.")
    return ws


# ------------------------------------------------------------------ ward edits

class WardEdit(BaseModel):
    name_en: str | None = Field(default=None, max_length=120)
    name_ml: str | None = Field(default=None, max_length=200)
    ward_no: str | None = Field(default=None, max_length=3)
    site_code: str | None = Field(default=None, max_length=8)


@router.patch("/api/onboarding/wards/{ward_id}")
def edit_ward(ward_id: int, body: WardEdit, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    w = _ward(db, ward_id)
    try:
        changes = geo.edit_ward(db, p.username, w, body.name_en, body.name_ml, body.ward_no, body.site_code)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"changes": changes, **_ward_out(db, w)}


@router.post("/api/onboarding/wards/{ward_id}/deactivate")
def deactivate_ward(ward_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    w = _ward(db, ward_id)
    try:
        geo.set_ward_active(db, p.username, w, False)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return _ward_out(db, w)


@router.post("/api/onboarding/wards/{ward_id}/reactivate")
def reactivate_ward(ward_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    w = _ward(db, ward_id)
    try:
        geo.set_ward_active(db, p.username, w, True)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return _ward_out(db, w)


# ------------------------------------------------------------------ ward sets

class SetWard(BaseModel):
    ward_no: str = Field(min_length=1, max_length=3)
    name_en: str | None = Field(default=None, max_length=120)
    name_ml: str | None = Field(default=None, max_length=200)
    site_code: str | None = Field(default=None, max_length=8)


class SetBody(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    year: int | None = Field(default=None, ge=1990, le=2100)
    wards: list[SetWard] = []


class MapPair(BaseModel):
    old_ward_no: str
    new_ward_no: str


class MapBody(BaseModel):
    pairs: list[MapPair]


class ApplyBody(BaseModel):
    confirm: bool = False


@router.post("/api/onboarding/lsgi/{lsgi_id}/ward-sets")
def create_set(lsgi_id: int, body: SetBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    l = _lsgi(db, lsgi_id)
    try:
        ws = geo.new_set(db, p.username, l, body.label, body.year)
        for w in body.wards:
            geo.set_add_ward(db, ws, w.ward_no, w.name_en, w.name_ml, w.site_code)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return geo.set_out(db, ws)


@router.get("/api/onboarding/lsgi/{lsgi_id}/ward-sets")
def list_sets(lsgi_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    _lsgi(db, lsgi_id)
    return [geo.set_out(db, ws) for ws in db.query(GeoWardSet).filter_by(lsgi_id=lsgi_id).order_by(GeoWardSet.id)]


@router.get("/api/onboarding/ward-sets/{set_id}")
def get_set(set_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    return {**geo.set_out(db, ws),
            "ward_list": [{"ward_no": w.ward_no, "name_en": w.name_en, "name_ml": w.name_ml, "site_code": w.site_code}
                          for w in db.query(GeoWardSetWard).filter_by(set_id=set_id).order_by(GeoWardSetWard.ward_no)],
            "map": [{"old_ward_no": m.old_ward_no, "new_ward_no": m.new_ward_no}
                    for m in db.query(GeoWardMap).filter_by(set_id=set_id).order_by(GeoWardMap.old_ward_no,
                                                                                     GeoWardMap.new_ward_no)]}


@router.post("/api/onboarding/ward-sets/{set_id}/wards")
def set_add_ward(set_id: int, body: SetWard, p: Principal = Depends(require(*MANAGERS)),
                 db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    try:
        geo.set_add_ward(db, ws, body.ward_no, body.name_en, body.name_ml, body.site_code)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return geo.set_out(db, ws)


@router.post("/api/onboarding/ward-sets/{set_id}/wards/upload")
async def set_upload_wards(set_id: int, file: UploadFile = File(...), p: Principal = Depends(require(*MANAGERS)),
                           db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    reader = _read_csv(await file.read(MAX_UPLOAD + 1))
    if "ward_no" not in reader.fieldnames:
        raise HTTPException(422, "Missing column: ward_no")
    n, errors = 0, []
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        try:
            geo.set_add_ward(db, ws, _g(row, "ward_no"), _g(row, "ward_name_en"), _g(row, "ward_name_ml"),
                             _g(row, "site_code"))
            n += 1
        except OnboardingError as exc:
            errors.append({"row": i, "field": "site_code" if "site" in str(exc) else "ward_no", "message": str(exc)})
    db.commit()
    return {"set_id": set_id, "wards_saved": n, "errors": errors}


@router.put("/api/onboarding/ward-sets/{set_id}/map")
def set_map(set_id: int, body: MapBody, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    try:
        geo.set_replace_map(db, ws, [(x.old_ward_no, x.new_ward_no) for x in body.pairs])
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return geo.set_out(db, ws)


@router.post("/api/onboarding/ward-sets/{set_id}/map/upload")
async def set_map_upload(set_id: int, file: UploadFile = File(...), p: Principal = Depends(require(*MANAGERS)),
                         db: Session = Depends(get_db)):
    """CSV lsgd_code, old_ward_no, new_ward_no. All-or-nothing: with any row error nothing is saved."""
    ws = _set(db, set_id)
    reader = _read_csv(await file.read(MAX_UPLOAD + 1))
    missing = [c for c in ("lsgd_code", "old_ward_no", "new_ward_no") if c not in reader.fieldnames]
    if missing:
        raise HTTPException(422, f"Missing columns: {', '.join(missing)}")
    pairs, errors = [], []
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        try:
            l = find_lsgi(db, _g(row, "lsgd_code"))
            if l.id != ws.lsgi_id:
                raise OnboardingError(f"{_g(row, 'lsgd_code')} is not the LSGI of this ward set.")
            pairs.append((pad(_g(row, "old_ward_no"), 3, "old_ward_no"), pad(_g(row, "new_ward_no"), 3, "new_ward_no")))
        except OnboardingError as exc:
            msg = str(exc)
            errors.append({"row": i, "field": "old_ward_no" if "old_ward_no" in msg else "new_ward_no"
                           if "new_ward_no" in msg else "lsgd_code", "message": msg})
    if errors:
        return {"set_id": set_id, "saved": 0, "errors": errors}
    try:
        geo.set_replace_map(db, ws, pairs)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"set_id": set_id, "saved": db.query(GeoWardMap).filter_by(set_id=set_id).count(), "errors": []}


@router.get("/api/onboarding/ward-sets/{set_id}/preview")
def preview_set(set_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    """Dry run: nothing is changed."""
    ws = _set(db, set_id)
    out = geo.plan_set(db, ws)
    out["lsgd"] = lsgd_code_of(db, ws.lsgi_id)
    return out


@router.post("/api/onboarding/ward-sets/{set_id}/apply")
def apply_set(set_id: int, body: ApplyBody, p: Principal = Depends(require(*MANAGERS)),
              db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    if not body.confirm:
        raise HTTPException(422, "Preview the change first, then send confirm=true.")
    try:
        summary = geo.apply_set(db, p.username, ws)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"applied": True, "summary": summary, "set": geo.set_out(db, ws)}


@router.post("/api/onboarding/ward-sets/{set_id}/cancel")
def cancel_set(set_id: int, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    ws = _set(db, set_id)
    try:
        geo.require_draft(ws)
    except OnboardingError as exc:
        _err(exc)
    ws.status = "cancelled"
    geo.log(db, p.username, "set_cancelled", lsgi_id=ws.lsgi_id, set_id=ws.id, label=ws.label)
    db.commit()
    return geo.set_out(db, ws)


# ------------------------------------------------------------------ ward review (households of a split ward)

@router.get("/api/onboarding/ward-review")
def ward_review_list(p: Principal = Depends(require(*MY_HH_ROLES)), db: Session = Depends(get_db)):
    scope = ward_scope(db, p)
    out = []
    for r in db.query(DataIssue).filter_by(kind="ward_review", status="open").order_by(DataIssue.id):
        if not issue_in_scope(db, r, scope):
            continue
        d = r.detail or {}
        out.append({"id": r.id, "hh_id": r.ref, "from_ward": ward_label(db, d.get("from_ward_id")),
                    "candidates": [ward_label(db, c["ward_id"]) for c in d.get("candidates", [])]})
    return out


class ReviewBody(BaseModel):
    ward_id: int


@router.post("/api/onboarding/ward-review/{issue_id}")
def ward_review_resolve(issue_id: int, body: ReviewBody, p: Principal = Depends(require(*MY_HH_ROLES)),
                        db: Session = Depends(get_db)):
    row = db.get(DataIssue, issue_id)
    if not row or row.kind != "ward_review" or not issue_in_scope(db, row, ward_scope(db, p)):
        raise HTTPException(404, "No such review item.")
    if row.status != "open":
        raise HTTPException(409, "Already settled.")
    try:
        geo.resolve_review(db, p.username, row, body.ward_id)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ ASHA roster edits

class AshaNew(BaseModel):
    lsgd_code: str = Field(min_length=6, max_length=10)
    ward_no: str = Field(min_length=1, max_length=3)
    asha_name: str = Field(min_length=1, max_length=120)
    asha_phone: str
    role: str = "primary"
    custom: dict = {}


@router.post("/api/onboarding/asha")
def add_asha(body: AshaNew, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    """Add one ASHA (or one more ward for an existing one) by form. Same rules and result as the CSV roster."""
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["lsgd_code", "ward_no", "asha_name", "asha_phone", "role"] + list(body.custom)
    w.writerow(cols)
    w.writerow([body.lsgd_code, body.ward_no, body.asha_name, body.asha_phone, body.role] +
               [body.custom[k] for k in body.custom])
    reader = csv.DictReader(io.StringIO(buf.getvalue()))
    res = import_roster(db, p, reader)
    if res["errors"]:
        db.rollback()
        e = res["errors"][0]
        raise HTTPException(422, f"{e['field']}: {e['message']}")
    return res


class AshaEdit(BaseModel):
    ward_id: int | None = None
    role: str | None = None


@router.patch("/api/onboarding/asha-ward/{assign_id}")
def edit_assignment(assign_id: int, body: AshaEdit, p: Principal = Depends(require(*MANAGERS)),
                    db: Session = Depends(get_db)):
    a = db.get(AshaWard, assign_id)
    if not a:
        raise HTTPException(404, "No such assignment.")
    try:
        a, changes = geo.move_assignment(db, p.username, a, body.ward_id, body.role)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"id": a.id, "ward_id": a.ward_id, "role": a.role, "changes": changes}


@router.post("/api/onboarding/asha/{username}/deactivate")
def deactivate_asha(username: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    try:
        n = geo.deactivate_asha(db, p.username, username)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"username": username, "active": False, "assignments_ended": n}


@router.post("/api/onboarding/asha/{username}/reactivate")
def reactivate_asha(username: str, p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    try:
        geo.reactivate_asha(db, p.username, username)
    except OnboardingError as exc:
        db.rollback()
        _err(exc)
    db.commit()
    return {"username": username, "active": True}


@router.get("/api/onboarding/asha-accounts")
def asha_accounts(p: Principal = Depends(require(*MANAGERS)), db: Session = Depends(get_db)):
    out = []
    for u in db.query(User).filter_by(role="asha").order_by(User.username):
        prof = db.get(AshaProfile, u.username)
        row = {"username": u.username, "name": u.full_name, "active": bool(u.active),
               "assignments": db.query(AshaWard).filter_by(username=u.username).count()}
        if p.pii:
            row["phone"] = prof.phone if prof else None
        out.append(row)
    return out


# ------------------------------------------------------------------ history

@router.get("/api/onboarding/lsgi/{lsgi_id}/history")
def history(lsgi_id: int, ward_id: int | None = None, limit: int = 500, p: Principal = Depends(require(*MANAGERS)),
            db: Session = Depends(get_db)):
    """Ward sets (versions), every ward ever (active or retired), the change log (renames, ASHA changes, delimitation)
    and ended ASHA assignments. With ward_id: only that ward's entries."""
    l = _lsgi(db, lsgi_id)
    wards = db.query(GeoWard).filter_by(lsgi_id=l.id).order_by(GeoWard.ward_no, GeoWard.id).all()
    wids = {w.id for w in wards}
    q = db.query(GeoChangeLog).filter(GeoChangeLog.lsgi_id == l.id)
    if ward_id:
        q = q.filter(GeoChangeLog.ward_id == ward_id)
    log_rows = q.order_by(GeoChangeLog.id.desc()).limit(max(1, min(limit, 2000))).all()
    hq = db.query(AshaWardHistory).filter(AshaWardHistory.ward_id.in_(list(wids) or [0]))
    if ward_id:
        hq = hq.filter(AshaWardHistory.ward_id == ward_id)

    def wlabel(wid):
        w = db.get(GeoWard, wid) if wid else None
        return f"{int(w.ward_no)} {w.name_en}".strip() if w else None
    names = {u.username: u.full_name for u in db.query(User).filter_by(role="asha")}
    metas = {m.ward_id: m for m in db.query(GeoWardMeta).filter(GeoWardMeta.ward_id.in_(list(wids) or [0]))}
    return {
        "lsgi": {"id": l.id, "name_en": l.name_en, "lsgd_code": lsgd_code_of(db, l.id)},
        "sets": [geo.set_out(db, ws) for ws in db.query(GeoWardSet).filter_by(lsgi_id=l.id).order_by(GeoWardSet.id)],
        "wards": [{"id": w.id, "ward_no": w.ward_no, "name_en": w.name_en, "name_ml": w.name_ml,
                   "active": w.active is not False, "delimitation_year": w.delimitation_year,
                   "set_id": metas[w.id].set_id if w.id in metas else None,
                   "retired_set_id": metas[w.id].retired_set_id if w.id in metas else None,
                   "retired_at": (metas[w.id].retired_at.isoformat() if w.id in metas and metas[w.id].retired_at
                                  else None)} for w in wards if not ward_id or w.id == ward_id],
        "log": [{"id": r.id, "at": r.at.isoformat(), "by": r.by_user, "action": r.action, "ward_id": r.ward_id,
                 "ward": wlabel(r.ward_id), "set_id": r.set_id, "detail": r.detail} for r in log_rows],
        "asha_history": [{"username": h.username, "name": names.get(h.username), "ward_id": h.ward_id,
                          "ward": wlabel(h.ward_id), "role": h.role, "end_date": h.end_date.isoformat(),
                          "reason": h.ended_reason, "by": h.ended_by}
                         for h in hq.order_by(AshaWardHistory.id.desc()).limit(500)],
    }
