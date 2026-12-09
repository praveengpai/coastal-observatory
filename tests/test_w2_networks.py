"""Wave 2 networks (E7/E8/E9 scale-up) and A8 market interface."""
import os
import tempfile
from datetime import date, datetime, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_w2_networks.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth.core_tables import OhFacility, OhSignal, OhSite  # noqa: E402
from app.onehealth.pilots_tables import PilotSample  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402
from app.wave2 import networks as N, networks_market as M  # noqa: E402
from app.wave2.networks_tables import NetSite  # noqa: E402

USERS = [("nw_admin", "admin"), ("nw_coord", "coordinator"), ("nw_sci", "scientist"), ("nw_lab", "lab"), ("nw_vet", "vet"),
         ("nw_jphn", "jphn"), ("nw_surv", "surveyor"), ("nw_asha", "asha"), ("nw_cit", "citizen"), ("nw_dso", "dso")]


@pytest.fixture(scope="module")
def db():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    from app.onehealth.common import seed_places
    seed_places(s)          # Wave 1 pilot sites (the process-wide seeded flag may belong to another test database)
    s.commit()
    yield s
    s.close()


@pytest.fixture(scope="module")
def client(db):
    return TestClient(app)


def auth(db, u):
    return {"Authorization": f"Bearer {make_token(db.get(m.User, u))}"}


def sigs(db, module):
    db.expire_all()
    return db.query(OhSignal).filter_by(source_module=module).all()


def test_tables_and_seed(client, db):
    r = client.get("/api/w2/networks/sites", headers=auth(db, "nw_sci"))
    assert r.status_code == 200
    sites = r.json()["sites"]
    streams = {s["stream"] for s in sites}
    assert streams == {"canal", "bathing", "landing", "market"}
    assert {s["code"] for s in sites} >= {"CAN-01", "LND-01", "CAN-101", "MKT-101"}     # Wave 1 pilots linked + placeholders
    assert {s["area"] for s in sites if s["area"]} == {"KOCHI", "ERN", "ALP", "KLM"}
    n = len(sites)
    assert len(client.get("/api/w2/networks/sites", headers=auth(db, "nw_sci")).json()["sites"]) == n     # idempotent seed
    assert N.run_jobs(db)["seed"] == {"sites": 0, "linked_pilot": 0, "clam_beds": 0}


def test_roles(client, db):
    for u in ("nw_asha", "nw_cit"):
        assert client.get("/api/w2/networks/summary", headers=auth(db, u)).status_code == 403
    assert client.post("/api/w2/networks/sites", headers=auth(db, "nw_vet"), json={"stream": "canal", "name": "x"}).status_code == 403
    assert client.get("/oh/networks").status_code == 200 and client.get("/oh/market").status_code == 200


def test_add_site_creates_new_rows_only(client, db):
    # existing confirmed row must stay untouched
    db.add(OhSite(code="CAN-777", kind="canal", name="Confirmed canal", lat=1.0, lon=2.0, placeholder=False))
    db.commit()
    r = client.post("/api/w2/networks/sites", headers=auth(db, "nw_sci"),
                    json={"stream": "canal", "name": "New drain", "area": "ALP", "frequency": "weekly", "team": "TEAM-ALP",
                          "start_date": "2027-01-04", "lat": 9.5, "lon": 76.3})
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    assert code.startswith("CAN-") and r.json()["frequency"] == "weekly"
    db.expire_all()
    assert db.get(OhSite, code).name == "New drain"
    # a site that already exists is only linked, never modified (the API auto-registers unregistered pilot sites too)
    db.add(OhSite(code="CAN-790", kind="canal", name="Confirmed canal 2", lat=1.0, lon=2.0, placeholder=False))
    db.commit()
    n = N.add_site(db, {"stream": "canal", "oh_site_code": "CAN-790", "name": "SHOULD NOT RENAME", "area": "KLM", "lat": 5}, "t")
    db.commit()
    db.expire_all()
    s = db.get(OhSite, "CAN-790")
    assert (s.name, s.lat, s.placeholder, n.area_code) == ("Confirmed canal 2", 1.0, False, "KLM")
    assert client.get("/api/w2/networks/sites", headers=auth(db, "nw_sci")).status_code == 200
    db.expire_all()
    assert db.get(OhSite, "CAN-777").name == "Confirmed canal"                      # auto-registered, untouched
    assert client.post("/api/w2/networks/sites", headers=auth(db, "nw_coord"), json={"stream": "canal", "oh_site_code": "CAN-777"}).status_code == 422
    assert client.post("/api/w2/networks/sites", headers=auth(db, "nw_sci"), json={"stream": "bathing", "oh_site_code": "CAN-777"}).status_code == 422
    assert client.post("/api/w2/networks/sites", headers=auth(db, "nw_sci"), json={"stream": "canal", "name": "q", "frequency": "daily"}).status_code == 422
    assert client.post("/api/w2/networks/sites", headers=auth(db, "nw_sci"), json={"stream": "canal", "name": "q", "area": "ZZZ"}).status_code == 422


def test_csv_sites_and_patch(client, db):
    csv = "stream,name,area,frequency\nlanding,CSV landing,ERN,monthly\nbogus,x,ERN,monthly\n"
    r = client.post("/api/w2/networks/sites/csv", headers=auth(db, "nw_admin"), files={"file": ("s.csv", csv, "text/csv")}).json()
    assert r["saved"] == 1 and len(r["errors"]) == 1
    sid = db.query(NetSite).filter_by(stream="landing").order_by(NetSite.id.desc()).first().id
    p = client.patch(f"/api/w2/networks/sites/{sid}", headers=auth(db, "nw_sci"), json={"frequency": "weekly", "team": "T9"})
    assert p.json()["frequency"] == "weekly" and p.json()["team"] == "T9"
    assert client.patch(f"/api/w2/networks/sites/{sid}", headers=auth(db, "nw_vet"), json={"active": False}).status_code == 403


def test_periods():
    start = date(2027, 1, 4)       # a Monday
    assert N.period_bounds("weekly", start, date(2027, 1, 10)) == (date(2027, 1, 4), date(2027, 1, 10))
    assert N.period_bounds("fortnightly", start, date(2027, 1, 20)) == (date(2027, 1, 18), date(2027, 1, 31))
    assert N.period_bounds("monthly", start, date(2027, 2, 15)) == (date(2027, 2, 1), date(2027, 2, 28))
    assert len(N.periods_between("weekly", start, start, date(2027, 1, 31))) == 4


def _sample(db, site, d):
    code = f"T{site}{d:%m%d}"
    db.add(PilotSample(sample_code=code, oh_site_code=site, matrix="water", collected_at=datetime.combine(d, datetime.min.time()), status="tested"))
    db.commit()


def test_compliance_and_overdue(db):
    s = db.query(NetSite).filter_by(ref_code="CAN-101").one()
    s.start_date = date(2027, 1, 4)
    s.frequency = "weekly"
    db.commit()
    for d in (date(2027, 1, 5), date(2027, 1, 13)):         # weeks 1 and 2 done, 3 and 4 missed
        _sample(db, "CAN-101", d)
    rows = {r["code"]: r for r in N.compliance(db, date(2027, 2, 2), 60, stream="canal")}
    r = rows["CAN-101"]
    assert (r["expected"], r["done"], r["pct"]) == (4, 2, 50) and r["last_sample"] == "2027-01-13"
    assert r["status"] == "overdue" and r["overdue_days"] == (date(2027, 2, 2) - date(2027, 1, 22)).days
    ok = N.compliance(db, date(2027, 1, 16), 30, stream="canal")
    assert {x["code"]: x for x in ok}["CAN-101"]["status"] == "ok"
    assert "CAN-101" in [x["code"] for x in N.overdue(list(rows.values()))]
    # QC-rejected citizen sample must not count
    db.add(PilotSample(sample_code="TREJ1", oh_site_code="CAN-102", matrix="water", collected_at=datetime(2027, 1, 20), status="qc_rejected"))
    db.commit()
    assert {x["code"]: x for x in N.compliance(db, date(2027, 2, 2), 60, stream="canal")}["CAN-102"]["last_sample"] is None
    cov = [c for c in N.coverage(db, list(rows.values())) if c["area"] == "KOCHI" and c["stream"] == "canal"][0]
    assert cov["sites"] >= 2 and cov["target"] == 4 and cov["coverage_pct"] == round(100 * min(cov["sites"], 4) / 4)


def test_overdue_job_signal(db):
    out = N.run_jobs(db, date(2027, 3, 15))
    assert out["overdue_signals"] > 0 and out["poll"] == {"enabled": False}
    assert any(s.kind == "sampling_overdue" for s in sigs(db, "E7"))
    assert N.run_jobs(db, date(2027, 3, 15))["seed"]["sites"] == 0


def test_summary_endpoint(client, db):
    r = client.get("/api/w2/networks/summary?days=90", headers=auth(db, "nw_dso"))
    assert r.status_code == 200
    b = r.json()
    assert b["placeholder"] is True and "headline" in b and b["coverage"]
    assert client.get("/api/w2/networks/overdue", headers=auth(db, "nw_sci")).status_code == 200
    assert client.get("/api/w2/networks/config", headers=auth(db, "nw_sci")).json()["seafood_tests"]


def test_seafood_exceedances_and_signals(client, db):
    h = auth(db, "nw_lab")
    rows = [{"lot_code": "SF1", "test_code": "histamine", "value": 250, "matrix": "fish", "oh_site_code": "LND-01", "sampled_on": "2027-02-01"},
            {"lot_code": "SF1", "test_code": "mercury", "value": 0.2, "matrix": "fish", "oh_site_code": "LND-01"},
            {"lot_code": "SF2", "test_code": "formalin", "result": "pos", "facility_code": "MKT-101"},
            {"lot_code": "SF3", "test_code": "cadmium", "value": 3.0, "clam_bed_code": "CLB-01"},
            {"lot_code": "SF4", "test_code": "lead", "value": "abc", "oh_site_code": "LND-01"},
            {"lot_code": "SF5", "test_code": "arsenic", "value": 1, "oh_site_code": "LND-01"},
            {"lot_code": "SF6", "test_code": "lead", "value": 1}]
    r = client.post("/api/w2/networks/seafood/results", headers=h, json={"rows": rows}).json()
    assert r["saved"] == 4 and len(r["errors"]) == 3 and r["exceedances"] == 3 and r["signals"] == 3
    e9 = {s.dedup_key: s for s in sigs(db, "E9")}
    assert e9["sf:SF1:histamine"].severity == "alert"              # 250 / 100 >= 2x
    assert e9["sf:SF2:formalin"].severity == "warning"
    assert e9["sf:SF3:cadmium"].severity == "alert"                # 3.0 vs clam limit 1.0
    assert "sf:SF1:mercury" not in e9
    assert client.post("/api/w2/networks/seafood/results", headers=h, json=rows).json()["saved"] == 4     # upsert, no dupes
    assert len(sigs(db, "E9")) == len(e9)
    ex = client.get("/api/w2/networks/seafood/exceedances", headers=auth(db, "nw_sci")).json()["exceedances"]
    assert {x["lot_code"] for x in ex} == {"SF1", "SF2", "SF3"}
    assert client.post("/api/w2/networks/seafood/results", headers=auth(db, "nw_vet"), json=rows).status_code == 403
    assert client.post("/api/w2/networks/seafood/results", json=rows).status_code in (401, 403)
    beds = client.get("/api/w2/networks/clam-beds", headers=auth(db, "nw_sci")).json()["beds"]
    assert {b["code"]: b for b in beds}["CLB-01"]["exceeded"] == 1
    # seafood sampling counts as done for the landing centre
    assert db.query(NetSite).filter_by(ref_code="LND-01").one() is not None
    assert {date(2027, 2, 1), date.today()} <= set(N.done_dates(db, [db.query(NetSite).filter_by(ref_code="LND-01").one()])[("landing", "LND-01")])


def test_seafood_csv_and_template(client, db):
    csv = open("templates/csv/w2_networks_seafood.csv").read()
    r = client.post("/api/w2/networks/seafood/results/csv", headers=auth(db, "nw_sci"), files={"file": ("a.csv", csv, "text/csv")}).json()
    assert r["saved"] == 4 and not r["errors"] and r["exceedances"] == 0
    assert client.post("/api/w2/networks/seafood/results/csv", headers=auth(db, "nw_vet"), files={"file": ("a.csv", csv, "text/csv")}).status_code == 403
    sites_csv = open("templates/csv/w2_networks_sites.csv").read()
    r = client.post("/api/w2/networks/sites/csv", headers=auth(db, "nw_admin"), files={"file": ("a.csv", sites_csv, "text/csv")}).json()
    assert r["saved"] == 3 and not r["errors"]


def test_inspection_score_maths():
    best = {i["key"]: max(i["options"], key=i["options"].get) for i in M.checklist("poultry_shop")}
    assert M.compute_score("poultry_shop", best)[0] == 100.0
    worst = {i["key"]: min(i["options"], key=i["options"].get) for i in M.checklist("poultry_shop")}
    assert M.compute_score("poultry_shop", worst)[0] == 0.0
    sc, n, missing = M.compute_score("fish_market", {"hygiene_floor": "ok", "hygiene_surfaces": "fail"})
    assert sc == 50.0 and n == 2 and "licence_seen" in missing
    assert "live_bird_handling" not in [i["key"] for i in M.checklist("fish_market")]
    with pytest.raises(ValueError):
        M.compute_score("fish_market", {"live_bird_handling": "ok"})
    with pytest.raises(ValueError):
        M.compute_score("fish_market", {"hygiene_floor": "great"})
    with pytest.raises(ValueError):
        M.compute_score("fish_market", {})
    assert [M.score_level(x) for x in (95, 70, 45, 10)] == ["normal", "watch", "warning", "alert"]


def test_market_registry_inspections_scores(client, db):
    reg = client.post("/api/w2/market/facilities", headers=auth(db, "nw_vet"),
                      json={"subtype": "poultry_shop", "name": "Test poultry shop", "area": "KOCHI", "licence_no": "L1", "ward_id": 12})
    assert reg.status_code == 200, reg.text
    code = reg.json()["code"]
    db.expire_all()
    f = db.get(OhFacility, code)
    assert f.kind == "market" and f.district_code == "07"
    sl = client.post("/api/w2/market/facilities", headers=auth(db, "nw_jphn"), json={"subtype": "slaughter_point", "name": "Slaughter pt", "area": "ALP"}).json()
    assert db.get(OhFacility, sl["code"]).kind == "slaughter"
    assert client.post("/api/w2/market/facilities", headers=auth(db, "nw_asha"), json={"subtype": "poultry_shop", "name": "x"}).status_code == 403
    assert client.post("/api/w2/market/facilities", headers=auth(db, "nw_vet"), json={"subtype": "zoo", "name": "x"}).status_code == 422
    bad = {"hygiene_floor": "fail", "hygiene_surfaces": "fail", "water_source": "unknown", "waste_disposal": "none", "licence_seen": "not_seen",
           "live_bird_handling": "fail"}
    d1 = (date.today() - timedelta(days=30)).isoformat()
    r1 = client.post("/api/w2/market/inspections", headers=auth(db, "nw_vet"), json={"facility_code": code, "inspected_on": d1, "answers": bad}).json()
    assert r1["level"] == "alert" and r1["score"] == 0
    assert client.post("/api/w2/market/inspections", headers=auth(db, "nw_surv"), json={"facility_code": code}).status_code == 403   # surveyor whitelist in security.py
    r2 = client.post("/api/w2/market/inspections", headers=auth(db, "nw_jphn"), json={"facility_code": code, "answers": {
        "hygiene_floor": "ok", "hygiene_surfaces": "ok", "water_source": "piped", "waste_disposal": "covered_bin_daily", "licence_seen": "valid",
        "live_bird_handling": "ok"}})
    assert r2.status_code == 200, r2.text
    r2 = r2.json()
    assert r2["score"] == 100 and r2["level"] == "normal"
    a8 = [s for s in sigs(db, "A8") if s.dedup_key == f"insp:{code}"]
    assert len(a8) == 1 and a8[0].severity == "alert"
    assert client.post("/api/w2/market/inspections", headers=auth(db, "nw_dso"), json={"facility_code": code, "answers": bad}).status_code == 403
    assert client.post("/api/w2/market/inspections", headers=auth(db, "nw_vet"), json={"facility_code": code, "answers": {"cold_chain": "ok", "x": "y"}}).status_code == 422
    sc = {s["code"]: s for s in client.get("/api/w2/market/scores", headers=auth(db, "nw_dso")).json()["scores"]}[code]
    assert sc["score"] == 100 and sc["change"] == 100 and len(sc["history"]) == 2 and sc["licence"] == "valid"
    ins_dso = client.get(f"/api/w2/market/inspections?facility={code}", headers=auth(db, "nw_dso")).json()["inspections"]
    ins_vet = client.get(f"/api/w2/market/inspections?facility={code}", headers=auth(db, "nw_jphn")).json()["inspections"]
    assert all(i["inspector"] is None for i in ins_dso) and any(i["inspector"] == "nw_vet" for i in ins_vet)
    assert client.get("/api/w2/market/scores", headers=auth(db, "nw_cit")).status_code == 403


def test_sample_links_make_market_compliance(client, db):
    code = db.query(M.MarketFacility).filter_by(subtype="fish_market").first().facility_code
    _sample(db, "CAN-01", date.today())
    smp = f"TCAN-01{date.today():%m%d}"
    r = client.post("/api/w2/market/links", headers=auth(db, "nw_vet"), json={"facility_code": code, "sample_code": smp})
    assert r.status_code == 200
    assert client.post("/api/w2/market/links", headers=auth(db, "nw_vet"), json={"facility_code": code, "sample_code": smp}).status_code == 422
    assert client.post("/api/w2/market/links", headers=auth(db, "nw_vet"), json={"facility_code": code, "sample_code": "NOPE"}).status_code == 422
    assert client.get(f"/api/w2/market/links?facility={code}", headers=auth(db, "nw_sci")).json()["links"][0]["sample_code"] == smp
    ns = db.query(NetSite).filter_by(stream="market", ref_code=code).first()
    if ns:
        assert date.today() in N.done_dates(db, [ns])[("market", code)]


def test_dieoff_reports_raise_a8_and_a5(client, db):
    code = db.query(M.MarketFacility).filter_by(subtype="poultry_shop").first().facility_code
    h = auth(db, "nw_vet")
    r = client.post("/api/w2/market/reports", headers=h, json={"facility_code": code, "kind": "poultry_dieoff", "n_dead": 12, "n_sick": 3}).json()
    assert r["severity"] == "warning" and r["signals"] == 2
    a8 = [s for s in sigs(db, "A8") if s.kind == "market_dieoff"]
    a5 = [s for s in sigs(db, "A5") if s.kind == "poultry_dieoff_market"]
    assert len(a8) == 1 and len(a5) == 1 and a5[0].detail["origin"] == "A8" and a5[0].pillar == "animal"
    big = client.post("/api/w2/market/reports", headers=h, json={"facility_code": code, "kind": "poultry_dieoff", "n_dead": 80}).json()
    assert big["severity"] == "alert"
    sick = client.post("/api/w2/market/reports", headers=h, json={"facility_code": code, "kind": "sick_animals", "species": "goat", "n_sick": 2}).json()
    assert sick["severity"] == "watch" and sick["signals"] == 1               # not poultry: no A5 mirror
    for bad in ({"kind": "poultry_dieoff"}, {"kind": "nope", "n_dead": 1}, {"kind": "sick_birds", "species": "dragon", "n_sick": 1}):
        assert client.post("/api/w2/market/reports", headers=h, json={"facility_code": code, **bad}).status_code == 422
    assert client.post("/api/w2/market/reports", headers=auth(db, "nw_asha"), json={"facility_code": code, "kind": "poultry_dieoff", "n_dead": 1}).status_code == 403
    rows = client.get("/api/w2/market/reports", headers=auth(db, "nw_dso")).json()["reports"]
    assert rows and all(x["reporter"] is None for x in rows)


def test_market_summary_suppresses_small_ward_counts(client, db):
    s = client.get("/api/w2/market/summary", headers=auth(db, "nw_dso")).json()
    assert s["total"] >= 3 and s["reports"] >= 3 and "headline" in s
    wards = {w["ward_id"]: w["n"] for w in s["ward_animals_affected"]}
    assert all(n is None or n >= 5 for n in wards.values())
    pii = client.get("/api/w2/market/summary", headers=auth(db, "nw_vet")).json()
    assert pii["total"] == s["total"]
    assert M.suppress(3, False) is None and M.suppress(3, True) == 3


def test_placeholders_and_catalogue():
    from app.onehealth import catalogue
    from app.wave2 import config
    assert {"areas", "sites", "seafood_tests", "checklist", "thresholds", "poller"} <= set(config.placeholders("networks"))
    assert not N.cfg()["poller"]["enabled"]
    by = catalogue.by_code()
    assert by["A8"]["href"] == "/oh/market" and by["E9"]["href"] == "/oh/networks"
