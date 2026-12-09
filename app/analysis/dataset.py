"""Build the analysis frame: one de-identified row per surveyed or sampled household (docs/ANALYSIS_ENGINE.md).

Reads the existing tables only (household, geo_ward, geo_lsgi, survey_answer, survey_state, water_sample,
sample_link, lab_result). PII survey fields (head_name, phone, house_name, landmark) are never read.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from sqlalchemy.orm import Session

from .. import config
from ..models import GeoLsgi, GeoWard, Household, LabResult, SampleLink, Site, WaterSample

PII_FIELDS = {"head_name", "phone", "house_name", "landmark", "flat_no", "premises_id"}
WELLS = {"open_well", "public_well", "borewell"}
PIPED = {"municipal", "public_tap"}
SOURCE_ALIASES = {"piped": "municipal", "packaged": "bottled", "backwater": "surface", "pond": "surface",
                  "sump": "other", "own_well": "open_well", "shared_well": "public_well"}

COLUMNS = [
    "hh", "ward_id", "ward", "lsgi", "collector", "survey_date", "week", "lat", "lon",
    "members", "n_under5", "n_over60",
    "src_primary", "src_well", "src_piped", "well_unprotected", "treat_any", "boils", "stores_water",
    "tank_never_cleaned", "toilet", "septic_lt10", "septic_lt5", "flooded", "septic_flooded", "open_defecation",
    "handwash_soap", "stagnant_water", "garbage_unsafe", "water_unacceptable",
    "ill_2wk", "ill_count", "diarrhoea", "jaundice", "fever", "vomiting", "workdays_lost", "schooldays_lost",
    "sampled", "sample_date", "sample_source", "tested", "ecoli_cfu", "coliform_cfu", "ecoli_pos", "ecoli_risk",
    "coliform_pos", "vibrio_pos", "vibrio_species", "esbl", "tds", "tds_band", "water_temp", "contaminated",
]


# ------------------------------------------------------------------ small converters

def _list(v) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x not in (None, "")]
    return str(v).split()


def _int(v) -> int | None:
    try:
        return None if v in (None, "") else int(float(v))
    except (TypeError, ValueError):
        return None


def _yes(v) -> bool | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("yes", "true", "1", "y")


def _in(v, values) -> bool | None:
    return None if v in (None, "", "dk") else v in values


def _not(v, value) -> bool | None:
    return None if v in (None, "", "dk") else v != value


def ecoli_risk(cfu: float | None, positive: bool | None = None) -> str:
    """WHO sanitary risk classes for E. coli per 100 mL."""
    if cfu is None:
        if positive is None:
            return "untested"
        return "low" if positive else "none"
    if cfu < 1:
        return "none"
    if cfu <= 10:
        return "low"
    if cfu <= 100:
        return "intermediate"
    return "high"


def tds_band(tds: float | None) -> str:
    """BIS IS 10500:2012 TDS limits: 500 acceptable, 2000 permissible (no alternate source)."""
    if tds is None:
        return "untested"
    return "acceptable" if tds <= 500 else ("permissible" if tds <= 2000 else "unacceptable")


def iso_week(d: date | None) -> str | None:
    if d is None:
        return None
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _day(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _r3(v):
    return None if v is None else round(float(v), 3)


# ------------------------------------------------------------------ survey answers -> derived row

def survey_fields(a: dict) -> dict:
    """Derived analysis variables from one household's merged survey answers (field -> value)."""
    src = _list(a.get("drinking_source"))
    if not src and a.get("sampled_source_kind"):
        src = [SOURCE_ALIASES.get(a["sampled_source_kind"], a["sampled_source_kind"])]
    primary = src[0] if src else None
    treat = _list(a.get("drinking_treatment"))
    storage = _list(a.get("water_storage"))
    symptoms = set(_list(a.get("ill_symptoms")))
    ill = _yes(a.get("ill_2wk"))
    members = _int(a.get("members_total"))
    if members is None:
        ad, ch = _int(a.get("adults_home")), _int(a.get("children_home"))
        members = (ad or 0) + (ch or 0) if (ad is not None or ch is not None) else None
    wells = WELLS & set(src)
    septic_d = a.get("septic_distance")
    return {
        "members": members, "n_under5": _int(a.get("n_under5")), "n_over60": _int(a.get("n_over60")),
        "src_primary": primary,
        "src_well": (bool(wells) if src else None),
        "src_piped": (bool(PIPED & set(src)) if src else None),
        "well_unprotected": (_in(a.get("well_protected"), ("no", "partly")) if wells else None),
        "treat_any": (any(t != "none" for t in treat) if treat else None),
        "boils": ("boiling" in treat) if treat else None,
        "stores_water": (any(s != "no_storage" for s in storage) if storage else None),
        "tank_never_cleaned": _in(a.get("tank_cleaning"), ("never",)),
        "toilet": _yes(a.get("has_toilet")),
        "septic_lt10": _in(septic_d, ("lt5", "gt5")),
        "septic_lt5": _in(septic_d, ("lt5",)),
        "flooded": _not(a.get("house_flooded"), "never"),
        "septic_flooded": _not(a.get("septic_flooded"), "never"),
        "open_defecation": _not(a.get("open_defecation"), "no"),
        "handwash_soap": _yes(a.get("handwash_soap")),
        "stagnant_water": _in(a.get("stagnant_water"), ("yes", "flooding")),
        "garbage_unsafe": _in(a.get("garbage"), ("elsewhere",)),
        "water_unacceptable": _not(a.get("water_acceptable"), "yes"),
        "ill_2wk": ill,
        "ill_count": (_int(a.get("ill_count")) or 0) if ill else (0 if ill is False else None),
        "diarrhoea": ("diarrhoea" in symptoms) if ill is not None else None,
        "jaundice": ("jaundice" in symptoms) if ill is not None else None,
        "fever": ("fever" in symptoms) if ill is not None else None,
        "vomiting": ("vomiting" in symptoms) if ill is not None else None,
        "workdays_lost": (_int(a.get("workdays_lost")) or 0) if ill else (0 if ill is False else None),
        "schooldays_lost": (_int(a.get("schooldays_lost")) or 0) if ill else (0 if ill is False else None),
    }


def water_fields(sample, labs: dict) -> dict:
    """Derived water variables from a household's latest sample and its lab results (NIO lab preferred)."""
    out = {"sampled": sample is not None, "sample_date": None, "sample_source": None, "tested": False,
           "ecoli_cfu": None, "coliform_cfu": None, "ecoli_pos": None, "ecoli_risk": "untested",
           "coliform_pos": None, "vibrio_pos": None, "vibrio_species": None, "esbl": None,
           "tds": None, "tds_band": "untested", "water_temp": None, "contaminated": None}
    if sample is None:
        return out
    d = sample.collected_on
    out.update(sample_date=d.isoformat() if d else None,
               sample_source=SOURCE_ALIASES.get(sample.source, sample.source) if sample.source else None,
               tds=float(sample.tds) if sample.tds is not None else None, water_temp=sample.water_temp)
    out["tds_band"] = tds_band(out["tds"])
    lab = labs.get("nio_lab") or labs.get("aquadip")
    if lab is None:
        return out
    out["tested"] = True
    ec = lab.ecoli_cfu
    out["ecoli_cfu"], out["coliform_cfu"] = ec, lab.coliform_cfu
    out["ecoli_pos"] = (ec > 0) if ec is not None else lab.positive
    out["ecoli_risk"] = ecoli_risk(ec, out["ecoli_pos"])
    out["coliform_pos"] = (lab.coliform_cfu > 0) if lab.coliform_cfu is not None else None
    vib = lab.vibrio
    out["vibrio_pos"] = None if vib is None else vib not in ("not_detected", "", "none")
    out["vibrio_species"] = vib if out["vibrio_pos"] else None
    note = (lab.amr_note or "").lower()
    out["esbl"] = None if "esbl" not in note else "not detected" not in note
    if out["ecoli_pos"] is None and out["vibrio_pos"] is None:
        out["contaminated"] = lab.positive
    else:
        out["contaminated"] = bool(out["ecoli_pos"]) or bool(out["vibrio_pos"])
    return out


# ------------------------------------------------------------------ the frame

def _allowed_households(db: Session, sites: set[str] | None, include_test: bool) -> dict[str, Household]:
    test_sites = {s.code for s in db.query(Site).filter(Site.site_type.in_(config.TEST_SITE_TYPES))}
    ward_site = {w.id: w.site_code for w in db.query(GeoWard.id, GeoWard.site_code)}
    out = {}
    for h in db.query(Household):
        site = h.site_code or ward_site.get(h.current_ward_id or h.issued_ward_id)
        if not include_test and site in test_sites:
            continue
        if sites is not None and site not in sites:
            continue
        out[h.hh_id] = h
    return out


def build_frame(db: Session, sites: set[str] | None = None, include_test: bool = False) -> list[dict]:
    """One row per household that has survey answers or a linked water sample."""
    from ..ext_survey_answers import SurveyAnswer, SurveyState

    households = _allowed_households(db, sites, include_test)
    answers: dict[str, dict] = defaultdict(dict)
    for a in db.query(SurveyAnswer):
        if a.hh_id in households and a.field not in PII_FIELDS:
            answers[a.hh_id][a.field] = a.value
    states = {s.hh_id: s for s in db.query(SurveyState)}

    # latest sample per household: direct hh_id on the sample, or a sample_link
    samples: dict[str, WaterSample] = {}
    links = defaultdict(set)
    for ln in db.query(SampleLink).filter(SampleLink.hh_id.isnot(None)):
        links[ln.sample_id].add(ln.hh_id)
    for s in db.query(WaterSample):
        for hh in ({s.hh_id} if s.hh_id else set()) | links.get(s.sample_id, set()):
            if hh in households:
                cur = samples.get(hh)
                if cur is None or (s.collected_on or date.min) > (cur.collected_on or date.min):
                    samples[hh] = s
    labs = defaultdict(dict)
    ids = [s.sample_id for s in samples.values()]
    for i in range(0, len(ids), 500):
        for r in db.query(LabResult).filter(LabResult.sample_id.in_(ids[i:i + 500])):
            labs[r.sample_id][r.method] = r

    wards = {w.id: w for w in db.query(GeoWard)}
    lsgis = {g.id: g.name_en for g in db.query(GeoLsgi.id, GeoLsgi.name_en)}
    rows = []
    for hh in sorted(set(answers) | set(samples)):
        h = households[hh]
        a = answers.get(hh, {})
        if a.get("consent") == "no":
            continue
        st = states.get(hh)
        wid = h.current_ward_id or h.issued_ward_id
        w = wards.get(wid)
        sd = _day(st.last_visit_at) if st and st.last_visit_at else None
        row = {"hh": hh, "ward_id": wid,
               "ward": (f"{w.ward_no} · {w.name_en}" if w else "Ward not set"),
               "lsgi": lsgis.get(w.lsgi_id) if w else None,
               "collector": (st.last_visit_by if st else None),
               "survey_date": sd.isoformat() if sd else None, "week": iso_week(sd),
               "lat": _r3(h.lat), "lon": _r3(h.lon)}
        row.update(survey_fields(a) if a else dict.fromkeys(survey_fields({})))
        s = samples.get(hh)
        row.update(water_fields(s, labs.get(s.sample_id, {}) if s else {}))
        if row["survey_date"] is None and row["sample_date"]:          # sampled but not surveyed yet
            row["survey_date"], row["week"] = row["sample_date"], iso_week(_day(row["sample_date"]))
        if row["lat"] is None and s is not None and s.lat is not None:
            row["lat"], row["lon"] = _r3(s.lat), _r3(s.lon)
        rows.append({k: row.get(k) for k in COLUMNS})
    return rows
