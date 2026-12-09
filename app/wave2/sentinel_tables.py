"""H10 Clinic and lab sentinel network tables. No names or phones: reports carry counts, ward and facility only.

Facilities also mirror into the shared oh_facility table (kind = sentinel kind) so other modules can point at them.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

FACILITY_KINDS = ("phc", "fhc", "chc", "taluk_hospital", "private_clinic", "private_lab", "public_lab")
AGE_BANDS = ("0_4", "5_14", "15_59", "60_plus")
RESULTS = ("positive", "negative", "equivocal")
TESTS = ("ns1", "igm_elisa", "rdt", "culture", "pcr")
STATUSES = ("on_time", "late", "missing", "pending")
CHANNELS = ("form", "csv", "push", "api")


class W2SentinelFacility(Base):
    __tablename__ = "w2_sentinel_facility"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)            # SN-PHC-01
    kind: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    district_code: Mapped[str | None] = mapped_column(String(2), index=True)
    lsgi_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)           # geo_ward.id
    report_day: Mapped[int] = mapped_column(Integer, default=0)               # 0=Monday .. 6=Sunday of the following week
    contact_role: Mapped[str] = mapped_column(String(12), default="mo")       # role, never a person
    placeholder: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    reporting_from: Mapped[date | None] = mapped_column(Date)                 # Monday of first expected week
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2SentinelReport(Base):
    """Weekly syndromic report (Form P style): one per facility per Monday-Sunday week."""
    __tablename__ = "w2_sentinel_report"
    __table_args__ = (UniqueConstraint("facility_code", "week_start"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    first_submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    channel: Mapped[str] = mapped_column(String(8), default="form")
    nil: Mapped[bool] = mapped_column(Boolean, default=False)                 # explicit nil report
    unusual_text: Mapped[str | None] = mapped_column(Text)                   # free text, must not hold names


class W2SentinelCount(Base):
    """Counts of one report by syndrome and age band (denormalised ward/week for fast aggregation)."""
    __tablename__ = "w2_sentinel_count"
    __table_args__ = (UniqueConstraint("report_id", "syndrome", "age_band"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(Integer, index=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    syndrome: Mapped[str] = mapped_column(String(16), index=True)
    age_band: Mapped[str] = mapped_column(String(8))
    n: Mapped[int] = mapped_column(Integer, default=0)


class W2SentinelLab(Base):
    """Lab-confirmed case report (Form L style). Ward of residence only; no names."""
    __tablename__ = "w2_sentinel_lab"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ref: Mapped[str | None] = mapped_column(String(64), unique=True)          # lab's own accession no, idempotent
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    disease: Mapped[str] = mapped_column(String(16), index=True)              # app.idsp P_DISEASES code
    test: Mapped[str] = mapped_column(String(12))
    result: Mapped[str] = mapped_column(String(10), index=True)
    sample_date: Mapped[date] = mapped_column(Date, index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)          # ward of residence
    age_band: Mapped[str | None] = mapped_column(String(8))
    reported_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reported_by: Mapped[str | None] = mapped_column(String(60))
    channel: Mapped[str] = mapped_column(String(8), default="form")


class W2SentinelCompliance(Base):
    __tablename__ = "w2_sentinel_compliance"
    __table_args__ = (UniqueConstraint("facility_code", "week_start"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(8), index=True)                 # on_time | late | missing | pending
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2SentinelReminder(Base):
    """Reminder outbox: drafts only, never sent by the system. A person sends them (enabled=false in placeholders)."""
    __tablename__ = "w2_sentinel_reminder"
    __table_args__ = (UniqueConstraint("facility_code", "week_start", "state"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    week_start: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(12))                            # due_soon | overdue
    contact_role: Mapped[str] = mapped_column(String(12))
    channel: Mapped[str] = mapped_column(String(20))
    text_en: Mapped[str] = mapped_column(Text)
    text_ml: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8), default="draft", index=True)   # draft | sent | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2SentinelIntake(Base):
    __tablename__ = "w2_sentinel_intake"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    channel: Mapped[str] = mapped_column(String(8))
    kind: Mapped[str] = mapped_column(String(8))                              # reports | lab
    actor: Mapped[str | None] = mapped_column(String(60))
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
