# Deployment profiles: one build, any One Health observatory

The Observatory began as the Kerala Coastal One Health Observatory. The same code can now run any kind of One Health
observatory, whether coastal, riverine, lake, urban, mountain, agricultural, pastoral or island, in any country.
Everything that differs between deployments is **data in a profile**, not code:

| Profile section | What it sets | Kerala Coastal | Example: Lake Victoria (Kenya) |
| --- | --- | --- | --- |
| `deployment` | name, setting, country, time zone, map/weather centre, currency | coastal, IN, Asia/Kolkata, Kochi, INR | lake, KE, Africa/Nairobi, Kisumu, KES |
| `branding` | title, partner line, partners, colours, logo | CSIR-NIO · MAGICS / CEDAC … | County Health · County Vet (example) |
| `languages` | reference language, field language, menu, translation provider, disclaimer | en + ml (Sarvam) | en + sw (no provider yet) |
| `phone` | country code, mobile pattern, emergency numbers | +91, `[6-9]\d{9}`, 108/112 | +254, `(7\|1)\d{8}`, 999/112 |
| `geography` | names of the 3 tiers, household-code prefix, top-tier seed | District / Panchayat / Ward, `KL` | County / Sub-county / Ward, `KE` |
| `roles` | display names of roles; roles switched off | ASHA, JPHN, DSO … | Community Health Promoter, PHO … |
| `programmes` | national surveillance, animal, AMR, weather, TB programme names | IDSP/IHIP, NADRES, KARSAP, IMD, NTEP | IDSR/KHIS, KABS, NAP-AMR, KMD, NTLD-P |
| `standards` | water, illness, heat, rain, tide thresholds with their source | BIS IS 10500, IMD 64.5 mm | WHO / KS EAS 12, no tide |
| `modules` | which modules run (API, Brain extractor, navigation) | all on | tide, Vibrio/HAB, Kerala programmes off |
| `partners_file` | One Health partner placeholders (labs, vet partner, pilot sites) | app/onehealth/partners.json | profiles/lake-victoria-riverine/partners.json |

The **database and architecture are unchanged**. One profile is active per server.

## Files

```
profiles/
  _base.yaml                        neutral international defaults (WHO limits, English, E.164, coastal modules off)
  kerala-coastal/profile.yaml       the live deployment (the default; reproduces the pre-profile behaviour exactly)
  lake-victoria-riverine/           an EXAMPLE second deployment (invented partners; proves the build is portable)
    profile.yaml  partners.json  seed/top_units.csv  i18n/sw.json  i18n/forms_sw.json
app/profile.py                      loader, validation and helpers
app/ext_profile.py                  GET /api/profile, GET /api/i18n/{lang}, GET /api/profile/asset/{file}, GET /api/profile/check
web/i18n.js, web/i18n/<lang>.json   page side: branding, UI strings, language menu, module switches
```

A profile is merged over `_base.yaml`. Mappings merge key by key, and lists are replaced. So a profile states only
what differs. Choose the profile with `OBS_PROFILE`, giving a folder name under `profiles/` or a path to a
`profile.yaml`. The default is `kerala-coastal`. The app refuses to start with a broken profile and names the
problem (`python -c "from app import profile; print(profile.validate(profile.load('my-profile')))"`).

## Rules for module authors (Wave 2, Wave 3 and later)

1. **Read deployment values from the profile, never from literals.**
   `from app import profile as P`, then `P.get("standards.water.tds_mg_l.watch", 500)`, `P.module_enabled(key)`,
   `P.role_label("asha")`, `P.label("level.ward")`, `P.tz()`, `P.normalise_phone(s)`, `P.household_prefix()`,
   `P.field_lang()`. Keep a literal fallback only as the second argument to `get`.
2. **Every module has a key.** Its files are `app/ext_<key>.py` and/or `app/brain/modules/<key>.py`. Add
   `modules.<key>: {enabled: true, pillar: human|animal|environment|tools, title: ..., settings: {...}}` to each profile.
   When a module is off, its router is not loaded, its Brain extractor is not discovered, its One Health catalogue
   card has no link, and pages hide anything marked `data-module="<key>"`. Its stored data is kept.
3. **No new place names, agencies, thresholds, phone patterns, UTC offsets or coordinates in code.** Put them under
   `modules.<key>.settings` (or `standards` / `programmes`) in the profile and cite the source.
4. **Languages.** Columns and fields named `*_ml` hold the profile's *field language* (`languages.field`). That is
   Malayalam in Kerala and Kiswahili in the Kenya example. The names are historic, and renaming them would change
   the database. New web strings go in `web/i18n/en.json` (and `<lang>.json`) and are read with `I18N.t(key)`. A
   profile can override any string in `profiles/<id>/i18n/<lang>.json`.
5. **Roles.** Role keys (`asha`, `jphn`, `mo`, `dso`, ...) are database values and never change. Show `P.role_label(key)` or
   `I18N.role(key)` instead of a hard-coded cadre name.

## ODK forms

`python forms/build_forms.py forms/dist` builds the forms for the active profile:

- the second language column is named from `languages.available[].odk_label`;
- the phone constraint and message come from `phone`;
- the household-code pattern and example come from `geography.household_code`.

For a field language other than Malayalam, translations come from `profiles/<id>/i18n/forms_<lang>.json`, as
`{"English text": "translation"}`. Missing entries fall back to English. For the Kerala profile the forms are
byte-for-byte the same content as before.

## What still assumes Kerala (see docs/PORTABILITY_AUDIT.md)

The profile layer covers the plumbing. Some content is still written for Kerala and needs a pass before a real
non-Kerala deployment:

- Malayalam text inline in pages and programme definitions;
- the IDSP/IHIP form layout;
- the Kerala LSGD code rules in onboarding;
- the Kerala programme YAMLs;
- playbook references.

The audit lists each one with its file and the profile key it should move to.
