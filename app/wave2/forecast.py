"""X5 epidemic engine Phase 2: weekly forecasts with intervals and anomaly flags (docs/W2_FORECAST.md).

All of it is EXPERIMENTAL and goes to the DSO and scientists (and the MO to view) only. It reads verified IDSP cases
only (spec principle) and never decides: a flag is a Signal for a person to look at.

Series. For every unit (ward W<id>, LSGI L<id>, legacy site S:<code>) x priority disease, verified cases per IDSP week
(Monday-Sunday, by first_reported) up to the last COMPLETE week. y[i] = cases in week i, i = 0..n-1.

Forecast models (no new dependency, numpy only):
  baseline_mean  mu = mean(y over the last K weeks). Used when data are thin (fewer than min_weeks_glm weeks or fewer
                 than min_cases_glm cases) and the reason is stored on every forecast row.
  glm_nb         Poisson GLM with log link, fitted by ridge-penalised IRLS, one model per horizon h = 1..4 (direct):
                   log mu[t+h] = b0 + b1 sin(2 pi d/365.25) + b2 cos(2 pi d/365.25)      (d = day of year of target week)
                                 + b3 log1p(y[t]) + b4 log1p(mean y[t-3..t])              (lagged cases)
                                 + b5 log1p(rain[t+h-3..t+h-2]) + b6 log1p(rain[t+h-6..t+h-4])  (rain lags 2-3 and 4-6 weeks)
                 Rain weeks later than t are not known and are replaced by week t (no weather forecast is used).
                 The dispersion phi = max(1, Pearson chi2 / (n - p)) turns the Poisson fit into a negative-binomial
                 predictive distribution with variance phi * mu; the interval is its 10th-90th percentile (80%).
Anomaly flags on the last complete week t (y = verified cases):
  EARS C1   z = (y[t] - mean(b)) / s, b = weeks t-7..t-1.            flag if z > 3
  EARS C2   same with a 2-week guard band, b = weeks t-9..t-3.        flag if z > 3
  EARS C3   sum over i = t-2..t of max(0, z2[i] - 1), z2 = C2 z.      flag if sum > 2
            s = max(sd(b), sqrt(mean(b)), 0.5) so quiet baselines do not give absurd z scores.
  Farrington-like flexible threshold: reference = weeks within +-3 of the same week in each of up to 5 earlier
            years; mu = mean(ref) after dropping values with Pearson residual > 2.58 (past outbreaks); phi as above;
            upper = (mu^(2/3) + z (2/3) sqrt(phi) mu^(1/6))^(3/2), z = 1.96.   flag if y[t] > upper.
            Needs 2 earlier years; otherwise the method says why it was skipped.
  Every method also needs y[t] >= min_count (3). One method flagged = watch, two or more = warning.
"""
import importlib
import math
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session

from .. import epidemic_rules as rules
from ..epidemic_models import EpiRisk
from ..models import GeoLsgi, GeoWard, IdspCase, Weather
from ..onehealth.common import raise_signal
from . import config
from .forecast_tables import FcAnomaly, FcForecast

CODE = "X5"
METHODS = ("ears_c1", "ears_c2", "ears_c3", "farrington")


def cfg(section: str) -> dict:
    return config.load("forecast").get(section, {})


def last_complete_week(today: date) -> date:
    return today - timedelta(days=today.weekday()) - timedelta(days=7)


# ------------------------------------------------------------------ series

class Series:
    """Weekly verified case counts per (unit_key, disease), plus weekly rain."""

    def __init__(self, weeks: list[date], data: dict, rain: dict, labels: dict):
        self.weeks, self.data, self.rain, self.labels = weeks, data, rain, labels

    def rain_at(self, i: int) -> float:
        d = (self.weeks[0] + timedelta(days=7 * i)) if self.weeks else None
        return self.rain.get(d, 0.0) if d else 0.0


def build_series(db: Session, today: date, diseases: list[str] | None = None) -> Series:
    last = last_complete_week(today)
    hist = int(cfg("forecast").get("max_history_weeks", 156))
    diseases = diseases or rules.diseases(db)["codes"]
    floor = last - timedelta(days=7 * (hist - 1))
    cases = (db.query(IdspCase).filter(IdspCase.status == "verified", IdspCase.first_reported.isnot(None),
                                       IdspCase.first_reported >= floor,
                                       IdspCase.first_reported <= last + timedelta(days=6)).all())
    if not cases:
        return Series([], {}, {}, {})
    units = rules.Units(db)
    units.prime([c.hh_id for c in cases])
    first = min(c.first_reported for c in cases)
    start = first - timedelta(days=first.weekday())
    weeks = [start + timedelta(days=7 * i) for i in range((last - start).days // 7 + 1)]
    n = len(weeks)
    ward_lsgi = {w.id: w.lsgi_id for w in db.query(GeoWard)}
    data: dict = defaultdict(lambda: np.zeros(n))
    for c in cases:
        key, wid, _site = units.of_case(c)
        if not key:
            continue
        i = (c.first_reported - timedelta(days=c.first_reported.weekday()) - start).days // 7
        if not 0 <= i < n:
            continue
        for d in rules.case_diseases(c):
            if d in diseases:
                data[(key, d)][i] += 1
                if wid and ward_lsgi.get(wid):
                    data[(f"L{ward_lsgi[wid]}", d)][i] += 1
    rain: dict = defaultdict(float)
    for w in db.query(Weather).filter(Weather.day >= start - timedelta(days=7 * 8), Weather.day <= last + timedelta(days=6)):
        rain[w.day - timedelta(days=w.day.weekday())] += w.rain_mm or 0.0
    labels = {k: unit_label(db, k) for k in {k for k, _ in data}}
    return Series(weeks, dict(data), dict(rain), labels)


def unit_label(db: Session, key: str) -> str:
    if key.startswith("L") and key[1:].isdigit():
        g = db.get(GeoLsgi, int(key[1:]))
        return f"{g.name_en} (whole LSGI)" if g else f"LSGI {key[1:]}"
    return rules.unit_label(db, key)


def unit_level(key: str) -> str:
    return "lsgi" if key.startswith("L") and key[1:].isdigit() else "ward" if key.startswith("W") else "site"


# ------------------------------------------------------------------ distributions

def nb_interval(mu: float, phi: float, level: float = 0.8) -> tuple[int, int]:
    """(lower, upper) percentile counts of a Poisson (phi <= 1) or negative-binomial (variance phi * mu) variable."""
    if mu <= 1e-9:
        return 0, 0
    a = (1 - level) / 2
    if phi <= 1.0001:
        pmf, step = math.exp(-mu), lambda k, p: p * mu / (k + 1)
    else:
        r = mu / (phi - 1)
        q = mu / (r + mu)                     # failure prob = 1 - p, p = r / (r + mu)
        pmf, step = (1 - q) ** r, lambda k, p: p * (k + r) / (k + 1) * q
    cdf, k, lo, hi = pmf, 0, None, None
    while k < 20000:
        if lo is None and cdf >= a:
            lo = k
        if cdf >= 1 - a:
            hi = k
            break
        pmf = step(k, pmf)
        k += 1
        cdf += pmf
    return lo or 0, hi if hi is not None else k


def dispersion(y: np.ndarray, mu: np.ndarray, p: int) -> float:
    mu = np.maximum(mu, 1e-6)
    return float(min(20.0, max(1.0, np.sum((y - mu) ** 2 / mu) / max(1, len(y) - p))))


def fit_poisson_ridge(X: np.ndarray, y: np.ndarray, lam: float, iters: int = 60) -> np.ndarray:
    """Ridge-penalised Poisson regression (log link) by IRLS. Column 0 is the unpenalised intercept."""
    n, p = X.shape
    beta = np.zeros(p)
    beta[0] = math.log(max(float(y.mean()), 0.05))
    pen = lam * np.eye(p)
    pen[0, 0] = 0.0
    for _ in range(iters):
        eta = np.clip(X @ beta, -12, 8)
        mu = np.exp(eta)
        z = eta + (y - mu) / mu
        A = X.T @ (mu[:, None] * X) + pen
        new = np.linalg.solve(A, X.T @ (mu * z))
        if np.max(np.abs(new - beta)) < 1e-7:
            beta = new
            break
        beta = new
    return beta


# ------------------------------------------------------------------ forecasting

def _features(y: np.ndarray, s: Series, t: int, h: int) -> list[float]:
    target = s.weeks[0] + timedelta(days=7 * (t + h))
    ang = 2 * math.pi * target.timetuple().tm_yday / 365.25
    rain = lambda a, b: float(np.mean([s.rain_at(min(i, t)) for i in range(a, b + 1)]))   # noqa: E731
    return [math.sin(ang), math.cos(ang), math.log1p(y[t]), math.log1p(float(np.mean(y[max(0, t - 3):t + 1]))),
            math.log1p(rain(t + h - 3, t + h - 2)), math.log1p(rain(t + h - 6, t + h - 4))]


FEATURE_NAMES = ["sin_year", "cos_year", "log1p_cases_t", "log1p_cases_mean4", "log1p_rain_lag2_3", "log1p_rain_lag4_6"]


def baseline_forecast(y: np.ndarray, horizons: list[int], level: float, k: int, reason: str) -> list[dict]:
    tail = y[-k:] if len(y) else np.zeros(1)
    mu = float(tail.mean())
    phi = float(min(20.0, max(1.0, tail.var(ddof=1) / mu))) if mu > 0 and len(tail) > 1 else 1.0
    lo, hi = nb_interval(mu, phi, level)
    return [{"horizon": h, "mean": round(mu, 3), "lo": lo, "hi": hi, "model": "baseline_mean", "reason": reason}
            for h in horizons]


def forecast_series(y: np.ndarray, s: Series, horizons: list[int], fc: dict) -> list[dict]:
    """Forecast one unit x disease. Falls back to the historical mean whenever data are thin or the fit fails."""
    level, k = float(fc.get("interval", 0.8)), int(fc.get("baseline_weeks", 8))
    n, total = len(y), int(y.sum())
    if n < int(fc.get("min_weeks_glm", 52)) or total < int(fc.get("min_cases_glm", 30)):
        return baseline_forecast(y, horizons, level, k, f"thin data: {n} weeks, {total} verified cases "
                                 f"(GLM needs {fc.get('min_weeks_glm', 52)} weeks and {fc.get('min_cases_glm', 30)} cases)")
    out, t = [], n - 1
    for h in horizons:
        rows = [(tt, y[tt + h]) for tt in range(6, n - h)]
        if len(rows) < 20:
            out += baseline_forecast(y, [h], level, k, "too few training weeks for this horizon")
            continue
        try:
            X = np.array([_features(y, s, tt, h) for tt, _ in rows])
            ty = np.array([v for _, v in rows])
            mean, sd = X.mean(0), X.std(0)
            sd[sd < 1e-9] = 1.0
            Z = np.hstack([np.ones((len(X), 1)), (X - mean) / sd])
            beta = fit_poisson_ridge(Z, ty, float(fc.get("ridge", 1.0)))
            phi = dispersion(ty, np.exp(np.clip(Z @ beta, -12, 8)), Z.shape[1])
            x0 = (np.array(_features(y, s, t, h)) - mean) / sd
            mu = float(math.exp(min(float(beta[0] + x0 @ beta[1:]), math.log(3 * y.max() + 5))))
            if not math.isfinite(mu):
                raise FloatingPointError("non-finite")
        except (np.linalg.LinAlgError, FloatingPointError) as exc:
            out += baseline_forecast(y, [h], level, k, f"GLM failed ({exc.__class__.__name__}); historical mean used")
            continue
        lo, hi = nb_interval(mu, phi, level)
        out.append({"horizon": h, "mean": round(mu, 3), "lo": lo, "hi": hi, "model": "glm_nb",
                    "reason": f"GLM on {len(rows)} weeks, dispersion {phi:.2f}"})
    return out


def run_forecasts(db: Session, today: date | None = None) -> dict:
    """Store forecasts for every candidate unit x disease. Re-running the same origin week replaces them."""
    today = today or date.today()
    fc = cfg("forecast")
    horizons = list(fc.get("horizons", [1, 2, 3, 4]))
    s = build_series(db, today)
    origin = last_complete_week(today)
    pairs = {p for p in s.data}
    wk = db.query(EpiRisk.week_start).order_by(EpiRisk.week_start.desc()).first()
    if wk:
        pairs |= {(r.unit_key, r.disease) for r in db.query(EpiRisk).filter(EpiRisk.week_start == wk[0],
                                                                           EpiRisk.level != "low")}
    n = len(s.weeks)
    existing = {(r.unit_key, r.disease, r.horizon): r for r in db.query(FcForecast).filter_by(origin_week=origin)}
    models, made = defaultdict(int), 0
    for key, d in sorted(pairs):
        y = s.data.get((key, d), np.zeros(max(n, 1)))
        for f in forecast_series(y, s, horizons, fc):
            row = existing.get((key, d, f["horizon"])) or FcForecast(origin_week=origin, unit_key=key, disease=d,
                                                                    horizon=f["horizon"])
            row.level, row.interval = unit_level(key), float(fc.get("interval", 0.8))
            row.target_week = origin + timedelta(days=7 * f["horizon"])
            row.mean, row.lo, row.hi, row.model, row.reason = f["mean"], f["lo"], f["hi"], f["model"], f["reason"]
            row.made_at = datetime.utcnow()
            db.add(row)
            models[f["model"]] += 1
            made += 1
    db.commit()
    return {"origin_week": origin.isoformat(), "pairs": len(pairs), "forecasts": made, "models": dict(models)}


# ------------------------------------------------------------------ anomaly flags

def _sd_eff(b: np.ndarray) -> tuple[float, float]:
    mean = float(b.mean())
    sd = float(b.std(ddof=1)) if len(b) > 1 else 0.0
    return mean, max(sd, math.sqrt(max(mean, 0.0)), 0.5)


def ears_z(y: np.ndarray, t: int, guard: int, base: int = 7) -> tuple[float, float, float] | None:
    """(z, baseline mean, s) for week t, baseline weeks t-guard-base .. t-guard-1; None when fewer than 4 weeks exist."""
    lo, hi = max(0, t - guard - base), t - guard
    if hi - lo < 4:
        return None
    mean, s = _sd_eff(y[lo:hi])
    return (float(y[t]) - mean) / s, mean, s


def ears_c3(y: np.ndarray, t: int) -> float | None:
    zs = [ears_z(y, i, 2) for i in (t - 2, t - 1, t)]
    if any(z is None for z in zs):
        return None
    return float(sum(max(0.0, z[0] - 1) for z in zs))


def farrington(y: np.ndarray, t: int, z: float = 1.96, w: int = 3, min_years: int = 2) -> tuple[float | None, str]:
    """(upper threshold, note). Simplified flexible threshold, see the module docstring."""
    ref = []
    for k in range(1, 6):
        c = t - 52 * k
        if c - w < 0:
            break
        ref += [float(v) for v in y[c - w:c + w + 1]]
    years = len(ref) // (2 * w + 1)
    if years < min_years:
        return None, f"skipped: {years} earlier year(s) of data, {min_years} needed"
    r = np.array(ref)
    mu = float(r.mean())
    if mu > 0:
        phi = max(1.0, float(np.sum((r - mu) ** 2) / mu / (len(r) - 1)))
        keep = r[(r - mu) / math.sqrt(phi * mu) <= 2.58]
        if len(keep) >= 5:
            r, mu = keep, float(keep.mean())
            phi = max(1.0, float(np.sum((r - mu) ** 2) / mu / (len(r) - 1))) if mu > 0 else 1.0
    else:
        phi = 1.0
    upper = (mu ** (2 / 3) + z * (2 / 3) * math.sqrt(phi) * mu ** (1 / 6)) ** 1.5 if mu > 0 else 0.0
    return upper, f"reference {len(r)} weeks from {years} years, mu {mu:.2f}, phi {phi:.2f}"


def evaluate_week(y: np.ndarray, t: int, ac: dict) -> dict:
    """{method: {count, stat, threshold, flagged, note}} for week index t. Pure function."""
    zt, c3t, minc = float(ac.get("z_threshold", 3.0)), float(ac.get("c3_threshold", 2.0)), int(ac.get("min_count", 3))
    cnt = int(y[t])
    out = {}
    for name, guard in (("ears_c1", 0), ("ears_c2", 2)):
        r = ears_z(y, t, guard)
        out[name] = ({"stat": None, "threshold": zt, "flagged": False, "note": "skipped: baseline shorter than 4 weeks"}
                     if r is None else {"stat": round(r[0], 3), "threshold": zt, "flagged": r[0] > zt and cnt >= minc,
                                        "note": f"baseline mean {r[1]:.2f}, s {r[2]:.2f}"})
    c3 = ears_c3(y, t)
    out["ears_c3"] = ({"stat": None, "threshold": c3t, "flagged": False, "note": "skipped: baseline shorter than 4 weeks"}
                      if c3 is None else {"stat": round(c3, 3), "threshold": c3t,
                                          "flagged": c3 > c3t and cnt >= minc, "note": "sum of max(0, C2 - 1), 3 weeks"})
    up, note = farrington(y, t, float(ac.get("farrington_z", 1.96)), int(ac.get("farrington_window_weeks", 3)),
                          int(ac.get("farrington_min_years", 2)))
    out["farrington"] = {"stat": None if up is None else round(up, 3), "threshold": None if up is None else round(up, 3),
                         "flagged": up is not None and cnt > up and cnt >= minc, "note": note}
    for v in out.values():
        v["count"] = cnt
    return out


def severity_for(flagged: int) -> str:
    return "warning" if flagged >= 2 else "watch"


def run_anomalies(db: Session, today: date | None = None, series: Series | None = None) -> dict:
    """Flag the last complete week for every unit x disease with cases; raise X5 signals for flags (experimental)."""
    today = today or date.today()
    ac = cfg("anomaly")
    s = series or build_series(db, today)
    if not s.weeks:
        return {"week_start": last_complete_week(today).isoformat(), "units": 0, "flagged": 0, "signals": 0}
    t = len(s.weeks) - 1
    week = s.weeks[t]
    existing = {(r.unit_key, r.disease, r.method): r for r in db.query(FcAnomaly).filter_by(week_start=week)}
    flagged_units, signals = 0, 0
    for (key, d), y in sorted(s.data.items()):
        if y[max(0, t - 11):t + 1].sum() == 0:
            continue
        res = evaluate_week(y, t, ac)
        for m in METHODS:
            v = res[m]
            row = existing.get((key, d, m)) or FcAnomaly(week_start=week, unit_key=key, disease=d, method=m)
            row.count, row.stat, row.threshold, row.flagged = v["count"], v["stat"], v["threshold"], v["flagged"]
            row.note, row.computed_at = v["note"], datetime.utcnow()
            db.add(row)
        hit = [m for m in METHODS if res[m]["flagged"]]
        if hit:
            flagged_units += 1
            if ac.get("raise_signals", True) and unit_level(key) != "lsgi":
                _signal(db, key, d, week, hit, s.labels.get(key, key))
                signals += 1
    db.commit()
    return {"week_start": week.isoformat(), "units": len(s.data), "flagged": flagged_units, "signals": signals}


def _signal(db: Session, key: str, disease: str, week: date, methods: list[str], label: str):
    en, ml, _pb = rules.DISEASES.get(disease, (disease, None, None))
    wid = int(key[1:]) if key.startswith("W") and key[1:].isdigit() else None
    return raise_signal(
        db, source_module=CODE, dedup_key=f"fc:{key}:{disease}:{week.isoformat()}", pillar="human",
        kind="forecast_anomaly", severity=severity_for(len(methods)), ward_id=wid,
        title_en=f"Experimental early-warning flag: {en} above expected in {label}",
        title_ml=f"പരീക്ഷണ മുന്നറിയിപ്പ്: {label} ൽ {ml or en} പ്രതീക്ഷിച്ചതിലും കൂടുതൽ",
        ref_table="w2_fc_anomaly", ref_id=f"{key}:{disease}:{week.isoformat()}",
        detail={"experimental": True, "verified_data_only": True, "methods": methods, "week_start": week.isoformat(),
                "disease": disease, "unit": key, "note": "Statistical flag for a person to check; not a declaration."})


# ------------------------------------------------------------------ optional H10 sentinel counts

def sentinel_weekly(db: Session) -> dict:
    """Weekly sentinel-clinic totals from app.wave2.sentinel.weekly_counts when that module exists (read-only context)."""
    try:
        mod = importlib.import_module("app.wave2.sentinel")
        fn = getattr(mod, "weekly_counts", None)
        if fn is None:
            return {"available": False, "weeks": []}
        raw = fn(db)
    except Exception:
        return {"available": False, "weeks": []}
    tot: dict = defaultdict(int)
    rows = raw.items() if isinstance(raw, dict) else raw
    for r in rows:
        try:
            if isinstance(r, tuple) and not isinstance(r[1], dict):
                wk, n = r
            else:
                r = r[1] if isinstance(r, tuple) else r
                wk, n = r.get("week_start") or r.get("week"), r.get("count") or r.get("n") or 0
            tot[str(wk)] += int(n)
        except Exception:
            continue
    return {"available": True, "weeks": [{"week": k, "total": v} for k, v in sorted(tot.items())[-12:]]}


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Idempotent, safe hourly: forecasts and flags for the last complete week, observed scoring, learning gate."""
    from . import forecast_ops as ops
    today = today or date.today()
    out = {"forecast": run_forecasts(db, today)}
    out["anomaly"] = run_anomalies(db, today)
    out["scored"] = ops.score_forecasts(db, today)
    out["learning"] = ops.maybe_train(db, today)
    return out

