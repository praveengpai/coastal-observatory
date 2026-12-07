"""Epidemic Preparedness and Response Engine, Phase 1 (docs/EPIDEMIC_ENGINE_SPEC.md, docs/EPIDEMIC_ENGINE_BUILD.md).

Routes under /api/epidemic, page at /epidemic. Registered automatically by app/main.py (ext_* module); the tables
in app/epidemic_models.py are created by init_db() because this module imports them.
"""
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import epidemic_draft as drafting
from . import epidemic_jobs as jobs
from . import epidemic_response as resp
from . import epidemic_rules as rules
from .db import get_db
from .epidemic_models import EpiLog, EpiPlaybook, EpiResponse, EpiRisk, EpiSitrep, EpiTask  # noqa: F401 (tables)
from .public import limited_path
from .security import Principal, current_user, require

router = APIRouter(tags=["epidemic"])
WEB = Path(__file__).resolve().parent.parent / "web"

RISK_VIEW = ("admin", "coordinator", "scientist", "doctor", "asha", "jphn", "mo", "dso", "ward", "medcol")
RUN_NOW = ("admin", "coordinator", "dso", "mo")
RESP_VIEW = ("admin", "coordinator", "scientist", "doctor", "jphn", "mo", "dso")
EDIT_PLAN = ("admin", "mo")
APPROVE = ("mo", "dso")
SITREP_DRAFT = ("admin", "coordinator", "mo", "dso")
TASK_ROLES = ("admin", "coordinator", "asha", "jphn", "mo", "dso", "ward", "lab")
FIELD = ("admin", "asha", "jphn", "mo")
LOG_VIEW = ("admin", "mo", "dso", "coordinator")


def _bad(exc: Exception):
    if isinstance(exc, PermissionError):
        raise HTTPException(403, str(exc))
    raise HTTPException(400, str(exc))


@router.get("/epidemic", include_in_schema=False)
def page():
    return FileResponse(WEB / "epidemic.html")


@router.get("/api/epidemic/meta")
def meta(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    r = p.role
    return {"role": r, "username": p.username, "names": p.pii, "counts": rules.show_counts(r),
            "can": {"run": r in RUN_NOW, "weights": r == "dso", "edit_plan": r in EDIT_PLAN, "approve_mo": r == "mo",
                    "approve_dso": r == "dso", "declare": r == "dso", "close": r in ("mo", "dso"),
                    "sitrep_draft": r in SITREP_DRAFT, "sitrep_approve": r == "dso", "playbook_approve": r in APPROVE,
                    "responses": r in RESP_VIEW, "risk": r in RISK_VIEW, "tasks": r in TASK_ROLES,
                    "followups": r in FIELD, "log": r in LOG_VIEW},
            "diseases": rules.diseases(db), "weights": [{"key": k, "default": d, "label": lab} for k, d, lab in rules.WEIGHTS],
            "outcomes": [{"code": k, "ml": resp.OUTCOME_ML[k]} for k in resp.OUTCOMES], "care": list(resp.CARE),
            "draft_label": drafting.DRAFT_LABEL}


# ------------------------------------------------------------------ 1. threat ranking

@router.get("/api/epidemic/risk")
def risk(week: date | None = None, level: str | None = None, p: Principal = Depends(require(*RISK_VIEW)),
         db: Session = Depends(get_db)):
    ws = week or rules.latest_week(db)
    if not ws:
        return {"week_start": None, "rows": [], "counts": rules.show_counts(p.role)}
    scope = rules.Scope(db, p)
    labels = {}
    rows = []
    q = db.query(EpiRisk).filter(EpiRisk.week_start == ws)
    if level:
        q = q.filter(EpiRisk.level.in_(level.split(",")))
    for r in q.all():
        if not scope.sees(r.unit_key, r.site_code, r.ward_id):
            continue
        if r.unit_key not in labels:
            labels[r.unit_key] = rules.unit_label(db, r.unit_key)
        rows.append(rules.risk_view(db, r, p.role, labels[r.unit_key]))
    order = {"high": 0, "watch": 1, "low": 2}
    rows.sort(key=lambda x: (order[x["level"]], -(x.get("score") or 0), x["unit_label"], x["disease"]))
    run = db.query(rules.EpiRun).filter(rules.EpiRun.week_start == ws).order_by(rules.EpiRun.id.desc()).first()
    return {"week_start": ws.isoformat(), "counts": rules.show_counts(p.role), "rows": rows,
            "run": {"id": run.id, "at": run.at.isoformat(), "by": run.by, "trigger": run.trigger} if run else None,
            "note": "Rules-based ranking from verified cases, water results, rain and season. Advice, not a decision."}


@router.post("/api/epidemic/risk/run")
def run_now(p: Principal = Depends(require(*RUN_NOW)), db: Session = Depends(get_db)):
    resp.load_playbooks(db)
    out = rules.run_ranking(db, by=p.username, trigger="manual")
    out["responses_from_risk"] = resp.risk_responses(db)
    return out


@router.get("/api/epidemic/settings")
def get_settings(p: Principal = Depends(require(*RUN_NOW, "scientist")), db: Session = Depends(get_db)):
    w = rules.weights(db)
    logs = (db.query(EpiLog).filter(EpiLog.entity == "setting").order_by(EpiLog.id.desc()).limit(20).all())
    return {"weights": [{"key": k, "value": w[k], "default": d, "label": lab} for k, d, lab in rules.WEIGHTS],
            "diseases": rules.diseases(db),
            "history": [{"at": x.at.isoformat(), "by": x.username, "action": x.action, "detail": x.detail} for x in logs]}


class Weights(BaseModel):
    values: dict[str, float]


@router.put("/api/epidemic/settings/weights")
def put_weights(body: Weights, p: Principal = Depends(require("dso")), db: Session = Depends(get_db)):
    try:
        return {"changed": rules.set_weights(db, body.values, p.username, p.role)}
    except (KeyError, ValueError) as exc:
        raise HTTPException(400, f"Not accepted: {exc}")


class Diseases(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=20)


@router.put("/api/epidemic/settings/diseases")
def put_diseases(body: Diseases, p: Principal = Depends(require("dso")), db: Session = Depends(get_db)):
    try:
        rules.set_diseases(db, body.codes, p.username, p.role)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return rules.diseases(db)


# ------------------------------------------------------------------ 2-3. responses

def _response(db, rid, p) -> EpiResponse:
    r = db.get(EpiResponse, rid)
    if not r or not rules.Scope(db, p).sees(r.unit_key, r.site_code, r.ward_id):
        raise HTTPException(404, "No such response.")
    return r


@router.get("/api/epidemic/responses")
def responses(status: str | None = None, p: Principal = Depends(require(*RESP_VIEW)), db: Session = Depends(get_db)):
    q = db.query(EpiResponse)
    if status:
        q = q.filter(EpiResponse.status.in_(status.split(",")))
    scope = rules.Scope(db, p)
    out = []
    for r in q.order_by(EpiResponse.status == "closed", EpiResponse.id.desc()).limit(200):
        if scope.sees(r.unit_key, r.site_code, r.ward_id):
            v = resp.response_view(db, r, p)
            out.append({k: v[k] for k in ("id", "title", "unit_label", "disease", "status", "label", "dso_level",
                                          "needs", "outbreak_declared", "triggered_at", "hours_to_approval",
                                          "alert_ids", "trigger_kind")})
    return out


@router.post("/api/epidemic/responses/sync")
def sync_responses(p: Principal = Depends(require(*RUN_NOW)), db: Session = Depends(get_db)):
    resp.load_playbooks(db)
    return {"alerts": resp.ingest_alerts(db), "risk": resp.risk_responses(db)}


@router.get("/api/epidemic/responses/{rid}")
def response(rid: int, p: Principal = Depends(require(*RESP_VIEW)), db: Session = Depends(get_db)):
    return resp.response_view(db, _response(db, rid, p), p)


class PlanEdit(BaseModel):
    actions: list[dict] | None = None
    households: list[dict] | None = None
    sources: list[dict] | None = None
    stock: list[dict] | None = None
    advisory: dict | None = None
    notes: str | None = Field(default=None, max_length=2000)


@router.put("/api/epidemic/responses/{rid}/plan")
def edit(rid: int, body: PlanEdit, p: Principal = Depends(require(*EDIT_PLAN)), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    try:
        diff = resp.edit_plan(db, r, {k: v for k, v in body.model_dump().items() if v is not None}, p)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"diff": diff, "status": r.status}


@router.post("/api/epidemic/responses/{rid}/approve")
def approve(rid: int, p: Principal = Depends(require(*APPROVE)), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    try:
        status = resp.approve(db, r, p)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"status": status, "needs": resp._needs(r)}


class Note(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/api/epidemic/responses/{rid}/declare")
def declare(rid: int, body: Note, p: Principal = Depends(require(*APPROVE, "admin")), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    try:
        resp.declare_outbreak(db, r, p, body.note)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"ok": True}


@router.post("/api/epidemic/responses/{rid}/close")
def close(rid: int, body: Note, p: Principal = Depends(require(*APPROVE)), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    try:
        resp.close_response(db, r, p, body.note or "")
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"ok": True}


@router.get("/api/epidemic/responses/{rid}/project-hub.json")
def hub(rid: int, p: Principal = Depends(require("admin", "coordinator", "mo", "dso")), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    if r.status not in ("approved", "closed"):
        raise HTTPException(409, "The Project Hub checklist is produced when the plan is approved.")
    data = (r.hub_export or {}).get("checklist") or resp.project_hub_checklist(db, r)
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="epidemic-response-{r.id}.json"'})


# ------------------------------------------------------------------ 6. situation reports

class SitrepNew(BaseModel):
    kind: str = Field(pattern="^(48h|closure)$")


@router.post("/api/epidemic/responses/{rid}/sitreps")
def new_sitrep(rid: int, body: SitrepNew, p: Principal = Depends(require(*SITREP_DRAFT)), db: Session = Depends(get_db)):
    r = _response(db, rid, p)
    s = resp.draft_sitrep(db, r, body.kind, by=p.username)
    return {"id": s.id, "status": s.status}


def _sitrep(db, sid, p) -> EpiSitrep:
    s = db.get(EpiSitrep, sid)
    if not s:
        raise HTTPException(404, "No such report.")
    _response(db, s.response_id, p)
    return s


@router.get("/api/epidemic/sitreps/{sid:int}")
def get_sitrep(sid: int, p: Principal = Depends(require(*RESP_VIEW)), db: Session = Depends(get_db)):
    s = _sitrep(db, sid, p)
    return {"id": s.id, "response_id": s.response_id, "kind": s.kind, "status": s.status, "markdown": s.markdown,
            "html": drafting.markdown_to_html(s.markdown, f"Situation report {s.kind}"),
            "drafted_by": s.drafted_by, "drafted_at": s.drafted_at.isoformat(), "edited_by": s.edited_by,
            "approved_by": s.approved_by, "approved_at": s.approved_at.isoformat() if s.approved_at else None}


@router.get("/api/epidemic/sitreps/{sid}.html", response_class=HTMLResponse)
def sitrep_html(sid: int, p: Principal = Depends(require(*RESP_VIEW)), db: Session = Depends(get_db)):
    s = _sitrep(db, sid, p)
    return HTMLResponse(drafting.markdown_to_html(s.markdown, f"Situation report {s.kind}"))


@router.get("/api/epidemic/sitreps/{sid}.md")
def sitrep_md(sid: int, p: Principal = Depends(require(*RESP_VIEW)), db: Session = Depends(get_db)):
    s = _sitrep(db, sid, p)
    return HTMLResponse(s.markdown, media_type="text/markdown",
                        headers={"Content-Disposition": f'attachment; filename="sitrep-{s.id}-{s.kind}.md"'})


class SitrepEdit(BaseModel):
    markdown: str = Field(min_length=20, max_length=50000)


@router.put("/api/epidemic/sitreps/{sid}")
def put_sitrep(sid: int, body: SitrepEdit, p: Principal = Depends(require(*SITREP_DRAFT)), db: Session = Depends(get_db)):
    s = _sitrep(db, sid, p)
    try:
        drafting.check_context({"markdown": body.markdown})
        resp.edit_sitrep(db, s, body.markdown, p)
    except drafting.UnsafeContext:
        raise HTTPException(400, "Situation reports carry ward-level counts only: remove household codes, phone "
                                 "numbers or person ids.")
    except ValueError as exc:
        _bad(exc)
    return {"ok": True}


@router.post("/api/epidemic/sitreps/{sid}/approve")
def approve_sitrep(sid: int, p: Principal = Depends(require("dso")), db: Session = Depends(get_db)):
    s = _sitrep(db, sid, p)
    try:
        resp.approve_sitrep(db, s, p)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"ok": True}


# ------------------------------------------------------------------ 4-5. tasks and follow-ups

@router.get("/api/epidemic/tasks")
def tasks(kind: str | None = None, status: str | None = "open", response_id: int | None = None,
          p: Principal = Depends(require(*TASK_ROLES)), db: Session = Depends(get_db)):
    return resp.list_tasks(db, p, kind=kind, status=status or None, response_id=response_id)


def _task(db, tid, p) -> EpiTask:
    t = db.get(EpiTask, tid)
    if not t or not resp.can_act(db, t, p):
        raise HTTPException(404, "No such task in your area.")
    return t


class TaskUpdate(BaseModel):
    status: str = Field(pattern="^(done|not_done|open)$")
    notes: str | None = Field(default=None, max_length=500)


@router.post("/api/epidemic/tasks/{tid}")
def update_task(tid: int, body: TaskUpdate, p: Principal = Depends(require(*TASK_ROLES)), db: Session = Depends(get_db)):
    t = _task(db, tid, p)
    try:
        resp.update_task(db, t, p, body.status, body.notes)
    except ValueError as exc:
        _bad(exc)
    return {"ok": True}


@router.get("/api/epidemic/followups/due")
def followups_due(days_ahead: int = Query(1, ge=0, le=30), p: Principal = Depends(require(*FIELD)),
                  db: Session = Depends(get_db)):
    resp.sync_followups(db)
    today = date.today()
    rows = resp.list_tasks(db, p, kind="followup,verify", status="open")
    for r in rows:
        r["due_now"] = bool(r["due"] and r["due"] <= (today + timedelta(days=days_ahead)).isoformat())
    rows.sort(key=lambda r: (not (r.get("danger") and r["kind"] == "verify"), not r["due_now"], r["kind"] != "verify",
                             r["due"] or "", r["id"]))
    return {"today": today.isoformat(), "due_now": sum(1 for r in rows if r["due_now"]), "rows": rows}


class FollowUp(BaseModel):
    outcome: str
    days_ill: int | None = Field(default=None, ge=0, le=200)
    work_days: int | None = Field(default=None, ge=0, le=200)
    school_days: int | None = Field(default=None, ge=0, le=200)
    care: str | None = None
    notes: str | None = Field(default=None, max_length=500)


@router.post("/api/epidemic/followups/{tid}")
def record_followup(tid: int, body: FollowUp, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    t = _task(db, tid, p)
    try:
        extra = resp.record_followup(db, t, p, body.outcome, body.days_ill, body.work_days, body.school_days,
                                     body.care, body.notes)
    except ValueError as exc:
        _bad(exc)
    return {"ok": True, **extra}


class Verify(BaseModel):
    outcome: str = Field(pattern="^(confirmed|not_case|unreachable)$")
    note: str | None = Field(default=None, max_length=400)


@router.post("/api/epidemic/verify/{tid}")
def verify(tid: int, body: Verify, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    t = _task(db, tid, p)
    try:
        resp.complete_verify(db, t, p, body.outcome, body.note)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"ok": True}


class VerifyBatch(Verify):
    task_ids: list[int] = Field(min_length=2, max_length=50)


@router.post("/api/epidemic/verify-batch")
def verify_batch(body: VerifyBatch, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    """"Verify all for this household": the same choices as a single verification, for every open verification task
    of one household from the same report or visit. Same role and area checks as /verify/{id} for each task; each
    task is audited on its own."""
    tasks = [_task(db, tid, p) for tid in body.task_ids]
    try:
        out = resp.complete_verify_batch(db, tasks, p, body.outcome, body.note)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return {"ok": True, **out}


def _code(code: str, db: Session | None = None, p: Principal | None = None) -> str:
    """Compact household code; with db and p, also 403 when the household is outside the user's sites or (for an
    ASHA on the roster) outside her wards, the same rule as the staff household page."""
    from .households import resolve_code
    c, kind = resolve_code(code)
    if kind == "invalid":
        raise HTTPException(404, "Not a household code.")
    if db is not None and p is not None:
        from .models import Household
        from .onboarding_scope import require_ward
        hh = db.get(Household, c)
        if hh is not None:
            if hh.site_code and not p.can_see_site(hh.site_code):
                raise HTTPException(403, "This household is outside your sites.")
            require_ward(db, p, hh)
    return c


@router.get("/api/epidemic/hh/{code}/tasks")
def household_tasks(code: str, p: Principal = Depends(require(*FIELD)), db: Session = Depends(get_db)):
    """For the staff scan page: open verification, follow-up and visit tasks for this household."""
    c = _code(code, db, p)
    resp.sync_followups(db)
    return {"hh_id": c, "rows": resp.list_tasks(db, p, hh_id=c, status="open")}


class HouseholdFollowUp(FollowUp):
    task_id: int | None = None


@router.post("/api/epidemic/hh/{code}/followup")
def household_followup(code: str, body: HouseholdFollowUp, p: Principal = Depends(require(*FIELD)),
                       db: Session = Depends(get_db)):
    """Record a follow-up by scanning the house QR: the given task, or the earliest open follow-up of the house."""
    c = _code(code, db, p)
    if body.task_id:
        t = _task(db, body.task_id, p)
        if t.hh_id != c:
            raise HTTPException(400, "That task belongs to another household.")
    else:
        t = next((db.get(EpiTask, r["id"]) for r in resp.list_tasks(db, p, kind="followup", hh_id=c)), None)
        if t is None:
            raise HTTPException(404, "No follow-up is due for this household.")
    try:
        extra = resp.record_followup(db, t, p, body.outcome, body.days_ill, body.work_days, body.school_days,
                                     body.care, body.notes)
    except ValueError as exc:
        _bad(exc)
    return {"ok": True, "task_id": t.id, **extra}


# ------------------------------------------------------------------ 8. playbooks

@router.get("/api/epidemic/playbooks")
def playbooks(p: Principal = Depends(require(*RESP_VIEW, "asha")), db: Session = Depends(get_db)):
    resp.load_playbooks(db)
    rows = db.query(EpiPlaybook).order_by(EpiPlaybook.key, EpiPlaybook.version.desc()).all()
    return [resp.playbook_view(pb) for pb in rows]


@router.post("/api/epidemic/playbooks/{pid}/approve")
def approve_playbook(pid: int, p: Principal = Depends(require(*APPROVE)), db: Session = Depends(get_db)):
    pb = db.get(EpiPlaybook, pid)
    if not pb:
        raise HTTPException(404, "No such playbook version.")
    try:
        resp.approve_playbook(db, pb, p)
    except (ValueError, PermissionError) as exc:
        _bad(exc)
    return resp.playbook_view(pb)


# ------------------------------------------------------------------ log, jobs, public level

@router.get("/api/epidemic/log")
def get_log(entity: str | None = None, entity_id: int | None = None, limit: int = Query(200, le=2000),
            p: Principal = Depends(require(*LOG_VIEW)), db: Session = Depends(get_db)):
    q = db.query(EpiLog)
    if entity:
        q = q.filter(EpiLog.entity == entity)
    if entity_id is not None:
        q = q.filter(EpiLog.entity_id == entity_id)
    return [{"id": x.id, "at": x.at.isoformat(), "username": x.username, "role": x.role, "entity": x.entity,
             "entity_id": x.entity_id, "action": x.action, "detail": x.detail}
            for x in q.order_by(EpiLog.id.desc()).limit(limit)]


@router.post("/api/epidemic/jobs/run")
def run_jobs(p: Principal = Depends(require(*RUN_NOW)), db: Session = Depends(get_db)):
    out = jobs.run_all(db, by=p.username)
    return {k: v for k, v in out.items()}


@router.get("/api/public/epidemic/ward/{ward_id}")
def public_ward(ward_id: int, _l=Depends(limited_path("read", "ward_id")), db: Session = Depends(get_db)):
    """Public: the ward's highest level this week and plain advice. Never counts, scores or reasons (rate-limited
    with the same buckets as the household QR page)."""
    ws = rules.latest_week(db)
    rows = db.query(EpiRisk).filter(EpiRisk.week_start == ws, EpiRisk.ward_id == ward_id).all() if ws else []
    order = {"high": 2, "watch": 1, "low": 0}
    top = [rules.risk_view(db, r, "public") for r in rows if r.level != "low"]
    top.sort(key=lambda x: -order[x["level"]])
    level = top[0]["level"] if top else "low"
    return {"ward_id": ward_id, "week_start": ws.isoformat() if ws else None, "level": level,
            "level_ml": rules.LEVEL_ML[level],
            "advice": [{"disease_en": x["disease_en"], "disease_ml": x["disease_ml"], "level": x["level"],
                        "advice_en": x["advice_en"], "advice_ml": x["advice_ml"]} for x in top[:3]]}
