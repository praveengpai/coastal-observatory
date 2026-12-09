"""E6 ward climate and H8 climate-sensitive illness tables (new tables only; wards are geo_ward.id)."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

H8_CATEGORIES = ("heat_stroke", "heat_exhaustion", "heat_cramps", "heat_death", "flood_injury", "drowning",
                 "snake_bite", "skin_infection", "wound_infection")
HEAT_CATEGORIES = ("heat_stroke", "heat_exhaustion", "heat_cramps", "heat_death")
CERTAINTY = ("suspected", "confirmed")
OUTCOMES = ("recovered", "admitted", "referred", "died", "unknown")
WATERLOG_KINDS = ("rain", "tide", "both")


class ClimateObs(Base):
    """E6: one ward-day of weather inputs (IMD, station, CSV or manual)."""
    __tablename__ = "w2_climate_obs"
    __table_args__ = (UniqueConstraint("ward_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    rain_mm: Mapped[float | None] = mapped_column(Float)
    tmax_c: Mapped[float | None] = mapped_column(Float)
    tmin_c: Mapped[float | None] = mapped_column(Float)
    rh_pct: Mapped[float | None] = mapped_column(Float)
    tide_m: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16), default="manual")    # imd | station | csv | push | manual
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class WaterlogReport(Base):
    """E6: ward member / ASHA report of standing water (rain) or tide reach flooding."""
    __tablename__ = "w2_climate_waterlog"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    reported_on: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(8), default="rain")
    depth_cm: Mapped[float] = mapped_column(Float)
    days: Mapped[int] = mapped_column(Integer, default=1)               # how many days the water has stood
    note: Mapped[str | None] = mapped_column(String(300))
    reported_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SalinityReading(Base):
    """E6: well / household water salinity (TDS mg/L or conductivity); manual or CSV. Existing water_sample.tds is read
    separately at compute time, never copied."""
    __tablename__ = "w2_climate_salinity"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    tds_mg_l: Mapped[float | None] = mapped_column(Float)
    conductivity_us_cm: Mapped[float | None] = mapped_column(Float)
    well_label: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(12), default="manual")
    reported_by: Mapped[str | None] = mapped_column(String(60))


class ClimateHazard(Base):
    """E6: daily ward climate hazard level with drivers and the computed heat index (contract for H8 and others)."""
    __tablename__ = "w2_climate_hazard"
    __table_args__ = (UniqueConstraint("ward_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    level: Mapped[str] = mapped_column(String(8), index=True)           # normal | watch | warning | alert
    heat_index_c: Mapped[float | None] = mapped_column(Float)
    heat_wave: Mapped[str | None] = mapped_column(String(8))            # null | heat_wave | severe
    drivers: Mapped[list] = mapped_column(JSON, default=list)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class HeatAlertDraft(Base):
    """E6: heat alert text, EN + ML. Draft only; status never becomes 'sent' in code (a person sends it elsewhere)."""
    __tablename__ = "w2_climate_draft"
    __table_args__ = (UniqueConstraint("ward_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date)
    level: Mapped[str] = mapped_column(String(8))
    text_en: Mapped[str] = mapped_column(Text)
    text_ml: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ClimateCase(Base):
    """H8: climate-sensitive illness line list (NPCCHH heat-related illness format plus flood-related illness)."""
    __tablename__ = "w2_climate_case"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    onset_on: Mapped[date] = mapped_column(Date, index=True)
    reported_on: Mapped[date] = mapped_column(Date, default=date.today)
    category: Mapped[str] = mapped_column(String(16), index=True)
    certainty: Mapped[str] = mapped_column(String(10), default="suspected")
    facility: Mapped[str | None] = mapped_column(String(120))
    outcome: Mapped[str] = mapped_column(String(10), default="unknown")
    age_years: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(1))
    patient_name: Mapped[str | None] = mapped_column(String(120))        # PII roles only
    hi_onset_c: Mapped[float | None] = mapped_column(Float)             # ward heat index on onset day
    hi_prev3_max_c: Mapped[float | None] = mapped_column(Float)         # max over the 3 days before onset
    reported_by: Mapped[str] = mapped_column(String(60))
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
