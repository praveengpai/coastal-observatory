# Programme framework: linking national and state programmes

MAGICS is the community bridge between households and government programmes. The Observatory already collects most
of what those programmes need to find people (camp counters, registration, household survey, water results, IDSP
signals, epidemic follow-ups). The programme framework turns that into **candidates** for each programme, lets a
person enrol them, follows them through the programme's states with **tasks** for the ward's ASHA, and produces the
**exports** that the government portal or register expects.

Government portals (Ni-kshay, IHIP, Poshan Tracker, KSDMA) are reached by **export / reporting and referral**, not
live APIs. A definition's `portal.mode` says which: `export_referral` (we hand a list to the person who enters the
portal), `reporting` (periodic summary), or `api` once a programme offers one (a connector can then read the same
definition and tables).

Code: `app/programmes/` (framework, screening, exports, relief camps, definitions, rule files), `app/ext_programmes.py`
(routes), `app/brain/modules/prog_<key>.py` (one brain module per programme), `web/programmes.html` + `.js`
(admin page), the "Programmes" sections in `web/portal.js`, tests `tests/test_programmes.py`.

## 1. How it fits together

```
 existing data (system of record)            brain_observation (coded, no names)
 station_record, registration, idsp_case,  ─►  camp.*, reg.*, idsp.*, wash.*, water.*, hh.*, person.age ...
 household_survey, wash_survey, epi_task ...            │
                                                        ▼
 programme screening form (coded answers) ─► screening rules (defs/<key>.yaml)  ─►  programme_candidate (proposals)
                                                                                         │  a PERSON accepts / dismisses
                                                                                         ▼
                                   programme_enrolment (state machine) ─► programme_event (history)
                                                │                       ─► programme_task (due dates, ASHA of the ward)
                                                ▼
                     exports (declared CSV columns)        brain module prog_<key> (prog.<key>.* codes)
                     → STS / TB unit, LSGI, KSDMA …        → portals, explorer, indicators
```

Tables: `programme_def` (every content version of each definition, by digest), `programme_enrolment`,
`programme_event`, `programme_task`, `programme_candidate`, `programme_screening`, `programme_facility` (local
referral targets), `relief_camp`, `relief_camp_stay`. No names or phones in any of them; names are joined from
`person_pii` / `household_pii` only for roles allowed to see them in that programme.

## 2. A definition file

`app/programmes/defs/<key>.yaml` (or `.json`). Validated on load (`framework.validate`); a bad file is refused with a
readable message (`GET /api/programmes` answers 500 with it; the brain carries on without that programme).

| Key | What |
| --- | --- |
| `key`, `version`, `status` | `status: active | draft | retired`. Drafts are listed and documented but do not screen or enrol. |
| `entity` | `person` or `household` |
| `name_en/ml`, `short_en`, `owner_agency`, `summary_en/ml`, `disclaimer_en/ml`, `magics_role_en` | Labels (Malayalam machine-assisted) |
| `portal` | `name`, `url`, `mode`, `ref_label_en/ml` (e.g. "Ni-kshay ID"), `ref_pattern` (regex for the reference) |
| `privacy` | `name_roles` (must be roles that read names today), `asha_sees_names`, `asha_scope` (`ward` or `assigned`), `asha_sees_candidates`, `aggregate_roles`, `suppress_below` (default 5), `sensitivity` |
| `roles` | `screen`, `review` (accept/dismiss candidates), `enrol`, `record` (state changes, fields), `run` (screening, alert lists), `facilities`, plus `relief_manage` / `relief_register` for the disaster programme |
| `states`, `initial_state`, `start_states`, `transitions` | Each state: `label_en/ml`, `terminal`, `roles` (who may record entering it), `requires` (`external_ref`, `facility`, `outcome`, `field.<key>`), `outcomes` |
| `fields` | Enrolment fields: `bool`, `num`, `select`, `multi`, `date`. **No free text.** |
| `screening` | `form` (short screening / intake form, same field types), `eligibility` (condition), `rules` (`key`, label, `weight`, `when`), `propose_when.min_score`, `bands` (priority), `dismiss_reasons` |
| `tasks` | `key`, `on_state` (or `alert`), `owner_role`, `first_due_days`, `every_days`, `count`, `due_month_day` (e.g. `"05-01"`), `title_en/ml`, `form` (answers; `updates_field: true` copies an answer into the enrolment) |
| `alert_tasks` | `trigger` (`flood` = heavy rain or high tide, `heat`), `task`, `bands`, `include_candidates` |
| `referral_targets` | Facility types; the actual local facilities are added on the page (`programme_facility`) |
| `observations` | Extra brain codes from an enrolment `field` or a task `answer` |
| `indicators` | Brain measures (`code`, `agg`, `op`, `value`) shown on the page and in the portals |
| `exports` | `key`, labels, `portal`, `roles`, `pii`, `states`, `order: score`, `level: ward`, `columns: [{name, source}]` |
| `links`, `wraps`, `brain: false` | For wrapper views (IDSP) |

**Conditions** (`eligibility`, rule `when`): `{code, op, value, days, latest}` over brain codes or `form.<field>`;
`all` / `any` / `none` lists; `{at_least: n, of: [...]}`; `{household_enrolled: {programme, states}}` (someone else
in the household is enrolled: contact tracing); `{enrolled: {programme, states}}`. Ops: `eq ne gt ge lt le in nin
between true false exists`. For a household programme, members' person facts count for the household; for a person
programme, the household's facts count for each member.

**Export column sources** (anything else is refused): `row_no`, `enrolment.{id,state,state_label,external_ref,
facility,enrolled_on,state_since,outcome,closed_on,score,band,factors,asha}`, `person.{id,age,sex}`, `household.code`,
`ward.{no,label}`, `lsgi.name`, `pii.{name,phone,address,head_name}` (only in `pii: true` exports), `field.<key>`,
`event.<state>.on`, `answer.<task>.<field>`, `tasks.{last_done_on,next_due,open,overdue}`; ward-level exports:
`count.total`, `count.band.<b>`, `count.factor.<rule>`, `count.state.<s>`.

## 3. How to add a programme

1. Write `app/programmes/defs/<key>.yaml` (copy the closest existing one). Start with `status: draft`.
2. Optional rule file `app/programmes/rules/<key>.py` with `extra_facts(db, prog, as_of)` (facts the declarative
   conditions cannot express) and/or `on_transition(db, prog, enrolment, from_state, to_state)`.
3. That is all. The brain module is registered automatically (`app/brain/modules/programmes_auto.py`); add
   `app/brain/modules/prog_<key>.py` (three lines, see `prog_ntep.py`) only to customise it. The page, portals,
   exports and tasks pick the programme up from the definition.
4. Add local facilities on the page (Exports and referral targets), run screening, review candidates, then set
   `status: active` and bump `version` once the owner agency agrees the flow. Every content change is kept in
   `programme_def`; enrolments record the `def_version` they started under.

## 4. Screening never enrols

`screening.run` (scheduled through `python -m app.programmes.jobs`, `POST /api/programmes/run`, or
`POST /api/programmes/{key}/screening/run`) evaluates the rules and **only** writes `programme_candidate` rows:
new (`open`), refreshed (reasons / score / band), or `lapsed` when the rules no longer hold. A dismissed candidate is
not proposed again for 180 days; an accepted one not while enrolled (or for 180 days after the enrolment closes).
For people already enrolled, the run refreshes the enrolment's score, band and factors (the register stays current).
Enrolment happens only through `accept` or a direct enrolment, both by a signed-in person with a `review` / `enrol`
role, in their area. The screening form (`POST /api/programmes/{key}/screen`) saves coded answers and re-runs the
rules for that one person or household.

## 5. Privacy

- Lists with names (candidates, enrolments, priority lists, row-level exports) go only to `privacy.name_roles`
  (which must already read names, `security.PII_ROLES`) and to ASHAs: in their wards (`asha_scope: ward`) or only
  the enrolments assigned to them (`asha_scope: assigned`). Everyone else in `aggregate_roles` gets counts, with
  counts of 1-4 hidden and totals hidden whenever a part is (complementary disclosure).
- Brain codes `prog.<key>.*` carry no names; the brain's own rules apply (per-code roles = the programme's roles,
  small-cell suppression for roles without names, ASHA ward scope).
- Free text is not accepted in forms, fields or task answers; short notes on state changes are kept on the event
  only (never exported, never in the brain). Every export download is audited (`brain_audit`, `programme_export`).
- No programme appears on public pages (`/h/...`, public ward pages).

## 6. The programmes

### NTEP (TB) — `defs/ntep.yaml`, `rules/ntep.py`, active

Flow: **screened → presumptive → referred (facility) → confirmed (Ni-kshay ID; health staff only) → on treatment
(treatment start date; health staff only) → completed (cured / treatment completed) | exited** (not TB, screen
negative, TPT started, declined, moved, died, lost to follow-up, treatment failed).

- Screening: cough ≥ 2 weeks (IDSP Form S `cough_2w` / `cough_fever_2w`, verified case or community signal, or the
  form), fever ≥ 2 weeks, weight loss, night sweats, blood in sputum, household contact of a confirmed / treated
  patient, reported TB contact; low BMI at a camp as a supporting sign (0.5).
- When the health system confirms TB, household members are proposed at once as contacts (`rules/ntep.py`).
- Tasks: sample given (ASHA, 3 days after referral), result from the TB unit (JPHN, 7 days), household contact
  screening (ASHA, 7 days after confirmation), Ni-kshay Poshan Yojana DBT and Ni-kshay Mitra (ASHA, 14 days), monthly
  adherence and side-effect visits × 6 (ASHA; doses missed, side effects, weight, referral, phase).
- **Diagnosis and treatment decisions are by the health system only**: `confirmed`, `active` and `completed` can be
  recorded only by admin / MO / doctor / JPHN, and `confirmed` needs the Ni-kshay ID.
- **Sensitivity**: names only for admin, MO, doctor, JPHN and the assigned ASHA; the coordinator, DSO, scientist and
  medical college see counts (1-4 hidden); ward members do not see NTEP at all; never public.
- Export to the **STS / TB unit** (for Ni-kshay entry): `sts_list` (name, age, sex, phone, ward, household, status,
  referral date, facility, Ni-kshay ID, treatment start, phase, last visit, doses missed, Poshan linkage). Ward
  counts for the District TB Centre review: `ward_summary`.
- MAGICS role: community screening and referral, accompanying to the DMC / NAAT site, contact tracing, DBT bank
  linkage; **MAGICS can register as a Ni-kshay Mitra** (Pradhan Mantri TB Mukt Bharat Abhiyaan) to give food
  baskets and support to consenting patients.

### Disaster preparedness — `defs/disaster.yaml`, active (household)

Flow: **registered (proposed / not verified) → verified (ASHA visit) ⇄ evacuated → off the register**.

- Vulnerability factors (weights): older person alone (2), needs help to evacuate (3), bedridden / CFS ≥ 7 (3),
  frail CFS 5-6 (1), high fall risk / 2+ falls / Mini-Cog ≤ 2 / cognitive concern (1), disability (2), pregnant
  (2), child under 5 (1), person 60+ (1), chronic illness on essential medicines (camp diagnoses, registration
  conditions, form) (1), dialysis / home oxygen (3), flood or tide-prone home (WASH survey, household survey, form)
  (2), latest water result unsafe (1). Proposed at score ≥ 2. Bands: low < 3, medium 3-4, **high ≥ 5 (evacuate
  first)**.
- Ward priority lists (`GET /api/programmes/disaster/priority`): names for the ward's ASHA and MAGICS / health
  staff, highest score first, unverified households marked; counts by band per ward (suppressed) for ward members,
  DSO and scientists.
- Alerts → task lists: when the platform's heavy-rain or high-tide alert is active, each ward's ASHA gets a
  "check on this household" task for every high / medium household (once a day; unverified ones marked).
- Relief camps: open / close (LSGI ward member, coordinator, MO), register arrivals by household code (or a head
  count without one), coded needs (medicines, food, water, baby food, bedding, hygiene kit, people needing a doctor,
  mobility aid); per-camp totals and priority households present; a registered household moves to `evacuated`.
- Exports: `lsgi_register` (priority rank, ward, household, head, phone, address, band, score, factors, help needed,
  verified) for the **LSGI disaster management plan**; `ksdma_ward_summary` (counts per ward by band and factor)
  for **KSDMA / DDMA**.
- MAGICS role: keep the register current with ASHAs, train a disaster volunteer network (one volunteer per high-band
  household: `volunteer_assigned`), relief camp health support and chronic-disease continuity.

### Senior care — `defs/senior.yaml`, active

Flow: **registered → ICOPE assessed → home visits (care plan) ⇄ referred (facility) → off the register**.
Everyone 60+ is proposed; factors set the priority: lives alone (2), no caregiver (2), bedridden (3), frailty (2),
ICOPE locomotion, cognition, mood, vision, hearing, vitality (1 each), needs evacuation help (1). Bands routine /
priority ≥ 2 / high ≥ 4. Referral targets: NPHCE geriatric clinic, memory clinic, palliative care, **Vayomithram**,
Pakal Veedu (day care), eye / hearing services — configurable per area. Tasks: ICOPE / caregiver home visit (30
days), quarterly home visits × 4, referral attended check. Exports: `referral_list` (NPHCE / palliative /
Vayomithram), `lsgi_summary` (ward counts). MAGICS role: geriatric camps, ICOPE, linkage, and enlisting older people
in the silver economy.

### Drafts — `defs/nutrition.yaml`, `defs/livelihood.yaml`

- **Nutrition** (Anganwadi / Poshan Abhiyaan): children under 5, camp Hb < 11, pregnant / lactating women, MUAC;
  identified → linked to the Anganwadi → monitored → exited; export for the Anganwadi worker (Poshan Tracker ID).
- **Livelihood and silver economy**: skills / occupation register (including older people willing to work or
  volunteer), Kudumbashree NHG linkage, training / job / MAGICS volunteer referrals; registered → matched → engaged.
Both are `status: draft`: visible, documented, no screening or enrolment until marked active.

### IDSP — `defs/idsp.yaml` (view)

Wraps the existing IDSP module (`app/idsp.py`, brain module `idsp`): no enrolments or tables of its own; indicators
read `idsp.case`, `idsp.water_borne_case`, `idsp.signal`; links open the IDSP tab and its weekly / line-list CSVs
(IHIP reporting is unchanged).

## 7. What goes to which government portal

| Programme | Portal / register | How | Export |
| --- | --- | --- | --- |
| NTEP | Ni-kshay (via STS / TB unit) | List handed to the STS, who enters / matches Ni-kshay; Ni-kshay ID copied back | `sts_list`, `ward_summary` |
| IDSP | IHIP | Existing weekly S/P/L reporting from the IDSP tab | `/api/idsp/weekly.csv`, `/api/idsp/linelist.csv` |
| Disaster | LSGI DM plan; KSDMA / DDMA | Register annexure; ward summary | `lsgi_register`, `ksdma_ward_summary` |
| Senior care | NPHCE clinic, palliative unit, Vayomithram; LSGI | Referral lists; ward counts | `referral_list`, `lsgi_summary` |
| Nutrition (draft) | Poshan Tracker (via Anganwadi worker) | Referral list | `anganwadi_list` |
| Livelihood (draft) | Kudumbashree / DWMS | Ward counts | `ward_summary` |

## 8. Endpoints

See the docstring of `app/ext_programmes.py`. Page: `/programmes` (programme tabs: overview with indicators and
state counts, candidates to review, enrolments with state changes, priority list, screening form, exports and
referral targets, relief camps; "My programme tasks" for every role, the ASHA's within her wards).

Brain codes per programme: `prog.<key>.candidate`, `.state`, `.enrolled`, `.transition`, `.task`
(done / not_done / open / overdue), `.outcome`, `.score`, `.factor`, `.band`, plus the definition's `observations`
(e.g. `prog.ntep.missed_doses`, `prog.ntep.poshan_linked`, `prog.disaster.evac_help`, `prog.senior.caregiver`).
Refreshed with the brain (`engine.refresh`); screening runs from `python -m app.programmes.jobs [--brain]`.

## 9. Known limits and open questions

- Screening reads the brain store, so it sees data as of the last brain refresh (run `jobs --brain`, or schedule
  the programme job after the hourly brain refresh).
- The Ni-kshay ID format (`ref_pattern`), the designated microscopy centre / NAAT site / TB unit for Edavanakkad,
  KSDMA / DDMA and LSGI plan formats, NPHCE and Vayomithram contacts are to be confirmed with the agencies.
- Ward members see disaster counts only (they are not a names role today); whether they should hold the named
  evacuation list is a decision for the owner and the LSGI.
