# Wave 3 build brief (completion and federation)

Master plan section 5, Wave 3 (2029 to 2030): wildlife and biodiversity interface (A9); pollution and land use
(E10); post-event mental health (H11); lab and genomics link; federation with IHIP, the NOHM federated data system
and the state One Health platform (X14); onboarding of further coastal LSGIs; external evaluation.
"Done when": at least 10 coastal LSGIs onboarded, data flow to IHIP and NOHM, external OH-EpiCap evaluation published.

Plus a platform-wide rule from Dr Pai: **wherever a module or tab is not built yet, show a real preview instead of
"coming soon"**: purpose, planned tools, sample screens and sample data, clearly labelled as a preview with
invented sample data. Every module tab across human, animal and environment must open.

Repo: branch `wave3-one-health` off `household-qr`. Read `docs/WAVE1_ONE_HEALTH.md`, `app/onehealth/common.py`,
`app/onehealth/catalogue.py`, `app/ext_oh_core.py`, one Wave 1 module end to end (e.g. `app/ext_oh_env.py`,
`app/onehealth/env.py`, `app/onehealth/env_tables.py`, `web/oh_env.html`, `web/oh_env.js`, `tests/test_oh_env.py`)
and `web/oh/oh.js` + `web/oh/tokens.css` before writing code. Copy their patterns.

## Rules for every agent
- **Your own files only.** Several agents build in parallel in this one tree, and a separate Wave 2 build runs on
  another branch. Name files `app/ext_oh_w3_<name>.py`, `app/onehealth/w3_<name>.py`, `app/onehealth/w3_<name>_tables.py`,
  `web/oh_w3_<name>.html/.js`, `tests/test_oh_w3_<name>.py`, `docs/OH_W3_<NAME>.md`. Do not edit any existing file
  (catalogue.py, partners.json, main.py, models.py, security.py, oh.js, tokens.css, app.js...) unless your section says so.
- **DB: new tables only**, prefixed `oh_w3_`, declared on `Base` from `app/db.py` (created by `init_db()`). Never alter
  an existing table; link to existing rows by id/code in your own table.
- Each module page registers itself with `catalogue.set_href("<code>", "/oh/<path>")` at import (like ext_oh_zoo.py).
- **No new roles.** Reuse role groups in `app/onehealth/common.py` (OH_VIEW, OH_JOINT, ENV_RECORD, ANIMAL_VIEW...).
  Names and phones only for roles that see PII today; ward counts 1-4 suppressed with `suppress()`.
- Signals go to the Event Desk via `common.raise_signal()` (pillar human|animal|environment), deduplicated.
- **Empty states, never broken pages.** With no data each tab shows what it is for, what will appear, and how data
  gets in. Each page also has a **"Show sample data"** toggle (`?demo=1`) that fills every tab with invented sample
  data generated in code (no DB writes), with a persistent banner "Sample data for illustration, not real
  observations". API endpoints accept `demo=1` and return the same shape.
- **Partners and data feeds that are unknown are placeholders**: keep them in your own JSON file
  `app/onehealth/w3_<name>_partners.json` with `"placeholder": true`; pages show a "To be confirmed" badge
  (`OH.badge("tbc")`). Connectors to outside systems are disabled-by-default stubs (enabled flag false, URL blank,
  token only by environment variable). No secrets in the repo (it is public).
- UI: `web/oh/oh.js` kit (OH.boot, headline, cards, table with CSV, map, trend) and `tokens.css`. Design brief:
  navy #0B2545; pillars Human #2F6FDE, Animal #9B4D96, Environment #0E8A7E, Tools #475569; risk Normal/Watch/
  Warning/Alert. CSP `script-src 'self'`: no inline scripts or handlers, no CDNs. English reference labels with
  Malayalam alongside (machine-assisted). International standard: plain sentences, accessible (labels, aria, contrast).
- Standards: WOAH disease names, Darwin Core for biodiversity records, LGD codes for LSGIs/wards, IHIP case
  definitions/formats, FHIR-style resources for clinical exports, CSV/GeoJSON open formats.
- Tests: your own `tests/test_oh_w3_<name>.py` (pytest, see tests/test_oh_env.py for the client/login fixtures).
  Run only your tests while building (`python -m pytest -q tests/test_oh_w3_<name>.py`), then once
  `python -m pytest -q tests/test_oh_*.py tests/test_platform.py`. Baseline: 8 failures pre-exist from missing PDF
  libraries in this container (test_field_pack, test_passcode etc.); ignore those, report anything else.
- Do not git commit or push. Final report (short): files, endpoints, page URL(s), new tables, placeholders to list
  in the PR, test result, open questions.
