# Water sampling field guide: 7 and 8 December 2026

For the MAGICS and CSIR-NIO team. Print one copy per team. English is the reference; Malayalam lines are
machine-assisted and must be checked by a Malayalam speaker before printing.

## 1. What each team carries

- **Bottles with paired barcodes.** Each bottle has code A on the bottle and a matching code B on a slip.
  The code is printed as a barcode and as text (for example `W26-000123-5`). Count the bottles against the
  batch list before leaving the office.
- **Household slips.** One slip per house. The slip carries code B and the household code. The family keeps it.
- **Add-on forms** (paper, one per house) unless the phone form is in use.
- **Household QR stickers** only if they have been printed for this ward. If not, they go up later; nothing is lost.
- **Label paper:** bottle barcodes are on A4 2 x 7 sheets (99.1 x 38.1 mm, Avery L7163 type). Use waterproof white vinyl or polyester labels, print at 100%, and phone-test one label first.
- **Cold box with ice packs.**
- **Pens (permanent black for labels), clipboard, zip bags, spare slips, the batch list.**
- **Phone** (charged), with NIO's app and the Observatory login, if you have them.

മലയാളം: ഓരോ വീടിനും ഒരു സ്ലിപ്പ്. കുപ്പിയിലെ കോഡും സ്ലിപ്പിലെ കോഡും ഒന്നുതന്നെ ആയിരിക്കണം.

## 2. At each house

1. **Greet and explain** in Malayalam: we are testing the water of this house, it takes a few minutes,
   and the family will get the result.
   മലയാളം: ഈ വീട്ടിലെ വെള്ളം പരിശോധിക്കുകയാണ്. ഫലം വീട്ടുകാരെ അറിയിക്കും.
2. **Ask for consent.** If the family says no, record the answer on the form and do not take their name.
3. **Ask which source they drink from** (and cook with). Note the kind: well, tap, borewell, tanker, sump, and so on.
4. **Label bottle A.** Stick bottle code A on the bottle. Check the number against the batch list.
5. **Fill the bottle from the source** as trained. Close the cap firmly.
6. **Stick the matching copy B** on the household slip (not handwritten: stick the barcode). If a second
   copy is needed for our add-on form, write the code there clearly. If a household QR sticker is being put
   up today, stick its small copy on the slip and the form too. The slip goes to the family.
   മലയാളം: ഈ സ്ലിപ്പ് കുടുംബം സൂക്ഷിക്കണം.
7. **Fill the add-on form:** household code, date, collector, members, under 5 and over 60, illness in the
   last 2 weeks, symptoms, workdays and school days lost, source kind, bottle code, consent.
8. **Record the house in NIO's app or form,** entering the bottle code exactly as on bottle A. If one of our
   team has a phone with the Observatory app, scan the household code and take one GPS reading standing at
   the house entrance (not at a distant public source). Paper forms never carry a location.
9. **Tell the family the report will be given at the health camp on 13 Dec** (SP Sabha LP School, 9 am to 2 pm, registration closes 12:30) and to bring the slip. For details, contact the ASHA.
10. **Put the bottle in the cold box** straight away and write the time on the batch sheet.

**No phone on the team?** Skip step 8. The house is located later, from NIO's export or by a phone visit
with the household sticker. Do not guess a location on paper.

**Flats and apartments:** the shared source (for example the sump or overhead tank) is the source to sample,
and it is marked as shared. Write the building name and each flat number that uses the source. Each visited
flat still gets its own slip and add-on form. Whether one bottle code can serve several flats is to be
confirmed with Dr. Anas before 7 December (see section 5).

**Cold chain:** keep bottles cool from the first house to the lab. Hand them over in the cold box and write
the time of handover on the batch sheet. Never leave bottles in a hot car.
മലയാളം: കുപ്പികൾ തണുപ്പിൽ വയ്ക്കുക. ലാബിൽ ഏൽപ്പിച്ച സമയം എഴുതുക.

## 3. Back at the office (same evening)

1. Count the bottles: taken, handed to the lab, left over. Write down any difference and why.
2. Type the add-on forms into `templates/csv/addon_entry.csv` (see `docs/CSV_TEMPLATES.md`). Save as
   **CSV UTF-8**, not plain CSV, or Malayalam text breaks.
3. Upload the file through the add-on import (coordinator or admin). Read the result: `inserted`, `updated`,
   `errors`. Fix the rows listed in `errors` and upload them again.
4. Keep the paper forms in the file tray, by ward.

## 4. Results: lab results on 8 December, reports handed over at the camp on 13 December

All families receive their written report at the health camp (SP Sabha LP School, Vypin, Sun 13 Dec, 9 am to 2 pm; registration closes 12:30). **Positive (unsafe) results should not wait for the camp:** the ASHA tells those families on 8-9 Dec.

- When the lab sends results, enter them in `templates/csv/lab_results.csv` with the bottle code as
  `sample_id`, and upload them with the lab import.
- Tell each family their result by the method agreed (see section 5). The slip with code B is the family's
  reference.
- **If the water is positive (unsafe for drinking)**, tell the family in Malayalam and English:
  - Boil drinking water and let it cool before use. Chlorinate the source only if the team has tablets and
    the method is agreed.
  - Keep the water container covered.
  - Wash hands with soap after the toilet and before food.
  - Watch for diarrhoea, vomiting, fever or jaundice. If any starts, give ORS and go to the PHC.
  - The ASHA will visit. Give the family the ASHA's name and number from the ward contact list.
    മലയാളം: വെള്ളം തിളപ്പിച്ച് ആറിയ ശേഷം മാത്രം കുടിക്കുക. ആശാ പ്രവർത്തക വീട്ടിൽ വരും.
- **If the water is negative**, tell the family to keep the source clean and to report any illness.

The advice wording must be agreed with Dr. Anas (NIO) and the MAGICS medical lead before 8 December.

## 5. Questions to settle with Dr. Anas (NIO) before 7 December

1. Does the NIO app have a **sample-ID or remarks field** where we can type our bottle code? Which one?
2. What is the **export format** (CSV or Excel), and which columns does it have?
3. How often will NIO **download or share** the export: daily, or at the end of the week?
4. Can **one bottle code serve several flats** that share a sump or tank, or must each flat have its own bottle?
5. Who gives families their **result**: NIO, MAGICS, or both, and on what sheet?
6. What are the **lab handover** time and place each day, and who signs for the bottles?
