"""Household WASH and composition: CSIR-NIO WASH survey (wash_survey), camp household survey (household_survey)
and MAGICS add-on answers (addon_response). Coded answers only; no names, phones or free text."""
from ..registry import ALL, ModuleDef, obs
from ...models import AddonResponse, HouseholdSurvey, WashSurvey

FLOOD_RISK = {"monsoon", "heavy", "tides", "often"}
MULTI = {"drinking_source": "wash.drinking_source", "drinking_treatment": "wash.drinking_treatment"}


def _yes(v):
    if v in (None, ""):
        return None
    return str(v).lower() in ("yes", "1", "true")


def _tokens(v):
    if isinstance(v, list):
        return [str(x) for x in v]
    return str(v or "").split()


def extract(ctx):
    db = ctx.db
    q = db.query(WashSurvey)
    if ctx.since:
        q = q.filter(WashSurvey.collected_on >= ctx.since)
    for w in q:
        d = w.data or {}
        base = {"entity_type": "household", "entity_id": w.hh_id, "observed_at": w.collected_on or w.created_at,
                "source_ref": f"wash_survey:{w.instance_id}"}
        t = _yes(d.get("has_toilet"))
        if t is not None:
            yield {**base, "code": "wash.has_toilet", "value": t}
        if d.get("septic_distance"):
            yield {**base, "code": "wash.septic_distance", "value": d["septic_distance"]}
            yield {**base, "code": "wash.septic_near_source", "value": d["septic_distance"] == "lt5"}
        if d.get("house_flooded"):
            yield {**base, "code": "wash.house_flooded", "value": d["house_flooded"]}
            yield {**base, "code": "wash.flood_prone", "value": d["house_flooded"] in FLOOD_RISK}
        if d.get("septic_flooded"):
            yield {**base, "code": "wash.septic_flooded", "value": d["septic_flooded"] in FLOOD_RISK}
        hw = _yes(d.get("handwash_soap"))
        if hw is not None:
            yield {**base, "code": "wash.handwash_soap", "value": hw}
        for k, code in MULTI.items():
            for tok in sorted(set(_tokens(d.get(k)))):
                yield {**base, "code": code, "value": tok, "source_ref": f"{base['source_ref']}#{k}:{tok}"}
    q = db.query(HouseholdSurvey)
    if ctx.since:
        q = q.filter(HouseholdSurvey.collected_on >= ctx.since)
    for s in q:
        base = {"entity_type": "household", "entity_id": s.hh_id, "observed_at": s.collected_on,
                "site_code": s.site_code, "source_ref": f"household_survey:{s.instance_id}"}
        for col, code in (("hh_size", "hh.size"), ("hh_n5", "hh.n_under5"), ("hh_n60", "hh.n_over60"),
                          ("tds", "wash.tds_home"), ("flood_times", "wash.flood_times")):
            v = getattr(s, col)
            if v is not None:
                yield {**base, "code": code, "value": v}
        if s.toilet:
            yield {**base, "code": "wash.toilet_type", "value": s.toilet}
            yield {**base, "code": "wash.has_toilet", "value": s.toilet not in ("none", "open", "od")}
        if s.flood is not None:
            yield {**base, "code": "wash.flood_prone", "value": s.flood}
        if s.salty:
            yield {**base, "code": "wash.water_salty", "value": s.salty}
        if s.septic_dist:
            yield {**base, "code": "wash.septic_near_source", "value": s.septic_dist in ("lt5", "<5", "lt10")}
        if s.water_drink:
            yield {**base, "code": "wash.drinking_source", "value": s.water_drink,
                   "source_ref": f"{base['source_ref']}#drinking_source:{s.water_drink}"}
    q = db.query(AddonResponse)
    if ctx.since:
        q = q.filter(AddonResponse.collected_on >= ctx.since)
    for a in q:
        if a.consent is False:
            continue
        base = {"entity_type": "household", "entity_id": a.hh_id, "observed_at": a.collected_on,
                "source_ref": f"addon_response:{a.id}"}
        for col, code in (("members_total", "hh.size"), ("n_under5", "hh.n_under5"), ("n_over60", "hh.n_over60"),
                          ("households_sharing", "hh.households_sharing_source"), ("ill_count", "addon.ill_count"),
                          ("workdays_lost", "addon.workdays_lost"), ("schooldays_lost", "addon.schooldays_lost")):
            v = getattr(a, col)
            if v is not None:
                yield {**base, "code": code, "value": v}
        if a.ill_2wk is not None:
            yield {**base, "code": "addon.ill_2wk", "value": a.ill_2wk}
        for tok in sorted(set((a.ill_symptoms or "").split())):
            yield {**base, "code": "addon.symptom", "value": tok, "source_ref": f"addon_response:{a.id}#sx:{tok}"}


H = ("household",)
MODULE = ModuleDef(
    name="wash_survey", label_en="Household WASH and composition", label_ml="വീടുകളിലെ ജലം, ശുചിത്വം, അംഗങ്ങൾ",
    entities=H,
    observations=[
        obs("wash.has_toilet", "Household has a toilet", "വീട്ടിൽ ശൗചാലയം ഉണ്ട്", type="bool", entity_types=H),
        obs("wash.toilet_type", "Toilet type (camp survey)", "ശൗചാലയത്തിന്റെ തരം", type="text", entity_types=H),
        obs("wash.septic_distance", "Septic tank to water source distance", "സെപ്റ്റിക് ടാങ്ക് - ജലസ്രോതസ്സ് ദൂരം",
            type="text", allowed=("lt5", "gt5", "gt10"), entity_types=H),
        obs("wash.septic_near_source", "Septic tank under 5 m from water source", "സെപ്റ്റിക് ടാങ്ക് 5 മീറ്ററിനുള്ളിൽ",
            type="bool", entity_types=H),
        obs("wash.house_flooded", "House / compound floods", "വീട്ടിൽ വെള്ളം കയറും", type="text",
            allowed=("never", "monsoon", "heavy", "tides", "often"), entity_types=H),
        obs("wash.flood_prone", "Flood-prone household", "വെള്ളപ്പൊക്ക സാധ്യതയുള്ള വീട്", type="bool", entity_types=H),
        obs("wash.septic_flooded", "Septic tank floods", "സെപ്റ്റിക് ടാങ്കിൽ വെള്ളം കയറും", type="bool", entity_types=H),
        obs("wash.flood_times", "Times flooded (camp survey)", "വെള്ളപ്പൊക്കം എത്ര തവണ", entity_types=H),
        obs("wash.handwash_soap", "Washes hands with soap after toilet", "സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുന്നു", type="bool",
            entity_types=H),
        obs("wash.drinking_source", "Drinking water source (one row per source)", "കുടിവെള്ള സ്രോതസ്സ്", type="text",
            entity_types=H),
        obs("wash.drinking_treatment", "Treatment before drinking (one row per method)", "കുടിക്കുന്നതിന് മുമ്പുള്ള ശുദ്ധീകരണം",
            type="text", entity_types=H),
        obs("wash.tds_home", "TDS measured at home (camp survey)", "വീട്ടിൽ അളന്ന ടിഡിഎസ്", unit="ppm", entity_types=H),
        obs("wash.water_salty", "Water tastes salty", "വെള്ളത്തിന് ഉപ്പുരസം", type="text", entity_types=H),
        obs("hh.size", "Household members", "വീട്ടിലെ അംഗങ്ങൾ", entity_types=H, roles=ALL),
        obs("hh.n_under5", "Children under 5", "5 വയസ്സിൽ താഴെയുള്ള കുട്ടികൾ", entity_types=H),
        obs("hh.n_over60", "People aged 60+", "60 വയസ്സിന് മുകളിലുള്ളവർ", entity_types=H),
        obs("hh.households_sharing_source", "Households sharing the water source", "സ്രോതസ്സ് പങ്കിടുന്ന വീടുകൾ",
            entity_types=H),
        obs("addon.ill_2wk", "Anyone ill in the past 2 weeks", "കഴിഞ്ഞ 2 ആഴ്ചയിൽ രോഗം", type="bool", entity_types=H),
        obs("addon.ill_count", "People ill in the past 2 weeks", "രോഗബാധിതരുടെ എണ്ണം", entity_types=H),
        obs("addon.symptom", "Symptom in the household (2 weeks)", "വീട്ടിലെ ലക്ഷണം", type="text",
            allowed=("diarrhoea", "vomiting", "fever", "jaundice"), entity_types=H),
        obs("addon.workdays_lost", "Workdays lost (add-on)", "നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ", unit="days", entity_types=H),
        obs("addon.schooldays_lost", "School days lost (add-on)", "നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ", unit="days",
            entity_types=H),
    ],
    extract=extract)
