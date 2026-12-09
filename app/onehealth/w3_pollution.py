"""E10 pollution and land use: India National AQI (CPCB), waste hotspot score, land-use change, ward burden score.
Pure functions work on plain dicts so the real data and the demo data go through the same code (docs/OH_W3_POLLUTION.md)."""
import csv
import io
import json
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .common import raise_signal

SRC = "E10"
POLLUTANTS = ("pm25", "pm10", "no2", "so2", "o3", "co")
WASTE_KINDS = ("plastic", "mixed", "biomedical", "carcass", "e_waste")
SIZES = ("small", "medium", "large")
EVENT_KINDS = ("oil_spill", "sewage_outfall", "industrial_discharge", "fish_kill_ref", "beach_litter")
LITTER = ("plastic", "fishing_gear", "foam", "rubber", "glass_metal", "cloth", "paper_wood", "medical_sanitary", "other")
CLASSES = ("mangrove", "wetland", "builtup", "agriculture", "aquaculture", "water")
CLEARED_BY = ("lsgi", "hks")
LEVELS = ("normal", "watch", "warning", "alert")
CATS = ("Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe")
AQI_EDGES = (0, 50, 100, 200, 300, 400, 500)
# CPCB breakpoints (ug/m3; CO mg/m3). Band edges are continuous; the top edge of "Severe" is capped for interpolation.
BP = {"pm25": (0, 30, 60, 90, 120, 250, 380), "pm10": (0, 50, 100, 250, 350, 430, 600),
      "no2": (0, 40, 80, 180, 280, 400, 520), "so2": (0, 40, 80, 380, 800, 1600, 2400),
      "o3": (0, 50, 100, 168, 208, 748, 1000), "co": (0, 1, 2, 10, 17, 34, 50)}


def sub_index(pol: str, c: float | None) -> float | None:
    """Linear interpolation inside the CPCB band that holds the concentration; capped at 500."""
    if c is None or c < 0:
        return None
    b = BP[pol]
    for i in range(6):
        if c <= b[i + 1]:
            return AQI_EDGES[i] + (AQI_EDGES[i + 1] - AQI_EDGES[i]) * (c - b[i]) / (b[i + 1] - b[i])
    return 500.0


def category(aqi: float | None) -> str | None:
    if aqi is None:
        return None
    return CATS[next((i for i in range(6) if aqi <= AQI_EDGES[i + 1]), 5)]


def risk_of(cat: str | None) -> str:
    return {"Moderate": "watch", "Poor": "warning", "Very Poor": "alert", "Severe": "alert"}.get(cat or "", "normal")


def aqi_of(vals: dict) -> dict:
    """National AQI = highest sub-index. CPCB asks for 3 pollutants including PM2.5 or PM10: with fewer the AQI is
    still shown but flagged complete=False. Without any PM value there is no AQI."""
    subs = {p: round(s) for p in POLLUTANTS if (s := sub_index(p, vals.get(p))) is not None}
    if not subs or ("pm25" not in subs and "pm10" not in subs):
        return {"aqi": None, "category": None, "main": None, "complete": False, "sub": subs}
    main = max(subs, key=subs.get)
    return {"aqi": subs[main], "category": category(subs[main]), "main": main, "complete": len(subs) >= 3, "sub": subs}


def daily_air(readings: list[dict]) -> list[dict]:
    """Mean of each pollutant per station and day, then the AQI of that mean."""
    g = defaultdict(list)
    for r in readings:
        g[(r["station"], str(r["observed_at"])[:10])].append(r)
    out = []
    for (st, day), rs in sorted(g.items()):
        vals = {p: (sum(x[p] for x in rs if x.get(p) is not None) / n) if (n := sum(1 for x in rs if x.get(p) is not None)) else None
                for p in POLLUTANTS}
        res = aqi_of(vals)
        out.append({"station": st, "ward_id": next((x.get("ward_id") for x in rs if x.get("ward_id")), None), "day": day,
                    "n": len(rs), **{p: None if v is None else round(v, 1) for p, v in vals.items()},
                    "aqi": res["aqi"], "category": res["category"], "main": res["main"], "complete": res["complete"]})
    return out


def air_signals(daily: list[dict], today: date) -> list[dict]:
    """Poor or worse (AQI above 200) on 2 or more consecutive days ending within the last 2 days -> environment signal."""
    out, by = [], defaultdict(list)
    for d in daily:
        by[d["station"]].append(d)
    for st, ds in by.items():
        ds.sort(key=lambda d: d["day"])
        run = []
        for d in reversed(ds):
            exp = date.fromisoformat(run[-1]["day"]) - timedelta(days=1) if run else None
            if d["aqi"] is not None and d["aqi"] > 200 and (not run or date.fromisoformat(d["day"]) == exp):
                run.append(d)
            else:
                break
        if len(run) >= 2 and date.fromisoformat(run[0]["day"]) >= today - timedelta(days=2):
            worst = max(d["aqi"] for d in run)
            sev = "alert" if worst > 300 else "warning"
            out.append({"dedup_key": f"air:{st}", "kind": "air_quality_poor", "severity": sev, "ward_id": run[0]["ward_id"],
                        "title_en": f"Air quality {category(worst)} or worse for {len(run)} days at {st} (AQI up to {worst})",
                        "title_ml": f"{st}: {len(run)} ദിവസമായി വായു ഗുണനിലവാരം മോശം", "ref_table": "oh_w3_air", "ref_id": st,
                        "detail": {"days": len(run), "worst_aqi": worst, "main": run[0]["main"]}})
    return out


# ------------------------------------------------------------------ waste

def waste_points(w: dict, today: date) -> int:
    p = 1 + {"biomedical": 6, "carcass": 5, "e_waste": 2}.get(w["kind"], 0) + {"medium": 1, "large": 2}.get(w["size"], 0)
    p += 3 * bool(w.get("near_water")) + 3 * bool(w.get("burning"))
    return p + (2 if (today - date.fromisoformat(str(w["reported_on"]))).days > 14 else 0)


def waste_level(score: int) -> str:
    return "normal" if score < 4 else "watch" if score < 10 else "warning" if score < 18 else "alert"


def waste_hotspots(rows: list[dict], today: date) -> list[dict]:
    g = defaultdict(lambda: {"open": 0, "cleared": 0, "score": 0, "near_water": 0, "burning": 0})
    for w in rows:
        a = g[w["ward_id"]]
        if w["status"] == "open":
            a["open"] += 1
            a["score"] += waste_points(w, today)
            a["near_water"] += bool(w.get("near_water"))
            a["burning"] += bool(w.get("burning"))
        else:
            a["cleared"] += 1
    return sorted(({"ward_id": k, **v, "level": waste_level(v["score"])} for k, v in g.items()), key=lambda r: -r["score"])


def waste_signals(rows: list[dict]) -> list[dict]:
    out = []
    for w in rows:
        if w["status"] == "open" and w.get("near_water") and w["kind"] in ("biomedical", "carcass"):
            bio = w["kind"] == "biomedical"
            out.append({"dedup_key": f"waste:{w['id']}", "kind": f"{w['kind']}_dump_near_water",
                        "severity": "alert" if bio else "warning", "ward_id": w["ward_id"], "lat": w.get("lat"), "lon": w.get("lon"),
                        "title_en": f"{'Biomedical waste' if bio else 'Carcass'} dumped near water in ward {w['ward_id']}",
                        "title_ml": f"വാർഡ് {w['ward_id']}: ജലാശയത്തിനടുത്ത് {'ബയോമെഡിക്കൽ മാലിന്യം' if bio else 'ജഡം'}",
                        "ref_table": "oh_w3_waste", "ref_id": str(w["id"]), "detail": {"kind": w["kind"], "size": w["size"]}})
    return out


def run_signals(db, specs: list[dict]) -> int:
    for s in specs:
        raise_signal(db, source_module=SRC, pillar="environment", **s)
    return len(specs)


# ------------------------------------------------------------------ events and land

def per_100m(e: dict) -> float | None:
    if e["kind"] != "beach_litter" or not e.get("transect_m") or e.get("litter_count") is None:
        return None
    return round(e["litter_count"] * 100 / e["transect_m"], 1)


def land_changes(rows: list[dict]) -> list[dict]:
    g = defaultdict(list)
    for r in rows:
        g[r["ward_id"]].append(r)
    out = []
    for w, rs in sorted(g.items()):
        rs.sort(key=lambda r: r["year"])
        a, b = rs[0], rs[-1]
        if a["year"] == b["year"]:
            out.append({"ward_id": w, "from": a["year"], "to": b["year"], "delta": {}, "mangrove_loss_pct": None, "mangrove_flag": False})
            continue
        delta = {c: round(b[c] - a[c], 1) for c in CLASSES}
        rel = round((a["mangrove"] - b["mangrove"]) * 100 / a["mangrove"], 1) if a["mangrove"] > 0 else None
        flag = delta["mangrove"] <= -2 or (rel is not None and rel >= 10)
        out.append({"ward_id": w, "from": a["year"], "to": b["year"], "delta": delta, "mangrove_start": a["mangrove"],
                    "mangrove_end": b["mangrove"], "mangrove_loss_pct": rel, "mangrove_flag": bool(flag)})
    return out


# ------------------------------------------------------------------ ward burden

def burden(daily: list[dict], waste: list[dict], events: list[dict], land: list[dict], today: date) -> list[dict]:
    """Score 0-100 = air (max 25) + waste (max 30) + water events (max 20) + land (max 25). Documented in the doc."""
    hot = {h["ward_id"]: h for h in waste_hotspots(waste, today)}
    chg = {c["ward_id"]: c for c in land_changes(land)}
    air = {}
    for d in daily:
        if d["ward_id"] and d["aqi"] is not None and date.fromisoformat(d["day"]) >= today - timedelta(days=30):
            air[d["ward_id"]] = max(air.get(d["ward_id"], 0), d["aqi"])
    wev = defaultdict(int)
    for e in events:
        if e["ward_id"] and (today - date.fromisoformat(str(e["event_date"]))).days <= 90:
            p = {"oil_spill": 8, "sewage_outfall": 5, "industrial_discharge": 8, "fish_kill_ref": 4}.get(e["kind"], 0)
            l = per_100m(e)
            wev[e["ward_id"]] += p or (5 if l and l >= 500 else 3 if l and l >= 200 else 0)
    out = []
    for w in sorted(set(hot) | set(chg) | set(air) | set(wev)):
        a = [0, 5, 10, 17, 22, 25][CATS.index(category(air[w]))] if w in air else 0
        ws = min(30, hot[w]["score"]) if w in hot else 0
        ev = min(20, wev[w])
        c = chg.get(w) or {}
        ld = min(15, max(0, -c.get("delta", {}).get("mangrove", 0)) * 2.5) + min(10, max(0, c.get("delta", {}).get("builtup", 0)))
        s = round(a + ws + ev + ld)
        out.append({"ward_id": w, "score": s, "level": "normal" if s < 25 else "watch" if s < 50 else "warning" if s < 75 else "alert",
                    "parts": {"air": a, "waste": ws, "water": ev, "land": round(ld)},
                    "missing": [k for k, ok in (("air", w in air), ("waste", w in hot), ("land", w in chg)) if not ok]})
    return sorted(out, key=lambda r: -r["score"])


# ------------------------------------------------------------------ CSV

ALIAS = {"pm2.5": "pm25", "pm2_5": "pm25", "datetime": "observed_at", "date": "observed_at", "time": "observed_at",
         "ward": "ward_id", "built_up": "builtup", "built-up": "builtup", "aquaculture_ponds": "aquaculture"}


def read_csv(text: str) -> list[dict]:
    rd = csv.DictReader(io.StringIO(text))
    return [{ALIAS.get(k.strip().lower(), k.strip().lower()): (v or "").strip() for k, v in r.items() if k} for r in rd]


def num(v, lo=0.0, hi=1e6) -> float | None:
    if v in (None, ""):
        return None
    f = float(v)
    if not lo <= f <= hi:
        raise ValueError(f"{f} outside {lo}-{hi}")
    return f


def parse_air_row(r: dict) -> dict:
    st = (r.get("station") or "").strip()[:60]
    if not st:
        raise ValueError("station missing")
    when = datetime.fromisoformat(str(r.get("observed_at")).replace("Z", "").replace(" ", "T"))
    if when > datetime.utcnow() + timedelta(hours=2):
        raise ValueError("date in the future")
    vals = {p: num(r.get(p), 0, 5000) for p in POLLUTANTS}
    if all(v is None for v in vals.values()):
        raise ValueError("no pollutant value")
    ward = r.get("ward_id")
    return {"station": st, "observed_at": when, "ward_id": int(ward) if ward not in (None, "") else None, **vals}


def parse_land_row(r: dict) -> dict:
    vals = {c: num(r.get(c) or 0, 0, 100) for c in CLASSES}
    if sum(vals.values()) > 100.5:
        raise ValueError("shares add up to more than 100")
    year = int(r["year"])
    if not 1980 <= year <= date.today().year:
        raise ValueError("year out of range")
    return {"ward_id": int(r["ward_id"]), "year": year, **vals, "source": (r.get("source") or "csv")[:40]}


# ------------------------------------------------------------------ partners and demo

def partners() -> dict:
    return json.loads(Path(__file__).with_name("w3_pollution_partners.json").read_text(encoding="utf-8"))


def demo(today: date | None = None) -> dict:
    """Invented sample data, deterministic. Never written to the database."""
    today, rnd = today or date.today(), random.Random(10)
    air = []
    for si, (st, ward, base) in enumerate((("Station A (sample)", 3, 40), ("Station B (sample)", 7, 75), ("Station C (sample)", 12, 50))):
        for d in range(10, -1, -1):
            hi = base + (110 if si == 1 and d <= 2 else 0) + rnd.randint(-8, 8)
            air.append({"station": st, "ward_id": ward, "observed_at": datetime.combine(today - timedelta(days=d), datetime.min.time()) + timedelta(hours=12),
                        "pm25": hi, "pm10": hi * 1.6, "no2": 30 + rnd.randint(0, 20), "so2": 12, "o3": 40, "co": 0.8})
    waste = [{"id": i + 1, "ward_id": w, "lat": 9.49 + w / 400, "lon": 76.32, "kind": k, "size": s, "near_water": nw, "burning": bu,
              "status": st, "reported_on": today - timedelta(days=ago), "cleared_by": "lsgi" if st == "cleared" else None}
             for i, (w, k, s, nw, bu, st, ago) in enumerate((
                 (3, "plastic", "medium", False, True, "open", 20), (3, "mixed", "large", True, False, "open", 5),
                 (7, "biomedical", "small", True, False, "open", 1), (7, "carcass", "medium", True, False, "open", 3),
                 (12, "e_waste", "small", False, False, "cleared", 30), (12, "plastic", "small", False, False, "open", 2)))]
    events = [{"id": 1, "kind": "oil_spill", "ward_id": 3, "event_date": today - timedelta(days=12), "severity": "moderate", "note": "Sample oil sheen"},
              {"id": 2, "kind": "sewage_outfall", "ward_id": 7, "event_date": today - timedelta(days=30), "severity": "minor", "note": "Sample outfall"},
              {"id": 3, "kind": "fish_kill_ref", "ward_id": 7, "event_date": today - timedelta(days=9), "ref": "sample-FK-1", "note": "Link only"},
              {"id": 4, "kind": "beach_litter", "ward_id": 3, "event_date": today - timedelta(days=6), "litter_category": "plastic", "litter_count": 420, "transect_m": 100},
              {"id": 5, "kind": "beach_litter", "ward_id": 3, "event_date": today - timedelta(days=6), "litter_category": "fishing_gear", "litter_count": 90, "transect_m": 100}]
    land = [{"ward_id": w, "year": y, "source": "sample", **dict(zip(CLASSES, v))} for w, y, v in (
        (3, 2018, (14, 10, 20, 30, 6, 20)), (3, 2024, (9, 8, 28, 28, 9, 18)), (7, 2018, (6, 12, 22, 35, 5, 20)), (7, 2024, (5.8, 12, 23, 34, 6, 19)))]
    return {"air": air, "waste": waste, "events": events, "land": land}
