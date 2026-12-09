"""Wave 2 X8 risk communication, X10 academy, X11 open data (docs/W2_KNOWLEDGE.md)."""
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_knowledge.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.joint_tables import OhJointAgreement  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import comms, knowledge  # noqa: E402
from app.wave2.knowledge_tables import W2CommsOutbox  # noqa: E402

USERS = [("k_admin", "admin"), ("k_mo", "mo"), ("k_doc", "doctor"), ("k_asha", "asha"), ("k_cit", "citizen"),
         ("k_sci", "scientist"), ("k_lab", "lab")]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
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


# ------------------------------------------------------------------ X8
def test_tables_and_seed(db):
    out = knowledge.run_jobs(db)
    assert out["templates_seeded"] == 7 and out["catalogue_seeded"] == 3 and out["courses_seeded"] == 3
    again = knowledge.run_jobs(db)
    assert again["templates_seeded"] == 0 and again["courses_seeded"] == 0 and again["catalogue_seeded"] == 0


def test_templates_bilingual_and_marked(client):
    r = client.get("/api/w2/comms/templates", headers=auth("k_asha"))
    assert r.status_code == 200
    t = r.json()
    assert {x["hazard"] for x in t} == {"heat", "dengue", "diarrhoea", "leptospirosis", "vibrio_hab", "flood", "rabies"}
    assert all(x["text_ml"] and x["ml_machine"] for x in t)
    assert client.get("/api/w2/comms/templates", headers=auth("k_cit")).status_code == 403


def test_approval_workflow_and_public_feed(client, db):
    h = client.post("/api/w2/comms/messages", headers=auth("k_doc"),
                    json={"template_key": "dengue", "place": "Ward 7", "audience": "ward", "ward_id": 7,
                          "channels": ["household_page", "whatsapp"]})
    assert h.status_code == 200
    mid = h.json()["id"]
    assert h.json()["status"] == "draft" and "Ward 7" in h.json()["text_en"] and h.json()["ml_machine"]
    # nothing public yet
    assert client.get("/api/w2/comms/public?ward_id=7").json()["messages"] == []
    # cannot publish a draft; doctor and asha cannot approve
    assert client.post(f"/api/w2/comms/messages/{mid}/publish", headers=auth("k_mo")).status_code == 409
    assert client.post(f"/api/w2/comms/messages/{mid}/approve", headers=auth("k_doc")).status_code == 403
    assert client.post(f"/api/w2/comms/messages/{mid}/approve", headers=auth("k_asha")).status_code == 403
    assert client.post(f"/api/w2/comms/messages/{mid}/approve", headers=auth("k_mo")).json()["status"] == "approved"
    # editing after approval returns it to draft
    e = client.put(f"/api/w2/comms/messages/{mid}", headers=auth("k_doc"), json={"text_en": "Changed text"})
    assert e.json()["status"] == "draft" and e.json()["approved_by"] is None
    assert client.post(f"/api/w2/comms/messages/{mid}/publish", headers=auth("k_mo")).status_code == 409
    client.post(f"/api/w2/comms/messages/{mid}/approve", headers=auth("k_mo"))
    p = client.post(f"/api/w2/comms/messages/{mid}/publish", headers=auth("k_mo"))
    assert p.status_code == 200 and p.json()["outbox_rows"] == 1 and p.json()["whatsapp_enabled"] is False
    feed = client.get("/api/w2/comms/public?ward_id=7").json()["messages"]
    assert len(feed) == 1 and "approved_by" not in feed[0]
    assert client.get("/api/w2/comms/public?ward_id=8").json()["messages"] == []
    ob = client.get("/api/w2/comms/outbox", headers=auth("k_mo")).json()
    assert ob["enabled"] is False and ob["rows"][0]["status"] == "queued"
    assert db.query(W2CommsOutbox).filter_by(status="queued").count() >= 1      # queued, never sent
    assert client.get("/api/w2/comms/outbox", headers=auth("k_asha")).status_code == 403


def test_free_text_needs_both_languages(client):
    r = client.post("/api/w2/comms/messages", headers=auth("k_mo"), json={"hazard": "heat", "text_en": "Only English"})
    assert r.status_code == 400
    r = client.post("/api/w2/comms/messages", headers=auth("k_mo"), json={"hazard": "heat", "audience": "fishers",
                                                                         "text_en": "Stay cool", "text_ml": "തണലിൽ നിൽക്കുക"})
    assert r.status_code == 200 and r.json()["ml_machine"] is False


def test_rumour_log(client):
    r = client.post("/api/w2/comms/rumours", headers=auth("k_asha"),
                    json={"heard_where": "Tea shop, ward 4", "claim": "Fish from the harbour causes cholera", "hazard": "vibrio_hab"})
    assert r.status_code == 200
    rid = r.json()["id"]
    assert client.put(f"/api/w2/comms/rumours/{rid}", headers=auth("k_asha"), json={"status": "closed"}).status_code == 403
    bad = client.put(f"/api/w2/comms/rumours/{rid}", headers=auth("k_doc"), json={"status": "closed"})
    assert bad.status_code == 400                                   # must be checked first
    ok = client.put(f"/api/w2/comms/rumours/{rid}", headers=auth("k_doc"),
                    json={"verified": "false", "response": "No cholera cases; fish is safe if cooked", "status": "closed"})
    assert ok.status_code == 200
    assert client.post("/api/w2/comms/rumours", headers=auth("k_asha"), json={"claim": "x"}).status_code == 400
    assert client.get("/api/w2/comms/summary", headers=auth("k_mo")).json()["rumours_open"] == 0


def test_comms_page():
    with TestClient(app) as c:
        assert c.get("/oh/comms").status_code == 200


# ------------------------------------------------------------------ X10
def _course(client):
    cs = client.get("/api/w2/academy/courses", headers=auth("k_asha")).json()
    assert len(cs) == 3 and all(c["content_draft"] for c in cs)
    return next(c for c in cs if c["code"] == "ASHA-OH-QR")


def _answers(client, cid):
    d = client.get(f"/api/w2/academy/courses/{cid}", headers=auth("k_asha")).json()
    assert all("answer" not in q for q in d["questions"])
    from app.wave2.knowledge_tables import W2AcademyQuestion
    s = SessionLocal()
    try:
        ans = {str(q.id): q.answer for q in s.query(W2AcademyQuestion).filter_by(course_id=cid)}
    finally:
        s.close()
    return ans


def test_academy_flow_and_certificate(client):
    c = _course(client)
    assert client.get(f"/api/w2/academy/courses/{c['id']}", headers=auth("k_cit")).status_code == 200
    e = client.post(f"/api/w2/academy/courses/{c['id']}/enrolments", headers=auth("k_doc"),
                    json={"name": "Latha Kumari", "phone": "9400000001", "consent_name": True}).json()["id"]
    e2 = client.post(f"/api/w2/academy/courses/{c['id']}/enrolments", headers=auth("k_doc"),
                     json={"name": "Private Person", "phone": "9400000002", "consent_name": False}).json()["id"]
    assert client.post(f"/api/w2/academy/courses/{c['id']}/enrolments", headers=auth("k_asha"),
                       json={"name": "X"}).status_code == 403
    ans = _answers(client, c["id"])
    # failing attempt
    wrong = {k: (v + 1) % 3 for k, v in ans.items()}
    r = client.post(f"/api/w2/academy/enrolments/{e}/quiz", headers=auth("k_doc"), json={"answers": wrong}).json()
    assert r["passed"] is False and r["cert_code"] is None
    # pass, but no attendance yet: not complete
    r = client.post(f"/api/w2/academy/enrolments/{e}/quiz", headers=auth("k_doc"), json={"answers": ans}).json()
    assert r["passed"] and r["score_pct"] == 100 and r["completed"] is False
    s = client.post(f"/api/w2/academy/courses/{c['id']}/sessions", headers=auth("k_doc"), json={"venue": "PHC hall"}).json()["id"]
    assert client.post(f"/api/w2/academy/sessions/{s}/attendance", headers=auth("k_doc"), json={"enrolment_ids": [e, e2]}).json()["marked"] == 2
    client.post(f"/api/w2/academy/enrolments/{e2}/quiz", headers=auth("k_doc"), json={"answers": ans})
    pii = client.get(f"/api/w2/academy/courses/{c['id']}/enrolments", headers=auth("k_doc")).json()
    done = {p["id"]: p for p in pii}
    assert done[e]["status"] == "completed" and done[e]["participant"] == "Latha Kumari"
    code, code2 = done[e]["cert_code"], done[e2]["cert_code"]
    assert code and code2 and code != code2
    # roles without PII see ids only
    anon = client.get(f"/api/w2/academy/courses/{c['id']}/enrolments", headers=auth("k_sci")).json()
    assert all(p["participant"].startswith("P-") and p["phone"] is None for p in anon)
    # public verification, no sign-in
    v = client.get(f"/oh/academy/verify/{code}")
    assert v.status_code == 200 and "Latha Kumari" in v.text and "ASHA One Health reporting" in v.text
    v2 = client.get(f"/oh/academy/verify/{code2}")
    assert v2.status_code == 200 and "Private Person" not in v2.text and "ASHA One Health reporting" in v2.text
    assert client.get("/oh/academy/verify/NOSUCHCODE").status_code == 404
    cert = client.get(f"/oh/academy/certificate/{code2}")
    assert cert.status_code == 200 and "Private Person" not in cert.text and code2 in cert.text and "<script" not in cert.text


def test_academy_page_and_authoring(client):
    assert client.get("/oh/academy").status_code == 200
    assert client.post("/api/w2/academy/courses", headers=auth("k_asha"), json={"code": "X1", "title_en": "x"}).status_code == 403
    r = client.post("/api/w2/academy/courses", headers=auth("k_sci"), json={"code": "VET-1", "title_en": "Vets", "audience": "vet"})
    assert r.status_code == 200
    cid = r.json()["id"]
    assert client.post(f"/api/w2/academy/courses/{cid}/questions", headers=auth("k_sci"),
                       json={"text_en": "q", "options": ["a"], "answer": 0}).status_code == 400
    assert client.post(f"/api/w2/academy/courses/{cid}/modules", headers=auth("k_sci"),
                       json={"title_en": "Intro", "content_md": "# Hello"}).status_code == 200


# ------------------------------------------------------------------ X11
def _seed_reports(db):
    """Ward 901: 6 reports (shown), ward 902: 3 reports (suppressed). No household code may leak into exports."""
    s = db
    lsgi = s.query(m.GeoLsgi).first()
    if lsgi is None:
        s.merge(m.GeoDistrict(code="KN", name_en="Kannur"))
        s.flush()
        lsgi = m.GeoLsgi(district_code="KN", lsgi_no="1", lsgi_type="gp", name_en="Test GP")
        s.add(lsgi)
        s.flush()
    for no, wid in (("901", 901), ("902", 902)):
        s.merge(m.GeoWard(id=wid, lsgi_id=lsgi.id, ward_no=no, name_en=f"Ward {no}"))
    s.flush()
    n = 0
    for wid, count in ((901, 6), (902, 3)):
        for i in range(count):
            hh = f"TESTHH{wid}{i:02d}"
            s.merge(m.Household(hh_id=hh, current_ward_id=wid, status="active"))
            s.merge(m.Report(instance_id=f"kn-{wid}-{i}", form_id="illness", site_code="X", hh_id=hh,
                             reported_on=date(2026, 11, 5), condition="diarrhoea"))
            n += 1
    s.commit()


def test_open_data_export_suppression(client, db):
    try:
        _seed_reports(db)
    except Exception:
        db.rollback()
        pytest.skip("geo fixtures differ in this checkout")
    cat = client.get("/api/w2/opendata/datasets", headers=auth("k_lab")).json()      # any signed-in role
    assert {d["key"] for d in cat} >= {"ward_illness_monthly", "vibrio_index_daily", "signals_monthly"}
    assert all(d["licence"] == "CC-BY-4.0" and d["doi"] for d in cat)
    assert client.get("/api/w2/opendata/datasets").status_code == 401
    # unreleased dataset: non-editors blocked, scientist allowed
    url = "/api/w2/opendata/datasets/ward_illness_monthly/export.csv"
    assert client.get(url, headers=auth("k_lab")).status_code == 403
    assert client.put("/api/w2/opendata/datasets/ward_illness_monthly", headers=auth("k_sci"), json={"published": True}).status_code == 403
    assert client.put("/api/w2/opendata/datasets/ward_illness_monthly", headers=auth("k_admin"), json={"published": True}).status_code == 200
    for who in ("k_lab", "k_admin"):                                  # suppression applies to everyone, PII roles too
        r = client.get(url, headers=auth(who))
        assert r.status_code == 200
        text = r.text
        assert "TESTHH" not in text and "household" not in text.lower().split("\n")[1]
        rows = [ln.split(",") for ln in text.strip().split("\n")[2:]]
        w901 = [x for x in rows if x[0] == "901"][0]
        w902 = [x for x in rows if x[0] == "902"][0]
        assert w901[-1] == "6" and w902[-1] == ""


def test_signals_export_hides_detail(client, db):
    from app.onehealth.common import raise_signal
    for i in range(2):
        raise_signal(db, source_module="X8", dedup_key=f"t{i}", pillar="human", kind="test_kind", title_en="secret name Ravi",
                     detail={"name": "Ravi"})
    db.commit()
    client.put("/api/w2/opendata/datasets/signals_monthly", headers=auth("k_admin"), json={"published": True})
    r = client.get("/api/w2/opendata/datasets/signals_monthly/export.csv", headers=auth("k_asha"))
    assert r.status_code == 200 and "Ravi" not in r.text
    line = [ln for ln in r.text.split("\n") if "test_kind" in ln][0]
    assert line.endswith(",")                                         # 2 signals: suppressed


def test_request_workflow_and_governance_link(client, db):
    ag = OhJointAgreement(kind="data_request", title="Test DSA", status="signed")
    db.add(ag)
    db.commit()
    r = client.post("/api/w2/opendata/requests", headers=auth("k_sci"),
                    json={"requester": "Dr R", "affiliation": "Univ", "purpose": "Diarrhoea seasonality",
                          "datasets": ["ward_illness_monthly"], "ethics_approval_no": ""})
    assert r.status_code == 200
    rid = r.json()["id"]
    assert client.post("/api/w2/opendata/requests", headers=auth("k_sci"),
                       json={"requester": "x", "purpose": "y", "datasets": ["nope"]}).status_code == 400
    # the requester sees own, others do not see it
    assert len(client.get("/api/w2/opendata/requests", headers=auth("k_sci")).json()) >= 1
    assert client.get("/api/w2/opendata/requests", headers=auth("k_lab")).json() == []
    assert client.post(f"/api/w2/opendata/requests/{rid}/decision", headers=auth("k_sci"), json={"decision": "approved"}).status_code == 403
    no_eth = client.post(f"/api/w2/opendata/requests/{rid}/decision", headers=auth("k_admin"),
                         json={"decision": "approved", "note": "ok"})
    assert no_eth.status_code == 400
    r2 = client.post("/api/w2/opendata/requests", headers=auth("k_sci"),
                     json={"requester": "Dr S", "purpose": "AMR", "datasets": ["signals_monthly"], "ethics_approval_no": "IEC/2026/55"})
    rid2 = r2.json()["id"]
    d = client.post(f"/api/w2/opendata/requests/{rid2}/decision", headers=auth("k_admin"),
                    json={"decision": "approved", "note": "Committee 12 Dec", "agreement_id": ag.id})
    assert d.status_code == 200 and d.json()["status"] == "approved" and d.json()["agreement"]["title"] == "Test DSA"
    bad = client.post(f"/api/w2/opendata/requests/{rid2}/decision", headers=auth("k_admin"),
                      json={"decision": "approved", "note": "n", "agreement_id": 99999})
    assert bad.status_code == 400                                  # already decided


def test_publication_pipeline_and_page(client):
    p = client.post("/api/w2/opendata/publications", headers=auth("k_sci"), json={"title": "Coastal diarrhoea 2026"}).json()["id"]
    assert client.put(f"/api/w2/opendata/publications/{p}", headers=auth("k_sci"), json={"status": "submitted"}).status_code == 200
    assert client.put(f"/api/w2/opendata/publications/{p}", headers=auth("k_sci"), json={"status": "published"}).status_code == 400
    assert client.put(f"/api/w2/opendata/publications/{p}", headers=auth("k_sci"),
                      json={"status": "published", "doi": "10.0000/placeholder"}).status_code == 200
    assert client.post("/api/w2/opendata/publications", headers=auth("k_lab"), json={"title": "x"}).status_code == 403
    assert client.get("/oh/opendata").status_code == 200


def test_placeholders_and_catalogue_links():
    from app.onehealth import catalogue
    from app.wave2 import config
    assert config.load("knowledge")["whatsapp"]["enabled"] is False
    assert set(config.placeholders("knowledge")) == {"whatsapp", "open_data", "academy"}
    by = catalogue.by_code()
    assert by["X8"]["href"] == "/oh/comms" and by["X10"]["href"] == "/oh/academy" and by["X11"]["href"] == "/oh/opendata"
