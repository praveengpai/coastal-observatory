"""X3 Event Desk, X4 fusion + joint risk assessment, X7 governance: the logic (routes are in app/ext_oh_joint.py).

Routing (ROUTING): animal -> vet, environment -> scientist, human -> dso/mo. An event with >= 2 pillars is "joint"
and goes on the monthly joint review agenda.

Fusion rules (fuse): items = open OhSignals (not X4, not discarded/closed, raised in the window) plus human-side
items read from the epidemic engine (EpiRisk watch/high, latest week; read-only, never copied). Items are grouped by
place: same ward, else same coastal cell (OhSite.cell_code), else within 2 km. A group holding >= 2 pillars makes ONE
fused signal (source_module X4, dedup key = the place), severity = max input + one step, capped at "alert".
Named rules only change the title and detail.rule; the generic rule F0 always applies:
  F1 animal die-off (dead_animal, poultry/duck die-off, fish kill, ...) + human signal in the same place
  F2 Vibrio index warning (environment, kind has "vibrio") + fisher illness (H9) or any human diarrhoea/GI signal
  F3 rodent / leptospirosis score (animal or environment) + human leptospirosis signal
  F4 fish kill (animal) + harmful algal bloom (environment, kind has "hab" or "algal")
  F0 any two pillars at the same place within the window
IdspAlert rows have no ward, only a site code, so they are shown on the desk as human items but not fused.
"""
import math
import re
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from . import config
from .common import raise_signal
from .core_tables import SEVERITIES, OhSignal, OhSite
from .joint_tables import (AGREEMENT_KINDS, AGREEMENT_STATUSES, LEAD_AGENCIES, OhJointAgreement, OhJointEvent,
                           OhJointJra, OhJointLog, OhJointReview)

ROUTING = {"animal": "vet", "environment": "scientist", "human": "dso/mo"}
DEFAULT_AGENCY = {"animal": "animal_husbandry", "environment": "nio", "human": "health"}
SECTORS = ("health", "vet", "scientist")
ROLE_SECTOR = {"dso": "health", "mo": "health", "vet": "vet", "scientist": "scientist"}
TRANSITIONS = {"new": ("triage",), "triage": ("verified", "discarded"), "verified": ("monitoring", "escalated"),
               "monitoring": ("escalated", "closed"), "escalated": ("closed",), "discarded": ("triage", "closed"),
               "closed": ()}
NEEDS_NOTE = ("discarded", "escalated", "closed")      # the "why" is mandatory
OPEN_STATES = ("new", "triage", "verified", "monitoring", "escalated")
MANUAL_KINDS = ("media", "rumour", "phone", "other")
EXPIRY_DAYS = 30          # no Indian standard; proposal, confirm with experts
PROXIMITY_KM = 2.0        # no Indian standard; proposal, confirm with experts
CONFIDENCE = ("low", "medium", "high")

PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-]{7,}\d)")
EMAIL_RE = re.compile(r"\S+@\S+\.\S+")
HONORIFIC_RE = re.compile(r"\b(?:Mr|Mrs|Ms|Smt|Shri|Sri|Dr|Kumari|Master)\.?\s+[A-Z][a-z]+")
SECRET_RE = re.compile(r"(password|passwd|secret|token=|api[_-]?key|bearer)", re.I)


def now() -> datetime:
    return datetime.utcnow()


# ---------- privacy guard for free text ----------
def text_problems(*texts) -> tuple[list[str], list[str]]:
    """(blocking, warnings): phone numbers and e-mails block; titles followed by a name only warn."""
    block, warn = [], []
    for t in texts:
        if not t:
            continue
        if PHONE_RE.search(t) or EMAIL_RE.search(t):
            block.append("Remove phone numbers and e-mail addresses.")
        if HONORIFIC_RE.search(t):
            warn.append("This looks like it contains a person's name. Describe the place and the problem, not the person.")
    return sorted(set(block)), sorted(set(warn))


# ---------- log ----------
def log(db: Session, p, entity: str, entity_id: int, action: str, *, event_id: int | None = None,
        from_status: str | None = None, to_status: str | None = None, note: str | None = None) -> OhJointLog:
    row = OhJointLog(username=getattr(p, "username", None) or "system", role=getattr(p, "role", None), entity=entity,
                     entity_id=entity_id, event_id=event_id, action=action, from_status=from_status,
                     to_status=to_status, note=(note or None) and note[:2000])
    db.add(row)
    db.flush()
    return row


def log_dict(r: OhJointLog) -> dict:
    return {"at": r.at.isoformat(timespec="seconds"), "user": r.username, "role": r.role, "entity": r.entity,
            "entity_id": r.entity_id, "action": r.action, "from": r.from_status, "to": r.to_status, "note": r.note}


# ---------- signals and events ----------
def transition_signal(db: Session, p, sig: OhSignal, to: str, note: str | None) -> OhSignal:
    if to not in TRANSITIONS.get(sig.status, ()):
        raise ValueError(f"A signal that is '{sig.status}' cannot go to '{to}'. Allowed: {', '.join(TRANSITIONS.get(sig.status, ())) or 'none'}.")
    if to in NEEDS_NOTE and not (note or "").strip():
        raise ValueError(f"Say why: a note is needed to move a signal to '{to}'.")
    block, _ = text_problems(note)
    if block:
        raise ValueError(block[0])
    old = sig.status
    sig.status, sig.updated_at = to, now()
    log(db, p, "signal", sig.id, "status", event_id=sig.event_id, from_status=old, to_status=to, note=note)
    return sig


def refresh_event(db: Session, ev: OhJointEvent) -> OhJointEvent:
    """Recompute pillars, joint flag and ward from the linked signals."""
    sigs = db.query(OhSignal).filter(OhSignal.event_id == ev.id).all()
    ev.pillars = sorted({s.pillar for s in sigs})
    ev.joint = len(ev.pillars) >= 2
    wards = [s.ward_id for s in sigs if s.ward_id]
    if wards:
        ev.ward_id = max(set(wards), key=wards.count)
    return ev


def create_event(db: Session, p, title: str, signal_ids: list[int], lead_agency: str | None = None,
                 owner_role: str | None = None, owner_user: str | None = None) -> OhJointEvent:
    sigs = db.query(OhSignal).filter(OhSignal.id.in_(signal_ids or [0])).all() if signal_ids else []
    if signal_ids and len(sigs) != len(set(signal_ids)):
        raise ValueError("Some signals were not found.")
    if lead_agency is None:
        lead_agency = DEFAULT_AGENCY.get(sigs[0].pillar, "health") if sigs else "health"
    if lead_agency not in LEAD_AGENCIES:
        raise ValueError("Unknown lead agency.")
    ev = OhJointEvent(title=title[:300], lead_agency=lead_agency, owner_role=owner_role, owner_user=owner_user,
                      status="open", created_by=getattr(p, "username", None), pillars=[], joint=False)
    db.add(ev)
    db.flush()
    log(db, p, "event", ev.id, "created", event_id=ev.id, to_status="open", note=title)
    link_signals(db, p, ev, sigs)
    return ev


def link_signals(db: Session, p, ev: OhJointEvent, sigs: list[OhSignal]) -> OhJointEvent:
    for s in sigs:
        if s.event_id == ev.id:
            continue
        if s.event_id:
            raise ValueError(f"Signal {s.id} already belongs to event {s.event_id}.")
        s.event_id = ev.id
        log(db, p, "event", ev.id, "signal_linked", event_id=ev.id, note=f"signal {s.id} ({s.pillar}, {s.source_module})")
    db.flush()
    was = ev.joint
    refresh_event(db, ev)
    if ev.joint and not was:
        log(db, p, "event", ev.id, "flagged_joint", event_id=ev.id, note="signals from 2 or more pillars: on the joint review agenda")
    return ev


def set_event(db: Session, p, ev: OhJointEvent, *, status=None, lead_agency=None, owner_role=None, owner_user=None,
              title=None, note=None) -> OhJointEvent:
    if lead_agency:
        if lead_agency not in LEAD_AGENCIES:
            raise ValueError("Unknown lead agency.")
        log(db, p, "event", ev.id, "lead_agency", event_id=ev.id, from_status=ev.lead_agency, to_status=lead_agency)
        ev.lead_agency = lead_agency
    if owner_role is not None or owner_user is not None:
        ev.owner_role = owner_role if owner_role is not None else ev.owner_role
        ev.owner_user = owner_user if owner_user is not None else ev.owner_user
        log(db, p, "event", ev.id, "owner", event_id=ev.id, note=f"{ev.owner_role or '-'} / {ev.owner_user or '-'}")
    if title:
        ev.title = title[:300]
    if status and status != ev.status:
        if status not in ("open", "monitoring", "closed"):
            raise ValueError("Status must be open, monitoring or closed.")
        if status == "closed" and not (note or "").strip():
            raise ValueError("Say why: a note is needed to close an event.")
        log(db, p, "event", ev.id, "status", event_id=ev.id, from_status=ev.status, to_status=status, note=note)
        ev.status = status
        ev.closed_at = now() if status == "closed" else None
    return ev


def routing_for(pillars) -> list[str]:
    out = [ROUTING[x] for x in pillars if x in ROUTING]
    if len(set(pillars)) >= 2:
        out.append("joint")
    return out


def signal_dict(s: OhSignal) -> dict:
    return {"id": s.id, "source_module": s.source_module, "pillar": s.pillar, "kind": s.kind, "title_en": s.title_en,
            "title_ml": s.title_ml, "severity": s.severity, "status": s.status, "ward_id": s.ward_id,
            "site_code": s.site_code, "oh_site_code": s.oh_site_code, "lat": s.lat, "lon": s.lon,
            "event_id": s.event_id, "detail": s.detail or {}, "route_to": ROUTING.get(s.pillar),
            "raised_at": s.raised_at.isoformat(timespec="seconds") if s.raised_at else None}


def event_dict(db: Session, ev: OhJointEvent, detail: bool = False) -> dict:
    d = {"id": ev.id, "title": ev.title, "lead_agency": ev.lead_agency, "owner_role": ev.owner_role,
         "owner_user": ev.owner_user, "status": ev.status, "pillars": ev.pillars or [], "joint": bool(ev.joint),
         "ward_id": ev.ward_id, "route_to": routing_for(ev.pillars or []),
         "created_at": ev.created_at.isoformat(timespec="seconds"),
         "n_signals": db.query(OhSignal).filter(OhSignal.event_id == ev.id).count()}
    if detail:
        d["signals"] = [signal_dict(s) for s in db.query(OhSignal).filter(OhSignal.event_id == ev.id).order_by(OhSignal.id)]
        q = db.query(OhJointLog).filter(OhJointLog.event_id == ev.id).order_by(OhJointLog.id)
        d["timeline"] = [log_dict(r) for r in q]
        d["jras"] = [jra_dict(j) for j in db.query(OhJointJra).filter_by(event_id=ev.id).order_by(OhJointJra.id)]
    return d


# ---------- human-side feed (read-only) ----------
def human_feed(db: Session, days: int = 14) -> list[dict]:
    """IDSP alerts and epidemic-engine risks as human pillar items. Not copied into OhSignal."""
    out = []
    since = now() - timedelta(days=days)
    try:
        from ..models import IdspAlert
        smap = {"immediate": "alert", "high": "warning", "watch": "watch"}
        for a in db.query(IdspAlert).filter(IdspAlert.status != "closed").order_by(IdspAlert.opened_at.desc()).limit(100):
            out.append({"key": f"idsp:{a.id}", "origin": "IDSP alert", "pillar": "human", "kind": a.kind,
                        "title_en": a.title, "severity": smap.get(a.severity, "watch"), "ward_id": None,
                        "site_code": a.site_code, "lat": None, "lon": None,
                        "at": a.opened_at.isoformat(timespec="seconds") if a.opened_at else None})
    except Exception:       # IDSP tables absent in a stripped test DB
        pass
    try:
        from ..epidemic_models import EpiRisk
        last = db.query(EpiRisk.week_start).order_by(EpiRisk.week_start.desc()).limit(1).scalar()
        if last and last >= (since - timedelta(days=7)).date():
            for r in db.query(EpiRisk).filter(EpiRisk.week_start == last, EpiRisk.level != "low"):
                out.append({"key": f"epi:{r.id}", "origin": "Epidemic engine", "pillar": "human",
                            "kind": f"epi_{r.disease}".lower(), "title_en": f"{r.disease} risk {r.level} (week of {r.week_start})",
                            "severity": "warning" if r.level == "high" else "watch", "ward_id": r.ward_id,
                            "site_code": r.site_code, "lat": None, "lon": None, "at": r.computed_at.isoformat(timespec="seconds")})
    except Exception:
        pass
    return out


# ---------- fusion ----------
def _km(a, b) -> float:
    r = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dphi, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _has(it, *words) -> bool:
    t = f"{it['kind']} {it['title']}".lower()
    return any(w in t for w in words)


DIEOFF = ("dieoff", "die_off", "die-off", "dead_animal", "fish_kill", "mortality", "stranding")
GI = ("diarrh", "gi_", "lws", "vomit", "cholera", "gastro", "fisher", "illness", "fever")


def match_rule(items: list[dict]) -> tuple[str, str]:
    """(rule code, plain-English name) for a cross-pillar group; the most specific rule wins."""
    by = lambda pl: [i for i in items if i["pillar"] == pl]
    human, animal, env = by("human"), by("animal"), by("environment")
    if any(_has(i, "fish_kill", "fish kill") for i in animal) and any(_has(i, "hab", "algal") for i in env):
        return "F4", "Fish kill with harmful algal bloom"
    if any(_has(i, "vibrio") for i in env) and any(i["source_module"] == "H9" or _has(i, *GI) for i in human):
        return "F2", "Vibrio warning with fisher or diarrhoeal illness"
    if any(_has(i, "lepto", "rodent") for i in animal + env) and any(_has(i, "lepto") for i in human):
        return "F3", "Rodent or leptospirosis signal with human leptospirosis"
    if any(_has(i, *DIEOFF) for i in animal) and human:
        return "F1", "Animal die-off with human illness cluster"
    return "F0", "Signals from two pillars at the same place"


def _items(db: Session, days: int) -> list[dict]:
    since = now() - timedelta(days=days)
    cells = {s.code: s.cell_code or (s.code if s.kind == "coastal_cell" else None) for s in db.query(OhSite)}
    pos = {s.code: (s.lat, s.lon) for s in db.query(OhSite) if s.lat is not None}
    out = []
    q = db.query(OhSignal).filter(OhSignal.source_module != "X4", OhSignal.status.in_(OPEN_STATES),
                                  OhSignal.raised_at >= since)
    for s in q.order_by(OhSignal.id):
        lat, lon = s.lat, s.lon
        if lat is None and s.oh_site_code in pos:
            lat, lon = pos[s.oh_site_code]
        out.append({"key": f"s{s.id}", "sid": s.id, "source_module": s.source_module, "pillar": s.pillar,
                    "kind": s.kind, "title": s.title_en, "severity": s.severity, "ward_id": s.ward_id,
                    "cell": cells.get(s.oh_site_code) if s.oh_site_code else None,
                    "lat": lat, "lon": lon, "event_id": s.event_id})
    for h in human_feed(db, days):
        if h["ward_id"] and h["key"].startswith("epi:"):
            out.append({"key": h["key"], "sid": None, "source_module": "EPI", "pillar": "human", "kind": h["kind"],
                        "title": h["title_en"], "severity": h["severity"], "ward_id": h["ward_id"], "cell": None,
                        "lat": None, "lon": None, "event_id": None})
    return out


def _groups(items: list[dict]):
    """Yield (place_key, members): ward groups, then coastal-cell groups, then 2 km proximity groups."""
    seen_sets = []
    def emit(key, members):
        ks = frozenset(m["key"] for m in members)
        if len({m["pillar"] for m in members}) < 2 or any(ks <= prev for prev in seen_sets):
            return None
        seen_sets.append(ks)
        return key, members
    wards = {}
    for i in items:
        if i["ward_id"]:
            wards.setdefault(i["ward_id"], []).append(i)
    for w in sorted(wards):
        g = emit(f"ward:{w}", wards[w])
        if g:
            yield g
    cells = {}
    for i in items:
        if i["cell"]:
            cells.setdefault(i["cell"], []).append(i)
    for c in sorted(cells):
        g = emit(f"cell:{c}", cells[c])
        if g:
            yield g
    geo = [i for i in items if i["lat"] is not None and i["lon"] is not None]
    used = set()
    for a in geo:
        if a["key"] in used:
            continue
        near = [b for b in geo if _km((a["lat"], a["lon"]), (b["lat"], b["lon"])) <= PROXIMITY_KM]
        g = emit(f"geo:{a['key']}", near)
        if g:
            used.update(m["key"] for m in near)
            yield g


def fuse(db: Session, days: int = 14, actor=None) -> list[OhSignal]:
    """Create or update one fused X4 signal per place with signals from >= 2 pillars. Idempotent. Caller commits."""
    out = []
    for place, members in _groups(_items(db, days)):
        code, rule_name = match_rule(members)
        top = max(SEVERITIES.index(m["severity"]) for m in members)
        sev = SEVERITIES[min(top + 1, len(SEVERITIES) - 1)]
        pillars = sorted({m["pillar"] for m in members})
        lead = max(members, key=lambda m: SEVERITIES.index(m["severity"]))
        ward = next((m["ward_id"] for m in members if m["ward_id"]), None)
        pt = next(((m["lat"], m["lon"]) for m in members if m["lat"] is not None), (None, None))
        sig = raise_signal(db, source_module="X4", dedup_key=place, pillar=lead["pillar"], kind="fused_one_health",
                           title_en=f"One Health: {rule_name} ({' + '.join(pillars)})", severity=sev, ward_id=ward,
                           lat=pt[0], lon=pt[1], ref_table="oh_signal",
                           detail={"rule": code, "pillars": pillars, "inputs": [m["key"] for m in members],
                                   "window_days": days})
        out.append(sig)
        _ensure_event(db, actor, sig, members)
    db.flush()
    return out


def _ensure_event(db: Session, actor, fused: OhSignal, members: list[dict]) -> None:
    """Put the fused signal and its unlinked input signals in one event (created once, flagged joint)."""
    sigs = [s for s in db.query(OhSignal).filter(OhSignal.id.in_([m["sid"] for m in members if m["sid"]] or [0]))]
    ev = db.get(OhJointEvent, fused.event_id) if fused.event_id else None
    if ev is None:
        ev = next((db.get(OhJointEvent, s.event_id) for s in sigs if s.event_id), None)
    if ev is None:
        ev = OhJointEvent(title=fused.title_en[:300], lead_agency="health", status="open", pillars=[], joint=False,
                          created_by="fusion")
        db.add(ev)
        db.flush()
        log(db, actor, "event", ev.id, "created", event_id=ev.id, to_status="open", note="created by signal fusion")
    for s in [fused] + sigs:
        if s.event_id is None:
            s.event_id = ev.id
            log(db, actor, "event", ev.id, "signal_linked", event_id=ev.id, note=f"signal {s.id} ({s.pillar}, {s.source_module})")
    db.flush()
    refresh_event(db, ev)


# ---------- joint risk assessment ----------
LIKELIHOOD = {1: "Unlikely", 2: "Possible", 3: "Likely", 4: "Almost certain"}
IMPACT = {1: "Minimal", 2: "Moderate", 3: "Major", 4: "Severe"}


def risk_matrix(likelihood: int, impact: int) -> str:
    """4x4 matrix on the platform risk scale: score = likelihood x impact; 1-2 normal, 3-4 watch, 6-8 warning, 9+ alert."""
    if likelihood not in LIKELIHOOD or impact not in IMPACT:
        raise ValueError("Likelihood and impact are 1 to 4.")
    s = likelihood * impact
    return "normal" if s <= 2 else "watch" if s <= 4 else "warning" if s <= 8 else "alert"


def matrix_grid() -> list[list[str]]:
    return [[risk_matrix(l, i) for i in (1, 2, 3, 4)] for l in (1, 2, 3, 4)]


def sector_of(p, requested: str | None = None) -> str:
    """dso/mo -> health, vet -> vet, scientist -> scientist. admin/coordinator must say which sector they act for."""
    s = ROLE_SECTOR.get(p.role)
    if s:
        if requested and requested != s:
            raise ValueError("You can only sign off for your own sector.")
        return s
    if p.role in ("admin", "coordinator") and requested in SECTORS:
        return requested
    raise ValueError("Say which sector you sign off for: health, vet or scientist.")


def clean_actions(actions) -> list[dict]:
    out = []
    for a in actions or []:
        text = (a.get("action") or "").strip()
        if not text:
            continue
        block, _ = text_problems(text)
        if block:
            raise ValueError(block[0])
        agency = a.get("owner_agency") or "health"
        if agency not in LEAD_AGENCIES:
            raise ValueError("Unknown owner agency.")
        due = a.get("due")
        if due:
            date.fromisoformat(str(due)[:10])
        out.append({"action": text[:400], "owner_agency": agency, "due": str(due)[:10] if due else None,
                    "done": bool(a.get("done")), "done_on": a.get("done_on")})
    return out


def jra_dict(j: OhJointJra) -> dict:
    return {"id": j.id, "event_id": j.event_id, "question": j.question, "likelihood": j.likelihood,
            "likelihood_label": LIKELIHOOD.get(j.likelihood), "impact": j.impact, "impact_label": IMPACT.get(j.impact),
            "confidence": j.confidence, "overall": j.overall, "rationale": j.rationale, "actions": j.actions or [],
            "status": j.status, "signoffs": j.signoffs or {}, "created_by": j.created_by,
            "created_at": j.created_at.isoformat(timespec="seconds"),
            "agreed_at": j.agreed_at.isoformat(timespec="seconds") if j.agreed_at else None,
            "completed_at": j.completed_at.isoformat(timespec="seconds") if j.completed_at else None}


def save_jra(db: Session, p, j: OhJointJra | None, data: dict) -> OhJointJra:
    if j is None:
        j = OhJointJra(event_id=data["event_id"], created_by=p.username, status="draft", signoffs={}, actions=[])
        db.add(j)
    elif j.status != "draft":
        raise ValueError("Only a draft assessment can be edited. Agreed ones are fixed; record changes in a new JRA.")
    for k in ("question", "rationale"):
        if k in data and data[k] is not None:
            block, _ = text_problems(data[k])
            if block:
                raise ValueError(block[0])
            setattr(j, k, data[k])
    if data.get("confidence"):
        if data["confidence"] not in CONFIDENCE:
            raise ValueError("Confidence is low, medium or high.")
        j.confidence = data["confidence"]
    if "likelihood" in data and data["likelihood"] is not None:
        j.likelihood = int(data["likelihood"])
    if "impact" in data and data["impact"] is not None:
        j.impact = int(data["impact"])
    j.overall = risk_matrix(j.likelihood, j.impact)
    if "actions" in data and data["actions"] is not None:
        j.actions = clean_actions(data["actions"])
    db.flush()
    log(db, p, "jra", j.id, "saved", event_id=j.event_id, to_status=j.status, note=f"L{j.likelihood} x I{j.impact} = {j.overall}")
    return j


def sign_jra(db: Session, p, j: OhJointJra, sector: str | None = None) -> OhJointJra:
    if j.status != "draft":
        raise ValueError("Already agreed.")
    s = sector_of(p, sector)
    sg = dict(j.signoffs or {})
    sg[s] = {"user": p.username, "role": p.role, "at": now().isoformat(timespec="seconds")}
    j.signoffs = sg
    log(db, p, "jra", j.id, "signoff", event_id=j.event_id, note=f"sector {s}")
    if len(sg) >= 2:
        j.status, j.agreed_at = "agreed", now()
        log(db, p, "jra", j.id, "agreed", event_id=j.event_id, from_status="draft", to_status="agreed",
            note=f"signed by {' + '.join(sorted(sg))}")
    db.flush()
    return j


def action_done(db: Session, p, j: OhJointJra, idx: int, note: str | None = None) -> OhJointJra:
    if j.status == "draft":
        raise ValueError("Agree the assessment (two sector sign-offs) before recording actions as done.")
    acts = [dict(a) for a in (j.actions or [])]
    if not 0 <= idx < len(acts):
        raise ValueError("No such action.")
    acts[idx]["done"], acts[idx]["done_on"] = True, date.today().isoformat()
    j.actions = acts
    log(db, p, "jra", j.id, "action_done", event_id=j.event_id, note=f"action {idx + 1}: {note or acts[idx]['action'][:80]}")
    if acts and all(a["done"] for a in acts) and j.status == "agreed":
        j.status, j.completed_at = "actions_done", now()
        log(db, p, "jra", j.id, "actions_done", event_id=j.event_id, from_status="agreed", to_status="actions_done")
    db.flush()
    return j


def metrics(db: Session) -> dict:
    """The master-plan 'done when': JRAs that went from signal to completed action."""
    done = db.query(OhJointJra).filter_by(status="actions_done").all()
    from_signal = 0
    for j in done:
        if db.query(OhSignal).filter(OhSignal.event_id == j.event_id).count():
            from_signal += 1
    return {"jra_total": db.query(OhJointJra).count(), "jra_agreed": db.query(OhJointJra).filter_by(status="agreed").count(),
            "jra_signal_to_action_done": from_signal}


# ---------- monthly review ----------
def month_bounds(month: str) -> tuple[datetime, datetime]:
    y, m = int(month[:4]), int(month[5:7])
    a = datetime(y, m, 1)
    return a, (datetime(y + (m == 12), m % 12 + 1, 1))


def build_agenda(db: Session, month: str) -> dict:
    a, b = month_bounds(month)
    evs = db.query(OhJointEvent).filter(OhJointEvent.joint.is_(True)).order_by(OhJointEvent.id).all()
    joint = [event_dict(db, e) for e in evs if e.status != "closed" or (e.closed_at and a <= e.closed_at < b)]
    jras = [jra_dict(j) | {"event_title": (db.get(OhJointEvent, j.event_id).title if db.get(OhJointEvent, j.event_id) else None)}
            for j in db.query(OhJointJra).filter(OhJointJra.status.in_(("draft", "agreed"))).order_by(OhJointJra.id)]
    per = {p: 0 for p in ROUTING}
    for pl, n in db.query(OhSignal.pillar, OhSignal.id).filter(OhSignal.raised_at >= a, OhSignal.raised_at < b):
        per[pl] = per.get(pl, 0) + 1
    open_per = {p: db.query(OhSignal).filter(OhSignal.pillar == p, OhSignal.status.in_(OPEN_STATES)).count() for p in ROUTING}
    soon = date.today() + timedelta(days=EXPIRY_DAYS)
    expiring = [agreement_dict(x) for x in db.query(OhJointAgreement).filter(
        OhJointAgreement.status.in_(("signed", "expired")), OhJointAgreement.valid_until.isnot(None),
        OhJointAgreement.valid_until <= soon)]
    return {"month": month, "joint_events": joint, "open_jras": jras, "signals_raised_by_pillar": per,
            "signals_open_by_pillar": open_per, "agreements_expiring": expiring, "metrics": metrics(db),
            "members": config.partners().get("joint_review", {}).get("members", ["dso", "vet", "scientist"]),
            "day_of_month": config.partners().get("joint_review", {}).get("day_of_month", 10)}


def review_dict(r: OhJointReview) -> dict:
    return {"id": r.id, "month": r.month, "held_on": r.held_on.isoformat() if r.held_on else None,
            "attendees": r.attendees or [], "agenda": r.agenda or {}, "decisions": r.decisions, "minutes": r.minutes,
            "recorded_by": r.recorded_by, "recorded_at": r.recorded_at.isoformat(timespec="seconds")}


# ---------- governance register ----------
def agreement_dict(a: OhJointAgreement) -> dict:
    left = (a.valid_until - date.today()).days if a.valid_until else None
    return {"id": a.id, "kind": a.kind, "title": a.title, "parties": a.parties, "placeholder": bool(a.placeholder),
            "status": a.status, "signed_on": a.signed_on.isoformat() if a.signed_on else None,
            "valid_until": a.valid_until.isoformat() if a.valid_until else None, "days_left": left,
            "doc_ref": a.doc_ref, "data_scope": a.data_scope, "notes": a.notes,
            "updated_at": a.updated_at.isoformat(timespec="seconds")}


def seed_agreements(db: Session) -> int:
    """Draft placeholder rows from config (idempotent via seed_key). Names are placeholders until confirmed."""
    nio, vet = config.nio(), config.vet_partner()
    rows = [("nio_dsa", "dsa", "NIO data-sharing and hosting agreement", f"Project team; {nio.get('lead') or 'NIO'}",
             bool(nio.get("placeholder", True)), "oh_water_*, oh_site, oh_signal (NIO station results and hosting)"),
            ("vet_mou", "mou", f"Veterinary hospital MoU - {vet.get('name', 'partner veterinary hospital')}",
             f"Project team; {vet.get('name', 'partner veterinary hospital')}", bool(vet.get("placeholder", True)),
             "animal_event, animal_holding, oh_signal (vet reports)"),
            ("idsp_sop", "sop", "IDSP joint SOP (human, animal, environment signal sharing)",
             "District Surveillance Office; animal husbandry; NIO", True, "oh_signal, idsp_alert (read-only)"),
            ("ethics", "ethics", "Ethics approval for the One Health study", "Institutional ethics committee", True,
             "household, person, animal_holding (de-identified)")]
    n = 0
    for key, kind, title, parties, ph, scope in rows:
        if db.query(OhJointAgreement).filter_by(seed_key=key).first() is None:
            db.add(OhJointAgreement(seed_key=key, kind=kind, title=title, parties=parties, placeholder=ph,
                                    status="draft", data_scope=scope, notes="Placeholder: to be confirmed with the partner.",
                                    updated_by="seed"))
            n += 1
    db.flush()
    return n


def check_expiry(db: Session) -> list[OhSignal]:
    """Signed agreements expire; X7 raises a watch signal 30 days before valid_until, a warning once expired."""
    out = []
    today = date.today()
    q = db.query(OhJointAgreement).filter(OhJointAgreement.status.in_(("signed", "expired")),
                                          OhJointAgreement.valid_until.isnot(None))
    for a in q:
        left = (a.valid_until - today).days
        if left > EXPIRY_DAYS:
            continue
        if left < 0 and a.status == "signed":
            a.status = "expired"
        title = (f"Agreement expired: {a.title}" if left < 0 else f"Agreement expires in {left} days: {a.title}")
        out.append(raise_signal(db, source_module="X7", dedup_key=f"agreement:{a.id}", pillar="human",
                                kind="agreement_expiry", title_en=title[:300], severity="warning" if left < 0 else "watch",
                                ref_table="oh_joint_agreement", ref_id=str(a.id),
                                detail={"kind": a.kind, "valid_until": a.valid_until.isoformat(), "days_left": left}))
    db.flush()
    return out


def save_agreement(db: Session, p, a: OhJointAgreement | None, data: dict) -> OhJointAgreement:
    if a is None:
        a = OhJointAgreement(kind=data.get("kind", "dsa"), title=data.get("title", ""))
        db.add(a)
    for k in ("kind", "title", "parties", "status", "doc_ref", "data_scope", "notes"):
        if data.get(k) is not None:
            setattr(a, k, data[k])
    for k in ("signed_on", "valid_until"):
        if k in data:
            setattr(a, k, date.fromisoformat(str(data[k])[:10]) if data[k] else None)
    if data.get("placeholder") is not None:
        a.placeholder = bool(data["placeholder"])
    if a.kind not in AGREEMENT_KINDS:
        raise ValueError("Unknown kind.")
    if a.status not in AGREEMENT_STATUSES:
        raise ValueError("Unknown status.")
    if not (a.title or "").strip():
        raise ValueError("A title is needed.")
    for t in (a.title, a.parties, a.notes, a.data_scope):
        block, _ = text_problems(t)
        if block:
            raise ValueError(block[0])
    if a.doc_ref and (SECRET_RE.search(a.doc_ref) or len(a.doc_ref) > 300):
        raise ValueError("The document reference must be a plain URL or path, with no passwords or tokens.")
    a.updated_by, a.updated_at = p.username, now()
    db.flush()
    log(db, p, "agreement", a.id, "saved", to_status=a.status, note=a.title)
    return a
