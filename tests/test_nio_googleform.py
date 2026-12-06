"""NIO's survey arrives as a Google Forms .xlsx with no bottle field: the importer must read xlsx, keep the
place label in "Ward name" (not PII), and find a W bottle code typed into any text field."""
import io
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ids  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import NioRecord, User  # noqa: E402
from app.security import hash_password  # noqa: E402


def test_google_form_xlsx_with_bottle_in_text():
    bottle = ids.display_bottle(ids.make_bottle(26, 77))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Timestamp", "Score", "Ward name", "Date", "Latitude", "Longitude", "Owner name"])
    ws.append(["2026-12-07 10:15:00", 0, f"Kannamaly 7A {bottle}", "2026-12-07", 9.87, 76.26, "Someone"])
    ws.append(["2026-12-07 10:40:00", 0, "Kannamaly 7B", "2026-12-07", 9.871, 76.261, "Someone else"])
    buf = io.BytesIO()
    wb.save(buf)
    with TestClient(app) as c:
        db = SessionLocal()
        if not db.get(User, "gf_co"):
            db.add(User(username="gf_co", full_name="c", role="coordinator", password_hash=hash_password("gf-password-2026")))
            db.commit()
        tok = c.post("/api/auth/login", json={"username": "gf_co", "password": "gf-password-2026"}).json()["token"]
        r = c.post("/api/import/nio", files={"file": ("nio.xlsx", buf.getvalue(), "application/octet-stream")},
                   headers={"Authorization": "Bearer " + tok})
        assert r.status_code == 200, r.text
        assert r.json()["inserted"] == 2
        recs = {x.raw.get("Ward name"): x for x in db.query(NioRecord).all()}
        a = recs[f"Kannamaly 7A {bottle}"]
        assert a.bottle_code == ids.make_bottle(26, 77) and a.lat == 9.87
        assert "Owner name" not in a.raw            # personal column dropped, place label kept
        assert recs["Kannamaly 7B"].bottle_code is None


def test_sample_id_column_and_typo_flagged():
    from app.models import DataIssue
    good = ids.display_bottle(ids.make_bottle(26, 88))
    bad = good[:-1] + str((int(good[-1]) + 1) % 10)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Timestamp", "Sample ID", "Date", "Latitude", "Longitude"])
    ws.append(["2026-12-07 11:00:00", good, "2026-12-07", 9.88, 76.27])
    ws.append(["2026-12-07 11:20:00", bad, "2026-12-07", 9.881, 76.271])
    buf = io.BytesIO()
    wb.save(buf)
    with TestClient(app) as c:
        db = SessionLocal()
        if not db.get(User, "gf_co"):
            db.add(User(username="gf_co", full_name="c", role="coordinator", password_hash=hash_password("gf-password-2026")))
            db.commit()
        tok = c.post("/api/auth/login", json={"username": "gf_co", "password": "gf-password-2026"}).json()["token"]
        r = c.post("/api/import/nio", files={"file": ("nio.xlsx", buf.getvalue(), "application/octet-stream")},
                   headers={"Authorization": "Bearer " + tok}).json()
        assert r["columns"]["bottle"] == "Sample ID"
        codes = {x.bottle_code for x in db.query(NioRecord).all()}
        assert ids.make_bottle(26, 88) in codes
        assert db.query(DataIssue).filter_by(kind="bad_code", ref=bad).count() == 1
