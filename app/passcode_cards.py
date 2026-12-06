"""Printable household passcode cards (HTML only; tools/passcode_cards.py turns the sheet into a PDF).

Each card holds the household display code, the passcode, a QR to the household page (the QR holds only the URL,
never the passcode), and short Malayalam / English instructions. 8 cards per A4 sheet (2 x 4, 105 x 74.25 mm),
with dashed cut lines. Malayalam text is machine-assisted; English is the reference.
"""
import html
import re

import qrcode
from qrcode.constants import ERROR_CORRECT_M

from . import config

PER_PAGE = 8
MT = "Malayalam: machine-assisted translation"


def page_url(code: str) -> str:
    return f"{config.PUBLIC_BASE_URL}/h/{code}"


def url_label(code: str) -> str:
    """The address as printed for people to type: no scheme."""
    return re.sub(r"^https?://", "", page_url(code))


def qr_svg(text: str, size_mm: float, border: int = 2) -> str:
    q = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=0, box_size=1)
    q.add_data(text)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    parts = []
    for y, row in enumerate(m):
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


CSS = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{font-family:'MLF','FreeSans','Noto Sans Malayalam','DejaVu Sans',sans-serif;color:#000;-webkit-print-color-adjust:exact}
.sheet{width:210mm;height:297mm;display:grid;grid-template-columns:105mm 105mm;grid-template-rows:repeat(4,74.25mm);
  page-break-after:always;break-after:page;overflow:hidden}
.sheet:last-child{page-break-after:auto;break-after:auto}
.card{border:.25mm dashed #777;padding:5mm 6mm;display:flex;flex-direction:column;overflow:hidden}
.card .brand{font-size:7.4pt;line-height:1.25}
.card .brand b{font-size:8.4pt}
.card .row{display:flex;gap:4mm;margin-top:2mm;align-items:center}
.card .hh{font-family:'DejaVu Sans Mono','Liberation Mono',monospace;font-size:8.6pt;font-weight:700}
.card .lbl{font-size:7pt;margin-top:2.2mm}
.card .pc{font-family:'DejaVu Sans Mono','Liberation Mono',monospace;font-size:20pt;font-weight:700;letter-spacing:.6mm;
  border:.6mm solid #000;padding:1mm 3mm;display:inline-block;margin-top:.8mm}
.card .url{font-family:'DejaVu Sans Mono','Liberation Mono',monospace;font-size:6.2pt;margin-top:1.4mm;word-break:break-all}
.card ol{margin:1.6mm 0 0;padding-left:4.2mm;font-size:6.7pt;line-height:1.25}
.card .keep{font-size:6.2pt;margin-top:auto;color:#222;line-height:1.25}
.card .mt{font-size:4.8pt;color:#666}
.one{width:105mm;height:74.25mm}
"""


def _e(s) -> str:
    return html.escape(str(s or ""))


def card_html(item: dict) -> str:
    """item: {"hh_id": compact code, "display": printed code, "passcode": "K7QM-3XTP"}."""
    code = item["hh_id"]
    return (
        '<div class="card">'
        '<div class="brand"><b>കേരള തീരദേശ വൺ ഹെൽത്ത് ഒബ്സർവേറ്ററി</b><br>'
        'Kerala Coastal One Health Observatory &middot; MAGICS with CSIR-NIO</div>'
        f'<div class="row"><div>{qr_svg(page_url(code), 25)}</div>'
        f'<div><div class="hh">{_e(item.get("display") or code)}</div>'
        '<div class="lbl"><b>നിങ്ങളുടെ പാസ്കോഡ്</b> / Your passcode</div>'
        f'<div class="pc">{_e(item["passcode"])}</div>'
        f'<div class="url">{_e(url_label(code))}</div></div></div>'
        '<ol>'
        '<li>QR സ്കാൻ ചെയ്യുക അല്ലെങ്കിൽ മുകളിലെ വിലാസം തുറക്കുക. / Scan the QR or open the address above.</li>'
        '<li>"ഇത് എന്റെ വീടാണ്" അമർത്തി പാസ്കോഡ് നൽകുക. / Tap "This is my home" and enter the passcode.</li>'
        '</ol>'
        '<div class="keep">ഈ കാർഡ് സൂക്ഷിക്കുക, മറ്റുള്ളവർക്ക് നൽകരുത്. നഷ്ടപ്പെട്ടാൽ ആശാ പ്രവർത്തകയോട് പുതിയ കോഡ് ചോദിക്കുക.<br>'
        'Keep this card safe and do not share it. If lost, ask your ASHA for a new code.</div>'
        f'<div class="mt">{MT}</div></div>')


def sheet_html(items: list, font_css: str = "") -> str:
    """A4 sheets of 8 cards each."""
    pages = []
    for i in range(0, max(len(items), 1), PER_PAGE):
        chunk = items[i:i + PER_PAGE]
        cards = "".join(card_html(it) for it in chunk) + '<div class="card" style="border:0"></div>' * (PER_PAGE - len(chunk))
        pages.append(f'<div class="sheet">{cards}</div>')
    return f'<!doctype html><html><head><meta charset="utf-8"><title>Passcode cards</title><style>{font_css}{CSS}</style></head><body>{"".join(pages)}</body></html>'
