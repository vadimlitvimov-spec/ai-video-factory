#!/usr/bin/env bash
# Opt-in local systemd unit. Installation never starts a service or timer.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run sudo ./scripts/install-systemd.sh' >&2; exit 1; }
root="$(dirname "$(dirname "$(readlink -f "$0")")")"
owner="$(stat -c %U "$root/.env")"
if [[ $owner == root || ! -x /opt/video-factory/venv/bin/python ||
      "$(readlink -f /opt/video-factory)" != "$root/services/core" ]]; then
  echo 'Install this checkout first with sudo ./install.sh from a regular user.' >&2
  exit 1
fi
unit=/etc/systemd/system/video-factory-local.service
if [[ -e "$unit" ]]; then
  echo "Existing unit $unit left unchanged."
  exit 0
fi
# Canonical paths keep spaces and special characters in the clone path out of unit syntax.
cat >"$unit" <<UNIT
[Unit]
Description=AI Video Factory local services
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=$owner
WorkingDirectory=/opt/video-factory
ExecStart=/usr/local/bin/vf-start --foreground
Restart=on-failure
RestartSec=10
TimeoutStopSec=30
NoNewPrivileges=true
UMask=0077

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
echo 'Installed, not started. Stop ./scripts/start.sh processes before using this unit.'
echo 'Optional explicit command: sudo systemctl enable --now video-factory-local.service'
