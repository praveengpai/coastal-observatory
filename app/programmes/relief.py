"""Disaster programme: relief camps. Open / close a camp, register households (by household code, or an unregistered
group by head count), record coded needs, and summarise needs per camp for the LSGI / KSDMA (counts, no names).
The needs list comes from the disaster definition's `relief_needs`."""
from collections import Counter
from datetime import date

from sqlalchemy.orm import Session

from . import framework as fw
from .tables import ProgrammeEnrolment, ReliefCamp, ReliefCampStay

PROGRAMME = "disaster"
TRIGGERS = ("flood", "tide", "cyclone", "landslide", "other")


def _prog():
    return fw.get(PROGRAMME)


def roles(what: str) -> tuple:
    return _prog().role_list(f"relief_{what}", _prog().role_list("relief", fw.MANAGERS))


def open_camp(db: Session, p, name: str, ward_id: int | None, capacity: int | None, trigger: str | None,
              on: date | None = None) -> ReliefCamp:
    fw.check_role(p, roles("manage"), "open relief camps")
    if trigger and trigger not in TRIGGERS:
        raise ValueError(f"trigger must be one of {TRIGGERS}")
    site = None
    if ward_id:
        from ..models import GeoWard
        w = db.get(GeoWard, ward_id)
        if w is None:
            raise LookupError("No such ward.")
        site = w.site_code
    acc = fw.Access(db, p, _prog())
    if ward_id and not acc.in_place(ward_id, site):
        raise PermissionError("This ward is outside your area.")
    c = ReliefCamp(name=name.strip()[:160], ward_id=ward_id, site_code=site, capacity=capacity, status="open",
                   opened_on=on or date.today(), opened_by=p.username, trigger=trigger)
    db.add(c)
    db.commit()
    return c


def close_camp(db: Session, p, camp: ReliefCamp, on: date | None = None):
    fw.check_role(p, roles("manage"), "close relief camps")
    if camp.status != "open":
        raise ValueError("Camp already closed.")
    on = on or date.today()
    camp.status, camp.closed_on, camp.closed_by = "closed", on, p.username
    for s in db.query(ReliefCampStay).filter(ReliefCampStay.camp_id == camp.id, ReliefCampStay.left_on.is_(None)):
        s.left_on = on
    db.commit()
    return camp


def clean_needs(needs: dict) -> dict:
    allowed = {n["key"]: n for n in _prog().body.get("relief_needs") or []}
    out = {}
    for k, v in (needs or {}).items():
        if k not in allowed:
            raise ValueError(f"unknown need {k}")
        if allowed[k].get("type") == "num":
            out[k] = max(0, int(v or 0))
        else:
            out[k] = bool(v) if not isinstance(v, str) else v.lower() in ("1", "yes", "true")
    return out


def register_stay(db: Session, p, camp: ReliefCamp, hh_code: str | None, persons: int, needs: dict,
                  on: date | None = None) -> ReliefCampStay:
    fw.check_role(p, roles("register"), "register at relief camps")
    if camp.status != "open":
        raise ValueError("This camp is closed.")
    hh_id = None
    if hh_code:
        from ..households import resolve_code
        from ..models import Household
        hh_id = resolve_code(hh_code)[0]
        if db.get(Household, hh_id) is None:
            raise LookupError("Unknown household code.")
    if persons < 1 or persons > 60:
        raise ValueError("persons must be 1-60")
    s = ReliefCampStay(camp_id=camp.id, hh_id=hh_id, persons=persons, arrived_on=on or date.today(),
                       needs=clean_needs(needs), registered_by=p.username)
    db.add(s)
    if hh_id:                      # a household on the register that moved to a camp: mark it evacuated
        prog = _prog()
        e = fw.open_enrolment(db, prog, "household", hh_id)
        if e is not None and "evacuated" in prog.next_states(e.state):
            old = e.state
            e.state, e.state_since = "evacuated", s.arrived_on
            fw._event(db, prog, e, "state", p, s.arrived_on, from_state=old, to_state="evacuated",
                      data={"relief_camp": camp.id})
    db.commit()
    return s


def leave(db: Session, p, stay: ReliefCampStay, on: date | None = None):
    fw.check_role(p, roles("register"), "update relief camps")
    stay.left_on = on or date.today()
    db.commit()
    return stay


def camp_summary(db: Session, camp: ReliefCamp, show_codes: bool) -> dict:
    stays = db.query(ReliefCampStay).filter(ReliefCampStay.camp_id == camp.id).all()
    here = [s for s in stays if s.left_on is None]
    needs = Counter()
    for s in here:
        for k, v in (s.needs or {}).items():
            needs[k] += (v if isinstance(v, int) and not isinstance(v, bool) else (1 if v else 0))
    reg = {e.entity_id: e for e in db.query(ProgrammeEnrolment).filter(
        ProgrammeEnrolment.programme == PROGRAMME, ProgrammeEnrolment.entity_id.in_([s.hh_id for s in here if s.hh_id] or ["-"]))}
    out = {"id": camp.id, "name": camp.name, "ward_id": camp.ward_id, "status": camp.status, "capacity": camp.capacity,
           "opened_on": camp.opened_on, "closed_on": camp.closed_on, "trigger": camp.trigger,
           "households_now": len(here), "persons_now": sum(s.persons for s in here),
           "households_total": len(stays), "persons_total": sum(s.persons for s in stays),
           "priority_households_now": sum(1 for s in here if s.hh_id in reg and reg[s.hh_id].band == "high"),
           "needs": dict(needs)}
    if show_codes:
        from ..households import display as display_household
        out["stays"] = [{"id": s.id, "household": display_household(s.hh_id) if s.hh_id else None,
                         "persons": s.persons, "arrived_on": s.arrived_on, "left_on": s.left_on, "needs": s.needs,
                         "band": reg[s.hh_id].band if s.hh_id in reg else None} for s in stays]
    return out
