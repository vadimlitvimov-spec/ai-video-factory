"""Collect the owner's YouTube Shorts into the network registry, without publishing.

Owner 2026-10-11/12: five Russian channels feed carousels, ten foreign channels feed
videos; both views and likes must reach the channel median. Each donor is used once.
Full yt-dlp metadata supplies dates, counters and duration for all 15 Shorts, so both
medians stay exact (2026-10-18: the Shorts RSS answers 404 from the server, it is gone).
Only _fetch_channel contacts YouTube. Stdlib only.
"""
import contextlib
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
from statistics import median

from network import common, registry

CHANNEL_ID = re.compile(r'UC[A-Za-z0-9_-]{22}')
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
HANDLE = re.compile(r'@[\w.-]{2,60}')


class FetchError(RuntimeError):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


@contextlib.contextmanager
def _session():
    # yt-dlp may save its cookie jar: never let it rewrite the shared session.
    common.STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='donor-collect-', dir=common.STATE) as folder:
        path = common.STATE / os.path.basename(folder) / 'cookies.txt'
        try:
            shutil.copyfile(common.YT_COOKIES, path)
            path.chmod(0o600)
        except OSError:
            raise FetchError('Нет доступа к сессии YouTube (NET_YT_COOKIES)') from None
        yield path


def _fetch_channel(handle, channel_id=None):
    """One metadata batch for the newest 15 Shorts; also resolves an uncached handle.

    Full extraction is intentional: flat playlists often omit duration and likes.
    One process is not one HTTP request; yt-dlp extracts every video's metadata.
    """
    target = ('channel/' + channel_id) if channel_id else urllib.parse.quote(handle, safe='@')
    with _session() as cookies:
        cmd = [str(common.YTDLP), '--ignore-config', '--no-cache-dir', '--cookies', str(cookies),
               '--js-runtimes', 'node:' + (shutil.which('node') or 'node'),
               '--skip-download', '--dump-single-json', '--no-flat-playlist',
               '--playlist-end', '15', '--socket-timeout', '20',
               '--retries', '0', '--extractor-retries', '0', '--ignore-no-formats-error',
               '--extractor-args', 'youtube:skip=hls,dash',
               'https://www.youtube.com/' + target + '/shorts']
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8',
                                  timeout=600, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise FetchError('YouTube: сбор метаданных дольше 600 с') from None
        except OSError:
            raise FetchError('Не удалось запустить yt-dlp (NET_YTDLP)') from None
    # Classify diagnostics, never expose cookies, headers or raw stderr.
    if re.search(r'\b429\b|Too Many Requests', proc.stderr or '', re.I):
        raise FetchError('YouTube: лимит запросов (429)', retryable=True)
    if proc.returncode:
        if 'Sign in' in (proc.stderr or ''):
            raise FetchError('YouTube требует вход: обновите сессию')
        raise FetchError('yt-dlp: не удалось собрать канал')
    try:
        data = json.loads(proc.stdout)
    except (ValueError, TypeError):
        raise FetchError('yt-dlp: неверный JSON канала') from None
    if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
        raise FetchError('yt-dlp: нет списка шортсов')
    return data


def _retry(fetch, *args):
    for attempt in range(3):
        try:
            return fetch(*args)
        except (FetchError, urllib.error.HTTPError) as error:
            retryable = (error.code == 429 if isinstance(error, urllib.error.HTTPError)
                         else error.retryable)
            if not retryable or attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def _handle(channel):
    value = channel.get('handle') or channel.get('url') or ''
    if not value.startswith('@'):
        url = urllib.parse.urlsplit(value)
        if url.scheme != 'https' or url.hostname not in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
            raise ValueError('Канал должен быть ссылкой YouTube с @handle')
        value = urllib.parse.unquote(url.path).strip('/').split('/')[0]
    if not HANDLE.fullmatch(value):
        raise ValueError('Канал должен содержать @handle')
    if channel.get('kind') not in common.KINDS or not channel.get('lang'):
        raise ValueError('У канала нужны lang и kind (carousel или video)')
    return value


def _number(value, integer=False):
    if value is None or isinstance(value, bool):
        return None
    try:
        value = float(value)
        if value < 0 or not math.isfinite(value):
            return None
        return int(value) if integer else value
    except (TypeError, ValueError, OverflowError):
        return None


def _published(entry):
    try:
        timestamp = _number(entry.get('timestamp'))
        if timestamp is not None:
            return common.iso(dt.datetime.fromtimestamp(timestamp, dt.timezone.utc))
        if entry.get('upload_date'):
            return common.iso(dt.datetime.strptime(entry['upload_date'], '%Y%m%d').replace(tzinfo=dt.timezone.utc))
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def _videos(data):
    out, seen = [], set()
    for entry in data['entries']:
        if not isinstance(entry, dict):
            continue
        vid = entry.get('id')
        if not VIDEO_ID.fullmatch(vid or '') or vid in seen:
            continue
        seen.add(vid)
        out.append({'id': 'yt:' + vid, 'url': 'https://www.youtube.com/shorts/' + vid,
                    'platform': 'youtube', 'title': entry.get('title') or '',
                    'published_at': _published(entry),
                    'duration': _number(entry.get('duration')),
                    'views': _number(entry.get('view_count'), True),
                    'likes': _number(entry.get('like_count'), True),
                    'comments': _number(entry.get('comment_count'), True)})
        if len(out) == 15:
            break
    return out


def _eligible(video, stamp, max_days, med_views, med_likes):
    if video['published_at'] is None or video['duration'] is None:
        return False
    if video['views'] is None or video['likes'] is None or not 0 < video['duration'] <= 180:
        return False
    hours = (stamp - common.parse(video['published_at'])).total_seconds() / 3600
    if hours < 0 or hours > max_days * 24:
        return False
    # The task specifies a linear 72-hour ramp; the first hour prevents a zero bar.
    maturity = min(1.0, max(1.0, hours) / 72)
    return video['views'] >= med_views * maturity and video['likes'] >= med_likes * maturity


def collect(now=None) -> dict:
    stamp = common.parse(now) if now is not None else common.now()
    conf = common.config()
    result = {'ok': False, 'channels': 0, 'videos': 0, 'candidates': 0, 'errors': []}
    seen = set()
    for channel in conf['donor_channels']:
        label = str(channel.get('handle') or channel.get('url') or '?') if isinstance(channel, dict) else '?'
        try:
            if not isinstance(channel, dict):
                raise ValueError('Настройка канала должна быть объектом')
            handle = _handle(channel)
            label = handle
            cache_key = 'donor_collect:channel:' + handle
            channel_id = registry.kv_get(cache_key)
            if not isinstance(channel_id, str) or not CHANNEL_ID.fullmatch(channel_id):
                channel_id = None
            data = _retry(_fetch_channel, handle, channel_id)
            resolved = data.get('channel_id') or channel_id
            if not CHANNEL_ID.fullmatch(resolved or ''):
                raise FetchError('YouTube не отдал channel_id (UC…)')
            if channel_id and resolved != channel_id:
                raise FetchError('YouTube отдал другой channel_id')
            registry.kv_set(cache_key, resolved)
            videos = _videos(data)
            base = [v for v in videos if v['views'] is not None and v['likes'] is not None]
            if videos and not base:
                raise FetchError('YouTube не отдал просмотры и лайки канала')
            med_views = median(v['views'] for v in base) if base else 0
            med_likes = median(v['likes'] for v in base) if base else 0
            count = 0
            with registry.tx() as conn:
                for video in videos:
                    if video['id'] in seen:
                        continue
                    donor = {**video, 'channel': handle, 'channel_id': resolved,
                             'lang': channel['lang'], 'kind': channel['kind'],
                             'channel_median_views': med_views, 'channel_median_likes': med_likes}
                    known = registry.get_donor(donor['id'], conn)
                    used = registry.donor_used(donor['id'], conn)
                    eligible = _eligible(video, stamp, conf['donor_max_age_days'], med_views, med_likes)
                    if known or (eligible and not used):
                        registry.upsert_donor({k: v for k, v in donor.items() if v is not None}, conn)
                    if eligible and not used and (not known or known['status'] == 'candidate'):
                        count += 1
            seen.update(v['id'] for v in videos)
            result['channels'] += 1
            result['videos'] += len(videos)
            result['candidates'] += count
        except Exception as error:
            # One broken channel must not stop the other fourteen.
            if isinstance(error, (FetchError, ValueError)):
                message = str(error)
            elif isinstance(error, urllib.error.HTTPError):
                message = 'YouTube: HTTP ' + str(error.code)
            else:
                message = 'Не удалось собрать канал (' + type(error).__name__ + ')'
            result['errors'].append({'channel': label, 'error': message})
    result['ok'] = result['channels'] > 0
    if not result['channels'] or not result['videos']:
        registry.emit('donor_shortage', 'Сбор доноров: каналов ' + str(result['channels']) +
                      ', шортсов ' + str(result['videos']), level='warn',
                      dedup='donor_collect:shortage', channels=result['channels'],
                      errors=result['errors'])
    return result


def main(argv) -> int:
    if list(argv) != ['collect']:
        return common.say({'ok': False, 'error': 'Команда: net donors collect'}, code=2)
    result = collect()
    return common.say(result, code=0 if result['ok'] else 1)


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
