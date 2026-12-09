"""Wave 2 sampling networks: E7 canal / wastewater, E8 bathing water, E9 landing centres and markets, all districts.

Registry (w2_net_site) + schedule compliance (expected vs done per period, 'done' read from the Wave 1 pilot sample
tables and the Wave 2 seafood table) + E9 full seafood tests (histamine, formalin, heavy metals) + clam beds.
Everything configurable lives in placeholders/networks.json (all proposals until Dr Pai confirms).
Period rule: weekly = Monday-week, fortnightly = 14-day blocks from the site's first Monday, monthly = calendar month.
A closed period counts as expected if it started on or after the site's start_date; done when at least one valid sample
(or, for markets, linked sample / inspection) falls inside it. Overdue = today > last sample + interval + grace.
"""
import json
import os
import urllib.request
from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..onehealth import pilots as P
from ..onehealth.common import raise_signal
from ..onehealth.core_tables import OhFacility, OhSite
from ..onehealth.pilots_tables import PilotSample
from . import config
from .networks_tables import ClamBed, MarketFacility, MarketInspection, MarketSampleLink, NetSite, SeafoodResult

MODULE = "networks"
FREQS = ("weekly", "fortnightly", "monthly")
MATRICES = ("fish", "shellfish", "clam")


def cfg() -> dict:
    return config.load(MODULE)


def streams() -> dict:
    return cfg().get("streams", {})


def areas() -> list[dict]:
    return cfg().get("areas", {}).get("list", [])


def area_of(code: str | None) -> dict | None:
    return next((a for a in areas() if a["code"] == code), None)


def freq_days(f: str) -> tuple[int, int]:
    x = cfg()["frequencies"][f]
    return x["days"], x["grace_days"]


def placeholder_sections() -> list[str]:
    return config.placeholders(MODULE)


def _d(v, default=None) -> date | None:
    if v in (None, ""):
        return default
    return P.to_date(v)


# ---- registry -----------------------------------------------------------------------------------------

def register(db: Session, *, stream: str, ref_code: str, area: str | None, frequency: str, team: str | None,
             start: date | None, placeholder: bool, user: str | None) -> NetSite:
    """Add one site to a network. Validates and inserts a new w2_net_site row (never updates)."""
    if stream not in streams():
        raise ValueError(f"stream must be one of {', '.join(streams())}")
    if frequency not in FREQS:
        raise ValueError(f"frequency must be one of {', '.join(FREQS)}")
    if area and area_of(area) is None:
        raise ValueError(f"unknown area {area!r}")
    if db.query(NetSite).filter_by(stream=stream, ref_code=ref_code).first():
        raise ValueError(f"{ref_code} is already in the {stream} network")
    row = NetSite(stream=stream, ref_code=ref_code, area_code=area, frequency=frequency, team=(team or None) and str(team)[:40],
                  start_date=start or date.today(), placeholder=placeholder, created_by=user)
    db.add(row)
    db.flush()
    return row


def _next_code(db: Session, model, col, prefix: str, floor: int = 101) -> str:
    n = floor - 1
    for (c,) in db.query(col).filter(col.like(f"{prefix}-%")):
        tail = c.split("-", 1)[1]
        if tail.isdigit():
            n = max(n, int(tail))
    return f"{prefix}-{n + 1:03d}"


def _coord(v, lo, hi, name):
    return P._coord(v, lo, hi, name)


def add_site(db: Session, d: dict, user: str) -> NetSite:
    """API / CSV: create a site in a network. Creates a NEW oh_site (or oh_facility for markets) row; an existing
    oh_site_code / facility_code is only linked, never modified."""
    stream = (d.get("stream") or "").strip().lower()
    sc = streams().get(stream)
    if sc is None:
        raise ValueError(f"stream must be one of {', '.join(streams())}")
    freq = (d.get("frequency") or "monthly").strip().lower()
    area = (d.get("area") or d.get("area_code") or "").strip().upper() or None
    start = _d(d.get("start_date"))
    ph = str(d.get("placeholder", "")).lower() in ("1", "true", "yes")
    ref = (d.get("oh_site_code") or d.get("facility_code") or d.get("code") or "").strip() or None
    lat, lon = _coord(d.get("lat"), -90, 90, "lat"), _coord(d.get("lon"), -180, 180, "lon")
    name = (d.get("name") or "").strip()[:200]
    area_row = area_of(area)
    if stream == "market":
        fac = db.get(OhFacility, ref) if ref else None
        if ref and fac is None:
            raise ValueError(f"unknown facility {ref!r}")
        if fac is not None and fac.kind not in ("market", "slaughter"):
            raise ValueError("facility must be of kind market or slaughter")
        if fac is None:
            if not name:
                raise ValueError("name is required for a new site")
            ref = _next_code(db, OhFacility, OhFacility.code, "MKT", 101)
            db.add(OhFacility(code=ref, kind="market", name=name, district_code=(area_row or {}).get("district_code"),
                              lat=lat, lon=lon, placeholder=ph))
            db.add(MarketFacility(facility_code=ref, subtype="fish_market", area_code=area, created_by=user))
            db.flush()
    else:
        site = db.get(OhSite, ref) if ref else None
        if ref and site is None:
            raise ValueError(f"unknown site {ref!r}; leave the code empty to create a new site")
        if site is not None and site.kind != sc["oh_kind"]:
            raise ValueError(f"{ref} is a {site.kind} site, not {sc['oh_kind']}")
        if site is None:
            if not name:
                raise ValueError("name is required for a new site")
            ref = _next_code(db, OhSite, OhSite.code, sc["prefix"], 101)
            db.add(OhSite(code=ref, kind=sc["oh_kind"], name=name, lat=lat, lon=lon, placeholder=ph, data={"w2_network": True}))
            db.flush()
    return register(db, stream=stream, ref_code=ref, area=area, frequency=freq, team=d.get("team"), start=start,
                    placeholder=ph, user=user)


def seed(db: Session) -> dict:
    """Idempotent: placeholder sites from networks.json, every unregistered Wave 1 pilot site (default weekly/monthly
    schedule), and clam beds. Existing oh_site / oh_facility rows are never touched."""
    made = {"sites": 0, "linked_pilot": 0, "clam_beds": 0}
    today = date.today()
    for s in cfg().get("sites", {}).get("list", []):
        if db.query(NetSite).filter_by(stream=s["stream"], ref_code=s["code"]).first():
            continue
        sc = streams()[s["stream"]]
        ph = bool(cfg()["sites"].get("placeholder"))
        a = area_of(s.get("area"))
        if s["stream"] == "market":
            if db.get(OhFacility, s["code"]) is None:
                db.add(OhFacility(code=s["code"], kind="market", name=s["name"], district_code=(a or {}).get("district_code"),
                                  lat=s.get("lat"), lon=s.get("lon"), placeholder=ph))
            if db.get(MarketFacility, s["code"]) is None:
                db.add(MarketFacility(facility_code=s["code"], subtype=s.get("subtype", "fish_market"), area_code=s.get("area"),
                                      created_by="seed"))
        elif db.get(OhSite, s["code"]) is None:
            db.add(OhSite(code=s["code"], kind=sc["oh_kind"], name=s["name"], lat=s.get("lat"), lon=s.get("lon"),
                          placeholder=ph, data={"w2_network": True}))
        db.flush()
        register(db, stream=s["stream"], ref_code=s["code"], area=s.get("area"), frequency=s["frequency"], team=s.get("team"),
                 start=_d(s.get("start_date")), placeholder=ph, user="seed")
        made["sites"] += 1
    kind_stream = {v["oh_kind"]: k for k, v in streams().items() if v.get("oh_kind")}
    known = {(n.stream, n.ref_code) for n in db.query(NetSite)}
    for o in db.query(OhSite).filter(OhSite.kind.in_(list(kind_stream)), OhSite.active.is_(True)):
        st = kind_stream[o.kind]
        if (st, o.code) not in known:
            register(db, stream=st, ref_code=o.code, area=None, frequency="monthly", team=None, start=today,
                     placeholder=o.placeholder, user="seed")
            made["linked_pilot"] += 1
    for b in cfg().get("clam_beds", {}).get("list", []):
        if db.get(ClamBed, b["code"]) is None:
            db.add(ClamBed(code=b["code"], name=b["name"], area_code=b.get("area"), lat=b.get("lat"), lon=b.get("lon"),
                           classification=b.get("classification", "unclassified"),
                           placeholder=bool(cfg()["clam_beds"].get("placeholder"))))
            made["clam_beds"] += 1
    db.flush()
    return made


def place_of(db: Session, n: NetSite) -> dict:
    if n.stream == "market":
        f = db.get(OhFacility, n.ref_code)
        return {"name": f.name if f else n.ref_code, "lat": f.lat if f else None, "lon": f.lon if f else None, "ward_id": f.ward_id if f else None}
    s = db.get(OhSite, n.ref_code)
    return {"name": s.name if s else n.ref_code, "lat": s.lat if s else None, "lon": s.lon if s else None, "ward_id": s.ward_id if s else None}


def site_dict(db: Session, n: NetSite) -> dict:
    pl = place_of(db, n)
    a = area_of(n.area_code)
    return {"id": n.id, "stream": n.stream, "module": streams()[n.stream]["module"], "code": n.ref_code, **pl,
            "area": n.area_code, "area_name": a["name"] if a else None, "district_code": a["district_code"] if a else None,
            "frequency": n.frequency, "team": n.team, "start_date": n.start_date.isoformat(), "active": n.active,
            "placeholder": n.placeholder}


# ---- schedule and compliance -----------------------------------------------------------------------------

def period_bounds(freq: str, start: date, d: date) -> tuple[date, date]:
    if freq == "weekly":
        ps = d - timedelta(days=d.weekday())
        return ps, ps + timedelta(days=6)
    if freq == "fortnightly":
        anchor = start - timedelta(days=start.weekday())
        ps = anchor + timedelta(days=((d - anchor).days // 14) * 14)
        return ps, ps + timedelta(days=13)
    ps = d.replace(day=1)
    nxt = (ps + timedelta(days=32)).replace(day=1)
    return ps, nxt - timedelta(days=1)


def periods_between(freq: str, start: date, lo: date, hi: date) -> list[tuple[date, date]]:
    out, d = [], max(lo, start)
    while d <= hi:
        ps, pe = period_bounds(freq, start, d)
        if not out or out[-1][0] != ps:
            out.append((ps, pe))
        d = pe + timedelta(days=1)
    return out


def done_dates(db: Session, sites: list[NetSite]) -> dict:
    """(stream, ref_code) -> sorted list of dates with valid sampling. Wave 1 pilot tables are read only."""
    out: dict = {(n.stream, n.ref_code): set() for n in sites}
    codes = [n.ref_code for n in sites if n.stream != "market"]
    if codes:
        for s in db.query(PilotSample).filter(PilotSample.oh_site_code.in_(codes)):
            if P.deferred(s):
                continue
            for st in ("canal", "bathing", "landing"):
                if (st, s.oh_site_code) in out:
                    out[(st, s.oh_site_code)].add(s.collected_at.date())
        for r in db.query(SeafoodResult).filter(SeafoodResult.oh_site_code.in_(codes)):
            if ("landing", r.oh_site_code) in out:
                out[("landing", r.oh_site_code)].add(r.sampled_on)
    mk = [n.ref_code for n in sites if n.stream == "market"]
    if mk:
        links = db.query(MarketSampleLink).filter(MarketSampleLink.facility_code.in_(mk)).all()
        samples = {s.sample_code: s for s in db.query(PilotSample).filter(PilotSample.sample_code.in_([l.sample_code for l in links] or [""]))}
        for l in links:
            s = samples.get(l.sample_code)
            if s is not None and not P.deferred(s):
                out[("market", l.facility_code)].add(s.collected_at.date())
        for i in db.query(MarketInspection).filter(MarketInspection.facility_code.in_(mk)):
            out[("market", i.facility_code)].add(i.inspected_on)
        for r in db.query(SeafoodResult).filter(SeafoodResult.facility_code.in_(mk)):
            out[("market", r.facility_code)].add(r.sampled_on)
    return {k: sorted(v) for k, v in out.items()}


def compliance(db: Session, today: date | None = None, days: int = 90, area: str | None = None,
               stream: str | None = None) -> list[dict]:
    today = today or date.today()
    lo = today - timedelta(days=max(1, min(days, 730)))
    q = db.query(NetSite).filter(NetSite.active.is_(True))
    if area:
        q = q.filter(NetSite.area_code == area)
    if stream:
        q = q.filter(NetSite.stream == stream)
    sites = q.order_by(NetSite.stream, NetSite.ref_code).all()
    dd = done_dates(db, sites)
    rows = []
    for n in sites:
        dates = dd[(n.stream, n.ref_code)]
        interval, grace = freq_days(n.frequency)
        exp = done = 0
        open_done = None
        per = []
        if n.start_date <= today:
            for ps, pe in periods_between(n.frequency, n.start_date, lo, today):
                hit = any(ps <= x <= pe for x in dates)
                if pe >= today:
                    open_done = hit
                    continue
                if ps < n.start_date:
                    continue
                exp += 1
                done += 1 if hit else 0
                per.append({"start": ps.isoformat(), "done": hit})
        last = dates[-1] if dates else None
        base = (last + timedelta(days=interval)) if last else n.start_date
        over = (today - (base + timedelta(days=grace))).days
        if n.start_date > today:
            status = "not_started"
        elif over > 0:
            status = "overdue"
        elif today >= base:
            status = "due"
        else:
            status = "ok"
        pl = place_of(db, n)
        rows.append({"id": n.id, "stream": n.stream, "module": streams()[n.stream]["module"], "code": n.ref_code, "name": pl["name"],
                     "area": n.area_code, "frequency": n.frequency, "team": n.team, "start_date": n.start_date.isoformat(),
                     "expected": exp, "done": done, "pct": round(100 * done / exp) if exp else None, "open_period_done": open_done,
                     "last_sample": last.isoformat() if last else None, "next_due": base.isoformat(),
                     "overdue_days": over if status == "overdue" else 0, "status": status, "periods": per[-6:],
                     "placeholder": n.placeholder})
    return rows


def overdue(rows: list[dict]) -> list[dict]:
    return sorted((r for r in rows if r["status"] == "overdue"), key=lambda r: -r["overdue_days"])


def coverage(db: Session, rows: list[dict]) -> list[dict]:
    """Per area x stream: registered vs target, sites sampled in the window, compliance."""
    out = []
    cells: dict = {}
    for r in rows:
        c = cells.setdefault((r["area"], r["stream"]), {"sites": 0, "sampled": 0, "exp": 0, "done": 0})
        c["sites"] += 1
        c["sampled"] += 1 if r["last_sample"] else 0
        c["exp"] += r["expected"]
        c["done"] += r["done"]
    for a in areas() + [{"code": None, "name": "Unassigned", "name_ml": None, "district_code": None, "targets": {}}]:
        for st in streams():
            c = cells.get((a["code"], st), {"sites": 0, "sampled": 0, "exp": 0, "done": 0})
            tgt = a.get("targets", {}).get(st)
            if a["code"] is None and not c["sites"]:
                continue
            out.append({"area": a["code"], "area_name": a["name"], "area_name_ml": a.get("name_ml"), "district_code": a["district_code"],
                        "stream": st, "module": streams()[st]["module"], "sites": c["sites"], "target": tgt,
                        "coverage_pct": round(100 * min(c["sites"], tgt) / tgt) if tgt else None, "sampled": c["sampled"],
                        "compliance_pct": round(100 * c["done"] / c["exp"]) if c["exp"] else None})
    return out


# ---- E9 full: seafood tests ----------------------------------------------------------------------------------

def seafood_tests() -> dict:
    return cfg().get("seafood_tests", {}).get("tests", {})


def limit_for(test: str, matrix: str) -> float | None:
    lim = seafood_tests()[test]["limit"]
    return lim.get("shellfish" if matrix in ("shellfish", "clam") and "shellfish" in lim else "default")


def evaluate_seafood(test: str, matrix: str, value, result) -> dict:
    t = seafood_tests().get(test)
    if t is None:
        raise ValueError(f"unknown seafood test {test!r}; use one of {', '.join(seafood_tests())}")
    lim = limit_for(test, matrix)
    if t["kind"] == "pn":
        r = str(result if result not in (None, "") else value or "").strip().lower()
        if r not in P.POS | P.NEG:
            raise ValueError(f"{test} needs a pos / neg result")
        pos = r in P.POS
        return {"value_num": None, "result": "pos" if pos else "neg", "limit": lim, "exceeded": pos, "ratio": None}
    try:
        v = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{test} needs a numeric value")
    if v < 0:
        raise ValueError("value cannot be negative")
    return {"value_num": v, "result": None, "limit": lim, "exceeded": lim is not None and v > lim,
            "ratio": round(v / lim, 3) if lim else None}


def save_seafood(db: Session, d: dict, user: str) -> SeafoodResult:
    lot = (d.get("lot_code") or d.get("sample_code") or "").strip()
    if not lot or len(lot) > 40:
        raise ValueError("lot_code (or sample_code) is required")
    test = (d.get("test_code") or "").strip().lower()
    matrix = (d.get("matrix") or "fish").strip().lower()
    if matrix not in MATRICES:
        raise ValueError(f"matrix must be one of {', '.join(MATRICES)}")
    site, fac, bed = ((d.get(k) or "").strip() or None for k in ("oh_site_code", "facility_code", "clam_bed_code"))
    if not (site or fac or bed):
        raise ValueError("one of oh_site_code, facility_code or clam_bed_code is required")
    if site and (db.get(OhSite, site) is None or db.get(OhSite, site).kind != "landing_centre"):
        raise ValueError(f"{site} is not a landing centre")
    if fac and db.get(OhFacility, fac) is None:
        raise ValueError(f"unknown facility {fac!r}")
    if bed and db.get(ClamBed, bed) is None:
        raise ValueError(f"unknown clam bed {bed!r}")
    if bed:
        matrix = "clam"
    ev = evaluate_seafood(test, matrix, d.get("value"), d.get("result"))
    row = db.query(SeafoodResult).filter_by(lot_code=lot, test_code=test).first()
    if row is None:
        row = SeafoodResult(lot_code=lot, test_code=test)
        db.add(row)
    row.oh_site_code, row.facility_code, row.clam_bed_code, row.matrix = site, fac, bed, matrix
    row.species = (d.get("species") or None) and str(d["species"])[:60]
    row.sampled_on = _d(d.get("sampled_on"), date.today())
    row.value_num, row.result, row.limit_used, row.exceeded, row.ratio = ev["value_num"], ev["result"], ev["limit"], ev["exceeded"], ev["ratio"]
    row.unit = seafood_tests()[test].get("unit")
    row.lab, row.entered_by = (d.get("lab") or None) and str(d["lab"])[:40], user
    db.flush()
    return row


def raise_seafood(db: Session, r: SeafoodResult) -> int:
    if not r.exceeded:
        return 0
    mult = float(cfg()["seafood_tests"].get("alert_multiple", 2.0))
    sev = "alert" if (r.ratio is not None and r.ratio >= mult) else "warning"
    where: dict = {"oh_site_code": r.oh_site_code}
    if r.oh_site_code and (s := db.get(OhSite, r.oh_site_code)):
        where.update(lat=s.lat, lon=s.lon, ward_id=s.ward_id)
    elif r.facility_code and (f := db.get(OhFacility, r.facility_code)):
        where.update(lat=f.lat, lon=f.lon, ward_id=f.ward_id)
    elif r.clam_bed_code and (b := db.get(ClamBed, r.clam_bed_code)):
        where.update(lat=b.lat, lon=b.lon)
    what = f"{r.test_code} positive" if r.result == "pos" else f"{r.test_code} {r.value_num:g} {r.unit or ''} over limit {r.limit_used:g}"
    raise_signal(db, source_module="E9", dedup_key=f"sf:{r.lot_code}:{r.test_code}", pillar="environment", kind="seafood_exceedance",
                 title_en=f"Seafood {what} ({r.matrix}{', ' + r.species if r.species else ''})", severity=sev,
                 ref_table="w2_net_seafood_result", ref_id=str(r.id),
                 detail={"lot_code": r.lot_code, "test_code": r.test_code, "value": r.value_num, "limit": r.limit_used,
                         "facility_code": r.facility_code, "clam_bed_code": r.clam_bed_code, "limits_are_placeholder": True}, **where)
    return 1


def intake_seafood(db: Session, rows: list[dict], user: str) -> dict:
    saved, errors, sig, ex = 0, [], 0, 0
    for i, d in enumerate(rows, 1):
        try:
            with db.begin_nested():
                r = save_seafood(db, d, user)
            saved += 1
            ex += 1 if r.exceeded else 0
            sig += raise_seafood(db, r)
        except ValueError as e:
            errors.append({"row": i, "error": str(e)})
    return {"saved": saved, "errors": errors, "exceedances": ex, "signals": sig}


def exceedances(db: Session, days: int = 90, today: date | None = None) -> list[dict]:
    lo = (today or date.today()) - timedelta(days=days)
    q = db.query(SeafoodResult).filter(SeafoodResult.exceeded.is_(True), SeafoodResult.sampled_on >= lo)
    return [{"lot_code": r.lot_code, "test_code": r.test_code, "value": r.value_num, "result": r.result, "unit": r.unit,
             "limit": r.limit_used, "ratio": r.ratio, "matrix": r.matrix, "species": r.species, "site": r.oh_site_code,
             "facility": r.facility_code, "clam_bed": r.clam_bed_code, "sampled_on": r.sampled_on.isoformat()}
            for r in q.order_by(SeafoodResult.sampled_on.desc(), SeafoodResult.id.desc()).limit(300)]


# ---- jobs --------------------------------------------------------------------------------------------------

def poll(db: Session) -> dict:
    """Disabled-by-default poller for seafood lab results (JSON list of rows). Token read from an env var."""
    p = cfg().get("poller", {})
    if not p.get("enabled") or not p.get("url"):
        return {"enabled": False}
    req = urllib.request.Request(p["url"])
    tok = os.environ.get(p.get("token_env") or "")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    with urllib.request.urlopen(req, timeout=20) as resp:      # pragma: no cover (no network in tests)
        rows = json.loads(resp.read().decode("utf-8"))
    return {"enabled": True, **intake_seafood(db, rows if isinstance(rows, list) else [], "poller")}


def overdue_signals(db: Session, rows: list[dict]) -> int:
    k = int(cfg().get("thresholds", {}).get("overdue_signal_after_periods", 2))
    n = 0
    for r in rows:
        if r["status"] != "overdue":
            continue
        interval, _ = freq_days(r["frequency"])
        if r["overdue_days"] < (k - 1) * interval:
            continue
        pl = db.get(NetSite, r["id"])
        p = place_of(db, pl)
        raise_signal(db, source_module=r["module"], dedup_key=f"overdue:{r['stream']}:{r['code']}",
                     pillar="environment", kind="sampling_overdue", severity="watch",
                     title_en=f"Sampling overdue at {r['name']} ({r['frequency']}, {r['overdue_days']} days late)",
                     oh_site_code=r["code"] if r["stream"] != "market" else None, lat=p["lat"], lon=p["lon"], ward_id=p["ward_id"],
                     ref_table="w2_net_site", ref_id=str(r["id"]), detail={"team": r["team"], "last_sample": r["last_sample"]})
        n += 1
    return n


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Seed the registry, run the (disabled) poller, raise overdue signals, re-check seafood exceedances. Idempotent."""
    today = today or date.today()
    out = {"seed": seed(db)}
    try:
        out["poll"] = poll(db)
    except Exception as e:      # a failing partner must not stop the job
        out["poll"] = {"error": str(e)[:200]}
    rows = compliance(db, today, 90)
    out["overdue_sites"] = len(overdue(rows))
    out["overdue_signals"] = overdue_signals(db, rows)
    out["seafood_signals"] = sum(raise_seafood(db, r) for r in db.query(SeafoodResult).filter_by(exceeded=True))
    from .networks_market import run_market_jobs
    out["market"] = run_market_jobs(db, today)
    db.commit()
    return out
