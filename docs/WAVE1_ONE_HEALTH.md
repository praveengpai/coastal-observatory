# Wave 1 One Health modules

Wave 1 of the Kerala Coastal One Health Observatory master plan (Dec 2026 to Dec 2027): NIO and coastal water
science, animal health, and the joint One Health core, built on the existing database and architecture.
Nothing existing was replaced. New modules are `app/ext_oh_*.py` files (auto-registered) with their tables in
`app/onehealth/*_tables.py` (created by `init_db`; new tables only, no changes to existing tables).

## Modules and pages

| Code | Module | Page | Doc |
| --- | --- | --- | --- |
| X2 | Data model extended to animals and the coast: `oh_site`, `oh_facility`, `animal_holding`, `animal_event`, `oh_signal`; Brain entity types `animal_holding`, `coastal_cell`, `facility`, `catchment` | `/oh` | this file |
| E1 | Automatic intake of NIO household water results (partner push with API key, API poller, drop folder) into the existing `water_sample` / `lab_result` | `/oh/env` | OH_ENV.md |
| E3 | Coastal and backwater observations (NIO stations, satellite stub) | `/oh/env` | OH_ENV.md |
| E4 | Daily Vibrio and harmful algal bloom index per coastal cell | `/oh/env` | OH_ENV.md |
| E7 E8 E9 | Pilots: canals and drains, bathing wells and ponds (amoeba screen), Vibrio in fish and shellfish at landing centres | `/oh/pilots` | OH_PILOTS.md |
| X9 | Citizen science: pseudonymous volunteers, own submissions, scientist QC | `/oh/citizen` | OH_PILOTS.md |
| H9 | Fishers' Vibrio-type illness linked to the E4 index | `/oh/fishers` | OH_PILOTS.md |
| X6 | One Health AMR: WHO Tricycle ESBL E. coli in water, poultry and people, antibiotic use, annual report | `/oh/amr` | OH_AMR.md |
| A1 A2 A3 | Household animal census, animal events (incl. existing One Health report form), vet sentinel weekly portal | `/oh/animal`, `/oh/vet` | OH_ANIMAL.md |
| A4 A5 A6 A7 A10 | Rabies and dog bite, avian influenza watch, leptospirosis reservoirs, fish kills and aquaculture, NADRES forecasts | `/oh/zoo` | OH_ZOO.md |
| X3 X4 X7 | One Health Event Desk, signal fusion + joint risk assessment + monthly joint review (DSO, vet, NIO), governance register (data-sharing agreements, MoU, SOP, ethics) | `/oh/desk`, `/oh/review`, `/oh/gov` | OH_JOINT.md |

## How the pieces join

Every module raises signals into one inbox (`oh_signal`) with `app.onehealth.common.raise_signal()`, deduplicated by
module and key. The Event Desk triages them; fusion (`joint.fuse`) creates a cross-pillar X4 signal when two pillars
signal in the same ward, coastal cell or within 2 km; joint-flagged events and open risk assessments make the monthly
review agenda.

## Roles

New roles: `vet` (partner veterinarian; lands on `/oh/animal`) and `citizen` (citizen-science volunteer; lands on
`/oh/citizen`, sees only own submissions, no Brain access). Names and phones stay in the `*_pii` tables; roles without
names see ward counts with 1-4 hidden.

## Scheduling

`python -m tools.jobs onehealth` runs NIO polling and drop folder, the daily index, report-to-animal-event ingest,
animal and AMR rules, fusion and agreement expiry. The hourly `rules` job also runs it, so docker-compose needs no change.

## Placeholders to confirm (app/onehealth/partners.json)

Edit the JSON, no code change needed; pages show a "To be confirmed" badge until `placeholder` is false.

- Named vet partner hospital (code, name, report day).
- Dr Anas's sites: coastal stations and cells, canal, bathing and landing-centre pilot sites (landing centres also need
  a `cell` so fisher illness links to the index).
- NIO test list and units, results API URL/format (token by environment variable only), drop-file layout.
- NADRES districts and feed; satellite product for E3.
- Thresholds and index weights (module constants, documented in each doc) are starting proposals for calibration.

## UI

All pages use `web/oh/tokens.css` (design brief colours, risk scale, badges) and `web/oh/oh.js` (headline, cards,
map, trend, table with CSV, URL-carried filters). Restyling is one file. When the new shell from the design brief is
built, these pages move into it unchanged.
