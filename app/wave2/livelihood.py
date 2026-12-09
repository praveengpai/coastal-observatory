"""H6 nutrition / livelihood / silver economy and X13 economics and equity (docs/W2_LIVELIHOOD.md).

Intake (counts only), FIES scoring, signals, and the read models behind /oh/livelihood. The pure cost maths is in
livelihood_econ.py."""
import json
import os
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from ..models import GeoWard, Household, Report
from ..onehealth.common import raise_signal, suppress
from . import config
from .livelihood_econ import DEFAULT_BANDS, age_band, aggregate, episode_cost
from .livelihood_tables import (LivAnganwadi, LivFies, LivFishing, LivGrowthMonth, LivHhProfile, LivIllnessCost,
                                LivSkill)

MODULE = "livelihood"
FIES_ITEMS = ("worried", "healthy", "fewfood", "skipped", "ateless", "runout", "hungry", "whlday")
GROWTH_COUNTS = ("children_enrolled", "weighed", "underweight", "stunted", "wasted", "sam", "mam", "pregnant_women",
                 "lactating_women", "plw_covered", "thr_children", "thr_plw")
FISH_DAYS = ("days_at_sea", "days_lost_weather", "days_lost_illness", "days_lost_ban")


def cfg() -> dict:
    return config.load(MODULE)


def placeholder_flag() -> bool:
    return bool(config.placeholders(MODULE))


# ------------------------------------------------------------------ small helpers

def _bool(v) -> bool | None:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower() if v is not None else ""
    if s in ("1", "y", "yes", "true", "t"):
        return True
    if s in ("0", "n", "no", "false", "f"):
        return False
    return None


def _int(v, lo=0, hi=1_000_000) -> int:
    n = int(float(str(v).strip())) if v not in (None, "") else 0
    if not lo <= n <= hi:
        raise ValueError(f"{n} is outside {lo}-{hi}")
    return n


def _date(v) -> date:
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v).strip()[:10])


def _month(v) -> str:
    s = str(v).strip()[:7]
    d = date.fromisoformat(s + "-01")
    if d > date.today().replace(day=1):
        raise ValueError("month is in the future")
    return s


def ward_of_hh(db: Session, hh_id: str | None) -> int | None:
    h = db.get(Household, hh_id) if hh_id else None
    return (h.current_ward_id or h.issued_ward_id) if h else None


def ward_labels(db: Session) -> dict[int, str]:
    return {w.id: f"{w.ward_no} {w.name_en}" for w in db.query(GeoWard)}


def in_ban_window(d: date) -> bool:
    """True when `d` falls in the monsoon trawl ban window from the placeholders (month-day, may not wrap a year)."""
    f = cfg().get("fishing", {})
    md = d.strftime("%m-%d")
    return f.get("ban_start", "06-10") <= md <= f.get("ban_end", "07-31")


def seed_centres(db: Session) -> int:
    """Anganwadi registry from placeholders. Never overwrites a row that staff have confirmed."""
    sec, n = cfg().get("anganwadi_centres", {}), 0
    for c in sec.get("centres", []):
        row = db.get(LivAnganwadi, c["code"])
        if row is not None and not row.placeholder:
            continue
        if row is None:
            row = LivAnganwadi(code=c["code"], name=c.get("name", c["code"]))
            db.add(row)
            n += 1
        row.name, row.name_ml, row.ward_id = c.get("name", c["code"]), c.get("name_ml"), c.get("ward_id")
        row.lat, row.lon, row.placeholder = c.get("lat"), c.get("lon"), bool(sec.get("placeholder"))
    db.flush()
    return n


# ------------------------------------------------------------------ FIES

def fies_score(items) -> tuple[int, str]:
    """FIES 8-item short scale: raw score = number of 'yes' answers (0-8) and its band from the placeholders."""
    vals = [_bool(i) for i in items]
    if len(vals) != 8 or any(v is None for v in vals):
        raise ValueError("FIES needs eight yes/no answers")
    raw = sum(1 for v in vals if v)
    for b in cfg().get("fies", {}).get("bands", []):
        if b["min"] <= raw <= b["max"]:
            return raw, b["key"]
    return raw, "severe" if raw >= 7 else "moderate" if raw >= 4 else "mild" if raw else "secure"


# ------------------------------------------------------------------ intake

def _run(rows: list[dict], one) -> dict:
    ok, errors = 0, []
    for i, r in enumerate(rows, 1):
        try:
            one(r)
            ok += 1
        except (ValueError, KeyError, TypeError) as e:
            errors.append({"row": i, "reason": str(e.args[0]) if e.args else "invalid row"})
    return {"ok": ok, "rejected": len(rows) - ok, "errors": errors[:50]}


def intake_growth(db: Session, rows: list[dict], channel: str, actor: str) -> dict:
    """Anganwadi monthly summary rows (centre_code, month, counts). Upsert on centre and month."""
    def one(r):
        code = str(r.get("centre_code", "")).strip()
        if db.get(LivAnganwadi, code) is None:
            raise ValueError(f"unknown centre {code}")
        vals = {k: _int(r.get(k)) for k in GROWTH_COUNTS}
        if vals["children_enrolled"] and vals["weighed"] > vals["children_enrolled"]:
            raise ValueError("weighed is more than enrolled")
        for k in ("underweight", "stunted", "wasted"):
            if vals[k] > vals["weighed"]:
                raise ValueError(f"{k} is more than weighed")
        if vals["sam"] + vals["mam"] > vals["weighed"]:
            raise ValueError("SAM plus MAM is more than weighed")
        month = _month(r.get("month"))
        row = db.query(LivGrowthMonth).filter_by(centre_code=code, month=month).first()
        if row is None:
            row = LivGrowthMonth(centre_code=code, month=month)
            db.add(row)
        for k, v in vals.items():
            setattr(row, k, v)
        row.entered_by, row.channel, row.updated_at = actor, channel, datetime.utcnow()
        db.flush()
    return _run(rows, one)


def intake_fishing(db: Session, rows: list[dict], channel: str, actor: str) -> dict:
    """Fishing days per household per week or month. Days at sea plus days lost cannot exceed the period."""
    f = cfg().get("fishing", {})

    def one(r):
        hh = str(r.get("hh_id", "")).strip()
        if not hh:
            raise ValueError("hh_id is required")
        kind = (str(r.get("period_kind") or "week")).strip().lower()
        if kind not in ("week", "month"):
            raise ValueError("period_kind is week or month")
        cap = f.get("max_days_week", 7) if kind == "week" else f.get("max_days_month", 31)
        vals = {k: _int(r.get(k), 0, cap) for k in FISH_DAYS}
        if sum(vals.values()) > cap:
            raise ValueError(f"days add up to more than {cap}")
        catch = r.get("catch_kg")
        catch = float(catch) if catch not in (None, "") else None
        if catch is not None and catch < 0:
            raise ValueError("catch_kg cannot be negative")
        start = _date(r.get("period_start"))
        row = db.query(LivFishing).filter_by(hh_id=hh, period_start=start, period_kind=kind).first()
        if row is None:
            row = LivFishing(hh_id=hh, period_start=start, period_kind=kind)
            db.add(row)
        for k, v in vals.items():
            setattr(row, k, v)
        row.catch_kg, row.ward_id = catch, ward_of_hh(db, hh)
        row.entered_by, row.channel = actor, channel
        db.flush()
    return _run(rows, one)


def intake_fies(db: Session, rows: list[dict], actor: str) -> dict:
    """FIES responses: hh_id, surveyed_on, items (list of 8) or columns worried..whlday."""
    def one(r):
        hh = str(r.get("hh_id", "")).strip()
        if not hh:
            raise ValueError("hh_id is required")
        items = r.get("items") or [r.get(k) for k in FIES_ITEMS]
        raw, band = fies_score(items)
        on = _date(r.get("surveyed_on") or date.today())
        row = db.query(LivFies).filter_by(hh_id=hh, surveyed_on=on).first()
        if row is None:
            row = LivFies(hh_id=hh, surveyed_on=on)
            db.add(row)
        row.items, row.raw_score, row.band = [int(_bool(i)) for i in items], raw, band
        row.ward_id, row.entered_by = ward_of_hh(db, hh), actor
        db.flush()
    return _run(rows, one)


def intake_skills(db: Session, rows: list[dict], actor: str) -> dict:
    opp = cfg().get("silver", {}).get("opportunity_types", [])

    def one(r):
        m = r.get("matched_opportunity") or None
        if m and opp and m not in opp:
            raise ValueError(f"opportunity must be one of {', '.join(opp)}")
        skills = r.get("skills") or []
        if isinstance(skills, str):
            skills = [s.strip() for s in skills.replace(";", ",").split(",") if s.strip()]
        age = int(r["age"]) if r.get("age") not in (None, "") else None
        if age is not None and not 0 <= age <= 120:
            raise ValueError("age out of range")
        wid = r.get("ward_id")
        db.add(LivSkill(person_id=r.get("person_id") or None, ward_id=int(wid) if wid not in (None, "") else None,
                        age=age, sex=(r.get("sex") or None), skills=skills,
                        willing_work=bool(_bool(r.get("willing_work"))), willing_volunteer=bool(_bool(r.get("willing_volunteer"))),
                        matched_opportunity=m, matched_on=date.today() if m else None, entered_by=actor))
        db.flush()
    return _run(rows, one)


def intake_profile(db: Session, rows: list[dict], actor: str) -> dict:
    eq = cfg().get("equity", {})

    def one(r):
        hh = str(r.get("hh_id", "")).strip()
        if not hh:
            raise ValueError("hh_id is required")
        ration = (r.get("ration_colour") or "").strip().lower() or None
        social = (r.get("social_group") or "").strip().lower() or None
        if ration and eq.get("ration_colours") and ration not in eq["ration_colours"]:
            raise ValueError("ration_colour must be one of " + ", ".join(eq["ration_colours"]))
        if social and eq.get("social_groups") and social not in eq["social_groups"]:
            raise ValueError("social_group must be one of " + ", ".join(eq["social_groups"]))
        row = db.get(LivHhProfile, hh) or LivHhProfile(hh_id=hh)
        db.add(row)
        row.fishing_hh, row.ration_colour, row.social_group = _bool(r.get("fishing_hh")), ration, social
        row.updated_at = datetime.utcnow()
        db.flush()
    return _run(rows, one)


def poll_feed(db: Session) -> dict:
    """Disabled-by-default poller for a partner feed of monthly Anganwadi summaries (JSON list)."""
    c = cfg().get("poshan_feed", {})
    if not c.get("enabled") or not c.get("url"):
        return {"enabled": False}
    token = os.environ.get(c.get("token_env", ""), "")
    req = urllib.request.Request(c["url"], headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:   # noqa: S310 (URL comes from the placeholder file)
            rows = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        return {"enabled": True, "error": str(e)[:200]}
    return {"enabled": True, **intake_growth(db, rows if isinstance(rows, list) else [], "poll", "feed")}


# ------------------------------------------------------------------ read models

def _latest_fies(db: Session, today: date) -> list[LivFies]:
    since = today - timedelta(days=cfg().get("fies", {}).get("window_days", 180))
    latest: dict[str, LivFies] = {}
    for r in db.query(LivFies).filter(LivFies.surveyed_on >= since, LivFies.surveyed_on <= today).order_by(LivFies.surveyed_on):
        latest[r.hh_id] = r
    return list(latest.values())


def fies_by_ward(db: Session, today: date, pii: bool) -> list[dict]:
    """Per ward: households scored, shares by band, severe share. Wards under min_households show no share."""
    minn = cfg().get("fies", {}).get("min_households", 10)
    labels = ward_labels(db)
    by = defaultdict(list)
    for r in _latest_fies(db, today):
        by[r.ward_id].append(r)
    out = []
    for w, rs in sorted(by.items(), key=lambda x: (x[0] is None, x[0] or 0)):
        n = len(rs)
        c = {b: sum(1 for r in rs if r.band == b) for b in ("secure", "mild", "moderate", "severe")}
        enough = n >= minn
        out.append({"ward_id": w, "ward": labels.get(w, "Ward not known"), "households": suppress(n, pii),
                    "severe": suppress(c["severe"], pii) if enough else None,
                    "moderate": suppress(c["moderate"], pii) if enough else None,
                    "severe_share": round(c["severe"] / n, 3) if enough else None,
                    "moderate_plus_share": round((c["severe"] + c["moderate"]) / n, 3) if enough else None,
                    "mean_raw": round(sum(r.raw_score for r in rs) / n, 2), "enough": enough})
    return out


def anganwadi_table(db: Session, pii: bool, month: str | None = None) -> list[dict]:
    """Each centre with its latest (or given) month of counts. Small counts hidden for roles without names."""
    labels = ward_labels(db)
    out = []
    for c in db.query(LivAnganwadi).filter_by(active=True).order_by(LivAnganwadi.code):
        q = db.query(LivGrowthMonth).filter_by(centre_code=c.code)
        g = q.filter_by(month=month).first() if month else q.order_by(LivGrowthMonth.month.desc()).first()
        row = {"centre_code": c.code, "name": c.name, "name_ml": c.name_ml, "ward_id": c.ward_id,
               "ward": labels.get(c.ward_id, "Ward not known"), "placeholder": c.placeholder, "month": g.month if g else None}
        for k in GROWTH_COUNTS:
            v = getattr(g, k) if g else None
            row[k] = suppress(v, pii) if k in ("underweight", "stunted", "wasted", "sam", "mam") else v
        row["weighed_pct"] = round(100 * g.weighed / g.children_enrolled) if g and g.children_enrolled else None
        row["sam_any"] = bool(g and g.sam > 0) if pii else None      # an exact "any" would reveal a hidden 1-4
        out.append(row)
    return out


def fishing_trend(db: Session, today: date, months: int = 12) -> list[dict]:
    """Fishing days at sea and days lost (weather, illness, ban) per month; weekly rows add by their start month."""
    since = (today.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    acc = defaultdict(lambda: {"days_at_sea": 0, "weather": 0, "illness": 0, "ban": 0, "catch_kg": 0.0, "households": set()})
    for r in db.query(LivFishing).filter(LivFishing.period_start >= since, LivFishing.period_start <= today):
        a = acc[r.period_start.strftime("%Y-%m")]
        a["days_at_sea"] += r.days_at_sea
        a["weather"] += r.days_lost_weather
        a["illness"] += r.days_lost_illness
        a["ban"] += r.days_lost_ban
        a["catch_kg"] += r.catch_kg or 0
        a["households"].add(r.hh_id)
    return [{"month": m, "days_at_sea": a["days_at_sea"], "lost_weather": a["weather"], "lost_illness": a["illness"],
             "lost_ban": a["ban"], "days_lost": a["weather"] + a["illness"] + a["ban"],
             "catch_kg": round(a["catch_kg"], 1), "households": len(a["households"])} for m, a in sorted(acc.items())]


def silver_summary(db: Session, pii: bool) -> dict:
    """Skills register counts. No names; ward counts of 1-4 hidden from roles without names."""
    old = cfg().get("silver", {}).get("older_age", 60)
    rows = db.query(LivSkill).all()
    older = [r for r in rows if r.age is not None and r.age >= old]
    by_ward = defaultdict(lambda: {"registered": 0, "older": 0, "willing_work": 0, "matched": 0})
    skills = defaultdict(int)
    for r in rows:
        b = by_ward[r.ward_id]
        b["registered"] += 1
        b["older"] += 1 if r in older else 0
        b["willing_work"] += 1 if r.willing_work or r.willing_volunteer else 0
        b["matched"] += 1 if r.matched_opportunity else 0
        for s in r.skills or []:
            skills[s] += 1
    labels = ward_labels(db)
    wards = [{"ward_id": w, "ward": labels.get(w, "Ward not known"), **{k: suppress(v, pii) for k, v in b.items()}}
             for w, b in sorted(by_ward.items(), key=lambda x: (x[0] is None, x[0] or 0))]
    return {"registered": suppress(len(rows), pii), "older_with_skills": suppress(len(older), pii),
            "willing": suppress(sum(1 for r in rows if r.willing_work or r.willing_volunteer), pii),
            "matched": suppress(sum(1 for r in rows if r.matched_opportunity), pii),
            "top_skills": [{"skill": s, "n": suppress(n, pii)} for s, n in sorted(skills.items(), key=lambda x: -x[1])[:8]],
            "wards": wards}


def collect_episodes(db: Session, today: date, days: int = 365) -> list[dict]:
    """Illness episodes from existing reports (read only) with cost and strata. Only where data exists."""
    cf, eq = cfg().get("economics", {}), cfg().get("equity", {})
    wage, bands = cf.get("daily_wage_rs", 0), [tuple(b) for b in eq.get("age_bands", [])] or DEFAULT_BANDS
    since = today - timedelta(days=days)
    reports = db.query(Report).filter(Report.reported_on >= since, Report.reported_on <= today,
                                      Report.condition.isnot(None)).all()
    hhs = {r.hh_id for r in reports if r.hh_id}
    profiles = {p.hh_id: p for p in db.query(LivHhProfile).filter(LivHhProfile.hh_id.in_(hhs or [""]))}
    fishing_hh = {x[0] for x in db.query(LivFishing.hh_id).filter(LivFishing.hh_id.in_(hhs or [""])).distinct()}
    extra = {c.instance_id: c for c in db.query(LivIllnessCost).filter(
        LivIllnessCost.instance_id.in_([r.instance_id for r in reports] or [""]))}
    wards = {h.hh_id: (h.current_ward_id or h.issued_ward_id) for h in
             db.query(Household).filter(Household.hh_id.in_(hhs or [""]))}
    out = []
    for r in reports:
        x, p = extra.get(r.instance_id), profiles.get(r.hh_id)
        med = x.medical_rs if x and x.medical_rs is not None else (r.cost_rs or 0)
        e = episode_cost(medical_rs=med, transport_rs=x.transport_rs if x else 0, work_days=r.work_days,
                         carer_days=r.carer_days, daily_wage_rs=wage, carer_counts=cf.get("carer_days_count_as_lost", True))
        fish = p.fishing_hh if p and p.fishing_hh is not None else (True if r.hh_id in fishing_hh or r.activity == "fishing" else None)
        out.append({**e, "ward_id": wards.get(r.hh_id), "month": r.reported_on.strftime("%Y-%m"), "fishing_hh": fish,
                    "ration_colour": p.ration_colour if p else None, "social_group": p.social_group if p else None,
                    "sex": r.sex, "age_band": age_band(r.age, bands)})
    return out


def economics(db: Session, today: date, pii: bool, days: int = 365) -> dict:
    labels = ward_labels(db)
    res = aggregate(collect_episodes(db, today, days), pii)
    for r in res["by_ward_month"]:
        r["ward"] = labels.get(r["ward_id"], "Ward not known")
    res["daily_wage_rs"] = cfg().get("economics", {}).get("daily_wage_rs")
    return res


def summary(db: Session, today: date, pii: bool, days: int = 365) -> dict:
    centres = anganwadi_table(db, pii)
    fies = fies_by_ward(db, today, pii)
    fish = fishing_trend(db, today)
    eco = economics(db, today, pii, days)
    sig = cfg().get("signals", {})
    high = [w for w in fies if w["severe_share"] is not None and w["severe_share"] >= sig.get("severe_share_watch", 0.10)]
    sam_centres = sum(1 for c in centres if (c["sam"] or 0) > 0 or c["sam"] is None and c["month"])
    ov = eco["overall"]
    head = (f"{len(high)} of {len(fies)} wards with FIES data have a high share of severe food insecurity; "
            f"{sam_centres} Anganwadi centres report severe acute malnutrition in their latest month; "
            f"{len(fish) and fish[-1]['days_lost'] or 0} fishing days were lost in the latest month.")
    head_ml = (f"FIES വിവരമുള്ള {len(fies)} വാർഡുകളിൽ {len(high)} എണ്ണത്തിൽ കടുത്ത ഭക്ഷ്യ അരക്ഷിതത്വം കൂടുതലാണ്; "
               f"{sam_centres} അങ്കണവാടികളിൽ കടുത്ത പോഷകാഹാരക്കുറവ് റിപ്പോർട്ട് ചെയ്തു.")
    return {"today": today.isoformat(), "headline": head, "headline_ml": head_ml, "placeholder": placeholder_flag(),
            "ban_active": in_ban_window(today),
            "cards": {"centres": len(centres), "centres_reporting": sum(1 for c in centres if c["month"]),
                      "sam_centres": sam_centres, "fies_wards": len(fies), "fies_wards_high": len(high),
                      "fishing_days_lost_latest": fish[-1]["days_lost"] if fish else None,
                      "episodes": ov["episodes"], "days_lost": ov["days_lost"], "cost_total_rs": ov["total_rs"]},
            "anganwadi": centres, "fies": fies, "fishing": fish, "economics": eco, "silver": silver_summary(db, pii)}


# ------------------------------------------------------------------ signals and jobs

def raise_signals(db: Session, today: date) -> int:
    sig, n = cfg().get("signals", {}), 0
    stale = sig.get("stale_month_limit", 2)
    first = today.replace(day=1)
    for c in db.query(LivAnganwadi).filter_by(active=True):
        g = db.query(LivGrowthMonth).filter_by(centre_code=c.code).order_by(LivGrowthMonth.month.desc()).first()
        if not g or g.sam <= 0:
            continue
        gm = date.fromisoformat(g.month + "-01")
        if (first.year - gm.year) * 12 + first.month - gm.month > stale:
            continue
        sev = "alert" if g.sam >= sig.get("sam_count_alert", 3) else "warning"
        raise_signal(db, source_module="H6", dedup_key=f"sam:{c.code}", pillar="human", kind="sam_children", severity=sev,
                     title_en=f"Severe acute malnutrition in {g.sam} child(ren) at {c.name} ({g.month})",
                     title_ml=f"{c.name_ml or c.name}: കടുത്ത പോഷകാഹാരക്കുറവ് ({g.month})", ward_id=c.ward_id,
                     lat=c.lat, lon=c.lon, ref_table="w2_liv_growth_month", ref_id=str(g.id),
                     detail={"centre": c.code, "month": g.month, "sam": g.sam, "mam": g.mam, "weighed": g.weighed})
        n += 1
    labels = ward_labels(db)
    for w in fies_by_ward(db, today, True):
        share = w["severe_share"]
        if w["ward_id"] is None or share is None or share < sig.get("severe_share_watch", 0.10):
            continue
        sev = ("alert" if share >= sig.get("severe_share_alert", 0.35) else
               "warning" if share >= sig.get("severe_share_warning", 0.20) else "watch")
        raise_signal(db, source_module="H6", dedup_key=f"fies:{w['ward_id']}", pillar="human", kind="food_insecurity",
                     severity=sev, ward_id=w["ward_id"],
                     title_en=f"Severe food insecurity in {round(share * 100)}% of surveyed households, {labels.get(w['ward_id'])}",
                     title_ml=f"കടുത്ത ഭക്ഷ്യ അരക്ഷിതത്വം {round(share * 100)}% കുടുംബങ്ങളിൽ ({labels.get(w['ward_id'])})",
                     detail={"households": w["households"], "severe_share": share, "scale": "FIES-8"})
        n += 1
    return n


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Idempotent: seed the registry, optional feed poll (disabled by default), raise signals."""
    today = today or date.today()
    seeded = seed_centres(db)
    polled = poll_feed(db)
    sigs = raise_signals(db, today)
    db.commit()
    return {"centres_seeded": seeded, "feed": polled, "signals": sigs}
