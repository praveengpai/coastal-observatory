"""Station sheet <-> upload contract (docs/WAVE2_BRIEF.md): field definitions and row validation.

One template per counter (`station_<key>.csv`): camp_id, op_no, sheet_no, row_no, the station fields, remarks.
Yes/no is 1/0, blank = not done. This module is pure (no database, no web) so the validation script
(tools/validate_extraction.py), the API and the templates all use the same rules.
"""
import math
import re
from dataclasses import dataclass

KEY_COLS = ["camp_id", "op_no", "sheet_no", "row_no"]
REG_COLS = ["camp_id", "op_no", "name", "age", "sex", "phone", "hh_code"]   # hh_code: full code or its last 7 digits
REG_OPTIONAL = ["whatsapp", "ward_no", "remarks"]


@dataclass(frozen=True)
class F:
    name: str
    kind: str                       # int | float | flag | enum | text | va
    lo: float | None = None
    hi: float | None = None
    choices: tuple = ()
    en: str = ""


def _flags(*names):
    return [F(n, "flag") for n in names]


STATIONS: dict[str, dict] = {
    "vitals": {"label": "Vitals", "ml": "വൈറ്റൽസ്", "refer": None, "fields": [
        F("sbp", "int", 60, 260, en="Systolic BP mmHg"), F("dbp", "int", 30, 160, en="Diastolic BP mmHg"),
        F("pulse", "int", 30, 200, en="Pulse /min"), F("spo2", "int", 70, 100, en="SpO2 %"),
        F("temp_c", "float", 34, 42, en="Temperature C"), F("weight_kg", "float", 2, 200, en="Weight kg"),
        F("height_cm", "float", 40, 220, en="Height cm"), F("rbs", "float", 30, 600, en="Random blood sugar mg/dL"),
        F("hb", "float", 3, 20, en="Haemoglobin g/dL")]},
    "ecg": {"label": "ECG", "ml": "ഇസിജി", "refer": "ecg_refer", "fields": [
        F("ecg_done", "flag"), F("ecg_result", "enum", choices=("normal", "abnormal", "inconclusive")),
        F("ecg_refer", "flag")]},
    "eye": {"label": "Ophthalmology", "ml": "നേത്രരോഗം", "refer": "eye_refer", "fields": [
        F("va_r", "va", en="Vision right (Snellen 6/6, CF, HM, PL, NPL)"), F("va_l", "va", en="Vision left"),
        F("cataract", "enum", choices=("none", "r", "l", "both")),
        F("retinopathy", "enum", choices=("none", "suspect", "present", "not_examined")),
        F("glaucoma_suspect", "flag"), F("other_eye", "text"), F("spectacles_advised", "flag"),
        F("eye_refer", "flag")]},
    "dental": {"label": "Dental", "ml": "ദന്തം", "refer": "dental_refer", "fields": [
        F("caries_n", "int", 0, 32, en="Teeth with caries"), F("missing_n", "int", 0, 32, en="Missing teeth"),
        F("periodontal", "enum", choices=("healthy", "gingivitis", "periodontitis")),
        F("oral_lesion", "flag"), F("dental_refer", "flag")]},
    "ent": {"label": "ENT", "ml": "ഇഎൻടി", "refer": "ent_refer", "fields":
            _flags("ear_wax", "ear_discharge", "nasal", "throat") + _flags("ent_refer")},
    "hearing": {"label": "Hearing", "ml": "കേൾവി", "refer": "hearing_refer", "fields": [
        F("hearing_r", "enum", choices=("normal", "impaired")), F("hearing_l", "enum", choices=("normal", "impaired")),
        F("hearing_aid_advised", "flag"), F("hearing_refer", "flag")]},
    "genmed": {"label": "General medicine", "ml": "ജനറൽ മെഡിസിൻ", "refer": "genmed_refer", "fields":
               _flags("htn", "dm", "copd_asthma", "cad", "ckd", "anaemia", "thyroid", "arthritis", "epilepsy",
                      "mental_health") + [F("other_dx", "text")] + _flags("genmed_refer")},
    "derm": {"label": "Dermatology", "ml": "ത്വക്ക് രോഗം", "refer": "derm_refer", "fields":
             _flags("fungal", "scabies", "eczema", "psoriasis", "leprosy_suspect") + [F("other_skin", "text")]
             + _flags("derm_refer")},
    "fall": {"label": "Fall risk", "ml": "വീഴ്ച സാധ്യത", "refer": "fall_refer", "fields": [
        F("falls_12m", "int", 0, 50, en="Falls in last 12 months"), F("tug_seconds", "float", 3, 120, en="TUG seconds"),
        F("fear_of_falling", "flag"), F("fall_risk", "enum", choices=("low", "moderate", "high")),
        F("fall_refer", "flag")]},
    "dementia": {"label": "Dementia screening", "ml": "മറവിരോഗ പരിശോധന", "refer": "dementia_refer", "fields": [
        F("minicog", "int", 0, 5, en="Mini-Cog score 0-5"), F("cognitive_concern", "flag"),
        F("dementia_refer", "flag")]},
}
KEYS = list(STATIONS)

# typed station_record columns each station fills (everything else goes to data JSON)
TYPED = {
    "vitals": {"sbp": "sbp", "dbp": "dbp", "rbs": "glucose", "hb": "hb"},
    "eye": {"va_r": "va_r", "va_l": "va_l", "cataract": "cataract", "retinopathy": "dr_worst"},
    "dental": {"caries_n": "caries_n"},
    "fall": {"falls_12m": "falls"},
    "dementia": {"minicog": "minicog"},
}
TYPED_COLUMNS = {"vitals": ("sbp", "dbp", "glucose", "hb", "bmi"), "eye": ("va_r", "va_l", "cataract", "dr_worst"),
                 "dental": ("caries_n",), "fall": ("falls",), "dementia": ("minicog",)}


def columns(key: str) -> list[str]:
    return KEY_COLS + [f.name for f in STATIONS[key]["fields"]] + ["remarks"]


VA_RE = re.compile(r"^(NPL|PL|HM|CF|([1-6])/(\d{1,3}))$")
_YES = {"1", "y", "yes", "true", "t"}
_NO = {"0", "n", "no", "false", "f"}


def _num(s: str) -> float:
    v = float(s)
    if not math.isfinite(v):
        raise ValueError("not a number")
    return v


def parse_int(s: str, lo, hi, what="a whole number"):
    try:
        v = _num(s)
    except ValueError:
        raise ValueError(f"{what} {lo:g}-{hi:g}")
    if not v.is_integer():
        raise ValueError(f"{what} {lo:g}-{hi:g}")
    if not (lo <= v <= hi):
        raise ValueError(f"{int(v)} is outside the plausible range {lo:g}-{hi:g}")
    return int(v)


def parse_field(f: F, s: str):
    """Value for one cell (already stripped, non-blank) or ValueError(message)."""
    if f.kind == "flag":
        v = s.lower()
        if v in _YES or v in ("1.0",):
            return 1
        if v in _NO or v in ("0.0",):
            return 0
        raise ValueError("use 1 (yes) or 0 (no), or leave blank")
    if f.kind == "int":
        return parse_int(s, f.lo, f.hi)
    if f.kind == "float":
        try:
            v = _num(s)
        except ValueError:
            raise ValueError(f"a number {f.lo:g}-{f.hi:g}")
        if not (f.lo <= v <= f.hi):
            raise ValueError(f"{s} is outside the plausible range {f.lo:g}-{f.hi:g}")
        return round(v, 2)
    if f.kind == "enum":
        v = re.sub(r"[\s\-]+", "_", s.lower())
        if len(v) == 1:                      # printed counter sheets use one capital letter per choice
            v = LETTER_CODES.get(f.name, {}).get(v, v)
        if v not in f.choices:
            raise ValueError("one of: " + ", ".join(f.choices))
        return v
    if f.kind == "va":
        v = s.upper().replace(" ", "")
        m = VA_RE.match(v)
        if not m:
            raise ValueError("Snellen like 6/6, 6/60, 3/60, or CF, HM, PL, NPL")
        if m.group(2) and not (4 <= int(m.group(3)) <= 200):
            raise ValueError("Snellen denominator 4-200 (e.g. 6/6, 6/12, 6/60)")
        return v
    if f.kind == "text":
        if len(s) > 200:
            raise ValueError("at most 200 characters")
        return s
    raise ValueError("unknown field type")


LETTER_CODES = {   # letters printed on the counter sheets (tools/camp_pack.py legends)
    "ecg_result": {"n": "normal", "a": "abnormal", "i": "inconclusive"},
    "cataract": {"n": "none", "r": "r", "l": "l", "b": "both"},
    "retinopathy": {"n": "none", "s": "suspect", "p": "present", "x": "not_examined"},
    "periodontal": {"h": "healthy", "g": "gingivitis", "p": "periodontitis"},
    "hearing_r": {"n": "normal", "i": "impaired"},
    "hearing_l": {"n": "normal", "i": "impaired"},
    "fall_risk": {"l": "low", "m": "moderate", "h": "high"},
}


def validate_station_row(key: str, raw: dict) -> tuple[dict, list, list]:
    """(values, errors, warnings) for one sheet row. values holds only non-blank cells, parsed. errors/warnings are
    lists of (field, message). KEY columns (camp_id/op_no/sheet_no/row_no) are validated by the caller's key logic
    except sheet_no/row_no, which are checked here."""
    errors, warnings, vals = [], [], {}
    g = lambda k: ("" if raw.get(k) is None else str(raw.get(k))).strip()  # noqa: E731
    for k, hi in (("sheet_no", 999), ("row_no", 60)):
        if g(k):
            try:
                vals[k] = parse_int(g(k), 1, hi)
            except ValueError as exc:
                errors.append((k, str(exc)))
    for f in STATIONS[key]["fields"]:
        s = g(f.name)
        if not s:
            continue
        try:
            vals[f.name] = parse_field(f, s)
        except ValueError as exc:
            errors.append((f.name, str(exc)))
    if len(g("remarks")) > 500:
        errors.append(("remarks", "at most 500 characters"))
    elif g("remarks"):
        vals["remarks"] = g("remarks")

    def have(*names):
        return all(n in vals for n in names)

    if key == "vitals":
        if have("sbp", "dbp") and vals["dbp"] >= vals["sbp"]:
            warnings.append(("dbp", "diastolic is not lower than systolic: check the two are not swapped"))
        elif ("sbp" in vals) != ("dbp" in vals) and not errors:
            warnings.append(("sbp" if "sbp" in vals else "dbp", "only one of systolic/diastolic is filled"))
        if have("weight_kg", "height_cm") and not errors:
            b = vals["weight_kg"] / (vals["height_cm"] / 100) ** 2
            if not (10 <= b <= 60):
                warnings.append(("weight_kg", f"BMI {b:.0f} from weight and height looks implausible: check both"))
    if key == "ecg":
        if "ecg_result" in vals and vals.get("ecg_done") != 1 and "ecg_done" not in [e[0] for e in errors]:
            warnings.append(("ecg_done", "a result is given but ecg_done is not 1"))
        if vals.get("ecg_done") == 1 and "ecg_result" not in vals and "ecg_result" not in [e[0] for e in errors]:
            warnings.append(("ecg_result", "ECG marked done but no result"))
    return vals, errors, warnings


def findings(key: str, vals: dict) -> bool:
    """True if the row records anything at all (an explicit 0 counts)."""
    return any(f.name in vals for f in STATIONS[key]["fields"])


def refer_flag(key: str, vals: dict) -> bool:
    name = STATIONS[key]["refer"]
    return bool(name and vals.get(name) == 1)


# ---------------------------------------------------------------- registration register

def clean_phone(s: str) -> str:
    """10-digit Indian mobile from '+91 98470-12345', '098470 12345' etc, or ValueError."""
    d = re.sub(r"[\s\-().]", "", s)
    if d.startswith("+"):
        d = d[1:]
    if d.endswith(".0"):
        d = d[:-2]                      # a number typed in Excel comes back as 9847012345.0
    if not d.isdigit():
        raise ValueError("phone: digits only")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if not re.fullmatch(r"[6-9]\d{9}", d):
        raise ValueError("phone must be a 10-digit mobile number starting 6-9")
    return d


SEX_MAP = {"m": "m", "f": "f", "o": "o", "male": "m", "female": "f", "other": "o"}


def validate_registration_row(raw: dict) -> tuple[dict, list, list]:
    errors, warnings, vals = [], [], {}
    g = lambda k: ("" if raw.get(k) is None else str(raw.get(k))).strip()  # noqa: E731
    name = re.sub(r"\s+", " ", g("name"))
    if name:
        if len(name) > 200:
            errors.append(("name", "at most 200 characters"))
        else:
            vals["name"] = name
    else:
        warnings.append(("name", "name is blank"))
    if g("age"):
        try:
            vals["age"] = parse_int(g("age"), 0, 120)
        except ValueError as exc:
            errors.append(("age", str(exc)))
    else:
        warnings.append(("age", "age is blank"))
    if g("sex"):
        sx = SEX_MAP.get(g("sex").lower())
        if sx:
            vals["sex"] = sx
        else:
            errors.append(("sex", "use m, f or o"))
    else:
        warnings.append(("sex", "sex is blank"))
    for k in ("phone", "whatsapp"):
        if g(k):
            try:
                vals[k] = clean_phone(g(k))
            except ValueError as exc:
                errors.append((k, str(exc)))
    if g("ward_no"):
        try:
            vals["ward_no"] = str(parse_int(g("ward_no"), 1, 99, "a ward number"))
        except ValueError as exc:
            errors.append(("ward_no", str(exc)))
    if g("hh_code"):
        vals["hh_code"] = g("hh_code")
    if len(g("remarks")) > 500:
        errors.append(("remarks", "at most 500 characters"))
    elif g("remarks"):
        vals["remarks"] = g("remarks")
    return vals, errors, warnings
