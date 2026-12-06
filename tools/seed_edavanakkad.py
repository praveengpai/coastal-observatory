"""Seed Edavanakkad Grama Panchayat (LSGD G07036, Ernakulam; LSGI 07-036) with its 16 wards (2025 delimitation),
numbered 1-16 with names blank until the ASHA/ward CSV fills them, and the first camp C-07-261213-1
(Vypin health camp, Sun 13 Dec 2026, SP Sabha LP School, 09:00-14:00, registration closes 12:30).
Idempotent: safe to run again.

    python -m tools.seed_edavanakkad
"""
from app.db import SessionLocal, init_db
from app.onboarding_core import seed_edavanakkad


def main() -> dict:
    init_db()
    db = SessionLocal()
    try:
        out = seed_edavanakkad(db)
    finally:
        db.close()
    print(f"Edavanakkad G07036 -> district {out['district']}, LSGI {out['lsgi_no']} ({out['lsgi']}); "
          f"{out['wards_added']} ward(s) added; camp {out['camp_id']} {out['camp']}.")
    return out


if __name__ == "__main__":
    main()
