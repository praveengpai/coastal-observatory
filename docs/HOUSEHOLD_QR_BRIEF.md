# Household QR module: build brief and interface contract

Branch `household-qr`. Several agents build in parallel in this one working tree. **Each agent edits only
the files it owns (section 9).** Anything shared is fixed by this contract; if you need a change to the
contract, do not change another agent's files: note it in your final report.

## 1. Context

Kerala Coastal One Health Observatory (MAGICS NGO + CSIR-NIO Kochi, Aquadip© water clinics). Existing
platform: FastAPI + SQLAlchemy 2 + PostgreSQL/SQLite, ODK Central forms built by `forms/build_forms.py`,
plain HTML/CSS/JS dashboard in `web/` (no external libraries, no CDN, CSP `script-src 'self'`),
Malayalam + English everywhere (Malayalam marked machine-assisted; English is the reference). Read
`README.md`, `app/models.py`, `app/main.py`, `app/security.py` before you start. Keep the existing style.
All 56 existing tests must keep passing (`python -m pytest -q tests`).

Timeline: water sampling starts **Mon 7 Dec 2026**, reports **8 Dec**, first health camp **Sun 13 Dec**
(Vypin). Camp forms are out of scope for this build except the data model for case sheets (5.9).

## 2. The design in one paragraph

Water quality belongs to a home, so the **household** is the unit. Each home gets a permanent QR sticker
on the wall. Every future encounter starts by scanning it. Water-sample bottles carry a barcode printed
**in pairs** (one on the bottle, one on a slip the household keeps). The bottle code is the key that joins
our household to NIO's app record (NIO enters data in its own app, which we cannot change) and to the lab
result. Location is captured with **one tap, on site only**; it may also come from NIO's app export, so
the sticker can go up later. Camp patients get an OP number (001-999) on a paper case sheet; case sheets
are linked to a person and household later. Paper first, phone where available, CSV upload for paper.

## 3. Identifier formats (implemented in `app/ids.py`, tests in `tests/test_ids.py`; do not edit)

| Thing | Compact (stored) | Display / printed | Notes |
| --- | --- | --- | --- |
| Household | `KL0704501202344` | `KL-07-045-012-0234-4` | KL + district 2 + LSGI 3 + ward 3 + house 4 + Verhoeff |
| Bottle | `W260001235` | `W26-000123-5` | W + year 2 + serial 6 + Verhoeff |
| Person | `OBS-P-000123` | same | existing |
| Water source | `SRC-000123` | same | new, system-generated |
| Camp | `C-07-261213-1` | same | district, yymmdd, sequence |
| Case sheet | camp_id + op_no 1-999 | `C-07-261213-1 / 047` | |
| Legacy | `CVB-014`, `WS-000123` | same | must keep working |

Use `ids.parse_household`, `ids.parse_bottle`, `ids.normalise`, `ids.household_kind`, `ids.bottle_kind`.
The household code is permanent. The ward digits mean "ward at time of issue"; the current ward is a
separate field. District numbers run south to north: 01 Thiruvananthapuram, 02 Kollam, 03 Pathanamthitta,
04 Alappuzha, 05 Kottayam, 06 Idukki, 07 Ernakulam, 08 Thrissur, 09 Palakkad, 10 Malappuram,
11 Kozhikode, 12 Wayanad, 13 Kannur, 14 Kasaragod. LSGI numbers are assigned per district in a master table
that also stores the official LGD code.

**QR content** = URL only, never personal data: `{OBS_PUBLIC_BASE_URL}/h/{compact code}`
(new config var `OBS_PUBLIC_BASE_URL`, default `http://localhost:8000`). Barcode on household stickers:
Code 128 of the compact code. Bottle stickers: Code 128 of the compact bottle code + display text.

## 4. Privacy rules (non-negotiable)

- Names, phones, addresses live only in PII tables (`person_pii`, new `household_pii`, `casesheet_pii`),
  readable by the same roles that read `person_pii` today.
- The public QR page shows **nothing about the specific household** without OTP; ward aggregates only,
  suppressed (`"status": "collecting"`, no numbers) when fewer than 5 samples in the period.
- Alerts on the public page come only from approved advisories (`Advisory` approved by a doctor), open IDSP
  alerts marked public by DSO/MO, and weather/tide warnings already in the platform. Nothing unapproved.
- Location from a phone is accepted only with a device GPS reading (accuracy reported, ≤ 50 m to clear
  "pending"; worse readings stored but flagged). Office/paper entry never sets a location.
- Public illness reports require phone OTP, are rate-limited, and enter as unverified community signals
  (the existing IDSP flow) until an ASHA/JPHN confirms.
- Scan logging: anonymous counts per ward per day only.

## 5. Data model (owner: core agent, in `app/models.py`)

Add tables/columns; do not remove existing ones. SQLite and PostgreSQL must both work (tests use SQLite;
`init_db()` creates tables). Names below are the contract.

5.1 Geography
- `geo_district(code CHAR2 pk, name_en, name_ml)` seeded with the 14 districts above.
- `geo_lsgi(id pk, district_code fk, lsgi_no CHAR3, lsgi_type: gp|municipality|corporation, name_en, name_ml, lgd_code null)`, unique(district_code, lsgi_no).
- `geo_ward(id pk, lsgi_id fk, ward_no CHAR3, name_en, name_ml null, delimitation_year null, active bool)`, unique(lsgi_id, ward_no).

5.2 `household` (extend existing; `hh_id` stays the key and holds the compact code)
New nullable columns: `code_scheme` (kl|legacy), `issued_ward_id`, `current_ward_id`, `status`
(issued|active|migrated|merged|inactive, default issued), `sticker_status`
(none|printed|pending|on_wall|inside_door|refused), `location_source` (phone|nio|none, default none),
`loc_accuracy_m`, `located_at`, `located_by`, `activated_at`, `premises_id` (shared building/flat complex,
nullable string), `flat_no`. Make `site_code` nullable for new KL households (keep for legacy).
`household_pii(hh_id pk fk, head_name, phone, house_name, landmark, address)`.
`household_batch(id, district_code, lsgi_no, ward_no, start_house, end_house, printed_on, printed_by, note)`.

5.3 Water sources and samples
- `water_source(source_id 'SRC-000123' pk, kind: piped|open_well|borewell|public_well|public_tap|tanker|sump|pond|backwater|packaged|other, shared bool, label, lat, lon, ward_id null)`.
- `household_source(id, hh_id, source_id, use: drinking|other)`.
- `water_sample` extend: `bottle_code` (nullable, unique; for new W codes it equals `sample_id`),
  `nio_record_id`, `nio_lat`, `nio_lon`, `source_id` null.
- `sample_link(id, sample_id, hh_id null, source_id null, scope: this_house|shared, method: scan|photo|manual|nio_match|form|csv, linked_by, linked_at, photo_path null)`.
- `bottle_batch(id, year2, start_serial, end_serial, printed_on, printed_by, note)`. A W code is "issued"
  only if it falls in a batch; unknown codes raise a data issue.

5.4 People
- `person_household(id, person_id, hh_id, from_date, to_date null, relation null, verified_by null)`
  (keep `person.hh_id` as the current-household shortcut).

5.5 MAGICS add-on (the questions NIO's form lacks)
`addon_response(id, hh_id, collected_on, mode: phone|paper|csv, collector, consent bool, members_total, n_under5, n_over60, households_sharing, ill_2wk bool, ill_count, ill_symptoms (space-separated: diarrhoea vomiting fever jaundice), workdays_lost, schooldays_lost, sampled_source_kind, nio_record_ref, data JSON)`.

5.6 NIO import
`nio_record(nio_id pk, collected_at, lat, lon, bottle_code null, phone_hash null, raw JSON, match_status: matched|proposed|unmatched, matched_hh_id null, matched_sample_id null, match_score null, match_reason null)`.
Matching order: (1) bottle code, (2) household code found in any free-text field, (3) proposal by GPS
≤ 30 m + same date (+ phone hash if present), confirmed by a person.

5.7 Data issues (work queues)
`data_issue(id, kind, ref, detail JSON, status: open|resolved|dismissed, created_at, resolved_by, resolved_at)`.
Kinds: `location_pending`, `location_conflict` (phone vs NIO > 50 m), `unknown_bottle`,
`bottle_reused`, `nio_unmatched`, `nio_proposed`, `unlinked_casesheet` (> 30 days), `bad_code`, `gps_poor`.

5.8 Public content
- `health_tip(id, months: '1 2 3' space-separated, trigger null (e.g. flood, dengue, heat), title_en, title_ml, body_en, body_ml, active)`.
- `ward_event(id, ward_id null, site_code null, event_date, title_en, title_ml, venue null)`.
- `ward_contact(ward_id pk, phc_name, phc_phone, asha_name null, asha_phone null, asha_public_ok bool default false)`.
- `public_alert_flag` → add nullable boolean `public` to `IdspAlert` and `Advisory` is used as-is (approved only).
- `scan_count(ward_id, day, n)` unique(ward_id, day).

5.9 Camp case sheets (model only now)
- `camp(camp_id pk, name, camp_date, site_code null, ward_id null)`.
- `camp_casesheet(id, camp_id, op_no int 1-999, person_id null, age, sex, registered_at, linked_hh_id null, link_status: unlinked|person|household)`, unique(camp_id, op_no).
- `casesheet_pii(casesheet_id pk, name, phone)`.

## 6. API contract

6.1 Staff (owner: core agent, new router `app/households.py`, prefix `/api`, uses `current_user`/`require`)

Roles allowed for field actions: admin, coordinator, asha, doctor, jphn, mo (respect `Principal.sites`
where a site applies; KL households are scoped by ward later; for now any field role may act).
| Method & path | Body / returns |
| --- | --- |
| `GET /api/hh/{code}` | `{code, display, kind, status, sticker_status, ward:{district,lsgi_name,ward_no,ward_name}, location:{lat,lon,accuracy_m,source,pending}, head?:{name,phone,house_name,landmark} (PII roles only), members:[{person_id,age,sex,name?}], samples:[{sample_id,display,collected_on,scope,result:{positive,ecoli_cfu,coliform_cfu,tested_on}|null}], sources:[{source_id,kind,shared,label}], addon_latest:{...}|null, issues:[{kind,detail}]}`; 404 with `{"detail":"unknown","valid":bool}` if not issued |
| `POST /api/hh/{code}/activate` | `{lat,lon,accuracy_m,captured_at,sticker_status,head_name?,phone?,house_name?,landmark?,flat_no?,premises_id?}` → household; creates it if code is valid and in an issued batch (else 409 + `unknown_bottle`-style `bad_code` issue) |
| `POST /api/hh/{code}/location` | `{lat,lon,accuracy_m,captured_at}`; compares with NIO coords, opens `location_conflict` if > 50 m |
| `POST /api/hh/{code}/samples` | `{bottle_code, method, scope, source_kind?, source_id?, photo_b64?}` → link; validates issued batch; links NIO record if one has the bottle |
| `POST /api/hh/{code}/members` | one of `{person_id}` / `{camp_id, op_no}` / `{age, sex, name?, phone?}` |
| `POST /api/hh/{code}/addon` | addon_response fields (5.5), `mode:"phone"` |
| `POST /api/bottles/decode` | multipart `photo` → `{code|null, display, valid}` (server-side barcode read; use `zxing-cpp` if installable, else return null and the client falls back to typing) |
| `POST /api/bottles/batches` | `{count, year2?}` → `{batch_id, first, last}` (admin/coordinator) |
| `POST /api/households/batches` | `{district, lsgi_no, ward_no, start_house?, count}` → batch |
| `GET /api/geo` / `POST /api/geo/upload` | geography master as JSON / CSV upload (`district_code,lsgi_no,lsgi_type,lsgi_name_en,lsgi_name_ml,lgd_code,ward_no,ward_name_en,ward_name_ml`) |
| `POST /api/import/addon` | CSV (section 8.1) → `{inserted, updated, errors:[{row,field,message}]}` |
| `POST /api/import/nio` | CSV export from NIO's app (column mapping configurable via a JSON setting; default guesses `id,date,time,latitude,longitude,sample_id,remarks,phone`) → `{inserted, matched, proposed, unmatched}` |
| `POST /api/import/lab` | existing endpoint: must also accept W bottle codes in `sample_id` |
| `GET /api/queues` | `{kind: count}` for open data issues |
| `GET /api/queues/{kind}` | list of issues with enough detail to act |
| `POST /api/queues/{issue_id}` | `{action: resolve|dismiss|confirm_match|reject_match, hh_id?}` |
| `GET /api/wards/water` | ward-level aggregates for the dashboard (same suppression rule) |

6.2 Public (owner: public-page agent, new router `app/public.py`; no login; rate-limited)
| Method & path | Returns |
| --- | --- |
| `GET /h/{code}` | serves `web/h.html` (the page reads the code from the URL) |
| `GET /api/public/h/{code}` | `{valid, active, display, ward:{lsgi_name_en,lsgi_name_ml,ward_no,ward_name_en,ward_name_ml}|null, ward_water:{period,tested,unsafe,status: green|amber|red|collecting,updated}, alerts:[{level: info|warning|danger, title_en,title_ml,body_en,body_ml,source,valid_until}], tips:[...], events:[...], contacts:{phc_name,phc_phone,asha_name?,asha_phone?}, emergency:[{label_en,label_ml,number}]}`; increments `scan_count` |
| `POST /api/public/h/{code}/otp` | `{phone}` → sends OTP only if phone matches `household_pii.phone` (always returns the same message to avoid leaking) |
| `POST /api/public/h/{code}/otp/verify` | `{phone, otp}` → short-lived household token (JWT, scope `household:{code}`, 30 min) |
| `GET /api/public/h/{code}/me` | (household token) water results + downloadable report, sources, advisories sent, household-level follow-up reminders (no individual health details by default) |
| `POST /api/public/h/{code}/report-illness` | (OTP-verified reporter phone) → unverified community signal via the existing reports/IDSP flow |
| `POST /api/public/h/{code}/request-test` | creates a `data_issue` of kind `test_requested` |
OTP delivery: provider interface in `app/otp.py` with a console/log provider for dev and a stub for an SMS
gateway (configured later via `.env`); store OTP hashes only, 5-minute expiry, 3 attempts.

## 7. ODK forms (owner: forms agent, in `forms/build_forms.py`)

- `obs_tag_house` (on site, phone): `hh_code` (barcode/QR scan; also accepts the URL), `loc` geopoint
  required (accuracy shown; warn > 50 m), `sticker_status`, `head_name`, `phone`, `house_name`,
  `landmark`, `flat_no`, `premises_id`, repeat `bottles` {`bottle_code` (barcode), `scope`
  this_house|shared, `source_kind`}, `nio_record_ref`, then the add-on fields of 5.5 with the same names,
  `consent`. Malayalam + English labels like the existing forms.
- `obs_office_entry` (paper → office): same fields **without any geopoint**, plus `collected_on`,
  `collector`.
- `obs_water_sample`: accept W bottle codes as well as `WS-`.
The core agent adds ingesters for `obs_tag_house` and `obs_office_entry` in `app/sync_odk.py` using
exactly these field names (`bottles` arrives as a repeat list).

## 8. Files for paper days

8.1 Add-on CSV (`templates/csv/addon_entry.csv`), one row per household visit:
`hh_code,collected_on,collector,mode,consent,head_name,phone,house_name,landmark,members_total,n_under5,n_over60,households_sharing,sampled_source_kind,bottle_codes,ill_2wk,ill_count,ill_symptoms,workdays_lost,schooldays_lost,nio_record_ref`
(`bottle_codes` space-separated; yes/no as `1/0`; dates `YYYY-MM-DD`).
8.2 Lab CSV: the existing `/api/import/lab` columns with W codes allowed.
8.3 NIO export: whatever NIO provides; mapping set in Admin.

## 9. File ownership

| Agent | Owns (may create/edit) | Must not touch |
| --- | --- | --- |
| Field print pack | `tools/stickers.py`, `tools/field_pack.py`, `tools/fonts/` (if needed), `tests/test_field_pack.py`, output in `/home/claude/build/out/` | app/, web/, forms/ |
| Templates & guides | `templates/csv/*`, `docs/FIELD_DAY_GUIDE.md`, `docs/CSV_TEMPLATES.md` | code |
| Core (data + staff API + imports + sync) | `app/models.py`, `app/households.py`, `app/imports.py`, `app/queues.py`, `app/sync_odk.py`, `app/main.py` (router registration, lab import tweak only), `app/config.py`, `requirements.txt`, `tests/test_households.py` | web/, forms/, app/public.py, app/otp.py |
| Public page | `app/public.py`, `app/otp.py`, `web/h.html`, `web/h.js`, `web/h.css`, `tools/seed_public_content.py`, `tests/test_public.py` | models.py (read only; define nothing there; if you need a table not in the contract, define it in `app/otp.py` on the shared `Base`), main.py |
| Forms | `forms/build_forms.py`, `forms/dist/*`, `tests/test_forms_qr.py` | app/, web/ |
| Dashboard | `web/app.js`, `web/index.html`, `web/style.css`, `web/staff_hh.html`, `web/staff_hh.js` | app/ |

Router registration: the core agent adds to `app/main.py`:
```python
from .households import router as households_router
app.include_router(households_router)
try:
    from .public import router as public_router
    app.include_router(public_router)
except ImportError:   # public module still being built
    pass
```
The `/h/{code}` route and `/api/public/*` are excluded from the auth-required paths; audit logging of
`/api/public/*` must not store the household code (log the path as `/api/public/h/*`).

## 10. Deviations in the build (recorded at integration, 6 Dec 2026)

The contract above stands; these are the places where the build adds to it or differs.

- **Extra columns:** `geo_ward.site_code` (ward -> project site, optional `site_code` column in the geography CSV, so
  site-restricted users and site-based alerts see KL households); `sample_link.verified` (false when the bottle is
  not in an issued batch); `addon_response.instance_id` (idempotent ODK sync).
- **Extra table:** `household_otp` (hashes only) defined in `app/otp.py`.
- **Extra issue kind:** `test_requested` (from 6.2) is in the queue list.
- **Extra endpoints:** `GET /api/bottles/batches`, `GET /api/households/batches`,
  `GET|POST /api/admin/settings/nio-mapping` (the NIO column mapping), `GET /api/public/h/{code}/report` (printable
  report, household token), page `GET /staff/hh/{code}`.
- `GET /api/hh/{code}` creates the household row (status `issued`) on first look when the code is in an issued
  batch; a 404 therefore means "not issued" (`valid: true`) or "malformed" (`valid: false`).
- `POST /api/bottles/decode` also returns `kind` (`bottle` | `household`) and returns `code: null` without decoding
  when the upload is not a JPEG, PNG or WebP image.
- `photo_b64` must be a JPEG, PNG or WebP image (415 otherwise), 5 MB at most.
- NIO raw records drop name/phone/address columns **and** the mapped phone column, and blank out mobile numbers
  typed into free text.
- The household `/me` view includes samples of shared sources the home uses (a sump bottle shows for every flat).
- `obs_office_entry` / `obs_tag_house` with consent "no" keep the visit but store no names or phone (same rule as
  the add-on CSV).
- KL household stickers are printed by `python -m tools.stickers kl DISTRICT LSGI WARD FIRST LAST`.
- The audit log rewrites `/api/public/h/{code}...` to `/api/public/h/*`; staff paths such as `/api/hh/{code}` keep the
  code so that access to named records stays accountable (owner to confirm).
