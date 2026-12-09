# A9 Wildlife and biodiversity interface (Wave 3)

Page: `/oh/wildlife` (add `?demo=1` or tick "Show sample data" for invented sample data; no database writes).
Tabs: mortality and sick animals, marine strandings, migratory bird counts, bat roost watch, mangrove and habitat sites, Darwin Core export.

## Rules that raise Event Desk signals (source module A9, pillar animal)
- Five or more dead wild birds or migratory waterbirds within 2 km (same ward or site name if no coordinates) in 7 days: signal `wild_bird_cluster`, warning (alert at 20 or more), named "High pathogenicity avian influenza" (WOAH). A confirmed case is handled in A5.
- Any bat report with dead bats or a human-bat contact, or a roost visit with dead bats or human contact: signal `bat_event` (Nipah awareness; warning for contact or 5+ dead, otherwise watch).
Signals are deduplicated per place and carry no names or phones.

## Endpoints (`/api/oh/w3/wildlife/`)
`meta`, `summary`, `reports`, `strandings`, `birds`, `birds/trend`, `roosts`, `habitats` (GET list, POST record; all GET accept `days` and `demo=1`), `darwincore.csv`.
Record: admin, coordinator, vet, scientist, surveyor, citizen (citizens see only their own rows). Habitat register: admin, coordinator, vet, scientist. View: ANIMAL_VIEW plus scientist. Darwin Core export: not citizens. Ward counts of 1-4 are hidden for roles without names.
Note: `security.py` limits the surveyor role to a fixed route list, so surveyors cannot reach these routes until that list is extended.

## Stranding condition codes
1 alive, 2 fresh dead, 3 moderate decomposition, 4 advanced decomposition, 5 mummified or skeletal.

## Darwin Core export
Columns: occurrenceID (`oh-w3-wild:<kind>:<id>`), basisOfRecord (HumanObservation), eventDate, scientificName, taxonRank, vernacularName, kingdom, individualCount, occurrenceStatus, decimalLatitude/Longitude, geodeticDatum, coordinateUncertaintyInMeters, countryCode, stateProvince, locality, recordedBy (reporter role only), datasetName, dataGeneralizations, occurrenceRemarks. A higher taxon is used when no scientific name was given. Bat roost coordinates are rounded to 0.01 degree. Cells starting with = + - @ are prefixed with an apostrophe.

## Tables
`oh_w3_wild_report`, `oh_w3_stranding`, `oh_w3_bird_count`, `oh_w3_roost_obs`, `oh_w3_habitat`.

## Placeholders (`app/onehealth/w3_wildlife_partners.json`, `"placeholder": true`)
Three Vembanad wetland sites, two bat roosts, two mangrove sites, agencies FD (Kerala Forest Department), CMFRI, AHD, and two disabled connector stubs (GBIF publisher, Asian Waterbird Census upload; token only by environment variable).
