"""Screening: run a programme's rules over coded data and PROPOSE candidates. Never enrols anyone.

Facts come from:
  * the brain observation store (coded values only, already free of names and free text): camp counters,
    registration, household survey / WASH, water results, IDSP cases and signals, epidemic follow-ups, other
    programmes' prog.* codes. Screening is a system job, so it reads brain_observation directly (like the models).
  * the programme's own short screening / intake form (programme_screening), as codes `form.<field>`
  * enrolments: `household_enrolled` (someone else in the household is enrolled, e.g. TB contact tracing) and
    `enrolled` (this entity is enrolled in another programme)
  * an optional rule file's `extra_facts(db, prog, as_of)`

For a household programme, members' person facts count for the household; for a person programme, the household's
facts count for each member.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from . import framework as fw
from .tables import ProgrammeCandidate, ProgrammeEnrolment, ProgrammeScreening, ProgrammeTask

REPROPOSE_DAYS = 180


def _brain_facts(db: Session, codes: set) -> list:
    from ..brain.tables import BrainObservation as B
    if not codes:
        return []
    return db.query(B.entity_type, B.entity_id, B.code, B.observed_at, B.value_num, B.value_text, B.value_bool) \
        .filter(B.code.in_(sorted(codes)), B.entity_type.in_(("person", "household"))).all()


def _form_facts(db: Session, prog: fw.Programme) -> dict:
    """(etype, eid) -> {form.<k>: [Fact]} from each entity's latest screening form."""
    spec = prog.form()
    latest = {}
    for s in db.query(ProgrammeScreening).filter(ProgrammeScreening.programme == prog.key).order_by(ProgrammeScreening.id):
        latest[(s.entity_type, s.entity_id)] = s
    out = {}
    for ent, s in latest.items():
        facts = defaultdict(list)
        for k, v in (s.answers or {}).items():
            t = (spec.get(k) or {}).get("type")
            if t == "bool":
                facts[f"form.{k}"].append(fw.Fact(s.on, flag=bool(v)))
            elif t == "num":
                facts[f"form.{k}"].append(fw.Fact(s.on, num=float(v)))
            elif t == "multi":
                for x in v or []:
                    facts[f"form.{k}"].append(fw.Fact(s.on, text=str(x)))
            elif t:
                facts[f"form.{k}"].append(fw.Fact(s.on, text=str(v)))
        facts["form.screened"].append(fw.Fact(s.on, flag=True))
        out[ent] = facts
    return out


def collect(db: Session, prog: fw.Programme, as_of: date) -> tuple[dict, dict]:
    """Returns (facts per entity of the programme's type, context per entity)."""
    from ..models import Person
    scr = prog.body.get("screening") or {}
    conds = [scr.get("eligibility")] + [r.get("when") for r in scr.get("rules") or []]
    codes = set()
    for c in conds:
        fw.codes_in(c, codes)
    members = defaultdict(set)
    hh_of = {}
    for pid, hh in db.query(Person.person_id, Person.hh_id):
        if hh:
            members[hh].add(pid)
            hh_of[pid] = hh
    facts = defaultdict(lambda: defaultdict(list))

    def put(ent_list, code, fact):
        for ent in ent_list:
            facts[ent][code].append(fact)

    def targets(etype, eid):
        if prog.entity == "household":
            if etype == "household":
                return [("household", eid)]
            return [("household", hh_of[eid])] if eid in hh_of else []
        if etype == "person":
            return [("person", eid)]
        return [("person", m) for m in members.get(eid, ())]

    for et, eid, code, at, vn, vt, vb in _brain_facts(db, {c for c in codes if not c.startswith("form.")}):
        put(targets(et, eid), code, fw.Fact(fw._as_date(at), vn, vt, vb))
    for (et, eid), fs in _form_facts(db, prog).items():
        for code, rows in fs.items():
            for f in rows:
                put(targets(et, eid), code, f)
    hook = getattr(prog.rules, "extra_facts", None) if prog.rules else None
    if hook:
        for (et, eid), fs in (hook(db, prog, as_of) or {}).items():
            for code, rows in fs.items():
                for f in rows:
                    put(targets(et, eid), code, f)
    # enrolments (any programme) for household_enrolled / enrolled conditions
    progs = fw.load_all()
    ctx = defaultdict(lambda: {"as_of": as_of, "enrolled": set(), "hh_enrolled": set()})
    for e in db.query(ProgrammeEnrolment):
        p = progs.get(e.programme)
        if p is None or p.terminal(e.state):
            continue
        ctx[(e.entity_type, e.entity_id)]["enrolled"].add((e.programme, e.state))
        hh = e.hh_id or (e.entity_id if e.entity_type == "household" else hh_of.get(e.entity_id))
        if not hh:
            continue
        if prog.entity == "household":
            ctx[("household", hh)]["hh_enrolled"].add((e.programme, e.state))
            facts[("household", hh)]          # make sure the household is evaluated
        else:
            for m in members.get(hh, ()):
                if (e.entity_type, e.entity_id) != ("person", m):
                    ctx[("person", m)]["hh_enrolled"].add((e.programme, e.state))
                    facts[("person", m)]
    return facts, ctx


def evaluate_entity(prog: fw.Programme, facts: dict, ctx: dict) -> tuple[bool, float, list]:
    scr = prog.body.get("screening") or {}
    elig = scr.get("eligibility")
    if elig and not fw.evaluate(elig, facts, ctx):
        return False, 0.0, []
    score, reasons = 0.0, []
    for r in scr.get("rules") or []:
        if fw.evaluate(r["when"], facts, ctx):
            score += float(r.get("weight", 1))
            reasons.append(r["key"])
    min_score = float((scr.get("propose_when") or {}).get("min_score", 1))
    return score >= min_score and (bool(reasons) or min_score <= 0), score, reasons


def run(db: Session, prog: fw.Programme, as_of: date | None = None, only: set | None = None) -> dict:
    """Propose / refresh candidates. `only`: limit to these (entity_type, entity_id) (e.g. after a form)."""
    if prog.status != "active":
        raise ValueError("Draft programmes do not screen yet.")
    if not (prog.body.get("screening") or {}).get("rules") and not (prog.body.get("screening") or {}).get("eligibility"):
        return {"evaluated": 0, "new": 0, "updated": 0, "lapsed": 0, "enrolments_updated": 0}
    as_of = as_of or date.today()
    facts, ctx = collect(db, prog, as_of)
    keys = set(facts) if only is None else set(only)
    open_enr = {}
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key):
        if not prog.terminal(e.state):
            open_enr[(e.entity_type, e.entity_id)] = e
    cands = defaultdict(list)
    for c in db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == prog.key):
        cands[(c.entity_type, c.entity_id)].append(c)
    closed = {}
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key,
                                                 ProgrammeEnrolment.closed_on.isnot(None)):
        k = (e.entity_type, e.entity_id)
        closed[k] = max(closed.get(k) or e.closed_on, e.closed_on)
    out = {"evaluated": 0, "new": 0, "updated": 0, "lapsed": 0, "enrolments_updated": 0}
    seen = set()
    for key in keys:
        if key[0] != prog.entity:
            continue
        out["evaluated"] += 1
        ok, score, reasons = evaluate_entity(prog, facts.get(key) or {}, ctx[key])
        band = fw.band_for(prog, score)
        if key in open_enr:                              # keep the register's priority current; no candidate
            e = open_enr[key]
            if ok and (e.score != score or (e.factors or []) != reasons or e.band != band):
                e.score, e.band, e.factors = score, band, reasons
                out["enrolments_updated"] += 1
            continue
        if not ok:
            continue
        seen.add(key)
        mine = sorted(cands.get(key) or [], key=lambda c: c.id)
        cur = next((c for c in mine if c.status == "open"), None)
        if cur is not None:
            if cur.score != score or (cur.reasons or []) != reasons or cur.band != band:
                out["updated"] += 1
            cur.score, cur.reasons, cur.band, cur.last_seen = score, reasons, band, as_of
            continue
        last = mine[-1] if mine else None
        if last is not None and last.status == "dismissed" and last.dismissed_until and last.dismissed_until >= as_of:
            continue
        if last is not None and last.status == "accepted" and (closed.get(key) is None or
                                                                closed[key] + timedelta(days=REPROPOSE_DAYS) > as_of):
            continue
        try:
            place = fw.entity_place(db, *key)
        except LookupError:
            continue
        db.add(ProgrammeCandidate(programme=prog.key, entity_type=key[0], entity_id=key[1], hh_id=place["hh_id"],
                                  ward_id=place["ward_id"], site_code=place["site_code"], reasons=reasons,
                                  score=score, band=band, status="open", first_proposed=as_of, last_seen=as_of))
        out["new"] += 1
    for key in keys:
        if key in seen or key in open_enr:
            continue
        for c in cands.get(key) or []:
            if c.status == "open":
                c.status = "lapsed"
                out["lapsed"] += 1
    if only is None:
        for key, cs in cands.items():
            if key in keys:
                continue
            for c in cs:
                if c.status == "open":
                    c.status = "lapsed"
                    out["lapsed"] += 1
    db.commit()
    return out


def submit_form(db: Session, prog: fw.Programme, entity_type: str, entity_id: str, answers: dict, by,
                on: date | None = None) -> dict:
    """Record a screening / intake form and re-run the rules for that one entity (it may become a candidate)."""
    fw.check_role(by, prog.role_list("screen", prog.role_list("record")), "fill the screening form")
    if prog.status != "active":
        raise ValueError("Draft programmes do not screen yet.")
    place = fw.entity_place(db, entity_type, entity_id)
    if not fw.Access(db, by, prog).in_place(place["ward_id"], place["site_code"]):
        raise PermissionError("This person or household is outside your area.")
    clean = fw.clean_values(prog.form(), answers, "form")
    db.add(ProgrammeScreening(programme=prog.key, entity_type=entity_type, entity_id=entity_id,
                              on=on or date.today(), by=by.username, answers=clean))
    db.commit()
    target = {(entity_type, entity_id)}
    if prog.entity == "household" and entity_type == "person":
        target = {("household", place["hh_id"])} if place["hh_id"] else set()
    res = run(db, prog, only=target)
    cand = None
    for et, eid in target:
        cand = db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == prog.key,
                                                   ProgrammeCandidate.entity_type == et,
                                                   ProgrammeCandidate.entity_id == eid,
                                                   ProgrammeCandidate.status == "open").first()
    return {"saved": True, "candidate_id": cand.id if cand else None, "reasons": cand.reasons if cand else [],
            "run": res}


def dismiss(db: Session, prog: fw.Programme, cand: ProgrammeCandidate, by, reason: str, days: int | None = None):
    fw.check_role(by, prog.role_list("review"), "review candidates")
    if not fw.Access(db, by, prog).sees_candidate(cand):
        raise PermissionError("This candidate is outside your area.")
    reasons = (prog.body.get("screening") or {}).get("dismiss_reasons") or fw.DEFAULT_DISMISS
    if reason not in reasons:
        raise ValueError(f"reason must be one of {reasons}")
    if cand.status != "open":
        raise ValueError("Only open candidates can be dismissed.")
    cand.status, cand.review_reason = "dismissed", reason
    cand.reviewed_by, cand.reviewed_at = by.username, datetime.utcnow()
    cand.dismissed_until = date.today() + timedelta(days=days or REPROPOSE_DAYS)
    db.commit()
    return cand


def accept(db: Session, prog: fw.Programme, cand: ProgrammeCandidate, by, **kw):
    fw.check_role(by, prog.role_list("review"), "review candidates")
    if not fw.Access(db, by, prog).sees_candidate(cand):
        raise PermissionError("This candidate is outside your area.")
    if cand.status != "open":
        raise ValueError("Only open candidates can be accepted.")
    return fw.enrol(db, prog, cand.entity_type, cand.entity_id, by, candidate=cand, **kw)


# ------------------------------------------------------------------ weather / tide alerts -> task lists

def active_triggers(db: Session, today: date) -> set:
    try:
        from ..public import active_triggers as pub
        return set(pub(db, today))
    except Exception:                     # public module being changed: same rule, read here
        db.rollback()
        from .. import config
        from ..models import Weather
        trig = set()
        for w in db.query(Weather).filter(Weather.day >= today, Weather.day <= today + timedelta(days=1)):
            if (w.rain_mm or 0) >= config.RAIN_ALERT_MM or (w.tide_max_m or 0) >= config.TIDE_ALERT_M:
                trig.add("flood")
        return trig


def run_alerts(db: Session, prog: fw.Programme, today: date | None = None, triggers: set | None = None) -> dict:
    """When a platform alert is active (heavy rain / high tide = 'flood', 'heat'), give each ward's ASHA a check-on
    task for every priority household on the register (verified enrolments first; unverified candidates too, marked)."""
    today = today or date.today()
    specs = prog.body.get("alert_tasks") or []
    if not specs or prog.status != "active":
        return {"triggers": [], "tasks": 0}
    trig = active_triggers(db, today) if triggers is None else set(triggers)
    made = 0
    for spec in specs:
        if spec["trigger"] not in trig:
            continue
        td = prog.task_def(spec["task"]) or {}
        bands = set(spec.get("bands") or [])
        states = set(spec.get("states") or [s for s in prog.states if not prog.terminal(s)])
        targets = []
        for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key):
            if e.state in states and (not bands or e.band in bands):
                targets.append((e.entity_type, e.entity_id, e.ward_id, e.site_code, e.id, e.asha_username, True))
        if spec.get("include_candidates", True):
            for c in db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == prog.key,
                                                         ProgrammeCandidate.status == "open"):
                if not bands or c.band in bands:
                    targets.append((c.entity_type, c.entity_id, c.ward_id, c.site_code, None,
                                    fw.ward_asha(db, c.ward_id), False))
        for et, eid, wid, site, enr_id, asha, verified in targets:
            sk = f"{prog.key}:alert:{spec['trigger']}:{today.isoformat()}:{et}:{eid}"
            if db.query(ProgrammeTask.id).filter(ProgrammeTask.source_key == sk).first():
                continue
            title = td.get("title_en") or spec["task"]
            db.add(ProgrammeTask(source_key=sk, programme=prog.key, enrolment_id=enr_id, entity_type=et,
                                 entity_id=eid, ward_id=wid, site_code=site, task_key=spec["task"], state="alert",
                                 owner_role=td.get("owner_role", "asha"), assignee=asha,
                                 title_en=(title + ("" if verified else " (not yet verified)"))[:200],
                                 title_ml=td.get("title_ml"), due=today))
            made += 1
    db.commit()
    return {"triggers": sorted(trig), "tasks": made}
