# W2 Forecast: epidemic engine Phases 2 and 3 (master plan X5)

Experimental early warning for the DSO, scientists and MO. It advises; a person decides. Verified IDSP cases only.
No names, phones or health records are read, stored in the module's tables, or sent anywhere.

## Files
`app/ext_w2_forecast.py` (routes), `app/wave2/forecast.py` (series, models, flags, `run_jobs`),
`app/wave2/forecast_ops.py` (accuracy, review, stock, learning gate), `app/wave2/forecast_qa.py` (Q&A, redaction, LLM hook),
`app/wave2/forecast_tables.py` (`w2_fc_*`), `app/wave2/placeholders/forecast.json`, `web/oh_forecast.html|js`,
`tests/test_w2_forecast.py`.

## Forecast (per ward, LSGI and legacy site x priority disease)
Weekly verified cases (IDSP Monday week, `first_reported`), up to the last complete week, 156 weeks at most.
Units: wards and LSGIs with a verified case in the window, or a non-low ranking in the latest Phase 1 run.
Horizons 1-4 weeks, 80% interval (10th-90th percentile).
- **baseline_mean**: mean of the last 8 weeks, negative-binomial interval from the observed dispersion. Used when there
  are fewer than 52 weeks or 30 cases, or if the fit fails. The reason is stored on every row.
- **glm_nb**: one Poisson GLM per horizon, ridge IRLS in numpy, features: sin and cos of day of year, log1p cases at the
  origin week, log1p mean of the last 4 weeks, log1p rain lagged 2-3 weeks and 4-6 weeks (district rainfall from
  `weather`; weeks after the origin are not known and are replaced by the origin week). Dispersion
  phi = max(1, Pearson chi2 / (n - p)); predictive variance phi x mu.

## Anomaly flags (last complete week)
With y = verified cases, s = max(sd, sqrt(mean), 0.5) of the baseline:
- EARS C1: z = (y - mean(weeks t-7..t-1)) / s, flag z > 3.
- EARS C2: same, baseline weeks t-9..t-3 (2-week guard band).
- EARS C3: sum over the last 3 weeks of max(0, C2 z - 1), flag > 2.
- Farrington-like: reference = weeks within +-3 of the same week in up to 5 earlier years (2 needed, else "skipped"),
  past outbreaks (Pearson residual > 2.58) dropped, upper = (mu^(2/3) + 1.96 (2/3) sqrt(phi) mu^(1/6))^(3/2).
- A method flags only when y >= 3. One method = watch, two or more = warning.
Flags raise an X5 signal (`kind forecast_anomaly`, dedup `fc:<unit>:<disease>:<week>`, title starts "Experimental",
no counts in the title). LSGI-level flags are shown but raise no signal.

## Stock and staffing check
`w2_fc_stock`: one row per facility (`oh_facility.code`, linked to a ward by `oh_facility.ward_id`) or ward x item (ORS,
zinc, chlorine tablets, bleaching powder, test kits, PPE, volunteers). Expected need = per-case use x upper end of
the 4-week forecast cases of the ward. `below_minimum`: stock under minimum. `shortfall`: stock minus expected need
under minimum. Minimums and per-case use are placeholders.

## Q&A assistant
`POST /api/w2/forecast/qa`. The question is classified locally (intent, disease, ward) and discarded; the answer is a
template over ward-level ranking, forecast, flags, stock and playbook text (playbooks marked DRAFT until MO and DSO
approve). Counts 1-4 appear as "fewer than 5". The log keeps intent, disease and ward only. Optional language-model
hook in `forecast.json` (`llm.enabled` false; provider, model, endpoint placeholders; token read from env var
`OBS_FORECAST_LLM_TOKEN`). The outgoing payload passes `redact_for_llm` (allow-listed keys, counts 1-4 hidden, phones,
household and bottle codes, e-mails, URLs and long numbers removed) and `assert_clean`, and carries only the template
answer and aggregates, never the user's text. Any failure falls back to the template answer.

## Phase 3 learning model
Gate (`/learning/gate`): per disease at least 104 weeks of verified data, 20 event weeks, events in 3 units. Event week:
at least 3 cases and C1-style z > 2 against the 8 weeks before. Until then the page says "Not enough local data".
When it passes, a ridge logistic regression (Newton, numpy) for "an event week in the next 2 weeks" is trained on the
first 75% of weeks and tested on the rest; AUC, Brier, sensitivity, PPV are stored in `w2_fc_model` with version,
features, coefficients and training window. Status `candidate`. Only the DSO can approve (or reject) a version; until
then `/learning/output` is empty. Approving retires the earlier approved version of that disease.

## Accuracy log and quarterly review
Forecasts are stored; when the target week completes `observed` is filled. Accuracy: MAE, bias, 80%-interval coverage
(overall, by horizon, model, disease); flags: sensitivity and PPV against event weeks and DSO-declared outbreaks
(Phase 1 responses). A scientist freezes a quarter (`POST /reviews`, e.g. 2027Q1) with a note; the DSO acknowledges.

## Endpoints (all `/api/w2/forecast/...`; view = admin, dso, scientist, mo)
`GET meta, series, forecasts, anomalies, stock, stock/check, learning/gate, learning/output, models, accuracy, reviews`;
`POST run` (admin, dso, scientist); `PUT stock` (admin, mo, dso, coordinator); `POST qa` (roles in `qa.roles`);
`POST models/train` (admin, scientist); `POST models/{id}/decide` (dso); `POST reviews` (admin, scientist);
`POST reviews/{id}/ack` (dso). Page `/oh/forecast`. Roles without names (dso, scientist) see 1-4 counts as hidden.

## Jobs
`app.wave2.forecast.run_jobs(db, today=None)`: forecasts, flags, scoring of observed values, learning gate and
(when it passes and nothing was trained in 28 days) candidate training. Idempotent.

## Joins
Reads Phase 1 (`epi_risk`, `epi_response`, playbooks), IDSP cases, weather, `oh_facility`. Optional H10:
`app.wave2.sentinel.weekly_counts` is imported lazily and shown as context only; absence is tolerated.

## Placeholders (`forecast.json`)
forecast (horizons, interval, GLM data minimums), anomaly (thresholds), stock (items, minimums, per-case use),
qa (roles, length), llm (disabled; provider, model, endpoint, token env var), learning (gate thresholds, event
definition), review (event window).
