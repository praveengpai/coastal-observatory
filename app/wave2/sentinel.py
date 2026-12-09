"""H10 Clinic and lab sentinel network: facility registry, weekly syndromic reports (Form P style), lab-confirmed case
reports (Form L style), completeness and timeliness, rise rules that raise H10 signals. Routes: app/ext_w2_sentinel.py.

Weeks run Monday to Sunday (as IDSP). Syndrome codes reuse app/idsp.py S_SYNDROMES; disease codes reuse P_DISEASES.
Thresholds are placeholders in app/wave2/placeholders/sentinel.json (see docs/W2_SENTINEL.md).
"""
import csv
import io
import os
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..idsp import P_LABEL, S_LABEL
from ..onehealth.common import raise_signal
from ..onehealth.core_tables import SEVERITIES, OhFacility
from . import config
from .sentinel_tables import (AGE_BANDS, FACILITY_KINDS, RESULTS, TESTS, W2SentinelCompliance, W2SentinelCount,
                              W2SentinelFacility, W2SentinelIntake, W2SentinelLab, W2SentinelReminder,
                              W2SentinelReport)

MODULE = "H10"
MAX_ROWS = 5000
# Form P style syndromes: (code, label). Codes in app.idsp where they exist; dog_bite and heat_illness are new.
SYNDROMES = [
    ("fever_lt7", S_LABEL["fever_lt7"]), ("fever_rash", S_LABEL["fever_rash"]), ("fever_bleed", S_LABEL["fever_bleed"]),
    ("lws", "Acute diarrhoea, watery"), ("lws_blood", "Acute diarrhoea, bloody"), ("jaundice", S_LABEL["jaundice"]),
    ("ili", S_LABEL["ili"]), ("sari", S_LABEL["sari"]), ("afp", S_LABEL["afp"]),
    ("dog_bite", "Dog bite"), ("animal_bite", "Other animal bite"), ("heat_illness", "Heat illness"),
]
SYNDROME_LABEL = dict(SYNDROMES)
AGE_ALL = AGE_BANDS + ("unk",)
UNUSUAL_MAX = 1000


def week_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def last_complete_week(today: date) -> date:
    return week_of(today) - timedelta(days=7)


def cfg(section: str) -> dict:
    return config.load("sentinel").get(section, {})


def read_csv(text: str) -> list[dict]:
    return [{(k or "").strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k}
            for r in csv.DictReader(io.StringIO(text.lstrip("﻿")))]


# ------------------------------------------------------------------ facilities

def _mirror(db: Session, f: W2SentinelFacility) -> None:
    row = db.get(OhFacility, f.code)
    if row is None:
        db.add(OhFacility(code=f.code, kind=f.kind, name=f.name, name_ml=f.name_ml, district_code=f.district_code,
                          ward_id=f.ward_id, placeholder=f.placeholder, active=f.active))
    elif row.kind in FACILITY_KINDS:
        row.name, row.name_ml, row.district_code, row.ward_id = f.name, f.name_ml, f.district_code, f.ward_id
        row.placeholder, row.active = f.placeholder, f.active


def upsert_facility(db: Session, d: dict, today: date | None = None) -> W2SentinelFacility:
    code = str(d.get("code") or "").strip().upper()
    if not code or len(code) > 16:
        raise ValueError("Facility code is required (16 characters at most).")
    kind = d.get("kind")
    if kind not in FACILITY_KINDS:
        raise ValueError(f"kind must be one of {', '.join(FACILITY_KINDS)}.")
    day = int(d.get("report_day", 0))
    if not 0 <= day <= 6:
        raise ValueError("report_day must be 0 (Monday) to 6 (Sunday).")
    f = db.get(W2SentinelFacility, code)
    if f is None:
        f = W2SentinelFacility(code=code, kind=kind, name=str(d.get("name") or code))
        f.reporting_from = week_of(today or date.today())
        db.add(f)
    f.kind, f.report_day = kind, day
    for k in ("name", "name_ml", "district_code", "lsgi_id", "ward_id", "contact_role"):
        if k in d and d[k] not in (None, ""):
            setattr(f, k, d[k])
    for k in ("placeholder", "active"):
        if k in d:
            setattr(f, k, bool(d[k]))
    if d.get("reporting_from"):
        f.reporting_from = week_of(date.fromisoformat(str(d["reporting_from"])[:10]))
    db.flush()
    _mirror(db, f)
    return f


def seed_facilities(db: Session, today: date | None = None) -> int:
    """Create the placeholder facilities from sentinel.json. Never overwrites a row already there."""
    block, n = cfg("facilities"), 0
    for it in block.get("items", []):
        if db.get(W2SentinelFacility, it["code"]) is None:
            upsert_facility(db, {**it, "placeholder": True}, today)
            n += 1
    return n


def _fac(db: Session, code: str) -> W2SentinelFacility | None:
    f = db.get(W2SentinelFacility, str(code or "").strip().upper())
    return f if f and f.active else None


def due_date(f: W2SentinelFacility, week: date) -> date:
    return week + timedelta(days=7 + f.report_day + int(cfg("timeliness").get("grace_days", 0)))


# ------------------------------------------------------------------ report intake

def _int(v, field: str) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number")
    if not 0 <= n <= 100000:
        raise ValueError(f"{field} out of range")
    return n


def _parse_day(v, field: str) -> date:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ValueError(f"{field} must be a date, YYYY-MM-DD")


def _counts(v) -> list[tuple[str, str, int]]:
    """{syndrome: {band: n} | n} -> [(syndrome, band, n)]"""
    out = []
    for syn, val in (v or {}).items():
        if syn not in SYNDROME_LABEL:
            raise ValueError(f"unknown syndrome {syn}")
        for band, n in (val.items() if isinstance(val, dict) else [("unk", val)]):
            if band not in AGE_ALL:
                raise ValueError(f"unknown age band {band}")
            out.append((syn, band, _int(n, f"{syn}.{band}")))
    return out


def group_long_rows(rows: list[dict]) -> list[dict]:
    """CSV long form (facility_code, week_start, syndrome, age_band, n, unusual_text, nil) -> report dicts."""
    reps: dict = {}
    for r in rows:
        key = (str(r.get("facility_code", "")).upper(), r.get("week_start", ""))
        rep = reps.setdefault(key, {"facility_code": key[0], "week_start": key[1], "counts": {}, "_row": r.get("_row")})
        if r.get("unusual_text"):
            rep["unusual_text"] = r["unusual_text"]
        if str(r.get("nil", "")).lower() in ("1", "true", "yes", "y"):
            rep["nil"] = True
        if r.get("syndrome"):
            rep["counts"].setdefault(r["syndrome"], {})[r.get("age_band") or "unk"] = r.get("n", 0)
    return list(reps.values())


def _save_report(db: Session, f: W2SentinelFacility, week: date, counts, row: dict, channel: str, actor: str,
                 trusted: bool, now: datetime) -> W2SentinelReport:
    rep = db.query(W2SentinelReport).filter_by(facility_code=f.code, week_start=week).first()
    if rep is None:
        at = now
        if trusted and row.get("submitted_at"):
            at = datetime.fromisoformat(str(row["submitted_at"])[:19])
        rep = W2SentinelReport(facility_code=f.code, week_start=week, first_submitted_at=at)
        db.add(rep)
        db.flush()
    rep.ward_id, rep.updated_at, rep.submitted_by, rep.channel = f.ward_id, now, actor, channel
    rep.nil = not counts
    rep.unusual_text = (str(row.get("unusual_text"))[:UNUSUAL_MAX] if row.get("unusual_text") else None)
    db.query(W2SentinelCount).filter_by(report_id=rep.id).delete()
    merged: dict = defaultdict(int)
    for syn, band, n in counts:
        merged[(syn, band)] += n
    for (syn, band), n in merged.items():
        db.add(W2SentinelCount(report_id=rep.id, facility_code=f.code, week_start=week, ward_id=f.ward_id,
                               syndrome=syn, age_band=band, n=n))
    db.flush()
    return rep


def intake_reports(db: Session, rows: list[dict], channel: str, actor: str, trusted: bool = False,
                   now: datetime | None = None) -> dict:
    """Store weekly reports. A report may be replaced (corrected); the first submission time is kept for timeliness."""
    now = now or datetime.utcnow()
    ok, errors, touched = 0, [], []
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows per upload.")
    for i, row in enumerate(rows, start=1):
        label = row.get("_row", i)
        try:
            f = _fac(db, row.get("facility_code"))
            if f is None:
                raise ValueError("unknown or inactive facility_code")
            week = week_of(_parse_day(row.get("week_start"), "week_start"))
            if week > week_of(now.date()):
                raise ValueError("week is in the future")
            counts = _counts(row.get("counts"))
            if not counts and not row.get("nil"):
                raise ValueError("no counts: send counts, or tick nil report if there were no cases")
            _save_report(db, f, week, counts, row, channel, actor, trusted, now)
            touched.append((f.code, week))
            ok += 1
        except ValueError as e:
            errors.append({"row": label, "reason": str(e)})
    for code, week in set(touched):
        update_compliance(db, code, week, now.date())
        evaluate_rise(db, code, week, raise_signals=True)
    db.add(W2SentinelIntake(channel=channel, kind="reports", actor=actor, rows_ok=ok, rows_rejected=len(errors),
                            errors=errors[:50]))
    db.flush()
    return {"ok": ok, "rejected": len(errors), "errors": errors[:50]}


def intake_lab(db: Session, rows: list[dict], channel: str, actor: str, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    ok, errors, cases = 0, [], []
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows per upload.")
    for i, row in enumerate(rows, start=1):
        try:
            f = _fac(db, row.get("facility_code"))
            if f is None:
                raise ValueError("unknown or inactive facility_code")
            disease = str(row.get("disease", "")).strip().lower()
            if disease not in P_LABEL:
                raise ValueError("unknown disease code")
            test = str(row.get("test", "")).strip().lower()
            result = str(row.get("result", "")).strip().lower()
            if test not in TESTS:
                raise ValueError(f"test must be one of {', '.join(TESTS)}")
            if result not in RESULTS:
                raise ValueError(f"result must be one of {', '.join(RESULTS)}")
            sample = _parse_day(row.get("sample_date"), "sample_date")
            if sample > now.date():
                raise ValueError("sample_date is in the future")
            band = row.get("age_band") or None
            if band and band not in AGE_ALL:
                raise ValueError("unknown age band")
            ward = int(row["ward_id"]) if row.get("ward_id") not in (None, "") else None
            ref = str(row["ref"]).strip()[:64] if row.get("ref") else None
            lab = db.query(W2SentinelLab).filter_by(ref=ref).first() if ref else None
            if lab is None:
                lab = W2SentinelLab(ref=ref, reported_at=now)
                db.add(lab)
            lab.facility_code, lab.disease, lab.test, lab.result = f.code, disease, test, result
            lab.sample_date, lab.week_start, lab.ward_id, lab.age_band = sample, week_of(sample), ward, band
            lab.reported_by, lab.channel = actor, channel
            db.flush()
            cases.append(lab)
            ok += 1
        except (ValueError, TypeError) as e:
            errors.append({"row": row.get("_row", i), "reason": str(e)})
    for lab in cases:
        if lab.result == "positive":
            lab_signal(db, lab)
    db.add(W2SentinelIntake(channel=channel, kind="lab", actor=actor, rows_ok=ok, rows_rejected=len(errors),
                            errors=errors[:50]))
    db.flush()
    return {"ok": ok, "rejected": len(errors), "errors": errors[:50]}


# ------------------------------------------------------------------ completeness and timeliness

def update_compliance(db: Session, code: str, week: date, today: date) -> str | None:
    """Status of one facility-week: on_time / late / missing / pending. Only completed weeks are tracked."""
    f = db.get(W2SentinelFacility, code)
    if f is None or week + timedelta(days=6) >= today:
        return None
    due = due_date(f, week)
    rep = db.query(W2SentinelReport).filter_by(facility_code=code, week_start=week).first()
    if rep:
        status = "on_time" if rep.first_submitted_at.date() <= due else "late"
    else:
        status = "missing" if today > due else "pending"
    row = db.query(W2SentinelCompliance).filter_by(facility_code=code, week_start=week).first()
    if row is None:
        row = W2SentinelCompliance(facility_code=code, week_start=week)
        db.add(row)
    row.due_date, row.status, row.computed_at = due, status, datetime.utcnow()
    return status


def compute_compliance(db: Session, today: date | None = None, weeks: int = 8) -> int:
    today = today or date.today()
    last, n = last_complete_week(today), 0
    for f in db.query(W2SentinelFacility).filter_by(active=True):
        first = max(f.reporting_from or last, last - timedelta(days=7 * (weeks - 1)))
        w = first
        while w <= last:
            if update_compliance(db, f.code, w, today):
                n += 1
            w += timedelta(days=7)
    db.flush()
    return n


def build_reminders(db: Session, today: date | None = None) -> int:
    """Draft reminder rows for facilities whose report is due soon or overdue. Nothing is sent."""
    today, rc, n = today or date.today(), cfg("reminders"), 0
    soon = int(rc.get("due_soon_days", 1))
    facs = {f.code: f for f in db.query(W2SentinelFacility)}
    for c in db.query(W2SentinelCompliance).filter(W2SentinelCompliance.status.in_(("pending", "missing"))):
        f = facs.get(c.facility_code)
        if f is None or not f.active:
            continue
        if c.status == "missing":
            state, word, word_ml = "overdue", "overdue", "വൈകിയിരിക്കുന്നു"
        elif (c.due_date - today).days <= soon:
            state, word, word_ml = "due_soon", "due soon", "സമയമായി"
        else:
            continue
        if db.query(W2SentinelReminder).filter_by(facility_code=f.code, week_start=c.week_start, state=state).first():
            continue
        wk = c.week_start.isoformat()
        db.add(W2SentinelReminder(
            facility_code=f.code, week_start=c.week_start, state=state, contact_role=f.contact_role,
            channel=rc.get("channel", "whatsapp_draft"),
            text_en=rc.get("text_en", "Weekly sentinel report {week} is {state}.").format(week=wk, state=word),
            text_ml=rc.get("text_ml", "").format(week=wk, state=word_ml) or None))
        n += 1
    db.flush()
    return n


# ------------------------------------------------------------------ rules

def _totals(db: Session, code: str, week: date) -> dict:
    q = (db.query(W2SentinelCount.syndrome, func.sum(W2SentinelCount.n))
         .filter_by(facility_code=code, week_start=week).group_by(W2SentinelCount.syndrome))
    return {s: int(n) for s, n in q}


def evaluate_rise(db: Session, code: str, week: date, raise_signals: bool = False) -> list[dict]:
    """Week-on-week rule: this week's count vs the mean of the facility's previous reported weeks (baseline floor 1).
    Also any count of an immediate syndrome (AFP, fever with bleeding). Returns findings; raises H10 signals if asked."""
    rule = cfg("rise_rule")
    f = db.get(W2SentinelFacility, code)
    rep = db.query(W2SentinelReport).filter_by(facility_code=code, week_start=week).first()
    if f is None or rep is None:
        return []
    cur = _totals(db, code, week)
    nb = int(rule.get("baseline_weeks", 4))
    base_weeks = [week - timedelta(days=7 * k) for k in range(1, nb + 1)]
    have = [w for w in base_weeks if db.query(W2SentinelReport.id).filter_by(facility_code=code, week_start=w).first()]
    base: dict = defaultdict(int)
    for w in have:
        for s, n in _totals(db, code, w).items():
            base[s] += n
    out = []
    for syn, n in cur.items():
        sev, reason, mean = None, None, None
        imm = rule.get("immediate", {}).get(syn)
        if imm and n >= 1:
            sev, reason = imm, "immediate"
        if len(have) >= int(rule.get("min_baseline_reports", 2)):
            mean = base[syn] / len(have)
            ratio = n / max(mean, 1.0)
            for tier in ("watch", "warning", "alert"):
                t = rule.get(tier)
                if t and n >= t["min_count"] and ratio >= t["ratio"] and n - mean >= t["min_increase"]:
                    if sev is None or SEVERITIES.index(tier) > SEVERITIES.index(sev):
                        sev, reason = tier, "rise"
        if sev:
            out.append({"facility_code": code, "syndrome": syn, "week_start": week, "n": n, "mean": mean,
                        "ratio": None if mean is None else round(n / max(mean, 1.0), 2), "severity": sev,
                        "reason": reason, "ward_id": f.ward_id})
    if raise_signals:
        for r in out:
            label = SYNDROME_LABEL[r["syndrome"]]
            how = "reported" if r["reason"] == "immediate" else f"up from a 4-week mean of {r['mean']:.1f}"
            raise_signal(db, source_module=MODULE, dedup_key=f"rise:{code}:{r['syndrome']}:{week.isoformat()}",
                         pillar="human", kind="sentinel_rise", severity=r["severity"], ward_id=f.ward_id,
                         title_en=f"{label}: {r['n']} cases at {f.name}, week of {week.isoformat()} ({how})",
                         title_ml=f"{f.name_ml or f.name}: {r['n']} കേസുകൾ, ആഴ്ച {week.isoformat()}",
                         ref_table="w2_sentinel_report", ref_id=str(rep.id),
                         detail={"facility_code": code, "syndrome": r["syndrome"], "n": r["n"], "mean": r["mean"],
                                 "ratio": r["ratio"], "reason": r["reason"], "week_start": week.isoformat()})
    return out


def rising(db: Session, week: date) -> list[dict]:
    out = []
    for f in db.query(W2SentinelFacility).filter_by(active=True):
        out += evaluate_rise(db, f.code, week)
    return out


def lab_signal(db: Session, lab: W2SentinelLab) -> None:
    pr = cfg("lab_priority")
    sev = pr.get("severity", {}).get(lab.disease)
    if not sev:
        return
    since = lab.sample_date - timedelta(days=int(pr.get("cluster_days", 14)))
    q = db.query(W2SentinelLab).filter(W2SentinelLab.disease == lab.disease, W2SentinelLab.result == "positive",
                                       W2SentinelLab.sample_date >= since, W2SentinelLab.sample_date <= lab.sample_date)
    q = q.filter(W2SentinelLab.ward_id == lab.ward_id) if lab.ward_id is not None else q.filter(
        W2SentinelLab.ward_id.is_(None), W2SentinelLab.facility_code == lab.facility_code)
    n = q.count()
    if n >= int(pr.get("cluster_n", 3)):
        sev = SEVERITIES[min(SEVERITIES.index(sev) + 1, len(SEVERITIES) - 1)]
    name = P_LABEL[lab.disease]
    raise_signal(db, source_module=MODULE,
                 dedup_key=f"lab:{lab.disease}:{lab.ward_id if lab.ward_id is not None else 'f' + lab.facility_code}:{lab.week_start.isoformat()}",
                 pillar="human", kind="sentinel_lab_confirmed", severity=sev, ward_id=lab.ward_id,
                 title_en=f"Lab-confirmed {name}: {n} positive in {pr.get('cluster_days', 14)} days, week of {lab.week_start.isoformat()}",
                 title_ml=f"ലാബ് സ്ഥിരീകരിച്ച {name}: {n}",
                 ref_table="w2_sentinel_lab", ref_id=str(lab.id),
                 detail={"disease": lab.disease, "test": lab.test, "positives_in_window": n,
                         "facility_code": lab.facility_code, "week_start": lab.week_start.isoformat()})


# ------------------------------------------------------------------ aggregates for other modules

def weekly_counts(db: Session, syndrome: str | None, since: date) -> list[dict]:
    """Cases per ward per week: [{ward_id, week_start (Monday), n}] from reports with week_start >= the week of `since`.
    syndrome None sums all syndromes. Raw counts: callers showing them to non-PII roles must apply common.suppress."""
    q = db.query(W2SentinelCount.ward_id, W2SentinelCount.week_start, func.sum(W2SentinelCount.n)).filter(
        W2SentinelCount.week_start >= week_of(since))
    if syndrome:
        q = q.filter(W2SentinelCount.syndrome == syndrome)
    q = q.group_by(W2SentinelCount.ward_id, W2SentinelCount.week_start).order_by(
        W2SentinelCount.week_start, W2SentinelCount.ward_id)
    return [{"ward_id": w, "week_start": s, "n": int(n)} for w, s, n in q]


# ------------------------------------------------------------------ poller and jobs

def poll_api(db: Session) -> dict:
    """Disabled-by-default partner poller (placeholders sentinel.json > poller). No call unless enabled with a url."""
    pc = cfg("poller")
    if not pc.get("enabled") or not pc.get("url"):
        return {"enabled": False}
    import requests
    headers = {}
    if os.environ.get(pc.get("token_env", "")):
        headers["Authorization"] = "Bearer " + os.environ[pc["token_env"]]
    r = requests.get(pc["url"], headers=headers, timeout=20)
    r.raise_for_status()
    data = r.json()
    return {"enabled": True, "reports": intake_reports(db, data.get("reports", []), "api", "poller", trusted=True),
            "lab": intake_lab(db, data.get("lab", []), "api", "poller")}


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Seed facilities, refresh compliance, draft reminders, re-run rise rules for the last two complete weeks."""
    today = today or date.today()
    seeded = seed_facilities(db, today)
    compliance = compute_compliance(db, today)
    reminders = build_reminders(db, today)
    last, findings = last_complete_week(today), 0
    for f in db.query(W2SentinelFacility).filter_by(active=True):
        for w in (last, last - timedelta(days=7)):
            findings += len(evaluate_rise(db, f.code, w, raise_signals=True))
    poll = poll_api(db)
    db.commit()
    return {"facilities_seeded": seeded, "compliance_rows": compliance, "reminders_drafted": reminders,
            "rise_findings": findings, "poller": poll}
