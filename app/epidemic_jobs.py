"""Scheduled job of the Epidemic engine. Idempotent; safe to run hourly.

    python -m app.epidemic_jobs            # ranking (once per week unless --rank), alerts -> responses, follow-ups,
                                           # 48 h situation reports, before/after evaluations
    python -m app.epidemic_jobs --rank     # force a ranking run now
"""
import sys
from datetime import timezone as _tz
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from . import epidemic_response as resp
from . import epidemic_rules as rules
from .epidemic_models import EpiResponse, EpiRun, EpiSitrep

from . import profile as _profile  # noqa: E402
IST_TZ = _profile.tz()                        # the deployment's local time zone (name kept); stored times are UTC
IST_OFFSET = _profile.utc_offset()            # its current UTC offset


def run_all(db: Session, now: datetime | None = None, force_rank: bool = False, by: str | None = None) -> dict:
    from . import idsp
    now = now or datetime.utcnow()
    today = (now + IST_OFFSET).date() if now.tzinfo is None else now.astimezone(IST_TZ).date()   # the deployment's calendar day
    out = {}
    resp.load_playbooks(db)
    ws = idsp.week_start(today)
    if force_rank or not db.query(EpiRun.id).filter(EpiRun.week_start == ws).first():
        out["ranking"] = rules.run_ranking(db, today, by=by, trigger="scheduled")
    out["alerts"] = resp.ingest_alerts(db, now)
    out["risk_responses"] = resp.risk_responses(db, now)
    out["followups"] = resp.sync_followups(db, today)
    n48 = 0
    for r in db.query(EpiResponse).filter(EpiResponse.status.in_(("approved", "mo_approved", "drafted"))).all():
        if r.triggered_at and now - r.triggered_at >= timedelta(hours=48) and \
                not db.query(EpiSitrep.id).filter_by(response_id=r.id, kind="48h").first():
            resp.draft_sitrep(db, r, "48h", now=now)
            n48 += 1
    out["sitreps_48h"] = n48
    out["evaluations"] = resp.evaluate(db, today)
    return out


if __name__ == "__main__":
    from .db import SessionLocal, init_db
    init_db()
    db = SessionLocal()
    try:
        print(run_all(db, force_rank="--rank" in sys.argv))
    finally:
        db.close()
