#!/usr/bin/env bash
# QA: render frames at the given seconds and tile them into contact sheets.
# <id> is a video slug from videos/ or a studio composition (ActsTest, KitTest, ExampleMods…).
#
# usage: bash stills.sh <id> <sec> <sec> ...           → 7×2 frames per sheet
#        BIG=1 bash stills.sh <id> <sec> …             → 4 large frames per sheet, for the critic pass
# prints the sheet paths; open them with the Read tool to look at the frames.
set -euo pipefail
source "$(dirname "$0")/_env.sh"

ID="${1:-}"; shift || true
[ -n "$ID" ] && [ $# -gt 0 ] || die "usage: stills.sh <id> <sec> [sec…]"
if [ -d "$STUDIO/videos/$ID" ]; then "$WHISPER_PY" -I "$SKILL_DIR/scripts/etalon.py" check "$ID"; fi
OUT="$STUDIO/out/stills/$ID"; SHEETS="$STUDIO/out/sheets"
rm -rf "${OUT:?}"; mkdir -p "$OUT" "$SHEETS"
FRAMES=()
for s in "$@"; do FRAMES+=("$(awk "BEGIN{printf \"%d\", $s*30+0.5}")"); done
if [ -d "$STUDIO/videos/$ID" ]; then ENTRY=(--entry="videos/$ID/index.ts" --public="videos/$ID/public"); else ENTRY=(); fi
(cd "$STUDIO" && node stills.mjs --comp="$ID" "${ENTRY[@]}" --out="out/stills/$ID" "${FRAMES[@]}" 2>&1 | grep -v -E "^ok|^\s*$|webpack|Restoring|Downloading" | tail -8) || true

SEQ="$STUDIO/out/stills/.seq-$ID"; rm -rf "${SEQ:?}"; mkdir -p "$SEQ"
i=0
for f in $(ls "$OUT"/*.png | sort); do cp "$f" "$SEQ/s$(printf %03d $i).png"; i=$((i+1)); done
[ $i -gt 0 ] || die "no frames rendered"
if [ "${BIG:-}" = "1" ]; then SC="scale=480:854,pad=484:858:2:2:gray,tile=4x1"; STEP=4; else SC="scale=360:640,pad=364:644:2:2:gray,tile=7x2"; STEP=14; fi
n=0; k=0
rm -f "${SHEETS:?}/${ID:?}"-*.png
while [ $n -lt $i ]; do
	$FFMPEG -hide_banner -loglevel error -y -start_number $n -i "$SEQ/s%03d.png" -vf "$SC" -frames:v 1 "$SHEETS/$ID-$k.png"
	echo "$SHEETS/$ID-$k.png"
	n=$((n+STEP)); k=$((k+1))
done
rm -rf "${SEQ:?}"
