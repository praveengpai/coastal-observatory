"""Ward-based access for ASHAs (Wave 2 onboarding).

An ASHA with ward assignments (asha_ward rows, made by the roster upload) sees only households whose current ward
(else ward at issue) is one of hers, and only the work-queue items about those households. An ASHA with no
assignment yet keeps the earlier site-based access (transition: accounts made before the roster existed).
Every other role is unchanged: ward_scope() returns None for them.
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import DataIssue, Household
from .onboarding_models import AshaWard
from .security import Principal

SCOPED_ROLES = ("asha",)


def ward_scope(db: Session, p: Principal) -> set[int] | None:
    """The ward ids this user is limited to, or None for no ward limit."""
    if p.role not in SCOPED_ROLES:
        return None
    wards = {w for (w,) in db.query(AshaWard.ward_id).filter(AshaWard.username == p.username)}
    if wards:     # households still waiting in a retired ward that was split between her wards (ward_review)
        from .onboarding_models import GeoWardMap
        wards |= {o for (o,) in db.query(GeoWardMap.old_ward_id).filter(GeoWardMap.new_ward_id.in_(wards),
                                                                          GeoWardMap.old_ward_id.isnot(None))}
    return wards or None


def hh_ward(hh: Household) -> int | None:
    return hh.current_ward_id or hh.issued_ward_id


def hh_in_scope(hh: Household, scope: set[int] | None) -> bool:
    return scope is None or (hh_ward(hh) in scope)


def require_ward(db: Session, p: Principal, hh: Household):
    """403 when a ward-scoped user opens a household outside her wards."""
    if not hh_in_scope(hh, ward_scope(db, p)):
        raise HTTPException(403, "This household is outside your wards.")


def issue_in_scope(db: Session, issue: DataIssue, scope: set[int] | None) -> bool:
    """A queue item is visible to a ward-scoped user when it is about a household in her wards
    (the issue's ref, or detail.hh_id / detail.households / detail.matched_hh_id)."""
    if scope is None:
        return True
    d = issue.detail or {}
    codes = {issue.ref}
    for k in ("hh_id", "matched_hh_id"):
        if d.get(k):
            codes.add(d[k])
    if isinstance(d.get("households"), list):
        codes |= {c for c in d["households"] if isinstance(c, str)}
    for h in db.query(Household).filter(Household.hh_id.in_(list(codes))):
        if hh_ward(h) in scope:
            return True
    return False
