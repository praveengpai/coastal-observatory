"""Helpers shared by the Wave 1 modules: role groups, small-cell suppression, raise_signal(), place seeding."""
from datetime import datetime

from sqlalchemy.orm import Session

from . import config
from .core_tables import SEVERITIES, OhFacility, OhSignal, OhSite

# Role groups (roles are defined in app/security.py)
OH_VIEW = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "vet", "jphn", "medcol")
OH_JOINT = ("admin", "coordinator", "scientist", "dso", "vet", "mo")         # joint review / event desk triage
ANIMAL_RECORD = ("admin", "coordinator", "vet", "asha", "surveyor", "jphn", "ward")
ANIMAL_VIEW = ("admin", "coordinator", "vet", "dso", "mo", "scientist", "jphn", "asha", "doctor")
ENV_RECORD = ("admin", "coordinator", "scientist", "lab", "surveyor")
ENV_VIEW = ("admin", "coordinator", "scientist", "lab", "dso", "mo", "vet", "doctor", "jphn", "ward", "medcol")
CITIZEN = ("citizen",)
MANAGERS = ("admin", "coordinator")
SUPPRESS_BELOW = 5                    # counts of 1-4 hidden from roles without names (same rule as portals)

PILLARS = ("human", "animal", "environment")


def suppress(n: int | None, pii: bool) -> int | None:
    """Ward-level counts of 1-4 are hidden (None) for roles that do not see names."""
    if n is None or pii:
        return n
    return None if 0 < n < SUPPRESS_BELOW else n


def raise_signal(db: Session, *, source_module: str, dedup_key: str, pillar: str, kind: str, title_en: str,
                 severity: str = "watch", title_ml: str | None = None, ward_id: int | None = None,
                 site_code: str | None = None, oh_site_code: str | None = None, lat: float | None = None,
                 lon: float | None = None, ref_table: str | None = None, ref_id: str | None = None,
                 detail: dict | None = None) -> OhSignal:
    """Put a signal in the Event Desk inbox. Same (source_module, dedup_key) updates the open signal instead of
    adding another; a closed or discarded one is reopened only if severity rises. Caller commits."""
    assert pillar in PILLARS, pillar
    assert severity in SEVERITIES, severity
    row = db.query(OhSignal).filter_by(source_module=source_module, dedup_key=dedup_key).first()
    now = datetime.utcnow()
    if row is None:
        row = OhSignal(source_module=source_module, dedup_key=dedup_key, pillar=pillar, kind=kind, raised_at=now)
        db.add(row)
    elif row.status in ("closed", "discarded"):
        if SEVERITIES.index(severity) <= SEVERITIES.index(row.severity):
            return row
        row.status = "new"
    row.title_en, row.title_ml, row.severity = title_en, title_ml, severity
    row.ward_id, row.site_code, row.oh_site_code, row.lat, row.lon = ward_id, site_code, oh_site_code, lat, lon
    row.ref_table, row.ref_id, row.detail, row.updated_at = ref_table, ref_id, detail or {}, now
    db.flush()
    return row


def seed_places(db: Session) -> int:
    """Create oh_site and oh_facility rows from partners.json (idempotent; never overwrites a confirmed row)."""
    p, n = config.partners(), 0
    nio = p.get("nio", {})
    ph = bool(nio.get("placeholder"))
    for c in nio.get("coastal_cells", []):
        n += _put_site(db, c["code"], "coastal_cell", c, ph)
    for s in nio.get("coastal_stations", []):
        n += _put_site(db, s["code"], "coastal_station", s, ph, cell=s.get("cell"))
    pilots = p.get("pilot_sites", {})
    for kind in ("canal", "bathing", "landing_centre"):
        for s in pilots.get(kind, []):
            n += _put_site(db, s["code"], kind, s, bool(pilots.get("placeholder")), cell=s.get("cell"))
    vp = p.get("vet_partner") or {}
    if vp.get("code") and db.get(OhFacility, vp["code"]) is None:
        db.add(OhFacility(code=vp["code"], kind="vet_hospital", name=vp.get("name", vp["code"]),
                          name_ml=vp.get("name_ml"), district_code=vp.get("district_code"),
                          placeholder=bool(vp.get("placeholder"))))
        n += 1
    db.flush()
    return n


def _put_site(db, code, kind, s, placeholder, cell=None) -> int:
    row = db.get(OhSite, code)
    if row is not None and not row.placeholder:
        return 0
    if row is None:
        row = OhSite(code=code, kind=kind, name=s.get("name", code))
        db.add(row)
    row.name, row.lat, row.lon, row.placeholder = s.get("name", code), s.get("lat"), s.get("lon"), placeholder
    row.cell_code = cell or (code if kind == "coastal_cell" else row.cell_code)
    return 1
