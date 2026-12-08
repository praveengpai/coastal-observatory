"""End-to-end, across the Wave 2 modules, on a fresh database (docs/WAVE2_BRIEF.md):

 Edavanakkad seed (16 wards, camp C-07-261213-1) -> ward names CSV and ASHA roster (primary + backup; one-time
 passwords, must_change_password) -> household batch in ward 3, one house activated with WhatsApp -> registration
 register for 3 OPs (one linked to that house) -> counter imports (vitals with high BP, eye with letter codes,
 general medicine with a referral), a dry run, an unregistered OP that registers later -> camp summary and the
 follow-up list (PII roles only, ward-scoped for ASHAs) -> ward-3 ASHA sees the house; another ward's ASHA gets 403
 -> public illness report on the house (OTP over a test WhatsApp provider) -> verification task at once -> ASHA
 verifies -> day-3 / day-7 follow-ups -> verified cases cluster -> threat ranking HIGH -> response drafted with the
 house first -> MO (and DSO if needed) approve -> visit tasks for the ward's ASHA -> situation report and Project
 Hub checklist without names, phones or household codes -> `tools.camp_pack water-reports` on this database.

Each test depends on the ones above it (shared module state), like tests/test_e2e_household.py.
"""
import os
import tempfile
import uuid
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids, idsp, otp, public  # noqa: E402
from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.epidemic_models import EpiTask  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GeoWard, Household, Report, User  # noqa: E402
from app.onboarding_models import AshaProfile  # noqa: E402
from app.security import hash_password, verify_password  # noqa: E402
from tools import seed_edavanakkad  # noqa: E402

PW = "e2e-camp-password-2026"
CAMP = "C-07-261213-1"
LAKSHMI, MARY, SUSAN = "9847100001", "9847100002", "9847100003"      # ward 3 primary, ward 3 backup, ward 5
HEAD, PHONE, WHATSAPP = "Kunjumon Varghese", "9847222333", "9847444555"
REG_NAMES = ("Kunjumon Varghese", "Aleyamma Joseph", "Thankamma P", "Raghavan K")
HOUSES = [ids.make_household(7, 36, 3, n) for n in range(1, 7)]        # ward 3, houses 1-6
HOME = HOUSES[0]
TODAY = date.today()
S: dict = {}


class WhatsAppBox(otp.OtpProvider):
    name, channel = "test-whatsapp", "whatsapp"

    def __init__(self):
        self.sent = []

    def send_code(self, phone, otp_, message, lang="en"):
        self.sent.append({"phone": phone, "otp": otp_, "lang": lang})


class SmsBox(WhatsAppBox):
    name, channel = "test-sms", "sms"


@pytest.fixture(scope="module")
def boxes():
    wa, sms = WhatsAppBox(), SmsBox()
    otp.set_provider(None)
    otp._providers = {"whatsapp": wa, "sms": sms}
    yield wa, sms
    otp.set_provider(None)


@pytest.fixture(scope="module")
def client(boxes):
    Base.metadata.drop_all(engine)          # a fresh database for this story
    init_db()
    db = SessionLocal()
    for u, role in (("admin", "admin"), ("coordinator", "coordinator"), ("doctor", "doctor"), ("mo", "mo"),
                    ("dso", "dso"), ("scientist", "scientist"), ("jphn", "jphn"), ("ward", "ward")):
        db.add(User(username=u, full_name=u.title(), role=role, sites="*", password_hash=hash_password(PW)))
    db.commit()
    db.close()
    public.reset_limits()
    with TestClient(app) as c:
        yield c
    public.reset_limits()


_tok: dict = {}


def H(client, user, password=PW, fresh=False):
    if fresh or user not in _tok:
        r = client.post("/api/auth/login", json={"username": user, "password": password})
        assert r.status_code == 200, r.text
        _tok[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tok[user]


def upload(client, url, user, text, name="f.csv"):
    return client.post(url, headers=H(client, user), files={"file": (name, text.encode("utf-8"), "text/csv")})


def ward_id(no):
    db = SessionLocal()
    try:
        from app.models import GeoLsgi
        l = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="036").one()
        return db.query(GeoWard).filter_by(lsgi_id=l.id, ward_no=f"{no:03d}").one().id
    finally:
        db.close()


def asha(no):
    return f"asha{no}"


# ------------------------------------------------------------------ 1. seed, wards, roster

def test_seed_edavanakkad(client):
    out = seed_edavanakkad.main()
    assert out["district"] == "07" and out["lsgi_no"] == "036" and out["camp_id"] == CAMP
    again = seed_edavanakkad.main()                                      # idempotent
    assert again["wards_added"] == 0
    lsgis = client.get("/api/onboarding/lsgi", headers=H(client, "coordinator")).json()["lsgis"]
    eda = next(l for l in lsgis if l["lsgd_code"] == "G07036")
    assert len(eda["wards"]) == 16
    S["lsgi_id"] = eda["id"]
    camps = client.get("/api/station-import/camps", headers=H(client, "doctor")).json()
    assert CAMP in {c["camp_id"] for c in camps["camps"]} and camps["can_import"] is True


def test_ward_names_and_asha_roster(client):
    r = upload(client, f"/api/onboarding/lsgi/{S['lsgi_id']}/wards/upload", "coordinator",
               "ward_no,ward_name_en,ward_name_ml\n3,Edavanakkad Beach,എടവനക്കാട് ബീച്ച്\n5,Chathangad,ചാത്തങ്ങാട്\n")
    assert r.status_code == 200 and r.json()["wards_updated"] == 2 and not r.json()["errors"], r.text
    roster = ("lsgd_code,ward_no,ward_name,asha_name,asha_phone,role\n"
              f"G07036,3,,Lakshmi K,+91 {LAKSHMI},primary\n"
              f"G07036,3,,Mary T,0{MARY},backup\n"
              f"G07036,5,,Susan P,{SUSAN},primary\n"
              "G07036,17,,Nobody,9847100009,primary\n")                    # ward 17 does not exist
    r = upload(client, "/api/onboarding/asha/upload", "coordinator", roster)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["accounts_created"] == 3 and out["assignments"] == 3
    assert [e["field"] for e in out["errors"]] == ["ward_no"]
    creds = {c["username"]: c["initial_password"] for c in out["credentials"]}
    assert set(creds) == {asha(LAKSHMI), asha(MARY), asha(SUSAN)}
    db = SessionLocal()
    try:
        for u, pw in creds.items():
            prof = db.get(AshaProfile, u)
            assert prof.must_change_password is True
            stored = db.get(User, u).password_hash
            assert pw not in stored and stored.startswith("pbkdf2_sha256$") and verify_password(pw, stored)
    finally:
        db.close()
    assert upload(client, "/api/onboarding/asha/upload", "doctor", roster).status_code == 403
    # first sign-in: only /api/me and the password endpoints answer until the one-time password is changed
    for u, new in ((asha(LAKSHMI), "lakshmi-own-pass-26"), (asha(SUSAN), "susan-own-pass-26")):
        h = H(client, u, creds[u])
        assert client.get("/api/onboarding/account", headers=h).json()["must_change_password"] is True
        assert client.get("/api/my/households", headers=h).status_code == 403
        assert client.get("/api/me", headers=h).status_code == 200
        assert client.post("/api/onboarding/password", headers=h,
                           json={"old_password": creds[u], "new_password": new}).status_code == 200
        assert client.get("/api/onboarding/account", headers=h).json()["must_change_password"] is False
        H(client, u, new, fresh=True)
    S["mary_pw"] = creds[asha(MARY)]


# ------------------------------------------------------------------ 2. households

def test_household_batch_and_activation_with_whatsapp(client):
    r = client.post("/api/households/batches", headers=H(client, "coordinator"),
                    json={"district": "07", "lsgi_no": "036", "ward_no": 3, "count": 6})
    assert r.status_code == 200 and r.json()["first"] == HOME and r.json()["ward_id"] == ward_id(3), r.text
    la = H(client, asha(LAKSHMI))
    bad = client.post(f"/api/hh/{HOME}/activate", headers=la, json={"whatsapp": "12345", "lat": 10.1, "lon": 76.2,
                                                                     "accuracy_m": 8})
    assert bad.status_code == 422
    r = client.post(f"/api/hh/{HOME}/activate", headers=la,
                    json={"lat": 10.1271, "lon": 76.2069, "accuracy_m": 8, "sticker_status": "on_wall",
                          "head_name": HEAD, "phone": PHONE, "house_name": "Puthenpurackal",
                          "whatsapp": f"+91 {WHATSAPP}"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active" and r.json()["head"]["name"] == HEAD
    wa = client.get(f"/api/households/{HOME}/whatsapp", headers=la).json()
    assert wa["whatsapp"] == WHATSAPP and wa["whatsapp_consent"] is True
    assert client.get(f"/api/households/{HOME}/whatsapp", headers=H(client, "scientist")).status_code == 403
    # the other houses of the cluster (no PII needed)
    for code, lat in zip(HOUSES[1:5], (10.1272, 10.1274, 10.1269, 10.1276)):
        assert client.post(f"/api/hh/{code}/activate", headers=la,
                           json={"lat": lat, "lon": 76.2070, "accuracy_m": 10}).status_code == 200
    # water: one bottle from the house, unsafe at the lab
    b = client.post("/api/bottles/batches", headers=H(client, "coordinator"), json={"count": 5}).json()
    S["bottle"] = b["first"]
    r = client.post(f"/api/hh/{HOME}/samples", headers=la,
                    json={"bottle_code": S["bottle"], "scope": "this_house", "source_kind": "open_well",
                          "collected_on": TODAY.isoformat()})
    assert r.status_code == 200, r.text
    lab = f"sample_id,method,result,ecoli_cfu,coliform_cfu,vibrio,amr_note,tested_on\n" \
          f"{S['bottle']},nio_lab,pos,140,900,,,{TODAY.isoformat()}\n"
    r = upload(client, "/api/import/lab", "coordinator", lab)
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ 3. camp registration and counters

REG_HEAD = "camp_id,op_no,name,age,sex,phone,whatsapp,hh_code,ward_no,remarks\n"


def test_registration_import(client):
    text = REG_HEAD + (f"{CAMP},1,{REG_NAMES[0]},67,m,{PHONE},{WHATSAPP},{ids.display_household(HOME)},3,\n"
                       f"{CAMP},2,{REG_NAMES[1]},72,f,9847333444,,,5,\n"
                       f"{CAMP},3,{REG_NAMES[2]},58,f,9847333555,,,3,\n")
    url = f"/api/camp/{CAMP}/import/registration"
    dry = upload(client, url + "?dry_run=1", "doctor", text)
    assert dry.status_code == 200 and dry.json()["dry_run"] is True and dry.json()["inserted"] == 3, dry.text
    assert client.get(f"/api/camp/{CAMP}/summary", headers=H(client, "doctor")).json()["registered"] == 0
    r = upload(client, url, "doctor", text)
    assert r.status_code == 200 and r.json()["inserted"] == 3 and not r.json()["errors"], r.text
    assert upload(client, url, "scientist", text).status_code == 403
    # OP 1 is now a member of the house
    hh = client.get(f"/api/hh/{HOME}", headers=H(client, asha(LAKSHMI))).json()
    assert any(m.get("name") == REG_NAMES[0] for m in hh["members"])


def test_station_imports(client):
    base = "camp_id,op_no,sheet_no,row_no,"
    vitals = (base + "sbp,dbp,pulse,spo2,temp_c,weight_kg,height_cm,rbs,hb,remarks\n"
              f"{CAMP},1,1,1,168,98,82,97,36.8,64,160,142,12.5,\n"
              f"{CAMP},3,1,2,124,78,76,98,36.6,58,152,,,\n"
              f"{CAMP},4,1,3,150,92,88,96,,70,165,,,\n")                 # OP 4 is not registered yet
    url = f"/api/camp/{CAMP}/import/station/vitals"
    dry = upload(client, url + "?dry_run=1", "doctor", vitals)
    assert dry.status_code == 200 and dry.json()["dry_run"] is True and dry.json()["inserted"] == 3
    assert any(w["field"] == "op_no" and "not in the registration" in w["message"] for w in dry.json()["warnings"])
    assert client.get(f"/api/camp/{CAMP}/summary", headers=H(client, "doctor")).json()["counters"]["vitals"]["records"] == 0
    r = upload(client, url, "doctor", vitals)
    assert r.status_code == 200 and r.json()["inserted"] == 3 and not r.json()["errors"], r.text
    again = upload(client, url, "doctor", vitals)                        # re-upload replaces, never duplicates
    assert again.json()["updated"] == 3 and again.json()["inserted"] == 0
    eye = (base + "va_r,va_l,cataract,retinopathy,glaucoma_suspect,other_eye,spectacles_advised,eye_refer,remarks\n"
           f"{CAMP},2,1,1,6/18,6/60,B,X,0,,1,1,\n")
    r = upload(client, f"/api/camp/{CAMP}/import/station/eye", "doctor", eye)
    assert r.status_code == 200 and not r.json()["errors"], r.text
    assert r.json()["preview"][0]["values"]["cataract"] == "both"
    assert r.json()["preview"][0]["values"]["retinopathy"] == "not_examined"
    gm = (base + "htn,dm,copd_asthma,cad,ckd,anaemia,thyroid,arthritis,epilepsy,mental_health,other_dx,genmed_refer,"
          "remarks\n" f"{CAMP},1,1,1,1,0,0,0,0,0,0,1,0,0,,1,\n")
    r = upload(client, f"/api/camp/{CAMP}/import/station/genmed", "doctor", gm)
    assert r.status_code == 200 and not r.json()["errors"], r.text
    bad = upload(client, f"/api/camp/{CAMP}/import/station/vitals", "doctor",
                 base + "sbp,dbp,remarks\n" f"{CAMP},5,1,1,600,90,\n")
    assert bad.json()["errors"] and bad.json()["inserted"] == 0
    s = client.get(f"/api/camp/{CAMP}/summary", headers=H(client, "doctor")).json()
    assert s["unregistered_ops_with_findings"] == 1 and s["unregistered_ops"] == [4]
    # OP 4 registers later (ward 5): its findings link
    r = upload(client, f"/api/camp/{CAMP}/import/registration", "doctor",
               REG_HEAD + f"{CAMP},4,{REG_NAMES[3]},81,m,9847333666,,,5,\n")
    assert r.status_code == 200 and r.json()["inserted"] == 1, r.text


def test_camp_summary_and_followup(client):
    s = client.get(f"/api/camp/{CAMP}/summary", headers=H(client, "doctor")).json()
    assert s["registered"] == 4 and s["unregistered_ops_with_findings"] == 0 and s["open_issues"] == 0
    assert s["abnormal"]["high_bp"] == 2 and s["abnormal"]["cataract"] == 1
    assert s["abnormal_ops"]["high_bp"] == [1, 4] and s["referred_ops"] == [1, 2]
    sci = client.get(f"/api/camp/{CAMP}/summary", headers=H(client, "scientist")).json()
    assert sci["abnormal"]["high_bp"] == 2 and "abnormal_ops" not in sci and "referred_ops" not in sci
    assert client.get(f"/api/camp/{CAMP}/followup", headers=H(client, "scientist")).status_code == 403
    assert client.get(f"/api/camp/{CAMP}/followup", headers=H(client, "dso")).status_code == 403
    fu = client.get(f"/api/camp/{CAMP}/followup?include_abnormal=1", headers=H(client, "doctor")).json()
    rows = {r["op_no"]: r for r in fu["rows"]}
    assert set(rows) == {1, 2, 4}
    assert rows[1]["name"] == REG_NAMES[0] and rows[1]["phone"] == PHONE and rows[1]["whatsapp"] == WHATSAPP
    assert rows[1]["household"] == ids.display_household(HOME) and "genmed" in rows[1]["counters"]
    assert any("BP 168/98" in x for x in rows[1]["reasons"])
    # ward-scoped ASHAs: Lakshmi (ward 3) gets OP 1 only; Susan (ward 5) gets OP 2 and 4, never OP 1
    la = client.get(f"/api/camp/{CAMP}/followup?include_abnormal=1", headers=H(client, asha(LAKSHMI))).json()
    assert [r["op_no"] for r in la["rows"]] == [1]
    su = client.get(f"/api/camp/{CAMP}/followup?include_abnormal=1", headers=H(client, asha(SUSAN))).json()
    assert [r["op_no"] for r in su["rows"]] == [2, 4]
    las = client.get(f"/api/camp/{CAMP}/summary", headers=H(client, asha(LAKSHMI))).json()
    assert "referred_ops" not in las and las["registered"] == 4


def test_asha_ward_scope(client):
    la, su = H(client, asha(LAKSHMI)), H(client, asha(SUSAN))
    mine = client.get("/api/my/households", headers=la).json()
    got = {h["code"]: h for h in mine["households"]}
    assert set(got) == set(HOUSES) and got[HOME]["head_name"] == HEAD
    assert got[HOME]["latest_water"]["positive"] is True and got[HOME]["location_pending"] is False
    assert client.get("/api/my/households", headers=su).json()["households"] == []
    # scanning a house of another ward of her own panchayat opens it (field work anywhere in the panchayat);
    # her house LIST stays limited to her own wards (above)
    assert client.get(f"/api/hh/{HOME}", headers=su).status_code == 200
    assert client.get(f"/api/households/{HOME}/whatsapp", headers=la).status_code == 200


# ------------------------------------------------------------------ 4. public report -> verification -> follow-up

def test_playbooks_approved(client):
    pbs = client.get("/api/epidemic/playbooks", headers=H(client, "mo")).json()
    latest = {}
    for pb in pbs:
        latest.setdefault(pb["key"], pb)
    for pb in latest.values():
        for u in ("mo", "dso"):
            r = client.post(f"/api/epidemic/playbooks/{pb['id']}/approve", headers=H(client, u))
            assert r.status_code == 200, r.text
    assert client.post(f"/api/epidemic/playbooks/{latest['diarrhoea']['id']}/approve",
                       headers=H(client, asha(LAKSHMI))).status_code == 403


def test_public_report_creates_verification_task(client, boxes):
    wa, sms = boxes
    page = client.get(f"/api/public/h/{HOME}").json()
    assert HEAD not in str(page) and PHONE not in str(page)
    assert client.get("/api/public/otp/channels").json()["channels"] == ["whatsapp", "sms"]
    r = client.post(f"/api/public/h/{HOME}/otp", json={"phone": WHATSAPP, "lang": "ml"})
    assert r.status_code == 200
    assert len(wa.sent) == 1 and wa.sent[0]["phone"] == WHATSAPP and not sms.sent       # WhatsApp channel
    tok = client.post(f"/api/public/h/{HOME}/otp/verify", json={"phone": WHATSAPP, "otp": wa.sent[0]["otp"]})
    assert tok.status_code == 200, tok.text
    hh = {"Authorization": f"Bearer {tok.json()['token']}"}
    me = client.get(f"/api/public/h/{HOME}/me", headers=hh).json()
    assert me["water"][0]["verdict"] == "unsafe" and HEAD not in str(me)
    r = client.post(f"/api/public/h/{HOME}/report-illness", headers=hh,
                    json={"ill_count": 1, "symptoms": ["diarrhoea"], "days_ill": 1, "workdays_lost": 1})
    assert r.status_code == 200, r.text
    # the verification task exists at once (no job run): Lakshmi and her backup Mary see it, Susan does not
    db = SessionLocal()
    try:
        t = db.query(EpiTask).filter_by(kind="verify", hh_id=HOME, status="open").one()
        assert t.ward_id == ward_id(3) and t.owner_role == "asha"
        S["verify_task"] = t.id
    finally:
        db.close()
    due = client.get("/api/epidemic/followups/due", headers=H(client, asha(LAKSHMI))).json()
    row = next(x for x in due["rows"] if x["id"] == S["verify_task"])
    assert row["kind"] == "verify" and row["head_name"] == HEAD
    assert all(x["hh_id"] != HOME for x in
               client.get("/api/epidemic/followups/due", headers=H(client, asha(SUSAN))).json()["rows"])
    assert client.get(f"/api/epidemic/hh/{HOME}/tasks", headers=H(client, asha(SUSAN))).status_code == 403
    assert client.post(f"/api/epidemic/verify/{S['verify_task']}", headers=H(client, asha(SUSAN)),
                       json={"outcome": "confirmed"}).status_code == 404
    listed = client.get(f"/api/epidemic/hh/{HOME}/tasks", headers=H(client, asha(LAKSHMI))).json()
    assert [x["kind"] for x in listed["rows"]] == ["verify"]


def test_asha_verifies_then_followups(client):
    la = H(client, asha(LAKSHMI))
    r = client.post(f"/api/epidemic/verify/{S['verify_task']}", headers=la,
                    json={"outcome": "confirmed", "note": "Seen at home; mild diarrhoea, ORS given"})
    assert r.status_code == 200, r.text
    rows = client.get(f"/api/epidemic/hh/{HOME}/tasks", headers=la).json()["rows"]
    fu = sorted((x for x in rows if x["kind"] == "followup"), key=lambda x: x["day"])
    assert [x["day"] for x in fu] == [3, 7]
    assert fu[0]["due"] == (TODAY + timedelta(days=3)).isoformat()
    db = SessionLocal()
    try:
        case = db.query(idsp.IdspCase).filter_by(hh_id=HOME).one()
        assert case.status == "verified"
    finally:
        db.close()
    # day 3 from the scan page: still ill; day 7 stays open
    r = client.post(f"/api/epidemic/hh/{HOME}/followup", headers=la,
                    json={"task_id": fu[0]["id"], "outcome": "still_ill", "days_ill": 3, "work_days": 2,
                          "school_days": 0, "care": "govt"})
    assert r.status_code == 200 and "day7_cancelled" not in r.json(), r.text
    left = client.get(f"/api/epidemic/hh/{HOME}/tasks", headers=la).json()["rows"]
    assert [(x["kind"], x["day"]) for x in left] == [("followup", 7)]
    assert client.post(f"/api/epidemic/hh/{HOME}/followup", headers=H(client, asha(SUSAN)),
                       json={"outcome": "recovered"}).status_code == 403
    S["day7"] = left[0]["id"]


# ------------------------------------------------------------------ 5. cluster -> ranking -> response

def test_cluster_ranks_high(client):
    db = SessionLocal()
    try:
        for code in HOUSES[1:5]:                 # four more households report diarrhoea through the ASHA
            db.add(Report(instance_id=f"e2e-{uuid.uuid4().hex[:20]}", form_id="obs_report_health",
                          site_code=f"W{ward_id(3)}", hh_id=code, named=False, reporter_role="asha",
                          reported_on=TODAY, onset=TODAY - timedelta(days=1), condition="diarrhoea", days_ill=1,
                          work_days=1, data={}))
        db.commit()
        idsp.capture_signals(db)
    finally:
        db.close()
    la = H(client, asha(LAKSHMI))
    due = client.get("/api/epidemic/followups/due", headers=la).json()
    verify = [x for x in due["rows"] if x["kind"] == "verify" and x["hh_id"] in HOUSES[1:5]]
    assert len(verify) == 4
    for x in verify:
        assert client.post(f"/api/epidemic/verify/{x['id']}", headers=la,
                           json={"outcome": "confirmed"}).status_code == 200
    r = client.post("/api/epidemic/risk/run", headers=H(client, "coordinator"))
    assert r.status_code == 200, r.text
    S["responses_from_risk"] = r.json()["responses_from_risk"]
    risk = client.get("/api/epidemic/risk", headers=H(client, "mo")).json()
    w3 = next(x for x in risk["rows"] if x["unit"] == f"W{ward_id(3)}" and x["disease"] == "add")
    assert w3["level"] == "high" and w3["score"] >= 5 and w3["counts"]["cases_4w"] == 5
    sci = client.get("/api/epidemic/risk", headers=H(client, "scientist")).json()
    assert next(x for x in sci["rows"] if x["id"] == w3["id"])["counts"]["cases_4w"] == 5     # 5 is not small
    wm = client.get("/api/epidemic/risk", headers=H(client, "ward")).json()
    assert all("counts" not in x and "score" not in x and "reasons" not in x for x in wm["rows"])
    pub = client.get(f"/api/public/epidemic/ward/{ward_id(3)}")
    assert pub.status_code == 200 and pub.json()["level"] == "high"
    flat = str(pub.json())
    assert not ({"score", "counts", "reasons", "cases_4w"} & set(pub.json())) and "score" not in flat
    assert all(set(a) == {"disease_en", "disease_ml", "level", "advice_en", "advice_ml"} for a in pub.json()["advice"])


def test_public_epidemic_route_is_rate_limited(client):
    public.reset_limits()
    codes = [client.get(f"/api/public/epidemic/ward/{ward_id(5)}").status_code for _ in range(45)]
    assert codes[0] == 200 and 429 in codes
    public.reset_limits()


def test_response_drafted_with_household_first(client):
    resps = client.get("/api/epidemic/responses", headers=H(client, "mo")).json()
    r = next(x for x in resps if x["disease"] == "add" and x["unit_label"].lower().startswith("edavanakkad"))
    assert r["id"] in S["responses_from_risk"] and r["status"] == "drafted" and r["label"].startswith("AI-drafted")
    view = client.get(f"/api/epidemic/responses/{r['id']}", headers=H(client, "mo")).json()
    top = view["households"][0]
    assert top["hh_id"] == HOME and top["priority"] is True and top["head_name"] == HEAD
    assert "recent case in the household" in top["reasons"] and "latest water result unsafe" in top["reasons"]
    assert {h["hh_id"] for h in view["households"]} >= set(HOUSES[:5])
    sci = client.get(f"/api/epidemic/responses/{r['id']}", headers=H(client, "scientist")).json()
    assert all("head_name" not in h or h["head_name"] is None for h in sci["households"])
    assert HEAD not in view["summary"] and HOME not in view["summary"]
    S["resp"] = r["id"]


def test_mo_and_dso_approve_and_hand_over(client):
    rid = S["resp"]
    assert client.post(f"/api/epidemic/responses/{rid}/approve", headers=H(client, "dso")).status_code == 400
    r = client.post(f"/api/epidemic/responses/{rid}/approve", headers=H(client, "mo"))
    assert r.status_code == 200, r.text
    if r.json()["status"] == "mo_approved":
        r = client.post(f"/api/epidemic/responses/{rid}/approve", headers=H(client, "dso"))
        assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    la = client.get(f"/api/epidemic/tasks?kind=visit&response_id={rid}", headers=H(client, asha(LAKSHMI))).json()
    assert la and la[0]["hh_id"] == HOME and la[0]["head_name"] == HEAD
    mary = H(client, asha(MARY), S["mary_pw"])                           # backup ASHA still on her one-time password
    assert client.get("/api/epidemic/tasks?kind=visit", headers=mary).status_code == 403
    client.post("/api/onboarding/password", headers=mary,
                json={"old_password": S["mary_pw"], "new_password": "mary-own-pass-26"})
    mary = H(client, asha(MARY), "mary-own-pass-26", fresh=True)
    assert {t["hh_id"] for t in client.get(f"/api/epidemic/tasks?kind=visit&response_id={rid}", headers=mary).json()} \
        >= {HOME}
    assert client.get(f"/api/epidemic/tasks?kind=visit&response_id={rid}", headers=H(client, asha(SUSAN))).json() == []
    jp = client.get(f"/api/epidemic/tasks?response_id={rid}", headers=H(client, "jphn")).json()
    assert any(t["owner_role"] == "jphn" for t in jp)


def test_sitrep_and_project_hub_carry_no_identifiers(client):
    rid = S["resp"]
    r = client.post(f"/api/epidemic/responses/{rid}/sitreps", headers=H(client, "mo"), json={"kind": "48h"})
    assert r.status_code == 200, r.text
    s = client.get(f"/api/epidemic/sitreps/{r.json()['id']}", headers=H(client, "dso")).json()
    md = s["markdown"]
    forbidden = [HEAD, PHONE, WHATSAPP, *REG_NAMES, *HOUSES, *(ids.display_household(h) for h in HOUSES),
                 "Puthenpurackal", "OBS-P-"]
    assert md and not [x for x in forbidden if x in md]
    assert "Edavanakkad" in md
    bad = md + f"\nVisited {ids.display_household(HOME)}"
    assert client.put(f"/api/epidemic/sitreps/{s['id']}", headers=H(client, "mo"),
                      json={"markdown": bad}).status_code == 400
    assert client.post(f"/api/epidemic/sitreps/{s['id']}/approve", headers=H(client, "dso")).status_code == 200
    hub = client.get(f"/api/epidemic/responses/{rid}/project-hub.json", headers=H(client, "coordinator"))
    assert hub.status_code == 200 and hub.json()["schema"] == "magics-project-hub/checklist@1"
    flat = hub.text
    assert not [x for x in forbidden if x in flat]


def test_day7_followup_and_jobs(client):
    from app import epidemic_jobs
    from tools import jobs
    la = H(client, asha(LAKSHMI))
    r = client.post(f"/api/epidemic/followups/{S['day7']}", headers=la,
                    json={"outcome": "recovered", "days_ill": 4, "work_days": 3, "school_days": 0, "care": "govt"})
    assert r.status_code == 200, r.text
    db = SessionLocal()
    try:
        out = jobs.run_epidemic(db)                   # the hourly job runs cleanly on this database
        assert "error" not in out and "followups" in out
        assert epidemic_jobs.run_all(db)["sitreps_48h"] == 0
    finally:
        db.close()


# ------------------------------------------------------------------ 6. printed water reports from this database

def test_water_reports_cli(client, capsys):
    from tools import camp_pack
    out_dir = os.path.join(_tmp, "camp_out")
    camp_pack.main(["--out", out_dir, "water-reports"])
    printed = capsys.readouterr().out.split()
    pdfs = [p for p in printed if p.endswith(".pdf")]
    assert len(pdfs) == 2 and all(os.path.getsize(p) > 1000 for p in pdfs)
    rows = camp_pack.collect_water_data(SessionLocal())
    assert any(r.get("hh_id") == HOME or r.get("code") == HOME or HOME in str(r) for r in rows)
