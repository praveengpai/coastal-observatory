"""Onboarding side tables (Wave 2): camp/project registry, LSGD codes, ASHA roster, custom fields.

Side tables only: existing tables (camp, geo_lsgi, geo_ward, app_user, ward_contact) are never altered.
ASHA phones live only in onb_asha_profile and are returned only to the PII roles.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class OnbEvent(Base):
    """A camp or a project registered through the onboarding page. Camps also get a row in `camp`."""
    __tablename__ = "onb_event"
    event_id: Mapped[str] = mapped_column(String(24), primary_key=True)      # C-07-261213-1 | P-07-261201-1
    kind: Mapped[str] = mapped_column(String(8), default="camp")              # camp | project
    name: Mapped[str] = mapped_column(String(200))
    event_date: Mapped[date | None] = mapped_column(Date)
    venue: Mapped[str | None] = mapped_column(String(200))
    start_time: Mapped[str | None] = mapped_column(String(5))                 # HH:MM
    end_time: Mapped[str | None] = mapped_column(String(5))
    reg_close: Mapped[str | None] = mapped_column(String(5))
    district_code: Mapped[str | None] = mapped_column(String(2))
    lsgi_ids: Mapped[list] = mapped_column(JSON, default=list)
    ward_ids: Mapped[list] = mapped_column(JSON, default=list)
    site_code: Mapped[str | None] = mapped_column(String(8))
    contact_name: Mapped[str | None] = mapped_column(String(120))
    contact_phone: Mapped[str | None] = mapped_column(String(15))
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OnbLsgi(Base):
    """The Kerala LSGD code (G07036, M07001, C07001) of a geo_lsgi row."""
    __tablename__ = "onb_lsgi"
    lsgi_id: Mapped[int] = mapped_column(ForeignKey("geo_lsgi.id"), primary_key=True)
    lsgd_code: Mapped[str] = mapped_column(String(8), unique=True)


class AshaProfile(Base):
    """ASHA account extras. phone is PII (PII roles only). must_change_password: set for roster-made accounts."""
    __tablename__ = "onb_asha_profile"
    username: Mapped[str] = mapped_column(String(60), primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(15))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AshaWard(Base):
    """Which wards an ASHA works in. Several ASHAs per ward (primary | backup); an ASHA may cover several wards."""
    __tablename__ = "asha_ward"
    __table_args__ = (UniqueConstraint("username", "ward_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), index=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    role: Mapped[str] = mapped_column(String(8), default="primary")           # primary | backup


CUSTOM_ENTITIES = ("camp", "ward", "asha", "household")
CUSTOM_TYPES = ("text", "number", "date", "yes_no", "select")


class CustomField(Base):
    __tablename__ = "custom_field"
    __table_args__ = (UniqueConstraint("entity", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(12), index=True)
    key: Mapped[str] = mapped_column(String(40))
    label_en: Mapped[str] = mapped_column(String(120))
    label_ml: Mapped[str | None] = mapped_column(String(240))
    type: Mapped[str] = mapped_column(String(8), default="text")
    options: Mapped[list] = mapped_column(JSON, default=list)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class CustomValue(Base):
    __tablename__ = "custom_value"
    __table_args__ = (UniqueConstraint("entity", "entity_id", "key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(12), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    key: Mapped[str] = mapped_column(String(40))
    value: Mapped[str | None] = mapped_column(Text)


# ------------------------------------------------------------------ geography change management

class GeoWardMeta(Base):
    """Side data for a geo_ward row: which ward set it came from and why/when it was retired."""
    __tablename__ = "geo_ward_meta"
    ward_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    set_id: Mapped[int | None] = mapped_column(Integer)                  # ward set that created it (None = original)
    retired_set_id: Mapped[int | None] = mapped_column(Integer)          # ward set whose delimitation retired it
    retired_at: Mapped[datetime | None] = mapped_column(DateTime)


class GeoWardSet(Base):
    """A version of an LSGI's ward list (e.g. the 2025 delimitation). draft -> applied."""
    __tablename__ = "geo_ward_set"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lsgi_id: Mapped[int] = mapped_column(Integer, index=True)
    label: Mapped[str] = mapped_column(String(40))
    year: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8), default="draft")       # draft | applied | cancelled
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    applied_by: Mapped[str | None] = mapped_column(String(60))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)            # counts from the apply


class GeoWardSetWard(Base):
    """A ward of a draft set. On apply each becomes a geo_ward row."""
    __tablename__ = "geo_ward_set_ward"
    __table_args__ = (UniqueConstraint("set_id", "ward_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    set_id: Mapped[int] = mapped_column(Integer, index=True)
    ward_no: Mapped[str] = mapped_column(String(3))
    name_en: Mapped[str | None] = mapped_column(String(120))
    name_ml: Mapped[str | None] = mapped_column(String(200))
    site_code: Mapped[str | None] = mapped_column(String(8))
    ward_id: Mapped[int | None] = mapped_column(Integer)                 # geo_ward.id once applied


class GeoWardMap(Base):
    """Old ward -> new ward. old_ward_id / new_ward_id are filled when the set is applied (then it is the record of
    where each old ward went)."""
    __tablename__ = "geo_ward_map"
    __table_args__ = (UniqueConstraint("set_id", "old_ward_no", "new_ward_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    set_id: Mapped[int] = mapped_column(Integer, index=True)
    old_ward_no: Mapped[str] = mapped_column(String(3))
    new_ward_no: Mapped[str] = mapped_column(String(3))
    old_ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    new_ward_id: Mapped[int | None] = mapped_column(Integer, index=True)


class GeoChangeLog(Base):
    """Who changed what in the geography, and when. Never edited or deleted."""
    __tablename__ = "geo_change_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    by_user: Mapped[str | None] = mapped_column(String(60))
    lsgi_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    set_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(24), index=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class AshaWardHistory(Base):
    """An ASHA assignment that ended (removed, moved, ward retired, ASHA deactivated), with its end date."""
    __tablename__ = "asha_ward_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), index=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    role: Mapped[str] = mapped_column(String(8))
    end_date: Mapped[date] = mapped_column(Date)
    ended_reason: Mapped[str] = mapped_column(String(24))
    ended_by: Mapped[str | None] = mapped_column(String(60))
