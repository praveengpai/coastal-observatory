# W2 H10: Clinic and lab sentinel network

Weekly syndromic reports (IDSP Form P style) and lab-confirmed case reports (Form L style) from PHC, FHC, CHC, taluk
hospital, private clinic, private lab and public lab. Page: `/oh/sentinel`. Files: `app/ext_w2_sentinel.py` (routes),
`app/wave2/sentinel.py` (logic, `run_jobs`, `weekly_counts`), `app/wave2/sentinel_tables.py`,
`app/wave2/placeholders/sentinel.json`, `web/oh_sentinel.html|js`, `templates/csv/w2_sentinel_*.csv`.

## Data
- `w2_sentinel_facility`: code, kind, ward/LSGI/district, report_day (0 Mon .. 6 Sun of the following week), contact_role
  (a role, never a person), placeholder, active, reporting_from. Each facility is also mirrored into `oh_facility`
  (insert-only; kind = the sentinel kind) so other modules can point at it.
- `w2_sentinel_report` + `w2_sentinel_count` (syndrome x age band 0_4, 5_14, 15_59, 60_plus, unk). Monday to Sunday weeks.
  A resubmission replaces the counts but keeps the first submission time (timeliness).
- `w2_sentinel_lab`: disease (app.idsp P_DISEASES), test (ns1, igm_elisa, rdt, culture, pcr), result, sample date, ward of
  residence, age band, lab reference. No names anywhere; there is no PII side table.
- `w2_sentinel_compliance`, `w2_sentinel_reminder` (outbox drafts, never sent), `w2_sentinel_intake` (log).
- Syndromes reuse `app.idsp` codes: fever_lt7, fever_rash, fever_bleed, lws (watery), lws_blood, jaundice, ili, sari,
  afp, animal_bite; new: dog_bite, heat_illness. Free text "unusual cluster" is stored on the report.

## Rules (all values placeholders in sentinel.json)
- Timeliness: on time if first submitted by the facility's report day of week W+1; late after; missing if nothing and
  past due; pending before. Only completed weeks are tracked.
- Rise: this week's count vs the mean of the facility's previous 4 reported weeks (needs 2 reports; baseline floor 1).
  watch: ratio >= 2, count >= 5, increase >= 3. warning: 3x, >= 10, +6. alert: 4x, >= 20, +12. Immediate syndromes raise on
  any count: afp = alert, fever_bleed = warning. Signals: source_module `H10`, pillar human, kind `sentinel_rise`, dedup
  `rise:<facility>:<syndrome>:<week>`.
- Lab: any positive in the priority list raises `sentinel_lab_confirmed` (dedup `lab:<disease>:<ward>:<week>`); severity per
  disease; 3 or more positives of the same disease in the same ward within 14 days raise it one step.
- Small cells: ward counts 1-4 are hidden (null, shown "<5") for roles outside `PII_ROLES`; case rows only for PII roles.

## Endpoints
`GET /oh/sentinel`; `GET /api/w2/sentinel/{summary,facilities,compliance,trends,lab,reminders,intake,options}`;
`POST /api/w2/sentinel/{reports,reports/csv,lab,lab/csv}` (doctor, lab, mo, jphn, admin, coordinator, or ingest key scope
`w2_sentinel`; only admin, coordinator and keys may send `submitted_at` to backfill); `POST /api/w2/sentinel/facilities`
and `/run` (admin, coordinator). Reading: OH view roles plus lab; reminders: admin, coordinator, mo, dso.

## Jobs and joins
`app.wave2.sentinel.run_jobs(db, today)`: seed facilities, refresh compliance (8 weeks), draft reminders, re-run rise rules
for the last two complete weeks, run the disabled poller. Other modules import
`weekly_counts(db, syndrome, since) -> [{ward_id, week_start, n}]` (raw counts; apply `common.suppress` before display).
`catalogue.set_href("H10", "/oh/sentinel")`.

## Placeholders
facilities (11 named, all placeholder), timeliness, rise_rule, lab_priority, reminders (enabled false), poller (enabled
false, token env `OBS_W2_SENTINEL_TOKEN`).
