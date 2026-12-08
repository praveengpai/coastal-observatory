"""ASHA roster upload, mode=replace (authoritative roster for the wards in the file).

The Edavanakkad correction, with fictional people only:
  old roster (maybe uploaded):  asha04 = Person Y (wards 4 + 6), asha05 = Person X (ward 5), ward 5 "Panchayath"
  corrected roster (replace):   asha04 = Person X (ward 4), asha05 = Person Z (ward 5, "Panchayat"),
                                asha06 = Person Y (ward 6)
Scenario A uploads the old roster first, then the corrected one; scenario B uploads only the corrected one.
Both must end in the same state."""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_replace.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.ext_devices import DeviceSession  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GeoLsgi, GeoWard, User  # noqa: E402
from app.onboarding_core import seed_edavanakkad  # noqa: E402
from app.onboarding_models import AshaProfile, AshaWard, AshaWardHistory, GeoChangeLog  # noqa: E402
from app.security import verify_password  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
PX, PY, PZ = "9847071001", "9847071002", "9847071003"         # fictional phones
X, Y, Z = "Test Person X", "Test Person Y", "Test Person Z"     # fictional names
HEAD = "lsgd_code,ward_no,ward_name,asha_name,asha_phone,role,username,password\n"
OLD = HEAD + (f"G07036,4,FHC,{Y},{PY},primary,asha04,oldpass0404\n"
              f"G07036,6,Thamaravattom,{Y},{PY},primary,asha04,oldpass0404\n"
              f"G07036,5,Panchayath,{X},{PX},primary,asha05,oldpass0505\n")
NEW = HEAD + (f"G07036,4,FHC,{X},{PX},primary,asha04,newpass0004\n"
              f"G07036,5,Panchayat,{Z},{PZ},primary,asha05,newpass0005\n"
              f"G07036,6,Thamaravattom,{Y},{PY},primary,asha06,newpass0006\n")
RESULTS = {}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def fresh(client):
    """Empty demo database + Edavanakkad's 16 wards; returns a coordinator header."""
    seed_demo.main(reset=True)
    db = SessionLocal()
    try:
        seed_edavanakkad(db)
    finally:
        db.close()
    return login(client, "coordinator", PW)


def login(client, user, password, remember=None):
    body = {"username": user, "password": password}
    if remember is not None:
        body["remember"] = remember
    r = client.post("/api/auth/login", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def upload(client, h, text, mode=None, as_form=False):
    files = {"file": ("roster.csv", text.encode("utf-8"), "text/csv")}
    if mode and as_form:
        return client.post("/api/onboarding/asha/upload", headers=h, files=files, data={"mode": mode})
    url = "/api/onboarding/asha/upload" + (f"?mode={mode}" if mode else "")
    return client.post(url, headers=h, files=files)


def state(wards=(4, 5, 6)) -> dict:
    """Ward 4-6 assignments, names, phones and ward names: the part both scenarios must agree on."""
    db = SessionLocal()
    try:
        l = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="036").one()
        out = {}
        for n in wards:
            w = db.query(GeoWard).filter_by(lsgi_id=l.id, ward_no=f"{n:03d}").one()
            people = []
            for a in db.query(AshaWard).filter_by(ward_id=w.id).order_by(AshaWard.username):
                u, prof = db.get(User, a.username), db.get(AshaProfile, a.username)
                people.append((a.username, a.role, u.full_name, prof.phone, u.active))
            out[n] = {"name": w.name_en, "ashas": people}
        out["phones"] = sorted((p.phone, p.username) for p in db.query(AshaProfile)
                               if p.phone in (PX, PY, PZ))
        out["active_asha_users"] = sorted(u.username for u in db.query(User).filter_by(role="asha", active=True)
                                          if u.username.startswith("asha0"))
        return out
    finally:
        db.close()


EXPECTED = {
    4: {"name": "FHC", "ashas": [("asha04", "primary", X, PX, True)]},
    5: {"name": "Panchayat", "ashas": [("asha05", "primary", Z, PZ, True)]},
    6: {"name": "Thamaravattom", "ashas": [("asha06", "primary", Y, PY, True)]},
    "phones": sorted([(PX, "asha04"), (PZ, "asha05"), (PY, "asha06")]),
    "active_asha_users": ["asha04", "asha05", "asha06"],
}


def check_passwords():
    for u, pw in (("asha04", "newpass0004"), ("asha05", "newpass0005"), ("asha06", "newpass0006")):
        db = SessionLocal()
        try:
            user = db.get(User, u)
            assert verify_password(pw, user.password_hash), u
            assert user.failed_logins == 0
        finally:
            db.close()


def test_scenario_a_old_roster_then_replace(client):
    h = fresh(client)
    out = upload(client, h, OLD).json()
    assert out["accounts_created"] == 2 and out["assignments"] == 3 and not out["errors"]
    assert "mode" not in out                           # default (add) response is unchanged
    old = state()
    assert old[5]["name"] == "Panchayath" and [a[0] for a in old[6]["ashas"]] == ["asha04"]
    # the old ward-4/6 person signs in on her phone ("keep me signed in"), and fails a login once
    tok = login(client, "asha04", "oldpass0404", remember=True)
    assert client.get("/api/my/households", headers=tok).status_code == 200
    assert client.post("/api/auth/login", json={"username": "asha04", "password": "wrong-password"}).status_code == 401

    r = upload(client, h, NEW, mode="replace", as_form=True)     # the web page sends mode as a form field
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["mode"] == "replace" and out["applied"] is True and not out["errors"]
    assert out["accounts_created"] == 1 and out["assignments"] == 3
    assert out["assignments_added"] == 1                             # asha06 -> ward 6 (asha04/4, asha05/5 kept)
    assert out["assignments_ended"] == [{"username": "asha04", "ward_no": "006", "role": "primary"}]
    assert sorted(out["person_changed"]) == ["asha04", "asha05"]
    assert sorted(out["passwords_reset"]) == ["asha04", "asha05"]
    assert sorted(u["username"] for u in out["users_renamed"]) == ["asha04", "asha05"]
    assert sorted(out["users_rephoned"]) == ["asha04", "asha05"]
    assert out["phones_cleared_from"] == ["asha05"]                  # X's phone moved from asha05 to asha04
    assert out["sessions_revoked"] >= 1 and out["deactivated"] == []
    assert out["wards_renamed"] == [{"ward_no": "005", "from": "Panchayath", "to": "Panchayat"}]
    assert [c["username"] for c in out["credentials"]] == ["asha06"]   # passwords came from the file
    assert sorted(w["ward_no"] for w in out["wards"]) == ["004", "005", "006"]

    assert state() == EXPECTED
    check_passwords()
    # the old holder of asha04 is signed out everywhere, and her old password no longer works
    assert client.get("/api/my/households", headers=tok).status_code == 401
    db = SessionLocal()
    try:
        assert db.query(DeviceSession).filter_by(username="asha04").filter(
            DeviceSession.revoked_at.is_(None)).count() == 0
        hist = [(x.username, x.ended_reason) for x in db.query(AshaWardHistory)]
        assert ("asha04", "replaced") in hist
        actions = [c.action for c in db.query(GeoChangeLog)]
        assert {"asha_removed", "asha_person_changed", "asha_phone_moved", "ward_edit"} <= set(actions)
    finally:
        db.close()
    assert client.post("/api/auth/login", json={"username": "asha04", "password": "oldpass0404"}).status_code == 401
    assert client.get("/api/my/households", headers=login(client, "asha04", "newpass0004")).status_code == 200

    # re-uploading the same corrected file changes nothing more
    again = upload(client, h, NEW, mode="replace").json()
    assert again["applied"] and again["assignments_added"] == 0 and again["assignments_ended"] == []
    assert again["person_changed"] == [] and again["sessions_revoked"] == 0 and again["wards_renamed"] == []
    assert state() == EXPECTED
    RESULTS["A"] = state()


def test_scenario_b_only_the_corrected_roster(client):
    h = fresh(client)
    # the live site had ward 5 seeded as "Panchayath" (wards CSV); no roster uploaded yet
    lid = next(l["id"] for l in client.get("/api/onboarding/lsgi", headers=h).json()["lsgis"]
               if l["lsgd_code"] == "G07036")
    r = client.post(f"/api/onboarding/lsgi/{lid}/wards/upload", headers=h,
                    files={"file": ("w.csv", b"ward_no,ward_name_en\n4,FHC\n5,Panchayath\n6,Thamaravattom\n",
                                    "text/csv")})
    assert r.status_code == 200 and r.json()["wards_updated"] == 3
    out = upload(client, h, NEW, mode="replace").json()
    assert out["applied"] and not out["errors"] and out["accounts_created"] == 3
    assert out["assignments_ended"] == [] and out["deactivated"] == [] and out["person_changed"] == []
    assert out["wards_renamed"] == [{"ward_no": "005", "from": "Panchayath", "to": "Panchayat"}]
    assert state() == EXPECTED
    check_passwords()
    assert RESULTS.get("A") in (None, state())         # same end state as scenario A


def test_replace_deactivates_ashas_left_without_a_ward_and_is_all_or_nothing(client):
    h = fresh(client)
    upload(client, h, HEAD + f"G07036,7,High School,{Y},{PY},primary,asha07,pass070707\n"
                              f"G07036,7,High School,{X},{PX},backup,asha07b,pass070707\n")
    tok = login(client, "asha07b", "pass070707", remember=True)
    # a file with a bad row changes nothing
    bad = upload(client, h, HEAD + f"G07036,7,High School,{Y},{PY},primary,asha07,pass070707\n"
                                   f"G07036,8,Aniyil,{Z},12345,primary,asha08,pass080808\n", mode="replace").json()
    assert bad["applied"] is False and bad["errors"][0]["field"] == "asha_phone" and bad["credentials"] == []
    assert len(state((7,))[7]["ashas"]) == 2
    # the same phone for two usernames is refused
    dup = upload(client, h, HEAD + f"G07036,7,,{Y},{PY},primary,asha07,pass070707\n"
                                   f"G07036,8,,{Y},{PY},primary,asha08,pass080808\n", mode="replace").json()
    assert dup["applied"] is False and dup["errors"][0]["row"] == 3
    # replace ward 7 with only asha07: asha07b has no ward left -> deactivated (kept, not deleted), signed out
    out = upload(client, h, HEAD + f"G07036,7,,{Y},{PY},primary,asha07,pass070707\n", mode="replace").json()
    assert out["applied"] and out["deactivated"] == ["asha07b"]
    assert out["assignments_ended"] == [{"username": "asha07b", "ward_no": "007", "role": "backup"}]
    u = SessionLocal().get(User, "asha07b")
    assert u is not None and u.active is False
    assert client.get("/api/my/households", headers=tok).status_code == 401
    # other wards are untouched by a replace that does not name them; a bad mode is refused
    assert upload(client, h, HEAD, mode="merge").status_code == 422
