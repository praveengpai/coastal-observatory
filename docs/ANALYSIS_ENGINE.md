# Survey and water analysis engine (H1 + E1 analysis)

Page: `GET /analysis` (web/analysis.html, analysis.js, analysis.css; uses web/oh/tokens.css and web/oh/oh.js).
Code: `app/analysis/` (dataset.py builds the frame, filters.py, stats.py pure-numpy statistics, reports.py, demo.py
synthetic sample data) and `app/ext_analysis.py` (router, registered automatically like every ext_* module).

No new tables, no schema change. Reads `household`, `geo_ward`, `survey_answer`, `survey_state`, `water_sample`,
`sample_link`, `lab_result`.

## Who can use it

| Role | Analysis | CSV of the filtered frame |
|---|---|---|
| admin, coordinator, scientist, medcol | yes | yes |
| doctor, mo, dso | yes | no |
| everyone else | 403 | 403 |

The analysis frame never contains names, phones, house names or landmarks (survey PII fields are dropped at read
time). Households appear only by sticker code. Coordinates are rounded to 3 decimals (about 100 m). Analysts
(scientist) therefore see de-identified data only, as on the Scientist tab today.

## The analysis frame (one row per household)

| key | type | meaning |
|---|---|---|
| hh | str | sticker code |
| ward_id, ward | int, str | current ward (issued ward if none), "12 · Name" |
| lsgi | str | LSGI name |
| collector | str | username of the last survey visit (team proxy) |
| survey_date | ISO date | last survey visit |
| week | str | ISO week "2026-W50" of survey_date |
| lat, lon | float | rounded 3 dp |
| members, n_under5, n_over60 | int | household size |
| src_primary | str | main drinking-water source (first chosen: municipal, open_well, borewell, public_well, tanker, public_tap, bottled, rainwater, community_ro, surface, other) |
| src_well | bool | any well (open, public, borewell) |
| src_piped | bool | municipal or public tap |
| well_unprotected | bool | well_protected in (no, partly) |
| treat_any | bool | any treatment other than none |
| boils | bool | boiling |
| stores_water | bool | any storage other than no_storage |
| tank_never_cleaned | bool | tank_cleaning == never |
| toilet | bool | has_toilet |
| septic_lt10 | bool | septic_distance in (lt5, gt5): tank less than 10 m from water source |
| septic_lt5 | bool | septic_distance == lt5 |
| flooded | bool | house_flooded != never |
| septic_flooded | bool | septic_flooded != never |
| open_defecation | bool | open_defecation != no |
| handwash_soap | bool | handwash_soap == yes |
| stagnant_water | bool | stagnant_water in (yes, flooding) |
| garbage_unsafe | bool | garbage == elsewhere |
| water_unacceptable | bool | water_acceptable != yes |
| ill_2wk | bool | anyone ill with diarrhoea, vomiting, fever or jaundice in past 2 weeks |
| ill_count | int | people ill |
| diarrhoea | bool | diarrhoea among symptoms |
| jaundice, fever, vomiting | bool | symptoms |
| workdays_lost, schooldays_lost | int | |
| sampled | bool | a bottle is linked to the house |
| sample_date | ISO date | latest linked bottle |
| sample_source | str | source kind of the bottle |
| tested | bool | a lab result exists |
| ecoli_cfu, coliform_cfu | float | CFU/100 mL (NIO lab preferred over Aquadip) |
| ecoli_pos | bool | E. coli > 0 (or lab "positive" when no count) |
| ecoli_risk | str | WHO sanitary risk class: none (<1), low (1-10), intermediate (11-100), high (>100), untested |
| coliform_pos | bool | |
| vibrio_pos | bool | any Vibrio detected |
| vibrio_species | str | |
| esbl | bool | ESBL E. coli detected |
| tds | float | mg/L |
| tds_band | str | BIS IS 10500: acceptable (<=500), permissible (501-2000), unacceptable (>2000), untested |
| water_temp | float | |
| contaminated | bool | ecoli_pos or vibrio_pos |

## Filters (query string on every endpoint)

`demo=1` (sample data), `ward=3,7` (ward ids), `from=2026-12-01`, `to=2026-12-31` (survey date), `collector=a,b`,
`source=open_well,municipal` (src_primary), `sampled=yes|no`, `tested=yes|no`, `ecoli_risk=high,intermediate`,
`tds_band=...`, `flooded=yes|no`, `toilet=yes|no`, `septic_lt10=yes|no`, `ill=yes|no`, `treat=yes|no`.

## Endpoints (all GET unless marked; all return JSON with `n` = households after filters and `demo` = bool)

- `/api/analysis/meta` → `{variables:[{key,label,label_ml,type:"binary|numeric|category",group}], outcomes:[keys],
  filters:{wards:[{id,label}],collectors:[..],sources:[..],ecoli_risk:[..],tds_band:[..]}, n_total, real_n,
  demo, last_sync, suggest_demo:bool}`
- `/api/analysis/overview` → `{n, headline, headline_ml, cards:[{key,label,label_ml,value,unit,ci:[lo,hi]|null,
  n,sub}], ecoli_risk:[{key,label,n,pct}], tds_band:[...], sources:[{key,label,n,pct,ecoli_pos_pct}],
  symptoms:[{key,label,n,pct}], coverage:{surveyed,sampled,tested,wards,from,to}, warnings:[str]}`
- `/api/analysis/wards` → `{rows:[{ward_id,ward,lat,lon,n,sampled,tested,ecoli_pos_pct,ecoli_high_pct,ill_pct,
  diarrhoea_pct,workdays_lost,septic_lt10_pct,flooded_pct,tds_high_pct,score,level}]}` level in normal|watch|warning|alert
- `/api/analysis/water` → `{by_source:[{key,label,n,tested,ecoli_pos_pct,ci,median_ecoli,high_pct,tds_median}],
  by_treatment:[{key,label,...same}], ecoli_hist:[{bin,label,n}], tds_hist:[{bin,label,n}],
  vibrio:[{species,n}], params:[{key,label,unit,n,mean,median,p90,min,max}]}`
- `/api/analysis/associations?outcome=ill_2wk` → `{outcome, outcome_label, rows:[{exposure,label,a,b,c,d,
  risk_exposed,risk_unexposed,rr,rr_ci,or,or_ci,p,p_adj,paf,small:bool}]}` sorted by p. p = Fisher exact,
  p_adj = Benjamini-Hochberg.
- `POST /api/analysis/model` body `{outcome, predictors:[keys], family:"logistic|poisson|linear", firth:bool,
  filters:{same keys as query}}` → `{fitted, family, n, events, terms:[{term,label,coef,se,z,p,effect,ci,
  effect_name:"OR|IRR|beta"}], fit:{aic,deviance,pseudo_r2|r2,auc}, warnings:[str], reason}`
- `/api/analysis/crosstab?row=src_primary&col=ecoli_risk` → `{row,col,row_levels,col_levels,counts:[[..]],
  row_pct:[[..]],chi2,dof,p,cramers_v}`
- `/api/analysis/hotspots?outcome=ecoli_pos&unit=ward|grid` → `{outcome, unit, morans_i:{I,z,p},
  areas:[{id,label,lat,lon,n,rate,gi_z,gi_p,class:"hot99|hot95|hot90|ns|cold90|cold95|cold99"}],
  points:[{lat,lon,value}]}`
- `/api/analysis/trend?outcome=ecoli_pos` → `{outcome, weeks:[{week,n,k,pct,ci}], mann_kendall:{tau,z,p,sen_slope,
  direction:"rising|falling|no trend"}}`
- `/api/analysis/quality` → `{completeness:[{key,label,answered,pct}], collectors:[{collector,surveys,sampled,
  last}], linkage:{surveyed,sampled,tested,sampled_not_tested,no_gps}}`
- `/api/analysis/records.csv` → the filtered frame as CSV (export roles only)

## Statistics (app/analysis/stats.py, numpy only)

Wilson score CI for proportions; Fisher exact and chi-square tests; odds ratio (Woolf CI, Haldane 0.5) and
risk ratio (Katz CI); population attributable fraction (Miettinen); Benjamini-Hochberg false discovery rate;
GLM by IRLS for logistic, Poisson and linear with Wald CIs; Firth-penalised logistic regression for small or
sparse samples; AUC; Mann-Kendall trend test with Sen's slope; global Moran's I and Getis-Ord Gi* with distance-
band weights (haversine); Cramér's V.

## Sparse data

Field work began 9 Dec 2026 (160 houses, 16 wards). Every percentage carries n and a 95% CI. Cells under 5 are
flagged `small`. Models refuse to fit with fewer than 5 events per predictor and warn below 10, and suggest Firth.
When fewer than 30 real households exist the page offers the sample dataset (`demo=1`): 16 wards × 10 houses of
invented data with a planted signal (septic tank < 10 m and flooding raise E. coli; E. coli raises diarrhoea). The
page shows a "Sample data" banner whenever demo is on.
