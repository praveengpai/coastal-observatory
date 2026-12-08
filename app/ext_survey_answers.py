"""Per-household survey answers, pending questions and "Continue survey" (owner's request, Dec 2026).

A house is rarely finished in one visit: the family is busy, the ASHA chooses the "Essential (≈5 min)" or
"Priority" set (app/survey_spec.TIERS), or she taps "Save and exit" half-way. So answers are kept MERGED PER HOUSEHOLD, not per visit:

- `survey_answer`      one row per (household, question): the latest value, when and by whom.
- `survey_answer_log`  every value ever given (audit / history): value, previous value, when, who, source, visit.
- `survey_state`       the household's survey set (essential | priority | full | addon), whether NIO's questions
                       apply (`nio`),
                       consent, first and last visit, and whether the last visit was saved part-way.

Pending questions are COMPUTED, never stored: every question of the current spec (app/survey_spec.py: basic +
MAGICS add-on; app/nio_schema.py: NIO) that is required and applies to this house given its current answers,
minus those answered. So a question added to the spec later is pending for every existing house at once, and a
follow-up that a later answer makes relevant appears as pending. Essential, Priority and Full houses count every
question (the set only decides what is asked first; "Complete Priority set" counts the priority ones). NIO questions
do not count for an "add-on only" house (NIO's team filled their own app) unless a continue visit opted into NIO
("Add NIO questions"). A follow-up whose parent question is still unanswered is not counted yet (its parent is).

Writers: the web registration (POST /api/hh/{code}/register, app/ext_register.py: first visit, "Save and exit",
continue), the ODK ingester (app/sync_odk.py: a later ODK submission fills pending answers too) and the one-off
migration of households saved before this module existed (`backfill`, run at startup and lazily).
Names, phone, house name and landmark never go into these tables (they stay in household_pii); the head's name
counts as answered when household_pii has it.

    GET /api/hh/{code}/survey      progress of one house (counts, pending fields, current answers, last visit)
    GET /api/survey/pending        houses with pending questions in my scope, most pending first
"""
from __future__ import annotations

import re
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import ids, nio_schema, survey_spec
from .db import Base, get_db
from .security import Principal, require

router = APIRouter(tags=["survey-progress"])

FIELD = ("admin", "coordinator", "asha", "doctor", "jphn", "mo", "surveyor")      # = households.FIELD
LIST_LIMIT = 500


# ------------------------------------------------------------------ tables

class SurveyAnswer(Base):
    __tablename__ = "survey_answer"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    field: Mapped[str] = mapped_column(String(48), primary_key=True)
    value: Mapped[object] = mapped_column(JSON)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    answered_by: Mapped[str | None] = mapped_column(String(60))
    source: Mapped[str | None] = mapped_column(String(10))           # web | odk | migrated
    visit_id: Mapped[str | None] = mapped_column(String(64))         # AddonResponse / WashSurvey instance id


class SurveyAnswerLog(Base):
    __tablename__ = "survey_answer_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    field: Mapped[str] = mapped_column(String(48))
    value: Mapped[object] = mapped_column(JSON)
    previous: Mapped[object | None] = mapped_column(JSON)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)
    answered_by: Mapped[str | None] = mapped_column(String(60))
    source: Mapped[str | None] = mapped_column(String(10))
    visit_id: Mapped[str | None] = mapped_column(String(64))


class SurveyState(Base):
    __tablename__ = "survey_state"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    mode: Mapped[str] = mapped_column(String(10), default="full")     # essential | priority | full | addon
    nio: Mapped[bool] = mapped_column(Boolean, default=False)          # NIO questions apply (full, or opted in)
    consent: Mapped[str | None] = mapped_column(String(3))            # yes | no
    first_visit_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_visit_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_visit_by: Mapped[str | None] = mapped_column(String(60))
    last_partial: Mapped[bool] = mapped_column(Boolean, default=False)   # last visit ended with "Save and exit"
    visits: Mapped[int] = mapped_column(Integer, default=0)
    migrated_at: Mapped[datetime | None] = mapped_column(DateTime)     # built from older per-visit rows


# ------------------------------------------------------------------ the questionnaire as one list

class Qd:
    """One question of the current spec, MAGICS or NIO, as the pending logic needs it."""
    __slots__ = ("field", "rel", "required", "family", "pii", "refs")

    def __init__(self, field, rel, required, family, pii=False):
        self.field, self.rel, self.required, self.family, self.pii = field, rel or "", bool(required), family, pii
        self.refs = [r for r in REF.findall(self.rel) if r != field]


REF = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
PII_FIELDS = ("head_name", "phone", "house_name", "landmark")


def questions() -> list[Qd]:
    """Read the spec each time: a question added to app/survey_spec or app/nio_schema is pending at once."""
    out = [Qd(a.field, a.rel, a.required, "magics", a.pii) for a in survey_spec.BASIC + survey_spec.ADDON]
    out += [Qd(q.field, q.rel, q.required, "nio") for q in nio_schema.FORM_QUESTIONS]
    return out


NIO_MODES = ("essential", "priority", "full")          # survey sets that include NIO's questions
TIER_MODES = ("essential", "priority")                 # survey sets with a fixed list (survey_spec.TIERS)


def tier_fields(name: str) -> set[str] | None:
    """Fields of a survey set; None = every question (full)."""
    return set(survey_spec.TIERS[name]) if name in survey_spec.TIERS else None


def empty(v) -> bool:
    return v is None or v == "" or v == [] or v == ()


def applicable(answers: dict, mode: str | None, nio: bool, qs: list[Qd] | None = None) -> dict[str, bool]:
    """field -> does this question apply to the house now? MAGICS always (behind consent = yes); NIO when `nio`.
    A question whose relevance refers to an applicable question that is still unanswered is not applicable yet
    (that parent is pending instead)."""
    qs = qs or questions()
    by = {q.field: q for q in qs}
    memo: dict[str, bool] = {}

    def included(q: Qd) -> bool:
        return q.family == "magics" or bool(nio)

    def app(f: str, stack: tuple = ()) -> bool:
        if f in memo:
            return memo[f]
        q = by.get(f)
        if q is None or not included(q):
            memo[f] = False
            return False
        ok = True
        if q.rel:
            for r in q.refs:
                if r in stack or r not in by:
                    continue
                if empty(answers.get(r)) and app(r, stack + (f,)):
                    ok = False
                    break
            if ok:
                try:
                    ok = nio_schema._truthy(nio_schema.evaluate(q.rel, answers))
                except ValueError:
                    ok = True
        memo[f] = ok
        return ok

    return {q.field: app(q.field) for q in qs}


def compute(answers: dict, mode: str | None, nio: bool, consent: str | None) -> dict:
    """Counts for one house: total = required applicable questions, done = answered among them; also the pending
    questions of each survey set (essential, priority) for "Complete Priority set"."""
    if consent != "yes":
        return {"total": 0, "done": 0, "pending": [], "tiers": {},
                "status": "refused" if consent == "no" else "not_started"}
    qs = questions()
    ap = applicable(answers, mode, nio, qs)
    req = [q.field for q in qs if q.required and ap[q.field]]
    pend = [f for f in req if empty(answers.get(f))]
    tiers = {name: [f for f in pend if f in fields] for name, fields in survey_spec.TIERS.items()}
    return {"total": len(req), "done": len(req) - len(pend), "pending": pend, "tiers": tiers,
            "status": "complete" if not pend else "partial"}


# ------------------------------------------------------------------ reading and writing answers

def answers_of(db: Session, hh_id: str, with_pii: bool = True) -> dict:
    out = {r.field: r.value for r in db.query(SurveyAnswer).filter(SurveyAnswer.hh_id == hh_id)}
    if with_pii:
        from .models import HouseholdPII
        hp = db.get(HouseholdPII, hh_id)
        if hp is not None:
            for k in PII_FIELDS:
                if getattr(hp, k, None):
                    out[k] = getattr(hp, k)
    return out


def _norm(v):
    if isinstance(v, tuple):
        return list(v)
    if isinstance(v, bool):
        return "yes" if v else "no"
    return v


def record(db: Session, hh_id: str, values: dict, *, by: str | None, at: datetime, source: str,
           visit_id: str | None, keep_newer: bool = False) -> list[str]:
    """Merge answers into the household's current answers (latest value per field) and log every change.
    keep_newer: an older submission (ODK re-sync, migration) never overwrites an answer given later.
    Names and phones are never stored here. Returns the fields that changed."""
    changed = []
    for f, v in values.items():
        if f in PII_FIELDS or empty(v):
            continue
        v = _norm(v)
        row = db.get(SurveyAnswer, (hh_id, f))
        if row is not None:
            if row.value == v:
                continue
            if keep_newer and row.answered_at and at and at < row.answered_at:
                continue
        prev = row.value if row is not None else None
        if row is None:
            row = SurveyAnswer(hh_id=hh_id, field=f)
            db.add(row)
        row.value, row.answered_at, row.answered_by, row.source, row.visit_id = v, at, by, source, visit_id
        db.add(SurveyAnswerLog(hh_id=hh_id, field=f, value=v, previous=prev, answered_at=at, answered_by=by,
                               source=source, visit_id=visit_id))
        changed.append(f)
    db.flush()
    return changed


def touch(st: SurveyState, at: datetime, by: str | None, partial: bool):
    if at and (st.first_visit_at is None or at < st.first_visit_at):
        st.first_visit_at = at
    if st.last_visit_at is None or at >= st.last_visit_at:
        st.last_visit_at, st.last_visit_by, st.last_partial = at, by, bool(partial)
    st.visits = (st.visits or 0) + 1


# ------------------------------------------------------------------ migration of older per-visit rows

ADDON_INTS = ("members_total", "n_under5", "n_over60", "households_sharing", "ill_count", "workdays_lost",
              "schooldays_lost")


def addon_values(a) -> dict:
    """An AddonResponse row as answers keyed by spec field name."""
    out = {k: getattr(a, k) for k in ADDON_INTS if getattr(a, k) is not None}
    if a.ill_2wk is not None:
        out["ill_2wk"] = "yes" if a.ill_2wk else "no"
    if a.ill_symptoms:
        out["ill_symptoms"] = a.ill_symptoms.split()
    if a.sampled_source_kind:
        out["sampled_source_kind"] = a.sampled_source_kind
    if a.consent is not None:
        out["consent"] = "yes" if a.consent else "no"
    return out


def nio_values(data: dict | None) -> dict:
    return {k: v for k, v in (data or {}).items() if k in nio_schema.BY_FIELD and not empty(v)}


def _at_of_addon(a) -> datetime:
    visit = (a.data or {}).get("visit") or {}
    got = visit.get("received_server")
    if got:
        try:
            return datetime.fromisoformat(got)
        except ValueError:
            pass
    return datetime.combine(a.collected_on or date.today(), time(0, 0))


def household_values(hh) -> dict:
    out = {}
    if hh is None:
        return out
    if hh.sticker_status in {n for n, _e, _m in survey_spec.STICKER}:
        out["sticker_status"] = hh.sticker_status
    if hh.flat_no:
        out["flat_no"] = hh.flat_no
    if hh.premises_id:
        out["premises_id"] = hh.premises_id
    return out


def ensure_state(db: Session, hh_id: str) -> SurveyState | None:
    """The household's survey state; built from its older add-on / survey rows the first time (migration).
    None when the house has never been surveyed."""
    st = db.get(SurveyState, hh_id)
    if st is not None:
        return st
    from .models import AddonResponse, Household, WashSurvey
    addons = (db.query(AddonResponse).filter(AddonResponse.hh_id == hh_id)
              .order_by(AddonResponse.collected_on, AddonResponse.id).all())
    washes = (db.query(WashSurvey).filter(WashSurvey.hh_id == hh_id, WashSurvey.form_scope == "full")
              .order_by(WashSurvey.created_at).all())
    if not addons and not washes:
        return None
    events = [(_at_of_addon(a), 0, a.collector, a.instance_id, addon_values(a)) for a in addons]
    events += [(w.created_at or datetime.combine(w.collected_on or date.today(), time(0)), 1, w.collector,
                w.instance_id, nio_values(w.data)) for w in washes]
    events.sort(key=lambda e: (e[0], e[1]))
    st = SurveyState(hh_id=hh_id, mode="full" if washes else "addon", nio=bool(washes), visits=0,
                     migrated_at=datetime.utcnow(), last_partial=False)
    db.add(st)
    consent = None
    for at, _k, by, iid, vals in events:
        if "consent" in vals:
            consent = vals["consent"]
        record(db, hh_id, vals, by=by, at=at, source="migrated", visit_id=iid)
        touch(st, at, by, False)
    if consent is None and washes:
        consent = "yes"
    st.consent = consent
    if consent == "yes":
        hh = db.get(Household, hh_id)
        basic = household_values(hh)
        if any(a.consent for a in addons) or washes:      # the registration asked "flat / shared building?"
            basic["in_building"] = "yes" if (hh is not None and (hh.flat_no or hh.premises_id)) else "no"
        if washes or addons:
            record(db, hh_id, {**basic, "consent": "yes"}, by=st.last_visit_by, at=st.first_visit_at,
                   source="migrated", visit_id=None, keep_newer=True)
    db.flush()
    return st


def backfill(db: Session) -> int:
    """Build the state of every household surveyed before this module existed. Cheap when nothing is missing."""
    from .models import AddonResponse, WashSurvey
    have = {h for (h,) in db.query(SurveyState.hh_id)}
    todo = ({h for (h,) in db.query(AddonResponse.hh_id).distinct()} |
            {h for (h,) in db.query(WashSurvey.hh_id).filter(WashSurvey.form_scope == "full").distinct()}) - have
    for h in sorted(todo):
        ensure_state(db, h)
    if todo:
        db.commit()
    return len(todo)


def startup():
    from .db import SessionLocal
    db = SessionLocal()
    try:
        backfill(db)
    finally:
        db.close()


# ------------------------------------------------------------------ the NIO survey row of a household

def nio_answers(answers: dict) -> dict:
    """The household's NIO answers (NIO columns and MAGICS extras), irrelevant follow-ups dropped (asking order)."""
    data = {k: answers[k] for k in nio_schema.BY_FIELD if not empty(answers.get(k))}
    for q in nio_schema.FORM_QUESTIONS:
        if q.field in data and not nio_schema.is_relevant(q, data):
            data.pop(q.field)
    return data


def nio_status(answers: dict) -> str:
    """complete when every applicable required NIO question is answered, else partial (NIO export column)."""
    qs = [Qd(q.field, q.rel, q.required, "nio") for q in nio_schema.FORM_QUESTIONS]
    ap = applicable(answers, "full", True, qs)
    return "partial" if any(ap[q.field] and q.required and empty(answers.get(q.field)) for q in qs) else "complete"


def household_bottles(db: Session, hh_id: str) -> list[str]:
    from .models import AddonResponse
    out = []
    for a in db.query(AddonResponse).filter(AddonResponse.hh_id == hh_id).order_by(AddonResponse.id):
        b = ((a.data or {}).get("visit") or {}).get("bottle") or {}
        if b.get("code") and b["code"] not in out:
            out.append(b["code"])
    return out


def sync_wash_survey(db: Session, hh_id: str, st: SurveyState, *, visit_id: str | None = None,
                     collector: str | None = None, on: date | None = None):
    """Keep the household's NIO survey row (WashSurvey, form_scope full: what the NIO export and NIO de-duplication
    read) equal to the merged NIO answers. An add-on house that opted into NIO gets its row on that visit."""
    from .models import WashSurvey
    if not st.nio:
        return None
    rows = (db.query(WashSurvey).filter(WashSurvey.hh_id == hh_id, WashSurvey.form_scope == "full")
            .order_by(WashSurvey.created_at).all())
    data = nio_answers(answers_of(db, hh_id, with_pii=False))
    if not rows:
        if not data or not visit_id:
            return None
        row = WashSurvey(instance_id=visit_id, hh_id=hh_id, form_scope="full", entry_mode="on_site",
                         collected_on=on or date.today(), collector=collector, created_at=datetime.utcnow(),
                         sample_ids=" ".join(household_bottles(db, hh_id)) or None, data=data)
        db.add(row)
        db.flush()
        from .wash_survey import mark_duplicates_for_survey
        mark_duplicates_for_survey(db, row)
        return row
    row = rows[-1]
    if row.data != data:
        row.data = data
    db.flush()
    return row


def refresh_from_submission(db: Session, hh_id: str, instance_id: str | None, at: datetime | None,
                            by: str | None):
    """After the ODK ingester saved a submission: merge its answers (never over newer ones) and resync."""
    from .models import AddonResponse, Household, WashSurvey
    had = db.get(SurveyState, hh_id) is not None
    st = ensure_state(db, hh_id)
    if st is None or not had:                 # just built from all rows, this submission included
        if st is not None:
            sync_wash_survey(db, hh_id, st)
        return st
    at = at or datetime.utcnow()
    a = db.query(AddonResponse).filter_by(instance_id=instance_id).first() if instance_id else None
    w = db.get(WashSurvey, instance_id) if instance_id else None
    vals = addon_values(a) if a is not None else {}
    if w is not None and w.form_scope == "full" and w.hh_id == hh_id:
        vals.update(nio_values(w.data))
        st.nio = True
    if vals.get("consent") == "yes":
        vals.update(household_values(db.get(Household, hh_id)))
    seen = db.query(SurveyAnswerLog).filter_by(hh_id=hh_id, visit_id=instance_id).first() is not None
    record(db, hh_id, vals, by=by, at=at, source="odk", visit_id=instance_id, keep_newer=True)
    if "consent" in vals and (st.last_visit_at is None or at >= st.last_visit_at):
        st.consent = vals["consent"]
    if not seen:
        touch(st, at, by, False)
    sync_wash_survey(db, hh_id, st)
    return st


# ------------------------------------------------------------------ progress of one house

def progress(db: Session, hh_id: str, pii: bool, detail: bool = True) -> dict:
    st = ensure_state(db, hh_id)
    if st is None:
        return {"registered": False, "total": 0, "done": 0, "pending_n": 0, "pending": [], "status": "not_started"}
    answers = answers_of(db, hh_id, with_pii=True)
    c = compute(answers, st.mode, st.nio, st.consent)
    out = {"registered": True, "mode": st.mode, "nio": bool(st.nio), "consent": st.consent, "status": c["status"],
           "total": c["total"], "done": c["done"], "pending_n": len(c["pending"]), "pending": c["pending"],
           "pending_tiers": {k: len(v) for k, v in c["tiers"].items()}, "tier_pending": c["tiers"],
           "last_visit": {"at": st.last_visit_at.isoformat() if st.last_visit_at else None, "by": st.last_visit_by,
                          "partial": bool(st.last_partial)}, "visits": st.visits or 0}
    if detail:
        out["answers"] = {k: v for k, v in answers.items() if pii or k not in PII_FIELDS}
        out["answered"] = {r.field: {"at": r.answered_at.isoformat() if r.answered_at else None, "by": r.answered_by,
                                     "source": r.source}
                           for r in db.query(SurveyAnswer).filter(SurveyAnswer.hh_id == hh_id)}
        out["spec_version"] = survey_spec.spec()["version"]
    return out


@router.get("/api/hh/{code}/survey")
def household_survey_progress(code: str, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    from .households import resolve_code
    from .models import Household
    from .onboarding_scope import require_ward
    c, kind = resolve_code(code)
    if kind == "invalid":
        raise HTTPException(422, "Not a valid household code (check the digits).")
    hh = db.get(Household, c)
    if hh is None:
        return {"code": c, "registered": False, "total": 0, "done": 0, "pending_n": 0, "pending": []}
    if hh.site_code and not p.can_see_site(hh.site_code):
        raise HTTPException(403, "This household is outside your sites.")
    require_ward(db, p, hh)
    out = progress(db, c, p.pii)
    db.commit()
    return {"code": c, **out}


# ------------------------------------------------------------------ houses with pending questions

@router.get("/api/survey/pending")
def pending_houses(ward_id: int | None = None, p: Principal = Depends(require(*FIELD)),
                   db: Session = Depends(get_db)):
    """Houses with pending questions: an ASHA her wards, a surveyor their scope, coordinator / admin all.
    Most pending first. ?ward_id= narrows to one ward of the caller's scope (403 outside it)."""
    from .ext_register import _scope_wards
    from .models import Household, HouseholdPII
    from .onboarding_scope import hh_ward
    from .queues import ward_label
    backfill(db)
    scope = _scope_wards(db, p)
    if ward_id is not None and scope is not None and ward_id not in scope:
        raise HTTPException(403, "This ward is outside your scope.")
    states = {s.hh_id: s for s in db.query(SurveyState).filter(SurveyState.consent == "yes")}
    hhs = db.query(Household).filter(Household.hh_id.in_(list(states) or [""])).all()
    hhs = [h for h in hhs if (not h.site_code or p.can_see_site(h.site_code)) and
           (scope is None or hh_ward(h) in scope) and (ward_id is None or hh_ward(h) == ward_id)]
    codes = [h.hh_id for h in hhs]
    answers: dict[str, dict] = {c: {} for c in codes}
    for i in range(0, len(codes), 400):
        chunk = codes[i:i + 400]
        for r in db.query(SurveyAnswer).filter(SurveyAnswer.hh_id.in_(chunk)):
            answers[r.hh_id][r.field] = r.value
        for hp in db.query(HouseholdPII).filter(HouseholdPII.hh_id.in_(chunk)):
            for k in PII_FIELDS:
                if getattr(hp, k, None):
                    answers[hp.hh_id][k] = getattr(hp, k)
    labels: dict = {}
    out = []
    for h in hhs:
        st = states[h.hh_id]
        c = compute(answers[h.hh_id], st.mode, st.nio, st.consent)
        if not c["pending"]:
            continue
        w = hh_ward(h)
        if w not in labels:
            labels[w] = ward_label(db, w) if w else {}
        a = answers[h.hh_id]
        row = {"code": h.hh_id, "display": ids.display_household(h.hh_id) if ids.parse_household(h.hh_id) else h.hh_id,
               "ward_id": w, "ward": labels[w], "pending": len(c["pending"]), "total": c["total"], "done": c["done"],
               "pending_priority": len(c["tiers"].get("priority", [])), "mode": st.mode, "nio": bool(st.nio), "last_visit_at": st.last_visit_at.isoformat()
               if st.last_visit_at else None, "last_visit_by": st.last_visit_by, "last_partial": bool(st.last_partial)}
        if p.pii:
            row.update(head_name=a.get("head_name"), house_name=a.get("house_name"))
        out.append(row)
    out.sort(key=lambda r: (-r["pending"], r["code"]))
    return {"count": len(out), "houses": out[:LIST_LIMIT], "truncated": len(out) > LIST_LIMIT, "ward_id": ward_id}
