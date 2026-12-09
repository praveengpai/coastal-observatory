# X6 One Health AMR

Purpose: track ESBL-producing *E. coli* in water, poultry and people (the WHO Tricycle indicator), with antibiotic
use and an annual report. The WHO protocol was not re-checked online while building this; the microbiology lead
should confirm matrices, case definition, panel and breakpoints against the current WHO text.

## Routes
Pages: `/oh/amr`, `/oh/amr/report` (print CSS). API (all under `/api/oh/amr/`): `config`, `summary`, `indicators`,
`isolates`, `intake` (JSON), `upload/{samples|isolates|use}` (CSV), `templates/{kind}.csv`, `report?year=`,
`export.csv`, `signals/run`.

## Tables
`oh_amr_sample` (sample_code unique; sector human|animal|environment; matrix; optional bottle_code, oh_site_code,
facility_code, hh_id; ward_id resolved from hh_id / site / facility when not given), `oh_amr_isolate` (one row per
sample_code + isolate_no; ESBL flag and method, ESBL and total E. coli counts per 100 mL or per g, AST JSON per
antibiotic as S/I/R with MIC or zone, carbapenem and colistin flags, genes), `oh_amr_use`.

Matrices: human = bloodstream, faecal_carriage_pregnant, faecal_carriage_community; animal = poultry_caeca;
environment = water_household, water_canal_wastewater, water_river_backwater.
Antibiotic codes and AWaRe groups are constants in `app/onehealth/amr.py` (19 panel drugs plus extra drugs allowed in
use data). Carbapenem resistance is derived from R to meropenem, imipenem or ertapenem. If a lab sends counts but no
ESBL yes/no, ESBL is taken as "count > 0".

## Indicators
% ESBL among E. coli by sector / matrix / ward / quarter with n and 95% Wilson CI; count-based proportion;
ESBL E. coli per 100 mL in water; carbapenem-resistant count; Watch + Reserve share of use records;
`animal_holding.antibiotic_use_30d` as a household indicator. Roles without names (not in `PII_ROLES`) get n or
x of 1-4 hidden (`prop_block`, following `common.suppress`); the brain module only emits ward rows with n >= 5.

## Roles
View: One Health roles + lab. Submit: admin, lab, scientist (all sectors); vet (animal, aquaculture only); mo, doctor
(human only). Rows outside a role's sectors are rejected per row; if nothing could be saved the call returns 403.
The CSV export has no hh_id, sample_code, bottle or site codes, and blanks ward_id for roles without names.

## Signals (source_module "X6")
Interpretation uses CLSI breakpoints as in the ICMR AMR Surveillance Network; AWaRe groups per WHO 2023. `amr_carbapenem_resistant` and `amr_colistin_resistant` (warning, once per isolate); `amr_esbl_rising` (watch,
sector x ward, >= 15 points over the previous quarter, n >= 20 in both); `amr_shared_pattern` (warning; same set of
R antibiotics, at least 2, in a human and an animal/environment isolate from one ward within 90 days; pillar is the
sector of the newest isolate). Evaluated after every isolate intake and by `POST /api/oh/amr/signals/run`.

## Open questions
KARSAP link: read from `karsap.link` in partners.json if present, else shown as "to be confirmed". Lab names, ESBL
confirmation method, and AWaRe class for fosfomycin (Reserve here, IV; oral is Access) to be confirmed.
