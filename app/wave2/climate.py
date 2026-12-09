"""E6 ward climate hazard and H8 climate-sensitive illness: maths, intake, signals, drafts (docs/W2_CLIMATE.md)."""
import csv
import io
import math
from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..models import GeoWard, Household, WaterSample, Weather
from ..onehealth.common import raise_signal
from ..onehealth.core_tables import SEVERITIES
from . import config
from .climate_tables import (CERTAINTY, H8_CATEGORIES, HEAT_CATEGORIES, OUTCOMES, WATERLOG_KINDS, ClimateCase,
                             ClimateHazard, ClimateObs, HeatAlertDraft, SalinityReading, WaterlogReport)

MODULE = "climate"


def cfg() -> dict:
    return config.load(MODULE)


def _lvl(i: int) -> str:
    return SEVERITIES[max(0, min(3, i))]


def _num(v):
    if v is None or str(v).strip() == "":
        return None
    return float(v)


def read_csv(text: str) -> list[dict]:
    return [{(k or "").strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k}
            for r in csv.DictReader(io.StringIO(text.lstrip("﻿")))]


# ------------------------------------------------------------------ heat maths

def heat_index_c(tmax_c: float | None, rh_pct: float | None) -> float | None:
    """NOAA / NWS heat index (Rothfusz regression with the NWS adjustments), in Celsius.
    Steadman simple formula first; if its average with T is below 80 F that is the answer, otherwise the Rothfusz
    regression applies, with the low-humidity (RH<13, 80-112 F) and high-humidity (RH>85, 80-87 F) corrections."""
    if tmax_c is None or rh_pct is None:
        return None
    t, r = tmax_c * 9 / 5 + 32, max(0.0, min(100.0, rh_pct))
    hi = 0.5 * (t + 61.0 + (t - 68.0) * 1.2 + r * 0.094)
    if (hi + t) / 2 >= 80:
        hi = (-42.379 + 2.04901523 * t + 10.14333127 * r - 0.22475541 * t * r - 0.00683783 * t * t
              - 0.05481717 * r * r + 0.00122874 * t * t * r + 0.00085282 * t * r * r - 0.00000199 * t * t * r * r)
        if r < 13 and 80 <= t <= 112:
            hi -= ((13 - r) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
        elif r > 85 and 80 <= t <= 87:
            hi += ((r - 85) / 10) * ((87 - t) / 5)
    return round((hi - 32) * 5 / 9, 1)


def heat_wave(tmax_c: float | None, day: date) -> str | None:
    """IMD coastal-station criterion: Tmax >= 37 C and departure from normal >= 4.5 C (heat wave) / >= 6.5 C (severe)."""
    h = cfg().get("heat_thresholds", {})
    if tmax_c is None or tmax_c < h.get("coastal_tmax_min_c", 37.0):
        return None
    normal = h.get("normal_tmax_c_by_month", {}).get(str(day.month))
    if normal is None:
        return None
    dep = tmax_c - normal
    if dep >= h.get("departure_severe_c", 6.5):
        return "severe"
    return "heat_wave" if dep >= h.get("departure_heat_wave_c", 4.5) else None


def _band(v: float | None, watch: float, warning: float, alert: float) -> int:
    if v is None:
        return 0
    return 3 if v >= alert else 2 if v >= warning else 1 if v >= watch else 0


# ------------------------------------------------------------------ hazard compute

def _inputs(db: Session, ward_id: int, day: date, own: dict | None) -> dict:
    """Own ward record first; fall back (read-only) to the city-wide weather table."""
    c = cfg()
    o = own or {}
    w = db.get(Weather, day) if c.get("imd_source", {}).get("use_weather_table_fallback", True) else None
    tide_wards = c.get("tide_source", {}).get("coastal_ward_ids") or []
    use_tide_fallback = not tide_wards or ward_id in tide_wards
    return {"rain_mm": o.get("rain_mm") if o.get("rain_mm") is not None else (w.rain_mm if w else None),
            "tmax_c": o.get("tmax_c") if o.get("tmax_c") is not None else (w.temp_max if w else None),
            "rh_pct": o.get("rh_pct") if o.get("rh_pct") is not None else (w.rh_mean if w else None),
            "tide_m": o.get("tide_m") if o.get("tide_m") is not None else (w.tide_max_m if w and use_tide_fallback else None)}


def _own(db: Session, day: date) -> dict:
    return {r.ward_id: {"rain_mm": r.rain_mm, "tmax_c": r.tmax_c, "rh_pct": r.rh_pct, "tide_m": r.tide_m}
            for r in db.query(ClimateObs).filter_by(day=day)}


def _tds_by_ward(db: Session, day: date) -> dict[int, tuple[float, str]]:
    """Max TDS per ward over the window: manual/CSV readings plus existing water_sample.tds (read-only)."""
    s = cfg().get("salinity_thresholds", {})
    since = day - timedelta(days=int(s.get("window_days", 14)))
    factor = float(s.get("ec_to_tds_factor", 0.64))
    out: dict[int, tuple[float, str]] = {}

    def put(w, v, src):
        if w is not None and v is not None and (w not in out or v > out[w][0]):
            out[w] = (round(v, 1), src)
    for r in db.query(SalinityReading).filter(SalinityReading.day > since - timedelta(days=0), SalinityReading.day <= day):
        v = r.tds_mg_l if r.tds_mg_l is not None else (r.conductivity_us_cm * factor if r.conductivity_us_cm is not None else None)
        put(r.ward_id, v, "manual" if r.source == "manual" else r.source)
    rows = (db.query(WaterSample.tds, Household.current_ward_id)
            .join(Household, Household.hh_id == WaterSample.hh_id)
            .filter(WaterSample.tds.isnot(None), WaterSample.collected_on > since, WaterSample.collected_on <= day))
    for tds, ward in rows:
        put(ward, float(tds), "water_sample")
    return out


def _waterlog_by_ward(db: Session, day: date) -> dict[int, list[WaterlogReport]]:
    out: dict[int, list[WaterlogReport]] = {}
    for r in db.query(WaterlogReport).filter(WaterlogReport.reported_on <= day, WaterlogReport.reported_on >= day - timedelta(days=30)):
        if day < r.reported_on + timedelta(days=max(1, r.days or 1)):
            out.setdefault(r.ward_id, []).append(r)
    return out


def score_ward(inp: dict, day: date, rain3: float | None, logs: list, tds: tuple | None) -> tuple[str, list, float | None, str | None]:
    """Level, drivers, heat index, heat-wave class for one ward-day. Pure maths on prepared inputs."""
    c = cfg()
    drivers, bands = [], {}
    hi = heat_index_c(inp.get("tmax_c"), inp.get("rh_pct"))
    hw = heat_wave(inp.get("tmax_c"), day)
    t = c["heat_thresholds"]["heat_index_c"]
    b = _band(hi, t["watch"], t["warning"], t["alert"])
    if hw:
        b = max(b, 3 if hw == "severe" else 2)
    if b:
        bands["heat"] = b
        drivers.append({"factor": "heat", "value": f"heat index {hi} C, Tmax {inp.get('tmax_c')} C" + (f", IMD {hw}" if hw else ""), "level": _lvl(b)})
    r = c["rain_thresholds"]
    b = _band(inp.get("rain_mm"), r["watch_mm"], r["warning_mm"], r["alert_mm"])
    if rain3 is not None and rain3 >= r["three_day_warning_mm"]:
        b = max(b, 2)
    if b:
        bands["rain"] = b
        drivers.append({"factor": "rain", "value": f"{inp.get('rain_mm')} mm today, {round(rain3 or 0, 1)} mm over 3 days", "level": _lvl(b)})
    w = c["waterlog_thresholds"]
    if logs:
        depth = max(x.depth_cm for x in logs)
        b = _band(depth, w["watch_cm"], w["warning_cm"], w["alert_cm"])
        if b and max(x.days for x in logs) >= w["long_days_bump"]:
            b = min(3, b + 1)
        if b:
            bands["waterlogging"] = b
            drivers.append({"factor": "waterlogging", "value": f"{depth} cm for {max(x.days for x in logs)} day(s), {len(logs)} report(s)", "level": _lvl(b)})
    tc = c["tide_thresholds"]
    b = _band(inp.get("tide_m"), tc["watch_m"], tc["warning_m"], tc["alert_m"])
    if any(x.kind in ("tide", "both") for x in logs):
        b = max(b, 2)                      # tide-reach flooding reported on the ground
    if b:
        bands["tide"] = b
        drivers.append({"factor": "tide", "value": f"tide {inp.get('tide_m')} m", "level": _lvl(b)})
    s = c["salinity_thresholds"]
    b = _band(tds[0] if tds else None, s["watch_tds"], s["warning_tds"], s["alert_tds"])
    if b:
        bands["salinity"] = b
        drivers.append({"factor": "salinity", "value": f"well TDS {tds[0]} mg/L ({tds[1]})", "level": _lvl(b)})
    top = max(bands.values(), default=0)
    if len(bands) >= int(c["compound_rule"]["min_drivers"]):
        top = max(top, 2)
        drivers.append({"factor": "compound", "value": f"{len(bands)} hazards at watch or above", "level": "warning"})
    return _lvl(top), drivers, hi, hw


def compute_hazards(db: Session, day: date | None = None) -> list[ClimateHazard]:
    """Compute (idempotent upsert) the hazard row for every active ward on `day`; raise E6 signals and heat drafts."""
    day = day or date.today()
    own, own1, own2 = _own(db, day), _own(db, day - timedelta(days=1)), _own(db, day - timedelta(days=2))
    tds, logs = _tds_by_ward(db, day), _waterlog_by_ward(db, day)
    rows = []
    for ward in db.query(GeoWard).filter(GeoWard.active.is_(True)).order_by(GeoWard.id):
        wid = ward.id
        inp = _inputs(db, wid, day, own.get(wid))
        rains = [inp["rain_mm"], _inputs(db, wid, day - timedelta(days=1), own1.get(wid))["rain_mm"],
                 _inputs(db, wid, day - timedelta(days=2), own2.get(wid))["rain_mm"]]
        rain3 = sum(x for x in rains if x is not None) if any(x is not None for x in rains) else None
        level, drivers, hi, hw = score_ward(inp, day, rain3, logs.get(wid, []), tds.get(wid))
        row = db.query(ClimateHazard).filter_by(ward_id=wid, day=day).first() or ClimateHazard(ward_id=wid, day=day)
        row.level, row.drivers, row.heat_index_c, row.heat_wave, row.inputs = level, drivers, hi, hw, inp
        db.add(row)
        db.flush()
        rows.append(row)
        _signal_and_draft(db, ward, row)
    return rows


def _signal_and_draft(db: Session, ward: GeoWard, row: ClimateHazard) -> None:
    if SEVERITIES.index(row.level) < 2:
        return
    top = next((d for d in row.drivers if d["factor"] != "compound"), row.drivers[0] if row.drivers else {})
    names = ", ".join(d["factor"] for d in row.drivers if d["factor"] != "compound")
    raise_signal(db, source_module="E6", dedup_key=f"hazard:{ward.id}:{row.day.isoformat()}", pillar="environment",
                 kind="climate_hazard", severity=row.level,
                 title_en=f"Ward {ward.ward_no} {ward.name_en}: climate hazard {row.level} ({names})",
                 title_ml=f"വാർഡ് {ward.ward_no} {ward.name_ml or ward.name_en}: കാലാവസ്ഥാ അപകടം {row.level}",
                 ward_id=ward.id, ref_table="w2_climate_hazard", ref_id=str(row.id),
                 detail={"day": row.day.isoformat(), "drivers": row.drivers, "heat_index_c": row.heat_index_c, "lead": top})
    if any(d["factor"] == "heat" and d["level"] in ("warning", "alert") for d in row.drivers):
        draft = db.query(HeatAlertDraft).filter_by(ward_id=ward.id, day=row.day).first() or HeatAlertDraft(ward_id=ward.id, day=row.day)
        en, ml = heat_draft_text(ward, row)
        draft.level, draft.text_en, draft.text_ml = row.level, en, ml
        draft.status = draft.status or "draft"
        db.add(draft)


def heat_draft_text(ward: GeoWard, row: ClimateHazard) -> tuple[str, str]:
    """Heat alert wording, English and Malayalam (machine-assisted; English is the reference). Draft only."""
    hi = f"{row.heat_index_c:.0f}" if row.heat_index_c is not None else "-"
    en = (f"Heat alert ({row.level}) for ward {ward.ward_no} {ward.name_en} on {row.day.isoformat()}. Feels-like temperature "
          f"about {hi} C. Drink water often, avoid work in the open between 11 am and 3 pm, keep children and the elderly "
          f"indoors and cool. Signs of heat stroke (confusion, very hot dry skin, fainting): move the person to shade, cool "
          f"them with water and go to the nearest hospital at once.")
    ml = (f"വാർഡ് {ward.ward_no} ({ward.name_ml or ward.name_en}) ൽ {row.day.isoformat()} ന് ചൂട് മുന്നറിയിപ്പ് ({row.level}). "
          f"അനുഭവപ്പെടുന്ന ചൂട് ഏകദേശം {hi} ഡിഗ്രി. ഇടയ്ക്കിടെ വെള്ളം കുടിക്കുക, രാവിലെ 11 മുതൽ ഉച്ചയ്ക്ക് 3 വരെ പുറംജോലി ഒഴിവാക്കുക, "
          f"കുട്ടികളെയും പ്രായമായവരെയും വീട്ടിനകത്ത് തണുപ്പിൽ നിർത്തുക. സൂര്യാഘാത ലക്ഷണങ്ങൾ (ആശയക്കുഴപ്പം, ചുട്ടുപൊള്ളുന്ന വരണ്ട ചർമ്മം, "
          f"തളർച്ച) കണ്ടാൽ തണലിലേക്ക് മാറ്റി വെള്ളം ഒഴിച്ച് തണുപ്പിച്ച് ഉടൻ അടുത്ത ആശുപത്രിയിൽ എത്തിക്കുക.")
    return en, ml


# ------------------------------------------------------------------ intake

def _ward_ok(db: Session, wid) -> int:
    try:
        wid = int(wid)
    except (TypeError, ValueError):
        raise ValueError("ward_id missing or not a number")
    if db.get(GeoWard, wid) is None:
        raise ValueError(f"unknown ward_id {wid}")
    return wid


def _day(v) -> date:
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"bad date '{v}' (use YYYY-MM-DD)")


def _result(ok: int, errs: list) -> dict:
    return {"ok": ok, "rejected": len(errs), "errors": errs[:20]}


def intake_obs(db: Session, rows: list[dict], source: str = "push") -> dict:
    ok, errs = 0, []
    for i, r in enumerate(rows, 1):
        try:
            wid, day = _ward_ok(db, r.get("ward_id")), _day(r.get("day") or r.get("date"))
            vals = {k: _num(r.get(k)) for k in ("rain_mm", "tmax_c", "tmin_c", "rh_pct", "tide_m")}
            if all(v is None for v in vals.values()):
                raise ValueError("no values")
            if vals["rh_pct"] is not None and not 0 <= vals["rh_pct"] <= 100:
                raise ValueError("rh_pct must be 0-100")
            if vals["rain_mm"] is not None and vals["rain_mm"] < 0:
                raise ValueError("rain_mm cannot be negative")
            row = db.query(ClimateObs).filter_by(ward_id=wid, day=day).first() or ClimateObs(ward_id=wid, day=day)
            for k, v in vals.items():
                if v is not None:
                    setattr(row, k, v)
            row.source = str(r.get("source") or source)[:16]
            db.add(row)
            ok += 1
        except ValueError as e:
            errs.append({"row": i, "reason": str(e)})
    db.flush()
    return _result(ok, errs)


def intake_salinity(db: Session, rows: list[dict], source: str, actor: str) -> dict:
    ok, errs = 0, []
    for i, r in enumerate(rows, 1):
        try:
            wid, day = _ward_ok(db, r.get("ward_id")), _day(r.get("day") or r.get("date"))
            tds, ec = _num(r.get("tds_mg_l")), _num(r.get("conductivity_us_cm"))
            if tds is None and ec is None:
                raise ValueError("give tds_mg_l or conductivity_us_cm")
            if (tds or 0) < 0 or (ec or 0) < 0:
                raise ValueError("value cannot be negative")
            db.add(SalinityReading(ward_id=wid, day=day, tds_mg_l=tds, conductivity_us_cm=ec,
                                   well_label=(r.get("well_label") or None), source=source, reported_by=actor))
            ok += 1
        except ValueError as e:
            errs.append({"row": i, "reason": str(e)})
    db.flush()
    return _result(ok, errs)


def add_waterlog(db: Session, d: dict, actor: str) -> WaterlogReport:
    wid = _ward_ok(db, d.get("ward_id"))
    kind = d.get("kind") or "rain"
    if kind not in WATERLOG_KINDS:
        raise ValueError(f"kind must be one of {', '.join(WATERLOG_KINDS)}")
    depth, days = _num(d.get("depth_cm")), int(_num(d.get("days")) or 1)
    if depth is None or depth < 0 or depth > 500:
        raise ValueError("depth_cm must be 0-500")
    if not 1 <= days <= 60:
        raise ValueError("days must be 1-60")
    row = WaterlogReport(ward_id=wid, reported_on=_day(d.get("reported_on") or date.today()), kind=kind, depth_cm=depth,
                         days=days, note=(d.get("note") or None) and str(d["note"])[:300], reported_by=actor)
    db.add(row)
    db.flush()
    return row


# ------------------------------------------------------------------ H8

def hi_link(db: Session, ward_id: int, onset: date) -> tuple[float | None, float | None]:
    """Ward heat index on the onset day and the max of the 3 days before it (None if never computed)."""
    def hi_on(d: date):
        h = db.query(ClimateHazard).filter_by(ward_id=ward_id, day=d).first()
        return h.heat_index_c if h else None
    prev = [x for x in (hi_on(onset - timedelta(days=k)) for k in (1, 2, 3)) if x is not None]
    return hi_on(onset), (max(prev) if prev else None)


def add_case(db: Session, d: dict, actor: str, role: str) -> ClimateCase:
    wid = _ward_ok(db, d.get("ward_id"))
    cat, cert, out = d.get("category"), d.get("certainty") or "suspected", d.get("outcome") or "unknown"
    if cat not in H8_CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(H8_CATEGORIES)}")
    if cert not in CERTAINTY or out not in OUTCOMES:
        raise ValueError("certainty or outcome not recognised")
    onset = _day(d.get("onset_on") or date.today())
    if onset > date.today():
        raise ValueError("onset_on is in the future")
    age = _num(d.get("age_years"))
    if age is not None and not 0 <= age <= 120:
        raise ValueError("age_years must be 0-120")
    sex = (d.get("sex") or "").upper()[:1] or None
    if sex not in (None, "M", "F", "O"):
        raise ValueError("sex must be M, F or O")
    if cat == "heat_death":
        out = "died"
    hi0, hi3 = hi_link(db, wid, onset)
    row = ClimateCase(ward_id=wid, onset_on=onset, category=cat, certainty=cert, outcome=out,
                      facility=(d.get("facility") or None), age_years=int(age) if age is not None else None, sex=sex,
                      patient_name=(d.get("patient_name") or None), hi_onset_c=hi0, hi_prev3_max_c=hi3,
                      reported_by=actor, reporter_role=role)
    db.add(row)
    db.flush()
    case_signals(db, row)
    return row


def case_signals(db: Session, c: ClimateCase) -> None:
    """H8 rules: any heat stroke / heat death = alert; drowning = warning; per-ward clusters in 7 days."""
    s = cfg()["h8_signals"]
    ward = db.get(GeoWard, c.ward_id)
    where = f"ward {ward.ward_no} {ward.name_en}" if ward else f"ward {c.ward_id}"
    base = dict(source_module="H8", pillar="human", kind="climate_illness", ward_id=c.ward_id, ref_table="w2_climate_case")

    def sig(key, sev, en, ml, detail):
        raise_signal(db, dedup_key=key, severity=sev, title_en=en, title_ml=ml, ref_id=str(c.id), detail=detail, **base)
    if c.category in ("heat_stroke", "heat_death"):
        what = "heat-related death" if c.category == "heat_death" else "heat stroke"
        sig(f"case:{c.id}", "alert", f"{what.capitalize()} ({c.certainty}) in {where}",
            f"{where}: {'ചൂടുമൂലമുള്ള മരണം' if c.category == 'heat_death' else 'സൂര്യാഘാതം'} ({c.certainty})",
            {"category": c.category, "onset": c.onset_on.isoformat(), "hi_onset_c": c.hi_onset_c})
        return
    if c.category == "drowning":
        sig(f"case:{c.id}", s["drowning"], f"Drowning ({c.certainty}) in {where}", f"{where}: മുങ്ങിമരണം/മുങ്ങൽ ({c.certainty})",
            {"category": c.category, "outcome": c.outcome})
        return
    since = c.onset_on - timedelta(days=6)
    q = db.query(ClimateCase).filter(ClimateCase.ward_id == c.ward_id, ClimateCase.onset_on >= since, ClimateCase.onset_on <= c.onset_on)
    n = lambda cats: q.filter(ClimateCase.category.in_(cats)).count()    # noqa: E731
    if c.category in HEAT_CATEGORIES:
        k = db.query(ClimateCase).filter(ClimateCase.ward_id == c.ward_id, ClimateCase.category.in_(HEAT_CATEGORIES),
                                         ClimateCase.onset_on >= c.onset_on - timedelta(days=2),
                                         ClimateCase.onset_on <= c.onset_on).count()
        if k >= s["heat_cluster_3d_warning"]:
            sig(f"heatcluster:{c.ward_id}:{c.onset_on.isocalendar()[:2]}", "warning", f"{k} heat illness cases in 3 days in {where}",
                f"{where}: 3 ദിവസത്തിനിടെ {k} ചൂട് രോഗകേസുകൾ", {"cases": k})
    elif c.category == "snake_bite" and n(["snake_bite"]) >= s["snake_bite_cluster"]:
        sig(f"snake:{c.ward_id}:{c.onset_on.isocalendar()[:2]}", "warning", f"Snake bite cluster in {where}", f"{where}: പാമ്പുകടി കേസുകൾ കൂടുന്നു",
            {"cases": n(["snake_bite"])})
    elif c.category == "flood_injury" and n(["flood_injury"]) >= s["flood_injury_cluster"]:
        sig(f"floodinj:{c.ward_id}:{c.onset_on.isocalendar()[:2]}", "warning", f"Flood injury cluster in {where}", f"{where}: വെള്ളപ്പൊക്ക പരിക്കുകൾ കൂടുന്നു",
            {"cases": n(["flood_injury"])})
    elif c.category in ("skin_infection", "wound_infection"):
        k = n(["skin_infection", "wound_infection"])
        sev = "warning" if k >= s["skin_infection_warning"] else "watch" if k >= s["skin_infection_watch"] else None
        if sev:
            sig(f"skin:{c.ward_id}:{c.onset_on.isocalendar()[:2]}", sev, f"{k} skin / wound infections in 7 days in {where}",
                f"{where}: 7 ദിവസത്തിനിടെ {k} ത്വക്ക്/മുറിവ് അണുബാധ", {"cases": k})


def weekly(db: Session, weeks: int = 8, ward_id: int | None = None) -> list[dict]:
    """Per ward per ISO week counts by category (raw counts; the API applies small-cell suppression)."""
    since = date.today() - timedelta(weeks=weeks)
    q = db.query(ClimateCase).filter(ClimateCase.onset_on >= since)
    if ward_id:
        q = q.filter(ClimateCase.ward_id == ward_id)
    agg: dict[tuple, dict] = {}
    for c in q:
        y, w, _ = c.onset_on.isocalendar()
        r = agg.setdefault((c.ward_id, y, w), {"ward_id": c.ward_id, "iso_year": y, "iso_week": w, "total": 0,
                                               **{k: 0 for k in H8_CATEGORIES}})
        r[c.category] += 1
        r["total"] += 1
    return sorted(agg.values(), key=lambda r: (r["iso_year"], r["iso_week"], r["ward_id"]))


def npcch_rows(db: Session, start: date, end: date) -> tuple[list[str], list[list]]:
    """PLACEHOLDER NPCCHH daily heat-related illness export: one row per facility per day (no names)."""
    c = cfg()["npcch_export"]
    agg: dict[tuple, dict] = {}
    q = db.query(ClimateCase).filter(ClimateCase.onset_on >= start, ClimateCase.onset_on <= end,
                                     ClimateCase.category.in_(HEAT_CATEGORIES))
    for x in q:
        r = agg.setdefault((x.onset_on, x.facility or "unknown"), dict.fromkeys(c["columns"][3:10], 0))
        conf = x.certainty == "confirmed"
        if x.category == "heat_stroke":
            r["heat_stroke_confirmed" if conf else "heat_stroke_suspected"] += 1
        elif x.category == "heat_death":
            r["heat_deaths_confirmed" if conf else "heat_deaths_suspected"] += 1
        else:
            r[x.category] += 1
        r["total_heat_cases"] += 1
    out = [[d.isoformat(), c["district_label"], fac, *[r[k] for k in c["columns"][3:10]], "mo_dso_review"]
           for (d, fac), r in sorted(agg.items())]
    return c["columns"], out


# ------------------------------------------------------------------ jobs

def poll_imd(db: Session) -> dict:
    """Disabled-by-default IMD poller. Even when enabled it only calls app.imd.fetch (itself NotReady until IMD
    access exists); no network call is made here."""
    if not cfg().get("imd_source", {}).get("enabled"):
        return {"enabled": False}
    from .. import imd
    try:
        return {"enabled": True, "result": imd.fetch(db)}
    except imd.NotReady as e:
        return {"enabled": True, "not_ready": str(e)}


def backfill_links(db: Session) -> int:
    n = 0
    for c in db.query(ClimateCase).filter(ClimateCase.hi_onset_c.is_(None), ClimateCase.onset_on >= date.today() - timedelta(days=14)):
        a, b = hi_link(db, c.ward_id, c.onset_on)
        if a is not None or b is not None:
            c.hi_onset_c, c.hi_prev3_max_c = a, b
            n += 1
    return n


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Hourly-safe: poll IMD (if enabled), recompute today's ward hazards, signals, drafts, case heat-index links."""
    today = today or date.today()
    imd = poll_imd(db)
    rows = compute_hazards(db, today)
    linked = backfill_links(db)
    db.commit()
    levels: dict[str, int] = {}
    for r in rows:
        levels[r.level] = levels.get(r.level, 0) + 1
    return {"imd": imd, "wards": len(rows), "levels": levels, "case_links": linked}
