# One Health environment: E1, E3, E4 (prefix `env`)

Partner lead: Dr Anas, CSIR-NIO RC Kochi (placeholder until confirmed; see `app/onehealth/partners.json`).

## E1 household water results from NIO
Results go into the **existing** `water_sample` / `lab_result` tables (method `nio_lab`) through
`sync_odk.upsert_lab`; no parallel table. Channels, all written to `oh_env_intake` (when, channel api|push|drop|csv,
rows ok, rows rejected, errors JSON):
- push: `POST /api/oh/env/nio/results` (JSON list), header `X-API-Key` (Brain ingest key whose scopes include `oh_env`,
  so create a dataset `oh_env` first) or a signed-in admin / coordinator / scientist / lab user;
- CSV upload `POST /api/oh/env/nio/results/csv`; drop folder (`OBS_NIO_DROP_DIR`, config `results_drop_dir_env`);
  processed files move to `done/` (unreadable ones to `failed/`);
- poller `env.poll_nio_api(db)`: only when `nio.results_api.enabled` is true; token from the env var in `token_env`;
  `requests` with 30 s timeout.
Row formats: long (`sample_id,test_code,value,tested_on,method`) or wide (`sample_id,ecoli_cfu,coliform_cfu,vibrio,...`).
A row is accepted or rejected whole, with a reason: unknown test code (not in `partners.json` test_list nor a
`lab_result` field), invalid bottle code, non-numeric value, a coastal-only test sent for a bottle. A row with
`oh_site_code` is stored as a coastal observation (E3).
Signal (BIS IS 10500:2012: E. coli not detectable in any 100 mL): E. coli >= 1 CFU/100 mL raises `E1` `household_ecoli` (warning, "not fit to drink"; alert at >= 100, the WHO "high" sanitary-risk band), dedup `ecoli:<bottle>`. Total coliform detected with no E. coli raises `household_coliform` (watch), dedup `coliform:<bottle>`. Values: docs/OH_THRESHOLDS.md.

## E3 coastal and backwater observations
`oh_env_obs` (site, observed_at, parameter, value, source, qc), unique on (site, observed_at, parameter, source);
re-sending updates. Parameters: temp_c, salinity_psu, chlorophyll_mg_m3, do_mg_l, turbidity_ntu, ph, vibrio_total,
v_cholerae, v_parahaemolyticus, v_vulnificus, hab_cells (detections: 1 / 0 or "detected"). Out-of-range values are
rejected; values in the possible-but-odd band get `qc=suspect`. Intake: `POST /api/oh/env/obs`, `/obs/csv`,
`/obs/satellite/csv` (date, site, sst_c, chlorophyll_mg_m3). `env.fetch_satellite(db)` is a stub connector, disabled
unless `nio.satellite_api = {enabled, url, token_env}` is set in partners.json.

## E4 daily Vibrio and HAB index (table `oh_env_vibrio_index`, class `VibrioIndex`)
Points per coastal cell, latest value within 7 days (constants at top of `env.py`):
| Factor | Points |
|---|---|
| SST >= 30 / 28 / 26 / 24 C | 30 / 25 / 15 / 5 |
| Salinity 5-25 PSU (within 5 PSU of band) | 20 (10) |
| Chlorophyll >= 20 / 10 / 5 mg/m3 | 10 / 7 / 4 |
| Rain, 7-day sum >= 100 / 50 / 20 mm (weather table) | 10 / 6 / 3 |
| NIO detection in 14 days: V. cholerae / V. parahaemolyticus / V. vulnificus | +40 / +25 / +25, score floor 75 / 50 / 50 |
| Total Vibrio >= 100 CFU/mL | +15 |
E4 has no Indian standard: SST and salinity bands follow published Vibrio ecology and need calibration with CSIR-NIO data. Level: watch >= 25, warning >= 50, alert >= 75. HAB level: chlorophyll >= 5/10/20 or hab_cells >= 1e3/1e4/1e5
(watch/warning/alert), highest wins. Drivers list `{factor, value, points}`; a `confidence` entry (0-1, plus `missing`)
is the weight share of available inputs (SST .35, salinity .25, chlorophyll .15, rain .15, Vibrio monitoring in 30 d .10).
Missing data scores 0 and lowers confidence; nothing crashes. Signals `E4` (`vibrio_risk`, `hab_risk`) at warning+,
dedup `<kind>:<cell>:<day>`, with Malayalam title. Calibration of weights with NIO data is open.

## Routes, roles
See the docstring of `app/ext_oh_env.py`. Page `/oh/env`. View: ENV_VIEW roles (citizen and asha: none).
Push / upload: admin, coordinator, scientist, lab (or ingest key). Run index / poll: scientist+ / admin, coordinator.
Brain module `oh_env`: `oh_env.vibrio_score|vibrio_level|hab_level` and `oh_env.<parameter>` on `coastal_cell`.

## Needed from the manager
- tools/jobs.py hook: `from app.onehealth import env` ... `env.run_daily(db)` once a day (drop folder + index);
  `env.poll_nio_api(db)` every `poll_minutes`.
- Create a Brain dataset `oh_env` so ingest keys can be scoped to it (make_key requires an existing dataset).
