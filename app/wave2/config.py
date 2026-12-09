"""Placeholders for Wave 2 partners and data sources still unknown.

Each module owns one JSON file in app/wave2/placeholders/<module>.json. A deployment can point OBS_W2_PLACEHOLDERS at
another folder holding files of the same names. Nothing secret lives here: tokens are named by environment variable.
Any top-level section with "placeholder": true shows a "To be confirmed" badge and is listed in the PR / docs.
"""
import json
import os
from functools import lru_cache
from pathlib import Path

DEFAULT_DIR = Path(__file__).with_name("placeholders")


def _dir() -> Path:
    return Path(os.environ.get("OBS_W2_PLACEHOLDERS") or DEFAULT_DIR)


@lru_cache(maxsize=None)
def load(module: str) -> dict:
    path = _dir() / f"{module}.json"
    if not path.exists():
        path = DEFAULT_DIR / f"{module}.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def reload() -> None:
    load.cache_clear()


def placeholders(module: str) -> list[str]:
    """Top-level sections of one module's file still marked placeholder:true."""
    return [k for k, v in load(module).items() if isinstance(v, dict) and v.get("placeholder")]


def all_placeholders() -> dict[str, list[str]]:
    out = {}
    for p in sorted(DEFAULT_DIR.glob("*.json")):
        keys = placeholders(p.stem)
        if keys:
            out[p.stem] = keys
    return out
