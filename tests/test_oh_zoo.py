"""A4 rabies, A5 avian influenza, A6 leptospirosis, A7 fish health, A10 NADRES (docs/OH_ZOO.md)."""
import io
import json
import os
import tempfile
from datetime import date, timedelta

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_oh_zoo.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.onehealth import zoo  # noqa: E402
from app.onehealth.core_tables import AnimalEvent, AnimalHolding, OhFacility, OhSignal, OhSite  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

TODAY = date.today()
ROLES = ["admin", "coordinator", "asha", "jphn", "mo", "doctor", "vet", "dso", "scientist", "ward", "citizen", "lab"]
SECRET_NAME = "Kunjumon Testname"
LAT, LON = 11.6, 75.9      # remote from other test files' households (shared DB)


@pytest.fixture(scope="module")
def env():
    init_db()
    s = SessionLocal()
    m.seed_districts(s)
    s.merge(m.Site(code="ZOO", label="Zoo test", site_type="village", lat=LAT, lon=LON, active=True))
    hdr = {}
    for r in ROLES:
        u = m.User(username=f"zoo_{r}", full_name=SECRET_NAME if r == "asha" else r, role=r, sites="*",
                   password_hash=hash_password("test-password-1"))
        s.merge(u)
        s.flush()
        hdr[r] = {"Authorization": "Bearer " + make_token(u)}
    # households: 0.5 km, 5 km, 12 km east of the epicentre (1 degree lon at 10N ~ 109.6 km)
    per_km = 1 / 109.6
    for hh, km, ward, n in (("ZOO-H01", 0.5, 7, 30), ("ZOO-H02", 5.0, 7, 12), ("ZOO-H03", 12.0, 8, 40), ("ZOO-H04", 0.9, 9, 0)):
        s.merge(m.Household(hh_id=hh, site_code="ZOO", lat=LAT, lon=LON + km * per_km, current_ward_id=ward, status="active"))
        if n:
            s.merge(AnimalHolding(hh_id=hh, ward_id=ward, species="chicken", count=n)) if False else \
                s.add(AnimalHolding(hh_id=hh, ward_id=ward, species="chicken", count=n))
    s.add(AnimalHolding(hh_id="ZOO-H01", ward_id=7, species="dog", count=4, vaccinated=3))
    s.add(AnimalHolding(hh_id="ZOO-H02", ward_id=7, species="dog", count=4, vaccinated=1))
    s.commit()
    s.close()
    return TestClient(app), hdr


def sigs(source, **kw):
    s = SessionLocal()
    try:
        q = s.query(OhSignal).filter_by(source_module=source, **kw)
        return [(x.kind, x.severity, x.pillar, x.dedup_key, dict(x.detail)) for x in q]
    finally:
        s.close()


def bite(c, h, **kw):
    body = {"ward_id": 7, "person_id": "OBS-P-Z001", "hh_id": "ZOO-H01", "who_category": "II",
            "bite_date": (TODAY - timedelta(days=kw.pop("ago", 0))).isoformat(), **kw}
    return c.post("/api/oh/zoo/bites", json=body, headers=h["asha"])


def test_bite_and_pep_overdue(env):
    c, h = env
    r = bite(c, h, ago=10, doses_given=[{"day": 0}, {"day": 3}])
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    lst = c.get("/api/oh/zoo/bites", headers=h["doctor"]).json()["bites"]
    mine = next(b for b in lst if b["id"] == bid)
    assert [d["day"] for d in mine["doses"]] == [0, 3, 7, 28]
    fu = c.get("/api/oh/zoo/rabies/followup", headers=h["jphn"]).json()["overdue"]
    assert [x["day"] for x in fu if x["bite_id"] == bid] == [7]       # day 28 not due yet, day 7 is 3 days late
    assert any(k == "rabies_pep_overdue" and s == "watch" for k, s, *_ in sigs("A4"))
    # one signal per ward per week: a second overdue patient updates the same signal
    n_before = len([x for x in sigs("A4") if x[0] == "rabies_pep_overdue"])
    bite(c, h, ago=12, doses_given=[{"day": 0}])
    assert len([x for x in sigs("A4") if x[0] == "rabies_pep_overdue"]) == n_before
    assert c.post(f"/api/oh/zoo/bites/{bid}/dose", json={"day": 7}, headers=h["asha"]).status_code == 200
    fu = c.get("/api/oh/zoo/rabies/followup", headers=h["jphn"]).json()["overdue"]
    assert bid not in [x["bite_id"] for x in fu]


def test_idempotent_ref(env):
    c, h = env
    a = bite(c, h, ref="zoo-ref-1").json()
    b = bite(c, h, ref="zoo-ref-1").json()
    assert b["duplicate"] and a["id"] == b["id"]


def test_cat3_without_rig_signal(env):
    c, h = env
    ok = bite(c, h, who_category="III", ago=0, ref="c3-today").json()
    assert not [x for x in sigs("A4", ref_id=str(ok["id"])) if x[0] == "rabies_rig_missing"]
    r = bite(c, h, who_category="III", ago=3, ref="c3-late").json()
    s = [x for x in sigs("A4", ref_id=str(r["id"])) if x[0] == "rabies_rig_missing"]
    assert s and s[0][1] == "warning"
    good = bite(c, h, who_category="III", ago=3, rig_given=True, rig_date=(TODAY - timedelta(days=3)).isoformat(),
                ref="c3-rig").json()
    assert not sigs("A4", ref_id=str(good["id"]))


def test_rig_missing_escalates_to_alert_day7(env):
    c, h = env
    r = bite(c, h, who_category="III", ago=8, ref="c3-day8").json()
    s = [x for x in sigs("A4", ref_id=str(r["id"])) if x[0] == "rabies_rig_missing"]
    assert s and s[0][1] == "alert"            # NRCP 2019: RIG still useful to day 7; none by then -> alert


def test_pep_schedules_both_supported():
    assert zoo.PEP_DAYS["id"] == (0, 3, 7, 28) and zoo.PEP_DAYS["im"] == (0, 3, 7, 14, 28)


def test_lepto_single_day_heavy_rain_gate():
    kw = dict(trap_success_pct=12, positive_rodents=1, suggestive_events=3, month=2)
    assert zoo.lepto_score(**kw, rain_max_1d_mm=64.5)["signal"] == "warning"      # IMD heavy rain, one day
    assert zoo.lepto_score(**kw, rain_max_1d_mm=64.0)["signal"] is None


def test_biting_animal_died_alert(env):
    c, h = env
    first = bite(c, h, person_id="OBS-P-Z010", ref="an-1").json()
    aid = first["animal_event_id"]
    second = bite(c, h, person_id="OBS-P-Z011", animal_event_id=aid, who_category="III", ref="an-2").json()
    assert second["animal_event_id"] == aid
    r = c.post(f"/api/oh/zoo/animals/{aid}/outcome", json={"outcome": "died"}, headers=h["vet"])
    assert r.status_code == 200 and r.json()["exposures_updated"] == 2
    s = [x for x in sigs("A4", dedup_key=f"animal:{aid}")]
    assert s and s[0][1] == "alert"
    assert s[0][4]["exposure_ids"] == sorted([first["id"], second["id"]])
    ev = SessionLocal().get(AnimalEvent, aid)
    assert ev.kind == "dog_bite"
    # rabid suspect flag
    ev2 = bite(c, h, ref="an-3").json()["animal_event_id"]
    c.post(f"/api/oh/zoo/animals/{ev2}/outcome", json={"outcome": "alive", "rabid_suspect": True}, headers=h["vet"])
    assert sigs("A4", dedup_key=f"animal:{ev2}")[0][1] == "alert"


def test_rabies_summary_and_vet_view(env):
    c, h = env
    v = c.get("/api/oh/zoo/bites", headers=h["vet"]).json()
    assert v["scope"] == "animal_side"
    assert all("person_id" not in b and "hh_id" not in b and "body_site" not in b for b in v["bites"])
    s = c.get("/api/oh/zoo/rabies/summary", headers=h["vet"]).json()
    w7 = next(x for x in s["wards"] if x["ward_id"] == 7)
    assert w7["dog_vaccination_pct"] == 50.0
    full = c.get("/api/oh/zoo/rabies/summary", headers=h["mo"]).json()
    assert next(x for x in full["wards"] if x["ward_id"] == 7)["cat_II"] >= 1
    assert c.get("/api/oh/zoo/animals", headers=h["vet"]).status_code == 200


def test_haversine_and_zone_maths():
    assert zoo.haversine_km(10, 76, 10, 76) == 0
    assert abs(zoo.haversine_km(0, 0, 0, 1) - 111.19) < 0.1
    pts = [{"id": "a", "lat": 10.0, "lon": 76.0 + 0.9 / 109.6}, {"id": "b", "lat": 10.0, "lon": 76.0 + 1.1 / 109.6},
           {"id": "c", "lat": 10.0, "lon": 76.0 + 9.9 / 109.6}, {"id": "d", "lat": 10.0, "lon": 76.0 + 10.2 / 109.6},
           {"id": "e", "lat": None, "lon": None}]
    got = {p["id"]: p["zone"] for p in zoo.zone_membership(10.0, 76.0, pts)}
    assert got == {"a": "infected", "b": "surveillance", "c": "surveillance"}


def test_ai_zones_api(env):
    c, h = env
    r = c.post("/api/oh/zoo/ai/zones", json={"name": "Test epicentre", "lat": LAT, "lon": LON}, headers=h["vet"])
    assert r.status_code == 200, r.text
    z = r.json()
    inf, sur = z["members"]["infected"], z["members"]["surveillance"]
    assert {x["hh_id"] for x in inf["households"]} == {"ZOO-H01"}            # H04 has no poultry; H02 at 5 km
    assert inf["n_households"] == 2 and inf["poultry_total"] == 30
    assert {x["hh_id"] for x in sur["households"]} == {"ZOO-H02"}
    assert [w["ward_id"] for w in sur["wards"]] == [7]
    assert c.get(f"/api/oh/zoo/ai/zones/{z['id']}", headers=h["dso"]).json()["members"] == z["members"]
    assert c.post("/api/oh/zoo/ai/zones", json={"name": "x", "lat": 1, "lon": 1}, headers=h["asha"]).status_code == 403
    assert len(c.get("/api/oh/zoo/ai/zones", headers=h["asha"]).json()["zones"]) >= 1


def test_ai_mortality_rule(env):
    c, h = env
    s = SessionLocal()
    s.add(AnimalEvent(kind="poultry_dieoff", species="chicken", n_dead=6, n_at_risk=100, ward_id=21, reported_on=TODAY))
    s.add(AnimalEvent(kind="duck_dieoff", species="duck", n_dead=5, n_at_risk=200, ward_id=21, reported_on=TODAY - timedelta(days=2)))
    s.add(AnimalEvent(kind="poultry_dieoff", species="chicken", n_dead=4, n_at_risk=10, ward_id=22, reported_on=TODAY))   # 40%
    s.add(AnimalEvent(kind="poultry_dieoff", species="chicken", n_dead=3, n_at_risk=100, ward_id=23, reported_on=TODAY))   # no
    s.add(AnimalEvent(kind="poultry_dieoff", species="chicken", n_dead=50, n_at_risk=100, ward_id=24, reported_on=TODAY - timedelta(days=10)))
    s.commit()
    s.close()
    rows = {r["ward_id"]: r for r in c.get("/api/oh/zoo/ai/mortality", headers=h["vet"]).json()["wards"]}
    assert rows[21]["triggered"] and rows[21]["dead"] == 11
    assert rows[22]["triggered"] and rows[22]["pct_dead"] == 40.0
    assert not rows[23]["triggered"] and 24 not in rows
    assert c.post("/api/oh/zoo/rules/run", headers=h["vet"]).status_code == 200
    keys = {x[3].split(":")[1] for x in sigs("A5") if x[0] == "avian_mortality"}
    assert {"21", "22"} <= keys and "23" not in keys
    assert all(x[1] == "alert" for x in sigs("A5") if x[0] == "avian_mortality")


def test_febrile_contact_alert(env):
    c, h = env
    r = c.post("/api/oh/zoo/ai/contacts", json={"person_id": "OBS-P-Z050", "ward_id": 7}, headers=h["asha"])
    cid = r.json()["id"]
    assert r.json()["watch_until"] == (TODAY + timedelta(days=10)).isoformat()
    assert not sigs("A5", dedup_key=f"contact:{cid}")
    assert c.patch(f"/api/oh/zoo/ai/contacts/{cid}", json={"fever": True}, headers=h["jphn"]).status_code == 200
    s = sigs("A5", dedup_key=f"contact:{cid}")
    assert s and s[0][1] == "alert" and s[0][2] == "human"
    assert c.post("/api/oh/zoo/ai/contacts", json={"ward_id": 7}, headers=h["asha"]).status_code == 422
    assert c.post("/api/oh/zoo/ai/contacts", json={"person_id": SECRET_NAME}, headers=h["asha"]).status_code == 422
    assert c.get("/api/oh/zoo/ai/contacts", headers=h["vet"]).status_code == 403


def test_lepto_score_and_signal(env):
    r = zoo.lepto_score(trap_success_pct=12, positive_rodents=1, suggestive_events=2, rain_3d_mm=60, flooded=True, month=7)
    assert r["points"] == {"rodent_index": 3, "rodent_positive": 3, "animal_illness": 2, "heavy_rain": 2, "flood": 2}
    assert r["total"] == 12 and r["level"] == "warning" and r["signal"] == "warning"
    assert zoo.lepto_score(trap_success_pct=6, month=2)["signal"] is None                 # dry season, low
    dry = zoo.lepto_score(trap_success_pct=12, positive_rodents=1, suggestive_events=3, month=2)
    assert dry["level"] == "warning" and dry["signal"] is None                           # high score but not monsoon / rain
    c, h = env
    s = SessionLocal()
    s.merge(m.Weather(day=TODAY, rain_mm=120.0))
    s.commit()
    s.close()
    csv_text = ("ref,ward_id,survey_date,method,traps_set,rodents_caught,species,lepto_tested,lepto_positive\n"
                f"RS-1,31,{TODAY},trap,20,4,Rattus rattus,4,1\n" f"RS-2,32,{TODAY},sighting,,12,,,\n" "bad,x,,trap,,,,,\n")
    up = c.post("/api/oh/zoo/rodent/upload", files={"file": ("r.csv", csv_text, "text/csv")}, headers=h["vet"]).json()
    assert up["added"] == 2 and len(up["errors"]) == 1
    sc = {w["ward_id"]: w for w in c.get("/api/oh/zoo/lepto/scores", headers=h["mo"]).json()["wards"]}
    assert sc[31]["points"]["rodent_index"] == 3 and sc[31]["points"]["rodent_positive"] == 3
    assert sc[31]["points"]["heavy_rain"] == 3 and sc[31]["total"] == 9
    k = [x for x in sigs("A6") if x[3].startswith("lepto:31:")]
    assert k and k[0][1] == "warning" and k[0][2] == "animal"
    assert c.post("/api/oh/zoo/rodent", json={"ward_id": 5, "method": "trap", "rodents_caught": 1}, headers=h["vet"]).status_code == 422


def test_fish_kill_signal_and_vibrio(env):
    c, h = env
    r = c.post("/api/oh/zoo/fish-kills", json={"oh_site_code": "CC-VYP", "est_numbers": 500, "water_colour": "brown",
                                               "odour": "foul", "do_mgl": 1.8}, headers=h["vet"])
    assert r.status_code == 200, r.text
    assert r.json()["cell_code"] == "CC-VYP"       # vibrio level is None while the E4 table is empty or absent
    s = sigs("A7", dedup_key=f"fk:{r.json()['animal_event_id']}")
    assert s and s[0][1] == "warning" and s[0][2] == "environment"
    assert s[0][4]["do_mgl"] == 1.8
    assert c.post("/api/oh/zoo/fish-kills", json={"est_numbers": 5}, headers=h["vet"]).status_code == 422
    r2 = c.post("/api/oh/zoo/fish-kills", json={"lat": 10.04, "lon": 76.21, "est_numbers": 20}, headers=h["scientist"])
    assert r2.json()["cell_code"] == "CC-VYP"
    assert len(c.get("/api/oh/zoo/fish-kills", headers=h["dso"]).json()["fish_kills"]) == 2


def test_farm_reports(env):
    c, h = env
    assert c.post("/api/oh/zoo/farms/reports", json={"farm_code": "NOPE", "species": "shrimp"}, headers=h["vet"]).status_code == 404
    assert c.post("/api/oh/zoo/farms/register", json={"code": "AQF-001", "name": "Test farm", "ward_id": 7}, headers=h["vet"]).status_code == 200
    r = c.post("/api/oh/zoo/farms/reports", json={"farm_code": "AQF-001", "species": "shrimp", "disease_suspected": "WSSV",
                                                   "mortality_pct": 40, "antibiotic_used": True, "antibiotic_name": "oxytetracycline"}, headers=h["vet"])
    assert r.status_code == 200
    assert any(x[0] == "farm_disease" and x[1] == "watch" for x in sigs("A7"))
    lst = c.get("/api/oh/zoo/farms/reports", headers=h["mo"]).json()
    assert lst["antibiotic_use"]["used"] == 1


def test_vibrio_lazy_import_uses_table_when_present(env):
    from app.db import engine
    try:
        from app.onehealth.env_tables import VibrioIndex
    except ImportError:
        pytest.skip("E4 table not built yet")
    VibrioIndex.__table__.create(engine, checkfirst=True)
    s = SessionLocal()
    cell, other = "CC-ZOO1", "CC-ZOO2"        # unique codes: the DB is shared with other test files
    s.query(VibrioIndex).filter(VibrioIndex.cell_code.in_([cell, other])).delete(synchronize_session=False)
    s.add(VibrioIndex(cell_code=cell, day=TODAY, score=70.0, level="warning", hab_level="normal"))
    s.commit()
    assert zoo.vibrio_level(s, cell) == "warning"
    assert zoo.vibrio_level(s, other) is None
    s.close()


def test_nadres_parse_and_signal(env):
    text = ("District,Month,Disease,Risk Level\n"
            f"Ernakulam,{TODAY:%Y-%m},Haemorrhagic septicaemia,Very High\n"
            f"ernakulam,{TODAY:%b %Y},Anthrax,medium\n"
            f"Wayanad,{TODAY:%Y-%m},Foot and mouth disease,high\n"
            f"Alappuzha,{TODAY:%Y-%m},Some other disease,high\n"
            "Ernakulam,notamonth,FMD,high\n")
    rows, errs = zoo.parse_nadres_csv(text)
    assert len(rows) == 4 and len(errs) == 1 and errs[0]["line"] == 6
    assert rows[0] == {"district": "Ernakulam", "month": TODAY.replace(day=1), "disease": "haemorrhagic septicaemia",
                       "risk_level": "very_high"}
    assert rows[1]["risk_level"] == "moderate"
    assert zoo.parse_nadres_csv("a,b\n1,2")[1][0]["line"] == 1
    c, h = env
    r = c.post("/api/oh/zoo/nadres/upload", files={"file": ("n.csv", text, "text/csv")}, headers=h["vet"]).json()
    assert r["saved"] == 4 and len(r["errors"]) == 1
    keys = [x[3] for x in sigs("A10")]
    assert any("ernakulam" in k.lower() and "haemorrhagic" in k for k in keys)
    assert not any("wayanad" in k.lower() for k in keys)           # not a configured district
    assert not any("some other" in k for k in keys)                # alappuzha is configured but disease not sentinel-relevant
    assert not any("anthrax" in k for k in keys)                   # moderate only
    shown = c.get("/api/oh/zoo/nadres", headers=h["dso"]).json()
    assert {f["district"] for f in shown["forecasts"]} <= {"Ernakulam", "Alappuzha", "Thiruvananthapuram"}
    f = c.post("/api/oh/zoo/nadres/fetch", headers=h["vet"]).json()
    assert f["enabled"] is False and f["fetched"] == 0


def test_role_denials(env):
    c, h = env
    body = {"who_category": "II", "ward_id": 7}
    for r in ("vet", "dso", "scientist", "ward", "citizen", "lab", "coordinator"):
        assert c.post("/api/oh/zoo/bites", json=body, headers=h[r]).status_code == 403, r
    for r in ("citizen", "lab"):
        assert c.get("/api/oh/zoo/rabies/summary", headers=h[r]).status_code == 403
        assert c.get("/api/oh/zoo/nadres", headers=h[r]).status_code == 403
    assert c.get("/api/oh/zoo/rabies/followup", headers=h["vet"]).status_code == 403
    assert c.get("/api/oh/zoo/bites", headers=h["dso"]).status_code == 403
    assert c.post("/api/oh/zoo/animals/1/outcome", json={"outcome": "died"}, headers=h["dso"]).status_code == 403
    assert c.post("/api/oh/zoo/nadres/upload", files={"file": ("n.csv", "x", "text/csv")}, headers=h["asha"]).status_code == 403
    assert c.post("/api/oh/zoo/rules/run", headers=h["asha"]).status_code == 403
    assert c.get("/api/oh/zoo/rabies/summary").status_code == 401
    assert c.get("/oh/zoo").status_code == 200


def test_no_names_anywhere(env):
    c, h = env
    assert bite(c, h, body_site="hand 9876543210").status_code == 422
    paths = ["bites", "animals", "rabies/summary", "rabies/followup", "ai/mortality", "ai/zones", "ai/contacts",
             "rodent", "lepto/scores", "fish-kills", "farms", "farms/reports", "nadres"]
    for role in ("asha", "mo", "vet", "admin", "dso"):
        for p in paths:
            r = c.get("/api/oh/zoo/" + p, headers=h[role])
            if r.status_code == 200:
                assert SECRET_NAME not in r.text and "zoo_asha" not in r.text, (role, p)
    s = SessionLocal()
    blob = json.dumps([dict(x.detail) for x in s.query(OhSignal).filter(OhSignal.source_module.in_(("A4", "A5", "A6", "A7", "A10")))], default=str)
    s.close()
    assert SECRET_NAME not in blob and "zoo_asha" not in blob


def test_small_cell_suppression(env):
    c, h = env
    s = c.get("/api/oh/zoo/rabies/summary", headers=h["vet"]).json()
    for w in s["wards"]:
        for k in ("cat_I", "cat_II", "cat_III"):
            assert w[k] is None or w[k] == 0 or w[k] >= 5


def test_brain_module(env):
    from app.brain import engine, registry
    mods = registry.discover(force=True)
    assert "oh_zoo" in mods
    s = SessionLocal()
    rows = list(mods["oh_zoo"].extract(engine.Ctx(s)))
    s.close()
    codes = {r["code"] for r in rows}
    assert {"oh_zoo.bites_cat_ii", "oh_zoo.pep_completion_pct", "oh_zoo.rodent_index", "oh_zoo.nadres_risk",
            "oh_zoo.in_ai_zone"} <= codes
    z = [r for r in rows if r["code"] == "oh_zoo.in_ai_zone" and r["entity_id"] == "ZOO-H01"]
    assert z and z[0]["value_text"] == "infected"
