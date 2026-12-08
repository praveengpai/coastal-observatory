"""CSIR-NIO's household WASH survey (their Google Form): the single source of truth.

Used by the ODK form builder (forms/build_forms.py, form `obs_household_survey`), the web registration flow on the
staff household page (served as JSON by `GET /api/survey/spec`, app/survey_spec.py) and the NIO-format export
(app/wash_survey.py), so a question, its options, its relevance and its place in NIO's column order can never drift
apart. This module imports nothing from the rest of the app (the form builder loads it without a database).

How it is organised
- `COLUMNS`: NIO's export columns in their exact order (header text verbatim, "Ward name" replaced by "Sample ID").
  Seven columns are filled automatically (Timestamp, Score, Sample ID, Date, Latitude, Longitude, Microbiology
  samples); the other 44 are questions.
- `QUESTIONS`: those 44, in NIO's order: stable field name (what ODK stores), NIO header verbatim, type,
  options as (name, NIO label, Malayalam label[, English shown to users]), relevance, export rules.
- `EXTRAS`: a few MAGICS follow-up questions asked right after an NIO question (for example "is the well
  protected?", needed to place the answer on the WHO/UNICEF JMP ladder). They are stored with the survey but are
  NOT NIO export columns, so NIO's file keeps its exact layout. `FORM_QUESTIONS` is the asking order (44 + extras).
- Labels shown to users go through `display()` (collapses spaces, fixes obvious typos) or an option's `show` text
  (where NIO's own label is ambiguous, e.g. ">5m" next to ">10m" is shown as "5-10 m"); the export always writes
  NIO's own label text.
- `GUESSED`: options NIO's export never showed, or that MAGICS added from standard instruments (JMP 2018 core
  questions, NFHS-5 household schedule) and Kerala practice. Observed option names and labels are never changed.
  docs/SURVEY_OPTIONS_RATIONALE.md gives the source of each. The owner confirms them with NIO.
- `evaluate()` is a small XPath-subset evaluator for the relevance and constraint strings (the same strings go into
  the ODK form); web/register.js carries the same evaluator.

Option labels that contain commas ("Yes, always") are fine here: multi-select answers are stored as lists and
only joined with ", " at export, exactly as Google Forms does.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

JOIN = ", "
SPECIFY = "If other, specify"
SPECIFY_ML = "മറ്റുള്ളവയെങ്കിൽ വ്യക്തമാക്കുക"
MULTI_EN, MULTI_ML = "Select all that apply.", "ബാധകമായതെല്ലാം തിരഞ്ഞെടുക്കുക."

# Obvious typos and spacing in NIO's wording, fixed in the English text people see (never in the schema headers).
_TYPOS = (("Pocedure", "Procedure"), ("high/ spring", "high/spring"))


def display(text: str) -> str:
    """English text shown to users: single spaces, obvious typos fixed."""
    t = " ".join((text or "").split())
    for bad, good in _TYPOS:
        t = t.replace(bad, good)
    return t


def clean(text) -> str:
    """Trim and collapse spaces in an answer (NIO's export has trailing blanks, e.g. 'Municipal supply ')."""
    return " ".join(str(text or "").split())


@dataclass(frozen=True)
class Opt:
    name: str
    label: str          # NIO's label, as exported
    ml: str
    show: str = ""      # English shown to users when NIO's label is ambiguous (export still writes `label`)

    @property
    def en(self) -> str:
        return display(self.show or self.label)


@dataclass(frozen=True)
class Q:
    field: str                       # stable key (ODK field name; key in WashSurvey.data)
    header: str                      # NIO export header, verbatim (extras: an English label of our own)
    kind: str                        # integer | select_one | select_multiple | text
    ml: str                          # Malayalam question text (machine-assisted)
    opts: tuple = ()
    rel: str = ""                    # ODK relevance (XPath), on top of the survey group's own gate
    label: str = ""                  # shown text when it should differ from the header ("If other, specify 2")
    exclusive: str = ""              # option that cannot be combined with others in a multi-select
    nil_zero: bool = False           # NIO writes "Nil" for 0 in this column
    fill: tuple | None = None        # (field, value, text): export `text` when `field` == `value` and this is blank
    blank_name: str = ""             # option that is exported as an empty cell (NIO's form has no such option)
    lo: int | None = None            # integer bounds
    hi: int | None = None
    required: bool = True
    lst: str = ""                    # choice list name; default n_<field>; 'yes_no' reuses the shared list
    hint: str = ""                   # English hint (interviewer guidance)
    hint_ml: str = ""
    max_ref: str = ""                # integer: cannot exceed this other integer answer
    nio: bool = True                 # an NIO export column (False: a MAGICS extra, stored but not exported)

    @property
    def shown(self) -> str:
        return display(self.label or self.header)

    @property
    def listname(self) -> str:
        return self.lst or f"n_{self.field}"

    def label_of(self, name: str) -> str:
        for o in self.opts:
            if o.name == name:
                return o.label
        return clean(name)

    def hints(self) -> tuple[str, str]:
        """(English, Malayalam) hint as shown, with the multi-select instruction first."""
        en, ml = self.hint, self.hint_ml
        if self.kind == "select_multiple":
            en, ml = " ".join(x for x in (MULTI_EN, en) if x), " ".join(x for x in (MULTI_ML, ml) if x)
        return en, ml

    def constraint(self) -> tuple[str, str, str]:
        """(XPath constraint, English message, Malayalam message); empty strings when there is none."""
        if self.kind == "integer" and self.lo is not None:
            con = f". >= {self.lo} and . <= {self.hi}"
            en, ml = f"Enter a number from {self.lo} to {self.hi}.", f"{self.lo} മുതൽ {self.hi} വരെയുള്ള സംഖ്യ നൽകുക."
            if self.max_ref:
                con += f" and . <= ${{{self.max_ref}}}"
                ref = BY_FIELD[self.max_ref]
                en = f"Cannot be more than the answer to: {ref.shown}"
                ml = f"ഇതിനേക്കാൾ കൂടാൻ പാടില്ല: {ref.ml}"
            return con, en, ml
        if self.kind == "select_multiple" and self.exclusive:
            lab = display(self.label_of(self.exclusive))
            return (f"not(selected(., '{self.exclusive}') and count-selected(.) > 1)",
                    f"'{lab}' cannot be combined with other answers.",
                    "ഈ ഉത്തരം മറ്റ് ഉത്തരങ്ങളോടൊപ്പം തിരഞ്ഞെടുക്കാൻ പാടില്ല.")
        return "", "", ""


def _o(*rows):
    return tuple(Opt(*r) for r in rows)


YES_NO = _o(("yes", "Yes", "അതെ"), ("no", "No", "ഇല്ല"))
DK = ("dk", "Don't know", "അറിയില്ല")
OTHER = ("other", "Other", "മറ്റുള്ളവ")
SEPTIC = "${has_toilet}='yes' and ${septic_type}!='none' and ${septic_type}!='sewer'"     # a tank or pit exists
WELL = "selected(${drinking_source}, 'open_well') or selected(${drinking_source}, 'public_well')"
FLOOD = (("never", "Never", "ഒരിക്കലും ഇല്ല"), ("monsoon", "Only during monsoon", "മഴക്കാലത്ത് മാത്രം"),
         ("heavy", "Only during heavy flooding", "കനത്ത വെള്ളപ്പൊക്കത്തിൽ മാത്രം"))
FLOOD_TAIL = ("often", "Yes, often", "അതെ, പതിവായി")

QUESTIONS: tuple = (
    Q("adults_home", "Adults at home (no.)", "integer", "വീട്ടിലുള്ള മുതിർന്നവർ (എണ്ണം)", lo=1, hi=60,
      hint="People 18 years and older who usually live and eat here.",
      hint_ml="ഇവിടെ സ്ഥിരമായി താമസിച്ച് ഭക്ഷണം കഴിക്കുന്ന 18 വയസ്സും അതിനു മുകളിലുമുള്ളവർ."),
    Q("children_home", "Children at home (no.)", "integer", "വീട്ടിലുള്ള കുട്ടികൾ (എണ്ണം)", lo=0, hi=40,
      nil_zero=True, hint="Under 18 years. Enter 0 if none.", hint_ml="18 വയസ്സിൽ താഴെ. ഇല്ലെങ്കിൽ 0."),
    Q("children_u10", "Children <10 yrs (no.)", "integer", "10 വയസ്സിൽ താഴെയുള്ള കുട്ടികൾ (എണ്ണം)", lo=0, hi=40,
      nil_zero=True, max_ref="children_home"),
    Q("grandparents", "Have any grandparents ?", "select_one", "മുത്തശ്ശീമുത്തച്ഛന്മാർ ഉണ്ടോ?", YES_NO, lst="yes_no"),
    Q("safe_water_access", "Accessibility to safe drinking water", "select_one",
      "സുരക്ഷിതമായ കുടിവെള്ളം ലഭ്യമാണോ?", YES_NO, lst="yes_no"),
    Q("drinking_source", "Source of drinking water", "select_multiple", "കുടിവെള്ളത്തിന്റെ ഉറവിടം",
      _o(("municipal", "Municipal supply", "മുൻസിപ്പൽ പൈപ്പ് ലൈൻ",
          "Municipal supply (KWA / panchayat / JJM pipe to the house or yard)"),
         ("bottled", "Bottled water", "കുപ്പിവെള്ളം", "Bottled or can water (20 litre can)"),
         ("open_well", "Open well", "തുറന്ന കിണർ"), ("borewell", "Borewell", "കുഴൽ കിണർ"),
         ("public_well", "Public well", "പൊതു കിണർ"), ("tanker", "Tanker supply", "ടാങ്കർ സപ്ലൈ"),
         ("public_tap", "Public tap / standpipe", "പൊതു ടാപ്പ്"),
         ("rainwater", "Rainwater (harvested)", "മഴവെള്ള സംഭരണി"),
         ("community_ro", "Community RO plant / water ATM", "സാമൂഹിക RO പ്ലാന്റ് / വാട്ടർ ATM"),
         ("surface", "River, pond, canal or backwater", "പുഴ / കുളം / കനാൽ / കായൽ"), OTHER),
      hint="Sources used for drinking in the past month.", hint_ml="കഴിഞ്ഞ ഒരു മാസം കുടിക്കാൻ ഉപയോഗിച്ച ഉറവിടങ്ങൾ."),
    Q("other_water_source", "Source of water (other household activities)", "select_multiple",
      "മറ്റ് വീട്ടാവശ്യങ്ങൾക്കുള്ള വെള്ളത്തിന്റെ ഉറവിടം",
      _o(("municipal", "Municipal pipeline", "മുൻസിപ്പൽ പൈപ്പ് ലൈൻ"), ("open_well", "Open well", "തുറന്ന കിണർ"),
         ("borewell", "Borewell", "കുഴൽ കിണർ"), ("public_well", "Public well", "പൊതു കിണർ"),
         ("tanker", "Tanker supply", "ടാങ്കർ സപ്ലൈ"), ("backwater", "Backwater", "കായൽ ജലം"),
         ("pond", "Pond in the compound", "പുരയിടത്തിലുള്ള കുളം"),
         ("public_tap", "Public tap / standpipe", "പൊതു ടാപ്പ്"),
         ("rainwater", "Rainwater (harvested)", "മഴവെള്ള സംഭരണി"), OTHER),
      hint="Cooking, washing, bathing.", hint_ml="പാചകം, അലക്ക്, കുളി."),
    Q("water_sufficient", "Is water available in sufficient quantity from main source ?", "select_one",
      "പ്രധാന സ്രോതസ്സിൽ നിന്ന് വേണ്ടത്ര വെള്ളം ലഭിക്കുന്നുണ്ടോ?",
      _o(("always", "Yes, always", "അതെ, എപ്പോഴും"), ("daily", "At least once a day", "ദിവസത്തിൽ ഒരിക്കലെങ്കിലും"),
         ("some_days", "Only on some days", "ചില ദിവസങ്ങളിൽ മാത്രം"), ("no", "No", "ഇല്ല"))),
    Q("supply_hours", "How many hours/day is water supplied (avg.) ?", "select_one",
      "ദിവസം ശരാശരി എത്ര മണിക്കൂർ വെള്ളം ലഭിക്കും?",
      _o(("lt6", "<6 hrs/day", "ദിവസം 6 മണിക്കൂറിൽ താഴെ"), ("h6_12", "6-12 hrs/day", "ദിവസം 6-12 മണിക്കൂർ"),
         ("h12_18", "12-18 hrs/day", "ദിവസം 12-18 മണിക്കൂർ"), ("h18_24", "18-24 hrs/day", "ദിവസം 18-24 മണിക്കൂർ"),
         ("dk", "Don't know", "അറിയില്ല"), ("na", "No piped supply", "പൈപ്പ് വെള്ളം ഇല്ല")),
      hint="Piped (KWA) supply.", hint_ml="പൈപ്പ് (KWA) വെള്ളം."),
    Q("water_storage", "Storing of water", "select_multiple", "വെള്ളം സൂക്ഷിക്കുന്ന രീതി",
      _o(("overhead", "Overhead tank", "മേൽക്കൂരയിലെ ടാങ്ക്"), ("sump", "Sump in the ground", "ഭൂമിക്കടിയിലെ സംപ്"),
         ("containers", "Pots, buckets or cans", "കലം / ബക്കറ്റ് / കാൻ"), OTHER,
         ("no_storage", "No storage", "സൂക്ഷിക്കാറില്ല")), exclusive="no_storage"),
    Q("tank_cleaning", "Do you chlorinate or  clean your storage tanks/wells ?", "select_one",
      "സംഭരണ ടാങ്കുകളോ കിണറോ ക്ലോറിനേറ്റ് ചെയ്യുകയോ വൃത്തിയാക്കുകയോ ചെയ്യാറുണ്ടോ?",
      _o(("quarterly", "Quarterly", "മൂന്നു മാസത്തിലൊരിക്കൽ"), ("half_yearly", "Half-yearly", "ആറു മാസത്തിലൊരിക്കൽ"),
         ("annually", "Annually", "വർഷത്തിലൊരിക്കൽ"), ("necessary", "Whenever necessary", "ആവശ്യമുള്ളപ്പോൾ"),
         ("never", "Never", "ഒരിക്കലും ഇല്ല")),
      rel="not(selected(${water_storage}, 'no_storage')) or selected(${drinking_source}, 'open_well') or "
          "selected(${other_water_source}, 'open_well')",
      hint="Bleaching powder in the well counts as chlorinating.",
      hint_ml="കിണറ്റിൽ ബ്ലീച്ചിംഗ് പൗഡർ ഇടുന്നതും ക്ലോറിനേഷൻ ആണ്."),
    Q("test_frequency", "Frequency of water quality test", "select_one",
      "വെള്ളത്തിന്റെ ഗുണനിലവാരം എത്ര തവണ പരിശോധിക്കാറുണ്ട്?",
      _o(("never_tested", "Never tested", "ഒരിക്കലും പരിശോധിച്ചിട്ടില്ല"), ("rarely", "Rarely", "അപൂർവ്വമായി"),
         ("half_yearly", "Half-yearly", "ആറു മാസത്തിലൊരിക്കൽ"), ("annually", "Annually", "വർഷത്തിലൊരിക്കൽ"),
         ("necessary", "Whenever necessary", "ആവശ്യമുള്ളപ്പോൾ"))),
    Q("test_type", "Type of test done", "select_multiple", "ചെയ്ത പരിശോധനയുടെ തരം",
      _o(("turbidity", "Turbidity", "കലക്കൽ (ടർബിഡിറ്റി)"), ("bacteriological", "Bacteriological", "ബാക്ടീരിയ പരിശോധന"),
         ("chemical", "Chemical", "രാസ പരിശോധന"), DK), exclusive="dk",
      rel="${test_frequency}!='never_tested'", fill=("test_frequency", "never_tested", "Never tested")),
    Q("drinking_treatment", "Pocedure before drinking water", "select_multiple",
      "കുടിക്കുന്നതിനു മുൻപ് വെള്ളം ശുദ്ധീകരിക്കാൻ ഉപയോഗിക്കുന്ന മാർഗ്ഗങ്ങൾ",
      _o(("boiling", "Boiling", "വെള്ളം തിളപ്പിക്കുക"),
         ("filtering", "Filtering", "വെള്ളം അരിക്കുക", "Filtering (candle, ceramic or sand filter)"),
         ("ro_uv", "Electric purifier (RO / UV)", "ഇലക്ട്രിക് പ്യൂരിഫയർ (RO / UV)"),
         ("chlorine", "Chlorine tablet or bleach", "ക്ലോറിൻ ഗുളിക / ബ്ലീച്ച്"),
         ("alum", "Alum", "പടിക്കാരം (ആലം)"), ("cloth", "Strain through cloth", "തുണിയിൽ അരിക്കുക"),
         ("settle", "Let it stand and settle", "ഊറാൻ വയ്ക്കുക"), OTHER,
         ("none", "None", "ഒന്നുമില്ല")), exclusive="none",
      hint="Ask: what do you usually do to the water to make it safer to drink? Water boiled with cumin (jeerakam), "
           "patimukham or other herbs is Boiling only if it is brought to a rolling boil.",
      hint_ml="ചോദിക്കുക: കുടിവെള്ളം സുരക്ഷിതമാക്കാൻ സാധാരണ എന്ത് ചെയ്യുന്നു? ജീരകം, പതിമുഖം എന്നിവ ഇട്ട വെള്ളം "
              "നന്നായി തിളച്ചാൽ മാത്രം 'തിളപ്പിക്കുക'."),
    Q("water_acceptable", "Is the water supplied usually acceptable ?", "select_one",
      "വിതരണം ചെയ്യുന്ന വെള്ളം സാധാരണയായി സ്വീകാര്യമാണോ?",
      _o(("yes", "Yes, acceptable", "അതെ, സ്വീകാര്യമാണ്"), ("colour", "No, unacceptable colour", "അല്ല, നിറം സ്വീകാര്യമല്ല"),
         ("taste", "No, unacceptable taste", "അല്ല, രുചി സ്വീകാര്യമല്ല"),
         ("smell", "No, unacceptable smell", "അല്ല, മണം സ്വീകാര്യമല്ല"), ("other", "Other", "മറ്റുള്ളവ")),
      hint="Salty taste (salinity) = taste. Reddish or yellow water, or stains (iron) = colour. Rotten-egg smell = "
           "smell. If more than one, choose the main problem and write the others below.",
      hint_ml="ഉപ്പുരസം = രുചി. ചുവപ്പ്/മഞ്ഞ നിറം, കറ (ഇരുമ്പ്) = നിറം. ചീമുട്ട മണം = മണം. ഒന്നിലധികമെങ്കിൽ പ്രധാനത് "
              "തിരഞ്ഞെടുത്ത് ബാക്കി താഴെ എഴുതുക."),
    Q("water_problem_other", "If other, specify", "text", SPECIFY_ML,
      rel="${water_acceptable}!='yes'", required=False),
    Q("problem_frequency", "How often do you encounter such problems in the water ?", "select_one",
      "വെള്ളത്തിൽ ഇത്തരം പ്രശ്നങ്ങൾ എത്ര തവണ ഉണ്ടാകാറുണ്ട്?",
      _o(("never", "Never", "ഒരിക്കലും ഇല്ല"), ("rarely", "Rarely", "അപൂർവ്വമായി"),
         ("seasons", "During some seasons", "ചില കാലങ്ങളിൽ"), ("frequently", "Frequently", "പതിവായി"))),
    Q("open_defecation", "Do you practice open defecation ?", "select_one",
      "നിങ്ങളുടെ വീട്ടിൽ ആരെങ്കിലും തുറന്ന സ്ഥലത്ത് മലമൂത്ര വിസർജനം നടത്താറുണ്ടോ?",
      _o(("no", "No", "ഇല്ല"), ("children", "Yes, children <10 years", "ഉണ്ട്, 10 വയസ്സിൽ താഴെയുള്ള കുട്ടികൾ"),
         ("fisherman", "Yes, fisherman of family", "ഉണ്ട്, കുടുംബത്തിലെ മത്സ്യത്തൊഴിലാളി"),
         ("old", "Yes, old people >70 years", "ഉണ്ട്, 70 വയസ്സിനു മുകളിലുള്ള പ്രായമായവർ"),
         ("all", "Yes, all ages", "ഉണ്ട്, എല്ലാ പ്രായത്തിലുമുള്ളവർ")),
      hint="Includes the beach, backwater banks and canals. If more than one group, choose Yes, all ages.",
      hint_ml="കടപ്പുറം, കായൽക്കര, കനാൽ എന്നിവ ഉൾപ്പെടെ. ഒന്നിലധികം വിഭാഗമെങ്കിൽ 'എല്ലാ പ്രായത്തിലുമുള്ളവർ'."),
    Q("od_distance", "If yes, how far from any water source ?", "select_one",
      "ഉണ്ടെങ്കിൽ ജലസ്രോതസ്സിൽ നിന്ന് എത്ര ദൂരെയാണ്?",
      _o(("close", "Close to the well/lake/river/sea", "കിണർ / കായൽ / പുഴ / കടലിനു അടുത്ത്"),
         ("far", "Far from the well/lake/river/sea", "കിണർ / കായൽ / പുഴ / കടലിൽ നിന്നും ദൂരെ")),
      rel="${open_defecation}!='no'"),
    Q("od_frequency", "Frequency of open defecation ?", "select_one",
      "തുറന്ന സ്ഥലത്തെ മലമൂത്ര വിസർജനത്തിന്റെ ആവർത്തി?",
      _o(("regularly", "Regularly", "പതിവായി"), ("flooded", "Only when toilets are flooded",
                                                   "ശൗചാലയത്തിൽ വെള്ളം കയറിയാൽ മാത്രം"),
         ("never", "Never", "ഒരിക്കലും ഇല്ല")),
      rel="${open_defecation}!='no'", fill=("open_defecation", "no", "Never")),
    Q("has_toilet", "Have toilets at your home ?", "select_one", "വീട്ടിൽ ശൗചാലയം ഉണ്ടോ?", YES_NO, lst="yes_no"),
    Q("toilet_count", "Toilets at home (no.)", "integer", "വീട്ടിലെ ശൗചാലയങ്ങളുടെ എണ്ണം",
      rel="${has_toilet}='yes'", lo=1, hi=30),
    Q("toilet_location", "Where are the toilets situated ?", "select_multiple", "ശൗചാലയങ്ങൾ എവിടെയാണ്?",
      _o(("bedroom", "Attached to the bedroom", "കിടപ്പുമുറിയോട് ചേർന്ന്"),
         ("outside", "Outside the house in the compound", "വീടിനു പുറത്ത് പുരയിടത്തിൽ"),
         ("independent", "Independent", "പ്രത്യേകമായി (സ്വതന്ത്രം)")), rel="${has_toilet}='yes'"),
    Q("toilet_cleaning", "Frequency of toilet cleaning", "select_one", "ശൗചാലയം വൃത്തിയാക്കുന്നതിന്റെ ആവർത്തി",
      _o(("daily", "Daily", "ദിവസവും"), ("weekly", "Once in a week", "ആഴ്ചയിൽ ഒരിക്കൽ"),
         ("twice_week", "Twice in a week", "ആഴ്ചയിൽ രണ്ടു തവണ"), ("twice_month", "Twice in a month", "മാസത്തിൽ രണ്ടു തവണ"),
         ("monthly", "Once in a month", "മാസത്തിൽ ഒരിക്കൽ"), ("rarely", "Rarely", "അപൂർവ്വമായി")),
      rel="${has_toilet}='yes'"),
    Q("toilet_disinfectant", "Usage of disinfectant in toilet ?", "select_one",
      "ശൗചാലയത്തിൽ അണുനാശിനി ഉപയോഗിക്കാറുണ്ടോ?", YES_NO, rel="${has_toilet}='yes'", lst="yes_no"),
    Q("child_stools", "Dispose of child stools ?", "select_one", "കുട്ടികളുടെ മലം എങ്ങനെ സംസ്കരിക്കുന്നു?",
      _o(("toilet", "Child uses toilet", "കുട്ടി ശൗചാലയം ഉപയോഗിക്കുന്നു"),
         ("diaper", "Cleaned diaper to garbage", "ഡയപ്പർ വൃത്തിയാക്കി മാലിന്യത്തിൽ ഇടുന്നു"),
         ("rinsed_toilet", "Put or rinsed into the toilet", "ശൗചാലയത്തിൽ ഇട്ടു / കഴുകിക്കളഞ്ഞു"),
         ("drain", "Put or rinsed into a drain or ditch", "ഓടയിലോ കുഴിയിലോ ഇട്ടു / കഴുകിക്കളഞ്ഞു"),
         ("buried", "Buried", "കുഴിച്ചിട്ടു"), ("open", "Left in the open", "തുറസ്സായ സ്ഥലത്ത് ഉപേക്ഷിച്ചു"),
         ("others", "Others", "മറ്റുള്ളവ")), rel="${children_u10} > 0",
      hint="The last time the youngest child passed stools.",
      hint_ml="ഏറ്റവും ഇളയ കുട്ടി അവസാനം മലവിസർജനം നടത്തിയപ്പോൾ."),
    Q("child_stools_other", "If other, specify 2", "text", SPECIFY_ML,
      rel="${child_stools}='others'", label=SPECIFY),
    Q("septic_type", "Type of septic tank", "select_one", "സെപ്റ്റിക് ടാങ്കിന്റെ തരം",
      _o(("three", "3 compartment", "3 അറകളുള്ളത്"),
         ("single", "Single pit", "ഒറ്റ കുഴി", "Single pit or single-chamber tank"),
         ("none", "No septic tank", "സെപ്റ്റിക് ടാങ്ക് ഇല്ല",
          "No tank or pit (flushes to a drain, canal or open ground)"),
         ("twin_pit", "Twin pits / leach pits", "ഇരട്ട കുഴി / ലീച്ച് പിറ്റ്"),
         ("sewer", "Connected to a sewer", "സീവറിലേക്ക് ബന്ധിപ്പിച്ചത്"), DK),
      rel="${has_toilet}='yes'", hint="Ask where the toilet flushes to.",
      hint_ml="ശൗചാലയത്തിലെ വെള്ളം എങ്ങോട്ടാണ് പോകുന്നതെന്ന് ചോദിക്കുക."),
    Q("septic_make", "Make of septic tank", "select_one", "സെപ്റ്റിക് ടാങ്ക് നിർമ്മിച്ച രീതി",
      _o(("ready", "Ready-made (ferrocement)", "റെഡിമെയ്ഡ് (ഫെറോസിമന്റ്)"),
         ("indigenous", "Indigenous", "നാടൻ രീതിയിൽ നിർമ്മിച്ചത്", "Indigenous (built on site: rings, bricks)"),
         DK), rel=SEPTIC),
    Q("septic_distance", "Distance between septic tank & water source", "select_one",
      "സെപ്റ്റിക് ടാങ്കും ജലസ്രോതസ്സും തമ്മിലുള്ള ദൂരം",
      _o(("lt5", "<5m", "5 മീറ്ററിൽ താഴെ", "Less than 5 m"), ("gt5", ">5m", "5 മുതൽ 10 മീറ്റർ വരെ", "5 to 10 m"),
         ("gt10", ">10m", "10 മീറ്ററിൽ കൂടുതൽ", "More than 10 m"), DK),
      rel=SEPTIC, hint="To the nearest well or borewell (yours or a neighbour's). Kerala building rules ask for at "
                       "least 7.5 m.",
      hint_ml="ഏറ്റവും അടുത്തുള്ള കിണറിലേക്കോ കുഴൽക്കിണറിലേക്കോ (സ്വന്തമോ അയൽവീട്ടിലേതോ). കെട്ടിട നിയമപ്രകാരം "
              "കുറഞ്ഞത് 7.5 മീറ്റർ വേണം."),
    Q("house_flooded", "Does your house/compound get flooded ?", "select_one",
      "നിങ്ങളുടെ വീട്ടിലോ പറമ്പിലോ വെള്ളം കയറാറുണ്ടോ?",
      _o(*FLOOD, ("tides", "Regularly during high/ spring tides", "ഉയർന്ന വേലിയേറ്റ സമയങ്ങളിൽ പതിവായി"), FLOOD_TAIL)),
    Q("septic_flooded", "Does your septic tank get flooded ?", "select_one",
      "നിങ്ങളുടെ സെപ്റ്റിക് ടാങ്കിൽ വെള്ളം കയറാറുണ്ടോ?",
      _o(*FLOOD, ("tides", "Regularly during high/spring tides", "ഉയർന്ന വേലിയേറ്റ സമയങ്ങളിൽ പതിവായി"), FLOOD_TAIL),
      rel=SEPTIC),
    Q("septic_emptying", "Frequency of emptying your septic tank", "select_one",
      "സെപ്റ്റിക് ടാങ്ക് കാലിയാക്കുന്നതിന്റെ ആവർത്തി",
      _o(("annually", "Annually", "വർഷത്തിലൊരിക്കൽ"), ("every_2_3", "Every 2-3 years", "2-3 വർഷത്തിലൊരിക്കൽ"),
         ("rarely", "Rarely", "അപൂർവ്വമായി"), ("never", "Never", "ഒരിക്കലും ഇല്ല"), DK), rel=SEPTIC),
    Q("garbage", "Disposal of household garbage", "select_one", "വീട്ടിലെ മാലിന്യ സംസ്കരണം",
      _o(("yard", "Within household yard", "വീട്ടുപറമ്പിൽ തന്നെ"),
         ("designated", "Disposed in designated waste disposal area", "നിശ്ചിത മാലിന്യ നിക്ഷേപ കേന്ദ്രത്തിൽ"),
         ("elsewhere", "Disposed elsewhere", "മറ്റെവിടെയെങ്കിലും")),
      hint="Kitchen (biodegradable) waste. Composting, a bio-bin or burying in the yard = Within household yard.",
      hint_ml="അടുക്കള (ജൈവ) മാലിന്യം. കമ്പോസ്റ്റ്, ബയോ-ബിൻ, പറമ്പിൽ കുഴിച്ചിടൽ = വീട്ടുപറമ്പിൽ തന്നെ."),
    Q("nonbio_waste", "Disposal of non-biodegradable wastes", "select_one", "ജീർണിക്കാത്ത മാലിന്യങ്ങളുടെ സംസ്കരണം",
      _o(("service", "Collected by service provider", "സേവനദാതാവ് ശേഖരിക്കുന്നു (ഹരിത കർമ്മ സേന)",
          "Collected by service provider (Haritha Karma Sena)"), ("burnt", "Burnt", "കത്തിക്കുന്നു"),
         ("designated", "Disposed in designated waste disposal area", "നിശ്ചിത മാലിന്യ നിക്ഷേപ കേന്ദ്രത്തിൽ"),
         ("elsewhere", "Disposed elsewhere", "മറ്റെവിടെയെങ്കിലും"))),
    Q("grey_water", "Dispose of the water (used for cooking, laundry, and bathing)", "select_multiple",
      "പാചകം, അലക്ക്, കുളി എന്നിവയ്ക്ക് ഉപയോഗിച്ച വെള്ളം എങ്ങനെ ഒഴിവാക്കുന്നു?",
      _o(("open", "Disposed directly to open ground or water body",
          "തുറസ്സായ സ്ഥലത്തോ ജലാശയത്തിലോ നേരിട്ട് ഒഴുക്കുന്നു"),
         ("sewer", "Sink/drain connected to sewer", "സിങ്ക്/ഓട സീവറിലേക്ക് ബന്ധിപ്പിച്ചിരിക്കുന്നു"),
         ("open_drain", "Sink/drain connected to open drain or open ground",
          "സിങ്ക്/ഓട തുറന്ന ഓടയിലേക്കോ തുറസ്സായ സ്ഥലത്തേക്കോ ബന്ധിപ്പിച്ചിരിക്കുന്നു"),
         ("soak_pit", "Soak pit in the compound", "പറമ്പിലെ സോക്ക് പിറ്റ്"), OTHER)),
    Q("handwash_soap", "Do you wash hands with soap after going to toilet ?", "select_one",
      "ശൗചാലയത്തിൽ പോയ ശേഷം സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകാറുണ്ടോ?", YES_NO, lst="yes_no"),
    Q("stagnant_water", "Is there stagnant water in the compound/farm near to house ?", "select_one",
      "വീടിനടുത്തുള്ള പറമ്പിലോ കൃഷിയിടത്തിലോ വെള്ളം കെട്ടിക്കിടക്കുന്നുണ്ടോ?",
      _o(("yes", "Yes", "ഉണ്ട്"), ("no", "No", "ഇല്ല"), ("flooding", "Only during flooding", "വെള്ളപ്പൊക്ക സമയത്ത് മാത്രം"))),
    Q("mosquito_control", "Do you follow any method to prevent mosquito growth ?", "select_multiple",
      "കൊതുക് പെരുകുന്നത് തടയാൻ ഏതെങ്കിലും മാർഗ്ഗം സ്വീകരിക്കാറുണ്ടോ?",
      _o(("smoking", "Smoking", "പുകയ്ക്കൽ"), ("natural", "Natural insecticides", "പ്രകൃതിദത്ത കീടനാശിനികൾ"),
         ("screens", "Use window and door screens", "ജനലിലും വാതിലിലും വല ഉപയോഗിക്കുന്നു"),
         ("nets", "Mosquito nets", "കൊതുകുവല"),
         ("repellent", "Coils, vaporiser or repellent cream", "കോയിൽ / വേപ്പറൈസർ / ക്രീം"),
         ("dry_day", "Remove standing water (dry day)", "കെട്ടിക്കിടക്കുന്ന വെള്ളം നീക്കുന്നു (ഡ്രൈ ഡേ)"),
         ("other", "Other", "മറ്റുള്ളവ"), ("no", "No", "ഇല്ല")), exclusive="no"),
    Q("mosquito_other", "If other, specify 3", "text", SPECIFY_ML,
      rel="selected(${mosquito_control}, 'other')", label=SPECIFY),
    Q("disease_incidence", "Incidence of Cholera/ADD/Water borne diseases with following symptoms "
      "(Vomiting,Diarrhea,fever)", "select_one",
      "കോളറ / വയറിളക്ക രോഗങ്ങൾ / ജലജന്യ രോഗങ്ങൾ (ഛർദ്ദി, വയറിളക്കം, പനി) എത്ര തവണ ഉണ്ടാകുന്നു?",
      _o(("never", "Never", "ഒരിക്കലും ഇല്ല"), ("rarely", "Rarely", "അപൂർവ്വമായി"), ("yearly", "Yearly", "വർഷത്തിൽ ഒരിക്കൽ"),
         ("monthly", "Monthly", "മാസത്തിൽ ഒരിക്കൽ")), blank_name="never",
      hint="In the household, over the past year.", hint_ml="വീട്ടിൽ, കഴിഞ്ഞ ഒരു വർഷത്തിൽ."),
    Q("disease_treatment", "Did you treat for the disease yourself or by consulting a doctor ?", "select_one",
      "രോഗത്തിന് സ്വയം ചികിത്സിച്ചോ ഡോക്ടറെ കണ്ടോ?",
      _o(("doctor", "Consulting a doctor", "ഡോക്ടറെ കണ്ടു"), ("home", "Home remedies", "വീട്ടുവൈദ്യം"),
         ("pharmacy", "Medicine from a pharmacy (no doctor)", "ഫാർമസിയിൽ നിന്ന് മരുന്ന് (ഡോക്ടറെ കാണാതെ)")),
      rel="${disease_incidence}!='never'"),
    Q("disease_age_groups", "Age group highly affected", "select_multiple", "ഏറ്റവും കൂടുതൽ ബാധിച്ച പ്രായക്കാർ",
      _o(("children", "Children (<10 years)", "കുട്ടികൾ (<10 വയസ്സ്)"),
         ("teen", "Children (10-18 years)", "കുട്ടികൾ (10-18 വയസ്സ്)"),
         ("adult_m", "Adult males (19-60 years)", "പുരുഷന്മാർ (19-60 വയസ്സ്)"),
         ("adult_f", "Adult females (19-60 years)", "സ്ത്രീകൾ (19-60 വയസ്സ്)"),
         ("old", "Old people (>60 years)", "പ്രായമായവർ (>60 വയസ്സ്)")), rel="${disease_incidence}!='never'"),
    Q("days_lost", "Working days lost in a year", "select_one", "ഒരു വർഷം നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ",
      _o(("lt5", "<5 days", "5 ദിവസത്തിൽ താഴെ", "1-4 days"), ("d5_10", "5-10 days", "5-9 ദിവസം", "5-9 days"),
         ("d10_30", "10-30 days", "10-30 ദിവസം"), ("gt30", ">30 days", "30 ദിവസത്തിൽ കൂടുതൽ", "More than 30 days"),
         ("none", "No days lost", "ദിവസങ്ങൾ നഷ്ടപ്പെട്ടില്ല")),
      rel="${disease_incidence}!='never'"),
)

# MAGICS follow-ups asked right after an NIO question; stored with the survey, never NIO export columns.
EXTRAS = {
    "drinking_source": (
        Q("drinking_source_other", "Other drinking-water source: which?", "text", "മറ്റ് കുടിവെള്ള ഉറവിടം: ഏത്?",
          rel="selected(${drinking_source}, 'other')", nio=False),
        Q("well_protected", "Is the well protected (wall raised around the top, lined inside, and covered)?",
          "select_one", "കിണർ സംരക്ഷിതമാണോ (മുകളിൽ ഉയർത്തിയ ചുറ്റുമതിൽ, ഉള്ളിൽ കെട്ട്, മൂടി / വല)?",
          _o(("yes", "Yes: raised wall, lining and cover", "അതെ: ചുറ്റുമതിൽ, കെട്ട്, മൂടി എല്ലാം ഉണ്ട്"),
             ("partly", "Partly (one or two of these missing)", "ഭാഗികം (ഒന്നോ രണ്ടോ ഇല്ല)"),
             ("no", "No", "ഇല്ല"), DK),
          rel=WELL, nio=False, hint="Look at the well if you can (JMP: protected dug well).",
          hint_ml="കഴിയുമെങ്കിൽ കിണർ നോക്കി ഉറപ്പാക്കുക."),
    ),
    "has_toilet": (
        Q("toilet_shared", "Is the toilet shared with other households?", "select_one",
          "ശൗചാലയം മറ്റ് വീട്ടുകാരുമായി പങ്കിടുന്നുണ്ടോ?", YES_NO, rel="${has_toilet}='yes'", lst="yes_no",
          nio=False),
    ),
    "handwash_soap": (
        Q("handwash_obs", "Ask to see where household members usually wash their hands. What is there?",
          "select_one", "വീട്ടുകാർ സാധാരണ കൈ കഴുകുന്ന സ്ഥലം കാണിക്കാൻ ആവശ്യപ്പെടുക. അവിടെ എന്തുണ്ട്?",
          _o(("water_soap", "Water and soap", "വെള്ളവും സോപ്പും"), ("water_only", "Water, no soap", "വെള്ളം, സോപ്പ് ഇല്ല"),
             ("no_water", "No water", "വെള്ളം ഇല്ല"), ("no_place", "No handwashing place", "കൈ കഴുകാൻ സ്ഥലമില്ല"),
             ("not_seen", "Not allowed to see", "കാണാൻ അനുവദിച്ചില്ല")),
          nio=False, hint="Observed, not asked (JMP core hygiene question).",
          hint_ml="ചോദിക്കുകയല്ല, നോക്കി രേഖപ്പെടുത്തുക."),
    ),
}

FORM_QUESTIONS: tuple = tuple(x for q in QUESTIONS for x in (q, *EXTRAS.get(q.field, ())))
BY_FIELD = {q.field: q for q in FORM_QUESTIONS}

# Screens of the step-by-step web form (and ODK pages if wanted): key, English, Malayalam, first field.
SECTIONS = (
    ("household", "Household and water source", "വീടും ജല സ്രോതസ്സും", "adults_home"),
    ("storage", "Storage, quality and treatment", "സംഭരണം, ഗുണനിലവാരം, ശുദ്ധീകരണം", "water_storage"),
    ("sanitation", "Toilet and sanitation", "ശൗചാലയവും ശുചിത്വവും", "open_defecation"),
    ("hygiene", "Waste, hygiene and mosquitoes", "മാലിന്യം, ശുചിത്വം, കൊതുക്", "garbage"),
    ("illness", "Water-borne illness", "ജലജന്യ രോഗങ്ങൾ", "disease_incidence"),
)


def section_of(field: str) -> str:
    order = [q.field for q in FORM_QUESTIONS]
    i, out = order.index(field), SECTIONS[0][0]
    for key, _en, _ml, first in SECTIONS:
        if order.index(first) <= i:
            out = key
    return out


# Options NIO's export never showed (reconstructed from NIO's Malayalam question sheet or common sense), plus options
# MAGICS added from JMP 2018 / NFHS-5 / Kerala practice so every list is exhaustive. Confirm with NIO.
GUESSED = {
    "drinking_source": {"open_well", "borewell", "public_well", "tanker", "public_tap", "rainwater", "community_ro",
                        "surface", "other"},
    "other_water_source": {"open_well", "borewell", "public_well", "tanker", "backwater", "pond", "public_tap",
                           "rainwater", "other"},
    "water_sufficient": {"some_days", "no"},
    "supply_hours": {"h18_24", "na"},
    "water_storage": {"containers", "other"},
    "tank_cleaning": {"quarterly", "never"},
    "test_frequency": {"half_yearly"},
    "test_type": {"bacteriological", "chemical", "dk"},
    "drinking_treatment": {"ro_uv", "chlorine", "alum", "cloth", "settle", "other"},
    "water_acceptable": {"other"},
    "open_defecation": {"all"},
    "od_distance": {"far"},
    "toilet_cleaning": {"monthly", "rarely"},
    "child_stools": {"rinsed_toilet", "drain", "buried", "open"},
    "septic_type": {"none", "twin_pit", "sewer", "dk"},
    "septic_make": {"dk"},
    "septic_distance": {"lt5", "dk"},
    "septic_emptying": {"every_2_3", "dk"},
    "nonbio_waste": {"burnt", "designated", "elsewhere"},
    "grey_water": {"soak_pit", "other"},
    "mosquito_control": {"other", "nets", "repellent", "dry_day"},
    "disease_incidence": {"never"},
    "disease_treatment": {"pharmacy"},
    "disease_age_groups": {"teen"},
    "days_lost": {"gt30", "none"},
    # yes/no questions where NIO's export only ever showed "Yes"
    "has_toilet": {"no"}, "toilet_disinfectant": {"no"}, "handwash_soap": {"no"},
}
# Questions whose single/multiple choice type is a judgement (every observed answer was a single value)
TYPE_GUESSED = ("other_water_source", "test_type", "drinking_treatment", "mosquito_control")
# Relevance rules that are ours (NIO's Google Form shows every question to everyone)
REL_CHANGED = ("tank_cleaning", "child_stools", "septic_make", "septic_distance", "septic_flooded",
               "septic_emptying")


# ------------------------------------------------------------------ NIO's export columns, in order

AUTO = {"Timestamp": "timestamp", "Score": "score", "Sample ID": "sample_id", "Date": "date", "Latitude": "lat",
        "Longitude": "lon", "Microbiology samples": "microbiology"}
_ORDER = ["Timestamp", "Score", "Sample ID", "Date", "Latitude", "Longitude"] + [q.header for q in QUESTIONS] + \
         ["Microbiology samples"]
COLUMNS = [(h, AUTO.get(h) or "question") for h in _ORDER]
EXPORT_HEADERS = [h for h, _ in COLUMNS]
AUTO_HEADERS = [h for h, k in COLUMNS if k != "question"]
QUESTION_HEADERS = [q.header for q in QUESTIONS]


# ------------------------------------------------------------------ answers

def as_list(v) -> list:
    """A multi-select answer as a list of option names (ODK sends 'a b c'; stored data holds a list)."""
    if v is None or v == "":
        return []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if str(x)]
    return str(v).split()


def clean_answers(f: dict) -> dict:
    """Pick the survey answers (44 NIO questions and the MAGICS extras) out of one flattened ODK submission, typed and
    keyed by field name.
    Unknown option names are kept as sent (nothing is dropped silently)."""
    out = {}
    for q in FORM_QUESTIONS:
        v = f.get(q.field)
        if v is None or v == "" or v == []:
            continue
        if q.kind == "integer":
            try:
                out[q.field] = int(float(v))
            except (TypeError, ValueError):
                continue
        elif q.kind == "select_multiple":
            lst = as_list(v)
            if lst:
                out[q.field] = lst
        elif q.kind == "select_one":
            out[q.field] = str(v).strip()
        else:
            t = clean(v)[:500]
            if t:
                out[q.field] = t
    return out


def export_value(q: Q, data: dict):
    """The cell NIO's export would hold for this question."""
    v = data.get(q.field)
    if v in (None, "", []):
        if q.fill and data.get(q.fill[0]) == q.fill[1]:
            return q.fill[2]
        return None
    if q.kind == "integer":
        return "Nil" if (q.nil_zero and v == 0) else v
    if q.kind == "text":
        return v
    if q.kind == "select_one":
        return None if v == q.blank_name else q.label_of(v)
    names = as_list(v)
    order = {o.name: i for i, o in enumerate(q.opts)}
    names.sort(key=lambda n: order.get(n, 999))
    return JOIN.join(q.label_of(n) for n in names) or None


def export_values(data: dict) -> dict:
    """header -> cell for every question column."""
    return {q.header: export_value(q, data) for q in QUESTIONS}


_LEAD = re.compile(r"^[=+\-@\t\r]")


def safe_cell(v):
    """Neutralise spreadsheet formulas in typed text (free text could start with = + - @)."""
    return "'" + v if isinstance(v, str) and _LEAD.match(v) else v


# ------------------------------------------------------------------ relevance and constraints (XPath subset)
# The same strings go into the ODK form. Supported: ${field}, '.', 'text', numbers, ( ), = != < <= > >= + -, and, or,
# not(), selected(a, 'v'), count-selected(a), number(a), string-length(a), regex(a, 're'). web/register.js has the
# same evaluator; tests check both agree.

_TOK = re.compile(r"\s*(?:(\$\{[A-Za-z0-9_]+\})|('[^']*')|(\d+(?:\.\d+)?)|(!=|<=|>=|=|<|>|\+|-|\(|\)|,)|"
                  r"([A-Za-z_][A-Za-z0-9_-]*)|(\.))")


def _tokens(expr: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    expr = expr or ""
    while pos < len(expr):
        if expr[pos:].strip() == "":
            break
        m = _TOK.match(expr, pos)
        if not m or m.end() == pos:
            raise ValueError(f"cannot parse expression at {expr[pos:]!r}")
        pos = m.end()
        ref, s, num, op, name, dot = m.groups()
        if ref:
            out.append(("ref", ref[2:-1]))
        elif s is not None:
            out.append(("str", s[1:-1]))
        elif num:
            out.append(("num", num))
        elif op:
            out.append(("op", op))
        elif name:
            out.append(("op", name) if name in ("and", "or") else ("name", name))
        else:
            out.append(("dot", "."))
    return out


def _value(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (list, tuple)):
        return " ".join(str(x) for x in v)
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def _num(v) -> float:
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip()) if str(v).strip() != "" else math.nan
    except ValueError:
        return math.nan


def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return not (v == 0 or math.isnan(v))
    return v != ""


def evaluate(expr: str, data: dict, dot=None):
    """Evaluate a relevance/constraint expression on answers keyed by field name ('.' is `dot`)."""
    toks = _tokens(expr)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else ("end", "")

    def take(kind=None, val=None):
        t = peek()
        if (kind and t[0] != kind) or (val and t[1] != val):
            raise ValueError(f"expected {val or kind} in {expr!r}")
        pos[0] += 1
        return t

    def p_or():
        v = p_and()
        while peek() == ("op", "or"):
            take()
            r = p_and()
            v = _truthy(v) or _truthy(r)
        return v

    def p_and():
        v = p_cmp()
        while peek() == ("op", "and"):
            take()
            r = p_cmp()
            v = _truthy(v) and _truthy(r)
        return v

    def p_cmp():
        a = p_add()
        t = peek()
        if t[0] == "op" and t[1] in ("=", "!=", "<", "<=", ">", ">="):
            take()
            b = p_add()
            op = t[1]
            numeric = op not in ("=", "!=") or isinstance(a, (int, float)) and not isinstance(a, bool) or \
                isinstance(b, (int, float)) and not isinstance(b, bool)
            if numeric:
                x, y = _num(a), _num(b)
                if math.isnan(x) or math.isnan(y):
                    return op == "!="
                return {"=": x == y, "!=": x != y, "<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]
            x, y = _value(a) if not isinstance(a, bool) else a, _value(b) if not isinstance(b, bool) else b
            return (x == y) if op == "=" else (x != y)
        return a

    def p_add():
        v = p_prim()
        while peek() in (("op", "+"), ("op", "-")):
            op = take()[1]
            r = p_prim()
            v = _num(v) + _num(r) if op == "+" else _num(v) - _num(r)
        return v

    def p_prim():
        t = take()
        if t[0] == "ref":
            return _value(data.get(t[1]))
        if t[0] == "dot":
            return _value(dot)
        if t[0] == "str":
            return t[1]
        if t[0] == "num":
            return float(t[1])
        if t == ("op", "("):
            v = p_or()
            take("op", ")")
            return v
        if t[0] == "name":
            take("op", "(")
            args = []
            if peek() != ("op", ")"):
                args.append(p_or())
                while peek() == ("op", ","):
                    take()
                    args.append(p_or())
            take("op", ")")
            f = t[1]
            if f == "not":
                return not _truthy(args[0])
            if f == "selected":
                return _value(args[1]) in _value(args[0]).split()
            if f == "count-selected":
                return float(len(_value(args[0]).split()))
            if f == "number":
                return _num(args[0])
            if f == "string-length":
                return float(len(_value(args[0])))
            if f == "regex":
                return re.search(_value(args[1]), _value(args[0])) is not None
            raise ValueError(f"unsupported function {f}()")
        raise ValueError(f"unexpected {t[1]!r} in {expr!r}")

    v = p_or()
    if pos[0] != len(toks):
        raise ValueError(f"trailing text in {expr!r}")
    return v


def is_relevant(q: Q, data: dict) -> bool:
    return not q.rel or _truthy(evaluate(q.rel, data))


def validate_answers(raw: dict, required=None, context: dict | None = None) -> tuple[dict, dict]:
    """Answers from the web form -> (clean answers for the relevant questions only, {field: problem}).
    Irrelevant answers are dropped (as ODK does), unknown option names and out-of-range numbers are errors, and a
    required relevant question without an answer is an error.
    `required`: None = every required question; otherwise only those fields (an empty set for "save and exit" and
    continue visits, where unanswered questions simply stay pending). `context`: answers already stored for the
    household (a continue visit), used for relevance and constraints; only the new answers are returned."""
    data = clean_answers(raw or {})
    ctx = {**(context or {}), **data}
    errors = {}
    for q in FORM_QUESTIONS:              # in asking order, so later relevance sees the pruned earlier answers
        if not is_relevant(q, ctx):
            data.pop(q.field, None)
            ctx.pop(q.field, None)
            continue
        v = data.get(q.field)
        if v is None:
            if q.required and (required is None or q.field in required) and ctx.get(q.field) in (None, "", []):
                errors[q.field] = "required"
            continue
        names = {o.name for o in q.opts}
        if q.kind == "select_one" and v not in names:
            errors[q.field] = f"unknown option {v!r}"
        elif q.kind == "select_multiple":
            bad = [x for x in v if x not in names]
            if bad:
                errors[q.field] = f"unknown option {bad[0]!r}"
            elif len(set(v)) != len(v):
                data[q.field] = list(dict.fromkeys(v))
        ctx[q.field] = data[q.field]
        if q.kind in ("integer", "select_multiple") and q.field not in errors:
            con = q.constraint()[0]
            if con and not _truthy(evaluate(con, ctx, dot=data[q.field])):
                errors[q.field] = "constraint"
    return data, errors


# ------------------------------------------------------------------ WHO/UNICEF JMP service ladders
# Source classes (JMP 2017 definitions): improved = piped, boreholes/tubewells, protected dug wells and springs,
# rainwater, packaged or delivered water; unimproved = unprotected dug wells and springs; surface = rivers, ponds,
# canals, backwaters. A well needs `well_protected` to be placed. Main source: the add-on question if answered.

JMP_DRINKING = {"municipal": "improved", "bottled": "improved", "borewell": "improved", "tanker": "improved",
                "public_tap": "improved", "rainwater": "improved", "community_ro": "improved",
                "open_well": "well", "public_well": "well", "surface": "surface", "other": None}
JMP_SOURCE_KIND = {"piped": "improved", "open_well": "well", "borewell": "improved", "public_well": "well",
                   "public_tap": "improved", "tanker": "improved", "sump": None, "pond": "surface",
                   "backwater": "surface", "packaged": "improved", "rainwater": "improved", "other": None}
JMP_SANITATION_IMPROVED = {"three", "single", "twin_pit", "sewer", "dk"}       # flush to tank, pit or sewer


def jmp_ladder(nio: dict, main_source_kind: str | None = None) -> dict:
    """Place one household's answers on the JMP ladders, as far as a household survey can.
    water_source: improved | unimproved | surface | unknown (the 'basic' and 'safely managed' rungs also need
    collection time, availability and the lab result). sanitation: basic | limited | unimproved | open_defecation |
    unknown. hygiene: basic | limited | no_facility | unknown (from the observed handwashing place)."""
    def well(cls):
        if cls != "well":
            return cls
        return {"yes": "improved", "partly": "unimproved", "no": "unimproved"}.get(nio.get("well_protected"))

    water = well(JMP_SOURCE_KIND.get(main_source_kind or "")) if main_source_kind else None
    if water is None:
        classes = {well(JMP_DRINKING.get(x)) for x in as_list(nio.get("drinking_source"))}
        if classes and None not in classes:
            water = "surface" if "surface" in classes else "unimproved" if "unimproved" in classes else "improved"
    if nio.get("has_toilet") == "no":
        san = "open_defecation"
    elif nio.get("has_toilet") == "yes" and nio.get("septic_type"):
        if nio["septic_type"] in JMP_SANITATION_IMPROVED:
            san = {"yes": "limited", "no": "basic"}.get(nio.get("toilet_shared"), "basic_or_limited")
        else:
            san = "unimproved"
    else:
        san = "unknown"
    hyg = {"water_soap": "basic", "water_only": "limited", "no_water": "limited",
           "no_place": "no_facility"}.get(nio.get("handwash_obs"), "unknown")
    return {"water_source": water or "unknown", "sanitation": san, "hygiene": hyg}
