#!/usr/bin/env bash
# Docker container entrypoint: prepares mounted volumes, runs DB migrations,
# starts all AI Video Factory services, and prints a ready-to-open login URL.
set -euo pipefail

PY="/opt/video-factory/venv/bin/python"

# Ensure all persistent runtime directories & venv links exist inside mounted volumes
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

ln -sfn /opt/video-factory/venv /srv/video-factory/projects/stage5/venv
ln -sfn /opt/video-factory/venv /srv/video-factory/projects/stage5/align-venv

# Generate control-plane token if missing
if [[ ! -f /var/lib/video-factory/control-plane.token ]]; then
  "$PY" -c 'import secrets; print(secrets.token_urlsafe(36))' >/var/lib/video-factory/control-plane.token
  chmod 0600 /var/lib/video-factory/control-plane.token
fi

# Copy starter JSON configs into place if missing
for pair in \
  "services/broll-engine/config/engine.example.json:services/broll-engine/engine.json" \
  "services/broll-engine/config/presenters.example.json:services/broll-engine/presenters.json" \
  "services/broll-engine/config/kinetic-accounts.example.json:services/broll-engine/kinetic-accounts.json" \
  "services/broll-engine/config/agent-script-by-account.example.json:services/broll-engine/agent-script-by-account.json" \
  "services/carousel-studio/config/engine.example.json:services/carousel-studio/engine.json"
do
  src="/app/${pair%%:*}"
  dst="/app/${pair##*:}"
  [[ -f "$dst" ]] || cp "$src" "$dst"
done

# Apply PostgreSQL schemas
"$PY" /app/scripts/init-db.py --wait 60

# Initialize network orchestrator pilot card if missing
if [[ ! -f /srv/video-factory/network/accounts.json ]]; then
  /opt/video-factory-network/bin/net accounts init-pilot >/dev/null 2>&1 || true
fi

# Optionally download quantized MiniLM RAG model into persistent volume
if [[ "${AUTO_DOWNLOAD_RAG_MODEL:-true}" == "true" ]]; then
  /app/scripts/download-rag-model.sh || echo "[docker] WARNING: MiniLM RAG download skipped/failed (retry with: docker compose exec studio /app/scripts/download-rag-model.sh)"
fi

# Start services and forward container stop signals cleanly
export VF_RUN_DIR=/tmp/vf-run
trap '/app/scripts/stop.sh; exit 0' SIGTERM SIGINT

/app/scripts/start.sh

# Keep container alive and stream logs
exec tail -F /tmp/vf-run/studio.log /tmp/vf-run/control-plane.log /tmp/vf-run/image-studio.log
