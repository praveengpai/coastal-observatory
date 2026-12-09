"""Lab and genomics link tables: referrals of samples to partner labs with chain of custody, sequencing results."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

STATUSES = ("referred", "received", "sequenced", "result")      # chain of custody, forward only
PILLARS = ("human", "animal", "environment")


class OhW3GenReferral(Base):
    __tablename__ = "oh_w3_gen_referral"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_ref: Mapped[str] = mapped_column(String(60), index=True)       # "<module>:<sample id>", any module
    pillar: Mapped[str] = mapped_column(String(12))
    pathogen: Mapped[str | None] = mapped_column(String(80))
    collected_on: Mapped[date | None] = mapped_column(Date)
    partner_code: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(10), default="referred", index=True)
    history: Mapped[list] = mapped_column(JSON, default=list)             # [{status, on, by, note}]
    referred_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhW3GenResult(Base):
    __tablename__ = "oh_w3_gen_result"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    referral_id: Mapped[int | None] = mapped_column(Integer, index=True)
    source_ref: Mapped[str] = mapped_column(String(60), index=True)
    pillar: Mapped[str] = mapped_column(String(12), index=True)
    pathogen: Mapped[str] = mapped_column(String(80), index=True)
    lineage: Mapped[str | None] = mapped_column(String(40))
    clade: Mapped[str | None] = mapped_column(String(40))
    st: Mapped[str | None] = mapped_column(String(20))
    amr_genes: Mapped[list] = mapped_column(JSON, default=list)
    accession_db: Mapped[str] = mapped_column(String(8), default="pending")
    accession: Mapped[str | None] = mapped_column(String(40))
    collected_on: Mapped[date] = mapped_column(Date, index=True)
    recorded_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
