"""Household illness reports (report table, obs_report_* forms) and ASHA home visits (home_visit).
The report `data` JSON is not copied."""
from ..registry import ILLNESS_VIEW, ModuleDef, obs
from ...models import HomeVisit, Report
from ...reports import CONDITION_LABEL, WATER_CLASS

DIARRHOEAL = {"diarrhoea", "dysentery", "cholera"}
VISIT_COUNTS = ("n_diarrhoea", "n_diarrhoea_u5", "n_fever", "n_jaundice", "n_skin", "n_eye", "n_wound", "n_heat",
                "n_hosp")


def extract(ctx):
    db = ctx.db
    q = db.query(Report)
    if ctx.since:
        q = q.filter(Report.reported_on >= ctx.since)
    for r in q:
        if r.person_id:
            et, eid = "person", r.person_id
        elif r.hh_id:
            et, eid = "household", r.hh_id
        else:
            continue
        base = {"entity_type": et, "entity_id": eid, "observed_at": r.onset or r.reported_on, "site_code": r.site_code,
                "hh_id": r.hh_id, "age": r.age, "sex": r.sex, "source_ref": f"report:{r.instance_id}"}
        if r.condition:
            yield {**base, "code": "illness.report", "value": r.condition}
            yield {**base, "code": "illness.water_borne", "value": WATER_CLASS.get(r.condition) == "water_borne"}
            yield {**base, "code": "illness.diarrhoea", "value": r.condition in DIARRHOEAL}
            if r.water_class:
                yield {**base, "code": "illness.water_related", "value": r.water_class}
        for col in ("days_ill", "work_days", "school_days", "carer_days", "cost_rs"):
            v = getattr(r, col)
            if v:
                yield {**base, "code": f"illness.{col}", "value": v}
        if r.danger is not None:
            yield {**base, "code": "illness.danger_signs", "value": r.danger}
        for ev in sorted(set((r.events or "").split())):
            yield {**base, "code": "onehealth.event", "value": ev, "source_ref": f"report:{r.instance_id}#ev:{ev}"}
    q = db.query(HomeVisit)
    if ctx.since:
        q = q.filter(HomeVisit.visit_on >= ctx.since)
    for v in q:
        base = {"entity_type": "household", "entity_id": v.hh_id, "observed_at": v.visit_on, "site_code": v.site_code,
                "source_ref": f"home_visit:{v.instance_id}"}
        yield {**base, "code": "visit.done", "value": True}
        for col in VISIT_COUNTS:
            yield {**base, "code": f"visit.{col}", "value": getattr(v, col) or 0}


P = ("person", "household")
VISIT_LABEL = {"n_diarrhoea": "diarrhoea", "n_diarrhoea_u5": "diarrhoea under 5", "n_fever": "fever",
               "n_jaundice": "jaundice", "n_skin": "skin infection", "n_eye": "eye infection", "n_wound": "wounds",
               "n_heat": "heat illness", "n_hosp": "hospital admissions"}
MODULE = ModuleDef(
    name="reports", label_en="Illness reports and home visits", label_ml="രോഗ റിപ്പോർട്ടുകളും ഗൃഹ സന്ദർശനങ്ങളും",
    entities=P,
    observations=[
        obs("illness.report", "Illness reported (value = condition)", "റിപ്പോർട്ട് ചെയ്ത രോഗം", type="text",
            allowed=tuple(CONDITION_LABEL), entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.water_borne", "Water-borne illness reported", "ജലജന്യ രോഗം റിപ്പോർട്ട് ചെയ്തു", type="bool",
            entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.diarrhoea", "Diarrhoea / dysentery / cholera reported", "വയറിളക്കം റിപ്പോർട്ട് ചെയ്തു",
            type="bool", entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.water_related", "Water-related class", "ജലബന്ധിത വിഭാഗം", type="text",
            allowed=("water_borne", "water_washed", "water_contact", "vector"), entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.days_ill", "Days ill", "രോഗബാധിത ദിവസങ്ങൾ", unit="days", entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.work_days", "Workdays lost", "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", unit="days", entity_types=P,
            roles=ILLNESS_VIEW),
        obs("illness.school_days", "School days missed", "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ", unit="days", entity_types=P,
            roles=ILLNESS_VIEW),
        obs("illness.carer_days", "Carer days at home", "പരിചരണ ദിവസങ്ങൾ", unit="days", entity_types=P,
            roles=ILLNESS_VIEW),
        obs("illness.cost_rs", "Cost of illness", "ചികിത്സാ ചെലവ്", unit="Rs", entity_types=P, roles=ILLNESS_VIEW),
        obs("illness.danger_signs", "Danger signs", "അപകട ലക്ഷണങ്ങൾ", type="bool", entity_types=P, roles=ILLNESS_VIEW),
        obs("onehealth.event", "One Health event (animals, fish, rats, mosquitoes, flooding)", "വൺ ഹെൽത്ത് സംഭവം",
            type="text", entity_types=P, roles=ILLNESS_VIEW),
        obs("visit.done", "ASHA / volunteer home visit", "ഗൃഹ സന്ദർശനം", type="bool", entity_types=("household",),
            roles=ILLNESS_VIEW),
    ] + [obs(f"visit.{c}", f"Home visit: people with {VISIT_LABEL[c]}", "ഗൃഹ സന്ദർശനം: എണ്ണം",
             entity_types=("household",), roles=ILLNESS_VIEW) for c in VISIT_COUNTS],
    extract=extract)
