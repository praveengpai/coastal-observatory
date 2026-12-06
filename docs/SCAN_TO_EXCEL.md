# Scan to Excel: from paper counter sheets to the camp database

At a camp the special counters (Vitals, ECG, Ophthalmology, Dental, ENT, Hearing, General medicine, Dermatology,
Fall risk, Dementia screening) record findings on tick sheets, 15-20 patients per sheet. For now a Claude agent reads
the photographs and fills the upload template; a person checks it against the paper; then it is uploaded. The same
route takes the registration register. Nothing reaches the database until a person has checked and confirmed.

## Privacy, read first

- **Counter sheets carry OP numbers and findings, no names.** They can be photographed and sent to the Claude project.
- **The registration register carries names and phone numbers.** Extract it only in the MAGICS-controlled
  environment (the project where the team already works with household and patient data), never in a personal chat
  or an unmanaged tool. Do not paste its contents anywhere else.
- **Keep the paper.** The paper sheets and register are the source of truth for as long as the project keeps camp
  records. Photographs on phones are deleted once the upload is confirmed and the paper is filed.
- The review workbook of a counter sheet has no names. The registration workbook does: store it with the same care as
  the register itself.

## The workflow

1. **Photograph or scan each counter sheet.** Phone camera held flat above the page, good even light (no shadow of
   the phone or hand), the whole page in frame including the four corner marks, text upright. One image per page;
   if a sheet has a back page, photograph it too. Name files `<counter>_sheet<N>.jpg`, e.g. `eye_sheet2.jpg`.
2. **Upload the images to the Claude project** (MAGICS-controlled environment) together with the template for that
   counter (`station_<key>.xlsx`, from the import page or `GET /api/camp/templates/<key>.xlsx`).
3. **A Claude agent reads the images and fills the template** using the extraction prompt below. Output: one workbook
   per counter, `station_<key>.xlsx`, first sheet `data`, one row per sheet row.
4. **Run the checker** on the workbook:
   ```
   python -m tools.validate_extraction station_eye.xlsx --camp C-07-261213-1 --registration registration.xlsx
   ```
   It runs the same validation as the API dry run, plus duplicate OPs, OPs missing from the registration file, and
   sheet/row gaps. It writes `station_eye_review.xlsx` with cells coloured and an `_issues` column and `issues` sheet
   (red = error, cannot be uploaded; amber = warning, check; yellow = the extractor was unsure). Exit code 1 means
   errors remain.
5. **A person checks every coloured cell against the paper** and corrects the workbook (Excel offers dropdowns for
   allowed values). Re-run step 4 until there are no red cells. Warnings may stay if the paper really says that.
   Clear the `_confidence` column or leave it: the upload ignores columns starting with `_`.
6. **Upload** on the Station import page (`/station-import`): choose camp, choose counter, choose the file, press
   **Check file** (dry run, saves nothing), read the red and amber rows, then **Confirm and save**. Re-uploading a
   corrected file is safe: rows are keyed by camp + OP + counter and replaced, never duplicated.
7. **Registration** is the same route with the counter set to Registration. Upload it before or after the counters;
   findings for an OP that is not yet registered are saved with a warning and linked when the register arrives.

## Template contract

Files are `station_<key>.csv` / `.xlsx`; columns are `camp_id, op_no, sheet_no, row_no`, the counter's fields, then
`remarks`. Yes/no is `1`/`0`, blank means not done / not recorded. The registration register is
`camp_id, op_no, name, age, sex (m|f|o), phone, whatsapp, hh_code, ward_no, remarks`.

Counters and fields:

- `vitals` (Vitals): sbp (60-260), dbp (30-160), pulse (30-200), spo2 (70-100), temp_c (34-42), weight_kg (2-200), height_cm (40-220), rbs (30-600), hb (3-20)
- `ecg` (ECG): ecg_done (1/0), ecg_result (normal | abnormal | inconclusive), ecg_refer (1/0)
- `eye` (Ophthalmology): va_r (Snellen 6/6, 6/60, 3/60, CF, HM, PL, NPL), va_l (Snellen 6/6, 6/60, 3/60, CF, HM, PL, NPL), cataract (none | r | l | both), retinopathy (none | suspect | present | not_examined), glaucoma_suspect (1/0), other_eye (text), spectacles_advised (1/0), eye_refer (1/0)
- `dental` (Dental): caries_n (0-32), missing_n (0-32), periodontal (healthy | gingivitis | periodontitis), oral_lesion (1/0), dental_refer (1/0)
- `ent` (ENT): ear_wax (1/0), ear_discharge (1/0), nasal (1/0), throat (1/0), ent_refer (1/0)
- `hearing` (Hearing): hearing_r (normal | impaired), hearing_l (normal | impaired), hearing_aid_advised (1/0), hearing_refer (1/0)
- `genmed` (General medicine): htn (1/0), dm (1/0), copd_asthma (1/0), cad (1/0), ckd (1/0), anaemia (1/0), thyroid (1/0), arthritis (1/0), epilepsy (1/0), mental_health (1/0), other_dx (text), genmed_refer (1/0)
- `derm` (Dermatology): fungal (1/0), scabies (1/0), eczema (1/0), psoriasis (1/0), leprosy_suspect (1/0), other_skin (text), derm_refer (1/0)
- `fall` (Fall risk): falls_12m (0-50), tug_seconds (3-120), fear_of_falling (1/0), fall_risk (low | moderate | high), fall_refer (1/0)
- `dementia` (Dementia screening): minicog (0-5), cognitive_concern (1/0), dementia_refer (1/0)
Plausible ranges are enforced: sbp 60-260, dbp 30-160, pulse 30-200, SpO2 70-100, temperature 34-42, weight 2-200 kg,
height 40-220 cm, RBS 30-600, Hb 3-20, Mini-Cog 0-5, TUG 3-120 s, OP number 1-999. A value outside a range is an error
(it is probably a misread digit); the reader must not "fix" it, only flag it.

## Extraction prompt

Paste this section, then the template and the images, to the Claude agent.

> You are extracting a paper counter sheet from a health camp into a spreadsheet. Accuracy matters more than
> completeness: a blank cell that a person fills in is better than a wrong value that nobody notices.
>
> **Input:** photographs of one counter's sheets (pages in order), and the template `station_<key>.xlsx` for that
> counter. Use the template's column names exactly and in the same order. Do not add, rename or reorder columns,
> except the single extra column `_confidence` at the end.
>
> **Output:** the same workbook, first sheet named `data`, header in row 1, and one row per patient row on the sheets,
> in the order printed: sheet 1 rows 1-N, then sheet 2, and so on. Fill `camp_id` from the camp ID printed on the sheet
> header (the same for every row). Fill `sheet_no` (the page number printed or, if none, the order of the photographs
> starting at 1) and `row_no` (the printed row number on that page, or the position from the top starting at 1).
>
> **OP number (`op_no`):** read it from the pre-printed sticker or digits on that row, as a whole number without
> leading zeros (OP 007 becomes 7). If the OP is missing, illegible, or you are not certain of every digit, leave
> `op_no` blank and put `op_no` in `_confidence`. Never infer an OP from the row above or below. If a row has no OP
> and no findings, skip it.
>
> **Values:**
> - Yes/no cells: a tick, cross-in-yes, "Y" or circled yes is `1`; an explicit "No", "N" or a cross in the no box is
>   `0`; an empty cell is blank (not `0`). A cell that has both marks, or a mark between two boxes, is blank and flagged.
> - Numbers: digits only, no units. Decimal point where written (`36.8`). If a digit could be read two ways (1/7,
>   4/9, 0/6, 5/6), do not choose: leave the cell blank and flag it. A crossed-out and rewritten value is read as the
>   rewritten value and flagged.
> - Allowed words (for example `normal`, `abnormal`, `inconclusive`; `none`, `r`, `l`, `both`; `low`, `moderate`,
>   `high`): use only the words listed for that column in the template's `guide` sheet, in lower case. If the sheet
>   says something else (a longer note, an abbreviation you cannot map with certainty), leave the cell blank, flag it,
>   and copy the original wording into `remarks`.
> - Vision (`va_r`, `va_l`): Snellen as written (`6/6`, `6/9`, `6/60`, `3/60`), or `CF`, `HM`, `PL`, `NPL`. `20/20`
>   style entries are not Snellen 6/x: keep them as written and flag them.
> - Free-text columns (`other_eye`, `other_dx`, `other_skin`, `remarks`): copy what is written, shortened only by
>   removing filler, up to 200 characters.
> - Do not calculate anything (no BMI, no risk category) and do not fill a column the sheet does not have.
>
> **Never guess.** If you cannot read a cell with certainty, leave it blank and flag it. Do not use a typical or
> "most likely" value. Do not copy a value from a neighbouring row. Do not correct a value because it looks
> implausible: write it as read and flag it; the checker will mark out-of-range values for the reviewer.
>
> **Marking uncertainty:** in the `_confidence` column of that row, list every cell you were unsure of, separated by
> semicolons, as `column` or `column=reason`, for example `sbp=smudged; va_r=7 or 1?; op_no`. Use the exact column
> name. A blank cell that is blank because the sheet is blank is not flagged; a blank cell that is blank because you
> could not read it is always flagged. Also highlight each flagged cell in yellow (fill `FFF2A8`). A row with nothing
> unsure leaves `_confidence` empty.
>
> **When finished,** reply with: the number of rows extracted, the number of flagged cells, any page you could not
> read at all (and why: blur, shadow, cut-off corner), and any row where you suspect two patients share an OP. Do not
> summarise clinical findings.

For the registration register use the same prompt with the registration columns. Extra rules: `sex` is `m`, `f` or `o`
(blank if the register says nothing); `phone` and `whatsapp` are the digits as written (the importer removes spaces,
`+91` and a leading 0), flag any number that does not have ten digits; `hh_code` only if a household sticker code is
written (copy it exactly, flag if a digit is unclear), otherwise blank; `ward_no` the ward number as written.

## What the checker and the upload check

Errors (the row is not saved): OP not a whole number 1-999; duplicate OP in the same file; `camp_id` different from the
camp chosen; a value outside its allowed list or plausible range; Snellen not like `6/6`; bad sex or phone in the
register. Warnings (the row is saved): diastolic not below systolic, only one of the BP pair, implausible BMI from
weight and height, ECG result without `ecg_done`, an OP not yet in the registration register (the checker, given
`--registration`, flags it before upload; the API saves it and opens an `unlinked_casesheet` issue), a household code
that is unknown or has a bad check digit (the register row is saved without a household link), sheet/row gaps and
duplicates, unknown columns (ignored).

## After the camp

`GET /api/camp/<camp_id>/summary` (the Station import page shows it) gives counts per counter, referrals and abnormal
findings: ECG abnormal, BP 140/90 or higher, RBS 200 or higher, cataract, Mini-Cog 2 or less, high fall risk.
Everyone who can sign in sees counts; OP lists and the follow-up list are for the roles that may see names and phones.
`GET /api/camp/<camp_id>/followup` is the referral follow-up list: referred patients with phone, WhatsApp, household,
ward, the counters that referred them and the reasons.

## Reading the printed counter sheets (added at integration)

- **Tick boxes:** in any row that has an OP label or OP digits, a ticked box is `1` and an empty box is `0`. A row
  with no OP at all is skipped (not seen).
- **Choice letters:** the sheets use one capital letter per choice. Copy the letter as written; the importer
  converts it: ecg_result N/A/I, cataract N/R/L/B, retinopathy N/S/P/X, periodontal H/G/P, hearing N/I,
  fall_risk L/M/H.
- **OP number:** read it from the sticker (barcode digits `07 261213 1 047` → OP 047) or from the three digit boxes.
