#!/bin/bash
# Install Fortress on this machine so it runs as a service; safe to run again. Needs root.
# Usage: [EXTRAS="uv extras, all but dev when unset"] [CLOUDFLARED_TOKEN=<tunnel token>] deploy/setup.sh
#
# The code (and settings/) must already be in place. This makes the dependencies, the systemd
# unit and, when a token is given, the cloudflared tunnel connector right; it does not
# restart anything, `make restart` does.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_linux
require_root setup

EXTRA_FLAGS=()
if [ -n "${EXTRAS:-}" ]; then
  for _extra in $EXTRAS; do
    EXTRA_FLAGS+=(--extra "$_extra")
  done
else
  # Everything the app can run with; dev (tests, mocks) never belongs on a node
  EXTRA_FLAGS=(--all-extras --no-extra dev)
fi

id "$RUN_AS" &>/dev/null || useradd --system --create-home --home-dir "$HOME_DIR" --shell /bin/bash "$RUN_AS"
install -d -o "$RUN_AS" -g "$RUN_AS" -m 755 "$HOME_DIR"

[ -x "$HOME_DIR/.local/bin/uv" ] || as_fortress bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'

cd "$HOME_DIR"
as_fortress uv sync --frozen --python "$PYTHON" "${EXTRA_FLAGS[@]}"

cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Fortress
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_AS
WorkingDirectory=$HOME_DIR
ExecStart=$HOME_DIR/.venv/bin/fortress start --setting-path $HOME_DIR/settings
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null 2>&1

# ---- cloudflared: the outbound tunnel connector, only with a token ----
if [ -z "${CLOUDFLARED_TOKEN:-}" ]; then
  echo "CLOUDFLARED_TOKEN is not set: cloudflared is left as it is"
else
  if ! command -v cloudflared >/dev/null 2>&1; then
    case "$(uname -m)" in
      x86_64) _arch=amd64; _rpm_arch=x86_64 ;;
      aarch64) _arch=arm64; _rpm_arch=aarch64 ;;
      *) die "no cloudflared build for $(uname -m)" ;;
    esac
    _tmp="$(mktemp -d)"
    trap 'rm -rf "$_tmp"' EXIT
    _base=https://github.com/cloudflare/cloudflared/releases/latest/download
    if command -v dnf >/dev/null 2>&1; then
      curl -fsSL -o "$_tmp/cloudflared.rpm" "$_base/cloudflared-linux-$_rpm_arch.rpm"
      dnf install -y "$_tmp/cloudflared.rpm"
    elif command -v apt-get >/dev/null 2>&1; then
      curl -fsSL -o "$_tmp/cloudflared.deb" "$_base/cloudflared-linux-$_arch.deb"
      apt-get install -y "$_tmp/cloudflared.deb"
    else
      die "need dnf or apt-get to install cloudflared"
    fi
  fi

  # `service install` writes the token into the unit, so a unit with this token is already right
  _unit=/etc/systemd/system/cloudflared.service
  if ! { [ -f "$_unit" ] && grep -qF -- "$CLOUDFLARED_TOKEN" "$_unit"; }; then
    [ ! -f "$_unit" ] || cloudflared service uninstall
    cloudflared service install "$CLOUDFLARED_TOKEN" >/dev/null
  fi
  systemctl enable --now cloudflared >/dev/null 2>&1
  echo "cloudflared is installed and running"
fi

echo "fortress is set up in $HOME_DIR"
