"""Exports for government portals and registers. A CSV has EXACTLY the columns its definition declares (name +
source); nothing else is ever written. Two kinds:

  level: entity (default)  one row per enrolment in the export's states (e.g. the NTEP list for the STS / TB unit,
                           the LSGI vulnerability register). PII columns need `pii: true` and a viewer who sees names.
  level: ward              one row per ward with counts (e.g. the KSDMA / LSGI summary). Counts of 1-4 are blank for
                           viewers who do not see names in the programme.
"""
import csv
import io
from collections import Counter, defaultdict
from datetime import date

from sqlalchemy.orm import Session

from . import framework as fw
from .tables import ProgrammeEnrolment, ProgrammeEvent, ProgrammeFacility, ProgrammeTask


def _export_def(prog: fw.Programme, key: str) -> dict:
    for e in prog.body.get("exports") or []:
        if e["key"] == key:
            return e
    raise LookupError("No such export.")


def build(db: Session, prog: fw.Programme, key: str, p, ward_id: int | None = None) -> tuple[list, list]:
    ex = _export_def(prog, key)
    fw.check_role(p, ex.get("roles") or fw.MANAGERS, "download this export")
    acc = fw.Access(db, p, prog)
    cols = ex.get("columns") or []
    header = [c["name"] for c in cols]
    if ex.get("level") == "ward":
        return header, _ward_rows(db, prog, ex, acc, ward_id)
    if ex.get("pii") and not acc.lists:
        raise PermissionError("This export holds names: your role cannot download it in this programme.")
    if not acc.lists:
        raise PermissionError("Row-level exports are for roles that see this programme's lists.")
    states = set(ex.get("states") or prog.states)
    enrs = [e for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key)
            .order_by(ProgrammeEnrolment.ward_id, ProgrammeEnrolment.id)
            if e.state in states and acc.sees_enrolment(e) and (ward_id is None or e.ward_id == ward_id)]
    if ex.get("order") == "score":
        enrs.sort(key=lambda e: (-(e.score or 0), e.ward_id or 0, e.id))
    ids = [e.id for e in enrs]
    ctx = _context(db, prog, enrs, ids, need_pii=bool(ex.get("pii")) and any(c["source"].startswith("pii.") for c in cols))
    rows = []
    for n, e in enumerate(enrs, 1):
        rows.append([_value(c["source"], e, n, ctx, prog) for c in cols])
    return header, rows


def _context(db, prog, enrs, ids, need_pii):
    from ..models import Household, HouseholdPII, Person, PersonPII
    from ..households import display as display_household
    ctx = {"wards": fw.ward_labels(db), "today": date.today(), "display_hh": display_household,
           "facilities": {f.key: f.name for f in db.query(ProgrammeFacility).filter(ProgrammeFacility.programme == prog.key)}}
    persons = [e.entity_id for e in enrs if e.entity_type == "person"]
    ctx["person"] = {p.person_id: p for p in db.query(Person).filter(Person.person_id.in_(persons))} if persons else {}
    hhs = {e.hh_id for e in enrs if e.hh_id}
    ctx["pii_p"], ctx["pii_h"] = {}, {}
    if need_pii:
        if persons:
            ctx["pii_p"] = {x.person_id: x for x in db.query(PersonPII).filter(PersonPII.person_id.in_(persons))}
        if hhs:
            ctx["pii_h"] = {x.hh_id: x for x in db.query(HouseholdPII).filter(HouseholdPII.hh_id.in_(list(hhs)))}
    ev = defaultdict(dict)
    for x in db.query(ProgrammeEvent).filter(ProgrammeEvent.enrolment_id.in_(ids or [-1])).order_by(ProgrammeEvent.id):
        if x.to_state:
            ev[x.enrolment_id][x.to_state] = x.on
    ctx["events"] = ev
    tasks = defaultdict(list)
    for t in db.query(ProgrammeTask).filter(ProgrammeTask.enrolment_id.in_(ids or [-1])):
        tasks[t.enrolment_id].append(t)
    ctx["tasks"] = tasks
    return ctx


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def _value(src: str, e, n: int, ctx: dict, prog: fw.Programme):
    w = ctx["wards"].get(e.ward_id) or {}
    person = ctx["person"].get(e.entity_id) if e.entity_type == "person" else None
    tasks = ctx["tasks"].get(e.id) or []
    simple = {
        "row_no": n, "enrolment.id": f"{prog.key.upper()}-{e.id:05d}", "enrolment.state": e.state,
        "enrolment.state_label": prog.label(e.state), "enrolment.external_ref": e.external_ref,
        "enrolment.facility": ctx["facilities"].get(e.facility, e.facility), "enrolment.enrolled_on": e.enrolled_on,
        "enrolment.state_since": e.state_since, "enrolment.outcome": e.outcome, "enrolment.closed_on": e.closed_on,
        "enrolment.score": e.score, "enrolment.band": e.band, "enrolment.factors": e.factors or [],
        "enrolment.asha": e.asha_username, "person.id": person.person_id if person else None,
        "person.age": person.age if person else None, "person.sex": person.sex if person else None,
        "household.code": ctx["display_hh"](e.hh_id) if e.hh_id else None, "ward.no": w.get("no"),
        "ward.label": w.get("label"), "lsgi.name": w.get("lsgi"),
        "tasks.last_done_on": max((t.done_at.date() for t in tasks if t.status == "done" and t.done_at), default=None),
        "tasks.next_due": min((t.due for t in tasks if t.status == "open" and t.due), default=None),
        "tasks.open": sum(1 for t in tasks if t.status == "open"),
        "tasks.overdue": sum(1 for t in tasks if t.status == "open" and t.due and t.due < ctx["today"]),
    }
    if src in simple:
        return _fmt(simple[src])
    if src.startswith("pii."):
        pp = ctx["pii_p"].get(e.entity_id) if e.entity_type == "person" else None
        hp = ctx["pii_h"].get(e.hh_id) if e.hh_id else None
        f = src[4:]
        if f == "name":
            return _fmt((pp.name if pp else None) or (hp.head_name if hp and e.entity_type == "household" else None))
        if f == "head_name":
            return _fmt(hp.head_name if hp else None)
        if f == "phone":
            return _fmt((pp.phone if pp else None) or (hp.phone if hp else None))
        if f == "address":
            return _fmt((pp.home_address if pp else None) or (" ".join(x for x in [hp.house_name, hp.address, hp.landmark] if x)
                                                              if hp else None))
    if src.startswith("field."):
        return _fmt((e.data or {}).get(src[6:]))
    if src.startswith("event."):                      # event.<state>.on
        parts = src.split(".")
        return _fmt(ctx["events"].get(e.id, {}).get(parts[1]))
    if src.startswith("answer."):                     # answer.<task>.<field>: the latest done task's answer
        _, tk, fk = src.split(".", 2)
        done = sorted([t for t in tasks if t.task_key == tk and t.status == "done"], key=lambda t: t.done_at or 0)
        return _fmt(done[-1].answers.get(fk) if done else None)
    return ""


def _ward_rows(db, prog, ex, acc, ward_id):
    wards = fw.ward_labels(db)
    by = defaultdict(lambda: {"total": 0, "band": Counter(), "factor": Counter(), "state": Counter()})
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == prog.key):
        if prog.terminal(e.state) or (ward_id is not None and e.ward_id != ward_id):
            continue
        if not acc.in_place(e.ward_id, e.site_code):
            continue
        b = by[e.ward_id]
        b["total"] += 1
        b["band"][e.band] += 1
        b["state"][e.state] += 1
        for f in e.factors or []:
            b["factor"][f] += 1
    rows = []
    for wid in sorted(by, key=lambda x: (wards.get(x, {}).get("label") or "~")):
        b, w = by[wid], wards.get(wid) or {}
        cells, hidden, total_at = [], False, []
        for c in ex.get("columns") or []:
            s = c["source"]
            if s in fw.WARD_SOURCES:
                cells.append(_fmt({"ward.label": w.get("label") or "No ward", "ward.no": w.get("no"),
                                   "lsgi.name": w.get("lsgi")}[s]))
            elif s == "count.total":
                total_at.append(len(cells))
                cells.append(b["total"])
            else:
                _, kind, val = s.split(".", 2)
                v = acc.small(b[kind][val])
                hidden = hidden or v is None
                cells.append("" if v is None else str(v))
        for i in total_at:          # a total is never shown next to a hidden part (complementary disclosure)
            v = acc.small(cells[i])
            cells[i] = "" if (hidden or v is None) else str(v)
        rows.append(cells)
    return rows


def to_csv(header: list, rows: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()
