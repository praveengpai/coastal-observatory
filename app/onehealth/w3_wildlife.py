"""A9 wildlife and biodiversity logic: signal rules, demo data, summaries, Darwin Core export (docs/OH_W3_WILDLIFE.md)."""
import csv
import io
import json
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from . import common
from .w3_wildlife_tables import OhW3BirdCount, OhW3Habitat, OhW3RoostObs, OhW3Stranding, OhW3WildReport

MODULE = "A9"
GROUPS = ("wild_bird", "migratory_waterbird", "bat", "marine_mammal", "sea_turtle", "fish_other")
BIRD_GROUPS = ("wild_bird", "migratory_waterbird")
STRAND_GROUPS = ("cetacean", "dugong", "turtle")
CONDITIONS = {1: "Alive", 2: "Fresh dead", 3: "Moderate decomposition", 4: "Advanced decomposition",
              5: "Mummified or skeletal"}
CLUSTER_DEAD, CLUSTER_KM, CLUSTER_DAYS = 5, 2.0, 7
WOAH_AI = "High pathogenicity avian influenza"
KINDS = {"reports": OhW3WildReport, "strandings": OhW3Stranding, "birds": OhW3BirdCount, "roosts": OhW3RoostObs,
         "habitats": OhW3Habitat}
DATE_COL = {"reports": "event_date", "strandings": "event_date", "birds": "count_date", "roosts": "visit_date"}
# Higher taxon used when no scientific name is given (Darwin Core scientificName + taxonRank)
TAXON = {"wild_bird": ("Aves", "class"), "migratory_waterbird": ("Aves", "class"), "bat": ("Chiroptera", "order"),
         "marine_mammal": ("Mammalia", "class"), "sea_turtle": ("Testudines", "order"),
         "fish_other": ("Animalia", "kingdom"), "cetacean": ("Cetacea", "infraorder"), "dugong": ("Dugong dugon", "species"),
         "turtle": ("Testudines", "order")}


def partners() -> dict:
    with open(Path(__file__).with_name("w3_wildlife_partners.json"), encoding="utf-8") as f:
        return json.load(f)


def km(a_lat, a_lon, b_lat, b_lon) -> float:
    p = math.pi / 180
    h = (math.sin((b_lat - a_lat) * p / 2) ** 2
         + math.cos(a_lat * p) * math.cos(b_lat * p) * math.sin((b_lon - a_lon) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def as_dict(r) -> dict:
    d = {c.name: getattr(r, c.name) for c in r.__table__.columns}
    d.pop("reporter", None)                     # usernames are not echoed back
    for k in ("created_at",):
        d[k] = d[k].isoformat() if d.get(k) else None
    return d


# ------------------------------------------------------------------ signal rules
def evaluate_report(db: Session, r: OhW3WildReport) -> list[str]:
    """Raise Event Desk signals for one new report. Returns the kinds raised. Caller commits."""
    out = []
    if r.species_group in BIRD_GROUPS and r.count_dead > 0:
        since = r.event_date - timedelta(days=CLUSTER_DAYS)
        rows = db.query(OhW3WildReport).filter(OhW3WildReport.species_group.in_(BIRD_GROUPS),
                                              OhW3WildReport.event_date >= since,
                                              OhW3WildReport.event_date <= r.event_date).all()
        near = [x for x in rows if _near(r, x)]
        dead = sum(x.count_dead for x in near)
        if dead >= CLUSTER_DEAD:
            key = (f"avian:{round(r.lat, 2)}:{round(r.lon, 2)}" if r.lat is not None and r.lon is not None
                   else f"avian:ward{r.ward_id}" if r.ward_id is not None else f"avian:{(r.site_name or 'x').lower()}")
            common.raise_signal(
                db, source_module=MODULE, dedup_key=key, pillar="animal", kind="wild_bird_cluster",
                severity="alert" if dead >= 4 * CLUSTER_DEAD else "warning",
                title_en=f"{dead} dead wild birds within {CLUSTER_KM:g} km in {CLUSTER_DAYS} days: "
                         f"check for {WOAH_AI} (avian influenza)",
                title_ml=f"{CLUSTER_DAYS} ദിവസത്തിനുള്ളിൽ {dead} കാട്ടുപക്ഷികൾ ചത്തു: പക്ഷിപ്പനി പരിശോധിക്കുക",
                ward_id=r.ward_id, lat=r.lat, lon=r.lon, ref_table=OhW3WildReport.__tablename__, ref_id=str(r.id),
                detail={"dead_birds": dead, "reports": len(near), "woah_disease": WOAH_AI})
            out.append("wild_bird_cluster")
    if r.species_group == "bat" and (r.bat_contact or r.count_dead > 0):
        _bat_signal(db, "report", r, r.count_dead, r.bat_contact)
        out.append("bat")
    return out


def evaluate_roost(db: Session, r: OhW3RoostObs) -> list[str]:
    if r.dead_count > 0 or r.human_contacts > 0:
        _bat_signal(db, "roost", r, r.dead_count, r.human_contacts > 0)
        return ["bat"]
    return []


def _bat_signal(db, src, r, dead, contact):
    why = "human-bat contact" if contact else "bat deaths"
    sev = "warning" if (contact or dead >= 5) else "watch"
    site = getattr(r, "roost_code", None) or getattr(r, "site_name", None) or f"ward{r.ward_id}"
    common.raise_signal(
        db, source_module=MODULE, dedup_key=f"bat:{src}:{str(site).lower()}", pillar="animal", kind="bat_event",
        severity=sev, title_en=f"Bat alert ({why}) at {site}: Nipah awareness, avoid handling, inform the vet and "
                               "district surveillance officer",
        title_ml="വവ്വാൽ മുന്നറിയിപ്പ്: നിപ ജാഗ്രത, വവ്വാലുകളെ തൊടരുത്", ward_id=r.ward_id, lat=r.lat, lon=r.lon,
        ref_table=r.__table__.name, ref_id=str(r.id), detail={"dead_bats": dead, "human_contact": bool(contact)})


def _near(a, b) -> bool:
    if None not in (a.lat, a.lon, b.lat, b.lon):
        return km(a.lat, a.lon, b.lat, b.lon) <= CLUSTER_KM
    if a.ward_id is not None and a.ward_id == b.ward_id:
        return True
    return bool(a.site_name) and a.site_name.lower() == (b.site_name or "").lower()


# ------------------------------------------------------------------ demo data (invented, no DB writes)
def demo(kind: str) -> list[dict]:
    t, p = date.today(), partners()
    w, roosts = p["wetland_sites"], p["bat_roosts"]
    if kind == "reports":
        spec = [(1, "migratory_waterbird", "Northern pintail (sample)", 6, 2, False, 0), (2, "migratory_waterbird", "Garganey (sample)", 3, 1, False, 0),
                (4, "bat", "Indian flying fox (sample)", 2, 0, True, 1), (9, "sea_turtle", "Olive ridley (sample)", 1, 0, False, 2),
                (12, "wild_bird", "House crow (sample)", 2, 3, False, 1), (20, "fish_other", "Mullet (sample)", 40, 0, False, 2)]
        return [{"id": -i - 1, "event_date": (t - timedelta(days=d)).isoformat(), "species_group": g, "species_name": n,
                 "scientific_name": None, "count_dead": a, "count_sick": b, "bat_contact": c,
                 "lat": w[s % 3]["lat"] + 0.002 * i, "lon": w[s % 3]["lon"], "ward_id": 10 + s, "site_name": f"Sample site {s + 1}",
                 "reporter_role": "citizen" if i % 2 else "vet", "notes": "Sample data for illustration"}
                for i, (d, g, n, a, b, c, s) in enumerate(spec)]
    if kind == "strandings":
        spec = [(3, "cetacean", "Indo-Pacific humpback dolphin (sample)", 2, 1, True, "tissue, swab"), (15, "turtle", "Olive ridley (sample)", 3, 1, False, None),
                (40, "dugong", "Dugong (sample)", 4, 1, True, "tissue"), (70, "turtle", "Green turtle (sample)", 1, 1, False, None)]
        return [{"id": -i - 1, "event_date": (t - timedelta(days=d)).isoformat(), "taxon_group": g, "species_name": n, "scientific_name": None,
                 "condition_code": c, "individuals": k, "lat": 9.97 - 0.03 * i, "lon": 76.2 + 0.01 * i, "ward_id": 20 + i,
                 "site_name": f"Sample beach {i + 1}", "samples_taken": s, "sample_types": st,
                 "partner_code": "FD" if i % 2 else "CMFRI", "reporter_role": "scientist", "notes": "Sample data for illustration"}
                for i, (d, g, n, c, k, s, st) in enumerate(spec)]
    if kind == "birds":
        sp = [("Northern pintail (sample)", 520, 90), ("Garganey (sample)", 340, 60), ("Little cormorant (sample)", 180, 150), ("Common sandpiper (sample)", 75, 20)]
        out = []
        for m in range(6):                                  # six months, peak in winter (northern passage)
            f = (1.0, 0.8, 0.5, 0.2, 0.1, 0.3)[m]
            day = (t.replace(day=15) - timedelta(days=30 * m))
            for si, s in enumerate(w):
                for n, hi, lo in sp:
                    out.append({"id": -len(out) - 1, "count_date": day.isoformat(), "site_code": s["code"], "species_name": n,
                                "scientific_name": None, "count": int((lo + (hi - lo) * f) / (si + 1)), "reporter_role": "scientist"})
        return out
    if kind == "roosts":
        return [{"id": -i - 1, "visit_date": (t - timedelta(days=d)).isoformat(), "roost_code": r["code"], "species_name": "Indian flying fox (sample)",
                 "approx_count": c, "dead_count": dd, "disturbance": dist, "human_contacts": hc, "lat": r["lat"], "lon": r["lon"],
                 "ward_id": 30 + i, "reporter_role": "vet", "notes": "Sample data for illustration"}
                for i, (r, d, c, dd, dist, hc) in enumerate([(roosts[0], 5, 400, 0, "low", 0), (roosts[0], 35, 450, 0, "none", 0),
                                                              (roosts[1], 8, 250, 0, "high", 2), (roosts[1], 40, 300, 0, "low", 0)])]
    return [{"id": -i - 1, "code": h["code"], "name": h["name"], "kind": h["kind"], "area_ha": a, "condition": c, "lat": h["lat"],
             "lon": h["lon"], "assessed_on": (t - timedelta(days=60)).isoformat(), "notes": "Sample data for illustration"}
            for i, (h, a, c) in enumerate(zip(p["habitat_sites"], (12.5, 4.2), ("fair", "poor")))]


# ------------------------------------------------------------------ reading
def fetch(db: Session, kind: str, me, days: int = 365, demo_mode: bool = False) -> list[dict]:
    """Rows as dicts. Citizens get only their own. demo_mode returns invented rows and never touches the DB."""
    if demo_mode:
        rows = demo(kind)
        return [r for r in rows if _recent(r, kind, days)]
    M, q = KINDS[kind], None
    q = db.query(M)
    if kind in DATE_COL:
        q = q.filter(getattr(M, DATE_COL[kind]) >= date.today() - timedelta(days=days)).order_by(getattr(M, DATE_COL[kind]).desc(), M.id.desc())
    if me.role == "citizen" and hasattr(M, "reporter"):
        q = q.filter(M.reporter == me.username)
    return [_iso(as_dict(r)) for r in q.limit(5000).all()]


def _iso(d: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in d.items()}


def _recent(r: dict, kind: str, days: int) -> bool:
    c = DATE_COL.get(kind)
    return c is None or r[c] >= (date.today() - timedelta(days=days)).isoformat()


def season(day: str) -> str:
    return "migratory (Oct-Mar)" if int(day[5:7]) in (10, 11, 12, 1, 2, 3) else "resident (Apr-Sep)"


def bird_trend(rows: list[dict]) -> dict:
    by_month, species = defaultdict(lambda: [0, set()]), Counter()
    for r in rows:
        m = by_month[r["count_date"][:7]]
        m[0] += r["count"]
        m[1].add(r["species_name"])
        species[r["species_name"]] += r["count"]
    months = [{"month": k, "total": v[0], "species": len(v[1]), "season": season(k + "-01")} for k, v in sorted(by_month.items())]
    return {"months": months, "top_species": [{"species_name": k, "total": v} for k, v in species.most_common(10)]}


def summary(reports, strands, birds, roosts, habitats, pii: bool, days: int) -> dict:
    since7 = (date.today() - timedelta(days=CLUSTER_DAYS)).isoformat()
    dead_birds = sum(r["count_dead"] for r in reports if r["species_group"] in BIRD_GROUPS and r["event_date"] >= since7)
    bat_events = sum(1 for r in reports if r["species_group"] == "bat" and (r["bat_contact"] or r["count_dead"])) \
        + sum(1 for r in roosts if r["dead_count"] or r["human_contacts"])
    wards = Counter(r["ward_id"] for r in reports if r["ward_id"] is not None)
    ward_rows = [{"ward_id": w, "reports": common.suppress(n, pii)} for w, n in sorted(wards.items())]
    n_all = len(reports) + len(strands) + len(birds) + len(roosts) + len(habitats)
    head = ("No wildlife records yet. Reports, strandings, bird counts and roost visits will appear here once recorded."
            if not n_all else
            f"{dead_birds} dead wild birds reported in the last {CLUSTER_DAYS} days, {bat_events} bat event(s) and "
            f"{len(strands)} stranding(s) in the last {days} days.")
    return {"days": days, "headline": head, "empty": n_all == 0, "dead_birds_7d": dead_birds, "bat_events": bat_events,
            "reports": len(reports), "strandings": len(strands), "bird_species": len({b["species_name"] for b in birds}),
            "roost_visits": len(roosts), "habitat_sites": len(habitats), "wards": ward_rows,
            "rule": f"A cluster of {CLUSTER_DEAD} or more dead wild birds within {CLUSTER_KM:g} km in {CLUSTER_DAYS} days "
                    f"raises a signal ({WOAH_AI}). Any bat die-off or human-bat contact raises a Nipah awareness signal.",
            "map": [{"lat": r["lat"], "lon": r["lon"], "label": f"{r['species_group']} {r['count_dead']} dead",
                     "level": "warning" if r["species_group"] in BIRD_GROUPS and r["count_dead"] >= CLUSTER_DEAD else "watch"}
                    for r in reports if r["lat"] is not None and r["count_dead"]]}


# ------------------------------------------------------------------ Darwin Core
DWC_COLS = ["occurrenceID", "basisOfRecord", "eventDate", "scientificName", "taxonRank", "vernacularName", "kingdom",
            "individualCount", "occurrenceStatus", "decimalLatitude", "decimalLongitude", "geodeticDatum",
            "coordinateUncertaintyInMeters", "countryCode", "stateProvince", "locality", "recordedBy", "datasetName",
            "dataGeneralizations", "occurrenceRemarks"]


def dwc_rows(reports, strands, birds, roosts) -> list[dict]:
    base = {"basisOfRecord": "HumanObservation", "geodeticDatum": "EPSG:4326", "countryCode": "IN", "stateProvince": "Kerala",
            "kingdom": "Animalia", "datasetName": "Kerala Coastal One Health Observatory, wildlife (A9)"}
    sites = {s["code"]: s for s in partners()["wetland_sites"]}
    out = []

    def add(oid, day, group, sci, vern, n, status, lat, lon, loc, role, remarks, general=None):
        name, rank = (sci, "species") if sci else TAXON.get(group, ("Animalia", "kingdom"))
        out.append({**base, "occurrenceID": oid, "eventDate": day, "scientificName": name, "taxonRank": rank,
                    "vernacularName": vern or "", "individualCount": n, "occurrenceStatus": status,
                    "decimalLatitude": "" if lat is None else lat, "decimalLongitude": "" if lon is None else lon,
                    "coordinateUncertaintyInMeters": "" if lat is None else (1000 if general else 100), "locality": loc or "",
                    "recordedBy": role or "", "dataGeneralizations": general or "", "occurrenceRemarks": remarks})
    for r in reports:
        add(f"oh-w3-wild:report:{r['id']}", r["event_date"], r["species_group"], r["scientific_name"], r["species_name"],
            r["count_dead"] + r["count_sick"], "present", r["lat"], r["lon"], r["site_name"], r["reporter_role"],
            f"dead {r['count_dead']}; sick {r['count_sick']}")
    for r in strands:
        add(f"oh-w3-wild:stranding:{r['id']}", r["event_date"], r["taxon_group"], r["scientific_name"], r["species_name"],
            r["individuals"], "present", r["lat"], r["lon"], r["site_name"], r["reporter_role"],
            f"stranding condition code {r['condition_code']} ({CONDITIONS.get(r['condition_code'], '')})")
    for r in birds:
        s = sites.get(r["site_code"], {})
        add(f"oh-w3-wild:birdcount:{r['id']}", r["count_date"], "migratory_waterbird", r["scientific_name"], r["species_name"],
            r["count"], "present" if r["count"] else "absent", s.get("lat"), s.get("lon"), s.get("name", r["site_code"]),
            r["reporter_role"], "waterbird count")
    for r in roosts:        # roost positions are generalised (rounded, 1 km) so roosts are not exposed
        la = None if r["lat"] is None else round(r["lat"], 2)
        lo = None if r["lon"] is None else round(r["lon"], 2)
        add(f"oh-w3-wild:roost:{r['id']}", r["visit_date"], "bat", None, r["species_name"], r["approx_count"] or 0, "present",
            la, lo, r["roost_code"], r["reporter_role"], f"roost visit; disturbance {r['disturbance']}",
            "coordinates rounded to 0.01 degree (sensitive roost)")
    return out


def dwc_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, DWC_COLS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v) for k, v in r.items()})
    return buf.getvalue()
