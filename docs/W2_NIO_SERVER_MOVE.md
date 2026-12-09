# Runbook: moving the Observatory to the NIO server (Wave 2)

Status: steps only. Nothing here is executed by the app, and this document makes no change to the current VPS (kcoh.in).
Progress is tracked in the register on `/oh/scale` (table `w2_nio_step`, seeded from `app/wave2/placeholders/scale.json`
section `nio_server_move`). The target host, owner and access are placeholders until CSIR-NIO and Dr Pai confirm.

## Prepare
1. **approval** Written approval from CSIR-NIO and Dr Pai to host the Observatory.
2. **sizing** Agree server spec: CPU, RAM, disk, backup target, OS, public IP, port 443 open.
3. **access** NIO IT creates named admin accounts and SSH keys (no shared logins).
4. **dpa** Data processing terms and a data residency note signed (household data, PII tables, consent).

## Build (on staging, on the NIO server)
5. **staging** Install the tagged release on the NIO server (same Python version, `requirements.txt`, reverse proxy).
6. **secrets** Generate new secrets on the new host (SECRET_KEY, API keys, webhook secrets). Do not copy them from the VPS.
7. **backup_restore** Take a database backup, restore a copy on staging, run the test suite and a login check.
8. **tls_dns** Agree the TLS certificate route and the DNS plan (lower the TTL a few days before cutover).
9. **connectors** Re-point partner connectors in staging only: NIO results push or poll, ODK/Kobo, IMD, SMS/WhatsApp
   gateways, Project Hub link (token env var `OBS_PROJECT_HUB_TOKEN`). Re-issue Brain ingest keys on the new host.

## Verify
10. **uat** Coordinator and one ASHA test on staging: login, QR scan, sample entry, report download, `/oh/scale`.

## Cutover
11. **cutover_window** Announce the window to field teams; set the freeze date (no field entry during the copy).
12. **final_copy** Final database and file copy; integrity check (row counts per table, file checksums).
13. **switch** Switch DNS; confirm phones, scanners and partner pushes work on the new host.

## After
14. **monitor** Two weeks of monitoring; keep the old host read-only as the fallback.
15. **decommission** Retire the old host only after written sign-off and a final verified backup.

## Rollback
Until step 15, rollback is: point DNS back to the old host, re-enable writes there, and replay any rows entered on the
new host (export from the new database by timestamp). Decide the rollback owner before step 11.

## Notes
- Only people with access to both hosts run these steps. The app never connects to either host for this.
- Update each step's status on `/oh/scale` (admin or coordinator); a blocked step raises a `watch` signal (X12).
