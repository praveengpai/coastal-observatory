"""Wave 1 One Health core API (app/ext_oh_core.py, docs/WAVE1_ONE_HEALTH.md): the home page is served, the catalogue
counts match the master plan (46 modules), config exposes placeholders without secrets, places are seeded from
partners.json and role-gated, signals raised through common.raise_signal are counted and deduplicated, citizens
cannot see the signal summary, and common.suppress hides counts of 1-4 from roles without names."""
import os
import re
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_core.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.common import raise_signal, suppress  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

# (username, role, sites). "visitor" is deliberately not in security.ROLES: every defined role is in the
# /api/oh/places allow-list, so the 403 case needs a role that the list does not name.
USERS = [("oh_admin", "admin", "*"), ("oh_lab", "lab", "*"), ("oh_citizen", "citizen", "*"),
         ("oh_visitor", "visitor", "*")]
KEY = "oh-test-vibrio-cc-vyp"


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role, sites in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites=sites, password_hash=hash_password("test-password-1")))
    s.commit()
    s.close()
    return TestClient(app)


def auth(username: str, role: str, sites: str = "*") -> dict:
    """Bearer header for a user; make_token only reads username, role and sites."""
    return {"Authorization": "Bearer " + make_token(m.User(username=username, role=role, sites=sites))}


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_keys(v)


def test_home_page_is_served_without_inline_script(client):
    r = client.get("/oh")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    html = r.text
    assert 'id="oh-root"' in html and 'id="oh-cards"' in html and 'id="oh-pillars"' in html
    assert 'href="/static/oh/tokens.css"' in html
    assert "/static/oh_home.js" in html
    # CSP script-src 'self': no inline script blocks and no inline event handlers
    assert re.search(r"<script(?![^>]*\bsrc=)", html) is None
    assert re.search(r"\son[a-z]+\s*=", html) is None


def test_catalogue_requires_login_and_counts_match_master_plan(client):
    assert client.get("/api/oh/catalogue").status_code == 401
    r = client.get("/api/oh/catalogue", headers=auth("oh_admin", "admin"))
    assert r.status_code == 200
    body = r.json()
    assert len(body["modules"]) == 47                      # 46 master-plan modules + E11 biodiversity register
    assert len({x["code"] for x in body["modules"]}) == 47
    assert body["summary"]["total"] == 47
    assert body["summary"]["by_status"] == {"live": 7, "pilot": 5, "wave1": 20, "wave2": 11, "wave3": 4}
    assert set(body["pillar_colours"]) == {"human", "animal", "environment", "onehealth"}


def test_config_lists_placeholders_and_no_secret_values(client):
    assert client.get("/api/oh/config").status_code == 401
    r = client.get("/api/oh/config", headers=auth("oh_admin", "admin"))
    assert r.status_code == 200
    body = r.json()
    assert "vet_partner" in body["placeholders"]
    assert body["test_list"] and all("code" in t and "label" in t for t in body["test_list"])
    # the token environment variable name may be named elsewhere, but no key may hold a token value
    assert not [k for k in _walk_keys(body) if "token" in k.lower()]
    assert "Bearer" not in r.text


def test_places_seeded_and_role_gated(client):
    h = auth("oh_lab", "lab")
    r = client.get("/api/oh/places", headers=h)
    assert r.status_code == 200
    body = r.json()
    codes = {s["code"] for s in body["sites"]}
    assert {"CST-VYP-01", "CST-ART-01", "CST-KOC-01"} <= codes
    assert all(s["kind"] == "coastal_station" for s in body["sites"] if s["code"].startswith("CST-"))
    assert "VET-01" in {f["code"] for f in body["facilities"]}
    only = client.get("/api/oh/places?kind=coastal_station", headers=h).json()["sites"]
    assert only and all(s["kind"] == "coastal_station" for s in only)

    assert client.get("/api/oh/places").status_code == 401
    assert client.get("/api/oh/places", headers=auth("oh_visitor", "visitor")).status_code == 403


def test_signal_summary_counts_and_dedups_raised_signal(client):
    h = auth("oh_admin", "admin")
    before = client.get("/api/oh/signals/summary", headers=h).json()
    s = SessionLocal()
    raise_signal(s, source_module="E4", dedup_key=KEY, pillar="environment", kind="vibrio_watch",
                 title_en="Vibrio watch at Vypin coast (test)", severity="watch", oh_site_code="CC-VYP")
    s.commit()
    after = client.get("/api/oh/signals/summary", headers=h).json()
    assert after["open"] == before["open"] + 1
    assert after["by_pillar"].get("environment", 0) == before["by_pillar"].get("environment", 0) + 1

    # the same (source_module, dedup_key) updates the open signal instead of adding another
    raise_signal(s, source_module="E4", dedup_key=KEY, pillar="environment", kind="vibrio_watch",
                 title_en="Vibrio watch at Vypin coast (test, again)", severity="watch", oh_site_code="CC-VYP")
    s.commit()
    rows = s.query(OhSignal).filter_by(source_module="E4", dedup_key=KEY).all()
    s.close()
    assert len(rows) == 1
    again = client.get("/api/oh/signals/summary", headers=h).json()
    assert again["open"] == after["open"]


def test_signal_summary_denied_to_citizen(client):
    assert client.get("/api/oh/signals/summary", headers=auth("oh_citizen", "citizen")).status_code == 403
    assert client.get("/api/oh/signals/summary").status_code == 401


def test_suppress_hides_small_counts_from_roles_without_names():
    assert suppress(3, False) is None
    assert suppress(3, True) == 3
    assert suppress(7, False) == 7
    assert suppress(0, False) == 0
    assert suppress(None, False) is None
