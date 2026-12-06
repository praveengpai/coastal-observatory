"""Structured illness report from the household QR page: who is ill, which symptoms, since when, danger signs.

Shared by the anonymous report (`POST /api/public/h/{code}/symptom`, help desk only) and the logged-in household
report (`POST /api/public/h/{code}/report-illness`, help desk + the epidemic verification path).

One report can cover several people (a cluster signal):
  * logged in: tick household members (by their person id, which only this home's token can list) and/or
    "someone else / visitor" (age group + sex);
  * anonymous: for each ill person an age group and sex; members can never be picked.
Symptoms, onset, fever days, danger signs and care apply to every person in the report (the page says: if people
have different illnesses, send one report each).

Symptoms map to the IDSP Form S syndromes through report conditions (`idsp._from_condition`). The old symptom codes
(diarrhoea, vomiting, fever, jaundice, other) keep their meaning, so older clients and stored rows still work.
"""
from datetime import date, timedelta

from pydantic import BaseModel, Field

# code: (English, spoken Malayalam). Order = order on the page.
SYMPTOM_LABELS = {
    "fever": ("Fever", "പനി"),
    "diarrhoea": ("Diarrhoea / loose stools", "വയറിളക്കം"),
    "vomiting": ("Vomiting", "ഛർദ്ദി"),
    "blood_stool": ("Blood in stool", "മലത്തിൽ രക്തം"),
    "cough_2w": ("Cough for more than 2 weeks", "രണ്ടാഴ്ചയിലേറെയായി ചുമ"),
    "breathless": ("Breathlessness", "ശ്വാസംമുട്ടൽ"),
    "rash": ("Rash (red spots on the body)", "ദേഹത്ത് ചുവന്ന പാടുകൾ"),
    "jaundice": ("Yellow eyes / jaundice", "കണ്ണിൽ മഞ്ഞ (മഞ്ഞപ്പിത്തം)"),
    "joint_pain": ("Joint pain", "സന്ധിവേദന"),
    "body_ache": ("Headache / body ache", "തലവേദന / ദേഹവേദന"),
    "red_eyes": ("Red eyes", "കണ്ണ് ചുവപ്പ്"),
    "animal_bite": ("Dog / animal bite", "പട്ടിയോ മറ്റു മൃഗമോ കടിച്ചു"),
    "other": ("Something else", "മറ്റെന്തെങ്കിലും"),
}
SYMPTOMS = tuple(SYMPTOM_LABELS)
LEGACY_SYMPTOMS = ("diarrhoea", "vomiting", "fever", "jaundice", "other")      # all still valid

DANGER_LABELS = {
    "drowsy": ("Very drowsy or unconscious", "വല്ലാത്ത മയക്കം / ബോധമില്ല"),
    "not_drinking": ("Not able to drink or breastfeed", "വെള്ളം കുടിക്കാനോ മുലകുടിക്കാനോ പറ്റുന്നില്ല"),
    "low_urine": ("Very little or no urine", "മൂത്രം വളരെ കുറവ് / ഇല്ല"),
    "fits": ("Fits (convulsions)", "ജന്നി / ഫിറ്റ്സ്"),
    "breathing": ("Difficulty in breathing", "ശ്വാസം എടുക്കാൻ ബുദ്ധിമുട്ട്"),
    "bleeding": ("Bleeding (gums, nose, vomit, stool or skin)", "രക്തം വരുന്നു (മോണ, മൂക്ക്, ഛർദ്ദി, മലം, തൊലി)"),
}
DANGER = tuple(DANGER_LABELS)

AGE_GROUP_LABELS = {
    "u5": ("Under 5 years", "5 വയസ്സിൽ താഴെ"),
    "5_14": ("5 to 14 years", "5 മുതൽ 14 വയസ്സ്"),
    "15_59": ("15 to 59 years", "15 മുതൽ 59 വയസ്സ്"),
    "60p": ("60 years or more", "60 വയസ്സും മുകളിലും"),
}
AGE_GROUPS = tuple(AGE_GROUP_LABELS)
SEX_LABELS = {"m": ("Male", "പുരുഷൻ"), "f": ("Female", "സ്ത്രീ"), "o": ("Other", "മറ്റുള്ളവർ")}

ONSET_LABELS = {
    "today": ("Today", "ഇന്ന്"),
    "yesterday": ("Yesterday", "ഇന്നലെ"),
    "2_3d": ("2 to 3 days ago", "2-3 ദിവസം മുമ്പ്"),
    "gt3d": ("More than 3 days ago", "3 ദിവസത്തിലേറെ മുമ്പ്"),
}
ONSET_DAYS = {"today": 0, "yesterday": 1, "2_3d": 2, "gt3d": 4}

# seen a doctor? -> Report.care (epidemic_response.CARE)
CARE_LABELS = {
    "none": ("No, not yet", "ഇല്ല, ഇതുവരെ ഇല്ല"),
    "govt": ("Yes: government hospital or health centre", "ഉണ്ട്: സർക്കാർ ആശുപത്രി / ആരോഗ്യ കേന്ദ്രം"),
    "private": ("Yes: private hospital or clinic", "ഉണ്ട്: സ്വകാര്യ ആശുപത്രി / ക്ലിനിക്"),
    "pharmacy": ("Only medicine from a pharmacy", "മെഡിക്കൽ ഷോപ്പിൽ നിന്ന് മരുന്ന് മാത്രം"),
    "admitted": ("Admitted in hospital now", "ഇപ്പോൾ ആശുപത്രിയിൽ കിടക്കുന്നു"),
}
CARE = tuple(CARE_LABELS)


def age_group_of(age: int | None) -> str | None:
    if age is None:
        return None
    return "u5" if age < 5 else "5_14" if age < 15 else "15_59" if age < 60 else "60p"


def onset_date(code: str | None, given: date | None, today: date) -> date | None:
    if given:
        return given
    if code in ONSET_DAYS:
        return today - timedelta(days=ONSET_DAYS[code])
    return None


def check_onset(given: date | None, today: date):
    """ValueError when a typed onset date is in the future or more than 60 days back."""
    if given and (given > today or given < today - timedelta(days=60)):
        raise ValueError("The date the illness started must be within the last 60 days.")


def conditions(symptoms, fever_days: int | None = None, danger=()) -> list[str]:
    """Report conditions (see idsp._from_condition) for ONE person with these symptoms. Several are possible
    (e.g. diarrhoea and fever). 'other' when nothing maps to a syndrome (the ASHA then verifies the report itself)."""
    s, d = set(symptoms or ()), set(danger or ())
    out = []

    def add(c):
        if c not in out:
            out.append(c)
    fever = "fever" in s
    if "blood_stool" in s:
        add("dysentery")                      # loose stools with blood (lws_blood)
    elif "diarrhoea" in s or ("vomiting" in s and not fever):
        add("diarrhoea")                      # vomiting without fever is treated as diarrhoeal illness (as before);
        #                                       with fever it goes with the fever syndrome instead
    if "jaundice" in s:
        add("jaundice")
    if "cough_2w" in s:
        add("cough_fever_2w" if fever else "cough_2w")
    if "animal_bite" in s:
        add("animal_bite")
    if fever and "cough_fever_2w" not in out:
        if "bleeding" in d:
            add("fever_bleed")
        elif d & {"drowsy", "fits"}:
            add("fever_altered")
        elif "rash" in s:
            add("fever_rash")
        elif "breathless" in s or "breathing" in d:
            add("resp")
        else:
            add("fever")
    if not out:
        add("other")
    return out


def is_danger(danger, symptoms=(), age: int | None = None, age_group: str | None = None) -> bool:
    """A danger sign, or blood in the stool of a child under 5 (urgent in IDSP as well)."""
    under5 = (age is not None and age < 5) or age_group == "u5"
    return bool(danger) or ("blood_stool" in (symptoms or ()) and under5)


def labels(table: dict, codes, lang: str = "en") -> list[str]:
    i = 1 if lang == "ml" else 0
    return [table[c][i] if c in table else c for c in (codes or [])]


def vocab() -> dict:
    """Everything the QR page and the staff pages need to label a report, in both languages."""
    def tab(t):
        return {k: {"en": v[0], "ml": v[1]} for k, v in t.items()}
    return {"symptoms": tab(SYMPTOM_LABELS), "danger": tab(DANGER_LABELS), "age_groups": tab(AGE_GROUP_LABELS),
            "sex": tab(SEX_LABELS), "onset": tab(ONSET_LABELS), "care": tab(CARE_LABELS)}


class PersonIn(BaseModel):
    member: str | None = Field(default=None, max_length=16)       # a person id of THIS home (logged in only)
    age_group: str | None = Field(default=None, pattern="^(u5|5_14|15_59|60p)$")
    sex: str | None = Field(default=None, pattern="^(m|f|o)$")


class IllnessFields(BaseModel):
    """The structured part of an illness report (both endpoints). Everything is optional for older clients."""
    persons: list[PersonIn] | None = Field(default=None, max_length=20)
    other_text: str | None = Field(default=None, max_length=200)
    onset: str | None = Field(default=None, pattern="^(today|yesterday|2_3d|gt3d)$")
    onset_date: date | None = None
    fever_days: int | None = Field(default=None, ge=0, le=60)
    danger: list[str] = Field(default_factory=list, max_length=6)
    care: str | None = Field(default=None, pattern="^(none|govt|private|pharmacy|admitted)$")
    care_where: str | None = Field(default=None, max_length=120)
