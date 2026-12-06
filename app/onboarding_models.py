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
