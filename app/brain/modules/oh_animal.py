"""One Health animal health (A1 census, A2 events, A3 vet sentinel): animal holdings by household and species,
ward-level weekly animal event counts, weekly vet syndrome counts per facility."""
from collections import Counter

from ..registry import ONE_HEALTH, ModuleDef, obs
from ...idsp import week_start
from ...onehealth.animal_tables import AnimalVetCount, AnimalVetWeek
from ...onehealth.core_tables import AnimalEvent, AnimalHolding

H, W, F = ("animal_holding",), ("ward",), ("facility",)


def extract(ctx):
    db = ctx.db
    for h in db.query(AnimalHolding):
        base = {"entity_type": "animal_holding", "entity_id": f"{h.hh_id}:{h.species}", "observed_at": h.surveyed_on,
                "ward_id": h.ward_id, "site_code": h.site_code, "hh_id": h.hh_id, "source_ref": f"animal_holding:{h.id}"}
        yield {**base, "code": "animal.count", "value": h.count, "value_text": h.species}
        if h.vaccinated is not None:
            yield {**base, "code": "animal.vaccinated", "value": h.vaccinated, "value_text": h.species}
        if h.near_water_source_m is not None:
            yield {**base, "code": "animal.near_water_m", "value": h.near_water_source_m, "value_text": h.species}
        if h.antibiotic_use_30d is not None:
            yield {**base, "code": "animal.antibiotic_30d", "value": h.antibiotic_use_30d, "value_text": h.species}
    ev, dead = Counter(), Counter()
    for e in db.query(AnimalEvent).filter(AnimalEvent.ward_id.isnot(None)):
        if (e.data or {}).get("status") == "discarded":
            continue
        k = (e.ward_id, week_start(e.onset or e.reported_on))
        ev[k] += 1
        dead[k] += e.n_dead or 0
    for (w, ws), n in ev.items():
        base = {"entity_type": "ward", "entity_id": str(w), "ward_id": w, "observed_at": ws}
        yield {**base, "code": "animal.events_week", "value": n, "source_ref": f"animal_events:{w}:{ws}"}
        yield {**base, "code": "animal.dead_week", "value": dead[(w, ws)], "source_ref": f"animal_events:{w}:{ws}"}
    weeks = {w.id: w for w in db.query(AnimalVetWeek)}
    for c in db.query(AnimalVetCount):
        wk = weeks.get(c.week_id)
        if wk is None:
            continue
        yield {"entity_type": "facility", "entity_id": wk.facility_code, "observed_at": wk.week_start,
               "code": "animal.vet_syndrome_n", "value": c.n, "value_text": f"{c.species}/{c.syndrome}",
               "source_ref": f"vet_count:{c.id}"}


MODULE = ModuleDef(
    name="oh_animal", label_en="Animal health (census, events, vet sentinel)",
    label_ml="മൃഗാരോഗ്യം (കണക്കെടുപ്പ്, സംഭവങ്ങൾ, വെറ്റ് നിരീക്ഷണം)", entities=H + W + F,
    observations=[
        obs("animal.count", "Animals kept (value_text = species)", "വളർത്തുമൃഗങ്ങളുടെ എണ്ണം", unit="animals",
            entity_types=H, roles=ONE_HEALTH, suppress=False),
        obs("animal.vaccinated", "Animals vaccinated (value_text = species)", "വാക്സിൻ എടുത്തവ", unit="animals",
            entity_types=H, roles=ONE_HEALTH, suppress=False),
        obs("animal.near_water_m", "Animals kept this far from the drinking water source (m)",
            "കുടിവെള്ള സ്രോതസ്സിൽ നിന്നുള്ള ദൂരം (മീ)", unit="m", entity_types=H, roles=ONE_HEALTH, suppress=False),
        obs("animal.antibiotic_30d", "Antibiotics used for these animals in the past 30 days",
            "കഴിഞ്ഞ 30 ദിവസം ആന്റിബയോട്ടിക് ഉപയോഗിച്ചു", type="bool", entity_types=H, roles=ONE_HEALTH, suppress=False),
        obs("animal.events_week", "Animal events reported in the ward this week", "ഈ ആഴ്ച റിപ്പോർട്ട് ചെയ്ത മൃഗ സംഭവങ്ങൾ",
            unit="events", entity_types=W, roles=ONE_HEALTH, suppress=True, count_value=True),
        obs("animal.dead_week", "Animals reported dead in the ward this week", "ഈ ആഴ്ച ചത്ത മൃഗങ്ങൾ",
            unit="animals", entity_types=W, roles=ONE_HEALTH, suppress=True, count_value=True),
        obs("animal.vet_syndrome_n", "Vet hospital weekly cases (value_text = species/syndrome)",
            "വെറ്റ് ആശുപത്രി ആഴ്ച കേസുകൾ", unit="cases", entity_types=F, roles=ONE_HEALTH, suppress=False),
    ],
    extract=extract, version="1")
