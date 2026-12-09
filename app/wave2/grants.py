"""Per-surveyor permissions for Wave 2 field work (docs/W2_GRANTS.md).

The surveyor role answers only on SURVEYOR_PATHS (app/security.py). An admin or coordinator can grant a named
surveyor one or more capabilities below; each opens the listed API routes (FastAPI route templates) for that person
only. Every other route stays closed, and the endpoints' own role checks still apply. Disease case counts are not
included in any capability.
"""
from sqlalchemy.orm import Session

from .grants_tables import W2FieldGrant

CAPABILITIES = {
    "larval_survey": {
        "en": "Record larval surveys and breeding-site reports", "ml": "ലാർവ സർവേയും പ്രജനന സ്ഥല റിപ്പോർട്ടും രേഖപ്പെടുത്തുക",
        "page": "/oh/vector",
        "paths": {"/api/oh/vector/survey", "/api/oh/vector/survey/csv", "/api/oh/vector/template.csv",
                  "/api/oh/vector/report", "/api/oh/vector/report/{rid}/photo", "/api/oh/vector/summary",
                  "/api/oh/vector/indices"},
    },
    "market_inspection": {
        "en": "Record market and slaughter-point inspections", "ml": "ചന്ത, അറവുശാല പരിശോധനകൾ രേഖപ്പെടുത്തുക",
        "page": "/oh/market",
        "paths": {"/api/w2/market/config", "/api/w2/market/summary", "/api/w2/market/facilities",
                  "/api/w2/market/scores", "/api/w2/market/inspections", "/api/w2/market/reports"},
    },
}


def capabilities_of(db: Session, username: str) -> list[str]:
    return sorted(c for (c,) in db.query(W2FieldGrant.capability).filter_by(username=username)
                  if c in CAPABILITIES)


def granted_paths(db: Session, username: str) -> set[str]:
    """Route templates this surveyor may open in addition to SURVEYOR_PATHS."""
    out: set[str] = set()
    for c in capabilities_of(db, username):
        out |= CAPABILITIES[c]["paths"]
    if out:
        out.add("/api/w2/grants/mine")
    return out


def set_grant(db: Session, username: str, capability: str, on: bool, actor: str, note: str | None = None) -> bool:
    if capability not in CAPABILITIES:
        raise ValueError(capability)
    row = db.get(W2FieldGrant, (username, capability))
    if on and row is None:
        db.add(W2FieldGrant(username=username, capability=capability, granted_by=actor, note=note))
    elif not on and row is not None:
        db.delete(row)
    db.flush()
    return on
