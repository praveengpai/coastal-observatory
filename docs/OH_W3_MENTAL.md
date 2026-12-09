# H11 Mental health and wellbeing after climate events (human pillar)

Page `/oh/mental` (catalogue `H11`). Files: `app/ext_oh_w3_mental.py`, `app/onehealth/w3_mental.py`, `w3_mental_tables.py`,
`web/oh_w3_mental.html/.js`. Tables: `oh_w3_mental_event`, `oh_w3_mental_screen`, `oh_w3_mental_referral`.

## What it does
- **Events register**: flood, cyclone, storm surge, sea erosion, evacuation / relief camp; date, wards, households displaced.
- **Screens after an event** (free-to-use public tools, not a diagnosis):
  - PHQ-4 (Kroenke et al. 2009; the PHQ family is free to use): 4 items 0-3, total 0-12. Bands 0-2 normal, 3-5 mild,
    6-8 moderate, 9-12 severe. Positive = 6 or more.
  - PC-PTSD-5 style trauma screen (US National Center for PTSD, US government work): 5 yes/no items; 3 or more is positive.
  - Recorded per person by sticker code (`person_id`), with screener username and role. **Consent "yes" is required** (422 otherwise).
  - Ward comes from the person's household (`current_ward_id`), or `ward_id` in the request.
  - Malayalam item text is machine-assisted and marked pending validated translation (placeholder).
- **Safety**: a screener's self-harm flag (a separate safety question, not scored) or a severe PHQ-4 band creates an
  **urgent referral to the MO / DMHP** (District Mental Health Programme, contact is a placeholder, "To be confirmed").
  Moderate PHQ-4 or a positive trauma screen creates a routine referral to the MO. Tele-MANAS **14416** is shown on the page and in
  the screening response. Referrals appear on the follow-up list (urgent first) and move open, contacted, completed or declined.
- **Summary**: ward table (screened, positive, share, severe), coverage (households screened / displaced), referral completion.
- **Signal**: when at least 10 people are screened in a ward after an event (within 60 days) and the positive share is 20% or more
  the Event Desk gets a human-pillar `post_event_distress` signal (watch; warning at 35% or more), source `H11`, dedup `ev<id>:w<ward>`.
  Constants at the top of `w3_mental.py`.

## Roles and privacy
Screen: asha, jphn, doctor, mo, admin. Individual results, the screen list and the follow-up list: doctor, mo, admin only
(a screener sees only that an urgent referral was made). Others with One Health view (plus asha) see aggregates.
Counts of 1-4 are hidden with `suppress()` for every role except doctor, mo, admin (slightly stricter than the PII rule, because
mental-health results are sensitive). Sticker codes only; no names or phones are stored.

## Endpoints
`GET /oh/mental`, `GET /api/oh/mental/instruments`, `POST|GET /api/oh/mental/events`, `POST|GET /api/oh/mental/screens`,
`GET /api/oh/mental/followup`, `PATCH /api/oh/mental/referrals/{id}`, `GET /api/oh/mental/summary`, `POST /api/oh/mental/rules/run`.
GET endpoints accept `demo=1` (invented data in code, no DB writes); the page has a "Show sample data" toggle (`?demo=1`).
