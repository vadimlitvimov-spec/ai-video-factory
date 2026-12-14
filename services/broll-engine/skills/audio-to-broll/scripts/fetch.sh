#!/usr/bin/env bash
# Real icons and screenshots for an order's video, by fetch_assets.py under the studio's python.
source "$(dirname "$0")/_env.sh"
exec "$WHISPER_PY" -I "$SKILL_DIR/scripts/fetch_assets.py" "$@"
