# Epidemic engine: Phase 1 build notes

Built to `docs/EPIDEMIC_ENGINE_SPEC.md` (Phase 1, plus the owner's addition of QR reporting and follow-up).
The engine reads IDSP, household, water and weather tables and never changes them. The one exception is
verification: when an ASHA confirms a signal from her task list, the engine calls `idsp.verify()`, the same
function the IDSP tab uses. Its own tables are prefixed `epi_`.

## Files

| File | What it holds |
| --- | --- |
| `app/ext_epidemic.py` | Routes (`/api/epidemic/*`, the page at `/epidemic`, the public ward level) |
| `app/epidemic_models.py` | Tables `epi_run`, `epi_risk`, `epi_log`, `epi_playbook`, `epi_response`, `epi_task`, `epi_sitrep` |
| `app/epidemic_rules.py` | Priority diseases, weights, units (ward or legacy site), threat ranking, suppression, advice |
| `app/epidemic_response.py` | Playbooks, plan drafting, approvals, hand-over, Project Hub stub, follow-ups, sitreps, learning |
| `app/epidemic_draft.py` | `draft_text(context)`: the only drafting interface. Templates now; the place where a model would plug in |
| `app/epidemic_jobs.py` | Scheduled job: `python -m app.epidemic_jobs` (add `--rank` to force a ranking) |
| `app/playbooks/*.json` | Diarrhoea/cholera, jaundice (hepatitis A/E, typhoid), leptospirosis. Every one is a DRAFT |
| `web/epidemic.html`, `web/epidemic.js` | The page |
| `tools/epidemic_tabletop.py` | Phase 1 gate exercise: `python -m tools.epidemic_tabletop` |
| `tests/test_epidemic.py` | 16 tests |

## How it works

**Units.** A unit is a ward from the household-QR geography (`W<geo_ward.id>`, via the household's current ward,
or else its ward at issue). Legacy households without a ward fall back to their project site (`S:<site>`).
Public reports for KL households with no site (`site_code` `W<id>`) map to the ward.

**1. Threat ranking.** Each week, for every unit × priority disease, the engine adds up points:
- **Verified cases, past 4 weeks:** 1 point per case, counting at most 5 cases.
- **Above the ward's own level:** +2 when the count is above the ward's usual level (mean + 2 SD of earlier
  4-week blocks). With fewer than 3 blocks of history, 3 or more cases count instead.
- **Severe case:** +2 for suspected cholera, an admission or a death.
- **Unsafe water** (water-borne diseases only): +1 when the latest test of any source in the ward is unsafe,
  and +1 more when 35% or more of the tested sources are unsafe.
- **Rain and flooding, past 14 days:** +1.5 for a heavy-rain day (≥ 64.5 mm) or a high-tide day (≥ 1.3 m),
  or else +0.5 for 50 mm or more in total. These points are scaled by disease: leptospirosis ×2,
  hepatitis and typhoid ×0.5.
- **Season:** +0.5 in the disease's usual season.

The level is WATCH from 2.5 points and HIGH from 5. Each result keeps its top 2-3 factors in plain words. The
weights and both cut-offs are stored in the shared `setting` table (keys `epi.w.*`). Only the DSO can change
them, and every change is logged with a diff. The priority disease list is `epi.diseases`. It starts as ADD,
cholera, hepatitis A/E, typhoid, leptospirosis and dengue, and counts as approved only once the DSO has
saved it. The job runs once a week. A coordinator, MO or DSO can also press "Run now".

**Who sees what.**
- **Roles that see names** (`PII_ROLES`): exact counts.
- **DSO, scientist and lab:** counts from 1 to 4 show as "<5", and any reason built on such a count is
  reworded without numbers.
- **Ward members and the public:** the level and the advice only. The public route is
  `GET /api/public/epidemic/ward/{ward_id}`.

**2. Responses.** The engine opens a response when an IDSP alert opens or when a unit × disease turns HIGH.
- **Matching.** A second alert, or a HIGH level, for the same unit and playbook joins the response that is
  already open.
- **DSO level.** If any linked alert's `send_to` includes DSO, the response needs DSO approval.
- **Drafted plan.** The draft holds:
  - the playbook's actions, each with an owner role and a deadline counted from the alert
  - households to visit, ranked as described below
  - water sources to test: positive samples near the cases, sources that case households use, shared wells
    named on Form S, and unsafe sources in the ward
  - a stock estimate from the playbook's quantities per household, per case, per source and per child
  - the ward advisory in English and Malayalam
- **Ranking households.** A recent case scores 4, unsafe water 3, a shared source 2, a neighbour within 500 m
  1, and a household in the ward 1 (used only when the case households have no GPS point). Vulnerability
  adds to that: +3 for a member over 70 (+2 for over 60), +2 for a child under 5, and +2 for an ICOPE-type
  flag. ICOPE-type flags come from camp screening records: frailty (CFS ≥ 5), falls, Mini-Cog ≤ 2, living
  alone, needing help to evacuate, high fall risk, or a cognitive concern. The plan stores household codes
  only; names are added on screen for roles that see names.
- **Labels.** Everything stays marked "AI-drafted (rules/template)" until it is approved.
- **No model.** Drafting goes through `draft_text()`, which refuses names, phones, person ids and household
  codes. No outside service is called.

**3. Approval.**
- **Editing.** The MO edits the plan; the diff is logged. Clinical lines must keep the words "MO to decide per
  state protocol". An edit after MO approval clears that approval.
- **Order.** The MO approves first. Where a linked alert goes to the DSO, the DSO approves as well.
- **Playbook gate.** A plan cannot be approved until its playbook version has been approved by both the MO
  and the DSO.
- **Outbreak declaration.** Only the DSO can mark an outbreak declared.
- **Closing.** The MO or the DSO closes a response, with a note.

**4. Hand-over.** On final approval, the engine creates tasks.
- **Health actions:** for the roles named in the plan. Clinical lines go to the MO's list, labelled.
- **Household visits:** for the ASHA, ranked by priority.
- **Water tests:** for the JPHN.
- **Who sees which tasks:**
  - An ASHA sees ASHA tasks in her area. Her area comes from her `asha_ward` rows (the table is detected while
    running, and its schema matches `app/onboarding_models.py`). With no rows, it falls back to the sites on
    her account.
  - A JPHN sees JPHN and ASHA tasks.
  - The MO and the DSO see all tasks.
- **MAGICS tasks:** these become a Project Hub checklist (JSON, schema `magics-project-hub/checklist@1`, with
  no household codes). The checklist is POSTed to `OBS_PROJECT_HUB_WEBHOOK` when that is set, signed with
  HMAC-SHA256 in `X-Obs-Signature` when `OBS_PROJECT_HUB_SECRET` is set. It can also be downloaded from
  `/api/epidemic/responses/{id}/project-hub.json`.

**5. QR reporting and follow-up.** The work is done by `sync_followups()`. It is idempotent, and runs in the
job and whenever someone opens a follow-up list.
- **Verified cases:** every verified case gets day-3 and day-7 follow-up tasks for the household's ASHA.
- **Unverified signals** (including public QR and staff reports): these get a verification task first. When
  the ASHA confirms one, the engine calls `idsp.verify()`, and the follow-ups appear.
- **Reports that are not an IDSP syndrome** (for example "other" on the public page): these get a
  verification task keyed on the report, and follow-ups once confirmed.
- **Signals verified on the IDSP tab:** the open verification task closes itself on the next run.
- **What a follow-up records:** outcome (recovered, still ill, worse, referred, admitted, died), days ill,
  workdays and school days lost, care sought, and notes.
- **What follows from the answer.** "Recovered" at day 3 cancels day 7. "Worse", "admitted" and "died" create
  an MO review task.
- **Where follow-ups are recorded:** from the ASHA's task list, or by household code:
  `GET /api/epidemic/hh/{code}/tasks` and `POST /api/epidemic/hh/{code}/followup`, for the staff scan page.
  Follow-up answers are kept in `epi_task`; IDSP case rows are not changed.

**6. Situation reports.** The 48-hour report is drafted by the job 48 hours after the trigger, or on demand.
The closure report is drafted when a response closes. Both are built from data and a template and carry
ward-level counts only. The DSO approves them. Each is available as Markdown and as printable HTML
(`/api/epidemic/sitreps/{id}.html`, and the page's Print button). Edits are logged as a unified diff; an edit
that adds a household code, phone number or person id is refused.

**7. Learning.** Two and four weeks after closure, the engine compares the 4 weeks before the trigger with the
period after closure. It compares verified cases per week, the unsafe-water share in the ward, and workdays
lost per week (the larger of the IDSP case value and the follow-up answer). The result is attached to the
response and added to the playbook version's `learning` list.

## Endpoints

| Method | Path | Roles |
| --- | --- | --- |
| GET | `/epidemic` | page |
| GET | `/api/epidemic/meta` | any signed-in role |
| GET | `/api/epidemic/risk` | admin, coordinator, scientist, doctor, asha, jphn, mo, dso, ward, medcol |
| POST | `/api/epidemic/risk/run` | admin, coordinator, mo, dso |
| GET | `/api/epidemic/settings` | admin, coordinator, mo, dso, scientist |
| PUT | `/api/epidemic/settings/weights`, `/api/epidemic/settings/diseases` | dso |
| GET | `/api/epidemic/responses`, `/api/epidemic/responses/{id}` | admin, coordinator, scientist, doctor, jphn, mo, dso |
| POST | `/api/epidemic/responses/sync` | admin, coordinator, mo, dso |
| PUT | `/api/epidemic/responses/{id}/plan` | admin, mo |
| POST | `/api/epidemic/responses/{id}/approve` | mo, dso |
| POST | `/api/epidemic/responses/{id}/declare` | dso |
| POST | `/api/epidemic/responses/{id}/close` | mo, dso |
| GET | `/api/epidemic/responses/{id}/project-hub.json` | admin, coordinator, mo, dso |
| POST | `/api/epidemic/responses/{id}/sitreps` | admin, coordinator, mo, dso |
| GET | `/api/epidemic/sitreps/{id}` (`.html`, `.md`) | as responses |
| PUT | `/api/epidemic/sitreps/{id}` | admin, coordinator, mo, dso |
| POST | `/api/epidemic/sitreps/{id}/approve` | dso |
| GET | `/api/epidemic/tasks` | admin, coordinator, asha, jphn, mo, dso, ward, lab (each sees the tasks for their role) |
| POST | `/api/epidemic/tasks/{id}` | owner role, in scope |
| GET | `/api/epidemic/followups/due` | admin, asha, jphn, mo |
| POST | `/api/epidemic/followups/{id}`, `/api/epidemic/verify/{id}` | admin, asha, jphn, mo |
| GET | `/api/epidemic/hh/{code}/tasks` | admin, asha, jphn, mo (403 outside the user's sites / an ASHA's wards) |
| POST | `/api/epidemic/hh/{code}/followup` | admin, asha, jphn, mo |
| GET | `/api/epidemic/playbooks` | response roles + asha |
| POST | `/api/epidemic/playbooks/{id}/approve` | mo, dso |
| GET | `/api/epidemic/log` | admin, coordinator, mo, dso |
| POST | `/api/epidemic/jobs/run` | admin, coordinator, mo, dso |
| GET | `/api/public/epidemic/ward/{ward_id}` | public: level and advice only (rate-limited like the QR page) |

## Running

- Hourly job: `python -m tools.jobs rules` runs the engine after the IDSP step (or `python -m tools.jobs epidemic`,
  or `python -m app.epidemic_jobs`). A public QR illness report also creates its verification task at once.
- Tabletop: `python -m tools.epidemic_tabletop`. It uses a fresh temporary database unless you pass `--db`.
  It prints all six steps and the timeline, and exits 0 when all six steps are complete.
