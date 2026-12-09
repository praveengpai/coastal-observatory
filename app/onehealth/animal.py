"""A1 household animal census, A2 animal event reporting and A3 veterinary sentinel: logic (no HTTP).

Census and events write to the shared core tables (AnimalHolding, AnimalEvent); A3 has its own weekly tables
(animal_tables). Signals go to the Event Desk through common.raise_signal with source_module A2 / A3, pillar animal.
"""
import csv
import io
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from .. import idsp
from ..models import Household, Report
from . import config
from .animal_tables import AnimalVetCount, AnimalVetDx, AnimalVetWeek
from .common import raise_signal, suppress
from .core_tables import ANIMAL_EVENT_KINDS, SPECIES, AnimalEvent, AnimalHolding, OhFacility, OhSite

HOUSINGS = ("free_range", "shed", "cage", "pond", "stray_fed")
POULTRY = ("chicken", "duck", "other_poultry")
RABIES_SPECIES = ("dog", "cat")
NEAR_WATER_M = 50                       # no Indian standard; proposal, confirm with experts: poultry kept within this distance of the drinking water source
MORTALITY_WARD_DEAD, MORTALITY_WARD_DAYS, MORTALITY_HH_DEAD = 5, 7, 3     # no Indian standard (DAHD asks for any unusual mortality to be reported); proposal, confirm with experts
BITE_KINDS = ("dog_bite", "animal_bite_other", "rabid_suspect")

# ---- A3 constants
VET_SPECIES = ("cattle", "goat", "pig", "dog", "cat", "poultry", "other")
SYNDROMES = (
    ("respiratory", "Respiratory", "ശ്വാസകോശ"),
    ("gastrointestinal", "Gastrointestinal / diarrhoea", "ദഹനവ്യവസ്ഥ / വയറിളക്കം"),
    ("neurological", "Neurological", "നാഡീ സംബന്ധമായ"),
    ("haemorrhagic", "Haemorrhagic / sudden death", "രക്തസ്രാവം / പെട്ടെന്നുള്ള മരണം"),
    ("reproductive", "Abortion / reproductive", "ഗർഭഛിദ്രം / പ്രത്യുത്പാദന"),
    ("skin", "Skin / lesions", "ചർമ്മം / വ്രണങ്ങൾ"),
    ("lameness_vesicular", "Lameness / vesicular (FMD-like)", "മുടന്തൽ / കുമിളകൾ (കുളമ്പുരോഗം പോലെ)"),
    ("fever", "Fever / unspecified", "പനി / വ്യക്തമല്ലാത്തത്"),
    ("poultry_mortality", "Poultry mortality", "കോഴി മരണം"),
    ("dog_bite", "Dog bite cases seen", "നായ കടിയേറ്റ കേസുകൾ"),
)
SYNDROME_CODES = tuple(s[0] for s in SYNDROMES)
DISEASES = (
    ("rabies", "Rabies", "പേവിഷബാധ"), ("leptospirosis", "Leptospirosis", "എലിപ്പനി"),
    ("avian_influenza", "Avian influenza", "പക്ഷിപ്പനി"), ("newcastle", "Newcastle disease", "റാണിഖേത്"),
    ("fmd", "Foot and mouth disease", "കുളമ്പുരോഗം"), ("brucellosis", "Brucellosis", "ബ്രൂസെല്ലോസിസ്"),
    ("anthrax", "Anthrax", "ആന്ത്രാക്സ്"), ("ppr", "PPR", "പി.പി.ആർ"),
    ("swine_fever", "Swine fever", "പന്നിപ്പനി"), ("other", "Other", "മറ്റുള്ളവ"),
)
DISEASE_CODES = tuple(d[0] for d in DISEASES)
ALERT_DISEASES = ("avian_influenza", "anthrax", "rabies")
BASELINE_WEEKS, BASELINE_MIN = 8, 3      # baseline = mean + 2 SD of the previous 8 weeks, as IDSP does for trend alerts; BASELINE_MIN is a proposal, confirm with experts
HEADER_CENSUS = ["hh_id", "species", "count", "vaccinated", "vaccine", "last_vaccinated", "housing",
                 "near_water_source_m", "antibiotic_use_30d"]


def _date(v):
    if v in (None, ""):
        return None
    if isinstance(v, (date, datetime)):
        return v.date() if isinstance(v, datetime) else v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ValueError(f"Bad date: {v!r} (use YYYY-MM-DD)")


def _int(v, name="number"):
    if v in (None, ""):
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number")
    if n < 0:
        raise ValueError(f"{name} cannot be negative")
    return n


def _bool(v):
    if v in (None, ""):
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "y", "t")


# ------------------------------------------------------------------ places

def household_place(db: Session, hh_id: str):
    """(ward_id, site_code, lat, lon) of a household, or None when it does not exist."""
    h = db.get(Household, hh_id)
    if h is None:
        return None
    return (h.current_ward_id or h.issued_ward_id, h.site_code, h.lat, h.lon)


# ------------------------------------------------------------------ A1 census

def upsert_census(db: Session, hh_id: str, animals: list[dict], by: str | None, surveyed_on=None,
                  replace: bool = False) -> dict:
    place = household_place(db, hh_id)
    if place is None:
        raise LookupError(f"Household {hh_id} not found.")
    ward_id, site_code, _, _ = place
    on = _date(surveyed_on) or date.today()
    n_new = n_upd = 0
    seen = set()
    for a in animals:
        sp = (a.get("species") or "").strip()
        if sp not in SPECIES:
            raise ValueError(f"Unknown species {sp!r}.")
        cnt = _int(a.get("count"), "count") or 0
        vac = _int(a.get("vaccinated"), "vaccinated")
        if vac is not None and vac > cnt:
            raise ValueError(f"{sp}: vaccinated ({vac}) is more than the count ({cnt}).")
        housing = a.get("housing") or None
        if housing and housing not in HOUSINGS:
            raise ValueError(f"Unknown housing {housing!r}.")
        row = db.query(AnimalHolding).filter_by(hh_id=hh_id, species=sp).first()
        if row is None:
            row = AnimalHolding(hh_id=hh_id, species=sp)
            db.add(row)
            n_new += 1
        else:
            n_upd += 1
        row.ward_id, row.site_code, row.count, row.vaccinated = ward_id, site_code, cnt, vac
        row.vaccine = (a.get("vaccine") or None) and str(a["vaccine"])[:40]
        row.last_vaccinated = _date(a.get("last_vaccinated"))
        row.housing = housing
        row.near_water_source_m = _int(a.get("near_water_source_m"), "near_water_source_m")
        row.antibiotic_use_30d = _bool(a.get("antibiotic_use_30d"))
        row.surveyed_on, row.surveyed_by = on, by
        seen.add(sp)
    n_del = 0
    if replace:
        for row in db.query(AnimalHolding).filter(AnimalHolding.hh_id == hh_id):
            if row.species not in seen:
                db.delete(row)
                n_del += 1
    db.flush()
    return {"hh_id": hh_id, "created": n_new, "updated": n_upd, "removed": n_del}


def census_csv(db: Session, text: str, by: str | None, can_see=lambda site: True) -> dict:
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if not rd.fieldnames or "hh_id" not in rd.fieldnames or "species" not in rd.fieldnames:
        raise ValueError("The CSV needs at least the columns hh_id and species (see the template).")
    by_hh, errors = defaultdict(list), []
    for i, r in enumerate(rd, start=2):
        hh = (r.get("hh_id") or "").strip()
        if not hh:
            errors.append({"line": i, "error": "hh_id is empty"})
            continue
        by_hh[hh].append((i, r))
    ok = rows = 0
    for hh, items in by_hh.items():
        place = household_place(db, hh)
        if place is None:
            errors += [{"line": i, "hh_id": hh, "error": "household not found"} for i, _ in items]
            continue
        if not can_see(place[1]):
            errors += [{"line": i, "hh_id": hh, "error": "outside your sites"} for i, _ in items]
            continue
        for i, r in items:
            try:
                upsert_census(db, hh, [r], by)
                rows += 1
            except ValueError as e:
                errors.append({"line": i, "hh_id": hh, "error": str(e)})
        ok += 1
    return {"households": ok, "rows": rows, "errors": errors}


def census_summary(db: Session, full: bool, ward_id: int | None = None) -> list[dict]:
    """Ward x species. Households, animals and coverage are hidden (suppressed) for roles without names when
    fewer than 5 households keep that species in the ward."""
    q = db.query(AnimalHolding).filter(AnimalHolding.count > 0)
    if ward_id:
        q = q.filter(AnimalHolding.ward_id == ward_id)
    agg: dict = {}
    for h in q:
        a = agg.setdefault((h.ward_id, h.species), {"hh": set(), "animals": 0, "vac": 0, "vac_base": 0, "near": set()})
        a["hh"].add(h.hh_id)
        a["animals"] += h.count
        if h.species in RABIES_SPECIES and h.vaccinated is not None and (h.vaccine in (None, "") or "rabies" in (h.vaccine or "").lower()):
            a["vac"] += h.vaccinated
            a["vac_base"] += h.count
        if h.species in POULTRY and h.near_water_source_m is not None and h.near_water_source_m <= NEAR_WATER_M:
            a["near"].add(h.hh_id)
    out = []
    for (w, sp), a in sorted(agg.items(), key=lambda kv: (kv[0][0] or 0, kv[0][1])):
        hh_n = len(a["hh"])
        hidden = suppress(hh_n, full) is None
        cov = round(100 * a["vac"] / a["vac_base"], 1) if a["vac_base"] else None
        out.append({"ward_id": w, "species": sp, "households": None if hidden else hh_n,
                    "animals": None if hidden else a["animals"],
                    "rabies_vaccination_pct": None if hidden else cov,
                    "poultry_near_water": (suppress(len(a["near"]), full) if sp in POULTRY else None),
                    "suppressed": hidden})
    return out


def census_households(db: Session, ward_id: int | None = None, species: str | None = None, limit: int = 500):
    """Household-level list (codes only, never names) for roles that may see it."""
    q = db.query(AnimalHolding).filter(AnimalHolding.count > 0)
    if ward_id:
        q = q.filter(AnimalHolding.ward_id == ward_id)
    if species:
        q = q.filter(AnimalHolding.species == species)
    out = defaultdict(lambda: {"animals": {}})
    for h in q.order_by(AnimalHolding.hh_id).limit(limit * 5):
        d = out[h.hh_id]
        d.update(hh_id=h.hh_id, ward_id=h.ward_id, site_code=h.site_code)
        d["animals"][h.species] = {"count": h.count, "vaccinated": h.vaccinated, "housing": h.housing,
                                   "near_water_source_m": h.near_water_source_m}
    return list(out.values())[:limit]


# ------------------------------------------------------------------ A2 events

def event_is_active(e: AnimalEvent) -> bool:
    return (e.data or {}).get("status") != "discarded"


def create_event(db: Session, d: dict, by: str | None, role: str | None, source: str = "field") -> tuple[AnimalEvent, bool]:
    """Idempotent on d['ref']: the same ref returns the stored event (created=False)."""
    ref = (d.get("ref") or None) and str(d["ref"])[:64]
    if ref:
        old = db.query(AnimalEvent).filter_by(ref=ref).first()
        if old is not None:
            return old, False
    kind = d.get("kind")
    if kind not in ANIMAL_EVENT_KINDS:
        raise ValueError(f"Unknown kind {kind!r}.")
    sp = d.get("species") or None
    if sp and sp not in SPECIES:
        raise ValueError(f"Unknown species {sp!r}.")
    n_sick, n_dead, n_risk = _int(d.get("n_sick"), "n_sick") or 0, _int(d.get("n_dead"), "n_dead") or 0, _int(d.get("n_at_risk"), "n_at_risk")
    ward_id = site_code = None
    lat, lon = d.get("lat"), d.get("lon")
    hh, osc = d.get("hh_id") or None, d.get("oh_site_code") or None
    if hh:
        place = household_place(db, hh)
        if place is None:
            raise LookupError(f"Household {hh} not found.")
        ward_id, site_code, hlat, hlon = place
        lat, lon = (lat if lat is not None else hlat), (lon if lon is not None else hlon)
    if osc:
        s = db.get(OhSite, osc)
        if s is None:
            raise LookupError(f"Place {osc} not found.")
        ward_id, site_code = ward_id or s.ward_id, site_code or s.site_code
        lat, lon = (lat if lat is not None else s.lat), (lon if lon is not None else s.lon)
    if not (hh or osc or (lat is not None and lon is not None)) and not d.get("ward_id"):
        raise ValueError("Give a household (hh_id), a place (oh_site_code) or lat and lon.")
    ward_id = ward_id or d.get("ward_id")
    signs = d.get("signs")
    if isinstance(signs, (list, tuple)):
        signs = " ".join(str(x) for x in signs)
    ev = AnimalEvent(ref=ref, kind=kind, species=sp, n_sick=n_sick, n_dead=n_dead, n_at_risk=n_risk,
                     onset=_date(d.get("onset")), reported_on=_date(d.get("reported_on")) or date.today(),
                     hh_id=hh, oh_site_code=osc, facility_code=d.get("facility_code") or None, ward_id=ward_id,
                     site_code=site_code or d.get("site_code"), lat=lat, lon=lon,
                     signs=(signs or None) and str(signs)[:200], source=source, reporter=by, reporter_role=role,
                     note=(d.get("note") or None) and str(d["note"])[:2000], data=dict(d.get("data") or {}))
    db.add(ev)
    db.flush()
    evaluate_event(db, ev)
    return ev, True


def event_day(e: AnimalEvent) -> date:
    return e.onset or e.reported_on


def evaluate_event(db: Session, ev: AnimalEvent) -> list:
    """A2 unusual mortality signals. Dedup keys make repeated evaluation update, not duplicate."""
    out = []
    if not event_is_active(ev):
        return out
    place = dict(ward_id=ev.ward_id, site_code=ev.site_code, oh_site_code=ev.oh_site_code, lat=ev.lat, lon=ev.lon)
    sp = ev.species or "unknown"
    if ev.n_dead >= MORTALITY_HH_DEAD:
        out.append(raise_signal(
            db, source_module="A2", dedup_key=f"mort3:{ev.id}", pillar="animal", kind="unusual_mortality",
            severity="warning", title_en=f"{ev.n_dead} {sp} dead in one report ({ev.kind.replace('_', ' ')})",
            ref_table="animal_event", ref_id=str(ev.id), detail={"n_dead": ev.n_dead, "species": sp, "rule": "one_event_3"},
            **place))
    area = ev.ward_id or ev.site_code or ev.oh_site_code
    if area and ev.n_dead > 0:
        ref = event_day(ev)
        lo = ref - timedelta(days=MORTALITY_WARD_DAYS - 1)
        q = db.query(AnimalEvent).filter(AnimalEvent.n_dead > 0)
        q = q.filter(AnimalEvent.ward_id == ev.ward_id) if ev.ward_id else \
            q.filter(AnimalEvent.site_code == ev.site_code) if ev.site_code else q.filter(AnimalEvent.oh_site_code == ev.oh_site_code)
        if ev.species:
            q = q.filter(AnimalEvent.species == ev.species)
        else:
            q = q.filter(AnimalEvent.species.is_(None))
        total = sum(e.n_dead for e in q if event_is_active(e) and lo <= event_day(e) <= ref)
        if total >= MORTALITY_WARD_DEAD:
            ws = idsp.week_start(ref)
            out.append(raise_signal(
                db, source_module="A2", dedup_key=f"mort7:{area}:{sp}:{ws.isoformat()}", pillar="animal",
                kind="unusual_mortality", severity="warning",
                title_en=f"{total} {sp} dead in 7 days in one ward", ref_table="animal_event", ref_id=str(ev.id),
                detail={"n_dead_7d": total, "species": sp, "rule": "ward_5_in_7d"}, **place))
    return out


def verify_event(db: Session, ev: AnimalEvent, action: str, by: str, note: str | None = None) -> AnimalEvent:
    if action not in ("verify", "discard"):
        raise ValueError("action must be verify or discard.")
    data = dict(ev.data or {})
    if action == "verify":
        ev.verified, ev.verified_by = True, by
        data["status"] = "verified"
    else:
        ev.verified, ev.verified_by = False, by
        data["status"] = "discarded"
    if note:
        data["review_note"] = note[:300]
    ev.data = data
    db.flush()
    if action == "verify" and ev.kind == "rabid_suspect":
        raise_signal(db, source_module="A2", dedup_key=f"rabid:{ev.id}", pillar="animal", kind="rabid_suspect",
                     severity="alert", title_en="Verified suspected rabid animal", ward_id=ev.ward_id,
                     site_code=ev.site_code, oh_site_code=ev.oh_site_code, lat=ev.lat, lon=ev.lon,
                     ref_table="animal_event", ref_id=str(ev.id), detail={"species": ev.species})
    if action == "verify":
        evaluate_event(db, ev)
    return ev


# --- ingest of the field report form

REPORT_FORM = "obs_report_onehealth"
# event codes of the form -> (AnimalEvent kind, species default); order = priority when one report has several
REPORT_EVENT_MAP = (("animal_died", "dead_animal"), ("animal_sick", "sick_animal"),
                    ("fish_kill", "fish_kill"), ("rats", "rodent_sighting"))
REPORT_SPECIES = {"dog": "dog", "cat": "cat", "cattle": "cattle", "goat": "goat", "poultry": "chicken",
                  "duck": "duck", "crow": "wild_bird", "other": "other"}


def _first_point(v):
    if isinstance(v, dict) and v.get("coordinates"):
        return float(v["coordinates"][1]), float(v["coordinates"][0])
    if isinstance(v, str) and len(v.split()) >= 2:
        try:
            a = v.split()
            return float(a[0]), float(a[1])
        except ValueError:
            return None, None
    return None, None


def ingest_reports(db: Session, since: date | None = None) -> dict:
    """Turn obs_report_onehealth rows (models.Report) into AnimalEvent rows. ref = 'report:<instance_id>' (a second
    event in the same report gets 'report:<instance_id>#<code>'). Idempotent. Caller commits."""
    q = db.query(Report).filter(Report.form_id == REPORT_FORM, Report.events.isnot(None))
    if since:
        q = q.filter(Report.reported_on >= since)
    made = seen = 0
    for r in q:
        codes = (r.events or "").split()
        picks = [(c, k) for c, k in REPORT_EVENT_MAP if c in codes]
        for i, (code, kind) in enumerate(picks):
            seen += 1
            ref = f"report:{r.instance_id}" if i == 0 else f"report:{r.instance_id}#{code}"
            if db.query(AnimalEvent.id).filter_by(ref=ref).first():
                continue
            data = r.data or {}
            spp = [REPORT_SPECIES.get(s, "other") for s in str(data.get("species") or "").split()]
            species = spp[0] if spp else None
            if kind == "fish_kill":
                species = "fish_pond"
            elif kind == "rodent_sighting":
                species = "rodent"
            if kind in ("dead_animal", "sick_animal") and species in ("chicken", "other_poultry"):
                kind = "poultry_dieoff" if kind == "dead_animal" else kind
            if kind == "dead_animal" and species == "duck":
                kind = "duck_dieoff"
            n = _int(data.get("n_animals"), "n_animals") or 0
            ward = site = None
            lat, lon = _first_point(data.get("gps"))
            if r.hh_id:
                place = household_place(db, r.hh_id)
                if place:
                    ward, site = place[0], place[1]
                    lat, lon = (lat, lon) if lat is not None else (place[2], place[3])
            ev = AnimalEvent(
                ref=ref, kind=kind, species=species, n_sick=n if kind in ("sick_animal", "fish_kill") else 0,
                n_dead=n if kind in ("dead_animal", "poultry_dieoff", "duck_dieoff") else 0,
                onset=_date(data.get("first_seen")) or r.onset or r.reported_on,
                reported_on=r.reported_on or date.today(), hh_id=r.hh_id,
                oh_site_code=None, ward_id=ward, site_code=site or r.site_code, lat=lat, lon=lon,
                source="report_form", reporter_role=r.reporter_role,
                note=(str(data.get("description"))[:2000] if data.get("description") else None),
                data={"report_instance": r.instance_id, "report_event": code,
                      "people_ill": data.get("people_ill")})
            db.add(ev)
            db.flush()
            evaluate_event(db, ev)
            made += 1
    db.flush()
    return {"reports_events": seen, "created": made, "already_ingested": seen - made}


# ------------------------------------------------------------------ A3 vet sentinel

def week_monday(d) -> date:
    return idsp.week_start(_date(d) or date.today())


def vet_facility_code() -> str:
    return config.vet_partner().get("code") or "VET-01"


def save_vet_week(db: Session, facility_code: str, week_start, nil: bool, counts: list[dict], dx: list[dict],
                  by: str | None, now: datetime | None = None) -> AnimalVetWeek:
    ws = week_monday(week_start)
    today = date.today()
    if ws > idsp.week_start(today):
        raise ValueError("That week has not started yet.")
    if nil and (any((c.get("n") or 0) > 0 for c in counts) or dx):
        raise ValueError("A nil report cannot also carry counts or diagnoses.")
    clean, seen = [], set()
    for c in counts:
        sp, sy, n = c.get("species"), c.get("syndrome"), _int(c.get("n"), "n") or 0
        if sp not in VET_SPECIES:
            raise ValueError(f"Unknown species {sp!r}.")
        if sy not in SYNDROME_CODES:
            raise ValueError(f"Unknown syndrome {sy!r}.")
        if (sp, sy) in seen:
            raise ValueError(f"{sp}/{sy} appears twice.")
        seen.add((sp, sy))
        if n:
            clean.append((sp, sy, n))
    cdx = []
    for x in dx:
        if x.get("disease") not in DISEASE_CODES:
            raise ValueError(f"Unknown disease {x.get('disease')!r}.")
        sp = x.get("species") or None
        if sp and sp not in VET_SPECIES:
            raise ValueError(f"Unknown species {sp!r}.")
        cdx.append((x["disease"], sp, _int(x.get("n"), "n") or 1, (x.get("note") or None) and str(x["note"])[:200]))
    if not nil and not clean and not cdx:
        raise ValueError("Nothing to report: add counts or diagnoses, or send a nil report.")
    wk = db.query(AnimalVetWeek).filter_by(facility_code=facility_code, week_start=ws).first()
    if wk is None:
        wk = AnimalVetWeek(facility_code=facility_code, week_start=ws)
        db.add(wk)
        db.flush()
    else:
        db.query(AnimalVetCount).filter_by(week_id=wk.id).delete()
        db.query(AnimalVetDx).filter_by(week_id=wk.id).delete()
    wk.nil, wk.submitted_by, wk.submitted_at = bool(nil), by, now or datetime.utcnow()
    for sp, sy, n in clean:
        db.add(AnimalVetCount(week_id=wk.id, species=sp, syndrome=sy, n=n))
    for disease, sp, n, note in cdx:
        db.add(AnimalVetDx(week_id=wk.id, disease=disease, species=sp, n=n, note=note))
    db.flush()
    evaluate_vet_week(db, wk)
    return wk


def baseline(db: Session, facility_code: str, ws: date, species: str, syndrome: str) -> dict:
    lo = ws - timedelta(weeks=BASELINE_WEEKS)
    weeks = db.query(AnimalVetWeek).filter(AnimalVetWeek.facility_code == facility_code, AnimalVetWeek.week_start >= lo,
                                           AnimalVetWeek.week_start < ws).all()
    vals = []
    for w in weeks:
        n = db.query(AnimalVetCount.n).filter_by(week_id=w.id, species=species, syndrome=syndrome).scalar() or 0
        vals.append(n)
    mean = statistics.fmean(vals) if vals else 0.0
    sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
    return {"weeks": len(vals), "mean": round(mean, 2), "sd": round(sd, 2), "threshold": max(BASELINE_MIN, mean + 2 * sd)}


def evaluate_vet_week(db: Session, wk: AnimalVetWeek) -> list:
    out = []
    fac = db.get(OhFacility, wk.facility_code)
    ward = fac.ward_id if fac else None
    for c in db.query(AnimalVetCount).filter_by(week_id=wk.id):
        b = baseline(db, wk.facility_code, wk.week_start, c.species, c.syndrome)
        if c.n > b["threshold"]:
            sev = "warning" if c.n >= 2 * b["threshold"] else "watch"
            out.append(raise_signal(
                db, source_module="A3", dedup_key=f"syn:{wk.facility_code}:{wk.week_start}:{c.species}:{c.syndrome}",
                pillar="animal", kind="vet_syndrome_rise", severity=sev, ward_id=ward,
                title_en=f"Vet sentinel: {c.n} {c.species} {c.syndrome.replace('_', ' ')} cases, usual up to {b['threshold']:.0f}",
                ref_table="oh_animal_vet_week", ref_id=str(wk.id),
                detail={"n": c.n, "species": c.species, "syndrome": c.syndrome, "baseline": b, "week_start": str(wk.week_start)}))
    for x in db.query(AnimalVetDx).filter_by(week_id=wk.id):
        if x.disease == "other":
            continue
        sev = "alert" if x.disease in ALERT_DISEASES else "warning"
        out.append(raise_signal(
            db, source_module="A3", dedup_key=f"dx:{wk.facility_code}:{wk.week_start}:{x.disease}", pillar="animal",
            kind="vet_confirmed_dx", severity=sev, ward_id=ward,
            title_en=f"Vet hospital confirmed {x.disease.replace('_', ' ')} ({x.n})", ref_table="oh_animal_vet_week",
            ref_id=str(wk.id), detail={"disease": x.disease, "n": x.n, "species": x.species, "week_start": str(wk.week_start)}))
    return out


def vet_week_dict(db: Session, wk: AnimalVetWeek) -> dict:
    return {"id": wk.id, "facility_code": wk.facility_code, "week_start": wk.week_start.isoformat(), "nil": wk.nil,
            "submitted_by": wk.submitted_by, "submitted_at": wk.submitted_at.isoformat() + "Z" if wk.submitted_at else None,
            "on_time": on_time(wk),
            "counts": [{"species": c.species, "syndrome": c.syndrome, "n": c.n}
                       for c in db.query(AnimalVetCount).filter_by(week_id=wk.id).order_by(AnimalVetCount.id)],
            "diagnoses": [{"disease": x.disease, "species": x.species, "n": x.n, "note": x.note}
                          for x in db.query(AnimalVetDx).filter_by(week_id=wk.id).order_by(AnimalVetDx.id)]}


def on_time(wk: AnimalVetWeek) -> bool:
    """Report day is Monday: the week W is due by the end of the next Monday (week_start + 7 days)."""
    return wk.submitted_at.date() <= wk.week_start + timedelta(days=7)


def completeness(db: Session, facility_code: str, weeks: int = 8, today: date | None = None) -> dict:
    """Last `weeks` finished weeks (the running week is not due yet)."""
    cur = idsp.week_start(today or date.today())
    due = [cur - timedelta(weeks=i) for i in range(1, weeks + 1)]
    have = {w.week_start: w for w in db.query(AnimalVetWeek).filter(AnimalVetWeek.facility_code == facility_code,
                                                                     AnimalVetWeek.week_start.in_(due))}
    rows = [{"week_start": d.isoformat(), "submitted": d in have, "nil": bool(have[d].nil) if d in have else None,
             "on_time": on_time(have[d]) if d in have else None} for d in due]
    n_sub = sum(1 for r in rows if r["submitted"])
    n_ok = sum(1 for r in rows if r["on_time"])
    return {"facility_code": facility_code, "weeks_due": weeks, "submitted": n_sub, "on_time": n_ok,
            "completeness_pct": round(100 * n_sub / weeks) if weeks else None,
            "timeliness_pct": round(100 * n_ok / n_sub) if n_sub else None, "weeks": rows}


def vet_csv(db: Session, text: str, kind: str, by: str | None) -> dict:
    """kind counts: facility_code,week_start,species,syndrome,n (species blank + nil=yes -> nil report).
    kind dx: facility_code,week_start,disease,species,n,note. Rows of one (facility, week) replace that week."""
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    groups: dict = defaultdict(lambda: {"nil": False, "counts": [], "dx": []})
    for r in rd:
        key = ((r.get("facility_code") or vet_facility_code()).strip(), week_monday(r.get("week_start")))
        g = groups[key]
        if kind == "counts":
            if _bool(r.get("nil")) and not (r.get("species") or "").strip():
                g["nil"] = True
            else:
                g["counts"].append({"species": (r.get("species") or "").strip(), "syndrome": (r.get("syndrome") or "").strip(), "n": r.get("n")})
        else:
            g["dx"].append({"disease": (r.get("disease") or "").strip(), "species": (r.get("species") or "").strip() or None,
                            "n": r.get("n") or 1, "note": r.get("note")})
    done, errors = 0, []
    for (fac, ws), g in groups.items():
        if kind == "dx":                       # keep the week's existing counts when only diagnoses are uploaded
            old = db.query(AnimalVetWeek).filter_by(facility_code=fac, week_start=ws).first()
            g["counts"] = vet_week_dict(db, old)["counts"] if old else []
        else:
            old = db.query(AnimalVetWeek).filter_by(facility_code=fac, week_start=ws).first()
            g["dx"] = vet_week_dict(db, old)["diagnoses"] if old else []
        try:
            save_vet_week(db, fac, ws, g["nil"], g["counts"], g["dx"], by)
            done += 1
        except ValueError as e:
            errors.append({"facility_code": fac, "week_start": str(ws), "error": str(e)})
    return {"weeks": done, "errors": errors}


# ------------------------------------------------------------------ page overview

def event_dict(e: AnimalEvent, full: bool) -> dict:
    d = {"id": e.id, "kind": e.kind, "species": e.species, "n_sick": e.n_sick, "n_dead": e.n_dead,
         "n_at_risk": e.n_at_risk, "onset": e.onset.isoformat() if e.onset else None,
         "reported_on": e.reported_on.isoformat() if e.reported_on else None, "ward_id": e.ward_id,
         "site_code": e.site_code, "oh_site_code": e.oh_site_code, "signs": e.signs, "source": e.source,
         "verified": e.verified, "status": (e.data or {}).get("status") or ("verified" if e.verified else "new"),
         "note": e.note if full else None}
    if full:
        d.update(hh_id=e.hh_id, lat=e.lat, lon=e.lon)
    else:
        d.update(hh_id=None, lat=round(e.lat, 2) if e.lat is not None else None,
                 lon=round(e.lon, 2) if e.lon is not None else None)
    return d


def overview(db: Session, full: bool, ward_id: int | None = None, days: int = 28, today: date | None = None) -> dict:
    today = today or date.today()
    ws = idsp.week_start(today)
    since = today - timedelta(days=max(days, 84))
    q = db.query(AnimalEvent).filter(AnimalEvent.reported_on >= since)
    if ward_id:
        q = q.filter(AnimalEvent.ward_id == ward_id)
    evs = [e for e in q.order_by(AnimalEvent.reported_on.desc(), AnimalEvent.id.desc()) if event_is_active(e)]
    this_week = [e for e in evs if event_day(e) >= ws]
    month = [e for e in evs if event_day(e) >= today - timedelta(days=days)]
    bites = [e for e in evs if e.kind in BITE_KINDS and event_day(e) >= today - timedelta(days=30)
             and not (e.data or {}).get("followed_up")]
    poultry = [e for e in month if e.kind in ("poultry_dieoff", "duck_dieoff") or (e.species in POULTRY and e.n_dead)]
    trend = []
    for i in range(11, -1, -1):
        w0 = ws - timedelta(weeks=i)
        trend.append({"x": w0.isoformat(), "y": sum(1 for e in evs if w0 <= event_day(e) < w0 + timedelta(days=7))})
    level = lambda e: ("alert" if e.kind == "rabid_suspect" else "warning" if e.n_dead >= MORTALITY_HH_DEAD  # noqa: E731
                       else "watch" if not e.verified else "normal")
    pts = [{"lat": e.lat if full else round(e.lat, 2), "lon": e.lon if full else round(e.lon, 2),
            "label": f"{e.kind} {e.species or ''} {event_day(e)}", "level": level(e)}
           for e in month if e.lat is not None and e.lon is not None]
    fac = vet_facility_code()
    vp = config.vet_partner()
    comp = completeness(db, fac)
    return {"headline_counts": {"events_this_week": len(this_week), "dead_this_week": sum(e.n_dead for e in this_week),
                                "unverified": sum(1 for e in month if not e.verified),
                                "rabies_followup": len(bites), "poultry_dieoffs": len(poultry),
                                "poultry_dead": sum(e.n_dead for e in poultry)},
            "trend": trend, "map": pts, "events": [event_dict(e, full) for e in month[:60]],
            "census": census_summary(db, full, ward_id),
            "vet": {"facility_code": fac, "name": vp.get("name"), "name_ml": vp.get("name_ml"),
                    "placeholder": bool(vp.get("placeholder")), "completeness_pct": comp["completeness_pct"],
                    "timeliness_pct": comp["timeliness_pct"]}}
