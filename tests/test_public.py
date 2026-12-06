"""Public QR page: no login, no household details, OTP for anything household-specific."""
import os
import re
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_public.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import ids, otp, public  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app import models as m  # noqa: E402

PHONE = "9847012345"
HH1 = ids.make_household(7, 45, 12, 1)      # in ward 012, has the phone, has results
HH2 = ids.make_household(7, 45, 12, 2)      # same ward, nothing recorded
HH3 = ids.make_household(7, 45, 13, 1)      # ward 013: enough samples to show numbers
HH_OFF = ids.make_household(7, 45, 14, 9)   # valid code, never activated
LEGACY = "CVB-014"
HEAD = "Lakshmi Kunjumon"
HOUSE = "Pullepady Villa"
TODAY = date.today()


class Capture(otp.OtpProvider):
    name = "capture"

    def __init__(self):
        self.sent = []

    def send(self, phone, message):
        self.sent.append((phone, message))

    def last_otp(self):
        return re.search(r"\b(\d{6})\b", self.sent[-1][1]).group(1)


@pytest.fixture(scope="module")
def cap():
    c = Capture()
    otp.set_provider(c)
    yield c
    otp.set_provider(None)


@pytest.fixture(scope="module")
def client(cap):
    init_db()
    if not any(getattr(r, "path", "") == "/api/public/h/{code}" for r in app.routes):   # until Core registers it
        app.include_router(public.router)
    db = SessionLocal()
    m.seed_districts(db)
    lsgi = db.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="045").first() or m.GeoLsgi(
        district_code="07", lsgi_no="045", lsgi_type="gp", name_en="Test panchayat", name_ml="ടെസ്റ്റ് പഞ്ചായത്ത്")
    db.add(lsgi)
    db.flush()
    wards = {}
    for no in ("012", "013", "014"):
        w = db.query(m.GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=no).first() or m.GeoWard(
            lsgi_id=lsgi.id, ward_no=no, name_en=f"Ward {no} name", active=True)
        db.add(w)
        db.flush()
        wards[no] = w.id
    db.merge(m.Site(code="PUB", label="Public test village", site_type="village", active=True))
    for code, ward in ((HH1, "012"), (HH2, "012"), (HH3, "013")):
        db.merge(m.Household(hh_id=code, code_scheme="kl", issued_ward_id=wards[ward], current_ward_id=wards[ward],
                             status="active"))
    db.merge(m.Household(hh_id=HH_OFF, code_scheme="kl", issued_ward_id=wards["014"], current_ward_id=wards["014"],
                         status="issued"))
    db.merge(m.Household(hh_id=LEGACY, site_code="PUB", code_scheme="legacy", status="active"))
    db.flush()
    db.merge(m.HouseholdPII(hh_id=HH1, head_name=HEAD, phone=PHONE, house_name=HOUSE))
    # ward 012: only 4 tested samples (suppressed). HH1's own sample is unsafe.
    serial = 700
    def add_sample(hh, unsafe, ward_site=None):
        nonlocal serial
        serial += 1
        code = ids.make_bottle(26, serial)
        db.add(m.WaterSample(sample_id=code, bottle_code=code, site_code=ward_site, hh_id=hh,
                             collected_on=TODAY - timedelta(days=3)))
        db.add(m.LabResult(sample_id=code, method="nio_lab", positive=unsafe, ecoli_cfu=12.0 if unsafe else 0.0,
                           tested_on=TODAY - timedelta(days=1)))
    add_sample(HH1, True)
    for _ in range(3):
        add_sample(HH2, False)
    # ward 013: 6 tested, 2 unsafe -> amber
    for i in range(6):
        add_sample(HH3, i < 2)
    # legacy site PUB: 5 tested, 0 unsafe -> green
    for _ in range(5):
        add_sample(LEGACY, False, "PUB")
    db.add(m.Advisory(rule_key="pub-approved", site_code="PUB", hh_id=None, kind="custom", text_en="Boil water in PUB.",
                      text_ml="PUB ലെ വെള്ളം തിളപ്പിക്കുക.", status="approved"))
    db.add(m.Advisory(rule_key="pub-draft", site_code="PUB", hh_id=None, kind="custom", text_en="DRAFT SECRET",
                      text_ml="DRAFT SECRET", status="draft"))
    db.add(m.Advisory(rule_key="pub-hh", site_code="PUB", hh_id=LEGACY, kind="custom", text_en="HOUSEHOLD ONLY",
                      text_ml="HOUSEHOLD ONLY", status="approved"))
    for key, pub in (("pub-a1", True), ("pub-a2", False)):
        db.add(m.IdspAlert(rule_key=key, site_code="PUB", kind="cluster", severity="high",
                           title=f"Diarrhoea cluster {key} near {LEGACY}", reason="3 cases at CVB-014 CASEINFO", send_to="mo",
                           response="x", public=pub, status="open"))
    db.commit()
    app.state.wards = wards
    db.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def fresh_limits():
    public.reset_limits()


def get(client, code):
    r = client.get(f"/api/public/h/{code}")
    assert r.status_code == 200, r.text
    return r.json()


def token(client, cap, code=HH1):
    db = SessionLocal()
    db.query(otp.HouseholdOtp).delete()          # the hourly cap on OTP requests is not what these tests are about
    db.commit()
    db.close()
    client.post(f"/api/public/h/{code}/otp", json={"phone": PHONE})
    r = client.post(f"/api/public/h/{code}/otp/verify", json={"phone": PHONE, "otp": cap.last_otp()})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


# ---------------------------------------------------------------- public content

def test_page_served_without_login(client):
    r = client.get(f"/h/{HH1}")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert 'src="/static/h.js"' in r.text and "<script>" not in r.text    # no inline script (CSP)


def test_public_payload_has_no_household_details(client):
    d = get(client, HH1)
    text = str(d)
    for secret in (PHONE, HEAD, HOUSE, "HOUSEHOLD ONLY", "DRAFT SECRET", "CASEINFO"):
        assert secret not in text
    assert d["valid"] and d["active"] and d["display"] == ids.display_household(HH1)
    assert d["ward"]["ward_no"] == "012" and d["ward"]["lsgi_name_ml"]
    assert d["emergency"][0]["number"] == "108"


def test_neighbouring_homes_get_identical_content(client):
    a, b = get(client, HH1), get(client, HH2)    # HH1 has an unsafe result, HH2 does not
    for k in ("ward", "ward_water", "alerts", "tips", "events", "contacts", "emergency"):
        assert a[k] == b[k]


def test_ward_water_suppressed_below_five(client):
    w = get(client, HH1)["ward_water"]          # ward 012 has 4 tested samples
    assert w["status"] == "collecting" and w["tested"] is None and w["unsafe"] is None
    assert get(client, HH_OFF)["active"] is False


def test_ward_water_shows_numbers_from_five(client):
    w = get(client, HH3)["ward_water"]
    assert (w["tested"], w["unsafe"], w["status"]) == (6, 2, "amber")
    assert w["updated"] == (TODAY - timedelta(days=1)).isoformat()


def test_legacy_household_uses_site_and_alerts(client):
    d = get(client, LEGACY)
    assert d["ward_water"]["status"] == "green" and d["ward_water"]["tested"] == 5
    texts = " ".join(a["body_en"] + a["title_en"] for a in d["alerts"])
    assert "Boil water in PUB" in texts and "DRAFT" not in texts and "HOUSEHOLD ONLY" not in texts
    titles = [a["title_en"] for a in d["alerts"] if a["source"] == "health_department"]
    assert len(titles) == 1 and "pub-a1" in titles[0]                      # only the one marked public
    assert LEGACY not in " ".join(titles) and "CASEINFO" not in str(d)       # household codes and case details removed


def test_bad_and_unknown_codes(client):
    assert client.get("/api/public/h/NOT-A-CODE-123").status_code == 404
    assert client.get("/api/public/h/KL0704501202340").status_code == 404      # bad check digit
    assert get(client, "ZZZ-999")["valid"] is False


def test_tips_follow_month_and_trigger(client):
    from tools import seed_public_content as seed
    db = SessionLocal()
    seed.seed_tips(db)
    seed.seed_tips(db)                                          # idempotent
    n = db.query(m.HealthTip).count()
    assert n == len(seed.TIPS)
    july = [t["title_en"] for t in public.tips_for(db, set(), date(2026, 7, 1))]
    feb = [t["title_en"] for t in public.tips_for(db, set(), date(2026, 2, 1))]
    assert any("Boil" in t for t in july) and not any("Boil" in t for t in feb)
    assert not any("Flooding" in t for t in july)
    assert public.tips_for(db, {"flood"}, date(2026, 2, 1))[0]["title_en"].startswith("Flooding")
    assert all(t["title_ml"] for t in public.tips_for(db, {"flood", "heat"}, date(2026, 7, 1), limit=20))
    db.close()


def test_weather_alert_and_flood_trigger(client):
    db = SessionLocal()
    old = db.get(m.Weather, TODAY)
    saved = (old.rain_mm, old.tide_max_m) if old else None
    db.merge(m.Weather(day=TODAY, rain_mm=120.0, tide_max_m=1.5))
    db.commit()
    try:
        d = get(client, HH2)
        assert {a["source"] for a in d["alerts"]} >= {"weather", "tide"}
        assert any(t["title_en"].startswith("Flooding") for t in d["tips"])
    finally:
        if old:
            db.merge(m.Weather(day=TODAY, rain_mm=saved[0], tide_max_m=saved[1]))
        else:
            db.delete(db.get(m.Weather, TODAY))
        db.commit()
        db.close()


def test_events_and_contacts(client):
    wid = app.state.wards["013"]
    db = SessionLocal()
    db.merge(m.WardContact(ward_id=wid, phc_name="Test PHC", phc_phone="0484 111", asha_name="Asha", asha_phone="999",
                           asha_public_ok=False))
    db.add(m.WardEvent(ward_id=wid, event_date=TODAY + timedelta(days=5), title_en="Camp", title_ml="ക്യാമ്പ്"))
    db.add(m.WardEvent(ward_id=wid, event_date=TODAY - timedelta(days=5), title_en="Past", title_ml="കഴിഞ്ഞു"))
    db.commit()
    db.close()
    d = get(client, HH3)
    assert d["contacts"] == {"phc_name": "Test PHC", "phc_phone": "0484 111"}      # ASHA phone not public
    assert [e["title_en"] for e in d["events"]] == ["Camp"]


def test_scan_count_increments_per_ward_without_identity(client):
    wid = app.state.wards["012"]
    db = SessionLocal()
    before = getattr(db.query(m.ScanCount).filter_by(ward_id=wid, day=TODAY).first(), "n", 0)
    db.close()
    get(client, HH1)
    get(client, HH2)
    db = SessionLocal()
    row = db.query(m.ScanCount).filter_by(ward_id=wid, day=TODAY).first()
    assert row.n == before + 2
    assert {c.name for c in m.ScanCount.__table__.columns} == {"id", "ward_id", "day", "n"}
    db.close()


def test_audit_log_never_holds_household_code(client, cap):
    get(client, HH1)
    client.post(f"/api/public/h/{HH1}/otp", json={"phone": PHONE})
    db = SessionLocal()
    paths = [a.path for a in db.query(m.AuditLog).filter(m.AuditLog.path.like("/api/public/%"))]
    db.close()
    assert paths and not any(HH1 in p or "KL07" in p for p in paths)
    assert "/api/public/h/*" in paths


# ---------------------------------------------------------------- OTP

def test_otp_request_is_neutral(client, cap):
    cap.sent.clear()
    a = client.post(f"/api/public/h/{HH1}/otp", json={"phone": PHONE})
    b = client.post(f"/api/public/h/{HH1}/otp", json={"phone": "9000000000"})          # wrong phone
    c = client.post(f"/api/public/h/{HH2}/otp", json={"phone": PHONE})                 # home with no phone on file
    d = client.post(f"/api/public/h/{HH_OFF}/otp", json={"phone": PHONE})              # home not activated
    assert a.status_code == b.status_code == c.status_code == d.status_code == 200
    assert a.json() == b.json() == c.json() == d.json()
    assert len(cap.sent) == 1 and cap.sent[0][0] == PHONE


def test_otp_stores_hash_only(client, cap):
    client.post(f"/api/public/h/{HH1}/otp", json={"phone": PHONE})
    code = cap.last_otp()
    db = SessionLocal()
    rows = db.query(otp.HouseholdOtp).all()
    dump = " ".join(str(getattr(r, c.name)) for r in rows for c in otp.HouseholdOtp.__table__.columns)
    db.close()
    assert rows and code not in dump and PHONE not in dump and HH1 not in dump


def test_verify_me_and_scope(client, cap):
    h = token(client, cap)
    me = client.get(f"/api/public/h/{HH1}/me", headers=h)
    assert me.status_code == 200
    j = me.json()
    assert j["water"][0]["verdict"] == "unsafe" and j["report_url"] and any(r["key"] == "boil" for r in j["reminders"])
    assert client.get(f"/api/public/h/{HH1}/me").status_code == 401
    assert client.get(f"/api/public/h/{HH2}/me", headers=h).status_code == 401           # token is for one home only
    assert client.get("/api/me", headers=h).status_code == 401                          # useless on staff endpoints
    rep = client.get(f"/api/public/h/{HH1}/report", headers=h)
    assert rep.status_code == 200 and "Contamination found" in rep.text


def test_wrong_otp_and_attempt_limit(client, cap):
    client.post(f"/api/public/h/{HH1}/otp", json={"phone": PHONE})
    good = cap.last_otp()
    bad = "000000" if good != "000000" else "111111"
    for _ in range(3):
        assert client.post(f"/api/public/h/{HH1}/otp/verify", json={"phone": PHONE, "otp": bad}).status_code == 400
    assert client.post(f"/api/public/h/{HH1}/otp/verify", json={"phone": PHONE, "otp": good}).status_code == 400


def test_expired_otp(client, cap):
    client.post(f"/api/public/h/{HH1}/otp", json={"phone": PHONE})
    good = cap.last_otp()
    db = SessionLocal()
    db.query(otp.HouseholdOtp).update({"expires_at": datetime.utcnow() - timedelta(minutes=1)})
    db.commit()
    db.close()
    assert client.post(f"/api/public/h/{HH1}/otp/verify", json={"phone": PHONE, "otp": good}).status_code == 400


def test_sms_provider_stub_is_not_implemented():
    with pytest.raises(NotImplementedError):
        otp.SmsGatewayProvider().send("9847012345", "x")


# ---------------------------------------------------------------- reports and requests

def test_report_illness_needs_otp(client):
    r = client.post(f"/api/public/h/{HH1}/report-illness",
                    json={"ill_count": 1, "symptoms": ["fever"], "days_ill": 1, "workdays_lost": 0})
    assert r.status_code == 401


def test_report_illness_creates_unverified_signal(client, cap):
    h = token(client, cap)
    r = client.post(f"/api/public/h/{HH1}/report-illness", headers=h,
                    json={"ill_count": 2, "symptoms": ["diarrhoea", "vomiting"], "days_ill": 2, "workdays_lost": 3})
    assert r.status_code == 200 and r.json()["message_ml"]
    db = SessionLocal()
    reps = db.query(m.Report).filter(m.Report.hh_id == HH1, m.Report.reporter_role == "public").all()
    assert len(reps) == 1 and reps[0].condition == "diarrhoea" and reps[0].work_days == 3 and not reps[0].named
    case = db.query(m.IdspCase).filter(m.IdspCase.hh_id == HH1).first()
    assert case is not None and case.status == "unverified" and case.first_source == "community"
    db.close()
    bad = client.post(f"/api/public/h/{HH1}/report-illness", headers=h,
                      json={"ill_count": 1, "symptoms": ["nonsense"], "days_ill": 1})
    assert bad.status_code == 422


def test_request_test_creates_one_data_issue(client):
    a = client.post(f"/api/public/h/{HH2}/request-test")
    b = client.post(f"/api/public/h/{HH2}/request-test")
    c = client.post(f"/api/public/h/{HH_OFF}/request-test")          # not an active record: same answer, nothing stored
    assert a.status_code == b.status_code == c.status_code == 200 and a.json() == b.json() == c.json()
    db = SessionLocal()
    rows = db.query(m.DataIssue).filter(m.DataIssue.kind == "test_requested", m.DataIssue.ref == HH2).all()
    assert len(rows) == 1 and rows[0].status == "open"
    db.close()


# ---------------------------------------------------------------- rate limits

def test_read_rate_limit(client):
    codes = [client.get(f"/api/public/h/{HH2}").status_code for _ in range(60)]
    assert 429 in codes and codes[0] == 200


def test_otp_rate_limit_per_ip(client, cap):
    codes = [client.post(f"/api/public/h/{ids.make_household(7, 45, 20, i + 1)}/otp", json={"phone": PHONE}).status_code
             for i in range(10)]
    assert codes[0] == 200 and 429 in codes


def test_request_test_rate_limit_per_code(client):
    codes = [client.post(f"/api/public/h/{HH3}/request-test").status_code for _ in range(8)]
    assert 429 in codes
