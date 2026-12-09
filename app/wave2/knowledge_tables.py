"""Wave 2 X8 risk communication, X10 capacity building academy, X11 research and open data: new tables only."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

HAZARDS = ("heat", "dengue", "diarrhoea", "leptospirosis", "vibrio_hab", "flood", "rabies")
AUDIENCES = ("ward", "lsgi", "fishers", "public")
MSG_STATUSES = ("draft", "approved", "published", "rejected", "withdrawn")
CHANNELS = ("household_page", "ward_channel", "whatsapp")
VERIFIED = ("unchecked", "true", "false", "unclear")
RUMOUR_STATUSES = ("open", "responding", "closed")
REQUEST_STATUSES = ("submitted", "under_review", "approved", "declined", "withdrawn")
PUB_STATUSES = ("planned", "submitted", "published")


# ------------------------------------------------------------------ X8
class W2CommsTemplate(Base):
    """Bilingual advisory template per hazard. ML is machine-assisted until a person marks it reviewed."""
    __tablename__ = "w2_comms_template"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    hazard: Mapped[str] = mapped_column(String(20), index=True)
    title_en: Mapped[str] = mapped_column(String(200))
    text_en: Mapped[str] = mapped_column(Text)
    text_ml: Mapped[str] = mapped_column(Text)
    ml_machine: Mapped[bool] = mapped_column(Boolean, default=True)
    ml_reviewed_by: Mapped[str | None] = mapped_column(String(60))
    audience: Mapped[str] = mapped_column(String(10), default="ward")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class W2CommsMessage(Base):
    """A message built from a template (or free text). Nothing is public until an MO approves and publishes it."""
    __tablename__ = "w2_comms_message"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    template_key: Mapped[str | None] = mapped_column(String(40))
    hazard: Mapped[str] = mapped_column(String(20), index=True)
    audience: Mapped[str] = mapped_column(String(10), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    lsgi_id: Mapped[int | None] = mapped_column(Integer, index=True)
    text_en: Mapped[str] = mapped_column(Text)
    text_ml: Mapped[str] = mapped_column(Text)
    ml_machine: Mapped[bool] = mapped_column(Boolean, default=True)
    channels: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    approved_by: Mapped[str | None] = mapped_column(String(60))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_on: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class W2CommsOutbox(Base):
    """WhatsApp outbox. Rows are only queued; nothing is sent by the system (provider disabled, placeholder)."""
    __tablename__ = "w2_comms_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(Integer, index=True)
    channel: Mapped[str] = mapped_column(String(12), default="whatsapp")
    audience_label: Mapped[str] = mapped_column(String(120))        # e.g. "Ward 12 channel"; never phone numbers
    text: Mapped[str] = mapped_column(Text)                         # EN + ML as approved
    status: Mapped[str] = mapped_column(String(10), default="queued", index=True)   # queued | sent_by_hand | cancelled
    queued_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    handled_by: Mapped[str | None] = mapped_column(String(60))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)


class W2CommsRumour(Base):
    """Rumour log: what is being said, where it was heard, whether it checks out, and the response."""
    __tablename__ = "w2_comms_rumour"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    heard_at: Mapped[date] = mapped_column(Date, default=date.today, index=True)
    heard_where: Mapped[str] = mapped_column(String(200))
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    claim: Mapped[str] = mapped_column(Text)
    hazard: Mapped[str | None] = mapped_column(String(20))
    verified: Mapped[str] = mapped_column(String(10), default="unchecked", index=True)
    response: Mapped[str | None] = mapped_column(Text)
    response_message_id: Mapped[int | None] = mapped_column(Integer)   # public response goes through a message
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    logged_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


# ------------------------------------------------------------------ X10
class W2AcademyCourse(Base):
    __tablename__ = "w2_academy_course"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    title_en: Mapped[str] = mapped_column(String(200))
    title_ml: Mapped[str | None] = mapped_column(String(300))
    audience: Mapped[str] = mapped_column(String(20), index=True)   # asha | vet | fisher | ward_member | student
    summary: Mapped[str | None] = mapped_column(Text)
    pass_mark: Mapped[int] = mapped_column(Integer, default=70)     # percent
    min_sessions: Mapped[int] = mapped_column(Integer, default=1)   # attendance needed besides the quiz
    status: Mapped[str] = mapped_column(String(12), default="draft")   # draft (for review) | published
    content_draft: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class W2AcademyModule(Base):
    """A module / lesson. Markdown stored in the database."""
    __tablename__ = "w2_academy_module"
    __table_args__ = (UniqueConstraint("course_id", "position"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(Integer, index=True)
    position: Mapped[int] = mapped_column(Integer)
    title_en: Mapped[str] = mapped_column(String(200))
    title_ml: Mapped[str | None] = mapped_column(String(300))
    content_md: Mapped[str] = mapped_column(Text, default="")


class W2AcademyQuestion(Base):
    __tablename__ = "w2_academy_question"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(Integer, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    text_en: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[int] = mapped_column(Integer)                    # index into options


class W2AcademySession(Base):
    """A training session (class, field day). Attendance is recorded against it."""
    __tablename__ = "w2_academy_session"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(Integer, index=True)
    held_on: Mapped[date] = mapped_column(Date, index=True)
    venue: Mapped[str | None] = mapped_column(String(200))
    trainer: Mapped[str | None] = mapped_column(String(120))


class W2AcademyEnrolment(Base):
    """One participant on one course. Name and phone are PII: shown to PII roles only."""
    __tablename__ = "w2_academy_enrolment"
    __table_args__ = (UniqueConstraint("course_id", "name", "phone"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(15), default="")
    group: Mapped[str | None] = mapped_column(String(20))           # asha | vet | fisher | ward_member | student | other
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    consent_name: Mapped[bool] = mapped_column(Boolean, default=False)   # name may show on public verification
    status: Mapped[str] = mapped_column(String(10), default="enrolled", index=True)   # enrolled | completed | dropped
    best_score: Mapped[int | None] = mapped_column(Integer)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_on: Mapped[date | None] = mapped_column(Date)
    cert_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2AcademyAttendance(Base):
    __tablename__ = "w2_academy_attendance"
    __table_args__ = (UniqueConstraint("session_id", "enrolment_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, index=True)
    enrolment_id: Mapped[int] = mapped_column(Integer, index=True)


class W2AcademyAttempt(Base):
    __tablename__ = "w2_academy_attempt"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enrolment_id: Mapped[int] = mapped_column(Integer, index=True)
    score_pct: Mapped[int] = mapped_column(Integer)
    correct: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


# ------------------------------------------------------------------ X11
class W2OpenDataset(Base):
    """Data catalogue entry. Exportable datasets (builder set) are de-identified ward-level aggregates."""
    __tablename__ = "w2_open_dataset"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(String(200))
    licence: Mapped[str] = mapped_column(String(40), default="CC-BY-4.0")
    update_frequency: Mapped[str] = mapped_column(String(30), default="monthly")
    columns: Mapped[list] = mapped_column(JSON, default=list)        # [{name, description}]
    doi: Mapped[str | None] = mapped_column(String(120))             # placeholder until minted
    builder: Mapped[str | None] = mapped_column(String(40))          # exporter key; None = catalogue only
    placeholder: Mapped[bool] = mapped_column(Boolean, default=True) # licence / DOI / owner not yet confirmed
    published: Mapped[bool] = mapped_column(Boolean, default=False)  # governance sign-off for export


class W2OpenRequest(Base):
    """Research data request. Decision is made by the governance committee (X7 register holds the agreements)."""
    __tablename__ = "w2_open_request"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    requester: Mapped[str] = mapped_column(String(120))
    affiliation: Mapped[str | None] = mapped_column(String(200))
    contact: Mapped[str | None] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(Text)
    ethics_approval_no: Mapped[str | None] = mapped_column(String(80))
    datasets: Mapped[list] = mapped_column(JSON, default=list)       # dataset keys
    status: Mapped[str] = mapped_column(String(14), default="submitted", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(60))
    decided_on: Mapped[date | None] = mapped_column(Date)
    decision_note: Mapped[str | None] = mapped_column(Text)
    agreement_id: Mapped[int | None] = mapped_column(Integer)        # oh_joint_agreement.id (X7), read-only link
    submitted_by: Mapped[str | None] = mapped_column(String(60))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2OpenPublication(Base):
    __tablename__ = "w2_open_publication"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(300))
    authors: Mapped[str | None] = mapped_column(String(400))
    venue: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="planned", index=True)
    datasets: Mapped[list] = mapped_column(JSON, default=list)
    doi: Mapped[str | None] = mapped_column(String(120))
    target_date: Mapped[date | None] = mapped_column(Date)
    updated_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class W2OpenExportLog(Base):
    __tablename__ = "w2_open_export_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_key: Mapped[str] = mapped_column(String(40), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    by: Mapped[str | None] = mapped_column(String(60))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    cells_suppressed: Mapped[int] = mapped_column(Integer, default=0)
