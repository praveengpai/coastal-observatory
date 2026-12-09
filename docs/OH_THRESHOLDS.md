# One Health alert thresholds (Wave 1)

Values below are the Indian / Kerala standard as of Dec 2026. Experts confirm or fine-tune them when each module goes
live. Rules with no Indian standard keep the earlier proposal and are marked "proposal". Each value lives in the named
constant; change it there and update this table and the module's `docs/OH_*.md`.

| Module | Rule | Threshold | Severity | Source | File:constant |
|---|---|---|---|---|---|
| E1 | Household drinking water E. coli | >= 1 CFU/100 mL | warning | BIS IS 10500:2012: E. coli / thermotolerant coliform not detectable in any 100 mL | env.py:ECOLI_WARNING_CFU |
| E1 | Household drinking water E. coli, high | >= 100 CFU/100 mL | alert | WHO Guidelines for Drinking-water Quality, sanitary risk "high" (>100/100 mL) | env.py:ECOLI_ALERT_CFU |
| E1 | Total coliform detected, no E. coli | >= 1 CFU/100 mL | watch | BIS IS 10500:2012 | env.py:COLIFORM_WATCH_CFU |
| E4 | Vibrio index: SST, salinity, chlorophyll, rain, detection weights; levels 25 / 50 / 75 | see OH_ENV.md | watch / warning / alert | No Indian standard; SST and salinity bands follow published Vibrio ecology, calibrate with CSIR-NIO data (proposal) | env.py:SST_POINTS, SAL_BAND, CHL_POINTS, RAIN_POINTS, DETECT_POINTS, DETECT_FLOOR, LEVEL_MIN |
| E4 | HAB: chlorophyll 5 / 10 / 20 mg/m3; cells 1e3 / 1e4 / 1e5 | as listed | watch / warning / alert | No Indian standard (proposal) | env.py:HAB_CHL, HAB_CELLS |
| E7 | Canal / drain E. coli, above contact benchmark | > 2,500 per 100 mL | watch | CPCB Primary Water Quality Criteria Class B (outdoor bathing), maximum permissible 2500 MPN/100 mL, used as contact benchmark (no Indian class for drains) | pilots.py:CANAL_ECOLI_WATCH |
| E7 | Canal / drain E. coli, 10x benchmark | >= 25,000 per 100 mL | warning | 10 x CPCB Class B maximum | pilots.py:CANAL_ECOLI_WARNING |
| E7 | Pathogen detected (Hep A/E, norovirus, S. Typhi, Leptospira) | any positive | warning | No Indian standard; proposal | pilots.py:PATHOGEN_CODES |
| E8 | Bathing well / pond E. coli | > 500 per 100 mL | watch | CPCB Class B, desirable faecal coliform <= 500 MPN/100 mL | pilots.py:BATHING_ECOLI_WATCH |
| E8 | Bathing well / pond E. coli | > 2,500 per 100 mL | warning | CPCB Class B, maximum permissible 2500 MPN/100 mL | pilots.py:BATHING_ECOLI_WARNING |
| E8 | Free-living amoeba (Naegleria, Acanthamoeba) detected | any positive | alert | Kerala Health Department amoebic meningoencephalitis guidance: any detection in a bathing water body needs action | pilots.py:AMOEBA_CODES |
| E9 | V. cholerae in fish / shellfish | detected | alert | FSSAI Food Products Standards and Food Additives Regulations, microbiological standards for fish and fishery products (2017): V. cholerae O1 and O139 absent in 25 g | pilots.py:evaluate |
| E9 | V. parahaemolyticus / V. vulnificus in fish / shellfish | detected | warning | No fixed FSSAI limit; proposal | pilots.py:VIBRIO_PATHOGENIC |
| H9 | Fisher illness cluster | >= 2 linked reports, same landing centre / coastal cell, within 7 days | warning | IDSP outbreak / cluster definition | pilots.py:H9_CLUSTER_N, H9_CLUSTER_DAYS |
| H9 | Any fisher report while E4 index is warning or alert | any | warning | Proposal | pilots.py:WARN_LEVELS |
| A2 | Unusual animal mortality | >= 3 dead in one report; >= 5 dead in 7 days in one ward | warning | No Indian standard (DAHD asks for any unusual mortality to be reported); proposal | animal.py:MORTALITY_HH_DEAD, MORTALITY_WARD_DEAD, MORTALITY_WARD_DAYS |
| A3 | Vet sentinel weekly syndrome count | > max(3, mean + 2 SD of previous 8 weeks); warning at 2x | watch / warning | Baseline + 2 SD mirrors IDSP trend alerts; minimum 3 is a proposal | animal.py:BASELINE_WEEKS, BASELINE_MIN |
| A3 | Vet-confirmed notifiable disease | avian influenza, anthrax, rabies alert; others warning | alert / warning | Proposal | animal.py:ALERT_DISEASES |
| A4 | Category III bite, no RIG by day 1 | day 1 | warning | National Guidelines for Rabies Prophylaxis (NCDC / NRCP, 2019): RIG as early as possible | zoo.py:RIG_WINDOW_DAYS |
| A4 | Category III bite, still no RIG | day 7 | alert | NRCP 2019: RIG may still be given up to day 7 after the first vaccine dose | zoo.py:RIG_ALERT_DAYS |
| A4 | PEP schedules | intradermal days 0, 3, 7, 28; intramuscular (Essen) days 0, 3, 7, 14, 28 | n/a | NRCP 2019 | zoo.py:PEP_DAYS |
| A4 | PEP dose overdue grace | 2 days | watch | No Indian standard; proposal | zoo.py:PEP_OVERDUE_GRACE |
| A5 | Avian influenza zones | infected 1 km, surveillance 10 km | n/a | DAHD Action Plan for Prevention, Control and Containment of Avian Influenza (revised 2021) | zoo.py:AI_INFECTED_KM, AI_SURVEILLANCE_KM |
| A5 | Unusual poultry mortality, 7 days per ward | >= 10 dead or >= 20% of flock | alert | Plan requires reporting any unusual mortality but fixes no number; proposal | zoo.py:AI_DEAD_N, AI_DEAD_PCT |
| A6 | Leptospirosis reservoir score, season gate | months Jun-Nov | watch (score >= 5) / warning (>= 8) | Kerala Health Department leptospirosis guidance: monsoon and post-flood period | zoo.py:MONSOON_MONTHS |
| A6 | Rain gate outside season | >= 50 mm in 3 days | as above | No Indian standard for the 3-day total; proposal | zoo.py:LEPTO_RAIN_3D_MM |
| A6 | Rain gate, single day | >= 64.5 mm in one day | as above | IMD "heavy rainfall" is 64.5-115.5 mm in 24 h | zoo.py:LEPTO_RAIN_1D_MM |
| X6 | AMR: carbapenem / colistin-resistant E. coli; ESBL rise >= 15 points (n >= 20 per quarter); shared pattern within 90 days | as listed | warning / watch / warning | S/I/R by CLSI breakpoints as used by the ICMR AMR Surveillance Network; AWaRe per WHO 2023; the signal counts are proposals | amr.py:detect_signals, CARBAPENEMS |
| X7 | Agreement expiry | 30 days before valid_until (watch); expired (warning) | watch / warning | No Indian standard; proposal | joint.py:EXPIRY_DAYS |
| X4 | Fusion proximity | 2 km | max input + 1 step | No Indian standard; proposal | joint.py:PROXIMITY_KM |
