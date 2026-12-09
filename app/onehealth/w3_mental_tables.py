"""H11 tables: climate events, post-event screens (PHQ-4, PC-PTSD-5), referrals. Sticker codes only, no names."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

EVENT_KINDS = ("flood", "cyclone", "storm_surge", "sea_erosion", "evacuation_camp")
INSTRUMENTS = ("phq4", "pcptsd5")


class OhW3MentalEvent(Base):
    __tablename__ = "oh_w3_mental_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str | None] = mapped_column(String(80))
    ward_ids: Mapped[list] = mapped_column(JSON, default=list)
    households_displaced: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhW3MentalScreen(Base):
    __tablename__ = "oh_w3_mental_screen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(Integer, index=True)
    person_id: Mapped[str] = mapped_column(String(16), index=True)       # sticker code
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    screened_on: Mapped[date] = mapped_column(Date, index=True)
    instrument: Mapped[str] = mapped_column(String(8))
    answers: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(10))          # normal|mild|moderate|severe or negative|positive
    positive: Mapped[bool] = mapped_column(Boolean, default=False)
    self_harm: Mapped[bool] = mapped_column(Boolean, default=False)
    consent: Mapped[bool] = mapped_column(Boolean, default=True)
    screener: Mapped[str | None] = mapped_column(String(60))
    screener_role: Mapped[str | None] = mapped_column(String(12))
    referral_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhW3MentalReferral(Base):
    __tablename__ = "oh_w3_mental_referral"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    screen_id: Mapped[int] = mapped_column(Integer, index=True)
    event_id: Mapped[int] = mapped_column(Integer, index=True)
    person_id: Mapped[str] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    urgency: Mapped[str] = mapped_column(String(8))        # urgent | routine
    to: Mapped[str] = mapped_column(String(16))            # "MO / DMHP" | "MO"
    reason: Mapped[str] = mapped_column(String(40))        # self_harm | severe_phq4 | moderate_phq4 | ptsd_positive
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)   # open|contacted|completed|declined
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_on: Mapped[date | None] = mapped_column(Date)
    updated_by: Mapped[str | None] = mapped_column(String(60))
