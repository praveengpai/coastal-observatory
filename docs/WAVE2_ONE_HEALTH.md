# Wave 2 One Health modules

Wave 2 of the Kerala Coastal One Health Observatory master plan (2028 scope): vectors and climate, human-health depth,
the food chain, the epidemic engine's Phases 2 and 3, and scale-up to all three districts and Kochi. Built on the
existing database and architecture, on top of Wave 1. Nothing existing was replaced or altered: every table is new
(`w2_*`), every module is a new auto-registered `app/ext_w2_*.py`. Edits to existing files: the new `wave2` job in
`tools/jobs.py`, and one check in `app/security.py` so a surveyor with a granted permission can reach those routes.

## Modules and pages

| Code | Module | Page | Doc |
| --- | --- | --- | --- |
| E5 H7 | Larval surveys (HI, CI, BI per ward and month), breeding-site reports with photo, adult traps; vector-borne case linkage (dengue, chikungunya, malaria, scrub typhus, leptospirosis, JE) and ward vector risk with drivers; draft playbooks | `/oh/vector` | W2_VECTOR.md |
| E6 H8 | Ward climate (rain, heat index, IMD coastal heat-wave rule, waterlogging, tide reach, well salinity) with daily hazard level and heat alert drafts; climate-sensitive illness line list (NPCCHH heat illness, flood injury, drowning, snake bite, skin and wound) linked to the heat index | `/oh/climate` | W2_CLIMATE.md |
| H10 | Clinic and lab sentinel network: facility registry, weekly Form P-style syndromes, Form L-style lab-confirmed cases, completeness and timeliness, rise rules, reminder drafts | `/oh/sentinel` | W2_SENTINEL.md |
| E7 E8 E9 | Wave 1 pilots scaled to sampling networks: site registry across districts, schedules, compliance and overdue lists, seafood histamine / formalin / heavy metals and clam beds | `/oh/networks` | W2_NETWORKS.md |
| A8 | Market and slaughter interface: poultry shops, meat stalls, slaughter points, fish markets; inspection checklist and score; market die-offs as signals | `/oh/market` | W2_NETWORKS.md |
| H6 X13 | Anganwadi monthly summaries, FIES food security, fishing days lost, silver economy skills; workdays lost, cost of illness, equity breakdowns and a cost-effectiveness calculator | `/oh/livelihood` | W2_LIVELIHOOD.md |
| X5 | Epidemic engine Phase 2 (2-4 week forecasts with intervals, EARS and Farrington-style anomaly flags, stock check, Q&A on ward aggregates) and Phase 3 (data-sufficiency gate, model registry, DSO approval, accuracy review) | `/oh/forecast` | W2_FORECAST.md |
| Scale-up, X15 | Rollout registry for the districts, camp areas and Kochi flats and colonies; readiness checklists; coverage; NIO server move register; MAGICS Project Hub hand-off outbox, export and status sync-back | `/oh/scale` | W2_SCALE.md, W2_NIO_SERVER_MOVE.md |
| Access | Per-surveyor permissions for larval surveys and market inspections, granted by admin or coordinator | `/oh/grants` | W2_GRANTS.md |
| X8 X10 X11 | Bilingual advisory templates with MO approval, WhatsApp outbox (off), rumour log; academy courses, quiz, certificates with public verification; open data catalogue, suppressed ward-level exports, research requests, publications | `/oh/comms`, `/oh/academy`, `/oh/opendata` | W2_KNOWLEDGE.md |

## How the pieces join

All modules raise signals into the Wave 1 inbox (`oh_signal`) through `raise_signal()`, so the Event Desk, fusion and
the monthly joint review see them with no change. Each module calls `catalogue.set_href()`, so the roadmap tiles link
to the new pages. H10 exposes `weekly_counts()`, which the X5 forecasts read. Market die-offs (A8) are signals that
fusion can join with avian influenza watch (A5).

## Safety rules kept

- No new roles. Surveyors get larval-survey or market-inspection rights only when granted one by one (W2_GRANTS.md). Names and phones only for the roles that see them today; ward counts of 1-4 hidden for the others.
- Nothing is sent anywhere automatically. WhatsApp, heat alerts, clinic reminders, Project Hub hand-offs and the
  language-model hook are drafts or outbox rows, with `enabled: false` in the placeholders.
- The forecast Q&A sends ward counts only; tests prove no name, phone or household code passes the redaction.
- Forecasts are labelled experimental and shown to DSO, scientists and MO only. A learned model needs DSO approval.

## Scheduling

`python -m tools.jobs wave2` runs every module's `run_jobs` (idempotent). The hourly `rules` job runs it too, before
One Health fusion, so docker-compose needs no change.

## Placeholders

Each module keeps its unknowns in `app/wave2/placeholders/<module>.json` (or a folder named by
`OBS_W2_PLACEHOLDERS`). Edit the JSON; no code change needed. Pages show "To be confirmed" until a section's
`placeholder` is false. The full list is in each module doc and in the pull request.
