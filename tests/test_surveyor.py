"""The "surveyor" role (field data collector, e.g. NIO field staff) and tools/bulk_users.py.

A surveyor can sign in (kept signed in by default), open a house from its QR, register it end to end (consent,
details with names and phone, GPS, bottle, survey), see the houses they registered and the ward's houses with PII,
and nothing else: onboarding, users, queues, epidemic, IDSP, brain, portals, exports and admin answer 403.
"""
import io
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402

from app import ids  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.ext_devices import wants_remember  # noqa: E402
from app.main import app  # noqa: E402
from app.ext_devices import DeviceSession  # noqa: E402
from app.models import AddonResponse, HouseholdPII, User, WashSurvey  # noqa: E402
from app.security import PII_ROLES, ROLES, verify_password  # noqa: E402
from tests import test_register as tr  # noqa: E402
from tools import bulk_users, seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
SV_PW = "surveyor-pass-01"
W = [ids.make_household(7, 904, 1, n) for n in range(1, 5)]


def run_bulk(text: str, *args) -> tuple[int, str]:
    out = io.StringIO()
    rc = bulk_users.main(list(args), stdin=io.StringIO(text), stdout=out)
    return rc, out.getvalue()


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    tr._tokens.clear()
    with TestClient(app) as c:
        h = tr.login(c, "coordinator")
        geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
               "7,904,gp,Survey Panchayat,,999904,1,East,\n")
        assert c.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
        assert c.post("/api/households/batches", json={"district": "07", "lsgi_no": "904", "ward_no": 1, "count": 4},
                      headers=h).status_code == 200
        r = c.post("/api/bottles/batches", json={"count": 3, "year2": 26}, headers=h)
        assert r.status_code == 200
        first = int(ids.parse_bottle(r.json()["first"])["serial"])
        c.bottles = [ids.make_bottle(26, first + i) for i in range(3)]
        rc, out = run_bulk("username,full_name,role,password,sites\n"
                           f"nio.sv01,Test surveyor one,surveyor,{SV_PW},*\n")
        assert rc == 0, out
        yield c


def sv(client):
    r = client.post("/api/auth/login", json={"username": "nio.sv01", "password": SV_PW, "remember": False})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ------------------------------------------------------------------ role

def test_role_registered_everywhere():
    assert "surveyor" in ROLES and "surveyor" in PII_ROLES
    assert wants_remember(User(username="x", role="surveyor"), None) is True       # kept signed in by default
    assert wants_remember(User(username="x", role="surveyor"), False) is False


def test_surveyor_registers_a_house_end_to_end(client):
    h = sv(client)
    me = client.get("/api/me", headers=h).json()
    assert me["role"] == "surveyor" and me["pii"] is True
    assert client.get("/api/onboarding/account", headers=h).status_code == 200
    portal = client.get("/api/portal/me", headers=h).json()
    assert portal["home"] is None and portal["portals"] == []                       # lands on the dashboard
    assert client.get("/api/survey/spec", headers=h).status_code == 200
    assert client.get("/api/time", headers=h).status_code == 200
    code = W[0]
    first = client.get(f"/api/hh/{code}", headers=h)
    assert first.status_code == 200 and first.json()["status"] == "issued"
    b = tr.body("sv-full-000001", bottle={"code": ids.display_bottle(client.bottles[0]), "method": "scan"})
    r = client.post(f"/api/hh/{code}/register", json=b, headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "active" and j["survey_saved"] and not j["location_pending"]
    assert j["bottle"]["code"] == client.bottles[0] and j["head"]["name"] == "Reg Head"
    again = client.post(f"/api/hh/{code}/register", json=b, headers=h)               # offline queue retry
    assert again.status_code == 200 and again.json()["duplicate"] is True
    db = SessionLocal()
    assert db.get(HouseholdPII, code).phone == "9447011111"
    assert db.get(WashSurvey, "web-sv-full-000001").collector == "nio.sv01"
    assert db.query(AddonResponse).filter_by(instance_id="web-sv-full-000001").one().collector == "nio.sv01"
    db.close()
    # the household page shows names and phones to the collector
    page = client.get(f"/api/hh/{code}", headers=h).json()
    assert page["head"]["name"] == "Reg Head" and page["head"]["phone"] == "9447011111"
    # add-on only visit, a separate bottle link, and location on another house
    r = client.post(f"/api/hh/{W[1]}/register", headers=h,
                    json=tr.body("sv-addon-00001", mode="addon", nio={}, location=None, gps={"status": "denied"},
                                 bottle=None, no_sample=True))
    assert r.status_code == 200 and r.json()["location_pending"], r.text
    assert client.post(f"/api/hh/{W[1]}/samples", json={"bottle_code": ids.display_bottle(client.bottles[1]),
                                                         "method": "manual"}, headers=h).status_code == 200
    assert client.post(f"/api/hh/{W[1]}/location", json={"lat": 10.08, "lon": 76.21, "accuracy_m": 9},
                       headers=h).status_code == 200


def test_surveyor_sees_own_registrations_and_ward_houses_with_pii(client):
    h = sv(client)
    r = client.get("/api/my/survey", headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["pii"] is True and j["summary"]["registered_total"] == 2
    assert {m["code"] for m in j["mine"]} == {W[0], W[1]}
    m0 = next(m for m in j["mine"] if m["code"] == W[0])
    assert m0["head_name"] == "Reg Head" and m0["phone"] == "9447011111" and m0["form_scope"] == "full"
    assert m0["bottle"]
    assert len(j["wards"]) == 1 and j["wards"][0]["households"] == 4 and j["wards"][0]["registered_by_me"] == 2
    houses = {x["code"]: x for x in j["households"]}
    assert set(houses) == set(W) and houses[W[0]]["registered_by_me"] and not houses[W[2]]["registered_by_me"]
    assert houses[W[0]]["head_name"] == "Reg Head"
    assert client.get("/api/my/survey?ward_id=999999", headers=h).status_code == 403
    # a non-field role cannot use it
    assert client.get("/api/my/survey", headers=tr.login(client, "scientist")).status_code == 403


FORBIDDEN = [
    ("get", "/api/onboarding/camps"), ("post", "/api/onboarding/custom-fields"), ("get", "/api/onboarding/ward-review"),
    ("get", "/api/my/households"), ("post", "/api/admin/users"), ("get", "/api/admin/users/nio.sv01/devices"),
    ("get", "/api/admin/audit"), ("get", "/api/helpdesk/items"), ("get", "/api/helpdesk/meta"),
    ("post", "/api/epidemic/verify/1"), ("post", "/api/epidemic/verify-batch"), ("get", "/api/epidemic/followups/due"),
    ("get", "/api/epidemic/meta"), ("post", "/api/idsp/cases/1/verify"), ("get", "/api/idsp/queue"),
    ("get", "/api/queues"), ("get", "/api/wards/water"), ("get", "/api/programmes"), ("get", "/api/brain/catalog"),
    ("post", "/api/brain/query"), ("get", "/api/portal/health"), ("get", "/api/portal/ward/overview"),
    ("get", "/api/export/samples.csv"), ("get", "/api/records/households"), ("get", "/api/export/nio-format.csv"),
    ("get", "/api/summary"), ("get", "/api/sites"), ("get", "/api/tasks"), ("get", "/api/queries"),
    ("post", "/api/bottles/batches"), ("post", "/api/households/batches"), ("get", "/api/geo"),
    ("post", f"/api/hh/{W[0]}/passcode"), ("get", f"/api/epidemic/hh/{W[0]}/tasks"),
]


@pytest.mark.parametrize("method,path", FORBIDDEN)
def test_surveyor_gets_403_beyond_field_work(client, method, path):
    r = getattr(client, method)(path, headers=sv(client), **({"json": {}} if method == "post" else {}))
    assert r.status_code == 403, (path, r.status_code, r.text[:200])


def test_other_roles_unaffected_by_surveyor_allowlist(client):
    assert client.get("/api/queues", headers=tr.login(client, "coordinator")).status_code == 200
    assert client.get("/api/brain/catalog", headers=tr.login(client, "coordinator")).status_code == 200


# ------------------------------------------------------------------ tools/bulk_users.py

def test_bulk_users_validation_saves_nothing_and_hides_passwords():
    secret = "short-pw"
    rc, out = run_bulk("username,full_name,role,password,sites\n"
                       f"Bad Name!,X,surveyor,long-enough-pw,*\n"
                       f"ok.user1,Ok,nosuchrole,long-enough-pw,*\n"
                       f"ok.user2,Ok,surveyor,{secret},*\n"
                       f"ok.user3,Ok,surveyor,long-enough-pw,*\n"
                       f"ok.user3,Ok again,surveyor,long-enough-pw,*\n")
    assert rc == 1
    assert "line 2" in out and "line 3" in out and "line 4" in out and "line 6" in out and "twice" in out
    assert secret not in out and "long-enough-pw" not in out
    db = SessionLocal()
    assert db.get(User, "ok.user3") is None                                     # all or nothing
    db.close()
    rc, out = run_bulk("username,role\nx,y\n")
    assert rc == 1 and "missing column" in out
    rc, out = run_bulk("")
    assert rc == 2


def test_bulk_users_create_update_idempotent(client):
    csv1 = ("username,full_name,role,password\n"
            "nio.sv02,Surveyor two,surveyor,first-password-1\n"
            "nio.sv03,Surveyor three,surveyor,first-password-1\n")
    rc, out = run_bulk(csv1, "--dry-run")
    assert rc == 0 and "Dry run" in out
    db = SessionLocal()
    assert db.get(User, "nio.sv02") is None
    db.close()
    rc, out = run_bulk(csv1)
    assert rc == 0 and "2 created" in out and "first-password-1" not in out
    rc, out = run_bulk(csv1)
    assert rc == 0 and "0 created, 0 updated, 2 unchanged" in out                # idempotent
    db = SessionLocal()
    u = db.get(User, "nio.sv02")
    assert u.role == "surveyor" and u.sites == "*" and u.active
    db.close()
    # a "keep me signed in" session, then a lockout, then a reset from the file
    r = client.post("/api/auth/login", json={"username": "nio.sv02", "password": "first-password-1"})
    assert r.status_code == 200 and r.json().get("remembered") is True         # surveyor default: kept signed in
    for _ in range(6):
        client.post("/api/auth/login", json={"username": "nio.sv02", "password": "wrong-password-x", "remember": False})
    db = SessionLocal()
    assert db.get(User, "nio.sv02").locked_until is not None
    db.close()
    rc, out = run_bulk("username,full_name,role,password,sites\n"
                       "nio.sv02,Surveyor two,surveyor,second-password-2,DMA\n"
                       "nio.sv03,Surveyor three,surveyor,first-password-1\n")
    assert rc == 0 and "1 updated, 1 unchanged" in out, out
    assert "password" in out and "signed out on 1 device" in out and "second-password-2" not in out
    db = SessionLocal()
    u = db.get(User, "nio.sv02")
    assert verify_password("second-password-2", u.password_hash) and u.sites == "DMA"
    assert u.failed_logins == 0 and u.locked_until is None
    assert all(s.revoked_at is not None for s in db.query(DeviceSession).filter_by(username="nio.sv02"))
    db.close()
    r = client.post("/api/auth/login", json={"username": "nio.sv02", "password": "second-password-2", "remember": False})
    assert r.status_code == 200
    # an unlock-only update (same password) keeps sessions
    db = SessionLocal()
    db.get(User, "nio.sv03").failed_logins = 3
    db.commit()
    db.close()
    rc, out = run_bulk(csv1.replace("Surveyor two,surveyor,first-password-1", "Surveyor two,surveyor,second-password-2"))
    assert "nio.sv03" in out and "unlocked" in out and "sites" in out          # sv02 sites back to *


def test_bulk_users_runs_as_a_module_from_stdin(tmp_path):
    import subprocess
    import sys
    env = dict(os.environ)
    p = subprocess.run([sys.executable, "-m", "tools.bulk_users"], input="username,full_name,role,password\n"
                       "nio.sv09,Surveyor nine,surveyor,module-password-9\n", capture_output=True, text=True,
                       env=env, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert p.returncode == 0, p.stdout + p.stderr
    assert "1 created" in p.stdout and "module-password-9" not in p.stdout
