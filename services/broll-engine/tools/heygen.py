"""Direct HeyGen MCP client of the own B-roll mode: no Codex and no model in between (owner 2026-10-02).

The official MCP endpoint is called with JSON-RPC like any MCP client, so generations bill the HeyGen
plan exactly as before. Sign-in is OAuth (authorization code + PKCE) like Claude Code or Codex: the owner
opens the link and confirms in HeyGen; the browser returns to 127.0.0.1:53682, which an SSH tunnel brings
to this server, and the server exchanges the code itself. Tokens stay on the server (STATE, factory
0700/0600); this module refreshes them under a lock. HeyGen does not allow the device-code flow for
self-registered clients. Mutating tools are sent once; only reads are retried. Run as factory:
    heygen login                 prints the link, waits for the confirmation, then shows the plan
    heygen whoami                plan and remaining credits (read-only)
    heygen avatars               the owner's looks for the order form (read-only)
"""
import argparse
import base64
import hashlib
import html
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

MCP = 'https://mcp.heygen.com/mcp/v1'  # the protected resource the sign-in is bound to
MCP_URL = MCP + '/'  # where it answers: the address without the slash redirects (307)
ISSUER = 'https://api2.heygen.com'  # authorization server named by the MCP resource metadata
METADATA = ISSUER + '/.well-known/oauth-authorization-server'
STATE = Path(os.environ.get('HEYGEN_STATE', '/var/lib/video-factory/heygen'))
SCOPE = 'openid profile email'
CALLBACK_PORT = 53682
REDIRECT = f'http://127.0.0.1:{CALLBACK_PORT}/callback'
PROTOCOL = '2025-06-18'
READ_ONLY = {'get_asset', 'get_video', 'get_current_user', 'get_avatar_look', 'list_avatar_looks'}
PERSONAL = ('email', 'name', 'username', 'phone', 'url', 'avatar')


class HeyGenError(RuntimeError):
    pass


class Unauthorized(HeyGenError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http(method, url, *, form=None, body=None, headers=None, timeout=60):
    """(status, headers, bytes). Redirects are not followed: a token is never sent elsewhere."""
    data, sent = None, {'Accept': 'application/json', 'User-Agent': 'video-factory-own-broll/1'}
    if form is not None:
        data, sent['Content-Type'] = urllib.parse.urlencode(form).encode(), 'application/x-www-form-urlencoded'
    if body is not None:
        data, sent['Content-Type'] = json.dumps(body).encode(), 'application/json'
    sent.update(headers or {})
    request = urllib.request.Request(url, data=data, headers=sent, method=method)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            return response.status, response.headers, response.read(16 * 1024 * 1024)
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read(256 * 1024)


def as_json(raw):
    try:
        return json.loads(raw or b'{}')
    except ValueError:
        return {}


def load(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def write_secret(path, data):
    STATE.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(data, handle)
    os.replace(temp, path)


@contextmanager
def token_lock():
    """Two parallel orders must not refresh at once: a rotated refresh token is valid only once."""
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # Windows tests: a single process
        yield
        return
    with open(STATE / '.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


# ---------- sign-in ----------
def endpoints():
    """HeyGen's published sign-in endpoints, used only if they all belong to its authorization server."""
    status, _, raw = http('GET', METADATA)
    meta = as_json(raw)
    if status != 200 or not meta.get('authorization_endpoint'):
        raise HeyGenError(f'HeyGen не отдал настройки входа (HTTP {status})')
    keys = ('authorization_endpoint', 'registration_endpoint', 'token_endpoint')
    if meta.get('issuer') != ISSUER or not all(isinstance(meta.get(k), str) and meta[k].startswith(ISSUER + '/') for k in keys):
        raise HeyGenError('Настройки входа HeyGen указывают на чужой сервер — вход остановлен')
    return {k: meta[k] for k in keys}


def client():
    """Public OAuth client of this server, registered once with HeyGen (dynamic registration)."""
    saved = load(STATE / 'client.json')
    if saved and saved.get('authorization_endpoint'):
        return saved
    meta = endpoints()
    if not saved:
        status, _, raw = http('POST', meta['registration_endpoint'], body={
            'client_name': 'Video Factory — own B-roll', 'token_endpoint_auth_method': 'none',
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'],
            'redirect_uris': [REDIRECT], 'scope': SCOPE})
        registered = as_json(raw)
        if status not in (200, 201) or not registered.get('client_id'):
            raise HeyGenError(f'HeyGen не зарегистрировал клиента (HTTP {status}): '
                              f'{registered.get("error_description") or registered.get("error")}')
        saved = {'client_id': registered['client_id'], 'registered_at': int(time.time())}
    saved.update(authorization_endpoint=meta['authorization_endpoint'], token_endpoint=meta['token_endpoint'])
    write_secret(STATE / 'client.json', saved)
    return saved


def save_tokens(data, previous=None):
    tokens = {'access_token': data['access_token'],
              'refresh_token': data.get('refresh_token') or (previous or {}).get('refresh_token'),
              'expires_at': time.time() + int(data.get('expires_in') or 3600), 'obtained_at': int(time.time())}
    write_secret(STATE / 'oauth.json', tokens)
    return tokens


def callback_code(query, state):
    """The code from HeyGen's redirect; a foreign state or a refusal stops the sign-in."""
    params = urllib.parse.parse_qs(query)
    if params.get('state', [''])[0] != state:
        raise HeyGenError('Ответ входа не от этого запроса — вход остановлен')
    if 'error' in params:
        raise HeyGenError('HeyGen отказал во входе: ' + params.get('error_description', params['error'])[0])
    code = params.get('code', [''])[0]
    if not code:
        raise HeyGenError('HeyGen не вернул код входа')
    return code


def wait_for_callback(state, deadline):
    """One redirect to 127.0.0.1:53682 on this server (brought here by the owner's SSH tunnel)."""
    outcome = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != '/callback':
                self.send_response(404)
                self.end_headers()
                return
            try:
                outcome['code'] = callback_code(parsed.query, state)
                status, text = 200, 'Вход в HeyGen выполнен. Окно можно закрыть.'
            except HeyGenError as error:
                outcome['error'] = error
                status, text = 400, str(error)
            body = f'<!doctype html><meta charset="utf-8"><p style="font:18px sans-serif">{html.escape(text)}</p>'.encode()
            self.send_response(status)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(('127.0.0.1', CALLBACK_PORT), Handler) as server:
        server.timeout = 5
        while not outcome and time.time() < deadline:
            server.handle_request()
    if 'error' in outcome:
        raise outcome['error']
    if 'code' not in outcome:
        raise HeyGenError('Вход в HeyGen не подтверждён вовремя; повторите heygen login')
    return outcome['code']


def announce(url):
    print(json.dumps({'open': url}, ensure_ascii=False), flush=True)


def login(wait=600, receive=wait_for_callback, show=announce):
    """Authorization code with PKCE; the code is exchanged here, so tokens never leave the server."""
    c = client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_urlsafe(24)
    show(c['authorization_endpoint'] + '?' + urllib.parse.urlencode({
        'response_type': 'code', 'client_id': c['client_id'], 'redirect_uri': REDIRECT, 'scope': SCOPE, 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256', 'resource': MCP}))
    code = receive(state, time.time() + wait)
    status, _, raw = http('POST', c['token_endpoint'], form={
        'grant_type': 'authorization_code', 'code': code, 'redirect_uri': REDIRECT, 'client_id': c['client_id'],
        'code_verifier': verifier, 'resource': MCP})
    data = as_json(raw)
    if status != 200 or not data.get('access_token'):
        raise HeyGenError(f'HeyGen не выдал вход (HTTP {status}): {data.get("error_description") or data.get("error")}')
    save_tokens(data)
    return whoami()


def access_token(force_refresh=False):
    with token_lock():
        tokens = load(STATE / 'oauth.json')
        if not tokens:
            raise HeyGenError('HeyGen не подключён к режиму: нужен вход владельца (heygen login)')
        if not force_refresh and tokens['expires_at'] - 300 > time.time():
            return tokens['access_token']
        if not tokens.get('refresh_token'):
            raise HeyGenError('Вход в HeyGen истёк: нужен новый вход владельца (heygen login)')
        c = client()
        status, _, raw = http('POST', c['token_endpoint'], form={
            'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'], 'client_id': c['client_id'], 'resource': MCP})
        data = as_json(raw)
        if status != 200 or not data.get('access_token'):
            raise HeyGenError(f'HeyGen не продлил вход (HTTP {status}): нужен новый вход владельца (heygen login)')
        return save_tokens(data, tokens)['access_token']


# ---------- MCP ----------
def message_for(raw, content_type, ident):
    """The JSON-RPC response with this id, from plain JSON or a server-sent event stream."""
    if 'text/event-stream' not in (content_type or ''):
        return as_json(raw)
    for block in raw.decode('utf-8', errors='replace').replace('\r\n', '\n').split('\n\n'):
        data = '\n'.join(line[5:].lstrip() for line in block.split('\n') if line.startswith('data:'))
        if data:
            try:
                message = json.loads(data)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get('id') == ident:
                return message
    return {}


def rpc(token, method, params, *, ident=None, session=None, version=None):
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json, text/event-stream'}
    if session:
        headers['Mcp-Session-Id'] = session
    if version:
        headers['MCP-Protocol-Version'] = version
    body = {'jsonrpc': '2.0', 'method': method, 'params': params}
    if ident is not None:
        body['id'] = ident
    status, response_headers, raw = http('POST', MCP_URL, body=body, headers=headers, timeout=180)
    if status == 401:
        raise Unauthorized('HeyGen отклонил вход')
    if ident is None:
        if status not in (200, 202, 204):
            raise HeyGenError(f'HeyGen MCP {method}: HTTP {status}')
        return None, response_headers
    if status != 200:
        raise HeyGenError(f'HeyGen MCP {method}: HTTP {status}')
    message = message_for(raw, response_headers.get('Content-Type'), ident)
    if 'error' in message:
        raise HeyGenError(f'HeyGen MCP {method}: {(message["error"] or {}).get("message")}')
    if 'result' not in message:
        raise HeyGenError(f'HeyGen MCP {method}: нет ответа')
    return message['result'], response_headers


def tool_result(result):
    """Same shape the factory adapter returned: structuredContent, else JSON from the text block."""
    if result.get('isError'):
        text = ' '.join(b.get('text', '') for b in result.get('content', []) if b.get('type') == 'text')
        raise HeyGenError('HeyGen вернул ошибку: ' + text[:500])
    if result.get('structuredContent'):
        return result['structuredContent']
    for block in result.get('content', []):
        if block.get('type') == 'text':
            try:
                return json.loads(block['text'])
            except ValueError:
                continue
    raise HeyGenError('Ответ HeyGen не в JSON')


def call_once(tool, args, token):
    init, headers = rpc(token, 'initialize', {'protocolVersion': PROTOCOL, 'capabilities': {},
                                              'clientInfo': {'name': 'video-factory-own-broll', 'version': '1'}}, ident=1)
    session, version = headers.get('Mcp-Session-Id'), init.get('protocolVersion') or PROTOCOL
    rpc(token, 'notifications/initialized', {}, session=session, version=version)
    result, _ = rpc(token, 'tools/call', {'name': tool, 'arguments': args}, ident=2, session=session, version=version)
    return tool_result(result)


def call(tool, args):
    """One tool call. A rejected sign-in is retried once with a refreshed token (the server did nothing);
    a network failure is retried only for reads — a mutating call may already have happened."""
    attempts = 3 if tool in READ_ONLY else 1
    for attempt in range(attempts):
        try:
            try:
                return call_once(tool, args, access_token())
            except Unauthorized:
                return call_once(tool, args, access_token(force_refresh=True))
        except (OSError, TimeoutError) as error:
            if attempt == attempts - 1:
                raise HeyGenError(f'Нет связи с HeyGen ({tool}): {type(error).__name__}') from None
            time.sleep(5 * (attempt + 1))


def mcp_call(tool, args, directory, cancel=None):
    """Drop-in for the factory's Codex route: same arguments, same result; leaves a short receipt."""
    directory.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try:
        result = call(tool, args)
    except Exception as error:
        (directory / 'call.json').write_text(json.dumps({'tool': tool, 'route': 'direct-mcp', 'ok': False, 'at': int(started),
                                                         'error': str(error)[:500]}, ensure_ascii=False), encoding='utf-8')
        raise
    (directory / 'call.json').write_text(json.dumps({'tool': tool, 'route': 'direct-mcp', 'ok': True, 'at': int(started),
                                                     'seconds': round(time.time() - started, 1)}), encoding='utf-8')
    return result


def public(value):
    """Plan and credit fields only."""
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if not any(s in k.lower() for s in PERSONAL) and k.lower() not in ('id', 'user_id')}
    if isinstance(value, list):
        return [public(v) for v in value]
    return value


def whoami():
    return public(call('get_current_user', {}))


# Owner 2026-10-27: «V лучше, давай переезжать на Avatar V» — the engine of new orders (obr presenter()).
ENGINE = 'avatar_v'


def avatar_item(value):
    """One look as the order form needs it: usable only when completed and supporting ENGINE."""
    ident = value.get('id') if isinstance(value, dict) else None
    if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', ident):
        return None
    # 2026-11-15: heygen-mcp 1.30 dropped supported_api_engines from looks, while create_video_from_avatar's
    # avatar_v takes photo_avatar, digital_twin and studio_avatar looks alike. No list = a ready look of those types fits.
    kind = value.get('avatar_type')
    if isinstance(value.get('supported_api_engines'), list):
        fits = ENGINE in value['supported_api_engines']
    else:
        fits = kind in ('photo_avatar', 'digital_twin', 'studio_avatar')
    return {'id': ident, 'name': str(value.get('name') or ident)[:200],
            'available': value.get('status') == 'completed' and fits,
            'avatar_type': value.get('avatar_type') if value.get('avatar_type') in ('photo_avatar', 'digital_twin', 'studio_avatar') else 'unknown'}


def avatars():
    """The owner's own looks (read only), for the order form."""
    items, token = [], None
    for _ in range(4):
        args = {'ownership': 'private', 'limit': 50}
        if token:
            args['token'] = token
        data = call('list_avatar_looks', args)
        items += [x for x in map(avatar_item, data.get('items', [])) if x]
        if not data.get('has_more'):
            return {'items': items}
        token = data.get('next_page_token') or data.get('next_token') or data.get('token')
        if not token:
            break
    raise HeyGenError('HeyGen вернул неполный список образов')


def look(look_id):
    item = avatar_item(call('get_avatar_look', {'lookId': look_id}))
    if not item or item['id'] != look_id:
        raise HeyGenError('HeyGen не нашёл этот образ')
    return item


def main():
    ap = argparse.ArgumentParser(prog='heygen', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('op', choices=['login', 'whoami', 'avatars'])
    ap.add_argument('--wait', type=int, default=600)
    a = ap.parse_args()
    try:
        out = login(a.wait) if a.op == 'login' else whoami() if a.op == 'whoami' else avatars()
        print(json.dumps({'ok': True, **out}, ensure_ascii=False, indent=1))
        return 0
    except HeyGenError as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
