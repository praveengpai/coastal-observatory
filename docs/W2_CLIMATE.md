# Wave 2: E6 ward climate and H8 climate-sensitive illness

Page `/oh/climate` (nav: "Ward climate and illness" / "വാർഡ് കാലാവസ്ഥയും രോഗങ്ങളും"). Catalogue codes E6 and H8 link here.
Code: `app/ext_w2_climate.py` (routes), `app/wave2/climate.py` (maths, signals, jobs), `app/wave2/climate_tables.py`
(`w2_climate_obs`, `_waterlog`, `_salinity`, `_hazard`, `_draft`, `_case`), `app/wave2/placeholders/climate.json`.

## E6 inputs (per ward per day)
- Rain, Tmax, Tmin, RH, tide height: `POST /api/oh/climate/obs` (Brain ingest key with scope `w2_climate`, or admin / coordinator /
  scientist), CSV `/obs/csv`. Where a ward has no row the existing city-wide `weather` table is read (read-only fallback,
  switch in `imd_source.use_weather_table_fallback`). The IMD poller is disabled by default (`imd_source.enabled`) and only calls `app/imd.py`.
- Waterlogging / tide-flooding reports (ward member, ASHA, JPHN, MO, doctor, admin, coordinator): depth cm, days standing, kind rain/tide/both.
- Salinity: manual or CSV TDS mg/L or conductivity (converted with `ec_to_tds_factor`), plus existing `water_sample.tds` joined to
  `household.current_ward_id` (read-only), maximum over `window_days`.

## Rules (all thresholds are placeholders in climate.json)
- Heat index: NOAA/NWS Rothfusz regression in F with the low-RH and high-RH adjustments; Steadman simple formula when
  (simple + T)/2 < 80 F. Inputs: daily Tmax and mean RH (understates afternoon humidity; replace when hourly data exists). Output in C.
- IMD heat wave, coastal: Tmax >= 37 C and departure from normal >= 4.5 C = heat wave (warning); >= 6.5 C = severe (alert).
  Normal Tmax by month is a placeholder.
- Heat index watch 38 / warning 42 / alert 48 C. Rain 64.5 / 115.6 / 204.5 mm per day (IMD classes), 3-day total >= 200 mm warning.
  Waterlogging 10 / 30 / 60 cm, +1 level if standing 3 days or more. Tide 1.0 / 1.2 / 1.4 m; a tide-flooding report = at least warning.
  Salinity TDS 500 / 1000 / 2000 mg/L.
- Ward level = highest driver; 3 or more drivers at watch+ lift to at least warning. Drivers are stored with the row.
- Warning or alert raises an E6 signal (`hazard:<ward>:<day>`, pillar environment). A heat warning/alert also stores an EN+ML heat
  alert draft (`w2_climate_draft`, status `draft`). Nothing is ever sent.

## H8 line list
Categories: heat_stroke, heat_exhaustion, heat_cramps, heat_death, flood_injury, drowning, snake_bite, skin_infection, wound_infection.
Fields: ward, onset, suspected/confirmed, facility, outcome, age, sex, name (PII roles only). The ward heat index on the onset day
and the max of the previous 3 days are stored on the case (back-filled by the job if hazards were computed later).
Signals (source H8, pillar human): any heat stroke or heat death = alert; drowning = warning; 3 heat illnesses in 3 days in a ward =
warning; snake bite cluster (2 in 7 days) and flood injury cluster (3) = warning; skin/wound infections 3 = watch, 5 = warning.

## Endpoints and roles
View E6: ENV_VIEW roles plus asha, surveyor (citizen excluded). H8 view: admin, coordinator, scientist, doctor, mo, dso, jphn, asha, medcol.
Names only for `PII_ROLES`; others get per-ward counts with 1-4 hidden (also weekly). Case entry and cases CSV: admin, coordinator,
doctor, mo, jphn, asha. Waterlogging: same plus ward. Salinity: admin, coordinator, scientist, lab, surveyor, mo, jphn, asha.
Obs push / run: admin, coordinator, scientist. Drafts: admin, coordinator, mo, dso, scientist. NPCCHH export: admin, coordinator, mo, dso, doctor.
See the module docstring in `app/ext_w2_climate.py` for the list. CSV templates: `templates/csv/w2_climate_*.csv`.

## Placeholders (To be confirmed badge)
IMD source, tide gauge source, heat thresholds and normals, rain, waterlogging, tide, salinity thresholds, compound rule, H8 signal
thresholds, NPCCHH export columns (format not confirmed; export carries `X-Format-Placeholder: true`), heat alert draft (disabled).

## Jobs
`run_jobs(db, today)`: IMD poll (if enabled), recompute today's hazards for all active wards, signals, drafts, case heat-index links.
