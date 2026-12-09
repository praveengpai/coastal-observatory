"""H6 / X13 tables: Anganwadi registry and monthly growth counts, FIES food security, fishing days, skills register,
household equity profile, illness cost breakdown. New tables only; no names or phones (households by hh_id)."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class LivAnganwadi(Base):
    """An Anganwadi centre (registry seeded from placeholders, then corrected by staff)."""
    __tablename__ = "w2_liv_anganwadi"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class LivGrowthMonth(Base):
    """Counts only: one centre, one month. No child is named or identified."""
    __tablename__ = "w2_liv_growth_month"
    __table_args__ = (UniqueConstraint("centre_code", "month"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_code: Mapped[str] = mapped_column(String(20), index=True)
    month: Mapped[str] = mapped_column(String(7), index=True)             # YYYY-MM
    children_enrolled: Mapped[int] = mapped_column(Integer, default=0)
    weighed: Mapped[int] = mapped_column(Integer, default=0)
    underweight: Mapped[int] = mapped_column(Integer, default=0)
    stunted: Mapped[int] = mapped_column(Integer, default=0)
    wasted: Mapped[int] = mapped_column(Integer, default=0)
    sam: Mapped[int] = mapped_column(Integer, default=0)
    mam: Mapped[int] = mapped_column(Integer, default=0)
    pregnant_women: Mapped[int] = mapped_column(Integer, default=0)
    lactating_women: Mapped[int] = mapped_column(Integer, default=0)
    plw_covered: Mapped[int] = mapped_column(Integer, default=0)          # pregnant / lactating women covered
    thr_children: Mapped[int] = mapped_column(Integer, default=0)         # take-home ration, children
    thr_plw: Mapped[int] = mapped_column(Integer, default=0)              # take-home ration, women
    entered_by: Mapped[str | None] = mapped_column(String(60))
    channel: Mapped[str] = mapped_column(String(8), default="form")       # form | csv | push | poll
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class LivFies(Base):
    """FIES 8-item short scale for one household on one day. Items are yes/no for the past 30 days."""
    __tablename__ = "w2_liv_fies"
    __table_args__ = (UniqueConstraint("hh_id", "surveyed_on"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    surveyed_on: Mapped[date] = mapped_column(Date, index=True)
    items: Mapped[list] = mapped_column(JSON, default=list)               # eight 0/1 values, WORRIED..WHLDAY
    raw_score: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(10), index=True)             # secure | mild | moderate | severe
    entered_by: Mapped[str | None] = mapped_column(String(60))


class LivFishing(Base):
    """Fishing days for one fishing household for one week or month."""
    __tablename__ = "w2_liv_fishing"
    __table_args__ = (UniqueConstraint("hh_id", "period_start", "period_kind"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    period_start: Mapped[date] = mapped_column(Date, index=True)
    period_kind: Mapped[str] = mapped_column(String(5), default="week")   # week | month
    days_at_sea: Mapped[int] = mapped_column(Integer, default=0)
    days_lost_weather: Mapped[int] = mapped_column(Integer, default=0)
    days_lost_illness: Mapped[int] = mapped_column(Integer, default=0)
    days_lost_ban: Mapped[int] = mapped_column(Integer, default=0)
    catch_kg: Mapped[float | None] = mapped_column(Float)
    entered_by: Mapped[str | None] = mapped_column(String(60))
    channel: Mapped[str] = mapped_column(String(8), default="form")


class LivSkill(Base):
    """Skills and silver economy register. No names here; a person is linked only by person_id (optional)."""
    __tablename__ = "w2_liv_skill"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(2))
    skills: Mapped[list] = mapped_column(JSON, default=list)
    willing_work: Mapped[bool] = mapped_column(Boolean, default=False)
    willing_volunteer: Mapped[bool] = mapped_column(Boolean, default=False)
    matched_opportunity: Mapped[str | None] = mapped_column(String(30))  # opportunity type once matched
    matched_on: Mapped[date | None] = mapped_column(Date)
    entered_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class LivHhProfile(Base):
    """Equity attributes of a household where collected (side table, the survey itself is not changed)."""
    __tablename__ = "w2_liv_hh_profile"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    fishing_hh: Mapped[bool | None] = mapped_column(Boolean)
    ration_colour: Mapped[str | None] = mapped_column(String(10))
    social_group: Mapped[str | None] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class LivIllnessCost(Base):
    """Optional breakdown of an illness episode's cost, keyed by report.instance_id. Without a row,
    report.cost_rs counts as the direct medical cost and transport as 0."""
    __tablename__ = "w2_liv_illness_cost"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    medical_rs: Mapped[int | None] = mapped_column(Integer)
    transport_rs: Mapped[int | None] = mapped_column(Integer)
    entered_by: Mapped[str | None] = mapped_column(String(60))
