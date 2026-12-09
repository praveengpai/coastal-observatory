"""X11 research and open data: catalogue, de-identified ward-level CSV exports with small-cell suppression,
research request workflow (governance register X7 linked read-only), publication pipeline."""
import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime

from sqlalchemy.orm import Session

from . import config
from .knowledge_tables import (PUB_STATUSES, REQUEST_STATUSES, W2OpenDataset, W2OpenExportLog, W2OpenPublication,
                               W2OpenRequest)

SUPPRESS_BELOW = 5          # counts of 1-4 are hidden in every export, for every role (open data has no PII tier)


def _cfg() -> dict:
    return config.load("knowledge").get("open_data", {})


def _cell(n: int) -> tuple[str, int]:
    """Count for export, and 1 if it was suppressed. Zero is a real zero and stays visible."""
    if 0 < n < _cfg().get("suppress_below", SUPPRESS_BELOW):
        return "", 1
    return str(n), 0


# ------------------------------------------------------------------ builders: aggregates only, no household codes
def _ward_names(db: Session) -> dict:
    from ..models import GeoWard
    return {w.id: (w.ward_no, w.name_en) for w in db.query(GeoWard)}


def build_ward_illness(db: Session) -> tuple[list[str], list[list], int]:
    """Reports per ward, month and condition, from the report and household tables (grouped counts only)."""
    from ..models import Household, Report
    cols = ["ward_no", "ward_name", "month", "condition", "reports"]
    ward_of = {h.hh_id: h.current_ward_id for h in db.query(Household.hh_id, Household.current_ward_id)}
    names = _ward_names(db)
    cnt: Counter = Counter()
    for r in db.query(Report.hh_id, Report.reported_on, Report.condition).filter(Report.reported_on.isnot(None)):
        w = ward_of.get(r.hh_id)
        if w is None or not r.condition:
            continue
        cnt[(w, r.reported_on.strftime("%Y-%m"), r.condition)] += 1
    rows, sup = [], 0
    for (w, mth, cond), n in sorted(cnt.items(), key=lambda kv: (names.get(kv[0][0], ("", ""))[0], kv[0][1], kv[0][2])):
        v, s = _cell(n)
        sup += s
        rows.append([names.get(w, ("", ""))[0], names.get(w, ("", ""))[1], mth, cond, v])
    return cols, rows, sup


def build_vibrio(db: Session) -> tuple[list[str], list[list], int]:
    """Daily Vibrio / HAB index per coastal cell (environment data: no people, no small-cell issue)."""
    from ..onehealth.env_tables import VibrioIndex
    cols = ["cell_code", "day", "score", "level", "hab_level"]
    rows = [[v.cell_code, v.day.isoformat(), round(v.score, 1), v.level, v.hab_level]
            for v in db.query(VibrioIndex).order_by(VibrioIndex.cell_code, VibrioIndex.day)]
    return cols, rows, 0


def build_signals(db: Session) -> tuple[list[str], list[list], int]:
    """Event Desk signals per ward, month, pillar and kind (counts only; detail text is never exported)."""
    from ..onehealth.core_tables import OhSignal
    cols = ["ward_no", "ward_name", "month", "pillar", "kind", "signals"]
    names = _ward_names(db)
    cnt: Counter = Counter()
    for s in db.query(OhSignal.ward_id, OhSignal.raised_at, OhSignal.pillar, OhSignal.kind):
        cnt[(s.ward_id, s.raised_at.strftime("%Y-%m"), s.pillar, s.kind)] += 1
    rows, sup = [], 0
    for (w, mth, pil, kind), n in sorted(cnt.items(), key=lambda kv: (str(kv[0][0]), kv[0][1], kv[0][2], kv[0][3])):
        v, s = _cell(n)
        sup += s
        rows.append([names.get(w, ("", ""))[0], names.get(w, ("", ""))[1], mth, pil, kind, v])
    return cols, rows, sup


BUILDERS = {"ward_illness_monthly": build_ward_illness, "vibrio_index_daily": build_vibrio,
            "signals_monthly": build_signals}

CATALOGUE = [
    ("ward_illness_monthly", "Community illness reports by ward, month and condition",
     "Counts of household illness reports grouped by ward, calendar month and condition. Counts of 1 to 4 are blank. "
     "No household codes, names, ages, dates of onset or locations finer than ward.", "Health team, Kerala Coastal One Health Observatory",
     "monthly", [("ward_no", "Ward number"), ("ward_name", "Ward name"), ("month", "YYYY-MM"), ("condition", "Condition group"),
                 ("reports", "Number of reports; blank when 1 to 4")]),
    ("vibrio_index_daily", "Vibrio and harmful algal bloom index by coastal cell",
     "Daily 0 to 100 index, level and algal bloom level for each coastal cell. Environmental data only.",
     "Environment team with CSIR-NIO (to be confirmed)", "daily",
     [("cell_code", "Coastal cell"), ("day", "Date"), ("score", "Index 0-100"), ("level", "normal/watch/warning/alert"),
      ("hab_level", "Algal bloom level")]),
    ("signals_monthly", "One Health signals by ward, month, pillar and kind",
     "Counts of Event Desk signals. Free-text detail is not exported. Counts of 1 to 4 are blank.",
     "One Health Event Desk", "monthly",
     [("ward_no", "Ward number"), ("ward_name", "Ward name"), ("month", "YYYY-MM"), ("pillar", "human/animal/environment"),
      ("kind", "Signal kind"), ("signals", "Count; blank when 1 to 4")]),
]


def seed_catalogue(db: Session) -> int:
    n, cfg = 0, _cfg()
    for key, title, desc, owner, freq, cols in CATALOGUE:
        if db.query(W2OpenDataset).filter_by(key=key).first() is None:
            db.add(W2OpenDataset(key=key, title=title, description=desc, owner=owner or cfg.get("owner", ""),
                                 licence=cfg.get("licence", "CC-BY-4.0"), update_frequency=freq,
                                 columns=[{"name": a, "description": b} for a, b in cols],
                                 doi=f"{cfg.get('doi_prefix', '10.XXXX/TO_BE_MINTED')}.{key}", builder=key,
                                 placeholder=True, published=False))
            n += 1
    db.flush()
    return n


def export_csv(db: Session, ds: W2OpenDataset, user: str) -> str:
    """CSV text for one dataset. Suppression is applied inside the builder; the log records how many cells."""
    fn = BUILDERS.get(ds.builder or "")
    if fn is None:
        raise ValueError("This catalogue entry has no automatic export.")
    cols, rows, sup = fn(db)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["# licence", ds.licence, "doi", ds.doi or "", "suppressed_below", _cfg().get("suppress_below", SUPPRESS_BELOW)])
    w.writerow(cols)
    w.writerows(rows)
    db.add(W2OpenExportLog(dataset_key=ds.key, by=user, rows=len(rows), cells_suppressed=sup))
    db.flush()
    return buf.getvalue()


# ------------------------------------------------------------------ requests and publications
def submit_request(db: Session, user: str, *, requester: str, purpose: str, datasets: list, affiliation: str | None = None,
                   contact: str | None = None, ethics_approval_no: str | None = None) -> W2OpenRequest:
    if not requester.strip() or not purpose.strip():
        raise ValueError("Requester and purpose are needed.")
    keys = {d.key for d in db.query(W2OpenDataset)}
    bad = [k for k in datasets if k not in keys]
    if not datasets or bad:
        raise ValueError("Name at least one catalogue dataset" + (f"; unknown: {', '.join(bad)}" if bad else "") + ".")
    r = W2OpenRequest(requester=requester.strip(), affiliation=affiliation, contact=contact, purpose=purpose.strip(),
                      ethics_approval_no=(ethics_approval_no or "").strip() or None, datasets=list(datasets),
                      submitted_by=user)
    db.add(r)
    db.flush()
    return r


def decide_request(db: Session, r: W2OpenRequest, user: str, *, decision: str, note: str | None = None,
                   agreement_id: int | None = None) -> None:
    """Decision by the governance committee (recorded by an admin / coordinator). Approval needs an ethics number."""
    if decision not in ("under_review", "approved", "declined", "withdrawn"):
        raise ValueError("decision must be under_review, approved, declined or withdrawn")
    if r.status in ("approved", "declined", "withdrawn") and decision != r.status:
        raise ValueError("This request is already decided.")
    if decision == "approved" and not r.ethics_approval_no:
        raise ValueError("An ethics approval number is needed before approval.")
    if decision in ("approved", "declined") and not (note or "").strip():
        raise ValueError("Record the committee's reason in the note.")
    if agreement_id is not None:
        from ..onehealth.joint_tables import OhJointAgreement
        if db.get(OhJointAgreement, agreement_id) is None:
            raise ValueError("No such agreement in the governance register (X7).")
        r.agreement_id = agreement_id
    r.status, r.decision_note = decision, note
    if decision in ("approved", "declined"):
        r.decided_by, r.decided_on = user, date.today()


def agreement_info(db: Session, agreement_id: int | None) -> dict | None:
    """Read-only look at the X7 register row linked to a request."""
    if not agreement_id:
        return None
    from ..onehealth.joint_tables import OhJointAgreement
    a = db.get(OhJointAgreement, agreement_id)
    return None if a is None else {"id": a.id, "kind": a.kind, "title": a.title, "status": a.status}


def set_publication_status(p: W2OpenPublication, status: str, user: str) -> None:
    if status not in PUB_STATUSES:
        raise ValueError(f"status must be one of {', '.join(PUB_STATUSES)}")
    if status == "published" and not p.doi:
        raise ValueError("Add the DOI or link before marking a publication as published.")
    p.status, p.updated_by, p.updated_at = status, user, datetime.utcnow()


def summary(db: Session) -> dict:
    cfg = _cfg()
    return {"datasets": db.query(W2OpenDataset).count(),
            "requests": dict(Counter(r.status for r in db.query(W2OpenRequest))),
            "publications": dict(Counter(p.status for p in db.query(W2OpenPublication))),
            "suppress_below": cfg.get("suppress_below", SUPPRESS_BELOW), "licence": cfg.get("licence"),
            "placeholder": bool(cfg.get("placeholder"))}
