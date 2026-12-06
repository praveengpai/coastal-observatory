"""The Brain API (docs/BRAIN_ARCHITECTURE.md). Registered automatically (ext_* module); its tables are created by
init_db because this module imports app.brain.tables.

  POST /api/brain/query                    measures x group-bys x filters x cohort (signed-in roles)
  GET  /api/brain/catalog                  codes, dimensions and value ranges the role can query (for filter UIs)
  GET  /api/brain/entity/{type}/{id}       person / household timeline across modules (PII roles only)
  POST /api/brain/refresh                  run the engine now (admin, coordinator)
  GET  /api/brain/status                   modules, last refresh, row counts
  GET/POST /api/brain/datasets             external datasets and their column -> code mapping
  POST /api/brain/datasets/{key}/upload    CSV / XLSX upload into a dataset (?dry_run=1 checks only)
  GET/POST /api/brain/keys, DELETE /api/brain/keys/{id}    partner API keys (shown once, stored hashed, revocable)
  POST /api/brain/ingest/{dataset}         partner push, header X-API-Key (ingest key scoped to the dataset)
  GET  /api/brain/partner/catalog, POST /api/brain/partner/query     partner read API (aggregates only), X-API-Key
  GET  /api/brain/models, POST /api/brain/models/{key}/run           predictive models (experimental)
  GET  /api/brain/audit                    brain audit trail (admin)
"""
from datetime import date

from fastapi import APIRouter, Body, Depends, File, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .brain import connectors, engine, models_registry, query, registry
from .brain.tables import BrainApiKey, BrainAudit, BrainDataset, BrainModel, BrainModule, audit  # noqa: F401 (tables)
from .db import get_db
from .security import Principal, current_user, require

router = APIRouter(prefix="/api/brain", tags=["brain"])

REFRESH_ROLES = ("admin", "coordinator")
STATUS_ROLES = ("admin", "coordinator", "scientist", "dso", "mo")
DATASET_EDITORS = connectors.DATASET_EDITORS
KEY_ROLES = ("admin", "coordinator")
MODEL_RUN = ("admin", "dso", "scientist")


def _qerr(exc: query.QueryError):
    raise HTTPException(exc.status, str(exc))


# ------------------------------------------------------------------ query, catalog, timeline

class QuerySpec(BaseModel):
    measures: list[dict] = Field(default_factory=list)
    group_by: list = Field(default_factory=list)
    filters: list[dict] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None
    cohort: dict | None = None


@router.post("/query")
def brain_query(spec: QuerySpec, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return query.run(db, query.Viewer.of(db, p), spec.model_dump())
    except query.QueryError as exc:
        _qerr(exc)


@router.get("/catalog")
def brain_catalog(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    return query.catalog(db, query.Viewer.of(db, p))


@router.get("/entity/{etype}/{eid}")
def entity_timeline(etype: str, eid: str, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    if not p.pii:
        raise HTTPException(403, "Person and household timelines are for roles that see names.")
    from .households import resolve_code
    from .models import Household, Person
    from .onboarding_scope import require_ward
    eid = eid.strip()
    if etype == "household":
        eid = resolve_code(eid)[0]
        hh = db.get(Household, eid)
    elif etype == "person":
        eid = eid.upper()
        person = db.get(Person, eid)
        hh = db.get(Household, person.hh_id) if person and person.hh_id else None
    else:
        raise HTTPException(400, "Timelines are for person or household.")
    if hh is not None:
        require_ward(db, p, hh)
        if hh.site_code and not p.can_see_site(hh.site_code):
            raise HTTPException(403, "This household is outside your sites.")
    try:
        out = query.timeline(db, query.Viewer.of(db, p), etype, eid)
    except query.QueryError as exc:
        _qerr(exc)
    audit(db, p.username, "timeline_view", f"{etype}:{eid}", {"count": out["count"]})
    db.commit()
    return out


# ------------------------------------------------------------------ engine

class RefreshBody(BaseModel):
    since: date | None = None
    modules: list[str] | None = None
    run_models: bool = False


@router.post("/refresh")
def brain_refresh(body: RefreshBody = Body(default_factory=RefreshBody), p: Principal = Depends(require(*REFRESH_ROLES)),
                  db: Session = Depends(get_db)):
    out = engine.refresh(db, since=body.since, modules=body.modules, actor=p.username, via="user")
    if body.run_models:
        out["models"] = models_registry.run_all(db, actor=p.username, via="user")
    return out


@router.get("/status")
def brain_status(p: Principal = Depends(require(*STATUS_ROLES)), db: Session = Depends(get_db)):
    registry.sync(db)
    return {"modules": [{"name": m.name, "label_en": m.label_en, "label_ml": m.label_ml, "kind": m.kind,
                         "entities": m.entities, "codes": len(m.codes or []), "rows": m.rows,
                         "last_refresh": m.last_refresh, "last_result": m.last_result}
                        for m in db.query(BrainModule).order_by(BrainModule.name)]}


# ------------------------------------------------------------------ connectors: datasets

class ColumnMap(BaseModel):
    column: str
    code: str | None = None
    type: str = "num"
    unit: str | None = None
    label_en: str | None = None
    label_ml: str | None = None
    allowed: list[str] = Field(default_factory=list)


class DatasetBody(BaseModel):
    key: str
    label_en: str
    label_ml: str | None = None
    entity_type: str
    id_column: str
    date_column: str | None = None
    ward_column: str | None = None
    site_column: str | None = None
    columns: list[ColumnMap]
    roles: list[str] = Field(default_factory=list)
    suppress: bool = True


def _ds_public(ds: BrainDataset) -> dict:
    return {"key": ds.key, "label_en": ds.label_en, "label_ml": ds.label_ml, "entity_type": ds.entity_type,
            "id_column": ds.id_column, "date_column": ds.date_column, "ward_column": ds.ward_column,
            "site_column": ds.site_column, "columns": ds.columns, "roles": ds.roles.split() if ds.roles else [],
            "suppress": ds.suppress, "active": ds.active, "created_by": ds.created_by, "updated_at": ds.updated_at,
            "codes": [f"ext.{ds.key}.{c['code']}" for c in ds.columns or []],
            "upload_columns": [ds.id_column] + [c for c in (ds.date_column, ds.ward_column, ds.site_column) if c]
            + [c["column"] for c in ds.columns or []]}


@router.get("/datasets")
def list_datasets(p: Principal = Depends(require(*DATASET_EDITORS)), db: Session = Depends(get_db)):
    return {"datasets": [_ds_public(d) for d in db.query(BrainDataset).order_by(BrainDataset.key)],
            "entity_types": list(connectors.DATASET_ENTITIES), "value_types": list(registry.VALUE_TYPES)}


@router.post("/datasets")
def save_dataset(body: DatasetBody, p: Principal = Depends(require(*DATASET_EDITORS)), db: Session = Depends(get_db)):
    try:
        ds = connectors.save_dataset(db, body.model_dump(), p.username)
    except connectors.MappingError as exc:
        raise HTTPException(422, str(exc))
    return _ds_public(ds)


@router.delete("/datasets/{key}")
def retire_dataset(key: str, p: Principal = Depends(require("admin")), db: Session = Depends(get_db)):
    ds = db.get(BrainDataset, key)
    if not ds:
        raise HTTPException(404, "Unknown dataset.")
    ds.active = False
    audit(db, p.username, "dataset_retired", key)
    db.commit()
    return {"key": key, "active": False}


@router.post("/datasets/{key}/upload")
async def upload_dataset(key: str, dry_run: int = 0, file: UploadFile = File(...),
                         p: Principal = Depends(require(*DATASET_EDITORS)), db: Session = Depends(get_db)):
    ds = db.get(BrainDataset, key)
    if not ds or not ds.active:
        raise HTTPException(404, "Unknown dataset. Save its column mapping first (POST /api/brain/datasets).")
    from .station_check import FileProblem, read_table
    raw = await file.read(5_000_001)
    try:
        header, rows = read_table(raw)
    except FileProblem as exc:
        raise HTTPException(422, str(exc))
    if ds.id_column not in header:
        raise HTTPException(422, f"The file has no '{ds.id_column}' column (the dataset's id column).")
    mapped = {ds.id_column, ds.date_column, ds.ward_column, ds.site_column} | {c["column"] for c in ds.columns}
    ignored = [h for h in header if h and h not in mapped]
    try:
        res = connectors.ingest_rows(db, ds, [r for _n, r in rows], p.username, "user", bool(dry_run))
    except connectors.MappingError as exc:
        raise HTTPException(422, str(exc))
    res["ignored_columns"] = ignored          # unmapped columns (e.g. names) are never read into the brain
    return res


# ------------------------------------------------------------------ connectors: API keys

class KeyBody(BaseModel):
    partner: str
    kind: str = "read"
    scopes: list[str] = Field(default_factory=list)


@router.get("/keys")
def list_keys(p: Principal = Depends(require(*KEY_ROLES)), db: Session = Depends(get_db)):
    return {"keys": [connectors.key_public(k) for k in db.query(BrainApiKey).order_by(BrainApiKey.id.desc())]}


@router.post("/keys")
def create_key(body: KeyBody, p: Principal = Depends(require(*KEY_ROLES)), db: Session = Depends(get_db)):
    try:
        row, plain = connectors.make_key(db, body.partner, body.kind, body.scopes, p.username)
    except connectors.MappingError as exc:
        raise HTTPException(422, str(exc))
    return {**connectors.key_public(row), "key": plain,
            "note": "Copy this key now: it is shown once and stored only as a hash."}


@router.delete("/keys/{key_id}")
def revoke_key(key_id: int, p: Principal = Depends(require(*KEY_ROLES)), db: Session = Depends(get_db)):
    row = connectors.revoke_key(db, key_id, p.username)
    if not row:
        raise HTTPException(404, "Unknown key.")
    return connectors.key_public(row)


def _key(request: Request, db: Session, kind: str, x_api_key: str | None) -> BrainApiKey:
    row = connectors.check_key(db, x_api_key, kind)
    if not row:
        db.rollback()
        raise HTTPException(401, "Missing, wrong or revoked API key.")
    request.state.username = f"key:{row.id}"
    return row


@router.post("/ingest/{dataset}")
def ingest(dataset: str, request: Request, rows: list[dict] = Body(...), x_api_key: str | None = Header(None),
           db: Session = Depends(get_db)):
    key = _key(request, db, "ingest", x_api_key)
    if dataset not in (key.scopes or []):
        db.commit()
        raise HTTPException(403, "This key cannot write to this dataset.")
    ds = db.get(BrainDataset, dataset)
    if not ds or not ds.active:
        raise HTTPException(404, "Unknown dataset.")
    try:
        return connectors.ingest_rows(db, ds, rows, f"key:{key.id}", "key")
    except connectors.MappingError as exc:
        raise HTTPException(422, str(exc))


@router.get("/partner/catalog")
def partner_catalog(request: Request, x_api_key: str | None = Header(None), db: Session = Depends(get_db)):
    key = _key(request, db, "read", x_api_key)
    out = query.catalog(db, query.Viewer.partner_key(key))
    out["dimensions"]["ward"] = [{"id": w["id"], "label": w["label"], "lsgi": w["lsgi"]} for w in out["dimensions"]["ward"]]
    audit(db, f"key:{key.id}", "partner_catalog", key.partner, via="key")
    db.commit()
    return out


@router.post("/partner/query")
def partner_query(spec: QuerySpec, request: Request, x_api_key: str | None = Header(None),
                  db: Session = Depends(get_db)):
    key = _key(request, db, "read", x_api_key)
    try:
        out = query.run(db, query.Viewer.partner_key(key), spec.model_dump())
    except query.QueryError as exc:
        db.commit()
        _qerr(exc)
    audit(db, f"key:{key.id}", "partner_query", key.partner,
          {"measures": [m.get("code") for m in spec.measures], "group_by": spec.group_by, "rows": len(out["rows"])},
          via="key")
    db.commit()
    return out


# ------------------------------------------------------------------ models

@router.get("/models")
def list_models(p: Principal = Depends(require(*registry.MODEL_VIEW)), db: Session = Depends(get_db)):
    stored = {(m.key, m.version): m for m in db.query(BrainModel)}
    out = []
    for m in models_registry.MODELS.values():
        s = stored.get((m.key, m.version))
        out.append({"key": m.key, "version": m.version, "label_en": m.label_en, "description": m.description,
                    "inputs": m.inputs, "outputs": [d.code for d in m.outputs], "training_window": m.training_window,
                    "status": "experimental", "last_run": s.last_run if s else None,
                    "metrics": s.metrics if s else {}, "params": s.params if s else {},
                    "rows_written": s.rows_written if s else 0})
    return {"models": out, "label": "Experimental: for DSO, scientists and medical officers; not for public use."}


@router.post("/models/{key}/run")
def run_model(key: str, as_of: date | None = None, p: Principal = Depends(require(*MODEL_RUN)),
              db: Session = Depends(get_db)):
    if key not in models_registry.MODELS:
        raise HTTPException(404, "Unknown model.")
    return models_registry.run_model(db, key, as_of, actor=p.username, via="user")


# ------------------------------------------------------------------ audit

@router.get("/audit")
def brain_audit(limit: int = 200, p: Principal = Depends(require("admin")), db: Session = Depends(get_db)):
    rows = db.query(BrainAudit).order_by(BrainAudit.id.desc()).limit(min(limit, 1000))
    return {"rows": [{"at": r.at, "actor": r.actor, "via": r.via, "action": r.action, "target": r.target,
                      "detail": r.detail} for r in rows]}
