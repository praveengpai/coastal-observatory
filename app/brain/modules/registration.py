"""ODK camp registration (registration table): symptoms, conditions and exposures as coded values.
The `data` JSON is not copied (it can hold free text)."""
import re

from ..registry import CLINICAL, ModuleDef, obs
from ...models import Registration

TOKEN = re.compile(r"^[a-z0-9_]{1,40}$")


def extract(ctx):
    q = ctx.db.query(Registration)
    if ctx.since:
        q = q.filter(Registration.collected_on >= ctx.since)
    for r in q:
        base = {"entity_type": "person", "entity_id": r.person_id, "observed_at": r.collected_on or r.submitted_at,
                "site_code": r.site_code, "hh_id": r.hh_id, "age": r.age, "sex": r.sex}
        ref = f"registration:{r.instance_id}"
        yield {**base, "code": "reg.registered", "value": True, "source_ref": ref}
        if r.camp_id:
            yield {**base, "code": "reg.camp", "value": r.camp_id, "source_ref": ref}
        if r.occupation and TOKEN.match(r.occupation):
            yield {**base, "code": "reg.occupation", "value": r.occupation, "source_ref": ref}
        if r.tobacco and TOKEN.match(r.tobacco):
            yield {**base, "code": "reg.tobacco", "value": r.tobacco, "source_ref": ref}
        if r.wade is not None:
            yield {**base, "code": "reg.wades_in_water", "value": r.wade, "source_ref": ref}
        for field, code in (("symptoms", "reg.symptom"), ("conditions", "reg.condition")):
            for tok in sorted(set((getattr(r, field) or "").split())):
                if TOKEN.match(tok) and tok != "none":
                    yield {**base, "code": code, "value": tok, "source_ref": f"{ref}#{field}:{tok}"}


MODULE = ModuleDef(
    name="registration", label_en="Camp registration (ODK)", label_ml="ക്യാമ്പ് രജിസ്ട്രേഷൻ",
    entities=("person", "household"),
    observations=[
        obs("reg.registered", "Registered at a camp desk (ODK)", "ക്യാമ്പിൽ രജിസ്റ്റർ ചെയ്തു", type="bool", roles=CLINICAL),
        obs("reg.camp", "Camp ID at registration", "ക്യാമ്പ് ഐഡി", type="text", roles=CLINICAL),
        obs("reg.occupation", "Occupation", "തൊഴിൽ", type="text", roles=CLINICAL),
        obs("reg.tobacco", "Tobacco use", "പുകയില ഉപയോഗം", type="text", roles=CLINICAL),
        obs("reg.wades_in_water", "Wades in flood/backwater", "വെള്ളത്തിൽ ഇറങ്ങുന്നു", type="bool", roles=CLINICAL),
        obs("reg.symptom", "Recent symptom (one row per symptom)", "സമീപകാല ലക്ഷണം", type="text", roles=CLINICAL),
        obs("reg.condition", "Known condition (one row per condition)", "അറിയാവുന്ന രോഗം", type="text", roles=CLINICAL),
    ],
    extract=extract)
