# DEMO / TRAINING site

A separate copy of the Observatory filled with **invented** Edavanakkad data, for partners to explore and train on
before the real go-live (11 Dec 2026). It has its own SQLite database, its own docker network and its own volume. It
never touches the real database (real water samples start on kcoh.in on 7 Dec). Every page shows a
**DEMO / TRAINING: invented data** banner. The data is rebuilt every night, so anything you change disappears the next
day.

- Address: `https://demo.201-18-199-220.sslip.io` (and `https://demo.kcoh.in` once its DNS record points to the VPS)
- Turn on or refresh: `cd /opt/observatory && bash deploy/demo_on.sh`
- Turn off: `bash deploy/demo_off.sh` (add `--purge` to delete the demo volume as well)
- Logins: printed by `demo_on.sh`. They are also kept in the demo volume (`/srv/observatory/uploads/demo-logins.txt`).
  To see them again, run `docker compose --profile demo exec -T demo cat /srv/observatory/uploads/demo-logins.txt </dev/null`

## What is in it (the Edavanakkad scenario)

`python -m tools.seed_demo --reset --scenario edavanakkad` (code: `tools/demo_scenario.py`). The demo container runs
this every 24 hours. It uses a fixed random seed, so the data is the same every night for a given seed date (the day it runs;
`demo_scenario.run(today=...)` sets it), and it takes about 30 s on one CPU. Every record goes through the real code: the API with each stakeholder's own token (so role checks apply),
the ODK ingesters for phone forms, and the CSV and Excel imports. Direct inserts are used only where no endpoint
exists: weather rows, the FHC contact and the camp's ward events.

| Area | What you will find |
| --- | --- |
| Geography | Ernakulam, Edavanakkad GP (G07036): the 16 real 2025 ward names (Kadappuram … Kannuppillakkettu), one project site per ward (`ED01`-`ED16`), laid out north to south along the Vypin strip (lat 10.075-10.105, lon 76.200-76.225). Camp C-07-261213-1 is on 13 Dec 2026 at SP Sabha LP School, 9 am to 2 pm. |
| ASHAs | Fictional ASHAs: a primary ASHA in every ward and 2 backups, added by the roster upload (one-time passwords). The primary ASHAs of wards 11 and 14 are the demo logins. None of the real ASHA names or phone numbers from the panchayat website are used. |
| Households | 240 KL-coded homes (15 per ward, with the real ward digits). About 210 are active (tagged by GPS, some still waiting for a location, a few office-entered from paper). About 15 have not been visited yet. Four flats share one sump. Members follow an ageing coastal profile (about 22% are 60+). Each home has a WhatsApp choice and a passcode. All phone numbers are in the fake range 90000xxxxx. |
| Water | About 120 W26 bottles collected 4-6 days before the seed date. These are the combined household survey from ODK (the full NIO questions for about 60 homes, the add-on only for the rest) plus the NIO water-sample form (TDS rises towards the sea). CSIR-NIO's own export (Sample ID = bottle code, answer shares modelled on NIO's real export, no row copied) is matched by bottle, and two rows have no Sample ID (one GPS proposal, one unmatched). NIO lab results (dated 2-3 days before the seed date): about 35% coliform-positive and about 15% E. coli, with more in the low-lying, canal-side wards (6, 10, 14, 16). A few results are still awaited. |
| Camp | 182 OPs registered (about 75 linked to their homes by the 7-digit house number). All 10 counters are imported from tick sheets: HTN about 35% of adults aged 40+, DM about 20%, cataract in older people, ECG abnormal about 8%, Mini-Cog of 2 or less in about 10% of people aged 65+, and fall risk. Referrals feed the follow-up list. |
| IDSP / epidemic | A diarrhoea cluster in ward 14 (Vachakkal West), with heavy rain and a high tide 5-6 days ago. Five ASHA reports came from the phone, and four of them were verified by the ward ASHA. One case came through Form S from the JPHN. One family reported from the QR page and is still waiting for verification. The weekly ranking shows ward 14 as HIGH. An AI-drafted response is waiting for the MO's approval. Day-3 follow-ups are partly done. The playbooks are approved. |
| Programmes | Screening has run: presumptive TB candidates (cough of 2 weeks or more), the disaster vulnerability register and the senior care register. One NTEP enrolment is in "referred" (sputum to the demo DMC). There are no relief camps. |
| Help desk | About 25 household questions, incident reports and symptom reports in different states, some answered. |
| Brain | Refreshed at the end, and both experimental models have been run. |

Dates: the water timeline is relative to the seed date, so the demo always shows results: bottles collected 4-6 days
before (the three field days), NIO lab results 2-3 days before. The public ward water card therefore shows numbers (not
"collecting") and the showcase home's private page shows its own result. The camp keeps its real planned date,
**13 Dec 2026**: until then it is listed as an upcoming event on the public page; once the seed date is past 13 Dec it
is no longer listed and the camp data (OPs, visits, referrals) reads as a past camp. The cluster, the weather and the
help desk items are dated relative to "today", so they always look recent. The seed prints `seed_date`,
`water_collected` and `camp` (upcoming / past) with its counts.

## Who logs in as what

Each login has its own 12-character password. The password is derived from `OBS_DEMO_PASSWORD_SEED` (which
`demo_on.sh` writes once to `.env`), so it stays the same every night. Demo accounts never have to change their
password.

| Username | Role | Who |
| --- | --- | --- |
| `nio.scientist1`, `nio.scientist2` | scientist | CSIR-NIO team |
| `nio.lab1` | lab | CSIR-NIO lab |
| `asha.ward11`, `asha.ward14` | asha | ASHA (ward 11 Church, ward 14 Vachakkal West) |
| `ward.member11`, `ward.member14` | ward | Ward members (their own ward) |
| `dmo` | dso | District Medical Officer (district view) |
| `dso` | dso | District Surveillance Officer |
| `mo.fhc` | mo | Medical officer, FHC Edavanakkad |
| `jphn.fhc` | jphn | JPHN |
| `magics.coord1`, `magics.coord2`, `magics.coord3` | coordinator | MAGICS team |
| `magics.admin` | admin | MAGICS administrator |
| `magics.helpdesk` | coordinator | MAGICS query management team (Queries inbox) |
| `ima.doctor1`, `ima.doctor2` | doctor | IMA team |
| `ida.dentist1` | doctor | IDA (dental) team |
| `medcol.fap1` | medcol | Medical college Family Adoption Programme |

Every role lands on its own portal (`/portal`). ASHAs and lab use the dashboard.

## The household experience (showcase home)

- Showcase home: **KL-07-036-011-0007-0** (ward 11 Church), `/h/KL0703601100070`
- Phone **9000000001**, passcode **VYPN-2K26** (fixed, and printed on the card)
- The home has 5 members, a well-water result (coliform found, no E. coli, with boil-water advice; collected 4-6 days
  before the seed date), a camp visit
  (Annamma, OP 1, referred to ophthalmology for cataract, with a follow-up due), one answered question and one open
  question.
- Four more demo homes (wards 14, 3, 9 and 8) have seed-derived passcodes. These are listed in the credentials file.

The public page (`/h/<code>`, no login) shows the ward, alerts, water in the ward, season tips, the camp, the PHC and
ASHA contacts, and emergency numbers. It has buttons for **Report a symptom / illness**, **Report an incident**
(water contamination, mosquito breeding, garbage, flooding, dead animals, sewage overflow), **Ask a question**,
**Request a water test**, and **Login: phone + passcode**. After login, the private page shows the water results and
report, members, camp visits and referrals, follow-up visits, and the home's own questions and reports with their
status and staff replies.

Rules:
- If you are not logged in, a question or report is anonymous. It carries only the ward and an optional call-back
  phone number, and it never appears on that home's private page.
- If you are logged in, the question or report is tied to the home, and replies appear on the private page.
- A logged-in illness report also follows the existing epidemic path: an unverified signal, then the ASHA's
  verification task.
- Anonymous submissions use the public write limiter (per IP and per sticker), a daily cap of 10 per sticker, and a
  ward ceiling.

## Queries inbox (staff)

The inbox is at `/queries`, and it is also linked from the dashboard as "Queries". You can filter by status, type,
category, ward, age and assignee. You can assign an item, reply to it (the reply shows on the household's page when
the item came from a logged-in home), and change its status (new → in progress → answered / closed). Every action is
kept in the audit trail.

| Role | Sees | Can act |
| --- | --- | --- |
| admin, coordinator (incl. `magics.helpdesk`), mo, jphn | all wards (phones and household codes) | yes |
| dso | all wards, without phones or household codes | read only |
| asha | her wards | yes |
| ward member | own ward (by the ward's site), without phones or household codes | read only |

### Structured reports (who is ill)

- **Illness report.** Logged in: tick the household members who are ill (the page lists them from `/me/extra`, each
  with a `ref` = person id) and/or "someone else" (age group + sex). Anonymous: "how many people in the house are ill"
  and, for each, an age group (`u5`, `5_14`, `15_59`, `60p`) and sex; members can never be named. Then symptoms
  (fever, diarrhoea, vomiting, blood in stool, cough over 2 weeks, breathlessness, rash, yellow eyes, joint pain,
  headache/body ache, red eyes, dog/animal bite, other + text), onset (today / yesterday / 2-3 days / more than 3 days /
  a date), fever days, danger signs (drowsy, not drinking, little urine, fits, breathing difficulty, bleeding) and
  "seen a doctor?" (no / government / private / pharmacy / admitted + where). Any danger sign shows a red
  "call 108 / go to hospital now" box at once and a full-screen 108 message before the report is sent.
  Vocabulary: `app/symptom_report.py` (both languages).
- **Into IDSP (logged-in only).** One `report` row per person and syndrome (`symptom_report.conditions` ->
  `idsp._from_condition`: lws, lws_blood, jaundice, fever_lt7/ge7, fever_rash, fever_bleed, fever_altered, ili,
  cough_2w, cough_fever_2w, animal_bite; anything else = `other`, verified on the report). Members carry their
  person id, so three ill members are three unverified cases (a cluster), not one. A danger sign (or blood in the
  stool of a child under 5) makes the case urgent: verification within 24 h, first in the ASHA's list.
  Older clients (`ill_count`, `symptoms`, `days_ill`, `workdays_lost`) still work unchanged.
- **Question**: category, text, how to reply (on the page - logged in only -, phone call, WhatsApp, no reply) and a
  consent line; a number without consent is refused. **Incident**: type, where (this house / nearby / elsewhere in
  the ward + landmark), date seen. Photos: there is no public upload, the page says so.
- **Confirmation**: every submission answers with the reference number, what happens next and by when (symptoms:
  the IDSP verification hours, 72 h / 24 h with danger signs; questions 48 h and incidents 72 h, the help desk's
  working targets in `ext_queries.RESPONSE_HOURS`). **The 48 h / 72 h help-desk targets are placeholders, to be
  confirmed by MAGICS** (one dictionary to change; the confirmation text and the "within N days" line follow it). Logged in, it is listed at once under "My reports and questions".
- **Staff**: `hh_query.detail` (JSON) and `hh_query.danger` hold the structure (added to existing databases by
  `upgrade_schema`). The inbox sorts open danger-sign reports first and shows who is ill (names only for roles that
  see names), symptoms, onset, fever days, care, reply preference and incident place. Epidemic verification and
  follow-up tasks (`/api/epidemic/followups/due`, `/api/epidemic/hh/{code}/tasks`) carry a `report` block with the
  same details and `danger`, and danger-sign verifications come first.
- **Verify all for this household.** When one household has two or more pending verification tasks from the same
  report or visit (same QR report reference, otherwise the same reporting day; the task's `batch` key), the epidemic
  page and the staff household (QR) page show one "Verify all for this household (N)" / "ഈ വീട്ടിലെ എല്ലാം
  സ്ഥിരീകരിക്കുക (N)" action with the same three choices (confirmed / not a case / could not reach). It calls
  `POST /api/epidemic/verify-batch` `{task_ids, outcome, note}`: the same roles (admin, ASHA, JPHN, MO) and area checks
  as `POST /api/epidemic/verify/{id}` for every task; everything is checked before anything is saved (open
  verification tasks, one household, one batch); each task is then completed and audited on its own (`epi_log`
  "verified", with the batch's task ids). The single-task buttons stay. In the demo: the ward 14 family's QR report
  (two members) for `asha.ward14`, and the ward 11 danger-sign report (child and grandmother) for `asha.ward11`.

API: `GET /api/helpdesk/meta|items|items/{id}`, `POST /api/helpdesk/items/{id}/assign|reply|status`; public
`POST /api/public/h/{code}/ask|incident|symptom`, `GET /api/public/h/{code}/queries|me/extra` (household token).
Tables: `hh_query`, `hh_query_event` (`app/ext_queries.py`).

## The shareable QR card

`python -m tools.demo_qr_card [--url https://demo.kcoh.in] [--out DIR]` writes `demo_qr_card_a6.pdf` (an A6 card to
print) and `demo_qr_card.png` (1080 x 1350, for WhatsApp). The default output folder is `/home/claude/build/out/demo/`.
The QR points to `<OBS_DEMO_PUBLIC_URL>/h/KL0703601100070` and the card gives three steps in English and Malayalam
(scan, log in with 9000000001 + VYPN-2K26, ask or report), then shows where staff see the item (`magics.helpdesk`,
Queries inbox).

## How it is wired (docker-compose `demo` profile)

- `OBS_DATABASE_URL=sqlite:////tmp/demo.db` inside the container, on network `demo` only (no route to the real
  PostgreSQL).
- `OBS_ENVIRONMENT=staging` (the seed refuses to run in production) and `OBS_DEMO_MODE=1` (banner).
- `OBS_PUBLIC_BASE_URL` comes from `OBS_DEMO_PUBLIC_URL`. The OTP provider is `console`, so no real WhatsApp or SMS is
  ever sent.
- Volume `demodata` holds the credentials file and the demo uploads.
- The loop re-seeds, then serves for 24 hours, then repeats. If the seed fails it retries after 10 minutes.
- `deploy/demo_on.sh` builds and starts only the `demo` service, waits for its health check on 127.0.0.1:8001, and
  adds a Caddy block between `# BEGIN observatory-demo` / `# END observatory-demo` markers. It validates and reloads
  Caddy, and restores the backup if Caddy rejects the change. It is safe to re-run.
