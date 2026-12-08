"""Web registration flow: GET /api/survey/spec and POST /api/hh/{code}/register (app/ext_register.py).

One call registers a house: activation, phone location, bottle, the NIO survey (same storage as the ODK form, so the
NIO-format export and NIO de-duplication keep working), add-on answers and PII. Idempotent on submission_id.
"""
import io
import json
import os
import random
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app import ids, nio_schema, survey_spec  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (AddonResponse, DataIssue, GeoLsgi, GeoWard, Household, HouseholdPII, NioRecord, User,  # noqa: E402
                        WashSurvey, WaterSample)
from app.onboarding_models import AshaWard  # noqa: E402
from app.security import hash_password  # noqa: E402
from tools import seed_demo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PW = seed_demo.DEMO_PASSWORD
W1 = [ids.make_household(7, 903, 1, n) for n in range(1, 9)]
W2 = [ids.make_household(7, 903, 2, n) for n in range(1, 3)]
B = [ids.make_bottle(26, n) for n in range(1, 11)]
NOW = datetime.now(timezone.utc)


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    with TestClient(app) as c:
        h = login(c, "coordinator")
        geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
               "7,903,gp,Register Panchayat,,999903,1,North,\n7,903,gp,Register Panchayat,,999903,2,South,\n")
        assert c.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
        for w, n in ((1, 8), (2, 2)):
            assert c.post("/api/households/batches", json={"district": "07", "lsgi_no": "903", "ward_no": w,
                                                           "count": n}, headers=h).status_code == 200
        r = c.post("/api/bottles/batches", json={"count": 10, "year2": 26}, headers=h)
        assert r.status_code == 200
        global B
        first = int(ids.parse_bottle(r.json()["first"])["serial"])
        B = [ids.make_bottle(26, first + i) for i in range(10)]
        db = SessionLocal()
        lsgi = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="903").one()
        w1 = db.query(GeoWard).filter_by(lsgi_id=lsgi.id, ward_no="001").one()
        db.merge(User(username="asha.reg1", full_name="Ward 1 ASHA", role="asha", sites="*",
                      password_hash=hash_password(PW), active=True, failed_logins=0))
        db.add(AshaWard(username="asha.reg1", ward_id=w1.id, role="primary"))
        db.commit()
        db.close()
        yield c


_tokens = {}


def login(client, user):
    if user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": PW, "remember": False})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


NIO_FULL = dict(
    adults_home=3, children_home=1, children_u10=1, grandparents="yes", safe_water_access="yes",
    drinking_source=["municipal", "open_well"], drinking_source_other="ignored: not relevant",
    well_protected="yes", other_water_source=["open_well"], water_sufficient="daily", supply_hours="lt6",
    water_storage=["overhead", "containers"], tank_cleaning="half_yearly", test_frequency="never_tested",
    test_type=["turbidity"], drinking_treatment=["boiling", "ro_uv"], water_acceptable="taste",
    water_problem_other="Salty in summer", problem_frequency="seasons", open_defecation="no",
    has_toilet="yes", toilet_shared="no", toilet_count=1, toilet_location=["bedroom"], toilet_cleaning="weekly",
    toilet_disinfectant="yes", child_stools="rinsed_toilet", septic_type="twin_pit", septic_make="indigenous",
    septic_distance="gt5", house_flooded="monsoon", septic_flooded="never", septic_emptying="dk", garbage="yard",
    nonbio_waste="service", grey_water=["soak_pit"], handwash_soap="yes", handwash_obs="water_soap",
    stagnant_water="no", mosquito_control=["nets", "dry_day"], disease_incidence="rarely",
    disease_treatment="doctor", disease_age_groups=["teen"], days_lost="none")
BASIC = dict(head_name="Reg Head", phone="9447011111", house_name="Thekkethil", landmark="Near the chapel",
             in_building="no", sticker_status="on_wall", members_total=4, n_under5=1, n_over60=1)
ADDON = dict(households_sharing=1, sampled_source_kind="open_well", ill_2wk="yes", ill_count=1,
             ill_symptoms=["diarrhoea", "fever"], workdays_lost=2, schooldays_lost=0)


def body(sid, **kw):
    b = {"submission_id": sid, "started_at": NOW.isoformat(), "consent": True, "mode": "full", "basic": dict(BASIC),
         "addon": dict(ADDON), "nio": dict(NIO_FULL),
         "location": {"lat": 10.081, "lon": 76.214, "accuracy_m": 8.5, "captured_at": NOW.isoformat()},
         "gps": {"status": "ok", "best_m": 8.5, "tries": 1}, "bottle": {"code": ids.display_bottle(B[0]),
                                                                        "method": "scan"}}
    b.update(kw)
    return b


def reg(client, code, b, user="asha.reg1"):
    return client.post(f"/api/hh/{code}/register", json=b, headers=login(client, user))


# ------------------------------------------------------------------ spec

def test_spec_matches_nio_schema_and_addon(client):
    r = client.get("/api/survey/spec", headers=login(client, "asha.reg1"))
    assert r.status_code == 200
    s = r.json()
    assert [q["field"] for q in s["nio"]] == [q.field for q in nio_schema.FORM_QUESTIONS]
    for q, d in zip(nio_schema.FORM_QUESTIONS, s["nio"]):
        assert d["rel"] == q.rel and d["kind"] == q.kind and d["nio"] == q.nio
        assert [o["name"] for o in d["options"]] == [o.name for o in q.opts]
        assert d["constraint"] == q.constraint()[0]
        assert d["ml"] and d["en"]
    assert [a["field"] for a in s["addon"]] == [a.field for a in survey_spec.ADDON]
    assert {a["field"] for a in s["basic"]} >= {"head_name", "phone", "house_name", "landmark", "in_building"}
    assert s["version"] == survey_spec.spec()["version"]
    assert [x["key"] for x in s["sections"]] == [x[0] for x in nio_schema.SECTIONS]
    assert client.get("/api/survey/spec").status_code == 401


def test_spec_and_odk_form_are_the_same_questionnaire(tmp_path):
    subprocess.run(["python", str(ROOT / "forms" / "build_forms.py"), str(tmp_path)], check=True, cwd=ROOT)
    ws = load_workbook(tmp_path / "obs_household_survey.xlsx")["survey"]
    head = [c.value for c in ws[1]]
    rows = {r[1]: dict(zip(head, r)) for r in ws.iter_rows(min_row=2, values_only=True) if r[1]}
    spec = survey_spec.spec()
    for q in spec["nio"]:
        x = rows[q["field"]]
        assert (x["relevant"] or "") == q["rel"], q["field"]
        assert (x["constraint"] or "") == q["constraint"], q["field"]
        assert x["label::English (en)"] == q["en"] and x["label::Malayalam (ml)"] == q["ml"]
    for a in spec["addon"]:
        x = rows[a["field"]]
        assert (x["relevant"] or "") == a["rel"] and (x["constraint"] or "") == a["constraint"], a["field"]
    ch = load_workbook(tmp_path / "obs_household_survey.xlsx")["choices"]
    names = {(r[0], r[1]) for r in ch.iter_rows(min_row=2, values_only=True)}
    for q in nio_schema.FORM_QUESTIONS:
        if q.opts and q.lst != "yes_no":
            assert all((q.listname, o.name) for o in q.opts if (q.listname, o.name) in names)
            assert {o.name for o in q.opts} == {n for l, n in names if l == q.listname}, q.field


def test_observed_nio_options_never_changed():
    """Options NIO's export showed keep their names and labels (the export must still read as NIO's own)."""
    observed = {
        "drinking_source": {"municipal": "Municipal supply", "bottled": "Bottled water"},
        "water_storage": {"overhead": "Overhead tank", "sump": "Sump in the ground", "no_storage": "No storage"},
        "drinking_treatment": {"boiling": "Boiling", "filtering": "Filtering", "none": "None"},
        "septic_type": {"three": "3 compartment", "single": "Single pit"},
        "septic_distance": {"gt5": ">5m", "gt10": ">10m"},
        "days_lost": {"lt5": "<5 days", "d5_10": "5-10 days", "d10_30": "10-30 days"},
        "child_stools": {"toilet": "Child uses toilet", "diaper": "Cleaned diaper to garbage", "others": "Others"},
        "grey_water": {"open": "Disposed directly to open ground or water body", "sewer": "Sink/drain connected to sewer"},
    }
    for f, opts in observed.items():
        q = nio_schema.BY_FIELD[f]
        for name, label in opts.items():
            assert q.label_of(name) == label
            assert name not in nio_schema.GUESSED.get(f, set())
    for f, g in nio_schema.GUESSED.items():
        assert g <= {o.name for o in nio_schema.BY_FIELD[f].opts}, f
    assert all(q.nio for q in nio_schema.QUESTIONS) and len(nio_schema.QUESTIONS) == 44
    assert not any(q.nio for qs in nio_schema.EXTRAS.values() for q in qs)
    assert nio_schema.BY_FIELD["septic_distance"].opts[1].en == "5 to 10 m"           # shown, not exported


def test_evaluator_and_jmp():
    ev = nio_schema.evaluate
    assert ev("${a}='x' and not(selected(${b}, 'n'))", {"a": "x", "b": ["y"]}) is True
    assert ev("${c} > 0", {"c": ""}) is False and ev("${c}!='no'", {}) is True
    assert ev(". >= 0 and (. + ${u}) <= ${t}", {"u": "2", "t": 3}, dot="1") is True
    assert ev(". >= 0 and (. + ${u}) <= ${t}", {"u": "2", "t": 3}, dot="2") is False
    assert ev("count-selected(.) > 1", {}, dot=["a", "b"]) is True
    assert ev("regex(., '^[6-9][0-9]{9}$')", {}, dot="5447001234") is False
    j = nio_schema.jmp_ladder(NIO_FULL, "open_well")
    assert j == {"water_source": "improved", "sanitation": "basic", "hygiene": "basic"}
    assert nio_schema.jmp_ladder({**NIO_FULL, "well_protected": "no"}, "open_well")["water_source"] == "unimproved"
    assert nio_schema.jmp_ladder({"has_toilet": "no", "drinking_source": ["surface"]})["water_source"] == "surface"
    assert nio_schema.jmp_ladder({"has_toilet": "no"})["sanitation"] == "open_defecation"
    assert nio_schema.jmp_ladder({"has_toilet": "yes", "septic_type": "none"})["sanitation"] == "unimproved"


def test_validate_answers_prunes_and_checks():
    data, err = nio_schema.validate_answers(NIO_FULL)
    assert not err, err
    assert "drinking_source_other" not in data and "test_type" not in data      # irrelevant answers dropped
    bad = {**NIO_FULL, "children_u10": 5, "water_storage": ["no_storage", "sump"], "garbage": "river"}
    bad.pop("handwash_soap")
    _, err = nio_schema.validate_answers(bad)
    assert set(err) == {"children_u10", "water_storage", "garbage", "handwash_soap"}


# ------------------------------------------------------------------ register

def test_register_full_survey(client):
    r = reg(client, W1[0], body("sub-full-0001"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "active" and j["form_scope"] == "full" and j["survey_saved"] and not j["location_pending"]
    assert j["bottle"]["code"] == B[0] and j["jmp"]["water_source"] == "improved"
    db = SessionLocal()
    hh = db.get(Household, W1[0])
    assert hh.location_source == "phone" and hh.loc_accuracy_m == 8.5 and hh.sticker_status == "on_wall"
    pii = db.get(HouseholdPII, W1[0])
    assert (pii.head_name, pii.phone, pii.house_name) == ("Reg Head", "9447011111", "Thekkethil")
    s = db.get(WashSurvey, "web-sub-full-0001")
    assert s.form_scope == "full" and s.entry_mode == "on_site" and s.sample_ids == B[0]
    assert s.data["drinking_source"] == ["municipal", "open_well"] and s.data["well_protected"] == "yes"
    assert "test_type" not in s.data and "head_name" not in s.data and "Reg Head" not in json.dumps(s.data)
    a = db.query(AddonResponse).filter_by(instance_id="web-sub-full-0001").one()
    assert (a.members_total, a.n_under5, a.n_over60, a.consent, a.ill_symptoms) == (4, 1, 1, True, "diarrhoea fever")
    assert a.mode == "phone" and a.collector == "asha.reg1" and a.data["visit"]["started_device"]
    assert db.get(WaterSample, B[0]).hh_id == W1[0]
    db.close()


def test_register_is_idempotent(client):
    r = reg(client, W1[0], body("sub-full-0001"))
    assert r.status_code == 200 and r.json()["duplicate"] is True
    db = SessionLocal()
    assert db.query(WashSurvey).filter_by(hh_id=W1[0]).count() == 1
    assert db.query(AddonResponse).filter_by(hh_id=W1[0]).count() == 1
    db.close()
    assert reg(client, W1[1], body("sub-full-0001")).status_code == 409     # same id, another house


def test_register_addon_only_without_location_goes_pending(client):
    b = body("sub-addon-0002", mode="addon", nio={"adults_home": 99}, location=None,
             gps={"status": "denied"}, bottle={"code": B[1], "method": "manual"})
    r = reg(client, W1[1], b)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["form_scope"] == "addon_only" and not j["survey_saved"] and j["location_pending"]
    db = SessionLocal()
    assert db.get(WashSurvey, "web-sub-addon-0002") is None
    assert db.get(Household, W1[1]).status == "active"
    assert db.query(DataIssue).filter_by(kind="location_pending", ref=W1[1], status="open").count() == 1
    assert db.query(AddonResponse).filter_by(instance_id="web-sub-addon-0002").one().data["visit"]["gps"]["status"] == "denied"
    db.close()


def test_poor_gps_is_kept_and_flagged_stale_reading_ignored(client):
    r = reg(client, W1[2], body("sub-poor-0003", location={"lat": 10.08, "lon": 76.21, "accuracy_m": 120,
                                                               "captured_at": NOW.isoformat()}, no_sample=True,
                                bottle=None))
    assert r.status_code == 200 and r.json()["location_pending"]
    db = SessionLocal()
    assert db.query(DataIssue).filter_by(kind="gps_poor", ref=W1[2], status="open").count() == 1
    db.close()
    old = (NOW - timedelta(hours=3)).isoformat()
    r = reg(client, W1[3], body("sub-stale-0004", bottle=None, no_sample=True,
                                location={"lat": 10.0, "lon": 76.0, "accuracy_m": 5, "captured_at": old}))
    assert r.status_code == 200 and r.json()["location_pending"]
    assert SessionLocal().get(Household, W1[3]).lat is None


def test_refusal_saves_no_pii(client):
    r = reg(client, W1[4], body("sub-refuse-0005", consent=False))
    assert r.status_code == 200 and r.json()["consent"] is False
    db = SessionLocal()
    assert db.get(HouseholdPII, W1[4]) is None
    hh = db.get(Household, W1[4])
    assert hh.status == "issued" and hh.lat is None
    a = db.query(AddonResponse).filter_by(hh_id=W1[4]).one()
    assert a.consent is False and a.members_total is None and a.data["visit"]["form_scope"] == "refused"
    assert db.get(WashSurvey, "web-sub-refuse-0005") is None
    assert db.get(WaterSample, B[0]).hh_id == W1[0]
    db.close()


def test_validation_errors(client):
    wrong = B[3][:-1] + str((int(B[3][-1]) + 1) % 10)                 # check digit off by one
    b = body("sub-bad-00006", bottle={"code": wrong, "method": "scan"})
    r = reg(client, W1[5], b)
    assert r.status_code == 422 and "bottle" in r.json()["errors"]
    r = reg(client, W1[5], body("sub-bad-00007", bottle=None))
    assert r.status_code == 422 and "bottle" in r.json()["errors"]
    r = reg(client, W1[5], body("sub-bad-00008", basic={**BASIC, "phone": "12345", "n_under5": 9}))
    assert r.status_code == 422 and {"phone", "n_under5"} <= set(r.json()["errors"])
    nio = dict(NIO_FULL)
    nio.pop("has_toilet")
    r = reg(client, W1[5], body("sub-bad-00009", nio=nio))
    assert r.status_code == 422 and "nio.has_toilet" in r.json()["errors"]
    assert reg(client, W1[5], body("short")).status_code == 422                 # submission id too short
    db = SessionLocal()
    assert db.get(Household, W1[5]).status == "issued"                          # nothing half-saved
    assert db.query(AddonResponse).filter_by(hh_id=W1[5]).count() == 0
    db.close()


def test_ward_scope_and_unknown_codes(client):
    # ward 2 is not her ward but is in her panchayat: scanning opens the house (field work anywhere in the panchayat)
    assert client.get(f"/api/hh/{W2[0]}", headers=login(client, "asha.reg1")).status_code == 200
    unissued = ids.make_household(7, 903, 1, 999)
    r = reg(client, unissued, body("sub-unk-00011"))
    assert r.status_code == 404 and r.json()["detail"] == "unknown"
    assert reg(client, "KL0790300100011", body("sub-inv-00012")).status_code == 422   # bad check digit
    r = reg(client, W2[0], body("sub-coord-0013", bottle={"code": B[5], "method": "photo"}), user="coordinator")
    assert r.status_code == 200
    assert client.post(f"/api/hh/{W1[6]}/register", json=body("sub-scient-14"),
                       headers=login(client, "scientist")).status_code == 403


def test_correction_same_day_replaces_survey(client):
    r = reg(client, W1[6], body("sub-first-0015", bottle={"code": B[6], "method": "scan"}))
    assert r.status_code == 200
    r = reg(client, W1[6], body("sub-second-016", bottle={"code": B[6], "method": "scan"},
                                nio={**NIO_FULL, "adults_home": 5}))
    assert r.status_code == 200
    db = SessionLocal()
    assert db.query(WashSurvey).filter_by(hh_id=W1[6]).count() == 1
    assert db.get(WashSurvey, "web-sub-second-016").data["adults_home"] == 5
    assert db.query(AddonResponse).filter_by(hh_id=W1[6]).count() == 1
    db.close()


def test_nio_export_includes_web_survey_and_dedups_nio_record(client):
    r = client.get("/api/export/nio-format.xlsx", headers=login(client, "coordinator"))
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    head = rows[0]
    h = {n: i for i, n in enumerate(head)}
    mine = [x for x in rows[1:] if x[h["Sample ID"]] == ids.display_bottle(B[0])]
    assert len(mine) == 1
    x = mine[0]
    assert x[h["Source of drinking water"]] == "Municipal supply, Open well"
    assert x[h["Type of septic tank"]] == "Twin pits / leach pits"
    assert x[h["Distance between septic tank & water source"]] == ">5m"            # NIO's own label
    assert x[h["Latitude"]] == 10.081 and x[h["Microbiology samples"]] == "Microbiology"
    assert "Is the well protected" not in " ".join(str(c) for c in head)          # MAGICS extras never exported
    assert len(head) == len(nio_schema.EXPORT_HEADERS) + 1 and head[-1] == "Survey status"
    flat = " ".join(str(v) for row in rows for v in row if v is not None)
    assert "Reg Head" not in flat and "9447011111" not in flat
    from app.wash_survey import flag_duplicate
    db = SessionLocal()
    rec = NioRecord(nio_id="nio-web-1", bottle_code=B[0], match_status="unmatched")
    db.add(rec)
    db.flush()
    assert flag_duplicate(db, rec) is True
    db.rollback()
    db.close()


def test_demo_has_issued_codes_to_try(monkeypatch):
    from tools import demo_scenario
    assert set(demo_scenario.TRY_REGISTER_WARDS) == set(demo_scenario.DEMO_ASHA_WARDS.values())
