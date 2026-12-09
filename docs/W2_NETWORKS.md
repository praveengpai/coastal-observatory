# Wave 2: sampling networks (E7/E8/E9 at scale) and A8 market and slaughter interface

Code: `app/ext_w2_networks.py` (routes), `app/wave2/networks.py` (registry, compliance, seafood), `networks_market.py` (A8),
`networks_tables.py` (tables, all `w2_`), `app/wave2/placeholders/networks.json`. Pages: `/oh/networks`, `/oh/market`.
Wave 1 files (`ext_oh_pilots.py`, `onehealth/pilots*.py`) are untouched; their sample tables are only read.

## What it does
- **Registry** `w2_net_site`: one row per site per stream (canal E7, bathing E8, landing E9, market E9) with district/area (KOCHI, ERN, ALP, KLM: placeholders), frequency (weekly, fortnightly, monthly), team, start date. Wave 1 pilot sites are linked automatically (monthly by default) the first time a Wave 2 endpoint or the job runs.
- **Adding a site** (admin, coordinator, scientist): `POST /api/w2/networks/sites` or CSV. A new `oh_site` row (or `oh_facility` for a market) is inserted with a fresh code (CAN-/BTH-/LND-/MKT-101 upwards). An existing code is only linked; its row is never updated.
- **Compliance**: periods are Monday-weeks, 14-day blocks from the site's first Monday, or calendar months. A closed period counts as expected if it began on or after the start date, and as done if a valid sample falls in it. Valid = Wave 1 `oh_pilots_sample` at the site (QC-rejected and unaccepted citizen samples excluded), a W2 seafood result, and for markets a linked sample or an inspection. Overdue = today > last sample + interval + grace (grace 2/3/5 days). Coverage per area compares sites with the target and shows compliance.
- **E9 full**: `w2_net_seafood_result` holds histamine, formalin, mercury, cadmium, lead (Wave 1 tables cannot). Value over the proposed limit, or formalin positive, raises an E9 signal (warning; alert at 2x the limit), dedup `sf:<lot>:<test>`. Clam beds (`w2_net_clam_bed`) are a result location.
- **A8**: facilities are `oh_facility` rows (kind market, or slaughter for slaughter points) + `w2_market_facility` (subtype poultry_shop, meat_stall, slaughter_point, fish_market, licence). Inspection checklist (hygiene, water source, waste disposal, live bird handling, cold chain, licence seen) gives a 0-100 weighted score; levels normal >= 80, watch >= 60, warning >= 40, else alert. Warning or alert raises one A8 signal per facility (`insp:<code>`). Die-off or sick bird reports raise an A8 signal and, for poultry, an A5 signal (`poultry_dieoff_market`, dedup `mkt:<id>`, detail.origin A8) for fusion to join. Reports: watch for any, warning from 5 dead, alert from 50 dead.

## Endpoints
Networks (view: admin coordinator scientist lab dso mo vet doctor jphn ward medcol surveyor): `GET config|summary|sites|compliance|overdue|seafood/results|seafood/exceedances|clam-beds` under `/api/w2/networks/`. Write: `POST sites`, `sites/csv`, `PATCH sites/{id}`, `clam-beds` (admin coordinator scientist); `POST seafood/results` (JSON rows, or `X-API-Key` Brain ingest key with scope `w2_networks`; users admin coordinator scientist lab), `seafood/results/csv`; `POST run` (admin, coordinator).
A8 (view: OH view roles + surveyor): `GET /api/w2/market/config|summary|facilities|scores|inspections|links|reports`; `POST facilities|inspections|links|reports` for vet, jphn, scientist, surveyor, coordinator, admin.
Privacy: inspector and reporter usernames only for roles with names (PII_ROLES); ward animal counts 1-4 hidden (`suppress`). No shop owner names are stored.

## Jobs
`app.wave2.networks.run_jobs(db, today)`: seeds placeholder sites and clam beds, runs the poller (disabled by default), raises `sampling_overdue` watch signals for sites late by at least (k-1) intervals (k = 2), re-evaluates seafood exceedances, counts never-inspected and stale (90 days) facilities. Idempotent.

## Placeholders (all in networks.json, to confirm)
areas (three districts and Kochi), teams, sites (13 sampling sites + 3 fish markets), seafood_tests (limits are proposals, check FSSAI schedule), clam_beds, thresholds (score cut-offs, die-off numbers, overdue signal rule), checklist (items and weights), poller (disabled; token env `W2_NETWORKS_LAB_TOKEN`).

## Known limits
- The `surveyor` role is restricted by `SURVEYOR_PATHS` in `app/security.py`, so surveyors get 403 on these routes until that list is extended.
- Wave 1 `save_sample` only accepts canal, bathing and landing-centre sites, so a market sample is recorded without a site and linked to the facility.
- A corrected result that falls under the limit does not close its signal; the Event Desk does.
