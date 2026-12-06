# Epidemic Preparedness and Response Engine: functional specification (summary)

Source: the project owner's spec, 23 Nov 2026 (claude.ai Doc). This file is the build reference.

## Principles
- **Advise, never decide.** The engine recommends; the medical officer (MO) and District Surveillance Officer
  (DSO) decide; only the DSO declares an outbreak.
- **Verified data only.** Rankings, forecasts and alerts use verified cases (as the IDSP module does).
  Unverified community signals (incl. public QR reports) only create verification tasks.
- **Rules first, learning later.** Transparent scoring rules now; learning models only when local data suffice.

## Seven stages (CEPI analogue → engine stage → output)
1. Threat ranking: weekly, every ward × priority disease gets low / watch / high, with the 2-3 factors that drove it.
2. Early warning: forecast 2-4 weeks ahead + unusual-pattern flags (Phase 2; experimental, DSO/scientists only).
3. Response planning: drafted plan per alert from approved playbooks.
4. Intervention evaluation: cases, water results, workdays lost before vs after (2 and 4 weeks after closure).
5. Logistics: stock and staffing check (kits, ORS, chlorine, medicines, volunteers) (Phase 2 stock list).
6. Reporting: drafted situation report (48 h and closure) + IHIP pack for the DSO to review and send.
7. Protecting the vulnerable: follow-up list of older people, young children, ICOPE-flagged households in the area.

Priority diseases at start: acute diarrhoeal disease, cholera, hepatitis A and E, typhoid, leptospirosis, dengue
(DSO approves/extends). Ranking inputs: verified cases last 4 weeks, latest water results by source, rainfall and
flooding last 14 days, season, ward's own history. Playbooks: one per disease, approved by MO and DSO before use;
actions, owner, deadline. Clinical measures (e.g. prophylaxis) follow state protocol, ordered by the MO only.

## AI use
Threat ranking (rules in Phase 1), forecasting/anomaly (Phase 2), drafting of plans/sitreps/advisories (Phase 1,
human edits and approves; drafts labelled "AI-drafted" until approved; log draft, edits, approver), Q&A assistant
(Phase 2). Out of AI's hands: verifying a case, diagnosing, declaring an outbreak, ordering treatment, sending any
public message. **No names, phones or health records go to an outside AI service**: models receive only ward-level
counts, playbook text and team-written messages. Phase 1 drafting may be template-based (no external model) — the
language-model choice is an open decision.

## Who sees what (existing roles only)
DSO: ranking (view, set weights), forecasts, approve plans, approve and send reports, no names.
MO: view ranking/forecasts, edit and approve plans, draft reports, names yes.
JPHN/ASHA: own area ranking, act on tasks, names yes. Coordinator (MAGICS): view, run MAGICS tasks, draft reports,
names for own project. Scientist: view all, no names. Ward member: ward risk level and advisories only.
Public: risk level and plain advice only, never small counts.

## From alert to action (logged: who, when)
1 Trigger (IDSP alert on verified cases, or ward risk rises to high) → 2 Draft (playbook + plan: actions, owners,
deadlines, households to visit, water sources to test, stock) → 3 Approve (MO; DSO too where the alert goes to DSO)
→ 4 Hand over (health tasks to JPHN/ASHA screens; MAGICS tasks to Project Hub as a dated SOP checklist — Phase 1:
export/webhook stub, since Project Hub is a separate app at magprojects.cifindia.org) → 5 Report (sitrep at 48 h and
closure, DSO sends) → 6 Learn (2 and 4 weeks after closure: before/after comparison feeds the playbook).

Worked example: 3 verified diarrhoea cases within 500 m in a Vypeen ward → cluster alert → plan lists the 2 shared
wells to sample within 48 h, 14 neighbouring households for ASHA visits (4 with members over 70 prioritised), ORS
and chlorine quantities, a Malayalam advisory for the ward member → MO removes one action, approves → tasks go out.

## Governance
Official IHIP channels unchanged (Kerala Public Health Act 2023). Consent (DPDP Act 2023) should name early warning
and response planning. No public alarm: forecasts to officials first; public advisories need MO approval.
Quarterly accuracy review by scientists → DSO.

## Phase 1 (Dec 2026 – Feb 2027)
Ward threat ranking by rules; playbooks for diarrhoea, jaundice (hepatitis), leptospirosis; drafted plans and
sitreps; handover to Project Hub. Gate: DSO approves playbooks; one real or simulated alert carried through all six
steps (tabletop on the demo diarrhoea cluster seeded in the IDSP module). Success measures: hours alert → approved
plan (<24), tasks on time, share of plans approved with minor edits, officer agreement with ranking.

## Added by the project owner (Dec 2026)
Reporting through the household QR (public "report illness", staff report forms) and **follow-up** through the same
QR: each reported case gets follow-up tasks (e.g. day 3 and day 7 check: recovered / worse / referred / admitted,
days ill, workdays lost) done by the ASHA by scanning the house QR or from her task list.
