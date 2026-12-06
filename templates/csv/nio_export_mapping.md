# NIO export: mapping (not yet known)

Status: **NIO's export columns are not known yet.** No file in `templates/csv/` shows NIO's real format.
Until NIO sends a sample export, the import uses a default guess, and that guess may be wrong.

## What we need from NIO

Ask Dr. Anas Abdulaziz (CSIR-NIO) for one sample export from their app, with at least 3 records, and
confirm the following. Write "none" where the app does not have it.

| # | We need | Why | Ask |
| --- | --- | --- | --- |
| 1 | Record id (unique per record) | Keeps re-imports from making duplicates | Is there an id column, and is it unique? |
| 2 | Date and time of collection | Matches records to our add-on visit and to the same day | Format? Local time or UTC? |
| 3 | Latitude and longitude | Location check against our one-tap GPS (50 m rule) | Decimal degrees? Which datum? |
| 4 | Sample or bottle id field | Joins NIO's record to our bottle code (the key) | Can the app hold our bottle code (W26-000123-5 or compact W260001235)? Which field? |
| 5 | Remarks or free-text field | We can find a household code (KL...) typed there as a fallback match | Is it there, and how long a text? |
| 6 | Phone number | Used only to match with the household's phone (stored as a hash) | Is it collected? In what format? |
| 7 | Export format and download frequency | Decides how often we import | CSV or Excel? Daily, or at the end of the week? |

Questions for the same call:

- Can the NIO app enter our bottle code in the sample-ID field at sampling time, or must we type it
  into the remarks field?
- Will NIO keep the record id stable after a correction?

## Default guess (used until NIO confirms)

The import endpoint `POST /api/import/nio` reads a column mapping from a JSON setting. The default guess is:

```
id, date, time, latitude, longitude, sample_id, remarks, phone
```

This is a guess only. Do not use it for live data until a sample export has been checked against it.

## How the mapping will be set in Admin

1. Get the sample export from NIO and save it as a CSV (UTF-8).
2. In the Admin settings, open the NIO import mapping. Each of our fields (record id, date, time,
   latitude, longitude, bottle code, remarks, phone) gets one column name from NIO's file. Fields with no
   NIO column are left blank.
3. Test with a small file first. The import reports `inserted, matched, proposed, unmatched`. Check that
   the counts look right and that the bottle codes match.
4. Save the mapping. Each later export uses the same mapping. If NIO changes its columns, change the
   mapping here, not in the code.

Rules that stay the same whatever the mapping is:

- Matching order: bottle code first, then a household code found in any free-text field, then a proposal
  by GPS (within 30 m, same date, phone hash if present). A person confirms every proposal.
- Phone numbers are stored only as a hash.
- A difference of more than 50 m between NIO's coordinates and our phone location opens a
  `location_conflict` issue for a person to check.
