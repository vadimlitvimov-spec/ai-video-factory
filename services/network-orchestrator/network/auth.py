"""Official Instagram/YouTube OAuth and private token storage for the account network.

Owner 2026-10-12: connect each account once, publish only through official APIs,
refresh automatically, never expose credentials. Redirects are copied from the
owner's browser; a bare code needs --state so CSRF validation cannot be bypassed.
Owner 2026-10-12, second round: Facebook Login for Business is the pilot default;
Instagram Login remains optional. Keep both User (publishing/insights) and Page
(Messenger) tokens; Facebook tokens are checked daily, renewed by owner login.
"""
import base64
import datetime as dt
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

from network import accounts, common, registry

PLATFORMS = ('instagram', 'youtube')
INSTAGRAM_SCOPES = (
    'instagram_business_basic', 'instagram_business_content_publish',
    'instagram_business_manage_comments', 'instagram_business_manage_messages',
    'instagram_business_manage_insights',
)
FACEBOOK_SCOPES = (
    'instagram_basic', 'instagram_content_publish', 'instagram_manage_comments',
    'instagram_manage_messages', 'instagram_manage_insights', 'pages_show_list',
    'pages_read_engagement', 'pages_manage_metadata',
)
FACEBOOK_REDIRECT = 'https://localhost/'
FB_BASE = 'https://graph.facebook.com/v25.0'
FB_AUTHORIZE = 'https://www.facebook.com/v25.0/dialog/oauth'
FB_TOKEN = FB_BASE + '/oauth/access_token'
FB_ACCOUNTS = FB_BASE + '/me/accounts'
FB_DEBUG = FB_BASE + '/debug_token'
YOUTUBE_SCOPES = tuple('https://www.googleapis.com/auth/' + name for name in (
    'youtube.upload', 'youtube.readonly', 'youtube.force-ssl', 'yt-analytics.readonly',
))
IG_AUTHORIZE = 'https://www.instagram.com/oauth/authorize'
IG_CODE = 'https://api.instagram.com/oauth/access_token'
IG_LONG = 'https://graph.instagram.com/access_token'
IG_REFRESH = 'https://graph.instagram.com/refresh_access_token'
IG_ME = 'https://graph.instagram.com/v25.0/me'
GOOGLE_AUTHORIZE = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN = 'https://oauth2.googleapis.com/token'
YOUTUBE_CHANNELS = 'https://www.googleapis.com/youtube/v3/channels'


class AuthError(Exception):
    """A safe owner-facing error, never the provider body, URL or credentials."""

    def __init__(self, message, *, invalid=False):
        super().__init__(message)
        self.invalid = invalid


def _validate(platform, account_id):
    if platform not in PLATFORMS:
        raise AuthError('Площадка: instagram или youtube.')
    if not isinstance(account_id, str) or not common.ID.fullmatch(account_id):
        raise AuthError('ID аккаунта: 2–32 знака a-z, 0-9 и дефис.')


def _path(platform, account_id):
    _validate(platform, account_id)
    return common.SECRETS / platform / (account_id + '.json')


def _folders(platform=None):
    folders = [common.SECRETS]
    if platform:
        folders.append(common.SECRETS / platform)
    for folder in folders:
        if folder.is_symlink():
            raise AuthError('Папка доступов не должна быть символической ссылкой.')
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder.chmod(0o700)


def _read_private(path):
    if path.is_symlink():
        raise AuthError('Файл доступов не должен быть символической ссылкой.')
    if not path.exists():
        return None
    _folders(path.parent.name if path.parent != common.SECRETS else None)
    path.chmod(0o600)
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise AuthError('Не удалось прочитать JSON доступов; восстановите файл.') from None
    if not isinstance(value, dict):
        raise AuthError('Файл доступов должен содержать JSON-объект.')
    return value


def _write_private(path, data):
    _folders(path.parent.name)
    if path.is_symlink():
        raise AuthError('Файл доступов не должен быть символической ссылкой.')
    # common.write_json replaces this private temporary file atomically.
    with common.lock('auth-write-' + path.parent.name + '-' + path.stem, wait=True):
        temp = path.with_name(f'.{path.name}.{os.getpid()}.partial')
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        try:
            common.write_json(path, data)
            path.chmod(0o600)
        finally:
            temp.unlink(missing_ok=True)


def token(platform: str, account_id: str) -> dict | None:
    """Read credentials for trusted internal callers; CLI uses only summaries."""
    try:
        return _read_private(_path(platform, account_id))
    except AuthError as error:
        raise AuthError(str(error), invalid=True) from None


def save_token(platform: str, account_id: str, data: dict) -> None:
    path = _path(platform, account_id)
    if not isinstance(data, dict):
        raise AuthError('Данные токена должны быть JSON-объектом.')
    value = dict(data)
    value.setdefault('issued_at', common.iso())
    if 'expires_at' not in value and value.get('expires_in') is not None:
        value['expires_at'] = _expiry(value['expires_in'], common.now())
    _write_private(path, value)


def _api_error(body, status=0):
    error = body.get('error') if isinstance(body, dict) else None
    code = error.get('code') if isinstance(error, dict) else error
    invalid = status == 401 or code in (190, 102, '190', '102', 'invalid_grant', 'invalid_token')
    if invalid:
        return AuthError('Доступ отозван или истёк; подключите аккаунт заново.', invalid=True)
    if code in ('invalid_client', 'unauthorized_client'):
        return AuthError('Проверьте настройки OAuth-клиента и секрет приложения.')
    if code == 'access_denied':
        return AuthError('Разрешение отклонено; повторите подключение.')
    return AuthError('API не выполнил запрос' + (f' (HTTP {int(status)})' if status else '') +
                     '; повторите позже или проверьте настройки приложения.')


def _request(method, url, *, params=None, data=None, headers=None):
    """The single HTTP boundary; provider errors never leak request/response data."""
    if common.dry_run():
        raise AuthError('NET_DRY_RUN=1: сетевые запросы доступов отключены.')
    if params:
        url += '?' + urllib.parse.urlencode(params)
    request_headers = {'Accept': 'application/json', **(headers or {})}
    payload = None
    if data is not None:
        payload = urllib.parse.urlencode(data).encode('utf-8')
        request_headers['Content-Type'] = 'application/x-www-form-urlencoded'
    req = urllib.request.Request(url, data=payload, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode('utf-8'))
        except (OSError, ValueError, UnicodeError):
            body = {}
        raise _api_error(body, error.code) from None
    except (OSError, ValueError, UnicodeError):
        raise AuthError('API временно недоступен; повторите позже.') from None
    if not isinstance(body, dict):
        raise AuthError('API вернул неожиданный ответ; повторите позже.')
    if body.get('error') or body.get('error_type'):
        raise _api_error(body)
    return body


def _object(body):
    # Meta documents both a flat response and {"data": [{...}]}.
    if isinstance(body, dict) and 'data' in body:
        items = body['data']
        if isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict):
            return items[0]
        raise AuthError('API вернул неожиданный ответ аккаунта.')
    if not isinstance(body, dict):
        raise AuthError('API вернул неожиданный ответ.')
    return body


def _expiry(seconds, at):
    try:
        seconds = int(seconds)
        if seconds <= 0:
            raise ValueError
        return common.iso(at + dt.timedelta(seconds=seconds))
    except (TypeError, ValueError, OverflowError):
        raise AuthError('API не сообщил корректный срок токена.') from None


def _time(value):
    try:
        return common.parse(value)
    except (TypeError, ValueError, OverflowError):
        raise AuthError('Некорректная дата в файле токена; подключите аккаунт заново.',
                        invalid=True) from None


def _remaining(data, at, field='expires_at'):
    until = _time(data.get(field))
    return (until - at).total_seconds() if until else None


def _scopes(value):
    if isinstance(value, list):
        return set(value)
    return set(str(value or '').replace(',', ' ').split())


def _check_scopes(body, field, required):
    granted = _scopes(body.get(field))
    if not set(required).issubset(granted):
        raise AuthError('Разрешены не все нужные права; подключите аккаунт заново и разрешите все пункты.')
    return sorted(granted)


def _env(key):
    """Treat sample credentials as missing, including earlier releases' .env values."""
    value = os.environ.get(key, '').strip()
    return '' if value.startswith('your_') or value == 'change_me' else value


def _instagram_app(api='instagram'):
    if api not in ('facebook', 'instagram'):
        raise AuthError('API Instagram: facebook или instagram.')
    value = _read_private(common.SECRETS / 'instagram-app.json')
    if value is None:
        value = {'app_id': _env('INSTAGRAM_CLIENT_ID'), 'app_secret': _env('INSTAGRAM_CLIENT_SECRET')}
        if _env('INSTAGRAM_REDIRECT_URI'):
            value['redirect_uri'] = _env('INSTAGRAM_REDIRECT_URI')
    # Separate app credentials may share one private configuration file.
    if api in value:
        value = value[api]
        if not isinstance(value, dict):
            raise AuthError('Настройки Meta должны содержать JSON-объект.')
    value = dict(value)
    if api == 'facebook':
        value.setdefault('redirect_uri', FACEBOOK_REDIRECT)
    if value.get('config_id') is not None and (
            not isinstance(value['config_id'], str) or not value['config_id'].isascii() or
            not value['config_id'].isdigit()):
        raise AuthError('Meta config_id: числовой ID конфигурации User access token.')
    if not all(isinstance(value.get(k), str) and value[k] for k in ('app_id', 'app_secret', 'redirect_uri')):
        raise AuthError('Заполните INSTAGRAM_CLIENT_ID, INSTAGRAM_CLIENT_SECRET, INSTAGRAM_REDIRECT_URI в .env или instagram-app.json.')
    uri = urllib.parse.urlsplit(value['redirect_uri'])
    if uri.scheme != 'https' or not uri.hostname or uri.query or uri.fragment or uri.username:
        raise AuthError('Meta redirect_uri: точный HTTPS-адрес из OAuth redirect URIs кабинета.')
    return value


def _google_client():
    downloaded = _read_private(common.SECRETS / 'google-client.json')
    if downloaded is None:
        if not (_env('YOUTUBE_CLIENT_ID') and _env('YOUTUBE_CLIENT_SECRET')):
            raise AuthError('Заполните YOUTUBE_CLIENT_ID и YOUTUBE_CLIENT_SECRET в .env или сохраните google-client.json.')
        downloaded = {'installed': {'client_id': _env('YOUTUBE_CLIENT_ID'),
                                    'client_secret': _env('YOUTUBE_CLIENT_SECRET'),
                                    'redirect_uris': [_env('YOUTUBE_REDIRECT_URI') or 'http://127.0.0.1:49197/']}}
    value = downloaded.get('installed') or {}
    if not isinstance(value, dict) or not value.get('client_id'):
        raise AuthError('Сохраните google-client.json, скачанный для клиента Desktop app.')
    redirects = value.get('redirect_uris') or ['http://127.0.0.1:8765/']
    if not isinstance(redirects, list) or not redirects or not isinstance(redirects[0], str):
        raise AuthError('В Google Desktop client отсутствует loopback redirect.')
    redirect = redirects[0]
    uri = urllib.parse.urlsplit(redirect)
    if uri.scheme != 'http' or uri.hostname not in ('localhost', '127.0.0.1', '::1') or (
            uri.query or uri.fragment or uri.username):
        raise AuthError('Google Desktop redirect: http://localhost или loopback IP.')
    return {**value, 'redirect_uri': redirect}


def _state_key(platform, account_id):
    return f'auth:state:{platform}:{account_id}'


def _pkce_path(account_id):
    _validate('youtube', account_id)
    return common.SECRETS / 'youtube' / f'.oauth-{account_id}.json'


def _selection_path(account_id):
    _validate('instagram', account_id)
    return common.SECRETS / 'instagram' / f'.oauth-{account_id}.json'


def _facebook_date(value):
    if value is None:
        return None
    try:
        seconds = int(value)
        if seconds < 0 or isinstance(value, bool):
            raise ValueError
        return common.iso(dt.datetime.fromtimestamp(seconds, dt.timezone.utc)) if seconds else None
    except (ValueError, TypeError, OverflowError, OSError):
        raise AuthError('Meta не сообщила корректный срок токена.') from None


def _facebook_debug(config, value, at, *, required=(), kind=None):
    body = _request('GET', FB_DEBUG, params={'input_token': value},
                    headers={'Authorization': 'Bearer ' + config['app_id'] + '|' + config['app_secret']})
    info = body.get('data')
    if not isinstance(info, dict):
        raise AuthError('Meta не вернула сведения о токене.')
    if info.get('is_valid') is not True:
        raise AuthError('Facebook-токен отозван или истёк.', invalid=True)
    if str(info.get('app_id')) != config['app_id']:
        raise AuthError('Facebook-токен выдан другому приложению.', invalid=True)
    if kind and info.get('type') is not None and info['type'] != kind:
        raise AuthError('Meta вернула другой тип Facebook-токена.', invalid=True)
    for field in ('expires_at', 'data_access_expires_at'):
        until = _facebook_date(info.get(field))
        if until and _time(until) <= at:
            raise AuthError('Срок Facebook-токена или доступа к данным истёк.', invalid=True)
    if required:
        try:
            _check_scopes(info, 'scopes', required)
        except AuthError:
            raise AuthError('Права Facebook отозваны или выданы не полностью.', invalid=True) from None
    return info


def _facebook_pages(access):
    pages, seen = [], set()
    params = {'fields': 'id,name,access_token,instagram_business_account{id,username}', 'limit': 100}
    for _ in range(100):
        body = _request('GET', FB_ACCOUNTS, params=dict(params),
                        headers={'Authorization': 'Bearer ' + access})
        items = body.get('data')
        if not isinstance(items, list) or any(not isinstance(p, dict) or not p.get('id') for p in items):
            raise AuthError('Meta не вернула корректный список страниц.')
        pages.extend(items)
        paging = body.get('paging') or {}
        if not paging.get('next'):
            break
        cursor = (paging.get('cursors') or {}).get('after')
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise AuthError('Meta не вернула корректный курсор страниц.')
        seen.add(cursor)
        # Never follow a provider paging URL containing credentials.
        params['after'] = cursor
    else:
        raise AuthError('Список страниц длиннее 100 запросов; ограничьте доступ в Meta.')
    resolved = []
    for page in pages:
        linked = page.get('instagram_business_account') or {}
        if not isinstance(linked, dict):
            raise AuthError('Meta не вернула корректную связь страницы с Instagram.')
        user_id = str(linked.get('id') or '')
        username = linked.get('username')
        if user_id and not username:
            profile = _request('GET', FB_BASE + '/' + urllib.parse.quote(user_id, safe=''),
                               params={'fields': 'id,username'},
                               headers={'Authorization': 'Bearer ' + access})
            if str(profile.get('id')) != user_id or not profile.get('username'):
                raise AuthError('Meta не вернула профиль связанного Instagram.')
            username = profile['username']
        resolved.append({'page_id': str(page['id']), 'name': page.get('name'),
                         'page_access_token': page.get('access_token'),
                         'user_id': user_id or None, 'username': username})
    return resolved


def _facebook_exchange(config, pending, code):
    short = _request('GET', FB_TOKEN, params={
        'client_id': config['app_id'], 'client_secret': config['app_secret'],
        'redirect_uri': pending['redirect_uri'], 'code': code})
    if not short.get('access_token'):
        raise AuthError('Meta не вернула короткий Facebook-токен.')
    long = _request('GET', FB_TOKEN, params={
        'grant_type': 'fb_exchange_token', 'client_id': config['app_id'],
        'client_secret': config['app_secret'], 'fb_exchange_token': short['access_token']})
    if not long.get('access_token'):
        raise AuthError('Meta не вернула долгий Facebook-токен.')
    at = common.now()
    info = _facebook_debug(config, long['access_token'], at, required=FACEBOOK_SCOPES, kind='USER')
    until = _expiry(long.get('expires_in'), at)
    if info.get('expires_at') is not None:
        until = _facebook_date(info['expires_at'])
    return {'pending': pending, 'code_sha256': hashlib.sha256(code.encode()).hexdigest(),
            'access_token': long['access_token'], 'token_type': long.get('token_type', 'Bearer'),
            'expires_at': until, 'data_access_expires_at': _facebook_date(info.get('data_access_expires_at')),
            'issued_at': common.iso(at), 'scopes': sorted(_scopes(info['scopes'])),
            'pages': _facebook_pages(long['access_token'])}


def _facebook_select(stage, account_id, page_id=None):
    pages = stage['pages']
    candidates = [p for p in pages if p.get('user_id') and p.get('username') and p.get('page_access_token')]
    chosen = None
    if page_id is not None:
        chosen = next((p for p in candidates if p['page_id'] == page_id), None)
    else:
        card = accounts.get(account_id) or {}
        conf = (card.get('platforms') or {}).get('instagram') or {}
        expected_id = conf.get('user_id')
        expected_name = conf.get('username') or card.get('nick')
        matches = [p for p in candidates if
                   (str(expected_id) == p['user_id'] if expected_id else
                    bool(expected_name) and str(expected_name).lstrip('@').casefold() ==
                    str(p['username']).casefold())]
        if len(matches) == 1:
            chosen = matches[0]
        elif len(candidates) == 1 and not expected_id and not conf.get('username'):
            chosen = candidates[0]
    if not chosen:
        _write_private(_selection_path(account_id), stage)
        return {'ok': False, 'api': 'facebook', 'account': account_id,
                'pages': [{k: p.get(k) for k in ('page_id', 'name', 'user_id', 'username')} for p in pages],
                'error': ('Нет доступной страницы со связанным Instagram. Привяжите профессиональный '
                          'аккаунт и повторите подключение.' if not candidates else
                          'Выберите страницу: повторите instagram-code с тем же адресом и --page <id>.'),
                'selection_expires_at': stage['pending']['expires_at']}
    return {k: stage[k] for k in ('access_token', 'token_type', 'expires_at',
                                  'data_access_expires_at', 'issued_at', 'scopes')} | {
        'api': 'facebook', 'api_version': 'v25.0',
        'client_id': stage['pending']['client_id'],
        'page_id': chosen['page_id'], 'page_access_token': chosen['page_access_token'],
        'page_expires_at': None, 'user_id': chosen['user_id'], 'username': chosen['username']}


def _authorize(platform, account_id, api='facebook'):
    _validate(platform, account_id)
    config = _instagram_app(api) if platform == 'instagram' else _google_client()
    with common.lock(f'auth-flow-{platform}-{account_id}', wait=True):
        state = secrets.token_urlsafe(32)
        pending = {'state_sha256': hashlib.sha256(state.encode()).hexdigest(),
                   'expires_at': common.iso(common.now() + dt.timedelta(minutes=30)),
                   'redirect_uri': config['redirect_uri'],
                   'client_id': config.get('app_id') or config['client_id']}
        params = {'client_id': pending['client_id'], 'redirect_uri': pending['redirect_uri'],
                  'response_type': 'code', 'state': state}
        if platform == 'instagram':
            _folders('instagram')
            _selection_path(account_id).unlink(missing_ok=True)
            pending.update(api=api, config_id=config.get('config_id'))
            if api == 'facebook':
                params.update(scope=','.join(FACEBOOK_SCOPES), auth_type='rerequest')
                if config.get('config_id'):
                    params.update(config_id=config['config_id'], override_default_response_type='true')
                endpoint = FB_AUTHORIZE
            else:
                params.update(scope=','.join(INSTAGRAM_SCOPES), force_reauth='true', enable_fb_login='false')
                endpoint = IG_AUTHORIZE
        else:
            verifier = secrets.token_urlsafe(64)
            _write_private(_pkce_path(account_id), {'code_verifier': verifier,
                                                  'state_sha256': pending['state_sha256']})
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
            params.update(scope=' '.join(YOUTUBE_SCOPES), access_type='offline', prompt='consent',
                          code_challenge=challenge, code_challenge_method='S256')
            endpoint = GOOGLE_AUTHORIZE
        registry.kv_set(_state_key(platform, account_id), pending)
    return {'ok': True, 'platform': platform, 'account': account_id,
            'url': endpoint + '?' + urllib.parse.urlencode(params),
            'expires_at': pending['expires_at'],
            **({'api': api, 'scopes': list(FACEBOOK_SCOPES if api == 'facebook' else INSTAGRAM_SCOPES)}
               if platform == 'instagram' else {}),
            'message': 'Откройте ссылку. Скопируйте полный адрес после согласия, включая code и state; '
                       'ошибка соединения с localhost допустима. Для отдельного кода передайте --state STATE.'}


def _consume_code(platform, account_id, value, supplied_state=None):
    pending = registry.kv_get(_state_key(platform, account_id))
    if not isinstance(pending, dict) or not pending.get('state_sha256'):
        raise AuthError(f'Сначала выполните net auth {platform}-url {account_id}.')
    if not _time(pending.get('expires_at')) or _time(pending['expires_at']) <= common.now():
        registry.kv_set(_state_key(platform, account_id), None)
        if platform == 'youtube':
            _pkce_path(account_id).unlink(missing_ok=True)
        raise AuthError('Ссылка старше 30 минут; получите новую ссылку согласия.')
    code = _callback_code(pending, value, supplied_state)
    verifier = None
    if platform == 'youtube':
        private = _read_private(_pkce_path(account_id)) or {}
        if private.get('state_sha256') != pending['state_sha256'] or not private.get('code_verifier'):
            raise AuthError('PKCE-состояние отсутствует; получите новую ссылку YouTube.')
        verifier = private['code_verifier']
        _pkce_path(account_id).unlink(missing_ok=True)
    # Consume before HTTP: one callback cannot be submitted twice.
    registry.kv_set(_state_key(platform, account_id), None)
    return code, pending, verifier


def _callback_code(pending, value, supplied_state=None):
    value = value.strip()
    uri = urllib.parse.urlsplit(value)
    if uri.scheme or uri.netloc:
        redirect = urllib.parse.urlsplit(pending['redirect_uri'])
        if (uri.scheme, uri.netloc, uri.path) != (redirect.scheme, redirect.netloc, redirect.path):
            raise AuthError('Адрес ответа отличается от redirect_uri; скопируйте полный адрес из браузера.')
        query = urllib.parse.parse_qs(uri.query, keep_blank_values=True)
        if query.get('error'):
            raise AuthError('Согласие отклонено; получите новую ссылку и разрешите доступ.')
        if len(query.get('state', [])) != 1 or len(query.get('code', [])) != 1:
            raise AuthError('В адресе должны быть ровно один code и один state.')
        code, state = query['code'][0], query['state'][0]
        if supplied_state is not None and not hmac.compare_digest(state, supplied_state):
            raise AuthError('Переданный state отличается от адреса ответа.')
    else:
        code, state = value.removesuffix('#_'), supplied_state
    if not state or not hmac.compare_digest(hashlib.sha256(state.encode()).hexdigest(),
                                          pending['state_sha256']):
        raise AuthError('state не совпал или отсутствует; передайте полный адрес либо код с --state STATE.')
    if not code:
        raise AuthError('В ответе отсутствует код согласия.')
    return code


def _connect(platform, account_id, value, state=None, page_id=None):
    _validate(platform, account_id)
    with common.lock(f'auth-flow-{platform}-{account_id}', wait=True), \
            common.lock(f'auth-refresh-{platform}-{account_id}', wait=True):
        pending = registry.kv_get(_state_key(platform, account_id)) or {}
        stage = None
        if platform == 'instagram' and page_id is not None and not pending:
            stage = _read_private(_selection_path(account_id))
            if stage:
                pending = stage['pending']
                if _time(pending['expires_at']) <= common.now():
                    _selection_path(account_id).unlink(missing_ok=True)
                    raise AuthError('Выбор страницы старше 30 минут; получите новую ссылку согласия.')
        api = pending.get('api', 'instagram')
        config = _instagram_app(api) if platform == 'instagram' else _google_client()
        if pending and (pending.get('client_id') != (config.get('app_id') or config['client_id']) or
                        pending.get('redirect_uri') != config['redirect_uri'] or
                        (platform == 'instagram' and pending.get('config_id') != config.get('config_id'))):
            raise AuthError('Настройки приложения изменились; получите новую ссылку согласия.')
        if page_id is not None and (platform != 'instagram' or api != 'facebook'):
            raise AuthError('--page доступен только для Facebook Login.')
        if stage:
            code = _callback_code(pending, value, state)
            if not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(), stage['code_sha256']):
                raise AuthError('Адрес отличается от начатого выбора страницы; получите новую ссылку.')
        else:
            code, pending, verifier = _consume_code(platform, account_id, value, state)
        at = common.now()
        if platform == 'instagram' and api == 'facebook':
            stage = stage or _facebook_exchange(config, pending, code)
            data = _facebook_select(stage, account_id, page_id)
            if data.get('ok') is False:
                return data
            card_fields = {'enabled': True, 'user_id': data['user_id'], 'username': data['username']}
            name = data['username']
        elif platform == 'instagram':
            short = _object(_request('POST', IG_CODE, data={
                'client_id': config['app_id'], 'client_secret': config['app_secret'],
                'grant_type': 'authorization_code', 'redirect_uri': pending['redirect_uri'], 'code': code}))
            if not short.get('access_token'):
                raise AuthError('Meta не вернула токен.')
            scopes = _check_scopes(short, 'permissions', INSTAGRAM_SCOPES)
            long = _request('GET', IG_LONG, params={'grant_type': 'ig_exchange_token',
                            'client_secret': config['app_secret'], 'access_token': short['access_token']})
            if not long.get('access_token'):
                raise AuthError('Meta не вернула долгий токен.')
            profile = _object(_request('GET', IG_ME, params={'fields': 'user_id,username'},
                                       headers={'Authorization': 'Bearer ' + long['access_token']}))
            if not profile.get('user_id') or not profile.get('username'):
                raise AuthError('Meta не вернула user_id/username; повторите подключение.')
            data = {'access_token': long['access_token'], 'token_type': long.get('token_type', 'Bearer'),
                    'api': 'instagram', 'api_version': 'v25.0',
                    'expires_at': _expiry(long.get('expires_in'), at), 'issued_at': common.iso(at),
                    'scopes': scopes, 'user_id': str(profile['user_id']), 'username': profile['username']}
            card_fields = {'enabled': True, 'user_id': data['user_id'], 'username': data['username']}
            name = data['username']
        else:
            body = _request('POST', GOOGLE_TOKEN, data={'client_id': config['client_id'],
                            'client_secret': config.get('client_secret', ''), 'code': code,
                            'code_verifier': verifier, 'grant_type': 'authorization_code',
                            'redirect_uri': pending['redirect_uri']})
            if not body.get('access_token') or not body.get('refresh_token'):
                raise AuthError('Google не вернул access/refresh token; получите новую ссылку с согласием.')
            scopes = _check_scopes(body, 'scope', YOUTUBE_SCOPES)
            channels = _request('GET', YOUTUBE_CHANNELS, params={'part': 'id,snippet', 'mine': 'true'},
                                headers={'Authorization': 'Bearer ' + body['access_token']})
            items = channels.get('items') or []
            if len(items) != 1 or not items[0].get('id'):
                raise AuthError('Выберите ровно один канал YouTube при подключении.')
            channel = items[0]
            snippet = channel.get('snippet') or {}
            data = {'access_token': body['access_token'], 'refresh_token': body['refresh_token'],
                    'token_type': body.get('token_type', 'Bearer'), 'client_id': config['client_id'],
                    'expires_at': _expiry(body.get('expires_in'), at), 'issued_at': common.iso(at),
                    'scopes': scopes, 'channel_id': channel['id'], 'handle': snippet.get('customUrl'),
                    'title': snippet.get('title')}
            if body.get('refresh_token_expires_in') is not None:
                data['refresh_expires_at'] = _expiry(body['refresh_token_expires_in'], at)
            card_fields = {'enabled': True, 'channel_id': data['channel_id'], 'handle': data['handle']}
            name = data['title'] or data['channel_id']
        # A re-login must not silently route a connected account's pending posts to a different channel.
        field = 'user_id' if platform == 'instagram' else 'channel_id'
        connected = ((accounts.get(account_id) or {}).get('platforms') or {}).get(platform) or {}
        if connected.get(field) and str(connected[field]) != str(data[field]):
            raise AuthError('В карточке уже указан другой канал. Для нового канала создайте отдельную карточку.')
        save_token(platform, account_id, data)
        if platform == 'instagram':
            _selection_path(account_id).unlink(missing_ok=True)
    result = {'ok': True, 'platform': platform, 'account': account_id, 'name': name,
              **_summary(data), 'card_update': {'platforms': {platform: card_fields}},
              'message': f'Доступ сохранён. Для привязки используйте vf-net accounts link {account_id} {platform}.'}
    if platform == 'instagram':
        result.update(api=data['api'], user_id=data['user_id'], username=data['username'])
        if data['api'] == 'facebook':
            result.update(page_id=data['page_id'])
    else:
        result.update(channel_id=data['channel_id'], handle=data['handle'],
                      google_note='Google OAuth: для своих аккаунтов переключите Audience из Testing в '
                                  'Production и подключите заново. Testing: refresh token живёт 7 дней; '
                                  'для личного использования проверка не требуется, остаются экран '
                                  'непроверенного приложения и лимит 100 пользователей.')
    return result


def _summary(data):
    if not data:
        return {'exists': False}
    until = data.get('expires_at')
    refresh_until = data.get('refresh_expires_at')
    return {'exists': True, 'expires_at': until,
            **({k: data.get(k) for k in ('api', 'page_id', 'page_expires_at', 'data_access_expires_at')}
               if data.get('api') else {}),
            'expires_msk': common.msk(until) if until else None,
            'last4': ('…' + str(data['access_token'])[-4:]) if len(str(data.get('access_token', ''))) > 4 else None,
            'has_refresh_token': bool(data.get('refresh_token')),
            'refresh_expires_at': refresh_until,
            'refresh_expires_msk': common.msk(refresh_until) if refresh_until else None}


def _targets():
    pairs = {(platform, c['id']) for c in accounts.load() for platform in PLATFORMS}
    for platform in PLATFORMS:
        pairs.update((platform, p.stem) for p in (common.SECRETS / platform).glob('*.json')
                     if common.ID.fullmatch(p.stem))
    return sorted(pairs)


def _youtube_refresh(account_id, data, at):
    if not data.get('refresh_token'):
        raise AuthError('Нет refresh token; подключите YouTube заново.', invalid=True)
    refresh_remaining = _remaining(data, at, 'refresh_expires_at')
    if refresh_remaining is not None and refresh_remaining <= 0:
        raise AuthError('Refresh token истёк; переведите Google OAuth в Production и подключите заново.',
                        invalid=True)
    config = _google_client()
    if data.get('client_id') and data['client_id'] != config['client_id']:
        raise AuthError('Google client_id изменился; подключите YouTube заново.', invalid=True)
    body = _request('POST', GOOGLE_TOKEN, data={'client_id': config['client_id'],
                    'client_secret': config.get('client_secret', ''), 'grant_type': 'refresh_token',
                    'refresh_token': data['refresh_token']})
    if not body.get('access_token'):
        raise AuthError('Google не вернул обновлённый токен; повторите позже.')
    updated = {**data, 'access_token': body['access_token'],
               'expires_at': _expiry(body.get('expires_in'), at), 'refreshed_at': common.iso(at)}
    if body.get('refresh_token'):
        updated['refresh_token'] = body['refresh_token']
    if body.get('refresh_token_expires_in') is not None:
        updated['refresh_expires_at'] = _expiry(body['refresh_token_expires_in'], at)
    if body.get('scope') is not None:
        updated['scopes'] = sorted(_scopes(body['scope']))
    try:
        save_token('youtube', account_id, updated)
    except OSError:
        raise AuthError('Не удалось сохранить обновлённый токен; проверьте права и свободное место.') from None
    return updated


def _facebook_check(account_id, data, at):
    if not data.get('access_token') or not data.get('page_access_token') or not data.get('page_id'):
        raise AuthError('Facebook-токены или page_id отсутствуют; подключите Instagram заново.', invalid=True)
    for field in ('expires_at', 'page_expires_at', 'data_access_expires_at'):
        left = _remaining(data, at, field)
        if left is not None and left <= 0:
            raise AuthError('Facebook-токен или доступ к данным истёк.', invalid=True)
    config = _instagram_app('facebook')
    if data.get('client_id') and data['client_id'] != config['app_id']:
        raise AuthError('Meta app_id изменился; подключите Instagram заново.', invalid=True)
    info = _facebook_debug(config, data['access_token'], at, required=FACEBOOK_SCOPES, kind='USER')
    page = _facebook_debug(config, data['page_access_token'], at,
                           required=('instagram_basic', 'instagram_manage_messages', 'pages_manage_metadata'),
                           kind='PAGE')
    if page.get('profile_id') is not None and str(page['profile_id']) != str(data['page_id']):
        raise AuthError('Facebook-токен страницы не совпадает с page_id.', invalid=True)
    updated = dict(data)
    for target, source, field in (
            ('expires_at', info, 'expires_at'), ('page_expires_at', page, 'expires_at'),
            ('data_access_expires_at', info, 'data_access_expires_at')):
        if source.get(field) is not None:
            updated[target] = _facebook_date(source[field])
    page_data_until = _facebook_date(page.get('data_access_expires_at'))
    if page_data_until:
        current = updated.get('data_access_expires_at')
        if not current or _time(page_data_until) < _time(current):
            updated['data_access_expires_at'] = page_data_until
    if updated != data:
        try:
            save_token('instagram', account_id, updated)
        except OSError:
            raise AuthError('Не удалось сохранить срок Facebook-токена; проверьте права и свободное место.') from None
    deadlines = [updated.get(f) for f in ('expires_at', 'page_expires_at', 'data_access_expires_at')]
    if any(v and (_time(v) - at).total_seconds() <= 7 * 86400 for v in deadlines):
        registry.emit('token_expiring', f'instagram/{account_id}: срок Facebook-доступа не больше 7 дней; '
                      f'пройди подключение заново: net auth instagram-url {account_id}.',
                      level='warn', account=account_id, platform='instagram',
                      expires_at=min(v for v in deadlines if v),
                      dedup=f'token_expiring:instagram:{account_id}')
    return updated


def _failure_event(platform, account_id, data, at, error):
    hint = f'Пройди подключение заново: net auth {platform}-url {account_id}; затем {platform}-code с полным адресом.'
    if error.invalid:
        registry.emit('token_invalid', f'{platform}/{account_id}: доступ недействителен. {hint}',
                      level='error', account=account_id, platform=platform,
                      dedup=f'token_invalid:{platform}:{account_id}')
    try:
        remaining = _remaining(data, at)
        refresh_remaining = _remaining(data, at, 'refresh_expires_at')
        page_remaining = _remaining(data, at, 'page_expires_at')
        data_remaining = _remaining(data, at, 'data_access_expires_at')
    except AuthError:
        remaining, refresh_remaining, page_remaining, data_remaining = None, None, None, None
    if error.invalid:
        return
    if platform == 'youtube':
        # Owner 2026-11-06: a Google access token lives one hour, so «меньше 7 дней» was always true and every
        # network outage of the laptop told the owner to reconnect five healthy channels. Only the refresh token's
        # own deadline is a real expiry; a refresh that keeps failing is reported after YOUTUBE_STALE, honestly.
        remaining = None
        if refresh_remaining is None or refresh_remaining > 7 * 86400:
            _youtube_stale_event(account_id, data, at)
            return
    if any(x is not None and x <= 7 * 86400 for x in (remaining, refresh_remaining, page_remaining, data_remaining)):
        registry.emit('token_expiring', f'{platform}/{account_id}: срок доступа меньше 7 дней, '
                      f'обновить не удалось. {hint}', level='warn', account=account_id, platform=platform,
                      expires_at=data.get('expires_at'), dedup=f'token_expiring:{platform}:{account_id}')


YOUTUBE_STALE = 12 * 3600   # s without a successful refresh before the owner hears of it (the laptop sleeps ~6 h)


def _youtube_stale_event(account_id, data, at):
    """A YouTube refresh failed for a reason other than a revoked grant (network, Google 5xx, a full disk)."""
    try:
        last = _time(data.get('refreshed_at') or data.get('issued_at'))
    except AuthError:
        last = None
    if last is not None and (at - last).total_seconds() < YOUTUBE_STALE:
        return
    since = f'уже {int((at - last).total_seconds() // 3600)} ч (последний раз {common.msk(common.iso(last))})' \
        if last is not None else 'давно'
    registry.emit('token_refresh_failing', f'youtube/{account_id}: доступ не обновляется {since}. Обычно это '
                  'нет интернета у цеха; переподключать канал не нужно, пока не придёт «доступ недействителен».',
                  level='warn', account=account_id, platform='youtube',
                  dedup=f'token_refresh_failing:youtube:{account_id}')


def access_token(account_id):
    """A usable YouTube access token; refresh when fewer than 5 minutes remain."""
    _validate('youtube', account_id)
    with common.lock(f'auth-refresh-youtube-{account_id}', wait=True):
        data = {}
        at = common.now()
        try:
            data = token('youtube', account_id)
            if not data:
                raise AuthError('YouTube не подключён; получите ссылку youtube-url.', invalid=True)
            refresh_left = _remaining(data, at, 'refresh_expires_at')
            if refresh_left is not None and refresh_left <= 0:
                raise AuthError('Refresh token истёк; подключите YouTube заново.', invalid=True)
            left = _remaining(data, at)
            if not data.get('access_token') or left is None or left < 300:
                data = _youtube_refresh(account_id, data, at)
            return data['access_token']
        except AuthError as error:
            _failure_event('youtube', account_id, data or {}, at, error)
            raise


def refresh_all(now=None) -> list[dict]:
    """Daily check: Facebook tokens, Instagram /me or refresh, Google refresh."""
    at = common.parse(now) if now is not None else common.now()
    results = []
    for platform, account_id in _targets():
        data = {}
        try:
            with common.lock(f'auth-refresh-{platform}-{account_id}', wait=True):
                data = token(platform, account_id)
                if not data:
                    results.append({'platform': platform, 'account': account_id, 'ok': True, 'exists': False})
                    continue
                refreshed = False
                if platform == 'youtube':
                    data = _youtube_refresh(account_id, data, at)
                    refreshed = True
                    refresh_left = _remaining(data, at, 'refresh_expires_at')
                    if refresh_left is not None and refresh_left < 7 * 86400:
                        registry.emit('token_expiring', f'youtube/{account_id}: refresh token истекает '
                                      'меньше чем через 7 дней. Переведите Google OAuth в Production '
                                      'и подключите заново.', level='warn', account=account_id,
                                      platform=platform, expires_at=data['refresh_expires_at'],
                                      dedup=f'token_expiring:{platform}:{account_id}')
                elif data.get('api') in ('facebook', 'facebook_login', 'facebook-login', 'graph.facebook.com'):
                    data = _facebook_check(account_id, data, at)
                else:
                    left = _remaining(data, at)
                    if not data.get('access_token') or left is None or left <= 0:
                        raise AuthError('Instagram-токен истёк или повреждён.', invalid=True)
                    issued = _time(data.get('refreshed_at') or data.get('issued_at'))
                    if left < 20 * 86400 and issued and (at - issued).total_seconds() > 86400:
                        body = _request('GET', IG_REFRESH, params={'grant_type': 'ig_refresh_token',
                                        'access_token': data['access_token']})
                        if not body.get('access_token'):
                            raise AuthError('Meta не вернула обновлённый токен; повторите позже.')
                        updated = {**data, 'access_token': body['access_token'],
                                   'expires_at': _expiry(body.get('expires_in'), at), 'refreshed_at': common.iso(at)}
                        try:
                            save_token(platform, account_id, updated)
                        except OSError:
                            raise AuthError('Не удалось сохранить обновлённый токен; '
                                            'проверьте права и свободное место.') from None
                        data = updated
                        refreshed = True
                    else:
                        _request('GET', IG_ME, params={'fields': 'user_id'},
                                 headers={'Authorization': 'Bearer ' + data['access_token']})
                        if left < 7 * 86400:
                            raise AuthError('Instagram-токен младше 24 часов или дата выдачи отсутствует; '
                                            'продление пока невозможно.')
                results.append({'platform': platform, 'account': account_id, 'ok': True,
                                'refreshed': refreshed, **_summary(data)})
        except AuthError as error:
            _failure_event(platform, account_id, data or {}, at, error)
            results.append({'platform': platform, 'account': account_id, 'ok': False, 'error': str(error)})
        except OSError:
            results.append({'platform': platform, 'account': account_id, 'ok': False,
                            'error': 'Не удалось прочитать или записать доступы; проверьте права файлов.'})
    return results


def _prompt(label):
    if not sys.stdin.isatty():
        raise AuthError('Нужен интерактивный терминал. Уберите -T и повторите команду.')
    try:
        return getpass.getpass(label + ' (ввод скрыт): ').strip()
    except EOFError:
        raise AuthError('Ввод отменён.') from None


def _telegram_token(replace):
    path = common.TELEGRAM_TOKEN
    if path.is_symlink() or not path.is_absolute():
        raise AuthError('NET_TELEGRAM_TOKEN должен быть абсолютным путём к обычному файлу.')
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with common.lock('telegram-token', wait=True):
        if path.exists() and not replace:
            raise AuthError('Файл токена уже существует. Для замены добавьте --replace.')
        value = _prompt('Вставьте токен вашего бота')
        if not re.fullmatch(r'[0-9]{6,}:[A-Za-z0-9_-]{30,}', value):
            raise AuthError('Проверьте формат токена Telegram.')
        temp = path.with_name('.' + path.name + '.' + secrets.token_hex(8))
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(value + '\n')
            if replace:
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return {'ok': True, 'saved': True, 'message': 'Токен записан локально. Публикаций не было.'}


def main(argv) -> int:
    argv = list(argv)
    try:
        if argv in (['telegram-token', '--prompt'], ['telegram-token', '--prompt', '--replace']):
            return common.say(_telegram_token('--replace' in argv))
        if argv == ['status']:
            rows = []
            for platform, account_id in _targets():
                try:
                    rows.append({'platform': platform, 'account': account_id,
                                 'ok': True, **_summary(token(platform, account_id))})
                except (AuthError, OSError, ValueError, TypeError):
                    rows.append({'platform': platform, 'account': account_id, 'ok': False,
                                 'error': 'Не удалось прочитать доступы; проверьте JSON и права файлов.'})
            ok = all(row['ok'] for row in rows)
            return common.say({'ok': ok, 'accounts': rows}, 0 if ok else 1)
        if argv == ['refresh']:
            rows = refresh_all()
            ok = all(row['ok'] for row in rows)
            return common.say({'ok': ok, 'accounts': rows}, 0 if ok else 1)
        if len(argv) in (2, 4) and argv[0] == 'instagram-url':
            if len(argv) == 4 and argv[2] != '--api':
                raise AuthError('Для ссылки Instagram: <аккаунт> [--api facebook|instagram].')
            return common.say(_authorize('instagram', argv[1], argv[3] if len(argv) == 4 else 'facebook'))
        if len(argv) == 2 and argv[0] == 'youtube-url':
            return common.say(_authorize('youtube', argv[1]))
        if len(argv) >= 3 and argv[0] in ('instagram-code', 'youtube-code'):
            options = {}
            allowed = ('--state', '--page') if argv[0] == 'instagram-code' else ('--state',)
            for index in range(3, len(argv), 2):
                flag = argv[index]
                if flag not in allowed or flag in options or index + 1 >= len(argv) or not argv[index + 1]:
                    raise AuthError('После адреса: [--state STATE] [--page ID только для Facebook].')
                options[flag] = argv[index + 1]
            value = argv[2]
            if value == '--prompt':
                if common.dry_run():
                    raise AuthError('Для обмена кодом разрешите сеть только этой команде через NET_DRY_RUN=0.')
                value = _prompt('Вставьте адрес из браузера')
            result = _connect(argv[0].split('-')[0], argv[1], value,
                              options.get('--state'), options.get('--page'))
            return common.say(result, 0 if result.get('ok') else 1)
        raise AuthError('Команды: instagram-url <аккаунт> [--api facebook|instagram]; youtube-url <аккаунт>; '
                        'instagram-code|youtube-code <аккаунт> --prompt [--state STATE] '
                        '[--page ID для Facebook]; telegram-token --prompt [--replace]; status; refresh.')
    except AuthError as error:
        return common.say({'ok': False, 'error': str(error)}, 1)
    except (OSError, ValueError, TypeError, KeyError):
        return common.say({'ok': False, 'error': 'Не удалось обработать доступы; проверьте JSON и права файлов.'}, 1)


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
