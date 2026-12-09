# One Health animal health: A1 census, A2 events, A3 vet sentinel

Code: `app/onehealth/animal.py` (logic), `animal_tables.py`, `app/ext_oh_animal.py` (routes, listed in its docstring),
`app/brain/modules/oh_animal.py`, pages `/oh/animal` and `/oh/vet`.

**Tables.** A1 and A2 write the shared `animal_holding` (unique hh_id + species; ward and site come from the household
row) and `animal_event` (idempotent on `ref`). A3 adds `oh_animal_vet_week` (facility, Monday week_start, nil, submitter),
`oh_animal_vet_count` (species x syndrome) and `oh_animal_vet_dx` (confirmed diagnoses).

**Roles.** Record census and events: ANIMAL_RECORD. View: ANIMAL_VIEW. Verify or discard events, submit vet weeks:
vet, admin, coordinator. Ingest: admin, coordinator. Roles without names see census ward x species cells of fewer than
5 households as `<5`; household code lists are for PII roles and vet (codes only, never names).

**Signals (pillar animal).** A2 `unusual_mortality`: 5 or more dead of one species in a ward in 7 days, or 3 or more
dead in one event (warning); a verified `rabid_suspect` event (alert). A3 `vet_syndrome_rise`: weekly count above
max(3, mean + 2 SD of the previous 8 submitted weeks; the same baseline + 2 SD idea IDSP uses for trend alerts; the minimum of 3 is a proposal): watch, or warning at twice the threshold; `vet_confirmed_dx`:
confirmed notifiable disease (warning; avian influenza, anthrax, rabies: alert; "other" raises nothing).

**Field reports.** `ingest_reports(db)` turns `obs_report_onehealth` rows (event codes `animal_died`, `animal_sick`,
`fish_kill`, `rats`) into events, ref `report:<instance_id>`. Run it with `POST /api/oh/animal/events/ingest` or
`python -m app.ext_oh_animal` (job hook `run_ingest_job()`).

**Weeks and completeness.** Weeks start Monday (IDSP `week_start`). A week is on time if received by the following
Monday. Completeness = weeks received of the last 8 finished weeks.

**Placeholders / open questions for Dr Pai.** Partner vet hospital name and code (`partners.json` vet_partner,
placeholder: pages show "To be confirmed"); the near-water distance for poultry (50 m); the on-time rule; the ODK census
form is specified in `forms/oh_animal_census_spec.md` (not yet in build_forms).
