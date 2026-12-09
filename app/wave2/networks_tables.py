"""Wave 2 networks (E7/E8/E9 scale-up) and A8 market interface: new tables only (w2_ prefix).

oh_site / oh_facility rows are created (new rows only) by the logic layer; nothing here alters an existing table.
No names or phones: inspectors are usernames, shop owners are never stored.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class NetSite(Base):
    """One member of a sampling network (stream canal | bathing | landing | market)."""
    __tablename__ = "w2_net_site"
    __table_args__ = (UniqueConstraint("stream", "ref_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stream: Mapped[str] = mapped_column(String(10), index=True)
    ref_code: Mapped[str] = mapped_column(String(16), index=True)            # oh_site.code, or oh_facility.code for markets
    area_code: Mapped[str | None] = mapped_column(String(8), index=True)     # KOCHI / ERN / ALP / KLM (placeholders)
    frequency: Mapped[str] = mapped_column(String(12), default="monthly")    # weekly | fortnightly | monthly
    team: Mapped[str | None] = mapped_column(String(40))
    start_date: Mapped[date] = mapped_column(Date, default=date.today)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SeafoodResult(Base):
    """E9 full: histamine, formalin and heavy-metal results (Wave 1 sample tables only hold NIO / Vibrio tests)."""
    __tablename__ = "w2_net_seafood_result"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_code: Mapped[str] = mapped_column(String(40), index=True)            # sample code or lot reference
    test_code: Mapped[str] = mapped_column(String(16), index=True)
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)  # landing centre
    facility_code: Mapped[str | None] = mapped_column(String(16), index=True)  # market
    clam_bed_code: Mapped[str | None] = mapped_column(String(16), index=True)
    matrix: Mapped[str] = mapped_column(String(12), default="fish")           # fish | shellfish | clam
    species: Mapped[str | None] = mapped_column(String(60))
    sampled_on: Mapped[date] = mapped_column(Date, index=True)
    value_num: Mapped[float | None] = mapped_column(Float)
    result: Mapped[str | None] = mapped_column(String(4))                    # pos | neg for formalin
    unit: Mapped[str | None] = mapped_column(String(12))
    limit_used: Mapped[float | None] = mapped_column(Float)
    exceeded: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    ratio: Mapped[float | None] = mapped_column(Float)                       # value / limit
    lab: Mapped[str | None] = mapped_column(String(40))
    entered_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint("lot_code", "test_code"),)


class ClamBed(Base):
    __tablename__ = "w2_net_clam_bed"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    area_code: Mapped[str | None] = mapped_column(String(8), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    classification: Mapped[str] = mapped_column(String(16), default="unclassified")
    status: Mapped[str] = mapped_column(String(12), default="open")           # open | restricted | closed
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class MarketFacility(Base):
    """A8 side table for oh_facility rows of kind market / slaughter: subtype and licence."""
    __tablename__ = "w2_market_facility"
    facility_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    subtype: Mapped[str] = mapped_column(String(16), index=True)             # poultry_shop | meat_stall | slaughter_point | fish_market
    area_code: Mapped[str | None] = mapped_column(String(8), index=True)
    licence_no: Mapped[str | None] = mapped_column(String(40))
    licence_valid_until: Mapped[date | None] = mapped_column(Date)
    handles_live_birds: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MarketInspection(Base):
    __tablename__ = "w2_market_inspection"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    inspected_on: Mapped[date] = mapped_column(Date, index=True)
    inspector: Mapped[str | None] = mapped_column(String(60))
    inspector_role: Mapped[str | None] = mapped_column(String(12))
    answers: Mapped[dict] = mapped_column(JSON, default=dict)                # item key -> option
    score: Mapped[float] = mapped_column(Float)                              # 0-100
    level: Mapped[str] = mapped_column(String(8), index=True)                # normal | watch | warning | alert
    n_answered: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MarketSampleLink(Base):
    """Links a Wave 1 pilot sample (oh_pilots_sample.sample_code) to a market facility."""
    __tablename__ = "w2_market_sample_link"
    __table_args__ = (UniqueConstraint("facility_code", "sample_code"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    sample_code: Mapped[str] = mapped_column(String(24), index=True)
    note: Mapped[str | None] = mapped_column(String(200))
    linked_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MarketReport(Base):
    """Die-off or sick birds / animals seen at a market, shop or slaughter point."""
    __tablename__ = "w2_market_report"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    facility_code: Mapped[str] = mapped_column(String(16), index=True)
    reported_on: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)                # poultry_dieoff | sick_birds | sick_animals | other
    species: Mapped[str | None] = mapped_column(String(16))
    n_sick: Mapped[int] = mapped_column(Integer, default=0)
    n_dead: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(String(300))
    reporter: Mapped[str | None] = mapped_column(String(60))
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    severity: Mapped[str] = mapped_column(String(8), default="watch")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
