"""OTP channels: WhatsApp (Meta Cloud API) and SMS (MSG91), matching by WhatsApp number, fallback, masking.
No network: `requests.post` is mocked."""
import logging
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

import pytest
import requests
from openpyxl import load_workbook

_tmp = tempfile.mkdtemp()
os.environ.setdefault("OBS_DATABASE_URL", f"sqlite:///{_tmp}/test_otp_channels.db")
os.environ["OBS_ENVIRONMENT"] = "staging"

from fastapi.testclient import TestClient  # noqa: E402

from app import ext_contacts, ids, otp, public  # noqa: E402
from app import models as m  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PHONE, WA = "9847012345", "9946055555"
HH = ids.make_household(7, 36, 3, 1)
HH_B = ids.make_household(7, 36, 3, 2)


class Rec(otp.OtpProvider):
    def __init__(self, name, channel, fail=False):
        self.name, self.channel, self.fail, self.sent = name, channel, fail, []

    def send_code(self, phone, otp_, message, lang="en"):
        if self.fail:
            raise otp.ProviderError("boom")
        self.sent.append((phone, otp_, lang))


def pair(wa_fail=False):
    wa, sms = Rec("whatsapp", "whatsapp", wa_fail), Rec("msg91", "sms")
    otp.set_provider(None)
    otp._providers = {"whatsapp": wa, "sms": sms}
    return wa, sms


@pytest.fixture(scope="module")
def client():
    init_db()
    if not any(getattr(r, "path", "") == "/api/public/h/{code}" for r in app.routes):
        app.include_router(public.router)
    db = SessionLocal()
    for code in (HH, HH_B):
        db.merge(m.Household(hh_id=code, code_scheme="kl", status="active"))
    db.flush()
    db.merge(m.HouseholdPII(hh_id=HH, head_name="X", phone=PHONE))
    db.merge(m.HouseholdPII(hh_id=HH_B, head_name="Y", phone="9000011111"))
    ext_contacts.save_whatsapp(db, HH, WA, True)
    db.commit()
    db.close()
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def reset():
    public.reset_limits()
    db = SessionLocal()
    db.query(otp.HouseholdOtp).delete()
    db.commit()
    db.close()
    yield
    otp.set_provider(None)


def req(client, phone, code=HH, **kw):
    r = client.post(f"/api/public/h/{code}/otp", json={"phone": phone, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_match_by_whatsapp_number_and_phone(client):
    wa, sms = pair()
    req(client, WA)
    assert wa.sent and wa.sent[0][0] == WA and not sms.sent        # registered WhatsApp number -> WhatsApp first
    req(client, PHONE)
    assert sms.sent and sms.sent[0][0] == PHONE                     # plain phone -> SMS
    n = len(wa.sent) + len(sms.sent)
    req(client, "9111111111")                                       # unknown number: nothing
    req(client, WA, code=HH_B)                                      # WhatsApp number of another home: nothing
    assert len(wa.sent) + len(sms.sent) == n


def test_neutral_response_identical(client):
    pair()
    a, b, c = req(client, WA), req(client, "9111111111"), req(client, WA, code=HH_B)
    assert a == b == c and a["ok"]
    assert "WhatsApp" in a["message_en"]


def test_user_choice_and_defaults(client):
    wa, sms = pair()
    req(client, WA, channel="sms")
    assert sms.sent and not wa.sent                                 # explicit SMS honoured
    req(client, PHONE, channel="whatsapp")
    assert wa.sent and wa.sent[-1][0] == PHONE                      # explicit WhatsApp for the phone number
    req(client, WA, lang="ml")
    assert wa.sent[-1][2] == "ml"
    r = client.post(f"/api/public/h/{HH}/otp", json={"phone": WA, "channel": "fax"})
    assert r.status_code == 422


def test_whatsapp_failure_falls_back_to_sms(client):
    wa, sms = pair(wa_fail=True)
    req(client, WA)
    assert not wa.sent and sms.sent and sms.sent[0][0] == WA


def test_whatsapp_only_uses_whatsapp_for_any_matching_number(client):
    wa = Rec("whatsapp", "whatsapp")
    otp._providers = {"whatsapp": wa}
    req(client, PHONE)
    assert wa.sent
    assert otp.available_channels() == ["whatsapp"]


def test_no_consent_means_not_registered(client):
    wa, sms = pair()
    db = SessionLocal()
    ext_contacts.save_whatsapp(db, HH_B, "9222233333", False)
    db.commit()
    db.close()
    req(client, "9222233333", code=HH_B)
    assert not wa.sent and not sms.sent


def test_verify_after_whatsapp_number_and_channels_endpoint(client):
    pair()
    cap = []
    otp._providers["whatsapp"].send_code = lambda p, o, msg="", lang="en": cap.append(o)
    req(client, WA)
    r = client.post(f"/api/public/h/{HH}/otp/verify", json={"phone": WA, "otp": cap[-1]})
    assert r.status_code == 200 and r.json()["token"]
    assert client.get("/api/public/otp/channels").json() == {"channels": ["whatsapp", "sms"]}


# ------------------------------------------------------------------ payloads (mocked requests)

def resp(status=200, body=None):
    r = mock.Mock()
    r.status_code, r.json.return_value = status, body if body is not None else {}
    return r


def wa_env(monkeypatch):
    for k, v in {"OBS_WA_TOKEN": "tok-secret", "OBS_WA_PHONE_NUMBER_ID": "123456", "OBS_WA_TEMPLATE": "obs_otp",
                 "OBS_WA_LANG": "en", "OBS_WA_LANGS": "en,ml", "OBS_WA_API_VERSION": "v21.0"}.items():
        monkeypatch.setenv(k, v)


def test_meta_payload_and_request(monkeypatch):
    wa_env(monkeypatch)
    p = otp.MetaWhatsAppProvider()
    with mock.patch.object(otp.requests, "post", return_value=resp(200, {"messages": [{"id": "x"}]})) as post:
        p.send_code("9946055555", "123456", lang="ml")
    args, kw = post.call_args
    assert args[0] == "https://graph.facebook.com/v21.0/123456/messages"
    assert kw["headers"]["Authorization"] == "Bearer tok-secret" and kw["timeout"]
    assert kw["json"] == {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": "919946055555", "type": "template",
        "template": {"name": "obs_otp", "language": {"code": "ml"}, "components": [
            {"type": "body", "parameters": [{"type": "text", "text": "123456"}]},
            {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": "123456"}]}]}}
    # unapproved language falls back to the default; send(message) extracts the code
    assert p.build_payload(WA, "654321", "ta")["template"]["language"]["code"] == "en"
    with mock.patch.object(otp.requests, "post", return_value=resp(200)) as post:
        p.send(WA, "your code is 777888. Valid")
    assert post.call_args[1]["json"]["template"]["components"][0]["parameters"][0]["text"] == "777888"


@pytest.mark.parametrize("status,code,reason,retry", [(401, 190, "auth", False), (400, 131026, "undeliverable", False),
                                                      (429, 130429, "rate_limit", True), (500, None, "http_500", True)])
def test_meta_error_mapping(monkeypatch, status, code, reason, retry):
    wa_env(monkeypatch)
    body = {"error": {"code": code, "message": "has 9946055555 and 123456"}} if code else {}
    with mock.patch.object(otp.requests, "post", return_value=resp(status, body)):
        with pytest.raises(otp.ProviderError) as e:
            otp.MetaWhatsAppProvider().send_code(WA, "123456")
    assert e.value.reason == reason and e.value.retryable is retry
    assert "9946055555" not in str(e.value) and "123456" not in str(e.value)


def test_meta_timeout_not_configured_and_bad_code(monkeypatch):
    wa_env(monkeypatch)
    with mock.patch.object(otp.requests, "post", side_effect=requests.Timeout("slow")):
        with pytest.raises(otp.ProviderError) as e:
            otp.MetaWhatsAppProvider().send_code(WA, "123456")
    assert e.value.reason == "timeout" and e.value.retryable
    for k in ("OBS_WA_TOKEN",):
        monkeypatch.delenv(k)
    with pytest.raises(otp.ProviderError, match="not_configured"):
        otp.MetaWhatsAppProvider().send_code(WA, "123456")
    wa_env(monkeypatch)
    with pytest.raises(otp.ProviderError, match="bad_code"):
        otp.MetaWhatsAppProvider().build_payload(WA, "1234567890123456")


def msg91_env(monkeypatch):
    monkeypatch.setenv("OBS_MSG91_AUTHKEY", "key-secret")
    monkeypatch.setenv("OBS_MSG91_TEMPLATE_ID", "tmpl1")
    monkeypatch.setenv("OBS_MSG91_SENDER", "OBSKRL")


def test_msg91_request_and_errors(monkeypatch):
    msg91_env(monkeypatch)
    p = otp.Msg91Provider()
    with mock.patch.object(otp.requests, "post", return_value=resp(200, {"type": "success", "request_id": "r"})) as post:
        p.send_code(PHONE, "123456")
    args, kw = post.call_args
    assert args[0] == "https://control.msg91.com/api/v5/otp"
    assert kw["headers"]["authkey"] == "key-secret"
    assert kw["params"] == {"template_id": "tmpl1", "mobile": "91" + PHONE, "otp": "123456", "otp_expiry": 5,
                            "realTimeResponse": 1}
    for r, reason in ((resp(200, {"type": "error", "message": "x"}), "rejected"),
                      (resp(200, {"type": "error", "code": "201"}), "auth"), (resp(401), "auth"),
                      (resp(503), "server")):
        with mock.patch.object(otp.requests, "post", return_value=r):
            with pytest.raises(otp.ProviderError) as e:
                p.send_code(PHONE, "123456")
        assert e.value.reason == reason


def test_provider_selection_from_env(monkeypatch):
    msg91_env(monkeypatch)
    wa_env(monkeypatch)
    for mode, chans in (("console", ["sms"]), ("whatsapp", ["whatsapp"]), ("msg91", ["sms"]),
                        ("whatsapp+msg91", ["whatsapp", "sms"])):
        monkeypatch.setenv("OBS_OTP_PROVIDER", mode)
        otp.set_provider(None)
        assert otp.available_channels() == chans, mode


# ------------------------------------------------------------------ logging

def test_logs_never_contain_code_or_full_phone(monkeypatch, caplog):
    wa_env(monkeypatch)
    msg91_env(monkeypatch)
    monkeypatch.setenv("OBS_OTP_PROVIDER", "whatsapp+msg91")
    monkeypatch.setattr(otp.config, "ENVIRONMENT", "production", raising=False)
    otp.set_provider(None)
    caplog.set_level(logging.DEBUG)
    calls = [resp(400, {"error": {"code": 131026, "message": "bad 9946055555"}}), resp(200, {"type": "success"})]
    with mock.patch.object(otp.requests, "post", side_effect=calls):
        used = otp.deliver(WA, "246810", "code 246810", wa_registered=True)
    assert used == "sms"
    assert "246810" not in caplog.text and WA not in caplog.text and "***555" in caplog.text
    assert otp.mask("+91 99460 55555") == "***555"


# ------------------------------------------------------------------ forms and import

@pytest.mark.parametrize("form", ["obs_tag_house", "obs_office_entry", "obs_household_survey"])
def test_forms_have_whatsapp_fields(form):
    ws = load_workbook(ROOT / "forms" / "dist" / f"{form}.xlsx")["survey"]
    rows = {r[1].value: [c.value for c in r] for r in ws.iter_rows(min_row=2)}
    assert "wa_opt" in rows and "whatsapp" in rows
    assert any("regex" in str(v) and "[6-9][0-9]{9}" in str(v) for v in rows["whatsapp"])
    assert "${wa_opt}='other'" in rows["whatsapp"]
    assert any(re.search("[ഀ-ൿ]", str(v)) for v in rows["whatsapp"])        # Malayalam label
    ch = load_workbook(ROOT / "forms" / "dist" / f"{form}.xlsx")["choices"]
    assert {r[1].value for r in ch.iter_rows(min_row=2) if r[0].value == "wa_opt"} == {"same", "other", "none"}


def staff(role="coordinator"):
    from app.security import hash_password, make_token
    db = SessionLocal()
    u = db.get(m.User, f"otp_{role}") or m.User(username=f"otp_{role}", full_name="T", role=role, sites="*",
                                                password_hash=hash_password("x" * 12), active=True)
    db.merge(u)
    db.commit()
    tok = make_token(u)
    db.close()
    return {"Authorization": f"Bearer {tok}"}


def test_save_helpers_and_staff_endpoint(client):
    db = SessionLocal()
    ext_contacts.save_whatsapp_choice(db, HH_B, "same", None, "+91 90000 11111")
    db.commit()
    assert ext_contacts.household_whatsapp(db, HH_B) == "9000011111"
    ext_contacts.save_whatsapp_choice(db, HH_B, "other", "12345", None)       # invalid: unchanged
    assert ext_contacts.household_whatsapp(db, HH_B) == "9000011111"
    ext_contacts.save_whatsapp_choice(db, HH_B, "none", None, None)
    db.commit()
    assert ext_contacts.household_whatsapp(db, HH_B) is None
    db.close()
    url = f"/api/households/{HH_B}/whatsapp"
    assert client.put(url, json={"whatsapp": "9000011111"}).status_code == 401
    assert client.put(url, json={"whatsapp": "9000011111"}, headers=staff("lab")).status_code == 403
    h = staff()
    assert client.put(url, json={"whatsapp": "12"}, headers=h).status_code == 422
    assert client.put(url, json={"whatsapp": "+91 90000 22222"}, headers=h).status_code == 200
    assert client.get(url, headers=h).json() == {"hh_id": HH_B, "whatsapp": "9000022222", "whatsapp_consent": True}
    client.put(url, json={"whatsapp": ""}, headers=h)
    assert client.get(url, headers=h).json()["whatsapp"] is None


def test_csv_import_whatsapp(client):
    from app.imports import ADDON_COLUMNS
    hdr = ",".join(ADDON_COLUMNS) + "\n"
    def row(**kw):
        d = dict.fromkeys(ADDON_COLUMNS, "")
        d.update(hh_code=HH_B, collected_on="2026-12-12", mode="paper", consent="1", **kw)
        return ",".join(d[c] for c in ADDON_COLUMNS) + "\n"
    h = staff()
    up = lambda body: client.post("/api/import/addon", files={"file": ("a.csv", hdr + body, "text/csv")}, headers=h).json()
    r = up(row(phone="9000011111", whatsapp="same", head_name="Y"))
    assert not r["errors"], r
    db = SessionLocal()
    assert ext_contacts.household_whatsapp(db, HH_B) == "9000011111"
    db.close()
    r = up(row(whatsapp="12345"))
    assert any(e["field"] == "whatsapp" for e in r["errors"])
    r = up(row(whatsapp="9333344444"))
    db = SessionLocal()
    assert ext_contacts.household_whatsapp(db, HH_B) == "9333344444"
    db.close()


def test_odk_ingest_saves_whatsapp(client):
    from app import sync_odk
    db = SessionLocal()
    base = {"hh_code": HH_B, "phone": "9000011111", "today": "2026-12-12", "_submitter": "t"}
    ext_contacts.save_whatsapp(db, HH_B, None, False)
    db.commit()
    sync_odk.ingest_office_entry(db, {**base, "_instance_id": "uuid:wa1", "collected_on": "2026-12-12",
                                      "consent": "no", "wa_opt": "other", "whatsapp": "9555566666"})
    db.commit()
    assert ext_contacts.household_whatsapp(db, HH_B) is None              # no consent: nothing stored
    sync_odk.ingest_office_entry(db, {**base, "_instance_id": "uuid:wa2", "collected_on": "2026-12-12",
                                      "wa_opt": "other", "whatsapp": "9555566666"})
    db.commit()
    assert ext_contacts.household_whatsapp(db, HH_B) == "9555566666"
    sync_odk.ingest_tag_house(db, {**base, "_instance_id": "uuid:wa3", "wa_opt": "same"})
    db.commit()
    assert ext_contacts.household_whatsapp(db, HH_B) == "9000011111"
    db.close()
