"""E5 vector surveillance and H7 vector-borne case linkage (docs/W2_VECTOR.md)."""
import base64
import io
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_vector.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import vector  # noqa: E402
from app.wave2.vector_tables import VectorRisk, VectorSurvey  # noqa: E402

TODAY = date.today()
USERS = [("v_admin", "admin"), ("v_asha", "asha"), ("v_dso", "dso"), ("v_cit", "citizen"), ("v_vet", "vet")]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    for i in (901, 902, 903):
        s.merge(m.GeoWard(id=i, lsgi_id=1, ward_no=str(i - 900), name_en=f"Vward {i}", active=False))
    for n in range(1, 4):
        s.merge(m.Household(hh_id=f"VH{n}", current_ward_id=902))
        s.merge(m.IdspCase(id=9000 + n, site_code="T", hh_id=f"VH{n}", syndrome="fever", suspect="dengue", status="verified",
                           first_source="idsp", onset=TODAY - timedelta(days=n), first_reported=TODAY - timedelta(days=n)))
    s.merge(m.IdspCase(id=9100, site_code="T", hh_id="VH1", syndrome="fever", suspect="dengue", status="unverified",
                       first_source="idsp", onset=TODAY))
    for k in ("w2_vector", "other_ds"):
        s.merge(BrainDataset(key=k, label_en=k, entity_type="s", id_column="id", columns=[], roles=""))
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


def row(ward=901, houses=50, hpos=10, wet=40, cpos=12, cid=None, day=None):
    return {"ward_id": ward, "survey_date": (day or TODAY).isoformat(), "houses_inspected": houses, "houses_positive": hpos,
            "containers_wet": wet, "containers_positive": cpos, "client_id": cid}


def test_index_maths():
    assert vector.indices(50, 10, 40, 12) == {"hi": 20.0, "ci": 30.0, "bi": 24.0}
    assert vector.indices(0, 0, 0, 0) == {"hi": None, "ci": None, "bi": None}
    assert vector.larval_level(vector.indices(50, 10, 40, 12), 50)[0] == "alert"      # HI 20 and CI 30
    assert vector.larval_level(vector.indices(10, 5, 5, 5), 10)[0] == "normal"        # under min_houses
    assert vector.case_level("dengue", 1) == "watch" and vector.case_level("dengue", 2) == "warning"
    assert vector.case_level("dengue", 4) == "alert" and vector.case_level("je", 1) == "warning"


def test_record_survey_and_validation(client, db):
    r = client.post("/api/oh/vector/survey", headers=auth("v_asha"), json=[
        row(cid="SRV-TEST-0001"), row(cid="SRV-TEST-0001"), row(hpos=60), row(wet=3, cpos=5), row(ward=5555),
        {"ward_id": 901, "survey_date": TODAY.isoformat(), "houses_inspected": 40, "houses_positive": 4,
         "containers": [{"type": "tyre", "wet": 5, "positive": 2}, {"type": "drum_tank", "wet": 10, "positive": 1}]}])
    j = r.json()
    assert j["ok"] == 2 and j["duplicates"] == 1 and j["rejected"] == 3, j
    db.expire_all()
    s = db.query(VectorSurvey).filter(VectorSurvey.houses_inspected == 40).one()
    assert (s.containers_wet, s.containers_positive) == (15, 3) and s.by_type["tyre"]["positive"] == 2


def test_csv_and_template(client, db):
    t = open("templates/csv/w2_vector_larval.csv", encoding="utf-8").read()
    t = t.replace("1,2026-12-01", f"901,{TODAY - timedelta(days=40)}").replace("\n2,2026-12-02", f"\n902,{TODAY - timedelta(days=40)}")
    r = client.post("/api/oh/vector/survey/csv", headers=auth("v_asha"), files={"file": ("t.csv", io.BytesIO(t.encode()))})
    assert r.json()["ok"] == 2, r.json()
    assert client.get("/api/oh/vector/template.csv", headers=auth("v_asha")).status_code == 200


def test_risk_signals_and_case_link(client, db):
    run = client.post("/api/oh/vector/run", headers=auth("v_admin"))
    assert run.status_code == 200
    db.expire_all()
    risk = {r.ward_id: r for r in db.query(VectorRisk).filter_by(day=TODAY)}
    assert risk[902].case_level == "warning" and risk[902].cases_4w == 3     # 3 verified dengue; unverified not counted
    assert risk[901].larval_level in ("warning", "alert") and len(risk[901].drivers) <= 3
    mods = {(s.source_module, s.pillar) for s in db.query(OhSignal)}
    assert ("H7", "human") in mods and ("E5", "environment") in mods
    n = db.query(OhSignal).count()
    client.post("/api/oh/vector/run", headers=auth("v_admin"))
    db.expire_all()
    assert db.query(OhSignal).count() == n                                   # idempotent


def test_summary_suppression_and_roles(client):
    a = client.get("/api/oh/vector/summary", headers=auth("v_asha")).json()
    d = client.get("/api/oh/vector/summary", headers=auth("v_dso")).json()
    w_a = next(w for w in a["wards"] if w["ward_id"] == 902)
    w_d = next(w for w in d["wards"] if w["ward_id"] == 902)
    assert w_a["cases_4w"] == 3 and w_d["cases_4w"] is None                  # 1-4 hidden without names
    assert any(x["factor"] == "cases_dengue" and x["value"] is None for x in w_d["drivers"])
    assert a["cards"]["wards_surveyed"] >= 2 and a["cards"]["bi_median"] is not None
    cs = client.get("/api/oh/vector/cases", headers=auth("v_dso")).json()
    assert all(c["cases"] is None for c in cs if c["ward_id"] == 902)
    assert client.get("/api/oh/vector/summary", headers=auth("v_cit")).status_code == 403
    assert client.post("/api/oh/vector/survey", headers=auth("v_dso"), json=row()).status_code == 403
    assert client.post("/api/oh/vector/run", headers=auth("v_asha")).status_code == 403
    assert client.get("/api/oh/vector/summary").status_code == 401


def test_report_with_photo_and_traps(client):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "green").save(buf, "PNG")
    b = {"ward_id": 901, "container_type": "tyre", "lat": 9.9, "lon": 76.2, "client_id": "RPT-TEST-0001",
         "photo_b64": base64.b64encode(buf.getvalue()).decode()}
    r = client.post("/api/oh/vector/report", headers=auth("v_asha"), json=b).json()
    assert r["ok"] and r["photo"]
    assert client.post("/api/oh/vector/report", headers=auth("v_asha"), json=b).json()["duplicate"] is True
    img = client.get(f"/api/oh/vector/report/{r['id']}/photo", headers=auth("v_dso"))
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    assert client.post("/api/oh/vector/report", headers=auth("v_asha"), json={**b, "client_id": None, "photo_b64": "AAAA"}).status_code == 415
    t = client.post("/api/oh/vector/traps", headers=auth("v_asha"), json=[
        {"ward_id": 901, "site_label": "S1", "trap_date": TODAY.isoformat(), "trap_type": "bg_sentinel", "trap_nights": 2,
         "species": "aedes_aegypti", "count": 9}, {"ward_id": 901, "trap_date": "x", "species": "bad"}]).json()
    assert t["ok"] == 1 and t["rejected"] == 1
    tr = client.get("/api/oh/vector/traps", headers=auth("v_dso")).json()
    assert tr[0]["per_trap_night"] == 4.5


def test_key_push_and_playbooks(client, db):
    _, plain = connectors.make_key(db, "vector partner", "ingest", ["w2_vector"], "v_admin")
    assert client.post("/api/oh/vector/survey", headers={"X-API-Key": plain}, json=row(ward=903, cid="SRV-KEY-0001")).json()["ok"] == 1
    _, other = connectors.make_key(db, "other", "ingest", ["other_ds"], "v_admin")
    assert client.post("/api/oh/vector/survey", headers={"X-API-Key": other}, json=row()).status_code == 403
    pb = client.get("/api/oh/vector/playbooks", headers=auth("v_dso")).json()
    assert {p["key"] for p in pb["playbooks"]} == {"source_reduction", "fogging_request", "fever_survey"}
    assert all(p["approved_by"] is None for p in pb["playbooks"])
    assert client.get("/oh/vector").status_code == 200
