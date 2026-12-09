"""One Health animal-side observations (A4 rabies, A5 avian influenza zones, A6 rodent index, A10 NADRES).
Ward counts are bite exposures by WHO category (counts of 1-4 suppressed); no person is identified."""
from collections import defaultdict
from datetime import date

from ..registry import ONE_HEALTH, ModuleDef, obs
from ...onehealth import zoo
from ...onehealth.zoo_tables import OhZooAiZone, OhZooBite, OhZooNadres, OhZooRodentSurvey

ROLES = tuple(dict.fromkeys(ONE_HEALTH + ("doctor", "jphn")))
RISK_NUM = {"no_risk": 0, "low": 1, "moderate": 2, "high": 3, "very_high": 4}


def extract(ctx):
    db = ctx.db
    by = defaultdict(int)
    prog = defaultdict(lambda: [0, 0])
    for b in db.query(OhZooBite):
        if b.ward_id is None or (ctx.since and b.bite_date < ctx.since):
            continue
        m = b.bite_date.replace(day=1)
        by[(b.ward_id, m, b.who_category)] += 1
    for (w, m, cat), n in by.items():
        yield {"entity_type": "ward", "entity_id": str(w), "observed_at": m, "code": f"oh_zoo.bites_cat_{cat.lower()}",
               "value": n, "source_ref": f"zoo_bites:{w}:{m.isoformat()}:{cat}"}
    wards = {w for (w, _m, _c) in by}
    today = date.today()
    for w in wards:
        pc = zoo.pep_completion(db, w)
        if pc["pct"] is not None:
            yield {"entity_type": "ward", "entity_id": str(w), "observed_at": today, "code": "oh_zoo.pep_completion_pct",
                   "value": pc["pct"], "source_ref": f"zoo_pep:{w}:{today.isoformat()}"}
    for s in db.query(OhZooRodentSurvey):
        if ctx.since and s.survey_date < ctx.since:
            continue
        v = round(100 * s.rodents_caught / s.traps_set, 1) if s.method == "trap" and s.traps_set else None
        if v is None and s.method != "trap":
            v = s.rodents_caught
        if v is not None:
            yield {"entity_type": "ward", "entity_id": str(s.ward_id), "observed_at": s.survey_date,
                   "code": "oh_zoo.rodent_index", "value": v, "value_text": s.method, "source_ref": f"zoo_rodent:{s.id}"}
    for f in db.query(OhZooNadres):
        if ctx.since and f.month < ctx.since:
            continue
        yield {"entity_type": "region", "entity_id": f.district.lower().replace(" ", "_"), "observed_at": f.month,
               "code": "oh_zoo.nadres_risk", "value": RISK_NUM.get(f.risk_level, 0), "value_text": f.disease[:60],
               "source_ref": f"zoo_nadres:{f.id}"}
    for z in db.query(OhZooAiZone).filter(OhZooAiZone.active.is_(True)):
        for ring in ("infected", "surveillance"):
            for h in (z.members or {}).get(ring, {}).get("households", []):
                yield {"entity_type": "household", "entity_id": h["hh_id"], "observed_at": z.created_at.date(),
                       "code": "oh_zoo.in_ai_zone", "value": True, "value_text": ring,
                       "source_ref": f"zoo_ai:{z.id}:{h['hh_id']}"}


W, R, H = ("ward",), ("region",), ("household",)
MODULE = ModuleDef(
    name="oh_zoo", label_en="Rabies, bird flu, rodents and NADRES", label_ml="പേവിഷബാധ, പക്ഷിപ്പനി, എലി, NADRES",
    entities=("ward", "region", "household"),
    observations=[
        obs("oh_zoo.bites_cat_i", "Bite exposures, WHO category I (per month)", "കടി എക്സ്പോഷർ കാറ്റഗറി I", entity_types=W,
            roles=ROLES, suppress=True, count_value=True),
        obs("oh_zoo.bites_cat_ii", "Bite exposures, WHO category II (per month)", "കടി എക്സ്പോഷർ കാറ്റഗറി II",
            entity_types=W, roles=ROLES, suppress=True, count_value=True),
        obs("oh_zoo.bites_cat_iii", "Bite exposures, WHO category III (per month)", "കടി എക്സ്പോഷർ കാറ്റഗറി III",
            entity_types=W, roles=ROLES, suppress=True, count_value=True),
        obs("oh_zoo.pep_completion_pct", "Rabies PEP completion", "റാബീസ് പിഇപി പൂർത്തീകരണം", unit="%", entity_types=W,
            roles=ROLES, suppress=False, temporal=False),
        obs("oh_zoo.rodent_index", "Rodent index (trap success % or sighting/burrow count)", "എലി സൂചിക", entity_types=W,
            roles=ROLES, suppress=False, description="value_text = method (trap, sighting, burrow)"),
        obs("oh_zoo.nadres_risk", "NADRES forecast risk (0 no risk .. 4 very high)", "NADRES അപകടസാധ്യത", entity_types=R,
            roles=ROLES, suppress=False, description="value_text = disease; district as entity_id"),
        obs("oh_zoo.in_ai_zone", "Household inside an avian influenza zone", "പക്ഷിപ്പനി മേഖലയിലെ വീട്", type="bool",
            entity_types=H, roles=ROLES, suppress=False, description="value_text = infected (1 km) or surveillance (10 km)"),
    ],
    extract=extract)
