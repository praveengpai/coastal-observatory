# Wave 2 knowledge module: X8 risk communication, X10 academy, X11 research and open data

Code: `app/ext_w2_comms.py`, `app/ext_w2_academy.py`, `app/ext_w2_opendata.py`; logic `app/wave2/{comms,academy,opendata,knowledge}.py`;
tables `app/wave2/knowledge_tables.py` (all `w2_` prefixed, new tables only); placeholders `app/wave2/placeholders/knowledge.json`;
pages `/oh/comms`, `/oh/academy`, `/oh/opendata` (`web/oh_comms|academy|opendata.html/.js`); tests `tests/test_w2_knowledge.py`.
Existing `advisory` table and routes are untouched; this module sits beside them.

## X8 Risk communication
- Seven bilingual templates (heat, dengue, diarrhoea, leptospirosis, Vibrio/HAB, flood, rabies). Malayalam is machine-assisted and
  flagged until a person marks it reviewed (`PUT /api/w2/comms/templates/{key}` with `ml_reviewed`). Editing the ML text of a message clears the flag.
- Workflow: draft -> approved (MO or admin) -> published (mo, admin, coordinator). Any edit of an approved message returns it to draft
  (approval covers the exact text). Publishing is refused unless an approver is recorded. Reject needs a note. Withdraw available.
- Audience: ward, lsgi, fishers, public. Channels: household_page, ward_channel, whatsapp.
- Household page feed: `GET /api/w2/comms/public?ward_id=` (no sign-in) returns only published, unexpired household_page messages, no staff names.
- WhatsApp outbox: publishing with the whatsapp channel queues a row (`w2_comms_outbox`). Provider disabled; nothing is sent. A person copies the
  text and marks it "sent by hand". Config: `knowledge.json` > `whatsapp` (`enabled:false`, `provider`, `token_env: OBS_WHATSAPP_TOKEN`).
- Rumour log: heard where, claim, verified (unchecked/true/false/unclear), response, status. A rumour cannot be closed while unchecked. A public reply
  must be a message that goes through approval (`response_message_id`).
- Roles: view = One Health view roles + asha, ward; compose = admin, coordinator, scientist, doctor, mo, dso, vet; log rumours = view roles + surveyor.

## X10 Academy
- Courses, modules (markdown in DB), quiz questions (answers never sent to clients), sessions, attendance, enrolments, attempts.
- Completion rule: quiz passed (pass mark per course, default 70%) and sessions attended >= `min_sessions` (default 1). Completion issues a 10-character code.
- Public pages: `/oh/academy/verify/{code}` (course and date; name only if `consent_name`), `/oh/academy/certificate/{code}` (printable HTML, no PDF library,
  name shown only with consent, otherwise a blank line to write on). Names and phones appear in the API only for PII roles; others see `P-<id>`.
- Seed (draft for review): ASHA One Health reporting via QR; Larval survey basics; Water sampling with Aquadip/NIO.
- Roles: read any signed-in role; author admin, coordinator, scientist; trainer (enrol, sessions, attendance, quiz) admin, coordinator, scientist, doctor, mo, dso, vet, medcol.

## X11 Research and open data
- Catalogue (`w2_open_dataset`): description, owner, licence (CC-BY-4.0 placeholder), update frequency, columns, DOI placeholder, released flag.
- Exports (built only from grouped counts, no household codes, no free text): `ward_illness_monthly` (report x household ward), `vibrio_index_daily`,
  `signals_monthly`. Cells of 1-4 are blank for every role, PII roles included. A header line states licence, DOI and the suppression threshold.
  A dataset is downloadable by any signed-in role only after admin/coordinator sets `published`; before that only admin, coordinator, scientist.
- Research requests: any signed-in user submits (requester, purpose, ethics approval no., datasets). Admin/coordinator record the governance committee
  decision; approval needs an ethics number and a reason; optional `agreement_id` links read-only to `oh_joint_agreement` (X7 register).
- Publication pipeline: planned -> submitted -> published (published needs a DOI or link).

## Jobs
`app.wave2.knowledge.run_jobs(db, today=None)`: seeds templates, catalogue and courses (idempotent) and issues certificates to anyone who now meets the
completion rule. Nothing is published or sent by a job.

## Placeholders (`knowledge.json`)
- `whatsapp`: provider unknown, disabled, token env var `OBS_WHATSAPP_TOKEN`.
- `open_data`: licence, DOI prefix, owner and governance committee unconfirmed; suppression threshold 5.
- `academy`: content is outline draft; certificate issuer to be confirmed.
