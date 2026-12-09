# One Health Observatory platform (first deployment: Kerala Coastal One Health Observatory)

**One build, any observatory.** Place, languages, phone format, time zone, standards, role names, national
programmes, branding and which modules run come from a deployment profile (`profiles/<id>/profile.yaml`, chosen by
`OBS_PROFILE`; default `kerala-coastal`). See [docs/DEPLOYMENT_PROFILES.md](docs/DEPLOYMENT_PROFILES.md),
[docs/DEPLOY_ANYWHERE.md](docs/DEPLOY_ANYWHERE.md) and [docs/PORTABILITY_AUDIT.md](docs/PORTABILITY_AUDIT.md).
An example second profile, `lake-victoria-riverine` (Kenya, invented partners), shows the same build running elsewhere.

Field data collection, linked water–health database, analytics and role-based dashboards for the
CSIR-NIO × MAGICS / CEDAC Aquadip© project and the longer-term Observatory.

## How it fits together

```
 Phones (ODK Collect, offline)           NIO lab / Aquadip©        Open-Meteo + tide table
   4 forms, Malayalam + English             results CSV               weather, tides
            │ sync when online                   │                        │
            ▼                                    ▼                        ▼
      ODK Central  ──── every 15 min ────►  Observatory API  ◄──── scheduled jobs
     (self-hosted)                          (FastAPI + PostgreSQL)
                                                  │
                                                  ▼
                         Dashboard: master · ASHA · ward · scientist · advisories · admin
```

- **ODK** handles what is hard in the field: offline saving, upload when a phone reaches wifi,
  validation, QR scanning, voice and Manglish typing through the phone keyboard.
- **The Observatory** owns the data model. Everything is keyed by printed sticker IDs:
  person `OBS-P-000123`, household `KL-07-045-012-0234-4` (QR sticker on the wall; older `CVB-014` still works),
  water-sample bottle `W26-000123-5` (older `WS-000123` still works).
- A custom phone app can replace ODK later without losing data: it would write to the same tables.

## What is in this folder

| Path | What it is |
| --- | --- |
| `forms/build_forms.py` | Builds the ODK forms (`forms/dist/*.xlsx`), all validated with ODK Validate |
| `forms/sites.csv` | The site list attached to every form. Edit this, not the forms, when sites change |
| `app/` | API, database models, ODK sync, analytics, rules |
| `web/` | Dashboard (plain HTML, CSS and JavaScript; no external libraries or fonts) |
| `tools/` | QR stickers, demo data, site publishing, user creation, scheduled jobs, data dictionary |
| `tests/` | Automated tests (`python -m pytest -q tests`; pass on SQLite, PostgreSQL 16 for the core) |
| `deploy/`, `Dockerfile`, `docker-compose.yml` | Production deployment for the NIO server |
| `templates/csv/` | CSV templates for paper days (add-on questions, lab results, NIO export mapping) |
| `docs/` | Deployment, security and audit notes, field guides, household QR module, data dictionary |

## The forms

| Form | Used by | Purpose |
| --- | --- | --- |
| `obs_camp_registration` | Welcome desk, waiting-area volunteers | Consent, IDs, household water and sanitation, TDS, recent illness, health history |
| `obs_camp_station` | Measurements, eye, dental, geriatric (MSW) and doctor stations | One form; each phone is set to its station once |
| `obs_household_visit` | ASHAs and volunteers, between camps | Illness counts, referral follow-up, elder checks, advice given |
| `obs_water_sample` | NIO team, citizen scientists | Sample bottle ID (W or WS code), GPS, field readings, Aquadip© result and photo |
| `obs_tag_house` | Field team on site | Scan the household QR sticker, one-tap GPS, sticker status, household details, bottles, MAGICS add-on questions |
| `obs_office_entry` | Office staff | The same, typed from the paper form; never takes a location |
| `obs_household_survey` | Field team (on site) or office staff (typing paper) | The combined household form for every visit, with or without a water sample: full (all of CSIR-NIO's household WASH survey questions plus the MAGICS questions) or MAGICS questions only; shared with NIO through `GET /api/export/nio-format.xlsx` |
| `obs_report_diarrhoea` | ASHAs, volunteers, ward members | Scan the door sticker, pick or add the person, report diarrhoea and days lost |
| `obs_report_health` | ASHAs, volunteers, ward members | Same, for other illness (water-related or not) |
| `obs_report_onehealth` | Anyone in the field | Sick or dead animals, dead fish, rats, mosquito breeding, flooding, water changes |
| `obs_idsp_s` | ASHAs, JPHNs, medical officers | IDSP Form S: one person with an IHIP syndrome, or a weekly nil report |

Camp registration adds each person to a **household list on every phone** (an ODK entity list), so the
report forms can show "who in this house is ill?" offline. A person added in a report joins the list too.
Admins can add more report forms from the Admin tab (start from `forms/dist/report_form_template.xlsx`)
and choose which dashboard roles see each form's reports.

## IDSP module

A separate **IDSP surveillance** tab for the Integrated Disease Surveillance Programme team, on the same
database (details in [docs/IDSP_MODULE.md](docs/IDSP_MODULE.md)):

- **IDSP Form S** (`obs_idsp_s`) for ASHAs, JPHNs and medical officers: IHIP Form S syndromes, nil reports,
  household sticker, GPS, water source and days lost. Entries count as verified.
- **Community signals:** illness reported by volunteers, ward members and camp doctors is captured
  automatically, linked to the same episode, and waits for an IDSP worker to confirm it. Unverified signals
  never enter IDSP counts, exports or outbreak alerts.
- **Forms S, P and L** in the IHIP layout (male and female, up to 5 and over 5 years), reporting completeness
  with nil reports, CSV export of the weekly form and the line list.
- **Alerts** with a named owner and closure: diarrhoea and jaundice clusters (500 m), suspected cholera and
  bloody diarrhoea under 5, admissions and deaths, a leptospirosis signal, contaminated water next to
  water-borne illness, and rises above the ward's own baseline. The District Surveillance Officer sets the thresholds.
- **Roles:** `jphn`, `mo` (medical officer), `dso` (no names), `lab`. Demo data: `python -m tools.seed_idsp_demo`.

## Wave 1 One Health modules

NIO coastal water science, animal health and the joint One Health core (Event Desk, joint review, AMR,
governance) on the same database: start at `/oh`. Details and the partner placeholders still to confirm are in
[docs/WAVE1_ONE_HEALTH.md](docs/WAVE1_ONE_HEALTH.md).

## Household QR module

Each home gets a permanent QR sticker; water-sample bottles carry paired barcodes that join our household to
NIO's app record and to the lab result. Location is captured on site with one GPS tap (or taken from NIO's
export). Scanning the sticker opens a public page with **ward-level** water results, approved alerts and health
tips; the family's own results open only after a phone OTP. Staff use `/staff/hh/{code}` and the
**Households & samples** tab (batches, CSV imports, work queues, ward water). Details:
[docs/HOUSEHOLD_QR_MODULE.md](docs/HOUSEHOLD_QR_MODULE.md); sampling days: [docs/FIELD_DAY_GUIDE.md](docs/FIELD_DAY_GUIDE.md).

## Camps, onboarding and the epidemic engine (wave 2)

Three pages sit beside the dashboard (links in the dashboard's tab bar, shown by role):

| Page | Who | What |
| --- | --- | --- |
| `/onboarding` (Onboarding / ഓൺബോർഡിങ്) | admin, coordinator | Register camps and projects (IDs like `C-07-261213-1`), add LSGIs by Kerala LSGD code, ward names CSV, ASHA roster CSV (accounts with one-time passwords), custom fields; **Geography changes** tab: rename / switch off wards, delimitation with an old-to-new mapping (dry run, apply, ward review), ASHA edits, ward history ([docs/HOUSEHOLD_QR_MODULE.md](docs/HOUSEHOLD_QR_MODULE.md)) |
| `/station-import` (Camp station import) | import: admin, coordinator, doctor; camp summary (counts): every signed-in role; follow-up list with names and phones: PII roles (an ASHA sees only her wards) | Registration register and counter tick-sheet uploads (check file, then confirm), camp summary, referral follow-up list. Workflow: [docs/SCAN_TO_EXCEL.md](docs/SCAN_TO_EXCEL.md) |
| `/epidemic` (Epidemic response) | admin, coordinator, scientist, doctor, asha, jphn, mo, dso, ward, medcol | Weekly ward threat ranking, rules-drafted response plans (MO approves; DSO too for DSO-level alerts), tasks, follow-ups, situation reports, playbooks. [docs/EPIDEMIC_ENGINE_BUILD.md](docs/EPIDEMIC_ENGINE_BUILD.md) |

- **ASHA accounts** come from the roster upload (username `asha` + phone). The one-time password is shown once to
  the coordinator, stored only as a hash, and must be changed at first sign-in: until then the server answers
  only `/api/me` and the password endpoints, and the dashboard and staff page show only the change-password form.
- An ASHA on the roster sees only the households of her wards (staff page, *My households*, queues, epidemic tasks,
  camp follow-up list). Her landing tab shows **Follow-ups due** and **My households**.
- The staff household page (`/staff/hh/{code}`) shows the house's open verification and follow-up visits and
  records them (day 3 / day 7: outcome, days ill, workdays and school days lost, care). Activation takes an
  optional WhatsApp number (the family's consent for the one-time code by WhatsApp; see
  [docs/OTP_SETUP.md](docs/OTP_SETUP.md)).
- A public illness report (QR page, after the OTP) creates the ASHA's verification task at once.
- Public ward level: `GET /api/public/epidemic/ward/{ward_id}` (level and advice only, rate-limited).

## The Brain (all modules in one queryable layer)

Every module (households, water, camp counters, registration, IDSP, illness reports, WASH survey, weather, epidemic
engine, onboarding) declares its observation codes in one file under `app/brain/modules/`; the engine copies their
coded values (ids only, never names or phones) into one observation store, hourly and on demand. One endpoint,
`POST /api/brain/query`, answers measures × group-bys × filters × cohorts across modules with role visibility and
small-cell suppression; `GET /api/brain/catalog` drives filter UIs and sliders. Outside data joins by CSV/XLSX
upload or partner API keys, and two experimental models (ward-week water-borne illness baseline, household risk
score) write back as observations. Details: [docs/BRAIN_ARCHITECTURE.md](docs/BRAIN_ARCHITECTURE.md).
`python -m tools.jobs brain [--full]` refreshes by hand.

## Stakeholder portals

Role-routed pages over the Brain: `/portal/magics` (admin, coordinator), `/portal/health` (MO, JPHN, doctor, medical
college), `/portal/dso` (DSO, no names), `/portal/nio` (scientists) and `/portal/ward` (ward members; LSGI view for
coordinators). Each role lands on its own home (`/portal`); the dashboard shows a "Portal" link and can open it after
sign-in. A reusable explorer (measures, group-bys, filters with sliders, cohorts, SVG charts, CSV, shareable links) is
built from the catalog. ASHAs keep their landing with "My wards at a glance"; households see a history of their water
results and advice. Details and how to add a preset view: [docs/PORTALS.md](docs/PORTALS.md).

## Workdays lost

Every illness report asks the same questions: days ill, the person's usual work, days unable to work,
school days missed and days a family member stayed home to care. The Household reports tab adds these
up for water-related illness (water-borne, water-washed, water contact and mosquito-borne), by site and
type, per 1,000 people registered, and in rupees once an admin sets a daily wage.

Site and role carry over from each phone's last form, so they are set once per day.

## Malayalam

Forms, dashboard messages and advisories carry Malayalam for accessibility. Malayalam text is a
machine-assisted translation; English is the reference, and every screen says so. With a Sarvam AI
key in `.env` (`OBS_SARVAM_API_KEY`), messages the team writes on the Advisories tab are translated
automatically. Only team-written message text is sent to Sarvam, never personal data.

## Try it on a laptop (demo data only)

```bash
pip install -r requirements.txt
python -m tools.seed_demo --reset          # dummy data; refuses to run in production
python -m tools.seed_public_content --demo # health tips + a demo ward and household for the QR page
uvicorn app.main:app --port 8000           # open http://localhost:8000
```

Demo household: http://localhost:8000/h/KL0704501202344 (public page) and
http://localhost:8000/staff/hh/KL0704501202344 (staff page). On a laptop the OTP is printed in the server log.

Demo logins: `admin`, `coordinator`, `scientist`, `doctor`, `asha`, `ward`, `jphn`, `mo`, `dso`, `lab`;
password `demo-password-2026`.

## Partner DEMO / TRAINING site

`bash deploy/demo_on.sh` on the VPS starts a separate demo (own SQLite database and network, re-seeded nightly with the
invented Edavanakkad scenario, a DEMO / TRAINING banner on every page) at `https://demo.201-18-199-220.sslip.io`, with
a login per stakeholder role, a showcase household (phone 9000000001, passcode VYPN-2K26) and the household help desk
(questions, incident and symptom reports; staff **Queries** inbox at `/queries`). Details: [docs/DEMO.md](docs/DEMO.md).
Locally: `python -m tools.seed_demo --reset --scenario edavanakkad`; QR card: `python -m tools.demo_qr_card`.

## Common tasks

```bash
python -m tools.stickers person 1 240              # person ID stickers OBS-P-000001..000240
python -m tools.stickers household CVB 1 120       # household stickers for site CVB
python -m tools.stickers sample 1 480              # water sample bottle labels (legacy WS codes)
python -m tools.stickers kl 07 045 012 1 120       # household QR stickers for a household batch (KL codes)
python -m tools.field_pack bottles 1 300 --year 26 # paired bottle labels W26-000001.. + register CSV
python -m tools.field_pack addon                   # MAGICS add-on paper form (also: slip, all)
python -m tools.seed_public_content                # season health tips for the public QR page (idempotent)
python -m tools.publish_sites forms/sites.csv      # new site list → ODK Central and the database
python -m tools.create_user anas "Dr. Anas Abdulaziz" scientist
python forms/build_forms.py forms/dist             # rebuild the forms after a question change
python -m tools.publish_forms                      # publish all forms to ODK Central (inside the app container)
python -m tools.seed_edavanakkad                   # Edavanakkad GP (G07036): 16 wards + camp C-07-261213-1 (idempotent)
python -m tools.camp_pack all                      # camp print pack: case sheets, OP stickers, counter sheets, register
python -m tools.camp_pack stickers 1 400           # OP stickers only (also: case-sheets, counter-sheets, register, templates)
python -m tools.camp_pack water-reports --from 2026-12-07 --ward 3   # household water reports + ASHA call list (PDF)
python -m tools.validate_extraction station_eye.xlsx --camp C-07-261213-1 --registration registration.xlsx
python -m tools.epidemic_tabletop                  # epidemic engine gate exercise on a temporary database
python -m tools.jobs rules                         # hourly: advisories, IDSP signals/alerts, epidemic engine, OTP purge
python -m tools.jobs epidemic --rank               # epidemic engine only, forcing this week's ranking
python -m tools.data_dictionary                    # refresh docs/data_dictionary.md
python -m pytest -q tests                          # run the tests
```

## Roles

| Role | Sees |
| --- | --- |
| admin | Everything, users, audit log |
| coordinator | All views except user management; runs sync and rules |
| scientist | Master dashboard, statistics, models, de-identified records and exports, lab and tide uploads |
| doctor | Master dashboard, field tasks, approves or rejects every advisory |
| asha | Tasks for their own sites (or, once on the ASHA roster, their own wards) with names and phones, follow-ups due, my households, approved messages to send |
| ward | Decisions for their wards, risk summary, counts of vulnerable elders (no names) |
| medcol | Medical college Family Adoption Programme: dashboard, follow-up tasks with names for its adopted sites, household reports, de-identified records and exports |
| jphn | IDSP tab: verifies signals (escalations come here), acts on alerts; names shown |
| mo | IDSP tab: verifies, enters Form P and lab results, exports; master dashboard; names shown |
| dso | IDSP tab: alerts, thresholds, weekly forms and exports; master dashboard; no names |
| lab | IDSP tab: enters laboratory results for verified cases; no names |

Users can be restricted to a list of site codes (KL households take their site from the ward's `site_code`).

Household QR module: admin and coordinator create batches, upload geography, NIO and add-on files and confirm NIO
matches; asha, doctor, jphn and mo activate houses, capture locations, link bottles and members; scientist, dso
and medcol can view households (names only for PII roles). The public QR page needs no login.

Wave 2: onboarding is for admin and coordinator; camp imports for admin, coordinator and doctor; the camp
follow-up list for PII roles; epidemic plans are edited by the MO (admin too), approved by the MO and, for
DSO-level alerts, the DSO; only the DSO changes ranking weights, approves situation reports and declares an outbreak.
