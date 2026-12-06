"""Seed the public QR page content: season-aware health tips (Malayalam + English).

    python -m tools.seed_public_content            # tips only (safe for production; idempotent)
    python -m tools.seed_public_content --demo     # also a demo ward, ward event and ward contact (staging only)

Tips are matched on their English title, so running this again updates the text instead of adding copies.
The Malayalam is machine-assisted and must be reviewed by a Malayalam speaker and a doctor before launch.
Medical wording: advise seeing a doctor or health centre; never self-medication.
"""
import sys
from datetime import date, timedelta

from app import config
from app.db import SessionLocal, engine, init_db
from app.models import GeoDistrict, GeoLsgi, GeoWard, HealthTip, WardContact, WardEvent, seed_districts

ALL = "1 2 3 4 5 6 7 8 9 10 11 12"
# (months, trigger, title_en, title_ml, body_en, body_ml)
TIPS = [
    ("6 7 8 9 10", None, "Boil your drinking water",
     "കുടിവെള്ളം തിളപ്പിക്കുക",
     "In the rains, wells and tanks get contaminated. Boil drinking water until it bubbles for one minute, then cool and keep it covered.",
     "മഴക്കാലത്ത് കിണറും ടാങ്കും മലിനമാകും. കുടിവെള്ളം ഒരു മിനിറ്റ് നന്നായി തിളപ്പിച്ച്, തണുപ്പിച്ച്, അടച്ചു സൂക്ഷിക്കുക."),
    ("6 7 8 9 10", None, "Keep ORS at home",
     "ORS വീട്ടിൽ കരുതുക",
     "For loose stools or vomiting, give ORS in small sips often, and keep feeding. Take a child, an older person or anyone who cannot drink, or has blood in stool, to the health centre.",
     "വയറിളക്കമോ ഛർദ്ദിയോ ഉണ്ടെങ്കിൽ ORS ലായനി ഇടയ്ക്കിടെ കുറേശ്ശെയായി കൊടുക്കുക, ഭക്ഷണം നിർത്തരുത്. കുട്ടിയോ പ്രായമായവരോ ആണെങ്കിൽ, കുടിക്കാൻ കഴിയുന്നില്ലെങ്കിൽ, മലത്തിൽ രക്തമുണ്ടെങ്കിൽ ആരോഗ്യ കേന്ദ്രത്തിൽ കൊണ്ടുപോകുക."),
    ("6 7 8 9 10 11", None, "After walking in floodwater: watch for fever",
     "വെള്ളക്കെട്ടിൽ നടന്നാൽ പനി ശ്രദ്ധിക്കുക",
     "Floodwater and dirty puddles can carry rat-urine germs (leptospirosis). After wading, wash your legs with clean water and soap. If you get fever, body or calf pain, or red eyes within 2 weeks, see a doctor or health centre at once and say you waded in water. Do not take medicines on your own.",
     "വെള്ളക്കെട്ടിലും അഴുക്കുവെള്ളത്തിലും എലിപ്പനി (ലെപ്റ്റോസ്പൈറോസിസ്) രോഗാണുക്കൾ ഉണ്ടാകാം. വെള്ളത്തിൽ ഇറങ്ങിയാൽ കാലുകൾ വൃത്തിയുള്ള വെള്ളവും സോപ്പും കൊണ്ട് കഴുകുക. 2 ആഴ്ചയ്ക്കുള്ളിൽ പനി, ശരീരവേദന, കാലിലെ പേശിവേദന, കണ്ണിന് ചുവപ്പ് എന്നിവ ഉണ്ടായാൽ വെള്ളത്തിൽ ഇറങ്ങിയ കാര്യം പറഞ്ഞ് ഉടൻ ഡോക്ടറെയോ ആരോഗ്യ കേന്ദ്രത്തെയോ കാണുക. സ്വയം മരുന്ന് കഴിക്കരുത്."),
    ("6 7 8 9 10", None, "Wash hands, cover food",
     "കൈ കഴുകുക, ഭക്ഷണം മൂടി വയ്ക്കുക",
     "Wash hands with soap after the toilet and before eating or cooking. Eat freshly cooked food and keep it covered.",
     "ശൗചാലയം ഉപയോഗിച്ച ശേഷവും ഭക്ഷണം കഴിക്കുന്നതിനും പാചകം ചെയ്യുന്നതിനും മുമ്പും സോപ്പ് ഉപയോഗിച്ച് കൈ കഴുകുക. ചൂടോടെ പാകം ചെയ്ത ഭക്ഷണം കഴിക്കുക, മൂടി വയ്ക്കുക."),
    ("4 5 6", None, "Stop mosquito breeding: empty water once a week",
     "കൊതുക് പെരുകുന്നത് തടയുക: ആഴ്ചയിൽ ഒരിക്കൽ വെള്ളം ഒഴിവാക്കുക",
     "Before the rains, empty and scrub pots, coconut shells, tyres, plant trays and the fridge tray once a week. Cover water tanks. Dengue mosquitoes breed in clean standing water. For fever lasting more than 2 days, see a doctor.",
     "മഴയ്ക്ക് മുമ്പ് ചട്ടികൾ, ചിരട്ടകൾ, ടയറുകൾ, ചെടിച്ചട്ടിയുടെ ട്രേ, ഫ്രിഡ്ജിന്റെ ട്രേ എന്നിവയിലെ വെള്ളം ആഴ്ചയിൽ ഒരിക്കൽ ഒഴിച്ച് ഉരച്ചു കഴുകുക. ടാങ്കുകൾ മൂടുക. ഡെങ്കി കൊതുക് കെട്ടിനിൽക്കുന്ന ശുദ്ധജലത്തിലാണ് മുട്ടയിടുന്നത്. 2 ദിവസത്തിലധികം പനി തുടർന്നാൽ ഡോക്ടറെ കാണുക."),
    ("4 5", None, "Clean your tank and well before the rains",
     "മഴയ്ക്ക് മുമ്പ് ടാങ്കും കിണറും വൃത്തിയാക്കുക",
     "Scrub the water tank and clean the well surround before the monsoon. Ask your ASHA or ward member about well chlorination.",
     "മഴക്കാലത്തിന് മുമ്പ് വാട്ടർ ടാങ്ക് ഉരച്ചു കഴുകുക, കിണറിന്റെ ചുറ്റും വൃത്തിയാക്കുക. കിണർ ക്ലോറിനേഷനെക്കുറിച്ച് ആശാ പ്രവർത്തകയോടോ വാർഡ് അംഗത്തോടോ ചോദിക്കുക."),
    ("3 4 5", None, "Store water safely when tankers are irregular",
     "ടാങ്കർ വെള്ളം ക്രമമല്ലെങ്കിൽ സുരക്ഷിതമായി സൂക്ഷിക്കുക",
     "Keep stored water in clean, covered containers with a tap or a ladle with a long handle; never dip hands or cups. Do not top up old water with new. Boil or chlorinate tanker water before drinking.",
     "സൂക്ഷിക്കുന്ന വെള്ളം വൃത്തിയുള്ളതും അടപ്പുള്ളതും ടാപ്പുള്ളതുമായ പാത്രത്തിൽ വയ്ക്കുക; കൈയോ കപ്പോ മുക്കരുത്. പഴയ വെള്ളത്തിൽ പുതിയ വെള്ളം ചേർക്കരുത്. ടാങ്കർ വെള്ളം കുടിക്കുന്നതിന് മുമ്പ് തിളപ്പിക്കുകയോ ക്ലോറിനേറ്റ് ചെയ്യുകയോ ചെയ്യുക."),
    ("11 12 1 2", None, "Ask for a free water test",
     "സൗജന്യ വെള്ള പരിശോധന ആവശ്യപ്പെടുക",
     "Dry months are a good time to test your well or tap water. Use the button on this page to ask the field team.",
     "വരണ്ട മാസങ്ങൾ കിണറോ ടാപ്പോ വെള്ളം പരിശോധിക്കാൻ നല്ല സമയമാണ്. ഫീൽഡ് ടീമിനോട് ആവശ്യപ്പെടാൻ ഈ പേജിലെ ബട്ടൺ ഉപയോഗിക്കുക."),
    (ALL, None, "Older people and young children: act early",
     "പ്രായമായവരും ചെറിയ കുട്ടികളും: നേരത്തേ നടപടി എടുക്കുക",
     "Diarrhoea, vomiting or fever can become serious quickly in children under 5 and people over 60. Do not wait: see a doctor or the health centre.",
     "5 വയസ്സിൽ താഴെയുള്ള കുട്ടികളിലും 60 കഴിഞ്ഞവരിലും വയറിളക്കം, ഛർദ്ദി, പനി എന്നിവ പെട്ടെന്ന് ഗുരുതരമാകാം. കാത്തിരിക്കരുത്: ഡോക്ടറെയോ ആരോഗ്യ കേന്ദ്രത്തെയോ കാണുക."),
    (ALL, "flood", "Flooding: do not drink well or tank water until it is safe",
     "വെള്ളപ്പൊക്കം: സുരക്ഷിതമാകുന്നതുവരെ കിണർ, ടാങ്ക് വെള്ളം കുടിക്കരുത്",
     "If floodwater or high tide has entered your well or tank, do not drink from it. Use boiled or packaged water until the field team or health worker says it is safe. Stay out of floodwater; if you must wade, wear boots and wash your legs afterwards.",
     "വെള്ളപ്പൊക്കമോ വേലിയേറ്റ വെള്ളമോ കിണറിലോ ടാങ്കിലോ കയറിയിട്ടുണ്ടെങ്കിൽ അത് കുടിക്കരുത്. ഫീൽഡ് ടീമോ ആരോഗ്യ പ്രവർത്തകരോ സുരക്ഷിതമെന്ന് പറയുന്നതുവരെ തിളപ്പിച്ച വെള്ളമോ കുപ്പിവെള്ളമോ ഉപയോഗിക്കുക. വെള്ളക്കെട്ടിൽ ഇറങ്ങരുത്; ഇറങ്ങേണ്ടി വന്നാൽ ബൂട്ട് ധരിക്കുക, ശേഷം കാലുകൾ കഴുകുക."),
    (ALL, "heat", "Heat: drink water and rest in the shade",
     "ചൂട്: വെള്ളം കുടിക്കുക, തണലിൽ വിശ്രമിക്കുക",
     "On very hot days drink water often even if not thirsty, avoid work in the midday sun, and keep older people and children cool. Dizziness, confusion or very hot dry skin: move to shade, cool the body and call 108.",
     "വളരെ ചൂടുള്ള ദിവസങ്ങളിൽ ദാഹമില്ലെങ്കിലും ഇടയ്ക്കിടെ വെള്ളം കുടിക്കുക, ഉച്ചവെയിലിൽ ജോലി ഒഴിവാക്കുക, പ്രായമായവരെയും കുട്ടികളെയും തണുപ്പിൽ നിർത്തുക. തലകറക്കം, ആശയക്കുഴപ്പം, വളരെ ചൂടുള്ള വരണ്ട ശരീരം എന്നിവയുണ്ടെങ്കിൽ തണലിലേക്ക് മാറ്റുക, ശരീരം തണുപ്പിക്കുക, 108 വിളിക്കുക."),
    (ALL, "dengue", "Dengue is being reported: check for standing water",
     "ഡെങ്കി റിപ്പോർട്ട് ചെയ്യുന്നു: കെട്ടിനിൽക്കുന്ന വെള്ളം ഒഴിവാക്കുക",
     "Empty containers holding water around your home today. For fever with severe headache, pain behind the eyes or rash, see a doctor the same day. Do not take pain killers like aspirin or ibuprofen without a doctor's advice.",
     "വീടിന് ചുറ്റും വെള്ളം കെട്ടിനിൽക്കുന്ന പാത്രങ്ങൾ ഇന്ന് തന്നെ ഒഴിവാക്കുക. കടുത്ത തലവേദന, കണ്ണിന് പിന്നിൽ വേദന, ചൊറിച്ചിൽ/തിണർപ്പ് എന്നിവയോടുകൂടിയ പനി ഉണ്ടെങ്കിൽ അന്നുതന്നെ ഡോക്ടറെ കാണുക. ഡോക്ടറുടെ നിർദേശമില്ലാതെ ആസ്പിരിൻ, ഇബുപ്രൊഫെൻ പോലുള്ള വേദനസംഹാരികൾ കഴിക്കരുത്."),
]


def seed_tips(db) -> tuple[int, int]:
    added = updated = 0
    for months, trigger, te, tm, be, bm in TIPS:
        row = db.query(HealthTip).filter(HealthTip.title_en == te).first()
        if row:
            row.months, row.trigger, row.title_ml, row.body_en, row.body_ml = months, trigger, tm, be, bm
            updated += 1
        else:
            db.add(HealthTip(months=months, trigger=trigger, title_en=te, title_ml=tm, body_en=be, body_ml=bm, active=True))
            added += 1
    db.commit()
    return added, updated


def seed_demo(db) -> dict:
    """A demo ward with a camp event and a PHC contact. Never use against production data."""
    seed_districts(db)
    lsgi = db.query(GeoLsgi).filter(GeoLsgi.district_code == "07", GeoLsgi.lsgi_no == "045").first()
    if not lsgi:
        lsgi = GeoLsgi(district_code="07", lsgi_no="045", lsgi_type="gp", name_en="[DEMO] Coastal grama panchayat",
                       name_ml="[ഡെമോ] തീരദേശ ഗ്രാമപഞ്ചായത്ത്")
        db.add(lsgi)
        db.flush()
    ward = db.query(GeoWard).filter(GeoWard.lsgi_id == lsgi.id, GeoWard.ward_no == "012").first()
    if not ward:
        ward = GeoWard(lsgi_id=lsgi.id, ward_no="012", name_en="[DEMO] Fishermen's colony", name_ml="[ഡെമോ] മത്സ്യത്തൊഴിലാളി കോളനി",
                       active=True)
        db.add(ward)
        db.flush()
    camp_day = date(2026, 12, 13)
    if camp_day < date.today():
        camp_day = date.today() + timedelta(days=(6 - date.today().weekday()) % 7 or 7)
    if not db.query(WardEvent).filter(WardEvent.ward_id == ward.id, WardEvent.title_en == "Free health camp").first():
        db.add(WardEvent(ward_id=ward.id, event_date=camp_day, title_en="Free health camp",
                         title_ml="സൗജന്യ ആരോഗ്യ ക്യാമ്പ്", venue="[DEMO] Community hall"))
    if not db.get(WardContact, ward.id):
        db.add(WardContact(ward_id=ward.id, phc_name="[DEMO] Primary Health Centre", phc_phone="0484 0000000",
                           asha_public_ok=False))
    db.commit()
    demo_houses(db, ward)
    return {"ward_id": ward.id, "household_prefix": "KL07045012",
            "demo_household": "KL-07-045-012-0234-4 (open /h/KL0704501202344 or /staff/hh/KL0704501202344)"}


def demo_houses(db, ward):
    """Demo household batch 0230-0240 in the demo ward, with house 0234 tagged on site and one bottle tested."""
    from app import households, ids
    from app.models import BottleBatch, Household, HouseholdBatch, LabResult
    from app.sync_odk import upsert_lab
    if not db.query(HouseholdBatch).filter_by(district_code="07", lsgi_no="045", ward_no="012").first():
        db.add(HouseholdBatch(district_code="07", lsgi_no="045", ward_no="012", start_house=230, end_house=240,
                              printed_on=date.today(), printed_by="demo", note="[DEMO]"))
    if not db.query(BottleBatch).filter_by(year2="26").first():
        db.add(BottleBatch(year2="26", start_serial=1, end_serial=300, printed_on=date.today(), printed_by="demo",
                           note="[DEMO]"))
    db.flush()
    code = ids.make_household(7, 45, 12, 234)
    hh = households.find_or_issue(db, code, "kl")
    if hh.status != "active":
        households.activate(db, hh, {"lat": 9.9905, "lon": 76.2290, "accuracy_m": 9, "sticker_status": "on_wall",
                                     "head_name": "[DEMO] Household head", "phone": "9000000001",
                                     "house_name": "[DEMO] House"}, "demo")
    bottle = ids.make_bottle(26, 123)
    households.link_bottle(db, hh, bottle, "this_house", "manual", "demo", "open_well")
    if not db.query(LabResult).filter_by(sample_id=bottle).first():
        upsert_lab(db, bottle, "nio_lab", positive=True, ecoli_cfu=8.0, coliform_cfu=30.0, tested_on=date.today())
    db.commit()


def main(demo=False):
    if demo and config.ENVIRONMENT == "production":
        sys.exit("Refusing to add demo rows to a production database.")
    init_db()
    from app import models
    if hasattr(models, "upgrade_schema"):
        models.upgrade_schema(engine)
    db = SessionLocal()
    try:
        added, updated = seed_tips(db)
        print(f"Health tips: {added} added, {updated} updated.")
        if demo:
            print("Demo content:", seed_demo(db))
    finally:
        db.close()


if __name__ == "__main__":
    main(demo="--demo" in sys.argv)
