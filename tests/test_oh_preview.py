"""Module preview system: 46 specs, APIs, page (docs/WAVE3_BRIEF.md)."""
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_preview.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import catalogue, previews  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

CODES = [x["code"] for x in catalogue.MODULES]


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    s.merge(m.User(username="pv_user", full_name="pv", role="scientist", sites="*", password_hash=hash_password("test-password-1")))
    s.commit()
    tok = make_token(s.get(m.User, "pv_user"))
    s.close()
    c = TestClient(app)
    c.headers["Authorization"] = "Bearer " + tok
    return c


def test_46_codes_have_complete_specs():
    assert len(CODES) == 46 and set(CODES) == set(previews.SPECS)
    for code, s in previews.SPECS.items():
        assert s["code"] == code and len(s["purpose"]) > 80, code
        assert s["users"] and s["standards"] and s["done_when"] and s["wave_label"], code
        assert 4 <= len(s["planned_tools"]) <= 6, code
        assert s["sources"] and all("name" in x and isinstance(x["tbc"], bool) for x in s["sources"]), code
        assert 3 <= len(s["metrics"]) <= 4 and all(c["label"] and str(c["value"]) for c in s["metrics"]), code
        assert len(s["trend"]["points"]) == 12 and s["trend"]["unit"], code


def test_sample_table_columns_match_rows():
    for code, s in previews.SPECS.items():
        t = s["table"]
        assert 5 <= len(t["rows"]) <= 8, code
        assert all(len(r) == len(t["columns"]) for r in t["rows"]), code


def test_api_ok_for_every_code(client):
    lst = client.get("/api/oh/previews")
    assert lst.status_code == 200 and [x["code"] for x in lst.json()["previews"]] == CODES
    for code in CODES:
        r = client.get(f"/api/oh/preview/{code}")
        assert r.status_code == 200, code
        j = r.json()
        assert j["sample_data"] and j["module"]["code"] == code and j["spec"]["code"] == code
        assert client.get(f"/oh/preview/{code}").status_code == 200


def test_live_modules_have_a_real_page(client):
    for code in ("H1", "H2", "H3", "H4", "H5", "E2", "X1", "X5", "X8", "X2", "X12"):
        assert client.get(f"/api/oh/preview/{code}").json()["open_href"], code
    assert client.get("/api/oh/preview/E1").json()["open_href"] == "/oh/env"
    # Wave 2 (merged alongside) gives H7 its own page; every catalogue module now opens a real page or a preview
    assert client.get("/api/oh/preview/H7").json()["open_href"] == "/oh/vector"


def test_unknown_code_and_auth(client):
    assert client.get("/api/oh/preview/Z99").status_code == 404
    assert client.get("/oh/preview/Z99").status_code == 404
    assert TestClient(app).get("/api/oh/preview/H7").status_code in (401, 403)
    assert TestClient(app).get("/api/oh/previews").status_code in (401, 403)
