"""Account statistics for the panel's «Статистика» page (owner 2026-10-19: «отдельное окно статистика … по каждому
аккаунту … со всеми параметрами»).

`net channels` every 15 min (net-channels.timer; was hourly until 19.10), for every card with Instagram enabled:
- profile: followers, follows, posts — one snapshot per run (the follower curve);
- account insights per Moscow day: reach, views, accounts engaged, interactions, likes, comments, saves, shares,
  replies, profile visits, link taps (today every run, the last 3 days until settled, up to 28 days back in a few runs);
- every post on the account, the network's and hand-made ones: lifetime insights on a cadence by age, likes and
  comments from the list, the comment-DM funnel (config dm_stats_file) and a thumbnail in state/thumbs;
- audience (age, gender, cities, countries) once a day — Instagram gives it only from 100 followers.
A registry publication whose post is gone from a fully read list becomes skipped «Пост удалён в Instagram».
Only GET requests to Instagram; rows live in registry.sqlite (own tables, made here), the panel reads them mode=ro.
Stdlib only.
"""
import datetime as dt
import importlib
import json
import math
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from network import accounts, common, registry

SCHEMA = '''
CREATE TABLE IF NOT EXISTS channel_state(
  account TEXT NOT NULL, platform TEXT NOT NULL, profile TEXT, demographics TEXT, demographics_at TEXT,
  ok_at TEXT, error TEXT, error_at TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(account, platform));
CREATE TABLE IF NOT EXISTS channel_snapshots(
  account TEXT NOT NULL, platform TEXT NOT NULL, at TEXT NOT NULL, metrics TEXT NOT NULL,
  PRIMARY KEY(account, platform, at));
CREATE TABLE IF NOT EXISTS channel_days(
  account TEXT NOT NULL, platform TEXT NOT NULL, day TEXT NOT NULL, metrics TEXT NOT NULL,
  final INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL, PRIMARY KEY(account, platform, day));
CREATE TABLE IF NOT EXISTS channel_media(
  media_id TEXT PRIMARY KEY, account TEXT NOT NULL, platform TEXT NOT NULL, media_type TEXT, product TEXT,
  permalink TEXT, caption TEXT, published_at TEXT, thumb TEXT, publication_id INTEGER, likes INTEGER,
  comments INTEGER, metrics TEXT, metrics_at TEXT, funnel TEXT, deleted_at TEXT, first_seen TEXT NOT NULL,
  updated_at TEXT NOT NULL, duration REAL);
CREATE INDEX IF NOT EXISTS channel_media_account ON channel_media(account, platform, published_at);
CREATE TABLE IF NOT EXISTS channel_media_snapshots(
  media_id TEXT NOT NULL, at TEXT NOT NULL, age_hours REAL, metrics TEXT NOT NULL, PRIMARY KEY(media_id, at));
'''
JSON_COLUMNS = {'profile', 'demographics', 'metrics', 'funnel'}

PROFILE_FIELDS = 'username,name,profile_picture_url,followers_count,follows_count,media_count'
MEDIA_FIELDS = ('id,media_type,media_product_type,permalink,timestamp,caption,like_count,comments_count,'
                'thumbnail_url,media_url,children{media_type,media_url,thumbnail_url}')
# 19.10 probe on v25.0: FEED (photos, carousels) and REELS accept these; «reposts» is refused for both.
MEDIA_METRICS = {
    'FEED': ('views', 'reach', 'likes', 'comments', 'saved', 'shares', 'total_interactions', 'follows',
             'profile_visits', 'profile_activity'),
    'REELS': ('views', 'reach', 'likes', 'comments', 'saved', 'shares', 'total_interactions',
              'ig_reels_avg_watch_time', 'ig_reels_video_view_total_time', 'reels_skip_rate'),
}
# reels_skip_rate: % of plays stopped within the first 3 s. The API has no retention curve and no duration field —
# the duration comes from ffprobe on the post's video (owner 19.10: «досмотр … 8,8 с / 45 %»).
RENAME = {'saved': 'saves', 'ig_reels_avg_watch_time': 'avg_watch_ms',
          'ig_reels_video_view_total_time': 'watch_total_ms', 'reels_skip_rate': 'skip_rate'}
DAY_METRICS = ('reach', 'views', 'accounts_engaged', 'total_interactions', 'likes', 'comments', 'saves', 'shares',
               'replies', 'profile_views', 'profile_links_taps', 'website_clicks')
DEMOGRAPHICS = ('age', 'gender', 'city', 'country')
FUNNEL = ('keyword', 'post_url', 'comments', 'dm_words', 'dm_sent', 'public_replies', 'tapped', 'asked_follow',
          'reminded', 'got_links', 'bot_link', 'bot_started', 'bot_delivered', 'clicked', 'clicks')
MAX_MEDIA = 500
MAX_INSIGHTS = 60          # media insight calls per account and run
MAX_DURATIONS = 20         # ffprobe calls per account and run (once per video, ~1–2 s each)
DAYS_EVERY_MIN = 55        # the timer runs every 15 min; account days are asked about once an hour
# Owner 19.11 «нажимаю на неё но он не обновляется цифры те же самые»: «Обновить» on the panel's «Статистика»
# ran this same collection, and the cadence (_due, DAYS_EVERY_MIN) skipped nearly every post — one over 6 h old
# is re-read hourly, a week-old one every 6 h. /usr/local/sbin/vf-stats-refresh makes NOW_FILE for its run:
# then every post and the account days whose numbers are older than NOW_GAP_MIN are read again.
NOW_FILE = '/run/net-channels-now'
NOW_GAP_MIN = 5
NOW_FILE_MAX_AGE = 20 * 60  # seconds: a file left behind by a killed run stops counting
_now_run = False
SETTLE_DAYS = 3            # Instagram keeps adjusting the last days; refetch them until then
BACKFILL_DAYS = 28
BACKFILL_PER_RUN = 7
DELETED_GRACE_HOURS = 2
THUMB_HOSTS = ('.cdninstagram.com', '.fbcdn.net')
THUMB_MAX = 4 * 1024 * 1024
MEDIA_ID = re.compile(r'\d{1,30}')


class ApiError(Exception):
    def __init__(self, code, message, status=0):
        super().__init__(message)
        self.code, self.status = code, status


def _auth():
    return importlib.import_module('network.auth')


def _clean(message):
    return re.sub(r'[A-Za-z0-9_\-]{60,}', '…', str(message or '')).strip()[:300]


def _get(url, params, token):
    """The only HTTP boundary to the API: Bearer header, so neither URLs nor errors carry the token."""
    query = urllib.parse.urlencode(params or {})
    request = urllib.request.Request(url + ('?' + query if query else ''), headers={
        'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b'{}').get('error') or {}
        except (ValueError, AttributeError):
            body = {}
        raise ApiError(body.get('code'), _clean(body.get('message')) or f'HTTP {exc.code}', exc.code) from None
    except (OSError, ValueError):
        raise ApiError(None, 'сеть или неверный JSON') from None
    if not isinstance(data, dict):
        raise ApiError(None, 'неверный ответ')
    if 'error' in data:
        body = data['error'] if isinstance(data['error'], dict) else {}
        raise ApiError(body.get('code'), _clean(body.get('message')) or 'отказ API')
    return data


def _download(url):
    """A thumbnail from Instagram's CDN only: https, image/*, at most THUMB_MAX bytes."""
    if not _cdn(url):
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}),
                                    timeout=30) as response:
            if not str(response.headers.get('Content-Type') or '').startswith('image/'):
                return None
            data = response.read(THUMB_MAX + 1)
    except (OSError, ValueError):
        return None
    return data if 0 < len(data) <= THUMB_MAX else None


def _cdn(url):
    parts = urllib.parse.urlsplit(str(url or ''))
    return parts.scheme == 'https' and (parts.hostname or '').endswith(THUMB_HOSTS)


def _probe_duration(url):
    """Seconds of a post's video from Instagram's CDN (ffprobe reads only the header); None when unknown."""
    if not _cdn(url):
        return None
    try:
        out = subprocess.run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'https,tls,tcp',
                              '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', url],
                             capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    value = _number(out.stdout.strip()) if out.returncode == 0 else None
    return round(float(value), 2) if value else None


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


def _decode(row):
    for key in JSON_COLUMNS & set(row):
        if isinstance(row[key], str):
            try:
                row[key] = json.loads(row[key])
            except ValueError:
                pass
    return row


def _dump(value):
    return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def connect():
    conn = registry.connect()
    conn.executescript(SCHEMA)
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(channel_media)').fetchall()}
    if 'duration' not in columns:  # 19.10: tables made before the video length was collected
        conn.execute('ALTER TABLE channel_media ADD COLUMN duration REAL')
    return conn


def _rows(conn, sql, args=()):
    return [_decode(dict(row)) for row in conn.execute(sql, args).fetchall()]


class Client:
    """Instagram Login → graph.instagram.com/me; Facebook Login → graph.facebook.com/<ig user id>."""

    def __init__(self, credentials, conf):
        api = str(credentials.get('api') or 'instagram').lower()
        facebook = api in ('facebook', 'facebook_login', 'graph.facebook.com')
        version = str(credentials.get('api_version') or common.config().get('instagram_api_version', 'v25.0'))
        if not re.fullmatch(r'v\d+\.\d+', version):
            raise ApiError(None, 'неверная версия Instagram API')
        user = str(credentials.get('user_id') or conf.get('user_id') or '')
        if facebook and not MEDIA_ID.fullmatch(user):
            raise ApiError(None, 'нет id аккаунта Instagram')
        self.root = f"https://{'graph.facebook.com' if facebook else 'graph.instagram.com'}/{version}/"
        self.me = user if facebook else 'me'
        self.token = credentials['access_token']
        self.calls = 0

    def get(self, path, **params):
        self.calls += 1
        return _get(self.root + path, params, self.token)


def _refused(exc, wanted):
    """Metric names Instagram refuses in an error 100, or [] when the error is something else."""
    if exc.code != 100:
        return []
    text = str(exc)
    found = re.search(r'does not support the metrics?:\s*([\w, ]+)', text)
    if found:
        names = {n.strip() for n in found.group(1).split(',')}
        return [n for n in wanted if n in names]
    found = re.search(r'does not support the (\w+) metric', text)
    if found:
        return [n for n in wanted if n == found.group(1)]
    found = re.search(r'following values:\s*([\w, ]+)', text)
    if found:
        allowed = {n.strip() for n in found.group(1).split(',')}
        return [n for n in wanted if n not in allowed]
    return []


def _values(data):
    result = {}
    for item in data.get('data') or []:
        if not isinstance(item, dict) or not item.get('name'):
            continue
        value = (item.get('total_value') or {}).get('value')
        if value is None and item.get('values'):
            value = (item['values'][-1] or {}).get('value')
        number = _number(value)
        if number is not None:
            result[RENAME.get(item['name'], item['name'])] = number
    return result


def _insights(client, path, names, kv_key, conn, **params):
    """Ask for all names at once; a metric Instagram refuses is remembered in kv and dropped (two retries)."""
    skip = set(registry.kv_get(kv_key, [], conn=conn) or [])
    wanted = [n for n in names if n not in skip]
    for attempt in range(3):
        if not wanted:
            return {}
        try:
            return _values(client.get(path, metric=','.join(wanted), **params))
        except ApiError as exc:
            dropped = _refused(exc, wanted)
            if not dropped or attempt == 2:
                raise
            skip |= set(dropped)
            registry.kv_set(kv_key, sorted(skip), conn=conn)
            wanted = [n for n in wanted if n not in skip]
    return {}


def _product(media):
    return 'REELS' if str(media.get('media_product_type') or '').upper() == 'REELS' else 'FEED'


def _media_list(client, media_count):
    items, params = [], {'fields': MEDIA_FIELDS, 'limit': 50}
    complete = False
    while len(items) < MAX_MEDIA:
        data = client.get(client.me + '/media', **params)
        page = data.get('data')
        if not isinstance(page, list):
            raise ApiError(None, 'неверный список публикаций')
        items += [m for m in page if isinstance(m, dict) and MEDIA_ID.fullmatch(str(m.get('id') or ''))]
        paging = data.get('paging') or {}
        after = (paging.get('cursors') or {}).get('after')
        if not paging.get('next') or not after:
            complete = True
            break
        params = {**params, 'after': after}
    # A short or empty answer must never look like «everything was deleted».
    if isinstance(media_count, int) and len(items) < media_count:
        complete = False
    return items, complete


def _due(published, metrics_at, now):
    """The first 6 h every run (15 min — owner 19.10: «кривая просмотров с момента публикации»), then hourly for two
    days, a week-old post every 6 h, a month-old one daily, older ones weekly."""
    if metrics_at is None:
        return True
    age = (now - published).total_seconds() / 3600
    gap = (now - common.parse(metrics_at)).total_seconds() / 3600
    need = (0.2 if age < 6 else 0.9 if age < 48 else 5.5 if age < 192 else 23.5 if age < 24 * 31
            else 24 * 7 - 0.5)
    if _now_run:  # the owner pressed «Обновить»
        need = min(need, NOW_GAP_MIN / 60)
    return gap >= need


def _asked_now():
    """True when this run is the panel's «Обновить» (vf-stats-refresh made NOW_FILE just before it)."""
    try:
        return 0 <= dt.datetime.now(dt.timezone.utc).timestamp() - os.path.getmtime(NOW_FILE) < NOW_FILE_MAX_AGE
    except OSError:
        return False


def _thumb_url(media):
    if media.get('thumbnail_url'):
        return media['thumbnail_url']
    if media.get('media_type') in ('IMAGE', 'CAROUSEL_ALBUM') and media.get('media_url'):
        return media['media_url']   # a carousel's media_url is its cover image (checked by Content-Type)
    for child in ((media.get('children') or {}).get('data') or [])[:1]:
        return child.get('thumbnail_url') or (child.get('media_url') if child.get('media_type') == 'IMAGE' else None)
    return None


def thumbs_dir():
    return common.STATE / 'thumbs'


def _save_thumb(name, url):
    data = _download(url)
    if not data:
        return False
    folder = thumbs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f'.{name}.{os.getpid()}.partial'
    temp.write_bytes(data)
    os.replace(temp, folder / name)
    return True


def _funnels():
    """Per-post comment-DM funnel from the DM program's stats.json (all time); {} when unavailable."""
    path = common.config().get('dm_stats_file')
    data = common.read_json(path, None) if path else None
    posts = data.get('all_time') if isinstance(data, dict) else None
    result = {}
    for post in posts if isinstance(posts, list) else []:
        if isinstance(post, dict) and MEDIA_ID.fullmatch(str(post.get('media_id') or '')):
            result[str(post['media_id'])] = {k: post.get(k) for k in FUNNEL if post.get(k) is not None}
    return result


def _days_due(conn, account, today):
    known = {r['day']: r['final'] for r in _rows(
        conn, 'SELECT day, final FROM channel_days WHERE account=? AND platform=?', (account, 'instagram'))}
    due = [today - dt.timedelta(days=k) for k in range(SETTLE_DAYS + 1)
           if not known.get((today - dt.timedelta(days=k)).isoformat())]
    missing = [today - dt.timedelta(days=k) for k in range(SETTLE_DAYS + 1, BACKFILL_DAYS + 1)
               if (today - dt.timedelta(days=k)).isoformat() not in known]
    return due + missing[:BACKFILL_PER_RUN]


def _day_insights(client, day, now, conn):
    start = dt.datetime.combine(day, dt.time(0), tzinfo=common.MSK)
    until = min(start + dt.timedelta(days=1), now)
    if until <= start:
        return None
    values = _insights(client, client.me + '/insights', DAY_METRICS, 'channels:refused:account', conn,
                       period='day', metric_type='total_value',
                       since=int(start.timestamp()), until=int(until.timestamp()))
    return values


def _demographics(client):
    """{breakdown: {value: count}}; Instagram answers [] below 100 followers."""
    result = {}
    for breakdown in DEMOGRAPHICS:
        data = client.get(client.me + '/insights', metric='follower_demographics', period='lifetime',
                          metric_type='total_value', breakdown=breakdown, timeframe='this_month')
        values = {}
        for item in data.get('data') or []:
            for block in (item.get('total_value') or {}).get('breakdowns') or []:
                for row in block.get('results') or []:
                    key = ' / '.join(str(v) for v in row.get('dimension_values') or [])
                    number = _number(row.get('value'))
                    if key and number is not None:
                        values[key] = number
        if values:
            result[breakdown] = values
    return result


def _set_state(conn, account, **fields):
    row = {'account': account, 'platform': 'instagram', 'updated_at': common.iso(), **fields}
    cols = list(row)
    conn.execute(f'INSERT INTO channel_state({",".join(cols)}) VALUES({",".join("?" * len(cols))}) '
                 f'ON CONFLICT(account, platform) DO UPDATE SET '
                 + ','.join(f'{c}=excluded.{c}' for c in cols if c not in ('account', 'platform')),
                 [_dump(row[c]) if c in JSON_COLUMNS else row[c] for c in cols])


def _explain(exc):
    text = str(exc)
    if exc.code == 190:
        return 'Доступ к Instagram истёк или отозван — нужен новый вход (net auth instagram-url). ' + text
    if exc.code == 200 and 'blocked' in text.lower():
        return ('Instagram временно закрыл доступ к API («API access blocked»): проверьте аккаунт в приложении '
                'Instagram и вход в кабинет Meta. ' + text)
    return text


def _collect_account(card, now, summary, funnels):
    account = card['id']
    conf = (card.get('platforms') or {}).get('instagram') or {}
    report = {'account': account, 'platform': 'instagram', 'ok': False, 'calls': 0}
    summary['accounts'].append(report)
    try:
        credentials = _auth().token('instagram', account)
        if not isinstance(credentials, dict) or not credentials.get('access_token'):
            raise ApiError(None, 'Нет доступа к Instagram: аккаунт не подключён (net auth instagram-url).')
        client = Client(credentials, conf)
    except ApiError as exc:
        report['error'] = str(exc)
        conn = connect()
        try:
            with registry.tx(conn):
                _set_state(conn, account, error=str(exc), error_at=common.iso(now))
        finally:
            conn.close()
        return
    conn = connect()
    try:
        # ---------- read everything first (no write lock is held while Instagram answers) ----------
        try:
            profile = client.get(client.me, fields=PROFILE_FIELDS)
            items, complete = _media_list(client, _number(profile.get('media_count')))
        except ApiError as exc:
            report['error'] = _explain(exc)
            report['calls'] = client.calls
            with registry.tx(conn):
                _set_state(conn, account, error=report['error'], error_at=common.iso(now))
            return
        state = (_rows(conn, 'SELECT * FROM channel_state WHERE account=? AND platform=?',
                       (account, 'instagram')) or [{}])[0]
        known = {r['media_id']: r for r in _rows(
            conn, 'SELECT media_id, metrics_at, thumb, deleted_at, duration FROM channel_media '
                  'WHERE account=? AND platform=?',
            (account, 'instagram'))}
        insights, failed = {}, 0
        local = now.astimezone(common.MSK)
        midnight = local.hour == 0 and local.minute == 0
        for media in sorted(items, key=lambda m: str(m.get('timestamp') or ''), reverse=True):
            if len(insights) + failed >= MAX_INSIGHTS:
                break
            try:
                published = common.parse(media.get('timestamp'))
            except (ValueError, TypeError):
                continue
            product = _product(media)
            baseline_due = midnight and product == 'REELS'
            if published is None or not (baseline_due or _due(published, (known.get(media['id']) or {}).get('metrics_at'), now)):
                continue
            try:
                insights[media['id']] = _insights(client, media['id'] + '/insights', MEDIA_METRICS[product],
                                                  f'channels:refused:{product}', conn)
            except ApiError as exc:
                failed += 1
                summary['errors'].append({'account': account, 'media_id': media['id'], 'error': str(exc)})
        days = {}
        today = now.astimezone(common.MSK).date()
        days_at = registry.kv_get(f'channels:days_at:{account}', None, conn=conn)
        days_fresh = days_at and (now - common.parse(days_at)).total_seconds() < (
            NOW_GAP_MIN if _now_run else DAYS_EVERY_MIN) * 60
        for day in ([] if days_fresh else _days_due(conn, account, today)):
            try:
                values = _day_insights(client, day, now, conn)
            except ApiError as exc:
                summary['errors'].append({'account': account, 'day': day.isoformat(), 'error': str(exc)})
                break
            if values is not None:
                days[day] = values
        demographics, demo_at = None, None
        last_demo = common.parse(state.get('demographics_at')) if state.get('demographics_at') else None
        if last_demo is None or (now - last_demo).total_seconds() >= 20 * 3600:
            try:
                demographics, demo_at = _demographics(client), common.iso(now)
            except ApiError as exc:
                summary['errors'].append({'account': account, 'demographics': True, 'error': str(exc)})
        report['calls'] = client.calls
        thumbs = 0
        for media in items:
            name = f"{media['id']}.jpg"
            if not (thumbs_dir() / name).exists() and _save_thumb(name, _thumb_url(media)):
                thumbs += 1
        durations = {}
        for media in items:
            if len(durations) >= MAX_DURATIONS:
                break
            if media.get('media_type') == 'VIDEO' and not (known.get(media['id']) or {}).get('duration'):
                durations[media['id']] = _probe_duration(media.get('media_url'))
        picture = thumbs_dir() / f'profile-{account}.jpg'
        try:
            stale = not picture.exists() or (now.timestamp() - picture.stat().st_mtime) > 86400
        except OSError:
            stale = True
        if stale and profile.get('profile_picture_url'):
            _save_thumb(picture.name, profile['profile_picture_url'])

        # ---------- one short write transaction ----------
        stamp = common.iso(now)
        ids = {m['id'] for m in items}
        with registry.tx(conn):
            pubs = {str(p['remote_id']): p for p in registry.publications(platform='instagram', account=account,
                                                                          conn=conn) if p.get('remote_id')}
            snapshot = {'followers': _number(profile.get('followers_count')),
                        'follows': _number(profile.get('follows_count')),
                        'posts': _number(profile.get('media_count'))}
            conn.execute('INSERT OR REPLACE INTO channel_snapshots(account, platform, at, metrics) VALUES(?,?,?,?)',
                         (account, 'instagram', stamp, _dump(snapshot)))
            fields = {'profile': {k: profile.get(k) for k in ('username', 'name', 'followers_count',
                                                              'follows_count', 'media_count')},
                      'ok_at': stamp, 'error': None, 'error_at': None}
            if demo_at:
                fields.update(demographics=demographics, demographics_at=demo_at)
            _set_state(conn, account, **fields)
            for media in items:
                media_id = media['id']
                published = media.get('timestamp')
                try:
                    published = common.iso(common.parse(published)) if published else None
                except (ValueError, TypeError):
                    published = None
                row = {
                    'account': account, 'platform': 'instagram', 'media_type': media.get('media_type'),
                    'product': media.get('media_product_type'), 'permalink': media.get('permalink'),
                    'caption': (media.get('caption') or '')[:2200], 'published_at': published,
                    'likes': _number(media.get('like_count')), 'comments': _number(media.get('comments_count')),
                    'publication_id': (pubs.get(media_id) or {}).get('id'),
                    'funnel': _dump(funnels.get(media_id)), 'deleted_at': None, 'updated_at': stamp,
                }
                if (thumbs_dir() / f'{media_id}.jpg').exists():
                    row['thumb'] = f'{media_id}.jpg'
                if durations.get(media_id):
                    row['duration'] = durations[media_id]
                if media_id in insights:
                    row.update(metrics=_dump(insights[media_id]), metrics_at=stamp)
                if media_id in known:
                    conn.execute(f'UPDATE channel_media SET {",".join(c + "=?" for c in row)} WHERE media_id=?',
                                 list(row.values()) + [media_id])
                else:
                    row.update(media_id=media_id, first_seen=stamp)
                    cols = list(row)
                    conn.execute(f'INSERT INTO channel_media({",".join(cols)}) VALUES({",".join("?" * len(cols))})',
                                 [row[c] for c in cols])
                if media_id in insights:
                    age = None
                    if published:
                        age = round((now - common.parse(published)).total_seconds() / 3600, 2)
                    conn.execute('INSERT OR REPLACE INTO channel_media_snapshots(media_id, at, age_hours, metrics) '
                                 'VALUES(?,?,?,?)', (media_id, stamp, age, _dump(insights[media_id])))
            if days:
                registry.kv_set(f'channels:days_at:{account}', stamp, conn=conn)
            for day, values in days.items():
                final = int(day <= today - dt.timedelta(days=SETTLE_DAYS))
                conn.execute('INSERT OR REPLACE INTO channel_days(account, platform, day, metrics, final, updated_at) '
                             'VALUES(?,?,?,?,?,?)', (account, 'instagram', day.isoformat(), _dump(values), final, stamp))
            deleted = 0
            if complete:
                for media_id, row in known.items():
                    if media_id not in ids and not row.get('deleted_at'):
                        conn.execute('UPDATE channel_media SET deleted_at=?, updated_at=? WHERE media_id=?',
                                     (stamp, stamp, media_id))
                        deleted += 1
                for remote_id, pub in pubs.items():
                    if remote_id in ids or pub['state'] != 'published':
                        continue
                    published = common.parse(pub.get('published_at')) if pub.get('published_at') else None
                    if published is None or (now - published).total_seconds() < DELETED_GRACE_HOURS * 3600:
                        continue
                    registry.set_publication(pub['id'], conn=conn, state='skipped', error='Пост удалён в Instagram')
                    registry.emit('post_deleted', f"Пост удалён в Instagram: {pub.get('permalink') or remote_id}",
                                  level='warn', account=account, release_id=pub['release_id'],
                                  dedup=f"post_deleted:{pub['id']}", conn=conn)
        report.update(ok=True, followers=snapshot['followers'], media=len(items), complete=complete,
                      insights=len(insights), days=len(days), thumbs=thumbs, deleted=deleted,
                      calls=client.calls)
    finally:
        conn.close()


def collect(now=None) -> dict:
    global _now_run
    now = common.parse(now) if now is not None else common.now()
    summary = {'at': common.iso(now), 'accounts': [], 'errors': []}
    if common.dry_run():
        return {**summary, 'dry_run': True}
    with common.lock('channels') as acquired:
        if not acquired:
            return {**summary, 'locked': True}
        _now_run = _asked_now()
        if _now_run:
            summary['asked_now'] = True
        funnels = _funnels()
        for card in accounts.load():
            if not isinstance(card, dict) or not common.ID.fullmatch(str(card.get('id') or '')):
                continue
            if card.get('status') == 'paused':  # owner 2026-11-21: Вера и Даша в архиве — их цифры не собираем
                continue
            if ((card.get('platforms') or {}).get('instagram') or {}).get('enabled'):
                try:
                    _collect_account(card, now, summary, funnels)
                except Exception as exc:  # one account never stops the others
                    summary['errors'].append({'account': card['id'], 'error': f'{type(exc).__name__}: {_clean(exc)}'})
            if ((card.get('platforms') or {}).get('youtube') or {}).get('enabled'):
                from network import youtube_channel_stats
                summary['accounts'].append(youtube_channel_stats.collect_account(card, now))
    return summary


def status() -> list[dict]:
    conn = connect()
    try:
        return _rows(conn, 'SELECT account, platform, profile, ok_at, error, error_at, demographics_at '
                           'FROM channel_state ORDER BY account, platform')
    finally:
        conn.close()


def main(argv) -> int:
    args = list(argv or [])
    if not args:
        result = collect()
        failed = any(not a.get('ok') for a in result['accounts'])
        return common.say(result, 1 if failed else 0)
    if args == ['status']:
        return common.say({'channels': status()})
    return common.say({'error': 'Использование: net channels | net channels status'}, 2)
