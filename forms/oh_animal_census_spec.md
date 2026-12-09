# ODK form spec: household animal census (oh_animal_census) - for forms/build_forms.py later

Form id `oh_animal_census`, title "Household animals / വീട്ടിലെ വളർത്തുമൃഗങ്ങൾ". Uses the same household
sticker scan block as the other household forms (`hh_scan_block`), so `hh_id` is the sticker code.
Submissions are loaded with `POST /api/oh/animal/census` (or the CSV upload) - one row per species.

Questions (English / Malayalam). Repeat group `animals`, one repeat per species kept.

| name | type | English label | Malayalam label | notes |
|---|---|---|---|---|
| hh_id | scan block | Household sticker | വീടിന്റെ സ്റ്റിക്കർ | required |
| keeps_animals | select_one yn | Does the household keep any animals or birds? | വീട്ടിൽ മൃഗങ്ങളോ പക്ഷികളോ ഉണ്ടോ? | if no, end |
| animals (repeat) | begin_repeat | Animals kept | വളർത്തുമൃഗങ്ങൾ | |
| species | select_one species | Which animal? | ഏത് മൃഗം? | cattle, buffalo, goat, pig, dog, cat, chicken, duck, other_poultry, fish_pond, other |
| count | integer >= 0 | How many now? | ഇപ്പോൾ എത്ര? | |
| vaccinated | integer, <= count | How many vaccinated (dogs and cats: rabies)? | എത്രയെണ്ണത്തിന് വാക്സിൻ എടുത്തു? (നായ, പൂച്ച: പേവിഷം) | shown for dog, cat, cattle, chicken |
| vaccine | select_one vaccine | Which vaccine? | ഏത് വാക്സിൻ? | rabies, fmd, ranikhet, other |
| last_vaccinated | date | Date of last vaccination | അവസാന വാക്സിനേഷൻ തീയതി | |
| housing | select_one housing | How are they kept? | എങ്ങനെയാണ് വളർത്തുന്നത്? | free_range, shed, cage, pond, stray_fed |
| near_water_source_m | integer | About how far from the drinking water source (metres)? | കുടിവെള്ള സ്രോതസ്സിൽ നിന്ന് ഏകദേശം എത്ര ദൂരം (മീറ്റർ)? | |
| antibiotic_use_30d | select_one yn | Antibiotics given to these animals in the past 30 days? | കഴിഞ്ഞ 30 ദിവസത്തിൽ ഈ മൃഗങ്ങൾക്ക് ആന്റിബയോട്ടിക് നൽകിയോ? | |
| end_repeat | | | | |

Notes: no owner names or phone numbers in this form. Malayalam labels are machine-assisted drafts for review by
a Malayalam speaker. Add `oh_animal_census` to the FIELD phone group in `tools/publish_forms.py`.
