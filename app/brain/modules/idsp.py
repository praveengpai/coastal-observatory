"""IDSP module (idsp_case). Only VERIFIED episodes count as cases; unverified community signals are kept apart
(idsp.signal) so they never mix with IDSP counts, mirroring app/idsp.py."""
from ..registry import IDSP_VIEW, ModuleDef, obs
from ...idsp import S_SYNDROMES
from ...models import IdspCase

WATER_BORNE = {"lws", "lws_blood", "jaundice"}


def extract(ctx):
    q = ctx.db.query(IdspCase)
    if ctx.since:
        q = q.filter(IdspCase.first_reported >= ctx.since)
    for c in q:
        if c.person_id:
            et, eid = "person", c.person_id
        elif c.hh_id:
            et, eid = "household", c.hh_id
        else:
            continue
        base = {"entity_type": et, "entity_id": eid, "observed_at": c.onset or c.first_reported, "site_code": c.site_code,
                "hh_id": c.hh_id, "age": c.age, "sex": c.sex, "source_ref": f"idsp_case:{c.id}"}
        if c.status != "verified":
            if c.status == "unverified":
                yield {**base, "code": "idsp.signal", "value": c.syndrome}
            continue
        yield {**base, "code": "idsp.case", "value": c.syndrome, "value_bool": True}
        if c.syndrome in WATER_BORNE:
            yield {**base, "code": "idsp.water_borne_case", "value": True}
        yield {**base, "code": "idsp.admitted", "value": bool(c.admitted)}
        yield {**base, "code": "idsp.died", "value": bool(c.died)}
        if c.work_days:
            yield {**base, "code": "idsp.work_days", "value": c.work_days}
        if c.p_diagnosis:
            yield {**base, "code": "idsp.diagnosis", "value": c.p_diagnosis}


P = ("person", "household")
SYN = tuple(k for k, _ in S_SYNDROMES)
MODULE = ModuleDef(
    name="idsp", label_en="IDSP surveillance", label_ml="ഐഡിഎസ്പി നിരീക്ഷണം", entities=P,
    observations=[
        obs("idsp.case", "Verified IDSP case (value = Form S syndrome)", "സ്ഥിരീകരിച്ച ഐഡിഎസ്പി കേസ്", type="text",
            allowed=SYN, entity_types=P, roles=IDSP_VIEW),
        obs("idsp.water_borne_case", "Verified water-borne syndrome (LWS, bloody LWS, jaundice)",
            "സ്ഥിരീകരിച്ച ജലജന്യ രോഗം", type="bool", entity_types=P, roles=IDSP_VIEW),
        obs("idsp.signal", "Unverified community signal (not an IDSP case)", "സ്ഥിരീകരിക്കാത്ത സൂചന", type="text",
            allowed=SYN, entity_types=P, roles=IDSP_VIEW),
        obs("idsp.admitted", "Admitted", "ആശുപത്രിയിൽ പ്രവേശിപ്പിച്ചു", type="bool", entity_types=P, roles=IDSP_VIEW),
        obs("idsp.died", "Died", "മരണം", type="bool", entity_types=P, roles=IDSP_VIEW),
        obs("idsp.work_days", "Workdays lost (IDSP case)", "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", unit="days", entity_types=P,
            roles=IDSP_VIEW),
        obs("idsp.diagnosis", "Form P diagnosis", "ഫോം പി രോഗനിർണയം", type="text", entity_types=P, roles=IDSP_VIEW),
    ],
    extract=extract)
