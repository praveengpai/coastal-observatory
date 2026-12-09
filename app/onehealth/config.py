"""Partner placeholders for Wave 1 (vet partner, NIO stations and test list, pilot sites, NADRES).

Read from app/onehealth/partners.json, or from the JSON file named by OBS_OH_PARTNERS. Nothing secret lives here:
tokens are named by environment variable only (nio.results_api.token_env).
"""
import json
import os
from functools import lru_cache
from pathlib import Path

DEFAULT = Path(__file__).with_name("partners.json")


def _path() -> Path:
    """OBS_OH_PARTNERS, else the deployment profile's partners_file (relative to the profile), else the default."""
    if os.environ.get("OBS_OH_PARTNERS"):
        return Path(os.environ["OBS_OH_PARTNERS"])
    from .. import profile
    rel = profile.get("partners_file")
    if rel:
        return (profile.profile_dir() / rel).resolve()
    return DEFAULT


@lru_cache(maxsize=1)
def partners() -> dict:
    path = _path()
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def reload() -> dict:
    partners.cache_clear()
    return partners()


def vet_partner() -> dict:
    return partners().get("vet_partner", {})


def nio() -> dict:
    return partners().get("nio", {})


def test_list() -> list[dict]:
    return nio().get("test_list", [])


def test_codes() -> set[str]:
    return {t["code"] for t in test_list()}


def pilot_sites(kind: str | None = None) -> list[dict]:
    ps = partners().get("pilot_sites", {})
    if kind:
        return [dict(s, kind=kind) for s in ps.get(kind, [])]
    return [dict(s, kind=k) for k, v in ps.items() if isinstance(v, list) for s in v]


def placeholders() -> list[str]:
    """Top-level sections still marked placeholder:true (listed on pages and in the PR)."""
    out = []
    for k, v in partners().items():
        if isinstance(v, dict) and v.get("placeholder"):
            out.append(k)
    return out
