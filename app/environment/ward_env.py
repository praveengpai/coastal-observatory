"""Ward air quality and environment dashboard (docs/ENV_WARD_DASHBOARD.md). Pure functions on plain dicts, so the
real data and the invented sample data go through the same code. No database access here.

Inputs, all optional (a missing input is reported, never invented):
  frame     analysis-frame rows (households: ward, position, water, sanitation, flooding answers)
  air       air readings (oh_w3_air shape: station, ward_id, observed_at, pm25, pm10, no2, so2, o3, co)
  weather   ward-day weather (w2_climate_obs shape: ward_id, day, rain_mm, tmax_c, rh_pct)
  remote    ward-day remote-sensing values (envw_remote shape: ward_id, day, indicator, value, source)
  waste     open-dump reports (oh_w3_waste shape)
Thresholds come from the deployment profile (standards.air and modules.env_ward.settings), passed in as `cfg`.
"""
import math
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import mean, median

from ..analysis import geomap
from ..onehealth import w3_pollution as aqi

POLLUTANTS = aqi.POLLUTANTS                       # pm25 pm10 no2 so2 o3 co
INDICATORS = ("aod", "no2_col", "so2_col", "co_col", "lst_c", "ndvi", "ndbi", "rain_sat_mm", "fires", "water_frac")
INDICATOR_LABEL = {
    "aod": "Aerosol optical depth (550 nm)", "no2_col": "NO2 column (umol/m2)", "so2_col": "SO2 column (umol/m2)",
    "co_col": "CO column (mmol/m2)", "lst_c": "Land surface temperature (C)", "ndvi": "Green cover (NDVI)",
    "ndbi": "Built-up index (NDBI)", "rain_sat_mm": "Satellite rainfall (mm/day)", "fires": "Active fire / burning pixels",
    "water_frac": "Surface water / waterlogged share"}
CAT_COLOURS = {"Good": "#009865", "Satisfactory": "#A3C853", "Moderate": "#FFF833", "Poor": "#F29C33",
               "Very Poor": "#E93F33", "Severe": "#AF2D24"}        # CPCB AQI bulletin colours (legend always labelled)
LEVELS = ("normal", "watch", "warning", "alert")
MIN_HH = geomap.MIN_CELL                         # fewer households in a ward -> household rates are not shown

DEFAULT_CFG = {
    "national": {"name": "WHO interim target 1 (2021)", "pm25": 75, "pm10": 150, "no2": 120, "so2": 125, "o3": 160, "co": 7},
    "guideline": {"name": "WHO air quality guideline (2021), 24-hour", "pm25": 15, "pm10": 45, "no2": 25, "so2": 40, "o3": 100, "co": 4},
    "hot_day_c": 35.0,
    "score_weights": {"air": 30, "water": 25, "sanitation": 25, "heat_flood": 20},
}


def cfg_from(standards_air: dict | None, settings: dict | None) -> dict:
    c = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULT_CFG.items()}
    sa = standards_air or {}
    for k in ("national", "guideline"):
        if isinstance(sa.get(k), dict):
            c[k] = {**c[k], **sa[k]}
    st = settings or {}
    if st.get("hot_day_c") is not None:
        c["hot_day_c"] = float(st["hot_day_c"])
    if isinstance(st.get("score_weights"), dict):
        c["score_weights"] = {**c["score_weights"], **st["score_weights"]}
    return c


def _r(v, n=1):
    return None if v is None else round(v, n)


def _day(v) -> str:
    return str(v)[:10]


def _pct(rows, key):
    vals = [r.get(key) for r in rows if r.get(key) is not None]
    return round(100.0 * sum(1 for v in vals if v) / len(vals), 1) if vals else None


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(pairs) < 4:
        return None
    mx, my = mean(p[0] for p in pairs), mean(p[1] for p in pairs)
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sx = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs))
    sy = math.sqrt(sum((y - my) ** 2 for _, y in pairs))
    return round(sxy / (sx * sy), 2) if sx and sy else None


# ------------------------------------------------------------------ air

def ward_air_daily(readings: list[dict]) -> dict[int, list[dict]]:
    """Per ward and day: the mean of the ward's stations' daily means, then the CPCB AQI of that mean.
    Readings without a ward are kept out of ward views (they still show on /oh/pollution)."""
    daily = aqi.daily_air([r for r in readings if r.get("ward_id") is not None])
    g = defaultdict(list)
    for d in daily:
        g[(d["ward_id"], d["day"])].append(d)
    out = defaultdict(list)
    for (wid, day), ds in sorted(g.items()):
        vals = {p: _mean([d[p] for d in ds]) for p in POLLUTANTS}
        res = aqi.aqi_of(vals)
        out[wid].append({"day": day, "stations": sorted({d["station"] for d in ds}),
                         **{p: _r(v) for p, v in vals.items()}, "aqi": res["aqi"], "category": res["category"],
                         "main": res["main"], "complete": res["complete"]})
    return dict(out)


def air_summary(days: list[dict], cfg: dict) -> dict:
    if not days:
        return {"days_with_data": 0, "mean_aqi": None, "category": None, "latest": None, "days_over": {}, "days_over_guideline": {},
                "main_pollutants": {}, "stations": []}
    nat, gl = cfg["national"], cfg["guideline"]
    over = {p: sum(1 for d in days if d.get(p) is not None and nat.get(p) is not None and d[p] > nat[p]) for p in POLLUTANTS}
    over_g = {p: sum(1 for d in days if d.get(p) is not None and gl.get(p) is not None and d[p] > gl[p]) for p in POLLUTANTS}
    m = _mean([d["aqi"] for d in days])
    mains = defaultdict(int)
    for d in days:
        if d.get("main"):
            mains[d["main"]] += 1
    cats = defaultdict(int)
    for d in days:
        if d.get("category"):
            cats[d["category"]] += 1
    last = days[-1]
    return {"days_with_data": len(days), "mean_aqi": _r(m, 0), "category": aqi.category(m),
            "pm25_mean": _r(_mean([d["pm25"] for d in days])), "pm10_mean": _r(_mean([d["pm10"] for d in days])),
            "no2_mean": _r(_mean([d["no2"] for d in days])),
            "worst": max((d for d in days if d["aqi"] is not None), key=lambda d: d["aqi"], default=None),
            "latest": last, "days_over": {k: v for k, v in over.items() if v}, "days_over_guideline": {k: v for k, v in over_g.items() if v},
            "main_pollutants": dict(mains), "categories": dict(cats),
            "stations": sorted({s for d in days for s in d["stations"]})}


# ------------------------------------------------------------------ remote sensing and weather

def remote_by_ward(rows: list[dict], start: date, end: date) -> tuple[dict, dict]:
    """(ward -> indicator -> period mean, ward -> [{day, indicator: value}])."""
    g, series = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(dict))
    for r in rows:
        d = _day(r["day"])
        if r.get("indicator") not in INDICATORS or r.get("value") is None or not (start.isoformat() <= d <= end.isoformat()):
            continue
        g[r["ward_id"]][r["indicator"]].append(float(r["value"]))
        series[r["ward_id"]][d][r["indicator"]] = float(r["value"])
    means = {w: {k: (round(sum(v), 1) if k == "fires" else round(mean(v), 3 if k in ("aod", "ndvi", "ndbi", "water_frac") else 1))
                 for k, v in ind.items()} for w, ind in g.items()}
    ser = {w: [{"day": d, **v} for d, v in sorted(days.items())] for w, days in series.items()}
    return means, ser


def weather_by_ward(rows: list[dict], start: date, end: date, hot_c: float) -> tuple[dict, dict]:
    g = defaultdict(list)
    for r in rows:
        d = _day(r["day"])
        if start.isoformat() <= d <= end.isoformat():
            g[r["ward_id"]].append({**r, "day": d})
    summ = {}
    for w, rs in g.items():
        tx = [r["tmax_c"] for r in rs if r.get("tmax_c") is not None]
        rain = [r["rain_mm"] for r in rs if r.get("rain_mm") is not None]
        summ[w] = {"rain_total": _r(sum(rain)) if rain else None, "rain_days": sum(1 for x in rain if x >= 2.5),
                   "tmax_max": _r(max(tx)) if tx else None, "hot_days": sum(1 for x in tx if x >= hot_c)}
    by_day = {w: {r["day"]: r for r in rs} for w, rs in g.items()}
    return summ, by_day


# ------------------------------------------------------------------ environment score

AIR_POINTS = {"Good": 0, "Satisfactory": .2, "Moderate": .4, "Poor": .67, "Very Poor": .87, "Severe": 1.0}
WASTE_POINTS = {"normal": 0, "watch": .3, "warning": .65, "alert": 1.0}


def env_score(air: dict, hh: dict, waste: dict | None, heat: dict | None, w: dict) -> dict:
    """0-100, four parts with weights from the profile. A part with no data counts 0 and is named in `missing`,
    so a low score can also mean little data (the page says so)."""
    parts, missing = {}, []
    if air.get("category"):
        parts["air"] = round(w["air"] * AIR_POINTS[air["category"]], 1)
    else:
        missing.append("air")
    ec, tds = hh.get("ecoli_pos_pct"), hh.get("tds_high_pct")
    if ec is not None or tds is not None:
        parts["water"] = round(w["water"] * min(1.0, ((ec or 0) * .8 + (tds or 0) * .2) / 100), 1)
    else:
        missing.append("water")
    g, s = hh.get("garbage_unsafe_pct"), hh.get("stagnant_pct")
    wl = (waste or {}).get("level")
    if g is not None or s is not None or wl:
        frac = .35 * (g or 0) / 100 + .35 * (s or 0) / 100 + .3 * WASTE_POINTS.get(wl or "normal", 0)
        parts["sanitation"] = round(w["sanitation"] * min(1.0, frac), 1)
    else:
        missing.append("sanitation")
    fl, hot = hh.get("flooded_pct"), (heat or {}).get("hot_days")
    if fl is not None or hot is not None:
        parts["heat_flood"] = round(w["heat_flood"] * min(1.0, .6 * (fl or 0) / 100 + .4 * min(1.0, (hot or 0) / 10)), 1)
    else:
        missing.append("heat_flood")
    total = round(sum(parts.values()), 1)
    level = "normal" if total < 25 else "watch" if total < 50 else "warning" if total < 75 else "alert"
    return {"total": total, "level": level, "parts": parts, "missing": missing}


# ------------------------------------------------------------------ build

def build(frame: list[dict], air: list[dict], weather: list[dict], remote: list[dict], waste: list[dict],
          cfg: dict, today: date, days: int = 90, tier: str = "aggregate") -> dict:
    start = today - timedelta(days=days - 1)
    s_iso, e_iso = start.isoformat(), today.isoformat()
    frame = geomap.enrich(frame)
    areas = {a["ward_id"]: a for a in geomap.ward_areas(frame, "aggregate")}
    by_ward_hh = defaultdict(list)
    for r in frame:
        by_ward_hh[r.get("ward_id")].append(r)

    air_daily = {w: [d for d in ds if s_iso <= d["day"] <= e_iso] for w, ds in ward_air_daily(air).items()}
    rs_mean, rs_series = remote_by_ward(remote, start, today)
    wx_sum, wx_day = weather_by_ward(weather, start, today, cfg["hot_day_c"])
    hot = {h["ward_id"]: h for h in aqi.waste_hotspots(waste, today)} if waste else {}

    ward_ids = sorted({*by_ward_hh, *air_daily, *rs_mean, *wx_sum} - {None})
    names = {r.get("ward_id"): r.get("ward") for r in frame}
    wards, series = [], {}
    for wid in ward_ids:
        grp = by_ward_hh.get(wid, [])
        a = areas.get(wid, {})
        n = len(grp)
        small = 0 < n < MIN_HH
        hh = {} if small or not n else {
            "ecoli_pos_pct": _pct(grp, "ecoli_pos"), "tds_high_pct": _pct(grp, "tds_high"),
            "garbage_unsafe_pct": _pct(grp, "garbage_unsafe"), "stagnant_pct": _pct(grp, "stagnant_water"),
            "flooded_pct": _pct(grp, "flooded"), "septic_lt10_pct": _pct(grp, "septic_lt10"),
            "open_defecation_pct": _pct(grp, "open_defecation"), "ill_pct": _pct(grp, "ill_2wk")}
        asum = air_summary(air_daily.get(wid, []), cfg)
        wst = hot.get(wid)
        waste_d = {"open": wst["open"], "score": wst["score"], "level": wst["level"]} if wst else None
        score = env_score(asum, hh, waste_d, wx_sum.get(wid), cfg["score_weights"])
        lat = _mean([r["lat"] for r in grp if r.get("lat") is not None])
        lon = _mean([r["lon"] for r in grp if r.get("lon") is not None])
        wards.append({"ward_id": wid, "ward": names.get(wid) or f"Ward {wid}", "households": n, "suppressed": small,
                      "polygon": a.get("polygon") or [], "lat": _r(lat, 4), "lon": _r(lon, 4),
                      "air": asum,
                      "household": hh, "waste": waste_d, "weather": wx_sum.get(wid), "remote": rs_mean.get(wid, {}),
                      "score": score})
        wx = wx_day.get(wid, {})
        ad = {d["day"]: d for d in air_daily.get(wid, [])}
        series[wid] = [{"day": d, **{k: ad.get(d, {}).get(k) for k in ("aqi", "category", "main") + POLLUTANTS},
                        "rain": (wx.get(d) or {}).get("rain_mm"), "tmax": (wx.get(d) or {}).get("tmax_c")}
                       for d in sorted(set(ad) | set(wx))]
    wards.sort(key=lambda w: -w["score"]["total"])

    # all-ward daily median (reference line on the time series)
    by_day = defaultdict(list)
    for wid, ds in air_daily.items():
        for d in ds:
            by_day[d["day"]].append(d)
    overall = [{"day": day, "aqi": _r(median([d["aqi"] for d in ds if d["aqi"] is not None]), 0) if any(d["aqi"] is not None for d in ds) else None,
                "pm25": _r(median([d["pm25"] for d in ds if d["pm25"] is not None])) if any(d["pm25"] is not None for d in ds) else None,
                "wards": len(ds)} for day, ds in sorted(by_day.items())]

    scatter = _aod_pairs(air_daily, rs_series)
    out = {"period": {"from": s_iso, "to": e_iso, "days": days}, "wards": wards, "series": series, "overall": overall,
           "remote_series": rs_series, "scatter": scatter,
           "scatter_r": pearson([p["aod"] for p in scatter], [p["pm25"] for p in scatter]),
           "standards": {"national": cfg["national"], "guideline": cfg["guideline"]},
           "aqi": {"categories": list(aqi.CATS), "edges": list(aqi.AQI_EDGES), "colours": CAT_COLOURS,
                   "scale": "India National Air Quality Index (CPCB 2014)"},
           "weights": cfg["score_weights"], "indicator_labels": INDICATOR_LABEL,
           "coverage": coverage(wards)}
    out["kpis"] = kpis(wards, overall, cfg)
    out["insights"] = insights(wards, overall, out["scatter_r"], cfg)
    return out


def _aod_pairs(air_daily: dict, rs_series: dict) -> list[dict]:
    """Weekly ward means of satellite AOD against ground PM2.5 (the check that a satellite layer tracks local air)."""
    out = []
    for wid, ds in air_daily.items():
        pm = defaultdict(list)
        for d in ds:
            if d["pm25"] is not None:
                pm[date.fromisoformat(d["day"]).isocalendar()[:2]].append(d["pm25"])
        ao = defaultdict(list)
        for r in rs_series.get(wid, []):
            if r.get("aod") is not None:
                ao[date.fromisoformat(r["day"]).isocalendar()[:2]].append(r["aod"])
        for wk in sorted(set(pm) & set(ao)):
            out.append({"ward_id": wid, "week": f"{wk[0]}-W{wk[1]:02d}", "aod": round(mean(ao[wk]), 3), "pm25": round(mean(pm[wk]), 1)})
    return out


def coverage(wards: list[dict]) -> dict:
    n = len(wards) or 1
    return {"wards": len(wards),
            "air": sum(1 for w in wards if w["air"]["days_with_data"]),
            "remote": sum(1 for w in wards if w["remote"]),
            "weather": sum(1 for w in wards if w["weather"]),
            "household": sum(1 for w in wards if w["household"]),
            "air_pct": round(100 * sum(1 for w in wards if w["air"]["days_with_data"]) / n)}


def kpis(wards, overall, cfg) -> list[dict]:
    latest = overall[-1] if overall else None
    ward_days = sum(w["air"]["days_with_data"] for w in wards)
    over = sum(w["air"]["days_over"].get("pm25", 0) for w in wards)
    over_g = sum(w["air"]["days_over_guideline"].get("pm25", 0) for w in wards)
    flagged = sum(1 for w in wards if w["score"]["level"] in ("warning", "alert"))
    return [
        {"key": "median_aqi", "label": "Median ward AQI, latest day", "value": latest and latest["aqi"],
         "sub": (aqi.category(latest["aqi"]) + " · " + latest["day"]) if latest and latest["aqi"] is not None else "No air readings yet"},
        {"key": "pm25_over", "label": f"Ward-days PM2.5 above {cfg['national']['name'].split(' (')[0]} ({cfg['national']['pm25']} ug/m3)",
         "value": over, "sub": f"of {ward_days} ward-days with data" if ward_days else "No air readings yet"},
        {"key": "pm25_over_g", "label": f"Ward-days PM2.5 above WHO guideline ({cfg['guideline']['pm25']} ug/m3)", "value": over_g,
         "sub": f"of {ward_days} ward-days" if ward_days else "No air readings yet"},
        {"key": "flagged", "label": "Wards at Warning or Alert (environment score)", "value": flagged, "sub": f"of {len(wards)} wards"},
    ]


def insights(wards, overall, r, cfg) -> list[dict]:
    out = []
    with_air = [w for w in wards if w["air"]["mean_aqi"] is not None]
    if with_air:
        worst = max(with_air, key=lambda w: w["air"]["mean_aqi"])
        best = min(with_air, key=lambda w: w["air"]["mean_aqi"])
        out.append({"level": aqi.risk_of(worst["air"]["category"]),
                    "text": f"{worst['ward']} has the poorest air over the period (mean AQI {worst['air']['mean_aqi']}, "
                            f"{worst['air']['category']}); {best['ward']} the cleanest (mean AQI {best['air']['mean_aqi']})."})
        top = max(with_air, key=lambda w: w["air"]["days_over"].get("pm25", 0))
        if top["air"]["days_over"].get("pm25"):
            out.append({"level": "warning", "text": f"{top['ward']}: PM2.5 above the national 24-hour limit on "
                                                    f"{top['air']['days_over']['pm25']} of {top['air']['days_with_data']} days."})
    if len(overall) >= 28:
        a = _mean([d["aqi"] for d in overall[-14:]])
        b = _mean([d["aqi"] for d in overall[-28:-14]])
        if a is not None and b:
            ch = round(100 * (a - b) / b)
            if abs(ch) >= 10:
                out.append({"level": "watch" if ch > 0 else "normal",
                            "text": f"Median ward AQI is {'up' if ch > 0 else 'down'} {abs(ch)}% in the last 2 weeks against the 2 weeks before."})
    flagged = [w for w in wards if w["score"]["level"] in ("warning", "alert")]
    if flagged:
        out.append({"level": flagged[0]["score"]["level"],
                    "text": "Highest environment score: " + ", ".join(f"{w['ward']} ({w['score']['total']})" for w in flagged[:3]) + "."})
    no_air = [w for w in wards if not w["air"]["days_with_data"]]
    if no_air:
        out.append({"level": "watch", "text": f"{len(no_air)} of {len(wards)} wards have no air sensor reading in this period; "
                                              "their air part counts 0 until a sensor or satellite estimate is added."})
    if r is not None:
        out.append({"level": "normal", "text": f"Satellite aerosol (AOD) and ground PM2.5 agree with r = {r} (weekly ward means); "
                                               + ("good enough to fill gaps between sensors." if r >= .6 else "too weak to replace ground sensors here.")})
    return out


# ------------------------------------------------------------------ sample data (never written to the database)

SEA_WARDS, BUSY_WARDS, BURN_WARDS = {1, 2, 9, 15}, {6, 7}, {6, 11}


def demo(frame: list[dict], today: date | None = None, days: int = 90) -> dict:
    """Invented, deterministic air, weather and satellite values for the wards of the (demo) frame.
    Shapes match oh_w3_air, w2_climate_obs and envw_remote, so they run through the same code."""
    today, rnd = today or date.today(), random.Random(2026)
    wards = sorted({r["ward_id"] for r in frame if r.get("ward_id") is not None})
    air, weather, remote = [], [], []
    rain_by_day = {}
    for k in range(days):
        d = today - timedelta(days=days - 1 - k)
        wet = 0.55 if d.month in (10, 11) else 0.15 if d.month == 12 else 0.05
        rain_by_day[d] = rnd.choice([0, 0, 0, 4, 12, 30, 55]) if rnd.random() < wet else 0.0
    burn_days = {today - timedelta(days=x) for x in (2, 3, 9, 20, 21, 40)}
    for wid in wards:
        base = 20 if wid in SEA_WARDS else 38 if wid in BUSY_WARDS else 28
        no_sensor = wid in (5, 13)                        # gaps are realistic: two wards without a sensor
        for k in range(days):
            d = today - timedelta(days=days - 1 - k)
            rain = max(0.0, rain_by_day[d] + rnd.uniform(-2, 2)) if rain_by_day[d] else 0.0
            season = 1 + 0.6 * k / days                   # drier, stiller air towards the cool season
            pm25 = base * season * (0.55 if rain > 10 else 1.0) + (6 if d.weekday() < 5 else 0) + rnd.gauss(0, 5)
            if wid in BURN_WARDS and d in burn_days:
                pm25 += 55 + rnd.uniform(0, 25)
            pm25 = max(6.0, pm25)
            if not no_sensor:
                for hour in (8, 14, 20):
                    f = {8: 1.15, 14: 0.8, 20: 1.1}[hour]
                    air.append({"station": f"Ward {wid} sensor (sample)", "ward_id": wid,
                                "observed_at": datetime.combine(d, datetime.min.time()) + timedelta(hours=hour),
                                "pm25": round(pm25 * f, 1),
                                "pm10": round(pm25 * f * 1.7 + (12 if wid in SEA_WARDS else 0), 1),
                                "no2": round((32 if wid in BUSY_WARDS else 16) * f + rnd.uniform(-4, 6), 1),
                                "so2": round(6 + rnd.uniform(0, 6), 1), "o3": round(30 + (25 if hour == 14 else 0) + rnd.uniform(-6, 6), 1),
                                "co": round(0.5 + (0.4 if wid in BUSY_WARDS else 0) + rnd.uniform(0, .3), 2)})
            weather.append({"ward_id": wid, "day": d, "rain_mm": round(rain, 1),
                            "tmax_c": round(31.5 + 2.0 * k / days + (0.8 if wid in BUSY_WARDS else 0) + rnd.uniform(-1, 1.4), 1),
                            "tmin_c": round(23.5 + rnd.uniform(-1, 1), 1), "rh_pct": round(78 + rnd.uniform(-8, 8))})
            if k % 5 == 0:                                # satellite overpasses usable about every 5 days (clouds)
                remote.append({"ward_id": wid, "day": d, "indicator": "aod", "value": round(0.12 + pm25 / 90 + rnd.gauss(0, .05), 3), "source": "sample"})
                remote.append({"ward_id": wid, "day": d, "indicator": "no2_col", "value": round(28 + (22 if wid in BUSY_WARDS else 0) + rnd.gauss(0, 6), 1), "source": "sample"})
            if k % 8 == 0:
                remote.append({"ward_id": wid, "day": d, "indicator": "lst_c", "value": round(29 + (4 if wid in BUSY_WARDS else 0) + 2 * k / days + rnd.gauss(0, 1), 1), "source": "sample"})
            if k % 16 == 0:
                remote.append({"ward_id": wid, "day": d, "indicator": "ndvi", "value": round((0.32 if wid in BUSY_WARDS else 0.42 if wid in SEA_WARDS else 0.58) + rnd.gauss(0, .03), 3), "source": "sample"})
                remote.append({"ward_id": wid, "day": d, "indicator": "water_frac", "value": round(max(0, (0.12 if wid in (3, 4, 11) else 0.05) + rnd.gauss(0, .02)), 3), "source": "sample"})
            if wid in BURN_WARDS and d in burn_days:
                remote.append({"ward_id": wid, "day": d, "indicator": "fires", "value": 1, "source": "sample"})
    return {"air": air, "weather": weather, "remote": remote, "waste": aqi.demo(today)["waste"]}


def parse_remote_row(r: dict) -> dict:
    """CSV row -> envw_remote row. Columns: ward_id, date, indicator, value, source."""
    ind = str(r.get("indicator") or "").strip().lower()
    if ind not in INDICATORS:
        raise ValueError(f"indicator must be one of {', '.join(INDICATORS)}")
    try:
        wid = int(str(r.get("ward_id") or "").strip())
        d = date.fromisoformat(str(r.get("date") or r.get("day") or "").strip()[:10])
        v = float(str(r.get("value")).strip())
    except (TypeError, ValueError) as e:
        raise ValueError("ward_id (number), date (YYYY-MM-DD) and value (number) are required") from e
    if not math.isfinite(v):
        raise ValueError("value must be a number")
    return {"ward_id": wid, "day": d, "indicator": ind, "value": v, "source": (str(r.get("source") or "csv").strip() or "csv")[:40]}
