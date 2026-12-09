"""Forecast module, operations side: accuracy log and quarterly review, stock and staffing check, Phase 3 learning gate.

Accuracy. Every forecast row is stored when made. Once its target week is complete, `score_forecasts` fills in the
observed verified count. Metrics: MAE, bias, coverage of the 80% interval, and for anomaly flags sensitivity and PPV
(an "event" is a week with at least event_min_cases cases and a C1-style z above event_z against the 8 weeks before,
or a week in which the DSO declared an outbreak for that unit). Each quarter a scientist freezes the numbers into a
review record; the DSO acknowledges it.

Stock. Expected need over the next 4 weeks = per-case use x the UPPER end of the forecast cases for the unit. A row
is "below_minimum" when stock is under its minimum level, "shortfall" when stock minus expected need would fall
under it. Minimum levels and per-case use are placeholders (forecast.json).

Learning gate (Phase 3). Train only when a disease has >= min_weeks of verified data, >= min_events_per_disease event
weeks and events in >= min_units_with_events units. The model is a ridge-penalised logistic regression (Newton
steps, numpy) for "an event week occurs in the next 2 weeks". It is stored as a candidate; it is never used until
the DSO approves that version.
"""
import math
from collections import defaultdict
from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session

from .. import epidemic_rules as rules
from ..epidemic_models import EpiResponse
from ..onehealth.core_tables import OhFacility
from . import forecast as fc
from .forecast_tables import FcAnomaly, FcForecast, FcModel, FcReview, FcStock


# ------------------------------------------------------------------ accuracy log

def score_forecasts(db: Session, today: date) -> dict:
    """Fill `observed` for forecasts whose target week is complete. Returns how many were scored."""
    last = fc.last_complete_week(today)
    todo = db.query(FcForecast).filter(FcForecast.observed.is_(None), FcForecast.target_week <= last).all()
    if not todo:
        return {"scored": 0}
    s = fc.build_series(db, today)
    for r in todo:
        y = s.data.get((r.unit_key, r.disease))
        i = (r.target_week - s.weeks[0]).days // 7 if s.weeks else -1
        r.observed = int(y[i]) if y is not None and 0 <= i < len(y) else 0
        r.observed_at = datetime.utcnow()
    db.commit()
    return {"scored": len(todo)}


def event_weeks(y: np.ndarray, ln: dict) -> np.ndarray:
    """Boolean array: week is an event (>= event_min_cases and C1-style z above event_z against the 8 weeks before)."""
    out = np.zeros(len(y), dtype=bool)
    for t in range(8, len(y)):
        mean, s = fc._sd_eff(y[t - 8:t])
        out[t] = y[t] >= int(ln.get("event_min_cases", 3)) and (y[t] - mean) / s > float(ln.get("event_z", 2.0))
    return out


def quarter_bounds(q: str) -> tuple[date, date]:
    y, n = int(q[:4]), int(q[-1])
    if not 1 <= n <= 4 or len(q) != 6 or q[4] != "Q":
        raise ValueError("Quarter looks like 2027Q1.")
    start = date(y, 3 * n - 2, 1)
    end = (date(y + 1, 1, 1) if n == 4 else date(y, 3 * n + 1, 1)) - timedelta(days=1)
    return start, end


def accuracy(db: Session, start: date | None = None, end: date | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    q = db.query(FcForecast).filter(FcForecast.observed.isnot(None))
    if start:
        q = q.filter(FcForecast.target_week >= start)
    if end:
        q = q.filter(FcForecast.target_week <= end)
    rows = q.all()

    def stats(rs):
        if not rs:
            return {"n": 0, "mae": None, "bias": None, "coverage": None}
        err = [r.mean - r.observed for r in rs]
        return {"n": len(rs), "mae": round(sum(abs(e) for e in err) / len(rs), 3),
                "bias": round(sum(err) / len(rs), 3),
                "coverage": round(sum(1 for r in rs if r.lo <= r.observed <= r.hi) / len(rs), 3)}
    by_h, by_m, by_d = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        by_h[r.horizon].append(r)
        by_m[r.model].append(r)
        by_d[r.disease].append(r)
    return {"period": [start.isoformat() if start else None, end.isoformat() if end else None],
            "overall": stats(rows), "by_horizon": {str(k): stats(v) for k, v in sorted(by_h.items())},
            "by_model": {k: stats(v) for k, v in by_m.items()}, "by_disease": {k: stats(v) for k, v in sorted(by_d.items())},
            "flags": flag_accuracy(db, start, end, today), "nominal_coverage": 0.8}


def flag_accuracy(db: Session, start: date | None, end: date | None, today: date) -> dict:
    ln = fc.cfg("learning")
    win = int(fc.cfg("review").get("event_window_weeks", 2))
    q = db.query(FcAnomaly).filter(FcAnomaly.flagged.is_(True))
    if start:
        q = q.filter(FcAnomaly.week_start >= start - timedelta(days=7))
    if end:
        q = q.filter(FcAnomaly.week_start <= end)
    flags = {(r.unit_key, r.disease, r.week_start) for r in q}
    s = fc.build_series(db, today)
    if not s.weeks:
        return {"flags": len(flags), "events": 0, "sensitivity": None, "ppv": None}
    ev = {k: event_weeks(y, ln) for k, y in s.data.items()}
    events = {(k[0], k[1], s.weeks[i]) for k, a in ev.items() for i in np.nonzero(a)[0]
              if (not start or s.weeks[i] >= start) and (not end or s.weeks[i] <= end)}
    for r in db.query(EpiResponse).filter(EpiResponse.outbreak_declared.is_(True), EpiResponse.declared_at.isnot(None)):
        d = r.declared_at.date()
        w = d - timedelta(days=d.weekday())
        if r.disease and (not start or w >= start) and (not end or w <= end):
            events.add((r.unit_key, r.disease, w))
    wk = timedelta(days=7)
    detected = sum(1 for (u, d, w) in events if any((u, d, w - wk * j) in flags for j in range(win + 1)))
    true_flags = sum(1 for (u, d, w) in flags if any((u, d, w + wk * j) in events for j in range(win + 1)))
    return {"flags": len(flags), "events": len(events),
            "sensitivity": round(detected / len(events), 3) if events else None,
            "ppv": round(true_flags / len(flags), 3) if flags else None,
            "note": "Events: C1-style z above event_z with enough cases, or a DSO-declared outbreak. "
                    "Only weeks in which the job ran can hold a flag."}


def submit_review(db: Session, quarter: str, username: str, note: str, today: date | None = None) -> FcReview:
    start, end = quarter_bounds(quarter)
    row = db.query(FcReview).filter_by(quarter=quarter).first()
    if row and row.status == "acknowledged":
        raise ValueError("This quarter's review was already acknowledged by the DSO.")
    row = row or FcReview(quarter=quarter, period_start=start, period_end=end)
    row.metrics = accuracy(db, start, end, today)
    row.scientist_by, row.scientist_note, row.submitted_at, row.status = username, note[:2000], datetime.utcnow(), "submitted"
    db.add(row)
    db.commit()
    return row


def acknowledge_review(db: Session, rid: int, username: str, note: str) -> FcReview:
    row = db.get(FcReview, rid)
    if row is None:
        raise LookupError("No such review.")
    row.dso_by, row.dso_note, row.dso_at, row.status = username, note[:1000], datetime.utcnow(), "acknowledged"
    db.commit()
    return row


# ------------------------------------------------------------------ stock and staffing

def stock_items() -> dict:
    return {i["code"]: i for i in fc.cfg("stock").get("items", [])}


def upsert_stock(db: Session, scope_kind: str, scope_key: str, item: str, qty: float, min_level: float | None,
                 username: str) -> FcStock:
    if scope_kind not in ("facility", "ward"):
        raise ValueError("scope_kind is facility or ward.")
    if item not in stock_items():
        raise ValueError(f"Unknown stock item '{item}'.")
    if qty < 0 or (min_level is not None and min_level < 0):
        raise ValueError("Quantities cannot be negative.")
    row = db.query(FcStock).filter_by(scope_kind=scope_kind, scope_key=str(scope_key), item=item).first() or \
        FcStock(scope_kind=scope_kind, scope_key=str(scope_key), item=item)
    row.qty, row.min_level, row.updated_by, row.updated_at = qty, min_level, username, datetime.utcnow()
    db.add(row)
    db.commit()
    return row


def expected_cases(db: Session) -> dict:
    """unit_key -> {mean, hi} of forecast verified cases summed over diseases and the next 4 weeks (latest origin)."""
    origin = db.query(FcForecast.origin_week).order_by(FcForecast.origin_week.desc()).first()
    out: dict = defaultdict(lambda: {"mean": 0.0, "hi": 0.0})
    if not origin:
        return out
    for r in db.query(FcForecast).filter_by(origin_week=origin[0]):
        out[r.unit_key]["mean"] += r.mean
        out[r.unit_key]["hi"] += r.hi
    return out


def stock_check(db: Session, label_lang: str = "en") -> dict:
    items, exp = stock_items(), expected_cases(db)
    facs = {f.code: f for f in db.query(OhFacility)}
    rows = []
    for r in db.query(FcStock).order_by(FcStock.scope_kind, FcStock.scope_key, FcStock.item):
        it = items.get(r.item)
        if not it:
            continue
        unit = None
        if r.scope_kind == "ward" and str(r.scope_key).isdigit():
            unit = f"W{r.scope_key}"
        elif r.scope_kind == "facility" and r.scope_key in facs and facs[r.scope_key].ward_id:
            unit = f"W{facs[r.scope_key].ward_id}"
        mn = r.min_level if r.min_level is not None else it.get("min_level", 0)
        need = round(exp[unit]["hi"] * it.get("per_case", 0), 1) if unit and unit in exp else None
        projected = None if need is None else round(r.qty - need, 1)
        status = "below_minimum" if r.qty < mn else "shortfall" if projected is not None and projected < mn else "ok"
        label = (facs[r.scope_key].name if r.scope_kind == "facility" and r.scope_key in facs
                 else rules.unit_label(db, unit) if unit else r.scope_key)
        rows.append({"scope_kind": r.scope_kind, "scope_key": r.scope_key, "scope": label, "unit": unit,
                     "item": r.item, "item_en": it["name_en"], "item_ml": it.get("name_ml"), "unit_of": it.get("unit"),
                     "qty": r.qty, "min_level": mn, "expected_need_4w": need, "projected": projected, "status": status,
                     "note": None if unit else "no ward link, so no forecast-driven check"})
    return {"rows": rows, "shortfalls": sum(1 for x in rows if x["status"] != "ok"), "experimental": True,
            "basis": "per-case use x upper end of forecast cases, next 4 weeks (placeholders until confirmed)"}


# ------------------------------------------------------------------ Phase 3: learning gate and model

LEARN_FEATURES = ["sin_year", "cos_year", "log1p_cases_t", "log1p_cases_mean4", "log1p_cases_sum8",
                  "log1p_rain_lag0_1", "log1p_rain_lag2_3", "event_now"]


def _learn_rows(y: np.ndarray, ev: np.ndarray, s: fc.Series, ln: dict):
    L, X, lab, tt = int(ln.get("label_horizon_weeks", 2)), [], [], []
    for t in range(8, len(y) - L):
        d = s.weeks[t] + timedelta(days=7)
        ang = 2 * math.pi * d.timetuple().tm_yday / 365.25
        r = lambda a, b: float(np.mean([s.rain_at(i) for i in range(a, b + 1)]))   # noqa: E731
        X.append([math.sin(ang), math.cos(ang), math.log1p(y[t]), math.log1p(float(y[max(0, t - 3):t + 1].mean())),
                  math.log1p(float(y[t - 7:t + 1].sum())), math.log1p(r(t - 1, t)), math.log1p(r(t - 3, t - 2)),
                  float(ev[t])])
        lab.append(float(ev[t + 1:t + 1 + L].any()))
        tt.append(t)
    return X, lab, tt


def sufficiency(db: Session, today: date, series: fc.Series | None = None) -> dict:
    ln = fc.cfg("learning")
    s = series or fc.build_series(db, today)
    per, n = {}, len(s.weeks)
    for d in rules.diseases(db)["codes"]:
        ev_total, units = 0, 0
        for (k, dd), y in s.data.items():
            if dd == d and fc.unit_level(k) != "lsgi":
                e = int(event_weeks(y, ln).sum())
                ev_total += e
                units += 1 if e else 0
        why = []
        if n < int(ln.get("min_weeks", 104)):
            why.append(f"{n} weeks of verified data, {ln.get('min_weeks', 104)} needed")
        if ev_total < int(ln.get("min_events_per_disease", 20)):
            why.append(f"{ev_total} event weeks, {ln.get('min_events_per_disease', 20)} needed")
        if units < int(ln.get("min_units_with_events", 3)):
            why.append(f"events in {units} units, {ln.get('min_units_with_events', 3)} needed")
        per[d] = {"ok": not why, "weeks": n, "events": ev_total, "units_with_events": units, "reasons": why}
    ok = [d for d, v in per.items() if v["ok"]]
    return {"ok": bool(ok), "diseases_ready": ok, "per_disease": per,
            "message": "Enough local data to train." if ok else "Not enough local data yet; rules and the statistical "
                                                                 "forecast stay in use."}


def _newton_logistic(X: np.ndarray, y: np.ndarray, lam: float, iters: int = 50) -> np.ndarray:
    beta = np.zeros(X.shape[1])
    pen = lam * np.eye(X.shape[1])
    pen[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ beta, -30, 30)))
        g = X.T @ (p - y) + pen @ beta
        H = X.T @ ((p * (1 - p))[:, None] * X) + pen + 1e-9 * np.eye(len(beta))
        step = np.linalg.solve(H, g)
        beta = beta - step
        if np.max(np.abs(step)) < 1e-7:
            break
    return beta


def auc(y: np.ndarray, p: np.ndarray) -> float | None:
    pos, neg = p[y == 1], p[y == 0]
    if not len(pos) or not len(neg):
        return None
    ranks = np.argsort(np.argsort(np.concatenate([pos, neg]))) + 1.0
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def train_models(db: Session, today: date, username: str | None = "job") -> dict:
    """Train one candidate per disease that passes the gate. Never approves or deploys."""
    ln = fc.cfg("learning")
    s = fc.build_series(db, today)
    gate = sufficiency(db, today, s)
    out = {"gate": gate, "trained": []}
    if not gate["ok"]:
        out["status"] = "not enough local data"
        return out
    for d in gate["diseases_ready"]:
        Xs, ys, ts = [], [], []
        for (k, dd), y in s.data.items():
            if dd != d or fc.unit_level(k) == "lsgi":
                continue
            X, lab, tt = _learn_rows(y, event_weeks(y, ln), s, ln)
            Xs += X
            ys += lab
            ts += tt
        X, y, t = np.array(Xs), np.array(ys), np.array(ts)
        L = int(ln.get("label_horizon_weeks", 2))
        cut = 8 + int((len(s.weeks) - 8) * float(ln.get("train_fraction", 0.75)))
        tr, te = t < cut, t >= cut + L
        if y[tr].sum() < 3 or y[te].sum() < 1 or tr.sum() < 50:
            out["trained"].append({"disease": d, "skipped": "too few events in the train or test period"})
            continue
        mean, sd = X[tr].mean(0), X[tr].std(0)
        sd[sd < 1e-9] = 1.0
        Z = lambda a: np.hstack([np.ones((len(a), 1)), (a - mean) / sd])   # noqa: E731
        beta = _newton_logistic(Z(X[tr]), y[tr], float(ln.get("ridge", 1.0)))
        p = 1 / (1 + np.exp(-np.clip(Z(X[te]) @ beta, -30, 30)))
        thr = float(ln.get("decision_threshold", 0.5))
        yt, pred = y[te], p >= thr
        metrics = {"auc": auc(yt, p), "brier": round(float(np.mean((p - yt) ** 2)), 4),
                   "base_rate": round(float(yt.mean()), 4), "n_test": int(len(yt)), "n_test_events": int(yt.sum()),
                   "sensitivity": round(float((pred & (yt == 1)).sum() / yt.sum()), 3),
                   "ppv": round(float((pred & (yt == 1)).sum() / pred.sum()), 3) if pred.any() else None,
                   "threshold": thr}
        ver = (db.query(FcModel).filter_by(disease=d).count()) + 1
        row = FcModel(disease=d, version=ver, features=LEARN_FEATURES, train_start=s.weeks[8], train_end=s.weeks[cut],
                      n_weeks=len(s.weeks), n_events=gate["per_disease"][d]["events"], metrics=metrics,
                      coefficients={"intercept": float(beta[0]), "weights": [float(b) for b in beta[1:]],
                                    "mean": [float(m) for m in mean], "scale": [float(x) for x in sd]},
                      trained_by=username, status="candidate")
        db.add(row)
        db.flush()
        out["trained"].append({"disease": d, "model_id": row.id, "version": ver, "metrics": metrics})
    db.commit()
    out["status"] = "candidate models stored; the DSO must approve a version before its output appears"
    return out


def maybe_train(db: Session, today: date) -> dict:
    """Job step: check the gate; train only when it passes and no model was trained recently."""
    ln = fc.cfg("learning")
    recent = db.query(FcModel).filter(FcModel.trained_at >= datetime.utcnow() - timedelta(days=int(
        ln.get("retrain_after_days", 28)))).count()
    if recent:
        return {"status": "recently trained; nothing to do"}
    r = train_models(db, today)
    return {"status": r["status"], "diseases_ready": r["gate"]["diseases_ready"],
            "trained": [t for t in r["trained"] if "model_id" in t]}


def decide_model(db: Session, model_id: int, approve: bool, username: str, note: str) -> FcModel:
    row = db.get(FcModel, model_id)
    if row is None:
        raise LookupError("No such model.")
    if row.status not in ("candidate", "rejected") and approve:
        raise ValueError(f"A {row.status} model cannot be approved.")
    if approve and not row.metrics:
        raise ValueError("A model without test metrics cannot be approved.")
    if approve:
        for old in db.query(FcModel).filter_by(disease=row.disease, status="approved"):
            old.status = "retired"
    row.status = "approved" if approve else "rejected"
    row.decided_by, row.decided_at, row.note = username, datetime.utcnow(), note[:300]
    db.commit()
    return row


def learned_risk(db: Session, today: date) -> dict:
    """Output of APPROVED models only: chance of an event week in the next 2 weeks per unit. Experimental."""
    models = {m.disease: m for m in db.query(FcModel).filter_by(status="approved")}
    if not models:
        return {"rows": [], "note": "No learning model has been approved by the DSO, so nothing is shown."}
    ln, s, rows = fc.cfg("learning"), fc.build_series(db, today), []
    for (k, d), y in s.data.items():
        m = models.get(d)
        if not m or fc.unit_level(k) == "lsgi" or len(y) < 10:
            continue
        t = len(y) - 1
        ev = event_weeks(y, ln)
        ang_d = s.weeks[t] + timedelta(days=7)
        ang = 2 * math.pi * ang_d.timetuple().tm_yday / 365.25
        r = lambda a, b: float(np.mean([s.rain_at(i) for i in range(a, b + 1)]))   # noqa: E731
        x = np.array([math.sin(ang), math.cos(ang), math.log1p(y[t]), math.log1p(float(y[max(0, t - 3):t + 1].mean())),
                      math.log1p(float(y[t - 7:t + 1].sum())), math.log1p(r(t - 1, t)), math.log1p(r(t - 3, t - 2)),
                      float(ev[t])])
        c = m.coefficients
        z = c["intercept"] + float(np.dot((x - np.array(c["mean"])) / np.array(c["scale"]), c["weights"]))
        rows.append({"unit": k, "label": s.labels.get(k, k), "disease": d, "probability": round(1 / (1 + math.exp(-z)), 3),
                     "model_id": m.id, "version": m.version, "experimental": True})
    rows.sort(key=lambda r: -r["probability"])
    return {"rows": rows[:50], "note": "Approved learning models only. Experimental; for DSO and scientists."}
