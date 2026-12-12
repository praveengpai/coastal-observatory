# Digital Biodiversity Register

A living register of the plants, animals and fungi of each observatory area (a panchayat, a ward, a school campus, a
wetland). It is also a **library and herbarium** that anyone can browse, a **"Is this in my area?"** check for curious
people and school students, and a **contribution channel**. Contributions stay contributions until an assigned
expert validates them. Every change is recorded with its source, and every contributor is acknowledged.

Module key: `biodiversity` (profile `modules.biodiversity`). Files: `app/ext_biodiversity.py`,
`app/biodiversity/{core,tables}.py`, `web/bdr*.{html,js,css}`, `tests/test_biodiversity.py`.

## Pages

| Page | Who | What |
| --- | --- | --- |
| `/biodiversity` | everyone (no sign-in when `public_library` is on) | Library (search by common, local or scientific name; filter by group and area), entry pages with pictures, scanned sheets, records, contributors and history; **Is this in my area?**; **Contribute**; **Acknowledgements**; **Track my contribution** (with a printable certificate once accepted) |
| `/biodiversity/review` | assigned experts; admin and coordinator | Expert desk: contributions to review, the main register (edit, add records, upload herbarium sheets and scans, retire or merge synonyms), add entries directly, areas and experts, full change history, Darwin Core export |

The dashboard has a "Biodiversity register" link for staff roles, and the One Health home (`/oh`) lists it as module
**E11, Digital biodiversity register** in the Environmental health pillar.

## Demo register (`/biodiversity/demo`)

A separate register filled with realistic sample data, for panchayats (LSGIs), Biodiversity Management Committees,
schools and funders to see how it works before starting their own. Anyone can open it; nothing can be saved.

- 44 species of coastal Edavanakkad (mangroves, dune plants, mosquitoes, dragonflies, butterflies, crabs, clams,
  fish, frogs, snakes, birds, bats, rats, otters), in 7 demo areas: the panchayat, two wards, two schools, a
  mangrove patch and the beach.
- The panchayat's earlier paper register digitised as literature records, herbarium sheets with accession numbers,
  31 accepted contributions from students, a teacher, a birdwatcher, a fisher, the ward ASHA and a field team, one
  question to a student, one blurred photo not accepted, one duplicate, one synonym merged, and 3 contributions
  still waiting, so the expert desk (`/biodiversity/review?demo=1`, no account needed) has a real queue.
- Tracking codes to try: `DEMOANU2026` (accepted, with certificate), `DEMOASK2026` (expert asked a question),
  `DEMOWAIT2026` (waiting).
- It is built by the same code as the real register (contributions, expert decisions, merges), so its change
  history is genuine. It lives in a temporary SQLite file and picture folder per app process and is rebuilt on
  restart; the real database and uploads are never touched. All people, schools and experts are invented, and the
  pictures are drawn illustrations, not photographs.

## One Health

The register is part of the One Health picture: the same mosquitoes, rats, bats, snails and algae that schools
record are the ones the health modules watch. `app/biodiversity/onehealth.py` lists species of health relevance by
scientific name (vectors, mosquito breeding plants, larvivorous fish, Nipah and leptospirosis reservoirs, harmful
blooms, invasive snails, venomous snakes, shellfish and prawns checked for Vibrio, sentinel birds, medicinal plants,
mangroves). Each such entry shows a "One Health relevance" panel and links to the module that follows it up
(`/oh/vector`, `/oh/zoo`, `/oh/wildlife`, `/oh/env`, `/oh/pilots`, `/oh/pollution`) when that module is switched on
in the profile. The library has a "One Health relevant only" filter. Experts can propose additions to the list.

## How a contribution flows

1. Someone sends a contribution: a new species or sighting, a sighting of an existing entry in their area, a
   correction, extra pictures or scanned pages, or a photo to identify ("Ask an expert"). They can attach up to three
   pictures or PDFs, choose a licence (CC BY 4.0 by default), and say whether their name may be shown.
2. They get a **code** (for example `K7M2Q9XTRB`) and a link to follow it. Nothing in the register changes.
3. The contribution goes to the queue of every expert assigned to its **taxon group and area**. An expert takes it,
   then:
   - **Approves**, after editing anything needed: create a new entry or link to an existing one, add the record in the
     area, accept or refuse each picture and say whether it belongs to the record or to the entry;
   - **Asks the contributor** a question (they see it on the tracking page and can answer with text and a photo);
   - marks it **not accepted** or a **duplicate** of an existing entry (refused pictures are deleted).
4. The contributor sees the expert's answer. When accepted, the register shows their name (if they agreed) on the
   entry, on the record ("Observer or collector") and on the Acknowledgements page, and they can print a certificate
   that names the expert who verified it.

Experts can also edit the register directly (a reason is required, and a version number stops two experts
overwriting each other), add entries from surveys, herbaria or literature, upload scanned herbarium sheets, and
retire or merge entries. Nothing is ever deleted from the register: entries and records are retired.

## Change history (audit trail)

`bdr_audit` is append-only. Each row has the entity, action, the changed fields with old and new values, the user
and role, the **source** (`contribution`, `expert_edit`, `admin`, `system`), the contribution number and the
contributor's credit, and the reason. The public entry page shows a short history (when, what, from which
contributor); experts see the full table and can download it.

## "Is this in my area?" (manual matching, no paid service)

The person chooses their area, takes or chooses a photo, picks a group (for example "Insects") and types a name if
they know one. The page shows entries recorded in their area that match, entries in the register that are not yet
recorded in their area, and a gallery of everything of that group recorded in the area to compare by eye. If they
cannot find it, "Ask an expert" sends the photo as an identification request. The photo is not stored unless they
send it.

**Later step (not built, no dependency added):** automatic suggestions from a picture. Options to evaluate with the
experts: Pl@ntNet's identification API for plants (free quota with a key), the GBIF species name-matching API to
check scientific names against the GBIF backbone (free, no key), and sharing accepted records with iNaturalist or
GBIF. Any suggestion would only pre-fill the expert's form; the expert still decides.

## Areas and experts

- Areas listed in the profile (`modules.biodiversity.settings.areas`) are created once. Kerala: Edavanakkad Grama
  Panchayat. An admin or coordinator adds more on the expert desk (schools with "Inside: Edavanakkad", wards,
  wetlands).
- Experts need an account (role **scientist** suits most). An admin or coordinator assigns them with their groups
  (space-separated keys or `*`) and areas, and the title shown publicly ("Verified by ..."). An admin can review
  anything. Surveyor, citizen and ASHA accounts cannot be experts.

## Privacy, safety and rights

- Pictures are re-saved on the server (upright, at most 2400 px, JPEG): camera, phone and GPS details are removed.
  A small copy is made for the library. Only JPEG, PNG, WebP and PDF are accepted.
- Pending pictures are shown only to experts. Refused pictures are deleted from disk; the history keeps the record
  that they were refused.
- Students are asked for a first name only and cannot leave an email. Email is optional for others, is shown only to
  experts, and is never public. Text with phone numbers or email addresses is refused.
- **Sensitive species**: experts can mark an entry sensitive; the public then sees the area but no coordinates (also
  in the Darwin Core file). Other public coordinates are rounded to about 100 m.
- **Traditional knowledge** (uses) is shown to experts only by default, until the expert records that the knowledge
  holder agreed to publish it. This follows the spirit of People's Biodiversity Registers kept by Biodiversity
  Management Committees.
- Public reading and writing are rate-limited per visitor. Either can be switched off in the profile
  (`public_library: false`, `public_contributions: false`), and then a sign-in is needed.

## Data model (new tables only)

`bdr_area`, `bdr_species` (the entry), `bdr_record` (occurrence, photo record, specimen or voucher with accession
number and herbarium, or literature record), `bdr_media`, `bdr_contribution`, `bdr_expert`, `bdr_audit`. No
existing table is changed. Files are stored under `OBS_UPLOAD_DIR/biodiversity/` (the `uploads` Docker volume), so
back that volume up as well as the database.

## Open data

`GET /api/bdr/darwincore.csv` (staff and experts) exports active records as Darwin Core occurrences, ready for GBIF
or the India Biodiversity Portal, with the data licence from `settings.data_licence`.

## Profile settings

```yaml
modules:
  biodiversity:
    enabled: true
    pillar: environment
    title: Digital Biodiversity Register
    settings:
      public_library: true          # browse without sign-in
      public_contributions: true    # contribute without sign-in (still reviewed by an expert)
      data_licence: CC-BY-4.0       # licence written into the Darwin Core export
      areas:
        - {code: EDAVANAKKAD, name_en: Edavanakkad Grama Panchayat, name_ml: എടവനക്കാട് ഗ്രാമപഞ്ചായത്ത്, kind: panchayat}
```

Group names in the local language are machine-assisted drafts, to be corrected as they are used. Uploads of
large PDFs need the web server to accept bodies up to about 20 MB (Caddy does by default; `deploy/nginx.conf`
allows 10 MB).
