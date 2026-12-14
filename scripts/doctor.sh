#!/usr/bin/env bash
# Read-only checks. Never print keys or initiate provider requests.
set -euo pipefail
script_dir="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
py="${VF_PYTHON:-/opt/video-factory/venv/bin/python}"
[[ -x "$py" ]] || { echo "Run the installer first (missing venv)." >&2; exit 1; }
exec "$py" "$script_dir/runtime.py" doctor
