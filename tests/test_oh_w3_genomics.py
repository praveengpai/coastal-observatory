"""Lab and genomics link (docs/OH_W3_GENOMICS.md)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_w3_genomics.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import w3_genomics as gx  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("gx_admin", "admin"), ("gx_lab", "lab"), ("gx_sci", "scientist"), ("gx_dso", "dso"), ("gx_asha", "asha"), ("gx_cit", "citizen")]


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


def day(n):
    return (date.today() - timedelta(days=n)).isoformat()


def test_partners_are_placeholders(client):
    j = client.get("/api/oh/genomics/partners", headers=auth("gx_dso")).json()
    assert len(j["partners"]) == 4 and all(p["placeholder"] and not p["connector"]["enabled"] and not p["connector"]["url"] for p in j["partners"])
    assert client.get("/api/oh/genomics/partners", headers=auth("gx_asha")).status_code == 403
    assert client.get("/api/oh/genomics/partners").status_code == 401


def test_custody_chain_forward_only(client):
    h = auth("gx_lab")
    assert client.post("/api/oh/genomics/referrals", headers=auth("gx_dso"), json={"source_ref": "E1:W1", "pillar": "environment", "partner_code": "NIO-MOL"}).status_code == 403
    assert client.post("/api/oh/genomics/referrals", headers=h, json={"source_ref": "bad ref", "pillar": "human", "partner_code": "NIO-MOL"}).status_code == 422
    assert client.post("/api/oh/genomics/referrals", headers=h, json={"source_ref": "E1:W1", "pillar": "human", "partner_code": "NOPE"}).status_code == 422
    rid = client.post("/api/oh/genomics/referrals", headers=h, json={"source_ref": "E1:W260000109", "pillar": "environment",
                                                                      "partner_code": "NIO-MOL", "pathogen": "Vibrio cholerae"}).json()["id"]
    assert client.post(f"/api/oh/genomics/referrals/{rid}/status", headers=h, json={"status": "sequenced"}).status_code == 409
    assert client.post(f"/api/oh/genomics/referrals/{rid}/status", headers=h, json={"status": "received"}).status_code == 200
    r = client.get("/api/oh/genomics/referrals", headers=auth("gx_dso")).json()["referrals"]
    row = [x for x in r if x["id"] == rid][0]
    assert row["status"] == "received" and [h["status"] for h in row["history"]] == ["referred", "received"]


def test_result_closes_referral_and_validates(client):
    h = auth("gx_sci")
    rid = client.post("/api/oh/genomics/referrals", headers=h, json={"source_ref": "H5:S77", "pillar": "human", "partner_code": "SPHL-KL",
                                                                      "collected_on": day(3)}).json()["id"]
    assert client.post("/api/oh/genomics/results", headers=h, json={"referral_id": rid, "pathogen": "Salmonella enterica"}).status_code == 422   # no type
    r = client.post("/api/oh/genomics/results", headers=h, json={"referral_id": rid, "pathogen": "Salmonella enterica", "st": "ST19",
                                                                  "amr_genes": ["blaTEM-1", "blaTEM-1", "tetA"], "accession_db": "ENA", "accession": "ERR-DEMO-1"})
    assert r.status_code == 200, r.text
    st = [x for x in client.get("/api/oh/genomics/referrals", headers=h).json()["referrals"] if x["id"] == rid][0]
    assert st["status"] == "result"
    res = client.get("/api/oh/genomics/results", headers=h).json()["results"]
    assert [x for x in res if x["source_ref"] == "H5:S77"][0]["amr_genes"] == ["blaTEM-1", "tetA"]
    assert client.post("/api/oh/genomics/results", headers=auth("gx_dso"), json={}).status_code == 403


def test_cluster_across_pillars_raises_signal_once(client, db):
    h = auth("gx_lab")
    for src, pil, d in (("H5:C1", "human", 20), ("A4:C2", "animal", 10), ("E1:C3", "environment", 2), ("E1:C9", "environment", 100)):
        r = client.post("/api/oh/genomics/results", headers=h, json={"source_ref": src, "pillar": pil, "pathogen": "Escherichia coli",
                                                                      "st": "131", "collected_on": day(d)})
        assert r.status_code == 200, r.text
    cl = client.get("/api/oh/genomics/clusters", headers=auth("gx_dso")).json()["clusters"]
    c = [x for x in cl if x["key"] == "Escherichia coli ST131"]
    assert len(c) == 1 and c[0]["n"] == 3 and c[0]["cross_pillar"] and c[0]["pillars"] == ["animal", "environment", "human"]
    db.expire_all()
    sigs = db.query(OhSignal).filter_by(source_module="genomics", dedup_key="Escherichia coli ST131").all()
    assert len(sigs) == 1 and sigs[0].severity == "warning"
    client.post("/api/oh/genomics/rules/run", headers=h)
    db.expire_all()
    assert db.query(OhSignal).filter_by(source_module="genomics", dedup_key="Escherichia coli ST131").count() == 1


def test_cluster_window_logic():
    rs = [{"id": 1, "source_ref": "a:1", "pillar": "human", "pathogen": "X", "st": "5", "collected_on": day(60)},
          {"id": 2, "source_ref": "a:2", "pillar": "animal", "pathogen": "X", "st": "5", "collected_on": day(10)}]
    assert gx.clusters(rs) == []
    rs[0]["collected_on"] = day(41)
    assert gx.clusters(rs) == []
    rs[0]["collected_on"] = day(39)
    assert gx.clusters(rs) and gx.clusters(rs)[0]["cross_pillar"]


def test_demo_and_empty_states(client):
    h = auth("gx_dso")
    d = client.get("/api/oh/genomics/summary?demo=1", headers=h).json()
    assert d["demo"] and d["cards"]["cross_pillar_clusters"] >= 1
    assert client.get("/api/oh/genomics/clusters?demo=1", headers=h).json()["clusters"]
    assert client.get("/api/oh/genomics/results?demo=1", headers=h).json()["results"]
    assert client.get("/api/oh/genomics/referrals?demo=1", headers=h).json()["referrals"]
    assert client.get("/oh/genomics").status_code == 200
