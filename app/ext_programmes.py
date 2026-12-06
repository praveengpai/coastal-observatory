"""Programme framework API and page (docs/PROGRAMMES.md). Registered automatically (ext_* module); the tables in
app/programmes/tables.py are created by init_db because this module imports them.

  GET  /programmes                                        admin page (static; data calls are role-checked)
  GET  /api/programmes                                    programmes with what the caller may do in each
  GET  /api/programmes/tasks                              my tasks across programmes (ASHA: her wards / assignments)
  POST /api/programmes/tasks/{id}                         complete a task {status, answers, note}
  POST /api/programmes/run                                screening for every active programme (managers)
  GET  /api/programmes/{key}                              definition (public parts), access, facilities
  GET  /api/programmes/{key}/summary                      counts by state x ward, candidates, tasks (suppressed <5)
  GET  /api/programmes/{key}/indicators                   the definition's indicators through the brain query engine
  GET  /api/programmes/{key}/candidates                   proposals to review (roles that see names only)
  POST /api/programmes/{key}/candidates/{id}/accept       a person enrols the candidate
  POST /api/programmes/{key}/candidates/{id}/dismiss      {reason}
  POST /api/programmes/{key}/screening/run                run the rules now (proposes only)
  POST /api/programmes/{key}/screen                       short screening / intake form for one person / household
  GET  /api/programmes/{key}/enrolments                   list (names only where allowed)
  POST /api/programmes/{key}/enrolments                   direct enrolment by a person
  GET  /api/programmes/{key}/enrolments/{id}              detail with events and tasks
  POST /api/programmes/{key}/enrolments/{id}/transition   {to_state, external_ref, facility, outcome, values, note}
  PATCH /api/programmes/{key}/enrolments/{id}             {values, external_ref, facility}
  GET  /api/programmes/{key}/priority                     priority list per ward (lists) or counts by band (others)
  POST /api/programmes/{key}/alerts/run                   alert task lists now (weather / tide alerts)
  GET  /api/programmes/{key}/exports/{export}.csv         the declared columns only
  GET/POST /api/programmes/{key}/facilities               local referral targets
  GET/POST /api/programmes/relief/camps, POST .../{id}/close, POST .../{id}/stays, POST /api/programmes/relief/stays/{id}/leave
"""
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .programmes import exports, relief, screening
from .programmes import framework as fw
from .programmes.tables import (ProgrammeCandidate, ProgrammeDef, ProgrammeEnrolment, ProgrammeEvent,  # noqa: F401
                                ProgrammeFacility, ProgrammeScreening, ProgrammeTask, ReliefCamp, ReliefCampStay)
from .security import Principal, current_user

router = APIRouter(tags=["programmes"])
WEB = Path(__file__).resolve().parent.parent / "web"


def _err(exc: Exception):
    if isinstance(exc, PermissionError):
        raise HTTPException(403, str(exc))
    if isinstance(exc, (LookupError, KeyError)):
        raise HTTPException(404, str(exc).strip("'") or "Not found.")
    if isinstance(exc, fw.DefinitionError):
        raise HTTPException(500, f"Programme definition error: {exc}")
    raise HTTPException(400, str(exc))


def _prog(key: str) -> fw.Programme:
    try:
        return fw.get(key)
    except KeyError:
        raise HTTPException(404, "No such programme.")
    except fw.DefinitionError as exc:
        _err(exc)


def _acc(db, p, prog) -> fw.Access:
    acc = fw.Access(db, p, prog)
    if not acc.aggregate:
        raise HTTPException(403, "Your role cannot open this programme.")
    return acc


def _can(p: Principal, prog: fw.Programme, acc: fw.Access) -> dict:
    exp = [e["key"] for e in prog.body.get("exports") or [] if p.role in (e.get("roles") or fw.MANAGERS)
           and (e.get("level") == "ward" or acc.lists)]
    active = prog.status == "active" and prog.enrols
    return {"lists": acc.lists, "names": acc.lists, "suppressed": acc.suppressed,
            "screen": active and p.role in prog.role_list("screen", prog.role_list("record")),
            "review": active and acc.lists and p.role in prog.role_list("review"),
            "enrol": active and acc.lists and p.role in prog.role_list("enrol", prog.role_list("record")),
            "record": active and p.role in prog.role_list("record"),
            "run": active and p.role in prog.role_list("run"),
            "facilities": p.role in prog.role_list("facilities"), "exports": exp,
            "relief": prog.key == relief.PROGRAMME and p.role in relief.roles("register"),
            "relief_manage": prog.key == relief.PROGRAMME and p.role in relief.roles("manage")}


# ------------------------------------------------------------------ page, list

@router.get("/programmes", include_in_schema=False)
def page():
    return FileResponse(WEB / "programmes.html", headers={"Cache-Control": "no-store"})


@router.get("/api/programmes")
def list_programmes(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        progs = fw.load_all()
        fw.sync_defs(db)
    except fw.DefinitionError as exc:
        raise HTTPException(500, f"Programme definition error: {exc}")
    out = []
    for prog in progs.values():
        acc = fw.Access(db, p, prog)
        if not acc.aggregate:
            continue
        pub = prog.public()
        out.append({k: pub[k] for k in ("key", "version", "status", "entity", "name_en", "name_ml", "short_en",
                                        "owner_agency", "portal", "summary_en", "wraps", "indicators")}
                   | {"enrols": prog.enrols, "can": _can(p, prog, acc)})
    return {"programmes": out, "role": p.role}


# ------------------------------------------------------------------ tasks (across programmes)

def _names(db: Session, items: list) -> dict:
    """(entity_type, entity_id) -> display name, for rows the caller may see with names."""
    from .models import HouseholdPII, PersonPII
    pids = [i for t, i in items if t == "person"]
    hids = [i for t, i in items if t == "household"]
    out = {}
    if pids:
        out.update({("person", x.person_id): x.name for x in db.query(PersonPII).filter(PersonPII.person_id.in_(pids))})
    if hids:
        out.update({("household", x.hh_id): x.head_name for x in db.query(HouseholdPII).filter(HouseholdPII.hh_id.in_(hids))})
    return out


def _entity_label(etype, eid):
    if etype == "household":
        from .households import display
        return display(eid)
    return eid


@router.get("/api/programmes/tasks")
def my_tasks(programme: str | None = None, due: str = Query("week", pattern="^(overdue|week|month|all)$"),
             status: str = Query("open", pattern="^(open|done|not_done|all)$"), ward_id: int | None = None,
             p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    today = date.today()
    progs = fw.load_all()
    q = db.query(ProgrammeTask)
    if programme:
        q = q.filter(ProgrammeTask.programme == programme)
    if status != "all":
        q = q.filter(ProgrammeTask.status == status)
    if ward_id:
        q = q.filter(ProgrammeTask.ward_id == ward_id)
    lim = {"overdue": today, "week": date.fromordinal(today.toordinal() + 7),
           "month": date.fromordinal(today.toordinal() + 31)}.get(due)
    if lim and status == "open":
        q = q.filter(ProgrammeTask.due <= lim) if due != "overdue" else q.filter(ProgrammeTask.due < today)
    accs, rows = {}, []
    enr_ids = set()
    tasks = q.order_by(ProgrammeTask.due, ProgrammeTask.id).limit(2000).all()
    enrs = {e.id: e for e in db.query(ProgrammeEnrolment).filter(
        ProgrammeEnrolment.id.in_([t.enrolment_id for t in tasks if t.enrolment_id] or [-1]))}
    for t in tasks:
        prog = progs.get(t.programme)
        if prog is None:
            continue
        acc = accs.get(t.programme) or accs.setdefault(t.programme, fw.Access(db, p, prog))
        if not acc.sees_task(t, enrs.get(t.enrolment_id)):
            continue
        rows.append(t)
        enr_ids.add(t.enrolment_id)
    names = _names(db, [(t.entity_type, t.entity_id) for t in rows])
    wards = fw.ward_labels(db)
    return {"tasks": [{"id": t.id, "programme": t.programme, "programme_name": progs[t.programme].short_en,
                       "task_key": t.task_key, "title_en": t.title_en, "title_ml": t.title_ml, "due": t.due,
                       "overdue": bool(t.status == "open" and t.due and t.due < today), "status": t.status,
                       "entity_type": t.entity_type, "entity": _entity_label(t.entity_type, t.entity_id),
                       "name": names.get((t.entity_type, t.entity_id)), "ward": (wards.get(t.ward_id) or {}).get("label"),
                       "enrolment_id": t.enrolment_id, "answers": t.answers,
                       "form": (progs[t.programme].task_def(t.task_key) or {}).get("form") or []} for t in rows]}


class TaskDone(BaseModel):
    status: str = "done"
    answers: dict = Field(default_factory=dict)
    note: str | None = None


@router.post("/api/programmes/tasks/{tid}")
def finish_task(tid: int, body: TaskDone, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(ProgrammeTask, tid)
    if t is None:
        raise HTTPException(404, "No such task.")
    try:
        t = fw.complete_task(db, _prog(t.programme), t, p, body.status, body.answers, body.note)
    except Exception as exc:
        _err(exc)
    return {"id": t.id, "status": t.status}


@router.post("/api/programmes/run")
def run_everything(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    if p.role not in fw.MANAGERS:
        raise HTTPException(403, "Managers only.")
    from .programmes.jobs import run_all
    return run_all(db)


# ------------------------------------------------------------------ relief camps (disaster programme)

class CampBody(BaseModel):
    name: str
    ward_id: int | None = None
    capacity: int | None = None
    trigger: str | None = None


class StayBody(BaseModel):
    household: str | None = None
    persons: int = 1
    needs: dict = Field(default_factory=dict)


def _relief_view(db, p):
    prog = _prog(relief.PROGRAMME)
    if p.role not in relief.roles("register") and p.role not in relief.roles("manage"):
        raise HTTPException(403, "Your role cannot open relief camps.")
    return prog, fw.Access(db, p, prog)


@router.get("/api/programmes/relief/camps")
def relief_camps(status: str = "open", p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog, acc = _relief_view(db, p)
    q = db.query(ReliefCamp)
    if status != "all":
        q = q.filter(ReliefCamp.status == status)
    camps = [c for c in q.order_by(ReliefCamp.id.desc()) if c.ward_id is None or acc.in_place(c.ward_id, c.site_code)]
    return {"camps": [relief.camp_summary(db, c, show_codes=True) for c in camps],
            "needs": prog.body.get("relief_needs") or [], "triggers": list(relief.TRIGGERS)}


@router.post("/api/programmes/relief/camps")
def relief_open(body: CampBody, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        c = relief.open_camp(db, p, body.name, body.ward_id, body.capacity, body.trigger)
    except Exception as exc:
        _err(exc)
    return relief.camp_summary(db, c, True)


@router.post("/api/programmes/relief/camps/{cid}/close")
def relief_close(cid: int, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(ReliefCamp, cid)
    if c is None:
        raise HTTPException(404, "No such camp.")
    try:
        relief.close_camp(db, p, c)
    except Exception as exc:
        _err(exc)
    return relief.camp_summary(db, c, True)


@router.post("/api/programmes/relief/camps/{cid}/stays")
def relief_stay(cid: int, body: StayBody, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(ReliefCamp, cid)
    if c is None:
        raise HTTPException(404, "No such camp.")
    try:
        s = relief.register_stay(db, p, c, body.household, body.persons, body.needs)
    except Exception as exc:
        _err(exc)
    return {"id": s.id, "camp": relief.camp_summary(db, c, True)}


@router.post("/api/programmes/relief/stays/{sid}/leave")
def relief_leave(sid: int, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(ReliefCampStay, sid)
    if s is None:
        raise HTTPException(404, "No such stay.")
    try:
        relief.leave(db, p, s)
    except Exception as exc:
        _err(exc)
    return {"id": s.id, "left_on": s.left_on}


# ------------------------------------------------------------------ one programme

@router.get("/api/programmes/{key}")
def programme_detail(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    acc = _acc(db, p, prog)
    facs = [{"key": f.key, "name": f.name, "facility_type": f.facility_type, "area": f.area, "active": f.active}
            for f in db.query(ProgrammeFacility).filter(ProgrammeFacility.programme == key).order_by(ProgrammeFacility.name)]
    row = db.query(ProgrammeDef).filter(ProgrammeDef.key == key, ProgrammeDef.current.is_(True)).first()
    wards = fw.ward_labels(db)
    my_wards = [{"id": w, "label": v["label"]} for w, v in sorted(wards.items(), key=lambda x: x[1]["label"])
                if acc.in_place(w, None) or acc.scope is None and p.sites is None]
    return {**prog.public(), "can": _can(p, prog, acc), "facilities": facs, "wards": my_wards,
            "loaded": {"digest": prog.digest[:12], "since": row.loaded_at if row else None}}


@router.get("/api/programmes/{key}/summary")
def programme_summary(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    """Counts by state (overall and per ward), open candidates, tasks. For anyone who cannot see names in this
    programme, counts of 1-4 are hidden, and a total is hidden whenever one of its parts is."""
    prog = _prog(key)
    acc = _acc(db, p, prog)
    today = date.today()
    wards = fw.ward_labels(db)
    by_ward = defaultdict(Counter)
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == key):
        if acc.in_place(e.ward_id, e.site_code) or (acc.asha and acc.sees_enrolment(e)):
            by_ward[e.ward_id][e.state] += 1
    cands = Counter()
    for c in db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == key, ProgrammeCandidate.status == "open"):
        if acc.in_place(c.ward_id, c.site_code):
            cands[c.ward_id] += 1
    tasks = Counter()
    for t in db.query(ProgrammeTask).filter(ProgrammeTask.programme == key, ProgrammeTask.status == "open"):
        if acc.in_place(t.ward_id, t.site_code):
            tasks["overdue" if t.due and t.due < today else "open"] += 1

    def block(counter: Counter):
        parts = {s: acc.small(counter.get(s, 0)) for s in prog.states}
        hidden = [s for s, v in parts.items() if v is None]
        return {"states": parts, "total": None if hidden else acc.small(sum(counter.values())), "suppressed": hidden}

    overall = Counter()
    for c in by_ward.values():
        overall.update(c)
    cand_total = sum(cands.values())
    return {"programme": key, "suppression": {"applies": acc.suppressed, "threshold": acc.suppress_below},
            "overall": block(overall),
            "wards": [{"ward_id": w, "label": (wards.get(w) or {}).get("label") or "No ward", **block(c),
                       "candidates": acc.small(cands.get(w, 0))}
                      for w, c in sorted(by_ward.items(), key=lambda x: (wards.get(x[0]) or {}).get("label") or "~")],
            "candidates": acc.small(cand_total),
            "tasks": {"open": acc.small(tasks["open"]), "overdue": acc.small(tasks["overdue"])}}


@router.get("/api/programmes/{key}/indicators")
def programme_indicators(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    from .brain import query
    prog = _prog(key)
    _acc(db, p, prog)
    viewer = query.Viewer.of(db, p)
    out = []
    for ind in prog.body.get("indicators") or []:
        m = dict(ind["measure"])
        mk = f"{m['code']}:{m.get('agg', 'count')}"
        item = {"key": ind["key"], "label_en": ind.get("label_en"), "label_ml": ind.get("label_ml"),
                "measure": ind["measure"], "value": None, "suppressed": False, "available": True}
        try:
            r = query.run(db, viewer, {"measures": [m], "group_by": []})
            row = (r.get("rows") or [{}])[0]
            item["value"] = row.get(mk)
            item["suppressed"] = mk in (row.get("suppressed") or [])
        except query.QueryError:
            db.rollback()
            item["available"] = False
        out.append(item)
    return {"programme": key, "indicators": out}


def _cand_out(prog, c, names, wards):
    labels = {r["key"]: r.get("label_en") for r in (prog.body.get("screening") or {}).get("rules") or []}
    return {"id": c.id, "entity_type": c.entity_type, "entity": _entity_label(c.entity_type, c.entity_id),
            "entity_id": c.entity_id, "name": names.get((c.entity_type, c.entity_id)),
            "ward": (wards.get(c.ward_id) or {}).get("label"), "ward_id": c.ward_id, "score": c.score, "band": c.band,
            "reasons": [{"key": r, "label_en": labels.get(r, r)} for r in c.reasons or []],
            "first_proposed": c.first_proposed, "last_seen": c.last_seen, "status": c.status}


@router.get("/api/programmes/{key}/candidates")
def candidates(key: str, status: str = "open", ward_id: int | None = None, limit: int = Query(500, le=5000),
               p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    acc = _acc(db, p, prog)
    if not acc.lists:
        raise HTTPException(403, "Candidate lists are for roles that see names in this programme. Use the summary.")
    q = db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == key)
    if status != "all":
        q = q.filter(ProgrammeCandidate.status == status)
    if ward_id:
        q = q.filter(ProgrammeCandidate.ward_id == ward_id)
    rows = [c for c in q.order_by(ProgrammeCandidate.score.desc(), ProgrammeCandidate.id) if acc.sees_candidate(c)][:limit]
    names = _names(db, [(c.entity_type, c.entity_id) for c in rows])
    wards = fw.ward_labels(db)
    return {"candidates": [_cand_out(prog, c, names, wards) for c in rows]}


class AcceptBody(BaseModel):
    state: str | None = None
    values: dict = Field(default_factory=dict)
    external_ref: str | None = None
    facility: str | None = None
    note: str | None = None


@router.post("/api/programmes/{key}/candidates/{cid}/accept")
def accept_candidate(key: str, cid: int, body: AcceptBody = Body(default_factory=AcceptBody),
                     p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    c = db.get(ProgrammeCandidate, cid)
    if c is None or c.programme != key:
        raise HTTPException(404, "No such candidate.")
    try:
        e = screening.accept(db, prog, c, p, state=body.state, values=body.values, external_ref=body.external_ref,
                             facility=body.facility, note=body.note)
    except Exception as exc:
        db.rollback()
        _err(exc)
    return {"enrolment_id": e.id, "state": e.state}


class DismissBody(BaseModel):
    reason: str
    days: int | None = None


@router.post("/api/programmes/{key}/candidates/{cid}/dismiss")
def dismiss_candidate(key: str, cid: int, body: DismissBody, p: Principal = Depends(current_user),
                      db: Session = Depends(get_db)):
    prog = _prog(key)
    c = db.get(ProgrammeCandidate, cid)
    if c is None or c.programme != key:
        raise HTTPException(404, "No such candidate.")
    try:
        screening.dismiss(db, prog, c, p, body.reason, body.days)
    except Exception as exc:
        _err(exc)
    return {"id": c.id, "status": c.status}


@router.post("/api/programmes/{key}/screening/run")
def run_screening(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    if p.role not in prog.role_list("run"):
        raise HTTPException(403, "Your role cannot run screening.")
    try:
        return screening.run(db, prog)
    except Exception as exc:
        _err(exc)


class ScreenBody(BaseModel):
    entity_type: str
    entity: str
    answers: dict = Field(default_factory=dict)


def _resolve(etype: str, code: str) -> str:
    code = (code or "").strip()
    if etype == "household":
        from .households import resolve_code
        return resolve_code(code)[0]
    if etype == "person":
        return code.upper()
    raise ValueError("entity_type must be person or household")


@router.post("/api/programmes/{key}/screen")
def screen_form(key: str, body: ScreenBody, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    try:
        res = screening.submit_form(db, prog, body.entity_type, _resolve(body.entity_type, body.entity), body.answers, p)
    except Exception as exc:
        db.rollback()
        _err(exc)
    return res


def _enr_out(prog, e, names, wards, today):
    return {"id": e.id, "ref": f"{prog.key.upper()}-{e.id:05d}", "entity_type": e.entity_type,
            "entity": _entity_label(e.entity_type, e.entity_id), "entity_id": e.entity_id,
            "name": names.get((e.entity_type, e.entity_id)), "ward": (wards.get(e.ward_id) or {}).get("label"),
            "ward_id": e.ward_id, "state": e.state, "state_label": prog.label(e.state), "state_since": e.state_since,
            "enrolled_on": e.enrolled_on, "external_ref": e.external_ref, "facility": e.facility,
            "asha": e.asha_username, "score": e.score, "band": e.band, "factors": e.factors or [], "data": e.data or {},
            "outcome": e.outcome, "next_states": prog.next_states(e.state)}


@router.get("/api/programmes/{key}/enrolments")
def enrolments(key: str, state: str | None = None, ward_id: int | None = None, open_only: bool = True,
               limit: int = Query(500, le=5000), p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    acc = _acc(db, p, prog)
    if not acc.lists:
        raise HTTPException(403, "Lists are for roles that see names in this programme. Use the summary.")
    q = db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == key)
    if state:
        q = q.filter(ProgrammeEnrolment.state.in_(state.split(",")))
    if ward_id:
        q = q.filter(ProgrammeEnrolment.ward_id == ward_id)
    rows = [e for e in q.order_by(ProgrammeEnrolment.id.desc()) if acc.sees_enrolment(e)
            and (not open_only or state or not prog.terminal(e.state))][:limit]
    names = _names(db, [(e.entity_type, e.entity_id) for e in rows])
    wards, today = fw.ward_labels(db), date.today()
    return {"enrolments": [_enr_out(prog, e, names, wards, today) for e in rows]}


class EnrolBody(BaseModel):
    entity_type: str
    entity: str
    state: str | None = None
    values: dict = Field(default_factory=dict)
    external_ref: str | None = None
    facility: str | None = None
    note: str | None = None


@router.post("/api/programmes/{key}/enrolments")
def enrol_direct(key: str, body: EnrolBody, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    try:
        e = fw.enrol(db, prog, body.entity_type, _resolve(body.entity_type, body.entity), p, state=body.state,
                     values=body.values, external_ref=body.external_ref, facility=body.facility, note=body.note)
    except Exception as exc:
        db.rollback()
        _err(exc)
    return {"enrolment_id": e.id, "state": e.state}


def _get_enr(db, prog, acc, eid, p):
    e = db.get(ProgrammeEnrolment, eid)
    if e is None or e.programme != prog.key:
        raise HTTPException(404, "No such enrolment.")
    if not acc.sees_enrolment(e):
        raise HTTPException(403, "This enrolment is outside your area or assignment.")
    return e


@router.get("/api/programmes/{key}/enrolments/{eid}")
def enrolment_detail(key: str, eid: int, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    acc = _acc(db, p, prog)
    e = _get_enr(db, prog, acc, eid, p)
    names = _names(db, [(e.entity_type, e.entity_id)])
    out = _enr_out(prog, e, names, fw.ward_labels(db), date.today())
    out["events"] = [{"on": x.on, "kind": x.kind, "from_state": x.from_state, "to_state": x.to_state, "by": x.by,
                      "data": x.data, "note": x.note}
                     for x in db.query(ProgrammeEvent).filter(ProgrammeEvent.enrolment_id == e.id).order_by(ProgrammeEvent.id)]
    out["tasks"] = [{"id": t.id, "task_key": t.task_key, "title_en": t.title_en, "due": t.due, "status": t.status,
                     "answers": t.answers, "owner_role": t.owner_role}
                    for t in db.query(ProgrammeTask).filter(ProgrammeTask.enrolment_id == e.id).order_by(ProgrammeTask.due)]
    return out


class TransitionBody(BaseModel):
    to_state: str
    external_ref: str | None = None
    facility: str | None = None
    outcome: str | None = None
    values: dict = Field(default_factory=dict)
    note: str | None = None
    on: date | None = None


@router.post("/api/programmes/{key}/enrolments/{eid}/transition")
def enrolment_transition(key: str, eid: int, body: TransitionBody, p: Principal = Depends(current_user),
                         db: Session = Depends(get_db)):
    prog = _prog(key)
    e = db.get(ProgrammeEnrolment, eid)
    if e is None or e.programme != key:
        raise HTTPException(404, "No such enrolment.")
    try:
        fw.transition(db, prog, e, body.to_state, p, on=body.on, external_ref=body.external_ref,
                      facility=body.facility, outcome=body.outcome, values=body.values, note=body.note)
    except Exception as exc:
        db.rollback()
        _err(exc)
    return {"id": e.id, "state": e.state}


class PatchBody(BaseModel):
    values: dict = Field(default_factory=dict)
    external_ref: str | None = None
    facility: str | None = None


@router.patch("/api/programmes/{key}/enrolments/{eid}")
def enrolment_patch(key: str, eid: int, body: PatchBody, p: Principal = Depends(current_user),
                    db: Session = Depends(get_db)):
    prog = _prog(key)
    e = db.get(ProgrammeEnrolment, eid)
    if e is None or e.programme != key:
        raise HTTPException(404, "No such enrolment.")
    try:
        fw.update_fields(db, prog, e, body.values, p, body.external_ref, body.facility)
    except Exception as exc:
        db.rollback()
        _err(exc)
    return {"id": e.id, "data": e.data}


@router.get("/api/programmes/{key}/priority")
def priority(key: str, ward_id: int | None = None, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    """Evacuation / care priority. Roles that see names: one list per ward, verified enrolments and unverified
    candidates, highest score first. Others: counts by band per ward (suppressed)."""
    prog = _prog(key)
    acc = _acc(db, p, prog)
    if not (prog.body.get("screening") or {}).get("bands"):
        raise HTTPException(400, "This programme has no priority bands.")
    wards = fw.ward_labels(db)
    items = []
    for e in db.query(ProgrammeEnrolment).filter(ProgrammeEnrolment.programme == key):
        if not prog.terminal(e.state) and (ward_id is None or e.ward_id == ward_id) and acc.in_place(e.ward_id, e.site_code):
            items.append(("enrolment", e))
    for c in db.query(ProgrammeCandidate).filter(ProgrammeCandidate.programme == key, ProgrammeCandidate.status == "open"):
        if (ward_id is None or c.ward_id == ward_id) and acc.in_place(c.ward_id, c.site_code):
            items.append(("candidate", c))
    if not acc.lists:
        per = defaultdict(Counter)
        for _, x in items:
            per[x.ward_id][x.band] += 1
        bands = [b["key"] for b in prog.body["screening"]["bands"]]
        out = []
        for w, cnt in sorted(per.items(), key=lambda x: (wards.get(x[0]) or {}).get("label") or "~"):
            parts = {b: acc.small(cnt.get(b, 0)) for b in bands}
            hidden = [b for b, v in parts.items() if v is None]
            out.append({"ward_id": w, "label": (wards.get(w) or {}).get("label") or "No ward", "bands": parts,
                        "total": None if hidden else sum(cnt.values()), "suppressed": hidden})
        return {"lists": False, "wards": out, "suppression": {"applies": True, "threshold": acc.suppress_below}}
    names = _names(db, [(x.entity_type, x.entity_id) for _, x in items])
    labels = {r["key"]: r.get("label_en") for r in prog.body["screening"].get("rules") or []}
    groups = defaultdict(list)
    for kind, x in items:
        groups[x.ward_id].append({"kind": kind, "id": x.id, "verified": kind == "enrolment" and x.state != "registered",
                                  "state": getattr(x, "state", None), "entity": _entity_label(x.entity_type, x.entity_id),
                                  "name": names.get((x.entity_type, x.entity_id)), "score": x.score or 0, "band": x.band,
                                  "factors": [labels.get(f, f) for f in (getattr(x, "factors", None) or getattr(x, "reasons", None) or [])],
                                  "help": (getattr(x, "data", None) or {}).get("evacuation_help")})
    return {"lists": True, "wards": [{"ward_id": w, "label": (wards.get(w) or {}).get("label") or "No ward",
                                      "households": sorted(v, key=lambda r: (-r["score"], not r["verified"]))}
                                     for w, v in sorted(groups.items(), key=lambda x: (wards.get(x[0]) or {}).get("label") or "~")]}


@router.post("/api/programmes/{key}/alerts/run")
def run_alerts(key: str, trigger: str | None = None, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    if p.role not in prog.role_list("run"):
        raise HTTPException(403, "Your role cannot run alert task lists.")
    return screening.run_alerts(db, prog, triggers={trigger} if trigger else None)


@router.get("/api/programmes/{key}/exports/{export}.csv")
def export_csv(key: str, export: str, ward_id: int | None = None, p: Principal = Depends(current_user),
               db: Session = Depends(get_db)):
    prog = _prog(key)
    _acc(db, p, prog)
    try:
        header, rows = exports.build(db, prog, export, p, ward_id)
    except Exception as exc:
        _err(exc)
    from .brain.tables import audit
    audit(db, p.username, "programme_export", f"{key}:{export}", {"rows": len(rows)})
    db.commit()
    fname = f"{key}_{export}_{date.today().isoformat()}.csv"
    return Response(exports.to_csv(header, rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"})


class FacilityBody(BaseModel):
    key: str
    name: str
    facility_type: str
    area: str | None = None
    active: bool = True


@router.get("/api/programmes/{key}/facilities")
def facilities(key: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    _acc(db, p, prog)
    return {"targets": prog.body.get("referral_targets") or [],
            "facilities": [{"key": f.key, "name": f.name, "facility_type": f.facility_type, "area": f.area,
                            "active": f.active} for f in db.query(ProgrammeFacility).filter(ProgrammeFacility.programme == key)]}


@router.post("/api/programmes/{key}/facilities")
def save_facility(key: str, body: FacilityBody, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    prog = _prog(key)
    if p.role not in prog.role_list("facilities"):
        raise HTTPException(403, "Your role cannot edit referral targets.")
    if body.facility_type not in [t["key"] for t in prog.body.get("referral_targets") or []]:
        raise HTTPException(400, "facility_type must be one of the programme's referral targets.")
    if not fw.KEY_RE.match(body.key):
        raise HTTPException(400, "key: lower-case letters, digits, underscore.")
    f = db.query(ProgrammeFacility).filter(ProgrammeFacility.programme == key, ProgrammeFacility.key == body.key).first() \
        or ProgrammeFacility(programme=key, key=body.key)
    f.name, f.facility_type, f.area, f.active = body.name.strip()[:160], body.facility_type, \
        (body.area or None) and body.area[:120], body.active
    db.add(f)
    db.commit()
    return {"key": f.key, "name": f.name}
