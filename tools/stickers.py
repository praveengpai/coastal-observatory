"""Print-ready A4 sheets of QR ID stickers (3 x 8 = 24 per sheet, 70 x 37 mm labels).

    python -m tools.stickers person 1 240          # OBS-P-000001 .. OBS-P-000240
    python -m tools.stickers household CVB 1 120   # CVB-001 .. CVB-120
    python -m tools.stickers sample 1 480          # WS-000001 .. WS-000480
    python -m tools.stickers kl 07 045 012 1 120   # KL-07-045-012-0001-x .. 0120-x (household QR module)

KL household stickers: the QR holds only the URL {OBS_PUBLIC_BASE_URL}/h/{compact code}; a Code 128 barcode of
the compact code and the printed display code sit beside it. Print only codes in a household batch created on the
dashboard (Households & samples tab), or the stickers will be refused when activated.

Writes a PDF into ./stickers/. Never reuse a number range: keep a register of what was printed.
"""
import io
import os
import sys

import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

COLS, ROWS = 3, 8
LABEL_W, LABEL_H = 70 * mm, 37 * mm
TOP = (A4[1] - ROWS * LABEL_H) / 2

KINDS = {
    "person": ("Person ID - health card", lambda n, _: f"OBS-P-{n:06d}"),
    "household": ("Household ID - door or card", lambda n, site: f"{site}-{n:03d}"),
    "sample": ("Water sample bottle", lambda n, _: f"WS-{n:06d}"),
}


def qr_image(text):
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=1)
    q.add_data(text)
    q.make(fit=True)
    buf = io.BytesIO()
    q.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def make(kind, start, end, site=None, out_dir="stickers"):
    title, fmt = KINDS[kind]
    if kind == "household":
        if not site or not site.isalpha() or not 2 <= len(site) <= 4:
            raise SystemExit("Household stickers need a 2–4 letter site code, e.g. CVB.")
        site = site.upper()
        if end > 999:
            raise SystemExit("Household numbers go up to 999 per site.")
    os.makedirs(out_dir, exist_ok=True)
    codes = [fmt(n, site) for n in range(start, end + 1)]
    path = os.path.join(out_dir, f"{kind}-{codes[0]}-to-{codes[-1]}.pdf")
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{title}: {codes[0]} to {codes[-1]}")
    for i, code in enumerate(codes):
        pos = i % (COLS * ROWS)
        if i and pos == 0:
            c.showPage()
        col, row = pos % COLS, pos // COLS
        x = (A4[0] - COLS * LABEL_W) / 2 + col * LABEL_W
        y = A4[1] - TOP - (row + 1) * LABEL_H
        c.setStrokeGray(0.85)
        c.rect(x, y, LABEL_W, LABEL_H)
        qr = 29 * mm
        c.drawImage(qr_image(code), x + 4 * mm, y + (LABEL_H - qr) / 2, qr, qr)
        c.setFillGray(0)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(x + 36 * mm, y + LABEL_H / 2 + 2 * mm, code)
        c.setFont("Helvetica", 7)
        c.drawString(x + 36 * mm, y + LABEL_H / 2 - 4 * mm, title)
        c.drawString(x + 36 * mm, y + LABEL_H / 2 - 8 * mm, "One Health Observatory")
    c.save()
    return path, len(codes)


def make_kl(district, lsgi, ward, start, end, out_dir="stickers", base_url=None):
    """KL household stickers (brief section 3): QR = URL only, Code 128 of the compact code, display code."""
    from reportlab.graphics.barcode.code128 import Code128
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from app import ids
    base_url = (base_url or os.environ.get("OBS_PUBLIC_BASE_URL", "http://localhost:8000")).rstrip("/")
    if not (1 <= start <= end <= 9999):
        raise SystemExit("House numbers run 1-9999 and start must not be after end.")
    codes = [ids.make_household(district, lsgi, ward, n) for n in range(start, end + 1)]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"household-{codes[0]}-to-{codes[-1]}.pdf")
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"Household QR stickers: {ids.display_household(codes[0])} to {ids.display_household(codes[-1])}")
    for i, code in enumerate(codes):
        pos = i % (COLS * ROWS)
        if i and pos == 0:
            c.showPage()
        col, row = pos % COLS, pos // COLS
        x = (A4[0] - COLS * LABEL_W) / 2 + col * LABEL_W
        y = A4[1] - TOP - (row + 1) * LABEL_H
        c.setStrokeGray(0.85)
        c.rect(x, y, LABEL_W, LABEL_H)
        # QR (URL only) top-left, display code beside it, Code 128 of the compact code along the bottom
        qr = 23 * mm
        c.drawImage(qr_image(f"{base_url}/h/{code}"), x + 2.5 * mm, y + 12 * mm, qr, qr)
        c.setFillGray(0)
        text_x, room = x + 27 * mm, LABEL_W - 29 * mm
        disp = ids.display_household(code)
        size = 10.5
        while size > 6 and stringWidth(disp, "Helvetica-Bold", size) > room:
            size -= 0.25
        c.setFont("Helvetica-Bold", size)
        c.drawString(text_x, y + 28 * mm, disp)
        c.setFont("Helvetica", 6.5)
        c.drawString(text_x, y + 22.5 * mm, "Scan for ward water")
        c.drawString(text_x, y + 19.5 * mm, "results and alerts")
        c.drawString(text_x, y + 15 * mm, "One Health Observatory")
        c.drawString(text_x, y + 12.3 * mm, "MAGICS / CSIR-NIO")
        bar_w = 0.33 * mm
        bc = Code128(code, barHeight=7.5 * mm, barWidth=bar_w, quiet=False)
        if bc.width > LABEL_W - 6 * mm:
            bc = Code128(code, barHeight=7.5 * mm, barWidth=bar_w * (LABEL_W - 6 * mm) / bc.width, quiet=False)
        bc.drawOn(c, x + (LABEL_W - bc.width) / 2, y + 3 * mm)
    c.save()
    return path, len(codes)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "kl":
        if len(a) != 6:
            raise SystemExit("python -m tools.stickers kl DISTRICT LSGI WARD FIRST_HOUSE LAST_HOUSE")
        path, n = make_kl(*(int(x) for x in a[1:6]))
        print(f"{n} stickers → {path}")
        raise SystemExit(0)
    if not a or a[0] not in KINDS:
        raise SystemExit(__doc__)
    if a[0] == "household":
        path, n = make("household", int(a[2]), int(a[3]), site=a[1])
    else:
        path, n = make(a[0], int(a[1]), int(a[2]))
    print(f"{n} stickers → {path}")
