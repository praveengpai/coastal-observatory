"""X5 Phases 2-3: forecasts, anomaly flags, stock check, Q&A redaction, learning gate and registry, accuracy log."""
import math
import os
import sys
import tempfile
import types
from datetime import date, datetime, timedelta

import numpy as np
import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_forecast.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import catalogue  # noqa: E402
from app.onehealth.core_tables import OhFacility, OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import config as w2config  # noqa: E402
from app.wave2 import forecast as fc  # noqa: E402
from app.wave2 import forecast_ops as ops  # noqa: E402
from app.wave2 import forecast_qa as qa  # noqa: E402
from app.wave2.forecast_tables import FcAnomaly, FcForecast, FcModel, FcQaLog, FcReview, FcStock  # noqa: E402

TODAY = date.today()
LAST = fc.last_complete_week(TODAY)
USERS = [("fc_dso", "dso"), ("fc_sci", "scientist"), ("fc_mo", "mo"), ("fc_admin", "admin"), ("fc_asha", "asha"),
         ("fc_cit", "citizen"), ("fc_lab", "lab"), ("fc_coord", "coordinator")]
NAME, PHONE, HHCODE = "Kunjamma Varghese", "9847123456", "KL0100100010011"
WEEKS = 130
OWN_TABLES = (FcForecast, FcAnomaly, FcStock, FcModel, FcReview, FcQaLog)


def monday(i):
    return LAST - timedelta(days=7 * i)


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(m.Site(code="FCS", label="Forecast test site", site_type="village", active=True))
    s.merge(m.GeoDistrict(code="ZF", name_en="Forecast test district"))
    lsgi = m.GeoLsgi(district_code="ZF", lsgi_no="97", lsgi_type="gp", name_en="Forecastpuram")
    s.add(lsgi)
    s.flush()
    wards = []
    for k in (1, 2, 3):
        w = m.GeoWard(lsgi_id=lsgi.id, ward_no=str(k), name_en=f"Ward {k}", site_code="FCS")
        s.add(w)
        s.flush()
        s.add(m.Household(hh_id=f"FCW-{k:03d}", site_code="FCS", code_scheme="legacy", status="active",
                          current_ward_id=w.id, issued_ward_id=w.id))
        wards.append(w)
    s.add(m.Household(hh_id="FCT-001", site_code="FCS", code_scheme="legacy", status="active"))   # legacy, no ward
    s.flush()
    rng = np.random.RandomState(7)
    new_days = []
    for i in range(WEEKS + 8):
        d = monday(i)
        if s.get(m.Weather, d) is None:
            rain = float(max(0, 60 + 55 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25) + rng.normal(0, 15)))
            s.add(m.Weather(day=d, rain_mm=rain))
            new_days.append(d)
    spikes = {w.id: set(rng.choice(range(10, WEEKS), 8, replace=False)) for w in wards}
    spikes[wards[0].id].discard(0)
    n = 0
    for k, w in enumerate(wards, 1):
        for i in range(WEEKS):
            lam = 1.4 + 0.9 * math.sin(2 * math.pi * (monday(i).timetuple().tm_yday) / 365.25)
            cnt = int(rng.poisson(max(lam, 0.2))) + (9 if i in spikes[w.id] else 0)
            if k == 1 and i == 0:
                cnt = 14                                         # the week just completed: an obvious spike in ward 1
            for _ in range(cnt):
                n += 1
                s.add(m.IdspCase(site_code="FCS", hh_id=f"FCW-{k:03d}", syndrome="lws", status="verified",
                                 first_source="idsp", first_reported=monday(i) + timedelta(days=2)))
    # thin unit: legacy site household with 3 verified cases
    for i in (3, 5, 9):
        s.add(m.IdspCase(site_code="FCS", hh_id="FCT-001", syndrome="lws", status="verified", first_source="idsp",
                         first_reported=monday(i) + timedelta(days=1)))
    # unverified spike must not count
    for _ in range(30):
        s.add(m.IdspCase(site_code="FCS", hh_id="FCT-001", syndrome="lws", status="unverified", first_source="community",
                         first_reported=monday(0) + timedelta(days=1)))
    s.commit()
    ids = {"lsgi": lsgi.id, "wards": [w.id for w in wards]}
    s.info = ids
    yield s
    s.rollback()
    for t in OWN_TABLES:
        s.query(t).delete()
    s.query(OhSignal).filter(OhSignal.source_module == "X5", OhSignal.dedup_key.like("fc:%")).delete(synchronize_session=False)
    s.query(OhFacility).filter(OhFacility.code.like("FCF-%")).delete(synchronize_session=False)
    s.query(m.IdspCase).filter(m.IdspCase.site_code == "FCS").delete(synchronize_session=False)
    s.query(m.Household).filter(m.Household.site_code == "FCS").delete(synchronize_session=False)
    s.query(m.GeoWard).filter(m.GeoWard.lsgi_id == lsgi.id).delete(synchronize_session=False)
    s.query(m.GeoLsgi).filter(m.GeoLsgi.id == lsgi.id).delete(synchronize_session=False)
    s.query(m.GeoDistrict).filter(m.GeoDistrict.code == "ZF").delete(synchronize_session=False)
    if new_days:
        s.query(m.Weather).filter(m.Weather.day.in_(new_days)).delete(synchronize_session=False)
    s.query(m.User).filter(m.User.username.like("fc_%")).delete(synchronize_session=False)
    s.query(m.Site).filter(m.Site.code == "FCS").delete(synchronize_session=False)
    s.commit()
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


# ------------------------------------------------------------------ tables, maths

def test_tables_created_and_config(db):
    names = set(inspect(engine).get_table_names())
    assert {"w2_fc_forecast", "w2_fc_anomaly", "w2_fc_stock", "w2_fc_model", "w2_fc_review", "w2_fc_qa_log"} <= names
    assert w2config.load("forecast")["llm"]["enabled"] is False
    assert "forecast" in w2config.placeholders("forecast") and "llm" in w2config.placeholders("forecast")
    assert catalogue.by_code()["X5"]["href"] == "/oh/forecast"


def test_nb_interval_poisson_and_nb():
    assert fc.nb_interval(4.0, 1.0, 0.8) == (2, 7)
    assert fc.nb_interval(0.0, 1.0) == (0, 0)
    lo, hi = fc.nb_interval(4.0, 3.0, 0.8)
    assert hi - lo > 5 and lo <= 4 <= hi            # overdispersion widens the interval


def test_irls_recovers_coefficients():
    rng = np.random.RandomState(3)
    x = rng.normal(size=2000)
    y = rng.poisson(np.exp(0.5 + 0.8 * x)).astype(float)
    beta = fc.fit_poisson_ridge(np.column_stack([np.ones(2000), x]), y, lam=0.01)
    assert abs(beta[0] - 0.5) < 0.08 and abs(beta[1] - 0.8) < 0.08


def test_ears_formulas_and_min_count():
    y = np.array([2, 3, 2, 3, 2, 3, 2, 9], dtype=float)
    z, mean, s = fc.ears_z(y, 7, guard=0)
    assert mean == pytest.approx(17 / 7) and s == pytest.approx(math.sqrt(17 / 7))
    assert z == pytest.approx((9 - 17 / 7) / math.sqrt(17 / 7))
    ac = fc.cfg("anomaly")
    res = fc.evaluate_week(np.array([2, 3, 2, 3, 2, 3, 2, 3, 2, 3, 9], dtype=float), 10, ac)
    assert res["ears_c1"]["flagged"] and res["ears_c2"]["flagged"]
    assert res["farrington"]["flagged"] is False and "skipped" in res["farrington"]["note"]
    quiet = fc.evaluate_week(np.array([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2], dtype=float), 10, ac)
    assert not any(v["flagged"] for v in quiet.values())             # z is large but fewer than min_count cases
    assert fc.ears_z(np.array([1.0, 2, 3]), 2, 0) is None


def test_ears_c3_sums_excess():
    y = np.array([2, 3, 2, 3, 2, 3, 2, 3, 2, 6, 6, 7], dtype=float)
    c3 = fc.ears_c3(y, 11)
    zs = [fc.ears_z(y, i, 2)[0] for i in (9, 10, 11)]
    assert c3 == pytest.approx(sum(max(0, z - 1) for z in zs)) and c3 > 2


def test_farrington_flags_spike_against_seasonal_reference():
    n = 52 * 3 + 1
    y = np.array([2.0 + (i % 3 == 0) for i in range(n)])
    y[-1] = 12
    up, note = fc.farrington(y, n - 1)
    assert up is not None and up < 12 and "2 years" in note
    res = fc.evaluate_week(y, n - 1, fc.cfg("anomaly"))
    assert res["farrington"]["flagged"]
    y[-1] = 3
    assert not fc.evaluate_week(y, n - 1, fc.cfg("anomaly"))["farrington"]["flagged"]


# ------------------------------------------------------------------ forecasts

def test_series_counts_only_verified_and_aggregates_lsgi(db):
    s = fc.build_series(db, TODAY)
    w1 = f"W{db.info['wards'][0]}"
    assert s.data[(w1, "add")][-1] == 14
    assert s.data[("S:FCS", "add")][-1] == 0 or ("S:FCS", "add") in s.data       # unverified spike not counted
    assert s.data[("S:FCS", "add")].sum() == 3
    lg = s.data[(f"L{db.info['lsgi']}", "add")]
    assert lg.sum() == sum(s.data[(f"W{w}", "add")].sum() for w in db.info["wards"])
    assert len(s.weeks) == WEEKS and s.weeks[-1] == LAST


def test_run_forecasts_models_reasons_and_idempotent(db):
    r = fc.run_forecasts(db, TODAY)
    assert r["models"].get("glm_nb", 0) >= 12 and r["models"].get("baseline_mean", 0) >= 4
    rows = db.query(FcForecast).filter_by(origin_week=LAST).all()
    assert rows and all(x.lo <= x.hi and x.target_week == LAST + timedelta(days=7 * x.horizon) for x in rows)
    thin = [x for x in rows if x.unit_key == "S:FCS" and x.disease == "add"]
    assert len(thin) == 4 and all(x.model == "baseline_mean" and "thin data" in x.reason for x in thin)
    rich = [x for x in rows if x.unit_key == f"W{db.info['wards'][1]}" and x.disease == "add"]
    assert {x.horizon for x in rich} == {1, 2, 3, 4} and all(x.model == "glm_nb" and "GLM on" in x.reason for x in rich)
    assert any(x.level == "lsgi" for x in rows)
    n = db.query(FcForecast).count()
    fc.run_forecasts(db, TODAY)
    assert db.query(FcForecast).count() == n


def test_glm_forecast_tracks_a_simple_signal(db):
    y = np.array([3.0] * 80)
    s = fc.Series([monday(79 - i) for i in range(80)], {}, {}, {})
    out = fc.forecast_series(y, s, [1, 2], fc.cfg("forecast"))
    assert out[0]["model"] == "glm_nb" and 2 < out[0]["mean"] < 4.5


# ------------------------------------------------------------------ anomalies and signals

def test_anomaly_flags_and_signal_experimental(db):
    r = fc.run_anomalies(db, TODAY)
    w1 = f"W{db.info['wards'][0]}"
    rows = {x.method: x for x in db.query(FcAnomaly).filter_by(unit_key=w1, disease="add", week_start=LAST)}
    assert rows["ears_c1"].flagged and rows["ears_c1"].count == 14
    assert r["flagged"] >= 1 and r["signals"] >= 1
    sig = db.query(OhSignal).filter_by(source_module="X5", dedup_key=f"fc:{w1}:add:{LAST.isoformat()}").one()
    assert sig.severity in ("watch", "warning") and "Experimental" in sig.title_en and sig.detail["experimental"]
    assert sig.ward_id == db.info["wards"][0] and "14" not in sig.title_en
    # the unverified spike at the legacy site does not flag
    assert not db.query(FcAnomaly).filter_by(unit_key="S:FCS", week_start=LAST, flagged=True).count()
    fc.run_anomalies(db, TODAY)
    assert db.query(OhSignal).filter_by(source_module="X5", dedup_key=f"fc:{w1}:add:{LAST.isoformat()}").count() == 1


def test_severity_scale():
    assert fc.severity_for(1) == "watch" and fc.severity_for(2) == "warning" and fc.severity_for(4) == "warning"


# ------------------------------------------------------------------ accuracy log

def test_score_forecasts_and_accuracy(db):
    past = TODAY - timedelta(days=14)
    fc.run_forecasts(db, past)
    out = ops.score_forecasts(db, TODAY)
    assert out["scored"] > 0
    rows = db.query(FcForecast).filter(FcForecast.origin_week == fc.last_complete_week(past)).all()
    assert all((r.observed is not None) == (r.target_week <= LAST) for r in rows)
    acc = ops.accuracy(db, today=TODAY)
    o = acc["overall"]
    assert o["n"] == out["scored"] and o["mae"] is not None and 0 <= o["coverage"] <= 1
    assert "1" in acc["by_horizon"] and "glm_nb" in acc["by_model"] or "baseline_mean" in acc["by_model"]
    assert acc["flags"]["flags"] >= 1 and acc["flags"]["events"] >= 1
    assert acc["flags"]["ppv"] is not None and acc["flags"]["sensitivity"] is not None
    manual = [abs(r.mean - r.observed) for r in db.query(FcForecast).filter(FcForecast.observed.isnot(None))]
    assert o["mae"] == pytest.approx(sum(manual) / len(manual), abs=1e-3)


def test_quarter_bounds():
    assert ops.quarter_bounds("2027Q1") == (date(2027, 1, 1), date(2027, 3, 31))
    assert ops.quarter_bounds("2027Q4")[1] == date(2027, 12, 31)
    with pytest.raises(ValueError):
        ops.quarter_bounds("2027Q5")


# ------------------------------------------------------------------ stock

def test_stock_shortfall_flags(db):
    db.add(OhFacility(code="FCF-01", kind="phc", name="Forecast PHC", ward_id=db.info["wards"][0]))
    db.add(OhFacility(code="FCF-02", kind="phc", name="No ward PHC"))
    db.commit()
    ops.upsert_stock(db, "facility", "FCF-01", "ors", 10000, None, "t")        # plenty
    ops.upsert_stock(db, "facility", "FCF-01", "chlorine_tab", 520, None, "t")  # above minimum 500 but forecast need is large
    ops.upsert_stock(db, "facility", "FCF-01", "ppe", 2, None, "t")             # below minimum 10
    ops.upsert_stock(db, "facility", "FCF-02", "ors", 300, 50, "t")
    ops.upsert_stock(db, "ward", str(db.info["wards"][0]), "zinc", 300, 5, "t")
    chk = ops.stock_check(db)
    by = {(r["scope_key"], r["item"]): r for r in chk["rows"]}
    assert by[("FCF-01", "ors")]["status"] == "ok"
    assert by[("FCF-01", "chlorine_tab")]["status"] == "shortfall" and by[("FCF-01", "chlorine_tab")]["expected_need_4w"] > 20
    assert by[("FCF-01", "ppe")]["status"] == "below_minimum"
    assert by[("FCF-02", "ors")]["unit"] is None and by[("FCF-02", "ors")]["note"] and by[("FCF-02", "ors")]["status"] == "ok"
    assert by[(str(db.info["wards"][0]), "zinc")]["min_level"] == 5
    assert chk["shortfalls"] >= 2
    with pytest.raises(ValueError):
        ops.upsert_stock(db, "ward", "1", "unobtainium", 1, None, "t")
    with pytest.raises(ValueError):
        ops.upsert_stock(db, "ward", "1", "ors", -1, None, "t")


# ------------------------------------------------------------------ redaction and Q&A

def test_scrub_and_redaction_allowlist():
    dirty = {"intent": "ranking", "unit_label": f"Ward 3 {HHCODE}", "person_name": NAME, "phone": PHONE,
             "reasons": [f"call {PHONE} or +91 98471 23456 about {HHCODE}", "mail a.b@example.org"],
             "level": [{"unit_label": "Ward 3", "cases_4w": 3, "cases": 12, "head_name": NAME, "hh_id": HHCODE}],
             "forecast": [{"horizon": 2, "week": "2027-01-04", "mean": "fewer than 5"}]}
    out = qa.redact_for_llm(dirty)
    text = str(out)
    for bad in (NAME, PHONE, "98471", HHCODE, "example.org", "person_name", "head_name", "hh_id"):
        assert bad not in text, bad
    assert out["level"][0]["cases_4w"] == "<5" and out["level"][0]["cases"] == 12
    assert out["forecast"][0]["horizon"] == 2 and out["forecast"][0]["week"] == "2027-01-04"
    qa.assert_clean(out)
    with pytest.raises(ValueError):
        qa.assert_clean({"x": f"call {PHONE}"})
    with pytest.raises(ValueError):
        qa.assert_clean({"x": HHCODE})


def test_qa_template_answers_and_log(client, db):
    h = auth("fc_dso")
    r = client.post("/api/w2/forecast/qa", headers=h, json={"question": "What is the forecast for diarrhoea?"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["intent"] == "forecast" and j["provider"] == "template" and j["experimental"] and "Forecastpuram" in j["answer"]
    r = client.post("/api/w2/forecast/qa", headers=h, json={"question": "What does the diarrhoea playbook say?"})
    assert "DRAFT" in r.json()["answer"] or "approved" in r.json()["answer"]
    r = client.post("/api/w2/forecast/qa", headers=h, json={"question": "Which wards have a stock shortfall?"})
    assert r.json()["intent"] == "stock" and "shortfall" in r.json()["answer"].lower()
    r = client.post("/api/w2/forecast/qa", headers=h, json={"question": "hello?"})
    assert r.json()["intent"] == "help"
    r = client.post("/api/w2/forecast/qa", headers=h, json={"question": "risk for diarrhoea", "ward_id": db.info["wards"][0]})
    assert r.json()["unit"] == f"W{db.info['wards'][0]}"


def test_qa_never_stores_or_sends_personal_data(client, db, monkeypatch):
    sent = []
    fake = types.SimpleNamespace(post=lambda url, **kw: sent.append((url, kw)) or (_ for _ in ()).throw(RuntimeError("net")))
    monkeypatch.setitem(sys.modules, "requests", fake)
    conf = dict(w2config.load("forecast")["llm"], enabled=True, endpoint="https://llm.example.org/v1", provider="TestLLM")
    monkeypatch.setitem(w2config.load("forecast"), "llm", conf)
    monkeypatch.setenv(conf["token_env"], "secret-token")
    q = f"Is {NAME} ({PHONE}, household {HHCODE}) at risk of diarrhoea? Forecast please"
    r = client.post("/api/w2/forecast/qa", headers=auth("fc_dso"), json={"question": q})
    assert r.status_code == 200
    assert sent, "the hook should have been tried"
    body = str(sent[0][1]["json"])
    for bad in (NAME, "Kunjamma", PHONE, HHCODE):
        assert bad not in body
    assert r.json()["provider"] == "template"                    # the provider failed, so the template answer stands
    for bad in (NAME, PHONE, HHCODE):
        assert bad not in r.text
    logs = db.query(FcQaLog).all()
    assert logs and not any(NAME in str(vars(x)) or PHONE in str(vars(x)) for x in logs)


def test_llm_disabled_by_default_makes_no_call(db, monkeypatch):
    called = []
    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=lambda *a, **k: called.append(1)))
    assert qa.llm_rephrase("draft", {"intent": "forecast"}) is None and not called


# ------------------------------------------------------------------ learning gate and registry

def test_gate_not_enough_local_data(db, monkeypatch):
    g = ops.sufficiency(db, TODAY)
    assert g["per_disease"]["dengue"]["ok"] is False and "event weeks" in " ".join(g["per_disease"]["dengue"]["reasons"])
    conf = dict(w2config.load("forecast")["learning"], min_weeks=500)
    monkeypatch.setitem(w2config.load("forecast"), "learning", conf)
    g = ops.sufficiency(db, TODAY)
    assert g["ok"] is False and "Not enough local data" in g["message"]
    r = ops.train_models(db, TODAY)
    assert r["status"] == "not enough local data" and db.query(FcModel).count() == 0


def test_train_candidate_then_dso_approval(client, db):
    g = ops.sufficiency(db, TODAY)
    assert g["ok"] and "add" in g["diseases_ready"] and g["per_disease"]["add"]["units_with_events"] >= 3
    assert client.post("/api/w2/forecast/models/train", headers=auth("fc_dso")).status_code == 403
    r = client.post("/api/w2/forecast/models/train", headers=auth("fc_sci"))
    assert r.status_code == 200, r.text
    trained = [t for t in r.json()["trained"] if t.get("disease") == "add"]
    assert trained and "model_id" in trained[0], r.json()
    mid = trained[0]["model_id"]
    row = db.get(FcModel, mid)
    db.refresh(row)
    assert row.status == "candidate" and row.version == 1 and len(row.features) == len(row.coefficients["weights"])
    assert row.metrics["auc"] is not None and row.metrics["n_test_events"] >= 1 and row.n_weeks == WEEKS
    # nothing appears before approval
    out = client.get("/api/w2/forecast/learning/output", headers=auth("fc_sci")).json()
    assert out["rows"] == []
    assert fc.run_jobs(db, TODAY)["learning"]["status"].startswith("recently trained")
    for u in ("fc_sci", "fc_mo", "fc_admin"):
        assert client.post(f"/api/w2/forecast/models/{mid}/decide", headers=auth(u), json={"approve": True}).status_code == 403
    r = client.post(f"/api/w2/forecast/models/{mid}/decide", headers=auth("fc_dso"), json={"approve": True, "note": "ok"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided_by"] == "fc_dso"
    assert client.post(f"/api/w2/forecast/models/{mid}/decide", headers=auth("fc_dso"), json={"approve": True}).status_code == 400
    out = client.get("/api/w2/forecast/learning/output", headers=auth("fc_sci")).json()
    assert out["rows"] and all(0 <= x["probability"] <= 1 and x["experimental"] for x in out["rows"])
    reg = client.get("/api/w2/forecast/models", headers=auth("fc_mo")).json()
    assert any(x["id"] == mid and x["status"] == "approved" for x in reg["models"])
    assert client.post("/api/w2/forecast/models/9999/decide", headers=auth("fc_dso"), json={"approve": False}).status_code == 404


def test_auc_helper():
    assert ops.auc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert ops.auc(np.array([0, 0, 1, 1]), np.array([0.9, 0.8, 0.2, 0.1])) == 0.0
    assert ops.auc(np.array([1, 1]), np.array([0.5, 0.6])) is None


# ------------------------------------------------------------------ endpoints, roles, suppression

def test_roles_on_every_endpoint(client):
    gets = ["/api/w2/forecast/meta", "/api/w2/forecast/series?unit=W1&disease=add", "/api/w2/forecast/forecasts",
            "/api/w2/forecast/anomalies", "/api/w2/forecast/stock/check", "/api/w2/forecast/stock",
            "/api/w2/forecast/learning/gate", "/api/w2/forecast/learning/output", "/api/w2/forecast/models",
            "/api/w2/forecast/accuracy", "/api/w2/forecast/reviews"]
    for u in ("fc_asha", "fc_cit", "fc_lab", "fc_coord"):
        for g in gets:
            assert client.get(g, headers=auth(u)).status_code == 403, (u, g)
        assert client.post("/api/w2/forecast/qa", headers=auth(u), json={"question": "x"}).status_code == 403
        assert client.post("/api/w2/forecast/run", headers=auth(u)).status_code == 403
    for u in ("fc_dso", "fc_sci", "fc_mo", "fc_admin"):
        for g in gets:
            assert client.get(g, headers=auth(u)).status_code == 200, (u, g)
    assert client.get("/api/w2/forecast/meta").status_code in (401, 403)
    assert client.post("/api/w2/forecast/run", headers=auth("fc_mo")).status_code == 403
    assert client.post("/api/w2/forecast/run", headers=auth("fc_sci")).status_code == 200


def test_stock_put_roles_and_validation(client, db):
    row = [{"scope_kind": "ward", "scope_key": str(db.info["wards"][1]), "item": "ors", "qty": 40}]
    assert client.put("/api/w2/forecast/stock", headers=auth("fc_sci"), json=row).status_code == 403
    assert client.put("/api/w2/forecast/stock", headers=auth("fc_mo"), json=row).status_code == 200
    bad = [dict(row[0], item="nope")]
    assert client.put("/api/w2/forecast/stock", headers=auth("fc_dso"), json=bad).status_code == 400
    chk = client.get("/api/w2/forecast/stock/check", headers=auth("fc_sci")).json()
    assert any(r["scope_key"] == str(db.info["wards"][1]) and r["status"] != "ok" for r in chk["rows"])


def test_small_counts_hidden_without_names(client, db):
    # make ward 3's last week a small count (2) so it sits in 1-4
    w3 = f"W{db.info['wards'][2]}"
    u = f"/api/w2/forecast/series?unit={w3}&disease=add&weeks=30"
    sci = client.get(u, headers=auth("fc_sci")).json()
    mo = client.get(u, headers=auth("fc_mo")).json()
    assert len(sci["history"]) == len(mo["history"]) == 30
    small = [i for i, h in enumerate(mo["history"]) if h["cases"] is not None and 0 < h["cases"] < 5]
    assert small, "fixture should contain weeks with 1-4 cases"
    for i in small:
        assert sci["history"][i]["cases"] is None
    for i, h in enumerate(mo["history"]):
        if h["cases"] is not None and h["cases"] >= 5:
            assert sci["history"][i]["cases"] == h["cases"]
    assert sci["experimental"] is True
    an = client.get("/api/w2/forecast/anomalies", headers=auth("fc_sci")).json()
    assert all(r["count"] is None or r["count"] >= 5 or r["count"] == 0 for r in an["rows"])


def test_forecast_endpoints_content(client, db):
    j = client.get("/api/w2/forecast/forecasts?disease=add&level=ward", headers=auth("fc_dso")).json()
    assert j["origin_week"] == LAST.isoformat() and j["experimental"] and all(r["level"] == "ward" for r in j["rows"])
    meta = client.get("/api/w2/forecast/meta", headers=auth("fc_dso")).json()
    assert meta["can"]["approve_model"] and not client.get("/api/w2/forecast/meta", headers=auth("fc_sci")).json()["can"]["approve_model"]
    assert meta["tbc"] and "llm" in meta["placeholders"] and meta["sentinel"]["available"] in (True, False)
    an = client.get("/api/w2/forecast/anomalies", headers=auth("fc_dso")).json()
    top = an["rows"][0]
    assert top["flagged"] and top["severity"] in ("watch", "warning")


def test_review_flow(client, db):
    h = auth("fc_sci")
    assert client.post("/api/w2/forecast/reviews", headers=h, json={"quarter": "2027Q9", "note": "x"}).status_code == 400
    assert client.post("/api/w2/forecast/reviews", headers=auth("fc_dso"), json={"quarter": "2027Q1", "note": "x"}).status_code == 403
    q = f"{TODAY.year}Q{(TODAY.month - 1) // 3 + 1}"
    r = client.post("/api/w2/forecast/reviews", headers=h, json={"quarter": q, "note": "Coverage looks fine."})
    assert r.status_code == 200 and r.json()["status"] == "submitted" and "overall" in r.json()["metrics"]
    rid = r.json()["id"]
    assert client.post(f"/api/w2/forecast/reviews/{rid}/ack", headers=h, json={}).status_code == 403
    a = client.post(f"/api/w2/forecast/reviews/{rid}/ack", headers=auth("fc_dso"), json={"note": "Noted"})
    assert a.json()["status"] == "acknowledged" and a.json()["dso_by"] == "fc_dso"
    assert client.post("/api/w2/forecast/reviews", headers=h, json={"quarter": q, "note": "again"}).status_code == 400
    assert client.get("/api/w2/forecast/accuracy?quarter=bad", headers=h).status_code == 400
    assert client.get(f"/api/w2/forecast/accuracy?quarter={q}", headers=h).status_code == 200


# ------------------------------------------------------------------ sentinel, jobs, page

def test_sentinel_absent_and_present(db, monkeypatch):
    monkeypatch.delitem(sys.modules, "app.wave2.sentinel", raising=False)
    mod = types.ModuleType("app.wave2.sentinel")
    mod.weekly_counts = lambda db, *a, **k: [{"week_start": "2027-01-04", "count": 5}, {"week_start": "2027-01-04", "count": 2}]
    monkeypatch.setitem(sys.modules, "app.wave2.sentinel", mod)
    s = fc.sentinel_weekly(db)
    assert s["available"] and s["weeks"] == [{"week": "2027-01-04", "total": 7}]
    mod.weekly_counts = lambda db: (_ for _ in ()).throw(RuntimeError("boom"))
    assert fc.sentinel_weekly(db) == {"available": False, "weeks": []}


def test_run_jobs_idempotent(db):
    a = fc.run_jobs(db, TODAY)
    n1, n2 = db.query(FcForecast).count(), db.query(FcAnomaly).count()
    b = fc.run_jobs(db, TODAY)
    assert db.query(FcForecast).count() == n1 and db.query(FcAnomaly).count() == n2
    assert set(a) == {"forecast", "anomaly", "scored", "learning"} and b["forecast"]["origin_week"] == LAST.isoformat()


def test_page_served(client):
    r = client.get("/oh/forecast")
    assert r.status_code == 200 and "oh_forecast.js" in r.text and "Experimental" in r.text
    assert client.get("/static/oh_forecast.js").status_code == 200
