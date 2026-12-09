"""E7 canal and drain water, E8 bathing wells and ponds, E9 Vibrio in seafood, X9 citizen science, H9 fishers' health.

One shared sample model (oh_pilots_sample + oh_pilots_result) serves E7/E8/E9 and citizen samples. No names anywhere
except oh_pilots_volunteer_pii (admin / coordinator only). Fishers are never named; person_id is an optional sticker code.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class PilotSample(Base):
    __tablename__ = "oh_pilots_sample"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)      # P26-000123
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)           # OhSite: canal | bathing | landing_centre
    matrix: Mapped[str] = mapped_column(String(12), index=True)                        # water | sediment | fish | shellfish
    species: Mapped[str | None] = mapped_column(String(60))                            # fish / shellfish species
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    collected_by: Mapped[str | None] = mapped_column(String(60), index=True)           # username
    by_role: Mapped[str | None] = mapped_column(String(12))
    citizen: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    volunteer_code: Mapped[str | None] = mapped_column(String(12), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    readings: Mapped[dict] = mapped_column(JSON, default=dict)                         # field kit: tds, ph, aquadip ...
    photo_ref: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="collected", index=True)   # collected|received|tested|qc_rejected
    qc_status: Mapped[str] = mapped_column(String(10), default="na", index=True)       # na | pending | accepted | rejected
    qc_by: Mapped[str | None] = mapped_column(String(60))
    qc_at: Mapped[datetime | None] = mapped_column(DateTime)
    qc_note: Mapped[str | None] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PilotResult(Base):
    __tablename__ = "oh_pilots_result"
    __table_args__ = (UniqueConstraint("sample_code", "test_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_code: Mapped[str] = mapped_column(String(24), index=True)
    test_code: Mapped[str] = mapped_column(String(24), index=True)
    value_num: Mapped[float | None] = mapped_column(Float)
    result: Mapped[str | None] = mapped_column(String(4))                              # pos | neg
    unit: Mapped[str | None] = mapped_column(String(20))
    lab: Mapped[str | None] = mapped_column(String(40))
    tested_on: Mapped[date | None] = mapped_column(Date, index=True)
    qc: Mapped[str | None] = mapped_column(String(20))
    entered_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PilotVolunteer(Base):
    """X9 volunteer registry. Pseudonymous: contact details are in oh_pilots_volunteer_pii only."""
    __tablename__ = "oh_pilots_volunteer"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)                    # V26-0001
    username: Mapped[str | None] = mapped_column(String(60), unique=True)              # citizen login handle (use a code, not a name)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8))
    trained: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_on: Mapped[date | None] = mapped_column(Date)
    certified: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PilotVolunteerPII(Base):
    __tablename__ = "oh_pilots_volunteer_pii"
    code: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20))


class PilotObservation(Base):
    """X9 citizen observation (fish kill, foul water, algal bloom ...). Scientist QC before it counts."""
    __tablename__ = "oh_pilots_observation"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    obs_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)         # O26-000045
    kind: Mapped[str] = mapped_column(String(20), index=True)
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(400))
    photo_ref: Mapped[str | None] = mapped_column(String(200))
    collected_by: Mapped[str | None] = mapped_column(String(60), index=True)
    volunteer_code: Mapped[str | None] = mapped_column(String(12))
    qc_status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    qc_by: Mapped[str | None] = mapped_column(String(60))
    qc_at: Mapped[datetime | None] = mapped_column(DateTime)
    qc_note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FisherReport(Base):
    """H9 Vibrio-type illness in a fisher. No names; person_id is an optional sticker code."""
    __tablename__ = "oh_pilots_fisher_report"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reported_on: Mapped[date] = mapped_column(Date, index=True, default=date.today)
    onset: Mapped[date | None] = mapped_column(Date)
    illness: Mapped[str] = mapped_column(String(20), index=True)
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)           # landing centre
    cell_code: Mapped[str | None] = mapped_column(String(16), index=True)              # coastal cell
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    days_lost: Mapped[int] = mapped_column(Integer, default=0)
    person_id: Mapped[str | None] = mapped_column(String(20))
    index_day: Mapped[date | None] = mapped_column(Date)                               # E4 index row used
    index_score: Mapped[float | None] = mapped_column(Float)
    index_level: Mapped[str | None] = mapped_column(String(8), index=True)
    reporter: Mapped[str | None] = mapped_column(String(60))
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
