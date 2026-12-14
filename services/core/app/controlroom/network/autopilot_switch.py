"""The autopilot button on «Сеть аккаунтов» (owner 2026-11-20 «а где эта заветная кнопка?» → «Да, добавь»).

The video autopilot (/srv/video-factory/autolaunch, autolaunch.timer every 10 minutes) starts as many planned videos
as Claude accounts are free by the take rules; it is not the network switch above it. The panel runs as factory and
writes only CONTROL/autopilot-request.json; root's autolaunch-switch.path runs /usr/local/sbin/vf-autopilot-switch,
which runs on.sh / off.sh — the same scripts the owner runs by hand — and answers in CONTROL/autopilot-switch-done.json.
"""
import subprocess
from pathlib import Path

from network import common

REQUEST = 'autopilot-request.json'
DONE = 'autopilot-switch-done.json'
AUTO = Path('/srv/video-factory/autolaunch')
ENGINE = Path('/opt/video-factory-own-broll/engine.json')
STUCK = 600   # on.sh waits for the first look (it may start several orders): an answer can take a few minutes


def _time(value):
    try:
        return common.parse(value) if value else None
    except (TypeError, ValueError):
        return None


def _timer_active():
    try:
        out = subprocess.run(['systemctl', 'is-active', 'autolaunch.timer'], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == 'active'
    except Exception:
        return None


def state():
    settings = common.read_json(AUTO / 'settings.json', None)
    timer = _timer_active()
    if isinstance(settings, dict):
        enabled = bool(settings.get('enabled', True)) and timer is not False
    else:
        enabled = bool(timer)
    last = (common.read_json(AUTO / 'state.json', {}) or {}).get('last') or {}
    rules = ((common.read_json(ENGINE, {}) or {}).get('claude') or {}).get('take_rules') or {}
    request = common.read_json(common.CONTROL / REQUEST, {}) or {}
    done = common.read_json(common.CONTROL / DONE, {}) or {}
    requested = _time(request.get('requested_at'))
    waiting = bool(requested and done.get('requested_at') != request.get('requested_at'))
    stuck = bool(waiting and (common.now() - requested).total_seconds() > STUCK)
    return {
        'enabled': enabled,
        'pending': waiting and not stuck, 'stuck': stuck, 'wanted': request.get('enabled') if waiting else None,
        'switched_at': done.get('finished_at'), 'ok': done.get('ok'), 'output': done.get('output') if done.get('ok') is False else None,
        'window_left_min': rules.get('window_left_min'), 'week_left_min': rules.get('week_left_min'),
        'last': {key: last.get(key) for key in ('at', 'free', 'refused', 'queue', 'due', 'next', 'started', 'block')} if last else None,
    }


def request(enabled):
    current = state()
    if current['pending']:
        return current
    common.write_json(common.CONTROL / REQUEST, {'enabled': bool(enabled), 'requested_at': common.iso(), 'by': 'panel'})
    return state()
