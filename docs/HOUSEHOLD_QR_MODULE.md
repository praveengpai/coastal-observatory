# Household QR module

How the household sticker, bottle codes, NIO matching and the public QR page work: first for MAGICS and
NIO staff, then for developers. The design contract is [HOUSEHOLD_QR_BRIEF.md](HOUSEHOLD_QR_BRIEF.md) (section 10
lists where the build differs from it). Field-day steps are in [FIELD_DAY_GUIDE.md](FIELD_DAY_GUIDE.md); CSV columns in
[CSV_TEMPLATES.md](CSV_TEMPLATES.md).

## 1. The idea

Water quality belongs to a home, so the **household** is the unit.

- Every home gets a **permanent QR sticker** on the wall (or inside the door). Every later visit starts by
  scanning it.
- Water bottles carry a **bottle code**, printed **in pairs**: one label on the bottle, one on a slip the family
  keeps. The bottle code joins our household to NIO's app record (NIO uses its own app, which we cannot change)
  and to the lab result.
- **Location** is taken with one tap, **on site only**, from the phone's GPS. It can also come from NIO's app
  export, so the sticker can go up later. Paper and office entry never set a location.
- Camp patients get an OP number (001-999) on a paper case sheet. Case sheets are linked to a person and a
  household later.
- Paper first, phone where available, CSV upload for paper.

## 2. Identifiers

| Thing | Stored (compact) | Printed | Example (valid) |
| --- | --- | --- | --- |
| Household | `KL` + district 2 + LSGI 3 + ward 3 + house 4 + check digit | hyphenated | `KL-07-045-012-0234-4` (stored `KL0704501202344`) |
| Bottle | `W` + year 2 + serial 6 + check digit | hyphenated | `W26-000123-5` (stored `W260001235`) |
| Person | `OBS-P-000123` | same | |
| Water source | `SRC-000123` (made by the system) | same | |
| Camp | `C-07-261213-1` (district, yymmdd, sequence) | same | |
| Case sheet | camp + OP number | `C-07-261213-1 / 047` | |
| Legacy | `CVB-014` households, `WS-000123` bottles | same | still work everywhere |

- The last digit is a Verhoeff check digit over the digits only. A mistyped or misread digit is caught at once
  (on the phone, in the forms and in every import).
- District numbers run south to north: 01 Thiruvananthapuram ... 07 Ernakulam ... 14 Kasaragod.
- LSGI numbers are assigned per district in the geography master (which also keeps the official LGD code).
- The ward digits mean "ward when the sticker was issued". A household code never changes; if ward boundaries are
  redrawn, only the household's *current ward* field changes.
- A code is **issued** only if it falls in a batch created on the dashboard. An unknown household code is refused
  (and reported as a `bad_code`); an unknown bottle code is accepted but flagged (`unknown_bottle`).
- The household QR holds **only a web address**: `{OBS_PUBLIC_BASE_URL}/h/KL0704501202344`. No name, phone or
  address is ever in a QR or barcode.

## 3. Who does what

| Role | In this module |
| --- | --- |
| admin, coordinator | Upload the geography; create household and bottle batches; import NIO exports and add-on CSVs; work all queues; confirm NIO matches |
| asha, doctor, jphn, mo | Field roles: open a household page, activate a house, capture its location, link bottles, add members, enter add-on questions; import add-on CSVs; work queues |
| scientist | Views households (no names), queues and ward water; imports NIO exports and lab CSVs |
| dso | Views households (no names) and ward water |
| medcol | Views households with names (a PII role), no field actions |
| ward | Ward water picture only (through the dashboard's general endpoints) |

Names, phones, house names and landmarks are shown only to the PII roles: admin, coordinator, doctor, asha, jphn,
mo, medcol (the same roles that read `person_pii`).

## 4. Flows

### Before sampling (admin / coordinator, Households & samples tab)
1. Upload the **geography CSV** (district, LSGI, wards; optional `site_code` maps each ward to a project site so
   site-restricted users see its households).
2. Create a **household batch** for a ward (house numbers are reserved; overlaps are refused) and print the
   stickers: `python -m tools.stickers kl 07 045 012 1 120`.
3. Create a **bottle batch** and print the paired labels: `python -m tools.field_pack bottles 1 300 --year 26`.

### Sampling day
- **Phone (staff page):** scan the wall sticker with the phone camera; it opens `/h/{code}`, then "Staff login" leads
  to `/staff/hh/{code}`. Tap *Capture location here*, wait for a reading of 50 m or better, fill what you know,
  *Activate house*. Link each bottle by scanning, photographing or typing its code; choose *This house only* or
  *Shared source* (a sump, public tap or well used by several houses).
- **Phone (ODK):** form `obs_tag_house` does the same offline: scan, GPS (warns above 50 m), sticker status,
  household details, a repeat of bottles, the MAGICS add-on questions.
- **Paper:** fill the add-on paper form; at the office type it into `obs_office_entry` (no GPS) or upload
  `templates/csv/addon_entry.csv`. The house becomes active with **location pending** until NIO's export or a
  phone visit supplies one.

### After sampling
- **NIO export** (CSV from NIO's app): each record is matched in this order:
  1. the **bottle code** in the record (sure match);
  2. a **household code** written in any text field (sure match);
  3. a **proposal**: a phone-located house within 30 m with a visit on the same date (and the same phone, if NIO
     recorded one). Proposals wait in the *NIO matches to confirm* queue; a person confirms or rejects. Nothing is
     confirmed automatically.
  NIO coordinates fill a missing location. If the house also has a phone location more than 50 m away, a
  `location_conflict` issue opens. NIO's raw record is kept **without** name or phone columns, and mobile
  numbers typed into free text are blanked; the phone is kept only as a keyed hash for matching.
  The column mapping can be changed by an admin (`/api/admin/settings/nio-mapping`).
- **Lab results:** the existing lab CSV (`/api/import/lab`) accepts W codes, compact or printed.
- **Camp case sheets:** on the household page choose *Camp ID + OP number* to link a case sheet to the house.
  Sheets still unlinked after 30 days appear in a queue.

### Location rules
- Only a device GPS reading sets a location. 50 m or better clears "pending"; a worse reading is stored only if
  nothing better exists, and is flagged (`gps_poor`).
- NIO coordinates are used when there is no phone location; they never overwrite a phone location.
- Office entry, paper CSV, the add-on API and other forms' GPS never set a KL household's location.

## 5. Work queues (Households & samples tab, `GET /api/queues`)

| Queue | Opens when | What to do |
| --- | --- | --- |
| `location_pending` | Active house with no location, or only a poor phone reading | Visit with a phone, or wait for NIO's export |
| `location_conflict` | Phone location > 50 m from NIO's point for the same house | Check which is right; re-capture on site; resolve |
| `gps_poor` | A phone reading worse than 50 m | Re-capture in the open |
| `unknown_bottle` | A W code not in any bottle batch | Check the label; create the missing batch if it was a printing record gap |
| `bottle_reused` | One bottle linked to two houses as "this house" | Fix the wrong link; shared sumps should use *Shared source* |
| `nio_proposed` | GPS + date proposal from NIO's export | Confirm or reject |
| `nio_unmatched` | NIO record with no match | *Match to household* (type the code) or dismiss |
| `unlinked_casesheet` | Case sheet unlinked 30+ days after the camp | Link it from the household page |
| `bad_code` | A household code that is malformed or not issued | Check the sticker / paper; resolve |
| `test_requested` | A family asked for a water test on the public page | Plan a visit |

## 6. The public QR page (`/h/{code}`)

Anyone who scans the sticker sees, in Malayalam (default) or English:
- **Ward** water results for the past 30 days: tested and unsafe counts and a green / amber / red status. Fewer than
  5 tested samples in the ward: "data is being collected", **no numbers**.
- Alerts only from approved advisories, IDSP alerts that the DSO/MO marked public, and the platform's rain and
  tide warnings. Season-aware health tips, ward events, the PHC contact (the ASHA only if she agreed), emergency
  numbers, a *Listen* button, *Report illness*, *Request a water test*.
- **Nothing about the specific home** until a phone OTP is verified. The OTP is sent only if the phone matches the
  number held for that home, but the answer is always the same. Then *This is my home* shows the home's own
  water results (including a shared sump or tap it uses), a printable report, sources, advice sent, reminders.
  No individual health details.
- An illness report names who is ill (household members or someone else, see DEMO.md "Structured reports") and
  needs a verified OTP or passcode; it enters IDSP as an **unverified community signal** until an ASHA or
  JPHN confirms it.
- Scans are counted per ward per day only.

## 7. The combined household form (`obs_household_survey`)

One ODK form for **every household visit**, so teams carry a single form whether or not a water bottle is filled.
`obs_tag_house` and `obs_office_entry` keep working unchanged.

**What the team chooses first**
1. **How the visit is entered:** *On site* (phone at the house: scan the sticker, one-tap GPS, sticker status) or
   *Office* (typing a paper form: date and collector instead, **no location is asked or stored**).
2. **What is collected:** *Full* (all of CSIR-NIO's household WASH survey questions plus the MAGICS questions) or
   *MAGICS questions only* (when NIO collects its own survey in its own app).
3. The household code, identity and contact fields, then consent. **Consent "no" keeps the visit and the bottles but
   stores no names, phone or answers** (the same rule as the other forms).
4. **Was a water sample taken? yes / no.** If yes, one entry per bottle (code, this house or shared, kind of
   source). If no, the bottle questions disappear and everything else works as usual, so projects without water
   testing use the same form.
5. The MAGICS add-on questions (same field names as `obs_tag_house`), then, only for *Full*, the 44 NIO questions
   in NIO's order, with NIO's English wording (obvious typos fixed) and Malayalam beside it. Follow-ups appear only
   when they apply (open-defecation distance and frequency only if practised; toilet and septic questions only if
   there are toilets / a septic tank; illness follow-ups only if cases occur).

The NIO survey asks a few things the MAGICS add-on also asks (people in the house, main drinking water). Both are
kept, so a MAGICS-only visit and a full visit can be compared.

**Where the answers go.** Household, location (on site only), identity (restricted tables), bottles and the add-on
are saved exactly as for `obs_tag_house`. A *full* visit with consent also creates a `WashSurvey` row (table
`wash_survey`): the NIO answers keyed by stable field names, the bottle codes, collector, entry mode, date. It holds
no names or phones. Re-syncing never duplicates it.

**Sharing with NIO.** NIO's questions, options and column order live in one place, `app/nio_schema.py`; the form and
the export are both built from it. Admin, coordinator and scientist open *Households & samples > Download for NIO*,
pick dates (optional) and get an xlsx (or csv) with NIO's exact column headers, "Ward name" replaced by **Sample ID**
(our bottle code): one row per bottle, or one row with a blank Sample ID when no sample was taken. Timestamp is the
submission time, Score is empty, Latitude/Longitude are the household's best location (empty for office entries
without one), Microbiology samples says "Microbiology" when a bottle exists. Names, phones and household codes
are never in the file. API: `GET /api/export/nio-format.xlsx?from=YYYY-MM-DD&to=YYYY-MM-DD` (and `.csv`).

**No double counting.** If NIO's own export is imported and a record's Sample ID is a bottle that already has a
MAGICS *full* survey, the record is kept but its `match_reason` ends with "duplicate of MAGICS full survey" (also when
the MAGICS survey is entered after NIO's file was imported). Analyses of NIO data must read it through
`app.wash_survey.nio_records_for_analysis(db)` (or test `is_duplicate_of_magics(record)`), not `db.query(NioRecord)`.

**Options to confirm with NIO.** NIO's export only reveals the answers people picked. Options that never appeared were
reconstructed (from NIO's Malayalam question sheet or common sense) and are listed in `nio_schema.GUESSED`; the choice
of single or multiple answers for a few questions is listed in `nio_schema.TYPE_GUESSED`. Unknown answers are never lost:
they export as typed.

## 8. For developers

### Files
| Path | What |
| --- | --- |
| `app/ids.py` | Code formats and check digits (single source of truth; ported to `web/staff_hh.js`) |
| `app/models.py` | Tables (brief section 5); `upgrade_schema()` adds new columns to existing databases at start-up |
| `app/households.py` | Staff API: `/api/hh/*`, batches, geography, bottle photo decode |
| `app/imports.py` | Add-on CSV, NIO export, NIO column mapping |
| `app/queues.py` | Data issues, queue endpoints, ward water aggregates (`ward_water_summary`, used by the public page too) |
| `app/public.py`, `app/otp.py` | Public page API, rate limits, OTP and household tokens |
| `app/sync_odk.py` | Ingesters for `obs_tag_house`, `obs_office_entry` and `obs_household_survey` (`bottles` arrives as a repeat; Central is asked for `$expand=*`) |
| `app/nio_schema.py` | CSIR-NIO survey: questions, options, Malayalam, NIO column order (used by the form builder and the export) |
| `app/wash_survey.py` | Saving `WashSurvey`, NIO-format export, NIO duplicate marking |
| `web/h.*` | Public page; `web/staff_hh.*` staff household page; `web/app.js` *Households & samples* tab |
| `forms/build_forms.py` | `obs_tag_house`, `obs_office_entry`, `obs_household_survey`; `obs_water_sample` accepts W codes |
| `tools/stickers.py kl ...` | Household QR stickers; `tools/field_pack.py` bottle label pairs, add-on paper form, household slip |
| `tools/seed_public_content.py` | Health tips (`--demo` adds a demo ward, house `KL-07-045-012-0234-4` and bottle `W26-000123-5`) |
| `tests/test_e2e_household.py` | One mock family through the whole design (fresh database) |
| `tests/test_household_survey.py` | Combined form, ingest, NIO-format export, NIO duplicate marking |

### API summary
Staff (login token): `GET /api/hh/{code}`, `POST /api/hh/{code}/activate|location|samples|members|addon`,
`POST /api/bottles/decode`, `GET|POST /api/bottles/batches`, `GET|POST /api/households/batches`,
`GET /api/geo`, `POST /api/geo/upload`, `POST /api/import/addon|nio|lab`, `GET /api/queues`,
`GET /api/queues/{kind}`, `POST /api/queues/{issue_id}`, `GET /api/wards/water`,
`GET|POST /api/admin/settings/nio-mapping`, `GET /api/export/nio-format.xlsx|.csv` (admin, coordinator, scientist). Page: `/staff/hh/{code}`.

Public (no login, rate-limited): `GET /h/{code}`, `GET /api/public/h/{code}`, `POST .../otp`,
`POST .../otp/verify`, `GET .../me` and `GET .../report` (household token), `POST .../report-illness` (household
token), `POST .../request-test`.

A household token is a JWT with `typ: hh` and `scope: household:{code}`, valid 30 minutes. It opens only that
home's `/me`, `/report` and `/report-illness`; staff endpoints reject it.

### Wave 2 additions (pointers)
- **ASHA ward scope** (`app/onboarding_scope.py`): an ASHA on the roster (`asha_ward`) sees only households of her
  wards on `/api/hh/*`, queues, `/api/my/households`, `/api/epidemic/hh/{code}/*` and the camp follow-up list.
  Roster accounts must change their one-time password before any other call (`app/security.py`).
- **WhatsApp number**: `POST /api/hh/{code}/activate` accepts optional `whatsapp` (saved by
  `app/ext_contacts.save_whatsapp`, table `household_contact`); also `PUT /api/households/{code}/whatsapp`.
  OTP channels: [OTP_SETUP.md](OTP_SETUP.md).
- **Epidemic follow-up on the staff page**: `/staff/hh/{code}` lists open verification / follow-up visits
  (`GET /api/epidemic/hh/{code}/tasks`) and records them (`POST /api/epidemic/hh/{code}/followup`,
  `POST /api/epidemic/verify/{id}`). A public `report-illness` creates the verification task immediately.
  Engine: [EPIDEMIC_ENGINE_BUILD.md](EPIDEMIC_ENGINE_BUILD.md).
- **Camps**: registration and counter sheets ([SCAN_TO_EXCEL.md](SCAN_TO_EXCEL.md)); a registration row with
  `hh_code` adds the person to the household. Onboarding (LSGD codes, ward names, ASHA roster): `/onboarding`.
- Tests: `tests/test_e2e_camp_and_epidemic.py` walks seed -> roster -> camp -> public report -> response.

### Geography change management (`/onboarding`, "Geography changes" tab; admin and coordinator)
Household codes are permanent: the ward digits are the ward at issue; only `household.current_ward_id` changes
(`issued_ward_id` is kept). Logic `app/onboarding_geo.py`, routes `app/ext_geo_changes.py`, tables in
`app/onboarding_models.py` (`geo_ward_meta`, `geo_ward_set`, `geo_ward_set_ward`, `geo_ward_map`, `geo_change_log`,
`asha_ward_history`).
- **Ward numbers are unique among active wards only** (partial unique index on `geo_ward`), so a retired ward keeps
  its row and number and a new ward set may reuse 1..N. Databases created earlier are upgraded in place on the first
  call to one of these routes (`ensure_schema`, SQLite rebuild / PostgreSQL drop of the old UNIQUE).
- **Edit a ward** (`PATCH /api/onboarding/wards/{id}`): names EN/ML, site; the number only while no household was
  issued there. **Deactivate / reactivate** (`POST .../deactivate|reactivate`): deactivating is refused while
  households or ASHAs are in the ward. Adding wards: Geography tab (`POST /api/onboarding/lsgi/{id}/wards`).
- **Delimitation**: create a ward set (`POST /api/onboarding/lsgi/{id}/ward-sets`), add its wards (JSON or CSV) and the
  old-to-new mapping (JSON `PUT .../map` or CSV `lsgd_code, old_ward_no, new_ward_no`, all-or-nothing; one old to
  several new and several old to one new are both allowed). `GET .../preview` is a dry run (counts, blocking errors:
  an old ward with households or ASHAs and no mapping; warnings: new wards nobody maps to). `POST .../apply`
  `{"confirm": true}` in one transaction: old wards inactive (history), new wards created, households' current ward
  moved by the mapping, ASHA assignments moved (primary unless the new ward already has a primary, then backup;
  a backup stays backup), public ASHA contact switched off for the old wards, everything logged. A one-to-many
  old ward sends its households to the **`ward_review`** queue (`GET /api/queues/ward_review`,
  `GET|POST /api/onboarding/ward-review`); until settled they stay visible to the ASHAs of every candidate ward.
  GPS-in-polygon assignment is not implemented (no ward polygons yet).
- **ASHA edits**: add one (`POST /api/onboarding/asha`, same rules and one-time password as the CSV roster), change
  ward / role (`PATCH /api/onboarding/asha-ward/{id}`), remove an assignment, deactivate (`POST
  /api/onboarding/asha/{username}/deactivate`: account disabled, assignments ended with an end date in
  `asha_ward_history`) and reactivate.
- **History**: `GET /api/onboarding/lsgi/{id}/history[?ward_id=]` returns ward sets (versions), every ward ever, the
  change log (who, when, what) and ended ASHA assignments.
- Public page: the "code sent to my phone" option is hidden and `/api/public/otp/channels` returns `{"channels": []}`
  when the OTP provider is the console one and `OBS_ENVIRONMENT=production` (the passcode stays). Emergency numbers:
  108 and 112 show as verified; 1056 (Kerala DISHA) shows "to be confirmed" until an admin calls
  `POST /api/admin/emergency/1056` (`{"confirmed": true}`, setting `emergency.1056_confirmed`).

### Deployment notes
- **HTTPS is required.** Phone browsers allow the camera (barcode scanning) and GPS only on HTTPS pages.
- **Set `OBS_PUBLIC_BASE_URL` before printing any household sticker.** It is printed inside every QR and cannot
  be changed afterwards without reprinting. Choose a domain the project will keep.
- **One-time codes:** sent on WhatsApp (Meta Cloud API) with SMS fallback (MSG91). Set `OBS_OTP_PROVIDER` and the provider variables as described in `docs/OTP_SETUP.md`; until then codes are only logged in development and families cannot open their own view.
- **Access logs print household codes** (`/h/{code}` is in the URL). The Docker image runs uvicorn with
  `--no-access-log`; `deploy/nginx.conf` turns the access log off for `/h/` and `/api/public/`. If you run uvicorn
  yourself, add `--no-access-log`, and keep Caddy's default (no access log) or scrub these paths. The application
  audit log stores public paths as `/api/public/h/*`.
- **Behind a proxy set `OBS_TRUST_PROXY=1`**, otherwise every visitor shares the proxy's address and the public
  rate limits lock everyone out together. The right-most `X-Forwarded-For` entry (added by our own proxy) is used.
- Rate limits are kept in memory per worker process (the image runs 2 workers); nginx adds a per-IP limit on the
  public paths. Use a shared store (Redis) if more workers or servers are added.
- Bottle photos are saved under `OBS_UPLOAD_DIR` (a Docker volume, `uploads`); only JPEG, PNG and WebP up to 5 MB.
- `zxing-cpp` (in `requirements.txt`) reads barcodes from uploaded photos on the server; phones with the browser
  `BarcodeDetector` scan live without it.
- **Malayalam font for printing:** `tools/field_pack.py` uses FreeSerif/FreeSans from the system if nothing better
  is present. For best Malayalam shaping drop `NotoSansMalayalam-Regular.ttf` and `NotoSansMalayalam-Bold.ttf`
  into `tools/fonts/`.
- Malayalam text everywhere is machine-assisted; a Malayalam speaker and a doctor must review the public page and
  tips before launch. The helpline number 1056 on the public page is marked "to be confirmed".
- New columns on existing databases are added at start-up by `models.upgrade_schema()` (SQLite and PostgreSQL). The new table `wash_survey` needs no migration: `init_db()` creates missing tables.
