"""Shareable DEMO / TRAINING QR card for the showcase household (English + Malayalam).

    python -m tools.demo_qr_card                         # -> /home/claude/build/out/demo/ (or --out DIR)
    python -m tools.demo_qr_card --url https://demo.kcoh.in --out /tmp/cards

Writes
  demo_qr_card_a6.pdf     A6 portrait card to print (the card is drawn with Pillow, so Malayalam is shaped
                          correctly, and placed on the A6 page at 300 dpi)
  demo_qr_card.png        1080 x 1350 image for WhatsApp

The QR holds only <OBS_DEMO_PUBLIC_URL>/h/<showcase code>. The phone (9000000001) and the passcode on the card are
invented demo values; the passcode is derived from OBS_DEMO_PASSWORD_SEED exactly as the nightly seed sets it.
Fonts: OBS_FONT_MALAYALAM / OBS_FONT_BOLD may point to a .ttf with Malayalam glyphs (Noto Sans Malayalam is best);
otherwise common system fonts are tried (FreeSans covers Malayalam).
"""
import argparse
import io
import os

import qrcode
from PIL import Image, ImageDraw, ImageFont

from tools.demo_scenario import SHOWCASE, SHOWCASE_PHONE, demo_passcode
from app import ids

DEFAULT_URL = "https://demo.201-18-199-220.sslip.io"
DEFAULT_OUT = "/home/claude/build/out/demo"
CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMalayalamUI-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    "/usr/share/fonts/truetype/malayalam/Meera.ttf",
]
BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]
INK, TEAL, BAND, MUTED, PAPER = (18, 38, 46), (11, 103, 112), (246, 217, 168), (69, 90, 96), (255, 255, 255)

STEPS = [
    ("Scan the QR: see the public page of this (invented) home: ward water, alerts, tips, the camp.",
     "QR സ്കാൻ ചെയ്യുക: ഈ (സാങ്കൽപിക) വീടിന്റെ പൊതു പേജ് കാണുക: വാർഡിലെ വെള്ളം, അറിയിപ്പുകൾ, ക്യാമ്പ്."),
    ("Tap Login: phone {phone} and passcode {pc}. See the home's water report, camp visit and replies.",
     "ലോഗിൻ അമർത്തുക: ഫോൺ {phone}, പാസ്കോഡ് {pc}. വെള്ള റിപ്പോർട്ട്, ക്യാമ്പ്, മറുപടികൾ കാണുക."),
    ("Try Ask a question or Report an incident / a symptom.",
     "ഒരു ചോദ്യം ചോദിക്കുക, അല്ലെങ്കിൽ സംഭവം / ലക്ഷണം റിപ്പോർട്ട് ചെയ്യുക."),
    ("Staff then see it in the Queries inbox ({url}/queries, login magics.helpdesk).",
     "ജീവനക്കാർ അത് Queries ഇൻബോക്സിൽ കാണും (magics.helpdesk ആയി ലോഗിൻ)."),
]


def _font(size: int, bold: bool = False):
    env = os.environ.get("OBS_FONT_BOLD" if bold else "OBS_FONT_MALAYALAM")
    for path in ([env] if env else []) + (BOLD_CANDIDATES if bold else []) + CANDIDATES:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
            except (OSError, KeyError):
                return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _wrap(draw, text, font, width):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _qr_image(url: str, size: int) -> Image.Image:
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2, box_size=10)
    q.add_data(url)
    q.make(fit=True)
    return q.make_image(fill_color="black", back_color="white").convert("RGB").resize((size, size), Image.NEAREST)


def render(width: int, height: int, url: str, code: str = SHOWCASE, phone: str = SHOWCASE_PHONE,
           passcode: str | None = None) -> Image.Image:
    """The card at any size (proportions follow `width`)."""
    pc = passcode or demo_passcode(code)
    pc = f"{pc[:4]}-{pc[4:]}"
    s = width / 1080
    img = Image.new("RGB", (width, height), PAPER)
    d = ImageDraw.Draw(img)
    pad = int(54 * s)
    # band
    band_h = int(118 * s)
    d.rectangle([0, 0, width, band_h], fill=BAND)
    f_band = _font(int(44 * s), True)
    d.text((width / 2, int(36 * s)), "DEMO / TRAINING", font=f_band, fill=INK, anchor="mt")
    d.text((width / 2, int(84 * s)), "ഡെമോ / പരിശീലനം · invented data · സാങ്കൽപിക വിവരങ്ങൾ", font=_font(int(26 * s)),
           fill=INK, anchor="mt")
    y = band_h + int(30 * s)
    d.text((pad, y), "Kerala Coastal One Health Observatory", font=_font(int(36 * s), True), fill=TEAL)
    y += int(50 * s)
    d.text((pad, y), "Scan to see what a household sees · ഒരു വീട് കാണുന്നത് കാണാൻ സ്കാൻ ചെയ്യുക",
           font=_font(int(24 * s)), fill=MUTED)
    y += int(46 * s)
    qr_size = int(min(width - 2 * pad, height * 0.30))
    full = f"{url.rstrip('/')}/h/{code}"
    img.paste(_qr_image(full, qr_size), (int((width - qr_size) / 2), y))
    y += qr_size + int(14 * s)
    d.text((width / 2, y), ids.display_household(code), font=_font(int(40 * s), True), fill=INK, anchor="mt")
    y += int(52 * s)
    d.text((width / 2, y), full.replace("https://", ""), font=_font(int(22 * s)), fill=MUTED, anchor="mt")
    y += int(46 * s)
    f_en, f_ml, f_no = _font(int(27 * s)), _font(int(24 * s)), _font(int(30 * s), True)
    text_w = width - 2 * pad - int(56 * s)
    for i, (en, ml) in enumerate(STEPS, start=1):
        en = en.format(phone=phone, pc=pc, url=url.replace("https://", ""))
        ml = ml.format(phone=phone, pc=pc)
        d.ellipse([pad, y, pad + int(40 * s), y + int(40 * s)], fill=TEAL)
        d.text((pad + int(20 * s), y + int(20 * s)), str(i), font=f_no, fill=PAPER, anchor="mm")
        x = pad + int(56 * s)
        for line in _wrap(d, en, f_en, text_w):
            d.text((x, y), line, font=f_en, fill=INK)
            y += int(34 * s)
        for line in _wrap(d, ml, f_ml, text_w):
            d.text((x, y), line, font=f_ml, fill=MUTED)
            y += int(34 * s)
        y += int(12 * s)
    foot = "Invented home, phone and passcode for training. Never enter real patient data on the demo site."
    for line in _wrap(d, foot, _font(int(20 * s)), width - 2 * pad):
        d.text((pad, y), line, font=_font(int(20 * s)), fill=MUTED)
        y += int(26 * s)
    return img


def write(out_dir: str, url: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    png = os.path.join(out_dir, "demo_qr_card.png")
    render(1080, 1350, url).save(png, optimize=True)
    # A6 portrait 105 x 148 mm at 300 dpi = 1240 x 1748 px
    from reportlab.lib.pagesizes import A6
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    card = render(1240, 1748, url)
    buf = io.BytesIO()
    card.save(buf, format="PNG")
    buf.seek(0)
    pdf = os.path.join(out_dir, "demo_qr_card_a6.pdf")
    c = canvas.Canvas(pdf, pagesize=A6)
    c.setTitle(f"DEMO / TRAINING household QR card {ids.display_household(SHOWCASE)}")
    c.drawImage(ImageReader(buf), 0, 0, width=A6[0], height=A6[1])
    c.showPage()
    c.save()
    return {"png": png, "pdf": pdf, "url": f"{url.rstrip('/')}/h/{SHOWCASE}", "code": SHOWCASE}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=os.environ.get("OBS_DEMO_PUBLIC_URL") or DEFAULT_URL)
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    out = write(a.out, a.url)
    print(f"{out['pdf']}\n{out['png']}\nQR -> {out['url']}")
    return out


if __name__ == "__main__":
    main()
