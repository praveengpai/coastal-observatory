"""Print pack for one panchayat's water-sampling batch on Novajet 48-up label sheets (48 x 24 mm, 4 x 12 per A4).

    python -m tools.ward_batch_pack edavanakkad --houses-per-ward 16 --bottle-first 301 --bottle-count 216

Writes into --out (default ./batch_pack):
  1. House_QR_sheets.pdf   one sheet per ward: 16 houses x 3 copies (SCAN ME for the wall, SLIP copy, REGISTER copy).
                           Each house's three copies are stacked in one column, so they are never mixed up.
  2. Bottle_sheets.pdf     24 bottles per sheet: each row = bottle A, its REGISTER twin, bottle B, its twin.
  3. Register.pdf          per ward, 8 rows a page: stick the house REGISTER copy and the bottle REGISTER copy side
                           by side; this row is the paper link between the house and the bottle.
  4. batch_codes.csv       every printed code (for checking and for tools.register_batches).

House QRs encode HTTPS://KCOH.IN/H/<code> in capitals (QR alphanumeric mode: a smaller code that still scans at 21 mm).
Register the same ranges in the database with tools.register_batches before stickers are used.
"""
import argparse
import csv
import os

import qrcode
from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app import ids

PANCHAYATS = {
    "edavanakkad": {
        "name": "Edavanakkad", "district": 7, "lsgi": 36,
        "wards": ["Kadappuram", "Mayabazar", "Chathangad", "FHC", "Panchayath", "Thamaravattom", "High School",
                  "Aniyil", "Market Road", "Moorippadam", "Church", "Nethaji", "Village", "Vachakkal West",
                  "Illathupady West", "Kannuppillakkettu"],
    },
}

COLS, ROWS = 4, 12
LW, LH = 48 * mm, 24 * mm
X0 = (A4[0] - COLS * LW) / 2
Y_TOP = A4[1] - (A4[1] - ROWS * LH) / 2


def cell(col, row):
    """Bottom-left corner of label (col, row), row 0 at the top."""
    return X0 + col * LW, Y_TOP - (row + 1) * LH


def draw_qr(c, text, x, y, size, border=2):
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    q.add_data(text)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    s = size / (n + 2 * border)
    c.setFillColorRGB(0, 0, 0)
    for r, row in enumerate(m):
        run = None
        for k, v in enumerate(row + [False]):
            if v and run is None:
                run = k
            elif not v and run is not None:
                c.rect(x + (border + run) * s, y + size - (border + r + 1) * s, (k - run) * s, s, stroke=0, fill=1)
                run = None


def guides(c, outline):
    if not outline:
        return
    c.setLineWidth(0.2)
    c.setStrokeColorRGB(0.75, 0.75, 0.75)
    for col in range(COLS):
        for row in range(ROWS):
            x, y = cell(col, row)
            c.rect(x, y, LW, LH)
    c.setStrokeColorRGB(0, 0, 0)


def house_label(c, x, y, code, tag, ward_no, ward_name):
    q = 21 * mm
    pad = (LH - q) / 2
    draw_qr(c, f"HTTPS://KCOH.IN/H/{code}", x + 1.2 * mm, y + pad, q)
    tx = x + 1.2 * mm + q + 1.2 * mm
    top = y + LH - 4.2 * mm
    c.setFont("Helvetica-Bold", 7.5 if tag == "SCAN ME" else 6.2)
    c.drawString(tx, top, tag)
    c.setFont("Helvetica", 5.6)
    c.drawString(tx, top - 3.0 * mm, f"Ward {ward_no}")
    c.drawString(tx, top - 5.6 * mm, ward_name[:14])
    disp = ids.display_household(code)            # KL-07-036-011-0007-0
    c.setFont("Courier-Bold", 6.2)
    c.drawString(tx, y + 5.0 * mm, disp[:9])      # KL-07-036
    c.drawString(tx, y + 2.2 * mm, disp[10:])     # 011-0007-0


def bottle_label(c, x, y, code, tag, place):
    bc = Code128(code, barWidth=0.33 * mm, barHeight=10 * mm, humanReadable=False, quiet=False)
    bx = x + (LW - bc.width) / 2
    bc.drawOn(c, bx, y + LH - 12.5 * mm)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(x + LW / 2, y + 6.8 * mm, ids.display_bottle(code))
    c.setFont("Helvetica-Bold" if tag == "BOTTLE" else "Helvetica", 5.6)
    c.drawCentredString(x + LW / 2, y + 2.6 * mm, f"{tag}  ·  {place} water 2026")


def house_sheets(path, p, per_ward, outline):
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{p['name']} house QR stickers")
    rows = []
    for wi, wname in enumerate(p["wards"], start=1):
        guides(c, outline)
        for h in range(1, per_ward + 1):
            code = ids.make_household(p["district"], p["lsgi"], wi, h)
            col, block = (h - 1) // 4, (h - 1) % 4
            for k, tag in enumerate(("SCAN ME", "SLIP COPY", "REGISTER COPY")):
                x, y = cell(col, block * 3 + k)
                house_label(c, x, y, code, tag, wi, wname)
            rows.append(("house", wi, wname, h, code, ids.display_household(code)))
        c.showPage()
    c.save()
    return rows


def bottle_sheets(path, p, first, count, outline):
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{p['name']} bottle barcodes")
    rows = []
    per_sheet = ROWS * 2
    for i in range(count):
        if i and i % per_sheet == 0:
            c.showPage()
        if i % per_sheet == 0:
            guides(c, outline)
        code = ids.make_bottle(26, first + i)
        j = i % per_sheet
        row, pair = j // 2, j % 2
        for k, tag in enumerate(("BOTTLE", "REGISTER")):
            x, y = cell(pair * 2 + k, row)
            bottle_label(c, x, y, code, tag, p["name"])
        rows.append(("bottle", "", "", first + i, code, ids.display_bottle(code)))
    c.showPage()
    c.save()
    return rows


def register(path, p, per_ward):
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{p['name']} water sampling register")
    W, H = A4
    cols = [("No.", 9), ("House REGISTER copy", 52), ("Bottle REGISTER copy", 52), ("Head of household / phone", 41),
            ("Source*", 16), ("Date / by", 20)]
    per_page, rh = 8, 29 * mm
    for wi, wname in enumerate(p["wards"], start=1):
        for start in range(1, per_ward + 1, per_page):
            c.setFont("Helvetica-Bold", 12)
            c.drawString(10 * mm, H - 14 * mm, f"{p['name']} water sampling register — Ward {wi} {wname}")
            c.setFont("Helvetica", 7.5)
            c.drawString(10 * mm, H - 19 * mm, "Stick the house REGISTER copy and the bottle REGISTER copy in the SAME row. "
                                              "This row links the house to the bottle.")
            c.drawString(10 * mm, H - 23 * mm, "*Source: W well, T tap, B borewell, K tanker, S sump/shared, O other.   "
                                               "NIO app: enter the bottle code as Sample ID.")
            y = H - 30 * mm
            x = 10 * mm
            c.setFont("Helvetica-Bold", 7)
            for name, w in cols:
                c.rect(x, y - 6 * mm, w * mm, 6 * mm)
                c.drawString(x + 1 * mm, y - 4.2 * mm, name)
                x += w * mm
            y -= 6 * mm
            for h in range(start, min(start + per_page, per_ward + 1)):
                x = 10 * mm
                code = ids.display_household(ids.make_household(p["district"], p["lsgi"], wi, h))
                for k, (name, w) in enumerate(cols):
                    c.rect(x, y - rh, w * mm, rh)
                    if k == 0:
                        c.setFont("Helvetica-Bold", 10)
                        c.drawString(x + 2 * mm, y - 8 * mm, str(h))
                    if k == 1:
                        c.setFont("Helvetica", 6)
                        c.setFillColorRGB(0.6, 0.6, 0.6)
                        c.drawCentredString(x + w * mm / 2, y - rh / 2, f"stick {code} here")
                        c.setFillColorRGB(0, 0, 0)
                    if k == 2:
                        c.setFont("Helvetica", 6)
                        c.setFillColorRGB(0.6, 0.6, 0.6)
                        c.drawCentredString(x + w * mm / 2, y - rh / 2, "stick the bottle's REGISTER copy here")
                        c.setFillColorRGB(0, 0, 0)
                    x += w * mm
                y -= rh
            c.setFont("Helvetica", 7)
            c.drawString(10 * mm, 8 * mm, "Refused / not at home: write it in the Head of household box and leave the "
                                          "bottle box empty. Keep this register in the office file, by ward.")
            c.showPage()
    c.save()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.ward_batch_pack")
    ap.add_argument("panchayat", choices=sorted(PANCHAYATS))
    ap.add_argument("--houses-per-ward", type=int, default=16)
    ap.add_argument("--bottle-first", type=int, required=True)
    ap.add_argument("--bottle-count", type=int, required=True)
    ap.add_argument("--out", default="batch_pack")
    ap.add_argument("--outline", action="store_true", help="draw grey label outlines (for a plain-paper test print)")
    a = ap.parse_args(argv)
    p = PANCHAYATS[a.panchayat]
    os.makedirs(a.out, exist_ok=True)
    sfx = "_TEST_outline" if a.outline else ""
    rows = house_sheets(os.path.join(a.out, f"House_QR_sheets{sfx}.pdf"), p, a.houses_per_ward, a.outline)
    rows += bottle_sheets(os.path.join(a.out, f"Bottle_sheets{sfx}.pdf"), p, a.bottle_first, a.bottle_count, a.outline)
    if not a.outline:
        register(os.path.join(a.out, "Register.pdf"), p, a.houses_per_ward)
        with open(os.path.join(a.out, "batch_codes.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["kind", "ward_no", "ward_name", "number", "code", "display"])
            w.writerows(rows)
    print(f"wrote {a.out}: {len([r for r in rows if r[0] == 'house'])} houses, "
          f"{len([r for r in rows if r[0] == 'bottle'])} bottles")


if __name__ == "__main__":
    main()
