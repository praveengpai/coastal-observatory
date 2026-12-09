"""X10 capacity building academy: courses, modules, enrolment, attendance, quiz, completion, certificate code."""
import html
import secrets
from datetime import date, datetime

from sqlalchemy.orm import Session

from . import config
from .knowledge_tables import (W2AcademyAttempt, W2AcademyAttendance, W2AcademyCourse, W2AcademyEnrolment,
                               W2AcademyModule, W2AcademyQuestion, W2AcademySession)

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O/1/I

DRAFT_NOTE = "DRAFT FOR REVIEW: outline content, to be checked by the Observatory team and partners before use."

SEED = [
    {"code": "ASHA-OH-QR", "audience": "asha", "title_en": "ASHA One Health reporting via QR",
     "title_ml": "QR വഴി ആശാ വൺ ഹെൽത്ത് റിപ്പോർട്ടിംഗ്",
     "summary": "How an ASHA uses the household QR sticker to report illness, animal events and water problems.",
     "modules": [
         ("What One Health means in my ward", "## What One Health means\n- People, animals and water share the same risks.\n- Why a sick animal or a dirty well matters to my ward.\n\n*" + DRAFT_NOTE + "*"),
         ("Scanning the household QR", "## Scanning the QR\n1. Open the camera and scan the sticker.\n2. Choose Report illness, Animal event or Water.\n3. What to do when a household has no sticker.\n\n*" + DRAFT_NOTE + "*"),
         ("What to report and when", "## What to report\n- Fever for 3 days or more, diarrhoea clusters, dog bites.\n- Dead birds or fish.\n- Danger signs go to the PHC first, then the form.\n\n*" + DRAFT_NOTE + "*"),
         ("Privacy and consent", "## Privacy\n- Names stay with the health system.\n- Never post household details in WhatsApp groups.\n\n*" + DRAFT_NOTE + "*")],
     "questions": [
         ("What do you do first when a patient shows danger signs?", ["Fill the form", "Send to the PHC", "Wait a day"], 1),
         ("Where may household names be shared?", ["Public WhatsApp group", "Only inside the health system", "On the QR sticker"], 1),
         ("Which is a reason to report an animal event?", ["Dead birds in a ward", "A healthy dog", "A new pet"], 0)]},
    {"code": "LARVAL-SURVEY", "audience": "ward_member", "title_en": "Larval survey basics",
     "title_ml": "ലാർവ സർവേ അടിസ്ഥാനങ്ങൾ",
     "summary": "Checking containers for mosquito larvae and recording house, container and Breteau indices.",
     "modules": [
         ("Mosquito life cycle", "## Life cycle\nEgg, larva, pupa, adult: about 7 to 10 days in warm water.\n\n*" + DRAFT_NOTE + "*"),
         ("Inspecting a household", "## What to check\nIndoor and outdoor containers, tyres, sunshades, plant trays, overhead tanks.\n\n*" + DRAFT_NOTE + "*"),
         ("Recording the survey", "## Recording\nHouses inspected, houses positive, containers inspected, containers positive. Record in the vector module.\n\n*" + DRAFT_NOTE + "*"),
         ("Source reduction", "## Action\nEmpty, scrub, cover, dry. Tell the household what you found.\n\n*" + DRAFT_NOTE + "*")],
     "questions": [
         ("How long can larvae take to become adults in warm water?", ["1 day", "7 to 10 days", "30 days"], 1),
         ("Best action for a positive flower-pot tray?", ["Ignore it", "Empty, scrub and dry it weekly", "Add more water"], 1),
         ("What do you record per house?", ["Containers inspected and positive", "Family income", "Phone model"], 0)]},
    {"code": "WATER-SAMPLING", "audience": "student", "title_en": "Water sampling with Aquadip and NIO",
     "title_ml": "അക്വാഡിപ്പും NIO ബോട്ടിലും ഉപയോഗിച്ച് ജല സാമ്പിൾ",
     "summary": "Taking a household drinking water sample: Aquadip strip test and a labelled NIO bottle.",
     "modules": [
         ("Before you sample", "## Preparation\nWash hands, check the bottle is sealed, scan the household QR and the bottle label.\n\n*" + DRAFT_NOTE + "*"),
         ("Aquadip test", "## Aquadip\nFollow the kit leaflet: dip, wait, read, photograph the result.\n\n*" + DRAFT_NOTE + "*"),
         ("NIO bottle collection", "## NIO bottle\nRinse with the water, fill, cap, label, keep cool, hand over the same day.\n\n*" + DRAFT_NOTE + "*"),
         ("Recording and hand-over", "## Hand-over\nLink the bottle to the household, record time, sign the chain of custody.\n\n*" + DRAFT_NOTE + "*")],
     "questions": [
         ("What must you link before leaving the house?", ["Bottle to household QR", "Bottle to your phone", "Nothing"], 0),
         ("How should the sample be kept?", ["In the sun", "Cool and handed over the same day", "In a drawer for a week"], 1),
         ("What do you do with the Aquadip result?", ["Photograph and record it", "Throw it away", "Post it online"], 0)]},
]


def seed_courses(db: Session) -> int:
    """Seed the three starter courses (draft outline content); idempotent."""
    n = 0
    for c in SEED:
        if db.query(W2AcademyCourse).filter_by(code=c["code"]).first():
            continue
        course = W2AcademyCourse(code=c["code"], title_en=c["title_en"], title_ml=c["title_ml"], audience=c["audience"],
                                 summary=c["summary"], status="draft", content_draft=True)
        db.add(course)
        db.flush()
        for i, (t, md) in enumerate(c["modules"], 1):
            db.add(W2AcademyModule(course_id=course.id, position=i, title_en=t, content_md=md))
        for i, (q, opts, a) in enumerate(c["questions"], 1):
            db.add(W2AcademyQuestion(course_id=course.id, position=i, text_en=q, options=opts, answer=a))
        n += 1
    db.flush()
    return n


def new_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(10))
        if db.query(W2AcademyEnrolment).filter_by(cert_code=code).first() is None:
            return code


def enrol(db: Session, course: W2AcademyCourse, *, name: str, phone: str = "", group: str | None = None,
          ward_id: int | None = None, consent_name: bool = False) -> W2AcademyEnrolment:
    name = (name or "").strip()
    if not name:
        raise ValueError("Participant name is needed.")
    if db.query(W2AcademyEnrolment).filter_by(course_id=course.id, name=name, phone=phone or "").first():
        raise ValueError("This participant is already enrolled.")
    e = W2AcademyEnrolment(course_id=course.id, name=name, phone=phone or "", group=group, ward_id=ward_id,
                           consent_name=bool(consent_name))
    db.add(e)
    db.flush()
    return e


def mark_attendance(db: Session, session: W2AcademySession, enrolment_ids: list[int]) -> int:
    n = 0
    for eid in enrolment_ids:
        e = db.get(W2AcademyEnrolment, eid)
        if e is None or e.course_id != session.course_id:
            continue
        if db.query(W2AcademyAttendance).filter_by(session_id=session.id, enrolment_id=eid).first() is None:
            db.add(W2AcademyAttendance(session_id=session.id, enrolment_id=eid))
            n += 1
    db.flush()
    return n


def attended(db: Session, e: W2AcademyEnrolment) -> int:
    ids = [s.id for s in db.query(W2AcademySession).filter_by(course_id=e.course_id)]
    if not ids:
        return 0
    return db.query(W2AcademyAttendance).filter(W2AcademyAttendance.enrolment_id == e.id,
                                                W2AcademyAttendance.session_id.in_(ids)).count()


def score_quiz(db: Session, course: W2AcademyCourse, answers: dict) -> tuple[int, int, int]:
    """answers: {question_id: chosen index}. Returns (correct, total, percent)."""
    qs = db.query(W2AcademyQuestion).filter_by(course_id=course.id).all()
    ok = sum(1 for q in qs if answers.get(str(q.id), answers.get(q.id)) == q.answer)
    total = len(qs)
    return ok, total, (round(100 * ok / total) if total else 0)


def submit_quiz(db: Session, e: W2AcademyEnrolment, answers: dict, today: date | None = None) -> dict:
    course = db.get(W2AcademyCourse, e.course_id)
    ok, total, pct = score_quiz(db, course, answers)
    if total == 0:
        raise ValueError("This course has no quiz yet.")
    passed = pct >= course.pass_mark
    db.add(W2AcademyAttempt(enrolment_id=e.id, score_pct=pct, correct=ok, total=total, passed=passed))
    e.best_score = max(e.best_score or 0, pct)
    e.passed = e.passed or passed
    done = try_complete(db, e, today)
    return {"correct": ok, "total": total, "score_pct": pct, "pass_mark": course.pass_mark, "passed": passed,
            "completed": done, "cert_code": e.cert_code}


def try_complete(db: Session, e: W2AcademyEnrolment, today: date | None = None) -> bool:
    """Completion = quiz passed and enough sessions attended. Issues the certificate code once."""
    course = db.get(W2AcademyCourse, e.course_id)
    if e.status == "dropped":
        return False
    if e.passed and attended(db, e) >= course.min_sessions:
        if e.status != "completed":
            e.status, e.completed_on = "completed", today or date.today()
        if not e.cert_code:
            e.cert_code = new_code(db)
        return True
    return False


def participant_label(e: W2AcademyEnrolment, pii: bool) -> str:
    return e.name if pii else f"P-{e.id}"


def verification(db: Session, code: str) -> dict | None:
    """Public verification: course and date always; the name only if the participant consented."""
    e = db.query(W2AcademyEnrolment).filter_by(cert_code=(code or "").strip().upper()).first()
    if e is None or e.status != "completed":
        return None
    c = db.get(W2AcademyCourse, e.course_id)
    return {"valid": True, "course": c.title_en, "course_code": c.code, "completed_on": e.completed_on.isoformat(),
            "name": e.name if e.consent_name else None, "content_draft": c.content_draft,
            "issuer": config.load("knowledge").get("academy", {}).get("certificate_issuer")}


def _page(title: str, body: str) -> str:
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>"
            "body{font-family:system-ui,sans-serif;margin:0;padding:24px;color:#1a2433}"
            ".cert{max-width:760px;margin:0 auto;border:6px double #0E8A7E;padding:40px;text-align:center}"
            ".cert h1{margin:0 0 8px;font-size:30px}.big{font-size:26px;margin:18px 0;border-bottom:1px solid #999;display:inline-block;min-width:60%}"
            ".small{font-size:13px;color:#555}.ok{color:#0E8A7E;font-weight:700}.bad{color:#b3261e;font-weight:700}"
            "@media print{.noprint{display:none}body{padding:0}}</style></head><body>" + body + "</body></html>")


def certificate_html(db: Session, code: str, base_url: str = "") -> str | None:
    v = verification(db, code)
    if v is None:
        return None
    esc = html.escape
    name = esc(v["name"]) if v["name"] else "&nbsp;"
    draft = ("<p class=\"small\">Course content is a draft under review.</p>" if v["content_draft"] else "")
    note = "" if v["name"] else "<p class=\"small noprint\">Participant has not agreed to show their name online; write it above.</p>"
    body = ("<div class=\"cert\"><h1>Certificate of completion</h1><p>സർട്ടിഫിക്കറ്റ്</p>"
            "<p>This is to certify that</p>"
            f"<div class=\"big\">{name}</div>"
            f"<p>has completed the course<br><strong>{esc(v['course'])}</strong></p>"
            f"<p>on {esc(v['completed_on'])}</p>"
            f"<p class=\"small\">Issued by {esc(v['issuer'] or 'Kerala Coastal One Health Observatory')}</p>{draft}"
            f"<p class=\"small\">Verification code <strong>{esc(code.upper())}</strong><br>"
            f"Check at {esc(base_url)}/oh/academy/verify/{esc(code.upper())}</p>{note}"
            "<p class=\"noprint small\">Print this page (Ctrl+P / Cmd+P).</p></div>")
    return _page("Certificate " + code.upper(), body)


def verify_html(db: Session, code: str) -> tuple[str, int]:
    esc = html.escape
    v = verification(db, code)
    if v is None:
        return _page("Certificate check", "<div class=\"cert\"><h1>Certificate check</h1>"
                     "<p class=\"bad\">No completed certificate matches this code.</p>"
                     "<p class=\"small\">Check the code and try again.</p></div>"), 404
    who = f"<p class=\"big\">{esc(v['name'])}</p>" if v["name"] else "<p class=\"small\">Name withheld (participant did not consent to show it).</p>"
    return _page("Certificate check", "<div class=\"cert\"><h1>Certificate check</h1><p class=\"ok\">Valid certificate</p>"
                 f"{who}<p><strong>{esc(v['course'])}</strong></p><p>Completed on {esc(v['completed_on'])}</p>"
                 + ("<p class=\"small\">Course content is a draft under review.</p>" if v["content_draft"] else "")
                 + "</div>"), 200


def course_progress(db: Session, c: W2AcademyCourse) -> dict:
    es = db.query(W2AcademyEnrolment).filter_by(course_id=c.id).all()
    return {"enrolled": len(es), "completed": sum(1 for e in es if e.status == "completed"),
            "passed": sum(1 for e in es if e.passed)}


def run_jobs(db: Session) -> dict:
    """Idempotent: seed starter courses and issue certificates to anyone who now meets the completion rule."""
    seeded = seed_courses(db)
    issued = 0
    for e in db.query(W2AcademyEnrolment).filter_by(status="enrolled", passed=True):
        if try_complete(db, e):
            issued += 1
    db.flush()
    return {"courses_seeded": seeded, "certificates_issued": issued}
