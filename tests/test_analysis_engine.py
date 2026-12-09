"""Survey and water analysis engine (docs/ANALYSIS_ENGINE.md): frame from real tables, filters, reports, roles."""
import os
import tempfile
from datetime import date, datetime

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_analysis.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import ext_analysis  # noqa: E402
from app import models as m  # noqa: E402
from app.analysis import dataset, demo, reports  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.ext_survey_answers import SurveyAnswer, SurveyState  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("an_admin", "admin"), ("an_sci", "scientist"), ("an_doc", "doctor"), ("an_asha", "asha"),
         ("an_surv", "surveyor")]
HH = ["KL0799900000011", "KL0799900000022", "KL0799900000033"]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    lsgi = m.GeoLsgi(district_code=s.query(m.GeoDistrict).first().code, lsgi_no="901", lsgi_type="gp",
                     name_en="Analysis Test GP")
    s.add(lsgi)
    s.flush()
    w1 = m.GeoWard(lsgi_id=lsgi.id, ward_no="1", name_en="Beach")
    w2 = m.GeoWard(lsgi_id=lsgi.id, ward_no="2", name_en="Canal")
    s.add_all([w1, w2])
    s.flush()
    now = datetime(2026, 12, 9, 10, 0)
    answers = [
        # well, septic < 10 m, flooded, ill with diarrhoea; PII present but must never reach the frame
        {"consent": "yes", "members_total": 4, "n_under5": 1, "n_over60": 0, "drinking_source": ["open_well"],
         "well_protected": "partly", "drinking_treatment": ["none"], "septic_distance": "lt5", "house_flooded": "monsoon",
         "has_toilet": "yes", "ill_2wk": "yes", "ill_count": 2, "ill_symptoms": ["diarrhoea", "fever"],
         "workdays_lost": 5, "head_name": "SECRET NAME", "phone": "9999999999"},
        {"consent": "yes", "members_total": 3, "drinking_source": ["municipal"], "drinking_treatment": ["boiling"],
         "septic_distance": "gt10", "house_flooded": "never", "has_toilet": "yes", "ill_2wk": "no"},
        {"consent": "no", "members_total": 2, "drinking_source": ["borewell"]},       # refused: never analysed
    ]
    for i, (hh, a) in enumerate(zip(HH, answers)):
        s.merge(m.Household(hh_id=hh, lat=10.1 + i / 1000, lon=76.2, current_ward_id=(w1 if i == 0 else w2).id,
                            code_scheme="kl", status="active"))
        for k, v in a.items():
            s.merge(SurveyAnswer(hh_id=hh, field=k, value=v, answered_at=now, answered_by="team1", source="web"))
        s.merge(SurveyState(hh_id=hh, mode="full", consent=a["consent"], last_visit_at=now, last_visit_by="team1"))
    s.merge(m.WaterSample(sample_id="W260090001", bottle_code="W260090001", collected_on=date(2026, 12, 9), tds=820,
                          source="open_well"))
    s.add(m.SampleLink(sample_id="W260090001", hh_id=HH[0], method="scan"))
    s.merge(m.WaterSample(sample_id="W260090002", bottle_code="W260090002", hh_id=HH[1], collected_on=date(2026, 12, 9),
                          tds=210, source="piped"))
    s.add(m.LabResult(sample_id="W260090001", method="nio_lab", positive=True, ecoli_cfu=240, coliform_cfu=900,
                      vibrio="v_cholerae", amr_note="ESBL E. coli detected", tested_on=date(2026, 12, 10)))
    s.add(m.LabResult(sample_id="W260090002", method="aquadip", positive=False, tested_on=date(2026, 12, 10)))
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


def test_frame_from_real_tables(db):
    rows = {r["hh"]: r for r in dataset.build_frame(db)}
    assert HH[2] not in rows                                  # consent = no
    a, b = rows[HH[0]], rows[HH[1]]
    assert a["ward"] == "1 · Beach" and a["lsgi"] == "Analysis Test GP" and a["collector"] == "team1"
    assert a["src_primary"] == "open_well" and a["src_well"] and a["well_unprotected"] and a["treat_any"] is False
    assert a["septic_lt10"] and a["septic_lt5"] and a["flooded"] and a["ill_2wk"] and a["diarrhoea"]
    assert a["workdays_lost"] == 5 and a["ill_count"] == 2
    assert a["sampled"] and a["tested"] and a["ecoli_pos"] and a["ecoli_risk"] == "high"
    assert a["vibrio_pos"] and a["esbl"] and a["contaminated"] and a["tds_band"] == "permissible"
    assert b["boils"] and b["septic_lt10"] is False and b["ill_2wk"] is False and b["workdays_lost"] == 0
    assert b["ecoli_pos"] is False and b["ecoli_risk"] == "none" and b["sample_source"] == "municipal"
    assert set(a) == set(dataset.COLUMNS)


def test_no_pii_in_frame_or_csv(db, client):
    flat = str(dataset.build_frame(db))
    assert "SECRET NAME" not in flat and "9999999999" not in flat
    r = client.get("/api/analysis/records.csv", headers=auth("an_sci"))
    assert r.status_code == 200 and "SECRET NAME" not in r.text and HH[0] in r.text


def test_roles(client):
    assert client.get("/api/analysis/overview", headers=auth("an_asha")).status_code == 403
    assert client.get("/api/analysis/overview", headers=auth("an_surv")).status_code == 403
    assert client.get("/api/analysis/overview", headers=auth("an_doc")).status_code == 200
    assert client.get("/api/analysis/records.csv", headers=auth("an_doc")).status_code == 403
    assert client.get("/api/analysis/overview").status_code == 401
    assert client.get("/analysis").status_code == 200


def test_real_overview_and_filters(client):
    o = client.get("/api/analysis/overview", headers=auth("an_sci")).json()
    assert o["n"] == 2 and o["demo"] is False and o["coverage"]["tested"] == 2
    card = {c["key"]: c for c in o["cards"]}
    assert card["ecoli_pos"]["value"] == 50.0 and card["ecoli_pos"]["n"] == 2
    assert any("Only 2 households" in w for w in o["warnings"])
    f = client.get("/api/analysis/overview?source=open_well", headers=auth("an_sci")).json()
    assert f["n"] == 1
    assert client.get("/api/analysis/overview?ill=no", headers=auth("an_sci")).json()["n"] == 1
    assert client.get("/api/analysis/overview?from=2027-01-01", headers=auth("an_sci")).json()["n"] == 0
    meta = client.get("/api/analysis/meta", headers=auth("an_sci")).json()
    assert meta["real_n"] == 2 and meta["suggest_demo"] is True and meta["can_export"] is True
    assert len(meta["filters"]["wards"]) == 2


def test_demo_reports(client):
    h = auth("an_sci")
    o = client.get("/api/analysis/overview?demo=1", headers=h).json()
    assert o["demo"] and o["n"] == 160
    w = client.get("/api/analysis/wards?demo=1", headers=h).json()
    assert len(w["rows"]) == 16 and all(r["level"] in ("normal", "watch", "warning", "alert") for r in w["rows"])
    a = client.get("/api/analysis/associations?demo=1&outcome=ill_2wk", headers=h).json()
    top = {r["exposure"]: r for r in a["rows"]}
    assert top["ecoli_pos"]["or"] > 2 and top["ecoli_pos"]["p"] < 0.05       # planted signal
    assert client.get("/api/analysis/associations?demo=1&outcome=members", headers=h).status_code == 422
    for path in ("water", "quality", "trend?outcome=ill_2wk", "hotspots?outcome=ecoli_pos",
                 "hotspots?outcome=ecoli_pos&unit=grid", "crosstab?row=ward&col=ecoli_risk"):
        sep = "&" if "?" in path else "?"
        assert client.get(f"/api/analysis/{path}{sep}demo=1", headers=h).status_code == 200, path


def test_model_endpoint(client):
    h = auth("an_sci")
    r = client.post("/api/analysis/model", headers=h, json={
        "outcome": "ecoli_pos", "predictors": ["septic_lt10", "flooded", "src_well"], "family": "logistic",
        "firth": True, "filters": {"demo": "1"}}).json()
    assert r["fitted"] and r["firth"] and r["terms"][1]["effect_name"] == "OR"
    assert r["terms"][1]["label"].startswith("Septic tank")
    p = client.post("/api/analysis/model", headers=h, json={
        "outcome": "workdays_lost", "predictors": ["ecoli_pos"], "family": "poisson", "filters": {"demo": "1"}}).json()
    assert p["fitted"] and p["terms"][1]["effect_name"] == "IRR"
    tiny = client.post("/api/analysis/model", headers=h, json={
        "outcome": "ecoli_pos", "predictors": ["septic_lt10", "flooded"], "family": "logistic"}).json()
    assert tiny["fitted"] is False and tiny["reason"]                      # two real households
    bad = client.post("/api/analysis/model", headers=h, json={"outcome": "ecoli_pos", "predictors": []})
    assert bad.status_code == 422


def test_demo_frame_is_deterministic_and_complete():
    a, b = demo.demo_frame(), demo.demo_frame()
    assert a == b and len(a) == 160
    assert all(set(r) == set(dataset.COLUMNS) for r in a)
    rows = reports.derive([dict(r) for r in a])
    assert reports.apply_filters(rows, {"ward": "3,4"}) and all(r["ward_id"] in (3, 4)
                                                                for r in reports.apply_filters(rows, {"ward": "3,4"}))
