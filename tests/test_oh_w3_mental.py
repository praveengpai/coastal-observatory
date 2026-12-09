"""H11 mental health after climate events (docs/OH_W3_MENTAL.md)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_w3_mental.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import w3_mental as mh  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.w3_mental_tables import OhW3MentalReferral  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("mh_admin", "admin"), ("mh_asha", "asha"), ("mh_doc", "doctor"), ("mh_mo", "mo"), ("mh_sci", "scientist"),
         ("mh_cit", "citizen")]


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


def test_scoring_bands():
    assert mh.score("phq4", [0, 1, 1, 0]) == (2, "normal", False)
    assert mh.score("phq4", [1, 1, 1, 0])[1] == "mild"
    assert mh.score("phq4", [2, 2, 1, 1]) == (6, "moderate", True)
    assert mh.score("phq4", [3, 3, 2, 1]) == (9, "severe", True)
    assert mh.score("pcptsd5", [1, 1, 0, 0, 0])[2] is False
    assert mh.score("pcptsd5", [1, 1, 1, 0, 0]) == (3, "positive", True)
    with pytest.raises(ValueError):
        mh.score("phq4", [1, 2, 3])


def test_instruments_and_roles(client):
    j = client.get("/api/oh/mental/instruments", headers=auth("mh_asha")).json()
    assert j["helpline"]["number"] == "14416" and len(j["phq4"]["items"]) == 4 and len(j["pcptsd5"]["items"]) == 5
    assert client.get("/api/oh/mental/instruments").status_code == 401
    assert client.get("/api/oh/mental/summary", headers=auth("mh_cit")).status_code == 403


def _event(client):
    r = client.post("/api/oh/mental/events", headers=auth("mh_mo"), json={
        "kind": "flood", "event_date": (date.today() - timedelta(days=5)).isoformat(), "name": "Test flood",
        "ward_ids": [3], "households_displaced": 20})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _screen(client, ev, pid, answers, user="mh_asha", sh=False, consent=True, instrument="phq4"):
    return client.post("/api/oh/mental/screens", headers=auth(user), json={
        "event_id": ev, "person_id": pid, "instrument": instrument, "answers": answers, "self_harm_risk": sh,
        "consent": consent, "ward_id": 3})


def test_consent_and_validation(client):
    ev = _event(client)
    assert _screen(client, ev, "MHP-001", [1, 1, 1, 1], consent=False).status_code == 422
    assert _screen(client, ev, "Mary Joseph", [1, 1, 1, 1]).status_code == 422       # name, not a sticker code
    assert _screen(client, ev, "MHP-001", [1, 1, 1]).status_code == 422
    assert _screen(client, 9999, "MHP-001", [1, 1, 1, 1]).status_code == 404
    assert _screen(client, ev, "MHP-001", [1, 1, 1, 1], user="mh_sci").status_code == 403


def test_urgent_referral_followup_and_privacy(client, db):
    ev = _event(client)
    r = _screen(client, ev, "MHP-010", [3, 3, 2, 1])
    j = r.json()
    assert j["urgent"] and "score" not in j and j["helpline"]["number"] == "14416"     # asha: no individual result
    j2 = _screen(client, ev, "MHP-011", [0, 0, 0, 0], sh=True, user="mh_doc").json()
    assert j2["urgent"] and j2["score"] == 0 and j2["band"] == "normal"                  # self-harm flag alone is urgent
    assert not _screen(client, ev, "MHP-012", [0, 0, 1, 0]).json()["referral_created"]
    assert client.get("/api/oh/mental/followup", headers=auth("mh_asha")).status_code == 403
    f = client.get("/api/oh/mental/followup", headers=auth("mh_mo")).json()
    assert f["followup"][0]["urgency"] == "urgent" and {x["person_id"] for x in f["followup"]} >= {"MHP-010", "MHP-011"}
    assert f["helpline"]["number"] == "14416"
    rid = f["followup"][0]["id"]
    assert client.patch(f"/api/oh/mental/referrals/{rid}", headers=auth("mh_asha"), json={"status": "completed"}).status_code == 403
    assert client.patch(f"/api/oh/mental/referrals/{rid}", headers=auth("mh_doc"), json={"status": "completed"}).status_code == 200
    db.expire_all()
    assert db.get(OhW3MentalReferral, rid).completed_on == date.today()
    assert client.get("/api/oh/mental/screens", headers=auth("mh_asha")).status_code == 403


def test_summary_suppression_signal_and_demo(client, db):
    ev = _event(client)
    for i in range(10):
        _screen(client, ev, f"MHS-{i:03d}", [2, 2, 1, 1] if i < 4 else [0, 0, 0, 0])   # 4 of 10 positive = 40%
    s = client.get("/api/oh/mental/summary", headers=auth("mh_scientist" if False else "mh_sci")).json()
    w = [x for x in s["wards"] if x["event_id"] == ev][0]
    assert w["screened"] == 10 and w["positive"] is None and w["positive_share"] == 0.4      # 4 hidden, share shown (n>=5)
    s2 = client.get("/api/oh/mental/summary", headers=auth("mh_mo")).json()
    assert [x for x in s2["wards"] if x["event_id"] == ev][0]["positive"] == 4
    assert s["cards"]["wards_above_threshold"] >= 1
    db.expire_all()
    sig = db.query(OhSignal).filter_by(source_module="H11", dedup_key=f"ev{ev}:w3").one()
    assert sig.pillar == "human" and sig.severity == "warning"
    n = db.query(OhSignal).filter_by(source_module="H11").count()
    client.post("/api/oh/mental/rules/run", headers=auth("mh_admin"))
    db.expire_all()
    assert db.query(OhSignal).filter_by(source_module="H11").count() == n          # deduplicated
    d = client.get("/api/oh/mental/summary?demo=1", headers=auth("mh_sci")).json()
    assert d["demo"] and d["wards"] and set(d) >= set(s)
    assert client.get("/api/oh/mental/followup?demo=1", headers=auth("mh_mo")).json()["followup"]


def test_empty_state_and_page(client):
    assert client.get("/oh/mental").status_code == 200
    from app.onehealth import catalogue
    assert catalogue.by_code()["H11"]["href"] == "/oh/mental"
