"""E5 / H7 tables: larval surveys, breeding-site reports, adult trap counts, the daily ward vector risk.
New tables only (prefix w2_vector_); wards are geo_ward.id (no foreign key, like the other Wave 2 tables)."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class VectorSurvey(Base):
    """E5: one larval survey visit in a ward (houses inspected / positive, wet / positive containers)."""
    __tablename__ = "w2_vector_survey"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)   # makes retries idempotent
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    survey_date: Mapped[date] = mapped_column(Date, index=True)
    houses_inspected: Mapped[int] = mapped_column(Integer)
    houses_positive: Mapped[int] = mapped_column(Integer)
    containers_wet: Mapped[int] = mapped_column(Integer)
    containers_positive: Mapped[int] = mapped_column(Integer)
    by_type: Mapped[dict] = mapped_column(JSON, default=dict)        # {container_type: {"wet": n, "positive": n}}
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(300))
    surveyed_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VectorReport(Base):
    """E5: a breeding-site report with optional photo (re-encoded JPEG, no metadata) and geotag."""
    __tablename__ = "w2_vector_report"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    container_type: Mapped[str] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(String(300))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    photo_path: Mapped[str | None] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(10), default="open")      # open | cleared
    reported_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class VectorTrap(Base):
    """E5: adult trap count at a sentinel site: one row per trap round and species."""
    __tablename__ = "w2_vector_trap"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    site_label: Mapped[str] = mapped_column(String(60))
    trap_date: Mapped[date] = mapped_column(Date, index=True)
    trap_type: Mapped[str] = mapped_column(String(16))
    trap_nights: Mapped[float] = mapped_column(Float)
    species: Mapped[str] = mapped_column(String(32), index=True)
    count: Mapped[int] = mapped_column(Integer)
    recorded_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VectorRisk(Base):
    """H7: ward vector risk per day, with the driving factors (contract for other modules)."""
    __tablename__ = "w2_vector_risk"
    __table_args__ = (UniqueConstraint("ward_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    level: Mapped[str] = mapped_column(String(8))                    # normal | watch | warning | alert
    larval_level: Mapped[str] = mapped_column(String(8))
    case_level: Mapped[str] = mapped_column(String(8))
    drivers: Mapped[list] = mapped_column(JSON, default=list)        # up to 3: [{factor, value, level}]
    cases_4w: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
