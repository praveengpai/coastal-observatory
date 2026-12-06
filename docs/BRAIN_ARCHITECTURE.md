# The Brain: module registry, observation store, query engine, connectors and models

The Observatory collects data through many **modules** (household QR, water samples, camp counters, camp
registration, IDSP, illness reports and home visits, WASH survey, weather, epidemic engine, onboarding). Each module
keeps its own tables: they remain the **system of record**. The Brain is the connecting layer on top: one derived,
rebuildable store of coded **observations** keyed by ids only, one query engine that powers every analysis, report,
filter, slider and model, and connectors that let outside sources join by CSV/XLSX upload or API.

Code: `app/brain/` (package) and `app/ext_brain.py` (router). Tests: `tests/test_brain.py`.

## 1. Diagram

```
                       module tables (system of record; PII only in *_pii tables)
 household  person  person_household  water_sample  lab_result  station_record  camp_casesheet  registration
 idsp_case  report  home_visit  wash_survey  household_survey  addon_response  weather  epi_risk  epi_task ...
      │            │             │              │              │              │             │
      ▼            ▼             ▼              ▼              ▼              ▼             ▼
 ┌──────────────────────────── app/brain/modules/<name>.py (one file per module) ──────────────────────┐
 │ MODULE = ModuleDef(entities, observations=[ObsDef(code, labels en/ml, unit, type, allowed, pii,      │
 │                    roles, entity_types, temporal, suppress)], extract(ctx), links(ctx), dynamic(db)) │
 └───────────────────────────────────────────────┬──────────────────────────────────────────────────────┘
                                                 │ engine.refresh(db, since=None)   (hourly incremental,
                                                 ▼                                  nightly full, or POST /refresh)
   CSV / XLSX upload ──► connectors ──►  ┌──────────────────────────────┐  ◄── models_registry (wb_expected,
   partner API (key) ──► (datasets)      │  brain_observation           │       hh_risk) write back as
                                         │  brain_entity_link           │       module "models" (experimental)
                                         │  brain_module / brain_dataset│
                                         │  brain_api_key / brain_model │
                                         │  brain_audit                 │
                                         └──────────────┬───────────────┘
                                                        │ query.py: measures × group-bys × filters × cohorts,
                                                        │ role visibility per code, small-cell suppression
                       ┌────────────────────────────────┼─────────────────────────────────┐
                       ▼                                ▼                                 ▼
             POST /api/brain/query          GET /api/brain/entity/{type}/{id}   POST /api/brain/partner/query
             GET  /api/brain/catalog        (PII roles: timelines; names are     (read key: aggregates only,
             (stakeholder portals, sliders)  looked up from module tables)        always suppressed)
```

## 2. Concepts

| Thing | Table | What it is |
| --- | --- | --- |
| Module | `brain_module` | A registered source: a file in `app/brain/modules/`, an external dataset (`ext.<key>`) or the model registry (`models`). |
| Observation | `brain_observation` | One coded value about one entity at one time: `module, entity_type, entity_id, ward_id, site_code, observed_at, code, value_num / value_text / value_bool, unit, age_band, sex, source_ref`. Upserted by `(module, source_ref, code)`. Indexes `(code, observed_at)`, `(entity_type, entity_id)`, `(ward_id, code)`. |
| Entity | (ids) | `person` (OBS-P-…), `household` (KL… / legacy), `ward` (`geo_ward.id`), `source` (SRC-…), `sample` (bottle), `camp` (C-…), `region` (weather series or a legacy project site). |
| Link | `brain_entity_link` | person ↔ household (with from/to dates), household → ward, household → source, sample → household / source, person → camp. Lets a query move between entity types. |
| Code | (registry) | e.g. `camp.sbp`, `water.unsafe`, `illness.diarrhoea`. Declares labels (English reference + machine-assisted Malayalam), unit, value type, allowed values, PII flag, roles that may see it, entity types, `temporal` (False = a current state that date filters do not touch) and the suppression rule. |
| Dataset | `brain_dataset` | An external dataset with its saved column → code mapping. |
| API key | `brain_api_key` | Partner key: `ingest` (scoped to datasets) or `read` (scoped to codes or `*`). Shown once, stored as SHA-256, revocable. |
| Model | `brain_model` | Version, inputs, outputs, training window, metrics and parameters of each model run. |
| Audit | `brain_audit` | refresh, dataset saved/retired, upload/ingest, key created/revoked, partner query/catalog, model run, PII timeline view. (Every `/api/*` request is also in `audit_log`.) |

`age_band` (0-4, 5-14, 15-29, 30-44, 45-59, 60-74, 75+) and `sex` are copied onto each person observation so that
age/sex breakdowns need no join; birth dates are never stored.

## 3. Data flow

1. Field forms, imports and staff pages write to the module tables exactly as before.
2. `engine.refresh(db, since=None)` loads every registered module, calls its `extract(ctx)` and upserts the rows:
   new rows inserted, changed rows updated, unchanged rows left alone. With `since=None` (full refresh) rows whose
   source record disappeared are deleted; with `since=<date>` only source rows dated on/after it are pulled and
   nothing is deleted. Each module runs in its own transaction: one broken module does not stop the others, and its
   error is kept in `brain_module.last_result`. Links (`links(ctx)`) are rebuilt per module on every run.
3. Schedule: the hourly `python -m tools.jobs rules` runs an incremental refresh (since the oldest module refresh
   minus 3 days) and both models; `python -m tools.jobs brain --full` runs nightly from docker-compose (it also catches
   late lab results on old samples). Manual: `POST /api/brain/refresh` (admin, coordinator).
4. Ward, site, age band and sex are filled by the engine from the module tables when an extractor does not give them
   (person → household → ward → site).
5. Readers use the query engine; nothing reads `brain_observation` around it except the models (system job).

## 4. Query API

`POST /api/brain/query` (any signed-in role; what you get depends on your role):

```json
{"measures": [{"code": "camp.sbp", "agg": "mean"},
              {"code": "camp.bp_high", "agg": "share_true"},
              {"code": "illness.diarrhoea", "agg": "rate", "op": "true", "denominator": "person.registered", "per": 1000},
              {"code": "water.tds", "agg": "median", "latest_per_entity": true, "as": "tds"}],
 "group_by": ["ward", "month", {"code": "water.tds", "bins": [500, 1000]}],
 "filters": [{"dimension": "age_band", "op": "in", "value": ["60-74", "75+"]},
             {"code": "water.unsafe", "op": "true", "days": 30}],
 "date_from": "2026-06-01", "date_to": "2026-12-31",
 "cohort": {"entity_type": "household",
            "all": [{"code": "water.unsafe", "op": "true"}, {"code": "illness.diarrhoea", "op": "true", "days": 14}],
            "any": [], "none": []}}
```

- **Aggregations:** `count` (rows), `count_entities`, `sum`, `mean`, `median`, `min`, `max`, `share_true` (share of
  rows meeting the measure's `op`, or true for a yes/no code), `rate` (entities meeting the `op` per `per` entities
  that have the `denominator` code; without a denominator, per entity in the group). `latest_per_entity: true` keeps
  each entity's latest row first (e.g. "% of households whose latest water result is unsafe").
- **Ops:** `eq ne gt ge lt le in nin between true false exists` (measure ops, code filters, cohort conditions);
  dimension filters accept `eq ne in nin ge le gt lt between exists`.
- **Group-bys** (≤ 4): `ward lsgi site month week year age_band sex module entity_type value code`, or `{"code": X}`:
  the entity's latest value of another code, followed through links (a person's household water result, a
  household's ward, …), optionally `bins` for numbers. Ward and LSGI groups come with `ward_label` / `lsgi_label`.
- **Code filters and cohorts** keep rows whose entity (mapped through links to the condition's level) has a matching
  observation in the window. `days` counts back from `date_to` (or today). Cohort `entity_type` sets the level at
  which `all` (intersection), `any` (union) and `none` (exclusion) are combined.
- **Response:** `rows` (group keys, one value per measure key `code:agg` or `as`, `n` = entities behind each value,
  `suppressed` = measure keys hidden in that row) and `meta` (measures with labels/units/experimental flag,
  group-bys, suppression rule, notes, row count, generated time).
- **Examples that work today:** "households with unsafe water AND a member with diarrhoea in the last 14 days"
  (cohort above, measure `hh.registered:count_entities`); "BP ≥ 140 by ward vs water salinity" (measures
  `camp.bp_high:share_true` and `water.tds:median`, group by `ward`; or group BP by `{"code": "water.tds", "bins": [500, 1000]}`);
  "diarrhoea rate per 1,000 by ward and month"; "expected vs observed water-borne episodes by ward-week"
  (`model.wb_expected:sum`, `model.wb_observed:sum`, group by `ward`, `week`).

`GET /api/brain/catalog` returns, for the caller's role: modules, every visible code with labels (en/ml), type,
unit, allowed values, entity types, suggested aggregations and stats (rows, entities, first/last date, min/max for
sliders; min/max hidden for small codes when suppression applies), and the dimension values (wards with labels,
LSGIs, sites, age bands, sex). Build filter UIs, dropdowns and sliders from it; never hard-code the code list.

`GET /api/brain/entity/{person|household}/{id}` (PII roles only; an ASHA only in her wards): every visible
observation of the person and their household(s), or of the household and its members, newest first, with links.
Names are not in the response: portals that need them read them from the existing staff endpoints.

## 5. Privacy rules

1. **No names, phones, addresses, e-mails or free text in the brain.** Extractors read id and coded columns only
   (never `*_pii`, never `data` JSON free text such as `other_dx`, `remarks`, respondent names). The engine drops any
   text value that looks like a phone number or e-mail (`pii_blocked`), and the observation table has no name/phone
   columns. Dataset mappings refuse columns that look like names, phones, addresses, e-mails or ID numbers; unmapped
   upload columns are ignored and listed back as `ignored_columns`.
2. **Role visibility per code.** Each code lists the roles that may see it; `pii=True` codes are limited to PII roles
   (`security.PII_ROLES`). Asking for a code you cannot see is a 403; the catalog lists only visible codes.
   Mental-health and cognition codes are limited to clinical/analyst roles (not ASHA); model outputs to admin, DSO,
   scientist, MO.
3. **Small-cell suppression** for roles without names (scientist, DSO, ward member, lab) and for every partner key:
   a cell is hidden (value and `n` = null, key listed in `suppressed`) when it describes 1-4 entities, or when a count,
   share or rate rests on 1-4 entities. Codes whose value itself counts people (`count_value`, e.g. `model.wb_observed`)
   are hidden when the value is 1-4. Environmental codes (water, weather, ward-level model outputs) are not
   suppressed. Complementary suppression (deriving a hidden cell from totals) is not attempted: portals should not
   show both a total and all-but-one of its parts to non-PII roles.
4. **Scope.** Site limits on the account and ASHA ward assignments (`asha_ward`) apply to every query, catalog
   dimension and timeline.
5. **Timelines** are PII-role only and every view is audited (`timeline_view`).
6. **Partners** get aggregates only (no timelines, no model outputs, no PII codes), always suppressed; every call
   is audited. Keys are hashed; a revoked key stops at once.
7. **Experimental models** are labelled `experimental` in the catalog and in query metadata; they are decision
   support for DSO/MO/scientists, never public.

## 6. How to add a module

Create `app/brain/modules/<name>.py`:

```python
from ..registry import ALL, ModuleDef, obs
from ...models import SomeTable

def extract(ctx):                       # ctx.db, ctx.since (date or None), ctx.hh_info(), ctx.person_info()
    q = ctx.db.query(SomeTable)
    if ctx.since:
        q = q.filter(SomeTable.on >= ctx.since)
    for r in q:
        yield {"entity_type": "household", "entity_id": r.hh_id, "observed_at": r.on,
               "code": "mymod.thing", "value": r.thing, "source_ref": f"some_table:{r.id}"}

MODULE = ModuleDef(name="mymod", label_en="My module", label_ml="…", entities=("household",),
                   observations=[obs("mymod.thing", "Thing", "…", type="num", unit="mg/L",
                                     entity_types=("household",), roles=ALL)],
                   extract=extract)               # optional: links=..., dynamic=... (codes from settings)
```

That is all: the file is discovered, mirrored into `brain_module`, refreshed by the jobs and listed in the catalog.
Rules: `source_ref` must be stable and unique per (row, code) (add `#part` for multi-valued answers); emit ids and
coded values only; give `hh_id` / `person_id` hints when the entity is not the household/person itself so ward and
age/sex can be filled; declare `temporal=False` for current-state codes; pick roles from the groups in
`registry.py` (do not add roles).

## 7. How to add a connector (external data)

1. Admin, coordinator or scientist saves a dataset: `POST /api/brain/datasets` with `key`, `label_en`,
   `entity_type` (household, person, ward, source, sample, camp, region), `id_column`, optional `date_column`,
   `ward_column`, `site_column`, `columns: [{column, code, type: num|bool|text, unit, label_en, label_ml, allowed}]`,
   `roles` (who may see the codes; default analyst roles) and `suppress`.
2. Upload: `POST /api/brain/datasets/{key}/upload` (CSV UTF-8 or XLSX first sheet; `?dry_run=1` checks only). A row
   with any error is skipped whole and reported; rows upsert by (dataset, entity id, date), so a corrected file
   replaces values instead of duplicating them.
3. API push: admin/coordinator makes an ingest key `POST /api/brain/keys {"partner", "kind": "ingest", "scopes":
   ["<dataset>"]}` (the key is shown once); the partner sends `POST /api/brain/ingest/{dataset}` with header
   `X-API-Key` and a JSON array of rows with the same column names. Revoke: `DELETE /api/brain/keys/{id}`.
4. Outgoing read API: a read key (`"kind": "read"`, scopes = codes or `["*"]`) allows `GET /api/brain/partner/catalog`
   and `POST /api/brain/partner/query` (same spec as `/api/brain/query`), aggregates only.
5. Codes appear as `ext.<key>.<code>` and can be combined with every module in queries and cohorts.

## 8. How to add a model

In `app/brain/models_registry.py` (or a new file imported there): write `run(db, as_of) -> (rows, metrics, params)`
reading inputs from `brain_observation`, and `register(ModelDef(key, version, label_en, inputs, outputs=[ObsDef…],
training_window, run))`. Rows use `source_ref` starting `model:<key>:`; a rerun replaces the previous output.
Outputs are forced to `experimental` and to the model roles. Bump `version` when the method changes (each version's
metrics are kept in `brain_model`). Run: `POST /api/brain/models/{key}/run` (admin, DSO, scientist), the hourly job,
or `models_registry.run_all(db)`.

Implemented baselines (both version 0.1.0, experimental):

- **`wb_expected`** — ward × week expected count of water-borne illness episodes (community reports classed
  water-borne plus verified IDSP LWS / bloody LWS / jaundice; one episode per person or household per week).
  Poisson GLM fitted by IRLS in numpy: `log μ = intercept + unit effect + sin/cos(week of year) + rainfall of the
  previous week (per 100 mm)`, over the last 104 complete weeks (starting 8 weeks before the first episode). 95 %
  prediction interval from a Poisson, or a negative binomial with variance φμ when the Pearson dispersion φ > 1.
  Outputs for the last 12 weeks and the current week: `model.wb_expected`, `model.wb_lower95`, `model.wb_upper95`,
  `model.wb_observed`, `model.wb_exceed`. Units are wards, or legacy project sites (entity `region`) for records
  without a ward. With fewer than 10 episodes it falls back to each unit's mean (status
  `insufficient_data_mean_baseline`). Metrics: dispersion, deviance, in-sample MAE and PI coverage, coefficients,
  rate ratio per 10 mm of rain.
- **`hh_risk`** — household risk score, additive and fully visible: unsafe latest water result 3, TDS ≥ 1000 1,
  no toilet 2, septic tank < 5 m from the source 1, flood-prone 2, child under 5 1, person 60+ 1, older person alone
  or needing evacuation help 1, water-borne illness in the household in the last 30 days 1. Bands: low 0-2, medium
  3-5, high 6+. Outputs: `model.hh_risk_score`, `model.hh_risk_band` (value_num = number of factors with data: a low
  score with little data is not reassurance), `model.hh_risk_high`, `model.hh_risk_factors`.

The epidemic engine can read these through the query engine (e.g. wards where `model.wb_exceed` is true this week)
or directly from `brain_observation` where `module = 'models'`.

## 9. Endpoints

| Method and path | Who | What |
| --- | --- | --- |
| `POST /api/brain/query` | signed-in | Measures × group-bys × filters × cohort |
| `GET /api/brain/catalog` | signed-in | Codes, dimensions, ranges visible to the role |
| `GET /api/brain/entity/{person\|household}/{id}` | PII roles | Timeline across modules (audited) |
| `POST /api/brain/refresh` | admin, coordinator | `{since?, modules?, run_models?}` |
| `GET /api/brain/status` | admin, coordinator, scientist, DSO, MO | Modules, last refresh, rows |
| `GET/POST /api/brain/datasets`, `DELETE /api/brain/datasets/{key}` | admin, coordinator, scientist (retire: admin) | External datasets and mappings |
| `POST /api/brain/datasets/{key}/upload` | admin, coordinator, scientist | CSV/XLSX into a dataset |
| `GET/POST /api/brain/keys`, `DELETE /api/brain/keys/{id}` | admin, coordinator | Partner keys |
| `POST /api/brain/ingest/{dataset}` | ingest key | JSON rows |
| `GET /api/brain/partner/catalog`, `POST /api/brain/partner/query` | read key | Aggregates only |
| `GET /api/brain/models` | admin, DSO, scientist, MO | Registry with last metrics |
| `POST /api/brain/models/{key}/run` | admin, DSO, scientist | Run a model now |
| `GET /api/brain/audit` | admin | Brain audit trail |

## 10. Known limits

- Aggregation happens in Python after an indexed SQL fetch per code: comfortable to a few hundred thousand rows per
  code. Beyond that, push group-bys into SQL (the row layout already allows it).
- The incremental refresh filters by each table's record date; corrections to old records (e.g. a lab result for a
  sample taken weeks ago) arrive with the nightly full refresh.
- `source_ref` is capped at 120 characters.
- Weather is one series for the project area (no ward-level rainfall yet).

## 11. Catalog of observation codes (generated from the registry)

Role groups: *all* = every role; *clinical* = admin, coordinator, scientist, doctor, MO, DSO, medcol, JPHN, ASHA;
*sensitive* = admin, coordinator, scientist, doctor, MO, medcol, DSO; *idsp* = the IDSP tab roles; *illness* = admin,
coordinator, scientist, doctor, ASHA, ward, medcol, JPHN, MO, DSO; *epi-…* = the epidemic page's groups; *models* =
admin, DSO, scientist, MO. Dynamic codes also appear at run time: `custom.<entity>.<key>` (onboarding custom fields of
type number, yes/no or select) and `ext.<dataset>.<code>` (external datasets).

**camp_stations**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `camp.sbp` | Systolic BP | num | mmHg | person | clinical | yes |
| `camp.dbp` | Diastolic BP | num | mmHg | person | clinical | yes |
| `camp.bp_high` | BP 140/90 or above (reading) | bool |  | person | clinical | yes |
| `camp.glucose` | Random blood sugar | num | mg/dL | person | clinical | yes |
| `camp.hb` | Haemoglobin | num | g/dL | person | clinical | yes |
| `camp.bmi` | Body-mass index | num | kg/m2 | person | clinical | yes |
| `camp.pulse` | Pulse | num | /min | person | clinical | yes |
| `camp.spo2` | SpO2 | num | % | person | clinical | yes |
| `camp.temp_c` | Temperature | num | C | person | clinical | yes |
| `camp.cataract` | Cataract | text |  | person | clinical | yes |
| `camp.retinopathy` | Diabetic retinopathy (worst eye) | text |  | person | clinical | yes |
| `camp.glaucoma_suspect` | Glaucoma suspect | bool |  | person | clinical | yes |
| `camp.spectacles_advised` | Spectacles advised | bool |  | person | clinical | yes |
| `camp.caries_n` | Teeth with caries | num |  | person | clinical | yes |
| `camp.missing_teeth` | Missing teeth | num |  | person | clinical | yes |
| `camp.periodontal` | Periodontal status | text |  | person | clinical | yes |
| `camp.oral_lesion` | Oral lesion | bool |  | person | clinical | yes |
| `camp.ear_discharge` | Ear discharge | bool |  | person | clinical | yes |
| `camp.hearing_impaired` | Hearing impaired (either ear) | bool |  | person | clinical | yes |
| `camp.hearing_aid_advised` | Hearing aid advised | bool |  | person | clinical | yes |
| `camp.ecg_result` | ECG result | text |  | person | clinical | yes |
| `camp.falls_12m` | Falls in the last 12 months | num |  | person | clinical | yes |
| `camp.tug_seconds` | Timed up-and-go | num | s | person | clinical | yes |
| `camp.fear_of_falling` | Fear of falling | bool |  | person | clinical | yes |
| `camp.fall_risk` | Fall risk | text |  | person | clinical | yes |
| `camp.minicog` | Mini-Cog score (0-5) | num |  | person | sensitive | yes |
| `camp.cognitive_concern` | Cognitive concern | bool |  | person | sensitive | yes |
| `camp.cfs` | Clinical frailty scale | num |  | person | clinical | yes |
| `camp.phq2` | PHQ-2 score | num |  | person | sensitive | yes |
| `camp.lives_alone` | Older person lives alone | bool |  | person | clinical | yes |
| `camp.needs_evac_help` | Needs help to evacuate | bool |  | person | clinical | yes |
| `camp.heat_symptoms` | Heat symptoms | bool |  | person | clinical | yes |
| `camp.station_seen` | Counter visited | text |  | person | clinical | yes |
| `camp.referred` | Referred from a counter (value_text = counter) | bool |  | person | clinical | yes |
| `camp.attended` | Attended camp (value = camp ID) | text |  | person | clinical | yes |
| `camp.dx_htn` | Hypertension (doctor) | bool |  | person | clinical | yes |
| `camp.dx_dm` | Diabetes (doctor) | bool |  | person | clinical | yes |
| `camp.dx_copd_asthma` | COPD / asthma | bool |  | person | clinical | yes |
| `camp.dx_cad` | Coronary artery disease | bool |  | person | clinical | yes |
| `camp.dx_ckd` | Chronic kidney disease | bool |  | person | clinical | yes |
| `camp.dx_anaemia` | Anaemia | bool |  | person | clinical | yes |
| `camp.dx_thyroid` | Thyroid disorder | bool |  | person | clinical | yes |
| `camp.dx_arthritis` | Arthritis | bool |  | person | clinical | yes |
| `camp.dx_epilepsy` | Epilepsy | bool |  | person | clinical | yes |
| `camp.dx_mental_health` | Mental health condition | bool |  | person | sensitive | yes |
| `camp.derm_fungal` | Skin: fungal | bool |  | person | clinical | yes |
| `camp.derm_scabies` | Skin: scabies | bool |  | person | clinical | yes |
| `camp.derm_eczema` | Skin: eczema | bool |  | person | clinical | yes |
| `camp.derm_psoriasis` | Skin: psoriasis | bool |  | person | clinical | yes |
| `camp.derm_leprosy_suspect` | Skin: leprosy suspect | bool |  | person | clinical | yes |

**epidemic**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `epi.risk.add` | Weekly threat level: Acute diarrhoeal disease (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.risk.cholera` | Weekly threat level: Cholera (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.risk.hepatitis` | Weekly threat level: Hepatitis A / E (jaundice) (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.risk.typhoid` | Weekly threat level: Typhoid (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.risk.lepto` | Weekly threat level: Leptospirosis (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.risk.dengue` | Weekly threat level: Dengue (value = low|watch|high, value_num = score) | text |  | ward, region | epi-risk | no |
| `epi.response` | Response opened (value = playbook; bool = outbreak declared) | text |  | ward, region | epi-resp | no |
| `epi.followup_outcome` | Follow-up outcome (value_num = day 3/7) | text |  | household | epi-field | yes |
| `epi.followup_work_days` | Workdays lost at follow-up | num | days | household | epi-field | yes |

**households**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `hh.registered` | Household on record | bool (time-less) |  | household | all | yes |
| `hh.status` | Household status | text (time-less) |  | household | all | yes |
| `hh.located` | Household has a GPS location | bool (time-less) |  | household | all | yes |
| `person.registered` | Person on record | bool (time-less) |  | person | all | yes |
| `person.age` | Age (years) | num (time-less) | years | person | all | yes |
| `person.resident` | Usually lives here | bool (time-less) |  | person | all | yes |

**idsp**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `idsp.case` | Verified IDSP case (value = Form S syndrome) | text |  | person, household | idsp | yes |
| `idsp.water_borne_case` | Verified water-borne syndrome (LWS, bloody LWS, jaundice) | bool |  | person, household | idsp | yes |
| `idsp.signal` | Unverified community signal (not an IDSP case) | text |  | person, household | idsp | yes |
| `idsp.admitted` | Admitted | bool |  | person, household | idsp | yes |
| `idsp.died` | Died | bool |  | person, household | idsp | yes |
| `idsp.work_days` | Workdays lost (IDSP case) | num | days | person, household | idsp | yes |
| `idsp.diagnosis` | Form P diagnosis | text |  | person, household | idsp | yes |

**onboarding**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `ward.active` | Ward on record | bool (time-less) |  | ward | all | no |
| `ward.asha_count` | ASHAs assigned to the ward | num (time-less) |  | ward | all | no |
| `camp.held` | Camp or project held (value = camp | project) | text |  | camp | all | no |

**registration**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `reg.registered` | Registered at a camp desk (ODK) | bool |  | person | clinical | yes |
| `reg.camp` | Camp ID at registration | text |  | person | clinical | yes |
| `reg.occupation` | Occupation | text |  | person | clinical | yes |
| `reg.tobacco` | Tobacco use | text |  | person | clinical | yes |
| `reg.wades_in_water` | Wades in flood/backwater | bool |  | person | clinical | yes |
| `reg.symptom` | Recent symptom (one row per symptom) | text |  | person | clinical | yes |
| `reg.condition` | Known condition (one row per condition) | text |  | person | clinical | yes |

**reports**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `illness.report` | Illness reported (value = condition) | text |  | person, household | illness | yes |
| `illness.water_borne` | Water-borne illness reported | bool |  | person, household | illness | yes |
| `illness.diarrhoea` | Diarrhoea / dysentery / cholera reported | bool |  | person, household | illness | yes |
| `illness.water_related` | Water-related class | text |  | person, household | illness | yes |
| `illness.days_ill` | Days ill | num | days | person, household | illness | yes |
| `illness.work_days` | Workdays lost | num | days | person, household | illness | yes |
| `illness.school_days` | School days missed | num | days | person, household | illness | yes |
| `illness.carer_days` | Carer days at home | num | days | person, household | illness | yes |
| `illness.cost_rs` | Cost of illness | num | Rs | person, household | illness | yes |
| `illness.danger_signs` | Danger signs | bool |  | person, household | illness | yes |
| `onehealth.event` | One Health event (animals, fish, rats, mosquitoes, flooding) | text |  | person, household | illness | yes |
| `visit.done` | ASHA / volunteer home visit | bool |  | household | illness | yes |
| `visit.n_diarrhoea` | Home visit: people with diarrhoea | num |  | household | illness | yes |
| `visit.n_diarrhoea_u5` | Home visit: people with diarrhoea under 5 | num |  | household | illness | yes |
| `visit.n_fever` | Home visit: people with fever | num |  | household | illness | yes |
| `visit.n_jaundice` | Home visit: people with jaundice | num |  | household | illness | yes |
| `visit.n_skin` | Home visit: people with skin infection | num |  | household | illness | yes |
| `visit.n_eye` | Home visit: people with eye infection | num |  | household | illness | yes |
| `visit.n_wound` | Home visit: people with wounds | num |  | household | illness | yes |
| `visit.n_heat` | Home visit: people with heat illness | num |  | household | illness | yes |
| `visit.n_hosp` | Home visit: people with hospital admissions | num |  | household | illness | yes |

**wash_survey**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `wash.has_toilet` | Household has a toilet | bool |  | household | all | yes |
| `wash.toilet_type` | Toilet type (camp survey) | text |  | household | all | yes |
| `wash.septic_distance` | Septic tank to water source distance | text |  | household | all | yes |
| `wash.septic_near_source` | Septic tank under 5 m from water source | bool |  | household | all | yes |
| `wash.house_flooded` | House / compound floods | text |  | household | all | yes |
| `wash.flood_prone` | Flood-prone household | bool |  | household | all | yes |
| `wash.septic_flooded` | Septic tank floods | bool |  | household | all | yes |
| `wash.flood_times` | Times flooded (camp survey) | num |  | household | all | yes |
| `wash.handwash_soap` | Washes hands with soap after toilet | bool |  | household | all | yes |
| `wash.drinking_source` | Drinking water source (one row per source) | text |  | household | all | yes |
| `wash.drinking_treatment` | Treatment before drinking (one row per method) | text |  | household | all | yes |
| `wash.tds_home` | TDS measured at home (camp survey) | num | ppm | household | all | yes |
| `wash.water_salty` | Water tastes salty | text |  | household | all | yes |
| `hh.size` | Household members | num |  | household | all | yes |
| `hh.n_under5` | Children under 5 | num |  | household | all | yes |
| `hh.n_over60` | People aged 60+ | num |  | household | all | yes |
| `hh.households_sharing_source` | Households sharing the water source | num |  | household | all | yes |
| `addon.ill_2wk` | Anyone ill in the past 2 weeks | bool |  | household | all | yes |
| `addon.ill_count` | People ill in the past 2 weeks | num |  | household | all | yes |
| `addon.symptom` | Symptom in the household (2 weeks) | text |  | household | all | yes |
| `addon.workdays_lost` | Workdays lost (add-on) | num | days | household | all | yes |
| `addon.schooldays_lost` | School days lost (add-on) | num | days | household | all | yes |

**water**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `water.sampled` | Water sample taken | bool |  | household, source, sample | all | no |
| `water.unsafe` | Unsafe water (E. coli / Aquadip positive) | bool |  | household, source, sample | all | no |
| `water.ecoli_cfu` | E. coli (CFU/100 mL) | num | CFU/100mL | household, source, sample | all | no |
| `water.coliform_cfu` | Total coliforms (CFU/100 mL) | num | CFU/100mL | household, source, sample | all | no |
| `water.tds` | TDS / salinity (ppm) | num | ppm | household, source, sample | all | no |
| `water.source_kind` | Kind of water source | text |  | household, source, sample | all | no |
| `water.flooded_7d` | Flooded in the past 7 days | bool |  | household, source, sample | all | no |
| `water.rain_48h` | Rain in the 48 h before sampling | bool |  | household, source, sample | all | no |
| `water.vibrio_detected` | Vibrio detected | bool |  | household, source, sample | all | no |

**weather**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `weather.rain_mm` | Rainfall | num | mm | region | all | no |
| `weather.temp_max` | Maximum temperature | num | C | region | all | no |
| `weather.rh_mean` | Mean relative humidity | num | % | region | all | no |
| `weather.tide_max_m` | Highest tide | num | m | region | all | no |

**models**

| Code | Label | Type | Unit | Entity | Roles | Small-cell |
|---|---|---|---|---|---|---|
| `model.wb_expected` | Expected water-borne episodes (ward-week, experimental) | num |  | ward, region | models | no |
| `model.wb_lower95` | Expected water-borne episodes: lower 95% bound (experimental) | num |  | ward, region | models | no |
| `model.wb_upper95` | Expected water-borne episodes: upper 95% bound (experimental) | num |  | ward, region | models | no |
| `model.wb_observed` | Observed water-borne episodes (ward-week) | num |  | ward, region | models | value |
| `model.wb_exceed` | Observed above the upper 95% bound (experimental) | bool |  | ward, region | models | no |
| `model.hh_risk_score` | Household risk score (experimental) | num (time-less) |  | household | models | yes |
| `model.hh_risk_band` | Household risk band (experimental) | text (time-less) |  | household | models | yes |
| `model.hh_risk_high` | Household risk band is high (experimental) | bool (time-less) |  | household | models | yes |
| `model.hh_risk_factors` | Household risk factors (space-separated) | text (time-less) |  | household | models | yes |
