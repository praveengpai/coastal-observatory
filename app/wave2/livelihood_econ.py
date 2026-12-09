"""X13 economics and equity: pure functions (no database). Cost of illness per episode, aggregation by ward / month
and equity strata, and a simple intervention cost-effectiveness calculator."""
from collections import defaultdict

from ..onehealth.common import suppress

DEFAULT_BANDS = ((0, 4, "0-4"), (5, 14, "5-14"), (15, 59, "15-59"), (60, 200, "60+"))


def age_band(age: int | None, bands=DEFAULT_BANDS) -> str:
    """Label of the age band holding `age`; 'unknown' when age is missing."""
    if age is None:
        return "unknown"
    for lo, hi, label in bands:
        if lo <= age <= hi:
            return label
    return "unknown"


def episode_cost(*, medical_rs=0, transport_rs=0, work_days=0, carer_days=0, daily_wage_rs=0.0,
                 carer_counts=True) -> dict:
    """Cost of one illness episode in rupees: direct medical + transport + lost wages (human-capital method).
    Lost days = own workdays lost plus (optionally) carer days. Negative or missing inputs count as 0."""
    medical, transport = max(medical_rs or 0, 0), max(transport_rs or 0, 0)
    days = max(work_days or 0, 0) + (max(carer_days or 0, 0) if carer_counts else 0)
    wages = round(days * max(daily_wage_rs or 0, 0), 2)
    return {"medical_rs": medical, "transport_rs": transport, "days_lost": days, "wages_rs": wages,
            "total_rs": round(medical + transport + wages, 2)}


def cost_effectiveness(*, programme_cost_rs: float, baseline_cases: float, reduction: float,
                       daly_per_case: float | None = None, saved_per_case_rs: float = 0.0) -> dict:
    """Simple intervention cost-effectiveness.

    cases_averted = baseline_cases * reduction (reduction 0..1). net_cost = programme cost minus the illness cost
    saved (saved_per_case_rs per case averted). Ratios are None when nothing is averted. DALYs averted use the
    per-case weight (placeholder values live in the placeholder JSON)."""
    if programme_cost_rs < 0 or baseline_cases < 0 or not 0 <= reduction <= 1:
        raise ValueError("cost and cases must be >= 0 and reduction between 0 and 1")
    averted = baseline_cases * reduction
    net = programme_cost_rs - averted * max(saved_per_case_rs, 0)
    dalys = averted * daly_per_case if daly_per_case is not None else None
    return {"cases_averted": round(averted, 3), "net_cost_rs": round(net, 2),
            "cost_per_case_averted_rs": round(net / averted, 2) if averted > 0 else None,
            "dalys_averted": round(dalys, 4) if dalys is not None else None,
            "cost_per_daly_averted_rs": round(net / dalys, 2) if dalys and dalys > 0 else None,
            "gross_cost_per_case_averted_rs": round(programme_cost_rs / averted, 2) if averted > 0 else None}


def _blank():
    return {"episodes": 0, "days_lost": 0, "medical_rs": 0, "transport_rs": 0, "wages_rs": 0.0, "total_rs": 0.0}


def _add(acc: dict, e: dict) -> None:
    acc["episodes"] += 1
    for k in ("days_lost", "medical_rs", "transport_rs", "wages_rs", "total_rs"):
        acc[k] += e[k]


def _finish(acc: dict, pii: bool) -> dict:
    """Round, add means, and hide small cells (1-4 episodes) from roles without names."""
    n = acc["episodes"]
    out = dict(acc)
    out["wages_rs"], out["total_rs"] = round(acc["wages_rs"], 2), round(acc["total_rs"], 2)
    out["mean_days_lost"] = round(acc["days_lost"] / n, 2) if n else None
    out["mean_cost_rs"] = round(acc["total_rs"] / n, 2) if n else None
    if suppress(n, pii) is None and n:
        for k in ("episodes", "days_lost", "medical_rs", "transport_rs", "wages_rs", "total_rs",
                  "mean_days_lost", "mean_cost_rs"):
            out[k] = None
        out["suppressed"] = True
    return out


def aggregate(episodes: list[dict], pii: bool) -> dict:
    """episodes: dicts with ward_id, month, costs (from episode_cost) and strata keys (fishing_hh, ration_colour,
    sex, age_band, social_group; None or 'unknown' when not recorded).
    Returns overall, by_ward_month and by_stratum (a row per dimension and group). A dimension where no episode
    has a recorded value is flagged collected=False."""
    overall, wm, strata = _blank(), defaultdict(_blank), defaultdict(_blank)
    dims = ("fishing_hh", "ration_colour", "sex", "age_band", "social_group")
    seen = {d: False for d in dims}
    for e in episodes:
        _add(overall, e)
        _add(wm[(e.get("ward_id"), e.get("month"))], e)
        for d in dims:
            v = e.get(d)
            if v in (None, "", "unknown"):
                v = "not recorded"
            else:
                seen[d] = True
            if isinstance(v, bool):
                v = "yes" if v else "no"
            _add(strata[(d, v)], e)
    by_wm = [{"ward_id": w, "month": m, **_finish(a, pii)} for (w, m), a in sorted(wm.items(), key=lambda x: (str(x[0][0]), str(x[0][1])))]
    by_stratum = [{"dimension": d, "group": g, "collected": seen[d], **_finish(a, pii)}
                  for (d, g), a in sorted(strata.items())]
    return {"overall": _finish(overall, True), "by_ward_month": by_wm, "by_stratum": by_stratum}
