# Wave 2 scale-up and X15 MAGICS Project Hub link (`scale`)

Page `/oh/scale` (admin, coordinator, scientist, dso, mo; only admin and coordinator edit). Code: `app/ext_w2_scale.py`,
`app/wave2/scale.py`, `app/wave2/scale_tables.py`, placeholders `app/wave2/placeholders/scale.json`, tests
`tests/test_w2_scale.py`. Nothing is sent to any outside service.

## Rollout registry (`w2_scale_unit`, `w2_scale_check`)
Units: three districts (Ernakulam 07, Alappuzha 04, Thiruvananthapuram 01), three camp areas (Vypin/Edavanakkad
G07036, Arthunkal, a third to be named) and the Kochi urban programme. Stage order: planned, MoU/consent, geo loaded,
stickers printed, teams trained, households enrolled, modules live. Every stage change is logged with who and when.
Targets (households, wards, ASHAs, sentinel facilities, sampling sites) are edited by admin/coordinator.
Actuals are read-only from existing tables: `household` (current ward, status active = enrolled), `geo_ward`/`geo_lsgi`,
`water_sample`, `asha_ward`, `oh_facility`, `oh_site`. Scope of a unit: the LSGIs in `lsgd_codes` (via `onb_lsgi`, else the
LSGI number convention), else the project `site_code` on `geo_ward`, else the whole district; the urban unit uses the
wards of its Kochi clusters.
Readiness checklist per unit: MoU, ethics, ward list, ASHA list, sticker batch, teams, devices.
Coverage per district: % wards with enrolled households, % enrolled households with a water sample, modules active.
Small-cell rule: counts of 1-4 are hidden for roles without names (dso, scientist).

## Kochi flats and colonies (`w2_urban_cluster`)
A cluster maps to Corporation divisions (`geo_ward` rows of the corporation LSGI) and optionally to `household.premises_id`
values. Code convention: Corporation C07xxx is LSGI 900 + serial (Kochi C07001 is 901); `scale.lsgi_no_from_lsgd` gives
G07036 to 036, M07001 to 801, C07001 to 901. Names are placeholders. `POST /api/w2/scale/clusters/resolve` re-resolves
division numbers to ward ids after the geo load.

## NIO server move
Status register of 15 steps (`w2_nio_step`); runbook in `docs/W2_NIO_SERVER_MOVE.md`. Blocked steps raise a `watch` signal.

## Project Hub link (X15)
Outbox `w2_handoff`: SOP id, team, due date, source (signal, epidemic response or manual), ward. Drafts become `ready`
when a person approves; export is JSON in the shape of the Phase 1 checklist (`magics-project-hub/checklist@1`, items
with `id` `w2h-<n>`, `sop_id`, `team`, `due`, `source`). Titles are scrubbed of household codes and phone numbers; ward level only.
- `GET /api/w2/scale/hub/export` ready items (no side effects); `?mark=1` (admin/coordinator) marks them exported with a batch id.
- `POST /api/w2/scale/hub/status` Project Hub posts `{"items":[{"id":"w2h-3","status":"done","note":"..."}]}` with header
  `X-API-Key` of an ingest key whose scopes include `w2_scale` (create a Brain dataset `w2_scale` first). Statuses are
  mapped through `project_hub.status_map`; unknown ids or statuses are rejected with a reason; repeats are harmless.
- `POST /api/w2/scale/handoffs/from-response/{id}` drafts hand-offs from the MAGICS actions of an epidemic response
  (read-only on `epi_response`); `.../from-signal/{id}` from an Event Desk signal. Idempotent.
- SOP mapping (MAGICS SOP Library): S0 single action, S1 community core team, S2 partner meeting, S3 urban site enrolment,
  S4 procurement, S5 camp bag assembly, S6 systems readiness, S7 strategic meeting, S8 coastal medical camp; keyword rules in `project_hub.sop_map`, S0 by default.
- `enabled: false`, base URL `https://magprojects.cifindia.org`, token env var `OBS_PROJECT_HUB_TOKEN` are placeholders; the existing
  `epidemic_response.send_to_project_hub` is untouched.

## Jobs (`run_jobs`)
Seeds missing registry rows; raises `X12` `watch` signals for units behind their planned date and blocked NIO steps (dedup keys `w2scale:*`).

## Placeholders (to confirm)
districts and targets, camp areas (third unnamed), urban unit, Kochi corporation clusters, readiness items, NIO server move, project_hub (schema, URL, SOP keyword map).
