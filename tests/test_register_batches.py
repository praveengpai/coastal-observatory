from app import ids
from app.db import SessionLocal
from app.households import bottle_issued, household_issued
from tools import register_batches as rb
from tools.seed_edavanakkad import main as seed_eda


def test_register_ranges_idempotent(tmp_path, monkeypatch):
    try:
        seed_eda([])
    except TypeError:
        seed_eda()
    rb.main(["houses", "07", "036", "1-16", "1-16"])
    rb.main(["houses", "07", "036", "1-16", "1-16"])
    rb.main(["bottles", "26", "1-516"])
    rb.main(["bottles", "26", "301-516"])
    db = SessionLocal()
    try:
        assert household_issued(db, ids.make_household(7, 36, 11, 7))
        assert household_issued(db, ids.make_household(7, 36, 16, 16))
        assert not household_issued(db, ids.make_household(7, 36, 11, 17))
        assert bottle_issued(db, ids.make_bottle(26, 516)) and not bottle_issued(db, ids.make_bottle(26, 517))
    finally:
        db.close()


def test_gaps():
    assert rb.gaps(1, 10, [(3, 4), (8, 20)]) == [(1, 2), (5, 7)]
