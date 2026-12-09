# Surveyor permissions (Wave 2)

Surveyors normally answer only on the household and survey screens (`SURVEYOR_PATHS` in `app/security.py`).
Dr Pai decided (9 Dec 2026) that individual surveyors can be given the right to record larval surveys and market
inspections. An admin or coordinator grants it one person at a time on `/oh/grants`.

| Permission | Opens | Routes |
| --- | --- | --- |
| `larval_survey` | `/oh/vector`: larval survey entry and CSV upload, breeding-site reports with photo, ward indices and summary | `/api/oh/vector/survey`, `survey/csv`, `template.csv`, `report`, `report/{rid}/photo`, `summary`, `indices` |
| `market_inspection` | `/oh/market`: register a market or slaughter point, inspections, die-off reports, scores | `/api/w2/market/config`, `summary`, `facilities`, `scores`, `inspections`, `reports` |

- The table is `w2_field_grant` (username, capability, granted_by, granted_at, note). Withdrawing deletes the row;
  the request log keeps who did it.
- A grant only lifts the surveyor route block. Each endpoint's own role check still applies.
- Granted surveyors never get the vector case line list (`/api/oh/vector/cases`), the risk run or Brain access, and
  ward case counts of 1-4 are hidden from them in the vector summary.
- `security.current_user` asks `app.wave2.grants.granted_paths()` only for surveyor accounts on routes outside
  `SURVEYOR_PATHS`; without Wave 2 installed nothing changes.

Endpoints: `GET /api/w2/grants` and `PUT /api/w2/grants/{username}/{capability}` with `{"on": true|false}` (admin,
coordinator); `GET /api/w2/grants/mine` (the signed-in surveyor's own permissions).
