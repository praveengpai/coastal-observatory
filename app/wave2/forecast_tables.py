"""Tables of the epidemic engine Phases 2-3 (forecast module, docs/W2_FORECAST.md). New tables only; no names or phones."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class FcForecast(Base):
    """One forecast: unit x disease x origin week x horizon (1-4 weeks), with an interval. `observed` filled later."""
    __tablename__ = "w2_fc_forecast"
    __table_args__ = (UniqueConstraint("origin_week", "unit_key", "disease", "horizon"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    origin_week: Mapped[date] = mapped_column(Date, index=True)       # Monday of the last complete week used
    unit_key: Mapped[str] = mapped_column(String(20), index=True)     # W<ward id> | L<lsgi id> | S:<site>
    level: Mapped[str] = mapped_column(String(6), default="ward")     # ward | lsgi | site
    disease: Mapped[str] = mapped_column(String(12), index=True)
    horizon: Mapped[int] = mapped_column(Integer)
    target_week: Mapped[date] = mapped_column(Date, index=True)
    mean: Mapped[float] = mapped_column(Float)
    lo: Mapped[float] = mapped_column(Float)
    hi: Mapped[float] = mapped_column(Float)
    interval: Mapped[float] = mapped_column(Float, default=0.8)
    model: Mapped[str] = mapped_column(String(16))                    # baseline_mean | glm_nb
    reason: Mapped[str] = mapped_column(String(200), default="")
    observed: Mapped[int | None] = mapped_column(Integer)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    made_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FcAnomaly(Base):
    """Anomaly statistic for one unit x disease x week x method (ears_c1, ears_c2, ears_c3, farrington)."""
    __tablename__ = "w2_fc_anomaly"
    __table_args__ = (UniqueConstraint("week_start", "unit_key", "disease", "method"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    unit_key: Mapped[str] = mapped_column(String(20), index=True)
    disease: Mapped[str] = mapped_column(String(12), index=True)
    method: Mapped[str] = mapped_column(String(12))
    count: Mapped[int] = mapped_column(Integer, default=0)
    stat: Mapped[float | None] = mapped_column(Float)                 # z score, C3 sum, or Farrington upper bound
    threshold: Mapped[float | None] = mapped_column(Float)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FcStock(Base):
    """Stock held at a facility or ward (one row per scope x item). Minimum level falls back to the placeholder."""
    __tablename__ = "w2_fc_stock"
    __table_args__ = (UniqueConstraint("scope_kind", "scope_key", "item"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope_kind: Mapped[str] = mapped_column(String(8))                # facility | ward
    scope_key: Mapped[str] = mapped_column(String(20), index=True)    # oh_facility.code or ward id
    item: Mapped[str] = mapped_column(String(20))
    qty: Mapped[float] = mapped_column(Float, default=0)
    min_level: Mapped[float | None] = mapped_column(Float)
    updated_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FcModel(Base):
    """Model registry (Phase 3). A model's output appears only after the DSO approves that version."""
    __tablename__ = "w2_fc_model"
    __table_args__ = (UniqueConstraint("disease", "version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    disease: Mapped[str] = mapped_column(String(12), index=True)
    version: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16), default="logistic_l2")
    status: Mapped[str] = mapped_column(String(10), default="candidate")   # candidate | approved | rejected | retired
    features: Mapped[list] = mapped_column(JSON, default=list)
    coefficients: Mapped[dict] = mapped_column(JSON, default=dict)       # {"intercept", "weights": [...], "mean": [...], "scale": [...]}
    train_start: Mapped[date | None] = mapped_column(Date)
    train_end: Mapped[date | None] = mapped_column(Date)
    n_weeks: Mapped[int] = mapped_column(Integer, default=0)
    n_events: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    trained_by: Mapped[str | None] = mapped_column(String(60))
    trained_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(60))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(String(300))


class FcReview(Base):
    """Quarterly accuracy review: scientist writes, DSO acknowledges."""
    __tablename__ = "w2_fc_review"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quarter: Mapped[str] = mapped_column(String(8), unique=True)        # 2027Q1
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)            # snapshot of the accuracy panel
    scientist_by: Mapped[str | None] = mapped_column(String(60))
    scientist_note: Mapped[str | None] = mapped_column(String(2000))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    dso_by: Mapped[str | None] = mapped_column(String(60))
    dso_note: Mapped[str | None] = mapped_column(String(1000))
    dso_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(12), default="submitted")  # submitted | acknowledged


class FcQaLog(Base):
    """Q&A audit: who asked what kind of question. The question's free text is NOT stored."""
    __tablename__ = "w2_fc_qa_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    username: Mapped[str | None] = mapped_column(String(60))
    role: Mapped[str | None] = mapped_column(String(12))
    intent: Mapped[str] = mapped_column(String(16))
    disease: Mapped[str | None] = mapped_column(String(12))
    unit_key: Mapped[str | None] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(24), default="template")
