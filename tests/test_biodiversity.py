"""Digital Biodiversity Register (docs/BIODIVERSITY_REGISTER.md): contributions never touch the register until an
assigned expert approves; every change is audited with its source; contributors are acknowledged."""
import base64
import io
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_biodiversity.db")
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import models as m  # noqa: E402
from app import public  # noqa: E402
from app.biodiversity.tables import BdrAudit, BdrMedia, BdrRecord, BdrSpecies  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password, make_token  # noqa: E402

USERS = [("bd_admin", "admin"), ("bd_coord", "coordinator"), ("bd_bot", "scientist"), ("bd_ent", "scientist"),
         ("bd_vet", "vet"), ("bd_cit", "citizen")]
AREA = "EDAVANAKKAD"


def png() -> str:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (900, 600), (40, 140, 60)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


@pytest.fixture(scope="module")
def client():
    init_db()
    s = SessionLocal()
    for u, role in USERS:
        s.merge(m.User(username=u, full_name=u, role=role, sites="*", password_hash=hash_password("test-password-1")))
    s.commit()
    s.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _no_rate_limit():
    public.reset_limits()


def auth(user):
    s = SessionLocal()
    try:
        return {"Authorization": f"Bearer {make_token(s.get(m.User, user))}"}
    finally:
        s.close()


def count(model, **kw):
    s = SessionLocal()
    try:
        return s.query(model).filter_by(**kw).count()
    finally:
        s.close()


def test_pages_and_public_meta(client):
    assert client.get("/biodiversity").status_code == 200
    assert client.get("/biodiversity/review").status_code == 200
    meta = client.get("/api/bdr/meta").json()
    assert AREA in {a["code"] for a in meta["areas"]}          # seeded from the profile
    assert meta["public_library"] and not meta["me"]["signed_in"]
    assert {"insect_other", "tree", "bird"} <= {g["key"] for g in meta["groups"]}


def test_managers_add_school_and_experts(client):
    r = client.post("/api/bdr/areas", headers=auth("bd_coord"),
                    json={"code": "GHSS-EDV", "name_en": "Govt HSS Edavanakkad (example)", "kind": "school",
                          "parent_code": AREA})
    assert r.status_code == 200
    assert client.post("/api/bdr/areas", headers=auth("bd_bot"), json={"code": "X1", "name_en": "No"}).status_code == 403
    assert client.post("/api/bdr/experts", headers=auth("bd_admin"),
                       json={"username": "bd_bot", "display_title": "Botanist (example)", "groups": "tree plant grass"}).status_code == 200
    assert client.post("/api/bdr/experts", headers=auth("bd_admin"),
                       json={"username": "bd_ent", "display_title": "Entomologist (example)",
                             "groups": "butterfly_moth dragonfly beetle bee_wasp_ant insect_other", "areas": AREA}).status_code == 200
    assert client.post("/api/bdr/experts", headers=auth("bd_admin"), json={"username": "bd_cit"}).status_code == 422
    assert client.post("/api/bdr/experts", headers=auth("bd_admin"), json={"username": "bd_bot", "groups": "dragons"}).status_code == 422


def test_public_contribution_stays_a_contribution_until_approved(client):
    body = {"kind": "new_species", "area_code": AREA, "taxon_group": "tree",
            "species": {"scientific_name": "Rhizophora mucronata", "common_name_en": "Loop-root mangrove",
                        "common_name_ml": "പ്രാന്തൻ കണ്ടൽ", "taxon_group": "tree"},
            "record": {"locality": "Canal bank near the school", "observed_on": "2026-12-10", "lat": 10.0912345, "lon": 76.2112345},
            "message": "Seen during a school nature walk.",
            "contributor": {"name": "Anu", "kind": "student", "affiliation": "Govt HSS Edavanakkad", "acknowledge": True},
            "media": [{"b64": png(), "kind": "photo", "caption": "Prop roots"}], "agree": True}
    assert client.post("/api/bdr/contributions", json=body | {"agree": False}).status_code == 422
    bad = dict(body, contributor=dict(body["contributor"], email="anu@example.org"))
    assert client.post("/api/bdr/contributions", json=bad).status_code == 422          # no email for students
    phone = dict(body, message="call me 9876543210")
    assert client.post("/api/bdr/contributions", json=phone).status_code == 422
    r = client.post("/api/bdr/contributions", json=body)
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert count(BdrSpecies) == 0 and count(BdrRecord) == 0       # the register is untouched
    t = client.get(f"/api/bdr/track/{token}").json()
    assert t["status"] == "pending" and t["media"] == []          # pending pictures are not public
    assert client.get("/api/bdr/species").json()["total"] == 0
    # the pending picture is visible only to experts
    mid = count(BdrMedia, status="pending")
    assert mid == 1
    s = SessionLocal()
    media_id = s.query(BdrMedia).filter_by(status="pending").first().id
    s.close()
    assert client.get(f"/api/bdr/media/{media_id}").status_code == 404
    assert client.get(f"/api/bdr/media/{media_id}", headers=auth("bd_bot")).status_code == 200
    pytest.token, pytest.media_id = token, media_id


def test_queue_scoped_to_expert_groups(client):
    q = client.get("/api/bdr/review/queue", headers=auth("bd_bot")).json()["rows"]
    assert len(q) == 1 and q[0]["can_decide"]
    assert client.get("/api/bdr/review/queue", headers=auth("bd_ent")).json()["rows"] == []      # insects only
    assert client.get("/api/bdr/review/queue", headers=auth("bd_vet")).status_code == 403        # not an expert
    cid = q[0]["id"]
    assert client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_ent"),
                       json={"action": "approve"}).status_code == 403
    pytest.cid = cid


def test_expert_edits_and_approves(client):
    cid = pytest.cid
    d = client.get(f"/api/bdr/review/contributions/{cid}", headers=auth("bd_bot")).json()
    assert d["contact_email"] is None and d["contributor_name"] == "Anu"
    r = client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_bot"), json={
        "action": "approve", "note": "Confirmed from the photo. Corrected the authority.",
        "species": {"scientific_name": "Rhizophora mucronata", "authority": "Lam.", "common_name_en": "Loop-root mangrove",
                    "common_name_ml": "പ്രാന്തൻ കണ്ടൽ", "taxon_group": "tree", "family": "Rhizophoraceae", "iucn_status": "LC",
                    "origin": "native"},
        "record": {"locality": "Canal bank near the school", "observed_on": "2026-12-10", "lat": 10.0912345,
                   "lon": 76.2112345, "basis": "photo", "determined_by": "Botanist (example)"},
        "media": [{"id": pytest.media_id, "accept": True, "target": "record"}]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved" and out["species_id"] and out["record_id"]
    pytest.sid = out["species_id"]
    # decided once only
    assert client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_bot"),
                       json={"action": "reject"}).status_code == 409
    t = client.get(f"/api/bdr/track/{pytest.token}").json()
    assert t["status"] == "approved" and t["verified_by"] == "Botanist (example)" and len(t["media"]) == 1
    sp = client.get(f"/api/bdr/species/{pytest.sid}").json()
    assert sp["species"]["authority"] == "Lam."
    assert sp["contributors"] == ["Anu (Govt HSS Edavanakkad)"]
    rec = sp["records"][0]
    assert rec["collector_credit"] == "Anu (Govt HSS Edavanakkad)" and rec["lat"] == 10.091    # rounded for the public
    assert rec["source_contribution_id"] is None                                              # hidden from public
    full = client.get(f"/api/bdr/species/{pytest.sid}", headers=auth("bd_bot")).json()
    assert full["records"][0]["lat"] == 10.0912345 and full["history"][0]["contribution_id"] == cid
    assert count(BdrAudit, contribution_id=cid) >= 4      # submit, species create, record create, media approve, approve
    acks = client.get("/api/bdr/acknowledgements").json()
    assert acks["people"][0]["name"] == "Anu" and acks["groups"][0]["affiliation"] == "Govt HSS Edavanakkad"


def test_lookup_is_this_in_my_area(client):
    r = client.get("/api/bdr/lookup", params={"area": AREA, "q": "mangrove"}).json()
    assert [c["id"] for c in r["in_area"]] == [pytest.sid] and r["gallery_total"] == 1
    r = client.get("/api/bdr/lookup", params={"area": "GHSS-EDV", "q": "mangrove"}).json()
    assert r["in_area"] == [] and [c["id"] for c in r["elsewhere"]] == [pytest.sid]
    assert client.get("/api/bdr/lookup", params={"area": "NOWHERE"}).status_code == 422
    # not found: the curious person asks for it to be added (identify request with a photo)
    r = client.post("/api/bdr/contributions", json={
        "kind": "identify", "area_code": "GHSS-EDV", "taxon_group": "insect_other", "message": "Green bug on the hibiscus",
        "contributor": {"name": "Rahul", "kind": "hobbyist", "email": "rahul@example.org"},
        "media": [{"b64": png()}], "agree": True})
    assert r.status_code == 200
    tok = r.json()["token"]
    # the entomologist covers only Edavanakkad, not the school's area code: the coordinator assigns wider scope
    assert client.get("/api/bdr/review/queue", headers=auth("bd_ent")).json()["rows"] == []
    client.post("/api/bdr/experts", headers=auth("bd_admin"), json={"username": "bd_ent", "display_title": "Entomologist (example)",
                "groups": "butterfly_moth dragonfly beetle bee_wasp_ant insect_other", "areas": f"{AREA} GHSS-EDV"})
    q = client.get("/api/bdr/review/queue", headers=auth("bd_ent")).json()["rows"]
    assert len(q) == 1
    cid = q[0]["id"]
    r = client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_ent"),
                    json={"action": "needs_info", "note": "Can you send a photo from above, showing the wings?"})
    assert r.json()["status"] == "needs_info"
    t = client.get(f"/api/bdr/track/{tok}").json()
    assert t["status"] == "needs_info" and t["conversation"][-1]["from"] == "expert"
    assert "contact_email" not in t
    assert client.post(f"/api/bdr/track/{tok}/reply", json={"text": "Here it is", "media": [{"b64": png()}]}).json()["status"] == "pending"
    r = client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_ent"), json={
        "action": "approve", "note": "This is the southern green stink bug.",
        "species": {"scientific_name": "Nezara viridula", "common_name_en": "Southern green stink bug",
                    "taxon_group": "insect_other", "family": "Pentatomidae", "origin": "native"},
        "record": {"basis": "photo"}, "media": []})
    assert r.status_code == 200, r.text
    assert client.get("/api/bdr/lookup", params={"area": "GHSS-EDV", "group": "insects", "q": "stink"}).json()["in_area"]
    # pictures the expert did not decide on stay pending (only experts see them); nothing is lost
    assert count(BdrMedia, contribution_id=cid, status="pending") == 2


def test_direct_expert_edit_is_audited_and_versioned(client):
    sid = pytest.sid
    assert client.patch(f"/api/bdr/register/species/{sid}", headers=auth("bd_bot"),
                        json={"species": {"local_names": "Kandal"}}).status_code == 422     # reason required
    r = client.patch(f"/api/bdr/register/species/{sid}", headers=auth("bd_bot"),
                     json={"species": {"local_names": "Kandal, Pranthan kandal", "sensitive": True}, "reason": "Local names from the BMC", "version": 1})
    assert r.status_code == 200 and r.json()["changed"] == ["local_names", "sensitive"]
    assert client.patch(f"/api/bdr/register/species/{sid}", headers=auth("bd_bot"),
                        json={"species": {"family": "X"}, "reason": "stale", "version": 1}).status_code == 409
    assert client.patch(f"/api/bdr/register/species/{sid}", headers=auth("bd_ent"),
                        json={"species": {"family": "X"}, "reason": "not my group"}).status_code == 403
    sp = client.get(f"/api/bdr/species/{sid}").json()
    assert sp["records"][0]["lat"] is None                  # sensitive: no coordinates for the public
    a = client.get("/api/bdr/audit", params={"entity": "species", "entity_id": sid}, headers=auth("bd_bot")).json()["rows"]
    assert a[0]["action"] == "update" and a[0]["reason"] == "Local names from the BMC" and a[0]["source"] == "expert_edit"
    assert a[0]["changes"]["local_names"][0] is None
    assert client.get("/api/bdr/audit", headers=auth("bd_cit")).status_code == 403


def test_expert_uploads_herbarium_scan_and_removes(client):
    r = client.post("/api/bdr/register/media", headers=auth("bd_bot"), json={
        "owner_type": "species", "owner_id": pytest.sid, "b64": png(), "kind": "herbarium_sheet",
        "caption": "Sheet 1", "credit": "Observatory herbarium", "licence": "CC-BY-NC-4.0"})
    assert r.status_code == 200
    mid = r.json()["media"]["id"]
    assert client.get(f"/api/bdr/media/{mid}?thumb=1").headers["content-type"] == "image/jpeg"
    pdf = base64.b64encode(b"%PDF-1.4\n%test\n").decode()
    r = client.post("/api/bdr/register/media", headers=auth("bd_bot"), json={
        "owner_type": "species", "owner_id": pytest.sid, "b64": pdf, "kind": "document", "caption": "Field notes"})
    assert r.status_code == 200 and r.json()["media"]["mime"] == "application/pdf"
    bad = base64.b64encode(b"<svg onload=alert(1)>").decode()
    assert client.post("/api/bdr/register/media", headers=auth("bd_bot"), json={
        "owner_type": "species", "owner_id": pytest.sid, "b64": bad}).status_code == 415
    assert client.request("DELETE", f"/api/bdr/register/media/{mid}", headers=auth("bd_bot"),
                          json={"reason": "Wrong sheet"}).status_code == 200
    assert client.get(f"/api/bdr/media/{mid}").status_code == 404


def test_duplicate_and_reject_and_library(client):
    r = client.post("/api/bdr/contributions", json={"kind": "new_species", "area_code": AREA, "taxon_group": "tree",
                                                    "species": {"common_name_en": "Mangrove"}, "agree": True,
                                                    "media": [{"b64": png()}]})
    cid = client.get("/api/bdr/review/queue", headers=auth("bd_bot")).json()["rows"][0]["id"]
    r = client.post(f"/api/bdr/review/contributions/{cid}/decide", headers=auth("bd_bot"),
                    json={"action": "duplicate", "duplicate_of": pytest.sid, "note": "Already in the register."})
    assert r.json()["status"] == "duplicate"
    assert count(BdrMedia, contribution_id=cid, status="removed") == 1
    # creating the same scientific name twice is refused
    assert client.post("/api/bdr/register/species", headers=auth("bd_bot"),
                       json={"species": {"scientific_name": "rhizophora mucronata", "taxon_group": "tree"}}).status_code == 409
    lib = client.get("/api/bdr/species", params={"group": "plants"}).json()
    assert lib["total"] == 1 and lib["rows"][0]["thumb"]
    assert client.get("/api/bdr/stats").json()["species"] == 2
    csv = client.get("/api/bdr/darwincore.csv", headers=auth("bd_bot")).text
    assert "Nezara viridula" in csv and "Coordinates withheld" in csv
    assert client.get("/api/bdr/darwincore.csv", headers=auth("bd_cit")).status_code == 403


def test_retire_and_merge(client):
    r = client.post("/api/bdr/register/species", headers=auth("bd_bot"), json={
        "species": {"scientific_name": "Rhizophora mucronata var. test", "taxon_group": "tree"}, "area_code": AREA,
        "record": {"basis": "survey"}, "reason": "Survey 2026"})
    sid2 = r.json()["species_id"]
    r = client.post(f"/api/bdr/register/species/{sid2}/retire", headers=auth("bd_bot"),
                    json={"reason": "Synonym", "merged_into": pytest.sid})
    assert r.status_code == 200
    assert client.get(f"/api/bdr/species/{sid2}").status_code == 404
    assert len(client.get(f"/api/bdr/species/{pytest.sid}").json()["records"]) == 2


def test_rate_limit_on_public_writes(client):
    codes = [client.post("/api/bdr/contributions", json={"kind": "new_species", "agree": True,
                                                         "species": {"common_name_en": f"x{i}"}}).status_code for i in range(8)]
    assert 429 in codes


# ------------------------------------------------------------------ demo register and One Health links
def test_demo_register_is_full_read_only_and_separate(client):
    real_before = client.get("/api/bdr/stats").json()["species"]
    assert client.get("/biodiversity/demo", follow_redirects=False).headers["location"] == "/biodiversity?demo=1"
    m = client.get("/api/bdr/meta?demo=1").json()
    assert m["demo"] and m["me"]["expert"] and "DEMOANU2026" in m["demo_tracking_codes"]
    assert any(a["kind"] == "school" for a in m["areas"])
    s = client.get("/api/bdr/stats?demo=1").json()
    assert s["species"] >= 40 and s["one_health"] >= 20 and s["contributors"] >= 5
    assert client.get("/api/bdr/stats").json()["species"] == real_before        # the real register is untouched
    lib = client.get("/api/bdr/species?demo=1&one_health=1").json()
    assert lib["total"] >= 20 and all(r["one_health"] for r in lib["rows"])
    sid = next(r["id"] for r in client.get("/api/bdr/species?demo=1&q=tiger mosquito").json()["rows"])
    d = client.get(f"/api/bdr/species/{sid}?demo=1").json()
    assert d["species"]["one_health"]["role"] == "vector" and d["contributors"] and d["history"]
    thumb = d["records"][0]["media"][0]["thumb"]
    assert client.get(thumb + "&demo=1").headers["content-type"] == "image/jpeg"
    assert client.get("/api/bdr/track/DEMOANU2026?demo=1").json()["status"] == "approved"
    assert client.get("/api/bdr/track/DEMOASK2026?demo=1").json()["status"] == "needs_info"
    # the demo expert desk opens without an account, and shows the queue and history
    q = client.get("/api/bdr/review/queue?demo=1").json()["rows"]
    assert len(q) >= 3
    one = client.get(f"/api/bdr/review/contributions/{q[0]['id']}?demo=1").json()
    assert one["media"] and one["history"]
    assert len(client.get("/api/bdr/audit?demo=1&limit=2000").json()["rows"]) > 150
    assert client.get("/api/bdr/experts?demo=1").json()["rows"]
    assert "Lissachatina fulica" in client.get("/api/bdr/darwincore.csv?demo=1").text
    # nothing can be written to the demo
    assert client.post("/api/bdr/contributions?demo=1", json={"kind": "new_species", "agree": True,
                                                             "species": {"common_name_en": "x"}}).status_code == 403
    assert client.post(f"/api/bdr/review/contributions/{q[0]['id']}/decide?demo=1", json={"action": "reject"}).status_code == 403


def test_one_health_links_follow_profile_modules(client):
    from app.biodiversity.onehealth import link
    h = link("Pteropus medius")
    assert h["role"] == "reservoir" and h["href"] == "/oh/wildlife" and h["code"] == "A9"
    assert link("Aedes albopictus (Skuse)")["href"] == "/oh/vector"
    assert link("Ocimum tenuiflorum")["href"] is None and link("Unknown thing") is None
    from app.onehealth import catalogue
    assert catalogue.by_code()["E11"]["href"] == "/biodiversity"
