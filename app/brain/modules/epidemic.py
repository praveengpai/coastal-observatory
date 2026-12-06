"""Epidemic engine outputs (epi_risk, epi_response, epi_task follow-ups). Read-only: the engine keeps its tables."""
from ..registry import ModuleDef, obs
from ...epidemic_models import EpiResponse, EpiRisk, EpiTask
from ...epidemic_response import OUTCOMES
from ...epidemic_rules import DISEASES

RISK_VIEW = ("admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "ward", "medcol")
RESP_VIEW = ("admin", "coordinator", "scientist", "doctor", "jphn", "mo", "dso")
FIELD_VIEW = ("admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "medcol")
U = ("ward", "region")


def _unit(unit_key, ward_id, site_code):
    if ward_id:
        return "ward", str(ward_id)
    return "region", site_code or unit_key


def extract(ctx):
    db = ctx.db
    q = db.query(EpiRisk)
    if ctx.since:
        q = q.filter(EpiRisk.week_start >= ctx.since)
    for r in q:
        if r.disease not in DISEASES:
            continue
        et, eid = _unit(r.unit_key, r.ward_id, r.site_code)
        yield {"entity_type": et, "entity_id": eid, "ward_id": r.ward_id, "site_code": r.site_code,
               "observed_at": r.week_start, "code": f"epi.risk.{r.disease}", "value": r.level, "value_num": r.score,
               "source_ref": f"epi_risk:{r.week_start.isoformat()}:{r.unit_key}:{r.disease}"}
    q = db.query(EpiResponse)
    for r in q:
        et, eid = _unit(r.unit_key, r.ward_id, r.site_code)
        yield {"entity_type": et, "entity_id": eid, "ward_id": r.ward_id, "site_code": r.site_code,
               "observed_at": r.triggered_at, "code": "epi.response", "value": r.playbook_key,
               "value_bool": r.outbreak_declared, "source_ref": f"epi_response:{r.id}"}
    q = db.query(EpiTask).filter(EpiTask.kind == "followup", EpiTask.status == "done", EpiTask.hh_id.isnot(None))
    for t in q:
        base = {"entity_type": "household", "entity_id": t.hh_id, "observed_at": t.done_at or t.due,
                "source_ref": f"epi_task:{t.id}"}
        if t.outcome:
            yield {**base, "code": "epi.followup_outcome", "value": t.outcome, "value_num": t.day}
        if t.work_days is not None:
            yield {**base, "code": "epi.followup_work_days", "value": t.work_days}


MODULE = ModuleDef(
    name="epidemic", label_en="Epidemic engine", label_ml="പകർച്ചവ്യാധി പ്രതികരണം", entities=("ward", "household"),
    observations=[obs(f"epi.risk.{k}", f"Weekly threat level: {en} (value = low|watch|high, value_num = score)",
                      f"ആഴ്ചതോറുമുള്ള ഭീഷണി നില: {ml}", type="text", allowed=("low", "watch", "high"),
                      entity_types=U, roles=RISK_VIEW, suppress=False)
                  for k, (en, ml, _pb) in DISEASES.items()] + [
        obs("epi.response", "Response opened (value = playbook; bool = outbreak declared)", "പ്രതികരണം ആരംഭിച്ചു",
            type="text", entity_types=U, roles=RESP_VIEW, suppress=False),
        obs("epi.followup_outcome", "Follow-up outcome (value_num = day 3/7)", "ഫോളോ-അപ്പ് ഫലം", type="text",
            allowed=OUTCOMES, entity_types=("household",), roles=FIELD_VIEW),
        obs("epi.followup_work_days", "Workdays lost at follow-up", "ഫോളോ-അപ്പിൽ നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", unit="days",
            entity_types=("household",), roles=FIELD_VIEW),
    ],
    extract=extract)
