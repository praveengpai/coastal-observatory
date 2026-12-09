"""A9 wildlife and biodiversity interface (docs/OH_W3_WILDLIFE.md)."""
import csv
import io
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_w3_wildlife.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import catalogue  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("wl_admin", "admin"), ("wl_vet", "vet"), ("wl_cit", "citizen"), ("wl_cit2", "citizen"), ("wl_doc", "doctor"),
         ("wl_dso", "dso")]
A = "/api/oh/w3/wildlife/"


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.commit()
    s.close()
    with TestClient(app) as c:
        yield c


def auth(user):
    s = SessionLocal()
    try:
        return {"Authorization": f"Bearer {make_token(s.get(m.User, user))}"}
    finally:
        s.close()


def signals(kind):
    s = SessionLocal()
    try:
        return s.query(OhSignal).filter_by(source_module="A9", kind=kind).all()
    finally:
        s.close()


def test_page_and_catalogue(client):
    assert client.get("/oh/wildlife").status_code == 200
    assert catalogue.by_code()["A9"]["href"] == "/oh/wildlife"


def test_empty_states(client):
    for k in ("reports", "strandings", "birds", "roosts", "habitats"):
        r = client.get(A + k, headers=auth("wl_vet"))
        assert r.status_code == 200 and r.json()["rows"] == []
    s = client.get(A + "summary", headers=auth("wl_vet")).json()
    assert s["empty"] and "No wildlife records" in s["headline"]
    assert client.get(A + "birds/trend", headers=auth("wl_vet")).json()["months"] == []


def test_demo_same_shape_no_db_writes(client):
    for k in ("reports", "strandings", "birds", "roosts", "habitats"):
        rows = client.get(A + k + "?demo=1", headers=auth("wl_vet")).json()["rows"]
        assert rows
    s = client.get(A + "summary?demo=1", headers=auth("wl_vet")).json()
    assert s["demo"] and not s["empty"]
    assert client.get(A + "reports", headers=auth("wl_vet")).json()["rows"] == []
    assert client.get(A + "birds/trend?demo=1", headers=auth("wl_vet")).json()["months"]


def test_bird_cluster_signal(client):
    base = {"species_group": "migratory_waterbird", "lat": 9.6, "lon": 76.4, "ward_id": 5}
    r = client.post(A + "reports", headers=auth("wl_cit"), json={**base, "count_dead": 3})
    assert r.status_code == 200 and r.json()["signals"] == []
    r = client.post(A + "reports", headers=auth("wl_vet"), json={**base, "count_dead": 2, "lat": 9.605})
    assert r.json()["signals"] == ["wild_bird_cluster"]
    sig = signals("wild_bird_cluster")
    assert len(sig) == 1 and "High pathogenicity avian influenza" in sig[0].title_en and sig[0].pillar == "animal"
    far = client.post(A + "reports", headers=auth("wl_vet"), json={**base, "count_dead": 4, "lat": 10.5, "lon": 76.0, "ward_id": 9})
    assert far.json()["signals"] == []                      # 4 dead, far away: no cluster


def test_bat_signals(client):
    r = client.post(A + "reports", headers=auth("wl_cit"), json={"species_group": "bat", "bat_contact": True, "site_name": "Orchard", "ward_id": 7})
    assert r.json()["signals"] == ["bat"]
    r = client.post(A + "roosts", headers=auth("wl_vet"), json={"roost_code": "BR01", "approx_count": 300, "human_contacts": 1})
    assert r.json()["signals"] == ["bat"]
    assert len(signals("bat_event")) == 2
    r = client.post(A + "roosts", headers=auth("wl_vet"), json={"roost_code": "BR02", "approx_count": 200})
    assert r.json()["signals"] == []


def test_validation(client):
    h = auth("wl_vet")
    assert client.post(A + "reports", headers=h, json={"species_group": "bat"}).status_code == 422
    assert client.post(A + "reports", headers=h, json={"species_group": "bat", "count_dead": 1, "notes": "call 9876543210"}).status_code == 422
    assert client.post(A + "strandings", headers=h, json={"taxon_group": "turtle", "condition_code": 6}).status_code == 422
    assert client.post(A + "birds", headers=h, json={"site_code": "NOPE", "species_name": "x", "count": 3}).status_code == 422
    assert client.post(A + "roosts", headers=h, json={"roost_code": "NOPE"}).status_code == 422


def test_strandings_birds_habitats(client):
    h = auth("wl_vet")
    assert client.post(A + "strandings", headers=h, json={"taxon_group": "cetacean", "condition_code": 3, "samples_taken": True, "partner_code": "FD"}).status_code == 200
    assert client.post(A + "strandings", headers=h, json={"taxon_group": "dugong", "condition_code": 1, "partner_code": "ZZ"}).status_code == 422
    assert client.post(A + "birds", headers=h, json={"site_code": "VW01", "species_name": "Garganey", "count": 120}).status_code == 200
    rows = client.get(A + "birds", headers=h).json()["rows"]
    assert rows[0]["season"] and "reporter" not in rows[0]
    assert client.post(A + "habitats", headers=h, json={"code": "HB09", "name": "Test patch", "area_ha": 3}).status_code == 200
    assert client.post(A + "habitats", headers=h, json={"code": "HB09", "name": "Test patch", "area_ha": 4, "condition": "good"}).status_code == 200
    hab = client.get(A + "habitats", headers=h).json()["rows"]
    assert len(hab) == 1 and hab[0]["area_ha"] == 4
    assert client.post(A + "habitats", headers=auth("wl_cit"), json={"code": "HB10", "name": "x"}).status_code == 403


def test_citizen_sees_own_only(client):
    mine = client.get(A + "reports", headers=auth("wl_cit")).json()["rows"]
    other = client.get(A + "reports", headers=auth("wl_cit2")).json()["rows"]
    allr = client.get(A + "reports", headers=auth("wl_vet")).json()["rows"]
    assert len(mine) == 2 and other == [] and len(allr) >= 4


def test_roles(client):
    assert client.get(A + "summary", headers=auth("wl_doc")).status_code == 200
    assert client.post(A + "reports", headers=auth("wl_doc"), json={"species_group": "bat", "count_dead": 1}).status_code == 403
    assert client.get(A + "summary").status_code == 401
    assert client.get(A + "darwincore.csv", headers=auth("wl_cit")).status_code == 403


def test_ward_counts_suppressed_for_non_pii(client):
    r = client.get(A + "summary", headers=auth("wl_vet")).json()
    small = [w for w in r["wards"] if w["ward_id"] in (7, 9)]
    assert small and all(w["reports"] is None for w in small)
    r = client.get(A + "summary", headers=auth("wl_admin")).json()
    assert all(w["reports"] is not None for w in r["wards"])


def test_darwin_core(client):
    r = client.get(A + "darwincore.csv", headers=auth("wl_vet"))
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and {"occurrenceID", "eventDate", "scientificName", "decimalLatitude", "decimalLongitude", "individualCount", "basisOfRecord"} <= set(rows[0])
    assert all(x["basisOfRecord"] == "HumanObservation" and x["occurrenceID"].startswith("oh-w3-wild:") for x in rows)
    roost = [x for x in rows if ":roost:" in x["occurrenceID"]]
    assert roost and roost[0]["dataGeneralizations"]
    demo = client.get(A + "darwincore.csv?demo=1", headers=auth("wl_vet")).text
    assert "Sample" in demo


def test_meta_placeholders(client):
    r = client.get(A + "meta", headers=auth("wl_vet")).json()
    assert r["placeholder"] and all(c["enabled"] is False and c["url"] == "" for c in r["connectors"])
