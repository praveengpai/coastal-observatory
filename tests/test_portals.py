"""Stakeholder portals (docs/PORTALS.md): pages, the per-role gate, the ward overview, the brain queries the preset
views run, and no names in what roles without names receive. Demo data: tools.seed_demo + public content + brain."""
import json
import os
import re
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import HouseholdPII, PersonPII  # noqa: E402
from app import ids, models as m  # noqa: E402
from tools import jobs, seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
PORTALS = {"magics": {"admin", "coordinator"}, "health": {"admin", "mo", "jphn", "doctor", "medcol"},
           "dso": {"admin", "dso"}, "nio": {"admin", "scientist"}, "ward": {"admin", "coordinator", "ward"}}
ROLES = ["admin", "coordinator", "scientist", "doctor", "asha", "ward", "jphn", "mo", "dso", "lab", "medcol"]
NO_NAME_ROLES = ["scientist", "dso", "ward", "lab"]
SINCE = (date.today() - timedelta(days=84)).isoformat()


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    db = SessionLocal()
    try:                    # one LSGI with two wards of its own (other test files use their own LSGI numbers)
        m.seed_districts(db)
        lsgi = m.GeoLsgi(district_code="07", lsgi_no="778", lsgi_type="gp", name_en="Portal Panchayat")
        db.add(lsgi)
        db.flush()
        for no in ("001", "002"):
            db.add(m.GeoWard(lsgi_id=lsgi.id, ward_no=no, name_en="", active=True))
        db.commit()
        jobs.run_epidemic(db, force_rank=True)
        out = jobs.run_brain(db, full=True)
        assert "error" not in out, out
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


_tokens = {}


def login(client, user):
    if user not in _tokens:
        r = client.post("/api/auth/login", json={"username": user, "password": PW})
        assert r.status_code == 200, r.text
        _tokens[user] = {"Authorization": f"Bearer {r.json()['token']}"}
    return _tokens[user]


# ------------------------------------------------------------------ pages and static files

def test_pages_are_served(client):
    for name in PORTALS:
        r = client.get(f"/portal/{name}")
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
        assert '<script src="/static/portal.js"></script>' in r.text and "/static/explorer.js" in r.text
    assert client.get("/portal").status_code == 200
    assert client.get("/portal/nosuch").status_code == 404
    for f in ("explorer.js", "explorer.css", "portal.js", "portal.css"):
        assert client.get(f"/static/{f}").status_code == 200


def test_no_inline_scripts_or_external_origins(client):
    html = client.get("/portal/nio").text
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) is None          # CSP script-src 'self'
    for f in ("portal.html", "portal.js", "explorer.js", "explorer.css", "portal.css"):
        text = client.get(f"/static/{f}").text
        assert not re.search(r"(src|href)=[\"']?https?://", text), f
        assert "fetch(\"http" not in text and "cdn" not in text.lower(), f
    assert "Content-Security-Policy" in client.get("/portal/dso").headers


def test_gate_per_role(client):
    for role in ROLES:
        h = login(client, role)
        me = client.get("/api/portal/me", headers=h)
        assert me.status_code == 200, (role, me.text)
        allowed = {p["name"] for p in me.json()["portals"]}
        assert allowed == {n for n, roles in PORTALS.items() if role in roles}, role
        for name, roles in PORTALS.items():
            r = client.get(f"/api/portal/{name}", headers=h)
            assert r.status_code == (200 if role in roles else 403), (role, name, r.status_code)
    assert client.get("/api/portal/nio").status_code == 401
    assert client.get("/api/portal/nosuch", headers=login(client, "admin")).status_code == 404


def test_home_per_role(client):
    homes = {r: client.get("/api/portal/me", headers=login(client, r)).json() for r in ROLES}
    assert homes["scientist"]["home_href"] == "/portal/nio"
    assert homes["dso"]["home_href"] == "/portal/dso"
    assert homes["mo"]["home_href"] == "/portal/health"
    assert homes["ward"]["home_href"] == "/portal/ward"
    assert homes["coordinator"]["home_href"] == "/portal/magics"
    assert homes["asha"]["home"] is None and homes["asha"]["home_href"] == "/"      # keeps the ASHA landing
    assert homes["dso"]["suppressed"] is True and homes["mo"]["suppressed"] is False


def test_dashboard_has_portal_link_and_redirect_option(client):
    js = client.get("/static/app.js").text
    assert "/api/portal/me" in js and "Portal: " in js and "obs_go_portal" in js
    assert "My wards at a glance" in js
    assert 'id="go-portal"' in client.get("/").text


# ------------------------------------------------------------------ preset queries per role

def q(client, role, spec):
    r = client.post("/api/brain/query", json=spec, headers=login(client, role))
    assert r.status_code == 200, (role, spec, r.text)
    return r.json()


def area(spec):
    """The portal's 'area' group-by: ward where there is one (query 1), else project site (query 2)."""
    f = spec.get("filters", [])
    rest = [g for g in spec["group_by"] if g != "area"]
    return ({**spec, "group_by": ["ward"] + rest, "filters": f + [{"dimension": "ward", "op": "exists"}]},
            {**spec, "group_by": ["site"] + rest, "filters": f + [{"dimension": "ward", "op": "eq", "value": None}]})


def test_presets_nio(client):
    for spec in area({"measures": [{"code": "water.unsafe", "agg": "share_true"}], "group_by": ["area", "month"]}):
        q(client, "scientist", spec)
    out = q(client, "scientist", area({"measures": [{"code": "water.unsafe", "agg": "share_true"}], "group_by": ["area", "month"]})[1])
    assert any(r["water.unsafe:share_true"] is not None for r in out["rows"])
    q(client, "scientist", {"measures": [{"code": "water.ecoli_cfu", "agg": "count"}],
                            "group_by": [{"code": "water.ecoli_cfu", "bins": [1, 10, 100, 1000]}]})
    bp = q(client, "scientist", {"measures": [{"code": "camp.bp_high", "agg": "share_true"}, {"code": "camp.sbp", "agg": "mean"}],
                                 "group_by": [{"code": "water.tds", "bins": [500, 1000]}]})
    assert bp["meta"]["suppression"]["applies"] is True
    q(client, "scientist", {"measures": [{"code": "illness.diarrhoea", "agg": "rate", "op": "true", "denominator": "hh.registered",
                                          "per": 1000}], "group_by": [{"code": "water.unsafe"}]})
    q(client, "scientist", {"measures": [{"code": "hh.registered", "agg": "count_entities"}], "group_by": ["site"],
                            "cohort": {"entity_type": "household", "all": [{"code": "water.unsafe", "op": "true"},
                                                                           {"code": "illness.diarrhoea", "op": "true", "days": 14}]}})
    q(client, "scientist", {"measures": [{"code": "weather.rain_mm", "agg": "sum"}], "group_by": ["week"], "date_from": SINCE})
    q(client, "scientist", {"measures": [{"code": "wash.has_toilet", "agg": "share_true"}], "group_by": ["site"]})


def test_presets_health_and_dso(client):
    for role in ("mo", "jphn", "doctor", "medcol", "dso"):
        q(client, role, {"measures": [{"code": "idsp.case", "agg": "count_entities"}], "group_by": ["week"], "date_from": SINCE})
    wb = {"measures": [{"code": "model.wb_expected", "agg": "sum"}, {"code": "model.wb_lower95", "agg": "sum"},
                       {"code": "model.wb_upper95", "agg": "sum"}, {"code": "model.wb_observed", "agg": "sum"},
                       {"code": "model.wb_exceed", "agg": "count", "op": "true"}], "group_by": ["site", "week"],
          "filters": [{"dimension": "ward", "op": "eq", "value": None}]}
    for role in ("mo", "dso"):
        out = q(client, role, wb)
        assert out["rows"] and all(m["experimental"] for m in out["meta"]["measures"])
    # model outputs are not for JPHN: the preset degrades (the catalog leaves the code out, the query is refused)
    cat = client.get("/api/brain/catalog", headers=login(client, "jphn")).json()
    assert not any(c["code"].startswith("model.") for c in cat["codes"])
    assert client.post("/api/brain/query", json=wb, headers=login(client, "jphn")).status_code == 403
    clin = q(client, "mo", {"measures": [{"code": "camp.bp_high", "agg": "share_true"},
                                         {"code": "camp.minicog", "agg": "share_true", "op": "le", "value": 2}],
                            "group_by": ["age_band"]})
    assert clin["rows"]
    q(client, "mo", {"measures": [{"code": "model.hh_risk_band", "agg": "count_entities"}], "group_by": ["value"]})
    for path in ("/api/epidemic/risk", "/api/epidemic/responses", "/api/brain/models"):
        assert client.get(path, headers=login(client, "dso")).status_code == 200, path


def test_presets_magics(client):
    for spec in area({"measures": [{"code": "hh.registered", "agg": "count_entities"}, {"code": "hh.located", "agg": "share_true"},
                                   {"code": "water.sampled", "agg": "count_entities"},
                                   {"code": "water.unsafe", "agg": "share_true", "latest_per_entity": True}], "group_by": ["area"]}):
        q(client, "coordinator", spec)
    q(client, "coordinator", {"measures": [{"code": "visit.done", "agg": "count"}], "group_by": ["site", "month"]})
    h = login(client, "coordinator")
    for path in ("/api/brain/status", "/api/brain/datasets", "/api/brain/keys", "/api/queues", "/api/loop",
                 "/api/station-import/camps", "/api/onboarding/asha"):
        assert client.get(path, headers=h).status_code == 200, path
    assert client.get("/api/brain/audit", headers=login(client, "admin")).status_code == 200
    assert client.get("/api/brain/audit", headers=h).status_code == 403       # the portal says "for administrators"


# ------------------------------------------------------------------ ward overview

def test_ward_overview_counts_and_suppression(client):
    from app.epidemic_models import EpiTask
    db = SessionLocal()
    try:                                     # two finished follow-ups in DC2 (the demo ward member's site)
        for i in range(2):
            db.add(EpiTask(source_key=f"portal-test-{i}", kind="followup", owner_role="asha", site_code="DC2",
                           title_en="Follow-up", status="done", due=date.today()))
        db.commit()
    finally:
        db.close()
    assert client.get("/api/portal/ward/overview", headers=login(client, "dso")).status_code == 403
    w = client.get("/api/portal/ward/overview", headers=login(client, "ward")).json()
    assert w["suppression"]["applies"] is True
    units = {u["site_code"]: u for u in w["units"]}
    assert set(units) <= {"DC1", "DC2"} and "DC2" in units                  # only the member's sites
    for u in w["units"]:
        fu = u["followups"]
        parts = [fu[k] for k in ("done", "not_done", "open", "overdue")]
        assert all(v is None or v == 0 or v >= 5 for v in parts)
        if any(v is None for v in parts):                                     # no total next to a hidden part
            assert fu["total"] is None and fu["completion"] is None and fu["suppressed"]
    dc2 = units["DC2"]["followups"]
    db = SessionLocal()
    try:
        done = db.query(EpiTask).filter_by(kind="followup", site_code="DC2", status="done").count()
    finally:
        db.close()
    assert done >= 2 and (dc2["done"] == done if done >= 5 else dc2["done"] is None and dc2["total"] is None)
    c = client.get("/api/portal/ward/overview", headers=login(client, "coordinator")).json()      # names role: no hiding
    cdc2 = next(u for u in c["units"] if u["site_code"] == "DC2")["followups"]
    assert cdc2["done"] == done and cdc2["total"] is not None and not cdc2["suppressed"]
    assert any(u["kind"] == "ward" for u in c["units"])                    # LSGI view lists wards too


# ------------------------------------------------------------------ no names for roles without names

def test_no_names_in_portal_responses(client):
    db = SessionLocal()
    try:
        secrets = {x for (x,) in db.query(PersonPII.name) if x and len(x) > 4}
        secrets |= {x for (x,) in db.query(HouseholdPII.head_name) if x and len(x) > 4}
        secrets |= {x for (x,) in db.query(PersonPII.phone) if x and len(x) >= 8}
    finally:
        db.close()
    assert secrets, "demo data should hold names"
    specs = [{"measures": [{"code": "hh.registered", "agg": "count_entities"}], "group_by": ["site", "value"]},
             {"measures": [{"code": "water.unsafe", "agg": "share_true"}], "group_by": ["ward", "month"]},
             {"measures": [{"code": "illness.report", "agg": "count_entities"}], "group_by": ["site", "value"]}]
    for role in NO_NAME_ROLES:
        h = login(client, role)
        bodies = [client.get("/api/portal/me", headers=h).text, client.get("/api/brain/catalog", headers=h).text]
        for name in PORTALS:
            bodies.append(client.get(f"/api/portal/{name}", headers=h).text)
        bodies.append(client.get("/api/portal/ward/overview", headers=h).text)
        for spec in specs:
            r = client.post("/api/brain/query", json=spec, headers=h)
            if r.status_code == 200:
                bodies.append(r.text)
        if role == "dso":
            bodies += [client.get(p, headers=h).text for p in ("/api/epidemic/risk", "/api/epidemic/responses", "/api/brain/models")]
        blob = "\n".join(bodies)
        leaked = [s for s in secrets if s in blob]
        assert not leaked, (role, leaked[:3])


def test_small_cells_hidden_for_no_name_roles(client):
    spec = {"measures": [{"code": "illness.report", "agg": "count_entities"}], "group_by": ["site", "month"]}
    sci = q(client, "scientist", spec)
    for r in sci["rows"]:
        v = r["illness.report:count_entities"]
        assert v is None or v >= 5
        if v is None:
            assert "illness.report:count_entities" in r["suppressed"]
    coord = q(client, "coordinator", spec)
    assert any(0 < (r["illness.report:count_entities"] or 0) < 5 for r in coord["rows"]) or not sci["meta"]["suppression"]["any_suppressed"]


# ------------------------------------------------------------------ household history

def test_household_me_has_dated_advice(client):
    from app import otp
    from app.models import Advisory
    code = ids.make_household(7, 778, 1, 1)
    db = SessionLocal()
    try:
        db.add(Advisory(rule_key="portal-test-adv", site_code="DMA", hh_id=code, kind="water", text_en="Boil water please.",
                        text_ml="വെള്ളം തിളപ്പിക്കുക.", status="sent"))
        db.commit()
    finally:
        db.close()
    tok = otp.make_household_token(code, "")["token"]
    me = client.get(f"/api/public/h/{code}/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200, me.text
    adv = me.json()["advisories"]
    assert adv and adv[0]["on"] and adv[0]["text_en"] == "Boil water please."
    assert "historyView" in client.get("/static/h.js").text
    json.dumps(me.json())          # plain JSON for the page
