"""Camp counters (station_record, from ODK or tick-sheet import) and camp attendance (camp_casesheet).
Free-text findings (other_dx, other_eye, other_skin, remarks) are never copied."""
from ..engine import to_dt
from ..registry import CLINICAL, SENSITIVE_CLINICAL, ModuleDef, obs
from ...models import Camp, CampCasesheet, StationRecord

GENMED = ("htn", "dm", "copd_asthma", "cad", "ckd", "anaemia", "thyroid", "arthritis", "epilepsy", "mental_health")
GENMED_LABEL = {"htn": ("Hypertension (doctor)", "രക്താതിമർദ്ദം"), "dm": ("Diabetes (doctor)", "പ്രമേഹം"),
                "copd_asthma": ("COPD / asthma", "സിഒപിഡി / ആസ്ത്മ"), "cad": ("Coronary artery disease", "ഹൃദ്രോഗം"),
                "ckd": ("Chronic kidney disease", "വൃക്കരോഗം"), "anaemia": ("Anaemia", "വിളർച്ച"),
                "thyroid": ("Thyroid disorder", "തൈറോയ്ഡ്"), "arthritis": ("Arthritis", "സന്ധിവാതം"),
                "epilepsy": ("Epilepsy", "അപസ്മാരം"), "mental_health": ("Mental health condition", "മാനസികാരോഗ്യം")}
DERM = ("fungal", "scabies", "eczema", "psoriasis", "leprosy_suspect")
NUM_DATA = {"pulse": ("camp.pulse", "/min"), "spo2": ("camp.spo2", "%"), "temp_c": ("camp.temp_c", "C"),
            "tug_seconds": ("camp.tug_seconds", "s"), "missing_n": ("camp.missing_teeth", None)}
BOOL_DATA = {"glaucoma_suspect": "camp.glaucoma_suspect", "spectacles_advised": "camp.spectacles_advised",
             "cognitive_concern": "camp.cognitive_concern", "fear_of_falling": "camp.fear_of_falling",
             "oral_lesion": "camp.oral_lesion", "hearing_aid_advised": "camp.hearing_aid_advised",
             "ear_discharge": "camp.ear_discharge"}
TEXT_DATA = {"periodontal": "camp.periodontal", "fall_risk": "camp.fall_risk", "ecg_result": "camp.ecg_result"}


def _flag(v):
    if v is None or v == "":
        return None
    return v in (1, True, "1", "yes", "true")


def extract(ctx):
    db = ctx.db
    camps = {c.camp_id: c for c in db.query(Camp)}
    q = db.query(StationRecord)
    if ctx.since:
        q = q.filter(StationRecord.collected_on >= ctx.since)
    for r in q:
        if not r.person_id:
            continue                     # findings wait for the registration upload to link a person
        camp = camps.get(r.camp_id)
        on = r.collected_on or (camp.camp_date if camp else None)
        base = {"entity_type": "person", "entity_id": r.person_id, "observed_at": on, "site_code": r.site_code,
                "age": r.age, "ward_id": camp.ward_id if camp and camp.ward_id else None}
        ref = f"station_record:{r.instance_id}"
        data = r.data or {}

        def y(code, value, **kw):
            return {**base, "code": code, "value": value, "source_ref": ref, **kw}

        for col, code in (("sbp", "camp.sbp"), ("dbp", "camp.dbp"), ("glucose", "camp.glucose"), ("hb", "camp.hb"),
                          ("bmi", "camp.bmi"), ("caries_n", "camp.caries_n"), ("falls", "camp.falls_12m"),
                          ("minicog", "camp.minicog"), ("cfs", "camp.cfs"), ("phq2", "camp.phq2")):
            v = getattr(r, col)
            if v is not None:
                yield y(code, v)
        if r.sbp is not None or r.dbp is not None:
            yield y("camp.bp_high", (r.sbp or 0) >= 140 or (r.dbp or 0) >= 90)
        if r.cataract:
            yield y("camp.cataract", r.cataract)
        if r.dr_worst:
            yield y("camp.retinopathy", r.dr_worst)
        for col, code in (("alone", "camp.lives_alone"), ("evac", "camp.needs_evac_help"), ("heat_sx", "camp.heat_symptoms")):
            v = getattr(r, col)
            if v is not None:
                yield y(code, v)
        for k, (code, unit) in NUM_DATA.items():
            if isinstance(data.get(k), (int, float)) and not isinstance(data.get(k), bool):
                yield y(code, data[k])
        for k, code in BOOL_DATA.items():
            f = _flag(data.get(k))
            if f is not None:
                yield y(code, f)
        for k, code in TEXT_DATA.items():
            if data.get(k):
                yield y(code, data[k])
        for k in GENMED:
            f = _flag(data.get(k))
            if f is not None:
                yield y(f"camp.dx_{k}", f)
        for k in DERM:
            f = _flag(data.get(k))
            if f is not None:
                yield y(f"camp.derm_{k}", f)
        hr, hl = data.get("hearing_r"), data.get("hearing_l")
        if hr or hl:
            yield y("camp.hearing_impaired", "impaired" in (hr, hl))
        if r.station:
            yield y("camp.station_seen", r.station)
        if r.referral or r.followup is not None:
            yield y("camp.referred", bool(r.referral), value_text=r.referral or None)
    q = db.query(CampCasesheet).filter(CampCasesheet.person_id.isnot(None))
    for cs in q:
        camp = camps.get(cs.camp_id)
        on = camp.camp_date if camp else cs.registered_at
        if ctx.since and on and to_dt(on) < ctx.since_dt():
            continue
        yield {"entity_type": "person", "entity_id": cs.person_id, "observed_at": on, "age": cs.age, "sex": cs.sex,
               "hh_id": cs.linked_hh_id, "site_code": camp.site_code if camp else None,
               "ward_id": camp.ward_id if camp and camp.ward_id else None,
               "code": "camp.attended", "value": cs.camp_id, "source_ref": f"camp_casesheet:{cs.id}"}


def links(ctx):
    for pid, camp_id, at in ctx.db.query(CampCasesheet.person_id, CampCasesheet.camp_id, CampCasesheet.registered_at) \
            .filter(CampCasesheet.person_id.isnot(None)):
        yield {"a_type": "person", "a_id": pid, "b_type": "camp", "b_id": camp_id, "relation": "attended",
               "from_date": at}


def _n(code, en, ml, unit=None, **kw):
    return obs(code, en, ml, unit=unit, roles=CLINICAL, **kw)


def _b(code, en, ml, roles=CLINICAL, **kw):
    return obs(code, en, ml, type="bool", roles=roles, **kw)


def _t(code, en, ml, allowed=(), **kw):
    return obs(code, en, ml, type="text", allowed=allowed, roles=CLINICAL, **kw)


OBS = [
    _n("camp.sbp", "Systolic BP", "സിസ്റ്റോളിക് രക്തസമ്മർദ്ദം", "mmHg"),
    _n("camp.dbp", "Diastolic BP", "ഡയസ്റ്റോളിക് രക്തസമ്മർദ്ദം", "mmHg"),
    _b("camp.bp_high", "BP 140/90 or above (reading)", "രക്തസമ്മർദ്ദം 140/90 അല്ലെങ്കിൽ കൂടുതൽ"),
    _n("camp.glucose", "Random blood sugar", "രക്തത്തിലെ പഞ്ചസാര", "mg/dL"),
    _n("camp.hb", "Haemoglobin", "ഹീമോഗ്ലോബിൻ", "g/dL"),
    _n("camp.bmi", "Body-mass index", "ബിഎംഐ", "kg/m2"),
    _n("camp.pulse", "Pulse", "നാഡിമിടിപ്പ്", "/min"),
    _n("camp.spo2", "SpO2", "ഓക്സിജൻ നില", "%"),
    _n("camp.temp_c", "Temperature", "ശരീര താപനില", "C"),
    _t("camp.cataract", "Cataract", "തിമിരം", ("none", "r", "l", "both", "imm", "mat")),
    _t("camp.retinopathy", "Diabetic retinopathy (worst eye)", "ഡയബറ്റിക് റെറ്റിനോപ്പതി",
       ("none", "suspect", "present", "not_examined")),
    _b("camp.glaucoma_suspect", "Glaucoma suspect", "ഗ്ലോക്കോമ സംശയം"),
    _b("camp.spectacles_advised", "Spectacles advised", "കണ്ണട നിർദ്ദേശിച്ചു"),
    _n("camp.caries_n", "Teeth with caries", "ദന്തക്ഷയമുള്ള പല്ലുകൾ"),
    _n("camp.missing_teeth", "Missing teeth", "നഷ്ടപ്പെട്ട പല്ലുകൾ"),
    _t("camp.periodontal", "Periodontal status", "മോണയുടെ നില", ("healthy", "gingivitis", "periodontitis")),
    _b("camp.oral_lesion", "Oral lesion", "വായിലെ മുറിവ്/വ്രണം"),
    _b("camp.ear_discharge", "Ear discharge", "ചെവിയിൽ നിന്ന് സ്രവം"),
    _b("camp.hearing_impaired", "Hearing impaired (either ear)", "കേൾവിക്കുറവ്"),
    _b("camp.hearing_aid_advised", "Hearing aid advised", "ശ്രവണസഹായി നിർദ്ദേശിച്ചു"),
    _t("camp.ecg_result", "ECG result", "ഇസിജി ഫലം", ("normal", "abnormal", "inconclusive")),
    _n("camp.falls_12m", "Falls in the last 12 months", "കഴിഞ്ഞ 12 മാസത്തെ വീഴ്ചകൾ"),
    _n("camp.tug_seconds", "Timed up-and-go", "ടൈംഡ് അപ്-ആൻഡ്-ഗോ", "s"),
    _b("camp.fear_of_falling", "Fear of falling", "വീഴുമെന്ന ഭയം"),
    _t("camp.fall_risk", "Fall risk", "വീഴ്ച സാധ്യത", ("low", "moderate", "high")),
    obs("camp.minicog", "Mini-Cog score (0-5)", "മിനി-കോഗ് സ്കോർ", roles=SENSITIVE_CLINICAL),
    _b("camp.cognitive_concern", "Cognitive concern", "ഓർമ്മക്കുറവ് സംശയം", roles=SENSITIVE_CLINICAL),
    _n("camp.cfs", "Clinical frailty scale", "ക്ലിനിക്കൽ ഫ്രെയിൽറ്റി സ്കെയിൽ"),
    obs("camp.phq2", "PHQ-2 score", "പിഎച്ച്ക്യു-2 സ്കോർ", roles=SENSITIVE_CLINICAL),
    _b("camp.lives_alone", "Older person lives alone", "പ്രായമായ വ്യക്തി ഒറ്റയ്ക്ക് താമസം"),
    _b("camp.needs_evac_help", "Needs help to evacuate", "ഒഴിപ്പിക്കാൻ സഹായം വേണം"),
    _b("camp.heat_symptoms", "Heat symptoms", "ചൂട് ലക്ഷണങ്ങൾ"),
    _t("camp.station_seen", "Counter visited", "സന്ദർശിച്ച കൗണ്ടർ"),
    _b("camp.referred", "Referred from a counter (value_text = counter)", "റഫർ ചെയ്തു"),
    _t("camp.attended", "Attended camp (value = camp ID)", "ക്യാമ്പിൽ പങ്കെടുത്തു"),
] + [_b(f"camp.dx_{k}", *GENMED_LABEL[k], roles=SENSITIVE_CLINICAL if k == "mental_health" else CLINICAL)
     for k in GENMED] + [_b(f"camp.derm_{k}", f"Skin: {k.replace('_', ' ')}", "ത്വക്ക് രോഗം") for k in DERM]

MODULE = ModuleDef(name="camp_stations", label_en="Camp counters", label_ml="ക്യാമ്പ് കൗണ്ടറുകൾ",
                   entities=("person", "camp", "ward"), observations=OBS, extract=extract, links=links)
