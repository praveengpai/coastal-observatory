"""Ward air quality and environment dashboard (docs/ENV_WARD_DASHBOARD.md): ward AQI, score, sample data, API, CSV."""
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_env_ward.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app import profile as P  # noqa: E402
from app.analysis import demo, reports  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.environment import ward_env as E  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("ew_admin", "admin"), ("ew_ward", "ward"), ("ew_surv", "surveyor"), ("ew_sci", "scientist")]
TODAY = date(2026, 12, 12)


def _cfg():
    return E.cfg_from(P.get("standards.air"), P.get("modules.env_ward.settings"))


def _frame():
    return reports.derive([dict(r) for r in demo.demo_frame()])


# ------------------------------------------------------------------ pure functions

def test_profile_standards_are_india_naaqs_for_kerala():
    c = _cfg()
    assert c["national"]["pm25"] == 60 and c["national"]["pm10"] == 100 and "NAAQS" in c["national"]["name"]
    assert c["guideline"]["pm25"] == 15
    assert sum(c["score_weights"].values()) == 100


def test_ward_daily_means_stations_then_takes_aqi():
    t = datetime(2026, 12, 10, 9)
    rows = [{"station": "A", "ward_id": 1, "observed_at": t, "pm25": 50, "pm10": 80, "no2": 20, "so2": None, "o3": None, "co": None},
            {"station": "B", "ward_id": 1, "observed_at": t, "pm25": 70, "pm10": 120, "no2": 40, "so2": None, "o3": None, "co": None},
            {"station": "C", "ward_id": None, "observed_at": t, "pm25": 400, "pm10": None, "no2": None, "so2": None, "o3": None, "co": None}]
    d = E.ward_air_daily(rows)
    assert list(d) == [1]                          # a reading without a ward stays out of ward views
    day = d[1][0]
    assert day["pm25"] == 60 and day["pm10"] == 100
    assert day["aqi"] == 100 and day["category"] == "Satisfactory" and day["complete"]
    assert day["stations"] == ["A", "B"]


def test_score_parts_and_missing():
    s = E.env_score({"category": "Poor"}, {"ecoli_pos_pct": 50, "tds_high_pct": 0, "garbage_unsafe_pct": 20,
                                           "stagnant_pct": 40, "flooded_pct": 50}, {"level": "alert"}, {"hot_days": 5},
                    {"air": 30, "water": 25, "sanitation": 25, "heat_flood": 20})
    assert s["parts"]["air"] == pytest.approx(20.1)
    assert s["parts"]["water"] == 10.0
    assert s["parts"]["sanitation"] == pytest.approx(25 * (.35 * .2 + .35 * .4 + .3), abs=0.06)
    assert s["parts"]["heat_flood"] == pytest.approx(20 * (.6 * .5 + .4 * .5), abs=0.06)
    assert s["missing"] == [] and s["level"] == "warning"
    empty = E.env_score({}, {}, None, None, _cfg()["score_weights"])
    assert empty["total"] == 0 and set(empty["missing"]) == {"air", "water", "sanitation", "heat_flood"}


def test_demo_build_shape_and_findings():
    f = _frame()
    d = E.demo(f, TODAY, 90)
    o = E.build(f, d["air"], d["weather"], d["remote"], d["waste"], _cfg(), TODAY, 90)
    assert len(o["wards"]) == 16 and o["coverage"]["air"] == 14        # two sample wards have no sensor
    assert all(w["polygon"] for w in o["wards"])
    busy = next(w for w in o["wards"] if w["ward_id"] == 6)
    sea = next(w for w in o["wards"] if w["ward_id"] == 2)
    assert busy["air"]["mean_aqi"] > sea["air"]["mean_aqi"]
    assert busy["air"]["days_over"].get("pm25", 0) > 0
    no_sensor = next(w for w in o["wards"] if w["ward_id"] == 5)
    assert "air" in no_sensor["score"]["missing"] and no_sensor["air"]["days_with_data"] == 0
    assert o["scatter"] and o["scatter_r"] is not None and o["scatter_r"] > 0.3
    assert len(o["overall"]) == 90 and o["insights"]
    assert [k["key"] for k in o["kpis"]] == ["median_aqi", "pm25_over", "pm25_over_g", "flagged"]
    # no household positions or codes leave the builder
    text = str(o)
    assert "hh" not in o["wards"][0] and "KL" not in text.split("ward")[0]


def test_small_wards_hide_household_rates():
    f = [r for r in _frame() if r["ward_id"] != 3] + [r for r in _frame() if r["ward_id"] == 3][:3]
    o = E.build(f, [], [], [], [], _cfg(), TODAY, 30)
    w3 = next(w for w in o["wards"] if w["ward_id"] == 3)
    assert w3["suppressed"] and w3["household"] == {}
    assert o["kpis"][0]["value"] is None and o["coverage"]["air"] == 0


def test_parse_remote_row():
    r = E.parse_remote_row({"ward_id": "4", "date": "2026-12-01", "indicator": "AOD", "value": "0.41", "source": "mosdac-ocm3"})
    assert r == {"ward_id": 4, "day": date(2026, 12, 1), "indicator": "aod", "value": 0.41, "source": "mosdac-ocm3"}
    for bad in ({"ward_id": "x", "date": "2026-12-01", "indicator": "aod", "value": "1"},
                {"ward_id": "1", "date": "2026-12-01", "indicator": "pm25", "value": "1"},
                {"ward_id": "1", "date": "2026-12-01", "indicator": "aod", "value": "nan"}):
        with pytest.raises(ValueError):
            E.parse_remote_row(bad)


# ------------------------------------------------------------------ API

@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.commit()
    s.close()
    with TestClient(app) as c:
        yield c


def auth(user):
    s = SessionLocal()
    try:
        return {"Authorization": f"Bearer {make_token(s.get(m.User, user))}"}
    finally:
        s.close()


def test_page_and_roles(client):
    r = client.get("/environment")
    assert r.status_code == 200 and "env_ward.js" in r.text
    assert client.get("/api/env/ward-dashboard?demo=1").status_code == 401
    assert client.get("/api/env/ward-dashboard?demo=1", headers=auth("ew_surv")).status_code == 403


def test_demo_dashboard_for_ward_member(client):
    r = client.get("/api/env/ward-dashboard?demo=1&days=30", headers=auth("ew_ward"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["demo"] and len(d["wards"]) == 16 and d["period"]["days"] == 30
    assert all(len(s) <= 30 for s in d["series"].values())
    one = client.get("/api/env/ward-dashboard?demo=1&days=30&ward=6", headers=auth("ew_ward")).json()
    assert [w["ward_id"] for w in one["wards"]] == [6] and list(one["series"]) == ["6"]


def test_real_empty_offers_sample_data(client):
    d = client.get("/api/env/ward-dashboard", headers=auth("ew_admin")).json()
    assert d["demo"] is False and d["offer_demo"] is True and d["feeds"]["air"] is True


def test_sources_lists_satellite_public_and_field(client):
    d = client.get("/api/env/sources", headers=auth("ew_ward")).json()
    providers = " ".join(x["provider"] for x in d["remote"])
    assert "MOSDAC" in providers and "Sentinel-5P" in providers
    assert any("CAAQMS" in x["system"] for x in d["public_ground"])
    assert any("PM2.5" in x["item"] for x in d["field"]) and any("cooking" in x["item"].lower() for x in d["field"])
    assert all(x["ward_scale"] in ("yes", "partial", "no") for x in d["remote"])


def test_remote_csv_upload_and_use(client):
    csv_text = ("ward_id,date,indicator,value,source\n"
                f"7,{TODAY.isoformat()},aod,0.52,mosdac-ocm3\n"
                f"7,{TODAY.isoformat()},ndvi,0.41,sentinel-2\n"
                "7,2026-12-01,bogus,1,x\n")
    files = {"file": ("rs.csv", csv_text.encode(), "text/csv")}
    assert client.post("/api/env/remote/csv", files=files, headers=auth("ew_ward")).status_code == 403
    r = client.post("/api/env/remote/csv", files=files, headers=auth("ew_sci"))
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 2 and r.json()["error_count"] == 1
    again = client.post("/api/env/remote/csv", files=files, headers=auth("ew_sci")).json()
    assert again["added"] == 0 and again["updated"] == 2
