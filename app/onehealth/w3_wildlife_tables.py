"""A9 wildlife tables (oh_w3_ prefix): mortality/sick reports, strandings, bird counts, bat roost visits, habitat sites.
No names or phones: the reporter is a username (own-record filter for citizens) and a role."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class _Common:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reporter: Mapped[str | None] = mapped_column(String(60), index=True)       # username
    reporter_role: Mapped[str | None] = mapped_column(String(20))


class OhW3WildReport(_Common, Base):
    __tablename__ = "oh_w3_wild_report"
    event_date: Mapped[date] = mapped_column(Date, index=True)
    species_group: Mapped[str] = mapped_column(String(24), index=True)
    species_name: Mapped[str | None] = mapped_column(String(80))
    scientific_name: Mapped[str | None] = mapped_column(String(80))
    count_dead: Mapped[int] = mapped_column(Integer, default=0)
    count_sick: Mapped[int] = mapped_column(Integer, default=0)
    bat_contact: Mapped[bool] = mapped_column(Boolean, default=False)          # a person touched or was bitten
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_name: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(String(200))


class OhW3Stranding(_Common, Base):
    __tablename__ = "oh_w3_stranding"
    event_date: Mapped[date] = mapped_column(Date, index=True)
    taxon_group: Mapped[str] = mapped_column(String(12), index=True)           # cetacean | dugong | turtle
    species_name: Mapped[str | None] = mapped_column(String(80))
    scientific_name: Mapped[str | None] = mapped_column(String(80))
    condition_code: Mapped[int] = mapped_column(Integer)                       # 1 alive ... 5 mummified / skeletal
    individuals: Mapped[int] = mapped_column(Integer, default=1)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_name: Mapped[str | None] = mapped_column(String(80))
    samples_taken: Mapped[bool] = mapped_column(Boolean, default=False)
    sample_types: Mapped[str | None] = mapped_column(String(80))
    partner_code: Mapped[str | None] = mapped_column(String(16))               # placeholder agency code
    notes: Mapped[str | None] = mapped_column(String(200))


class OhW3BirdCount(_Common, Base):
    __tablename__ = "oh_w3_bird_count"
    count_date: Mapped[date] = mapped_column(Date, index=True)
    site_code: Mapped[str] = mapped_column(String(16), index=True)
    species_name: Mapped[str] = mapped_column(String(80))
    scientific_name: Mapped[str | None] = mapped_column(String(80))
    count: Mapped[int] = mapped_column(Integer)


class OhW3RoostObs(_Common, Base):
    __tablename__ = "oh_w3_roost_obs"
    visit_date: Mapped[date] = mapped_column(Date, index=True)
    roost_code: Mapped[str] = mapped_column(String(16), index=True)
    species_name: Mapped[str | None] = mapped_column(String(80))
    approx_count: Mapped[int | None] = mapped_column(Integer)
    dead_count: Mapped[int] = mapped_column(Integer, default=0)
    disturbance: Mapped[str] = mapped_column(String(12), default="none")      # none | low | high
    human_contacts: Mapped[int] = mapped_column(Integer, default=0)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    notes: Mapped[str | None] = mapped_column(String(200))


class OhW3Habitat(_Common, Base):
    __tablename__ = "oh_w3_habitat"
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))                              # mangrove | wetland | mudflat | other
    area_ha: Mapped[float | None] = mapped_column(Float)
    condition: Mapped[str] = mapped_column(String(10), default="fair")        # good | fair | poor | degraded
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer)
    assessed_on: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(String(200))
