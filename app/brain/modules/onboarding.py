"""Onboarding: wards on record, camps/projects, ASHA coverage and admin-defined custom fields.
Custom fields are copied only when they are number, yes/no or select (never free text). ASHA phones never."""
import re

from ..registry import ALL, ModuleDef, obs
from ...models import Camp, GeoWard
from ...onboarding_models import AshaWard, CustomField, CustomValue, OnbEvent

ENT = {"camp": "camp", "ward": "ward", "household": "household"}       # custom-field entity -> brain entity
CODE_RE = re.compile(r"^[a-z0-9_]{1,40}$")


def _custom_fields(db):
    return [f for f in db.query(CustomField).filter(CustomField.active.is_(True))
            if f.entity in ENT and f.type in ("number", "yes_no", "select") and CODE_RE.match(f.key)]


def dynamic(db):
    out = []
    for f in _custom_fields(db):
        t = {"number": "num", "yes_no": "bool", "select": "text"}[f.type]
        out.append(obs(f"custom.{f.entity}.{f.key}", f"{f.label_en} (custom field)", f.label_ml or "", type=t,
                       allowed=tuple(str(o) for o in (f.options or [])), entity_types=(ENT[f.entity],),
                       temporal=False))
    return out


def extract(ctx):
    db = ctx.db
    for w in db.query(GeoWard):
        yield {"entity_type": "ward", "entity_id": str(w.id), "ward_id": w.id, "site_code": w.site_code,
               "code": "ward.active", "value": bool(w.active), "source_ref": f"geo_ward:{w.id}"}
    counts = {}
    for (wid,) in db.query(AshaWard.ward_id):
        counts[wid] = counts.get(wid, 0) + 1
    for wid, n in counts.items():
        yield {"entity_type": "ward", "entity_id": str(wid), "ward_id": wid, "code": "ward.asha_count", "value": n,
               "source_ref": f"asha_ward:{wid}"}
    events = {e.event_id: e for e in db.query(OnbEvent)}
    for c in db.query(Camp):
        ev = events.get(c.camp_id)
        yield {"entity_type": "camp", "entity_id": c.camp_id, "ward_id": c.ward_id, "site_code": c.site_code,
               "observed_at": c.camp_date, "code": "camp.held", "value": ev.kind if ev else "camp",
               "source_ref": f"camp:{c.camp_id}"}
    for e in events.values():
        if e.kind == "project":
            yield {"entity_type": "camp", "entity_id": e.event_id, "site_code": e.site_code,
                   "observed_at": e.event_date, "code": "camp.held", "value": "project",
                   "source_ref": f"onb_event:{e.event_id}"}
    fields = {(f.entity, f.key): f for f in _custom_fields(db)}
    for v in db.query(CustomValue):
        f = fields.get((v.entity, v.key))
        if not f or v.value in (None, ""):
            continue
        val = v.value
        if f.type == "yes_no":
            val = str(val).lower() in ("1", "yes", "true", "y")
        if f.type == "select" and f.options and str(val) not in [str(o) for o in f.options]:
            continue
        yield {"entity_type": ENT[f.entity], "entity_id": v.entity_id, "code": f"custom.{f.entity}.{f.key}",
               "value": val, "source_ref": f"custom_value:{v.id}"}


MODULE = ModuleDef(
    name="onboarding", label_en="Onboarding (wards, camps, ASHAs, custom fields)", label_ml="ഓൺബോർഡിങ്",
    entities=("ward", "camp", "household"),
    observations=[
        obs("ward.active", "Ward on record", "രേഖയിലുള്ള വാർഡ്", type="bool", entity_types=("ward",), temporal=False,
            roles=ALL),
        obs("ward.asha_count", "ASHAs assigned to the ward", "വാർഡിലെ ആശാ പ്രവർത്തകർ", entity_types=("ward",),
            temporal=False, roles=ALL),
        obs("camp.held", "Camp or project held (value = camp | project)", "ക്യാമ്പ് / പദ്ധതി", type="text",
            allowed=("camp", "project"), entity_types=("camp",), roles=ALL, suppress=False),
    ],
    dynamic=dynamic, extract=extract)
