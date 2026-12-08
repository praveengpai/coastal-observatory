"""Onboarding (Wave 2): LSGD codes, Edavanakkad seed, ward CSV, ASHA roster and accounts, ward-based ASHA access,
custom fields, camp registry. Tests run in file order and build one story on a fresh demo database."""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Camp, GeoLsgi, GeoWard, User, WardContact  # noqa: E402
from app.onboarding_core import OnboardingError, lsgd_to_lsgi, seed_edavanakkad  # noqa: E402
from app.onboarding_models import AshaProfile, AshaWard, CustomValue, OnbLsgi  # noqa: E402
from app.security import verify_password  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
LAKSHMI, MARY = "9847000001", "9847000002"
STATE = {}


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    with TestClient(app) as c:
        yield c


_tokens = {}


def H(client, user, password=PW, fresh=False):
    if fresh or user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": password})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


def upload(client, url, user, text, name="f.csv"):
    return client.post(url, headers=H(client, user), files={"file": (name, text.encode("utf-8"), "text/csv")})


def db_get(model, key):
    db = SessionLocal()
    try:
        return db.get(model, key)
    finally:
        db.close()


def edavanakkad_ward(no):
    db = SessionLocal()
    try:
        l = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="036").one()
        return db.query(GeoWard).filter_by(lsgi_id=l.id, ward_no=f"{no:03d}").one()
    finally:
        db.close()


# ------------------------------------------------------------------ LSGD codes

def test_lsgd_code_conversion():
    g = lsgd_to_lsgi("G07036")
    assert (g["district"], g["lsgi_no"], g["lsgi_type"]) == ("07", "036", "gp")
    assert lsgd_to_lsgi("m07005")["lsgi_no"] == "805"
    assert lsgd_to_lsgi("M-07-005")["lsgi_type"] == "municipality"
    c = lsgd_to_lsgi("C07001")
    assert (c["lsgi_no"], c["lsgi_type"]) == ("901", "corporation")
    # ranges that would collide are refused
    for bad in ("G07800", "G07950", "M07100", "C07100", "G15001", "G07000", "X07001", "G7036", "G070361"):
        with pytest.raises(OnboardingError):
            lsgd_to_lsgi(bad)
    # municipality and corporation numbers never meet panchayat numbers
    assert {lsgd_to_lsgi(f"M07{n:03d}")["lsgi_no"] for n in range(1, 100)}.isdisjoint(
        {lsgd_to_lsgi(f"C07{n:03d}")["lsgi_no"] for n in range(1, 100)})


def test_lsgi_api_and_collisions(client):
    h = H(client, "coordinator")
    assert client.get("/api/onboarding/lsgd/G07036", headers=h).json()["lsgi_no"] == "036"
    assert client.get("/api/onboarding/lsgd/G07900", headers=h).status_code == 422
    r = client.post("/api/onboarding/lsgi", headers=h, json={"lsgd_code": "M07005", "name_en": "Test Municipality"})
    assert r.status_code == 200 and r.json()["action"] == "created" and r.json()["lsgi_no"] == "805"
    # a panchayat-type LSGI 07-901 added earlier through the geography CSV (no LSGD code)
    csv_text = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
                "07,901,gp,Old test LSGI,,,1,W1,\n07,037,gp,Neighbour GP,,,,,\n")
    assert upload(client, "/api/geo/upload", "coordinator", csv_text).status_code == 200
    r = client.post("/api/onboarding/lsgi", headers=h, json={"lsgd_code": "C07001", "name_en": "Kochi Corporation"})
    assert r.status_code == 409 and "Old test LSGI" in r.json()["detail"]
    # same type, no code yet: adopted (the geography CSV row is the same place)
    r = client.post("/api/onboarding/lsgi", headers=h, json={"lsgd_code": "G07037", "name_en": ""})
    assert r.status_code == 200 and r.json()["action"] == "adopted" and r.json()["name_en"] == "Neighbour GP"
    # an LSGI number already tied to another LSGD code
    db = SessionLocal()
    try:
        l = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="805").one()
        db.get(OnbLsgi, l.id).lsgd_code = "M07099"     # simulate a mistyped earlier entry
        db.commit()
    finally:
        db.close()
    r = client.post("/api/onboarding/lsgi", headers=h, json={"lsgd_code": "M07005", "name_en": "Again"})
    assert r.status_code == 409 and "M07099" in r.json()["detail"]
    assert client.post("/api/onboarding/lsgi", headers=H(client, "asha"),
                       json={"lsgd_code": "G07038", "name_en": "X"}).status_code == 403


def test_seed_edavanakkad_idempotent(client):
    db = SessionLocal()
    try:
        first = seed_edavanakkad(db)
        again = seed_edavanakkad(db)
    finally:
        db.close()
    assert first["lsgi"] == "created" and first["wards_added"] == 16
    assert (first["district"], first["lsgi_no"]) == ("07", "036")
    assert again["wards_added"] == 0 and again["lsgi"] == "updated"
    assert first["camp"] == "created" and again["camp"] == "exists"
    camp = db_get(Camp, "C-07-261213-1")             # station imports need this row
    assert camp.name == "Vypin health camp" and str(camp.camp_date) == "2026-12-13"
    listed = client.get("/api/onboarding/camps", headers=H(client, "coordinator")).json()
    seeded = next(c for c in listed if c["camp_id"] == "C-07-261213-1")
    assert (seeded["venue"], seeded["start_time"], seeded["end_time"], seeded["reg_close"]) == \
        ("SP Sabha LP School, Edavanakkad", "09:00", "14:00", "12:30")
    assert seeded["lsgis"][0]["lsgd_code"] == "G07036"
    from tools import seed_edavanakkad as tool
    assert tool.main()["wards_added"] == 0
    lsgis = client.get("/api/onboarding/lsgi", headers=H(client, "coordinator")).json()["lsgis"]
    e = next(l for l in lsgis if l["lsgd_code"] == "G07036")
    assert [w["ward_no"] for w in e["wards"]] == [f"{n:03d}" for n in range(1, 17)]
    assert all(w["name_en"] == "" for w in e["wards"])
    STATE["lsgi_id"] = e["id"]


# ------------------------------------------------------------------ custom fields

def test_custom_fields_in_schema_and_templates(client):
    h = H(client, "coordinator")
    r = client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "ward", "key": "booth_no", "label_en": "Polling booth", "label_ml": "ബൂത്ത്", "type": "number"})
    assert r.status_code == 200, r.text
    r = client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "asha", "key": "training_batch", "label_en": "Training batch", "type": "select",
        "options": ["A", "B"]})
    assert r.status_code == 200
    STATE["asha_field"] = r.json()["id"]
    assert client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "asha", "key": "training_batch", "label_en": "dup"}).status_code == 409
    assert client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "ward", "key": "ward_no", "label_en": "clash"}).status_code == 409
    assert client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "camp", "key": "pick", "label_en": "Pick", "type": "select"}).status_code == 422
    assert client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "nope", "key": "abc", "label_en": "x"}).status_code == 422
    t = client.get("/api/onboarding/templates/asha_roster.csv", headers=h)
    assert t.status_code == 200 and "text/csv" in t.headers["content-type"]
    assert t.text.lstrip("﻿").splitlines()[0] == \
        "lsgd_code,ward_no,ward_name,asha_name,asha_phone,role,training_batch"
    assert client.get("/api/onboarding/templates/wards.csv", headers=h).text.lstrip("﻿").startswith(
        "ward_no,ward_name_en,ward_name_ml,site_code,booth_no")
    schema = client.get("/api/onboarding/schema/asha", headers=h).json()["fields"]
    tb = next(f for f in schema if f["key"] == "training_batch")
    assert tb["custom"] and tb["options"] == ["A", "B"]
    # a temporary household field: deactivated, it leaves the form and the template
    r = client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "household", "key": "temp_q", "label_en": "Temp"})
    fid = r.json()["id"]
    assert "temp_q" in client.get("/api/onboarding/templates/household_custom.csv", headers=h).text
    assert client.post(f"/api/onboarding/custom-fields/{fid}/deactivate", headers=h).json()["active"] is False
    assert "temp_q" not in client.get("/api/onboarding/templates/household_custom.csv", headers=h).text
    assert all(f["key"] != "temp_q" for f in client.get("/api/onboarding/schema/household", headers=h).json()["fields"])
    assert client.get("/api/onboarding/schema/asha", headers=H(client, "asha")).status_code == 403


# ------------------------------------------------------------------ wards

def test_ward_csv_upload(client):
    lid = STATE["lsgi_id"]
    text = ("ward_no,ward_name_en,ward_name_ml,site_code,booth_no\n"
            "1,Edavanakkad North,എടവനക്കാട് വടക്ക്,DMA,12\n"
            "3,Nayarambalam Road,,DMA,\n"
            "abc,Bad,,,\n"
            "4,Unknown site,,ZZZ,\n"
            "5,Bad booth,,,twelve\n"
            "17,New ward 17,,,\n")
    r = upload(client, f"/api/onboarding/lsgi/{lid}/wards/upload", "coordinator", text)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["wards_added"] == 1 and out["wards_updated"] == 2
    assert sorted(e["row"] for e in out["errors"]) == [4, 5, 6]
    assert {e["field"] for e in out["errors"]} == {"ward_no", "site_code", "booth_no"}
    w1 = edavanakkad_ward(1)
    assert (w1.name_en, w1.name_ml, w1.site_code) == ("Edavanakkad North", "എടവനക്കാട് വടക്ക്", "DMA")
    assert edavanakkad_ward(4).name_en == ""          # failed row changed nothing
    db = SessionLocal()
    try:
        assert db.query(CustomValue).filter_by(entity="ward", entity_id=str(w1.id), key="booth_no").one().value == "12"
    finally:
        db.close()
    # single ward by form; blank names never wipe filled ones
    r = client.post(f"/api/onboarding/lsgi/{lid}/wards", headers=H(client, "coordinator"),
                    json={"ward_no": "1", "name_en": "", "custom": {"booth_no": "13"}})
    assert r.status_code == 200 and r.json()["name_en"] == "Edavanakkad North" and r.json()["custom"]["booth_no"] == "13"
    missing = upload(client, f"/api/onboarding/lsgi/{lid}/wards/upload", "coordinator", "name\nx\n")
    assert missing.status_code == 422


# ------------------------------------------------------------------ ASHA roster

ROSTER = ("lsgd_code,ward_no,ward_name,asha_name,asha_phone,role,training_batch\n"
          f"G07036,1,,Lakshmi K,+91 {LAKSHMI},primary,A\n"
          f"G07036,1,,Mary P,{MARY},backup,B\n"
          f"G07036,2,Edavanakkad Central,Lakshmi K,0{LAKSHMI},primary,\n"
          "G07036,2,,No Phone,12345,primary,\n"
          "G07036,40,,Far Ward,9847000009,primary,\n"
          "G07036,3,,Bad Batch,9847000010,primary,Z\n"
          "G07036,3,,Odd Role,9847000011,helper,\n")


def test_asha_roster_creates_accounts_once(client):
    r = upload(client, "/api/onboarding/asha/upload", "coordinator", ROSTER)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["accounts_created"] == 2 and out["assignments"] == 3
    assert sorted((e["row"], e["field"]) for e in out["errors"]) == [
        (5, "asha_phone"), (6, "ward_no"), (7, "training_batch"), (8, "role")]
    creds = {c["username"]: c["initial_password"] for c in out["credentials"]}
    assert set(creds) == {f"asha{LAKSHMI}", f"asha{MARY}"}
    STATE["creds"] = creds
    for username, pw in creds.items():
        u = db_get(User, username)
        assert u.role == "asha" and pw not in u.password_hash and u.password_hash.startswith("pbkdf2_sha256$")
        assert verify_password(pw, u.password_hash)
        assert db_get(AshaProfile, username).must_change_password is True
    assert db_get(User, f"asha{LAKSHMI}").sites == "DMA"     # ward 1 site; ward 2 has none
    assert edavanakkad_ward(2).name_en == "Edavanakkad Central"
    db = SessionLocal()
    try:
        w1, w2 = edavanakkad_ward(1).id, edavanakkad_ward(2).id
        got = {(a.username, a.ward_id, a.role) for a in db.query(AshaWard)}
        assert got == {(f"asha{LAKSHMI}", w1, "primary"), (f"asha{MARY}", w1, "backup"),
                       (f"asha{LAKSHMI}", w2, "primary")}
        assert db.get(WardContact, w1) is None          # ASHA phones are not published by default
    finally:
        db.close()
    # uploading again: no new accounts, no passwords shown again
    again = upload(client, "/api/onboarding/asha/upload", "coordinator", ROSTER).json()
    assert again["accounts_created"] == 0 and again["credentials"] == [] and again["accounts_updated"] == 2
    roster = client.get("/api/onboarding/asha", headers=H(client, "coordinator")).json()
    assert len(roster) == 3 and {x["phone"] for x in roster} == {LAKSHMI, MARY}
    assert next(x for x in roster if x["username"] == f"asha{MARY}")["custom"] == {"training_batch": "B"}
    assert upload(client, "/api/onboarding/asha/upload", "asha", ROSTER).status_code == 403


def test_asha_phone_published_only_when_allowed(client):
    h = H(client, "coordinator")
    w1 = edavanakkad_ward(1).id
    r = client.post(f"/api/onboarding/wards/{w1}/asha-public", headers=h, json={"ok": True}).json()
    assert r["asha_name"] == "Lakshmi K" and r["asha_phone"] == LAKSHMI       # the primary, not the backup
    r = client.post(f"/api/onboarding/wards/{w1}/asha-public", headers=h, json={"ok": False}).json()
    assert r["asha_name"] is None and r["asha_phone"] is None


def test_asha_first_login_and_password_change(client):
    user, pw = f"asha{MARY}", STATE["creds"][f"asha{MARY}"]
    h = H(client, user, pw)
    assert client.get("/api/onboarding/account", headers=h).json()["must_change_password"] is True
    assert client.post("/api/onboarding/password", headers=h,
                       json={"old_password": "wrong-password", "new_password": "mary-new-pass-2026"}).status_code == 403
    assert client.post("/api/onboarding/password", headers=h,
                       json={"old_password": pw, "new_password": "mary-new-pass-2026"}).status_code == 200
    assert client.get("/api/onboarding/account", headers=h).json()["must_change_password"] is False
    assert client.post("/api/auth/login", json={"username": user, "password": pw}).status_code == 401
    H(client, user, "mary-new-pass-2026", fresh=True)


# ------------------------------------------------------------------ ward-based access

def test_asha_sees_only_her_wards(client):
    c = H(client, "coordinator")
    codes = {}
    for ward in (1, 3):
        r = client.post("/api/households/batches", headers=c,
                        json={"district": "07", "lsgi_no": "036", "ward_no": ward, "count": 2})
        assert r.status_code == 200 and r.json()["ward_id"] == edavanakkad_ward(ward).id
        codes[ward] = r.json()["first"]
    mary = H(client, f"asha{MARY}")                   # ward 1 (backup) only
    assert client.get(f"/api/hh/{codes[1]}", headers=mary).status_code == 200
    assert client.get(f"/api/hh/{codes[3]}", headers=mary).status_code == 403
    r = client.post(f"/api/hh/{codes[1]}/activate", headers=mary, json={"lat": 10.08, "lon": 76.21, "accuracy_m": 300,
                                                                         "head_name": "Ammini"})
    assert r.status_code == 200, r.text
    assert client.post(f"/api/hh/{codes[3]}/activate", headers=mary, json={}).status_code == 403
    # the coordinator activates ward 3's house: no location yet -> location_pending issue
    assert client.post(f"/api/hh/{codes[3]}/activate", headers=c, json={}).status_code == 200
    assert client.post(f"/api/hh/{codes[3]}/location", headers=mary,
                       json={"lat": 10.0, "lon": 76.2, "accuracy_m": 5}).status_code == 403
    # queues: Mary sees ward 1's issues only; the coordinator sees both
    mine = client.get("/api/queues/gps_poor", headers=mary).json()
    assert [x["ref"] for x in mine] == [codes[1]]
    pend = {x["ref"] for x in client.get("/api/queues/location_pending", headers=mary).json()}
    assert codes[3] not in pend and codes[1] in pend
    allp = {x["ref"] for x in client.get("/api/queues/location_pending", headers=c).json()}
    assert {codes[1], codes[3]} <= allp
    counts = client.get("/api/queues", headers=mary).json()
    assert counts["location_pending"] == 1
    other = next(x for x in client.get("/api/queues/location_pending", headers=c).json() if x["ref"] == codes[3])
    assert client.post(f"/api/queues/{other['id']}", headers=mary, json={"action": "dismiss"}).status_code == 404
    # an ASHA with no roster assignment keeps the earlier (site-based) access: other roles are unchanged
    assert client.get(f"/api/hh/{codes[3]}", headers=H(client, "asha")).status_code == 200
    STATE["codes"] = codes


def test_my_households(client):
    codes = STATE["codes"]
    mary = H(client, f"asha{MARY}")
    out = client.get("/api/my/households", headers=mary).json()
    got = {x["code"]: x for x in out["households"]}
    assert codes[1] in got and codes[3] not in got
    assert len(got) == 2                                  # both ward-1 houses of the batch
    row = got[codes[1]]
    assert row["status"] == "active" and row["location_pending"] is True and row["head_name"] == "Ammini"
    assert "gps_poor" in row["open_issues"] and row["latest_water"] is None
    assert out["summary"]["active"] == 1 and out["must_change_password"] is False
    assert client.get(f"/api/my/households?ward_id={edavanakkad_ward(3).id}", headers=mary).status_code == 403
    lakshmi = H(client, f"asha{LAKSHMI}", STATE["creds"][f"asha{LAKSHMI}"])
    # until the one-time password is changed, only /api/me and the account/password endpoints answer
    assert client.get("/api/my/households", headers=lakshmi).status_code == 403
    assert client.get("/api/onboarding/account", headers=lakshmi).json()["must_change_password"] is True
    assert client.get("/api/me", headers=lakshmi).status_code == 200
    assert client.post("/api/onboarding/password", headers=lakshmi,
                       json={"old_password": STATE["creds"][f"asha{LAKSHMI}"],
                             "new_password": "lakshmi-new-2026"}).status_code == 200
    lk = client.get("/api/my/households", headers=lakshmi).json()
    assert lk["must_change_password"] is False and {w["ward_no"] for w in lk["wards"]} == {"001", "002"}
    none = client.get("/api/my/households", headers=H(client, "asha")).json()
    assert none["households"] == [] and "note" in none
    c = client.get(f"/api/my/households?ward_id={edavanakkad_ward(3).id}", headers=H(client, "coordinator")).json()
    assert {x["code"] for x in c["households"]} >= {codes[3]}
    assert client.get("/api/my/households", headers=H(client, "scientist")).status_code == 403


def test_household_custom_values(client):
    h = H(client, "coordinator")
    client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "household", "key": "has_elder", "label_en": "Elder at home", "type": "yes_no"})
    code = STATE["codes"][1]
    text = f"hh_code,has_elder\n{ids.display_household(code)},yes\nKL-99-999-999-9999-9,1\n{code},maybe\n"
    out = upload(client, "/api/onboarding/households/custom/upload", "coordinator", text).json()
    assert out["saved"] == 1 and sorted(e["row"] for e in out["errors"]) == [3, 4]
    v = client.get(f"/api/onboarding/custom-values/household/{code}", headers=h).json()
    assert v["values"]["has_elder"] == "1"


# ------------------------------------------------------------------ camps

def test_camp_creation(client):
    h = H(client, "coordinator")
    body = {"kind": "camp", "name": "Vypin health camp", "date": "2026-12-13", "venue": "SP Sabha LP School",
            "start_time": "09:00", "end_time": "14:00", "reg_close": "12:30", "lsgd_codes": ["G07036"],
            "ward_nos": ["1", "2", "3"], "site_code": "DMA", "contact_name": "Camp desk",
            "contact_phone": "9847000099"}
    r = client.post("/api/onboarding/camps", headers=h, json=body)
    assert r.status_code == 200, r.text
    camp = r.json()
    # C-07-261213-1 was made by the Edavanakkad seed, so the next one on that day is -2
    assert camp["camp_id"] == "C-07-261213-2" and len(camp["wards"]) == 3 and camp["contact_phone"] == "9847000099"
    row = db_get(Camp, "C-07-261213-2")
    assert row and row.name == "Vypin health camp" and str(row.camp_date) == "2026-12-13" and row.site_code == "DMA"
    assert client.get("/api/onboarding/camps/next-id?date=2026-12-13&district=07",
                      headers=h).json()["camp_id"] == "C-07-261213-3"
    assert client.post("/api/onboarding/camps", headers=h, json=body).json()["camp_id"] == "C-07-261213-3"
    assert client.post("/api/onboarding/camps", headers=h,
                       json={**body, "camp_id": "C-07-261213-1"}).status_code == 409
    assert client.post("/api/onboarding/camps", headers=h, json={**body, "camp_id": "C-08-261213-5"}).status_code == 422
    assert client.post("/api/onboarding/camps", headers=h, json={**body, "reg_close": "15:00"}).status_code == 422
    assert client.post("/api/onboarding/camps", headers=h, json={**body, "start_time": "9am"}).status_code == 422
    assert client.post("/api/onboarding/camps", headers=h, json={**body, "ward_nos": ["40"]}).status_code == 422
    p = client.post("/api/onboarding/camps", headers=h, json={**body, "kind": "project", "name": "Aquadip wave 1"})
    assert p.json()["camp_id"] == "P-07-261213-1" and db_get(Camp, "P-07-261213-1") is None
    # a required camp custom field is enforced from then on
    client.post("/api/onboarding/custom-fields", headers=h, json={
        "entity": "camp", "key": "sponsor", "label_en": "Sponsor", "required": True})
    assert client.post("/api/onboarding/camps", headers=h, json=body).status_code == 422
    r = client.post("/api/onboarding/camps", headers=h, json={**body, "custom": {"sponsor": "MAGICS"}})
    assert r.status_code == 200 and r.json()["custom"] == {"sponsor": "MAGICS"}
    assert any(f["key"] == "sponsor" for f in client.get("/api/onboarding/schema/camp", headers=h).json()["fields"])
    assert len(client.get("/api/onboarding/camps", headers=h).json()) == 5
    assert client.post("/api/onboarding/camps", headers=H(client, "asha"), json=body).status_code == 403


def test_page_served(client):
    r = client.get("/onboarding")
    assert r.status_code == 200 and "onboarding.js" in r.text
    assert client.get("/static/onboarding.js").status_code == 200


def test_asha_roster_with_simple_logins(client):
    csv_text = ("lsgd_code,ward_no,asha_name,asha_phone,role,username,password\n"
                "G07036,5,Simple One,9847000051,primary,Asha05,vypin12345\n"
                "G07036,6,Simple One,9847000051,primary,asha05,vypin12345\n"
                "G07036,7,Short Pw,9847000052,primary,asha07,abc\n"
                "G07036,8,Bad Name,9847000053,primary,asha 08,vypin12346\n")
    out = upload(client, "/api/onboarding/asha/upload", "coordinator", csv_text).json()
    assert out["accounts_created"] == 1 and out["assignments"] == 2
    assert sorted((e["row"], e["field"]) for e in out["errors"]) == [(4, "password"), (5, "username")]
    u = db_get(User, "asha05")
    assert u and verify_password("vypin12345", u.password_hash)
    assert db_get(AshaProfile, "asha05").must_change_password is False
    r = client.post("/api/auth/login", json={"username": "asha05", "password": "vypin12345"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "asha"
