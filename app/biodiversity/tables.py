"""Digital Biodiversity Register tables (all new, prefix bdr_). Nothing here changes an existing table.

The MAIN REGISTER is bdr_species (one row per taxon) and bdr_record (an occurrence, specimen or voucher of a taxon in
an observatory area). The public never writes to them: everything from outside arrives as a bdr_contribution and
reaches the register only when an assigned expert approves it. Every change to the register, its media, areas and
expert assignments is written to bdr_audit (append-only) with who made it and from which contribution.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class BdrArea(Base):
    """An observatory area the register is kept for: a panchayat, a ward, a school campus, a wetland ..."""
    __tablename__ = "bdr_area"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    name_en: Mapped[str] = mapped_column(String(120))
    name_ml: Mapped[str | None] = mapped_column(String(200))          # field language (see DEPLOYMENT_PROFILES.md)
    kind: Mapped[str] = mapped_column(String(16), default="panchayat")
    parent_code: Mapped[str | None] = mapped_column(String(24), index=True)
    lsgi_id: Mapped[int | None] = mapped_column(Integer)               # geo_lsgi.id when the area is a panchayat
    ward_id: Mapped[int | None] = mapped_column(Integer)               # geo_ward.id when the area is a ward
    notes: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str | None] = mapped_column(String(60))


class BdrSpecies(Base):
    __tablename__ = "bdr_species"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scientific_name: Mapped[str] = mapped_column(String(160), index=True)
    authority: Mapped[str | None] = mapped_column(String(120))
    common_name_en: Mapped[str | None] = mapped_column(String(160), index=True)
    common_name_ml: Mapped[str | None] = mapped_column(String(240))
    local_names: Mapped[str | None] = mapped_column(String(300))
    taxon_group: Mapped[str] = mapped_column(String(20), index=True)
    family: Mapped[str | None] = mapped_column(String(80))
    iucn_status: Mapped[str | None] = mapped_column(String(4))         # NE DD LC NT VU EN CR EW EX
    origin: Mapped[str] = mapped_column(String(12), default="unknown")  # native | endemic | introduced | invasive | unknown
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ml: Mapped[str | None] = mapped_column(Text)
    uses_en: Mapped[str | None] = mapped_column(Text)                  # uses and traditional knowledge
    uses_restricted: Mapped[bool] = mapped_column(Boolean, default=True)   # traditional knowledge: experts only
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)    # hide exact locations from the public
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | retired
    merged_into: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(60))


class BdrRecord(Base):
    """An occurrence of a species in an area: a field observation, a photo, a herbarium or museum specimen, or a
    literature record. `accession_no` and `repository` make it a voucher (the herbarium sheet's number)."""
    __tablename__ = "bdr_record"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    species_id: Mapped[int] = mapped_column(Integer, index=True)
    area_code: Mapped[str] = mapped_column(String(24), index=True)
    basis: Mapped[str] = mapped_column(String(16), default="observation")  # observation | specimen | photo | literature | survey
    observed_on: Mapped[date | None] = mapped_column(Date, index=True)
    locality: Mapped[str | None] = mapped_column(String(160))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    habitat: Mapped[str | None] = mapped_column(String(120))
    abundance: Mapped[str] = mapped_column(String(12), default="unknown")
    accession_no: Mapped[str | None] = mapped_column(String(40))
    repository: Mapped[str | None] = mapped_column(String(120))
    collector_credit: Mapped[str | None] = mapped_column(String(160))   # as acknowledged (name, school)
    determined_by: Mapped[str | None] = mapped_column(String(120))
    reference: Mapped[str | None] = mapped_column(String(300))          # literature citation
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="active")
    source_contribution_id: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(60))


class BdrMedia(Base):
    """A photo, scanned page, herbarium sheet, drawing or PDF document. Pending media belong to a contribution and
    are shown only to experts until approved."""
    __tablename__ = "bdr_media"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_type: Mapped[str] = mapped_column(String(14), index=True)    # species | record | contribution
    owner_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="photo")      # photo | scan | herbarium_sheet | drawing | document
    mime: Mapped[str] = mapped_column(String(40))
    path: Mapped[str | None] = mapped_column(String(400))
    thumb_path: Mapped[str | None] = mapped_column(String(400))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    caption: Mapped[str | None] = mapped_column(String(300))
    credit: Mapped[str | None] = mapped_column(String(160))
    licence: Mapped[str] = mapped_column(String(24), default="CC-BY-4.0")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | active | removed
    contribution_id: Mapped[int | None] = mapped_column(Integer, index=True)
    uploaded_by: Mapped[str | None] = mapped_column(String(60))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BdrContribution(Base):
    """Anything proposed from outside the expert team. It stays here, as a contribution, until an expert decides."""
    __tablename__ = "bdr_contribution"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(24), unique=True, index=True)   # private tracking code
    kind: Mapped[str] = mapped_column(String(14), index=True)    # new_species | new_record | edit_species | add_media | identify
    area_code: Mapped[str | None] = mapped_column(String(24), index=True)
    taxon_group: Mapped[str | None] = mapped_column(String(20), index=True)   # contributor's guess, for routing
    species_id: Mapped[int | None] = mapped_column(Integer, index=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")                 # proposed fields (JSON)
    contributor_name: Mapped[str | None] = mapped_column(String(80))
    contributor_kind: Mapped[str] = mapped_column(String(12), default="public")  # public | student | teacher | hobbyist | researcher | staff
    affiliation: Mapped[str | None] = mapped_column(String(120))              # school, club, institution
    contact_email: Mapped[str | None] = mapped_column(String(120))            # optional, experts only, never for students
    acknowledge: Mapped[bool] = mapped_column(Boolean, default=True)          # consent to show the name
    username: Mapped[str | None] = mapped_column(String(60), index=True)     # when signed in
    user_role: Mapped[str | None] = mapped_column(String(20))
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | needs_info | approved | rejected | duplicate
    assigned_to: Mapped[str | None] = mapped_column(String(60), index=True)
    decided_by: Mapped[str | None] = mapped_column(String(60))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decision_note: Mapped[str | None] = mapped_column(String(1000))          # shown to the contributor
    internal_note: Mapped[str | None] = mapped_column(String(1000))          # experts only
    conversation: Mapped[str] = mapped_column(Text, default="[]")             # [{at, from, text}] expert <-> contributor
    result_species_id: Mapped[int | None] = mapped_column(Integer)
    result_record_id: Mapped[int | None] = mapped_column(Integer)


class BdrExpert(Base):
    """An expert assigned to validate contributions, for some taxon groups and some areas ('*' = all)."""
    __tablename__ = "bdr_expert"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    display_title: Mapped[str | None] = mapped_column(String(160))      # shown publicly as "Verified by ..."
    groups: Mapped[str] = mapped_column(String(300), default="*")
    areas: Mapped[str] = mapped_column(String(300), default="*")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    assigned_by: Mapped[str | None] = mapped_column(String(60))
    assigned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BdrAudit(Base):
    """Append-only history: every change to the register with its source. Never updated or deleted."""
    __tablename__ = "bdr_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    entity: Mapped[str] = mapped_column(String(14), index=True)        # species | record | media | contribution | area | expert
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(16))                     # create | update | retire | approve | reject ...
    changes: Mapped[str] = mapped_column(Text, default="{}")            # {field: [old, new]}
    by_user: Mapped[str | None] = mapped_column(String(60))
    by_role: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(14))                     # contribution | expert_edit | admin | system
    contribution_id: Mapped[int | None] = mapped_column(Integer, index=True)
    credit: Mapped[str | None] = mapped_column(String(200))             # contributor as acknowledged
    reason: Mapped[str | None] = mapped_column(String(300))
