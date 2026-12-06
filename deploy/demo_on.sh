#!/usr/bin/env bash
# Turn on (or refresh) the partner DEMO / TRAINING site: invented Edavanakkad data, its own SQLite database and
# docker network, re-seeded every night. Production (app, jobs, db) is not touched. Safe to re-run.
#   cd /opt/observatory && bash deploy/demo_on.sh
# Settings (environment): DEMO_DOMAINS (default "demo.201-18-199-220.sslip.io, demo.kcoh.in"),
#   OBS_DEMO_PUBLIC_URL (default https://demo.201-18-199-220.sslip.io), OBS_DIR (default: this checkout).
set -uo pipefail
DEMO_DOMAINS=${DEMO_DOMAINS:-"demo.201-18-199-220.sslip.io, demo.kcoh.in"}
DEMO_URL=${OBS_DEMO_PUBLIC_URL:-https://demo.201-18-199-220.sslip.io}
CADDY=/etc/caddy/Caddyfile
BEGIN="# BEGIN observatory-demo (deploy/demo_on.sh)"
END="# END observatory-demo"
say() { printf '\n== %s\n' "$*"; }
die() { printf '\n!! %s\n' "$*"; exit 1; }

D=${OBS_DIR:-$(cd "$(dirname "$0")/.." && pwd)}
[ -f "$D/docker-compose.yml" ] || D=/opt/observatory
cd "$D" || die "cannot enter $D"
grep -q "profiles: \[\"demo\"\]" docker-compose.yml || die "$D/docker-compose.yml has no demo profile: update the code first."
DC="docker compose"; $DC version >/dev/null 2>&1 || DC="docker-compose"
echo "folder: $D"

say "1. Demo settings in .env (production settings are left as they are)"
touch .env
setenv() { if grep -q "^$1=" .env; then sed -i "s#^$1=.*#$1=$2#" .env; else echo "$1=$2" >> .env; fi; }
if ! grep -q '^OBS_DEMO_PASSWORD_SEED=..*' .env; then
  setenv OBS_DEMO_PASSWORD_SEED "$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  echo "OBS_DEMO_PASSWORD_SEED created (keeps the demo passwords the same every night; do not share it)"
else
  echo "OBS_DEMO_PASSWORD_SEED kept (demo passwords unchanged)"
fi
setenv OBS_DEMO_PUBLIC_URL "$DEMO_URL"
echo "OBS_DEMO_PUBLIC_URL=$DEMO_URL"

say "2. Build and start the demo container (only the demo service)"
$DC --profile demo up -d --build demo </dev/null || die "the demo container did not build or start"

say "3. Wait for the demo to seed and answer on 127.0.0.1:8001 (about 1-3 minutes)"
ok=""
for i in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:8001/api/health 2>/dev/null | grep -q '"demo":true'; then ok=1; break; fi
  sleep 4
done
[ -n "$ok" ] || { $DC --profile demo logs --tail=80 demo </dev/null; die "the demo did not answer its health check"; }
curl -fsS http://127.0.0.1:8001/api/health; echo

say "4. Web address in Caddy: $DEMO_DOMAINS -> 127.0.0.1:8001"
if [ -f "$CADDY" ]; then
  BAK="$CADDY.bak-demo-$(date +%Y%m%d%H%M%S)"
  cp "$CADDY" "$BAK"
  # drop any earlier demo block, then add the current one
  awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$BAK" > "$CADDY.tmp-demo"
  printf '\n%s\n%s {\n    reverse_proxy 127.0.0.1:8001\n}\n%s\n' "$BEGIN" "$DEMO_DOMAINS" "$END" >> "$CADDY.tmp-demo"
  cp "$CADDY.tmp-demo" "$CADDY" && rm -f "$CADDY.tmp-demo"
  if caddy validate --config "$CADDY" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy; then
    echo "Caddy updated; certificates are issued within a minute (demo.kcoh.in only once its DNS points here)"
  else
    cp "$BAK" "$CADDY"; systemctl reload caddy || true
    echo "!! Caddy rejected the change; restored $BAK (the demo still answers on 127.0.0.1:8001)"
  fi
else
  echo "(no $CADDY: point $DEMO_DOMAINS at 127.0.0.1:8001 in your web server by hand)"
fi

say "5. Demo logins (also in the demo volume: /srv/observatory/uploads/demo-logins.txt)"
$DC --profile demo exec -T demo cat /srv/observatory/uploads/demo-logins.txt </dev/null \
  || echo "(credentials file not readable yet; run: $DC --profile demo exec -T demo cat /srv/observatory/uploads/demo-logins.txt </dev/null)"

say "DONE"
echo "Demo: $DEMO_URL   (re-seeds every 24 h; turn off with: bash deploy/demo_off.sh)"
