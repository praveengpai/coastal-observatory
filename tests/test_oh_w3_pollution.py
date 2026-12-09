"""E10 pollution and land use (docs/OH_W3_POLLUTION.md)."""
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_w3_pollution.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import w3_pollution as w  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.w3_pollution_tables import OhW3Waste  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("pl_admin", "admin"), ("pl_ward", "ward"), ("pl_sci", "scientist"), ("pl_dso", "dso"), ("pl_asha", "asha"), ("pl_cit", "citizen")]
P = "/api/oh/pollution"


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


def csv_file(text):
    return {"file": ("x.csv", text.encode(), "text/csv")}


# ------------------------------------------------------------------ AQI maths

def test_breakpoints():
    assert w.sub_index("pm25", 30) == 50
    assert w.sub_index("pm25", 60) == 100
    assert w.sub_index("pm25", 45) == 75            # halfway through the Satisfactory band
    assert w.sub_index("pm10", 250) == 200
    assert w.sub_index("no2", 400) == 400
    assert w.sub_index("co", 2) == 100
    assert w.sub_index("pm25", 9999) == 500
    assert w.sub_index("pm25", None) is None
    assert w.category(50) == "Good" and w.category(201) == "Poor" and w.category(450) == "Severe"


def test_aqi_is_max_and_needs_pm():
    r = w.aqi_of({"pm25": 60, "pm10": 100, "no2": 180})
    assert r["aqi"] == 200 and r["category"] == "Moderate" and r["complete"] is True
    r = w.aqi_of({"pm25": 150})
    assert r["aqi"] == 323 and r["category"] == "Very Poor"
    assert r["complete"] is False
    assert w.aqi_of({"no2": 100, "so2": 10, "o3": 20})["aqi"] is None


# ------------------------------------------------------------------ roles and empty states

def test_empty_states_and_roles(client):
    for tab in ("air", "waste", "events", "land", "burden", "summary"):
        r = client.get(f"{P}/{tab}", headers=auth("pl_dso"))
        assert r.status_code == 200, tab
    assert "No pollution or land-use data" in client.get(f"{P}/summary", headers=auth("pl_dso")).json()["headline"]
    assert client.get(f"{P}/air", headers=auth("pl_asha")).status_code == 403
    assert client.get(f"{P}/air").status_code == 401
    assert client.get(f"{P}/air", headers=auth("pl_cit")).status_code == 403
    assert client.get("/oh/pollution").status_code == 200
    body = {"ward_id": 5, "kind": "plastic"}
    assert client.post(f"{P}/waste", json=body, headers=auth("pl_dso")).status_code == 403


def test_demo_shape_and_no_writes(client):
    for tab in ("air", "waste", "events", "land", "burden", "summary"):
        real = client.get(f"{P}/{tab}", headers=auth("pl_admin")).json()
        demo = client.get(f"{P}/{tab}?demo=1", headers=auth("pl_admin")).json()
        assert demo["demo"] is True and set(real) - {"headline"} <= set(demo), tab
    d = client.get(f"{P}/summary?demo=1", headers=auth("pl_admin")).json()
    assert d["signals"] and d["cards"]["wards_scored"] >= 3
    assert client.get(f"{P}/burden?demo=1", headers=auth("pl_admin")).json()["wards"][0]["level"] in w.LEVELS
    s = SessionLocal()
    try:
        assert s.query(OhSignal).filter(OhSignal.source_module == "E10").count() == 0
    finally:
        s.close()


# ------------------------------------------------------------------ air

def test_air_csv_and_two_day_signal(client):
    d1, d2, d3 = [(date.today() - timedelta(days=n)).isoformat() for n in (2, 1, 0)]
    one_day = f"station,datetime,pm2.5,pm10,ward\nSt One,{d3}T00:05:00,40,60,4\nSt One,{d2}T00:05:00,20,30,4\n"
    res = client.post(f"{P}/air/csv", files=csv_file(one_day), headers=auth("pl_ward")).json()
    assert res["ok"] == 2 and res["signals"] == 0
    bad = f"station,datetime,pm2.5\n,{d3}T00:05:00,40\nS,notadate,3\nS,{d3}T00:05:00,\n"
    res = client.post(f"{P}/air/csv", files=csv_file(bad), headers=auth("pl_ward")).json()
    assert res["ok"] == 0 and res["rejected"] == 3
    poor = f"station,datetime,pm2.5,pm10,no2,ward\nSt Two,{d2}T00:05:00,150,200,50,9\nSt Two,{d3}T00:05:00,160,220,50,9\n"
    res = client.post(f"{P}/air/csv", files=csv_file(poor), headers=auth("pl_ward")).json()
    assert res["ok"] == 2 and res["signals"] == 1
    client.post(f"{P}/air/csv", files=csv_file(poor), headers=auth("pl_ward"))     # same rows again: no duplicate signal
    s = SessionLocal()
    try:
        sigs = s.query(OhSignal).filter_by(source_module="E10", kind="air_quality_poor").all()
        assert len(sigs) == 1 and sigs[0].pillar == "environment" and sigs[0].ward_id == 9
    finally:
        s.close()
    a = client.get(f"{P}/air", headers=auth("pl_dso")).json()
    assert {r["station"] for r in a["daily"]} == {"St One", "St Two"} and len(a["signals"]) == 1
    assert client.post(f"{P}/air", json=[{"station": "S", "observed_at": f"{d3}T00:10:00", "pm25": 20}], headers=auth("pl_sci")).json()["ok"] == 1
    assert client.post(f"{P}/air/fetch", headers=auth("pl_admin")).json()["enabled"] is False
    assert client.post(f"{P}/air/csv", files=csv_file(poor), headers=auth("pl_dso")).status_code == 403


# ------------------------------------------------------------------ waste

def test_waste_signal_clear_and_suppress(client):
    r = client.post(f"{P}/waste", json={"ward_id": 5, "kind": "plastic", "size": "large", "burning": True}, headers=auth("pl_ward")).json()
    assert r["signals"] == 0
    r = client.post(f"{P}/waste", json={"ward_id": 5, "kind": "biomedical", "near_water": True}, headers=auth("pl_ward")).json()
    assert r["signals"] == 1
    bio = r["id"]
    client.post(f"{P}/waste", json={"ward_id": 5, "kind": "carcass", "near_water": True}, headers=auth("pl_ward"))
    assert client.post(f"{P}/waste", json={"ward_id": 5, "kind": "weird"}, headers=auth("pl_ward")).status_code == 422
    s = SessionLocal()
    try:
        sev = {x.kind: x.severity for x in s.query(OhSignal).filter_by(source_module="E10", ward_id=5)}
        assert sev == {"biomedical_dump_near_water": "alert", "carcass_dump_near_water": "warning"}
    finally:
        s.close()
    w_ = client.get(f"{P}/waste", headers=auth("pl_dso")).json()
    h = w_["hotspots"][0]
    assert h["ward_id"] == 5 and h["level"] in ("warning", "alert") and h["open"] is None      # 3 open reports hidden for dso
    assert client.get(f"{P}/waste", headers=auth("pl_admin")).json()["hotspots"][0]["open"] == 3
    assert "reported_by" not in w_["reports"][0]
    assert client.post(f"{P}/waste/{bio}/clear", json={"cleared_by": "hks"}, headers=auth("pl_ward")).status_code == 200
    s = SessionLocal()
    try:
        row = s.get(OhW3Waste, bio)
        assert row.status == "cleared" and row.cleared_by == "hks" and row.cleared_on == date.today()
    finally:
        s.close()
    assert client.post(f"{P}/waste/9999/clear", json={}, headers=auth("pl_ward")).status_code == 404


def test_waste_points():
    today = date.today()
    base = {"kind": "plastic", "size": "small", "near_water": False, "burning": False, "reported_on": today}
    assert w.waste_points(base, today) == 1
    assert w.waste_points({**base, "kind": "biomedical", "near_water": True, "burning": True, "size": "large"}, today) == 1 + 6 + 2 + 3 + 3


# ------------------------------------------------------------------ events and land

def test_events_and_litter(client):
    h = auth("pl_sci")
    assert client.post(f"{P}/events", json={"kind": "beach_litter", "ward_id": 5}, headers=h).status_code == 422
    ok = {"kind": "beach_litter", "ward_id": 5, "litter_category": "plastic", "litter_count": 300, "transect_m": 50}
    assert client.post(f"{P}/events", json=ok, headers=h).status_code == 200
    assert client.post(f"{P}/events", json={"kind": "oil_spill", "ward_id": 5, "severity": "major"}, headers=h).status_code == 200
    assert client.post(f"{P}/events", json={"kind": "oil_spill", "event_date": "2999-01-01"}, headers=h).status_code == 422
    ev = client.get(f"{P}/events", headers=auth("pl_dso")).json()
    assert {e["kind"]: e["per_100m"] for e in ev["events"]}["beach_litter"] == 600.0


def test_land_change_flag_and_csv(client):
    text = "ward_id,year,mangrove,wetland,built-up,agriculture,aquaculture,water\n5,2018,12,5,20,30,5,20\n5,2024,8,5,26,28,8,20\n6,2018,10,5,20,30,5,20\n6,2024,10,5,20,30,5,20\n7,2024,60,50,10,0,0,0\n"
    res = client.post(f"{P}/land/csv", files=csv_file(text), headers=auth("pl_sci")).json()
    assert res["ok"] == 4 and res["rejected"] == 1            # ward 7 shares add up to 120
    ch = {c["ward_id"]: c for c in client.get(f"{P}/land", headers=auth("pl_dso")).json()["changes"]}
    assert ch[5]["mangrove_flag"] is True and ch[5]["delta"]["mangrove"] == -4 and ch[5]["mangrove_loss_pct"] == 33.3
    assert ch[6]["mangrove_flag"] is False
    assert client.post(f"{P}/land", json={"ward_id": 6, "year": 2020, "mangrove": 10}, headers=auth("pl_ward")).status_code == 200
    assert client.post(f"{P}/land", json={"ward_id": 6, "year": 2021, "mangrove": 90, "builtup": 20}, headers=auth("pl_ward")).status_code == 422


def test_burden(client):
    b = {r["ward_id"]: r for r in client.get(f"{P}/burden", headers=auth("pl_admin")).json()["wards"]}
    assert b[5]["level"] in ("watch", "warning", "alert") and 0 < b[5]["score"] <= 100
    assert set(b[5]["parts"]) == {"air", "waste", "water", "land"}
    assert b[9]["parts"]["air"] >= 17 and "waste" in b[9]["missing"]
    assert client.post(f"{P}/rules/run", headers=auth("pl_admin")).status_code == 200
    assert client.post(f"{P}/rules/run", headers=auth("pl_asha")).status_code == 403
