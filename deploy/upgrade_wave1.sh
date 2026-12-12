#!/usr/bin/env bash
# Upgrade a running Observatory (kcoh.in) to the One Health modules: Wave 1 (docs/WAVE1_ONE_HEALTH.md), Wave 2, Wave 3,
# the survey and water analysis engine (/analysis) and deployment profiles (default profile kerala-coastal; no .env change).
# Safe to re-run. Backs up the database first; rolls the code back if the new version does not start.
# Only NEW tables are added; no existing table or row is changed. Downtime is the app restart (about a minute);
# phones keep unsent forms and send them later.
#   curl -fsSL https://raw.githubusercontent.com/praveengpai/coastal-observatory/household-qr/deploy/upgrade_wave1.sh -o /root/upgrade_wave1.sh && bash /root/upgrade_wave1.sh
set -uo pipefail
BRANCH=${BRANCH:-household-qr}
say() { printf '\n== %s\n' "$*"; }
die() { printf '\n!! %s\n' "$*"; exit 1; }

say "1. Find the Observatory folder"
D=""
for f in /opt/*/docker-compose.yml /root/*/docker-compose.yml /srv/*/docker-compose.yml /home/*/*/docker-compose.yml; do
  [ -f "$f" ] && grep -q "One Health Observatory" "$f" && { D=$(dirname "$f"); break; }
done
[ -n "$D" ] || die "Observatory folder not found. Run this script from inside it."
cd "$D" || die "cannot enter $D"
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "$D is not a git checkout."
OLD_REF=$(git rev-parse HEAD); echo "folder: $D  current version: $OLD_REF"
DC="docker compose"; $DC version >/dev/null 2>&1 || DC="docker-compose"

say "2. Back up the database"
mkdir -p /root/obs-backups
B=/root/obs-backups/observatory-$(date +%Y%m%d-%H%M%S)-before-wave1.sql.gz
if $DC exec -T db pg_dump -U observatory observatory </dev/null | gzip > "$B" && [ "$(stat -c%s "$B")" -gt 1000 ]; then
  echo "backup: $B ($(du -h "$B" | cut -f1))"
else
  die "database backup failed or is empty; nothing was changed."
fi

say "3. Get the new code ($BRANCH)"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git stash push -m "local changes before wave1 upgrade $(date +%F)" && echo "local edits stashed (git stash list)"
fi
git fetch --depth=50 origin "$BRANCH" || die "could not fetch $BRANCH; nothing was changed."
git checkout -B "$BRANCH" "origin/$BRANCH" || die "checkout failed; nothing was changed."
echo "new version: $(git rev-parse HEAD)"

rollback() {
  printf '\n!! %s\n-- last app log lines (the reason is usually here):\n' "$1"
  $DC logs --tail=50 app 2>&1 | tail -50
  printf '\n!! rolling back to %s\n' "$OLD_REF"
  git checkout -q "$OLD_REF" && $DC up -d --build app jobs
  echo "Rolled back. Backup: $B (not restored: the old version simply ignores the new oh_* tables)."
  exit 1
}

say "4. Rebuild and restart (new oh_* tables are created at start-up)"
$DC up -d --build app jobs || rollback "build or start failed"
ok=""
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then ok=1; break; fi; sleep 3
done
[ -n "$ok" ] || { $DC logs --tail=60 app; rollback "the new version did not answer its health check"; }
# Each page gets up to 60 s (both app workers must have finished start-up), then the result must be what we expect.
check() {   # check <path> <expected HTTP code> <what>
  local code=000
  for i in $(seq 1 20); do
    code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000$1")
    [ "$code" = "$2" ] && { echo "ok  $1 ($code)"; return 0; }
    sleep 3
  done
  rollback "$3: $1 answered HTTP $code, expected $2"
}
sleep 10
check /api/health 200 "health check"
check /oh 200 "One Health home"
check /api/oh/catalogue 401 "One Health API (401 = registered, needs sign-in)"
check /oh/vector 200 "Wave 2 page"
check /oh/wildlife 200 "Wave 3 page"
check /analysis 200 "analysis engine page"
check /biodiversity 200 "biodiversity register page"
check /api/bdr/meta 200 "biodiversity register API"
check /api/public/otp/channels 200 "household QR module"
check /api/health 200 "health check after all pages (app still up)"

say "5. First One Health run (places from partners.json, governance register drafts, signals) and Brain refresh"
$DC exec -T app python -m tools.jobs onehealth </dev/null || echo "(One Health job reported a problem; the app is running)"
$DC exec -T app python -m tools.jobs wave2 </dev/null || echo "(Wave 2 job reported a problem; the app is running)"
$DC exec -T app python -m tools.jobs brain </dev/null || echo "(brain refresh reported a problem; the app is running)"

say "DONE"
echo "Version $(git rev-parse --short HEAD) is running. Backup: $B"
echo "Open https://kcoh.in/oh  (vet and citizen accounts: create them on the Admin tab with roles vet / citizen)."
echo "To go back:  cd $D && git checkout $OLD_REF && $DC up -d --build app jobs"
