"""Tables of the Brain (unified observation layer). Own tables only (prefix brain_).

The module tables (household, station_record, water_sample, report, idsp_case, ...) stay the system of record.
The brain holds a derived, rebuildable copy of their coded values as observations keyed by ids only:
no names, phones, addresses or free text ever enter these tables (docs/BRAIN_ARCHITECTURE.md, "Privacy rules").
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class BrainModule(Base):
    """One registered module (mirrors app/brain/modules/<name>.py, external datasets and the model registry)."""
    __tablename__ = "brain_module"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    label_en: Mapped[str] = mapped_column(String(120))
    label_ml: Mapped[str | None] = mapped_column(String(240))
    kind: Mapped[str] = mapped_column(String(10), default="module")        # module | external | models
    entities: Mapped[list] = mapped_column(JSON, default=list)
    codes: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[str | None] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_refresh: Mapped[datetime | None] = mapped_column(DateTime)
    last_result: Mapped[dict] = mapped_column(JSON, default=dict)
    rows: Mapped[int] = mapped_column(Integer, default=0)


class BrainObservation(Base):
    """One coded value about one entity at one time. Upserted by (module, source_ref, code)."""
    __tablename__ = "brain_observation"
    __table_args__ = (
        UniqueConstraint("module", "source_ref", "code", name="uq_brain_obs_src"),
        Index("ix_brain_obs_code_time", "code", "observed_at"),
        Index("ix_brain_obs_entity", "entity_type", "entity_id"),
        Index("ix_brain_obs_ward_code", "ward_id", "code"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    module: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(12))      # person | household | ward | source | sample | camp | region
    entity_id: Mapped[str] = mapped_column(String(40))
    ward_id: Mapped[int | None] = mapped_column(Integer)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime)
    code: Mapped[str] = mapped_column(String(80))
    value_num: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(String(80))
    value_bool: Mapped[bool | None] = mapped_column(Boolean)
    unit: Mapped[str | None] = mapped_column(String(16))
    age_band: Mapped[str | None] = mapped_column(String(6))   # denormalised person dimensions (no birth dates)
    sex: Mapped[str | None] = mapped_column(String(2))
    source_ref: Mapped[str] = mapped_column(String(120))      # "<table>:<row id>[#part]", never a name
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BrainEntityLink(Base):
    """person <-> household <-> ward <-> source (and sample -> household, person -> camp) over time."""
    __tablename__ = "brain_entity_link"
    __table_args__ = (UniqueConstraint("module", "a_type", "a_id", "b_type", "b_id", "from_date", name="uq_brain_link"),
                      Index("ix_brain_link_a", "a_type", "a_id"), Index("ix_brain_link_b", "b_type", "b_id"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    module: Mapped[str] = mapped_column(String(40))
    a_type: Mapped[str] = mapped_column(String(12))
    a_id: Mapped[str] = mapped_column(String(40))
    b_type: Mapped[str] = mapped_column(String(12))
    b_id: Mapped[str] = mapped_column(String(40))
    relation: Mapped[str | None] = mapped_column(String(20))
    from_date: Mapped[datetime | None] = mapped_column(DateTime)
    to_date: Mapped[datetime | None] = mapped_column(DateTime)


class BrainDataset(Base):
    """An external dataset (CSV/XLSX upload or partner API) with its saved column -> code mapping."""
    __tablename__ = "brain_dataset"
    key: Mapped[str] = mapped_column(String(30), primary_key=True)
    label_en: Mapped[str] = mapped_column(String(120))
    label_ml: Mapped[str | None] = mapped_column(String(240))
    entity_type: Mapped[str] = mapped_column(String(12))
    id_column: Mapped[str] = mapped_column(String(60))
    date_column: Mapped[str | None] = mapped_column(String(60))
    ward_column: Mapped[str | None] = mapped_column(String(60))
    site_column: Mapped[str | None] = mapped_column(String(60))
    columns: Mapped[list] = mapped_column(JSON, default=list)      # [{column, code, type, unit, label_en, label_ml, allowed}]
    roles: Mapped[str] = mapped_column(String(200), default="")    # space-separated roles that may see its codes
    suppress: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BrainApiKey(Base):
    """A partner API key. Only a SHA-256 hash is stored; the key is shown once when it is made."""
    __tablename__ = "brain_api_key"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prefix: Mapped[str] = mapped_column(String(12), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    partner: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(8))                  # ingest | read
    scopes: Mapped[list] = mapped_column(JSON, default=list)      # ingest: dataset keys; read: codes or ["*"]
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_by: Mapped[str | None] = mapped_column(String(60))


class BrainModel(Base):
    """One version of a registered predictive model, with its training window and metrics."""
    __tablename__ = "brain_model"
    __table_args__ = (UniqueConstraint("key", "version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(40), index=True)
    version: Mapped[str] = mapped_column(String(20))
    label_en: Mapped[str] = mapped_column(String(200))
    inputs: Mapped[list] = mapped_column(JSON, default=list)
    outputs: Mapped[list] = mapped_column(JSON, default=list)
    training_window: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="experimental")
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    last_run: Mapped[datetime | None] = mapped_column(DateTime)
    rows_written: Mapped[int] = mapped_column(Integer, default=0)


class BrainAudit(Base):
    """Every brain action that matters: refresh, dataset/mapping change, upload, ingest, key made/revoked,
    partner query, model run, PII timeline view. Append-only."""
    __tablename__ = "brain_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    actor: Mapped[str | None] = mapped_column(String(80))       # username, or "key:<id>"
    via: Mapped[str] = mapped_column(String(8), default="user")  # user | key | job
    action: Mapped[str] = mapped_column(String(30), index=True)
    target: Mapped[str | None] = mapped_column(String(120))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


def audit(db, actor, action, target=None, detail=None, via="user"):
    db.add(BrainAudit(actor=actor, via=via, action=action, target=target, detail=detail or {}))

