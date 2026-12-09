"""X2: the data model extended to animals and the coast. Shared tables every Wave 1 module reads and writes.

No names or phones here. Households appear by sticker code (household.hh_id); owners' names stay in household_pii.
Places that are not households (coastal stations, canal stretches, landing centres, vet hospitals) live in
oh_site / oh_facility so every module points at the same place codes.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

SITE_KINDS = ("coastal_station", "coastal_cell", "canal", "bathing", "landing_centre", "well", "pond",
              "farm", "market", "other")
FACILITY_KINDS = ("vet_hospital", "lab", "phc", "landing_centre", "market", "poultry_farm", "aquaculture_farm",
                  "slaughter", "other")
SPECIES = ("cattle", "buffalo", "goat", "pig", "dog", "cat", "chicken", "duck", "other_poultry", "fish_pond",
           "shrimp", "rodent", "wild_bird", "other")
ANIMAL_EVENT_KINDS = ("sick_animal", "dead_animal", "poultry_dieoff", "duck_dieoff", "dog_bite", "animal_bite_other",
                      "rabid_suspect", "rodent_sighting", "fish_kill", "shrimp_disease", "stranding", "other")
SIGNAL_STATUSES = ("new", "triage", "verified", "discarded", "monitoring", "escalated", "closed")
SEVERITIES = ("normal", "watch", "warning", "alert")          # design brief risk scale


class OhSite(Base):
    """A sampling or observation place that is not a household: coastal station, coastal cell, canal stretch,
    bathing pond or well, landing centre. Seeded from partners.json (placeholders until confirmed)."""
    __tablename__ = "oh_site"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)           # CST-VYP-01, CC-VYP, CAN-01, LND-01
    kind: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)      # project site (Vypin, Arthunkal ...)
    cell_code: Mapped[str | None] = mapped_column(String(16), index=True)     # coastal cell this place drains to
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class OhFacility(Base):
    """A facility: partner vet hospital, lab, PHC, market, farm."""
    __tablename__ = "oh_facility"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)           # VET-01, LAB-NIO, PHC-...
    kind: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_ml: Mapped[str | None] = mapped_column(String(400))
    district_code: Mapped[str | None] = mapped_column(String(2))
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AnimalHolding(Base):
    """A1: animals kept at one household (one row per household x species, latest census wins)."""
    __tablename__ = "animal_holding"
    __table_args__ = (UniqueConstraint("hh_id", "species"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    species: Mapped[str] = mapped_column(String(16), index=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    vaccinated: Mapped[int | None] = mapped_column(Integer)                  # how many vaccinated (rabies for dogs/cats, FMD cattle, RD poultry)
    vaccine: Mapped[str | None] = mapped_column(String(40))
    last_vaccinated: Mapped[date | None] = mapped_column(Date)
    housing: Mapped[str | None] = mapped_column(String(16))                   # free_range | shed | cage | pond | stray_fed
    near_water_source_m: Mapped[int | None] = mapped_column(Integer)          # distance to the drinking water source
    antibiotic_use_30d: Mapped[bool | None] = mapped_column(Boolean)          # X6 antibiotic use, household level
    surveyed_on: Mapped[date | None] = mapped_column(Date, index=True)
    surveyed_by: Mapped[str | None] = mapped_column(String(60))
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class AnimalEvent(Base):
    """A2 and the animal streams (A4 rabies, A5 avian influenza, A6 rodents, A7 fish kills) report into this one
    table; module-specific follow-up lives in each module's own tables keyed by animal_event.id."""
    __tablename__ = "animal_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ref: Mapped[str | None] = mapped_column(String(64), unique=True)          # source instance id (ODK / report), idempotent
    kind: Mapped[str] = mapped_column(String(20), index=True)
    species: Mapped[str | None] = mapped_column(String(16), index=True)
    n_sick: Mapped[int] = mapped_column(Integer, default=0)
    n_dead: Mapped[int] = mapped_column(Integer, default=0)
    n_at_risk: Mapped[int | None] = mapped_column(Integer)
    onset: Mapped[date | None] = mapped_column(Date, index=True)
    reported_on: Mapped[date] = mapped_column(Date, index=True, default=date.today)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)
    facility_code: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    signs: Mapped[str | None] = mapped_column(String(200))                    # space-separated sign codes
    source: Mapped[str] = mapped_column(String(16), default="field")          # field | report_form | vet | citizen | nadres
    reporter: Mapped[str | None] = mapped_column(String(60))
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class OhSignal(Base):
    """The shared signal inbox of the One Health Event Desk (X3). Every module raises signals here through
    common.raise_signal(); the Event Desk triages, verifies, links them into events and routes them."""
    __tablename__ = "oh_signal"
    __table_args__ = (UniqueConstraint("source_module", "dedup_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_module: Mapped[str] = mapped_column(String(8), index=True)         # master plan code: E4, A5, X6 ...
    dedup_key: Mapped[str] = mapped_column(String(120))                       # same key = same signal (updated, not duplicated)
    pillar: Mapped[str] = mapped_column(String(12), index=True)               # human | animal | environment
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title_en: Mapped[str] = mapped_column(String(300))
    title_ml: Mapped[str | None] = mapped_column(String(600))
    severity: Mapped[str] = mapped_column(String(8), default="watch", index=True)
    status: Mapped[str] = mapped_column(String(12), default="new", index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    oh_site_code: Mapped[str | None] = mapped_column(String(16), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ref_table: Mapped[str | None] = mapped_column(String(40))
    ref_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)                  # never names or phones
    event_id: Mapped[int | None] = mapped_column(Integer, index=True)         # set by the Event Desk when linked
    raised_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
