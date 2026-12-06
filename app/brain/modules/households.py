"""Households, people and their links (household QR module). Ids and coded columns only: names, phones and
addresses stay in person_pii / household_pii."""
from ..registry import ALL, ModuleDef, obs
from ...models import Household, HouseholdSource, Person, PersonHousehold, SampleLink

HH_STATUS = ("issued", "active", "migrated", "merged", "inactive")


def extract(ctx):
    db = ctx.db
    for h in db.query(Household.hh_id, Household.status, Household.location_source, Household.activated_at,
                      Household.located_at, Household.current_ward_id, Household.issued_ward_id, Household.site_code):
        hh_id, status, loc, act, located = h[0], h[1], h[2], h[3], h[4]
        base = {"entity_type": "household", "entity_id": hh_id, "observed_at": act or located}
        yield {**base, "code": "hh.registered", "value": True, "source_ref": f"household:{hh_id}"}
        if status:
            yield {**base, "code": "hh.status", "value": status, "source_ref": f"household:{hh_id}"}
        yield {**base, "code": "hh.located", "value": bool(loc and loc != "none"), "source_ref": f"household:{hh_id}"}
    for p in db.query(Person.person_id, Person.age, Person.sex, Person.hh_id, Person.site_code, Person.registered_on,
                      Person.resident):
        pid = p[0]
        base = {"entity_type": "person", "entity_id": pid, "observed_at": p[5], "source_ref": f"person:{pid}",
                "hh_id": p[3], "site_code": p[4]}
        yield {**base, "code": "person.registered", "value": True}
        if p[1] is not None:
            yield {**base, "code": "person.age", "value": p[1]}
        yield {**base, "code": "person.resident", "value": bool(p[6])}


def links(ctx):
    db = ctx.db
    seen = set()
    for pid, hh, f, t, rel in db.query(PersonHousehold.person_id, PersonHousehold.hh_id, PersonHousehold.from_date,
                                       PersonHousehold.to_date, PersonHousehold.relation):
        seen.add((pid, hh))
        yield {"a_type": "person", "a_id": pid, "b_type": "household", "b_id": hh, "relation": rel or "member",
               "from_date": f, "to_date": t}
    for pid, hh in db.query(Person.person_id, Person.hh_id).filter(Person.hh_id.isnot(None)):
        if (pid, hh) not in seen:
            yield {"a_type": "person", "a_id": pid, "b_type": "household", "b_id": hh, "relation": "member"}
    for hh_id, (ward, _site) in ctx.households().items():
        if ward:
            yield {"a_type": "household", "a_id": hh_id, "b_type": "ward", "b_id": str(ward), "relation": "in_ward"}
    for hh, src, use in db.query(HouseholdSource.hh_id, HouseholdSource.source_id, HouseholdSource.use):
        yield {"a_type": "household", "a_id": hh, "b_type": "source", "b_id": src, "relation": use or "drinking"}
    for sid, hh, src, at in db.query(SampleLink.sample_id, SampleLink.hh_id, SampleLink.source_id, SampleLink.linked_at):
        if hh:
            yield {"a_type": "sample", "a_id": sid, "b_type": "household", "b_id": hh, "relation": "sampled_at",
                   "from_date": at}
        if src:
            yield {"a_type": "sample", "a_id": sid, "b_type": "source", "b_id": src, "relation": "sample_of",
                   "from_date": at}


MODULE = ModuleDef(
    name="households", label_en="Households and people", label_ml="വീടുകളും ആളുകളും",
    entities=("household", "person", "ward", "source", "sample"),
    observations=[
        obs("hh.registered", "Household on record", "രേഖയിലുള്ള വീട്", type="bool", entity_types=("household",),
            temporal=False, roles=ALL),
        obs("hh.status", "Household status", "വീടിന്റെ നില", type="text", allowed=HH_STATUS,
            entity_types=("household",), temporal=False),
        obs("hh.located", "Household has a GPS location", "വീടിന്റെ സ്ഥാനം രേഖപ്പെടുത്തി", type="bool",
            entity_types=("household",), temporal=False),
        obs("person.registered", "Person on record", "രേഖയിലുള്ള വ്യക്തി", type="bool", temporal=False),
        obs("person.age", "Age (years)", "പ്രായം", unit="years", temporal=False),
        obs("person.resident", "Usually lives here", "സ്ഥിരതാമസം", type="bool", temporal=False),
    ],
    extract=extract, links=links)
