"""A1 census, A2 events, A3 vet sentinel (docs/OH_ANIMAL.md)."""
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_animal.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import idsp, models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import animal as A  # noqa: E402
from app.onehealth.core_tables import AnimalEvent, AnimalHolding, OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

SITE = "ANM"
USERS = [("an_admin", "admin", "*"), ("an_vet", "vet", "*"), ("an_asha", "asha", SITE), ("an_sci", "scientist", "*"),
         ("an_citizen", "citizen", "*"), ("an_ward", "ward", SITE), ("an_coord", "coordinator", "*")]
W1, W2 = 9101, 9102


def hh(n):
    return f"ANM-{n:03d}"


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    s.merge(m.Site(code=SITE, label="Animal test", site_type="village", lat=9.9, lon=76.2, active=True))
    for u, role, sites in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites=sites, password_hash=hash_password("test-password-1")))
    for n in range(1, 13):
        s.merge(m.Household(hh_id=hh(n), site_code=SITE, code_scheme="legacy", status="active", lat=9.9, lon=76.2,
                            current_ward_id=W1 if n <= 8 else W2))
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


def sigs(db, module, **kw):
    db.expire_all()
    return db.query(OhSignal).filter_by(source_module=module, **kw).all()


def test_census_upsert_and_coverage(client, db):
    for n in range(1, 8):       # 7 households in ward W1 keep dogs: 14 dogs, 7 vaccinated
        r = client.post("/api/oh/animal/census", headers=auth("an_asha"), json={"hh_id": hh(n), "animals": [
            {"species": "dog", "count": 2, "vaccinated": 1 if n <= 7 else 0, "vaccine": "rabies"},
            {"species": "chicken", "count": 10, "housing": "free_range", "near_water_source_m": 20 if n <= 6 else 200}]})
        assert r.status_code == 200, r.text
    # upsert: same household and species again changes the row, does not add one
    r = client.post("/api/oh/animal/census", headers=auth("an_asha"),
                    json={"hh_id": hh(1), "animals": [{"species": "dog", "count": 2, "vaccinated": 2, "vaccine": "rabies"}]})
    assert r.json()["updated"] == 1 and r.json()["created"] == 0
    assert db.query(AnimalHolding).filter_by(hh_id=hh(1), species="dog").count() == 1
    row = db.query(AnimalHolding).filter_by(hh_id=hh(1), species="dog").one()
    assert row.ward_id == W1 and row.site_code == SITE
    rows = client.get("/api/oh/animal/census/summary?ward=%d" % W1, headers=auth("an_admin")).json()["rows"]
    dog = next(x for x in rows if x["species"] == "dog")
    assert dog["households"] == 7 and dog["animals"] == 14
    assert dog["rabies_vaccination_pct"] == round(100 * 8 / 14, 1)
    ch = next(x for x in rows if x["species"] == "chicken")
    assert ch["poultry_near_water"] == 6
    assert client.post("/api/oh/animal/census", headers=auth("an_asha"), json={"hh_id": "NOPE-1", "animals": []}).status_code == 404
    assert client.post("/api/oh/animal/census", headers=auth("an_asha"),
                       json={"hh_id": hh(1), "animals": [{"species": "dog", "count": 1, "vaccinated": 3}]}).status_code == 422


def test_census_csv_upload(client, db):
    csv_text = "hh_id,species,count,vaccinated,vaccine,housing\n%s,cat,2,1,rabies,free_range\nBAD-1,cat,1,,,\n" % hh(9)
    r = client.post("/api/oh/animal/census/upload", headers=auth("an_asha"), files={"file": ("c.csv", csv_text, "text/csv")})
    assert r.status_code == 200 and r.json()["rows"] == 1 and len(r.json()["errors"]) == 1
    assert db.query(AnimalHolding).filter_by(hh_id=hh(9), species="cat").count() == 1


def test_census_suppression_and_privacy(client, db):
    admin = client.get("/api/oh/animal/census/summary?ward=%d" % W2, headers=auth("an_admin")).json()["rows"]
    sci = client.get("/api/oh/animal/census/summary?ward=%d" % W2, headers=auth("an_sci")).json()["rows"]
    a = next(x for x in admin if x["species"] == "cat")
    s = next(x for x in sci if x["species"] == "cat")
    assert a["households"] == 1 and s["households"] is None and s["animals"] is None and s["suppressed"]
    # big cell is visible to the scientist
    big = next(x for x in client.get("/api/oh/animal/census/summary?ward=%d" % W1, headers=auth("an_sci")).json()["rows"] if x["species"] == "dog")
    assert big["households"] == 7
    # household list: scientist denied; vet sees codes, no names
    assert client.get("/api/oh/animal/census/households", headers=auth("an_sci")).status_code == 403
    v = client.get("/api/oh/animal/census/households?ward=%d" % W1, headers=auth("an_vet"))
    assert v.status_code == 200 and v.json()["households"][0]["hh_id"].startswith("ANM-")
    assert "name" not in v.text.lower().replace("species", "")
    assert client.post("/api/oh/animal/census", headers=auth("an_citizen"), json={"hh_id": hh(1), "animals": []}).status_code == 403


def test_event_intake_idempotent(client, db):
    body = {"ref": "t-ev-1", "kind": "sick_animal", "species": "goat", "n_sick": 2, "hh_id": hh(1), "signs": ["fever", "drooling"]}
    a = client.post("/api/oh/animal/events", headers=auth("an_asha"), json=body)
    b = client.post("/api/oh/animal/events", headers=auth("an_asha"), json=body)
    assert a.json()["created"] is True and b.json()["created"] is False and a.json()["id"] == b.json()["id"]
    assert db.query(AnimalEvent).filter_by(ref="t-ev-1").count() == 1
    ev = db.query(AnimalEvent).filter_by(ref="t-ev-1").one()
    assert ev.ward_id == W1 and ev.signs == "fever drooling"
    assert client.post("/api/oh/animal/events", headers=auth("an_asha"), json={"kind": "nonsense"}).status_code == 422
    assert client.post("/api/oh/animal/events", headers=auth("an_asha"), json={"kind": "sick_animal"}).status_code == 422
    # households hidden for roles without household codes
    lst = client.get("/api/oh/animal/events", headers=auth("an_sci")).json()["events"]
    assert all(e["hh_id"] is None for e in lst)
    assert any(e["hh_id"] for e in client.get("/api/oh/animal/events", headers=auth("an_vet")).json()["events"])


def test_ingest_from_reports(client, db):
    today = date.today()
    mk = lambda iid, ev, **data: m.Report(instance_id=iid, form_id="obs_report_onehealth", site_code=SITE, hh_id=hh(2),  # noqa: E731
                                           reporter_role="volunteer", reported_on=today, events=ev, data=data)
    db.merge(mk("rp-1", "animal_died", species="poultry", n_animals=4, first_seen=today.isoformat(), description="hens dying"))
    db.merge(mk("rp-2", "fish_kill rats", n_animals=30, first_seen=today.isoformat()))
    db.merge(mk("rp-3", "mosquito", first_seen=today.isoformat()))
    db.commit()
    out = client.post("/api/oh/animal/events/ingest", headers=auth("an_admin"))
    assert out.status_code == 200 and out.json()["created"] >= 3     # shared DB: other files' reports may be ingested too
    assert client.post("/api/oh/animal/events/ingest", headers=auth("an_admin")).json()["created"] == 0
    assert client.post("/api/oh/animal/events/ingest", headers=auth("an_vet")).status_code == 403
    e1 = db.query(AnimalEvent).filter_by(ref="report:rp-1").one()
    assert e1.kind == "poultry_dieoff" and e1.n_dead == 4 and e1.source == "report_form" and e1.ward_id == W1
    assert db.query(AnimalEvent).filter_by(ref="report:rp-2").one().kind == "fish_kill"
    assert db.query(AnimalEvent).filter_by(ref="report:rp-2#rats").one().kind == "rodent_sighting"
    assert db.query(AnimalEvent).filter(AnimalEvent.ref.like("report:rp-3%")).count() == 0
    assert db.query(AnimalEvent).filter(AnimalEvent.ref.in_(["report:rp-1", "report:rp-2", "report:rp-2#rats"])).count() == 3


def test_mortality_signals_once(client, db):
    for i, n in enumerate((2, 2, 1)):      # ward W2: 5 ducks dead over 3 events, each under 3
        r = client.post("/api/oh/animal/events", headers=auth("an_vet"),
                        json={"ref": f"mort-{i}", "kind": "duck_dieoff", "species": "duck", "n_dead": n, "hh_id": hh(10 + i)})
        assert r.status_code == 200
    ward_sigs = [s for s in sigs(db, "A2", kind="unusual_mortality") if s.dedup_key.startswith(f"mort7:{W2}:duck")]
    assert len(ward_sigs) == 1 and ward_sigs[0].severity == "warning"
    client.post("/api/oh/animal/events", headers=auth("an_vet"),
                json={"ref": "mort-3", "kind": "duck_dieoff", "species": "duck", "n_dead": 1, "hh_id": hh(10)})
    assert len([s for s in sigs(db, "A2", kind="unusual_mortality") if s.dedup_key.startswith(f"mort7:{W2}:duck")]) == 1
    # one household event with 3 dead
    r = client.post("/api/oh/animal/events", headers=auth("an_asha"),
                    json={"ref": "mort-hh", "kind": "dead_animal", "species": "goat", "n_dead": 3, "hh_id": hh(3)})
    assert [s for s in sigs(db, "A2") if s.dedup_key == f"mort3:{r.json()['id']}"]


def test_verify_and_rabid_signal(client, db):
    r = client.post("/api/oh/animal/events", headers=auth("an_asha"),
                    json={"ref": "rab-1", "kind": "rabid_suspect", "species": "dog", "hh_id": hh(4)})
    eid = r.json()["id"]
    assert not sigs(db, "A2", kind="rabid_suspect")
    assert client.post(f"/api/oh/animal/events/{eid}/review", headers=auth("an_asha"), json={"action": "verify"}).status_code == 403
    assert client.post(f"/api/oh/animal/events/{eid}/review", headers=auth("an_vet"), json={"action": "verify"}).status_code == 200
    s = sigs(db, "A2", kind="rabid_suspect")
    assert len(s) == 1 and s[0].severity == "alert"
    r2 = client.post("/api/oh/animal/events", headers=auth("an_asha"), json={"ref": "rab-2", "kind": "dog_bite", "species": "dog", "hh_id": hh(5)})
    assert client.post(f"/api/oh/animal/events/{r2.json()['id']}/review", headers=auth("an_coord"), json={"action": "discard"}).json()["status"] == "discarded"
    ov = client.get("/api/oh/animal/overview", headers=auth("an_vet")).json()
    assert ov["headline_counts"]["rabies_followup"] >= 1 and ov["vet"]["placeholder"] is True


def test_vet_week_nil_and_completeness(client, db):
    cur = idsp.week_start(date.today())
    w1 = cur - timedelta(weeks=1)
    r = client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": (w1 + timedelta(days=3)).isoformat(),
        "counts": [{"species": "dog", "syndrome": "dog_bite", "n": 2}, {"species": "cattle", "syndrome": "respiratory", "n": 1}]})
    assert r.status_code == 200 and r.json()["week_start"] == w1.isoformat()
    # resubmit replaces
    r = client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": w1.isoformat(),
        "counts": [{"species": "dog", "syndrome": "dog_bite", "n": 3}]})
    assert len(r.json()["counts"]) == 1
    w2 = cur - timedelta(weeks=2)
    assert client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": w2.isoformat(), "nil": True}).json()["nil"] is True
    assert client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": w2.isoformat(), "nil": True,
        "counts": [{"species": "dog", "syndrome": "dog_bite", "n": 1}]}).status_code == 422
    assert client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": w2.isoformat()}).status_code == 422
    assert client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": (cur + timedelta(weeks=1)).isoformat(), "nil": True}).status_code == 422
    c = client.get("/api/oh/animal/vet/weeks?weeks=8", headers=auth("an_vet")).json()
    assert c["completeness"]["submitted"] == 2 and c["completeness"]["completeness_pct"] == 25 and c["partner"]["placeholder"]
    assert c["completeness"]["timeliness_pct"] in (0, 50, 100)


def test_vet_late_report(db):
    ws = idsp.week_start(date.today()) - timedelta(weeks=5)
    A.save_vet_week(db, "VET-LATE", ws, True, [], [], "x", now=datetime.combine(ws + timedelta(days=12), datetime.min.time()))
    db.commit()
    c = A.completeness(db, "VET-LATE")
    assert c["submitted"] == 1 and c["on_time"] == 0 and c["timeliness_pct"] == 0


def test_baseline_rule_and_dx_signals(client, db):
    fac, cur = "VET-BASE", idsp.week_start(date.today())
    for i, n in enumerate((1, 2, 1, 2, 1, 2, 1, 2)):
        A.save_vet_week(db, fac, cur - timedelta(weeks=9 - i), False, [{"species": "poultry", "syndrome": "poultry_mortality", "n": n}], [], "x")
    db.commit()
    assert not sigs(db, "A3")
    A.save_vet_week(db, fac, cur - timedelta(weeks=1), False, [{"species": "poultry", "syndrome": "poultry_mortality", "n": 3}], [], "x")
    db.commit()
    assert not sigs(db, "A3", kind="vet_syndrome_rise")        # 3 is not above max(3, mean+2sd)
    A.save_vet_week(db, fac, cur - timedelta(weeks=1), False, [{"species": "poultry", "syndrome": "poultry_mortality", "n": 5}], [], "x")
    db.commit()
    s = sigs(db, "A3", kind="vet_syndrome_rise")
    assert len(s) == 1 and s[0].severity == "watch"
    A.save_vet_week(db, fac, cur - timedelta(weeks=1), False, [{"species": "poultry", "syndrome": "poultry_mortality", "n": 5}], [], "x")
    db.commit()
    assert len(sigs(db, "A3", kind="vet_syndrome_rise")) == 1
    # diagnoses
    r = client.post("/api/oh/animal/vet/weeks", headers=auth("an_vet"), json={"week_start": cur.isoformat(), "diagnoses": [
        {"disease": "avian_influenza", "species": "poultry"}, {"disease": "brucellosis", "species": "cattle"}, {"disease": "other"}]})
    assert r.status_code == 200
    sev = {s.detail["disease"]: s.severity for s in sigs(db, "A3", kind="vet_confirmed_dx")}
    assert sev == {"avian_influenza": "alert", "brucellosis": "warning"}


def test_vet_csv_upload(client, db):
    ws = (idsp.week_start(date.today()) - timedelta(weeks=3)).isoformat()
    txt = f"facility_code,week_start,nil,species,syndrome,n\nVET-01,{ws},,dog,dog_bite,2\nVET-01,{ws},,pig,skin,1\n"
    r = client.post("/api/oh/animal/vet/upload?kind=counts", headers=auth("an_vet"), files={"file": ("v.csv", txt, "text/csv")})
    assert r.json()["weeks"] == 1 and not r.json()["errors"]
    wk = client.get(f"/api/oh/animal/vet/weeks/{ws}", headers=auth("an_vet")).json()
    assert len(wk["counts"]) == 2


def test_vet_role_denials(client):
    body = {"week_start": idsp.week_start(date.today()).isoformat(), "nil": True}
    for u in ("an_citizen", "an_ward", "an_asha", "an_sci"):
        assert client.post("/api/oh/animal/vet/weeks", headers=auth(u), json=body).status_code == 403, u
    assert client.get("/api/oh/animal/vet/weeks", headers=auth("an_citizen")).status_code == 403
    assert client.get("/api/oh/animal/vet/weeks", headers={}).status_code == 401
    assert client.get("/oh/vet").status_code == 200 and client.get("/oh/animal").status_code == 200


def test_brain_module(db):
    from app.brain import engine
    out = engine.refresh(db, modules=["oh_animal"])
    assert "error" not in out["modules"]["oh_animal"], out
