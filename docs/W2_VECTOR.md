# W2 Vector: E5 vector surveillance and H7 vector-borne disease

Page `/oh/vector` (pillar colour environment for E5, human for H7). Code: `app/ext_w2_vector.py`,
`app/wave2/vector.py`, `app/wave2/vector_tables.py`, `web/oh_vector.html|js`. Tables (new): `w2_vector_survey`,
`w2_vector_report`, `w2_vector_trap`, `w2_vector_risk`.

## Larval indices (WHO / NCVBDC)
HI = houses positive / houses inspected x 100. CI = positive containers / wet containers x 100.
BI = positive containers per 100 houses inspected. Computed per ward per month from all surveys in the month
(sums, not averages of ratios). A month with fewer than `min_houses` (20) inspected houses is shown but scored normal.
Larval level = highest of HI, CI, BI crossed. Proposed thresholds (placeholder): HI watch 5 / warning 10 / alert 20;
CI 3 / 10 / 20; BI 5 / 20 / 50 (BI > 20 warning).

## H7 case linkage
Reads `idsp_case` (read only): status verified, or lab_result positive (not "not_case/duplicate/unreachable"), for
dengue, chikungunya, malaria, scrub typhus, leptospirosis, JE (disease = `p_diagnosis` or `suspect`). Ward comes from
the case's household (`current_ward_id`, else `issued_ward_id`); cases without a house ward are left out.
Cluster rule (`case_rules`): same disease in one ward within 14 days; 1 case = watch, `cluster_min` (2; JE 1) =
warning, twice that = alert. Ward risk = worse of larval level and case level; if the last 14 days' rain (table
`weather`, one series for all wards, join hook for a per-ward IMD series) is at least `rain_14d_mm_bump` (100 mm) a watch
or warning ward goes up one step. Up to 3 drivers are stored (top larval, top case, rain / next).

## Signals (Event Desk)
E5 `E5-w<ward>-<YYYY-MM>` (environment) when larval level is warning or above; H7 `H7-<disease>-w<ward>` (human) when a
case cluster is warning or above. Same key updates the open signal.

## Endpoints and roles
RECORD roles: admin, coordinator, asha, jphn, surveyor, ward (an ingest API key with scope `w2_vector` may post surveys).
VIEW: OH_VIEW + ENV_VIEW + RECORD (no citizens). Run: admin, coordinator, scientist.
`POST /api/oh/vector/survey` (one or list; JSON `containers: [{type, wet, positive}]` or totals; `client_id` makes
retries idempotent), `/survey/csv` (template `templates/csv/w2_vector_larval.csv`: optional `<type>_wet` / `<type>_pos`
columns; if present they replace the totals), `/report` (breeding site, optional `photo_b64`, lat/lon; photo is
re-encoded JPEG without EXIF like house photos, stored under `uploads/vector/`), `/traps` (list; species, trap_type,
trap_nights), `GET summary | indices | cases | report | traps | playbooks`, `POST run`.
Ward case counts of 1-4 are hidden (`<5`) for roles without names (PII_ROLES); reporter names only to PII roles.

## Playbooks
`app/wave2/vector_playbooks.json`: source_reduction, fogging_request, fever_survey, each `approved_by: null` until the DSO
approves. Same action fields as `app/playbooks/*.json`; not yet wired into the epidemic engine. Nothing is sent outward.

## Jobs
`app.wave2.vector.run_jobs(db, today=None)`: recompute ward risk and raise signals; idempotent.

## Placeholders (`app/wave2/placeholders/vector.json`)
`larval_thresholds`, `case_rules`, `species` list (sandfly optional), `sentinel_sites` (none fixed), `playbook_approval`;
`poller` disabled. Container and trap types are plain config.
