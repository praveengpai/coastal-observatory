#!/usr/bin/env bash
# Turn off the partner DEMO / TRAINING site: stop and remove the demo container and take its block out of Caddy.
# Production (app, jobs, db) is not touched. The demo volume (credentials file) is kept; add --purge to delete it.
#   cd /opt/observatory && bash deploy/demo_off.sh [--purge]
set -uo pipefail
CADDY=/etc/caddy/Caddyfile
BEGIN="# BEGIN observatory-demo (deploy/demo_on.sh)"
END="# END observatory-demo"
D=${OBS_DIR:-$(cd "$(dirname "$0")/.." && pwd)}
[ -f "$D/docker-compose.yml" ] || D=/opt/observatory
cd "$D" || { echo "cannot enter $D"; exit 1; }
DC="docker compose"; $DC version >/dev/null 2>&1 || DC="docker-compose"

echo "== Stop the demo container"
$DC --profile demo stop demo </dev/null || true
$DC --profile demo rm -f demo </dev/null || true
if [ "${1:-}" = "--purge" ]; then
  vol=$(docker volume ls -q | grep -E '(^|_)demodata$' | head -1)
  [ -n "$vol" ] && docker volume rm "$vol" && echo "removed volume $vol"
fi

echo "== Remove the demo block from Caddy"
if [ -f "$CADDY" ] && grep -qF "$BEGIN" "$CADDY"; then
  BAK="$CADDY.bak-demo-off-$(date +%Y%m%d%H%M%S)"
  cp "$CADDY" "$BAK"
  awk -v b="$BEGIN" -v e="$END" '$0==b{skip=1} !skip{print} $0==e{skip=0}' "$BAK" > "$CADDY.tmp-demo"
  cp "$CADDY.tmp-demo" "$CADDY" && rm -f "$CADDY.tmp-demo"
  if caddy validate --config "$CADDY" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy; then
    echo "demo block removed from Caddy"
  else
    cp "$BAK" "$CADDY"; systemctl reload caddy || true
    echo "!! Caddy rejected the change; restored $BAK"
  fi
else
  echo "(no demo block in Caddy)"
fi
echo "Demo is off. Production is unchanged."
