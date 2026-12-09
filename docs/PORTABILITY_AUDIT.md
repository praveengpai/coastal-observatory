# Portability audit: what tied the Observatory to Kerala, and what is done about it (9 Dec 2026)

**Question:** can the same build run any type of One Health observatory, anywhere in the world?
**Answer:**

- **Before this change, not really.** The architecture was already generic: a household registry, an
  observation "Brain", plug-in modules and ODK forms. But Kerala and India were written into the code in about 60
  files.
- **After this change, yes for the plumbing.** Place, language pair, phone format, time zone, thresholds, role names,
  programme names, branding and which modules run now come from a deployment profile. An example Kenyan lake
  profile starts and passes tests on the same build.
- **Content is the remaining work.** Some content is still written for Kerala and needs adapting before a real second
  deployment. The main pieces are Malayalam text inside pages, the IDSP form layout, the Kerala programme definitions
  and the LSGD code rules. They are listed below, with the profile key each should move to.

The audit covered app/ (Python), web/ (pages), forms/, tools/, deploy/ and templates/. Full working notes, with
file:line references, were produced for each area. This page is the plain-language summary.

## 1. Place and geography

| Finding | Status |
| --- | --- |
| Household code always started `KL` (Kerala), and the pattern was copied into 5 files | **Fixed.** `geography.household_code.prefix`, one shared pattern in `app/ids.py` |
| The 14 Kerala districts were seeded into every database | **Fixed.** `geography.top_units_seed` (the built-in Kerala list, or a CSV per profile) |
| Weather location defaulted to Kochi | **Fixed.** `deployment.centre` (the env var still overrides) |
| Tier names (District / Panchayat / Ward) | **In the profile.** `geography.levels`. Pages still say "ward" and "panchayat" in many places (to do) |
| Kerala LSGD code rules (G/M/C + district + serial, district 01-14) in onboarding | To do. `geography.admin_code: plain` should switch to 1-999 numbering |
| Edavanakkad seed, camp IDs `C-07-…`, default district `07` | To do. Move to `profiles/kerala-coastal/seed/` |

## 2. Language

| Finding | Status |
| --- | --- |
| Only English + Malayalam were possible, and "Malayalam" was hard-wired in translation, forms and toggles | **Fixed for the plumbing.** `languages.field` names the second language (Malayalam, Kiswahili, Bangla...). The `*_ml` columns hold it, so there is no database change |
| Machine translation was Sarvam only (Indian languages) | **Configurable.** `languages.translation.provider`. A provider for other languages still has to be added in `app/translate.py` |
| ODK forms had fixed "Malayalam (ml)" columns | **Fixed.** The column name comes from the profile. Other languages read `profiles/<id>/i18n/forms_<lang>.json`. Kerala forms are unchanged (checked cell by cell) |
| 9 different language toggles, and Malayalam text inline in about 650 lines of 44 page files | **Started.** `web/i18n.js` + `web/i18n/<lang>.json`, a language menu on the dashboard, and the One Health pages' toggle follows the profile. Moving the inline Malayalam into string files is a page-by-page job (largest: h.js, portal.js, staff_hh.js, register.js, app.js) |
| Programme YAMLs and playbooks carry `name_ml` labels and Kerala references | To do, together with section 4 |

## 3. Phones, time and money

| Finding | Status |
| --- | --- |
| Indian mobile format (`[6-9]` + 9 digits, +91) copied in about 10 places, including the PII scrubbers | **Fixed** in the server, scrubbers and ODK forms (`phone.*`). The staff page's WhatsApp check (staff_hh.js) and register.js's 10-digit cut are to do |
| Time zone fixed at +05:30 / Asia/Kolkata in 4 files | **Fixed.** `deployment.timezone` (IANA, daylight-saving safe) |
| Emergency numbers 108 / 112 / 1056 on the household page | **In the profile** (`phone.emergency`). The household page (h.js) still shows 108 (to do) |
| Rupees (`cost_rs`, ₹ in the dashboard) | **In the profile** (`deployment.currency`). Labels still to do. The column name stays |
| OTP SMS text named the Kerala observatory | **Fixed.** `branding.sms_name` or the title. In India the text must match the DLT-registered template |

## 4. National programmes, agencies and partners

| Finding | Status |
| --- | --- |
| IDSP / IHIP named across the surveillance module (Forms S/P/L, Monday weeks, under-5 bands) | **Names in the profile** (`programmes.surveillance`, so the tab reads "IDSR surveillance" in Kenya). The engine and form layout are still IHIP-shaped. Other countries' forms (IDSR MOH 505, EWARS) need an export mapping (to do) |
| NADRES, KARSAP, IMD, NTEP / Ni-kshay | **Names in the profile** (`programmes.*`). Connectors stay India-specific and are switched off by module |
| Kerala programme definitions (NTEP, Anganwadi, KSDMA, Kudumbashree, Vayomithram) | Switch off with `modules.programmes`. A per-country programme folder is to do |
| Partners (CSIR-NIO, MAGICS, CEDAC, NERCI, CMFRI, Aquadip©) in titles, cards and UI | **Titles fixed** (`branding.*`, dashboard and API). Aquadip/NIO wording inside the water-testing screens and lab method keys is to do |
| Partner placeholders file | **Fixed.** `partners_file` per profile |

## 5. Standards and thresholds

| Finding | Status |
| --- | --- |
| Water TDS 500 / 1000 mg/L with no source | **Fixed.** `standards.water` (Kerala: BIS IS 10500; base: WHO GDWQ) |
| Rain alert 64.5 mm/day (IMD), tide 1.3 m, heat index 32 / 41 °C, illness and vulnerability levels | **Fixed.** `standards.*`. Tide is `null` inland |
| Contamination model uses tide as a predictor; Vibrio/HAB index is marine | Module switches (`tide`, `oh_env`). Refitting the model per setting is a research step |
| Disease seasons ("Kerala monsoon"), rabies PEP schedule, elder age 60, BP 140/90, MUAC 12.5 | To do. These should move to `standards.*`. Southern-hemisphere seasons invert |

## 6. Roles

Role keys (asha, jphn, mo, dso, medcol...) are stored in the database, so they stay. **Their display names now come
from the profile.** For example, asha appears as "Community Health Promoter (CHP)" in the Kenya example, and roles
can be switched off. To do: about 50 files check role names directly. A capability layer (for example "may see
names" or "ward-scoped") would let a country add a cadre without code.

## 7. Coastal-only parts

Tide and salinity, the Vibrio/HAB index, landing-centre pilots and fish health ran for every deployment.
**Now `tide` and `oh_env` are off by default** (in `_base.yaml`) and switch on in coastal profiles. A switched-off
module loses its API routes, its Brain extractor and its navigation link, and its data is kept. Still to do: the
dashboard's salinity map layer and tide forecast card should follow the same switch.

## 8. Other notes from the audit (not portability, for review)

- `web/oh_home.js` names a person ("await confirmation from Dr Pai") in a page that partners see.
- `tools/demo_scenario.py` holds hashed fingerprints of real ASHA names, and `tools/seed_demo.py` has a default demo
  password in code.
- `deploy/upgrade_household_qr.sh` runs the Edavanakkad seed in production. That is fine for Kerala, but it should
  check the profile.

## Suggested order for the remaining work

1. Pages: move inline Malayalam to `web/i18n/ml.json`. Use `I18N.role()` and `I18N.t()` for cadre and tier words, and
   the profile's phone, emergency number and currency. Start with h.js, register.js, staff_hh.js and app.js.
2. Onboarding: make `admin_code: plain` work, and move the Edavanakkad seed into the Kerala profile.
3. Programmes: put the definitions in `programmes/defs/<country>/` and let the profile choose the folder.
4. Surveillance exports: add an export mapping per national system (IHIP today, IDSR/DHIS2 next).
5. Standards: seasons, clinical cut-offs and the rabies schedule.
