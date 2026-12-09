"""Wave 2 E6 ward climate and H8 climate-sensitive illness (docs/W2_CLIMATE.md)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_climate.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import climate  # noqa: E402
from app.wave2.climate_tables import (ClimateCase, ClimateHazard, ClimateObs, HeatAlertDraft,  # noqa: E402
                                      SalinityReading, WaterlogReport)

TODAY = date.today()
USERS = [("cl_admin", "admin"), ("cl_sci", "scientist"), ("cl_doc", "doctor"), ("cl_asha", "asha"), ("cl_ward", "ward"),
         ("cl_dso", "dso"), ("cl_lab", "lab"), ("cl_cit", "citizen"), ("cl_vet", "vet")]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(BrainDataset(key="w2_climate", label_en="w2 climate", entity_type="sample", id_column="id", columns=[], roles=""))
    s.commit()
    yield s
    s.close()


@pytest.fixture(scope="module")
def wards(db):
    """Own wards under a private lsgi_id; removed at the end because test modules may share one sqlite file."""
    ids = []
    for no in ("1", "2", "3"):
        w = db.query(m.GeoWard).filter_by(lsgi_id=91000, ward_no=no).first()
        if w is None:
            w = m.GeoWard(lsgi_id=91000, ward_no=no, name_en=f"Climate ward {no}", name_ml=f"വാർഡ് {no}", active=True)
            db.add(w)
            db.flush()
        ids.append(w.id)
    db.commit()
    yield ids
    for t in (ClimateHazard, ClimateCase, HeatAlertDraft, ClimateObs, WaterlogReport, SalinityReading):
        db.query(t).delete()
    db.query(OhSignal).filter(OhSignal.source_module.in_(("E6", "H8"))).delete(synchronize_session=False)
    db.query(m.GeoWard).filter(m.GeoWard.id.in_(ids)).delete(synchronize_session=False)
    db.commit()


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


def test_tables_create_and_placeholders(db):
    from app.wave2 import config
    for t in ("w2_climate_obs", "w2_climate_waterlog", "w2_climate_salinity", "w2_climate_hazard", "w2_climate_case", "w2_climate_draft"):
        assert t in m.Base.metadata.tables
    assert "heat_thresholds" in config.placeholders("climate") and "npcch_export" in config.placeholders("climate")


def test_heat_index_formula():
    assert climate.heat_index_c(35, 70) == pytest.approx(49.0, abs=1.5)    # 95 F at 70% RH: NWS chart about 124 F (51 C)
    assert climate.heat_index_c(None, 70) is None
    assert climate.heat_index_c(25, 40) < 27                                 # simple branch, near air temperature
    assert climate.heat_index_c(37, 80) > 50


def test_heat_wave_rule():
    d = date(2026, 4, 15)        # normal 33.0
    assert climate.heat_wave(36.9, d) is None                 # below the 37 C coastal floor
    assert climate.heat_wave(37.0, d) is None                 # departure 4.0 < 4.5
    assert climate.heat_wave(37.6, d) == "heat_wave"
    assert climate.heat_wave(39.6, d) == "severe"


def test_score_levels_and_compound():
    d = date(2026, 12, 9)
    lvl, drv, hi, hw = climate.score_ward({"tmax_c": 30, "rh_pct": 60, "rain_mm": 0, "tide_m": 0}, d, 0, [], None)
    assert lvl == "normal" and not drv
    lvl, *_ = climate.score_ward({"rain_mm": 120}, d, 120, [], None)
    assert lvl == "warning"
    lvl, *_ = climate.score_ward({"rain_mm": 210}, d, 210, [], None)
    assert lvl == "alert"
    lvl, drv, *_ = climate.score_ward({"rain_mm": 70, "tide_m": 1.05}, d, 70, [], (600, "manual"))
    assert lvl == "warning" and any(x["factor"] == "compound" for x in drv)     # three watch drivers
    lvl, *_ = climate.score_ward({}, d, None, [], (2100, "manual"))
    assert lvl == "alert"


def test_push_csv_and_roles(client, db, wards):
    w = wards[0]
    row = {"ward_id": w, "day": TODAY.isoformat(), "rain_mm": 130, "tmax_c": 38.5, "rh_pct": 75, "tide_m": 0.5}
    assert client.post("/api/oh/climate/obs", json=[row]).status_code == 401
    assert client.post("/api/oh/climate/obs", json=[row], headers=auth("cl_asha")).status_code == 403
    r = client.post("/api/oh/climate/obs", json=[row, {"ward_id": 99999, "day": TODAY.isoformat(), "rain_mm": 1},
                                                  {"ward_id": w, "day": "bad", "rain_mm": 1}], headers=auth("cl_sci"))
    assert r.json()["ok"] == 1 and r.json()["rejected"] == 2
    _r, plain = connectors.make_key(db, "IMD test", "ingest", ["w2_climate"], "cl_admin")
    r = client.post("/api/oh/climate/obs", json=[{**row, "ward_id": wards[1], "rain_mm": 5, "tmax_c": 30}], headers={"X-API-Key": plain})
    assert r.json()["ok"] == 1
    csv_text = f"ward_id,day,rain_mm,tmax_c,rh_pct\n{wards[2]},{TODAY.isoformat()},2,31,60\n"
    assert client.post("/api/oh/climate/obs/csv", files={"file": ("o.csv", csv_text, "text/csv")}, headers=auth("cl_admin")).json()["ok"] == 1


def test_waterlog_salinity_and_hazard_run(client, db, wards):
    w = wards[0]
    assert client.post("/api/oh/climate/waterlogging", json={"ward_id": w, "depth_cm": 40, "days": 3, "kind": "both"}, headers=auth("cl_ward")).status_code == 200
    assert client.post("/api/oh/climate/waterlogging", json={"ward_id": w, "depth_cm": 40}, headers=auth("cl_lab")).status_code == 403
    assert client.post("/api/oh/climate/waterlogging", json={"ward_id": w, "depth_cm": -1}, headers=auth("cl_asha")).status_code == 422
    r = client.post("/api/oh/climate/salinity", json=[{"ward_id": w, "day": TODAY.isoformat(), "conductivity_us_cm": 3500}], headers=auth("cl_lab"))
    assert r.json()["ok"] == 1                                            # 3500 * 0.64 = 2240 TDS
    assert client.post("/api/oh/climate/run", headers=auth("cl_doc")).status_code == 403
    out = client.post("/api/oh/climate/run", headers=auth("cl_admin")).json()
    assert out["wards"] >= 3
    db.expire_all()
    h = db.query(ClimateHazard).filter_by(ward_id=w, day=TODAY).one()
    assert h.level == "alert" and h.heat_index_c and h.heat_index_c > 38
    factors = {d["factor"] for d in h.drivers}
    assert {"heat", "rain", "waterlogging", "tide", "salinity", "compound"} <= factors
    sig = db.query(OhSignal).filter_by(source_module="E6", dedup_key=f"hazard:{w}:{TODAY.isoformat()}").one()
    assert sig.severity == "alert" and sig.pillar == "environment" and sig.ward_id == w
    client.post("/api/oh/climate/run", headers=auth("cl_admin"))              # idempotent
    assert db.query(OhSignal).filter_by(source_module="E6", dedup_key=f"hazard:{w}:{TODAY.isoformat()}").count() == 1
    assert db.query(ClimateHazard).filter_by(ward_id=w, day=TODAY).count() == 1
    d = db.query(HeatAlertDraft).filter_by(ward_id=w, day=TODAY).one()
    assert d.status == "draft" and "Heat alert" in d.text_en and "ചൂട്" in d.text_ml
    low = db.query(ClimateHazard).filter_by(ward_id=wards[2], day=TODAY).one()
    assert low.level == "normal"


def test_summary_trend_drafts(client):
    s = client.get("/api/oh/climate/summary", headers=auth("cl_dso")).json()
    assert s["cards"]["warning_plus"] >= 1 and s["placeholder"] is True and s["wards"][0]["level"] == "alert"
    assert client.get("/api/oh/climate/summary", headers=auth("cl_cit")).status_code == 403
    assert client.get("/api/oh/climate/summary", headers=auth("cl_vet")).status_code == 200
    t = client.get("/api/oh/climate/trend", headers=auth("cl_dso")).json()
    assert t and t[-1]["heat_index_c"] > 38
    assert client.get("/api/oh/climate/drafts", headers=auth("cl_admin")).json()[0]["status"] == "draft"
    assert client.get("/api/oh/climate/drafts", headers=auth("cl_asha")).status_code == 403
    assert client.get("/oh/climate").status_code == 200


def test_h8_case_links_heat_index_and_signals(client, db, wards):
    w = wards[0]
    r = client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "onset_on": TODAY.isoformat(), "category": "heat_stroke",
                    "certainty": "suspected", "facility": "Taluk hospital", "patient_name": "Test Person", "age_years": 61}, headers=auth("cl_doc"))
    assert r.status_code == 200, r.text
    assert r.json()["hi_onset_c"] > 38
    db.expire_all()
    sig = db.query(OhSignal).filter_by(source_module="H8", dedup_key=f"case:{r.json()['id']}").one()
    assert sig.severity == "alert" and sig.pillar == "human"
    r2 = client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "onset_on": TODAY.isoformat(), "category": "heat_death"}, headers=auth("cl_admin"))
    assert db.get(ClimateCase, r2.json()["id"]).outcome == "died"
    assert client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "category": "heat_stroke", "onset_on": TODAY.isoformat()}, headers=auth("cl_ward")).status_code == 403
    assert client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "category": "nonsense", "onset_on": TODAY.isoformat()}, headers=auth("cl_doc")).status_code == 422
    assert client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "category": "drowning", "onset_on": TODAY.isoformat()}, headers=auth("cl_asha")).status_code == 200
    assert db.query(OhSignal).filter_by(source_module="H8", severity="warning", ward_id=w).count() >= 1


def test_clusters_and_skin_signals(client, db, wards):
    w = wards[1]
    for _ in range(3):
        client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "onset_on": TODAY.isoformat(), "category": "skin_infection"}, headers=auth("cl_doc"))
    db.expire_all()
    sig = db.query(OhSignal).filter(OhSignal.source_module == "H8", OhSignal.dedup_key.like(f"skin:{w}:%")).one()
    assert sig.severity == "watch"
    for _ in range(2):
        client.post("/api/oh/climate/h8/cases", json={"ward_id": w, "onset_on": TODAY.isoformat(), "category": "skin_infection"}, headers=auth("cl_doc"))
    db.expire_all()
    assert db.query(OhSignal).filter(OhSignal.source_module == "H8", OhSignal.dedup_key.like(f"skin:{w}:%")).one().severity == "warning"


def test_line_list_pii_and_suppression(client, wards):
    pii = client.get("/api/oh/climate/h8/cases", headers=auth("cl_doc")).json()
    assert pii["pii"] is True and any(r["patient_name"] == "Test Person" for r in pii["rows"])
    nopii = client.get("/api/oh/climate/h8/cases", headers=auth("cl_dso")).json()
    assert nopii["pii"] is False and all("patient_name" not in r for r in nopii["rows"])
    assert all(r["count"] is None or r["count"] >= 5 for r in nopii["rows"])        # small cells hidden
    assert client.get("/api/oh/climate/h8/cases", headers=auth("cl_cit")).status_code == 403
    wk = client.get("/api/oh/climate/h8/weekly", headers=auth("cl_dso")).json()
    assert wk and all(r["total"] is None or r["total"] >= 5 for r in wk)
    wk_pii = client.get("/api/oh/climate/h8/weekly", headers=auth("cl_doc")).json()
    assert sum(r["total"] for r in wk_pii) >= 7


def test_csv_templates_and_bulk(client, wards):
    for n in ("w2_climate_obs", "w2_climate_salinity", "w2_climate_waterlog", "w2_climate_cases"):
        r = client.get(f"/api/oh/climate/template/{n}.csv", headers=auth("cl_dso"))
        assert r.status_code == 200 and "ward_id" in r.text
    txt = f"ward_id,onset_on,category,certainty,outcome\n{wards[2]},{TODAY.isoformat()},snake_bite,confirmed,admitted\n{wards[2]},{TODAY.isoformat()},bogus,,\n"
    r = client.post("/api/oh/climate/h8/cases/csv", files={"file": ("c.csv", txt, "text/csv")}, headers=auth("cl_asha"))
    assert r.json()["ok"] == 1 and r.json()["rejected"] == 1
    assert client.post("/api/oh/climate/h8/cases/csv", files={"file": ("c.csv", txt, "text/csv")}, headers=auth("cl_lab")).status_code == 403


def test_npcch_export_placeholder_format(client):
    r = client.get("/api/oh/climate/h8/export.csv", headers=auth("cl_dso"))
    assert r.status_code == 200 and r.headers["x-format-placeholder"] == "true" and "PLACEHOLDER" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("date,district,facility,heat_stroke_suspected")
    assert any("Taluk hospital" in ln for ln in lines[1:])
    assert "Test Person" not in r.text
    assert client.get("/api/oh/climate/h8/export.csv", headers=auth("cl_asha")).status_code == 403


def test_run_jobs_idempotent(db):
    a = climate.run_jobs(db)
    b = climate.run_jobs(db)
    assert a["wards"] == b["wards"] and a["imd"] == {"enabled": False}
