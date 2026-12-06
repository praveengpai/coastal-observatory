"""End-to-end walkthrough of the household QR design with one mock family (docs/HOUSEHOLD_QR_MODULE.md).

Fresh database, the real app (TestClient), in file order:
 admin uploads the geography (a Vypin-area panchayat, 2 wards mapped to a project site) -> household batch and
 bottle batch -> sampling day: paper add-on CSV for house A (no location), NIO export (house A's record carries
 the bottle code; house B's has only GPS -> proposal, coordinator confirms) -> lab CSV with W codes (one
 positive) -> staff activate house A's sticker on site 80 m from NIO's point (conflict) and a poor GPS reading
 -> shared sump bottle linking two flats -> camp case sheet linked by camp_id + OP number -> public page (ward
 aggregates only, "collecting" below 5 samples) -> OTP -> household /me shows the positive result -> illness
 report becomes an unverified signal -> queue counts -> ODK ingest of obs_tag_house and obs_office_entry.
"""
import io
import json
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids, otp, public, sync_odk  # noqa: E402
from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AddonResponse, AuditLog, Camp, CampCasesheet, CasesheetPII, DataIssue, Household,  # noqa: E402
                        HouseholdPII, IdspCase, NioRecord, Report, SampleLink, ScanCount, Site, User, WaterSample)
from app.security import hash_password  # noqa: E402

PW = "e2e-password-2026"
D, L = 7, 101                              # Ernakulam, LSGI 101 (a Vypin-area panchayat in this test)
A, B, F1, F2, T5, O6 = (ids.make_household(D, L, 1, n) for n in (1, 2, 3, 4, 5, 6))
W2_HOUSE = ids.make_household(D, L, 2, 1)
BOT = [ids.make_bottle(26, n) for n in range(1, 21)]      # issued: serials 1-20
TODAY = date.today()
PHONE_A = "9847012345"
NIO_A = (10.04500, 76.21500)               # NIO's point for house A
PHONE_B_LOC = (10.04700, 76.21600)         # house B, phone GPS
M_LAT = 1 / 111320.0                       # one metre of latitude in degrees


class Outbox(otp.OtpProvider):
    name = "test"

    def __init__(self):
        self.sent = []

    def send(self, phone, message):
        self.sent.append((phone, message))


@pytest.fixture(scope="module")
def box():
    b = Outbox()
    otp.set_provider(b)
    yield b
    otp.set_provider(None)


@pytest.fixture(scope="module")
def client(box):
    Base.metadata.drop_all(engine)          # a fresh database for this story
    init_db()
    db = SessionLocal()
    db.add(Site(code="VYP", label="Vypin (test)", site_type="village", lat=10.04, lon=76.21, active=True))
    for u, role in (("admin", "admin"), ("coordinator", "coordinator"), ("asha", "asha"), ("scientist", "scientist"),
                    ("dso", "dso")):
        db.add(User(username=u, full_name=u.title(), role=role, sites="*", password_hash=hash_password(PW)))
    db.commit()
    db.close()
    public.reset_limits()
    with TestClient(app) as c:
        yield c
    public.reset_limits()


_tok = {}


def H(client, user):
    if user not in _tok:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tok[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tok[user]


def upload(client, path, user, text, name="f.csv"):
    return client.post(path, headers=H(client, user), files={"file": (name, io.BytesIO(text.encode()), "text/csv")})


def q(model, **kw):
    db = SessionLocal()
    try:
        return db.query(model).filter_by(**kw).all()
    finally:
        db.close()


def get(model, key):
    db = SessionLocal()
    try:
        return db.get(model, key)
    finally:
        db.close()


def open_issues(kind, ref=None):
    return [i for i in q(DataIssue, kind=kind, status="open") if ref is None or i.ref == ref]


# ------------------------------------------------------------------ 1. admin set-up

def test_01_geography_upload_with_ward_site_mapping(client):
    csv_text = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml,"
                "site_code\n"
                "07,101,gp,Elamkunnapuzha,എളങ്കുന്നപ്പുഴ,221234,1,Ochanthuruth,ഓച്ചന്തുരുത്ത്,VYP\n"
                "07,101,gp,Elamkunnapuzha,എളങ്കുന്നപ്പുഴ,221234,2,Puthuvype,പുതുവൈപ്പ്,VYP\n")
    r = upload(client, "/api/geo/upload", "admin", csv_text)
    assert r.status_code == 200, r.text
    assert r.json() == {"lsgis_added": 1, "wards_added": 2, "errors": []}
    assert upload(client, "/api/geo/upload", "asha", csv_text).status_code == 403
    geo = client.get("/api/geo", headers=H(client, "asha")).json()
    ern = next(d for d in geo["districts"] if d["code"] == "07")
    lsgi = ern["lsgis"][0]
    assert lsgi["name_en"] == "Elamkunnapuzha" and [w["ward_no"] for w in lsgi["wards"]] == ["001", "002"]
    assert all(w["site_code"] == "VYP" for w in lsgi["wards"])


def test_02_household_and_bottle_batches(client):
    r = client.post("/api/households/batches", headers=H(client, "admin"),
                    json={"district": "07", "lsgi_no": "101", "ward_no": "1", "count": 10})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["first"] == A and b["first_display"] == ids.display_household(A) and b["end_house"] == 10
    r = client.post("/api/households/batches", headers=H(client, "admin"),
                    json={"district": "07", "lsgi_no": "101", "ward_no": "2", "count": 5})
    assert r.status_code == 200
    r = client.post("/api/bottles/batches", headers=H(client, "coordinator"), json={"count": 20, "year2": 26})
    assert r.status_code == 200, r.text
    assert r.json()["first"] == BOT[0] and r.json()["last"] == BOT[-1]
    assert client.post("/api/bottles/batches", headers=H(client, "asha"), json={"count": 5}).status_code == 403
    assert get(Household, A).status == "issued"


# ------------------------------------------------------------------ 2. sampling day

def test_03_paper_addon_csv_for_house_a_sets_no_location(client):
    header = ("hh_code,collected_on,collector,mode,consent,head_name,phone,house_name,landmark,members_total,n_under5,"
              "n_over60,households_sharing,sampled_source_kind,bottle_codes,ill_2wk,ill_count,ill_symptoms,"
              "workdays_lost,schooldays_lost,nio_record_ref\n")
    row = (f"{ids.display_household(A)},{TODAY.isoformat()},Lekha,paper,1,Thomas K,{PHONE_A},Kunnel House,"
           f"Near the church,5,1,2,1,open_well,{ids.display_bottle(BOT[0])},1,2,diarrhoea fever,3,2,\n")
    bad = f"{A[:-1]}9,{TODAY.isoformat()},Lekha,paper,1,,,,,,,,,,,,,,,,\n"
    r = upload(client, "/api/import/addon", "asha", header + row + bad)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["inserted"] == 1 and out["updated"] == 0
    assert len(out["errors"]) == 1 and out["errors"][0]["field"] == "hh_code"
    hh = get(Household, A)
    assert hh.status == "active" and hh.lat is None and hh.location_source in (None, "none")
    assert hh.site_code == "VYP"                       # from the ward -> site mapping
    assert get(HouseholdPII, A).phone == PHONE_A
    assert open_issues("location_pending", A)
    link = q(SampleLink, sample_id=BOT[0])
    assert len(link) == 1 and link[0].hh_id == A and link[0].method == "csv"


def test_04_house_b_tagged_on_site_by_phone(client):
    r = client.post(f"/api/hh/{B}/activate", headers=H(client, "asha"),
                    json={"lat": PHONE_B_LOC[0], "lon": PHONE_B_LOC[1], "accuracy_m": 9,
                          "captured_at": datetime.utcnow().isoformat() + "Z", "sticker_status": "on_wall",
                          "head_name": "Mary J", "phone": "9847099999"})
    assert r.status_code == 200, r.text
    assert r.json()["location"]["source"] == "phone" and not r.json()["location"]["pending"]


def test_05_nio_export_matches_by_bottle_and_proposes_by_gps(client):
    near_b = (PHONE_B_LOC[0] + 10 * M_LAT, PHONE_B_LOC[1])
    csv_text = ("id,date,time,latitude,longitude,sample_id,remarks,phone,collector_name\n"
                f"NIO-001,{TODAY.isoformat()},10:15,{NIO_A[0]},{NIO_A[1]},{ids.display_bottle(BOT[0])},well near church,"
                f"{PHONE_A},Dr Someone\n"
                f"NIO-002,{TODAY.isoformat()},10:40,{near_b[0]:.6f},{near_b[1]},,call 9847011111 for access,,Dr Someone\n"
                f"NIO-003,{TODAY.isoformat()},11:05,10.10000,76.30000,,,,Dr Someone\n")
    r = upload(client, "/api/import/nio", "coordinator", csv_text)
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["inserted"], out["matched"], out["proposed"], out["unmatched"]) == (3, 1, 1, 1), out
    # house A: location from NIO, sample carries the NIO record
    hh = get(Household, A)
    assert hh.location_source == "nio" and abs(hh.lat - NIO_A[0]) < 1e-9
    assert not open_issues("location_pending", A)
    s = get(WaterSample, BOT[0])
    assert s.nio_record_id == "NIO-001" and s.bottle_code == BOT[0]
    # raw NIO records keep no names or phones, not even inside free text
    for rec in q(NioRecord):
        blob = json.dumps(rec.raw)
        assert "Someone" not in blob and PHONE_A not in blob and "9847011111" not in blob, blob
    assert get(NioRecord, "NIO-001").phone_hash and PHONE_A not in get(NioRecord, "NIO-001").phone_hash


def test_06_coordinator_confirms_the_gps_proposal(client):
    items = client.get("/api/queues/nio_proposed", headers=H(client, "coordinator")).json()
    assert len(items) == 1 and items[0]["ref"] == "NIO-002" and items[0]["detail"]["hh_id"] == B
    assert items[0]["detail"]["distance_m"] <= 30
    r = client.post(f"/api/queues/{items[0]['id']}", headers=H(client, "coordinator"), json={"action": "confirm_match"})
    assert r.status_code == 200, r.text
    rec = get(NioRecord, "NIO-002")
    assert rec.match_status == "matched" and rec.matched_hh_id == B
    assert get(Household, B).location_source == "phone"          # NIO never overwrites a phone location
    assert not open_issues("nio_proposed")


def test_07_lab_csv_with_w_codes(client):
    rows = ["sample_id,method,result,ecoli_cfu,coliform_cfu,vibrio,amr_note,tested_on",
            f"{ids.display_bottle(BOT[0])},nio_lab,pos,12,40,,,{TODAY.isoformat()}"]
    r = upload(client, "/api/import/lab", "scientist", "\n".join(rows) + "\n")
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 1 and r.json()["skipped_rows"] == []
    v = client.get(f"/api/hh/{A}", headers=H(client, "asha")).json()
    smp = next(s for s in v["samples"] if s["sample_id"] == BOT[0])
    assert smp["result"]["positive"] is True and smp["result"]["ecoli_cfu"] == 12


# ------------------------------------------------------------------ 3. later visits

def test_08_sticker_activated_on_site_80m_from_nio_opens_conflict(client):
    lat = NIO_A[0] + 80 * M_LAT
    r = client.post(f"/api/hh/{A}/activate", headers=H(client, "asha"),
                    json={"lat": lat, "lon": NIO_A[1], "accuracy_m": 8, "sticker_status": "on_wall"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["location"]["source"] == "phone" and not v["location"]["pending"]
    assert v["sticker_status"] == "on_wall"
    conflict = open_issues("location_conflict", A)
    assert len(conflict) == 1 and 75 <= conflict[0].detail["distance_m"] <= 85
    assert conflict[0].detail["nio"]["nio_id"] == "NIO-001"


def test_09_poor_gps_reading_is_flagged_not_used(client):
    before = get(Household, A)
    r = client.post(f"/api/hh/{A}/location", headers=H(client, "asha"),
                    json={"lat": before.lat + 0.001, "lon": before.lon, "accuracy_m": 120})
    assert r.status_code == 200, r.text
    assert r.json()["stored"] is False and r.json()["good"] is False
    after = get(Household, A)
    assert (after.lat, after.loc_accuracy_m) == (before.lat, before.loc_accuracy_m)
    assert open_issues("gps_poor", A)
    # out-of-range coordinates are refused
    assert client.post(f"/api/hh/{A}/location", headers=H(client, "asha"),
                       json={"lat": 123, "lon": 76, "accuracy_m": 5}).status_code == 422


def test_10_shared_sump_bottle_links_two_flats(client):
    for code, flat in ((F1, "1A"), (F2, "1B")):
        r = client.post(f"/api/hh/{code}/activate", headers=H(client, "asha"),
                        json={"lat": 10.0480, "lon": 76.2170, "accuracy_m": 6, "flat_no": flat,
                              "premises_id": "VYP-BLDG-01", "sticker_status": "inside_door"})
        assert r.status_code == 200, r.text
    r1 = client.post(f"/api/hh/{F1}/samples", headers=H(client, "asha"),
                     json={"bottle_code": ids.display_bottle(BOT[4]), "method": "scan", "scope": "shared",
                           "source_kind": "sump"})
    assert r1.status_code == 200, r1.text
    src = r1.json()["source_id"]
    assert src and src.startswith("SRC-")
    r2 = client.post(f"/api/hh/{F2}/samples", headers=H(client, "asha"),
                     json={"bottle_code": BOT[4], "method": "manual", "scope": "shared"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["source_id"] == src and r2.json()["issues"] == []
    assert not open_issues("bottle_reused")
    for code in (F1, F2):
        v = client.get(f"/api/hh/{code}", headers=H(client, "asha")).json()
        assert [s["source_id"] for s in v["sources"]] == [src] and v["sources"][0]["shared"] is True
        assert any(s["sample_id"] == BOT[4] and s["scope"] == "shared" for s in v["samples"])
    # the same bottle at a third house as "this house" is a reuse
    r3 = client.post(f"/api/hh/{B}/samples", headers=H(client, "asha"),
                     json={"bottle_code": BOT[4], "method": "manual", "scope": "this_house"})
    assert r3.status_code == 200 and "bottle_reused" in r3.json()["issues"]


def test_11_camp_casesheet_linked_to_house_a(client):
    db = SessionLocal()
    db.add(Camp(camp_id="C-07-261213-1", name="Vypin camp 1", camp_date=TODAY, site_code="VYP"))
    cs = CampCasesheet(camp_id="C-07-261213-1", op_no=47, age=64, sex="f",
                       registered_at=datetime.utcnow() - timedelta(days=40))
    db.add(cs)
    db.flush()
    db.add(CasesheetPII(casesheet_id=cs.id, name="Annamma Thomas", phone=PHONE_A))
    db.commit()
    db.close()
    counts = client.get("/api/queues", headers=H(client, "coordinator")).json()
    assert counts["unlinked_casesheet"] == 1
    r = client.post(f"/api/hh/{A}/members", headers=H(client, "asha"), json={"camp_id": "c-07-261213-1", "op_no": 47})
    assert r.status_code == 200, r.text
    pid = r.json()["person_id"]
    cs = q(CampCasesheet, camp_id="C-07-261213-1", op_no=47)[0]
    assert cs.link_status == "household" and cs.linked_hh_id == A and cs.person_id == pid
    v = client.get(f"/api/hh/{A}", headers=H(client, "asha")).json()
    assert {"person_id": pid, "age": 64, "sex": "f", "name": "Annamma Thomas"} in v["members"]
    assert v["head"]["phone"] == PHONE_A
    # non-PII roles see the house without names or phones
    v = client.get(f"/api/hh/{A}", headers=H(client, "scientist")).json()
    assert "head" not in v and all("name" not in m for m in v["members"])
    assert client.get("/api/queues", headers=H(client, "coordinator")).json()["unlinked_casesheet"] == 0


# ------------------------------------------------------------------ 4. public page, OTP, household view

def _public(client, code):
    public.reset_limits()
    r = client.get(f"/api/public/h/{code}")
    assert r.status_code == 200, r.text
    return r.json()


def test_12_public_page_shows_ward_aggregates_only(client):
    d = _public(client, A)
    assert d["valid"] is True and d["active"] is True and d["display"] == ids.display_household(A)
    assert d["ward"]["lsgi_name_en"] == "Elamkunnapuzha" and d["ward"]["ward_no"] == "001"
    assert d["ward_water"]["status"] == "collecting"           # 1 tested sample in the ward: below 5
    assert d["ward_water"]["tested"] is None and d["ward_water"]["unsafe"] is None
    text = json.dumps(d, ensure_ascii=False)
    for secret in (PHONE_A, "Thomas", "Kunnel", "church", BOT[0], ids.display_bottle(BOT[0]), str(NIO_A[0])[:7],
                   "Annamma", "lat", "head"):
        assert secret not in text, secret
    # five tested samples: numbers appear, still for the ward only
    rows = ["sample_id,method,result,ecoli_cfu,coliform_cfu,vibrio,amr_note,tested_on",
            f"{BOT[4]},nio_lab,neg,0,2,,,{TODAY.isoformat()}"]
    for n in (5, 6, 7):
        r = client.post(f"/api/hh/{B}/samples", headers=H(client, "asha"),
                        json={"bottle_code": BOT[n], "method": "manual"})
        assert r.status_code == 200
        rows.append(f"{BOT[n]},nio_lab,neg,0,1,,,{TODAY.isoformat()}")
    assert upload(client, "/api/import/lab", "scientist", "\n".join(rows) + "\n").json()["imported"] == 4
    d = _public(client, A)
    ww = d["ward_water"]
    assert ww["status"] in ("green", "amber", "red") and ww["tested"] == 5 and ww["unsafe"] == 1
    w = client.get("/api/wards/water", headers=H(client, "dso")).json()
    row = next(x for x in w["wards"] if x["ward_no"] == "001")
    assert row["tested"] == 5 and row["unsafe"] == 1
    # ward 2 has nothing: collecting, and an issued-but-unvisited code is valid but not active
    d2 = _public(client, W2_HOUSE)
    assert d2["valid"] is True and d2["active"] is False and d2["ward_water"]["status"] == "collecting"
    # scans are counted per ward per day only; the audit log never holds the code
    assert sum(r.n for r in q(ScanCount)) >= 3
    paths = [a.path for a in q(AuditLog)]
    assert "/api/public/h/*" in paths
    assert not any(A in p or ids.display_household(A) in p for p in paths if p.startswith("/api/public"))


def test_13_otp_flow_neutral_hashed_limited(client, box):
    public.reset_limits()
    neutral = client.post(f"/api/public/h/{A}/otp", json={"phone": "9000000000"}).json()
    assert box.sent == []
    right = client.post(f"/api/public/h/{A}/otp", json={"phone": "+91 " + PHONE_A}).json()
    assert right == neutral                                   # same answer whether or not the phone matches
    assert len(box.sent) == 1
    code = box.sent[-1][1].split("code is ")[1][:6]
    db = SessionLocal()
    row = db.query(otp.HouseholdOtp).order_by(otp.HouseholdOtp.id.desc()).first()
    assert code not in row.otp_hash and PHONE_A not in row.key_hash
    db.close()
    bad = client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": "000000" if code != "000000" else "111111"})
    assert bad.status_code == 400
    ok = client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": code})
    assert ok.status_code == 200, ok.text
    tok = ok.json()["token"]
    assert client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": code}).status_code == 400  # used
    # the household token opens nothing on the staff side, and nothing for another house
    assert client.get(f"/api/hh/{A}", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert client.get(f"/api/public/h/{B}/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    # three wrong attempts burn the code; an expired code fails
    public.reset_limits()
    client.post(f"/api/public/h/{A}/otp", json={"phone": PHONE_A})
    code2 = box.sent[-1][1].split("code is ")[1][:6]
    wrong = "123456" if code2 != "123456" else "654321"
    for _ in range(3):
        assert client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": wrong}).status_code == 400
    assert client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": code2}).status_code == 400
    public.reset_limits()
    client.post(f"/api/public/h/{A}/otp", json={"phone": PHONE_A})
    code3 = box.sent[-1][1].split("code is ")[1][:6]
    db = SessionLocal()
    row = db.query(otp.HouseholdOtp).order_by(otp.HouseholdOtp.id.desc()).first()
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    assert client.post(f"/api/public/h/{A}/otp/verify", json={"phone": PHONE_A, "otp": code3}).status_code == 400
    # rate limit on OTP requests
    public.reset_limits()
    codes = [client.post(f"/api/public/h/{A}/otp", json={"phone": "9000000001"}).status_code for _ in range(8)]
    assert 429 in codes
    pytest.e2e_token = tok


def test_14_household_me_shows_positive_result(client):
    public.reset_limits()
    h = {"Authorization": f"Bearer {pytest.e2e_token}"}
    me = client.get(f"/api/public/h/{A}/me", headers=h)
    assert me.status_code == 200, me.text
    m = me.json()
    w = next(x for x in m["water"] if x["sample"] == ids.display_bottle(BOT[0]))
    assert w["verdict"] == "unsafe" and w["ecoli_cfu"] == 12
    assert any(r["key"] == "boil" for r in m["reminders"])
    assert "Annamma" not in json.dumps(m, ensure_ascii=False)       # no individual health details
    rep = client.get(f"/api/public/h/{A}/report", headers=h)
    assert rep.status_code == 200 and "Contamination found" in rep.text
    assert client.get(f"/api/public/h/{A}/me").status_code == 401


def test_15_shared_sump_result_reaches_both_flats():
    db = SessionLocal()
    try:
        for code in (F1, F2):
            water = public.household_water(db, code)
            assert any(x["sample"] == ids.display_bottle(BOT[4]) and x["verdict"] == "safe" for x in water), code
    finally:
        db.close()


def test_16_report_illness_becomes_unverified_signal(client):
    public.reset_limits()
    h = {"Authorization": f"Bearer {pytest.e2e_token}"}
    r = client.post(f"/api/public/h/{A}/report-illness", headers=h,
                    json={"ill_count": 2, "symptoms": ["diarrhoea", "vomiting"], "days_ill": 2, "workdays_lost": 1})
    assert r.status_code == 200, r.text
    reps = q(Report, hh_id=A, reporter_role="public")
    assert len(reps) == 1 and reps[0].site_code == "VYP" and reps[0].person_id is None
    cases = q(IdspCase, hh_id=A)
    assert cases and all(c.status == "unverified" for c in cases)
    assert client.post(f"/api/public/h/{A}/report-illness",
                       json={"ill_count": 1, "symptoms": ["fever"], "days_ill": 1}).status_code == 401
    public.reset_limits()
    assert client.post(f"/api/public/h/{A}/request-test").status_code == 200


# ------------------------------------------------------------------ 5. queues and ODK

def test_17_queue_counts(client):
    counts = client.get("/api/queues", headers=H(client, "coordinator")).json()
    expected = {"location_conflict": 1, "gps_poor": 1, "nio_unmatched": 1, "nio_proposed": 0, "bottle_reused": 1,
                "unknown_bottle": 0, "unlinked_casesheet": 0, "test_requested": 1, "location_pending": 0,
                "bad_code": 0}
    assert {k: counts[k] for k in expected} == expected, counts
    unmatched = client.get("/api/queues/nio_unmatched", headers=H(client, "asha")).json()
    assert unmatched[0]["ref"] == "NIO-003"
    conflict = client.get("/api/queues/location_conflict", headers=H(client, "asha")).json()[0]
    assert conflict["household"]["code"] == A and conflict["display"] == ids.display_household(A)
    assert client.get("/api/queues", headers=H(client, "dso")).status_code == 403


def test_18_odk_obs_tag_house_submission(client):
    sub = {
        "__id": "uuid:tag-0001", "__system": {"submissionDate": datetime.utcnow().isoformat() + "Z",
                                              "reviewState": None, "submitterName": "asha-phone-3"},
        "start": "2026-12-07T09:00:00.000+05:30", "end": "2026-12-07T09:12:00.000+05:30",
        "today": TODAY.isoformat(), "hh_method": "scan", "hh_scan": f"http://localhost:8000/h/{T5}", "hh_code": T5,
        "loc": "10.049 76.218 2.0 8.5", "loc_accuracy_m": "8.5", "sticker_status": "on_wall",
        "head_name": "Joseph P", "phone": "9847022222", "house_name": "Pallath", "landmark": "", "flat_no": "",
        "premises_id": "",
        "bottles": [{"bottle_method": "scan", "bottle_scan": ids.display_bottle(BOT[10]), "bottle_code": BOT[10],
                     "scope": "this_house", "source_kind": "open_well"},
                    {"bottle_method": "type", "bottle_typed": BOT[11], "bottle_code": BOT[11], "scope": "shared",
                     "source_kind": "public_tap", "__id": "x"}],
        "bottles@odata.navigationLink": "Submissions('uuid:tag-0001')/bottles",
        "nio_record_ref": "", "consent": "yes", "members_total": "4", "n_under5": "1", "n_over60": "1",
        "households_sharing": "3", "sampled_source_kind": "open_well", "ill_2wk": "no",
    }
    db = SessionLocal()
    try:
        assert sync_odk.ingest(db, "obs_tag_house", sub)
        db.commit()
        assert sync_odk.ingest(db, "obs_tag_house", sub)      # re-sync is idempotent
        db.commit()
    finally:
        db.close()
    hh = get(Household, T5)
    assert hh.status == "active" and hh.location_source == "phone" and hh.loc_accuracy_m == 8.5
    assert abs(hh.lat - 10.049) < 1e-9 and hh.sticker_status == "on_wall"
    links = {l.sample_id: l for l in q(SampleLink, hh_id=T5)}
    assert set(links) >= {BOT[10], BOT[11]} and links[BOT[11]].scope == "shared" and links[BOT[10]].method == "form"
    adds = q(AddonResponse, hh_id=T5)
    assert len(adds) == 1 and adds[0].mode == "phone" and adds[0].members_total == 4 and adds[0].ill_2wk is False
    assert get(HouseholdPII, T5).head_name == "Joseph P"


def test_19_odk_obs_office_entry_never_sets_location(client):
    sub = {
        "__id": "uuid:office-0001", "__system": {"submissionDate": datetime.utcnow().isoformat() + "Z"},
        "today": TODAY.isoformat(), "collected_on": (TODAY - timedelta(days=1)).isoformat(), "collector": "Lekha",
        "hh_method": "type", "hh_typed": ids.display_household(O6), "hh_code": O6,
        "loc": "10.05 76.22 0 3", "gps": {"type": "Point", "coordinates": [76.22, 10.05, 0]},   # must be ignored
        "head_name": "Ravi", "phone": "9847033333",
        "bottles": [{"bottle_method": "type", "bottle_typed": BOT[12], "bottle_code": BOT[12], "scope": "this_house",
                     "source_kind": "piped"}],
        "consent": "yes", "members_total": "3", "ill_2wk": "yes", "ill_count": "1", "ill_symptoms": "fever",
        "workdays_lost": "2", "schooldays_lost": "0", "sampled_source_kind": "piped",
    }
    db = SessionLocal()
    try:
        sync_odk.ingest(db, "obs_office_entry", sub)
        db.commit()
    finally:
        db.close()
    hh = get(Household, O6)
    assert hh.status == "active" and hh.lat is None and hh.location_source in (None, "none")
    assert open_issues("location_pending", O6)
    a = q(AddonResponse, hh_id=O6)[0]
    assert a.mode == "paper" and a.collected_on == TODAY - timedelta(days=1) and a.ill_symptoms == "fever"
    assert q(SampleLink, hh_id=O6)[0].sample_id == BOT[12]
    # a code that was never issued opens bad_code and creates nothing
    db = SessionLocal()
    try:
        sync_odk.ingest(db, "obs_office_entry", {**sub, "__id": "uuid:office-0002",
                                                 "hh_code": ids.make_household(D, L, 1, 999)})
        db.commit()
    finally:
        db.close()
    assert get(Household, ids.make_household(D, L, 1, 999)) is None
    assert open_issues("bad_code", ids.make_household(D, L, 1, 999))


# ------------------------------------------------------------------ 6. uploads and printing

def test_20_uploads_are_type_checked_and_size_limited(client):
    import base64
    h = H(client, "asha")
    svg = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>").decode()
    r = client.post(f"/api/hh/{B}/samples", headers=h, json={"bottle_code": BOT[15], "method": "photo", "photo_b64": svg})
    assert r.status_code == 415
    jpg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 100).decode()
    r = client.post(f"/api/hh/{B}/samples", headers=h, json={"bottle_code": BOT[15], "method": "photo", "photo_b64": jpg})
    assert r.status_code == 200, r.text
    path = q(SampleLink, sample_id=BOT[15])[0].photo_path
    assert path.endswith(".jpg") and os.path.realpath(path).startswith(os.path.realpath(os.environ["OBS_UPLOAD_DIR"]))
    r = client.post(f"/api/hh/{B}/samples", headers=h,
                    json={"bottle_code": "../../etc/passwd", "method": "photo", "photo_b64": jpg})
    assert r.status_code == 422
    r = client.post("/api/bottles/decode", headers=h, files={"photo": ("x.html", io.BytesIO(b"<html>"), "text/html")})
    assert r.status_code == 200 and r.json()["code"] is None
    r = client.post("/api/bottles/decode", headers=h,
                    files={"photo": ("x.jpg", io.BytesIO(b"\xff\xd8\xff" + b"0" * 8_000_001), "image/jpeg")})
    assert r.status_code == 413


def test_21_kl_household_stickers_hold_only_the_url(tmp_path):
    from tools import stickers
    path, n = stickers.make_kl(7, 101, 1, 1, 3, out_dir=str(tmp_path), base_url="https://obs.example.org")
    assert n == 3 and os.path.getsize(path) > 1000
    data = open(path, "rb").read()
    assert b"Thomas" not in data and PHONE_A.encode() not in data
