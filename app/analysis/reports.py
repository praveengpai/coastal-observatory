"""Filters, variable catalogue and the report builders behind /api/analysis/* (docs/ANALYSIS_ENGINE.md).

Everything here works on the analysis frame (a list of dicts), so the same code serves field data and the
sample dataset.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

import numpy as np

from . import stats

# ------------------------------------------------------------------ variable catalogue

B, N, C = "binary", "numeric", "category"
VARIABLES = [
    # key, label, Malayalam label, type, group
    ("members", "Household size", "വീട്ടിലെ അംഗങ്ങൾ", N, "Household"),
    ("n_under5", "Children under 5", "5 വയസ്സിൽ താഴെ", N, "Household"),
    ("n_over60", "People 60 and above", "60-ന് മുകളിൽ", N, "Household"),
    ("ward", "Ward", "വാർഡ്", C, "Household"),
    ("collector", "Field team member", "സർവേ ചെയ്തയാൾ", C, "Household"),
    ("src_primary", "Main drinking-water source", "പ്രധാന കുടിവെള്ള ഉറവിടം", C, "Water source"),
    ("src_well", "Drinks well water", "കിണർ വെള്ളം", B, "Water source"),
    ("src_piped", "Drinks piped water", "പൈപ്പ് വെള്ളം", B, "Water source"),
    ("well_unprotected", "Well not fully protected", "സംരക്ഷണമില്ലാത്ത കിണർ", B, "Water source"),
    ("treat_any", "Treats drinking water", "വെള്ളം ശുദ്ധീകരിക്കുന്നു", B, "Water source"),
    ("boils", "Boils drinking water", "തിളപ്പിക്കുന്നു", B, "Water source"),
    ("stores_water", "Stores water", "വെള്ളം സൂക്ഷിക്കുന്നു", B, "Water source"),
    ("tank_never_cleaned", "Tank or well never cleaned", "ടാങ്ക് വൃത്തിയാക്കാറില്ല", B, "Water source"),
    ("water_unacceptable", "Water has colour, taste or smell", "നിറം/രുചി/മണം", B, "Water source"),
    ("toilet", "Has a toilet", "ശൗചാലയം ഉണ്ട്", B, "Sanitation"),
    ("septic_lt10", "Septic tank < 10 m from water source", "സെപ്റ്റിക് ടാങ്ക് 10 മീറ്ററിനുള്ളിൽ", B, "Sanitation"),
    ("septic_lt5", "Septic tank < 5 m from water source", "സെപ്റ്റിക് ടാങ്ക് 5 മീറ്ററിനുള്ളിൽ", B, "Sanitation"),
    ("septic_flooded", "Septic tank floods", "സെപ്റ്റിക് ടാങ്ക് മുങ്ങുന്നു", B, "Sanitation"),
    ("open_defecation", "Open defecation in household", "തുറസ്സായ മലവിസർജനം", B, "Sanitation"),
    ("flooded", "House or compound floods", "വീട്ടിൽ വെള്ളം കയറുന്നു", B, "Environment"),
    ("stagnant_water", "Stagnant water near house", "കെട്ടിക്കിടക്കുന്ന വെള്ളം", B, "Environment"),
    ("garbage_unsafe", "Garbage dumped elsewhere", "മാലിന്യം പുറത്ത് തള്ളുന്നു", B, "Environment"),
    ("handwash_soap", "Washes hands with soap", "സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുന്നു", B, "Hygiene"),
    ("ill_2wk", "Anyone ill in past 2 weeks", "2 ആഴ്ചയിൽ അസുഖം", B, "Illness"),
    ("diarrhoea", "Diarrhoea in past 2 weeks", "വയറിളക്കം", B, "Illness"),
    ("fever", "Fever in past 2 weeks", "പനി", B, "Illness"),
    ("vomiting", "Vomiting in past 2 weeks", "ഛർദ്ദി", B, "Illness"),
    ("jaundice", "Jaundice in past 2 weeks", "മഞ്ഞപ്പിത്തം", B, "Illness"),
    ("ill_count", "People ill", "അസുഖം ബാധിച്ചവർ", N, "Illness"),
    ("workdays_lost", "Workdays lost", "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", N, "Illness"),
    ("schooldays_lost", "School days lost", "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ", N, "Illness"),
    ("ecoli_pos", "E. coli detected", "ഇ-കോളി കണ്ടെത്തി", B, "Water test"),
    ("ecoli_high", "E. coli > 100 CFU/100 mL (high risk)", "ഇ-കോളി ഉയർന്ന അപകടം", B, "Water test"),
    ("ecoli_risk", "E. coli risk class (WHO)", "ഇ-കോളി അപകട നില", C, "Water test"),
    ("coliform_pos", "Coliforms detected", "കോളിഫോം കണ്ടെത്തി", B, "Water test"),
    ("vibrio_pos", "Vibrio detected", "വിബ്രിയോ കണ്ടെത്തി", B, "Water test"),
    ("esbl", "ESBL E. coli detected", "ESBL ഇ-കോളി", B, "Water test"),
    ("contaminated", "Contaminated (E. coli or Vibrio)", "മലിനമായ വെള്ളം", B, "Water test"),
    ("log_ecoli", "E. coli, log10(CFU+1)", "ഇ-കോളി (log)", N, "Water test"),
    ("tds", "TDS (mg/L)", "TDS", N, "Water test"),
    ("tds_high", "TDS above 500 mg/L", "TDS 500-ന് മുകളിൽ", B, "Water test"),
    ("tds_band", "TDS band (BIS IS 10500)", "TDS നില", C, "Water test"),
    ("water_temp", "Water temperature (°C)", "വെള്ളത്തിന്റെ താപനില", N, "Water test"),
]
VAR = {v[0]: {"key": v[0], "label": v[1], "label_ml": v[2], "type": v[3], "group": v[4]} for v in VARIABLES}
OUTCOMES = ["ill_2wk", "diarrhoea", "ecoli_pos", "ecoli_high", "contaminated", "vibrio_pos", "tds_high",
            "ill_count", "workdays_lost", "log_ecoli"]
SOURCE_LABELS = {"municipal": "Piped (KWA / municipal)", "open_well": "Open well", "borewell": "Borewell",
                 "public_well": "Public well", "tanker": "Tanker", "public_tap": "Public tap", "bottled": "Bottled / can",
                 "rainwater": "Rainwater", "community_ro": "Community RO plant", "surface": "Pond, canal or backwater",
                 "other": "Other", None: "Not recorded"}
ECOLI_LABELS = {"none": "None (<1 CFU)", "low": "Low (1–10)", "intermediate": "Intermediate (11–100)",
                "high": "High (>100)", "untested": "Not tested"}
TDS_LABELS = {"acceptable": "Acceptable (≤500 mg/L)", "permissible": "Permissible (501–2000)",
              "unacceptable": "Unacceptable (>2000)", "untested": "Not tested"}
VIBRIO_LABELS = {"v_cholerae": "V. cholerae", "v_parahaemolyticus": "V. parahaemolyticus",
                 "v_vulnificus": "V. vulnificus", "detected": "Vibrio (species not given)"}


def derive(rows: list[dict]) -> list[dict]:
    """Add computed analysis variables that are not columns of the stored frame."""
    for r in rows:
        risk = r.get("ecoli_risk")
        r["ecoli_high"] = None if risk in (None, "untested") else risk == "high"
        e = r.get("ecoli_cfu")
        r["log_ecoli"] = None if e is None else round(float(np.log10(e + 1)), 3)
        t = r.get("tds")
        r["tds_high"] = None if t is None else t > 500
    return rows


# ------------------------------------------------------------------ filters

FILTER_KEYS = ("ward", "from", "to", "collector", "source", "sampled", "tested", "ecoli_risk", "tds_band",
               "flooded", "toilet", "septic_lt10", "ill", "treat")
YESNO = {"sampled": "sampled", "tested": "tested", "flooded": "flooded", "toilet": "toilet",
         "septic_lt10": "septic_lt10", "ill": "ill_2wk", "treat": "treat_any"}


def _multi(v) -> set[str]:
    if v in (None, ""):
        return set()
    if isinstance(v, (list, tuple)):
        return {str(x) for x in v if str(x)}
    return {x.strip() for x in str(v).split(",") if x.strip()}


def apply_filters(rows: list[dict], f: dict) -> list[dict]:
    wards = _multi(f.get("ward"))
    collectors, sources = _multi(f.get("collector")), _multi(f.get("source"))
    risks, bands = _multi(f.get("ecoli_risk")), _multi(f.get("tds_band"))
    d_from, d_to = (f.get("from") or None), (f.get("to") or None)
    yn = {col: str(f[k]).lower() for k, col in YESNO.items() if str(f.get(k) or "").lower() in ("yes", "no")}
    out = []
    for r in rows:
        if wards and str(r.get("ward_id")) not in wards:
            continue
        if collectors and (r.get("collector") or "") not in collectors:
            continue
        if sources and (r.get("src_primary") or "") not in sources:
            continue
        if risks and r.get("ecoli_risk") not in risks:
            continue
        if bands and r.get("tds_band") not in bands:
            continue
        d = r.get("survey_date")
        if d_from and (not d or d < d_from):
            continue
        if d_to and (not d or d > d_to):
            continue
        if any(r.get(col) is not (v == "yes") for col, v in yn.items()):
            continue
        out.append(r)
    return out


# ------------------------------------------------------------------ helpers

def _binary(rows, key):
    vals = [r.get(key) for r in rows if r.get(key) is not None]
    return sum(1 for v in vals if v), len(vals)


def _pct(rows, key):
    k, n = _binary(rows, key)
    return stats.wilson(k, n)


def _dist(rows, key, labels, order=None):
    c = Counter(r.get(key) for r in rows)
    keys = order or [k for k, _ in c.most_common()]
    total = sum(c.values()) or 1
    return [{"key": k, "label": labels.get(k, str(k)), "n": c.get(k, 0), "pct": round(100 * c.get(k, 0) / total, 1)}
            for k in keys if c.get(k, 0) or order]


def _small(n):
    return n < 30


# ------------------------------------------------------------------ reports

def meta(rows_all: list[dict]) -> dict:
    wards = {}
    for r in rows_all:
        if r.get("ward_id") is not None:
            wards[r["ward_id"]] = r["ward"]
    return {
        "variables": list(VAR.values()), "outcomes": OUTCOMES,
        "filters": {
            "wards": [{"id": k, "label": v} for k, v in sorted(wards.items(), key=lambda x: _ward_sort(x[1]))],
            "collectors": sorted({r["collector"] for r in rows_all if r.get("collector")}),
            "sources": [{"key": k, "label": SOURCE_LABELS.get(k, k)}
                        for k in sorted({r["src_primary"] for r in rows_all if r.get("src_primary")})],
            "ecoli_risk": [{"key": k, "label": v} for k, v in ECOLI_LABELS.items()],
            "tds_band": [{"key": k, "label": v} for k, v in TDS_LABELS.items()],
        },
        "n_total": len(rows_all),
    }


def _ward_sort(label):
    head = str(label).split(" ")[0]
    return (0, int(head)) if head.isdigit() else (1, str(label))


def overview(rows: list[dict]) -> dict:
    n = len(rows)
    surveyed = sum(1 for r in rows if r.get("ill_2wk") is not None or r.get("src_primary"))
    sampled = sum(1 for r in rows if r.get("sampled"))
    tested = sum(1 for r in rows if r.get("tested"))
    ec, ill, dia = _pct(rows, "ecoli_pos"), _pct(rows, "ill_2wk"), _pct(rows, "diarrhoea")
    high, cont, tdsh = _pct(rows, "ecoli_high"), _pct(rows, "contaminated"), _pct(rows, "tds_high")
    sep = _pct(rows, "septic_lt10")
    wd = sum(r.get("workdays_lost") or 0 for r in rows)
    wd_n = sum(1 for r in rows if r.get("workdays_lost") is not None)
    dates = sorted(r["survey_date"] for r in rows if r.get("survey_date"))
    wards = {r.get("ward_id") for r in rows if r.get("ward_id") is not None}

    def card(key, label, label_ml, w, sub=""):
        return {"key": key, "label": label, "label_ml": label_ml, "value": w["pct"], "unit": "%",
                "ci": [w["lo"], w["hi"]] if w["pct"] is not None else None, "n": w["n"], "sub": sub}
    cards = [
        {"key": "households", "label": "Households in analysis", "label_ml": "വിശകലനത്തിലെ വീടുകൾ", "value": n,
         "unit": "", "ci": None, "n": n, "sub": f"{surveyed} surveyed · {sampled} sampled · {tested} tested"},
        card("ecoli_pos", "Drinking water with E. coli", "ഇ-കോളി ഉള്ള കുടിവെള്ളം", ec, "of tested samples"),
        card("ecoli_high", "High-risk water (>100 CFU)", "ഉയർന്ന അപകട വെള്ളം", high, "WHO risk class"),
        card("contaminated", "Contaminated (E. coli or Vibrio)", "മലിനമായ വെള്ളം", cont),
        card("ill_2wk", "Households with illness, 2 weeks", "അസുഖമുള്ള വീടുകൾ", ill, "diarrhoea, vomiting, fever, jaundice"),
        card("diarrhoea", "Households with diarrhoea", "വയറിളക്കമുള്ള വീടുകൾ", dia),
        card("septic_lt10", "Septic tank < 10 m from water", "സെപ്റ്റിക് ടാങ്ക് 10 മീറ്ററിനുള്ളിൽ", sep),
        card("tds_high", "TDS above 500 mg/L", "TDS 500-ന് മുകളിൽ", tdsh, "BIS acceptable limit"),
        {"key": "workdays_lost", "label": "Workdays lost to illness", "label_ml": "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ",
         "value": wd, "unit": "days", "ci": None, "n": wd_n,
         "sub": (f"{round(100 * wd / wd_n, 1)} per 100 households" if wd_n else "")},
    ]
    warnings = []
    if n and _small(n):
        warnings.append(f"Only {n} households: estimates are uncertain, read the 95% intervals.")
    if sampled and tested < sampled:
        warnings.append(f"{sampled - tested} sampled households are waiting for lab results.")
    # headline: answer first
    if not n:
        headline = "No households match these filters."
        headline_ml = "ഈ ഫിൽട്ടറുകൾക്ക് വീടുകളൊന്നുമില്ല."
    else:
        parts = [f"{n} households across {len(wards)} wards"]
        if ec["n"]:
            parts.append(f"E. coli in {ec['pct']}% of {ec['n']} tested drinking-water samples "
                         f"({high['pct']}% high risk)")
        if ill["n"]:
            parts.append(f"illness in {ill['pct']}% of households in the past two weeks")
        top = _top_ward(rows)
        headline = "; ".join(parts) + "." + (f" Highest-risk ward: {top}." if top else "")
        headline_ml = (f"{len(wards)} വാർഡുകളിലെ {n} വീടുകൾ"
                       + (f"; പരിശോധിച്ച {ec['n']} സാമ്പിളുകളിൽ {ec['pct']}% ഇ-കോളി" if ec["n"] else "")
                       + (f"; {ill['pct']}% വീടുകളിൽ അസുഖം" if ill["n"] else "") + ".")
    sym = [{"key": k, "label": VAR[k]["label"].replace(" in past 2 weeks", ""), "n": _binary(rows, k)[0],
            "pct": stats.wilson(*_binary(rows, k))["pct"]} for k in ("diarrhoea", "fever", "vomiting", "jaundice")]
    src = []
    for s, grp in _groups(rows, "src_primary"):
        w = _pct(grp, "ecoli_pos")
        src.append({"key": s, "label": SOURCE_LABELS.get(s, s), "n": len(grp),
                    "pct": round(100 * len(grp) / n, 1), "ecoli_pos_pct": w["pct"], "tested": w["n"]})
    return {"n": n, "headline": headline, "headline_ml": headline_ml, "cards": cards,
            "ecoli_risk": _dist(rows, "ecoli_risk", ECOLI_LABELS, list(ECOLI_LABELS)),
            "tds_band": _dist(rows, "tds_band", TDS_LABELS, list(TDS_LABELS)),
            "sources": sorted(src, key=lambda x: -x["n"]), "symptoms": sym,
            "coverage": {"surveyed": surveyed, "sampled": sampled, "tested": tested, "wards": len(wards),
                         "from": dates[0] if dates else None, "to": dates[-1] if dates else None},
            "warnings": warnings}


def _groups(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[r.get(key)].append(r)
    return sorted(g.items(), key=lambda x: -len(x[1]))


def _top_ward(rows):
    ws = wards(rows)["rows"]
    ws = [w for w in ws if w["n"] >= 5]
    return ws[0]["ward"] if ws and ws[0]["level"] != "normal" else None


def _level(score):
    return "alert" if score >= 60 else "warning" if score >= 40 else "watch" if score >= 20 else "normal"


def wards(rows: list[dict]) -> dict:
    """Ward scorecard. Score 0-100 = weighted E. coli positivity, high-risk water, illness, septic < 10 m, flooding."""
    out = []
    for wid, grp in _groups(rows, "ward_id"):
        def p(k):
            return _pct(grp, k)["pct"]
        ec, hi, ill, sep, fl = p("ecoli_pos"), p("ecoli_high"), p("ill_2wk"), p("septic_lt10"), p("flooded")
        parts = [(ec, .35), (hi, .2), (ill, .25), (sep, .1), (fl, .1)]
        wsum = sum(w for v, w in parts if v is not None)
        score = round(sum(v * w for v, w in parts if v is not None) / wsum, 1) if wsum else 0.0
        lat = [r["lat"] for r in grp if r.get("lat") is not None]
        lon = [r["lon"] for r in grp if r.get("lon") is not None]
        out.append({"ward_id": wid, "ward": grp[0].get("ward"), "lat": round(float(np.mean(lat)), 4) if lat else None,
                    "lon": round(float(np.mean(lon)), 4) if lon else None, "n": len(grp),
                    "sampled": sum(1 for r in grp if r.get("sampled")),
                    "tested": sum(1 for r in grp if r.get("tested")),
                    "ecoli_pos_pct": ec, "ecoli_high_pct": hi, "ill_pct": ill, "diarrhoea_pct": p("diarrhoea"),
                    "workdays_lost": sum(r.get("workdays_lost") or 0 for r in grp),
                    "septic_lt10_pct": sep, "flooded_pct": fl, "tds_high_pct": p("tds_high"),
                    "score": score, "level": _level(score), "small": len(grp) < 5})
    out.sort(key=lambda x: -x["score"])
    return {"rows": out, "method": "Score = 35% E. coli positivity + 20% high-risk water + 25% illness + "
                                    "10% septic tank < 10 m + 10% flooding (percent of households with an answer). "
                                    "Normal < 20, Watch 20–39, Warning 40–59, Alert ≥ 60."}


def _water_group(key, label, grp):
    w = _pct(grp, "ecoli_pos")
    ecs = [r["ecoli_cfu"] for r in grp if r.get("ecoli_cfu") is not None]
    tds = [r["tds"] for r in grp if r.get("tds") is not None]
    return {"key": key, "label": label, "n": len(grp), "tested": w["n"], "ecoli_pos_pct": w["pct"],
            "ci": [w["lo"], w["hi"]] if w["pct"] is not None else None,
            "median_ecoli": round(median(ecs), 1) if ecs else None,
            "high_pct": _pct(grp, "ecoli_high")["pct"], "tds_median": round(median(tds)) if tds else None}


def water(rows: list[dict]) -> dict:
    by_source = [_water_group(k, SOURCE_LABELS.get(k, k), g) for k, g in _groups(rows, "sample_source")
                 if any(r.get("sampled") for r in g)]
    by_treat = []
    for key, yes, no in (("boils", "Boils water", "Does not boil"), ("treat_any", "Any treatment", "No treatment"),
                         ("stores_water", "Stores water", "No storage"),
                         ("well_unprotected", "Well not fully protected", "Protected well"),
                         ("septic_lt10", "Septic tank < 10 m", "Septic tank ≥ 10 m")):
        for val, lab in ((True, yes), (False, no)):
            grp = [r for r in rows if r.get(key) is val]
            if grp:
                by_treat.append(_water_group(f"{key}:{'yes' if val else 'no'}", lab, grp))
    bins = [(0, 1, "0"), (1, 11, "1–10"), (11, 101, "11–100"), (101, 1001, "101–1000"), (1001, 1e12, ">1000")]
    ecs = [r["ecoli_cfu"] for r in rows if r.get("ecoli_cfu") is not None]
    ecoli_hist = [{"bin": i, "label": lab, "n": sum(1 for v in ecs if lo <= v < hi)} for i, (lo, hi, lab) in enumerate(bins)]
    tbins = [(0, 300, "<300"), (300, 501, "300–500"), (501, 1000, "501–1000"), (1000, 2001, "1000–2000"),
             (2001, 1e12, ">2000")]
    tds = [r["tds"] for r in rows if r.get("tds") is not None]
    tds_hist = [{"bin": i, "label": lab, "n": sum(1 for v in tds if lo <= v < hi)} for i, (lo, hi, lab) in enumerate(tbins)]
    vib = Counter(r["vibrio_species"] for r in rows if r.get("vibrio_pos"))
    params = []
    for key, label, unit in (("ecoli_cfu", "E. coli", "CFU/100 mL"), ("coliform_cfu", "Total coliforms", "CFU/100 mL"),
                             ("tds", "Total dissolved solids", "mg/L"), ("water_temp", "Water temperature", "°C")):
        s = stats.summary([r.get(key) for r in rows])
        params.append({"key": key, "label": label, "unit": unit, **s})
    return {"n": len(rows), "by_source": by_source, "by_treatment": by_treat, "ecoli_hist": ecoli_hist,
            "tds_hist": tds_hist, "vibrio": [{"species": VIBRIO_LABELS.get(k, k or "unspecified"), "n": v} for k, v in vib.most_common()],
            "esbl": dict(zip(("k", "n"), _binary(rows, "esbl"))), "params": params}


def associations(rows: list[dict], outcome: str) -> dict:
    if outcome not in VAR or VAR[outcome]["type"] != B:
        raise ValueError("Outcome must be a yes/no variable.")
    out = []
    for key, v in VAR.items():
        if v["type"] != B or key == outcome or _same_family(key, outcome):
            continue
        a = b = c = d = 0
        for r in rows:
            e, o = r.get(key), r.get(outcome)
            if e is None or o is None:
                continue
            if e and o:
                a += 1
            elif e:
                b += 1
            elif o:
                c += 1
            else:
                d += 1
        t = stats.two_by_two(a, b, c, d)
        if t:
            out.append({"exposure": key, "label": v["label"], "group": v["group"], **t})
    adj = stats.bh_adjust([r["p"] for r in out])
    for r, pa in zip(out, adj):
        r["p_adj"] = pa
    out.sort(key=lambda r: (r["p"] is None, r["p"] if r["p"] is not None else 1))
    return {"outcome": outcome, "outcome_label": VAR[outcome]["label"], "n": len(rows), "rows": out,
            "method": "Crude 2×2 associations. Fisher exact p; p_adj = Benjamini-Hochberg false discovery rate. "
                      "Odds ratio with Woolf 95% CI; risk ratio with Katz CI; PAF = population attributable "
                      "fraction (Miettinen). Crude ratios are not adjusted for confounding: use Models."}


FAMILIES = [{"ecoli_pos", "ecoli_high", "contaminated", "coliform_pos", "esbl"},
            {"ill_2wk", "diarrhoea", "fever", "vomiting", "jaundice"},
            {"septic_lt10", "septic_lt5"}, {"src_well", "src_piped", "well_unprotected"}, {"treat_any", "boils"},
            {"tds_high"}]


def _same_family(a, b):
    """Skip exposures that are part of the outcome definition (E. coli high vs E. coli positive)."""
    if {a, b} <= {"vibrio_pos", "contaminated"}:
        return True
    return any(a in f and b in f for f in FAMILIES[:2])


def model(rows: list[dict], outcome: str, predictors: list[str], family: str, firth: bool) -> dict:
    if outcome not in VAR:
        raise ValueError("Unknown outcome.")
    predictors = [p for p in dict.fromkeys(predictors) if p in VAR and VAR[p]["type"] in (B, N) and p != outcome]
    if not predictors:
        raise ValueError("Choose at least one predictor (yes/no or number).")
    if family not in ("logistic", "poisson", "linear"):
        raise ValueError("Family must be logistic, poisson or linear.")
    data = [r for r in rows if r.get(outcome) is not None and all(r.get(p) is not None for p in predictors)]
    dropped = len(rows) - len(data)
    X = np.array([[float(r[p]) for p in predictors] for r in data], dtype=float).reshape(len(data), len(predictors))
    y = np.array([float(r[outcome]) for r in data], dtype=float)
    res = stats.fit_glm(X, y, predictors, family=family, firth=firth and family == "logistic")
    res.setdefault("warnings", [])
    if dropped:
        res["warnings"].append(f"{dropped} households left out because the outcome or a predictor was not recorded "
                               f"(complete-case analysis).")
    if res.get("fitted"):
        ev = res.get("events")
        k = len(predictors)
        if family == "logistic" and ev is not None:
            minority = min(ev, res["n"] - ev)
            if minority < 5 * k:
                res["warnings"].append(f"Only {minority} events for {k} predictors: results are fragile. "
                                       f"Use fewer predictors or Firth.")
        for t in res.get("terms", []):
            t["label"] = VAR[t["term"]]["label"] if t["term"] in VAR else t["term"]
        res["interpretation"] = _interpret(res, outcome)
    res.update({"outcome": outcome, "outcome_label": VAR[outcome]["label"], "family": family,
                "predictors": predictors, "firth": bool(firth and family == "logistic")})
    return res


def _interpret(res, outcome):
    out = []
    olab = VAR[outcome]["label"]
    for t in res.get("terms", [])[1:]:
        if t.get("p") is None or t["p"] >= 0.05 or t.get("effect") is None:
            continue
        lo, hi = (t.get("ci") or [None, None])
        lab = t["label"]
        if t["effect_name"] == "OR":
            out.append(f"{lab}: {t['effect']} times the odds of '{olab}' (95% CI {lo}–{hi}, p = {t['p']}), "
                       f"holding the other factors fixed.")
        elif t["effect_name"] == "IRR":
            out.append(f"{lab}: {t['effect']} times the rate of '{olab}' (95% CI {lo}–{hi}, p = {t['p']}).")
        else:
            out.append(f"{lab}: '{olab}' changes by {t['effect']} per unit (95% CI {lo}–{hi}, p = {t['p']}).")
    return out or ["No factor reached p < 0.05 with these data."]


def crosstab(rows: list[dict], row: str, col: str) -> dict:
    for k in (row, col):
        if k not in VAR or VAR[k]["type"] == N:
            raise ValueError("Cross-tab variables must be categories or yes/no.")

    def lab(k, v):
        if v is None:
            return "Not recorded"
        if VAR[k]["type"] == B:
            return "Yes" if v else "No"
        return {"src_primary": SOURCE_LABELS, "ecoli_risk": ECOLI_LABELS, "tds_band": TDS_LABELS}.get(k, {}).get(v, str(v))
    data = [(lab(row, r.get(row)), lab(col, r.get(col))) for r in rows
            if r.get(row) is not None and r.get(col) is not None]
    rl = sorted({a for a, _ in data}, key=_ward_sort if row == "ward" else str)
    cl = sorted({b for _, b in data}, key=_ward_sort if col == "ward" else str)
    if col == "ecoli_risk":
        cl = [ECOLI_LABELS[k] for k in ECOLI_LABELS if ECOLI_LABELS[k] in cl]
    cnt = Counter(data)
    counts = [[cnt[(a, b)] for b in cl] for a in rl]
    row_pct = [[round(100 * c / (sum(rr) or 1), 1) for c in rr] for rr in counts]
    chi = stats.chi2_contingency(counts) or {}
    expected_small = False
    if counts and chi:
        tot = sum(map(sum, counts))
        cs = [sum(r[j] for r in counts) for j in range(len(cl))]
        expected_small = any(sum(r) * cs[j] / tot < 5 for r in counts for j in range(len(cl)))
    return {"row": row, "col": col, "row_label": VAR[row]["label"], "col_label": VAR[col]["label"], "n": len(data),
            "row_levels": rl, "col_levels": cl, "counts": counts, "row_pct": row_pct, "chi2": chi.get("chi2"),
            "dof": chi.get("dof"), "p": chi.get("p"), "cramers_v": chi.get("cramers_v"),
            "small_expected": expected_small}


def hotspots(rows: list[dict], outcome: str, unit: str = "ward", cell_km: float = 0.5) -> dict:
    if outcome not in VAR or VAR[outcome]["type"] != B:
        raise ValueError("Outcome must be a yes/no variable.")
    pts = [r for r in rows if r.get(outcome) is not None and r.get("lat") is not None and r.get("lon") is not None]
    areas = defaultdict(list)
    labels = {}
    for r in pts:
        if unit == "grid":
            dlat = cell_km / 111.0
            dlon = cell_km / (111.0 * max(np.cos(np.radians(r["lat"])), 0.2))
            key = (int(np.floor(r["lat"] / dlat)), int(np.floor(r["lon"] / dlon)))
            label = f"Cell {key[0]}:{key[1]}"
        else:
            key, label = r.get("ward_id"), r.get("ward")
        areas[key].append(r)
        labels.setdefault(key, label)
    items = []
    for key, grp in areas.items():
        k = sum(1 for r in grp if r[outcome])
        items.append({"id": str(key), "label": labels[key],
                      "lat": round(float(np.mean([r["lat"] for r in grp])), 4),
                      "lon": round(float(np.mean([r["lon"] for r in grp])), 4),
                      "n": len(grp), "k": k, "rate": round(100 * k / len(grp), 1)})
    moran = None
    if len(items) >= 3:
        W = stats.distance_weights([(a["lat"], a["lon"]) for a in items])
        rates = [a["rate"] for a in items]
        moran = stats.morans_i(rates, W)
        for a, g in zip(items, stats.getis_ord_gi_star(rates, W)):
            a.update(gi_z=g["z"], gi_p=g["p"], **{"class": g["class"]})
    else:
        for a in items:
            a.update(gi_z=None, gi_p=None, **{"class": "ns"})
    items.sort(key=lambda a: -(a["gi_z"] or -99))
    if moran and moran.get("p") is not None:
        txt = (f"{'Clustered' if moran['I'] > moran['expected'] and moran['p'] < 0.05 else 'No evidence of clustering'}"
               f" (Moran's I = {moran['I']}, p = {moran['p']}).")
    else:
        txt = "Too few areas with coordinates to test clustering."
    return {"outcome": outcome, "outcome_label": VAR[outcome]["label"], "unit": unit, "n": len(pts),
            "morans_i": moran, "summary": txt, "areas": items,
            "points": [{"lat": r["lat"], "lon": r["lon"], "value": 1 if r[outcome] else 0} for r in pts],
            "method": "Area rates of the outcome; distance-band weights (every area has at least one neighbour); "
                      "global Moran's I and local Getis-Ord Gi* (hot99/95/90 = p < 0.01/0.05/0.10). "
                      "Locations are rounded to about 100 m."}


def trend(rows: list[dict], outcome: str) -> dict:
    if outcome not in VAR or VAR[outcome]["type"] != B:
        raise ValueError("Outcome must be a yes/no variable.")
    date_key = "sample_date" if VAR[outcome]["group"] == "Water test" else "survey_date"
    from .dataset import iso_week, _day
    g = defaultdict(list)
    for r in rows:
        if r.get(outcome) is None:
            continue
        wk = iso_week(_day(r.get(date_key))) or r.get("week")
        if wk:
            g[wk].append(r[outcome])
    weeks = []
    for wk in sorted(g):
        k, n = sum(1 for v in g[wk] if v), len(g[wk])
        w = stats.wilson(k, n)
        weeks.append({"week": wk, "n": n, "k": k, "pct": w["pct"], "ci": [w["lo"], w["hi"]]})
    mk = stats.mann_kendall([w["pct"] for w in weeks])
    return {"outcome": outcome, "outcome_label": VAR[outcome]["label"], "date": date_key, "weeks": weeks,
            "mann_kendall": mk}


def quality(rows: list[dict]) -> dict:
    keys = ["members", "src_primary", "treat_any", "toilet", "septic_lt10", "flooded", "handwash_soap", "ill_2wk",
            "workdays_lost", "lat", "sampled", "tested", "ecoli_cfu", "tds"]
    n = len(rows) or 1
    comp = []
    for k in keys:
        ans = sum(1 for r in rows if r.get(k) not in (None, False) or (r.get(k) is False and k not in ("sampled", "tested")))
        label = VAR[k]["label"] if k in VAR else {"lat": "Location (GPS)", "sampled": "Bottle linked",
                                                  "tested": "Lab result received", "ecoli_cfu": "E. coli count"}.get(k, k)
        comp.append({"key": k, "label": label, "answered": ans, "pct": round(100 * ans / n, 1)})
    col = defaultdict(lambda: {"surveys": 0, "sampled": 0, "last": None})
    for r in rows:
        c = col[r.get("collector") or "not recorded"]
        c["surveys"] += 1
        c["sampled"] += 1 if r.get("sampled") else 0
        if r.get("survey_date") and (c["last"] is None or r["survey_date"] > c["last"]):
            c["last"] = r["survey_date"]
    sampled = sum(1 for r in rows if r.get("sampled"))
    tested = sum(1 for r in rows if r.get("tested"))
    return {"n": len(rows), "completeness": comp,
            "collectors": sorted([{"collector": k, **v} for k, v in col.items()], key=lambda x: -x["surveys"]),
            "linkage": {"surveyed": sum(1 for r in rows if r.get("ill_2wk") is not None or r.get("src_primary")),
                        "sampled": sampled, "tested": tested, "sampled_not_tested": sampled - tested,
                        "no_gps": sum(1 for r in rows if r.get("lat") is None)}}
