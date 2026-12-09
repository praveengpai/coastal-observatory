"""Database tables.

Identifiable data (names, phones, addresses) lives ONLY in person_pii, household_pii and casesheet_pii,
which only the PII roles (security.PII_ROLES) can read. Everything else is keyed by sticker IDs
(person OBS-P-000123, household KL0704501202344 or legacy CVB-014, bottle W260001235 or legacy WS-000123).
"""
from datetime import datetime, date

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint, func, Index, text)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Site(Base):
    __tablename__ = "site"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    label: Mapped[str] = mapped_column(String(200))
    site_type: Mapped[str] = mapped_column(String(20))        # village | colony | flats | ward | test
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Household(Base):
    """hh_id holds the compact code: KL0704501202344 (code_scheme kl) or a legacy sticker like CVB-014."""
    __tablename__ = "household"
    hh_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    site_code: Mapped[str | None] = mapped_column(ForeignKey("site.code"), index=True, nullable=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    code_scheme: Mapped[str | None] = mapped_column(String(8))                 # kl | legacy
    issued_ward_id: Mapped[int | None] = mapped_column(Integer, index=True)     # geo_ward.id at time of issue
    current_ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    status: Mapped[str | None] = mapped_column(String(10), default="issued")    # issued|active|migrated|merged|inactive
    sticker_status: Mapped[str | None] = mapped_column(String(12))   # none|printed|pending|on_wall|inside_door|refused
    location_source: Mapped[str | None] = mapped_column(String(6), default="none")   # phone | nio | none
    loc_accuracy_m: Mapped[float | None] = mapped_column(Float)
    located_at: Mapped[datetime | None] = mapped_column(DateTime)
    located_by: Mapped[str | None] = mapped_column(String(60))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime)
    premises_id: Mapped[str | None] = mapped_column(String(40), index=True)    # shared building / flat complex
    flat_no: Mapped[str | None] = mapped_column(String(20))


class Person(Base):
    __tablename__ = "person"
    person_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)          # current household (shortcut)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True, nullable=True)   # null for KL-only people
    sex: Mapped[str | None] = mapped_column(String(2))
    age: Mapped[int | None] = mapped_column(Integer)
    resident: Mapped[bool] = mapped_column(Boolean, default=True)
    consent_research: Mapped[bool] = mapped_column(Boolean, default=False)
    registered_on: Mapped[date | None] = mapped_column(Date)


class PersonPII(Base):
    __tablename__ = "person_pii"
    person_id: Mapped[str] = mapped_column(ForeignKey("person.person_id"), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(15))
    contact_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    home_address: Mapped[str | None] = mapped_column(Text)


class Registration(Base):
    __tablename__ = "registration"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    person_id: Mapped[str] = mapped_column(String(16), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    camp_id: Mapped[str | None] = mapped_column(String(24), index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(2))
    occupation: Mapped[str | None] = mapped_column(String(20))
    symptoms: Mapped[str | None] = mapped_column(String(200))      # space-separated
    conditions: Mapped[str | None] = mapped_column(String(200))
    tobacco: Mapped[str | None] = mapped_column(String(10))
    wade: Mapped[bool | None] = mapped_column(Boolean)
    data: Mapped[dict] = mapped_column(JSON, default=dict)      # full submission minus PII


class HouseholdSurvey(Base):
    __tablename__ = "household_survey"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    collected_on: Mapped[date | None] = mapped_column(Date)
    hh_size: Mapped[int | None] = mapped_column(Integer)
    hh_n60: Mapped[int | None] = mapped_column(Integer)
    hh_n5: Mapped[int | None] = mapped_column(Integer)
    water_drink: Mapped[str | None] = mapped_column(String(20))
    treat: Mapped[str | None] = mapped_column(String(100))
    storage: Mapped[str | None] = mapped_column(String(20))
    salty: Mapped[str | None] = mapped_column(String(12))
    toilet: Mapped[str | None] = mapped_column(String(12))
    septic_dist: Mapped[str | None] = mapped_column(String(8))
    flood: Mapped[bool | None] = mapped_column(Boolean)
    flood_times: Mapped[int | None] = mapped_column(Integer)
    animals: Mapped[str | None] = mapped_column(String(100))
    rats: Mapped[str | None] = mapped_column(String(12))
    tds: Mapped[int | None] = mapped_column(Integer)


class StationRecord(Base):
    __tablename__ = "station_record"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    person_id: Mapped[str] = mapped_column(String(16), index=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    camp_id: Mapped[str | None] = mapped_column(String(24))
    station: Mapped[str] = mapped_column(String(10), index=True)  # meas | eye | dental | geri | doctor
    collected_on: Mapped[date | None] = mapped_column(Date)
    age: Mapped[int | None] = mapped_column(Integer)
    # measurements
    sbp: Mapped[float | None] = mapped_column(Float)
    dbp: Mapped[float | None] = mapped_column(Float)
    glucose: Mapped[float | None] = mapped_column(Float)
    bmi: Mapped[float | None] = mapped_column(Float)
    u_protein: Mapped[str | None] = mapped_column(String(6))
    u_sg: Mapped[float | None] = mapped_column(Float)
    hb: Mapped[float | None] = mapped_column(Float)
    # eye
    va_r: Mapped[str | None] = mapped_column(String(8))
    va_l: Mapped[str | None] = mapped_column(String(8))
    cataract: Mapped[str | None] = mapped_column(String(6))
    dr_worst: Mapped[str | None] = mapped_column(String(12))
    # dental
    caries_n: Mapped[int | None] = mapped_column(Integer)
    lesion: Mapped[str | None] = mapped_column(String(10))
    # geriatric
    alone: Mapped[bool | None] = mapped_column(Boolean)
    evac: Mapped[bool | None] = mapped_column(Boolean)
    heat_sx: Mapped[bool | None] = mapped_column(Boolean)
    falls: Mapped[int | None] = mapped_column(Integer)
    cfs: Mapped[int | None] = mapped_column(Integer)
    minicog: Mapped[int | None] = mapped_column(Integer)
    phq2: Mapped[int | None] = mapped_column(Integer)
    # any station
    referral: Mapped[str | None] = mapped_column(String(20))
    followup: Mapped[bool | None] = mapped_column(Boolean)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class WaterSample(Base):
    __tablename__ = "water_sample"
    sample_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    instance_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True, nullable=True)  # null for KL households
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    point_type: Mapped[str | None] = mapped_column(String(12))
    source: Mapped[str | None] = mapped_column(String(16))
    taken_at: Mapped[str | None] = mapped_column(String(8))
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    tds: Mapped[int | None] = mapped_column(Integer)
    water_temp: Mapped[float | None] = mapped_column(Float)
    rain_48h: Mapped[bool | None] = mapped_column(Boolean)
    flooded_7d: Mapped[bool | None] = mapped_column(Boolean)
    to_lab: Mapped[bool | None] = mapped_column(Boolean)
    bottle_code: Mapped[str | None] = mapped_column(String(12), unique=True)   # W codes: equals sample_id
    nio_record_id: Mapped[str | None] = mapped_column(String(64), index=True)
    nio_lat: Mapped[float | None] = mapped_column(Float)
    nio_lon: Mapped[float | None] = mapped_column(Float)
    source_id: Mapped[str | None] = mapped_column(String(12), index=True)


class LabResult(Base):
    __tablename__ = "lab_result"
    __table_args__ = (UniqueConstraint("sample_id", "method"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_id: Mapped[str] = mapped_column(String(12), index=True)
    method: Mapped[str] = mapped_column(String(10))            # aquadip | nio_lab
    positive: Mapped[bool | None] = mapped_column(Boolean)
    ecoli_cfu: Mapped[float | None] = mapped_column(Float)     # per 100 mL
    coliform_cfu: Mapped[float | None] = mapped_column(Float)
    vibrio: Mapped[str | None] = mapped_column(String(20))      # detected | not_detected | species name
    amr_note: Mapped[str | None] = mapped_column(String(200))
    tested_on: Mapped[date | None] = mapped_column(Date)


class HomeVisit(Base):
    __tablename__ = "home_visit"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    visit_on: Mapped[date | None] = mapped_column(Date, index=True)
    role: Mapped[str | None] = mapped_column(String(12))
    reason: Mapped[str | None] = mapped_column(String(100))
    n_diarrhoea: Mapped[int] = mapped_column(Integer, default=0)
    n_diarrhoea_u5: Mapped[int] = mapped_column(Integer, default=0)
    n_fever: Mapped[int] = mapped_column(Integer, default=0)
    n_jaundice: Mapped[int] = mapped_column(Integer, default=0)
    n_skin: Mapped[int] = mapped_column(Integer, default=0)
    n_eye: Mapped[int] = mapped_column(Integer, default=0)
    n_wound: Mapped[int] = mapped_column(Integer, default=0)
    n_heat: Mapped[int] = mapped_column(Integer, default=0)
    n_hosp: Mapped[int] = mapped_column(Integer, default=0)
    ref_person: Mapped[str | None] = mapped_column(String(16), index=True)
    ref_status: Mapped[str | None] = mapped_column(String(10))
    eld_evac: Mapped[bool | None] = mapped_column(Boolean)
    advice: Mapped[str | None] = mapped_column(String(100))


class Weather(Base):
    __tablename__ = "weather"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    rain_mm: Mapped[float | None] = mapped_column(Float)
    temp_max: Mapped[float | None] = mapped_column(Float)
    rh_mean: Mapped[float | None] = mapped_column(Float)
    tide_max_m: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Decision(Base):
    __tablename__ = "decision"
    __table_args__ = (UniqueConstraint("rule_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_key: Mapped[str] = mapped_column(String(80))
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    title: Mapped[str] = mapped_column(String(300))
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="open")   # open | approved | declined
    decided_by: Mapped[str | None] = mapped_column(String(60))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class Advisory(Base):
    __tablename__ = "advisory"
    __table_args__ = (UniqueConstraint("rule_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_key: Mapped[str] = mapped_column(String(80))
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(20))
    text_en: Mapped[str] = mapped_column(Text)
    text_ml: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")   # draft | approved | sent | rejected
    reviewed_by: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class User(Base):
    __tablename__ = "app_user"
    username: Mapped[str] = mapped_column(String(60), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(12))     # admin coordinator scientist doctor asha ward jphn mo dso lab medcol surveyor
    sites: Mapped[str] = mapped_column(String(200), default="*")   # space-separated site codes or *
    password_hash: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    username: Mapped[str | None] = mapped_column(String(60))
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(300))
    status: Mapped[int] = mapped_column(Integer)
    ip: Mapped[str | None] = mapped_column(String(45))


class SyncState(Base):
    __tablename__ = "sync_state"
    form_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    last_submission: Mapped[str | None] = mapped_column(String(40))
    last_run: Mapped[datetime | None] = mapped_column(DateTime)
    count: Mapped[int] = mapped_column(Integer, default=0)


class ReportForm(Base):
    """A household report form (form ID starting obs_report_) and which dashboard roles may see its reports."""
    __tablename__ = "report_form"
    form_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    visible_roles: Mapped[str] = mapped_column(String(120), default="admin coordinator doctor asha")
    phone_groups: Mapped[str] = mapped_column(String(400), default="")     # display only: who can fill it
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Report(Base):
    """One household report. Names live in person_pii; this row holds no direct identifiers."""
    __tablename__ = "report"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    form_id: Mapped[str] = mapped_column(String(60), index=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)
    named: Mapped[bool] = mapped_column(Boolean, default=False)
    reporter_role: Mapped[str | None] = mapped_column(String(12))
    reported_on: Mapped[date | None] = mapped_column(Date, index=True)
    onset: Mapped[date | None] = mapped_column(Date)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(2))
    condition: Mapped[str | None] = mapped_column(String(20), index=True)
    water_class: Mapped[str | None] = mapped_column(String(16), index=True)  # water_borne | water_washed | water_contact | vector
    danger: Mapped[bool | None] = mapped_column(Boolean)
    days_ill: Mapped[int | None] = mapped_column(Integer)
    activity: Mapped[str | None] = mapped_column(String(12))
    work_days: Mapped[int] = mapped_column(Integer, default=0)
    school_days: Mapped[int] = mapped_column(Integer, default=0)
    carer_days: Mapped[int] = mapped_column(Integer, default=0)
    care: Mapped[str | None] = mapped_column(String(10))
    cost_rs: Mapped[int | None] = mapped_column(Integer)
    events: Mapped[str | None] = mapped_column(String(200))       # One Health events, space-separated
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class IdspCase(Base):
    """One illness episode in the IDSP module: one person, one syndrome, one onset (within 14 days).

    Every report about the same episode, from IDSP staff or from the community, joins the same row,
    so a case is counted once however many people report it. Only VERIFIED cases count as IDSP data.
    No names here: they stay in person_pii.
    """
    __tablename__ = "idsp_case"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(2))
    syndrome: Mapped[str] = mapped_column(String(20), index=True)      # IHIP Form S syndrome code
    suspect: Mapped[str | None] = mapped_column(String(20))            # e.g. cholera, typhoid, lepto, dengue
    status: Mapped[str] = mapped_column(String(12), default="unverified", index=True)
    # unverified | verified | not_case | duplicate | unreachable
    first_source: Mapped[str] = mapped_column(String(10))              # community | camp | idsp
    sources: Mapped[str] = mapped_column(String(60), default="")       # every source that reported it
    reporter_roles: Mapped[str] = mapped_column(String(120), default="")
    onset: Mapped[date | None] = mapped_column(Date)
    first_reported: Mapped[date | None] = mapped_column(Date, index=True)
    idsp_reported: Mapped[date | None] = mapped_column(Date)           # first IDSP Form S entry for it
    verified_on: Mapped[date | None] = mapped_column(Date, index=True)
    verified_by: Mapped[str | None] = mapped_column(String(90))
    verify_note: Mapped[str | None] = mapped_column(String(300))
    duplicate_of: Mapped[int | None] = mapped_column(Integer)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)       # danger signs, admitted, death, under-5 dysentery
    admitted: Mapped[bool] = mapped_column(Boolean, default=False)
    died: Mapped[bool] = mapped_column(Boolean, default=False)
    water_source: Mapped[str | None] = mapped_column(String(20))
    work_days: Mapped[int] = mapped_column(Integer, default=0)
    carer_days: Mapped[int] = mapped_column(Integer, default=0)
    school_days: Mapped[int] = mapped_column(Integer, default=0)
    p_diagnosis: Mapped[str | None] = mapped_column(String(20))        # IHIP Form P disease code
    p_by: Mapped[str | None] = mapped_column(String(60))
    p_on: Mapped[date | None] = mapped_column(Date)
    p_from_lab: Mapped[bool] = mapped_column(Boolean, default=False)   # set only by a positive lab result
    lab_test: Mapped[str | None] = mapped_column(String(20))
    lab_result: Mapped[str | None] = mapped_column(String(10))         # positive | negative | pending
    lab_sample_id: Mapped[str | None] = mapped_column(String(40))
    lab_sample_on: Mapped[date | None] = mapped_column(Date)
    lab_on: Mapped[date | None] = mapped_column(Date)
    lab_by: Mapped[str | None] = mapped_column(String(60))


class IdspOrigin(Base):
    """Which source record (form submission) fed which case. Makes signal capture idempotent."""
    __tablename__ = "idsp_origin"
    key: Mapped[str] = mapped_column(String(90), primary_key=True)     # "<kind>:<instance id>"
    case_id: Mapped[int | None] = mapped_column(Integer, index=True)   # None: looked at, not an IDSP syndrome
    kind: Mapped[str] = mapped_column(String(10))                      # community | camp | idsp
    reported_on: Mapped[date | None] = mapped_column(Date, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    role: Mapped[str | None] = mapped_column(String(12))


class IdspNil(Base):
    """A nil report: an IDSP worker saying 'no cases of any listed syndrome in my area this week'."""
    __tablename__ = "idsp_nil"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    week_start: Mapped[date] = mapped_column(Date, index=True)
    reported_on: Mapped[date | None] = mapped_column(Date)
    role: Mapped[str | None] = mapped_column(String(12))


class IdspAlert(Base):
    """An early-warning alert with a named owner and a closure, so response times can be measured."""
    __tablename__ = "idsp_alert"
    __table_args__ = (UniqueConstraint("rule_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_key: Mapped[str] = mapped_column(String(120))
    site_code: Mapped[str] = mapped_column(String(8), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(10))                  # immediate | high | watch
    title: Mapped[str] = mapped_column(String(300))
    reason: Mapped[str] = mapped_column(Text)
    send_to: Mapped[str] = mapped_column(String(80))
    response: Mapped[str] = mapped_column(String(200))
    case_ids: Mapped[str] = mapped_column(Text, default="")
    links: Mapped[dict] = mapped_column(JSON, default=dict)            # water sources linked to the cases
    status: Mapped[str] = mapped_column(String(12), default="open")    # open | acknowledged | closed
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)     # UTC, like ack_at
    ack_by: Mapped[str | None] = mapped_column(String(60))
    ack_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_by: Mapped[str | None] = mapped_column(String(60))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    action_taken: Mapped[str | None] = mapped_column(String(500))
    public: Mapped[bool | None] = mapped_column(Boolean)      # DSO/MO marked it for the public QR page


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str | None] = mapped_column(String(200))


class SourceStatus(Base):
    """When each outside data source last answered, for the Admin tab's Data sources panel."""
    __tablename__ = "source_status"
    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    last_attempt: Mapped[datetime | None] = mapped_column(DateTime)
    last_ok: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(String(300))


# ================================================================== household QR module (docs/HOUSEHOLD_QR_BRIEF.md)

# ---- 5.1 geography

DISTRICTS = [  # south to north; the number is part of every KL household code
    ("01", "Thiruvananthapuram", "തിരുവനന്തപുരം"), ("02", "Kollam", "കൊല്ലം"),
    ("03", "Pathanamthitta", "പത്തനംതിട്ട"), ("04", "Alappuzha", "ആലപ്പുഴ"), ("05", "Kottayam", "കോട്ടയം"),
    ("06", "Idukki", "ഇടുക്കി"), ("07", "Ernakulam", "എറണാകുളം"), ("08", "Thrissur", "തൃശ്ശൂർ"),
    ("09", "Palakkad", "പാലക്കാട്"), ("10", "Malappuram", "മലപ്പുറം"), ("11", "Kozhikode", "കോഴിക്കോട്"),
    ("12", "Wayanad", "വയനാട്"), ("13", "Kannur", "കണ്ണൂർ"), ("14", "Kasaragod", "കാസർഗോഡ്"),
]


class GeoDistrict(Base):
    __tablename__ = "geo_district"
    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name_en: Mapped[str] = mapped_column(String(60))
    name_ml: Mapped[str | None] = mapped_column(String(120))


class GeoLsgi(Base):
    __tablename__ = "geo_lsgi"
    __table_args__ = (UniqueConstraint("district_code", "lsgi_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    district_code: Mapped[str] = mapped_column(ForeignKey("geo_district.code"), index=True)
    lsgi_no: Mapped[str] = mapped_column(String(3))
    lsgi_type: Mapped[str] = mapped_column(String(12))        # gp | municipality | corporation
    name_en: Mapped[str] = mapped_column(String(120))
    name_ml: Mapped[str | None] = mapped_column(String(200))
    lgd_code: Mapped[str | None] = mapped_column(String(20))


class GeoWard(Base):
    """A ward number is unique among the ACTIVE wards of an LSGI (partial unique index). Retired wards (kept for
    history after a delimitation) keep their number, so a new ward set may reuse numbers 1..N."""
    __tablename__ = "geo_ward"
    __table_args__ = (Index("uq_geo_ward_active_no", "lsgi_id", "ward_no", unique=True,
                            sqlite_where=text("active = 1"), postgresql_where=text("active IS TRUE")),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lsgi_id: Mapped[int] = mapped_column(ForeignKey("geo_lsgi.id"), index=True)
    ward_no: Mapped[str] = mapped_column(String(3))
    name_en: Mapped[str] = mapped_column(String(120))
    name_ml: Mapped[str | None] = mapped_column(String(200))
    delimitation_year: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)   # project site this ward belongs to


# ---- 5.2 household extras

class HouseholdPII(Base):
    __tablename__ = "household_pii"
    hh_id: Mapped[str] = mapped_column(ForeignKey("household.hh_id"), primary_key=True)
    head_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(15))
    house_name: Mapped[str | None] = mapped_column(String(200))
    landmark: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(Text)


class HouseholdBatch(Base):
    __tablename__ = "household_batch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    district_code: Mapped[str] = mapped_column(String(2), index=True)
    lsgi_no: Mapped[str] = mapped_column(String(3))
    ward_no: Mapped[str] = mapped_column(String(3))
    start_house: Mapped[int] = mapped_column(Integer)
    end_house: Mapped[int] = mapped_column(Integer)
    printed_on: Mapped[date | None] = mapped_column(Date)
    printed_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(200))


# ---- 5.3 water sources and samples

SOURCE_KINDS = ("piped", "open_well", "borewell", "public_well", "public_tap", "tanker", "sump", "pond",
                "backwater", "packaged", "rainwater", "other")       # labels: app/survey_spec.SOURCE_KINDS


class WaterSource(Base):
    __tablename__ = "water_source"
    source_id: Mapped[str] = mapped_column(String(12), primary_key=True)      # SRC-000123
    kind: Mapped[str] = mapped_column(String(12))
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    label: Mapped[str | None] = mapped_column(String(120))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)


class HouseholdSource(Base):
    __tablename__ = "household_source"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    source_id: Mapped[str] = mapped_column(String(12), index=True)
    use: Mapped[str] = mapped_column(String(10), default="drinking")         # drinking | other


class SampleLink(Base):
    __tablename__ = "sample_link"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_id: Mapped[str] = mapped_column(String(12), index=True)
    hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    source_id: Mapped[str | None] = mapped_column(String(12))
    scope: Mapped[str] = mapped_column(String(10), default="this_house")      # this_house | shared
    method: Mapped[str] = mapped_column(String(10))           # scan|photo|manual|nio_match|form|csv
    linked_by: Mapped[str | None] = mapped_column(String(60))
    linked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    photo_path: Mapped[str | None] = mapped_column(String(300))
    verified: Mapped[bool] = mapped_column(Boolean, default=True)    # False: bottle not in an issued batch


class BottleBatch(Base):
    __tablename__ = "bottle_batch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    year2: Mapped[str] = mapped_column(String(2), index=True)
    start_serial: Mapped[int] = mapped_column(Integer)
    end_serial: Mapped[int] = mapped_column(Integer)
    printed_on: Mapped[date | None] = mapped_column(Date)
    printed_by: Mapped[str | None] = mapped_column(String(60))
    note: Mapped[str | None] = mapped_column(String(200))


# ---- 5.4 people

class PersonHousehold(Base):
    __tablename__ = "person_household"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    person_id: Mapped[str] = mapped_column(String(16), index=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    from_date: Mapped[date | None] = mapped_column(Date)
    to_date: Mapped[date | None] = mapped_column(Date)
    relation: Mapped[str | None] = mapped_column(String(20))
    verified_by: Mapped[str | None] = mapped_column(String(60))


# ---- 5.5 MAGICS add-on questions

class AddonResponse(Base):
    __tablename__ = "addon_response"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    mode: Mapped[str] = mapped_column(String(6))                  # phone | paper | csv
    collector: Mapped[str | None] = mapped_column(String(60))
    consent: Mapped[bool | None] = mapped_column(Boolean)
    members_total: Mapped[int | None] = mapped_column(Integer)
    n_under5: Mapped[int | None] = mapped_column(Integer)
    n_over60: Mapped[int | None] = mapped_column(Integer)
    households_sharing: Mapped[int | None] = mapped_column(Integer)
    ill_2wk: Mapped[bool | None] = mapped_column(Boolean)
    ill_count: Mapped[int | None] = mapped_column(Integer)
    ill_symptoms: Mapped[str | None] = mapped_column(String(100))     # diarrhoea vomiting fever jaundice
    workdays_lost: Mapped[int | None] = mapped_column(Integer)
    schooldays_lost: Mapped[int | None] = mapped_column(Integer)
    sampled_source_kind: Mapped[str | None] = mapped_column(String(12))
    nio_record_ref: Mapped[str | None] = mapped_column(String(64))
    instance_id: Mapped[str | None] = mapped_column(String(64), unique=True)   # ODK submission (idempotent sync)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class WashSurvey(Base):
    """One household WASH survey visit entered with the combined form `obs_household_survey` (form_scope full).
    `data` holds CSIR-NIO's survey answers keyed by the stable field names of app/nio_schema.py. No names or
    phones are kept here (those live in household_pii); the NIO-format export joins on sample_ids only."""
    __tablename__ = "wash_survey"
    instance_id: Mapped[str] = mapped_column(String(64), primary_key=True)     # ODK submission (idempotent sync)
    hh_id: Mapped[str] = mapped_column(String(16), index=True)
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    collector: Mapped[str | None] = mapped_column(String(60))
    entry_mode: Mapped[str] = mapped_column(String(8))                          # on_site | office
    form_scope: Mapped[str] = mapped_column(String(10))                         # full | addon_only
    lat: Mapped[float | None] = mapped_column(Float)                            # on_site only
    lon: Mapped[float | None] = mapped_column(Float)
    sample_ids: Mapped[str | None] = mapped_column(Text)                        # compact bottle codes, space-separated
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)   # ODK submission time


# ---- 5.6 NIO app export

class NioRecord(Base):
    __tablename__ = "nio_record"
    nio_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    bottle_code: Mapped[str | None] = mapped_column(String(12), index=True)
    phone_hash: Mapped[str | None] = mapped_column(String(64))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)                 # without phone or name columns
    match_status: Mapped[str] = mapped_column(String(10), default="unmatched", index=True)  # matched|proposed|unmatched
    matched_hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    matched_sample_id: Mapped[str | None] = mapped_column(String(12))
    match_score: Mapped[float | None] = mapped_column(Float)
    match_reason: Mapped[str | None] = mapped_column(String(120))


# ---- 5.7 data issues (work queues)

ISSUE_KINDS = ("location_pending", "location_conflict", "unknown_bottle", "bottle_reused", "nio_unmatched",
               "nio_proposed", "unlinked_casesheet", "bad_code", "gps_poor", "test_requested", "ward_review")


class DataIssue(Base):
    __tablename__ = "data_issue"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    ref: Mapped[str] = mapped_column(String(64), index=True)       # household code, bottle code, nio_id, camp/op
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)   # open | resolved | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_by: Mapped[str | None] = mapped_column(String(60))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


# ---- 5.8 public content

class HealthTip(Base):
    __tablename__ = "health_tip"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    months: Mapped[str] = mapped_column(String(40), default="1 2 3 4 5 6 7 8 9 10 11 12")
    trigger: Mapped[str | None] = mapped_column(String(20))        # flood | dengue | heat ...
    title_en: Mapped[str] = mapped_column(String(200))
    title_ml: Mapped[str | None] = mapped_column(String(400))
    body_en: Mapped[str] = mapped_column(Text)
    body_ml: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class WardEvent(Base):
    __tablename__ = "ward_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    site_code: Mapped[str | None] = mapped_column(String(8), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    title_en: Mapped[str] = mapped_column(String(200))
    title_ml: Mapped[str | None] = mapped_column(String(400))
    venue: Mapped[str | None] = mapped_column(String(200))


class WardContact(Base):
    __tablename__ = "ward_contact"
    ward_id: Mapped[int] = mapped_column(ForeignKey("geo_ward.id"), primary_key=True)
    phc_name: Mapped[str | None] = mapped_column(String(200))
    phc_phone: Mapped[str | None] = mapped_column(String(15))
    asha_name: Mapped[str | None] = mapped_column(String(200))
    asha_phone: Mapped[str | None] = mapped_column(String(15))
    asha_public_ok: Mapped[bool] = mapped_column(Boolean, default=False)


class ScanCount(Base):
    """Anonymous QR scans per ward per day. Nothing else is logged about a scan."""
    __tablename__ = "scan_count"
    __table_args__ = (UniqueConstraint("ward_id", "day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ward_id: Mapped[int | None] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date)
    n: Mapped[int] = mapped_column(Integer, default=0)


# ---- 5.9 camp case sheets (model only for now)

class Camp(Base):
    __tablename__ = "camp"
    camp_id: Mapped[str] = mapped_column(String(24), primary_key=True)       # C-07-261213-1
    name: Mapped[str | None] = mapped_column(String(200))
    camp_date: Mapped[date | None] = mapped_column(Date)
    site_code: Mapped[str | None] = mapped_column(String(8))
    ward_id: Mapped[int | None] = mapped_column(Integer)


class CampCasesheet(Base):
    __tablename__ = "camp_casesheet"
    __table_args__ = (UniqueConstraint("camp_id", "op_no"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[str] = mapped_column(String(24), index=True)
    op_no: Mapped[int] = mapped_column(Integer)                  # 1-999
    person_id: Mapped[str | None] = mapped_column(String(16), index=True)
    age: Mapped[int | None] = mapped_column(Integer)
    sex: Mapped[str | None] = mapped_column(String(2))
    registered_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.utcnow)
    linked_hh_id: Mapped[str | None] = mapped_column(String(16), index=True)
    link_status: Mapped[str] = mapped_column(String(10), default="unlinked")    # unlinked | person | household


class CasesheetPII(Base):
    __tablename__ = "casesheet_pii"
    casesheet_id: Mapped[int] = mapped_column(ForeignKey("camp_casesheet.id"), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(15))


# ---- start-up helpers (called from main.lifespan)

_NEW_COLUMNS = {
    "household": ["code_scheme", "issued_ward_id", "current_ward_id", "status", "sticker_status", "location_source",
                  "loc_accuracy_m", "located_at", "located_by", "activated_at", "premises_id", "flat_no"],
    "water_sample": ["bottle_code", "nio_record_id", "nio_lat", "nio_lon", "source_id"],
    "idsp_alert": ["public"],
    "geo_ward": ["site_code"],
    "hh_query": ["detail", "danger"],          # app/ext_queries.py (structured household reports)
}
_NOW_NULLABLE = [("household", "site_code"), ("water_sample", "site_code"), ("person", "site_code")]


def upgrade_schema(engine):
    """Add the household-QR columns to tables that already exist (create_all never alters a table).
    Idempotent; safe on SQLite and PostgreSQL. New databases get everything from create_all."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, cols in _NEW_COLUMNS.items():
            if table not in tables:
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name in cols:
                if name in have:
                    continue
                col = Base.metadata.tables[table].c[name]
                ddl = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE {table} ADD COLUMN "{name}" {ddl}'))
                if table == "water_sample" and name == "bottle_code":
                    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_water_sample_bottle_code "
                                      "ON water_sample (bottle_code)"))
        if engine.dialect.name == "postgresql":
            for table, name in _NOW_NULLABLE:
                if table in tables:
                    conn.execute(text(f'ALTER TABLE {table} ALTER COLUMN "{name}" DROP NOT NULL'))


def top_units() -> list[tuple[str, str, str]]:
    """Top geography tier for this deployment (profile geography.top_units_seed): "kerala_districts" (the built-in
    list above), a CSV file in the profile folder (columns code,name_en,name_ml; code 2 digits), or nothing."""
    from . import profile
    seed = profile.get("geography.top_units_seed")
    if seed == "kerala_districts":
        return list(DISTRICTS)
    if not seed:
        return []
    import csv
    with open(profile.profile_dir() / seed, encoding="utf-8") as f:
        return [(r["code"].strip().zfill(2), r["name_en"].strip(), (r.get("name_ml") or "").strip())
                for r in csv.DictReader(f)]


def seed_districts(db):
    """The deployment's top-tier units (Kerala: the 14 districts, south to north). Idempotent."""
    changed = False
    for code, en, ml in top_units():
        if not db.get(GeoDistrict, code):
            db.add(GeoDistrict(code=code, name_en=en, name_ml=ml))
            changed = True
    if changed:
        db.commit()
