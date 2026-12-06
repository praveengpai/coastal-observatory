"""Scheduled jobs, run from the scheduler service in docker-compose.yml (loops of sleep + run).

    python -m tools.jobs sync      # pull new ODK submissions (every 15 minutes)
    python -m tools.jobs weather   # refresh the 7-day forecast, and IMD once access is set up (twice a day)
    python -m tools.jobs rules     # hourly: draft advisories and ward decisions; IDSP signals and alerts; then the
                                   # epidemic engine (weekly ranking, alerts -> responses, follow-ups, 48 h sitreps,
                                   # evaluations); expired one-time codes are purged
    python -m tools.jobs epidemic  # the epidemic engine only (add --rank to force a ranking now)
    python -m tools.jobs brain     # the Brain: refresh observations from every module, then run the models
                                   # (incremental by default; --full rebuilds and removes rows whose source is gone).
                                   # The hourly `rules` job also runs it (incremental).
"""
import sys

from app import analytics, config, idsp, imd, rules, sources
from app.db import SessionLocal, init_db


def run_epidemic(db, force_rank: bool = False) -> dict:
    from app import epidemic_jobs
    try:
        return epidemic_jobs.run_all(db, force_rank=force_rank)
    except Exception as exc:          # keep the other hourly jobs independent of the engine
        db.rollback()
        return {"error": f"{type(exc).__name__}: {exc}"}


def run_brain(db, full: bool = False, models: bool = True) -> dict:
    """Brain refresh (app/brain/engine.py) and model run, kept independent of the other jobs."""
    from app.brain import engine, models_registry
    try:
        since = None if full else engine.auto_since(db)
        out = engine.refresh(db, since=since)
        res = {"since": out["since"], "modules": {k: v.get("error") or
                                                  {x: v.get(x) for x in ("inserted", "updated", "deleted")}
                                                  for k, v in out["modules"].items()}}
        if models:
            res["models"] = {k: v.get("error") or v.get("rows") for k, v in models_registry.run_all(db).items()}
        return res
    except Exception as exc:
        db.rollback()
        return {"error": f"{type(exc).__name__}: {exc}"}


if __name__ == "__main__":
    job = sys.argv[1] if len(sys.argv) > 1 else ""
    init_db()
    db = SessionLocal()
    if job == "sync":
        if config.FORM_SERVER == "odk" and not config.ODK_URL:
            print("ODK Central not configured")
        else:
            print(sources.fetch(db, "odk"))
    elif job == "weather":
        print(sources.fetch(db, "open_meteo"))
        if imd.enabled():
            try:
                print(sources.fetch(db, "imd"))
            except imd.NotReady as exc:
                print(exc)
    elif job == "rules":
        codes = [s.code for s in analytics.site_codes(db)]
        print(rules.generate(db, codes))
        print("IDSP signals:", idsp.capture_signals(db), idsp.generate_alerts(db, codes))
        print("Epidemic engine:", run_epidemic(db))
        print("Brain:", run_brain(db))
        try:
            from app.programmes import jobs as prog_jobs
            print("Programmes:", prog_jobs.run_all(db))
        except Exception as exc:   # keep the other hourly jobs running
            db.rollback()
            print("Programmes job failed:", exc)
        from app import otp
        print("Expired one-time codes purged:", otp.purge_expired(db))
    elif job == "epidemic":
        print(run_epidemic(db, force_rank="--rank" in sys.argv))
    elif job == "brain":
        print(run_brain(db, full="--full" in sys.argv))
    else:
        raise SystemExit(__doc__)
