"""X6 One Health AMR: intake (JSON, CSV), bad codes, Wilson CI maths, role sector limits, suppression, signals,
report shape, Tricycle CSV export without identifiers, brain module."""
import csv
import io
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_amr.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import engine, registry  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import amr  # noqa: E402
from app.onehealth.core_tables import OhSignal  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = {"amr_admin": "admin", "amr_lab": "lab", "amr_vet": "vet", "amr_mo": "mo", "amr_sci": "scientist",
         "amr_ward": "ward"}
TODAY = date.today()
Q = amr.quarter_of(TODAY)


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role in USERS.items():
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.merge(m.Household(hh_id="AMR-001", status="active", code_scheme="legacy", current_ward_id=7001))
    s.commit()
    s.close()
    return TestClient(app)


def H(u):
    s = SessionLocal()
    try:
        return {"Authorization": "Bearer " + make_token(s.get(m.User, u))}
    finally:
        s.close()


def sample(code, sector="environment", matrix="water_household", ward=7001, d=None, **kw):
    return {"sample_code": code, "sector": sector, "matrix": matrix, "ward_id": ward,
            "collected_on": (d or TODAY).isoformat(), "lab": "LAB-X", **kw}


def post(client, user, **parts):
    return client.post("/api/oh/amr/intake", json=parts, headers=H(user))


def test_wilson_and_proportion():
    lo, hi = amr.wilson(3, 20)
    assert (lo, hi) == (5.2, 36.0)
    assert amr.wilson(0, 10) == (0.0, 27.8)
    assert amr.wilson(1, 0) is None
    b = amr.prop_block(3, 20, True)
    assert b["pct"] == 15.0 and b["n"] == 20 and not b["suppressed"]


def test_suppression_for_roles_without_names():
    assert amr.prop_block(2, 4, False)["suppressed"] and amr.prop_block(2, 4, False)["n"] is None
    assert amr.prop_block(0, 4, True)["n"] == 4
    assert amr.prop_block(3, 20, False)["suppressed"]            # x of 1-4 is a small cell as well
    assert amr.prop_block(0, 20, False)["pct"] == 0.0
    assert amr.watch_reserve_share([{"sector": "human", "aware": "Watch", "used": True}] * 3, False)[0]["suppressed"]


def test_json_intake_and_idempotent(client):
    r = post(client, "amr_lab",
             samples=[sample("J-1"), sample("J-2", "animal", "poultry_caeca"), sample("J-3", "human", "bloodstream")],
             isolates=[{"sample_code": "J-1", "esbl": "yes", "esbl_count": 5, "total_ecoli_count": 50,
                        "ast": {"cefotaxime": "R", "meropenem": {"sir": "S", "mic": 0.25}}, "genes": "blaCTX-M"},
                       {"sample_code": "J-2", "esbl": False}],
             use=[{"sector": "animal", "unit_kind": "farm", "unit_ref": "F-1", "period": "2026-Q1",
                   "antibiotic": "Amoxicillin", "used": "yes", "source": "farm"}])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["saved"] == {"samples": 3, "isolates": 2, "use": 1} and j["rejected"] == []
    again = post(client, "amr_lab", samples=[sample("J-1")], isolates=[{"sample_code": "J-1", "esbl": True}]).json()
    assert again["saved"]["samples"] == 1
    iso = [i for i in client.get("/api/oh/amr/isolates", headers=H("amr_admin")).json()["isolates"]
           if i["sample_code"] == "J-1"]
    assert len(iso) == 1 and iso[0]["genes"] == [] and iso[0]["esbl"] is True      # updated, not duplicated


def test_bad_codes_rejected_per_row(client):
    r = post(client, "amr_lab", samples=[sample("B-1")],
             isolates=[{"sample_code": "B-1", "esbl": True, "ast": {"cefotaxime": "R", "magicillin": "R"}},
                       {"sample_code": "B-1", "isolate_no": 2, "ast": {"cefotaxime": "X"}},
                       {"sample_code": "B-1", "isolate_no": 3, "ast": {"cefotaxime": "I", "ciprofloxacin": "S"}},
                       {"sample_code": "NOPE", "esbl": True}],
             use=[{"sector": "human", "unit_kind": "household", "unit_ref": "H", "period": "2026-03",
                   "antibiotic": "fakeomycin", "used": True, "source": "survey"}]).json()
    assert r["saved"]["isolates"] == 1 and r["saved"]["use"] == 0
    reasons = {(x["kind"], x["row"]): " ".join(x["reasons"]) for x in r["rejected"]}
    assert "unknown antibiotic code 'magicillin'" in reasons[("isolate", 1)]
    assert "must be S, I or R" in reasons[("isolate", 2)]
    assert "sample_code not found" in reasons[("isolate", 4)]
    assert "unknown antibiotic code" in reasons[("use", 1)]
    bad = post(client, "amr_lab", samples=[sample("B-2", matrix="tap")]).json()
    assert bad["rejected"][0]["row"] == 1 and "matrix" in bad["rejected"][0]["reasons"][0]


def test_csv_upload_with_ast_columns(client):
    scsv = "sample_code,sector,matrix,collected_on,ward_id,lab\nC-1,environment,water_canal_wastewater,%s,7001,L\n" % TODAY
    icsv = ("sample_code,esbl,esbl_count,total_ecoli_count,ast_ampicillin,mic_ampicillin,ast_colistin,ast_bogus\n"
            "C-1,yes,10,100,R,64,S,\nC-1,,,,,,,\n")
    r = client.post("/api/oh/amr/upload/samples", files={"file": ("s.csv", scsv, "text/csv")}, headers=H("amr_lab"))
    assert r.json()["saved"]["samples"] == 1
    r = client.post("/api/oh/amr/upload/isolates", files={"file": ("i.csv", icsv, "text/csv")}, headers=H("amr_lab")).json()
    assert r["saved"]["isolates"] == 2          # blank unknown column 'ast_bogus' is empty, so ignored
    t = client.get("/api/oh/amr/templates/isolates.csv", headers=H("amr_lab"))
    header = next(csv.reader(io.StringIO(t.text)))
    assert all(f"ast_{c}" in header for c in amr.ANTIBIOTICS)
    bad = client.post("/api/oh/amr/upload/isolates", files={"file": ("i.csv", "sample_code,ast_bogus\nC-1,R\n", "text/csv")},
                      headers=H("amr_lab")).json()
    assert bad["saved"]["isolates"] == 0 and "unknown antibiotic code" in bad["rejected"][0]["reasons"][0]


def test_role_sector_limits(client):
    r = post(client, "amr_vet", samples=[sample("R-H", "human", "bloodstream")])
    assert r.status_code == 403
    r = post(client, "amr_vet", samples=[sample("R-A", "animal", "poultry_caeca"), sample("R-H2", "human", "bloodstream")])
    assert r.status_code == 200 and r.json()["saved"]["samples"] == 1 and r.json()["role_denied"] == 1
    assert "not permitted" in r.json()["rejected"][0]["reasons"][0]
    # vet cannot attach an isolate to a human sample that the lab sent
    post(client, "amr_lab", samples=[sample("R-H3", "human", "bloodstream")])
    assert post(client, "amr_vet", isolates=[{"sample_code": "R-H3", "esbl": True}]).status_code == 403
    assert post(client, "amr_mo", samples=[sample("R-A2", "animal", "poultry_caeca")]).status_code == 403
    assert post(client, "amr_mo", samples=[sample("R-H4", "human", "faecal_carriage_pregnant")]).status_code == 200
    assert post(client, "amr_ward", samples=[sample("R-W")]).status_code == 403
    assert post(client, "amr_vet", use=[{"sector": "human", "unit_kind": "other", "unit_ref": "x", "period": "2026",
                                         "antibiotic": "ampicillin", "used": True, "source": "survey"}]).status_code == 403


def test_indicator_maths_and_roles(client):
    samples, isolates = [], []
    for i in range(20):   # ward 7002 poultry: 6 of 20 ESBL
        samples.append(sample(f"M-P{i}", "animal", "poultry_caeca", ward=7002))
        isolates.append({"sample_code": f"M-P{i}", "esbl": i < 6})
    for i in range(3):    # ward 7003 water: 2 of 3 (small cell)
        samples.append(sample(f"M-W{i}", ward=7003))
        isolates.append({"sample_code": f"M-W{i}", "esbl": i < 2, "esbl_count": 4 if i < 2 else 0, "total_ecoli_count": 40})
    assert post(client, "amr_admin", samples=samples, isolates=isolates).json()["saved"]["isolates"] == 23
    r = client.get("/api/oh/amr/indicators?by=sector,ward_id&sector=animal", headers=H("amr_admin")).json()
    b = [x for x in r["esbl"] if x["ward_id"] == 7002][0]
    assert (b["n"], b["x"], b["pct"], b["ci_low"], b["ci_high"]) == (20, 6, 30.0, 14.5, 51.9)
    w = client.get("/api/oh/amr/indicators?by=ward_id&sector=environment", headers=H("amr_admin")).json()
    small = [x for x in w["esbl"] if x["ward_id"] == 7003][0]
    assert small["n"] == 3 and small["pct"] == 66.7
    sup = client.get("/api/oh/amr/indicators?by=ward_id&sector=environment", headers=H("amr_lab")).json()
    assert [x for x in sup["esbl"] if x["ward_id"] == 7003][0]["suppressed"] is True
    assert [x for x in sup["esbl"] if x["ward_id"] == 7003][0]["pct"] is None
    conc = client.get("/api/oh/amr/indicators?by=sector&sector=environment", headers=H("amr_admin")).json()["water_concentration"]
    assert conc["unit"] == "per 100 mL" and conc["max"] >= 4
    assert client.get("/api/oh/amr/indicators?by=bogus", headers=H("amr_admin")).status_code == 422
    assert client.get("/api/oh/amr/summary", headers=H("amr_ward")).status_code == 403


def test_carbapenem_signal_raised_once(client):
    for _ in range(2):
        post(client, "amr_lab", samples=[sample("S-1", ward=7004)],
             isolates=[{"sample_code": "S-1", "esbl": True, "ast": {"meropenem": "R", "colistin": "R"}}])
    client.post("/api/oh/amr/signals/run", headers=H("amr_admin"))
    s = SessionLocal()
    rows = s.query(OhSignal).filter(OhSignal.source_module == "X6", OhSignal.dedup_key.like("amr-carb-S-1-%")).all()
    col = s.query(OhSignal).filter(OhSignal.source_module == "X6", OhSignal.dedup_key.like("amr-col-S-1-%")).all()
    s.close()
    assert len(rows) == 1 and rows[0].severity == "warning" and rows[0].pillar == "environment"
    assert len(col) == 1


def test_rising_and_shared_pattern_rules():
    def row(i, sector, d, esbl, ward=1, ast=None):
        return {"id": i, "key": f"K{i}", "sample_code": f"K{i}", "sector": sector, "matrix": "x", "ward_id": ward,
                "collected_on": d, "quarter": amr.quarter_of(d), "organism": amr.ECOLI, "esbl": esbl,
                "ast": ast or {}, "carbapenem_resistant": False, "colistin_resistant": False}
    prev = [row(i, "animal", date(2026, 1, 10), i < 4) for i in range(20)]            # 20%
    cur = [row(100 + i, "animal", date(2026, 4, 10), i < 8) for i in range(20)]       # 40%: +20 points
    sig = [s for s in amr.detect_signals(prev + cur) if s["kind"] == "amr_esbl_rising"]
    assert len(sig) == 1 and sig[0]["severity"] == "watch" and sig[0]["pillar"] == "animal"
    small = [row(200 + i, "human", date(2026, 4, 10), True) for i in range(10)] + \
            [row(300 + i, "human", date(2026, 1, 10), False) for i in range(10)]
    assert not [s for s in amr.detect_signals(small) if s["kind"] == "amr_esbl_rising"]    # n < 20
    pat = {"cefotaxime": {"sir": "R"}, "ciprofloxacin": {"sir": "R"}, "gentamicin": {"sir": "S"}}
    h = row(1, "human", date(2026, 3, 1), True, ward=5, ast=pat)
    o = row(2, "environment", date(2026, 4, 15), True, ward=5, ast=pat)
    far = row(3, "animal", date(2026, 9, 1), True, ward=5, ast=pat)
    x = [s for s in amr.detect_signals([h, o, far]) if s["kind"] == "amr_shared_pattern"]
    assert len(x) == 1 and x[0]["pillar"] == "environment" and x[0]["severity"] == "warning"


def test_report_json_shape_and_html(client):
    j = client.get(f"/api/oh/amr/report?year={TODAY.year}", headers=H("amr_admin")).json()
    assert j["year"] == TODAY.year
    assert [s["sector"] for s in j["sections"]] == ["human", "animal", "environment"]
    for k in ("esbl_overall", "esbl_by_matrix", "esbl_by_quarter", "resistance_by_antibiotic", "n_isolates"):
        assert k in j["sections"][0]
    assert j["methods"] and j["karsap"]["status"] in ("to_be_confirmed", "linked") and "link" in j["karsap"]
    assert "watch_reserve_share" in j["indicators"]
    p = client.get("/oh/amr/report")
    assert p.status_code == 200 and "@media print" in p.text
    assert client.get("/oh/amr").status_code == 200


def test_export_has_no_identifiers(client):
    post(client, "amr_admin", samples=[sample("X-1", hh_id="AMR-001", bottle_code=None)],
         isolates=[{"sample_code": "X-1", "esbl": True}])
    r = client.get("/api/oh/amr/export.csv", headers=H("amr_admin"))
    assert r.status_code == 200
    head = next(csv.reader(io.StringIO(r.text)))
    assert "hh_id" not in head and "sample_code" not in head and "bottle_code" not in head
    assert "AMR-001" not in r.text and "X-1" not in r.text
    assert "sir_cefotaxime" in head
    lab = client.get("/api/oh/amr/export.csv", headers=H("amr_lab")).text
    assert list(csv.DictReader(io.StringIO(lab)))[0]["ward_id"] == ""     # roles without names get no ward
    iso = client.get("/api/oh/amr/isolates", headers=H("amr_admin")).json()["isolates"]
    assert any(i["hh_id"] == "AMR-001" for i in iso)
    iso = client.get("/api/oh/amr/isolates", headers=H("amr_lab")).json()["isolates"]
    assert all(i["hh_id"] is None for i in iso)


def test_use_indicators_and_household_flag(client):
    rows = [{"sector": "animal", "aware": a, "used": True} for a in ["Access"] * 6 + ["Watch"] * 3 + ["Reserve"]]
    s = amr.watch_reserve_share(rows, True)[0]
    assert s["records"] == 10 and s["watch_or_reserve"] == 4 and s["pct"] == 40.0
    db = SessionLocal()
    from app.onehealth.core_tables import AnimalHolding
    for i, (sp, v) in enumerate([("chicken", True), ("cattle", False), ("goat", None)]):
        db.add(AnimalHolding(hh_id=f"AMR-H{i}", species=sp, antibiotic_use_30d=v))
    db.commit()
    b = amr.household_antibiotic_use(db, True)
    db.close()
    assert b["n"] == 2 and b["x"] == 1 and b["pct"] == 50.0


def test_brain_module(client):
    assert "oh_amr" in registry.modules()
    db = SessionLocal()
    engine.refresh(db, modules=["oh_amr"])
    from app.brain.tables import BrainObservation
    codes = {c for (c,) in db.query(BrainObservation.code).filter(BrainObservation.module == "oh_amr").distinct()}
    ent = {e for (e,) in db.query(BrainObservation.entity_type).filter(BrainObservation.module == "oh_amr").distinct()}
    db.close()
    assert "amr.sample_esbl" in codes and "amr.sample_carbapenem_resistant" in codes
    assert "amr.esbl_pct.animal" in codes and ent == {"sample", "ward"}
