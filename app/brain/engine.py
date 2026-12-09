"""The main engine: pulls every registered module's extractor into brain_observation, idempotently.

    refresh(db, since=None, modules=None)   since=None: full refresh (also removes observations whose source row
                                            disappeared); since=<date>: only source rows dated on/after it
    write_rows(db, module, rows, defs)      direct upsert for stored modules (external datasets, model outputs)

An extractor yields dicts with these keys (only code, entity_type, entity_id, source_ref and a value are required):
    code, entity_type, entity_id, source_ref, value | value_num | value_text | value_bool, observed_at (date or
    datetime), ward_id, site_code, unit, age, sex, hh_id (hint: household for ward/site), person_id (hint: age/sex)
Ward, site, age band and sex are filled from the module tables when the extractor does not give them.

Privacy: text values that look like a phone number or an e-mail address are dropped (counted as pii_blocked).
Names and phones never reach this layer because extractors read only id and coded columns.
"""
import re
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, insert, update
from sqlalchemy.orm import Session

from . import registry
from .tables import BrainEntityLink, BrainModule, BrainObservation, audit

from .. import profile as _P  # noqa: E402
PHONE_RE = re.compile(r"(?<!\d)" + _P.phone_text_regex() + r"(?!\d)")   # profile phone.text_regex
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I)
AGE_BANDS = ((0, 4, "0-4"), (5, 14, "5-14"), (15, 29, "15-29"), (30, 44, "30-44"), (45, 59, "45-59"),
             (60, 74, "60-74"), (75, 200, "75+"))
COMPARE = ("entity_type", "entity_id", "ward_id", "site_code", "observed_at", "value_num", "value_text", "value_bool",
           "unit", "age_band", "sex")


def age_band(age) -> str | None:
    try:
        a = int(age)
    except (TypeError, ValueError):
        return None
    for lo, hi, label in AGE_BANDS:
        if lo <= a <= hi:
            return label
    return None


def to_dt(v) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=None, microsecond=0)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    try:
        return datetime.fromisoformat(str(v).strip()[:19])
    except ValueError:
        return None


def looks_personal(text: str) -> bool:
    return bool(PHONE_RE.search(text) or EMAIL_RE.search(text))


class Ctx:
    """What an extractor gets: the session, the `since` date, and cached id lookups (no names)."""

    def __init__(self, db: Session, since: date | None = None):
        self.db, self.since = db, since
        self._hh = self._person = self._ward = self._source = None

    def since_dt(self):
        return to_dt(self.since)

    def _load_hh(self):
        from ..models import Household
        self._hh = {h: (cw or iw, sc) for h, cw, iw, sc in self.db.query(
            Household.hh_id, Household.current_ward_id, Household.issued_ward_id, Household.site_code)}

    def hh_info(self, hh_id):
        if self._hh is None:
            self._load_hh()
        return self._hh.get(hh_id, (None, None))

    def households(self) -> dict:
        if self._hh is None:
            self._load_hh()
        return self._hh

    def person_info(self, pid) -> dict:
        if self._person is None:
            from ..models import Person
            self._person = {p: {"age": a, "sex": s, "hh_id": h, "site_code": sc} for p, a, s, h, sc in self.db.query(
                Person.person_id, Person.age, Person.sex, Person.hh_id, Person.site_code)}
        return self._person.get(pid) or {}

    def ward_site(self, wid):
        if self._ward is None:
            from ..models import GeoWard
            self._ward = {w: (sc, l) for w, sc, l in self.db.query(GeoWard.id, GeoWard.site_code, GeoWard.lsgi_id)}
        return (self._ward.get(wid) or (None, None))[0]

    def source_ward(self, sid):
        if self._source is None:
            from ..models import WaterSource
            self._source = dict(self.db.query(WaterSource.source_id, WaterSource.ward_id))
        return self._source.get(sid)


def normalise(d: registry.ObsDef, raw: dict, ctx: Ctx, module: str) -> tuple[dict | None, str | None]:
    """(row, None) or (None, reason)."""
    et, eid, ref = raw.get("entity_type"), raw.get("entity_id"), raw.get("source_ref")
    if not et or eid in (None, "") or not ref:
        return None, "incomplete"
    if et not in d.entity_types:
        return None, "entity_type"
    vnum = vtext = vbool = None
    val = raw.get("value")
    if d.type == "num":
        v = raw.get("value_num", val)
        try:
            vnum = None if v in (None, "") else float(v)
        except (TypeError, ValueError):
            return None, "bad_value"
        if vnum is None:
            return None, "empty"
    elif d.type == "bool":
        v = raw.get("value_bool", val)
        if v is None or v == "":
            return None, "empty"
        vbool = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "y", "t")
    else:
        v = raw.get("value_text", val)
        if v is None or str(v).strip() == "":
            return None, "empty"
        vtext = str(v).strip()[:80]
        if looks_personal(vtext):
            return None, "pii_blocked"
    if raw.get("value_num") is not None and d.type != "num":     # e.g. a text code with a score beside it
        try:
            vnum = float(raw["value_num"])
        except (TypeError, ValueError):
            pass
    if d.type == "text" and raw.get("value_bool") is not None:
        vbool = bool(raw["value_bool"])
    eid = str(eid)[:40]
    ward_id, site = raw.get("ward_id"), raw.get("site_code")
    hh = raw.get("hh_id") or (eid if et == "household" else None)
    pinfo = ctx.person_info(raw.get("person_id") or (eid if et == "person" else None)) \
        if (et == "person" or raw.get("person_id")) else {}
    if not hh and pinfo.get("hh_id"):
        hh = pinfo["hh_id"]
    if hh:
        hw, hs = ctx.hh_info(hh)
        ward_id = ward_id or hw
        site = site or hs
    if et == "ward" and ward_id is None:
        try:
            ward_id = int(eid)
        except ValueError:
            pass
    if et == "source" and ward_id is None:
        ward_id = ctx.source_ward(eid)
    site = site or pinfo.get("site_code") or (ctx.ward_site(ward_id) if ward_id else None)
    age, sex = raw.get("age"), raw.get("sex")
    if et == "person" or raw.get("person_id"):
        age = age if age is not None else pinfo.get("age")
        sex = sex or pinfo.get("sex")
    return {"module": module, "entity_type": et, "entity_id": eid, "ward_id": int(ward_id) if ward_id else None,
            "site_code": (site or None) and str(site)[:8], "observed_at": to_dt(raw.get("observed_at")),
            "code": d.code, "value_num": vnum, "value_text": vtext, "value_bool": vbool,
            "unit": ((raw.get("unit") or d.unit) or None) and str(raw.get("unit") or d.unit)[:16], "age_band": age_band(age),
            "sex": (str(sex).lower()[:1] if sex else None), "source_ref": str(ref)[:120]}, None


def _upsert(db: Session, module: str, produced: dict, prune: bool, prune_prefix: str | None = None) -> dict:
    """produced: {(source_ref, code): row}. Inserts new, updates changed, optionally deletes the rest."""
    q = db.query(BrainObservation.id, BrainObservation.source_ref, BrainObservation.code,
                 *[getattr(BrainObservation, c) for c in COMPARE]).filter(BrainObservation.module == module)
    if prune_prefix:
        q = q.filter(BrainObservation.source_ref.like(f"{prune_prefix}%"))
    existing = {(r[1], r[2]): r for r in q}
    now = datetime.utcnow()
    ins, upd = [], []
    for key, row in produced.items():
        old = existing.get(key)
        if old is None:
            ins.append({**row, "created_at": now, "updated_at": now})
        elif tuple(old[3:]) != tuple(row[c] for c in COMPARE):
            upd.append({"id": old[0], **{c: row[c] for c in COMPARE}, "updated_at": now})
    for chunk in registry.iter_chunks(ins, 1000):
        db.execute(insert(BrainObservation), chunk)
    for chunk in registry.iter_chunks(upd, 1000):
        db.execute(update(BrainObservation), chunk)
    gone = [r[0] for k, r in existing.items() if k not in produced] if prune else []
    for chunk in registry.iter_chunks(gone, 500):
        db.execute(delete(BrainObservation).where(BrainObservation.id.in_(chunk)))
    return {"inserted": len(ins), "updated": len(upd), "deleted": len(gone), "unchanged":
            len(produced) - len(ins) - len(upd)}


def _collect(md_name: str, defs: dict, raws, ctx: Ctx) -> tuple[dict, dict]:
    produced, skipped = {}, {}
    for raw in raws:
        d = defs.get(raw.get("code"))
        if d is None:
            skipped["unknown_code"] = skipped.get("unknown_code", 0) + 1
            continue
        row, why = normalise(d, raw, ctx, md_name)
        if row is None:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        produced[(row["source_ref"], row["code"])] = row
    return produced, skipped


def _refresh_links(db: Session, md: registry.ModuleDef, ctx: Ctx) -> int:
    seen = {}
    for ln in md.links(ctx) or ():
        if not ln.get("a_id") or not ln.get("b_id"):
            continue
        row = {"module": md.name, "a_type": ln["a_type"], "a_id": str(ln["a_id"])[:40], "b_type": ln["b_type"],
               "b_id": str(ln["b_id"])[:40], "relation": ln.get("relation"), "from_date": to_dt(ln.get("from_date")),
               "to_date": to_dt(ln.get("to_date"))}
        seen[(row["a_type"], row["a_id"], row["b_type"], row["b_id"], row["from_date"])] = row
    db.execute(delete(BrainEntityLink).where(BrainEntityLink.module == md.name))
    for chunk in registry.iter_chunks(list(seen.values()), 1000):
        db.execute(insert(BrainEntityLink), chunk)
    return len(seen)


def refresh(db: Session, since: date | None = None, modules: list | None = None, actor: str = "job",
            via: str = "job") -> dict:
    """Pull every registered module (or the named ones). Idempotent: running it twice changes nothing."""
    regs = registry.discover()
    registry.sync(db)
    ctx = Ctx(db, since)
    out = {"since": since.isoformat() if since else None, "modules": {}}
    for name, md in regs.items():
        if modules and name not in modules:
            continue
        if md.stored or not md.extract:
            continue
        try:
            defs = {d.code: d for d in md.defs(db)}
            produced, skipped = _collect(name, defs, md.extract(ctx), ctx)
            res = _upsert(db, name, produced, prune=since is None)
            res["skipped"] = skipped
            if md.links:
                res["links"] = _refresh_links(db, md, ctx)
            db.commit()
        except Exception as exc:          # one broken module must not stop the others
            db.rollback()
            res = {"error": f"{type(exc).__name__}: {exc}"[:300]}
        row = db.get(BrainModule, name)
        if row:
            row.last_refresh, row.last_result = datetime.utcnow(), res
            row.rows = db.query(func.count(BrainObservation.id)).filter(BrainObservation.module == name).scalar() or 0
        out["modules"][name] = res
        db.commit()
    audit(db, actor, "refresh", None, {"since": out["since"], "modules": {k: {x: v for x, v in r.items() if x != "skipped"}
                                                                         for k, r in out["modules"].items()}}, via=via)
    db.commit()
    return out


def auto_since(db: Session, overlap_days: int = 3) -> date | None:
    """For the hourly job: the oldest module refresh minus an overlap, or None (full) if any module never ran."""
    regs = [n for n, md in registry.discover().items() if not md.stored and md.extract]
    rows = {r.name: r.last_refresh for r in db.query(BrainModule).filter(BrainModule.name.in_(regs))}
    if not regs or any(rows.get(n) is None for n in regs):
        return None
    return (min(rows.values()) - timedelta(days=overlap_days)).date()


def write_rows(db: Session, module: str, raws, defs: dict, prune_prefix: str | None = None) -> dict:
    """Upsert rows for a stored module (external dataset, model outputs). With prune_prefix, rows of this module whose
    source_ref starts with it and that are not in `raws` are deleted (a model run replaces its previous output)."""
    ctx = Ctx(db)
    produced, skipped = _collect(module, defs, raws, ctx)
    res = _upsert(db, module, produced, prune=prune_prefix is not None, prune_prefix=prune_prefix)
    res["skipped"] = skipped
    row = db.get(BrainModule, module)
    if row:
        db.flush()
        row.rows = db.query(func.count(BrainObservation.id)).filter(BrainObservation.module == module).scalar() or 0
        row.last_refresh, row.last_result = datetime.utcnow(), {k: v for k, v in res.items()}
    return res
