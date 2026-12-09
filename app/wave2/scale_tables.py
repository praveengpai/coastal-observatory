"""Wave 2 scale-up tables (new tables only): rollout registry, readiness checklist, Kochi flat/colony clusters,
NIO server move register and the Project Hub hand-off outbox."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class W2ScaleUnit(Base):
    """One rollout unit: a district, a camp area or the Kochi urban programme."""
    __tablename__ = "w2_scale_unit"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)            # D-07, CA-VYP, KOC-URBAN
    kind: Mapped[str] = mapped_column(String(12), index=True)                   # district | camp_area | urban
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    district_code: Mapped[str | None] = mapped_column(String(2), index=True)
    lsgd_codes: Mapped[list] = mapped_column(JSON, default=list)                # G07036 ... (scope: these LSGIs only)
    site_code: Mapped[str | None] = mapped_column(String(8))                    # project site (scope by site)
    stage: Mapped[str] = mapped_column(String(20), default="planned", index=True)
    stage_log: Mapped[list] = mapped_column(JSON, default=list)                 # [{stage, at, by, note}]
    planned_date: Mapped[date | None] = mapped_column(Date)
    targets: Mapped[dict] = mapped_column(JSON, default=dict)
    modules_live: Mapped[list] = mapped_column(JSON, default=list)              # catalogue codes switched on here
    placeholder: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(60))


class W2ScaleCheck(Base):
    """Readiness checklist item of one unit."""
    __tablename__ = "w2_scale_check"
    __table_args__ = (UniqueConstraint("unit_code", "item"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_code: Mapped[str] = mapped_column(String(16), index=True)
    item: Mapped[str] = mapped_column(String(24))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    done_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(300))


class W2UrbanCluster(Base):
    """A Kochi flat complex or colony mapped to Corporation divisions (geo_ward rows of the corporation)."""
    __tablename__ = "w2_urban_cluster"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)             # KC-001
    kind: Mapped[str] = mapped_column(String(8), default="flats")               # flats | colony
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    lsgi_no: Mapped[str] = mapped_column(String(3), default="901")              # 900 + serial
    district_code: Mapped[str] = mapped_column(String(2), default="07")
    division_nos: Mapped[list] = mapped_column(JSON, default=list)              # corporation ward (division) numbers
    ward_ids: Mapped[list] = mapped_column(JSON, default=list)                  # resolved geo_ward.id values
    site_code: Mapped[str | None] = mapped_column(String(8))                    # optional site.code (site_type colony/flats)
    premises_ids: Mapped[list] = mapped_column(JSON, default=list)              # household.premises_id values
    households_est: Mapped[int | None] = mapped_column(Integer)
    lat: Mapped[float | None] = mapped_column(nullable=True)
    lon: Mapped[float | None] = mapped_column(nullable=True)
    placeholder: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2NioStep(Base):
    """NIO server move status register (steps only; nothing is executed by the app)."""
    __tablename__ = "w2_nio_step"
    key: Mapped[str] = mapped_column(String(24), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    phase: Mapped[str] = mapped_column(String(12))
    title_en: Mapped[str] = mapped_column(String(300))
    title_ml: Mapped[str | None] = mapped_column(String(600))
    status: Mapped[str] = mapped_column(String(12), default="todo")             # todo | in_progress | done | blocked | na
    owner: Mapped[str | None] = mapped_column(String(80))
    due: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(400))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_by: Mapped[str | None] = mapped_column(String(60))


class W2Handoff(Base):
    """Outbox of action hand-offs for MAGICS Project Hub. Ward-level only; never household codes, names, phones."""
    __tablename__ = "w2_handoff"
    __table_args__ = (UniqueConstraint("source_kind", "source_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_kind: Mapped[str] = mapped_column(String(12))                        # signal | response | scale | manual
    source_key: Mapped[str] = mapped_column(String(80))                         # stable id, e.g. response:12:key
    sop_id: Mapped[str] = mapped_column(String(4), default="S0")
    title: Mapped[str] = mapped_column(String(300))
    title_ml: Mapped[str | None] = mapped_column(String(600))
    team: Mapped[str] = mapped_column(String(80))
    due_date: Mapped[date | None] = mapped_column(Date)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    unit_code: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)   # draft | ready | exported | cancelled
    hub_status: Mapped[str | None] = mapped_column(String(12))                  # open | in_progress | blocked | done | cancelled
    hub_note: Mapped[str | None] = mapped_column(String(400))
    hub_updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    history: Mapped[list] = mapped_column(JSON, default=list)
    export_batch: Mapped[str | None] = mapped_column(String(24))
    exported_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
