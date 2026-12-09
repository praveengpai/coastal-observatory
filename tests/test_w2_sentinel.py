"""H10 Clinic and lab sentinel network (docs/W2_SENTINEL.md)."""
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_sentinel.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors  # noqa: E402
from app.brain.tables import BrainDataset  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhFacility, OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import sentinel  # noqa: E402
from app.wave2.sentinel_tables import (W2SentinelCompliance, W2SentinelCount, W2SentinelFacility,  # noqa: E402
                                       W2SentinelReminder, W2SentinelReport)

USERS = [("sn_admin", "admin"), ("sn_doc", "doctor"), ("sn_lab", "lab"), ("sn_mo", "mo"), ("sn_asha", "asha"),
         ("sn_cit", "citizen"), ("sn_sci", "scientist"), ("sn_vet", "vet")]
TODAY = date.today()
LAST = sentinel.last_complete_week(TODAY)


def wk(k):
    """Monday k weeks before the last complete week."""
    return LAST - timedelta(days=7 * k)


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(BrainDataset(key="w2_sentinel", label_en="sentinel", entity_type="report", id_column="id", columns=[], roles=""))
    s.merge(BrainDataset(key="oh_env", label_en="env", entity_type="sample", id_column="id", columns=[], roles=""))
    s.commit()
    sentinel.seed_facilities(s, TODAY - timedelta(days=100))
    sentinel.upsert_facility(s, {"code": "SN-T-01", "kind": "phc", "name": "Test PHC", "district_code": "07",
                                 "ward_id": 901, "report_day": 0, "reporting_from": (wk(6)).isoformat()}, TODAY)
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


def report(week, n_fever, fac="SN-T-01", **kw):
    return {"facility_code": fac, "week_start": week.isoformat(), "counts": {"fever_lt7": {"15_59": n_fever}}, **kw}


def test_tables_and_seed(db):
    n = db.query(W2SentinelFacility).count()
    assert n >= 12
    assert sentinel.seed_facilities(db) == 0                      # idempotent
    assert db.query(W2SentinelFacility).filter_by(placeholder=True).count() >= 11
    mirror = db.get(OhFacility, "SN-PHC-01")
    assert mirror is not None and mirror.kind == "phc" and mirror.placeholder


def test_syndromes_reuse_idsp_codes():
    from app.idsp import S_LABEL
    for code in ("fever_lt7", "fever_rash", "fever_bleed", "lws", "lws_blood", "jaundice", "ili", "sari", "afp",
                 "animal_bite"):
        assert code in S_LABEL and code in sentinel.SYNDROME_LABEL
    assert "dog_bite" in sentinel.SYNDROME_LABEL and "heat_illness" in sentinel.SYNDROME_LABEL


def test_report_intake_and_timeliness(db):
    ts = datetime.combine(wk(5) + timedelta(days=7), datetime.min.time()) + timedelta(hours=9)     # Monday after: on time
    r = sentinel.intake_reports(db, [report(wk(5), 4, submitted_at=ts.isoformat())], "push", "t", True, ts)
    assert r["ok"] == 1
    late_ts = datetime.combine(wk(4) + timedelta(days=9), datetime.min.time())                     # Wednesday after: late
    sentinel.intake_reports(db, [report(wk(4), 4, submitted_at=late_ts.isoformat())], "push", "t", True, late_ts)
    db.commit()
    sentinel.compute_compliance(db, TODAY)
    st = {c.week_start: c.status for c in db.query(W2SentinelCompliance).filter_by(facility_code="SN-T-01")}
    assert st[wk(5)] == "on_time" and st[wk(4)] == "late"
    assert st[wk(6)] == "missing"
    # a correction keeps the first submission time
    sentinel.intake_reports(db, [report(wk(5), 5)], "form", "t2")
    rep = db.query(W2SentinelReport).filter_by(facility_code="SN-T-01", week_start=wk(5)).one()
    assert rep.first_submitted_at == ts and rep.submitted_by == "t2"
    assert db.query(W2SentinelCount).filter_by(report_id=rep.id).one().n == 5


def test_validation(db):
    r = sentinel.intake_reports(db, [
        {"facility_code": "NOPE", "week_start": wk(1).isoformat(), "counts": {"lws": {"0_4": 1}}},
        {"facility_code": "SN-T-01", "week_start": (TODAY + timedelta(days=30)).isoformat(), "counts": {"lws": {"0_4": 1}}},
        {"facility_code": "SN-T-01", "week_start": wk(1).isoformat(), "counts": {"bogus": {"0_4": 1}}},
        {"facility_code": "SN-T-01", "week_start": wk(1).isoformat(), "counts": {"lws": {"0_4": -2}}},
        {"facility_code": "SN-T-01", "week_start": wk(1).isoformat(), "counts": {}}], "form", "t")
    assert r["ok"] == 0 and r["rejected"] == 5
    ok = sentinel.intake_reports(db, [{"facility_code": "SN-T-01", "week_start": wk(1).isoformat(), "nil": True,
                                       "counts": {}}], "form", "t")
    assert ok["ok"] == 1


def test_rise_rule_and_signal(db):
    for k, n in ((3, 3), (2, 4)):
        sentinel.intake_reports(db, [report(wk(k), n)], "form", "t")
    sentinel.intake_reports(db, [report(wk(0), 12)], "form", "t")        # baseline weeks 4,5(5),3(3),2(4) mean ~4
    db.commit()
    f = sentinel.evaluate_rise(db, "SN-T-01", wk(0))
    assert f and f[0]["syndrome"] == "fever_lt7" and f[0]["severity"] in ("watch", "warning")
    sig = db.query(OhSignal).filter_by(source_module="H10", dedup_key=f"rise:SN-T-01:fever_lt7:{wk(0).isoformat()}").one()
    assert sig.pillar == "human" and sig.ward_id == 901
    sentinel.intake_reports(db, [report(wk(0), 12)], "form", "t")        # idempotent signal
    assert db.query(OhSignal).filter_by(source_module="H10", kind="sentinel_rise",
                                        dedup_key=sig.dedup_key).count() == 1


def test_no_rise_below_minimum(db):
    sentinel.upsert_facility(db, {"code": "SN-T-02", "kind": "chc", "name": "Quiet CHC", "ward_id": 902}, TODAY)
    for k, n in ((3, 1), (2, 1), (1, 1)):
        sentinel.intake_reports(db, [report(wk(k), n, "SN-T-02")], "form", "t")
    sentinel.intake_reports(db, [report(wk(0), 3, "SN-T-02")], "form", "t")      # tripled but under min_count
    assert sentinel.evaluate_rise(db, "SN-T-02", wk(0)) == []


def test_immediate_afp(db):
    sentinel.intake_reports(db, [{"facility_code": "SN-T-02", "week_start": wk(0).isoformat(),
                                  "counts": {"afp": {"5_14": 1}}}], "form", "t")
    sig = db.query(OhSignal).filter_by(source_module="H10", dedup_key=f"rise:SN-T-02:afp:{wk(0).isoformat()}").one()
    assert sig.severity == "alert"


def test_lab_signal_and_cluster(db):
    base = {"facility_code": "SN-PLB-01", "disease": "lepto", "test": "igm_elisa", "result": "positive",
            "sample_date": (TODAY - timedelta(days=3)).isoformat(), "ward_id": 905}
    r = sentinel.intake_lab(db, [{**base, "ref": "A1"}], "form", "t")
    assert r["ok"] == 1
    sig = db.query(OhSignal).filter(OhSignal.source_module == "H10", OhSignal.kind == "sentinel_lab_confirmed",
                                    OhSignal.ward_id == 905).one()
    assert sig.severity == "warning"
    sentinel.intake_lab(db, [{**base, "ref": "A2"}, {**base, "ref": "A3"}, {**base, "ref": "A1"}], "form", "t")
    db.refresh(sig)
    assert sig.severity == "alert"                                  # 3 positives in 14 days escalates one step
    neg = sentinel.intake_lab(db, [{**base, "ref": "N1", "result": "negative", "ward_id": 906}], "form", "t")
    assert neg["ok"] == 1 and not db.query(OhSignal).filter(OhSignal.ward_id == 906, OhSignal.source_module == "H10").count()
    bad = sentinel.intake_lab(db, [{**base, "disease": "nope"}, {**base, "test": "xx"}, {**base, "result": "maybe"}],
                              "form", "t")
    assert bad["rejected"] == 3


def test_weekly_counts_import(db):
    rows = sentinel.weekly_counts(db, "fever_lt7", wk(5))
    assert {"ward_id": 901, "week_start": wk(5), "n": 5} in rows
    assert all(r["week_start"] >= wk(5) for r in rows)
    assert sentinel.weekly_counts(db, "afp", wk(5))[0]["ward_id"] == 902


def test_reminders_are_drafts(db):
    sentinel.compute_compliance(db, TODAY)
    n = sentinel.build_reminders(db, TODAY)
    assert n >= 1
    assert sentinel.build_reminders(db, TODAY) == 0
    r = db.query(W2SentinelReminder).first()
    assert r.status == "draft" and "{" not in r.text_en
    out = sentinel.run_jobs(db, TODAY)
    assert out["poller"] == {"enabled": False}


# ------------------------------------------------------------------ HTTP

def test_roles(client):
    page = client.get("/oh/sentinel")
    assert page.status_code == 200
    for u in ("sn_asha", "sn_cit"):
        assert client.get("/api/w2/sentinel/summary", headers=auth(u)).status_code == 403
        assert client.post("/api/w2/sentinel/reports", headers=auth(u), json=[]).status_code == 403
    assert client.post("/api/w2/sentinel/reports", headers=auth("sn_sci"), json=[]).status_code == 403
    assert client.post("/api/w2/sentinel/facilities", headers=auth("sn_doc"), json={}).status_code == 403
    assert client.post("/api/w2/sentinel/run", headers=auth("sn_mo")).status_code == 403
    assert client.get("/api/w2/sentinel/reminders", headers=auth("sn_doc")).status_code == 403
    assert client.get("/api/w2/sentinel/summary").status_code in (401, 403)
    assert client.get("/api/w2/sentinel/summary", headers=auth("sn_vet")).status_code == 200


def test_form_post_and_summary(client):
    r = client.post("/api/w2/sentinel/reports", headers=auth("sn_doc"),
                    json={"facility_code": "SN-PHC-01", "week_start": wk(1).isoformat(),
                          "counts": {"lws": {"0_4": 2, "15_59": 6}, "ili": {"15_59": 9}}})
    assert r.status_code == 200 and r.json()["ok"] == 1
    # reporters cannot backdate
    ts = (datetime.utcnow() - timedelta(days=200)).isoformat()
    client.post("/api/w2/sentinel/reports", headers=auth("sn_doc"),
                json={"facility_code": "SN-PHC-02", "week_start": wk(1).isoformat(), "submitted_at": ts,
                      "counts": {"lws": {"0_4": 1}}})
    s = client.get("/api/w2/sentinel/summary", headers=auth("sn_mo")).json()
    assert s["cards"]["facilities"] >= 13 and s["cards"]["reported"] >= 2
    assert s["placeholder"] is True and s["headline"]
    comp = client.get("/api/w2/sentinel/compliance", headers=auth("sn_mo")).json()
    assert len(comp["weeks"]) == 8 and comp["rows"]
    assert client.get("/api/w2/sentinel/reminders", headers=auth("sn_mo")).status_code == 200


def test_suppression_in_trends_and_lab(client):
    client.post("/api/w2/sentinel/reports", headers=auth("sn_admin"),
                json={"facility_code": "SN-CHC-02", "week_start": wk(2).isoformat(), "counts": {"heat_illness": {"15_59": 2}}})
    t_mo = client.get("/api/w2/sentinel/trends?syndrome=heat_illness", headers=auth("sn_mo")).json()
    t_sci = client.get("/api/w2/sentinel/trends?syndrome=heat_illness", headers=auth("sn_sci")).json()
    assert [r["n"] for r in t_mo["by_ward"]] == [2]                 # mo sees names roles: exact
    assert [r["n"] for r in t_sci["by_ward"]] == [None]             # scientist: 1-4 hidden
    assert len(t_sci["series"]) == 8
    lab_sci = client.get("/api/w2/sentinel/lab", headers=auth("sn_sci")).json()
    assert "cases" not in lab_sci
    assert any(r["n"] is None for r in lab_sci["summary"] if r["ward_id"] == 905)
    lab_mo = client.get("/api/w2/sentinel/lab", headers=auth("sn_mo")).json()
    assert "cases" in lab_mo and all("name" not in c for c in lab_mo["cases"])
    assert client.get("/api/w2/sentinel/trends?syndrome=zzz", headers=auth("sn_mo")).status_code == 400


def test_csv_upload(client):
    csv_rep = ("facility_code,week_start,syndrome,age_band,n,unusual_text,nil\n"
               f"SN-PHC-03,{wk(1).isoformat()},fever_rash,5_14,3,Rash cluster near one school,\n"
               f"SN-PHC-03,{wk(1).isoformat()},fever_rash,15_59,2,,\n"
               f"SN-THQ-03,{wk(1).isoformat()},,,,,true\n"
               "NOPE,2026-01-05,lws,0_4,1,,\n")
    r = client.post("/api/w2/sentinel/reports/csv", headers=auth("sn_mo"),
                    files={"file": ("r.csv", csv_rep.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["ok"] == 2 and r.json()["rejected"] == 1
    csv_lab = ("ref,facility_code,disease,test,result,sample_date,ward_id,age_band\n"
               f"C1,SN-GLB-01,dengue,ns1,positive,{TODAY.isoformat()},910,15_59\n")
    r = client.post("/api/w2/sentinel/lab/csv", headers=auth("sn_lab"), files={"file": ("l.csv", csv_lab.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["ok"] == 1
    assert client.post("/api/w2/sentinel/lab/csv", headers=auth("sn_asha"),
                       files={"file": ("l.csv", csv_lab.encode(), "text/csv")}).status_code == 403
    for name in ("w2_sentinel_reports.csv", "w2_sentinel_lab.csv"):
        assert os.path.exists(os.path.join("templates", "csv", name))


def test_key_push(client, db):
    _, plain = connectors.make_key(db, "private lab chain", "ingest", ["w2_sentinel"], "sn_admin")
    _, other = connectors.make_key(db, "wrong scope", "ingest", ["oh_env"], "sn_admin")
    row = {"ref": "K1", "facility_code": "SN-PLB-01", "disease": "typhoid", "test": "culture", "result": "positive",
           "sample_date": TODAY.isoformat(), "ward_id": 911}
    assert client.post("/api/w2/sentinel/lab", headers={"X-API-Key": other}, json=[row]).status_code == 403
    assert client.post("/api/w2/sentinel/lab", headers={"X-API-Key": "nope"}, json=[row]).status_code == 401
    r = client.post("/api/w2/sentinel/lab", headers={"X-API-Key": plain}, json=[row])
    assert r.status_code == 200 and r.json()["ok"] == 1
    old = (datetime.utcnow() - timedelta(days=30)).isoformat()
    r = client.post("/api/w2/sentinel/reports", headers={"X-API-Key": plain},
                    json=[{"facility_code": "SN-CHC-01", "week_start": wk(3).isoformat(), "submitted_at": old,
                           "counts": {"ili": {"15_59": 1}}}])
    assert r.json()["ok"] == 1
    log = client.get("/api/w2/sentinel/intake", headers=auth("sn_mo")).json()
    assert log and log[0]["channel"] in ("push", "csv", "form")


def test_facility_admin_and_catalogue(client):
    r = client.post("/api/w2/sentinel/facilities", headers=auth("sn_admin"),
                    json={"code": "SN-X-9", "kind": "private_clinic", "name": "New clinic", "ward_id": 7, "report_day": 2})
    assert r.status_code == 200
    assert client.post("/api/w2/sentinel/facilities", headers=auth("sn_admin"),
                       json={"code": "SN-X-8", "kind": "zoo", "name": "x"}).status_code == 400
    fs = client.get("/api/w2/sentinel/facilities", headers=auth("sn_mo")).json()
    assert any(f["code"] == "SN-X-9" and f["report_day"] == 2 for f in fs)
    from app.onehealth import catalogue
    assert catalogue.by_code()["H10"]["href"] == "/oh/sentinel"
