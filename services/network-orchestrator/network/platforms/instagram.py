"""Publish video carousels and reels through Meta's official Instagram Platform API.

Owner 2026-10-11/12: official APIs only; the pilot has 12-second silent 1080x1350
carousel slides and a daily reel. Facebook Login supports local resumable uploads;
Instagram Login uses public URLs until its upload support is documented clearly.
Prepared media already passed media_prep; this adapter checks files and captions.
Tokens come only from auth: prefer the Page token for Facebook Login, falling back
on access_token when the Page field is empty (the media reference supports User
tokens too). Checkpoints contain IDs, never tokens or upload URLs.
"""
import datetime as dt
import hashlib
import importlib
import ipaddress
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

from network import common

FORMATS = ('carousel', 'reels', 'trial_reels')
API_VERSION = 'v25.0'
WAIT_SECONDS = 900
POLL_SECONDS = 60
# 2026-10-28: Meta reported a bare ERROR for slide 4 of a carousel that read FINISHED later; the post was lost.
ERROR_CHECKS = 3
# 2026-12-07: Meta returned HTTP 500 (code 2) 5x for wedged trial containers that stayed FINISHED.
# After this many server errors on media_publish, if a retry still reads FINISHED (not PUBLISHED),
# discard the wedged container and create a fresh one (capped at MAX_PUBLISH_RECREATES).
PUBLISH_RECREATE_AFTER = 2
MAX_PUBLISH_RECREATES = 1
CHUNK_BYTES = 1024 * 1024
TEMPORARY_SUBCODES = {2207001, 2207003, 2207008, 2207020, 2207027, 2207032, 2207053}
PERMANENT_SUBCODES = {2207004, 2207005, 2207006, 2207009, 2207010, 2207023, 2207026,
                     2207028, 2207040, 2207050, 2207051, 2207052, 2207057}


class Failure(Exception):
    def __init__(self, message, retryable=False, *, seconds=None, details=None, uncertain=False):
        super().__init__(message)
        self.retryable = retryable
        self.seconds = seconds
        self.details = details or {}
        self.uncertain = uncertain


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Do not forward Authorization to a redirect target.


def _number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _retry_after(value):
    seconds = _number(value)
    if seconds > 0:
        return seconds
    try:
        return max(1, int((parsedate_to_datetime(value) - common.now()).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def _request(method, url, *, token, params=None, data=None, headers=None, timeout=30):
    """All HTTP goes here; data may be a bounded iterator for a local video."""
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc not in
            ('graph.instagram.com', 'graph.facebook.com', 'rupload.facebook.com') or
            parsed.query or parsed.fragment):
        raise Failure('Недопустимый адрес API Instagram.')
    request_headers = {'Authorization': f'Bearer {token}'}
    request_headers.update(headers or {})
    if method == 'GET':
        url += '?' + urllib.parse.urlencode(params or {})
    elif data is None:
        data = urllib.parse.urlencode(params or {}).encode('utf-8')
        request_headers['Content-Type'] = 'application/x-www-form-urlencoded'
    req = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as response:
            payload = json.loads(response.read(1024 * 1024).decode('utf-8'))
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read(1024 * 1024).decode('utf-8'))
        except (ValueError, UnicodeError):
            payload = {}
        finally:
            exc.close()
        if not isinstance(payload, dict):
            payload = {}
        payload['_http_status'] = exc.code
        payload['_retry_after'] = _retry_after(exc.headers.get('Retry-After')) if exc.headers else None
    if not isinstance(payload, dict):
        raise Failure('Instagram вернул непонятный ответ; повторить через 1 минуту.', True, seconds=60)
    return payload


def _api_error(payload):
    status = _number(payload.get('_http_status'))
    error = payload.get('error')
    debug = payload.get('debug_info')
    if not isinstance(error, dict):
        error = {}
    if not isinstance(debug, dict):
        debug = {}
    if not error and not debug and status < 400 and payload.get('success') is not False:
        return
    code = _number(error.get('code'))
    subcode = _number(error.get('error_subcode'))
    details = {k: v for k, v in {'http_status': status, 'error_code': code,
                                'error_subcode': subcode}.items() if v}
    # Raw Meta messages may contain tokens or signed URLs. Never return them.
    hint = str(error.get('message', '')).lower()
    if subcode == 2207042 or code == 9:
        seconds = payload.get('_retry_after') or 86400
        raise Failure(f'Лимит публикаций Instagram; повторить через {seconds} с.', True,
                      seconds=seconds, details=details)
    if code in (102, 190) or status == 401:
        raise Failure('Токен Instagram недействителен; подключите аккаунт заново.', details=details)
    if subcode == 2207081:
        raise Failure('Недостаточно подписчиков для пробного рилса Instagram (порог Meta — 200).', details=details)
    if code in (10, 200, 294) or status == 403:
        raise Failure('Нет прав Instagram; проверьте разрешения и подключение аккаунта.', details=details)
    if subcode in PERMANENT_SUBCODES:
        raise Failure('Instagram отклонил формат или ограничил аккаунт; проверьте доступ и медиа.',
                      details=details)
    retryable = (status == 429 or status >= 500 or subcode in TEMPORARY_SUBCODES or
                 code in (-2, -1, 1, 2, 4, 17, 32, 341, 613) or
                 error.get('is_transient') is True or debug.get('retriable') is True or
                 'try again' in hint or 'temporar' in hint or 'please wait' in hint or
                 'попробуйте позже' in hint)
    seconds = (payload.get('_retry_after') or 60) if retryable else None
    message = (f'Временная ошибка Instagram; повторить через {seconds} с.' if retryable else
               'Instagram отклонил запрос; проверьте параметры, доступ и формат.')
    raise Failure(message, retryable, seconds=seconds, details=details, uncertain=status >= 500)


def _call(method, url, credentials, deadline=None, **kwargs):
    timeout = kwargs.pop('timeout', 30)
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Failure('Обработка Instagram не завершилась за 15 минут; повторить через 5 минут.',
                          True, seconds=300)
        timeout = min(timeout, remaining)
    try:
        payload = _request(method, url, token=credentials['access_token'], timeout=timeout, **kwargs)
    except Failure:
        raise
    except (OSError, urllib.error.URLError, ValueError, UnicodeError):
        raise Failure('Нет ответа Instagram; повторить через 1 минуту.', True, seconds=60,
                      uncertain=True) from None
    if not isinstance(payload, dict):
        raise Failure('Instagram вернул непонятный ответ; повторить через 1 минуту.', True,
                      seconds=60, uncertain=True)
    _api_error(payload)
    return payload


def _token(account_id):
    try:
        auth = importlib.import_module('network.auth')
    except ImportError:
        raise Failure('Модуль auth ещё не установлен; подключите задачу auth.') from None
    return auth.token('instagram', account_id)


def _credentials(account):
    if not isinstance(account, dict) or not isinstance(account.get('id'), str):
        raise Failure('Не задан id карточки аккаунта Instagram.')
    try:
        credentials = _token(account['id'])
    except Failure:
        raise
    except (OSError, ValueError):
        raise Failure('Не удалось прочитать доступ Instagram; подключите аккаунт заново.') from None
    if not isinstance(credentials, dict):
        raise Failure('Нет токена Instagram; подключите аккаунт.')
    credentials = dict(credentials)
    api = credentials.get('api', 'instagram')
    hosts = {
        'instagram': 'graph.instagram.com', 'instagram_login': 'graph.instagram.com',
        'instagram-login': 'graph.instagram.com', 'graph.instagram.com': 'graph.instagram.com',
        'facebook': 'graph.facebook.com', 'facebook_login': 'graph.facebook.com',
        'facebook-login': 'graph.facebook.com', 'graph.facebook.com': 'graph.facebook.com',
    }
    if not isinstance(api, str) or api not in hosts:
        raise Failure('Неизвестный вариант API Instagram в токене: нужен instagram или facebook.')
    credentials['host'] = hosts[api]
    # The publishing guide uses Page tokens; endpoint references also allow User tokens.
    access_token = credentials.get('page_access_token') if credentials['host'] == 'graph.facebook.com' else None
    if access_token is None or (isinstance(access_token, str) and not access_token.strip()):
        access_token = credentials.get('access_token')
    if access_token is None or (isinstance(access_token, str) and not access_token.strip()):
        raise Failure('Нет токена Instagram; подключите аккаунт.')
    if (not isinstance(access_token, str) or '\n' in access_token or '\r' in access_token
            or access_token != access_token.strip()):
        raise Failure('Некорректный токен Instagram; подключите аккаунт заново.')
    credentials['access_token'] = access_token
    _id(credentials.get('user_id'))
    expires_at = credentials.get('expires_at')
    if expires_at is not None:
        try:
            expires = common.parse(expires_at)
            if expires <= common.now():
                raise Failure('Токен Instagram просрочен; подключите аккаунт заново.',
                              details={'expires_at': common.iso(expires)})
            credentials['expires_at'] = common.iso(expires)
        except (TypeError, ValueError, OverflowError):
            raise Failure('Некорректный срок токена Instagram; подключите аккаунт заново.') from None
    credentials['base'] = f"https://{credentials['host']}/{API_VERSION}"
    credentials['user_id'] = str(credentials['user_id'])
    platform = account.get('platforms', {}).get('instagram', {})
    expected_id = platform.get('user_id')
    if expected_id is not None and str(expected_id) != credentials['user_id']:
        raise Failure('user_id Instagram не совпадает с карточкой; проверьте подключение.')
    return credentials


def _id(value):
    value = str(value or '')
    if not re.fullmatch(r'[0-9]+', value):
        raise Failure('Instagram не вернул корректный id; проверьте подключение и ответ API.')
    return value


def _profile(account, credentials, deadline=None):
    instagram_login = credentials['host'] == 'graph.instagram.com'
    endpoint = 'me' if instagram_login else credentials['user_id']
    fields = 'user_id,username' if instagram_login else 'id,username'
    profile = _call('GET', f"{credentials['base']}/{endpoint}", credentials, deadline,
                    params={'fields': fields})
    if isinstance(profile.get('data'), list) and profile['data']:
        profile = profile['data'][0]
    if not isinstance(profile, dict):
        raise Failure('Instagram не вернул профиль аккаунта.')
    remote_id = profile.get('user_id') if instagram_login else profile.get('id')
    if str(remote_id) != credentials['user_id']:
        raise Failure('Профиль Instagram не совпадает с user_id токена.')
    expected = account.get('platforms', {}).get('instagram', {}).get('username') or account.get('nick')
    actual = profile.get('username')
    if not isinstance(expected, str) or not isinstance(actual, str) or not expected:
        raise Failure('В карточке или ответе Instagram отсутствует имя аккаунта.')
    if expected.lstrip('@').casefold() != actual.casefold():
        raise Failure('Имя Instagram не совпадает с карточкой; проверьте подключение.')


def check_access(account):
    """A single cheap profile request, after local expiry and identity checks."""
    credentials = {}
    try:
        credentials = _credentials(account)
        if common.dry_run():
            raise Failure('NET_DRY_RUN: сетевая проверка доступа Instagram отключена.')
        _profile(account, credentials)
        return {'ok': True, 'error': None, 'expires_at': credentials.get('expires_at')}
    except Failure as exc:
        return {'ok': False, 'error': str(exc),
                'expires_at': credentials.get('expires_at') or exc.details.get('expires_at'),
                'retryable': exc.retryable}


def _picture(path):
    return Path(path).suffix.lower() in ('.jpg', '.jpeg')


def _file(value, *, cover=False, carousel=False):
    if not isinstance(value, (str, Path)) or not str(value):
        raise Failure('Не указан локальный файл Instagram.')
    path = Path(value)
    picture = _picture(path)
    if carousel and picture:  # owner 2026-10-28: the carousel cover goes out as a picture
        cover = True
    extensions = ('.jpg', '.jpeg') if cover else ('.mp4',)
    if path.suffix.lower() not in extensions:
        raise Failure('Обложка Instagram должна быть JPEG.' if cover else 'Видео Instagram должно быть MP4.')
    try:
        if not path.is_file():
            raise OSError()
        size = path.stat().st_size
        with path.open('rb') as handle:
            if not handle.read(1):
                raise OSError()
    except OSError:
        raise Failure('Локальный файл Instagram отсутствует, пуст или недоступен.') from None
    maximum = 8 * 1024 * 1024 if cover else (100 if carousel else 300) * 1024 * 1024
    if size > maximum:
        raise Failure(f'Файл Instagram превышает лимит {maximum // (1024 * 1024)} МБ.')
    return path


def _validate(fmt, item):
    if fmt not in FORMATS:
        raise Failure('Instagram поддерживает только carousel, reels и trial_reels.')
    if not isinstance(item, dict) or not isinstance(item.get('caption'), str):
        raise Failure('Не задана подпись Instagram.')
    caption = item['caption']
    if len(caption) > 2200:
        raise Failure('Подпись Instagram длиннее 2200 знаков.')
    if len(re.findall(r'#\w+', caption)) > 30:
        raise Failure('В подписи Instagram больше 30 хэштегов.')
    if len(re.findall(r'(?<![\w@])@[A-Za-z0-9_.]+', caption)) > 20:
        raise Failure('В подписи Instagram больше 20 упоминаний.')
    if fmt == 'carousel':
        items = item.get('items')
        if not isinstance(items, (list, tuple)) or not 2 <= len(items) <= 10:
            raise Failure('В карусели Instagram должно быть от 2 до 10 слайдов.')
        files = [_file(value, carousel=True) for value in items]
        cover = None  # Carousel thumbnails come from the videos.
    else:
        files = [_file(item.get('video'))]
        cover = _file(item['cover'], cover=True) if item.get('cover') is not None else None
    return files, cover


def _public_url(path, *, required=False):
    base = common.config().get('instagram_public_media_base_url')
    if not base:
        if required:
            raise Failure('Instagram Login требует публичные видео: настройте '
                          'instagram_public_media_base_url или подключите Facebook Login для локальной загрузки.')
        return None
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise Failure('instagram_public_media_base_url должен быть публичным HTTPS-адресом.')
    if parsed.hostname.lower() in ('localhost', 'localhost.localdomain') or parsed.hostname.endswith('.local'):
        raise Failure('Адрес медиа Instagram должен быть доступен из интернета.')
    try:
        if not ipaddress.ip_address(parsed.hostname).is_global:
            raise Failure('Адрес медиа Instagram должен быть доступен из интернета.')
    except ValueError:
        pass
    try:
        relative = path.resolve().relative_to(common.RELEASES.resolve())
    except ValueError:
        if required:
            raise Failure('Публичные медиа Instagram должны лежать внутри common.RELEASES.') from None
        return None
    return base.rstrip('/') + '/' + urllib.parse.quote(relative.as_posix(), safe='/')


def _chunks(path, size, deadline):
    sent = 0
    with path.open('rb') as handle:
        while sent < size:
            if time.monotonic() >= deadline:
                raise Failure('Загрузка Instagram превысила 15 минут; повторить через 5 минут.',
                              True, seconds=300, uncertain=True)
            chunk = handle.read(min(CHUNK_BYTES, size - sent))
            if not chunk:
                raise Failure('Видео Instagram изменилось во время загрузки.')
            sent += len(chunk)
            yield chunk
        if handle.read(1):
            raise Failure('Видео Instagram изменилось во время загрузки.')


def _limit(credentials, deadline, receipt):
    payload = _call('GET', f"{credentials['base']}/{credentials['user_id']}/content_publishing_limit",
                    credentials, deadline, params={'fields': 'quota_usage,config'})
    rows = payload.get('data')
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise Failure('Instagram не вернул лимит публикаций; повторить через 1 минуту.', True, seconds=60)
    row = rows[0]
    settings = row.get('config') or row.get('rate_limit_settings') or {}
    total = _number(settings.get('quota_total'), 50)
    duration = _number(settings.get('quota_duration'), 86400)
    usage = _number(row.get('quota_usage'), -1)
    if total <= 0 or duration <= 0 or usage < 0:
        raise Failure('Instagram вернул некорректный лимит; повторить через 1 минуту.', True, seconds=60)
    receipt['quota'] = {'usage': usage, 'total': total, 'duration_seconds': duration}
    if usage >= total:
        raise Failure(f'Лимит Instagram {usage}/{total}; повторить через {duration // 3600} ч.',
                      True, seconds=duration)


def _wait(container_id, credentials, deadline):
    """A container in ERROR raises with details container_status; publish() never reuses it."""
    errors = 0
    while True:
        status = _call('GET', f"{credentials['base']}/{container_id}", credentials, deadline,
                       params={'fields': 'status_code,status'})
        code = status.get('status_code')
        if code == 'FINISHED':
            return
        if code == 'ERROR':
            raw_status = str(status.get('status', ''))
            match = re.search(r'\b(220[0-9]{4})\b', raw_status)
            subcode = _number(match.group(1)) if match else 0
            if subcode:
                try:
                    _api_error({'error': {'error_subcode': subcode}})
                except Failure as exc:
                    exc.details['container_status'] = 'ERROR'
                    raise
            # No code: re-read a few times, then upload this video again on the publisher's retry.
            errors += 1
            if errors >= ERROR_CHECKS:
                raise Failure('Instagram не обработал видео; при повторе оно загрузится заново.',
                              True, seconds=600, details={'container_status': 'ERROR'})
        if code == 'EXPIRED':
            raise Failure('Контейнер Instagram истёк; повторить загрузку через 1 минуту.',
                          True, seconds=60, details={'error_subcode': 2207020})
        if code == 'PUBLISHED':
            raise Failure('Контейнер уже опубликован, но id публикации неизвестен; '
                          'проверьте Instagram перед повтором.', details={'publication_uncertain': True})
        if code not in ('IN_PROGRESS', 'ERROR'):
            raise Failure('Instagram вернул неизвестный статус; повторить через 1 минуту.',
                          True, seconds=60)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Failure('Обработка Instagram не завершилась за 15 минут; повторить через 5 минут.',
                          True, seconds=300)
        time.sleep(min(POLL_SECONDS, remaining))


def _checkpoint_path(fmt, files, cover, item, account, credentials):
    stamps = [(str(path.resolve()), path.stat().st_size, path.stat().st_mtime_ns)
              for path in files + ([cover] if cover else [])]
    fingerprint = json.dumps([account['id'], credentials['user_id'], credentials['host'], fmt,
                              stamps, item['caption'], item.get('thumb_offset', 0)],
                             ensure_ascii=False).encode('utf-8')
    return common.STATE / 'instagram-publish' / (hashlib.sha256(fingerprint).hexdigest() + '.json')


def _new_video(path, params, credentials, deadline, state, save):
    local_upload = credentials['host'] == 'graph.facebook.com'
    params = dict(params)
    params.update({'upload_type': 'resumable'} if local_upload else {'video_url': _public_url(path, required=True)})
    response = _call('POST', f"{credentials['base']}/{credentials['user_id']}/media",
                     credentials, deadline, params=params)
    container_id = _id(response.get('id'))
    record = {'id': container_id, 'uploaded': not local_upload}
    state.append(record)
    save()
    return record


def _new_picture(path, credentials, deadline, state, save):
    response = _call('POST', f"{credentials['base']}/{credentials['user_id']}/media", credentials, deadline,
                     params={'image_url': _public_url(path, required=True), 'is_carousel_item': 'true'})
    record = {'id': _id(response.get('id')), 'uploaded': True}
    state.append(record)
    save()
    return record


def _upload(path, record, credentials, deadline, save):
    if record.get('uploaded'):
        return
    size = path.stat().st_size
    uri = f'https://rupload.facebook.com/ig-api-upload/{API_VERSION}/{_id(record["id"])}'
    response = _call('POST', uri, credentials, deadline, data=_chunks(path, size, deadline),
                     headers={'Authorization': f'OAuth {credentials["access_token"]}',
                              'offset': '0', 'file_size': str(size), 'Content-Length': str(size),
                              'Content-Type': 'application/octet-stream'}, timeout=120)
    if response.get('success') is not True:
        raise Failure('Instagram не подтвердил загрузку; повторить через 1 минуту.', True, seconds=60)
    record['uploaded'] = True
    save()


def _result(ok, receipt, *, remote_id=None, permalink=None, error=None, retryable=False):
    return {'ok': ok, 'remote_id': remote_id, 'permalink': permalink, 'error': error,
            'retryable': retryable, 'receipt': receipt}


def _reel_params(item, cover, receipt, *, fmt='reels'):
    thumb_offset = item.get('thumb_offset', 0)
    if isinstance(thumb_offset, bool) or not isinstance(thumb_offset, int) or thumb_offset < 0:
        raise Failure('thumb_offset Instagram должен быть целым числом миллисекунд от 0.')
    cover_url = _public_url(cover) if cover else None
    if cover and not cover_url:
        receipt['cover_source'] = 'video_frame'
        receipt['cover_note'] = 'Локальная обложка недоступна Meta; используется кадр thumb_offset.'
    elif cover_url:
        receipt['cover_source'] = 'public_cover'
    if fmt == 'trial_reels':
        strategy = str(item.get('graduation_strategy') or 'MANUAL').upper()
        if strategy not in ('MANUAL', 'SS_PERFORMANCE'):
            raise Failure('Неверная стратегия пробного рилса: нужна MANUAL или SS_PERFORMANCE.')
        params = {'media_type': 'REELS', 'caption': item['caption'], 'is_ai_generated': 'true',
                  'trial_params': json.dumps({'graduation_strategy': strategy})}
        receipt['trial'] = True
        receipt['graduation_strategy'] = strategy
    else:
        params = {'media_type': 'REELS', 'caption': item['caption'], 'share_to_feed': 'true', 'is_ai_generated': 'true'}
    params.update({'cover_url': cover_url} if cover_url else {'thumb_offset': str(thumb_offset)})
    return params


def stage(fmt, item, account):
    """Owner 2026-11-19 «отложенная публикация нужна… чтобы ролики выходили в срок»: upload a reel before its slot.

    Creates the container and uploads the video into the same checkpoint publish() reads, then reads the processing
    status once (no waiting). At the slot publish() finds the processed container and only calls media_publish.
    Nothing is published here. The publish() contract; receipt['ready'] is True once Meta reports FINISHED."""
    receipt = {'at': common.iso(), 'format': fmt, 'api_version': API_VERSION, 'stage': True}
    try:
        if fmt not in ('reels', 'trial_reels'):
            raise Failure('Заранее загружаются только рилсы Instagram.')
        files, cover = _validate(fmt, item)
        if common.dry_run():
            receipt['dry_run'] = True
            return _result(True, receipt)
        credentials = _credentials(account)
        receipt['api'] = 'facebook' if credentials['host'] == 'graph.facebook.com' else 'instagram'
        if receipt['api'] == 'instagram':
            _public_url(files[0], required=True)
        params = _reel_params(item, cover, receipt, fmt=fmt)
        checkpoint = _checkpoint_path(fmt, files, cover, item, account, credentials)
        try:
            state = json.loads(checkpoint.read_text(encoding='utf-8')) if checkpoint.exists() else {}
        except (ValueError, UnicodeError):
            raise Failure('Повреждена квитанция Instagram; проверьте состояние перед повтором.') from None
        if not isinstance(state, dict) or not isinstance(state.get('children', []), list):
            raise Failure('Повреждена квитанция Instagram; проверьте состояние перед повтором.')
        if state.get('remote_id') or state.get('publishing'):
            receipt['published'] = True  # publish() already owns this checkpoint
            return _result(True, receipt, remote_id=state.get('remote_id'))
        if state:
            created = common.parse(state.get('created_at'))
            if created and (common.now() - created).total_seconds() >= 86400:
                state = {}
        state.setdefault('created_at', common.iso())
        state.setdefault('children', [])
        save = lambda: common.write_json(checkpoint, state)
        deadline = time.monotonic() + WAIT_SECONDS
        if not state['children']:
            _new_video(files[0], params, credentials, deadline, state['children'], save)
        record = state['children'][0]
        _upload(files[0], record, credentials, deadline, save)
        state['container_id'] = record['id']
        save()
        receipt['container_id'] = record['id']
        status = _call('GET', f"{credentials['base']}/{record['id']}", credentials, deadline,
                       params={'fields': 'status_code,status'})
        code = status.get('status_code')
        receipt['container_status'] = code if isinstance(code, str) else None
        if code == 'ERROR':
            # A bare ERROR has turned FINISHED later (2026-10-28): drop the container only after ERROR_CHECKS reads.
            state['stage_errors'] = int(state.get('stage_errors', 0)) + 1
            if state['stage_errors'] >= ERROR_CHECKS:
                state['children'] = []
                state.pop('container_id', None)
                state.pop('stage_errors', None)
            save()
        elif code == 'EXPIRED':
            state['children'] = []
            state.pop('container_id', None)
            save()
        receipt['ready'] = code == 'FINISHED'
        return _result(True, receipt)
    except Failure as exc:
        receipt.update(exc.details)
        return _result(False, receipt, error=str(exc), retryable=exc.retryable)
    except (OSError, TypeError, ValueError):
        return _result(False, receipt, error='Не удалось прочитать или сохранить состояние Instagram; '
                                             'проверьте файлы и права.', retryable=False)


def publish(fmt, item, account, *, dry_run=False):
    """Upload, wait within one 15-minute budget, publish once, then read permalink."""
    receipt = {'at': common.iso(), 'format': fmt, 'api_version': API_VERSION}
    state = {}
    checkpoint = None
    try:
        files, cover = _validate(fmt, item)
        receipt.update(files_count=len(files), caption_chars=len(item['caption']))
        if dry_run or common.dry_run():
            receipt['dry_run'] = True
            return _result(True, receipt)
        credentials = _credentials(account)
        receipt['api'] = 'facebook' if credentials['host'] == 'graph.facebook.com' else 'instagram'
        # Resolve URL requirements before creating any remote containers.
        for path in files:  # pictures go by a public URL with either login: Meta has no local picture upload
            if receipt['api'] == 'instagram' or _picture(path):
                _public_url(path, required=True)
        thumb_offset = item.get('thumb_offset', 0)
        if isinstance(thumb_offset, bool) or not isinstance(thumb_offset, int) or thumb_offset < 0:
            raise Failure('thumb_offset Instagram должен быть целым числом миллисекунд от 0.')
        cover_url = _public_url(cover) if cover else None
        if cover and not cover_url:
            receipt['cover_source'] = 'video_frame'
            receipt['cover_note'] = 'Локальная обложка недоступна Meta; используется кадр thumb_offset.'
        elif cover_url:
            receipt['cover_source'] = 'public_cover'
        checkpoint = _checkpoint_path(fmt, files, cover, item, account, credentials)
        try:
            state = json.loads(checkpoint.read_text(encoding='utf-8')) if checkpoint.exists() else {}
        except (ValueError, UnicodeError):
            raise Failure('Повреждена квитанция Instagram; проверьте состояние перед повтором.') from None
        if not isinstance(state, dict) or not isinstance(state.get('children', []), list):
            raise Failure('Повреждена квитанция Instagram; проверьте состояние перед повтором.')
        if state.get('permalink') and state.get('remote_id'):
            receipt.update(container_id=state.get('container_id'), resumed=True)
            return _result(True, receipt, remote_id=state['remote_id'], permalink=state['permalink'])
        if state and not state.get('remote_id') and not state.get('publishing'):
            created = common.parse(state.get('created_at'))
            if created and (common.now() - created).total_seconds() >= 86400:
                state = {}
        state.setdefault('created_at', common.iso())
        state.setdefault('children', [])
        save = lambda: common.write_json(checkpoint, state)
        deadline = time.monotonic() + WAIT_SECONDS
        if not state.get('remote_id'):
            _profile(account, credentials, deadline)
            _limit(credentials, deadline, receipt)
            if fmt == 'carousel':
                for index, path in enumerate(files):
                    if index >= len(state['children']) and _picture(path):
                        _new_picture(path, credentials, deadline, state['children'], save)
                    elif index >= len(state['children']):
                        _new_video(path, {'media_type': 'VIDEO', 'is_carousel_item': 'true'},
                                   credentials, deadline, state['children'], save)
                    record = state['children'][index]
                    _upload(path, record, credentials, deadline, save)
                    try:
                        _wait(record['id'], credentials, deadline)
                    except Failure as exc:
                        if exc.details.get('container_status') == 'ERROR':
                            del state['children'][index:]  # the retry uploads this slide anew
                            save()
                        raise
                if not state.get('container_id'):
                    response = _call('POST', f"{credentials['base']}/{credentials['user_id']}/media",
                                     credentials, deadline, params={
                                         'media_type': 'CAROUSEL', 'caption': item['caption'],
                                         'children': ','.join(child['id'] for child in state['children']),
                                         'is_ai_generated': 'true'})
                    state['container_id'] = _id(response.get('id'))
                    save()
            else:
                params = _reel_params(item, cover, receipt, fmt=fmt)
                if not state['children']:
                    _new_video(files[0], params, credentials, deadline, state['children'], save)
                record = state['children'][0]
                _upload(files[0], record, credentials, deadline, save)
                state['container_id'] = record['id']
                save()
            def wait_ready():
                receipt['container_id'] = state['container_id']
                try:
                    _wait(state['container_id'], credentials, deadline)
                except Failure as exc:
                    if exc.details.get('container_status') == 'ERROR':
                        # The retry builds a new carousel from the finished slides or uploads the reel anew.
                        state.pop('container_id', None)
                        state['publishing'] = False
                        state.pop('publish_errors', None)
                        if fmt != 'carousel':
                            state['children'] = []
                        save()
                    raise

            wait_ready()
            if (int(state.get('publish_errors', 0)) >= PUBLISH_RECREATE_AFTER
                    and int(state.get('recreated_count', 0)) < MAX_PUBLISH_RECREATES):
                # Container stayed FINISHED (not PUBLISHED) after repeated server errors on media_publish.
                receipt['previous_container_id'] = state.get('container_id')
                receipt['container_recreated'] = True
                state.pop('container_id', None)
                state['publishing'] = False
                state['publish_errors'] = 0
                state['recreated_count'] = int(state.get('recreated_count', 0)) + 1
                state['created_at'] = common.iso()
                if fmt == 'carousel':
                    save()
                    response = _call('POST', f"{credentials['base']}/{credentials['user_id']}/media",
                                     credentials, deadline, params={
                                         'media_type': 'CAROUSEL', 'caption': item['caption'],
                                         'children': ','.join(child['id'] for child in state['children']),
                                         'is_ai_generated': 'true'})
                    state['container_id'] = _id(response.get('id'))
                    save()
                else:
                    state['children'] = []
                    save()
                    _new_video(files[0], params, credentials, deadline, state['children'], save)
                    record = state['children'][0]
                    _upload(files[0], record, credentials, deadline, save)
                    state['container_id'] = record['id']
                    save()
                wait_ready()
            state['publishing'] = True
            save()  # Keep the same container after an ambiguous transport failure.
            try:
                response = _call('POST', f"{credentials['base']}/{credentials['user_id']}/media_publish",
                                 credentials, deadline, params={'creation_id': state['container_id']})
                state['remote_id'] = _id(response.get('id'))
                state.pop('publish_errors', None)
            except Failure as exc:
                server_err = (exc.details.get('http_status', 0) >= 500
                              or exc.details.get('error_code') in (1, 2))
                if not exc.uncertain:
                    state['publishing'] = False
                if server_err:
                    state['publish_errors'] = int(state.get('publish_errors', 0)) + 1
                if not exc.uncertain or server_err:
                    save()
                raise
            save()
        receipt['container_id'] = state.get('container_id')
        # Publication is confirmed. A link lookup failure must never cause another post.
        try:
            response = _call('GET', f"{credentials['base']}/{_id(state['remote_id'])}",
                             credentials, deadline, params={'fields': 'permalink'})
            permalink = response.get('permalink')
            parsed = urllib.parse.urlsplit(permalink) if isinstance(permalink, str) else None
            if not parsed or parsed.scheme != 'https' or parsed.netloc not in ('www.instagram.com', 'instagram.com'):
                raise Failure('Instagram ещё не вернул ссылку публикации.', True, seconds=60)
            state['permalink'] = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', ''))
            save()
        except Failure:
            receipt['permalink_pending'] = True
            receipt['note'] = 'Публикация подтверждена; ссылку можно получить повторным вызовом без новой публикации.'
        return _result(True, receipt, remote_id=state['remote_id'], permalink=state.get('permalink'))
    except Failure as exc:
        receipt.update(exc.details)
        if exc.seconds:
            receipt['retry_after_seconds'] = exc.seconds
            receipt['next_try_at'] = common.iso(common.now() + dt.timedelta(seconds=exc.seconds))
        if exc.uncertain and state.get('publishing'):
            receipt['publication_uncertain'] = True
        if exc.details.get('error_subcode') == 2207020 and checkpoint and not state.get('publishing'):
            try:
                common.write_json(checkpoint, {})
            except OSError:
                receipt['checkpoint_error'] = True
        return _result(False, receipt, remote_id=state.get('remote_id'), error=str(exc), retryable=exc.retryable)
    except (OSError, TypeError, ValueError):
        if state.get('remote_id'):
            receipt['checkpoint_error'] = True
            receipt['note'] = 'Публикация подтверждена, но квитанция не сохранена; проверьте диск и права.'
            return _result(True, receipt, remote_id=state['remote_id'], permalink=state.get('permalink'))
        return _result(False, receipt,
                       error='Не удалось прочитать или сохранить состояние Instagram; проверьте файлы и права.',
                       retryable=False)
