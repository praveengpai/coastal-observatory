"""One-time passwords and short-lived household tokens for the public QR page.

Rules (docs/HOUSEHOLD_QR_BRIEF.md sections 4 and 6.2):
- An OTP is sent only when the number matches `household_pii.phone` OR the household's registered WhatsApp number
  (`household_contact.whatsapp`, app/ext_contacts.py) for that household code, but the caller always receives the
  same neutral answer, so nobody can find out which number belongs to which home.
- Only a keyed hash of the OTP is stored. It expires after 5 minutes and allows 3 attempts.
- A successful check returns a JWT with scope `household:{code}` valid for 30 minutes. Its `sub` is
  `household:{code}`, which can never equal a staff username, so it cannot open any staff endpoint.
- Delivery goes through providers (OBS_OTP_PROVIDER = console | whatsapp | msg91 | whatsapp+msg91):
  `ConsoleProvider` (development), `MetaWhatsAppProvider` (WhatsApp Cloud API authentication template) and
  `Msg91Provider` (SMS with a DLT template). Channel: WhatsApp first when the number is the household's registered
  WhatsApp number and WhatsApp is configured, else SMS; the caller may choose; with `whatsapp+msg91` a WhatsApp
  failure falls back to SMS. The code and the full phone number are never logged outside the dev console.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt
import requests
from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import config
from .db import Base

log = logging.getLogger("obs.otp")

OTP_TTL = timedelta(minutes=5)
OTP_MAX_ATTEMPTS = 3
TOKEN_MINUTES = 30
NEUTRAL_EN = ("If this number is registered for this home, a code has been sent on WhatsApp or by SMS. "
              "It is valid for 5 minutes.")
NEUTRAL_ML = ("ഈ നമ്പർ ഈ വീടിനായി രജിസ്റ്റർ ചെയ്തിട്ടുണ്ടെങ്കിൽ വാട്സ്ആപ്പിലോ SMS ആയോ ഒരു കോഡ് അയച്ചിട്ടുണ്ട്. "
              "5 മിനിറ്റ് വരെ ഇത് ഉപയോഗിക്കാം.")


class HouseholdOtp(Base):
    """Hashes only: no OTP, phone number or household code is stored in readable form."""
    __tablename__ = "household_otp"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(String(64), index=True)       # HMAC(code | phone)
    otp_hash: Mapped[str] = mapped_column(String(64))                  # HMAC(code | phone | otp)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[int] = mapped_column(Integer, default=0)


# ------------------------------------------------------------------ providers

CHANNELS = ("whatsapp", "sms")



def _brand() -> str:
    """Name in the SMS (profile branding.sms_name, else branding.title). India: must match the DLT-registered template."""
    from . import profile
    return profile.get("branding.sms_name") or profile.get("branding.title") or "One Health Observatory"

def mask(phone: str | None) -> str:
    """For logs: never the full number."""
    d = re.sub(r"\D", "", phone or "")
    return "***" + d[-3:] if d else "***"


class ProviderError(Exception):
    """A delivery failure with a safe reason (no code, no phone number, no provider message text)."""

    def __init__(self, reason: str, retryable: bool = False):
        super().__init__(reason)
        self.reason, self.retryable = reason, retryable


class OtpProvider:
    name = "base"
    channel = "sms"

    def send(self, phone: str, message: str) -> None:
        raise NotImplementedError

    def send_code(self, phone: str, otp: str, message: str, lang: str = "en") -> None:
        """Providers that need the bare code (templates) override this; the default sends the full message."""
        self.send(phone, message)


class ConsoleProvider(OtpProvider):
    """Development only: writes the message to the log. In production the text is NOT logged."""
    name = "console"
    channel = "sms"
    outbox: list = []          # last messages, so tests and a developer can read them

    def send(self, phone: str, message: str) -> None:
        if config.ENVIRONMENT == "production":
            log.warning("OTP generated but no gateway is configured (OBS_OTP_PROVIDER); nothing was sent.")
            return
        self.outbox.append({"phone": phone, "message": message})
        del self.outbox[:-20]
        log.warning("DEV OTP to %s: %s", mask(phone), message)


class SmsGatewayProvider(OtpProvider):
    """Legacy stub kept for OBS_OTP_PROVIDER=sms. Use msg91 instead."""
    name = "sms"
    channel = "sms"

    def send(self, phone: str, message: str) -> None:
        raise NotImplementedError("Generic SMS gateway is not implemented: use OBS_OTP_PROVIDER=msg91.")


def _intl(phone: str) -> str:
    """91 + 10 digits, no plus sign (the form both APIs accept)."""
    ph = norm_phone(phone)
    if not ph:
        raise ProviderError("bad_number")
    return "91" + ph


# WhatsApp Business Platform (Cloud API) error codes -> safe reason. Codes from Meta's "Error codes" reference:
# https://developers.facebook.com/docs/whatsapp/cloud-api/support/error-codes
WA_ERRORS = {
    190: ("auth", False), 200: ("auth", False), 10: ("auth", False), 131005: ("auth", False),
    131026: ("undeliverable", False), 131030: ("recipient_not_allowed", False), 131047: ("window", False),
    131042: ("payment", False), 131048: ("spam_limit", True), 131056: ("pair_rate_limit", True),
    130429: ("rate_limit", True), 80007: ("rate_limit", True), 4: ("rate_limit", True),
    132000: ("template_params", False), 132001: ("template_missing", False), 132005: ("template_text", False),
    132007: ("template_policy", False), 132012: ("template_params", False), 132015: ("template_paused", False),
    132016: ("template_disabled", False), 131000: ("server", True), 131016: ("server", True), 1: ("server", True),
    2: ("server", True), 100: ("bad_request", False),
}


class MetaWhatsAppProvider(OtpProvider):
    """WhatsApp Business Platform Cloud API, AUTHENTICATION template with the code as body parameter and as the
    copy-code button parameter. Official docs:
      send payload (copy code):  https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/authentication-templates/copy-code-button-authentication-templates/
      templates overview:        https://developers.facebook.com/docs/whatsapp/business-management-api/authentication-templates
      endpoint:                  POST https://graph.facebook.com/v{ver}/{phone_number_id}/messages
    The code appears twice in the payload (body and button; it is required by the API) and has at most 15
    characters. Env: OBS_WA_TOKEN, OBS_WA_PHONE_NUMBER_ID, OBS_WA_TEMPLATE, OBS_WA_LANG (default en),
    OBS_WA_LANGS (comma list of languages with an approved template, default = OBS_WA_LANG),
    OBS_WA_API_VERSION (default 21.0)."""
    name = "whatsapp"
    channel = "whatsapp"
    TIMEOUT = (5, 10)                 # connect, read (seconds)

    def __init__(self):
        e = os.environ.get
        self.token, self.phone_number_id = e("OBS_WA_TOKEN", ""), e("OBS_WA_PHONE_NUMBER_ID", "")
        self.template, self.lang = e("OBS_WA_TEMPLATE", ""), e("OBS_WA_LANG", "en") or "en"
        self.langs = [x.strip() for x in (e("OBS_WA_LANGS") or self.lang).split(",") if x.strip()]
        self.version = (e("OBS_WA_API_VERSION", "21.0") or "21.0").lstrip("v")

    @property
    def configured(self) -> bool:
        return bool(self.token and self.phone_number_id and self.template)

    @property
    def url(self) -> str:
        return f"https://graph.facebook.com/v{self.version}/{self.phone_number_id}/messages"

    def language_for(self, lang: str | None) -> str:
        return lang if lang and lang in self.langs else self.lang

    def build_payload(self, phone: str, otp: str, lang: str | None = None) -> dict:
        if not re.fullmatch(r"[0-9A-Za-z]{1,15}", otp or ""):
            raise ProviderError("bad_code")
        return {
            "messaging_product": "whatsapp", "recipient_type": "individual", "to": _intl(phone), "type": "template",
            "template": {"name": self.template, "language": {"code": self.language_for(lang)},
                         "components": [
                             {"type": "body", "parameters": [{"type": "text", "text": otp}]},
                             {"type": "button", "sub_type": "url", "index": "0",
                              "parameters": [{"type": "text", "text": otp}]}]}}

    def send(self, phone: str, message: str) -> None:
        m = re.search(r"\b(\d{4,8})\b", message or "")
        if not m:
            raise ProviderError("no_code")
        self.send_code(phone, m.group(1), message)

    def send_code(self, phone: str, otp: str, message: str = "", lang: str = "en") -> None:
        if not self.configured:
            raise ProviderError("not_configured")
        payload = self.build_payload(phone, otp, lang)
        try:
            r = requests.post(self.url, json=payload, timeout=self.TIMEOUT,
                              headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        except requests.Timeout:
            raise ProviderError("timeout", True) from None
        except requests.RequestException:
            raise ProviderError("network", True) from None
        if r.status_code >= 400:
            try:
                err = (r.json() or {}).get("error") or {}
            except ValueError:
                err = {}
            reason, retry = WA_ERRORS.get(err.get("code"), ("http_%d" % r.status_code, r.status_code >= 500))
            log.error("WhatsApp send to %s failed: %s (meta code %s, http %s)", mask(phone), reason,
                      err.get("code"), r.status_code)
            raise ProviderError(reason, retry)


class Msg91Provider(OtpProvider):
    """SMS through MSG91's Send OTP API with a DLT-approved template.
      POST https://control.msg91.com/api/v5/otp?template_id=..&mobile=91XXXXXXXXXX&otp=..&otp_expiry=5
      header `authkey: <key>`, JSON body {} (template variables, none needed for ##OTP##).
    Doc: https://docs.msg91.com/otp/send-otp (the page could not be fetched while building; the shape was
    checked against MSG91's published OTP API v5 description: https://control.msg91.com/api/v5/otp). MSG91 can
    answer HTTP 200 with {"type":"error"} (or code 201 for a bad auth key), so the body is always checked.
    The DLT sender (header) ID is bound to the template at MSG91; OBS_MSG91_SENDER is kept for reference only.
    Env: OBS_MSG91_AUTHKEY, OBS_MSG91_TEMPLATE_ID, OBS_MSG91_SENDER."""
    name = "msg91"
    channel = "sms"
    URL = "https://control.msg91.com/api/v5/otp"
    TIMEOUT = (5, 10)

    def __init__(self):
        e = os.environ.get
        self.authkey, self.template_id, self.sender = e("OBS_MSG91_AUTHKEY", ""), e("OBS_MSG91_TEMPLATE_ID", ""), \
            e("OBS_MSG91_SENDER", "")

    @property
    def configured(self) -> bool:
        return bool(self.authkey and self.template_id)

    def build_request(self, phone: str, otp: str) -> dict:
        if not re.fullmatch(r"[0-9]{4,9}", otp or ""):
            raise ProviderError("bad_code")
        return {"url": self.URL, "headers": {"authkey": self.authkey, "Content-Type": "application/json",
                                            "Accept": "application/json"},
                "params": {"template_id": self.template_id, "mobile": _intl(phone), "otp": otp,
                           "otp_expiry": int(OTP_TTL.total_seconds() // 60), "realTimeResponse": 1},
                "json": {}}

    def send(self, phone: str, message: str) -> None:
        m = re.search(r"\b(\d{4,9})\b", message or "")
        if not m:
            raise ProviderError("no_code")
        self.send_code(phone, m.group(1), message)

    def send_code(self, phone: str, otp: str, message: str = "", lang: str = "en") -> None:
        if not self.configured:
            raise ProviderError("not_configured")
        req = self.build_request(phone, otp)
        try:
            r = requests.post(req["url"], params=req["params"], headers=req["headers"], json=req["json"],
                              timeout=self.TIMEOUT)
        except requests.Timeout:
            raise ProviderError("timeout", True) from None
        except requests.RequestException:
            raise ProviderError("network", True) from None
        try:
            body = r.json() or {}
        except ValueError:
            body = {}
        if r.status_code in (401, 403) or str(body.get("code")) == "201":
            reason, retry = "auth", False
        elif r.status_code >= 500:
            reason, retry = "server", True
        elif r.status_code >= 400 or body.get("type") != "success":
            reason, retry = "rejected", False
        else:
            return
        log.error("MSG91 send to %s failed: %s (http %s)", mask(phone), reason, r.status_code)
        raise ProviderError(reason, retry)


_providers: dict | None = None


def set_provider(p: OtpProvider | None) -> None:
    """Tests and developers: one provider used for every channel (None resets to the environment's choice)."""
    global _providers
    _providers = {"any": p} if p is not None else None


def get_providers() -> dict:
    """channel -> provider from OBS_OTP_PROVIDER (console | sms | whatsapp | msg91 | whatsapp+msg91)."""
    global _providers
    if _providers is None:
        mode = os.environ.get("OBS_OTP_PROVIDER", "console").strip().lower()
        out: dict = {}
        if "whatsapp" in mode:
            out["whatsapp"] = MetaWhatsAppProvider()
        if "msg91" in mode:
            out["sms"] = Msg91Provider()
        if mode == "sms":
            out["sms"] = SmsGatewayProvider()
        if not out:
            out["any"] = ConsoleProvider()
        _providers = out
    return _providers


def get_provider() -> OtpProvider:
    """Back-compat: the single/default provider (SMS if any, else WhatsApp)."""
    ps = get_providers()
    return ps.get("any") or ps.get("sms") or ps["whatsapp"]


def available_channels() -> list:
    """Channels the page may offer."""
    ps = get_providers()
    if "any" in ps:
        # The console provider only prints the code in the server log: never offer it to the public in production.
        return [] if config.ENVIRONMENT == "production" and isinstance(ps["any"], ConsoleProvider) else ["sms"]
    return [c for c in CHANNELS if c in ps]


def delivery_order(wa_registered: bool, channel: str | None) -> list:
    """Providers to try, in order. Default: WhatsApp when the number is the registered WhatsApp number and WhatsApp
    is configured, else SMS. An explicit choice is honoured. WhatsApp failing falls back to SMS only when both are
    configured (whatsapp+msg91). When only one channel exists, it is used for every number."""
    ps = get_providers()
    if "any" in ps:
        return [ps["any"]]
    wa, sms = ps.get("whatsapp"), ps.get("sms")
    pref = channel if channel in CHANNELS else ("whatsapp" if wa_registered else "sms")
    if pref == "whatsapp" and wa:
        return [wa] + ([sms] if sms else [])
    if sms:
        return [sms]
    return [wa] if wa else []


def deliver(phone: str, otp: str, message: str, wa_registered: bool = False, channel: str | None = None,
            lang: str = "en") -> str | None:
    """Send through the first provider that works. Returns the channel name used, or None. Logs only masked
    numbers and reasons."""
    for prov in delivery_order(wa_registered, channel):
        try:
            prov.send_code(phone, otp, message, lang)
            return prov.channel if prov.name != "console" else "console"
        except ProviderError as exc:
            log.warning("OTP via %s to %s failed (%s)", prov.name, mask(phone), exc.reason)
        except NotImplementedError as exc:
            log.error("OTP provider %s not usable: %s", prov.name, exc)
        except Exception:
            log.error("OTP provider %s crashed for %s", prov.name, mask(phone))
    return None


# ------------------------------------------------------------------ helpers

def norm_phone(phone: str | None) -> str | None:
    """Last 10 digits of an Indian mobile number, or None when it does not look like one."""
    d = re.sub(r"\D", "", phone or "")
    if len(d) > 10 and d[:2] == "91":
        d = d[2:]
    d = d.lstrip("0") if len(d) == 11 else d
    return d if len(d) == 10 else None


def _hmac(*parts: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), "|".join(parts).encode(), hashlib.sha256).hexdigest()


def phone_hash(code: str, phone: str) -> str:
    return _hmac("p", code, phone)


def _now() -> datetime:
    return datetime.utcnow()


def household_phone(db: Session, code: str) -> str | None:
    """The phone number held for this household in household_pii, normalised. None if no table or no row."""
    from . import models  # noqa: F401
    pii = _pii_model()
    if pii is None:
        return None
    row = db.get(pii, code)
    return norm_phone(getattr(row, "phone", None)) if row else None


def household_whatsapp(db: Session, code: str) -> str | None:
    from .ext_contacts import household_whatsapp as _hw
    return _hw(db, code)


def _pii_model():
    for m in Base.registry.mappers:
        if getattr(m.class_, "__tablename__", None) == "household_pii":
            return m.class_
    return None


# ------------------------------------------------------------------ OTP

def request_otp(db: Session, code: str, phone: str, channel: str | None = None, lang: str = "en") -> None:
    """Create and send an OTP when the number is the household's phone or registered WhatsApp number. Never
    reveals whether it did (nor on which channel)."""
    ph = norm_phone(phone)
    try:
        if not ph:
            return
        wa = household_whatsapp(db, code)
        if household_phone(db, code) != ph and wa != ph:
            return
        key = _hmac("k", code, ph)
        db.query(HouseholdOtp).filter(HouseholdOtp.key_hash == key, HouseholdOtp.used == 0).update({"used": 1})
        otp = f"{secrets.randbelow(10 ** 6):06d}"
        db.add(HouseholdOtp(key_hash=key, otp_hash=_hmac("o", code, ph, otp), expires_at=_now() + OTP_TTL))
        db.commit()
        deliver(ph, otp, f"{_brand()}: your code is {otp}. Valid for 5 minutes. "
                         f"Do not share it.", wa_registered=(wa == ph), channel=channel, lang=lang)
    except Exception:  # never let a delivery problem change the neutral answer
        log.exception("OTP request failed")
        db.rollback()


def verify_otp(db: Session, code: str, phone: str, otp: str) -> bool:
    ph = norm_phone(phone)
    otp = re.sub(r"\D", "", otp or "")
    if not ph or len(otp) != 6:
        return False
    key = _hmac("k", code, ph)
    row = (db.query(HouseholdOtp).filter(HouseholdOtp.key_hash == key, HouseholdOtp.used == 0)
           .order_by(HouseholdOtp.id.desc()).first())
    if not row or row.expires_at < _now() or row.attempts >= OTP_MAX_ATTEMPTS:
        return False
    row.attempts += 1
    ok = hmac.compare_digest(row.otp_hash, _hmac("o", code, ph, otp))
    if ok:
        row.used = 1
    db.commit()
    return ok


def recent_requests(db: Session, code: str, phone: str, minutes: int = 60) -> int:
    ph = norm_phone(phone) or ""
    key = _hmac("k", code, ph)
    return db.query(HouseholdOtp).filter(HouseholdOtp.key_hash == key,
                                         HouseholdOtp.created_at >= _now() - timedelta(minutes=minutes)).count()


def purge_expired(db: Session) -> int:
    n = db.query(HouseholdOtp).filter(HouseholdOtp.expires_at < _now() - timedelta(days=1)).delete()
    db.commit()
    return n


# ------------------------------------------------------------------ household token

def make_household_token(code: str, phone: str) -> dict:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=TOKEN_MINUTES)
    payload = {"sub": f"household:{code}", "scope": f"household:{code}", "typ": "hh",
               "ph": phone_hash(code, norm_phone(phone) or ""), "iat": now, "exp": exp}
    return {"token": jwt.encode(payload, config.SECRET_KEY, algorithm="HS256"), "expires_in": TOKEN_MINUTES * 60}


def read_household_token(token: str, code: str) -> dict | None:
    """The claims when the token is valid and scoped to exactly this household; else None."""
    try:
        claims = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if claims.get("typ") != "hh" or claims.get("scope") != f"household:{code}":
        return None
    return claims
