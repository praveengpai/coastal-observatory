"""X8 risk communication: bilingual template library, approval workflow, WhatsApp outbox (never sends), rumour log."""
from datetime import date, datetime

from sqlalchemy.orm import Session

from . import config
from .knowledge_tables import (AUDIENCES, CHANNELS, HAZARDS, MSG_STATUSES, RUMOUR_STATUSES, VERIFIED,
                               W2CommsMessage, W2CommsOutbox, W2CommsRumour, W2CommsTemplate)

ML_NOTE = "മലയാളം യന്ത്രസഹായത്തോടെ തയ്യാറാക്കിയത്; പ്രസിദ്ധീകരിക്കുംമുമ്പ് പരിശോധിക്കുക."

# key, hazard, title, EN, ML (machine-assisted)
TEMPLATES = [
    ("heat", "heat", "Heat and sunstroke",
     "Heat alert for {place}: stay indoors between 11 am and 3 pm, drink water often even if not thirsty, wear light "
     "clothes. Fishers and outdoor workers: rest in shade every hour. Take anyone with fainting, confusion or very hot dry "
     "skin to the nearest PHC at once.",
     "{place} ചൂട് മുന്നറിയിപ്പ്: രാവിലെ 11 മുതൽ ഉച്ചയ്ക്ക് 3 വരെ വീടിനുള്ളിൽ കഴിയുക, ദാഹമില്ലെങ്കിലും ഇടയ്ക്കിടെ വെള്ളം "
     "കുടിക്കുക, ഭാരം കുറഞ്ഞ വസ്ത്രം ധരിക്കുക. മത്സ്യത്തൊഴിലാളികളും പുറത്തു ജോലി ചെയ്യുന്നവരും ഓരോ മണിക്കൂറിലും തണലിൽ വിശ്രമിക്കുക. "
     "തലകറക്കം, ബോധക്ഷയം, ചൂടുള്ള വരണ്ട ചർമ്മം എന്നിവയുള്ളവരെ ഉടൻ അടുത്തുള്ള PHC-യിൽ എത്തിക്കുക."),
    ("dengue", "dengue", "Dengue and mosquito breeding",
     "Dengue risk in {place}: once a week, empty and scrub every container that holds water (pots, tyres, coconut shells, "
     "trays under plants). Cover water tanks. Fever for more than 2 days: go to the PHC, do not take aspirin.",
     "{place} ഡെങ്കി സാധ്യത: ആഴ്ചയിൽ ഒരിക്കൽ വെള്ളം കെട്ടിനിൽക്കുന്ന എല്ലാ പാത്രങ്ങളും (ചട്ടി, ടയർ, ചിരട്ട, ചെടിച്ചട്ടിക്കടിയിലെ "
     "ട്രേ) ഒഴിച്ച് ഉരച്ചു കഴുകുക. വെള്ളടാങ്കുകൾ മൂടിവയ്ക്കുക. രണ്ടു ദിവസത്തിൽ കൂടുതൽ പനി ഉണ്ടെങ്കിൽ PHC-യിൽ പോകുക; ആസ്പിരിൻ കഴിക്കരുത്."),
    ("diarrhoea", "diarrhoea", "Diarrhoea and safe water",
     "Diarrhoea cases are rising in {place}. Boil drinking water for at least 5 minutes or use chlorine tablets from your "
     "ASHA. Wash hands with soap before eating and after the toilet. Give ORS to anyone with loose stools; go to the PHC "
     "for blood in stool, vomiting or a child who is drowsy.",
     "{place} വയറിളക്കം കൂടുന്നു. കുടിവെള്ളം കുറഞ്ഞത് 5 മിനിറ്റ് തിളപ്പിക്കുക അല്ലെങ്കിൽ ആശാ പ്രവർത്തകയിൽ നിന്ന് ക്ലോറിൻ ഗുളിക വാങ്ങുക. "
     "ഭക്ഷണത്തിനു മുമ്പും ശൗചാലയത്തിനു ശേഷവും സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുക. വയറിളക്കമുള്ളവർക്ക് ORS നൽകുക; മലത്തിൽ രക്തം, ഛർദ്ദി, "
     "കുട്ടിക്ക് മയക്കം എന്നിവയുണ്ടെങ്കിൽ PHC-യിൽ പോകുക."),
    ("leptospirosis", "leptospirosis", "Leptospirosis after wading in water",
     "Leptospirosis caution in {place}: avoid wading in flood or canal water; wear boots and gloves if you must. Anyone who "
     "waded in water and gets fever, body pain or red eyes within 2 weeks should go to the PHC and say so. Doxycycline "
     "prophylaxis is given only on the advice of the medical officer.",
     "{place} എലിപ്പനി ജാഗ്രത: വെള്ളപ്പൊക്കത്തിലോ തോട്ടിലെ വെള്ളത്തിലോ ഇറങ്ങി നടക്കുന്നത് ഒഴിവാക്കുക; ഇറങ്ങേണ്ടി വന്നാൽ ബൂട്ടും കയ്യുറയും "
     "ധരിക്കുക. വെള്ളത്തിൽ ഇറങ്ങിയവർക്ക് 2 ആഴ്ചയ്ക്കുള്ളിൽ പനി, ശരീരവേദന, കണ്ണ് ചുവപ്പ് എന്നിവ വന്നാൽ PHC-യിൽ ഇക്കാര്യം പറഞ്ഞ് ചികിത്സ തേടുക. "
     "ഡോക്സിസൈക്ലിൻ മെഡിക്കൽ ഓഫീസറുടെ നിർദേശപ്രകാരം മാത്രം."),
    ("vibrio_hab", "vibrio_hab", "Vibrio and harmful algal bloom",
     "Coastal water caution for {place}: do not eat raw or undercooked shellfish, and do not collect shellfish from "
     "discoloured water. Cover cuts before entering seawater or backwater. Fever, vomiting or a swollen painful wound after "
     "sea contact: go to the PHC the same day.",
     "{place} തീരജല ജാഗ്രത: പച്ചയായോ വേവാത്തതോ ആയ കക്കയിറച്ചി കഴിക്കരുത്; നിറം മാറിയ വെള്ളത്തിൽ നിന്ന് കക്ക ശേഖരിക്കരുത്. കടലിലോ "
     "കായലിലോ ഇറങ്ങുംമുമ്പ് മുറിവുകൾ മൂടുക. കടൽ സമ്പർക്കത്തിനു ശേഷം പനി, ഛർദ്ദി, വീർത്ത വേദനയുള്ള മുറിവ് എന്നിവയുണ്ടെങ്കിൽ അന്നുതന്നെ PHC-യിൽ പോകുക."),
    ("flood", "flood", "Flood and waterlogging",
     "Flood caution for {place}: move drinking water, food and medicines to a high place, switch off the mains if water "
     "enters the house, and follow ward and LSGI instructions on relief camps. Do not drink untreated water; boil or "
     "chlorinate it. Keep children away from flood water.",
     "{place} വെള്ളപ്പൊക്ക ജാഗ്രത: കുടിവെള്ളം, ഭക്ഷണം, മരുന്നുകൾ ഉയർന്ന സ്ഥലത്തേക്ക് മാറ്റുക; വെള്ളം വീട്ടിൽ കയറിയാൽ മെയിൻ സ്വിച്ച് ഓഫ് "
     "ചെയ്യുക; ദുരിതാശ്വാസ ക്യാമ്പുകളെക്കുറിച്ചുള്ള വാർഡ്, തദ്ദേശ സ്ഥാപന നിർദേശങ്ങൾ പാലിക്കുക. ശുദ്ധീകരിക്കാത്ത വെള്ളം കുടിക്കരുത്; തിളപ്പിക്കുകയോ "
     "ക്ലോറിനേറ്റ് ചെയ്യുകയോ ചെയ്യുക. കുട്ടികളെ വെള്ളക്കെട്ടിൽ നിന്ന് അകറ്റി നിർത്തുക."),
    ("rabies", "rabies", "Dog bite and rabies",
     "After any dog, cat or other animal bite or scratch in {place}: wash the wound with soap and running water for 15 "
     "minutes, then go to the nearest health facility the same day for anti-rabies vaccine. Do not apply chilli, oil or "
     "turmeric. Vaccinate pet dogs and cats every year.",
     "{place} നായ, പൂച്ച തുടങ്ങിയ മൃഗങ്ങളുടെ കടിയോ മാന്തലോ ഏറ്റാൽ: മുറിവ് സോപ്പും ഒഴുകുന്ന വെള്ളവും ഉപയോഗിച്ച് 15 മിനിറ്റ് കഴുകുക, അന്നുതന്നെ "
     "അടുത്തുള്ള ആരോഗ്യ കേന്ദ്രത്തിൽ പേവിഷ പ്രതിരോധ വാക്സിൻ എടുക്കുക. മുളക്, എണ്ണ, മഞ്ഞൾ എന്നിവ പുരട്ടരുത്. വളർത്തു നായ്ക്കൾക്കും പൂച്ചകൾക്കും "
     "വർഷംതോറും കുത്തിവയ്പ് എടുക്കുക."),
]


def whatsapp_config() -> dict:
    return config.load("knowledge").get("whatsapp", {})


def seed_templates(db: Session) -> int:
    """Insert the starter templates once (never overwrites an edited one)."""
    n = 0
    for key, hazard, title, en, ml in TEMPLATES:
        if db.query(W2CommsTemplate).filter_by(key=key).first() is None:
            db.add(W2CommsTemplate(key=key, hazard=hazard, title_en=title, text_en=en, text_ml=ml, ml_machine=True,
                                   audience="fishers" if hazard == "vibrio_hab" else "ward"))
            n += 1
    db.flush()
    return n


def fill(text: str, place: str) -> str:
    return text.replace("{place}", place or "your area")


def create_message(db: Session, *, user: str, template_key: str | None = None, hazard: str | None = None,
                   audience: str = "ward", ward_id: int | None = None, lsgi_id: int | None = None,
                   place: str = "", text_en: str | None = None, text_ml: str | None = None,
                   channels: list | None = None, expires_on: date | None = None) -> W2CommsMessage:
    """New draft. Text comes from a template (placeholders filled) unless given. Always a draft."""
    if audience not in AUDIENCES:
        raise ValueError(f"audience must be one of {', '.join(AUDIENCES)}")
    ch = list(channels or ["household_page"])
    if any(c not in CHANNELS for c in ch):
        raise ValueError(f"channels must be from {', '.join(CHANNELS)}")
    ml_machine = True
    if template_key:
        t = db.query(W2CommsTemplate).filter_by(key=template_key, active=True).first()
        if t is None:
            raise ValueError("Unknown template.")
        hazard = hazard or t.hazard
        text_en = text_en or fill(t.text_en, place)
        text_ml = text_ml or fill(t.text_ml, place)
        ml_machine = t.ml_machine and text_ml == fill(t.text_ml, place)
    elif text_ml:
        ml_machine = False
    if hazard not in HAZARDS:
        raise ValueError(f"hazard must be one of {', '.join(HAZARDS)}")
    if not text_en or not text_ml:
        raise ValueError("Both English and Malayalam text are needed.")
    m = W2CommsMessage(template_key=template_key, hazard=hazard, audience=audience, ward_id=ward_id, lsgi_id=lsgi_id,
                       text_en=text_en.strip(), text_ml=text_ml.strip(), ml_machine=ml_machine, channels=ch,
                       created_by=user, expires_on=expires_on)
    db.add(m)
    db.flush()
    return m


def edit_message(m: W2CommsMessage, *, text_en: str | None, text_ml: str | None, channels: list | None) -> None:
    """Editing an approved or rejected message sends it back to draft: approval covers the exact text."""
    if m.status == "published":
        raise ValueError("A published message cannot be edited; withdraw it and write a new one.")
    if text_en is not None:
        m.text_en = text_en.strip()
    if text_ml is not None:
        m.text_ml, m.ml_machine = text_ml.strip(), False
    if channels is not None:
        if any(c not in CHANNELS for c in channels):
            raise ValueError("Unknown channel.")
        m.channels = list(channels)
    m.status, m.approved_by, m.approved_at = "draft", None, None


def approve(m: W2CommsMessage, user: str) -> None:
    if m.status != "draft":
        raise ValueError("Only a draft can be approved.")
    m.status, m.approved_by, m.approved_at = "approved", user, datetime.utcnow()


def reject(m: W2CommsMessage, user: str, note: str) -> None:
    if m.status not in ("draft", "approved"):
        raise ValueError("Only a draft or approved message can be rejected.")
    m.status, m.note, m.approved_by, m.approved_at = "rejected", note, user, datetime.utcnow()


def publish(db: Session, m: W2CommsMessage, user: str) -> list[W2CommsOutbox]:
    """Approved -> published. Queues a WhatsApp outbox row when that channel is chosen; sends nothing."""
    if m.status != "approved" or not m.approved_by:
        raise ValueError("An MO must approve the message before it is published.")
    m.status, m.published_at = "published", datetime.utcnow()
    rows = []
    if "whatsapp" in (m.channels or []):
        label = f"Ward {m.ward_id} channel" if m.ward_id else f"{m.audience} channel"
        o = W2CommsOutbox(message_id=m.id, audience_label=label,
                          text=f"{m.text_en}\n\n{m.text_ml}")
        db.add(o)
        rows.append(o)
    db.flush()
    return rows


def withdraw(m: W2CommsMessage) -> None:
    if m.status != "published":
        raise ValueError("Only a published message can be withdrawn.")
    m.status = "withdrawn"


def public_messages(db: Session, ward_id: int | None, today: date | None = None) -> list[dict]:
    """What a household page may show: published, not expired, on the household_page channel. No approver names."""
    today = today or date.today()
    out = []
    for m in db.query(W2CommsMessage).filter_by(status="published").order_by(W2CommsMessage.published_at.desc()):
        if "household_page" not in (m.channels or []):
            continue
        if m.expires_on and m.expires_on < today:
            continue
        if m.ward_id is not None and m.ward_id != ward_id:
            continue
        out.append({"id": m.id, "hazard": m.hazard, "audience": m.audience, "text_en": m.text_en, "text_ml": m.text_ml,
                    "ml_machine": m.ml_machine, "published_at": m.published_at.isoformat()})
    return out


def log_rumour(db: Session, user: str, *, heard_where: str, claim: str, ward_id: int | None = None,
               hazard: str | None = None, heard_at: date | None = None) -> W2CommsRumour:
    if not heard_where.strip() or not claim.strip():
        raise ValueError("Where it was heard and the claim are needed.")
    if hazard and hazard not in HAZARDS:
        raise ValueError("Unknown hazard.")
    r = W2CommsRumour(heard_where=heard_where.strip(), claim=claim.strip(), ward_id=ward_id, hazard=hazard,
                      heard_at=heard_at or date.today(), logged_by=user)
    db.add(r)
    db.flush()
    return r


def update_rumour(db: Session, r: W2CommsRumour, *, verified: str | None, response: str | None, status: str | None,
                  response_message_id: int | None) -> None:
    if verified is not None:
        if verified not in VERIFIED:
            raise ValueError(f"verified must be one of {', '.join(VERIFIED)}")
        r.verified = verified
    if status is not None:
        if status not in RUMOUR_STATUSES:
            raise ValueError(f"status must be one of {', '.join(RUMOUR_STATUSES)}")
        if status == "closed" and r.verified == "unchecked":
            raise ValueError("Check the claim (true / false / unclear) before closing the rumour.")
        r.status = status
    if response is not None:
        r.response = response
    if response_message_id is not None:
        m = db.get(W2CommsMessage, response_message_id)
        if m is None:
            raise ValueError("Unknown message for the public response.")
        r.response_message_id = response_message_id
    r.updated_at = datetime.utcnow()


def summary(db: Session) -> dict:
    by = {s: db.query(W2CommsMessage).filter_by(status=s).count() for s in MSG_STATUSES}
    return {"messages": by, "outbox_queued": db.query(W2CommsOutbox).filter_by(status="queued").count(),
            "rumours_open": db.query(W2CommsRumour).filter(W2CommsRumour.status != "closed").count(),
            "rumours_unchecked": db.query(W2CommsRumour).filter_by(verified="unchecked").count(),
            "whatsapp_enabled": bool(whatsapp_config().get("enabled")),
            "placeholder": bool(whatsapp_config().get("placeholder"))}
