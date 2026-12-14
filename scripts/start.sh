#!/usr/bin/env bash
# Start AI Video Factory («Цех») services in the background (works on Linux, WSL2, or containers without systemd).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
RUN_DIR="${VF_RUN_DIR:-${REPO_ROOT}/.run}"
mkdir -p "$RUN_DIR"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

PY="${VF_PYTHON:-/opt/video-factory/venv/bin/python}"
if [[ ! -x "$PY" ]]; then
  echo "[start] ERROR: Python venv not found at ${PY}. Run ./install.sh first." >&2
  exit 1
fi

BIND_HOST="${VF_BIND_HOST:-127.0.0.1}"
STUDIO_PORT="${VF_STUDIO_PORT:-8879}"
API_PORT="${VF_API_PORT:-8877}"
HEALTH_PORT="${VF_HEALTH_PORT:-8765}"
IMAGES_PORT="${VF_IMAGES_PORT:-8895}"

echo "[start] Ensuring PostgreSQL schema is initialized..."
"$PY" "${REPO_ROOT}/scripts/init-db.py" --wait 20

start_proc() {
  local name="$1"
  shift
  local pid_file="${RUN_DIR}/${name}.pid"
  local log_file="${RUN_DIR}/${name}.log"
  if [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file")" 2>/dev/null; then
    echo "[start] ${name} already running (pid $(cat "$pid_file"))"
    return 0
  fi
  nohup "$@" >"$log_file" 2>&1 &
  local pid=$!
  echo "$pid" >"$pid_file"
  echo "[start] started ${name} (pid ${pid}, log: ${log_file})"
}

# 1. Control Room Web UI & API (:8879)
(cd "${REPO_ROOT}/services/core" && \
  PYTHONPATH="${REPO_ROOT}/services/core/app" \
  start_proc "studio" "$PY" -m uvicorn controlroom.api:app --host "$BIND_HOST" --port "$STUDIO_PORT" --no-access-log)

# 2. Core Donor Control Plane API (:8877)
(cd "${REPO_ROOT}/services/core" && \
  PYTHONPATH="${REPO_ROOT}/services/core/app" \
  start_proc "control-plane" "$PY" -m uvicorn factory.api:app --host 127.0.0.1 --port "$API_PORT" --no-access-log)

# 3. Infrastructure Health Endpoint (:8765)
(cd "${REPO_ROOT}/services/core" && \
  start_proc "health" "$PY" -m uvicorn app.health:app --host 127.0.0.1 --port "$HEALTH_PORT" --no-access-log)

# 4. Image Studio (ComfyUI / RunPod) (:8895)
if [[ -f "${REPO_ROOT}/services/image-studio/app/main.py" ]]; then
  (cd "${REPO_ROOT}/services/image-studio" && \
    IMAGES_DATA="${IMAGES_DATA:-/var/lib/video-factory-images}" \
    start_proc "image-studio" "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$IMAGES_PORT" --no-access-log --no-proxy-headers)
fi

# 5. Optional donor worker (enable with VF_START_WORKER=1)
if [[ "${VF_START_WORKER:-0}" == "1" ]]; then
  (cd "${REPO_ROOT}/services/core" && \
    PYTHONPATH="${REPO_ROOT}/services/core/app" \
    start_proc "worker" "$PY" -m factory.worker --name local-1)
fi

# 6. Optional B-roll inbox dispatcher loop (enable with VF_START_DISPATCH=1)
if [[ "${VF_START_DISPATCH:-0}" == "1" ]]; then
  start_proc "broll-dispatch" bash -c "while true; do '$PY' '${REPO_ROOT}/services/broll-engine/tools/dispatch.py' || true; sleep 30; done"
fi

echo "[start] Waiting for Control Room health on http://127.0.0.1:${STUDIO_PORT}/health ..."
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${STUDIO_PORT}/health" >/dev/null 2>&1; then
    echo "[start] Control Room is LIVE!"
    echo ""
    echo "================================================================"
    echo " Open AI Video Factory Control Room (one-time login link):"
    echo " $("${REPO_ROOT}/scripts/login-link.sh")"
    echo "================================================================"
    echo " Logs: ${RUN_DIR}/*.log | Stop: ./scripts/stop.sh"
    exit 0
  fi
  sleep 1
done

echo "[start] ERROR: Control Room did not respond in 30s. Check ${RUN_DIR}/studio.log" >&2
tail -n 30 "${RUN_DIR}/studio.log" >&2 || true
exit 1
