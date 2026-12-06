# Wave 2 build brief (camp, onboarding, OTP channels, epidemic engine)

Repo state: branch `household-qr`, uncommitted, 156 tests green. Read `README.md`, `docs/HOUSEHOLD_QR_MODULE.md`,
`app/models.py`, `app/security.py`, `app/main.py` first. Several agents build in parallel in this one tree.

## Rules for every agent
- **Your own files only.** New tables and routes go in your own `app/ext_<name>.py` (plus helper modules
  `app/<name>_*.py` if needed). Every `app/ext_*.py` that defines `router` is registered automatically by
  `app/main.py`, and its tables (declared on the shared `Base` from `app/db.py`) are created by `init_db()`.
  Do **not** edit `app/models.py`, `app/main.py`, `web/app.js`, `web/index.html` unless your section below says so.
  If you need a column on an existing table, create a side table keyed by that table's id instead.
- Pages: your own `web/<name>.html` + `web/<name>.js` (served under `/static/`; add a GET route for a clean URL in
  your router if useful). CSP is `script-src 'self'` and `connect-src 'self'`: no inline scripts, no external
  origins, no CDNs. Reuse the dashboard login token (`sessionStorage.obs_token`, `/api/auth/login`, `/api/me`).
  Malayalam + English labels (Malayalam marked machine-assisted; English is the reference).
- Roles exist already (`app/security.py`): admin, coordinator, scientist, doctor, asha, ward, medcol, jphn, mo, dso,
  lab. Do not add roles. PII (names, phones) only to roles that read `person_pii` today.
- Tests: your own `tests/test_<name>.py`. At the end run `python -m pytest -q tests`; everything must be green. If a
  failure is caused by another agent's unfinished file, report it rather than editing their file.
- Do not git commit or push. In your final report list: files, endpoints, the dashboard nav link(s) you want added
  (label + URL + roles), test results, open questions.

## Shared facts
- Edavanakkad Grama Panchayat (Vypin, Ernakulam): Kerala LSGD code **G07036**, **16 wards** after the 2025
  delimitation. Ward names are not yet known: use numbers 1-16 with names blank until the ASHA/ward CSV fills them.
- **LSGI number convention** (the 3-digit LSGI part of household codes): take the Kerala LSGD code. Grama panchayat
  `G07036` → district 07, LSGI **036**. Municipality `M07xxx` → **800 + serial**. Corporation `C07xxx` → **900 +
  serial**. (Avoids collisions between panchayat and municipality serials.) So Edavanakkad household codes are
  `KL-07-036-WWW-HHHH-C`.
- First camp: Vypin, Sun 13 Dec 2026, SP Sabha LP School, 9 am-2 pm, registration closes 12:30. Camp ID
  `C-07-261213-1`. OP numbers 001-999 per camp.
- Camp flow: registration desk writes name, age, sex, phone in a register and hands a paper case sheet with a
  pre-printed OP number. Doctors give advice and prescriptions (not recorded). **Special counters** record findings
  on tick sheets (15-20 patients per sheet): Vitals, ECG, Ophthalmology (vision, cataract, retinopathy, glaucoma,
  other), Dental, ENT, Hearing, General medicine (major diagnoses), Dermatology, Fall risk, Dementia screening.
  Sheets are scanned/photographed, extracted to Excel (by Claude agents for now), validated by a person, then
  uploaded.
- Existing tables to reuse: `camp`, `camp_casesheet`, `casesheet_pii`, `station_record` (station values today:
  meas | eye | dental | geri | doctor, with typed columns + `data` JSON), `person`, `person_pii`, `household`,
  `household_pii`, `geo_district`, `geo_lsgi`, `geo_ward` (has `site_code`), `user`.

## Station sheet ↔ upload contract (shared by the camp-pack agent and the station-import agent)
One CSV/XLSX template per station, file name `station_<key>.csv`, columns: `camp_id, op_no, sheet_no, row_no`,
then the station's fields below, then `remarks`. Yes/no as 1/0, blank = not done. Station keys and fields:
- `vitals`: sbp, dbp, pulse, spo2, temp_c, weight_kg, height_cm, rbs, hb
- `ecg`: ecg_done, ecg_result (normal | abnormal | inconclusive), ecg_refer
- `eye`: va_r, va_l (Snellen like 6/6, 6/60, CF, HM, PL, NPL), cataract (none | r | l | both), retinopathy
  (none | suspect | present | not_examined), glaucoma_suspect, other_eye, spectacles_advised, eye_refer
- `dental`: caries_n, missing_n, periodontal (healthy | gingivitis | periodontitis), oral_lesion, dental_refer
- `ent`: ear_wax, ear_discharge, nasal, throat, ent_refer
- `hearing`: hearing_r (normal | impaired), hearing_l, hearing_aid_advised, hearing_refer
- `genmed`: htn, dm, copd_asthma, cad, ckd, anaemia, thyroid, arthritis, epilepsy, mental_health, other_dx,
  genmed_refer
- `derm`: fungal, scabies, eczema, psoriasis, leprosy_suspect, other_skin, derm_refer
- `fall`: falls_12m, tug_seconds, fear_of_falling, fall_risk (low | moderate | high), fall_refer
- `dementia`: minicog (0-5), cognitive_concern, dementia_refer
Registration register template `registration.csv`: `camp_id, op_no, name, age, sex (m|f|o), phone, whatsapp,
hh_code, ward_no, remarks`.
Mapping to the database: each row → `station_record` (station = key above; typed columns where they exist, e.g.
sbp/dbp/glucose(=rbs)/hb/va_r/va_l/cataract/caries_n/minicog/referral; everything else in `data`), linked through
`camp_casesheet` (camp_id + op_no) → person.
