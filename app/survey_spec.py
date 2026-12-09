"""The household registration questionnaire as one JSON-able spec: shared by the ODK form builder
(forms/build_forms.py: add-on block, source kinds, symptoms) and the web registration flow on the staff household page
(`GET /api/survey/spec`, app/ext_register.py; rendered by web/register.js).

NIO's questions come from app/nio_schema.py; the MAGICS add-on and basic household questions are defined here.
Relevance and constraint strings are ODK XPath; the web evaluates the same strings (nio_schema.evaluate is the Python
twin of the evaluator in web/register.js). Imports nothing that needs a database.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from . import nio_schema

VOICE_EN = "Tip: tap the microphone key on the keyboard and speak, in Malayalam or English."
VOICE_ML = "കീബോർഡിലെ മൈക്ക് അമർത്തി മലയാളത്തിലോ ഇംഗ്ലീഷിലോ പറഞ്ഞാൽ മതി."
from . import profile as _profile  # noqa: E402
PHONE_RE = _profile.phone_odk_regex()   # kerala-coastal: ^[6-9][0-9]{9}$

# Kind of water source (bottle and main drinking-water source). Names are stored (models.SOURCE_KINDS).
SOURCE_KINDS = [
    ("piped", "Piped supply (KWA)", "പൈപ്പ് വെള്ളം (KWA)"), ("open_well", "Open well", "തുറന്ന കിണർ"),
    ("borewell", "Borewell", "കുഴൽക്കിണർ"), ("public_well", "Public well", "പൊതു കിണർ"),
    ("public_tap", "Public tap", "പൊതു ടാപ്പ്"), ("tanker", "Tanker", "ടാങ്കർ വെള്ളം"),
    ("sump", "Sump or tank", "സംപ് / ടാങ്ക്"), ("pond", "Pond", "കുളം"),
    ("backwater", "Backwater or canal", "കായൽ / കനാൽ"), ("packaged", "Bottled or can water", "കുപ്പി / കാൻ വെള്ളം"),
    ("rainwater", "Rainwater (harvested)", "മഴവെള്ള സംഭരണി"), ("other", "Other", "മറ്റുള്ളവ")]
SYMPTOMS = [("diarrhoea", "Diarrhoea", "വയറിളക്കം"), ("vomiting", "Vomiting", "ഛർദ്ദി"),
            ("fever", "Fever", "പനി"), ("jaundice", "Jaundice", "മഞ്ഞപ്പിത്തം")]
STICKER = [("on_wall", "On the outside wall", "പുറം ഭിത്തിയിൽ ഒട്ടിച്ചു"),
           ("inside_door", "Inside the door", "വാതിലിനകത്ത് ഒട്ടിച്ചു"),
           ("pending", "Not yet put up", "ഇതുവരെ ഒട്ടിച്ചില്ല"),
           ("refused", "Household refused", "വീട്ടുകാർ വിസമ്മതിച്ചു")]
YES_NO = [("yes", "Yes", "അതെ"), ("no", "No", "ഇല്ല")]
LISTS = {"source_kind": SOURCE_KINDS, "symptom": SYMPTOMS, "sticker": STICKER, "yes_no": YES_NO}


@dataclass(frozen=True)
class AQ:
    """One MAGICS question (add-on or basic household details)."""
    field: str
    kind: str                     # integer | text | select_one <list> | select_multiple <list>
    en: str
    ml: str
    hint_en: str = ""
    hint_ml: str = ""
    required: bool = False
    rel: str = ""
    con: str = ""
    cmsg_en: str = ""
    cmsg_ml: str = ""
    appearance: str = ""
    step: str = "addon"           # web step: consent | basic | addon
    pii: bool = False             # goes to the restricted PII tables, never into survey data
    extra: dict = field(default_factory=dict)


G = "${consent}='yes'"
ILL = "${consent}='yes' and ${ill_2wk}='yes'"

CONSENT = AQ("consent", "select_one yes_no",
             "May we ask a few questions about the household's health and water, and use the answers without names "
             "for the study? Care and water testing are the same whether or not you agree.",
             "വീട്ടിലെ ആരോഗ്യത്തെയും വെള്ളത്തെയും കുറിച്ച് ചില ചോദ്യങ്ങൾ ചോദിക്കാനും ഉത്തരങ്ങൾ പേരില്ലാതെ പഠനത്തിന് "
             "ഉപയോഗിക്കാനും സമ്മതമാണോ? സമ്മതിച്ചാലും ഇല്ലെങ്കിലും ചികിത്സയും ജല പരിശോധനയും ഒരുപോലെ ലഭിക്കും.",
             required=True, appearance="horizontal-compact", step="consent")

# The add-on block, in the ODK form's order (obs_tag_house, obs_office_entry, obs_household_survey).
ADDON = (
    CONSENT,
    AQ("members_total", "integer", "Number of people living in this house", "ഈ വീട്ടിൽ താമസിക്കുന്നവരുടെ എണ്ണം",
       required=True, rel=G, con=". >= 1 and . <= 60", step="basic"),
    AQ("n_under5", "integer", "How many are under 5 years?", "5 വയസ്സിൽ താഴെയുള്ളവർ എത്ര?", required=True, rel=G,
       con=". >= 0 and . <= ${members_total}", cmsg_en="Cannot be more than the number of people in the house.",
       cmsg_ml="വീട്ടിലെ ആകെ ആളുകളെക്കാൾ കൂടാൻ പാടില്ല.", step="basic"),
    AQ("n_over60", "integer", "How many are 60 years or above?", "60 വയസ്സോ അതിനു മുകളിലോ ഉള്ളവർ എത്ര?", required=True,
       rel=G, con=". >= 0 and (. + ${n_under5}) <= ${members_total}",
       cmsg_en="Under-5s plus 60-and-above cannot be more than the number of people in the house.",
       cmsg_ml="5 വയസ്സിൽ താഴെയുള്ളവരും 60-ന് മുകളിലുള്ളവരും കൂടി ആകെ ആളുകളെക്കാൾ കൂടാൻ പാടില്ല.", step="basic"),
    AQ("households_sharing", "integer", "How many households share the main drinking-water source?",
       "പ്രധാന കുടിവെള്ള ഉറവിടം എത്ര വീടുകൾ പങ്കിടുന്നു?", hint_en="Enter 1 if only this house uses it.",
       hint_ml="ഈ വീട് മാത്രമാണെങ്കിൽ 1 നൽകുക.", required=True, rel=G, con=". >= 1 and . <= 500"),
    AQ("sampled_source_kind", "select_one source_kind", "Main source of drinking water",
       "കുടിവെള്ളത്തിന്റെ പ്രധാന ഉറവിടം", required=True, rel=G),
    AQ("ill_2wk", "select_one yes_no",
       "Has anyone in the house been ill with diarrhoea, vomiting, fever or jaundice in the past 2 weeks?",
       "കഴിഞ്ഞ 2 ആഴ്ചയിൽ വീട്ടിൽ ആർക്കെങ്കിലും വയറിളക്കം, ഛർദ്ദി, പനി, മഞ്ഞപ്പിത്തം എന്നിവ ഉണ്ടായോ?",
       required=True, rel=G, appearance="horizontal-compact"),
    AQ("ill_count", "integer", "How many people were ill?", "എത്ര പേർക്ക് അസുഖം ഉണ്ടായി?", required=True, rel=ILL,
       con=". >= 1 and . <= ${members_total}", cmsg_en="Must be between 1 and the number of people in the house.",
       cmsg_ml="1-നും വീട്ടിലെ ആകെ ആളുകൾക്കും ഇടയിൽ ആയിരിക്കണം."),
    AQ("ill_symptoms", "select_multiple symptom", "What illness?", "ഏത് അസുഖം?", required=True, rel=ILL),
    AQ("workdays_lost", "integer", "Workdays lost because of illness (all people together)",
       "അസുഖം കാരണം നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ (എല്ലാവരും ചേർന്ന്)", required=True, rel=ILL, con=". >= 0 and . <= 1000"),
    AQ("schooldays_lost", "integer", "School days lost because of illness (all children together)",
       "അസുഖം കാരണം നഷ്ടപ്പെട്ട സ്കൂൾ ദിവസങ്ങൾ (എല്ലാ കുട്ടികളും ചേർന്ന്)", required=True, rel=ILL,
       con=". >= 0 and . <= 1000"),
)

# Household details asked on the web "Basic" step (the ODK forms ask the same fields).
BASIC = (
    AQ("head_name", "text", "Name of the head of the household", "വീട്ടുകാരണവരുടെ പേര്", hint_en=VOICE_EN,
       hint_ml=VOICE_ML, required=True, step="basic", pii=True),
    AQ("phone", "text", "Phone number (for results)", "ഫോൺ നമ്പർ (ഫലം അറിയിക്കാൻ)", appearance="numbers",
       con=f"regex(., '{PHONE_RE}')", cmsg_en="Enter a 10-digit mobile number.", cmsg_ml="10 അക്ക മൊബൈൽ നമ്പർ നൽകുക.",
       hint_en="Optional.", hint_ml="ഐച്ഛികം.", step="basic", pii=True),
    AQ("house_name", "text", "House name or number", "വീട്ടുപേര് / നമ്പർ", step="basic", pii=True),
    AQ("landmark", "text", "Landmark", "അടയാളം", hint_en=VOICE_EN, hint_ml=VOICE_ML, step="basic", pii=True),
    AQ("in_building", "select_one yes_no", "Is this a flat or a house in a shared building?",
       "ഇത് ഫ്ലാറ്റോ പങ്കിട്ട കെട്ടിടത്തിലെ വീടോ ആണോ?", required=True, appearance="horizontal-compact", step="basic"),
    AQ("flat_no", "text", "Flat or door number", "ഫ്ലാറ്റ് / ഡോർ നമ്പർ", rel="${in_building}='yes'", step="basic"),
    AQ("premises_id", "text", "Building or complex name / ID (same for all flats in one building)",
       "കെട്ടിടം / കോംപ്ലക്സ് പേര് / ഐഡി (ഒരു കെട്ടിടത്തിലെ എല്ലാ ഫ്ലാറ്റുകൾക്കും ഒന്ന്)",
       rel="${in_building}='yes'", step="basic"),
    AQ("sticker_status", "select_one sticker", "Where is the QR sticker?", "QR സ്റ്റിക്കർ എവിടെയാണ്?", required=True,
       step="basic", extra={"default": "on_wall"}),
)
ADDON_BY_FIELD = {a.field: a for a in ADDON + BASIC}

# Survey sets chosen right after consent (owner, Dec 2026). Field names from BASIC / ADDON (MAGICS) or
# app/nio_schema.py (NIO); the bottle step is always asked. Edit here only: the web form, the server's validation
# and the "Complete Priority set" count all read these lists (served as `tiers` in /api/survey/spec).
# Essential ⊂ Priority ⊂ Full (Full = every question). Follow-ups are asked only when relevant. Whatever applies to
# the house but is not answered stays pending for a later visit ("Continue survey").
TIERS = {
    "essential": [                      # ≈ 5 minutes
        "head_name", "phone", "members_total", "n_under5", "n_over60",
        "drinking_source", "drinking_treatment", "water_acceptable", "has_toilet", "septic_type", "septic_distance",
        "house_flooded", "ill_2wk", "ill_count", "ill_symptoms",
    ],
    "priority": [                       # NIO's suggested set + essential
        "head_name", "phone", "landmark", "in_building", "flat_no", "sticker_status",
        "members_total", "n_under5", "n_over60",
        "drinking_source", "drinking_source_other", "other_water_source", "water_sufficient", "water_storage",
        "tank_cleaning", "test_frequency", "test_type", "drinking_treatment", "water_acceptable", "problem_frequency",
        "has_toilet", "septic_type", "septic_distance", "house_flooded", "garbage", "handwash_soap",
        "disease_incidence", "disease_treatment", "ill_2wk", "ill_count", "ill_symptoms",
    ],
}


def _opts(lst):
    return [{"name": n, "en": en, "ml": ml} for n, en, ml in lst]


def _bounds(con: str) -> tuple[int | None, int | None]:
    """Fixed lower/upper bounds in an integer constraint ('. >= 1 and . <= 60'), for the web's +/- buttons."""
    lo = re.search(r"\. >= (\d+)", con or "")
    hi = re.search(r"\. <= (\d+)", con or "")
    return (int(lo.group(1)) if lo else None), (int(hi.group(1)) if hi else None)


def aq_dict(a: AQ) -> dict:
    parts = a.kind.split()
    lo, hi = _bounds(a.con) if parts[0] == "integer" else (None, None)
    return {"field": a.field, "kind": parts[0], "list": parts[1] if len(parts) > 1 else None,
            "en": a.en, "ml": a.ml, "hint_en": a.hint_en, "hint_ml": a.hint_ml, "required": a.required,
            "rel": a.rel, "constraint": a.con, "cmsg_en": a.cmsg_en or ("Please check this value." if a.con else ""),
            "cmsg_ml": a.cmsg_ml or ("ഈ മൂല്യം ഒന്നുകൂടി പരിശോധിക്കുക." if a.con else ""), "step": a.step,
            "pii": a.pii, "lo": lo, "hi": hi, "options": _opts(LISTS[parts[1]]) if len(parts) > 1 else [], **a.extra}


def nio_dict(q: nio_schema.Q) -> dict:
    con, cen, cml = q.constraint()
    hen, hml = q.hints()
    return {"field": q.field, "kind": q.kind, "en": q.shown, "ml": q.ml, "hint_en": hen, "hint_ml": hml,
            "required": q.required, "rel": q.rel, "constraint": con, "cmsg_en": cen, "cmsg_ml": cml,
            "exclusive": q.exclusive or None, "lo": q.lo, "hi": q.hi, "nio": q.nio,
            "section": nio_schema.section_of(q.field),
            "options": [{"name": o.name, "en": o.en, "ml": o.ml} for o in q.opts]}


def _check_tiers():
    known = set(ADDON_BY_FIELD) | set(nio_schema.BY_FIELD)
    for name, fields in TIERS.items():
        bad = [f for f in fields if f not in known]
        if bad:
            raise ValueError(f"TIERS[{name!r}] names unknown fields: {bad}")
    if not set(TIERS["essential"]) <= set(TIERS["priority"]):
        raise ValueError("TIERS: every essential question must also be in priority")


_check_tiers()


def spec() -> dict:
    """Everything the web form needs; `version` changes whenever any question, option or rule changes."""
    body = {
        "gate_full": "${form_scope}='full' and ${consent}='yes'",
        "good_gps_m": 50,
        "phone_re": PHONE_RE,
        "sections": [{"key": k, "en": en, "ml": ml, "first": f} for k, en, ml, f in nio_schema.SECTIONS],
        "basic": [aq_dict(a) for a in BASIC],
        "addon": [aq_dict(a) for a in ADDON],
        "nio": [nio_dict(q) for q in nio_schema.FORM_QUESTIONS],
        "lists": {k: _opts(v) for k, v in LISTS.items()},
        "guessed": {k: sorted(v) for k, v in nio_schema.GUESSED.items()},
        "tiers": {k: list(v) for k, v in TIERS.items()},
    }
    body["version"] = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    return body
