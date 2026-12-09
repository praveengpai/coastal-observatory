"""Logic for the animal-side modules A4 rabies, A5 avian influenza, A6 leptospirosis reservoirs, A7 fish health and
A10 NADRES. Rules raise signals through common.raise_signal (source_module A4 / A5 / A6 / A7 / A10). Pure helpers
(haversine, zone_membership, lepto_score, parse_nadres_csv) have no database access so they are easy to test."""
import csv
import io
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from . import config
from .common import raise_signal
from .core_tables import AnimalEvent, AnimalHolding, OhSite
from .zoo_tables import (OhZooAiContact, OhZooBite, OhZooFishKill, OhZooNadres, OhZooPepDose, OhZooRodentSurvey)

# ------------------------------------------------------------------ shared helpers
CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_]{2,15}$")        # sticker codes only: no spaces, so no names
POULTRY = ("chicken", "duck", "other_poultry")
# National Guidelines for Rabies Prophylaxis (NCDC / NRCP, 2019): intradermal Updated Thai Red Cross days 0,3,7,28; intramuscular Essen days 0,3,7,14,28
PEP_DAYS = {"id": (0, 3, 7, 28), "im": (0, 3, 7, 14, 28)}
PEP_OVERDUE_GRACE = 2                                             # no Indian standard; proposal, confirm with experts
RIG_WINDOW_DAYS = 1                                               # NRCP 2019: category III needs RIG as early as possible; none by day 1 -> warning
RIG_ALERT_DAYS = 7                                                # NRCP 2019: RIG may still be given up to day 7 after the first vaccine dose; none by day 7 -> alert
# Kerala Health Department leptospirosis guidance targets the monsoon and post-flood period (doxycycline prophylaxis for exposed groups)
MONSOON_MONTHS = (6, 7, 8, 9, 10, 11)                             # SW monsoon + NE monsoon
LEPTO_RAIN_3D_MM = 50.0                                           # no Indian standard for the 3-day total; proposal, confirm with experts
LEPTO_RAIN_1D_MM = 64.5                                           # IMD "heavy rainfall" is 64.5-115.5 mm in 24 h; any single day at or above this also triggers


def iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ------------------------------------------------------------------ A4 rabies
def pep_due_dates(start: date, schedule: str) -> list[tuple[int, date]]:
    return [(d, start + timedelta(days=d)) for d in PEP_DAYS[schedule]]


def make_doses(db: Session, bite: OhZooBite) -> None:
    """Create the dose rows for a category II / III exposure (idempotent)."""
    if bite.who_category == "I" or not bite.pep_schedule:
        return
    have = {d.day for d in db.query(OhZooPepDose).filter_by(bite_id=bite.id)}
    for day, due in pep_due_dates(bite.pep_start or bite.bite_date, bite.pep_schedule):
        if day not in have:
            db.add(OhZooPepDose(bite_id=bite.id, day=day, due_date=due))
    db.flush()


def overdue_doses(db: Session, today: date) -> list[tuple[OhZooPepDose, OhZooBite]]:
    cutoff = today - timedelta(days=PEP_OVERDUE_GRACE)
    rows = (db.query(OhZooPepDose, OhZooBite).join(OhZooBite, OhZooBite.id == OhZooPepDose.bite_id)
            .filter(OhZooPepDose.given.is_(False), OhZooPepDose.due_date < cutoff).all())
    return rows


def rig_missing(b: OhZooBite, today: date) -> bool:
    """Category III with no RIG recorded by the day after the bite."""
    if b.who_category != "III":
        return False
    deadline = b.bite_date + timedelta(days=RIG_WINDOW_DAYS)
    if b.rig_given and (b.rig_date is None or b.rig_date <= deadline):
        return False
    if b.rig_given:                          # given, but late: no further nudge
        return False
    return today > deadline


def rig_severity(b: OhZooBite, today: date) -> str:
    """warning from day 1; alert once RIG_ALERT_DAYS have passed with still none recorded."""
    return "alert" if (today - b.bite_date).days >= RIG_ALERT_DAYS else "warning"


def run_bite_rules(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    out = {"rig": 0, "animal": 0, "pep_wards": 0}
    for b in db.query(OhZooBite).filter(OhZooBite.who_category == "III", OhZooBite.rig_given.is_(False)):
        if rig_missing(b, today):
            raise_signal(db, source_module="A4", dedup_key=f"rig:{b.id}", pillar="human", kind="rabies_rig_missing",
                         severity=rig_severity(b, today), ward_id=b.ward_id, site_code=b.site_code, ref_table="oh_zoo_bite",
                         ref_id=str(b.id), title_en="Category III bite with no rabies immunoglobulin recorded within 1 day",
                         title_ml="കാറ്റഗറി III കടി: 1 ദിവസത്തിനകം റാബീസ് ഇമ്യൂണോഗ്ലോബുലിൻ രേഖപ്പെടുത്തിയിട്ടില്ല",
                         detail={"bite_date": b.bite_date.isoformat(), "days_since_bite": (today - b.bite_date).days})
            out["rig"] += 1
    by_animal = defaultdict(list)
    for b in db.query(OhZooBite).filter(OhZooBite.animal_event_id.isnot(None)):
        by_animal[b.animal_event_id].append(b)
    for aid, bites in by_animal.items():
        ev = db.get(AnimalEvent, aid)
        died = any(x.outcome == "died" for x in bites)
        if not (died or (ev and ev.kind == "rabid_suspect")):
            continue
        cats = defaultdict(int)
        for x in bites:
            cats[x.who_category] += 1
        raise_signal(db, source_module="A4", dedup_key=f"animal:{aid}", pillar="animal", kind="rabies_animal_suspect",
                     severity="alert", ward_id=(ev.ward_id if ev else None) or bites[0].ward_id,
                     site_code=(ev.site_code if ev else None) or bites[0].site_code, lat=ev.lat if ev else None,
                     lon=ev.lon if ev else None, ref_table="animal_event", ref_id=str(aid),
                     title_en=f"Biting animal died or is a rabies suspect: {len(bites)} exposed person(s) need PEP review",
                     title_ml="കടിച്ച മൃഗം ചത്തു / റാബീസ് സംശയം: എക്സ്പോഷർ ഉള്ളവരുടെ PEP പരിശോധിക്കുക",
                     detail={"exposure_ids": sorted(x.id for x in bites), "n_exposed": len(bites),
                             "by_category": dict(cats), "outcome": "died" if died else "rabid_suspect"})
        out["animal"] += 1
    per_ward = defaultdict(set)
    for dose, b in overdue_doses(db, today):
        per_ward[b.ward_id or 0].add(b.id)
    n_by_ward = defaultdict(int)
    for dose, b in overdue_doses(db, today):
        n_by_ward[b.ward_id or 0] += 1
    for w, bites in per_ward.items():
        raise_signal(db, source_module="A4", dedup_key=f"pep:{w}:{iso_week(today)}", pillar="human",
                     kind="rabies_pep_overdue", severity="watch", ward_id=w or None,
                     title_en=f"{len(bites)} bite patient(s) have an overdue rabies vaccine dose in this ward",
                     title_ml="റാബീസ് വാക്സിൻ ഡോസ് വൈകിയവർ", detail={"patients": len(bites), "doses": n_by_ward[w],
                                                                    "week": iso_week(today)})
        out["pep_wards"] += 1
    db.flush()
    return out


def pep_completion(db: Session, ward_id: int | None = None) -> dict:
    """Share of category II/III patients with every scheduled dose given."""
    q = db.query(OhZooBite).filter(OhZooBite.who_category.in_(("II", "III")))
    if ward_id is not None:
        q = q.filter(OhZooBite.ward_id == ward_id)
    bites = q.all()
    done = 0
    for b in bites:
        ds = db.query(OhZooPepDose).filter_by(bite_id=b.id).all()
        if ds and all(d.given for d in ds):
            done += 1
    return {"eligible": len(bites), "completed": done, "pct": round(100 * done / len(bites), 1) if bites else None}


def dog_vaccination_coverage(db: Session, ward_id: int | None = None) -> dict:
    q = db.query(AnimalHolding).filter(AnimalHolding.species == "dog")
    if ward_id is not None:
        q = q.filter(AnimalHolding.ward_id == ward_id)
    n = v = 0
    for h in q:
        n += h.count or 0
        v += min(h.vaccinated or 0, h.count or 0)
    return {"dogs": n, "vaccinated": v, "pct": round(100 * v / n, 1) if n else None}


# ------------------------------------------------------------------ A5 avian influenza
# DAHD Action Plan for Prevention, Control and Containment of Avian Influenza (revised 2021): any unusual poultry mortality must be reported;
# the plan fixes no number, so these two triggers are proposals, confirm with experts
AI_DEAD_N, AI_DEAD_PCT = 10, 20.0
AI_INFECTED_KM, AI_SURVEILLANCE_KM = 1.0, 10.0       # DAHD Action Plan (2021): infected zone 1 km, surveillance zone 10 km around the epicentre


def ai_mortality(db: Session, today: date | None = None, days: int = 7) -> list[dict]:
    """Per ward, last `days` days: birds dead, flock at risk, % dead, and whether the alert rule fires
    (>= 10 birds dead, or >= 20% of the at-risk flock)."""
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    evs = db.query(AnimalEvent).filter(AnimalEvent.kind.in_(("poultry_dieoff", "duck_dieoff"))).all()
    wards = defaultdict(lambda: {"dead": 0, "at_risk": 0, "events": 0})
    for e in evs:
        d = e.onset or e.reported_on
        if not d or d < start or d > today or (e.species and e.species not in POULTRY):
            continue
        w = wards[e.ward_id or 0]
        w["dead"] += e.n_dead or 0
        w["at_risk"] += e.n_at_risk or 0
        w["events"] += 1
    out = []
    for wid, w in wards.items():
        at_risk, basis = w["at_risk"], "events"
        if not at_risk and wid:
            at_risk = sum(h.count or 0 for h in db.query(AnimalHolding).filter(
                AnimalHolding.ward_id == wid, AnimalHolding.species.in_(POULTRY)))
            basis = "holdings"
        pct = round(100 * w["dead"] / at_risk, 1) if at_risk else None
        out.append({"ward_id": wid or None, "dead": w["dead"], "at_risk": at_risk, "at_risk_basis": basis,
                    "pct_dead": pct, "events": w["events"],
                    "triggered": w["dead"] >= AI_DEAD_N or (pct is not None and pct >= AI_DEAD_PCT)})
    return sorted(out, key=lambda r: (-r["dead"], r["ward_id"] or 0))


def run_ai_rules(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    n = 0
    for r in ai_mortality(db, today):
        if r["triggered"]:
            raise_signal(db, source_module="A5", dedup_key=f"mort:{r['ward_id'] or 0}:{iso_week(today)}",
                         pillar="animal", kind="avian_mortality", severity="alert", ward_id=r["ward_id"],
                         title_en=f"Backyard poultry/duck deaths: {r['dead']} birds in 7 days"
                                  + (f" ({r['pct_dead']}% of flock)" if r["pct_dead"] is not None else ""),
                         title_ml="കോഴി/താറാവ് കൂട്ടമരണം: പക്ഷിപ്പനി സംശയിക്കുക", detail=r)
            n += 1
    db.flush()
    return n


def zone_membership(lat: float, lon: float, points: list[dict], infected_km: float = AI_INFECTED_KM,
                    surveillance_km: float = AI_SURVEILLANCE_KM) -> list[dict]:
    """Classify located points (dicts with lat, lon) as infected (<= infected_km), surveillance (<= surveillance_km,
    beyond the infected zone) or outside. Returns the points inside either zone with distance_km and zone."""
    res = []
    for p in points:
        if p.get("lat") is None or p.get("lon") is None:
            continue
        d = haversine_km(lat, lon, p["lat"], p["lon"])
        z = "infected" if d <= infected_km else "surveillance" if d <= surveillance_km else None
        if z:
            res.append({**p, "distance_km": round(d, 3), "zone": z})
    return res


def compute_zone_members(db: Session, lat: float, lon: float, infected_km=AI_INFECTED_KM, surveillance_km=AI_SURVEILLANCE_KM) -> dict:
    from ..models import Household
    poultry = defaultdict(int)
    for h in db.query(AnimalHolding).filter(AnimalHolding.species.in_(POULTRY)):
        poultry[h.hh_id] += h.count or 0
    hhs = db.query(Household.hh_id, Household.lat, Household.lon, Household.current_ward_id,
                   Household.issued_ward_id).all()
    pts = [{"hh_id": h, "lat": la, "lon": lo, "ward_id": cw or iw, "poultry": poultry.get(h, 0)}
           for h, la, lo, cw, iw in hhs if la is not None and lo is not None]
    inside = zone_membership(lat, lon, pts, infected_km, surveillance_km)
    out = {"unlocated_households_with_poultry": sum(1 for h, la, lo, *_ in hhs if (la is None or lo is None)
                                                    and poultry.get(h)),
           "radii_km": {"infected": infected_km, "surveillance": surveillance_km}}
    for z in ("infected", "surveillance"):
        members = [p for p in inside if p["zone"] == z]
        wards = defaultdict(lambda: {"households": 0, "poultry": 0})
        for p in members:
            wards[p["ward_id"]]["households"] += 1
            wards[p["ward_id"]]["poultry"] += p["poultry"]
        out[z] = {"wards": [{"ward_id": w, **v} for w, v in sorted(wards.items(), key=lambda kv: (kv[0] is None, kv[0]))],
                  "households": [{"hh_id": p["hh_id"], "ward_id": p["ward_id"], "poultry": p["poultry"],
                                  "distance_km": p["distance_km"]} for p in members if p["poultry"] > 0],
                  "n_households": len(members), "poultry_total": sum(p["poultry"] for p in members)}
    return out


def watch_status(c: OhZooAiContact, today: date) -> dict:
    left = (c.watch_until - today).days
    return {"watching": left >= 0, "days_left": max(left, 0)}


def contact_signal(db: Session, c: OhZooAiContact) -> None:
    if c.fever:
        raise_signal(db, source_module="A5", dedup_key=f"contact:{c.id}", pillar="human", kind="ai_febrile_contact",
                     severity="alert", ward_id=c.ward_id, ref_table="oh_zoo_ai_contact", ref_id=str(c.id),
                     title_en="Person exposed to infected birds now has fever: swab and isolate per protocol",
                     title_ml="പക്ഷിപ്പനി ബാധിത പക്ഷികളുമായി സമ്പർക്കം: പനി - സ്വാബ് എടുക്കുക",
                     detail={"exposure_date": c.exposure_date.isoformat(), "swab_sent": c.swab_sent,
                             "zone_id": c.zone_id})


# ------------------------------------------------------------------ A6 leptospirosis
LEPTO_SIGNS = {"jaundice", "abortion", "haematuria", "hemoglobinuria", "red_urine", "kidney_failure", "uveitis",
               "yellow_mucosa", "stillbirth"}
LEPTO_SPECIES = ("cattle", "buffalo", "dog")


def lepto_score(*, trap_success_pct: float | None = None, count_index: int = 0, positive_rodents: int = 0,
                suggestive_events: int = 0, rain_3d_mm: float = 0.0, flooded: bool = False,
                month: int = 1, rain_max_1d_mm: float = 0.0) -> dict:
    """Ward leptospirosis reservoir score (0-14). Points:
      rodent index   0-3  trap success >=10% 3, >=5% 2, >0 1; or sighting/burrow count >=10 3, >=5 2, >=1 1 (higher wins)
      rodent positive 3   any rodent Leptospira positive in the last 60 days
      animal illness 0-3  cattle/buffalo/dog events with jaundice, abortion, red urine ...: 1 event 1, 2 events 2, 3+ 3
      heavy rain     0-3  rain in last 3 days >=100 mm 3, >=50 mm 2, >=25 mm 1
      flood          2    flood flag in the ward in the last 7 days
    Level: >=8 warning, >=5 watch, else normal. A signal is raised only in monsoon months (Jun-Nov) or after
    heavy rain (>=50 mm in 3 days, or any single day >=64.5 mm, the IMD "heavy rain" lower limit)."""
    p = {"rodent_index": 0, "rodent_positive": 0, "animal_illness": 0, "heavy_rain": 0, "flood": 0}
    t = trap_success_pct or 0
    p["rodent_index"] = max(3 if t >= 10 else 2 if t >= 5 else 1 if t > 0 else 0,
                            3 if count_index >= 10 else 2 if count_index >= 5 else 1 if count_index >= 1 else 0)
    p["rodent_positive"] = 3 if positive_rodents > 0 else 0
    p["animal_illness"] = min(3, suggestive_events)
    p["heavy_rain"] = 3 if rain_3d_mm >= 100 else 2 if rain_3d_mm >= 50 else 1 if rain_3d_mm >= 25 else 0
    p["flood"] = 2 if flooded else 0
    total = sum(p.values())
    level = "warning" if total >= 8 else "watch" if total >= 5 else "normal"
    gate = month in MONSOON_MONTHS or rain_3d_mm >= LEPTO_RAIN_3D_MM or rain_max_1d_mm >= LEPTO_RAIN_1D_MM
    return {"points": p, "total": total, "level": level, "season_or_rain": gate,
            "signal": level if (gate and level != "normal") else None}


def lepto_scores(db: Session, today: date | None = None) -> list[dict]:
    from ..models import Household, Weather, WaterSample
    today = today or date.today()
    d30, d60, d7 = today - timedelta(days=30), today - timedelta(days=60), today - timedelta(days=7)
    wrows = db.query(Weather).filter(Weather.day > today - timedelta(days=3), Weather.day <= today).all()
    rain = sum(w.rain_mm or 0 for w in wrows)
    rain_1d = max((w.rain_mm or 0 for w in wrows), default=0.0)
    traps, caught, counts, pos = defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int)
    for s in db.query(OhZooRodentSurvey).filter(OhZooRodentSurvey.survey_date >= d60,
                                                OhZooRodentSurvey.survey_date <= today):
        if s.lepto_positive:
            pos[s.ward_id] += s.lepto_positive
        if s.survey_date < d30:
            continue
        if s.method == "trap":
            traps[s.ward_id] += s.traps_set or 0
            caught[s.ward_id] += s.rodents_caught or 0
        else:
            counts[s.ward_id] = max(counts[s.ward_id], s.rodents_caught or 0)
    ev = defaultdict(int)
    for e in db.query(AnimalEvent).filter(AnimalEvent.species.in_(LEPTO_SPECIES), AnimalEvent.kind.in_(
            ("sick_animal", "dead_animal"))):
        d = e.onset or e.reported_on
        if d and d30 <= d <= today and e.ward_id and LEPTO_SIGNS & set((e.signs or "").lower().split()):
            ev[e.ward_id] += 1
    flooded = set()
    ward_of = dict(db.query(Household.hh_id, Household.current_ward_id))
    for hh, in db.query(WaterSample.hh_id).filter(WaterSample.flooded_7d.is_(True), WaterSample.collected_on >= d7):
        if hh and ward_of.get(hh):
            flooded.add(ward_of[hh])
    wards = set(traps) | set(counts) | set(pos) | set(ev) | flooded
    out = []
    for w in sorted(wards):
        tsp = round(100 * caught[w] / traps[w], 1) if traps[w] else None
        r = lepto_score(trap_success_pct=tsp, count_index=counts[w], positive_rodents=pos[w], suggestive_events=ev[w],
                        rain_3d_mm=rain, flooded=w in flooded, month=today.month, rain_max_1d_mm=rain_1d)
        out.append({"ward_id": w, "trap_success_pct": tsp, "rain_3d_mm": round(rain, 1), "rain_max_1d_mm": round(rain_1d, 1), **r})
    return out


def run_lepto_rules(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    n = 0
    for r in lepto_scores(db, today):
        if r["signal"]:
            raise_signal(db, source_module="A6", dedup_key=f"lepto:{r['ward_id']}:{iso_week(today)}", pillar="animal",
                         kind="lepto_reservoir", severity=r["signal"], ward_id=r["ward_id"],
                         title_en=f"Leptospirosis reservoir score {r['total']}/14 ({r['level']}) in this ward",
                         title_ml="എലിപ്പനി സാധ്യത: റിസർവോയർ സ്കോർ ഉയർന്നു", detail=r)
            n += 1
    db.flush()
    return n


# ------------------------------------------------------------------ A7 fish health
NOTIFIABLE_FARM = ("wssv", "ahpnd", "ems", "ehp", "eus", "khv", "tilv", "nnv", "iridovirus")


def nearest_cell(db: Session, lat: float, lon: float, max_km: float = 15.0) -> str | None:
    best, bd = None, max_km
    for s in db.query(OhSite).filter(OhSite.kind == "coastal_cell", OhSite.lat.isnot(None)):
        d = haversine_km(lat, lon, s.lat, s.lon)
        if d <= bd:
            best, bd = s.code, d
    return best


def vibrio_level(db: Session, cell_code: str | None, today: date | None = None) -> str | None:
    """Latest E4 Vibrio index level for the cell; None if the E4 table does not exist yet."""
    if not cell_code:
        return None
    try:
        from .env_tables import VibrioIndex
        if not inspect(db.get_bind()).has_table("oh_env_vibrio_index"):
            return None
        r = (db.query(VibrioIndex).filter(VibrioIndex.cell_code == cell_code, VibrioIndex.day <= (today or date.today()))
             .order_by(VibrioIndex.day.desc()).first())
        return None if r is None else str(r.level)
    except Exception:
        return None


def fish_kill_signal(db: Session, ev: AnimalEvent, fk: OhZooFishKill) -> None:
    cell = None
    if ev.oh_site_code:
        s = db.get(OhSite, ev.oh_site_code)
        cell = (s.cell_code or (s.code if s.kind == "coastal_cell" else None)) if s else None
    if not cell and ev.lat is not None and ev.lon is not None:
        cell = nearest_cell(db, ev.lat, ev.lon)
    fk.cell_code = cell
    fk.vibrio_level = vibrio_level(db, cell, ev.reported_on)
    detail = {"est_numbers": fk.est_numbers, "fish_species": fk.fish_species, "water_colour": fk.water_colour,
              "odour": fk.odour, "do_mgl": fk.do_mgl, "cell_code": cell, "vibrio_index_level": fk.vibrio_level}
    raise_signal(db, source_module="A7", dedup_key=f"fk:{ev.id}", pillar="environment", kind="fish_kill",
                 severity="warning", ward_id=ev.ward_id, site_code=ev.site_code, oh_site_code=ev.oh_site_code,
                 lat=ev.lat, lon=ev.lon, ref_table="animal_event", ref_id=str(ev.id),
                 title_en="Fish kill reported" + (f" (Vibrio index {fk.vibrio_level} in cell {cell})" if fk.vibrio_level else ""),
                 title_ml="മത്സ്യക്കൂട്ടമരണം റിപ്പോർട്ട് ചെയ്തു", detail=detail)


def farm_signal(db: Session, f) -> bool:
    dz = (f.disease_suspected or "").lower()
    notifiable = any(k in dz for k in NOTIFIABLE_FARM)
    if notifiable or (f.mortality_pct or 0) >= 30:
        raise_signal(db, source_module="A7", dedup_key=f"farm:{f.id}", pillar="animal", kind="farm_disease",
                     severity="watch", ref_table="oh_zoo_farm", ref_id=str(f.id),
                     title_en=f"{f.species.title()} farm {f.farm_code}: {f.disease_suspected or 'high mortality'}"
                              + (f", {f.mortality_pct}% mortality" if f.mortality_pct is not None else ""),
                     title_ml="അക്വാകൾച്ചർ ഫാമിൽ രോഗസംശയം",
                     detail={"farm_code": f.farm_code, "disease": f.disease_suspected, "mortality_pct": f.mortality_pct,
                             "antibiotic_used": f.antibiotic_used})
        return True
    return False


# ------------------------------------------------------------------ A10 NADRES
RISK_LEVELS = ("no_risk", "low", "moderate", "high", "very_high")
_RISK_MAP = {"very_high": "very_high", "veryhigh": "very_high", "extreme": "very_high", "high": "high",
             "moderate": "moderate", "medium": "moderate", "low": "low", "no_risk": "no_risk", "norisk": "no_risk",
             "nil": "no_risk", "none": "no_risk", "no": "no_risk"}
_HEADS = {"district": ("district", "district_name"), "month": ("month", "forecast_month", "period"),
          "disease": ("disease", "disease_name"), "risk": ("risk_level", "risk", "level")}
DEFAULT_SENTINEL = ("fmd", "foot and mouth", "foot-and-mouth", "brucellosis", "haemorrhagic septicaemia",
                    "hemorrhagic septicemia", "black quarter", "anthrax", "ppr", "peste des petits", "lumpy skin",
                    "avian influenza", "ranikhet", "newcastle", "rabies", "leptospirosis", "swine fever",
                    "theileriosis", "babesiosis", "mastitis", "sheep pox", "goat pox")


def norm_risk(v: str) -> str | None:
    return _RISK_MAP.get(re.sub(r"[\s\-]+", "_", (v or "").strip().lower()))


def norm_month(v: str) -> date | None:
    v = (v or "").strip()
    for f in ("%Y-%m", "%Y-%m-%d", "%b %Y", "%B %Y", "%m/%Y", "%b-%Y", "%B-%Y", "%d/%m/%Y"):
        try:
            d = datetime.strptime(v, f).date()
            return d.replace(day=1)
        except ValueError:
            pass
    return None


def parse_nadres_csv(text: str) -> tuple[list[dict], list[dict]]:
    """CSV with district, month, disease, risk_level -> (rows, errors). Bad lines are reported, not fatal."""
    rows, errs = [], []
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    fields = {re.sub(r"\s+", "_", (f or "").strip().lower()): f for f in (rd.fieldnames or [])}
    col = {}
    for k, names in _HEADS.items():
        col[k] = next((fields[n] for n in names if n in fields), None)
    if not all(col.values()):
        return [], [{"line": 1, "error": "Header must have district, month, disease, risk_level"}]
    for i, r in enumerate(rd, start=2):
        dist, dz = (r[col["district"]] or "").strip(), re.sub(r"\s+", " ", (r[col["disease"]] or "").strip().lower())
        m, lv = norm_month(r[col["month"]]), norm_risk(r[col["risk"]])
        if not dist and not dz:
            continue
        if not (dist and dz and m and lv):
            errs.append({"line": i, "error": "need district, disease, month (YYYY-MM) and a risk level "
                                              "(very_high|high|moderate|low|no_risk)"})
            continue
        rows.append({"district": dist.title(), "month": m, "disease": dz, "risk_level": lv})
    return rows, errs


def upsert_nadres(db: Session, rows: list[dict], source: str = "csv") -> int:
    n = 0
    for r in rows:
        row = db.query(OhZooNadres).filter_by(district=r["district"], month=r["month"], disease=r["disease"]).first()
        if row is None:
            row = OhZooNadres(district=r["district"], month=r["month"], disease=r["disease"])
            db.add(row)
        row.risk_level, row.source, row.loaded_at = r["risk_level"], source, datetime.utcnow()
        n += 1
    db.flush()
    return n


def nadres_cfg() -> dict:
    return config.partners().get("nadres", {})


def configured_districts() -> list[str]:
    return [d.strip().title() for d in nadres_cfg().get("district_names", [])]


def sentinel_relevant(disease: str) -> bool:
    keys = [k.lower() for k in (nadres_cfg().get("sentinel_diseases") or DEFAULT_SENTINEL)]
    d = disease.lower()
    return any(re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", d) for k in keys)


def run_nadres_rules(db: Session, today: date | None = None) -> int:
    today = today or date.today()
    this_m = today.replace(day=1)
    next_m = (this_m + timedelta(days=32)).replace(day=1)
    dists = set(configured_districts())
    n = 0
    for f in db.query(OhZooNadres).filter(OhZooNadres.month.in_((this_m, next_m)),
                                          OhZooNadres.risk_level.in_(("high", "very_high"))):
        if (dists and f.district not in dists) or not sentinel_relevant(f.disease):
            continue
        raise_signal(db, source_module="A10", dedup_key=f"nadres:{f.district}:{f.month.isoformat()}:{f.disease}",
                     pillar="animal", kind="nadres_forecast", severity="watch", ref_table="oh_zoo_nadres",
                     ref_id=str(f.id),
                     title_en=f"NADRES forecast: {f.risk_level.replace('_', ' ')} risk of {f.disease} in "
                              f"{f.district}, {f.month:%b %Y}",
                     title_ml="NADRES പ്രവചനം: മൃഗരോഗ സാധ്യത ഉയർന്നു",
                     detail={"district": f.district, "month": f.month.isoformat(), "disease": f.disease,
                             "risk_level": f.risk_level})
        n += 1
    db.flush()
    return n


def fetch_nadres(db: Session) -> dict:
    """Disabled-by-default connector. NADRES v2 publishes monthly bulletins (PDF) and a web portal; no public API is
    confirmed, so this only works if partners.json nadres.enabled is true and nadres.url points to an https CSV
    (district, month, disease, risk_level). Otherwise use the CSV upload / manual entry."""
    cfg = nadres_cfg()
    if not cfg.get("enabled"):
        return {"enabled": False, "fetched": 0, "note": "NADRES fetch is disabled; upload a CSV or enter forecasts."}
    url = cfg.get("url") or ""
    if not url.startswith("https://"):
        return {"enabled": True, "fetched": 0, "note": "nadres.url must be an https URL (to be confirmed)."}
    import urllib.request
    with urllib.request.urlopen(url, timeout=20) as r:          # noqa: S310 (https checked above)
        text = r.read(5_000_000).decode("utf-8", "replace")
    rows, errs = parse_nadres_csv(text)
    return {"enabled": True, "fetched": upsert_nadres(db, rows, "fetch"), "errors": errs[:20]}


def run_all_rules(db: Session, today: date | None = None) -> dict:
    return {"A4": run_bite_rules(db, today), "A5": run_ai_rules(db, today), "A6": run_lepto_rules(db, today),
            "A10": run_nadres_rules(db, today)}
