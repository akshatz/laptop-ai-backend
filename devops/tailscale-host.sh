#!/usr/bin/env bash
# Sets OPEN_WEBUI_HOST in .env from TAILSCALE in .env:
#   TAILSCALE=true  -> the Tailscale address (`tailscale ip -4`, host install or the tailscale container)
#   otherwise       -> TAILSCALE_LAN_HOST (the LAN address)
# Then prints what to recreate. It changes nothing but that one line of .env.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE=.env
[ -f "$ENV_FILE" ] || { echo "no $ENV_FILE" >&2; exit 1; }
get() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }

if [ "$(get TAILSCALE)" = "true" ]; then
  if command -v tailscale >/dev/null 2>&1; then
    host=$(tailscale ip -4 2>/dev/null | head -1 || true)
  else
    host=$(docker exec laptop-tailscale tailscale ip -4 2>/dev/null | head -1 || true)
  fi
  [ -n "$host" ] || { echo "Tailscale has no address yet (is it signed in / is the container up?)" >&2; exit 1; }
else
  host=$(get TAILSCALE_LAN_HOST)
  [ -n "$host" ] || { echo "TAILSCALE is not true and TAILSCALE_LAN_HOST is not set in $ENV_FILE" >&2; exit 1; }
fi

if grep -qE '^OPEN_WEBUI_HOST=' "$ENV_FILE"; then
  sed -i "s|^OPEN_WEBUI_HOST=.*|OPEN_WEBUI_HOST=$host|" "$ENV_FILE"
else
  echo "OPEN_WEBUI_HOST=$host" >> "$ENV_FILE"
fi
echo "OPEN_WEBUI_HOST is now set (TAILSCALE=$(get TAILSCALE))."
cat <<MSG
Next, one step at a time:
  docker compose -f devops/docker-compose.yml up -d --no-deps authentik-server authentik-worker open-webui-proxy laptop-backend
  for f in custom-frontend-sso attu-sso opencode-sso; do docker exec laptop-authentik-worker ak apply_blueprint /blueprints/custom/\$f.yaml; done
If OpenBao restarts, run openbao/auto-unseal.sh.
MSG
