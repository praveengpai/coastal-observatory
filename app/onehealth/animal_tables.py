"""A3 veterinary sentinel tables. A1 (census) and A2 (events) use the shared core_tables.AnimalHolding and
AnimalEvent; nothing here duplicates them."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class AnimalVetWeek(Base):
    """One weekly report from a vet facility (week starts Monday, like IDSP). nil = 'nothing to report'."""
    __tablename__ = "oh_animal_vet_week"
    __table_args__ = (UniqueConstraint("facility_code", "week_start"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    nil: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AnimalVetCount(Base):
    __tablename__ = "oh_animal_vet_count"
    __table_args__ = (UniqueConstraint("week_id", "species", "syndrome"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_id: Mapped[int] = mapped_column(ForeignKey("oh_animal_vet_week.id"), index=True)
    species: Mapped[str] = mapped_column(String(16))
    syndrome: Mapped[str] = mapped_column(String(24), index=True)
    n: Mapped[int] = mapped_column(Integer, default=0)


class AnimalVetDx(Base):
    __tablename__ = "oh_animal_vet_dx"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_id: Mapped[int] = mapped_column(ForeignKey("oh_animal_vet_week.id"), index=True)
    disease: Mapped[str] = mapped_column(String(24), index=True)
    species: Mapped[str | None] = mapped_column(String(16))
    n: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str | None] = mapped_column(String(200))
