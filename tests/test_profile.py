"""Deployment profiles: the same build runs Kerala Coastal and an example Kenyan lake/riverine observatory."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import profile as P

ROOT = Path(__file__).resolve().parent.parent
PROFILES = [d.name for d in (ROOT / "profiles").iterdir() if d.is_dir() and (d / "profile.yaml").exists()]


@pytest.mark.parametrize("name", PROFILES)
def test_every_profile_loads_and_validates(name):
    p = P.load(name)
    assert P.validate(p) == []
    assert p["deployment"]["id"] == name


def test_default_is_kerala_and_matches_old_constants():
    from app import config, ids
    assert P.deployment_id() == "kerala-coastal"
    assert ids.PREFIX == "KL" and ids.make_household(7, 45, 12, 234).startswith("KL07045012")
    assert (config.TDS_WATCH, config.TDS_HIGH, config.RAIN_ALERT_MM, config.TIDE_ALERT_M) == (500, 1000, 64.5, 1.3)
    assert (config.WEATHER_LAT, config.WEATHER_LON) == (9.9816, 76.2999)
    assert str(P.tz()) == "Asia/Kolkata"
    assert P.normalise_phone("+91 98765 43210") == "9876543210"
    assert P.normalise_phone("09876543210") == "9876543210"
    assert P.normalise_phone("5876543210") is None
    assert P.role_label("asha") == "ASHA"
    assert all(P.module_enabled(k) for k in ("tide", "oh_env", "idsp", "programmes"))


def test_merge_replaces_lists_and_merges_maps():
    assert P.merge({"a": {"x": 1, "y": 2}, "l": [1, 2]}, {"a": {"y": 3}, "l": [9]}) == {"a": {"x": 1, "y": 3}, "l": [9]}


def test_validation_catches_mistakes():
    bad = P.merge(P.load("kerala-coastal"), {"deployment": {"timezone": "Mars/Base"},
                                            "geography": {"household_code": {"prefix": "kl1"}},
                                            "languages": {"field": "xx"}})
    errs = " ".join(P.validate(bad))
    assert "timezone" in errs and "prefix" in errs and "languages.field" in errs


def test_profile_api_is_public_and_has_no_secrets(client=None):
    from fastapi.testclient import TestClient
    from app.db import init_db
    from app.main import app
    init_db()
    c = TestClient(app)
    r = c.get("/api/profile")
    assert r.status_code == 200
    body = r.json()
    assert body["deployment"]["id"] == "kerala-coastal"
    assert body["modules"]["tide"]["enabled"] is True
    assert "first_area" not in body["geography"] and "partners_file" not in body
    assert c.get("/api/i18n/ml").json()["nav.onehealth"]
    assert c.get("/api/i18n/sw").status_code == 404          # not offered in this deployment
    assert c.get("/api/profile/asset/..%2Fprofile.yaml").status_code == 404


KENYA_SCRIPT = r"""
import os, json
from fastapi.testclient import TestClient
from app import profile as P, ids, config
from app.main import app
from app.brain import registry
from app.db import init_db
init_db()
c = TestClient(app)
c.__enter__()      # run the app's startup (seeds the top geography tier)
out = {
  "id": P.deployment_id(), "prefix": ids.PREFIX, "hh": ids.make_household(42, 1, 3, 123),
  "tds": config.TDS_WATCH, "tide": config.TIDE_ALERT_M, "lat": config.WEATHER_LAT, "tz": config.TIMEZONE,
  "phone": P.normalise_phone("0712 345 678"), "indian_phone": P.normalise_phone("9876543210"),
  "chp": P.role_label("asha"),
  "env_routes": c.post("/api/oh/env/obs", json={}).status_code != 404,
  "amr_routes": c.get("/api/oh/amr/config").status_code != 404,
  "programme_routes": c.get("/programmes").status_code != 404,
  "brain_env": "oh_env" in registry.discover(force=True),
  "brain_water": "water" in registry.discover(),
  "api": c.get("/api/profile").json()["branding"]["title"],
  "sw": c.get("/api/i18n/sw").json().get("app.sign_in"),
  "health": c.get("/api/health").status_code,
  "counties": sorted(d.name_en for d in __import__("app.db", fromlist=["SessionLocal"]).SessionLocal().query(__import__("app.models", fromlist=["GeoDistrict"]).GeoDistrict)),
}
print(json.dumps(out))
"""


def test_same_build_runs_the_kenya_example(tmp_path):
    env = dict(os.environ, OBS_PROFILE="lake-victoria-riverine", OBS_DATABASE_URL=f"sqlite:///{tmp_path}/ke.db")
    env.pop("OBS_OH_PARTNERS", None)
    r = subprocess.run([sys.executable, "-c", KENYA_SCRIPT], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-3000:]
    import json
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["id"] == "lake-victoria-riverine" and out["prefix"] == "KE" and out["hh"].startswith("KE42001003")
    assert out["tds"] == 600 and out["tide"] is None and out["tz"] == "Africa/Nairobi" and out["lat"] < 0
    assert out["phone"] == "712345678" and out["indian_phone"] is None
    assert out["chp"].startswith("Community Health Promoter")
    assert out["env_routes"] is False and out["programme_routes"] is False and out["brain_env"] is False
    assert out["amr_routes"] is True and out["brain_water"] is True
    assert out["api"] == "Lake Victoria One Health Observatory" and out["sw"] == "Ingia" and out["health"] == 200
    assert "Kisumu" in out["counties"] and "Ernakulam" not in out["counties"]
