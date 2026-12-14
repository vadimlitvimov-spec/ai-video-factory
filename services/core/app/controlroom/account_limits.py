"""Cached, read-only subscription limits for the factory's configured accounts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import threading
import time

from subscription_meter import ENV_KEYS, _identity, _snapshot


REFRESH_SECONDS = 60
_cache = {}
_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(account):
    # An account re-login invalidates its old reading, even inside the TTL.
    return (account['name'], str(account['home']), account['state'], _identity(account['home']))


def _windows(reading):
    result = []
    seen = set()
    for bucket in reading.get('buckets', []):
        try:
            used, minutes, reset = (bucket[k] for k in ('used_percent', 'window_minutes', 'resets_at'))
            if (bucket.get('status') != 'ok' or any(isinstance(v, bool) or not isinstance(v, (int, float))
                    or not math.isfinite(v) for v in (used, minutes, reset))
                    or not 0 <= used <= 100 or minutes <= 0 or not float(minutes).is_integer()
                    or reset <= time.time()):
                continue
            key = (bucket['limit_id'], int(minutes))
            if key in seen:
                continue
            seen.add(key)
            result.append({'limit_id': bucket['limit_id'], 'window_minutes': int(minutes),
                           'used_percent': used, 'remaining_percent': max(0, min(100, 100-used)),
                           'resets_at': reset})
        except (KeyError, TypeError):
            continue
    return sorted(result, key=lambda w: (w['limit_id'], -w['window_minutes']))


def _read(account, previous, expected_identity):
    checked = _now()
    result = {'name': account['name'], 'provider': 'codex',
              'label': {'primary': 'Основной аккаунт', 'secondary': 'Резервный аккаунт'}.get(account['name'], 'Аккаунт Codex'),
              'state': account['state'], 'status': 'unavailable',
              'observed_at': None, 'checked_at': checked, 'windows': []}
    if account['state'] in {'disabled', 'needs_auth'}:
        return result
    try:
        identity = _identity(account['home'])
        if not identity or identity != expected_identity:
            return result
        env = {k: v for k, v in os.environ.items() if k in ENV_KEYS}
        env['CODEX_HOME'] = str(account['home'])
        reading = _snapshot('codex', env)
        # Do not display the prior account's limit if credentials changed.
        if _identity(account['home']) != identity:
            return result
        windows = _windows(reading) if reading.get('status') == 'ok' else []
        if windows:
            return dict(result, status='ok', observed_at=reading['observed_at'], windows=windows)
    except Exception:
        # RPC/auth diagnostics may contain sensitive context. Never expose them.
        pass
    if previous and previous.get('windows'):
        return dict(result, status='stale', observed_at=previous['observed_at'], windows=previous['windows'])
    return result


def snapshot(store):
    """Only SELECT + account/rateLimits/read; no account state or auth DB writes."""
    with store.tx() as connection:
        connection.execute('SET TRANSACTION READ ONLY')
        accounts = connection.execute('SELECT name,home,state FROM accounts ORDER BY name').fetchall()
    # Never hold a database transaction while waiting for the remote reads.
    with _lock:
        current = [(account, _key(account)) for account in accounts]
        keys = {key for _, key in current}
        for old in list(_cache):
            if old not in keys:
                del _cache[old]
        pending = [(account, key) for account, key in current
                   if key not in _cache or time.monotonic()-_cache[key][0] >= REFRESH_SECONDS]
        if pending:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='account-limits') as pool:
                futures = [(key, pool.submit(_read, account, _cache.get(key, (0, None))[1], key[-1]))
                           for account, key in pending]
                for key, future in futures:
                    _cache[key] = (time.monotonic(), future.result())
        # Cached readings whose quota reset has passed must be labelled stale.
        rows = []
        for _, key in current:
            row = _cache[key][1]
            if row['status'] == 'ok' and any(w['resets_at'] <= time.time() for w in row['windows']):
                row = dict(row, status='stale')
            rows.append(row)
    return {'accounts': rows + claude_rows(), 'refresh_seconds': REFRESH_SECONDS}


# ---------- Claude (owner 2026-11-01): «Коллега 1» / «Коллега 2», limits from the factory's own readings ----------
CLAUDE_ENGINE = Path('/opt/video-factory-own-broll/engine.json')
CLAUDE_TOOLS = '/opt/video-factory-own-broll/tools'
CHECK_PAUSE = 60
_check_lock = threading.Lock()
_checking = set()   # accounts whose check is running now
_last_check = {}    # account name → time.monotonic() of its last check


def _claude():
    if CLAUDE_TOOLS not in sys.path:
        sys.path.append(CLAUDE_TOOLS)
    import claude_accounts
    settings = json.loads(CLAUDE_ENGINE.read_text()).get('claude') or {}
    return claude_accounts, settings, claude_accounts.accounts(settings)


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def claude_rows():
    """No requests: what Claude last reported to the factory for each configured account."""
    try:
        module, settings, configured = _claude()
        with module._limits(settings, write=False) as data:
            readings = {k: v for k, v in data.items() if isinstance(v, dict)}
        state = {'cooldowns': {}}
        pool = Path(settings.get('pool_state') or Path(settings['home']) / 'account-pool.json')
        if pool.is_file() and not pool.is_symlink() and pool.stat().st_size <= 65536:
            loaded = json.loads(pool.read_text())
            if isinstance(loaded, dict) and isinstance(loaded.get('cooldowns'), dict):
                state = loaded
    except Exception:
        return []
    now = time.time()
    refused = {}
    try:
        # owner 2026-11-12: «следующий» is the account that takes a new video by the rules (week, 5-hour window, one
        # video at a time on Pro); with the rules switched off — the one with the most left, as before
        if module.take_rules(settings).get('enabled') is False:
            following = module._choose(settings, configured, state, readings, {}) if len(configured) > 1 else None
        else:
            following = module._choose(settings, configured, state, readings, refused,
                                       at_work=module.videos_at_work(settings, module.running_units()))
            refused = {name: why for name, why in refused.items() if isinstance(why, str)}
    except Exception:
        following, refused = None, {}
    rows = []
    for account in configured:
        name = account['name']
        row = readings.get(name) or {}
        try:
            login = module._has_login(account)
        except Exception:
            login = False
        until = state['cooldowns'].get(name, 0)
        waiting = module._number(until) and until > now
        windows, stale = [], False
        for kind, minutes in (('five_hour', 300), ('seven_day', 10080)):
            window = (row.get('windows') or {}).get(kind)
            if not isinstance(window, dict) or not module._number(window.get('used')):
                continue
            used = window['used']
            reset = window['resets_at'] if module._number(window.get('resets_at')) else None
            if reset is not None and reset <= now:
                used, reset, stale = 0.0, None, True  # the window started over after the reading
            windows.append({'limit_id': 'claude', 'window_minutes': minutes, 'used_percent': round(used, 1),
                            'remaining_percent': round(max(0.0, 100 - used), 1), 'resets_at': reset})
        message = note = None
        verify = False
        if not login:
            message = ('Нужен вход: кнопка «Войти через Google» ниже, в «Аккаунтах Claude и Antigravity».'
                       if name.startswith('agy-acc-') else 'Нужен вход: bin/claude-login ' + name)
        elif row.get('error') == 'verification_required':
            verify = True
            message = ('Требуется верификация аккаунта: Anthropic не отвечает этому аккаунту, пока его владелец '
                       'не пройдёт проверку. Ролики сюда не идут. Открыть в браузере, где выполнен вход в claude.ai '
                       'этого аккаунта: ' + (row.get('url') or 'https://portal.anthropic.com/verify')
                       + ' — потом нажать «Обновить».')
        elif row.get('error'):
            message = 'Последняя проверка не ответила.'
        elif row.get('quiet'):
            note = 'Claude не прислал предупреждений о лимите: до лимитов далеко.'
        elif not windows:
            note = 'Замеров ещё не было — нажмите «Обновить».'
        if login and not message and refused.get(name):
            note = 'Новый ролик сейчас не возьмёт: ' + refused[name] + '.'
        value = None
        if login:
            value = 0.0 if waiting else module.score(settings, row, now)
        observed = row.get('observed_at')
        rows.append({'name': name, 'provider': 'claude', 'label': account.get('label') or name,
                     # The panel prints an unknown state as is, on a yellow badge.
                     'state': 'needs_auth' if not login else 'Требуется верификация' if verify
                     else 'cooldown' if waiting else 'ready',
                     'status': 'stale' if stale else 'ok' if windows else 'unavailable',
                     'message': message, 'note': note,
                     'observed_at': _iso(observed) if module._number(observed) else None, 'checked_at': _now(),
                     'windows': windows, 'videos': None if value is None else round(value, 1),
                     'next': name == following})
    return rows


def claude_check(name=None):
    """The «Обновить» button of one account card (owner 2026-11-16: «для каждого подключенного аккаунта, а не для
    всех сразу»): one short request to that account, at most once a minute per account. Two accounts can be checked
    at the same time. Without a name (after a sign-in from the panel) — every signed-in account that was not checked
    within the last minute."""
    try:
        module, settings, configured = _claude()
        signed = [a for a in configured if module._has_login(a)]
    except Exception:
        return {'ok': False, 'detail': 'Проверка не выполнена.'}
    if name is not None:
        signed = [a for a in signed if a['name'] == name]
        if not signed:
            return {'ok': False, 'detail': 'У этого аккаунта нет входа — проверять нечего.'}
    with _check_lock:
        now = time.monotonic()
        if name is not None and name in _checking:
            return {'ok': False, 'detail': 'Проверка этого аккаунта уже идёт.'}
        if name is not None and now - _last_check.get(name, -CHECK_PAUSE) < CHECK_PAUSE:
            return {'ok': False, 'detail': 'Лимиты этого аккаунта проверяли меньше минуты назад.'}
        todo = [a for a in signed if a['name'] not in _checking
                and now - _last_check.get(a['name'], -CHECK_PAUSE) >= CHECK_PAUSE]
        for account in todo:
            _checking.add(account['name'])
            _last_check[account['name']] = now
    try:
        if todo:
            module.limit_readings(settings, todo, check=True, force=True)
    except Exception:
        return {'ok': False, 'detail': 'Проверка не выполнена.'}
    finally:
        with _check_lock:
            _checking.difference_update(a['name'] for a in todo)
    return {'ok': True, 'accounts': claude_rows()}
