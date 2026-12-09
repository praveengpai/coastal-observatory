"""Wave 2 knowledge module (X8 risk communication, X10 academy, X11 open data): jobs entry point."""
from datetime import date

from sqlalchemy.orm import Session

from . import academy, comms, opendata


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Idempotent, safe hourly: seed templates, courses and catalogue; issue due certificates;
    expire nothing automatically (publication stays a human decision)."""
    out = {"templates_seeded": comms.seed_templates(db), "catalogue_seeded": opendata.seed_catalogue(db)}
    out.update(academy.run_jobs(db))
    db.commit()
    return out
