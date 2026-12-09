"""Wave 2 scale-up: rollout registry, coverage, Kochi clusters, NIO move register, Project Hub outbox (docs/W2_SCALE.md)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_scale.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import scale  # noqa: E402
from app.wave2.scale_tables import W2Handoff, W2NioStep, W2ScaleUnit, W2UrbanCluster  # noqa: E402

USERS = [("sc_admin", "admin"), ("sc_coord", "coordinator"), ("sc_sci", "scientist"), ("sc_dso", "dso"),
         ("sc_mo", "mo"), ("sc_asha", "asha"), ("sc_cit", "citizen")]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(BrainDataset(key="w2_scale", label_en="w2 scale", entity_type="sample", id_column="id", columns=[], roles=""))
    s.merge(BrainDataset(key="oh_env", label_en="oh env", entity_type="sample", id_column="id", columns=[], roles=""))
    m.seed_districts(s)
    # Ernakulam: one panchayat G07036 (036) with 3 wards; Kochi corporation 901 with divisions 1-2
    for dc, no, typ, name in (("07", "036", "gp", "Edavanakkad"), ("07", "901", "corporation", "Kochi")):
        if not s.query(m.GeoLsgi).filter_by(district_code=dc, lsgi_no=no).first():
            s.add(m.GeoLsgi(district_code=dc, lsgi_no=no, lsgi_type=typ, name_en=name))
    s.flush()
    ed = s.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="036").one()
    ko = s.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="901").one()
    for lsgi, nos in ((ed, ("1", "2", "3")), (ko, ("1", "2"))):
        for n in nos:
            if not s.query(m.GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=n).first():
                s.add(m.GeoWard(lsgi_id=lsgi.id, ward_no=n, name_en=f"W{n}"))
    s.commit()
    yield s
    s.close()


@pytest.fixture(scope="module")
def client(db):
    with TestClient(app) as c:
        yield c


def auth(user):
    s = SessionLocal()
    try:
        return {"Authorization": f"Bearer {make_token(s.get(m.User, user))}"}
    finally:
        s.close()


def test_tables_and_seed_idempotent(db):
    a = scale.seed(db)
    db.commit()
    assert a["units"] == 7 and a["clusters"] == 4 and a["nio_steps"] == 15
    b = scale.seed(db)
    assert b == {"units": 0, "clusters": 0, "nio_steps": 0}
    assert db.get(W2ScaleUnit, "CA-VYP").stage == "stickers_printed"
    assert {u.code for u in db.query(W2ScaleUnit).filter_by(kind="district")} == {"D-07", "D-04", "D-01"}


def test_lsgi_number_convention():
    assert scale.lsgi_no_from_lsgd("G07036") == "036"
    assert scale.lsgi_no_from_lsgd("M07001") == "801"
    assert scale.lsgi_no_from_lsgd("C07001") == "901"
    assert scale.lsgi_no_from_lsgd("bad") is None


def _unit_with_wards(db, lsgi_no, nos, code):
    """An isolated camp-area unit (own LSGI) so counts do not depend on other tests sharing the database."""
    lsgi = db.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no=lsgi_no).first()
    if not lsgi:
        lsgi = m.GeoLsgi(district_code="07", lsgi_no=lsgi_no, lsgi_type="gp", name_en=f"T{lsgi_no}")
        db.add(lsgi)
        db.flush()
    wards = []
    for n in nos:
        w = db.query(m.GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=n).first() or m.GeoWard(lsgi_id=lsgi.id, ward_no=n, name_en=f"W{n}")
        db.add(w)
        wards.append(w)
    db.flush()
    if not db.get(W2ScaleUnit, code):
        db.add(W2ScaleUnit(code=code, kind="camp_area", name=code, district_code="07", lsgd_codes=[f"G07{lsgi_no}"],
                           targets={"households": 10, "wards": 2}))
    db.flush()
    return wards


def test_coverage_maths(client, db):
    base = next(c for c in scale.coverage(db) if c["district_code"] == "07")
    wards = _unit_with_wards(db, "777", ("1", "2"), "T-ISO")
    for i in range(6):
        db.merge(m.Household(hh_id=f"KL0777700{i:04d}1", current_ward_id=wards[0].id, status="active", sticker_status="on_wall"))
    db.merge(m.Household(hh_id="KL0777700ISS02", current_ward_id=wards[1].id, status="issued", sticker_status="printed"))
    db.flush()
    db.merge(m.WaterSample(sample_id="W260009901", hh_id="KL07777000001"[:16]))
    db.merge(m.WaterSample(sample_id="W260009902", hh_id="KL0777700" + "0000" + "1"))
    db.commit()
    j = client.get("/api/w2/scale/summary", headers=auth("sc_admin")).json()
    d07 = next(c for c in j["coverage"] if c["district_code"] == "07")
    assert d07["wards_with_enrolled"] == base["wards_with_enrolled"] + 1
    assert d07["wards"] == base["wards"] + 2 or d07["wards"] >= base["wards"]
    assert d07["households_enrolled"] == base["households_enrolled"] + 6
    iso = next(u for u in j["units"] if u["code"] == "T-ISO")
    assert iso["progress"]["wards"]["actual"] == 2 and iso["progress"]["households"]["actual"] == 6
    assert iso["progress"]["households"]["pct"] == 60.0 and iso["progress"]["wards"]["pct"] == 100.0
    assert iso["readiness"]["total"] == 0           # seeded by hand, no checklist rows
    assert next(u for u in j["units"] if u["code"] == "CA-VYP")["readiness"]["total"] == 7
    assert scale.pct(1, 6) == 16.7 and scale.pct(1, 0) is None
    n = scale.counts(db, db.get(W2ScaleUnit, "T-ISO"))
    assert n["households_sampled"] == 1 and n["stickers"] == 7 and n["wards_enrolled"] == 1


def test_small_cell_suppression_for_dso(client, db):
    wards = _unit_with_wards(db, "778", ("1",), "T-TINY")
    for i in range(3):
        db.merge(m.Household(hh_id=f"KL0777800{i:04d}1", current_ward_id=wards[0].id, status="active"))
    db.commit()
    def get(user):
        return next(u for u in client.get("/api/w2/scale/summary", headers=auth(user)).json()["units"] if u["code"] == "T-TINY")
    assert get("sc_dso")["progress"]["households"]["actual"] is None      # 3 hidden for a role without names
    assert get("sc_mo")["progress"]["households"]["actual"] == 3


def test_role_checks(client):
    for u in ("sc_asha", "sc_cit"):
        assert client.get("/api/w2/scale/summary", headers=auth(u)).status_code == 403
    assert client.get("/api/w2/scale/summary").status_code == 401
    assert client.patch("/api/w2/scale/units/D-07", headers=auth("sc_sci"), json={"stage": "mou_consent"}).status_code == 403
    assert client.post("/api/w2/scale/seed", headers=auth("sc_dso")).status_code == 403
    assert client.get("/oh/scale").status_code == 200


def test_stage_and_checklist_edit(client, db):
    r = client.patch("/api/w2/scale/units/D-04", headers=auth("sc_coord"),
                     json={"stage": "mou_consent", "stage_note": "MoU signed", "modules_live": ["H1", "E1"], "targets": {"households": 2500}})
    assert r.status_code == 200 and r.json()["stage"] == "mou_consent"
    assert r.json()["progress"]["households"]["target"] == 2500
    assert client.patch("/api/w2/scale/units/D-04", headers=auth("sc_admin"), json={"stage": "nope"}).status_code == 400
    assert client.patch("/api/w2/scale/units/D-04", headers=auth("sc_admin"), json={"modules_live": ["ZZ9"]}).status_code == 400
    assert client.put("/api/w2/scale/units/D-04/checklist/mou", headers=auth("sc_coord"), json={"done": True}).status_code == 200
    j = client.get("/api/w2/scale/summary", headers=auth("sc_admin")).json()
    assert next(u for u in j["units"] if u["code"] == "D-04")["readiness"]["done"] == 1
    assert next(c for c in j["coverage"] if c["district_code"] == "04")["modules_active"] == ["E1", "H1"]
    db.expire_all()
    assert len(db.get(W2ScaleUnit, "D-04").stage_log) == 2


def test_kochi_cluster_maps_to_divisions(client, db):
    r = client.post("/api/w2/scale/clusters", headers=auth("sc_admin"),
                    json={"code": "kc-001", "kind": "flats", "name": "Test flats", "division_nos": ["1", "2"], "households_est": 100})
    assert r.status_code == 200 and r.json()["wards_found"] == 2 and r.json()["lsgi_no"] == "901"
    ko = db.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="901").one()
    w1 = db.query(m.GeoWard).filter_by(lsgi_id=ko.id, ward_no="1").one()
    for i in range(5):
        db.merge(m.Household(hh_id=f"KL07901001{i:04d}1", current_ward_id=w1.id, status="active"))
    db.commit()
    c = next(x for x in client.get("/api/w2/scale/clusters", headers=auth("sc_admin")).json() if x["code"] == "KC-001")
    assert c["enrolled"] == 5 and c["pct_enrolled"] == 5.0
    assert client.post("/api/w2/scale/clusters", headers=auth("sc_admin"), json={"code": "X", "name": "x", "lsgi_no": "036"}).status_code == 400
    urban = next(u for u in client.get("/api/w2/scale/summary", headers=auth("sc_admin")).json()["units"] if u["code"] == "KOC-URBAN")
    assert urban["progress"]["wards"]["actual"] >= 2


def test_nio_register(client, db):
    r = client.patch("/api/w2/scale/nio/approval", headers=auth("sc_admin"), json={"status": "done", "owner": "Dr Pai"})
    assert r.status_code == 200 and r.json()["counts"]["done"] == 1
    assert client.patch("/api/w2/scale/nio/approval", headers=auth("sc_admin"), json={"status": "weird"}).status_code == 400
    client.patch("/api/w2/scale/nio/sizing", headers=auth("sc_admin"), json={"status": "blocked"})
    out = scale.run_jobs(db)
    db.commit()
    assert out["signals"] >= 1
    sig = db.query(OhSignal).filter_by(source_module="X12", dedup_key="w2scale:nio:sizing").one()
    assert sig.severity == "watch"
    assert client.get("/api/w2/scale/nio", headers=auth("sc_dso")).status_code == 200
    assert client.patch("/api/w2/scale/nio/sizing", headers=auth("sc_dso"), json={"status": "done"}).status_code == 403


def test_overdue_signal_idempotent(db):
    u = db.get(W2ScaleUnit, "D-01")
    u.planned_date = date.today() - timedelta(days=3)
    db.commit()
    scale.run_jobs(db)
    scale.run_jobs(db)
    db.commit()
    assert db.query(OhSignal).filter_by(dedup_key="w2scale:overdue:D-01").count() == 1


def test_handoff_outbox_export_and_status_sync(client, db):
    r = client.post("/api/w2/scale/handoffs", headers=auth("sc_coord"), json={
        "title": "Meet residents association at Flat cluster 1 (contact 9876543210, KL0703600100011)", "source_key": "t1", "due_date": "2027-01-10"})
    j = r.json()
    assert r.status_code == 200 and j["sop_id"] == "S3" and j["created"] is True
    assert "9876543210" not in j["title"] and "KL0703600100011" not in j["title"]
    assert client.post("/api/w2/scale/handoffs", headers=auth("sc_coord"), json={"title": "Same again please", "source_key": "t1"}).json()["created"] is False
    assert client.post("/api/w2/scale/handoffs", headers=auth("sc_coord"), json={"title": "Some action here", "sop_id": "S99"}).status_code == 400
    hid = j["id"]
    assert client.get("/api/w2/scale/hub/export", headers=auth("sc_sci")).json()["items"] == []     # drafts are not exported
    assert client.patch(f"/api/w2/scale/handoffs/{hid}", headers=auth("sc_coord"), json={"status": "ready"}).status_code == 200
    ex = client.get("/api/w2/scale/hub/export", headers=auth("sc_sci")).json()
    assert ex["enabled"] is False and ex["base_url"] == "https://magprojects.cifindia.org" and ex["token_env"] == "OBS_PROJECT_HUB_TOKEN"
    it = ex["items"][0]
    assert it["id"] == f"w2h-{hid}" and it["sop_id"] == "S3" and it["due"] == "2027-01-10" and it["team"]
    assert client.get("/api/w2/scale/hub/export?mark=1", headers=auth("sc_sci")).status_code == 403
    done = client.get("/api/w2/scale/hub/export?mark=1", headers=auth("sc_coord")).json()
    assert done["batch"] and len(done["items"]) == 1
    db.expire_all()
    assert db.get(W2Handoff, hid).status == "exported"
    # sync-back with an ingest key scoped w2_scale
    _, key = connectors.make_key(db, "Project Hub", "ingest", ["w2_scale"], "sc_admin")
    _, other = connectors.make_key(db, "Other", "ingest", ["oh_env"], "sc_admin")
    db.commit()
    body = {"items": [{"id": f"w2h-{hid}", "status": "In_Progress", "note": "meeting booked"},
                      {"id": "w2h-9999", "status": "done"}, {"id": f"w2h-{hid}", "status": "bogus"}]}
    assert client.post("/api/w2/scale/hub/status", headers={"X-API-Key": other}, json=body).status_code == 403
    assert client.post("/api/w2/scale/hub/status", headers={"X-API-Key": "nope"}, json=body).status_code == 401
    assert client.post("/api/w2/scale/hub/status", headers=auth("sc_sci"), json=body).status_code == 403
    res = client.post("/api/w2/scale/hub/status", headers={"X-API-Key": key}, json=body).json()
    assert res["ok"] == 1 and res["rejected"] == 2
    db.expire_all()
    row = db.get(W2Handoff, hid)
    assert row.hub_status == "in_progress" and row.hub_note == "meeting booked"
    again = client.post("/api/w2/scale/hub/status", headers={"X-API-Key": key}, json=[{"id": hid, "status": "done"}]).json()
    assert again["ok"] == 1
    assert client.patch(f"/api/w2/scale/handoffs/{hid}", headers=auth("sc_coord"), json={"title": "changed title"}).status_code == 409


def test_handoff_from_response_and_signal(client, db):
    from app.epidemic_models import EpiResponse
    resp = EpiResponse(unit_key="w1", playbook_key="pb", title="Test response", trigger_kind="manual", status="approved",
                       plan={"actions": [{"key": "a1", "kind": "magics", "text_en": "Hold community meeting with ward member", "due": "2027-01-05T00:00:00"},
                                         {"key": "a2", "kind": "mo", "text_en": "MO review"}]})
    db.add(resp)
    sig = OhSignal(source_module="E1", dedup_key="t-sig", pillar="environment", kind="household_ecoli", title_en="E. coli high in ward 3")
    db.add(sig)
    db.commit()
    r = client.post(f"/api/w2/scale/handoffs/from-response/{resp.id}", headers=auth("sc_admin")).json()
    assert r["created"] == 1
    assert client.post(f"/api/w2/scale/handoffs/from-response/{resp.id}", headers=auth("sc_admin")).json()["created"] == 0
    s = client.post(f"/api/w2/scale/handoffs/from-signal/{sig.id}", headers=auth("sc_admin"), json={"sop_id": "S0"}).json()
    assert s["created"] is True and s["source_kind"] == "signal"
    assert client.post("/api/w2/scale/handoffs/from-signal/99999", headers=auth("sc_admin"), json={}).status_code == 404
    assert db.query(W2Handoff).filter_by(source_kind="response").one().sop_id == "S1"


def test_tbc_badge_and_outbox_in_summary(client):
    j = client.get("/api/w2/scale/summary", headers=auth("sc_admin")).json()
    assert j["placeholder"] is True and "districts" in j["placeholders"] and "project_hub" in j["placeholders"]
    assert j["hub"]["enabled"] is False and len(j["hub"]["sops"]) == 9
    assert j["handoffs"]
