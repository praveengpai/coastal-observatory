"""Risk map: household, ward, cluster and context layers built from the analysis frame (docs/RISK_MAP.md).

Pure functions on the de-identified analysis frame (app/analysis/dataset.py) plus a few context rows, so the same
code serves field data, the sample dataset and the tests. Nothing here writes to the database.

Privacy tiers (decided by role in app/ext_geo_map.py):
  exact      household points at their recorded GPS position, with the household code (roles that already see
             named household data). Names, phones and house names are never part of the map.
  jitter     household points displaced 100-300 m in a fixed random direction (donut geomasking), no household
             code. The displacement is keyed on a server secret, so it is stable between visits and cannot be
             averaged away by reloading.
  aggregate  no household points at all: ward areas and 250 m cells only, and any area with fewer than
             MIN_CELL households shows no rates (small-number suppression).
"""
from __future__ import annotations

import hashlib
import hmac
import math
from collections import defaultdict

from . import reports, stats

TIERS = ("exact", "jitter", "aggregate")
MIN_CELL = 5                   # aggregate tier: areas with fewer households show counts only, no rates
JITTER_M = (100.0, 300.0)      # donut geomask, metres
CELL_KM = 0.25                 # cluster grid
HULL_PAD_M = 120.0             # ward areas are padded outwards so their edges do not sit on a house

# Things a household can be exposed to (all yes/no columns of the frame), in the order shown on the map.
EXPOSURES = [
    ("septic_lt10", "Septic tank < 10 m from water source"),
    ("septic_flooded", "Septic tank floods"),
    ("flooded", "House or compound floods"),
    ("stagnant_water", "Stagnant water near house"),
    ("well_unprotected", "Well not fully protected"),
    ("tank_never_cleaned", "Tank or well never cleaned"),
    ("garbage_unsafe", "Garbage dumped elsewhere"),
    ("open_defecation", "Open defecation in household"),
    ("water_unacceptable", "Water has colour, taste or smell"),
    ("no_treatment", "Drinking water not treated"),
]
EXPOSURE_LABEL = dict(EXPOSURES)
ILLNESS = [("ill_2wk", "Any illness"), ("fever", "Fever"), ("diarrhoea", "Diarrhoea"), ("vomiting", "Vomiting"),
           ("jaundice", "Jaundice")]
# What the map can colour households and cells by. Each key is a yes/no value per household.
COLOUR_BY = {
    "risk": "Household risk level",
    "ill_2wk": "Any illness, past 2 weeks",
    "fever": "Fever, past 2 weeks",
    "diarrhoea": "Diarrhoea, past 2 weeks",
    "water": "Water sample status",
    "exposures": "Number of exposures",
    **{k: v for k, v in EXPOSURES},
}
CLUSTER_OUTCOMES = ["ill_2wk", "fever", "diarrhoea", "ecoli_pos", "contaminated", "septic_lt10", "flooded",
                    "stagnant_water", "exposed_any"]
CLUSTER_LABEL = {"exposed_any": "Any environmental exposure", "ill_2wk": "Any illness, past 2 weeks",
                 "fever": "Fever, past 2 weeks", "diarrhoea": "Diarrhoea, past 2 weeks",
                 "ecoli_pos": "E. coli detected", "contaminated": "Contaminated water (E. coli or Vibrio)",
                 **{k: v for k, v in EXPOSURES}}


# ------------------------------------------------------------------ geometry helpers

def _m_per_deg(lat: float) -> tuple[float, float]:
    return 111_320.0, 111_320.0 * max(math.cos(math.radians(lat)), 0.05)


def jitter(key: str, lat: float, lon: float, secret: str) -> tuple[float, float]:
    """Deterministic donut geomask: move the point 100-300 m in a direction fixed by HMAC(secret, key)."""
    h = hmac.new(secret.encode(), key.encode(), hashlib.sha256).digest()
    a = int.from_bytes(h[:4], "big") / 2 ** 32 * 2 * math.pi
    u = int.from_bytes(h[4:8], "big") / 2 ** 32
    lo, hi = JITTER_M
    r = math.sqrt(lo ** 2 + u * (hi ** 2 - lo ** 2))          # uniform over the annulus area
    my, mx = _m_per_deg(lat)
    return round(lat + r * math.cos(a) / my, 5), round(lon + r * math.sin(a) / mx, 5)


def convex_hull(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Monotone chain hull of (lat, lon) points, counter-clockwise, no repeated first point."""
    p = sorted(set(pts), key=lambda t: (t[1], t[0]))
    if len(p) <= 2:
        return p

    def cross(o, a, b):
        return (a[1] - o[1]) * (b[0] - o[0]) - (a[0] - o[0]) * (b[1] - o[1])
    lower, upper = [], []
    for q in p:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in reversed(p):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    return lower[:-1] + upper[:-1]


def area_polygon(pts: list[tuple[float, float]], pad_m: float = HULL_PAD_M) -> list[list[float]]:
    """An approximate area around a set of points: the padded convex hull, or a circle for 1-2 points."""
    if not pts:
        return []
    clat = sum(p[0] for p in pts) / len(pts)
    clon = sum(p[1] for p in pts) / len(pts)
    my, mx = _m_per_deg(clat)
    hull = convex_hull(pts)
    if len(hull) < 3:
        r = pad_m + max((math.hypot((p[0] - clat) * my, (p[1] - clon) * mx) for p in pts), default=0)
        return [[round(clat + r * math.cos(t) / my, 5), round(clon + r * math.sin(t) / mx, 5)]
                for t in (2 * math.pi * i / 16 for i in range(16))]
    out = []
    for lat, lon in hull:
        dy, dx = (lat - clat) * my, (lon - clon) * mx
        d = math.hypot(dy, dx) or 1.0
        out.append([round(lat + dy / d * pad_m / my, 5), round(lon + dx / d * pad_m / mx, 5)])
    return out


# ------------------------------------------------------------------ household-level values

def _exposures(r: dict) -> list[str]:
    out = [k for k, _ in EXPOSURES if k != "no_treatment" and r.get(k)]
    if r.get("treat_any") is False:
        out.append("no_treatment")
    return out


def water_status(r: dict) -> str:
    if not r.get("sampled"):
        return "not_sampled"
    if not r.get("tested"):
        return "awaiting_lab"
    return r.get("ecoli_risk") or "untested"


def household_score(r: dict) -> float | None:
    """0-100 on the same weights as the ward scorecard (reports.wards), for one household."""
    parts = [(r.get("ecoli_pos"), .35), (r.get("ecoli_high"), .2), (r.get("ill_2wk"), .25),
             (r.get("septic_lt10"), .1), (r.get("flooded"), .1)]
    wsum = sum(w for v, w in parts if v is not None)
    if not wsum:
        return None
    return round(100 * sum(w for v, w in parts if v) / wsum, 1)


def _level(score):
    return None if score is None else reports._level(score)


def enrich(rows: list[dict]) -> list[dict]:
    """Add map-only values to (copies of) frame rows."""
    out = []
    for r in rows:
        r = dict(r)
        ex = _exposures(r)
        r["exposures"] = ex
        r["n_exposures"] = len(ex)
        r["no_treatment"] = None if r.get("treat_any") is None else not r["treat_any"]
        answered = any(r.get(k) is not None for k, _ in EXPOSURES if k != "no_treatment") or r["no_treatment"] is not None
        r["exposed_any"] = (len(ex) > 0) if answered else None
        r["water_status"] = water_status(r)
        r["score"] = household_score(r)
        r["level"] = _level(r["score"])
        out.append(r)
    return out


# ------------------------------------------------------------------ layers

def household_points(rows: list[dict], tier: str, secret: str, exact: dict | None = None) -> list[dict]:
    if tier == "aggregate":
        return []
    pts = []
    for i, r in enumerate(rows):
        lat, lon = r.get("lat"), r.get("lon")
        if tier == "exact" and exact and r["hh"] in exact:
            lat, lon = exact[r["hh"]]
        if lat is None or lon is None:
            continue
        if tier == "jitter":
            lat, lon = jitter(r["hh"], lat, lon, secret)
        p = {"id": r["hh"] if tier == "exact" else f"p{i + 1}", "lat": round(lat, 5), "lon": round(lon, 5),
             "ward_id": r.get("ward_id"), "ward": r.get("ward"), "level": r["level"], "score": r["score"],
             "exposures": r["exposures"], "water": r["water_status"], "tds_band": r.get("tds_band"),
             "survey_date": r.get("survey_date") if tier == "exact" else (r.get("week") or None),
             **{k: r.get(k) for k, _ in ILLNESS}}
        if tier == "exact":
            p["ill_count"] = r.get("ill_count")
            p["ecoli_cfu"] = r.get("ecoli_cfu")
            p["tds"] = r.get("tds")
        pts.append(p)
    return pts


def _suppress(d: dict, n: int, tier: str, keys) -> dict:
    if tier == "aggregate" and n < MIN_CELL:
        for k in keys:
            if k in d:
                d[k] = None
        d["suppressed"] = True
    return d


def ward_areas(rows: list[dict], tier: str) -> list[dict]:
    """Ward scorecard rows (reports.wards) with an approximate area drawn around the ward's surveyed houses."""
    card = reports.wards(rows)["rows"]
    by_ward = defaultdict(list)
    for r in rows:
        by_ward[r.get("ward_id")].append(r)
    out = []
    for w in card:
        grp = by_ward.get(w["ward_id"], [])
        # 3-decimal positions (about 110 m) so the area outline never traces a single house
        pts = [(round(r["lat"], 3), round(r["lon"], 3)) for r in grp if r.get("lat") is not None and r.get("lon") is not None]
        exp = defaultdict(int)
        for r in grp:
            for e in r["exposures"]:
                exp[e] += 1
        fever = reports._pct(grp, "fever")["pct"]
        top = sorted(exp.items(), key=lambda x: -x[1])[:3]
        d = {**w, "fever_pct": fever, "polygon": area_polygon(pts), "located": len(pts),
             "awaiting_lab": sum(1 for r in grp if r.get("sampled") and not r.get("tested")),
             "ill_n": sum(1 for r in grp if r.get("ill_2wk")),
             "top_exposures": [{"key": k, "label": EXPOSURE_LABEL[k], "n": c,
                                "pct": round(100 * c / len(grp), 1)} for k, c in top]}
        rate_keys = ("ecoli_pos_pct", "ecoli_high_pct", "ill_pct", "diarrhoea_pct", "septic_lt10_pct", "flooded_pct",
                     "tds_high_pct", "fever_pct", "score", "level", "ill_n", "top_exposures", "workdays_lost")
        out.append(_suppress(d, w["n"], tier, rate_keys))
    return out


def clusters(rows: list[dict], outcome: str, tier: str, cell_km: float = CELL_KM) -> dict:
    """Local Getis-Ord Gi* hot and cold spots of `outcome` on a regular grid, plus global Moran's I."""
    if outcome not in CLUSTER_LABEL:
        raise ValueError("Unknown cluster outcome.")
    pts = [r for r in rows if r.get(outcome) is not None and r.get("lat") is not None and r.get("lon") is not None]
    if not pts:
        return {"outcome": outcome, "label": CLUSTER_LABEL[outcome], "cells": [], "n": 0, "moran": None,
                "summary": "No households with both a location and an answer for this yet.", "cell_m": int(cell_km * 1000)}
    lat0 = sum(r["lat"] for r in pts) / len(pts)
    dlat = cell_km / 111.32
    dlon = cell_km / (111.32 * max(math.cos(math.radians(lat0)), 0.05))
    cells = defaultdict(list)
    for r in pts:
        cells[(math.floor(r["lat"] / dlat), math.floor(r["lon"] / dlon))].append(r)
    items = []
    for (i, j), grp in cells.items():
        k = sum(1 for r in grp if r[outcome])
        items.append({"id": f"{i}:{j}", "bounds": [[round(i * dlat, 5), round(j * dlon, 5)],
                                                   [round((i + 1) * dlat, 5), round((j + 1) * dlon, 5)]],
                      "lat": (i + .5) * dlat, "lon": (j + .5) * dlon, "n": len(grp), "k": k,
                      "rate": round(100 * k / len(grp), 1),
                      "wards": sorted({r.get("ward") for r in grp if r.get("ward")})})
    moran = None
    if len(items) >= 3:
        W = stats.distance_weights([(a["lat"], a["lon"]) for a in items], band_km=cell_km * 1.5)
        if W.sum() == 0:
            W = stats.distance_weights([(a["lat"], a["lon"]) for a in items])
        rates = [a["rate"] for a in items]
        moran = stats.morans_i(rates, W)
        for a, g in zip(items, stats.getis_ord_gi_star(rates, W)):
            a.update(gi_z=g["z"], gi_p=g["p"], cls=g["class"])
    for a in items:
        a.setdefault("gi_z", None)
        a.setdefault("gi_p", None)
        a.setdefault("cls", "ns")
        a.pop("lat")
        a.pop("lon")
        if tier == "aggregate" and a["n"] < MIN_CELL:      # too few houses to show a rate in this cell
            a.update(k=None, rate=None, suppressed=True)
            if a["cls"] != "ns":
                a["cls"] = "ns"
    hot = [a for a in items if str(a["cls"]).startswith("hot")]
    if moran and moran.get("p") is not None:
        clustered = moran["I"] > moran["expected"] and moran["p"] < 0.05
        summary = (("Clustered" if clustered else "No clear clustering")
                   + f" (Moran's I = {moran['I']}, p = {moran['p']}). ")
    else:
        summary = "Too few occupied cells to test clustering. "
    summary += (f"{len(hot)} hot-spot cell{'s' if len(hot) != 1 else ''} (Gi*, p < 0.10)"
                + (f" in {', '.join(sorted({w for a in hot for w in a['wards']}))}." if hot else "."))
    items.sort(key=lambda a: -(a["gi_z"] if a["gi_z"] is not None else -99))
    return {"outcome": outcome, "label": CLUSTER_LABEL[outcome], "cells": items, "n": len(pts), "moran": moran,
            "summary": summary, "cell_m": int(cell_km * 1000)}


def _nearby_pairs(a: list[dict], b: list[dict], radius_km: float) -> int:
    """How many points of `a` have at least one point of `b` within radius_km."""
    n = 0
    for p in a:
        if any(stats.haversine_km(p["lat"], p["lon"], q["lat"], q["lon"]) <= radius_km for q in b):
            n += 1
    return n


def insights(rows: list[dict], wards: list[dict], clus: dict, tier: str = "exact") -> list[dict]:
    """Plain-language findings, most important first. Each: {level, text}."""
    out = []
    n = len(rows)
    if not n:
        return [{"level": "info", "text": "No households match these filters yet."}]
    located = sum(1 for r in rows if r.get("lat") is not None)
    full = [w for w in wards if not w.get("suppressed") and w.get("n", 0) >= MIN_CELL and w.get("score") is not None]
    if full:
        top = max(full, key=lambda w: w["score"])
        if top["level"] in ("watch", "warning", "alert"):
            out.append({"level": top["level"], "text": f"Highest-risk ward: {top['ward']} (score {top['score']}, "
                        f"{top['level']}; illness in {top['ill_pct']}% of {top['n']} households)."})
        alerts = [w["ward"] for w in full if w["level"] in ("warning", "alert")]
        if len(alerts) > 1:
            out.append({"level": "warning", "text": f"{len(alerts)} wards at Warning or Alert: {', '.join(alerts[:6])}."})
    ill = [r for r in rows if r.get("ill_2wk")]
    if ill:
        fever = sum(1 for r in ill if r.get("fever"))
        out.append({"level": "info", "text": f"Illness in {len(ill)} of {sum(1 for r in rows if r.get('ill_2wk') is not None)} "
                    f"households in the past 2 weeks; fever in {fever} of them."})
    if clus.get("cells"):
        out.append({"level": "warning" if any(str(a["cls"]).startswith("hot") for a in clus["cells"]) else "info",
                    "text": f"{clus['label']}: {clus['summary']}"})
    # exposure most linked with illness (crude odds ratio, Fisher exact test) from the analysis engine
    try:
        assoc = reports.associations(rows, "ill_2wk")["rows"]
    except (ValueError, KeyError):
        assoc = []
    keys = {k for k, _ in EXPOSURES}
    linked = [a for a in assoc if a.get("exposure") in keys and a.get("p") is not None and a.get("or") not in (None, 0)]
    linked.sort(key=lambda a: a["p"])
    if linked and linked[0]["p"] < 0.10 and linked[0]["or"] > 1:
        a = linked[0]
        out.append({"level": "watch", "text": f"Exposure most linked with illness so far: {EXPOSURE_LABEL[a['exposure']].lower()} "
                    f"(odds ratio {a['or']:.2f}, p = {a['p']:.3f}). Crude association, not proof of cause."})
    elif ill:
        out.append({"level": "info", "text": "No single exposure is clearly linked with illness yet (all p ≥ 0.10)."})
    wells_near = [r for r in rows if r.get("src_well") and r.get("septic_lt10")]
    if wells_near:
        by = defaultdict(int)
        for r in wells_near:
            by[r.get("ward")] += 1
        top = [(w, c) for w, c in sorted(by.items(), key=lambda x: -x[1])
               if tier != "aggregate" or c >= MIN_CELL][:3]          # aggregate view: no small ward counts
        where = f" (most in {', '.join(f'{w} ({c})' for w, c in top)})" if top else ""
        out.append({"level": "watch", "text": f"{len(wells_near)} households drink well water with a septic tank "
                    f"under 10 m away{where}: first in line for chlorination and advice."})
    sampled = sum(1 for r in rows if r.get("sampled"))
    tested = sum(1 for r in rows if r.get("tested"))
    if sampled and tested < sampled:
        out.append({"level": "info", "text": f"{sampled - tested} of {sampled} water samples are waiting for lab results. "
                    "Water points show collection status until results are entered; E. coli colours then appear."})
    pos = [r for r in rows if r.get("ecoli_pos") and r.get("lat") is not None]
    ill_loc = [r for r in ill if r.get("lat") is not None]
    well_loc = [r for r in rows if r.get("ill_2wk") is False and r.get("lat") is not None]
    if pos and ill_loc and well_loc:
        a, b = _nearby_pairs(ill_loc, pos, 0.25), _nearby_pairs(well_loc, pos, 0.25)
        pa, pb = round(100 * a / len(ill_loc)), round(100 * b / len(well_loc))
        more = pa - pb >= 10
        out.append({"level": "watch" if more else "info",
                    "text": f"{pa}% of households with illness are within 250 m of an E. coli-positive sample, "
                    f"against {pb}% of households without illness"
                    + (": illness sits closer to contaminated water." if more else ": no clear difference.")})
    if located < n:
        out.append({"level": "info", "text": f"{n - located} of {n} households have no GPS point and are not on the map."})
    return out


def context_layers(sites, oh_places, sources, camps, centroids) -> dict:
    """Shape the non-household layers. `camps` without coordinates are placed at their ward's centre."""
    cs = []
    for c in camps:
        at = centroids.get(c.get("ward_id"))
        if at is None:
            continue
        cs.append({**c, "lat": at[0], "lon": at[1], "approx": True})
    return {"sites": [s for s in sites if s.get("lat") is not None and s.get("lon") is not None],
            "places": [p for p in oh_places if p.get("lat") is not None and p.get("lon") is not None],
            "sources": [s for s in sources if s.get("lat") is not None and s.get("lon") is not None],
            "camps": cs}


def bounds(*groups) -> list[list[float]] | None:
    lats, lons = [], []
    for g in groups:
        for p in g:
            if p.get("lat") is not None and p.get("lon") is not None:
                lats.append(p["lat"])
                lons.append(p["lon"])
    if not lats:
        return None
    return [[min(lats), min(lons)], [max(lats), max(lons)]]


def build(rows: list[dict], tier: str, secret: str, cluster_outcome: str = "ill_2wk", exact: dict | None = None,
          context: dict | None = None) -> dict:
    if tier not in TIERS:
        raise ValueError("Unknown privacy tier.")
    rows = enrich(rows)
    w = ward_areas(rows, tier)
    clus = clusters(rows, cluster_outcome, tier)
    pts = household_points(rows, tier, secret, exact)
    ctx = context or {"sites": [], "places": [], "sources": [], "camps": []}
    ward_pts = [{"lat": p[0], "lon": p[1]} for ww in w for p in ww["polygon"]]
    return {
        "tier": tier, "n": len(rows), "located": sum(1 for r in rows if r.get("lat") is not None),
        "households": pts, "wards": w, "clusters": clus, "context": ctx,
        "insights": insights(rows, w, clus, tier),
        "bounds": bounds(pts, ward_pts, ctx.get("sites", []), ctx.get("places", [])),
        "legend": {"colour_by": COLOUR_BY, "cluster_outcomes": {k: CLUSTER_LABEL[k] for k in CLUSTER_OUTCOMES},
                   "exposures": EXPOSURE_LABEL,
                   "water": {"not_sampled": "Not sampled", "awaiting_lab": "Sampled, awaiting lab",
                             **reports.ECOLI_LABELS},
                   "levels": {"normal": "Normal (< 20)", "watch": "Watch (20–39)", "warning": "Warning (40–59)",
                              "alert": "Alert (≥ 60)"}},
        "method": ("Household and ward score = 35% E. coli detected + 20% high-risk water (>100 CFU) + 25% illness "
                   "+ 10% septic tank < 10 m + 10% flooding, over the answers available. Ward areas are padded "
                   "outlines of surveyed houses, not official boundaries. Clusters: Getis-Ord Gi* on "
                   f"{int(CELL_KM * 1000)} m cells with distance-band weights; Moran's I for global clustering."),
        "privacy": {"exact": "Exact household positions with household codes (no names).",
                    "jitter": "Household points moved 100–300 m in a fixed random direction; no household codes.",
                    "aggregate": f"Ward and cell totals only; areas with fewer than {MIN_CELL} households show no rates."}[tier],
    }
