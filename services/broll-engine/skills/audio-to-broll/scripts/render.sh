#!/usr/bin/env bash
# Render a finished video and deliver it.
#   <out_dir>/<name>.mp4               voice + effects
#   <out_dir>/<name> (без голоса).mp4  effects only (for the user's own mix)
#   <out_dir>/исходники/               with --sources: everything needed to rebuild this video
#
# usage: bash render.sh <slug> <out_dir> "<name>" [--sources]
set -euo pipefail
source "$(dirname "$0")/_env.sh"

SLUG="${1:-}"; DEST="${2:-}"; NAME="${3:-}"; SOURCES="${4:-}"
[ -n "$SLUG" ] && [ -n "$DEST" ] && [ -n "$NAME" ] || die "usage: render.sh <slug> <out_dir> <name> [--sources]"
V="videos/$SLUG"
cd "$STUDIO"
[ -d "$V" ] || die "no such video: $V"
"$WHISPER_PY" -I "$SKILL_DIR/scripts/etalon.py" check "$SLUG"
mkdir -p out

echo "typecheck…"
if ! npx tsc -p "$V/tsconfig.json" > "out/$SLUG.tsc.log" 2>&1; then head -40 "out/$SLUG.tsc.log"; die "type errors — fix them first"; fi

echo "render video…"
npx remotion render "$V/index.ts" "$SLUG" "out/$SLUG.mp4" --public-dir="$V/public" --codec=h264 --crf=17 --audio-bitrate=192k 2>&1 | grep -E "out/$SLUG.mp4|rror" | tail -3
echo "render effects-only track…"
npx remotion render "$V/index.ts" "$SLUG" "out/$SLUG.sfx.wav" --public-dir="$V/public" --codec=wav --props='{"voice":false,"sfx":true}' 2>&1 | grep -E "sfx.wav|rror" | tail -2
$FFMPEG -hide_banner -loglevel error -y -i "out/$SLUG.mp4" -i "out/$SLUG.sfx.wav" -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k -shortest "out/$SLUG.sfx-only.mp4"

vol() { $FFMPEG -hide_banner -i "$1" -af volumedetect -vn -f null - 2>&1 | grep -E "mean_volume" | sed 's/.*mean_volume: //'; }
DURS=$($FFPROBE -v error -show_entries format=duration -of csv=p=0 "out/$SLUG.mp4" | tr -d '\r')
echo "duration: ${DURS}s"
echo "loudness: video $(vol "out/$SLUG.mp4") / voice source $(vol "$V/public/vo.wav")  (should match within ~1 dB)"

mkdir -p "$DEST"
cp "out/$SLUG.mp4" "$DEST/$NAME.mp4"
cp "out/$SLUG.sfx-only.mp4" "$DEST/$NAME (без голоса).mp4"
if [ "$SOURCES" = "--sources" ]; then
	S="$DEST/исходники"; mkdir -p "$S/videos"
	cp -r "$V" "$S/videos/"
	cp package.json package-lock.json tsconfig.json remotion.config.ts stills.mjs "$S/"
fi
echo "delivered: $DEST/$NAME.mp4"
echo
bash "$SKILL_DIR/scripts/qa.sh" "out/$SLUG.mp4"
