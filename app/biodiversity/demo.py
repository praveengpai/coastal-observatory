"""Demo register: a separate, throw-away register filled with realistic sample data, so panchayats (LSGIs), schools
and funders can see how the register works before they start their own.

It is built once per app process by the SAME code paths as the real register (contributions, expert decisions,
direct expert entries, retire and merge), so its change history looks exactly like a real one. It never touches the
real database or the uploads folder: tables and pictures live in a temporary folder, rebuilt when the app
restarts. Every name of a person, school or expert is invented. Pictures are drawn illustrations, not photographs.
The API serves it for ?demo=1 and refuses every write.
"""
from __future__ import annotations

import base64
import io
import random
import tempfile
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ..db import Base
from . import core as B
from .tables import BdrArea, BdrAudit, BdrContribution, BdrExpert, BdrMedia, BdrRecord, BdrSpecies

_lock = threading.Lock()
_Session = None
_folder: Path | None = None
TABLES = [BdrArea.__table__, BdrSpecies.__table__, BdrRecord.__table__, BdrMedia.__table__, BdrContribution.__table__,
          BdrExpert.__table__, BdrAudit.__table__]
TRACK_EXAMPLES = {"DEMOANU2026": "approved", "DEMOASK2026": "needs_info", "DEMOWAIT2026": "pending"}


class _P:
    def __init__(self, username, role):
        self.username, self.role = username, role


VIEWER = _P("demo.viewer", "admin")       # what the read-only demo expert desk is shown as


def session():
    global _Session, _folder
    with _lock:
        if _Session is None:
            _folder = Path(tempfile.mkdtemp(prefix="bdr_demo_"))
            # a throw-away SQLite file per app process (requests arrive on several threads at once)
            eng = create_engine(f"sqlite:///{_folder / 'demo_register.db'}", connect_args={"check_same_thread": False})
            Base.metadata.create_all(eng, tables=TABLES)
            Sess = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
            db = Sess()
            try:
                _seed(db)
            finally:
                db.close()
            _Session = Sess
    return _Session()


# ------------------------------------------------------------------ drawn illustrations (no photographs)
PALETTE = {"plants": ((46, 125, 50), (200, 230, 201)), "fungi": ((121, 85, 72), (239, 235, 233)),
           "insects": ((230, 145, 30), (255, 243, 224)), "invertebrates": ((0, 121, 107), (224, 242, 241)),
           "vertebrates": ((21, 101, 192), (227, 242, 253))}


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                     # very old Pillow
        return ImageFont.load_default()


def _shape(d, group, cx, cy, s, ink):
    """A simple drawn silhouette for the group, so cards are recognisable at a glance."""
    if group in ("tree", "plant", "grass", "fern_moss"):
        d.line((cx, cy + s, cx, cy - s), fill=ink, width=max(3, s // 12))
        for i, k in enumerate((-0.6, -0.2, 0.2, 0.6)):
            y = cy + k * s
            side = -1 if i % 2 else 1
            d.ellipse((cx + side * s * 0.05 - (0 if side > 0 else s * 0.6), y - s * 0.15, cx + side * s * 0.05 + (s * 0.6 if side > 0 else 0), y + s * 0.15), fill=ink)
    elif group == "alga":
        for i in range(14):
            x, y = cx + random.uniform(-s, s), cy + random.uniform(-s, s)
            r = random.uniform(s * 0.05, s * 0.14)
            d.ellipse((x - r, y - r, x + r, y + r), outline=ink, width=3)
    elif group in ("butterfly_moth",):
        d.ellipse((cx - s, cy - s * 0.8, cx, cy + s * 0.1), fill=ink)
        d.ellipse((cx, cy - s * 0.8, cx + s, cy + s * 0.1), fill=ink)
        d.ellipse((cx - s * 0.7, cy, cx, cy + s * 0.7), fill=ink)
        d.ellipse((cx, cy, cx + s * 0.7, cy + s * 0.7), fill=ink)
        d.rectangle((cx - s * 0.06, cy - s * 0.7, cx + s * 0.06, cy + s * 0.8), fill=(30, 30, 30))
    elif group in ("dragonfly",):
        d.rectangle((cx - s * 0.05, cy - s * 0.6, cx + s * 0.05, cy + s), fill=ink)
        for dy in (-0.45, -0.2):
            d.ellipse((cx - s, cy + dy * s - s * 0.08, cx, cy + dy * s + s * 0.08), outline=ink, width=4)
            d.ellipse((cx, cy + dy * s - s * 0.08, cx + s, cy + dy * s + s * 0.08), outline=ink, width=4)
    elif group in ("beetle", "bee_wasp_ant", "insect_other", "spider"):
        legs = 8 if group == "spider" else 6
        for i in range(legs):
            a = -0.7 + 1.4 * (i // 2) / max(1, legs // 2 - 1)
            side = -1 if i % 2 else 1
            d.line((cx, cy + a * s * 0.5, cx + side * s * 0.9, cy + a * s * 0.9), fill=ink, width=4)
        d.ellipse((cx - s * 0.3, cy - s * 0.2, cx + s * 0.3, cy + s * 0.7), fill=ink)
        d.ellipse((cx - s * 0.2, cy - s * 0.55, cx + s * 0.2, cy - s * 0.15), fill=ink)
    elif group in ("crustacean",):
        d.ellipse((cx - s * 0.6, cy - s * 0.35, cx + s * 0.6, cy + s * 0.35), fill=ink)
        for side in (-1, 1):
            d.ellipse((cx + side * s * 0.75 - s * 0.2, cy - s * 0.75, cx + side * s * 0.75 + s * 0.2, cy - s * 0.4), fill=ink)
            for k in (-0.2, 0, 0.2):
                d.line((cx + side * s * 0.5, cy + k * s, cx + side * s, cy + k * s + s * 0.3), fill=ink, width=4)
    elif group in ("mollusc",):
        for r in (1.0, 0.7, 0.45, 0.2):
            d.ellipse((cx - s * r, cy - s * r, cx + s * r, cy + s * r), outline=ink, width=6)
    elif group in ("fish",):
        d.ellipse((cx - s, cy - s * 0.4, cx + s * 0.5, cy + s * 0.4), fill=ink)
        d.polygon([(cx + s * 0.4, cy), (cx + s, cy - s * 0.45), (cx + s, cy + s * 0.45)], fill=ink)
    elif group in ("bird",):
        d.ellipse((cx - s * 0.7, cy - s * 0.2, cx + s * 0.4, cy + s * 0.5), fill=ink)
        d.ellipse((cx + s * 0.15, cy - s * 0.55, cx + s * 0.55, cy - s * 0.15), fill=ink)
        d.polygon([(cx + s * 0.55, cy - s * 0.4), (cx + s * 0.9, cy - s * 0.33), (cx + s * 0.55, cy - s * 0.27)], fill=(240, 160, 30))
    else:   # amphibian, reptile, mammal, others
        d.ellipse((cx - s * 0.8, cy - s * 0.35, cx + s * 0.5, cy + s * 0.35), fill=ink)
        d.ellipse((cx + s * 0.3, cy - s * 0.5, cx + s * 0.85, cy), fill=ink)
        for x in (-0.5, 0.2):
            d.rectangle((cx + x * s, cy + s * 0.2, cx + x * s + s * 0.12, cy + s * 0.75), fill=ink)


def illustration(common: str, sci: str, group: str, variant: int = 0) -> str:
    from PIL import Image, ImageDraw
    random.seed(hash((sci, variant)) & 0xFFFF)
    cat = B.group_label(group)["cat"] or "plants"
    ink, bg = PALETTE.get(cat, PALETTE["plants"])
    im = Image.new("RGB", (1200, 900), bg)
    d = ImageDraw.Draw(im)
    for i in range(0, 900, 6):                                  # soft vertical gradient
        t = i / 900
        d.line((0, i, 1200, i), fill=tuple(int(bg[k] * (1 - 0.25 * t) + ink[k] * 0.12 * t) for k in range(3)))
    _shape(d, group, 600 + (variant * 40) % 120 - 60, 380, 230, ink)
    d.rectangle((0, 700, 1200, 900), fill=(255, 255, 255))
    d.text((40, 718), common, fill=(11, 37, 69), font=_font(54))
    d.text((40, 790), sci, fill=(80, 90, 100), font=_font(40))
    d.text((900, 30), "ILLUSTRATION · DEMO", fill=(11, 37, 69), font=_font(26))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return base64.b64encode(b.getvalue()).decode()


def herbarium_sheet(common: str, sci: str, acc: str, collector: str, when: str) -> str:
    from PIL import Image, ImageDraw
    random.seed(hash(acc) & 0xFFFF)
    im = Image.new("RGB", (1000, 1400), (238, 230, 205))
    d = ImageDraw.Draw(im)
    green = (70, 95, 50)
    d.line((500, 1050, 470, 200), fill=green, width=10)
    for i in range(9):
        y = 260 + i * 85
        side = -1 if i % 2 else 1
        x0 = 485 - (i * 3)
        d.ellipse((x0 if side > 0 else x0 - 260, y - 45, x0 + 260 if side > 0 else x0, y + 45), fill=green)
    d.rectangle((560, 1100, 960, 1360), fill=(255, 255, 250), outline=(60, 60, 60), width=3)
    f, fb = _font(24), _font(30)
    d.text((580, 1115), "OBSERVATORY HERBARIUM (DEMO)", fill=(20, 20, 20), font=f)
    d.text((580, 1160), sci, fill=(20, 20, 20), font=fb)
    d.text((580, 1205), common, fill=(40, 40, 40), font=f)
    d.text((580, 1245), "Acc. " + acc, fill=(40, 40, 40), font=f)
    d.text((580, 1280), "Coll. " + collector, fill=(40, 40, 40), font=f)
    d.text((580, 1315), when + "  Edavanakkad", fill=(40, 40, 40), font=f)
    d.text((40, 40), "SCANNED SHEET · DEMO", fill=(90, 80, 60), font=_font(30))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return base64.b64encode(b.getvalue()).decode()


# ------------------------------------------------------------------ the sample register
AREAS = [
    ("EDAVANAKKAD", "Edavanakkad Grama Panchayat (demo)", "എടവനക്കാട് ഗ്രാമപഞ്ചായത്ത് (ഡെമോ)", "panchayat", None),
    ("DEMO-W05", "Ward 5, canal side (demo)", "വാർഡ് 5 (ഡെമോ)", "ward", "EDAVANAKKAD"),
    ("DEMO-W12", "Ward 12, beach side (demo)", "വാർഡ് 12 (ഡെമോ)", "ward", "EDAVANAKKAD"),
    ("DEMO-GHSS", "Sample Government Higher Secondary School (demo)", "മാതൃകാ സർക്കാർ ഹയർ സെക്കൻഡറി സ്കൂൾ (ഡെമോ)", "school", "EDAVANAKKAD"),
    ("DEMO-UPS", "Sample Upper Primary School (demo)", "മാതൃകാ യു.പി. സ്കൂൾ (ഡെമോ)", "school", "EDAVANAKKAD"),
    ("DEMO-MANGROVE", "Backwater mangrove patch (demo)", "കണ്ടൽക്കാട് (ഡെമോ)", "wetland", "EDAVANAKKAD"),
    ("DEMO-BEACH", "Edavanakkad beach (demo)", "കടപ്പുറം (ഡെമോ)", "coast", "EDAVANAKKAD"),
]
EXPERTS = [
    ("demo.botanist", "Sample botanist, partner college", "tree plant grass fern_moss alga fungus"),
    ("demo.entomologist", "Sample entomologist, vector control unit", "butterfly_moth dragonfly beetle bee_wasp_ant insect_other spider"),
    ("demo.zoologist", "Sample zoologist, wildlife partner", "amphibian reptile bird mammal"),
    ("demo.marine", "Sample marine biologist, CSIR-NIO partner", "fish crustacean mollusc invertebrate_other alga"),
]
EXPERT_OF = {}
for _u, _t, _g in EXPERTS:
    for _k in _g.split():
        EXPERT_OF.setdefault(_k, _u)

# scientific name, authority, common name, Malayalam name, local names, group, family, IUCN, origin, sensitive,
# area, habitat, description, uses (traditional knowledge, experts only)
SPECIES = [
    ("Rhizophora mucronata", "Lam.", "Loop-root mangrove", "പ്രാന്തൻ കണ്ടൽ", "Kandal", "tree", "Rhizophoraceae", "LC", "native", False, "DEMO-MANGROVE", "Backwater edge",
     "Mangrove with arching stilt roots and long pencil-like seedlings that grow while still on the tree.", None),
    ("Avicennia officinalis", "L.", "Indian mangrove", "ഉപ്പട്ടി", "Uppatti", "tree", "Acanthaceae", "LC", "native", False, "DEMO-MANGROVE", "Mudflat",
     "Mangrove with pencil-like breathing roots (pneumatophores) rising from the mud; leaves secrete salt.", None),
    ("Excoecaria agallocha", "L.", "Blinding mangrove", "കണ്ണാമ്പൊട്ടി", "Kannampotti", "tree", "Euphorbiaceae", "LC", "native", False, "DEMO-MANGROVE", "Backwater edge",
     "Mangrove tree with milky sap that irritates skin and eyes.", "Sap traditionally used on boils (expert-only: needs the knowledge holder's consent to publish)."),
    ("Acanthus ilicifolius", "L.", "Holly-leaved acanthus", "ചുള്ളിക്കണ്ടൽ", "Chulli kandal", "plant", "Acanthaceae", "LC", "native", False, "DEMO-MANGROVE", "Mangrove fringe",
     "Spiny shrub of mangrove edges with lilac flowers.", "Used in local remedies for rheumatism (sample traditional knowledge)."),
    ("Cocos nucifera", "L.", "Coconut palm", "തെങ്ങ്", "Thengu", "tree", "Arecaceae", "LC", "native", False, "EDAVANAKKAD", "Home gardens",
     "The tree of Kerala: every part is used. Fallen shells that hold rain water are a common mosquito breeding site.", None),
    ("Calophyllum inophyllum", "L.", "Alexandrian laurel", "പുന്ന", "Punna", "tree", "Calophyllaceae", "LC", "native", False, "DEMO-BEACH", "Beach crest",
     "Spreading shade tree of the coast with fragrant white flowers and round green fruit.", "Seed oil once used for lamps (sample traditional knowledge)."),
    ("Ipomoea pes-caprae", "(L.) R.Br.", "Beach morning glory", "അടമ്പ്", "Adambu", "plant", "Convolvulaceae", "LC", "native", False, "DEMO-BEACH", "Sand dunes",
     "Creeper with goat-foot shaped leaves that binds sand dunes.", None),
    ("Spinifex littoreus", "(Burm.f.) Merr.", "Spinifex grass", "റാവണൻമീശ", "Ravanan meesha", "grass", "Poaceae", "LC", "native", False, "DEMO-BEACH", "Sand dunes",
     "Spiky dune grass whose round seed heads roll along the beach in the wind.", None),
    ("Azadirachta indica", "A.Juss.", "Neem", "ആര്യവേപ്പ്", "Aryaveppu", "tree", "Meliaceae", "LC", "native", False, "DEMO-GHSS", "School compound",
     "Evergreen tree with bitter leaves, planted near homes and schools.", "Leaves used against skin infections and as an insect repellent (sample traditional knowledge)."),
    ("Ocimum tenuiflorum", "L.", "Holy basil", "തുളസി", "Tulasi", "plant", "Lamiaceae", "LC", "native", False, "DEMO-UPS", "Home garden",
     "Aromatic herb grown in most courtyards.", "Leaf juice for cough and cold (sample traditional knowledge)."),
    ("Pistia stratiotes", "L.", "Water lettuce", "കുളവാഴ", "Kulavazha", "plant", "Araceae", "LC", "introduced", False, "DEMO-W05", "Ponds and canals",
     "Floating rosette of velvety leaves that can cover a whole pond.", None),
    ("Eichhornia crassipes", "(Mart.) Solms", "Water hyacinth", "പോള", "Pola", "plant", "Pontederiaceae", None, "invasive", False, "DEMO-W05", "Canals",
     "Floating invasive weed with lilac flowers; blocks canals and boats.", None),
    ("Noctiluca scintillans", "(Macartney) Kofoid & Swezy", "Sea sparkle", "കടൽത്തിളക്കം", None, "alga", "Noctilucaceae", None, "native", False, "DEMO-BEACH", "Coastal water",
     "A single-celled plankton that glows blue at night and turns the water green in blooms.", None),
    ("Microcystis aeruginosa", "(Kützing) Kützing", "Toxic blue-green bloom", "നീലഹരിത ആൽഗ", None, "alga", "Microcystaceae", None, "native", False, "DEMO-W05", "Stagnant ponds",
     "A cyanobacterium that forms green paint-like scum on still, nutrient-rich water.", None),
    ("Aedes albopictus", "(Skuse, 1894)", "Asian tiger mosquito", "കടുവക്കൊതുക്", None, "insect_other", "Culicidae", None, "native", False, "DEMO-GHSS", "Discarded containers",
     "Small black mosquito with a white stripe down the back and white-banded legs; bites by day.", None),
    ("Aedes aegypti", "(Linnaeus, 1762)", "Yellow fever mosquito", "ഈഡിസ് കൊതുക്", None, "insect_other", "Culicidae", None, "introduced", False, "DEMO-W12", "Water stored in houses",
     "Black-and-white mosquito with a lyre pattern on the back; breeds in clean stored water.", None),
    ("Culex quinquefasciatus", "Say, 1823", "Southern house mosquito", "ക്യൂലക്സ് കൊതുക്", None, "insect_other", "Culicidae", None, "native", False, "DEMO-W05", "Drains",
     "Brown night-biting mosquito of drains and septic overflow.", None),
    ("Mansonia uniformis", "(Theobald, 1901)", "Mansonia mosquito", "മാൻസോണിയ കൊതുക്", None, "insect_other", "Culicidae", None, "native", False, "DEMO-W05", "Ponds with water lettuce",
     "Speckled mosquito whose larvae hang on to the roots of floating weeds.", None),
    ("Pantala flavescens", "(Fabricius, 1798)", "Wandering glider", "തുമ്പി", "Thumbi", "dragonfly", "Libellulidae", "LC", "native", False, "DEMO-GHSS", "Open grounds",
     "Golden dragonfly that arrives in swarms before the monsoon and migrates across the ocean.", None),
    ("Orthetrum sabina", "(Drury, 1770)", "Green marsh hawk", "പച്ചത്തുമ്പി", None, "dragonfly", "Libellulidae", "LC", "native", False, "DEMO-W05", "Paddy and ponds",
     "Green-and-black striped dragonfly that hunts other insects, including mosquitoes.", None),
    ("Troides minos", "(Cramer, 1779)", "Southern birdwing", "ഗരുഡശലഭം", "Garuda shalabham", "butterfly_moth", "Papilionidae", "LC", "endemic", False, "DEMO-UPS", "School garden",
     "India's largest butterfly, black with golden hind wings; found only in the Western Ghats region.", None),
    ("Danaus chrysippus", "(Linnaeus, 1758)", "Plain tiger", "എരിക്കുതപ്പി", None, "butterfly_moth", "Nymphalidae", "LC", "native", False, "DEMO-GHSS", "Calotropis bushes",
     "Orange butterfly with black-and-white wing tips; its caterpillars feed on milkweed and taste bitter to birds.", None),
    ("Oecophylla smaragdina", "(Fabricius, 1775)", "Weaver ant", "നീറ്", "Neeru", "bee_wasp_ant", "Formicidae", None, "native", False, "EDAVANAKKAD", "Mango and cashew trees",
     "Red ant that sews leaves together into nests; farmers have used it to protect fruit trees for centuries.", None),
    ("Apis cerana", "Fabricius, 1793", "Asian honey bee", "തേനീച്ച", "Thenicha", "bee_wasp_ant", "Apidae", "LC", "native", False, "DEMO-UPS", "Home gardens",
     "Small honey bee kept in wooden boxes in many Kerala homes.", None),
    ("Nephila pilipes", "(Fabricius, 1793)", "Giant golden orb weaver", "ചിലന്തി", None, "spider", "Araneidae", None, "native", False, "DEMO-GHSS", "Hedges",
     "Large spider with a golden web strong enough to catch small birds' attention.", None),
    ("Scylla serrata", "(Forskål, 1775)", "Mud crab", "ഞണ്ട്", "Njandu", "crustacean", "Portunidae", None, "native", False, "DEMO-MANGROVE", "Mangrove mud",
     "Large green-brown crab of mangroves, caught and farmed for food.", None),
    ("Penaeus indicus", "H. Milne Edwards, 1837", "Indian white prawn", "നാരൻ ചെമ്മീൻ", "Naran chemmeen", "crustacean", "Penaeidae", None, "native", False, "DEMO-MANGROVE", "Backwater",
     "The prawn of traditional prawn filtration fields (chemmeen kettu).", None),
    ("Villorita cyprinoides", "(Gray, 1825)", "Black clam", "കറുത്ത കക്ക", "Kakka", "mollusc", "Cyrenidae", None, "native", False, "DEMO-MANGROVE", "Backwater bed",
     "Clam of Kerala's backwaters, collected for food and lime.", None),
    ("Perna viridis", "(Linnaeus, 1758)", "Green mussel", "കല്ലുമ്മക്കായ", "Kallummakkaya", "mollusc", "Mytilidae", None, "native", False, "DEMO-BEACH", "Rocks and seawalls",
     "Green-shelled mussel on rocks and seawalls; a popular local food.", None),
    ("Lissachatina fulica", "(Bowdich, 1822)", "Giant African snail", "ആഫ്രിക്കൻ ഒച്ച്", None, "mollusc", "Achatinidae", None, "invasive", False, "DEMO-W12", "Gardens after rain",
     "Large brown snail with a long cone-shaped shell; a serious garden pest.", None),
    ("Etroplus suratensis", "(Bloch, 1790)", "Pearl spot", "കരിമീൻ", "Karimeen", "fish", "Cichlidae", "LC", "native", False, "DEMO-MANGROVE", "Backwater",
     "Kerala's state fish, green with pearly spots.", None),
    ("Aplocheilus lineatus", "(Valenciennes, 1846)", "Striped panchax", "മാനത്തുകണ്ണി", "Manathukanni", "fish", "Aplocheilidae", "LC", "native", False, "DEMO-W05", "Ponds and wells",
     "Small surface fish with a shining spot on its head; eats mosquito larvae.", None),
    ("Gambusia affinis", "(Baird & Girard, 1853)", "Mosquito fish", "ഗാംബൂസിയ", None, "fish", "Poeciliidae", "LC", "introduced", False, "DEMO-W05", "Wells and tanks",
     "Tiny livebearing fish released into wells and tanks to eat mosquito larvae.", None),
    ("Duttaphrynus melanostictus", "(Schneider, 1799)", "Common Indian toad", "പേക്കാന്തവള", None, "amphibian", "Bufonidae", "LC", "native", False, "DEMO-UPS", "School grounds",
     "Warty toad seen near lights at night eating insects.", None),
    ("Daboia russelii", "(Shaw & Nodder, 1797)", "Russell's viper", "അണലി", "Anali", "reptile", "Viperidae", "LC", "native", False, "DEMO-W05", "Paddy bunds",
     "Thick-bodied viper with chain-like brown spots. Keep away; call for help after any bite.", None),
    ("Varanus bengalensis", "(Daudin, 1802)", "Bengal monitor", "ഉടുമ്പ്", "Udumbu", "reptile", "Varanidae", "LC", "native", False, "EDAVANAKKAD", "Coconut groves",
     "Large lizard protected by law (Wildlife Protection Act, Schedule I).", None),
    ("Ardeola grayii", "(Sykes, 1832)", "Indian pond heron", "കുളക്കോഴി", "Kulakozhi", "bird", "Ardeidae", "LC", "native", False, "DEMO-W05", "Ponds",
     "Brown heron that flashes white wings when it flies.", None),
    ("Halcyon smyrnensis", "(Linnaeus, 1758)", "White-throated kingfisher", "മീൻകൊത്തി", "Meenkothi", "bird", "Alcedinidae", "LC", "native", False, "DEMO-GHSS", "Wires near ponds",
     "Bright blue kingfisher with a chocolate head and red beak.", None),
    ("Dendrocygna javanica", "(Horsfield, 1821)", "Lesser whistling duck", "ചൂളൻ എരണ്ട", None, "bird", "Anatidae", "LC", "native", False, "DEMO-MANGROVE", "Backwater",
     "Brown duck that whistles in flight; flocks rest on backwaters.", None),
    ("Corvus splendens", "Vieillot, 1817", "House crow", "കാക്ക", "Kakka", "bird", "Corvidae", "LC", "native", False, "EDAVANAKKAD", "Everywhere",
     "Grey-necked crow living close to people.", None),
    ("Pteropus medius", "Temminck, 1825", "Indian flying fox", "വവ്വാൽ", "Vavval", "mammal", "Pteropodidae", "LC", "native", True, "DEMO-W12", "Roost trees",
     "Large fruit bat that roosts in tall trees by day. Roost location withheld (sensitive).", None),
    ("Rattus rattus", "(Linnaeus, 1758)", "House rat", "എലി", "Eli", "mammal", "Muridae", "LC", "introduced", False, "DEMO-W12", "Houses and stores",
     "Common rat of houses and stores.", None),
    ("Bandicota bengalensis", "(Gray & Hardwicke, 1833)", "Lesser bandicoot rat", "പെരുച്ചാഴി", "Peruchazhi", "mammal", "Muridae", "LC", "native", False, "DEMO-W05", "Canal banks",
     "Burrowing rat of paddy bunds and canal banks.", None),
    ("Lutrogale perspicillata", "(I. Geoffroy Saint-Hilaire, 1826)", "Smooth-coated otter", "നീർനായ", "Neernaya", "mammal", "Mustelidae", "VU", "native", True, "DEMO-MANGROVE", "Mangrove creeks",
     "Otter that hunts fish in family groups. Vulnerable: exact locations withheld.", None),
]

# Who contributes what (invented people). kind, name, affiliation(area code -> school name), email
PEOPLE = {
    "anu": ("student", "Anu", "Sample Government HSS, Edavanakkad", None),
    "fathima": ("student", "Fathima", "Sample Government HSS, Edavanakkad", None),
    "arjun": ("student", "Arjun", "Sample Upper Primary School, Edavanakkad", None),
    "devika": ("student", "Devika", "Sample Upper Primary School, Edavanakkad", None),
    "lekha": ("teacher", "Lekha (biology teacher)", "Sample Government HSS, Edavanakkad", "teacher@example.org"),
    "joseph": ("hobbyist", "Joseph (birdwatcher)", "Sample Nature Club", "joseph@example.org"),
    "safeer": ("hobbyist", "Safeer (fisher)", None, None),
    "asha": ("staff", "Ward 5 ASHA worker", "Edavanakkad health team", None),
    "nio": ("staff", "Field team", "CSIR-NIO partner (sample)", None),
    "bmc": ("public", "Biodiversity Management Committee member", "Edavanakkad BMC (sample)", None),
}


def _stamp(db, since: int, when: datetime) -> None:
    db.query(BdrAudit).filter(BdrAudit.id > since).update({"at": when})


def _last(db) -> int:
    r = db.query(BdrAudit.id).order_by(BdrAudit.id.desc()).first()
    return r[0] if r else 0


def _contribution(db, who, kind, area, group, species_id=None, sp=None, rec=None, message=None, media=(), token=None,
                  when=None, ack=True):
    import json
    k, name, aff, email = PEOPLE[who]
    c = BdrContribution(token=token or B.new_token(), kind=kind, area_code=area, taxon_group=group, species_id=species_id,
                        payload=json.dumps({"species": sp or {}, "record": rec or {}, "message": message}, ensure_ascii=False),
                        contributor_name=name, contributor_kind=k, affiliation=aff, contact_email=email, acknowledge=ack,
                        submitted_at=when)
    db.add(c)
    db.flush()
    for kind_, b64, cap in media:
        B.save_media(db, b64=b64, kind=kind_, owner_type="contribution", owner_id=c.id, caption=cap, credit_=B.credit(c),
                     licence="CC-BY-4.0", uploaded_by=None, status="pending", contribution_id=c.id, folder=_folder)
    if message:
        B.talk(c, "contributor", message)
    B.audit(db, "contribution", c.id, "submit", {"kind": (None, kind), "area_code": (None, area)}, None, "contribution", c)
    db.commit()
    return c


def _seed(db) -> None:
    random.seed(2026)
    start = datetime.utcnow().replace(microsecond=0) - timedelta(days=200)
    clock = [start]

    limit = datetime.utcnow() - timedelta(hours=6)

    def tick(days=0, hours=3):
        clock[0] = min(clock[0] + timedelta(days=days, hours=hours), limit)
        return clock[0]

    admin = _P("demo.coordinator", "admin")
    for code, en, ml, kind, parent in AREAS:
        a = BdrArea(code=code, name_en=en, name_ml=ml, kind=kind, parent_code=parent, created_by=admin.username,
                    notes="Demo area. Invented for illustration.")
        db.add(a)
        db.flush()
        B.audit(db, "area", a.id, "create", {"code": (None, code), "name_en": (None, en)}, admin, "admin")
    for u, title, groups in EXPERTS:
        e = BdrExpert(username=u, display_title=title, groups=groups, areas="*", assigned_by=admin.username)
        db.add(e)
        db.flush()
        B.audit(db, "expert", e.id, "assign", {"username": (None, u), "groups": (None, groups)}, admin, "admin")
    _stamp(db, 0, start)
    db.commit()

    experts = {u: _P(u, "scientist") for u, _, _ in EXPERTS}
    ids = {}
    # 1. Baseline: the panchayat's earlier paper People's Biodiversity Register, digitised by experts (literature).
    baseline = SPECIES[:13] + SPECIES[30:32] + SPECIES[36:41]
    for row in baseline:
        sci, auth, en, ml, local, g, fam, iucn, origin, sens, area, hab, desc, uses = row
        ex = experts[EXPERT_OF.get(g, "demo.botanist")]
        since = _last(db)
        s = B.create_species(db, {"scientific_name": sci, "authority": auth, "common_name_en": en, "common_name_ml": ml,
                                  "local_names": local, "taxon_group": g, "family": fam, "iucn_status": iucn, "origin": origin,
                                  "description_en": desc, "uses_en": uses, "uses_restricted": True, "sensitive": sens},
                             ex, "expert_edit", None, "Digitised from the panchayat's paper biodiversity register (sample)")
        B.create_record(db, s, area, {"basis": "literature", "observed_on": date(2014, 3, 1), "habitat": hab,
                                      "reference": "Edavanakkad People's Biodiversity Register, 2014 (sample citation)",
                                      "collector_credit": "Edavanakkad BMC (sample)", "determined_by": "BMC resource person"},
                        ex, "expert_edit", None, "Digitised from the panchayat's paper biodiversity register (sample)")
        s.created_at = s.updated_at = tick(hours=2)
        _stamp(db, since, clock[0])
        ids[sci] = s
        db.commit()
        if g in ("tree", "plant", "grass", "alga", "fish", "bird", "mammal"):
            m = B.save_media(db, b64=illustration(en, sci, g), kind="photo", owner_type="species", owner_id=s.id,
                             caption=en + " (illustration)", credit_="Demo illustration", licence="CC0-1.0",
                             uploaded_by=ex.username, status="active", folder=_folder)
            B.audit(db, "media", m.id, "create", {"owner": (None, f"species:{s.id}"), "kind": (None, "photo")}, ex, "expert_edit")
            _stamp(db, since, clock[0])
            db.commit()

    # Herbarium sheets scanned by the botanist (vouchers)
    tick(days=6)
    for n, sci in enumerate(("Rhizophora mucronata", "Avicennia officinalis", "Excoecaria agallocha", "Acanthus ilicifolius")):
        s, bot = ids[sci], experts["demo.botanist"]
        since = _last(db)
        acc = f"DEMO-H-{101 + n}"
        r = B.create_record(db, s, "DEMO-MANGROVE", {"basis": "specimen", "observed_on": (clock[0] - timedelta(days=1)).date(), "accession_no": acc,
                                                     "repository": "Observatory herbarium (demo)", "collector_credit": "Field team, CSIR-NIO partner (sample)",
                                                     "determined_by": "Sample botanist, partner college", "habitat": "Mangrove"},
                            bot, "expert_edit", None, "Voucher collected during the mangrove survey")
        m = B.save_media(db, b64=herbarium_sheet(s.common_name_en, sci, acc, "Field team (sample)", (clock[0] - timedelta(days=1)).strftime("%d %b %Y")),
                         kind="herbarium_sheet", owner_type="record", owner_id=r.id, caption=f"Herbarium sheet {acc}",
                         credit_="Observatory herbarium (demo)", licence="CC-BY-4.0", uploaded_by=bot.username,
                         status="active", folder=_folder)
        B.audit(db, "media", m.id, "create", {"owner": (None, f"record:{r.id}"), "kind": (None, "herbarium_sheet")}, bot, "expert_edit")
        _stamp(db, since, tick(hours=1))
        db.commit()

    # 2. Contributions from schools, naturalists, fishers and the health team, decided by experts.
    rest = [row for row in SPECIES if row[0] not in ids]
    who_cycle = ["anu", "fathima", "arjun", "devika", "lekha", "joseph", "safeer", "asha", "nio", "anu", "arjun", "joseph"]
    for i, row in enumerate(rest):
        sci, auth, en, ml, local, g, fam, iucn, origin, sens, area, hab, desc, uses = row
        who = who_cycle[i % len(who_cycle)]
        if g in ("bird",):
            who = "joseph"
        if g in ("crustacean", "mollusc", "fish") and area in ("DEMO-MANGROVE", "DEMO-BEACH"):
            who = "safeer"
        if g == "insect_other":
            who = "asha" if i % 2 else "nio"
        when = tick(days=random.randint(2, 4), hours=random.randint(1, 8))
        kind = "identify" if g in ("insect_other", "spider", "mollusc") else "new_species"
        guess = {"common_name_en": en if kind == "new_species" else None, "taxon_group": g}
        msg = {"identify": f"Found this at {hab.lower()}. What is it? Is it new for our area?",
               "new_species": f"Seen at {hab.lower()} during a nature walk."}[kind]
        tok = "DEMOANU2026" if sci == "Troides minos" else None
        c = _contribution(db, who, kind, area, g, sp={k: v for k, v in guess.items() if v},
                          rec={"observed_on": (when - timedelta(days=1)).date().isoformat(), "locality": hab, "habitat": hab},
                          message=msg, media=[("photo", illustration(en, sci, g, variant=1), "My photo")], token=tok, when=when)
        ex = experts[EXPERT_OF.get(g, "demo.botanist")]
        since = _last(db)
        note = (f"Thank you! This is {en} ({sci}). " + ("It is new for this area and is now in the register." if kind == "identify" else "Added to the register."))
        pm = db.query(BdrMedia).filter_by(contribution_id=c.id).first()
        res = B.decide(db, c, ex, "approve", note=note, internal_note=None, species_id=None,
                       species={"scientific_name": sci, "authority": auth, "common_name_en": en, "common_name_ml": ml,
                                "local_names": local, "taxon_group": g, "family": fam, "iucn_status": iucn, "origin": origin,
                                "description_en": desc, "uses_en": uses, "sensitive": sens},
                       record={"basis": "photo", "observed_on": (when - timedelta(days=1)).date().isoformat(),
                               "locality": hab, "habitat": hab, "determined_by": B.expert_title(db, ex.username),
                               "lat": None if sens else round(10.093 + random.uniform(-0.02, 0.02), 5),
                               "lon": None if sens else round(76.205 + random.uniform(-0.01, 0.01), 5)},
                       media=[{"id": pm.id, "accept": True, "target": "record"}] if pm else [], duplicate_of=None)
        dec = tick(days=random.randint(1, 3))
        _stamp(db, since, dec)
        c.decided_at = dec
        s = db.get(BdrSpecies, res["species_id"])
        s.created_at = s.updated_at = dec
        ids[sci] = s
        db.commit()

    # 3. More sightings of known species in new areas (the register grows area by area)
    for who, sci, area, hab in (("arjun", "Pantala flavescens", "DEMO-UPS", "Playground"), ("devika", "Duttaphrynus melanostictus", "DEMO-GHSS", "Near the well"),
                                ("fathima", "Aedes albopictus", "DEMO-UPS", "Coconut shells behind the kitchen"), ("joseph", "Halcyon smyrnensis", "DEMO-MANGROVE", "Mangrove creek"),
                                ("asha", "Mansonia uniformis", "DEMO-W12", "Pond covered with water lettuce"), ("lekha", "Lissachatina fulica", "DEMO-GHSS", "School vegetable garden")):
        s = ids[sci]
        when = tick(days=2)
        c = _contribution(db, who, "new_record", area, s.taxon_group, species_id=s.id,
                          rec={"observed_on": when.date().isoformat(), "locality": hab, "habitat": hab},
                          message=f"I saw {s.common_name_en} here.", media=[("photo", illustration(s.common_name_en, sci, s.taxon_group, 2), "Sighting")], when=when)
        ex = experts[EXPERT_OF.get(s.taxon_group, "demo.botanist")]
        since = _last(db)
        pm = db.query(BdrMedia).filter_by(contribution_id=c.id).first()
        extra = " Please tell the ward health team: this is a breeding site." if OH_ROLE(sci) == "vector" else ""
        B.decide(db, c, ex, "approve", note="Confirmed from your photo. Thank you." + extra, internal_note=None,
                 species_id=s.id, species=None, record={"basis": "photo", "observed_on": when.date().isoformat(), "locality": hab,
                                                       "habitat": hab, "determined_by": B.expert_title(db, ex.username)},
                 media=[{"id": pm.id, "accept": True, "target": "record"}], duplicate_of=None)
        _stamp(db, since, tick(days=1))
        c.decided_at = clock[0]
        db.commit()

    # 4. A correction from a teacher (local names) and a herbarium scan from the BMC (edit and add_media)
    s = ids["Calophyllum inophyllum"]
    c = _contribution(db, "lekha", "edit_species", None, s.taxon_group, species_id=s.id,
                      sp={"local_names": "Punna, Punnaga"}, message="Older people in ward 12 also call it Punnaga.", when=tick(days=3))
    since = _last(db)
    B.decide(db, c, experts["demo.botanist"], "approve", note="Added the second local name. Thank you.", internal_note=None,
             species_id=s.id, species={"local_names": "Punna, Punnaga"}, record=None, media=[], duplicate_of=None)
    _stamp(db, since, tick(days=1))
    c.decided_at = clock[0]
    db.commit()

    # 5. A synonym retired and merged (history shows the merge)
    bot = experts["demo.marine"]
    since = _last(db)
    old = B.create_species(db, {"scientific_name": "Achatina fulica", "authority": "Bowdich, 1822", "common_name_en": "Giant African snail (old name)",
                                "taxon_group": "mollusc", "origin": "invasive"}, bot, "expert_edit", None, "Entered from an older survey")
    B.create_record(db, old, "DEMO-W05", {"basis": "survey", "observed_on": date(2019, 8, 20), "locality": "Ward 5 gardens"}, bot, "expert_edit", None, "Older survey")
    _stamp(db, since, tick(days=2))
    db.commit()
    since = _last(db)
    new = ids["Lissachatina fulica"]
    db.query(BdrRecord).filter_by(species_id=old.id).update({"species_id": new.id})
    B.audit(db, "species", new.id, "merge", {"merged_from": (None, old.id), "records_moved": (None, 1)}, bot, "expert_edit", None,
            "Achatina fulica is an older name (synonym) of Lissachatina fulica")
    old.status, old.merged_into, old.version = "retired", new.id, old.version + 1
    B.audit(db, "species", old.id, "retire", {"status": ("active", "retired"), "merged_into": (None, new.id)}, bot, "expert_edit", None,
            "Synonym of Lissachatina fulica")
    _stamp(db, since, tick(days=1))
    db.commit()

    # 6. Not accepted and duplicate, so people see those outcomes too
    c = _contribution(db, "devika", "identify", "DEMO-UPS", "insect_other", message="A tiny flying thing in class.",
                      media=[("photo", illustration("Unclear photo", "?", "insect_other", 9), "Blurry")], when=tick(days=2))
    since = _last(db)
    B.decide(db, c, experts["demo.entomologist"], "reject", note="The photo is too blurred to identify. Please try again in daylight, close up.",
             internal_note=None, species_id=None, species=None, record=None, media=[], duplicate_of=None)
    _stamp(db, since, tick(days=1)); c.decided_at = clock[0]; db.commit()
    c = _contribution(db, "arjun", "new_species", "DEMO-GHSS", "tree", sp={"common_name_en": "Thengu", "taxon_group": "tree"},
                      message="Coconut tree in our school", when=tick(days=1))
    since = _last(db)
    B.decide(db, c, experts["demo.botanist"], "duplicate", note="The coconut palm is already in the register. You can add your sighting from its page.",
             internal_note=None, species_id=None, species=None, record=None, media=[], duplicate_of=ids["Cocos nucifera"].id)
    _stamp(db, since, tick(days=1)); c.decided_at = clock[0]; db.commit()

    # 7. Open items for the expert desk demo: one question to the contributor, two waiting
    c = _contribution(db, "fathima", "identify", "DEMO-GHSS", "beetle", message="Shiny green beetle on the hibiscus.",
                      media=[("photo", illustration("Green beetle", "Unknown", "beetle", 3), "Beetle")], token="DEMOASK2026", when=tick(days=2))
    since = _last(db)
    B.decide(db, c, experts["demo.entomologist"], "needs_info", note="Lovely photo! Can you send one from the side, showing the legs and antennae?",
             internal_note=None, species_id=None, species=None, record=None, media=[], duplicate_of=None)
    _stamp(db, since, tick(days=1)); db.commit()
    _contribution(db, "joseph", "new_species", "DEMO-MANGROVE", "bird",
                  sp={"common_name_en": "Black-capped kingfisher", "scientific_name": "Halcyon pileata", "taxon_group": "bird"},
                  rec={"observed_on": tick(days=3).date().isoformat(), "locality": "Mangrove creek", "habitat": "Mangrove"},
                  message="Winter visitor, seen two mornings in a row.", media=[("photo", illustration("Black-capped kingfisher", "Halcyon pileata", "bird", 4), "At the creek")],
                  token="DEMOWAIT2026", when=clock[0])
    _contribution(db, "anu", "identify", "DEMO-W05", "insect_other", message="Many of these near the canal at dusk. Mosquito?",
                  rec={"observed_on": tick(days=1).date().isoformat(), "locality": "Canal near ward 5 anganwadi"},
                  media=[("photo", illustration("Mosquito", "Unknown", "insect_other", 5), "At dusk")], when=clock[0])
    db.commit()


def OH_ROLE(sci: str) -> str | None:
    from .onehealth import link
    h = link(sci)
    return h["role"] if h else None
