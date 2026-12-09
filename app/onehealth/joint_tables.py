"""X3/X4/X7 tables: events grouping signals, the append-only triage log, joint risk assessments, monthly joint
reviews and the governance register. Signals themselves live in core_tables.OhSignal (event_id links them here)."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

LEAD_AGENCIES = ("health", "animal_husbandry", "fisheries", "nio", "lsgi", "other")
EVENT_STATUSES = ("open", "monitoring", "closed")
JRA_STATUSES = ("draft", "agreed", "actions_done")
AGREEMENT_KINDS = ("dsa", "mou", "ethics", "sop", "committee", "data_request")
AGREEMENT_STATUSES = ("draft", "under_review", "signed", "expired", "withdrawn")


class OhJointEvent(Base):
    """An event groups one or more signals (OhSignal.event_id). Pillars and the joint flag are computed from them."""
    __tablename__ = "oh_joint_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(300))
    lead_agency: Mapped[str] = mapped_column(String(20), default="health")
    owner_role: Mapped[str | None] = mapped_column(String(12))
    owner_user: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    pillars: Mapped[list] = mapped_column(JSON, default=list)
    joint: Mapped[bool] = mapped_column(Boolean, default=False, index=True)       # >= 2 pillars
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class OhJointLog(Base):
    """Append-only: who did what, when and why, for signals, events, JRAs, reviews and agreements."""
    __tablename__ = "oh_joint_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    username: Mapped[str | None] = mapped_column(String(60))
    role: Mapped[str | None] = mapped_column(String(12))
    entity: Mapped[str] = mapped_column(String(12), index=True)       # signal | event | jra | review | agreement
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    event_id: Mapped[int | None] = mapped_column(Integer, index=True)  # timeline of an event includes its signals
    action: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(14))
    to_status: Mapped[str | None] = mapped_column(String(14))
    note: Mapped[str | None] = mapped_column(Text)


class OhJointJra(Base):
    """Joint risk assessment (adapted from the WHO/FAO/WOAH Tripartite JRA Operational Tool)."""
    __tablename__ = "oh_joint_jra"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(Integer, index=True)
    question: Mapped[str] = mapped_column(Text)
    likelihood: Mapped[int] = mapped_column(Integer, default=1)                   # 1-4
    impact: Mapped[int] = mapped_column(Integer, default=1)                       # 1-4
    confidence: Mapped[str] = mapped_column(String(8), default="low")             # low | medium | high
    overall: Mapped[str] = mapped_column(String(8), default="normal")             # from risk_matrix
    rationale: Mapped[str | None] = mapped_column(Text)
    actions: Mapped[list] = mapped_column(JSON, default=list)   # [{action, owner_agency, due, done, done_on}]
    status: Mapped[str] = mapped_column(String(14), default="draft", index=True)
    signoffs: Mapped[dict] = mapped_column(JSON, default=dict)  # {sector: {user, role, at}}
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    agreed_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class OhJointReview(Base):
    __tablename__ = "oh_joint_review"
    __table_args__ = (UniqueConstraint("month"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(String(7))                                 # YYYY-MM
    held_on: Mapped[date | None] = mapped_column(Date)
    attendees: Mapped[list] = mapped_column(JSON, default=list)                   # roles, no names
    agenda: Mapped[dict] = mapped_column(JSON, default=dict)                      # snapshot when recorded
    decisions: Mapped[str | None] = mapped_column(Text)
    minutes: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[str | None] = mapped_column(String(60))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhJointAgreement(Base):
    """X7 governance register: DSAs, MoUs, ethics approvals, SOPs, committees, data access requests."""
    __tablename__ = "oh_joint_agreement"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    seed_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(14), index=True)
    title: Mapped[str] = mapped_column(String(300))
    parties: Mapped[str | None] = mapped_column(String(400))
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)             # partner not yet confirmed
    status: Mapped[str] = mapped_column(String(14), default="draft", index=True)
    signed_on: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    doc_ref: Mapped[str | None] = mapped_column(String(300))                      # URL or path text, never a secret
    data_scope: Mapped[str | None] = mapped_column(String(300))                   # tables / modules covered
    notes: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
