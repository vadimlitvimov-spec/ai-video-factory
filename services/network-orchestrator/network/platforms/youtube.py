"""Publish the network's Russian AI videos through the official YouTube Data API.

Owner 2026-10-12: YouTube gets only Shorts, 1080x1920, about 30-75 seconds,
with HeyGen/ElevenLabs synthetic media disclosed and no children's audience.
Owner 2026-11-18: the studio's drawn graphics (no HeyGen presenter) go without the AI label
(item contains_synthetic_media, set by the publisher); without the key the label stays.
Category 28 fits AI tools. Resumable chunks keep memory bounded; saved sessions
prevent duplicate uploads on publisher retries. No HTTP or token access in dry run.
Google's 2026-10-08 reference gives uploads a separate 100-call daily bucket.
"""
import datetime as dt
import hashlib
import http.client
import importlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from network import common, registry

FORMATS = ('shorts',)
API = 'https://www.googleapis.com/youtube/v3'
UPLOAD = 'https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status'
CHUNK_SIZE = 8 * 1024 * 1024  # A multiple of 256 KiB; only the final chunk may be smaller.
INSERT_COST = 1
DAILY_UPLOADS = 100
DAILY_UNITS = 10000
RESUME_RETRIES = 3
TEMPORARY = {'backendError', 'internalError', 'serviceUnavailable', 'rateLimitExceeded',
             'userRateLimitExceeded', 'userRequestsExceedRateLimit'}
PERMANENT = {'quotaExceeded', 'dailyLimitExceeded', 'uploadLimitExceeded', 'forbidden',
             'insufficientPermissions', 'forbiddenPrivacySetting', 'forbiddenLicenseSetting',
             'invalidGrant', 'invalid_grant', 'invalid_client'}
KNOWN_REASONS = TEMPORARY | PERMANENT | {
    'invalidTitle', 'invalidDescription', 'invalidTags', 'invalidCategoryId', 'invalidPublishAt',
    'youtubeSignupRequired', 'authError', 'unauthorized', 'invalidCredentials'}


class _Failure(Exception):
    def __init__(self, error, retryable=False, receipt=None):
        super().__init__(error)
        self.retryable = retryable
        self.receipt = receipt or {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 308 is upload progress, not a redirect; never forward credentials.


def _request(method, url, *, headers=None, body=None, timeout=120):
    """The HTTP seam: (status, headers, decoded JSON dict), including HTTP errors.

    Network/transport errors are raised. Bodies are bytes, at most one video chunk.
    Error text and URLs are deliberately never logged or returned to the owner.
    """
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        response = opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        try:
            payload = json.loads(raw) if raw else {}
        except (ValueError, UnicodeError):
            payload = {}
        return response.code, dict(response.headers), payload if isinstance(payload, dict) else {}


def _quota_key():
    date = common.now().astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
    return 'youtube:quota:' + date


def _quota(bucket, cost=0, *, charge=False, block=False):
    """Atomically reserve attempted API calls, shared by accounts of one project."""
    settings = common.config().get('youtube_quota', {})
    limit = int(settings.get('upload_calls', DAILY_UPLOADS) if bucket == 'uploads'
                else settings.get('daily_units', DAILY_UNITS))
    with registry.tx() as conn:
        key = _quota_key()
        state = registry.kv_get(key, {}, conn=conn) or {}
        used = int(state.get(bucket, 0))
        blocked = dict(state.get('blocked', {}))
        if block:
            blocked[bucket] = True
            state['blocked'] = blocked
            registry.kv_set(key, state, conn=conn)
        else:
            if blocked.get(bucket) or used + cost > limit:
                name = 'загрузок' if bucket == 'uploads' else 'общих единиц'
                raise _Failure(f'Квота YouTube исчерпана: {used}/{limit} {name}, нужно {cost}. '
                               'Повтор возможен после 00:00 по тихоокеанскому времени.',
                               receipt={'reason': 'quotaExceeded', 'quota_date': key.rsplit(':', 1)[1],
                                        'bucket': bucket, 'used': used, 'limit': limit})
            if charge:
                state[bucket] = used + cost
                state['used'] = int(state.get('uploads', 0)) + int(state.get('general', 0))
                registry.kv_set(key, state, conn=conn)
        return state


def _api_failure(code, payload, headers, bucket=None):
    error = payload.get('error', {})
    details = error.get('errors', []) if isinstance(error, dict) else []
    reasons = {e.get('reason') for e in details if isinstance(e, dict)}
    if isinstance(error, str):
        reasons.add(error)
    reasons &= KNOWN_REASONS
    receipt = {'http_status': code, 'reasons': sorted(reasons)}
    retry_after = headers.get('retry-after')
    if retry_after:
        try:
            receipt['retry_after'] = max(0, int(retry_after))
        except ValueError:
            try:
                at = parsedate_to_datetime(retry_after)
                receipt['retry_after'] = max(0, int((at - common.now()).total_seconds()))
            except (TypeError, ValueError, OverflowError):
                pass
    if reasons & {'quotaExceeded', 'dailyLimitExceeded'}:
        if bucket:
            _quota(bucket, block=True)
        return _Failure('Квота YouTube исчерпана до 00:00 по тихоокеанскому времени.',
                        receipt=receipt)
    if 'uploadLimitExceeded' in reasons:
        return _Failure('YouTube: канал исчерпал лимит загрузок. Проверьте лимит в YouTube Studio.',
                        receipt=receipt)
    if reasons & PERMANENT or code == 401:
        return _Failure('YouTube запретил запрос. Проверьте доступ OAuth, права канала и настройки проекта.',
                        receipt=receipt)
    retryable = bool(reasons & TEMPORARY) or code == 429 or 500 <= code < 600
    message = ('Временная ошибка YouTube' if retryable else 'YouTube отклонил запрос')
    return _Failure(f'{message}: HTTP {code}.', retryable, receipt)


def _call(method, url, *, headers=None, body=None, bucket=None):
    try:
        code, response_headers, payload = _request(method, url, headers=headers, body=body)
    except (OSError, http.client.HTTPException):
        raise _Failure('Соединение с YouTube прервалось; загрузку можно продолжить.', True) from None
    response_headers = {k.lower(): v for k, v in response_headers.items()}
    if code >= 400:
        raise _api_failure(code, payload, response_headers, bucket)
    return code, response_headers, payload


def _auth():
    try:
        return importlib.import_module('network.auth')
    except ImportError:
        raise _Failure('Модуль network.auth ещё не установлен; подключите доступ YouTube.') from None


def _access_token(account):
    """Prefer auth.access_token; the fallback uses only auth.token/save_token."""
    auth = _auth()
    try:
        if callable(getattr(auth, 'access_token', None)):
            access = auth.access_token(account['id'])
            if not isinstance(access, str) or not access:
                raise _Failure('Нет действующего доступа YouTube. Подключите аккаунт заново.')
            return access
        data = auth.token('youtube', account['id']) or {}
        expires = common.parse(data.get('expires_at'))
        if data.get('access_token') and expires and expires > common.now() + dt.timedelta(minutes=5):
            return data['access_token']
        if not data.get('refresh_token'):
            raise _Failure('Нет refresh token YouTube. Подключите аккаунт заново.')
        client = {}
        if not data.get('client_id'):
            config = common.read_json(common.SECRETS / 'google-client.json', {}) or {}
            client = config.get('installed', config.get('web', config))
        client_id = data.get('client_id') or client.get('client_id')
        secret = data.get('client_secret') or client.get('client_secret')
        if not client_id:
            raise _Failure('Не настроен OAuth client Google; подключите аккаунт YouTube.')
        fields = {'client_id': client_id, 'refresh_token': data['refresh_token'],
                  'grant_type': 'refresh_token'}
        if secret:
            fields['client_secret'] = secret
        code, _, refreshed = _call('POST', 'https://oauth2.googleapis.com/token',
                                  headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                  body=urllib.parse.urlencode(fields).encode('utf-8'))
        if code != 200 or not refreshed.get('access_token'):
            raise _Failure('Google не вернул access token. Подключите YouTube заново.')
        saved = {**data, **refreshed}
        saved['expires_at'] = common.iso(common.now() + dt.timedelta(
            seconds=int(refreshed.get('expires_in', 3600))))
        auth.save_token('youtube', account['id'], saved)
        return saved['access_token']
    except _Failure:
        raise
    except urllib.error.HTTPError as exc:
        raise _api_failure(exc.code, {}, {}) from None
    except (OSError, http.client.HTTPException):
        raise _Failure('Временный сбой получения доступа YouTube через auth; повторите позже.', True) from None
    except Exception as exc:
        # Auth errors can contain tokens/URLs. Do not reflect their text.
        retryable = getattr(exc, 'invalid', None) is False
        raise _Failure(
            'Временный сбой получения доступа YouTube через auth; повторите позже.'
            if retryable else 'Не удалось получить доступ YouTube через auth. Проверьте подключение аккаунта.',
            retryable,
        ) from None


def _channel_id(account):
    channel = account.get('platforms', {}).get('youtube', {}).get('channel_id')
    if not account.get('id') or not channel:
        raise _Failure('В карточке аккаунта не указан channel_id YouTube.')
    return channel


def _check_channel(account, access):
    expected = _channel_id(account)
    _quota('general', 1, charge=True)
    query = urllib.parse.urlencode({'part': 'id', 'mine': 'true', 'maxResults': 50})
    code, _, payload = _call('GET', API + '/channels?' + query,
                            headers={'Authorization': 'Bearer ' + access}, bucket='general')
    channels = payload.get('items', [])
    if code != 200 or not any(c.get('id') == expected for c in channels if isinstance(c, dict)):
        raise _Failure('Канал YouTube токена не совпадает с channel_id в карточке аккаунта. '
                       'Подключите нужный канал.', receipt={'http_status': code, 'reason': 'channelMismatch'})


def check_access(account):
    if common.dry_run():
        return {'ok': True, 'error': None, 'expires_at': None}
    try:
        _channel_id(account)
        _quota('general', 1)
        _check_channel(account, _access_token(account))
        data = _auth().token('youtube', account['id']) or {}
        return {'ok': True, 'error': None, 'expires_at': data.get('expires_at')}
    except _Failure as exc:
        return {'ok': False, 'error': str(exc), 'expires_at': None, 'retryable': exc.retryable}
    except Exception:
        return {'ok': False, 'error': 'Не удалось проверить доступ YouTube.', 'expires_at': None, 'retryable': False}


def _metadata(item):
    title = item.get('title')
    if not isinstance(title, str) or not title.strip() or len(title) > 100 or '<' in title or '>' in title:
        raise _Failure('Заголовок YouTube должен содержать 1–100 знаков, без < и >.')
    description = item.get('description', '')
    if (not isinstance(description, str) or len(description.encode('utf-8')) > 5000
            or '<' in description or '>' in description):
        raise _Failure('Описание YouTube: не более 5000 байт UTF-8, без < и >.')
    snippet = {'title': title, 'description': description, 'categoryId': '28',
               'defaultLanguage': 'ru', 'defaultAudioLanguage': 'ru'}
    tags = item.get('tags')
    if tags:
        if not isinstance(tags, (list, tuple)) or any(not isinstance(t, str) or not t.strip() for t in tags):
            raise _Failure('Теги YouTube должны быть списком непустых строк.')
        size = sum(len(t) + (2 if ' ' in t else 0) for t in tags) + len(tags) - 1
        if size > 500:
            raise _Failure('Теги YouTube превышают лимит 500 знаков.')
        snippet['tags'] = list(tags)
    privacy = item.get('privacy_status', 'public')
    if privacy not in ('public', 'unlisted', 'private'):
        raise _Failure('privacy_status YouTube: public, unlisted или private.')
    if item.get('publish_at') and 'privacy_status' in item and privacy != 'private':
        raise _Failure('Отложенная публикация YouTube требует privacy_status=private.')
    synthetic = item.get('contains_synthetic_media', True)
    if not isinstance(synthetic, bool):
        raise _Failure('contains_synthetic_media YouTube должен быть true или false.')
    status = {'privacyStatus': privacy, 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': synthetic}
    if item.get('publish_at'):
        try:
            status.update(privacyStatus='private', publishAt=common.iso(common.parse(item['publish_at'])))
        except (TypeError, ValueError, OverflowError):
            raise _Failure('publish_at YouTube должен быть датой ISO 8601.') from None
    return {'snippet': snippet, 'status': status}


def _result(payload, wanted):
    remote = payload.get('id')
    if not isinstance(remote, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', remote):
        raise _Failure('YouTube не вернул videoId; не повторяйте загрузку до проверки канала.')
    status = payload.get('status', {})
    if not isinstance(status, dict):
        status = {}
    receipt = {'video': {'id': remote, 'status': {k: status[k] for k in (
        'privacyStatus', 'publishAt', 'uploadStatus', 'containsSyntheticMedia',
        'selfDeclaredMadeForKids') if k in status}}}
    error = None
    scheduled = False
    at = wanted.get('publishAt')
    if status.get('uploadStatus') in ('failed', 'rejected', 'deleted'):
        error = 'YouTube не обработал ролик: загрузка отклонена. Проверьте YouTube Studio.'
    elif at and common.parse(at) > common.now():
        try:
            scheduled = status.get('privacyStatus') == 'private' and common.parse(status.get('publishAt')) == common.parse(at)
        except (TypeError, ValueError):
            scheduled = False
        if not scheduled:
            error = ('YouTube оставил ролик приватным: проект Google не прошёл аудит или расписание '
                     'не принято. Проверьте проект и YouTube Studio.' if status.get('privacyStatus') == 'private'
                     else 'YouTube не подтвердил отложенную публикацию; проверьте расписание в YouTube Studio.')
    elif status.get('privacyStatus') != ('public' if at else wanted.get('privacyStatus', 'public')):
        error = ('YouTube оставил ролик приватным: проект Google не прошёл аудит или ограничены '
                 'настройки канала. Проверьте проект и YouTube Studio.'
                 if ('public' if at else wanted.get('privacyStatus', 'public')) == 'public' and status.get('privacyStatus') == 'private'
                 else 'YouTube не подтвердил запрошенный режим доступа ролика; проверьте YouTube Studio.')
    elif not at and status.get('publishAt'):
        error = 'YouTube неожиданно вернул расписание публикации; проверьте YouTube Studio.'
    receipt['scheduled'] = scheduled
    return {'ok': error is None, 'remote_id': remote,
            'permalink': 'https://www.youtube.com/shorts/' + remote,
            'error': error, 'retryable': False, 'receipt': receipt}


def _session_key(account, path, stat, metadata):
    stamp = [account['id'], _channel_id(account), str(path), stat.st_size, stat.st_mtime_ns, metadata]
    digest = hashlib.sha256(json.dumps(stamp, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return 'youtube:upload:' + digest


def _session_url(url):
    parts = urllib.parse.urlsplit(url or '')
    if (parts.scheme != 'https' or parts.hostname != 'www.googleapis.com'
            or parts.port not in (None, 443) or parts.username or parts.password
            or parts.path != '/upload/youtube/v3/videos'):
        raise _Failure('YouTube не вернул допустимый адрес resumable upload.')
    return url


def _resume_offset(headers, total):
    value = headers.get('range')
    if not value:
        return 0
    found = re.fullmatch(r'(?:bytes=)?0-(\d+)', value.strip())
    if not found or not 0 < int(found[1]) + 1 <= total:
        raise _Failure('YouTube вернул неверный диапазон resumable upload; проверьте загрузку.')
    return int(found[1]) + 1


def _pause(attempt, receipt):
    delay = receipt.get('retry_after', 2 ** (attempt - 1))
    if delay > 60:
        raise _Failure('YouTube просит повторить загрузку позже.', True, receipt)
    if delay > 0:
        time.sleep(delay)


def _transfer(handle, total, url, access, metadata, key, *, resume=False):
    offset, failures, stalled = 0, 0, 0
    probe = resume
    while True:
        headers = {'Authorization': 'Bearer ' + access, 'Content-Type': 'video/mp4'}
        if probe:
            body = b''
            headers['Content-Range'] = f'bytes */{total}'
        else:
            handle.seek(offset)
            body = handle.read(min(CHUNK_SIZE, total - offset))
            if not body:
                raise _Failure('Файл ролика изменился или стал пустым во время загрузки.')
            headers['Content-Range'] = f'bytes {offset}-{offset + len(body) - 1}/{total}'
        headers['Content-Length'] = str(len(body))
        try:
            code, received, payload = _call('PUT', url, headers=headers, body=body, bucket='uploads')
        except _Failure as exc:
            if exc.receipt.get('http_status') in (404, 410):
                registry.kv_set(key, None)
                raise _Failure('Сессия загрузки YouTube истекла; нужна новая загрузка.', True,
                               {'reason': 'sessionExpired'}) from None
            if not exc.retryable:
                raise
            failures += 1
            if failures > RESUME_RETRIES:
                raise
            _pause(failures, exc.receipt)
            probe = True
            continue
        if code in (200, 201):
            result = _result(payload, metadata['status'])
            registry.kv_set(key, {'result': result})
            return result
        if code != 308:
            raise _Failure(f'YouTube вернул неожиданный ответ загрузки: HTTP {code}.')
        next_offset = _resume_offset(received, total)
        if not probe and next_offset > offset + len(body):
            raise _Failure('YouTube подтвердил больше байтов, чем отправлено; проверьте загрузку.')
        stalled = stalled + 1 if next_offset <= offset else 0
        if stalled > RESUME_RETRIES:
            raise _Failure('Загрузка YouTube не продвигается; сохранённую сессию можно продолжить.', True)
        if next_offset > offset:
            failures = 0
        offset = next_offset
        probe = offset == total
        if 'retry-after' in received:
            retry = _api_failure(429, {}, received).receipt
            _pause(1, retry)


UPDATE_COST = 50  # videos.update


def stage(fmt, item, account):
    """Owner 2026-11-19: upload the short before its slot as a private video; go_public() opens it at the slot.
    Owner 2026-11-20 «нужно через запланированную публикацию чтобы ролик там на самом ютуб обработался»: with
    item['publish_at'] (the slot) it goes up scheduled — YouTube Studio shows «Запланировано», YouTube processes it and
    opens it itself at that time; schedule() moves or takes the schedule off when the post changes. Without
    publish_at — private with no schedule, as before. Same contract as publish(); receipt['ready'] once YouTube has the
    video (and took the schedule). A repeated call returns the saved upload (publish() keys the session by file and
    metadata)."""
    private = dict(item) if isinstance(item, dict) else item
    if isinstance(private, dict):
        private['privacy_status'] = 'private'
    result = publish(fmt, private, account)
    receipt = result.get('receipt') or {}
    scheduled = bool(receipt.get('scheduled'))
    receipt = dict(receipt, stage=True, ready=bool(result.get('ok') and result.get('remote_id')), scheduled=scheduled,
                   publish_at=private.get('publish_at') if scheduled and isinstance(private, dict) else None)
    return dict(result, receipt=receipt)


LIST_COST = 1  # videos.list


def schedule(item, account, video_id, publish_at, *, dry_run=False):
    """Owner 2026-11-20: keep a short uploaded ahead in line with its post. publish_at (ISO) schedules it for that time,
    None takes the schedule off — private, nothing goes out by itself. A video already out (public) is never touched;
    a video deleted in YouTube Studio counts as done (receipt['gone']). One quick repeat on a temporary error."""
    if dry_run or common.dry_run():
        return {'ok': True, 'remote_id': video_id, 'permalink': None, 'error': None, 'retryable': False,
                'receipt': {'dry_run': True}}
    receipt = {'schedule': publish_at}
    try:
        if not isinstance(video_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', video_id):
            raise _Failure('Нет id заранее загруженного ролика YouTube.')
        synthetic = item.get('contains_synthetic_media', True) if isinstance(item, dict) else True
        if not isinstance(synthetic, bool):
            synthetic = True
        at = common.iso(common.parse(publish_at)) if publish_at else None
        _channel_id(account)

        def call(method, url, cost, body=None):
            for attempt in (1, 2):
                try:
                    _quota('general', cost)
                    access = _access_token(account)
                    _quota('general', cost, charge=True)
                    headers = {'Authorization': 'Bearer ' + access}
                    if body is not None:
                        headers.update({'Content-Type': 'application/json; charset=UTF-8',
                                        'Content-Length': str(len(body))})
                    return _call(method, url, bucket='general', body=body, headers=headers)
                except _Failure as exc:
                    if not exc.retryable or attempt == 2:
                        raise
                    _pause(attempt, exc.receipt)

        code, _, payload = call('GET', API + '/videos?part=status&id=' + video_id, LIST_COST)
        items = payload.get('items') if isinstance(payload, dict) else None
        if code == 200 and isinstance(items, list) and not items:
            return {'ok': True, 'remote_id': video_id, 'permalink': None, 'error': None, 'retryable': False,
                    'receipt': {**receipt, 'gone': True}}
        current = (items[0].get('status') if code == 200 and items and isinstance(items[0], dict) else None) or {}
        if code != 200 or not current:
            raise _Failure(f'YouTube не показал состояние заранее загруженного ролика: HTTP {code}.', True, receipt)
        receipt['before'] = {k: current[k] for k in ('privacyStatus', 'publishAt', 'uploadStatus') if k in current}
        if current.get('privacyStatus') != 'private':
            return {'ok': False, 'remote_id': video_id, 'permalink': None, 'retryable': False,
                    'error': 'Ролик уже не скрытый (вышел) — расписание не трогаю.',
                    'receipt': {**receipt, 'public': current.get('privacyStatus') == 'public'}}
        status = {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': synthetic}
        if at:
            status['publishAt'] = at
        body = json.dumps({'id': video_id, 'status': status}).encode('utf-8')
        code, _, payload = call('PUT', API + '/videos?part=status', UPDATE_COST, body)
        got = payload.get('status') if isinstance(payload, dict) and isinstance(payload.get('status'), dict) else {}
        receipt['video'] = {'id': video_id, 'status': {k: got[k] for k in ('privacyStatus', 'publishAt', 'uploadStatus')
                                                      if k in got}}
        if code != 200 or payload.get('id') != video_id:
            raise _Failure(f'YouTube не подтвердил расписание ролика: HTTP {code}.', True, receipt)
        try:
            same = (common.parse(got.get('publishAt')) == common.parse(at)) if at else not got.get('publishAt')
        except (TypeError, ValueError):
            same = False
        if got.get('privacyStatus') != 'private' or not same:
            raise _Failure('YouTube не принял расписание ролика; проверьте YouTube Studio.', False, receipt)
        return {'ok': True, 'remote_id': video_id, 'permalink': None, 'error': None, 'retryable': False,
                'receipt': receipt}
    except _Failure as exc:
        return {'ok': False, 'remote_id': None, 'permalink': None, 'error': str(exc),
                'retryable': exc.retryable, 'receipt': {**receipt, **exc.receipt}}


def go_public(item, account, video_id, *, dry_run=False, scheduled=False):
    """Owner 2026-11-19 «отложенная публикация нужна… чтобы ролики выходили в срок»: the publisher uploads the short
    ahead as private (publish() with privacy_status=private) and at the slot only switches it to public, so YouTube has
    processed it in HD before anyone sees it. Owner 2026-12-07: when scheduled=True (uploaded with publishAt), check
    videos.list (1 unit) first — if YouTube already flipped it to public on schedule, skip videos.update (50 units).
    videos.update replaces the whole status part: the AI label and the made-for-kids flag are sent again. One quick
    repeat on a temporary error; the publish() contract."""
    if dry_run or common.dry_run():
        return {'ok': True, 'remote_id': None, 'permalink': None, 'error': None,
                'retryable': False, 'receipt': {'dry_run': True, 'staged': True}}
    receipt = {'staged': True}
    try:
        if not isinstance(video_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', video_id):
            raise _Failure('Нет id заранее загруженного ролика YouTube.')
        synthetic = item.get('contains_synthetic_media', True) if isinstance(item, dict) else True
        if not isinstance(synthetic, bool):
            raise _Failure('contains_synthetic_media YouTube должен быть true или false.')
        _channel_id(account)
        if scheduled:
            for attempt in (1, 2):
                try:
                    _quota('general', LIST_COST)
                    access = _access_token(account)
                    _quota('general', LIST_COST, charge=True)
                    code, _, payload = _call('GET', API + '/videos?part=status&id=' + video_id, bucket='general',
                                             headers={'Authorization': 'Bearer ' + access})
                    break
                except _Failure as exc:
                    if not exc.retryable or attempt == 2:
                        raise
                    _pause(attempt, exc.receipt)
            items = payload.get('items') if isinstance(payload, dict) else None
            if code == 200 and isinstance(items, list):
                if not items:
                    raise _Failure('Заранее загруженный ролик удалён в YouTube Studio.', False, receipt)
                current = (items[0].get('status') if isinstance(items[0], dict) else None) or {}
                receipt['video'] = {'id': video_id, 'status': {k: current[k] for k in (
                    'privacyStatus', 'publishAt', 'uploadStatus', 'containsSyntheticMedia', 'selfDeclaredMadeForKids')
                    if k in current}}
                if current.get('uploadStatus') in ('failed', 'rejected', 'deleted'):
                    raise _Failure('YouTube не обработал заранее загруженный ролик. Проверьте YouTube Studio.',
                                   False, receipt)
                if current.get('privacyStatus') == 'public':
                    receipt['scheduled_opened'] = True
                    return {'ok': True, 'remote_id': video_id,
                            'permalink': 'https://www.youtube.com/shorts/' + video_id,
                            'error': None, 'retryable': False, 'receipt': receipt}
        body = json.dumps({'id': video_id, 'status': {
            'privacyStatus': 'public', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': synthetic}}
        ).encode('utf-8')
        for attempt in (1, 2):
            try:
                _quota('general', UPDATE_COST)
                access = _access_token(account)
                _quota('general', UPDATE_COST, charge=True)
                code, _, payload = _call('PUT', API + '/videos?part=status', bucket='general', body=body, headers={
                    'Authorization': 'Bearer ' + access, 'Content-Type': 'application/json; charset=UTF-8',
                    'Content-Length': str(len(body))})
                break
            except _Failure as exc:
                if not exc.retryable or attempt == 2:
                    raise
                _pause(attempt, exc.receipt)
        status = payload.get('status') if isinstance(payload.get('status'), dict) else {}
        receipt['video'] = {'id': video_id, 'status': {k: status[k] for k in (
            'privacyStatus', 'publishAt', 'uploadStatus', 'containsSyntheticMedia', 'selfDeclaredMadeForKids')
            if k in status}}
        if code != 200 or payload.get('id') != video_id:
            raise _Failure(f'YouTube не подтвердил публикацию заранее загруженного ролика: HTTP {code}.', True, receipt)
        if status.get('uploadStatus') in ('failed', 'rejected', 'deleted'):
            raise _Failure('YouTube не обработал заранее загруженный ролик. Проверьте YouTube Studio.', False, receipt)
        if status.get('privacyStatus') != 'public':
            raise _Failure('YouTube оставил заранее загруженный ролик приватным: проект Google не прошёл аудит '
                           'или ограничены настройки канала. Проверьте YouTube Studio.', False, receipt)
        return {'ok': True, 'remote_id': video_id, 'permalink': 'https://www.youtube.com/shorts/' + video_id,
                'error': None, 'retryable': False, 'receipt': receipt}
    except _Failure as exc:
        return {'ok': False, 'remote_id': None, 'permalink': None, 'error': str(exc),
                'retryable': exc.retryable, 'receipt': {**receipt, **exc.receipt}}


def publish(fmt, item, account, *, dry_run=False):
    if fmt not in FORMATS:
        return {'ok': False, 'remote_id': None, 'permalink': None,
                'error': 'YouTube поддерживает только формат shorts.', 'retryable': False, 'receipt': {}}
    # This branch precedes file, token and registry access.
    if dry_run or common.dry_run():
        return {'ok': True, 'remote_id': None, 'permalink': None, 'error': None,
                'retryable': False, 'receipt': {'dry_run': True, 'format': fmt}}
    try:
        metadata = _metadata(item)
        _channel_id(account)
        path = Path(item.get('video') or '').resolve()
        with path.open('rb') as handle:
            stat = path.stat()
            if not path.is_file() or stat.st_size <= 0:
                raise _Failure('Нет непустого файла ролика YouTube.')
            key = _session_key(account, path, stat, metadata)
            with common.lock('youtube-upload-' + key.rsplit(':', 1)[1], wait=True):
                saved = registry.kv_get(key, {}) or {}
                if saved.get('result'):
                    return saved['result']
                resume = bool(saved.get('url'))
                if not resume:
                    _quota('uploads', INSERT_COST)
                    _quota('general', 1)
                access = _access_token(account)
                if resume:
                    url = _session_url(saved['url'])
                else:
                    _check_channel(account, access)
                    _quota('uploads', INSERT_COST, charge=True)
                    body = json.dumps(metadata, ensure_ascii=False).encode('utf-8')
                    headers = {'Authorization': 'Bearer ' + access,
                               'Content-Type': 'application/json; charset=UTF-8',
                               'Content-Length': str(len(body)), 'X-Upload-Content-Length': str(stat.st_size),
                               'X-Upload-Content-Type': 'video/mp4'}
                    code, received, _ = _call('POST', UPLOAD, headers=headers, body=body, bucket='uploads')
                    if code not in (200, 201):
                        raise _Failure(f'YouTube не создал сессию загрузки: HTTP {code}.')
                    url = _session_url(received.get('location'))
                    registry.kv_set(key, {'url': url, 'created_at': common.iso()})
                return _transfer(handle, stat.st_size, url, access, metadata, key, resume=resume)
    except _Failure as exc:
        return {'ok': False, 'remote_id': None, 'permalink': None, 'error': str(exc),
                'retryable': exc.retryable, 'receipt': exc.receipt}
    except (OSError, ValueError, TypeError):
        return {'ok': False, 'remote_id': None, 'permalink': None,
                'error': 'Не удалось прочитать файл или настройки загрузки YouTube.',
                'retryable': False, 'receipt': {}}
