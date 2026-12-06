"""Print A4 sheets of 8 tear-off passcode cards for households visited without a water report.

    python -m tools.passcode_cards --ward 7              # households of ward 7 that have no passcode yet
    python -m tools.passcode_cards --codes houses.txt    # one household code per line (KL-07-036-007-0005-x or compact)
    python -m tools.passcode_cards --ward 7 --reset      # also replace passcodes that already exist
    python -m tools.passcode_cards --sample              # fake demo data, watermark-free layout check

Each card: household display code, the passcode, a QR to the household page and short Malayalam / English steps.
The plain passcodes are created when the sheet is made and exist only on the printed sheet (the database keeps a
slow hash). A household that already has a passcode is skipped unless --reset: the old code cannot be reprinted, and
resetting it makes the card the household was given earlier stop working. Output: /home/claude/build/out/camp/.
"""
import argparse
import os
import sys

from app import ext_passcode, ids, passcode_cards
from tools import field_pack as fp

OUT_DIR = "/home/claude/build/out/camp"


def read_codes(path: str) -> list[str]:
    from app.households import resolve_code
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            raw = line.split("#")[0].split(",")[0].strip()
            if not raw:
                continue
            c, kind = resolve_code(raw)
            if kind == "invalid":
                print(f"skipped (not a household code): {raw}", file=sys.stderr)
            else:
                out.append((c, kind))
    return out


def make_cards(db, out_dir=OUT_DIR, ward=None, codes=None, reset=False, by="cli:passcode_cards"):
    """Returns (pdf path, number of cards, kept (already had a passcode), unknown codes) or None when nothing to print."""
    from app.households import find_or_issue
    targets, unknown = [], []
    if ward is not None:
        targets += ext_passcode.households_in_ward(db, ward_no=ward)
    for c, kind in (codes or []):
        hh = find_or_issue(db, c, kind)
        if hh:
            targets.append(hh.hh_id)
        else:
            unknown.append(c)
    db.commit()
    issued, kept = ext_passcode.ensure_passcodes(db, targets, by, reset)
    if not issued:
        return None if not kept else (None, 0, kept, unknown)
    items = [ext_passcode.card_item(h, plain) for h, plain in issued.items()]
    tag = (f"ward{int(ward):02d}" if ward is not None else "list") + f"_{len(items)}"
    pdf = fp.html_to_pdf(passcode_cards.sheet_html(items, fp.font_css()), os.path.join(out_dir, f"passcode_cards_{tag}.pdf"))
    return pdf, len(items), kept, unknown


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.passcode_cards", description=__doc__.split("\n")[0])
    ap.add_argument("--ward", type=int, help="ward number")
    ap.add_argument("--codes", help="text file, one household code per line")
    ap.add_argument("--reset", action="store_true", help="replace passcodes that already exist")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--sample", action="store_true", help="use the built-in fake demo database")
    a = ap.parse_args(argv)
    if a.ward is None and not a.codes and not a.sample:
        ap.error("give --ward N or --codes FILE")
    if a.sample:
        a.ward = a.ward if (a.ward or a.codes) else 7
        from tools.camp_pack import demo_session
        db = demo_session()
    else:
        from app.db import SessionLocal, init_db
        init_db()
        db = SessionLocal()
    codes = read_codes(a.codes) if a.codes else []
    res = make_cards(db, a.out, a.ward, codes, a.reset)
    if not res:
        raise SystemExit("No households selected; nothing written.")
    pdf, n, kept, unknown = res
    for c in unknown:
        print(f"skipped (unknown household, not in an issued batch): {c}", file=sys.stderr)
    if kept:
        print(f"{len(kept)} household(s) already have a passcode and were left alone (use --reset to replace).", file=sys.stderr)
    if not pdf:
        raise SystemExit("Every selected household already has a passcode; nothing written.")
    print(f"{n} cards -> {pdf}")


if __name__ == "__main__":
    main()
