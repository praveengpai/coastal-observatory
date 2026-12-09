"""X10 capacity building academy (Wave 2).

  GET  /oh/academy                                   page
  GET  /oh/academy/verify/{code}                     PUBLIC certificate check (name only if the participant consented)
  GET  /oh/academy/certificate/{code}                PUBLIC printable certificate page (name only if consented)
  GET  /api/w2/academy/courses                       courses with progress (any signed-in role)
  GET  /api/w2/academy/courses/{id}                  modules (markdown) and quiz questions without answers
  POST /api/w2/academy/courses                       new course (admin, coordinator, scientist)
  POST /api/w2/academy/courses/{id}/modules          add / replace a module (same roles)
  POST /api/w2/academy/courses/{id}/questions        add a quiz question (same roles)
  GET/POST /api/w2/academy/courses/{id}/enrolments   list (names to PII roles only) / enrol (trainer roles)
  POST /api/w2/academy/courses/{id}/sessions         record a session; POST /api/w2/academy/sessions/{id}/attendance
  POST /api/w2/academy/enrolments/{id}/quiz          submit answers {question_id: option index}; completes + issues code
  POST /api/w2/academy/enrolments/{id}/complete      re-check completion rule
"""
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from .db import get_db
from .onehealth import catalogue
from .security import PII_ROLES, Principal, current_user, require
from .wave2 import academy, knowledge_tables  # noqa: F401 (creates tables)
from .wave2.knowledge_tables import (W2AcademyCourse, W2AcademyEnrolment, W2AcademyModule,
                                     W2AcademyQuestion, W2AcademySession)

router = APIRouter(tags=["w2-academy"])
WEB = Path(__file__).resolve().parent.parent / "web"
AUTHOR = ("admin", "coordinator", "scientist")
TRAINER = ("admin", "coordinator", "scientist", "doctor", "mo", "dso", "vet", "medcol")
catalogue.set_href("X10", "/oh/academy")


def _course(db: Session, cid: int) -> W2AcademyCourse:
    c = db.get(W2AcademyCourse, cid)
    if c is None:
        raise HTTPException(404, "No such course.")
    return c


def _enrol(db: Session, eid: int) -> W2AcademyEnrolment:
    e = db.get(W2AcademyEnrolment, eid)
    if e is None:
        raise HTTPException(404, "No such enrolment.")
    return e


def _c(c: W2AcademyCourse, db: Session) -> dict:
    return {"id": c.id, "code": c.code, "title_en": c.title_en, "title_ml": c.title_ml, "audience": c.audience,
            "summary": c.summary, "pass_mark": c.pass_mark, "min_sessions": c.min_sessions, "status": c.status,
            "content_draft": c.content_draft, "draft_note": academy.DRAFT_NOTE if c.content_draft else None,
            **academy.course_progress(db, c)}


@router.get("/oh/academy", include_in_schema=False)
def academy_page():
    return FileResponse(WEB / "oh_academy.html", headers={"Cache-Control": "no-store"})


@router.get("/oh/academy/verify/{code}", include_in_schema=False)
def verify_page(code: str, db: Session = Depends(get_db)):
    body, status = academy.verify_html(db, code)
    return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/oh/academy/certificate/{code}", include_in_schema=False)
def certificate_page(code: str, request: Request, db: Session = Depends(get_db)):
    body = academy.certificate_html(db, code, str(request.base_url).rstrip("/"))
    if body is None:
        return HTMLResponse(academy.verify_html(db, code)[0], status_code=404)
    return HTMLResponse(body, headers={"Cache-Control": "no-store"})


@router.get("/api/w2/academy/courses")
def courses(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    if db.query(W2AcademyCourse).count() == 0:
        academy.seed_courses(db)
        db.commit()
    return [_c(c, db) for c in db.query(W2AcademyCourse).filter_by(active=True).order_by(W2AcademyCourse.id)]


@router.get("/api/w2/academy/courses/{cid}")
def course_detail(cid: int, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    c = _course(db, cid)
    mods = db.query(W2AcademyModule).filter_by(course_id=cid).order_by(W2AcademyModule.position)
    qs = db.query(W2AcademyQuestion).filter_by(course_id=cid).order_by(W2AcademyQuestion.position)
    return {**_c(c, db),
            "modules": [{"id": m.id, "position": m.position, "title_en": m.title_en, "title_ml": m.title_ml,
                         "content_md": m.content_md} for m in mods],
            "questions": [{"id": q.id, "text_en": q.text_en, "options": q.options} for q in qs]}


@router.post("/api/w2/academy/courses")
def new_course(body: dict = Body(...), p: Principal = Depends(require(*AUTHOR)), db: Session = Depends(get_db)):
    if not body.get("code") or not body.get("title_en"):
        raise HTTPException(400, "code and title_en are needed.")
    if db.query(W2AcademyCourse).filter_by(code=body["code"]).first():
        raise HTTPException(409, "Course code already exists.")
    c = W2AcademyCourse(code=body["code"], title_en=body["title_en"], title_ml=body.get("title_ml"),
                        audience=body.get("audience", "asha"), summary=body.get("summary"),
                        pass_mark=int(body.get("pass_mark", 70)), min_sessions=int(body.get("min_sessions", 1)))
    db.add(c)
    db.commit()
    return _c(c, db)


@router.post("/api/w2/academy/courses/{cid}/modules")
def put_module(cid: int, body: dict = Body(...), p: Principal = Depends(require(*AUTHOR)), db: Session = Depends(get_db)):
    _course(db, cid)
    pos = int(body.get("position") or db.query(W2AcademyModule).filter_by(course_id=cid).count() + 1)
    m = db.query(W2AcademyModule).filter_by(course_id=cid, position=pos).first() or W2AcademyModule(course_id=cid, position=pos)
    m.title_en, m.title_ml, m.content_md = body.get("title_en", ""), body.get("title_ml"), body.get("content_md", "")
    if not m.title_en:
        raise HTTPException(400, "title_en is needed.")
    db.add(m)
    db.commit()
    return {"id": m.id, "position": pos}


@router.post("/api/w2/academy/courses/{cid}/questions")
def add_question(cid: int, body: dict = Body(...), p: Principal = Depends(require(*AUTHOR)), db: Session = Depends(get_db)):
    _course(db, cid)
    opts = body.get("options") or []
    ans = body.get("answer")
    if len(opts) < 2 or not isinstance(ans, int) or not 0 <= ans < len(opts) or not body.get("text_en"):
        raise HTTPException(400, "A question needs text_en, 2 or more options and an answer index.")
    q = W2AcademyQuestion(course_id=cid, text_en=body["text_en"], options=opts, answer=ans,
                          position=db.query(W2AcademyQuestion).filter_by(course_id=cid).count() + 1)
    db.add(q)
    db.commit()
    return {"id": q.id}


@router.get("/api/w2/academy/courses/{cid}/enrolments")
def enrolments(cid: int, p: Principal = Depends(require(*TRAINER, "asha", "ward")), db: Session = Depends(get_db)):
    _course(db, cid)
    pii = p.role in PII_ROLES
    out = []
    for e in db.query(W2AcademyEnrolment).filter_by(course_id=cid).order_by(W2AcademyEnrolment.id):
        out.append({"id": e.id, "participant": academy.participant_label(e, pii), "phone": e.phone if pii else None,
                    "group": e.group, "ward_id": e.ward_id, "consent_name": e.consent_name, "status": e.status,
                    "best_score": e.best_score, "passed": e.passed, "attended": academy.attended(db, e),
                    "completed_on": e.completed_on.isoformat() if e.completed_on else None,
                    "cert_code": e.cert_code if e.status == "completed" else None})
    return out


@router.post("/api/w2/academy/courses/{cid}/enrolments")
def enrol(cid: int, body: dict = Body(...), p: Principal = Depends(require(*TRAINER)), db: Session = Depends(get_db)):
    c = _course(db, cid)
    try:
        e = academy.enrol(db, c, name=body.get("name", ""), phone=body.get("phone", ""), group=body.get("group"),
                          ward_id=body.get("ward_id"), consent_name=bool(body.get("consent_name")))
    except ValueError as err:
        db.rollback()
        raise HTTPException(400, str(err))
    db.commit()
    return {"id": e.id}


@router.post("/api/w2/academy/courses/{cid}/sessions")
def new_session(cid: int, body: dict = Body(...), p: Principal = Depends(require(*TRAINER)), db: Session = Depends(get_db)):
    _course(db, cid)
    s = W2AcademySession(course_id=cid, held_on=date.fromisoformat(body["held_on"]) if body.get("held_on") else date.today(),
                         venue=body.get("venue"), trainer=body.get("trainer"))
    db.add(s)
    db.commit()
    return {"id": s.id}


@router.post("/api/w2/academy/sessions/{sid}/attendance")
def attendance(sid: int, body: dict = Body(...), p: Principal = Depends(require(*TRAINER)), db: Session = Depends(get_db)):
    s = db.get(W2AcademySession, sid)
    if s is None:
        raise HTTPException(404, "No such session.")
    n = academy.mark_attendance(db, s, [int(i) for i in body.get("enrolment_ids", [])])
    for e in db.query(W2AcademyEnrolment).filter_by(course_id=s.course_id, passed=True):
        academy.try_complete(db, e)
    db.commit()
    return {"marked": n}


@router.post("/api/w2/academy/enrolments/{eid}/quiz")
def quiz(eid: int, body: dict = Body(...), p: Principal = Depends(require(*TRAINER)), db: Session = Depends(get_db)):
    e = _enrol(db, eid)
    try:
        res = academy.submit_quiz(db, e, body.get("answers") or {})
    except ValueError as err:
        raise HTTPException(400, str(err))
    db.commit()
    return res


@router.post("/api/w2/academy/enrolments/{eid}/complete")
def complete(eid: int, p: Principal = Depends(require(*TRAINER)), db: Session = Depends(get_db)):
    e = _enrol(db, eid)
    ok = academy.try_complete(db, e)
    db.commit()
    return {"completed": ok, "cert_code": e.cert_code}
