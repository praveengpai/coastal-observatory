"""Household WASH survey (combined form `obs_household_survey`): saving, NIO-format export, NIO de-duplication.

- `save_survey` is called by the ODK ingester (app/sync_odk.py). Idempotent on the ODK instance id.
- `GET /api/export/nio-format.xlsx|.csv` gives CSIR-NIO the full surveys in THEIR column order, with "Sample ID"
  (our bottle code) where they have "Ward name", and one extra column at the end, "Survey status" (complete |
  partial: a house surveyed over several visits). One survey per household (answers merged over its visits). No
  names, phones or household codes leave in this file.
- When NIO's own export is imported and a record carries a bottle that already has a MAGICS full survey, the
  NioRecord is kept but its `match_reason` says "duplicate of MAGICS full survey". Analysis must count the home
  once: use `nio_records_for_analysis()` (or `is_duplicate_of_magics()`), never `db.query(NioRecord)` directly.
"""
import csv
import io
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy.orm import Session

from . import ids, nio_schema
from .db import get_db
from .models import Household, NioRecord, WashSurvey
from .security import Principal, require

router = APIRouter(prefix="/api", tags=["wash-survey"])

EXPORT_ROLES = ("admin", "coordinator", "scientist")
DUPLICATE_MARK = "duplicate of MAGICS full survey"
REASON_MAX = 120                       # NioRecord.match_reason is String(120)


# ------------------------------------------------------------------ saving (called by the ODK ingester)

def save_survey(db: Session, instance_id: str, hh_id: str, f: dict, *, entry_mode: str, form_scope: str,
                collected_on: date | None, collector: str | None, lat, lon, bottles: list[str],
                submitted_at: datetime | None) -> WashSurvey | None:
    """Insert or update the survey of one submission. form_scope addon_only keeps no survey row (the add-on
    answers go to addon_response). Returns the row, or None."""
    row = db.get(WashSurvey, instance_id)
    if form_scope != "full":
        if row is not None:                       # the scope was corrected to add-on only: no NIO answers kept
            db.delete(row)
        return None
    if row is None:
        row = WashSurvey(instance_id=instance_id, created_at=submitted_at or datetime.utcnow())
        db.add(row)
    elif submitted_at:
        row.created_at = submitted_at
    row.hh_id, row.entry_mode, row.form_scope = hh_id, entry_mode, form_scope
    row.collected_on, row.collector = collected_on, (collector or None)
    row.lat, row.lon = (lat, lon) if entry_mode == "on_site" else (None, None)
    row.sample_ids = " ".join(dict.fromkeys(bottles)) or None
    row.data = nio_schema.clean_answers(f)
    db.flush()
    mark_duplicates_for_survey(db, row)
    return row


# ------------------------------------------------------------------ NIO de-duplication

def survey_codes(row: WashSurvey) -> list[str]:
    return (row.sample_ids or "").split()


def magics_full_survey_for(db: Session, code: str | None) -> WashSurvey | None:
    """The MAGICS full survey that covers this bottle, if any."""
    if not code:
        return None
    for row in db.query(WashSurvey).filter(WashSurvey.form_scope == "full", WashSurvey.sample_ids.contains(code)):
        if code in survey_codes(row):
            return row
    return None


def _with_mark(reason: str | None) -> str:
    reason = reason or ""
    if DUPLICATE_MARK in reason:
        return reason
    keep = REASON_MAX - len(DUPLICATE_MARK) - 2
    return (reason[:keep] + "; " if reason else "") + DUPLICATE_MARK


def is_duplicate_of_magics(rec: NioRecord) -> bool:
    return DUPLICATE_MARK in (rec.match_reason or "")


def flag_duplicate(db: Session, rec: NioRecord) -> bool:
    """Mark a NIO record whose bottle already has a MAGICS full survey. The record stays; analysis skips it."""
    if rec.bottle_code and magics_full_survey_for(db, rec.bottle_code) is not None:
        rec.match_reason = _with_mark(rec.match_reason)
        return True
    return False


def mark_duplicates_for_survey(db: Session, row: WashSurvey):
    """A MAGICS survey arrived after NIO's records were imported: flag the records for its bottles."""
    for code in survey_codes(row):
        for rec in db.query(NioRecord).filter(NioRecord.bottle_code == code):
            rec.match_reason = _with_mark(rec.match_reason)


def nio_records_for_analysis(db: Session):
    """NIO records to analyse: every record except those that duplicate a MAGICS full survey."""
    return db.query(NioRecord).filter((NioRecord.match_reason.is_(None)) |
                                      (~NioRecord.match_reason.contains(DUPLICATE_MARK)))


# ------------------------------------------------------------------ export in NIO's format

def _day(v: str | None, name: str) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(422, f"{name} must be a date like 2026-12-07.")


STATUS_HEADER = "Survey status"                 # ours, appended after NIO's last column: complete | partial
HEADERS = nio_schema.EXPORT_HEADERS + [STATUS_HEADER]


def export_rows(db: Session, p: Principal, d_from: date | None = None, d_to: date | None = None) -> list[list]:
    """Rows in NIO's column order, then "Survey status". One survey per household (its answers merged over every
    visit, app/ext_survey_answers.py; Timestamp and Date of its latest NIO survey row), one row per bottle linked by
    any of its survey visits; no sample gives one row with Sample ID blank. "partial" when an applicable NIO
    question is still unanswered (Essential or Priority set, "Save and exit"), else "complete"."""
    from . import ext_survey_answers as sa
    rows = (db.query(WashSurvey).filter(WashSurvey.form_scope == "full")
            .order_by(WashSurvey.created_at, WashSurvey.instance_id).all())
    by_hh: dict[str, list[WashSurvey]] = {}
    for s in rows:
        by_hh.setdefault(s.hh_id, []).append(s)
    picked = []
    for hh_id, group in by_hh.items():
        s = group[-1]                                     # the household's latest NIO survey row
        if (d_from and (s.collected_on is None or s.collected_on < d_from)) or \
                (d_to and (s.collected_on is None or s.collected_on > d_to)):
            continue
        picked.append((s, group))
    picked.sort(key=lambda x: (x[0].collected_on or date.min, x[0].created_at or datetime.min, x[0].instance_id))
    out = []
    for s, group in picked:
        hh = db.get(Household, s.hh_id)
        if hh is not None and hh.site_code and not p.can_see_site(hh.site_code):
            continue
        lat, lon = (hh.lat, hh.lon) if hh is not None and hh.lat is not None and hh.lon is not None else (None, None)
        st = sa.ensure_state(db, s.hh_id)
        merged = sa.nio_answers(sa.answers_of(db, s.hh_id, with_pii=False)) if st is not None else (s.data or {})
        answers = nio_schema.export_values(merged)
        status = sa.nio_status(merged)
        codes = list(dict.fromkeys(c for g in group for c in survey_codes(g))) or [None]
        for code in codes:
            auto = {"Timestamp": s.created_at, "Score": None,
                    "Sample ID": ids.display_bottle(code) if code and ids.parse_bottle(code) else code,
                    "Date": s.collected_on, "Latitude": lat, "Longitude": lon,
                    "Microbiology samples": "Microbiology" if code else None, STATUS_HEADER: status}
            out.append([auto[h] if h in auto else answers.get(h) for h in HEADERS])
    db.commit()                    # ensure_state may have migrated an older household: release the write lock
    return out


def _filename(ext: str, d_from, d_to) -> str:
    span = "_".join(x.isoformat() for x in (d_from, d_to) if x)
    return f"nio-format{'_' + span if span else ''}.{ext}"


@router.get("/export/nio-format.xlsx")
def export_nio_xlsx(date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
                    p: Principal = Depends(require(*EXPORT_ROLES)), db: Session = Depends(get_db)):
    d_from, d_to = _day(date_from, "from"), _day(date_to, "to")
    wb = Workbook()
    ws = wb.active
    ws.title = "Form responses 1"
    ws.append(HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in export_rows(db, p, d_from, d_to):
        ws.append([nio_schema.safe_cell(v) for v in r])
        for c in ws[ws.max_row]:
            if isinstance(c.value, datetime):
                c.number_format = "yyyy-mm-dd hh:mm:ss"
            elif isinstance(c.value, date):
                c.number_format = "yyyy-mm-dd"
            elif isinstance(c.value, str):
                c.data_type = "s"                  # text stays text (never a formula)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{_filename("xlsx", d_from, d_to)}"'})


@router.get("/export/nio-format.csv")
def export_nio_csv(date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
                   p: Principal = Depends(require(*EXPORT_ROLES)), db: Session = Depends(get_db)):
    d_from, d_to = _day(date_from, "from"), _day(date_to, "to")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(HEADERS)
    for r in export_rows(db, p, d_from, d_to):
        w.writerow(["" if v is None else (v.isoformat(sep=" ") if isinstance(v, datetime) else
                                          v.isoformat() if isinstance(v, date) else nio_schema.safe_cell(v))
                    for v in r])
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_filename("csv", d_from, d_to)}"'})
