#!/bin/bash
# Shared by the other scripts here; source it, do not run it.

# The code lives where the repository is, so the scripts work wherever it is put
HOME_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_AS="${FORTRESS_USER:-fortress}"
PYTHON=3.11
SERVICE=fortress

die() {
  echo "error: $*" >&2
  exit 1
}

require_linux() {
  [ "$(uname -s)" = "Linux" ] || die "$(basename "$0") only works on Linux, this is $(uname -s)"
}

# Services run as $RUN_AS; installing them and managing systemd takes root
require_root() {
  [ "$(id -u)" -eq 0 ] || die "$(basename "$0") must run as root, try: sudo make $1"
}

as_fortress() {
  runuser -u "$RUN_AS" -- env HOME="$HOME_DIR" PATH="$HOME_DIR/.local/bin:/usr/local/bin:/usr/bin:/bin" "$@"
}

has_settings() {
  [ -f "$HOME_DIR/settings/system.yaml" ] && [ -f "$HOME_DIR/settings/services.yaml" ]
}
