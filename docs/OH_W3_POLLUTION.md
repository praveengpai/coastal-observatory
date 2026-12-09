# E10 Pollution and land use (Wave 3, environment pillar)

Page `/oh/pollution` (tabs: Air quality, Solid waste, Water pollution, Land use and mangrove, Ward burden).
Code: `app/ext_oh_w3_pollution.py` (API), `app/onehealth/w3_pollution.py` (rules, pure functions),
`w3_pollution_tables.py`, `w3_pollution_partners.json` (placeholders). Tables: `oh_w3_air`, `oh_w3_waste`,
`oh_w3_event`, `oh_w3_land`. Roles: record = ENV_RECORD + ward; view = ENV_VIEW. `?demo=1` (or the "Show sample
data" box) fills every tab with invented data from code, never written to the database.

## Air quality
Readings: station, date-time, PM2.5, PM10, NO2, SO2, O3 (ug/m3), CO (mg/m3), optional ward. CSV columns:
`station, datetime, pm2.5, pm10, no2, so2, o3, co, ward`. National AQI = highest sub-index, each by linear
interpolation inside the CPCB band (0-50 Good, 51-100 Satisfactory, 101-200 Moderate, 201-300 Poor,
301-400 Very Poor, 401-500 Severe). Concentration band edges (PM2.5 30/60/90/120/250; PM10 50/100/250/350/430;
NO2 40/80/180/280/400; SO2 40/80/380/800/1600; O3 50/100/168/208/748; CO 1/2/10/17/34) are treated as continuous;
the open top band is capped at 500. CPCB asks for 3 pollutants with PM2.5 or PM10: with fewer the AQI is shown
but marked incomplete; with no PM value there is no AQI. Daily AQI uses the day mean of each pollutant.
**Rule:** AQI above 200 on 2 or more consecutive days ending in the last 2 days raises an environment signal
(warning; alert if above 300), one per station. The CAAQMS feed is a disabled stub (`POST /air/fetch`).

## Solid waste
Report: ward, lat/lon, type (plastic, mixed, biomedical, carcass, e-waste), size, near water, burning; status
open or cleared (by LSGI or Haritha Karma Sena, placeholder). Open report points: 1 + type (biomedical 6,
carcass 5, e-waste 2) + size (medium 1, large 2) + near water 3 + burning 3 + older than 14 days 2. Ward score is
the sum: under 4 Normal, 4-9 Watch, 10-17 Warning, 18+ Alert. **Signal:** open biomedical (alert) or carcass
(warning) dump near water, one per report. Ward counts 1-4 are hidden for roles without names.

## Water pollution
Oil spill, sewage outfall, industrial discharge, fish-kill link (id of the fish health record, reference only) and
beach litter survey rows (category, count, metres surveyed, shown per 100 m). Categories: plastic, fishing gear,
foam, rubber, glass/metal, cloth, paper/wood, medical/sanitary, other.

## Land use and mangrove
Yearly percent shares per ward or coastal cell: mangrove, wetland, built-up, agriculture, aquaculture ponds,
water (sum at most 100). Entered or uploaded (`ward_id, year, mangrove, wetland, builtup, agriculture,
aquaculture, water, source`); the satellite product (Sentinel-2 or Bhuvan LULC) is a placeholder. Change table
compares first and last year in percentage points. **Mangrove loss flag:** loss of 2 points or more, or 10% or
more of the starting share.

## Ward burden (0-100)
Air 0-25 (worst AQI in 30 days: Good 0, Satisfactory 5, Moderate 10, Poor 17, Very Poor 22, Severe 25; needs a ward on
the station) + waste 0-30 (ward waste score, capped) + water events 0-20 (last 90 days: oil spill 8, industrial 8,
sewage 5, fish-kill link 4, litter 500+ per 100 m 5, 200+ 3) + land 0-25 (mangrove loss 2.5 per point up to 15,
built-up gain 1 per point up to 10). Normal under 25, Watch 25-49, Warning 50-74, Alert 75+. Missing components
count as 0 and are listed, so a low score can mean no data.
