"""Household QR module: staff API, imports, queues, ODK ingest (docs/HOUSEHOLD_QR_BRIEF.md).

The tests run in file order and build one story: issue codes -> activate -> location -> bottles -> members ->
paper add-on CSV -> NIO export -> queues -> ward water -> privacy -> lab import -> ODK forms.
"""
import io
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids, sync_odk  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AuditLog, Camp, CampCasesheet, CasesheetPII, DataIssue, Household, HouseholdPII,  # noqa: E402
                        NioRecord, WaterSample)
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
D, L, W = 7, 901, 1                     # Ernakulam, test LSGI 901, ward 001
HH = [ids.make_household(D, L, W, n) for n in range(1, 7)]       # issued below: houses 1-6
NOT_ISSUED = ids.make_household(D, L, W, 50)
BAD_HH = HH[0][:-1] + str((int(HH[0][-1]) + 1) % 10)              # wrong check digit
B = [ids.make_bottle(26, n) for n in range(1, 11)]                # issued below: serials 1-10
UNKNOWN_BOTTLE = ids.make_bottle(26, 900000)
TODAY = date.today().isoformat()
H1 = (9.9700, 76.2400)


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    with TestClient(app) as c:
        yield c


_tokens = {}


def login(client, user):
    if user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


def issues(kind, ref=None, status="open"):
    db = SessionLocal()
    try:
        q = db.query(DataIssue).filter_by(kind=kind, status=status)
        if ref:
            q = q.filter_by(ref=ref)
        return q.all()
    finally:
        db.close()


def hh_row(code):
    db = SessionLocal()
    try:
        return db.get(Household, code)
    finally:
        db.close()


# ------------------------------------------------------------------ geography and batches

def test_districts_seeded_south_to_north_and_geo_upload(client):
    h = login(client, "coordinator")
    geo = client.get("/api/geo", headers=h).json()
    codes = [d["code"] for d in geo["districts"]]
    assert codes == [f"{i:02d}" for i in range(1, 15)]
    assert geo["districts"][0]["name_en"] == "Thiruvananthapuram" and geo["districts"][-1]["name_en"] == "Kasaragod"
    csv_text = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml,"
                "site_code\n7,901,gp,Test Panchayat,ടെസ്റ്റ്,999901,1,Beach Ward,കടപ്പുറം,DC2\n"
                "99,1,gp,Nowhere,,,1,X,,\n")
    r = client.post("/api/geo/upload", files={"file": ("geo.csv", csv_text, "text/csv")}, headers=h).json()
    assert r["lsgis_added"] == 1 and r["wards_added"] == 1 and r["errors"][0]["row"] == 3
    ern = next(d for d in client.get("/api/geo", headers=h).json()["districts"] if d["code"] == "07")
    assert ern["lsgis"][0]["lsgi_no"] == "901" and ern["lsgis"][0]["wards"][0]["ward_no"] == "001"
    assert client.post("/api/geo/upload", files={"file": ("g.csv", csv_text, "text/csv")},
                       headers=login(client, "asha")).status_code == 403


def test_batches(client):
    h = login(client, "coordinator")
    r = client.post("/api/households/batches", json={"district": "07", "lsgi_no": "901", "ward_no": "1", "count": 6},
                    headers=h).json()
    assert r["first"] == HH[0] and r["last"] == HH[5] and r["batch_id"]
    assert client.post("/api/households/batches", json={"district": "07", "lsgi_no": "901", "ward_no": "1",
                                                        "start_house": 3, "count": 2}, headers=h).status_code == 409
    b = client.post("/api/bottles/batches", json={"count": 10, "year2": 26}, headers=h).json()
    assert b["first"] == B[0] and b["last"] == B[9] and b["first_display"] == ids.display_bottle(B[0])
    assert len(client.get("/api/bottles/batches", headers=h).json()) == 1
    assert len(client.get("/api/households/batches", headers=h).json()) == 1
    assert client.post("/api/bottles/batches", json={"count": 5}, headers=login(client, "asha")).status_code == 403


def test_lookup_unknown_and_invalid(client):
    h = login(client, "asha")
    r = client.get(f"/api/hh/{NOT_ISSUED}", headers=h)
    assert r.status_code == 404 and r.json() == {"detail": "unknown", "valid": True}
    r = client.get(f"/api/hh/{BAD_HH}", headers=h)
    assert r.status_code == 404 and r.json()["valid"] is False
    issued = client.get(f"/api/hh/{ids.display_household(HH[5])}", headers=h).json()
    assert issued["status"] == "issued" and issued["code"] == HH[5] and issued["ward"]["ward_name"] == "Beach Ward"


# ------------------------------------------------------------------ activation and location

def test_activate_rejects_bad_and_unissued_codes(client):
    h = login(client, "asha")
    r = client.post(f"/api/hh/{BAD_HH}/activate", json={}, headers=h)
    assert r.status_code == 409 and r.json()["valid"] is False
    r = client.post(f"/api/hh/{NOT_ISSUED}/activate", json={}, headers=h)
    assert r.status_code == 409 and r.json()["valid"] is True
    assert issues("bad_code", NOT_ISSUED) and issues("bad_code", BAD_HH)
    assert client.post("/api/hh/ZZ-999/activate", json={}, headers=h).status_code == 409   # legacy not on record


def test_activate_with_good_gps(client):
    h = login(client, "asha")
    r = client.post(f"/api/hh/{ids.display_household(HH[0])}/activate",
                    json={"lat": H1[0], "lon": H1[1], "accuracy_m": 12, "sticker_status": "on_wall",
                          "head_name": "Mary Joseph", "phone": "9447000001", "house_name": "Kadal Veedu"},
                    headers=h)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["status"] == "active" and v["location"]["pending"] is False and v["location"]["source"] == "phone"
    assert v["head"]["name"] == "Mary Joseph" and v["ward"]["site_code"] == "DC2"
    assert v["qr_url"].endswith(f"/h/{HH[0]}")
    assert not issues("location_pending", HH[0])


def test_poor_gps_is_stored_but_flagged_then_cleared(client):
    h = login(client, "asha")
    v = client.post(f"/api/hh/{HH[1]}/activate", json={"lat": 9.9800, "lon": 76.2500, "accuracy_m": 120},
                    headers=h).json()
    assert v["location"]["pending"] is True and v["location"]["lat"] == 9.98
    assert issues("gps_poor", HH[1]) and issues("location_pending", HH[1])
    r = client.post(f"/api/hh/{HH[1]}/location", json={"lat": 9.9801, "lon": 76.2501, "accuracy_m": 8},
                    headers=h).json()
    assert r["pending"] is False and r["location"]["accuracy_m"] == 8
    assert not issues("gps_poor", HH[1]) and not issues("location_pending", HH[1])
    # a later poor reading does not overwrite the good one
    client.post(f"/api/hh/{HH[1]}/location", json={"lat": 9.99, "lon": 76.26, "accuracy_m": 300}, headers=h)
    assert hh_row(HH[1]).lat == 9.9801


# ------------------------------------------------------------------ bottles

def test_link_bottles_issued_unknown_reused_shared(client):
    h = login(client, "asha")
    r = client.post(f"/api/hh/{HH[0]}/samples", json={"bottle_code": ids.display_bottle(B[0]), "method": "scan",
                                                      "scope": "this_house", "source_kind": "open_well"},
                    headers=h).json()
    assert r["sample_id"] == B[0] and r["verified"] is True and r["issues"] == []
    r = client.post(f"/api/hh/{HH[0]}/samples", json={"bottle_code": UNKNOWN_BOTTLE, "method": "manual"},
                    headers=h).json()
    assert r["verified"] is False and "unknown_bottle" in r["issues"] and issues("unknown_bottle", UNKNOWN_BOTTLE)
    r = client.post(f"/api/hh/{HH[1]}/samples", json={"bottle_code": B[0], "method": "manual"}, headers=h).json()
    assert "bottle_reused" in r["issues"]
    assert set(issues("bottle_reused", B[0])[0].detail["households"]) == {HH[0], HH[1]}
    s1 = client.post(f"/api/hh/{HH[0]}/samples", json={"bottle_code": B[1], "scope": "shared",
                                                       "source_kind": "public_well", "method": "scan"}, headers=h).json()
    s2 = client.post(f"/api/hh/{HH[1]}/samples", json={"bottle_code": B[1], "scope": "shared", "method": "scan"},
                     headers=h).json()
    assert s1["source_id"] and s1["source_id"] == s2["source_id"] and s2["issues"] == []
    assert not issues("bottle_reused", B[1])
    v = client.get(f"/api/hh/{HH[1]}", headers=h).json()
    assert v["sources"][0]["shared"] is True and v["sources"][0]["kind"] == "public_well"
    assert {s["sample_id"] for s in v["samples"]} >= {B[0], B[1]}
    assert client.post(f"/api/hh/{HH[0]}/samples", json={"bottle_code": "W26-000001-9"}, headers=h).status_code == 422


def test_bottle_photo_decode(client):
    import numpy as np
    import zxingcpp
    from PIL import Image
    img = Image.fromarray(np.array(zxingcpp.create_barcode(B[2], zxingcpp.BarcodeFormat.Code128).to_image(scale=4)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    h = login(client, "asha")
    r = client.post("/api/bottles/decode", files={"photo": ("b.png", buf.getvalue(), "image/png")}, headers=h).json()
    assert r == {"code": B[2], "display": ids.display_bottle(B[2]), "valid": True, "kind": "bottle"}
    r = client.post("/api/bottles/decode", files={"photo": ("x.png", b"not an image", "image/png")}, headers=h).json()
    assert r["code"] is None


# ------------------------------------------------------------------ members

def test_members_via_casesheet_person_and_new(client):
    db = SessionLocal()
    db.add(Camp(camp_id="C-07-261213-1", name="Vypin camp", camp_date=date(2026, 12, 13)))
    cs = CampCasesheet(camp_id="C-07-261213-1", op_no=47, age=64, sex="f", registered_at=datetime.utcnow())
    old = CampCasesheet(camp_id="C-07-261213-1", op_no=48, age=30, sex="m",
                        registered_at=datetime.utcnow() - timedelta(days=40))
    db.add_all([cs, old])
    db.flush()
    db.add(CasesheetPII(casesheet_id=cs.id, name="Thresiamma", phone="9447000047"))
    db.commit()
    db.close()
    h = login(client, "asha")
    r = client.post(f"/api/hh/{HH[0]}/members", json={"camp_id": "C-07-261213-1", "op_no": 47}, headers=h).json()
    assert r["how"] == "casesheet" and r["person_id"].startswith("OBS-P-9")
    new = client.post(f"/api/hh/{HH[0]}/members", json={"age": 8, "sex": "m", "name": "Kunju"}, headers=h).json()
    assert new["person_id"] != r["person_id"]
    moved = client.post(f"/api/hh/{HH[1]}/members", json={"person_id": new["person_id"]}, headers=h).json()
    assert moved["how"] == "person_id"
    v = client.get(f"/api/hh/{HH[0]}", headers=h).json()
    assert [m["name"] for m in v["members"]] == ["Thresiamma"] and v["members"][0]["age"] == 64
    assert client.post(f"/api/hh/{HH[0]}/members", json={"camp_id": "C-07-261213-1", "op_no": 99},
                       headers=h).status_code == 404
    assert client.post(f"/api/hh/{HH[0]}/members", json={}, headers=h).status_code == 422


# ------------------------------------------------------------------ paper add-on CSV

ADDON_HEADER = ("hh_code,collected_on,collector,mode,consent,head_name,phone,house_name,landmark,members_total,n_under5,"
                "n_over60,households_sharing,sampled_source_kind,bottle_codes,ill_2wk,ill_count,ill_symptoms,"
                "workdays_lost,schooldays_lost,nio_record_ref\n")


def test_addon_csv_with_error_rows_and_idempotent_reupload(client):
    h = login(client, "coordinator")
    rows = (f"{ids.display_household(HH[2])},{TODAY},Anitha,paper,1,Raju P,9447000003,Thoppil,Near church,5,1,2,1,"
            f"open_well,{B[2]} {B[3]},1,2,diarrhoea fever,3,2,\n"
            f"{BAD_HH},{TODAY},Anitha,paper,1,,,,,4,0,0,1,,,0,,,,,\n"
            f"{HH[4]},{TODAY},Anitha,paper,1,,,,,4,0,0,1,borewell,,1,1,headache,,,\n"
            f"{HH[4]},12/12/2026,Anitha,paper,,,,,,,,,,,,,,,,,\n")
    r = client.post("/api/import/addon", files={"file": ("a.csv", ADDON_HEADER + rows, "text/csv")}, headers=h).json()
    assert r["inserted"] == 1 and r["updated"] == 0
    fields = {(e["row"], e["field"]) for e in r["errors"]}
    assert (3, "hh_code") in fields and (4, "ill_symptoms") in fields and (5, "collected_on") in fields
    assert (5, "consent") in fields
    r2 = client.post("/api/import/addon", files={"file": ("a.csv", ADDON_HEADER + rows, "text/csv")}, headers=h).json()
    assert r2["inserted"] == 0 and r2["updated"] == 1
    v = client.get(f"/api/hh/{HH[2]}", headers=login(client, "asha")).json()
    assert v["status"] == "active" and v["location"]["pending"] is True and v["location"]["lat"] is None
    assert v["head"]["name"] == "Raju P" and v["addon_latest"]["ill_symptoms"] == "diarrhoea fever"
    assert v["addon_latest"]["mode"] == "paper" and {s["sample_id"] for s in v["samples"]} == {B[2], B[3]}
    assert issues("location_pending", HH[2])


# ------------------------------------------------------------------ NIO export

def test_nio_import_matching(client):
    h = login(client, "coordinator")
    near = H1[0] + 0.00008                                   # ~9 m from household 1
    far = H1[0] + 0.0018                                     # ~200 m
    text = ("id,date,time,latitude,longitude,sample_id,remarks,phone,owner_name\n"
            f"N1,{TODAY},09:10,9.9600,76.2300,{ids.display_bottle(B[2])},,9447000003,Raju\n"
            f"N2,{TODAY},09:30,9.9610,76.2310,,house {ids.display_household(HH[3])} by the canal,,\n"
            f"N3,{TODAY},10:00,{near},{H1[1]},,,,\n"
            f"N4,{TODAY},10:30,{far},{H1[1]},{B[0]},,,\n"
            f"N5,{TODAY},11:00,10.5000,76.9000,,nothing useful,,\n")
    r = client.post("/api/import/nio", files={"file": ("nio.csv", text, "text/csv")}, headers=h).json()
    assert (r["inserted"], r["matched"], r["proposed"], r["unmatched"]) == (5, 3, 1, 1), r
    db = SessionLocal()
    n1, n3 = db.get(NioRecord, "N1"), db.get(NioRecord, "N3")
    assert n1.match_status == "matched" and n1.matched_hh_id == HH[2] and n1.phone_hash
    assert "phone" not in n1.raw and "owner_name" not in n1.raw and "9447000003" not in str(n1.raw)
    assert n3.match_status == "proposed" and n3.matched_hh_id == HH[0]
    assert db.get(NioRecord, "N2").matched_hh_id == HH[3]
    assert db.get(WaterSample, B[2]).nio_record_id == "N1"
    db.close()
    hh3 = hh_row(HH[2])
    assert hh3.location_source == "nio" and hh3.lat == 9.96          # paper household: NIO fills location
    hh1 = hh_row(HH[0])
    assert hh1.location_source == "phone" and hh1.lat == H1[0]        # phone location kept, conflict flagged
    conflict = issues("location_conflict", HH[0])
    assert conflict and conflict[0].detail["distance_m"] >= 150
    # re-upload is idempotent
    r = client.post("/api/import/nio", files={"file": ("nio.csv", text, "text/csv")}, headers=h).json()
    assert r["inserted"] == 0 and r["updated"] == 5 and r["matched"] == 3


def test_nio_mapping_setting(client):
    h = login(client, "admin")
    assert client.post("/api/admin/settings/nio-mapping", json={"bottle": "Bottle No"}, headers=h).json()["ok"]
    m = client.get("/api/admin/settings/nio-mapping", headers=h).json()["mapping"]
    assert m["bottle"] == "Bottle No" and m["lat"] == "latitude"
    text = f"Record,Bottle No,date,latitude,longitude\nN6,{B[3]},{TODAY},9.96,76.23\n"
    r = client.post("/api/import/nio", files={"file": ("nio.csv", text, "text/csv")}, headers=h).json()
    assert r["matched"] == 1      # B[3] belongs to household 3 (paper CSV)
    client.post("/api/admin/settings/nio-mapping", json={}, headers=h)


# ------------------------------------------------------------------ queues

def test_queues(client):
    h = login(client, "coordinator")
    counts = client.get("/api/queues", headers=h).json()
    assert counts["nio_proposed"] == 1 and counts["nio_unmatched"] == 1 and counts["location_conflict"] == 1
    assert counts["unknown_bottle"] >= 1 and counts["bottle_reused"] == 1 and counts["unlinked_casesheet"] == 1
    assert counts["location_pending"] == 0      # household 3 was located by NIO
    prop = client.get("/api/queues/nio_proposed", headers=h).json()[0]
    assert prop["detail"]["hh_id"] == HH[0] and prop["detail"]["distance_m"] <= 30 and prop["detail"]["date"] == TODAY
    cs = client.get("/api/queues/unlinked_casesheet", headers=h).json()[0]
    assert cs["ref"] == "C-07-261213-1/048"
    r = client.post(f"/api/queues/{prop['id']}", json={"action": "confirm_match"}, headers=h).json()
    assert r["status"] == "resolved"
    db = SessionLocal()
    assert db.get(NioRecord, "N3").match_status == "matched"
    db.close()
    un = client.get("/api/queues/nio_unmatched", headers=h).json()[0]
    assert client.post(f"/api/queues/{un['id']}", json={"action": "dismiss", "note": "test row"},
                       headers=h).json()["status"] == "dismissed"
    assert client.post(f"/api/queues/{un['id']}", json={"action": "resolve"}, headers=h).status_code == 409
    assert client.get("/api/queues/nonsense", headers=h).status_code == 404
    assert client.get("/api/queues", headers=login(client, "ward")).status_code == 403


# ------------------------------------------------------------------ ward water and lab import with W codes

def _lab(client, rows):
    text = "sample_id,method,result,ecoli_cfu,coliform_cfu,vibrio,amr_note,tested_on\n" + "".join(rows)
    return client.post("/api/import/lab", files={"file": ("lab.csv", text, "text/csv")},
                       headers=login(client, "admin")).json()


def test_lab_import_with_w_codes_and_ward_water_suppression(client):
    r = _lab(client, [f"{ids.display_bottle(B[0])},nio_lab,pos,40,,,,{TODAY}\n",
                      f"{B[1]},nio_lab,neg,0,,,,{TODAY}\n", f"{B[2]},nio_lab,neg,0,,,,{TODAY}\n",
                      f"{B[3]},aquadip,neg,,,,,{TODAY}\n"])
    assert r["imported"] == 4 and r["skipped_rows"] == []
    v = client.get(f"/api/hh/{HH[0]}", headers=login(client, "asha")).json()
    res = next(s for s in v["samples"] if s["sample_id"] == B[0])["result"]
    assert res["positive"] is True and res["ecoli_cfu"] == 40
    h = login(client, "coordinator")
    ward = next(w for w in client.get("/api/wards/water", headers=h).json()["wards"] if w["ward_no"] == "001")
    assert ward["status"] == "collecting" and ward["tested"] is None and ward["unsafe"] is None
    assert ward["ward_name"] == "Beach Ward" and ward["lsgi_name"] == "Test Panchayat"
    client.post(f"/api/hh/{HH[3]}/samples", json={"bottle_code": B[4]}, headers=login(client, "asha"))
    _lab(client, [f"{B[4]},nio_lab,neg,0,,,,{TODAY}\n"])
    ward = next(w for w in client.get("/api/wards/water", headers=h).json()["wards"] if w["ward_no"] == "001")
    assert (ward["tested"], ward["unsafe"], ward["status"]) == (5, 1, "amber")
    from app import queues
    db = SessionLocal()
    assert queues.ward_water_summary(db, ward["ward_id"])["status"] == "amber"
    db.close()


# ------------------------------------------------------------------ privacy

def test_pii_hidden_from_non_pii_role(client):
    sci = login(client, "scientist")
    v = client.get(f"/api/hh/{HH[0]}", headers=sci).json()
    assert "head" not in v and all("name" not in m for m in v["members"])
    assert "Mary" not in str(v) and "9447" not in str(v)
    assert client.post(f"/api/hh/{HH[0]}/activate", json={}, headers=sci).status_code == 403
    assert client.get(f"/api/hh/{HH[0]}", headers=login(client, "ward")).status_code == 403


def test_site_scoping_from_ward_mapping(client):
    # the ward maps to DC2; medcol (DMA DMB) cannot open a DC2 household
    assert client.get(f"/api/hh/{HH[0]}", headers=login(client, "medcol")).status_code == 403


def test_public_audit_log_omits_household_code(client):
    client.get(f"/api/public/h/{HH[0]}")
    db = SessionLocal()
    paths = [a.path for a in db.query(AuditLog).filter(AuditLog.path.like("/api/public/%"))]
    db.close()
    assert paths and all(HH[0] not in p for p in paths) and "/api/public/h/*" in paths


# ------------------------------------------------------------------ ODK forms

def _sub(**kw):
    s = {"__id": f"uuid:{kw.pop('uid')}", "__system": {"submissionDate": "2026-12-07T10:00:00Z", "reviewState": None}}
    s.update(kw)
    return s


def test_odk_tag_house_office_entry_and_w_sample(client):
    db = SessionLocal()
    sync_odk.ingest(db, "obs_tag_house", _sub(
        uid="tag1", hh_code=HH[4], loc="9.9650 76.2450 3.0 6.5", loc_accuracy_m="6.5", sticker_status="inside_door",
        head_name="Sajan", phone="9447000005", consent="yes", members_total="3", ill_2wk="no",
        bottles=[{"bottle_code": B[5], "scope": "this_house", "source_kind": "piped"},
                 {"bottle_code": B[6], "scope": "shared", "source_kind": "public_tap"}]))
    db.commit()
    hh = db.get(Household, HH[4])
    assert hh.status == "active" and hh.location_source == "phone" and hh.loc_accuracy_m == 6.5
    assert hh.sticker_status == "inside_door" and db.get(HouseholdPII, HH[4]).head_name == "Sajan"
    assert db.get(WaterSample, B[5]).hh_id == HH[4] and db.get(WaterSample, B[6]).source_id
    sync_odk.ingest(db, "obs_tag_house", _sub(uid="tag1", hh_code=HH[4], loc="9.9650 76.2450 3.0 6.5",
                                              loc_accuracy_m="6.5", consent="yes", members_total="4", bottles=[]))
    db.commit()
    from app.models import AddonResponse
    rows = db.query(AddonResponse).filter_by(hh_id=HH[4]).all()
    assert len(rows) == 1 and rows[0].members_total == 4 and rows[0].mode == "phone"
    sync_odk.ingest(db, "obs_office_entry", _sub(
        uid="off1", hh_code=HH[5], collected_on="2026-12-07", collector="Anitha", consent="no",
        bottles=[{"bottle_code": B[7], "scope": "this_house"}], loc="9.1 76.1 0 5"))
    db.commit()
    hh6 = db.get(Household, HH[5])
    assert hh6.status == "active" and hh6.lat is None and hh6.location_source == "none"
    a = db.query(AddonResponse).filter_by(hh_id=HH[5]).one()
    assert a.mode == "paper" and a.consent is False and a.collector == "Anitha"
    sync_odk.ingest(db, "obs_tag_house", _sub(uid="tag2", hh_code=NOT_ISSUED, loc="9.9 76.2 0 5", bottles=[]))
    sync_odk.ingest(db, "obs_water_sample", _sub(uid="ws1", camp_site="DC2", sample_id=ids.display_bottle(B[8]),
                                                 point_type="household", hh_id=HH[4], today="2026-12-07",
                                                 aquadip="neg", gps={"type": "Point", "coordinates": [76.2, 9.9]}))
    db.commit()
    s = db.get(WaterSample, B[8])
    assert s.bottle_code == B[8] and s.hh_id == HH[4]
    assert db.get(Household, HH[4]).lat == 9.965          # water-sample GPS never moves a KL household
    db.close()
    assert issues("bad_code", NOT_ISSUED)
