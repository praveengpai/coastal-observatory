"""H11 logic: instruments, scoring, referral rule, ward aggregation, signal rule, sample data (docs/OH_W3_MENTAL.md)."""
import random
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from . import common
from .w3_mental_tables import OhW3MentalEvent, OhW3MentalReferral, OhW3MentalScreen

HELPLINE = {"name": "Tele-MANAS", "number": "14416", "note": "National tele-mental-health helpline, free, 24 hours"}
DMHP = {"name": "District Mental Health Programme (DMHP)", "contact": "", "placeholder": True}   # contact to be confirmed

# Both instruments are free to use: PHQ-4 (Kroenke et al. 2009; PHQ family free for use, no permission needed) and
# PC-PTSD-5 (US National Center for PTSD, a US government work). Malayalam is machine-assisted, not yet validated.
PHQ4_ITEMS = [
    ("Feeling nervous, anxious or on edge", "പരിഭ്രമം, ഉത്കണ്ഠ, അസ്വസ്ഥത തോന്നുക"),
    ("Not being able to stop or control worrying", "ആശങ്ക നിർത്താനോ നിയന്ത്രിക്കാനോ കഴിയാതിരിക്കുക"),
    ("Little interest or pleasure in doing things", "കാര്യങ്ങൾ ചെയ്യുന്നതിൽ താൽപര്യമോ സന്തോഷമോ കുറയുക"),
    ("Feeling down, depressed or hopeless", "വിഷാദം, നിരാശ, പ്രതീക്ഷയില്ലായ്മ തോന്നുക"),
]
PHQ4_CHOICES = ["Not at all", "Several days", "More than half the days", "Nearly every day"]
PTSD_ITEMS = [
    ("Had nightmares about the event(s) or thought about it when you did not want to?",
     "സംഭവത്തെക്കുറിച്ച് ദുസ്വപ്നങ്ങൾ കാണുകയോ ആഗ്രഹിക്കാതെ ഓർമ്മ വരികയോ ചെയ്തോ?"),
    ("Tried hard not to think about it, or avoided places and things that reminded you of it?",
     "ഓർക്കാതിരിക്കാൻ ശ്രമിക്കുകയോ ഓർമ്മിപ്പിക്കുന്ന സ്ഥലങ്ങൾ ഒഴിവാക്കുകയോ ചെയ്തോ?"),
    ("Been constantly on guard, watchful or easily startled?", "എപ്പോഴും ജാഗ്രതയോടെ, എളുപ്പം ഞെട്ടുന്ന അവസ്ഥയിലായിരുന്നോ?"),
    ("Felt numb or detached from people, activities or your surroundings?",
     "ആളുകളിൽ നിന്നോ ചുറ്റുപാടിൽ നിന്നോ അകന്നതുപോലെ, മരവിപ്പ് തോന്നിയോ?"),
    ("Felt guilty or unable to stop blaming yourself or others for what happened?",
     "കുറ്റബോധം തോന്നുകയോ നിങ്ങളെയോ മറ്റുള്ളവരെയോ കുറ്റപ്പെടുത്താതിരിക്കാൻ കഴിയാതെ വരികയോ ചെയ്തോ?"),
]
PTSD_CUTOFF = 3
POSITIVE_SHARE_WATCH, POSITIVE_SHARE_WARNING, MIN_SCREENED = 0.20, 0.35, 10   # documented signal thresholds
SIGNAL_WINDOW_DAYS = 60


def instruments() -> dict:
    return {"phq4": {"name": "PHQ-4", "scale": "0-3 per item, total 0-12", "period": "last 2 weeks", "choices": PHQ4_CHOICES,
                     "items": [{"en": a, "ml": b} for a, b in PHQ4_ITEMS], "bands": "0-2 normal, 3-5 mild, 6-8 moderate, 9-12 severe",
                     "positive": "total 6 or more (moderate or severe)"},
            "pcptsd5": {"name": "PC-PTSD-5 style trauma screen", "scale": "yes/no per item, total 0-5", "period": "past month",
                        "choices": ["No", "Yes"], "items": [{"en": a, "ml": b} for a, b in PTSD_ITEMS],
                        "bands": "3 or more is positive", "positive": "total 3 or more"},
            "ml_status": "Machine-assisted Malayalam, pending validated translation (placeholder).",
            "helpline": HELPLINE, "dmhp": DMHP}


def score(instrument: str, answers: list[int]) -> tuple[int, str, bool]:
    """Return (score, band, positive). Raises ValueError for wrong length or out-of-range answers."""
    if instrument == "phq4":
        if len(answers) != 4 or any(a not in (0, 1, 2, 3) for a in answers):
            raise ValueError("PHQ-4 needs 4 answers, each 0 to 3.")
        s = sum(answers)
        band = "normal" if s <= 2 else "mild" if s <= 5 else "moderate" if s <= 8 else "severe"
        return s, band, s >= 6
    if instrument == "pcptsd5":
        if len(answers) != 5 or any(a not in (0, 1) for a in answers):
            raise ValueError("The trauma screen needs 5 answers, each 0 (no) or 1 (yes).")
        s = sum(answers)
        return s, ("positive" if s >= PTSD_CUTOFF else "negative"), s >= PTSD_CUTOFF
    raise ValueError("Unknown instrument.")


def referral_rule(instrument: str, band: str, positive: bool, self_harm: bool) -> tuple[str, str, str] | None:
    """(urgency, to, reason) or None. Self-harm risk or a severe PHQ-4 band is urgent."""
    if self_harm:
        return "urgent", "MO / DMHP", "self_harm"
    if instrument == "phq4" and band == "severe":
        return "urgent", "MO / DMHP", "severe_phq4"
    if instrument == "phq4" and band == "moderate":
        return "routine", "MO", "moderate_phq4"
    if instrument == "pcptsd5" and positive:
        return "routine", "MO", "ptsd_positive"
    return None


def ward_of(db: Session, person_id: str, hh_id: str | None = None) -> tuple[str | None, int | None]:
    from ..models import Household, Person
    p = db.get(Person, person_id)
    hh = hh_id or (p.hh_id if p else None)
    h = db.get(Household, hh) if hh else None
    return hh, (h.current_ward_id or h.issued_ward_id) if h else None


# ------------------------------------------------------------------ aggregation (works on plain dicts: real or sample)

def aggregate(events: list[dict], screens: list[dict], referrals: list[dict], pii: bool) -> dict:
    ev = {e["id"]: e for e in events}
    cells = defaultdict(lambda: {"screened": set(), "positive": set(), "severe": set()})
    for s in screens:
        c = cells[(s["event_id"], s["ward_id"])]
        c["screened"].add(s["person_id"])
        if s["positive"]:
            c["positive"].add(s["person_id"])
        if s["band"] == "severe" or s["self_harm"]:
            c["severe"].add(s["person_id"])
    wards = []
    for (eid, w), c in sorted(cells.items(), key=lambda x: (x[0][0], x[0][1] or 0)):
        n, pos = len(c["screened"]), len(c["positive"])
        share = round(pos / n, 3) if n else 0
        wards.append({"event_id": eid, "event": ev.get(eid, {}).get("name"), "ward_id": w,
                      "screened": common.suppress(n, pii), "positive": common.suppress(pos, pii),
                      "positive_share": share if (pii or n >= common.SUPPRESS_BELOW) else None,
                      "severe": common.suppress(len(c["severe"]), pii), "_n": n, "_share": share})
    cov = []
    for e in events:
        hh = {s["hh_id"] or s["person_id"] for s in screens if s["event_id"] == e["id"]}
        d = e.get("households_displaced") or 0
        cov.append({"event_id": e["id"], "event": e.get("name"), "kind": e["kind"], "event_date": e["event_date"],
                    "households_displaced": d, "households_screened": common.suppress(len(hh), pii),
                    "coverage": round(min(1, len(hh) / d), 3) if d and (pii or len(hh) >= common.SUPPRESS_BELOW) else None})
    done = sum(1 for r in referrals if r["status"] == "completed")
    urgent_open = sum(1 for r in referrals if r["urgency"] == "urgent" and r["status"] in ("open", "contacted"))
    ref = {"total": common.suppress(len(referrals), pii), "completed": common.suppress(done, pii),
           "completion": round(done / len(referrals), 3) if referrals and (pii or len(referrals) >= common.SUPPRESS_BELOW) else None,
           "urgent_open": common.suppress(urgent_open, pii)}
    return {"wards": wards, "coverage": cov, "referrals": ref}


def alerts(wards: list[dict]) -> list[dict]:
    out = []
    for w in wards:
        if w["_n"] >= MIN_SCREENED and w["_share"] >= POSITIVE_SHARE_WATCH:
            out.append({"event_id": w["event_id"], "ward_id": w["ward_id"], "share": w["_share"], "n": w["_n"],
                        "severity": "warning" if w["_share"] >= POSITIVE_SHARE_WARNING else "watch"})
    return out


def rows(db: Session):
    ev = [{"id": e.id, "kind": e.kind, "event_date": e.event_date.isoformat(), "name": e.name, "ward_ids": e.ward_ids or [],
           "households_displaced": e.households_displaced} for e in db.query(OhW3MentalEvent).order_by(OhW3MentalEvent.event_date.desc())]
    sc = [{"id": s.id, "event_id": s.event_id, "person_id": s.person_id, "hh_id": s.hh_id, "ward_id": s.ward_id,
           "screened_on": s.screened_on.isoformat(), "instrument": s.instrument, "score": s.score, "band": s.band,
           "positive": s.positive, "self_harm": s.self_harm, "screener_role": s.screener_role} for s in db.query(OhW3MentalScreen)]
    rf = [{"id": r.id, "screen_id": r.screen_id, "event_id": r.event_id, "person_id": r.person_id, "ward_id": r.ward_id,
           "urgency": r.urgency, "to": r.to, "reason": r.reason, "status": r.status,
           "created_at": r.created_at.isoformat()[:10], "completed_on": r.completed_on.isoformat() if r.completed_on else None}
          for r in db.query(OhW3MentalReferral).order_by(OhW3MentalReferral.id.desc())]
    return ev, sc, rf


def run_rules(db: Session) -> int:
    """Raise a human-pillar signal per (event, ward) whose positive share passes the threshold. Caller commits."""
    ev, sc, _ = rows(db)
    since = {e["id"]: date.fromisoformat(e["event_date"]) for e in ev}
    sc = [s for s in sc if s["event_id"] in since and date.fromisoformat(s["screened_on"]) <= since[s["event_id"]] + timedelta(days=SIGNAL_WINDOW_DAYS)]
    n = 0
    for a in alerts(aggregate(ev, sc, [], True)["wards"]):
        common.raise_signal(db, source_module="H11", dedup_key=f"ev{a['event_id']}:w{a['ward_id']}", pillar="human",
                            kind="post_event_distress", severity=a["severity"], ward_id=a["ward_id"],
                            title_en=f"Post-event distress: {round(a['share'] * 100)}% of {a['n']} people screened in ward {a['ward_id']} screened positive",
                            title_ml=f"സംഭവത്തിന് ശേഷമുള്ള മാനസിക സമ്മർദ്ദം: വാർഡ് {a['ward_id']}",
                            ref_table="oh_w3_mental_event", ref_id=str(a["event_id"]), detail=a)
        n += 1
    return n


# ------------------------------------------------------------------ sample data (no DB writes)

def demo() -> tuple[list, list, list]:
    rnd, today = random.Random(11), date.today()
    events = [{"id": 1, "kind": "flood", "event_date": (today - timedelta(days=21)).isoformat(), "name": "Sample monsoon flood",
               "ward_ids": [3, 4, 7], "households_displaced": 60},
              {"id": 2, "kind": "storm_surge", "event_date": (today - timedelta(days=75)).isoformat(), "name": "Sample storm surge",
               "ward_ids": [9], "households_displaced": 25}]
    screens, refs = [], []
    for i in range(48):
        w = (3, 4, 7)[i % 3]
        a = [rnd.choice((0, 0, 1, 1, 2, 3)) if w == 3 else rnd.choice((0, 0, 0, 1, 2)) for _ in range(4)]
        s, band, pos = score("phq4", a)
        sh = i == 5
        screens.append({"id": i + 1, "event_id": 1, "person_id": f"DEMO-P{i + 1:03d}", "hh_id": f"DEMO-H{i // 2 + 1:03d}", "ward_id": w,
                        "screened_on": (today - timedelta(days=rnd.randint(1, 14))).isoformat(), "instrument": "phq4", "score": s,
                        "band": band, "positive": pos, "self_harm": sh, "screener_role": "asha"})
        r = referral_rule("phq4", band, pos, sh)
        if r:
            refs.append({"id": len(refs) + 1, "screen_id": i + 1, "event_id": 1, "person_id": f"DEMO-P{i + 1:03d}", "ward_id": w,
                         "urgency": r[0], "to": r[1], "reason": r[2], "status": rnd.choice(("open", "contacted", "completed", "completed")),
                         "created_at": today.isoformat(), "completed_on": None})
    return events, screens, refs
