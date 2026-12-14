#!/usr/bin/env bash
# Stop background AI Video Factory services started by ./scripts/start.sh.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
RUN_DIR="${VF_RUN_DIR:-${REPO_ROOT}/.run}"

if [[ ! -d "$RUN_DIR" ]]; then
  echo "[stop] Nothing running (${RUN_DIR} does not exist)."
  exit 0
fi

stopped=0
for pid_file in "${RUN_DIR}"/*.pid; do
  [[ -e "$pid_file" ]] || continue
  name="$(basename "$pid_file" .pid)"
  pid="$(cat "$pid_file")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 15); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.2
    done
    kill -9 "$pid" 2>/dev/null || true
    echo "[stop] stopped ${name} (pid ${pid})"
    stopped=$((stopped + 1))
  fi
  rm -f "$pid_file"
done

echo "[stop] Done (${stopped} process(es) stopped)."
