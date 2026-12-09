from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

_kwargs = {"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(config.DATABASE_URL, connect_args=_kwargs, pool_pre_ping=True)
_STARTUP_LOCK_KEY = 7_204_261_209          # any constant; identifies the Observatory start-up lock
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def startup_lock():
    """Serialise start-up schema work across processes. uvicorn runs 2 workers (Dockerfile) and the jobs container
    starts at the same time; on PostgreSQL concurrent CREATE TABLE races fail with duplicate pg_type rows and kill the
    worker. A session-level advisory lock makes the second process wait until the first has finished.
    SQLite (tests, laptop demo) needs no lock."""
    if engine.dialect.name != "postgresql":
        yield
        return
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _STARTUP_LOCK_KEY})
        try:
            yield
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _STARTUP_LOCK_KEY})
            conn.commit()


def init_db():
    from . import models, translate  # noqa: F401  (registers tables)
    import importlib, pkgutil
    from pathlib import Path
    for m in pkgutil.iter_modules([str(Path(__file__).parent)]):   # extension modules' tables
        if m.name.startswith("ext_"):
            importlib.import_module(f"{__package__}.{m.name}")
    Base.metadata.create_all(engine)
