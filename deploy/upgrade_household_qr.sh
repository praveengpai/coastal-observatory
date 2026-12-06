#!/usr/bin/env bash
# Upgrade a running Observatory (installed with deploy/install_vps.sh) to the household-qr branch.
# Safe to re-run. Backs up the database first; rolls back the code if the new version does not start.
#   curl -fsSL https://raw.githubusercontent.com/praveengpai/coastal-observatory/household-qr/deploy/upgrade_household_qr.sh -o /root/upgrade.sh && bash /root/upgrade.sh
set -uo pipefail
BRANCH=${BRANCH:-household-qr}
PUBLIC_URL=${PUBLIC_URL:-https://kcoh.in}
DOMAINS=${DOMAINS:-"kcoh.in, www.kcoh.in"}
say() { printf '\n== %s\n' "$*"; }
die() { printf '\n!! %s\n' "$*"; exit 1; }

say "1. Find the Observatory folder"
D=""
for f in /opt/*/docker-compose.yml /root/*/docker-compose.yml /srv/*/docker-compose.yml /home/*/*/docker-compose.yml; do
  [ -f "$f" ] && grep -q "One Health Observatory" "$f" && { D=$(dirname "$f"); break; }
done
[ -n "$D" ] || die "Observatory folder not found (looked in /opt, /root, /srv, /home). Run: BRANCH=$BRANCH bash this-script from inside it."
cd "$D" || die "cannot enter $D"
echo "folder: $D"
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "$D is not a git checkout; cannot pull the new branch."
OLD_REF=$(git rev-parse HEAD); echo "current version: $OLD_REF ($(git rev-parse --abbrev-ref HEAD))"
DC="docker compose"; $DC version >/dev/null 2>&1 || DC="docker-compose"

say "2. Back up the database"
mkdir -p /root/obs-backups
B=/root/obs-backups/observatory-$(date +%Y%m%d-%H%M%S).sql.gz
if $DC exec -T db pg_dump -U observatory observatory </dev/null | gzip > "$B" && [ "$(stat -c%s "$B")" -gt 1000 ]; then
  echo "backup: $B ($(du -h "$B" | cut -f1))"
else
  die "database backup failed or is empty; nothing was changed."
fi

say "3. Get the new code ($BRANCH)"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git stash push -m "local changes before $BRANCH upgrade $(date +%F)" && echo "local edits stashed (git stash list)"
fi
git fetch --depth=50 origin "$BRANCH" || die "could not fetch $BRANCH from GitHub; nothing was changed."
git checkout -B "$BRANCH" "origin/$BRANCH" || die "checkout failed; nothing was changed."
echo "new version: $(git rev-parse HEAD)"

say "4. Settings (.env)"
setenv() { if grep -q "^$1=" .env; then sed -i "s#^$1=.*#$1=$2#" .env; else echo "$1=$2" >> .env; fi; echo "$1=$2"; }
setenv OBS_PUBLIC_BASE_URL "$PUBLIC_URL"
setenv OBS_TRUST_PROXY 1
grep -q '^OBS_OTP_PROVIDER=' .env || echo "OBS_OTP_PROVIDER=console   # set to whatsapp once Meta is ready (docs/OTP_SETUP.md)" >> .env

rollback() {
  printf '\n!! %s -- rolling back to %s\n' "$1" "$OLD_REF"
  git checkout -q "$OLD_REF" && $DC up -d --build app jobs
  echo "Rolled back. The database backup is $B (not restored automatically: the old version ignores the new tables)."
  exit 1
}

say "5. Rebuild and restart (the database stays; new tables and columns are added at start-up)"
$DC up -d --build app jobs || rollback "build or start failed"
ok=""
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then ok=1; break; fi; sleep 3
done
[ -n "$ok" ] || { $DC logs --tail=60 app; rollback "the new version did not answer its health check"; }
curl -fsS http://127.0.0.1:8000/api/health; echo
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/public/otp/channels)
[ "$code" = 200 ] || rollback "household QR module not answering (HTTP $code)"

say "6. Load Edavanakkad (16 wards), the 13 Dec Vypin camp and the public health tips (safe to repeat)"
$DC exec -T app python -m tools.seed_edavanakkad </dev/null || echo "(seed_edavanakkad reported a problem; the app is running)"
$DC exec -T app python -m tools.seed_public_content </dev/null || echo "(seed_public_content reported a problem; the app is running)"

say "6b. Build the Observatory brain (one observation store across all modules) and run the baseline models"
$DC exec -T app python -m tools.jobs brain --full </dev/null || echo "(brain refresh reported a problem; the app is running)"

say "7. Web address kcoh.in in Caddy (automatic HTTPS)"
if [ -f /etc/caddy/Caddyfile ]; then
  if grep -q "kcoh.in" /etc/caddy/Caddyfile; then
    echo "kcoh.in already in Caddy"
  else
    cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$(date +%Y%m%d%H%M)
    printf '\n%s {\n    reverse_proxy 127.0.0.1:8000\n}\n' "$DOMAINS" >> /etc/caddy/Caddyfile
    if caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 && systemctl reload caddy; then
      echo "kcoh.in added; the certificate is issued within a minute"
    else
      cp /etc/caddy/Caddyfile.bak-* /etc/caddy/Caddyfile 2>/dev/null; systemctl reload caddy
      echo "!! Caddy rejected the change; restored the previous Caddyfile (the app itself is upgraded)"
    fi
  fi
else
  echo "(no /etc/caddy/Caddyfile: add $DOMAINS to your web server by hand)"
fi

say "DONE"
echo "Version $(git rev-parse --short HEAD) on branch $BRANCH is running. Backup: $B"
echo "Open https://kcoh.in  (and the old address keeps working)."
echo "To go back:  cd $D && git checkout $OLD_REF && $DC up -d --build app jobs"
