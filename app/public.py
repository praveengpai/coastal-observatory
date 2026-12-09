"""Public pages and endpoints behind the household QR sticker (brief sections 4 and 6.2).

Everything under /api/public/h/{code} without a household token returns the same kind of content for every
home in a ward: ward-level water results (suppressed below 5 samples), approved alerts, season tips, events and
contacts. Nothing is household-specific until a phone OTP has been verified. The code is never written to the
audit log or to scan counts.

Tables from the core agent are looked up by table name on the shared Base, so this module imports even while
`app/models.py` is still being extended.
"""
import html
import logging
import re
import time
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, ids, otp
from .db import Base, get_db
from .security import require

def _scrub(request: Request):
    """Runs first on every route: keep the household code out of the audit log, which reads request.url.path
    after the response. The code is replaced by * in the path the rest of the stack sees."""
    code = request.path_params.get("code")
    if code:
        request.scope["path"] = request.scope["path"].replace(code, "*")


log = logging.getLogger("obs.public")
router = APIRouter(dependencies=[Depends(_scrub)])
WEB = Path(__file__).resolve().parent.parent / "web"
SUPPRESS_BELOW = 5            # fewer tested samples than this in the period: show no numbers
PERIOD_DAYS = 30

# 108 and 112 are long-established national numbers: shown as verified. 1056 (Kerala DISHA) is kept but marked
# "to be confirmed" on the page until an admin confirms it (setting `emergency.1056_confirmed`, see
# POST /api/admin/emergency/1056).
EMERGENCY_NUMBERS = [
    {"label_en": "Ambulance", "label_ml": "ആംബുലൻസ്", "number": "108", "verified": True},
    {"label_en": "Emergency (police, fire, ambulance)", "label_ml": "അടിയന്തര സഹായം", "number": "112", "verified": True},
    {"label_en": "Health helpline (Kerala DISHA)", "label_ml": "ആരോഗ്യ ഹെൽപ്പ്‌ലൈൻ (ദിശ)", "number": "1056",
     "verified": False},
]
DISHA_SETTING = "emergency.1056_confirmed"


def emergency_numbers(db) -> list:
    from .reports import get_setting
    confirmed = get_setting(db, DISHA_SETTING) == "1"
    return [{**e, "verified": e["verified"] or (e["number"] == "1056" and confirmed)} for e in EMERGENCY_NUMBERS]


GENERIC_ALERT_BODY = {
    "en": "Health officers have been told. Drink boiled or chlorinated water. If anyone at home has loose stools, "
          "vomiting, fever or yellow eyes, go to the nearest health centre.",
    "ml": "ആരോഗ്യ ഉദ്യോഗസ്ഥരെ അറിയിച്ചിട്ടുണ്ട്. തിളപ്പിച്ചാറ്റിയതോ ക്ലോറിനേറ്റ് ചെയ്തതോ ആയ വെള്ളം കുടിക്കുക. "
          "വീട്ടിൽ ആർക്കെങ്കിലും വയറിളക്കം, ഛർദ്ദി, പനി, കണ്ണിന് മഞ്ഞനിറം എന്നിവ ഉണ്ടെങ്കിൽ അടുത്തുള്ള ആരോഗ്യ "
          "കേന്ദ്രത്തിൽ പോകുക.",
}
_CODE_IN_TEXT = re.compile(rf"{ids.PREFIX}[\d\-\s]{{13,20}}|\b[A-Z]{{2,5}}-\d{{3,4}}\b")


# ------------------------------------------------------------------ models by table name

def model(table: str):
    from . import models  # noqa: F401  (registers the core tables)
    for m in Base.registry.mappers:
        if getattr(m.class_, "__tablename__", None) == table:
            return m.class_
    return None


def _col(cls, name):
    return getattr(cls, name, None) if cls is not None else None


# ------------------------------------------------------------------ rate limiting (in memory, per process)

class Bucket:
    """Token bucket: `burst` requests at once, then one every `every` seconds."""

    def __init__(self):
        self.state: dict = {}

    def take(self, key, burst: int, every: float) -> bool:
        now = time.monotonic()
        tokens, last = self.state.get(key, (float(burst), now))
        tokens = min(float(burst), tokens + (now - last) / every)
        ok = tokens >= 1
        self.state[key] = (tokens - 1 if ok else tokens, now)
        if len(self.state) > 20000:                       # keep memory bounded
            cutoff = now - 3600
            self.state = {k: v for k, v in self.state.items() if v[1] > cutoff}
        return ok


_buckets = Bucket()
LIMITS = {   # name: (per-IP burst, per-IP seconds per token, per-code burst, per-code seconds per token)
    "read": (60, 2.0, 40, 3.0),
    "otp": (6, 60.0, 5, 120.0),
    "verify": (10, 30.0, 8, 30.0),
    "write": (6, 120.0, 4, 300.0),
}


# The demo/training site is shared: a whole team scans the same sample sticker, so writes per sticker are loosened
# there (per-IP limits stay). Production keeps the strict values above.
DEMO_LIMITS = {"write": (20, 20.0, 200, 5.0), "verify": (20, 10.0, 200, 2.0), "otp": (10, 30.0, 100, 5.0)}


def _limits(kind: str):
    return DEMO_LIMITS.get(kind, LIMITS[kind]) if config.DEMO_MODE else LIMITS[kind]


def reset_limits():
    _buckets.state.clear()


def client_ip(request: Request) -> str:
    if config._env("OBS_TRUST_PROXY", "") == "1":
        # the right-most entry is the one our own proxy added; entries to its left are whatever the client sent
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd.strip():
            return fwd.split(",")[-1].strip()
    return request.client.host if request.client else "?"


def canon(code: str) -> str:
    """Compact KL code, or the legacy sticker (CVB-014) in its own form; '' when it is neither."""
    raw = (code or "").strip().upper()
    if ids.household_kind(raw) == "legacy":
        return raw
    c = ids.normalise(code)
    return c if ids.household_kind(c) == "kl" else ""


def display(c: str) -> str:
    return ids.display_household(c) if ids.household_kind(c) == "kl" else c


def limited(kind: str):
    """Dependency: 429 when this IP, or this household code, is asking too often."""
    def dep(request: Request, code: str):
        ip_b, ip_e, code_b, code_e = _limits(kind)
        c = canon(code) or "?"
        if not (_buckets.take((kind, "ip", client_ip(request)), ip_b, ip_e) and
                _buckets.take((kind, "code", c), code_b, code_e)):
            raise HTTPException(429, "Too many requests. Please wait a few minutes and try again.")
    return dep


def limited_path(kind: str, param: str):
    """Dependency for public routes keyed by another path parameter (e.g. ward_id): the same buckets and limits as
    `limited`, per IP and per value of that parameter."""
    ip_b, ip_e, key_b, key_e = LIMITS[kind]

    def dep(request: Request):
        v = str(request.path_params.get(param, "?"))[:40]
        if not (_buckets.take((kind, "ip", client_ip(request)), ip_b, ip_e) and
                _buckets.take((kind, param, v), key_b, key_e)):
            raise HTTPException(429, "Too many requests. Please wait a few minutes and try again.")
    return dep


def public_code(code: str, request: Request) -> str:
    """Normalise the code and remove it from the logged path. Malformed codes get a 404 with no detail."""
    c = canon(code)
    if not c:
        raise HTTPException(404, "Not found.")
    return c


# ------------------------------------------------------------------ geography

def _ward_for(db: Session, code: str, hh):
    """{ward_id, lsgi_en, lsgi_ml, ward_no, ward_en, ward_ml, site_code} or None. No household details."""
    Ward, Lsgi = model("geo_ward"), model("geo_lsgi")
    ward = None
    if Ward is not None:
        wid = (getattr(hh, "current_ward_id", None) or getattr(hh, "issued_ward_id", None)) if hh else None
        if wid:
            ward = db.get(Ward, wid)
        elif ids.household_kind(code) == "kl" and Lsgi is not None:
            p = ids.parse_household(code)
            lsgi = (db.query(Lsgi).filter(Lsgi.district_code == p["district"], Lsgi.lsgi_no == p["lsgi"]).first())
            if lsgi:
                ward = db.query(Ward).filter(Ward.lsgi_id == lsgi.id, Ward.ward_no == p["ward"]).first()
    site = getattr(hh, "site_code", None) if hh else None
    if ward is None:
        if site:
            from .models import Site
            s = db.get(Site, site)
            return {"ward_id": None, "lsgi_en": s.label if s else None, "lsgi_ml": None, "ward_no": None,
                    "ward_en": None, "ward_ml": None, "site_code": site}
        return None
    lsgi = db.get(Lsgi, ward.lsgi_id) if Lsgi is not None else None
    return {"ward_id": ward.id, "lsgi_en": getattr(lsgi, "name_en", None), "lsgi_ml": getattr(lsgi, "name_ml", None),
            "ward_no": ward.ward_no, "ward_en": getattr(ward, "name_en", None), "ward_ml": getattr(ward, "name_ml", None),
            "site_code": site}


def _scope_sites(ward) -> list[str]:
    return [ward["site_code"]] if ward and ward.get("site_code") else []


# ------------------------------------------------------------------ ward water (same rule as the dashboard)

def ward_water(db: Session, ward, today: date | None = None) -> dict:
    """Aggregate for the ward over the past 30 days. Unsafe = positive or E. coli > 0 (NIO lab first, else Aquadip).
    Fewer than 5 tested samples: status 'collecting', no numbers. Reuses app.queues when Core exposes it."""
    try:
        from . import queues
        fn = getattr(queues, "ward_water_summary", None)
        if fn and ward and ward.get("ward_id"):
            return fn(db, ward["ward_id"], today)
    except ImportError:
        pass
    from .models import LabResult, WaterSample
    today = today or date.today()
    since = today - timedelta(days=PERIOD_DAYS)
    out = {"period": f"{since.isoformat()} to {today.isoformat()}", "tested": None, "unsafe": None,
           "status": "collecting", "updated": None}
    if not ward:
        return out
    q = db.query(WaterSample).filter(WaterSample.collected_on >= since)
    Hh = model("household")
    if ward.get("ward_id") and Hh is not None and hasattr(Hh, "current_ward_id"):
        in_ward = ((Hh.current_ward_id == ward["ward_id"]) |
                   ((Hh.current_ward_id.is_(None)) & (Hh.issued_ward_id == ward["ward_id"])))
        q = q.filter(WaterSample.hh_id.in_(db.query(Hh.hh_id).filter(in_ward)))
    elif ward.get("site_code"):
        q = q.filter(WaterSample.site_code == ward["site_code"])
    else:
        return out
    samples = q.all()
    labs = defaultdict(dict)
    for r in db.query(LabResult).filter(LabResult.sample_id.in_([s.sample_id for s in samples] or [""])):
        labs[r.sample_id][r.method] = r
    tested = unsafe = 0
    latest = None
    for s in samples:
        r = labs[s.sample_id].get("nio_lab") or labs[s.sample_id].get("aquadip")
        if r is None or (r.positive is None and r.ecoli_cfu is None):
            continue
        tested += 1
        unsafe += 1 if (r.positive or (r.ecoli_cfu or 0) > 0) else 0
        if r.tested_on and (latest is None or r.tested_on > latest):
            latest = r.tested_on
    if tested < SUPPRESS_BELOW:
        return out
    share = unsafe / tested
    status = "green" if share < config.POSITIVITY_WATCH else "amber" if share < config.POSITIVITY_HIGH else "red"
    return {"period": out["period"], "tested": tested, "unsafe": unsafe, "status": status,
            "updated": latest.isoformat() if latest else None}


# ------------------------------------------------------------------ alerts, tips, events, contacts

def _plain(text: str) -> str:
    return _CODE_IN_TEXT.sub("", text or "").strip()


def active_triggers(db: Session, today: date | None = None) -> set:
    from .models import Weather
    today = today or date.today()
    trig = set()
    rows = db.query(Weather).filter(Weather.day >= today, Weather.day <= today + timedelta(days=1)).all()
    for w in rows:
        if (w.rain_mm or 0) >= config.RAIN_ALERT_MM or (w.tide_max_m or 0) >= config.TIDE_ALERT_M:
            trig.add("flood")
        if w.temp_max is not None and w.rh_mean is not None:
            from . import analytics
            if analytics.heat_index_c(w.temp_max, w.rh_mean) >= config.HEAT_HIGH:
                trig.add("heat")
    return trig


def alerts_for(db: Session, ward, today: date | None = None) -> list:
    from .models import Advisory, IdspAlert, Weather
    today = today or date.today()
    out = []
    sites = _scope_sites(ward)
    if sites:
        for a in (db.query(Advisory).filter(Advisory.site_code.in_(sites), Advisory.hh_id.is_(None),
                                            Advisory.status.in_(("approved", "sent"))).order_by(Advisory.id.desc()).limit(5)):
            out.append({"level": "warning", "title_en": "Health advisory", "title_ml": "ആരോഗ്യ അറിയിപ്പ്",
                        "body_en": _plain(a.text_en), "body_ml": _plain(a.text_ml), "source": "advisory",
                        "valid_until": None})
        if hasattr(IdspAlert, "public"):
            for a in (db.query(IdspAlert).filter(IdspAlert.site_code.in_(sites), IdspAlert.public.is_(True),
                                                 IdspAlert.status.in_(("open", "acknowledged")))
                      .order_by(IdspAlert.id.desc()).limit(3)):
                lvl = {"immediate": "danger", "high": "warning"}.get(a.severity, "info")
                out.append({"level": lvl, "title_en": _plain(a.title), "title_ml": _plain(a.title),
                            "body_en": GENERIC_ALERT_BODY["en"], "body_ml": GENERIC_ALERT_BODY["ml"],
                            "source": "health_department", "valid_until": None})
    for w in db.query(Weather).filter(Weather.day >= today, Weather.day <= today + timedelta(days=1)).order_by(Weather.day):
        if (w.rain_mm or 0) >= config.RAIN_ALERT_MM:
            out.append({"level": "warning", "title_en": "Heavy rain expected", "title_ml": "ശക്തമായ മഴ പ്രതീക്ഷിക്കുന്നു",
                        "body_en": "Avoid wading through floodwater. Boil drinking water. Keep ORS at home.",
                        "body_ml": "വെള്ളക്കെട്ടിലൂടെ നടക്കുന്നത് ഒഴിവാക്കുക. കുടിവെള്ളം തിളപ്പിക്കുക. ORS വീട്ടിൽ കരുതുക.",
                        "source": "weather", "valid_until": w.day.isoformat()})
            break
    for w in db.query(Weather).filter(Weather.day >= today, Weather.day <= today + timedelta(days=1)).order_by(Weather.day):
        if (w.tide_max_m or 0) >= config.TIDE_ALERT_M:
            out.append({"level": "warning", "title_en": "High tide expected", "title_ml": "ഉയർന്ന വേലിയേറ്റം പ്രതീക്ഷിക്കുന്നു",
                        "body_en": "Wells and tanks near the water can turn salty or dirty. Boil drinking water.",
                        "body_ml": "കായലിനും കടലിനും അടുത്തുള്ള കിണറും ടാങ്കും ഉപ്പുരസമോ മലിനമോ ആകാം. കുടിവെള്ളം തിളപ്പിക്കുക.",
                        "source": "tide", "valid_until": w.day.isoformat()})
            break
    return out


def tips_for(db: Session, triggers: set, today: date | None = None, limit: int = 5) -> list:
    Tip = model("health_tip")
    if Tip is None:
        return []
    month = (today or date.today()).month
    rows = db.query(Tip).filter(Tip.active.is_(True)).order_by(Tip.id).all()
    chosen = []
    for t in rows:
        months = {int(x) for x in (t.months or "").split() if x.isdigit()}
        trig = (t.trigger or "").strip() or None
        if trig:
            if trig in triggers:
                chosen.append((0, t))
        elif not months or month in months:
            chosen.append((1, t))
    chosen.sort(key=lambda x: (x[0], x[1].id))
    return [{"id": t.id, "title_en": t.title_en, "title_ml": t.title_ml, "body_en": t.body_en, "body_ml": t.body_ml,
             "ml_machine_assisted": True} for _, t in chosen[:limit]]


def events_for(db: Session, ward, today: date | None = None) -> list:
    Ev = model("ward_event")
    if Ev is None or not ward:
        return []
    today = today or date.today()
    cond = []
    if ward.get("ward_id"):
        cond.append(Ev.ward_id == ward["ward_id"])
    if ward.get("site_code"):
        cond.append(Ev.site_code == ward["site_code"])
    if not cond:
        return []
    from sqlalchemy import or_
    rows = (db.query(Ev).filter(Ev.event_date >= today, or_(*cond)).order_by(Ev.event_date).limit(5).all())
    return [{"date": e.event_date.isoformat(), "title_en": e.title_en, "title_ml": e.title_ml, "venue": e.venue}
            for e in rows]


def contacts_for(db: Session, ward) -> dict:
    Ct = model("ward_contact")
    c = db.get(Ct, ward["ward_id"]) if Ct is not None and ward and ward.get("ward_id") else None
    if not c:
        return {"phc_name": None, "phc_phone": None}
    out = {"phc_name": c.phc_name, "phc_phone": c.phc_phone}
    if getattr(c, "asha_public_ok", False) and c.asha_phone:
        out.update({"asha_name": c.asha_name, "asha_phone": c.asha_phone})
    return out


def count_scan(db: Session, ward_id: int | None):
    """One anonymous count per ward per day. No IP, no household code."""
    Sc = model("scan_count")
    if Sc is None or not ward_id:
        return
    day = date.today()
    for _ in range(2):
        try:
            row = db.query(Sc).filter(Sc.ward_id == ward_id, Sc.day == day).first()
            if row:
                row.n = (row.n or 0) + 1
            else:
                db.add(Sc(ward_id=ward_id, day=day, n=1))
            db.commit()
            return
        except IntegrityError:
            db.rollback()


# ------------------------------------------------------------------ routes: page and public data

@router.get("/h/{code}", include_in_schema=False)
def page(code: str):
    return FileResponse(WEB / "h.html", headers={"Cache-Control": "no-store"})


@router.get("/H/{code}", include_in_schema=False)
def page_upper(code: str):
    """Small house stickers encode the URL in capitals (HTTPS://KCOH.IN/H/KL...): QR alphanumeric mode makes the
    code one size smaller, so it still scans when printed at about 20 mm."""
    return RedirectResponse(f"/h/{code.upper()}", status_code=301)


@router.get("/api/public/h/{code}")
def public_home(code: str, request: Request, _l=Depends(limited("read")), db: Session = Depends(get_db)):
    c = public_code(code, request)
    base = {"valid": True, "active": False, "display": display(c), "ward": None,
            "ward_water": {"period": None, "tested": None, "unsafe": None, "status": "collecting", "updated": None},
            "alerts": [], "tips": [], "events": [], "contacts": {"phc_name": None, "phc_phone": None},
            "emergency": emergency_numbers(db)}
    from .models import Household
    hh = db.get(Household, c)
    if ids.household_kind(c) == "legacy" and not hh:
        return {**base, "valid": False}
    ward = _ward_for(db, c, hh)
    count_scan(db, ward["ward_id"] if ward else None)
    triggers = active_triggers(db)
    base.update({
        "active": bool(hh and getattr(hh, "status", "active") in ("active", None)),
        "ward": None if not ward else {"lsgi_name_en": ward["lsgi_en"], "lsgi_name_ml": ward["lsgi_ml"],
                                       "ward_no": ward["ward_no"], "ward_name_en": ward["ward_en"],
                                       "ward_name_ml": ward["ward_ml"]},
        "ward_water": ward_water(db, ward), "alerts": alerts_for(db, ward), "tips": tips_for(db, triggers),
        "events": events_for(db, ward), "contacts": contacts_for(db, ward)})
    return base


class EmergencyConfirm(BaseModel):
    confirmed: bool = True


@router.post("/api/admin/emergency/1056")
def confirm_1056(body: EmergencyConfirm, p=Depends(require("admin")), db: Session = Depends(get_db)):
    """An admin confirms (or withdraws the confirmation of) the Kerala DISHA number 1056 for the public page."""
    from .reports import set_setting
    set_setting(db, DISHA_SETTING, "1" if body.confirmed else "0")
    return {"number": "1056", "verified": body.confirmed}


# ------------------------------------------------------------------ OTP

class OtpRequest(BaseModel):
    phone: str = Field(min_length=5, max_length=20)      # the household's phone or its WhatsApp number
    channel: str | None = Field(default=None, pattern="^(whatsapp|sms)$")
    lang: str = Field(default="en", max_length=5)        # page language, used to pick a WhatsApp template language


class OtpVerify(BaseModel):
    phone: str = Field(min_length=5, max_length=20)
    otp: str = Field(min_length=4, max_length=10)


@router.get("/api/public/otp/channels")
def otp_channels():
    """Which delivery channels are configured (the same for every home, so it reveals nothing about one)."""
    return {"channels": otp.available_channels()}


@router.post("/api/public/h/{code}/otp")
def request_otp(code: str, body: OtpRequest, request: Request, _l=Depends(limited("otp")),
                db: Session = Depends(get_db)):
    c = public_code(code, request)
    if not otp.available_channels():                      # e.g. console provider in production: nothing is sent
        pass
    elif otp.recent_requests(db, c, body.phone) < 5:      # a fifth request in an hour is silently not sent
        otp.request_otp(db, c, body.phone, channel=body.channel, lang=body.lang)
    return {"ok": True, "message_en": otp.NEUTRAL_EN, "message_ml": otp.NEUTRAL_ML}


@router.post("/api/public/h/{code}/otp/verify")
def verify_otp(code: str, body: OtpVerify, request: Request, _l=Depends(limited("verify")),
               db: Session = Depends(get_db)):
    c = public_code(code, request)
    if not otp.verify_otp(db, c, body.phone, body.otp):
        raise HTTPException(400, "That code is not correct or has expired. Ask for a new code.")
    return otp.make_household_token(c, body.phone)


def household_claims(code: str, request: Request) -> dict:
    c = public_code(code, request)
    auth = request.headers.get("authorization", "")
    claims = otp.read_household_token(auth[7:], c) if auth.lower().startswith("bearer ") else None
    if not claims:
        raise HTTPException(401, "Please confirm your phone number again.")
    return {**claims, "code": c}


# ------------------------------------------------------------------ household view (OTP token)

def _fmt_date(d):
    return d.isoformat() if d else None


def household_water(db: Session, c: str) -> list:
    from .models import LabResult, WaterSample
    cond = WaterSample.hh_id == c
    Link, Hs = model("sample_link"), model("household_source")
    if Link is not None:      # bottles linked to this home, incl. a shared sump or tap it draws from
        linked = [x for (x,) in db.query(Link.sample_id).filter(Link.hh_id == c)]
        if linked:
            cond = cond | WaterSample.sample_id.in_(linked)
    if Hs is not None:
        srcs = [x for (x,) in db.query(Hs.source_id).filter(Hs.hh_id == c)]
        if srcs:
            cond = cond | WaterSample.source_id.in_(srcs)
    rows = (db.query(WaterSample).filter(cond).order_by(WaterSample.collected_on.desc()).limit(20).all())
    labs = defaultdict(dict)
    for r in db.query(LabResult).filter(LabResult.sample_id.in_([s.sample_id for s in rows] or [""])):
        labs[r.sample_id][r.method] = r
    out = []
    for s in rows:
        r = labs[s.sample_id].get("nio_lab") or labs[s.sample_id].get("aquadip")
        verdict = None
        if r is not None and (r.positive is not None or r.ecoli_cfu is not None):
            verdict = "unsafe" if (r.positive or (r.ecoli_cfu or 0) > 0) else "safe"
        code = getattr(s, "bottle_code", None) or s.sample_id
        out.append({"sample": ids.display_bottle(code) if ids.bottle_kind(code) == "w" else s.sample_id,
                    "collected_on": _fmt_date(s.collected_on), "verdict": verdict,
                    "ecoli_cfu": getattr(r, "ecoli_cfu", None), "coliform_cfu": getattr(r, "coliform_cfu", None),
                    "tested_on": _fmt_date(getattr(r, "tested_on", None))})
    return out


def household_sources(db: Session, c: str) -> list:
    Hs, Ws = model("household_source"), model("water_source")
    if Hs is None or Ws is None:
        return []
    out = []
    for link in db.query(Hs).filter(Hs.hh_id == c).all():
        s = db.get(Ws, link.source_id)
        if s:
            out.append({"source_id": s.source_id, "kind": s.kind, "shared": bool(s.shared), "label": s.label,
                        "use": getattr(link, "use", None)})
    return out


def household_advisories(db: Session, c: str) -> list:
    from .models import Advisory
    rows = (db.query(Advisory).filter(Advisory.hh_id == c, Advisory.status.in_(("approved", "sent")))
            .order_by(Advisory.id.desc()).limit(20).all())
    return [{"text_en": a.text_en, "text_ml": a.text_ml, "kind": a.kind,
             "on": a.created_at.date().isoformat() if a.created_at else None} for a in rows]


def reminders(db: Session, c: str, water: list) -> list:
    out = []
    latest = next((w for w in water if w["verdict"]), None)
    if latest and latest["verdict"] == "unsafe":
        out.append({"key": "boil", "en": "Your latest water result shows contamination. Boil drinking water for at "
                                         "least one minute, clean the tank or well, and ask for a re-test.",
                    "ml": "നിങ്ങളുടെ ഏറ്റവും പുതിയ വെള്ള പരിശോധനയിൽ മലിനീകരണം കണ്ടെത്തി. കുടിവെള്ളം കുറഞ്ഞത് ഒരു "
                          "മിനിറ്റ് തിളപ്പിക്കുക, ടാങ്കോ കിണറോ വൃത്തിയാക്കുക, വീണ്ടും പരിശോധന ആവശ്യപ്പെടുക."})
    if not water:
        out.append({"key": "no_test", "en": "No water test is on record for this home yet. You can request one from "
                                              "the home page.",
                    "ml": "ഈ വീട്ടിൽ ഇതുവരെ വെള്ള പരിശോധന രേഖപ്പെടുത്തിയിട്ടില്ല. ആവശ്യപ്പെടാൻ ഹോം പേജിലെ ബട്ടൺ ഉപയോഗിക്കുക."})
    elif (water[0]["collected_on"] or "9999") < (date.today() - timedelta(days=180)).isoformat():
        out.append({"key": "retest", "en": "Your last water test is more than 6 months old. Please ask for a new one.",
                    "ml": "അവസാന വെള്ള പരിശോധന 6 മാസത്തിലധികം പഴയതാണ്. പുതിയ പരിശോധന ആവശ്യപ്പെടുക."})
    return out


@router.get("/api/public/h/{code}/me")
def household_me(code: str, request: Request, claims=Depends(household_claims), _l=Depends(limited("read")),
                 db: Session = Depends(get_db)):
    c = claims["code"]
    water = household_water(db, c)
    return {"display": display(c), "water": water, "sources": household_sources(db, c),
            "advisories": household_advisories(db, c), "reminders": reminders(db, c, water),
            "report_available": bool(water),
            "report_url": f"/api/public/h/{c}/report" if water else None}


@router.get("/api/public/h/{code}/report", response_class=HTMLResponse)
def household_report(code: str, request: Request, claims=Depends(household_claims), _l=Depends(limited("read")),
                     db: Session = Depends(get_db)):
    """A printable water report (plain HTML, no scripts). Needs the household token, so the page fetches it."""
    c = claims["code"]
    rows = household_water(db, c)
    if not rows:
        raise HTTPException(404, "No water results yet.")
    trs = "".join(
        f"<tr><td>{html.escape(r['sample'])}</td><td>{html.escape(r['collected_on'] or '')}</td>"
        f"<td>{html.escape({'safe': 'No contamination found', 'unsafe': 'Contamination found', None: 'Result awaited'}[r['verdict']])}</td>"
        f"<td>{'' if r['ecoli_cfu'] is None else html.escape(str(r['ecoli_cfu']))}</td></tr>" for r in rows)
    body = (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>Water report {html.escape(display(c))}</title>"
            "<style>body{font:16px system-ui,sans-serif;max-width:720px;margin:24px auto;padding:0 12px}"
            "table{border-collapse:collapse;width:100%}td,th{border:1px solid #999;padding:6px;text-align:left}</style>"
            f"<h1>Home water report</h1><p>Home {html.escape(display(c))}. Kerala Coastal One Health "
            "Observatory (MAGICS and CSIR-NIO).</p>"
            "<table><tr><th>Sample</th><th>Collected</th><th>Result</th><th>E. coli per 100 mL</th></tr>"
            f"{trs}</table><p>Results are for the water sampled on that day. Boil drinking water if contamination "
            "was found. Malayalam summary: ഫലം 'Contamination found' എന്നാണെങ്കിൽ കുടിവെള്ളം തിളപ്പിക്കുക.</p></html>")
    return HTMLResponse(body, headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ illness report and test request

from .symptom_report import SYMPTOMS  # noqa: E402,F401  (the old five codes plus the structured report's)
from .symptom_report import IllnessFields as _IllnessFields  # noqa: E402
COND = {"diarrhoea": "diarrhoea", "vomiting": "diarrhoea", "fever": "fever", "jaundice": "jaundice", "other": "other"}
DAILY_REPORTS = 6                 # illness reports (submissions) per home per day


class IllnessReport(_IllnessFields):
    """Older clients send ill_count, symptoms, days_ill, workdays_lost. The structured report adds persons
    (household members by id, or someone else with age group and sex), onset, fever days, danger signs, care."""
    ill_count: int | None = Field(default=None, ge=1, le=20)
    symptoms: list[str] = Field(min_length=1, max_length=13)
    days_ill: int | None = Field(default=None, ge=0, le=60)
    workdays_lost: int = Field(default=0, ge=0, le=200)
    text: str | None = Field(default=None, max_length=1000)
    lang: str = Field(default="ml", max_length=5)


@router.post("/api/public/h/{code}/report-illness")
def report_illness(code: str, body: IllnessReport, request: Request, claims=Depends(household_claims),
                   _l=Depends(limited("write")), db: Session = Depends(get_db)):
    """An OTP- or passcode-verified report enters as an unverified community signal until an ASHA or JPHN confirms
    it. One IDSP report per ill person and syndrome, so three ill members are three signals (a cluster)."""
    from . import idsp
    from . import ext_queries as xq
    from . import symptom_report as sr
    from .models import Report
    c = claims["code"]
    xq.check_symptoms(body.symptoms, body.danger)
    Hh = model("household")
    hh = db.get(Hh, c)
    if not hh:
        raise HTTPException(404, "Not found.")
    persons = xq.resolve_persons(db, c, body.persons, household=True)
    ward = _ward_for(db, c, hh)
    site = getattr(hh, "site_code", None) or (f"W{ward['ward_id']}" if ward and ward.get("ward_id") else ids.PREFIX)
    today = date.today()
    since = datetime.combine(today, datetime.min.time())
    recent = db.query(xq.HouseholdQuery).filter(xq.HouseholdQuery.hh_id == c, xq.HouseholdQuery.kind == "symptom",
                                                xq.HouseholdQuery.created_at >= since).count()
    if recent >= DAILY_REPORTS:
        raise HTTPException(429, "Reports for this home have already been received today. Please call your ASHA.")
    ill = max(body.ill_count or 0, len(persons), 1)
    detail = xq.illness_detail(body, body.symptoms, persons, ill, today)
    if detail["onset_date"]:
        onset = date.fromisoformat(detail["onset_date"])
        days_ill = body.days_ill if body.days_ill is not None else (today - onset).days
    else:
        days_ill = body.days_ill or 0
        onset = today - timedelta(days=days_ill)
        detail["onset_date"] = onset.isoformat()
    danger = xq.report_danger(detail)
    q = xq.create_query(db, c, kind="symptom", category="health", symptoms=detail["symptoms"], household=True,
                        text=(xq.summary_text(detail) + (f" {body.workdays_lost} workday(s) lost." if body.workdays_lost
                                                          else "") + (" " + body.text.strip() if body.text else "")).strip(),
                        detail=detail, danger=danger, lang=body.lang)
    rids = []
    for person in persons or [None]:               # no persons (older clients): one unnamed report, as before
        age = person["age"] if person else None
        group = person["age_group"] if person else None
        fever_days = body.fever_days if body.fever_days is not None else days_ill
        conds = sr.conditions(body.symptoms, fever_days, body.danger) if (person or body.danger or set(
            body.symptoms) - set(COND)) else list(dict.fromkeys(COND[s] for s in body.symptoms))
        for cond in conds:
            rids.append(f"public-{uuid.uuid4().hex[:24]}")
            db.add(Report(instance_id=rids[-1], form_id="obs_report_health", site_code=site, hh_id=c,
                          person_id=person["member"] if person else None, named=False, reporter_role="public",
                          reported_on=today, onset=onset, age=age, sex=person["sex"] if person else None,
                          condition=cond, days_ill=fever_days if cond.startswith("fever") else days_ill,
                          danger=sr.is_danger(body.danger, body.symptoms, age, group),
                          care=body.care, work_days=body.workdays_lost if not rids[:-1] else 0,
                          data={"source": "public_qr", "ill_count": ill, "symptoms": detail["symptoms"],
                                "danger_signs": detail["danger"], "onset_code": body.onset,
                                "fever_days": body.fever_days, "age_group": group, "other_text": detail["other_text"],
                                "care_where": detail["care_where"], "query_ref": xq.ref(q)}))
    q.report_ids = rids
    db.commit()
    try:
        idsp.capture_signals(db)
    except Exception:
        db.rollback()          # the report itself is saved; the next hourly job will capture the signal
    else:
        try:                   # epidemic engine: the ASHA's verification task now, not at the next job run
            from . import epidemic_response
            epidemic_response.on_new_report(db)
        except Exception:
            log.exception("epidemic verification task not created; the next job run will create it")
            db.rollback()
    out = xq._done(db, q, "symptom", True, danger=danger)
    out.update(message_en="Thank you. A health worker will contact you. If anyone is very ill, go to the nearest "
                          "health centre or call 108.",
               message_ml="നന്ദി. ഒരു ആരോഗ്യ പ്രവർത്തകൻ നിങ്ങളെ ബന്ധപ്പെടും. ആർക്കെങ്കിലും ഗുരുതരമായ അസുഖമുണ്ടെങ്കിൽ "
                          "ഉടൻ അടുത്തുള്ള ആരോഗ്യ കേന്ദ്രത്തിൽ പോകുക അല്ലെങ്കിൽ 108 വിളിക്കുക.")
    return out


@router.post("/api/public/h/{code}/request-test")
def request_test(code: str, request: Request, _l=Depends(limited("write")), db: Session = Depends(get_db)):
    """Queues a water-test request. The answer is the same whether or not a request already existed."""
    c = public_code(code, request)
    Issue, Hh = model("data_issue"), model("household")
    reply = {"ok": True, "message_en": "Your request has been noted. The field team will contact the household.",
             "message_ml": "നിങ്ങളുടെ അഭ്യർത്ഥന രേഖപ്പെടുത്തി. ഫീൽഡ് ടീം വീട്ടുകാരെ ബന്ധപ്പെടും."}
    if Issue is None or Hh is None or not db.get(Hh, c):
        return reply
    if not db.query(Issue).filter(Issue.kind == "test_requested", Issue.ref == c, Issue.status == "open").first():
        db.add(Issue(kind="test_requested", ref=c, detail={"via": "public_qr"}, status="open",
                     created_at=datetime.utcnow()))
        db.commit()
    return reply
