"""'Keep me signed in on this phone': device sessions (app/ext_devices.py)."""
import os
import tempfile
from datetime import datetime, timedelta, timezone

import jwt
import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.ext_devices import COOKIE, DeviceSession  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 12; SM-A135F) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}


@pytest.fixture(scope="module")
def seeded():
    seed_demo.main(reset=True)


def phone():
    """A fresh client = a separate phone with its own cookie jar."""
    return TestClient(app)


def sign_in(c, user, **kw):
    r = c.post("/api/auth/login", json={"username": user, "password": PW, **kw}, headers=UA)
    assert r.status_code == 200, r.text
    return r.json()


def me(c, token):
    return c.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code


def expired(token):
    """The same access token, but already past its expiry."""
    p = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
    p["exp"] = datetime.now(timezone.utc) - timedelta(minutes=1)
    return jwt.encode(p, config.SECRET_KEY, algorithm="HS256")


def test_field_roles_default_on_office_roles_default_off(seeded):
    with phone() as c:
        j = sign_in(c, "asha")
        assert j["remembered"] is True and c.cookies.get(COOKIE)
        assert "sid" in jwt.decode(j["token"], config.SECRET_KEY, algorithms=["HS256"])
    with phone() as c:
        j = sign_in(c, "jphn")
        assert j["remembered"] is True
    with phone() as c:
        j = sign_in(c, "admin")
        assert j["remembered"] is False and not c.cookies.get(COOKIE)
        assert "sid" not in jwt.decode(j["token"], config.SECRET_KEY, algorithms=["HS256"])
    with phone() as c:                                                    # admin may tick the box
        assert sign_in(c, "coordinator", remember=True)["remembered"] is True
    with phone() as c:                                                    # an ASHA may untick it
        assert sign_in(c, "asha", remember=False)["remembered"] is False and not c.cookies.get(COOKIE)


def test_cookie_is_httponly_lax_and_scoped(seeded):
    with phone() as c:
        r = c.post("/api/auth/login", json={"username": "asha", "password": PW}, headers=UA)
        sc = r.headers["set-cookie"].lower()
        assert "httponly" in sc and "samesite=lax" in sc and "path=/api/auth" in sc
        assert f"max-age={config.DEVICE_SESSION_DAYS * 86400}" in sc


def test_survives_access_token_expiry_through_refresh(seeded):
    with phone() as c:
        tok = sign_in(c, "asha")["token"]
        old = expired(tok)
        assert me(c, old) == 401                                           # access token expired
        r = c.post("/api/auth/refresh")
        assert r.status_code == 200 and r.json()["user"]["role"] == "asha"
        assert me(c, r.json()["token"]) == 200
        db = SessionLocal()
        s = db.query(DeviceSession).filter_by(username="asha").order_by(DeviceSession.id.desc()).first()
        assert s.device_label == "Android phone, Chrome" and s.expires_at > datetime.utcnow() + timedelta(days=170)
        s.expires_at = datetime.utcnow() + timedelta(days=1)               # rolling: next use extends it again
        db.commit()
        assert c.post("/api/auth/refresh").status_code == 200
        db.refresh(s)
        assert s.expires_at > datetime.utcnow() + timedelta(days=170)
        db.close()


def test_refresh_without_cookie_or_expired_session_refused(seeded):
    with phone() as c:
        assert c.post("/api/auth/refresh").status_code == 401
    with phone() as c:
        sign_in(c, "asha")
        db = SessionLocal()
        s = db.query(DeviceSession).filter_by(username="asha").order_by(DeviceSession.id.desc()).first()
        s.expires_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
        db.close()
        assert c.post("/api/auth/refresh").status_code == 401


def test_logout_revokes_this_device_only(seeded):
    with phone() as a, phone() as b:
        ta, tb = sign_in(a, "jphn")["token"], sign_in(b, "jphn")["token"]
        assert a.post("/api/auth/logout", headers={"Authorization": f"Bearer {ta}"}).json() == {"ok": True}
        assert me(a, ta) == 401 and a.post("/api/auth/refresh").status_code == 401
        assert me(b, tb) == 200 and b.post("/api/auth/refresh").status_code == 200


def test_admin_and_coordinator_sign_out_all_devices(seeded):
    with phone() as a, phone() as b, phone() as adm:
        ta, tb = sign_in(a, "doctor", remember=True)["token"], sign_in(b, "doctor", remember=True)["token"]
        h = {"Authorization": f"Bearer {sign_in(adm, 'coordinator')['token']}"}
        d = adm.get("/api/admin/users/doctor/devices", headers=h).json()["devices"]
        assert sum(x["active"] for x in d) >= 2
        r = adm.post("/api/admin/users/doctor/devices/revoke-all", headers=h)
        assert r.status_code == 200 and r.json()["revoked"] >= 2
        assert me(a, ta) == 401 and me(b, tb) == 401
        assert a.post("/api/auth/refresh").status_code == 401 and b.post("/api/auth/refresh").status_code == 401
        assert adm.post("/api/admin/users/admin/devices/revoke-all", headers=h).status_code == 403   # not an admin
        assert adm.post("/api/admin/users/nobody/devices/revoke-all", headers=h).status_code == 404
        ha = {"Authorization": f"Bearer {sign_in(adm, 'asha')['token']}"}
        assert adm.post("/api/admin/users/doctor/devices/revoke-all", headers=ha).status_code == 403


def test_disabled_user_and_password_reset(seeded):
    with phone() as c, phone() as adm:
        tok = sign_in(c, "mo", remember=True)["token"]
        db = SessionLocal()
        db.get(User, "mo").active = False
        db.commit()
        assert me(c, tok) == 401 and c.post("/api/auth/refresh").status_code == 401
        db.get(User, "mo").active = True
        db.commit()
        db.close()
        assert c.post("/api/auth/refresh").status_code == 401                # the session stays revoked
        tok = sign_in(c, "dso", remember=True)["token"]
        h = {"Authorization": f"Bearer {sign_in(adm, 'admin')['token']}"}
        r = adm.post("/api/admin/users", headers=h, json={"username": "dso", "full_name": "DSO", "role": "dso",
                                                           "sites": "*", "password": PW})
        assert r.status_code == 200
        assert me(c, tok) == 401 and c.post("/api/auth/refresh").status_code == 401


def test_own_password_change_keeps_this_device_signs_out_others(seeded):
    with phone() as a, phone() as b:
        ta, tb = sign_in(a, "ward", remember=True)["token"], sign_in(b, "ward", remember=True)["token"]
        new = "a-brand-new-password-1"
        r = a.post("/api/onboarding/password", headers={"Authorization": f"Bearer {ta}"},
                   json={"old_password": PW, "new_password": new})
        assert r.status_code == 200, r.text
        assert me(a, ta) == 200 and me(b, tb) == 401
        db = SessionLocal()
        from app.security import hash_password
        db.get(User, "ward").password_hash = hash_password(PW)
        db.commit()
        db.close()


def test_my_devices_and_demo_logins(seeded):
    with phone() as c:
        tok = sign_in(c, "asha")["token"]
        d = c.get("/api/auth/devices", headers={"Authorization": f"Bearer {tok}"}).json()["devices"]
        assert any(x["this_device"] and x["active"] for x in d)
    for user in ("admin", "coordinator", "scientist", "doctor", "asha", "ward", "medcol", "jphn", "mo", "dso", "lab"):
        with phone() as c:
            assert me(c, sign_in(c, user)["token"]) == 200, user
    with phone() as c:
        assert c.post("/api/auth/login", json={"username": "asha", "password": "wrong-password"}).status_code == 401
        assert not c.cookies.get(COOKIE)


def test_auth_js_is_loaded_before_every_staff_page_script():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "web"
    for page in ("index", "staff_hh", "onboarding", "epidemic", "programmes", "portal", "queries", "station_import"):
        html = (web / f"{page}.html").read_text()
        i = html.index('src="/static/auth.js"')
        assert all(i < html.index(m.group(0)) for m in __import__("re").finditer(r'src="/static/(?!auth)[a-z_]+\.js"', html)), page


def test_login_username_case_insensitive(seeded):
    client = TestClient(app)
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password
    db = SessionLocal()
    db.merge(User(username="case.check", full_name="Case", role="asha", sites="*",
                  password_hash=hash_password("casecheck26"), active=True, failed_logins=0))
    db.commit(); db.close()
    r = client.post("/api/auth/login", json={"username": "Case.Check ", "password": "casecheck26"})
    assert r.status_code == 200 and r.json()["user"]["username"] == "case.check"
