# Data dictionary

Generated from the ODK forms in `forms/dist`. Field names here are the column names in exports and the keys stored in the database. Do not rename a field once data has been collected.

## obs_camp_registration

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `camp_gps` | start-geopoint |  |  |  |
| `camp_site` | select_one_from_file sites.csv | Site |  |  |
| `role` | select_one reg_role | Your role today |  |  |
| `site_type` | calculate |  |  | instance('sites')/root/item[name=${camp_site}]/site_type |
| `camp_id` | calculate |  |  | concat(${camp_site}, '-', format-date(today(), '%Y%m%d')) |
| `persons` | csv-external |  |  |  |
| `consent_research` | select_one yes_no | May we use this information, without names, for the water and health study? Care is the same whether or not you agree. |  |  |
| `pid_method` | select_one id_method | Person ID: scan or type? |  |  |
| `pid_scan` | barcode | Scan the person ID sticker on the health card | ${pid_method}='scan' |  |
| `pid_type` | text | Type the person ID | ${pid_method}='type' |  |
| `person_id` | calculate |  |  | if(${pid_method}='scan', ${pid_scan}, ${pid_type}) |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `name` | text | Name |  |  |
| `age` | integer | Age (years) |  |  |
| `sex` | select_one sex | Sex |  |  |
| `phone` | text | Phone number (for results) |  |  |
| `resident` | select_one yes_no | Does this person live here permanently? |  |  |
| `home_address` | text | Home address |  |  |
| `home_lsg` | text | Panchayat / municipality / ward |  |  |
| `stay` | select_one stay | How long staying here? |  |  |
| `first_member` | select_one yes_no | Is this the first person from this household registered at this camp? | ${consent_research}='yes' and ${resident}='yes' |  |
| `hh_size` | integer | Number of people living in this house |  |  |
| `hh_n60` | integer | How many are aged 60 or above? |  |  |
| `hh_n5` | integer | How many children under 5? |  |  |
| `water_drink` | select_one water_src | Main source of drinking water |  |  |
| `cook_same` | select_one yes_no | Same water used for cooking? |  |  |
| `water_cook` | select_one water_src | Water for cooking | ${cook_same}='no' |  |
| `treat` | select_multiple treat | How is drinking water treated? |  |  |
| `storage` | select_one storage | How is drinking water stored? |  |  |
| `salty` | select_one freq3 | Does your well or tap water ever taste salty? |  |  |
| `salty_season` | select_multiple season | In which season? | ${salty}!='never' |  |
| `toilet` | select_one toilet | Type of toilet |  |  |
| `septic_dist` | select_one dist | Distance from septic tank or pit to the well | selected(${water_drink}, 'own_well') or selected(${water_drink}, 'shared_well') |  |
| `flood` | select_one yes_no | In the past 12 months, did water enter the house or compound? |  |  |
| `flood_times` | integer | How many times? | ${flood}='yes' |  |
| `animals` | select_multiple animals | Animals or birds kept at home |  |  |
| `rats` | select_one freq3 | Do you see rats around the house or water storage? |  |  |
| `sump_mgr` | select_one sump_mgr | Who manages the sump and tank? |  |  |
| `tank_clean` | select_one last_clean | When was the tank last cleaned? |  |  |
| `bottle` | select_one yes_no | Did they bring a bottle of their drinking water? |  |  |
| `tds` | integer | TDS meter reading (mg/L) | ${bottle}='yes' |  |
| `occupation` | select_one occ | Main occupation | ${age} >= 15 |  |
| `wade` | select_one yes_no | In the past month, walked through flood or canal water? |  |  |
| `sx` | select_multiple sx | In the past 2 weeks, any of these? |  |  |
| `sx_days` | integer | Days unwell | count-selected(${sx}) > 0 and not(selected(${sx}, 'none')) |  |
| `sx_care` | select_one sx_care | Treatment taken | count-selected(${sx}) > 0 and not(selected(${sx}, 'none')) |  |
| `sx_missed` | select_one yes_no | Missed work or school? | count-selected(${sx}) > 0 and not(selected(${sx}, 'none')) |  |
| `conditions` | select_multiple cond | Known illnesses |  |  |
| `meds` | text | Medicines taken now | not(selected(${conditions}, 'none')) |  |
| `tobacco` | select_one tob | Tobacco, paan or areca use | ${age} >= 12 |  |
| `contact_ok` | select_one yes_no | May we phone you with your results? | string-length(${phone}) > 0 |  |

## obs_camp_station

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `camp_gps` | start-geopoint |  |  |  |
| `camp_site` | select_one_from_file sites.csv | Site |  |  |
| `role` | select_one station | Your station today |  |  |
| `site_type` | calculate |  |  | instance('sites')/root/item[name=${camp_site}]/site_type |
| `camp_id` | calculate |  |  | concat(${camp_site}, '-', format-date(today(), '%Y%m%d')) |
| `pid_method` | select_one id_method | Person ID: scan or type? |  |  |
| `pid_scan` | barcode | Scan the person ID sticker on the health card | ${pid_method}='scan' |  |
| `pid_type` | text | Type the person ID | ${pid_method}='type' |  |
| `person_id` | calculate |  |  | if(${pid_method}='scan', ${pid_scan}, ${pid_type}) |
| `age` | integer | Age, from the health card |  |  |
| `bp1_sys` | integer | 1st reading: systolic (upper) |  |  |
| `bp1_dia` | integer | 1st reading: diastolic (lower) |  |  |
| `bp2_sys` | integer | 2nd reading after 5 minutes: systolic |  |  |
| `bp2_dia` | integer | 2nd reading: diastolic |  |  |
| `sbp` | calculate |  |  | round((${bp1_sys} + ${bp2_sys}) div 2, 0) |
| `dbp` | calculate |  |  | round((${bp1_dia} + ${bp2_dia}) div 2, 0) |
| `glucose` | integer | Capillary glucose (mg/dL) |  |  |
| `glu_type` | select_one glu_type | Fasting or random? |  |  |
| `height` | decimal | Height (cm) |  |  |
| `weight` | decimal | Weight (kg) |  |  |
| `bmi` | calculate |  |  | round(${weight} div ((${height} div 100) * (${height} div 100)), 1) |
| `urine_done` | select_one yes_no | Urine test done? |  |  |
| `u_protein` | select_one dip | Protein | ${urine_done}='yes' |  |
| `u_glucose` | select_one dip | Glucose | ${urine_done}='yes' |  |
| `u_blood` | select_one dip | Blood | ${urine_done}='yes' |  |
| `u_leuk` | select_one dip | Leukocytes | ${urine_done}='yes' |  |
| `u_nitrite` | select_one posneg | Nitrite | ${urine_done}='yes' |  |
| `u_sg` | decimal | Specific gravity | ${urine_done}='yes' |  |
| `spo2` | integer | SpO2 (%) |  |  |
| `pulse` | integer | Pulse (per minute) |  |  |
| `hb` | decimal | Haemoglobin (g/dL), if a meter is available |  |  |
| `eye_far` | select_one yes_no | Difficulty seeing far? |  |  |
| `eye_near` | select_one yes_no | Difficulty seeing near or reading? |  |  |
| `glasses` | select_one yes_no | Uses glasses now? |  |  |
| `last_eye` | select_one last_check | Last eye check |  |  |
| `dm_known` | select_one yes_no | Diabetic? (from the card) |  |  |
| `glucose_card` | integer | Blood sugar on the card (mg/dL), if done |  |  |
| `dm_years` | integer | Years since diabetes was diagnosed | ${dm_known}='yes' |  |
| `retina_ever` | select_one yes_no | Retina ever checked? | ${dm_known}='yes' |  |
| `eye_water` | select_one yes_no | Red or sticky eyes after flood or canal water? |  |  |
| `va_r` | select_one va | Distance vision, right eye |  |  |
| `va_l` | select_one va | Distance vision, left eye |  |  |
| `pinhole_better` | select_one yes_no | Improves with pinhole? | ${va_r}!='6_6' or ${va_l}!='6_6' |  |
| `near_ok` | select_one yes_no | Near vision normal (N6 at 40 cm)? | ${age} >= 40 |  |
| `readers_given` | select_one yes_no | Reading glasses given? | ${near_ok}='no' |  |
| `cataract` | select_one sides | Cataract | ${age} >= 40 |  |
| `fundus_needed` | calculate |  |  | if(${dm_known}='yes' or ${glucose_card} >= 200, 'yes', 'no') |
| `fundus_done` | select_one yes_no | Fundus photo taken? |  |  |
| `fundus_img` | text | Image ID in the camera app | ${fundus_done}='yes' |  |
| `dr_r` | select_one dr | DR grade, right eye | ${fundus_done}='yes' |  |
| `dr_l` | select_one dr | DR grade, left eye | ${fundus_done}='yes' |  |
| `dme` | select_one yes_no | Macular oedema suspected? | ${fundus_done}='yes' |  |
| `iop_r` | decimal | Eye pressure right (mmHg), if measured | ${age} >= 40 |  |
| `iop_l` | decimal | Eye pressure left (mmHg), if measured | ${age} >= 40 |  |
| `eye_referral` | select_one eye_ref | Eye referral |  |  |
| `oral_sx` | select_multiple oral_sx | Any of these now? |  |  |
| `brush` | select_one brush | How often do you brush? | ${age} >= 5 |  |
| `last_dental` | select_one last_check | Last dental visit |  |  |
| `tob_d` | select_one tob | Tobacco, paan or areca use | ${age} >= 12 |  |
| `caries_n` | integer | Number of decayed teeth |  |  |
| `missing_n` | integer | Number of missing teeth |  |  |
| `gum` | select_one sev4 | Gum disease |  |  |
| `hygiene` | select_one hyg | Oral hygiene |  |  |
| `lesion` | select_one lesion | Suspicious oral lesion | ${age} >= 30 or ${tob_d}='current' |  |
| `fluorosis` | select_one dean | Dental fluorosis (Dean's index) | ${age} >= 8 and ${age} <= 15 |  |
| `dent_referral` | select_one dent_ref | Dental referral |  |  |
| `alone` | select_one yes_no | Lives alone? |  |  |
| `carer` | select_one yes_no | Someone available to help when needed? |  |  |
| `evac` | select_one yes_no | Would need help to leave home in a flood? |  |  |
| `heat_sx` | select_one yes_no | Felt dizzy or very tired on hot days this year? |  |  |
| `falls` | integer | Falls in the past 12 months |  |  |
| `cfs` | select_one cfs | Clinical Frailty Scale |  |  |
| `mc_words` | select_one n0to3 | Words recalled |  |  |
| `mc_clock` | select_one yes_no | Clock drawn correctly? |  |  |
| `minicog_score` | calculate |  |  | number(${mc_words}) + if(${mc_clock}='yes', 2, 0) |
| `whisper_r` | select_one passfail | Right ear |  |  |
| `whisper_l` | select_one passfail | Left ear |  |  |
| `phq1` | select_one phq | In the past 2 weeks: little interest or pleasure in doing things? |  |  |
| `phq2` | select_one phq | Feeling down, depressed or hopeless? |  |  |
| `phq2_score` | calculate |  |  | number(${phq1}) + number(${phq2}) |
| `grip` | decimal | Grip strength, best hand (kg), if a dynamometer is available |  |  |
| `dx` | select_multiple dx | Diagnosis |  |  |
| `dx_other` | text | Other diagnosis | selected(${dx}, 'other') |  |
| `doc_notes` | text | Notes and treatment |  |  |
| `doc_referral` | select_one doc_ref | Referral |  |  |
| `ref_reason` | text | Reason for referral | ${doc_referral}!='none' |  |
| `followup` | select_one yes_no | Follow-up needed by ASHA? |  |  |

## obs_household_survey

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `entry_mode` | select_one entry_mode | How are you entering this visit? |  |  |
| `form_scope` | select_one form_scope | What is being collected? |  |  |
| `collected_on` | date | Date the paper form was filled | ${entry_mode}='office' |  |
| `collector` | text | Collector (who filled the paper form) | ${entry_mode}='office' |  |
| `hh_method` | select_one id_method | Household code: scan or type? | ${entry_mode}='on_site' |  |
| `hh_scan` | barcode | Scan the household QR sticker | ${entry_mode}='on_site' and ${hh_method}='scan' |  |
| `hh_typed` | text | Type the household code | ${entry_mode}='office' or ${hh_method}='type' |  |
| `hh_code` | calculate |  |  | if(starts-with(translate(substring-before(concat(if(contains(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'KL'), translate(translate(substring-before(concat(if(contains(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', ''), translate(substring-before(concat(if(contains(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${entry_mode}='on_site' and ${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) |
| `loc` | geopoint | Location of the house (stand at the front door) | ${entry_mode}='on_site' |  |
| `loc_accuracy_m` | calculate |  | ${entry_mode}='on_site' | if(${loc}='', '', selected-at(${loc}, 3)) |
| `sticker_status` | select_one sticker | Where is the QR sticker? | ${entry_mode}='on_site' |  |
| `head_name` | text | Name of the head of the household |  |  |
| `phone` | text | Phone number (for results) |  |  |
| `wa_opt` | select_one wa_opt | WhatsApp number (to receive the one-time code) |  |  |
| `whatsapp` | text | WhatsApp number | ${wa_opt}='other' |  |
| `house_name` | text | House name or number |  |  |
| `landmark` | text | Landmark |  |  |
| `flat_no` | text | Flat or door number (if in a building) |  |  |
| `premises_id` | text | Building or complex ID (same for all flats in one building) |  |  |
| `consent` | select_one yes_no | May we ask a few questions about the household's health and water, and use the answers without names for the study? Care and water testing are the same whether or not you agree. |  |  |
| `sample_taken` | select_one yes_no | Was a water sample taken at this visit? |  |  |
| `bottles` | begin_repeat | Water-sample bottles | ${sample_taken}='yes' |  |
| `bottle_method` | select_one id_method | Bottle label: scan or type? |  |  |
| `bottle_scan` | barcode | Scan the bottle barcode | ${bottle_method}='scan' |  |
| `bottle_typed` | text | Type the bottle label | ${bottle_method}='type' |  |
| `bottle_code` | calculate |  |  | if(starts-with(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'WS'), translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), translate(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', '')) |
| `scope` | select_one scope | Whose water is in this bottle? |  |  |
| `source_kind` | select_one source_kind | Kind of water source |  |  |
| `bottles` | end_repeat |  |  |  |
| `nio_record_ref` | text | NIO app record number (if known) | ${sample_taken}='yes' |  |
| `members_total` | integer | Number of people living in this house | ${consent}='yes' |  |
| `n_under5` | integer | How many are under 5 years? | ${consent}='yes' |  |
| `n_over60` | integer | How many are 60 years or above? | ${consent}='yes' |  |
| `households_sharing` | integer | How many households share the main drinking-water source? | ${consent}='yes' |  |
| `sampled_source_kind` | select_one source_kind | Main source of drinking water | ${consent}='yes' |  |
| `ill_2wk` | select_one yes_no | Has anyone in the house been ill with diarrhoea, vomiting, fever or jaundice in the past 2 weeks? | ${consent}='yes' |  |
| `ill_count` | integer | How many people were ill? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `ill_symptoms` | select_multiple symptom | What illness? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `workdays_lost` | integer | Workdays lost because of illness (all people together) | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `schooldays_lost` | integer | School days lost because of illness (all children together) | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `adults_home` | integer | Adults at home (no.) |  |  |
| `children_home` | integer | Children at home (no.) |  |  |
| `children_u10` | integer | Children <10 yrs (no.) |  |  |
| `grandparents` | select_one yes_no | Have any grandparents ? |  |  |
| `safe_water_access` | select_one yes_no | Accessibility to safe drinking water |  |  |
| `drinking_source` | select_multiple n_drinking_source | Source of drinking water |  |  |
| `drinking_source_other` | text | Other drinking-water source: which? | selected(${drinking_source}, 'other') |  |
| `well_protected` | select_one n_well_protected | Is the well protected (wall raised around the top, lined inside, and covered)? | selected(${drinking_source}, 'open_well') or selected(${drinking_source}, 'public_well') |  |
| `other_water_source` | select_multiple n_other_water_source | Source of water (other household activities) |  |  |
| `water_sufficient` | select_one n_water_sufficient | Is water available in sufficient quantity from main source ? |  |  |
| `supply_hours` | select_one n_supply_hours | How many hours/day is water supplied (avg.) ? |  |  |
| `water_storage` | select_multiple n_water_storage | Storing of water |  |  |
| `tank_cleaning` | select_one n_tank_cleaning | Do you chlorinate or clean your storage tanks/wells ? | not(selected(${water_storage}, 'no_storage')) or selected(${drinking_source}, 'open_well') or selected(${other_water_source}, 'open_well') |  |
| `test_frequency` | select_one n_test_frequency | Frequency of water quality test |  |  |
| `test_type` | select_multiple n_test_type | Type of test done | ${test_frequency}!='never_tested' |  |
| `drinking_treatment` | select_multiple n_drinking_treatment | Procedure before drinking water |  |  |
| `water_acceptable` | select_one n_water_acceptable | Is the water supplied usually acceptable ? |  |  |
| `water_problem_other` | text | If other, specify | ${water_acceptable}!='yes' |  |
| `problem_frequency` | select_one n_problem_frequency | How often do you encounter such problems in the water ? |  |  |
| `open_defecation` | select_one n_open_defecation | Do you practice open defecation ? |  |  |
| `od_distance` | select_one n_od_distance | If yes, how far from any water source ? | ${open_defecation}!='no' |  |
| `od_frequency` | select_one n_od_frequency | Frequency of open defecation ? | ${open_defecation}!='no' |  |
| `has_toilet` | select_one yes_no | Have toilets at your home ? |  |  |
| `toilet_shared` | select_one yes_no | Is the toilet shared with other households? | ${has_toilet}='yes' |  |
| `toilet_count` | integer | Toilets at home (no.) | ${has_toilet}='yes' |  |
| `toilet_location` | select_multiple n_toilet_location | Where are the toilets situated ? | ${has_toilet}='yes' |  |
| `toilet_cleaning` | select_one n_toilet_cleaning | Frequency of toilet cleaning | ${has_toilet}='yes' |  |
| `toilet_disinfectant` | select_one yes_no | Usage of disinfectant in toilet ? | ${has_toilet}='yes' |  |
| `child_stools` | select_one n_child_stools | Dispose of child stools ? | ${children_u10} > 0 |  |
| `child_stools_other` | text | If other, specify | ${child_stools}='others' |  |
| `septic_type` | select_one n_septic_type | Type of septic tank | ${has_toilet}='yes' |  |
| `septic_make` | select_one n_septic_make | Make of septic tank | ${has_toilet}='yes' and ${septic_type}!='none' and ${septic_type}!='sewer' |  |
| `septic_distance` | select_one n_septic_distance | Distance between septic tank & water source | ${has_toilet}='yes' and ${septic_type}!='none' and ${septic_type}!='sewer' |  |
| `house_flooded` | select_one n_house_flooded | Does your house/compound get flooded ? |  |  |
| `septic_flooded` | select_one n_septic_flooded | Does your septic tank get flooded ? | ${has_toilet}='yes' and ${septic_type}!='none' and ${septic_type}!='sewer' |  |
| `septic_emptying` | select_one n_septic_emptying | Frequency of emptying your septic tank | ${has_toilet}='yes' and ${septic_type}!='none' and ${septic_type}!='sewer' |  |
| `garbage` | select_one n_garbage | Disposal of household garbage |  |  |
| `nonbio_waste` | select_one n_nonbio_waste | Disposal of non-biodegradable wastes |  |  |
| `grey_water` | select_multiple n_grey_water | Dispose of the water (used for cooking, laundry, and bathing) |  |  |
| `handwash_soap` | select_one yes_no | Do you wash hands with soap after going to toilet ? |  |  |
| `handwash_obs` | select_one n_handwash_obs | Ask to see where household members usually wash their hands. What is there? |  |  |
| `stagnant_water` | select_one n_stagnant_water | Is there stagnant water in the compound/farm near to house ? |  |  |
| `mosquito_control` | select_multiple n_mosquito_control | Do you follow any method to prevent mosquito growth ? |  |  |
| `mosquito_other` | text | If other, specify | selected(${mosquito_control}, 'other') |  |
| `disease_incidence` | select_one n_disease_incidence | Incidence of Cholera/ADD/Water borne diseases with following symptoms (Vomiting,Diarrhea,fever) |  |  |
| `disease_treatment` | select_one n_disease_treatment | Did you treat for the disease yourself or by consulting a doctor ? | ${disease_incidence}!='never' |  |
| `disease_age_groups` | select_multiple n_disease_age_groups | Age group highly affected | ${disease_incidence}!='never' |  |
| `days_lost` | select_one n_days_lost | Working days lost in a year | ${disease_incidence}!='never' |  |

## obs_household_visit

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `camp_gps` | start-geopoint |  |  |  |
| `camp_site` | select_one_from_file sites.csv | Site |  |  |
| `role` | select_one field_role | Your role today |  |  |
| `site_type` | calculate |  |  | instance('sites')/root/item[name=${camp_site}]/site_type |
| `camp_id` | calculate |  |  | concat(${camp_site}, '-', format-date(today(), '%Y%m%d')) |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `reason` | select_multiple visit_reason | Reason for this visit |  |  |
| `anyone_ill` | select_one yes_no | Was anyone in the house ill in the past 2 weeks? |  |  |
| `n_diarrhoea` | integer | People with loose stools 3+ times a day | ${anyone_ill}='yes' |  |
| `n_diarrhoea_u5` | integer | Of these, children under 5 | ${anyone_ill}='yes' and ${n_diarrhoea} > 0 |  |
| `n_fever` | integer | People with fever | ${anyone_ill}='yes' |  |
| `n_jaundice` | integer | People with yellow eyes | ${anyone_ill}='yes' |  |
| `n_skin` | integer | Skin rash or boils | ${anyone_ill}='yes' |  |
| `n_eye` | integer | Red or sticky eyes | ${anyone_ill}='yes' |  |
| `n_wound` | integer | Wound infected after water contact | ${anyone_ill}='yes' |  |
| `n_heat` | integer | Elders 60+ dizzy or exhausted in the heat | ${anyone_ill}='yes' |  |
| `n_hosp` | integer | Admitted to hospital | ${anyone_ill}='yes' |  |
| `ref_person` | text | Person ID on the health card |  |  |
| `ref_status` | select_one ref_status | Did they go to the referral? |  |  |
| `ref_barrier` | select_multiple barrier | What stopped them? | ${ref_status}='not_yet' or ${ref_status}='refused' |  |
| `eld_checked` | integer | Elders 60+ checked in this house |  |  |
| `eld_meds` | select_one yes_no | Medicines for at least 5 days at home? |  |  |
| `eld_phone` | select_one yes_no | A charged phone with the ASHA's number? |  |  |
| `eld_evac` | select_one yes_no | Needs help to move out if water rises? |  |  |
| `eld_water` | select_one yes_no | Drinking enough water, has shade or a fan? |  |  |
| `advice` | select_multiple advice | Advice or results given today |  |  |
| `chlorine_given` | integer | Chlorine tablets given | selected(${advice}, 'chlorinate') |  |
| `notes` | text | Notes |  |  |

## obs_idsp_s

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `gps` | start-geopoint |  |  |  |
| `persons` | csv-external |  |  |  |
| `role` | select_one idsp_role | You are reporting as |  |  |
| `report_type` | select_one report_type | What are you reporting? |  |  |
| `nil_site` | select_one_from_file sites.csv | Your area |  |  |
| `nil_week` | select_one nil_week | For which week? |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `camp_site` | calculate |  |  | substring-before(${hh_id}, '-') |
| `n_members` | calculate |  |  | count(instance('persons')/root/item[hh_id = ${hh_id}]) |
| `consent_named` | select_one yes_no | Does the family agree to share this report, with the person's name, with the health team (ASHA and doctor)? |  |  |
| `in_list` | select_one in_list | Is the person on this household's list? | ${n_members} > 0 |  |
| `person` | select_one_from_file persons.csv | Choose the person | ${n_members} > 0 and ${in_list}='yes' |  |
| `in_list_eff` | calculate |  |  | if(${n_members} = 0, 'no', ${in_list}) |
| `new_name` | text | Name |  |  |
| `new_age` | integer | Age (years) |  |  |
| `new_sex` | select_one sex | Sex |  |  |
| `new_card` | barcode | If they have a person ID card from a camp, scan it (optional) |  |  |
| `new_pid` | calculate |  |  | if(string-length(${new_card}) > 0, ${new_card}, once(concat('OBS-N-', substr(uuid(), 0, 6)))) |
| `anon_age` | integer | Age (years) |  |  |
| `anon_sex` | select_one sex | Sex |  |  |
| `person_id` | calculate |  |  | if(${consent_named}!='yes', '', if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/person_id, ${new_pid})) |
| `p_age` | calculate |  |  | if(${consent_named}!='yes', ${anon_age}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/age, ${new_age})) |
| `p_sex` | calculate |  |  | if(${consent_named}!='yes', ${anon_sex}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/sex, ${new_sex})) |
| `syndrome` | select_one s_syndrome | Syndrome (IHIP Form S) |  |  |
| `dehydration` | select_one dehydration | Dehydration | ${syndrome}='lws' or ${syndrome}='lws_blood' |  |
| `water_contact` | select_one yes_no | Contact with flood, canal, field or drain water in the 2 weeks before? | starts-with(${syndrome}, 'fever') |  |
| `outcome` | select_one outcome | Where is the person now? |  |  |
| `water_src` | select_one water_src | Drinking water used in the past 2 weeks |  |  |
| `sample_taken` | select_one yes_no | Sample sent to a laboratory? |  |  |
| `onset` | date | When did it start? |  |  |
| `still_ill` | select_one yes_no | Still ill today? |  |  |
| `days_ill` | integer | Days ill so far |  |  |
| `activity` | select_one activity | What does this person usually do? |  |  |
| `work_days` | integer | Days unable to work (including home duties) | selected(${activity}, 'daily_wage') or selected(${activity}, 'fishing') or selected(${activity}, 'salaried') or selected(${activity}, 'self_emp') or selected(${activity}, 'home') |  |
| `school_days` | integer | School or college days missed | selected(${activity}, 'student') |  |
| `carer_days` | integer | Days a family member stayed away from work to look after them |  |  |
| `care` | select_one care | Treatment taken |  |  |
| `cost_rs` | integer | Money spent on treatment and travel (₹), if known |  |  |
| `notes` | text | Notes |  |  |

## obs_office_entry

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `collected_on` | date | Date the paper form was filled |  |  |
| `collector` | text | Collector (who filled the paper form) |  |  |
| `hh_method` | select_one id_method | Household code: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household QR sticker | ${hh_method}='scan' |  |
| `hh_typed` | text | Type the household code | ${hh_method}='type' |  |
| `hh_code` | calculate |  |  | if(starts-with(translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'KL'), translate(translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', ''), translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) |
| `sticker_status` | select_one sticker | Where is the QR sticker? |  |  |
| `head_name` | text | Name of the head of the household |  |  |
| `phone` | text | Phone number (for results) |  |  |
| `wa_opt` | select_one wa_opt | WhatsApp number (to receive the one-time code) |  |  |
| `whatsapp` | text | WhatsApp number | ${wa_opt}='other' |  |
| `house_name` | text | House name or number |  |  |
| `landmark` | text | Landmark |  |  |
| `flat_no` | text | Flat or door number (if in a building) |  |  |
| `premises_id` | text | Building or complex ID (same for all flats in one building) |  |  |
| `bottles` | begin_repeat | Water-sample bottles |  |  |
| `bottle_method` | select_one id_method | Bottle label: scan or type? |  |  |
| `bottle_scan` | barcode | Scan the bottle barcode | ${bottle_method}='scan' |  |
| `bottle_typed` | text | Type the bottle label | ${bottle_method}='type' |  |
| `bottle_code` | calculate |  |  | if(starts-with(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'WS'), translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), translate(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', '')) |
| `scope` | select_one scope | Whose water is in this bottle? |  |  |
| `source_kind` | select_one source_kind | Kind of water source |  |  |
| `bottles` | end_repeat |  |  |  |
| `nio_record_ref` | text | NIO app record number (if known) |  |  |
| `consent` | select_one yes_no | May we ask a few questions about the household's health and water, and use the answers without names for the study? Care and water testing are the same whether or not you agree. |  |  |
| `members_total` | integer | Number of people living in this house | ${consent}='yes' |  |
| `n_under5` | integer | How many are under 5 years? | ${consent}='yes' |  |
| `n_over60` | integer | How many are 60 years or above? | ${consent}='yes' |  |
| `households_sharing` | integer | How many households share the main drinking-water source? | ${consent}='yes' |  |
| `sampled_source_kind` | select_one source_kind | Main source of drinking water | ${consent}='yes' |  |
| `ill_2wk` | select_one yes_no | Has anyone in the house been ill with diarrhoea, vomiting, fever or jaundice in the past 2 weeks? | ${consent}='yes' |  |
| `ill_count` | integer | How many people were ill? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `ill_symptoms` | select_multiple symptom | What illness? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `workdays_lost` | integer | Workdays lost because of illness (all people together) | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `schooldays_lost` | integer | School days lost because of illness (all children together) | ${consent}='yes' and ${ill_2wk}='yes' |  |

## obs_report_diarrhoea

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `persons` | csv-external |  |  |  |
| `role` | select_one report_role | You are reporting as |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `camp_site` | calculate |  |  | substring-before(${hh_id}, '-') |
| `n_members` | calculate |  |  | count(instance('persons')/root/item[hh_id = ${hh_id}]) |
| `consent_named` | select_one yes_no | Does the family agree to share this report, with the person's name, with the health team (ASHA and doctor)? |  |  |
| `in_list` | select_one in_list | Is the person on this household's list? | ${n_members} > 0 |  |
| `person` | select_one_from_file persons.csv | Choose the person | ${n_members} > 0 and ${in_list}='yes' |  |
| `in_list_eff` | calculate |  |  | if(${n_members} = 0, 'no', ${in_list}) |
| `new_name` | text | Name |  |  |
| `new_age` | integer | Age (years) |  |  |
| `new_sex` | select_one sex | Sex |  |  |
| `new_card` | barcode | If they have a person ID card from a camp, scan it (optional) |  |  |
| `new_pid` | calculate |  |  | if(string-length(${new_card}) > 0, ${new_card}, once(concat('OBS-N-', substr(uuid(), 0, 6)))) |
| `anon_age` | integer | Age (years) |  |  |
| `anon_sex` | select_one sex | Sex |  |  |
| `person_id` | calculate |  |  | if(${consent_named}!='yes', '', if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/person_id, ${new_pid})) |
| `p_age` | calculate |  |  | if(${consent_named}!='yes', ${anon_age}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/age, ${new_age})) |
| `p_sex` | calculate |  |  | if(${consent_named}!='yes', ${anon_sex}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/sex, ${new_sex})) |
| `stools_day` | integer | Loose stools a day, at the worst |  |  |
| `blood` | select_one yes_no | Blood in the stool? |  |  |
| `vomiting` | select_one yes_no | Vomiting? |  |  |
| `dehyd` | select_multiple dehyd | Danger signs now |  |  |
| `others_ill` | integer | Others in this house with loose stools this week |  |  |
| `water_src` | select_one water_src | Drinking water used in the past week |  |  |
| `ors_given` | select_one yes_no | ORS given? |  |  |
| `condition` | calculate |  |  | if(${blood}='yes', 'dysentery', 'diarrhoea') |
| `danger` | calculate |  |  | if(not(selected(${dehyd}, 'none')), 'yes', 'no') |
| `onset` | date | When did it start? |  |  |
| `still_ill` | select_one yes_no | Still ill today? |  |  |
| `days_ill` | integer | Days ill so far |  |  |
| `activity` | select_one activity | What does this person usually do? |  |  |
| `work_days` | integer | Days unable to work (including home duties) | selected(${activity}, 'daily_wage') or selected(${activity}, 'fishing') or selected(${activity}, 'salaried') or selected(${activity}, 'self_emp') or selected(${activity}, 'home') |  |
| `school_days` | integer | School or college days missed | selected(${activity}, 'student') |  |
| `carer_days` | integer | Days a family member stayed away from work to look after them |  |  |
| `care` | select_one care | Treatment taken |  |  |
| `cost_rs` | integer | Money spent on treatment and travel (₹), if known |  |  |
| `notes` | text | Notes |  |  |

## obs_report_health

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `persons` | csv-external |  |  |  |
| `role` | select_one report_role | You are reporting as |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `camp_site` | calculate |  |  | substring-before(${hh_id}, '-') |
| `n_members` | calculate |  |  | count(instance('persons')/root/item[hh_id = ${hh_id}]) |
| `consent_named` | select_one yes_no | Does the family agree to share this report, with the person's name, with the health team (ASHA and doctor)? |  |  |
| `in_list` | select_one in_list | Is the person on this household's list? | ${n_members} > 0 |  |
| `person` | select_one_from_file persons.csv | Choose the person | ${n_members} > 0 and ${in_list}='yes' |  |
| `in_list_eff` | calculate |  |  | if(${n_members} = 0, 'no', ${in_list}) |
| `new_name` | text | Name |  |  |
| `new_age` | integer | Age (years) |  |  |
| `new_sex` | select_one sex | Sex |  |  |
| `new_card` | barcode | If they have a person ID card from a camp, scan it (optional) |  |  |
| `new_pid` | calculate |  |  | if(string-length(${new_card}) > 0, ${new_card}, once(concat('OBS-N-', substr(uuid(), 0, 6)))) |
| `anon_age` | integer | Age (years) |  |  |
| `anon_sex` | select_one sex | Sex |  |  |
| `person_id` | calculate |  |  | if(${consent_named}!='yes', '', if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/person_id, ${new_pid})) |
| `p_age` | calculate |  |  | if(${consent_named}!='yes', ${anon_age}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/age, ${new_age})) |
| `p_sex` | calculate |  |  | if(${consent_named}!='yes', ${anon_sex}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/sex, ${new_sex})) |
| `condition` | select_one condition | What is the main problem? |  |  |
| `condition_other` | text | Describe it | ${condition}='other' |  |
| `water_contact` | select_one yes_no | Contact with flood, canal or drain water in the 2 weeks before? |  |  |
| `danger` | calculate |  |  | if(${condition}='jaundice' or ${condition}='lepto' or ${condition}='heat', 'yes', 'no') |
| `onset` | date | When did it start? |  |  |
| `still_ill` | select_one yes_no | Still ill today? |  |  |
| `days_ill` | integer | Days ill so far |  |  |
| `activity` | select_one activity | What does this person usually do? |  |  |
| `work_days` | integer | Days unable to work (including home duties) | selected(${activity}, 'daily_wage') or selected(${activity}, 'fishing') or selected(${activity}, 'salaried') or selected(${activity}, 'self_emp') or selected(${activity}, 'home') |  |
| `school_days` | integer | School or college days missed | selected(${activity}, 'student') |  |
| `carer_days` | integer | Days a family member stayed away from work to look after them |  |  |
| `care` | select_one care | Treatment taken |  |  |
| `cost_rs` | integer | Money spent on treatment and travel (₹), if known |  |  |
| `notes` | text | Notes |  |  |

## obs_report_onehealth

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `role` | select_one report_role | You are reporting as |  |  |
| `where` | select_one where | Where is it? |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `site_pick` | select_one_from_file sites.csv | Site | ${where}='place' |  |
| `camp_site` | calculate |  |  | if(${where}='household', substring-before(${hh_id}, '-'), ${site_pick}) |
| `event` | select_multiple event | What happened? |  |  |
| `species` | select_multiple species | Which animals or birds? | selected(${event}, 'animal_sick') or selected(${event}, 'animal_died') |  |
| `n_animals` | integer | About how many? | selected(${event}, 'animal_sick') or selected(${event}, 'animal_died') or selected(${event}, 'fish_kill') |  |
| `people_ill` | select_one ynd | Are people nearby also ill? |  |  |
| `first_seen` | date | When was it first noticed? |  |  |
| `description` | text | Describe what you saw |  |  |
| `photo` | image | Photo (no people in it) |  |  |
| `gps` | geopoint | Location |  |  |

## obs_tag_house

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `hh_method` | select_one id_method | Household code: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household QR sticker | ${hh_method}='scan' |  |
| `hh_typed` | text | Type the household code | ${hh_method}='type' |  |
| `hh_code` | calculate |  |  | if(starts-with(translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'KL'), translate(translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', ''), translate(substring-before(concat(if(contains(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), substring-after(if(${hh_method}='scan', ${hh_scan}, ${hh_typed}), '/h/'), if(${hh_method}='scan', ${hh_scan}, ${hh_typed})), '?'), '?'), 'abcdefghijklmnopqrstuvwxyz/ ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')) |
| `loc` | geopoint | Location of the house (stand at the front door) |  |  |
| `loc_accuracy_m` | calculate |  |  | if(${loc}='', '', selected-at(${loc}, 3)) |
| `sticker_status` | select_one sticker | Where is the QR sticker? |  |  |
| `head_name` | text | Name of the head of the household |  |  |
| `phone` | text | Phone number (for results) |  |  |
| `wa_opt` | select_one wa_opt | WhatsApp number (to receive the one-time code) |  |  |
| `whatsapp` | text | WhatsApp number | ${wa_opt}='other' |  |
| `house_name` | text | House name or number |  |  |
| `landmark` | text | Landmark |  |  |
| `flat_no` | text | Flat or door number (if in a building) |  |  |
| `premises_id` | text | Building or complex ID (same for all flats in one building) |  |  |
| `bottles` | begin_repeat | Water-sample bottles |  |  |
| `bottle_method` | select_one id_method | Bottle label: scan or type? |  |  |
| `bottle_scan` | barcode | Scan the bottle barcode | ${bottle_method}='scan' |  |
| `bottle_typed` | text | Type the bottle label | ${bottle_method}='type' |  |
| `bottle_code` | calculate |  |  | if(starts-with(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'WS'), translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), translate(translate(if(${bottle_method}='scan', ${bottle_scan}, ${bottle_typed}), 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', '')) |
| `scope` | select_one scope | Whose water is in this bottle? |  |  |
| `source_kind` | select_one source_kind | Kind of water source |  |  |
| `bottles` | end_repeat |  |  |  |
| `nio_record_ref` | text | NIO app record number (if known) |  |  |
| `consent` | select_one yes_no | May we ask a few questions about the household's health and water, and use the answers without names for the study? Care and water testing are the same whether or not you agree. |  |  |
| `members_total` | integer | Number of people living in this house | ${consent}='yes' |  |
| `n_under5` | integer | How many are under 5 years? | ${consent}='yes' |  |
| `n_over60` | integer | How many are 60 years or above? | ${consent}='yes' |  |
| `households_sharing` | integer | How many households share the main drinking-water source? | ${consent}='yes' |  |
| `sampled_source_kind` | select_one source_kind | Main source of drinking water | ${consent}='yes' |  |
| `ill_2wk` | select_one yes_no | Has anyone in the house been ill with diarrhoea, vomiting, fever or jaundice in the past 2 weeks? | ${consent}='yes' |  |
| `ill_count` | integer | How many people were ill? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `ill_symptoms` | select_multiple symptom | What illness? | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `workdays_lost` | integer | Workdays lost because of illness (all people together) | ${consent}='yes' and ${ill_2wk}='yes' |  |
| `schooldays_lost` | integer | School days lost because of illness (all children together) | ${consent}='yes' and ${ill_2wk}='yes' |  |

## obs_water_sample

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `camp_gps` | start-geopoint |  |  |  |
| `camp_site` | select_one_from_file sites.csv | Site |  |  |
| `role` | select_one field_role | Your role today |  |  |
| `site_type` | calculate |  |  | instance('sites')/root/item[name=${camp_site}]/site_type |
| `camp_id` | calculate |  |  | concat(${camp_site}, '-', format-date(today(), '%Y%m%d')) |
| `point_type` | select_one point_type | Where is this sample from? |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `sample_id` | barcode | Scan the bottle label |  |  |
| `source` | select_one sample_src | Water source |  |  |
| `taken_at` | select_one sample_point | Taken from |  |  |
| `gps` | geopoint | Location of the source |  |  |
| `sample_code` | calculate |  |  | if(starts-with(translate(${sample_id}, 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), 'WS'), translate(${sample_id}, 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), translate(translate(${sample_id}, 'abcdefghijklmnopqrstuvwxyz ', 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'), '-', '')) |
| `sampled_at` | calculate |  |  | now() |
| `tds` | integer | TDS (mg/L) |  |  |
| `water_temp` | decimal | Water temperature (°C) |  |  |
| `clarity` | select_one clarity | How does it look? |  |  |
| `smell` | select_one smell | Smell |  |  |
| `fu_colour` | integer | Forel-Ule colour (1–21), if a disk is used |  |  |
| `rain_48h` | select_one yes_no | Heavy rain in the past 48 hours? |  |  |
| `flooded_7d` | select_one yes_no | Source flooded in the past 7 days? |  |  |
| `aquadip` | select_one aq_result | Aquadip© result, if tested here |  |  |
| `aq_photo` | image | Photo of the Aquadip© result | ${aquadip}='pos' or ${aquadip}='neg' |  |
| `to_lab` | select_one yes_no | Sent to the NIO lab? |  |  |
| `notes` | text | Notes |  |  |

## report_form_template

| Field | Type | Question (English) | Shown when | Calculation |
| --- | --- | --- | --- | --- |
| `persons` | csv-external |  |  |  |
| `role` | select_one report_role | You are reporting as |  |  |
| `hh_method` | select_one id_method | Household ID: scan or type? |  |  |
| `hh_scan` | barcode | Scan the household sticker | ${hh_method}='scan' |  |
| `hh_type` | text | Type the household ID | ${hh_method}='type' |  |
| `hh_id` | calculate |  |  | if(${hh_method}='scan', ${hh_scan}, ${hh_type}) |
| `camp_site` | calculate |  |  | substring-before(${hh_id}, '-') |
| `n_members` | calculate |  |  | count(instance('persons')/root/item[hh_id = ${hh_id}]) |
| `consent_named` | select_one yes_no | Does the family agree to share this report, with the person's name, with the health team (ASHA and doctor)? |  |  |
| `in_list` | select_one in_list | Is the person on this household's list? | ${n_members} > 0 |  |
| `person` | select_one_from_file persons.csv | Choose the person | ${n_members} > 0 and ${in_list}='yes' |  |
| `in_list_eff` | calculate |  |  | if(${n_members} = 0, 'no', ${in_list}) |
| `new_name` | text | Name |  |  |
| `new_age` | integer | Age (years) |  |  |
| `new_sex` | select_one sex | Sex |  |  |
| `new_card` | barcode | If they have a person ID card from a camp, scan it (optional) |  |  |
| `new_pid` | calculate |  |  | if(string-length(${new_card}) > 0, ${new_card}, once(concat('OBS-N-', substr(uuid(), 0, 6)))) |
| `anon_age` | integer | Age (years) |  |  |
| `anon_sex` | select_one sex | Sex |  |  |
| `person_id` | calculate |  |  | if(${consent_named}!='yes', '', if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/person_id, ${new_pid})) |
| `p_age` | calculate |  |  | if(${consent_named}!='yes', ${anon_age}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/age, ${new_age})) |
| `p_sex` | calculate |  |  | if(${consent_named}!='yes', ${anon_sex}, if(${in_list_eff}='yes', instance('persons')/root/item[name = ${person}]/sex, ${new_sex})) |
| `condition` | select_one condition | What is the main problem? |  |  |
| `condition_other` | text | Describe it | ${condition}='other' |  |
| `water_contact` | select_one yes_no | Contact with flood, canal or drain water in the 2 weeks before? |  |  |
| `danger` | calculate |  |  | if(${condition}='jaundice' or ${condition}='lepto' or ${condition}='heat', 'yes', 'no') |
| `onset` | date | When did it start? |  |  |
| `still_ill` | select_one yes_no | Still ill today? |  |  |
| `days_ill` | integer | Days ill so far |  |  |
| `activity` | select_one activity | What does this person usually do? |  |  |
| `work_days` | integer | Days unable to work (including home duties) | selected(${activity}, 'daily_wage') or selected(${activity}, 'fishing') or selected(${activity}, 'salaried') or selected(${activity}, 'self_emp') or selected(${activity}, 'home') |  |
| `school_days` | integer | School or college days missed | selected(${activity}, 'student') |  |
| `carer_days` | integer | Days a family member stayed away from work to look after them |  |  |
| `care` | select_one care | Treatment taken |  |  |
| `cost_rs` | integer | Money spent on treatment and travel (₹), if known |  |  |
| `notes` | text | Notes |  |  |

# Database side tables (wave 2)

Tables added by the onboarding, camp station import, contacts, OTP and epidemic modules. Columns marked PII are returned only to the roles that see names and phones.

## asha_ward

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `username` | VARCHAR(60) |  |  |
| `ward_id` | INTEGER |  |  |
| `role` | VARCHAR(8) |  |  |

## asha_ward_history

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `username` | VARCHAR(60) |  |  |
| `ward_id` | INTEGER |  |  |
| `role` | VARCHAR(8) |  |  |
| `end_date` | DATE |  |  |
| `ended_reason` | VARCHAR(24) |  |  |
| `ended_by` | VARCHAR(60) |  |  |

## casesheet_extra

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `casesheet_id` | INTEGER | PK |  |
| `whatsapp` | VARCHAR(15) |  | PII |
| `ward_no` | VARCHAR(3) |  |  |
| `remarks` | TEXT |  | PII |

## custom_field

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `entity` | VARCHAR(12) |  |  |
| `key` | VARCHAR(40) |  |  |
| `label_en` | VARCHAR(120) |  |  |
| `label_ml` | VARCHAR(240) |  |  |
| `type` | VARCHAR(8) |  |  |
| `options` | JSON |  |  |
| `required` | BOOLEAN |  |  |
| `active` | BOOLEAN |  |  |
| `sort_order` | INTEGER |  |  |

## custom_value

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `entity` | VARCHAR(12) |  |  |
| `entity_id` | VARCHAR(64) |  |  |
| `key` | VARCHAR(40) |  |  |
| `value` | TEXT |  |  |

## epi_log

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `at` | DATETIME |  |  |
| `username` | VARCHAR(60) |  |  |
| `role` | VARCHAR(12) |  |  |
| `entity` | VARCHAR(12) |  |  |
| `entity_id` | INTEGER |  |  |
| `action` | VARCHAR(30) |  |  |
| `detail` | JSON |  |  |

## epi_playbook

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `key` | VARCHAR(20) |  |  |
| `version` | INTEGER |  |  |
| `title` | VARCHAR(200) |  |  |
| `body` | JSON |  |  |
| `digest` | VARCHAR(64) |  |  |
| `loaded_at` | DATETIME |  |  |
| `mo_by` | VARCHAR(60) |  |  |
| `mo_at` | DATETIME |  |  |
| `dso_by` | VARCHAR(60) |  |  |
| `dso_at` | DATETIME |  |  |
| `retired` | BOOLEAN |  |  |
| `learning` | JSON |  |  |

## epi_response

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `unit_key` | VARCHAR(20) |  |  |
| `ward_id` | INTEGER |  |  |
| `site_code` | VARCHAR(8) |  |  |
| `playbook_key` | VARCHAR(20) |  |  |
| `playbook_id` | INTEGER |  |  |
| `disease` | VARCHAR(12) |  |  |
| `trigger_kind` | VARCHAR(10) |  |  |
| `alert_ids` | VARCHAR(200) |  |  |
| `risk_id` | INTEGER |  |  |
| `title` | VARCHAR(300) |  |  |
| `dso_level` | BOOLEAN |  |  |
| `status` | VARCHAR(12) |  |  |
| `plan` | JSON |  |  |
| `drafted_by` | VARCHAR(60) |  |  |
| `triggered_at` | DATETIME |  |  |
| `created_at` | DATETIME |  |  |
| `edited` | BOOLEAN |  |  |
| `mo_by` | VARCHAR(60) |  |  |
| `mo_at` | DATETIME |  |  |
| `dso_by` | VARCHAR(60) |  |  |
| `dso_at` | DATETIME |  |  |
| `approved_at` | DATETIME |  |  |
| `handed_over_at` | DATETIME |  |  |
| `outbreak_declared` | BOOLEAN |  |  |
| `declared_by` | VARCHAR(60) |  |  |
| `declared_at` | DATETIME |  |  |
| `closed_by` | VARCHAR(60) |  |  |
| `closed_at` | DATETIME |  |  |
| `close_note` | VARCHAR(500) |  |  |
| `hub_export` | JSON |  |  |
| `evaluation` | JSON |  |  |

## epi_risk

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `run_id` | INTEGER |  |  |
| `week_start` | DATE |  |  |
| `unit_key` | VARCHAR(20) |  |  |
| `ward_id` | INTEGER |  |  |
| `site_code` | VARCHAR(8) |  |  |
| `disease` | VARCHAR(12) |  |  |
| `score` | FLOAT |  |  |
| `level` | VARCHAR(6) |  |  |
| `factors` | JSON |  |  |
| `counts` | JSON |  |  |
| `prev_level` | VARCHAR(6) |  |  |
| `computed_at` | DATETIME |  |  |

## epi_run

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `at` | DATETIME |  |  |
| `by` | VARCHAR(60) |  |  |
| `trigger` | VARCHAR(10) |  |  |
| `week_start` | DATE |  |  |
| `as_of` | DATE |  |  |
| `units` | INTEGER |  |  |
| `weights` | JSON |  |  |
| `summary` | JSON |  |  |

## epi_sitrep

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `response_id` | INTEGER |  |  |
| `kind` | VARCHAR(8) |  |  |
| `markdown` | TEXT |  |  |
| `status` | VARCHAR(10) |  |  |
| `drafted_by` | VARCHAR(60) |  |  |
| `drafted_at` | DATETIME |  |  |
| `edited_by` | VARCHAR(60) |  |  |
| `approved_by` | VARCHAR(60) |  |  |
| `approved_at` | DATETIME |  |  |

## epi_task

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `source_key` | VARCHAR(90) |  |  |
| `kind` | VARCHAR(10) |  |  |
| `response_id` | INTEGER |  |  |
| `owner_role` | VARCHAR(12) |  |  |
| `unit_key` | VARCHAR(20) |  |  |
| `ward_id` | INTEGER |  |  |
| `site_code` | VARCHAR(8) |  |  |
| `hh_id` | VARCHAR(16) |  |  |
| `case_id` | INTEGER |  |  |
| `report_id` | VARCHAR(64) |  |  |
| `day` | INTEGER |  |  |
| `title_en` | VARCHAR(300) |  |  |
| `title_ml` | VARCHAR(600) |  |  |
| `detail` | TEXT |  |  |
| `priority` | INTEGER |  |  |
| `due` | DATE |  |  |
| `status` | VARCHAR(10) |  |  |
| `notes` | VARCHAR(500) |  |  |
| `done_by` | VARCHAR(60) |  |  |
| `done_at` | DATETIME |  |  |
| `created_at` | DATETIME |  |  |
| `outcome` | VARCHAR(10) |  |  |
| `days_ill` | INTEGER |  |  |
| `work_days` | INTEGER |  |  |
| `school_days` | INTEGER |  |  |
| `care` | VARCHAR(12) |  |  |

## household_contact

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `hh_id` | VARCHAR(16) | PK |  |
| `whatsapp` | VARCHAR(15) |  | PII |
| `whatsapp_consent` | BOOLEAN |  |  |
| `updated_at` | DATETIME |  |  |

## household_otp

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `id` | INTEGER | PK |  |
| `key_hash` | VARCHAR(64) |  |  |
| `otp_hash` | VARCHAR(64) |  |  |
| `created_at` | DATETIME |  |  |
| `expires_at` | DATETIME |  |  |
| `attempts` | INTEGER |  |  |
| `used` | INTEGER |  |  |

## onb_asha_profile

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `username` | VARCHAR(60) | PK |  |
| `phone` | VARCHAR(15) |  | PII |
| `must_change_password` | BOOLEAN |  |  |
| `created_by` | VARCHAR(60) |  |  |
| `created_at` | DATETIME |  |  |

## onb_event

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `event_id` | VARCHAR(24) | PK |  |
| `kind` | VARCHAR(8) |  |  |
| `name` | VARCHAR(200) |  |  |
| `event_date` | DATE |  |  |
| `venue` | VARCHAR(200) |  |  |
| `start_time` | VARCHAR(5) |  |  |
| `end_time` | VARCHAR(5) |  |  |
| `reg_close` | VARCHAR(5) |  |  |
| `district_code` | VARCHAR(2) |  |  |
| `lsgi_ids` | JSON |  |  |
| `ward_ids` | JSON |  |  |
| `site_code` | VARCHAR(8) |  |  |
| `contact_name` | VARCHAR(120) |  |  |
| `contact_phone` | VARCHAR(15) |  | PII |
| `created_by` | VARCHAR(60) |  |  |
| `created_at` | DATETIME |  |  |

## onb_lsgi

| Column | Type | Key | Note |
| --- | --- | --- | --- |
| `lsgi_id` | INTEGER | PK |  |
| `lsgd_code` | VARCHAR(8) |  |  |
