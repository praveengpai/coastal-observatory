"""Per-user field permissions (Wave 2): extra screens a surveyor may use, granted one person at a time."""
from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class W2FieldGrant(Base):
    """One row = one surveyor may use one capability (see app/wave2/grants.py CAPABILITIES)."""
    __tablename__ = "w2_field_grant"
    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    capability: Mapped[str] = mapped_column(String(32), primary_key=True)
    granted_by: Mapped[str] = mapped_column(String(64))
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    note: Mapped[str | None] = mapped_column(Text)
