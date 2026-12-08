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
| surveyor | Field data collector only (e.g. NIO field staff): see "The surveyor role" below |
| scientist | Views households (no names), queues and ward water; imports NIO exports and lab CSVs |
| dso | Views households (no names) and ward water |
| medcol | Views households with names (a PII role), no field actions |
| ward | Ward water picture only (through the dashboard's general endpoints) |

Names, phones, house names and landmarks are shown only to the PII roles: admin, coordinator, doctor, asha, jphn,
mo, medcol, surveyor (the same roles that read `person_pii`).

### The surveyor role (field data collector)

For field staff who only scan houses and collect data (NIO's field team, hired enumerators).

| Surveyor CAN | Surveyor CANNOT (403) |
| --- | --- |
| Sign in; "Keep me signed in on this phone" is ON by default (like ASHA and JPHN) | Onboarding, ASHA roster, geography, batches, user management, device revocation for others |
| Open the staff household page `/staff/hh/{code}` for houses in their sites (scan the QR) | Work queues, ward water, data-quality actions |
| **Register this house**: consent, head's name / phone / house name / landmark, GPS, bottle, survey set (Essential / Priority / Full / add-on), Save and exit, Continue survey, offline queue | Epidemic verification, follow-ups, approvals; IDSP; queries inbox (helpdesk); programmes |
| Link bottles, capture location, add members, add-on answers (`/api/hh/{code}/...`) | Brain, portals, dashboard summaries, records and exports (including the NIO-format download) |
| See their own registrations and the houses of each ward in their sites, with names and phones (`GET /api/my/survey`) | Admin pages, audit log, passcodes |

After sign-in the dashboard opens a single **Field survey** tab: "Scan the house QR sticker", a code box, *My
registrations* (date, house, head, phone, form, bottle, location) and *Houses in the ward* (pick the ward). It is
enforced on the server by an allow-list (`app/security.py` `SURVEYOR_PATHS`): a surveyor token answers only on the
routes the field work needs, whatever the other role lists say. Scope: `sites` as for every role; `*` (recommended)
means all wards. With site codes, the surveyor lists every ward of each LSGI that has a ward in one of those sites.

Accounts in bulk (console; passwords never printed; re-running the same file changes nothing):

    docker compose exec -T app python -m tools.bulk_users <<'EOF'
    username,full_name,role,password,sites
    nio.field01,NIO field staff 01,surveyor,a-long-password-1,*
    nio.field02,NIO field staff 02,surveyor,a-long-password-2,*
    EOF

Username `[a-z0-9._-]{3,60}`, role from `app.security.ROLES`, password at least 10 characters, `sites` optional
(default `*`). An existing user is updated (name, role, sites, re-activated, failed logins and lockout cleared); a
changed password is reset and signs that user out of every device. Any invalid row: nothing is saved and the problems
are listed. `--dry-run` checks without saving.

## 4. Flows

### Before sampling (admin / coordinator, Households & samples tab)
1. Upload the **geography CSV** (district, LSGI, wards; optional `site_code` maps each ward to a project site so
   site-restricted users see its households).
2. Create a **household batch** for a ward (house numbers are reserved; overlaps are refused) and print the
   stickers: `python -m tools.stickers kl 07 045 012 1 120`.
3. Create a **bottle batch** and print the paired labels: `python -m tools.field_pack bottles 1 300 --year 26`.

### Sampling day
- **Phone (staff page, no ODK app):** scan the wall sticker with the phone camera; it opens `/h/{code}`. A signed-in
  phone sees a big *Staff: open the staff page / Register this house* button (otherwise "Staff login"), leading to
  `/staff/hh/{code}`. Tap **Register this house**: the step-by-step registration (section 7a) records consent,
  survey set (Essential / Priority / Full, or add-on only), household, bottle, the GPS and saves it all in one call
  (or part-way with *Save and exit*; *Continue survey* later asks only what is pending, section 7c). For an already registered house
  the same button updates it; the page also keeps *Capture location here*, *Link a water sample* and *Add member*.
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
they export as typed. Options MAGICS added from JMP 2018 / NFHS-5 and Kerala practice
(for example RO/UV purifier, twin leach pits, soak pit, "Don't know") are in `GUESSED` too, and three MAGICS extras
(well protected, toilet shared, handwashing place observed) are asked but never exported to NIO; see
`docs/SURVEY_OPTIONS_RATIONALE.md`.

## 7a. Registering a house from the web staff page (`POST /api/hh/{code}/register`)

The owner's field flow, for ASHAs (and every field role) on a cheap Android phone, Malayalam and English, with no
ODK app. Field steps for the team are in `docs/FIELD_DAY_GUIDE.md` section 2a.

**What happens on the phone** (`web/register.js`, loaded by the staff page)
1. *Register this house* records the device time at once and asks the server for its time (`GET /api/time`, skipped
   when offline); the GPS starts in the background (`watchPosition`, high accuracy, best reading kept, about 20
   seconds, accuracy shown in a chip). The form does not wait for the GPS.
2. Steps: consent (no -> refusal only) -> survey set (section 7c: Essential, Priority, Full; small link for add-on
   only) -> household (the set's questions of: name, phone with 10-digit check, house name, landmark, flat or shared
   building, people, under 5, 60+) -> bottle (camera scan with `BarcodeDetector` where the phone has it, photo
   decoded on the phone or by `/api/bottles/decode`, or typed with the check digit verified) or "no sample" -> NIO's
   questions of the set, one section per screen -> MAGICS add-on -> location (only if
   the GPS is refused, unavailable or worse than 50 m: "Capture location now" at the entrance, or save without) ->
   review with Edit buttons -> save -> done (summary, reminder to stick the slip copy and fill the ward sheet row,
   *Next house* opens the camera on the next QR).
3. Questions, options, relevance and constraints come from `GET /api/survey/spec` (`app/survey_spec.py` for the
   household and add-on questions, `app/nio_schema.py` for NIO's), the same definitions `forms/build_forms.py` uses
   for `obs_household_survey`, so ODK and web cannot drift apart. The relevance strings are ODK XPath; `register.js`
   evaluates them with the same small evaluator as `nio_schema.evaluate` (the end-to-end test checks both agree).
4. The draft lives in memory and `sessionStorage` (a call or a screen lock loses nothing; *Continue the unfinished
   registration*). On save the submission goes first into a `localStorage` queue, then is sent; if the network
   fails it waits ("1 waiting to send" badge) and is retried on `online`, every 30 s and when a page opens. Rejected
   submissions (for example a 422) stay in the queue marked "needs attention" with *Edit* and *Delete*.

**What the server does, in one transaction** (`app/ext_register.py`)
- Ward scope as everywhere: an ASHA only for her wards (403 otherwise); unknown code 404 (and a `bad_code` issue);
  bad check digit 422.
- Idempotent on the client's `submission_id` (`web-<id>` is the add-on row's and the survey's `instance_id`): a
  repeat returns the first result with `duplicate: true`; the same id for another house is 409. A second
  registration of the same house by the same person on the same day replaces the first (one survey, one add-on row).
- Consent no: an add-on row with `consent = false` and the visit times only. The house is not activated; no names,
  location, answers or bottle are stored.
- Otherwise: `activate()` (status active, sticker status, flat / building, PII into `household_pii`), the phone
  location through `apply_phone_location()` (<= 50 m clears "pending", worse is kept and flagged `gps_poor`, none ->
  `location_pending`; a reading taken more than 10 minutes before the visit started is ignored), `link_bottle()`,
  `wash_survey.save_survey()` with `form_scope` full or addon_only (so the NIO-format export and NIO de-duplication
  are exactly as for ODK), the add-on row (members, under 5, 60+, sharing, main source, illness, days lost) with the
  visit metadata in `data.visit` (device and server start times, GPS status and best accuracy, form scope, bottle,
  JMP ladder placement).
- Answers are checked against the spec: irrelevant answers dropped, unknown options, out-of-range numbers and missing
  required answers -> 422 with the list of fields; nothing is half-saved.

**Options review.** NIO's options were reviewed against the JMP 2018 core questions and NFHS-5; added and guessed
options, the MAGICS extras and the reasons are in `docs/SURVEY_OPTIONS_RATIONALE.md`.

## 7c. Survey sets, "Save and exit", pending questions and "Continue survey"

Owner's request (Dec 2026): a house is often not finished in one visit. **What the field user sees**
- Right after consent, three big buttons (Malayalam under English): **Essential (≈5 min)**, **Priority survey**
  (NIO's suggested set + Essential), **Full survey** (every question), and a small link *NIO already filled their
  app – add-on only*. The household step and the questionnaire then show only the chosen set's questions
  (follow-ups only when they apply). The sets are named lists in `app/survey_spec.py` (`TIERS = {"essential": [...],
  "priority": [...]}`, field names; Essential ⊂ Priority ⊂ Full, checked at import) and are served in
  `/api/survey/spec` as `tiers`: edit them there only.
- **Save and exit** on every step after consent (first visit, continue and edit): saves everything answered so far
  through the same `POST /api/hh/{code}/register` (`partial: true`, so nothing is required, and the same offline
  queue); the done screen says "Saved. N questions left for a later visit."
- The staff household page shows **"Survey: X of Y done · Z pending · last visit <date> by <user>"** (plus "saved
  part-way" when the last visit ended with Save and exit) and, when anything is pending: **Continue survey: all
  pending (Z)**, **Complete Priority set (n)** (when priority questions are pending and fewer than all), **Add NIO
  questions** (add-on-only houses), and a **Review / edit answers** link. Continue opens the same stepper with only
  the pending questions, grouped by section, each step with Save and exit; answered questions are never asked again
  (Review / edit shows every answer and sends only what changed). Next does not force answers on a continue visit:
  whatever is skipped stays pending.
- **Houses with pending questions** (`GET /api/survey/pending`): on the surveyor's *Field survey* tab and the
  *ASHA / field* tab (ASHA home; also coordinator / admin): an ASHA sees her wards, a surveyor their scope, a
  coordinator / admin everything; most pending first, with the priority count, set, last visit and who. `?ward_id=`
  narrows to one ward of the caller's scope (403 outside it); non-field roles get 403.

**Data model** (`app/ext_survey_answers.py`; tables created by `init_db`)
- `survey_answer` (hh_id, field) -> latest value, answered_at, answered_by, source (web | odk | migrated), visit id.
- `survey_answer_log`: every value ever given with the previous value (audit / history).
- `survey_state`: the set chosen at the first visit (`essential | priority | full | addon`), `nio` (NIO questions
  apply: every set except add-on, or after *Add NIO questions*), consent, first / last visit, by whom, last visit
  partial, number of visits, `migrated_at`.
- Names, phone, house name and landmark never go into these tables (still `household_pii`); the head's name counts
  as answered when `household_pii` has it.
- **Pending is computed, never stored**: required questions of the CURRENT spec (`survey_spec.BASIC + ADDON`, and
  `nio_schema.FORM_QUESTIONS` when `nio`) whose relevance is true on the household's merged answers, minus the
  answered ones. A question added to the spec later is pending for every house at once; a later answer that makes
  follow-ups relevant makes them pending; a follow-up whose parent is unanswered waits for its parent (same rule in
  `register.js`). Optional questions (phone, house name, landmark, flat number, "If other, specify") are never
  counted. The set chosen only decides what is asked first: an Essential house still has every other question
  pending (Priority ones counted separately for *Complete Priority set*).
- Every visit still writes its add-on row (`addon_response`, `instance_id = web-<submission id>`, visit metadata in
  `data.visit`, `form_scope` full | addon_only | continue, `survey_set`, `partial`): a continue visit adds a row
  holding the household's merged add-on values.
- **NIO survey row**: the household's latest `wash_survey` row (form_scope full) is kept equal to the merged NIO
  answers; an add-on house that opts into NIO gets one on that visit. NIO de-duplication is unchanged.
- **Migration** of databases from before this change: at start-up (`ext_survey_answers.startup()`, called from
  `main.lifespan`) and lazily on first use, every household with add-on or full survey rows but no `survey_state`
  is rebuilt from those rows in time order (add-on columns, NIO answers, sticker / flat / building from the
  household; "flat or shared building?" is inferred from flat / building present). Idempotent.
- **ODK**: after an `obs_household_survey` / `obs_tag_house` / `obs_office_entry` submission is ingested, its
  answers merge into the same per-household answers (`refresh_from_submission`), filling pending questions; an older
  submission (by submission time) never overwrites an answer given later. A full ODK survey turns `nio` on.

**NIO export** (`/api/export/nio-format.xlsx|.csv`): NIO's columns and values unchanged, one new column at the end,
**Survey status** = `complete` (every applicable NIO question answered) or `partial`. One survey per household
(merged answers; Timestamp and Date of its latest full survey row), one row per bottle linked by any of its survey
visits. Add-on-only houses are not in the export (as before) unless they opted into NIO.

**Tests**: `tests/test_survey_pending.py` (sets, save and exit, continue, idempotent retries, spec change, relevance
follow-ups, list scoping, export partial / complete, ODK merge, old-style database migration);
`tools/e2e_pending_flow.py` (Playwright, phone: Essential -> Save and exit -> Continue -> complete; screenshots and
`Pending_flow.pdf`; `OBS_E2E=1 pytest tests/test_register_e2e.py`).

## 7b. Staying signed in on the phone (device sessions)

ASHAs sign in once. The sign-in screens have **"Keep me signed in on this phone / ഈ ഫോണിൽ ലോഗിൻ ആയി തുടരുക"**, ON by
default for ASHA, JPHN and surveyor (`OBS_REMEMBER_DEFAULT_ROLES`), OFF by default for admin, coordinator and the others (they
can tick it). With it on (`app/ext_devices.py`, `web/auth.js`):
- the server keeps a `device_session` row (user, device label such as "Android phone, Chrome", created, last used,
  expiry) and sets an **httpOnly, SameSite=Lax cookie** (Secure on HTTPS, path `/api/auth`) with a random token
  (only its hash is stored);
- pages get a short access token (60 minutes, `OBS_DEVICE_ACCESS_MINUTES`) and renew it silently through
  `POST /api/auth/refresh`; the session expiry rolls forward on every use (180 days, `OBS_DEVICE_SESSION_DAYS`);
- every request with such a token is checked against the session row, so revocation is immediate.

Revocation: *Sign out* ends that device (`POST /api/auth/logout`). Admin and coordinator can **Sign out all devices**
for a user (ASHA roster on `/onboarding`, or the Admin tab; `POST /api/admin/users/{username}/devices/revoke-all`;
coordinators cannot sign out an admin). A password reset (saving the user again) revokes all sessions; changing your
own password signs out your other devices; a disabled user is refused at the next request or refresh.
Short sessions (box unticked) are the earlier 8-hour token, unchanged.

**Security note: lost phone.** A signed-in phone opens the staff pages of the ASHA's wards (with names and phones)
without a password. If a phone is lost, stolen or handed over, **call MAGICS at once**: the coordinator taps
*Sign out all devices* for that ASHA. Saved registrations still waiting on a lost phone are lost with it.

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
| `app/survey_spec.py` | Household and add-on questions, source kinds, symptoms; `spec()` for the web form (with nio_schema) |
| `app/ext_register.py` | `GET /api/survey/spec`, `GET /api/time`, `POST /api/hh/{code}/register` (sets, save and exit, continue) |
| `app/ext_survey_answers.py` | Merged per-household answers, history, pending questions, migration, `GET /api/hh/{code}/survey`, `GET /api/survey/pending` |
| `app/ext_devices.py`, `web/auth.js` | "Keep me signed in": device sessions, refresh, logout, sign out all devices |
| `web/register.js`, `web/staff_hh.css` | The registration flow on the staff page; offline queue |
| `tools/e2e_register_flow.py` | Playwright walk-through on a phone viewport (GPS allowed / refused, offline save); screenshots + PDF |
| `tools/e2e_pending_flow.py` | Playwright: Essential set -> Save and exit -> Continue survey -> complete; screenshots + PDF |
| `tests/test_register.py`, `tests/test_device_sessions.py` | Registration endpoint and spec; device sessions |
| `web/h.*` | Public page; `web/staff_hh.*` staff household page; `web/app.js` *Households & samples* tab |
| `forms/build_forms.py` | `obs_tag_house`, `obs_office_entry`, `obs_household_survey`; `obs_water_sample` accepts W codes |
| `tools/stickers.py kl ...` | Household QR stickers; `tools/field_pack.py` bottle label pairs, add-on paper form, household slip |
| `tools/seed_public_content.py` | Health tips (`--demo` adds a demo ward, house `KL-07-045-012-0234-4` and bottle `W26-000123-5`) |
| `tests/test_e2e_household.py` | One mock family through the whole design (fresh database) |
| `tests/test_household_survey.py` | Combined form, ingest, NIO-format export, NIO duplicate marking |

### API summary
Staff (login token): `GET /api/hh/{code}`, `POST /api/hh/{code}/register|activate|location|samples|members|addon`,
`GET /api/survey/spec`, `GET /api/time`, `GET /api/my/survey`, `GET /api/hh/{code}/survey`, `GET /api/survey/pending` (field roles), `POST /api/auth/refresh|logout`, `GET /api/auth/devices`,
`GET /api/admin/users/{username}/devices`, `POST /api/admin/users/{username}/devices/revoke-all`,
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

## 7d. Who may collect in which ward; changing a ward's ASHA

- **Field work anywhere in the panchayat.** An ASHA may scan and work on ANY house of her own panchayat (LSGI), not only
  her assigned wards (`require_field_access`, app/onboarding_scope.py): open the house, register it, fill or continue
  the survey, link a bottle, save the location, give the passcode. NIO surveyors (sites `*`) work everywhere. Every
  answer, visit and change keeps who entered it and when (survey_answer_log, add-on rows); a visit by an ASHA outside
  her own wards is marked `outside_own_ward: true` in the visit record.
- **Lists stay with the ward.** House lists (names, phones), pending lists, alerts, queries and the ward-review queue
  still show an ASHA only her own wards (`ward_scope` / `require_ward`). AI summaries and epidemic tasks are unchanged.
- **The ASHA belongs to the ward, with dates.** Houses link to wards, not to people. Onboarding → ASHA roster →
  "Change a ward's ASHA" (or the "Change ASHA" button on a ward row of the Geography tab), API
  `POST /api/onboarding/wards/{ward_id}/change-asha` {asha_name, asha_phone, username?, password?, keep_backups}:
  ends the ward's primary ASHA assignment (asha_ward_history with today's date and who changed it), assigns the new
  ASHA (new account if new), keeps backups unless told not to, and deactivates the previous ASHA's account only if she
  has no ward left (her devices are signed out). Everything she entered stays credited to her. Same rules as a one-ward
  roster upload in replace mode.
