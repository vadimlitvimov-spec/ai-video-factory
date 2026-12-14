"""Collect post metrics for the network; later they will teach the scriptwriter.

Owner 2026-10-11: collect and retain statistics now, interpretation comes later.
Owner 2026-10-12: pilot uses Facebook Login; Instagram Login stays available.
One real observation covers overdue checkpoints; age_hours is the actual age.
Unavailable metrics stay None. No posts or messages are sent. Stdlib only.
"""
import datetime as dt
import importlib
import math
import re
import urllib.error
import urllib.parse
import urllib.request
import json
from zoneinfo import ZoneInfo

from network import accounts, common, registry

CHECKPOINTS = (1, 24, 72, 168)
MAX_AGE_HOURS = 192
METRICS = ('views', 'likes', 'comments', 'saves', 'shares', 'reach', 'avg_view_percent')
IG_METRICS = ('views', 'reach', 'likes', 'comments', 'saved', 'shares', 'total_interactions')
YT_ANALYTICS_SCOPE = 'https://www.googleapis.com/auth/yt-analytics.readonly'


def _auth():
    # auth is supplied by the separate auth task.
    return importlib.import_module('network.auth')


def _request(url, params=None, *, access_token):
    """Only HTTP boundary; errors deliberately omit URLs, bodies and tokens."""
    query = urllib.parse.urlencode(params or {})
    request = urllib.request.Request(url + ('?' + query if query else ''), headers={
        'Authorization': 'Bearer ' + access_token, 'Accept': 'application/json',
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'API: HTTP {exc.code}') from None
    except (OSError, ValueError):
        raise RuntimeError('API: сеть или неверный JSON') from None
    if not isinstance(data, dict) or 'error' in data:
        raise RuntimeError('API: неверный ответ или отказ') from None
    return data


def _credentials(platform, account_id):
    auth = _auth()
    data = auth.token(platform, account_id)
    if not isinstance(data, dict):
        raise ValueError('нет токена')
    data = dict(data)
    if platform == 'youtube':
        data['access_token'] = auth.access_token(account_id)
    if not isinstance(data.get('access_token'), str) or not data['access_token']:
        raise ValueError('нет токена')
    return data


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(result) or result < 0:
        return None
    return int(result) if result.is_integer() else result


def _empty():
    return dict.fromkeys(METRICS)


def _instagram(publication, credentials):
    names = list(IG_METRICS)
    if publication['format'] == 'reels':
        names += ['ig_reels_avg_watch_time', 'ig_reels_video_view_total_time']
    elif publication['format'] != 'carousel':
        raise ValueError('неизвестный формат Instagram')
    api = str(credentials.get('api') or 'instagram').lower()
    host = 'graph.facebook.com' if api in ('facebook', 'facebook_login', 'graph.facebook.com') else 'graph.instagram.com'
    version = str(credentials.get('api_version') or
                  common.config().get('instagram_api_version', 'v25.0'))
    if not re.fullmatch(r'v\d+\.\d+', version):
        raise ValueError('неверная версия Instagram API')
    remote_id = urllib.parse.quote(str(publication['remote_id']), safe='')
    # Insights requires a User token, not the Page token used by other endpoints.
    # Keep organic metrics comparable across both login types.
    data = _request(f'https://{host}/{version}/{remote_id}/insights',
                    {'metric': ','.join(names)}, access_token=credentials['access_token'])
    if not isinstance(data.get('data'), list):
        raise ValueError('неверный ответ Instagram')
    metrics = _empty()
    for item in data['data']:
        name = item.get('name')
        values = item.get('values') or []
        value = (item.get('total_value') or {}).get('value')
        if value is None and values:
            value = values[-1].get('value')
        key = 'saves' if name == 'saved' else name
        if key in METRICS or name in names:
            metrics[key] = _number(value)
    metrics['raw'] = {'insights': {'data': data['data']}}  # Paging URLs may contain tokens.
    return metrics


def _analytics_allowed(credentials):
    scopes = credentials.get('scope', credentials.get('scopes'))
    if scopes is None:
        return True
    if isinstance(scopes, str):
        scopes = scopes.split()
    return bool(set(scopes) & {YT_ANALYTICS_SCOPE,
                              'https://www.googleapis.com/auth/yt-analytics-monetary.readonly'})


def _youtube_analytics(publications, credentials, now):
    pacific = ZoneInfo('America/Los_Angeles')
    start = min(common.parse(p['published_at']) for p in publications).astimezone(pacific).date()
    end = now.astimezone(pacific).date()
    params = {'ids': 'channel==MINE', 'startDate': start.isoformat(), 'endDate': end.isoformat(),
              'dimensions': 'video', 'filters': 'video==' + ','.join(dict.fromkeys(
                  str(p['remote_id']) for p in publications)),
              'metrics': 'averageViewPercentage,averageViewDuration,shares', 'maxResults': 50}
    data = _request('https://youtubeanalytics.googleapis.com/v2/reports', params,
                    access_token=credentials['access_token'])
    headers = data.get('columnHeaders')
    if not isinstance(headers, list):
        raise ValueError('неверный ответ YouTube Analytics')
    names = [h['name'] for h in headers]
    if 'video' not in names:
        raise ValueError('нет video в YouTube Analytics')
    result = {}
    for row in data.get('rows') or []:
        item = dict(zip(names, row))
        result[str(item['video'])] = (item, {'columnHeaders': headers, 'rows': [row],
                                           'startDate': params['startDate'], 'endDate': params['endDate']})
    return result


def sent_replies(publication_id, conn=None):
    """Read helper missing from registry: only successfully sent private replies."""
    own = conn is None
    conn = conn or registry.connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM replies WHERE publication_id=? AND status='sent'",
                           (publication_id,)).fetchone()
        return row['n']
    finally:
        if own:
            conn.close()


def _completed(publication_id, conn):
    done = set()
    for snapshot in registry.stats(publication_id, conn=conn):
        metrics = snapshot['metrics']
        if isinstance(metrics, dict) and isinstance(metrics.get('checkpoints'), list):
            done.update(mark for mark in metrics['checkpoints'] if mark in CHECKPOINTS)
        else:
            # Earlier snapshots have no explicit checkpoint metadata.
            age = _number(snapshot.get('age_hours'))
            if age is not None:
                done.update(mark for mark in CHECKPOINTS if mark <= age)
    return done


def _error(summary, publication, message):
    summary['errors'].append({'publication_id': publication['id'], 'account': publication['account'],
                              'platform': publication['platform'], 'error': message})


def _store(publication, metrics, due, age, now, summary):
    with registry.tx() as conn:
        due = [mark for mark in due if mark not in _completed(publication['id'], conn)]
        if not due:
            return
        metrics = {**metrics, 'word_comments': sent_replies(publication['id'], conn),
                   'checkpoints': due, 'observed_at': common.iso(now)}
        registry.add_stats(publication['id'], metrics, age, conn=conn)
    summary['snapshots'] += 1
    summary['checkpoints'] += len(due)


def _collect(now, summary):
    pending = []
    conn = registry.connect()
    try:
        for publication in registry.publications(states='published', conn=conn):
            try:
                published = common.parse(publication['published_at'])
                if published is None:
                    raise ValueError('нет времени публикации')
                age = (now - published).total_seconds() / 3600
                if age < 1 or age > MAX_AGE_HOURS:
                    continue
                done = _completed(publication['id'], conn)
                due = [mark for mark in CHECKPOINTS if age >= mark and mark not in done]
                if not due:
                    continue
                if not publication.get('remote_id'):
                    raise ValueError('нет id публикации')
                pending.append((publication, due, age))
            except (ValueError, TypeError):
                _error(summary, publication, 'Нет id или корректного времени публикации')
    finally:
        conn.close()
    summary['due_publications'] = len(pending)
    groups = {}
    for publication, due, age in pending:
        platform = publication['platform']
        if platform == 'youtube':
            groups.setdefault(publication['account'], []).append((publication, due, age))
        elif platform == 'instagram':
            try:
                credentials = _credentials(platform, publication['account'])
                metrics = _instagram(publication, credentials)
                _store(publication, metrics, due, age, now, summary)
            except Exception:
                _error(summary, publication, 'Не удалось получить статистику Instagram')
        else:
            _error(summary, publication, 'Неизвестная площадка')
    for account_id, entries in groups.items():
        try:
            credentials = _credentials('youtube', account_id)
        except Exception:
            for publication, _, _ in entries:
                _error(summary, publication, 'Нет доступа YouTube через auth')
            continue
        # Limit unique IDs, rather than rows, and never mix account credentials.
        by_id = {}
        for entry in entries:
            by_id.setdefault(str(entry[0]['remote_id']), []).append(entry)
        ids = list(by_id)
        for offset in range(0, len(ids), 50):
            batch_ids = ids[offset:offset + 50]
            batch = [entry for remote_id in batch_ids for entry in by_id[remote_id]]
            try:
                summary['youtube_requests'] += 1
                data = _request('https://www.googleapis.com/youtube/v3/videos',
                                {'part': 'statistics', 'id': ','.join(batch_ids)},
                                access_token=credentials['access_token'])
                if not isinstance(data.get('items'), list):
                    raise ValueError('неверный ответ YouTube')
                items = {str(item['id']): item for item in data['items']
                         if isinstance(item, dict) and item.get('id')}
            except Exception:
                for publication, _, _ in batch:
                    _error(summary, publication, 'Не удалось получить статистику YouTube')
                continue
            analytics, analytics_status = {}, 'нет разрешения'
            found = [p for p, _, _ in batch if str(p['remote_id']) in items]
            if found and _analytics_allowed(credentials):
                try:
                    summary['youtube_analytics_requests'] += 1
                    analytics = _youtube_analytics(found, credentials, now)
                    analytics_status = 'нет данных'
                except Exception:
                    analytics_status = 'запрос не удался'
                    summary['warnings'].append({'account': account_id,
                        'error': 'YouTube Analytics недоступен; основные метрики сохранены'})
            for publication, due, age in batch:
                try:
                    item = items.get(str(publication['remote_id']))
                    if item is None or not isinstance(item.get('statistics'), dict):
                        _error(summary, publication, 'YouTube не вернул видео или его статистику')
                        continue
                    metrics = _empty()
                    for source, target in (('viewCount', 'views'), ('likeCount', 'likes'),
                                           ('commentCount', 'comments')):
                        metrics[target] = _number(item['statistics'].get(source))
                    metrics['raw'] = {'statistics': item['statistics'],
                                      'analytics_status': analytics_status}
                    record = analytics.get(str(publication['remote_id']))
                    if record:
                        values, raw = record
                        metrics.update(avg_view_percent=_number(values.get('averageViewPercentage')),
                                       avg_watch_seconds=_number(values.get('averageViewDuration')),
                                       shares=_number(values.get('shares')))
                        metrics['raw'].update(analytics=raw, analytics_status='получено')
                    _store(publication, metrics, due, age, now, summary)
                except Exception:
                    _error(summary, publication, 'Не удалось сохранить статистику YouTube')
    return summary


def collect(now=None) -> dict:
    now = common.parse(now) if now is not None else common.now()
    summary = {'at': common.iso(now), 'due_publications': 0, 'snapshots': 0, 'checkpoints': 0,
               'youtube_requests': 0, 'youtube_analytics_requests': 0, 'errors': [], 'warnings': []}
    if common.dry_run():
        return {**summary, 'dry_run': True}
    with common.lock('stats') as acquired:
        if not acquired:
            return {**summary, 'locked': True}
        return _collect(now, summary)


def _post_label(publication, value):
    label = f"{publication['platform']}:{publication['format']} #{publication['id']} ({value:g})"
    link = str(publication.get('permalink') or '').replace('|', '%7C').replace('\n', '')
    return f'[{label}]({link})' if link else label


def report(days=7) -> str:
    """Latest recorded lifetime metrics of posts published in the rolling window."""
    days = int(days)
    if days < 1:
        raise ValueError('days должен быть больше 0')
    now = common.now()
    since = common.iso(now - dt.timedelta(days=days))
    grouped = {}
    conn = registry.connect()
    try:
        for publication in registry.publications(states='published', published_since=since, conn=conn):
            try:
                published = common.parse(publication['published_at'])
                if published is None or published > now:
                    continue
            except (ValueError, TypeError):
                continue
            snapshots = registry.stats(publication['id'], conn=conn)
            grouped.setdefault(publication['account'], []).append(
                (publication, snapshots[-1]['metrics'] if snapshots else {}))
    finally:
        conn.close()
    if not grouped:
        return f'Статистика за {days} дн.: опубликованных постов нет.'
    titles = {card['id']: card.get('title') or card['id'] for card in accounts.load()}
    lines = [f'Статистика за {days} дн. (последние снимки, возраст постов различается).',
             '| Аккаунт | Метрика | Лучший пост | Худший пост |',
             '| --- | --- | --- | --- |']
    for account_id, posts in sorted(grouped.items()):
        title = str(titles.get(account_id, account_id)).replace('|', '/').replace('\n', ' ')
        for metric, caption in (('views', 'Просмотры'), ('saves', 'Сохранения')):
            ranked = [(p, _number(m.get(metric))) for p, m in posts if isinstance(m, dict)]
            ranked = [(p, n) for p, n in ranked if n is not None]
            if ranked:
                best = max(ranked, key=lambda x: (x[1], -x[0]['id']))
                worst = min(ranked, key=lambda x: (x[1], x[0]['id']))
                high, low = _post_label(*best), _post_label(*worst)
            else:
                high = low = 'нет данных'
            lines.append(f'| {title} | {caption} | {high} | {low} |')
    return '\n'.join(lines)


def main(argv) -> int:
    args = list(argv or [])
    if not args:
        result = collect()
        return common.say(result, 1 if result['errors'] else 0)
    if args == ['report']:
        return common.say({'report': report()})
    return common.say({'error': 'Использование: net stats | net stats report'}, 2)
