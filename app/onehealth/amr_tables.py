"""X6 One Health AMR tables: sample (where it came from), isolate (what grew and how it tested), antibiotic use.
No names or phones. Households appear only by sticker code (hh_id) and are never exported."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class OhAmrSample(Base):
    __tablename__ = "oh_amr_sample"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    sector: Mapped[str] = mapped_column(String(12), index=True)             # human | animal | environment
    matrix: Mapped[str] = mapped_column(String(32), index=True)
    bottle_code: Mapped[str | None] = mapped_column(String(12), index=True)  # models.WaterSample.bottle_code
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)
    facility_code: Mapped[str | None] = mapped_column(String(16), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    lab: Mapped[str | None] = mapped_column(String(40))
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhAmrIsolate(Base):
    __tablename__ = "oh_amr_isolate"
    __table_args__ = (UniqueConstraint("sample_code", "isolate_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_code: Mapped[str] = mapped_column(String(32), index=True)
    isolate_no: Mapped[int] = mapped_column(Integer, default=1)
    organism: Mapped[str] = mapped_column(String(60), default="Escherichia coli")
    esbl: Mapped[bool | None] = mapped_column(Boolean)
    esbl_method: Mapped[str | None] = mapped_column(String(24))
    esbl_count: Mapped[float | None] = mapped_column(Float)                 # ESBL E. coli per count_unit
    total_ecoli_count: Mapped[float | None] = mapped_column(Float)          # all E. coli per count_unit
    count_unit: Mapped[str | None] = mapped_column(String(10))              # per_100ml | per_g
    ast: Mapped[dict] = mapped_column(JSON, default=dict)                   # {code: {sir, mic, zone}}
    carbapenem_resistant: Mapped[bool] = mapped_column(Boolean, default=False)
    colistin_resistant: Mapped[bool] = mapped_column(Boolean, default=False)
    genes: Mapped[list] = mapped_column(JSON, default=list)
    tested_on: Mapped[date | None] = mapped_column(Date)
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhAmrUse(Base):
    __tablename__ = "oh_amr_use"
    __table_args__ = (UniqueConstraint("sector", "unit_kind", "unit_ref", "period", "antibiotic", "source"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sector: Mapped[str] = mapped_column(String(12), index=True)             # human | animal | aquaculture
    unit_kind: Mapped[str] = mapped_column(String(12))                      # household | farm | facility | ward | other
    unit_ref: Mapped[str] = mapped_column(String(40), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    period: Mapped[str] = mapped_column(String(8))                          # YYYY | YYYY-MM | YYYY-Qn
    period_start: Mapped[date | None] = mapped_column(Date, index=True)
    antibiotic: Mapped[str] = mapped_column(String(40), index=True)
    aware: Mapped[str] = mapped_column(String(12), index=True)              # Access | Watch | Reserve
    quantity: Mapped[float | None] = mapped_column(Float)
    quantity_unit: Mapped[str | None] = mapped_column(String(12))
    used: Mapped[bool | None] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(10))                         # survey | pharmacy | vet | farm
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
