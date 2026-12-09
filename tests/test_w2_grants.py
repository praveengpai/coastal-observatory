"""Per-surveyor field permissions: larval surveys and market inspections (docs/W2_GRANTS.md)."""
import os
import tempfile
from datetime import date

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_grants.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.security import SURVEYOR_PATHS, hash_password, make_token  # noqa: E402
from app.wave2 import grants  # noqa: E402

USERS = [("g_admin", "admin"), ("g_coord", "coordinator"), ("g_surv1", "surveyor"), ("g_surv2", "surveyor"),
         ("g_asha", "asha")]
TODAY = date.today().isoformat()


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(m.GeoWard(id=971, lsgi_id=97, ward_no="1", name_en="Gward", active=False))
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


SURVEY = {"ward_id": 971, "survey_date": TODAY, "houses_inspected": 30, "houses_positive": 3,
          "containers_wet": 20, "containers_positive": 4}


def test_surveyor_blocked_without_grant(client):
    assert client.post("/api/oh/vector/survey", headers=auth("g_surv1"), json=[SURVEY]).status_code == 403
    assert client.get("/api/w2/market/summary", headers=auth("g_surv1")).status_code == 403
    assert client.get("/api/me", headers=auth("g_surv1")).status_code == 200


def test_only_managers_grant(client):
    assert client.put("/api/w2/grants/g_surv1/larval_survey", headers=auth("g_asha"), json={"on": True}).status_code == 403
    assert client.put("/api/w2/grants/g_surv1/larval_survey", headers=auth("g_surv1"), json={"on": True}).status_code == 403
    assert client.put("/api/w2/grants/g_asha/larval_survey", headers=auth("g_admin"), json={"on": True}).status_code == 404
    assert client.put("/api/w2/grants/g_surv1/fly_to_moon", headers=auth("g_admin"), json={"on": True}).status_code == 404


def test_larval_grant_opens_vector_only_for_that_person(client):
    r = client.put("/api/w2/grants/g_surv1/larval_survey", headers=auth("g_coord"), json={"on": True})
    assert r.status_code == 200 and r.json()["capabilities"] == ["larval_survey"]
    ok = client.post("/api/oh/vector/survey", headers=auth("g_surv1"), json=[SURVEY])
    assert ok.status_code == 200 and ok.json()["ok"] == 1, ok.text
    assert client.get("/api/oh/vector/summary", headers=auth("g_surv1")).status_code == 200
    assert client.get("/api/oh/vector/cases", headers=auth("g_surv1")).status_code == 403       # no case line data
    assert client.post("/api/oh/vector/run", headers=auth("g_surv1")).status_code == 403
    assert client.get("/api/w2/market/summary", headers=auth("g_surv1")).status_code == 403     # other capability
    assert client.post("/api/oh/vector/survey", headers=auth("g_surv2"), json=[SURVEY]).status_code == 403
    mine = client.get("/api/w2/grants/mine", headers=auth("g_surv1")).json()
    assert [c["key"] for c in mine["capabilities"]] == ["larval_survey"]


def test_market_grant_and_withdraw(client):
    client.put("/api/w2/grants/g_surv2/market_inspection", headers=auth("g_admin"), json={"on": True})
    assert client.get("/api/w2/market/summary", headers=auth("g_surv2")).status_code == 200
    reg = client.post("/api/w2/market/facilities", headers=auth("g_surv2"),
                      json={"subtype": "poultry_shop", "name": "Grant test shop", "area": "KOCHI"})
    assert reg.status_code == 200, reg.text
    ins = client.post("/api/w2/market/inspections", headers=auth("g_surv2"),
                      json={"facility_code": reg.json()["code"], "inspected_on": TODAY,
                            "answers": {"hygiene_floor": "ok", "hygiene_surfaces": "ok"}})
    assert ins.status_code == 200, ins.text
    client.put("/api/w2/grants/g_surv2/market_inspection", headers=auth("g_admin"), json={"on": False})
    assert client.get("/api/w2/market/summary", headers=auth("g_surv2")).status_code == 403


def _paths(routes) -> set:
    out = set()
    for r in routes:
        sub = getattr(r, "original_router", None)          # newer FastAPI wraps included routers
        out |= _paths(sub.routes) if sub is not None else {getattr(r, "path", None)}
    return out


def test_listing_and_capability_paths_exist(client):
    j = client.get("/api/w2/grants", headers=auth("g_admin")).json()
    by = {s["username"]: s["capabilities"] for s in j["surveyors"]}
    assert by["g_surv1"] == ["larval_survey"] and by["g_surv2"] == [] and "g_asha" not in by
    routes = _paths(app.router.routes)
    for cap in grants.CAPABILITIES.values():
        assert cap["paths"] <= routes, cap["paths"] - routes
        assert not (cap["paths"] & SURVEYOR_PATHS)
