"""Deployment profile: everything that differs between one observatory and another.

One build serves any kind of One Health observatory (coastal, riverine, urban, mountain, agricultural...) in any
country. What changes between deployments is data, read from a profile:

    profiles/_base.yaml                 neutral international defaults (WHO limits, English, E.164 phones)
    profiles/<id>/profile.yaml          one deployment, merged over the base (only what differs)

Choose the profile with OBS_PROFILE: a folder name under profiles/ (default: kerala-coastal) or a path to a
profile.yaml. Environment variables that existed before profiles (OBS_WEATHER_LAT, ...) still win over the profile.

Usage in code:
    from app import profile as P
    P.get("standards.water.tds_mg_l.watch", 500)
    P.module_enabled("oh_env")
    P.role_label("asha")            # "ASHA" in Kerala, "Community Health Promoter" in Kenya
    P.tz(); P.phone_ok("9876543210"); P.household_prefix()

The database is unchanged. Columns historically named *_ml hold the profile's field language (languages.field).
"""
from __future__ import annotations

import copy
import os
import re
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = Path(os.environ.get("OBS_PROFILES_DIR") or ROOT / "profiles")
DEFAULT_PROFILE = "kerala-coastal"
_MISSING = object()


class ProfileError(ValueError):
    pass


def _read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        import json
        return json.loads(text)
    import yaml   # PyYAML ships with uvicorn[standard]
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise ProfileError(f"{path}: a profile must be a mapping")
    return data


def merge(base: dict, over: dict) -> dict:
    """Deep merge: mappings merge key by key, everything else (lists included) is replaced."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def profile_path(name: str | None = None) -> Path:
    name = name or os.environ.get("OBS_PROFILE") or DEFAULT_PROFILE
    p = Path(name)
    if p.suffix in (".yaml", ".yml", ".json"):
        return p if p.is_absolute() else (ROOT / p)
    for fn in ("profile.yaml", "profile.yml", "profile.json"):
        cand = PROFILES_DIR / name / fn
        if cand.exists():
            return cand
    raise ProfileError(f"Profile '{name}' not found under {PROFILES_DIR} (set OBS_PROFILE)")


def validate(p: dict) -> list[str]:
    """Problems that would make the deployment misbehave. Empty list = fine."""
    errs = []
    dep = p.get("deployment") or {}
    if not dep.get("id"):
        errs.append("deployment.id is required")
    try:
        ZoneInfo(dep.get("timezone") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        errs.append(f"deployment.timezone '{dep.get('timezone')}' is not an IANA time zone")
    langs = [lang.get("code") for lang in (p.get("languages") or {}).get("available") or []]
    ref = (p.get("languages") or {}).get("reference")
    if ref not in langs:
        errs.append(f"languages.reference '{ref}' is not in languages.available")
    field = (p.get("languages") or {}).get("field")
    if field and field not in langs:
        errs.append(f"languages.field '{field}' is not in languages.available")
    prefix = ((p.get("geography") or {}).get("household_code") or {}).get("prefix", "")
    if not re.fullmatch(r"[A-Z]{2}", prefix or ""):
        errs.append("geography.household_code.prefix must be 2 capital letters")
    try:
        re.compile((p.get("phone") or {}).get("national_regex") or "")
    except re.error as exc:
        errs.append(f"phone.national_regex: {exc}")
    for key, m in (p.get("modules") or {}).items():
        if not isinstance(m, dict):
            errs.append(f"modules.{key} must be a mapping with enabled: true|false")
        elif m.get("pillar") not in (None, "human", "animal", "environment", "tools"):
            errs.append(f"modules.{key}.pillar must be human | animal | environment | tools")
    if len((p.get("geography") or {}).get("levels") or []) != 3:
        errs.append("geography.levels must name exactly 3 tiers (the database keeps 3)")
    return errs


def load(name: str | None = None) -> dict:
    """Base merged with the chosen profile; validated. Raises ProfileError on a broken profile."""
    base = _read(PROFILES_DIR / "_base.yaml")
    path = profile_path(name)
    data = merge(base, _read(path))
    data["_path"] = str(path)
    errs = validate(data)
    if errs:
        raise ProfileError(f"{path}: " + "; ".join(errs))
    return data


@lru_cache(maxsize=1)
def current() -> dict:
    return load()


def reload() -> dict:
    current.cache_clear()
    _phone_re.cache_clear()
    return current()


def get(key: str, default=None):
    """Dotted lookup: get("standards.water.tds_mg_l.watch", 500)."""
    node = current()
    for part in key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return default
    return default if node is None and default is not None else node


def profile_dir() -> Path:
    return Path(current()["_path"]).parent


def deployment_id() -> str:
    return get("deployment.id")


# ---- modules -------------------------------------------------------------------------------------------------
ALWAYS_ON = {"profile", "oh_preview"}     # the profile API and the funder preview cannot be switched off


def module_enabled(key: str) -> bool:
    if key in ALWAYS_ON:
        return True
    m = (get("modules") or {}).get(key)
    if isinstance(m, dict) and "enabled" in m:
        return bool(m["enabled"])
    return get("modules_default", "enabled") != "disabled"


def ext_enabled(ext_name: str) -> bool:
    """For app/ext_<key>.py file names (with or without the ext_ prefix)."""
    return module_enabled(ext_name.removeprefix("ext_"))


def enabled_modules() -> list[str]:
    return sorted(k for k in (get("modules") or {}) if module_enabled(k))


# ---- roles and labels ----------------------------------------------------------------------------------------
def role_label(role: str) -> str:
    return (get("roles.labels") or {}).get(role) or role.replace("_", " ").title()


def role_enabled(role: str) -> bool:
    return role not in set(get("roles.disabled") or [])


def label(key: str, default: str | None = None) -> str:
    """label("role.asha"), label("level.ward"), label("programme.surveillance")."""
    kind, _, name = key.partition(".")
    if kind == "role":
        return role_label(name)
    if kind == "level":
        for lv in get("geography.levels") or []:
            if lv.get("key") == name:
                return lv.get("label") or default or name
    if kind == "programme":
        return get(f"programmes.{name}.short") or default or name
    return default if default is not None else key


# ---- languages -----------------------------------------------------------------------------------------------
def languages() -> list[dict]:
    return list(get("languages.available") or [{"code": "en", "name": "English"}])


def reference_lang() -> str:
    return get("languages.reference", "en")


def field_lang() -> str | None:
    """The second language kept in the *_ml columns (None: English-only deployment)."""
    return get("languages.field")


def pick(en: str | None, local: str | None, lang: str | None) -> str:
    """Choose between the reference text and the field-language text."""
    if lang and lang != reference_lang() and lang == field_lang() and local:
        return local
    return en or local or ""


# ---- time ----------------------------------------------------------------------------------------------------
def tz() -> ZoneInfo:
    return ZoneInfo(get("deployment.timezone") or "UTC")


def now_local():
    from datetime import datetime
    return datetime.now(tz())


def utc_offset(at=None):
    """The deployment's offset from UTC at a moment (default: now). Use tz() where DST matters."""
    from datetime import datetime, timezone
    at = at or datetime.now(timezone.utc)
    return at.astimezone(tz()).utcoffset()


# ---- phones --------------------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _phone_re():
    return re.compile(get("phone.national_regex") or r"[0-9]{6,15}")


def normalise_phone(raw: str | None) -> str | None:
    """National number (digits, no country code or trunk prefix), or None if it is not a valid mobile."""
    d = re.sub(r"\D", "", raw or "")
    cc = get("phone.country_code") or ""
    trunk = get("phone.trunk_prefix") or ""
    if cc and d.startswith(cc) and not _phone_re().fullmatch(d) and _phone_re().fullmatch(d[len(cc):]):
        d = d[len(cc):]
    if trunk and d.startswith(trunk) and not _phone_re().fullmatch(d) and _phone_re().fullmatch(d[len(trunk):]):
        d = d[len(trunk):]
    return d if _phone_re().fullmatch(d) else None


def phone_ok(raw: str | None) -> bool:
    return normalise_phone(raw) is not None


def phone_e164(raw: str | None) -> str | None:
    d = normalise_phone(raw)
    cc = get("phone.country_code") or ""
    return f"+{cc}{d}" if d and cc else (d and f"+{d}")


def phone_text_regex() -> str:
    """Pattern (no anchors) that finds a phone number inside free text, for PII scrubbing."""
    return get("phone.text_regex") or r"\+?\d[\d\s-]{6,16}\d"


def phone_odk_regex() -> str:
    return "^" + (get("phone.national_regex") or "[0-9]{6,15}") + "$"


# ---- geography -----------------------------------------------------------------------------------------------
def household_prefix() -> str:
    return get("geography.household_code.prefix", "KL")


def level_labels() -> dict:
    return {lv["key"]: lv.get("label", lv["key"]) for lv in get("geography.levels") or []}


# ---- the public view (served at /api/profile; no secrets live in profiles, but keep it to what pages need) ---
PUBLIC_KEYS = ("deployment", "branding", "languages", "geography", "programmes", "standards")


def public() -> dict:
    p = current()
    out = {k: copy.deepcopy(p.get(k)) for k in PUBLIC_KEYS}
    out["geography"].pop("first_area", None)
    out["phone"] = {k: (p.get("phone") or {}).get(k) for k in ("country_code", "national_regex", "example",
                                                               "hint_en", "emergency")}
    out["roles"] = {"labels": get("roles.labels") or {}, "disabled": get("roles.disabled") or []}
    out["modules"] = {k: {"enabled": module_enabled(k), "pillar": (v or {}).get("pillar"), "title": (v or {}).get("title")}
                      for k, v in (get("modules") or {}).items()}
    out["modules_default"] = get("modules_default", "enabled")
    return out
