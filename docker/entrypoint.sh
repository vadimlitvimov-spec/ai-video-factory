#!/usr/bin/env bash
set -euo pipefail
umask 077
exec /opt/video-factory/venv/bin/python /app/scripts/runtime.py serve
