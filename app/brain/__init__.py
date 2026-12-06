"""The Brain: module registry, unified observation store, query engine, connectors and models.

    registry.py         modules declare entities, observation codes and an extractor (app/brain/modules/*.py)
    engine.py           refresh(db, since=None): pulls every module's extractor into brain_observation (idempotent)
    query.py            measures x group-bys x filters x cohorts, small-cell suppression, role visibility
    connectors.py       external datasets (CSV/XLSX mapping, partner API ingest), API keys
    models_registry.py  predictive models (two transparent baselines) writing back as observations
Router: app/ext_brain.py. Design notes: docs/BRAIN_ARCHITECTURE.md.
"""
