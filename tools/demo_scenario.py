"""Edavanakkad DEMO / TRAINING scenario: a realistic, fully invented dataset for the partner demo site.

    python -m tools.seed_demo --reset --scenario edavanakkad      # what the docker `demo` profile runs every night

Everything goes through the real code paths: the API (FastAPI TestClient against app.main, with each stakeholder's
own token, so role checks apply), the ODK ingesters (`sync_odk.ingest`) for phone forms, and service functions where
no endpoint exists (weather rows, the brain refresh). Fixed random seed: the same data every night.

People, phone numbers (90000xxxxx), ASHAs, results and reports are INVENTED. Ward names are the real 2025 names of
Edavanakkad Grama Panchayat (G07036); coordinates are spread plausibly along the Vypin strip. No real ASHA name or
phone number from the panchayat website is used.

Stakeholder logins get a 12-character password derived from OBS_DEMO_PASSWORD_SEED (stable across the nightly
re-seed). The list is written to OBS_DEMO_CREDENTIALS_FILE (default /tmp/demo-logins.txt) and printed.
Refuses to run when OBS_ENVIRONMENT=production.
"""
import re
import csv
import hashlib
import hmac
import io
import os
import random
import sys
import time
import uuid
from datetime import date, datetime, timedelta

from app import config, ids

SEED = 20261213
LSGD, DISTRICT, LSGI_NO = "G07036", 7, 36
CAMP = "C-07-261213-1"
CAMP_DAY = date(2026, 12, 13)          # the real planned camp date (fixed; an upcoming event until then, past after)
SAMPLING_OFFSETS = (6, 5, 4)          # water bottles collected 6, 5 and 4 days before the seed date


def sampling_days(seed_day: date) -> tuple:
    """The three field days, relative to the seed date, so the demo always shows lab results."""
    return tuple(seed_day - timedelta(days=d) for d in SAMPLING_OFFSETS)


def lab_tested_on(collected: date, seed_day: date) -> date:
    """NIO lab result date: 3 days before the seed date for the first two field days, 2 days before for the last."""
    return seed_day - timedelta(days=3 if collected <= seed_day - timedelta(days=5) else 2)


def camp_is_past(seed_day: date) -> bool:
    return seed_day > CAMP_DAY
HOUSES_PER_WARD = 15
TRY_REGISTER_WARDS = (11, 14)          # demo ASHAs' wards: issued stickers left unregistered for the registration flow
TRY_REGISTER_PER_WARD = 6
# 2025 ward names, numbered 1-16 (laid out north -> south along the strip for the demo)
WARDS = ["Kadappuram", "Mayabazar", "Chathangad", "FHC", "Panchayath", "Thamaravattom", "High School", "Aniyil",
         "Market Road", "Moorippadam", "Church", "Nethaji", "Village", "Vachakkal West", "Illathupady West",
         "Kannuppillakkettu"]
LOW_LYING = {6, 10, 14, 16}           # canal-side / low-lying wards: more contamination
SEA_SIDE = {1, 2, 13}                 # closest to the sea: saltier water
CLUSTER_WARD = 14                     # small diarrhoea cluster
SHOWCASE_WARD, SHOWCASE_HOUSE = 11, 7
SHOWCASE = ids.make_household(DISTRICT, LSGI_NO, SHOWCASE_WARD, SHOWCASE_HOUSE)
SHOWCASE_PHONE = "9000000001"
SHOWCASE_PASSCODE = "VYPN2K26"        # fixed (printed on the shared demo QR card); the other demo homes: seed-derived
FLATS_WARD = 9                        # Market Road: a block of four flats sharing one sump
LAT_N, LAT_S, LON_SEA, LON_BACKWATER = 10.105, 10.075, 76.200, 76.225

# Real ASHA names from the panchayat website are never used. Only short SHA-256 fingerprints of
# "first last" (lower-case) are kept here, so the public repo carries no real names; tests check against them.
REAL_ASHA_NAME_HASHES = frozenset({
    "2cb9754b73701bdc", "23d70e150e13161a", "596537e4147ab0bc", "4bc51039346a51e0", "016751876e09fe27",
    "4c0ed332c3fac322", "2cd3923c1f3a9395", "b37a3b8b6e3a2707", "aae26fd0b2f80482", "46ae18d3eda8c49b",
    "e4e2b6ce0912e6e1", "da9e674b11e106dc", "c0793388cc17911c", "ebcd6fd17a6b423c", "9ef16a8eb8c5352d"})


def contains_real_asha_name(text):
    """True if any two consecutive words in text match a real ASHA name fingerprint."""
    import hashlib
    words = re.findall(r"[A-Za-z]+", text or "")
    for a, b in zip(words, words[1:]):
        if hashlib.sha256(f"{a} {b}".lower().encode()).hexdigest()[:16] in REAL_ASHA_NAME_HASHES:
            return True
    return False


# invented names (mixed communities); first names of the real ASHA list are left out on purpose
F_FIRST = ["Lakshmi", "Sarojini", "Ambika", "Geetha", "Radha", "Usha", "Sreedevi", "Kamala", "Ponnamma", "Annamma",
           "Aleyamma", "Mariamma", "Philomina", "Rosamma", "Elsy", "Treesa", "Celine", "Khadeeja", "Fathima", "Zainaba",
           "Ayisha", "Safiya", "Nafeesa", "Remya", "Divya", "Anitha", "Reshma", "Jisha", "Soumya", "Neethu"]
M_FIRST = ["Rajan", "Suresh", "Gopalan", "Vasu", "Sasidharan", "Ramesh", "Unnikrishnan", "Mohanan", "Prakash",
           "Ajayan", "Joseph", "Thomas", "George", "Varghese", "Antony", "Xavier", "Peter", "Sebastian", "Abdul Rahman",
           "Basheer", "Hamza", "Ashraf", "Moidu", "Ismail", "Biju", "Shaji", "Anil", "Sunil", "Jomon", "Nizar"]
SECOND = ["K. R.", "P. V.", "M. K.", "Chandran", "Kuttan", "Joseph", "Varghese", "Antony", "Mathew", "Paul",
          "Rahman", "Koya", "Haji", "Pillai", "Menon", "Das", "Babu", "Kumar", "Thampi", "Francis"]
HOUSE_NAMES = ["Puthenpurackal", "Kollamparambil", "Thekkedath", "Vadakkumpuram", "Kunnath", "Pallathu", "Chirayil",
               "Kattiparambil", "Valiyaveettil", "Manjaly", "Puthiyaveedu", "Panakkal", "Kizhakkethil", "Thayyil",
               "Edappully", "Arackal", "Kalarickal", "Mundackal", "Cheriyathu", "Poovathingal"]
ASHA_NAMES = ["Sreeja Pradeep", "Ambily Suresh", "Deepthi Manoj", "Rejani Sasi", "Smitha Jose", "Jincy Thomas",
              "Nisha Anil", "Rasiya Hameed", "Sabitha Rajan", "Lissy Paul", "Mini Gopi", "Saritha Vinod",
              "Haseena Kabeer", "Prasanna Mohan", "Shiny Xavier", "Valsala Kumari", "Beena Sajeev", "Jolly Antony"]

# Answer shares learned from CSIR-NIO's household survey export (aggregate shares only; no row copied).
# field -> [(option names (multi-select joined by space), weight)]
NIO_WEIGHTS = {
    "grandparents": [("yes", 27), ("no", 12)],
    "safe_water_access": [("yes", 35), ("no", 4)],
    "drinking_source": [("municipal", 35), ("bottled", 3), ("municipal bottled", 1)],
    "other_water_source": [("municipal", 36), ("municipal open_well", 3)],
    "water_sufficient": [("daily", 36), ("always", 3)],
    "supply_hours": [("lt6", 20), ("h6_12", 13), ("dk", 4), ("h12_18", 2)],
    "water_storage": [("overhead", 26), ("overhead sump", 7), ("sump", 3), ("no_storage", 2)],
    "tank_cleaning": [("half_yearly", 21), ("necessary", 8), ("annually", 8)],
    "test_frequency": [("never_tested", 30), ("rarely", 6), ("annually", 2), ("necessary", 1)],
    "test_type": [("turbidity", 5)],
    "drinking_treatment": [("boiling", 29), ("filtering", 6), ("none", 4)],
    "water_acceptable": [("yes", 13), ("colour", 13), ("taste", 9), ("smell", 3)],
    "problem_frequency": [("rarely", 17), ("never", 9), ("seasons", 8), ("frequently", 5)],
    "open_defecation": [("no", 33), ("children", 3), ("fisherman", 2), ("old", 1)],
    "od_distance": [("close", 5)],
    "od_frequency": [("flooded", 3), ("regularly", 2)],
    "has_toilet": [("yes", 39)],
    "toilet_location": [("bedroom", 15), ("outside", 10), ("independent", 5), ("bedroom outside", 5),
                        ("bedroom independent", 3)],
    "toilet_cleaning": [("weekly", 32), ("twice_week", 4), ("twice_month", 2), ("daily", 1)],
    "toilet_disinfectant": [("yes", 39)],
    "child_stools": [("toilet", 10), ("diaper", 6)],
    "septic_type": [("three", 35), ("single", 4)],
    "septic_make": [("ready", 20), ("indigenous", 18)],
    "septic_distance": [("gt10", 22), ("gt5", 16)],
    "house_flooded": [("monsoon", 27), ("never", 5), ("tides", 4), ("heavy", 2), ("often", 1)],
    "septic_flooded": [("monsoon", 26), ("never", 8), ("tides", 3), ("often", 1), ("heavy", 1)],
    "septic_emptying": [("rarely", 20), ("annually", 17), ("never", 2)],
    "garbage": [("yard", 26), ("designated", 11), ("elsewhere", 2)],
    "nonbio_waste": [("service", 39)],
    "grey_water": [("open", 19), ("sewer", 17), ("open_drain", 2)],
    "handwash_soap": [("yes", 39)],
    "stagnant_water": [("flooding", 16), ("no", 13), ("yes", 10)],
    "mosquito_control": [("smoking", 24), ("natural", 7), ("screens", 5), ("no", 2)],
    "disease_incidence": [("never", 17), ("yearly", 12), ("rarely", 9), ("monthly", 1)],
    "disease_treatment": [("doctor", 36), ("home", 3)],
    "disease_age_groups": [("adult_f", 6), ("adult_m adult_f", 5), ("adult_m", 3), ("children", 3), ("old", 3),
                           ("children old", 2)],
    "days_lost": [("lt5", 16), ("d5_10", 7), ("d10_30", 1)],
}
ADULTS_W = [(2, 6), (3, 11), (4, 15), (5, 5), (6, 2)]
CHILD_W = [(0, 16), (1, 12), (2, 7), (3, 2)]

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"      # no 0 O o 1 I l i
PASS_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"                          # household passcodes (ext_passcode)

# Stakeholder logins: username, full name, role, sites ("*" = all; ward member / ASHA scoped below)
STAKEHOLDERS = [
    ("nio.scientist1", "Dr. Demo Scientist One (CSIR-NIO)", "scientist", "*", "NIO team"),
    ("nio.scientist2", "Dr. Demo Scientist Two (CSIR-NIO)", "scientist", "*", "NIO team"),
    ("nio.lab1", "Demo Lab Technician (CSIR-NIO lab)", "lab", "*", "NIO team (laboratory)"),
    ("asha.ward11", "Sreelekha Mohandas (demo ASHA, ward 11 Church)", "asha", "*", "ASHA"),
    ("asha.ward14", "Rincy Paulose (demo ASHA, ward 14 Vachakkal West)", "asha", "*", "ASHA"),
    ("ward.member11", "Demo ward member, ward 11 Church", "ward", "ED11", "Ward member"),
    ("ward.member14", "Demo ward member, ward 14 Vachakkal West", "ward", "ED14", "Ward member"),
    ("dmo", "Demo District Medical Officer (Health), Ernakulam", "dso", "*", "DMO (district view)"),
    ("dso", "Demo District Surveillance Officer, Ernakulam", "dso", "*", "DSO"),
    ("mo.fhc", "Dr. Demo Medical Officer, FHC Edavanakkad", "mo", "*", "MO, FHC Edavanakkad"),
    ("jphn.fhc", "Demo JPHN, FHC Edavanakkad", "jphn", "*", "JPHN"),
    ("magics.coord1", "Demo MAGICS coordinator 1", "coordinator", "*", "MAGICS team"),
    ("magics.coord2", "Demo MAGICS coordinator 2", "coordinator", "*", "MAGICS team"),
    ("magics.coord3", "Demo MAGICS coordinator 3", "coordinator", "*", "MAGICS team"),
    ("magics.admin", "Demo MAGICS administrator", "admin", "*", "MAGICS team (admin)"),
    ("magics.helpdesk", "Demo MAGICS help desk (query management)", "coordinator", "*", "MAGICS query management team"),
    ("ima.doctor1", "Dr. Demo Physician One (IMA)", "doctor", "*", "IMA team"),
    ("ima.doctor2", "Dr. Demo Physician Two (IMA)", "doctor", "*", "IMA team"),
    ("ida.dentist1", "Dr. Demo Dentist (IDA)", "doctor", "*", "IDA (dental) team"),
    ("medcol.fap1", "Demo Medical College FAP team", "medcol", "*", "Medical college FAP"),
    ("asha.demo", "Demo ASHA for training (ward 11 Church)", "asha", "*", "ASHA / field staff (training)"),
    ("nio.demo", "CSIR-NIO demo login (training)", "scientist", "*", "NIO team (training)"),
]
DEMO_ASHA_WARDS = {"asha.ward11": 11, "asha.ward14": 14, "asha.demo": 11}
# Simple fixed passwords for the two shared training logins (printed on the WhatsApp training card). Demo only.
FIXED_PASSWORDS = {"asha.demo": "ashademo26", "nio.demo": "niodemo2026"}


# ------------------------------------------------------------------ deterministic secrets

def password_seed() -> str:
    return os.environ.get("OBS_DEMO_PASSWORD_SEED") or "demo-password-seed-not-set"


def _derive(label: str, alphabet: str, n: int, seed: str | None = None) -> str:
    key = (seed or password_seed()).encode()
    out, counter = [], 0
    while len(out) < n:
        block = hmac.new(key, f"{label}#{counter}".encode(), hashlib.sha256).digest()
        for b in block:
            if b < 256 - (256 % len(alphabet)):          # no modulo bias
                out.append(alphabet[b % len(alphabet)])
                if len(out) == n:
                    break
        counter += 1
    return "".join(out)


def demo_password(username: str, seed: str | None = None) -> str:
    """12 characters, no ambiguous ones, with at least one digit; the same every night for the same seed."""
    if username in FIXED_PASSWORDS:
        return FIXED_PASSWORDS[username]
    pw = _derive("login:" + username, ALPHABET, 12, seed)
    if not any(c.isdigit() for c in pw):
        pw = pw[:11] + _derive("digit:" + username, "23456789", 1, seed)
    return pw


def demo_passcode(hh_id: str, seed: str | None = None) -> str:
    if hh_id == SHOWCASE:
        return SHOWCASE_PASSCODE
    return _derive("passcode:" + hh_id, PASS_ALPHABET, 8, seed)


# ------------------------------------------------------------------ small helpers

def wchoice(rnd, pairs):
    total = sum(w for _, w in pairs)
    x = rnd.uniform(0, total)
    for v, w in pairs:
        x -= w
        if x <= 0:
            return v
    return pairs[-1][0]


def csv_text(header, rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def odk_sub(**fields) -> dict:
    return {"__id": f"uuid:{uuid.uuid4()}", "__system": {"submissionDate": datetime.utcnow().isoformat() + "Z",
                                                        "reviewState": None, "submitterName": "demo-phone"}, **fields}


class Ctx:
    """The running scenario: client, tokens, random source and what has been built so far."""

    def __init__(self, client, rnd):
        self.c, self.rnd = client, rnd
        self.tok = {}
        self.ward_ids = {}            # ward no -> geo_ward.id
        self.houses = {}              # hh code -> dict(ward, lat, lon, status, members [...], phone, ...)
        self.bottles = []
        self.bottle_of = {}           # bottle -> (hh code or None, ward, day, source kind)
        self.counts = {}
        self.today = date.today()
        self.sampling_days = sampling_days(self.today)

    def H(self, user):
        if user not in self.tok:
            from app.db import SessionLocal
            from app.models import User
            from app.security import make_token
            db = SessionLocal()
            try:
                self.tok[user] = {"Authorization": f"Bearer {make_token(db.get(User, user))}"}
            finally:
                db.close()
        return self.tok[user]

    def ok(self, r, what):
        if r.status_code >= 400:
            raise RuntimeError(f"{what}: HTTP {r.status_code} {r.text[:400]}")
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else r

    def get(self, user, url):
        return self.ok(self.c.get(url, headers=self.H(user)), url)

    def post(self, user, url, json=None):
        return self.ok(self.c.post(url, headers=self.H(user), json=json), url)

    def upload(self, user, url, text, name="f.csv"):
        return self.ok(self.c.post(url, headers=self.H(user), files={"file": (name, text.encode("utf-8"), "text/csv")}),
                       url)


# ------------------------------------------------------------------ steps

def step_users(ctx):
    """Bootstrap the MAGICS admin, then create every other stakeholder through the admin API."""
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password
    db = SessionLocal()
    u, name, role, sites, _ = STAKEHOLDERS[[s[0] for s in STAKEHOLDERS].index("magics.admin")]
    db.merge(User(username=u, full_name=name, role=role, sites=sites, password_hash=hash_password(demo_password(u)),
                  active=True, failed_logins=0))
    db.commit()
    db.close()
    for u, name, role, sites, _ in STAKEHOLDERS:
        if u == "magics.admin" or u in DEMO_ASHA_WARDS:
            continue
        ctx.post("magics.admin", "/api/admin/users", {"username": u, "full_name": name, "role": role, "sites": sites,
                                                      "password": demo_password(u)})


def step_geography(ctx):
    from app.db import SessionLocal
    from app.onboarding_core import seed_edavanakkad
    db = SessionLocal()
    out = seed_edavanakkad(db)
    db.close()
    lsgi_id = out["lsgi_id"]
    ctx.lsgi_id = lsgi_id
    rows = []
    for n, name in enumerate(WARDS, start=1):
        lat = LAT_N - (n - 0.5) * (LAT_N - LAT_S) / len(WARDS)
        rows.append([f"ED{n:02d}", f"Edavanakkad ward {n} {name}", "ward", f"{lat:.5f}", "76.2120"])
    ctx.upload("magics.admin", "/api/import/sites", csv_text(["name", "label", "site_type", "lat", "lon"], rows))
    ctx.upload("magics.coord1", f"/api/onboarding/lsgi/{lsgi_id}/wards/upload",
               csv_text(["ward_no", "ward_name_en", "site_code"],
                        [[n, name, f"ED{n:02d}"] for n, name in enumerate(WARDS, start=1)]))
    lsgis = ctx.get("magics.coord1", "/api/onboarding/lsgi")["lsgis"]
    eda = next(l for l in lsgis if l["lsgd_code"] == LSGD)
    for w in eda["wards"]:
        ctx.ward_ids[int(w["ward_no"])] = w["id"]
    # the FHC as every ward's health centre (number invented), and the camp on every ward's events list
    from app.models import WardContact, WardEvent
    db = SessionLocal()
    for n, wid in ctx.ward_ids.items():
        db.merge(WardContact(ward_id=wid, phc_name="FHC Edavanakkad (demo number)", phc_phone="0484 000 0000",
                             asha_public_ok=False))
        db.add(WardEvent(ward_id=wid, event_date=CAMP_DAY, title_en="Free health camp (Vypin health camp), 9 am-2 pm",
                         title_ml="സൗജന്യ ആരോഗ്യ ക്യാമ്പ് (വൈപ്പിൻ ഹെൽത്ത് ക്യാമ്പ്), രാവിലെ 9 - ഉച്ചയ്ക്ക് 2",
                         venue="SP Sabha LP School, Edavanakkad"))
    db.commit()
    db.close()
    from tools.seed_public_content import seed_tips
    db = SessionLocal()
    seed_tips(db)
    db.close()


def step_ashas(ctx):
    """Fictional ASHAs: one primary per ward + 2 backups through the roster upload; the two demo ASHA logins are the
    primary ASHAs of wards 11 and 14 (made like roster accounts, without the one-time password)."""
    rows = []
    names = iter(ASHA_NAMES)
    for n in range(1, 17):
        if n in DEMO_ASHA_WARDS.values():
            continue
        rows.append([LSGD, n, next(names), f"90000100{n:02d}", "primary"])
    rows.append([LSGD, 14, next(names), "9000010101", "backup"])
    rows.append([LSGD, 10, next(names), "9000010102", "backup"])
    out = ctx.upload("magics.coord1", "/api/onboarding/asha/upload",
                     csv_text(["lsgd_code", "ward_no", "asha_name", "asha_phone", "role"], rows))
    assert not out["errors"], out["errors"]
    ctx.counts["ashas_roster"] = out["accounts_created"]
    from app.db import SessionLocal
    from app.models import User, WardContact
    from app.onboarding_geo import refresh_user_sites, sync_ward_contact
    from app.onboarding_models import AshaProfile, AshaWard
    from app.security import hash_password
    db = SessionLocal()
    for u, wno in DEMO_ASHA_WARDS.items():
        name = next(s[1] for s in STAKEHOLDERS if s[0] == u)
        db.merge(User(username=u, full_name=name.split(" (")[0], role="asha", sites="NOSITE",
                      password_hash=hash_password(demo_password(u)), active=True, failed_logins=0))
        db.merge(AshaProfile(username=u, phone=f"90000100{wno:02d}", must_change_password=False, created_by="demo"))
        db.add(AshaWard(username=u, ward_id=ctx.ward_ids[wno], role="primary"))
        db.flush()
        refresh_user_sites(db, u)
    for wno in (11, 14, 3):                                 # the ward ASHA's number on the public page
        wc = db.get(WardContact, ctx.ward_ids[wno])
        wc.asha_public_ok = True
        sync_ward_contact(db, ctx.ward_ids[wno])
    db.commit()
    db.close()


def step_weather(ctx):
    """Rain series: 21 days back, 5 ahead. A heavy-rain and high-tide spell 5-6 days ago (the cluster's backdrop)."""
    from app.db import SessionLocal
    from app.models import Weather
    db = SessionLocal()
    r = random.Random(SEED + 1)
    for i in range(-21, 6):
        day = ctx.today + timedelta(days=i)
        rain = max(0.0, r.gauss(6, 5))
        if i in (-6, -5):
            rain = 74.0 if i == -6 else 58.0
        tide = 1.36 if i in (-6, -5) else round(r.uniform(0.7, 1.1), 2)
        db.merge(Weather(day=day, rain_mm=round(rain, 1), temp_max=round(r.uniform(30.2, 32.4), 1),
                         rh_mean=round(r.uniform(72, 86)), tide_max_m=tide))
    db.commit()
    db.close()


def _place(rnd, ward, low=None):
    """A point inside the ward's band of the strip; lon from near the sea (west) to the backwater (east)."""
    band = (LAT_N - LAT_S) / len(WARDS)
    lat = LAT_N - (ward - 1) * band - rnd.uniform(0.08, 0.92) * band
    if ward in SEA_SIDE:
        lon = rnd.uniform(76.2025, 76.2110)
    elif ward in LOW_LYING:
        lon = rnd.uniform(76.2120, 76.2230)
    else:
        lon = rnd.uniform(76.2040, 76.2210)
    return round(lat, 6), round(lon, 6)


def _person(rnd, sex=None, age=None):
    sex = sex or rnd.choice(["m", "f"])
    first = rnd.choice(M_FIRST if sex == "m" else F_FIRST)
    return f"{first} {rnd.choice(SECOND)}", sex, age


def _members(rnd, n_adults, n_children):
    """Ageing coastal household: ~20% of people 60+."""
    out = []
    head_age = rnd.randint(60, 84) if rnd.random() < 0.24 else rnd.randint(30, 59)
    name, sex, _ = _person(rnd, "m" if rnd.random() < 0.7 else "f")
    out.append({"name": name, "sex": sex, "age": head_age, "relation": "head"})
    spouse_sex = "f" if sex == "m" else "m"
    if n_adults >= 2:
        out.append({"name": _person(rnd, spouse_sex)[0], "sex": spouse_sex,
                    "age": max(19, head_age + rnd.randint(-8, 2)), "relation": "spouse"})
    for _ in range(max(0, n_adults - 2)):
        if head_age >= 50 and rnd.random() < 0.8:
            age = rnd.randint(22, head_age - 22)
            rel = "child"
        else:
            age, rel = (rnd.randint(62, 88), "parent") if rnd.random() < 0.55 else (rnd.randint(18, 30), "child")
        s = rnd.choice(["m", "f"])
        out.append({"name": _person(rnd, s)[0], "sex": s, "age": age, "relation": rel})
    for _ in range(n_children):
        s = rnd.choice(["m", "f"])
        out.append({"name": _person(rnd, s)[0], "sex": s, "age": rnd.randint(1, 17), "relation": "child"})
    return out


def step_households(ctx):
    """Batches per ward (15 stickers each), then the plan for each house: sampled on a field day (NIO survey form,
    full or add-on only), tagged by the ASHA, office-entered from paper (no location), or not visited yet."""
    rnd = ctx.rnd
    for n in range(1, 17):
        ctx.post("magics.coord1", "/api/households/batches",
                 {"district": "07", "lsgi_no": "036", "ward_no": n, "count": HOUSES_PER_WARD})
    # a few stickers issued but not registered yet, for trying "Register this house" as asha.ward11 / asha.ward14
    ctx.try_register = []
    for n in TRY_REGISTER_WARDS:
        r = ctx.post("magics.coord1", "/api/households/batches",
                     {"district": "07", "lsgi_no": "036", "ward_no": n, "count": TRY_REGISTER_PER_WARD,
                      "note": "demo: issued, not registered (try Register this house)"})
        ctx.try_register += [(ids.make_household(DISTRICT, LSGI_NO, n, hno), n)
                             for hno in range(r["start_house"], r["end_house"] + 1)]
    b = ctx.post("magics.coord1", "/api/bottles/batches", {"count": 150, "year2": 26})
    first_serial = ids.parse_bottle(b["first"])["serial"]
    ctx.bottle_pool = [ids.make_bottle(26, int(first_serial) + i) for i in range(150)]
    phone_no = 20000
    for n in range(1, 17):
        for h in range(1, HOUSES_PER_WARD + 1):
            code = ids.make_household(DISTRICT, LSGI_NO, n, h)
            lat, lon = _place(rnd, n)
            x = rnd.random()
            if code == SHOWCASE:
                plan = "sampled_full"
            elif n == FLATS_WARD and h in (1, 2, 3, 4):
                plan = "flat"
            elif x < (0.62 if n in (SHOWCASE_WARD, CLUSTER_WARD) else 0.46):
                plan = "sampled_full" if rnd.random() < 0.52 else "sampled_addon"
            elif x < 0.80:
                plan = "tagged"
            elif x < 0.86:
                plan = "office"                 # paper form typed in the office: location pending
            elif x < 0.89:
                plan = "tagged_noloc"           # activated without a GPS fix: location pending
            else:
                plan = "not_visited"
            adults, kids = wchoice(rnd, ADULTS_W), wchoice(rnd, CHILD_W)
            phone_no += 1
            ctx.houses[code] = {"ward": n, "house": h, "lat": lat, "lon": lon, "plan": plan,
                                "members": _members(rnd, adults, kids), "adults": adults, "kids": kids,
                                "phone": f"90000{phone_no:05d}", "house_name": rnd.choice(HOUSE_NAMES),
                                "wa": rnd.random() < 0.55}
    for code, hs in ctx.houses.items():           # older members who will come to the camp register there first
        for mbr in hs["members"][1:]:
            if mbr["age"] >= 40 and rnd.random() < 0.22:
                mbr["camp"] = True
    sh = ctx.houses[SHOWCASE]
    sh.update(phone=SHOWCASE_PHONE, house_name="Kattiparambil", wa=True, adults=4, kids=1, members=[
        {"name": "Joseph Varghese", "sex": "m", "age": 71, "relation": "head"},
        {"name": "Annamma Joseph", "sex": "f", "age": 67, "relation": "spouse", "camp": True},
        {"name": "Jomon Joseph", "sex": "m", "age": 42, "relation": "child"},
        {"name": "Reshma Jomon", "sex": "f", "age": 37, "relation": "child-in-law"},
        {"name": "Alan Jomon", "sex": "m", "age": 9, "relation": "grandchild"}])


def _survey_answers(rnd, house, ward) -> dict:
    a = {"adults_home": house["adults"], "children_home": house["kids"],
         "children_u10": min(house["kids"], wchoice(rnd, [(0, 20), (1, 12), (2, 5)]))}
    for field, pairs in NIO_WEIGHTS.items():
        a[field] = wchoice(rnd, pairs)
    if ward in LOW_LYING:
        a["house_flooded"] = wchoice(rnd, [("tides", 4), ("monsoon", 5), ("often", 2)])
        a["stagnant_water"] = wchoice(rnd, [("yes", 5), ("flooding", 4), ("no", 1)])
    if ward in SEA_SIDE:
        a["water_acceptable"] = wchoice(rnd, [("taste", 6), ("yes", 3), ("colour", 1)])
    if a["test_frequency"] == "never_tested":
        a.pop("test_type")
    if a["open_defecation"] == "no":
        a.pop("od_distance"), a.pop("od_frequency")
    if "no_storage" in a["water_storage"]:
        a.pop("tank_cleaning")
    if not a["children_u10"]:                    # asked only when there is a child under 10
        a.pop("child_stools")
    a["toilet_count"] = wchoice(rnd, [(1, 17), (2, 18), (3, 4)])
    if a["disease_incidence"] == "never":
        for k in ("disease_treatment", "disease_age_groups", "days_lost"):
            a.pop(k)
    return a


def _bottle(ctx, code, ward, day, kind):
    b = ctx.bottle_pool.pop(0)
    ctx.bottles.append(b)
    ctx.bottle_of[b] = (code, ward, day, kind)
    return b


def step_field_days(ctx):
    """4-6 days before the seed date: the NIO team and MAGICS volunteers fill the combined household survey on their phones (ODK
    `obs_household_survey`): full NIO survey for about half, add-on questions only for the rest; a bottle per
    house; the flats' shared sump; paper forms typed in the office later (no location)."""
    from app import sync_odk
    from app.db import SessionLocal
    rnd = ctx.rnd
    db = SessionLocal()
    collectors = ["Demo NIO field team A", "Demo NIO field team B", "Demo MAGICS volunteer"]
    full = addon = 0
    for code, hs in ctx.houses.items():
        if hs["plan"] not in ("sampled_full", "sampled_addon", "office"):
            continue
        ward = hs["ward"]
        day = ctx.sampling_days[(ward - 1) * 3 // 16]
        on_site = hs["plan"] != "office"
        kind = rnd.choice(["piped", "piped", "piped", "sump", "open_well"]) if ward not in SEA_SIDE else \
            rnd.choice(["piped", "open_well", "open_well", "borewell"])
        if code == SHOWCASE:
            kind = "open_well"
        bottle = _bottle(ctx, code, ward, day, kind)
        m = hs["members"]
        ill = rnd.random() < (0.16 if ward in LOW_LYING else 0.07)
        acc = round(rnd.uniform(4, 14), 1)
        f = {"today": day.isoformat(), "collected_on": day.isoformat(), "collector": rnd.choice(collectors),
             "entry_mode": "on_site" if on_site else "office", "hh_code": code, "consent": "yes",
             "form_scope": "full" if hs["plan"] == "sampled_full" or (hs["plan"] == "office" and rnd.random() < 0.5)
             else "addon_only", "sample_taken": "yes",
             "sticker_status": "on_wall" if on_site else None,
             "head_name": m[0]["name"], "phone": hs["phone"], "house_name": hs["house_name"],
             "wa_opt": "same" if hs["wa"] else "none",
             "bottles": [{"bottle_code": bottle, "scope": "this_house", "source_kind": kind}],
             "members_total": len(m), "n_under5": sum(1 for x in m if x["age"] < 5),
             "n_over60": sum(1 for x in m if x["age"] >= 60), "households_sharing": 1,
             "sampled_source_kind": kind, "ill_2wk": "yes" if ill else "no"}
        if ill:
            n_ill = rnd.choice([1, 1, 2])
            f.update(ill_count=n_ill, ill_symptoms=rnd.choice(["diarrhoea", "diarrhoea vomiting", "fever", "diarrhoea fever"]),
                     workdays_lost=rnd.choice([0, 1, 2, 3, 5]), schooldays_lost=rnd.choice([0, 0, 1, 2]))
        if on_site:
            f["loc"] = f"{hs['lat']} {hs['lon']} 2.0 {acc}"
            f["loc_accuracy_m"] = str(acc)
            f["end"] = f"{day.isoformat()}T{rnd.randint(9, 15):02d}:{rnd.randint(0, 59):02d}:00.000+05:30"
        if f["form_scope"] == "full":
            f.update({k: v for k, v in _survey_answers(rnd, hs, ward).items()})
            full += 1
        else:
            addon += 1
        sync_odk.ingest(db, "obs_household_survey", odk_sub(**f))
        db.commit()
        hs["status"] = "active"
    # the flats: four homes, one sump, one bottle (shared source) through the staff app
    flats = [c for c, hs in ctx.houses.items() if hs["plan"] == "flat"]
    day = ctx.sampling_days[1]
    for i, code in enumerate(flats):
        hs = ctx.houses[code]
        ctx.post("asha.ward11" if hs["ward"] == 11 else "magics.coord2", f"/api/hh/{code}/activate",
                 {"lat": 10.08872 + i * 0.00001, "lon": 76.21541, "accuracy_m": 7, "sticker_status": "inside_door",
                  "flat_no": f"{i + 1}A", "premises_id": "EDV-FLATS-01", "head_name": hs["members"][0]["name"],
                  "phone": hs["phone"], "house_name": "Sea Breeze Apartments (demo)"})
        hs["lat"], hs["lon"] = 10.08872 + i * 0.00001, 76.21541
    sump = _bottle(ctx, flats[0], FLATS_WARD, day, "sump")
    for code in flats:
        ctx.post("magics.coord2", f"/api/hh/{code}/samples", {"bottle_code": sump, "method": "scan", "scope": "shared",
                                                             "source_kind": "sump", "collected_on": day.isoformat()})
    ctx.flats = flats
    # two public taps sampled by the NIO team (water-sample form, not linked to one home)
    for wno in (6, 13):
        tap = _bottle(ctx, None, wno, ctx.sampling_days[2], "public_tap")
        lat, lon = _place(rnd, wno)
        ctx.tap_points = getattr(ctx, "tap_points", {})
        ctx.tap_points[tap] = (lat, lon)
    # field readings (TDS, temperature, Aquadip) through the NIO water-sample form, for every bottle
    for b, (code, ward, day, kind) in ctx.bottle_of.items():
        lat, lon = (ctx.houses[code]["lat"], ctx.houses[code]["lon"]) if code else ctx.tap_points[b]
        sea = max(0.0, 1 - (lon - LON_SEA) / (LON_BACKWATER - LON_SEA))       # 1 at the beach, 0 at the backwater
        base = 260 if kind == "piped" else 520
        tds = int(max(90, rnd.gauss(base + 1300 * sea ** 2 * (1.6 if ward in SEA_SIDE else 1.0), 90)))
        ctx.bottle_of[b] = (code, ward, day, kind, tds)
        sync_odk.ingest(db, "obs_water_sample", odk_sub(
            camp={"camp_site": f"ED{ward:02d}", "role": "nio"}, today=day.isoformat(),
            point_type="household" if code else "public", hh_id=code or "",
            sample={"sample_id": b, "source": kind, "taken_at": "source", "gps": {"type": "Point", "coordinates": [lon, lat, 0]}},
            field={"tds": tds, "water_temp": round(rnd.uniform(27.5, 30.5), 1),
                   "rain_48h": "no", "flooded_7d": "yes" if ward in LOW_LYING and rnd.random() < 0.3 else "no"},
            aq={"aquadip": "", "to_lab": "yes"}))
        db.commit()
    db.close()
    ctx.counts.update(surveys_full=full, surveys_addon_only=addon, bottles=len(ctx.bottles))


def step_tagging(ctx):
    """ASHAs tag the other homes with the staff app (GPS), some without a fix; members are added to the homes."""
    rnd = ctx.rnd
    for code, hs in ctx.houses.items():
        user = "asha.ward11" if hs["ward"] == 11 else "asha.ward14" if hs["ward"] == 14 else "magics.coord2"
        if hs["plan"] in ("tagged", "tagged_noloc"):
            body = {"sticker_status": "on_wall", "head_name": hs["members"][0]["name"], "phone": hs["phone"],
                    "house_name": hs["house_name"]}
            if hs["wa"]:
                body["whatsapp"] = hs["phone"]
            if hs["plan"] == "tagged":
                body.update(lat=hs["lat"], lon=hs["lon"], accuracy_m=round(rnd.uniform(4, 18), 1))
            ctx.post(user, f"/api/hh/{code}/activate", body)
            hs["status"] = "active"
        if hs["plan"] == "flat":
            hs["status"] = "active"
        if hs.get("status") != "active":
            continue
        for mbr in hs["members"]:
            if mbr.get("camp"):
                continue                       # added by the camp registration (linked by the house number)
            if hs["plan"] != "not_visited" and (code == SHOWCASE or rnd.random() < 0.85):
                r = ctx.post(user, f"/api/hh/{code}/members", {"name": mbr["name"], "age": mbr["age"],
                                                                "sex": mbr["sex"], "relation": mbr["relation"]})
                mbr["person_id"] = r["person_id"]
    ctx.counts["households_active"] = sum(1 for h in ctx.houses.values() if h.get("status") == "active")


def step_nio_export(ctx):
    """CSIR-NIO's own survey export (Google Form layout, Sample ID = bottle code), for the add-on-only homes and a
    few full ones (those become 'duplicate of MAGICS full survey'), plus two rows typed without a Sample ID."""
    from app import nio_schema
    rnd = ctx.rnd
    rows = []
    t0 = datetime(2026, 1, 1, 9, 0, 0)                                  # only the time of day is used
    k = 0
    for b, (code, ward, day, kind, tds) in ctx.bottle_of.items():
        if not code:
            continue
        hs = ctx.houses[code]
        if hs["plan"] not in ("sampled_addon", "sampled_full") or (hs["plan"] == "sampled_full" and rnd.random() > 0.15):
            continue
        k += 1
        ans = _survey_answers(rnd, hs, ward)
        jitter = 0.0009 if rnd.random() < 0.05 else 0.00006          # a few points 80-100 m off: location conflict
        lat, lon = hs["lat"] + rnd.uniform(-jitter, jitter), hs["lon"] + rnd.uniform(-jitter, jitter)
        ts = datetime.combine(day, t0.time()) + timedelta(minutes=7 * k)
        rows.append(_nio_row(nio_schema, ts, b, day, lat, lon, ans))
    for i in range(2):                                                   # no Sample ID typed: GPS proposal / unmatched
        code = next(c for c, hs in ctx.houses.items() if hs["plan"] == "tagged" and hs["ward"] == 4 + i * 8)
        hs = ctx.houses[code]
        ans = _survey_answers(rnd, hs, hs["ward"])
        ts = datetime.combine(ctx.sampling_days[0], t0.time()) + timedelta(hours=6, minutes=i)
        lat = hs["lat"] + (0.00008 if i == 0 else 0.02)
        rows.append(_nio_row(nio_schema, ts, "", ctx.sampling_days[0], lat, hs["lon"], ans))
    out = ctx.upload("nio.scientist1", "/api/import/nio", csv_text(nio_schema.EXPORT_HEADERS, rows), "nio_export.csv")
    ctx.counts["nio_records"] = out["inserted"]
    ctx.counts["nio_matched"] = out["matched"]


def _nio_row(nio_schema, ts, bottle, day, lat, lon, ans):
    row = {"Timestamp": ts.strftime("%d/%m/%Y %H:%M:%S"), "Score": "", "Sample ID": ids.display_bottle(bottle) if bottle else "",
           "Date": day.strftime("%d/%m/%Y"), "Latitude": f"{lat:.6f}", "Longitude": f"{lon:.6f}",
           "Microbiology samples": "Microbiology"}
    for q in nio_schema.QUESTIONS:
        v = ans.get(q.field)
        if v is None:
            row[q.header] = ""
        elif q.kind == "integer":
            row[q.header] = "Nil" if (q.nil_zero and v == 0) else v
        elif q.kind == "select_multiple":
            row[q.header] = ", ".join(q.label_of(x) for x in str(v).split())
        else:
            row[q.header] = q.label_of(str(v))
    return [row.get(h, "") for h in nio_schema.EXPORT_HEADERS]


def step_lab(ctx):
    """NIO lab results with W codes: coliform ~35% (more in low-lying wards), E. coli ~15%; a few still awaited."""
    rnd = ctx.rnd
    rows = []
    for b, (code, ward, day, kind, tds) in ctx.bottle_of.items():
        if rnd.random() < 0.08 and code != SHOWCASE:
            continue                                        # result awaited
        p_coli = 0.52 if ward in LOW_LYING else 0.17
        if kind in ("open_well", "sump", "public_tap"):
            p_coli += 0.10
        coli = rnd.random() < p_coli
        ecoli = coli and rnd.random() < (0.35 if ward in LOW_LYING else 0.25)
        if code == SHOWCASE:
            coli, ecoli = True, False
        if code and ctx.houses[code]["ward"] == CLUSTER_WARD and ctx.houses[code]["house"] <= 6:
            coli, ecoli = True, True
        coliform_cfu = rnd.randint(12, 420) if coli else rnd.randint(0, 2)
        ecoli_cfu = rnd.randint(2, 160) if ecoli else 0
        if code == SHOWCASE:
            coliform_cfu, ecoli_cfu = 86, 0
        vib = "detected" if ecoli and rnd.random() < 0.15 else "not_detected"
        rows.append([b, "nio_lab", "pos" if coli else "neg", ecoli_cfu, coliform_cfu, vib, "",
                     lab_tested_on(day, ctx.today).isoformat()])
    out = ctx.upload("nio.scientist2", "/api/import/lab",
                     csv_text(["sample_id", "method", "result", "ecoli_cfu", "coliform_cfu", "vibrio", "amr_note",
                               "tested_on"], rows), "nio_lab_results.csv")
    ctx.counts["lab_results"] = out["imported"]
    ctx.counts["coliform_positive"] = sum(1 for r in rows if r[2] == "pos")
    ctx.counts["ecoli_positive"] = sum(1 for r in rows if r[3] > 0)


def step_passcodes(ctx):
    """Passcodes for every active home, by ward (the ASHA or coordinator prints the cards). Five demo homes get a
    passcode derived from the demo seed instead, so partners can try the household page."""
    for n in range(1, 17):
        user = "asha.ward11" if n == 11 else "asha.ward14" if n == 14 else "magics.coord1"
        codes = [c for c, hs in ctx.houses.items() if hs["ward"] == n and hs.get("status") == "active"]
        r = ctx.post(user, "/api/passcodes/batch", {"codes": codes})
        ctx.counts["passcodes"] = ctx.counts.get("passcodes", 0) + len(r["issued"])
    from app.db import SessionLocal
    from app.ext_passcode import HouseholdPasscode, hash_code
    picks = [SHOWCASE]
    for wno, plan in ((CLUSTER_WARD, "sampled_full"), (3, "tagged"), (FLATS_WARD, "flat"), (8, "sampled_addon")):
        picks.append(next(c for c, hs in ctx.houses.items() if hs["ward"] == wno and hs["plan"] == plan
                          and c not in picks and hs["house"] > (6 if wno == CLUSTER_WARD else 0)))
    db = SessionLocal()
    ctx.demo_homes = []
    for code in picks:
        plain = demo_passcode(code)
        row = db.get(HouseholdPasscode, code)
        row.code_hash, row.created_by = hash_code(code, plain), "demo-seed"
        ctx.demo_homes.append((code, plain, ctx.houses[code]["phone"], ctx.houses[code]["ward"]))
    db.commit()
    db.close()


def step_camp(ctx):
    """13 Dec camp: ~180 OPs registered (about 40% linked to homes by the 7-digit house number), all ten counters
    imported from the tick sheets, referrals feeding the follow-up list."""
    from app.station_spec import columns
    rnd = random.Random(SEED + 13)
    ops = []
    op = 0
    # members marked for the camp (showcase) and a sample of active homes' older members
    linked_people = []
    for code, hs in ctx.houses.items():
        if hs.get("status") != "active":
            continue
        for mbr in hs["members"]:
            if mbr.get("camp") or (not mbr.get("person_id") and mbr["age"] >= 35 and rnd.random() < 0.3):
                linked_people.append((code, mbr))
    rnd.shuffle(linked_people)
    linked_people = [x for x in linked_people if x[0] == SHOWCASE] + [x for x in linked_people if x[0] != SHOWCASE][:75]
    for code, mbr in linked_people:
        op += 1
        ops.append({"op": op, "name": mbr["name"], "age": mbr["age"], "sex": mbr["sex"],
                    "phone": ctx.houses[code]["phone"], "hh": code[-7:], "ward": ctx.houses[code]["ward"], "code": code})
        mbr["op"] = op
    while op < 182:
        op += 1
        age = wchoice(rnd, [(rnd.randint(18, 39), 2), (rnd.randint(40, 59), 4), (rnd.randint(60, 89), 5),
                            (rnd.randint(3, 17), 1)])
        name, sex, _ = _person(rnd)
        ops.append({"op": op, "name": name, "age": age, "sex": sex, "phone": f"90000{30000 + op:05d}", "hh": "",
                    "ward": rnd.randint(1, 16), "code": None})
    reg = [[CAMP, o["op"], o["name"], o["age"], o["sex"], o["phone"], "", o["hh"], o["ward"], ""] for o in ops]
    out = ctx.upload("ima.doctor1", f"/api/camp/{CAMP}/import/registration",
                     csv_text(["camp_id", "op_no", "name", "age", "sex", "phone", "whatsapp", "hh_code", "ward_no",
                               "remarks"], reg), "registration.csv")
    assert not out["errors"], out["errors"][:3]
    ctx.counts["camp_registered"] = out["inserted"]
    ctx.counts["camp_linked_to_home"] = sum(1 for o in ops if o["hh"])
    rows = {k: [] for k in ("vitals", "ecg", "eye", "dental", "ent", "hearing", "genmed", "derm", "fall", "dementia")}
    sheet = {k: [1, 0] for k in rows}

    def add(key, o, vals):
        s = sheet[key]
        s[1] += 1
        if s[1] > 25:
            s[0], s[1] = s[0] + 1, 1
        base = {"camp_id": CAMP, "op_no": o["op"], "sheet_no": s[0], "row_no": s[1]}
        ref = __import__("app.station_spec", fromlist=["STATIONS"]).STATIONS[key]["refer"]
        if o["code"] == SHOWCASE and ref and key != "eye":
            vals[ref] = 0                       # the showcase story: one referral (cataract)
        rows[key].append([{**base, **vals}.get(c, "") for c in columns(key)])

    for o in ops:
        a = o["age"]
        showcase = o["code"] == SHOWCASE
        htn = a >= 40 and rnd.random() < 0.35 + (0.1 if a >= 60 else 0)
        dm = a >= 40 and rnd.random() < 0.20
        if a >= 18:
            sbp = int(rnd.gauss(152 if htn else 122 + 0.3 * (a - 30), 12))
            dbp = int(min(sbp - 25, rnd.gauss(94 if htn else 78, 7)))
            h = rnd.gauss(162 if o["sex"] == "m" else 151, 6)
            add("vitals", o, {"sbp": sbp, "dbp": dbp, "pulse": rnd.randint(62, 98), "spo2": rnd.randint(94, 99),
                              "temp_c": round(rnd.uniform(36.3, 37.2), 1), "weight_kg": round(rnd.gauss(62, 10), 1),
                              "height_cm": round(h, 1), "rbs": max(62, int(rnd.gauss(232 if dm else 118, 30))),
                              "hb": round(rnd.gauss(12.8 if o["sex"] == "m" else 11.6, 1.1), 1)})
        else:
            add("vitals", o, {"pulse": rnd.randint(78, 110), "temp_c": round(rnd.uniform(36.4, 37.0), 1),
                              "weight_kg": round(max(12, rnd.gauss(8 + 2.6 * a, 4)), 1), "height_cm": round(80 + 5.5 * a, 1)})
        if a >= 40 and rnd.random() < 0.6:
            abn = rnd.random() < 0.08
            add("ecg", o, {"ecg_done": 1, "ecg_result": "abnormal" if abn else "normal", "ecg_refer": 1 if abn else 0})
        if a >= 40 or showcase:
            cat = (a >= 60 and rnd.random() < 0.42) or showcase
            side = "both" if showcase else rnd.choice(["r", "l", "both"])
            add("eye", o, {"va_r": rnd.choice(["6/9", "6/12", "6/18", "6/36"] if cat else ["6/6", "6/9", "6/12"]),
                           "va_l": rnd.choice(["6/9", "6/12", "6/24", "6/60"] if cat else ["6/6", "6/9"]),
                           "cataract": side if cat else "none",
                           "retinopathy": "suspect" if dm and rnd.random() < 0.2 else rnd.choice(["none", "not_examined"]),
                           "glaucoma_suspect": 1 if rnd.random() < 0.04 else 0, "spectacles_advised": 1 if rnd.random() < 0.4 else 0,
                           "eye_refer": 1 if cat and (showcase or rnd.random() < 0.45) else 0})
        if rnd.random() < 0.5:
            caries = rnd.randint(0, 6)
            perio = rnd.choice(["healthy", "gingivitis", "periodontitis"])
            add("dental", o, {"caries_n": caries, "missing_n": rnd.randint(0, 3) + (a // 15 if a >= 50 else 0),
                              "periodontal": perio, "oral_lesion": 1 if rnd.random() < 0.03 else 0,
                              "dental_refer": 1 if (caries >= 4 or perio == "periodontitis") and rnd.random() < 0.4 else 0})
        if rnd.random() < 0.3:
            wax = rnd.random() < 0.3
            add("ent", o, {"ear_wax": 1 if wax else 0, "ear_discharge": 1 if rnd.random() < 0.05 else 0,
                           "nasal": 1 if rnd.random() < 0.1 else 0, "throat": 1 if rnd.random() < 0.08 else 0,
                           "ent_refer": 1 if rnd.random() < 0.08 else 0})
        if a >= 60 and rnd.random() < 0.7:
            imp = rnd.random() < 0.28
            add("hearing", o, {"hearing_r": "impaired" if imp else "normal", "hearing_l": "impaired" if imp and rnd.random() < 0.7 else "normal",
                               "hearing_aid_advised": 1 if imp else 0, "hearing_refer": 1 if imp and rnd.random() < 0.3 else 0})
        if a >= 18:
            add("genmed", o, {"htn": 1 if htn else 0, "dm": 1 if dm else 0, "copd_asthma": 1 if rnd.random() < 0.06 else 0,
                              "cad": 1 if a >= 50 and rnd.random() < 0.06 else 0, "ckd": 1 if rnd.random() < 0.02 else 0,
                              "anaemia": 1 if rnd.random() < 0.1 else 0, "thyroid": 1 if rnd.random() < 0.06 else 0,
                              "arthritis": 1 if a >= 50 and rnd.random() < 0.3 else 0, "epilepsy": 0,
                              "mental_health": 1 if rnd.random() < 0.03 else 0,
                              "genmed_refer": 1 if (htn and dm and rnd.random() < 0.6) or (htn and rnd.random() < 0.12) else 0})
        if rnd.random() < 0.2:
            add("derm", o, {"fungal": 1 if rnd.random() < 0.5 else 0, "scabies": 1 if rnd.random() < 0.1 else 0,
                            "eczema": 1 if rnd.random() < 0.2 else 0, "psoriasis": 0, "leprosy_suspect": 0,
                            "derm_refer": 1 if rnd.random() < 0.1 else 0})
        if a >= 60:
            falls = wchoice(rnd, [(0, 6), (1, 3), (2, 2), (3, 1)])
            tug = round(rnd.gauss(10 + 0.1 * (a - 60) + 1.2 * falls, 2.2), 1)
            risk = "high" if tug >= 16 or falls >= 3 or (falls == 2 and tug >= 13) else \
                "moderate" if tug >= 12.5 or falls >= 1 else "low"
            add("fall", o, {"falls_12m": falls, "tug_seconds": max(5, tug), "fear_of_falling": 1 if falls else 0,
                            "fall_risk": risk, "fall_refer": 1 if risk == "high" else 0})
        if a >= 65:
            mc = wchoice(rnd, [(5, 4), (4, 4), (3, 3), (2, 1), (1, 0.3)])
            add("dementia", o, {"minicog": mc, "cognitive_concern": 1 if mc <= 2 else 0,
                                "dementia_refer": 1 if mc <= 2 and rnd.random() < 0.7 else 0})
    for key, data in rows.items():
        user = "ida.dentist1" if key == "dental" else "ima.doctor2" if key in ("eye", "ent", "hearing", "derm") else "ima.doctor1"
        out = ctx.upload(user, f"/api/camp/{CAMP}/import/station/{key}", csv_text(columns(key), data), f"station_{key}.csv")
        assert not out["errors"], (key, out["errors"][:3])
    s = ctx.get("ima.doctor1", f"/api/camp/{CAMP}/summary")
    ctx.counts["camp_station_records"] = sum(len(v) for v in rows.values())
    ctx.counts["camp_referred"] = len(s.get("referred_ops") or [])
    ctx.camp_ops = ops


def step_epidemic(ctx):
    """A small diarrhoea cluster in low-lying ward 14 (Vachakkal West): ASHA reports from the phone, verified by the
    ward ASHA; one more case reported by a family from the QR page (waiting for verification); the weekly ranking
    run; the AI-drafted response waiting for the MO's approval; day-3 follow-ups partly done."""
    from app import idsp, public, sync_odk
    from app.db import SessionLocal
    rnd = random.Random(SEED + 14)
    for pb_user in ("mo.fhc", "dso"):
        latest = {}
        for pb in ctx.get(pb_user, "/api/epidemic/playbooks"):
            latest.setdefault(pb["key"], pb)
        for pb in latest.values():
            ctx.post(pb_user, f"/api/epidemic/playbooks/{pb['id']}/approve")
    houses = [c for c, hs in ctx.houses.items() if hs["ward"] == CLUSTER_WARD and hs.get("status") == "active"]
    cluster = sorted(houses)[:6]
    db = SessionLocal()
    for i, code in enumerate(cluster[:5]):
        hs = ctx.houses[code]
        mbr = next((m for m in hs["members"] if m.get("person_id")), None)
        day = ctx.today - timedelta(days=5 - i)
        ill = rnd.randint(1, 3)
        act = "child" if mbr and mbr["age"] < 5 else "student" if mbr and mbr["age"] < 18 else "fishing"
        sync_odk.ingest(db, "obs_report_diarrhoea", odk_sub(
            today=day.isoformat(), role="asha", hh_id=code, camp_site=f"ED{CLUSTER_WARD:02d}",
            consent_named="yes" if mbr else "no", in_list_eff="yes", person_id=(mbr or {}).get("person_id", ""),
            p_age=(mbr or {}).get("age"), p_sex=(mbr or {}).get("sex"),
            impact={"onset": (day - timedelta(days=1)).isoformat(), "still_ill": "no", "days_ill": ill,
                    "activity": act, "work_days": ill if act == "fishing" else None,
                    "school_days": ill if act == "student" else None, "carer_days": rnd.choice([0, 1]),
                    "care": rnd.choice(["govt", "govt", "pharmacy"]), "cost_rs": rnd.choice([0, 50, 200])},
            dd={"stools_day": rnd.randint(4, 8), "blood": "no", "vomiting": rnd.choice(["yes", "no"]),
                "dehyd": rnd.choice(["none", "none", "some"])}, condition="diarrhoea", danger="no"))
    db.commit()
    idsp.capture_signals(db)
    from app import epidemic_response
    epidemic_response.on_new_report(db)
    db.commit()
    db.close()
    due = ctx.get("asha.ward14", "/api/epidemic/followups/due?days_ahead=7")["rows"]
    verify = sorted([x for x in due if x["kind"] == "verify" and x["hh_id"] in cluster], key=lambda x: x["hh_id"])
    for x in verify[:4]:
        ctx.post("asha.ward14", f"/api/epidemic/verify/{x['id']}", {"outcome": "confirmed",
                                                                    "note": "Seen at home; ORS given; boil-water advice"})
    # Form S by the JPHN for one more case (verified at entry)
    db = SessionLocal()
    code = cluster[4]
    hs = ctx.houses[code]
    sync_odk.ingest(db, idsp.FORM_ID, odk_sub(
        today=(ctx.today - timedelta(days=2)).isoformat(), role="jphn", report_type="case", hh_id=code,
        camp_site=f"ED{CLUSTER_WARD:02d}", consent_named="no", in_list_eff="yes", person_id="", p_age=34, p_sex="f",
        syndrome="lws", outcome="home", water_src="piped", sample_taken="no", dehydration="some",
        onset=(ctx.today - timedelta(days=3)).isoformat(), days_ill=2, activity="daily_wage", work_days=2,
        carer_days=0, care="govt", gps={"type": "Point", "coordinates": [hs["lon"], hs["lat"], 0]}))
    db.commit()
    db.close()
    # a family reports from the QR page after logging in with phone + passcode: waits for verification
    from app.ext_passcode import HouseholdPasscode, hash_code
    qr_house = cluster[5]
    db = SessionLocal()
    row = db.get(HouseholdPasscode, qr_house)
    plain = demo_passcode(qr_house)
    if row is None:
        row = HouseholdPasscode(hh_id=qr_house)
        db.add(row)
    row.code_hash = hash_code(qr_house, plain)
    db.commit()
    db.close()
    public.reset_limits()
    tok = ctx.c.post(f"/api/public/h/{qr_house}/passcode",
                     json={"passcode": plain, "phone": ctx.houses[qr_house]["phone"]})
    ctx.ok(tok, "household passcode login")
    hh_auth = {"Authorization": f"Bearer {tok.json()['token']}"}
    extra = ctx.c.get(f"/api/public/h/{qr_house}/me/extra", headers=hh_auth)
    ctx.ok(extra, "household members")
    refs = [m["ref"] for m in extra.json()["members"] if m.get("ref")][:2]
    # the structured report: two members ticked, loose stools and vomiting since yesterday, no doctor yet
    r = ctx.c.post(f"/api/public/h/{qr_house}/report-illness", headers=hh_auth,
                   json={"persons": [{"member": x} for x in refs] or [{"age_group": "15_59", "sex": "f"}],
                         "symptoms": ["diarrhoea", "vomiting"], "onset": "yesterday", "danger": [], "care": "none",
                         "workdays_lost": 1, "lang": "ml"})
    ctx.ok(r, "public illness report")
    public.reset_limits()
    # day-3 follow-up done for two verified cases
    rows = ctx.get("asha.ward14", "/api/epidemic/followups/due?days_ahead=7")["rows"]
    for x in [r for r in rows if r["kind"] == "followup" and r.get("day") == 3][:2]:
        ctx.post("asha.ward14", f"/api/epidemic/followups/{x['id']}", {"outcome": "recovered", "days_ill": 3,
                                                                     "work_days": 2, "school_days": 0, "care": "govt"})
    # weekly ranking now (coordinator presses "Run now"); the response is drafted and waits for the MO
    r = ctx.post("magics.coord1", "/api/epidemic/risk/run")
    ctx.counts["epidemic_responses_drafted"] = len(r.get("responses_from_risk") or [])
    risk = ctx.get("mo.fhc", "/api/epidemic/risk")["rows"]
    ctx.counts["cluster_ward_level"] = next((x["level"] for x in risk if x["unit"] == f"W{ctx.ward_ids[CLUSTER_WARD]}"
                                             and x["disease"] == "add"), "none")
    ctx.cluster = cluster


def step_tb_and_programmes(ctx):
    """Three people with cough for 2 weeks or more (Form S by ASHAs / JPHN), screening runs for all programmes,
    one presumptive TB patient accepted and referred to the sputum centre (health-system steps stay with the MO)."""
    from app import idsp, sync_odk
    from app.db import SessionLocal
    rnd = random.Random(SEED + 20)
    db = SessionLocal()
    picks = []
    for wno in (2, 11, 15):
        code = next(c for c, hs in ctx.houses.items() if hs["ward"] == wno and hs.get("status") == "active"
                    and any(m.get("person_id") and m["age"] >= 30 for m in hs["members"]) and c != SHOWCASE)
        mbr = next(m for m in ctx.houses[code]["members"] if m.get("person_id") and m["age"] >= 30)
        picks.append((code, mbr))
        sync_odk.ingest(db, idsp.FORM_ID, odk_sub(
            today=(ctx.today - timedelta(days=rnd.randint(3, 10))).isoformat(), role="asha", report_type="case",
            hh_id=code, camp_site=f"ED{wno:02d}", consent_named="yes", in_list_eff="yes", person_id=mbr["person_id"],
            p_age=mbr["age"], p_sex=mbr["sex"], syndrome="cough_fever_2w" if wno == 11 else "cough_2w", outcome="home",
            water_src="piped", sample_taken="no", onset=(ctx.today - timedelta(days=20)).isoformat(), days_ill=20,
            activity="fishing", work_days=6, carer_days=0, care="pharmacy"))
    db.commit()
    db.close()
    ctx.post("magics.admin", "/api/brain/refresh", {})          # screening rules read the brain's observations
    ctx.post("mo.fhc", "/api/programmes/ntep/facilities", {"key": "dmc_edv", "name": "DMC, FHC Edavanakkad (demo)",
                                                           "facility_type": "dmc", "area": "Edavanakkad"})
    out = ctx.post("magics.coord1", "/api/programmes/run")
    ctx.counts["programme_candidates_new"] = {k: v.get("new") for k, v in out["programmes"].items() if isinstance(v, dict)}
    cands = ctx.get("asha.ward11", "/api/programmes/ntep/candidates")["candidates"]
    if cands:
        cid = cands[0]["id"]
        e = ctx.post("asha.ward11", f"/api/programmes/ntep/candidates/{cid}/accept", {})["enrolment_id"]
        url = f"/api/programmes/ntep/enrolments/{e}/transition"
        ctx.post("asha.ward11", url, {"to_state": "presumptive", "note": "Cough 3 weeks, evening fever"})
        ctx.post("asha.ward11", url, {"to_state": "referred", "facility": "dmc_edv", "note": "Sputum to DMC"})
        ctx.counts["tb_enrolment"] = "referred"


def step_queries(ctx):
    """About 25 household questions and reports in varied states; the showcase home has one answered question and
    one open one. The help desk assigns and replies through the inbox API."""
    from app import ext_queries as xq
    from app.db import SessionLocal
    rnd = random.Random(SEED + 25)
    db = SessionLocal()
    now = datetime.utcnow()
    active = [c for c, hs in ctx.houses.items() if hs.get("status") == "active" and c != SHOWCASE]
    items = [
        ("question", "water", None, "Our water report says coliform found. Is it safe to bathe the baby with this water?", True),
        ("question", "water", None, "When will the second water test be done in our ward?", False),
        ("question", "health", None, "My mother was referred for cataract at the camp. Where should we go and is it free?", True),
        ("question", "health", None, "Can I get my BP checked again after the camp? The doctor said it was high.", True),
        ("question", "services", None, "Our ASHA is on leave. Who should we contact for the follow-up visit?", False),
        ("question", "schemes", None, "How do we apply for the old age pension for my father (78)?", True),
        ("question", "schemes", None, "Is there any help for fishermen's families during the monsoon ban?", False),
        ("question", "other", None, "The QR sticker fell off our door. Can we get a new one?", True),
        ("question", "water", None, "The water has a salty taste since last week. Should we stop drinking it?", False),
        ("question", "health", None, "Is the camp open for children also?", True),
        ("incident", "water", "contamination", "Tap water is yellow and smells since yesterday near the church junction.", False),
        ("incident", "other", "mosquito", "Coconut shells and a tyre full of water behind the market; many mosquitoes.", True),
        ("incident", "other", "garbage", "Plastic waste dumped next to the canal bund.", False),
        ("incident", "other", "flooding", "Road and three compounds flooded after high tide; septic tanks overflowing.", False),
        ("incident", "other", "dead_animals", "Dead fish floating in the canal near the bridge.", True),
        ("incident", "water", "sewage", "Septic tank overflow from the neighbouring house into our well area.", False),
        ("incident", "other", "mosquito", "Stagnant water in the empty plot near the school.", False),
        ("symptom", "health", None, "Loose stools and vomiting in two children.", False),
        ("symptom", "health", None, "Fever and body pain after wading in floodwater.", True),
        ("symptom", "health", None, "Yellow eyes.", False),
        ("question", "health", None, "Where can we get the ECG report from the camp?", False),
        ("question", "water", None, "Can you test our well water also, not only the tap?", True),
    ]
    replies = {
        0: "Yes for bathing, but do not let the baby swallow it. Boil drinking water for one minute. Your ASHA will "
           "visit to chlorinate the tank, and a re-test is planned.",
        2: "Cataract surgery is free at the Taluk Hospital under the national programme. Your ASHA has the referral "
           "slip and will help you book a date.",
        3: "Yes. The FHC Edavanakkad checks BP every weekday morning. Bring the camp slip.",
        5: "Apply at the panchayat office with age proof and bank details. The ward member can help with the form.",
        7: "Yes. Your ASHA will bring a new sticker on her next visit; the code stays the same.",
        9: "Yes, children are welcome. The paediatric check is at the general medicine counter.",
        11: "Thank you. The JPHN team will visit for source reduction this week.",
        14: "Reported to the fisheries and health team. Please do not use the canal water.",
        18: "Your ASHA has been told and will visit today. Fever after wading needs a doctor at once: please go to "
            "the FHC and say you walked in floodwater.",
        21: "Yes. The NIO team will add your well on the next sampling day.",
    }
    staff = ["magics.helpdesk", "asha.ward11", "asha.ward14", "jphn.fhc", "mo.fhc"]
    made = 0
    for i, (kind, cat, inc, text, tied) in enumerate(items):
        code = rnd.choice(active)
        if i in (2, 3, 7, 11, 14) and rnd.random() < 0.6:
            code = rnd.choice([c for c in active if ctx.houses[c]["ward"] in (11, 14)])
        created = now - timedelta(days=rnd.randint(0, 9), hours=rnd.randint(0, 20))
        detail = _demo_detail(ctx, code, kind, text, tied, created.date()) if kind != "question" or i % 3 == 0 else None
        q = xq.create_query(db, code, kind=kind, category=cat, incident_type=inc, household=tied,
                            text=(xq.summary_text(detail) + " " + text).strip() if kind == "symptom" else text,
                            phone=None if tied else (ctx.houses[code]["phone"] if rnd.random() < 0.5 else None),
                            lang=rnd.choice(["ml", "ml", "en"]), created_at=created,
                            symptoms=detail["symptoms"] if kind == "symptom" else None, detail=detail,
                            danger=xq.report_danger(detail) if kind == "symptom" else False)
        db.commit()
        made += 1
        if i in replies or rnd.random() < 0.35:
            ward_user = "asha.ward11" if q.ward_id == ctx.ward_ids[11] else "asha.ward14" if q.ward_id == ctx.ward_ids[14] \
                else rnd.choice(["magics.helpdesk", "jphn.fhc", "mo.fhc"])
            ctx.post("magics.helpdesk", f"/api/helpdesk/items/{q.id}/assign", {"username": ward_user})
        if i in replies:
            ctx.post("magics.helpdesk" if rnd.random() < 0.6 else "magics.coord2", f"/api/helpdesk/items/{q.id}/reply",
                     {"text": replies[i], "status": "answered" if i % 4 else "closed"})
    # a danger-sign report from an anonymous visitor in ward 14 a few hours ago: a small child who cannot drink
    code14 = sorted(c for c in active if ctx.houses[c]["ward"] == CLUSTER_WARD)[-1]
    d = {"persons": [{"member": None, "age": None, "sex": "m", "age_group": "u5"}], "ill_count": 1,
         "symptoms": ["diarrhoea", "vomiting"], "other_text": None, "onset": "2_3d",
         "onset_date": (now.date() - timedelta(days=2)).isoformat(), "fever_days": None,
         "danger": ["not_drinking", "low_urine"], "care": "none", "care_where": None}
    qd = xq.create_query(db, code14, kind="symptom", category="health", household=False, symptoms=d["symptoms"],
                         text=xq.summary_text(d) + " Child (2 years) has loose stools since 2 days and is not drinking.",
                         phone=ctx.houses[code14]["phone"], lang="ml", created_at=now - timedelta(hours=3), detail=d,
                         danger=True)
    made += 1
    # the showcase home: an answered question and an open one (logged in)
    q1 = xq.create_query(db, SHOWCASE, kind="question", category="water", household=True, lang="en",
                         text="Our well water report says coliform bacteria were found. What should we do?",
                         created_at=now - timedelta(days=3))
    q2 = xq.create_query(db, SHOWCASE, kind="question", category="health", household=True, lang="ml",
                         text="Amma was referred to the eye hospital at the camp. Will the ASHA help us get a date?",
                         created_at=now - timedelta(hours=20))
    db.commit()
    db.close()
    ctx.post("magics.helpdesk", f"/api/helpdesk/items/{q1.id}/assign", {"username": "asha.ward11"})
    sday = ctx.bottle_of[next(b for b, v in ctx.bottle_of.items() if v[0] == SHOWCASE)][2]
    ctx.post("asha.ward11", f"/api/helpdesk/items/{q1.id}/reply", {"text": (
        f"Coliform bacteria were found in the well water sampled on {sday.day} {sday:%b} (no E. coli). Boil drinking water for one "
        "minute, keep it covered, and clean the well surround. I will visit on Monday to chlorinate the well, and the "
        "NIO team will re-test it. - Sreelekha (ASHA, ward 11)"), "status": "answered"})
    ctx.post("magics.helpdesk", f"/api/helpdesk/items/{q2.id}/assign", {"username": "asha.ward11"})
    ctx.post("magics.helpdesk", f"/api/helpdesk/items/{qd.id}/assign", {"username": "asha.ward14"})
    made += _danger_household_report(ctx)
    ctx.counts["helpdesk_items"] = made + 2 + 1      # + the QR illness report filed by public.report_illness


def _demo_detail(ctx, code, kind, text, tied, day) -> dict:
    """The structured detail of a seeded help-desk item (same shape as the QR page sends)."""
    if kind == "incident":
        return {"where": "nearby" if "neighbour" in text or "near" in text else "ward", "seen_on": day.isoformat(),
                "place": "Church junction" if "church" in text else None}
    if kind == "question":
        return {"reply_pref": "page" if tied else "call", "consent": True}
    mbrs = [m for m in ctx.houses[code]["members"] if m.get("person_id")]
    if "stools" in text:
        persons = [{"member": None, "age": None, "sex": "m", "age_group": "u5"},
                   {"member": None, "age": None, "sex": "f", "age_group": "5_14"}]
        sym, onset, fever, care = ["diarrhoea", "vomiting"], "yesterday", None, "none"
    elif "Fever" in text:
        m = mbrs[0] if tied and mbrs else None
        persons = [{"member": m["person_id"], "age": m["age"], "sex": m["sex"], "age_group": None} if m else
                   {"member": None, "age": None, "sex": "m", "age_group": "15_59"}]
        if m:
            from app.symptom_report import age_group_of
            persons[0]["age_group"] = age_group_of(m["age"])
        sym, onset, fever, care = ["fever", "body_ache", "red_eyes"], "2_3d", 3, "pharmacy"
    else:
        persons = [{"member": None, "age": None, "sex": "f", "age_group": "15_59"}]
        sym, onset, fever, care = ["jaundice"], "gt3d", None, "govt"
    off = {"today": 0, "yesterday": 1, "2_3d": 2, "gt3d": 4}[onset]
    return {"persons": persons, "ill_count": len(persons), "symptoms": sym, "other_text": None, "onset": onset,
            "onset_date": (day - timedelta(days=off)).isoformat(), "fever_days": fever, "danger": [], "care": care,
            "care_where": None}


def _danger_household_report(ctx) -> int:
    """A logged-in home in ward 11 reports a child and a grandmother with fever; the child is very drowsy (danger
    sign). Goes through the real endpoint: help-desk item at the top of the inbox and an URGENT verification task
    for the ward 11 ASHA."""
    from app import public
    from app.db import SessionLocal
    from app.ext_passcode import HouseholdPasscode, hash_code
    houses = sorted(c for c, hs in ctx.houses.items() if hs["ward"] == SHOWCASE_WARD and c != SHOWCASE
                    and hs.get("status") == "active" and any(m.get("person_id") and m["age"] < 15 for m in hs["members"])
                    and any(m.get("person_id") and m["age"] >= 60 for m in hs["members"]))
    if not houses:
        return 0
    code = houses[0]
    db = SessionLocal()
    row = db.get(HouseholdPasscode, code) or HouseholdPasscode(hh_id=code)
    row.code_hash = hash_code(code, demo_passcode(code))
    db.merge(row)
    db.commit()
    db.close()
    public.reset_limits()
    tok = ctx.c.post(f"/api/public/h/{code}/passcode", json={"passcode": demo_passcode(code), "phone": ctx.houses[code]["phone"]})
    ctx.ok(tok, "household passcode login (danger report)")
    auth = {"Authorization": f"Bearer {tok.json()['token']}"}
    members = ctx.c.get(f"/api/public/h/{code}/me/extra", headers=auth).json()["members"]
    child = next(m for m in members if m.get("ref") and m["age"] is not None and m["age"] < 15)
    elder = next(m for m in members if m.get("ref") and m["age"] is not None and m["age"] >= 60)
    r = ctx.c.post(f"/api/public/h/{code}/report-illness", headers=auth, json={
        "persons": [{"member": child["ref"]}, {"member": elder["ref"]}], "symptoms": ["fever", "body_ache", "vomiting"],
        "onset": "2_3d", "fever_days": 3, "danger": ["drowsy"], "care": "pharmacy", "lang": "ml"})
    ctx.ok(r, "danger-sign illness report")
    public.reset_limits()
    ctx.counts["danger_report"] = r.json()["ref"]
    return 1


def step_showcase_followups(ctx):
    """The showcase home's camp member is a household member; a visit task for the referral is due."""
    from app.db import SessionLocal
    from app.epidemic_models import EpiTask
    db = SessionLocal()
    db.merge(EpiTask(source_key=f"demo:showcase:eye:{SHOWCASE}", kind="followup", owner_role="asha",
                     ward_id=ctx.ward_ids[SHOWCASE_WARD], site_code=f"ED{SHOWCASE_WARD:02d}", hh_id=SHOWCASE, day=7,
                     title_en="Camp referral follow-up: cataract (eye hospital appointment)",
                     title_ml="ക്യാമ്പ് റഫറൽ ഫോളോ-അപ്പ്: തിമിരം (കണ്ണാശുപത്രി അപ്പോയിന്റ്മെന്റ്)",
                     due=CAMP_DAY + timedelta(days=7), status="open", priority=1))
    db.commit()
    db.close()


def step_brain(ctx):
    out = ctx.post("magics.admin", "/api/brain/refresh", {"run_models": True})
    ctx.counts["brain_observations"] = sum((v.get("inserted", 0) + v.get("updated", 0) + v.get("unchanged", 0))
                                           for v in (out.get("modules") or {}).values() if isinstance(v, dict))
    ctx.counts["brain_models"] = sorted((out.get("models") or {}).keys()) if isinstance(out.get("models"), dict) else out.get("models")


# ------------------------------------------------------------------ credentials and entry point

def credentials_text(ctx=None, seed=None) -> str:
    base = os.environ.get("OBS_DEMO_PUBLIC_URL") or config.PUBLIC_BASE_URL
    lines = ["DEMO / TRAINING site - invented data only. Do not enter real patient data.",
             f"Site: {base}    (passwords stay the same every night while OBS_DEMO_PASSWORD_SEED is unchanged)", "",
             f"{'username':<18} {'password':<14} {'role':<12} who", "-" * 78]
    for u, name, role, sites, who in STAKEHOLDERS:
        lines.append(f"{u:<18} {demo_password(u, seed):<14} {role:<12} {who}")
    lines += ["", "Household page logins (scan or open the link, tap Login, phone + passcode):"]
    homes = (ctx.demo_homes if ctx is not None and getattr(ctx, "demo_homes", None) else [])
    for code, plain, phone, ward in homes:
        tag = "  <- SHOWCASE home" if code == SHOWCASE else ""
        lines.append(f"  {base}/h/{code}   {ids.display_household(code)}  ward {ward:<2}  phone {phone}  "
                     f"passcode {plain[:4]}-{plain[4:]}{tag}")
    tries = getattr(ctx, "try_register", None) if ctx is not None else None
    if tries:
        lines += ["", "Try registering (issued stickers, not registered yet): sign in as the ward's ASHA, open the link,",
                  "tap 'Staff: open the staff page', then 'Register this house':"]
        for code, ward in tries:
            who = "asha.ward11" if ward == 11 else "asha.ward14" if ward == 14 else "magics.coord1"
            lines.append(f"  {base}/h/{code}   {ids.display_household(code)}  ward {ward:<2}  as {who}")
    lines += ["", "Query management team: log in as magics.helpdesk and open /queries."]
    return "\n".join(lines) + "\n"


def write_credentials(text: str) -> str:
    path = os.environ.get("OBS_DEMO_CREDENTIALS_FILE", "/tmp/demo-logins.txt")
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    return path


STEPS = [step_users, step_geography, step_ashas, step_weather, step_households, step_field_days, step_tagging,
         step_nio_export, step_lab, step_passcodes, step_camp, step_epidemic, step_tb_and_programmes, step_queries,
         step_showcase_followups, step_brain]


def run(reset: bool = True, quiet: bool = False, today: date | None = None) -> dict:
    """`today` = the seed date (default: the real date). Water dates are relative to it; the camp stays 13 Dec 2026."""
    if config.ENVIRONMENT == "production":
        sys.exit("Refusing to load the demo scenario into a production database (OBS_ENVIRONMENT=production).")
    t0 = time.monotonic()
    if not os.environ.get("OBS_DEMO_PASSWORD_SEED"):
        print("WARNING: OBS_DEMO_PASSWORD_SEED is not set: demo passwords are guessable. deploy/demo_on.sh sets one.",
              file=sys.stderr)
    from fastapi.testclient import TestClient

    from app import models, public
    from app.db import Base, engine, init_db
    from app.main import app
    from app import ext_queries
    if reset:
        Base.metadata.drop_all(engine)
    init_db()
    models.upgrade_schema(engine)
    public.reset_limits()
    ext_queries.reset_caps()
    ctx = Ctx(None, random.Random(SEED))
    if today is not None:
        ctx.today, ctx.sampling_days = today, sampling_days(today)
    timings = {}
    with TestClient(app, base_url="http://demo.local") as client:
        ctx.c = client
        for step in STEPS:
            s = time.monotonic()
            step(ctx)
            timings[step.__name__] = round(time.monotonic() - s, 2)
    public.reset_limits()
    ext_queries.reset_caps()
    ctx.counts["households"] = len(ctx.houses)
    ctx.counts["people_in_households"] = sum(len(h["members"]) for h in ctx.houses.values())
    ctx.counts["seed_date"] = ctx.today.isoformat()
    ctx.counts["water_collected"] = f"{ctx.sampling_days[0].isoformat()} to {ctx.sampling_days[-1].isoformat()}"
    ctx.counts["camp"] = "past" if camp_is_past(ctx.today) else "upcoming"
    ctx.counts["seconds"] = round(time.monotonic() - t0, 1)
    text = credentials_text(ctx)
    path = write_credentials(text)
    if not quiet:
        print(text)
        print(f"Credentials written to {path}")
        print("Scenario counts:", ctx.counts)
        print("Step timings (s):", timings)
    return {"counts": ctx.counts, "timings": timings, "credentials_file": path, "demo_homes": ctx.demo_homes,
            "showcase": SHOWCASE}
