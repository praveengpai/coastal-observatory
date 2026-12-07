"""Register printed sticker ranges in the database so the stickers are accepted when scanned or imported.

    python -m tools.register_batches houses 07 036 1-16 1-16      # wards 1-16, houses 1-16 in each
    python -m tools.register_batches bottles 26 1-516              # W26-000001 .. W26-000516

Safe to re-run: ranges already covered by an earlier batch are skipped; only the missing parts are added.
"""
import argparse
from datetime import date

from app import ids
from app.db import SessionLocal, init_db
from app.households import ward_id_for
from app.models import BottleBatch, Household, HouseholdBatch


def rng(s):
    a, _, b = s.partition("-")
    return int(a), int(b or a)


def gaps(lo, hi, covered):
    """Parts of lo..hi not covered by any (start, end) in covered."""
    out, cur = [], lo
    for s, e in sorted(covered):
        if e < cur or s > hi:
            continue
        if s > cur:
            out.append((cur, s - 1))
        cur = max(cur, e + 1)
    if cur <= hi:
        out.append((cur, hi))
    return out


def houses(db, d, l, wards, hs, note):
    added = 0
    for w in range(wards[0], wards[1] + 1):
        ww = f"{w:03d}"
        cov = [(b.start_house, b.end_house) for b in
               db.query(HouseholdBatch).filter_by(district_code=d, lsgi_no=l, ward_no=ww)]
        wid = ward_id_for(db, d, l, ww)
        if wid is None:
            print(f"  ward {w}: not set up yet (upload the wards first); skipped")
            continue
        for s, e in gaps(hs[0], hs[1], cov):
            db.add(HouseholdBatch(district_code=d, lsgi_no=l, ward_no=ww, start_house=s, end_house=e,
                                  printed_on=date.today(), printed_by="register_batches", note=note))
            for h in range(s, e + 1):
                code = ids.make_household(int(d), int(l), w, h)
                if not db.get(Household, code):
                    db.add(Household(hh_id=code, site_code=None, code_scheme="kl", issued_ward_id=wid,
                                     current_ward_id=wid, status="issued", sticker_status="printed",
                                     location_source="none"))
                    added += 1
            print(f"  ward {w}: houses {s}-{e} registered")
    db.commit()
    print(f"{added} household codes added")


def bottles(db, y2, sr, note):
    cov = [(b.start_serial, b.end_serial) for b in db.query(BottleBatch).filter_by(year2=y2)]
    for s, e in gaps(sr[0], sr[1], cov):
        db.add(BottleBatch(year2=y2, start_serial=s, end_serial=e, printed_on=date.today(),
                           printed_by="register_batches", note=note))
        print(f"  bottles {ids.display_bottle(ids.make_bottle(int(y2), s))} .. "
              f"{ids.display_bottle(ids.make_bottle(int(y2), e))} registered")
    db.commit()
    print("bottle ranges up to date")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tools.register_batches")
    sub = ap.add_subparsers(dest="kind", required=True)
    h = sub.add_parser("houses")
    h.add_argument("district"); h.add_argument("lsgi"); h.add_argument("wards"); h.add_argument("houses")
    b = sub.add_parser("bottles")
    b.add_argument("year2"); b.add_argument("serials")
    ap.add_argument("--note", default=None)
    a = ap.parse_args(argv)
    init_db()
    db = SessionLocal()
    try:
        if a.kind == "houses":
            houses(db, f"{int(a.district):02d}", f"{int(a.lsgi):03d}", rng(a.wards), rng(a.houses), a.note)
        else:
            bottles(db, f"{int(a.year2):02d}", rng(a.serials), a.note)
    finally:
        db.close()


if __name__ == "__main__":
    main()
