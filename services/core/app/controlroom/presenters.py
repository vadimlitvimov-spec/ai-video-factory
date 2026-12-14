"""Read-only presenter catalogs through existing provider authorizations.

HeyGen uses Codex's native MCP RPC without a model turn. ElevenLabs metadata
is published by the existing Windows bridge, so its API key stays on Windows.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import select
import subprocess
import threading
import time
from urllib.parse import urlparse


CATALOG = Path('/srv/video-factory/projects/voice-bridge/catalog.json')
CODEX_PROFILE = '/var/lib/video-factory/codex-primary'
TOOLS = ('list_avatar_looks', 'get_avatar_look')
TTL = 300
REFRESH_COOLDOWN = 10
_cache = {}
_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _https(value):
    if not isinstance(value, str) or len(value) > 8192:
        return None
    try:
        parsed = urlparse(value)
        return value if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


class _Client:
    """Bounded native MCP client: no turns, credentials, or raw provider logs."""
    def __init__(self):
        cmd = ['codex', 'app-server', '--stdio', '-c', 'web_search="disabled"',
               '-c', 'mcp_servers.heygen.required=true',
               '-c', 'mcp_servers.heygen.startup_timeout_sec=20',
               '-c', 'mcp_servers.heygen.enabled_tools='+json.dumps(TOOLS)]
        for feature in ('shell_tool', 'unified_exec', 'apps', 'browser_use', 'computer_use',
                        'plugins', 'hooks', 'multi_agent'):
            cmd += ['--disable', feature]
        env = {k:v for k,v in os.environ.items() if k in
               {'PATH', 'HOME', 'LANG', 'LC_ALL', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}}
        env['CODEX_HOME'] = CODEX_PROFILE
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env, cwd='/opt/video-factory')
        self.buffer = b''
        self.sequence = 0
        self.deadline = time.monotonic()+50
        try:
            self.rpc('initialize', {'clientInfo':{'name':'video_factory_presenters', 'version':'1.0'},
                                   'capabilities':{'experimentalApi':True}})
            self.send({'method':'initialized', 'params':{}})
            result = self.rpc('thread/start', {'cwd':'/opt/video-factory', 'ephemeral':True,
                              'approvalPolicy':'never', 'sandbox':'read-only'})
            self.thread = result['thread']['id']
            inventory = self.rpc('mcpServerStatus/list', {'threadId':self.thread, 'detail':'toolsAndAuthOnly'})
            server = next((s for s in inventory.get('data', []) if s.get('name') == 'heygen'), {})
            if server.get('runtimeStatus') != 'connected' or not set(TOOLS).issubset(set(server.get('tools', {}))):
                raise RuntimeError('heygen_unavailable')
        except Exception:
            self.close()
            raise

    def send(self, value):
        self.p.stdin.write((json.dumps(value)+'\n').encode())
        self.p.stdin.flush()

    def rpc(self, method, params):
        self.sequence += 1
        request_id = 'presenter-'+str(self.sequence)
        self.send({'id':request_id, 'method':method, 'params':params})
        while time.monotonic() < self.deadline:
            if b'\n' not in self.buffer:
                if not select.select([self.p.stdout], [], [], min(1, max(.01, self.deadline-time.monotonic())))[0]:
                    continue
                chunk = os.read(self.p.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError('heygen_disconnected')
                self.buffer += chunk
                if len(self.buffer) > 4*1024*1024:
                    raise RuntimeError('heygen_response_too_large')
                continue
            line, self.buffer = self.buffer.split(b'\n', 1)
            event = json.loads(line)
            if event.get('id') == request_id:
                if event.get('error'):
                    raise RuntimeError('heygen_rpc_failed')
                return event['result']
            if 'id' in event and 'method' in event:
                # A catalog read must never approve a provider mutation or login.
                raise RuntimeError('heygen_requires_interaction')
        raise TimeoutError('heygen_catalog_timeout')

    def call(self, tool, arguments):
        if tool not in TOOLS:
            raise ValueError('Unsupported presenter read')
        result = self.rpc('mcpServer/tool/call', {'threadId':self.thread,
                          'server':'heygen', 'tool':tool, 'arguments':arguments})
        if result.get('isError'):
            raise RuntimeError('heygen_read_failed')
        data = result.get('structuredContent')
        if not isinstance(data, dict):
            for block in result.get('content', []):
                if block.get('type') == 'text':
                    try:
                        data = json.loads(block['text'])
                        break
                    except (TypeError, ValueError):
                        pass
        if not isinstance(data, dict) or data.get('error'):
            raise RuntimeError('heygen_invalid_response')
        return data

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(timeout=3)
        self.p.stdin.close()
        self.p.stdout.close()


def _avatar(value):
    identifier = value.get('id')
    if not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', identifier):
        raise ValueError('Invalid avatar identifier')
    engines = value.get('supported_api_engines')
    engines = [x for x in (engines if isinstance(engines, list) else []) if x in ('avatar_iii','avatar_iv','avatar_v')]
    status = value.get('status')
    available = status == 'completed' and 'avatar_iii' in engines
    return {'id':identifier, 'name':str(value.get('name') or identifier)[:200],
            'engine':'avatar_iii', 'status':'available' if available else 'unavailable',
            'provider_status':status if status in ('completed','processing','failed') else 'unknown',
            'supported_engines':engines,
            'avatar_type':value.get('avatar_type') if value.get('avatar_type') in ('photo_avatar','digital_twin','studio_avatar') else 'unknown',
            'group_id':str(value.get('group_id') or '')[:128], 'preview_url':_https(value.get('preview_image_url'))}


def _list_avatars():
    client = _Client()
    try:
        items, token = [], None
        for _ in range(4):
            arguments = {'ownership':'private', 'limit':50}
            if token:
                arguments['token'] = token
            data = client.call('list_avatar_looks', arguments)
            items.extend(_avatar(value) for value in data.get('items', []))
            if not data.get('has_more'):
                return items
            token = data.get('next_page_token') or data.get('next_token') or data.get('token')
            if not token:
                raise RuntimeError('heygen_incomplete_catalog')
        raise RuntimeError('heygen_catalog_limit')
    finally:
        client.close()


def avatars(store=None, *, refresh=False):
    with _lock:
        saved = _cache.get('avatars')
        if saved and time.monotonic()-saved[0] < (REFRESH_COOLDOWN if refresh else TTL):
            return saved[1]
        previous = saved[1] if saved else None
        try:
            items = _list_avatars()
            result = {'status':'ok', 'items':items, 'observed_at':_now(), 'message':''}
        except Exception:
            result = {'status':'stale' if previous and previous['items'] else 'unavailable',
                      'items':previous['items'] if previous else [],
                      'observed_at':previous['observed_at'] if previous else None,
                      'message':'HeyGen сейчас не вернул каталог. Попробуйте обновить список позже.'}
        result.update(creator_url='https://app.heygen.com/avatars', refresh_seconds=TTL)
        _cache['avatars'] = (time.monotonic(), result)
        return result


def resolve_avatar(look_id):
    if not isinstance(look_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', look_id):
        raise ValueError('Неверный ID аватара')
    catalog = avatars()
    if catalog['status'] == 'ok':
        match = next((v for v in catalog['items'] if v['id'] == look_id), None)
        if match:
            if match['status'] != 'available':
                raise ValueError('Этот аватар ещё не готов или не поддерживает Avatar III')
            return match
    client = None
    try:
        client = _Client()
        value = _avatar(client.call('get_avatar_look', {'lookId':look_id}))
    except Exception:
        raise ValueError('Не удалось проверить аватар в HeyGen. Обновите список и повторите.') from None
    finally:
        if client is not None:
            client.close()
    if value['id'] != look_id or value['status'] != 'available':
        raise ValueError('Этот аватар ещё не готов или не поддерживает Avatar III')
    return value


def voices(store=None):
    result = {'status':'unavailable', 'items':[], 'observed_at':None,
              'message':'Каталог ElevenLabs ещё не получен от голосового моста.', 'refresh_seconds':TTL}
    try:
        if CATALOG.stat().st_size > 1024*1024:
            return result
        value = json.loads(CATALOG.read_text(encoding='utf-8'))
        observed = datetime.fromisoformat(value['observed_at'])
        age = (datetime.now(timezone.utc)-observed).total_seconds()
        items = []
        for item in value.get('items', []):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', item.get('id', '')):
                continue
            items.append({'id':item['id'], 'name':str(item.get('name') or item['id'])[:200],
                          'category':str(item.get('category') or '')[:80], 'status':'available',
                          'preview_url':_https(item.get('preview_url'))})
        good = value.get('status') == 'ok' and 0 <= age <= 900
        result.update(status='ok' if good else 'stale', items=items, observed_at=value['observed_at'],
                      message='' if good else 'Каталог может быть устаревшим. Голос проверится до начала озвучки.')
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return result
