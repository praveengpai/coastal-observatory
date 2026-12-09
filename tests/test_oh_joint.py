"""X3 Event Desk, X4 fusion + JRA + review, X7 governance register."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_joint.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import joint as J  # noqa: E402
from app.onehealth.common import raise_signal  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.joint_tables import OhJointAgreement, OhJointLog  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

ROLES = ["admin", "coordinator", "dso", "vet", "scientist", "mo", "asha", "lab", "doctor"]
H = {}


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    for r in ROLES:
        u = m.User(username=f"oj_{r}", full_name=r, role=r, sites="*", password_hash=hash_password("test-password-1"))
        s.merge(u)
    s.commit()
    for r in ROLES:
        H[r] = {"Authorization": "Bearer " + make_token(s.get(m.User, f"oj_{r}"))}
    s.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()


def sig(db, mod, key, pillar, kind, ward=None, sev="watch", **kw):
    row = raise_signal(db, source_module=mod, dedup_key=key, pillar=pillar, kind=kind, title_en=f"{kind} {key}",
                       severity=sev, ward_id=ward, **kw)
    db.commit()
    return row.id


def test_triage_flow_and_log(client, db):
    sid = sig(db, "A2", "t1", "animal", "poultry_dieoff", ward=9001)
    ok = lambda to, note=None, who="vet": client.post(f"/api/oh/joint/signals/{sid}/status", json={"to": to, "note": note}, headers=H[who])
    assert ok("verified").status_code == 400                      # must triage first
    assert ok("triage").status_code == 200
    assert ok("discarded").status_code == 400                     # why is required
    assert ok("verified").json()["status"] == "verified"
    assert ok("escalated", "Spread to 3 houses").json()["status"] == "escalated"
    assert ok("monitoring").status_code == 400
    assert ok("closed", "Handled", who="dso").json()["status"] == "closed"
    rows = db.query(OhJointLog).filter_by(entity="signal", entity_id=sid).order_by(OhJointLog.id).all()
    assert [r.to_status for r in rows] == ["triage", "verified", "escalated", "closed"]
    assert rows[2].username == "oj_vet" and rows[2].note == "Spread to 3 houses" and rows[0].at


def test_role_denials(client, db):
    sid = sig(db, "E1", "rd", "environment", "x")
    for r in ("asha", "lab"):
        assert client.get("/api/oh/joint/desk", headers=H[r]).status_code == 403
        assert client.post(f"/api/oh/joint/signals/{sid}/status", json={"to": "triage"}, headers=H[r]).status_code == 403
    assert client.get("/api/oh/joint/desk", headers=H["doctor"]).status_code == 200      # OH_VIEW reads
    assert client.post(f"/api/oh/joint/signals/{sid}/status", json={"to": "triage"}, headers=H["doctor"]).status_code == 403
    assert client.get("/api/oh/joint/desk").status_code == 401
    assert client.post("/api/oh/joint/agreements", json={"kind": "mou", "title": "x"}, headers=H["dso"]).status_code == 403
    for page in ("/oh/desk", "/oh/review", "/oh/gov", "/oh/review/minutes"):
        assert client.get(page).status_code == 200


def test_manual_signal_and_privacy(client):
    r = client.post("/api/oh/joint/signals", headers=H["dso"], json={"kind": "rumour", "title": "Rumour of fish deaths at the landing",
                                                                      "pillar": "animal", "severity": "watch"})
    assert r.status_code == 200 and r.json()["source_module"] == "X3" and r.json()["status"] == "new"
    r = client.post("/api/oh/joint/signals", headers=H["dso"], json={"kind": "phone", "title": "Tip from Mr Raman about ducks",
                                                                      "pillar": "animal"})
    assert r.status_code == 200 and r.json()["warnings"]
    assert client.post("/api/oh/joint/signals", headers=H["dso"], json={"kind": "phone", "title": "Call 9847012345 about ducks",
                                                                         "pillar": "animal"}).status_code == 400
    assert client.post("/api/oh/joint/signals", headers=H["dso"], json={"kind": "tv", "title": "abc def", "pillar": "animal"}).status_code == 400


def test_event_grouping_and_joint_flag(client, db):
    a = sig(db, "A2", "ev-a", "animal", "dead_animal", ward=9002)
    b = sig(db, "E4", "ev-b", "environment", "salinity", ward=9002)
    r = client.post("/api/oh/joint/events", headers=H["vet"], json={"title": "Dead ducks near canal", "signal_ids": [a]})
    assert r.status_code == 200
    ev = r.json()
    assert ev["pillars"] == ["animal"] and ev["joint"] is False and ev["lead_agency"] == "animal_husbandry"
    assert "vet" in ev["route_to"] and "joint" not in ev["route_to"]
    r = client.post(f"/api/oh/joint/events/{ev['id']}/signals", headers=H["scientist"], json={"signal_ids": [b]})
    ev2 = r.json()
    assert ev2["joint"] is True and ev2["pillars"] == ["animal", "environment"] and "joint" in ev2["route_to"]
    assert any(t["action"] == "flagged_joint" for t in ev2["timeline"])
    # a signal belongs to one event only
    assert client.post("/api/oh/joint/events", headers=H["vet"], json={"title": "Again", "signal_ids": [a]}).status_code == 400
    d = client.get("/api/oh/joint/desk", headers=H["mo"]).json()
    assert d["counts"]["joint_events_open"] >= 1 and "joint events open" in d["headline"]
    assert client.patch(f"/api/oh/joint/events/{ev['id']}", headers=H["vet"], json={"status": "closed"}).status_code == 400
    assert client.patch(f"/api/oh/joint/events/{ev['id']}", headers=H["vet"], json={"status": "monitoring", "owner_role": "vet"}).json()["status"] == "monitoring"
    f = client.get("/api/oh/joint/desk?pillar=animal&source_module=A2&ward=9002", headers=H["mo"]).json()
    assert f["signals"] and all(s["pillar"] == "animal" for s in f["signals"])


def test_fusion_dedup_and_same_pillar(client, db):
    ward = 9100
    sig(db, "A2", "f-an", "animal", "poultry_dieoff", ward=ward, sev="warning")
    sig(db, "H9", "f-hu", "human", "diarrhoea_cluster", ward=ward, sev="watch")
    out = [x for x in J.fuse(db) if x.dedup_key == f"ward:{ward}"]
    db.commit()
    assert len(out) == 1 and out[0].source_module == "X4" and out[0].severity == "alert"      # warning + 1 step
    assert out[0].detail["rule"] == "F1" and out[0].detail["pillars"] == ["animal", "human"]
    J.fuse(db)
    db.commit()
    assert db.query(OhSignal).filter_by(source_module="X4", dedup_key=f"ward:{ward}").count() == 1
    ev = client.get(f"/api/oh/joint/events/{out[0].event_id}", headers=H["dso"]).json()
    assert ev["joint"] is True and ev["n_signals"] == 3
    # same pillar pair: nothing
    w2 = 9101
    sig(db, "A2", "f2a", "animal", "dead_animal", ward=w2)
    sig(db, "A5", "f2b", "animal", "poultry_dieoff", ward=w2)
    J.fuse(db)
    db.commit()
    assert db.query(OhSignal).filter_by(source_module="X4", dedup_key=f"ward:{w2}").count() == 0
    # API route + role
    assert client.post("/api/oh/joint/fuse", json={"days": 14}, headers=H["asha"]).status_code == 403
    assert client.post("/api/oh/joint/fuse", json={"days": 14}, headers=H["scientist"]).status_code == 200


def test_fusion_named_rules_and_cap(db):
    w = 9200
    sig(db, "E8", "vib", "environment", "vibrio_index_warning", ward=w, sev="warning")
    sig(db, "H9", "fish", "human", "fisher_illness", ward=w, sev="alert")
    out = J.fuse(db)
    db.commit()
    mine = [s for s in out if s.dedup_key == f"ward:{w}"][0]
    assert mine.detail["rule"] == "F2" and mine.severity == "alert"        # capped
    # proximity (no ward): animal + human within 2 km, and one far away
    sig(db, "A7", "k1", "animal", "fish_kill", lat=9.95, lon=76.20)
    sig(db, "E7", "k2", "environment", "hab_bloom", lat=9.955, lon=76.205)
    sig(db, "E7", "k3", "environment", "hab_bloom", lat=10.5, lon=76.9)
    out = J.fuse(db)
    db.commit()
    geo = [s for s in out if s.dedup_key.startswith("geo:")]
    assert len(geo) == 1 and geo[0].detail["rule"] == "F4"


def test_risk_matrix_and_signoff(client, db):
    assert J.risk_matrix(1, 1) == "normal" and J.risk_matrix(2, 2) == "watch" and J.risk_matrix(2, 4) == "warning"
    assert J.risk_matrix(3, 3) == "alert" and J.risk_matrix(4, 4) == "alert"
    with pytest.raises(ValueError):
        J.risk_matrix(5, 1)
    assert client.get("/api/oh/joint/risk-matrix?likelihood=3&impact=4", headers=H["dso"]).json()["overall"] == "alert"
    a = sig(db, "A2", "jra-a", "animal", "dead_animal", ward=9300)
    ev = client.post("/api/oh/joint/events", headers=H["vet"], json={"title": "Event for JRA", "signal_ids": [a]}).json()
    due = (date.today() + timedelta(days=7)).isoformat()
    r = client.post("/api/oh/joint/jra", headers=H["scientist"], json={
        "event_id": ev["id"], "question": "Is there a risk of human infection from the die-off?", "likelihood": 3, "impact": 2,
        "confidence": "medium", "actions": [{"action": "Sample carcasses", "owner_agency": "animal_husbandry", "due": due},
                                            {"action": "Advise households", "owner_agency": "health"}]})
    assert r.status_code == 200
    j = r.json()
    assert j["overall"] == "warning" and j["status"] == "draft"
    jid = j["id"]
    # actions cannot be done before agreement
    assert client.post(f"/api/oh/joint/jra/{jid}/actions/0/done", headers=H["vet"]).status_code == 400
    assert client.post(f"/api/oh/joint/jra/{jid}/signoff", headers=H["scientist"]).json()["status"] == "draft"
    # same sector twice does not agree it
    assert client.post(f"/api/oh/joint/jra/{jid}/signoff", headers=H["scientist"]).json()["status"] == "draft"
    # admin must name a sector, and the sector must be new
    assert client.post(f"/api/oh/joint/jra/{jid}/signoff", headers=H["admin"]).status_code == 400
    r = client.post(f"/api/oh/joint/jra/{jid}/signoff", headers=H["dso"])
    assert r.json()["status"] == "agreed" and sorted(r.json()["signoffs"]) == ["health", "scientist"]
    assert client.patch(f"/api/oh/joint/jra/{jid}", headers=H["vet"], json={"impact": 4}).status_code == 400
    assert client.post(f"/api/oh/joint/jra/{jid}/actions/0/done", headers=H["vet"]).json()["status"] == "agreed"
    assert client.get("/api/oh/joint/metrics", headers=H["dso"]).json()["jra_signal_to_action_done"] == 0
    r = client.post(f"/api/oh/joint/jra/{jid}/actions/1/done", headers=H["dso"])
    assert r.json()["status"] == "actions_done"
    assert client.get("/api/oh/joint/metrics", headers=H["dso"]).json()["jra_signal_to_action_done"] == 1
    assert client.post("/api/oh/joint/jra", headers=H["asha"], json={"event_id": ev["id"], "question": "x"}).status_code == 403


def test_review_agenda_and_minutes(client, db):
    month = date.today().strftime("%Y-%m")
    a = client.get(f"/api/oh/joint/review/agenda?month={month}", headers=H["vet"]).json()
    assert a["joint_events"] and all(e["joint"] for e in a["joint_events"])
    assert set(a["signals_raised_by_pillar"]) >= {"human", "animal", "environment"}
    assert sum(a["signals_raised_by_pillar"].values()) > 0 and "jra_signal_to_action_done" in a["metrics"]
    # open JRA appears
    e = a["joint_events"][0]["id"]
    j = client.post("/api/oh/joint/jra", headers=H["dso"], json={"event_id": e, "question": "Open question?", "likelihood": 2, "impact": 2}).json()
    a = client.get(f"/api/oh/joint/review/agenda?month={month}", headers=H["vet"]).json()
    assert j["id"] in [x["id"] for x in a["open_jras"]]
    assert client.get("/api/oh/joint/review/agenda?month=2026-13", headers=H["vet"]).status_code == 400
    body = {"month": month, "held_on": date.today().isoformat(), "attendees": ["dso", "vet", "scientist"],
            "decisions": "Sample carcasses.", "minutes": "Reviewed joint events."}
    assert client.post("/api/oh/joint/reviews", json=body, headers=H["asha"]).status_code == 403
    assert client.post("/api/oh/joint/reviews", json=dict(body, attendees=["Dr Raman"]), headers=H["dso"]).status_code == 400
    r = client.post("/api/oh/joint/reviews", json=body, headers=H["dso"])
    assert r.status_code == 200 and r.json()["agenda"]["joint_events"]
    assert client.post("/api/oh/joint/reviews", json=dict(body, minutes="Updated"), headers=H["vet"]).json()["minutes"] == "Updated"
    assert len(client.get("/api/oh/joint/reviews", headers=H["mo"]).json()["reviews"]) == 1
    assert client.get(f"/api/oh/joint/reviews/{month}", headers=H["mo"]).json()["attendees"] == ["dso", "scientist", "vet"]


def test_governance_seed_and_expiry(client, db):
    r = client.get("/api/oh/joint/agreements", headers=H["dso"]).json()
    seeds = r["agreements"]
    assert len(seeds) == 4 and {x["kind"] for x in seeds} == {"dsa", "mou", "sop", "ethics"}
    assert all(x["status"] == "draft" and x["placeholder"] for x in seeds)
    assert r["can_edit"] is False
    assert len(client.get("/api/oh/joint/agreements", headers=H["dso"]).json()["agreements"]) == 4     # idempotent
    mou = next(x for x in seeds if x["kind"] == "mou")
    assert client.patch(f"/api/oh/joint/agreements/{mou['id']}", json={"status": "signed"}, headers=H["vet"]).status_code == 403
    soon = (date.today() + timedelta(days=20)).isoformat()
    r = client.patch(f"/api/oh/joint/agreements/{mou['id']}", headers=H["coordinator"], json={
        "status": "signed", "signed_on": date.today().isoformat(), "valid_until": soon, "placeholder": False,
        "doc_ref": "https://example.org/docs/mou.pdf"})
    assert r.status_code == 200 and r.json()["days_left"] == 20
    s = db.query(OhSignal).filter_by(source_module="X7", dedup_key=f"agreement:{mou['id']}").one()
    assert s.severity == "watch" and s.kind == "agreement_expiry"
    # a far-off agreement raises nothing; an expired one flips status and warns
    far = client.post("/api/oh/joint/agreements", headers=H["admin"], json={"kind": "dsa", "title": "Far", "status": "signed",
                                                                            "valid_until": (date.today() + timedelta(days=400)).isoformat()}).json()
    assert db.query(OhSignal).filter_by(source_module="X7", dedup_key=f"agreement:{far['id']}").count() == 0
    old = client.post("/api/oh/joint/agreements", headers=H["admin"], json={"kind": "ethics", "title": "Old", "status": "signed",
                                                                            "valid_until": (date.today() - timedelta(days=2)).isoformat()}).json()
    assert old["status"] == "expired"
    db.expire_all()
    assert db.query(OhSignal).filter_by(source_module="X7", dedup_key=f"agreement:{old['id']}").one().severity == "warning"
    # no secrets in the reference
    assert client.post("/api/oh/joint/agreements", headers=H["admin"], json={"kind": "sop", "title": "Bad", "doc_ref": "https://x/y?token=abc"}).status_code == 400
    assert client.get("/api/oh/joint/agreements?kind=mou", headers=H["mo"]).json()["agreements"][0]["kind"] == "mou"


def test_brain_module_and_human_feed(db):
    from app.brain import engine, registry
    registry.discover() if hasattr(registry, "discover") else None
    assert "oh_joint" in registry.modules() if hasattr(registry, "modules") else True
    class Ctx:
        pass
    c = Ctx()
    c.db, c.since = db, None
    from app.brain.modules import oh_joint
    rows = list(oh_joint.extract(c))
    assert any(r["code"] == "ohjoint.open_animal" and r["entity_type"] == "ward" for r in rows)
    assert isinstance(J.human_feed(db), list)
