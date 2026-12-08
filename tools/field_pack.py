"""Field print pack: paper labels and forms for water-sampling days (HTML -> PDF via headless Chromium).

    python -m tools.field_pack bottles 1 300     # paired bottle barcode sheets + register CSV
    python -m tools.field_pack addon             # MAGICS add-on form, 2 copies per A4
    python -m tools.field_pack slip              # household slip, 4 per A4
    python -m tools.field_pack all               # bottles 1-300 + addon + slip

Output goes to /home/claude/build/out/ (override with --out DIR).

Why HTML + Chromium: reportlab cannot shape Malayalam conjuncts; Chromium (HarfBuzz) can. The Malayalam font
is looked up in tools/fonts/ first, then the system (FreeSerif/FreeSans have full Malayalam coverage; Noto Sans
Malayalam is preferred if you drop it into tools/fonts/ as NotoSansMalayalam-Regular.ttf / -Bold.ttf).
Barcodes are Code 128 drawn as inline SVG from reportlab's own encoder (vector, crisp at any print size).
Malayalam text is machine-assisted translation; English is the reference.
"""
import argparse
import csv
import datetime as dt
import html
import os
import sys

from reportlab.graphics.barcode.code128 import Code128

from app import ids

OUT_DIR = "/home/claude/build/out"
PROJECT_EN = "Kerala Coastal One Health Observatory"
PROJECT_ML = "കേരള തീര ഏക-ആരോഗ്യ നിരീക്ഷണ കേന്ദ്രം"
MT = "machine-assisted translation"

# Label sheet: A4, 2 columns x 7 rows of 99.1 x 38.1 mm (Avery L7163 / common Indian A4 "14 up").
LBL_W, LBL_H, COLS, ROWS = 99.1, 38.1, 2, 7
MARGIN_L, MARGIN_T = 4.65, 15.15
MODULE_MM = 0.40          # narrowest bar; phone scanners need >= 0.33 mm
QUIET_MODULES = 10        # Code 128 spec minimum quiet zone

_FONT_DIRS = [os.path.join(os.path.dirname(__file__), "fonts"), "/usr/share/fonts/truetype/freefont"]


def font_css() -> str:
    """@font-face rules for Malayalam: tools/fonts/Noto* if present, else FreeSerif/FreeSans (system)."""
    here = _FONT_DIRS[0]
    noto = [os.path.join(here, f) for f in ("NotoSansMalayalam-Regular.ttf", "NotoSansMalayalam-Bold.ttf")]
    if all(os.path.exists(p) for p in noto):
        reg, bold = noto
    else:
        reg = "/usr/share/fonts/truetype/freefont/FreeSans.ttf"
        bold = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
        if not os.path.exists(reg):
            print("warning: no Malayalam font file found; Malayalam may not render", file=sys.stderr)
    return (f"@font-face{{font-family:'MLF';font-weight:400;src:url('file://{reg}')}}"
            f"@font-face{{font-family:'MLF';font-weight:700;src:url('file://{bold}')}}")


# ---------- barcode ----------
def code128_modules(text: str) -> list:
    """Return [(x, width)] of the dark bars in module units (no quiet zone), via reportlab's encoder."""
    b = Code128(text, quiet=False)
    b.validate()
    b.encode()
    b.decompose()
    x, bars = 0, []
    for ch in b.decomposed:
        w = ord(ch.upper()) - 64
        if ch.isupper():
            bars.append((x, w))
        x += w
    return bars, x


def barcode_svg(text: str, module_mm: float = MODULE_MM, height_mm: float = 13.0) -> str:
    bars, total = code128_modules(text)
    full = total + 2 * QUIET_MODULES
    rects = "".join(f'<rect x="{QUIET_MODULES + x}" y="0" width="{w}" height="1"/>' for x, w in bars)
    return (f'<svg class="bc" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full} 1" '
            f'preserveAspectRatio="none" shape-rendering="crispEdges" '
            f'style="width:{full * module_mm:.3f}mm;height:{height_mm}mm"><rect x="0" y="0" width="{full}" height="1" fill="#fff"/>'
            f'<g fill="#000">{rects}</g></svg>')


# ---------- chromium ----------
def html_to_pdf(html_text: str, pdf_path: str):
    from playwright.sync_api import sync_playwright
    os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
    tmp = pdf_path + ".html"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(html_text)
    try:
        with sync_playwright() as p:
            br = p.chromium.launch()
            pg = br.new_page()
            pg.goto("file://" + tmp)
            pg.evaluate("document.fonts.ready")
            pg.pdf(path=pdf_path, prefer_css_page_size=True, print_background=True)
            br.close()
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return pdf_path


BASE_CSS = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{font-family:'MLF','FreeSans','DejaVu Sans',sans-serif;color:#000;-webkit-print-color-adjust:exact}
.page{position:relative;width:210mm;height:297mm;overflow:hidden;page-break-after:always;break-after:page}
.page:last-child{page-break-after:auto;break-after:auto}
.tiny{font-size:5.5pt;color:#555}
"""


# ---------- 1. bottle pairs ----------
def bottle_codes(first: int, last: int, year2: int = 26):
    return [ids.make_bottle(year2, n) for n in range(first, last + 1)]


def bottle_label(code: str, kind: str) -> str:
    disp = ids.display_bottle(code)
    if kind == "A":
        tag_en, tag_ml, cls = "Bottle", "കുപ്പി", "tagA"
    else:
        tag_en, tag_ml, cls = "Household copy", "വീട്ടുകാർക്ക്", "tagB"
    return (f'<div class="lbl"><div class="tag {cls}">{tag_en} / {tag_ml}</div>'
            f'{barcode_svg(code)}<div class="disp">{disp}</div>'
            f'<div class="proj">{PROJECT_EN}</div></div>')


def bottles_html(first, last, year2=26) -> str:
    codes = bottle_codes(first, last, year2)
    per_page = ROWS  # one pair per row
    pages = [codes[i:i + per_page] for i in range(0, len(codes), per_page)]
    css = BASE_CSS + font_css() + f"""
.lbl{{position:absolute;width:{LBL_W}mm;height:{LBL_H}mm;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}}
.tag{{font-size:8pt;font-weight:700;padding:.3mm 2.5mm;border-radius:1mm;margin-bottom:.8mm}}
.tagA{{background:#000;color:#fff}} .tagB{{border:.4mm solid #000}}
.disp{{font-family:'DejaVu Sans Mono','Liberation Mono',monospace;font-weight:700;font-size:17pt;letter-spacing:.3pt;line-height:1;margin-top:.8mm}}
.proj{{font-size:6pt;margin-top:.8mm;color:#222}}
.note{{position:absolute;font-size:6.5pt;color:#333}}
"""
    body = []
    for pi, chunk in enumerate(pages):
        cells = []
        for r, code in enumerate(chunk):
            y = MARGIN_T + r * LBL_H
            for c, kind in enumerate("AB"):
                x = MARGIN_L + c * LBL_W
                cells.append(f'<div style="position:absolute;left:{x}mm;top:{y}mm">{bottle_label(code, kind)}</div>')
        first_c = ids.display_bottle(chunk[0]); last_c = ids.display_bottle(chunk[-1])
        foot = (f'<div class="note" style="left:{MARGIN_L}mm;bottom:5mm">Page {pi + 1}/{len(pages)} &middot; '
                f'{first_c} to {last_c} &middot; left = bottle, right = household copy &middot; '
                f'{PROJECT_EN}</div>')
        head = ""
        if pi == 0:
            head = (f'<div class="note" style="left:{MARGIN_L}mm;top:3mm;width:200mm">'
                    f'LAYOUT: A4, 2 columns x 7 rows, labels 99.1 x 38.1 mm (Avery L7163 / "14-up" compatible). '
                    f'Print at 100% (no "fit to page"). Use WATERPROOF WHITE VINYL / polyester laser or inkjet label paper. '
                    f'Test-scan one label with a phone before printing the batch. Do not reprint a serial range already used.</div>')
        body.append(f'<div class="page">{head}{"".join(cells)}{foot}</div>')
    return f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>{"".join(body)}</body></html>'


def make_bottles(first=1, last=300, year2=26, out_dir=OUT_DIR):
    if not (1 <= first <= last <= 999999):
        raise SystemExit("serial range must satisfy 1 <= first <= last <= 999999")
    tag = f"W{year2:02d}-{first:06d}_{last:06d}"
    pdf = html_to_pdf(bottles_html(first, last, year2), os.path.join(out_dir, f"bottle_pairs_{tag}.pdf"))
    csv_path = os.path.join(out_dir, f"bottle_register_{tag}.csv")
    today = dt.date.today().isoformat()
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "display", "serial", "printed_on"])
        for n in range(first, last + 1):
            c = ids.make_bottle(year2, n)
            w.writerow([c, ids.display_bottle(c), n, today])
    return pdf, csv_path


# ---------- 2. add-on form ----------
def tb(n=1):  # tick box
    return '<span class="box"></span>' * n


def fld(ml, en, extra_cls="", style=""):
    return (f'<div class="f {extra_cls}" style="{style}"><div class="q"><b>{ml}</b> <span class="en">{en}</span></div>'
            f'<div class="line"></div></div>')


def yn(ml_y="അതെ", en_y="Yes", ml_n="ഇല്ല", en_n="No"):
    return f'<span class="yn">{tb()} {ml_y} / {en_y}</span><span class="yn">{tb()} {ml_n} / {en_n}</span>'


SOURCES = [("പൈപ്പ് വെള്ളം", "Piped"), ("തുറന്ന കിണർ", "Open well"), ("കുഴൽക്കിണർ", "Borewell"),
           ("പൊതു കിണർ", "Public well"), ("പൊതു ടാപ്പ്", "Public tap"), ("ടാങ്കർ", "Tanker"),
           ("സമ്പ് / ടാങ്ക്", "Sump / overhead tank"), ("കുളം", "Pond"), ("മറ്റുള്ളവ", "Other")]
SYMPTOMS = [("വയറിളക്കം", "Diarrhoea"), ("ഛർദ്ദി", "Vomiting"), ("പനി", "Fever"), ("മഞ്ഞപ്പിത്തം", "Jaundice")]


def addon_half() -> str:
    src = "".join(f'<div class="src">{tb()} <b>{m}</b><br><span class="en">{e}</span></div>' for m, e in SOURCES)
    sym = "".join(f'<span class="sym">{tb()} <b>{m}</b> <span class="en">{e}</span></span>' for m, e in SYMPTOMS)
    return f"""
<div class="half">
 <div class="hdr">
  <div class="ttl"><b>MAGICS അധിക ഫോം</b> / MAGICS add-on form<br>
   <span class="tiny">{PROJECT_EN} &middot; ജലസാമ്പിൾ ദിനം &middot; Malayalam: {MT}</span></div>
  <div class="hhbox"><div class="bl"><b>വീടിന്റെ കോഡ്</b> / Household code<br><span class="tiny">QR കോപ്പി ഇവിടെ ഒട്ടിക്കുക അല്ലെങ്കിൽ കോഡ് പിന്നീട് എഴുതുക<br>Stick household QR copy, or write code later</span></div></div>
 </div>
 <div class="row">
  {fld("തീയതി","Date","w1")}
  {fld("ശേഖരിച്ചയാൾ","Collector","w2")}
  {fld("മൊബൈൽ നമ്പർ","Mobile","w2")}
 </div>
 <div class="row">
  {fld("വീട്ടുകാരുടെ/കുടുംബനാഥന്റെ പേര്","Head of household name","w3")}
  {fld("വീട്ടുപേര് / നമ്പർ","House name / number","w3")}
 </div>
 <div class="row">
  {fld("അടയാളം (ഫ്ലാറ്റ് ആണെങ്കിൽ കെട്ടിടം + ഫ്ലാറ്റ് നമ്പർ)","Landmark (flats: building + flat no.)","w1")}
 </div>
 <div class="row cons">
  <div class="consent"><b>സമ്മതം:</b> ജലപരിശോധനയ്ക്കും ആരോഗ്യ വിവരങ്ങൾ ശേഖരിക്കാനും ഞാൻ സമ്മതിക്കുന്നു; വിവരങ്ങൾ രഹസ്യമായിരിക്കും.<br>
   <span class="en"><b>Consent:</b> I agree to the water test and to health information being collected; it stays confidential.</span></div>
  <div class="ynbig">{yn()}</div>
 </div>
 <div class="row nums">
  <div class="n"><span class="qn"><b>വീട്ടിലെ ആകെ അംഗങ്ങൾ</b><br><span class="en">Members total</span></span><span class="sq"></span></div>
  <div class="n"><span class="qn"><b>5 വയസ്സിൽ താഴെ</b><br><span class="en">Under 5</span></span><span class="sq"></span></div>
  <div class="n"><span class="qn"><b>60 വയസ്സിനു മുകളിൽ</b><br><span class="en">Over 60</span></span><span class="sq"></span></div>
  <div class="n"><span class="qn"><b>ഈ വെള്ളം പങ്കിടുന്ന വീടുകൾ</b><br><span class="en">Households sharing source</span></span><span class="sq"></span></div>
 </div>
 <div class="row two">
  <div class="srcwrap"><div class="q"><b>കുപ്പിയിൽ എടുത്ത വെള്ളം ഏത് സ്രോതസ്സിൽ നിന്ന്? (ഒന്ന് ടിക്ക് ചെയ്യുക)</b><br><span class="en">Which source went into the bottle? (tick one)</span></div>
   <div class="srcgrid">{src}</div></div>
  <div class="stk">
   <div class="q"><b>കുപ്പിയുടെ ബാർകോഡ് കോപ്പി ഒട്ടിക്കുക (2 വരെ)</b><br><span class="en">Stick bottle barcode copy here (up to 2)</span></div>
   <div class="stkboxes"><div class="sb"></div><div class="sb"></div></div>
   <div class="nio"><b>NIO ആപ്പ് റെക്കോർഡ് നമ്പർ</b> <span class="en">NIO app record no.</span><div class="line"></div></div>
  </div>
 </div>
 <div class="ill">
  <div class="q"><b>കഴിഞ്ഞ 2 ആഴ്ചയിൽ വീട്ടിൽ ആർക്കെങ്കിലും ഉണ്ടായോ?</b> <span class="en">In the last 2 weeks did anyone in the house have:</span></div>
  <div class="symrow">{sym}<span class="ynbig inl">{yn()}</span></div>
  <div class="nums2">
   <div class="n2"><span class="qn"><b>എത്ര പേർക്ക്</b> <span class="en">How many people</span></span><span class="sq"></span></div>
   <div class="n2"><span class="qn"><b>നഷ്ടപ്പെട്ട ജോലിദിനങ്ങൾ</b> <span class="en">Workdays lost</span></span><span class="sq"></span></div>
   <div class="n2"><span class="qn"><b>നഷ്ടപ്പെട്ട സ്കൂൾ ദിനങ്ങൾ</b> <span class="en">School days lost</span></span><span class="sq"></span></div>
  </div>
 </div>
</div>"""


def addon_html() -> str:
    css = BASE_CSS + font_css() + """
.half{position:absolute;left:0;width:210mm;height:148.5mm;padding:4mm 6mm 3mm;font-size:8pt;line-height:1.15}
.half.top{top:0} .half.bot{top:148.5mm}
.en{font-size:6.8pt;color:#333}
.hdr{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:1.5mm}
.ttl{font-size:10pt}
.hhbox{width:92mm;height:15mm;border:.5mm solid #000;padding:1mm 1.5mm}
.hhbox .bl{font-size:7pt}
.row{display:flex;gap:3mm;margin-bottom:2.2mm}
.f{flex:1}.f.w1{flex:1}.f.w2{flex:2}.f.w3{flex:3}
.q{font-size:7.6pt}
.line{border-bottom:.3mm solid #000;height:6.6mm}
.box{display:inline-block;width:6mm;height:6mm;border:.45mm solid #000;vertical-align:middle;margin-right:1mm}
.yn{display:inline-block;margin-right:3mm;font-size:8pt;white-space:nowrap}
.cons{align-items:center;border:.3mm solid #000;padding:1mm 1.5mm;gap:2mm}
.consent{flex:1;font-size:7.4pt}
.ynbig{white-space:nowrap}
.ynbig.inl{margin-left:auto}
.nums{gap:2mm}
.n{flex:1;display:flex;align-items:center;gap:1.5mm;border:.3mm solid #000;padding:.8mm 1.2mm}
.n .qn{flex:1;font-size:7pt}
.sq{display:inline-block;width:13mm;height:8mm;border:.4mm solid #000;flex:none}
.two{align-items:stretch}
.srcwrap{flex:1.35}
.srcgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:1mm 1.5mm;margin-top:1mm}
.src{font-size:7.4pt;line-height:1.1}
.stk{flex:1}
.stkboxes{display:flex;gap:2mm;margin:1mm 0}
.sb{flex:1;height:19mm;border:.4mm dashed #000}
.nio{font-size:7.4pt}
.ill{border:.3mm solid #000;padding:1mm 1.5mm}
.symrow{display:flex;align-items:center;gap:3mm;margin:1mm 0}
.sym{font-size:7.8pt;white-space:nowrap}
.nums2{display:flex;gap:3mm;margin-top:.5mm}
.n2{flex:1;display:flex;align-items:center;gap:1.5mm}
.n2 .qn{flex:1;font-size:7pt;line-height:1.1}
.cut{position:absolute;left:0;top:148.5mm;width:210mm;border-top:.3mm dashed #666;z-index:5}
.cutl{position:absolute;left:2mm;top:145.8mm;font-size:6pt;color:#666}
"""
    half = addon_half()
    page = (f'<div class="page"><div class="top">{half.replace("class=\"half\"", "class=\"half top\"", 1)}</div>'
            f'<div class="bot">{half.replace("class=\"half\"", "class=\"half bot\"", 1)}</div>'
            f'<div class="cut"></div><div class="cutl">&#9986; cut here / ഇവിടെ മുറിക്കുക</div></div>')
    return f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>{page}</body></html>'


def make_addon(out_dir=OUT_DIR):
    return html_to_pdf(addon_html(), os.path.join(out_dir, "addon_form_A4.pdf"))


# ---------- 3. household slip ----------
def slip_one() -> str:
    return f"""
<div class="slip">
 <div class="st"><b>നിങ്ങളുടെ വെള്ളത്തിന്റെ സാമ്പിൾ എടുത്തിട്ടുണ്ട്</b><br>
  <span class="en2">Your water sample has been taken</span></div>
 <div class="top2">
  <div class="qrbox"><span>വീടിന്റെ QR കോപ്പി ഇവിടെ ഒട്ടിക്കുക<br><span class="en">Stick the house QR SLIP COPY here</span></span></div>
  <div class="side">
   <b>ഈ QR സ്കാൻ ചെയ്താൽ നിങ്ങളുടെ വാർഡിലെ വെള്ളത്തിന്റെ വിവരങ്ങൾ കാണാം.</b><br>
   <span class="en">Scan this QR (or the one on your wall) for your ward's water updates and health tips.</span>
   <div class="bcode">കുപ്പി കോഡ് / Bottle code:<br>W26-________-___</div>
  </div>
 </div>
 <div class="rep"><b>വെള്ളത്തിന്റെ പരിശോധനാഫലം ആരോഗ്യ ക്യാമ്പിൽ ലഭിക്കും.</b><br>
  <span class="en">Your water report will be given at the health camp.</span></div>
 <div class="boil"><b>റിപ്പോർട്ട് വരുന്നതുവരെ കുടിക്കാനുള്ള വെള്ളം തിളപ്പിച്ച് ആറ്റി ഉപയോഗിക്കുക.</b><br>
  <span class="en">Until the report comes, boil drinking water and let it cool.</span></div>
 <div class="camp"><b>ആരോഗ്യ ക്യാമ്പിലേക്ക് ക്ഷണം</b> &middot; <span class="en">Health camp invitation</span>
  <div class="cd">ഞായർ, 2026 ഡിസംബർ 13 &middot; <span class="en">Sunday 13 December 2026</span></div>
  സ്ഥലം: <b>എസ്.പി. സഭ എൽ.പി. സ്കൂൾ, വൈപ്പിൻ</b> &middot; <span class="en">Venue: SP Sabha LP School, Vypin</span><br>
  സമയം: രാവിലെ 9 മുതൽ ഉച്ചയ്ക്ക് 2 വരെ &middot; <span class="en">Time: 9 am to 2 pm</span><br>
  <b>രജിസ്ട്രേഷൻ 12:30-ന് അവസാനിക്കും</b> &middot; <span class="en">Registration closes at 12:30 pm</span><br>
  വിവരങ്ങൾക്ക് നിങ്ങളുടെ ആശാ പ്രവർത്തകയെ ബന്ധപ്പെടുക &middot; <span class="en">For details, contact your ASHA</span>
  <div class="bring"><b>ഈ സ്ലിപ്പ് ക്യാമ്പിൽ കൊണ്ടുവരിക</b> &middot; <span class="en">Bring this slip to the camp</span></div>
 </div>
 <div class="tiny" style="margin-top:2mm">{PROJECT_EN} &middot; MAGICS &middot; CSIR-NIO &middot; Malayalam: {MT}</div>
</div>"""


def slip_html() -> str:
    css = BASE_CSS + font_css() + """
.slip{position:absolute;width:105mm;height:148.5mm;padding:5mm 6mm 3mm;font-size:9pt;line-height:1.22}
.en{font-size:7.6pt;color:#333}.en2{font-size:10.5pt}
.st{font-size:11pt;text-align:center;margin-bottom:2mm;padding-bottom:1.5mm;border-bottom:.4mm solid #000}
.top2{display:flex;gap:2.5mm;align-items:stretch}
.qrbox{flex:none;width:67mm;height:37mm;border:.45mm dashed #000;display:flex;align-items:center;justify-content:center;text-align:center;font-size:7.4pt;color:#555}
.side{flex:1;font-size:7.8pt;line-height:1.2}
.bcode{margin-top:1.5mm;font-size:8pt;font-weight:700}
.rep{margin:2.5mm 0;font-size:8.8pt}
.boil{margin:2mm 0;padding:1.8mm;border:.5mm solid #000;font-size:9pt}
.camp{font-size:7.6pt;border:.3mm solid #000;padding:1.5mm 2mm;line-height:1.3}
.cd{font-size:10pt;margin:1.5mm 0;font-weight:700}
.bring{margin-top:1mm;border-top:.3mm solid #000;padding-top:1mm}
.cv{position:absolute;left:105mm;top:0;height:297mm;border-left:.3mm dashed #666}
.ch{position:absolute;top:148.5mm;left:0;width:210mm;border-top:.3mm dashed #666}
"""
    pos = [(0, 0), (105, 0), (0, 148.5), (105, 148.5)]
    slips = "".join(f'<div style="position:absolute;left:{x}mm;top:{y}mm">{slip_one()}</div>' for x, y in pos)
    page = f'<div class="page">{slips}<div class="cv"></div><div class="ch"></div></div>'
    return f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>{page}</body></html>'


def make_slip(out_dir=OUT_DIR):
    return html_to_pdf(slip_html(), os.path.join(out_dir, "household_slip_A4.pdf"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.field_pack", description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=OUT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bottles"); b.add_argument("first", type=int); b.add_argument("last", type=int)
    b.add_argument("--year", type=int, default=26)
    sub.add_parser("addon"); sub.add_parser("slip"); sub.add_parser("all")
    a = ap.parse_args(argv)
    if a.cmd == "bottles":
        print(*make_bottles(a.first, a.last, a.year, a.out), sep="\n")
    elif a.cmd == "addon":
        print(make_addon(a.out))
    elif a.cmd == "slip":
        print(make_slip(a.out))
    else:
        print(*make_bottles(1, 300, 26, a.out), make_addon(a.out), make_slip(a.out), sep="\n")


if __name__ == "__main__":
    main()
