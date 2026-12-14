"""«Обновить» on the panel's «Статистика» (owner 2026-11-18: «добавить сюда кнопку чтобы я нажимал и статистика
обновлялась»). The panel runs as factory and writes only control/: CONTROL/stats-refresh.json is the request; root's
net-stats-refresh.path starts /usr/local/sbin/vf-stats-refresh, which waits for a timer run already going, runs
`net channels` anew (about a minute) and writes CONTROL/stats-refresh-done.json. Without the button the numbers come
from net-channels.timer every 15 minutes (:07/:22/:37/:52 МСК).
"""
from network import common

from .store import read_connection

REQUEST = 'stats-refresh.json'
DONE = 'stats-refresh-done.json'
MIN_GAP = 60    # seconds: a second click within a minute only shows the state
STUCK = 300     # a request without an answer for 5 minutes is reported, the page stops waiting


def _time(value):
    try:
        return common.parse(value) if value else None
    except (TypeError, ValueError):
        return None


def _collected_at():
    """When the last collection (timer or button) finished: the newest channel_state row."""
    try:
        with read_connection() as conn:
            row = conn.execute('SELECT MAX(updated_at) AS at FROM channel_state').fetchone()
        return dict(row).get('at') if row is not None else None
    except Exception:
        return None


def state():
    request = common.read_json(common.CONTROL / REQUEST, {}) or {}
    done = common.read_json(common.CONTROL / DONE, {}) or {}
    requested, started = _time(request.get('requested_at')), _time(done.get('started_at'))
    waiting = bool(requested and (started is None or started < requested))
    stuck = bool(waiting and (common.now() - requested).total_seconds() > STUCK)
    return {'requested_at': request.get('requested_at'), 'running': waiting and not stuck, 'stuck': stuck,
            'finished_at': done.get('finished_at'), 'ok': done.get('ok'), 'collected_at': _collected_at()}


def request():
    current = state()
    if current['running']:
        return current
    last = _time(current['requested_at'])
    if last and not current['stuck'] and (common.now() - last).total_seconds() < MIN_GAP:
        return current
    common.write_json(common.CONTROL / REQUEST, {'requested_at': common.iso(), 'by': 'panel'})
    return state()
