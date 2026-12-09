"""E5 larval indices and H7 case linkage / ward vector risk (docs/W2_VECTOR.md).

Index definitions (WHO / NCVBDC):  HI = houses positive / houses inspected x 100;  CI = positive containers /
wet containers x 100;  BI = positive containers per 100 houses inspected.
"""
import csv
import io
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..models import GeoWard, Household, IdspCase, Weather
from ..onehealth.common import raise_signal
from ..onehealth.core_tables import SEVERITIES
from . import config
from .vector_tables import VectorRisk, VectorSurvey

PLAYBOOKS = Path(__file__).with_name("vector_playbooks.json")


def cfg() -> dict:
    return config.load("vector")


def container_types() -> list[str]:
    return list(cfg().get("container_types", []))


def species_list() -> list[str]:
    return list(cfg().get("species", {}).get("list", []))


def playbooks() -> dict:
    with open(PLAYBOOKS, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ indices

def indices(houses: int, hpos: int, wet: int, cpos: int) -> dict:
    return {"hi": round(100 * hpos / houses, 1) if houses else None,
            "ci": round(100 * cpos / wet, 1) if wet else None,
            "bi": round(100 * cpos / houses, 1) if houses else None}


def level_of(value: float | None, t: dict) -> str:
    if value is None:
        return "normal"
    for lv in ("alert", "warning", "watch"):
        if value >= t[lv]:
            return lv
    return "normal"


def worst(*levels: str) -> str:
    return max(levels, key=SEVERITIES.index, default="normal")


def larval_level(idx: dict, houses: int) -> tuple[str, list[dict]]:
    """Highest level crossed by HI, CI or BI, and the indices that crossed it. Too few houses: normal."""
    t = cfg().get("larval_thresholds", {})
    if houses < t.get("min_houses", 0):
        return "normal", []
    per = {k: level_of(idx[k], t[k]) for k in ("hi", "ci", "bi")}
    top = worst(*per.values())
    drivers = [{"factor": k.upper(), "value": idx[k], "level": lv} for k, lv in per.items() if lv != "normal"]
    return top, sorted(drivers, key=lambda d: -SEVERITIES.index(d["level"]))


def ward_months(db: Session, ward_id: int | None = None, months: int = 12) -> list[dict]:
    """Monthly per-ward index table, newest month first."""
    since = date.today().replace(day=1) - timedelta(days=31 * (months - 1))
    q = db.query(VectorSurvey).filter(VectorSurvey.survey_date >= since)
    if ward_id:
        q = q.filter(VectorSurvey.ward_id == ward_id)
    acc: dict = defaultdict(lambda: [0, 0, 0, 0, 0])
    for s in q:
        a = acc[(s.ward_id, s.survey_date.strftime("%Y-%m"))]
        a[0] += s.houses_inspected; a[1] += s.houses_positive; a[2] += s.containers_wet; a[3] += s.containers_positive; a[4] += 1
    out = []
    for (w, mth), (h, hp, wet, cp, n) in acc.items():
        idx = indices(h, hp, wet, cp)
        lv, _ = larval_level(idx, h)
        out.append({"ward_id": w, "month": mth, "surveys": n, "houses_inspected": h, "houses_positive": hp,
                    "containers_wet": wet, "containers_positive": cp, **idx, "level": lv})
    return sorted(out, key=lambda r: (r["month"], r["ward_id"]), reverse=True)


def latest_by_ward(db: Session) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for r in ward_months(db):                       # newest first
        out.setdefault(r["ward_id"], r)
    return out


# ------------------------------------------------------------------ intake

def _int(v, name: str) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError(f"{name} is not a number")
    if n < 0:
        raise ValueError(f"{name} is negative")
    return n


def _num(v):
    return None if v in (None, "") else float(v)


def record_survey(db: Session, row: dict, actor: str) -> VectorSurvey | None:
    """Validate and store one survey row (JSON or CSV). Returns None for a repeated client_id. Raises ValueError."""
    ward_id = _int(row.get("ward_id"), "ward_id")
    if db.get(GeoWard, ward_id) is None:
        raise ValueError(f"unknown ward_id {ward_id}")
    try:
        day = date.fromisoformat(str(row.get("survey_date"))[:10])
    except ValueError:
        raise ValueError("survey_date must be YYYY-MM-DD")
    if day > date.today():
        raise ValueError("survey_date is in the future")
    houses, hpos = _int(row.get("houses_inspected"), "houses_inspected"), _int(row.get("houses_positive") or 0, "houses_positive")
    by_type: dict = {}
    for t in container_types():                      # per-type columns: <type>_wet / <type>_pos  (CSV) or containers list (JSON)
        if row.get(f"{t}_wet") not in (None, ""):
            by_type[t] = {"wet": _int(row.get(f"{t}_wet"), f"{t}_wet"), "positive": _int(row.get(f"{t}_pos") or 0, f"{t}_pos")}
    for c in row.get("containers") or []:
        t = str(c.get("type"))
        if t not in container_types():
            raise ValueError(f"unknown container type '{t}'")
        by_type[t] = {"wet": _int(c.get("wet"), "wet"), "positive": _int(c.get("positive") or 0, "positive")}
    if by_type:
        wet, cpos = sum(v["wet"] for v in by_type.values()), sum(v["positive"] for v in by_type.values())
    else:
        wet, cpos = _int(row.get("containers_wet"), "containers_wet"), _int(row.get("containers_positive") or 0, "containers_positive")
    if houses == 0:
        raise ValueError("houses_inspected must be above 0")
    if hpos > houses:
        raise ValueError("houses_positive is more than houses_inspected")
    if cpos > wet or any(v["positive"] > v["wet"] for v in by_type.values()):
        raise ValueError("positive containers are more than wet containers")
    cid = (str(row.get("client_id") or "").strip() or None)
    if cid and db.query(VectorSurvey).filter_by(client_id=cid).first():
        return None
    s = VectorSurvey(client_id=cid, ward_id=ward_id, survey_date=day, houses_inspected=houses, houses_positive=hpos,
                     containers_wet=wet, containers_positive=cpos, by_type=by_type, lat=_num(row.get("lat")),
                     lon=_num(row.get("lon")), note=(row.get("note") or None) and str(row["note"])[:300], surveyed_by=actor)
    db.add(s)
    db.flush()
    return s


def intake_surveys(db: Session, rows: list[dict], actor: str) -> dict:
    ok = dup = 0
    errors = []
    for i, r in enumerate(rows, 1):
        try:
            if record_survey(db, r, actor) is None:
                dup += 1
            else:
                ok += 1
        except (ValueError, TypeError, AttributeError) as e:
            errors.append({"row": i, "reason": str(e)})
    return {"ok": ok, "duplicates": dup, "rejected": len(errors), "errors": errors[:50]}


def read_csv(text: str) -> list[dict]:
    return [{(k or "").strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items() if k}
            for r in csv.DictReader(io.StringIO(text.lstrip("﻿")))]


# ------------------------------------------------------------------ H7 cases

def _disease(c: IdspCase) -> str | None:
    d = (c.p_diagnosis or c.suspect or "").lower()
    if d.startswith("malaria"):
        d = "malaria"
    return d if d in cfg().get("case_rules", {}).get("diseases", []) else None


def ward_cases(db: Session, since: date) -> list[dict]:
    """Verified or lab-positive IDSP cases of the vector-borne diseases since a date, each with its ward.
    Read only. Cases whose house has no ward are left out."""
    wards = {h.hh_id: (h.current_ward_id or h.issued_ward_id) for h in db.query(Household)}
    out = []
    q = db.query(IdspCase).filter(or_(IdspCase.status == "verified", IdspCase.lab_result == "positive"))
    for c in q:
        d, day = _disease(c), c.onset or c.first_reported
        w = wards.get(c.hh_id)
        if d and day and day >= since and w and c.status not in ("not_case", "duplicate", "unreachable"):
            out.append({"ward_id": w, "disease": d, "day": day, "lab": c.lab_result == "positive"})
    return out


def week_of(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def case_level(disease: str, n14: int) -> str:
    r = cfg().get("case_rules", {})
    need = r.get("cluster_min", {}).get(disease, r.get("cluster_min", {}).get("default", 2))
    if n14 >= 2 * need:
        return "alert"
    if n14 >= need:
        return "warning"
    return "watch" if n14 else "normal"


def rain_14d(db: Session, today: date) -> float | None:
    v = db.query(func.sum(Weather.rain_mm)).filter(Weather.day > today - timedelta(days=14), Weather.day <= today).scalar()
    return None if v is None else round(float(v), 1)


# ------------------------------------------------------------------ risk + signals

def compute_risk(db: Session, today: date | None = None) -> list[VectorRisk]:
    """Ward vector risk for today = worst of larval level and case-cluster level; heavy rain lifts a watch-or-worse
    ward one step. Raises E5 (larval warning+) and H7 (case cluster) signals. Idempotent; caller commits."""
    today = today or date.today()
    rules = cfg().get("case_rules", {})
    window = rules.get("window_days", 14)
    cases = ward_cases(db, today - timedelta(days=28))
    rain = rain_14d(db, today)
    bump = rules.get("rain_14d_mm_bump")
    latest = latest_by_ward(db)
    ward_ids = set(latest) | {c["ward_id"] for c in cases}
    rows = []
    for w in sorted(ward_ids):
        lat = latest.get(w)
        l_lv, l_drv = larval_level({k: lat[k] for k in ("hi", "ci", "bi")}, lat["houses_inspected"]) if lat else ("normal", [])
        mine = [c for c in cases if c["ward_id"] == w]
        c_lv, c_drv, per = "normal", [], defaultdict(int)
        for c in mine:
            if c["day"] > today - timedelta(days=window):
                per[c["disease"]] += 1
        for d, n in per.items():
            lv = case_level(d, n)
            if lv != "normal":
                c_drv.append({"factor": f"cases_{d}", "value": n, "level": lv})
            c_lv = worst(c_lv, lv)
            if SEVERITIES.index(lv) >= 2:
                raise_signal(db, source_module="H7", dedup_key=f"H7-{d}-w{w}", pillar="human", kind="vector_case_cluster",
                             severity=lv, ward_id=w, title_en=f"{n} verified {d} case(s) in ward within {window} days",
                             title_ml=f"{window} ദിവസത്തിനുള്ളിൽ വാർഡിൽ {n} സ്ഥിരീകരിച്ച {d} കേസുകൾ",
                             ref_table="w2_vector_risk", ref_id=str(w), detail={"disease": d, "cases": n, "window_days": window})
        if lat and SEVERITIES.index(l_lv) >= 2:
            raise_signal(db, source_module="E5", dedup_key=f"E5-w{w}-{lat['month']}", pillar="environment", kind="larval_index",
                         severity=l_lv, ward_id=w, title_en=f"Larval indices {l_lv} in ward ({lat['month']}): BI {lat['bi']}, HI {lat['hi']}",
                         title_ml=f"വാർഡിൽ ലാർവ സൂചിക {l_lv}: BI {lat['bi']}, HI {lat['hi']}",
                         ref_table="w2_vector_survey", ref_id=str(w), detail={k: lat[k] for k in ("month", "hi", "ci", "bi", "houses_inspected")})
        level = worst(l_lv, c_lv)
        key = lambda d: -SEVERITIES.index(d["level"])
        base = l_drv[:1] + c_drv[:1]                       # always show the top larval and the top case driver
        drivers = sorted(base + sorted([d for d in l_drv + c_drv if d not in base], key=key)[:1], key=key)
        if bump and rain is not None and rain >= bump and level != "normal" and level != "alert":
            level = SEVERITIES[SEVERITIES.index(level) + 1]
            drivers = drivers[:2] + [{"factor": "rain_14d_mm", "value": rain, "level": level}]
        row = db.query(VectorRisk).filter_by(ward_id=w, day=today).first() or VectorRisk(ward_id=w, day=today)
        row.level, row.larval_level, row.case_level, row.drivers = level, l_lv, c_lv, drivers[:3]
        row.cases_4w, row.computed_at = len(mine), datetime.utcnow()
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def run_jobs(db: Session, today: date | None = None) -> dict:
    """Hourly-safe: recompute today's ward risk and raise signals (dedup keys make repeats updates, not new rows)."""
    rows = compute_risk(db, today)
    db.commit()
    return {"wards": len(rows), "warning_plus": sum(1 for r in rows if SEVERITIES.index(r.level) >= 2)}
