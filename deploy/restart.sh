#!/bin/bash
# Restart the Fortress service and fail if it does not stay up. Needs root.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
require_linux
require_root restart

has_settings || die "$HOME_DIR/settings needs system.yaml and services.yaml before the service can start"

systemctl restart "$SERVICE"
sleep 5
if ! systemctl is-active --quiet "$SERVICE"; then
  journalctl -u "$SERVICE" -n 30 --no-pager
  die "$SERVICE did not stay up"
fi
echo "$SERVICE is running"
