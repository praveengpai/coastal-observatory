"""Q&A assistant (Phase 2): answers questions about ward-level aggregates from playbooks, rankings and forecasts.

Privacy design (spec: no names, phones or health records to any outside AI service):
  * The answer is built from templates over ward-level aggregates. No person, household or phone data is ever read.
  * The user's free text is classified locally into (intent, disease, unit) and then DISCARDED: it is never stored,
    never sent out. The log keeps only intent / disease / unit.
  * If the optional language-model hook is enabled (forecast.json "llm", off by default), `redact_for_llm` builds the
    outgoing payload from an allow-list of keys, hides counts of 1-4, and `assert_clean` refuses any string that
    looks like a phone number, household code, bottle code, e-mail or long number. The model only rephrases the
    template answer; on any failure the template answer is returned.
"""
import json
import os
import re
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from .. import epidemic_rules as rules
from ..epidemic_models import EpiPlaybook, EpiRisk
from ..models import GeoLsgi, GeoWard
from . import forecast as fc
from . import forecast_ops as ops
from .forecast_tables import FcAnomaly, FcForecast, FcQaLog

PLAYBOOKS = Path(__file__).resolve().parent.parent / "playbooks"
SMALL = 5
PHONE = re.compile(r"(?<![\w-])\+?(?:\d[\s\-()]?){9,}(?![\w-])")
HH_CODE = re.compile(r"\bKL[\s\-]?\d[\d\s\-]{8,}\d\b|\b[A-Z]{2,5}-\d{3,4}\b|\bWS-\d{6}\b|\bW\d{9}\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LONG_DIGITS = re.compile(r"\d{7,}")
URL = re.compile(r"https?://\S+", re.I)
ALLOWED_KEYS = {"task", "intent", "disease", "disease_name", "unit_label", "level", "score", "reasons", "forecast",
                "horizon", "week", "mean", "range", "model", "flags", "methods", "stock", "item", "status",
                "playbook", "title", "actions", "action", "owner", "approved", "draft_answer", "context", "experimental"}
COUNT_KEYS = {"cases_4w", "severe_4w", "sources_unsafe", "sources_tested", "cases", "n", "count"}


def scrub_text(s: str) -> str:
    """Remove anything that looks like a phone, household or bottle code, e-mail, URL or long number."""
    for rx in (EMAIL, URL, HH_CODE, PHONE, LONG_DIGITS):
        s = rx.sub("[removed]", s)
    return s


def redact_for_llm(obj, _depth: int = 0):
    """Allow-list copy of a context: unknown keys dropped, counts 1-4 shown as '<5', strings scrubbed."""
    if _depth > 5:
        return None
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in COUNT_KEYS:
                if isinstance(v, (int, float)) and 0 < v < SMALL:
                    out[k] = "<5"
                elif isinstance(v, (int, float, str)):
                    out[k] = v if not isinstance(v, str) else scrub_text(v)
            elif k in ALLOWED_KEYS:
                out[k] = redact_for_llm(v, _depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact_for_llm(v, _depth + 1) for v in list(obj)[:50]]
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, bool) or obj is None or isinstance(obj, (int, float)):
        return obj
    return None


def assert_clean(payload) -> None:
    """Last gate before anything leaves the server."""
    text = json.dumps(payload, ensure_ascii=False)
    for rx in (EMAIL, URL, HH_CODE, PHONE, LONG_DIGITS):
        if rx.search(text):
            raise ValueError("Outgoing payload still holds personal-looking data; refused.")


# ------------------------------------------------------------------ understanding the question

DISEASE_WORDS = {"add": ("diarrh", "loose motion", "vayarilakkam", " add "), "cholera": ("cholera",),
                 "hepatitis": ("hepatitis", "jaundice", "yellow"), "typhoid": ("typhoid",),
                 "lepto": ("lepto", "rat fever", "elippani"), "dengue": ("dengue",)}
INTENT_WORDS = [("stock", ("stock", "ors", "zinc", "chlorine", "bleaching", "kit", "ppe", "volunteer", "shortfall", "supply")),
                ("anomaly", ("unusual", "anomal", "flag", "above expected", "spike", "alert")),
                ("forecast", ("forecast", "expect", "next week", "coming", "predict", "weeks ahead", "will ")),
                ("playbook", ("playbook", "what should", "what do we do", "action", "response", "steps", "advice")),
                ("ranking", ("risk", "rank", "highest", "worst", "level", "threat", "watch")),
                ("model", ("model", "accuracy", "learning"))]


def parse_question(db: Session, q: str, ward_id: int | None, unit_labels: dict) -> dict:
    ql = f" {q.lower()} "
    disease = next((d for d, words in DISEASE_WORDS.items() if any(w in ql for w in words)), None)
    intent = next((i for i, words in INTENT_WORDS if any(w in ql for w in words)), "ranking" if disease else "help")
    unit = f"W{ward_id}" if ward_id else None
    if unit is None:
        for key, lab in sorted(unit_labels.items(), key=lambda kv: -len(kv[1])):
            if lab.lower() in ql:
                unit = key
                break
    if unit is None:
        m = re.search(r"ward\s*(?:no\.?\s*)?(\d{1,3})", ql)
        if m:
            hits = [k for k in unit_labels if re.search(rf"\bward {int(m.group(1))}\b", unit_labels[k].lower())]
            unit = hits[0] if len(hits) == 1 else None
    return {"intent": intent, "disease": disease, "unit": unit}


def _unit_labels(db: Session) -> dict:
    keys = {r[0] for r in db.query(EpiRisk.unit_key).distinct()} | {r[0] for r in db.query(FcForecast.unit_key).distinct()}
    return {k: fc.unit_label(db, k) for k in keys}


# ------------------------------------------------------------------ aggregates

def _small(n) -> str:
    return "fewer than 5" if n is not None and n < SMALL else str(int(round(n)))


def playbook_for(db: Session, disease: str | None) -> dict | None:
    key = rules.DISEASES.get(disease or "", (None, None, None))[2]
    if not key or not (PLAYBOOKS / f"{key}.json").exists():
        return None
    body = json.loads((PLAYBOOKS / f"{key}.json").read_text(encoding="utf-8"))
    ok = db.query(EpiPlaybook).filter(EpiPlaybook.key == key, EpiPlaybook.mo_at.isnot(None), EpiPlaybook.dso_at.isnot(None),
                                      EpiPlaybook.retired.is_(False)).first()
    acts = [{"owner": a.get("owner_role"), "action": a.get("text_en")} for a in body.get("actions", [])
            if a.get("kind") != "clinical"][:4]
    return {"title": body.get("title"), "approved": bool(ok), "actions": acts}


def gather(db: Session, parsed: dict, today: date) -> dict:
    """Ward-level aggregates only, with small counts already hidden."""
    unit, disease = parsed["unit"], parsed["disease"]
    ctx = {"intent": parsed["intent"], "disease": disease,
           "disease_name": rules.DISEASES[disease][0] if disease in rules.DISEASES else None,
           "unit_label": fc.unit_label(db, unit) if unit else None}
    wk = rules.latest_week(db)
    q = db.query(EpiRisk).filter(EpiRisk.week_start == wk) if wk else None
    if q is not None:
        if unit:
            q = q.filter(EpiRisk.unit_key == unit)
        if disease:
            q = q.filter(EpiRisk.disease == disease)
        rows = q.order_by(EpiRisk.score.desc()).limit(5 if unit or disease else 5).all()
        ctx["level"] = [{"unit_label": fc.unit_label(db, r.unit_key), "disease": r.disease, "level": r.level,
                         "score": r.score, "reasons": [f["text_safe"] for f in (r.factors or [])[:3]]} for r in rows]
    fq = db.query(FcForecast)
    origin = db.query(FcForecast.origin_week).order_by(FcForecast.origin_week.desc()).first()
    if origin:
        fq = fq.filter(FcForecast.origin_week == origin[0])
        if unit:
            fq = fq.filter(FcForecast.unit_key == unit)
        if disease:
            fq = fq.filter(FcForecast.disease == disease)
        fr = fq.order_by(FcForecast.hi.desc(), FcForecast.horizon).limit(8).all()
        ctx["forecast"] = [{"unit_label": fc.unit_label(db, r.unit_key), "disease": r.disease, "horizon": r.horizon,
                            "week": r.target_week.isoformat(),
                            "mean": "fewer than 5" if r.hi < SMALL else str(round(r.mean, 1)),
                            "range": "fewer than 5" if r.hi < SMALL else f"{int(r.lo)} to {int(r.hi)}",
                            "model": r.model} for r in fr]
    aw = db.query(FcAnomaly.week_start).order_by(FcAnomaly.week_start.desc()).first()
    if aw:
        aq = db.query(FcAnomaly).filter(FcAnomaly.week_start == aw[0], FcAnomaly.flagged.is_(True))
        if unit:
            aq = aq.filter(FcAnomaly.unit_key == unit)
        if disease:
            aq = aq.filter(FcAnomaly.disease == disease)
        grp: dict = {}
        for r in aq:
            grp.setdefault((r.unit_key, r.disease), []).append(r.method)
        ctx["flags"] = [{"unit_label": fc.unit_label(db, k[0]), "disease": k[1], "methods": v, "week": aw[0].isoformat()}
                        for k, v in list(grp.items())[:8]]
    if parsed["intent"] == "stock":
        chk = ops.stock_check(db)
        ctx["stock"] = [{"unit_label": r["scope"], "item": r["item_en"], "status": r["status"]}
                        for r in chk["rows"] if r["status"] != "ok" and (not unit or r["unit"] == unit)][:10]
    if parsed["intent"] == "playbook" or disease:
        ctx["playbook"] = playbook_for(db, disease)
    return ctx


# ------------------------------------------------------------------ template answerer

HELP = ("I can answer about ward-level risk, forecasts, unusual-pattern flags, stock shortfalls and the playbook "
        "actions for a disease. Try: 'What is the risk for diarrhoea in Vypeen ward 3?', 'Forecast for leptospirosis', "
        "'Which wards have a stock shortfall?', 'What does the diarrhoea playbook say?'")


def compose(ctx: dict) -> tuple[str, list]:
    intent, parts, src = ctx["intent"], [], []
    where = f" in {ctx['unit_label']}" if ctx.get("unit_label") else ""
    dn = ctx.get("disease_name")
    if intent == "help":
        return HELP, []
    if intent in ("ranking", "model") and ctx.get("level"):
        src.append("threat ranking (verified cases, water, weather)")
        for r in ctx["level"]:
            parts.append(f"{r['unit_label']}, {rules.DISEASES.get(r['disease'], (r['disease'],))[0]}: {r['level']}"
                         + (f" ({'; '.join(r['reasons'])})" if r["reasons"] else ""))
    if intent == "forecast":
        src.append("experimental forecast")
        if ctx.get("forecast"):
            for f in ctx["forecast"][:6]:
                parts.append(f"{f['unit_label']}, {rules.DISEASES.get(f['disease'], (f['disease'],))[0]}, week of "
                             f"{f['week']}: about {f['mean']} verified cases (80% range {f['range']}; {f['model']})")
        else:
            parts.append("No forecast has been made for this selection yet")
    if intent == "anomaly":
        src.append("anomaly flags (EARS C1-C3, Farrington-like)")
        parts += [f"{f['unit_label']}, {rules.DISEASES.get(f['disease'], (f['disease'],))[0]}: flagged by "
                  f"{', '.join(f['methods'])} for the week of {f['week']}" for f in ctx.get("flags", [])] or \
            ["No unusual pattern flagged in the latest week for this selection"]
    if intent == "stock":
        src.append("stock list and forecast")
        parts += [f"{s['unit_label']}: {s['item']} {s['status'].replace('_', ' ')}" for s in ctx.get("stock", [])] or \
            ["No stock shortfall flagged for this selection"]
    if intent == "playbook" or (intent == "ranking" and not ctx.get("level") and ctx.get("playbook")):
        pb = ctx.get("playbook")
        src.append("playbook")
        if pb:
            parts.append(f"{pb['title']} ({'approved' if pb['approved'] else 'DRAFT, not yet approved by MO and DSO'}): "
                         + "; ".join(f"{a['owner']}: {a['action']}" for a in pb["actions"]))
        else:
            parts.append("There is no playbook for this disease yet")
    if not parts:
        return f"I have nothing on file for {dn or 'that question'}{where} yet.\n\n" + HELP, src
    return (f"{(dn or 'Overview')}{where}: " if dn or where else "") + " | ".join(parts) + \
        ". Experimental, for DSO and scientists; a person decides.", src


# ------------------------------------------------------------------ optional language-model hook

def llm_conf() -> dict:
    return fc.cfg("llm")


def llm_rephrase(draft: str, ctx: dict) -> str | None:
    """Ask the configured provider to rephrase the template answer. None when disabled, unconfigured or failing."""
    conf = llm_conf()
    token = os.environ.get(conf.get("token_env", ""), "")
    if not conf.get("enabled") or not token or "TBC" in str(conf.get("endpoint", "")):
        return None
    payload = redact_for_llm({"task": "Rephrase the draft answer in plain English for a health officer. Add no new facts "
                                      "or numbers.", "draft_answer": draft, "context": ctx})
    try:
        assert_clean(payload)
        import requests
        r = requests.post(conf["endpoint"], timeout=float(conf.get("timeout_s", 20)),
                          headers={"Authorization": f"Bearer {token}"},
                          json={"model": conf.get("model"), "messages": [
                              {"role": "system", "content": payload["task"]},
                              {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]})
        r.raise_for_status()
        j = r.json()
        txt = (j.get("choices") or [{}])[0].get("message", {}).get("content") or (j.get("content") or [{}])[0].get("text")
        return scrub_text(txt) if txt else None
    except Exception:
        return None


def answer(db: Session, question: str, ward_id: int | None, username: str, role: str, today: date | None = None) -> dict:
    today = today or date.today()
    maxc = int(fc.cfg("qa").get("max_question_chars", 400))
    parsed = parse_question(db, question[:maxc], ward_id, _unit_labels(db))
    ctx = gather(db, parsed, today)
    text, sources = compose(ctx)
    provider = "template"
    better = llm_rephrase(text, ctx) if parsed["intent"] != "help" else None
    if better:
        text, provider = better, str(llm_conf().get("provider", "llm"))
    db.add(FcQaLog(username=username, role=role, intent=parsed["intent"], disease=parsed["disease"],
                   unit_key=parsed["unit"], provider=provider))
    db.commit()
    return {"answer": text, "sources": sources, "intent": parsed["intent"], "disease": parsed["disease"],
            "unit": parsed["unit"], "provider": provider, "experimental": True,
            "privacy": "Ward-level aggregates only. Your question text is not stored and nothing about people is used."}
