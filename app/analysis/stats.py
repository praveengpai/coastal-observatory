"""Pure-numpy statistics for the analysis engine (no scipy).

All public functions return plain Python types (JSON-serialisable); NaN/inf become None.
"""
from __future__ import annotations

import math

import numpy as np

# --------------------------------------------------------------------------- helpers


def _f(x, dp=None):
    """float or None (NaN/inf -> None), optionally rounded to dp places."""
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, dp) if dp is not None else x


def _sig(x, sig=4):
    """Round to `sig` significant figures (for p-values)."""
    x = _f(x)
    if x is None:
        return None
    if x == 0:
        return 0.0
    return float(f"{x:.{sig}g}")


def _exp(x):
    x = float(x)
    if x > 700:
        return float("inf")
    if x < -700:
        return 0.0
    return math.exp(x)


# --------------------------------------------------------------------------- distributions


def norm_cdf(z):
    return 0.5 * math.erfc(-float(z) / math.sqrt(2.0))


def norm_sf_two_sided(z):
    return math.erfc(abs(float(z)) / math.sqrt(2.0))


def _gser(a, x):
    gln = math.lgamma(a)
    ap = a
    s = d = 1.0 / a
    for _ in range(1000):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * 1e-15:
            break
    return s * math.exp(-x + a * math.log(x) - gln)  # P(a, x)


def _gcf(a, x):
    gln = math.lgamma(a)
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - gln) * h  # Q(a, x)


def chi2_sf(x, dof):
    """Upper tail of the chi-square distribution."""
    x = float(x)
    if dof <= 0:
        return float("nan")
    if x <= 0:
        return 1.0
    a, xx = dof / 2.0, x / 2.0
    if xx < a + 1.0:
        return max(0.0, min(1.0, 1.0 - _gser(a, xx)))
    return max(0.0, min(1.0, _gcf(a, xx)))


# --------------------------------------------------------------------------- proportions & 2x2


def wilson(k, n, z=1.96):
    k, n = int(k), int(n)
    if n <= 0:
        return {"k": k, "n": n, "pct": None, "lo": None, "hi": None}
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    lo = max(0.0, centre - half)
    hi = min(1.0, centre + half)
    return {"k": k, "n": n, "pct": round(100 * p, 1), "lo": round(100 * lo, 1), "hi": round(100 * hi, 1)}


def _log_choose(n, k):
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def fisher_exact(a, b, c, d):
    """Two-sided Fisher exact p (sum of tables with probability <= observed)."""
    a, b, c, d = int(a), int(b), int(c), int(d)
    r1, r2, c1 = a + b, c + d, a + c
    n = r1 + r2
    if n == 0:
        return None
    lo, hi = max(0, c1 - r2), min(r1, c1)
    denom = _log_choose(n, c1)
    logp = {x: _log_choose(r1, x) + _log_choose(r2, c1 - x) - denom for x in range(lo, hi + 1)}
    pobs = math.exp(logp[a])
    tot = sum(math.exp(lp) for lp in logp.values() if math.exp(lp) <= pobs * (1 + 1e-7))
    return _sig(min(1.0, tot))


def chi2_contingency(table):
    t = np.asarray(table, dtype=float)
    if t.ndim != 2:
        return None
    t = t[t.sum(axis=1) > 0][:, t.sum(axis=0) > 0] if t.size else t
    if t.ndim != 2 or t.shape[0] < 2 or t.shape[1] < 2:
        return None
    n = t.sum()
    exp = np.outer(t.sum(axis=1), t.sum(axis=0)) / n
    chi2 = float(((t - exp) ** 2 / exp).sum())
    dof = (t.shape[0] - 1) * (t.shape[1] - 1)
    v = math.sqrt(chi2 / (n * min(t.shape[0] - 1, t.shape[1] - 1)))
    return {"chi2": _f(chi2, 4), "dof": int(dof), "p": _sig(chi2_sf(chi2, dof)), "cramers_v": _f(v, 4)}


def two_by_two(a, b, c, d):
    a, b, c, d = int(a), int(b), int(c), int(d)
    if min(a + b, c + d, a + c, b + d) == 0:
        return None
    n = a + b + c + d
    risk_e = a / (a + b)
    risk_u = c / (c + d)
    zero = 0 in (a, b, c, d)
    # odds ratio (Woolf, Haldane when any zero cell)
    A, B, C, D = (a + 0.5, b + 0.5, c + 0.5, d + 0.5) if zero else (a, b, c, d)
    orr = (A * D) / (B * C)
    se_or = math.sqrt(1 / A + 1 / B + 1 / C + 1 / D)
    or_ci = [_f(orr * _exp(-1.96 * se_or), 3), _f(orr * _exp(1.96 * se_or), 3)]
    # risk ratio (Katz; +0.5 correction if a or c is zero)
    if a == 0 or c == 0:
        a2, b2, c2, d2 = a + 0.5, b + 0.5, c + 0.5, d + 0.5
    else:
        a2, b2, c2, d2 = a, b, c, d
    rr = (a2 / (a2 + b2)) / (c2 / (c2 + d2))
    se_rr = math.sqrt(1 / a2 - 1 / (a2 + b2) + 1 / c2 - 1 / (c2 + d2))
    rr_ci = [_f(rr * _exp(-1.96 * se_rr), 3), _f(rr * _exp(1.96 * se_rr), 3)]
    paf = None
    if (a + c) > 0 and rr > 0:
        paf = (a / (a + c)) * (rr - 1) / rr if rr > 1 else 0.0
    exp_cells = [(a + b) * (a + c) / n, (a + b) * (b + d) / n, (c + d) * (a + c) / n, (c + d) * (b + d) / n]
    return {
        "a": a, "b": b, "c": c, "d": d,
        "risk_exposed": _f(risk_e, 4), "risk_unexposed": _f(risk_u, 4),
        "rr": _f(rr, 3), "rr_ci": rr_ci,
        "or": _f(orr, 3), "or_ci": or_ci,
        "p": fisher_exact(a, b, c, d),
        "paf": _f(paf, 4),
        "small": bool(any(e < 5 for e in exp_cells)),
    }


def bh_adjust(pvals):
    """Benjamini-Hochberg adjusted p-values, order preserved, None kept as None."""
    idx = [i for i, p in enumerate(pvals) if p is not None and not (isinstance(p, float) and math.isnan(p))]
    out = [None] * len(pvals)
    m = len(idx)
    if m == 0:
        return out
    order = sorted(idx, key=lambda i: pvals[i])
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, pvals[i] * m / rank)
        out[i] = _f(min(1.0, prev), 4)
    return out


# --------------------------------------------------------------------------- AUC


def _avg_ranks(x):
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    xs = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    return ranks


def auc(y, p):
    y = np.asarray(y, dtype=float)
    p = np.asarray(p, dtype=float)
    n1 = int((y == 1).sum())
    n0 = int((y == 0).sum())
    if n1 == 0 or n0 == 0:
        return None
    r = _avg_ranks(p)
    u = r[y == 1].sum() - n1 * (n1 + 1) / 2.0
    return _f(u / (n1 * n0), 4)


# --------------------------------------------------------------------------- GLM


def _not_fitted(reason, n, events):
    return {"fitted": False, "reason": reason, "n": n, "events": events}


def _loglik(family, y, mu):
    if family == "logistic":
        mu = np.clip(mu, 1e-12, 1 - 1e-12)
        return float((y * np.log(mu) + (1 - y) * np.log(1 - mu)).sum())
    lg = np.array([math.lgamma(v + 1) for v in y])
    return float((y * np.log(np.clip(mu, 1e-300, None)) - mu - lg).sum())


def fit_glm(X, y, names, family="logistic", firth=False, offset=None, max_iter=100):
    if family not in ("logistic", "poisson", "linear"):
        raise ValueError(f"unknown family: {family}")
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    y = np.asarray(y, dtype=float).ravel()
    names = list(names)
    off = np.zeros(len(y)) if offset is None else np.asarray(offset, dtype=float).ravel()
    ok = np.isfinite(X).all(axis=1) & np.isfinite(y) & np.isfinite(off)
    X, y, off = X[ok], y[ok], off[ok]
    n = int(len(y))
    warnings = []
    events = int(round(y.sum())) if family in ("logistic", "poisson") else None

    # drop constant columns
    keep = []
    for j in range(X.shape[1]):
        if n > 0 and np.ptp(X[:, j]) == 0:
            warnings.append(f"dropped constant: {names[j]}")
        else:
            keep.append(j)
    X = X[:, keep]
    names = [names[j] for j in keep]
    k = X.shape[1]

    if n < k + 2:
        return _not_fitted(f"too few observations (n={n}) for {k} predictors", n, events)
    if np.ptp(y) == 0:
        return _not_fitted("outcome has no variation", n, events)
    if family == "logistic" and not np.isin(y, (0.0, 1.0)).all():
        return _not_fitted("logistic outcome must be 0/1", n, events)
    if family == "poisson" and (y < 0).any():
        return _not_fitted("poisson outcome must be non-negative", n, events)
    if firth and family != "logistic":
        warnings.append("firth ignored: logistic only")
        firth = False

    Xd = np.column_stack([np.ones(n), X])
    p = Xd.shape[1]
    if np.linalg.matrix_rank(Xd) < p:
        return _not_fitted("design matrix is singular", n, events)

    converged = True
    if family == "linear":
        yy = y - off
        try:
            xtx_inv = np.linalg.inv(Xd.T @ Xd)
        except np.linalg.LinAlgError:
            return _not_fitted("design matrix is singular", n, events)
        beta = xtx_inv @ Xd.T @ yy
        mu = Xd @ beta + off
        rss = float(((y - mu) ** 2).sum())
        dfr = n - p
        if dfr <= 0:
            return _not_fitted("no residual degrees of freedom", n, events)
        sigma2 = rss / dfr
        cov = sigma2 * xtx_inv
    else:
        inv_link = (lambda e: 1 / (1 + np.exp(-np.clip(e, -35, 35)))) if family == "logistic" \
            else (lambda e: np.exp(np.clip(e, -30, 30)))

        def penalised(b):
            mu_ = inv_link(Xd @ b + off)
            ll = _loglik(family, y, mu_)
            if firth:
                w_ = mu_ * (1 - mu_)
                sign, logdet = np.linalg.slogdet((Xd * w_[:, None]).T @ Xd)
                if sign > 0:
                    ll += 0.5 * logdet
                else:
                    ll = -np.inf
            return ll

        if family == "logistic":
            mu0 = (y + 0.5) / 2.0
            eta = np.log(mu0 / (1 - mu0))
        else:
            mu0 = (y + y.mean()) / 2.0 + 1e-3
            eta = np.log(mu0)
        beta = np.zeros(p)
        converged = False
        if firth:
            beta = np.zeros(p)
        else:
            # IRLS
            for _ in range(max_iter):
                mu = inv_link(eta)
                if family == "logistic":
                    w = np.clip(mu * (1 - mu), 1e-10, None)
                else:
                    w = np.clip(mu, 1e-10, None)
                zz = eta - off + (y - mu) / w
                try:
                    new = np.linalg.solve((Xd * w[:, None]).T @ Xd, (Xd * w[:, None]).T @ zz)
                except np.linalg.LinAlgError:
                    return _not_fitted("design matrix is singular", n, events)
                delta = np.max(np.abs(new - beta))
                beta = new
                eta = Xd @ beta + off
                if delta < 1e-9:
                    converged = True
                    break
        if firth:
            cur = penalised(beta)
            for _ in range(max_iter):
                mu = inv_link(Xd @ beta + off)
                w = np.clip(mu * (1 - mu), 1e-12, None)
                info = (Xd * w[:, None]).T @ Xd
                try:
                    info_inv = np.linalg.inv(info)
                except np.linalg.LinAlgError:
                    return _not_fitted("design matrix is singular", n, events)
                h = w * np.einsum("ij,jk,ik->i", Xd, info_inv, Xd)
                score = Xd.T @ (y - mu + h * (0.5 - mu))
                step = info_inv @ score
                mx = np.max(np.abs(step))
                if mx > 5:
                    step *= 5 / mx
                t = 1.0
                for _h in range(30):
                    cand = beta + t * step
                    val = penalised(cand)
                    if val >= cur - 1e-12:
                        break
                    t /= 2
                else:
                    cand, val = beta, cur
                moved = np.max(np.abs(cand - beta))
                beta, cur = cand, val
                if moved < 1e-9 and np.max(np.abs(score)) < 1e-6:
                    converged = True
                    break
                if moved < 1e-10:
                    converged = True
                    break
        mu = inv_link(Xd @ beta + off)
        w = np.clip(mu * (1 - mu) if family == "logistic" else mu, 1e-12, None)
        try:
            cov = np.linalg.inv((Xd * w[:, None]).T @ Xd)
        except np.linalg.LinAlgError:
            return _not_fitted("information matrix is singular", n, events)

    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    if not np.isfinite(beta).all() or not np.isfinite(se).all():
        return _not_fitted("non-finite estimates", n, events)

    # warnings
    if family == "logistic":
        if not firth and (not converged or np.max(np.abs(beta)) > 15):
            warnings.append("possible separation: use Firth")
        elif not converged:
            warnings.append("did not converge")
        epp_events = min(events, n - events)
    else:
        if not converged:
            warnings.append("did not converge")
        epp_events = events
    if family != "linear" and k > 0 and epp_events / k < 10:
        warnings.append(f"low events per predictor ({epp_events}/{k} < 10)")

    effect_name = {"logistic": "OR", "poisson": "IRR", "linear": "beta"}[family]
    term_names = ["(Intercept)"] + names
    terms = []
    for nm, b, s in zip(term_names, beta, se):
        z = b / s if s > 0 else float("nan")
        lo, hi = b - 1.96 * s, b + 1.96 * s
        if family == "linear":
            eff, ci = b, [lo, hi]
        else:
            eff, ci = _exp(b), [_exp(lo), _exp(hi)]
        terms.append({
            "term": nm, "coef": _f(b, 4), "se": _f(s, 4), "z": _f(z, 3),
            "p": _sig(norm_sf_two_sided(z)) if not math.isnan(z) else None,
            "effect": _f(eff, 3), "ci": [_f(ci[0], 3), _f(ci[1], 3)],
            "effect_name": effect_name if nm != "(Intercept)" or family == "linear" else "baseline " + ("odds" if family == "logistic" else "rate"),
        })

    fit = {}
    if family == "linear":
        tss = float(((y - off - (y - off).mean()) ** 2).sum())
        r2 = 1 - rss / tss if tss > 0 else float("nan")
        fit = {
            "r2": _f(r2, 4),
            "adj_r2": _f(1 - (1 - r2) * (n - 1) / (n - p), 4),
            "aic": _f(n * math.log(2 * math.pi * rss / n) + n + 2 * (p + 1), 2) if rss > 0 else None,
        }
    else:
        ll = _loglik(family, y, mu)
        if family == "logistic":
            pbar = y.mean()
            ll0 = _loglik("logistic", y, np.full(n, pbar))
            fit = {
                "aic": _f(-2 * ll + 2 * p, 2),
                "deviance": _f(-2 * ll, 2),
                "pseudo_r2": _f(1 - ll / ll0, 4),
                "auc": auc(y, mu),
            }
        else:
            mu_safe = np.clip(mu, 1e-300, None)
            with np.errstate(divide="ignore", invalid="ignore"):
                term = np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu_safe), 0.0)
            dev = float(2 * (term - (y - mu)).sum())
            mu0 = np.full(n, y.sum() / np.exp(off).sum()) * np.exp(off)
            ll0 = _loglik("poisson", y, mu0)
            disp = float((((y - mu) ** 2) / mu_safe).sum() / (n - p)) if n > p else float("nan")
            fit = {
                "aic": _f(-2 * ll + 2 * p, 2),
                "deviance": _f(dev, 2),
                "pseudo_r2": _f(1 - ll / ll0, 4),
                "dispersion": _f(disp, 3),
            }
            if not math.isnan(disp) and disp > 1.5:
                warnings.append("overdispersed: treat CIs as too narrow")

    return {
        "fitted": True, "family": family, "n": n, "events": events,
        "converged": bool(converged), "terms": terms, "fit": fit, "warnings": warnings,
    }


# --------------------------------------------------------------------------- trend


def mann_kendall(values):
    pts = [(i, float(v)) for i, v in enumerate(values)
           if v is not None and not (isinstance(v, float) and math.isnan(v))]
    n = len(pts)
    if n < 4:
        return {"n": n, "s": None, "tau": None, "z": None, "p": None, "sen_slope": None,
                "direction": "too few points"}
    pos = np.array([p[0] for p in pts], dtype=float)
    x = np.array([p[1] for p in pts])
    iu = np.triu_indices(n, k=1)
    diff = x[iu[1]] - x[iu[0]]
    s = int(np.sign(diff).sum())
    _, counts = np.unique(x, return_counts=True)
    var = (n * (n - 1) * (2 * n + 5) - sum(int(t) * (int(t) - 1) * (2 * int(t) + 5) for t in counts if t > 1)) / 18.0
    if var <= 0:
        z = 0.0
    elif s > 0:
        z = (s - 1) / math.sqrt(var)
    elif s < 0:
        z = (s + 1) / math.sqrt(var)
    else:
        z = 0.0
    p = norm_sf_two_sided(z)
    slopes = diff / (pos[iu[1]] - pos[iu[0]])
    tau = s / (n * (n - 1) / 2.0)
    direction = "no trend"
    if p < 0.05:
        direction = "rising" if s > 0 else "falling"
    return {"n": n, "s": s, "tau": _f(tau, 4), "z": _f(z, 3), "p": _sig(p),
            "sen_slope": _f(float(np.median(slopes)), 4), "direction": direction}


# --------------------------------------------------------------------------- spatial


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _dist_matrix(coords):
    n = len(coords)
    d = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            d[i, j] = d[j, i] = haversine_km(coords[i][0], coords[i][1], coords[j][0], coords[j][1])
    return d


def distance_weights(coords, band_km=None):
    """Binary (n,n) weights, zero diagonal. Default band = max nearest-neighbour distance."""
    n = len(coords)
    w = np.zeros((n, n))
    if n < 2:
        return w
    d = _dist_matrix(coords)
    if band_km is None:
        dd = d + np.diag(np.full(n, np.inf))
        band_km = float(dd.min(axis=1).max())
    w = (d <= band_km + 1e-9).astype(float)
    np.fill_diagonal(w, 0.0)
    return w


def morans_i(values, W):
    x = np.asarray(values, dtype=float)
    W = np.asarray(W, dtype=float)
    n = len(x)
    if n < 3:
        return None
    z = x - x.mean()
    m2 = float((z ** 2).sum())
    s0 = float(W.sum())
    if m2 == 0 or s0 == 0:
        return None
    i_stat = (n / s0) * float(z @ W @ z) / m2
    e = -1.0 / (n - 1)
    s1 = 0.5 * float(((W + W.T) ** 2).sum())
    s2 = float(((W.sum(axis=1) + W.sum(axis=0)) ** 2).sum())
    var = (n * n * s1 - n * s2 + 3 * s0 * s0) / (s0 * s0 * (n * n - 1)) - e * e
    if var <= 0:
        return {"I": _f(i_stat, 4), "expected": _f(e, 4), "z": None, "p": None}
    zs = (i_stat - e) / math.sqrt(var)
    return {"I": _f(i_stat, 4), "expected": _f(e, 4), "z": _f(zs, 3), "p": _sig(norm_sf_two_sided(zs))}


def _gi_class(z, p):
    if z is None or p is None:
        return "ns"
    if p < 0.01:
        lvl = "99"
    elif p < 0.05:
        lvl = "95"
    elif p < 0.10:
        lvl = "90"
    else:
        return "ns"
    return ("hot" if z > 0 else "cold") + lvl


def getis_ord_gi_star(values, W):
    x = np.asarray(values, dtype=float)
    n = len(x)
    w = np.array(W, dtype=float)
    np.fill_diagonal(w, 1.0)
    xbar = x.mean()
    s = math.sqrt(max(0.0, float((x ** 2).mean() - xbar ** 2)))
    out = []
    for i in range(n):
        wi = float(w[i].sum())
        s1 = float((w[i] ** 2).sum())
        den = s * math.sqrt(max(0.0, (n * s1 - wi * wi) / (n - 1))) if n > 1 else 0.0
        if den <= 0:
            out.append({"z": None, "p": None, "class": "ns"})
            continue
        z = (float(w[i] @ x) - xbar * wi) / den
        p = norm_sf_two_sided(z)
        out.append({"z": _f(z, 3), "p": _sig(p), "class": _gi_class(z, p)})
    return out


# --------------------------------------------------------------------------- descriptive


def _clean(values):
    out = []
    for v in values:
        if v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if not math.isnan(v):
            out.append(v)
    return out


def quantiles(values, qs=(0.5, 0.9)):
    v = _clean(values)
    if not v:
        return [None for _ in qs]
    return [_f(q, 4) for q in np.quantile(np.array(v), list(qs))]


def summary(values):
    v = _clean(values)
    if not v:
        return {"n": 0, "mean": None, "median": None, "p90": None, "min": None, "max": None}
    a = np.array(v)
    return {"n": len(v), "mean": _f(a.mean(), 4), "median": _f(np.median(a), 4),
            "p90": _f(np.quantile(a, 0.9), 4), "min": _f(a.min(), 4), "max": _f(a.max(), 4)}
