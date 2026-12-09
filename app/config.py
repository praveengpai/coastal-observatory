"""Settings, read from environment variables (see .env.example), then the deployment profile (app/profile.py).

Secrets and server details come from the environment only. Place, standards and thresholds come from the profile
(profiles/<id>/profile.yaml); an environment variable of the same meaning still wins.
"""
import os

from . import profile as _P


def _env(name, default=None, cast=str):
    val = os.environ.get(name, default)
    return cast(val) if val is not None else None


DATABASE_URL = _env("OBS_DATABASE_URL", "sqlite:///./observatory.db")
SECRET_KEY = _env("OBS_SECRET_KEY", "change-me-in-production-at-least-32-characters")
TOKEN_HOURS = _env("OBS_TOKEN_HOURS", "8", int)
# "Keep me signed in on this phone": a revocable device session (httpOnly cookie, rolling expiry) that mints
# short access tokens. Default ON for field roles, OFF (but allowed) for everyone else.
DEVICE_SESSION_DAYS = _env("OBS_DEVICE_SESSION_DAYS", "180", int)
DEVICE_ACCESS_MINUTES = _env("OBS_DEVICE_ACCESS_MINUTES", "60", int)
REMEMBER_DEFAULT_ROLES = tuple(_env("OBS_REMEMBER_DEFAULT_ROLES", "asha jphn surveyor").split())
ENVIRONMENT = _env("OBS_ENVIRONMENT", "development")  # development | staging | production
DEMO_MODE = _env("OBS_DEMO_MODE", "") == "1"         # public demo with invented data: shows a banner

# Household QR stickers encode {PUBLIC_BASE_URL}/h/{compact code}; nothing personal is in the QR.
PUBLIC_BASE_URL = _env("OBS_PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
UPLOAD_DIR = _env("OBS_UPLOAD_DIR", "./uploads")   # bottle photos from the staff app

FORM_SERVER = _env("OBS_FORM_SERVER", "odk")   # odk (ODK Central) | kobo (KoboToolbox)

# ODK Central
ODK_URL = _env("OBS_ODK_URL", "")          # e.g. https://odk.example.org
ODK_PROJECT_ID = _env("OBS_ODK_PROJECT_ID", "1", int)
ODK_EMAIL = _env("OBS_ODK_EMAIL", "")
ODK_PASSWORD = _env("OBS_ODK_PASSWORD", "")

# Weather (Open-Meteo, no key needed). Default: the profile's deployment.centre (Kochi for kerala-coastal).
WEATHER_LAT = _env("OBS_WEATHER_LAT", str(_P.get("deployment.centre.lat", 9.9816)), float)
WEATHER_LON = _env("OBS_WEATHER_LON", str(_P.get("deployment.centre.lon", 76.2999)), float)
TIMEZONE = _P.get("deployment.timezone", "Asia/Kolkata")

# Model coefficients: priors until refitted on Phase 1 data (tools/fit_model.py writes these).
MODEL = {
    "intercept": float(_env("OBS_M_INTERCEPT", "-5.0")),
    "rain_mm": float(_env("OBS_M_RAIN", "0.025")),
    "tide_m_above_0_8": float(_env("OBS_M_TIDE", "2.0")),
    "temp_c_above_28": float(_env("OBS_M_TEMP", "0.12")),
}

# Thresholds for risk levels (profile `standards`; kerala-coastal = BIS IS 10500 water limits, IMD rain threshold)
POSITIVITY_WATCH, POSITIVITY_HIGH = _P.get("standards.water.positivity.watch", 0.15), _P.get("standards.water.positivity.high", 0.35)
TDS_WATCH, TDS_HIGH = _P.get("standards.water.tds_mg_l.watch", 500), _P.get("standards.water.tds_mg_l.high", 1000)
ILLNESS_WATCH, ILLNESS_HIGH = _P.get("standards.illness_per_100_hh.watch", 10.0), _P.get("standards.illness_per_100_hh.high", 25.0)  # diarrhoea reports per 100 households visited, 4 weeks
VULN_WATCH, VULN_HIGH = _P.get("standards.elder_vulnerability.watch", 0.20), _P.get("standards.elder_vulnerability.high", 0.40)  # share of 60+ alone/needing help/frail
HEAT_WATCH, HEAT_HIGH = _P.get("standards.heat_index_c.watch", 32), _P.get("standards.heat_index_c.high", 41)  # heat index °C
TIDE_ALERT_M = _P.get("standards.tide_alert_m")          # None: no tide layer (non-coastal profiles)
RAIN_ALERT_MM = _P.get("standards.rain_alert_mm_day.value", 64.5)  # kerala-coastal: IMD "heavy rain" per day

TEST_SITE_TYPES = {"test"}                    # excluded from analytics unless ?include_test=1
