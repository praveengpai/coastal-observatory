"""Tables of the Epidemic Preparedness and Response Engine (docs/EPIDEMIC_ENGINE_SPEC.md, Phase 1).

Own tables only (prefix epi_); the engine READS the IDSP, household, water and weather tables and never alters
them. No names or phones are stored here: households appear by their sticker code, people not at all.
Names are looked up at display time, and only for roles that read person_pii (security.PII_ROLES).
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class EpiRun(Base):
    """One threat-ranking run (scheduled weekly job or a manual 'run now')."""
    __tablename__ = "epi_run"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    by: Mapped[str | None] = mapped_column(String(60))
    trigger: Mapped[str] = mapped_column(String(10), default="scheduled")      # scheduled | manual | tabletop
    week_start: Mapped[date] = mapped_column(Date, index=True)
    as_of: Mapped[date] = mapped_column(Date)
    units: Mapped[int] = mapped_column(Integer, default=0)
    weights: Mapped[dict] = mapped_column(JSON, default=dict)                  # weights used, for audit
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class EpiRisk(Base):
    """Ward (or legacy site) x priority disease x week: low / watch / high with the factors that drove it."""
    __tablename__ = "epi_risk"
    __table_args__ = (UniqueConstraint("week_start", "unit_key", "disease"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(Integer, index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    unit_key: Mapped[str] = mapped_column(String(20), index=True)              # W<geo_ward.id> or S:<site code>
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    disease: Mapped[str] = mapped_column(String(12), index=True)
    score: Mapped[float] = mapped_column(Float, default=0)
    level: Mapped[str] = mapped_column(String(6), default="low")               # low | watch | high
    factors: Mapped[list] = mapped_column(JSON, default=list)                 # [{code, points, n, text, text_safe}]
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_level: Mapped[str | None] = mapped_column(String(6))
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EpiLog(Base):
    """Every engine step: who, when, what, and the edit diff. Append-only."""
    __tablename__ = "epi_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    username: Mapped[str | None] = mapped_column(String(60))
    role: Mapped[str | None] = mapped_column(String(12))
    entity: Mapped[str] = mapped_column(String(12), index=True)    # response | playbook | setting | task | sitrep | run
    entity_id: Mapped[int | None] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class EpiPlaybook(Base):
    """One version of a playbook file (app/playbooks/<key>.json). Usable only once the MO AND the DSO approved it."""
    __tablename__ = "epi_playbook"
    __table_args__ = (UniqueConstraint("key", "version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(20), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[dict] = mapped_column(JSON, default=dict)
    digest: Mapped[str] = mapped_column(String(64))
    loaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    mo_by: Mapped[str | None] = mapped_column(String(60))
    mo_at: Mapped[datetime | None] = mapped_column(DateTime)
    dso_by: Mapped[str | None] = mapped_column(String(60))
    dso_at: Mapped[datetime | None] = mapped_column(DateTime)
    retired: Mapped[bool] = mapped_column(Boolean, default=False)
    learning: Mapped[list] = mapped_column(JSON, default=list)                # before/after results of responses


class EpiResponse(Base):
    """A response record: trigger -> draft -> approve -> hand over -> report -> learn."""
    __tablename__ = "epi_response"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_key: Mapped[str] = mapped_column(String(20), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    playbook_key: Mapped[str] = mapped_column(String(20), index=True)
    playbook_id: Mapped[int | None] = mapped_column(Integer)
    disease: Mapped[str | None] = mapped_column(String(12))
    trigger_kind: Mapped[str] = mapped_column(String(10))                     # alert | risk | manual
    alert_ids: Mapped[str] = mapped_column(String(200), default="")           # IdspAlert ids, space-separated
    risk_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    dso_level: Mapped[bool] = mapped_column(Boolean, default=False)           # a linked alert goes to the DSO
    status: Mapped[str] = mapped_column(String(12), default="drafted", index=True)
    # drafted | mo_approved (waiting for DSO) | approved (tasks handed over) | closed
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    drafted_by: Mapped[str] = mapped_column(String(60), default="AI-drafted (rules/template)")
    triggered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    mo_by: Mapped[str | None] = mapped_column(String(60))
    mo_at: Mapped[datetime | None] = mapped_column(DateTime)
    dso_by: Mapped[str | None] = mapped_column(String(60))
    dso_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    handed_over_at: Mapped[datetime | None] = mapped_column(DateTime)
    outbreak_declared: Mapped[bool] = mapped_column(Boolean, default=False)
    declared_by: Mapped[str | None] = mapped_column(String(60))
    declared_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_by: Mapped[str | None] = mapped_column(String(60))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    close_note: Mapped[str | None] = mapped_column(String(500))
    hub_export: Mapped[dict] = mapped_column(JSON, default=dict)              # Project Hub checklist + webhook result
    evaluation: Mapped[dict] = mapped_column(JSON, default=dict)              # {"2w": {...}, "4w": {...}}


class EpiTask(Base):
    """A task for a field or office role: response actions, household visits, follow-ups, verifications."""
    __tablename__ = "epi_task"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_key: Mapped[str] = mapped_column(String(90), unique=True)          # idempotency
    kind: Mapped[str] = mapped_column(String(10), index=True)                 # action | visit | followup | verify | review
    response_id: Mapped[int | None] = mapped_column(Integer, index=True)
    owner_role: Mapped[str] = mapped_column(String(12), index=True)
    unit_key: Mapped[str | None] = mapped_column(String(20), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    case_id: Mapped[int | None] = mapped_column(Integer, index=True)
    report_id: Mapped[str | None] = mapped_column(String(64), index=True)
    day: Mapped[int | None] = mapped_column(Integer)                          # follow-up day 3 / 7
    title_en: Mapped[str] = mapped_column(String(300))
    title_ml: Mapped[str | None] = mapped_column(String(600))
    detail: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    due: Mapped[date | None] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)   # open | done | not_done | cancelled
    notes: Mapped[str | None] = mapped_column(String(500))
    done_by: Mapped[str | None] = mapped_column(String(60))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    # follow-up answers
    outcome: Mapped[str | None] = mapped_column(String(10))   # recovered | still_ill | worse | referred | admitted | died
    days_ill: Mapped[int | None] = mapped_column(Integer)
    work_days: Mapped[int | None] = mapped_column(Integer)
    school_days: Mapped[int | None] = mapped_column(Integer)
    care: Mapped[str | None] = mapped_column(String(12))      # none | home | pharmacy | govt | private | admitted


class EpiSitrep(Base):
    __tablename__ = "epi_sitrep"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    response_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(8))                              # 48h | closure
    markdown: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")          # draft | approved
    drafted_by: Mapped[str] = mapped_column(String(60), default="AI-drafted (rules/template)")
    drafted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    edited_by: Mapped[str | None] = mapped_column(String(60))
    approved_by: Mapped[str | None] = mapped_column(String(60))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
