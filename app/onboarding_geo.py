"""Geography change management (Wave 2 onboarding): renames, ward on/off, delimitation (ward sets with an old->new
mapping), ASHA roster edits, and the change log.

Household codes are permanent: their ward digits are the ward at issue and are never rewritten. Only
household.current_ward_id changes. A retired ward keeps its row and number (history); ward numbers are unique among
ACTIVE wards only (partial unique index declared on GeoWard), so a new ward set may reuse numbers 1..N.
"""
from datetime import date, datetime

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from .models import GeoLsgi, GeoWard, Household, User, WardContact
from .onboarding_core import OnboardingError, active_ward, pad
from .onboarding_models import (AshaProfile, AshaWard, AshaWardHistory, GeoChangeLog, GeoWardMap, GeoWardMeta,
                                GeoWardSet, GeoWardSetWard)
from .onboarding_scope import hh_ward

ROLES = ("primary", "backup")
_schema_checked: set = set()


# ------------------------------------------------------------------ schema upgrade for databases made earlier

def ensure_schema(engine) -> bool:
    """Databases created before delimitation support have a plain UNIQUE(lsgi_id, ward_no) on geo_ward, which stops a
    new ward set from reusing a number. Replace it by the partial unique index (active wards only). Idempotent.
    Returns True when something was changed."""
    key = str(engine.url)
    if key in _schema_checked:
        return False
    insp = inspect(engine)
    if "geo_ward" not in insp.get_table_names():
        return False
    changed = False
    old = [u for u in insp.get_unique_constraints("geo_ward") if list(u["column_names"]) == ["lsgi_id", "ward_no"]]
    old += [i for i in insp.get_indexes("geo_ward")
            if i.get("unique") and list(i["column_names"]) == ["lsgi_id", "ward_no"] and i["name"] != "uq_geo_ward_active_no"]
    if old:
        with engine.begin() as cx:
            if engine.dialect.name == "sqlite":
                cx.exec_driver_sql("PRAGMA foreign_keys=OFF")
                cx.exec_driver_sql("ALTER TABLE geo_ward RENAME TO geo_ward_old")
                for ix in insp.get_indexes("geo_ward"):
                    cx.exec_driver_sql(f'DROP INDEX IF EXISTS "{ix["name"]}"')
                GeoWard.__table__.create(cx)
                cols = ", ".join(c.name for c in GeoWard.__table__.columns)
                cx.exec_driver_sql(f"INSERT INTO geo_ward ({cols}) SELECT {cols} FROM geo_ward_old")
                cx.exec_driver_sql("DROP TABLE geo_ward_old")
            else:
                for u in old:
                    if u.get("name"):
                        cx.exec_driver_sql(f'ALTER TABLE geo_ward DROP CONSTRAINT IF EXISTS "{u["name"]}"')
                        cx.exec_driver_sql(f'DROP INDEX IF EXISTS "{u["name"]}"')
        changed = True
    if not any(i["name"] == "uq_geo_ward_active_no" for i in inspect(engine).get_indexes("geo_ward")):
        with engine.begin() as cx:
            for ix in GeoWard.__table__.indexes:
                if ix.name == "uq_geo_ward_active_no":
                    ix.create(cx, checkfirst=True)
        changed = True
    _schema_checked.add(key)
    return changed


# ------------------------------------------------------------------ small helpers

def log(db: Session, by: str | None, action: str, lsgi_id: int | None = None, ward_id: int | None = None,
        set_id: int | None = None, **detail) -> GeoChangeLog:
    if ward_id and not lsgi_id:
        w = db.get(GeoWard, ward_id)
        lsgi_id = w.lsgi_id if w else None
    row = GeoChangeLog(by_user=by, lsgi_id=lsgi_id, ward_id=ward_id, set_id=set_id, action=action, detail=detail)
    db.add(row)
    return row


def ward_name(w: GeoWard | None) -> str:
    return f"{int(w.ward_no)} {w.name_en}".strip() if w else "?"


def households_in(db: Session, ward_id: int) -> list[Household]:
    return [h for h in db.query(Household).filter((Household.current_ward_id == ward_id) |
                                                  ((Household.current_ward_id.is_(None)) &
                                                   (Household.issued_ward_id == ward_id)))]


def n_issued_in(db: Session, ward_id: int) -> int:
    return db.query(Household).filter(Household.issued_ward_id == ward_id).count()


def primary_asha(db: Session, ward_id: int):
    a = db.query(AshaWard).filter_by(ward_id=ward_id, role="primary").order_by(AshaWard.id).first()
    if not a:
        return None, None
    return db.get(User, a.username), db.get(AshaProfile, a.username)


def sync_ward_contact(db: Session, ward_id: int):
    """ward_contact shows the primary ASHA's name and phone only when asha_public_ok is set for the ward."""
    wc = db.get(WardContact, ward_id)
    if not wc:
        return
    if not wc.asha_public_ok:
        wc.asha_name = wc.asha_phone = None
        return
    u, prof = primary_asha(db, ward_id)
    if u:
        wc.asha_name, wc.asha_phone = u.full_name[:200], prof.phone if prof else None


def refresh_user_sites(db: Session, username: str):
    """An ASHA's site list follows her wards (site-level dashboards)."""
    u = db.get(User, username)
    if not u or u.role != "asha":
        return
    wards = [w for (w,) in db.query(AshaWard.ward_id).filter_by(username=username)]
    sites = sorted({w.site_code for w in db.query(GeoWard).filter(GeoWard.id.in_(wards or [0])) if w.site_code})
    u.sites = " ".join(sites) or "NOSITE"


def end_assignment(db: Session, a: AshaWard, reason: str, by: str | None):
    """Move an assignment to the history (with today as the end date) and delete the live row."""
    db.add(AshaWardHistory(username=a.username, ward_id=a.ward_id, role=a.role, end_date=date.today(),
                           ended_reason=reason, ended_by=by))
    db.delete(a)
    db.flush()


# ------------------------------------------------------------------ single-ward edits

def edit_ward(db: Session, by: str, w: GeoWard, name_en=None, name_ml=None, ward_no=None, site_code=None) -> dict:
    """Rename a ward (EN / ML), change its site, and change its number only while no household was issued in it."""
    from .models import Site
    changes = {}
    if name_en is not None and name_en.strip() != (w.name_en or ""):
        changes["name_en"] = [w.name_en, name_en.strip()[:120]]
        w.name_en = name_en.strip()[:120]
    if name_ml is not None and name_ml.strip() != (w.name_ml or ""):
        changes["name_ml"] = [w.name_ml, name_ml.strip()[:200] or None]
        w.name_ml = name_ml.strip()[:200] or None
    if site_code is not None and (site_code.strip().upper() or None) != w.site_code:
        sc = site_code.strip().upper() or None
        if sc and not db.get(Site, sc):
            raise OnboardingError(f"Unknown site code {sc}.")
        changes["site_code"] = [w.site_code, sc]
        w.site_code = sc
    if ward_no is not None and str(ward_no).strip() and pad(ward_no, 3, "ward_no") != w.ward_no:
        new_no = pad(ward_no, 3, "ward_no")
        n = n_issued_in(db, w.id)
        if n:
            raise OnboardingError(f"Households were issued in this ward ({n}); their codes carry ward {int(w.ward_no)}, "
                                  "so the number cannot change. Rename it, or use a new ward set (delimitation).", 409)
        if w.active is not False and active_ward(db, w.lsgi_id, new_no):
            raise OnboardingError(f"Ward {int(new_no)} already exists in this LSGI.", 409)
        changes["ward_no"] = [w.ward_no, new_no]
        w.ward_no = new_no
    if changes:
        db.flush()
        log(db, by, "ward_edit", ward_id=w.id, **changes)
    return changes


def set_ward_active(db: Session, by: str, w: GeoWard, active: bool):
    if active:
        if w.active is not False:
            return
        if active_ward(db, w.lsgi_id, w.ward_no):
            raise OnboardingError(f"Another active ward already has number {int(w.ward_no)}.", 409)
        meta = db.get(GeoWardMeta, w.id)
        if meta and meta.retired_set_id:
            raise OnboardingError("This ward was retired by a delimitation; it cannot be reactivated.", 409)
        w.active = True
        db.flush()
        log(db, by, "ward_reactivate", ward_id=w.id)
        return
    if w.active is False:
        return
    hh = len(households_in(db, w.id))
    ashas = db.query(AshaWard).filter_by(ward_id=w.id).count()
    if hh or ashas:
        raise OnboardingError(f"Ward {int(w.ward_no)} still has {hh} household(s) and {ashas} ASHA assignment(s). "
                              "Move them first (delimitation) or remove the assignments.", 409)
    w.active = False
    db.flush()
    log(db, by, "ward_deactivate", ward_id=w.id)


# ------------------------------------------------------------------ ward sets (delimitation)

def new_set(db: Session, by: str, lsgi: GeoLsgi, label: str, year: int | None) -> GeoWardSet:
    label = (label or "").strip()
    if not label:
        raise OnboardingError("Give the ward set a label, e.g. 2025.")
    if db.query(GeoWardSet).filter(GeoWardSet.lsgi_id == lsgi.id, GeoWardSet.label == label,
                                   GeoWardSet.status != "cancelled").first():
        raise OnboardingError(f"A ward set labelled '{label}' already exists for this LSGI.", 409)
    ws = GeoWardSet(lsgi_id=lsgi.id, label=label[:40], year=year, status="draft", created_by=by)
    db.add(ws)
    db.flush()
    log(db, by, "set_created", lsgi_id=lsgi.id, set_id=ws.id, label=ws.label, year=year)
    return ws


def require_draft(ws: GeoWardSet):
    if ws.status != "draft":
        raise OnboardingError(f"This ward set is {ws.status}; only a draft can be changed.", 409)


def set_add_ward(db: Session, ws: GeoWardSet, ward_no, name_en=None, name_ml=None, site_code=None) -> GeoWardSetWard:
    from .models import Site
    require_draft(ws)
    no = pad(ward_no, 3, "ward_no")
    sc = (site_code or "").strip().upper() or None
    if sc and not db.get(Site, sc):
        raise OnboardingError(f"Unknown site code {sc}.")
    row = db.query(GeoWardSetWard).filter_by(set_id=ws.id, ward_no=no).first()
    if not row:
        row = GeoWardSetWard(set_id=ws.id, ward_no=no)
        db.add(row)
    if name_en and name_en.strip():
        row.name_en = name_en.strip()[:120]
    if name_ml and name_ml.strip():
        row.name_ml = name_ml.strip()[:200]
    if sc:
        row.site_code = sc
    db.flush()
    return row


def set_replace_map(db: Session, ws: GeoWardSet, pairs: list[tuple]):
    """Replace the whole old->new table of a draft. pairs: (old_ward_no, new_ward_no)."""
    require_draft(ws)
    clean = []
    for o, n in pairs:
        clean.append((pad(o, 3, "old_ward_no"), pad(n, 3, "new_ward_no")))
    db.query(GeoWardMap).filter_by(set_id=ws.id).delete()
    for o, n in dict.fromkeys(clean):
        db.add(GeoWardMap(set_id=ws.id, old_ward_no=o, new_ward_no=n))
    db.flush()


def plan_set(db: Session, ws: GeoWardSet) -> dict:
    """Dry run: what applying the set would do. `errors` block applying; `warnings` do not. Changes nothing."""
    lsgi = db.get(GeoLsgi, ws.lsgi_id)
    new_wards = db.query(GeoWardSetWard).filter_by(set_id=ws.id).order_by(GeoWardSetWard.ward_no).all()
    new_nos = {n.ward_no for n in new_wards}
    old_wards = (db.query(GeoWard).filter(GeoWard.lsgi_id == ws.lsgi_id, GeoWard.active.isnot(False))
                 .order_by(GeoWard.ward_no).all())
    old_by_no = {w.ward_no: w for w in old_wards}
    maps = db.query(GeoWardMap).filter_by(set_id=ws.id).order_by(GeoWardMap.old_ward_no, GeoWardMap.new_ward_no).all()
    targets: dict[str, list[str]] = {}
    errors, warnings = [], []
    if ws.status != "draft":
        errors.append(f"This ward set is {ws.status}.")
    if not new_wards:
        errors.append("The set has no wards yet.")
    for m in maps:
        if m.old_ward_no not in old_by_no:
            errors.append(f"Mapping row: old ward {int(m.old_ward_no)} is not an active ward of this LSGI.")
        if m.new_ward_no not in new_nos:
            errors.append(f"Mapping row: new ward {int(m.new_ward_no)} is not in this set.")
        targets.setdefault(m.old_ward_no, []).append(m.new_ward_no)
    rows, n_review, n_moved = [], 0, 0
    sources_of_new: dict[str, int] = {}
    for w in old_wards:
        tg = targets.get(w.ward_no, [])
        hh = households_in(db, w.id)
        ashas = db.query(AshaWard).filter_by(ward_id=w.id).count()
        if not tg and (hh or ashas):
            errors.append(f"Old ward {int(w.ward_no)} has {len(hh)} household(s) and {ashas} ASHA assignment(s) "
                          "but no mapping.")
        for n in tg:
            sources_of_new[n] = sources_of_new.get(n, 0) + 1
        outcome = "retire" if not tg else "move" if len(tg) == 1 else "review"
        if outcome == "review":
            n_review += len(hh)
        elif outcome == "move":
            n_moved += len(hh)
        rows.append({"old_ward_id": w.id, "old_ward_no": w.ward_no, "old_name": w.name_en,
                     "new_ward_nos": tg, "households": len(hh), "asha_assignments": ashas, "outcome": outcome})
    unreached = sorted(n for n in new_nos if n not in sources_of_new)
    if unreached:
        warnings.append("New ward(s) with no old ward mapped to them (they start empty): "
                        + ", ".join(str(int(n)) for n in unreached))
    return {"set": set_out(db, ws), "lsgd": None, "lsgi": lsgi.name_en if lsgi else None, "old_wards": rows,
            "new_wards": [{"ward_no": n.ward_no, "name_en": n.name_en, "name_ml": n.name_ml, "site_code": n.site_code}
                          for n in new_wards],
            "households_moved": n_moved, "households_to_review": n_review,
            "errors": errors, "warnings": warnings, "can_apply": not errors}


def apply_set(db: Session, by: str, ws: GeoWardSet) -> dict:
    """Apply a draft ward set. One transaction (the caller commits); any problem raises before anything is kept."""
    from .households import set_site_from_ward
    from .queues import open_issue
    plan = plan_set(db, ws)
    if plan["errors"]:
        raise OnboardingError("Cannot apply: " + " ".join(plan["errors"]), 409)
    now = datetime.utcnow()
    old_wards = (db.query(GeoWard).filter(GeoWard.lsgi_id == ws.lsgi_id, GeoWard.active.isnot(False)).all())
    old_ids = {w.id: w for w in old_wards}
    # 1 retire the old wards (kept for history), freeing their numbers
    for w in old_wards:
        w.active = False
        meta = db.get(GeoWardMeta, w.id) or GeoWardMeta(ward_id=w.id)
        meta.retired_set_id, meta.retired_at = ws.id, now
        db.add(meta)
        log(db, by, "ward_retired", ward_id=w.id, set_id=ws.id, ward_no=w.ward_no, name_en=w.name_en)
    db.flush()
    # 2 create the new wards
    new_by_no = {}
    for sw in db.query(GeoWardSetWard).filter_by(set_id=ws.id).order_by(GeoWardSetWard.ward_no):
        g = GeoWard(lsgi_id=ws.lsgi_id, ward_no=sw.ward_no, name_en=sw.name_en or "", name_ml=sw.name_ml, active=True,
                    delimitation_year=ws.year, site_code=sw.site_code)
        db.add(g)
        db.flush()
        db.add(GeoWardMeta(ward_id=g.id, set_id=ws.id))
        sw.ward_id = g.id
        new_by_no[sw.ward_no] = g
        log(db, by, "ward_created", ward_id=g.id, set_id=ws.id, ward_no=g.ward_no, name_en=g.name_en)
    # 3 fill the mapping with ids
    old_no_to_id = {w.ward_no: w.id for w in old_wards}
    targets: dict[int, list[int]] = {}
    for m in db.query(GeoWardMap).filter_by(set_id=ws.id).order_by(GeoWardMap.id):
        m.old_ward_id, m.new_ward_id = old_no_to_id[m.old_ward_no], new_by_no[m.new_ward_no].id
        targets.setdefault(m.old_ward_id, []).append(m.new_ward_id)
    # 4 households: current_ward_id follows the mapping; one-to-many goes to the review queue
    moved = review = 0
    for oid in old_ids:
        tg = targets.get(oid, [])
        for hh in households_in(db, oid):
            if len(tg) == 1:
                hh.current_ward_id = tg[0]
                if hh.status == "active" and not hh.site_code:
                    set_site_from_ward(db, hh)
                moved += 1
            elif len(tg) > 1:
                hh.current_ward_id = hh.current_ward_id or hh.issued_ward_id
                open_issue(db, "ward_review", hh.hh_id, {
                    "set_id": ws.id, "from_ward_id": oid, "from_ward_no": old_ids[oid].ward_no,
                    "candidates": [{"ward_id": t, "ward_no": db.get(GeoWard, t).ward_no} for t in tg]})
                review += 1
    # 5 ASHA assignments: primaries first; a new ward takes one primary, later ASHAs become backup
    touched_users, touched_wards, a_moved = set(), set(), 0
    rows = (db.query(AshaWard).filter(AshaWard.ward_id.in_(list(old_ids) or [0]))
            .order_by(AshaWard.role.desc(), AshaWard.id).all())
    for a in rows:
        touched_users.add(a.username)
        touched_wards.add(a.ward_id)
        orig_role, uname, old_wid = a.role, a.username, a.ward_id
        end_assignment(db, a, "delimitation", by)
        for nid in targets.get(old_wid, []):
            if db.query(AshaWard).filter_by(username=uname, ward_id=nid).first():
                continue
            has_primary = db.query(AshaWard).filter_by(ward_id=nid, role="primary").first() is not None
            role = "backup" if (orig_role == "backup" or has_primary) else "primary"
            db.add(AshaWard(username=uname, ward_id=nid, role=role))
            db.flush()
            touched_wards.add(nid)
            a_moved += 1
            log(db, by, "asha_assigned", ward_id=nid, set_id=ws.id, username=uname, role=role,
                from_ward_id=old_wid)
    for u in touched_users:
        refresh_user_sites(db, u)
    # old wards: no public ASHA contact any more; new wards start with it off until published again
    for oid in old_ids:
        wc = db.get(WardContact, oid)
        if wc:
            wc.asha_public_ok, wc.asha_name, wc.asha_phone = False, None, None
    ws.status, ws.applied_by, ws.applied_at = "applied", by, now
    ws.summary = {"wards_retired": len(old_wards), "wards_created": len(new_by_no), "households_moved": moved,
                  "households_to_review": review, "asha_assignments_moved": a_moved}
    log(db, by, "set_applied", lsgi_id=ws.lsgi_id, set_id=ws.id, **ws.summary)
    db.flush()
    return ws.summary


def resolve_review(db: Session, by: str, issue, ward_id: int):
    """Settle a ward_review item: the household's current ward becomes `ward_id`."""
    hh = db.get(Household, issue.ref)
    w = db.get(GeoWard, ward_id)
    if not hh or not w or w.active is False:
        raise OnboardingError("Choose an active ward.")
    cands = [c["ward_id"] for c in (issue.detail or {}).get("candidates", [])]
    if cands and ward_id not in cands:
        raise OnboardingError("Choose one of the candidate wards for this household.")
    hh.current_ward_id = ward_id
    issue.status, issue.resolved_by, issue.resolved_at = "resolved", by, datetime.utcnow()
    issue.detail = {**(issue.detail or {}), "assigned_ward_id": ward_id}
    log(db, by, "ward_review_resolved", ward_id=ward_id, hh=hh.hh_id)


def set_out(db: Session, ws: GeoWardSet) -> dict:
    return {"id": ws.id, "lsgi_id": ws.lsgi_id, "label": ws.label, "year": ws.year, "status": ws.status,
            "created_by": ws.created_by, "created_at": ws.created_at.isoformat() if ws.created_at else None,
            "applied_by": ws.applied_by, "applied_at": ws.applied_at.isoformat() if ws.applied_at else None,
            "wards": db.query(GeoWardSetWard).filter_by(set_id=ws.id).count(),
            "mappings": db.query(GeoWardMap).filter_by(set_id=ws.id).count(), "summary": ws.summary or {}}


# ------------------------------------------------------------------ ASHA roster edits

def move_assignment(db: Session, by: str, a: AshaWard, ward_id: int | None, role: str | None):
    changes = {}
    if role is not None:
        if role not in ROLES:
            raise OnboardingError("role must be primary or backup.")
    if ward_id is not None and ward_id != a.ward_id:
        w = db.get(GeoWard, ward_id)
        if not w or w.active is False:
            raise OnboardingError("Choose an active ward.")
        if db.query(AshaWard).filter_by(username=a.username, ward_id=ward_id).first():
            raise OnboardingError("She is already assigned to that ward.", 409)
        old_ward, old_role = a.ward_id, a.role
        end_assignment(db, a, "moved", by)
        a = AshaWard(username=a.username, ward_id=ward_id, role=role or old_role)
        db.add(a)
        db.flush()
        changes.update(ward=[old_ward, ward_id])
        if (role or old_role) != old_role:
            changes["role"] = [old_role, role]
        sync_ward_contact(db, old_ward)
        sync_ward_contact(db, ward_id)
    elif role is not None and role != a.role:
        changes["role"] = [a.role, role]
        a.role = role
        sync_ward_contact(db, a.ward_id)
    if changes:
        refresh_user_sites(db, a.username)
        log(db, by, "asha_change", ward_id=a.ward_id, username=a.username, **changes)
    return a, changes


def deactivate_asha(db: Session, by: str, username: str) -> int:
    u = db.get(User, username)
    if not u or u.role != "asha":
        raise OnboardingError("No such ASHA account.", 404)
    ended, wards = 0, []
    for a in db.query(AshaWard).filter_by(username=username).all():
        wards.append(a.ward_id)
        end_assignment(db, a, "deactivated", by)
        ended += 1
    u.active, u.sites = False, "NOSITE"
    db.flush()
    for w in wards:
        sync_ward_contact(db, w)
    for w in wards or [None]:           # one entry per ward so each ward's history shows it
        log(db, by, "asha_deactivated", ward_id=w, username=username, assignments_ended=ended)
    return ended


def reactivate_asha(db: Session, by: str, username: str):
    u = db.get(User, username)
    if not u or u.role != "asha":
        raise OnboardingError("No such ASHA account.", 404)
    u.active, u.failed_logins, u.locked_until = True, 0, None
    log(db, by, "asha_reactivated", username=username)
