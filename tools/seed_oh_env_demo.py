"""Invented demo data for the environment pillar: 30 days of coastal observations and the index. Not real measurements.
Usage: python -m tools.seed_oh_env_demo"""
import math
from datetime import date, datetime, timedelta

from app.db import SessionLocal, init_db
from app.onehealth import env


def main():
    init_db()
    db = SessionLocal()
    env.cell_codes(db)
    for i in range(30, -1, -1):
        d = date.today() - timedelta(days=i)
        when = datetime.combine(d, datetime.min.time()) + timedelta(hours=9)
        for k, site in enumerate(("CST-VYP-01", "CST-ART-01", "CST-KOC-01")):
            env.put_obs(db, site, when, "temp_c", 27 + 2.5 * math.sin((i + k) / 5), "nio_station")
            env.put_obs(db, site, when, "salinity_psu", 12 + 8 * math.cos((i + 3 * k) / 7), "nio_station")
            env.put_obs(db, site, when, "chlorophyll_mg_m3", 3 + 4 * abs(math.sin((i + k) / 9)), "satellite")
        env.compute_index(db, d)
    db.commit()
    print("demo environment data seeded (invented)")


if __name__ == "__main__":
    main()
