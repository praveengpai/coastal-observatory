"""From alert to action (Epidemic engine stages 3-7): playbooks, drafted response plans, approvals, hand-over
of tasks, QR follow-ups, situation reports and the before/after learning loop.

Advise, never decide: everything drafted here is labelled "AI-drafted (rules/template)" until the medical officer
(and the DSO where the alert goes to the DSO) approves it; only the DSO can mark an outbreak declared; clinical
measures are always "MO to decide per state protocol". Every step is written to epi_log (who, when, diff).
"""
import hashlib
import hmac
import json
import math
import os
from collections import Counter, defaultdict
from datetime import timezone as _tz
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from . import epidemic_draft as drafting
from . import epidemic_rules as rules
from .epidemic_models import EpiLog, EpiPlaybook, EpiResponse, EpiRisk, EpiSitrep, EpiTask
from .reports import CONDITION_LABEL
from .models import (AddonResponse, Household, HouseholdPII, HouseholdSource, HouseholdSurvey, IdspAlert, IdspCase,
                     IdspOrigin, Person, Report, StationRecord, WaterSource)

PB_DIR = Path(__file__).parent / "playbooks"
FIELD_ROLES = ("asha", "jphn")
OUTCOMES = ("recovered", "still_ill", "worse", "referred", "admitted", "died")
CARE = ("none", "home", "pharmacy", "govt", "private", "admitted")
OUTCOME_ML = {"recovered": "സുഖപ്പെട്ടു", "still_ill": "ഇപ്പോഴും അസുഖം", "worse": "കൂടുതൽ മോശം",
              "referred": "റഫർ ചെയ്തു", "admitted": "ആശുപത്രിയിൽ പ്രവേശിപ്പിച്ചു", "died": "മരിച്ചു"}
FOLLOWUP_DAYS = (3, 7)
LOOKBACK_DAYS = 14

from . import profile as _profile  # noqa: E402
IST_TZ = _profile.tz()                        # the deployment's local time zone (name kept); stored times are UTC
IST_OFFSET = _profile.utc_offset()            # its current UTC offset


def log(db: Session, p, entity: str, entity_id, action: str, detail: dict | None = None):
    db.add(EpiLog(username=getattr(p, "username", p if isinstance(p, str) else None),
                  role=getattr(p, "role", None), entity=entity, entity_id=entity_id, action=action,
                  detail=detail or {}))


def _iso(x):
    return x.isoformat() if x else None


# ================================================================== playbooks

def load_playbooks(db: Session) -> list:
    """Load app/playbooks/*.json. A changed file becomes a NEW version that needs MO and DSO approval again."""
    added = []
    for f in sorted(PB_DIR.glob("*.json")):
        body = json.loads(f.read_text(encoding="utf-8"))
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        key = body["key"]
        latest = db.query(EpiPlaybook).filter_by(key=key).order_by(EpiPlaybook.version.desc()).first()
        if latest and latest.digest == digest:
            continue
        pb = EpiPlaybook(key=key, version=(latest.version + 1) if latest else 1, title=body["title"], body=body,
                         digest=digest)
        db.add(pb)
        db.flush()
        log(db, "system", "playbook", pb.id, "version_loaded", {"key": key, "version": pb.version, "file": f.name})
        added.append(pb)
    db.commit()
    return added


def playbook_approved(pb: EpiPlaybook | None) -> bool:
    return bool(pb and pb.mo_at and pb.dso_at and not pb.retired)


def usable_playbook(db: Session, key: str) -> EpiPlaybook | None:
    """The newest approved version; if none is approved yet, the newest draft (plans then say so)."""
    rows = db.query(EpiPlaybook).filter_by(key=key).order_by(EpiPlaybook.version.desc()).all()
    return next((pb for pb in rows if playbook_approved(pb)), rows[0] if rows else None)


def approve_playbook(db: Session, pb: EpiPlaybook, p):
    now = datetime.utcnow()
    if p.role == "mo":
        if pb.mo_at:
            raise ValueError("The MO has already approved this version.")
        pb.mo_by, pb.mo_at = p.username, now
    elif p.role == "dso":
        if pb.dso_at:
            raise ValueError("The DSO has already approved this version.")
        pb.dso_by, pb.dso_at = p.username, now
    else:
        raise PermissionError("Only the MO and the DSO approve playbooks.")
    log(db, p, "playbook", pb.id, f"approved_{p.role}", {"key": pb.key, "version": pb.version})
    db.commit()


def playbook_view(pb: EpiPlaybook) -> dict:
    return {"id": pb.id, "key": pb.key, "version": pb.version, "title": pb.title, "body": pb.body,
            "approved": playbook_approved(pb), "mo_by": pb.mo_by, "mo_at": _iso(pb.mo_at), "dso_by": pb.dso_by,
            "dso_at": _iso(pb.dso_at), "loaded_at": _iso(pb.loaded_at),
            "status": "APPROVED for use" if playbook_approved(pb) else pb.body.get("banner", "DRAFT"),
            "learning": pb.learning or []}


# ================================================================== drafting a plan

ALERT_PLAYBOOK = {"add_cluster": "diarrhoea", "immediate": "diarrhoea", "baseline": "diarrhoea",
                  "jaundice_cluster": "jaundice", "lepto": "leptospirosis"}


def playbook_for_cases(cases) -> str | None:
    votes = Counter()
    for c in cases:
        ds = rules.case_diseases(c)
        if "lepto" in ds:
            votes["leptospirosis"] += 1
        elif ds & {"hepatitis", "typhoid"}:
            votes["jaundice"] += 1
        elif ds & {"add", "cholera"}:
            votes["diarrhoea"] += 1
    if not votes:
        return None
    best = max(votes.values())
    for k in ("diarrhoea", "jaundice", "leptospirosis"):
        if votes.get(k) == best:
            return k


def _alert_cases(db: Session, a: IdspAlert):
    ids = [int(x) for x in (a.case_ids or "").split()]
    return db.query(IdspCase).filter(IdspCase.id.in_(ids or [0])).all()


def _unit_households(db: Session, unit_key: str):
    if unit_key.startswith("W"):
        wid = int(unit_key[1:])
        return db.query(Household).filter((Household.current_ward_id == wid) |
                                          ((Household.current_ward_id.is_(None)) & (Household.issued_ward_id == wid))).all()
    site = unit_key[2:]
    return db.query(Household).filter(Household.site_code == site, Household.current_ward_id.is_(None),
                                      Household.issued_ward_id.is_(None)).all()


def _vulnerability(db: Session, hh_ids: list) -> dict:
    """hh_id -> {over60, over70, under5, icope}. ICOPE-type flags come from camp geriatric / fall / memory screening."""
    out = defaultdict(lambda: {"over60": 0, "over70": 0, "under5": 0, "icope": False})
    ids = list(set(hh_ids)) or [""]
    people = db.query(Person).filter(Person.hh_id.in_(ids)).all()
    by_person = {}
    for p in people:
        v = out[p.hh_id]
        by_person[p.person_id] = p.hh_id
        if p.age is not None:
            v["over60"] += p.age >= 60
            v["over70"] += p.age >= 70
            v["under5"] += p.age < 5
    for s in db.query(HouseholdSurvey).filter(HouseholdSurvey.hh_id.in_(ids)):
        v = out[s.hh_id]
        v["over60"] = max(v["over60"], s.hh_n60 or 0)
        v["under5"] = max(v["under5"], s.hh_n5 or 0)
    for a in db.query(AddonResponse).filter(AddonResponse.hh_id.in_(ids)):
        v = out[a.hh_id]
        v["over60"] = max(v["over60"], a.n_over60 or 0)
        v["under5"] = max(v["under5"], a.n_under5 or 0)
    if by_person:
        for s in db.query(StationRecord).filter(StationRecord.person_id.in_(list(by_person)),
                                                StationRecord.station.in_(("geri", "fall", "dementia"))):
            d = s.data or {}
            flag = ((s.cfs or 0) >= 5 or (s.falls or 0) >= 1 or (s.minicog is not None and s.minicog <= 2) or
                    bool(s.alone) or bool(s.evac) or d.get("fall_risk") == "high" or
                    str(d.get("cognitive_concern")) in ("1", "yes", "True") or str(d.get("dementia_refer")) in ("1", "yes"))
            if flag:
                out[by_person[s.person_id]]["icope"] = True
    return out


def select_households(db: Session, unit_key: str, cases, radius_m: float, today: date, limit: int = 80) -> list:
    """Households to visit: case households, unsafe-water households, households sharing a source with them, and
    neighbours within the cluster radius; older people, young children and frailty flags first. Codes only."""
    from .idsp import _haversine_m
    homes = _unit_households(db, unit_key)
    by_id = {h.hh_id: h for h in homes}
    for c in cases:                        # case households outside the unit list (e.g. moved) still count
        if c.hh_id and c.hh_id not in by_id:
            h = db.get(Household, c.hh_id)
            if h:
                by_id[h.hh_id] = h
    reasons = defaultdict(set)
    case_hh = {c.hh_id for c in cases if c.hh_id}
    recent = (db.query(IdspCase).filter(IdspCase.hh_id.in_(list(by_id) or [""]),
                                        IdspCase.status.in_(("verified", "unverified")),
                                        IdspCase.first_reported >= today - timedelta(days=LOOKBACK_DAYS)).all())
    for c in recent:
        case_hh.add(c.hh_id)
    for h in case_hh:
        if h in by_id:
            reasons[h].add("case")
    units = rules.Units(db)
    units._hh.update(by_id)
    water = rules.water_by_unit(db, units, today).get(unit_key, {"sources": {}})
    unsafe_src = {k: v for k, v in water["sources"].items() if v["unsafe"]}
    for v in unsafe_src.values():
        if v["hh_id"] in by_id:
            reasons[v["hh_id"]].add("unsafe_water")
    links = db.query(HouseholdSource).filter(HouseholdSource.hh_id.in_(list(by_id) or [""])).all()
    src_of = defaultdict(set)
    for link in links:
        src_of[link.source_id].add(link.hh_id)
    bad_sources = {s for s, hs in src_of.items() if hs & case_hh} | {v["source_id"] for v in unsafe_src.values()
                                                                    if v["source_id"]}
    for s in bad_sources:
        for h in src_of.get(s, ()):
            if h not in case_hh:
                reasons[h].add("shared_source")
    located = {k: (h.lat, h.lon) for k, h in by_id.items() if h.lat is not None and h.lon is not None}
    centres = [located[h] for h in case_hh if h in located]
    if centres:
        for k, pos in located.items():
            if k not in case_hh and any(_haversine_m(pos, c) <= radius_m for c in centres):
                reasons[k].add("neighbour")
    elif case_hh and len(by_id) <= limit:
        for k in by_id:
            if k not in case_hh:
                reasons[k].add("ward")
    vul = _vulnerability(db, list(reasons))
    words = {"case": "recent case in the household", "unsafe_water": "latest water result unsafe",
             "shared_source": "shares a water source with a case or an unsafe source",
             "neighbour": f"within {int(radius_m)} m of a case (active case search)",
             "ward": "in the ward (case households have no GPS point yet)"}
    pts = {"case": 4, "unsafe_water": 3, "shared_source": 2, "neighbour": 1, "ward": 1}
    out = []
    for h, rs in reasons.items():
        v = vul[h]
        score = sum(pts[r] for r in rs) + (3 if v["over70"] else 2 if v["over60"] else 0) + \
            (2 if v["under5"] else 0) + (2 if v["icope"] else 0)
        flags = []
        if v["over70"]:
            flags.append("member over 70")
        elif v["over60"]:
            flags.append("member over 60")
        if v["under5"]:
            flags.append("child under 5")
        if v["icope"]:
            flags.append("frailty / falls / memory flag")
        out.append({"hh_id": h, "reasons": [words[r] for r in sorted(rs, key=lambda r: -pts[r])],
                    "vulnerable": flags, "priority": bool(flags), "score": score, "include": True,
                    "over60": v["over60"], "over70": v["over70"], "under5": v["under5"], "icope": v["icope"]})
    out.sort(key=lambda x: (-x["score"], x["hh_id"]))
    return out[:limit]


def select_sources(db: Session, unit_key: str, cases, alerts, today: date, due: datetime, owner: str) -> list:
    out = {}

    def add(key, label, reason):
        if key in out:
            if reason not in out[key]["reason"]:
                out[key]["reason"] += f"; {reason}"
            return
        out[key] = {"key": key, "label": label, "reason": reason, "owner_role": owner, "due": _iso(due),
                    "include": True}
    for a in alerts:
        for w in (a.links or {}).get("water", []):
            if w.get("result") == "positive":
                add(f"sample:{w['sample_id']}", f"{(w.get('source') or 'source').replace('_', ' ')} sampled as "
                    f"{w['sample_id']}", "positive result near the cases: re-test after chlorination")
    case_hh = {c.hh_id for c in cases if c.hh_id}
    links = db.query(HouseholdSource).filter(HouseholdSource.hh_id.in_(list(case_hh) or [""])).all()
    srcs = {s.source_id: s for s in db.query(WaterSource).filter(
        WaterSource.source_id.in_([x.source_id for x in links] or [""]))}
    users = Counter(x.source_id for x in links)
    for sid, n in users.items():
        s = srcs.get(sid)
        add(sid, f"{(s.label if s and s.label else (s.kind if s else 'source')).replace('_', ' ')} ({sid})",
            f"used by {n} case household{'s' if n != 1 else ''}")
    shared = Counter(c.water_source for c in cases if c.water_source and "shared" in c.water_source)
    for kind, n in shared.items():
        add(f"shared:{kind}", f"{kind.replace('_', ' ')} used by the cases", f"named as the drinking source by {n} case(s)")
    units = rules.Units(db)
    for k, v in rules.water_by_unit(db, units, today).get(unit_key, {"sources": {}})["sources"].items():
        if v["unsafe"]:
            add(v["source_id"] or f"sample:{v['sample_id']}", v["label"], f"latest result unsafe ({_iso(v['on'])})")
    return list(out.values())


def estimate_stock(pb_body: dict, households: list, n_cases: int, n_sources: int) -> list:
    n_hh = sum(1 for h in households if h.get("include", True))
    n_u5 = sum(h.get("under5", 0) for h in households if h.get("include", True))
    out = []
    for item in pb_body.get("stock", []):
        q = (item.get("per_household", 0) * n_hh + item.get("per_case", 0) * n_cases +
             item.get("per_source", 0) * n_sources + item.get("per_child_u5", 0) * n_u5)
        out.append({"item": item["item"], "unit": item["unit"], "quantity": int(math.ceil(q)),
                    "basis": f"{n_hh} households, {n_cases} cases, {n_sources} sources, {n_u5} children under 5"})
    return out


def build_plan(db: Session, unit_key: str, pb: EpiPlaybook, cases, alerts, triggered_at: datetime, today: date,
               trigger_text: str, disease: str) -> dict:
    body = pb.body
    actions = []
    for a in body.get("actions", []):
        actions.append({"key": a["key"], "kind": a["kind"], "owner_role": a["owner_role"], "text_en": a["text_en"],
                        "text_ml": a.get("text_ml"), "deadline_hours": a["deadline_hours"],
                        "due": _iso(triggered_at + timedelta(hours=a["deadline_hours"])), "include": True,
                        "clinical": a["kind"] == "clinical"})
    visit = body.get("visit") or {}
    households = select_households(db, unit_key, cases, visit.get("radius_m", 500), today)
    wt = body.get("water_testing")
    sources = select_sources(db, unit_key, cases, alerts, today,
                             triggered_at + timedelta(hours=wt["deadline_hours"]), wt["owner_role"]) if wt else []
    stock = estimate_stock(body, households, len(cases), len(sources))
    en, _, _ = rules.DISEASES.get(disease, (disease, None, None))
    ctx = {"template": "plan_summary", "disease": en, "ward": rules.unit_label(db, unit_key), "trigger": trigger_text,
           "playbook": pb.title, "playbook_version": pb.version, "n_actions": len(actions),
           "n_households": len(households), "n_priority": sum(1 for h in households if h["priority"]),
           "n_sources": len(sources)}
    return {"label": drafting.DRAFT_LABEL, "summary": drafting.draft_text(ctx), "trigger": trigger_text,
            "playbook": {"id": pb.id, "key": pb.key, "version": pb.version, "title": pb.title,
                         "approved": playbook_approved(pb), "banner": None if playbook_approved(pb) else body.get("banner")},
            "case_ids": sorted(c.id for c in cases), "actions": actions,
            "visit": {"owner_role": visit.get("owner_role", "asha"), "text_en": visit.get("text_en"),
                      "text_ml": visit.get("text_ml"),
                      "due": _iso(triggered_at + timedelta(hours=visit.get("deadline_hours", 48)))},
            "households": households, "sources": sources, "stock": stock,
            "stock_note": "Estimate from household counts; the MO / pharmacist confirms quantities.",
            "advisory": dict(body.get("advisory") or {}, status="draft: needs MO approval before any public use"),
            "notes": ""}


def draft_response(db: Session, unit_key: str, pb_key: str, trigger_kind: str, alerts=(), risk: EpiRisk | None = None,
                   now: datetime | None = None, by: str = "system") -> EpiResponse | None:
    now = now or datetime.utcnow()
    today = (now + IST_OFFSET).date() if now.tzinfo is None else now.astimezone(IST_TZ).date()   # the deployment's calendar day
    pb = usable_playbook(db, pb_key)
    if pb is None:
        return None
    cases = []
    for a in alerts:
        cases += _alert_cases(db, a)
    if risk is not None and not cases:
        cases = db.query(IdspCase).filter(IdspCase.id.in_((risk.counts or {}).get("case_ids") or [0])).all()
    cases = list({c.id: c for c in cases}.values())
    triggered = min([a.opened_at for a in alerts if a.opened_at] or [now])
    diseases = set()
    for c in cases:
        diseases |= rules.case_diseases(c)
    pb_d = pb.body.get("diseases", [])
    disease = (risk.disease if risk is not None else None) or \
        next((d for d in ("cholera",) if d in diseases and d in pb_d), None) or \
        next((d for d in pb_d if d in diseases), pb_d[0] if pb_d else None)
    if alerts:
        trigger_text = "; ".join(f"IDSP alert #{a.id}: {a.title} ({a.send_to})" for a in alerts)
    else:
        trigger_text = (f"Ward risk for {rules.DISEASES.get(disease, (disease,))[0].lower()} rose to HIGH "
                        f"(week of {risk.week_start:%d %b %Y}; score {risk.score})" if risk else "Opened by hand")
    site = rules.unit_site(db, unit_key)
    plan = build_plan(db, unit_key, pb, cases, list(alerts), triggered, today, _strip_codes(trigger_text), disease)
    en = rules.DISEASES.get(disease, (disease,))[0]
    r = EpiResponse(unit_key=unit_key, ward_id=int(unit_key[1:]) if unit_key.startswith("W") else None,
                    site_code=site, playbook_key=pb_key, playbook_id=pb.id, disease=disease, trigger_kind=trigger_kind,
                    alert_ids=" ".join(str(a.id) for a in alerts), risk_id=risk.id if risk is not None else None,
                    title=f"{en}: {rules.unit_label(db, unit_key)}", dso_level=any("DSO" in (a.send_to or "") for a in alerts),
                    status="drafted", plan=plan, triggered_at=triggered, created_at=now)
    db.add(r)
    db.flush()
    log(db, by, "response", r.id, "drafted",
        {"trigger": trigger_kind, "alerts": r.alert_ids, "risk_id": r.risk_id, "playbook": f"{pb.key} v{pb.version}",
         "playbook_approved": playbook_approved(pb), "households": len(plan["households"]),
         "sources": len(plan["sources"]), "label": drafting.DRAFT_LABEL})
    db.commit()
    return r


def _strip_codes(text: str) -> str:
    """Alert titles name the household (e.g. '... at DC2-011'); plan summaries are drafted without codes."""
    return drafting._HH_CODE.sub("a household", text)


def open_response(db: Session, unit_key: str, pb_key: str) -> EpiResponse | None:
    return (db.query(EpiResponse).filter(EpiResponse.unit_key == unit_key, EpiResponse.playbook_key == pb_key,
                                         EpiResponse.status != "closed").order_by(EpiResponse.id.desc()).first())


def ingest_alerts(db: Session, now: datetime | None = None) -> dict:
    """Every open IDSP alert gets a response record: a new draft, or linked to the open response for the same
    ward and playbook. Read-only on idsp_alert."""
    now = now or datetime.utcnow()
    linked = set()
    for (ids,) in db.query(EpiResponse.alert_ids):
        linked |= {int(x) for x in (ids or "").split()}
    created, joined = [], []
    units = rules.Units(db)
    for a in (db.query(IdspAlert).filter(IdspAlert.status.in_(("open", "acknowledged"))).order_by(IdspAlert.id)):
        if a.id in linked:
            continue
        cases = _alert_cases(db, a)
        pb_key = ALERT_PLAYBOOK.get(a.kind) if a.kind not in ("water_link", "severe") else None
        pb_key = pb_key or playbook_for_cases(cases) or ("diarrhoea" if a.kind in ("water_link", "baseline") else None)
        if not pb_key:
            log(db, "system", "response", None, "alert_skipped", {"alert": a.id, "reason": "no playbook for this alert"})
            continue
        unit = next((units.of_case(c)[0] for c in cases if units.of_case(c)[0]), None) or \
            rules.unit_for_household(None, a.site_code)[0]
        r = open_response(db, unit, pb_key)
        if r is None:
            r = draft_response(db, unit, pb_key, "alert", [a], now=now)
            if r:
                created.append(r.id)
            continue
        r.alert_ids = (r.alert_ids + f" {a.id}").strip()
        dso = "DSO" in (a.send_to or "")
        note = {"alert": a.id, "title": _strip_codes(a.title), "dso_level": dso}
        if dso and not r.dso_level:
            r.dso_level = True
            if r.status == "approved" and not r.dso_at:
                r.plan = dict(r.plan, dso_countersign_needed=True)
                note["dso_countersign_needed"] = True
        new_cases = sorted(set(r.plan.get("case_ids", [])) | {c.id for c in cases})
        if new_cases != r.plan.get("case_ids"):
            r.plan = dict(r.plan, case_ids=new_cases)
        log(db, "system", "response", r.id, "alert_linked", note)
        joined.append(r.id)
        db.commit()
    db.commit()
    return {"created": created, "linked": joined}


def risk_responses(db: Session, now: datetime | None = None) -> list:
    """A ward x disease that is HIGH this week opens a response, unless one is open or closed in the last 14 days."""
    now = now or datetime.utcnow()
    ws = rules.latest_week(db)
    out = []
    if not ws:
        return out
    for risk in db.query(EpiRisk).filter(EpiRisk.week_start == ws, EpiRisk.level == "high").all():
        pb_key = rules.DISEASES.get(risk.disease, (None, None, None))[2]
        if not pb_key:
            continue
        r = open_response(db, risk.unit_key, pb_key)
        if r is not None:
            if r.risk_id is None:
                r.risk_id = risk.id
                log(db, "system", "response", r.id, "risk_linked", {"risk_id": risk.id, "disease": risk.disease})
                db.commit()
            continue
        recent = (db.query(EpiResponse).filter(EpiResponse.unit_key == risk.unit_key,
                                               EpiResponse.playbook_key == pb_key,
                                               EpiResponse.closed_at >= now - timedelta(days=14)).first())
        if recent:
            continue
        r = draft_response(db, risk.unit_key, pb_key, "risk", risk=risk, now=now)
        if r:
            out.append(r.id)
    return out


# ================================================================== editing and approval

EDITABLE = ("actions", "households", "sources", "stock", "advisory", "notes", "visit")


def _keyed(items, key):
    return {str(x.get(key)): x for x in items or [] if isinstance(x, dict)}


def plan_diff(old: dict, new: dict) -> dict:
    diff = {}
    for field, key in (("actions", "key"), ("households", "hh_id"), ("sources", "key"), ("stock", "item")):
        if field not in new:
            continue
        a, b = _keyed(old.get(field), key), _keyed(new.get(field), key)
        d = {"removed": sorted(set(a) - set(b)), "added": sorted(set(b) - set(a)), "changed": {}}
        for k in set(a) & set(b):
            ch = {f: {"from": a[k].get(f), "to": b[k].get(f)} for f in set(a[k]) | set(b[k]) if a[k].get(f) != b[k].get(f)}
            if ch:
                d["changed"][k] = ch
        if d["removed"] or d["added"] or d["changed"]:
            diff[field] = d
    for field in ("advisory", "notes", "visit"):
        if field in new and new[field] != old.get(field):
            diff[field] = {"from": old.get(field), "to": new[field]}
    return diff


def edit_plan(db: Session, r: EpiResponse, changes: dict, p) -> dict:
    if r.status in ("approved", "closed"):
        raise ValueError("An approved or closed plan cannot be edited; add a note or open a new response.")
    bad = [k for k in changes if k not in EDITABLE]
    if bad:
        raise ValueError("These parts of the plan cannot be edited: " + ", ".join(bad))
    for a in changes.get("actions", []):
        if a.get("owner_role") not in ("asha", "jphn", "mo", "dso", "coordinator", "ward", "lab"):
            raise ValueError("Each action needs an owner role.")
        if a.get("clinical") or a.get("kind") == "clinical":
            a["clinical"] = True
            if "MO to decide per state protocol" not in a.get("text_en", ""):
                raise ValueError("Clinical actions must keep the words 'MO to decide per state protocol'.")
    diff = plan_diff(r.plan, changes)
    if not diff:
        return {}
    plan = dict(r.plan, **{k: changes[k] for k in changes})
    if "households" in changes or "sources" in changes:
        n_cases = len(plan.get("case_ids", []))
        pb = db.get(EpiPlaybook, r.playbook_id)
        if pb and "stock" not in changes:
            plan["stock"] = estimate_stock(pb.body, plan["households"],
                                           n_cases, sum(1 for s in plan["sources"] if s.get("include", True)))
    reset = r.status == "mo_approved"
    r.plan, r.edited = plan, True
    if reset:
        r.status, r.mo_by, r.mo_at = "drafted", None, None
    log(db, p, "response", r.id, "edited", {"diff": diff, "approval_reset": reset})
    db.commit()
    return diff


def approve(db: Session, r: EpiResponse, p, now: datetime | None = None) -> str:
    """MO approves; the DSO approves too when a linked alert goes to the DSO. Final approval hands tasks over."""
    now = now or datetime.utcnow()
    if r.status == "closed":
        raise ValueError("This response is closed.")
    pb = db.get(EpiPlaybook, r.playbook_id)
    if not playbook_approved(pb):
        raise ValueError("The playbook version behind this plan is still a DRAFT: the MO and the DSO must approve "
                         "the playbook before a plan built on it can be approved.")
    if p.role == "mo":
        if r.mo_at:
            raise ValueError("The MO has already approved this plan.")
        r.mo_by, r.mo_at = p.username, now
        log(db, p, "response", r.id, "approved_mo", {"edited": r.edited})
        if r.dso_level and not r.dso_at:
            r.status = "mo_approved"
            db.commit()
            return r.status
    elif p.role == "dso":
        if not r.mo_at:
            raise ValueError("The MO approves the plan first.")
        if r.dso_at:
            raise ValueError("The DSO has already approved this plan.")
        r.dso_by, r.dso_at = p.username, now
        if r.plan.get("dso_countersign_needed"):
            r.plan = {k: v for k, v in r.plan.items() if k != "dso_countersign_needed"}
        log(db, p, "response", r.id, "approved_dso", {"edited": r.edited})
        if r.status == "approved":
            db.commit()
            return r.status
    else:
        raise PermissionError("Only the MO (and the DSO for DSO-level alerts) approve plans.")
    r.status, r.approved_at = "approved", now
    r.plan = dict(r.plan, label=f"Approved by MO {r.mo_by}" + (f" and DSO {r.dso_by}" if r.dso_by else ""))
    db.commit()
    handover(db, r, now)
    return r.status


def declare_outbreak(db: Session, r: EpiResponse, p, note: str | None = None):
    if p.role != "dso":
        raise PermissionError("Only the DSO can mark an outbreak declared.")
    if r.outbreak_declared:
        raise ValueError("Already marked declared.")
    r.outbreak_declared, r.declared_by, r.declared_at = True, p.username, datetime.utcnow()
    log(db, p, "response", r.id, "outbreak_declared", {"note": (note or "")[:300]})
    db.commit()


def close_response(db: Session, r: EpiResponse, p, note: str, now: datetime | None = None):
    if p.role not in ("mo", "dso"):
        raise PermissionError("The MO or the DSO closes a response.")
    if r.status == "closed":
        raise ValueError("Already closed.")
    if not (note or "").strip():
        raise ValueError("Say what was done before closing.")
    r.status, r.closed_by, r.closed_at, r.close_note = "closed", p.username, now or datetime.utcnow(), note.strip()[:500]
    log(db, p, "response", r.id, "closed", {"note": r.close_note})
    db.commit()
    draft_sitrep(db, r, "closure", now=r.closed_at)


# ================================================================== hand over

def _due_date(iso):
    return datetime.fromisoformat(iso).date() if iso else None


def _task(db: Session, key: str, **kw) -> EpiTask | None:
    if db.query(EpiTask.id).filter_by(source_key=key).first():
        return None
    t = EpiTask(source_key=key, **kw)
    db.add(t)
    return t


def project_hub_checklist(db: Session, r: EpiResponse) -> dict:
    """MAGICS tasks as a dated SOP checklist for Project Hub (separate app). Ward-level only: no household codes."""
    items = [{"id": f"epi-{r.id}-{a['key']}", "title": a["text_en"], "title_ml": a.get("text_ml"), "due": a["due"],
              "owner": "MAGICS coordinator", "status": "open"}
             for a in r.plan.get("actions", []) if a.get("include", True) and a["kind"] == "magics"]
    return {"schema": "magics-project-hub/checklist@1", "source": {"app": "coastal-observatory", "module": "epidemic",
                                                                   "response_id": r.id},
            "project": "Coastal One Health Observatory: epidemic response",
            "title": f"Response #{r.id}: {r.title}", "sop": f"Playbook {r.plan['playbook']['key']} "
                                                           f"v{r.plan['playbook']['version']}",
            "ward": rules.unit_label(db, r.unit_key), "approved_by": r.plan.get("label"),
            "created_at": datetime.utcnow().replace(microsecond=0).isoformat() + "Z", "items": items,
            "stock": r.plan.get("stock", []),
            "water_sources": [{"label": s["label"], "due": s["due"]} for s in r.plan.get("sources", [])
                              if s.get("include", True) and not drafting._HH_CODE.search(s["label"])]}


def _post(url: str, payload: dict, secret: str | None) -> dict:
    import requests
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Obs-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    resp = requests.post(url, data=body, headers=headers, timeout=10)
    return {"status": resp.status_code, "ok": 200 <= resp.status_code < 300}


def send_to_project_hub(db: Session, r: EpiResponse) -> dict:
    payload = project_hub_checklist(db, r)
    url = os.environ.get("OBS_PROJECT_HUB_WEBHOOK", "").strip()
    result = {"checklist": payload, "webhook": None}
    if url and payload["items"]:
        try:
            result["webhook"] = {"url": url, **_post(url, payload, os.environ.get("OBS_PROJECT_HUB_SECRET") or None),
                                 "at": datetime.utcnow().isoformat()}
        except Exception as exc:                     # Project Hub down: the export stays downloadable
            result["webhook"] = {"url": url, "ok": False, "error": str(exc)[:200], "at": datetime.utcnow().isoformat()}
    return result


def handover(db: Session, r: EpiResponse, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    n = Counter()
    base = dict(response_id=r.id, unit_key=r.unit_key, ward_id=r.ward_id, site_code=r.site_code)
    for a in r.plan.get("actions", []):
        if not a.get("include", True) or a["kind"] == "magics":
            continue
        t = _task(db, f"resp:{r.id}:act:{a['key']}", kind="action", owner_role=a["owner_role"],
                  title_en=a["text_en"], title_ml=a.get("text_ml"), due=_due_date(a["due"]),
                  detail="MO to decide per state protocol" if a.get("clinical") else None, **base)
        n["action"] += bool(t)
    v = r.plan.get("visit") or {}
    for h in r.plan.get("households", []):
        if not h.get("include", True):
            continue
        t = _task(db, f"resp:{r.id}:visit:{h['hh_id']}", kind="visit", owner_role=v.get("owner_role", "asha"),
                  hh_id=h["hh_id"], title_en=v.get("text_en") or "Household visit", title_ml=v.get("text_ml"),
                  detail="; ".join(h["reasons"] + h.get("vulnerable", [])), priority=h.get("score", 0),
                  due=_due_date(v.get("due")), **base)
        n["visit"] += bool(t)
    for s in r.plan.get("sources", []):
        if not s.get("include", True):
            continue
        t = _task(db, f"resp:{r.id}:water:{s['key']}", kind="action", owner_role=s.get("owner_role", "jphn"),
                  title_en=f"Test water source: {s['label']}", title_ml=f"ജലസ്രോതസ്സ് പരിശോധിക്കുക: {s['label']}",
                  detail=s["reason"], due=_due_date(s.get("due")), **base)
        n["water"] += bool(t)
    hub = send_to_project_hub(db, r)
    r.hub_export, r.handed_over_at = hub, now
    log(db, "system", "response", r.id, "handed_over",
        {"tasks": dict(n), "project_hub_items": len(hub["checklist"]["items"]),
         "webhook": (hub["webhook"] or {}).get("ok")})
    db.commit()
    return dict(n)


# ================================================================== tasks (scoped)

def task_query_roles(role: str):
    """Which owner roles a person sees in their task list."""
    return {"asha": ("asha",), "jphn": ("jphn", "asha"), "mo": None, "dso": None, "admin": None,
            "coordinator": ("coordinator",), "ward": ("ward",), "lab": ("lab",)}.get(role, ())


def list_tasks(db: Session, p, kind: str | None = None, status: str | None = "open", hh_id: str | None = None,
               response_id: int | None = None, due_by: date | None = None, limit: int = 500) -> list:
    roles = task_query_roles(p.role)
    if roles == ():
        return []
    q = db.query(EpiTask)
    if roles is not None:
        q = q.filter(EpiTask.owner_role.in_(roles))
    if kind:
        q = q.filter(EpiTask.kind.in_(kind.split(",")))
    if status:
        q = q.filter(EpiTask.status.in_(status.split(",")))
    if hh_id:
        q = q.filter(EpiTask.hh_id == hh_id)
    if response_id:
        q = q.filter(EpiTask.response_id == response_id)
    if due_by:
        q = q.filter(EpiTask.due <= due_by)
    scope = rules.Scope(db, p)
    rows = [t for t in q.order_by(EpiTask.due, EpiTask.priority.desc(), EpiTask.id).limit(5000)
            if scope.sees(t.unit_key, t.site_code, t.ward_id)][:limit]
    names = {}
    if p.pii:
        ids = [t.hh_id for t in rows if t.hh_id]
        names = {x.hh_id: x for x in db.query(HouseholdPII).filter(HouseholdPII.hh_id.in_(ids or [""]))}
    today = date.today()
    who = task_reports(db, rows, p.pii)
    out = []
    for t in rows:
        v = task_view(t, names.get(t.hh_id), today)
        v["report"] = who.get(t.id)
        v["danger"] = bool(v["report"] and v["report"]["danger"])
        v["batch"] = batch_key(t, v["report"])
        out.append(v)
    return out


def batch_key(t: EpiTask, report: dict | None) -> str | None:
    """Verification tasks of one household from the same report or visit share this key (the "Verify all for this
    household" action): the same QR report (query_ref), else the same reporting day. None for anything else."""
    if t.kind != "verify" or not t.hh_id or not report:
        return None
    if report.get("query_ref"):
        return f"{t.hh_id}|{report['query_ref']}"
    if report.get("reported_on"):
        return f"{t.hh_id}|{report['reported_on']}"
    return None


def task_reports(db: Session, rows, pii: bool) -> dict:
    """For verification and follow-up tasks: who is ill and what was reported (from the IDSP case and the reports
    behind it, incl. the structured QR report: symptoms, onset, danger signs, care). Member names only when `pii`."""
    from . import symptom_report as sr
    from .models import PersonPII
    case_ids = {t.case_id for t in rows if t.case_id and t.kind in ("verify", "followup")}
    rep_ids = {t.report_id for t in rows if t.report_id and t.kind in ("verify", "followup")}
    by_case = defaultdict(list)
    if case_ids:
        for o in db.query(IdspOrigin).filter(IdspOrigin.case_id.in_(case_ids), IdspOrigin.kind == "community"):
            by_case[o.case_id].append(o.key.split(":", 1)[1])
            rep_ids.add(o.key.split(":", 1)[1])
    reps = {r.instance_id: r for r in db.query(Report).filter(Report.instance_id.in_(rep_ids or [""]))}
    cases = {c.id: c for c in db.query(IdspCase).filter(IdspCase.id.in_(case_ids or [0]))}
    pids = {c.person_id for c in cases.values() if c.person_id} | {r.person_id for r in reps.values() if r.person_id}
    pnames = {x.person_id: x.name for x in db.query(PersonPII).filter(PersonPII.person_id.in_(pids or [""]))} \
        if pii else {}
    out = {}
    for t in rows:
        if t.kind not in ("verify", "followup") or not (t.case_id or t.report_id):
            continue
        c = cases.get(t.case_id)
        rs = [reps[i] for i in (by_case.get(t.case_id, []) if c else [t.report_id]) if i in reps]
        if c is None and not rs:
            continue
        first = rs[0] if rs else None
        data = {}
        for r in rs:
            data.update({k: v for k, v in (r.data or {}).items() if v not in (None, [], "")})
        pid = (c.person_id if c else None) or (first.person_id if first else None)
        age = c.age if c and c.age is not None else (first.age if first else None)
        symptoms = data.get("symptoms") or []
        danger_signs = data.get("danger_signs") or []
        danger = bool(danger_signs) or bool(c and c.urgent) or any(r.danger for r in rs)
        out[t.id] = {
            "name": pnames.get(pid) if pid else None, "member": bool(pid), "age": age,
            "age_group": data.get("age_group") or sr.age_group_of(age),
            "sex": (c.sex if c else None) or (first.sex if first else None),
            "symptoms": symptoms, "symptoms_en": sr.labels(sr.SYMPTOM_LABELS, symptoms),
            "symptoms_ml": sr.labels(sr.SYMPTOM_LABELS, symptoms, "ml"),
            "danger_signs": danger_signs, "danger_en": sr.labels(sr.DANGER_LABELS, danger_signs),
            "danger_ml": sr.labels(sr.DANGER_LABELS, danger_signs, "ml"), "danger": danger,
            "onset": _iso((c.onset if c else None) or (first.onset if first else None)),
            "reported_on": _iso((c.first_reported if c else None) or (first.reported_on if first else None)),
            "fever_days": data.get("fever_days"), "care": (first.care if first else None),
            "ill_count": data.get("ill_count"), "query_ref": data.get("query_ref"), "other_text": data.get("other_text"),
            "syndrome": c.syndrome if c else None, "condition": first.condition if first else None,
            "source": "public_qr" if data.get("source") == "public_qr" else (first.reporter_role if first else None)}
    return out


def task_view(t: EpiTask, pii=None, today: date | None = None) -> dict:
    today = today or date.today()
    return {"id": t.id, "kind": t.kind, "response_id": t.response_id, "owner_role": t.owner_role, "unit": t.unit_key,
            "site": t.site_code, "hh_id": t.hh_id, "case_id": t.case_id, "report_id": t.report_id, "day": t.day,
            "title_en": t.title_en, "title_ml": t.title_ml, "detail": t.detail, "priority": t.priority,
            "due": _iso(t.due), "overdue": bool(t.status == "open" and t.due and t.due < today), "status": t.status,
            "notes": t.notes, "done_by": t.done_by, "done_at": _iso(t.done_at), "outcome": t.outcome,
            "outcome_ml": OUTCOME_ML.get(t.outcome), "days_ill": t.days_ill, "work_days": t.work_days,
            "school_days": t.school_days, "care": t.care,
            "head_name": pii.head_name if pii else None, "house_name": pii.house_name if pii else None,
            "landmark": pii.landmark if pii else None}


def can_act(db: Session, t: EpiTask, p) -> bool:
    roles = task_query_roles(p.role)
    if roles is not None and t.owner_role not in roles:
        return False
    return rules.Scope(db, p).sees(t.unit_key, t.site_code, t.ward_id)


def update_task(db: Session, t: EpiTask, p, status: str, notes: str | None = None):
    if status not in ("done", "not_done", "open"):
        raise ValueError("Status must be done, not_done or open.")
    if t.kind in ("followup", "verify") and status != "open":
        raise ValueError("Record follow-ups and verifications with their own form.")
    old = t.status
    t.status, t.notes = status, (notes or "").strip()[:500] or t.notes
    t.done_by, t.done_at = (p.username, datetime.utcnow()) if status != "open" else (None, None)
    log(db, p, "task", t.id, "status", {"from": old, "to": status, "notes": t.notes})
    db.commit()


# ================================================================== QR reporting and follow-up

def _unit_fields(units: rules.Units, hh_id, site):
    key, wid, s = units.of_household(hh_id, site)
    return dict(unit_key=key, ward_id=wid, site_code=s)


def _ensure_followups(db: Session, units, *, ref: str, hh_id: str, site: str | None, base: date, case_id=None,
                      report_id=None, label: str = "illness") -> int:
    n = 0
    for d in FOLLOWUP_DAYS:
        t = _task(db, f"fu:{ref}:d{d}", kind="followup", owner_role="asha", hh_id=hh_id, case_id=case_id,
                  report_id=report_id, day=d, due=base + timedelta(days=d),
                  title_en=f"Day {d} follow-up: {label}", title_ml=f"{d}-ആം ദിവസത്തെ തുടർ സന്ദർശനം",
                  detail="Ask: recovered / still ill / worse / referred / admitted / died; days ill; workdays and "
                         "school days lost; care sought.", **_unit_fields(units, hh_id, site))
        n += bool(t)
    return n


def _close_verify(db: Session, case_id: int, status: str, note: str):
    for t in db.query(EpiTask).filter(EpiTask.kind == "verify", EpiTask.case_id == case_id, EpiTask.status == "open"):
        t.status, t.notes, t.done_by, t.done_at = status, note, "system", datetime.utcnow()


def sync_followups(db: Session, today: date | None = None, lookback_days: int = LOOKBACK_DAYS) -> dict:
    """Idempotent. Verified cases -> day 3 and day 7 follow-ups; unverified signals (incl. public QR reports) ->
    a verification task first; reports that are not an IDSP syndrome -> a verification task on the report."""
    from . import idsp
    today = today or date.today()
    since = today - timedelta(days=lookback_days)
    th = idsp.thresholds(db)
    units = rules.Units(db)
    n = Counter()
    cs = (db.query(IdspCase).filter(IdspCase.hh_id.isnot(None), IdspCase.first_reported >= since).all())
    units.prime([c.hh_id for c in cs])
    for c in cs:
        label = idsp.S_LABEL.get(c.syndrome, c.syndrome).lower()
        if c.status == "verified":
            _close_verify(db, c.id, "done", f"Verified ({c.verified_by})")
            if not c.died:
                n["followups"] += _ensure_followups(db, units, ref=f"case:{c.id}", hh_id=c.hh_id, site=c.site_code,
                                                    base=c.first_reported, case_id=c.id, label=label)
        elif c.status == "unverified":
            due = idsp._due(c, th)
            t = _task(db, f"verify:case:{c.id}", kind="verify", owner_role="asha", hh_id=c.hh_id, case_id=c.id,
                      title_en=f"Verify reported illness: {label}" + (" (URGENT)" if c.urgent else ""),
                      title_ml="റിപ്പോർട്ട് ചെയ്ത അസുഖം സ്ഥിരീകരിക്കുക" + (" (അടിയന്തരം)" if c.urgent else ""),
                      detail=f"Reported by {c.reporter_roles or 'community'} on {c.first_reported}. Visit or call; "
                             f"record verified, not a case, or could not be reached.",
                      priority=10 if c.urgent else 5, due=due, **_unit_fields(units, c.hh_id, c.site_code))
            n["verify"] += bool(t)
        else:
            _close_verify(db, c.id, "not_done" if c.status == "unreachable" else "done", f"Case {c.status}")
            if c.status in ("duplicate", "not_case"):
                for t in db.query(EpiTask).filter(EpiTask.kind == "followup", EpiTask.case_id == c.id,
                                                  EpiTask.status == "open"):
                    t.status, t.notes = "cancelled", f"Case marked {c.status}"
    # reports that did not become an IDSP case (e.g. 'other' on the public QR page)
    origins = {o.key: o.case_id for o in db.query(IdspOrigin).filter(IdspOrigin.kind == "community",
                                                                     IdspOrigin.reported_on >= since)}
    for r in db.query(Report).filter(Report.reported_on >= since, Report.condition.isnot(None),
                                     Report.hh_id.isnot(None)):
        key = f"community:{r.instance_id}"
        if key not in origins or origins[key] is not None:
            continue          # not captured yet (next run) or joined an IDSP case (handled above)
        src = "public QR" if (r.reporter_role == "public" or (r.data or {}).get("source") == "public_qr") else \
            (r.reporter_role or "staff")
        t = _task(db, f"verify:report:{r.instance_id}", kind="verify", owner_role="asha", hh_id=r.hh_id,
                  report_id=r.instance_id,
                  title_en=f"Verify reported illness: {CONDITION_LABEL.get(r.condition, r.condition).lower()}"
                           + (" (URGENT)" if r.danger else ""),
                  title_ml="റിപ്പോർട്ട് ചെയ്ത അസുഖം സ്ഥിരീകരിക്കുക" + (" (അടിയന്തരം)" if r.danger else ""),
                  detail=f"Reported through {src} on {r.reported_on}.", priority=8 if r.danger else 4,
                  due=r.reported_on + timedelta(days=1 if r.danger else 3), **_unit_fields(units, r.hh_id, r.site_code))
        n["verify"] += bool(t)
    db.commit()
    return dict(n)


def on_new_report(db: Session, today: date | None = None) -> dict:
    """Called right after a community (public QR) report has been saved and captured by IDSP, so the ASHA's
    verification task exists at once instead of after the next job run. Idempotent (same as sync_followups)."""
    return sync_followups(db, today)


VERIFY_MAP = {"confirmed": "verified", "not_case": "not_case", "unreachable": "unreachable"}


def complete_verify(db: Session, t: EpiTask, p, outcome: str, note: str | None = None, today: date | None = None,
                    batch: dict | None = None):
    from . import idsp
    if t.kind != "verify" or t.status != "open":
        raise ValueError("This is not an open verification task.")
    if outcome not in VERIFY_MAP:
        raise ValueError("Outcome must be confirmed, not_case or unreachable.")
    if p.role not in ("admin", "asha", "jphn", "mo"):
        raise PermissionError("Only ASHA, JPHN or MO verify.")
    today = today or date.today()
    if t.case_id:
        c = db.get(IdspCase, t.case_id)
        if c and c.status == "unverified":
            idsp.verify(db, c, VERIFY_MAP[outcome], p.username, p.role, note, today=today)
    t.status = "not_done" if outcome == "unreachable" else "done"
    t.outcome = None
    t.notes = f"{outcome}" + (f": {note.strip()[:400]}" if note and note.strip() else "")
    t.done_by, t.done_at = p.username, datetime.utcnow()
    log(db, p, "task", t.id, "verified", {"outcome": outcome, "case_id": t.case_id, "report_id": t.report_id,
                                          **({"batch": batch} if batch else {})})
    db.commit()
    if outcome == "confirmed":
        units = rules.Units(db)
        if t.case_id:
            c = db.get(IdspCase, t.case_id)
            _ensure_followups(db, units, ref=f"case:{c.id}", hh_id=c.hh_id, site=c.site_code,
                              base=c.first_reported or today, case_id=c.id, label="illness")
        else:
            r = db.get(Report, t.report_id)
            _ensure_followups(db, units, ref=f"report:{t.report_id}", hh_id=t.hh_id, site=r.site_code if r else None,
                              base=(r.reported_on if r else None) or today, report_id=t.report_id,
                              label=(r.condition if r else "illness"))
        db.commit()


def complete_verify_batch(db: Session, tasks: list, p, outcome: str, note: str | None = None,
                          today: date | None = None) -> dict:
    """"Verify all for this household": one outcome for several open verification tasks of the same household and
    the same report or visit (same batch_key). All are checked first (nothing is saved if one fails); each task is
    then completed and audited on its own, exactly as a single verification, with the batch in its log entry."""
    if outcome not in VERIFY_MAP:
        raise ValueError("Outcome must be confirmed, not_case or unreachable.")
    if p.role not in ("admin", "asha", "jphn", "mo"):
        raise PermissionError("Only ASHA, JPHN or MO verify.")
    if len(tasks) < 2:
        raise ValueError("Choose at least two verification tasks.")
    if len({t.id for t in tasks}) != len(tasks):
        raise ValueError("The same task is listed twice.")
    for t in tasks:
        if t.kind != "verify" or t.status != "open":
            raise ValueError(f"Task {t.id} is not an open verification task.")
    if len({t.hh_id for t in tasks}) != 1 or not tasks[0].hh_id:
        raise ValueError("All tasks must belong to the same household.")
    who = task_reports(db, tasks, False)
    keys = {batch_key(t, who.get(t.id)) for t in tasks}
    if len(keys) != 1 or None in keys:
        raise ValueError("These tasks are not from the same report or visit.")
    ids = [t.id for t in tasks]
    for t in tasks:
        complete_verify(db, t, p, outcome, note, today=today, batch={"tasks": ids})
    return {"verified": ids, "outcome": outcome}


def record_followup(db: Session, t: EpiTask, p, outcome: str, days_ill=None, work_days=None, school_days=None,
                    care=None, notes=None) -> dict:
    if t.kind != "followup":
        raise ValueError("This is not a follow-up task.")
    if outcome not in OUTCOMES:
        raise ValueError("Outcome must be one of: " + ", ".join(OUTCOMES))
    if care is not None and care not in CARE:
        raise ValueError("Care must be one of: " + ", ".join(CARE))
    for v in (days_ill, work_days, school_days):
        if v is not None and not (0 <= int(v) <= 200):
            raise ValueError("Days must be between 0 and 200.")
    t.outcome, t.days_ill, t.work_days, t.school_days, t.care = outcome, days_ill, work_days, school_days, care
    t.status, t.notes, t.done_by, t.done_at = "done", (notes or "").strip()[:500] or None, p.username, datetime.utcnow()
    extra = {}
    if outcome == "recovered" and t.day == 3:
        for s in db.query(EpiTask).filter(EpiTask.source_key == t.source_key[:-1] + "7", EpiTask.status == "open"):
            s.status, s.notes = "cancelled", "Not needed: recovered by day 3"
            extra["day7_cancelled"] = s.id
    if outcome in ("worse", "admitted", "died"):
        r = _task(db, f"review:fu:{t.id}", kind="review", owner_role="mo", hh_id=t.hh_id, case_id=t.case_id,
                  unit_key=t.unit_key, ward_id=t.ward_id, site_code=t.site_code, due=date.today(), priority=10,
                  title_en=f"Review: follow-up reports '{outcome}' (day {t.day})",
                  title_ml="അവലോകനം: തുടർ സന്ദർശനത്തിൽ ഗുരുതരാവസ്ഥ",
                  detail="Check the case today and update the IDSP case (admission / death) if needed.")
        if r is not None:
            db.flush()
            extra["review_task"] = r.id
    log(db, p, "task", t.id, "followup_recorded", {"outcome": outcome, "days_ill": days_ill, "work_days": work_days,
                                                    "school_days": school_days, "care": care, **extra})
    db.commit()
    return extra


# ================================================================== situation reports

def _response_cases(db: Session, r: EpiResponse, start: date, end: date) -> list:
    units = rules.Units(db)
    q = db.query(IdspCase).filter(IdspCase.status == "verified", IdspCase.first_reported >= start,
                                  IdspCase.first_reported <= end)
    pb = db.get(EpiPlaybook, r.playbook_id)
    wanted = set(pb.body.get("diseases", [])) if pb else {r.disease}
    out = []
    for c in q.all():
        if rules.case_diseases(c) & wanted and units.of_case(c)[0] == r.unit_key:
            out.append(c)
    return out


def sitrep_context(db: Session, r: EpiResponse, kind: str, now: datetime) -> dict:
    from . import idsp
    start = (r.triggered_at.date() if r.triggered_at else r.created_at.date()) - timedelta(days=28)
    end = (r.closed_at or now).date()
    cs = _response_cases(db, r, start, end)
    weekly = Counter(idsp.week_start(c.first_reported) for c in cs)
    bands = Counter("under 5" if (c.age is not None and c.age < 5) else "60 and over" if (c.age or 0) >= 60
                    else "5-59" if c.age is not None else "not recorded" for c in cs)
    sex = Counter({"m": "male", "f": "female"}.get((c.sex or "").lower(), "not recorded") for c in cs)
    units = rules.Units(db)
    water = rules.water_by_unit(db, units, end).get(r.unit_key, {"sources": {}})["sources"]
    tasks = db.query(EpiTask).filter(EpiTask.response_id == r.id).all()
    visits = [t for t in tasks if t.kind == "visit"]
    case_ids = {c.id for c in cs} | set(r.plan.get("case_ids", []))
    fus = db.query(EpiTask).filter(EpiTask.kind == "followup", EpiTask.case_id.in_(list(case_ids) or [0])).all()
    done = [t for t in fus if t.status == "done"]
    outcomes = Counter(t.outcome for t in done)
    actions = []
    for t in tasks:
        if t.kind == "action":
            actions.append([drafting._HH_CODE.sub("a household", t.title_en)[:90], t.owner_role.upper(), _iso(t.due) or "-",
                            t.status])
    for a in r.plan.get("actions", []):
        if a["kind"] == "magics" and a.get("include", True):
            actions.append([a["text_en"][:90], "MAGICS (Project Hub)", a["due"][:10], "exported"])
    timeline = [["Alert / trigger", _iso(r.triggered_at)[:16] if r.triggered_at else "-", "IDSP / rules"],
                ["Plan drafted", _iso(r.created_at)[:16], "AI-drafted (rules/template)"]]
    if r.mo_at:
        timeline.append(["Approved by MO", _iso(r.mo_at)[:16], r.mo_by])
    if r.dso_at:
        timeline.append(["Approved by DSO", _iso(r.dso_at)[:16], r.dso_by])
    if r.handed_over_at:
        timeline.append(["Tasks handed over", _iso(r.handed_over_at)[:16], "system"])
    if r.declared_at:
        timeline.append(["Outbreak declared", _iso(r.declared_at)[:16], r.declared_by])
    if r.closed_at:
        timeline.append(["Closed", _iso(r.closed_at)[:16], r.closed_by])
    hours = round((r.approved_at - r.triggered_at).total_seconds() / 3600, 1) if r.approved_at and r.triggered_at else None
    alerts = db.query(IdspAlert).filter(IdspAlert.id.in_([int(x) for x in r.alert_ids.split()] or [0])) \
        .order_by(IdspAlert.id).all()
    trig = "; ".join(f"IDSP alert #{a.id}: {_strip_codes(a.title)} (to {a.send_to}, opened {_iso(a.opened_at)[:16]})"
                     for a in alerts) or _strip_codes(r.plan.get("trigger", r.trigger_kind))
    if r.risk_id:
        rk = db.get(EpiRisk, r.risk_id)
        if rk:
            trig += f"; ward risk {rk.level.upper()} for {rules.DISEASES.get(rk.disease, (rk.disease,))[0].lower()}."
    if hours is not None:
        trig += f" Hours from alert to approved plan: {hours}."
    return {"template": "sitrep", "kind": kind, "disease": rules.DISEASES.get(r.disease, (r.disease,))[0],
            "ward": rules.unit_label(db, r.unit_key), "label": drafting.DRAFT_LABEL + ", for DSO review",
            "prepared": now.strftime("%d %b %Y %H:%M UTC"), "response_id": r.id, "status": r.status,
            "declared": r.outbreak_declared, "trigger": trig,
            "weekly": [[w.strftime("%d %b %Y"), n] for w, n in sorted(weekly.items())], "cases_total": len(cs),
            "age_bands": ", ".join(f"{k} {v}" for k, v in sorted(bands.items())) or "-",
            "sex": ", ".join(f"{k} {v}" for k, v in sorted(sex.items())) or "-",
            "admitted": sum(1 for c in cs if c.admitted), "died": sum(1 for c in cs if c.died),
            "water_tested": len(water), "water_unsafe": sum(1 for v in water.values() if v["unsafe"]),
            "actions": actions, "visits_done": sum(1 for t in visits if t.status == "done"), "visits_total": len(visits),
            "fu_done": len(done), "fu_total": len([t for t in fus if t.status != "cancelled"]),
            "fu_outcomes": ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(outcomes.items())) or "none yet",
            "work_days": sum(t.work_days or 0 for t in done), "school_days": sum(t.school_days or 0 for t in done),
            "timeline": timeline, "close_note": _strip_codes(r.close_note or "")}


def draft_sitrep(db: Session, r: EpiResponse, kind: str, now: datetime | None = None, by="system") -> EpiSitrep:
    if kind not in ("48h", "closure"):
        raise ValueError("Kind must be 48h or closure.")
    now = now or datetime.utcnow()
    md = drafting.draft_text(sitrep_context(db, r, kind, now))
    s = db.query(EpiSitrep).filter_by(response_id=r.id, kind=kind).order_by(EpiSitrep.id.desc()).first()
    if s and (s.status == "approved" or s.edited_by):
        return s                                   # never overwrite a person's work
    if s is None:
        s = EpiSitrep(response_id=r.id, kind=kind, markdown=md, drafted_at=now)
        db.add(s)
    else:
        s.markdown, s.drafted_at = md, now
    db.flush()
    log(db, by, "sitrep", s.id, "drafted", {"response": r.id, "kind": kind})
    db.commit()
    return s


def edit_sitrep(db: Session, s: EpiSitrep, markdown: str, p):
    import difflib
    if s.status == "approved":
        raise ValueError("This report is approved; draft a new one.")
    diff = list(difflib.unified_diff(s.markdown.splitlines(), markdown.splitlines(), lineterm="", n=0))[:200]
    s.markdown, s.edited_by = markdown, p.username
    log(db, p, "sitrep", s.id, "edited", {"diff": diff})
    db.commit()


def approve_sitrep(db: Session, s: EpiSitrep, p):
    if p.role != "dso":
        raise PermissionError("The DSO reviews and approves situation reports.")
    if s.status == "approved":
        raise ValueError("Already approved.")
    s.status, s.approved_by, s.approved_at = "approved", p.username, datetime.utcnow()
    s.markdown = s.markdown.replace(drafting.DRAFT_LABEL + ", for DSO review", f"Approved by DSO {p.username}")
    log(db, p, "sitrep", s.id, "approved", {"response": s.response_id})
    db.commit()


# ================================================================== learn: before / after

def _window_metrics(db: Session, r: EpiResponse, start: date, end: date) -> dict:
    from . import analytics
    days = max(1, (end - start).days + 1)
    cs = _response_cases(db, r, start, end)
    units = rules.Units(db)
    samples = [(s, labs) for s, _, labs in analytics.sample_results(db, None, start) if s.collected_on and s.collected_on <= end]
    units.prime([s.hh_id for s, _ in samples])
    tested = unsafe = 0
    for s, labs in samples:
        if units.of_household(s.hh_id, s.site_code)[0] != r.unit_key:
            continue
        u = rules._unsafe(labs)
        if u is None:
            continue
        tested += 1
        unsafe += u
    fu_days = defaultdict(int)
    for t in db.query(EpiTask).filter(EpiTask.kind == "followup", EpiTask.case_id.in_([c.id for c in cs] or [0]),
                                      EpiTask.status == "done"):
        fu_days[t.case_id] = max(fu_days[t.case_id], t.work_days or 0)
    work = sum(max(c.work_days or 0, fu_days.get(c.id, 0)) for c in cs)
    return {"from": start.isoformat(), "to": end.isoformat(), "days": days, "cases": len(cs),
            "cases_per_week": round(7 * len(cs) / days, 2), "water_tested": tested, "water_unsafe": unsafe,
            "unsafe_share": round(unsafe / tested, 3) if tested else None, "workdays_lost": work,
            "workdays_per_week": round(7 * work / days, 2)}


def evaluate(db: Session, today: date | None = None) -> list:
    """At closure +2 and +4 weeks: cases, unsafe-water share and workdays lost before vs after; attached to the
    response and to the playbook version (its learning record)."""
    today = today or date.today()
    done = []
    for r in db.query(EpiResponse).filter(EpiResponse.status == "closed", EpiResponse.closed_at.isnot(None)).all():
        closed = r.closed_at.date()
        trig = (r.triggered_at or r.created_at).date()
        ev = dict(r.evaluation or {})
        for weeks in (2, 4):
            key = f"{weeks}w"
            if key in ev or today < closed + timedelta(days=7 * weeks):
                continue
            before = _window_metrics(db, r, trig - timedelta(days=28), trig - timedelta(days=1))
            after = _window_metrics(db, r, closed, closed + timedelta(days=7 * weeks - 1))
            change = {k: round(after[k] - before[k], 3) if (after[k] is not None and before[k] is not None) else None
                      for k in ("cases_per_week", "unsafe_share", "workdays_per_week")}
            ev[key] = {"computed_on": today.isoformat(), "before": before, "after": after, "change": change}
            pb = db.get(EpiPlaybook, r.playbook_id)
            if pb:
                pb.learning = list(pb.learning or []) + [{"response_id": r.id, "ward": rules.unit_label(db, r.unit_key),
                                                          "horizon": key, "change": change,
                                                          "approved_with_edits": r.edited, "computed_on": today.isoformat()}]
            log(db, "system", "response", r.id, f"evaluated_{key}", {"change": change})
            done.append((r.id, key))
        r.evaluation = ev
    db.commit()
    return done


# ================================================================== reading responses

def response_view(db: Session, r: EpiResponse, p) -> dict:
    plan = r.plan or {}
    hh = plan.get("households", [])
    names = {}
    if p.pii:
        names = {x.hh_id: x.head_name for x in db.query(HouseholdPII).filter(
            HouseholdPII.hh_id.in_([h["hh_id"] for h in hh] or [""]))}
    households = [dict(h, head_name=names.get(h["hh_id"])) for h in hh] if p.pii else [
        {k: v for k, v in h.items()} for h in hh]
    if rules.show_counts(p.role) == "none":
        households = []
    logs = (db.query(EpiLog).filter(EpiLog.entity == "response", EpiLog.entity_id == r.id).order_by(EpiLog.id).all())
    sitreps = db.query(EpiSitrep).filter_by(response_id=r.id).order_by(EpiSitrep.id).all()
    approved = r.status in ("approved", "closed")
    return {"id": r.id, "title": r.title, "unit": r.unit_key, "unit_label": rules.unit_label(db, r.unit_key),
            "site": r.site_code, "disease": r.disease, "playbook_key": r.playbook_key, "trigger_kind": r.trigger_kind,
            "alert_ids": [int(x) for x in r.alert_ids.split()], "risk_id": r.risk_id, "dso_level": r.dso_level,
            "status": r.status, "label": plan.get("label") if approved else drafting.DRAFT_LABEL,
            "summary": plan.get("summary"), "trigger": plan.get("trigger"), "playbook": plan.get("playbook"),
            "actions": plan.get("actions", []), "visit": plan.get("visit"), "households": households,
            "sources": plan.get("sources", []), "stock": plan.get("stock", []), "stock_note": plan.get("stock_note"),
            "advisory": plan.get("advisory"), "notes": plan.get("notes"),
            "dso_countersign_needed": bool(plan.get("dso_countersign_needed")),
            "triggered_at": _iso(r.triggered_at), "created_at": _iso(r.created_at), "edited": r.edited,
            "mo_by": r.mo_by, "mo_at": _iso(r.mo_at), "dso_by": r.dso_by, "dso_at": _iso(r.dso_at),
            "approved_at": _iso(r.approved_at), "handed_over_at": _iso(r.handed_over_at),
            "hours_to_approval": round((r.approved_at - r.triggered_at).total_seconds() / 3600, 1)
            if r.approved_at and r.triggered_at else None,
            "outbreak_declared": r.outbreak_declared, "declared_by": r.declared_by, "declared_at": _iso(r.declared_at),
            "closed_by": r.closed_by, "closed_at": _iso(r.closed_at), "close_note": r.close_note,
            "hub_export": r.hub_export, "evaluation": r.evaluation,
            "sitreps": [{"id": s.id, "kind": s.kind, "status": s.status, "drafted_at": _iso(s.drafted_at),
                         "approved_by": s.approved_by} for s in sitreps],
            "log": [{"at": _iso(x.at), "username": x.username, "role": x.role, "action": x.action, "detail": x.detail}
                    for x in logs],
            "needs": _needs(r)}


def _needs(r: EpiResponse) -> list:
    if r.status == "drafted":
        return ["mo"]
    if r.status == "mo_approved":
        return ["dso"]
    if r.status == "approved" and r.dso_level and not r.dso_at:
        return ["dso"]
    return []
