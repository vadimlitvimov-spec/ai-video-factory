#!/usr/bin/env bash
# Render an order's B-roll on the server and check it: types, render, presenter zones, frozen seconds, motion sheets.
# usage: bash order_render.sh <order>
set -euo pipefail
source "$(dirname "$0")/_env.sh"

SLUG="${1:-}"
[ -n "$SLUG" ] || die "usage: order_render.sh <order>"
V="videos/$SLUG"
cd "$STUDIO"
[ -d "$V" ] || die "no such video: $V"
"$WHISPER_PY" -I "$SKILL_DIR/scripts/etalon.py" check "$SLUG"
mkdir -p out/sheets

echo "typecheck…"
if ! npx tsc -p "$V/tsconfig.json" > "out/$SLUG.tsc.log" 2>&1; then head -40 "out/$SLUG.tsc.log"; die "type errors — fix them first"; fi

echo "render…"
nice -n 10 npx remotion render "$V/index.ts" "$SLUG" "out/$SLUG.partial.mp4" --public-dir="$V/public" --codec=h264 --crf=17 --concurrency=6 --muted --props='{"voice":false,"sfx":false,"guides":false}' --log=error 2>&1 | grep -E "rror" | tail -3 || true
[ -s "out/$SLUG.partial.mp4" ] || die "render produced nothing"
mv -f "out/$SLUG.partial.mp4" "out/$SLUG.mp4"

"$WHISPER_PY" -I "$SKILL_DIR/scripts/order_check.py" "out/$SLUG.mp4" "$V/segments.json" --ffmpeg "$FFMPEG" --json "out/$SLUG.check.json" || true

DUR=$($FFPROBE -v error -show_entries format=duration -of csv=p=0 "out/$SLUG.mp4" | tr -d '\r')
HALF=$(awk "BEGIN{print $DUR/2}")
$FFMPEG -hide_banner -loglevel error -y -t "$HALF" -i "out/$SLUG.mp4" -vf "fps=2,scale=216:-1,tile=12x5" -frames:v 1 "out/sheets/$SLUG-motion-1.jpg"
$FFMPEG -hide_banner -loglevel error -y -ss "$HALF" -i "out/$SLUG.mp4" -vf "fps=2,scale=216:-1,tile=12x5" -frames:v 1 "out/sheets/$SLUG-motion-2.jpg"
echo "sheets: $STUDIO/out/sheets/$SLUG-motion-1.jpg $STUDIO/out/sheets/$SLUG-motion-2.jpg"
