"""Connectors: external datasets (CSV/XLSX upload with a saved column -> code mapping, partner API ingest) and API keys.

A dataset is a declared module named `ext.<key>`; each mapped column becomes the code `ext.<key>.<code>`. Rows are
upserted by (dataset, entity id, date), so a re-upload corrects rather than duplicates. Columns that look like
names, phones, addresses, e-mails or ID numbers cannot be mapped, and text values that look like a phone or an
e-mail are dropped by the engine.
"""
import hashlib
import re
import secrets
from datetime import datetime

from sqlalchemy.orm import Session

from . import engine, registry
from .tables import BrainApiKey, BrainDataset, audit

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,29}$")
PII_COLUMN = re.compile(r"(name|phone|mobile|whatsapp|address|email|e-mail|aadhaar|aadhar|ration|voter|pan_no|"
                        r"passport|dob|birth|contact)", re.I)
DATASET_ENTITIES = ("household", "person", "ward", "source", "sample", "camp", "region")
DATASET_EDITORS = ("admin", "coordinator", "scientist")
DEFAULT_ROLES = registry.ANALYSTS
MAX_ROWS = 20000


class MappingError(ValueError):
    pass


# ------------------------------------------------------------------ datasets

def _defs_for(ds: BrainDataset) -> list:
    roles = tuple(ds.roles.split()) if ds.roles else DEFAULT_ROLES
    out = []
    for c in ds.columns or []:
        out.append(registry.ObsDef(code=f"ext.{ds.key}.{c['code']}", label_en=c.get("label_en") or c["code"],
                                   label_ml=c.get("label_ml") or "", type=c.get("type", "num"), unit=c.get("unit"),
                                   allowed=tuple(c.get("allowed") or ()), roles=roles,
                                   entity_types=(ds.entity_type,), suppress=ds.suppress,
                                   description=f"External dataset {ds.key}, column {c['column']}",
                                   module=f"ext.{ds.key}"))
    return out


def dataset_defs(db: Session) -> list:
    out = []
    try:
        for ds in db.query(BrainDataset).filter(BrainDataset.active.is_(True)):
            out += _defs_for(ds)
    except Exception:
        db.rollback()
    return out


def module_rows(db: Session) -> list:
    rows = []
    for ds in db.query(BrainDataset).filter(BrainDataset.active.is_(True)):
        rows.append((f"ext.{ds.key}", ds.label_en, ds.label_ml, "external", [ds.entity_type],
                     [d.code for d in _defs_for(ds)], "1"))
    return rows


def save_dataset(db: Session, body: dict, username: str) -> BrainDataset:
    key = (body.get("key") or "").strip().lower()
    if not KEY_RE.match(key):
        raise MappingError("Dataset key: 2-30 characters, lower-case letters, digits and _ (start with a letter).")
    et = body.get("entity_type")
    if et not in DATASET_ENTITIES:
        raise MappingError(f"entity_type must be one of: {', '.join(DATASET_ENTITIES)}.")
    idc = (body.get("id_column") or "").strip().lower()[:60]
    if not idc:
        raise MappingError("id_column is required (the column holding the household code, ward id, etc.).")
    cols, seen = [], set()
    for c in body.get("columns") or []:
        col = (c.get("column") or "").strip().lower()
        code = (c.get("code") or col).strip().lower()
        if not col or not re.fullmatch(r"[a-z0-9_]{1,40}", code):
            raise MappingError(f"Column '{col}': code must be lower-case letters, digits and _.")
        if PII_COLUMN.search(col) or PII_COLUMN.search(code):
            raise MappingError(f"Column '{col}' looks like personal information (name, phone, address, ID number) "
                               "and cannot be mapped into the brain.")
        if c.get("type", "num") not in registry.VALUE_TYPES:
            raise MappingError(f"Column '{col}': type must be num, bool or text.")
        if code in seen:
            raise MappingError(f"Code '{code}' is used twice.")
        seen.add(code)
        if len(col) > 60:
            raise MappingError(f"Column name '{col[:20]}...' is too long (60 characters at most).")
        cols.append({"column": col, "code": code, "type": c.get("type", "num"), "unit": (c.get("unit") or "")[:16] or None,
                     "label_en": c.get("label_en") or code, "label_ml": c.get("label_ml") or "",
                     "allowed": list(c.get("allowed") or [])})
    if not cols:
        raise MappingError("Map at least one column to a code.")
    roles = [r for r in (body.get("roles") or []) if r in registry.ALL]
    ds = db.get(BrainDataset, key) or BrainDataset(key=key, created_by=username)
    ds.label_en = (body.get("label_en") or key)[:120]
    ds.label_ml = (body.get("label_ml") or "")[:240] or None
    ds.entity_type, ds.id_column, ds.columns = et, idc, cols
    ds.date_column = (body.get("date_column") or "").strip().lower()[:60] or None
    ds.ward_column = (body.get("ward_column") or "").strip().lower()[:60] or None
    ds.site_column = (body.get("site_column") or "").strip().lower()[:60] or None
    ds.roles = " ".join(roles)
    ds.suppress = bool(body.get("suppress", True))
    ds.active, ds.updated_at = True, datetime.utcnow()
    db.merge(ds)
    audit(db, username, "dataset_saved", key, {"entity_type": et, "codes": [c["code"] for c in cols],
                                              "roles": roles})
    db.commit()
    registry.sync(db)
    return db.get(BrainDataset, key)


def _entity_id(ds: BrainDataset, raw: str) -> str | None:
    v = (raw or "").strip()
    if not v:
        return None
    if ds.entity_type == "household":
        from ..households import resolve_code
        code, kind = resolve_code(v)
        return code if kind != "invalid" else None
    if ds.entity_type == "ward":
        return str(int(float(v))) if re.fullmatch(r"\d+(\.0)?", v) else None
    return v.upper() if ds.entity_type in ("person", "sample", "source", "camp") else v


def ingest_rows(db: Session, ds: BrainDataset, rows: list[dict], actor: str, via: str = "user",
                dry_run: bool = False) -> dict:
    """rows: [{column: value}]. Returns counts and per-row errors. Commits unless dry_run."""
    if len(rows) > MAX_ROWS:
        raise MappingError(f"Too many rows ({len(rows)}); send at most {MAX_ROWS} per request.")
    defs = {d.code: d for d in _defs_for(ds)}
    errors, raws = [], []
    for i, r in enumerate(rows, start=1):
        r = {str(k).strip().lower(): ("" if v is None else str(v)) for k, v in (r or {}).items()}
        eid = _entity_id(ds, r.get(ds.id_column, ""))
        if not eid:
            errors.append({"row": i, "field": ds.id_column, "message": "missing or invalid id"})
            continue
        on = engine.to_dt(r.get(ds.date_column)) if ds.date_column else None
        if ds.date_column and r.get(ds.date_column) and on is None:
            errors.append({"row": i, "field": ds.date_column, "message": "date not understood (use YYYY-MM-DD)"})
            continue
        ward = None
        if ds.ward_column and r.get(ds.ward_column):
            try:
                ward = int(float(r[ds.ward_column]))
            except ValueError:
                errors.append({"row": i, "field": ds.ward_column, "message": "ward id must be a number"})
                continue
        site = (r.get(ds.site_column) or "").strip().upper()[:8] if ds.site_column else None
        ref = f"{ds.key}:{eid}|{on.date().isoformat() if on else ''}"
        row_raws, row_ok = [], True
        for c in ds.columns:
            v = r.get(c["column"], "")
            if v.strip() == "":
                continue
            if c["type"] == "text" and c.get("allowed") and v.strip() not in c["allowed"]:
                errors.append({"row": i, "field": c["column"], "message": f"'{v}' is not one of the allowed values"})
                row_ok = False
                continue
            if c["type"] == "num":
                try:
                    float(v)
                except ValueError:
                    errors.append({"row": i, "field": c["column"], "message": "not a number"})
                    row_ok = False
                    continue
            row_raws.append({"entity_type": ds.entity_type, "entity_id": eid, "observed_at": on, "ward_id": ward,
                         "site_code": site or None, "code": f"ext.{ds.key}.{c['code']}", "value": v.strip(),
                         "source_ref": ref})
        if row_ok:                                    # a row with any error is skipped whole
            raws += row_raws
    if dry_run:
        produced, skipped = engine._collect(f"ext.{ds.key}", defs, raws, engine.Ctx(db))
        res = {"would_write": len(produced), "skipped": skipped}
    else:
        registry.sync(db)
        res = engine.write_rows(db, f"ext.{ds.key}", raws, defs)
        audit(db, actor, "dataset_ingest", ds.key, {"rows": len(rows), "errors": len(errors),
                                                    **{k: v for k, v in res.items() if k != "skipped"}}, via=via)
        db.commit()
    return {"dataset": ds.key, "rows": len(rows), "dry_run": dry_run, "errors": errors[:200],
            "error_count": len(errors), **res}


# ------------------------------------------------------------------ API keys

def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def make_key(db: Session, partner: str, kind: str, scopes: list, username: str) -> tuple[BrainApiKey, str]:
    if kind not in ("ingest", "read"):
        raise MappingError("kind must be ingest or read.")
    partner = (partner or "").strip()[:120]
    if not partner:
        raise MappingError("Partner name is required.")
    scopes = [str(s).strip() for s in scopes or [] if str(s).strip()]
    if kind == "ingest":
        bad = [s for s in scopes if not db.get(BrainDataset, s)]
        if bad or not scopes:
            raise MappingError("An ingest key needs one or more existing dataset keys" +
                               (f" (unknown: {', '.join(bad)})." if bad else "."))
    elif not scopes:
        scopes = ["*"]
    plain = "obk_" + secrets.token_urlsafe(32)
    row = BrainApiKey(prefix=plain[:12], key_hash=_hash(plain), partner=partner, kind=kind, scopes=scopes,
                      created_by=username)
    db.add(row)
    db.flush()
    audit(db, username, "key_created", f"key:{row.id}", {"partner": partner, "kind": kind, "scopes": scopes})
    db.commit()
    return row, plain


def check_key(db: Session, plain: str | None, kind: str) -> BrainApiKey | None:
    if not plain:
        return None
    row = db.query(BrainApiKey).filter(BrainApiKey.key_hash == _hash(plain.strip())).first()
    if not row or row.revoked_at or row.kind != kind:
        return None
    row.last_used_at = datetime.utcnow()
    return row


def revoke_key(db: Session, key_id: int, username: str) -> BrainApiKey | None:
    row = db.get(BrainApiKey, key_id)
    if not row:
        return None
    if not row.revoked_at:
        row.revoked_at, row.revoked_by = datetime.utcnow(), username
        audit(db, username, "key_revoked", f"key:{row.id}", {"partner": row.partner})
        db.commit()
    return row


def key_public(row: BrainApiKey) -> dict:
    return {"id": row.id, "prefix": row.prefix, "partner": row.partner, "kind": row.kind, "scopes": row.scopes,
            "created_by": row.created_by, "created_at": row.created_at, "last_used_at": row.last_used_at,
            "revoked_at": row.revoked_at, "revoked_by": row.revoked_by}
