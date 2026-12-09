# Wave 2 One Health build brief (agents)

Repo: branch `wave2-one-health` (off `household-qr`, which already holds Wave 1). Several agents build in parallel in
this one working tree. Baseline: `python -m pytest -q -p no:warnings tests` = 591 passed, 8 failed only because
`playwright` is not installed here (camp_pack, field_pack, passcode PDF tests). Those 8 are not yours.

Master plan Wave 2 (2028 scope): vectors and climate, human-health depth, food chain, scale to all three districts and
Kochi. Wave 2 is built now as code; nothing goes to the live server (kcoh.in) and nothing is merged.

## Read first (5-10 min, then build)
- `docs/WAVE1_ONE_HEALTH.md` (pattern you copy), `app/onehealth/common.py` (role groups, `raise_signal`, `suppress`),
  `app/onehealth/core_tables.py` (oh_site, oh_facility, oh_signal), `app/onehealth/catalogue.py` (`set_href`),
  one Wave 1 module end to end that is closest to yours (e.g. `app/ext_oh_env.py` + `app/onehealth/env.py` +
  `app/onehealth/env_tables.py` + `web/oh_env.html` + `web/oh_env.js` + `tests/test_oh_env.py` + `docs/OH_ENV.md`).
- `app/security.py` (roles), `app/db.py`, `app/models.py` (existing tables: read only).

## Rules for every agent
- **Your own files only**, all new:
  - routes: `app/ext_w2_<name>.py` (auto-registered because it starts with `ext_` and defines `router`)
  - tables: `app/wave2/<name>_tables.py` (declared on `app.db.Base`; import them from your ext_ file so `init_db()`
    creates them). Table names start with `w2_`. **New tables only. Never alter an existing table or existing file's
    behaviour.** Need a column on an existing table? Make a side table keyed by that table's id.
  - logic: `app/wave2/<name>.py` with a `run_jobs(db, today=None) -> dict` function (the integrator wires it into
    `python -m tools.jobs wave2`; keep it idempotent and safe to run hourly).
  - placeholders: `app/wave2/placeholders/<name>.json`, read via `app.wave2.config.load("<name>")`. Every partner,
    data source, threshold or site still unknown goes here as a section with `"placeholder": true`. Do not block on
    unknowns: make it configurable and list it.
  - pages: `web/oh_<name>.html` + `web/oh_<name>.js` (clean URL route `/oh/<name>` in your router). Use the Wave 1
    page kit exactly: `/static/oh/tokens.css`, `/static/auth.js`, `/static/oh/oh.js` (`OH.boot`, cards, map, trend,
    table with CSV, URL filters). Extra CSS only in `web/oh/w2_<name>.css` if truly needed. CSP is `script-src 'self'`,
    `connect-src 'self'`: no inline scripts, no CDNs. English + Malayalam labels (`oh-ml` spans; Malayalam is
    machine-assisted, English is the reference). Risk scale normal/watch/warning/alert. Show the "To be confirmed"
    badge when your placeholders are unconfirmed.
  - tests: `tests/test_w2_<name>.py` (copy the Wave 1 test pattern: own sqlite file via `OBS_DATABASE_URL`
    setdefault, TestClient, users merged per role). Cover: tables create, ingest/record, rule/index/score maths,
    signals raised, role checks (403 for wrong roles), small-cell suppression for roles without names, CSV templates.
  - doc: `docs/W2_<NAME>.md` (what it does, endpoints, roles, rules and thresholds, placeholders, how it joins other
    modules). CSV templates in `templates/csv/w2_<name>_*.csv` if you take uploads.
- **Do not edit** any existing file: not `app/main.py`, `app/models.py`, `app/security.py`, `app/onehealth/*`,
  `web/app.js`, `web/index.html`, `web/oh/tokens.css`, `web/oh/oh.js`, `tools/jobs.py`, `partners.json`,
  `catalogue.py` (call `catalogue.set_href("<code>", "/oh/<name>")` at import time instead), nor another agent's
  files. A separate unmerged PR (analysis engine) touches `web/app.js` and `web/oh/tokens.css`, so those stay as is.
- Roles: use existing roles only (admin, coordinator, scientist, doctor, asha, ward, medcol, jphn, mo, dso, lab,
  surveyor, vet, citizen...). Reuse role groups from `app.onehealth.common`. Names/phones only to `PII_ROLES`;
  for others, ward counts of 1-4 are hidden (`suppress`). No new roles.
- Signals: anything that should reach the Event Desk goes through `app.onehealth.common.raise_signal(...)` with
  `source_module="<code>"` (e.g. "E5") and a stable dedup_key. Severity on the normal/watch/warning/alert scale.
- External data (IMD, partner APIs, clinics): build the intake (JSON push with Brain ingest API key scope
  `w2_<name>` like `app/ext_oh_env.py:pusher`, CSV upload, and a disabled-by-default poller configured in your
  placeholder JSON). No network calls in tests. No secrets in code: token env var names only.
- Never send messages to the public or outside services. Anything outward (WhatsApp, SMS, Project Hub, IHIP) is a
  draft/export/outbox row with `enabled: false` in placeholders, sent only by a person later.
- No new pip dependencies (numpy/pandas only if already in requirements.txt; check).
- Code style: match the repo (type hints, short docstrings, SQLAlchemy 2 `Mapped`), keep files readable (< ~700 lines).
- At the end run your own tests, then the whole suite `python -m pytest -q -p no:warnings tests`. Everything except
  the 8 playwright failures must pass. If a failure comes from another agent's unfinished file, report it, don't edit it.
- **Do not git commit or push.**

## Final report (keep under 300 words)
Files created; endpoints; page URL(s) and the nav label (EN + ML) + roles; catalogue codes you `set_href`; jobs in
`run_jobs`; placeholders you added (one line each, these go into the PR); test results (yours + full suite); open
questions for Dr Pai.
