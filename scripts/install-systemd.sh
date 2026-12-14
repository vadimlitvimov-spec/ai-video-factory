#!/usr/bin/env bash
# Optional: install systemd services & timers for 24/7 Ubuntu/Debian VPS production.
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo ./scripts/install-systemd.sh" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
UNITS="/etc/systemd/system"

# Create dedicated system users if missing
id -u factory >/dev/null 2>&1 || useradd --system --home-dir /home/factory --create-home --shell /bin/bash factory
id -u imagegen >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin imagegen

# Copy core, broll-engine, and image-studio systemd units
install -o root -g root -m 0644 "${REPO_ROOT}"/services/core/infra/systemd/* "$UNITS/"
install -o root -g root -m 0644 "${REPO_ROOT}"/services/broll-engine/systemd/* "$UNITS/"
install -o root -g root -m 0644 "${REPO_ROOT}/services/image-studio/deploy/video-factory-images.service" "$UNITS/"

# Wire repo .env into core systemd units via drop-in
for svc in video-factory-studio video-factory-orchestrator video-factory-health video-factory-worker@ video-factory-approvals video-factory-studio-maintenance; do
  mkdir -p "${UNITS}/${svc}.service.d"
  cat >"${UNITS}/${svc}.service.d/env.conf" <<EOF
[Service]
EnvironmentFile=-${REPO_ROOT}/.env
EOF
done

# Ensure ownership on runtime folders
chown -R factory:factory /srv/video-factory/projects /var/lib/video-factory /srv/video-factory/backups || true
chown -R imagegen:imagegen /var/lib/video-factory-images || true

systemctl daemon-reload
echo "[systemd] Core, B-roll, and Image Studio units installed."
echo "[systemd] Enable core panel & API with:"
echo "  sudo systemctl enable --now video-factory-studio video-factory-orchestrator video-factory-health video-factory-images own-broll-dispatch.path own-broll-dispatch.timer"
echo "[systemd] Optional: install autonomous network timers with:"
echo "  sudo sh services/network-orchestrator/deploy/install.sh --apply"
echo "  sudo sh services/network-orchestrator/deploy/install.sh --enable-timers"
