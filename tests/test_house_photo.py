"""Photo of the house (app/ext_house_photo.py): field staff add a photo, anyone who can open the house sees it,
metadata is removed, re-sends are not duplicated, only the taker or a coordinator removes it, never public."""
import base64
import io
import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"
os.environ.setdefault("OBS_UPLOAD_DIR", f"{_tmp}/uploads")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import ids  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.ext_house_photo import HousePhoto  # noqa: E402
from app.main import app  # noqa: E402
from app.models import GeoLsgi, GeoWard, User  # noqa: E402
from app.onboarding_models import AshaWard  # noqa: E402
from app.security import hash_password  # noqa: E402
from tests import test_register as tr  # noqa: E402
from tools import seed_demo  # noqa: E402

PW = seed_demo.DEMO_PASSWORD
W1 = [ids.make_household(7, 907, 1, n) for n in range(1, 4)]


def jpeg_with_exif(w=3000, h=2000) -> str:
    img = Image.new("RGB", (w, h), (120, 160, 200))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"            # Make
    exif[0x0110] = "SecretPhone 9"         # Model
    exif[0x0112] = 6                       # orientation: rotate 90
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif.tobytes())
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


@pytest.fixture(scope="module")
def client():
    seed_demo.main(reset=True)
    tr._tokens.clear()
    with TestClient(app) as c:
        h = tr.login(c, "coordinator")
        geo = ("district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml\n"
               "7,907,gp,Photo Panchayat,,999907,1,One,\n")
        assert c.post("/api/geo/upload", files={"file": ("g.csv", geo, "text/csv")}, headers=h).status_code == 200
        assert c.post("/api/households/batches", json={"district": "07", "lsgi_no": "907", "ward_no": 1,
                                                       "count": 3}, headers=h).status_code == 200
        db = SessionLocal()
        lsgi = db.query(GeoLsgi).filter_by(district_code="07", lsgi_no="907").one()
        w = db.query(GeoWard).filter_by(lsgi_id=lsgi.id, ward_no="001").one()
        for u, role in (("asha.ph1", "asha"), ("asha.ph2", "asha"), ("nio.ph1", "surveyor")):
            db.merge(User(username=u, full_name=u.upper(), role=role, sites="*", password_hash=hash_password(PW),
                          active=True, failed_logins=0))
        db.add(AshaWard(username="asha.ph1", ward_id=w.id, role="primary"))
        db.add(AshaWard(username="asha.ph2", ward_id=w.id, role="backup"))
        db.commit()
        db.close()
        yield c


def post(client, code, cid, user="asha.ph1", b64=None):
    return client.post(f"/api/hh/{code}/photos", headers=tr.login(client, user),
                       json={"photo_b64": b64 or jpeg_with_exif(), "client_id": cid, "taken_at": "2026-12-08T10:00:00Z"})


def test_add_view_and_metadata_removed(client):
    r = post(client, W1[0], "pcid-000001")
    assert r.status_code == 200, r.text
    ph = r.json()["photo"]
    assert ph["taken_by"] == "asha.ph1" and ph["taken_by_name"] == "ASHA.PH1"
    assert max(ph["width"], ph["height"]) == 1280 and ph["height"] > ph["width"]          # shrunk and turned upright
    img = client.get(ph["url"], headers=tr.login(client, "nio.ph1"))                     # surveyor sees it
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert b"SecretPhone" not in img.content and b"Exif" not in img.content[:200]
    lst = client.get(f"/api/hh/{W1[0]}/photos", headers=tr.login(client, "coordinator")).json()
    assert [p["id"] for p in lst["photos"]] == [ph["id"]]


def test_resend_is_not_a_duplicate_and_newest_first(client):
    a = post(client, W1[1], "pcid-000002").json()
    again = post(client, W1[1], "pcid-000002")
    assert again.status_code == 200 and again.json()["duplicate"] is True
    b = post(client, W1[1], "pcid-000003", user="nio.ph1").json()
    lst = client.get(f"/api/hh/{W1[1]}/photos", headers=tr.login(client, "asha.ph1")).json()["photos"]
    assert [p["id"] for p in lst] == [b["photo"]["id"], a["photo"]["id"]]
    assert post(client, W1[2], "pcid-000002").status_code == 409                          # same id, other house


def test_not_an_image_and_not_public(client):
    bad = "data:image/jpeg;base64," + base64.b64encode(b"<html>not a photo</html>").decode()
    assert post(client, W1[2], "pcid-000004", b64=bad).status_code == 415
    pid = client.get(f"/api/hh/{W1[0]}/photos", headers=tr.login(client, "asha.ph1")).json()["photos"][0]["id"]
    assert client.get(f"/api/hh/{W1[0]}/photos/{pid}").status_code == 401
    assert client.get(f"/api/hh/{W1[0]}/photos", headers=tr.login(client, "scientist")).status_code == 403
    assert "/photos" not in client.get(f"/api/public/h/{W1[0]}").text


def test_remove_only_by_taker_or_coordinator(client):
    pid = post(client, W1[2], "pcid-000005").json()["photo"]["id"]
    assert client.request("DELETE", f"/api/hh/{W1[2]}/photos/{pid}",
                          headers=tr.login(client, "asha.ph2")).status_code == 403
    db = SessionLocal()
    path = db.get(HousePhoto, pid).path
    db.close()
    assert os.path.exists(path)
    r = client.request("DELETE", f"/api/hh/{W1[2]}/photos/{pid}", headers=tr.login(client, "asha.ph1"),
                       json={"reason": "wrong house"})
    assert r.status_code == 200
    assert not os.path.exists(path)
    assert client.get(f"/api/hh/{W1[2]}/photos/{pid}", headers=tr.login(client, "asha.ph1")).status_code == 404
    db = SessionLocal()
    row = db.get(HousePhoto, pid)
    assert row.status == "removed" and row.removed_by == "asha.ph1" and row.removed_reason == "wrong house"
    db.close()
    pid2 = post(client, W1[2], "pcid-000006", user="nio.ph1").json()["photo"]["id"]
    assert client.request("DELETE", f"/api/hh/{W1[2]}/photos/{pid2}",
                          headers=tr.login(client, "coordinator")).status_code == 200
