"""Deployment profile API: what a page needs to brand itself, label things and hide switched-off modules.

GET /api/profile              public view of the active profile (no secrets, no personal data)
GET /api/i18n/{lang}          UI strings: web/i18n/<lang>.json, overlaid by profiles/<id>/i18n/<lang>.json
GET /api/profile/asset/{f}    a branding file (logo) from the profile folder
GET /api/profile/check        admin: validation problems and the module switches as loaded
"""
import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from . import profile
from .security import Principal, require

router = APIRouter(tags=["profile"])
WEB_I18N = Path(__file__).resolve().parent.parent / "web" / "i18n"
_LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
_ASSET = re.compile(r"^[A-Za-z0-9_.-]{1,80}\.(png|svg|jpg|jpeg|webp)$")


@router.get("/api/profile")
def get_profile():
    return JSONResponse(profile.public(), headers={"Cache-Control": "public, max-age=300"})


def strings(lang: str) -> dict:
    out = {}
    for base in (WEB_I18N, profile.profile_dir() / "i18n"):
        f = base / f"{lang}.json"
        if f.is_file():
            out.update(json.loads(f.read_text(encoding="utf-8")))
    return out


@router.get("/api/i18n/{lang}")
def get_strings(lang: str):
    if not _LANG.match(lang):
        raise HTTPException(404, "Unknown language")
    codes = {lng.get("code") for lng in profile.languages()}
    if lang not in codes:
        raise HTTPException(404, "This deployment does not offer that language")
    return JSONResponse(strings(lang), headers={"Cache-Control": "public, max-age=300"})


@router.get("/api/profile/asset/{name}")
def get_asset(name: str):
    if not _ASSET.match(name):
        raise HTTPException(404, "Not found")
    f = (profile.profile_dir() / "branding" / name).resolve()
    if not f.is_file() or (profile.profile_dir() / "branding").resolve() not in f.parents:
        raise HTTPException(404, "Not found")
    return FileResponse(f)


@router.get("/api/profile/check")
def check(p: Principal = Depends(require("admin", "coordinator"))):
    cur = profile.current()
    return {"id": profile.deployment_id(), "path": cur["_path"], "problems": profile.validate(cur),
            "enabled_modules": profile.enabled_modules(),
            "disabled_modules": sorted(k for k in (cur.get("modules") or {}) if not profile.module_enabled(k))}
