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
    assert 0.30 <= share <= 0.40 and 0.10 <= c["ecoli_positive"] / c["lab_results"] <= 0.20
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
    users = [u for u, *_ in ds.STAKEHOLDERS if u not in ds.FIXED_PASSWORDS]
    a = [ds.demo_password(u, "seed-a") for u in users]
    assert a == [ds.demo_password(u, "seed-a") for u in users]
    assert a != [ds.demo_password(u, "seed-b") for u in users]
    assert len(set(a)) == len(a)
    for pw in a:
        assert len(pw) == 12 and not set(pw) & set("0O1lIio") and any(ch.isdigit() for ch in pw)
    assert ds.demo_password("asha.demo", "x") == "ashademo26" and ds.demo_password("nio.demo", "y") == "niodemo2026"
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


# ------------------------------------------------------------------ structured household reports (who is ill)

def _members(client, code, tok):
    return [m for m in client.get(f"/api/public/h/{code}/me/extra", headers=tok).json()["members"] if m.get("ref")]


def test_logged_in_report_names_members_and_visitors(client):
    from app.epidemic_models import EpiTask
    from app.models import IdspCase, Report
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    mem = _members(client, ds.SHOWCASE, tok)
    assert len(mem) >= 2 and all(m["name"] for m in mem)
    pick = [mem[0]["ref"], mem[-1]["ref"]]
    public.reset_limits()
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/report-illness", headers=tok, json={
        "persons": [{"member": pick[0]}, {"member": pick[1]}, {"member": pick[1]}, {"age_group": "15_59", "sex": "f"}],
        "symptoms": ["diarrhoea", "fever"], "onset": "yesterday", "fever_days": 1, "care": "none", "lang": "en"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ref"].startswith("Q-") and out["tied_to_home"] and not out["danger"] and "urgent_en" not in out
    assert out["next_en"] and out["next_ml"] and out["eta_en"] == "within 3 days"
    db = SessionLocal()
    q = db.query(ext_queries.HouseholdQuery).filter(ext_queries.HouseholdQuery.id == int(out["ref"][2:])).one()
    assert len(q.detail["persons"]) == 3 and q.detail["ill_count"] == 3          # the repeated member counted once
    reps = db.query(Report).filter(Report.instance_id.in_(q.report_ids)).all()
    # one IDSP report per person and syndrome: 3 people x (diarrhoea, fever)
    assert len(reps) == 6 and {r.person_id for r in reps} == {pick[0], pick[1], None}
    assert {r.condition for r in reps} == {"diarrhoea", "fever"} and all(r.data["query_ref"] == out["ref"] for r in reps)
    visitor = next(r for r in reps if r.person_id is None)
    assert visitor.sex == "f" and visitor.data["age_group"] == "15_59"
    cases = {c.person_id for c in db.query(IdspCase).filter(IdspCase.hh_id == ds.SHOWCASE,
                                                             IdspCase.status == "unverified")}
    assert {pick[0], pick[1]} <= cases                     # separate cases per member (a cluster, not one case)
    assert db.query(EpiTask).filter(EpiTask.hh_id == ds.SHOWCASE, EpiTask.kind == "verify",
                                    EpiTask.status == "open").count() >= 2
    db.close()
    mine = client.get(f"/api/public/h/{ds.SHOWCASE}/queries", headers=tok).json()["items"]
    item = next(x for x in mine if x["ref"] == out["ref"])
    assert item["status"] == "new" and {p["name"] for p in item["detail"]["persons"] if p["member"]} == \
        {mem[0]["name"], mem[-1]["name"]}


def test_member_selection_is_scoped_to_the_home(client):
    from app.models import Person
    db = SessionLocal()
    stranger = db.query(Person).filter(Person.hh_id.isnot(None), Person.hh_id != ds.SHOWCASE).first().person_id
    db.close()
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    public.reset_limits()
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/report-illness", headers=tok,
                    json={"persons": [{"member": stranger}], "symptoms": ["fever"], "onset": "today"})
    assert r.status_code == 422 and "not a member" in r.json()["detail"]
    own = _members(client, ds.SHOWCASE, tok)[0]["ref"]
    public.reset_limits()
    ext_queries.reset_caps()
    other = ids.make_household(7, 36, 14, 11)
    # anonymous: no members at all (not even the home's own), and age group + sex for every person
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/symptom", json={"persons": [{"member": own}], "symptoms": ["fever"]})
    assert r.status_code == 422
    r = client.post(f"/api/public/h/{other}/symptom", json={"persons": [{"age_group": "u5"}], "symptoms": ["fever"]})
    assert r.status_code == 422
    r = client.post(f"/api/public/h/{other}/symptom", json={"persons": [{"age_group": "old", "sex": "m"}],
                                                            "symptoms": ["fever"]})
    assert r.status_code == 422
    public.reset_limits()
    r = client.post(f"/api/public/h/{other}/symptom", json={"symptoms": ["fever"], "onset_date": "2099-01-01",
                                                            "persons": [{"age_group": "u5", "sex": "m"}]})
    assert r.status_code == 422
    # the member list (person ids) is only for this home's token
    assert client.get(f"/api/public/h/{ds.SHOWCASE}/me/extra").status_code == 401


def test_anonymous_cluster_report_and_danger_sign(client):
    public.reset_limits()
    ext_queries.reset_caps()
    code = ids.make_household(7, 36, 14, 13)
    r = client.post(f"/api/public/h/{code}/symptom", json={
        "ill_count": 4, "persons": [{"age_group": "u5", "sex": "m"}, {"age_group": "60p", "sex": "f"},
                                    {"age_group": "5_14", "sex": "f"}],
        "symptoms": ["diarrhoea", "vomiting"], "onset": "2_3d", "danger": ["not_drinking", "low_urine"],
        "care": "none", "phone": "9000077777", "consent": True})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["danger"] and "108" in out["urgent_en"] and "108" in out["urgent_ml"] and out["eta_en"] == "within 1 day"
    assert out["tied_to_home"] is False
    # without consent the number is refused, not silently kept
    public.reset_limits()
    assert client.post(f"/api/public/h/{code}/symptom", json={"symptoms": ["fever"], "phone": "9000077777",
                                                              "consent": False}).status_code == 422
    hd = H(client, "magics.helpdesk")
    inbox = client.get("/api/helpdesk/items", headers=hd).json()
    assert inbox["danger_open"] >= 1
    first_safe = next(i for i, x in enumerate(inbox["items"]) if not x["danger"])
    assert all(x["danger"] for x in inbox["items"][:first_safe])          # danger-sign reports sort first
    item = next(x for x in inbox["items"] if x["ref"] == out["ref"])
    assert item["danger"] and item["detail"]["ill_count"] == 4 and len(item["detail"]["persons"]) == 3
    assert item["detail"]["danger"] == ["not_drinking", "low_urine"] and item["phone"] == "9000077777"
    assert all(p["name"] is None and not p["member"] for p in item["detail"]["persons"])
    assert "DANGER SIGNS" in item["text"]


def test_logged_in_danger_report_is_urgent_for_the_asha(client):
    from app.models import IdspCase, Report
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    child = next(m for m in _members(client, ds.SHOWCASE, tok) if m["age"] < 15)
    public.reset_limits()
    r = client.post(f"/api/public/h/{ds.SHOWCASE}/report-illness", headers=tok, json={
        "persons": [{"member": child["ref"]}], "symptoms": ["fever", "rash"], "onset": "2_3d", "fever_days": 3,
        "danger": ["bleeding"], "care": "pharmacy"})
    assert r.status_code == 200 and r.json()["danger"] and r.json()["eta_en"] == "within 1 day"
    ref = r.json()["ref"]
    db = SessionLocal()
    rep = db.query(Report).filter(Report.person_id == child["ref"], Report.condition == "fever_bleed").one()
    assert rep.danger and rep.care == "pharmacy" and rep.data["danger_signs"] == ["bleeding"]
    case = db.query(IdspCase).filter(IdspCase.person_id == child["ref"], IdspCase.syndrome == "fever_bleed").one()
    assert case.urgent
    db.close()
    rows = client.get("/api/epidemic/followups/due", headers=H(client, "asha.ward11")).json()["rows"]
    assert rows[0]["danger"] and rows[0]["kind"] == "verify"                    # danger first on her list
    mine = next(x for x in rows if x["report"] and x["report"]["query_ref"] == ref and x["report"]["name"])
    assert mine["report"]["name"] == child["name"] and "Bleeding" in mine["report"]["danger_en"][0]
    assert mine["report"]["symptoms_ml"][0] == "പനി"
    # the inbox: the ward ASHA and the help desk see the name; the DSO and ward member see age and sex only
    for user, named in (("asha.ward11", True), ("magics.helpdesk", True), ("dso", False)):
        items = client.get("/api/helpdesk/items?kind=symptom", headers=H(client, user)).json()["items"]
        x = next(i for i in items if i["ref"] == ref)
        p = x["detail"]["persons"][0]
        assert x["danger"] and p["age"] == child["age"] and (p["name"] == child["name"]) is named
    assert not any(i["ref"] == ref for i in client.get("/api/helpdesk/items?status=all",
                                                     headers=H(client, "asha.ward14")).json()["items"])


def test_question_and_incident_details(client):
    public.reset_limits()
    ext_queries.reset_caps()
    code = ids.make_household(7, 36, 14, 14)
    assert client.post(f"/api/public/h/{code}/ask", json={"category": "water", "text": "Can you test our well?",
                                                          "reply_pref": "call"}).status_code == 422     # no phone
    public.reset_limits()
    r = client.post(f"/api/public/h/{code}/ask", json={"category": "water", "text": "Can you test our well?",
                                                       "reply_pref": "page"})
    assert r.status_code == 200 and "No reply" not in r.json()["next_en"]       # anonymous: 'page' becomes none
    public.reset_limits()
    r = client.post(f"/api/public/h/{code}/ask", json={"category": "water", "text": "Can you test our well?",
                                                       "reply_pref": "whatsapp", "phone": "9000066666", "consent": True})
    assert r.status_code == 200 and "WhatsApp" in r.json()["next_en"] and r.json()["eta_en"] == "within 2 days"
    public.reset_limits()
    assert client.post(f"/api/public/h/{code}/incident", json={"incident_type": "garbage", "where": "nearby",
                                                               "seen_on": "2099-01-01"}).status_code == 422
    public.reset_limits()
    r = client.post(f"/api/public/h/{code}/incident", json={"incident_type": "garbage", "where": "nearby",
                                                            "place": "Canal bund", "text": "Plastic dumped"})
    assert r.status_code == 200 and r.json()["ref"]
    hd = H(client, "magics.helpdesk")
    items = {i["ref"]: i for i in client.get("/api/helpdesk/items?status=all", headers=hd).json()["items"]}
    assert items[r.json()["ref"]]["detail"] == {"where": "nearby", "place": "Canal bund"}
    meta = client.get("/api/helpdesk/meta", headers=hd).json()
    assert {"symptoms", "danger", "age_groups", "sex", "onset", "care", "reply_prefs", "where"} <= set(meta)
    public.reset_limits()
    ext_queries.reset_caps()


def test_seeded_reports_use_the_new_structure(seeded, client):
    hd = H(client, "magics.helpdesk")
    items = client.get("/api/helpdesk/items?status=all&kind=symptom", headers=hd).json()["items"]
    structured = [i for i in items if i["detail"] and i["detail"]["persons"]]
    assert any(i["danger"] for i in structured) and len(structured) >= 5
    assert any(len(i["detail"]["persons"]) >= 2 for i in structured)
    assert seeded["counts"]["danger_report"].startswith("Q-")


# ------------------------------------------------------------------ water timeline relative to the seed date

def test_water_dates_follow_the_seed_date():
    from datetime import date
    for seed_day in (date(2026, 12, 7), date(2026, 12, 13), date(2026, 12, 20), date(2027, 1, 15)):
        days = ds.sampling_days(seed_day)
        assert [(seed_day - d).days for d in days] == [6, 5, 4]
        assert {(seed_day - ds.lab_tested_on(d, seed_day)).days for d in days} == {3, 2}
        assert ds.sampling_days(seed_day) == days                            # deterministic
    assert ds.CAMP_DAY == date(2026, 12, 13)
    assert not ds.camp_is_past(date(2026, 12, 13)) and ds.camp_is_past(date(2026, 12, 14))


def test_seeded_water_is_results_available(seeded, client):
    from datetime import date, timedelta
    from app.models import LabResult, WaterSample
    seed_day = date.fromisoformat(seeded["counts"]["seed_date"])
    db = SessionLocal()
    try:
        collected = {w.collected_on for w in db.query(WaterSample) if w.sample_id.startswith("W")}
        tested = {r.tested_on for r in db.query(LabResult) if r.method == "nio_lab"}
    finally:
        db.close()
    assert collected and {(seed_day - d).days for d in collected} <= {4, 5, 6}
    assert tested and {(seed_day - d).days for d in tested} <= {2, 3}
    c = seeded["counts"]
    assert c["camp"] == ("past" if ds.camp_is_past(seed_day) else "upcoming")
    # the showcase home: the public ward card has numbers, the private page has the home's own result
    public.reset_limits()
    home = client.get(f"/api/public/h/{ds.SHOWCASE}").json()
    assert home["ward_water"]["status"] != "collecting" and home["ward_water"]["tested"] >= 5
    camp_listed = any(e["date"] == ds.CAMP_DAY.isoformat() for e in home["events"])
    assert camp_listed is (date.today() <= ds.CAMP_DAY)          # upcoming until 13 Dec, then past (not listed)
    tok = household_token(client, ds.SHOWCASE, ds.SHOWCASE_PHONE)
    w = client.get(f"/api/public/h/{ds.SHOWCASE}/me", headers=tok).json()["water"][0]
    assert w["verdict"] == "unsafe" and w["coliform_cfu"] > 0 and w["tested_on"]
    assert (seed_day - date.fromisoformat(w["collected_on"])).days in (4, 5, 6)
    assert date.fromisoformat(w["tested_on"]) <= seed_day - timedelta(days=2)


def test_positivity_is_higher_in_low_lying_wards(seeded):
    from app.models import LabResult, WaterSample
    db = SessionLocal()
    try:
        ward_of = {w.sample_id: int(w.hh_id[7:10]) for w in db.query(WaterSample) if w.hh_id}
        n = {True: [0, 0], False: [0, 0]}
        for r in db.query(LabResult):
            if r.sample_id in ward_of:
                k = n[ward_of[r.sample_id] in ds.LOW_LYING]
                k[0], k[1] = k[0] + 1, k[1] + bool(r.positive)
    finally:
        db.close()
    assert n[True][1] / n[True][0] > 2 * n[False][1] / n[False][0]


# ------------------------------------------------------------------ verify all for this household

def test_verify_all_for_this_household(client):
    from app.epidemic_models import EpiLog, EpiTask
    from app.models import IdspCase
    a14 = H(client, "asha.ward14")
    rows = client.get("/api/epidemic/followups/due?days_ahead=7", headers=a14).json()["rows"]
    verify = [r for r in rows if r["kind"] == "verify"]
    groups = {}
    for r in verify:
        if r["batch"]:
            groups.setdefault(r["batch"], []).append(r)
    batch = next(g for g in groups.values() if len(g) >= 2)          # the family's QR report: two members ticked
    ids_ = [r["id"] for r in batch]
    assert len({r["hh_id"] for r in batch}) == 1 and batch[0]["report"]["query_ref"]
    other = next(r for r in verify if r["hh_id"] != batch[0]["hh_id"])
    # the staff household page carries the same key
    hh_rows = client.get(f"/api/epidemic/hh/{batch[0]['hh_id']}/tasks", headers=a14).json()["rows"]
    assert {r["batch"] for r in hh_rows if r["id"] in ids_} == {batch[0]["batch"]}
    url = "/api/epidemic/verify-batch"
    # same role and area checks as a single verification
    assert client.post(url, json={"task_ids": ids_, "outcome": "confirmed"}).status_code == 401
    assert client.post(url, json={"task_ids": ids_, "outcome": "confirmed"}, headers=H(client, "dso")).status_code == 403
    assert client.post(url, json={"task_ids": ids_, "outcome": "confirmed"},
                       headers=H(client, "ward.member14")).status_code == 403
    assert client.post(url, json={"task_ids": ids_, "outcome": "confirmed"},
                       headers=H(client, "asha.ward11")).status_code == 404
    assert client.post(url, json={"task_ids": ids_[:1], "outcome": "confirmed"}, headers=a14).status_code == 422
    assert client.post(url, json={"task_ids": ids_, "outcome": "maybe"}, headers=a14).status_code == 422
    r = client.post(url, json={"task_ids": ids_ + [other["id"]], "outcome": "confirmed"}, headers=a14)
    assert r.status_code == 400 and "same household" in r.json()["detail"]
    assert client.post(url, json={"task_ids": [ids_[0], ids_[0]], "outcome": "confirmed"}, headers=a14).status_code == 400
    db = SessionLocal()
    assert all(db.get(EpiTask, i).status == "open" for i in ids_ + [other["id"]])     # nothing saved on refusal
    db.close()
    r = client.post(url, json={"task_ids": ids_, "outcome": "confirmed", "note": "Seen at home; ORS given"}, headers=a14)
    assert r.status_code == 200, r.text
    assert r.json()["verified"] == ids_ and r.json()["outcome"] == "confirmed"
    db = SessionLocal()
    try:
        for i in ids_:
            t = db.get(EpiTask, i)
            assert t.status == "done" and t.done_by == "asha.ward14" and t.notes.startswith("confirmed: Seen")
            logs = db.query(EpiLog).filter(EpiLog.entity == "task", EpiLog.entity_id == i,
                                           EpiLog.action == "verified").all()
            assert len(logs) == 1 and logs[0].detail["batch"]["tasks"] == ids_ and logs[0].username == "asha.ward14"
            if t.case_id:
                assert db.get(IdspCase, t.case_id).status == "verified"
        assert db.get(EpiTask, other["id"]).status == "open"
    finally:
        db.close()
    # already done: refused
    assert client.post(url, json={"task_ids": ids_, "outcome": "not_case"}, headers=a14).status_code == 400
    left = client.get("/api/epidemic/followups/due?days_ahead=7", headers=a14).json()["rows"]
    assert not any(x["id"] in ids_ for x in left if x["kind"] == "verify")


def test_verify_all_labels_in_both_languages():
    for f in ("web/epidemic.js", "web/staff_hh.js"):
        text = open(os.path.join(os.path.dirname(__file__), "..", f), encoding="utf-8").read()
        assert "/api/epidemic/verify-batch" in text and "Verify all for this household" in text
        assert "ഈ വീട്ടിലെ എല്ലാം സ്ഥിരീകരിക്കുക" in text
