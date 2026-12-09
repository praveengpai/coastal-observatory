# One Health Event Desk, joint review and governance (X3, X4, X7)

Files: `app/onehealth/joint_tables.py`, `joint.py`, `app/ext_oh_joint.py`, `app/brain/modules/oh_joint.py`,
`web/oh_desk|oh_review|oh_gov.(html|js)`, `tests/test_oh_joint.py`, `tools/seed_oh_joint_demo.py` (invented data).

## Pages
- `/oh/desk` inbox: headline "N new signals, M need triage, K joint events open" (M = new + triage), cards by pillar,
  map, signal table with triage buttons, event panel with timeline, manual signal form, human-side feed.
- `/oh/review` monthly console (agenda, JRA form with risk matrix, record meeting); `/oh/review/minutes?month=` printable.
- `/oh/gov` register table and form (managers edit).

## Workflow
Signal: new -> triage -> verified | discarded -> monitoring | escalated -> closed. A note ("why") is required for
discarded, escalated, closed. Every step is appended to `oh_joint_log` (who, role, when, from, to, note); nothing edits
or deletes log rows. Routing: animal -> vet, environment -> scientist, human -> dso/mo; an event with signals from 2+
pillars is flagged joint and appears on the review agenda. Lead agency defaults from the first signal's pillar.

## Fusion rules (`joint.fuse`, run from the desk button or POST `/api/oh/joint/fuse`)
Open signals (not X4) in the window plus EpiRisk watch/high rows are grouped by ward, then coastal cell
(`OhSite.cell_code`), then within 2 km. A group with 2+ pillars makes ONE X4 signal (dedup key = place), severity =
max input + one step, capped at alert, and an event holding the fused signal and its unlinked inputs. Rules: F1 animal
die-off + human illness; F2 Vibrio warning + fisher illness (H9) or diarrhoea; F3 rodent/lepto + human lepto; F4 fish kill
+ HAB; F0 any two pillars. Most specific wins; it only changes the title and `detail.rule`.

## JRA
Adapted from the WHO/FAO/WOAH Tripartite JRA tool: question, likelihood (1-4), impact (1-4), confidence, overall risk
(score = L x I: 1-2 normal, 3-4 watch, 6-8 warning, 9+ alert), actions with owner agency and due date. Draft -> agreed
needs sign-off from 2 different sectors (dso/mo = health, vet, scientist; admin/coordinator name the sector they act
for) -> actions_done when every action is done. "Done when" metric: JRAs from signal to completed action
(`/api/oh/joint/metrics`, shown on the desk and review pages).

## Governance
Kinds dsa|mou|ethics|sop|committee|data_request. Four DRAFT placeholder rows are seeded from `partners.json` (NIO DSA,
vet hospital MoU, IDSP joint SOP, ethics approval). X7 raises a `watch` signal 30 days before `valid_until` (30 days is a proposal), a `warning`
once expired (status flips to expired). Expiry signals use pillar `human` only because a pillar is required. The
document reference must be a plain URL or path (no tokens or passwords).

## Human-side items and IDSP import
IDSP alerts and EpiRisk rows are shown read-only on the desk and EpiRisk (with a ward) also feeds fusion. IDSP alerts
are not copied unless someone calls POST `/api/oh/joint/signals/import-idsp` (dedup key `idsp:<alert id>`, source X3).

## Roles
OH_JOINT (admin, coordinator, scientist, dso, vet, mo) triage and edit; OH_VIEW reads; register edits: admin and
coordinator; everyone else 403. Free text rejects phone numbers and e-mails and warns on "Mr/Smt/Dr Name".

## Tables
`oh_joint_event`, `oh_joint_log`, `oh_joint_jra`, `oh_joint_review`, `oh_joint_agreement`.
Brain module `oh_joint` (ward): `ohjoint.open_human|animal|environment`, `ohjoint.jra_completed`.

## Open questions for Dr Pai
Confirm the agencies and role names for the joint review, the NIO hosting terms, the vet hospital MoU parties and the
ethics committee; confirm that the monthly review stays around day 10.
