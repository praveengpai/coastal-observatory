"""Wave 2 scale-up: rollout registry, coverage maths, readiness, Kochi clusters, NIO move register, Project Hub outbox.
Counts are read from existing tables read-only. Nothing is sent anywhere (docs/W2_SCALE.md)."""
import re
from datetime import date, datetime

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..onehealth import catalogue
from ..onehealth.common import raise_signal, suppress
from ..onehealth.core_tables import OhFacility, OhSite
from . import config
from .scale_tables import W2Handoff, W2NioStep, W2ScaleCheck, W2ScaleUnit, W2UrbanCluster

try:
    from ..onboarding_models import AshaWard, OnbLsgi
except ImportError:           # onboarding module not installed
    AshaWard = OnbLsgi = None

CFG = "scale"
NIO_STATUSES = ("todo", "in_progress", "done", "blocked", "na")
HANDOFF_STATUSES = ("draft", "ready", "exported", "cancelled")
HUB_STATUSES = ("open", "in_progress", "blocked", "done", "cancelled")
_HH_CODE = re.compile(r"\bKL-?\d{2}-?\d{3}-?\d{3}-?\d{4}-?\d\b|\b[A-Z]{2,5}\d?-\d{3,4}\b")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")


def cfg() -> dict:
    return config.load(CFG)


def stages() -> list[str]:
    return cfg().get("stages", [])


def unconfirmed() -> list[str]:
    return config.placeholders(CFG)


# ------------------------------------------------------------------ seeding

def _add_unit(db: Session, kind: str, it: dict, ph: bool) -> int:
    if db.get(W2ScaleUnit, it["code"]):
        return 0
    stage = it.get("stage", "planned")
    db.add(W2ScaleUnit(code=it["code"], kind=kind, name=it["name"], name_ml=it.get("name_ml"),
                       district_code=it.get("district_code"), lsgd_codes=it.get("lsgd_codes", []),
                       site_code=it.get("site_code"), stage=stage, targets=it.get("targets", {}),
                       planned_date=date.fromisoformat(it["planned_date"]) if it.get("planned_date") else None,
                       stage_log=[{"stage": stage, "at": datetime.utcnow().isoformat(), "by": "seed", "note": "seeded"}],
                       placeholder=ph))
    for r in cfg().get("readiness_items", []):
        db.add(W2ScaleCheck(unit_code=it["code"], item=r["key"]))
    return 1


def seed(db: Session) -> dict:
    """Create registry rows from placeholders (idempotent; existing rows are never overwritten)."""
    c, n = cfg(), {"units": 0, "clusters": 0, "nio_steps": 0}
    for sec, kind in (("districts", "district"), ("camp_areas", "camp_area"), ("urban_units", "urban")):
        s = c.get(sec, {})
        for it in s.get("items", []):
            n["units"] += _add_unit(db, kind, it, bool(s.get("placeholder")))
    kc = c.get("kochi_corporation", {})
    for it in kc.get("clusters", []):
        if not db.get(W2UrbanCluster, it["code"]):
            db.add(W2UrbanCluster(code=it["code"], kind=it.get("kind", "flats"), name=it["name"], name_ml=it.get("name_ml"),
                                  lsgi_no=kc.get("lsgi_no", "901"), division_nos=it.get("divisions", []),
                                  households_est=it.get("households_est"), placeholder=bool(kc.get("placeholder"))))
            n["clusters"] += 1
    for i, st in enumerate(c.get("nio_server_move", {}).get("steps", [])):
        if not db.get(W2NioStep, st["key"]):
            db.add(W2NioStep(key=st["key"], seq=i + 1, phase=st["phase"], title_en=st["en"], title_ml=st.get("ml")))
            n["nio_steps"] += 1
    db.flush()
    return n


def lsgi_no_from_lsgd(code: str) -> str | None:
    """Kerala LSGD code to the 3-digit LSGI number: G07036 -> 036, M07001 -> 801, C07001 -> 901."""
    mt = re.fullmatch(r"([GMC])(\d{2})(\d{3})", (code or "").strip().upper())
    if not mt:
        return None
    kind, serial = mt.group(1), int(mt.group(3))
    return f"{serial:03d}" if kind == "G" else f"{(800 if kind == 'M' else 900) + serial:03d}"


# ------------------------------------------------------------------ scope: which wards belong to a unit

def _lsgi_ids(db: Session, u: W2ScaleUnit) -> list[int]:
    ids = []
    for code in u.lsgd_codes or []:
        if OnbLsgi is not None:
            row = db.query(OnbLsgi).filter_by(lsgd_code=code).first()
            if row:
                ids.append(row.lsgi_id)
                continue
        no, dist = lsgi_no_from_lsgd(code), code[1:3] if len(code) >= 3 else None
        row = db.query(m.GeoLsgi).filter_by(district_code=dist, lsgi_no=no).first() if no else None
        if row:
            ids.append(row.id)
    return ids


def ward_ids_query(db: Session, u: W2ScaleUnit):
    """A SELECT of geo_ward.id for the unit (subquery, so large districts do not hit parameter limits)."""
    q = select(m.GeoWard.id).where(m.GeoWard.active.is_(True))
    if u.kind == "urban":
        ids = sorted({w for c in db.query(W2UrbanCluster).filter_by(active=True) for w in (c.ward_ids or [])})
        return q.where(m.GeoWard.id.in_(ids or [-1]))
    if u.lsgd_codes:
        return q.where(m.GeoWard.lsgi_id.in_(_lsgi_ids(db, u) or [-1]))
    if u.site_code:
        return q.where(m.GeoWard.site_code == u.site_code)
    if u.district_code:
        return q.where(m.GeoWard.lsgi_id.in_(select(m.GeoLsgi.id).where(m.GeoLsgi.district_code == u.district_code)))
    return q.where(m.GeoWard.id == -1)


def counts(db: Session, u: W2ScaleUnit) -> dict:
    """Actual counts for one unit from existing tables (read-only)."""
    wq = ward_ids_query(db, u).subquery()
    wards_sel = select(wq.c.id)
    hh = db.query(m.Household).filter(m.Household.current_ward_id.in_(wards_sel))
    households = hh.count()
    enrolled = hh.filter(m.Household.status == "active").count()
    stickers = hh.filter(m.Household.sticker_status.in_(("printed", "pending", "on_wall", "inside_door"))).count()
    wards = db.execute(select(func.count()).select_from(wq)).scalar() or 0
    wards_enrolled = (db.query(func.count(distinct(m.Household.current_ward_id)))
                      .filter(m.Household.current_ward_id.in_(wards_sel), m.Household.status == "active").scalar() or 0)
    sampled = (db.query(func.count(distinct(m.WaterSample.hh_id)))
               .join(m.Household, m.Household.hh_id == m.WaterSample.hh_id)
               .filter(m.Household.current_ward_id.in_(wards_sel), m.Household.status == "active").scalar() or 0)
    ashas = 0
    if AshaWard is not None:
        ashas = db.query(func.count(distinct(AshaWard.username))).filter(AshaWard.ward_id.in_(wards_sel)).scalar() or 0
    fq = db.query(OhFacility).filter(OhFacility.active.is_(True))
    sq = db.query(OhSite).filter(OhSite.active.is_(True))
    if u.kind == "urban" or u.lsgd_codes or u.site_code:
        fq, sq = fq.filter(OhFacility.ward_id.in_(wards_sel)), sq.filter(OhSite.ward_id.in_(wards_sel))
        if u.site_code:
            sq = db.query(OhSite).filter(OhSite.active.is_(True), OhSite.site_code == u.site_code)
    else:
        fq = fq.filter(OhFacility.district_code == u.district_code)
        sq = sq.filter(OhSite.ward_id.in_(wards_sel))
    return {"households": households, "households_enrolled": enrolled, "stickers": stickers, "wards": wards,
            "wards_enrolled": wards_enrolled, "households_sampled": sampled, "ashas": ashas,
            "sentinel_facilities": fq.count(), "sampling_sites": sq.count()}


def pct(a: int, b: int) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def unit_row(db: Session, u: W2ScaleUnit, pii: bool = True) -> dict:
    act, tg = counts(db, u), u.targets or {}
    prog = {k: {"target": tg.get(k), "actual": act[k], "pct": pct(act[k], tg[k]) if tg.get(k) else None}
            for k in ("households", "wards", "ashas", "sentinel_facilities", "sampling_sites")}
    prog["households"]["actual"] = act["households_enrolled"]
    prog["households"]["pct"] = pct(act["households_enrolled"], tg["households"]) if tg.get("households") else None
    chk = db.query(W2ScaleCheck).filter_by(unit_code=u.code).all()
    done = sum(1 for c in chk if c.done)
    overdue = bool(u.planned_date and u.planned_date < date.today() and u.stage != "modules_live")
    st = stages()
    return {"code": u.code, "kind": u.kind, "name": u.name, "name_ml": u.name_ml, "district_code": u.district_code,
            "stage": u.stage, "stage_index": st.index(u.stage) if u.stage in st else 0, "stages_total": len(st),
            "planned_date": u.planned_date.isoformat() if u.planned_date else None, "overdue": overdue,
            "modules_live": u.modules_live or [], "placeholder": u.placeholder, "note": u.note,
            "progress": {k: {**v, "actual": suppress(v["actual"], pii)} for k, v in prog.items()},
            "readiness": {"done": done, "total": len(chk), "pct": pct(done, len(chk))},
            "updated_at": u.updated_at.isoformat() if u.updated_at else None}


def set_stage(db: Session, u: W2ScaleUnit, stage: str, actor: str, note: str | None = None) -> None:
    if stage not in stages():
        raise ValueError(f"Unknown stage {stage!r}.")
    u.stage = stage
    u.stage_log = (u.stage_log or []) + [{"stage": stage, "at": datetime.utcnow().isoformat(), "by": actor, "note": note}]
    u.updated_at, u.updated_by = datetime.utcnow(), actor


def coverage(db: Session, pii: bool = True) -> list[dict]:
    """Per district: % wards with enrolled households, % households with a water sample, modules active."""
    out = []
    for d in db.query(m.GeoDistrict).filter(m.GeoDistrict.code.in_(
            select(W2ScaleUnit.district_code).where(W2ScaleUnit.kind == "district"))).order_by(m.GeoDistrict.code):
        u = db.query(W2ScaleUnit).filter_by(kind="district", district_code=d.code).first()
        a = counts(db, u)
        units = db.query(W2ScaleUnit).filter_by(district_code=d.code).all()
        mods = sorted({c for x in units for c in (x.modules_live or [])}, key=_code_key)
        out.append({"district_code": d.code, "name": d.name_en, "name_ml": d.name_ml, "stage": u.stage,
                    "wards": a["wards"], "wards_with_enrolled": a["wards_enrolled"],
                    "pct_wards_enrolled": pct(a["wards_enrolled"], a["wards"]),
                    "households_enrolled": suppress(a["households_enrolled"], pii),
                    "households_sampled": suppress(a["households_sampled"], pii),
                    "pct_households_sampled": pct(a["households_sampled"], a["households_enrolled"]),
                    "modules_active": mods, "placeholder": u.placeholder})
    return out


def _code_key(c: str):
    return (c[0], int(c[1:]) if c[1:].isdigit() else 0)


# ------------------------------------------------------------------ Kochi clusters

def resolve_cluster(db: Session, c: W2UrbanCluster) -> int:
    """Map division numbers to geo_ward ids of the Kochi Corporation LSGI (900+serial). Returns wards found."""
    lsgi = db.query(m.GeoLsgi).filter_by(district_code=c.district_code, lsgi_no=c.lsgi_no).first()
    if not lsgi:
        c.ward_ids = []
        return 0
    rows = db.query(m.GeoWard).filter(m.GeoWard.lsgi_id == lsgi.id, m.GeoWard.active.is_(True),
                                      m.GeoWard.ward_no.in_([str(x) for x in c.division_nos or []])).all()
    c.ward_ids = sorted(w.id for w in rows)
    return len(rows)


def cluster_row(db: Session, c: W2UrbanCluster, pii: bool = True) -> dict:
    hh = db.query(m.Household)
    if c.premises_ids:
        hh = hh.filter(m.Household.premises_id.in_(c.premises_ids))
    else:
        hh = hh.filter(m.Household.current_ward_id.in_(c.ward_ids or [-1]))
    total, active = hh.count(), hh.filter(m.Household.status == "active").count()
    return {"code": c.code, "kind": c.kind, "name": c.name, "name_ml": c.name_ml, "lsgi_no": c.lsgi_no,
            "division_nos": c.division_nos, "wards_resolved": len(c.ward_ids or []), "premises": len(c.premises_ids or []),
            "households_est": c.households_est, "households": suppress(total, pii), "enrolled": suppress(active, pii),
            "pct_enrolled": pct(active, c.households_est) if c.households_est else None, "placeholder": c.placeholder}


# ------------------------------------------------------------------ Project Hub outbox

def hub_cfg() -> dict:
    return cfg().get("project_hub", {})


def scrub(text: str | None) -> str | None:
    """Hand-offs are ward-level: remove household codes and phone numbers from free text."""
    if text is None:
        return None
    return _PHONE.sub("[removed]", _HH_CODE.sub("[removed]", text))[:300]


def map_sop(text: str, default: str = "S0") -> str:
    low = (text or "").lower()
    for rule in hub_cfg().get("sop_map", []):
        if any(k in low for k in rule["keywords"]):
            return rule["sop"]
    return default


def add_handoff(db: Session, *, source_kind: str, source_key: str, title: str, actor: str, sop_id: str | None = None,
                team: str | None = None, due: date | None = None, ward_id: int | None = None,
                unit_code: str | None = None, title_ml: str | None = None) -> tuple[W2Handoff, bool]:
    """Idempotent on (source_kind, source_key). New rows are drafts; a person marks them ready."""
    row = db.query(W2Handoff).filter_by(source_kind=source_kind, source_key=source_key).first()
    if row:
        return row, False
    sop = sop_id or map_sop(title)
    if sop not in hub_cfg().get("sop_titles", {}):
        raise ValueError(f"Unknown SOP id {sop!r}.")
    row = W2Handoff(source_kind=source_kind, source_key=source_key, sop_id=sop, title=scrub(title) or "Action",
                    title_ml=scrub(title_ml), team=team or hub_cfg().get("default_team", "MAGICS coordinator"),
                    due_date=due, ward_id=ward_id, unit_code=unit_code, created_by=actor, status="draft",
                    history=[{"at": datetime.utcnow().isoformat(), "by": actor, "event": "created"}])
    db.add(row)
    db.flush()
    return row, True


def export_payload(db: Session, rows: list[W2Handoff]) -> dict:
    h = hub_cfg()
    return {"schema": h.get("export_schema", "magics-project-hub/checklist@1"), "schema_placeholder": bool(h.get("placeholder")),
            "enabled": bool(h.get("enabled", False)), "base_url": h.get("base_url"), "token_env": h.get("token_env"),
            "source": {"app": "coastal-observatory", "module": "w2_scale"},
            "project": "Coastal One Health Observatory: scale-up",
            "created_at": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
            "status_callback": "/api/w2/scale/hub/status",
            "items": [{"id": f"w2h-{r.id}", "sop_id": r.sop_id, "sop_title": h.get("sop_titles", {}).get(r.sop_id),
                       "title": r.title, "title_ml": r.title_ml, "team": r.team,
                       "due": r.due_date.isoformat() if r.due_date else None, "owner": r.team,
                       "status": r.hub_status or "open",
                       "source": {"kind": r.source_kind, "key": r.source_key}, "unit": r.unit_code, "ward_id": r.ward_id}
                      for r in rows]}


def apply_status(db: Session, items: list[dict], actor: str) -> dict:
    """Project Hub posts status back. Unknown ids and unknown statuses are rejected with a reason; repeats are no-ops."""
    smap, ok, rejected, unchanged = hub_cfg().get("status_map", {}), 0, [], 0
    for i, it in enumerate(items):
        ref = str(it.get("id", ""))
        mt = re.fullmatch(r"(?:w2h-)?(\d+)", ref)
        row = db.get(W2Handoff, int(mt.group(1))) if mt else None
        status = smap.get(str(it.get("status", "")).strip().lower())
        if not row:
            rejected.append({"row": i + 1, "id": ref, "reason": "unknown hand-off id"})
        elif not status:
            rejected.append({"row": i + 1, "id": ref, "reason": f"unknown status {it.get('status')!r}"})
        elif row.status not in ("exported", "ready"):
            rejected.append({"row": i + 1, "id": ref, "reason": f"hand-off is {row.status}, not exported"})
        elif row.hub_status == status and not it.get("note"):
            unchanged += 1
        else:
            row.hub_status, row.hub_updated_at = status, datetime.utcnow()
            row.hub_note = (str(it["note"])[:400] if it.get("note") else row.hub_note)
            row.history = (row.history or []) + [{"at": row.hub_updated_at.isoformat(), "by": actor, "event": f"hub:{status}"}]
            ok += 1
    return {"ok": ok, "unchanged": unchanged, "rejected": len(rejected), "errors": rejected[:50]}


def mappable_sops() -> list[dict]:
    t = hub_cfg().get("sop_titles", {})
    return [{"sop_id": k, "title": v} for k, v in t.items()]


# ------------------------------------------------------------------ jobs

def run_jobs(db: Session, today: date | None = None) -> dict:
    """Seed the registry and raise watch signals for overdue rollout units and blocked NIO steps. Idempotent."""
    today = today or date.today()
    out = seed(db)
    out["signals"] = 0
    for u in db.query(W2ScaleUnit).all():
        if u.planned_date and u.planned_date < today and u.stage != "modules_live":
            raise_signal(db, source_module="X12", dedup_key=f"w2scale:overdue:{u.code}", pillar="human",
                         kind="scale_overdue", severity="watch", title_en=f"Rollout behind plan: {u.name} is at stage "
                         f"'{u.stage}', planned {u.planned_date.isoformat()}", site_code=u.site_code,
                         detail={"unit": u.code, "stage": u.stage})
            out["signals"] += 1
    for s in db.query(W2NioStep).filter_by(status="blocked"):
        raise_signal(db, source_module="X12", dedup_key=f"w2scale:nio:{s.key}", pillar="environment", kind="nio_move_blocked",
                     severity="watch", title_en=f"NIO server move step blocked: {s.title_en[:120]}", detail={"step": s.key})
        out["signals"] += 1
    db.flush()
    return out


catalogue.set_href("X15", "/oh/scale")
