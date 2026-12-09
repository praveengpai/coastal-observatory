# W2 Livelihood, food security and equity (H6, X13)

Page `/oh/livelihood` (nav: "Livelihood and equity" / "ഉപജീവനവും തുല്യതയും"). Builds on the existing programme drafts
(`app/programmes/defs/nutrition.yaml`, `livelihood.yaml`, `prog_nutrition`, `prog_livelihood`, docs/PROGRAMMES.md), which
are not changed. This module adds the counts, scales, signals and economics around them.

## What it does
- **Anganwadi linkage**: registry of centres per ward (`w2_liv_anganwadi`, seeded from placeholders); monthly counts per
  centre (`w2_liv_growth_month`): enrolled, weighed, underweight, stunted, wasted, SAM, MAM, pregnant and lactating women,
  women covered, take-home ration (children, women). Counts only; no child is identified.
- **Household food security**: FIES 8-item short scale (FAO). Eight yes/no items (worried, healthy, fewfood, skipped,
  ateless, runout, hungry, whlday) over 30 days. Raw score 0-8. Bands (placeholder): 0 secure, 1-3 mild, 4-6 moderate,
  7-8 severe. Per ward, the latest survey per household in the last 180 days; a ward needs 10 households before a share
  is shown.
- **Fishing days**: per household per week or month: days at sea, days lost to weather, illness and the trawl ban, optional
  catch kg. Days cannot add up to more than the period. Trawl ban dates are placeholders (default 10 June to 31 July).
- **Skills and silver economy**: register of skills, willingness to work or volunteer, matched opportunity. Counts only
  for roles without names; ward counts of 1-4 hidden.
- **X13 cost of illness**: read-only from existing `report` rows: `work_days`, `carer_days`, `cost_rs` (workdays lost field).
  Per episode: direct medical (`cost_rs`, or `medical_rs` from the optional `w2_liv_illness_cost` side table) + transport
  + lost wages (`(work_days + carer_days) * daily wage`, wage in placeholders, human-capital method). Aggregated per
  ward and month and by strata: fishing household (profile, fishing log, or the ill person's activity = fishing), sex,
  age band, ration card colour and social group (from `w2_liv_hh_profile`, CSV; the survey does not collect them today, so
  those strata show "not recorded" and `collected: false`). Small cells (1-4 episodes) hidden from roles without names.
- **Cost-effectiveness calculator** (`livelihood_econ.cost_effectiveness`, pure): cases averted = baseline x reduction;
  net cost = programme cost minus illness cost saved per case averted; cost per case averted; DALYs averted using a
  per-case weight (placeholder by condition class); cost per DALY averted. Ratios are `null` when nothing is averted.

## Endpoints
See the docstring in `app/ext_w2_livelihood.py`. Reading: admin, coordinator, scientist, doctor, mo, dso, jphn, asha,
ward, medcol, surveyor. Recording (forms and CSV): asha, jphn, coordinator, admin, surveyor. Anganwadi push also accepts
a Brain ingest key with scope `w2_livelihood`. `POST .../run` and the job: admin, coordinator. CSV templates:
`templates/csv/w2_livelihood_anganwadi.csv`, `_fishing.csv`, `_hh_profile.csv`.

## Signals (H6, via `raise_signal`, pillar human)
| Rule | Dedup key | Severity |
| --- | --- | --- |
| SAM count > 0 in a centre's latest month (not older than 2 months) | `sam:<centre>` | warning; alert at 3 or more |
| Severe FIES share in a ward at or above 10% (10+ households) | `fies:<ward_id>` | watch 10%, warning 20%, alert 35% |

## Jobs
`app.wave2.livelihood.run_jobs(db, today=None)`: seed registry, optional feed poll (disabled), raise signals. Idempotent.

## Placeholders (`app/wave2/placeholders/livelihood.json`)
anganwadi_centres (two sample centres, no ward), fies (bands, window, minimum households), signals (thresholds), fishing
(trawl ban dates, day caps), economics (daily wage Rs 600, carer days count), dalys (per-case weights), equity (ration
colours, social groups, age bands), silver (older age 60, opportunity types), poshan_feed (disabled poller, token by
environment variable `OBS_POSHAN_TOKEN`).

## Joins
Households link to wards by `household.current_ward_id`. Signals go to the Event Desk (source module H6). Reports are read
only. Nothing is sent outside.
