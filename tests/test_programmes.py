"""Programme framework (docs/PROGRAMMES.md): definitions, screening proposes but never enrols, state machine, tasks
scoped to ASHA wards, NTEP sensitivity (names, suppression), disaster vulnerability register, exports limited to the
declared columns, relief camps, alert tasks, brain codes queryable, page and portal wiring."""
import csv
import io
import os
import re
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_programmes.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import engine, query, registry  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onboarding_models import AshaWard  # noqa: E402
from app.programmes import exports, screening  # noqa: E402
from app.programmes import framework as fw  # noqa: E402
from app.programmes.tables import (ProgrammeCandidate, ProgrammeEnrolment, ProgrammeFacility,  # noqa: E402
                                   ProgrammeTask)
from app.security import Principal, hash_password, make_token  # noqa: E402

TODAY = date.today()
SITE = "PRG"
USERS = [("pg_admin", "admin", "*"), ("pg_coord", "coordinator", "*"), ("pg_mo", "mo", "*"),
         ("pg_jphn", "jphn", SITE), ("pg_asha1", "asha", SITE), ("pg_asha2", "asha", SITE),
         ("pg_sci", "scientist", "*"), ("pg_ward", "ward", SITE), ("pg_dso", "dso", "*"), ("pg_doc", "doctor", "*")]
P = {u: Principal(u, r, s) for u, r, s in USERS}
TB_NAME = "Ouseph Kunjappan Testname"
HEAD = "Chandrika Testhead"
BRAIN_MODULES = ["camp_stations", "households", "wash_survey", "idsp", "prog_ntep", "prog_disaster", "prog_senior"]


def hh(n):
    return f"PRG-{n:03d}"


def pid(n):
    return f"OBS-P-PG{n:04d}"


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    s.merge(m.Site(code=SITE, label="Programme test site", site_type="village", lat=9.9, lon=76.2, active=True))
    for u, role, sites in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites=sites, password_hash=hash_password("test-password-1")))
    lsgi = s.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="781").first()
    if lsgi is None:
        lsgi = m.GeoLsgi(district_code="07", lsgi_no="781", lsgi_type="gp", name_en="Programme Panchayat")
        s.add(lsgi)
        s.flush()
    wards = {}
    for no in ("001", "002"):
        w = s.query(m.GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=no).first() or \
            m.GeoWard(lsgi_id=lsgi.id, ward_no=no, name_en="", active=True, site_code=SITE)
        s.add(w)
        s.flush()
        wards[no] = w.id
    s.query(AshaWard).filter(AshaWard.username.in_(["pg_asha1", "pg_asha2"])).delete()
    s.add(AshaWard(username="pg_asha1", ward_id=wards["001"], role="primary"))
    s.add(AshaWard(username="pg_asha2", ward_id=wards["002"], role="primary"))
    for n in range(1, 11):
        s.merge(m.Household(hh_id=hh(n), site_code=SITE, code_scheme="legacy", status="active",
                            current_ward_id=wards["001"] if n <= 8 else wards["002"]))
    people = [(1, 1, 45, "m"), (2, 1, 40, "f"), (3, 1, 12, "f"),       # H1: TB index + contacts
              (4, 2, 78, "f"),                                        # H2: older woman alone, needs evacuation help
              (5, 3, 66, "m"), (6, 3, 30, "f"),                       # H3: flood-prone, 60+
              (7, 4, 35, "m"),                                        # H4: nothing
              (9, 9, 50, "m")]                                        # H9 (ward 2): TB, other ASHA
    for n, h, age, sex in people:
        s.merge(m.Person(person_id=pid(n), hh_id=hh(h), site_code=SITE, age=age, sex=sex, registered_on=TODAY))
    s.flush()
    s.merge(m.PersonPII(person_id=pid(1), name=TB_NAME, phone="9847000001"))
    s.merge(m.PersonPII(person_id=pid(9), name="Second Testpatient", phone="9847000009"))
    s.merge(m.HouseholdPII(hh_id=hh(2), head_name=HEAD, phone="9847000002", house_name="Thekkethil"))
    for n in (1, 9):
        s.add(m.IdspCase(site_code=SITE, hh_id=hh(n), person_id=pid(n), age=45, sex="m", syndrome="cough_fever_2w",
                         status="verified", first_source="idsp", onset=TODAY - timedelta(days=20),
                         first_reported=TODAY - timedelta(days=5)))
    s.merge(m.StationRecord(instance_id="pg-geri-4", person_id=pid(4), site_code=SITE, station="geri",
                            collected_on=TODAY - timedelta(days=30), age=78, alone=True, evac=True, cfs=6, data={}))
    s.merge(m.HouseholdSurvey(instance_id="pg-hs-3", hh_id=hh(3), site_code=SITE, collected_on=TODAY - timedelta(days=40),
                              hh_size=2, hh_n60=1, hh_n5=0, flood=True, flood_times=2))
    s.commit()
    out = engine.refresh(s, modules=BRAIN_MODULES)
    assert all("error" not in v for v in out["modules"].values()), out
    yield s
    s.close()


@pytest.fixture(scope="module")
def client(db):
    with TestClient(app) as c:
        yield c


def auth(user):
    u = SessionLocal().get(m.User, user)
    return {"Authorization": f"Bearer {make_token(u)}"}


def cand(db, prog, etype, eid, status="open"):
    db.expire_all()
    return db.query(ProgrammeCandidate).filter_by(programme=prog, entity_type=etype, entity_id=eid, status=status).first()


def enr(db, prog, eid):
    db.expire_all()
    return db.query(ProgrammeEnrolment).filter_by(programme=prog, entity_id=eid).order_by(ProgrammeEnrolment.id.desc()).first()


# ------------------------------------------------------------------ definitions

def test_definitions_load_and_validate():
    progs = fw.load_all(force=True)
    assert {"ntep", "disaster", "senior", "nutrition", "livelihood", "idsp"} <= set(progs)
    assert progs["nutrition"].status == "draft" and progs["livelihood"].status == "draft"
    assert not progs["idsp"].enrols and progs["idsp"].body["wraps"]["module"] == "idsp"
    assert progs["ntep"].states["confirmed"]["requires"] == ["external_ref"]
    for bad, msg in [({"key": "x1", "name_en": "X", "owner_agency": "Y", "fields": [{"key": "f", "type": "text"}]}, "free text"),
                     ({"key": "x1", "name_en": "X", "owner_agency": "Y", "privacy": {"name_roles": ["scientist"]}}, "read names"),
                     ({"key": "x1", "name_en": "X", "owner_agency": "Y", "states": [{"key": "a"}],
                       "exports": [{"key": "e", "columns": [{"name": "n", "source": "pii.name"}]}]}, "PII"),
                     ({"key": "x1", "name_en": "X", "owner_agency": "Y", "states": [{"key": "a"}],
                       "exports": [{"key": "e", "columns": [{"name": "n", "source": "person.aadhaar"}]}]}, "unknown column")]:
        with pytest.raises(fw.DefinitionError, match=msg):
            fw.validate(bad)


def test_defs_versioned(db):
    out = fw.sync_defs(db)
    assert {d["key"] for d in out} >= {"ntep", "disaster"}
    from app.programmes.tables import ProgrammeDef
    n = db.query(ProgrammeDef).filter_by(key="ntep").count()
    fw.sync_defs(db)
    assert db.query(ProgrammeDef).filter_by(key="ntep").count() == n      # unchanged file: no new version


def test_brain_modules_registered_per_programme(db):
    mods = registry.discover()
    assert {"prog_ntep", "prog_disaster", "prog_senior", "prog_nutrition", "prog_livelihood"} <= set(mods)
    assert "prog_idsp" not in mods                                       # the IDSP view reuses the idsp module


# ------------------------------------------------------------------ screening proposes, never enrols

def test_screening_proposes_but_does_not_enrol(db):
    prog = fw.get("ntep")
    before = db.query(ProgrammeEnrolment).filter_by(programme="ntep").count()
    res = screening.run(db, prog)
    assert res["new"] >= 2
    c = cand(db, "ntep", "person", pid(1))
    assert c is not None and "cough_2w" in c.reasons and "fever_2w" in c.reasons and c.ward_id
    assert cand(db, "ntep", "person", pid(7)) is None
    assert db.query(ProgrammeEnrolment).filter_by(programme="ntep").count() == before
    again = screening.run(db, prog)                                     # idempotent
    assert again["new"] == 0
    with pytest.raises(ValueError, match="(?i)draft"):
        screening.run(db, fw.get("nutrition"))


def test_screening_form_makes_a_candidate(db, client):
    r = client.post("/api/programmes/ntep/screen", headers=auth("pg_asha1"),
                    json={"entity_type": "person", "entity": pid(7), "answers": {"haemoptysis": True}})
    assert r.status_code == 200, r.text
    assert r.json()["candidate_id"] and r.json()["reasons"] == ["haemoptysis"]
    assert enr(db, "ntep", pid(7)) is None
    r = client.post("/api/programmes/ntep/screen", headers=auth("pg_asha1"),
                    json={"entity_type": "person", "entity": pid(7), "answers": {"notes": "free text"}})
    assert r.status_code == 400
    r = client.post("/api/programmes/ntep/screen", headers=auth("pg_asha2"),        # ward 1 is not hers
                    json={"entity_type": "person", "entity": pid(7), "answers": {"cough_2w": True}})
    assert r.status_code == 403


def test_dismiss_keeps_it_dismissed(db, client):
    c = cand(db, "ntep", "person", pid(7))
    r = client.post(f"/api/programmes/ntep/candidates/{c.id}/dismiss", headers=auth("pg_mo"), json={"reason": "nonsense"})
    assert r.status_code == 400
    r = client.post(f"/api/programmes/ntep/candidates/{c.id}/dismiss", headers=auth("pg_mo"), json={"reason": "data_error"})
    assert r.status_code == 200
    screening.run(db, fw.get("ntep"))
    assert cand(db, "ntep", "person", pid(7)) is None


# ------------------------------------------------------------------ state machine (NTEP flow)

def test_ntep_state_machine(db, client):
    db.merge(ProgrammeFacility(programme="ntep", key="dmc_test", name="Test DMC", facility_type="dmc"))
    db.commit()
    c = cand(db, "ntep", "person", pid(1))
    r = client.post(f"/api/programmes/ntep/candidates/{c.id}/accept", headers=auth("pg_asha1"), json={})
    assert r.status_code == 200, r.text
    eid = r.json()["enrolment_id"]
    e = enr(db, "ntep", pid(1))
    assert e.state == "screened" and e.asha_username == "pg_asha1"
    assert cand(db, "ntep", "person", pid(1), "accepted").enrolment_id == eid
    url = f"/api/programmes/ntep/enrolments/{eid}/transition"
    assert client.post(url, headers=auth("pg_asha1"), json={"to_state": "confirmed"}).status_code == 400   # skip
    assert client.post(url, headers=auth("pg_asha1"), json={"to_state": "presumptive"}).status_code == 200
    r = client.post(url, headers=auth("pg_asha1"), json={"to_state": "referred"})
    assert r.status_code == 400 and "facility" in r.json()["detail"]
    assert client.post(url, headers=auth("pg_asha1"), json={"to_state": "referred", "facility": "dmc_test"}).status_code == 200
    tasks = db.query(ProgrammeTask).filter_by(enrolment_id=eid, state="referred").all()
    assert {t.task_key for t in tasks} == {"sample_given", "result_check"}
    # diagnosis is the health system's: an ASHA cannot record it; it needs the Ni-kshay ID
    assert client.post(url, headers=auth("pg_asha1"), json={"to_state": "confirmed", "external_ref": "12345678"}).status_code == 403
    r = client.post(url, headers=auth("pg_mo"), json={"to_state": "confirmed"})
    assert r.status_code == 400 and "Ni-kshay" in r.json()["detail"]
    assert client.post(url, headers=auth("pg_mo"), json={"to_state": "confirmed", "external_ref": "AB"}).status_code == 400
    assert client.post(url, headers=auth("pg_mo"), json={"to_state": "confirmed", "external_ref": "12345678"}).status_code == 200
    db.expire_all()
    assert all(t.status == "cancelled" for t in db.query(ProgrammeTask).filter_by(enrolment_id=eid, state="referred"))
    # contact tracing: the household members are proposed at once (not enrolled)
    c2 = cand(db, "ntep", "person", pid(2))
    assert c2 is not None and "household_contact" in c2.reasons
    assert enr(db, "ntep", pid(2)) is None
    r = client.post(url, headers=auth("pg_mo"), json={"to_state": "active"})
    assert r.status_code == 400 and "treatment_start" in r.json()["detail"]
    r = client.post(url, headers=auth("pg_mo"), json={"to_state": "active", "values": {"treatment_start": TODAY.isoformat(),
                                                                                         "phase": "intensive"}})
    assert r.status_code == 200
    adh = db.query(ProgrammeTask).filter_by(enrolment_id=eid, task_key="adherence").order_by(ProgrammeTask.due).all()
    assert len(adh) == 6 and adh[0].due == TODAY + timedelta(days=30) and adh[1].due == TODAY + timedelta(days=60)
    assert all(t.assignee == "pg_asha1" and t.owner_role == "asha" for t in adh)
    r = client.post(url, headers=auth("pg_mo"), json={"to_state": "completed", "outcome": "not_a_code"})
    assert r.status_code == 400


def test_tasks_scoped_to_asha_wards(db, client):
    # second TB patient in ward 2, enrolled directly by the MO, assigned to the ward-2 ASHA
    r = client.post("/api/programmes/ntep/enrolments", headers=auth("pg_mo"),
                    json={"entity_type": "person", "entity": pid(9), "state": "confirmed", "external_ref": "87654321"})
    assert r.status_code == 200, r.text
    t1 = client.get("/api/programmes/tasks?due=all", headers=auth("pg_asha1")).json()["tasks"]
    t2 = client.get("/api/programmes/tasks?due=all", headers=auth("pg_asha2")).json()["tasks"]
    assert t1 and t2
    assert all(t["entity"] != pid(9) for t in t1) and all(t["entity"] == pid(9) for t in t2 if t["programme"] == "ntep")
    adh = next(t for t in t1 if t["task_key"] == "adherence")
    r = client.post(f"/api/programmes/tasks/{adh['id']}", headers=auth("pg_asha2"), json={"status": "done"})
    assert r.status_code == 403
    r = client.post(f"/api/programmes/tasks/{adh['id']}", headers=auth("pg_asha1"),
                    json={"status": "done", "answers": {"doses_missed": 2, "side_effects": ["nausea_vomiting"],
                                                        "phase": "continuation"}})
    assert r.status_code == 200, r.text
    assert enr(db, "ntep", pid(1)).data["phase"] == "continuation"          # updates_field
    # ASHA 2 cannot open ASHA 1's patient
    e1 = enr(db, "ntep", pid(1))
    assert client.get(f"/api/programmes/ntep/enrolments/{e1.id}", headers=auth("pg_asha2")).status_code == 403
    assert client.get(f"/api/programmes/ntep/enrolments/{e1.id}", headers=auth("pg_asha1")).status_code == 200


# ------------------------------------------------------------------ NTEP sensitivity

def test_ntep_names_only_for_health_staff_and_assigned_asha(db, client):
    body = client.get("/api/programmes/ntep/enrolments", headers=auth("pg_mo")).json()
    assert any(r["name"] == TB_NAME for r in body["enrolments"])
    mine = client.get("/api/programmes/ntep/enrolments", headers=auth("pg_asha1")).json()["enrolments"]
    assert [r["entity"] for r in mine] == [pid(1)]
    for user in ("pg_coord", "pg_sci", "pg_dso"):
        assert client.get("/api/programmes/ntep/enrolments", headers=auth(user)).status_code == 403
        assert client.get("/api/programmes/ntep/candidates", headers=auth(user)).status_code == 403
        r = client.get("/api/programmes/ntep/summary", headers=auth(user))
        assert r.status_code == 200
        txt = r.text
        assert TB_NAME not in txt and "9847" not in txt and pid(1) not in txt
        j = r.json()
        assert j["suppression"]["applies"] is True
        for w in j["wards"]:                         # 1-4 hidden; total hidden when a part is
            for v in w["states"].values():
                assert v is None or v == 0 or v >= 5
            if w["suppressed"]:
                assert w["total"] is None
    assert client.get("/api/programmes/ntep/summary", headers=auth("pg_ward")).status_code == 403   # not an NTEP role
    j = client.get("/api/programmes/ntep/summary", headers=auth("pg_mo")).json()
    assert j["suppression"]["applies"] is False and j["overall"]["states"]["active"] >= 1


def test_ntep_never_on_public_pages(client):
    for path in ("/api/public/h/PRG-001/me", "/api/portal/ward/overview"):
        r = client.get(path)
        assert TB_NAME not in r.text and "ntep" not in r.text.lower()


def test_ntep_brain_codes_suppressed_for_no_name_roles(db, client):
    engine.refresh(db, modules=["prog_ntep"])
    spec = {"measures": [{"code": "prog.ntep.transition", "agg": "count_entities", "op": "eq", "value": "confirmed"}],
            "group_by": []}
    r = client.post("/api/brain/query", headers=auth("pg_mo"), json=spec).json()
    assert r["rows"][0]["prog.ntep.transition:count_entities"] >= 2
    r = client.post("/api/brain/query", headers=auth("pg_dso"), json=spec).json()
    row = r["rows"][0]
    v = row.get("prog.ntep.transition:count_entities")
    assert v is None or v >= 5
    assert client.post("/api/brain/query", headers=auth("pg_ward"), json=spec).status_code == 403


# ------------------------------------------------------------------ disaster register

def test_disaster_vulnerability_list_from_seeded_data(db, client):
    prog = fw.get("disaster")
    screening.run(db, prog)
    c2, c3 = cand(db, "disaster", "household", hh(2)), cand(db, "disaster", "household", hh(3))
    assert c2 is not None and {"elderly_alone", "needs_evac_help", "frail", "older_person"} <= set(c2.reasons)
    assert c2.band == "high" and c2.score >= 5
    assert c3 is not None and {"flood_prone", "older_person"} <= set(c3.reasons) and c3.band == "medium"
    assert cand(db, "disaster", "household", hh(4)) is None
    assert db.query(ProgrammeEnrolment).filter_by(programme="disaster", entity_id=hh(2)).count() == 0
    # priority list: names for the ASHA of the ward, counts only for the ward member
    j = client.get("/api/programmes/disaster/priority", headers=auth("pg_asha1")).json()
    assert j["lists"] is True
    rows = [r for w in j["wards"] for r in w["households"]]
    assert rows[0]["entity"] == hh(2) and rows[0]["name"] == HEAD and rows[0]["verified"] is False
    j = client.get("/api/programmes/disaster/priority", headers=auth("pg_ward")).json()
    assert j["lists"] is False and HEAD not in str(j) and hh(2) not in str(j)
    assert all(v is None or v == 0 or v >= 5 for w in j["wards"] for v in w["bands"].values())
    assert client.get("/api/programmes/disaster/priority", headers=auth("pg_asha2")).json()["wards"] == [] or \
        hh(2) not in str(client.get("/api/programmes/disaster/priority", headers=auth("pg_asha2")).json())


def test_disaster_accept_verify_alert_and_relief_camp(db, client):
    c2 = cand(db, "disaster", "household", hh(2))
    r = client.post(f"/api/programmes/disaster/candidates/{c2.id}/accept", headers=auth("pg_asha1"), json={})
    assert r.status_code == 200, r.text
    e = enr(db, "disaster", hh(2))
    assert e.band == "high" and e.state == "registered"
    verify = db.query(ProgrammeTask).filter_by(enrolment_id=e.id, task_key="verify_visit").one()
    assert verify.due == TODAY + timedelta(days=14)
    r = client.post(f"/api/programmes/disaster/enrolments/{e.id}/transition", headers=auth("pg_asha1"),
                    json={"to_state": "verified"})
    assert r.status_code == 200
    pre = db.query(ProgrammeTask).filter_by(enrolment_id=e.id, task_key="premonsoon_check").one()
    assert pre.due.month == 5 and pre.due.day == 1 and pre.due > TODAY
    out = screening.run_alerts(db, fw.get("disaster"), triggers={"flood"})
    assert out["tasks"] >= 2
    assert screening.run_alerts(db, fw.get("disaster"), triggers={"flood"})["tasks"] == 0      # once a day
    titles = {t.entity_id: t.title_en for t in db.query(ProgrammeTask).filter_by(programme="disaster", state="alert")}
    assert "not yet verified" not in titles[hh(2)] and "not yet verified" in titles[hh(3)]
    # relief camp: the ward member opens it and registers the household; needs are coded
    w1 = e.ward_id
    r = client.post("/api/programmes/relief/camps", headers=auth("pg_ward"),
                    json={"name": "Test LP School", "ward_id": w1, "trigger": "flood"})
    assert r.status_code == 200, r.text
    camp = r.json()["id"]
    assert client.post(f"/api/programmes/relief/camps/{camp}/stays", headers=auth("pg_ward"),
                       json={"household": hh(2), "persons": 1, "needs": {"wish": True}}).status_code == 400
    r = client.post(f"/api/programmes/relief/camps/{camp}/stays", headers=auth("pg_ward"),
                    json={"household": hh(2), "persons": 1, "needs": {"medicines": True, "medical_attention": 1}})
    assert r.status_code == 200, r.text
    s = r.json()["camp"]
    assert s["persons_now"] == 1 and s["needs"]["medicines"] == 1 and s["priority_households_now"] == 1
    assert HEAD not in str(s)
    assert enr(db, "disaster", hh(2)).state == "evacuated"
    assert client.post(f"/api/programmes/relief/camps/{camp}/close", headers=auth("pg_ward")).status_code == 200
    assert client.post("/api/programmes/relief/camps", headers=auth("pg_sci"), json={"name": "x"}).status_code == 403


# ------------------------------------------------------------------ exports

def _csv(r):
    return list(csv.reader(io.StringIO(r.text)))


def test_exports_have_only_declared_columns(db, client):
    for key, exp, user in (("ntep", "sts_list", "pg_mo"), ("disaster", "lsgi_register", "pg_coord"),
                           ("disaster", "ksdma_ward_summary", "pg_ward"), ("ntep", "ward_summary", "pg_dso")):
        prog = fw.get(key)
        declared = [c["name"] for c in next(e for e in prog.body["exports"] if e["key"] == exp)["columns"]]
        r = client.get(f"/api/programmes/{key}/exports/{exp}.csv", headers=auth(user))
        assert r.status_code == 200, (key, exp, r.text)
        rows = _csv(r)
        assert rows[0] == declared
        assert all(len(row) == len(declared) for row in rows[1:])
    rows = _csv(client.get("/api/programmes/ntep/exports/sts_list.csv", headers=auth("pg_mo")))
    hdr = rows[0]
    rec = next(r for r in rows[1:] if r[hdr.index("name")] == TB_NAME)
    assert rec[hdr.index("nikshay_id")] == "12345678" and rec[hdr.index("facility")] == "Test DMC"
    assert rec[hdr.index("doses_missed_last_visit")] == "2"
    # no names for the ward-level export, nor for roles outside the export's list
    txt = client.get("/api/programmes/ntep/exports/ward_summary.csv", headers=auth("pg_dso")).text
    assert TB_NAME not in txt and "9847" not in txt
    assert client.get("/api/programmes/ntep/exports/sts_list.csv", headers=auth("pg_coord")).status_code == 403
    assert client.get("/api/programmes/ntep/exports/sts_list.csv", headers=auth("pg_dso")).status_code == 403
    reg = _csv(client.get("/api/programmes/disaster/exports/lsgi_register.csv", headers=auth("pg_coord")))
    assert reg[1][reg[0].index("household_code")] == hh(2)                      # highest score first
    assert reg[1][reg[0].index("head_of_household")] == HEAD


def test_export_builder_never_adds_columns(db):
    prog = fw.get("senior")
    header, rows = exports.build(db, prog, "referral_list", P["pg_coord"])
    assert header == [c["name"] for c in prog.body["exports"][0]["columns"]]


# ------------------------------------------------------------------ senior care, brain codes, indicators

def test_senior_register_proposes_all_60_plus(db):
    screening.run(db, fw.get("senior"))
    c4, c5 = cand(db, "senior", "person", pid(4)), cand(db, "senior", "person", pid(5))
    assert c4 is not None and c4.band == "high" and "lives_alone" in c4.reasons
    assert c5 is not None and c5.band == "routine"
    assert cand(db, "senior", "person", pid(6)) is None                          # 30 years old


def test_brain_codes_queryable(db, client):
    engine.refresh(db, modules=["prog_ntep", "prog_disaster", "prog_senior"])
    cat = client.get("/api/brain/catalog", headers=auth("pg_coord")).json()
    codes = {c["code"] for c in cat["codes"]}
    assert {"prog.disaster.band", "prog.senior.factor", "prog.ntep.state"} <= codes
    v = query.Viewer.of(db, P["pg_coord"])
    r = query.run(db, v, {"measures": [{"code": "prog.disaster.band", "agg": "count_entities", "op": "eq", "value": "high"}],
                          "group_by": []})
    assert r["rows"][0]["prog.disaster.band:count_entities"] >= 1        # coordinator sees names: no suppression
    sci = {c["code"] for c in client.get("/api/brain/catalog", headers=auth("pg_sci")).json()["codes"]}
    assert "prog.disaster.band" in sci and "prog.ntep.state" in sci
    ward = {c["code"] for c in client.get("/api/brain/catalog", headers=auth("pg_ward")).json()["codes"]}
    assert "prog.disaster.band" in ward and not any(c.startswith("prog.ntep.") for c in ward)
    r = client.get("/api/programmes/disaster/indicators", headers=auth("pg_admin")).json()
    ind = {i["key"]: i for i in r["indicators"]}
    assert ind["high_band"]["available"] and ind["high_band"]["value"] >= 1
    r = client.get("/api/programmes/idsp/indicators", headers=auth("pg_mo")).json()
    assert {i["key"] for i in r["indicators"]} == {"cases", "water_borne", "signals"}


def test_draft_programmes_do_not_enrol(db, client):
    r = client.post("/api/programmes/nutrition/enrolments", headers=auth("pg_admin"),
                    json={"entity_type": "person", "entity": pid(3)})
    assert r.status_code == 400 and "draft" in r.json()["detail"].lower()
    lst = client.get("/api/programmes", headers=auth("pg_admin")).json()["programmes"]
    nut = next(p for p in lst if p["key"] == "nutrition")
    assert nut["status"] == "draft" and not nut["can"]["enrol"]


def test_programme_list_by_role(client):
    keys = lambda u: {p["key"] for p in client.get("/api/programmes", headers=auth(u)).json()["programmes"]}  # noqa
    assert "ntep" not in keys("pg_ward") and "disaster" in keys("pg_ward")
    assert {"ntep", "disaster", "senior", "idsp"} <= keys("pg_mo")


# ------------------------------------------------------------------ page and portal wiring

def test_page_served_and_csp_safe(client):
    r = client.get("/programmes")
    assert r.status_code == 200 and '<script src="/static/programmes.js"></script>' in r.text
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", r.text) is None
    js = client.get("/static/programmes.js").text
    assert "http://" not in js and "https://" not in js and "innerHTML" not in js
    portal = client.get("/static/portal.js").text
    assert "/api/programmes" in portal and "Programmes" in portal


def test_portal_programme_presets_run_for_their_roles(db, client):
    """The portal builds one preset per programme from its indicators (measure `as` = indicator key, by area)."""
    engine.refresh(db, modules=["prog_ntep", "prog_disaster", "prog_senior"])
    for user, keys in (("pg_coord", ["disaster", "senior"]), ("pg_mo", ["ntep", "senior", "disaster"]),
                       ("pg_doc", ["ntep", "senior"])):
        lst = {p["key"]: p for p in client.get("/api/programmes", headers=auth(user)).json()["programmes"]}
        for k in keys:
            measures = [dict(i["measure"], **{"as": i["key"]}) for i in lst[k]["indicators"]]
            r = client.post("/api/brain/query", headers=auth(user), json={"measures": measures, "group_by": ["ward"]})
            assert r.status_code == 200, (user, k, r.text)
            assert {m["key"] for m in r.json()["meta"]["measures"]} >= {i["key"] for i in lst[k]["indicators"]}
