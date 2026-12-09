"""X14 federation, replication and evaluation (docs/OH_W3_FEDERATION.md)."""
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_w3_fed.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import catalogue, common  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.w3_federation_tables import OhW3FedExport  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("fed_admin", "admin"), ("fed_dso", "dso"), ("fed_vet", "vet"), ("fed_cit", "citizen"), ("fed_sci", "scientist")]
B = "/api/oh/federation/"


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    if not s.get(m.GeoDistrict, "07"):
        s.add(m.GeoDistrict(code="07", name_en="Ernakulam"))
    l = s.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="977").first()
    if l is None:  # the suite shares one database, so another test may have created it
        l = m.GeoLsgi(district_code="07", lsgi_no="977", lsgi_type="gp", name_en="Test panchayat", lgd_code="LGD-TEST-1")
        s.add(l)
        s.flush()
    if not s.query(m.GeoWard).filter_by(lsgi_id=l.id, ward_no="1").first():
        s.add(m.GeoWard(lsgi_id=l.id, ward_no="1", name_en="Ward 1", active=True))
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


def test_page_and_catalogue_href(client):
    assert client.get("/oh/federation").status_code == 200
    assert catalogue.by_code()["X14"]["href"] == "/oh/federation"


def test_roles(client):
    assert client.get(B + "overview").status_code == 401 or client.get(B + "overview").status_code == 403
    assert client.get(B + "overview", headers=auth("fed_cit")).status_code == 403
    assert client.get(B + "overview", headers=auth("fed_vet")).status_code == 200
    assert client.get(B + "ihip/download", headers=auth("fed_vet")).status_code == 403
    assert client.get(B + "nohm/download", headers=auth("fed_sci")).status_code == 403
    assert client.post(B + "replication/stage", json={}, headers=auth("fed_dso")).status_code == 403


def test_demo_shapes_and_no_logging(client, db):
    n = db.query(OhW3FedExport).count()
    h = auth("fed_admin")
    for path in ("overview", "ihip/preview", "nohm/preview", "state/preview", "ledger", "replication", "evaluation"):
        r = client.get(B + path + "?demo=1", headers=h)
        assert r.status_code == 200, path
    assert client.get(B + "ihip/download?demo=1", headers=h).status_code == 200
    assert client.get(B + "nohm/download?demo=1", headers=h).status_code == 200
    db.expire_all()
    assert db.query(OhW3FedExport).count() == n


def test_empty_states(client):
    h = auth("fed_admin")
    assert isinstance(client.get(B + "ihip/preview", headers=h).json()["form_sp"], list)
    assert isinstance(client.get(B + "nohm/preview", headers=h).json()["rows"], list)
    assert isinstance(client.get(B + "state/preview", headers=h).json()["events"], list)
    assert client.get(B + "ledger", headers=h).json()["rows"] == []
    assert client.get(B + "evaluation", headers=h).json()["rounds"] == {}


def test_ihip_download_logged_csv(client, db):
    r = client.get(B + "ihip/download?fmt=csv", headers=auth("fed_dso"))
    assert r.status_code == 200 and r.text.startswith("form,site,lgd_lsgi_codes")
    rows = client.get(B + "ledger", headers=auth("fed_admin")).json()["rows"]
    assert rows and rows[0]["channel"] == "ihip" and rows[0]["who"] == "fed_dso" and rows[0]["format"] == "csv"
    assert client.get(B + "ihip/preview?week=bad", headers=auth("fed_admin")).status_code == 422


def test_nohm_aggregate_suppresses_and_no_pii(client, db):
    now = datetime.utcnow()
    wid = db.query(m.GeoWard.id).filter_by(name_en="Ward 1", ward_no="1").join(m.GeoLsgi, m.GeoLsgi.id == m.GeoWard.lsgi_id).filter(m.GeoLsgi.lgd_code == "LGD-TEST-1").scalar()
    for i in range(6):
        db.add(OhSignal(source_module="E4", dedup_key=f"fed-{i}", pillar="environment", kind="vibrio", title_en="Sample vibrio", ward_id=wid, raised_at=now))
    db.add(OhSignal(source_module="A5", dedup_key="fed-a", pillar="animal", kind="avian", title_en="Duck die-off", ward_id=wid, raised_at=now))
    db.commit()
    d = client.get(B + "nohm/preview", headers=auth("fed_admin")).json()
    by = {r["pillar"]: r for r in d["rows"] if r["lgd_lsgi_code"] == "LGD-TEST-1"}
    assert by["environment"]["signals"] == 6 and by["animal"]["signals"] is None and by["animal"]["suppressed"]
    assert "title" not in by["environment"] and by["environment"]["lgd_lsgi_code"] == "LGD-TEST-1"
    r = client.get(B + "nohm/download", headers=auth("fed_admin"))
    assert r.status_code == 200 and r.json()["schema"] == "oh-nohm-aggregate/1.0"
    assert client.get(B + "nohm/schema", headers=auth("fed_vet")).status_code == 200


def test_state_feed_verified_x4_only(client, db):
    db.add(OhSignal(source_module="X4", dedup_key="p1", pillar="human", kind="fused", title_en="Fused A", status="verified", detail={"pillars": ["animal", "human"]}))
    db.add(OhSignal(source_module="X4", dedup_key="p2", pillar="human", kind="fused", title_en="Fused B", status="new"))
    db.add(OhSignal(source_module="E4", dedup_key="p3", pillar="environment", kind="vibrio", title_en="Single", status="verified"))
    db.commit()
    ev = client.get(B + "state/preview", headers=auth("fed_dso")).json()["events"]
    assert "Fused A" in [e["title"] for e in ev] and "Fused B" not in [e["title"] for e in ev] and "Single" not in [e["title"] for e in ev]
    assert client.get(B + "state/download", headers=auth("fed_dso")).status_code == 200


def test_push_stub_disabled(client):
    r = client.post(B + "push/ihip", headers=auth("fed_admin"))
    assert r.status_code == 200 and r.json()["sent"] is False and r.json()["connector"]["enabled"] is False
    assert client.post(B + "push/nope", headers=auth("fed_admin")).status_code == 404
    rows = client.get(B + "ledger", headers=auth("fed_admin")).json()["rows"]
    assert any(x["delivery"] == "push_disabled" for x in rows)


def test_replication_live_and_stage(client):
    h = auth("fed_admin")
    d = client.get(B + "replication", headers=h).json()
    live = [x for x in d["lsgis"] if x["live"]]
    assert any(x["lgd_code"] == "LGD-TEST-1" for x in live)
    assert all(x["lgd_code"] == "" and x["placeholder"] for x in d["lsgis"] if not x["live"])
    assert d["target"] == 10
    cand = next(x for x in d["lsgis"] if not x["live"])
    r = client.post(B + "replication/stage", json={"lsgi_key": cand["key"], "stage": "mou", "done": True}, headers=h)
    assert r.status_code == 200
    c2 = next(x for x in r.json()["lsgis"] if x["key"] == cand["key"])
    assert c2["stages"][0]["done"] and c2["progress"] == 14
    assert client.post(B + "replication/stage", json={"lsgi_key": "nope", "stage": "mou", "done": True}, headers=h).status_code == 422
    assert client.post(B + "replication/stage", json={"lsgi_key": cand["key"], "stage": "zzz", "done": True}, headers=h).status_code == 422


def test_epicap_and_done_when(client):
    h = auth("fed_admin")
    assert client.post(B + "evaluation", json={"round": "baseline", "scores": {"O1": 5}}, headers=h).status_code == 422
    assert client.post(B + "evaluation", json={"round": "baseline", "scores": {"ZZ": 1}}, headers=h).status_code == 422
    assert client.post(B + "evaluation", json={"round": "baseline", "scores": {"O1": 2, "O2": 4}}, headers=auth("fed_vet")).status_code == 403
    r = client.post(B + "evaluation", json={"round": "baseline", "scores": {"O1": 2, "O2": 4, "P1": 1}}, headers=auth("fed_sci"))
    assert r.status_code == 200 and r.json()["summary"]["dimensions"][0]["mean"] == 3.0
    ext = client.post(B + "evaluation", json={"round": "external", "assessor": "Evaluator X", "scores": {"O1": 3}}, headers=h).json()
    assert client.get(B + "overview", headers=h).json()["done_when"]["evaluation"]["published"] is False
    assert client.post(B + f"evaluation/{ext['id']}/publish", json={}, headers=h).status_code == 422
    assert client.post(B + f"evaluation/{ext['id']}/publish", json={"report_ref": "https://example.org/report"}, headers=h).status_code == 200
    dw = client.get(B + "overview", headers=h).json()["done_when"]
    assert dw["evaluation"]["published"] is True and dw["ihip"]["met"] and dw["nohm"]["met"] and not dw["lsgis"]["met"]
