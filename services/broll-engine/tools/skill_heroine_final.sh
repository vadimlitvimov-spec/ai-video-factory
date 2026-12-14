#!/usr/bin/env bash
# Концовка «Студии» для заказа скила с героиней (23.11): рендер кадров f0–f1 эпизода студии, без звука.
#   bash skill_heroine_final.sh <slug> <f0> <f1> <out.mp4>      (от factory — как заказ; в общей очереди рендеров студии)
# Очередь и замки — те же, что у scripts/factory/render.sh: рендеры строго по одному (владелец 17.11: на трёх сразу ноутбук выключался).
set -euo pipefail
SLUG="$1"; F0="$2"; F1="$3"; OUT="$4"
G=/srv/video-factory/studio-graphics
[[ "$SLUG" =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo "slug?" >&2; exit 2; }
[[ -f "$G/episodes/$SLUG/index.ts" ]] || { echo "нет episodes/$SLUG/index.ts" >&2; exit 2; }
TMP="$G/out/$SLUG/studio-final.mp4"
bash -s "$SLUG" "$F0" "$F1" "$TMP" <<'SH'
set -euo pipefail
SLUG="$1"; F0="$2"; F1="$3"; TMP="$4"
cd /srv/video-factory/studio-graphics
mkdir -p "out/$SLUG"
export REMOTION_ENTRY="episodes/$SLUG/index.ts" REMOTION_GL="${REMOTION_GL:-swangle}" NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=4096}"
Q=/var/tmp/studio-render-slots/queue; mkdir -p "$Q" 2>/dev/null || true
TICKET="$Q/$(date +%s%N)-$$-$SLUG"; : > "$TICKET"; trap 'rm -f "$TICKET"' EXIT
while :; do
  first=""
  for t in $(ls "$Q" 2>/dev/null | sort); do
    pid=$(echo "$t" | cut -d- -f2); if kill -0 "$pid" 2>/dev/null; then first="$t"; break; else rm -f "$Q/$t"; fi
  done
  if [ "$Q/$first" = "$TICKET" ]; then exec 9>"/var/tmp/studio-render-slots/1.lock"; flock -n 9 && break; fi
  sleep 15
done
rm -f "$TICKET"
RA=/var/tmp/studio-render-slots/render-active; echo $$ > "$RA"
trap 'rm -f "$TICKET"; [ "$(cat "$RA" 2>/dev/null)" = "$$" ] && rm -f "$RA"' EXIT
exec 6>/var/tmp/studio-render-slots/cpu.lock; flock -x 6
npx tsc --noEmit -p "episodes/$SLUG/tsconfig.json"
npx remotion render "$SLUG" "$TMP" --frames="$F0-$F1" --muted --concurrency="${RENDER_CONCURRENCY:-4}" --pixel-format=yuv420p --color-space=bt709 --log=error
SH
cp -f "$TMP" "$OUT"
