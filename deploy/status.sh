#!/bin/bash
# Check that Fortress works: service, local ports, tunnel and public names. Exits 1 on any failure.
set -uo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_linux

FAILED=0
ok() { echo "  ok    $*"; }
warn() { echo "  warn  $*"; }
bad() { echo "  FAIL  $*"; FAILED=1; }

echo "service"
if systemctl is-active --quiet "$SERVICE"; then ok "$SERVICE is running"; else bad "$SERVICE is not running"; fi

echo "tunnel"
if systemctl cat cloudflared >/dev/null 2>&1; then
  if systemctl is-active --quiet cloudflared; then ok "cloudflared is running"; else bad "cloudflared is not running"; fi
else
  warn "cloudflared is not installed"
fi

# `<name> <host> <port>` for node, web and mcp and `public <name>` for each public host name
ENDPOINTS=""
if has_settings && [ -x "$HOME_DIR/.venv/bin/python" ]; then
  ENDPOINTS="$(cd "$HOME_DIR" && .venv/bin/python - "$HOME_DIR/settings/node.yaml" <<'PY'
import sys

from fortress_app.setting import NodeSetting

_setting = NodeSetting.load(sys.argv[1])
print("node", "127.0.0.1" if _setting.host == "0.0.0.0" else _setting.host, _setting.port)
if _setting.hub:
    for _name, _face in (("web", _setting.hub.web), ("mcp", _setting.hub.mcp)):
        if _face:
            print(_name, _face.host, _face.port)
            for _h in _face.public_hosts:
                print("public", _h)
PY
  )" || { bad "cannot read $HOME_DIR/settings/node.yaml"; ENDPOINTS=""; }
else
  bad "settings or .venv is missing, run make setup"
fi

echo "local ports"
while read -r _kind _a _b; do
  [ "$_kind" != "public" ] && [ -n "$_kind" ] || continue
  if (exec 3<>"/dev/tcp/$_a/$_b") 2>/dev/null; then ok "$_kind listens on $_a:$_b"; else bad "$_kind does not listen on $_a:$_b"; fi
done <<<"$ENDPOINTS"

echo "public names"
while read -r _kind _a _b; do
  [ "$_kind" = "public" ] || continue
  _code="$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$_a/" || true)"
  # A name behind Access answers with a login redirect or 401/403; 5xx or no answer means the tunnel is down
  case "$_code" in
    2??|3??|401|403) ok "$_a answers $_code" ;;
    *) bad "$_a answers ${_code:-nothing}" ;;
  esac
done <<<"$ENDPOINTS"

exit "$FAILED"
