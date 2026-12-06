"""Programme framework tables (docs/PROGRAMMES.md). Generic: every programme uses the same tables; what differs is the
definition file in app/programmes/defs/. No names or phones here: those stay in person_pii / household_pii and are
joined only for roles that may see them. Free text is limited to short notes that never reach the brain or exports.

Created by init_db() because app/ext_programmes.py imports this module.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class ProgrammeDef(Base):
    """One loaded version of a definition file. A new row is written when the file's content changes."""
    __tablename__ = "programme_def"
    __table_args__ = (UniqueConstraint("key", "digest"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(30), index=True)
    version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))                       # active | draft | retired
    digest: Mapped[str] = mapped_column(String(64))
    body: Mapped[dict] = mapped_column(JSON, default=dict)
    loaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    current: Mapped[bool] = mapped_column(Boolean, default=True)


class ProgrammeEnrolment(Base):
    """A person or household in a programme. One open (non-terminal) enrolment per programme and entity."""
    __tablename__ = "programme_enrolment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    programme: Mapped[str] = mapped_column(String(30), index=True)
    def_version: Mapped[str | None] = mapped_column(String(20))
    entity_type: Mapped[str] = mapped_column(String(10))                  # person | household
    entity_id: Mapped[str] = mapped_column(String(16), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)      # the household (for a person: at enrolment)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    state: Mapped[str] = mapped_column(String(20), index=True)
    state_since: Mapped[date | None] = mapped_column(Date)
    enrolled_on: Mapped[date | None] = mapped_column(Date, index=True)
    enrolled_by: Mapped[str | None] = mapped_column(String(60))
    external_ref: Mapped[str | None] = mapped_column(String(40), index=True)    # e.g. Ni-kshay ID
    facility: Mapped[str | None] = mapped_column(String(40))                    # programme_facility.key
    asha_username: Mapped[str | None] = mapped_column(String(60), index=True)  # assigned ASHA (via ward)
    data: Mapped[dict] = mapped_column(JSON, default=dict)                      # declared fields only (coded)
    score: Mapped[float | None] = mapped_column(Float)                          # latest screening score
    band: Mapped[str | None] = mapped_column(String(12))
    factors: Mapped[list] = mapped_column(JSON, default=list)                   # rule keys that matched
    outcome: Mapped[str | None] = mapped_column(String(30))
    closed_on: Mapped[date | None] = mapped_column(Date)
    candidate_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProgrammeEvent(Base):
    """Everything that happens to an enrolment: enrolled, state changes, field changes, task results, referrals."""
    __tablename__ = "programme_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    programme: Mapped[str] = mapped_column(String(30), index=True)
    enrolment_id: Mapped[int | None] = mapped_column(Integer, index=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    entity_id: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(12), index=True)    # enrolled | state | field | task | referral | alert
    from_state: Mapped[str | None] = mapped_column(String(20))
    to_state: Mapped[str | None] = mapped_column(String(20))
    on: Mapped[date] = mapped_column(Date, index=True)
    by: Mapped[str | None] = mapped_column(String(60))
    role: Mapped[str | None] = mapped_column(String(12))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(String(300))        # never exported, never in the brain
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProgrammeTask(Base):
    """A due item for a role (usually the ASHA of the ward): follow-up visits, referral checks, alert checks."""
    __tablename__ = "programme_task"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_key: Mapped[str] = mapped_column(String(120), unique=True)   # idempotency
    programme: Mapped[str] = mapped_column(String(30), index=True)
    enrolment_id: Mapped[int | None] = mapped_column(Integer, index=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    entity_id: Mapped[str] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    task_key: Mapped[str] = mapped_column(String(30))
    state: Mapped[str | None] = mapped_column(String(20))        # enrolment state that made it
    owner_role: Mapped[str] = mapped_column(String(12), index=True)
    assignee: Mapped[str | None] = mapped_column(String(60), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=1)
    title_en: Mapped[str] = mapped_column(String(200))
    title_ml: Mapped[str | None] = mapped_column(String(400))
    due: Mapped[date | None] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)   # open | done | not_done | cancelled
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    done_by: Mapped[str | None] = mapped_column(String(60))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProgrammeCandidate(Base):
    """A proposal from the screening rules. Never an enrolment by itself: a person accepts or dismisses it."""
    __tablename__ = "programme_candidate"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    programme: Mapped[str] = mapped_column(String(30), index=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    entity_id: Mapped[str] = mapped_column(String(16), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    reasons: Mapped[list] = mapped_column(JSON, default=list)                  # rule keys
    score: Mapped[float] = mapped_column(Float, default=0)
    band: Mapped[str | None] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | accepted | dismissed | lapsed
    first_proposed: Mapped[date | None] = mapped_column(Date)
    last_seen: Mapped[date | None] = mapped_column(Date)
    reviewed_by: Mapped[str | None] = mapped_column(String(60))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_reason: Mapped[str | None] = mapped_column(String(30))             # coded dismissal reason
    dismissed_until: Mapped[date | None] = mapped_column(Date)
    enrolment_id: Mapped[int | None] = mapped_column(Integer)


class ProgrammeScreening(Base):
    """Answers to a programme's short screening / intake form (coded answers only)."""
    __tablename__ = "programme_screening"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    programme: Mapped[str] = mapped_column(String(30), index=True)
    entity_type: Mapped[str] = mapped_column(String(10))
    entity_id: Mapped[str] = mapped_column(String(16), index=True)
    on: Mapped[date] = mapped_column(Date, index=True)
    by: Mapped[str | None] = mapped_column(String(60))
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ProgrammeFacility(Base):
    """Local referral targets per programme (e.g. the designated microscopy centre, the NPHCE clinic, Vayomithram)."""
    __tablename__ = "programme_facility"
    __table_args__ = (UniqueConstraint("programme", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    programme: Mapped[str] = mapped_column(String(30), index=True)
    key: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    facility_type: Mapped[str] = mapped_column(String(40))       # one of the definition's referral_targets
    area: Mapped[str | None] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ReliefCamp(Base):
    """Disaster programme: a relief camp (school, community hall) opened by the LSGI."""
    __tablename__ = "relief_camp"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160))
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    capacity: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)     # open | closed
    opened_on: Mapped[date | None] = mapped_column(Date)
    opened_by: Mapped[str | None] = mapped_column(String(60))
    closed_on: Mapped[date | None] = mapped_column(Date)
    closed_by: Mapped[str | None] = mapped_column(String(60))
    trigger: Mapped[str | None] = mapped_column(String(12))      # flood | tide | cyclone | other


class ReliefCampStay(Base):
    """A household (or an unregistered group, hh_id empty) staying at a relief camp, with coded needs."""
    __tablename__ = "relief_camp_stay"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(Integer, index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    persons: Mapped[int] = mapped_column(Integer, default=1)
    arrived_on: Mapped[date | None] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)
    needs: Mapped[dict] = mapped_column(JSON, default=dict)      # coded keys from the definition's relief_needs
    registered_by: Mapped[str | None] = mapped_column(String(60))
