"""Query engine over brain_observation: measures x group-bys x filters x cohorts, with role visibility per code
and small-cell suppression for roles that do not see names.

Spec (POST /api/brain/query):
  {"measures": [{"code": "camp.sbp", "agg": "mean"},
                {"code": "camp.bp_high", "agg": "share_true"},
                {"code": "illness.diarrhoea", "agg": "rate", "op": "true", "denominator": "person.registered", "per": 1000},
                {"code": "water.tds", "agg": "median", "as": "tds_median", "latest_per_entity": true}],
   "group_by": ["ward", "month", {"code": "water.unsafe"}, {"code": "water.tds", "bins": [500, 1000]}],
   "filters": [{"dimension": "age_band", "op": "in", "value": ["60-74", "75+"]},
               {"code": "water.unsafe", "op": "true", "days": 30}],
   "date_from": "2026-06-01", "date_to": "2026-12-31",
   "cohort": {"entity_type": "household",
              "all": [{"code": "water.unsafe", "op": "true"}, {"code": "illness.diarrhoea", "op": "true", "days": 14}],
              "any": [], "none": []}}

Aggregations: count (rows), count_entities, sum, mean, median, min, max, share_true (share of rows meeting the
measure's op, or true for a yes/no code), rate (entities meeting the op per `per` entities of `denominator`).
A measure's optional op/value (eq ne gt ge lt le in nin between true false exists) restricts what is counted.
Group-bys: ward lsgi site month week year age_band sex module entity_type value code, or {"code": X} (the
entity's latest value of another code, through person-household-ward-source links), optionally with "bins".
Code filters and cohort conditions keep only entities (mapped through links) that have a matching observation in
the window ("days" counts back from date_to). Dimension filters act on rows.
"""
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from . import registry
from .engine import to_dt
from .tables import BrainEntityLink, BrainObservation

SUPPRESS_BELOW = 5
DIMENSIONS = ("ward", "lsgi", "site", "month", "week", "year", "age_band", "sex", "module", "entity_type", "value",
              "code")
TIME_DIMS = {"month", "week", "year"}
AGGS = ("count", "count_entities", "sum", "mean", "median", "min", "max", "share_true", "rate")
OPS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "nin", "between", "true", "false", "exists")
MAX_MEASURES, MAX_GROUPS, MAX_ROWS = 12, 4, 5000
COLS = (BrainObservation.entity_type, BrainObservation.entity_id, BrainObservation.ward_id, BrainObservation.site_code,
        BrainObservation.observed_at, BrainObservation.value_num, BrainObservation.value_text,
        BrainObservation.value_bool, BrainObservation.age_band, BrainObservation.sex, BrainObservation.module,
        BrainObservation.code)
ET, EID, WARD, SITE, AT, VNUM, VTEXT, VBOOL, AGE, SEX, MOD, CODE = range(12)


class QueryError(ValueError):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


class Viewer:
    """Who is asking: role, PII rights, site and ward limits, and (partners) the codes the key may read."""

    def __init__(self, role, username, pii=False, sites=None, wards=None, partner=False, codes=None):
        self.role, self.username, self.pii = role, username, pii
        self.sites, self.wards, self.partner, self.codes = sites, wards, partner, codes

    @classmethod
    def of(cls, db: Session, p) -> "Viewer":
        from ..onboarding_scope import ward_scope
        try:
            wards = ward_scope(db, p)
        except Exception:
            db.rollback()
            wards = None
        return cls(p.role, p.username, p.pii, p.sites, wards)

    @classmethod
    def partner_key(cls, key) -> "Viewer":
        codes = None if "*" in (key.scopes or []) else set(key.scopes or [])
        return cls("scientist", f"key:{key.id}", False, None, None, partner=True, codes=codes)

    def sees(self, d: registry.ObsDef) -> bool:
        if self.partner:
            return (not d.pii and not d.experimental and "scientist" in d.roles
                    and (self.codes is None or d.code in self.codes))
        return d.visible_to(self.role)

    @property
    def suppressed(self) -> bool:
        return self.partner or not self.pii


# ------------------------------------------------------------------ helpers

def _d(v):
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise QueryError(f"Date not understood: {v} (use YYYY-MM-DD).")


def _value(row, d: registry.ObsDef):
    if d.type == "num":
        return row[VNUM]
    if d.type == "bool":
        return row[VBOOL]
    return row[VTEXT]


def _num(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    return v if isinstance(v, (int, float)) else None


def _coerce(x, d):
    if d.type == "num":
        try:
            return float(x)
        except (TypeError, ValueError):
            raise QueryError(f"{d.code}: '{x}' is not a number.")
    if d.type == "bool":
        return x if isinstance(x, bool) else str(x).lower() in ("1", "true", "yes")
    return str(x)


def predicate(op: str | None, value, d: registry.ObsDef):
    """A function of the row's typed value. None op: true for yes/no codes, any value otherwise."""
    if op is None:
        return (lambda v: v is True) if d.type == "bool" else (lambda v: v is not None)
    if op not in OPS:
        raise QueryError(f"Unknown op '{op}'. Use one of: {', '.join(OPS)}.")
    if op == "exists":
        return lambda v: v is not None
    if op == "true":
        return lambda v: v is True
    if op == "false":
        return lambda v: v is False
    if op in ("in", "nin"):
        vals = {_coerce(x, d) for x in (value if isinstance(value, list) else [value])}
        return (lambda v: v in vals) if op == "in" else (lambda v: v is not None and v not in vals)
    if op == "between":
        if not isinstance(value, list) or len(value) != 2:
            raise QueryError("between needs [low, high].")
        lo, hi = _coerce(value[0], d), _coerce(value[1], d)
        return lambda v: v is not None and lo <= v <= hi
    x = _coerce(value, d)
    import operator
    fn = {"eq": operator.eq, "ne": operator.ne, "gt": operator.gt, "ge": operator.ge, "lt": operator.lt,
          "le": operator.le}[op]

    def test(v):
        if v is None:
            return False
        try:
            return fn(v, x)
        except TypeError:
            return False
    return test


def _week(dt):
    d = dt.date() if isinstance(dt, datetime) else dt
    return (d - timedelta(days=d.weekday())).isoformat()


# ------------------------------------------------------------------ the engine

class Engine:
    def __init__(self, db: Session, viewer: Viewer):
        self.db, self.v = db, viewer
        self.defs = registry.all_defs(db)
        self._wards = None
        self._adj = None
        self._rows = {}

    # ---- lookups
    def wards(self):
        if self._wards is None:
            from ..models import GeoLsgi, GeoWard
            lsgi = {l.id: l for l in self.db.query(GeoLsgi)}
            self._wards = {}
            for w in self.db.query(GeoWard):
                lg = lsgi.get(w.lsgi_id)
                no = int(w.ward_no) if str(w.ward_no).isdigit() else w.ward_no
                name = f" {w.name_en}" if w.name_en and not w.name_en.lower().startswith("ward") else ""
                self._wards[w.id] = {"site": w.site_code, "lsgi": w.lsgi_id,
                                     "label": f"{lg.name_en if lg else ''} ward {no}{name}".strip(),
                                     "lsgi_label": lg.name_en if lg else None}
        return self._wards

    def defn(self, code) -> registry.ObsDef:
        d = self.defs.get(code)
        if d is None:
            raise QueryError(f"Unknown code '{code}'. See GET /api/brain/catalog.", 400)
        if not self.v.sees(d):
            raise QueryError(f"Your role cannot see '{code}'.", 403)
        return d

    def in_scope(self, row) -> bool:
        v = self.v
        if row[ET] == "region" and row[WARD] is None and (v.sites is None or row[SITE] is None or row[SITE] in v.sites):
            return True
        if v.wards is not None:
            return row[WARD] in v.wards
        if v.sites is None:
            return True
        if row[SITE] and row[SITE] in v.sites:
            return True
        w = self.wards().get(row[WARD]) if row[WARD] else None
        return bool(w and w["site"] in v.sites)

    def rows(self, code, date_from=None, date_to=None):
        """Visible, in-scope rows for one code (date window applies to temporal codes only)."""
        d = self.defn(code)
        key = (code, date_from, date_to) if d.temporal else (code, None, None)
        if key in self._rows:
            return self._rows[key]
        q = self.db.query(*COLS).filter(BrainObservation.code == code)
        if d.temporal:
            if date_from:
                q = q.filter(BrainObservation.observed_at >= to_dt(date_from))
            if date_to:
                q = q.filter(BrainObservation.observed_at < to_dt(date_to + timedelta(days=1)))
        out = [tuple(r) for r in q if self.in_scope(r)]
        self._rows[key] = out
        return out

    # ---- links
    def adj(self):
        if self._adj is None:
            self._adj = defaultdict(set)
            for a_t, a_i, b_t, b_i in self.db.query(BrainEntityLink.a_type, BrainEntityLink.a_id, BrainEntityLink.b_type,
                                                    BrainEntityLink.b_id):
                self._adj[(a_t, a_i)].add((b_t, b_i))
                self._adj[(b_t, b_i)].add((a_t, a_i))
        return self._adj

    def mapped(self, etype, eid, target) -> set:
        """Ids of `target` type linked to (etype, eid): itself, direct links, or through one household/person hop."""
        if etype == target:
            return {eid}
        adj = self.adj()
        n1 = adj.get((etype, eid), set())
        out = {i for t, i in n1 if t == target}
        if not out:
            for t, i in n1:
                if t in ("household", "person"):
                    out |= {j for tt, j in adj.get((t, i), set()) if tt == target}
        return out

    # ---- cohorts
    def cond_entities(self, cond: dict, target: str, date_from, date_to) -> set:
        code = cond.get("code")
        if not code:
            raise QueryError("A cohort condition needs a code.")
        d = self.defn(code)
        pred = predicate(cond.get("op"), cond.get("value"), d)
        f, t = date_from, date_to
        if cond.get("days") is not None:
            t = _d(cond.get("date_to")) or date_to or date.today()
            f = t - timedelta(days=int(cond["days"]))
        else:
            f, t = _d(cond.get("date_from")) or f, _d(cond.get("date_to")) or t
        out = set()
        for r in self.rows(code, f, t):
            if not pred(_value(r, d)):
                continue
            if target == "ward":
                if r[WARD] is not None:
                    out.add(str(r[WARD]))
            else:
                out |= self.mapped(r[ET], r[EID], target)
        return out

    def cohort_set(self, cohort: dict, target: str, date_from, date_to):
        """(include set or None for 'no positive condition', exclude set) for entities of type `target`."""
        if not cohort:
            return None
        cache = self.__dict__.setdefault("_cohort_cache", {})
        if target in cache:
            return cache[target]
        include = None
        for cond in cohort.get("all") or []:
            s = self.cond_entities(cond, target, date_from, date_to)
            include = s if include is None else include & s
        if cohort.get("any"):
            u = set()
            for cond in cohort["any"]:
                u |= self.cond_entities(cond, target, date_from, date_to)
            include = u if include is None else include & u
        exclude = set()
        for cond in cohort.get("none") or []:
            exclude |= self.cond_entities(cond, target, date_from, date_to)
        cache[target] = (include, exclude)
        return cache[target]

    def row_in(self, row, target, members) -> bool:
        if members is None:
            return True
        include, exclude = members
        ids = ({str(row[WARD])} if row[WARD] is not None else set()) if target == "ward" \
            else self.mapped(row[ET], row[EID], target)
        if include is not None and not (ids & include):
            return False
        return not (ids & exclude)

    # ---- attributes for group_by {"code": X}
    def attribute(self, code, date_from, date_to):
        d = self.defn(code)
        latest = {}
        for r in self.rows(code, date_from, date_to):
            k = (r[ET], r[EID])
            at = r[AT] or datetime.min
            if k not in latest or at >= latest[k][0]:
                latest[k] = (at, _value(r, d))
        return d, latest

    def attr_value(self, row, d, latest):
        if (row[ET], row[EID]) in latest:
            return latest[(row[ET], row[EID])][1]
        best = None
        for t in d.entity_types:
            for i in self.mapped(row[ET], row[EID], t):
                hit = latest.get((t, i))
                if hit and (best is None or hit[0] >= best[0]):
                    best = hit
        return best[1] if best else None


def _bin(v, bins):
    if v is None:
        return None
    v = _num(v)
    if v is None:
        return None
    edges = sorted(float(b) for b in bins)
    if v < edges[0]:
        return f"<{edges[0]:g}"
    for lo, hi in zip(edges, edges[1:]):
        if lo <= v < hi:
            return f"{lo:g}-{hi:g}"
    return f">={edges[-1]:g}"


def run(db: Session, viewer: Viewer, spec: dict) -> dict:
    eng = Engine(db, viewer)
    measures = spec.get("measures") or []
    if not measures or len(measures) > MAX_MEASURES:
        raise QueryError(f"Give 1-{MAX_MEASURES} measures.")
    group_by = spec.get("group_by") or []
    if len(group_by) > MAX_GROUPS:
        raise QueryError(f"Group by at most {MAX_GROUPS} dimensions.")
    date_from, date_to = _d(spec.get("date_from")), _d(spec.get("date_to"))
    cohort = spec.get("cohort") or None
    cohort_type = (cohort or {}).get("entity_type", "household") if cohort else None
    if cohort_type and cohort_type not in registry.ENTITY_TYPES:
        raise QueryError(f"cohort.entity_type must be one of {', '.join(registry.ENTITY_TYPES)}.")

    # group-by resolvers
    gb_keys, resolvers, gb_attr_codes = [], [], set()
    for g in group_by:
        if isinstance(g, str) and g.startswith("code:"):
            g = {"code": g[5:]}
        if isinstance(g, dict) and g.get("code"):
            d, latest = eng.attribute(g["code"], None, date_to)
            gb_attr_codes.add(g["code"])
            bins = g.get("bins")
            name = g.get("as") or (f"{g['code']}:bins" if bins else g["code"])

            def res(row, d=d, latest=latest, bins=bins):
                v = eng.attr_value(row, d, latest)
                return _bin(v, bins) if bins else v
            gb_keys.append(name)
            resolvers.append((name, res, False))
            continue
        dim = g if isinstance(g, str) else (g or {}).get("dimension")
        if dim not in DIMENSIONS:
            raise QueryError(f"Unknown group_by '{g}'. Use {', '.join(DIMENSIONS)} or {{\"code\": ...}}.")
        gb_keys.append(dim)
        resolvers.append((dim, _dim_fn(eng, dim), dim in TIME_DIMS))

    # row filters by dimension; code filters become cohort-like conditions on each row's own entity type
    dim_filters, code_filters = [], []
    for f in spec.get("filters") or []:
        if f.get("code"):
            eng.defn(f["code"])
            code_filters.append(f)
        elif f.get("dimension") in DIMENSIONS:
            dim_filters.append((_dim_fn(eng, f["dimension"]), _dim_pred(f)))
        else:
            raise QueryError(f"A filter needs a code or a dimension ({', '.join(DIMENSIONS)}).")

    def keep(row):
        for fn, pr in dim_filters:
            if not pr(fn(row)):
                return False
        if row[ET] != "region":
            for f in code_filters:
                cache = eng.__dict__.setdefault("_cf", {})
                k = (id(f), row[ET])
                if k not in cache:
                    cache[k] = eng.cond_entities(f, row[ET] if row[ET] != "ward" else "ward", date_from, date_to)
                ids = {str(row[WARD])} if row[ET] == "ward" else {row[EID]}
                if not (ids & cache[k]):
                    return False
        if cohort:
            return eng.row_in(row, cohort_type, eng.cohort_set(cohort, cohort_type, date_from, date_to))
        return True

    def gkey(row, drop_time=False):
        return tuple("*" if (drop_time and is_t) else fn(row) for _n, fn, is_t in resolvers)

    groups = defaultdict(dict)       # gkey -> {mkey: result}
    meta_measures, notes, any_suppressed = [], [], False
    for m in measures:
        code, agg = m.get("code"), m.get("agg", "count")
        if agg not in AGGS:
            raise QueryError(f"Unknown agg '{agg}'. Use one of: {', '.join(AGGS)}.")
        d = eng.defn(code)
        mkey = m.get("as") or f"{code}:{agg}"
        pred = predicate(m.get("op"), m.get("value"), d) if (m.get("op") or agg in ("share_true", "rate")) else None
        rows = [r for r in eng.rows(code, date_from, date_to) if keep(r)]
        if m.get("latest_per_entity"):
            last = {}
            for r in rows:
                k = (r[ET], r[EID])
                if k not in last or (r[AT] or datetime.min) >= (last[k][AT] or datetime.min):
                    last[k] = r
            rows = list(last.values())
        by = defaultdict(list)
        for r in rows:
            by[gkey(r)].append(r)
        denom = None
        if agg == "rate" and m.get("denominator"):
            dd = eng.defn(m["denominator"])
            denom = defaultdict(set)
            drop = not dd.temporal
            for r in eng.rows(dd.code, date_from, date_to):
                if keep(r):
                    denom[gkey(r, drop_time=drop)].add((r[ET], r[EID]))
            if drop and any(t for _n, _f, t in resolvers):
                notes.append(f"{mkey}: denominator {dd.code} is a current state; the same denominator is used for "
                             "every time period.")
        per = float(m.get("per", 1000)) if agg == "rate" else None
        all_keys = set(by) | (set(groups) if group_by else set())
        if denom is not None and not any("*" in k for k in denom):
            all_keys |= set(denom)              # groups with a denominator but no cases: rate 0
        if not group_by:
            all_keys = {()}
        for gk in all_keys:
            rs = by.get(gk, [])
            ents = {(r[ET], r[EID]) for r in rs}
            vals = [_value(r, d) for r in rs]
            hits = [r for r, v in zip(rs, vals) if (pred is None or pred(v))]
            hit_vals = [_value(r, d) for r in hits]
            nums = [x for x in (_num(v) for v in (hit_vals if m.get("op") else vals)) if x is not None]
            numer = len({(r[ET], r[EID]) for r in hits})
            val = None
            if agg == "count":
                val = len(hits)
            elif agg == "count_entities":
                val = numer
            elif agg in ("sum", "mean", "median", "min", "max") and nums:
                val = {"sum": sum, "mean": statistics.fmean, "median": statistics.median, "min": min,
                       "max": max}[agg](nums)
            elif agg == "share_true" and rs:
                val = len(hits) / len(rs)
            elif agg == "rate":
                if denom is not None:
                    dk = tuple("*" if t else k for k, (_n, _f, t) in zip(gk, resolvers)) if not eng.defn(
                        m["denominator"]).temporal else gk
                    den = len(denom.get(dk, set()))
                else:
                    den = len(ents)
                val = (numer / den * per) if den else None
                n_den = den
            if isinstance(val, float):
                val = round(val, 4)
            n = len(ents) if agg != "rate" else (n_den if denom is not None else len(ents))
            sup = False
            if viewer.suppressed and d.count_value:
                sup = isinstance(val, (int, float)) and 0 < val < SUPPRESS_BELOW
            elif viewer.suppressed and d.suppress:
                small_num = agg in ("count", "count_entities", "share_true", "rate") and 0 < numer < SUPPRESS_BELOW
                if (0 < n < SUPPRESS_BELOW) or small_num:
                    sup = True
            cell = groups[gk]
            cell[mkey] = None if sup else val
            cell.setdefault("_n", {})[mkey] = None if sup else n
            if sup:
                cell.setdefault("_suppressed", []).append(mkey)
                any_suppressed = True
        meta_measures.append({"key": mkey, "code": code, "agg": agg, "label_en": d.label_en, "label_ml": d.label_ml,
                              "unit": d.unit, "type": d.type, "experimental": d.experimental,
                              "op": m.get("op"), "value": m.get("value"), "denominator": m.get("denominator"),
                              "per": per})

    out_rows = []
    wards = eng.wards()
    for gk, cell in groups.items():
        row = {}
        for (name, _fn, _t), k in zip(resolvers, gk):
            row[name] = k
            if name == "ward" and k is not None:
                row["ward_label"] = wards.get(k, {}).get("label")
            if name == "lsgi" and k is not None:
                row["lsgi_label"] = next((w["lsgi_label"] for w in wards.values() if w["lsgi"] == k), None)
        for mm in meta_measures:
            row[mm["key"]] = cell.get(mm["key"])
        row["n"] = cell.get("_n", {})
        row["suppressed"] = cell.get("_suppressed", [])
        out_rows.append(row)
    out_rows.sort(key=lambda r: tuple("" if r.get(k) is None else str(r.get(k)) for k in gb_keys))
    truncated = len(out_rows) > MAX_ROWS
    return {"rows": out_rows[:MAX_ROWS],
            "meta": {"measures": meta_measures, "group_by": gb_keys, "date_from": date_from, "date_to": date_to,
                     "cohort": cohort, "filters": spec.get("filters") or [], "role": viewer.role,
                     "suppression": {"applies": viewer.suppressed, "threshold": SUPPRESS_BELOW,
                                     "any_suppressed": any_suppressed,
                                     "rule": "cells describing 1-4 people/households are hidden for roles without names"},
                     "row_count": len(out_rows), "truncated": truncated, "notes": notes,
                     "generated_at": datetime.utcnow().isoformat(timespec="seconds")}}


def _dim_fn(eng: Engine, dim: str):
    wards = eng.wards
    if dim == "ward":
        return lambda r: r[WARD]
    if dim == "lsgi":
        return lambda r: (wards().get(r[WARD]) or {}).get("lsgi") if r[WARD] else None
    if dim == "site":
        return lambda r: r[SITE] or ((wards().get(r[WARD]) or {}).get("site") if r[WARD] else None)
    if dim == "month":
        return lambda r: r[AT].strftime("%Y-%m") if r[AT] else None
    if dim == "week":
        return lambda r: _week(r[AT]) if r[AT] else None
    if dim == "year":
        return lambda r: r[AT].year if r[AT] else None
    if dim == "age_band":
        return lambda r: r[AGE]
    if dim == "sex":
        return lambda r: r[SEX]
    if dim == "module":
        return lambda r: r[MOD]
    if dim == "entity_type":
        return lambda r: r[ET]
    if dim == "code":
        return lambda r: r[CODE]
    if dim == "value":
        return lambda r: r[VTEXT] if r[VTEXT] is not None else (r[VBOOL] if r[VBOOL] is not None else r[VNUM])
    raise QueryError(f"Unknown dimension {dim}")


def _dim_pred(f: dict):
    op, value = f.get("op", "eq"), f.get("value")
    vals = value if isinstance(value, list) else [value]
    norm = lambda x: None if x is None else str(x)          # noqa: E731  (ward ids arrive as numbers or strings)
    if op == "eq":
        return lambda v: norm(v) == norm(value)
    if op == "ne":
        return lambda v: norm(v) != norm(value)
    if op == "in":
        s = {norm(x) for x in vals}
        return lambda v: norm(v) in s
    if op == "nin":
        s = {norm(x) for x in vals}
        return lambda v: norm(v) not in s
    if op == "exists":
        return lambda v: v is not None
    if op in ("ge", "le", "gt", "lt", "between"):
        lo, hi = (vals[0], vals[1]) if op == "between" else (value, value)

        def test(v):
            if v is None:
                return False
            try:
                a, x, y = float(v), float(lo), float(hi)
            except (TypeError, ValueError):
                a, x, y = str(v), str(lo), str(hi)          # months and weeks compare as ISO strings
            return {"ge": a >= x, "le": a <= y, "gt": a > x, "lt": a < y, "between": x <= a <= y}[op]
        return test
    raise QueryError(f"Unknown op '{op}' for a dimension filter.")


# ------------------------------------------------------------------ catalog and timeline

def catalog(db: Session, viewer: Viewer) -> dict:
    from sqlalchemy import func
    eng = Engine(db, viewer)
    stats = {}
    for code, n, n_ent, t0, t1, v0, v1 in db.query(
            BrainObservation.code, func.count(BrainObservation.id),
            func.count(func.distinct(BrainObservation.entity_id)), func.min(BrainObservation.observed_at),
            func.max(BrainObservation.observed_at), func.min(BrainObservation.value_num),
            func.max(BrainObservation.value_num)).group_by(BrainObservation.code):
        stats[code] = {"rows": n, "entities": n_ent, "first": t0, "last": t1, "min": v0, "max": v1}
    codes = []
    for code, d in sorted(eng.defs.items()):
        if not viewer.sees(d):
            continue
        st = stats.get(code, {"rows": 0})
        if viewer.suppressed and d.suppress:          # exact counts and extremes of small cells are not shown
            st = {**st, "min": None if st.get("entities", 0) < SUPPRESS_BELOW else st.get("min"),
                  "max": None if st.get("entities", 0) < SUPPRESS_BELOW else st.get("max")}
        aggs = ["count", "count_entities", "rate"] + (["sum", "mean", "median", "min", "max"] if d.type == "num" else []) \
            + (["share_true"] if d.type == "bool" else [])
        codes.append({**{k: v for k, v in d.to_dict().items() if k not in ("roles",)}, "aggs": aggs, "stats": st})
    from ..models import Site
    wards = eng.wards()
    if viewer.wards is not None:
        wards = {k: v for k, v in wards.items() if k in viewer.wards}
    elif viewer.sites is not None:
        wards = {k: v for k, v in wards.items() if v["site"] in viewer.sites}
    sites = [{"code": s.code, "label": s.label} for s in db.query(Site).order_by(Site.code)
             if viewer.sites is None or s.code in viewer.sites]
    lsgis = {}
    for w in wards.values():
        if w["lsgi"]:
            lsgis[w["lsgi"]] = w["lsgi_label"]
    from .engine import AGE_BANDS
    mods = [{"name": md.name, "label_en": md.label_en, "label_ml": md.label_ml, "entities": list(md.entities),
             "kind": md.kind} for md in registry.discover().values()]
    return {"role": viewer.role, "suppression": {"applies": viewer.suppressed, "threshold": SUPPRESS_BELOW},
            "modules": mods, "codes": codes, "aggs": list(AGGS), "ops": list(OPS),
            "entity_types": list(registry.ENTITY_TYPES),
            "dimensions": {"ward": [{"id": k, "label": v["label"], "lsgi": v["lsgi"], "site": v["site"]}
                                    for k, v in sorted(wards.items())],
                           "lsgi": [{"id": k, "label": v} for k, v in sorted(lsgis.items())],
                           "site": sites, "age_band": [b[2] for b in AGE_BANDS], "sex": ["m", "f", "o"],
                           "month": "YYYY-MM", "week": "YYYY-MM-DD (Monday)", "year": "YYYY",
                           "module": [m["name"] for m in mods], "entity_type": list(registry.ENTITY_TYPES),
                           "value": "the observation's own value", "code": "the observation code"},
            "names_ml_note": "Malayalam labels are machine-assisted; English is the reference."}


TIMELINE_TYPES = ("person", "household")


def timeline(db: Session, viewer: Viewer, etype: str, eid: str, limit: int = 1000) -> dict:
    """Everything the brain knows about one person or household (and the linked household / members), newest first.
    PII roles only (enforced by the router); codes the role cannot see are left out."""
    if etype not in TIMELINE_TYPES:
        raise QueryError(f"Timelines are for {', '.join(TIMELINE_TYPES)}.")
    eng = Engine(db, viewer)
    adj = eng.adj()
    related = {(etype, eid)}
    for t, i in adj.get((etype, eid), set()):
        if t in ("person", "household"):
            related.add((t, i))
    obs = []
    from sqlalchemy import and_, or_
    conds = [and_(BrainObservation.entity_type == t, BrainObservation.entity_id == i) for t, i in related]
    q = db.query(BrainObservation).filter(or_(*conds)).order_by(BrainObservation.observed_at.desc()).limit(limit)
    for o in q:
        d = eng.defs.get(o.code)
        if not d or not viewer.sees(d):
            continue
        if viewer.wards is not None and o.ward_id not in viewer.wards:
            continue
        obs.append({"at": o.observed_at, "module": o.module, "code": o.code, "label_en": d.label_en,
                    "label_ml": d.label_ml, "entity_type": o.entity_type, "entity_id": o.entity_id,
                    "value": o.value_text if d.type == "text" else (o.value_bool if d.type == "bool" else o.value_num),
                    "value_num": o.value_num, "unit": o.unit, "experimental": d.experimental,
                    "source_ref": o.source_ref})
    links = [{"type": t, "id": i} for t, i in sorted(adj.get((etype, eid), set()))]
    return {"entity_type": etype, "entity_id": eid, "links": links, "observations": obs, "count": len(obs)}
