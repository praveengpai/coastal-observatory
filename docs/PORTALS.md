# Stakeholder portals

Role-routed views over the Brain (`docs/BRAIN_ARCHITECTURE.md`): `POST /api/brain/query`, `GET /api/brain/catalog`
and the existing module endpoints. No new data store; every number is fetched with the signed-in user's token and
the server applies role visibility per code, small-cell suppression and site / ward scope.

Files: `web/portal.html` + `web/portal.js` (one page, a section per portal), `web/explorer.js` + `web/explorer.css`
(the reusable explorer and SVG charts), `web/portal.css`, `app/ext_portals.py` (routes), `tests/test_portals.py`.
Dashboard integration: `web/app.js` (Portal link, post-login redirect, ASHA "My wards at a glance"); household
history: `web/h.js`.

## Who sees what

| URL | Roles | Lands here by default | Layout |
| --- | --- | --- | --- |
| `/portal/magics` | admin, coordinator | admin, coordinator | desktop |
| `/portal/health` | mo, jphn, doctor, medcol (admin) | mo, jphn, doctor, medcol | desktop |
| `/portal/dso` | dso (admin) | dso | desktop |
| `/portal/nio` | scientist (admin) | scientist | desktop |
| `/portal/ward` | ward, coordinator (LSGI view), admin | ward | phone first for ward members |
| `/` ASHA tab | asha | asha (unchanged landing + "My wards at a glance") | phone first |
| `/h/{code}` | household (passcode / OTP) | – | phone first; adds "History of this home" |
| lab | no portal; dashboard IDSP tab as before | | |

- `/portal` sends the user to their home (`GET /api/portal/me` → `home_href`).
- The HTML is static (the sign-in token lives in `sessionStorage.obs_token`, so the server cannot gate the page
  itself). The gate is `GET /api/portal/{name}`: 403 for other roles; the page then shows "not for your role" with a
  link to the user's own portal. Every data call is checked again by its own endpoint.
- No-name roles (scientist, dso, ward, lab) get suppressed cells (`<5`) from the brain, and the portals follow the
  complementary-disclosure rule: a total is never shown next to its parts when any part is hidden
  (`ObsExplorer.safeTotal`, and `/api/portal/ward/overview` drops `total` and `completion` when a part is hidden).
- Model outputs carry an `experimental` badge wherever they appear (charts, tables, tiles, the DSO model cards).
- Malayalam headings are machine-assisted; English is the reference (footer on every portal).

### What each portal shows

- **MAGICS:** coverage tiles (households, stickers active, GPS share, sampled, latest unsafe share); camps (per camp:
  registered, with findings, referred, counter records, open issues; counters per camp) from
  `/api/station-import/camps` + `/api/camp/{id}/summary`; follow-up completion (`/api/loop` + epidemic day-3/7
  follow-ups from `/api/portal/ward/overview`); data-quality queues (`/api/queues`); ASHA roster
  (`/api/onboarding/asha`) and ASHA activity (visits and illness reports by area × month); water-clinic coverage by
  area; brain status with "Refresh now (with models)"; external datasets (create mapping, upload with dry run); partner
  API keys (create: shown once; revoke); brain audit (admin); links to onboarding, station import, epidemic, ward view;
  explorer.
- **Health:** verified IDSP cases and water-borne share (12 weeks), cases by week and by area; water-borne expected vs
  observed per unit with 95 % band and exceedances (MO; JPHN/doctor/medcol see "not available"); camp clinical
  findings (BP ≥ 140/90, sugar ≥ 200, cataract, 2+ falls, Mini-Cog ≤ 2, doctor diagnoses where recorded) by area,
  age band or sex; household risk bands and high-band share by area; links to epidemic responses; explorer.
- **DSO:** this week's ward risk ranking (`/api/epidemic/risk`), responses awaiting the DSO and open responses,
  situation reports (opened as HTML with the token), model cards with metrics and accuracy notes
  (`/api/brain/models`), expected vs observed chart, high-risk household share; explorer (suppressed).
- **NIO:** water KPIs; unsafe share by area × month (small multiples); E. coli and coliform distributions; TDS by area
  × month and by band; unsafe share by source type; rainfall and unsafe share by week (two charts, one scale each);
  unsafe share by "flooded in 7 days"; WASH survey by area; drinking sources; diarrhoea rate by household water
  result; BP by TDS band; cohort "unsafe water AND diarrhoea in 14 days"; downloads (CSV of every panel, NIO-format
  XLSX/CSV); external datasets; explorer.
- **Ward / LSGI:** pick an area (coordinators first pick an LSGI); risk level and advice (English + Malayalam);
  drinking water (latest unsafe share, number tested, last 90 days); community advisories and public alerts; coming
  events; follow-up visits done / open / overdue / completion (counts only). Coordinators also get an "all areas"
  table.

### Endpoints added (`app/ext_portals.py`)

| Method and path | Who | What |
| --- | --- | --- |
| `GET /portal`, `GET /portal/{name}` | public HTML | The SPA (404 for unknown names) |
| `GET /api/portal/me` | signed-in | Role, home portal, allowed portals, suppression flag |
| `GET /api/portal/{name}` | the portal's roles (else 403) | Gate and portal description |
| `GET /api/portal/ward/overview` | ward, coordinator, admin | Per area: advisories, events, follow-up counts (1-4 hidden for no-name roles; totals dropped then) |

`GET /api/public/h/{code}/me` now also returns `on` (date) and `kind` for each advice (up to 20), for the household
history.

## The explorer (`web/explorer.js`)

`window.ObsExplorer`:

- `init({token, onUnauthorized})`, `catalog()`, `query(spec)` (adds the portal-side group-by **`area`** = ward when
  the record has one, else project site; sent as two brain queries and merged).
- `Explorer(el, catalog, {state, hashKey, csvName})`: measures (codes from the catalog, grouped by module, with the
  suggested aggregation), group-by (area, ward, LSGI, site, month, week, year, age band, sex, value, bands of a number,
  value of another observation), filters (dimension or code with operator/value; numeric codes get min/max sliders
  from the catalog stats; a date slider over the catalog's date span), cohort (all / any / none at household, person
  or ward level), chart choice, Run, copy link (state in the URL hash `#x=`), CSV.
- `renderResult(el, result, catalog, opts)`: table plus inline SVG chart: bars, lines over time (≤ 3 series, more fold
  into small multiples), small multiples by area (shared scale), a band chart (expected, 95 % interval, observed,
  exceedances), or tiles. `<5` for suppressed cells, `experimental` badge, CSV download, notes.
- `runPreset(el, preset, catalog)`, `adapt(catalog, spec)`: graceful degradation (below).

Charts use the first three categorical slots of the validated reference palette (light and dark steps in
`explorer.css`), one y-axis only, hover titles on every mark, and the table is always there (open or in "Table").

## How to add a preset view

A preset is a plain object in `web/portal.js`:

```js
const myPreset = {
  id: "tds-by-area",                         // CSV file name
  title: "TDS by area", ml: "…",             // English reference + Malayalam (machine-assisted)
  spec: { measures: [{ code: "water.tds", agg: "median" },
                     { code: "wash.tds_home", agg: "median", optional: true }],   // dropped if absent / no data
          group_by: ["area"], date_from: daysAgo(90) },
  chart: "bar",          // auto | bar | line | multiples | table | tiles; band views use wbCard()
  total: true,           // adds an "All" row (hidden automatically when a part is suppressed)
  order: ["low", "medium", "high"], labels: { "water.tds:median": "Median TDS" },  // optional
  intro: "One line on what the view means.",
};
// in the portal's render function:
grid.append(presetCard(myPreset));          // "Open in explorer" is added for analyst portals
```

Rules:

1. Codes may be named in presets, never in the explorer or the shared helpers.
2. Mark every measure that is not essential `optional: true`. If a required code is not in the role's catalog the card
   says "Not available for your role, or these observations are not collected yet"; if no measure has data it says
   "No data collected yet". Code filters, cohort conditions and code group-bys are always required.
3. Prefer `group_by: ["area"]` over `ward` or `site` so views work for wards and legacy project sites alike.
4. Do not put a total next to a breakdown yourself; use `total: true` (or `ObsExplorer.safeTotal`).
5. Add a brain query test for the preset's role in `tests/test_portals.py` (`q(client, role, spec)`; use `area(spec)`
   for the two queries behind `area`).

To add a whole portal: add it to `PORTALS` (and `HOME` if it is a role's landing page) in `app/ext_portals.py`, a
`render<Name>(main)` function and an entry in `RENDER` in `portal.js`, and extend the gate test.

## Screenshots and checks

`tests/test_portals.py` covers: pages served, CSP-safe pages (no inline scripts, no external origins), the gate for
every role × portal, home per role, the preset brain queries per role with demo data (including the JPHN model 403),
the ward overview's suppression and totals, no names or phones in anything a no-name role receives, suppressed small
cells, and the household history fields.

Visual check (demo data, playwright): `python -m tools.seed_demo --reset`, `python -m tools.seed_public_content --demo`,
`python -m tools.seed_edavanakkad`, `python -m tools.jobs epidemic --rank` (for the DSO/ward risk sections),
`python -m tools.jobs brain --full`, then `uvicorn app.main:app` and open each `/portal/...` as the matching demo user.

## Known limits

- Exceedance flags (`model.wb_exceed`) are not suppressed by the brain; with the upper bound visible a DSO can bound
  a hidden observed count (e.g. "above 2 but below 5"). Raise it with the brain owner if that matters.
- The `area` group-by costs two brain queries; totals use a third.
- Situation reports have no list endpoint; the DSO page reads them from the last 20 responses.
- Follow-up counts in the ward overview count epidemic day-3/7 follow-up tasks; camp referral follow-ups are in
  `/api/loop` (MAGICS page).
