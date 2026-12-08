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
        "wards": ["Kadappuram", "Mayabazar", "Chathangad", "FHC", "Panchayat", "Thamaravattom", "High School",
                  "Aniyil", "Market Road", "Moorippadam", "Church", "Nethaji", "Village", "Vachakkal West",
                  "Illathupady West", "Kannuppillakkettu"],
    },
}

# Novajet MPL sheets: name -> (columns, rows, label width mm, label height mm)
SHEETS = {"48L": (4, 12, 48, 24), "56L": (4, 14, 48, 20), "24L": (3, 8, 64, 34)}
COLS, ROWS, LW, LH, X0, Y_TOP = 0, 0, 0.0, 0.0, 0.0, 0.0


def use_sheet(name):
    """Switch the label grid (labels butt-joined, grid centred on A4)."""
    global COLS, ROWS, LW, LH, X0, Y_TOP, CUR
    CUR = name
    COLS, ROWS, w, h = SHEETS[name]
    LW, LH = w * mm, h * mm
    X0 = (A4[0] - COLS * LW) / 2
    Y_TOP = A4[1] - (A4[1] - ROWS * LH) / 2


use_sheet("48L")


# Per-column nudges (mm) measured on a real test print, for sheets whose labels have gaps between columns.
# Novajet 24L (8 Dec 2026 tests): col 2,3 were 5-6 mm too far left, then all 3 another 5 mm.
COL_SHIFT_MM = {"24L": [5.0, 10.0, 11.0],
                "56L": [0.0, 2.0, 5.0, 5.0]}      # test print 8 Dec: col 1 -5, col 2 -3 from +5 each
# Sheets whose real top margin / row pitch differ from a butt-joined centred grid: name -> (top margin mm, row pitch mm)
ROW_GEOM_MM = {"56L": (5.0, 20.5)}
# Per-row nudges (mm, + = down) from test prints: name -> function(row index from 0) -> mm
ROW_SHIFT_MM = {"56L": lambda r: 3.0 if r >= 7 else 0.0}   # 8 Dec: rows 8-14 printed 3 mm too high                # owner measured ~5 mm top/bottom margin: 14 rows over 287 mm
CUR = "48L"


def cell(col, row):
    """Bottom-left corner of label (col, row), row 0 at the top."""
    shift = COL_SHIFT_MM.get(CUR, [])
    dx = (shift[col] if col < len(shift) else 0.0) * mm
    if CUR in ROW_GEOM_MM:
        top, pitch = ROW_GEOM_MM[CUR]
        dy = ROW_SHIFT_MM[CUR](row) * mm if CUR in ROW_SHIFT_MM else 0.0
        return X0 + col * LW + dx, A4[1] - top * mm - row * pitch * mm - LH - dy
    return X0 + col * LW + dx, Y_TOP - (row + 1) * LH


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


# Many printers (the owner's Canon included) leave the last ~15-19 mm of an A4 page blank. Labels reaching into that
# strip get a top-aligned, slightly smaller QR and their code text moved up, so nothing lands in it.
SAFE_BOTTOM_MM = 19.0


def house_label(c, x, y, code, tag, ward_no, ward_name):
    big = LH >= 30 * mm
    q = LH - 3 * mm
    pad = (LH - q) / 2
    low = y + pad < SAFE_BOTTOM_MM * mm
    if low:                                       # bottom row: shrink the QR, keep it at the top of the label
        q = max(20 * mm, min(q, y + LH - pad - SAFE_BOTTOM_MM * mm))
    draw_qr(c, f"HTTPS://KCOH.IN/H/{code}", x + 1.2 * mm, y + LH - pad - q, q)
    tx = x + 1.2 * mm + q + 1.5 * mm
    top = y + LH - (5.5 if big else 4.2) * mm
    c.setFont("Helvetica-Bold", (9 if big else 7.5) if tag == "SCAN ME" else (7.5 if big else 6.2))
    c.drawString(tx, top, tag)
    c.setFont("Helvetica", 7 if big else 5.6)
    c.drawString(tx, top - (4 if big else 3.0) * mm, f"Ward {ward_no}")
    c.drawString(tx, top - (7.2 if big else 5.6) * mm, ward_name[:14])
    disp = ids.display_household(code)            # KL-07-036-011-0007-0
    c.setFont("Courier-Bold", 7.6 if big else 6.2)
    if low:
        c.drawString(tx, top - 11.5 * mm, disp[:9])
        c.drawString(tx, top - 15.0 * mm, disp[10:])
    else:
        c.drawString(tx, y + (6.8 if big else 5.0) * mm, disp[:9])      # KL-07-036
        c.drawString(tx, y + (3.2 if big else 2.2) * mm, disp[10:])     # 011-0007-0


def bottle_label(c, x, y, code, tag, place, last_row=False):
    bh = LH - 14 * mm                              # 10 mm on 24 mm labels, 6 mm on 20 mm labels
    bh = max(bh, 7 * mm)
    small = LH <= 20 * mm
    top = 1.6 * mm if small else 2.2 * mm
    if small and last_row:                         # bottom row: everything ~2 mm higher (printer's blank strip)
        top, bh = 0.3 * mm, bh - 0.7 * mm
    bc = Code128(code, barWidth=0.33 * mm, barHeight=bh, humanReadable=False, quiet=False)
    bx = x + (LW - bc.width) / 2
    bc.drawOn(c, bx, y + LH - top - bh)
    c.setFont("Helvetica-Bold", 9.5)
    base = y + LH - top - bh - 3.6 * mm
    c.drawCentredString(x + LW / 2, base, ids.display_bottle(code))
    c.setFont("Helvetica-Bold" if tag == "BOTTLE" else "Helvetica", 5.6)
    # small line close under the code number (smaller gap than before)
    foot = base - 2.6 * mm if small else y + 1.6 * mm
    c.drawCentredString(x + LW / 2, foot, f"{tag}  ·  {place} water 2026")


def house_sheets(path, p, per_ward, outline, sheet="48L"):
    """48L: each house's 3 copies stacked in a column (16 houses a sheet).
    24L: each row of 3 labels is one house (8 houses a sheet; a ward starts on a new sheet)."""
    use_sheet(sheet)
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle(f"{p['name']} house QR stickers")
    rows = []
    tags = ("SCAN ME", "SLIP COPY", "REGISTER COPY")
    per_sheet = (COLS // 3) * ROWS if COLS == 3 else COLS * (ROWS // 3)
    for wi, wname in enumerate(p["wards"], start=1):
        for h in range(1, per_ward + 1):
            k0 = (h - 1) % per_sheet
            if k0 == 0:
                if h > 1:
                    c.showPage()
                guides(c, outline)
            code = ids.make_household(p["district"], p["lsgi"], wi, h)
            for k, tag in enumerate(tags):
                if COLS == 3:
                    x, y = cell(k, k0)
                else:
                    x, y = cell(k0 // 4, (k0 % 4) * 3 + k)
                house_label(c, x, y, code, tag, wi, wname)
            rows.append(("house", wi, wname, h, code, ids.display_household(code)))
        c.showPage()
    c.save()
    use_sheet("48L")
    return rows


def bottle_sheets(path, p, first, count, outline, sheet="48L"):
    use_sheet(sheet)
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
            bottle_label(c, x, y, code, tag, p["name"], last_row=(row == ROWS - 1))
        rows.append(("bottle", "", "", first + i, code, ids.display_bottle(code)))
    c.showPage()
    c.save()
    use_sheet("48L")
    return rows


def register(path, p, per_ward, first_page_rows=10, big=False):
    """Per ward, one page: Sl. No. | QR copy | Barcode copy | Remarks.
    big=False: A4 portrait, 10 rows for 48 x 24 mm labels.
    big=True: A4 landscape, 2 x 5 entries, boxes for a 64 x 34 mm QR label and a 48 x 20 mm bottle label."""
    from reportlab.lib.pagesizes import landscape
    size = landscape(A4) if big else A4
    c = canvas.Canvas(path, pagesize=size)
    c.setTitle(f"{p['name']} water sampling sheets by ward")
    W, H = size
    n = min(first_page_rows, per_ward)
    if big:
        cols = [("No.", 8), ("QR copy (house)", 67), ("Barcode copy (bottle)", 51), ("Remarks", 16)]
        rh, per_col, blocks, left, gap = 36 * mm, (n + 1) // 2, 2, 6 * mm, 2 * mm
    else:
        cols = [("Sl. No.", 14), ("QR copy (house)", 54), ("Barcode copy (bottle)", 54), ("Remarks", 68)]
        rh, per_col, blocks, left, gap = 26 * mm, n, 1, 10 * mm, 0
    bw = sum(w for _, w in cols) * mm
    for wi, wname in enumerate(p["wards"], start=1):
        c.setFont("Helvetica-Bold", 13)
        top = 8 * mm if big else 13 * mm
        c.drawString(left, H - top, f"Ward {wi} - {wname}")
        c.setFont("Helvetica", 9)
        c.drawRightString(W - left, H - top, f"{p['name']} water sampling")
        c.drawString(left, H - top - 5 * mm, "Date: ____________   Team: ______________________   "
                                         "Stick the house QR copy and the bottle barcode copy in the SAME row.")
        for blk in range(blocks):
            x0 = left + blk * (bw + gap)
            y = H - (16 if big else 23) * mm
            x = x0
            c.setFont("Helvetica-Bold", 8)
            for name, w in cols:
                c.rect(x, y - 5.5 * mm, w * mm, 5.5 * mm)
                c.drawString(x + 1.2 * mm, y - 3.9 * mm, name)
                x += w * mm
            y -= 5.5 * mm
            for r in range(per_col):
                num = blk * per_col + r + 1
                if num > n:
                    break
                x = x0
                for k, (name, w) in enumerate(cols):
                    c.rect(x, y - rh, w * mm, rh)
                    if k == 0:
                        c.setFont("Helvetica-Bold", 11)
                        c.drawCentredString(x + w * mm / 2, y - rh / 2 - 1.5 * mm, str(num))
                    x += w * mm
                y -= rh
        c.setFont("Helvetica", 7.5)
        c.drawString(left, 3 * mm, "Remarks: source (W well, T tap, B borewell, K tanker, S sump), refused, not at home, "
                                     "shared source.  Refused house: do not use its QR; take the next house.")
        c.showPage()
    c.save()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.ward_batch_pack")
    ap.add_argument("panchayat", choices=sorted(PANCHAYATS))
    ap.add_argument("--houses-per-ward", type=int, default=16)
    ap.add_argument("--bottle-first", type=int, required=True)
    ap.add_argument("--bottle-count", type=int, required=True)
    ap.add_argument("--qr-sheet", default="48L", choices=sorted(SHEETS))
    ap.add_argument("--col-shift", help="per-column nudge in mm for the QR sheet, e.g. 0,5,6")
    ap.add_argument("--bottle-col-shift", help="per-column nudge in mm for the bottle sheet, e.g. 5,5,5,5")
    ap.add_argument("--bottle-sheet", default="48L", choices=sorted(SHEETS))
    ap.add_argument("--sheet-rows", type=int, default=10, help="rows on each ward's sampling sheet (one page)")
    ap.add_argument("--out", default="batch_pack")
    ap.add_argument("--outline", action="store_true", help="draw grey label outlines (for a plain-paper test print)")
    a = ap.parse_args(argv)
    p = PANCHAYATS[a.panchayat]
    if a.bottle_col_shift:
        COL_SHIFT_MM[a.bottle_sheet] = [float(v) for v in a.bottle_col_shift.split(",")]
    if a.col_shift:
        COL_SHIFT_MM[a.qr_sheet] = [float(v) for v in a.col_shift.split(",")]
    os.makedirs(a.out, exist_ok=True)
    sfx = "_TEST_outline" if a.outline else ""
    rows = house_sheets(os.path.join(a.out, f"House_QR_sheets_{a.qr_sheet}{sfx}.pdf"), p, a.houses_per_ward, a.outline, a.qr_sheet)
    rows += bottle_sheets(os.path.join(a.out, f"Bottle_sheets_{a.bottle_sheet}{sfx}.pdf"), p, a.bottle_first, a.bottle_count, a.outline, a.bottle_sheet)
    if not a.outline:
        register(os.path.join(a.out, "Ward_sampling_sheets.pdf"), p, a.houses_per_ward, a.sheet_rows,
                 big=a.qr_sheet == "24L")
        with open(os.path.join(a.out, "batch_codes.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["kind", "ward_no", "ward_name", "number", "code", "display"])
            w.writerows(rows)
    print(f"wrote {a.out}: {len([r for r in rows if r[0] == 'house'])} houses, "
          f"{len([r for r in rows if r[0] == 'bottle'])} bottles")


if __name__ == "__main__":
    main()
