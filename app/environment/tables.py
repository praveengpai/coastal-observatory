"""Ward environment dashboard table (new, prefix envw_). Nothing here changes an existing table.

Air readings stay in oh_w3_air (E10 pollution) and weather in w2_climate_obs (E6 climate); this module only adds the
ward-day satellite / remote-sensing values that neither of them holds (docs/ENV_WARD_DASHBOARD.md).
"""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class EnvwRemote(Base):
    """One ward-day value of one remote-sensing indicator (ward mean of the satellite pixels over the ward)."""
    __tablename__ = "envw_remote"
    __table_args__ = (UniqueConstraint("ward_id", "day", "indicator", "source"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    indicator: Mapped[str] = mapped_column(String(16), index=True)     # ward_env.INDICATORS
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(40), default="csv")    # e.g. mosdac-ocm3-aod, s5p-no2, modis-maiac, csv
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
