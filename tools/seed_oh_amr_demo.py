"""Seed INVENTED AMR demo data (no real people or places). Run: python tools/seed_oh_amr_demo.py"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import SessionLocal, init_db  # noqa: E402
from app.onehealth import amr  # noqa: E402

random.seed(6)
init_db()
db = SessionLocal()
samples, isolates = [], []
RATE = {"environment": ("water_household", .25), "animal": ("poultry_caeca", .55), "human": ("faecal_carriage_community", .30)}
for n in range(90):
    sector = ("environment", "animal", "human")[n % 3]
    matrix, rate = RATE[sector]
    code = f"DEMO-{sector[:1].upper()}-{n:03d}"
    samples.append({"sample_code": code, "sector": sector, "matrix": matrix, "ward_id": 9000 + n % 3, "lab": "LAB-DEMO",
                    "collected_on": (date.today() - timedelta(days=random.randint(0, 200))).isoformat()})
    esbl = random.random() < rate
    isolates.append({"sample_code": code, "esbl": esbl, "ast": {"ampicillin": "R", "cefotaxime": "R" if esbl else "S",
                                                                "meropenem": "S"}})
print(amr.ingest(db, "admin", "demo", samples, isolates)["saved"])
amr.run_signals(db)
db.commit()
