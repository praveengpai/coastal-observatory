"""Geography change management (Wave 2 onboarding): ward edits, delimitation with mapping + dry run, ward review,
ASHA roster edits, history; plus the two small public-page fixes (OTP channels in production, emergency numbers).
One story on a fresh demo database; household codes never change."""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_geo.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app import config, ids, onboarding_geo, otp  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DataIssue, GeoWard, Household, User  # noqa: E402
from app.onboarding_models import AshaWard, AshaWardHistory, GeoChangeLog  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
PHONES = {n: f"98470{n:05d}" for n in range(61001, 61010)}
S = {}


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    with TestClient(app) as c:
        yield c


_tok = {}


def H(client, user, password=PW, fresh=False):
    if fresh or user not in _tok:
        r = client.post("/api/auth/login", json={"username": user, "password": password})
        assert r.status_code == 200, r.text
        _tok[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tok[user]


def asha_login(client, username):
    """First sign-in: change the one-time password, then sign in again."""
    h = H(client, username, S["creds"][username], fresh=True)
    new = "A-new-long-password-2026"
    assert client.post("/api/onboarding/password", headers=h,
                       json={"old_password": S["creds"][username], "new_password": new}).status_code == 200
    return H(client, username, new, fresh=True)


def up(client, url, user, text_, name="f.csv"):
    return client.post(url, headers=H(client, user), files={"file": (name, text_.encode(), "text/csv")})


def q(fn):
    db = SessionLocal()
    try:
        return fn(db)
    finally:
        db.close()


def ward(no, active=True):
    return q(lambda db: db.query(GeoWard).filter_by(lsgi_id=S["lsgi"], ward_no=f"{no:03d}", active=active)
             .order_by(GeoWard.id.desc()).first())


def roster(client, rows, user="coordinator"):
    body = "lsgd_code,ward_no,ward_name,asha_name,asha_phone,role\n" + "\n".join(rows) + "\n"
    r = up(client, "/api/onboarding/asha/upload", user, body)
    assert r.status_code == 200 and not r.json()["errors"], r.text
    return {c["username"]: c["initial_password"] for c in r.json()["credentials"]}


def asha_wards(username):
    return q(lambda db: sorted((a.ward_id, a.role) for a in db.query(AshaWard).filter_by(username=username)))


# ------------------------------------------------------------------ setup + single-ward edits

def test_setup_wards_households_ashas(client):
    c = H(client, "coordinator")
    r = client.post("/api/onboarding/lsgi", headers=c, json={"lsgd_code": "G07061", "name_en": "Geotest"})
    assert r.status_code == 200, r.text
    S["lsgi"] = r.json()["id"]
    for n in (1, 2, 3, 4):
        assert client.post(f"/api/onboarding/lsgi/{S['lsgi']}/wards", headers=c,
                           json={"ward_no": str(n), "name_en": f"Old {n}"}).json()["created"]
    # households issued in old wards 1 (x2), 2, 3 (x2); ward 4 stays empty
    db = SessionLocal()
    codes = {}
    for w, count in ((1, 2), (2, 1), (3, 2)):
        wid = ward(w).id
        codes[w] = []
        for h in range(1, count + 1):
            code = ids.make_household(7, 61, w, h)
            db.add(Household(hh_id=code, code_scheme="kl", issued_ward_id=wid, current_ward_id=wid, status="active"))
            codes[w].append(code)
    db.commit()
    db.close()
    S["codes"] = codes
    creds = roster(client, [f"G07061,1,,Asha A,{PHONES[61001]},primary", f"G07061,2,,Asha B,{PHONES[61002]},primary",
                            f"G07061,2,,Asha C,{PHONES[61003]},backup", f"G07061,3,,Asha D,{PHONES[61004]},primary"])
    S["creds"] = creds
    assert set(creds) == {f"asha{PHONES[n]}" for n in (61001, 61002, 61003, 61004)}


def test_rename_edit_number_deactivate_reactivate(client):
    c = H(client, "coordinator")
    w1, w4 = ward(1), ward(4)
    r = client.patch(f"/api/onboarding/wards/{w1.id}", headers=c, json={"name_en": "Seaside", "name_ml": "കടപ്പുറം"})
    assert r.status_code == 200 and r.json()["name_en"] == "Seaside" and r.json()["changes"]["name_en"][0] == "Old 1"
    # number: refused where households were issued, allowed for an empty ward, refused on a clash
    r = client.patch(f"/api/onboarding/wards/{w1.id}", headers=c, json={"ward_no": "9"})
    assert r.status_code == 409 and "codes carry ward" in r.json()["detail"]
    assert client.patch(f"/api/onboarding/wards/{w4.id}", headers=c, json={"ward_no": "3"}).status_code == 409
    r = client.patch(f"/api/onboarding/wards/{w4.id}", headers=c, json={"ward_no": "7"})
    assert r.status_code == 200 and r.json()["ward_no"] == "007"
    assert client.patch(f"/api/onboarding/wards/{w4.id}", headers=c, json={"ward_no": "4"}).status_code == 200
    # deactivate: refused while households / ASHAs are in it; fine for the empty ward
    r = client.post(f"/api/onboarding/wards/{w1.id}/deactivate", headers=c)
    assert r.status_code == 409 and "household" in r.json()["detail"]
    assert client.post(f"/api/onboarding/wards/{w4.id}/deactivate", headers=c).json()["active"] is False
    # an add of the same number must reactivate, not duplicate
    r = client.post(f"/api/onboarding/lsgi/{S['lsgi']}/wards", headers=c, json={"ward_no": "4"})
    assert r.status_code == 409 and "reactivate" in r.json()["detail"]
    assert client.post(f"/api/onboarding/wards/{w4.id}/reactivate", headers=c).json()["active"] is True
    # roles
    assert client.patch(f"/api/onboarding/wards/{w1.id}", headers=H(client, "asha"), json={"name_en": "x"}).status_code == 403
    log = q(lambda db: [r.action for r in db.query(GeoChangeLog).filter_by(ward_id=w4.id).order_by(GeoChangeLog.id)])
    assert log == ["ward_added", "ward_edit", "ward_edit", "ward_deactivate", "ward_reactivate"]


# ------------------------------------------------------------------ delimitation

def new_set(client, label="2025"):
    c = H(client, "coordinator")
    r = client.post(f"/api/onboarding/lsgi/{S['lsgi']}/ward-sets", headers=c, json={
        "label": label, "year": 2025, "wards": [{"ward_no": "1", "name_en": "Harbour"}, {"ward_no": "2", "name_en": "Market"},
                                                {"ward_no": "3", "name_en": "North"}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_dry_run_blocks_unmapped_ward_with_households(client):
    c = H(client, "coordinator")
    sid = S["set"] = new_set(client)
    assert client.post(f"/api/onboarding/lsgi/{S['lsgi']}/ward-sets", headers=c, json={"label": "2025"}).status_code == 409
    # old 1 -> new 1, old 2 -> new 1 (several old to one); old 3 deliberately unmapped
    assert client.put(f"/api/onboarding/ward-sets/{sid}/map", headers=c, json={"pairs": [
        {"old_ward_no": "1", "new_ward_no": "1"}, {"old_ward_no": "2", "new_ward_no": "1"}]}).status_code == 200
    pv = client.get(f"/api/onboarding/ward-sets/{sid}/preview", headers=c).json()
    assert pv["can_apply"] is False and any("Old ward 3" in e for e in pv["errors"])
    r = client.post(f"/api/onboarding/ward-sets/{sid}/apply", headers=c, json={"confirm": True})
    assert r.status_code == 409
    # nothing changed by the dry run or the refused apply
    assert ward(1).name_en == "Seaside" and ward(1).active is True


def test_mapping_csv_upload_is_all_or_nothing(client):
    sid = S["set"]
    bad = "lsgd_code,old_ward_no,new_ward_no\nG07061,3,2\nG07099,3,3\n"
    r = up(client, f"/api/onboarding/ward-sets/{sid}/map/upload", "coordinator", bad)
    assert r.status_code == 200 and r.json()["saved"] == 0 and r.json()["errors"][0]["row"] == 3
    assert len(client.get(f"/api/onboarding/ward-sets/{sid}", headers=H(client, "coordinator")).json()["map"]) == 2
    good = "lsgd_code,old_ward_no,new_ward_no\nG07061,1,1\nG07061,2,1\nG07061,3,2\nG07061,3,3\nG07061,4,3\n"
    r = up(client, f"/api/onboarding/ward-sets/{sid}/map/upload", "coordinator", good)
    assert r.json() == {"set_id": sid, "saved": 5, "errors": []}
    assert client.get("/api/onboarding/templates/ward_map.csv", headers=H(client, "coordinator")).text.lstrip("﻿").startswith(
        "lsgd_code,old_ward_no,new_ward_no")


def test_preview_and_apply(client):
    c = H(client, "coordinator")
    sid = S["set"]
    pv = client.get(f"/api/onboarding/ward-sets/{sid}/preview", headers=c).json()
    assert pv["can_apply"] and pv["lsgd"] == "G07061"
    by_old = {int(r["old_ward_no"]): r for r in pv["old_wards"]}
    assert by_old[1]["outcome"] == by_old[2]["outcome"] == "move" and by_old[3]["outcome"] == "review"
    assert (pv["households_moved"], pv["households_to_review"]) == (3, 2)
    assert by_old[3]["asha_assignments"] == 1 and by_old[2]["asha_assignments"] == 2
    assert client.post(f"/api/onboarding/ward-sets/{sid}/apply", headers=c, json={}).status_code == 422   # needs confirm
    old = {n: ward(n).id for n in (1, 2, 3, 4)}
    S["old"] = old
    codes = S["codes"]
    r = client.post(f"/api/onboarding/ward-sets/{sid}/apply", headers=c, json={"confirm": True})
    assert r.status_code == 200, r.text
    assert r.json()["summary"] == {"wards_retired": 4, "wards_created": 3, "households_moved": 3,
                                   "households_to_review": 2, "asha_assignments_moved": 5}
    assert client.post(f"/api/onboarding/ward-sets/{sid}/apply", headers=c, json={"confirm": True}).status_code == 409
    new = {n: ward(n).id for n in (1, 2, 3)}
    S["new"] = new
    assert not set(new.values()) & set(old.values())                      # numbers reused, rows are new
    assert all(ward(n, active=False) is not None for n in (1, 2, 3, 4))   # old wards kept, inactive
    assert ward(1).name_en == "Harbour" and ward(1).delimitation_year == 2025

    def hh(code):
        return q(lambda db: (lambda h: (h.issued_ward_id, h.current_ward_id))(db.get(Household, code)))
    for code in codes[1] + codes[2]:                                       # moved; the code itself is untouched
        assert hh(code)[1] == new[1] and ids.parse_household(code)["ward"] in ("001", "002")
    assert hh(codes[1][0])[0] == old[1] and hh(codes[2][0])[0] == old[2]   # issued ward kept
    for code in codes[3]:                                                  # one old -> two new: review queue
        assert hh(code)[1] == old[3]
    issues = q(lambda db: [(i.ref, i.detail) for i in db.query(DataIssue).filter_by(kind="ward_review", status="open")])
    assert {i[0] for i in issues} == set(codes[3])
    assert {c_["ward_id"] for c_ in issues[0][1]["candidates"]} == {new[2], new[3]}
    # ASHAs: A primary of old 1 -> new 1 primary; B (primary, old 2) -> new 1 already has a primary -> backup;
    # C stays backup; D (old 3) -> new 2 and new 3, primary in each (nobody there yet)
    u = lambda n: f"asha{PHONES[n]}"  # noqa: E731
    assert asha_wards(u(61001)) == [(new[1], "primary")]
    assert asha_wards(u(61002)) == [(new[1], "backup")] and asha_wards(u(61003)) == [(new[1], "backup")]
    assert asha_wards(u(61004)) == sorted([(new[2], "primary"), (new[3], "primary")])
    ended = q(lambda db: db.query(AshaWardHistory).filter_by(ended_reason="delimitation").count())
    assert ended == 4
    log = [x["action"] for x in client.get(f"/api/onboarding/lsgi/{S['lsgi']}/history", headers=c).json()["log"]]
    assert "set_applied" in log and log.count("ward_retired") == 4 and log.count("ward_created") == 3


def test_ward_review_queue_and_asha_scope(client):
    c = H(client, "coordinator")
    codes, new = S["codes"], S["new"]
    d = asha_login(client, f"asha{PHONES[61004]}")      # new wards 2 and 3
    a = asha_login(client, f"asha{PHONES[61001]}")      # new ward 1 only
    # D sees the households waiting in the retired ward; A does not
    assert client.get(f"/api/hh/{codes[3][0]}", headers=d).status_code == 200
    # scanning a house in another ward of the same panchayat opens it (field work); lists/queues stay her wards
    assert client.get(f"/api/hh/{codes[3][0]}", headers=a).status_code == 200
    assert client.get(f"/api/hh/{codes[1][0]}", headers=a).status_code == 200      # moved household, new ward
    assert client.get(f"/api/hh/{codes[1][0]}", headers=d).status_code == 200
    lst = client.get("/api/onboarding/ward-review", headers=d).json()
    assert {x["hh_id"] for x in lst} == set(codes[3]) and len(lst[0]["candidates"]) == 2
    assert client.get("/api/onboarding/ward-review", headers=a).json() == []
    assert client.get("/api/queues/ward_review", headers=c).status_code == 200
    r = client.post(f"/api/onboarding/ward-review/{lst[0]['id']}", headers=d, json={"ward_id": new[1]})
    assert r.status_code == 422                                               # not one of the candidates
    r = client.post(f"/api/onboarding/ward-review/{lst[0]['id']}", headers=d, json={"ward_id": new[3]})
    assert r.status_code == 200
    assert q(lambda db: db.get(Household, lst[0]["hh_id"]).current_ward_id) == new[3]
    assert client.post(f"/api/onboarding/ward-review/{lst[0]['id']}", headers=d, json={"ward_id": new[3]}).status_code == 409
    assert len(client.get("/api/onboarding/ward-review", headers=c).json()) == 1


# ------------------------------------------------------------------ ASHA roster edits

def test_add_single_asha_move_role_deactivate(client):
    c, new = H(client, "coordinator"), S["new"]
    body = {"lsgd_code": "G07061", "ward_no": "2", "asha_name": "Asha E", "asha_phone": PHONES[61005], "role": "backup"}
    r = client.post("/api/onboarding/asha", headers=c, json=body)
    assert r.status_code == 200 and r.json()["accounts_created"] == 1 and r.json()["credentials"][0]["initial_password"]
    uname = f"asha{PHONES[61005]}"
    assert asha_wards(uname) == [(new[2], "backup")]
    bad = client.post("/api/onboarding/asha", headers=c, json={**body, "ward_no": "9", "asha_phone": PHONES[61006]})
    assert bad.status_code == 422 and "ward 9" in bad.json()["detail"]
    assert client.post("/api/onboarding/asha", headers=H(client, "asha"), json=body).status_code == 403
    aid = q(lambda db: db.query(AshaWard).filter_by(username=uname).one().id)
    # change role, then ward
    r = client.patch(f"/api/onboarding/asha-ward/{aid}", headers=c, json={"role": "primary"})
    assert r.status_code == 200 and r.json()["changes"]["role"] == ["backup", "primary"]
    r = client.patch(f"/api/onboarding/asha-ward/{aid}", headers=c, json={"ward_id": new[3]})
    assert r.status_code == 200 and asha_wards(uname) == [(new[3], "primary")]
    assert client.patch(f"/api/onboarding/asha-ward/{r.json()['id']}", headers=c, json={"ward_id": S["old"][1]}).status_code == 422
    assert client.patch(f"/api/onboarding/asha-ward/{r.json()['id']}", headers=c, json={"role": "boss"}).status_code == 422
    moved = q(lambda db: [(h.ward_id, h.ended_reason) for h in db.query(AshaWardHistory).filter_by(username=uname)])
    assert moved == [(new[2], "moved")]
    # deactivate: account disabled, assignments ended with an end date, login refused
    pw = client.post("/api/onboarding/asha", headers=c, json={**body, "asha_phone": PHONES[61007], "ward_no": "1"}).json()
    other = f"asha{PHONES[61007]}"
    assert client.post("/api/auth/login", json={"username": other, "password": pw["credentials"][0]["initial_password"]}).status_code == 200
    r = client.post(f"/api/onboarding/asha/{other}/deactivate", headers=c)
    assert r.json() == {"username": other, "active": False, "assignments_ended": 1}
    assert asha_wards(other) == [] and q(lambda db: db.get(User, other).active) is False
    assert client.post("/api/auth/login", json={"username": other, "password": pw["credentials"][0]["initial_password"]}).status_code == 401
    ended = q(lambda db: db.query(AshaWardHistory).filter_by(username=other).one())
    assert ended.ended_reason == "deactivated" and ended.end_date is not None
    accounts = {a["username"]: a for a in client.get("/api/onboarding/asha-accounts", headers=c).json()}
    assert accounts[other]["active"] is False and accounts[uname]["active"] is True
    assert client.post(f"/api/onboarding/asha/{other}/reactivate", headers=c).json()["active"] is True
    assert client.post(f"/api/onboarding/asha/{f'x{other}'}/deactivate", headers=c).status_code == 404
    # removing an assignment keeps it in the history
    cur = q(lambda db: db.query(AshaWard).filter_by(username=uname).one().id)
    assert client.delete(f"/api/onboarding/asha-ward/{cur}", headers=c).status_code == 200
    assert q(lambda db: sorted(h.ended_reason for h in db.query(AshaWardHistory).filter_by(username=uname))) == \
        ["moved", "removed"]


def test_history_view(client):
    c = H(client, "coordinator")
    h = client.get(f"/api/onboarding/lsgi/{S['lsgi']}/history", headers=c).json()
    assert [s["label"] for s in h["sets"]] == ["2025"] and h["sets"][0]["status"] == "applied"
    assert h["sets"][0]["summary"]["wards_created"] == 3
    assert len(h["wards"]) == 7 and sum(w["active"] for w in h["wards"]) == 3
    retired = [w for w in h["wards"] if not w["active"]]
    assert all(w["retired_set_id"] == h["sets"][0]["id"] for w in retired)
    actions = {x["action"] for x in h["log"]}
    assert {"ward_edit", "set_applied", "asha_assigned", "asha_change", "asha_deactivated"} <= actions
    assert {x["by"] for x in h["log"]} == {"coordinator", f"asha{PHONES[61004]}"}     # the ASHA settled a review
    assert next(x for x in h["log"] if x["action"] == "ward_review_resolved")["by"] == f"asha{PHONES[61004]}"
    assert any(x["reason"] == "delimitation" for x in h["asha_history"])
    one = client.get(f"/api/onboarding/lsgi/{S['lsgi']}/history?ward_id={S['old'][1]}", headers=c).json()
    assert len(one["wards"]) == 1 and all(x["ward_id"] == S["old"][1] for x in one["log"])
    assert client.get(f"/api/onboarding/lsgi/{S['lsgi']}/history", headers=H(client, "asha")).status_code == 403


def test_cancel_draft(client):
    c = H(client, "coordinator")
    sid = new_set(client, "2030")
    assert client.post(f"/api/onboarding/ward-sets/{sid}/cancel", headers=c).json()["status"] == "cancelled"
    assert client.post(f"/api/onboarding/ward-sets/{sid}/cancel", headers=c).status_code == 409
    assert client.post(f"/api/onboarding/ward-sets/{S['set']}/wards", headers=c, json={"ward_no": "9"}).status_code == 409


def test_old_database_gets_partial_unique_index(tmp_path):
    """A geo_ward table made before this change (plain UNIQUE) is upgraded in place, rows kept."""
    eng = create_engine(f"sqlite:///{tmp_path}/old.db")
    with eng.begin() as cx:
        cx.exec_driver_sql("CREATE TABLE geo_ward (id INTEGER PRIMARY KEY AUTOINCREMENT, lsgi_id INTEGER NOT NULL, "
                           "ward_no VARCHAR(3) NOT NULL, name_en VARCHAR(120) NOT NULL, name_ml VARCHAR(200), "
                           "delimitation_year INTEGER, active BOOLEAN, site_code VARCHAR(8), UNIQUE (lsgi_id, ward_no))")
        cx.exec_driver_sql("INSERT INTO geo_ward (lsgi_id, ward_no, name_en, active) VALUES (1, '001', 'A', 1)")
    assert onboarding_geo.ensure_schema(eng) is True
    with eng.begin() as cx:
        cx.exec_driver_sql("UPDATE geo_ward SET active = 0")
        cx.exec_driver_sql("INSERT INTO geo_ward (lsgi_id, ward_no, name_en, active) VALUES (1, '001', 'B', 1)")
        assert cx.execute(text("SELECT count(*) FROM geo_ward")).scalar() == 2
    with pytest.raises(Exception):
        with eng.begin() as cx:
            cx.exec_driver_sql("INSERT INTO geo_ward (lsgi_id, ward_no, name_en, active) VALUES (1, '001', 'C', 1)")
    assert onboarding_geo.ensure_schema(eng) is False


# ------------------------------------------------------------------ public page fixes

def test_otp_channels_hidden_for_console_in_production(client, monkeypatch):
    assert otp.available_channels() == ["sms"]                            # development/staging console: offered
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    assert client.get("/api/public/otp/channels").json() == {"channels": []}
    code = ids.make_household(7, 61, 1, 1)
    r = client.post(f"/api/public/h/{code}/otp", json={"phone": PHONES[61001], "channel": "sms"})
    assert r.status_code == 200 and r.json()["ok"] is True                 # same neutral answer, nothing sent
    monkeypatch.setattr(config, "ENVIRONMENT", "staging")
    assert client.get("/api/public/otp/channels").json() == {"channels": ["sms"]}


def test_emergency_numbers_verified_flags(client):
    code = ids.make_household(7, 61, 1, 1)
    em = {e["number"]: e for e in client.get(f"/api/public/h/{code}").json()["emergency"]}
    assert em["108"]["verified"] and em["112"]["verified"] and not em["1056"]["verified"]
    assert "verify" not in em["108"]
    assert client.post("/api/admin/emergency/1056", json={}, headers=H(client, "coordinator")).status_code == 403
    assert client.post("/api/admin/emergency/1056", json={"confirmed": True}, headers=H(client, "admin")).status_code == 200
    em = {e["number"]: e for e in client.get(f"/api/public/h/{code}").json()["emergency"]}
    assert em["1056"]["verified"] is True
    client.post("/api/admin/emergency/1056", json={"confirmed": False}, headers=H(client, "admin"))
    assert client.get(f"/api/public/h/{code}").json()["emergency"][2]["verified"] is False
    js = open(os.path.join(os.path.dirname(__file__), "..", "web", "h.js"), encoding="utf-8").read()
    assert "e.verified ? t(\"verified\") : t(\"verify\")" in js
