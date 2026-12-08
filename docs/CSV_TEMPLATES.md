# CSV templates: column guide

Three templates live in `templates/csv/`. Each row is one record. Copy the file, do not type over the
header row, and keep the column order.

**Saving from Excel:** use *File > Save As > CSV UTF-8 (Comma delimited) (*.csv)*. Plain "CSV (Comma
delimited)" breaks Malayalam text. The importer reads UTF-8 (a BOM from Excel is fine). Do not save as
`.xlsx` for upload.

**Examples in the templates:** the rows in `addon_entry.csv` and `lab_results.csv` are fake. Delete them
before you enter real data. The add-on examples are marked `EXAMPLE - delete` in the collector column.

## Shared formats

| Format | Rule | Example |
| --- | --- | --- |
| Dates | `YYYY-MM-DD` | `2026-12-07` |
| Yes / no | `1` = yes, `0` = no. Leave blank only where the column says optional | `1` |
| Household code | Compact form, 15 characters, no dashes. The sticker also prints a display form `KL-07-045-012-0234-4`; type the compact form into the CSV | `KL0704501200018` |
| Bottle code | Compact form, 10 characters, no dashes. Display form `W26-000123-5` is shown on the label | `W260000010` |
| Symptoms | Space-separated from: `diarrhoea vomiting fever jaundice` (British spelling) | `diarrhoea vomiting` |
| Bottle codes | Space-separated if more than one, in one cell | `W260000010 W260000023` |
| Source kind | One of: `piped open_well borewell public_well public_tap tanker sump pond backwater packaged other` | `open_well` |
| Numbers | Plain digits, no commas or units | `800` |

Leave a cell empty (nothing between the commas) if there is no value. Do not type `NA`, `-` or `0` to
mean "unknown".

## 1. `addon_entry.csv` (MAGICS add-on, one row per household visit)

Header, in this order (from the field-day brief, section 8.1):

`hh_code,collected_on,collector,mode,consent,head_name,phone,whatsapp,house_name,landmark,members_total,n_under5,n_over60,households_sharing,sampled_source_kind,bottle_codes,ill_2wk,ill_count,ill_symptoms,workdays_lost,schooldays_lost,nio_record_ref`

| Column | Required | Allowed values / format | Notes |
| --- | --- | --- | --- |
| `hh_code` | yes | Household code, compact form | Must be an issued household. The last digit is a check digit; a wrong digit is rejected. |
| `collected_on` | yes | `YYYY-MM-DD` | Date of the visit. |
| `collector` | yes | Free text, name of the person who collected | Use the name as on the team list. |
| `mode` | yes | `phone`, `paper` or `csv` | Use `paper` for visits written on the paper slip and typed in here. |
| `consent` | yes | `1` or `0` | `1` = household agreed to share the answers. |
| `head_name` | optional | Free text | Personal data. Only enter if the family agreed. Stored in the restricted table. |
| `phone` | optional | Mobile number as the family gives it | Personal data. Used later for the household OTP. Only if the family gave it. |
| `whatsapp` | optional | 10-digit WhatsApp number, or `same` when it is the phone number | Personal data. Lets the family get its one-time code on WhatsApp. Only if the family agreed. Ignored when `consent` is 0. |
| `house_name` | optional | Free text | As the family says it. |
| `landmark` | optional | Free text | Nearest known place. |
| `members_total` | yes | Whole number, 1 or more | Everyone who lives in the house. |
| `n_under5` | yes | Whole number, 0 or more | Count, not names. |
| `n_over60` | yes | Whole number, 0 or more | Count, not names. |
| `households_sharing` | yes | Whole number, 1 or more | Households that use the same source. Count this house too (confirm with Dr. Anas / the team lead before the field day). |
| `sampled_source_kind` | yes | Source kind list above | The source the bottle was filled from. For a flat, use `sump` or `public_tap` and note the building. |
| `bottle_codes` | yes | Bottle codes, space-separated | Bottle codes from this visit. A code that is not in an issued batch is rejected or flagged; check the import result. |
| `ill_2wk` | yes | `1` or `0` | Anyone ill in the last 2 weeks. |
| `ill_count` | yes | Whole number, 0 or more | Number of people ill. Use `0` when `ill_2wk` is `0`. |
| `ill_symptoms` | optional | Symptom list above, space-separated | Blank when nobody was ill. |
| `workdays_lost` | yes | Whole number, 0 or more | Total workdays lost by the household in the last 2 weeks. |
| `schooldays_lost` | yes | Whole number, 0 or more | Total school days missed. |
| `nio_record_ref` | optional | NIO's record id | Fill only if NIO gave the id on the form. Leave blank otherwise; NIO matching works from the bottle code. |

Common mistakes:

- **Wrong digit in `hh_code`.** The last digit is a check digit. A typo fails the check and the row is
  rejected. Re-read the code from the sticker, do not guess.
- **Bottle code typed when it was scanned (or the reverse).** The bottle label has the code in barcode
  and in print. Type from the printed text, check it against the barcode, and check that the first letter
  is `W`. Old `WS-` codes still work, but new bottles are `W`.
- **Dates typed as `07/12/2026` or `7-12-26`.** Excel may change the format on its own. Format the column
  as Text before typing, or check each date.
- **`1`/`0` replaced with `yes`/`no`, or `Y`/`N`.** Only `1` and `0` are accepted.
- **Symptoms separated by commas.** Use spaces. `diarrhoea,vomiting` is not read as two symptoms.
- **Extra column added or column order changed.** Keep the header exactly as given.
- **Names in `collector` or `ill_count`.** Counts are numbers. Names go only in `head_name`.

## 2. `lab_results.csv` (lab results, existing `/api/import/lab`)

Header:

`sample_id,method,result,ecoli_cfu,coliform_cfu,vibrio,amr_note,tested_on`

| Column | Required | Allowed values / format | Notes |
| --- | --- | --- | --- |
| `sample_id` | yes | Bottle code (`W...`) or old `WS-000123` | New bottles use the W code, typed in compact form (no dashes). |
| `method` | no (defaults to `nio_lab`) | `nio_lab` or `aquadip` | A row with any other value is skipped and its row number is reported back. |
| `result` | yes | `pos` or `neg` | Any other value skips the row. |
| `ecoli_cfu` | no | Number, colony forming units | Blank if not measured. |
| `coliform_cfu` | no | Number | Blank if not measured. |
| `vibrio` | no | Free text | As the lab reports it. |
| `amr_note` | no | Free text | Antimicrobial resistance note from the lab. |
| `tested_on` | no | `YYYY-MM-DD` | Date the sample was tested. |

Notes:

- The same bottle can have two results, one per `method`. The import overwrites only the row with the
  same `sample_id` and `method`.
- The response lists `skipped_rows` by line number (header is line 1). Fix those rows and re-upload.
- Write `pos` / `neg` in lower case.
- The examples use W codes that are fake. Replace them with the codes from the lab sheet.

## 3. `nio_export_mapping.md` (NIO export, not a template yet)

NIO's export format is not known. The file explains what we need from NIO and how the column mapping will
be set in Admin. There is no CSV header to fill in until NIO sends a sample export.

## ASHA roster with simple logins (optional columns)

The ASHA roster upload (Onboarding → ASHA) accepts two optional columns, `username` and `password`:

    lsgd_code,ward_no,ward_name,asha_name,asha_phone,role,username,password
    G07036,11,Church,<name>,<10-digit phone>,primary,asha11,<10+ characters>

- Without them, each new ASHA gets `asha<phone>` and a random one-time password she must change.
- With them, the account uses the given username (lower case, a-z 0-9 . _ -) and password (at least 10
  characters) and is NOT forced to change it. One person covering two wards: repeat the same username.
- Re-uploading with a new password for an existing username resets that password.
- Keep this file private (it holds passwords). Do not commit it.

## ASHA roster: replace mode (the file is the full roster for its wards)

Use this to correct who covers which ward. Onboarding → **ASHA roster** tab → choose the CSV → tick
**"This file is the full roster for these wards (replace existing assignments)"** (Malayalam: "ഈ ഫയൽ ഈ
വാർഡുകളുടെ മുഴുവൻ ആശ പട്ടികയാണ്…") → **Upload** → confirm. API: `POST /api/onboarding/asha/upload` with
`mode=replace` as a form field or query parameter (default `mode=add` behaves exactly as before).

Same columns as above (`username` and `password` recommended):

    lsgd_code,ward_no,ward_name,asha_name,asha_phone,role,username,password
    G07036,4,FHC,<name>,<10-digit phone>,primary,asha04,<10+ characters>
    G07036,5,Panchayat,<name>,<10-digit phone>,primary,asha05,<10+ characters>

What happens, for every ward named in the file (other wards are not touched):

- ASHA assignments in that ward that are not in the file are ended. They move to the assignment history
  (reason `replaced`) and each one is written to the geography change log.
- Existing usernames take the row's name and phone. If another ASHA account still holds that phone, the phone
  is cleared there (logged as `asha_phone_moved`): one phone, one account.
- A username whose phone differs from before is treated as a **new person**: the password is reset (to the
  file's `password`, or a new one-time password shown once), failed sign-ins are cleared, and every device
  sign-in of that username is revoked, so the previous holder is signed out everywhere.
- `ward_name` / `ward_name_ml` correct the ward's name (logged as `ward_edit`), e.g. Panchayath → Panchayat.
- ASHA accounts left with no ward anywhere are not deleted. They are deactivated (cannot sign in, devices
  signed out); Geography changes → reactivate brings one back.
- All or nothing: if any row has a problem (bad phone, unknown ward, one phone given for two usernames…),
  nothing is changed and the problem rows are listed. Fix them and upload the whole file again.
- Uploading the same file twice is safe: the second upload changes nothing.

The response (and the yellow "Roster replaced" box on the page) lists: assignments added, assignments ended
(username + ward), names changed, phones changed, new person on an existing username, passwords reset, device
sign-ins revoked, accounts deactivated, ward names corrected. New accounts' one-time passwords appear below it
as before.

The Geography → wards CSV also corrects names of existing wards (a blank name never wipes one); each rename is
logged and listed in `wards_renamed`.
