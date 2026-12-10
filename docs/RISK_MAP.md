# Risk map

The risk map puts every geo-tagged record on one map: household GPS points from the QR survey, water samples and
their lab status, ward risk, illness clusters, project sites, One Health places, shared water sources and camps.
It sits at the top of the **Master dashboard** and full screen at **/map** (link "Risk map" in the dashboard bar).

No database change. It reads the analysis frame (`app/analysis/dataset.py`, the same one behind `/analysis`), so the
map, the ward scorecard and the analysis page always agree, and it takes the same filters (`ward`, `from`, `to`,
`source`, ... and `demo=1` for the invented sample dataset).

## Files

| File | What |
|---|---|
| `app/analysis/geomap.py` | layers, privacy tiers, clusters, insights (pure functions, no DB) |
| `app/ext_geo_map.py` | `GET /api/geo/map`, `GET /map`; role → privacy tier; context layers from `site`, `oh_site`, `water_source`, `camp` |
| `web/riskmap.js`, `web/riskmap.css` | the map component (used by `web/app.js` and `web/map.js`) |
| `web/vendor/leaflet/` | Leaflet 1.9.4, self-hosted (BSD-2-Clause), so the CSP stays `script-src 'self'` |
| `tests/test_geo_map.py` | tiers, suppression, jitter, layers, CSP |

## What it shows

* **Houses**, coloured by: household risk level, any illness / fever / diarrhoea (past 2 weeks), water sample status
  (not sampled → awaiting lab → WHO E. coli class once results are entered), number of exposures, or one exposure
  (septic tank < 10 m, septic flooding, house flooding, stagnant water, unprotected well, tank never cleaned,
  garbage dumped, open defecation, unacceptable water, untreated drinking water).
* **Ward areas**: padded outline of each ward's surveyed houses (not official boundaries), shaded by the ward
  scorecard level. Click a ward (or its row in the table) for illness, fever, E. coli, septic, flooding, samples
  awaiting lab and the three most common exposures.
* **Clusters**: Getis-Ord Gi* hot and cold spots on 250 m cells for the chosen outcome (illness, fever, diarrhoea,
  E. coli, contamination, an exposure, or any exposure), with global Moran's I.
* **Sites & camps**: project sites (coloured by the dashboard's site layer), One Health places (dashed = placeholder
  location), shared water sources, health camps (drawn at the centre of their ward).
* **What the map shows**: plain-language findings, most important first: highest-risk ward, wards at Warning/Alert,
  illness and fever counts, clustering result, the exposure most linked with illness (crude odds ratio, Fisher
  p < 0.10), well-water houses with a septic tank under 10 m (chlorination priority), samples waiting for the lab,
  and whether ill households sit closer to E. coli-positive samples than well households.

Household and ward score = 35% E. coli detected + 20% high-risk water + 25% illness + 10% septic < 10 m + 10%
flooding, over the answers available (same weights as `/analysis` Wards). Normal < 20, Watch 20–39, Warning 40–59,
Alert ≥ 60.

## Privacy

| Tier | Roles | Household points |
|---|---|---|
| exact | admin, coordinator, doctor, mo, medcol, jphn, asha | GPS position and household code (link to the staff household page). Never names or phones. |
| jitter | scientist, dso, lab | moved 100–300 m in a fixed random direction (HMAC of the household code with `OBS_SECRET_KEY`, so reloading cannot average it away); no codes, no CFU/TDS values; week instead of date |
| aggregate | ward | none; ward areas and cells only; any area with fewer than 5 households shows no rates |

`view=jitter|aggregate` lets a user present a coarser view (e.g. on a projector); nobody can ask for a finer one.
Ward outlines are built from positions rounded to 3 decimals (about 110 m) and padded 120 m, so an edge never sits
on a house.

## Background map

`geography.basemap` in the deployment profile (default OpenStreetMap tiles). The tile host is added to the CSP
`img-src` automatically; only the map area is requested from the tile server, never any data. Set
`geography.basemap.tiles: null` for no background map (fully offline). Users can also switch it off with the
"Background map" box.
