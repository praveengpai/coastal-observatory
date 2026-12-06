"""CSIR-NIO's household WASH survey (their Google Form): the single source of truth.

Used by BOTH the ODK form builder (forms/build_forms.py, form `obs_household_survey`) and the NIO-format
export (app/wash_survey.py), so a question, its options and its place in NIO's column order can never drift
apart. This module imports nothing from the rest of the app (the form builder loads it without a database).

How it is organised
- `COLUMNS`: NIO's export columns in their exact order (header text verbatim, "Ward name" replaced by "Sample ID").
  Seven columns are filled automatically (Timestamp, Score, Sample ID, Date, Latitude, Longitude, Microbiology
  samples); the other 44 are questions.
- `QUESTIONS`: those 44, in NIO's order: stable field name (what ODK stores), NIO header verbatim, type,
  options as (name, NIO label, Malayalam label), relevance, export rules.
- Labels shown to users go through `display()` (collapses spaces, fixes obvious typos); the export writes NIO's
  own label text for every option.
- `GUESSED`: options NIO's export never showed (the form only revealed answers somebody picked). They were
  reconstructed from NIO's Malayalam question sheet or common sense. The owner confirms them with NIO.

Option labels that contain commas ("Yes, always") are fine here: multi-select answers are stored as lists and
only joined with ", " at export, exactly as Google Forms does.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

JOIN = ", "
SPECIFY = "If other, specify"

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


@dataclass(frozen=True)
class Q:
    field: str                       # stable key (ODK field name; key in WashSurvey.data)
    header: str                      # NIO export header, verbatim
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


def _o(*rows):
    return tuple(Opt(*r) for r in rows)


YES_NO = _o(("yes", "Yes", "അതെ"), ("no", "No", "ഇല്ല"))
SEPTIC = "${has_toilet}='yes' and ${septic_type}!='none'"        # a septic tank exists
FLOOD = (("never", "Never", "ഒരിക്കലും ഇല്ല"), ("monsoon", "Only during monsoon", "മഴക്കാലത്ത് മാത്രം"),
         ("heavy", "Only during heavy flooding", "കനത്ത വെള്ളപ്പൊക്കത്തിൽ മാത്രം"))
FLOOD_TAIL = ("often", "Yes, often", "അതെ, പതിവായി")

QUESTIONS: tuple = (
    Q("adults_home", "Adults at home (no.)", "integer", "വീട്ടിലുള്ള മുതിർന്നവർ (എണ്ണം)", lo=1, hi=60),
    Q("children_home", "Children at home (no.)", "integer", "വീട്ടിലുള്ള കുട്ടികൾ (എണ്ണം)", lo=0, hi=40,
      nil_zero=True),
    Q("children_u10", "Children <10 yrs (no.)", "integer", "10 വയസ്സിൽ താഴെയുള്ള കുട്ടികൾ (എണ്ണം)", lo=0, hi=40,
      nil_zero=True),
    Q("grandparents", "Have any grandparents ?", "select_one", "മുത്തശ്ശീമുത്തച്ഛന്മാർ ഉണ്ടോ?", YES_NO, lst="yes_no"),
    Q("safe_water_access", "Accessibility to safe drinking water", "select_one",
      "സുരക്ഷിതമായ കുടിവെള്ളം ലഭ്യമാണോ?", YES_NO, lst="yes_no"),
    Q("drinking_source", "Source of drinking water", "select_multiple", "കുടിവെള്ളത്തിന്റെ ഉറവിടം",
      _o(("municipal", "Municipal supply", "മുൻസിപ്പൽ പൈപ്പ് ലൈൻ"), ("bottled", "Bottled water", "കുപ്പിവെള്ളം"),
         ("open_well", "Open well", "തുറന്ന കിണർ"), ("borewell", "Borewell", "കുഴൽ കിണർ"),
         ("public_well", "Public well", "പൊതു കിണർ"), ("tanker", "Tanker supply", "ടാങ്കർ സപ്ലൈ"))),
    Q("other_water_source", "Source of water (other household activities)", "select_multiple",
      "മറ്റ് വീട്ടാവശ്യങ്ങൾക്കുള്ള വെള്ളത്തിന്റെ ഉറവിടം",
      _o(("municipal", "Municipal pipeline", "മുൻസിപ്പൽ പൈപ്പ് ലൈൻ"), ("open_well", "Open well", "തുറന്ന കിണർ"),
         ("borewell", "Borewell", "കുഴൽ കിണർ"), ("public_well", "Public well", "പൊതു കിണർ"),
         ("tanker", "Tanker supply", "ടാങ്കർ സപ്ലൈ"), ("backwater", "Backwater", "കായൽ ജലം"),
         ("pond", "Pond in the compound", "പുരയിടത്തിലുള്ള കുളം"))),
    Q("water_sufficient", "Is water available in sufficient quantity from main source ?", "select_one",
      "പ്രധാന സ്രോതസ്സിൽ നിന്ന് വേണ്ടത്ര വെള്ളം ലഭിക്കുന്നുണ്ടോ?",
      _o(("always", "Yes, always", "അതെ, എപ്പോഴും"), ("daily", "At least once a day", "ദിവസത്തിൽ ഒരിക്കലെങ്കിലും"),
         ("some_days", "Only on some days", "ചില ദിവസങ്ങളിൽ മാത്രം"), ("no", "No", "ഇല്ല"))),
    Q("supply_hours", "How many hours/day is water supplied (avg.) ?", "select_one",
      "ദിവസം ശരാശരി എത്ര മണിക്കൂർ വെള്ളം ലഭിക്കും?",
      _o(("lt6", "<6 hrs/day", "ദിവസം 6 മണിക്കൂറിൽ താഴെ"), ("h6_12", "6-12 hrs/day", "ദിവസം 6-12 മണിക്കൂർ"),
         ("h12_18", "12-18 hrs/day", "ദിവസം 12-18 മണിക്കൂർ"), ("h18_24", "18-24 hrs/day", "ദിവസം 18-24 മണിക്കൂർ"),
         ("dk", "Don't know", "അറിയില്ല"))),
    Q("water_storage", "Storing of water", "select_multiple", "വെള്ളം സൂക്ഷിക്കുന്ന രീതി",
      _o(("overhead", "Overhead tank", "മേൽക്കൂരയിലെ ടാങ്ക്"), ("sump", "Sump in the ground", "ഭൂമിക്കടിയിലെ സംപ്"),
         ("no_storage", "No storage", "സൂക്ഷിക്കാറില്ല")), exclusive="no_storage"),
    Q("tank_cleaning", "Do you chlorinate or  clean your storage tanks/wells ?", "select_one",
      "സംഭരണ ടാങ്കുകളോ കിണറോ ക്ലോറിനേറ്റ് ചെയ്യുകയോ വൃത്തിയാക്കുകയോ ചെയ്യാറുണ്ടോ?",
      _o(("quarterly", "Quarterly", "മൂന്നു മാസത്തിലൊരിക്കൽ"), ("half_yearly", "Half-yearly", "ആറു മാസത്തിലൊരിക്കൽ"),
         ("annually", "Annually", "വർഷത്തിലൊരിക്കൽ"), ("necessary", "Whenever necessary", "ആവശ്യമുള്ളപ്പോൾ"),
         ("never", "Never", "ഒരിക്കലും ഇല്ല")), rel="not(selected(${water_storage}, 'no_storage'))"),
    Q("test_frequency", "Frequency of water quality test", "select_one",
      "വെള്ളത്തിന്റെ ഗുണനിലവാരം എത്ര തവണ പരിശോധിക്കാറുണ്ട്?",
      _o(("never_tested", "Never tested", "ഒരിക്കലും പരിശോധിച്ചിട്ടില്ല"), ("rarely", "Rarely", "അപൂർവ്വമായി"),
         ("half_yearly", "Half-yearly", "ആറു മാസത്തിലൊരിക്കൽ"), ("annually", "Annually", "വർഷത്തിലൊരിക്കൽ"),
         ("necessary", "Whenever necessary", "ആവശ്യമുള്ളപ്പോൾ"))),
    Q("test_type", "Type of test done", "select_multiple", "ചെയ്ത പരിശോധനയുടെ തരം",
      _o(("turbidity", "Turbidity", "കലക്കൽ (ടർബിഡിറ്റി)"), ("bacteriological", "Bacteriological", "ബാക്ടീരിയ പരിശോധന"),
         ("chemical", "Chemical", "രാസ പരിശോധന")),
      rel="${test_frequency}!='never_tested'", fill=("test_frequency", "never_tested", "Never tested")),
    Q("drinking_treatment", "Pocedure before drinking water", "select_multiple",
      "കുടിക്കുന്നതിനു മുൻപ് വെള്ളം ശുദ്ധീകരിക്കാൻ ഉപയോഗിക്കുന്ന മാർഗ്ഗങ്ങൾ",
      _o(("boiling", "Boiling", "വെള്ളം തിളപ്പിക്കുക"), ("filtering", "Filtering", "വെള്ളം അരിക്കുക"),
         ("none", "None", "ഒന്നുമില്ല")), exclusive="none"),
    Q("water_acceptable", "Is the water supplied usually acceptable ?", "select_one",
      "വിതരണം ചെയ്യുന്ന വെള്ളം സാധാരണയായി സ്വീകാര്യമാണോ?",
      _o(("yes", "Yes, acceptable", "അതെ, സ്വീകാര്യമാണ്"), ("colour", "No, unacceptable colour", "അല്ല, നിറം സ്വീകാര്യമല്ല"),
         ("taste", "No, unacceptable taste", "അല്ല, രുചി സ്വീകാര്യമല്ല"),
         ("smell", "No, unacceptable smell", "അല്ല, മണം സ്വീകാര്യമല്ല"), ("other", "Other", "മറ്റുള്ളവ"))),
    Q("water_problem_other", "If other, specify", "text", "മറ്റുള്ളവയെങ്കിൽ വ്യക്തമാക്കുക",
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
         ("all", "Yes, all ages", "ഉണ്ട്, എല്ലാ പ്രായത്തിലുമുള്ളവർ"))),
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
         ("others", "Others", "മറ്റുള്ളവ")), rel="${children_home} > 0"),
    Q("child_stools_other", "If other, specify 2", "text", "മറ്റുള്ളവയെങ്കിൽ വ്യക്തമാക്കുക",
      rel="${child_stools}='others'", label=SPECIFY),
    Q("septic_type", "Type of septic tank", "select_one", "സെപ്റ്റിക് ടാങ്കിന്റെ തരം",
      _o(("three", "3 compartment", "3 അറകളുള്ളത്"), ("single", "Single pit", "ഒറ്റ കുഴി"),
         ("none", "No septic tank", "സെപ്റ്റിക് ടാങ്ക് ഇല്ല")), rel="${has_toilet}='yes'"),
    Q("septic_make", "Make of septic tank", "select_one", "സെപ്റ്റിക് ടാങ്ക് നിർമ്മിച്ച രീതി",
      _o(("ready", "Ready-made (ferrocement)", "റെഡിമെയ്ഡ് (ഫെറോസിമന്റ്)"),
         ("indigenous", "Indigenous", "നാടൻ രീതിയിൽ നിർമ്മിച്ചത്")), rel=SEPTIC),
    Q("septic_distance", "Distance between septic tank & water source", "select_one",
      "സെപ്റ്റിക് ടാങ്കും ജലസ്രോതസ്സും തമ്മിലുള്ള ദൂരം",
      _o(("lt5", "<5m", "5 മീറ്ററിൽ താഴെ"), ("gt5", ">5m", "5 മീറ്ററിൽ കൂടുതൽ"), ("gt10", ">10m", "10 മീറ്ററിൽ കൂടുതൽ")),
      rel=SEPTIC),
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
         ("rarely", "Rarely", "അപൂർവ്വമായി"), ("never", "Never", "ഒരിക്കലും ഇല്ല")), rel=SEPTIC),
    Q("garbage", "Disposal of household garbage", "select_one", "വീട്ടിലെ മാലിന്യ സംസ്കരണം",
      _o(("yard", "Within household yard", "വീട്ടുപറമ്പിൽ തന്നെ"),
         ("designated", "Disposed in designated waste disposal area", "നിശ്ചിത മാലിന്യ നിക്ഷേപ കേന്ദ്രത്തിൽ"),
         ("elsewhere", "Disposed elsewhere", "മറ്റെവിടെയെങ്കിലും"))),
    Q("nonbio_waste", "Disposal of non-biodegradable wastes", "select_one", "ജീർണിക്കാത്ത മാലിന്യങ്ങളുടെ സംസ്കരണം",
      _o(("service", "Collected by service provider", "സേവനദാതാവ് ശേഖരിക്കുന്നു"), ("burnt", "Burnt", "കത്തിക്കുന്നു"),
         ("designated", "Disposed in designated waste disposal area", "നിശ്ചിത മാലിന്യ നിക്ഷേപ കേന്ദ്രത്തിൽ"),
         ("elsewhere", "Disposed elsewhere", "മറ്റെവിടെയെങ്കിലും"))),
    Q("grey_water", "Dispose of the water (used for cooking, laundry, and bathing)", "select_multiple",
      "പാചകം, അലക്ക്, കുളി എന്നിവയ്ക്ക് ഉപയോഗിച്ച വെള്ളം എങ്ങനെ ഒഴിവാക്കുന്നു?",
      _o(("open", "Disposed directly to open ground or water body",
          "തുറസ്സായ സ്ഥലത്തോ ജലാശയത്തിലോ നേരിട്ട് ഒഴുക്കുന്നു"),
         ("sewer", "Sink/drain connected to sewer", "സിങ്ക്/ഓട സീവറിലേക്ക് ബന്ധിപ്പിച്ചിരിക്കുന്നു"),
         ("open_drain", "Sink/drain connected to open drain or open ground",
          "സിങ്ക്/ഓട തുറന്ന ഓടയിലേക്കോ തുറസ്സായ സ്ഥലത്തേക്കോ ബന്ധിപ്പിച്ചിരിക്കുന്നു"))),
    Q("handwash_soap", "Do you wash hands with soap after going to toilet ?", "select_one",
      "ശൗചാലയത്തിൽ പോയ ശേഷം സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകാറുണ്ടോ?", YES_NO, lst="yes_no"),
    Q("stagnant_water", "Is there stagnant water in the compound/farm near to house ?", "select_one",
      "വീടിനടുത്തുള്ള പറമ്പിലോ കൃഷിയിടത്തിലോ വെള്ളം കെട്ടിക്കിടക്കുന്നുണ്ടോ?",
      _o(("yes", "Yes", "ഉണ്ട്"), ("no", "No", "ഇല്ല"), ("flooding", "Only during flooding", "വെള്ളപ്പൊക്ക സമയത്ത് മാത്രം"))),
    Q("mosquito_control", "Do you follow any method to prevent mosquito growth ?", "select_multiple",
      "കൊതുക് പെരുകുന്നത് തടയാൻ ഏതെങ്കിലും മാർഗ്ഗം സ്വീകരിക്കാറുണ്ടോ?",
      _o(("smoking", "Smoking", "പുകയ്ക്കൽ"), ("natural", "Natural insecticides", "പ്രകൃതിദത്ത കീടനാശിനികൾ"),
         ("screens", "Use window and door screens", "ജനലിലും വാതിലിലും വല ഉപയോഗിക്കുന്നു"),
         ("other", "Other", "മറ്റുള്ളവ"), ("no", "No", "ഇല്ല")), exclusive="no"),
    Q("mosquito_other", "If other, specify 3", "text", "മറ്റുള്ളവയെങ്കിൽ വ്യക്തമാക്കുക",
      rel="selected(${mosquito_control}, 'other')", label=SPECIFY),
    Q("disease_incidence", "Incidence of Cholera/ADD/Water borne diseases with following symptoms "
      "(Vomiting,Diarrhea,fever)", "select_one",
      "കോളറ / വയറിളക്ക രോഗങ്ങൾ / ജലജന്യ രോഗങ്ങൾ (ഛർദ്ദി, വയറിളക്കം, പനി) എത്ര തവണ ഉണ്ടാകുന്നു?",
      _o(("never", "Never", "ഒരിക്കലും ഇല്ല"), ("rarely", "Rarely", "അപൂർവ്വമായി"), ("yearly", "Yearly", "വർഷത്തിൽ ഒരിക്കൽ"),
         ("monthly", "Monthly", "മാസത്തിൽ ഒരിക്കൽ")), blank_name="never"),
    Q("disease_treatment", "Did you treat for the disease yourself or by consulting a doctor ?", "select_one",
      "രോഗത്തിന് സ്വയം ചികിത്സിച്ചോ ഡോക്ടറെ കണ്ടോ?",
      _o(("doctor", "Consulting a doctor", "ഡോക്ടറെ കണ്ടു"), ("home", "Home remedies", "വീട്ടുവൈദ്യം")),
      rel="${disease_incidence}!='never'"),
    Q("disease_age_groups", "Age group highly affected", "select_multiple", "ഏറ്റവും കൂടുതൽ ബാധിച്ച പ്രായക്കാർ",
      _o(("children", "Children (<10 years)", "കുട്ടികൾ (<10 വയസ്സ്)"),
         ("adult_m", "Adult males (19-60 years)", "പുരുഷന്മാർ (19-60 വയസ്സ്)"),
         ("adult_f", "Adult females (19-60 years)", "സ്ത്രീകൾ (19-60 വയസ്സ്)"),
         ("old", "Old people (>60 years)", "പ്രായമായവർ (>60 വയസ്സ്)")), rel="${disease_incidence}!='never'"),
    Q("days_lost", "Working days lost in a year", "select_one", "ഒരു വർഷം നഷ്ടപ്പെട്ട ജോലി ദിവസങ്ങൾ",
      _o(("lt5", "<5 days", "5 ദിവസത്തിൽ താഴെ"), ("d5_10", "5-10 days", "5-10 ദിവസം"),
         ("d10_30", "10-30 days", "10-30 ദിവസം"), ("gt30", ">30 days", "30 ദിവസത്തിൽ കൂടുതൽ")),
      rel="${disease_incidence}!='never'"),
)

BY_FIELD = {q.field: q for q in QUESTIONS}

# Options NIO's export never showed. Reconstructed (NIO's Malayalam question sheet, common sense). Confirm with NIO.
GUESSED = {
    "drinking_source": {"open_well", "borewell", "public_well", "tanker"},
    "other_water_source": {"open_well", "borewell", "public_well", "tanker", "backwater", "pond"},
    "water_sufficient": {"some_days", "no"},
    "supply_hours": {"h18_24"},
    "tank_cleaning": {"quarterly", "never"},
    "test_frequency": {"half_yearly"},
    "test_type": {"bacteriological", "chemical"},
    "water_acceptable": {"other"},
    "open_defecation": {"all"},
    "od_distance": {"far"},
    "toilet_cleaning": {"monthly", "rarely"},
    "septic_type": {"none"},
    "septic_distance": {"lt5"},
    "septic_emptying": {"every_2_3"},
    "nonbio_waste": {"burnt", "designated", "elsewhere"},
    "mosquito_control": {"other"},
    "disease_incidence": {"never"},
    "days_lost": {"gt30"},
    # yes/no questions where NIO's export only ever showed "Yes"
    "has_toilet": {"no"}, "toilet_disinfectant": {"no"}, "handwash_soap": {"no"},
}
# Questions whose single/multiple choice type is a judgement (every observed answer was a single value)
TYPE_GUESSED = ("other_water_source", "test_type", "drinking_treatment", "mosquito_control")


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
    """Pick the 44 survey answers out of one flattened ODK submission, typed and keyed by field name.
    Unknown option names are kept as sent (nothing is dropped silently)."""
    out = {}
    for q in QUESTIONS:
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
