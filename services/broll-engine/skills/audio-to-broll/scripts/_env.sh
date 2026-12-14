# Shared helpers for the audio-to-broll scripts (bash / Git Bash on Windows / macOS / Linux).
# shellcheck shell=bash

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$SKILL_DIR/assets/template"

# Studio = one Remotion project shared by all videos (node_modules installed once).
# Keep its path short: Windows tools break on paths over 260 chars.
default_studio() {
	if [ -n "${BROLL_STUDIO:-}" ]; then echo "$BROLL_STUDIO"; return; fi
	if [ -d /srv/video-factory/skill-studio ]; then echo /srv/video-factory/skill-studio; return; fi
	if [ -n "${LOCALAPPDATA:-}" ] && command -v cygpath >/dev/null 2>&1; then
		echo "$(cygpath -u "$LOCALAPPDATA")/Temp/broll-studio"
	else
		echo "$HOME/.cache/broll-studio"
	fi
}
STUDIO="${STUDIO:-$(default_studio)}"

# ffmpeg / ffprobe: $FFMPEG_DIR, then PATH, then the user's VideoFactory build, then Remotion's bundled copy.
find_ffmpeg() {
	if [ -n "${FFMPEG_DIR:-}" ] && [ -x "$FFMPEG_DIR/ffmpeg" -o -x "$FFMPEG_DIR/ffmpeg.exe" ]; then
		FFMPEG="$FFMPEG_DIR/ffmpeg"; FFPROBE="$FFMPEG_DIR/ffprobe"; return
	fi
	if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
		FFMPEG=ffmpeg; FFPROBE=ffprobe; return
	fi
	for d in "$HOME/VideoFactory/compute/bin" "/c/Users/${USERNAME:-$USER}/VideoFactory/compute/bin"; do
		if [ -x "$d/ffmpeg.exe" ] || [ -x "$d/ffmpeg" ]; then FFMPEG="$d/ffmpeg"; FFPROBE="$d/ffprobe"; return; fi
	done
	FFMPEG="remotion_ffmpeg"; FFPROBE="remotion_ffprobe"
}
remotion_ffmpeg() { (cd "$STUDIO" && npx --no-install remotion ffmpeg "$@"); }
remotion_ffprobe() { (cd "$STUDIO" && npx --no-install remotion ffprobe "$@"); }
find_ffmpeg

# Python for transcription (system one; the venv lives inside the studio).
find_python() {
	for p in python3 python py; do
		if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
			PYTHON="$p"; return
		fi
	done
	PYTHON=""
}
find_python
WHISPER_PY="$STUDIO/.whisper/Scripts/python.exe"
[ -x "$WHISPER_PY" ] || WHISPER_PY="$STUDIO/.whisper/bin/python"

die() { echo "ERROR: $*" >&2; exit 1; }
