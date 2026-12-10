"""Risk map (docs/RISK_MAP.md): layers, privacy tiers by role, insights, page and CSP."""
import math
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_geo_map.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import ext_analysis  # noqa: E402
from app import models as m  # noqa: E402
from app.analysis import demo, geomap, reports, stats  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.ext_geo_map import tier_for  # noqa: E402
from app.ext_survey_answers import SurveyAnswer, SurveyState  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("gm_admin", "admin"), ("gm_sci", "scientist"), ("gm_ward", "ward"), ("gm_surv", "surveyor"),
         ("gm_asha", "asha")]
WARD_A = [f"KL07888000{i:05d}" for i in range(1, 7)]    # 6 houses: enough for rates in the aggregate view
WARD_B = [f"KL07888001{i:05d}" for i in range(1, 3)]    # 2 houses: rates suppressed in the aggregate view
STATE = {}


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    lsgi = m.GeoLsgi(district_code=s.query(m.GeoDistrict).first().code, lsgi_no="902", lsgi_type="gp",
                     name_en="Map Test GP")
    s.add(lsgi)
    s.flush()
    wa = m.GeoWard(lsgi_id=lsgi.id, ward_no="1", name_en="Shore")
    wb = m.GeoWard(lsgi_id=lsgi.id, ward_no="2", name_en="Canal")
    s.add_all([wa, wb])
    s.flush()
    STATE.update(wa=wa.id, wb=wb.id)
    now = datetime(2026, 12, 9, 10, 0)
    for i, hh in enumerate(WARD_A + WARD_B):
        in_a = hh in WARD_A
        lat, lon = (10.10 + i * 0.0007, 76.20 + (i % 3) * 0.0006) if in_a else (10.12 + i * 0.0005, 76.23)
        s.merge(m.Household(hh_id=hh, lat=lat, lon=lon, current_ward_id=(wa if in_a else wb).id,
                            code_scheme="kl", status="active"))
        ill = in_a and i < 4
        a = {"consent": "yes", "members_total": 4, "drinking_source": ["open_well"],
             "septic_distance": "lt5" if i % 2 == 0 else "gt10", "house_flooded": "monsoon" if ill else "never",
             "drinking_treatment": ["none"] if i % 2 == 0 else ["boiling"], "has_toilet": "yes",
             "ill_2wk": "yes" if ill else "no", "ill_symptoms": ["fever"] if ill else [],
             "head_name": "SECRET NAME", "phone": "9999999999"}
        for k, v in a.items():
            s.merge(SurveyAnswer(hh_id=hh, field=k, value=v, answered_at=now, answered_by="team1", source="web"))
        s.merge(SurveyState(hh_id=hh, mode="full", consent="yes", last_visit_at=now, last_visit_by="team1"))
    # one tested positive sample, one awaiting the lab, the rest not sampled
    s.merge(m.WaterSample(sample_id="W260880001", bottle_code="W260880001", hh_id=WARD_A[0], collected_on=date(2026, 12, 9),
                          tds=640, source="open_well"))
    s.add(m.LabResult(sample_id="W260880001", method="nio_lab", positive=True, ecoli_cfu=150, tested_on=date(2026, 12, 10)))
    s.merge(m.WaterSample(sample_id="W260880002", bottle_code="W260880002", hh_id=WARD_A[1], collected_on=date(2026, 12, 9),
                          source="open_well"))
    s.merge(m.Camp(camp_id="C-07-261213-9", name="Map test camp", camp_date=date(2026, 12, 13), ward_id=wa.id))
    s.commit()
    ext_analysis._cache.clear()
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


def get(client, user, extra=""):
    q = f"/api/geo/map?ward={STATE['wa']},{STATE['wb']}{extra}"
    return client.get(q, headers=auth(user))


# ------------------------------------------------------------------ pure functions

def test_jitter_is_stable_and_within_the_donut():
    for k in ("a", "b", "KL0700000000001", "x" * 20):
        la, lo = geomap.jitter(k, 10.1, 76.2, "secret")
        d = stats.haversine_km(10.1, 76.2, la, lo) * 1000
        assert 95 <= d <= 305
        assert geomap.jitter(k, 10.1, 76.2, "secret") == (la, lo)
    assert geomap.jitter("a", 10.1, 76.2, "secret") != geomap.jitter("a", 10.1, 76.2, "other")


def test_area_polygon_surrounds_points():
    pts = [(10.0, 76.0), (10.01, 76.0), (10.0, 76.01), (10.005, 76.005)]
    hull = geomap.convex_hull(pts)
    assert len(hull) == 3                                     # interior point dropped
    poly = geomap.area_polygon(pts)
    lats, lons = [p[0] for p in poly], [p[1] for p in poly]
    assert min(lats) < 10.0 and max(lats) > 10.01 and min(lons) < 76.0 and max(lons) > 76.01
    circle = geomap.area_polygon([(10.0, 76.0)])
    assert len(circle) == 16
    r = stats.haversine_km(10.0, 76.0, *circle[0]) * 1000
    assert math.isclose(r, geomap.HULL_PAD_M, rel_tol=0.05)
    assert geomap.area_polygon([]) == []


def test_household_values():
    r = {"ecoli_pos": True, "ecoli_high": True, "ill_2wk": True, "septic_lt10": True, "flooded": False,
         "treat_any": False, "sampled": True, "tested": True, "ecoli_risk": "high"}
    e = geomap.enrich([r])[0]
    assert e["score"] == 90.0 and e["level"] == "alert"
    assert e["exposures"] == ["septic_lt10", "no_treatment"] and e["exposed_any"] is True
    assert e["water_status"] == "high"
    blank = geomap.enrich([{}])[0]
    assert blank["score"] is None and blank["level"] is None and blank["exposed_any"] is None
    assert blank["water_status"] == "not_sampled"
    assert geomap.water_status({"sampled": True, "tested": False}) == "awaiting_lab"


def test_demo_build_all_tiers():
    rows = reports.derive([dict(r) for r in demo.demo_frame()])
    exact = geomap.build(rows, "exact", "s", "fever")
    jit = geomap.build(rows, "jitter", "s", "fever")
    agg = geomap.build(rows, "aggregate", "s", "fever")
    assert len(exact["households"]) == 160 and exact["households"][0]["id"] == "DEMO-0001"
    assert all(p["id"].startswith("p") for p in jit["households"])
    assert agg["households"] == []
    assert len(exact["wards"]) == 16 and all(len(w["polygon"]) >= 3 for w in exact["wards"])
    assert exact["clusters"]["cells"] and exact["clusters"]["label"].startswith("Fever")
    assert exact["insights"] and exact["bounds"]
    with pytest.raises(ValueError):
        geomap.build(rows, "secret-tier", "s")
    with pytest.raises(ValueError):
        geomap.clusters(rows, "not_an_outcome", "exact")


def test_tiers_by_role():
    assert tier_for("admin") == "exact" and tier_for("asha") == "exact"
    assert tier_for("scientist") == "jitter" and tier_for("dso") == "jitter"
    assert tier_for("ward") == "aggregate"
    assert tier_for("admin", "aggregate") == "aggregate"        # may ask for coarser
    assert tier_for("ward", "exact") == "aggregate"             # never finer
    assert tier_for("scientist", "exact") == "jitter"


# ------------------------------------------------------------------ API

def test_roles(client):
    assert client.get("/api/geo/map").status_code == 401
    assert get(client, "gm_surv").status_code == 403
    assert get(client, "gm_asha").status_code == 200
    assert client.get("/map").status_code == 200


def test_exact_view(client):
    d = get(client, "gm_admin").json()
    assert d["tier"] == "exact" and d["n"] == 8 and d["located"] == 8 and d["demo"] is False
    pts = {p["id"]: p for p in d["households"]}
    assert set(pts) == set(WARD_A + WARD_B)
    first = pts[WARD_A[0]]
    assert first["lat"] == pytest.approx(10.10) and first["water"] == "high" and first["ecoli_cfu"] == 150
    assert pts[WARD_A[1]]["water"] == "awaiting_lab" and pts[WARD_A[5]]["water"] == "not_sampled"
    assert first["ill_2wk"] and first["fever"] and "septic_lt10" in first["exposures"]
    assert "SECRET NAME" not in str(d) and "9999999999" not in str(d)
    wards = {w["ward_id"]: w for w in d["wards"]}
    assert wards[STATE["wa"]]["n"] == 6 and wards[STATE["wa"]]["ill_n"] == 4 and wards[STATE["wa"]]["awaiting_lab"] == 1
    assert len(wards[STATE["wa"]]["polygon"]) >= 3
    camps = d["context"]["camps"]
    assert camps and camps[0]["name"] == "Map test camp" and camps[0]["approx"]
    texts = " ".join(i["text"] for i in d["insights"])
    assert "waiting for lab results" in texts and "septic tank" in texts


def test_jitter_view_hides_codes_and_moves_points(client):
    d = get(client, "gm_sci").json()
    assert d["tier"] == "jitter"
    assert not any(p["id"].startswith("KL") for p in d["households"])
    assert "KL07888" not in str(d)
    exact = {(round(p["lat"], 5), round(p["lon"], 5)) for p in get(client, "gm_admin").json()["households"]}
    for p in d["households"]:
        assert (p["lat"], p["lon"]) not in exact
        assert "ecoli_cfu" not in p and "tds" not in p
    again = get(client, "gm_sci").json()
    assert [(p["lat"], p["lon"]) for p in again["households"]] == [(p["lat"], p["lon"]) for p in d["households"]]


def test_aggregate_view_suppresses_small_areas(client):
    d = get(client, "gm_ward").json()
    assert d["tier"] == "aggregate" and d["households"] == []
    wards = {w["ward_id"]: w for w in d["wards"]}
    assert wards[STATE["wb"]].get("suppressed") and wards[STATE["wb"]]["ill_pct"] is None
    assert wards[STATE["wb"]]["score"] is None
    assert not wards[STATE["wa"]].get("suppressed") and wards[STATE["wa"]]["ill_pct"] is not None
    for c in d["clusters"]["cells"]:
        if c["n"] < geomap.MIN_CELL:
            assert c["rate"] is None and c["k"] is None
    # an admin can present the aggregate view (coarser), a ward member cannot ask for more
    assert get(client, "gm_admin", "&view=aggregate").json()["households"] == []
    assert get(client, "gm_ward", "&view=exact").json()["tier"] == "aggregate"


def test_cluster_choice_and_demo(client):
    d = get(client, "gm_admin", "&cluster=septic_lt10").json()
    assert d["clusters"]["outcome"] == "septic_lt10"
    assert get(client, "gm_admin", "&cluster=nope").status_code == 422
    demo_d = client.get("/api/geo/map?demo=1", headers=auth("gm_sci")).json()
    assert demo_d["demo"] and demo_d["n"] == 160 and len(demo_d["wards"]) == 16


def test_csp_allows_only_the_tile_host(client):
    csp = client.get("/map").headers["Content-Security-Policy"]
    assert "img-src 'self' data: https://tile.openstreetmap.org;" in csp
    assert "script-src 'self';" in csp
