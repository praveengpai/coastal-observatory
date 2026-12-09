"""E10 tables: air readings, solid waste reports, water pollution events (incl. beach litter), land-use shares."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class OhW3Air(Base):
    __tablename__ = "oh_w3_air"
    __table_args__ = (UniqueConstraint("station", "observed_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    station: Mapped[str] = mapped_column(String(60), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    pm25: Mapped[float | None] = mapped_column(Float)
    pm10: Mapped[float | None] = mapped_column(Float)
    no2: Mapped[float | None] = mapped_column(Float)
    so2: Mapped[float | None] = mapped_column(Float)
    o3: Mapped[float | None] = mapped_column(Float)
    co: Mapped[float | None] = mapped_column(Float)          # mg/m3; the others ug/m3
    source: Mapped[str] = mapped_column(String(12), default="manual")   # manual | csv | connector
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhW3Waste(Base):
    __tablename__ = "oh_w3_waste"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(12))
    size: Mapped[str] = mapped_column(String(8), default="small")
    near_water: Mapped[bool] = mapped_column(Boolean, default=False)
    burning: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)
    reported_on: Mapped[date] = mapped_column(Date, default=date.today)
    cleared_on: Mapped[date | None] = mapped_column(Date)
    cleared_by: Mapped[str | None] = mapped_column(String(12))   # lsgi | hks
    reported_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(160))


class OhW3Event(Base):
    """Water pollution events and beach litter survey rows (kind beach_litter)."""
    __tablename__ = "oh_w3_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    severity: Mapped[str | None] = mapped_column(String(8))       # minor | moderate | major
    ref: Mapped[str | None] = mapped_column(String(40))           # fish_kill_ref: id of the fish kill record (reference only)
    litter_category: Mapped[str | None] = mapped_column(String(16))
    litter_count: Mapped[int | None] = mapped_column(Integer)
    transect_m: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(160))
    reported_by: Mapped[str | None] = mapped_column(String(60))


class OhW3Land(Base):
    __tablename__ = "oh_w3_land"
    __table_args__ = (UniqueConstraint("ward_id", "year"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    year: Mapped[int] = mapped_column(Integer)
    mangrove: Mapped[float] = mapped_column(Float, default=0)     # shares in percent of ward / cell area
    wetland: Mapped[float] = mapped_column(Float, default=0)
    builtup: Mapped[float] = mapped_column(Float, default=0)
    agriculture: Mapped[float] = mapped_column(Float, default=0)
    aquaculture: Mapped[float] = mapped_column(Float, default=0)
    water: Mapped[float] = mapped_column(Float, default=0)
    source: Mapped[str] = mapped_column(String(40), default="manual")
