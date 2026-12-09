"""Synthetic household sample for the analysis page (demo=1).

Standard library only. Deterministic for a given seed: every draw comes from
one random.Random(seed). Rows carry exactly the keys of "The analysis frame"
table in docs/ANALYSIS_ENGINE.md. Run as a script for a short summary.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

START = date(2026, 12, 9)
N_WARDS = 16
HOUSES_PER_WARD = 10
HOT_WARDS = {3, 4, 11}          # higher flooding and septic tanks near water
SEA_WARDS = {1, 2}              # higher TDS

WARD_NAMES = [
    "Edavanakkad North", "Nayarambalam Beach", "Kadappuram Kadavu", "Thuruthy Shore",
    "Pallippuram", "Vazhakkala Colony", "Mullakkal Colony", "Puthenthode",
    "Vellanikkara Beach", "Kanthalloor", "Thekkumuri", "Ayyampilly",
    "Pudukad Kadavu", "Mannamkuzhi", "Kodungal Shore", "Valiyaparambu",
]

SRC_NAMES = ["municipal", "open_well", "borewell", "public_well", "tanker", "bottled", "public_tap"]
SRC_WEIGHTS = [40, 25, 10, 8, 7, 5, 5]
WELLS = {"open_well", "borewell", "public_well"}
VIBRIO = ["v_cholerae", "v_parahaemolyticus", "v_vulnificus"]

# Survey answers that may be left blank in real data (about 3% each).
NONCRITICAL = (
    "boils", "stores_water", "tank_never_cleaned", "toilet", "septic_flooded",
    "open_defecation", "handwash_soap", "stagnant_water", "garbage_unsafe",
    "water_unacceptable", "water_temp",
)


def _logistic(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _risk(cfu: float) -> str:
    if cfu < 1:
        return "none"
    if cfu <= 10:
        return "low"
    if cfu <= 100:
        return "intermediate"
    return "high"


def _tds_band(tds: float) -> str:
    if tds <= 500:
        return "acceptable"
    if tds <= 2000:
        return "permissible"
    return "unacceptable"


def _household(rng: random.Random, n: int, wid: int, ward_name: str, lat0: float, lon0: float) -> dict:
    hot = wid in HOT_WARDS
    survey = START + timedelta(days=rng.randint(0, 41))
    iso = survey.isocalendar()
    week_idx = (survey - START).days // 7

    members = rng.randint(1, 8)
    n_under5 = rng.randint(0, min(2, members))
    n_over60 = rng.randint(0, min(3, members - n_under5))

    src = rng.choices(SRC_NAMES, weights=SRC_WEIGHTS, k=1)[0]
    src_well = src in WELLS
    src_piped = src in ("municipal", "public_tap")
    well_unprotected = (rng.random() < 0.55) if src_well else None

    treat_any = rng.random() < (0.55 if src_piped else 0.35)
    boils = rng.random() < (0.5 if treat_any else 0.1)
    stores_water = rng.random() < 0.6
    tank_never_cleaned = stores_water and rng.random() < 0.4
    toilet = rng.random() < 0.9
    septic_lt10 = rng.random() < (0.6 if hot else 0.25)
    septic_lt5 = septic_lt10 and rng.random() < 0.5
    flooded = rng.random() < (0.6 if hot else 0.2)
    septic_flooded = (rng.random() < 0.5) if flooded else (rng.random() < 0.03)
    open_defecation = rng.random() < 0.08
    handwash_soap = rng.random() < 0.6
    stagnant_water = rng.random() < (0.45 if hot else 0.25)
    garbage_unsafe = rng.random() < 0.2
    water_unacceptable = rng.random() < 0.3

    # Latent E. coli status, known for every household (used for illness too).
    logit_e = (-1.6 + 1.3 * septic_lt10 + 1.0 * flooded + 0.8 * src_well
               - 0.9 * treat_any + 0.6 * tank_never_cleaned + 0.15 * week_idx)
    ecoli_latent = rng.random() < _logistic(logit_e)

    sampled = rng.random() < 0.85
    sample_date = (survey + timedelta(days=rng.choice((0, 1)))).isoformat() if sampled else None
    sample_source = src if sampled else None
    tested = sampled and rng.random() < 0.9

    ecoli_cfu = coliform_cfu = None
    ecoli_pos = coliform_pos = vibrio_pos = esbl = None
    vibrio_species = None
    tds = water_temp = None
    ecoli_risk = "untested"
    tds_band = "untested"
    contaminated = None

    if tested:
        ecoli_pos = ecoli_latent
        if ecoli_pos:
            mu = math.log(60.0) if flooded else math.log(15.0)
            ecoli_cfu = round(min(2000.0, max(1.0, rng.lognormvariate(mu, 1.1))), 1)
            coliform_cfu = round(ecoli_cfu * rng.uniform(1.0, 3.0), 1)
        else:
            ecoli_cfu = 0.0
            coliform_cfu = 0.0 if rng.random() < 0.8 else round(rng.uniform(1.0, 30.0), 1)
        coliform_pos = coliform_cfu > 0
        ecoli_risk = _risk(ecoli_cfu)

        vibrio_pos = rng.random() < (0.04 + 0.05 * src_well + 0.05 * flooded)
        vibrio_species = rng.choice(VIBRIO) if vibrio_pos else None
        esbl = ecoli_pos and rng.random() < 0.1

        tds_raw = rng.lognormvariate(math.log(350.0), 0.5)
        if src == "borewell":
            tds_raw *= 1.8
        if wid in SEA_WARDS:
            tds_raw *= 1.5
        tds = round(min(2500.0, max(80.0, tds_raw)), 1)
        tds_band = _tds_band(tds)
        water_temp = round(rng.uniform(26.0, 31.0), 1)
        contaminated = bool(ecoli_pos or vibrio_pos)

    # Illness over the past 2 weeks.
    p_ill = _logistic(-2.2 + 1.4 * ecoli_latent + 0.5 * open_defecation
                      - 0.4 * handwash_soap + 0.3 * (n_under5 > 0))
    ill = rng.random() < p_ill
    if ill:
        ill_count = rng.randint(1, members)
        diarrhoea = rng.random() < (0.8 if ecoli_latent else 0.35)
        fever = rng.random() < 0.4
        vomiting = rng.random() < 0.4
        jaundice = rng.random() < 0.05
        if not (diarrhoea or fever or vomiting or jaundice):
            diarrhoea = True
        workdays_lost = rng.randint(3, 12) if diarrhoea else rng.randint(0, 6)
        has_children = n_under5 > 0 or (members - n_under5 - n_over60) >= 2
        schooldays_lost = rng.randint(0, 6) if has_children else 0
    else:
        ill_count = 0
        diarrhoea = fever = vomiting = jaundice = False
        workdays_lost = schooldays_lost = 0

    row = {
        "hh": f"DEMO-{n:04d}",
        "ward_id": wid,
        "ward": f"{wid} · {ward_name}",
        "lsgi": "Edavanakkad (sample)",
        "collector": f"team{(wid - 1) // 4 + 1}",
        "survey_date": survey.isoformat(),
        "week": f"{iso.year}-W{iso.week:02d}",
        "lat": round(lat0 + rng.uniform(-0.002, 0.002), 3),
        "lon": round(lon0 + rng.uniform(-0.002, 0.002), 3),
        "members": members,
        "n_under5": n_under5,
        "n_over60": n_over60,
        "src_primary": src,
        "src_well": src_well,
        "src_piped": src_piped,
        "well_unprotected": well_unprotected,
        "treat_any": treat_any,
        "boils": boils,
        "stores_water": stores_water,
        "tank_never_cleaned": tank_never_cleaned,
        "toilet": toilet,
        "septic_lt10": septic_lt10,
        "septic_lt5": septic_lt5,
        "flooded": flooded,
        "septic_flooded": septic_flooded,
        "open_defecation": open_defecation,
        "handwash_soap": handwash_soap,
        "stagnant_water": stagnant_water,
        "garbage_unsafe": garbage_unsafe,
        "water_unacceptable": water_unacceptable,
        "ill_2wk": ill,
        "ill_count": ill_count,
        "diarrhoea": diarrhoea,
        "jaundice": jaundice,
        "fever": fever,
        "vomiting": vomiting,
        "workdays_lost": workdays_lost,
        "schooldays_lost": schooldays_lost,
        "sampled": sampled,
        "sample_date": sample_date,
        "sample_source": sample_source,
        "tested": tested,
        "ecoli_cfu": ecoli_cfu,
        "coliform_cfu": coliform_cfu,
        "ecoli_pos": ecoli_pos,
        "ecoli_risk": ecoli_risk,
        "coliform_pos": coliform_pos,
        "vibrio_pos": vibrio_pos,
        "vibrio_species": vibrio_species,
        "esbl": esbl,
        "tds": tds,
        "tds_band": tds_band,
        "water_temp": water_temp,
        "contaminated": contaminated,
    }
    for key in NONCRITICAL:
        if rng.random() < 0.03:
            row[key] = None
    return row


def demo_frame(seed: int = 2027) -> list[dict]:
    """Return 160 synthetic household rows (16 wards x 10 houses)."""
    rng = random.Random(seed)
    rows: list[dict] = []
    n = 0
    for wid in range(1, N_WARDS + 1):
        t = (wid - 1) / (N_WARDS - 1)
        lat0 = 10.08 + 0.04 * t + rng.uniform(-0.002, 0.002)
        lon0 = 76.20 + 0.02 * t + rng.uniform(-0.002, 0.002)
        for _ in range(HOUSES_PER_WARD):
            n += 1
            rows.append(_household(rng, n, wid, WARD_NAMES[wid - 1], lat0, lon0))
    return rows


if __name__ == "__main__":
    rows = demo_frame()
    n = len(rows)
    tested = [r for r in rows if r["tested"]]
    ecoli_rate = sum(bool(r["ecoli_pos"]) for r in tested) / len(tested)
    ill_rate = sum(r["ill_2wk"] for r in rows) / n

    a = sum(1 for r in tested if r["ill_2wk"] and r["ecoli_pos"])
    b = sum(1 for r in tested if r["ill_2wk"] and not r["ecoli_pos"])
    c = sum(1 for r in tested if not r["ill_2wk"] and r["ecoli_pos"])
    d = sum(1 for r in tested if not r["ill_2wk"] and not r["ecoli_pos"])
    odds_ratio = (a * d) / (b * c) if b * c else float("nan")

    print(f"n = {n} households")
    print(f"tested = {len(tested)}")
    print(f"ecoli_pos rate (tested) = {ecoli_rate:.3f}")
    print(f"ill_2wk rate (all) = {ill_rate:.3f}")
    print(f"2x2 ill vs ecoli_pos (tested): ill+/ecoli+ = {a}, ill+/ecoli- = {b}, "
          f"ill-/ecoli+ = {c}, ill-/ecoli- = {d}")
    print(f"crude OR (ill vs ecoli_pos) = {odds_ratio:.2f}")
