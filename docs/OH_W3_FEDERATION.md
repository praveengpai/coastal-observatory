# X14 Federation, replication and evaluation (Wave 3)

Page `/oh/federation` (roadmap link set with `set_href("X14", ...)`). Code: `app/ext_oh_w3_federation.py` (routes),
`app/onehealth/w3_federation.py` (logic), `w3_federation_tables.py`, `w3_federation_partners.json`, `web/oh_w3_federation.html/.js`.
Add `?demo=1` (or the "Show sample data" link) for invented sample data; every GET accepts `demo=1` and nothing is read or written.

## Tabs
1. **IHIP export.** Weekly Form S, P, L style aggregates per site, produced by `idsp.weekly()` (verified cases only; read only), with the LGD code
   of each LSGI whose wards belong to the site (`?` when `geo_lsgi.lgd_code` is empty). CSV or JSON download. IHIP has no open API, so the push
   connector is a disabled stub. Specimen and case ids are dropped from the Form L rows.
2. **NOHM.** Dataset catalogue (title, pillar, spatial and temporal resolution, licence, steward, update frequency, standard: IHIP definitions, WOAH
   names, Darwin Core, FHIR-style, GeoJSON; share level aggregate ward-week or de-identified) and the aggregate export of `oh_signal` counts by
   pillar, ward (LGD of LSGI plus ward number) and ISO week, schema `oh-nohm-aggregate/1.0` (shown on the page). Counts of 1 to 4 are always null.
3. **State One Health.** Outbound feed of X4 fused signals that the Event Desk has verified (status verified, monitoring or escalated). Title,
   severity, pillars, rule, place code and coordinates rounded to 2 decimals. No reporter text.
4. **Sharing ledger.** One row per download or push attempt: who, role, when, dataset, period, format, rows, destination, delivery, agreement
   reference. The agreement is the explicit `agreement_id` or else the latest signed X7 register entry mentioning the destination; read only.
5. **LSGI replication.** Live LSGIs are read from `geo_lsgi`; candidates (Ernakulam, Alappuzha, Thiruvananthapuram) are placeholders with blank LGD codes.
   Stages: MoU, ward list, ASHA logins, QR stickers, first survey, first water sample, joint review. Ward list, ASHA, survey and water are detected
   from existing tables; MoU, QR and review are ticked by admin or coordinator (`oh_w3_fed_stage`). Onboarded = the four detected stages done.
6. **External evaluation.** OH-EpiCap: 3 dimensions (Organisation, Operational activities, Impact), 4 targets each, one indicator per target scored
   1 to 4 (a working adaptation: check wording against the published tool). Rounds baseline, follow-up, external; SVG radar plus table. No Wave 1
   OH-EpiCap store exists in this tree, so it is kept here (`oh_w3_fed_epicap`); if X12 adds one, read it instead.
7. **Done when** panel: LSGIs onboarded n of 10, last IHIP export, last NOHM export, external evaluation published. "Last export" counts downloads
   only, not disabled push attempts.

## Endpoints (prefix `/api/oh/federation/`)
`overview`, `ihip/preview`, `ihip/download`, `nohm/catalogue`, `nohm/schema`, `nohm/preview`, `nohm/download`, `state/preview`, `state/download`,
`push/{ihip|nohm|state}` (POST, stub), `ledger`, `replication`, `replication/stage` (POST), `evaluation` (GET, POST), `evaluation/{id}/publish` (POST).

## Roles
View: OH_VIEW. Downloads and push stub: admin, coordinator, dso. Stage ticks and publishing: admin, coordinator. Entering assessments: admin,
coordinator, scientist. No new roles.

## Tables (new)
`oh_w3_fed_export`, `oh_w3_fed_stage`, `oh_w3_fed_epicap`.

## Placeholders and connectors
Destinations, candidate LSGIs and the external evaluator are in `w3_federation_partners.json` with `placeholder: true` ("To be confirmed" badge).
Connectors have `enabled: false`, blank URL and a token read only from `OBS_FED_IHIP_TOKEN`, `OBS_FED_NOHM_TOKEN`, `OBS_FED_STATE_TOKEN`.
Set `OBS_OH_W3_FED_PARTNERS` to use another JSON file. No LGD code is invented.
