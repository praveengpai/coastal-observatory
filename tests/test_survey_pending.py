"""Survey sets (Essential / Priority / Full / add-on), "Save and exit", pending questions and "Continue survey"
(app/ext_survey_answers.py, app/ext_register.py).

Answers are merged per household; pending = applicable questions of the CURRENT spec minus answered (computed,
never stored). Older per-visit rows migrate into the merged answers on startup or on first use.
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
from openpyxl import load_workbook  # noqa: E402

from app import ext_survey_answers as sa  # noqa: E402
from app import ids, nio_schema, survey_spec, sync_odk  # noqa: E402
from app.db import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AddonResponse, GeoLsgi, GeoWard, User, WashSurvey  # noqa: E402
from app.onboarding_models import AshaWard  # noqa: E402
from app.security import hash_password  # noqa: E402
from tests import test_register as tr  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
W1 = [ids.make_household(7, 905, 1, n) for n in range(1, 13)]
W2 = [ids.make_household(7, 905, 2, n) for n in range(1, 4)]
ESSENTIAL_NIO = {"drinking_source": ["open_well"], "drinking_treatment": ["boiling"], "water_acceptable": "yes",
                 "has_toilet": "yes", "septic_type": "single", "septic_distance": "lt5", "house_flooded": "monsoon"}
BASIC = {"head_name": "Pend Head", "phone": "9000000001", "members_total": 3, "n_under5": 0, "n_over60": 1}


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    tr._tokens.clear()
    with TestClient(app) as c:
        h = tr.login(c, "coordinator")
        geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
               "7,905,gp,Pending Panchayat,,999905,1,One,\n7,905,gp,Pending Panchayat,,999905,2,Two,\n")
        assert c.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
        for w, n in ((1, 12), (2, 3)):
            assert c.post("/api/households/batches", json={"district": "07", "lsgi_no": "905", "ward_no": w,
                                                           "count": n}, headers=h).status_code == 200
        r = c.post("/api/bottles/batches", json={"count": 10, "year2": 26}, headers=h)
        first = int(ids.parse_bottle(r.json()["first"])["serial"])
        c.bottles = [ids.make_bottle(26, first + i) for i in range(10)]
        db = SessionLocal()
        lsgi = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="905").one()
        c.w1 = db.query(GeoWard).filter_by(lsgi_id=lsgi.id, ward_no="001").one().id
        c.w2 = db.query(GeoWard).filter_by(lsgi_id=lsgi.id, ward_no="002").one().id
        db.merge(User(username="asha.pend1", full_name="Ward 1 ASHA", role="asha", sites="*",
                      password_hash=hash_password(PW), active=True, failed_logins=0))
        db.add(AshaWard(username="asha.pend1", ward_id=c.w1, role="primary"))
        db.commit()
        db.close()
        yield c


def reg(client, code, body, user="asha.pend1"):
    return client.post(f"/api/hh/{code}/register", json=body, headers=tr.login(client, user))


def first(sid, mode, **kw):
    b = {"submission_id": sid, "consent": True, "mode": mode, "basic": dict(BASIC), "addon": {}, "nio": {},
         "no_sample": True}
    b.update(kw)
    return b


def cont(sid, **kw):
    b = {"submission_id": sid, "mode": "continue", "basic": {}, "addon": {}, "nio": {}}
    b.update(kw)
    return b


def prog(client, code, user="asha.pend1"):
    r = client.get(f"/api/hh/{code}/survey", headers=tr.login(client, user))
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ spec

def test_tiers_are_nested_and_served(client):
    t = survey_spec.TIERS
    assert set(t["essential"]) < set(t["priority"])
    known = set(survey_spec.ADDON_BY_FIELD) | set(nio_schema.BY_FIELD)
    assert all(f in known for f in t["essential"] + t["priority"])
    s = client.get("/api/survey/spec", headers=tr.login(client, "asha.pend1")).json()
    assert s["tiers"] == t


# ------------------------------------------------------------------ essential set, save and exit

def test_essential_saves_core_only_and_leaves_pending(client):
    b = first("pend-ess-0001", "essential", addon={"ill_2wk": "no"}, nio=dict(ESSENTIAL_NIO))
    r = reg(client, W1[0], b)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["progress"]["pending_n"] > 0 and j["survey_saved"]
    p = prog(client, W1[0])
    assert p["mode"] == "essential" and p["nio"] is True and p["pending_tiers"]["essential"] == 0
    assert "households_sharing" in p["pending"] and "adults_home" in p["pending"]
    assert "in_building" in p["tier_pending"]["priority"] and "in_building" not in p["tier_pending"]["essential"]
    assert "ill_count" not in p["pending"]                              # ill_2wk = no: follow-ups do not apply
    assert p["answers"]["head_name"] == "Pend Head" and p["last_visit"]["by"] == "asha.pend1"
    # an essential question missing on a non-partial save is an error
    bad = first("pend-ess-0002", "essential", addon={"ill_2wk": "no"}, nio={**ESSENTIAL_NIO, "has_toilet": None})
    r = reg(client, W1[1], bad)
    assert r.status_code == 422 and "nio.has_toilet" in r.json()["errors"]


def test_save_and_exit_mid_way(client):
    b = first("pend-part-0003", "full", partial=True, basic={"head_name": "Half Way", "members_total": 2})
    r = reg(client, W1[1], b)
    assert r.status_code == 200, r.text
    assert r.json()["partial"] is True
    p = prog(client, W1[1])
    assert p["last_visit"]["partial"] is True and p["mode"] == "full"
    assert {"n_under5", "n_over60", "in_building", "adults_home", "has_toilet"} <= set(p["pending"])
    assert p["done"] >= 3                                            # consent, head_name, members_total


# ------------------------------------------------------------------ continue

def test_continue_answers_only_pending_and_is_idempotent(client):
    before = prog(client, W1[1])
    r = reg(client, W1[1], cont("pend-cont-0004", basic={"n_under5": 0, "n_over60": 1, "in_building": "no"},
                                nio={"adults_home": 2, "children_home": 0, "children_u10": 0}))
    assert r.status_code == 200, r.text
    after = prog(client, W1[1])
    assert after["pending_n"] == before["pending_n"] - 6
    assert after["answers"]["members_total"] == 2 and after["answers"]["head_name"] == "Half Way"   # kept
    assert after["answered"]["members_total"]["at"] == before["answered"]["members_total"]["at"]
    db = SessionLocal()
    n_log = db.query(sa.SurveyAnswerLog).filter_by(hh_id=W1[1]).count()
    assert db.query(AddonResponse).filter_by(instance_id="web-pend-cont-0004").one().data["visit"]["form_scope"] \
        == "continue"
    db.close()
    # the offline queue sends the same continue twice: the second is a duplicate, nothing logged twice
    r2 = reg(client, W1[1], cont("pend-cont-0004", basic={"n_under5": 0, "n_over60": 1, "in_building": "no"},
                                 nio={"adults_home": 2, "children_home": 0, "children_u10": 0}))
    assert r2.status_code == 200 and r2.json()["duplicate"] is True
    db = SessionLocal()
    assert db.query(sa.SurveyAnswerLog).filter_by(hh_id=W1[1]).count() == n_log
    assert db.query(AddonResponse).filter_by(hh_id=W1[1]).count() == 2
    db.close()
    # a correction ("Review / edit answers") changes the value and keeps the history
    assert reg(client, W1[1], cont("pend-edit-0005", basic={"members_total": 4})).status_code == 200
    db = SessionLocal()
    log = db.query(sa.SurveyAnswerLog).filter_by(hh_id=W1[1], field="members_total").order_by(sa.SurveyAnswerLog.id).all()
    assert [(x.previous, x.value) for x in log] == [(None, 2), (2, 4)]
    db.close()
    # bad values are refused; continue needs a registered, consenting house
    assert reg(client, W1[1], cont("pend-bad-00006", basic={"n_over60": 99})).status_code == 422
    assert reg(client, W1[9], cont("pend-none-0007")).status_code == 409


def test_relevance_triggered_follow_up_becomes_pending(client):
    p = prog(client, W1[0])
    assert "ill_count" not in p["pending"]
    assert reg(client, W1[0], cont("pend-ill-00008", addon={"ill_2wk": "yes"})).status_code == 200
    p = prog(client, W1[0])
    assert {"ill_count", "ill_symptoms", "workdays_lost", "schooldays_lost"} <= set(p["pending"])
    assert {"ill_count", "ill_symptoms"} <= set(p["tier_pending"]["essential"])
    # a follow-up whose parent is unanswered is not counted yet; answering the parent reveals it
    assert "toilet_count" in p["pending"] and "child_stools" not in p["pending"]       # children_u10 unanswered
    assert reg(client, W1[0], cont("pend-kids-0009", nio={"adults_home": 2, "children_home": 1,
                                                          "children_u10": 1})).status_code == 200
    assert "child_stools" in prog(client, W1[0])["pending"]


def test_question_added_to_spec_is_pending_for_existing_houses(client, monkeypatch):
    new = survey_spec.AQ("boat_owner", "select_one yes_no", "Does the household own a fishing boat?",
                         "വീട്ടുകാർക്ക് മത്സ്യബന്ധന വള്ളം ഉണ്ടോ?", required=True, rel=survey_spec.G)
    monkeypatch.setattr(survey_spec, "ADDON", survey_spec.ADDON + (new,))
    monkeypatch.setitem(survey_spec.ADDON_BY_FIELD, "boat_owner", new)
    for code in (W1[0], W1[1]):
        assert "boat_owner" in prog(client, code)["pending"]
    assert reg(client, W1[0], cont("pend-boat-0010", addon={"boat_owner": "no"})).status_code == 200
    assert "boat_owner" not in prog(client, W1[0])["pending"]


def test_addon_house_opts_into_nio(client):
    b = first("pend-addon-011", "addon", addon={"households_sharing": 1, "sampled_source_kind": "piped",
                                                "ill_2wk": "no"},
              basic={**BASIC, "in_building": "no", "sticker_status": "on_wall"})
    assert reg(client, W1[2], b).status_code == 200
    p = prog(client, W1[2])
    assert p["nio"] is False and not any(f in nio_schema.BY_FIELD for f in p["pending"])
    db = SessionLocal()
    assert db.query(WashSurvey).filter_by(hh_id=W1[2]).count() == 0
    db.close()
    r = reg(client, W1[2], cont("pend-addnio-12", add_nio=True, nio={"adults_home": 3, "has_toilet": "no"}))
    assert r.status_code == 200, r.text
    p = prog(client, W1[2])
    assert p["nio"] is True and "children_home" in p["pending"]
    db = SessionLocal()
    w = db.query(WashSurvey).filter_by(hh_id=W1[2]).one()
    assert w.form_scope == "full" and w.instance_id == "web-pend-addnio-12" and w.data["adults_home"] == 3
    db.close()


# ------------------------------------------------------------------ lists

def test_pending_list_scoping(client):
    assert reg(client, W2[0], first("pend-w2-00013", "essential", addon={"ill_2wk": "no"}, nio=dict(ESSENTIAL_NIO)),
               user="coordinator").status_code == 200
    mine = client.get("/api/survey/pending", headers=tr.login(client, "asha.pend1")).json()
    codes = [h["code"] for h in mine["houses"]]
    assert W1[0] in codes and W1[1] in codes and W2[0] not in codes
    assert [h["pending"] for h in mine["houses"]] == sorted((h["pending"] for h in mine["houses"]), reverse=True)
    assert mine["houses"][0]["head_name"]
    assert client.get(f"/api/survey/pending?ward_id={client.w2}",
                      headers=tr.login(client, "asha.pend1")).status_code == 403
    allc = client.get("/api/survey/pending", headers=tr.login(client, "coordinator")).json()
    assert {W1[0], W2[0]} <= {h["code"] for h in allc["houses"]}
    only2 = client.get(f"/api/survey/pending?ward_id={client.w2}", headers=tr.login(client, "coordinator")).json()
    assert {h["code"] for h in only2["houses"]} == {W2[0]}
    for role in ("scientist", "ward", "lab"):
        assert client.get("/api/survey/pending", headers=tr.login(client, role)).status_code == 403
    assert client.get(f"/api/hh/{W2[0]}/survey", headers=tr.login(client, "asha.pend1")).status_code == 200   # scan: any ward of her panchayat
    rc, out = _bulk("username,full_name,role,password,sites\nnio.svp1,Pending surveyor,surveyor,svp-pass-0001,*\n")
    assert rc == 0, out
    r = client.post("/api/auth/login", json={"username": "nio.svp1", "password": "svp-pass-0001", "remember": False})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/survey/pending", headers=h).status_code == 200
    assert client.get(f"/api/hh/{W1[0]}/survey", headers=h).status_code == 200


def _bulk(text):
    from tools import bulk_users
    out = io.StringIO()
    return bulk_users.main([], stdin=io.StringIO(text), stdout=out), out.getvalue()


# ------------------------------------------------------------------ NIO export, ODK

def _export(client):
    r = client.get("/api/export/nio-format.xlsx", headers=tr.login(client, "coordinator"))
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    return rows[0], rows[1:]


def test_nio_export_partial_then_complete(client):
    bottle = client.bottles[0]
    b = first("pend-exp-00014", "essential", addon={"ill_2wk": "no"}, nio=dict(ESSENTIAL_NIO), no_sample=False,
              bottle={"code": ids.display_bottle(bottle), "method": "manual"})
    assert reg(client, W1[3], b).status_code == 200
    head, rows = _export(client)
    h = {n: i for i, n in enumerate(head)}
    assert head[:-1] == nio_schema.EXPORT_HEADERS and head[-1] == "Survey status"
    mine = [x for x in rows if x[h["Sample ID"]] == ids.display_bottle(bottle)]
    assert len(mine) == 1 and mine[0][h["Survey status"]] == "partial"
    assert mine[0][h["Have toilets at your home ?"]] == "Yes" and mine[0][h["Adults at home (no.)"]] is None
    # answer everything still pending, in one continue visit
    nio = {k: v for k, v in tr.NIO_FULL.items() if k not in ESSENTIAL_NIO}
    nio.update(children_home=0, children_u10=0)
    nio.pop("child_stools")
    r = reg(client, W1[3], cont("pend-exp-00015", nio=nio, basic={"in_building": "no", "sticker_status": "on_wall"},
                                addon={"households_sharing": 2, "sampled_source_kind": "open_well"}))
    assert r.status_code == 200, r.text
    p = prog(client, W1[3])
    assert p["pending_n"] == 0, p["pending"]
    head, rows = _export(client)
    mine = [x for x in rows if x[h["Sample ID"]] == ids.display_bottle(bottle)]
    assert len(mine) == 1 and mine[0][h["Survey status"]] == "complete"
    assert mine[0][h["Adults at home (no.)"]] == 3 and mine[0][h["Distance between septic tank & water source"]] == "<5m"
    db = SessionLocal()
    assert db.query(WashSurvey).filter_by(hh_id=W1[3]).count() == 1          # one NIO survey row per household
    from app.models import NioRecord
    from app.wash_survey import flag_duplicate
    rec = NioRecord(nio_id="nio-pend-1", bottle_code=bottle, match_status="unmatched")
    db.add(rec)
    db.flush()
    assert flag_duplicate(db, rec) is True                                    # NIO de-dup unaffected
    db.rollback()
    db.close()


def test_later_odk_submission_fills_pending(client):
    assert reg(client, W1[4], first("pend-odk-00016", "essential", addon={"ill_2wk": "no"},
                                    nio=dict(ESSENTIAL_NIO))).status_code == 200
    assert "adults_home" in prog(client, W1[4])["pending"]
    f = {"__id": "uuid:pend-odk-1", "__system": {"submissionDate": "2026-12-01T10:00:00Z"},
         "entry_mode": "office", "today": "2026-12-01", "hh_code": W1[4], "form_scope": "full", "consent": "yes",
         "sample_taken": "no", "adults_home": "4", "children_home": "0", "children_u10": "0",
         "has_toilet": "no", "households_sharing": "3"}
    db = SessionLocal()
    sync_odk.ingest(db, "obs_household_survey", f)
    db.commit()
    db.close()
    p = prog(client, W1[4])
    assert p["answers"]["adults_home"] == 4 and "adults_home" not in p["pending"]
    assert p["answers"]["households_sharing"] == 3
    assert p["answers"]["has_toilet"] == "yes"            # the web answer was given later: the older ODK one loses
    db = SessionLocal()
    assert db.query(sa.SurveyAnswer).filter_by(hh_id=W1[4], field="adults_home").one().source == "odk"
    db.close()


# ------------------------------------------------------------------ migration of an old-style database

def test_old_style_database_migrates_on_startup(client):
    """Drop the new tables (= a database from before this change), add per-visit rows the old way, restart."""
    db = SessionLocal()
    old = W1[6]
    db.add(AddonResponse(hh_id=old, collected_on=date(2026, 11, 20), mode="phone", collector="asha.pend1",
                         consent=True, members_total=5, n_under5=1, n_over60=0, households_sharing=1, ill_2wk=False,
                         sampled_source_kind="piped", instance_id="old-addon-1", data={}))
    db.add(WashSurvey(instance_id="old-wash-1", hh_id=old, collected_on=date(2026, 11, 20), collector="asha.pend1",
                      entry_mode="on_site", form_scope="full", created_at=datetime(2026, 11, 20, 9, 0),
                      data={k: v for k, v in tr.NIO_FULL.items() if k != "adults_home"}))
    db.commit()
    db.close()
    for t in ("survey_answer_log", "survey_answer", "survey_state"):
        sa.Base.metadata.tables[t].drop(engine)
    init_db()                                   # what startup does: new tables appear ...
    sa.startup()                                # ... and older households migrate once
    db = SessionLocal()
    st = db.get(sa.SurveyState, old)
    assert st is not None and st.mode == "full" and st.nio and st.consent == "yes" and st.migrated_at
    assert db.get(sa.SurveyState, W1[0]) is not None                  # web-registered houses migrate too
    a = sa.answers_of(db, old)
    assert a["members_total"] == 5 and a["ill_2wk"] == "no" and a["drinking_source"] == ["municipal", "open_well"]
    assert a["in_building"] == "no"
    db.close()
    p = prog(client, old)
    assert "adults_home" in p["pending"] and p["last_visit"]["by"] == "asha.pend1"
    assert sa.startup() is None                                       # idempotent: nothing left to migrate
    db = SessionLocal()
    assert sa.backfill(db) == 0
    db.close()


def test_asha_and_nio_surveyor_register_same_house_at_once(client):
    """An ASHA and an NIO surveyor scan the same house and both send a first visit: both are kept, nothing is lost,
    the later answer wins per question and each visit stays in the log."""
    rc, out = _bulk("username,full_name,role,password,sites\nnio.svp2,Second surveyor,surveyor," + PW + ",*\n")
    assert rc == 0, out
    code = W1[10]
    a = first("pend-both-asha1", "essential", addon={"ill_2wk": "no"}, nio=dict(ESSENTIAL_NIO))
    n = first("pend-both-nio01", "essential", addon={"ill_2wk": "yes", "ill_count": 1, "ill_symptoms": ["fever"]},
              nio={**ESSENTIAL_NIO, "septic_distance": "gt5"})
    ra, rn = reg(client, code, a), reg(client, code, n, user="nio.svp2")
    assert ra.status_code == 200 and rn.status_code == 200, (ra.text, rn.text)
    assert reg(client, code, a).json()["duplicate"] is True          # a resend of either visit is not a new visit
    db = SessionLocal()
    try:
        assert db.query(AddonResponse).filter_by(hh_id=code).count() == 2
        ans = {r.field: r.value for r in db.query(sa.SurveyAnswer).filter_by(hh_id=code)}
        assert ans["septic_distance"] == "gt5" and ans["ill_2wk"] == "yes" and ans["water_acceptable"] == "yes"
        log = db.query(sa.SurveyAnswerLog).filter_by(hh_id=code, field="septic_distance").all()
        assert {(l.answered_by, l.value) for l in log} == {("asha.pend1", "lt5"), ("nio.svp2", "gt5")}
    finally:
        db.close()


# ------------------------------------------------------------------ field work in any ward; changing a ward's ASHA

def test_asha_can_work_any_ward_of_her_panchayat_but_lists_stay_hers(client):
    h = tr.login(client, "coordinator")
    geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
           "7,906,gp,Other Panchayat,,999906,1,Other One,\n")
    assert client.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
    other = client.post("/api/households/batches", json={"district": "07", "lsgi_no": "906", "ward_no": 1,
                                                         "count": 1}, headers=h).json()["first"]
    code = W2[1]                                                   # ward 2: same panchayat, not her ward
    assert client.get(f"/api/hh/{code}", headers=tr.login(client, "asha.pend1")).status_code == 200
    r = reg(client, code, first("pend-any-ward1", "essential", addon={"ill_2wk": "no"}, nio=dict(ESSENTIAL_NIO)))
    assert r.status_code == 200, r.text
    db = SessionLocal()
    try:
        row = db.query(AddonResponse).filter_by(hh_id=code).one()
        assert row.collector == "asha.pend1" and row.data["visit"]["outside_own_ward"] is True
        own = db.query(AddonResponse).filter_by(hh_id=W1[0]).first()
        assert own.data["visit"].get("outside_own_ward") in (False, None)
    finally:
        db.close()
    mine = client.get("/api/survey/pending", headers=tr.login(client, "asha.pend1")).json()
    assert code not in {x["code"] for x in mine["houses"]}           # her list: her wards only
    assert client.get(f"/api/hh/{other}", headers=tr.login(client, "asha.pend1")).status_code == 403
    assert reg(client, other, first("pend-other-pan", "essential")).status_code == 403


def _login(client, user, pw):
    r = client.post("/api/auth/login", json={"username": user, "password": pw, "remember": False})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_change_ward_asha_from_ward_profile(client):
    h = tr.login(client, "coordinator")
    r = client.post(f"/api/onboarding/wards/{client.w2}/change-asha", headers=h,
                    json={"asha_name": "New Two", "asha_phone": "9123400001", "username": "asha.new2",
                          "password": "newtwo-2026"})
    assert r.status_code == 200, r.text
    assert r.json()["previous"] == []
    assert _login(client, "asha.new2", "newtwo-2026")
    roster = client.get("/api/onboarding/asha", headers=h).json()
    assert {(a["username"], a["role"]) for a in roster if a["ward_id"] == client.w2} == {("asha.new2", "primary")}
    assert W2[0] in {x["code"] for x in client.get("/api/survey/pending",
                                                   headers=_login(client, "asha.new2", "newtwo-2026")
                                                   ).json()["houses"]}
    # a backup is kept; the old primary loses the ward, is deactivated (no ward left) and keeps her history
    db = SessionLocal()
    db.merge(User(username="asha.bk2", full_name="Backup Two", role="asha", sites="*",
                  password_hash=hash_password(PW), active=True, failed_logins=0))
    from app.onboarding_models import AshaProfile, AshaWardHistory
    db.merge(AshaProfile(username="asha.bk2", phone="9123400009", must_change_password=False))
    db.add(AshaWard(username="asha.bk2", ward_id=client.w2, role="backup"))
    db.commit()
    db.close()
    r = client.post(f"/api/onboarding/wards/{client.w2}/change-asha", headers=h,
                    json={"asha_name": "Newer Two", "asha_phone": "9123400002", "username": "asha.new3",
                          "password": "newthree-2026"})
    assert r.status_code == 200, r.text
    assert r.json()["previous"] == ["asha.new2"] and r.json()["deactivated"] == ["asha.new2"]
    roster = client.get("/api/onboarding/asha", headers=h).json()
    assert {(a["username"], a["role"]) for a in roster if a["ward_id"] == client.w2} == \
        {("asha.new3", "primary"), ("asha.bk2", "backup")}
    db = SessionLocal()
    try:
        assert db.get(User, "asha.new2").active is False
        hist = db.query(AshaWardHistory).filter_by(username="asha.new2", ward_id=client.w2).one()
        assert hist.ended_by == "coordinator"
    finally:
        db.close()
    assert client.post("/api/auth/login", json={"username": "asha.new2", "password": "newtwo-2026"}).status_code == 401
    # bad input changes nothing
    r = client.post(f"/api/onboarding/wards/{client.w2}/change-asha", headers=h,
                    json={"asha_name": "X", "asha_phone": "12345678901", "username": "asha.bad"})
    assert r.status_code == 422
    roster = client.get("/api/onboarding/asha", headers=h).json()
    assert ("asha.new3", "primary") in {(a["username"], a["role"]) for a in roster}
    assert client.post(f"/api/onboarding/wards/{client.w2}/change-asha", headers=tr.login(client, "asha.pend1"),
                       json={"asha_name": "X", "asha_phone": "9123400003"}).status_code == 403


# ------------------------------------------------------------------ master dashboard counts ward-based work

def test_master_dashboard_counts_household_qr_visits_and_samples(client):
    """Households from the QR work have no site, so /api/summary used to show 0 visits and 0 samples for them."""
    from app.ext_survey_answers import SurveyState
    from app.models import HomeVisit, Household, WaterSample
    since = date.today() - timedelta(days=30)
    db = SessionLocal()
    ward = {h.hh_id: (h.current_ward_id or h.issued_ward_id) for h in db.query(Household).filter(Household.site_code.is_(None))}
    visited = [s.hh_id for s in db.query(SurveyState) if s.hh_id in ward and s.last_visit_at]
    legacy = db.query(HomeVisit).filter(HomeVisit.visit_on >= since).count()
    legacy_samples = db.query(WaterSample).filter(WaterSample.site_code.isnot(None), WaterSample.collected_on >= since).count()
    kl_samples = db.query(WaterSample).filter(WaterSample.site_code.is_(None), WaterSample.collected_on >= since,
                                              WaterSample.hh_id.in_(list(ward))).count()
    db.close()
    assert visited and any(ward[h] == client.w1 for h in visited)

    def streams(user):
        r = client.get("/api/summary?days=30", headers=tr.login(client, user))
        assert r.status_code == 200, r.text
        return {s["source"]: s["value"] for s in r.json()["streams"]}

    admin = streams("admin")
    assert admin["Household visits"] == legacy + len(visited)
    assert admin["Water samples"] == legacy_samples + kl_samples
    asha = streams("asha.pend1")                                     # ward-scoped ASHA: her wards only
    assert asha["Household visits"] == legacy + sum(1 for h in visited if ward[h] == client.w1)
