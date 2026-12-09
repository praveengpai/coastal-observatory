# Pilots: E7 canal water, E8 bathing water, E9 Vibrio in seafood, X9 citizen science, H9 fishers' health

Code: `app/onehealth/pilots_tables.py`, `pilots.py`, `app/ext_oh_pilots.py`, brain module `app/brain/modules/oh_pilots.py`.
Pages: `/oh/pilots` (E7-E9), `/oh/citizen` (X9, mobile, Malayalam first), `/oh/fishers` (H9). Routes are listed in the docstring of `ext_oh_pilots.py`.

## Tables
- `oh_pilots_sample`: one shared sample model (code `P26-000123`, site, matrix water|sediment|fish|shellfish, species, GPS, field-kit readings JSON, status collected|received|tested|qc_rejected, citizen flag, qc_status na|pending|accepted|rejected).
- `oh_pilots_result`: sample_code, test_code, numeric value or pos/neg, unit, lab, tested_on, qc. One row per sample and test (re-upload updates).
- `oh_pilots_volunteer` (pseudonymous code `V26-0001`, training and certification flags) and `oh_pilots_volunteer_pii` (name, phone; admin and coordinator only).
- `oh_pilots_observation` (citizen observations, QC), `oh_pilots_fisher_report` (H9, no names; `person_id` is an optional sticker code).

Test codes: the NIO list from `partners.json` plus pilot-only codes `hep_a hep_e norovirus salmonella_typhi leptospira amr_gene naegleria acanthamoeba`. `esbl_ecoli` and `amr_gene` are stored but never raise signals here (the AMR module owns ESBL).

## Signals (common.raise_signal, one per sample and test)
| Module | Rule | Severity |
|---|---|---|
| E7 | canal E. coli > 2,500 (CPCB Class B maximum) / >= 25,000 per 100 mL; pathogen code positive | watch / warning; warning |
| E8 | fla_amoeba, naegleria or acanthamoeba positive | alert |
| E8 | bathing E. coli > 500 (CPCB Class B desirable) watch, > 2,500 (maximum permissible) warning | watch / warning |
| E9 | V. cholerae positive in fish or shellfish (FSSAI: absent in 25 g) alert; V. parahaemolyticus or V. vulnificus positive warning | alert / warning |
| X9 | citizen sample results and observations raise nothing until a scientist accepts; accepted positive Aquadip raises watch | |
| H9 | >= 2 linked reports at one landing centre / cell in 7 days (IDSP cluster definition), or any report when the E4 index is warning or alert (pillar human) | warning |

## Roles
- Record samples and results: admin, coordinator, scientist, lab. View: the environment view roles; citizen samples are visible to others only after QC accept.
- citizen: submits own samples and observations, sees only own with QC status; cannot QC or open anything else.
- QC and volunteer registry: admin, coordinator, scientist. Volunteer registration and PII: admin, coordinator.
- H9 report: asha, mo, doctor, jphn (+ admin, coordinator). Counts: also scientist, dso, ward; counts 1-4 are hidden for roles without names. Report rows only for roles with names.

## E4 link
H9 reports store the index score and level of the cell on the report day (or the latest within 3 days before) from `oh_env_vibrio_index`. Imported lazily; without it the page says "index not available".

## Placeholders and open questions for Dr Pai
- Pilot site names and positions are placeholders (partners.json `pilot_sites`); landing centres carry no `cell_code` yet, so the index link needs the cell set on each landing centre (or sent with the report).
- Thresholds follow Indian standards (CPCB Class B, FSSAI, IDSP); see OH_THRESHOLDS.md. Experts confirm them when each module goes live.
- Photos: submissions take an optional `photo_ref` only; upload storage is not built.
- Volunteer login handle should be a code (e.g. `cit-0001`), not a name.
