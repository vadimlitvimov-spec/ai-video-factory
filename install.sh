#!/usr/bin/env bash
# ==============================================================================
# AI Video Factory («Цех») — One-Command Turnkey Installer (Ubuntu / Debian / WSL2)
#
# Sets up system dependencies, canonical /opt/video-factory* links, runtime dirs,
# PostgreSQL database & schemas, Python venv, React Control Room UI, starter
# procedural audio, and local MiniLM RAG model.
#
# Usage:
#   sudo ./install.sh                  # Full install on Ubuntu / Debian / WSL2
#   ./install.sh --skip-apt            # If system packages are already installed
#   ./install.sh --with-ml             # Also install local WhisperX / torch stack
#   ./install.sh --skip-rag            # Skip downloading MiniLM ONNX RAG model
#   ./install.sh --skip-playwright     # Skip Playwright Chromium browser download
# ==============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SKIP_APT=0
SKIP_RAG=0
SKIP_AUDIO=0
SKIP_PLAYWRIGHT=0
WITH_ML=0
FORCE_LINKS=0

for arg in "$@"; do
  case "$arg" in
    --skip-apt) SKIP_APT=1 ;;
    --skip-rag) SKIP_RAG=1 ;;
    --skip-audio) SKIP_AUDIO=1 ;;
    --skip-playwright) SKIP_PLAYWRIGHT=1 ;;
    --with-ml) WITH_ML=1 ;;
    --force-links) FORCE_LINKS=1 ;;
    -h|--help)
      sed -n '2,16p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg (use --help)" >&2
      exit 2
      ;;
  esac
done

log() { printf '\n==> %s\n' "$1"; }

# ------------------------------------------------------------------------------
# 1. System packages (Ubuntu / Debian / WSL2)
# ------------------------------------------------------------------------------
if [[ "$SKIP_APT" -eq 0 ]]; then
  if [[ "$(id -u)" -ne 0 ]]; then
    echo "NOTE: Not running as root — skipping apt-get install (re-run with sudo or pass --skip-apt)."
  elif command -v apt-get >/dev/null 2>&1; then
    log "Installing system packages (PostgreSQL, FFmpeg, Python 3, Node.js, Git)..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq \
      ca-certificates curl git jq openssl \
      ffmpeg postgresql postgresql-contrib \
      python3 python3-venv python3-pip \
      libpq-dev build-essential
    if ! command -v node >/dev/null 2>&1 || [[ "$(node -v | sed 's/^v//' | cut -d. -f1)" -lt 20 ]]; then
      log "Installing Node.js 22 LTS..."
      curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
      apt-get install -y -qq nodejs
    fi
  fi
fi

for req in python3 node npm ffmpeg ffprobe; do
  if ! command -v "$req" >/dev/null 2>&1; then
    echo "ERROR: Required tool '$req' is not installed. Re-run with sudo ./install.sh or install it manually." >&2
    exit 1
  fi
done

# ------------------------------------------------------------------------------
# 2. Canonical /opt/video-factory* symlinks & CLI executables
# ------------------------------------------------------------------------------
log "Linking services into /opt/video-factory*..."
chmod +x \
  "${REPO_ROOT}"/scripts/*.sh \
  "${REPO_ROOT}"/scripts/*.py \
  "${REPO_ROOT}"/services/broll-engine/bin/* \
  "${REPO_ROOT}"/services/carousel-studio/bin/* \
  "${REPO_ROOT}"/services/network-orchestrator/bin/* \
  "${REPO_ROOT}"/services/network-orchestrator/deploy/install.sh || true

link_service() {
  local src="$1"
  local dst="$2"
  if [[ -e "$dst" && ! -L "$dst" ]]; then
    if [[ "$FORCE_LINKS" -eq 1 ]]; then
      mv "$dst" "${dst}.backup-$(date -u +%Y%m%dT%H%M%SZ)"
    else
      echo "ERROR: $dst already exists as a real directory (not a symlink). Pass --force-links to back it up and replace." >&2
      exit 1
    fi
  fi
  ln -sfn "$src" "$dst"
}

link_service "${REPO_ROOT}/services/core"                 "/opt/video-factory"
link_service "${REPO_ROOT}/services/broll-engine"         "/opt/video-factory-own-broll"
link_service "${REPO_ROOT}/services/network-orchestrator" "/opt/video-factory-network"
link_service "${REPO_ROOT}/services/carousel-studio"      "/opt/video-factory-carousel"
link_service "${REPO_ROOT}/services/image-studio"         "/opt/video-factory-images"
link_service "${REPO_ROOT}/services/donor-scout"          "/opt/video-factory-scout"
link_service "${REPO_ROOT}/services/gift-agent"           "/opt/video-factory-gift"
link_service "${REPO_ROOT}/services/gpu-compute-offload"  "/opt/video-factory-compute"

mkdir -p /usr/local/bin /usr/local/sbin
ln -sfn "/opt/video-factory-own-broll/bin/own-broll" "/usr/local/bin/own-broll"
ln -sfn "/opt/video-factory-carousel/bin/carousel"   "/usr/local/bin/carousel"
ln -sfn "/opt/video-factory-network/bin/net"         "/usr/local/sbin/net"
ln -sfn "${REPO_ROOT}/scripts/login-link.sh"         "/usr/local/bin/vf-login"
ln -sfn "${REPO_ROOT}/scripts/doctor.sh"             "/usr/local/bin/vf-doctor"

# ------------------------------------------------------------------------------
# 3. Runtime data & secrets directories
# ------------------------------------------------------------------------------
log "Creating runtime directories under /srv/video-factory and /var/lib/video-factory..."
mkdir -p \
  /srv/video-factory/projects/factory-jobs \
  /srv/video-factory/projects/own-broll-mode/inbox/new \
  /srv/video-factory/projects/own-broll-mode/jobs \
  /srv/video-factory/projects/own-broll-mode/queue \
  /srv/video-factory/projects/own-broll-mode/writer-rag \
  /srv/video-factory/projects/carousel-mode/jobs \
  /srv/video-factory/projects/carousel-mode/photo-packs \
  /srv/video-factory/projects/donor-scout/feed \
  /srv/video-factory/projects/voice-bridge \
  /srv/video-factory/projects/stage5 \
  /srv/video-factory/network/state \
  /srv/video-factory/network/plans \
  /srv/video-factory/network/releases \
  /srv/video-factory/network/logs \
  /srv/video-factory/network/control \
  /srv/video-factory/backups \
  /srv/video-factory/compute-bridge \
  /srv/video-factory/studio-graphics \
  /srv/video-factory/kinetic-studio \
  /srv/video-factory/skill-studio \
  /var/lib/video-factory/network-secrets \
  /var/lib/video-factory/writer-rag \
  /var/lib/video-factory/heygen \
  /var/lib/video-factory/codex-own-broll \
  /var/lib/video-factory/claude-own-broll \
  /var/lib/video-factory/agy-acc-1 \
  /var/lib/video-factory-images \
  /etc/video-factory \
  /etc/video-factory-images

chmod 0700 /var/lib/video-factory/network-secrets

# ------------------------------------------------------------------------------
# 4. Generate fresh local .env & starter JSON configs (zero bundled credentials)
# ------------------------------------------------------------------------------
log "Preparing .env and starter configuration files..."
if [[ ! -f "${REPO_ROOT}/.env" ]]; then
  PG_PASS="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
  GW_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  cp "${REPO_ROOT}/.env.example" "${REPO_ROOT}/.env"
  sed -i "s|password=change_me|password=${PG_PASS}|g" "${REPO_ROOT}/.env"
  sed -i "s|your_random_gateway_token|${GW_TOKEN}|g" "${REPO_ROOT}/.env"
  chmod 0600 "${REPO_ROOT}/.env"
  echo "[install] Created fresh .env with generated PostgreSQL password & gateway token."
else
  echo "[install] Keeping existing .env"
fi

if [[ ! -f /var/lib/video-factory/control-plane.token ]]; then
  python3 -c 'import secrets; print(secrets.token_urlsafe(36))' >/var/lib/video-factory/control-plane.token
  chmod 0600 /var/lib/video-factory/control-plane.token
fi

copy_if_missing() {
  local src="$1"
  local dst="$2"
  if [[ ! -f "$dst" ]]; then
    cp "$src" "$dst"
    echo "[install] Created starter config: $dst"
  fi
}

copy_if_missing "${REPO_ROOT}/services/broll-engine/config/engine.example.json"                 "${REPO_ROOT}/services/broll-engine/engine.json"
copy_if_missing "${REPO_ROOT}/services/broll-engine/config/presenters.example.json"             "${REPO_ROOT}/services/broll-engine/presenters.json"
copy_if_missing "${REPO_ROOT}/services/broll-engine/config/kinetic-accounts.example.json"       "${REPO_ROOT}/services/broll-engine/kinetic-accounts.json"
copy_if_missing "${REPO_ROOT}/services/broll-engine/config/agent-script-by-account.example.json" "${REPO_ROOT}/services/broll-engine/agent-script-by-account.json"
copy_if_missing "${REPO_ROOT}/services/carousel-studio/config/engine.example.json"              "${REPO_ROOT}/services/carousel-studio/engine.json"

# ------------------------------------------------------------------------------
# 5. Python virtualenv & dependencies
# ------------------------------------------------------------------------------
log "Setting up Python virtual environment (/opt/video-factory/venv)..."
VENV="/opt/video-factory/venv"
if [[ ! -x "${VENV}/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"${VENV}/bin/pip" install --upgrade pip wheel -q
"${VENV}/bin/pip" install -r "${REPO_ROOT}/requirements.txt" -q

if [[ "$WITH_ML" -eq 1 ]]; then
  log "Installing optional local ML dependencies (requirements-ml.txt)..."
  "${VENV}/bin/pip" install -r "${REPO_ROOT}/requirements-ml.txt"
fi

# Unified venv links so stage5/venv (yt-dlp), stage5/align-venv (RAG/Whisper), and image-studio all resolve cleanly
ln -sfn "$VENV" /srv/video-factory/projects/stage5/venv
ln -sfn "$VENV" /srv/video-factory/projects/stage5/align-venv
ln -sfn "$VENV" /opt/video-factory-images/venv

if [[ "$SKIP_PLAYWRIGHT" -eq 0 ]]; then
  log "Installing Playwright Chromium browser..."
  "${VENV}/bin/playwright" install chromium || true
  if [[ "$(id -u)" -eq 0 ]]; then
    "${VENV}/bin/playwright" install-deps chromium || true
  fi
fi

# ------------------------------------------------------------------------------
# 6. PostgreSQL role, database & schemas
# ------------------------------------------------------------------------------
log "Configuring PostgreSQL database and schemas..."
set -a
# shellcheck disable=SC1091
source "${REPO_ROOT}/.env"
set +a

if command -v service >/dev/null 2>&1 && [[ "$(id -u)" -eq 0 ]]; then
  service postgresql start >/dev/null 2>&1 || true
fi

if [[ "$(id -u)" -eq 0 ]] && id -u postgres >/dev/null 2>&1; then
  DB_PASS="$(echo "${FACTORY_DSN:-}" | sed -n 's/.*password=\([^ ]*\).*/\1/p')"
  DB_PASS="${DB_PASS:-change_me}"
  su - postgres -c "psql -tc \"SELECT 1 FROM pg_roles WHERE rolname='factory'\" | grep -q 1 || psql -c \"CREATE ROLE factory WITH LOGIN PASSWORD '${DB_PASS}';\""
  su - postgres -c "psql -c \"ALTER ROLE factory WITH PASSWORD '${DB_PASS}';\"" >/dev/null
  su - postgres -c "psql -tc \"SELECT 1 FROM pg_database WHERE datname='video_factory'\" | grep -q 1 || psql -c \"CREATE DATABASE video_factory OWNER factory;\""
fi

"${VENV}/bin/python" "${REPO_ROOT}/scripts/init-db.py" --wait 30

# ------------------------------------------------------------------------------
# 7. Build React 19 + TypeScript Control Room web panel
# ------------------------------------------------------------------------------
log "Building React Control Room web panel (services/core/panel-src)..."
(
  cd "${REPO_ROOT}/services/core/panel-src"
  if [[ -f package-lock.json ]]; then
    npm ci --no-audit --no-fund
  else
    npm install --no-audit --no-fund
  fi
  npm run build
)
rm -rf "${REPO_ROOT}/services/core/app/controlroom/web-next"
mkdir -p "${REPO_ROOT}/services/core/app/controlroom/web-next"
cp -a "${REPO_ROOT}/services/core/panel-src/dist/." "${REPO_ROOT}/services/core/app/controlroom/web-next/"

# ------------------------------------------------------------------------------
# 8. Initialize Network Orchestrator pilot demo card & empty registry
# ------------------------------------------------------------------------------
log "Initializing Network Orchestrator starter registry..."
NET_DATA="${NET_DATA:-/srv/video-factory/network}" \
NET_SECRETS="${NET_SECRETS:-/var/lib/video-factory/network-secrets}" \
  /opt/video-factory-network/bin/net accounts init-pilot >/dev/null 2>&1 || true

# ------------------------------------------------------------------------------
# 9. Starter procedural SFX/music & MiniLM ONNX RAG model
# ------------------------------------------------------------------------------
if [[ "$SKIP_AUDIO" -eq 0 ]]; then
  log "Generating royalty-free procedural starter SFX & music assets..."
  "${VENV}/bin/python" "${REPO_ROOT}/scripts/generate-demo-audio.py"
fi

if [[ "$SKIP_RAG" -eq 0 ]]; then
  log "Downloading local MiniLM ONNX RAG model..."
  "${REPO_ROOT}/scripts/download-rag-model.sh" || echo "[install] WARNING: Could not download RAG model right now. Retry later with ./scripts/download-rag-model.sh"
fi

# ------------------------------------------------------------------------------
# 10. Done!
# ------------------------------------------------------------------------------
echo ""
echo "========================================================================"
echo " AI Video Factory («Цех») installation complete!"
echo "========================================================================"
echo " Next steps:"
echo "   1. Add your own API keys in .env (GEMINI_API_KEY / OPENAI_API_KEY /"
echo "      ELEVENLABS_API_KEY / RUNPOD_API_KEY, etc. — see SETUP.md)."
echo "   2. Start all services & get your Control Room login link:"
echo "        ./scripts/start.sh"
echo "   3. Run self-diagnostics anytime:"
echo "        ./scripts/doctor.sh"
echo "   4. Optional (24/7 Ubuntu VPS): sudo ./scripts/install-systemd.sh"
echo "========================================================================"
