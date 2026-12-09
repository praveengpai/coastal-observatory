"""Pilots E7/E8/E9, X9 citizen science, H9 fishers: intake, signals, QC, privacy, roles, E4 index link."""
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_pilots.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import pilots as P  # noqa: E402
from app.onehealth.core_tables import OhSignal, OhSite  # noqa: E402
from app.onehealth.pilots_tables import FisherReport, PilotSample, PilotVolunteerPII  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("pl_admin", "admin"), ("pl_coord", "coordinator"), ("pl_sci", "scientist"), ("pl_lab", "lab"),
         ("pl_cit1", "citizen"), ("pl_cit2", "citizen"), ("pl_asha", "asha"), ("pl_mo", "mo"), ("pl_dso", "dso"),
         ("pl_ward", "ward"), ("pl_vet", "vet")]
TODAY = date.today()


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.commit()
    # Landing centres map to real coastal cells in partners.json; other test files may write a high Vibrio index for
    # those cells today. Point them at cells only this file uses, so the H9 rules here see no index unless set below.
    from app.ext_oh_core import ensure_seeded
    from app.onehealth.core_tables import OhSite
    ensure_seeded(s)
    for code, cell in (("LND-01", "CC-PLT1"), ("LND-02", "CC-PLT2"), ("LND-03", "CC-PLT3")):
        row = s.get(OhSite, code)
        if row is not None:
            row.cell_code = cell
    s.commit()
    yield s
    s.close()


@pytest.fixture(scope="module")
def client(db):
    return TestClient(app)


def auth(db, u):
    return {"Authorization": f"Bearer {make_token(db.get(m.User, u))}"}


def signals(db, module=None):
    db.expire_all()
    q = db.query(OhSignal)
    return q.filter_by(source_module=module).all() if module else q.all()


def new_sample(client, db, user="pl_lab", **kw):
    body = {"oh_site_code": "BTH-01", "matrix": "water", **kw}
    r = client.post("/api/oh/pilots/samples", json=body, headers=auth(db, user))
    assert r.status_code == 200, r.text
    return r.json()["sample_code"]


def test_sites_seeded_and_config(client, db):
    r = client.get("/api/oh/pilots/config", headers=auth(db, "pl_sci"))
    assert r.status_code == 200
    codes = {t["code"] for t in r.json()["tests"]}
    assert {"ecoli_cfu", "fla_amoeba", "naegleria", "leptospira", "hep_a"} <= codes
    s = client.get("/api/oh/pilots/summary", headers=auth(db, "pl_sci")).json()
    assert {x["code"] for x in s["sites"]} >= {"CAN-01", "BTH-01", "LND-01"}
    assert s["placeholder"] is True


def test_sample_and_result_json_intake(client, db):
    code = new_sample(client, db, oh_site_code="CAN-01")
    assert code.startswith("P") and "-" in code
    r = client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"rows": [
        {"sample_code": code, "test_code": "ecoli_cfu", "value": 2400, "lab": "NIO", "tested_on": TODAY.isoformat()},
        {"sample_code": code, "test_code": "hep_e", "result": "neg"}]})
    assert r.status_code == 200 and r.json()["saved"] == 2 and r.json()["signals"] == 0
    # same row again updates, does not duplicate
    client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "ecoli_cfu", "value": 3000})
    res = client.get(f"/api/oh/pilots/results?sample_code={code}", headers=auth(db, "pl_sci")).json()["results"]
    assert len(res) == 2 and {x["value"] for x in res if x["test_code"] == "ecoli_cfu"} == {3000.0}
    db.expire_all()
    assert db.query(PilotSample).filter_by(sample_code=code).one().status == "tested"


def test_csv_intake_and_unknown_test(client, db):
    csv_s = "sample_code,oh_site_code,matrix,species,collected_at,lat,lon\nP26-990001,LND-01,fish,sardine,2026-12-01T07:30,10.18,76.17\n" \
            "P26-990002,LND-01,shellfish,clam,2026-12-01,10.18,76.17\nP26-990002,LND-01,shellfish,,,,\n"
    r = client.post("/api/oh/pilots/samples/csv", headers=auth(db, "pl_lab"), files={"file": ("s.csv", csv_s, "text/csv")})
    assert r.json()["saved"] == 2 and len(r.json()["errors"]) == 1
    csv_r = "sample_code,test_code,value,result,unit,lab,tested_on\nP26-990001,v_vulnificus,,neg,,NIO,2026-12-03\n" \
            "P26-990001,vibrio_total,120,,CFU/mL,NIO,2026-12-03\nP26-990001,not_a_test,1,,,NIO,2026-12-03\nP26-000000,ecoli_cfu,1,,,NIO,2026-12-03\n"
    r = client.post("/api/oh/pilots/results/csv", headers=auth(db, "pl_lab"), files={"file": ("r.csv", csv_r, "text/csv")}).json()
    assert r["saved"] == 2 and len(r["errors"]) == 2 and "unknown test" in r["errors"][0]["error"]
    bad = client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": "P26-990001", "test_code": "zzz", "value": 1})
    assert bad.status_code == 422


def test_vibrio_in_seafood_warning(client, db):
    r = client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"),
                    json={"sample_code": "P26-990002", "test_code": "v_parahaemolyticus", "result": "pos"})
    assert r.json()["signals"] == 1
    s = signals(db, "E9")
    assert len(s) == 1 and s[0].severity == "warning" and s[0].pillar == "environment"


def test_canal_signals(client, db):
    code = new_sample(client, db, oh_site_code="CAN-02")
    client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "ecoli_cfu", "value": 250000})
    client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "norovirus", "result": "pos"})
    e7 = [x for x in signals(db, "E7") if x.dedup_key.startswith(f"{code}:")]
    assert {x.kind for x in e7} == {"faecal_indicator_high", "pathogen_detected"} and all(x.severity == "warning" for x in e7)


def test_cpcb_class_b_and_fssai_rules():
    ev = P.evaluate
    assert ev("canal", "water", "ecoli_cfu", 2500, None) is None and ev("canal", "water", "ecoli_cfu", 2501, None)[0] == "watch"
    assert ev("canal", "water", "ecoli_cfu", 25000, None)[0] == "warning"
    assert ev("bathing", "water", "ecoli_cfu", 500, None) is None and ev("bathing", "water", "ecoli_cfu", 501, None)[0] == "watch"
    assert ev("bathing", "water", "ecoli_cfu", 2501, None)[0] == "warning"
    assert ev("landing_centre", "fish", "v_cholerae", None, "pos")[0] == "alert"           # FSSAI: absent in 25 g
    assert ev("landing_centre", "shellfish", "v_vulnificus", None, "pos")[0] == "warning"


def test_amoeba_alert_raised_once(client, db):
    code = new_sample(client, db, oh_site_code="BTH-02")
    for _ in range(3):
        client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "fla_amoeba", "result": "positive"})
    client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "naegleria", "result": "pos"})
    s = [x for x in signals(db, "E8") if x.kind == "amoeba_positive"]
    assert len(s) == 2 and all(x.severity == "alert" for x in s)      # one per test code, never per upload
    assert len([x for x in s if x.dedup_key == f"{code}:fla_amoeba"]) == 1


def test_citizen_own_only_and_cannot_qc(client, db):
    h1, h2 = auth(db, "pl_cit1"), auth(db, "pl_cit2")
    r = client.post("/api/oh/pilots/citizen/samples", headers=h1, json={
        "oh_site_code": "BTH-01", "lat": 10.02, "lon": 76.22, "readings": {"tds": 410, "ph": 7.1, "aquadip": "pos"}})
    assert r.status_code == 200 and r.json()["qc_status"] == "pending"
    code = r.json()["sample_code"]
    assert client.post("/api/oh/pilots/citizen/samples", headers=h1, json={"oh_site_code": "BTH-01"}).status_code == 422   # GPS needed
    client.post("/api/oh/pilots/citizen/observations", headers=h2, json={"kind": "fish_kill", "lat": 10.0, "lon": 76.2, "note": "dead fish"})
    mine1 = client.get("/api/oh/pilots/citizen/mine", headers=h1).json()
    mine2 = client.get("/api/oh/pilots/citizen/mine", headers=h2).json()
    assert [s["sample_code"] for s in mine1["samples"]] == [code] and mine1["observations"] == []
    assert mine2["samples"] == [] and len(mine2["observations"]) == 1
    assert client.post(f"/api/oh/pilots/qc/sample/{code}", headers=h1, json={"decision": "accept"}).status_code == 403
    assert client.get("/api/oh/pilots/qc", headers=h1).status_code == 403
    assert client.post("/api/oh/pilots/samples", headers=h1, json={"oh_site_code": "BTH-01"}).status_code == 403
    assert client.post("/api/oh/pilots/citizen/samples", headers=auth(db, "pl_lab"), json={}).status_code == 403
    # others do not see it in the sample list until accepted
    assert code not in [s["sample_code"] for s in client.get("/api/oh/pilots/samples", headers=auth(db, "pl_dso")).json()["samples"]]
    assert code in [s["sample_code"] for s in client.get("/api/oh/pilots/samples", headers=auth(db, "pl_sci")).json()["samples"]]


def test_scientist_qc_accept_raises_deferred_signal(client, db):
    h1, hs = auth(db, "pl_cit1"), auth(db, "pl_sci")
    code = client.post("/api/oh/pilots/citizen/samples", headers=h1, json={"oh_site_code": "BTH-01", "lat": 10.02, "lon": 76.22}).json()["sample_code"]
    # lab result on a citizen sample before QC: stored, but no signal yet
    r = client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": code, "test_code": "acanthamoeba", "result": "pos"})
    assert r.json()["saved"] == 1 and r.json()["signals"] == 0
    assert not [x for x in signals(db, "E8") if x.dedup_key.startswith(code)]
    q = client.get("/api/oh/pilots/qc", headers=hs).json()
    assert code in [s["sample_code"] for s in q["samples"]]
    ok = client.post(f"/api/oh/pilots/qc/sample/{code}", headers=hs, json={"decision": "accept", "note": "ok"})
    assert ok.status_code == 200 and ok.json()["signals"] == 1
    sig = [x for x in signals(db, "E8") if x.dedup_key == f"{code}:acanthamoeba"]
    assert len(sig) == 1 and sig[0].severity == "alert"
    # a rejected citizen sample never raises
    c2 = client.post("/api/oh/pilots/citizen/samples", headers=h1, json={"oh_site_code": "BTH-02", "lat": 10.04, "lon": 76.21}).json()["sample_code"]
    client.post("/api/oh/pilots/results", headers=auth(db, "pl_lab"), json={"sample_code": c2, "test_code": "naegleria", "result": "pos"})
    rej = client.post(f"/api/oh/pilots/qc/sample/{c2}", headers=hs, json={"decision": "reject"}).json()
    assert rej["qc_status"] == "rejected" and rej["signals"] == 0
    assert not [x for x in signals(db) if x.dedup_key == f"{c2}:naegleria"]
    db.expire_all()
    assert db.query(PilotSample).filter_by(sample_code=c2).one().status == "qc_rejected"


def test_volunteer_pii_separate(client, db):
    ha, hs = auth(db, "pl_admin"), auth(db, "pl_sci")
    r = client.post("/api/oh/pilots/volunteers", headers=ha, json={"username": "pl_cit1", "name": "Test Volunteer", "phone": "9000000000", "trained": True})
    assert r.status_code == 200 and r.json()["code"].startswith("V") and "name" not in r.json()
    code = r.json()["code"]
    lst = client.get("/api/oh/pilots/volunteers", headers=hs)
    assert lst.status_code == 200 and "Test Volunteer" not in lst.text and "9000000000" not in lst.text
    assert client.get(f"/api/oh/pilots/volunteers/{code}/pii", headers=hs).status_code == 403
    assert client.get(f"/api/oh/pilots/volunteers/{code}/pii", headers=auth(db, "pl_coord")).json()["name"] == "Test Volunteer"
    assert client.post("/api/oh/pilots/volunteers", headers=hs, json={}).status_code == 403
    assert db.get(PilotVolunteerPII, code) is not None
    c = client.post("/api/oh/pilots/citizen/samples", headers=auth(db, "pl_cit1"), json={"oh_site_code": "CAN-01", "lat": 9.97, "lon": 76.28}).json()
    db.expire_all()
    assert db.query(PilotSample).filter_by(sample_code=c["sample_code"]).one().volunteer_code == code


def test_fisher_report_validation_and_cluster(client, db):
    ha = auth(db, "pl_asha")
    assert client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "diarrhoea", "oh_site_code": "LND-02", "name": "X"}).status_code == 422
    assert client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "flu", "oh_site_code": "LND-02"}).status_code == 422
    assert client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "diarrhoea", "oh_site_code": "CAN-01"}).status_code == 422
    for role_user in ("pl_sci", "pl_ward", "pl_cit1", "pl_vet"):
        assert client.post("/api/oh/fishers/reports", headers=auth(db, role_user), json={"illness": "diarrhoea", "oh_site_code": "LND-02"}).status_code == 403
    r = client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "wound_infection", "oh_site_code": "LND-02", "days_lost": 3})
    assert r.status_code == 200 and r.json()["signals"] == 0       # one report is not a cluster (IDSP: 2 or more linked)
    r = client.post("/api/oh/fishers/reports", headers=auth(db, "pl_mo"), json={"illness": "ear_infection", "oh_site_code": "LND-02", "days_lost": 1, "person_id": "FSH-0007"})
    assert r.json()["signals"] == 1
    s = [x for x in signals(db, "H9") if x.kind == "fisher_vibrio_cluster"]
    assert len(s) == 1 and s[0].pillar == "human" and s[0].severity == "warning"
    assert client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "diarrhoea", "oh_site_code": "LND-02", "person_id": "Ravi Kumar"}).status_code == 422


def test_h9_links_to_e4_index(client, db):
    env = pytest.importorskip("app.onehealth.env_tables")
    VI = env.VibrioIndex
    from app.ext_oh_core import ensure_seeded
    ensure_seeded(db)
    site = db.get(OhSite, "LND-03")
    cell = "CC-PLT3"                      # unique to this file: the DB is shared with other test files
    site.cell_code = cell
    db.commit()
    row = db.query(VI).filter_by(cell_code=cell, day=TODAY).first()
    if row is None:
        db.add(VI(cell_code=cell, day=TODAY, score=72.0, level="warning", hab_level="normal"))
    else:
        row.score, row.level, row.hab_level = 72.0, "warning", "normal"
    db.commit()
    r = client.post("/api/oh/fishers/reports", headers=auth(db, "pl_asha"), json={"illness": "wound_infection", "oh_site_code": "LND-03"})
    assert r.json()["index_level"] == "warning" and r.json()["signals"] == 1
    assert [x for x in signals(db, "H9") if x.kind == "fisher_illness_high_index"]
    summ = client.get("/api/oh/fishers/summary", headers=auth(db, "pl_asha")).json()
    lc = {c["code"]: c for c in summ["landing_centres"]}
    assert lc["LND-03"]["index_level"] == "warning" and summ["index_available"] is True


def test_h9_without_index_degrades(client, db, monkeypatch):
    monkeypatch.setattr(P, "vibrio_index", lambda *a, **k: None)
    r = client.post("/api/oh/fishers/reports", headers=auth(db, "pl_asha"), json={"illness": "diarrhoea", "oh_site_code": "LND-01"})
    assert r.status_code == 200 and r.json()["index_level"] is None


def test_suppression_for_roles_without_names(client, db):
    ha = auth(db, "pl_asha")
    for _ in range(2):
        client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "diarrhoea", "oh_site_code": "LND-01", "ward_id": 7})
    pii = client.get("/api/oh/fishers/summary", headers=ha).json()
    low = client.get("/api/oh/fishers/summary", headers=auth(db, "pl_ward")).json()
    sci = client.get("/api/oh/fishers/summary", headers=auth(db, "pl_sci")).json()
    lnd = lambda d: {c["code"]: c for c in d["landing_centres"]}["LND-01"]      # noqa: E731
    assert lnd(pii)["cases"] == 3 and lnd(pii)["days_lost"] == 0
    assert lnd(low)["cases"] is None and lnd(sci)["cases"] is None and lnd(low)["days_lost"] is None
    assert {w["ward_id"]: w["cases"] for w in pii["wards"]}[7] == 2
    assert {w["ward_id"]: w["cases"] for w in low["wards"]}[7] is None
    assert low["suppressed_below"] == 5
    # LND-02 has 3 reports from the cluster test; check 5+ shows for everybody once reached
    for _ in range(3):
        client.post("/api/oh/fishers/reports", headers=ha, json={"illness": "diarrhoea", "oh_site_code": "LND-02"})
    assert lnd_code(client.get("/api/oh/fishers/summary", headers=auth(db, "pl_ward")).json(), "LND-02") >= 5


def lnd_code(d, code):
    return {c["code"]: c for c in d["landing_centres"]}[code]["cases"]


def test_fisher_rows_only_for_name_roles_and_denials(client, db):
    assert client.get("/api/oh/fishers/reports", headers=auth(db, "pl_asha")).status_code == 200
    for u in ("pl_sci", "pl_ward", "pl_dso", "pl_cit1"):
        assert client.get("/api/oh/fishers/reports", headers=auth(db, u)).status_code == 403
    assert client.get("/api/oh/fishers/summary", headers=auth(db, "pl_cit1")).status_code == 403
    assert client.get("/api/oh/pilots/summary", headers=auth(db, "pl_cit1")).status_code == 403
    assert client.get("/api/oh/pilots/summary").status_code == 401
    for path in ("/oh/pilots", "/oh/citizen", "/oh/fishers"):
        assert client.get(path).status_code == 200


def test_record_roles_denied(client, db):
    for u in ("pl_asha", "pl_dso", "pl_ward", "pl_vet"):
        assert client.post("/api/oh/pilots/samples", headers=auth(db, u), json={"oh_site_code": "CAN-01"}).status_code == 403
        assert client.post("/api/oh/pilots/results", headers=auth(db, u), json={"sample_code": "x", "test_code": "ecoli_cfu", "value": 1}).status_code == 403


def test_brain_module_extracts(db):
    from app.brain import registry
    mods = registry.modules()
    assert "oh_pilots" in mods
    assert any(o.code == "pilots.amoeba_positive" for o in mods["oh_pilots"].observations)
    from app.brain.engine import Ctx
    rows = list(mods["oh_pilots"].extract(Ctx(db, None)))
    assert any(r["code"] == "pilots.amoeba_positive" and r["entity_type"] == "catchment" for r in rows)
    assert any(r["code"] == "pilots.fisher_illness_count" and r["entity_type"] == "facility" for r in rows)
    assert not any(r["source_ref"].endswith("naegleria") and r["entity_id"] == "BTH-02" and "rejected" in r["source_ref"] for r in rows)
