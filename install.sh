#!/usr/bin/env bash
# Ubuntu 24.04 / Debian 12+ / WSL2. Run from a clone on a Linux filesystem.
# sudo ./install.sh [--skip-apt] [--skip-audio] [--with-rag] [--with-ml] [--skip-playwright]
# Installs local dependencies, never enables orders, timers, or social publishing.
set -euo pipefail

ROOT="$(dirname "$(readlink -f "$0")")"
cd "$ROOT"
apt=1 audio=1 rag=auto ml=0 browser=1
for flag in "$@"; do
  case "$flag" in
    --skip-apt) apt=0 ;;
    --skip-audio) audio=0 ;;
    --skip-rag) rag=false ;;
    --with-rag) rag=true ;;
    --with-ml) ml=1 ;;
    --skip-playwright) browser=0 ;;
    -h|--help) sed -n '2,4p' "$0"; exit 0 ;;
    *) echo "Unsupported flag $flag. Run ./install.sh --help." >&2; exit 2 ;;
  esac
done
fail() { echo "[install] $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Use sudo ./install.sh'
case "$ROOT" in /mnt/[a-z]/*) fail 'Clone under ~/ai-video-factory in WSL, or use Docker Compose from Windows.' ;; esac
owner="${SUDO_USER:-$(stat -c %U "$ROOT")}"
group="$(id -gn "$owner")"
run_owner() {
  if [[ $owner == root ]]; then "$@"; else runuser -u "$owner" -- "$@"; fi
}
run_owner test -w "$ROOT" || fail "No write access to $ROOT for $owner"

# Preflight the entire destination list before touching any existing installation.
services=(core broll-engine network-orchestrator carousel-studio image-studio donor-scout gift-agent gpu-compute-offload)
paths=(/opt/video-factory /opt/video-factory-own-broll /opt/video-factory-network /opt/video-factory-carousel
       /opt/video-factory-images /opt/video-factory-scout /opt/video-factory-gift /opt/video-factory-compute)
commands=(own-broll carousel vf-login vf-doctor vf-net vf-start vf-stop)
targets=(services/broll-engine/bin/own-broll services/carousel-studio/bin/carousel scripts/login-link.sh scripts/doctor.sh scripts/net.sh scripts/start.sh scripts/stop.sh)
check_path() {
  if [[ -e "$1" || -L "$1" ]]; then
    [[ -L "$1" && "$(readlink -f "$1")" == "$(readlink -f "$2")" ]] || fail "Existing installation at $1. Use Docker Compose for a separate instance."
  fi
}
for i in "${!services[@]}"; do check_path "${paths[i]}" "$ROOT/services/${services[i]}"; done
for i in "${!commands[@]}"; do check_path "/usr/local/bin/${commands[i]}" "$ROOT/${targets[i]}"; done
for folder in /srv/video-factory /var/lib/video-factory /var/lib/video-factory-images; do
  if [[ -e "$folder" || -L "$folder" ]]; then
    [[ -L /opt/video-factory && ! -L "$folder" ]] && run_owner test -w "$folder" ||
      fail "$folder belongs to another installation. No changes made."
  fi
done

if [[ $apt == 1 ]]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y --no-install-recommends \
    ca-certificates curl git jq ripgrep xz-utils openssl \
    ffmpeg espeak-ng fonts-dejavu-core fontconfig libgomp1 libatomic1 \
    postgresql postgresql-contrib python3 python3-venv python3-pip \
    libpq-dev build-essential
fi
for tool in python3 curl ffmpeg ffprobe espeak-ng psql pg_isready runuser; do
  command -v "$tool" >/dev/null || fail "Missing $tool"
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail 'Python 3.11+ required'
mkdir -p /opt /usr/local/bin
for i in "${!services[@]}"; do
  [[ -L "${paths[i]}" ]] || ln -s "$ROOT/services/${services[i]}" "${paths[i]}"
done
for i in "${!commands[@]}"; do
  link="/usr/local/bin/${commands[i]}"
  [[ -L "$link" ]] || ln -s "$ROOT/${targets[i]}" "$link"
done
for folder in /srv/video-factory /var/lib/video-factory /var/lib/video-factory-images; do
  [[ -d "$folder" ]] || install -d -o "$owner" -g "$group" -m 0700 "$folder"
done
run_owner chmod +x scripts/*.sh services/{broll-engine,carousel-studio,network-orchestrator}/bin/*
VENV=/opt/video-factory/venv
[[ -x $VENV/bin/python ]] || run_owner python3 -m venv "$VENV"
py="$VENV/bin/python"
run_owner "$py" -m pip install -q --upgrade pip wheel
run_owner "$py" -m pip install -q -r requirements.txt
if [[ $ml == 1 ]]; then run_owner "$py" -m pip install -r requirements-ml.txt; fi
if [[ ! -e /opt/video-factory-images/venv && ! -L /opt/video-factory-images/venv ]]; then
  run_owner ln -s "$VENV" /opt/video-factory-images/venv
fi

# Use a private Node 22 distribution if the host Node is missing or too old for Vite.
export PATH="$VENV/node/bin:$PATH"
if ! node -e 'const [m,n]=process.versions.node.split(".").map(Number); process.exit(m>22 || m===22 && n>=12 || m===20 && n>=19 ? 0 : 1)' 2>/dev/null || ! command -v npm >/dev/null; then
  case "$(uname -m)" in x86_64) arch=x64 ;; aarch64) arch=arm64 ;; *) fail 'Install Node.js 22.12+ manually' ;; esac
  run_owner bash -euo pipefail -s -- "$VENV/node" "$arch" <<'NODE'
mkdir -p "$1"
cd "$1"
url=https://nodejs.org/dist/latest-v22.x
curl -fsSL --retry 3 "$url/SHASUMS256.txt" -o SHASUMS256.txt
archive="$(awk -v suffix="-linux-$2.tar.xz" 'index($2, suffix) {print $2; exit}' SHASUMS256.txt)"
[[ "$archive" =~ ^node-v22\.[0-9]+\.[0-9]+-linux-(x64|arm64)\.tar\.xz$ ]]
curl -fsSL --retry 3 "$url/$archive" -o "$archive"
grep -F "  $archive" SHASUMS256.txt | sha256sum -c -
tar -xf "$archive" --strip-components=1
rm -f -- "$archive" SHASUMS256.txt
NODE
fi
if [[ $browser == 1 ]]; then
  if [[ $apt == 1 ]]; then
    # Install system packages only, using the package list for the current browser.
    "$VENV/bin/playwright" install-deps chromium
  fi
  run_owner "$VENV/bin/playwright" install chromium
fi

if ! pg_isready -q; then service postgresql start; fi
run_owner "$py" scripts/native-db.py | (cd / && runuser -u postgres -- psql -X -q -w -v ON_ERROR_STOP=1)
run_owner "$py" scripts/init-db.py --wait 30

echo '[install] Building the operator panel'
(
  cd services/core/panel-src
  run_owner env PATH="$PATH" npm ci --no-audit --no-fund
  run_owner env PATH="$PATH" npm run build
  run_owner mkdir -p ../app/controlroom/web-next
  run_owner cp -a dist/. ../app/controlroom/web-next/
)
if [[ $audio == 1 ]]; then run_owner "$py" scripts/generate-demo-audio.py </dev/null; fi
if [[ $browser == 1 ]]; then
  run_owner env PATH="$PATH" "$py" scripts/prepare-studios.py
fi
if [[ $rag == auto ]]; then
  run_owner "$py" scripts/runtime.py prepare
else
  run_owner env AUTO_DOWNLOAD_RAG_MODEL="$rag" "$py" scripts/runtime.py prepare
fi
echo "[install] Ready. Run ./scripts/start.sh as $owner, then vf-doctor."
