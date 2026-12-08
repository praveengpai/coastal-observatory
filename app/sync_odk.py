"""Pulls submissions from ODK Central and loads them into the Observatory database.

Each form has an `ingest_*` function that takes one flattened submission (a dict of
field name -> value). They are idempotent: re-running a sync never duplicates rows.
"""
import sys
from datetime import date, datetime, timezone

import requests
from sqlalchemy.orm import Session

from . import config, ids, idsp, reports
from .ext_contacts import save_whatsapp_choice
from .models import (HomeVisit, Household, HouseholdSurvey, LabResult, Person, PersonPII, Registration,
                     ReportForm, Site, StationRecord, SyncState, WaterSample)

PII_FIELDS = {"name", "phone", "home_address"}
DR_ORDER = ["none", "ungradable", "mild", "moderate", "severe", "pdr"]


# ------------------------------------------------------------------ helpers

def flatten(sub: dict) -> dict:
    """Merge nested ODK groups into one dict. GeoJSON points are kept as values."""
    out = {}

    def walk(d):
        for k, v in d.items():
            if k == "__system":
                out["_submitted_at"] = v.get("submissionDate")
                out["_review_state"] = v.get("reviewState")
                continue
            if isinstance(v, dict) and not ("type" in v and "coordinates" in v):
                walk(v)
            else:
                out[k] = v
    walk(sub)
    out["_instance_id"] = sub.get("__id") or out.get("instanceID")
    return out


def _int(v):
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _bool(v):
    return None if v in (None, "") else v == "yes"


def _date(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _dt(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


def _point(v):
    if isinstance(v, dict) and v.get("coordinates"):
        lon, lat = v["coordinates"][0], v["coordinates"][1]
        return lat, lon
    return None, None


def _site(db: Session, code: str):
    if code and not db.get(Site, code):
        db.add(Site(code=code, label=code, site_type="unknown"))
        db.flush()


def _household(db: Session, hh_id: str, site: str, lat=None, lon=None):
    if not hh_id:
        return
    if ids.parse_household(hh_id):
        # KL codes: only issued codes become households, and a form's GPS never sets their location
        # (location comes from obs_tag_house or NIO, brief section 4)
        from .households import find_or_issue
        hh = find_or_issue(db, ids.normalise(hh_id), "kl")
        if hh and not hh.site_code and site and db.get(Site, site):
            hh.site_code = site
        return
    hh = db.get(Household, hh_id)
    if not hh:
        db.add(Household(hh_id=hh_id, site_code=site, lat=lat, lon=lon, code_scheme="legacy", status="active"))
        db.flush()
    elif lat and not hh.lat:
        hh.lat, hh.lon = lat, lon


# ------------------------------------------------------------------ form ingesters

def ingest_registration(db: Session, f: dict):
    iid, site, pid, hh = f["_instance_id"], f.get("camp_site"), f.get("person_id"), f.get("hh_id")
    _site(db, site)
    on = _date(f.get("today"))
    _household(db, hh, site)
    consent = f.get("consent_research") == "yes"
    person = db.get(Person, pid) or Person(person_id=pid, site_code=site)
    person.hh_id, person.sex, person.age = hh, f.get("sex"), _int(f.get("age"))
    person.resident, person.consent_research = f.get("resident") != "no", consent
    person.registered_on = person.registered_on or on
    db.merge(person)
    db.merge(PersonPII(person_id=pid, name=f.get("name"), phone=f.get("phone"),
                       contact_ok=f.get("contact_ok") == "yes", home_address=f.get("home_address")))
    data = {k: v for k, v in f.items() if k not in PII_FIELDS}
    db.merge(Registration(
        instance_id=iid, person_id=pid, hh_id=hh, site_code=site, camp_id=f.get("camp_id"),
        submitted_at=_dt(f.get("_submitted_at")), collected_on=on, age=_int(f.get("age")), sex=f.get("sex"),
        occupation=f.get("occupation"), symptoms=f.get("sx") if consent else None,
        conditions=f.get("conditions"), tobacco=f.get("tobacco"), wade=_bool(f.get("wade")) if consent else None,
        data=data))
    if consent and f.get("first_member") == "yes" and f.get("hh_size") not in (None, ""):
        db.merge(HouseholdSurvey(
            instance_id=iid, hh_id=hh, site_code=site, collected_on=on, hh_size=_int(f.get("hh_size")),
            hh_n60=_int(f.get("hh_n60")), hh_n5=_int(f.get("hh_n5")), water_drink=f.get("water_drink"),
            treat=f.get("treat"), storage=f.get("storage"), salty=f.get("salty"), toilet=f.get("toilet"),
            septic_dist=f.get("septic_dist"), flood=_bool(f.get("flood")), flood_times=_int(f.get("flood_times")),
            animals=f.get("animals"), rats=f.get("rats"), tds=_int(f.get("tds"))))


def ingest_station(db: Session, f: dict):
    site = f.get("camp_site")
    _site(db, site)
    station = f.get("role")
    dr = [x for x in (f.get("dr_r"), f.get("dr_l")) if x in DR_ORDER]
    referral = None
    for key in ("doc_referral", "eye_referral", "dent_referral"):
        if f.get(key) and f.get(key) != "none":
            referral = f.get(key)
    db.merge(StationRecord(
        instance_id=f["_instance_id"], person_id=f.get("person_id"), site_code=site, camp_id=f.get("camp_id"),
        station=station, collected_on=_date(f.get("today")), age=_int(f.get("age")),
        sbp=_float(f.get("sbp")), dbp=_float(f.get("dbp")), glucose=_float(f.get("glucose")), bmi=_float(f.get("bmi")),
        u_protein=f.get("u_protein"), u_sg=_float(f.get("u_sg")), hb=_float(f.get("hb")),
        va_r=f.get("va_r"), va_l=f.get("va_l"), cataract=f.get("cataract"),
        dr_worst=max(dr, key=DR_ORDER.index) if dr else None,
        caries_n=_int(f.get("caries_n")), lesion=f.get("lesion"),
        alone=_bool(f.get("alone")), evac=_bool(f.get("evac")), heat_sx=_bool(f.get("heat_sx")),
        falls=_int(f.get("falls")), cfs=_int(f.get("cfs")), minicog=_int(f.get("minicog_score")),
        phq2=_int(f.get("phq2_score")), referral=referral, followup=_bool(f.get("followup")),
        data={k: v for k, v in f.items() if k not in PII_FIELDS}))


def ingest_home_visit(db: Session, f: dict):
    site, hh = f.get("camp_site"), f.get("hh_id")
    _site(db, site)
    _household(db, hh, site)
    n = lambda k: _int(f.get(k)) or 0  # noqa: E731
    db.merge(HomeVisit(
        instance_id=f["_instance_id"], hh_id=hh, site_code=site, visit_on=_date(f.get("today")), role=f.get("role"),
        reason=f.get("reason"), n_diarrhoea=n("n_diarrhoea"), n_diarrhoea_u5=n("n_diarrhoea_u5"),
        n_fever=n("n_fever"), n_jaundice=n("n_jaundice"), n_skin=n("n_skin"), n_eye=n("n_eye"),
        n_wound=n("n_wound"), n_heat=n("n_heat"), n_hosp=n("n_hosp"), ref_person=f.get("ref_person"),
        ref_status=f.get("ref_status"), eld_evac=_bool(f.get("eld_evac")), advice=f.get("advice")))


def ingest_water_sample(db: Session, f: dict):
    site, hh = f.get("camp_site"), f.get("hh_id") if f.get("point_type") == "household" else None
    if hh and ids.parse_household(hh):
        hh = ids.normalise(hh)
    _site(db, site)
    lat, lon = _point(f.get("gps"))
    _household(db, hh, site, lat, lon)
    if hh and not db.get(Household, hh):
        hh = None                                     # KL code that was never issued: not linked
    sid = f.get("sample_code") or f.get("sample_id")
    w = ids.parse_bottle(sid or "")
    if w:
        sid = w["code"]
    existing = db.get(WaterSample, sid)
    row = WaterSample(
        sample_id=sid, instance_id=f["_instance_id"], site_code=site, hh_id=hh, point_type=f.get("point_type"),
        source=f.get("source"), taken_at=f.get("taken_at"), collected_on=_date(f.get("today")), lat=lat, lon=lon,
        tds=_int(f.get("tds")), water_temp=_float(f.get("water_temp")), rain_48h=_bool(f.get("rain_48h")),
        flooded_7d=_bool(f.get("flooded_7d")), to_lab=_bool(f.get("to_lab")))
    if existing:     # keep links made by the household module
        row.bottle_code, row.nio_record_id = existing.bottle_code, existing.nio_record_id
        row.nio_lat, row.nio_lon, row.source_id = existing.nio_lat, existing.nio_lon, existing.source_id
        row.hh_id = row.hh_id or existing.hh_id
    if w:
        row.bottle_code = sid
    db.merge(row)
    db.flush()
    if w:
        from .households import bottle_issued, link_bottle
        from .queues import open_issue
        if hh and ids.parse_household(hh):
            link_bottle(db, db.get(Household, hh), sid, "this_house", "form", "odk", f.get("source"))
        elif not bottle_issued(db, sid):
            open_issue(db, "unknown_bottle", sid, {"form": "obs_water_sample"})
    if f.get("aquadip") in ("pos", "neg"):
        upsert_lab(db, sid, "aquadip", positive=f["aquadip"] == "pos", tested_on=_date(f.get("today")))


# ------------------------------------------------------------------ household QR forms (brief section 7)

ADDON_FIELDS_INT = ("members_total", "n_under5", "n_over60", "households_sharing", "ill_count", "workdays_lost",
                    "schooldays_lost")


def _geo_with_accuracy(v, acc_field=None):
    """ODK geopoint as GeoJSON ({coordinates, properties.accuracy}) or as the "lat lon alt accuracy" string."""
    lat = lon = acc = None
    if isinstance(v, dict) and v.get("coordinates"):
        lon, lat = float(v["coordinates"][0]), float(v["coordinates"][1])
        acc = _float((v.get("properties") or {}).get("accuracy"))
    elif isinstance(v, str) and v.strip():
        parts = v.split()
        if len(parts) >= 2:
            lat, lon = _float(parts[0]), _float(parts[1])
            acc = _float(parts[3]) if len(parts) >= 4 else None
    if _float(acc_field) is not None:
        acc = _float(acc_field)
    return lat, lon, acc


def _bottles(v) -> list[dict]:
    if isinstance(v, list):
        out = []
        for item in v:
            if isinstance(item, dict):
                flat = {}

                def walk(d):
                    for k, x in d.items():
                        if isinstance(x, dict):
                            walk(x)
                        else:
                            flat[k] = x
                walk(item)
                out.append(flat)
        return out
    return []


def _ingest_household_form(db: Session, f: dict, on_site: bool, survey: bool = False):
    """Shared by obs_tag_house, obs_office_entry and the combined obs_household_survey (survey=True).
    Returns (household, [compact bottle codes linked]) or None when the household code is bad."""
    from fastapi import HTTPException
    from .households import (activate, clean_symptoms, find_or_issue, link_bottle, resolve_bottle,
                             resolve_code, save_addon)
    from .imports import apply_nio_match
    from .models import NioRecord
    from .queues import open_issue
    who = f.get("collector") or f.get("_submitter") or "odk"
    code, kind = resolve_code(f.get("hh_code") or "")
    hh = find_or_issue(db, code, kind) if kind != "invalid" else None
    if not hh:
        open_issue(db, "bad_code", (code or "(blank)")[:64], {"reason": "invalid code" if kind == "invalid"
                                                              else "not issued / not on record",
                                                              "instance_id": f["_instance_id"], "by": who})
        return None
    body = {k: f.get(k) for k in ("sticker_status", "head_name", "phone", "house_name", "landmark", "flat_no",
                                  "premises_id")}
    if _bool(f.get("consent")) is False:       # no consent: keep the visit, store no names or phone (as the CSV import)
        for k in ("head_name", "phone", "house_name", "landmark"):
            body[k] = None
    if body.get("sticker_status") not in (None, "", "none", "printed", "pending", "on_wall", "inside_door", "refused"):
        body["sticker_status"] = None
    if on_site:
        lat, lon, acc = _geo_with_accuracy(f.get("loc"), f.get("loc_accuracy_m"))
        body.update(lat=lat, lon=lon, accuracy_m=acc, captured_at=f.get("end") or f.get("_submitted_at"))
    try:
        activate(db, hh, body, who, set_location=on_site)
    except HTTPException:            # e.g. coordinates out of range: keep the visit, no location
        activate(db, hh, {**body, "lat": None, "lon": None}, who, set_location=False)
    if _bool(f.get("consent")) is not False:     # optional WhatsApp number for the one-time code
        save_whatsapp_choice(db, hh.hh_id, f.get("wa_opt"), f.get("whatsapp"), f.get("phone"))
    linked = []
    for b in (_bottles(f.get("bottles")) if f.get("sample_taken") != "no" else []):
        bc, bk = resolve_bottle(b.get("bottle_code") or "")
        if bk == "invalid":
            if b.get("bottle_code"):
                open_issue(db, "bad_code", str(b["bottle_code"])[:64], {"reason": "invalid bottle code", "hh_id": hh.hh_id})
            continue
        scope = b.get("scope") if b.get("scope") in ("this_house", "shared") else "this_house"
        link_bottle(db, hh, bc, scope, "form", who, b.get("source_kind") or None,
                    collected_on=_date(f.get("collected_on") or f.get("today")))
        linked.append(bc)
    vals = {"collected_on": _date(f.get("collected_on") or f.get("today")) or
            (_dt(f.get("_submitted_at")) or datetime.utcnow()).date(),
            "consent": _bool(f.get("consent")), "ill_2wk": _bool(f.get("ill_2wk")),
            "sampled_source_kind": f.get("sampled_source_kind") or None, "nio_record_ref": f.get("nio_record_ref") or None}
    for k in ADDON_FIELDS_INT:
        vals[k] = _int(f.get(k))
    try:
        vals["ill_symptoms"] = clean_symptoms(f.get("ill_symptoms"))
    except ValueError:
        vals["ill_symptoms"] = None
    save_addon(db, hh.hh_id, vals, "phone" if on_site else "paper", who, instance_id=f["_instance_id"])
    if vals["nio_record_ref"]:
        rec = db.get(NioRecord, vals["nio_record_ref"])
        if rec and rec.match_status != "matched":
            apply_nio_match(db, rec, hh, reason="add-on reference", by=who)
    if not survey:                 # merged per-household answers (the combined form merges after its NIO part)
        from .ext_survey_answers import refresh_from_submission
        refresh_from_submission(db, hh.hh_id, f["_instance_id"], _dt(f.get("_submitted_at")), who)
    return hh, linked


def ingest_household_survey(db: Session, f: dict):
    """Combined form: entry_mode on_site | office, form_scope full | addon_only, sample_taken yes | no.
    Location only for on_site (the office path never reads `loc`). The WashSurvey row exists for full surveys
    with consent; no consent keeps the visit and the bottles but stores no answers."""
    from .wash_survey import save_survey
    on_site = f.get("entry_mode") == "on_site"
    res = _ingest_household_form(db, f, on_site=on_site, survey=True)
    if res is None:
        return
    hh, bottles = res
    scope = f.get("form_scope") if f.get("form_scope") in ("full", "addon_only") else "addon_only"
    if _bool(f.get("consent")) is False:
        scope = "addon_only"          # no consent: no NIO answers stored (any earlier row of this submission goes)
    lat = lon = None
    if on_site:
        lat, lon, _acc = _geo_with_accuracy(f.get("loc"), f.get("loc_accuracy_m"))
    save_survey(db, f["_instance_id"], hh.hh_id, f, entry_mode="on_site" if on_site else "office", form_scope=scope,
                collected_on=_date(f.get("collected_on") or f.get("today")) or
                (_dt(f.get("_submitted_at")) or datetime.utcnow()).date(),
                collector=f.get("collector") or f.get("_submitter"), lat=lat, lon=lon, bottles=bottles,
                submitted_at=_dt(f.get("_submitted_at")))
    # a later ODK submission fills pending questions too (never over answers given after it)
    from .ext_survey_answers import refresh_from_submission
    refresh_from_submission(db, hh.hh_id, f["_instance_id"], _dt(f.get("_submitted_at")),
                            f.get("collector") or f.get("_submitter") or "odk")


def ingest_tag_house(db: Session, f: dict):
    _ingest_household_form(db, f, on_site=True)


def ingest_office_entry(db: Session, f: dict):
    """Paper -> office. Never sets a location."""
    _ingest_household_form(db, f, on_site=False)


def upsert_lab(db: Session, sample_id: str, method: str, **values):
    row = db.query(LabResult).filter_by(sample_id=sample_id, method=method).one_or_none()
    if not row:
        row = LabResult(sample_id=sample_id, method=method)
        db.add(row)
    for k, v in values.items():
        setattr(row, k, v)


def ingest_idsp_s(db: Session, f: dict):
    idsp.ingest_s_form(db, f, helpers=sys.modules[__name__])


INGESTERS = {
    "obs_camp_registration": ingest_registration,
    "obs_camp_station": ingest_station,
    "obs_household_visit": ingest_home_visit,
    "obs_water_sample": ingest_water_sample,
    idsp.FORM_ID: ingest_idsp_s,
    "obs_tag_house": ingest_tag_house,
    "obs_office_entry": ingest_office_entry,
    "obs_household_survey": ingest_household_survey,
}
EXPAND_REPEATS = {"obs_tag_house", "obs_office_entry", "obs_household_survey"}     # ask Central to inline the `bottles` repeat


def ingest(db: Session, form_id: str, submission: dict):
    f = flatten(submission)
    if f.get("_review_state") == "rejected":
        return False
    if reports.is_report_form(form_id):
        reports.ingest_report(db, form_id, f, helpers=sys.modules[__name__])
    else:
        INGESTERS[form_id](db, f)
    return True


# ------------------------------------------------------------------ ODK Central client

class FormMissing(Exception):
    """The form is not (yet) published on ODK Central."""


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Central:
    def __init__(self, url=None, email=None, password=None, project=None):
        self.url = (url or config.ODK_URL).rstrip("/")
        self.project = project or config.ODK_PROJECT_ID
        self.s = requests.Session()
        r = self.s.post(f"{self.url}/v1/sessions",
                        json={"email": email or config.ODK_EMAIL, "password": password or config.ODK_PASSWORD},
                        timeout=30)
        r.raise_for_status()
        self.s.headers["Authorization"] = f"Bearer {r.json()['token']}"

    def submissions(self, form_id: str, since: str | None = None, page: int = 500):
        skip = 0
        params = {"$top": page}
        if form_id in EXPAND_REPEATS:
            params["$expand"] = "*"
        if since:
            params["$filter"] = f"__system/submissionDate gt {since}"
        while True:
            params["$skip"] = skip
            r = self.s.get(f"{self.url}/v1/projects/{self.project}/forms/{form_id}.svc/Submissions",
                           params=params, timeout=60)
            if r.status_code == 404:
                raise FormMissing(form_id)
            r.raise_for_status()
            rows = r.json().get("value", [])
            yield from rows
            if len(rows) < page:
                break
            skip += page


    # ---- form management (used by the Admin tab's report-form manager)

    def app_users(self):
        r = self.s.get(f"{self.url}/v1/projects/{self.project}/app-users", timeout=30)
        r.raise_for_status()
        return [{"id": a["id"], "name": a["displayName"]} for a in r.json() if not a.get("deletedAt")]

    def publish_form(self, form_id: str, xlsx: bytes, app_user_ids, version: str):
        """Upload an XLSForm (new form or new draft), publish it and give the chosen phone accounts access."""
        base = f"{self.url}/v1/projects/{self.project}/forms"
        headers = {"Content-Type": XLSX, "X-XlsForm-FormId-Fallback": form_id}
        r = self.s.post(f"{base}?ignoreWarnings=true", data=xlsx, headers=headers, timeout=120)
        if r.status_code == 409:
            r = self.s.post(f"{base}/{form_id}/draft?ignoreWarnings=true", data=xlsx, headers=headers, timeout=120)
        if r.status_code >= 400:
            raise RuntimeError(f"ODK Central refused the form: {r.text[:300]}")
        r = self.s.post(f"{base}/{form_id}/draft/publish", params={"version": version}, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"Publishing failed: {r.text[:300]}")
        roles = {x["system"]: x["id"] for x in self.s.get(f"{self.url}/v1/roles", timeout=30).json()}
        for uid in app_user_ids:
            r = self.s.post(f"{base}/{form_id}/assignments/{roles['app-user']}/{int(uid)}", timeout=30)
            if r.status_code not in (200, 409):
                raise RuntimeError(f"Could not give phone account {uid} access: {r.text[:200]}")


def forms_to_sync(db: Session):
    return list(INGESTERS) + [x.form_id for x in db.query(ReportForm).filter(ReportForm.active.is_(True))]


def run_sync(db: Session, central: Central | None = None) -> dict:
    """Pull new submissions for every form, including active report forms. Returns counts per form."""
    central = central or Central()
    counts = {}
    for form_id in forms_to_sync(db):
        state = db.get(SyncState, form_id) or SyncState(form_id=form_id, count=0)
        n, latest = 0, state.last_submission
        try:
            for sub in central.submissions(form_id, since=state.last_submission):
                if ingest(db, form_id, sub):
                    n += 1
                sd = sub.get("__system", {}).get("submissionDate")
                if sd and (latest is None or sd > latest):
                    latest = sd
        except FormMissing:
            db.rollback()
            counts[form_id] = "not published"
            continue
        state.last_submission, state.last_run, state.count = latest, datetime.utcnow(), (state.count or 0) + n
        db.merge(state)
        db.commit()
        counts[form_id] = n
    idsp.capture_signals(db)      # IDSP-relevant parts of everyone else's records become signals to verify
    return counts
