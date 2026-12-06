"""The Brain: registry discovery, idempotent refresh, PII never in the store, query engine (aggregations, filters,
group-bys, suppression, role visibility, cross-module cohorts), CSV dataset mapping, API keys, model baselines."""
import io
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_brain.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")     # first test file to import the app sets these

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.brain import connectors, engine, models_registry, registry  # noqa: E402
from app.brain.tables import BrainApiKey, BrainAudit, BrainEntityLink, BrainObservation  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

TODAY = date.today()
SITE = "BRN"
NAMES = ["Brainy Kunjamma", "Brainy Thankappan", "Brainy Head"]
PHONES = ["9847011111", "9847022222", "9847033333"]
USERS = [("br_admin", "admin", "*"), ("br_coord", "coordinator", "*"), ("br_sci", "scientist", "*"),
         ("br_doc", "doctor", "*"), ("br_ward", "ward", SITE), ("br_dso", "dso", "*"), ("br_mo", "mo", "*"),
         ("br_asha", "asha", SITE)]
EXPECTED_MODULES = {"households", "water", "camp_stations", "registration", "idsp", "epidemic", "wash_survey",
                    "weather", "reports", "onboarding"}


def hh(n):
    return f"BRN-{n:03d}"


def pid(n):
    return f"OBS-P-88{n:04d}"


@pytest.fixture(scope="module")
def ctx():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    s.merge(m.Site(code=SITE, label="Brain test site", site_type="village", active=True))
    for u, role, sites in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites=sites, password_hash=hash_password("test-password-1")))
    lsgi = s.query(m.GeoLsgi).filter_by(district_code="07", lsgi_no="771").first()
    if not lsgi:
        lsgi = m.GeoLsgi(district_code="07", lsgi_no="771", lsgi_type="gp", name_en="Brain GP")
        s.add(lsgi)
        s.flush()
    wards = {}
    for no in ("1", "2"):
        w = s.query(m.GeoWard).filter_by(lsgi_id=lsgi.id, ward_no=no).first() or \
            m.GeoWard(lsgi_id=lsgi.id, ward_no=no, name_en="", site_code=SITE, active=True)
        s.add(w)
        s.flush()
        wards[no] = w.id
    w1, w2 = wards["1"], wards["2"]
    # 12 households: 1-8 in ward 1, 9-12 in ward 2
    for i in range(1, 13):
        s.merge(m.Household(hh_id=hh(i), site_code=SITE, code_scheme="legacy", status="active",
                            current_ward_id=w1 if i <= 8 else w2))
    s.merge(m.HouseholdPII(hh_id=hh(1), head_name=NAMES[2], phone=PHONES[2], address="Near the temple"))
    # one adult per household (1-12) + a child in hh 1 + an elder in hh 2
    people = {i: (30 + i, "f" if i % 2 else "m", hh(i)) for i in range(1, 13)}
    people[13] = (3, "m", hh(1))
    people[14] = (72, "f", hh(2))
    for n, (age, sex, h) in people.items():
        s.merge(m.Person(person_id=pid(n), hh_id=h, site_code=SITE, age=age, sex=sex, resident=True,
                         registered_on=TODAY - timedelta(days=100)))
    s.merge(m.PersonPII(person_id=pid(1), name=NAMES[0], phone=PHONES[0]))
    s.merge(m.PersonPII(person_id=pid(2), name=NAMES[1], phone=PHONES[1]))
    s.flush()
    s.merge(m.PersonHousehold(id=880001, person_id=pid(13), hh_id=hh(1), relation="child"))
    # camp: vitals for persons 1-8 (ward 1: 8 people) and 9-11 (ward 2: 3 people)
    s.merge(m.Camp(camp_id="C-07-261101-9", name="Brain camp", camp_date=TODAY - timedelta(days=20), site_code=SITE))
    sbp = {1: 150, 2: 120, 3: 160, 4: 130, 5: 118, 6: 145, 7: 125, 8: 135, 9: 170, 10: 128, 11: 142}
    for n, v in sbp.items():
        s.merge(m.StationRecord(instance_id=f"brn-vit-{n}", person_id=pid(n), site_code=SITE, camp_id="C-07-261101-9",
                                station="vitals", collected_on=TODAY - timedelta(days=20), age=30 + n, sbp=v, dbp=85,
                                data={"pulse": 70 + n, "other_dx": f"call {PHONES[0]}"}))
    s.merge(m.StationRecord(instance_id="brn-gen-1", person_id=pid(1), site_code=SITE, camp_id="C-07-261101-9",
                            station="genmed", collected_on=TODAY - timedelta(days=20), age=31,
                            data={"htn": 1, "mental_health": 1, "other_dx": NAMES[0]}))
    cs = s.query(m.CampCasesheet).filter_by(camp_id="C-07-261101-9", op_no=501).first() or \
        m.CampCasesheet(camp_id="C-07-261101-9", op_no=501, person_id=pid(1), age=31, sex="f", linked_hh_id=hh(1))
    s.add(cs)
    s.flush()
    s.merge(m.CasesheetPII(casesheet_id=cs.id, name=NAMES[0], phone=PHONES[0]))
    # water: hh 1-3 unsafe, 4-6 safe; TDS by household
    for i in range(1, 7):
        sid = f"WS-88{i:04d}"
        s.merge(m.WaterSample(sample_id=sid, site_code=SITE, hh_id=hh(i), source="own_well",
                              collected_on=TODAY - timedelta(days=10), tds=400 + 300 * i))
        s.merge(m.LabResult(sample_id=sid, method="aquadip", positive=i <= 3, tested_on=TODAY - timedelta(days=9)))
    # illness: diarrhoea in hh 1 (5 days ago, person 1), hh 2 (20 days ago), hh 4 (3 days ago, safe water)
    for n, (h, p, days) in enumerate(((hh(1), pid(1), 5), (hh(2), None, 20), (hh(4), pid(4), 3))):
        s.merge(m.Report(instance_id=f"brn-rep-{n}", form_id="obs_report_diarrhoea", site_code=SITE, hh_id=h,
                         person_id=p, reported_on=TODAY - timedelta(days=days), onset=TODAY - timedelta(days=days),
                         condition="diarrhoea", water_class="water_borne", work_days=2,
                         data={"p_name": NAMES[0], "phone": PHONES[0]}))
    # WASH survey for hh 1: no toilet, floods often
    s.merge(m.WashSurvey(instance_id="brn-wash-1", hh_id=hh(1), collected_on=TODAY - timedelta(days=10),
                         entry_mode="office", form_scope="full",
                         data={"has_toilet": "no", "house_flooded": "often", "respondent_name": NAMES[2]}))
    s.commit()
    with TestClient(app) as c:
        yield {"db": s, "c": c, "w1": w1, "w2": w2, "lsgi": lsgi.id}
    s.close()


def H(user):
    role, sites = next((r, st) for u, r, st in USERS if u == user)
    return {"Authorization": "Bearer " + make_token(m.User(username=user, role=role, sites=sites))}


def refreshed(ctx):
    if not ctx.get("refreshed"):
        out = engine.refresh(ctx["db"])
        ctx["refresh_out"] = out
        ctx["refreshed"] = True
    return ctx["refresh_out"]


def q(ctx, user, spec, status=200):
    r = ctx["c"].post("/api/brain/query", json=spec, headers=H(user))
    assert r.status_code == status, r.text
    return r.json()


def site_filter():
    return {"dimension": "site", "op": "eq", "value": SITE}


# ------------------------------------------------------------------ registry

def test_registry_discovers_every_module(ctx):
    mods = registry.discover(force=True)
    assert EXPECTED_MODULES <= set(mods)
    codes = [d.code for md in mods.values() for d in md.defs(ctx["db"])]
    assert len(codes) == len(set(codes)), "codes must be unique across modules"
    for md in mods.values():
        assert md.extract is not None
        for d in md.defs(ctx["db"]):
            assert d.module == md.name and d.type in registry.VALUE_TYPES and d.roles
    names = set(registry.sync(ctx["db"]))
    assert EXPECTED_MODULES | {"models"} <= names


def test_a_new_module_file_is_picked_up_by_refresh(ctx):
    db = ctx["db"]
    md = registry.ModuleDef(name="zz_test", label_en="Test", entities=("ward",),
                            observations=[registry.obs("zz.flag", "Test flag", type="bool", entity_types=("ward",))],
                            extract=lambda c: [{"entity_type": "ward", "entity_id": str(ctx["w1"]), "code": "zz.flag",
                                                "value": True, "source_ref": "zz:1", "observed_at": TODAY}])
    registry.register(md)
    try:
        out = engine.refresh(db, modules=["zz_test"])
        assert out["modules"]["zz_test"]["inserted"] == 1
        row = db.query(BrainObservation).filter_by(module="zz_test").one()
        assert row.ward_id == ctx["w1"] and row.site_code == SITE
    finally:
        registry._REGISTRY.pop("zz_test", None)
        db.query(BrainObservation).filter_by(module="zz_test").delete()
        db.commit()


# ------------------------------------------------------------------ engine

def test_refresh_is_idempotent_and_tracks_changes(ctx):
    db = ctx["db"]
    out = refreshed(ctx)
    errors = {k: v["error"] for k, v in out["modules"].items() if "error" in v}
    assert not errors, errors
    n1 = db.query(BrainObservation).count()
    again = engine.refresh(db)
    for name, res in again["modules"].items():
        assert res["inserted"] == 0 and res["updated"] == 0 and res["deleted"] == 0, (name, res)
    assert db.query(BrainObservation).count() == n1
    # a source value changes -> one update; a source row disappears -> deleted on a full refresh
    db.get(m.StationRecord, "brn-vit-8").sbp = 136
    db.add(m.StationRecord(instance_id="brn-vit-tmp", person_id=pid(12), site_code=SITE, station="vitals",
                           collected_on=TODAY - timedelta(days=20), sbp=111))
    db.commit()
    res = engine.refresh(db, modules=["camp_stations"])["modules"]["camp_stations"]
    assert res["updated"] >= 1 and res["inserted"] >= 2
    db.delete(db.get(m.StationRecord, "brn-vit-tmp"))
    db.commit()
    inc = engine.refresh(db, since=TODAY - timedelta(days=30), modules=["camp_stations"])["modules"]["camp_stations"]
    assert inc["deleted"] == 0                       # incremental never deletes
    full = engine.refresh(db, modules=["camp_stations"])["modules"]["camp_stations"]
    assert full["deleted"] >= 2
    assert not db.query(BrainObservation).filter(BrainObservation.source_ref == "station_record:brn-vit-tmp").count()
    v = db.query(BrainObservation).filter_by(source_ref="station_record:brn-vit-8", code="camp.sbp").one()
    assert v.value_num == 136 and v.ward_id == ctx["w1"] and v.age_band == "30-44"


def test_links_person_household_ward(ctx):
    refreshed(ctx)
    db = ctx["db"]
    links = {(l.a_type, l.a_id, l.b_type, l.b_id) for l in db.query(BrainEntityLink).filter(
        BrainEntityLink.a_id.in_([pid(13), hh(1), "WS-880001"]))}
    assert ("person", pid(13), "household", hh(1)) in links
    assert ("household", hh(1), "ward", str(ctx["w1"])) in links


def test_pii_never_enters_the_store(ctx):
    refreshed(ctx)
    db = ctx["db"]
    rows = db.query(BrainObservation.value_text, BrainObservation.entity_id, BrainObservation.source_ref).all()
    blob = " ".join(" ".join(str(x) for x in r if x) for r in rows)
    for secret in NAMES + PHONES + ["Near the temple"]:
        assert secret not in blob
    # nothing from free-text fields (other_dx) became an observation
    assert not db.query(BrainObservation).filter(BrainObservation.code.like("%other%")).count()
    # the engine itself refuses phone/e-mail-like text values
    d = registry.obs("x.t", "t", type="text", entity_types=("household",))
    for bad in ("+91 98470 12345", "call 9847012345", "me@example.org"):
        row, why = engine.normalise(d, {"entity_type": "household", "entity_id": hh(1), "code": "x.t", "value": bad,
                                        "source_ref": "x"}, engine.Ctx(db), "x")
        assert row is None and why == "pii_blocked"
    cols = {c.name for c in BrainObservation.__table__.columns}
    assert not cols & {"name", "phone", "address", "head_name"}


# ------------------------------------------------------------------ query engine

def test_aggregations_group_by_ward_and_sex(ctx):
    refreshed(ctx)
    out = q(ctx, "br_admin", {"measures": [{"code": "camp.sbp", "agg": a} for a in
                                           ("mean", "median", "min", "max", "sum", "count")] +
                              [{"code": "camp.bp_high", "agg": "share_true"},
                               {"code": "camp.sbp", "agg": "count", "op": "ge", "value": 140, "as": "sbp140"}],
                              "group_by": ["ward"], "filters": [site_filter()]})
    rows = {r["ward"]: r for r in out["rows"]}
    w1 = rows[ctx["w1"]]
    vals = [150, 120, 160, 130, 118, 145, 125, 136]
    assert w1["camp.sbp:count"] == 8 and w1["camp.sbp:min"] == 118 and w1["camp.sbp:max"] == 160
    assert w1["camp.sbp:sum"] == sum(vals) and abs(w1["camp.sbp:mean"] - sum(vals) / 8) < 1e-3
    assert w1["camp.sbp:median"] == 133 and w1["sbp140"] == 3
    assert abs(w1["camp.bp_high:share_true"] - 3 / 8) < 1e-3
    assert w1["ward_label"].startswith("Brain GP ward 1")
    assert rows[ctx["w2"]]["camp.sbp:count"] == 3 and out["meta"]["suppression"]["applies"] is False
    by_sex = q(ctx, "br_admin", {"measures": [{"code": "camp.sbp", "agg": "count"}], "group_by": ["sex", "age_band"],
                                 "filters": [site_filter(), {"dimension": "sex", "op": "eq", "value": "f"}]})
    assert {r["sex"] for r in by_sex["rows"]} == {"f"}
    assert sum(r["camp.sbp:count"] for r in by_sex["rows"]) == 6          # odd person numbers 1..11


def test_rate_month_and_attribute_group_by(ctx):
    refreshed(ctx)
    out = q(ctx, "br_admin", {"measures": [{"code": "illness.diarrhoea", "agg": "rate", "op": "true",
                                            "denominator": "hh.registered", "per": 100}],
                              "group_by": ["ward"], "filters": [site_filter()]})
    rows = {r["ward"]: r for r in out["rows"]}
    assert rows[ctx["w1"]]["illness.diarrhoea:rate"] == pytest.approx(3 / 8 * 100)
    assert rows[ctx["w2"]]["illness.diarrhoea:rate"] == 0               # denominator-only group shows rate 0
    # BP by the household's water salinity (cross-module: person rows grouped by their household's latest TDS)
    out = q(ctx, "br_admin", {"measures": [{"code": "camp.sbp", "agg": "mean"}],
                              "group_by": [{"code": "water.tds", "bins": [1000, 2000]}], "filters": [site_filter()]})
    bins = {r["water.tds:bins"]: r for r in out["rows"]}
    # TDS by household: 700, 1000, 1300, 1600, 1900, 2200 (hh 1-6); people 1-6 live there, 7-11 have no TDS
    assert bins["<1000"]["n"]["camp.sbp:mean"] == 1 and bins["1000-2000"]["n"]["camp.sbp:mean"] == 4
    assert bins[">=2000"]["camp.sbp:mean"] == 145 and bins[None]["n"]["camp.sbp:mean"] == 5
    by_month = q(ctx, "br_admin", {"measures": [{"code": "illness.report", "agg": "count"}],
                                   "group_by": ["month", "value"], "filters": [site_filter()],
                                   "date_from": (TODAY - timedelta(days=60)).isoformat()})
    assert sum(r["illness.report:count"] for r in by_month["rows"]) == 3


def test_small_cell_suppression_for_roles_without_names(ctx):
    refreshed(ctx)
    spec = {"measures": [{"code": "camp.sbp", "agg": "mean"}, {"code": "camp.sbp", "agg": "count", "op": "ge",
                                                               "value": 140, "as": "high"}],
            "group_by": ["ward"], "filters": [site_filter()]}
    sci = {r["ward"]: r for r in q(ctx, "br_sci", spec)["rows"]}
    assert sci[ctx["w2"]]["camp.sbp:mean"] is None and "camp.sbp:mean" in sci[ctx["w2"]]["suppressed"]
    assert sci[ctx["w1"]]["camp.sbp:mean"] is not None
    assert sci[ctx["w1"]]["high"] is None                   # 3 people >= 140: a small count is hidden too
    doc = {r["ward"]: r for r in q(ctx, "br_doc", spec)["rows"]}
    assert doc[ctx["w2"]]["camp.sbp:mean"] is not None and doc[ctx["w1"]]["high"] == 3


def test_role_visibility_per_code(ctx):
    refreshed(ctx)
    q(ctx, "br_ward", {"measures": [{"code": "camp.sbp", "agg": "mean"}]}, status=403)
    q(ctx, "br_ward", {"measures": [{"code": "water.unsafe", "agg": "share_true"}], "group_by": ["ward"]})
    q(ctx, "br_asha", {"measures": [{"code": "camp.dx_mental_health", "agg": "count"}]}, status=403)
    q(ctx, "br_doc", {"measures": [{"code": "model.hh_risk_score", "agg": "mean"}]}, status=403)
    q(ctx, "br_dso", {"measures": [{"code": "model.hh_risk_score", "agg": "mean"}]})
    q(ctx, "br_admin", {"measures": [{"code": "no.such.code", "agg": "count"}]}, status=400)
    cat = ctx["c"].get("/api/brain/catalog", headers=H("br_ward")).json()
    codes = {c["code"] for c in cat["codes"]}
    assert "water.unsafe" in codes and "camp.sbp" not in codes and "model.hh_risk_band" not in codes
    assert cat["suppression"]["applies"] is True and "ward" in cat["dimensions"]
    full = ctx["c"].get("/api/brain/catalog", headers=H("br_dso")).json()
    sbp = next(c for c in full["codes"] if c["code"] == "camp.sbp")
    assert sbp["unit"] == "mmHg" and "mean" in sbp["aggs"] and sbp["stats"]["rows"] >= 11
    assert any(c["code"] == "model.wb_expected" and c["experimental"] for c in full["codes"])


def test_cross_module_cohort_unsafe_water_and_recent_diarrhoea(ctx):
    refreshed(ctx)
    base = {"measures": [{"code": "hh.registered", "agg": "count_entities"}], "filters": [site_filter()]}
    cohort = {"entity_type": "household", "all": [{"code": "water.unsafe", "op": "true"},
                                                  {"code": "illness.diarrhoea", "op": "true", "days": 14}]}
    out = q(ctx, "br_admin", {**base, "cohort": cohort})
    assert out["rows"][0]["hh.registered:count_entities"] == 1                      # hh 1 only
    cohort["all"][1]["days"] = 30
    assert q(ctx, "br_admin", {**base, "cohort": cohort})["rows"][0]["hh.registered:count_entities"] == 2
    none = {"entity_type": "household", "all": [{"code": "water.unsafe", "op": "true"}],
            "none": [{"code": "illness.diarrhoea", "op": "true", "days": 30}]}
    assert q(ctx, "br_admin", {**base, "cohort": none})["rows"][0]["hh.registered:count_entities"] == 1   # hh 3
    # person-level measure restricted by a household-level code filter: BP of people whose house has unsafe water
    out = q(ctx, "br_admin", {"measures": [{"code": "camp.sbp", "agg": "count"}],
                              "filters": [site_filter(), {"code": "water.unsafe", "op": "true"}]})
    assert out["rows"][0]["camp.sbp:count"] == 3


def test_entity_timeline_pii_roles_only(ctx):
    refreshed(ctx)
    r = ctx["c"].get(f"/api/brain/entity/household/{hh(1)}", headers=H("br_doc"))
    assert r.status_code == 200, r.text
    codes = {o["code"] for o in r.json()["observations"]}
    assert {"water.unsafe", "illness.diarrhoea", "camp.sbp", "wash.has_toilet"} <= codes
    assert ctx["c"].get(f"/api/brain/entity/household/{hh(1)}", headers=H("br_sci")).status_code == 403
    p = ctx["c"].get(f"/api/brain/entity/person/{pid(1)}", headers=H("br_doc")).json()
    assert {"camp.sbp", "camp.attended", "water.unsafe"} <= {o["code"] for o in p["observations"]}
    assert ctx["db"].query(BrainAudit).filter_by(action="timeline_view", actor="br_doc").count() >= 2


# ------------------------------------------------------------------ connectors

DATASET = {"key": "brn_salinity", "label_en": "KWA salinity survey", "entity_type": "household",
           "id_column": "hh_code", "date_column": "tested_on",
           "columns": [{"column": "chloride", "code": "chloride_mg_l", "type": "num", "unit": "mg/L"},
                       {"column": "colour", "code": "colour", "type": "text", "allowed": ["clear", "turbid"]},
                       {"column": "note", "code": "note", "type": "text"}]}


def test_csv_dataset_mapping_and_upload(ctx):
    c = ctx["c"]
    bad = {**DATASET, "columns": DATASET["columns"] + [{"column": "owner_phone", "code": "x"}]}
    assert c.post("/api/brain/datasets", json=bad, headers=H("br_sci")).status_code == 422
    assert c.post("/api/brain/datasets", json=DATASET, headers=H("br_ward")).status_code == 403
    r = c.post("/api/brain/datasets", json=DATASET, headers=H("br_sci"))
    assert r.status_code == 200, r.text
    assert "ext.brn_salinity.chloride_mg_l" in r.json()["codes"]
    csv = ("hh_code,tested_on,chloride,colour,note,owner_name\n"
           f"{hh(1)},{TODAY.isoformat()},850,clear,ok,{NAMES[0]}\n"
           f"{hh(2)},{TODAY.isoformat()},300,turbid,call {PHONES[1]},{NAMES[1]}\n"
           f"{hh(3)},{TODAY.isoformat()},abc,clear,,x\n"
           f",{TODAY.isoformat()},10,clear,,x\n")
    files = {"file": ("salinity.csv", io.BytesIO(csv.encode()), "text/csv")}
    dry = c.post("/api/brain/datasets/brn_salinity/upload?dry_run=1", files=files, headers=H("br_sci")).json()
    assert dry["dry_run"] and dry["error_count"] == 2 and "owner_name" in dry["ignored_columns"]
    db = ctx["db"]
    assert not db.query(BrainObservation).filter_by(module="ext.brn_salinity").count()
    files = {"file": ("salinity.csv", io.BytesIO(csv.encode()), "text/csv")}
    up = c.post("/api/brain/datasets/brn_salinity/upload", files=files, headers=H("br_sci")).json()
    assert up["inserted"] == 5 and up["skipped"].get("pii_blocked") == 1, up
    files = {"file": ("salinity.csv", io.BytesIO(csv.encode()), "text/csv")}
    again = c.post("/api/brain/datasets/brn_salinity/upload", files=files, headers=H("br_sci")).json()
    assert again["inserted"] == 0 and again["unchanged"] == 5
    out = q(ctx, "br_admin", {"measures": [{"code": "ext.brn_salinity.chloride_mg_l", "agg": "max"}],
                              "group_by": ["ward"]})
    assert out["rows"][0]["ext.brn_salinity.chloride_mg_l:max"] == 850 and out["rows"][0]["ward"] == ctx["w1"]
    blob = " ".join(str(x.value_text) for x in db.query(BrainObservation).filter_by(module="ext.brn_salinity"))
    assert NAMES[0] not in blob and PHONES[1] not in blob
    assert db.query(BrainAudit).filter_by(action="dataset_ingest", target="brn_salinity").count() >= 2


def test_api_key_ingest_scope_and_revoke(ctx):
    c, db = ctx["c"], ctx["db"]
    if not db.get(connectors.BrainDataset, "brn_salinity"):
        c.post("/api/brain/datasets", json=DATASET, headers=H("br_sci"))
    assert c.post("/api/brain/keys", json={"partner": "KWA", "kind": "ingest", "scopes": ["brn_salinity"]},
                  headers=H("br_sci")).status_code == 403
    r = c.post("/api/brain/keys", json={"partner": "KWA", "kind": "ingest", "scopes": ["brn_salinity"]},
               headers=H("br_admin"))
    assert r.status_code == 200, r.text
    key, key_id = r.json()["key"], r.json()["id"]
    assert not db.query(BrainApiKey).filter(BrainApiKey.key_hash == key).count()      # stored hashed
    rows = [{"hh_code": hh(5), "tested_on": TODAY.isoformat(), "chloride": "1200", "colour": "clear"}]
    ok = c.post("/api/brain/ingest/brn_salinity", json=rows, headers={"X-API-Key": key})
    assert ok.status_code == 200 and ok.json()["error_count"] == 0, ok.text
    assert c.post("/api/brain/ingest/other_ds", json=rows, headers={"X-API-Key": key}).status_code == 403
    assert c.post("/api/brain/ingest/brn_salinity", json=rows, headers={"X-API-Key": "obk_wrong"}).status_code == 401
    assert c.delete(f"/api/brain/keys/{key_id}", headers=H("br_admin")).json()["revoked_at"]
    assert c.post("/api/brain/ingest/brn_salinity", json=rows, headers={"X-API-Key": key}).status_code == 401
    acts = {a.action for a in db.query(BrainAudit).filter(BrainAudit.target.in_([f"key:{key_id}", "brn_salinity"]))}
    assert {"key_created", "key_revoked", "dataset_ingest"} <= acts


def test_partner_read_api_aggregates_only(ctx):
    refreshed(ctx)
    c = ctx["c"]
    key = c.post("/api/brain/keys", json={"partner": "University", "kind": "read"}, headers=H("br_admin")).json()["key"]
    hdr = {"X-API-Key": key}
    out = c.post("/api/brain/partner/query", json={"measures": [{"code": "camp.sbp", "agg": "mean"}],
                                                   "group_by": ["ward"], "filters": [site_filter()]}, headers=hdr)
    assert out.status_code == 200, out.text
    rows = {r["ward"]: r for r in out.json()["rows"]}
    assert rows[ctx["w2"]]["camp.sbp:mean"] is None                    # always suppressed for partners
    assert c.post("/api/brain/partner/query", json={"measures": [{"code": "model.hh_risk_score", "agg": "mean"}]},
                  headers=hdr).status_code == 403
    cat = c.get("/api/brain/partner/catalog", headers=hdr).json()
    assert not any(x["code"].startswith("model.") for x in cat["codes"])
    assert c.get(f"/api/brain/entity/household/{hh(1)}", headers=hdr).status_code == 401
    ingest_with_read = c.post("/api/brain/ingest/brn_salinity", json=[], headers=hdr)
    assert ingest_with_read.status_code == 401


# ------------------------------------------------------------------ models

def test_model_baselines_write_experimental_observations(ctx):
    db = ctx["db"]
    w1 = ctx["w1"]
    # 60 weeks of water-borne reports in ward 1 (more in the monsoon) and weekly rain
    n = 0
    for k in range(1, 61):
        wk = TODAY - timedelta(weeks=k)
        cases = 2 if wk.month in (6, 7, 8, 9) else (1 if k % 2 else 0)
        for j in range(cases):
            n += 1
            db.merge(m.Report(instance_id=f"brn-wb-{n}", form_id="obs_report_diarrhoea", site_code=SITE,
                              hh_id=hh(1 + (n % 8)), reported_on=wk, onset=wk, condition="diarrhoea",
                              water_class="water_borne"))
        db.merge(m.Weather(day=wk, rain_mm=40.0 if wk.month in (6, 7, 8, 9) else 2.0))
    db.commit()
    engine.refresh(db, modules=["reports", "weather"])
    res = models_registry.run_model(db, "wb_expected")
    assert res["metrics"]["status"] == "fitted" and res["metrics"]["rain_term"] is True, res["metrics"]
    rows = db.query(BrainObservation).filter_by(module="models", code="model.wb_expected", entity_id=str(w1)).all()
    assert rows and all(r.value_num > 0 for r in rows)
    this_week = TODAY - timedelta(days=TODAY.weekday())
    assert any(r.observed_at.date() == this_week for r in rows)           # next-week prediction
    up = db.query(BrainObservation).filter_by(module="models", code="model.wb_upper95", entity_id=str(w1)).first()
    lo = db.query(BrainObservation).filter_by(module="models", code="model.wb_lower95", entity_id=str(w1)).first()
    assert up.value_num >= lo.value_num
    assert models_registry.count_quantile(0.975, 2.0) == 5 and models_registry.count_quantile(0.025, 2.0) == 0
    again = models_registry.run_model(db, "wb_expected")
    assert again["inserted"] == 0                                          # a rerun replaces, not duplicates
    refreshed(ctx)
    engine.refresh(db, modules=["water", "wash_survey", "households", "reports"])
    hr = models_registry.run_model(db, "hh_risk")
    band = db.query(BrainObservation).filter_by(module="models", code="model.hh_risk_band", entity_id=hh(1)).one()
    score = db.query(BrainObservation).filter_by(module="models", code="model.hh_risk_score", entity_id=hh(1)).one()
    # unsafe 3 + no toilet 2 + flood 2 + child under 5 1 + recent water-borne illness 1 = 9
    assert band.value_text == "high" and score.value_num == 9, hr
    assert db.query(BrainObservation).filter_by(module="models", code="model.hh_risk_score", entity_id=hh(10)).one() \
        .value_num == 0
    c = ctx["c"]
    lst = c.get("/api/brain/models", headers=H("br_dso")).json()
    assert {m_["key"] for m_ in lst["models"]} >= {"wb_expected", "hh_risk"}
    assert c.get("/api/brain/models", headers=H("br_doc")).status_code == 403
    assert c.post("/api/brain/models/hh_risk/run", headers=H("br_dso")).status_code == 200
    out = q(ctx, "br_mo", {"measures": [{"code": "model.hh_risk_high", "agg": "count", "op": "true"}],
                           "filters": [site_filter()]})
    assert out["rows"][0]["model.hh_risk_high:count"] >= 1
    assert out["meta"]["measures"][0]["experimental"] is True


# ------------------------------------------------------------------ endpoints and jobs

def test_refresh_endpoint_status_and_job(ctx):
    c = ctx["c"]
    assert c.post("/api/brain/refresh", json={}, headers=H("br_sci")).status_code == 403
    r = c.post("/api/brain/refresh", json={"modules": ["water"]}, headers=H("br_coord"))
    assert r.status_code == 200 and "water" in r.json()["modules"]
    st = c.get("/api/brain/status", headers=H("br_sci")).json()
    assert {x["name"] for x in st["modules"]} >= EXPECTED_MODULES
    from tools.jobs import run_brain
    res = run_brain(ctx["db"], models=False)
    assert "error" not in res and "camp_stations" in res["modules"]
    assert c.get("/api/brain/audit", headers=H("br_admin")).json()["rows"]
    assert c.get("/api/brain/audit", headers=H("br_coord")).status_code == 403
