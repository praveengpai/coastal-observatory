"""Epidemic engine, Phase 1: ranking rules, suppression, alert -> plan, approvals, hand-over, QR follow-ups,
situation reports, before/after, Project Hub stub, tabletop."""
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_epidemic.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import epidemic_draft as drafting  # noqa: E402
from app import epidemic_response as resp  # noqa: E402
from app import epidemic_rules as rules  # noqa: E402
from app import idsp  # noqa: E402
from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.epidemic_models import EpiLog, EpiPlaybook, EpiResponse, EpiRisk, EpiRun, EpiSitrep, EpiTask  # noqa: E402
from app.main import app  # noqa: E402
from app.security import Principal, hash_password, make_token  # noqa: E402

TODAY = date.today()
A, B = "EPA", "EPB"                         # test sites (legacy households, no wards)
LAT, LON = 9.97, 76.27
USERS = [("ep_mo", "mo", "*"), ("ep_dso", "dso", "*"), ("ep_asha", "asha", A), ("ep_asha_b", "asha", B),
         ("ep_jphn", "jphn", f"{A} {B}"), ("ep_ward", "ward", A), ("ep_sci", "scientist", "*"),
         ("ep_coord", "coordinator", "*")]
NAME = "Kunjamma Varghese"
HEAD = "Thankappan Pillai"
P = {u: Principal(u, r, s) for u, r, s in USERS}


def hh(site, n):
    return f"{site}-{n:03d}"


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for code, lat in ((A, LAT), (B, LAT + 0.2)):
        s.merge(m.Site(code=code, label=f"Epidemic test {code}", site_type="village", lat=lat, lon=LON, active=True))
    for u, role, sites in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites=sites, password_hash=hash_password("test-password-1")))
    s.flush()
    # EPA: 12 households in a tight cluster; 1-4 have verified diarrhoea this week
    for i in range(1, 13):
        s.merge(m.Household(hh_id=hh(A, i), site_code=A, code_scheme="legacy", status="active",
                            lat=LAT + 0.0003 * (i % 4), lon=LON + 0.0003 * (i // 4)))
    s.merge(m.Household(hh_id=hh(A, 50), site_code=A, code_scheme="legacy", status="active",
                        lat=LAT + 0.05, lon=LON + 0.05))                  # far away: not a neighbour
    for i in range(1, 4):
        s.merge(m.Household(hh_id=hh(B, i), site_code=B, code_scheme="legacy", status="active"))
    s.flush()
    ages = {5: 76, 6: 3, 7: 35}                                  # neighbours: one over 70, one under 5, one adult
    for n, age in ages.items():
        pid = f"OBS-P-77{n:04d}"
        s.merge(m.Person(person_id=pid, hh_id=hh(A, n), site_code=A, age=age, sex="f", resident=True))
    s.merge(m.Person(person_id="OBS-P-770001", hh_id=hh(A, 1), site_code=A, age=40, sex="f", resident=True))
    s.merge(m.PersonPII(person_id="OBS-P-770001", name=NAME, phone="9847000001"))
    s.merge(m.HouseholdPII(hh_id=hh(A, 1), head_name=HEAD, phone="9847000002"))
    s.flush()
    for i in range(1, 5):
        idsp.add_record(s, "idsp", f"idsp:ep-{i}", site=A, hh_id=hh(A, i), person_id="OBS-P-770001" if i == 1 else None,
                        age=30 + i, sex="m", syndrome="lws", onset=TODAY - timedelta(days=3),
                        reported_on=TODAY - timedelta(days=2), role="asha", water_source="shared_well", work_days=2)
    # unsafe water at EPA: 2 of 3 sources
    for k, (n, pos) in enumerate(((1, True), (2, True), (9, False))):
        sid = f"WS-77000{k}"
        s.merge(m.WaterSample(sample_id=sid, site_code=A, hh_id=hh(A, n), source="own_well",
                              collected_on=TODAY - timedelta(days=4), lat=LAT, lon=LON))
        s.merge(m.LabResult(sample_id=sid, method="aquadip", positive=pos, tested_on=TODAY - timedelta(days=3)))
    s.commit()
    yield s
    # leave the shared test database as we found it (other modules count sites and households)
    s.rollback()
    for model in (EpiTask, EpiSitrep, EpiResponse, EpiRisk, EpiRun, EpiLog, EpiPlaybook):
        s.query(model).delete()
    case_ids = [c.id for c in s.query(m.IdspCase).filter(m.IdspCase.site_code.in_((A, B)))]
    s.query(m.IdspOrigin).filter(m.IdspOrigin.case_id.in_(case_ids or [0])).delete(synchronize_session=False)
    s.query(m.IdspOrigin).filter(m.IdspOrigin.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.IdspAlert).filter(m.IdspAlert.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.IdspCase).filter(m.IdspCase.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.Report).filter(m.Report.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.LabResult).filter(m.LabResult.sample_id.like("WS-770%")).delete(synchronize_session=False)
    s.query(m.WaterSample).filter(m.WaterSample.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.PersonPII).filter(m.PersonPII.person_id.like("OBS-P-77%")).delete(synchronize_session=False)
    s.query(m.Person).filter(m.Person.person_id.like("OBS-P-77%")).delete(synchronize_session=False)
    s.query(m.HouseholdPII).filter(m.HouseholdPII.hh_id.like("EP%")).delete(synchronize_session=False)
    s.query(m.Household).filter(m.Household.site_code.in_((A, B))).delete(synchronize_session=False)
    s.query(m.Setting).filter(m.Setting.key.like("epi.%")).delete(synchronize_session=False)
    s.query(m.User).filter(m.User.username.like("ep_%")).delete(synchronize_session=False)
    s.query(m.Site).filter(m.Site.code.in_((A, B))).delete(synchronize_session=False)
    s.commit()
    s.close()


@pytest.fixture(scope="module")
def client(db):
    with TestClient(app) as c:
        yield c


def auth(db, user):
    return {"Authorization": f"Bearer {make_token(db.get(m.User, user))}"}


def approve_all_playbooks(db):
    resp.load_playbooks(db)
    for pb in db.query(EpiPlaybook).all():
        if not pb.mo_at:
            resp.approve_playbook(db, pb, P["ep_mo"])
        if not pb.dso_at:
            resp.approve_playbook(db, pb, P["ep_dso"])


# ------------------------------------------------------------------ 1. ranking rules and reasons

W = dict(rules.W_DEFAULT)
DRY = {"days": 14, "rain_mm": 0, "heavy_days": 0, "high_tide_days": 0, "max_day_mm": 0}
WET = {"days": 14, "rain_mm": 180, "heavy_days": 2, "high_tide_days": 0, "max_day_mm": 90}


def test_score_rules_and_reasons():
    score, level, factors, _ = rules.score_unit("add", 0, [0, 0, 0], 0, None, DRY, 12, W)
    assert (score, level, factors) == (0, "low", [])
    water = {"sources": {"a": {"unsafe": True}, "b": {"unsafe": True}, "c": {"unsafe": False}}}
    score, level, factors, counts = rules.score_unit("add", 4, [0, 1, 0, 0], 0, water, WET, 6, W)
    assert level == "high" and score >= W["high_at"]
    codes = [f["code"] for f in factors]
    assert codes[0] == "cases" and "baseline" in codes and "water" in codes
    assert factors[0]["text"] == "4 verified cases in the past 4 weeks"
    assert any("usual level" in f["text"] for f in factors)
    assert counts["sources_unsafe"] == 2
    # leptospirosis ignores water, weighs rain double; a single case in season is watch, not high
    _, lvl, fs, _ = rules.score_unit("lepto", 1, [], 0, water, WET, 7, W)
    assert "water" not in [f["code"] for f in fs] and next(f for f in fs if f["code"] == "rain")["points"] == 3.0
    assert lvl == "watch"
    # too little history: 3 cases count as a rise
    _, _, fs, _ = rules.score_unit("add", 3, [1], 0, None, DRY, 1, W)
    assert "baseline" in [f["code"] for f in fs]


def test_ranking_run_and_case_disease_mapping(db):
    out = rules.run_ranking(db, TODAY, by="ep_coord", trigger="manual")
    ws = idsp.week_start(TODAY)
    a = db.query(EpiRisk).filter_by(week_start=ws, unit_key=f"S:{A}", disease="add").one()
    b = db.query(EpiRisk).filter_by(week_start=ws, unit_key=f"S:{B}", disease="add").one()
    assert a.level == "high" and "4 verified cases" in a.factors[0]["text"]
    assert b.level == "low"
    assert len(a.counts["case_ids"]) == 4
    assert out["levels"]["high"] >= 1
    # re-running the week replaces rows, does not duplicate them
    rules.run_ranking(db, TODAY)
    assert db.query(EpiRisk).filter_by(week_start=ws, unit_key=f"S:{A}", disease="add").count() == 1
    c = m.IdspCase(syndrome="jaundice", p_diagnosis="hev", suspect="hepatitis")
    assert rules.case_diseases(c) == {"hepatitis"}
    assert rules.case_diseases(m.IdspCase(syndrome="lws", suspect="cholera")) == {"add", "cholera"}


def test_weights_dso_only_and_logged(db, client):
    body = {"values": {"season": 0.75}}
    assert client.put("/api/epidemic/settings/weights", json=body, headers=auth(db, "ep_mo")).status_code == 403
    r = client.put("/api/epidemic/settings/weights", json=body, headers=auth(db, "ep_dso"))
    assert r.status_code == 200 and r.json()["changed"] == {"season": {"from": 0.5, "to": 0.75}}
    assert rules.weights(db)["season"] == 0.75
    log = db.query(EpiLog).filter_by(entity="setting", action="weights_changed").order_by(EpiLog.id.desc()).first()
    assert log.username == "ep_dso" and log.detail["season"]["to"] == 0.75
    bad = client.put("/api/epidemic/settings/weights", json={"values": {"watch_at": 9}}, headers=auth(db, "ep_dso"))
    assert bad.status_code == 400
    rules.set_weights(db, {"season": 0.5}, "ep_dso", "dso")
    # run now: coordinator yes, asha no
    assert client.post("/api/epidemic/risk/run", headers=auth(db, "ep_asha")).status_code == 403
    assert client.post("/api/epidemic/risk/run", headers=auth(db, "ep_coord")).status_code == 200
    # priority disease list: DSO approves
    r = client.put("/api/epidemic/settings/diseases", json={"codes": ["add", "cholera", "hepatitis", "typhoid", "lepto",
                                                                      "dengue"]}, headers=auth(db, "ep_dso"))
    assert r.status_code == 200 and r.json()["approved"].startswith("ep_dso")


# ------------------------------------------------------------------ suppression

def test_suppression_by_role(db, client):
    ws = idsp.week_start(TODAY)
    row = db.query(EpiRisk).filter_by(week_start=ws, unit_key=f"S:{A}", disease="add").one()
    exact = rules.risk_view(db, row, "mo")
    assert exact["counts"]["cases_4w"] == 4 and exact["reasons"][0].startswith("4 verified")
    sup = rules.risk_view(db, row, "dso")
    assert sup["counts"]["cases_4w"] == "<5" and not any(ch.isdigit() for ch in sup["reasons"][0])
    assert "case_ids" not in sup["counts"]
    ward = rules.risk_view(db, row, "ward")
    assert "reasons" not in ward and "counts" not in ward and "score" not in ward
    assert ward["advice_en"] and ward["advice_ml"] and ward["level"] == "high"
    # through the API
    rows = client.get("/api/epidemic/risk", headers=auth(db, "ep_ward")).json()["rows"]
    assert rows and all("counts" not in r and "reasons" not in r for r in rows)
    assert {r["unit"] for r in rows} == {f"S:{A}"}                       # own ward only
    sci = client.get("/api/epidemic/risk?level=high", headers=auth(db, "ep_sci")).json()["rows"]
    mine = next(r for r in sci if r["unit"] == f"S:{A}" and r["disease"] == "add")
    assert mine["counts"]["cases_4w"] == "<5"
    assert client.get("/api/epidemic/risk", headers=auth(db, "ep_dso")).status_code == 200


# ------------------------------------------------------------------ 2. alert -> drafted plan

def _alert(db, kind, cases, send_to, title):
    a = m.IdspAlert(rule_key=f"ep-test:{kind}:{datetime.utcnow().timestamp()}", site_code=A, kind=kind,
                    severity="high", title=title, reason="test", send_to=send_to, response="test",
                    case_ids=" ".join(str(c.id) for c in cases), links={}, status="open",
                    opened_at=datetime.utcnow() - timedelta(hours=3))
    db.add(a)
    db.commit()
    return a


def test_alert_creates_draft_plan_with_prioritised_households(db):
    # 'run now' in an earlier test already opened a risk-based response for this HIGH ward: start clean
    assert db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}", EpiResponse.trigger_kind == "risk").count() == 1
    db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").delete()
    db.query(EpiLog).filter(EpiLog.entity == "response").delete()
    db.commit()
    cases = db.query(m.IdspCase).filter(m.IdspCase.site_code == A).order_by(m.IdspCase.id).all()
    a = _alert(db, "add_cluster", cases[:3], "JPHN, MO", f"Cluster of acute diarrhoeal disease at {hh(A, 1)}")
    resp.load_playbooks(db)
    out = resp.ingest_alerts(db)
    r = db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").one()
    assert r.id in out["created"] and str(a.id) in r.alert_ids.split()
    assert r.status == "drafted" and not r.dso_level and r.playbook_key == "diarrhoea"
    plan = r.plan
    assert plan["label"] == drafting.DRAFT_LABEL
    order = [h["hh_id"] for h in plan["households"]]
    assert set(order[:4]) == {hh(A, i) for i in range(1, 5)}           # recent-case households first
    assert order.index(hh(A, 5)) < order.index(hh(A, 7))               # over-70 neighbour before plain neighbour
    assert order.index(hh(A, 6)) < order.index(hh(A, 7))               # under-5 too
    h5 = next(h for h in plan["households"] if h["hh_id"] == hh(A, 5))
    assert "member over 70" in h5["vulnerable"] and any("500 m" in x for x in h5["reasons"])
    assert hh(A, 50) not in order                                      # outside the radius
    assert any("shared well" in s["label"] for s in plan["sources"])
    assert any(s["reason"].startswith("latest result unsafe") for s in plan["sources"])
    ors = next(s for s in plan["stock"] if s["item"] == "ORS sachets")
    assert ors["quantity"] == 2 * len(order) + 6 * len(plan["case_ids"])
    clinical = [x for x in plan["actions"] if x["clinical"]]
    assert clinical and all("MO to decide per state protocol" in x["text_en"] for x in clinical)
    assert hh(A, 1) not in plan["summary"] and HEAD not in str(plan)
    assert db.query(EpiLog).filter_by(entity="response", entity_id=r.id, action="drafted").count() == 1
    # a second alert in the same ward + playbook links to the open response (DSO-level now)
    b = _alert(db, "immediate", cases[3:4], "MO, DSO", f"Suspected cholera at {hh(A, 4)}")
    out = resp.ingest_alerts(db)
    db.refresh(r)
    assert r.id in out["linked"] and r.dso_level and str(b.id) in r.alert_ids.split()
    assert db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").count() == 1
    assert resp.ingest_alerts(db) == {"created": [], "linked": []}       # idempotent


def test_drafting_interface_is_isolated():
    with pytest.raises(drafting.UnsafeContext):
        drafting.draft_text({"template": "advisory", "text_en": "x", "hh_ids": ["EPA-001"]})
    with pytest.raises(drafting.UnsafeContext):
        drafting.draft_text({"template": "advisory", "text_en": "call 9847012345"})
    with pytest.raises(drafting.UnsafeContext):
        drafting.check_context({"note": "visit KL-07-045-012-0234-4"})
    seen = []
    drafting.set_drafter(lambda ctx: seen.append(ctx) or "model text")
    try:
        assert drafting.draft_text({"template": "advisory", "text_en": "Boil water", "cases": 3}) == "model text"
        assert seen == [{"template": "advisory", "text_en": "Boil water", "cases": 3}]
    finally:
        drafting.set_drafter(None)
    assert drafting.draft_text({"template": "advisory", "text_en": "Boil water"}) == "Boil water"


# ------------------------------------------------------------------ 3. approvals

def test_approvals_and_dso_only_declaration(db, client, monkeypatch):
    r = db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").one()
    # playbook gate
    if not resp.playbook_approved(db.get(EpiPlaybook, r.playbook_id)):
        assert client.post(f"/api/epidemic/responses/{r.id}/approve", headers=auth(db, "ep_mo")).status_code == 400
    # playbook approval page: MO and DSO only, recorded
    pbs = client.get("/api/epidemic/playbooks", headers=auth(db, "ep_mo")).json()
    assert {p["key"] for p in pbs} >= {"diarrhoea", "jaundice", "leptospirosis"}
    assert all("DRAFT — must be approved by MO and DSO before use" == p["body"]["banner"] for p in pbs)
    pb_id = next(p["id"] for p in pbs if p["key"] == "diarrhoea")
    assert client.post(f"/api/epidemic/playbooks/{pb_id}/approve", headers=auth(db, "ep_coord")).status_code == 403
    approve_all_playbooks(db)
    view = client.get("/api/epidemic/playbooks", headers=auth(db, "ep_dso")).json()
    assert all(p["approved"] and p["mo_by"] == "ep_mo" and p["dso_by"] == "ep_dso" for p in view)
    # edits: MO only, logged with a diff
    plan = client.get(f"/api/epidemic/responses/{r.id}", headers=auth(db, "ep_mo")).json()
    assert plan["label"] == drafting.DRAFT_LABEL and plan["households"][0].get("head_name") is not None
    dso_view = client.get(f"/api/epidemic/responses/{r.id}", headers=auth(db, "ep_dso")).json()
    assert "head_name" not in dso_view["households"][0]
    keep = [a for a in plan["actions"] if a["key"] != "review_7d"]
    assert client.put(f"/api/epidemic/responses/{r.id}/plan", json={"actions": keep},
                      headers=auth(db, "ep_dso")).status_code == 403
    e = client.put(f"/api/epidemic/responses/{r.id}/plan", json={"actions": keep}, headers=auth(db, "ep_mo"))
    assert e.status_code == 200 and e.json()["diff"]["actions"]["removed"] == ["review_7d"]
    tampered = [dict(a, text_en="Give doxycycline to everyone") if a["clinical"] else a for a in keep]
    assert client.put(f"/api/epidemic/responses/{r.id}/plan", json={"actions": tampered},
                      headers=auth(db, "ep_mo")).status_code == 400
    # order: DSO cannot approve before the MO
    assert client.post(f"/api/epidemic/responses/{r.id}/approve", headers=auth(db, "ep_dso")).status_code == 400
    sent = []
    monkeypatch.setenv("OBS_PROJECT_HUB_WEBHOOK", "https://hub.example.test/hook")
    monkeypatch.setattr(resp, "_post", lambda url, payload, secret: sent.append((url, payload)) or {"status": 200, "ok": True})
    a1 = client.post(f"/api/epidemic/responses/{r.id}/approve", headers=auth(db, "ep_mo")).json()
    assert a1 == {"status": "mo_approved", "needs": ["dso"]}                # DSO-level alert: DSO must approve too
    assert db.query(EpiTask).filter_by(response_id=r.id).count() == 0
    a2 = client.post(f"/api/epidemic/responses/{r.id}/approve", headers=auth(db, "ep_dso")).json()
    assert a2["status"] == "approved"
    db.refresh(r)
    assert r.plan["label"] == "Approved by MO ep_mo and DSO ep_dso"
    actions = [x.action for x in db.query(EpiLog).filter_by(entity="response", entity_id=r.id).order_by(EpiLog.id)]
    assert actions[:1] == ["drafted"] and "edited" in actions and actions[-3:] == ["approved_mo", "approved_dso",
                                                                                     "handed_over"]
    # Project Hub webhook (mocked): MAGICS items, no household codes
    assert len(sent) == 1 and sent[0][0] == "https://hub.example.test/hook"
    payload = sent[0][1]
    assert payload["schema"] == "magics-project-hub/checklist@1" and payload["items"]
    assert "EPA-0" not in str(payload) and r.hub_export["webhook"]["ok"]
    hub = client.get(f"/api/epidemic/responses/{r.id}/project-hub.json", headers=auth(db, "ep_coord"))
    assert hub.status_code == 200 and hub.json()["items"]
    # approved plans cannot be edited
    assert client.put(f"/api/epidemic/responses/{r.id}/plan", json={"notes": "x"},
                      headers=auth(db, "ep_mo")).status_code == 400
    # only the DSO declares an outbreak
    assert client.post(f"/api/epidemic/responses/{r.id}/declare", json={}, headers=auth(db, "ep_mo")).status_code == 403
    assert client.post(f"/api/epidemic/responses/{r.id}/declare", json={"note": "tabletop"},
                       headers=auth(db, "ep_dso")).status_code == 200
    db.refresh(r)
    assert r.outbreak_declared and r.declared_by == "ep_dso"


def test_unapproved_playbook_blocks_plan_approval(db):
    pb = EpiPlaybook(key="testpb", version=1, title="Test", body={"diseases": ["add"]}, digest="x")
    db.add(pb)
    db.flush()
    r = EpiResponse(unit_key=f"S:{B}", site_code=B, playbook_key="testpb", playbook_id=pb.id, disease="add",
                    trigger_kind="manual", title="t", status="drafted", plan={"actions": []})
    db.add(r)
    db.commit()
    with pytest.raises(ValueError, match="DRAFT"):
        resp.approve(db, r, P["ep_mo"])
    db.delete(r)
    db.delete(pb)
    db.commit()


# ------------------------------------------------------------------ 4. hand over, scoped tasks

def test_tasks_scoped_to_area(db, client):
    a_tasks = client.get("/api/epidemic/tasks?kind=visit", headers=auth(db, "ep_asha")).json()
    assert a_tasks and all(t["site"] == A and t["owner_role"] == "asha" for t in a_tasks)
    assert a_tasks[0]["head_name"] in (HEAD, None)
    assert any(t["head_name"] == HEAD for t in a_tasks)               # ASHA sees names
    assert client.get("/api/epidemic/tasks?kind=visit", headers=auth(db, "ep_asha_b")).json() == []
    jphn = client.get("/api/epidemic/tasks", headers=auth(db, "ep_jphn")).json()
    assert {t["owner_role"] for t in jphn} >= {"jphn", "asha"}
    mo_tasks = client.get("/api/epidemic/tasks?kind=action", headers=auth(db, "ep_mo")).json()
    assert any(t["detail"] == "MO to decide per state protocol" for t in mo_tasks)
    assert not any(t["title_en"].startswith("MAGICS") for t in mo_tasks)       # MAGICS tasks go to Project Hub
    t = a_tasks[0]
    assert client.post(f"/api/epidemic/tasks/{t['id']}", json={"status": "done", "notes": "visited"},
                       headers=auth(db, "ep_asha_b")).status_code == 404
    ok = client.post(f"/api/epidemic/tasks/{t['id']}", json={"status": "done", "notes": "visited"},
                     headers=auth(db, "ep_asha"))
    assert ok.status_code == 200 and db.get(EpiTask, t["id"]).done_by == "ep_asha"


def test_asha_ward_table_detected_at_runtime(db, monkeypatch):
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE asha_ward (id INTEGER PRIMARY KEY, username VARCHAR, ward_id INTEGER, active BOOLEAN)"))
        c.execute(text("INSERT INTO asha_ward (username, ward_id, active) VALUES ('ep_asha', 41, 1), ('ep_asha', 42, 0)"))
    other = sessionmaker(bind=eng)()
    assert rules.asha_wards(other, "ep_asha") == {41}
    assert rules.asha_wards(other, "nobody") is None
    assert rules.asha_wards(db, "ep_asha") in (None, set()) or isinstance(rules.asha_wards(db, "ep_asha"), set)
    # with ward assignments, ward-level tasks follow them; legacy site tasks still follow the account's sites
    monkeypatch.setattr(rules, "asha_wards", lambda _db, _u: {41})
    scope = rules.Scope(db, P["ep_asha"])
    assert scope.sees("W41", None, 41) and not scope.sees("W42", None, 42)
    assert scope.sees(f"S:{A}", A, None) and not scope.sees(f"S:{B}", B, None)


# ------------------------------------------------------------------ 5. QR reporting and follow-up

def test_followups_from_verified_case(db, client):
    resp.sync_followups(db)
    c = db.query(m.IdspCase).filter(m.IdspCase.hh_id == hh(A, 2)).one()
    fu = db.query(EpiTask).filter_by(kind="followup", case_id=c.id).order_by(EpiTask.day).all()
    assert [t.day for t in fu] == [3, 7] and fu[0].due == c.first_reported + timedelta(days=3)
    assert fu[0].owner_role == "asha" and fu[0].title_ml
    resp.sync_followups(db)
    assert db.query(EpiTask).filter_by(kind="followup", case_id=c.id).count() == 2      # idempotent
    due = client.get("/api/epidemic/followups/due?days_ahead=10", headers=auth(db, "ep_asha")).json()
    assert any(r["id"] == fu[0].id and r["due_now"] for r in due["rows"])
    assert client.get("/api/epidemic/followups/due", headers=auth(db, "ep_dso")).status_code == 403
    r = client.post(f"/api/epidemic/followups/{fu[0].id}", headers=auth(db, "ep_asha"),
                    json={"outcome": "recovered", "days_ill": 3, "work_days": 2, "school_days": 0, "care": "govt"})
    assert r.status_code == 200 and r.json()["day7_cancelled"] == fu[1].id
    db.refresh(fu[1])
    assert fu[1].status == "cancelled"
    assert client.post(f"/api/epidemic/followups/{fu[0].id}", headers=auth(db, "ep_asha"),
                       json={"outcome": "better"}).status_code == 400
    # by household code (staff scan page): worse -> MO review task
    c3 = db.query(m.IdspCase).filter(m.IdspCase.hh_id == hh(A, 3)).one()
    listed = client.get(f"/api/epidemic/hh/{hh(A, 3)}/tasks", headers=auth(db, "ep_asha")).json()
    assert any(t["kind"] == "followup" and t["case_id"] == c3.id for t in listed["rows"])
    r = client.post(f"/api/epidemic/hh/{hh(A, 3)}/followup", headers=auth(db, "ep_asha"),
                    json={"outcome": "admitted", "days_ill": 4, "work_days": 4, "care": "admitted"})
    assert r.status_code == 200 and "review_task" in r.json()
    review = db.get(EpiTask, r.json()["review_task"])
    assert review.owner_role == "mo" and review.kind == "review"
    assert client.post(f"/api/epidemic/hh/{hh(B, 1)}/followup", headers=auth(db, "ep_asha"),
                       json={"outcome": "recovered"}).status_code == 403          # outside her sites


def test_public_report_needs_verification_first(db, client):
    from app.models import Report
    for n, cond in ((1, "diarrhoea"), (2, "other")):
        db.add(Report(instance_id=f"public-ep-{n}", form_id="obs_report_health", site_code=B, hh_id=hh(B, n),
                      named=False, reporter_role="public", reported_on=TODAY, onset=TODAY - timedelta(days=1),
                      condition=cond, days_ill=1, work_days=0, data={"source": "public_qr"}))
    db.commit()
    idsp.capture_signals(db)
    resp.sync_followups(db)
    c = db.query(m.IdspCase).filter(m.IdspCase.hh_id == hh(B, 1)).one()
    assert c.status == "unverified"
    v = db.query(EpiTask).filter_by(kind="verify", case_id=c.id).one()
    assert db.query(EpiTask).filter_by(kind="followup", case_id=c.id).count() == 0     # verification first
    v2 = db.query(EpiTask).filter_by(kind="verify", report_id="public-ep-2").one()      # not an IDSP syndrome
    assert "public QR" in v2.detail
    # an ASHA of another area cannot act; the right ASHA confirms -> case verified -> follow-ups
    assert client.post(f"/api/epidemic/verify/{v.id}", json={"outcome": "confirmed"},
                       headers=auth(db, "ep_asha")).status_code == 404
    ok = client.post(f"/api/epidemic/verify/{v.id}", json={"outcome": "confirmed", "note": "seen"},
                     headers=auth(db, "ep_asha_b"))
    assert ok.status_code == 200
    db.refresh(c)
    assert c.status == "verified" and c.verified_by == "ep_asha_b (asha)"
    assert db.query(EpiTask).filter_by(kind="followup", case_id=c.id).count() == 2
    client.post(f"/api/epidemic/verify/{v2.id}", json={"outcome": "confirmed"}, headers=auth(db, "ep_asha_b"))
    assert db.query(EpiTask).filter_by(kind="followup", report_id="public-ep-2").count() == 2
    # verified on the IDSP tab instead: the open verification task closes itself on the next sync
    db.add(Report(instance_id="public-ep-3", form_id="obs_report_health", site_code=B, hh_id=hh(B, 3), named=False,
                  reporter_role="public", reported_on=TODAY, condition="jaundice", days_ill=2, data={}))
    db.commit()
    idsp.capture_signals(db)
    resp.sync_followups(db)
    c3 = db.query(m.IdspCase).filter(m.IdspCase.hh_id == hh(B, 3)).one()
    idsp.verify(db, c3, "verified", "ep_jphn", "jphn")
    resp.sync_followups(db)
    assert db.query(EpiTask).filter_by(kind="verify", case_id=c3.id).one().status == "done"
    assert db.query(EpiTask).filter_by(kind="followup", case_id=c3.id).count() == 2


# ------------------------------------------------------------------ 6. situation reports

def test_sitrep_has_no_names_and_dso_approves(db, client):
    r = db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").one()
    made = client.post(f"/api/epidemic/responses/{r.id}/sitreps", json={"kind": "48h"}, headers=auth(db, "ep_mo"))
    assert made.status_code == 200
    s = client.get(f"/api/epidemic/sitreps/{made.json()['id']}", headers=auth(db, "ep_dso")).json()
    md = s["markdown"]
    assert "Situation report (48 hours)" in md and "OUTBREAK DECLARED" in md
    for secret in (NAME, HEAD, "9847000001", "OBS-P-770001") + tuple(hh(A, i) for i in range(1, 13)):
        assert secret not in md and secret not in s["html"]
    assert "| Week starting | Verified cases |" in md and drafting.DRAFT_LABEL in md
    assert "<table>" in s["html"] and "<script" not in s["html"]
    html = client.get(f"/api/epidemic/sitreps/{s['id']}.html", headers=auth(db, "ep_dso"))
    assert html.status_code == 200 and "<h1>" in html.text
    bad = client.put(f"/api/epidemic/sitreps/{s['id']}", json={"markdown": md + f"\nSee {hh(A, 1)}"},
                     headers=auth(db, "ep_mo"))
    assert bad.status_code == 400
    assert client.put(f"/api/epidemic/sitreps/{s['id']}", json={"markdown": md + "\nMO note: stable."},
                      headers=auth(db, "ep_mo")).status_code == 200
    assert client.post(f"/api/epidemic/sitreps/{s['id']}/approve", headers=auth(db, "ep_mo")).status_code == 403
    assert client.post(f"/api/epidemic/sitreps/{s['id']}/approve", headers=auth(db, "ep_dso")).status_code == 200
    done = db.get(EpiSitrep, s["id"])
    assert done.status == "approved" and "Approved by DSO ep_dso" in done.markdown and "MO note" in done.markdown


# ------------------------------------------------------------------ 7. learn

def test_before_after_at_two_and_four_weeks(db, client):
    r = db.query(EpiResponse).filter(EpiResponse.unit_key == f"S:{A}").one()
    closed = datetime.utcnow()
    assert client.post(f"/api/epidemic/responses/{r.id}/close", json={"note": ""},
                       headers=auth(db, "ep_mo")).status_code == 400
    assert client.post(f"/api/epidemic/responses/{r.id}/close", json={"note": "Wells chlorinated; no new cases"},
                       headers=auth(db, "ep_mo")).status_code == 200
    db.refresh(r)
    assert db.query(EpiSitrep).filter_by(response_id=r.id, kind="closure").count() == 1
    assert resp.evaluate(db, closed.date() + timedelta(days=13)) == []
    assert resp.evaluate(db, closed.date() + timedelta(days=14)) == [(r.id, "2w")]
    assert resp.evaluate(db, closed.date() + timedelta(days=30)) == [(r.id, "4w")]
    db.refresh(r)
    ev = r.evaluation["2w"]
    assert ev["before"]["cases"] == 4 and ev["after"]["cases"] == 0
    assert ev["before"]["unsafe_share"] == round(2 / 3, 3)
    assert ev["before"]["workdays_lost"] >= 8 and ev["change"]["cases_per_week"] < 0
    pb = db.get(EpiPlaybook, r.playbook_id)
    assert [x["horizon"] for x in pb.learning if x["response_id"] == r.id] == ["2w", "4w"]
    assert resp.evaluate(db, closed.date() + timedelta(days=60)) == []


# ------------------------------------------------------------------ page, meta, jobs, public

def test_page_meta_jobs_and_public(db, client):
    page = client.get("/epidemic")
    assert page.status_code == 200 and "epidemic.js" in page.text
    meta = client.get("/api/epidemic/meta", headers=auth(db, "ep_dso")).json()
    assert meta["can"]["declare"] and meta["can"]["weights"] and not meta["can"]["edit_plan"]
    assert client.get("/api/epidemic/meta", headers=auth(db, "ep_mo")).json()["can"]["approve_mo"]
    out = client.post("/api/epidemic/jobs/run", headers=auth(db, "ep_coord"))
    assert out.status_code == 200 and "followups" in out.json()
    pub = client.get("/api/public/epidemic/ward/999999").json()
    assert pub["level"] == "low" and "advice" in pub
    log = client.get("/api/epidemic/log?entity=response", headers=auth(db, "ep_dso")).json()
    assert log and client.get("/api/epidemic/log", headers=auth(db, "ep_asha")).status_code == 403


# ------------------------------------------------------------------ 10. tabletop (Phase 1 gate exercise)

def test_tabletop_runs():
    root = Path(__file__).resolve().parent.parent
    env = dict(os.environ, OBS_ENVIRONMENT="staging", PYTHONWARNINGS="ignore")
    env.pop("OBS_DATABASE_URL", None)
    dbfile = Path(tempfile.mkdtemp()) / "tabletop.db"
    p = subprocess.run([sys.executable, "-m", "tools.epidemic_tabletop", "--db", f"sqlite:///{dbfile}"], cwd=root,
                       env=env, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-3000:]
    out = p.stdout
    for step in ("1 TRIGGER", "2 DRAFT", "3 APPROVE", "4 HAND OVER", "5 REPORT", "6 LEARN", "== Timeline (UTC) =="):
        assert step in out
    assert "Six steps complete: True" in out and "verification task #" in out
