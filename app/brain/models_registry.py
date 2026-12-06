"""Predictive models registry. A model declares its input codes, training window, output codes, version and metrics,
and a run(db, as_of) that returns observation rows; outputs are written back into the brain as module "models".

All outputs are EXPERIMENTAL and visible only to DSO, scientists, medical officers (and admin). Two transparent
baselines are implemented:

  wb_expected  ward x week expected count of water-borne illness episodes: Poisson GLM (numpy IRLS) with a seasonal
               (annual sine/cosine) term, last week's rainfall and ward effects; 95 % prediction interval from a
               Poisson (or negative binomial when over-dispersed) distribution around the expected count.
  hh_risk      household risk score: additive points for unsafe water, saline water, sanitation, flooding,
               vulnerable members and recent water-borne illness. No fitting: every point is visible.

To add a model: write a function run(db, as_of) -> (rows, metrics, params) and call register(ModelDef(...)) below
(or in a new file imported here). The epidemic engine can read the outputs with the query engine or directly from
brain_observation (module "models").
"""
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable

import numpy as np
from sqlalchemy.orm import Session

from . import engine, registry
from .tables import BrainEntityLink, BrainModel, BrainObservation, audit

MODULE_NAME = "models"
W = ("ward", "region")          # region = a legacy project site (no wards yet)
H = ("household",)


@dataclass
class ModelDef:
    key: str
    version: str
    label_en: str
    inputs: list
    outputs: list                       # list[ObsDef]
    training_window: str
    run: Callable
    description: str = ""
    params: dict = field(default_factory=dict)


MODELS: dict[str, ModelDef] = {}


def register(m: ModelDef) -> ModelDef:
    for d in m.outputs:
        d.experimental, d.roles, d.module = True, registry.MODEL_VIEW, MODULE_NAME
    MODELS[m.key] = m
    return m


def output_defs() -> list:
    return [d for m in MODELS.values() for d in m.outputs]


def module_row():
    return (MODULE_NAME, "Predictive models (experimental)", "പ്രവചന മാതൃകകൾ (പരീക്ഷണാത്മകം)", "models",
            ["ward", "household"], [d.code for d in output_defs()], "1")


def run_model(db: Session, key: str, as_of: date | None = None, actor: str = "job", via: str = "job") -> dict:
    m = MODELS.get(key)
    if not m:
        raise KeyError(key)
    as_of = as_of or date.today()
    registry.sync(db)
    rows, metrics, params = m.run(db, as_of)
    defs = {d.code: d for d in m.outputs}
    res = engine.write_rows(db, MODULE_NAME, rows, defs, prune_prefix=f"model:{key}:")
    row = db.query(BrainModel).filter_by(key=key, version=m.version).first() or \
        BrainModel(key=key, version=m.version, label_en=m.label_en)
    row.label_en, row.inputs, row.outputs = m.label_en, m.inputs, [d.code for d in m.outputs]
    row.training_window, row.status, row.metrics, row.params = m.training_window[:200], "experimental", metrics, params
    row.last_run, row.rows_written = datetime.utcnow(), len(rows)
    db.merge(row) if row.id else db.add(row)
    audit(db, actor, "model_run", f"{key}@{m.version}", {"as_of": as_of.isoformat(), "rows": len(rows),
                                                        **{k: v for k, v in res.items() if k != "skipped"}}, via=via)
    db.commit()
    return {"model": key, "version": m.version, "rows": len(rows), "metrics": metrics, **res}


def run_all(db: Session, as_of: date | None = None, actor: str = "job", via: str = "job") -> dict:
    out = {}
    for key in MODELS:
        try:
            out[key] = run_model(db, key, as_of, actor, via)
        except Exception as exc:
            db.rollback()
            out[key] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    return out


# ------------------------------------------------------------------ shared readers (system job: no role filter)

def _obs(db, codes, since=None, until=None):
    q = db.query(BrainObservation.entity_type, BrainObservation.entity_id, BrainObservation.ward_id,
                 BrainObservation.observed_at, BrainObservation.code, BrainObservation.value_num,
                 BrainObservation.value_text, BrainObservation.value_bool).filter(BrainObservation.code.in_(codes))
    if since:
        q = q.filter(BrainObservation.observed_at >= engine.to_dt(since))
    if until:
        q = q.filter(BrainObservation.observed_at < engine.to_dt(until + timedelta(days=1)))
    return q.all()


def _obs_units(db, codes, since, until):
    q = db.query(BrainObservation.entity_type, BrainObservation.entity_id, BrainObservation.ward_id,
                 BrainObservation.site_code, BrainObservation.observed_at, BrainObservation.code,
                 BrainObservation.value_bool).filter(BrainObservation.code.in_(codes),
                                                     BrainObservation.observed_at >= engine.to_dt(since),
                                                     BrainObservation.observed_at < engine.to_dt(until + timedelta(days=1)))
    return q.all()


def _person_household(db) -> dict:
    out = {}
    for a, b in db.query(BrainEntityLink.a_id, BrainEntityLink.b_id).filter(
            BrainEntityLink.a_type == "person", BrainEntityLink.b_type == "household"):
        out.setdefault(a, b)
    return out


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


# ------------------------------------------------------------------ Poisson GLM (IRLS) and intervals

def fit_poisson(X: np.ndarray, y: np.ndarray, ridge: float = 1e-3, iters: int = 50):
    """Poisson regression with log link by iteratively reweighted least squares (small ridge for stability).
    Returns (beta, mu, converged)."""
    n, p = X.shape
    beta = np.zeros(p)
    beta[0] = math.log(max(y.mean(), 1e-3))
    pen = ridge * np.eye(p)
    pen[0, 0] = 0.0
    converged = False
    for _ in range(iters):
        eta = np.clip(X @ beta, -20, 20)
        mu = np.exp(eta)
        z = eta + (y - mu) / mu
        XtW = X.T * mu
        new = np.linalg.solve(XtW @ X + pen, XtW @ z)
        if np.max(np.abs(new - beta)) < 1e-7:
            beta, converged = new, True
            break
        beta = new
    mu = np.exp(np.clip(X @ beta, -20, 20))
    return beta, mu, converged


def count_quantile(q: float, mu: float, phi: float = 1.0) -> int:
    """q-quantile of a Poisson(mu), or of a negative binomial with variance phi*mu when phi > 1."""
    if mu <= 0:
        return 0
    if phi <= 1.0001:
        pmf = math.exp(-mu)
        cdf, k = pmf, 0
        while cdf < q and k < 10000:
            k += 1
            pmf *= mu / k
            cdf += pmf
        return k
    r = mu / (phi - 1.0)
    p = r / (r + mu)
    pmf = math.exp(r * math.log(p))
    cdf, k = pmf, 0
    while cdf < q and k < 100000:
        pmf *= (k + r) / (k + 1) * (1 - p)
        k += 1
        cdf += pmf
    return k


# ------------------------------------------------------------------ model 1: ward x week water-borne illness

WB_CODES = ("illness.water_borne", "idsp.water_borne_case")
WB_WEEKS = 104
WB_PREDICT_BACK = 12


def run_wb_expected(db: Session, as_of: date):
    this_week = _monday(as_of)
    last_full = this_week - timedelta(days=7)
    start = last_full - timedelta(weeks=WB_WEEKS - 1)
    # episodes: one per entity per ward-week (a person reported by the community and verified by IDSP counts once)
    # units: a ward (geo_ward id) or, for legacy site-based records without a ward, the project site ("S:<code>")
    episodes = defaultdict(set)
    for et, eid, wid, site, at, code, vb in _obs_units(db, WB_CODES, start, last_full + timedelta(days=6)):
        unit = wid if wid is not None else (f"S:{site}" if site else None)
        if vb is True and unit is not None and at is not None:
            episodes[(unit, _monday(at.date()))].add((et, eid))
    counts = {k: len(v) for k, v in episodes.items()}
    wards = {int(eid) for et, eid, wid, at, code, vn, vt, vb in _obs(db, ["ward.active"]) if vb} | {w for w, _ in counts}
    wards = sorted(wards, key=str)
    rain = defaultdict(float)
    have_rain = False
    for et, eid, wid, at, code, vn, vt, vb in _obs(db, ["weather.rain_mm"], start - timedelta(days=7),
                                                   this_week + timedelta(days=6)):
        if vn is not None and at is not None:
            rain[_monday(at.date())] += vn
            have_rain = True
    if counts:
        first = min(w for _, w in counts)
        start = max(start, first - timedelta(weeks=8))
    weeks = []
    w = start
    while w <= last_full:
        weeks.append(w)
        w += timedelta(days=7)
    mean_rain = (sum(rain.get(w, 0.0) for w in weeks) / len(weeks)) if weeks and have_rain else 0.0

    def features(ward_idx, wk):
        woy = wk.isocalendar()[1]
        ang = 2 * math.pi * woy / 52.18
        f = [1.0, math.sin(ang), math.cos(ang)]
        if have_rain:
            f.append(rain.get(wk - timedelta(days=7), mean_rain) / 100.0)
        if len(wards) > 1:
            f += [1.0 if ward_idx == j else 0.0 for j in range(1, len(wards))]
        return f

    names = ["intercept", "season_sin", "season_cos"] + (["rain_prev_week_100mm"] if have_rain else []) + \
        [f"unit_{w}" for w in wards[1:]]
    X, y, keys = [], [], []
    for i, wid in enumerate(wards):
        for wk in weeks:
            X.append(features(i, wk))
            y.append(counts.get((wid, wk), 0))
            keys.append((wid, wk))
    total = int(sum(y))
    metrics = {"training_weeks": len(weeks), "units": len(wards), "ward_weeks": len(y), "episodes": total,
               "window": f"{weeks[0].isoformat() if weeks else None} to {last_full.isoformat()}",
               "rain_term": have_rain, "status": "fitted"}
    params = {"features": names}
    if not wards or not weeks:
        metrics["status"] = "no_data"
        return [], metrics, params
    Xa, ya = np.array(X, dtype=float), np.array(y, dtype=float)
    if total < 10:
        # too few episodes to fit: each ward's mean weekly count (pooled when everything is zero)
        metrics["status"] = "insufficient_data_mean_baseline"
        per_ward = {wid: (sum(counts.get((wid, wk), 0) for wk in weeks) / len(weeks)) for wid in wards}
        mu_of = lambda wid, wk: max(per_ward[wid], total / max(len(ya), 1))   # noqa: E731
        phi = 1.0
        beta = None
    else:
        beta, mu, conv = fit_poisson(Xa, ya)
        dof = max(len(ya) - Xa.shape[1], 1)
        phi = float(max(1.0, np.sum((ya - mu) ** 2 / np.maximum(mu, 1e-9)) / dof))
        with np.errstate(divide="ignore", invalid="ignore"):
            dev = 2 * np.sum(np.where(ya > 0, ya * np.log(ya / mu), 0) - (ya - mu))
        lo = np.array([count_quantile(0.025, m, phi) for m in mu])
        hi = np.array([count_quantile(0.975, m, phi) for m in mu])
        metrics.update({"converged": bool(conv), "dispersion_phi": round(phi, 3), "deviance": round(float(dev), 3),
                        "mae_in_sample": round(float(np.mean(np.abs(ya - mu))), 4),
                        "pi95_coverage_in_sample": round(float(np.mean((ya >= lo) & (ya <= hi))), 4)})
        params["coefficients"] = {n: round(float(b), 5) for n, b in zip(names, beta)}
        if have_rain:
            params["rate_ratio_per_10mm_prev_week"] = round(math.exp(float(beta[3]) * 0.1), 4)
        idx = {wid: i for i, wid in enumerate(wards)}
        mu_of = lambda wid, wk: float(math.exp(min(20, float(np.dot(features(idx[wid], wk), beta)))))  # noqa: E731
    rows = []
    out_weeks = [wk for wk in weeks[-WB_PREDICT_BACK:]] + [this_week]
    for wid in wards:
        for wk in out_weeks:
            mu = mu_of(wid, wk)
            lo, hi = count_quantile(0.025, mu, phi), count_quantile(0.975, mu, phi)
            ref = f"model:wb_expected:{wid}:{wk.isoformat()}"
            if isinstance(wid, str):
                base = {"entity_type": "region", "entity_id": wid[2:], "site_code": wid[2:], "observed_at": wk,
                        "source_ref": ref}
            else:
                base = {"entity_type": "ward", "entity_id": str(wid), "ward_id": wid, "observed_at": wk,
                        "source_ref": ref}
            rows += [{**base, "code": "model.wb_expected", "value": round(mu, 4)},
                     {**base, "code": "model.wb_lower95", "value": lo},
                     {**base, "code": "model.wb_upper95", "value": hi}]
            if wk <= last_full:
                obs = counts.get((wid, wk), 0)
                rows += [{**base, "code": "model.wb_observed", "value": obs},
                         {**base, "code": "model.wb_exceed", "value": obs > hi}]
    return rows, metrics, params


register(ModelDef(
    key="wb_expected", version="0.1.0",
    label_en="Ward x week expected water-borne illness (seasonal + rainfall Poisson baseline)",
    inputs=list(WB_CODES) + ["weather.rain_mm", "ward.active"],
    training_window=f"last {WB_WEEKS} complete weeks",
    description="Poisson GLM by IRLS: log(mu) = intercept + ward effect + sin/cos(week of year) + rain of previous "
                "week. 95% prediction interval: Poisson, or negative binomial when Pearson dispersion > 1.",
    run=run_wb_expected,
    outputs=[
        registry.obs("model.wb_expected", "Expected water-borne episodes (ward-week, experimental)",
                     "പ്രതീക്ഷിക്കുന്ന ജലജന്യ രോഗങ്ങൾ (പരീക്ഷണാത്മകം)", entity_types=W, suppress=False),
        registry.obs("model.wb_lower95", "Expected water-borne episodes: lower 95% bound (experimental)",
                     "താഴ്ന്ന 95% പരിധി", entity_types=W, suppress=False),
        registry.obs("model.wb_upper95", "Expected water-borne episodes: upper 95% bound (experimental)",
                     "ഉയർന്ന 95% പരിധി", entity_types=W, suppress=False),
        registry.obs("model.wb_observed", "Observed water-borne episodes (ward-week)", "കണ്ട ജലജന്യ രോഗങ്ങൾ",
                     entity_types=W, count_value=True),
        registry.obs("model.wb_exceed", "Observed above the upper 95% bound (experimental)",
                     "പ്രതീക്ഷിച്ചതിലും കൂടുതൽ", type="bool", entity_types=W, suppress=False),
    ]))


# ------------------------------------------------------------------ model 2: household risk score

HH_POINTS = {  # factor: (points, English)
    "unsafe_water": (3, "latest water result unsafe (E. coli / Aquadip positive)"),
    "saline_water": (1, "TDS 1000 ppm or more"),
    "no_toilet": (2, "no toilet"),
    "septic_near_source": (1, "septic tank under 5 m from the water source"),
    "flood_prone": (2, "house, compound or septic tank floods"),
    "under5": (1, "child under 5 in the household"),
    "over60": (1, "person aged 60+ in the household"),
    "elder_alone_or_frail": (1, "older person living alone or needing help to evacuate"),
    "recent_wb_illness": (1, "water-borne illness in the household in the last 30 days"),
}
HH_BANDS = ((6, "high"), (3, "medium"), (0, "low"))
HH_INPUTS = ["water.unsafe", "water.tds", "wash.tds_home", "wash.has_toilet", "wash.septic_near_source",
             "wash.flood_prone", "wash.septic_flooded", "water.flooded_7d", "hh.n_under5", "hh.n_over60", "person.age",
             "camp.lives_alone", "camp.needs_evac_help", "illness.water_borne", "idsp.water_borne_case",
             "hh.registered"]


def run_hh_risk(db: Session, as_of: date):
    p2h = _person_household(db)
    latest = {}                       # (hh, code) -> (at, value)
    known = defaultdict(set)
    factors = defaultdict(set)
    households = set()
    since_env = as_of - timedelta(days=365)
    for et, eid, wid, at, code, vn, vt, vb in _obs(db, HH_INPUTS, None, as_of):
        hh = eid if et == "household" else p2h.get(eid) if et == "person" else None
        if not hh:
            continue
        households.add(hh)
        at = at or datetime(2000, 1, 1)
        if code == "hh.registered":
            continue
        if code in ("illness.water_borne", "idsp.water_borne_case"):
            known[hh].add("recent_wb_illness")
            if vb and at.date() >= as_of - timedelta(days=30):
                factors[hh].add("recent_wb_illness")
            continue
        if code == "person.age":
            known[hh] |= {"under5", "over60"}
            if vn is not None and vn < 5:
                factors[hh].add("under5")
            if vn is not None and vn >= 60:
                factors[hh].add("over60")
            continue
        if code in ("camp.lives_alone", "camp.needs_evac_help"):
            known[hh].add("elder_alone_or_frail")
            if vb:
                factors[hh].add("elder_alone_or_frail")
            continue
        if code in ("water.unsafe", "water.tds", "wash.tds_home") and at.date() < since_env:
            continue
        k = (hh, code)
        if k not in latest or at >= latest[k][0]:
            latest[k] = (at, vn if vn is not None else vb)
    for (hh, code), (_at, v) in latest.items():
        if code == "water.unsafe":
            known[hh].add("unsafe_water")
            if v:
                factors[hh].add("unsafe_water")
        elif code in ("water.tds", "wash.tds_home"):
            known[hh].add("saline_water")
            if v is not None and v >= 1000:
                factors[hh].add("saline_water")
        elif code == "wash.has_toilet":
            known[hh].add("no_toilet")
            if v is False:
                factors[hh].add("no_toilet")
        elif code == "wash.septic_near_source":
            known[hh].add("septic_near_source")
            if v:
                factors[hh].add("septic_near_source")
        elif code in ("wash.flood_prone", "wash.septic_flooded", "water.flooded_7d"):
            known[hh].add("flood_prone")
            if v:
                factors[hh].add("flood_prone")
        elif code == "hh.n_under5":
            known[hh].add("under5")
            if v and v > 0:
                factors[hh].add("under5")
        elif code == "hh.n_over60":
            known[hh].add("over60")
            if v and v > 0:
                factors[hh].add("over60")
    rows, bands = [], defaultdict(int)
    for hh in sorted(households):
        fs = sorted(factors[hh])
        score = sum(HH_POINTS[f][0] for f in fs)
        band = next(b for cut, b in HH_BANDS if score >= cut)
        bands[band] += 1
        base = {"entity_type": "household", "entity_id": hh, "observed_at": as_of,
                "source_ref": f"model:hh_risk:{hh}"}
        rows += [{**base, "code": "model.hh_risk_score", "value": score},
                 {**base, "code": "model.hh_risk_band", "value": band, "value_num": len(known[hh])},
                 {**base, "code": "model.hh_risk_high", "value": band == "high"}]
        if fs:
            rows.append({**base, "code": "model.hh_risk_factors", "value": " ".join(fs)[:80]})
    metrics = {"households": len(households), "bands": dict(bands), "max_score": sum(p for p, _ in HH_POINTS.values()),
               "status": "computed"}
    params = {"points": {k: v[0] for k, v in HH_POINTS.items()}, "bands": {b: c for c, b in HH_BANDS},
              "explain": {k: v[1] for k, v in HH_POINTS.items()}}
    return rows, metrics, params


register(ModelDef(
    key="hh_risk", version="0.1.0", label_en="Household water-health risk score (transparent points)",
    inputs=HH_INPUTS, training_window="no training; water results from the last 365 days, illness 30 days",
    description="Additive points (see params.points); band low 0-2, medium 3-5, high 6+. value_num of the band row = "
                "number of factors with data (a low score with few known factors is not reassurance).",
    run=run_hh_risk,
    outputs=[
        registry.obs("model.hh_risk_score", "Household risk score (experimental)", "വീടിന്റെ അപകടസാധ്യത സ്കോർ",
                     entity_types=H, temporal=False),
        registry.obs("model.hh_risk_band", "Household risk band (experimental)", "അപകടസാധ്യത നില", type="text",
                     allowed=("low", "medium", "high"), entity_types=H, temporal=False),
        registry.obs("model.hh_risk_high", "Household risk band is high (experimental)", "ഉയർന്ന അപകടസാധ്യത",
                     type="bool", entity_types=H, temporal=False),
        registry.obs("model.hh_risk_factors", "Household risk factors (space-separated)", "അപകടസാധ്യത ഘടകങ്ങൾ",
                     type="text", entity_types=H, temporal=False),
    ]))
