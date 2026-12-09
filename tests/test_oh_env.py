"""E1 NIO results intake, E3 coastal observations, E4 Vibrio / HAB index (docs/OH_ENV.md)."""
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_env.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors, engine, query, registry  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import env  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.onehealth.env_tables import OhEnvIntake, OhEnvObs, VibrioIndex  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

BOTTLE, BOTTLE2, BOTTLE3 = "W260000109", "W260000236", "W260000317"
USERS = [("env_admin", "admin"), ("env_sci", "scientist"), ("env_lab", "lab"), ("env_asha", "asha"),
         ("env_cit", "citizen"), ("env_dso", "dso")]
TODAY = date.today()


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(BrainDataset(key="oh_env", label_en="oh env", entity_type="sample", id_column="id", columns=[], roles=""))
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


@pytest.fixture(scope="module")
def key(db):
    row, plain = connectors.make_key(db, "NIO test partner", "ingest", ["oh_env"], "env_admin")
    return plain


def obs(site, parameter, value, when=None, source="nio_station"):
    return {"oh_site_code": site, "observed_at": (when or datetime.utcnow() - timedelta(hours=3)).isoformat(),
            "parameter": parameter, "value": value, "source": source}


# ------------------------------------------------------------------ E1

def test_push_with_key_writes_existing_tables(client, db, key):
    r = client.post("/api/oh/env/nio/results", headers={"X-API-Key": key}, json=[
        {"sample_id": BOTTLE, "test_code": "ecoli_cfu", "value": 150, "tested_on": TODAY.isoformat()},
        {"sample_id": BOTTLE, "test_code": "coliform_cfu", "value": 900, "tested_on": TODAY.isoformat()},
        {"sample_id": BOTTLE2, "test_code": "ecoli_cfu", "value": 0}])
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 3 and r.json()["rejected"] == 0
    db.expire_all()
    lab = db.query(m.LabResult).filter_by(sample_id=BOTTLE, method="nio_lab").one()
    assert lab.ecoli_cfu == 150 and lab.coliform_cfu == 900 and lab.positive is True
    assert db.query(m.LabResult).filter_by(sample_id=BOTTLE2).one().positive is False
    assert db.get(m.WaterSample, BOTTLE) is not None
    log = db.query(OhEnvIntake).order_by(OhEnvIntake.id.desc()).first()
    assert log.channel == "push" and log.rows_ok == 3


def test_push_as_user_and_wide_row(client, db):
    r = client.post("/api/oh/env/nio/results", headers=auth("env_lab"),
                    json=[{"sample_id": BOTTLE3, "method": "nio_lab", "ecoli_cfu": "20", "vibrio": "detected"}])
    assert r.json()["ok"] == 1
    db.expire_all()
    assert db.query(m.LabResult).filter_by(sample_id=BOTTLE3).one().vibrio == "detected"


def test_unknown_test_and_bad_rows_rejected(client, db, key):
    r = client.post("/api/oh/env/nio/results", headers={"X-API-Key": key}, json=[
        {"sample_id": BOTTLE, "test_code": "unobtainium", "value": 1},
        {"sample_id": "W123", "test_code": "ecoli_cfu", "value": 1},
        {"sample_id": BOTTLE, "test_code": "chlorophyll_a", "value": 1},
        {"sample_id": BOTTLE, "test_code": "ecoli_cfu", "value": "abc"},
        {"sample_id": BOTTLE2, "test_code": "coliform_cfu", "value": 5}])
    j = r.json()
    assert j["ok"] == 1 and j["rejected"] == 4
    reasons = " | ".join(e["reason"] for e in j["errors"])
    assert "unknown test code 'unobtainium'" in reasons and "not a valid bottle code" in reasons
    assert "not a household-water test" in reasons


def test_auth_and_roles(client, key):
    row = [{"sample_id": BOTTLE, "test_code": "ecoli_cfu", "value": 1}]
    assert client.post("/api/oh/env/nio/results", json=row).status_code == 401
    assert client.post("/api/oh/env/nio/results", headers={"X-API-Key": "obk_wrong"}, json=row).status_code == 401
    assert client.post("/api/oh/env/nio/results", headers=auth("env_asha"), json=row).status_code == 403
    assert client.post("/api/oh/env/nio/results", headers=auth("env_cit"), json=row).status_code == 403
    assert client.post("/api/oh/env/obs", headers=auth("env_asha"), json=[]).status_code == 403


def test_key_without_scope_refused(client, db):
    db.merge(BrainDataset(key="other_ds", label_en="x", entity_type="sample", id_column="id", columns=[], roles=""))
    db.commit()
    _row, plain = connectors.make_key(db, "Other", "ingest", ["other_ds"], "env_admin")
    assert client.post("/api/oh/env/nio/results", headers={"X-API-Key": plain}, json=[]).status_code == 403


def test_ecoli_signal_once_per_bottle(client, db, key):
    for _ in range(2):
        client.post("/api/oh/env/nio/results", headers={"X-API-Key": key},
                    json=[{"sample_id": BOTTLE, "test_code": "ecoli_cfu", "value": 200}])
    db.expire_all()
    sigs = db.query(OhSignal).filter_by(source_module="E1", dedup_key=f"ecoli:{BOTTLE}").all()
    assert len(sigs) == 1 and sigs[0].pillar == "environment" and sigs[0].severity == "alert"      # >= 100 CFU/100 mL
    # IS 10500: E. coli not detectable (0) raises nothing; any detectable E. coli is a warning
    client.post("/api/oh/env/nio/results", headers={"X-API-Key": key},
                json=[{"sample_id": BOTTLE2, "test_code": "ecoli_cfu", "value": 0}])
    db.expire_all()
    assert db.query(OhSignal).filter_by(source_module="E1", dedup_key=f"ecoli:{BOTTLE2}").count() == 0
    client.post("/api/oh/env/nio/results", headers={"X-API-Key": key},
                json=[{"sample_id": BOTTLE2, "test_code": "ecoli_cfu", "value": 1}])
    db.expire_all()
    assert db.query(OhSignal).filter_by(source_module="E1", dedup_key=f"ecoli:{BOTTLE2}").one().severity == "warning"


def test_csv_upload_results(client, db):
    csv_text = "sample_id,test_code,value\n%s,coliform_cfu,10\nW000,ecoli_cfu,1\n" % BOTTLE2
    r = client.post("/api/oh/env/nio/results/csv", headers=auth("env_sci"), files={"file": ("r.csv", csv_text, "text/csv")})
    assert r.json()["ok"] == 1 and r.json()["rejected"] == 1
    assert client.post("/api/oh/env/nio/results/csv", headers=auth("env_asha"),
                       files={"file": ("r.csv", csv_text, "text/csv")}).status_code == 403


def test_drop_folder(db, monkeypatch, tmp_path):
    monkeypatch.setenv("OBS_NIO_DROP_DIR", str(tmp_path))
    (tmp_path / "batch1.csv").write_text(f"sample_id,test_code,value\n{BOTTLE3},coliform_cfu,33\n{BOTTLE3},nope,1\n")
    res = env.process_drop_folder(db)
    assert res["files"] == 1 and res["ok"] == 1 and res["rejected"] == 1
    assert not (tmp_path / "batch1.csv").exists() and len(list((tmp_path / "done").glob("*batch1.csv"))) == 1
    assert env.process_drop_folder(db)["files"] == 0
    assert db.query(OhEnvIntake).filter_by(channel="drop").count() == 1


def test_poller_disabled_and_mocked(db, monkeypatch):
    assert "skipped" in env.poll_nio_api(db)
    monkeypatch.setattr(env.config, "nio", lambda: {"results_api": {"enabled": True, "url": "https://example.invalid/r",
                                                                     "token_env": "OBS_TEST_TOK"}})
    monkeypatch.setenv("OBS_TEST_TOK", "t")
    seen = {}

    class R:
        def raise_for_status(self): pass
        def json(self): return {"results": [{"sample_id": BOTTLE3, "test_code": "ecoli_cfu", "value": 1}]}

    def fake_get(url, headers=None, timeout=None):
        seen.update(url=url, headers=headers, timeout=timeout)
        return R()
    monkeypatch.setattr(env.requests, "get", fake_get)
    res = env.poll_nio_api(db)
    assert res["ok"] == 1 and seen["timeout"] and seen["headers"]["Authorization"] == "Bearer t"
    assert db.query(OhEnvIntake).filter_by(channel="api").count() == 1


# ------------------------------------------------------------------ E3

def test_obs_push_unique_and_qc(client, db, key):
    when = datetime(2026, 12, 1, 9, 0)
    rows = [obs("CST-VYP-01", "temp_c", 29.5, when), obs("CST-VYP-01", "temp_c", 30.1, when),
            obs("CST-VYP-01", "temp_c", 60, when), obs("NOPE", "temp_c", 29, when),
            obs("CST-VYP-01", "ph", 11.5, when), obs("CST-VYP-01", "bogus", 1, when)]
    r = client.post("/api/oh/env/obs", headers={"X-API-Key": key}, json=rows).json()
    assert r["ok"] == 3 and r["rejected"] == 3
    db.expire_all()
    t = db.query(OhEnvObs).filter_by(oh_site_code="CST-VYP-01", parameter="temp_c").all()
    assert len(t) == 1 and t[0].value == 30.1 and t[0].cell_code == "CC-VYP"          # upsert, not duplicate
    assert db.query(OhEnvObs).filter_by(parameter="ph").one().qc == "suspect"


def test_obs_csv_and_satellite_csv(client, db):
    csv_text = "oh_site_code,observed_at,parameter,value,source\nCST-ART-01,2026-12-02T08:00,salinity_psu,18,nio_station\n"
    assert client.post("/api/oh/env/obs/csv", headers=auth("env_sci"), files={"file": ("o.csv", csv_text, "text/csv")}).json()["ok"] == 1
    sat = "date,site,sst_c,chlorophyll_mg_m3\n2026-12-02,CC-ART,29.1,4.2\n"
    r = client.post("/api/oh/env/obs/satellite/csv", headers=auth("env_lab"), files={"file": ("s.csv", sat, "text/csv")}).json()
    assert r["ok"] == 2
    assert db.query(OhEnvObs).filter_by(source="satellite").count() == 2
    assert "skipped" in env.fetch_satellite(db)


def test_results_row_with_coastal_site_goes_to_obs(client, db, key):
    r = client.post("/api/oh/env/nio/results", headers={"X-API-Key": key}, json=[
        {"oh_site_code": "CST-KOC-01", "test_code": "v_cholerae", "value": "detected",
         "tested_on": (datetime.utcnow() - timedelta(days=1)).isoformat()}]).json()
    assert r["ok"] == 1
    o = db.query(OhEnvObs).filter_by(parameter="v_cholerae").one()
    assert o.value == 1 and o.source == "nio_lab" and o.cell_code == "CC-KOC"


# ------------------------------------------------------------------ E4

def test_index_high_sst_mid_salinity_with_detection(db, monkeypatch):
    monkeypatch.setattr(env, "_rain", lambda *a, **k: None)         # "no rain data" regardless of Weather rows other files left
    d = TODAY
    now = datetime.combine(d, datetime.min.time()) + timedelta(hours=8)
    for site, p, v in (("CST-VYP-01", "temp_c", 30.5), ("CST-VYP-01", "salinity_psu", 15), ("CST-VYP-01", "chlorophyll_mg_m3", 12)):
        env.put_obs(db, site, now, p, v, "nio_station")
    env.put_obs(db, "CST-VYP-01", now, "v_parahaemolyticus", "detected", "nio_lab")
    db.commit()
    rows = {r.cell_code: r for r in env.compute_index(db, d)}
    db.commit()
    v = rows["CC-VYP"]
    assert v.level in ("warning", "alert") and v.score >= 75 - 1
    assert v.hab_level == "warning"                                  # chlorophyll 12 mg/m3
    facs = {x["factor"]: x for x in v.drivers}
    assert facs["sst_c"]["points"] == 30 and facs["salinity_psu"]["points"] == 20 and "detected_v_parahaemolyticus" in facs
    assert facs["confidence"]["value"] < 1.0                         # no rain data


def test_index_missing_data_lowers_confidence_and_does_not_crash(db):
    rows = {r.cell_code: r for r in env.compute_index(db, TODAY - timedelta(days=200))}
    assert all(r.level == "normal" and r.score == 0 for r in rows.values())
    conf = [x for x in rows["CC-ART"].drivers if x["factor"] == "confidence"][0]
    assert conf["value"] == 0 and set(conf["missing"]) >= {"sst", "salinity", "chlorophyll", "rain"}
    full = {r.cell_code: r for r in env.compute_index(db, TODAY)}["CC-VYP"]
    assert [x for x in full.drivers if x["factor"] == "confidence"][0]["value"] > conf["value"]


def test_cholera_overrides_upward(db):
    day = TODAY - timedelta(days=30)
    when = datetime.combine(day, datetime.min.time()) + timedelta(hours=9)
    env.put_obs(db, "CST-KOC-01", when, "v_cholerae", 1, "nio_lab")
    r = {x.cell_code: x for x in env.compute_index(db, day)}["CC-KOC"]
    assert r.level == "alert" and r.score >= 75


def test_signal_once_per_cell_day(db):
    env.compute_index(db, TODAY)
    env.compute_index(db, TODAY)
    db.commit()
    sigs = db.query(OhSignal).filter_by(source_module="E4", dedup_key=f"vibrio_risk:CC-VYP:{TODAY.isoformat()}").all()
    assert len(sigs) == 1 and sigs[0].severity in ("warning", "alert") and sigs[0].title_ml
    assert db.query(OhSignal).filter_by(source_module="E4", dedup_key=f"vibrio_risk:CC-ART:{TODAY.isoformat()}").count() == 0
    assert db.query(VibrioIndex).filter_by(cell_code="CC-VYP", day=TODAY).count() == 1


def test_rain_adds_points(db):
    day = TODAY - timedelta(days=60)
    for i in range(3):
        db.merge(m.Weather(day=day - timedelta(days=i), rain_mm=40))
    db.commit()
    r = {x.cell_code: x for x in env.compute_index(db, day)}["CC-ART"]
    assert {d["factor"]: d for d in r.drivers}[f"rain_{env.RAIN_DAYS}d_mm"]["points"] == 10


def test_run_daily(db):
    res = env.run_daily(db)
    assert res["cells"] == 3 and "CC-VYP" in res["warning_or_above"]


# ------------------------------------------------------------------ API, roles, brain

def test_summary_and_page_roles(client):
    r = client.get("/api/oh/env/summary", headers=auth("env_sci"))
    assert r.status_code == 200
    j = r.json()
    assert j["cards"]["cells_total"] == 3 and j["cards"]["cells_warning_plus"] >= 1 and "coastal cells" in j["headline"]
    assert j["cards"]["last_intake"]
    assert client.get("/api/oh/env/intake", headers=auth("env_dso")).status_code == 200
    assert client.get("/api/oh/env/intake", headers=auth("env_cit")).status_code == 403
    assert client.get("/api/oh/env/intake", headers=auth("env_asha")).status_code == 403
    assert client.get("/api/oh/env/summary", headers=auth("env_cit")).status_code == 403
    assert client.get("/api/oh/env/index?cell=CC-VYP&days=5", headers=auth("env_sci")).json()
    assert client.post("/api/oh/env/index/run", headers=auth("env_dso")).status_code == 403
    assert client.post("/api/oh/env/index/run", headers=auth("env_sci")).status_code == 200
    assert client.post("/api/oh/env/nio/poll", headers=auth("env_sci")).status_code == 403
    assert client.post("/api/oh/env/nio/poll", headers=auth("env_admin")).status_code == 200
    assert client.get("/oh/env").status_code == 200


def test_brain_module(db):
    out = engine.refresh(db, modules=["oh_env"])
    assert "error" not in out["modules"]["oh_env"], out
    codes = {d for d in registry.all_defs(db) if d.startswith("oh_env.")}
    assert {"oh_env.vibrio_score", "oh_env.vibrio_level", "oh_env.temp_c", "oh_env.hab_cells"} <= codes
    from app.brain.tables import BrainObservation
    assert db.query(BrainObservation).filter_by(code="oh_env.vibrio_score", entity_type="coastal_cell").count() >= 1
    assert db.query(BrainObservation).filter_by(code="oh_env.vibrio_level", value_text="alert").count() >= 1
