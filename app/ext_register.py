"""Register a house from the web staff page in one call (owner's field flow, Dec 2026).

The ASHA (or any field role) scans the wall sticker, opens the staff household page and taps "Register this house".
The page walks her through consent, household details, the bottle, full survey or add-on only, NIO's questions and
the MAGICS add-on, then sends everything here once:

    POST /api/hh/{code}/register     (FIELD roles; an ASHA only for her wards)

In ONE transaction: activate the house (or update it), store the phone location if one was taken at the house
(same rules as /location: <= 50 m clears "pending", worse is kept and flagged, none -> location_pending queue),
link the bottle, save the NIO survey through wash_survey.save_survey (so the NIO-format export and NIO
de-duplication work exactly as for ODK), save the add-on answers and the member counts, and put name, phone, house
name and landmark in the PII table. Idempotent on the client's `submission_id` (double tap, retry from the offline
queue): a repeat returns the first result. Consent "no" stores the refusal only: no names, no location, no answers.

    GET /api/survey/spec             the questions, options and rules (app/survey_spec.py), for the web form
    GET /api/time                    server time, recorded when "Register" is tapped
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import ids, nio_schema, survey_spec
from .db import get_db
from .households import (FIELD, SOURCE_KINDS, activate, bad_code, clean_symptoms, find_or_issue, household_view,
                         link_bottle, resolve_bottle, resolve_code)
from .models import AddonResponse, DataIssue, NioRecord, WashSurvey
from .onboarding_scope import require_ward
from .queues import location_pending
from .security import Principal, current_user, require
from .wash_survey import save_survey

router = APIRouter(tags=["register"])

GPS_STATUS = ("ok", "poor", "denied", "unavailable", "timeout", "unsupported", "skipped")
STALE_BEFORE_START = timedelta(minutes=10)      # a reading older than the visit is not this visit's reading


@router.get("/api/survey/spec")
def survey_spec_endpoint(p: Principal = Depends(current_user)):
    return survey_spec.spec()


@router.get("/api/time")
def server_time(p: Principal = Depends(current_user)):
    return {"now": datetime.now(timezone.utc).isoformat()}


class Loc(BaseModel):
    lat: float
    lon: float
    accuracy_m: float = Field(ge=0, le=100000)
    captured_at: str | None = None


class Bottle(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    method: str = "manual"            # scan | photo | manual
    scope: str = "this_house"


class Register(BaseModel):
    submission_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,48}$")
    started_at: str | None = Field(default=None, max_length=40)       # device clock, when Register was tapped
    started_server: str | None = Field(default=None, max_length=40)   # server clock from /api/time, if online
    spec_version: str | None = Field(default=None, max_length=20)
    consent: bool
    mode: str = "full"                                                # full | addon
    basic: dict = Field(default_factory=dict)
    addon: dict = Field(default_factory=dict)
    nio: dict = Field(default_factory=dict)
    location: Loc | None = None
    gps: dict = Field(default_factory=dict)                           # {"status": ..., "best_m": ..., "tries": n}
    bottle: Bottle | None = None
    no_sample: bool = False


def _iso_dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def _as_str(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    return v


def check_magics(answers: dict) -> dict:
    """Basic + add-on answers against app/survey_spec (relevance, required, options, constraints). Returns errors."""
    errors = {}
    for a in survey_spec.BASIC + survey_spec.ADDON[1:]:
        if a.rel and not nio_schema._truthy(nio_schema.evaluate(a.rel, answers)):
            answers.pop(a.field, None)
            continue
        v = answers.get(a.field)
        if v in (None, "", []):
            answers.pop(a.field, None)
            if a.required:
                errors[a.field] = "required"
            continue
        kind, _, lst = a.kind.partition(" ")
        if kind == "integer":
            try:
                answers[a.field] = v = int(v)
            except (TypeError, ValueError):
                errors[a.field] = "not a number"
                continue
        elif kind == "text":
            answers[a.field] = v = " ".join(str(v).split())[:200]
        names = {n for n, _en, _ml in survey_spec.LISTS.get(lst, [])}
        if kind == "select_one" and v not in names:
            errors[a.field] = f"unknown option {v!r}"
            continue
        if kind == "select_multiple":
            vals = nio_schema.as_list(v)
            if not vals or any(x not in names for x in vals):
                errors[a.field] = "unknown option"
                continue
            answers[a.field] = vals
        if a.con and not nio_schema._truthy(nio_schema.evaluate(a.con, answers, dot=answers[a.field])):
            errors[a.field] = a.cmsg_en or "check this value"
    return errors


def _summary(db: Session, hh, p: Principal, row: AddonResponse, duplicate: bool) -> dict:
    view = household_view(db, hh, p.pii)
    meta = (row.data or {}).get("visit", {})
    return {"ok": True, "duplicate": duplicate, "code": hh.hh_id, "display": view["display"],
            "status": view["status"], "ward": view["ward"], "consent": row.consent,
            "form_scope": meta.get("form_scope"), "location": view["location"],
            "location_pending": view["location"]["pending"], "bottle": meta.get("bottle"),
            "survey_saved": meta.get("form_scope") == "full" and db.get(WashSurvey, row.instance_id) is not None,
            "jmp": meta.get("jmp"), "issues": [i["kind"] for i in view["issues"]],
            "head": view.get("head") if p.pii else None}


def _existing_result(db: Session, iid: str, hh, p: Principal):
    row = db.query(AddonResponse).filter_by(instance_id=iid).first()
    if row is None:
        return None
    if row.hh_id != hh.hh_id:
        raise HTTPException(409, "This submission id was already used for another house.")
    return _summary(db, hh, p, row, duplicate=True)


@router.post("/api/hh/{code}/register")
def register_household(code: str, body: Register, p: Principal = Depends(require(*FIELD)),
                       db: Session = Depends(get_db)):
    c, kind = resolve_code(code)
    if kind == "invalid":
        raise HTTPException(422, "Not a valid household code (check the digits).")
    hh = find_or_issue(db, c, kind)
    if not hh:
        bad_code(db, c, "legacy code not on record" if kind == "legacy" else "code not in an issued batch",
                 p.username, valid=True)
        return JSONResponse({"detail": "unknown", "valid": True}, status_code=404)
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    iid = f"web-{body.submission_id}"
    done = _existing_result(db, iid, hh, p)
    if done:
        return done
    if body.mode not in ("full", "addon"):
        raise HTTPException(422, "mode must be full or addon.")
    now = datetime.utcnow()
    gps = {k: body.gps.get(k) for k in ("status", "best_m", "tries", "watch_s") if k in body.gps}
    if gps.get("status") not in GPS_STATUS:
        gps.pop("status", None)
    meta = {"submission_id": body.submission_id, "source": "web", "started_device": body.started_at,
            "started_server": body.started_server, "received_server": now.isoformat(),
            "spec_version": body.spec_version, "gps": gps}
    today = date.today()

    if not body.consent:                   # refusal: the visit only. No names, no location, no answers, no bottle.
        meta["form_scope"] = "refused"
        _supersede(db, hh.hh_id, today, p.username, iid, meta)
        row, _ = save_addon_row(db, hh.hh_id, {"collected_on": today, "consent": False}, p.username, iid, meta)
        return _commit(db, iid, hh, p, row)

    answers = {k: _as_str(v) for k, v in {**body.basic, **body.addon}.items()
               if k in survey_spec.ADDON_BY_FIELD and k != "consent"}
    answers["consent"] = "yes"
    errors = check_magics(answers)
    nio_clean = {}
    if body.mode == "full":
        nio_clean, nio_errors = nio_schema.validate_answers(body.nio or {})
        errors.update({f"nio.{k}": v for k, v in nio_errors.items()})
    if body.bottle is None and not body.no_sample:
        errors["bottle"] = "link a bottle or choose 'no sample from this house'"
    bcode = None
    if body.bottle is not None:
        bcode, bkind = resolve_bottle(body.bottle.code)
        if bkind == "invalid":
            errors["bottle"] = "not a valid bottle code (check the digits)"
        if body.bottle.method not in ("scan", "photo", "manual") or body.bottle.scope not in ("this_house", "shared"):
            errors["bottle"] = "bad bottle method or scope"
    if errors:
        return JSONResponse({"detail": "Please check: " + ", ".join(sorted(errors)), "errors": errors},
                            status_code=422)

    # location: only a reading taken on this phone during this visit
    loc = body.location
    started = _iso_dt(body.started_at)
    if loc is not None and started is not None:
        taken = _iso_dt(loc.captured_at)
        if taken is not None and taken < started - STALE_BEFORE_START:
            meta["location_ignored"] = "reading older than the visit"
            loc = None
    act = {"sticker_status": answers.get("sticker_status"), "head_name": answers.get("head_name"),
           "phone": answers.get("phone"), "house_name": answers.get("house_name"),
           "landmark": answers.get("landmark"), "flat_no": answers.get("flat_no"),
           "premises_id": answers.get("premises_id")}
    if loc is not None:
        act.update(lat=loc.lat, lon=loc.lon, accuracy_m=loc.accuracy_m, captured_at=loc.captured_at)
    loc_res = activate(db, hh, act, p.username, set_location=loc is not None)
    meta["location_result"] = {k: loc_res.get(k) for k in ("stored", "pending", "good")}

    if bcode:
        try:
            res = link_bottle(db, hh, bcode, body.bottle.scope, body.bottle.method, p.username,
                              answers.get("sampled_source_kind"), collected_on=today)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        meta["bottle"] = {"code": bcode, "display": res["display"], "verified": res["verified"],
                          "issues": res["issues"]}
    else:
        meta["bottle"] = None
        meta["no_sample"] = True

    scope = "full" if body.mode == "full" else "addon_only"
    meta["form_scope"] = scope
    _supersede(db, hh.hh_id, today, p.username, iid, meta)
    save_survey(db, iid, hh.hh_id, nio_clean, entry_mode="on_site", form_scope=scope, collected_on=today,
                collector=p.username, lat=loc.lat if loc else None, lon=loc.lon if loc else None,
                bottles=[bcode] if bcode else [], submitted_at=now)
    meta["jmp"] = nio_schema.jmp_ladder(nio_clean, answers.get("sampled_source_kind")) if scope == "full" else None
    try:
        symptoms = clean_symptoms(" ".join(nio_schema.as_list(answers.get("ill_symptoms"))))
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    vals = {"collected_on": today, "consent": True, "ill_2wk": {"yes": True, "no": False}.get(answers.get("ill_2wk")),
            "ill_symptoms": symptoms, "sampled_source_kind": answers.get("sampled_source_kind"),
            "nio_record_ref": (str(body.addon.get("nio_record_ref") or "").strip()[:64] or None)}
    for k in ("members_total", "n_under5", "n_over60", "households_sharing", "ill_count", "workdays_lost",
              "schooldays_lost"):
        vals[k] = answers.get(k)
    row, _ = save_addon_row(db, hh.hh_id, vals, p.username, iid, meta)
    if vals["nio_record_ref"]:
        rec = db.get(NioRecord, vals["nio_record_ref"])
        if rec and rec.match_status != "matched":
            from .imports import apply_nio_match
            apply_nio_match(db, rec, hh, reason="add-on reference", by=p.username)
    return _commit(db, iid, hh, p, row)


def _supersede(db: Session, hh_id: str, on: date, collector: str, iid: str, meta: dict):
    """A second web registration of the same house by the same person on the same day is a correction: it replaces
    the earlier one (one add-on row, one survey), instead of counting the house twice."""
    old = db.query(AddonResponse).filter_by(hh_id=hh_id, collected_on=on, collector=collector).first()
    if old is not None and old.instance_id != iid:
        if old.instance_id and old.instance_id.startswith("web-"):
            prev = db.get(WashSurvey, old.instance_id)
            if prev is not None:
                db.delete(prev)
            meta["replaces"] = old.instance_id
        old.instance_id = iid
        db.flush()


def save_addon_row(db: Session, hh_id: str, vals: dict, collector: str, iid: str, meta: dict):
    from .households import save_addon
    if vals.get("sampled_source_kind") and vals["sampled_source_kind"] not in SOURCE_KINDS:
        raise HTTPException(422, "Unknown source kind.")
    return save_addon(db, hh_id, {**vals, "data": {"visit": meta}}, "phone", collector, instance_id=iid)


def _commit(db: Session, iid: str, hh, p: Principal, row: AddonResponse) -> dict:
    try:
        db.commit()
    except IntegrityError:                 # the same submission arrived twice at the same moment
        db.rollback()
        done = _existing_result(db, iid, hh, p)
        if done:
            return done
        raise
    return _summary(db, hh, p, row, duplicate=False)


# ------------------------------------------------------------------ the collector's own work (surveyor landing)

MY_SURVEY_LIMIT = 300


def _scope_wards(db: Session, p: Principal) -> set[int] | None:
    """Wards this field user may list. sites "*" -> None (all wards). Otherwise every ward of each LSGI that has a
    ward in one of the user's sites (a site usually covers part of a panchayat; the collector works the whole LSGI).
    An ASHA with assigned wards is further limited to them (onboarding_scope)."""
    from .models import GeoWard
    from .onboarding_scope import ward_scope
    wards = None
    if p.sites is not None:
        lsgis = {l for (l,) in db.query(GeoWard.lsgi_id).filter(GeoWard.site_code.in_(list(p.sites) or [""]))}
        wards = {w for (w,) in db.query(GeoWard.id).filter(GeoWard.lsgi_id.in_(list(lsgis) or [-1]))}
    asha = ward_scope(db, p)
    if asha is not None:
        wards = asha if wards is None else wards & asha
    return wards


@router.get("/api/my/survey")
def my_survey(ward_id: int | None = None, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    """A field collector's landing: the houses I registered (newest first) and the houses of one ward in my scope,
    with names and phones (field roles are PII roles; they collect them). ?ward_id= picks the ward; default is the
    ward of my latest registration, else the first ward with houses."""
    from .models import Household, HouseholdPII
    from .onboarding_scope import hh_ward
    from .queues import ward_label
    scope = _scope_wards(db, p)

    def visible(h) -> bool:
        if h.site_code and not p.can_see_site(h.site_code):
            return False
        return scope is None or hh_ward(h) in scope

    def pii(code):
        hp = db.get(HouseholdPII, code) if p.pii else None
        return {"head_name": hp.head_name if hp else None, "house_name": hp.house_name if hp else None,
                "phone": hp.phone if hp else None} if p.pii else {}

    def disp(code):
        return ids.display_household(code) if ids.parse_household(code) else code

    rows = (db.query(AddonResponse).filter(AddonResponse.collector == p.username)
            .order_by(AddonResponse.collected_on.desc(), AddonResponse.id.desc()).limit(MY_SURVEY_LIMIT).all())
    hh_by = {h.hh_id: h for h in db.query(Household).filter(Household.hh_id.in_([r.hh_id for r in rows] or [""]))}
    mine = []
    for r in rows:
        h = hh_by.get(r.hh_id)
        meta = (r.data or {}).get("visit", {})
        b = meta.get("bottle") or {}
        mine.append({"code": r.hh_id, "display": disp(r.hh_id), "collected_on": r.collected_on.isoformat()
                     if r.collected_on else None, "consent": r.consent, "mode": r.mode,
                     "form_scope": meta.get("form_scope") or ("refused" if r.consent is False else None),
                     "bottle": b.get("display") or b.get("code"), "ward_id": hh_ward(h) if h else None,
                     "location_pending": location_pending(h) if h else None, **pii(r.hh_id)})
    by_me = {r.hh_id for r in rows}

    q = db.query(Household)
    if scope is not None:
        q = q.filter(Household.current_ward_id.in_(scope) |
                     (Household.current_ward_id.is_(None) & Household.issued_ward_id.in_(scope)))
    else:
        q = q.filter(Household.current_ward_id.isnot(None) | Household.issued_ward_id.isnot(None))
    hhs = [h for h in q.all() if visible(h)]
    counts: dict[int, dict] = {}
    for h in hhs:
        c = counts.setdefault(hh_ward(h), {"households": 0, "active": 0, "registered_by_me": 0})
        c["households"] += 1
        c["active"] += (h.status or "active") == "active"
        c["registered_by_me"] += h.hh_id in by_me
    wards = sorted(({**ward_label(db, w), **c} for w, c in counts.items()),
                   key=lambda w: (w["lsgi_name"] or "", w["ward_no"] or "", w["ward_id"] or 0))
    if ward_id is not None and ward_id not in counts:
        raise HTTPException(403, "This ward is outside your sites.")
    sel = ward_id
    if sel is None:
        sel = next((m["ward_id"] for m in mine if m["ward_id"] in counts), None)
    if sel is None and wards:
        sel = wards[0]["ward_id"]
    houses = []
    for h in sorted((h for h in hhs if hh_ward(h) == sel), key=lambda h: h.hh_id):
        houses.append({"code": h.hh_id, "display": disp(h.hh_id), "status": h.status or "active",
                       "sticker_status": h.sticker_status, "location_pending": location_pending(h),
                       "registered_by_me": h.hh_id in by_me, **pii(h.hh_id)})
    today = date.today().isoformat()
    return {"username": p.username, "pii": p.pii, "wards": wards, "ward_id": sel, "households": houses,
            "mine": mine, "summary": {"registered_total": len(by_me),
                                      "registered_today": len({m["code"] for m in mine if m["collected_on"] == today}),
                                      "refused": sum(1 for m in mine if m["consent"] is False)}}
