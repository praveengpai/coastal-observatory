"""H6 / X13 livelihood module (docs/W2_LIVELIHOOD.md)."""
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_livelihood.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.wave2 import livelihood as liv  # noqa: E402
from app.wave2.livelihood_econ import age_band, aggregate, cost_effectiveness, episode_cost  # noqa: E402
from app.wave2.livelihood_tables import LivFishing, LivGrowthMonth  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("lv_admin", "admin"), ("lv_asha", "asha"), ("lv_sci", "scientist"), ("lv_vet", "vet"), ("lv_cit", "citizen"),
         ("lv_ward", "ward")]
TODAY = date.today()
MONTH = TODAY.replace(day=1).strftime("%Y-%m")
CENTRE = "AWC-TBC-001"


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    for k in ("w2_livelihood", "oh_env"):
        s.merge(BrainDataset(key=k, label_en=k, entity_type="sample", id_column="id", columns=[], roles=""))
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


def awc(**kw):
    base = {"centre_code": CENTRE, "month": MONTH, "children_enrolled": 50, "weighed": 40, "underweight": 6, "stunted": 5,
            "wasted": 4, "sam": 1, "mam": 3, "pregnant_women": 5, "lactating_women": 4, "plw_covered": 8,
            "thr_children": 30, "thr_plw": 8}
    base.update(kw)
    return base


# ------------------------------------------------------------------ pure maths

def test_fies_score_and_bands():
    assert liv.fies_score([0] * 8) == (0, "secure")
    assert liv.fies_score(["yes", "no", "yes", 0, 0, 0, 0, 0]) == (2, "mild")
    assert liv.fies_score([1, 1, 1, 1, 0, 0, 0, 0]) == (4, "moderate")
    assert liv.fies_score([1] * 7 + [0]) == (7, "severe")
    with pytest.raises(ValueError):
        liv.fies_score([1, 0, 1])
    with pytest.raises(ValueError):
        liv.fies_score(["maybe"] + [0] * 7)


def test_episode_cost_and_age_band():
    e = episode_cost(medical_rs=500, transport_rs=100, work_days=3, carer_days=1, daily_wage_rs=600)
    assert e["days_lost"] == 4 and e["wages_rs"] == 2400 and e["total_rs"] == 3000
    assert episode_cost(work_days=2, carer_days=2, daily_wage_rs=100, carer_counts=False)["total_rs"] == 200
    assert episode_cost()["total_rs"] == 0
    assert age_band(3) == "0-4" and age_band(62) == "60+" and age_band(None) == "unknown"


def test_cost_effectiveness_pure():
    r = cost_effectiveness(programme_cost_rs=100000, baseline_cases=200, reduction=0.25, daly_per_case=0.02, saved_per_case_rs=500)
    assert r["cases_averted"] == 50
    assert r["net_cost_rs"] == 75000
    assert r["cost_per_case_averted_rs"] == 1500
    assert r["dalys_averted"] == 1.0 and r["cost_per_daly_averted_rs"] == 75000
    assert r["gross_cost_per_case_averted_rs"] == 2000
    z = cost_effectiveness(programme_cost_rs=1000, baseline_cases=10, reduction=0)
    assert z["cost_per_case_averted_rs"] is None and z["cost_per_daly_averted_rs"] is None
    assert cost_effectiveness(programme_cost_rs=1000, baseline_cases=10, reduction=0.5)["dalys_averted"] is None
    with pytest.raises(ValueError):
        cost_effectiveness(programme_cost_rs=1, baseline_cases=1, reduction=1.5)


def test_aggregate_strata_and_suppression():
    eps = [{**episode_cost(medical_rs=100, work_days=2, daily_wage_rs=500), "ward_id": 1, "month": "2026-11",
            "fishing_hh": True, "sex": "M", "age_band": "15-59", "ration_colour": None, "social_group": None}
           for _ in range(6)]
    eps.append({**episode_cost(medical_rs=50), "ward_id": 2, "month": "2026-11", "fishing_hh": False, "sex": "F",
                "age_band": "60+", "ration_colour": None, "social_group": None})
    names = aggregate(eps, True)
    assert names["overall"]["episodes"] == 7
    ration = [r for r in names["by_stratum"] if r["dimension"] == "ration_colour"]
    assert ration and ration[0]["group"] == "not recorded" and ration[0]["collected"] is False
    fish = {r["group"]: r for r in names["by_stratum"] if r["dimension"] == "fishing_hh"}
    assert fish["yes"]["episodes"] == 6 and fish["no"]["episodes"] == 1
    anon = aggregate(eps, False)
    assert {r["ward_id"]: r["episodes"] for r in anon["by_ward_month"]} == {1: 6, 2: None}
    assert anon["by_ward_month"][1]["suppressed"] is True


# ------------------------------------------------------------------ tables, intake, roles

def test_tables_and_registry(client, db):
    assert liv.seed_centres(db) >= 1
    db.commit()
    assert db.get(m.User, "lv_admin") is not None
    assert liv.seed_centres(db) == 0


def test_anganwadi_form_validation_and_upsert(client, db):
    h = auth("lv_asha")
    r = client.post("/api/oh/livelihood/anganwadi", headers=h, json=[awc(), awc(centre_code="NOPE"), awc(weighed=60),
                                                                   awc(sam=30, mam=30, wasted=40), awc(month="2999-01")])
    assert r.status_code == 200, r.text
    assert r.json()["ok"] == 1 and r.json()["rejected"] == 4
    r = client.post("/api/oh/livelihood/anganwadi", headers=h, json=[awc(sam=2)])
    assert r.json()["ok"] == 1
    db.expire_all()
    rows = db.query(LivGrowthMonth).filter_by(centre_code=CENTRE, month=MONTH).all()
    assert len(rows) == 1 and rows[0].sam == 2


def test_csv_upload_and_template(client, db):
    h = auth("lv_asha")
    t = client.get("/api/oh/livelihood/template/anganwadi", headers=h)
    assert t.status_code == 200 and t.text.startswith("centre_code,month")
    assert client.get("/api/oh/livelihood/template/nope", headers=h).status_code == 404
    text = t.text.replace("2026-11", "2026-01")
    r = client.post("/api/oh/livelihood/anganwadi/csv", headers=h, files={"file": ("a.csv", text.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["ok"] == 1, r.text
    f = client.get("/api/oh/livelihood/template/fishing", headers=h).text
    r = client.post("/api/oh/livelihood/fishing/csv", headers=h, files={"file": ("f.csv", f.encode(), "text/csv")})
    assert r.json()["ok"] == 1, r.text


def test_fishing_rules(client, db):
    h = auth("lv_asha")
    start = (TODAY - timedelta(days=10)).isoformat()
    ok = {"hh_id": "KL9900000000001", "period_start": start, "period_kind": "week", "days_at_sea": 4,
          "days_lost_weather": 2, "days_lost_illness": 1, "days_lost_ban": 0, "catch_kg": 60}
    r = client.post("/api/oh/livelihood/fishing", headers=h, json=[ok, {**ok, "hh_id": "KL9900000000002", "days_at_sea": 7},
                                                                  {**ok, "hh_id": "KL9900000000003", "period_kind": "year"}])
    assert r.json()["ok"] == 1 and r.json()["rejected"] == 2
    assert db.query(LivFishing).filter_by(hh_id="KL9900000000001").count() == 1


def test_ban_window():
    assert liv.in_ban_window(date(2026, 7, 1)) and not liv.in_ban_window(date(2026, 12, 1))


def test_role_checks(client, db):
    for u in ("lv_vet", "lv_cit", "lv_ward", "lv_sci"):
        assert client.post("/api/oh/livelihood/anganwadi", headers=auth(u), json=[awc()]).status_code == 403
        assert client.post("/api/oh/livelihood/fishing", headers=auth(u), json=[]).status_code == 403
    for u in ("lv_vet", "lv_cit"):
        assert client.get("/api/oh/livelihood/summary", headers=auth(u)).status_code == 403
    assert client.get("/api/oh/livelihood/summary").status_code == 401
    assert client.get("/oh/livelihood").status_code == 200
    assert client.post("/api/oh/livelihood/run", headers=auth("lv_asha")).status_code == 403


def test_push_with_key(client, db):
    row, plain = connectors.make_key(db, "feed", "ingest", ["w2_livelihood"], "lv_admin")
    r = client.post("/api/oh/livelihood/anganwadi", headers={"X-API-Key": plain}, json=[awc(month=(TODAY - timedelta(days=62)).strftime("%Y-%m"))])
    assert r.status_code == 200 and r.json()["ok"] == 1, r.text
    _, other = connectors.make_key(db, "other", "ingest", ["oh_env"], "lv_admin")
    assert client.post("/api/oh/livelihood/anganwadi", headers={"X-API-Key": other}, json=[awc()]).status_code == 403
    assert client.post("/api/oh/livelihood/anganwadi", headers={"X-API-Key": "bad"}, json=[awc()]).status_code == 401


# ------------------------------------------------------------------ FIES, signals, economics

def _hh(db, hh, ward):
    db.merge(m.Household(hh_id=hh, current_ward_id=ward, status="active"))
    db.commit()


def test_fies_and_signals(client, db):
    h = auth("lv_asha")
    rows = []
    for i in range(12):
        hh = f"KL88000000{i:04d}"
        _hh(db, hh, 4242)
        rows.append({"hh_id": hh, "surveyed_on": TODAY.isoformat(), "items": [1] * 8 if i < 4 else [0] * 8})
    r = client.post("/api/oh/livelihood/fies", headers=h, json=rows + [{"hh_id": "X", "items": [1, 0]}])
    assert r.json()["ok"] == 12 and r.json()["rejected"] == 1
    out = liv.run_jobs(db, TODAY)
    assert out["signals"] >= 2 and out["feed"] == {"enabled": False}
    sigs = {s.dedup_key: s for s in db.query(OhSignal).filter_by(source_module="H6")}
    f = sigs["fies:4242"]
    assert f.severity == "warning" and f.ward_id == 4242 and f.pillar == "human"   # 4 of 12 = 33%: warning (>=20%), below alert (35%)
    s = sigs[f"sam:{CENTRE}"]
    assert s.severity == "warning" and s.detail["sam"] == 2
    liv.run_jobs(db, TODAY)
    assert db.query(OhSignal).filter_by(source_module="H6", dedup_key="fies:4242").count() == 1


def test_small_ward_gets_no_share(db):
    wards = {w["ward_id"]: w for w in liv.fies_by_ward(db, TODAY, True)}
    assert wards[4242]["severe_share"] == pytest.approx(4 / 12, abs=0.001)
    db.add(m.Household(hh_id="KL8800009999", current_ward_id=77, status="active"))
    db.commit()
    liv.intake_fies(db, [{"hh_id": "KL8800009999", "items": [1] * 8}], "t")
    db.commit()
    w = {x["ward_id"]: x for x in liv.fies_by_ward(db, TODAY, True)}[77]
    assert w["severe_share"] is None and w["enough"] is False


def test_economics_from_reports(client, db):
    _hh(db, "KL7700000001", 4242)
    for i in range(6):
        db.merge(m.Report(instance_id=f"lv-r{i}", form_id="f", site_code="S1", hh_id="KL7700000001", reported_on=TODAY,
                          age=30, sex="M", condition="diarrhoea", water_class="water_borne", work_days=2, carer_days=0,
                          cost_rs=300, activity="fishing"))
    db.commit()
    assert client.post("/api/oh/livelihood/illness-cost", headers=auth("lv_asha"),
                       json={"instance_id": "lv-r0", "medical_rs": 200, "transport_rs": 100}).status_code == 200
    assert client.post("/api/oh/livelihood/illness-cost", headers=auth("lv_asha"), json={"instance_id": "zzz"}).status_code == 404
    eps = [e for e in liv.collect_episodes(db, TODAY) if e["ward_id"] == 4242]
    assert len(eps) == 6 and all(e["fishing_hh"] is True for e in eps)
    wage = liv.cfg()["economics"]["daily_wage_rs"]
    assert sorted(e["total_rs"] for e in eps)[0] == 300 + 2 * wage
    s = client.get("/api/oh/livelihood/summary", headers=auth("lv_sci")).json()
    assert s["cards"]["episodes"] >= 6 and s["placeholder"] is True
    ration = [r for r in s["economics"]["by_stratum"] if r["dimension"] == "ration_colour"]
    assert ration and not ration[0]["collected"]
    prof = "hh_id,fishing_hh,ration_colour,social_group\nKL7700000001,yes,yellow,sc\n"
    r = client.post("/api/oh/livelihood/profile/csv", headers=auth("lv_asha"), files={"file": ("p.csv", prof.encode(), "text/csv")})
    assert r.json()["ok"] == 1
    r = client.post("/api/oh/livelihood/profile/csv", headers=auth("lv_asha"),
                    files={"file": ("p.csv", b"hh_id,ration_colour\nKL7700000001,purple\n", "text/csv")})
    assert r.json()["rejected"] == 1
    s = client.get("/api/oh/livelihood/summary", headers=auth("lv_admin")).json()
    ration = {r["group"]: r for r in s["economics"]["by_stratum"] if r["dimension"] == "ration_colour"}
    assert ration["yellow"]["collected"] is True and ration["yellow"]["episodes"] >= 6


def test_suppression_for_roles_without_names(client, db):
    s = client.get("/api/oh/livelihood/summary", headers=auth("lv_ward")).json()
    row = next(c for c in s["anganwadi"] if c["centre_code"] == CENTRE)
    assert row["sam"] is None and row["sam_any"] is None            # SAM 2 is a small cell
    s = client.get("/api/oh/livelihood/summary", headers=auth("lv_asha")).json()
    row = next(c for c in s["anganwadi"] if c["centre_code"] == CENTRE)
    assert row["sam"] == 2 and row["sam_any"] is True


def test_skills_register_counts(client, db):
    h = auth("lv_asha")
    rows = [{"ward_id": 4242, "age": 66, "sex": "M", "skills": "net_mending, teaching", "willing_work": "yes"} for _ in range(5)]
    rows.append({"ward_id": 9, "age": 70, "skills": ["cooking"], "willing_volunteer": True, "matched_opportunity": "mentor"})
    rows.append({"ward_id": 9, "matched_opportunity": "nonsense"})
    r = client.post("/api/oh/livelihood/skills", headers=h, json=rows)
    assert r.json()["ok"] == 6 and r.json()["rejected"] == 1
    sv = liv.silver_summary(db, False)
    w = {x["ward_id"]: x for x in sv["wards"]}
    assert w[4242]["registered"] == 5 and w[9]["registered"] is None
    assert liv.silver_summary(db, True)["matched"] == 1


def test_cea_endpoint(client):
    r = client.post("/api/oh/livelihood/cea", headers=auth("lv_sci"),
                    json={"programme_cost_rs": 50000, "baseline_cases": 100, "reduction": 0.5, "condition": "water_borne"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["cases_averted"] == 50 and b["cost_per_case_averted_rs"] == 1000 and b["dalys_averted"] == pytest.approx(1.0)
    assert client.post("/api/oh/livelihood/cea", headers=auth("lv_sci"), json={"programme_cost_rs": 1}).status_code == 422
    assert client.post("/api/oh/livelihood/cea", headers=auth("lv_cit"), json={}).status_code == 403


def test_run_endpoint_and_catalogue(client):
    from app.onehealth import catalogue
    assert catalogue.by_code()["H6"]["href"] == "/oh/livelihood" and catalogue.by_code()["X13"]["href"] == "/oh/livelihood"
    assert client.post("/api/oh/livelihood/run", headers=auth("lv_admin")).status_code == 200
