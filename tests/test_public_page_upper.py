from fastapi.testclient import TestClient

from app.main import app


def test_uppercase_sticker_url_redirects():
    r = TestClient(app).get("/H/KL0703601100070", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/h/KL0703601100070"
