"""Household questions and community reports, and the staff Queries inbox (query management team).

From the QR page (/h/{code}) anyone can ask a question, report an incident (water contamination, mosquito breeding,
garbage, flooding, dead animals, sewage overflow) or report a symptom. Without a household login the item is
anonymous: it carries only the ward of the scanned sticker and an optional call-back phone, and it is NOT shown on that
household's private page. With a household login (phone + passcode, or phone OTP) it is tied to the home, and staff
replies appear on the household's private page. A symptom report from a logged-in household also goes through the
existing illness-report path (public.report_illness): unverified IDSP signal, then the ASHA's verification task.

Tables
  hh_query        one question / report: kind, category, text, status (new | in_progress | answered | closed),
                  assignee, reply
  hh_query_event  audit trail: every create, assign, reply and status change, with who and when

Staff (GET/POST /api/helpdesk/...; page /queries)
  read:  admin, coordinator, mo, dso, jphn (all wards); asha (her wards); ward member (own ward via site list)
  act:   admin, coordinator, mo, jphn, asha (assign, reply, change status); dso and ward members read only
  names: call-back phone numbers only for roles that see names (PII roles)

Anonymous submissions use the public write limiter (per IP and per sticker) and a daily cap per sticker.
"""
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import config, otp, public
from . import symptom_report as sr
from .db import Base, get_db
from .security import Principal, require

router = APIRouter(tags=["helpdesk"])
WEB = Path(__file__).resolve().parent.parent / "web"

KINDS = ("question", "incident", "symptom")
CATEGORIES = ("water", "health", "services", "schemes", "other")
CATEGORY_LABELS = {
    "water": ("Water report", "വെള്ള പരിശോധനാ റിപ്പോർട്ട്"),
    "health": ("Health / camp", "ആരോഗ്യം / ക്യാമ്പ്"),
    "services": ("ASHA / services", "ആശ / സേവനങ്ങൾ"),
    "schemes": ("Programmes / schemes", "പദ്ധതികൾ"),
    "other": ("Other", "മറ്റുള്ളവ"),
}
INCIDENTS = ("contamination", "mosquito", "garbage", "flooding", "dead_animals", "sewage", "other")
INCIDENT_LABELS = {
    "contamination": ("Water contamination", "വെള്ളം മലിനമായി"),
    "mosquito": ("Mosquito breeding", "കൊതുക് പെരുകൽ"),
    "garbage": ("Garbage dumping", "മാലിന്യം തള്ളൽ"),
    "flooding": ("Flooding / waterlogging", "വെള്ളക്കെട്ട്"),
    "dead_animals": ("Dead animals / fish / birds", "ചത്ത മൃഗങ്ങൾ / മീൻ / പക്ഷികൾ"),
    "sewage": ("Sewage / septic overflow", "സെപ്റ്റിക് / മലിനജലം കവിഞ്ഞൊഴുകൽ"),
    "other": ("Other", "മറ്റുള്ളവ"),
}
SYMPTOMS = sr.SYMPTOMS                 # the old five codes are still among them
REPLY_PREFS = {"page": ("On this page", "ഈ പേജിൽ"), "call": ("Phone call", "ഫോൺ വിളി"),
               "whatsapp": ("WhatsApp", "വാട്സ്ആപ്പ്"), "none": ("No reply needed", "മറുപടി വേണ്ട")}
WHERE_LABELS = {"home": ("At this house", "ഈ വീട്ടിൽ"), "nearby": ("Near this house", "ഈ വീടിനടുത്ത്"),
                "ward": ("Elsewhere in the ward", "വാർഡിൽ മറ്റൊരിടത്ത്")}
# Expected first response, in hours, shown to the family after they send something. The symptom times follow the
# IDSP verification thresholds (verify_hours / urgent_verify_hours); questions and incidents have no official
# service level yet: 48 h / 72 h are the help desk's working targets (to be confirmed by MAGICS; docs/DEMO.md).
RESPONSE_HOURS = {"question": 48, "incident": 72}
STATUSES = ("new", "in_progress", "answered", "closed")
VIEW_ROLES = ("admin", "coordinator", "mo", "dso", "jphn", "asha", "ward")
ACT_ROLES = ("admin", "coordinator", "mo", "jphn", "asha")
ALL_WARD_ROLES = ("admin", "coordinator", "mo", "dso", "jphn")
ANON_DAILY_CAP = 10              # anonymous items per sticker per day


class HouseholdQuery(Base):
    __tablename__ = "hh_query"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)        # only for logged-in households
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)
    category: Mapped[str] = mapped_column(String(10), index=True)
    incident_type: Mapped[str | None] = mapped_column(String(16))
    symptoms: Mapped[list | None] = mapped_column(JSON)
    text: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(15))                    # optional call-back (PII)
    lang: Mapped[str] = mapped_column(String(3), default="ml")
    via: Mapped[str] = mapped_column(String(10), default="public")           # public | household | staff
    status: Mapped[str] = mapped_column(String(12), default="new", index=True)
    assigned_to: Mapped[str | None] = mapped_column(String(60), index=True)
    reply: Mapped[str | None] = mapped_column(Text)
    replied_by: Mapped[str | None] = mapped_column(String(60))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime)
    report_ids: Mapped[list | None] = mapped_column(JSON)                    # illness reports (epidemic path)
    detail: Mapped[dict | None] = mapped_column(JSON)    # structured: persons, onset, danger signs, care, reply pref ...
    danger: Mapped[bool | None] = mapped_column(Boolean, index=True)         # danger sign: sorts first for staff
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class HouseholdQueryEvent(Base):
    __tablename__ = "hh_query_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query_id: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    by: Mapped[str | None] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(16))                          # created | assigned | replied | status
    detail: Mapped[dict | None] = mapped_column(JSON)


def ref(q: HouseholdQuery) -> str:
    return f"Q-{q.id:05d}"


def _event(db: Session, q: HouseholdQuery, by: str | None, action: str, **detail):
    db.add(HouseholdQueryEvent(query_id=q.id, by=by, action=action, detail=detail or None, at=datetime.utcnow()))


# ------------------------------------------------------------------ creating (shared by the API, the seed, public.py)

def _ward_of(db: Session, code: str) -> tuple[int | None, str | None]:
    from .models import Household
    hh = db.get(Household, code)
    w = public._ward_for(db, code, hh)
    if not w:
        return None, None
    site = w.get("site_code")
    if not site and w.get("ward_id"):
        from .models import GeoWard
        gw = db.get(GeoWard, w["ward_id"])
        site = gw.site_code if gw else None
    return w.get("ward_id"), site


def create_query(db: Session, code: str, *, kind: str, category: str = "other", text: str | None = None,
                 phone: str | None = None, lang: str = "ml", household: bool = False, incident_type: str | None = None,
                 symptoms: list | None = None, report_ids: list | None = None, by: str | None = None,
                 created_at: datetime | None = None, detail: dict | None = None,
                 danger: bool = False) -> HouseholdQuery:
    """One item. household=True ties it to the home (shown on its private page). No commit."""
    from .ext_contacts import norm_mobile
    if kind not in KINDS:
        raise ValueError("kind")
    if category not in CATEGORIES:
        raise ValueError("category")
    if incident_type is not None and incident_type not in INCIDENTS:
        raise ValueError("incident_type")
    ward_id, site = _ward_of(db, code)
    q = HouseholdQuery(hh_id=code if household else None, ward_id=ward_id, site_code=site, kind=kind,
                       category=category, incident_type=incident_type, symptoms=symptoms or None,
                       text=(text or "").strip()[:1000] or None, phone=norm_mobile(phone) if phone else None,
                       lang="en" if lang == "en" else "ml", via="household" if household else "public",
                       status="new", report_ids=report_ids or None, created_at=created_at or datetime.utcnow(),
                       updated_at=created_at or datetime.utcnow(), detail=detail or None, danger=bool(danger))
    db.add(q)
    db.flush()
    _event(db, q, by or ("household" if household else "public"), "created", kind=kind, category=category)
    return q


def set_status(db: Session, q: HouseholdQuery, status: str, by: str, note: str | None = None):
    if status not in STATUSES:
        raise ValueError("status")
    old = q.status
    q.status, q.updated_at = status, datetime.utcnow()
    _event(db, q, by, "status", old=old, new=status, note=(note or None))


def assign(db: Session, q: HouseholdQuery, username: str | None, by: str):
    old = q.assigned_to
    q.assigned_to, q.updated_at = username or None, datetime.utcnow()
    if q.status == "new" and username:
        q.status = "in_progress"
    _event(db, q, by, "assigned", old=old, new=username)


def reply(db: Session, q: HouseholdQuery, text: str, by: str, status: str = "answered"):
    q.reply, q.replied_by, q.replied_at = text.strip()[:2000], by, datetime.utcnow()
    _event(db, q, by, "replied", length=len(q.reply))
    if status and status != q.status:
        set_status(db, q, status, by)


# ------------------------------------------------------------------ public routes

def _optional_household(request: Request, code: str) -> bool:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return False
    if not otp.read_household_token(auth[7:], code):
        raise HTTPException(401, "Please confirm your phone number again.")
    return True


_anon_daily: dict = {}           # (sticker, day) -> anonymous items; in memory, like the public rate limiter


def _anon_cap(db: Session, code: str):
    """Per-sticker daily cap for anonymous items (the code itself is not stored with them), and a per-ward ceiling."""
    cap = ANON_DAILY_CAP * 50 if config.DEMO_MODE else ANON_DAILY_CAP   # demo: one sample sticker for a whole team
    key = (code, date.today())
    if _anon_daily.get(key, 0) >= cap:
        raise HTTPException(429, "Many reports have already been sent from this sticker today. Please call your ASHA.")
    ward_id, _ = _ward_of(db, code)
    since = datetime.utcnow() - timedelta(days=1)
    n = db.query(HouseholdQuery).filter(HouseholdQuery.via == "public", HouseholdQuery.ward_id == ward_id,
                                        HouseholdQuery.created_at >= since).count()
    if n >= cap * 10:
        raise HTTPException(429, "Many reports have already been received from this area today. Please call your ASHA.")
    if len(_anon_daily) > 20000:
        _anon_daily.clear()
    _anon_daily[key] = _anon_daily.get(key, 0) + 1


def reset_caps():
    _anon_daily.clear()


def _thanks(kind: str) -> dict:
    if kind == "question":
        return {"en": "Thank you. Your question has been sent to the help desk.",
                "ml": "നന്ദി. നിങ്ങളുടെ ചോദ്യം ഹെൽപ്പ് ഡെസ്കിലേക്ക് അയച്ചു."}
    return {"en": "Thank you. Your report has been sent to the health team. If anyone is very ill, go to the nearest "
                  "health centre or call 108.",
            "ml": "നന്ദി. നിങ്ങളുടെ റിപ്പോർട്ട് ആരോഗ്യ ടീമിന് അയച്ചു. ആർക്കെങ്കിലും ഗുരുതരമായ അസുഖമുണ്ടെങ്കിൽ ഉടൻ "
                  "അടുത്തുള്ള ആരോഗ്യ കേന്ദ്രത്തിൽ പോകുക അല്ലെങ്കിൽ 108 വിളിക്കുക."}


def _within(hours: int) -> tuple[str, str]:
    days = max(1, round(hours / 24))
    return (f"within {days} day{'s' if days > 1 else ''}", f"{days} ദിവസത്തിനുള്ളിൽ")


def response_hours(db: Session, kind: str, danger: bool = False) -> int:
    if kind == "symptom":
        from . import idsp
        th = idsp.thresholds(db)
        return int(th["urgent_verify_hours"] if danger else th["verify_hours"])
    return RESPONSE_HOURS.get(kind, 72)


DANGER_NOW = {"en": "Danger signs: do not wait for our call. Call 108 or take the person to a hospital now.",
              "ml": "അപകട ലക്ഷണങ്ങളുണ്ട്: ഞങ്ങളുടെ വിളിക്കായി കാത്തിരിക്കരുത്. ഇപ്പോൾ തന്നെ 108 വിളിക്കുക, "
                    "അല്ലെങ്കിൽ ആശുപത്രിയിൽ കൊണ്ടുപോകുക."}


def next_steps(db: Session, kind: str, *, household: bool, danger: bool = False, reply_pref: str | None = None) -> dict:
    """What happens next and by when, in plain words, for the confirmation screen."""
    w_en, w_ml = _within(response_hours(db, kind, danger))
    if kind == "symptom":
        if household:
            en = (f"Your ASHA will call or visit to check on the people who are ill, usually {w_en}. "
                  "You can see this report and its status under 'My reports and questions'.")
            ml = (f"അസുഖമുള്ളവരുടെ വിവരം അറിയാൻ ആശാ പ്രവർത്തക സാധാരണ {w_ml} വിളിക്കുകയോ വീട്ടിൽ വരികയോ ചെയ്യും. "
                  "'എന്റെ റിപ്പോർട്ടുകളും ചോദ്യങ്ങളും' എന്ന ഭാഗത്ത് ഈ റിപ്പോർട്ടും അതിന്റെ നിലയും കാണാം.")
        else:
            en = (f"The ward health team will look at this report {w_en}. You did not log in, so they can contact you "
                  "only if you gave a phone number.")
            ml = (f"വാർഡിലെ ആരോഗ്യ ടീം {w_ml} ഈ റിപ്പോർട്ട് പരിശോധിക്കും. നിങ്ങൾ ലോഗിൻ ചെയ്തിട്ടില്ല; ഫോൺ നമ്പർ "
                  "നൽകിയിട്ടുണ്ടെങ്കിൽ മാത്രമേ അവർക്ക് നിങ്ങളെ ബന്ധപ്പെടാനാകൂ.")
    elif kind == "incident":
        en = (f"The health team will look into it {w_en}. The JPHN or ASHA may visit the place. "
              + ("You can follow it under 'My reports and questions'." if household else
                 "Keep this reference number if you call about it."))
        ml = (f"ആരോഗ്യ ടീം {w_ml} ഇത് പരിശോധിക്കും. JPHN അല്ലെങ്കിൽ ആശാ പ്രവർത്തക സ്ഥലം സന്ദർശിച്ചേക്കാം. "
              + ("'എന്റെ റിപ്പോർട്ടുകളും ചോദ്യങ്ങളും' എന്ന ഭാഗത്ത് ഇതിന്റെ നില കാണാം." if household else
                 "ഇതിനെക്കുറിച്ച് വിളിക്കുമ്പോൾ ഈ റഫറൻസ് നമ്പർ പറയുക."))
    else:
        how = {"page": ("The reply will appear on your home page under 'My reports and questions'.",
                        "മറുപടി നിങ്ങളുടെ വീടിന്റെ പേജിൽ 'എന്റെ റിപ്പോർട്ടുകളും ചോദ്യങ്ങളും' എന്ന ഭാഗത്ത് കാണാം."),
               "call": ("The help desk will phone you on the number you gave.",
                        "നിങ്ങൾ നൽകിയ നമ്പറിൽ ഹെൽപ്പ് ഡെസ്ക് വിളിക്കും."),
               "whatsapp": ("The help desk will reply on WhatsApp to the number you gave.",
                            "നിങ്ങൾ നൽകിയ നമ്പറിൽ ഹെൽപ്പ് ഡെസ്ക് വാട്സ്ആപ്പിൽ മറുപടി അയയ്ക്കും."),
               "none": ("You said no reply is needed. The team will still read it.",
                        "മറുപടി വേണ്ടെന്ന് നിങ്ങൾ പറഞ്ഞു. ടീം ഇത് വായിക്കും.")}.get(
            reply_pref or ("page" if household else "none"))
        en, ml = f"Expect a reply {w_en}. " + how[0], f"{w_ml} മറുപടി പ്രതീക്ഷിക്കാം. " + how[1]
    out = {"next_en": en, "next_ml": ml, "eta_en": w_en, "eta_ml": w_ml}
    if danger:
        out.update(urgent_en=DANGER_NOW["en"], urgent_ml=DANGER_NOW["ml"])
    return out


def _done(db, q: HouseholdQuery, kind: str, mine: bool, danger: bool = False, reply_pref: str | None = None) -> dict:
    return {"ok": True, "ref": ref(q), "kind": kind, "tied_to_home": mine, "danger": bool(danger),
            **{f"message_{k}": v for k, v in _thanks(kind).items()},
            **next_steps(db, kind, household=mine, danger=danger, reply_pref=reply_pref)}


PersonIn, IllnessFields = sr.PersonIn, sr.IllnessFields


def check_symptoms(symptoms: list, danger: list):
    if [s for s in symptoms if s not in sr.SYMPTOMS]:
        raise HTTPException(422, "Unknown symptom.")
    if [d for d in danger if d not in sr.DANGER]:
        raise HTTPException(422, "Unknown danger sign.")


def resolve_persons(db: Session, code: str, persons: list | None, household: bool) -> list[dict]:
    """[{member, age, sex, age_group}] for the people named in a report. A logged-in home may name only its own
    members; an anonymous report may not name members at all. Someone else needs an age group and a sex."""
    from .models import Person
    out, seen = [], set()
    for p in persons or []:
        if p.member:
            if not household:
                raise HTTPException(422, "Log in to choose people of this home.")
            if p.member in seen:
                continue
            m = db.get(Person, p.member)
            if m is None or m.hh_id != code:
                raise HTTPException(422, "That person is not a member of this home.")
            seen.add(p.member)
            out.append({"member": m.person_id, "age": m.age, "sex": m.sex,
                        "age_group": sr.age_group_of(m.age) or p.age_group})
        else:
            if not p.age_group or not p.sex:
                raise HTTPException(422, "For each person please give the age group and sex.")
            out.append({"member": None, "age": None, "sex": p.sex, "age_group": p.age_group})
    return out


def illness_detail(f: IllnessFields, symptoms: list, persons: list, ill_count: int, today: date) -> dict:
    try:
        sr.check_onset(f.onset_date, today)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    on = sr.onset_date(f.onset, f.onset_date, today)
    return {"persons": persons, "ill_count": ill_count, "symptoms": list(dict.fromkeys(symptoms)),
            "other_text": (f.other_text or "").strip() or None, "onset": f.onset,
            "onset_date": on.isoformat() if on else None, "fever_days": f.fever_days,
            "danger": list(dict.fromkeys(f.danger)), "care": f.care, "care_where": (f.care_where or "").strip() or None}


def report_danger(detail: dict) -> bool:
    if detail.get("danger"):
        return True
    return any(sr.is_danger((), detail.get("symptoms"), p.get("age"), p.get("age_group"))
               for p in detail.get("persons") or [])


def summary_text(detail: dict) -> str:
    """One English line for the text column (older screens and exports read it)."""
    if not detail:
        return ""
    parts = [f"{detail.get('ill_count') or len(detail.get('persons') or []) or 1} ill"]
    if detail.get("onset_date"):
        parts.append(f"since {detail['onset_date']}")
    if detail.get("fever_days"):
        parts.append(f"fever {detail['fever_days']} day(s)")
    if detail.get("danger"):
        parts.append("DANGER SIGNS: " + ", ".join(sr.labels(sr.DANGER_LABELS, detail["danger"])))
    return "; ".join(parts) + "."


class AskBody(BaseModel):
    category: str = Field(pattern="^(water|health|services|schemes|other)$")
    text: str = Field(min_length=3, max_length=1000)
    phone: str | None = Field(default=None, max_length=20)
    lang: str = Field(default="ml", max_length=5)
    reply_pref: str | None = Field(default=None, pattern="^(page|call|whatsapp|none)$")
    consent: bool | None = None          # "the team may contact me on this number about this"


class IncidentBody(BaseModel):
    incident_type: str = Field(pattern="^(contamination|mosquito|garbage|flooding|dead_animals|sewage|other)$")
    text: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=20)
    lang: str = Field(default="ml", max_length=5)
    where: str | None = Field(default=None, pattern="^(home|nearby|ward)$")
    place: str | None = Field(default=None, max_length=200)
    seen_on: date | None = None
    consent: bool | None = None


class SymptomBody(IllnessFields):
    symptoms: list[str] = Field(min_length=1, max_length=13)
    ill_count: int = Field(default=1, ge=1, le=20)
    days_ill: int = Field(default=0, ge=0, le=60)
    text: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=20)
    lang: str = Field(default="ml", max_length=5)
    consent: bool | None = None


def _known(db: Session, c: str):
    from .models import Household
    if not db.get(Household, c):
        raise HTTPException(404, "Not found.")


def _phone(phone: str | None, consent: bool | None) -> str | None:
    """A call-back number is kept only with consent (older clients that send no consent field: kept, as before)."""
    phone = (phone or "").strip() or None
    if phone and consent is False:
        raise HTTPException(422, "Please tick the box to agree that the team may call you, or leave the number empty.")
    return phone


@router.post("/api/public/h/{code}/ask", dependencies=[Depends(public._scrub)])
def public_ask(code: str, body: AskBody, request: Request, _l=Depends(public.limited("write")),
               db: Session = Depends(get_db)):
    c = public.public_code(code, request)
    _known(db, c)
    mine = _optional_household(request, c)
    pref = body.reply_pref
    if pref == "page" and not mine:
        pref = "none"                     # an anonymous question never appears on the home page
    phone = _phone(body.phone, body.consent)
    if pref in ("call", "whatsapp") and not phone:
        raise HTTPException(422, "Please give a phone number for the reply, or choose another way.")
    if not mine:
        _anon_cap(db, c)
    detail = {"reply_pref": pref, "consent": body.consent} if (pref or body.consent is not None) else None
    q = create_query(db, c, kind="question", category=body.category, text=body.text, phone=phone,
                     lang=body.lang, household=mine, detail=detail)
    db.commit()
    return _done(db, q, "question", mine, reply_pref=pref)


@router.post("/api/public/h/{code}/incident", dependencies=[Depends(public._scrub)])
def public_incident(code: str, body: IncidentBody, request: Request, _l=Depends(public.limited("write")),
                    db: Session = Depends(get_db)):
    c = public.public_code(code, request)
    _known(db, c)
    mine = _optional_household(request, c)
    if body.seen_on and (body.seen_on > date.today() or body.seen_on < date.today() - timedelta(days=90)):
        raise HTTPException(422, "The date must be within the last 90 days.")
    phone = _phone(body.phone, body.consent)
    if not mine:
        _anon_cap(db, c)
    cat = "water" if body.incident_type in ("contamination", "sewage") else "other"
    detail = {k: v for k, v in {"where": body.where, "place": (body.place or "").strip() or None,
                                "seen_on": body.seen_on.isoformat() if body.seen_on else None}.items() if v}
    q = create_query(db, c, kind="incident", category=cat, incident_type=body.incident_type, text=body.text,
                     phone=phone, lang=body.lang, household=mine, detail=detail or None)
    db.commit()
    return _done(db, q, "incident", mine)


@router.post("/api/public/h/{code}/symptom", dependencies=[Depends(public._scrub)])
def public_symptom(code: str, body: SymptomBody, request: Request, _l=Depends(public.limited("write")),
                   db: Session = Depends(get_db)):
    """Anonymous symptom report: a help-desk item for the ward's ASHA to check (it enters IDSP only once a health
    worker confirms it). Ages groups and sex only; members cannot be named. A logged-in household uses
    /report-illness, which also files the help-desk item."""
    c = public.public_code(code, request)
    _known(db, c)
    if _optional_household(request, c):
        raise HTTPException(409, "Logged in: use the illness report of your home.")
    check_symptoms(body.symptoms, body.danger)
    persons = resolve_persons(db, c, body.persons, household=False)
    phone = _phone(body.phone, body.consent)
    _anon_cap(db, c)
    today = date.today()
    ill = max(body.ill_count, len(persons))
    detail = illness_detail(body, body.symptoms, persons, ill, today)
    if body.persons is None and not body.onset and not body.onset_date and body.days_ill:
        detail["onset_date"] = (today - timedelta(days=body.days_ill)).isoformat()      # older clients
    danger = report_danger(detail)
    text = summary_text(detail) + ((" " + body.text.strip()) if body.text and body.text.strip() else "")
    q = create_query(db, c, kind="symptom", category="health", symptoms=detail["symptoms"], text=text.strip(),
                     phone=phone, lang=body.lang, household=False, detail=detail, danger=danger)
    db.commit()
    return _done(db, q, "symptom", False, danger=danger)


def _person_names(db: Session, pids) -> dict:
    from .models import PersonPII
    pids = [p for p in set(pids) if p]
    if not pids:
        return {}
    return {x.person_id: x.name for x in db.query(PersonPII).filter(PersonPII.person_id.in_(pids))}


def detail_view(detail: dict | None, names: dict | None) -> dict | None:
    """The stored detail with member names filled in (only when `names` is given: PII roles, or the home itself)."""
    if not detail:
        return None
    d = dict(detail)
    if d.get("persons"):
        d["persons"] = [{**p, "name": (names or {}).get(p.get("member")) if p.get("member") else None,
                         "member": bool(p.get("member"))} for p in d["persons"]]
    return d

def household_items(db: Session, c: str) -> list:
    rows = (db.query(HouseholdQuery).filter(HouseholdQuery.hh_id == c)
            .order_by(HouseholdQuery.created_at.desc()).limit(50).all())
    names = _person_names(db, [p.get("member") for q in rows for p in ((q.detail or {}).get("persons") or [])])
    return [{"ref": ref(q), "kind": q.kind, "category": q.category, "incident_type": q.incident_type,
             "symptoms": q.symptoms or [], "text": q.text, "status": q.status, "danger": bool(q.danger),
             "detail": detail_view(q.detail, names),          # this home's own members: names are fine here
             "created": q.created_at.date().isoformat() if q.created_at else None,
             "reply": q.reply, "replied_on": q.replied_at.date().isoformat() if q.replied_at else None}
            for q in rows]


@router.get("/api/public/h/{code}/queries", dependencies=[Depends(public._scrub)])
def my_queries(code: str, request: Request, claims=Depends(public.household_claims),
               _l=Depends(public.limited("read")), db: Session = Depends(get_db)):
    return {"items": household_items(db, claims["code"])}


@router.get("/api/public/h/{code}/me/extra", dependencies=[Depends(public._scrub)])
def my_home_extra(code: str, request: Request, claims=Depends(public.household_claims),
                  _l=Depends(public.limited("read")), db: Session = Depends(get_db)):
    """The private household page beyond water: members, camp visits with referrals, follow-up visits, the home's
    own questions and reports with staff replies. Only this home's token opens it."""
    from .epidemic_models import EpiTask
    from .models import Camp, CampCasesheet, Person, PersonPII, StationRecord
    from .station_spec import STATIONS
    c = claims["code"]
    people = db.query(Person).filter(Person.hh_id == c).order_by(Person.age.desc().nullslast()).all()
    members = []
    for p in people:
        pii = db.get(PersonPII, p.person_id)
        members.append({"ref": p.person_id, "name": (pii.name if pii else None), "age": p.age, "sex": p.sex,
                        "age_group": sr.age_group_of(p.age)})
    pids = [p.person_id for p in people]
    sheets = db.query(CampCasesheet).filter((CampCasesheet.linked_hh_id == c) |
                                            (CampCasesheet.person_id.in_(pids or [""]))).all()
    visits = []
    for cs in sheets:
        camp = db.get(Camp, cs.camp_id)
        recs = db.query(StationRecord).filter(
            StationRecord.instance_id.like(f"stn:{cs.camp_id}:{cs.op_no:03d}:%")).all()
        stations, referrals = [], []
        for r in sorted(recs, key=lambda x: list(STATIONS).index(x.station) if x.station in STATIONS else 99):
            spec = STATIONS.get(r.station)
            if not spec:
                continue
            stations.append({"en": spec["label"], "ml": spec["ml"]})
            if r.referral:
                referrals.append({"en": spec["label"], "ml": spec["ml"]})
        pii = db.query(PersonPII).filter(PersonPII.person_id == cs.person_id).first() if cs.person_id else None
        visits.append({"camp": camp.name if camp else cs.camp_id, "date": camp.camp_date.isoformat() if camp and camp.camp_date else None,
                       "op_no": cs.op_no, "name": pii.name if pii else None, "stations": stations, "referrals": referrals})
    tasks = (db.query(EpiTask).filter(EpiTask.hh_id == c, EpiTask.kind.in_(("followup", "visit", "verify")),
                                      EpiTask.status != "cancelled").order_by(EpiTask.due).all())
    follow = [{"kind": t.kind, "day": t.day, "due": t.due.isoformat() if t.due else None, "status": t.status,
               "title_en": t.title_en, "title_ml": t.title_ml} for t in tasks]
    return {"members": members, "camp_visits": visits, "followups": follow, "items": household_items(db, c),
            "categories": {k: {"en": v[0], "ml": v[1]} for k, v in CATEGORY_LABELS.items()},
            "incidents": {k: {"en": v[0], "ml": v[1]} for k, v in INCIDENT_LABELS.items()}, **sr.vocab()}


@router.get("/api/public/helpdesk/options")
def public_options():
    """Categories and incident types for the QR page forms (the same for every home)."""
    return {"categories": {k: {"en": v[0], "ml": v[1]} for k, v in CATEGORY_LABELS.items()},
            "incidents": {k: {"en": v[0], "ml": v[1]} for k, v in INCIDENT_LABELS.items()},
            "symptom_codes": list(SYMPTOMS), **sr.vocab(),
            "reply_prefs": {k: {"en": v[0], "ml": v[1]} for k, v in REPLY_PREFS.items()},
            "where": {k: {"en": v[0], "ml": v[1]} for k, v in WHERE_LABELS.items()}}


# ------------------------------------------------------------------ staff inbox

@router.get("/queries", include_in_schema=False)
def queries_page():
    return FileResponse(WEB / "queries.html", headers={"Cache-Control": "no-store"})


def _ward_ids_for(db: Session, p: Principal) -> set | None:
    """Ward ids this user may see; None = all."""
    if p.role in ALL_WARD_ROLES:
        return None
    if p.role == "asha":
        from .onboarding_scope import ward_scope
        s = ward_scope(db, p)
        if s is not None:
            return s
    from .models import GeoWard
    if p.sites is None:
        return None
    return {w.id for w in db.query(GeoWard).filter(GeoWard.site_code.in_(list(p.sites) or [""]))}


def _in_scope(q: HouseholdQuery, wards: set | None) -> bool:
    return wards is None or (q.ward_id is not None and q.ward_id in wards)


def _labels(db: Session) -> dict:
    from .models import GeoLsgi, GeoWard
    out = {}
    lsgis = {l.id: l.name_en for l in db.query(GeoLsgi)}
    for w in db.query(GeoWard):
        no = int(w.ward_no) if str(w.ward_no).isdigit() else w.ward_no
        out[w.id] = " ".join(str(x) for x in (lsgis.get(w.lsgi_id, ""), f"ward {no}", w.name_en or "") if x)
    return out


def _out(q: HouseholdQuery, p: Principal, wards: dict, events: list | None = None, names: dict | None = None) -> dict:
    today = date.today()
    d = {"id": q.id, "ref": ref(q), "kind": q.kind, "category": q.category, "incident_type": q.incident_type,
         "symptoms": q.symptoms or [], "text": q.text, "via": q.via, "lang": q.lang, "status": q.status,
         "assigned_to": q.assigned_to, "reply": q.reply, "replied_by": q.replied_by,
         "replied_at": q.replied_at.isoformat() if q.replied_at else None,
         "created_at": q.created_at.isoformat() if q.created_at else None,
         "age_days": (today - q.created_at.date()).days if q.created_at else None,
         "ward_id": q.ward_id, "ward": wards.get(q.ward_id), "household": None, "phone": None,
         "in_epidemic_path": bool(q.report_ids), "danger": bool(q.danger),
         # member names only for roles that see names (the inbox is already limited to the user's wards)
         "detail": detail_view(q.detail, names if p.pii else None)}
    if p.pii:
        d["phone"] = q.phone
        if q.hh_id:
            from . import ids
            d["household"] = ids.display_household(q.hh_id) if ids.household_kind(q.hh_id) == "kl" else q.hh_id
            d["hh_id"] = q.hh_id
    if events is not None:
        d["events"] = events
    return d


@router.get("/api/helpdesk/meta")
def meta(p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    from .models import User
    wards = _ward_ids_for(db, p)
    labels = _labels(db)
    users = []
    if p.role in ACT_ROLES:
        for u in db.query(User).filter(User.active.isnot(False), User.role.in_(ACT_ROLES)).order_by(User.username):
            users.append({"username": u.username, "name": u.full_name, "role": u.role})
    return {"role": p.role, "can_act": p.role in ACT_ROLES, "pii": p.pii,
            "wards": [{"id": k, "label": v} for k, v in sorted(labels.items(), key=lambda x: x[1])
                      if wards is None or k in wards],
            "categories": {k: {"en": v[0], "ml": v[1]} for k, v in CATEGORY_LABELS.items()},
            "incidents": {k: {"en": v[0], "ml": v[1]} for k, v in INCIDENT_LABELS.items()},
            "statuses": list(STATUSES), "kinds": list(KINDS), "users": users, **sr.vocab(),
            "reply_prefs": {k: {"en": v[0], "ml": v[1]} for k, v in REPLY_PREFS.items()},
            "where": {k: {"en": v[0], "ml": v[1]} for k, v in WHERE_LABELS.items()}}


@router.get("/api/helpdesk/items")
def items(status: str | None = None, kind: str | None = None, category: str | None = None,
          ward_id: int | None = None, max_age_days: int | None = Query(None, ge=0, le=3650),
          assigned: str | None = None, limit: int = Query(500, le=2000),
          p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    wards = _ward_ids_for(db, p)
    q = db.query(HouseholdQuery)
    if status and status != "all":
        q = q.filter(HouseholdQuery.status.in_(status.split(",")))
    if kind:
        q = q.filter(HouseholdQuery.kind == kind)
    if category:
        q = q.filter(HouseholdQuery.category == category)
    if ward_id:
        q = q.filter(HouseholdQuery.ward_id == ward_id)
    if max_age_days is not None:
        q = q.filter(HouseholdQuery.created_at >= datetime.utcnow() - timedelta(days=max_age_days))
    if assigned == "me":
        q = q.filter(HouseholdQuery.assigned_to == p.username)
    elif assigned == "none":
        q = q.filter(HouseholdQuery.assigned_to.is_(None))
    labels = _labels(db)
    rows = [x for x in q.order_by(HouseholdQuery.created_at.desc()).limit(limit * 3) if _in_scope(x, wards)][:limit]
    # danger-sign reports that are still open come first, then newest first
    rows.sort(key=lambda x: not (x.danger and x.status in ("new", "in_progress")))
    counts = {s: 0 for s in STATUSES}
    danger_open = 0
    for x in db.query(HouseholdQuery):
        if _in_scope(x, wards):
            counts[x.status] = counts.get(x.status, 0) + 1
            danger_open += bool(x.danger and x.status in ("new", "in_progress"))
    names = _person_names(db, [m.get("member") for x in rows for m in ((x.detail or {}).get("persons") or [])]) \
        if p.pii else None
    return {"items": [_out(x, p, labels, names=names) for x in rows], "counts": counts, "danger_open": danger_open}


def _get(db: Session, p: Principal, qid: int) -> HouseholdQuery:
    q = db.get(HouseholdQuery, qid)
    if not q or not _in_scope(q, _ward_ids_for(db, p)):
        raise HTTPException(404, "No such item.")
    return q


@router.get("/api/helpdesk/items/{qid}")
def item(qid: int, p: Principal = Depends(require(*VIEW_ROLES)), db: Session = Depends(get_db)):
    q = _get(db, p, qid)
    ev = [{"at": e.at.isoformat(), "by": e.by, "action": e.action, "detail": e.detail}
          for e in db.query(HouseholdQueryEvent).filter_by(query_id=q.id).order_by(HouseholdQueryEvent.id)]
    names = _person_names(db, [m.get("member") for m in ((q.detail or {}).get("persons") or [])]) if p.pii else None
    return _out(q, p, _labels(db), ev, names=names)


class AssignBody(BaseModel):
    username: str | None = Field(default=None, max_length=60)


class ReplyBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    status: str = Field(default="answered", pattern="^(in_progress|answered|closed)$")


class StatusBody(BaseModel):
    status: str = Field(pattern="^(new|in_progress|answered|closed)$")
    note: str | None = Field(default=None, max_length=500)


@router.post("/api/helpdesk/items/{qid}/assign")
def assign_item(qid: int, body: AssignBody, p: Principal = Depends(require(*ACT_ROLES)), db: Session = Depends(get_db)):
    from .models import User
    q = _get(db, p, qid)
    if body.username:
        u = db.get(User, body.username)
        if not u or u.role not in ACT_ROLES or u.active is False:
            raise HTTPException(422, "Assign to an active help-desk, ASHA, JPHN, MO or coordinator account.")
    assign(db, q, body.username, p.username)
    db.commit()
    return {"id": q.id, "assigned_to": q.assigned_to, "status": q.status}


@router.post("/api/helpdesk/items/{qid}/reply")
def reply_item(qid: int, body: ReplyBody, p: Principal = Depends(require(*ACT_ROLES)), db: Session = Depends(get_db)):
    q = _get(db, p, qid)
    reply(db, q, body.text, p.username, body.status)
    db.commit()
    return {"id": q.id, "status": q.status, "shown_to_household": bool(q.hh_id)}


@router.post("/api/helpdesk/items/{qid}/status")
def status_item(qid: int, body: StatusBody, p: Principal = Depends(require(*ACT_ROLES)), db: Session = Depends(get_db)):
    q = _get(db, p, qid)
    set_status(db, q, body.status, p.username, body.note)
    db.commit()
    return {"id": q.id, "status": q.status}
