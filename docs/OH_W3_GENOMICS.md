# Lab and genomics link

Page `/oh/genomics` (no catalogue code; linked from the federation page). Files: `app/ext_oh_w3_genomics.py`,
`app/onehealth/w3_genomics.py`, `w3_genomics_tables.py`, `w3_genomics_partners.json`, `web/oh_w3_genomics.html/.js`.
Tables: `oh_w3_gen_referral`, `oh_w3_gen_result`.

## Referrals and chain of custody
A sample or isolate from any module is referred to a partner lab. The source is a string `module:sample-id` (for example
`E1:W260000109`; no spaces or names). Status moves forward one step at a time: **referred, received, sequenced, result**, each step logged
with date and user in `history`. Recording a result against a referral completes the chain.

## Partners (placeholders, `w3_genomics_partners.json`)
ICMR-NIV Kerala unit Alappuzha, state public health laboratory, CSIR-NIO molecular laboratory, INSACOG / IBSC-style genomic
network. All `"placeholder": true` (shown with a "To be confirmed" badge); connectors are disabled stubs (`enabled` false,
blank URL, token only by environment variable name). Nothing is sent to any lab by this module.

## Results
Pathogen, lineage / clade / ST (at least one), AMR gene list, accession (ENA or NCBI, or `pending`), pillar, collection date and the
source sample. No sequence data is stored.

## Clusters and signal
Samples with the same pathogen and ST (else lineage, else clade) collected within **30 days** of each other form a cluster. A
cluster with two or more pillars among human, animal, environment is **cross-pillar** and raises one deduplicated Event Desk
signal (source `genomics`, kind `genomic_cluster`, dedup key = pathogen + type; watch for 2 isolates, warning for 3 or more;
pillar human if a human isolate is included).

## Roles and endpoints
Record: lab, scientist, admin. View: One Health view roles plus lab. GET endpoints accept `demo=1` (invented data, no DB writes);
the page has a "Show sample data" toggle and an empty state on every tab.
`GET /oh/genomics`, `GET /api/oh/genomics/partners`, `POST|GET /api/oh/genomics/referrals`,
`POST /api/oh/genomics/referrals/{id}/status`, `POST|GET /api/oh/genomics/results`, `GET /api/oh/genomics/clusters`,
`GET /api/oh/genomics/summary`, `POST /api/oh/genomics/rules/run`.
