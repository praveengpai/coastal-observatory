# Survey options: what was guessed or added, and why

The household WASH survey is CSIR-NIO's own (their Google Form). NIO's export only shows answers somebody picked,
so some options had to be reconstructed, and a few lists were incomplete or overlapping. This note lists every
option and rule that is **not** taken from NIO's export, with the standard it follows. The schema is
`app/nio_schema.py` (`GUESSED`, `TYPE_GUESSED`, `REL_CHANGED`, `EXTRAS`); the ODK form and the web form are both built
from it.

**Rules kept throughout**
- Options NIO's export showed keep their **name and label unchanged**, so the NIO-format export reads exactly like
  NIO's own file (tested in `tests/test_register.py::test_observed_nio_options_never_changed`).
- Where NIO's label is ambiguous, only the **text shown to the interviewer** changes (`Opt.show`); the export still
  writes NIO's label. Example: ">5m" is shown as "5 to 10 m" because ">10m" is a separate option.
- New questions are **MAGICS extras**: stored with the survey, never added as NIO export columns (NIO's 51 columns
  stay as they are).
- Everything here is a proposal until NIO confirms it (see "Decisions for the owner" at the end).

**Sources**
- **JMP 2018 core questions**: WHO/UNICEF Joint Monitoring Programme, *Core questions on drinking water, sanitation
  and hygiene for household surveys: 2018 update*.
- **JMP ladders**: WHO/UNICEF JMP, *Progress on drinking water, sanitation and hygiene: 2017 update and SDG
  baselines* (definitions of improved / unimproved / surface water; basic / limited sanitation; basic / limited /
  no-facility hygiene).
- **NFHS-5**: National Family Health Survey 2019-21 (IIPS, MoHFW), Household Questionnaire: main source of drinking
  water, water treatment, toilet facility, shared toilet.
- **DHS**: Demographic and Health Surveys household questionnaire, disposal of the youngest child's stools (the
  categories JMP uses for child-faeces disposal).
- **Kerala practice**: KWA / Jal Jeevan Mission piped supply, open wells chlorinated with bleaching powder after the
  monsoon, rainwater harvesting tanks, 20-litre cans, RO/UV purifiers, boiled water with jeerakam or patimukham,
  leach pits sold as "septic tanks", high water table and tidal flooding, salinity and iron in wells, Haritha Karma
  Sena waste collection, dry-day campaigns. The 7.5 m well-to-septic-tank/soak-pit distance in the hint is the
  Kerala Panchayat / Municipality Building Rules requirement (owner: confirm the current rule number before printing).

## Changes, question by question

| Question (field) | Added or guessed options / change | Why (source) |
| --- | --- | --- |
| Source of drinking water (`drinking_source`) | Guessed: open well, borewell, public well, tanker. Added: public tap / standpipe, rainwater (harvested), community RO plant / water ATM, river-pond-canal-backwater, other (+ "which?" extra). Shown label for *Municipal supply* says KWA / panchayat / JJM pipe; *Bottled* says bottled or can | JMP 2018 core question W1 and NFHS-5 source codes (public tap, rainwater, surface water, packaged water; NFHS-5 also lists community RO plant). Each option maps to a JMP class (`nio_schema.JMP_DRINKING`). |
| Is the well protected? (`well_protected`, **extra**) | yes / partly / no / don't know; asked when an open or public well is a drinking source | JMP separates protected from unprotected dug wells (improved vs unimproved). Without it a well cannot be placed on the ladder. |
| Other household water (`other_water_source`) | Added public tap, rainwater, other | Same lists as above (exhaustive). |
| Hours of supply (`supply_hours`) | Added "No piped supply" | Households without KWA supply had no correct answer. |
| Storing of water (`water_storage`) | Added pots/buckets/cans, other | JMP and NFHS ask about household storage containers; most Kerala homes without tanks store in vessels. "No storage" stays exclusive. |
| Cleaning / chlorination (`tank_cleaning`) | Relevance: also asked when an open well is used, even with no tank (`REL_CHANGED`) | The question covers wells ("storage tanks/wells"); Kerala chlorinates wells with bleaching powder. |
| Type of test (`test_type`) | Added "Don't know" (exclusive) | Families often do not know which test was done. |
| Treatment before drinking (`drinking_treatment`) | Added electric purifier (RO/UV), chlorine tablet or bleach, alum, strain through cloth, let it stand and settle, other. Shown label for *Filtering*: candle, ceramic or sand filter. Hint: jeerakam / patimukham water counts as boiling only if it reaches a rolling boil | JMP 2018 treatment question and NFHS-5 treatment codes (boil, alum, bleach/chlorine, cloth, filter, electronic purifier, settle). Separating RO/UV from candle filters matters for the lab comparison. |
| Water acceptable (`water_acceptable`) | Hint only: salty = taste (salinity), reddish/yellow or stains = colour (iron), rotten-egg = smell; if several, pick the main one | NIO's single-choice type is kept for export; see decisions. |
| Open defecation (`open_defecation`) | Guessed "Yes, all ages". Hint: beach, backwater banks, canals count; several groups = all ages | NIO's single-choice type is kept for export. |
| Toilet shared? (`toilet_shared`, **extra**) | yes / no | JMP: an improved facility shared with other households is "limited", not "basic"; NFHS-5 asks the same. |
| Child stools (`child_stools`) | Added put/rinsed into toilet, put/rinsed into drain or ditch, buried, left in the open. Relevance now "children under 10 > 0" instead of "any children" (`REL_CHANGED`) | DHS / JMP child-faeces categories (safe: child used toilet, rinsed into toilet, buried; unsafe: drain, garbage, open). Older children use the toilet themselves. |
| Type of septic tank (`septic_type`) | Guessed "No septic tank" (shown as: flushes to a drain, canal or open ground). Added twin pits / leach pits, connected to a sewer, don't know. Hint: ask where the toilet flushes to. Tank follow-ups skip "no tank" and "sewer" (`REL_CHANGED`) | JMP / NFHS-5 toilet facility: flush to sewer / septic tank / pit / elsewhere / don't know where. Many Kerala "septic tanks" are unlined leach pits, which matter in a high water table. |
| Make of tank (`septic_make`) | Added don't know. Shown label: indigenous = built on site (rings, bricks) | Exhaustive. |
| Distance tank to water source (`septic_distance`) | Guessed "<5m"; added don't know. Shown as "Less than 5 m", "5 to 10 m", "More than 10 m" (NIO's ">5m" and ">10m" overlap; export keeps NIO's labels). Hint: nearest well or borewell, own or neighbour's; building rules ask for 7.5 m | Mutually exclusive categories without changing NIO's values. |
| Emptying (`septic_emptying`) | Guessed every 2-3 years; added don't know | JMP 2018 asks whether and when the tank or pit was emptied; don't know is common. |
| Garbage (`garbage`) | Hint: composting, bio-bin or burying = within yard | Keeps NIO's three options exclusive. |
| Non-biodegradable waste (`nonbio_waste`) | Guessed burnt, designated area, elsewhere. Shown label: service provider = Haritha Karma Sena | Kerala practice. |
| Grey water (`grey_water`) | Added soak pit in the compound, other | The most common Kerala arrangement was missing. |
| Handwashing place (`handwash_obs`, **extra**) | Observed: water and soap / water, no soap / no water / no handwashing place / not allowed to see | JMP 2018 core hygiene question is an **observation**; self-reported handwashing (NIO's yes/no, kept) over-reports. Gives the JMP hygiene ladder. |
| Mosquito control (`mosquito_control`) | Guessed "Other". Added mosquito nets, coils / vaporiser / cream, remove standing water (dry day) | Common Kerala methods; "No" stays exclusive. |
| Disease treatment (`disease_treatment`) | Added medicine from a pharmacy (no doctor) | Self-medication from pharmacies is common and is neither "doctor" nor "home remedy". |
| Age group affected (`disease_age_groups`) | Added children 10-18 years | NIO's groups left 10-18 out. |
| Working days lost (`days_lost`) | Guessed ">30 days"; added "No days lost". Shown as 1-4, 5-9, 10-30, more than 30 days (NIO's "<5", "5-10", "10-30" overlap at the edges; export keeps NIO's labels) | Mutually exclusive and exhaustive. |
| Adults / children (`adults_home`, `children_home`) | Hints: adults 18+, usual residents who eat here; children under 18 | NFHS usual-resident definition. |
| Yes/No questions (`has_toilet`, `toilet_disinfectant`, `handwash_soap`) | "No" guessed (NIO's export only ever showed Yes) | Obvious. |
| Earlier guesses kept | `water_sufficient` (only some days, no), `supply_hours` 18-24, `tank_cleaning` quarterly/never, `test_frequency` half-yearly, `water_acceptable` other, `od_distance` far, `toilet_cleaning` monthly/rarely, `disease_incidence` never | Reconstructed from NIO's Malayalam question sheet. |

Single or multiple choice is a judgement for `other_water_source`, `test_type`, `drinking_treatment`,
`mosquito_control` (`TYPE_GUESSED`).

## JMP ladder from the answers

`nio_schema.jmp_ladder(answers, main_source_kind)` places a full survey on the ladders as far as a household survey
can (the web registration stores it with each visit):
- **Drinking-water source**: improved (piped, borewell, protected well, rainwater, tanker, packaged, public tap,
  community RO) / unimproved (unprotected well) / surface (river, pond, canal, backwater). The add-on's "main source"
  is used when given. *Basic* and *safely managed* also need collection time, availability and the lab result.
- **Sanitation**: basic (improved, not shared) / limited (improved, shared) / unimproved (no tank or pit) / open
  defecation (no toilet).
- **Hygiene**: basic (water and soap seen) / limited (one missing) / no facility.

## Decisions for the owner (to confirm with Dr. Anas, NIO)

1. Are the added options acceptable in NIO's own form, so both datasets use the same lists?
2. Should "Is the water acceptable" and "Do you practise open defecation" become multiple choice (they are not
   mutually exclusive in reality)? Kept single choice for export compatibility.
3. Adopt the three extras (`well_protected`, `toilet_shared`, `handwash_obs`) in NIO's form too?
4. Confirm the Kerala building-rule distance (7.5 m) quoted in the septic-distance hint.
