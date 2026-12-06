"""Scheduled programme work: record definition versions, refresh candidates (screening rules), alert task lists.

    python -m app.programmes.jobs            # all active programmes
    python -m app.programmes.jobs --brain    # refresh the brain first (incremental), then screen

Suggested schedule: after the hourly brain refresh (tools/jobs.py `rules`), or nightly. Screening only proposes.
"""
import sys

from ..db import SessionLocal, init_db
from . import framework as fw
from . import screening


def run_all(db, programmes=None) -> dict:
    out = {"defs": fw.sync_defs(db), "programmes": {}}
    for key, prog in fw.load_all().items():
        if programmes and key not in programmes:
            continue
        if prog.status != "active" or not prog.enrols:
            continue
        try:
            res = screening.run(db, prog)
            res["alerts"] = screening.run_alerts(db, prog)
            out["programmes"][key] = res
        except Exception as exc:          # one programme's failure does not stop the others
            db.rollback()
            out["programmes"][key] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def main(argv):
    init_db()
    db = SessionLocal()
    try:
        if "--brain" in argv:
            from ..brain import engine
            engine.refresh(db, since=engine.auto_since(db))
        print(run_all(db))
    finally:
        db.close()


if __name__ == "__main__":
    main(sys.argv[1:])
