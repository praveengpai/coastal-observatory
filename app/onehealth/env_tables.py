"""E1/E3/E4 tables: coastal and backwater observations, the daily Vibrio / HAB index per coastal cell, the intake log.

Household drinking-water results are NOT stored here: they go into the existing water_sample / lab_result tables
(app/models.py) so there is one results table for household water.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

PARAMETERS = ("temp_c", "salinity_psu", "chlorophyll_mg_m3", "do_mg_l", "turbidity_ntu", "ph", "vibrio_total",
              "v_cholerae", "v_parahaemolyticus", "v_vulnificus", "hab_cells")
SOURCES = ("nio_station", "satellite", "nio_lab", "citizen", "manual")
QC_FLAGS = ("ok", "suspect")
CHANNELS = ("api", "push", "drop", "csv")
LEVELS = ("normal", "watch", "warning", "alert")


class OhEnvObs(Base):
    """E3: one coastal / backwater measurement at a station or cell."""
    __tablename__ = "oh_env_obs"
    __table_args__ = (UniqueConstraint("oh_site_code", "observed_at", "parameter", "source"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    oh_site_code: Mapped[str] = mapped_column(String(16), index=True)     # oh_site coastal_station or coastal_cell
    cell_code: Mapped[str | None] = mapped_column(String(16), index=True)  # coastal cell the site belongs to
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    parameter: Mapped[str] = mapped_column(String(24), index=True)
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(12))
    qc: Mapped[str] = mapped_column(String(8), default="ok")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VibrioIndex(Base):
    """E4: daily Vibrio / harmful algal bloom index per coastal cell (contract used by other modules)."""
    __tablename__ = "oh_env_vibrio_index"
    __table_args__ = (UniqueConstraint("cell_code", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cell_code: Mapped[str] = mapped_column(String(16), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    score: Mapped[float] = mapped_column(Float)                           # 0-100
    level: Mapped[str] = mapped_column(String(8))                         # normal | watch | warning | alert
    hab_level: Mapped[str] = mapped_column(String(8))
    drivers: Mapped[list] = mapped_column(JSON, default=list)             # [{factor, value, points}], incl. a "confidence" entry
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhEnvIntake(Base):
    """E1/E3: one row per intake run (API poll, partner push, drop folder, CSV upload)."""
    __tablename__ = "oh_env_intake"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    channel: Mapped[str] = mapped_column(String(8), index=True)           # api | push | drop | csv
    kind: Mapped[str] = mapped_column(String(12), default="results")      # results (household) | obs (coastal)
    actor: Mapped[str | None] = mapped_column(String(60))                 # username or key:<id>; file name for drop
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)              # [{row, reason}] (first 50)
