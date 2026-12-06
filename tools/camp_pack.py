"""Camp print pack: case sheets, OP sticker sheets, counter recording sheets, register, CSV templates, water reports.

    python -m tools.camp_pack case-sheets [FIRST LAST]       # one A5 per patient, default OP 1-400
    python -m tools.camp_pack stickers [FIRST LAST] [--layout 84|65] [--guides]
    python -m tools.camp_pack counter-sheets [--station KEY]  # 10 stations, 2 landscape pages each
    python -m tools.camp_pack register                        # registration register, A4 portrait, 28 ruled rows/page
    python -m tools.camp_pack templates                       # templates/csv/station_*.csv + registration.csv
    python -m tools.camp_pack water-reports [--from D] [--to D] [--ward N] [--sample] [--with-passcodes [--reset-passcodes]]
    python -m tools.camp_pack all

Output: /home/claude/build/out/camp/ (override with --out DIR). Reuses the HTML -> Chromium -> PDF helpers and
Code 128 encoder of tools/field_pack.py. Malayalam text is machine-assisted; English is the reference.

Conventions (shared with the station-import agent; see docs/WAVE2_BRIEF.md for the field contract)
  * Sheet QR payloads:   C-07-261213-1|<station_key>|sheet     (station_key also: registration)
  * Case sheet QR:       C-07-261213-1/047                      (no personal data); Code 128 of the same text
  * Sticker barcode:     Code 128 (subset C) of the digits 07 261213 1 047 -> "072612131047"
  * Counter sheet cell codes: tick = 1, blank = 0 for flags once the row has an OP label; numbers one digit
    per box (decimal point pre-printed); choice fields are ONE letter in a box, letters listed in the sheet legend.
"""
import argparse
import csv
import datetime as dt
import html
import os
import sys
import tempfile

import qrcode
from qrcode.constants import ERROR_CORRECT_M

from app import ids
from tools import field_pack as fp

OUT_DIR = "/home/claude/build/out/camp"
CSV_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "csv")

CAMP_ID = "C-07-261213-1"
CAMP_DIGITS = "072612131"          # district 07, yymmdd 261213, camp no. 1 -> barcode prefix
CAMP_DATE_EN = "Sunday 13 December 2026"
CAMP_DATE_ML = "2026 ഡിസംബർ 13, ഞായർ"
VENUE_EN = "SP Sabha LP School, Edavanakkad, Vypin"
VENUE_ML = "എസ്.പി. സഭ എൽ.പി. സ്കൂൾ, എടവനക്കാട്, വൈപ്പിൻ"
ORG_EN = "MAGICS with CSIR-NIO"
PROJECT_EN = fp.PROJECT_EN
PROJECT_ML = fp.PROJECT_ML
MT = "Malayalam: machine-assisted translation"
OP_MIN, OP_MAX = 1, 999


def esc(s) -> str:
    return html.escape(str(s))


def op3(n: int) -> str:
    return f"{n:03d}"


def op_text(n: int) -> str:
    return f"{CAMP_ID}/{op3(n)}"


def op_digits(n: int) -> str:
    return f"{CAMP_DIGITS}{op3(n)}"


def sheet_payload(key: str) -> str:
    return f"{CAMP_ID}|{key}|sheet"


# =====================================================================================================
# Station contract (mirror of docs/WAVE2_BRIEF.md; tests compare against it)
# =====================================================================================================
class F:
    """One field. kind: digits (n boxes, optional printed dot), flag (tick), code (1 letter), text (n chars)."""
    def __init__(self, name, kind, en, ml, n=0, dot=0, codes=None, ex=""):
        self.name, self.kind, self.en, self.ml = name, kind, en, ml
        self.n, self.dot, self.codes, self.ex = n, dot, codes or {}, ex


def _refer(name):
    return F(name, "flag", "Refer", "റഫർ", ex="0")


STATIONS = {
    "vitals": ("Vitals", "വൈറ്റൽസ്", [
        F("sbp", "digits", "SBP mmHg", "മുകളിലെ ബിപി", 3, ex="128"),
        F("dbp", "digits", "DBP mmHg", "താഴെ ബിപി", 3, ex="82"),
        F("pulse", "digits", "Pulse /min", "നാഡിമിടിപ്പ്", 3, ex="76"),
        F("spo2", "digits", "SpO2 %", "ഓക്സിജൻ", 3, ex="98"),
        F("temp_c", "digits", "Temp °C", "താപനില", 3, 2, ex="36.8"),
        F("weight_kg", "digits", "Weight kg", "ഭാരം", 4, 3, ex="62.5"),
        F("height_cm", "digits", "Height cm", "ഉയരം", 3, ex="158"),
        F("rbs", "digits", "RBS mg/dL", "പഞ്ചസാര", 3, ex="142"),
        F("hb", "digits", "Hb g/dL", "ഹീമോഗ്ലോബിൻ", 3, 2, ex="11.8"),
    ]),
    "ecg": ("ECG", "ഇസിജി", [
        F("ecg_done", "flag", "ECG done", "ഇസിജി എടുത്തു", ex="1"),
        F("ecg_result", "code", "Result", "ഫലം", codes={"N": "normal", "A": "abnormal", "I": "inconclusive"}, ex="normal"),
        _refer("ecg_refer"),
    ]),
    "eye": ("Ophthalmology (Eye)", "നേത്രപരിശോധന (കണ്ണ്)", [
        F("va_r", "text", "VA right", "കാഴ്ച വലത്", 4, ex="6/18"),
        F("va_l", "text", "VA left", "കാഴ്ച ഇടത്", 4, ex="6/9"),
        F("cataract", "code", "Cataract", "തിമിരം", codes={"N": "none", "R": "r", "L": "l", "B": "both"}, ex="r"),
        F("retinopathy", "code", "Retinopathy", "റെറ്റിനോപ്പതി",
          codes={"N": "none", "S": "suspect", "P": "present", "X": "not_examined"}, ex="none"),
        F("glaucoma_suspect", "flag", "Glaucoma?", "ഗ്ലോക്കോമ സംശയം", ex="0"),
        F("other_eye", "flag", "Other eye", "മറ്റ് കണ്ണ്", ex="0"),
        F("spectacles_advised", "flag", "Spectacles", "കണ്ണട", ex="1"),
        _refer("eye_refer"),
    ]),
    "dental": ("Dental", "ദന്തപരിശോധന", [
        F("caries_n", "digits", "Caries (no.)", "പല്ലുകേട്", 2, ex="3"),
        F("missing_n", "digits", "Missing (no.)", "നഷ്ടപ്പെട്ടവ", 2, ex="5"),
        F("periodontal", "code", "Gums", "മോണ", codes={"H": "healthy", "G": "gingivitis", "P": "periodontitis"}, ex="gingivitis"),
        F("oral_lesion", "flag", "Oral lesion", "വായിലെ വ്രണം", ex="0"),
        _refer("dental_refer"),
    ]),
    "ent": ("ENT", "ഇഎൻടി (ചെവി-മൂക്ക്-തൊണ്ട)", [
        F("ear_wax", "flag", "Ear wax", "ചെവിയിലെ മെഴുക്", ex="1"),
        F("ear_discharge", "flag", "Ear discharge", "ചെവി പഴുപ്പ്", ex="0"),
        F("nasal", "flag", "Nasal problem", "മൂക്ക്", ex="0"),
        F("throat", "flag", "Throat problem", "തൊണ്ട", ex="0"),
        _refer("ent_refer"),
    ]),
    "hearing": ("Hearing", "കേൾവി പരിശോധന", [
        F("hearing_r", "code", "Hearing R", "കേൾവി വലത്", codes={"N": "normal", "I": "impaired"}, ex="normal"),
        F("hearing_l", "code", "Hearing L", "കേൾവി ഇടത്", codes={"N": "normal", "I": "impaired"}, ex="impaired"),
        F("hearing_aid_advised", "flag", "Hearing aid advised", "ശ്രവണസഹായി", ex="1"),
        _refer("hearing_refer"),
    ]),
    "genmed": ("General medicine", "ജനറൽ മെഡിസിൻ", [
        F("htn", "flag", "HTN", "രക്താതിമർദ്ദം", ex="1"),
        F("dm", "flag", "DM", "പ്രമേഹം", ex="1"),
        F("copd_asthma", "flag", "COPD / Asthma", "ആസ്ത്മ / സിഒപിഡി", ex="0"),
        F("cad", "flag", "CAD", "ഹൃദ്രോഗം", ex="0"),
        F("ckd", "flag", "CKD", "വൃക്കരോഗം", ex="0"),
        F("anaemia", "flag", "Anaemia", "വിളർച്ച", ex="0"),
        F("thyroid", "flag", "Thyroid", "തൈറോയ്ഡ്", ex="0"),
        F("arthritis", "flag", "Arthritis", "സന്ധിവാതം", ex="1"),
        F("epilepsy", "flag", "Epilepsy", "അപസ്മാരം", ex="0"),
        F("mental_health", "flag", "Mental health", "മാനസികാരോഗ്യം", ex="0"),
        F("other_dx", "flag", "Other dx", "മറ്റ് രോഗം", ex="0"),
        _refer("genmed_refer"),
    ]),
    "derm": ("Dermatology", "ത്വക്ക് രോഗ പരിശോധന", [
        F("fungal", "flag", "Fungal", "ഫംഗസ്", ex="1"),
        F("scabies", "flag", "Scabies", "ചൊറി", ex="0"),
        F("eczema", "flag", "Eczema", "എക്സിമ", ex="0"),
        F("psoriasis", "flag", "Psoriasis", "സോറിയാസിസ്", ex="0"),
        F("leprosy_suspect", "flag", "Leprosy suspect", "കുഷ്ഠരോഗ സംശയം", ex="0"),
        F("other_skin", "flag", "Other skin", "മറ്റ് ചർമ്മരോഗം", ex="0"),
        _refer("derm_refer"),
    ]),
    "fall": ("Fall risk", "വീഴ്ച സാധ്യത", [
        F("falls_12m", "digits", "Falls, last 12 m (count 0-50)", "വീഴ്ചകൾ (12 മാസം)", 2, ex="1"),
        F("tug_seconds", "digits", "TUG seconds", "ടിയുജി സെക്കൻഡ്", 3, 2, ex="14.5"),
        F("fear_of_falling", "flag", "Fear of falling", "വീഴ്ചഭയം", ex="1"),
        F("fall_risk", "code", "Fall risk", "അപകടസാധ്യത", codes={"L": "low", "M": "moderate", "H": "high"}, ex="moderate"),
        _refer("fall_refer"),
    ]),
    "dementia": ("Dementia screening", "ഓർമ്മക്കുറവ് പരിശോധന", [
        F("minicog", "digits", "Mini-Cog (0-5)", "മിനി-കോഗ് (0-5)", 1, ex="4"),
        F("cognitive_concern", "flag", "Cognitive concern", "ഓർമ്മപ്രശ്നം", ex="0"),
        _refer("dementia_refer"),
    ]),
}
STATION_KEYS = list(STATIONS)
LEAD_COLS = ["camp_id", "op_no", "sheet_no", "row_no"]
REGISTRATION_COLS = ["camp_id", "op_no", "name", "age", "sex", "phone", "hh_code"]   # hh_code: last 7 digits are enough


def station_columns(key):
    return LEAD_COLS + [f.name for f in STATIONS[key][2]] + ["remarks"]


COUNTERS = [("Vitals", "വൈറ്റൽസ്"), ("ECG", "ഇസിജി"), ("Eye", "കണ്ണ്"), ("Dental", "ദന്തം"),
            ("ENT", "ഇഎൻടി (ചെവി-മൂക്ക്-തൊണ്ട)"), ("Hearing", "കേൾവി"), ("Gen Med", "ജനറൽ മെഡിസിൻ"),
            ("Skin", "ചർമ്മം"), ("Fall risk", "വീഴ്ച സാധ്യത"), ("Memory", "ഓർമ്മ പരിശോധന")]


# =====================================================================================================
# SVG helpers
# =====================================================================================================
def qr_svg(text: str, size_mm: float, border: int = 2) -> str:
    q = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=0, box_size=1)
    q.add_data(text)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    parts = []
    for y, row in enumerate(m):               # merge horizontal runs
        x = 0
        while x < n:
            if row[x]:
                x0 = x
                while x < n and row[x]:
                    x += 1
                parts.append(f"M{x0 + border} {y + border}h{x - x0}v1h-{x - x0}z")
            else:
                x += 1
    full = n + 2 * border
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full} {full}" shape-rendering="crispEdges" '
            f'style="width:{size_mm}mm;height:{size_mm}mm;display:block"><rect width="{full}" height="{full}" fill="#fff"/>'
            f'<path d="{"".join(parts)}" fill="#000"/></svg>')


def bc_svg(text: str, module_mm: float, height_mm: float, quiet: int = 10) -> tuple:
    """Code 128 as inline SVG. Returns (svg, width_mm)."""
    bars, total = fp.code128_modules(text)
    full = total + 2 * quiet
    rects = "".join(f'<rect x="{quiet + x}" y="0" width="{w}" height="1"/>' for x, w in bars)
    wmm = full * module_mm
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full} 1" preserveAspectRatio="none" '
            f'shape-rendering="crispEdges" style="width:{wmm:.3f}mm;height:{height_mm}mm;display:block">'
            f'<rect width="{full}" height="1" fill="#fff"/><g fill="#000">{rects}</g></svg>'), wmm


def div(x, y, w, h, cls="", inner="", style=""):
    return (f'<div class="{cls}" style="left:{x:.2f}mm;top:{y:.2f}mm;width:{w:.2f}mm;height:{h:.2f}mm;{style}">'
            f'{inner}</div>')


def doc(css: str, body: str) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{fp.font_css()}{COMMON_CSS}{css}</style></head>'
            f'<body>{body}</body></html>')


COMMON_CSS = """
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{font-family:'MLF','FreeSans','DejaVu Sans',sans-serif;color:#000;-webkit-print-color-adjust:exact}
.page{position:relative;overflow:hidden;page-break-after:always;break-after:page}
.page:last-child{page-break-after:auto;break-after:auto}
.page div,.page span.abs{position:absolute}
.bx{border:.4mm solid #000;background:#fff}
.c{text-align:center}
.mono{font-family:'DejaVu Sans Mono','Liberation Mono',monospace}
.b{font-weight:700}
.mark{background:#000}
"""


# =====================================================================================================
# 1. OP case sheet (A4 portrait)
# =====================================================================================================
def digit_boxes(x, y, n, bw, bh, gap=0.8, dots=()):
    out = []
    cx = x
    for i in range(n):
        out.append(div(cx, y, bw, bh, "bx"))
        cx += bw + gap
    return "".join(out), cx - gap


def case_sheet(n: int) -> str:
    """A5 portrait OP case sheet: compact header with OP number + barcode, name, age, sex; the rest of the page
    is for the doctors' notes and prescription (stays with the patient, not recorded)."""
    L, W = 8.0, 132.0
    b = []
    # --- header: camp on the left, OP number + barcode on the right (minimum space)
    b.append(div(L, 6, 82, 5, "", "<b>ആരോഗ്യ ക്യാമ്പ് - വൈപ്പിൻ / Health Camp - Vypin</b>", "font-size:8.5pt"))
    b.append(div(L, 11.2, 84, 4, "", f"{CAMP_DATE_EN} &middot; {VENUE_EN}", "font-size:6pt"))
    b.append(div(L, 15, 84, 4, "", f"{ORG_EN} &middot; {PROJECT_EN}", "font-size:5.4pt;color:#333"))
    svg, wmm = bc_svg(op_digits(n), 0.25, 6, quiet=8)
    b.append(div(L + W - 29, 6.4, 8, 5, "", "<b>OP</b>", "font-size:8pt"))
    b.append(div(L + W - 21, 3.6, 21, 9, "mono b", op3(n), "font-size:22pt;line-height:1;text-align:right"))
    b.append(div(L + W - wmm, 13.2, wmm, 6, "", svg))
    b.append(div(L, 20.5, W, 0.4, "mark"))
    # --- name, age, sex
    y = 23
    b.append(div(L, y, 30, 4, "", "<b>പേര്</b> / Name", "font-size:7.5pt"))
    b.append(div(L, y + 4, 84, 10, "bx"))
    ax = L + 87
    b.append(div(ax, y, 18, 4, "", "<b>വയസ്സ്</b>/Age", "font-size:6.6pt;white-space:nowrap"))
    b.append(div(ax, y + 4, 15, 10, "bx"))
    sx = ax + 18
    b.append(div(sx, y, 27, 4, "", "<b>ലിംഗം</b> / Sex", "font-size:7.5pt"))
    for k, lab in enumerate(("M", "F", "O")):
        bx_ = sx + k * 9.3
        b.append(div(bx_, y + 5.5, 5.5, 5.5, "bx"))
        b.append(div(bx_ + 0.2, y + 11.4, 6, 3.5, "c", lab, "font-size:6.5pt"))
    # --- doctors' notes and prescription: the rest of the page
    y = 40
    b.append(div(L, y, W, 4, "", "<b>ഡോക്ടറുടെ കുറിപ്പ് / മരുന്ന്</b> &nbsp; Doctor's notes / Rx", "font-size:7.5pt"))
    b.append(div(L, y + 4.5, W, 158, "bx", "", "border-width:.3mm"))
    b.append(div(L, 204.5, W, 3, "", f"{CAMP_ID} &middot; OP {op3(n)} &middot; {MT}", "font-size:4.8pt;color:#555"))
    return f'<div class="page" style="width:148mm;height:210mm">{"".join(b)}</div>'


def case_sheets_html(first, last) -> str:
    return doc("@page{size:A5;margin:0}", "".join(case_sheet(n) for n in range(first, last + 1)))


# =====================================================================================================
# 2. OP sticker sheets
# =====================================================================================================
LAYOUTS = {
    # name: cols, rows, label w/h, left, top, pitch x/y, strips (list of (col, first_row, n_labels)), description
    "84": dict(cols=4, rows=21, w=46.0, h=11.1, left=9.25, top=15.95, px=48.5, py=12.7,
               strips=[(c, r0, 10) for c in range(4) for r0 in (0, 10)],
               desc="84-up, 4 x 21, 46 x 11.1 mm (Avery L7656 / mini-label compatible); strip = 10 labels, "
                    "8 OP numbers per sheet; row 21 left blank"),
    "65": dict(cols=5, rows=13, w=38.1, h=21.2, left=4.75, top=10.7, px=40.6, py=21.2,
               strips=[(c, 0, 13) for c in range(5)],
               desc="65-up, 5 x 13, 38.1 x 21.2 mm (Avery L7651 compatible); strip = 13 labels (one column), "
                    "5 OP numbers per sheet"),
}
DEFAULT_LAYOUT = "84"


def label_html(n: int, lay: dict) -> str:
    w, h = lay["w"], lay["h"]
    if h < 15:                                   # compact: OP number left, barcode right
        svg, bw = bc_svg(op_digits(n), 0.255, 5.2, quiet=6)
        return (f'<div style="left:1.2mm;top:.9mm;width:14mm;height:9mm" class="c">'
                f'<div style="left:0;top:0;width:14mm;height:2.6mm;font-size:5.2pt;font-weight:700;line-height:1">OP</div>'
                f'<div class="mono b" style="left:0;top:2.2mm;width:14mm;height:7mm;font-size:16.5pt;line-height:1">{op3(n)}</div></div>'
                f'<div style="left:{w - bw - .3:.2f}mm;top:1.0mm;width:{bw:.2f}mm;height:5.2mm">{svg}</div>'
                f'<div class="c mono" style="left:{w - bw - .3:.2f}mm;top:6.5mm;width:{bw:.2f}mm;height:3.2mm;font-size:5.2pt">{CAMP_ID}/{op3(n)}</div>')
    svg, bw = bc_svg(op_digits(n), 0.27, 6.4, quiet=6)
    return (f'<div class="c" style="left:0;top:1.2mm;width:{w}mm;height:3mm;font-size:6pt">{PROJECT_EN[:40]}</div>'
            f'<div class="c mono b" style="left:0;top:4.2mm;width:{w}mm;height:8mm;font-size:21pt;line-height:1">OP {op3(n)}</div>'
            f'<div style="left:{(w - bw) / 2:.2f}mm;top:12mm;width:{bw:.2f}mm;height:6.4mm">{svg}</div>'
            f'<div class="c mono" style="left:0;top:18.6mm;width:{w}mm;height:2.5mm;font-size:5.4pt">{CAMP_ID}/{op3(n)}</div>')


def stickers_html(first, last, layout=DEFAULT_LAYOUT, guides=False, dx=0.0, dy=0.0) -> str:
    lay = LAYOUTS[layout]
    per_page = len(lay["strips"])
    ops = list(range(first, last + 1))
    pages = [ops[i:i + per_page] for i in range(0, len(ops), per_page)]
    css = "@page{size:A4;margin:0}.lb{overflow:hidden}.lb div{position:absolute}"
    body = []
    for pi, chunk in enumerate(pages):
        cells = []
        for si, n in enumerate(chunk):
            col, r0, cnt = lay["strips"][si]
            for k in range(cnt):
                x = lay["left"] + col * lay["px"] + dx
                y = lay["top"] + (r0 + k) * lay["py"] + dy
                edge = "outline:.15mm solid #bbb;" if guides else ""
                cells.append(f'<div class="lb" style="left:{x:.2f}mm;top:{y:.2f}mm;width:{lay["w"]}mm;height:{lay["h"]}mm;{edge}">'
                             f'{label_html(n, lay)}</div>')
        note = (f'<div style="left:{lay["left"]}mm;top:4mm;width:200mm;height:4mm;font-size:6pt;color:#444">'
                f'OP {op3(chunk[0])}-{op3(chunk[-1])} &middot; page {pi + 1}/{len(pages)} &middot; {CAMP_ID} &middot; '
                f'{lay["desc"].split(";")[0]} &middot; print at 100%</div>')
        body.append(f'<div class="page" style="width:210mm;height:297mm">{note}{"".join(cells)}</div>')
    return doc(css, "".join(body))


# =====================================================================================================
# 3/4. Counter recording sheets + registration register (A4 landscape grid engine)
# =====================================================================================================
PW, PH = 297.0, 210.0
GX0, GX1 = 11.0, 286.0
ROW_H = 11.2
N_ROWS = 15
Y_HEAD, Y_COL, Y_ROWS = 4.0, 23.0, 32.8
BOX_H = 8.2
GAP = 2.0              # between columns
IGAP = 0.5             # between digit boxes


class Col:
    def __init__(self, kind, en, ml, n=0, dot=0, codes=None, minw=0.0, weight=0.0, key=""):
        self.kind, self.en, self.ml, self.n, self.dot, self.codes = kind, en, ml, n, dot, codes or {}
        self.minw, self.weight, self.key = minw, weight, key
        self.w = 0.0
        self.x = 0.0


def col_min_w(c: Col, bw: float) -> float:
    if c.kind in ("digits", "text"):
        w = c.n * bw + (c.n - 1) * IGAP + (2.4 if c.dot else 0)
        return max(w + 1.0, 11.5, c.minw)
    if c.kind in ("flag", "code"):
        return max(bw + 2.0, 11.5, c.minw)
    return c.minw


def layout_columns(cols, avail):
    """Pick the largest digit-box width that fits, then spread spare width. Returns bw."""
    bw = 6.0
    while bw > 3.6:
        need = sum(col_min_w(c, bw) for c in cols) + GAP * (len(cols) - 1)
        if need <= avail:
            break
        bw -= 0.1
    for c in cols:
        c.w = col_min_w(c, bw)
    extra = avail - (sum(c.w for c in cols) + GAP * (len(cols) - 1))
    if extra > 0:
        flex = [c for c in cols if c.kind in ("flag", "code", "text")]
        lines = [c for c in cols if c.kind == "line"]
        if flex and lines:
            give = min(extra * 0.5, 7.0 * len(flex))
            for c in flex:
                c.w += give / len(flex)
            extra -= give
        elif flex:
            for c in flex:
                c.w += min(extra / len(flex), 9.0)
            extra = avail - (sum(c.w for c in cols) + GAP * (len(cols) - 1))
        tw = sum(c.weight for c in lines)
        for c in lines:
            c.w += extra * c.weight / tw if tw else 0
    x = 0.0
    for c in cols:
        c.x = x
        x += c.w + GAP
    return bw


def cell_boxes(c: Col, x0: float, y: float, bw: float) -> str:
    """Answer boxes for one cell, centred in the column; x0 is the column's absolute left edge."""
    out = []
    if c.kind in ("digits", "text"):
        dotw = 2.4 if c.dot else 0
        tot = c.n * bw + (c.n - 1) * IGAP + dotw
        x = x0 + (c.w - tot) / 2
        for i in range(c.n):
            out.append(div(x, y, bw, BOX_H, "bx"))
            x += bw
            if c.dot and i + 1 == c.dot:
                out.append(div(x, y + BOX_H - 3.2, 2.4 + IGAP, 3.6, "c b", ".", "font-size:13pt;line-height:1"))
                x += 2.4
            x += IGAP
    elif c.kind in ("flag", "code"):
        s = min(bw + 1.8, 8.2)
        out.append(div(x0 + (c.w - s) / 2, y, s, BOX_H, "bx"))
    elif c.kind == "line":
        out.append(div(x0, y, c.w, BOX_H, "bx"))
    return "".join(out)


def corner_marks() -> str:
    s = 5.0
    return "".join(div(x, y, s, s, "mark") for x, y in ((5, 5), (PW - 5 - s, 5), (5, PH - 5 - s), (PW - 5 - s, PH - 5 - s)))


def sheet_header(title_en, title_ml, key, sub_ml="") -> str:
    b = []
    b.append(div(GX0, Y_HEAD - .8, 250, 6.5, "", f"<b>{esc(title_en)}</b> &nbsp;/&nbsp; <b>{title_ml}</b>", "font-size:13pt;line-height:1.1"))
    b.append(div(GX0, Y_HEAD + 5.4, 252, 3.6, "", f"Camp ID <b>{CAMP_ID}</b> &middot; ക്യാമ്പ് ഐഡി &middot; {VENUE_EN} &middot; Sun 13 Dec 2026 &middot; "
                                                   f"sheet QR <span class='mono'>{esc(sheet_payload(key))}</span>", "font-size:6.2pt"))
    b.append(div(GX0, Y_HEAD + 9.6, 70, 3, "", "Counter staff name / കൗണ്ടർ ജീവനക്കാരന്റെ പേര്", "font-size:5.6pt"))
    b.append(div(GX0, Y_HEAD + 12.4, 88, 6.2, "bx"))
    b.append(div(GX0 + 96, Y_HEAD + 9.6, 36, 3, "", "Sheet no. / ഷീറ്റ് നമ്പർ", "font-size:5.6pt"))
    b.append(div(GX0 + 96, Y_HEAD + 12.4, 7, 6.2, "bx"))
    b.append(div(GX0 + 104, Y_HEAD + 12.4, 7, 6.2, "bx"))
    b.append(div(GX0 + 122, Y_HEAD + 9.6, 36, 3, "", "Date / തീയതി", "font-size:5.6pt"))
    b.append(div(GX0 + 122, Y_HEAD + 12.4, 36, 6.2, "mono b", "13 / 12 / 2026", "font-size:9.5pt;line-height:6.2mm"))
    b.append(div(GX1 - 17.6, Y_HEAD - 0.4, 17.6, 17.6, "", qr_svg(sheet_payload(key), 17.6, 2)))
    return "".join(b)


def counter_page(key: str) -> str:
    name_en, name_ml, fields = STATIONS[key]
    lead = 6.0
    stick_w = 46.0
    cols = [Col("digits", "OP no. (if no label)", "ഒപി നമ്പർ", 3, minw=0, key="_op")]
    for f in fields:
        if f.kind == "digits":
            cols.append(Col("digits", f.en, f.ml, f.n, f.dot, key=f.name))
        elif f.kind == "text":
            cols.append(Col("text", f.en, f.ml, f.n, key=f.name))
        elif f.kind == "flag":
            cols.append(Col("flag", f.en, f.ml, key=f.name))
        else:
            cols.append(Col("code", f.en, f.ml, codes=f.codes, key=f.name))
    cols.append(Col("line", "Remarks", "കുറിപ്പ്", minw=24, weight=1.0, key="remarks"))
    x_start = GX0 + lead + GAP + stick_w + GAP
    bw = layout_columns(cols, GX1 - x_start)
    b = [corner_marks(), sheet_header(name_en, name_ml, key)]
    # column headers
    b.append(div(GX0, Y_COL, lead, 10, "c", "#", "font-size:6pt;line-height:10mm"))
    b.append(div(GX0 + lead + GAP, Y_COL, stick_w, 10, "c", "<b>OP label</b> / ഒപി ലേബൽ", "font-size:6pt;line-height:1.15;padding-top:3mm"))
    for c in cols:
        codes = ("<br><b>" + " ".join(c.codes) + "</b>") if c.codes else ""
        b.append(div(x_start + c.x - 1.0, Y_COL, c.w + 2.0, 10, "c", f"<b>{esc(c.en)}</b><br>{c.ml}{codes}",
                     "font-size:5.4pt;line-height:1.12;overflow:hidden"))
    b.append(div(GX0, Y_ROWS - 0.5, GX1 - GX0, 0, "", "", "border-top:.5mm solid #000"))
    for r in range(N_ROWS):
        y = Y_ROWS + r * ROW_H
        by = y + (ROW_H - BOX_H) / 2
        b.append(div(GX0, y + ROW_H - 0.2, GX1 - GX0, 0, "", "", "border-top:.25mm solid #000"))
        b.append(div(GX0, y, lead, ROW_H, "c b", str(r + 1), f"font-size:7.5pt;line-height:{ROW_H}mm"))
        b.append(div(GX0 + lead + GAP, y + .15, stick_w, ROW_H - .5, "bx c", "stick OP label here / ഒപി ലേബൽ ഒട്ടിക്കുക",
                     f"font-size:4.6pt;color:#777;line-height:{ROW_H - .5}mm;border-width:.3mm"))
        for c in cols:
            b.append(cell_boxes(c, x_start + c.x, by, bw))
    # legend
    leg = []
    for f in fields:
        if f.kind == "code":
            leg.append(f"<b>{f.en}</b>: " + " / ".join(f"{k} = {v.replace('_', ' ')}" for k, v in f.codes.items()))
        elif f.kind == "text":
            if not any("VA" in x for x in leg):
                leg.append("<b>VA right / left</b>: write 6/6, 6/9, 6/12, 6/18, 6/24, 6/36, 6/60 (numerator 1-6) or CF, HM, PL, NPL")
    rule = ("Tick = yes, blank = no. One digit per box (decimal point printed); choice fields: ONE capital letter. "
            "Leave the whole row empty if not seen here. Black or dark blue ink, inside the boxes.")
    b.append(div(GX0, Y_ROWS + N_ROWS * ROW_H + 0.4, GX1 - GX0, 7, "", " &nbsp;&middot;&nbsp; ".join(leg + [rule]),
                 "font-size:5.6pt;line-height:1.2"))
    return f'<div class="page" style="width:297mm;height:210mm">{"".join(b)}</div>'


def counter_sheets_html(key: str, copies: int = 2) -> str:
    return doc("@page{size:A4 landscape;margin:0}", "".join(counter_page(key) for _ in range(copies)))


def register_page() -> str:
    """A4 portrait registration register: ruled lines only (no boxes), OP numbers issued in queue order."""
    L, W = 12.0, 186.0
    b = []
    b.append(div(L, 9, 150, 7, "", "<b>Registration register</b> &nbsp;/&nbsp; <b>രജിസ്ട്രേഷൻ രജിസ്റ്റർ</b>", "font-size:13pt"))
    b.append(div(L, 16.5, 160, 4, "", f"Camp ID <b>{CAMP_ID}</b> &middot; {VENUE_EN} &middot; Sun 13 Dec 2026", "font-size:7pt"))
    b.append(div(L, 22, 110, 5, "", "Staff name / പേര്: ____________________________", "font-size:7.5pt"))
    b.append(div(L + 112, 22, 50, 5, "", "Sheet no. / ഷീറ്റ്: ______", "font-size:7.5pt"))
    b.append(div(L + W - 16, 7, 16, 16, "", qr_svg(sheet_payload("registration"), 16, 2)))
    # columns: (en, ml, width mm)
    cols = [("OP No.", "ഒപി", 16), ("Name", "പേര്", 78), ("Age", "വയസ്സ്", 14), ("Sex M/F/O", "ലിംഗം", 18),
            ("Phone", "ഫോൺ", 34), ("House no.<br>(last 7 digits)", "വീട്ടുനമ്പർ", 26)]
    top, head_h, row_h, rows = 30.0, 10.0, 8.6, 28
    x = L
    for en, ml, w in cols:
        b.append(div(x, top, w, head_h, "c", f"<b>{en}</b><br><span style='font-size:6pt'>{ml}</span>",
                     "font-size:6.8pt;line-height:1.15;padding-top:.8mm"))
        x += w
    bottom = top + head_h + rows * row_h
    b.append(div(L, top, W, 0, "", "", "border-top:.5mm solid #000"))
    b.append(div(L, top + head_h, W, 0, "", "", "border-top:.4mm solid #000"))
    for r in range(1, rows + 1):
        b.append(div(L, top + head_h + r * row_h, W, 0, "", "", "border-top:.25mm solid #000"))
    x = L
    b.append(div(x, top, 0, bottom - top, "", "", "border-left:.4mm solid #000"))
    for _, _, w in cols:
        x += w
        b.append(div(x, top, 0, bottom - top, "", "", "border-left:.3mm solid #000"))
    b.append(div(L, bottom + 1.5, W, 8, "",
                 "OP number in queue order (same as the case sheet). Sex: M / F / O. One phone number. House no.: the last "
                 "7 digits of the household code on the sticker or slip, if the patient has one (e.g. KL-07-036-0<b>12-0234-4</b> "
                 "&rarr; <b>1202344</b>); leave blank otherwise. No medical findings here.",
                 "font-size:6.2pt;line-height:1.3"))
    b.append(div(L, 291, W, 3, "", f"{PROJECT_EN} &middot; {ORG_EN} &middot; {MT}", "font-size:5pt;color:#555"))
    return f'<div class="page" style="width:210mm;height:297mm">{"".join(b)}</div>'


def register_html(copies=2) -> str:
    return doc("@page{size:A4;margin:0}", "".join(register_page() for _ in range(copies)))


# =====================================================================================================
# 5. CSV templates
# =====================================================================================================
def station_example_row(key):
    row = {"camp_id": CAMP_ID, "op_no": "000", "sheet_no": "1", "row_no": "1"}
    for f in STATIONS[key][2]:
        row[f.name] = f.ex
    row["remarks"] = "EXAMPLE ROW - DELETE BEFORE UPLOAD"
    return row


def write_templates(csv_dir=CSV_DIR):
    os.makedirs(csv_dir, exist_ok=True)
    paths = []
    for key in STATION_KEYS:
        p = os.path.join(csv_dir, f"station_{key}.csv")
        cols = station_columns(key)
        with open(p, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            r = station_example_row(key)
            w.writerow([r.get(c, "") for c in cols])
        paths.append(p)
    p = os.path.join(csv_dir, "registration.csv")
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(REGISTRATION_COLS)
        ex = {"camp_id": CAMP_ID, "op_no": "000", "name": "EXAMPLE ROW - DELETE BEFORE UPLOAD", "age": "67", "sex": "f",
              "phone": "9000000000", "hh_code": "1202344"}
        w.writerow([ex[c] for c in REGISTRATION_COLS])
    paths.append(p)
    return paths


# =====================================================================================================
# 6. Household water reports (database -> A4 with two A5-landscape... portrait halves) + ASHA call list
# =====================================================================================================
SOURCE_LABELS = {
    "piped": ("Piped water", "പൈപ്പ് വെള്ളം"), "open_well": ("Open well", "തുറന്ന കിണർ"),
    "borewell": ("Borewell", "കുഴൽക്കിണർ"), "public_well": ("Public well", "പൊതു കിണർ"),
    "public_tap": ("Public tap", "പൊതു ടാപ്പ്"), "tanker": ("Tanker", "ടാങ്കർ"),
    "sump": ("Sump / tank", "സമ്പ് / ടാങ്ക്"), "pond": ("Pond", "കുളം"), "backwater": ("Backwater", "കായൽ"),
    "packaged": ("Packaged water", "കുപ്പിവെള്ളം"), "other": ("Other", "മറ്റുള്ളവ"),
}


def _num(v):
    return None if v is None else (int(v) if float(v) == int(v) else round(float(v), 1))


def classify_sample(results) -> dict:
    """results: iterable of LabResult rows for one sample. Works with legacy rows (positive only, or cfu only)."""
    ecoli = coli = None
    pos = None
    vibrio = False
    any_data = False
    for r in results:
        if r.ecoli_cfu is not None:
            ecoli = max(ecoli or 0, r.ecoli_cfu); any_data = True
        if r.coliform_cfu is not None:
            coli = max(coli or 0, r.coliform_cfu); any_data = True
        if r.positive is not None:
            pos = bool(r.positive) or bool(pos); any_data = True
        if r.vibrio and str(r.vibrio).lower() not in ("not_detected", "nd", "none", "negative", "absent"):
            vibrio = True; any_data = True
    if not any_data:
        return {"status": "pending", "ecoli": None, "coliform": None, "vibrio": False, "detail": ""}
    unsafe = bool(pos) or (ecoli or 0) > 0 or (coli or 0) > 0 or vibrio
    if unsafe:
        if (ecoli or 0) > 0:
            detail = "E. coli detected"
        elif (coli or 0) > 0:
            detail = "coliform detected"
        elif vibrio:
            detail = "Vibrio detected"
        else:
            detail = "contamination detected (presence test)"
        return {"status": "unsafe", "ecoli": _num(ecoli), "coliform": _num(coli), "vibrio": vibrio, "detail": detail}
    return {"status": "safe", "ecoli": _num(ecoli), "coliform": _num(coli), "vibrio": False, "detail": ""}


def collect_water_data(db, date_from=None, date_to=None, ward=None):
    """Return a list of household dicts sorted by ward then house. db is a SQLAlchemy Session."""
    from app import models as m
    q = db.query(m.WaterSample)
    if date_from:
        q = q.filter(m.WaterSample.collected_on >= date_from)
    if date_to:
        q = q.filter(m.WaterSample.collected_on <= date_to)
    samples = q.all()
    if not samples:
        return []
    sids = [s.sample_id for s in samples]
    res_by = {}
    for r in db.query(m.LabResult).filter(m.LabResult.sample_id.in_(sids)).all():
        res_by.setdefault(r.sample_id, []).append(r)
    links = {}
    for l in db.query(m.SampleLink).filter(m.SampleLink.sample_id.in_(sids)).all():
        if l.hh_id:
            links.setdefault(l.sample_id, []).append(l)
    sources = {s.source_id: s for s in db.query(m.WaterSource).all()}
    wards = {w.id: w for w in db.query(m.GeoWard).all()}
    by_no = {}
    for w in wards.values():
        by_no.setdefault(str(int(w.ward_no)) if str(w.ward_no).isdigit() else w.ward_no, []).append(w)
    hh = {}
    for s in samples:
        targets = links.get(s.sample_id) or ([None] if s.hh_id else [])
        pairs = [(l.hh_id, l.source_id) for l in targets if l] or ([(s.hh_id, s.source_id)] if s.hh_id else [])
        for hid, src_id in pairs:
            hh.setdefault(hid, []).append((s, src_id))
    if not hh:
        return []
    households = {h.hh_id: h for h in db.query(m.Household).filter(m.Household.hh_id.in_(list(hh))).all()}
    pii = {p.hh_id: p for p in db.query(m.HouseholdPII).filter(m.HouseholdPII.hh_id.in_(list(hh))).all()}
    consent = {}
    for a in db.query(m.AddonResponse).filter(m.AddonResponse.hh_id.in_(list(hh))).order_by(m.AddonResponse.id).all():
        if a.consent is not None:
            consent[a.hh_id] = bool(a.consent)       # latest answer wins
    contacts = {c.ward_id: c for c in db.query(m.WardContact).all()}
    out = []
    for hid, items in hh.items():
        h = households.get(hid)
        parsed = ids.parse_household(hid) if ids.household_kind(hid) == "kl" else None
        wobj = wards.get(h.current_ward_id) if h and h.current_ward_id else None
        if wobj is None and parsed:
            cands = by_no.get(str(int(parsed["ward"])), [])
            wobj = cands[0] if len(cands) == 1 else None
        ward_no = (int(wobj.ward_no) if wobj and str(wobj.ward_no).isdigit() else None)
        if ward_no is None and parsed:
            ward_no = int(parsed["ward"])
        if ward is not None and ward_no != int(ward):
            continue
        samples_out = []
        for s, src_id in sorted(items, key=lambda t: (t[0].collected_on or dt.date.min, t[0].sample_id)):
            cl = classify_sample(res_by.get(s.sample_id, []))
            kind = s.source or (sources[src_id].kind if src_id in sources else None)
            samples_out.append({"sample_id": s.sample_id, "bottle": s.bottle_code or s.sample_id,
                                "collected_on": s.collected_on, "source_kind": kind, **cl})
        sts = [x["status"] for x in samples_out]
        overall = "unsafe" if "unsafe" in sts else ("safe" if sts and all(x == "safe" for x in sts) else "pending")
        p = pii.get(hid)
        show_name = bool(p) and consent.get(hid, True) is not False and (p.head_name or p.house_name)
        c = contacts.get(wobj.id) if wobj else None
        out.append({
            "hh_id": hid, "display": ids.display_household(hid) if parsed else hid,
            "ward_no": ward_no, "ward_name": (wobj.name_en if wobj and wobj.name_en else ""),
            "ward_label": (f"Ward {ward_no}" if ward_no is not None else (f"Site {h.site_code}" if h and h.site_code else "Ward -")),
            "head_name": (p.head_name or "") if show_name else "", "house_name": (p.house_name or "") if show_name else "",
            "phone": (p.phone or "") if p else "",
            "asha_name": (c.asha_name or "") if c and c.asha_public_ok else "",
            "asha_phone": (c.asha_phone or "") if c and c.asha_public_ok else "",
            "samples": samples_out, "overall": overall,
        })
    out.sort(key=lambda r: (r["ward_no"] is None, r["ward_no"] or 0, r["display"]))
    return out


SAFE_ML, SAFE_EN = "സുരക്ഷിതം", "SAFE"
UNSAFE_ML, UNSAFE_EN = "സുരക്ഷിതമല്ല", "UNSAFE"
PEND_ML, PEND_EN = "ഫലം വരാനുണ്ട്", "RESULT PENDING"


def result_words(s) -> tuple:
    if s["status"] == "safe":
        return ("Safe: no E. coli or coliform detected", "സുരക്ഷിതം: ഇ-കോളി / കോളിഫോം കണ്ടെത്തിയില്ല")
    if s["status"] == "unsafe":
        return (f"Unsafe: {s['detail']}", "സുരക്ഷിതമല്ല: " + {"E. coli detected": "ഇ-കോളി കണ്ടെത്തി", "coliform detected": "കോളിഫോം കണ്ടെത്തി"}.get(
            s["detail"], "മലിനീകരണം കണ്ടെത്തി"))
    return ("Pending: result not yet available", "ഫലം ഇതുവരെ ലഭിച്ചിട്ടില്ല")


def counts_text(s) -> str:
    if s["status"] == "pending":
        return "-"
    parts = []
    if s["ecoli"] is not None:
        parts.append(f"E. coli {s['ecoli']} CFU/100 mL")
    if s["coliform"] is not None:
        parts.append(f"coliform {s['coliform']} CFU/100 mL")
    if s["vibrio"]:
        parts.append("Vibrio detected")
    return "; ".join(parts) or "-"


ADVICE = {
    "unsafe": [
        ("കുടിക്കാനും പാചകത്തിനുമുള്ള വെള്ളം തിളപ്പിച്ച് ആറ്റി ഉപയോഗിക്കുക (നന്നായി തിളച്ചശേഷം 1 മിനിറ്റ്).", "Boil drinking and cooking water (rolling boil for at least 1 minute) and let it cool."),
        ("കിണർ/ടാങ്ക് ക്ലോറിനേഷൻ ചെയ്യാൻ ആശാ പ്രവർത്തകയുടെ/ആരോഗ്യ പ്രവർത്തകരുടെ സഹായം തേടുക.", "Chlorinate the well or tank - ask your ASHA / health worker for help."),
        ("വെള്ളം സൂക്ഷിക്കുന്ന പാത്രങ്ങൾ അടച്ചുവയ്ക്കുക; കൈകൾ സോപ്പിട്ട് കഴുകുക.", "Keep water containers covered; wash hands with soap."),
        ("വയറിളക്കം ഉണ്ടെങ്കിൽ ഉടൻ ORS നൽകുക.", "Give ORS at once for loose stools."),
        ("വയറിളക്കം, പനി, മഞ്ഞപ്പിത്തം എന്നിവ ഉണ്ടായാൽ ഉടൻ പ്രാഥമികാരോഗ്യ കേന്ദ്രത്തിൽ കാണിക്കുക (കുട്ടികളും വയോജനങ്ങളും പ്രത്യേകം ശ്രദ്ധിക്കുക).", "If anyone has diarrhoea, fever or jaundice, go to the PHC straight away (children and older people especially)."),
    ],
    "safe": [
        ("ഈ സാമ്പിളിൽ ഇ-കോളി / കോളിഫോം കണ്ടെത്തിയില്ല. കിണർ/ടാങ്ക് അടച്ചും വൃത്തിയായും സൂക്ഷിക്കുക.", "No E. coli or coliform in this sample. Keep the well / tank covered and clean."),
        ("മഴയ്ക്കും വെള്ളപ്പൊക്കത്തിനും ശേഷം വെള്ളം മലിനമാകാം - അപ്പോൾ തിളപ്പിച്ച് ഉപയോഗിക്കുക.", "Water can get contaminated after rain or floods - boil it then."),
        ("വയറിളക്കം, പനി, മഞ്ഞപ്പിത്തം ഉണ്ടായാൽ പ്രാഥമികാരോഗ്യ കേന്ദ്രത്തിൽ കാണിക്കുക; ORS നൽകുക.", "For diarrhoea, fever or jaundice see the PHC; give ORS."),
    ],
    "pending": [
        ("ഫലം വരുന്നതുവരെ കുടിവെള്ളം തിളപ്പിച്ച് ആറ്റി ഉപയോഗിക്കുക.", "Until the result arrives, boil drinking water and let it cool."),
        ("പാത്രങ്ങൾ അടച്ചുവയ്ക്കുക; കൈകൾ സോപ്പിട്ട് കഴുകുക.", "Keep containers covered; wash hands with soap."),
        ("വയറിളക്കം, പനി, മഞ്ഞപ്പിത്തം ഉണ്ടായാൽ ORS നൽകി പ്രാഥമികാരോഗ്യ കേന്ദ്രത്തിൽ കാണിക്കുക.", "For diarrhoea, fever or jaundice give ORS and see the PHC."),
    ],
}
VERDICT = {"safe": (SAFE_EN, SAFE_ML), "unsafe": (UNSAFE_EN, UNSAFE_ML), "pending": (PEND_EN, PEND_ML)}


def passcode_strip(r) -> str:
    """The small 'Your Observatory passcode' box (printed only when the run was made with --with-passcodes)."""
    st = r.get("pc_state")
    if not st:
        return ""
    from app import passcode_cards       # imported here: app.config reads the environment at import time
    code = r["hh_id"]
    url = passcode_cards.url_label(code)
    qr = passcode_cards.qr_svg(passcode_cards.page_url(code), 11, border=1)
    if st == "new":
        mid = (f"<span style='font-size:6.2pt'><b>നിങ്ങളുടെ ഒബ്സർവേറ്ററി പാസ്കോഡ്</b> / <b>Your Observatory passcode</b></span><br>"
               f"<span class='mono b' style='font-size:14pt;letter-spacing:.5mm'>{esc(r['passcode'])}</span>")
    else:
        mid = ("<span style='font-size:6.2pt'><b>നിങ്ങളുടെ ഒബ്സർവേറ്ററി പാസ്കോഡ്</b> / <b>Your Observatory passcode</b></span><br>"
               "<span style='font-size:6.6pt'>നേരത്തേ നൽകിയ കാർഡിലുണ്ട്; നഷ്ടപ്പെട്ടെങ്കിൽ ആശാ പ്രവർത്തകയോട് ചോദിക്കുക. "
               "<i>Already given on your card; if lost, ask your ASHA.</i></span>")
    right = (f"<span class='mono' style='font-size:6.4pt'>{esc(url)}</span><br>"
             "<span style='font-size:5.6pt'>\"ഇത് എന്റെ വീടാണ്\" / \"This is my home\" &rarr; passcode</span>")
    return (div(8, 121.6, 194, 11.8, "", "", "border:.35mm solid #000") +
            div(9, 122.1, 11, 11, "", qr) + div(22, 122.6, 104, 10.6, "", mid, "line-height:1.18") +
            div(128, 122.6, 73, 10.6, "", right, "line-height:1.3;text-align:right"))


def report_block(r, sample_mode=False) -> str:
    """One household report, sized 210 x 148.5 mm (A4 half)."""
    en, ml = VERDICT[r["overall"]]
    b = []
    b.append(div(8, 4.5, 118, 6, "", "<b>വീട്ടിലെ ജല പരിശോധനാ റിപ്പോർട്ട്</b>", "font-size:11pt"))
    b.append(div(8, 10.4, 118, 4, "", f"<b>Household water test report</b> &middot; {PROJECT_EN}", "font-size:7pt"))
    b.append(div(132, 4.5, 70, 9, "mono b c", esc(r["display"]), "font-size:11.5pt;line-height:9mm;border:.5mm solid #000"))
    who = " &middot; ".join(x for x in (esc(r["house_name"]), esc(r["head_name"])) if x)
    b.append(div(8, 16.5, 194, 5, "", f"<b>{esc(r['ward_label'])}</b>{(' - ' + esc(r['ward_name'])) if r['ward_name'] else ''}"
                                      f"{(' &middot; ' + who) if who else ''}", "font-size:8.6pt"))
    vstyle = {"unsafe": "background:#000;color:#fff", "safe": "border:.8mm solid #000", "pending": "border:.8mm dashed #000"}[r["overall"]]
    b.append(div(8, 22.5, 194, 12, "c", f"<b>{ml}</b> &nbsp;/&nbsp; <b>{en}</b>", f"font-size:15pt;line-height:12mm;{vstyle}"))
    # sample table
    y = 37
    heads = [(8, 38, "Bottle code / കുപ്പി കോഡ്"), (46, 24, "Collected / തീയതി"), (70, 30, "Source / സ്രോതസ്സ്"),
             (100, 102, "Result / ഫലം")]
    for x, w, t in heads:
        b.append(div(x, y, w, 5, "b", t, "font-size:6.6pt;border-bottom:.3mm solid #000"))
    y += 5.6
    shown = r["samples"][:(3 if r.get("pc_state") else 4)]      # the passcode strip needs the space of the 4th sample
    for s in shown:
        d = s["collected_on"].strftime("%d-%m-%Y") if s["collected_on"] else "-"
        sk = SOURCE_LABELS.get(s["source_kind"], (s["source_kind"] or "-", ""))
        ren, rml = result_words(s)
        bottle = ids.display_bottle(s["bottle"]) if ids.bottle_kind(s["bottle"]) == "w" else s["bottle"]
        b.append(div(8, y, 38, 9, "mono", esc(bottle), "font-size:8pt"))
        b.append(div(46, y, 24, 9, "", d, "font-size:7.4pt"))
        b.append(div(70, y, 30, 9, "", f"{sk[0]}<br><span style='font-size:6pt'>{sk[1]}</span>", "font-size:7.2pt;line-height:1.15"))
        b.append(div(100, y, 102, 9, "", f"<b>{esc(ren)}</b><br><span style='font-size:6.2pt'>{rml} {(' &middot; ' + esc(counts_text(s))) if s['status'] != 'pending' else ''}</span>",
                     "font-size:7.2pt;line-height:1.2"))
        y += 9.4
    if len(r["samples"]) > len(shown):
        b.append(div(8, y, 190, 4, "", f"+ {len(r['samples']) - len(shown)} more sample(s); ask your ASHA", "font-size:6.4pt"))
        y += 4.4
    y = max(y + 2, 62)
    b.append(div(8, y - 1.2, 194, 0, "", "", "border-top:.3mm solid #000"))
    b.append(div(8, y, 194, 4.6, "b", "എന്ത് ചെയ്യണം / What to do", "font-size:8.4pt"))
    yy = y + 5.2
    for ml_t, en_t in ADVICE[r["overall"]]:
        b.append(div(8, yy, 194, 8.4, "", f"&#9642; {ml_t}<br><span style='font-size:6.2pt;color:#222'>&nbsp;&nbsp;{en_t}</span>",
                     "font-size:6.9pt;line-height:1.22"))
        yy += 8.2 if r["overall"] != "unsafe" else 8.0
    b.append(passcode_strip(r))
    asha = (f"<b>{esc(r['asha_name'])}</b> {esc(r['asha_phone'])}" if r["asha_name"] or r["asha_phone"]
            else "പേര് / Name ______________________ &nbsp; ഫോൺ / Phone ____________________")
    b.append(div(8, 134, 194, 5, "", f"<b>ആശാ പ്രവർത്തക / Your ASHA:</b> {asha}", "font-size:7.4pt"))
    b.append(div(8, 141, 194, 5, "", f"{PROJECT_EN} &middot; MAGICS with CSIR-NIO &middot; result applies only to the sample taken on the date shown "
                                     f"&middot; {MT}", "font-size:5.2pt;color:#555"))
    return "".join(b)


def watermark(text, size_pt=60, rot=-28) -> str:
    head, _, tail = text.partition(" - ")
    return (f'<div style="left:0;top:0;width:100%;height:100%;display:flex;flex-direction:column;align-items:center;'
            f'justify-content:center;font-size:{size_pt}pt;font-weight:700;color:rgba(0,0,0,.13);transform:rotate({rot}deg);'
            f'pointer-events:none;letter-spacing:2mm;white-space:nowrap;z-index:9;line-height:1.05">{head}'
            f'<span style="font-size:.42em;letter-spacing:1mm">{tail}</span></div>')


def water_reports_html(rows, sample_mode=False, title_date="") -> str:
    pages = []
    for i in range(0, len(rows), 2):
        chunk = rows[i:i + 2]
        inner = []
        for j, r in enumerate(chunk):
            inner.append(f'<div style="left:0;top:{j * 148.5}mm;width:210mm;height:148.5mm">{report_block(r, sample_mode)}</div>')
        inner.append(div(0, 148.5, 210, 0, "", "", "border-top:.3mm dashed #666"))
        inner.append(div(2, 145.4, 60, 3, "", "&#9986; cut here / ഇവിടെ മുറിക്കുക", "font-size:5.4pt;color:#666"))
        if sample_mode:
            inner.append(watermark("SAMPLE - NOT REAL DATA", 80))
        pages.append(f'<div class="page" style="width:210mm;height:297mm">{"".join(inner)}</div>')
    return doc("@page{size:A4;margin:0}", "".join(pages))


CALL_ROWS = 24


def call_list_html(rows, sample_mode=False, rng="") -> str:
    unsafe = [r for r in rows if r["overall"] == "unsafe"]
    pages = []
    chunks = [unsafe[i:i + CALL_ROWS] for i in range(0, len(unsafe), CALL_ROWS)] or [[]]
    for pi, ch in enumerate(chunks):
        b = [div(10, 8, 190, 8, "", "<b>CONFIDENTIAL - coordinator only</b>", "font-size:13pt;border:.6mm solid #000;padding:1mm 3mm"),
             div(10, 19, 190, 6, "", "<b>Unsafe results - ASHA call list</b> / സുരക്ഷിതമല്ലാത്ത ഫലങ്ങൾ - ആശാ വിളി പട്ടിക", "font-size:11pt"),
             div(10, 26, 190, 4, "", f"{PROJECT_EN} &middot; contains names and phone numbers: do not display, share or leave unattended &middot; "
                                       f"{esc(rng)} &middot; page {pi + 1}/{len(chunks)}", "font-size:6.4pt;color:#333")]
        cols = [(10, 12, "Ward"), (22, 42, "Household"), (64, 44, "Head name"), (108, 30, "Phone"), (138, 48, "Result"), (186, 14, "Called")]
        y0 = 33
        for x, w, t in cols:
            b.append(div(x, y0, w, 6, "b", t, "font-size:7.4pt;border-bottom:.5mm solid #000"))
        for k, r in enumerate(ch):
            y = y0 + 7 + k * 10.2
            s = next((x for x in r["samples"] if x["status"] == "unsafe"), r["samples"][0])
            ren, _ = result_words(s)
            b.append(div(10, y, 12, 9, "", esc(str(r["ward_no"]) if r["ward_no"] is not None else "-"), "font-size:8pt;line-height:9mm"))
            b.append(div(22, y, 42, 9, "mono", esc(r["display"]), "font-size:7.2pt;line-height:9mm"))
            b.append(div(64, y, 44, 9, "", esc(r["head_name"] or "(not consented / unknown)"), "font-size:7.4pt;line-height:9mm;overflow:hidden;white-space:nowrap"))
            b.append(div(108, y, 30, 9, "", esc(r["phone"] or "-"), "font-size:8pt;line-height:9mm"))
            b.append(div(138, y, 48, 9, "", esc(ren.replace("Unsafe: ", "")), "font-size:7pt;line-height:9mm"))
            b.append(div(188, y + 1.2, 6.4, 6.4, "bx"))
            b.append(div(10, y + 9.4, 190, 0, "", "", "border-top:.2mm solid #999"))
        if not ch:
            b.append(div(10, 45, 190, 6, "", "No unsafe results in this selection.", "font-size:9pt"))
        if sample_mode:
            b.append(watermark("SAMPLE - NOT REAL DATA", 80))
        pages.append(f'<div class="page" style="width:210mm;height:297mm">{"".join(b)}</div>')
    return doc("@page{size:A4;margin:0}", "".join(pages))


# ---- demo database (sample mode and tests only; every name is obviously fake)
def demo_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import db as appdb, models as m
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False})
    appdb.Base.metadata.create_all(eng)
    S = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)()
    day = dt.date(2026, 12, 7)
    S.add(m.GeoDistrict(code="07", name_en="Ernakulam"))
    lsgi = m.GeoLsgi(district_code="07", lsgi_no="036", lsgi_type="gp", name_en="Edavanakkad", name_ml="എടവനക്കാട്")
    S.add(lsgi); S.flush()
    for no, nm in ((7, "SAMPLE ward seven"), (12, "SAMPLE ward twelve")):
        w = m.GeoWard(lsgi_id=lsgi.id, ward_no=f"{no:02d}", name_en=nm)
        S.add(w); S.flush()
        S.add(m.WardContact(ward_id=w.id, asha_name="SAMPLE ASHA", asha_phone="0000000000", asha_public_ok=(no == 7)))
    wards = {int(w.ward_no): w for w in S.query(m.GeoWard).all()}
    spec = [  # ward, house, status
        (7, 5, "unsafe_ecoli"), (7, 9, "safe"), (7, 14, "pending"), (12, 3, "unsafe_coli"), (12, 8, "safe"), (12, 21, "unsafe_pos")]
    for k, (wd, hs, st) in enumerate(spec, 1):
        code = ids.make_household(7, 36, wd, hs)
        S.add(m.Household(hh_id=code, code_scheme="kl", current_ward_id=wards[wd].id, issued_ward_id=wards[wd].id))
        S.add(m.HouseholdPII(hh_id=code, head_name=f"SAMPLE Head {k}", house_name=f"SAMPLE House {k}", phone=f"90000000{k:02d}"))
        bottle = ids.make_bottle(26, 100 + k)
        S.add(m.WaterSample(sample_id=bottle, bottle_code=bottle, hh_id=code, source=("open_well", "piped", "borewell")[k % 3], collected_on=day))
        S.add(m.SampleLink(sample_id=bottle, hh_id=code, method="scan"))
        if st == "unsafe_ecoli":
            S.add(m.LabResult(sample_id=bottle, method="nio_lab", positive=True, ecoli_cfu=24, coliform_cfu=110, tested_on=day))
        elif st == "unsafe_coli":
            S.add(m.LabResult(sample_id=bottle, method="aquadip", positive=True, ecoli_cfu=0, coliform_cfu=45, tested_on=day))
        elif st == "unsafe_pos":
            S.add(m.LabResult(sample_id=bottle, method="aquadip", positive=True, tested_on=day))   # presence only
        elif st == "safe":
            S.add(m.LabResult(sample_id=bottle, method="nio_lab", positive=False, ecoli_cfu=0, coliform_cfu=0, tested_on=day))
    # legacy household + legacy sample id + result with counts only
    S.add(m.Household(hh_id="CVB-014", code_scheme="legacy", site_code=None))
    S.add(m.WaterSample(sample_id="WS-000123", hh_id="CVB-014", source="public_well", collected_on=day))
    S.add(m.LabResult(sample_id="WS-000123", method="nio_lab", ecoli_cfu=3, coliform_cfu=None, tested_on=day))
    S.commit()
    return S


def attach_passcodes(db, rows, reset=False, by="cli:camp_pack"):
    """Give every household in the report rows a passcode, created now (see ext_passcode.ensure_passcodes). Rows get
    pc_state: 'new' with the plain code to print, or 'existing' when one was issued earlier and is left alone."""
    from app import ext_passcode
    issued, kept = ext_passcode.ensure_passcodes(db, [r["hh_id"] for r in rows], by, reset)
    for r in rows:
        if r["hh_id"] in issued:
            r["pc_state"], r["passcode"] = "new", ext_passcode.pretty(issued[r["hh_id"]])
        else:
            r["pc_state"] = "existing"
    return len(issued), len(kept)


def make_water_reports(db, out_dir, date_from=None, date_to=None, ward=None, sample=False,
                       with_passcodes=False, reset_passcodes=False):
    rows = collect_water_data(db, date_from, date_to, ward)
    if not rows:
        return None
    if with_passcodes:
        attach_passcodes(db, rows, reset_passcodes)
    rng = f"{date_from or 'start'} to {date_to or 'today'}" + (f" - ward {ward}" if ward else "")
    if sample:
        rng = "SAMPLE DATA"
    suffix = "SAMPLE" if sample else (f"{date_from or 'all'}_{date_to or 'all'}" + (f"_ward{ward}" if ward else ""))
    if with_passcodes:
        suffix += "_passcodes"
    p1 = fp.html_to_pdf(water_reports_html(rows, sample), os.path.join(out_dir, f"water_reports_{suffix}.pdf"))
    p2 = fp.html_to_pdf(call_list_html(rows, sample, rng), os.path.join(out_dir, f"asha_call_list_{suffix}.pdf"))
    return p1, p2, rows


# =====================================================================================================
# generators + CLI
# =====================================================================================================
def _range(first, last):
    if not (OP_MIN <= first <= last <= OP_MAX):
        raise SystemExit(f"OP range must satisfy {OP_MIN} <= first <= last <= {OP_MAX}")
    return first, last


def make_case_sheets(first=1, last=400, out_dir=OUT_DIR):
    _range(first, last)
    return fp.html_to_pdf(case_sheets_html(first, last), os.path.join(out_dir, f"case_sheets_OP{first:03d}-{last:03d}.pdf"))


def make_stickers(first=1, last=400, layout=DEFAULT_LAYOUT, guides=False, out_dir=OUT_DIR, dx=0.0, dy=0.0):
    _range(first, last)
    tag = "" if layout == DEFAULT_LAYOUT else f"{layout}up_"
    return fp.html_to_pdf(stickers_html(first, last, layout, guides, dx, dy),
                          os.path.join(out_dir, f"op_stickers_{tag}OP{first:03d}-{last:03d}.pdf"))


def make_counter_sheets(keys=None, out_dir=OUT_DIR):
    return [fp.html_to_pdf(counter_sheets_html(k), os.path.join(out_dir, f"counter_sheets_{k}.pdf")) for k in (keys or STATION_KEYS)]


def make_register(out_dir=OUT_DIR):
    return fp.html_to_pdf(register_html(), os.path.join(out_dir, "registration_register.pdf"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.camp_pack", description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=OUT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("case-sheets", "stickers"):
        p = sub.add_parser(name)
        p.add_argument("first", type=int, nargs="?", default=1)
        p.add_argument("last", type=int, nargs="?", default=400)
        if name == "stickers":
            p.add_argument("--layout", choices=list(LAYOUTS), default=DEFAULT_LAYOUT)
            p.add_argument("--guides", action="store_true", help="draw thin outlines (for a plain-paper alignment test)")
            p.add_argument("--dx", type=float, default=0.0, help="shift all labels right (mm) to correct printer offset")
            p.add_argument("--dy", type=float, default=0.0, help="shift all labels down (mm)")
    p = sub.add_parser("counter-sheets"); p.add_argument("--station", choices=STATION_KEYS)
    sub.add_parser("register"); sub.add_parser("templates")
    p = sub.add_parser("water-reports")
    p.add_argument("--from", dest="date_from", type=dt.date.fromisoformat)
    p.add_argument("--to", dest="date_to", type=dt.date.fromisoformat)
    p.add_argument("--ward", type=int)
    p.add_argument("--sample", action="store_true", help="use a built-in fake demo database, watermarked SAMPLE")
    p.add_argument("--with-passcodes", action="store_true",
                   help="print each household's passcode (created now for households with none; stored only as a hash)")
    p.add_argument("--reset-passcodes", action="store_true",
                   help="with --with-passcodes: also replace passcodes already issued (their old cards stop working)")
    sub.add_parser("all")
    a = ap.parse_args(argv)
    if a.cmd == "case-sheets":
        print(make_case_sheets(a.first, a.last, a.out))
    elif a.cmd == "stickers":
        print(make_stickers(a.first, a.last, a.layout, a.guides, a.out, a.dx, a.dy))
    elif a.cmd == "counter-sheets":
        print(*make_counter_sheets([a.station] if a.station else None, a.out), sep="\n")
    elif a.cmd == "register":
        print(make_register(a.out))
    elif a.cmd == "templates":
        print(*write_templates(), sep="\n")
    elif a.cmd == "water-reports":
        if a.sample:
            db = demo_session()
        else:
            from app.db import SessionLocal, init_db
            init_db()
            db = SessionLocal()
        res = make_water_reports(db, a.out, a.date_from, a.date_to, a.ward, a.sample, a.with_passcodes, a.reset_passcodes)
        if not res:
            raise SystemExit("No water samples found for that selection; nothing written. (--sample builds a watermarked demo.)")
        print(res[0], res[1], sep="\n")
        if a.with_passcodes:
            n_new = sum(1 for r in res[2] if r.get("pc_state") == "new")
            print(f"{n_new} passcode(s) created and printed; {len(res[2]) - n_new} household(s) already had one (not reprinted). "
                  "The printed sheet is the only place the plain codes exist.", file=sys.stderr)
    else:
        print(make_case_sheets(1, 400, a.out), make_stickers(1, 400, DEFAULT_LAYOUT, False, a.out), *make_counter_sheets(None, a.out),
              make_register(a.out), *write_templates(), sep="\n")
        db = demo_session()
        print(*make_water_reports(db, a.out, sample=True)[:2], sep="\n")


if __name__ == "__main__":
    main()
