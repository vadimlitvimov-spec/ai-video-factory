"""YouTube channel statistics, including uploads made outside the factory.

Only read requests to YouTube. Standard OAuth refresh is delegated to auth; this
module never publishes, edits, deletes, or changes account/publishing state.
The existing channel_* tables are shared, with platform='youtube' and yt: IDs.
"""
import datetime as dt
import importlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

from network import accounts, channel_stats, common, registry, youtube_retention

API = 'https://www.googleapis.com/youtube/v3/'
ANALYTICS = 'https://youtubeanalytics.googleapis.com/v2/reports'
PACIFIC = ZoneInfo('America/Los_Angeles')
CHANNEL_ID = re.compile(r'UC[A-Za-z0-9_-]{22}')
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
MAX_MEDIA = 500
HISTORY_DAYS = 90
ANALYTICS_SCOPE = 'https://www.googleapis.com/auth/yt-analytics.readonly'
THUMB_MAX = 4 * 1024 * 1024
METRICS = {
    'views': 'views', 'engagedViews': 'engaged_views', 'likes': 'likes', 'comments': 'comments', 'shares': 'shares',
    'estimatedMinutesWatched': 'watch_minutes', 'subscribersGained': 'subscribers_gained',
    'subscribersLost': 'subscribers_lost', 'averageViewDuration': 'avg_watch_seconds',
    'averageViewPercentage': 'avg_view_percent',
}
# Owner 19.10 «почини три недочёта»: the timer runs every 15 min, but a video is re-read on Instagram's schedule
# (channel_stats._due: fresh every run, older ones rarer), the whole uploads list (new >50, deletions) hourly,
# the channel's days hourly; every Data API unit is charged to the factory's YouTube quota, keeping a reserve
# for publishing and comment replies.
FULL_SCAN_MIN = 55
DAYS_EVERY_MIN = 55
STATS_RESERVE = 2000
# Owner 19.10 «добавь источники просмотров, страны, подписчики/нет, устройства, возраст/пол»: channel audience
# for the last 28 days and all time, every 6 h (Analytics updates once a day).
AUDIENCE_HOURS = 6
AUDIENCE = (('traffic', 'insightTrafficSourceType', None), ('country', 'country', '-views'),
            ('subscribed', 'subscribedStatus', None), ('device', 'deviceType', None),
            ('content_type', 'creatorContentType', None))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(url, params, access):
    if url != ANALYTICS and not url.startswith(API):
        raise ValueError('Unsupported API')
    request = urllib.request.Request(url + '?' + urllib.parse.urlencode(params), headers={
        'Authorization': 'Bearer ' + access, 'Accept': 'application/json'})
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'YouTube API: HTTP {exc.code}') from None
    except (OSError, ValueError):
        raise RuntimeError('YouTube API: ошибка сети или ответа') from None
    if not isinstance(result, dict) or 'error' in result:
        raise RuntimeError('YouTube API: неверный ответ')
    return result


def safe_image(value):
    """Only Google's image CDNs; no arbitrary URL from stored metadata."""
    try:
        url = urllib.parse.urlsplit(str(value or ''))
        return str(value) if url.scheme == 'https' and url.hostname in (
            'i.ytimg.com', 'yt3.ggpht.com', 'yt3.googleusercontent.com') and not url.username and not url.password else None
    except ValueError:
        return None


def _image(snippet):
    thumbnails = snippet.get('thumbnails') or {}
    for size in ('medium', 'high', 'default'):
        found = safe_image((thumbnails.get(size) or {}).get('url'))
        if found:
            return found
    return None


def _download_image(url):
    if not safe_image(url):
        return None
    try:
        # Images need no credentials. Redirects are disabled to keep the host allowlist effective.
        with urllib.request.build_opener(_NoRedirect()).open(url, timeout=15) as response:
            if response.headers.get_content_type() not in ('image/jpeg', 'image/jpg'):
                return None
            data = response.read(THUMB_MAX + 1)
            return data if 0 < len(data) <= THUMB_MAX and data.startswith(b'\xff\xd8') else None
    except (OSError, ValueError):
        return None


def _cache_thumb(name, url, refresh=False):
    if not re.fullmatch(r'yt-(?:[A-Za-z0-9_-]{11}|profile-[a-z0-9][a-z0-9-]{1,31})\.jpg', name) or not safe_image(url):
        return None
    folder = channel_stats.thumbs_dir()
    target = folder / name
    if target.is_file() and (not refresh or common.now().timestamp() - target.stat().st_mtime < 86400):
        return name
    data = _download_image(url)
    if not data:
        return name if target.is_file() else None
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f'.{name}.{os.getpid()}.partial'
    try:
        temp.write_bytes(data)
        os.chmod(temp, 0o644)
        os.replace(temp, target)
    finally:
        if temp.exists():
            temp.unlink()
    return name


def _duration(value):
    match = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?', str(value or ''))
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (float(v or 0) for v in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _report(data, dimension, single_id=None):
    headers = data.get('columnHeaders')
    if not isinstance(headers, list):
        raise RuntimeError('YouTube Analytics: нет структуры отчёта')
    names = [h.get('name') for h in headers if isinstance(h, dict)]
    if dimension is not None and dimension not in names:
        raise RuntimeError('YouTube Analytics: неверная структура отчёта')
    result = {}
    for values in data.get('rows') or []:
        if not isinstance(values, list) or len(values) != len(names):
            continue
        row = dict(zip(names, values))
        key = str(row[dimension]) if dimension else single_id
        result[key] = {target: channel_stats._number(row.get(source)) for source, target in METRICS.items()}
    return result


def _set_state(conn, account, **fields):
    row = {'account': account, 'platform': 'youtube', 'updated_at': common.iso(), **fields}
    cols = list(row)
    conn.execute(f'INSERT INTO channel_state({",".join(cols)}) VALUES({",".join("?" * len(cols))}) '
                 'ON CONFLICT(account, platform) DO UPDATE SET ' + ','.join(
                     f'{c}=excluded.{c}' for c in cols if c not in ('account', 'platform')),
                 [channel_stats._dump(row[c]) if c in channel_stats.JSON_COLUMNS else row[c] for c in cols])


def _credentials(account_id):
    try:
        auth = importlib.import_module('network.auth')
        saved = auth.token('youtube', account_id) or {}
        access = auth.access_token(account_id)
        if not isinstance(access, str) or not access:
            raise ValueError()
        scopes = saved.get('scope', saved.get('scopes'))
        if isinstance(scopes, str):
            scopes = scopes.split()
        allowed = scopes is None or ANALYTICS_SCOPE in scopes
        return access, allowed
    except Exception:
        raise RuntimeError('Не удалось получить доступ к YouTube. Проверьте подключение канала.') from None


def _charge(cost=1):
    """One Data API call against the shared daily quota (platforms/youtube.py), never eating the reserve."""
    from network.platforms import youtube
    limit = int((common.config().get('youtube_quota') or {}).get('daily_units', youtube.DAILY_UNITS))
    reserve = min(STATS_RESERVE, limit // 5)
    message = ('Квота YouTube на сегодня почти исчерпана — статистика ждёт полуночи по тихоокеанскому времени, '
               'остаток оставлен публикации и ответам.')
    try:
        state = youtube._quota('general')
        if int(state.get('general', 0)) + cost > limit - reserve:
            raise RuntimeError(message)
        youtube._quota('general', cost, charge=True)
    except youtube._Failure:
        raise RuntimeError(message) from None


def _since(conn, key, now, minutes):
    """True when the kv stamp is older than `minutes` (or missing)."""
    at = registry.kv_get(key, None, conn=conn)
    try:
        return not at or (now - common.parse(at)).total_seconds() >= minutes * 60
    except (TypeError, ValueError):
        return True


def _breakdown(data, dimensions, metric):
    headers = data.get('columnHeaders')
    names = [h.get('name') for h in headers if isinstance(h, dict)] if isinstance(headers, list) else []
    if not all(d in names for d in dimensions) or metric not in names:
        raise RuntimeError('YouTube Analytics: неверная структура отчёта')
    rows = []
    for values in data.get('rows') or []:
        if isinstance(values, list) and len(values) == len(names):
            row = dict(zip(names, values))
            number = channel_stats._number(row.get(metric))
            if number is not None and all(str(row.get(d) or '') for d in dimensions):
                rows.append(([str(row[d]) for d in dimensions], number))
    return rows


def _owned_since(config):
    """The card's youtube.since as a date (owner 26.10: a channel's life before its heroine is not hers), or None."""
    try:
        return dt.date.fromisoformat(str(config.get('since') or ''))
    except ValueError:
        return None


def video_scope_since(card):
    """Alisa uses a former channel. Only uploads from her configured start belong to her."""
    if card.get('id') == 'miss':
        since = _owned_since((card.get('platforms') or {}).get('youtube') or {})
        return since.isoformat() if since else None


def _owned_ids(known, items, since):
    published = {vid: row.get('published_at') for vid, row in known.items()}
    published.update({v['id']: (v.get('snippet') or {}).get('publishedAt') for v in items})
    return sorted(vid for vid, at in published.items() if at and common.msk_date(at) >= since)


def _owned_day_views(get, videos, start, end):
    counts = {}
    for offset in range(0, len(videos), 500):
        data = get('analytics', ids='channel==MINE', startDate=start, endDate=end,
                   filters='video==' + ','.join(videos[offset:offset + 500]), dimensions='day', metrics='views')
        for (day,), value in _breakdown(data, ['day'], 'views'):
            counts[day] = counts.get(day, 0) + value
    return counts


def _audience(get, today, since=None, videos=None):
    """{'28'|'all': {start, end, traffic, country, subscribed, device, content_type: {value: views},
    age, gender: {value: % of viewers}, errors: {report: text}}}; one failed report never drops the others.
    since — no window starts before it."""
    result = {}
    for period, start in (('28', today - dt.timedelta(days=27)), ('all', dt.date.fromisoformat(youtube_retention.START_DATE))):
        if since and since > start:
            start = min(since, today)
        block = {'start': start.isoformat(), 'end': today.isoformat(), 'errors': {}}
        base = {'ids': 'channel==MINE', 'startDate': start.isoformat(), 'endDate': today.isoformat()}
        if videos is not None:
            if not videos or len(videos) > 500:
                raise RuntimeError('Нет доступного отчёта по выбранным роликам.')
            base['filters'] = 'video==' + ','.join(videos)
            block['video_since'] = since.isoformat()
        for name, dimension, sort in AUDIENCE:
            params = {**base, 'dimensions': dimension, 'metrics': 'views'}
            if sort:
                params.update(sort=sort, maxResults=50)
            try:
                block[name] = {key[0]: value for key, value in _breakdown(get('analytics', **params), [dimension], 'views')}
            except RuntimeError as exc:
                block['errors'][name] = str(exc)
        try:
            age, gender = {}, {}
            for (group, sex), share in _breakdown(get('analytics', **base, dimensions='ageGroup,gender',
                                                      metrics='viewerPercentage'), ['ageGroup', 'gender'], 'viewerPercentage'):
                age[group] = round(age.get(group, 0) + share, 1)
                gender[sex] = round(gender.get(sex, 0) + share, 1)
            block.update(age=age, gender=gender)
        except RuntimeError as exc:
            block['errors']['age_gender'] = str(exc)
        result[period] = block
    return result


def collect_account(card, now=None):
    """Collect this YouTube channel only. Never invokes Instagram collection."""
    now = common.parse(now) if now is not None else common.now()
    stamp = common.iso(now)
    account = card['id']
    config = (card.get('platforms') or {}).get('youtube') or {}
    summary = {'account': account, 'platform': 'youtube', 'ok': False, 'calls': 0}
    if common.dry_run():
        return {**summary, 'dry_run': True}
    if not config.get('enabled'):
        return {**summary, 'disabled': True}
    if not common.ID.fullmatch(str(account)):
        return {**summary, 'error': 'Некорректная карточка аккаунта.'}
    conn = channel_stats.connect()
    try:
        youtube_retention.ensure_schema(conn)
        try:
            expected = str(config.get('channel_id') or '')
            if not CHANNEL_ID.fullmatch(expected):
                raise RuntimeError('В карточке не указан корректный канал YouTube.')
            access, analytics_allowed = _credentials(account)

            def get(path, **params):
                if path != 'analytics':
                    _charge(1)
                summary['calls'] += 1
                return _request(ANALYTICS if path == 'analytics' else API + path, params, access)

            state = conn.execute("SELECT * FROM channel_state WHERE account=? AND platform='youtube'", (account,)).fetchone()
            state = channel_stats._decode(dict(state)) if state else {}
            previous = state.get('profile') if isinstance(state.get('profile'), dict) else {}
            known = {row['media_id'][3:]: dict(row) for row in conn.execute(
                "SELECT media_id,published_at,metrics_at,deleted_at FROM channel_media WHERE account=? AND platform='youtube'",
                (account,)).fetchall()}

            channels = get('channels', part='snippet,statistics,contentDetails', mine='true', maxResults=50)
            channel = next((item for item in channels.get('items', []) if item.get('id') == expected), None)
            if channel is None:
                raise RuntimeError('Канал доступа YouTube не совпадает с каналом в карточке.')
            snippet = channel.get('snippet') or {}
            statistics = channel.get('statistics') or {}
            playlist = ((channel.get('contentDetails') or {}).get('relatedPlaylists') or {}).get('uploads')
            if not playlist:
                raise RuntimeError('YouTube не вернул список загрузок канала.')

            # The newest page every run (new uploads), the whole list hourly (older ones, deletions).
            full = _since(conn, f'channels:yt_full_at:{account}', now, FULL_SCAN_MIN)
            ids, seen, page, complete = [], set(), None, False
            for _ in range((MAX_MEDIA + 49) // 50 if full else 1):
                params = {'part': 'contentDetails', 'playlistId': playlist, 'maxResults': 50}
                if page:
                    params['pageToken'] = page
                listing = get('playlistItems', **params)
                for item in listing.get('items') or []:
                    video = str((item.get('contentDetails') or {}).get('videoId') or '')
                    if VIDEO_ID.fullmatch(video) and video not in seen:
                        ids.append(video)
                        seen.add(video)
                page = listing.get('nextPageToken')
                if not page:
                    complete = True
                    break

            local = now.astimezone(common.MSK)
            midnight = local.hour == 0 and local.minute == 0
            cutoff = _owned_since(config)

            def due(video):
                row = known.get(video)
                if not row or row.get('deleted_at') or not row.get('published_at'):
                    return True
                try:
                    if midnight and (not cutoff or common.msk_date(row['published_at']) >= cutoff.isoformat()):
                        return True
                    return channel_stats._due(common.parse(row['published_at']), row.get('metrics_at'), now)
                except (TypeError, ValueError):
                    return True

            alive = [v for v, row in known.items() if not row.get('deleted_at')]
            wanted = [v for v in ids if due(v)] + [v for v in alive if v not in seen and due(v)]
            if full and complete:
                # Gone from the full list → ask videos.list; only a video it no longer returns counts as deleted.
                wanted += [v for v in alive if v not in seen and v not in wanted]
            items, returned = [], set()
            for offset in range(0, len(wanted), 50):
                data = get('videos', part='snippet,statistics,contentDetails,status', id=','.join(wanted[offset:offset + 50]))
                for item in data.get('items') or []:
                    video = str(item.get('id') or '')
                    if VIDEO_ID.fullmatch(video):
                        returned.add(video)
                        if (item.get('snippet') or {}).get('channelId') == expected:
                            items.append(item)
            deleted = [v for v in wanted if v in known and not known[v].get('deleted_at') and v not in returned]

            today = now.astimezone(PACIFIC).date()
            start = today - dt.timedelta(days=HISTORY_DAYS - 1)
            daily, video_analytics, video_analytics_status = {}, {}, {}
            analytics_status = previous.get('analytics_status') or 'unavailable'
            analytics_error = previous.get('analytics_error')
            available_through = previous.get('available_through')
            video_analytics_error = None
            audience, audience_error = None, None
            # «Обновить» on «Статистика» (owner 19.11): the channel's days too, when older than 5 min
            days_due = _since(conn, f'channels:yt_days_at:{account}', now,
                              channel_stats.NOW_GAP_MIN if channel_stats._now_run else DAYS_EVERY_MIN)
            owned = _owned_since(config)
            scope = video_scope_since(card)
            videos = _owned_ids(known, items, scope) if scope else None
            scoped_report = previous.get('video_views_report') or {}
            if scope and scoped_report.get('since') != scope:
                days_due = True
                scoped_report = {}
            try:
                audience_due = (not state.get('demographics_at')
                                or now - common.parse(state['demographics_at']) >= dt.timedelta(hours=AUDIENCE_HOURS)
                                # a stored audience from before the channel became the heroine's is redone at once
                                or bool(owned and any(isinstance(b, dict) and str(b.get('start') or '') < owned.isoformat()
                                                      for b in (state.get('demographics') or {}).values())))
            except (TypeError, ValueError):
                audience_due = True
            if scope and (state.get('demographics') or {}).get('all', {}).get('video_since') != scope:
                audience_due = True
            if analytics_allowed:
                if days_due:
                    try:
                        daily = _report(get('analytics', ids='channel==MINE', startDate=start.isoformat(),
                                            endDate=today.isoformat(), dimensions='day', metrics=','.join(METRICS)), 'day')
                        daily = {day: metrics for day, metrics in daily.items()
                                 if re.fullmatch(r'\d{4}-\d{2}-\d{2}', day) and start.isoformat() <= day <= today.isoformat()}
                        analytics_status, analytics_error = ('ready' if daily else 'empty'), None
                        available_through = max(daily) if daily else None
                        if scope:
                            counts = _owned_day_views(get, videos, max(scope, start.isoformat()), today.isoformat())
                            scoped_report = {'since': scope, 'days': counts}
                    except RuntimeError as exc:
                        analytics_error = str(exc)
                if audience_due:
                    try:
                        audience = _audience(get, today, owned, videos) if scope else _audience(get, today, owned)
                    except RuntimeError as exc:
                        audience_error = str(exc)
                # Per-video analytics are lifetime totals, separate from the 90-day channel report.
                for offset in range(0, len(items), 50):
                    batch = items[offset:offset + 50]
                    try:
                        params = {'ids': 'channel==MINE', 'startDate': '2009-01-01', 'endDate': today.isoformat(),
                                  'filters': 'video==' + ','.join(v['id'] for v in batch), 'metrics': ','.join(METRICS)}
                        if len(batch) > 1:
                            params.update(dimensions='video', maxResults=50)
                        report = _report(get('analytics', **params),
                            'video' if len(batch) > 1 else None, batch[0]['id'] if len(batch) == 1 else None)
                        video_analytics.update(report)
                        video_analytics_status.update({item['id']: 'ready' if item['id'] in report else 'empty' for item in batch})
                    except RuntimeError as exc:
                        video_analytics_error = str(exc)
                        break
            else:
                analytics_status, analytics_error = 'unavailable', 'Нет разрешения на YouTube Analytics.'

            # Retention keeps its own schedule over every live video, not only the ones re-read this run.
            fresh = {item['id']: item for item in items}
            retention_items = [fresh.get(v) or {'id': v, 'snippet': {'publishedAt': row.get('published_at')}}
                               for v, row in known.items() if not row.get('deleted_at') and v not in deleted]
            retention_items += [item for item in items if item['id'] not in known]
            retention_rows = youtube_retention.collect(conn, get, account, retention_items, now, today, analytics_allowed)

            hidden = bool(statistics.get('hiddenSubscriberCount'))
            profile = {
                'channel_id': expected, 'handle': snippet.get('customUrl') or config.get('handle'),
                'name': snippet.get('title'), 'picture': _cache_thumb(f'yt-profile-{account}.jpg', _image(snippet), refresh=True),
                'subscribers': None if hidden else channel_stats._number(statistics.get('subscriberCount')),
                'hidden_subscribers': hidden, 'posts': channel_stats._number(statistics.get('videoCount')),
                'views': channel_stats._number(statistics.get('viewCount')),
                'uploads_complete': (complete if full else previous.get('uploads_complete')),
                'uploads_limit': MAX_MEDIA, 'uploads_returned': (len(ids) if full else previous.get('uploads_returned')),
                'analytics_status': analytics_status, 'analytics_error': analytics_error,
                'video_analytics_error': video_analytics_error, 'audience_error': audience_error,
                'available_through': available_through,
                'timezone': 'America/Los_Angeles',
            }
            if scope:
                profile['video_views_report'] = scoped_report
            # Fetch thumbnails before taking the SQLite write lock.
            thumbnails = {item['id']: _cache_thumb('yt-' + item['id'] + '.jpg', _image(item.get('snippet') or {}), refresh=True) for item in items}
            with registry.tx(conn):
                youtube_retention.save(conn, retention_rows)
                fields = {'profile': profile, 'ok_at': stamp, 'error': None, 'error_at': None}
                if audience is not None:
                    fields.update(demographics=audience, demographics_at=stamp)
                _set_state(conn, account, **fields)
                if full:
                    registry.kv_set(f'channels:yt_full_at:{account}', stamp, conn=conn)
                if days_due and analytics_allowed and not analytics_error:
                    registry.kv_set(f'channels:yt_days_at:{account}', stamp, conn=conn)
                snapshot = {'followers': profile['subscribers'], 'posts': profile['posts'], 'views': profile['views']}
                conn.execute('INSERT OR REPLACE INTO channel_snapshots(account,platform,at,metrics) VALUES(?,?,?,?)',
                             (account, 'youtube', stamp, channel_stats._dump(snapshot)))
                for day, metrics in daily.items():
                    conn.execute('INSERT OR REPLACE INTO channel_days(account,platform,day,metrics,final,updated_at) VALUES(?,?,?,?,?,?)',
                                 (account, 'youtube', day, channel_stats._dump(metrics), 0, stamp))
                for video in deleted:
                    conn.execute('UPDATE channel_media SET deleted_at=?, updated_at=? WHERE media_id=? AND deleted_at IS NULL',
                                 (stamp, stamp, 'yt:' + video))
                pubs = {str(row['remote_id']): row['id'] for row in conn.execute(
                    "SELECT p.id,p.remote_id FROM publications p JOIN releases r ON r.id=p.release_id "
                    "WHERE r.account=? AND p.platform='youtube'", (account,)).fetchall()}
                for item in items:
                    remote_id = item['id']
                    media_id = 'yt:' + remote_id
                    snip, stats = item.get('snippet') or {}, item.get('statistics') or {}
                    fresh_counts = {target: channel_stats._number(stats.get(source)) for source, target in
                                    (('viewCount', 'views'), ('likeCount', 'likes'), ('commentCount', 'comments'))}
                    existing = conn.execute('SELECT account,platform,metrics FROM channel_media WHERE media_id=?', (media_id,)).fetchone()
                    if existing and (existing['account'] != account or existing['platform'] != 'youtube'):
                        continue
                    old_metrics = channel_stats._decode(dict(existing)).get('metrics') if existing else {}
                    metrics = dict(old_metrics or {})
                    privacy = (item.get('status') or {}).get('privacyStatus')
                    metrics['_privacy_status'] = privacy if privacy in ('public', 'unlisted', 'private') else None
                    metrics.update({k: v for k, v in fresh_counts.items() if v is not None})
                    # Data API lifetime counts are fresher; don't replace them with delayed Analytics totals.
                    metrics.update({k: v for k, v in video_analytics.get(remote_id, {}).items()
                                    if k not in ('views', 'likes', 'comments')})
                    if remote_id in video_analytics:
                        # Engagement uses one Analytics report, not fresher Data
                        # API counts mixed with delayed Analytics shares.
                        report = video_analytics[remote_id]
                        for key in ('views', 'likes', 'comments', 'shares'):
                            metrics['analytics_' + key] = report.get(key)
                        interactions = [report.get(key) for key in ('likes', 'comments', 'shares')]
                        engagements = sum(interactions) if all(v is not None for v in interactions) else None
                        views = report.get('views')
                        metrics['engagements'] = engagements
                        metrics['engagement_rate_percent'] = (round(engagements / views * 100, 4)
                            if engagements is not None and views is not None and views > 0 else None)
                        metrics['_analytics_at'] = stamp
                        metrics['_analytics_start'] = youtube_retention.START_DATE
                        metrics['_analytics_end'] = today.isoformat()
                    metrics['_analytics_status'] = video_analytics_status.get(remote_id,
                        'error' if video_analytics_error else 'empty' if analytics_allowed else 'unavailable')
                    if any(v is not None for v in fresh_counts.values()):
                        metrics['_data_at'] = stamp
                    duration = _duration((item.get('contentDetails') or {}).get('duration'))
                    published = snip.get('publishedAt')
                    row = {'account': account, 'platform': 'youtube', 'media_type': 'VIDEO', 'product': 'VIDEO',
                           'permalink': 'https://www.youtube.com/watch?v=' + remote_id,
                           'caption': str(snip.get('title') or '')[:2200], 'published_at': published,
                           'thumb': thumbnails.get(remote_id), 'publication_id': pubs.get(remote_id),
                           'likes': metrics.get('likes'), 'comments': metrics.get('comments'),
                           'metrics': channel_stats._dump(metrics), 'metrics_at': stamp, 'duration': duration,
                           'deleted_at': None, 'updated_at': stamp}
                    if existing:
                        conn.execute('UPDATE channel_media SET ' + ','.join(c + '=?' for c in row) + ' WHERE media_id=?',
                                     list(row.values()) + [media_id])
                    else:
                        row.update(media_id=media_id, first_seen=stamp)
                        conn.execute('INSERT INTO channel_media(' + ','.join(row) + ') VALUES(' + ','.join('?' * len(row)) + ')', list(row.values()))
                    try:
                        age = round((now - common.parse(published)).total_seconds() / 3600, 2) if published else None
                    except (ValueError, TypeError):
                        age = None
                    # Owner 20.11: a short uploaded ahead (private, scheduled) carries publishedAt = upload time until
                    # it goes public; the «since publication» counter starts at the real publication, not the upload.
                    if fresh_counts.get('views') is not None and privacy != 'private':
                        conn.execute('INSERT OR REPLACE INTO channel_media_snapshots(media_id,at,age_hours,metrics) VALUES(?,?,?,?)',
                                     (media_id, stamp, age, channel_stats._dump(metrics)))
            return {**summary, 'ok': True, 'media': len(items), 'deleted': len(deleted), 'full_scan': full,
                    'complete': profile['uploads_complete'], 'days': len(daily), 'analytics_status': analytics_status,
                    'audience': audience is not None}
        except Exception as exc:
            # Auth/transport exception text can contain credentials. Only our fixed errors are exposed.
            message = str(exc) if isinstance(exc, RuntimeError) else 'Не удалось собрать статистику YouTube.'
            with registry.tx(conn):
                _set_state(conn, account, error=message, error_at=stamp)
            return {**summary, 'error': message}
    finally:
        conn.close()


def collect(now=None):
    """Manual YouTube-only read collection; shares the normal channel collector lock."""
    result = {'at': common.iso(), 'accounts': []}
    if common.dry_run():
        return {**result, 'dry_run': True}
    with common.lock('channels') as acquired:
        if not acquired:
            return {**result, 'locked': True}
        for card in accounts.load():
            if isinstance(card, dict) and common.ID.fullmatch(str(card.get('id') or '')) and card.get('status') != 'paused' and ((card.get('platforms') or {}).get('youtube') or {}).get('enabled'):
                result['accounts'].append(collect_account(card, now))
    return result
