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
    python -m tools.jobs onehealth # Wave 1 One Health: NIO intake (API poll + drop folder), daily Vibrio/HAB index,
                                   # field reports -> animal events, animal/AMR rules, signal fusion, agreement expiry.
                                   # The hourly `rules` job also runs it.
    python -m tools.jobs wave2     # Wave 2 One Health (docs/WAVE2_ONE_HEALTH.md): vector risk, ward climate and heat,
                                   # sentinel compliance and rises, sampling networks and markets, livelihood signals,
                                   # forecasts and anomaly flags, scale-up registry, comms/academy/open data seeding.
                                   # The hourly `rules` job also runs it, before One Health fusion.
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


def run_onehealth(db) -> dict:
    """Wave 1 One Health jobs (docs/WAVE1_ONE_HEALTH.md). Each step is independent: one failure never stops the rest."""
    from app.onehealth import amr, env, joint, zoo
    from app.ext_oh_animal import run_ingest_job
    steps = {
        "nio_poll": lambda: env.poll_nio_api(db),
        "env_daily": lambda: env.run_daily(db),           # drop folder + today's Vibrio / HAB index (idempotent)
        "animal_ingest": lambda: run_ingest_job(db),
        "zoo_rules": lambda: zoo.run_all_rules(db),
        "amr_signals": lambda: amr.run_signals(db),
        "fusion": lambda: len(joint.fuse(db)),
        "agreements": lambda: len(joint.check_expiry(db)),
    }
    out = {}
    for name, fn in steps.items():
        try:
            out[name] = fn()
            db.commit()
        except Exception as exc:
            db.rollback()
            out[name] = f"error: {type(exc).__name__}: {exc}"
    return out


WAVE2_MODULES = ("vector", "climate", "sentinel", "networks", "livelihood", "scale", "knowledge", "forecast")


def run_wave2(db) -> dict:
    """Wave 2 One Health jobs. Each module's run_jobs is idempotent; one failure never stops the rest. Forecast runs
    last so it sees this hour's sentinel counts."""
    import importlib
    out = {}
    for name in WAVE2_MODULES:
        try:
            out[name] = importlib.import_module(f"app.wave2.{name}").run_jobs(db)
            db.commit()
        except Exception as exc:
            db.rollback()
            out[name] = f"error: {type(exc).__name__}: {exc}"
    return out


if __name__ == "__main__":
    job = sys.argv[1] if len(sys.argv) > 1 else ""
    from app.db import startup_lock
    with startup_lock():              # the app workers may be creating tables at the same moment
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
        print("Wave 2:", run_wave2(db))
        print("One Health:", run_onehealth(db))
        from app import otp
        print("Expired one-time codes purged:", otp.purge_expired(db))
    elif job == "epidemic":
        print(run_epidemic(db, force_rank="--rank" in sys.argv))
    elif job == "onehealth":
        print(run_onehealth(db))
    elif job == "wave2":
        print(run_wave2(db))
    elif job == "brain":
        print(run_brain(db, full="--full" in sys.argv))
    else:
        raise SystemExit(__doc__)
