"""Threat ranking by transparent rules (Epidemic engine stage 1, Phase 1).

Every week, every ward x priority disease gets a score from four kinds of evidence, then a level:

  cases     verified cases of the disease in the past 4 weeks (each case adds points, up to a cap), more if the
            count is above the ward's own usual level (mean + 2 SD of earlier 4-week blocks), more if any case
            was severe (suspected cholera, admitted, died)
  water     latest result of each water source tested in the ward in the past 30 days: any unsafe source adds
            points, a high unsafe share adds more (water-borne diseases only)
  weather   rainfall / flooding in the past 14 days from the weather table (heavy-rain day, high tide, total)
  season    the disease's usual season in Kerala

Only VERIFIED cases count (spec principle). Weights and the level cut-offs live in the shared settings table
(keys epi.w.*); the DSO edits them and every change is logged. The output keeps the 2-3 factors that added
most, in plain words, so an officer can see why a ward is on watch or high.

A "unit" is a ward of the household-QR geography (key W<geo_ward.id>); records that predate wards
(legacy sticker households) fall back to their project site (key S:<site code>).
"""
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from . import config
from .epidemic_models import EpiLog, EpiRisk, EpiRun
from .models import (GeoLsgi, GeoWard, Household, IdspCase, LabResult, SampleLink,
                     Setting, Site, WaterSample, WaterSource, Weather)

# ------------------------------------------------------------------ priority diseases

DISEASES = {  # code: (English, Malayalam (machine-assisted), playbook key or None)
    "add": ("Acute diarrhoeal disease", "വയറിളക്ക രോഗം", "diarrhoea"),
    "cholera": ("Cholera", "കോളറ", "diarrhoea"),
    "hepatitis": ("Hepatitis A / E (jaundice)", "മഞ്ഞപ്പിത്തം (ഹെപ്പറ്റൈറ്റിസ് എ / ഇ)", "jaundice"),
    "typhoid": ("Typhoid", "ടൈഫോയ്ഡ്", "jaundice"),
    "lepto": ("Leptospirosis", "എലിപ്പനി", "leptospirosis"),
    "dengue": ("Dengue", "ഡെങ്കിപ്പനി", None),
}
DEFAULT_DISEASES = ["add", "cholera", "hepatitis", "typhoid", "lepto", "dengue"]
WATER_BORNE = {"add", "cholera", "hepatitis", "typhoid"}
RAIN_RELEVANCE = {"add": 1.0, "cholera": 1.0, "hepatitis": 0.5, "typhoid": 0.5, "lepto": 2.0, "dengue": 1.0}
SEASON = {  # months when the disease usually rises in coastal Kerala (pre-monsoon to north-east monsoon)
    "add": {4, 5, 6, 7, 8, 9}, "cholera": {4, 5, 6, 7, 8, 9}, "hepatitis": {6, 7, 8, 9, 10, 11, 12},
    "typhoid": {4, 5, 6, 7, 8, 9}, "lepto": {6, 7, 8, 9, 10, 11}, "dengue": {5, 6, 7, 8, 9, 10, 11},
}


def case_diseases(c: IdspCase) -> set:
    """Priority diseases a verified IDSP case counts towards (one case can count for a syndrome and a suspicion)."""
    out = set()
    p, s = c.p_diagnosis, c.suspect
    if c.syndrome in ("lws", "lws_blood") or p in ("shigellosis", "nts", "cholera"):
        out.add("add")
    if s == "cholera" or p == "cholera":
        out.add("cholera")
    if c.syndrome == "jaundice" or p in ("hav", "hev") or s == "hepatitis":
        out.add("hepatitis")
    if s == "typhoid" or p == "typhoid":
        out.add("typhoid")
    if s == "lepto" or p == "lepto":
        out.add("lepto")
    if p == "dengue" or (s == "dengue" and p is None):
        out.add("dengue")
    return out


# ------------------------------------------------------------------ settings (shared settings table)

WEIGHTS = [  # key, default, label
    ("case_each", 1.0, "Points per verified case in the past 4 weeks"),
    ("case_cap", 5, "Most cases counted"),
    ("above_baseline", 2.0, "Cases above the ward's usual level"),
    ("baseline_sd", 2.0, "Usual level = mean + this many SD"),
    ("severe", 2.0, "Any severe case (suspected cholera, admitted, died)"),
    ("water_any_unsafe", 1.0, "At least one unsafe water source (latest result)"),
    ("water_high_share", 1.0, "Unsafe share of tested sources at or above the next value"),
    ("water_share_cut", 0.35, "Unsafe share counted as high"),
    ("rain_heavy", 1.5, "Heavy rain day or flooding tide in the past 14 days"),
    ("rain_moderate", 0.5, "50 mm or more of rain in the past 14 days"),
    ("season", 0.5, "Usual season for the disease"),
    ("watch_at", 2.5, "Score for WATCH"),
    ("high_at", 5.0, "Score for HIGH"),
]
W_DEFAULT = {k: v for k, v, _ in WEIGHTS}
SMALL = 5           # counts 1-4 are never shown to roles without names (same rule as the public water page)


def weights(db: Session) -> dict:
    out = dict(W_DEFAULT)
    for row in db.query(Setting).filter(Setting.key.like("epi.w.%")):
        k = row.key[6:]
        if k in out and row.value not in (None, ""):
            try:
                out[k] = float(row.value)
            except ValueError:
                pass
    return out


def set_weights(db: Session, values: dict, username: str, role: str) -> dict:
    old = weights(db)
    diff = {}
    for k, v in values.items():
        if k not in W_DEFAULT:
            raise KeyError(k)
        v = float(v)
        if v < 0 or v > 100:
            raise ValueError(f"{k} must be between 0 and 100.")
        if old[k] != v:
            diff[k] = {"from": old[k], "to": v}
        db.merge(Setting(key=f"epi.w.{k}", value=str(v)))
    new = {**old, **{k: float(v) for k, v in values.items()}}
    if new["watch_at"] >= new["high_at"]:
        db.rollback()
        raise ValueError("The WATCH score must be below the HIGH score.")
    db.add(EpiLog(username=username, role=role, entity="setting", action="weights_changed", detail=diff))
    db.commit()
    return diff


def diseases(db: Session) -> dict:
    row = db.get(Setting, "epi.diseases")
    codes = [c for c in (row.value.split() if row and row.value else DEFAULT_DISEASES) if c in DISEASES]
    st = db.get(Setting, "epi.diseases_approved")
    return {"codes": codes, "approved": st.value if st and st.value else None,
            "all": [{"code": k, "en": v[0], "ml": v[1], "playbook": v[2]} for k, v in DISEASES.items()]}


def set_diseases(db: Session, codes: list, username: str, role: str):
    bad = [c for c in codes if c not in DISEASES]
    if bad or not codes:
        raise ValueError("Unknown disease code(s): " + " ".join(bad) if bad else "Choose at least one disease.")
    old = diseases(db)["codes"]
    db.merge(Setting(key="epi.diseases", value=" ".join(codes)))
    db.merge(Setting(key="epi.diseases_approved", value=f"{username} {date.today().isoformat()}"))
    db.add(EpiLog(username=username, role=role, entity="setting", action="diseases_approved",
                  detail={"from": old, "to": codes}))
    db.commit()


# ------------------------------------------------------------------ units (ward, or legacy site)

def unit_for_household(hh: Household | None, site_hint: str | None = None):
    """(unit_key, ward_id, site_code)."""
    if hh is not None:
        wid = hh.current_ward_id or hh.issued_ward_id
        if wid:
            return f"W{wid}", wid, hh.site_code
        if hh.site_code:
            return f"S:{hh.site_code}", None, hh.site_code
    if site_hint:
        if site_hint.startswith("W") and site_hint[1:].isdigit():      # public reports without a project site
            return site_hint, int(site_hint[1:]), None
        return f"S:{site_hint}", None, site_hint
    return None, None, None


class Units:
    """Resolves households, cases and samples to units, with labels and ward -> site lookups."""

    def __init__(self, db: Session):
        self.db = db
        self._hh = {}
        self._ward = {}

    def household(self, hh_id):
        if not hh_id:
            return None
        if hh_id not in self._hh:
            self._hh[hh_id] = self.db.get(Household, hh_id)
        return self._hh[hh_id]

    def prime(self, hh_ids):
        need = [h for h in set(hh_ids) if h and h not in self._hh]
        for i in range(0, len(need), 500):
            for h in self.db.query(Household).filter(Household.hh_id.in_(need[i:i + 500])):
                self._hh[h.hh_id] = h
        for h in need:
            self._hh.setdefault(h, None)

    def ward(self, wid):
        if wid not in self._ward:
            self._ward[wid] = self.db.get(GeoWard, wid) if wid else None
        return self._ward[wid]

    def of_household(self, hh_id, site_hint=None):
        key, wid, site = unit_for_household(self.household(hh_id), site_hint)
        if wid and not site:
            w = self.ward(wid)
            site = w.site_code if w else None
        return key, wid, site

    def of_case(self, c: IdspCase):
        return self.of_household(c.hh_id, c.site_code)

    def label(self, key: str) -> str:
        return unit_label(self.db, key)


def unit_label(db: Session, key: str) -> str:
    if not key:
        return "-"
    if key.startswith("W") and key[1:].isdigit():
        w = db.get(GeoWard, int(key[1:]))
        if not w:
            return f"Ward {key[1:]}"
        lsgi = db.get(GeoLsgi, w.lsgi_id)
        name = f" {w.name_en}" if w.name_en and not w.name_en.lower().startswith("ward") else ""
        return f"{lsgi.name_en if lsgi else ''} ward {int(w.ward_no) if w.ward_no.isdigit() else w.ward_no}{name}".strip()
    code = key[2:] if key.startswith("S:") else key
    s = db.get(Site, code)
    return s.label if s else code


def unit_site(db: Session, key: str) -> str | None:
    if key and key.startswith("S:"):
        return key[2:]
    if key and key.startswith("W") and key[1:].isdigit():
        w = db.get(GeoWard, int(key[1:]))
        return w.site_code if w else None
    return None


# ------------------------------------------------------------------ who sees which units

def asha_wards(db: Session, username: str):
    """Ward ids from the onboarding module's asha_ward table, when it exists; None when it does not
    or has no row for this user (callers then fall back to Principal.sites). Detected at run time."""
    try:
        insp = inspect(db.get_bind())
        if "asha_ward" not in insp.get_table_names():
            return None
        cols = {c["name"] for c in insp.get_columns("asha_ward")}
    except Exception:
        return None
    ucol = next((c for c in ("username", "user", "asha_username", "user_name", "asha_user", "login") if c in cols), None)
    wcol = "ward_id" if "ward_id" in cols else None
    if not ucol or not wcol:
        return None
    where = f'"{ucol}" = :u'
    if "active" in cols:
        where += " AND (active IS NULL OR active = :t)"
    for end in ("to_date", "until", "ended_on", "end_date"):
        if end in cols:
            where += f' AND ("{end}" IS NULL OR "{end}" >= :today)'
            break
    try:
        rows = db.execute(text(f'SELECT "{wcol}" FROM asha_ward WHERE {where}'),
                          {"u": username, "t": True, "today": date.today()}).fetchall()
    except Exception:
        db.rollback()
        return None
    wards = {int(r[0]) for r in rows if r[0] is not None}
    return wards or None


class Scope:
    """Which units a signed-in person may see."""

    def __init__(self, db: Session, p):
        self.p = p
        self.wards = asha_wards(db, p.username) if p.role == "asha" else None

    def sees(self, unit_key: str | None, site_code: str | None, ward_id: int | None = None) -> bool:
        if self.wards is not None:
            if ward_id is not None:
                return ward_id in self.wards
            # legacy (site-level) records: fall back to the account's sites
        if self.p.sites is None:
            return True
        if site_code and site_code in self.p.sites:
            return True
        return bool(unit_key and unit_key in self.p.sites)


# ------------------------------------------------------------------ evidence

def _unsafe(labs: dict):
    r = labs.get("nio_lab") or labs.get("aquadip")
    if r is None or (r.positive is None and r.ecoli_cfu is None):
        return None
    return bool(r.positive) or (r.ecoli_cfu or 0) > 0


def water_by_unit(db: Session, units: Units, today: date, days: int = 30) -> dict:
    """unit -> {"sources": {source_key: {"unsafe", "on", "label", "source_id"}}}; latest tested result per source."""
    since = today - timedelta(days=days)
    samples = (db.query(WaterSample).filter(WaterSample.collected_on >= since, WaterSample.collected_on <= today).all())
    labs = defaultdict(dict)
    sids = [s.sample_id for s in samples]
    for i in range(0, len(sids), 500):
        for r in db.query(LabResult).filter(LabResult.sample_id.in_(sids[i:i + 500])):
            labs[r.sample_id][r.method] = r
    link_hh = {}
    for i in range(0, len(sids), 500):
        for link in db.query(SampleLink).filter(SampleLink.sample_id.in_(sids[i:i + 500]), SampleLink.hh_id.isnot(None)):
            link_hh.setdefault(link.sample_id, link.hh_id)
    src_ids = list({s.source_id for s in samples if s.source_id})
    srcs = {w.source_id: w for w in db.query(WaterSource).filter(WaterSource.source_id.in_(src_ids or [""]))}
    units.prime([s.hh_id or link_hh.get(s.sample_id) for s in samples])
    out = defaultdict(lambda: {"sources": {}})
    for s in samples:
        unsafe = _unsafe(labs[s.sample_id])
        if unsafe is None:
            continue
        hh = s.hh_id or link_hh.get(s.sample_id)
        key, wid, site = units.of_household(hh, s.site_code) if (hh or s.site_code) else (None, None, None)
        if key is None and s.source_id and s.source_id in srcs and srcs[s.source_id].ward_id:
            key = f"W{srcs[s.source_id].ward_id}"
        if key is None:
            continue
        if s.source_id:
            skey, label = s.source_id, (srcs[s.source_id].label if s.source_id in srcs else None) or s.source_id
        elif s.point_type == "public" or (s.source or "").startswith("shared"):
            skey, label = f"pub:{s.source or 'source'}:{round(s.lat or 0, 3)}:{round(s.lon or 0, 3)}", \
                f"{(s.source or 'shared source').replace('_', ' ')} (sample {s.sample_id})"
        else:
            skey, label = f"hh:{hh or s.sample_id}:{s.source or ''}", f"{(s.source or 'source').replace('_', ' ')} at {hh or '-'}"
        cur = out[key]["sources"].get(skey)
        on = s.collected_on or since
        if cur is None or on >= cur["on"]:
            out[key]["sources"][skey] = {"unsafe": unsafe, "on": on, "label": label, "source_id": s.source_id,
                                         "sample_id": s.sample_id, "hh_id": hh, "lat": s.lat, "lon": s.lon}
    return out


def weather_14d(db: Session, today: date) -> dict:
    rows = db.query(Weather).filter(Weather.day >= today - timedelta(days=13), Weather.day <= today).all()
    rain = sum(w.rain_mm or 0 for w in rows)
    heavy = [w.day for w in rows if (w.rain_mm or 0) >= config.RAIN_ALERT_MM]
    tide = [w.day for w in rows if (w.tide_max_m or 0) >= config.TIDE_ALERT_M]
    return {"days": len(rows), "rain_mm": round(rain, 1), "heavy_days": len(heavy), "high_tide_days": len(tide),
            "max_day_mm": max((w.rain_mm or 0 for w in rows), default=0)}


# ------------------------------------------------------------------ scoring

def _fmt(x):
    return f"{x:.1f}".rstrip("0").rstrip(".")


def score_unit(disease: str, n4: int, hist: list, severe: int, water: dict | None, wx: dict, month: int,
               w: dict) -> tuple:
    """(score, level, factors, counts). Pure function: easy to test and to explain."""
    factors = []
    counts = {"cases_4w": n4, "severe_4w": severe}
    if n4:
        n = min(n4, int(w["case_cap"]))
        factors.append({"code": "cases", "points": round(w["case_each"] * n, 2), "n": n4,
                        "text": f"{n4} verified case{'s' if n4 != 1 else ''} in the past 4 weeks",
                        "text_safe": "Verified cases in the past four weeks"})
    usual = None
    if len(hist) >= 3:
        mean, sd = statistics.mean(hist), statistics.pstdev(hist)
        usual = mean + w["baseline_sd"] * sd
        counts.update(baseline_mean=round(mean, 2), baseline_sd=round(sd, 2), baseline_blocks=len(hist))
        above = n4 >= 2 and n4 > usual
        why = f"above this ward's usual level (about {_fmt(mean)} per 4 weeks)"
    else:
        counts.update(baseline_blocks=len(hist))
        above = n4 >= 3
        why = "with too little history for a usual level, 3 or more cases count as a rise"
    if above:
        factors.append({"code": "baseline", "points": w["above_baseline"], "n": n4,
                        "text": f"Cases {why}", "text_safe": "Cases above this ward's usual level"})
    if severe:
        factors.append({"code": "severe", "points": w["severe"], "n": severe,
                        "text": f"{severe} severe case{'s' if severe != 1 else ''} (suspected cholera, admission or death)",
                        "text_safe": "A severe case (suspected cholera, admission or death)"})
    if disease in WATER_BORNE and water and water["sources"]:
        src = water["sources"].values()
        tested, unsafe = len(src), sum(1 for x in src if x["unsafe"])
        counts.update(sources_tested=tested, sources_unsafe=unsafe)
        if unsafe:
            factors.append({"code": "water", "points": w["water_any_unsafe"], "n": unsafe,
                            "text": f"Latest test unsafe at {unsafe} of {tested} water source{'s' if tested != 1 else ''}",
                            "text_safe": "Unsafe drinking-water results in the ward"})
            if tested >= 2 and unsafe / tested >= w["water_share_cut"]:
                factors.append({"code": "water_share", "points": w["water_high_share"], "n": unsafe,
                                "text": f"{round(100 * unsafe / tested)}% of tested sources unsafe",
                                "text_safe": "A high share of water sources unsafe"})
    rel = RAIN_RELEVANCE.get(disease, 1.0)
    counts.update(rain_14d_mm=wx["rain_mm"], heavy_rain_days=wx["heavy_days"], high_tide_days=wx["high_tide_days"])
    if wx["heavy_days"] or wx["high_tide_days"]:
        bits = []
        if wx["heavy_days"]:
            bits.append(f"{wx['heavy_days']} heavy-rain day{'s' if wx['heavy_days'] != 1 else ''}")
        if wx["high_tide_days"]:
            bits.append(f"{wx['high_tide_days']} flooding-tide day{'s' if wx['high_tide_days'] != 1 else ''}")
        t = " and ".join(bits) + " in the past 14 days"
        factors.append({"code": "rain", "points": round(w["rain_heavy"] * rel, 2), "n": None,
                        "text": t[0].upper() + t[1:], "text_safe": "Heavy rain or flooding in the past two weeks"})
    elif wx["rain_mm"] >= 50:
        factors.append({"code": "rain", "points": round(w["rain_moderate"] * rel, 2), "n": None,
                        "text": f"{_fmt(wx['rain_mm'])} mm of rain in the past 14 days",
                        "text_safe": "Steady rain in the past two weeks"})
    if month in SEASON.get(disease, set()):
        factors.append({"code": "season", "points": w["season"], "n": None,
                        "text": "Usual season for this disease", "text_safe": "Usual season for this disease"})
    factors = [f for f in factors if f["points"] > 0]
    score = round(sum(f["points"] for f in factors), 2)
    level = "high" if score >= w["high_at"] else "watch" if score >= w["watch_at"] else "low"
    factors.sort(key=lambda f: -f["points"])
    return score, level, factors, counts


def run_ranking(db: Session, today: date | None = None, by: str | None = None, trigger: str = "scheduled") -> dict:
    """Score every unit x priority disease for the week containing `today`. Re-running the same week replaces it."""
    from . import idsp
    today = today or date.today()
    ws = idsp.week_start(today)
    w = weights(db)
    dis = diseases(db)["codes"]
    units = Units(db)
    horizon = today - timedelta(days=28 * 13)
    cases = (db.query(IdspCase).filter(IdspCase.status == "verified", IdspCase.first_reported >= horizon,
                                       IdspCase.first_reported <= today).all())
    units.prime([c.hh_id for c in cases])
    first_any = db.query(IdspCase.first_reported).filter(IdspCase.status == "verified",
                                                         IdspCase.first_reported.isnot(None)) \
        .order_by(IdspCase.first_reported).first()
    data_start = first_any[0] if first_any else today
    # unit universe: units of active households, of cases and of water results
    unit_keys = {}
    for h in db.query(Household).filter((Household.status.is_(None)) | (Household.status.in_(("issued", "active")))):
        units._hh.setdefault(h.hh_id, h)
        key, wid, site = units.of_household(h.hh_id)
        if key:
            unit_keys[key] = (wid, site)
    per = defaultdict(lambda: defaultdict(list))     # unit -> disease -> [cases]
    for c in cases:
        key, wid, site = units.of_case(c)
        if not key:
            continue
        unit_keys.setdefault(key, (wid, site))
        for d in case_diseases(c):
            per[key][d].append(c)
    water = water_by_unit(db, units, today)
    for key in water:
        unit_keys.setdefault(key, (int(key[1:]) if key.startswith("W") else None, unit_site(db, key)))
    # skip test sites
    test_sites = {s.code for s in db.query(Site).filter(Site.site_type.in_(config.TEST_SITE_TYPES))}
    wx = weather_14d(db, today)
    prev = {(r.unit_key, r.disease): r.level for r in db.query(EpiRisk).filter(EpiRisk.week_start == ws - timedelta(days=7))}
    run = EpiRun(by=by, trigger=trigger, week_start=ws, as_of=today, weights=w)
    db.add(run)
    db.flush()
    existing = {(r.unit_key, r.disease): r for r in db.query(EpiRisk).filter(EpiRisk.week_start == ws)}
    levels = Counter()
    turned_high = []
    for key, (wid, site) in sorted(unit_keys.items()):
        if site in test_sites:
            continue
        for d in dis:
            cs = per[key][d]

            def block(k):
                end = today - timedelta(days=28 * k)
                start = end - timedelta(days=27)
                return start, end
            s0, e0 = block(0)
            n4 = sum(1 for c in cs if s0 <= c.first_reported <= e0)
            severe = sum(1 for c in cs if s0 <= c.first_reported <= e0 and
                         (c.suspect == "cholera" or c.p_diagnosis == "cholera" or c.admitted or c.died))
            hist = []
            for k in range(1, 13):
                s, e = block(k)
                if s < data_start:
                    break
                hist.append(sum(1 for c in cs if s <= c.first_reported <= e))
            score, level, factors, counts = score_unit(d, n4, hist, severe, water.get(key), wx, today.month, w)
            counts["case_ids"] = sorted(c.id for c in cs if s0 <= c.first_reported <= e0)
            row = existing.get((key, d)) or EpiRisk(week_start=ws, unit_key=key, disease=d)
            row.run_id, row.ward_id, row.site_code = run.id, wid, site
            row.score, row.level, row.factors, row.counts = score, level, factors, counts
            row.prev_level, row.computed_at = prev.get((key, d)), datetime.utcnow()
            db.add(row)
            levels[level] += 1
            if level == "high":
                turned_high.append(row)
    run.units = len(unit_keys)
    run.summary = dict(levels)
    db.add(EpiLog(username=by, role=None, entity="run", entity_id=run.id, action=f"ranking_{trigger}",
                  detail={"week_start": ws.isoformat(), "levels": dict(levels)}))
    db.commit()
    return {"run_id": run.id, "week_start": ws.isoformat(), "units": len(unit_keys), "levels": dict(levels),
            "high": [r.id for r in turned_high]}


# ------------------------------------------------------------------ reading (with suppression)

ADVICE = {  # disease -> (English, Malayalam machine-assisted)
    "add": ("Drink boiled or chlorinated water. Wash hands with soap. Start ORS early for diarrhoea; go to the health "
            "centre if there is blood in the stool, repeated vomiting or drowsiness.",
            "തിളപ്പിച്ചതോ ക്ലോറിനേറ്റ് ചെയ്തതോ ആയ വെള്ളം മാത്രം കുടിക്കുക. സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുക. വയറിളക്കം തുടങ്ങിയാൽ "
            "ഉടൻ ORS കൊടുക്കുക; മലത്തിൽ രക്തം, ആവർത്തിച്ചുള്ള ഛർദ്ദി, മയക്കം എന്നിവ ഉണ്ടെങ്കിൽ ആരോഗ്യ കേന്ദ്രത്തിൽ പോകുക."),
    "cholera": ("Drink only boiled or chlorinated water and eat freshly cooked food. Start ORS at once for watery "
                "diarrhoea and go to the health centre.",
                "തിളപ്പിച്ചതോ ക്ലോറിനേറ്റ് ചെയ്തതോ ആയ വെള്ളം മാത്രം കുടിക്കുക, ചൂടോടെ പാകം ചെയ്ത ഭക്ഷണം കഴിക്കുക. "
                "വെള്ളം പോലെ വയറിളകിയാൽ ഉടൻ ORS കൊടുത്ത് ആരോഗ്യ കേന്ദ്രത്തിൽ പോകുക."),
    "hepatitis": ("Drink boiled water; avoid cut fruit and drinks from roadside stalls. Anyone with yellow eyes or "
                  "dark urine should see the health centre; do not take herbal or over-the-counter remedies without advice.",
                  "തിളപ്പിച്ച വെള്ളം മാത്രം കുടിക്കുക; വഴിയോര കടകളിലെ മുറിച്ച പഴങ്ങളും പാനീയങ്ങളും ഒഴിവാക്കുക. കണ്ണിൽ മഞ്ഞനിറമോ "
                  "ഇരുണ്ട മൂത്രമോ ഉണ്ടെങ്കിൽ ആരോഗ്യ കേന്ദ്രത്തിൽ കാണിക്കുക; ഉപദേശമില്ലാതെ മരുന്നുകൾ കഴിക്കരുത്."),
    "typhoid": ("Drink boiled water and eat hot, freshly cooked food. Fever for more than 3 days needs a check at the "
                "health centre.",
                "തിളപ്പിച്ച വെള്ളം കുടിക്കുക, ചൂടോടെ പാകം ചെയ്ത ഭക്ഷണം കഴിക്കുക. 3 ദിവസത്തിലധികം പനിയുണ്ടെങ്കിൽ ആരോഗ്യ "
                "കേന്ദ്രത്തിൽ പരിശോധിക്കുക."),
    "lepto": ("Avoid wading in floodwater or drains; wear boots and gloves for field, drain or fishing work. Fever "
              "after contact with floodwater needs the health centre the same day.",
              "വെള്ളക്കെട്ടിലും ഓടകളിലും ഇറങ്ങുന്നത് ഒഴിവാക്കുക; പാടത്തും ഓടയിലും മത്സ്യബന്ധനത്തിലും ജോലി ചെയ്യുമ്പോൾ ബൂട്ടും "
              "കയ്യുറയും ധരിക്കുക. വെള്ളക്കെട്ടുമായി സമ്പർക്കത്തിന് ശേഷം പനി വന്നാൽ അന്നുതന്നെ ആരോഗ്യ കേന്ദ്രത്തിൽ പോകുക."),
    "dengue": ("Empty standing water around the house every week (pots, tyres, coconut shells). Use mosquito nets. "
               "Fever with body pain needs a check; avoid painkillers other than paracetamol.",
               "ആഴ്ചതോറും വീടിനു ചുറ്റും കെട്ടിക്കിടക്കുന്ന വെള്ളം ഒഴിവാക്കുക (ചട്ടി, ടയർ, ചിരട്ട). കൊതുകുവല ഉപയോഗിക്കുക. "
               "ശരീരവേദനയോടെയുള്ള പനിക്ക് പരിശോധന വേണം; പാരസെറ്റമോൾ അല്ലാതെ വേദനസംഹാരികൾ ഒഴിവാക്കുക."),
}
LEVEL_ML = {"low": "കുറവ്", "watch": "ശ്രദ്ധിക്കുക", "high": "ഉയർന്നത്"}


def show_counts(role: str) -> str:
    """exact (roles with names), suppressed (no names: counts 1-4 hidden), none (ward member / public)."""
    from .security import PII_ROLES
    if role in ("ward", "public"):
        return "none"
    return "exact" if role in PII_ROLES else "suppressed"


def risk_view(db: Session, r: EpiRisk, role: str, label: str | None = None) -> dict:
    mode = show_counts(role)
    en, ml, pb = DISEASES.get(r.disease, (r.disease, None, None))
    adv = ADVICE.get(r.disease, ("", ""))
    out = {"id": r.id, "unit": r.unit_key, "unit_label": label or unit_label(db, r.unit_key), "disease": r.disease,
           "disease_en": en, "disease_ml": ml, "level": r.level, "level_ml": LEVEL_ML.get(r.level),
           "prev_level": r.prev_level, "week_start": r.week_start.isoformat(),
           "advice_en": adv[0] if r.level != "low" else "Keep drinking safe water and washing hands with soap.",
           "advice_ml": adv[1] if r.level != "low" else "സുരക്ഷിതമായ വെള്ളം കുടിക്കുകയും സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുകയും ചെയ്യുക."}
    if mode == "none":
        return out
    top = r.factors[:3]
    reasons = []
    for f in top:
        small = f.get("n") is not None and 0 < f["n"] < SMALL
        reasons.append(f["text_safe"] if (mode == "suppressed" and small) else f["text"])
    out.update(score=r.score, reasons=reasons, playbook=pb)
    c = dict(r.counts or {})
    c.pop("case_ids", None)
    if mode == "suppressed":
        for k in ("cases_4w", "severe_4w", "sources_unsafe", "sources_tested"):
            if k in c and isinstance(c[k], int) and 0 < c[k] < SMALL:
                c[k] = "<5"
    out["counts"] = c
    return out


def latest_week(db: Session):
    row = db.query(EpiRisk.week_start).order_by(EpiRisk.week_start.desc()).first()
    return row[0] if row else None
