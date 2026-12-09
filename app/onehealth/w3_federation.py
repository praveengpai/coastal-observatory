"""X14 Federation, replication and evaluation: logic (routes in app/ext_oh_w3_federation.py, docs/OH_W3_FEDERATION.md).

Read-only over existing data (idsp.weekly, oh_signal, geo_*, onboarding tables); writes only oh_w3_fed_* tables.
Nothing here ever returns names, phones, household ids, sample ids or case ids.
"""
import csv
import hashlib
import io
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .. import idsp
from ..models import GeoDistrict, GeoLsgi, GeoWard, Household, WaterSample
from ..onboarding_models import AshaWard
from .common import suppress
from .core_tables import OhSignal
from .joint_tables import OhJointAgreement
from .w3_federation_tables import OhW3FedEpicap, OhW3FedExport, OhW3FedStage

PARTNERS = Path(__file__).with_name("w3_federation_partners.json")
CHANNELS = ("ihip", "nohm", "state")
SCHEMA_VERSION = "oh-nohm-aggregate/1.0"
STATE_VERBS = ("verified", "monitoring", "escalated")


def partners() -> dict:
    with open(os.environ.get("OBS_OH_W3_FED_PARTNERS") or PARTNERS, encoding="utf-8") as f:
        return json.load(f)


def destination(channel: str) -> dict:
    d = dict(partners()["destinations"][channel])
    c = d.get("connector", {})
    d["connector"] = {"enabled": bool(c.get("enabled")) and bool(c.get("url")) and bool(os.environ.get(c.get("token_env", ""), "")),
                      "url_set": bool(c.get("url")), "token_env": c.get("token_env")}
    return d


# ------------------------------------------------------------------ dataset catalogue (NOHM)
DATASETS = [
    {"id": "idsp_weekly_sp", "title": "IDSP weekly syndromic and presumptive counts (Form S, P)", "pillar": "human",
     "spatial": "site (LSGI group), LGD code of LSGI", "temporal": "week, Monday to Sunday", "licence": "Government data-sharing agreement (X7)",
     "steward": "District Surveillance Officer", "frequency": "weekly", "standard": "IHIP case definitions", "level": "aggregate",
     "shareable": "aggregate site-week; verified cases only; no individual rows", "channels": ["ihip"]},
    {"id": "idsp_weekly_l", "title": "IDSP weekly laboratory results (Form L style)", "pillar": "human",
     "spatial": "site", "temporal": "week", "licence": "Government data-sharing agreement (X7)", "steward": "District Surveillance Officer",
     "frequency": "weekly", "standard": "IHIP case definitions; FHIR-style Observation fields (test, result, date)", "level": "de-identified",
     "shareable": "test, result, sample date, provisional diagnosis; specimen and case ids removed", "channels": ["ihip"]},
    {"id": "signals_ward_week", "title": "One Health signal counts by pillar, ward and week", "pillar": "onehealth",
     "spatial": "ward (LGD code of LSGI plus ward number)", "temporal": "week (ISO, Monday start)", "licence": "CC BY 4.0 for aggregates (proposed)",
     "steward": "Project coordinator", "frequency": "weekly", "standard": "GeoJSON-ready ids; WOAH names for animal kinds", "level": "aggregate ward-week",
     "shareable": "counts of 1 to 4 are suppressed", "channels": ["nohm"]},
    {"id": "animal_events_ward_week", "title": "Animal disease events (WOAH-listed names)", "pillar": "animal",
     "spatial": "ward", "temporal": "week", "licence": "To be agreed with Animal Husbandry", "steward": "Veterinary partner",
     "frequency": "weekly", "standard": "WOAH disease names", "level": "aggregate ward-week",
     "shareable": "counts only; holder and owner details never shared", "channels": ["nohm"]},
    {"id": "water_quality_ward_week", "title": "Drinking and coastal water quality results", "pillar": "environment",
     "spatial": "ward or coastal cell", "temporal": "week", "licence": "To be agreed with CSIR-NIO", "steward": "Environment lead (CSIR-NIO)",
     "frequency": "weekly", "standard": "CSV, GeoJSON points for coastal stations", "level": "aggregate ward-week",
     "shareable": "percent positive and counts; household location never shared", "channels": ["nohm"]},
    {"id": "biodiversity_records", "title": "Wildlife and biodiversity records (preview)", "pillar": "animal",
     "spatial": "grid cell, coordinates generalised", "temporal": "day", "licence": "CC BY 4.0 (proposed)", "steward": "Forest and wildlife partner (to be confirmed)",
     "frequency": "monthly", "standard": "Darwin Core", "level": "de-identified", "shareable": "species, count, generalised location",
     "channels": ["nohm"]},
    {"id": "x4_cross_pillar", "title": "Verified cross-pillar signals (X4 fusion)", "pillar": "onehealth",
     "spatial": "ward or coastal cell", "temporal": "event", "licence": "Government data-sharing agreement (X7)", "steward": "Joint review committee",
     "frequency": "on verification", "standard": "GeoJSON-ready; WOAH names where animal", "level": "de-identified",
     "shareable": "title, pillars, severity, place code; no names or phones", "channels": ["state"]},
]
NEVER = "Never shared: names, phones, addresses, household ids, case ids, sample ids, free text from reporters."


def catalogue() -> list[dict]:
    return DATASETS


# ------------------------------------------------------------------ helpers
def week_of(d: date) -> date:
    return idsp.week_start(d)


def lsgi_codes_by_site(db: Session) -> dict:
    """site_code -> list of {lsgi_id, lgd_code, name}, from geo_ward.site_code (read only)."""
    out: dict = {}
    q = (db.query(GeoWard.site_code, GeoLsgi).join(GeoLsgi, GeoLsgi.id == GeoWard.lsgi_id)
         .filter(GeoWard.active.is_(True), GeoWard.site_code.isnot(None)))
    for site, l in q:
        lst = out.setdefault(site, [])
        if all(x["lsgi_id"] != l.id for x in lst):
            lst.append({"lsgi_id": l.id, "lgd_code": l.lgd_code or "", "name": l.name_en})
    return out


def ward_lgd(db: Session) -> dict:
    """ward id -> (lsgi lgd code or '', ward_no)."""
    q = db.query(GeoWard.id, GeoWard.ward_no, GeoLsgi.lgd_code).join(GeoLsgi, GeoLsgi.id == GeoWard.lsgi_id)
    return {i: (lg or "", no) for i, no, lg in q}


def agreement_for(db: Session, channel: str, agreement_id: int | None = None) -> dict:
    """Agreement reference from the X7 governance register: the one asked for, else the latest signed one that
    mentions the destination. Read only; None when the register has nothing."""
    try:
        if agreement_id:
            a = db.get(OhJointAgreement, agreement_id)
        else:
            words = {"ihip": ("ihip", "idsp"), "nohm": ("nohm", "icmr"), "state": ("one health centre", "state")}[channel]
            a = None
            for x in db.query(OhJointAgreement).filter(OhJointAgreement.status == "signed").order_by(OhJointAgreement.id.desc()):
                blob = " ".join([x.title or "", x.parties or "", x.data_scope or ""]).lower()
                if any(w in blob for w in words):
                    a = x
                    break
    except Exception:
        return {"id": None, "ref": None}
    return {"id": a.id, "ref": f"{a.kind}: {a.title}"[:300]} if a else {"id": None, "ref": None}


def log_export(db: Session, p, channel: str, dataset: str, period: str, fmt: str, rows: int, delivery: str = "downloaded",
               agreement_id: int | None = None, note: str | None = None) -> OhW3FedExport:
    ag = agreement_for(db, channel, agreement_id)
    r = OhW3FedExport(by_user=p.username, by_role=p.role, channel=channel, dataset=dataset, period=period, fmt=fmt,
                      rows=rows, destination=destination(channel)["name"][:120], delivery=delivery,
                      agreement_id=ag["id"], agreement_ref=ag["ref"], note=note)
    db.add(r)
    db.flush()
    return r


def ledger_dict(r: OhW3FedExport) -> dict:
    return {"id": r.id, "at": r.at.isoformat(timespec="seconds"), "who": r.by_user, "role": r.by_role, "channel": r.channel,
            "dataset": r.dataset, "period": r.period, "format": r.fmt, "rows": r.rows, "destination": r.destination,
            "delivery": r.delivery, "agreement_id": r.agreement_id, "agreement_ref": r.agreement_ref, "note": r.note}


def to_csv(rows: list[list]) -> str:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()


# ------------------------------------------------------------------ 1. IHIP export
IHIP_HEAD = ["form", "site", "lgd_lsgi_codes", "code", "ihip_case_definition", "male_le5", "male_gt5", "female_le5",
             "female_gt5", "age_or_sex_unknown", "total", "week_start", "week_end"]


def ihip_export(db: Session, codes: list[str], ws: date) -> dict:
    """Weekly S/P/L aggregates per site from idsp.weekly (verified cases only), with LGD codes of the site's LSGIs."""
    lg = lsgi_codes_by_site(db)
    rows, lab, pending, sites = [], [], 0, []
    for code in codes:
        d = idsp.weekly(db, [code], ws)
        codes_txt = ";".join(x["lgd_code"] or "?" for x in lg.get(code, [])) or "?"
        sites.append({"site": code, "lgd_lsgi_codes": codes_txt, "state": d["sites"][0]["state"] if d["sites"] else "", "verified": d["verified"]})
        pending += d["pending"]
        for form, items in (("S", d["form_s"]), ("P", d["form_p"])):
            for r in items:
                rows.append({"form": form, "site": code, "lgd_lsgi_codes": codes_txt, "code": r["code"],
                             "ihip_case_definition": r["label"], "male_le5": r["m_le5"], "male_gt5": r["m_gt5"],
                             "female_le5": r["f_le5"], "female_gt5": r["f_gt5"], "age_or_sex_unknown": r["unknown"],
                             "total": r["total"], "week_start": d["week_start"], "week_end": d["week_end"]})
        for r in d["form_l"]:
            lab.append({"form": "L", "site": code, "lgd_lsgi_codes": codes_txt, "test": r["test"], "result": r["result"],
                        "sample_on": r["sample_on"], "provisional": r["provisional"], "week_start": d["week_start"]})
    return {"week_start": ws.isoformat(), "week_end": (ws + timedelta(days=6)).isoformat(), "label": idsp.week_label(ws),
            "form_sp": rows, "form_l": lab, "sites": sites, "pending_verification": pending,
            "lgd_note": "LGD code of each LSGI whose wards belong to the site; '?' means the code is not yet loaded in geo_lsgi.",
            "row_count": len(rows) + len(lab)}


def ihip_csv(data: dict) -> str:
    out = [IHIP_HEAD] + [[r[k] for k in IHIP_HEAD] for r in data["form_sp"]]
    lh = ["form", "site", "lgd_lsgi_codes", "test", "result", "sample_on", "provisional", "week_start"]
    out += [[]] + [lh] + [[r[k] for k in lh] for r in data["form_l"]]
    return to_csv(out)


# ------------------------------------------------------------------ 2. NOHM aggregate
def nohm_export(db: Session, weeks: int = 12, today: date | None = None) -> dict:
    """Counts of oh_signal by pillar, ward and ISO week. Counts of 1 to 4 are always suppressed (null)."""
    today = today or date.today()
    start = week_of(today) - timedelta(weeks=max(1, min(weeks, 52)) - 1)
    wl = ward_lgd(db)
    agg: dict = {}
    for s in db.query(OhSignal).filter(OhSignal.raised_at >= datetime.combine(start, datetime.min.time()),
                                       OhSignal.status != "discarded"):
        w = week_of(s.raised_at.date()).isoformat()
        place = ("ward", s.ward_id) if s.ward_id else (("cell", s.oh_site_code) if s.oh_site_code else ("none", None))
        k = (w, s.pillar, place)
        agg[k] = agg.get(k, 0) + 1
    rows = []
    for (w, pillar, (kind, ref)), n in sorted(agg.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2]))):
        lgd, wno = wl.get(ref, ("", None)) if kind == "ward" else ("", None)
        rows.append({"week_start": w, "pillar": pillar, "place_type": kind, "lgd_lsgi_code": lgd or None,
                     "ward_no": wno, "cell_code": ref if kind == "cell" else None, "signals": suppress(n, False),
                     "suppressed": suppress(n, False) is None})
    return {"schema": SCHEMA_VERSION, "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "period": {"from": start.isoformat(), "weeks": weeks}, "rows": rows, "row_count": len(rows),
            "never_shared": NEVER}


NOHM_SCHEMA = {
    "schema": SCHEMA_VERSION,
    "description": "Aggregate One Health signal counts by pillar, place and ISO week (Monday start).",
    "fields": {"week_start": "date, YYYY-MM-DD", "pillar": "human | animal | environment",
               "place_type": "ward | cell | none", "lgd_lsgi_code": "LGD code of the LSGI, null when not loaded",
               "ward_no": "ward number inside the LSGI, null for cells", "cell_code": "coastal cell code (environment)",
               "signals": "integer count, null when 1 to 4 (suppressed)", "suppressed": "true when signals is null"},
}


# ------------------------------------------------------------------ 3. state feed
def state_feed(db: Session, days: int = 30) -> dict:
    """Outbound event feed: verified X4 cross-pillar signals only. No names, phones or free text from reporters."""
    since = datetime.utcnow() - timedelta(days=max(1, min(days, 365)))
    wl = ward_lgd(db)
    out = []
    for s in db.query(OhSignal).filter(OhSignal.source_module == "X4", OhSignal.status.in_(STATE_VERBS),
                                       OhSignal.raised_at >= since).order_by(OhSignal.raised_at.desc()):
        lgd, wno = wl.get(s.ward_id, ("", None)) if s.ward_id else ("", None)
        out.append({"signal_id": s.id, "raised_at": s.raised_at.isoformat(timespec="seconds"), "title": s.title_en,
                    "severity": s.severity, "status": s.status, "pillars": (s.detail or {}).get("pillars", []),
                    "rule": (s.detail or {}).get("rule"), "lgd_lsgi_code": lgd or None, "ward_no": wno,
                    "cell_code": s.oh_site_code, "lat": round(s.lat, 2) if s.lat is not None else None,
                    "lon": round(s.lon, 2) if s.lon is not None else None})
    return {"schema": "oh-state-event-feed/1.0", "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "events": out, "row_count": len(out), "never_shared": NEVER}


def json_text(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ 5. LSGI replication
STAGES = [("mou", "MoU signed with the LSGI", True), ("wards", "Ward list loaded", False), ("asha", "ASHA logins issued", False),
          ("qr", "QR stickers printed and placed", True), ("survey", "First household survey", False),
          ("water", "First water sample", False), ("review", "Joint review held", True)]
CORE_STAGES = ("wards", "asha", "survey", "water")        # all four = the LSGI is operating ("onboarded")


def _manual(db: Session) -> dict:
    return {(r.lsgi_key, r.stage): r for r in db.query(OhW3FedStage)}


def _auto(db: Session, lsgi_id: int) -> dict:
    wids = [w for (w,) in db.query(GeoWard.id).filter(GeoWard.lsgi_id == lsgi_id, GeoWard.active.is_(True))]
    if not wids:
        return {"wards": 0, "asha": 0, "survey": 0, "water": 0}
    hh = db.query(Household.hh_id).filter((Household.issued_ward_id.in_(wids)) | (Household.current_ward_id.in_(wids)))
    n_hh = hh.count()
    water = db.query(WaterSample).filter(WaterSample.hh_id.in_(hh.subquery().select())).count() if n_hh else 0
    return {"wards": len(wids), "asha": db.query(AshaWard).filter(AshaWard.ward_id.in_(wids)).count(),
            "survey": n_hh, "water": water}


def _stage_rows(auto: dict | None, key: str, man: dict) -> list[dict]:
    out = []
    for code, label, manual_only in STAGES:
        m = man.get((key, code))
        n = (auto or {}).get(code)
        done = bool(m and m.done) or bool(n)
        out.append({"stage": code, "label": label, "done": done, "auto": bool(n) and not (m and m.done),
                    "count": n if auto is not None and not manual_only else None,
                    "done_on": m.done_on.isoformat() if m and m.done_on else None, "note": m.note if m else None})
    return out


def replication(db: Session) -> dict:
    p = partners()
    man = _manual(db)
    live, seen_lgd = [], set()
    names = {d.code: d.name_en for d in db.query(GeoDistrict)}
    for l in db.query(GeoLsgi).order_by(GeoLsgi.district_code, GeoLsgi.lsgi_no):
        key = f"geo:{l.id}"
        st = _stage_rows(_auto(db, l.id), key, man)
        core = all(s["done"] for s in st if s["stage"] in CORE_STAGES)
        live.append({"key": key, "name": l.name_en, "district": names.get(l.district_code, l.district_code), "type": l.lsgi_type,
                     "lgd_code": l.lgd_code or "", "lgd_known": bool(l.lgd_code), "live": True, "onboarded": core,
                     "stages": st, "progress": round(100 * sum(s["done"] for s in st) / len(st))})
        if l.lgd_code:
            seen_lgd.add(l.lgd_code)
    cands = []
    for c in p["candidate_lsgis"]["items"]:
        if c.get("lgd_code") and c["lgd_code"] in seen_lgd:
            continue
        st = _stage_rows(None, c["key"], man)
        cands.append({"key": c["key"], "name": c["name"], "district": c["district"], "type": c["type"], "lgd_code": c.get("lgd_code", ""),
                      "lgd_known": bool(c.get("lgd_code")), "live": False, "onboarded": False, "placeholder": True,
                      "stages": st, "progress": round(100 * sum(s["done"] for s in st) / len(st))})
    n_on = sum(1 for x in live if x["onboarded"])
    target = p.get("target_lsgis", 10)
    return {"target": target, "onboarded": n_on, "live_listed": len(live), "lsgis": live + cands, "placeholder": True,
            "stages": [{"stage": c, "label": l, "manual": m} for c, l, m in STAGES], "onboarding_page": "/onboarding",
            "definition": "Onboarded = ward list loaded, ASHA logins issued, first survey and first water sample recorded."}


def set_stage(db: Session, p, key: str, stage: str, done: bool, note: str | None, done_on: date | None) -> OhW3FedStage:
    if stage not in {s[0] for s in STAGES}:
        raise ValueError("Unknown stage.")
    geo = {f"geo:{i}" for (i,) in db.query(GeoLsgi.id)}
    if key not in geo and key not in {c["key"] for c in partners()["candidate_lsgis"]["items"]}:
        raise ValueError("Unknown LSGI.")
    r = db.query(OhW3FedStage).filter_by(lsgi_key=key, stage=stage).first() or OhW3FedStage(lsgi_key=key, stage=stage)
    r.done, r.note, r.updated_by, r.updated_at = done, (note or None) and note[:300], p.username, datetime.utcnow()
    r.done_on = (done_on or date.today()) if done else None
    db.add(r)
    db.flush()
    return r


# ------------------------------------------------------------------ 6. OH-EpiCap
DIMENSIONS = [("O", "Organisation", "ഓർഗനൈസേഷൻ"), ("P", "Operational activities", "പ്രവർത്തന പ്രവർത്തനങ്ങൾ"), ("I", "Impact", "ഫലം")]
INDICATORS = [
    ("O1", "Formalisation", "Written agreements, roles and a joint plan between human, animal and environment sectors."),
    ("O2", "Coordination", "A standing joint body meets and acts across the three sectors."),
    ("O3", "Resources", "Staff, funding and equipment for joint surveillance are secure."),
    ("O4", "Training", "Staff in all sectors are trained for One Health surveillance."),
    ("P1", "Data collection and sharing", "Data are collected in a harmonised way and shared across sectors."),
    ("P2", "Analysis and interpretation", "Data from the sectors are analysed and interpreted together."),
    ("P3", "Communication", "Findings reach decision makers and communities in time."),
    ("P4", "Preparedness and response", "Joint investigation and response happen when a signal is raised."),
    ("I1", "Technical outcomes", "Surveillance is timely, complete and detects events earlier."),
    ("I2", "Collaboration outcomes", "Collaboration adds value that single sectors could not reach."),
    ("I3", "Health and policy outcomes", "Findings change decisions and reduce illness or loss."),
    ("I4", "Sustainability", "The system is evaluated and improved, and would continue without project funding."),
]
EPICAP_NOTE = ("Working adaptation of the OH-EpiCap tool (3 dimensions, 4 targets each, indicators scored 1 to 4). "
               "Wording of targets and indicators must be checked against the published tool before a report is released.")
ROUNDS = ("baseline", "followup", "external")


def epicap_clean(scores: dict) -> dict:
    codes = {i[0] for i in INDICATORS}
    out = {}
    for k, v in (scores or {}).items():
        if k not in codes:
            raise ValueError(f"Unknown indicator {k}.")
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError(f"Score for {k} must be 1, 2, 3 or 4.")
        if n not in (1, 2, 3, 4):
            raise ValueError(f"Score for {k} must be 1, 2, 3 or 4.")
        out[k] = n
    return out


def epicap_summary(scores: dict) -> dict:
    dims = []
    for d, name, ml in DIMENSIONS:
        vals = [scores[i[0]] for i in INDICATORS if i[0].startswith(d) and i[0] in scores]
        dims.append({"dim": d, "name": name, "mean": round(sum(vals) / len(vals), 2) if vals else None, "scored": len(vals)})
    allv = list(scores.values())
    return {"dimensions": dims, "overall": round(sum(allv) / len(allv), 2) if allv else None, "scored": len(allv), "of": len(INDICATORS)}


def epicap_dict(r: OhW3FedEpicap) -> dict:
    return {"id": r.id, "round": r.round, "assessed_on": r.assessed_on.isoformat(), "assessor": r.assessor, "scores": r.scores or {},
            "notes": r.notes, "published": bool(r.published), "report_ref": r.report_ref, "entered_by": r.entered_by,
            "summary": epicap_summary(r.scores or {})}


def evaluation(db: Session) -> dict:
    latest: dict = {}
    for r in db.query(OhW3FedEpicap).order_by(OhW3FedEpicap.assessed_on, OhW3FedEpicap.id):
        latest[r.round] = r
    ev = partners()["external_evaluator"]
    return {"note": EPICAP_NOTE, "dimensions": [{"dim": d, "name": n, "name_ml": m} for d, n, m in DIMENSIONS],
            "indicators": [{"code": c, "target": t, "text": x, "dim": c[0]} for c, t, x in INDICATORS],
            "rounds": {k: epicap_dict(v) for k, v in latest.items()}, "external_evaluator": ev,
            "external_published": bool(latest.get("external") and latest["external"].published), "reused_from_x12": False}


def save_epicap(db: Session, p, rnd: str, scores: dict, assessor: str | None, notes: str | None, on: date | None) -> OhW3FedEpicap:
    if rnd not in ROUNDS:
        raise ValueError("Round must be baseline, followup or external.")
    r = OhW3FedEpicap(round=rnd, scores=epicap_clean(scores), assessor=(assessor or p.username)[:120], notes=notes,
                      assessed_on=on or date.today(), entered_by=p.username)
    db.add(r)
    db.flush()
    return r


# ------------------------------------------------------------------ 7. done when
def done_when(db: Session) -> dict:
    rep = replication(db)
    last = {c: db.query(OhW3FedExport).filter(OhW3FedExport.channel == c, OhW3FedExport.delivery == "downloaded")
            .order_by(OhW3FedExport.at.desc()).first() for c in CHANNELS}
    ev = evaluation(db)
    f = lambda r: r.at.date().isoformat() if r else None
    return {"lsgis": {"n": rep["onboarded"], "target": rep["target"], "met": rep["onboarded"] >= rep["target"]},
            "ihip": {"last_export": f(last["ihip"]), "met": bool(last["ihip"])},
            "nohm": {"last_export": f(last["nohm"]), "met": bool(last["nohm"])},
            "state": {"last_export": f(last["state"])},
            "evaluation": {"published": ev["external_published"], "met": ev["external_published"]},
            "all_met": rep["onboarded"] >= rep["target"] and bool(last["ihip"]) and bool(last["nohm"]) and ev["external_published"]}


def overview(db: Session) -> dict:
    return {"done_when": done_when(db), "destinations": {c: destination(c) for c in CHANNELS},
            "placeholder": True, "ledger_rows": db.query(OhW3FedExport).count()}


# ------------------------------------------------------------------ demo (invented, no DB writes)
DEMO_NOTE = "Sample data for illustration, not real observations."


def demo_ihip(ws: date) -> dict:
    we = ws + timedelta(days=6)
    def r(form, site, code, label, a, b, c, d, e):
        return {"form": form, "site": site, "lgd_lsgi_codes": "?", "code": code, "ihip_case_definition": label, "male_le5": a,
                "male_gt5": b, "female_le5": c, "female_gt5": d, "age_or_sex_unknown": e, "total": a + b + c + d + e,
                "week_start": ws.isoformat(), "week_end": we.isoformat()}
    sp = [r("S", "DEMO-A", "lws", "Loose watery stools (sample)", 2, 5, 3, 6, 0), r("S", "DEMO-A", "fever_lt7", "Only fever, less than 7 days (sample)", 1, 4, 2, 3, 0),
          r("P", "DEMO-B", "hav", "Hepatitis A (sample)", 0, 2, 0, 1, 0)]
    lab = [{"form": "L", "site": "DEMO-A", "lgd_lsgi_codes": "?", "test": "HAV IgM (sample)", "result": "positive",
            "sample_on": ws.isoformat(), "provisional": "Hepatitis A (sample)", "week_start": ws.isoformat()}]
    return {"week_start": ws.isoformat(), "week_end": we.isoformat(), "label": idsp.week_label(ws), "form_sp": sp, "form_l": lab,
            "sites": [{"site": "DEMO-A", "lgd_lsgi_codes": "?", "state": "Reported", "verified": 21}, {"site": "DEMO-B", "lgd_lsgi_codes": "?", "state": "Reported", "verified": 3}],
            "pending_verification": 4, "lgd_note": "Sample data.", "row_count": 4, "demo": True, "note": DEMO_NOTE}


def demo_nohm(weeks: int = 12) -> dict:
    ws = week_of(date.today())
    rows = []
    for i, (pillar, n) in enumerate([("human", 14), ("animal", 3), ("environment", 8), ("human", 6), ("environment", 2)]):
        rows.append({"week_start": (ws - timedelta(weeks=i % 3)).isoformat(), "pillar": pillar, "place_type": "ward", "lgd_lsgi_code": None,
                     "ward_no": str(i + 1), "cell_code": None, "signals": suppress(n, False), "suppressed": suppress(n, False) is None})
    return {"schema": SCHEMA_VERSION, "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z", "period": {"from": ws.isoformat(), "weeks": weeks},
            "rows": rows, "row_count": len(rows), "never_shared": NEVER, "demo": True, "note": DEMO_NOTE}


def demo_state() -> dict:
    ev = [{"signal_id": 0, "raised_at": datetime.utcnow().isoformat(timespec="seconds"), "title": "Sample: fish kill with diarrhoea cases in same ward",
           "severity": "warning", "status": "verified", "pillars": ["animal", "human"], "rule": "F1", "lgd_lsgi_code": None, "ward_no": "7",
           "cell_code": None, "lat": 9.97, "lon": 76.25}]
    return {"schema": "oh-state-event-feed/1.0", "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z", "events": ev,
            "row_count": 1, "never_shared": NEVER, "demo": True, "note": DEMO_NOTE}


def demo_ledger() -> list[dict]:
    now = datetime.utcnow()
    return [{"id": -i, "at": (now - timedelta(days=7 * i)).isoformat(timespec="seconds"), "who": "sample.dso", "role": "dso", "channel": c,
             "dataset": d, "period": "sample week", "format": f, "rows": n, "destination": c.upper() + " (sample)", "delivery": "downloaded",
             "agreement_id": None, "agreement_ref": "Sample DSA", "note": "sample"}
            for i, (c, d, f, n) in enumerate([("ihip", "idsp_weekly_sp", "csv", 42), ("nohm", "signals_ward_week", "json", 18), ("state", "x4_cross_pillar", "json", 2)], 1)]


def demo_replication() -> dict:
    def mk(i, name, dist, done_n, live):
        st = [{"stage": c, "label": l, "done": k < done_n, "auto": live and k < done_n and not m, "count": None, "done_on": None, "note": None}
              for k, (c, l, m) in enumerate(STAGES)]
        return {"key": f"demo-{i}", "name": name + " (sample)", "district": dist, "type": "gp", "lgd_code": "", "lgd_known": False, "live": live,
                "onboarded": done_n >= 6, "placeholder": True, "stages": st, "progress": round(100 * done_n / len(STAGES))}
    l = [mk(1, "Sample panchayat A", "Ernakulam", 7, True), mk(2, "Sample panchayat B", "Alappuzha", 6, True), mk(3, "Sample municipality C", "Thiruvananthapuram", 3, False),
         mk(4, "Sample panchayat D", "Alappuzha", 1, False)]
    return {"target": 10, "onboarded": 2, "live_listed": 2, "lsgis": l, "placeholder": True, "demo": True, "note": DEMO_NOTE,
            "stages": [{"stage": c, "label": lb, "manual": m} for c, lb, m in STAGES], "onboarding_page": "/onboarding",
            "definition": "Onboarded = ward list loaded, ASHA logins issued, first survey and first water sample recorded."}


def demo_evaluation() -> dict:
    ev = evaluation_shape()
    base = {c: s for c, s in zip([i[0] for i in INDICATORS], [1, 2, 1, 2, 2, 1, 2, 1, 1, 2, 1, 1])}
    fol = {c: min(4, v + 1) for c, v in base.items()}
    ext = {c: max(1, min(4, v + (1 if i % 3 else 0))) for i, (c, v) in enumerate(base.items())}
    mk = lambda rnd, sc, pub: {"id": 0, "round": rnd, "assessed_on": date.today().isoformat(), "assessor": "Sample", "scores": sc, "notes": None,
                               "published": pub, "report_ref": None, "entered_by": "sample", "summary": epicap_summary(sc)}
    ev["rounds"] = {"baseline": mk("baseline", base, False), "followup": mk("followup", fol, False), "external": mk("external", ext, False)}
    ev.update({"demo": True, "note_demo": DEMO_NOTE})
    return ev


def evaluation_shape() -> dict:
    ev = partners()["external_evaluator"]
    return {"note": EPICAP_NOTE, "dimensions": [{"dim": d, "name": n, "name_ml": m} for d, n, m in DIMENSIONS],
            "indicators": [{"code": c, "target": t, "text": x, "dim": c[0]} for c, t, x in INDICATORS], "rounds": {},
            "external_evaluator": ev, "external_published": False, "reused_from_x12": False}


def demo_done_when() -> dict:
    return {"lsgis": {"n": 2, "target": 10, "met": False}, "ihip": {"last_export": date.today().isoformat(), "met": True},
            "nohm": {"last_export": None, "met": False}, "state": {"last_export": None}, "evaluation": {"published": False, "met": False}, "all_met": False}
