"""Household passcode: stored as a hash only, shown once, signs the household in, neutral failures, lockout,
reset invalidates the old code, ASHA ward scope, printable cards and water-report strip."""
import os
import tempfile
from datetime import datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_passcode.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import ext_passcode, ids, passcode_cards, public  # noqa: E402
from app import models as m  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.onboarding_models import AshaWard  # noqa: E402
from tools import camp_pack, seed_demo  # noqa: E402
from tools import passcode_cards as cards_cli  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
HH = ids.make_household(7, 36, 3, 1)         # ward id 9001: the ASHA's ward
HH2 = ids.make_household(7, 36, 3, 2)
OUT = ids.make_household(7, 36, 4, 1)        # ward id 9002: not hers
NOPC = ids.make_household(7, 36, 3, 3)       # exists, never gets a passcode
UNKNOWN = ids.make_household(7, 36, 9, 77)   # no row at all


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    db = SessionLocal()
    for code, ward in ((HH, 9001), (HH2, 9001), (OUT, 9002), (NOPC, 9001)):
        db.merge(m.Household(hh_id=code, code_scheme="kl", status="active", issued_ward_id=ward, current_ward_id=ward))
    db.merge(AshaWard(username="asha", ward_id=9001))
    db.commit()
    db.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def fresh_limits():
    public.reset_limits()


_tok = {}


def staff(client, user):
    if user not in _tok:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tok[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tok[user]


def issue(client, user="coordinator", code=HH):
    r = client.post(f"/api/hh/{code}/passcode", headers=staff(client, user))
    assert r.status_code == 200, r.text
    return r.json()


def login(client, code, passcode):
    return client.post(f"/api/public/h/{code}/passcode", json={"passcode": passcode})


def row(code):
    db = SessionLocal()
    try:
        return db.get(ext_passcode.HouseholdPasscode, code)
    finally:
        db.close()


def test_alphabet_and_format():
    assert len(ext_passcode.ALPHABET) == len(set(ext_passcode.ALPHABET)) == 31
    assert not set("0O1IL") & set(ext_passcode.ALPHABET)
    for _ in range(200):
        c = ext_passcode.generate()
        assert len(c) == 8 and set(c) <= set(ext_passcode.ALPHABET)
    assert ext_passcode.pretty("K7QM3XTP") == "K7QM-3XTP"
    for raw in ("k7qm-3xtp", " K7QM 3XTP ", "k7qm3xtp", "K7QM_3XTP"):
        assert ext_passcode.normalise(raw) == "K7QM3XTP"
    assert ext_passcode.normalise("K7QM-3XT0") == "" and ext_passcode.normalise("K7QM") == ""


def test_hash_only_and_shown_once(client):
    r = issue(client)
    plain = ext_passcode.normalise(r["passcode"])
    assert len(plain) == 8 and r["passcode"] == ext_passcode.pretty(plain) and r["reset"] is False
    assert "card_html" in r and r["passcode"] in r["card_html"]
    stored = row(HH)
    assert stored.code_hash.startswith("pbkdf2_sha256$") and plain not in stored.code_hash
    # no column anywhere holds the plain code
    db = SessionLocal()
    try:
        dump = " ".join(str(v) for v in db.execute(ext_passcode.HouseholdPasscode.__table__.select()).fetchone())
    finally:
        db.close()
    assert plain not in dump and r["passcode"] not in dump
    # nothing returns it again
    st = client.get(f"/api/hh/{HH}/passcode", headers=staff(client, "coordinator"))
    assert st.status_code == 200 and st.json()["exists"] is True and plain not in st.text
    assert plain not in client.get(f"/api/hh/{HH}", headers=staff(client, "coordinator")).text
    again = issue(client)
    assert again["reset"] is True and again["passcode"] != r["passcode"]
    assert r["passcode"] not in client.get(f"/api/hh/{HH}/passcode", headers=staff(client, "admin")).text


def test_login_gives_household_token(client):
    plain = issue(client)["passcode"]
    r = login(client, HH, plain.lower().replace("-", " "))          # tolerant of case, spaces, hyphen
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    me = client.get(f"/api/public/h/{HH}/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200 and me.json()["display"] == ids.display_household(HH)
    # the token is scoped to this household only
    assert client.get(f"/api/public/h/{HH2}/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert row(HH).last_used_at is not None


def test_wrong_code_is_neutral(client):
    plain = issue(client)["passcode"]
    wrong = "AAAA-AAAA" if plain != "AAAA-AAAA" else "BBBB-BBBB"
    res = [login(client, HH, wrong), login(client, HH, "x"), login(client, NOPC, wrong), login(client, UNKNOWN, wrong),
           login(client, HH2, wrong)]
    assert {r.status_code for r in res} == {400}
    assert len({r.text for r in res}) == 1
    assert client.post(f"/api/public/h/NOT-A-CODE/passcode", json={"passcode": wrong}).status_code == 404


def test_lockout_after_five_failures(client):
    plain = issue(client)["passcode"]
    for _ in range(5):
        assert login(client, HH, "ZZZZ-ZZZZ").status_code == 400
    assert row(HH).locked_until and row(HH).locked_until > datetime.utcnow()
    locked = login(client, HH, plain)                                 # the right code is refused while locked
    assert locked.status_code == 400 and locked.text == login(client, NOPC, plain).text
    db = SessionLocal()
    r = db.get(ext_passcode.HouseholdPasscode, HH)
    r.locked_until = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    assert login(client, HH, plain).status_code == 200
    assert row(HH).failed_count == 0 and row(HH).locked_until is None
    # a success clears the count
    public.reset_limits()
    for _ in range(3):
        login(client, HH, "ZZZZ-ZZZZ")
    assert login(client, HH, plain).status_code == 200 and row(HH).failed_count == 0


def test_rate_limit_applies(client):
    codes = {login(client, HH, "ZZZZ-ZZZZ").status_code for _ in range(12)}
    assert 429 in codes


def test_reset_invalidates_old(client):
    old = issue(client)["passcode"]
    new = issue(client)["passcode"]
    assert login(client, HH, old).status_code == 400
    assert login(client, HH, new).status_code == 200
    # a reset also clears a lock
    for _ in range(5):
        login(client, HH, "ZZZZ-ZZZZ")
    assert row(HH).locked_until
    fresh = issue(client)["passcode"]
    assert row(HH).locked_until is None and login(client, HH, fresh).status_code == 200


def test_staff_roles_and_asha_scope(client):
    assert client.post(f"/api/hh/{HH}/passcode").status_code == 401
    assert client.post(f"/api/hh/{HH}/passcode", headers=staff(client, "scientist")).status_code == 403
    assert issue(client, "asha", HH)["passcode"]                       # her ward
    assert client.post(f"/api/hh/{OUT}/passcode", headers=staff(client, "asha")).status_code == 403
    assert client.get(f"/api/hh/{OUT}/passcode", headers=staff(client, "asha")).status_code == 403
    assert client.post(f"/api/hh/{UNKNOWN}/passcode", headers=staff(client, "coordinator")).status_code == 404
    assert issue(client, "coordinator", OUT)["passcode"]               # coordinator: no ward limit
    # batch: ASHA only gets her own ward's households
    b = client.post("/api/passcodes/batch", headers=staff(client, "asha"), json={"codes": [HH2, OUT, UNKNOWN], "print": True})
    assert b.status_code == 200, b.text
    j = b.json()
    assert [i["hh_id"] for i in j["issued"]] == [HH2]
    assert {s.get("reason") for s in j["skipped"]} == {"out_of_scope", "unknown"}
    assert j["issued"][0]["passcode"] in j["sheet_html"]
    assert login(client, HH2, j["issued"][0]["passcode"]).status_code == 200


def test_batch_by_ward_and_reset(client):
    h = staff(client, "coordinator")
    b = client.post("/api/passcodes/batch", headers=h, json={"ward_id": 9001})
    assert b.status_code == 200, b.text
    j = b.json()
    issued = {i["hh_id"] for i in j["issued"]}
    assert NOPC in issued and HH not in issued and HH2 not in issued       # HH, HH2 already had one
    assert {s["hh_id"] for s in j["skipped"] if s["reason"] == "has_passcode"} >= {HH, HH2}
    again = client.post("/api/passcodes/batch", headers=h, json={"ward_id": 9001, "reset": True}).json()
    assert {i["hh_id"] for i in again["issued"]} >= {HH, HH2, NOPC}
    assert client.post("/api/passcodes/batch", headers=h, json={}).status_code == 422
    by_no = client.post("/api/passcodes/batch", headers=h, json={"ward_no": 3}).json()
    assert {s["hh_id"] for s in by_no["skipped"]} >= {HH, HH2, NOPC}       # ward 3 by the code's own ward part


def test_card_pdf_builds(client, tmp_path):
    db = SessionLocal()
    try:
        res = cards_cli.make_cards(db, str(tmp_path), codes=[(HH, "kl"), (HH2, "kl")], reset=True)
    finally:
        db.close()
    pdf, n, kept, unknown = res
    assert n == 2 and not unknown and os.path.getsize(pdf) > 5000
    assert open(pdf, "rb").read(4) == b"%PDF"
    html = passcode_cards.sheet_html([ext_passcode.card_item(HH, "K7QM3XTP")])
    assert "K7QM-3XTP" in html and ids.display_household(HH) in html and "/h/" + HH in html


def test_water_report_prints_passcode():
    db = camp_pack.demo_session()
    rows = camp_pack.collect_water_data(db)
    n_new, n_kept = camp_pack.attach_passcodes(db, rows)
    assert n_new == len(rows) and n_kept == 0 and all(r["pc_state"] == "new" for r in rows)
    html = camp_pack.water_reports_html(rows)
    for r in rows:
        assert r["passcode"] in html and passcode_cards.url_label(r["hh_id"]) in html
        stored = db.get(ext_passcode.HouseholdPasscode, r["hh_id"]).code_hash
        assert ext_passcode.normalise(r["passcode"]) not in stored
    assert "Your Observatory passcode" in html
    # a second run leaves existing passcodes alone and does not reprint them
    rows2 = camp_pack.collect_water_data(db)
    assert camp_pack.attach_passcodes(db, rows2) == (0, len(rows2))
    assert all(r["pc_state"] == "existing" and "passcode" not in r for r in rows2)
    assert "Already given" in camp_pack.water_reports_html(rows2)
    # --reset-passcodes replaces them
    assert camp_pack.attach_passcodes(db, camp_pack.collect_water_data(db), reset=True)[0] == len(rows)
    # without the option nothing is printed
    assert "Your Observatory passcode" not in camp_pack.water_reports_html(camp_pack.collect_water_data(db))
