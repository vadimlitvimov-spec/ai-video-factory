#!/usr/bin/env bash
# Issue a fresh one-time login ticket (valid 5 min) and print the Control Room URL.
# Opening the URL exchanges the ticket for a 30-day HttpOnly browser session.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

PY="${VF_PYTHON:-/opt/video-factory/venv/bin/python}"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi

HOST="${VF_PUBLIC_HOST:-127.0.0.1}"
PORT="${VF_STUDIO_PORT:-8879}"
NEXT_ROUTE="${1:-#/own-broll}"

TICKET="$(PYTHONPATH="${REPO_ROOT}/services/core/app" "$PY" -c "
from factory.store import Store
from controlroom.auth import issue_ticket
print(issue_ticket(Store()))
")"

echo "http://${HOST}:${PORT}/#ticket=${TICKET}&next=${NEXT_ROUTE}"
