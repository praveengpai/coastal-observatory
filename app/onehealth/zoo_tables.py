"""Animal-side One Health tables A4-A7 and A10. Follow-up detail for animal events lives here, keyed by
animal_event.id; the shared animal_event / oh_signal tables are in core_tables.py. No names or phones anywhere:
people appear only by sticker code (person_id / hh_id)."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class OhZooBite(Base):
    """A4: one human exposure to an animal bite or scratch (WHO category I / II / III)."""
    __tablename__ = "oh_zoo_bite"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ref: Mapped[str | None] = mapped_column(String(64), unique=True)
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)      # sticker code, optional
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    bite_date: Mapped[date] = mapped_column(Date, index=True)
    species: Mapped[str] = mapped_column(String(16), default="dog")            # dog | cat | other
    animal_status: Mapped[str] = mapped_column(String(8), default="unknown")    # owned | stray | wild | unknown
    animal_vaccinated: Mapped[str] = mapped_column(String(8), default="unknown")  # yes | no | unknown
    who_category: Mapped[str] = mapped_column(String(3), index=True)           # I | II | III
    body_site: Mapped[str | None] = mapped_column(String(30))
    animal_event_id: Mapped[int | None] = mapped_column(Integer, index=True)   # the biting animal (animal_event.id)
    outcome: Mapped[str | None] = mapped_column(String(8))                      # alive | died | killed | lost (10-day observation)
    outcome_date: Mapped[date | None] = mapped_column(Date)
    pep_schedule: Mapped[str | None] = mapped_column(String(3))                 # id (intradermal, 0/3/7/28) | im (0/3/7/14/28)
    pep_start: Mapped[date | None] = mapped_column(Date)
    rig_given: Mapped[bool] = mapped_column(Boolean, default=False)
    rig_date: Mapped[date | None] = mapped_column(Date)
    reported_by: Mapped[str | None] = mapped_column(String(60))
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhZooPepDose(Base):
    """A4: one scheduled post-exposure dose (day 0 / 3 / 7 / 14 / 28 counted from pep_start)."""
    __tablename__ = "oh_zoo_pep_dose"
    __table_args__ = (UniqueConstraint("bite_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bite_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    given: Mapped[bool] = mapped_column(Boolean, default=False)
    given_date: Mapped[date | None] = mapped_column(Date)


class OhZooAiZone(Base):
    """A5: culling / surveillance zones around an epicentre (GoI avian influenza action plan: 1 km infected,
    10 km surveillance). `members` is the computed list of wards and households (hh_id, poultry, distance)."""
    __tablename__ = "oh_zoo_ai_zone"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    infected_km: Mapped[float] = mapped_column(Float, default=1.0)
    surveillance_km: Mapped[float] = mapped_column(Float, default=10.0)
    animal_event_id: Mapped[int | None] = mapped_column(Integer, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    members: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhZooAiContact(Base):
    """A5: a person exposed to infected birds, watched for fever for 10 days. Sticker codes only."""
    __tablename__ = "oh_zoo_ai_contact"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    zone_id: Mapped[int | None] = mapped_column(Integer, index=True)
    exposure_date: Mapped[date] = mapped_column(Date, index=True)
    fever: Mapped[bool] = mapped_column(Boolean, default=False)
    swab_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    watch_until: Mapped[date] = mapped_column(Date)
    reported_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhZooRodentSurvey(Base):
    """A6: rodent index survey in a ward."""
    __tablename__ = "oh_zoo_rodent_survey"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ref: Mapped[str | None] = mapped_column(String(64), unique=True)
    ward_id: Mapped[int] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    survey_date: Mapped[date] = mapped_column(Date, index=True)
    method: Mapped[str] = mapped_column(String(8))                              # trap | sighting | burrow
    traps_set: Mapped[int | None] = mapped_column(Integer)
    rodents_caught: Mapped[int] = mapped_column(Integer, default=0)             # caught, or sightings / burrows counted
    species: Mapped[str | None] = mapped_column(String(40))
    lepto_tested: Mapped[int | None] = mapped_column(Integer)
    lepto_positive: Mapped[int | None] = mapped_column(Integer)
    reported_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhZooFishKill(Base):
    """A7: detail of a fish kill; the report itself is animal_event kind fish_kill (animal_event_id)."""
    __tablename__ = "oh_zoo_fish_kill"
    animal_event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    est_numbers: Mapped[int | None] = mapped_column(Integer)
    fish_species: Mapped[str | None] = mapped_column(String(60))
    water_colour: Mapped[str | None] = mapped_column(String(30))
    odour: Mapped[str | None] = mapped_column(String(30))
    do_mgl: Mapped[float | None] = mapped_column(Float)                         # dissolved oxygen, if measured
    cell_code: Mapped[str | None] = mapped_column(String(16))
    vibrio_level: Mapped[str | None] = mapped_column(String(16))


class OhZooFarm(Base):
    """A7: farm disease report (shrimp or fish farm). farm_code is an oh_facility of kind aquaculture_farm."""
    __tablename__ = "oh_zoo_farm"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ref: Mapped[str | None] = mapped_column(String(64), unique=True)
    farm_code: Mapped[str] = mapped_column(String(16), index=True)
    species: Mapped[str] = mapped_column(String(8))                             # shrimp | fish
    report_date: Mapped[date] = mapped_column(Date, index=True)
    disease_suspected: Mapped[str | None] = mapped_column(String(30))           # WSSV, EHP, AHPND/EMS ...
    mortality_pct: Mapped[float | None] = mapped_column(Float)
    antibiotic_used: Mapped[bool | None] = mapped_column(Boolean)
    antibiotic_name: Mapped[str | None] = mapped_column(String(60))
    animal_event_id: Mapped[int | None] = mapped_column(Integer, index=True)
    reported_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OhZooNadres(Base):
    """A10: ICAR-NIVEDI NADRES v2 monthly forecast, one risk level per district x disease x month."""
    __tablename__ = "oh_zoo_nadres"
    __table_args__ = (UniqueConstraint("district", "month", "disease"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    district: Mapped[str] = mapped_column(String(40), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)                       # first day of the forecast month
    disease: Mapped[str] = mapped_column(String(60), index=True)
    risk_level: Mapped[str] = mapped_column(String(10))                         # very_high | high | moderate | low | no_risk
    source: Mapped[str] = mapped_column(String(10), default="manual")           # manual | csv | fetch
    loaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
