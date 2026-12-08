"""Combined household form `obs_household_survey`: form structure, ingest, NIO-format export, NIO de-duplication.

NIO's schema lives in app/nio_schema.py; this file checks the form and the export are both built from it.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app import ids, nio_schema, sync_odk  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AddonResponse, Household, HouseholdPII, NioRecord, WashSurvey, WaterSample  # noqa: E402
from app.wash_survey import DUPLICATE_MARK, nio_records_for_analysis  # noqa: E402
from tools import seed_demo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PW = seed_demo.DEMO_PASSWORD
HH = [ids.make_household(7, 902, 1, n) for n in range(1, 6)]
B = [ids.make_bottle(26, n) for n in range(1, 11)]
TODAY = date.today().isoformat()

# NIO's export header order (their Google Form), with "Sample ID" where they have "Ward name"
NIO_HEADERS = [
    "Timestamp", "Score", "Sample ID", "Date", "Latitude", "Longitude", "Adults at home (no.)",
    "Children at home (no.)", "Children <10 yrs (no.)", "Have any grandparents ?",
    "Accessibility to safe drinking water", "Source of drinking water",
    "Source of water (other household activities)", "Is water available in sufficient quantity from main source ?",
    "How many hours/day is water supplied (avg.) ?", "Storing of water",
    "Do you chlorinate or  clean your storage tanks/wells ?", "Frequency of water quality test",
    "Type of test done", "Pocedure before drinking water", "Is the water supplied usually acceptable ?",
    "If other, specify", "How often do you encounter such problems in the water ?",
    "Do you practice open defecation ?", "If yes, how far from any water source ?",
    "Frequency of open defecation ?", "Have toilets at your home ?", "Toilets at home (no.)",
    "Where are the toilets situated ?", "Frequency of toilet cleaning", "Usage of disinfectant in toilet ?",
    "Dispose of child stools ?", "If other, specify 2", "Type of septic tank", "Make of septic tank",
    "Distance between septic tank & water source", "Does your house/compound get flooded ?",
    "Does your septic tank get flooded ?", "Frequency of emptying your septic tank",
    "Disposal of household garbage", "Disposal of non-biodegradable wastes",
    "Dispose of the water (used for cooking, laundry, and bathing)",
    "Do you wash hands with soap after going to toilet ?",
    "Is there stagnant water in the compound/farm near to house ?",
    "Do you follow any method to prevent mosquito growth ?", "If other, specify 3",
    "Incidence of Cholera/ADD/Water borne diseases with following symptoms (Vomiting,Diarrhea,fever)",
    "Did you treat for the disease yourself or by consulting a doctor ?", "Age group highly affected",
    "Working days lost in a year", "Microbiology samples"]
AUTO = {"Timestamp", "Score", "Sample ID", "Date", "Latitude", "Longitude", "Microbiology samples"}


# ------------------------------------------------------------------ the form

@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("forms")
    subprocess.run([sys.executable, str(ROOT / "forms" / "build_forms.py"), str(out)], check=True, cwd=ROOT)
    return out


def rows(dist):
    ws = load_workbook(dist / "obs_household_survey.xlsx")["survey"]
    head = [c.value for c in ws[1]]
    return [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]


def first(r):
    """name -> row; begin_group/begin_repeat come before their end rows of the same name."""
    out = {}
    for x in r:
        out.setdefault(x["name"], x)
    return out


def choices(dist):
    ws = load_workbook(dist / "obs_household_survey.xlsx")["choices"]
    return [[c.value for c in r] for r in ws.iter_rows(min_row=2)]


def test_form_builds_and_validates(dist):
    assert (dist / "obs_household_survey.xlsx").exists()
    pytest.importorskip("pyxform")
    from pyxform.xls2xform import convert
    res = convert(xlsform=str(dist / "obs_household_survey.xlsx"), validate=bool(shutil.which("java")))
    assert 'id="obs_household_survey"' in res.xform and "Malayalam" in res.xform


def test_export_headers_match_nio_and_each_has_a_question(dist):
    assert nio_schema.EXPORT_HEADERS == NIO_HEADERS
    names = {r["name"] for r in rows(dist)}
    for q in nio_schema.QUESTIONS:
        assert q.field in names, q.field
    assert [q.header for q in nio_schema.QUESTIONS] == [h for h in NIO_HEADERS if h not in AUTO]
    assert len(nio_schema.QUESTIONS) == 44
    assert not any(h in names for h in ("score", "timestamp"))      # automatic columns are never questions


def test_form_opening_order_and_scopes(dist):
    r = rows(dist)
    names = [x["name"] for x in r]
    assert names.index("entry_mode") < names.index("form_scope") < names.index("hh_method")
    assert names.index("form_scope") < names.index("collected_on")
    ch = choices(dist)
    assert {c[1] for c in ch if c[0] == "entry_mode"} == {"on_site", "office"}
    assert {c[1] for c in ch if c[0] == "form_scope"} == {"full", "addon_only"}


def test_nio_questions_in_order_with_nio_wording(dist):
    r = rows(dist)
    by = first(r)
    names = [x["name"] for x in r]
    order = [names.index(q.field) for q in nio_schema.QUESTIONS]
    assert order == sorted(order)
    for q in nio_schema.QUESTIONS:
        x = by[q.field]
        assert x["label::English (en)"] == nio_schema.display(q.shown)
        assert x["label::Malayalam (ml)"], q.field
        want = {"integer": "integer", "text": "text"}.get(q.kind, f"{q.kind} {q.listname}")
        assert x["type"] == want, q.field
    assert by["drinking_treatment"]["label::English (en)"] == "Procedure before drinking water"   # typo fixed for users
    ch = [c for c in choices(dist) if c[0] == "n_water_acceptable"]
    assert [c[2] for c in ch][:4] == ["Yes, acceptable", "No, unacceptable colour", "No, unacceptable taste",
                                      "No, unacceptable smell"]
    assert any(c[2] == "Regularly during high/spring tides" for c in choices(dist))
    multi = {q.field for q in nio_schema.QUESTIONS if q.kind == "select_multiple"}
    assert {"drinking_source", "water_storage", "toilet_location", "grey_water", "disease_age_groups"} <= multi


def test_relevance_rules(dist):
    by = first(rows(dist))
    grp = by["nio_survey"]
    assert grp["relevant"] == "${form_scope}='full' and ${consent}='yes'"
    assert by["od_distance"]["relevant"] == "${open_defecation}!='no'"
    assert by["od_frequency"]["relevant"] == "${open_defecation}!='no'"
    assert "${has_toilet}='yes'" in by["toilet_count"]["relevant"]
    for f in ("septic_make", "septic_distance", "septic_flooded", "septic_emptying"):
        assert "${septic_type}!='none'" in by[f]["relevant"], f
    for f in ("disease_treatment", "disease_age_groups", "days_lost"):
        assert by[f]["relevant"] == "${disease_incidence}!='never'"
    assert by["mosquito_other"]["relevant"] == "selected(${mosquito_control}, 'other')"
    assert by["child_stools_other"]["relevant"] == "${child_stools}='others'"
    assert by["water_problem_other"]["label::English (en)"] == "If other, specify"
    assert by["mosquito_other"]["label::English (en)"] == "If other, specify"


def test_works_without_a_sample_and_consent_gates_addon(dist):
    r = rows(dist)
    by = first(r)
    names = [x["name"] for x in r]
    assert by["sample_taken"]["required"] == "yes"
    assert by["bottles"]["relevant"] == "${sample_taken}='yes'"      # begin_repeat
    assert by["nio_record_ref"]["relevant"] == "${sample_taken}='yes'"
    assert names.index("consent") < names.index("members_total") < names.index("nio_survey")
    for n in ("members_total", "n_under5", "n_over60", "households_sharing", "sampled_source_kind", "ill_2wk",
              "ill_count", "ill_symptoms", "workdays_lost", "schooldays_lost"):
        assert "${consent}='yes'" in by[n]["relevant"], n


def test_office_mode_has_no_geopoint_path_to_storage(dist):
    r = rows(dist)
    gp = [x for x in r if "geo" in (x["type"] or "")]
    assert [x["name"] for x in gp] == ["loc"]
    assert gp[0]["relevant"] == "${entry_mode}='on_site'" and gp[0]["required"] == "yes"
    assert "warning-accuracy=50" in gp[0]["parameters"] and not gp[0]["appearance"]
    by = first(r)
    for n in ("loc", "loc_accuracy_m", "loc_warn", "sticker_status", "hh_method", "hh_scan"):
        assert "${entry_mode}='on_site'" in by[n]["relevant"], n
    for n in ("collected_on", "collector"):
        assert by[n]["relevant"] == "${entry_mode}='office'" and by[n]["required"] == "yes"
    assert by["collected_on"]["constraint"] == ". <= today()"


def test_malayalam_labels_everywhere(dist):
    for x in rows(dist):
        if x["label::English (en)"] and x["type"] != "calculate":
            assert x["label::Malayalam (ml)"], x["name"]
    for c in choices(dist):
        assert c[2] and c[3], c


def test_option_names_are_unique_and_labels_are_nio_labels(dist):
    for q in nio_schema.QUESTIONS:
        names = [o.name for o in q.opts]
        assert len(names) == len(set(names)), q.field
        assert q.exclusive in ("", *names)
        for fld, guess in nio_schema.GUESSED.items():
            assert guess <= {o.name for o in nio_schema.BY_FIELD[fld].opts}, fld


# ------------------------------------------------------------------ backend

@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    with TestClient(app) as c:
        h = login(c, "coordinator")
        geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml,"
               "site_code\n7,902,gp,Survey Panchayat,,999902,1,Coast Ward,,\n")
        assert c.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
        assert c.post("/api/households/batches", json={"district": "07", "lsgi_no": "902", "ward_no": "1", "count": 5},
                      headers=h).status_code == 200
        assert c.post("/api/bottles/batches", json={"count": 10, "year2": 26}, headers=h).status_code == 200
        yield c


_tokens = {}


def login(client, user):
    if user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


def sub(**kw):
    s = {"__id": f"uuid:{kw.pop('uid')}", "__system": {"submissionDate": "2026-12-07T10:30:00Z", "reviewState": None}}
    s.update(kw)
    return s


FULL = dict(
    form_scope="full", consent="yes", members_total="5", n_under5="1", n_over60="1", households_sharing="2",
    sampled_source_kind="piped", ill_2wk="no", adults_home="3", children_home="0", children_u10="0",
    grandparents="yes", safe_water_access="yes", drinking_source="municipal bottled",
    other_water_source="municipal", water_sufficient="always", supply_hours="h6_12",
    water_storage="overhead sump", tank_cleaning="half_yearly", test_frequency="never_tested",
    drinking_treatment="boiling", water_acceptable="colour", water_problem_other="Salty & turbid water ",
    problem_frequency="seasons", open_defecation="no", has_toilet="yes", toilet_count="2",
    toilet_location="bedroom outside", toilet_cleaning="weekly", toilet_disinfectant="yes", septic_type="three",
    septic_make="ready", septic_distance="gt10", house_flooded="tides", septic_flooded="monsoon",
    septic_emptying="annually", garbage="yard", nonbio_waste="service", grey_water="sewer open",
    handwash_soap="yes", stagnant_water="flooding", mosquito_control="smoking other", mosquito_other="=SUM(1,1)",
    disease_incidence="yearly", disease_treatment="doctor", disease_age_groups="adult_f children",
    days_lost="d5_10")


def ingest_full_on_site(db):
    sync_odk.ingest(db, "obs_household_survey", sub(
        uid="hs1", entry_mode="on_site", today="2026-12-07", hh_code=HH[0], loc="9.9700 76.2400 3.0 6.5",
        loc_accuracy_m="6.5", sticker_status="on_wall", head_name="Test Head", phone="9447001234",
        house_name="Rose Villa", sample_taken="yes",
        bottles=[{"bottle_code": B[0], "scope": "this_house", "source_kind": "piped"},
                 {"bottle_code": B[1], "scope": "shared", "source_kind": "public_tap"}], **FULL))
    db.commit()


def test_ingest_full_on_site_with_two_bottles(client):
    db = SessionLocal()
    ingest_full_on_site(db)
    hh = db.get(Household, HH[0])
    assert hh.status == "active" and hh.location_source == "phone" and (hh.lat, hh.lon) == (9.97, 76.24)
    assert db.get(HouseholdPII, HH[0]).head_name == "Test Head"
    s = db.get(WashSurvey, "uuid:hs1")
    assert (s.hh_id, s.entry_mode, s.form_scope, s.collected_on) == (HH[0], "on_site", "full", date(2026, 12, 7))
    assert (s.lat, s.lon) == (9.97, 76.24) and s.sample_ids.split() == [B[0], B[1]]
    assert s.data["drinking_source"] == ["municipal", "bottled"] and s.data["adults_home"] == 3
    assert s.data["children_home"] == 0 and s.data["has_toilet"] == "yes"
    assert "head_name" not in s.data and "phone" not in s.data and "hh_code" not in s.data
    assert db.get(WaterSample, B[0]).hh_id == HH[0] and db.get(WaterSample, B[1]).source_id
    a = db.query(AddonResponse).filter_by(hh_id=HH[0]).one()
    assert a.mode == "phone" and a.members_total == 5 and a.households_sharing == 2 and a.consent is True
    ingest_full_on_site(db)                                           # re-sync: nothing is duplicated
    assert db.query(WashSurvey).filter_by(hh_id=HH[0]).count() == 1
    assert db.query(AddonResponse).filter_by(hh_id=HH[0]).count() == 1
    db.close()


def test_ingest_addon_only_office_without_sample_sets_no_location(client):
    db = SessionLocal()
    sync_odk.ingest(db, "obs_household_survey", sub(
        uid="hs2", entry_mode="office", collected_on="2026-12-07", collector="Anitha", hh_code=HH[1],
        loc="9.1 76.1 0 5", form_scope="addon_only", consent="yes", members_total="4", n_under5="0", n_over60="1",
        households_sharing="1", sampled_source_kind="open_well", ill_2wk="no", sample_taken="no",
        bottles=[{"bottle_code": B[7], "scope": "this_house"}], adults_home="9"))
    db.commit()
    hh = db.get(Household, HH[1])
    assert hh.status == "active" and hh.lat is None and hh.location_source == "none"
    a = db.query(AddonResponse).filter_by(hh_id=HH[1]).one()
    assert a.mode == "paper" and a.collector == "Anitha" and a.members_total == 4
    assert db.get(WashSurvey, "uuid:hs2") is None                      # add-on only: no NIO survey row
    assert db.get(WaterSample, B[7]) is None                           # sample_taken=no: no bottles linked
    db.close()


def test_office_full_survey_never_stores_a_location_and_no_consent_keeps_no_answers(client):
    db = SessionLocal()
    sync_odk.ingest(db, "obs_household_survey", sub(
        uid="hs3", entry_mode="office", collected_on="2026-12-06", collector="Anitha", hh_code=HH[2],
        loc="9.2 76.2 0 5", sample_taken="no", **{**FULL, "ill_2wk": "no"}))
    sync_odk.ingest(db, "obs_household_survey", sub(
        uid="hs4", entry_mode="office", collected_on="2026-12-06", collector="Anitha", hh_code=HH[3], sample_taken="no",
        head_name="Private Person", phone="9447009999", **{**FULL, "consent": "no"}))
    db.commit()
    s = db.get(WashSurvey, "uuid:hs3")
    assert s.entry_mode == "office" and s.lat is None and s.lon is None and s.sample_ids is None
    assert db.get(Household, HH[2]).lat is None
    assert db.get(WashSurvey, "uuid:hs4") is None
    pii = db.get(HouseholdPII, HH[3])
    assert pii is None or (pii.head_name is None and pii.phone is None)
    assert db.query(AddonResponse).filter_by(hh_id=HH[3]).one().consent is False
    db.close()


def xlsx(client, user="coordinator", **params):
    r = client.get("/api/export/nio-format.xlsx", params=params, headers=login(client, user))
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content)).active
    return [[c.value for c in row] for row in ws.iter_rows()]


def test_export_has_nio_headers_rows_per_bottle_and_no_pii(client):
    rows_ = xlsx(client)
    assert rows_[0] == NIO_HEADERS + ["Survey status"]          # NIO's columns unchanged, our status column last
    h = {n: i for i, n in enumerate(rows_[0])}
    body = rows_[1:]
    two = [r for r in body if r[h["Date"]] is not None and str(r[h["Date"]]).startswith("2026-12-07")]
    assert len(two) == 2                                                # hs1: two bottles -> two rows
    assert [r[h["Sample ID"]] for r in two] == [ids.display_bottle(B[0]), ids.display_bottle(B[1])]
    assert all(r[h["Microbiology samples"]] == "Microbiology" for r in two)
    r0 = two[0]
    assert (r0[h["Latitude"]], r0[h["Longitude"]]) == (9.97, 76.24) and r0[h["Score"]] is None
    assert str(r0[h["Timestamp"]]).startswith("2026-12-07 10:30")
    assert r0[h["Adults at home (no.)"]] == 3 and r0[h["Children at home (no.)"]] == "Nil"
    assert r0[h["Source of drinking water"]] == "Municipal supply, Bottled water"
    assert r0[h["Storing of water"]] == "Overhead tank, Sump in the ground"
    assert r0[h["Type of test done"]] == "Never tested"                 # hidden by the form, filled as NIO writes it
    assert r0[h["Is the water supplied usually acceptable ?"]] == "No, unacceptable colour"
    assert r0[h["Frequency of open defecation ?"]] == "Never" and r0[h["If yes, how far from any water source ?"]] is None
    assert r0[h["Where are the toilets situated ?"]] == "Attached to the bedroom, Outside the house in the compound"
    assert r0[h["Does your house/compound get flooded ?"]] == "Regularly during high/ spring tides"   # NIO's label
    assert r0[h["Does your septic tank get flooded ?"]] == "Only during monsoon"
    assert r0[h["Age group highly affected"]] == "Children (<10 years), Adult females (19-60 years)"
    assert r0[h["Do you follow any method to prevent mosquito growth ?"]] == "Smoking, Other"
    assert r0[h["If other, specify 3"]] == "'=SUM(1,1)"                  # formula-looking text is neutralised
    assert r0[h["If other, specify"]] == "Salty & turbid water"
    # hs3 (office, no sample, no household location): one row, blank Sample ID, blank coordinates
    nos = [r for r in body if r[h["Sample ID"]] is None]
    assert len(nos) == 1
    assert nos[0][h["Latitude"]] is None and nos[0][h["Longitude"]] is None and nos[0][h["Microbiology samples"]] is None
    assert str(nos[0][h["Date"]]).startswith("2026-12-06")
    flat = " ".join(str(v) for r in rows_ for v in r if v is not None)
    for secret in ("Test Head", "9447001234", "Rose Villa", "Private Person", "9447009999", HH[0], "KL-07-902", "KL0702"):
        assert secret not in flat
    assert len(rows_) == 4                                              # header + 2 + 1; add-on-only and no-consent visits absent
    assert {r[h["Survey status"]] for r in body} <= {"complete", "partial"}


def test_export_date_range_roles_and_csv(client):
    only_7 = xlsx(client, **{"from": "2026-12-07", "to": "2026-12-07"})
    assert len(only_7) == 3
    assert len(xlsx(client, **{"from": "2026-12-08"})) == 1
    assert len(xlsx(client, user="scientist")) == 4
    for user in ("asha", "dso", "ward", "medcol"):
        assert client.get("/api/export/nio-format.xlsx", headers=login(client, user)).status_code == 403
        assert client.get("/api/export/nio-format.csv", headers=login(client, user)).status_code == 403
    assert client.get("/api/export/nio-format.xlsx").status_code == 401
    assert client.get("/api/export/nio-format.xlsx?from=nope", headers=login(client, "admin")).status_code == 422
    r = client.get("/api/export/nio-format.csv", headers=login(client, "coordinator"))
    assert r.status_code == 200 and "nio-format" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    import csv
    lines = list(csv.reader(io.StringIO(text)))
    assert lines[0] == NIO_HEADERS + ["Survey status"] and len(lines) == 4
    assert HH[0] not in text and "Test Head" not in text and "9447001234" not in text


def _nio_csv(lines):
    return {"file": ("nio.csv", "id,Date,Latitude,Longitude,Sample ID\n" + "".join(lines), "text/csv")}


def test_nio_import_marks_duplicates_of_magics_full_surveys(client):
    h = login(client, "coordinator")
    r = client.post("/api/import/nio", files=_nio_csv([
        f"n1,2026-12-07,9.9701,76.2401,{ids.display_bottle(B[0])}\n",       # B[0]: MAGICS full survey exists
        f"n2,2026-12-07,9.9801,76.2501,{ids.display_bottle(B[5])}\n"]), headers=h).json()   # B[5]: no MAGICS survey
    assert r["inserted"] == 2 and r["duplicates_of_magics"] == 1
    db = SessionLocal()
    n1, n2 = db.get(NioRecord, "n1"), db.get(NioRecord, "n2")
    assert n1 is not None and n1.match_status == "matched" and n1.matched_hh_id == HH[0]       # record is kept
    assert DUPLICATE_MARK in n1.match_reason and "bottle code" in n1.match_reason
    assert DUPLICATE_MARK not in (n2.match_reason or "")
    assert {x.nio_id for x in nio_records_for_analysis(db)} == {"n2"}
    # re-import is stable
    client.post("/api/import/nio", files=_nio_csv([f"n1,2026-12-07,9.9701,76.2401,{ids.display_bottle(B[0])}\n"]), headers=h)
    db.expire_all()
    assert db.get(NioRecord, "n1").match_reason.count(DUPLICATE_MARK) == 1
    # NIO's record came FIRST, the MAGICS full survey is entered later: it is marked then
    client.post("/api/import/nio", files=_nio_csv([f"n3,2026-12-08,9.9,76.2,{ids.display_bottle(B[3])}\n"]), headers=h)
    assert DUPLICATE_MARK not in (db.get(NioRecord, "n3").match_reason or "")
    sync_odk.ingest(db, "obs_household_survey", sub(
        uid="hs5", entry_mode="on_site", today="2026-12-08", hh_code=HH[4], loc="9.9 76.2 0 5", sticker_status="on_wall",
        sample_taken="yes", bottles=[{"bottle_code": B[3], "scope": "this_house", "source_kind": "piped"}],
        **{**FULL, "consent": "yes"}))
    db.commit()
    db.expire_all()
    n3 = db.get(NioRecord, "n3")
    assert n3.match_status == "matched" and DUPLICATE_MARK in n3.match_reason
    assert {x.nio_id for x in nio_records_for_analysis(db)} == {"n2"}
    db.close()
