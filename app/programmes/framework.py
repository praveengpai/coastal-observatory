"""Programme framework (docs/PROGRAMMES.md).

A programme is a DECLARATIVE definition (app/programmes/defs/<key>.yaml or .json) plus, optionally, a rule file
(app/programmes/rules/<key>.py). The framework gives every programme the same machinery:

  * definitions: load, validate, version (programme_def keeps every content version by digest)
  * screening: rules over coded data already in the brain (camp counters, registration, household survey, IDSP,
    epidemic follow-ups) and the programme's own short screening form -> CANDIDATES (screening.py). A candidate is
    never an enrolment: a person accepts it.
  * enrolment state machine: configurable states and transitions, who may record each state, what a state requires
    (e.g. the Ni-kshay ID before "confirmed"), outcomes on exit
  * tasks and follow-up schedules generated on entering a state (e.g. NTEP monthly adherence visits), owned by a role,
    assigned to the ward's ASHA and scoped by her wards (app.onboarding_scope)
  * referral targets (facility types; local facilities are configurable), indicators (brain measures), exports
    (CSV columns declared in the definition; nothing else is ever written) and privacy (who sees names, suppression)
  * a brain module per programme (prog.<key>.* codes) so indicators are queryable in the portals

Government portals (Ni-kshay, IHIP, Poshan Tracker, KSDMA) are reached by export / reporting and referral, not live
APIs; a definition's `portal.mode` says which (`export_referral`, `reporting`, `api` when one is offered later).
"""
import hashlib
import importlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ..security import PII_ROLES, ROLES, Principal

DEFS_DIR = Path(__file__).resolve().parent / "defs"
RULES_PKG = f"{__package__}.rules"
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,29}$")
ENTITIES = ("person", "household")
STATUSES = ("active", "draft", "retired")
FIELD_TYPES = ("bool", "num", "select", "multi", "date")
OPS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "nin", "between", "true", "false", "exists")
TASK_STATUSES = ("open", "done", "not_done", "cancelled")
MANAGERS = ("admin", "coordinator")
SUPPRESS_BELOW = 5
# What an export column may draw on. Anything else is refused when the definition loads.
EXPORT_SOURCES = {
    "row_no", "enrolment.id", "enrolment.state", "enrolment.state_label", "enrolment.external_ref",
    "enrolment.facility", "enrolment.enrolled_on", "enrolment.state_since", "enrolment.outcome",
    "enrolment.closed_on", "enrolment.score", "enrolment.band", "enrolment.factors", "enrolment.asha",
    "person.id", "person.age", "person.sex", "household.code", "ward.no", "ward.label", "lsgi.name",
    "pii.name", "pii.phone", "pii.address", "pii.head_name", "tasks.last_done_on", "tasks.next_due",
    "tasks.open", "tasks.overdue",
}
EXPORT_PREFIXES = ("field.", "event.", "answer.", "count.")   # field.<key>, event.<state>.on, answer.<task>.<field>,
WARD_SOURCES = ("ward.label", "ward.no", "lsgi.name")              # count.total / count.band.<b> / count.factor.<f> /
                                                                   # count.state.<s> (ward-level exports only)


class DefinitionError(ValueError):
    pass


# ------------------------------------------------------------------ definitions

@dataclass
class Programme:
    key: str
    body: dict
    digest: str
    path: str
    rules: object | None = None                   # the optional rule module
    states: dict = field(default_factory=dict)    # key -> state dict (ordered)

    def __getattr__(self, name):                  # convenient read access to top-level keys
        body = self.__dict__.get("body") or {}
        if name in body:
            return body[name]
        raise AttributeError(name)

    @property
    def version(self) -> str:
        return str(self.body.get("version", "1"))

    @property
    def status(self) -> str:
        return self.body.get("status", "active")

    @property
    def entity(self) -> str:
        return self.body.get("entity", "person")

    @property
    def enrols(self) -> bool:
        """False for wrapper views (e.g. IDSP), which have no enrolments of their own."""
        return bool(self.states)

    @property
    def privacy(self) -> dict:
        return self.body.get("privacy") or {}

    @property
    def roles(self) -> dict:
        return self.body.get("roles") or {}

    def role_list(self, what: str, default=MANAGERS) -> tuple:
        return tuple(self.roles.get(what) or default)

    @property
    def initial_state(self) -> str | None:
        return self.body.get("initial_state") or (next(iter(self.states)) if self.states else None)

    def terminal(self, state: str) -> bool:
        return bool((self.states.get(state) or {}).get("terminal"))

    def label(self, state: str, lang="en") -> str:
        s = self.states.get(state) or {}
        return s.get(f"label_{lang}") or s.get("label_en") or state

    def next_states(self, state: str) -> list:
        return list((self.body.get("transitions") or {}).get(state) or [])

    def task_defs(self, state: str | None = None) -> list:
        return [t for t in self.body.get("tasks") or [] if state is None or t.get("on_state") == state]

    def task_def(self, key: str) -> dict | None:
        return next((t for t in self.body.get("tasks") or [] if t["key"] == key), None)

    def fields(self) -> dict:
        return {f["key"]: f for f in self.body.get("fields") or []}

    def form(self) -> dict:
        return {f["key"]: f for f in (self.body.get("screening") or {}).get("form") or []}

    def code(self, suffix: str) -> str:
        return f"prog.{self.key}.{suffix}"

    def public(self, lang_both=True) -> dict:
        """What the programme page needs (no rules internals beyond labels)."""
        b = self.body
        scr = b.get("screening") or {}
        return {
            "key": self.key, "version": self.version, "status": self.status, "entity": self.entity,
            "name_en": b.get("name_en"), "name_ml": b.get("name_ml"), "short_en": b.get("short_en") or b.get("name_en"),
            "owner_agency": b.get("owner_agency"), "portal": b.get("portal") or {}, "summary_en": b.get("summary_en"),
            "summary_ml": b.get("summary_ml"), "disclaimer_en": b.get("disclaimer_en"),
            "disclaimer_ml": b.get("disclaimer_ml"), "magics_role_en": b.get("magics_role_en"),
            "wraps": b.get("wraps"), "links": b.get("links") or [],
            "states": [{"key": k, "label_en": s.get("label_en"), "label_ml": s.get("label_ml"),
                        "terminal": bool(s.get("terminal")), "requires": s.get("requires") or [],
                        "outcomes": s.get("outcomes") or [], "roles": s.get("roles") or list(self.role_list("record"))}
                       for k, s in self.states.items()],
            "initial_state": self.initial_state, "transitions": b.get("transitions") or {},
            "fields": b.get("fields") or [], "form": scr.get("form") or [],
            "rules": [{"key": r["key"], "label_en": r.get("label_en"), "label_ml": r.get("label_ml"),
                       "weight": r.get("weight", 1)} for r in scr.get("rules") or []],
            "bands": scr.get("bands") or [],
            "tasks": [{k: t.get(k) for k in ("key", "on_state", "owner_role", "title_en", "title_ml", "every_days",
                                              "count", "first_due_days", "form")} for t in b.get("tasks") or []],
            "referral_targets": b.get("referral_targets") or [],
            "indicators": b.get("indicators") or [],
            "exports": [{k: e.get(k) for k in ("key", "label_en", "label_ml", "portal", "pii", "roles")}
                        | {"columns": [c["name"] for c in e.get("columns") or []]} for e in b.get("exports") or []],
            "dismiss_reasons": (b.get("screening") or {}).get("dismiss_reasons") or DEFAULT_DISMISS,
            "relief_needs": b.get("relief_needs") or [],
            "privacy": {"sensitivity": self.privacy.get("sensitivity", "normal"),
                        "suppress_below": self.privacy.get("suppress_below", SUPPRESS_BELOW)},
        }


DEFAULT_DISMISS = ["not_eligible", "already_in_care", "declined", "moved_out", "duplicate", "data_error"]


def _read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        return json.loads(text)
    try:
        import yaml
    except ImportError as exc:      # PyYAML ships with uvicorn[standard]; JSON definitions need nothing
        raise DefinitionError(f"{path.name}: PyYAML is not installed (use a .json definition)") from exc
    return yaml.safe_load(text) or {}


def _roles_ok(roles, where):
    bad = [r for r in roles or [] if r not in ROLES]
    if bad:
        raise DefinitionError(f"{where}: unknown roles {bad}")


def _check_cond(c, where):
    if not isinstance(c, dict) or not c:
        raise DefinitionError(f"{where}: a condition must be a mapping")
    for k in ("all", "any", "none"):
        if k in c:
            for x in c[k]:
                _check_cond(x, where)
            return
    if "at_least" in c:
        for x in c.get("of") or []:
            _check_cond(x, where)
        return
    if "household_enrolled" in c or "enrolled" in c:
        return
    if "code" not in c:
        raise DefinitionError(f"{where}: condition needs code / all / any / none / at_least / household_enrolled")
    if c.get("op", "exists") not in OPS:
        raise DefinitionError(f"{where}: unknown op {c.get('op')}")


def validate(body: dict, fname: str = "") -> dict:
    """Check a definition; raise DefinitionError with a readable message. Returns the body."""
    w = fname or body.get("key", "?")
    key = body.get("key")
    if not key or not KEY_RE.match(str(key)):
        raise DefinitionError(f"{w}: key must be lower-case letters, digits, underscore")
    for req in ("name_en", "owner_agency"):
        if not body.get(req):
            raise DefinitionError(f"{w}: {req} is required")
    if body.get("status", "active") not in STATUSES:
        raise DefinitionError(f"{w}: status must be one of {STATUSES}")
    if body.get("entity", "person") not in ENTITIES:
        raise DefinitionError(f"{w}: entity must be person or household")
    states = [s["key"] for s in body.get("states") or []]
    if len(states) != len(set(states)):
        raise DefinitionError(f"{w}: duplicate state")
    if states:
        if body.get("initial_state") and body["initial_state"] not in states:
            raise DefinitionError(f"{w}: initial_state is not a state")
        for a, bs in (body.get("transitions") or {}).items():
            if a not in states or any(b not in states for b in bs or []):
                raise DefinitionError(f"{w}: transition {a} -> {bs} names an unknown state")
        for s in body.get("states") or []:
            _roles_ok(s.get("roles"), f"{w} state {s['key']}")
            for r in s.get("requires") or []:
                if r not in ("external_ref", "facility", "outcome") and not r.startswith("field."):
                    raise DefinitionError(f"{w} state {s['key']}: cannot require {r}")
    for k, v in (body.get("roles") or {}).items():
        _roles_ok(v, f"{w} roles.{k}")
    priv = body.get("privacy") or {}
    for k in ("name_roles", "aggregate_roles"):
        _roles_ok(priv.get(k), f"{w} privacy.{k}")
    leak = [r for r in priv.get("name_roles") or [] if r not in PII_ROLES]
    if leak:
        raise DefinitionError(f"{w}: privacy.name_roles may only list roles that read names today, not {leak}")
    for f in body.get("fields") or []:
        if f.get("type") not in FIELD_TYPES:
            raise DefinitionError(f"{w} field {f.get('key')}: type must be one of {FIELD_TYPES} (no free text)")
    scr = body.get("screening") or {}
    for f in scr.get("form") or []:
        if f.get("type") not in FIELD_TYPES:
            raise DefinitionError(f"{w} form {f.get('key')}: type must be one of {FIELD_TYPES} (no free text)")
    if scr.get("eligibility"):
        _check_cond(scr["eligibility"], f"{w} eligibility")
    seen = set()
    for r in scr.get("rules") or []:
        if not r.get("key") or r["key"] in seen:
            raise DefinitionError(f"{w}: screening rules need unique keys")
        seen.add(r["key"])
        _check_cond(r.get("when"), f"{w} rule {r['key']}")
    for t in body.get("tasks") or []:
        if t.get("on_state") not in states and t.get("on_state") != "alert":
            raise DefinitionError(f"{w} task {t.get('key')}: on_state must be a state (or 'alert')")
        _roles_ok([t.get("owner_role")], f"{w} task {t.get('key')}")
        for f in t.get("form") or []:
            if f.get("type") not in FIELD_TYPES:
                raise DefinitionError(f"{w} task {t['key']} field {f.get('key')}: no free text")
    for e in body.get("exports") or []:
        _roles_ok(e.get("roles"), f"{w} export {e.get('key')}")
        for c in e.get("columns") or []:
            src = c.get("source", "")
            if src not in EXPORT_SOURCES and not src.startswith(EXPORT_PREFIXES):
                raise DefinitionError(f"{w} export {e.get('key')}: unknown column source {src}")
            if e.get("level") == "ward" and src not in WARD_SOURCES and not src.startswith("count."):
                raise DefinitionError(f"{w} export {e.get('key')}: a ward-level export has ward and count columns only")
            if src.startswith("count.") and e.get("level") != "ward":
                raise DefinitionError(f"{w} export {e.get('key')}: count columns are for ward-level exports")
            if src.startswith("pii.") and not e.get("pii"):
                raise DefinitionError(f"{w} export {e.get('key')}: column {c['name']} is PII but the export is not")
    for o in body.get("observations") or []:
        if o.get("type", "num") not in ("num", "bool", "text") or not KEY_RE.match(o.get("code", "")):
            raise DefinitionError(f"{w} observation {o.get('code')}: bad code or type")
    return body


_CACHE: dict = {"stamp": None, "progs": {}}


def _stamp():
    return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in DEFS_DIR.glob("*") if p.suffix in (".yaml", ".yml", ".json")))


def load_all(force: bool = False) -> dict[str, Programme]:
    """Every definition file, validated. Cached until a file changes."""
    st = _stamp()
    if not force and _CACHE["stamp"] == st:
        return _CACHE["progs"]
    progs = {}
    for path in sorted(DEFS_DIR.glob("*")):
        if path.suffix not in (".yaml", ".yml", ".json") or path.name.startswith("_"):
            continue
        body = validate(_read(path), path.name)
        if body["key"] in progs:
            raise DefinitionError(f"{path.name}: duplicate programme key {body['key']}")
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
        prog = Programme(key=body["key"], body=body, digest=digest, path=str(path),
                         states={s["key"]: s for s in body.get("states") or []})
        try:
            prog.rules = importlib.import_module(f"{RULES_PKG}.{body['key']}")
        except ModuleNotFoundError as exc:
            if exc.name != f"{RULES_PKG}.{body['key']}":
                raise
        progs[prog.key] = prog
    _CACHE.update(stamp=st, progs=progs)
    return progs


def get(key: str) -> Programme:
    prog = load_all().get(key)
    if not prog:
        raise KeyError(key)
    return prog


def sync_defs(db: Session) -> list[dict]:
    """Record each definition's current content in programme_def (a new row when the digest changes)."""
    from .tables import ProgrammeDef
    out = []
    for prog in load_all().values():
        row = db.query(ProgrammeDef).filter(ProgrammeDef.key == prog.key, ProgrammeDef.digest == prog.digest).first()
        if row is None:
            db.query(ProgrammeDef).filter(ProgrammeDef.key == prog.key).update({"current": False})
            row = ProgrammeDef(key=prog.key, version=prog.version, status=prog.status, digest=prog.digest,
                               body=prog.body, current=True)
            db.add(row)
        elif not row.current:
            db.query(ProgrammeDef).filter(ProgrammeDef.key == prog.key).update({"current": False})
            row.current = True
        out.append({"key": prog.key, "version": prog.version, "digest": prog.digest[:12]})
    db.commit()
    return out


# ------------------------------------------------------------------ conditions (screening rules)

@dataclass
class Fact:
    at: date | None
    num: float | None = None
    text: str | None = None
    flag: bool | None = None


def _as_date(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    return v


def _str(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _match(f: Fact, op: str, value) -> bool:
    if op == "exists":
        return True
    if op == "true":
        return f.flag is True or (f.flag is None and f.num not in (None, 0) and f.text is None)
    if op == "false":
        return f.flag is False
    if op in ("gt", "ge", "lt", "le", "between"):
        if f.num is None:
            return False
        if op == "between":
            lo, hi = value
            return lo <= f.num <= hi
        v = float(value)
        return {"gt": f.num > v, "ge": f.num >= v, "lt": f.num < v, "le": f.num <= v}[op]
    actual = f.text if f.text is not None else (f.num if f.num is not None else f.flag)
    if op in ("in", "nin"):
        vals = {str(x) for x in (value or [])}
        hit = _str(actual) in vals
        return hit if op == "in" else not hit
    if op in ("eq", "ne"):
        hit = _str(actual) == str(value)
        if f.num is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
            hit = f.num == float(value)
        return hit if op == "eq" else not hit
    return False


def evaluate(cond: dict, facts: dict, ctx: dict) -> bool:
    """facts: code -> [Fact]; ctx: {'as_of': date, 'enrolled': {(prog, state)...}, 'hh_enrolled': {(prog, state)...}}"""
    if "all" in cond:
        return all(evaluate(c, facts, ctx) for c in cond["all"])
    if "any" in cond:
        return any(evaluate(c, facts, ctx) for c in cond["any"])
    if "none" in cond:
        return not any(evaluate(c, facts, ctx) for c in cond["none"])
    if "at_least" in cond:
        return sum(1 for c in cond.get("of") or [] if evaluate(c, facts, ctx)) >= int(cond["at_least"])
    if "household_enrolled" in cond or "enrolled" in cond:
        spec = cond.get("household_enrolled") or cond.get("enrolled")
        pool = ctx.get("hh_enrolled" if "household_enrolled" in cond else "enrolled") or set()
        states = set(spec.get("states") or [])
        return any(p == spec["programme"] and (not states or s in states) for p, s in pool)
    rows = facts.get(cond["code"]) or []
    if cond.get("days") is not None:
        lim = ctx["as_of"] - timedelta(days=int(cond["days"]))
        rows = [f for f in rows if f.at is None or f.at >= lim]
    if cond.get("latest") and rows:
        rows = [max(rows, key=lambda f: (f.at or date.min))]
    op = cond.get("op", "exists")
    return any(_match(f, op, cond.get("value")) for f in rows)


def codes_in(cond, out=None) -> set:
    out = set() if out is None else out
    if not isinstance(cond, dict):
        return out
    for k in ("all", "any", "none"):
        for c in cond.get(k) or []:
            codes_in(c, out)
    for c in cond.get("of") or []:
        codes_in(c, out)
    if cond.get("code"):
        out.add(cond["code"])
    return out


def band_for(prog: Programme, score: float) -> str | None:
    bands = (prog.body.get("screening") or {}).get("bands") or []
    best = None
    for b in sorted(bands, key=lambda b: b.get("min", 0)):
        if score >= b.get("min", 0):
            best = b["key"]
    return best


# ------------------------------------------------------------------ places, households, ASHAs

def entity_place(db: Session, entity_type: str, entity_id: str) -> dict:
    """{'hh_id', 'ward_id', 'site_code'} for a person (via their household) or a household."""
    from ..models import Household, Person
    hh_id, site = None, None
    if entity_type == "person":
        p = db.get(Person, entity_id)
        if p is None:
            raise LookupError("No such person.")
        hh_id, site = p.hh_id, p.site_code
    else:
        hh_id = entity_id
    hh = db.get(Household, hh_id) if hh_id else None
    if entity_type == "household" and hh is None:
        raise LookupError("No such household.")
    ward = (hh.current_ward_id or hh.issued_ward_id) if hh else None
    return {"hh_id": hh_id, "ward_id": ward, "site_code": (hh.site_code if hh else None) or site}


def ward_asha(db: Session, ward_id: int | None) -> str | None:
    if not ward_id:
        return None
    try:
        from ..onboarding_models import AshaWard
    except ImportError:
        return None
    rows = db.query(AshaWard.username, AshaWard.role).filter(AshaWard.ward_id == ward_id).order_by(AshaWard.id).all()
    prim = [u for u, r in rows if r == "primary"]
    return (prim or [u for u, _ in rows] or [None])[0]


_WARD_CACHE: dict = {}


def ward_labels(db: Session) -> dict:
    from ..models import GeoLsgi, GeoWard
    lsgi = {l.id: l for l in db.query(GeoLsgi)}
    out = {}
    for w in db.query(GeoWard):
        l = lsgi.get(w.lsgi_id)
        no = str(int(w.ward_no)) if str(w.ward_no).isdigit() else str(w.ward_no or "")
        out[w.id] = {"no": no, "label": " ".join(x for x in [l.name_en if l else "", f"ward {no}", w.name_en or ""] if x),
                     "lsgi": l.name_en if l else None}
    return out


# ------------------------------------------------------------------ access rules

class Access:
    """What one signed-in user may do in one programme.

    names: the role is in privacy.name_roles (and reads names today), within its sites; an ASHA sees names only for
    candidates in her wards and enrolments assigned to her (asha_scope: assigned) or in her wards (asha_scope: ward).
    aggregate: counts (suppressed below 5 for anyone who cannot see names in this programme)."""

    def __init__(self, db: Session, p: Principal, prog: Programme):
        from ..onboarding_scope import ward_scope
        self.p, self.prog = p, prog
        priv = prog.privacy
        self.scope = ward_scope(db, p)
        self.asha = p.role == "asha" and bool(priv.get("asha_sees_names", True))
        self.name_role = p.pii and p.role in (priv.get("name_roles") or []) and p.role != "asha"
        self.aggregate = (p.role in (priv.get("aggregate_roles") or MANAGERS) or self.name_role or self.asha)
        self.suppress_below = int(priv.get("suppress_below", SUPPRESS_BELOW))
        self.asha_scope = priv.get("asha_scope", "ward")

    @property
    def lists(self) -> bool:
        return self.name_role or self.asha

    @property
    def suppressed(self) -> bool:
        return not self.lists

    def in_place(self, ward_id, site_code) -> bool:
        if self.scope is not None:                       # ASHA with ward assignments
            return ward_id in self.scope
        if self.p.sites is None:                         # all sites
            return True
        return site_code is not None and self.p.can_see_site(site_code)

    def sees_candidate(self, c) -> bool:
        if not self.lists:
            return False
        if self.asha and not self.prog.privacy.get("asha_sees_candidates", True):
            return False
        return self.in_place(c.ward_id, c.site_code)

    def sees_enrolment(self, e) -> bool:
        if not self.lists:
            return False
        if self.asha and self.asha_scope == "assigned":
            return e.asha_username == self.p.username
        return self.in_place(e.ward_id, e.site_code)

    def sees_task(self, t, enrolment=None) -> bool:
        if self.p.role in MANAGERS and self.lists:
            return self.in_place(t.ward_id, t.site_code)
        if self.asha:
            if t.owner_role != "asha":
                return False
            if self.asha_scope == "assigned" and enrolment is not None:
                return enrolment.asha_username == self.p.username
            return self.in_place(t.ward_id, t.site_code) and (t.assignee in (None, self.p.username))
        if self.name_role:
            return (t.owner_role == self.p.role or self.p.role in self.prog.role_list("record")) \
                and self.in_place(t.ward_id, t.site_code)
        return False

    def small(self, n: int):
        return None if (self.suppressed and 0 < n < self.suppress_below) else n


def check_role(p: Principal, roles, what="do this"):
    if p.role not in roles:
        raise PermissionError(f"Your role cannot {what} in this programme.")


# ------------------------------------------------------------------ fields and answers

def clean_values(spec: dict, values: dict, where: str) -> dict:
    """Keep only declared keys, coerced to their type. Free text is never accepted."""
    out = {}
    for k, v in (values or {}).items():
        f = spec.get(k)
        if f is None:
            raise ValueError(f"{where}: unknown field {k}")
        if v is None or v == "":
            continue
        t = f["type"]
        if t == "bool":
            if isinstance(v, str):
                v = v.strip().lower() in ("1", "true", "yes", "y")
            out[k] = bool(v)
        elif t == "num":
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{where}: {k} must be a number")
            if f.get("min") is not None and out[k] < f["min"] or f.get("max") is not None and out[k] > f["max"]:
                raise ValueError(f"{where}: {k} is out of range")
        elif t == "select":
            if str(v) not in [str(o) for o in _opt_keys(f)]:
                raise ValueError(f"{where}: {k} must be one of {_opt_keys(f)}")
            out[k] = str(v)
        elif t == "multi":
            vals = v if isinstance(v, list) else str(v).split()
            bad = [x for x in vals if str(x) not in [str(o) for o in _opt_keys(f)]]
            if bad:
                raise ValueError(f"{where}: {k} has unknown options {bad}")
            out[k] = sorted({str(x) for x in vals})
        elif t == "date":
            try:
                out[k] = date.fromisoformat(str(v)[:10]).isoformat()
            except ValueError:
                raise ValueError(f"{where}: {k} must be a date (YYYY-MM-DD)")
    return out


def _opt_keys(f):
    return [o["key"] if isinstance(o, dict) else o for o in f.get("options") or []]


# ------------------------------------------------------------------ enrolment state machine and tasks

def open_enrolment(db: Session, prog: Programme, entity_type: str, entity_id: str):
    from .tables import ProgrammeEnrolment
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key,
                                                 ProgrammeEnrolment.entity_type == entity_type,
                                                 ProgrammeEnrolment.entity_id == entity_id):
        if not prog.terminal(e.state):
            return e
    return None


def _event(db, prog, e, kind, by: Principal | None, on: date, **kw):
    from .tables import ProgrammeEvent
    ev = ProgrammeEvent(programme=prog.key, enrolment_id=e.id, entity_type=e.entity_type, entity_id=e.entity_id,
                        kind=kind, on=on, by=by.username if by else "system", role=by.role if by else None, **kw)
    db.add(ev)
    db.flush()
    return ev


def enrol(db: Session, prog: Programme, entity_type: str, entity_id: str, by: Principal, on: date | None = None,
          candidate=None, state: str | None = None, values: dict | None = None, external_ref: str | None = None,
          facility: str | None = None, note: str | None = None):
    """A PERSON enrols someone (directly, or by accepting a candidate). Screening never calls this."""
    from .tables import ProgrammeEnrolment
    if prog.status != "active":
        raise ValueError("This programme is a draft: enrolment opens when its definition is marked active.")
    if not prog.enrols:
        raise ValueError("This programme view has no enrolments of its own.")
    check_role(by, prog.role_list("enrol", prog.role_list("record")), "enrol people")
    if entity_type != prog.entity:
        raise ValueError(f"This programme enrols a {prog.entity}.")
    if open_enrolment(db, prog, entity_type, entity_id):
        raise ValueError("Already enrolled (an open enrolment exists).")
    place = entity_place(db, entity_type, entity_id)
    acc = Access(db, by, prog)
    if not acc.in_place(place["ward_id"], place["site_code"]):
        raise PermissionError("This person or household is outside your area.")
    on = on or date.today()
    state = state or prog.initial_state
    if state not in prog.states or prog.terminal(state):
        raise ValueError("Unknown or closed starting state.")
    allowed_start = set((prog.body.get("start_states") or [prog.initial_state]))
    if state not in allowed_start:
        raise ValueError(f"Enrolment starts in {sorted(allowed_start)}.")
    e = ProgrammeEnrolment(programme=prog.key, def_version=prog.version, entity_type=entity_type, entity_id=entity_id,
                           hh_id=place["hh_id"], ward_id=place["ward_id"], site_code=place["site_code"], state=state,
                           state_since=on, enrolled_on=on, enrolled_by=by.username,
                           asha_username=ward_asha(db, place["ward_id"]),
                           data=clean_values(prog.fields(), values or {}, "fields"),
                           candidate_id=candidate.id if candidate is not None else None)
    if external_ref:
        e.external_ref = check_ref(prog, external_ref)
    if facility:
        e.facility = check_facility(db, prog, facility)
    if candidate is not None:
        e.score, e.band, e.factors = candidate.score, candidate.band, list(candidate.reasons or [])
    db.add(e)
    db.flush()
    ev = _event(db, prog, e, "enrolled", by, on, to_state=state, note=(note or None) and note[:300],
                data={"from_candidate": candidate.id if candidate is not None else None})
    _check_requires(prog, e, state)
    make_tasks(db, prog, e, state, on, ev.id)
    if candidate is not None:
        candidate.status, candidate.enrolment_id = "accepted", e.id
        candidate.reviewed_by, candidate.reviewed_at = by.username, datetime.utcnow()
    db.commit()
    return e


def check_ref(prog: Programme, ref: str) -> str:
    ref = str(ref).strip()
    pat = (prog.body.get("portal") or {}).get("ref_pattern")
    if pat and not re.fullmatch(pat, ref):
        lab = (prog.body.get("portal") or {}).get("ref_label_en", "reference")
        raise ValueError(f"{lab} is not in the expected format.")
    if len(ref) > 40:
        raise ValueError("Reference too long.")
    return ref


def check_facility(db: Session, prog: Programme, key: str) -> str:
    from .tables import ProgrammeFacility
    if not db.query(ProgrammeFacility).filter(ProgrammeFacility.programme == prog.key,
                                              ProgrammeFacility.key == key).first():
        raise ValueError("Unknown facility for this programme (add it under referral targets first).")
    return key


def _check_requires(prog: Programme, e, state: str):
    for r in (prog.states.get(state) or {}).get("requires") or []:
        if r == "external_ref" and not e.external_ref:
            lab = (prog.body.get("portal") or {}).get("ref_label_en", "external reference")
            raise ValueError(f"{prog.label(state)} needs the {lab}.")
        if r == "facility" and not e.facility:
            raise ValueError(f"{prog.label(state)} needs the referral facility.")
        if r == "outcome" and not e.outcome:
            raise ValueError(f"{prog.label(state)} needs an outcome.")
        if r.startswith("field.") and (e.data or {}).get(r[6:]) in (None, "", []):
            raise ValueError(f"{prog.label(state)} needs {r[6:]}.")


def transition(db: Session, prog: Programme, e, to_state: str, by: Principal, on: date | None = None,
               external_ref: str | None = None, facility: str | None = None, outcome: str | None = None,
               values: dict | None = None, note: str | None = None):
    if to_state not in prog.next_states(e.state):
        raise ValueError(f"Cannot move from {prog.label(e.state)} to {prog.label(to_state)}.")
    st = prog.states[to_state]
    check_role(by, st.get("roles") or prog.role_list("record"), f"record '{prog.label(to_state)}'")
    acc = Access(db, by, prog)
    if not (acc.sees_enrolment(e) or (by.role in MANAGERS and acc.in_place(e.ward_id, e.site_code))):
        raise PermissionError("This enrolment is outside your area or assignment.")
    on = on or date.today()
    if external_ref:
        e.external_ref = check_ref(prog, external_ref)
    if facility:
        e.facility = check_facility(db, prog, facility)
    if values:
        e.data = {**(e.data or {}), **clean_values(prog.fields(), values, "fields")}
    if outcome:
        if outcome not in (st.get("outcomes") or []):
            raise ValueError(f"Outcome must be one of {st.get('outcomes') or []}.")
        e.outcome = outcome
    _check_requires(prog, e, to_state)
    old = e.state
    e.state, e.state_since, e.updated_at = to_state, on, datetime.utcnow()
    if prog.terminal(to_state):
        e.closed_on = on
    ev = _event(db, prog, e, "state", by, on, from_state=old, to_state=to_state, note=(note or None) and note[:300],
                data={k: v for k, v in (("external_ref_set", bool(external_ref)), ("facility", facility),
                                        ("outcome", outcome)) if v})
    from .tables import ProgrammeTask
    for t in db.query(ProgrammeTask).filter(ProgrammeTask.enrolment_id == e.id, ProgrammeTask.status == "open",
                                            ProgrammeTask.state == old):
        t.status = "cancelled"
    make_tasks(db, prog, e, to_state, on, ev.id)
    hook = getattr(prog.rules, "on_transition", None) if prog.rules else None
    if hook:
        hook(db, prog, e, old, to_state)
    db.commit()
    return e


def update_fields(db: Session, prog: Programme, e, values: dict, by: Principal, external_ref=None, facility=None):
    check_role(by, prog.role_list("record"), "update enrolments")
    acc = Access(db, by, prog)
    if not (acc.sees_enrolment(e) or (by.role in MANAGERS and acc.in_place(e.ward_id, e.site_code))):
        raise PermissionError("This enrolment is outside your area or assignment.")
    clean = clean_values(prog.fields(), values or {}, "fields")
    if external_ref:
        e.external_ref = check_ref(prog, external_ref)
    if facility:
        e.facility = check_facility(db, prog, facility)
    e.data = {**(e.data or {}), **clean}
    e.updated_at = datetime.utcnow()
    _event(db, prog, e, "field", by, date.today(), data={**clean, **({"external_ref_set": True} if external_ref else {}),
                                                         **({"facility": facility} if facility else {})})
    db.commit()
    return e


def make_tasks(db: Session, prog: Programme, e, state: str, on: date, event_id: int):
    """Schedule the tasks a state declares: first_due_days after entering it, then every_days, count times."""
    from .tables import ProgrammeTask
    for td in prog.task_defs(state):
        n = int(td.get("count") or 1)
        for i in range(n):
            due = on + timedelta(days=int(td.get("first_due_days") or 0) + i * int(td.get("every_days") or 0))
            if td.get("due_month_day"):                  # e.g. "05-01": the next 1 May (pre-monsoon check), yearly
                mm, dd = (int(x) for x in str(td["due_month_day"]).split("-"))
                nxt = date(on.year, mm, dd)
                if nxt <= on:
                    nxt = date(on.year + 1, mm, dd)
                due = date(nxt.year + i, mm, dd)
            sk = f"{prog.key}:{e.id}:{td['key']}:{event_id}:{i + 1}"
            if db.query(ProgrammeTask.id).filter(ProgrammeTask.source_key == sk).first():
                continue
            title = td.get("title_en") or td["key"]
            db.add(ProgrammeTask(source_key=sk, programme=prog.key, enrolment_id=e.id, entity_type=e.entity_type,
                                 entity_id=e.entity_id, ward_id=e.ward_id, site_code=e.site_code, task_key=td["key"],
                                 state=state, owner_role=td.get("owner_role", "asha"),
                                 assignee=e.asha_username if td.get("owner_role", "asha") == "asha" else None,
                                 seq=i + 1, title_en=(f"{title} ({i + 1}/{n})" if n > 1 else title)[:200],
                                 title_ml=td.get("title_ml"), due=due))
    db.flush()


def complete_task(db: Session, prog: Programme, task, by: Principal, status: str = "done", answers: dict | None = None,
                  note: str | None = None):
    from .tables import ProgrammeEnrolment
    if status not in ("done", "not_done"):
        raise ValueError("status must be done or not_done")
    if task.status != "open":
        raise ValueError("This task is already closed.")
    enr = db.get(ProgrammeEnrolment, task.enrolment_id) if task.enrolment_id else None
    if not Access(db, by, prog).sees_task(task, enr):
        raise PermissionError("This task is not yours.")
    td = prog.task_def(task.task_key) or {}
    spec = {f["key"]: f for f in td.get("form") or []}
    clean = clean_values(spec, answers or {}, "answers")
    task.status, task.answers, task.done_by, task.done_at = status, clean, by.username, datetime.utcnow()
    if enr is not None:
        upd = {k: v for k, v in clean.items() if spec[k].get("updates_field")}
        if upd:
            enr.data = {**(enr.data or {}), **upd}
        _event(db, prog, enr, "task", by, date.today(), data={"task": task.task_key, "task_id": task.id,
                                                              "status": status, **clean},
               note=(note or None) and note[:300])
    db.commit()
    return task


# ------------------------------------------------------------------ brain module per programme

def brain_module(key: str):
    """The ModuleDef for app/brain/modules/prog_<key>.py: generic prog.<key>.* codes plus the definition's own."""
    from ..brain.registry import ModuleDef, obs
    prog = get(key)
    priv = prog.privacy
    roles = tuple(priv.get("aggregate_roles") or MANAGERS)
    roles = tuple(dict.fromkeys(roles + tuple(priv.get("name_roles") or ()) + (("asha",) if priv.get("asha_sees_names", True) else ())))
    ent = (prog.entity,)
    states = tuple(prog.states)
    o = [obs(prog.code("candidate"), f"{prog.short_en}: open screening candidate", "സ്ക്രീനിങ് നിർദേശം",
             type="bool", entity_types=ent, roles=roles, temporal=False),
         obs(prog.code("state"), f"{prog.short_en}: current enrolment state", "നിലവിലെ ഘട്ടം", type="text",
             allowed=states, entity_types=ent, roles=roles, temporal=False),
         obs(prog.code("enrolled"), f"{prog.short_en}: enrolled (date = enrolment)", "ചേർത്തു", type="bool",
             entity_types=ent, roles=roles),
         obs(prog.code("transition"), f"{prog.short_en}: entered a state (value = state, date = when)",
             "ഘട്ടമാറ്റം", type="text", allowed=states, entity_types=ent, roles=roles),
         obs(prog.code("task"), f"{prog.short_en}: follow-up task (value = done | not_done | open | overdue, date = due)",
             "തുടർ സന്ദർശനം", type="text", allowed=("done", "not_done", "open", "overdue"), entity_types=ent,
             roles=roles),
         obs(prog.code("outcome"), f"{prog.short_en}: outcome at exit", "ഫലം", type="text", entity_types=ent,
             roles=roles)]
    scr = prog.body.get("screening") or {}
    if scr.get("rules"):
        o += [obs(prog.code("score"), f"{prog.short_en}: screening score", "സ്കോർ", entity_types=ent, roles=roles,
                  temporal=False),
              obs(prog.code("factor"), f"{prog.short_en}: screening factor (one row per factor)", "ഘടകം",
                  type="text", allowed=tuple(r["key"] for r in scr["rules"]), entity_types=ent, roles=roles,
                  temporal=False)]
    if scr.get("bands"):
        o.append(obs(prog.code("band"), f"{prog.short_en}: priority band", "മുൻഗണന", type="text",
                     allowed=tuple(b["key"] for b in scr["bands"]), entity_types=ent, roles=roles, temporal=False))
    for d in prog.body.get("observations") or []:
        o.append(obs(prog.code(d["code"]), d.get("label_en") or d["code"], d.get("label_ml") or "",
                     type=d.get("type", "num"), unit=d.get("unit"), allowed=tuple(d.get("allowed") or ()),
                     entity_types=ent, roles=roles, temporal=not d.get("field")))

    def extract(ctx):
        from .tables import ProgrammeCandidate, ProgrammeEnrolment, ProgrammeEvent, ProgrammeTask
        db = ctx.db
        today = date.today()
        hint = lambda r: {"hh_id": r.hh_id} if getattr(r, "hh_id", None) else {}   # noqa: E731
        enrs = db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == key).all()
        open_ent = set()
        for e in enrs:
            base = {"entity_type": e.entity_type, "entity_id": e.entity_id, "ward_id": e.ward_id,
                    "site_code": e.site_code, **hint(e)}
            ref = f"programme_enrolment:{e.id}"
            yield {**base, "code": prog.code("enrolled"), "value": True, "observed_at": e.enrolled_on, "source_ref": ref}
            if not prog.terminal(e.state):
                open_ent.add((e.entity_type, e.entity_id))
                yield {**base, "code": prog.code("state"), "value": e.state, "source_ref": ref}
                if e.score is not None and scr.get("rules"):
                    yield {**base, "code": prog.code("score"), "value": e.score, "source_ref": ref}
                    for f in e.factors or []:
                        yield {**base, "code": prog.code("factor"), "value": f, "source_ref": f"{ref}#f:{f}"}
                if e.band and scr.get("bands"):
                    yield {**base, "code": prog.code("band"), "value": e.band, "source_ref": ref}
            if e.outcome:
                yield {**base, "code": prog.code("outcome"), "value": e.outcome, "observed_at": e.closed_on,
                       "source_ref": ref}
            for d in prog.body.get("observations") or []:
                if d.get("field") and (e.data or {}).get(d["field"]) not in (None, "", []):
                    v = e.data[d["field"]]
                    yield {**base, "code": prog.code(d["code"]), "value": " ".join(v) if isinstance(v, list) else v,
                           "source_ref": ref}
        by_id = {e.id: e for e in enrs}
        for ev in db.query(ProgrammeEvent).filter(ProgrammeEvent.programme == key,
                                                  ProgrammeEvent.kind.in_(("enrolled", "state"))):
            e = by_id.get(ev.enrolment_id)
            if ev.to_state:
                yield {"entity_type": ev.entity_type, "entity_id": ev.entity_id, "code": prog.code("transition"),
                       "value": ev.to_state, "observed_at": ev.on, "ward_id": e.ward_id if e else None,
                       "hh_id": e.hh_id if e else None, "source_ref": f"programme_event:{ev.id}"}
        task_obs = [d for d in prog.body.get("observations") or [] if d.get("task")]
        for t in db.query(ProgrammeTask).filter(ProgrammeTask.programme == key, ProgrammeTask.status != "cancelled"):
            st = "overdue" if t.status == "open" and t.due and t.due < today else t.status
            e = by_id.get(t.enrolment_id)
            base = {"entity_type": t.entity_type, "entity_id": t.entity_id, "ward_id": t.ward_id,
                    "site_code": t.site_code, "hh_id": e.hh_id if e else None}
            yield {**base, "code": prog.code("task"), "value": st, "observed_at": t.due,
                   "source_ref": f"programme_task:{t.id}"}
            for d in task_obs:
                if t.task_key == d["task"] and t.status == "done" and (t.answers or {}).get(d["answer"]) is not None:
                    v = t.answers[d["answer"]]
                    if d.get("type") == "bool" and isinstance(v, list):
                        v = bool(v) and v != ["none"]
                    elif isinstance(v, list):
                        v = " ".join(v)
                    yield {**base, "code": prog.code(d["code"]), "value": v, "observed_at": t.done_at,
                           "source_ref": f"programme_task:{t.id}"}
        for c in db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == key,
                                                     ProgrammeCandidate.status == "open"):
            if (c.entity_type, c.entity_id) in open_ent:
                continue
            base = {"entity_type": c.entity_type, "entity_id": c.entity_id, "ward_id": c.ward_id,
                    "site_code": c.site_code, **hint(c)}
            ref = f"programme_candidate:{c.id}"
            yield {**base, "code": prog.code("candidate"), "value": True, "source_ref": ref}
            if scr.get("rules"):
                yield {**base, "code": prog.code("score"), "value": c.score, "source_ref": ref}
                for f in c.reasons or []:
                    yield {**base, "code": prog.code("factor"), "value": f, "source_ref": f"{ref}#f:{f}"}
            if c.band and scr.get("bands"):
                yield {**base, "code": prog.code("band"), "value": c.band, "source_ref": ref}

    return ModuleDef(name=f"prog_{key}", label_en=f"Programme: {prog.name_en}", label_ml=prog.body.get("name_ml", ""),
                     entities=ent, observations=o, extract=extract, version=prog.version)
