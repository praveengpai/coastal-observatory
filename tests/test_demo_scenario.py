"""DEMO / TRAINING site (docs/DEMO.md): the Edavanakkad scenario seed, stakeholder logins, the demo banner, the
household help desk (questions, incident and symptom reports, the staff Queries inbox) and the shareable QR card.

The scenario is seeded once on this module's fresh database (about 30 s), through the real API and ingesters.
"""
import os
import re
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import config, ext_queries, ids, public  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import CasesheetPII, HouseholdPII, PersonPII, User, WardContact  # noqa: E402
from tools import demo_scenario as ds  # noqa: E402

SEED = "pytest-demo-seed"
HOMES = {"admin": "magics", "coordinator": "magics", "scientist": "nio", "mo": "health", "jphn": "health",
         "doctor": "health", "medcol": "health", "dso": "dso", "ward": "ward", "asha": None, "lab": None}


@pytest.fixture(scope="module")
def seeded():
    old = {k: os.environ.get(k) for k in ("OBS_DEMO_PASSWORD_SEED", "OBS_DEMO_CREDENTIALS_FILE")}
    os.environ["OBS_DEMO_PASSWORD_SEED"] = SEED
    os.environ["OBS_DEMO_CREDENTIALS_FILE"] = os.path.join(_tmp, "demo-logins.txt")
    out = ds.run(reset=True, quiet=True)
    yield out
    for k, v in old.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    public.reset_limits()
    ext_queries.reset_caps()


@pytest.fixture(scope="module")
def client(seeded):
    with TestClient(app) as c:
        yield c


_tok = {}


def H(client, user):
    if user not in _tok:
        r = client.post("/api/auth/login", json={"username": user, "password": ds.demo_password(user, SEED)})
        assert r.status_code == 200, (user, r.text)
        _tok[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tok[user]


def household_token(client, code, phone):
    public.reset_limits()
    r = client.post(f"/api/public/h/{code}/passcode", json={"passcode": ds.demo_passcode(code, SEED), "phone": phone})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ------------------------------------------------------------------ the scenario

def test_scenario_counts_and_speed(seeded):
    c = seeded["counts"]
    assert c["households"] == 240 and 180 <= c["households_active"] <= 230
    assert 100 <= c["bottles"] <= 140 and c["lab_results"] >= 90
    share = c["coliform_positive"] / c["lab_results"]
    assert 0.25 <= share <= 0.5 and c["ecoli_positive"] / c["lab_results"] <= 0.25
    assert c["surveys_full"] >= 50 and c["surveys_addon_only"] >= 40 and c["nio_records"] >= 40
    assert 170 <= c["camp_registered"] <= 190 and c["camp_linked_to_home"] >= 40 and c["camp_referred"] > 10
    assert c["cluster_ward_level"] == "high" and c["epidemic_responses_drafted"] >= 1
    assert c["tb_enrolment"] == "referred" and c["programme_candidates_new"]["ntep"] >= 1
    assert c["programme_candidates_new"]["disaster"] > 0 and c["programme_candidates_new"]["senior"] > 0
    assert c["helpdesk_items"] >= 25 and c["brain_observations"] > 1000
    assert c["seconds"] < 120


def test_refuses_production(monkeypatch):
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    with pytest.raises(SystemExit):
        ds.run(reset=True, quiet=True)


def test_passwords_deterministic_and_unambiguous():
    a = [ds.demo_password(u, "seed-a") for u, *_ in ds.STAKEHOLDERS]
    assert a == [ds.demo_password(u, "seed-a") for u, *_ in ds.STAKEHOLDERS]
    assert a != [ds.demo_password(u, "seed-b") for u, *_ in ds.STAKEHOLDERS]
    assert len(set(a)) == len(a)
    for pw in a:
        assert len(pw) == 12 and not set(pw) & set("0O1lIio") and any(ch.isdigit() for ch in pw)
    assert ds.demo_passcode(ds.SHOWCASE, "x") == ds.demo_passcode(ds.SHOWCASE, "y") == "VYPN2K26"


def test_every_stakeholder_logs_in_and_lands_on_its_portal(client, seeded):
    for u, name, role, sites, who in ds.STAKEHOLDERS:
        h = H(client, u)
        me = client.get("/api/portal/me", headers=h)
        assert me.status_code == 200, (u, me.text)
        assert me.json()["role"] == role and me.json()["home"] == HOMES[role], u
        if HOMES[role]:
            assert client.get(f"/api/portal/{HOMES[role]}", headers=h).status_code == 200, u
        acct = client.get("/api/onboarding/account", headers=h)
        assert acct.status_code == 200 and not acct.json().get("must_change_password"), u
    # the demo ASHAs work in their own wards only
    mine = client.get("/api/my/households", headers=H(client, "asha.ward11")).json()["households"]
    assert mine and all(ids.parse_household(h["code"])["ward"] == "011" for h in mine)
    text = open(seeded["credentials_file"]).read()
    for u, *_ in ds.STAKEHOLDERS:
        assert u in text and ds.demo_password(u, SEED) in text
    assert "VYPN-2K26" in text and ds.SHOWCASE in text and "9000000001" in text


def test_no_real_asha_names_and_fake_phones(seeded):
    db = SessionLocal()
    try:
        names = [u.full_name for u in db.query(User)] + [p.name for p in db.query(PersonPII)] + \
                [h.head_name for h in db.query(HouseholdPII)] + [c.name for c in db.query(CasesheetPII)] + \
                [w.asha_name for w in db.query(WardContact)]
        for n in names:
            assert not ds.contains_real_asha_name(n), n
        phones = [h.phone for h in db.query(HouseholdPII) if h.phone] + [p.phone for p in db.query(PersonPII) if p.phone]
        assert phones and all(p.startswith("90000") for p in phones)
    finally:
        db.close()
    text = open(seeded["credentials_file"]).read()
    assert not ds.contains_real_asha_name(text)


def test_demo_banner_on_every_page(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    pages = ["/", "/portal", "/portal/nio", "/onboarding", "/station-import", "/epidemic", "/programmes", "/queries",
             f"/staff/hh/{ds.SHOWCASE}", f"/h/{ds.SHOWCASE}", "/install"]
    for p in pages:
        r = client.get(p)
        assert r.status_code == 200 and r.text.count("DEMO / TRAINING") == 1, p
        assert 'id="demo-banner"' in r.text and 'id="demo-banner" class="demo-banner" hidden' not in r.text, p
    assert client.get("/api/health").json()["demo"] is True
    monkeypatch.setattr(config, "DEMO_MODE", False)
    assert "DEMO / TRAINING" not in client.get("/queries").text


# ------------------------------------------------------------------ household help desk

def test_showcase_household_private_page(client):
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    me = client.get(f"/api/public/h/{ds.SHOWCASE}/me", headers=tok).json()
    assert me["water"][0]["verdict"] == "unsafe" and me["water"][0]["ecoli_cfu"] == 0
    assert any(r["key"] == "boil" for r in me["reminders"])
    x = client.get(f"/api/public/h/{ds.SHOWCASE}/me/extra", headers=tok).json()
    assert [m["name"] for m in x["members"]][:2] == ["Joseph Varghese", "Annamma Joseph"]
    visit = x["camp_visits"][0]
    assert visit["name"] == "Annamma Joseph" and [r["en"] for r in visit["referrals"]] == ["Ophthalmology"]
    assert any(f["status"] == "open" for f in x["followups"])
    states = {q["status"] for q in x["items"]}
    assert "answered" in states and states & {"new", "in_progress"}
    assert any(q["reply"] for q in x["items"])
    # wrong phone with the right passcode: the same neutral refusal
    public.reset_limits()
    bad = client.post(f"/api/public/h/{ds.SHOWCASE}/passcode",
                      json={"passcode": ds.demo_passcode(ds.SHOWCASE), "phone": "9000000002"})
    assert bad.status_code == 400
    assert client.get(f"/api/public/h/{ds.SHOWCASE}/me/extra").status_code == 401


def test_public_anonymous_question_is_not_on_the_household_page(client):
    public.reset_limits()
    ext_queries.reset_caps()
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/ask", json={"category": "water", "text": "Anonymous test question",
                                                              "phone": "9000099999"})
    assert r.status_code == 200 and r.json()["tied_to_home"] is False
    ref = r.json()["ref"]
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    assert ref not in str(client.get(f"/api/public/h/{ds.SHOWCASE}/queries", headers=tok).json())
    inbox = client.get("/api/helpdesk/items?status=new", headers=H(client, "magics.helpdesk")).json()["items"]
    item = next(i for i in inbox if i["ref"] == ref)
    assert item["via"] == "public" and item["household"] is None and item["phone"] == "9000099999"
    assert item["ward"].endswith("Church")


def test_logged_in_question_reaches_inbox_and_reply_reaches_household(client):
    public.reset_limits()
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/ask", headers=tok,
                    json={"category": "schemes", "text": "Is there a pension scheme for my father?", "lang": "en"})
    assert r.status_code == 200 and r.json()["tied_to_home"] is True
    ref = r.json()["ref"]
    hd = H(client, "magics.helpdesk")
    item = next(i for i in client.get("/api/helpdesk/items", headers=hd).json()["items"] if i["ref"] == ref)
    assert item["via"] == "household" and item["household"] == ids.display_household(ds.SHOWCASE)
    assert client.post(f"/api/helpdesk/items/{item['id']}/assign", headers=hd,
                       json={"username": "asha.ward11"}).json()["status"] == "in_progress"
    r = client.post(f"/api/helpdesk/items/{item['id']}/reply", headers=H(client, "asha.ward11"),
                    json={"text": "Yes: apply at the panchayat office with age proof.", "status": "answered"})
    assert r.status_code == 200 and r.json()["shown_to_household"] is True
    mine = client.get(f"/api/public/h/{ds.SHOWCASE}/queries", headers=tok).json()["items"]
    q = next(x for x in mine if x["ref"] == ref)
    assert q["status"] == "answered" and q["reply"].startswith("Yes: apply")
    trail = client.get(f"/api/helpdesk/items/{item['id']}", headers=hd).json()["events"]
    assert [e["action"] for e in trail] == ["created", "assigned", "replied", "status"]
    assert trail[2]["by"] == "asha.ward11"


def test_incident_and_symptom_reports(client):
    public.reset_limits()
    ext_queries.reset_caps()
    other = ids.make_household(7, 36, 14, 12)
    r = client.post(f"/api/public/h/{other}/incident", json={"incident_type": "mosquito", "text": "Tyres with water"})
    assert r.status_code == 200
    r = client.post(f"/api/public/h/{other}/symptom", json={"symptoms": ["diarrhoea"], "ill_count": 1, "days_ill": 1})
    assert r.status_code == 200
    assert client.post(f"/api/public/h/{other}/symptom", json={"symptoms": ["plague"]}).status_code == 422
    assert client.post(f"/api/public/h/{other}/incident", json={"incident_type": "aliens"}).status_code == 422
    # a logged-in illness report goes the epidemic way AND appears in the inbox as a symptom item
    public.reset_limits()
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/report-illness", headers=tok,
                    json={"ill_count": 1, "symptoms": ["fever"], "days_ill": 2, "workdays_lost": 0})
    assert r.status_code == 200
    items = client.get("/api/helpdesk/items?kind=symptom", headers=H(client, "mo.fhc")).json()["items"]
    assert any(i["in_epidemic_path"] and i["household"] == ids.display_household(ds.SHOWCASE) for i in items)


def test_inbox_scope_rules(client):
    a11 = client.get("/api/helpdesk/items?status=all", headers=H(client, "asha.ward11")).json()["items"]
    w14 = client.get("/api/helpdesk/items?status=all", headers=H(client, "ward.member14")).json()["items"]
    allx = client.get("/api/helpdesk/items?status=all", headers=H(client, "dso")).json()["items"]
    assert a11 and all(i["ward"].endswith("Church") for i in a11)
    assert w14 and all(i["ward"].endswith("Vachakkal West") for i in w14)
    assert len(allx) > len(a11) + len(w14)
    assert all(i["phone"] is None and i["household"] is None for i in allx + w14)        # no names for dso / ward
    other = next(i for i in allx if not i["ward"].endswith("Church"))
    assert client.get(f"/api/helpdesk/items/{other['id']}", headers=H(client, "asha.ward11")).status_code == 404
    assert client.post(f"/api/helpdesk/items/{w14[0]['id']}/reply", headers=H(client, "ward.member14"),
                       json={"text": "x"}).status_code == 403
    assert client.post(f"/api/helpdesk/items/{other['id']}/status", headers=H(client, "dso"),
                       json={"status": "closed"}).status_code == 403
    for u in ("nio.scientist1", "ima.doctor1", "medcol.fap1", "nio.lab1"):
        assert client.get("/api/helpdesk/items", headers=H(client, u)).status_code == 403
    assert client.get("/api/helpdesk/items").status_code == 401


def test_anonymous_submissions_are_rate_limited(client):
    public.reset_limits()
    ext_queries.reset_caps()
    code = ids.make_household(7, 36, 5, 3)
    codes = [client.post(f"/api/public/h/{code}/ask", json={"category": "other", "text": f"spam {i}"}).status_code
             for i in range(8)]
    assert codes[0] == 200 and 429 in codes
    # the per-sticker daily cap holds even when the rate limiter is reset
    for _ in range(ext_queries.ANON_DAILY_CAP + 1):
        public.reset_limits()
        last = client.post(f"/api/public/h/{code}/incident", json={"incident_type": "garbage"}).status_code
    assert last == 429
    public.reset_limits()
    assert client.post(f"/api/public/h/{code}/ask", json={"category": "other", "text": "x"}).status_code == 422
    assert client.post("/api/public/h/KL0703600500999/ask", json={"category": "other", "text": "unknown home"}) \
        .status_code in (404, 429)
    public.reset_limits()
    ext_queries.reset_caps()


# ------------------------------------------------------------------ the shareable card

def test_demo_qr_card(tmp_path):
    from tools import demo_qr_card
    out = demo_qr_card.write(str(tmp_path), "https://demo.example.org")
    assert os.path.getsize(out["pdf"]) > 10_000 and open(out["pdf"], "rb").read(5) == b"%PDF-"
    from PIL import Image
    img = Image.open(out["png"])
    assert img.size == (1080, 1350)
    import zxingcpp
    found = [r.text for r in zxingcpp.read_barcodes(img)]
    assert found == [f"https://demo.example.org/h/{ds.SHOWCASE}"]
    assert re.fullmatch(r"KL\d{13}", ds.SHOWCASE)
