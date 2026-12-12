# Ward air quality and environment dashboard

Page **/environment** (dashboard link "Ward air & environment", and from the Air quality tab of /oh/pollution).
Module key `env_ward` (environment pillar). It brings together, ward by ward, what the observatory already stores
and what satellites add:

| Feed | Where it comes from | Table |
|---|---|---|
| Air: PM2.5, PM10, NO2, SO2, O3, CO | E10 Pollution module (CAAQMS connector stub, ward sensor CSV) | `oh_w3_air` (needs `ward_id`) |
| Weather: rain, Tmax, Tmin, RH | E6 Ward climate module (IMD, station, CSV) | `w2_climate_obs` |
| Household environment: E. coli, TDS, unsafe garbage, stagnant water, flooding | QR household survey and lab (analysis frame) | existing |
| Open dumps | E10 Pollution module, waste reports | `oh_w3_waste` |
| Satellite values per ward and day | CSV upload on the "Data sources" tab | **`envw_remote`** (new, the only new table) |

No existing table changes. Only ward totals leave the server.

## What the page shows

1. **Headline and cards**: the most important finding; median ward AQI (latest day); ward-days with PM2.5 above
   the national 24-hour limit and above the WHO guideline; wards at Warning/Alert; wards with an air sensor.
2. **Ward map (choropleth)**: wards coloured by any of 14 indicators (environment score, mean or latest AQI in
   CPCB colours, PM2.5, days over the limit, satellite AOD / NO2 / land surface temperature / NDVI, unsafe
   garbage, stagnant water, E. coli, flooding, hot days). Click a ward to open it everywhere.
3. **Ward detail**: AQI dial (CPCB bands), each pollutant's latest day as a share of the national limit with the
   WHO guideline marked, and the four parts of the environment score.
4. **Time series**: daily PM2.5 / PM10 / NO2 / AQI for the ward against the all-ward median, with the national
   and WHO lines; daily rain below it on its own axis.
5. **Heat calendar**: every ward x every day, coloured by AQI category.
6. **Ward comparison**: stacked bars of the environment score by part; **days in each AQI category** per ward.
7. **Small multiples**: PM2.5 in every ward on the same scale.
8. **Satellite check**: weekly ward AOD against ground PM2.5 with Pearson r; a table of satellite values per ward.
9. **Ward table** with CSV download (the accessible view of every chart).

"Show sample data" (`?demo=1`) fills everything with invented, deterministic values for the 16 sample wards
(two wards deliberately have no sensor). Nothing is saved.

## Calculations

* **AQI**: India National AQI (CPCB 2014), reusing `app/onehealth/w3_pollution.py`. A ward's day value is the
  mean of its sensors' day means; AQI is the highest sub-index.
* **Limits**: `standards.air.national` and `standards.air.guideline` in the profile. Kerala: NAAQS 2009 24-hour
  (PM2.5 60, PM10 100, NO2 80, SO2 80 ug/m3; O3 100 and CO 2 mg/m3 are 8-hour values, used on the day mean as a
  screen). Base profile: WHO interim target 1. Guideline: WHO 2021. To be confirmed by experts when in use.
* **Environment score 0-100** (weights in `modules.env_ward.settings.score_weights`): Air 30 (mean AQI category:
  Good 0, Satisfactory 20%, Moderate 40%, Poor 67%, Very Poor 87%, Severe 100%) + Drinking water 25 (0.8 x E. coli
  positive % + 0.2 x high-TDS %) + Drains and waste 25 (35% unsafe garbage share, 35% stagnant water share, 30%
  open-dump hotspot level) + Heat and flooding 20 (60% houses ever flooded, 40% days at or above `hot_day_c`, 10
  days = full). Normal < 25, Watch 25-49, Warning 50-74, Alert >= 75. A part without data counts 0 and is marked
  with *, so a low score can mean little data.
* **Privacy**: ward totals only; a ward with fewer than 5 surveyed houses shows no household rates; ward areas
  are the padded outlines from the risk map (positions rounded to about 110 m), not official boundaries.

## API

| | |
|---|---|
| `GET /api/env/ward-dashboard?days=7..365&ward=&demo=1` | everything above (roles: admin, coordinator, scientist, doctor, mo, dso, medcol, jphn, asha, lab, ward, vet) |
| `GET /api/env/sources` | the satellite, public-system and field lists from the profile |
| `POST /api/env/remote/csv` | `ward_id, date, indicator, value, source` (admin, coordinator, scientist, lab). Indicators: `aod, no2_col, so2_col, co_col, lst_c, ndvi, ndbi, rain_sat_mm, fires, water_frac`. Same ward, day, indicator and source updates the value. |

Satellite values are ward means of the pixels over each ward, prepared outside the app (Google Earth Engine,
QGIS zonal statistics or a MOSDAC/Bhoonidhi download). An automatic fetch is a later step.

## Which data come from India's remote sensing and public systems, and which we collect ourselves

**The short answer.** Satellites see squares of 1 km (best air products) to 25 km (rainfall). An Edavanakkad ward
is roughly 0.3-0.6 km2. So satellites tell us how the panchayat compares with its surroundings and fill the days
between field visits, and they give good ward-level maps of land, green cover, heat and flooding. Ward-to-ward
differences in **air, smoke, drains, waste, drinking water, noise and mosquitoes must be measured on the ground**.

### From satellites

| Topic | Product | Pixel | How often | Ward level? |
|---|---|---|---|---|
| Aerosol (PM2.5 proxy) | ISRO EOS-06 (Oceansat-3) OCM-3 AOD, MOSDAC | 1 km | daily, cloud-free | partly |
| Aerosol | INSAT-3DR / 3DS imager AOD, MOSDAC | 0.1 deg (~10 km) | 30 min, daytime | no |
| Aerosol | NASA MODIS MAIAC AOD | 1 km | daily | partly |
| NO2, SO2, CO, HCHO | ESA Sentinel-5P TROPOMI | 5.5 x 3.5 km | daily | no |
| Land surface temperature | Landsat 8/9 TIRS | 100 m | 8-16 days | yes |
| Land surface temperature | MODIS; INSAT-3DS (MOSDAC) | 1 km; 4 km | daily; 30 min | partly |
| Green cover, built-up, land use | Sentinel-2; Resourcesat LISS-IV (NRSC Bhoonidhi); Bhuvan LULC | 10 m; 5.8 m; 1:50,000 | 5 d; 24 d; multi-year | yes |
| Flood / waterlogging extent | Sentinel-1 SAR; NISAR; NRSC/Bhuvan flood maps | 10-20 m | 6-12 days, through cloud | yes |
| Rainfall | IMD gridded; INSAT IMSRA (MOSDAC); GPM IMERG | 0.25 deg; 0.25 deg; 0.1 deg | daily; 30 min | no |
| Fires / burning | VIIRS (NASA FIRMS), Bhuvan fire | 375 m | twice daily | partly; misses small garbage fires |
| Coast and backwater | OCM-3 chlorophyll / turbidity, INCOIS advisories, Sentinel-3 | 300-360 m | 1-2 days | sea and backwater only |

### From public ground systems

* **CPCB / KSPCB CAAQMS** continuous stations (hourly PM2.5, PM10, gases). Nearest: Kochi (Vyttila; Eloor in the
  industrial belt), roughly 15-25 km away: regional background and a calibration check, not ward data.
* **NAMP manual stations** (KSPCB): twice-weekly PM and gases in Kochi city: long-term trend.
* **IMD**: Kochi observatory, AWS and rain gauges, heat and heavy-rain warnings.
* **INCOIS**: ocean state, high waves, storm surge, tides, fishing-zone and algal bloom advisories.
* **NWMP water quality** (KSPCB/CPCB) for backwaters; **CGWB / State Groundwater** wells for salinity and nitrate.

### We must collect in the field

| What | How | Who | How often |
|---|---|---|---|
| Ward PM2.5 and PM10 | one low-cost sensor per ward (school, anganwadi or health centre), one co-located with a reference monitor for calibration | NIO team, schools, LSGI | continuous |
| Indoor air and cooking fuel | 4-5 survey questions (fuel, kitchen inside or outside, chimney, smoking); indoor PM spot checks in a sample | ASHA and interns | once, then yearly |
| Open burning (garbage, leaves, coconut husk) | geo-tagged photo report; ASHA weekly tick | ASHA, citizens, Haritha Karma Sena | as seen |
| Noise | sound meter or calibrated phone app at junctions, harbour, construction, at night | interns, schools | monthly |
| Drains, stagnant water, dumps, plastic | ward walk with GPS photos (place tag form) | ASHA and intern pair | monthly; weekly in monsoon |
| Drinking water (E. coli, TDS, salinity) | household and source samples (running now) | field teams, NIO lab | each round |
| Mosquito larvae (house, container, Breteau indices) | vector module larval survey | ASHA, JHI | fortnightly |
| Local rain, temperature, humidity | 2-3 rain gauges; 4 temperature/humidity loggers, one indoors in a tin-roof house | schools, NIO | daily |
| Flood depth (tidal and rain) | depth-marker photos at fixed points | ASHA, ward members | during events |
| Odour and smoke (fish processing, drying yards, industry) | event report with time and wind direction | citizens, ward members | as noticed |

### Short field-collection plan (proposal)

1. **January 2027, set-up.** Choose 16 sensor sites (one per ward) and one co-location site; add the cooking-fuel
   and burning questions to the next household survey round; start the monthly ward walk with the existing place
   tag form. Satellite values (AOD, LST, NDVI, flood extent) are prepared monthly and uploaded as CSV.
2. **February-May 2027, dry season.** Two weeks of sensor co-location before the network goes live; weekly
   burning ticks by ASHAs; noise rounds; compare satellite AOD with sensor PM2.5 (the scatter on the page) to
   decide whether the 1 km layer can fill wards and days without a sensor.
3. **June-September 2027, monsoon.** Weekly ward walks for drains and stagnant water, flood-depth photos, larval
   surveys fortnightly; Sentinel-1 flood extent after each heavy-rain event.
4. **Review in October 2027** with experts: confirm limits and score weights, decide on more sensors or a
   reference monitor.

Sensor models, costs and the reference partner (KSPCB or NIO) are to be decided; nothing here is purchased.

## Files

`app/environment/ward_env.py` (pure functions, sample data), `app/environment/tables.py` (`envw_remote`),
`app/ext_env_ward.py` (page and API), `web/env_ward.{html,js,css}`, `tests/test_env_ward.py`, profile keys
`standards.air` and `modules.env_ward` in `profiles/_base.yaml` and `profiles/kerala-coastal/profile.yaml`.
