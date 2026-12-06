"""Camp station import: registration register, per-counter uploads, summary, follow-up, templates, extraction check.

Tests run in file order and share one database (registration -> stations -> unknown OP -> summary -> follow-up)."""
import csv
import io
import os
import tempfile
from datetime import date

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Camp, CampCasesheet, CasesheetPII, DataIssue, HouseholdBatch, Person,  # noqa: E402
                        PersonHousehold, PersonPII, StationRecord)
from app.station_spec import KEYS, STATIONS, columns  # noqa: E402
from tools import seed_demo, validate_extraction  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
CAMP = "C-07-261213-7"
HH = ids.make_household(7, 902, 3, 5)
HH_UNKNOWN = ids.make_household(7, 902, 3, 900)          # valid code, never issued
HH_BAD = HH[:-1] + str((int(HH[-1]) + 1) % 10)


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    db = SessionLocal()
    db.add(Camp(camp_id=CAMP, name="Station camp", camp_date=date(2026, 12, 13)))
    db.add(HouseholdBatch(district_code="07", lsgi_no="902", ward_no="003", start_house=1, end_house=20))
    db.commit()
    db.close()
    with TestClient(app) as c:
        yield c


_tokens = {}


def login(client, user):
    if user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


def make_csv(cols, rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols)
    for r in rows:
        w.writerow([r.get(c, "") for c in cols])
    return out.getvalue().encode()


def up(client, path, cols, rows, user="doctor", dry=False, name="x.csv"):
    r = client.post(path + ("?dry_run=1" if dry else ""), headers=login(client, user),
                    files={"file": (name, make_csv(cols, rows), "text/csv")})
    return r


def reg(client, rows, dry=False, user="doctor"):
    cols = ["camp_id", "op_no", "name", "age", "sex", "phone", "whatsapp", "hh_code", "ward_no", "remarks"]
    return up(client, f"/api/camp/{CAMP}/import/registration", cols,
              [{"camp_id": CAMP, **r} for r in rows], user=user, dry=dry)


def stn(client, key, rows, dry=False, user="doctor"):
    return up(client, f"/api/camp/{CAMP}/import/station/{key}", columns(key),
              [{"camp_id": CAMP, **r} for r in rows], user=user, dry=dry)


def errs(res):
    return {(e["row"], e["field"]) for e in res.json()["errors"]}


def count(model, **kw):
    db = SessionLocal()
    try:
        return db.query(model).filter_by(**kw).count()
    finally:
        db.close()


# ------------------------------------------------------------------ templates

def test_templates_match_the_contract(client):
    h = login(client, "doctor")
    r = client.get("/api/camp/templates/registration.csv", headers=h)
    assert r.status_code == 200
    assert r.text.strip() == "camp_id,op_no,name,age,sex,phone,hh_code"
    for key in KEYS:
        r = client.get(f"/api/camp/templates/{key}.csv", headers=h)
        assert r.status_code == 200 and "station_" + key in r.headers["content-disposition"]
        head = r.text.strip().split(",")
        assert head[:4] == ["camp_id", "op_no", "sheet_no", "row_no"] and head[-1] == "remarks"
    assert client.get("/api/camp/templates/eye.csv", headers=h).text.strip().split(",")[4:6] == ["va_r", "va_l"]
    assert client.get("/api/camp/templates/nope.csv", headers=h).status_code == 404
    assert client.get("/api/camp/templates/eye.pdf", headers=h).status_code == 404
    assert client.get("/api/camp/templates/eye.csv", headers=login(client, "scientist")).status_code == 403
    assert client.get("/api/camp/templates/eye.csv").status_code == 401


def test_xlsx_template_has_dropdowns_and_round_trips(client):
    import openpyxl
    r = client.get("/api/camp/templates/eye.xlsx", headers=login(client, "doctor"))
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb.worksheets[0]
    assert ws.title == "data" and [c.value for c in ws[1]] == columns("eye")
    lists = {str(dv.formula1): dv for dv in ws.data_validations.dataValidation if dv.type == "list"}
    assert '"none,r,l,both"' in lists and '"1,0"' in lists
    letters = {c.value: c.column_letter for c in ws[1]}
    cat = next(dv for dv in ws.data_validations.dataValidation if dv.formula1 == '"none,r,l,both"')
    assert str(cat.sqref).startswith(letters["cataract"])
    vit = openpyxl.load_workbook(io.BytesIO(client.get("/api/camp/templates/vitals.xlsx",
                                                      headers=login(client, "doctor")).content)).worksheets[0]
    sbp = next(dv for dv in vit.data_validations.dataValidation if dv.type == "whole" and dv.formula1 == "60")
    assert sbp.formula2 == "260"
    # a filled xlsx uploads like a CSV (first sheet only; guide sheet ignored)
    ws2 = wb.worksheets[0]
    ws2.append([CAMP, 77, 1, 1, "6/9", "6/6", "r"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post(f"/api/camp/{CAMP}/import/station/eye?dry_run=1", headers=login(client, "doctor"),
                    files={"file": ("station_eye.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.json()["errors"] == [] and r.json()["inserted"] == 1


# ------------------------------------------------------------------ registration

def test_registration_dry_run_and_row_errors(client):
    rows = [
        {"op_no": "1", "name": "Lakshmi K", "age": "64", "sex": "f", "phone": "98470 12345", "hh_code": HH, "ward_no": "3"},
        {"op_no": "0", "name": "Bad OP", "age": "50", "sex": "m"},
        {"op_no": "1000", "name": "Bad OP", "age": "50", "sex": "m"},
        {"op_no": "abc", "name": "Bad OP", "age": "50", "sex": "m"},
        {"op_no": "5", "name": "Bad sex", "age": "50", "sex": "x"},
        {"op_no": "6", "name": "Bad phone", "age": "50", "sex": "m", "phone": "12345"},
        {"op_no": "7", "name": "Bad age", "age": "150", "sex": "m"},
        {"op_no": "1", "name": "Dup", "age": "50", "sex": "m"},
        {"op_no": "8", "name": "Unknown HH", "age": "50", "sex": "m", "hh_code": HH_UNKNOWN},
        {"op_no": "9", "name": "Bad HH", "age": "50", "sex": "m", "hh_code": HH_BAD},
    ]
    r = reg(client, rows, dry=True)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dry_run"] is True
    assert errs(r) == {(3, "op_no"), (4, "op_no"), (5, "op_no"), (6, "sex"), (7, "phone"), (8, "age"), (9, "op_no")}
    warn = {(w["row"], w["field"]) for w in body["warnings"]}
    assert (10, "hh_code") in warn and (11, "hh_code") in warn      # unknown / invalid household: warning, not error
    assert (10, "hh_code") not in errs(r) and (11, "hh_code") not in errs(r)
    assert body["inserted"] == 3 and body["updated"] == 0
    assert count(CampCasesheet, camp_id=CAMP) == 0                   # dry run saved nothing


def test_registration_import_creates_person_household_and_is_idempotent(client):
    rows = [
        {"op_no": "1", "name": "Lakshmi K", "age": "64", "sex": "F", "phone": "+91 98470-12345", "whatsapp": "9847012345",
         "hh_code": HH, "ward_no": "3", "remarks": "walks with stick"},
        {"op_no": "2", "name": "Thomas P", "age": "71", "sex": "m", "phone": "9447000002", "hh_code": HH_UNKNOWN},
        {"op_no": "3", "name": "Fathima", "age": "8", "sex": "f"},
        {"op_no": "4", "name": "Bad age", "age": "999", "sex": "f"},
    ]
    r = reg(client, rows)
    body = r.json()
    assert r.status_code == 200 and body["inserted"] == 3 and len(body["errors"]) == 1
    assert any(w["field"] == "hh_code" for w in body["warnings"])
    db = SessionLocal()
    cs = db.query(CampCasesheet).filter_by(camp_id=CAMP, op_no=1).one()
    assert cs.person_id and cs.link_status == "household" and cs.linked_hh_id == HH and cs.sex == "f"
    assert db.get(CasesheetPII, cs.id).name == "Lakshmi K" and db.get(CasesheetPII, cs.id).phone == "9847012345"
    assert db.get(PersonPII, cs.person_id).phone == "9847012345"
    assert db.get(Person, cs.person_id).age == 64 and db.get(Person, cs.person_id).hh_id == HH
    assert db.query(PersonHousehold).filter_by(person_id=cs.person_id, hh_id=HH).count() == 1
    assert db.query(CampCasesheet).filter_by(camp_id=CAMP, op_no=2).one().link_status == "person"
    assert db.query(CampCasesheet).filter_by(camp_id=CAMP, op_no=4).count() == 0      # row with an error is not saved
    n_people, person1 = db.query(Person).count(), cs.person_id
    db.close()
    # re-upload: same data, corrected name for OP 3, nothing duplicated
    rows[2]["name"] = "Fathima B"
    r = reg(client, rows)
    assert r.json()["inserted"] == 0 and r.json()["updated"] == 3
    db = SessionLocal()
    assert db.query(Person).count() == n_people
    assert db.query(CampCasesheet).filter_by(camp_id=CAMP).count() == 3
    assert db.query(PersonHousehold).filter_by(person_id=person1, hh_id=HH).count() == 1
    cs3 = db.query(CampCasesheet).filter_by(camp_id=CAMP, op_no=3).one()
    assert db.get(CasesheetPII, cs3.id).name == "Fathima B" and db.get(PersonPII, cs3.person_id).name == "Fathima B"
    db.close()


def test_registration_roles(client):
    for user in ("scientist", "asha", "ward"):
        assert reg(client, [{"op_no": "20", "name": "X", "age": "40", "sex": "m"}], user=user).status_code == 403
    r = client.post("/api/camp/C-NOPE/import/registration", headers=login(client, "admin"),
                    files={"file": ("r.csv", make_csv(["op_no"], [{"op_no": "1"}]), "text/csv")})
    assert r.status_code == 404
    r = up(client, f"/api/camp/{CAMP}/import/registration", ["name", "age"], [{"name": "x"}])
    assert r.status_code == 422 and "op_no" in r.json()["detail"]


# ------------------------------------------------------------------ station validation

BAD = [
    ("vitals", "sbp", "59"), ("vitals", "sbp", "261"), ("vitals", "sbp", "abc"), ("vitals", "sbp", "120.5"),
    ("vitals", "dbp", "29"), ("vitals", "dbp", "161"), ("vitals", "pulse", "29"), ("vitals", "pulse", "201"),
    ("vitals", "spo2", "69"), ("vitals", "spo2", "101"), ("vitals", "temp_c", "33.9"), ("vitals", "temp_c", "42.1"),
    ("vitals", "weight_kg", "1.9"), ("vitals", "weight_kg", "201"), ("vitals", "height_cm", "39"),
    ("vitals", "height_cm", "221"), ("vitals", "rbs", "29"), ("vitals", "rbs", "601"), ("vitals", "hb", "2.9"),
    ("vitals", "hb", "20.1"), ("ecg", "ecg_done", "2"), ("ecg", "ecg_result", "bad"), ("ecg", "ecg_refer", "yes please"),
    ("eye", "va_r", "6/x"), ("eye", "va_l", "7/6"), ("eye", "va_r", "6/2"), ("eye", "va_l", "20/20"),
    ("eye", "cataract", "left"), ("eye", "retinopathy", "mild"), ("dental", "caries_n", "33"),
    ("dental", "caries_n", "-1"), ("dental", "periodontal", "bad"), ("hearing", "hearing_r", "deaf"),
    ("fall", "tug_seconds", "2.9"), ("fall", "tug_seconds", "121"), ("fall", "fall_risk", "severe"),
    ("fall", "falls_12m", "51"), ("dementia", "minicog", "6"), ("dementia", "minicog", "-1"),
    ("dementia", "minicog", "2.5"), ("genmed", "htn", "maybe"), ("derm", "scabies", "2"), ("ent", "ear_wax", "x"),
]


@pytest.mark.parametrize("key,field,value", BAD)
def test_station_field_errors(client, key, field, value):
    r = stn(client, key, [{"op_no": "1", field: value}], dry=True)
    assert r.status_code == 200
    assert (2, field) in errs(r), r.json()
    assert r.json()["inserted"] == 0


GOOD = [
    ("vitals", {"sbp": "60", "dbp": "30", "pulse": "30", "spo2": "70", "temp_c": "34", "weight_kg": "2", "height_cm": "40",
                "rbs": "30", "hb": "3"}),
    ("vitals", {"sbp": "260", "dbp": "160", "pulse": "200", "spo2": "100", "temp_c": "42", "weight_kg": "200",
                "height_cm": "220", "rbs": "600", "hb": "20"}),
    ("vitals", {"sbp": "120.0", "dbp": "80"}),
    ("ecg", {"ecg_done": "1", "ecg_result": "Inconclusive", "ecg_refer": "0"}),
    ("eye", {"va_r": "6/6", "va_l": "cf", "cataract": "both", "retinopathy": "not examined", "glaucoma_suspect": "0",
             "other_eye": "pterygium", "spectacles_advised": "1", "eye_refer": "1"}),
    ("eye", {"va_r": "NPL", "va_l": "3/60"}), ("eye", {"va_r": "HM", "va_l": "PL"}),
    ("dental", {"caries_n": "32", "missing_n": "0", "periodontal": "gingivitis", "oral_lesion": "1", "dental_refer": "1"}),
    ("ent", {"ear_wax": "1", "ear_discharge": "0", "nasal": "0", "throat": "0", "ent_refer": "0"}),
    ("hearing", {"hearing_r": "normal", "hearing_l": "impaired", "hearing_aid_advised": "1", "hearing_refer": "1"}),
    ("genmed", {"htn": "1", "dm": "1", "copd_asthma": "0", "other_dx": "gout", "genmed_refer": "1"}),
    ("derm", {"fungal": "1", "leprosy_suspect": "0", "other_skin": "urticaria", "derm_refer": "0"}),
    ("fall", {"falls_12m": "2", "tug_seconds": "14.5", "fear_of_falling": "1", "fall_risk": "high", "fall_refer": "1"}),
    ("dementia", {"minicog": "0", "cognitive_concern": "1", "dementia_refer": "1"}),
    ("dementia", {"minicog": "5"}),
]


@pytest.mark.parametrize("key,row", GOOD)
def test_station_boundaries_accepted(client, key, row):
    r = stn(client, key, [{"op_no": "1", **row}], dry=True)
    assert r.json()["errors"] == [], r.json()
    assert r.json()["inserted"] == 1


def test_station_key_errors_and_warnings(client):
    r = stn(client, "vitals", [
        {"op_no": "0", "sbp": "120"}, {"op_no": "1000", "sbp": "120"}, {"op_no": "", "sbp": "120"},
        {"op_no": "2", "sbp": "120", "dbp": "130"}, {"op_no": "2", "sbp": "120", "dbp": "80"},
        {"op_no": "3", "sbp": "120"}, {"op_no": "4"}, {"op_no": "5", "sheet_no": "x", "row_no": "61", "sbp": "120"},
        {"op_no": "6", "sbp": "120", "dbp": "80", "weight_kg": "150", "height_cm": "40"},
    ], dry=True)
    body = r.json()
    assert errs(r) == {(2, "op_no"), (3, "op_no"), (4, "op_no"), (6, "op_no"), (9, "sheet_no"), (9, "row_no")}
    w = {(x["row"], x["field"]) for x in body["warnings"]}
    assert (5, "dbp") in w            # diastolic >= systolic
    assert (7, "sbp") in w            # only one of the pair
    assert (8, "op_no") in w          # nothing recorded on the row
    assert (10, "weight_kg") in w     # implausible BMI
    assert body["skipped"] == 1
    # camp mismatch and unknown counter
    assert errs(up(client, f"/api/camp/{CAMP}/import/station/vitals", columns("vitals"),
                   [{"camp_id": "C-07-OTHER-1", "op_no": "1", "sbp": "120"}], dry=True)) == {(2, "camp_id")}
    assert up(client, f"/api/camp/{CAMP}/import/station/nope", ["op_no"], [{"op_no": "1"}]).status_code == 404
    assert stn(client, "vitals", [{"op_no": "1"}], user="scientist").status_code == 403


# ------------------------------------------------------------------ saving

VITALS = [
    {"op_no": "1", "sheet_no": "1", "row_no": "1", "sbp": "150", "dbp": "92", "rbs": "240", "weight_kg": "60",
     "height_cm": "150", "hb": "11.5", "remarks": "dizzy"},
    {"op_no": "2", "sheet_no": "1", "row_no": "2", "sbp": "118", "dbp": "76", "rbs": "110"},
    {"op_no": "3", "sheet_no": "1", "row_no": "3", "sbp": "139", "dbp": "89"},
]


def n_station():
    return count(StationRecord, camp_id=CAMP)


def test_dry_run_saves_nothing_then_save_and_idempotent(client):
    r = stn(client, "vitals", VITALS, dry=True)
    assert r.json()["dry_run"] is True and r.json()["inserted"] == 3 and r.json()["errors"] == []
    assert n_station() == 0 and count(DataIssue, kind="unlinked_casesheet") == 0
    r = stn(client, "vitals", VITALS)
    assert r.json()["inserted"] == 3 and r.json()["updated"] == 0
    assert n_station() == 3
    db = SessionLocal()
    rec = db.get(StationRecord, f"stn:{CAMP}:001:vitals")
    assert (rec.sbp, rec.dbp, rec.glucose, rec.hb, rec.bmi) == (150, 92, 240, 11.5, 26.7)
    assert rec.station == "vitals" and rec.camp_id == CAMP and rec.person_id.startswith("OBS-P-")
    assert rec.data["op_no"] == 1 and rec.data["sheet_no"] == 1 and rec.data["remarks"] == "dizzy"
    assert rec.data["weight_kg"] == 60 and rec.referral is None
    db.close()
    r = stn(client, "vitals", VITALS)                           # same file again
    assert r.json()["inserted"] == 0 and r.json()["updated"] == 3 and n_station() == 3
    # a corrected value replaces the old one, a cleared cell clears the column
    fixed = [{**VITALS[0], "sbp": "130", "rbs": ""}] + VITALS[1:]
    stn(client, "vitals", fixed)
    db = SessionLocal()
    rec = db.get(StationRecord, f"stn:{CAMP}:001:vitals")
    assert rec.sbp == 130 and rec.glucose is None and n_station() == 3
    db.close()


def test_other_counters_typed_columns_and_referral(client):
    stn(client, "eye", [
        {"op_no": "1", "va_r": "6/60", "va_l": "6/9", "cataract": "r", "retinopathy": "suspect", "eye_refer": "1"},
        {"op_no": "2", "va_r": "6/6", "va_l": "6/6", "cataract": "none", "eye_refer": "0"}])
    stn(client, "ecg", [{"op_no": "1", "ecg_done": "1", "ecg_result": "abnormal", "ecg_refer": "1"},
                        {"op_no": "2", "ecg_done": "1", "ecg_result": "normal"}])
    stn(client, "dental", [{"op_no": "2", "caries_n": "4", "periodontal": "healthy"}])
    stn(client, "fall", [{"op_no": "1", "falls_12m": "2", "tug_seconds": "18", "fall_risk": "high", "fall_refer": "1"}])
    stn(client, "dementia", [{"op_no": "1", "minicog": "2", "dementia_refer": "1"},
                             {"op_no": "2", "minicog": "4"}])
    db = SessionLocal()
    eye = db.get(StationRecord, f"stn:{CAMP}:001:eye")
    assert (eye.va_r, eye.va_l, eye.cataract, eye.dr_worst, eye.referral, eye.followup) == ("6/60", "6/9", "r", "suspect", "eye", True)
    assert db.get(StationRecord, f"stn:{CAMP}:002:eye").referral is None
    assert db.get(StationRecord, f"stn:{CAMP}:002:dental").caries_n == 4
    f = db.get(StationRecord, f"stn:{CAMP}:001:fall")
    assert f.falls == 2 and f.data["fall_risk"] == "high" and f.data["tug_seconds"] == 18
    assert db.get(StationRecord, f"stn:{CAMP}:001:dementia").minicog == 2
    db.close()


def test_unknown_op_saved_with_warning_and_issue_then_registration_catches_up(client):
    rows = [{"op_no": "50", "sheet_no": "2", "row_no": "1", "sbp": "170", "dbp": "100"}]
    r = stn(client, "vitals", rows, dry=True)
    assert any(w["field"] == "op_no" and "not in the registration" in w["message"] for w in r.json()["warnings"])
    assert count(DataIssue, kind="unlinked_casesheet", ref=f"{CAMP}/050") == 0           # dry run: no issue
    r = stn(client, "vitals", rows)
    assert r.json()["inserted"] == 1 and r.json()["errors"] == []
    assert any("not in the registration" in w["message"] for w in r.json()["warnings"])
    db = SessionLocal()
    rec = db.get(StationRecord, f"stn:{CAMP}:050:vitals")
    assert rec.person_id == "" and rec.sbp == 170
    issue = db.query(DataIssue).filter_by(kind="unlinked_casesheet", ref=f"{CAMP}/050", status="open").one()
    assert issue.detail["reason"] == "station_data_without_registration" and issue.detail["op_no"] == 50
    db.close()
    s = client.get(f"/api/camp/{CAMP}/summary", headers=login(client, "admin")).json()
    assert s["unregistered_ops_with_findings"] == 1 and s["unregistered_ops"] == [50]
    # the register arrives later
    r = reg(client, [{"op_no": "50", "name": "Late Arrival", "age": "66", "sex": "m", "phone": "9447000050"}])
    assert r.json()["inserted"] == 1
    db = SessionLocal()
    cs = db.query(CampCasesheet).filter_by(camp_id=CAMP, op_no=50).one()
    rec = db.get(StationRecord, f"stn:{CAMP}:050:vitals")
    assert cs.person_id and rec.person_id == cs.person_id and rec.age == 66
    assert db.query(DataIssue).filter_by(kind="unlinked_casesheet", ref=f"{CAMP}/050", status="open").count() == 0
    db.close()


# ------------------------------------------------------------------ summary + follow-up

def test_summary_counts(client):
    s = client.get(f"/api/camp/{CAMP}/summary", headers=login(client, "coordinator")).json()
    c = s["counters"]
    assert c["vitals"]["records"] == 4 and c["eye"]["records"] == 2 and c["eye"]["referrals"] == 1
    assert c["ecg"]["records"] == 2 and c["fall"]["referrals"] == 1 and c["dental"]["records"] == 1
    assert c["ent"]["records"] == 0
    assert s["registered"] == 4                                   # OPs 1, 2, 3 and 50
    assert s["patients_with_findings"] == 4
    assert s["referrals"] == {"patients": 1, "records": 4}        # OP 1: eye, ecg, fall, dementia
    a = s["abnormal"]
    # high BP: OP1 150/92 saved as 130/92 (dbp 92 >= 90), OP50 170/100; OP3 139/89 is not high
    assert a == {"ecg_abnormal": 1, "high_bp": 2, "rbs_ge_200": 0, "cataract": 1, "minicog_le_2": 1,
                 "high_fall_risk": 1}
    assert s["abnormal_ops"]["high_bp"] == [1, 50] and s["referred_ops"] == [1]


def test_rbs_threshold_counts(client):
    stn(client, "vitals", [{"op_no": "2", "sbp": "118", "dbp": "76", "rbs": "200"}])
    s = client.get(f"/api/camp/{CAMP}/summary", headers=login(client, "admin")).json()
    assert s["abnormal"]["rbs_ge_200"] == 1
    stn(client, "vitals", [{"op_no": "2", "sbp": "118", "dbp": "76", "rbs": "199"}])
    assert client.get(f"/api/camp/{CAMP}/summary", headers=login(client, "admin")).json()["abnormal"]["rbs_ge_200"] == 0


def test_summary_is_counts_only_for_non_pii_roles(client):
    s = client.get(f"/api/camp/{CAMP}/summary", headers=login(client, "scientist"))
    assert s.status_code == 200
    body = s.json()
    assert body["abnormal"]["high_bp"] == 2 and "abnormal_ops" not in body and "referred_ops" not in body
    assert "Lakshmi" not in s.text and "9847012345" not in s.text
    assert client.get(f"/api/camp/{CAMP}/summary").status_code == 401


def test_followup_hidden_from_non_pii_roles(client):
    for user in ("scientist", "ward"):
        assert client.get(f"/api/camp/{CAMP}/followup", headers=login(client, user)).status_code == 403
    assert client.get(f"/api/camp/{CAMP}/followup").status_code == 401


def test_followup_list_for_pii_roles(client):
    r = client.get(f"/api/camp/{CAMP}/followup", headers=login(client, "doctor"))
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    row = body["rows"][0]
    assert row["op_no"] == 1 and row["name"] == "Lakshmi K" and row["phone"] == "9847012345"
    assert row["whatsapp"] == "9847012345" and row["ward_no"] == "3" and row["household"] == ids.display_household(HH)
    assert set(row["counters"]) == {"eye", "ecg", "fall", "dementia"}
    assert "Ophthalmology referral" in row["reasons"] and "ECG abnormal" in row["reasons"]
    assert "high fall risk" in row["reasons"] and "Mini-Cog 2" in row["reasons"]
    r = client.get(f"/api/camp/{CAMP}/followup?include_abnormal=1", headers=login(client, "admin")).json()
    assert [x["op_no"] for x in r["rows"]] == [1, 50]                # OP 50 has high BP but no referral
    assert r["rows"][1]["registered"] is True and r["rows"][1]["name"] == "Late Arrival"


def test_camps_list_for_page(client):
    r = client.get("/api/station-import/camps", headers=login(client, "doctor")).json()
    assert r["camps"][0]["camp_id"] == CAMP and r["can_import"] and len(r["stations"]) == len(KEYS)
    assert client.get("/api/station-import/camps", headers=login(client, "scientist")).json()["can_import"] is False
    assert client.get("/station-import").status_code == 200


# ------------------------------------------------------------------ scan-to-Excel check script

def test_validate_extraction_on_sample_workbook(client, tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "data"
    cols = columns("eye") + ["_confidence"]
    ws.append(cols)

    def row(**kw):
        ws.append([kw.get(c, "") for c in cols])
    row(camp_id=CAMP, op_no=1, sheet_no=1, row_no=1, va_r="6/6", va_l="6/9", cataract="none")
    row(camp_id=CAMP, op_no=2, sheet_no=1, row_no=2, va_r="6/60", va_l="", cataract="r", _confidence="va_l=smudged; va_r=7 or 1?")
    row(camp_id=CAMP, op_no=2, sheet_no=1, row_no=3, va_r="6/6")                          # duplicate OP
    row(camp_id=CAMP, op_no=90, sheet_no=1, row_no=5, va_r="20/20")                       # bad Snellen, gap at row 4, not registered
    row(camp_id=CAMP, op_no=3, sheet_no=3, row_no=1, va_r="6/12")                         # sheet 2 missing
    src = tmp_path / "station_eye.xlsx"
    wb.save(src)
    regfile = tmp_path / "registration.csv"
    regfile.write_bytes(make_csv(["camp_id", "op_no", "name", "age", "sex"],
                                 [{"camp_id": CAMP, "op_no": n, "name": "x", "age": 50, "sex": "m"} for n in (1, 2, 3)]))
    out = tmp_path / "review.xlsx"
    code = validate_extraction.main([str(src), "--camp", CAMP, "--registration", str(regfile), "--out", str(out)])
    assert code == 1                                                                       # errors remain
    review = openpyxl.load_workbook(out)
    d = review["data"]
    hdr = {c.value: c.column for c in d[1]}
    red, amber, yellow = "00F4B6B6", "00FFD98A", "00FFF2A8"
    fill = lambda r, c: d.cell(row=r, column=hdr[c]).fill.fgColor.rgb  # noqa: E731
    assert fill(5, "va_r") == red                       # 20/20 is not Snellen 6/x
    assert fill(4, "op_no") == red                      # OP 2 twice
    assert fill(3, "va_l") == yellow and fill(3, "va_r") == yellow      # extractor-unsure cells
    assert fill(5, "op_no") == amber                    # OP 90 not in registration
    assert "_issues" in hdr and "20/20" in str(d.cell(row=5, column=hdr["_issues"]).value) or "Snellen" in str(d.cell(row=5, column=hdr["_issues"]).value)
    msgs = " ".join(str(r[3]) for r in review["issues"].iter_rows(min_row=2, values_only=True))
    assert "not in the registration file" in msgs and "row 4 is missing" in msgs and "no rows for sheet 2" in msgs
    # a clean file exits 0
    ok = tmp_path / "station_ecg.csv"
    ok.write_bytes(make_csv(columns("ecg"), [{"camp_id": CAMP, "op_no": 1, "ecg_done": 1, "ecg_result": "normal"}]))
    assert validate_extraction.main([str(ok), "--out", str(tmp_path / "ok_review.xlsx")]) == 0
    assert validate_extraction.main([str(tmp_path / "mystery.csv")]) == 2


def test_sheet_letter_codes_accepted():
    from app.station_spec import validate_station_row
    clean, errors, _ = validate_station_row("eye", {"camp_id": "C-07-261213-1", "op_no": "5", "cataract": "B", "retinopathy": "X"})
    assert not errors and clean["cataract"] == "both" and clean["retinopathy"] == "not_examined"


def test_short_household_number_expands_from_camp_panchayat():
    from app import ids
    from app.db import SessionLocal
    from app.ext_station_import import expand_short_code
    from app.onboarding_core import seed_edavanakkad
    db = SessionLocal()
    seed_edavanakkad(db)
    full = ids.make_household(7, 36, 12, 234)
    assert expand_short_code(db, "C-07-261213-1", full[-7:]) == full
    assert ids.parse_household(expand_short_code(db, "C-07-261213-1", full[-7:]))
    assert expand_short_code(db, "C-07-261213-1", "KL-07") == "KL-07"      # anything else unchanged
    db.close()
