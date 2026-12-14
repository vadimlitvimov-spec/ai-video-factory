"""Bounded, cached YouTube audience-retention reports (official read API only).

This module owns youtube_video_retention. The collector creates/writes it; the
panel only reads it, so opening a video never accesses OAuth tokens or Google.
"""
import datetime as dt
import json
import re
import sqlite3

from network import channel_stats, common

MAX_REQUESTS = 10
RECENT_DAYS = 30
RECENT_HOURS = 6
OLDER_HOURS = 24
ERROR_HOURS = 6
START_DATE = '2009-01-01'
SCHEMA = """
CREATE TABLE IF NOT EXISTS youtube_video_retention (
    account TEXT NOT NULL,
    media_id TEXT NOT NULL,
    status TEXT NOT NULL,
    points TEXT NOT NULL DEFAULT '[]',
    period_start TEXT,
    period_end TEXT,
    attempt_at TEXT NOT NULL,
    ok_at TEXT,
    error TEXT,
    refresh_hours INTEGER NOT NULL,
    PRIMARY KEY (account, media_id)
);
"""


def ensure_schema(conn):
    conn.executescript(SCHEMA)


def parse_report(report):
    headers = report.get('columnHeaders')
    if not isinstance(headers, list) or any(not isinstance(h, dict) for h in headers):
        raise ValueError('Invalid retention columns')
    names = [h.get('name') for h in headers]
    if len(set(names)) != len(names) or not {'elapsedVideoTimeRatio', 'audienceWatchRatio'} <= set(names):
        raise ValueError('Invalid retention columns')
    rows = report.get('rows') or []
    if not isinstance(rows, list):
        raise ValueError('Invalid retention rows')
    points = {}
    for values in rows:
        if not isinstance(values, list) or len(values) != len(names):
            raise ValueError('Invalid retention row')
        row = dict(zip(names, values))
        elapsed = channel_stats._number(row.get('elapsedVideoTimeRatio'))
        watched = channel_stats._number(row.get('audienceWatchRatio'))
        relative = channel_stats._number(row.get('relativeRetentionPerformance'))
        if elapsed is None or elapsed <= 0 or elapsed > 1 or watched is None or (relative is not None and relative > 1):
            raise ValueError('Invalid retention value')
        # A segment can be watched repeatedly. audienceWatchRatio > 1 is valid.
        points[elapsed] = {'elapsed_ratio': elapsed, 'watch_ratio': watched, 'relative_performance': relative}
    return [points[key] for key in sorted(points)]


def _hours(item, now):
    try:
        published = common.parse((item.get('snippet') or {}).get('publishedAt'))
        return RECENT_HOURS if now - published < dt.timedelta(days=RECENT_DAYS) else OLDER_HOURS
    except (ValueError, TypeError, AttributeError):
        return OLDER_HOURS


def _safe_error(exc):
    message = str(exc)
    return message if re.fullmatch(r'YouTube API: HTTP [1-5][0-9]{2}', message) else 'Не удалось получить удержание YouTube.'


def _points(row):
    try:
        points = json.loads(row.get('points') or '[]')
        return points if isinstance(points, list) else []
    except (ValueError, TypeError):
        return []


def collect(conn, get, account, items, now, today, analytics_allowed=True):
    """Fetch up to ten due videos. Caller saves rows in its existing transaction."""
    old = {r['media_id']: dict(r) for r in conn.execute(
        'SELECT * FROM youtube_video_retention WHERE account=?', (account,))}
    due = []
    for item in items:
        media_id = 'yt:' + item['id']
        previous = old.get(media_id) or {}
        hours = ERROR_HOURS if previous.get('status') in ('error', 'unavailable') else _hours(item, now)
        try:
            if previous.get('attempt_at') and now < common.parse(previous['attempt_at']) + dt.timedelta(hours=hours):
                continue
        except (ValueError, TypeError):
            pass
        due.append((previous.get('attempt_at') or '', item, previous))
    # Never-seen videos first, then the oldest attempt. Input order breaks ties
    # (the uploads playlist is newest first), without starving older uploads.
    due.sort(key=lambda candidate: candidate[0])
    result = []
    stamp = common.iso(now)
    for _, item, previous in due[:MAX_REQUESTS]:
        row = {'account': account, 'media_id': 'yt:' + item['id'], 'status': 'unavailable',
               'points': _points(previous), 'period_start': previous.get('period_start'),
               'period_end': previous.get('period_end'), 'attempt_at': stamp,
               'ok_at': previous.get('ok_at'), 'error': 'Нет разрешения на YouTube Analytics.',
               'refresh_hours': ERROR_HOURS}
        if analytics_allowed:
            try:
                report = get('analytics', ids='channel==MINE', startDate=START_DATE,
                             endDate=today.isoformat(), dimensions='elapsedVideoTimeRatio',
                             metrics='audienceWatchRatio,relativeRetentionPerformance',
                             filters='video==' + item['id'], sort='elapsedVideoTimeRatio')
                points = parse_report(report)
                row.update(status='ready' if points else 'empty', points=points,
                           period_start=START_DATE, period_end=today.isoformat(), ok_at=stamp,
                           error=None, refresh_hours=_hours(item, now))
            except Exception as exc:
                row.update(status='error', error=_safe_error(exc))
        result.append(row)
    return result


def save(conn, rows):
    for row in rows:
        fields = list(row)
        values = [channel_stats._dump(row[key]) if key == 'points' else row[key] for key in fields]
        conn.execute('INSERT INTO youtube_video_retention(' + ','.join(fields) + ') VALUES('
                     + ','.join('?' * len(fields)) + ') ON CONFLICT(account,media_id) DO UPDATE SET '
                     + ','.join(key + '=excluded.' + key for key in fields if key not in ('account', 'media_id')), values)


def read(conn, media_id):
    """Read-only panel projection; join the owner to prevent cross-account cache use."""
    result = {'status': 'pending', 'points': [], 'period': None, 'attempt_at': None,
              'ok_at': None, 'error': None, 'stale': False, 'refresh_hours': None, 'next_refresh_at': None}
    try:
        row = conn.execute('SELECT r.* FROM youtube_video_retention r JOIN channel_media m '
                           'ON m.media_id=r.media_id AND m.account=r.account '
                           "WHERE r.media_id=? AND m.platform='youtube'", (media_id,)).fetchone()
    except sqlite3.OperationalError as exc:
        if 'no such table:' in str(exc):
            return result
        raise
    if row is None:
        return result
    row = dict(row)
    result.update({k: row.get(k) for k in ('status', 'attempt_at', 'ok_at', 'error', 'refresh_hours')})
    result['points'] = _points(row)
    result['period'] = {'start': row['period_start'], 'end': row['period_end']} if row.get('period_start') else None
    result['stale'] = bool(result['points'] and row.get('status') != 'ready')
    try:
        result['next_refresh_at'] = common.iso(common.parse(row['attempt_at']) + dt.timedelta(hours=row['refresh_hours']))
    except (ValueError, TypeError):
        pass
    return result
