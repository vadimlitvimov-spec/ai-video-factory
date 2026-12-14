#!/usr/bin/env bash
# Create or refresh the shared Remotion studio from the skill template.
# The studio holds node_modules, the master kit (src/) and examples.
# Every video lives in videos/<slug>/ with its OWN copy of the kit, so running this
# script or working in a parallel chat can never break a video in progress.
#
# usage: bash setup_studio.sh            (studio path from $BROLL_STUDIO or the default)
set -euo pipefail
source "$(dirname "$0")/_env.sh"

mkdir -p "$STUDIO"
echo "studio: $STUDIO"

# 1) sync master kit, examples and config
(cd "$TEMPLATE" && find . -type f) | while IFS= read -r f; do
	mkdir -p "$STUDIO/$(dirname "$f")"
	cp "$TEMPLATE/$f" "$STUDIO/$f"
done
mkdir -p "$STUDIO/videos" "$STUDIO/out"

# 2) node packages (first run takes a few minutes)
if [ ! -d "$STUDIO/node_modules/remotion" ]; then
	command -v npm >/dev/null 2>&1 || die "npm not found — install Node.js 18+"
	echo "installing node packages…"
	(cd "$STUDIO" && npm install --no-audit --no-fund 2>&1 | tail -2)
fi

# 3) python venv: transcription, image cleanup, QA metrics
if [ ! -x "$STUDIO/.whisper/Scripts/python.exe" ] && [ ! -x "$STUDIO/.whisper/bin/python" ]; then
	[ -n "$PYTHON" ] || die "python 3.9+ not found"
	echo "creating python venv…"
	"$PYTHON" -m venv "$STUDIO/.whisper"
	WHISPER_PY="$STUDIO/.whisper/Scripts/python.exe"; [ -x "$WHISPER_PY" ] || WHISPER_PY="$STUDIO/.whisper/bin/python"
	"$WHISPER_PY" -m pip install -q --disable-pip-version-check faster-whisper numpy pillow opencv-python-headless 2>&1 | tail -2
fi

echo "ffmpeg: $FFMPEG"
echo "ready."
