#!/bin/bash
# Donor scout launcher (root). Owner 2026-10-07: an agent picks videos and carousels to remake from the
# subscriptions of the server YouTube and Instagram (trial) accounts.
#
#   donor-scout start [--days 14] [--top 5]   new run in the background (unit donor-scout)
#   donor-scout status [run]                  progress of the last (or given) run
#   donor-scout stop                          stop the run (the Instagram browser it started goes down too)
#
# Runs: /srv/video-factory/projects/donor-scout/runs/<UTC stamp>/ (report.md, pick.json, covers-*.jpg, scout.log).
set -euo pipefail
CODE=/opt/video-factory-scout
ROOT=/srv/video-factory/projects/donor-scout
IG_UNIT=video-factory-instagram-access
UNIT=donor-scout
PY=/usr/bin/python3

as_factory() { runuser -u factory -- "$@"; }

ig_up() {  # 0 = started here
  if [ "$(systemctl is-active $IG_UNIT || true)" = active ]; then return 1; fi
  systemctl reset-failed $IG_UNIT 2>/dev/null || true
  systemd-run --unit=$IG_UNIT --uid=factory --gid=factory -p RuntimeMaxSec=7200 \
    -p WorkingDirectory=/var/lib/video-factory $PY /opt/video-factory-carousel/tools/instagram_access_browser.py
  for _ in $(seq 1 45); do
    curl -s -m 2 http://127.0.0.1:9230/json/version >/dev/null && { sleep 5; return 0; }
    sleep 1
  done
  echo "Браузер Instagram не поднялся за 45 с" >&2
  return 0
}

cmd=${1:-}
[ $# -gt 0 ] && shift
case "$cmd" in
  start)
    if [ "$(systemctl is-active $UNIT || true)" = active ]; then
      echo '{"ok": false, "error": "подбор уже идёт: donor-scout status"}'; exit 1
    fi
    run=$ROOT/runs/$(date -u +%Y%m%d-%H%M)
    install -d -o factory -g factory -m 0750 $ROOT $ROOT/runs "$run"
    systemctl reset-failed $UNIT 2>/dev/null || true
    systemd-run --unit=$UNIT -p RuntimeMaxSec=21600 $CODE/scout.sh _run "$run" "$@" >/dev/null
    echo "{\"ok\": true, \"run\": \"$run\", \"unit\": \"$UNIT\"}"
    ;;
  _run)
    run=$1; shift
    started=0
    if ig_up; then started=1; fi
    echo "$started" > "$run/.ig-started"
    as_factory $PY $CODE/tools/scout.py "$run" collect-ig || true
    if [ $started = 1 ]; then systemctl stop $IG_UNIT || true; fi
    as_factory $PY $CODE/tools/scout.py "$run" rest "$@"
    ;;
  status)
    run=${1:-$(ls -1d $ROOT/runs/*/ 2>/dev/null | tail -1)}
    [ -n "$run" ] || { echo "запусков ещё не было"; exit 0; }
    echo "unit: $(systemctl is-active $UNIT || true)"
    as_factory $PY $CODE/tools/scout.py "${run%/}" status
    ;;
  stop)
    systemctl stop $UNIT || true
    run=$(ls -1d $ROOT/runs/*/ 2>/dev/null | tail -1)
    if [ -n "$run" ] && [ "$(cat "${run%/}/.ig-started" 2>/dev/null)" = 1 ]; then systemctl stop $IG_UNIT || true; fi
    echo '{"ok": true}'
    ;;
  *)
    sed -n '2,10p' "$0"; exit 1
    ;;
esac
