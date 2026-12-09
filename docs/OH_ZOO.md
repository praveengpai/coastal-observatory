# One Health animal-side modules: A4, A5, A6, A7, A10

Page `/oh/zoo` (tabs Rabies, Bird flu, Leptospirosis, Fish health, NADRES). Code: `app/onehealth/zoo.py` (rules),
`zoo_tables.py` (tables), `app/ext_oh_zoo.py` (routes, listed in its docstring), `app/brain/modules/oh_zoo.py`.
People appear only by sticker code (`person_id`, `hh_id`); free text containing phone numbers or emails is refused.
Animal events are written to the shared `animal_event` table (kinds dog_bite, animal_bite_other, rabid_suspect,
fish_kill, shrimp_disease, sick_animal); follow-up detail lives in the `oh_zoo_*` tables.

## Tables
`oh_zoo_bite`, `oh_zoo_pep_dose`, `oh_zoo_ai_zone`, `oh_zoo_ai_contact`, `oh_zoo_rodent_survey`, `oh_zoo_fish_kill`,
`oh_zoo_farm` (farms are `oh_facility` kind `aquaculture_farm`), `oh_zoo_nadres`.

## Rules and signals
| Signal | Rule | Severity / pillar |
|---|---|---|
| A4 rabies_rig_missing | WHO category III, no RIG recorded by the day after the bite (warning); still none on day 7 after the bite (alert, NRCP 2019: RIG may be given up to day 7) | warning, then alert / human |
| A4 rabies_animal_suspect | biting animal died, or animal event is rabid_suspect; detail lists all exposure ids | alert / animal |
| A4 rabies_pep_overdue | PEP dose not given more than 2 days after due (2-day grace is a proposal; schedules per NRCP 2019: intradermal days 0, 3, 7, 28; intramuscular Essen days 0, 3, 7, 14, 28); ONE signal per ward per ISO week with the count (the follow-up list `/rabies/followup` has the people) | watch / human |
| A5 avian_mortality | in a ward, 7 days: >= 10 poultry/duck dead, or >= 20% of the at-risk flock (event `n_at_risk`, else poultry holdings of the ward) | alert / animal |
| A5 ai_febrile_contact | any contact on the 10-day watch with fever | alert / human |
| A6 lepto_reservoir | ward score >= 5 watch, >= 8 warning, only in Jun-Nov (Kerala monsoon / post-flood period) or after >= 50 mm rain in 3 days or any single day >= 64.5 mm (IMD "heavy rain") | watch/warning / animal |
| A7 fish_kill | any fish kill report; detail includes the cell's E4 Vibrio index level when `oh_env_vibrio_index` has one | warning / environment |
| A7 farm_disease | notifiable disease suspected (WSSV, AHPND/EMS, EHP, EUS, KHV ...) or mortality >= 30% | watch / animal |
| A10 nadres_forecast | high / very_high forecast this or next month, in a configured district, for a sentinel-relevant disease | watch / animal |

PEP schedules: `id` intradermal day 0/3/7/28 (Kerala / NRCP default for category II and III), `im` day 0/3/7/14/28.
Rules run on every write and on `POST /api/oh/zoo/rules/run` (schedule it daily).

Leptospirosis score (0-14): rodent index 0-3 (trap success >= 10% 3, >= 5% 2, > 0 1; or sighting/burrow count
>= 10 / >= 5 / >= 1), Leptospira-positive rodent in 60 days 3, suggestive cattle/buffalo/dog illness events in 30 days
(jaundice, abortion, red urine ...) 1-3, rain in last 3 days (>= 100 mm 3, >= 50 mm 2, >= 25 mm 1), flood flag
(a water sample with flooded_7d in the ward in 7 days) 2. These weights are a first proposal for experts to confirm. A5 zones follow the DAHD Avian Influenza Action Plan (2021): infected 1 km, surveillance 10 km; the plan fixes no mortality number, so the A5 trigger is a proposal. Full list: OH_THRESHOLDS.md.

AI zones follow the Government of India Action Plan for avian influenza: 1 km infected zone and 10 km surveillance
zone (haversine, surveillance list excludes the infected ring). Only households with a recorded location are placed;
the count of unlocated households with poultry is reported.

## Roles
Record a bite and PEP: admin, asha, jphn, mo, doctor. Biting-animal outcome: those plus vet. Person-level lists and
follow-up: admin, doctor, mo, jphn, asha; vet gets the animal side and counts only. Ward counts 1-4 are suppressed for
roles without names. Zones: admin, coordinator, vet, dso, mo, scientist. NADRES load: admin, coordinator, vet,
scientist, dso. Citizen and lab have no access.

## NADRES (A10)
ICAR-NIVEDI NADRES v2 publishes monthly livestock disease forecasts (district-wise risk by disease; monthly PDF bulletins
and a web portal). No public API was confirmed, so intake is CSV / manual: `templates/csv/oh_zoo_nadres.csv`
(district, month YYYY-MM, disease, risk_level very_high|high|moderate|low|no_risk; "Very High", "medium", "Jan 2026"
are accepted). `POST /nadres/fetch` is a stub, disabled unless `nadres.enabled` and an https `nadres.url` CSV are set in
`partners.json`. Optional `nadres.sentinel_diseases` overrides the default list of vet-sentinel diseases.

## Brain codes
`oh_zoo.bites_cat_i|ii|iii` (ward, monthly, small counts suppressed), `oh_zoo.pep_completion_pct` (ward),
`oh_zoo.rodent_index` (ward), `oh_zoo.nadres_risk` (region = district, 0-4), `oh_zoo.in_ai_zone` (household, text
infected|surveillance).

## Open questions for Dr Pai
Confirm NADRES districts and whether a data feed exists; the vet-sentinel disease list; leptospirosis weights and
thresholds; whether vet partners may see exposure counts at ward level; farm codes (register with `/farms/register`).
