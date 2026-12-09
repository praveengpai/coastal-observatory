"""X14 federation tables (all new, prefixed oh_w3_). Never hold names, phones or household ids."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class OhW3FedExport(Base):
    """Data-sharing ledger: one row per export run (download or, later, push). Append-only."""
    __tablename__ = "oh_w3_fed_export"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    by_user: Mapped[str] = mapped_column(String(60))
    by_role: Mapped[str] = mapped_column(String(12))
    channel: Mapped[str] = mapped_column(String(8), index=True)          # ihip | nohm | state
    dataset: Mapped[str] = mapped_column(String(40))
    period: Mapped[str | None] = mapped_column(String(40))
    fmt: Mapped[str] = mapped_column(String(8))                          # csv | json
    rows: Mapped[int] = mapped_column(Integer, default=0)
    destination: Mapped[str] = mapped_column(String(120))
    delivery: Mapped[str] = mapped_column(String(14), default="downloaded")   # downloaded | push_disabled
    agreement_id: Mapped[int | None] = mapped_column(Integer)            # oh_joint_agreement.id (X7), by id only
    agreement_ref: Mapped[str | None] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(String(300))


class OhW3FedStage(Base):
    """Manual replication stage ticks per LSGI (key = LGD code, 'geo:<id>' or a candidate key)."""
    __tablename__ = "oh_w3_fed_stage"
    __table_args__ = (UniqueConstraint("lsgi_key", "stage"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lsgi_key: Mapped[str] = mapped_column(String(40), index=True)
    stage: Mapped[str] = mapped_column(String(20))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhW3FedEpicap(Base):
    """OH-EpiCap assessment rounds: baseline, followup (self-assessment) and external (evaluator)."""
    __tablename__ = "oh_w3_fed_epicap"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    round: Mapped[str] = mapped_column(String(10), index=True)           # baseline | followup | external
    assessed_on: Mapped[date] = mapped_column(Date, default=date.today)
    assessor: Mapped[str | None] = mapped_column(String(120))            # person or evaluating body
    scores: Mapped[dict] = mapped_column(JSON, default=dict)             # indicator code -> 1..4
    notes: Mapped[str | None] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(Boolean, default=False)      # external report published
    report_ref: Mapped[str | None] = mapped_column(String(300))
    entered_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
