#!/usr/bin/env bash
# Objective check of a rendered reel against the accepted ones.
# usage: bash qa.sh <video.mp4>     (a relative path is taken from the studio)
set -euo pipefail
source "$(dirname "$0")/_env.sh"
VIDEO="${1:-}"; [ -n "$VIDEO" ] || die "usage: qa.sh <video.mp4>"
case "$VIDEO" in /*|[A-Za-z]:*) ;; *) VIDEO="$STUDIO/$VIDEO";; esac
[ -f "$VIDEO" ] || die "нет файла: $VIDEO"
[ -x "$WHISPER_PY" ] || die "python venv missing — run setup_studio.sh"
FF="$(command -v "$FFMPEG" 2>/dev/null || echo "$FFMPEG")"
"$WHISPER_PY" -I "$SKILL_DIR/scripts/qa_metrics.py" "$VIDEO" --ffmpeg "$FF" 2>&1 | grep -v -i warn
