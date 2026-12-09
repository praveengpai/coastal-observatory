"""Invented demo data for the Event Desk (no real people or places). Usage: python tools/seed_oh_joint_demo.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import SessionLocal, init_db  # noqa: E402
from app.onehealth import joint as J  # noqa: E402
from app.onehealth.common import raise_signal  # noqa: E402

init_db()
db = SessionLocal()
raise_signal(db, source_module="A2", dedup_key="demo-duck", pillar="animal", kind="duck_dieoff",
             title_en="DEMO: 14 ducks dead near canal stretch", severity="warning", ward_id=1)
raise_signal(db, source_module="H9", dedup_key="demo-gi", pillar="human", kind="diarrhoea_cluster",
             title_en="DEMO: 6 diarrhoea cases in the same ward", severity="watch", ward_id=1)
raise_signal(db, source_module="E8", dedup_key="demo-vib", pillar="environment", kind="vibrio_index_warning",
             title_en="DEMO: Vibrio index warning at a coastal cell", severity="watch", ward_id=2)
J.seed_agreements(db)
J.fuse(db)
db.commit()
print("demo signals, fused event and placeholder agreements created")
