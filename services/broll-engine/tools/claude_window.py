"""One Claude account/window per new order. Measurements are quota percentages, not token estimates.

This guard measures the target and prevents silent account/window rollover. It cannot
promise that arbitrary creative work will fit the provider's remaining allowance.
"""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import claude_accounts

POLICY = 'single-window-v1'
REFRESH = 30
RESERVE = 15
SLOTS = 2


class WindowError(RuntimeError):
    pass


def owner(job):
    job = Path(job)
    try:
        cfg = json.loads((job / 'job.json').read_text()).get('claude_window') or {}
    except (OSError, ValueError):
        return None
    if cfg.get('policy') != POLICY:
        return None
    slug = cfg.get('owner_slug')
    if not isinstance(slug, str) or not slug or Path(slug).name != slug or slug in {'.', '..'}:
        raise WindowError('Некорректный владелец бюджета Claude')
    return job.parent / slug


def _load(path, default=None):
    if not path.exists():
        return {} if default is None else default
    return json.loads(path.read_text())


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.window-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=1)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def _read(account, previous=None):
    if claude_accounts.is_agy(account):   # 2026-12-02: agy's own usage report in the limits service's shape
        agy = claude_accounts._agy()
        return agy.window_row(agy.probe(account))
    _, limits = claude_accounts._services()
    access = claude_accounts._token(account)
    return limits._read((account['name'], account['name'], Path(account['home'])), access, previous)


def _windows(row):
    if row.get('status') != 'ok':
        raise WindowError('Не получен свежий замер квоты Claude; бюджет окна не подтверждён')
    windows = {w['window_minutes']: w for w in row.get('windows', [])}
    if not {300, 10080} <= windows.keys():
        raise WindowError('Claude не передал пятичасовой и недельный лимиты')
    if any(windows[n]['remaining_percent'] <= 0 for n in (300, 10080)):
        raise WindowError('Квота закреплённого аккаунта Claude исчерпана')
    return windows


def _registry(settings):
    return Path(settings['home']) / 'one-window-orders.json'


def environment(settings, job):
    """Bind once under a process lock; every role and scene copy gets the same credential."""
    root = owner(job)
    if root is None:
        return None
    path = root / 'agent' / 'claude-window.json'
    with _lock(path.with_suffix('.lock')):
        state = _load(path)
        configured = claude_accounts.accounts(settings)
        assigned = claude_accounts.assignment(settings, root)
        account = next(a for a in configured if a['name'] == assigned['account'])
        if not state:
            registry = _registry(settings)
            with _lock(registry.with_suffix('.lock')):
                leases = {k: v for k, v in _load(registry).items() if v['until'] > time.time()}
                if account['name'] in leases and leases[account['name']]['job'] != str(root):
                    raise WindowError('Закреплённый аккаунт занят другим роликом; смена аккаунта отключена')
                row = _read(account)
                windows = _windows(row)
                if windows[300]['remaining_percent'] < 90:
                    raise WindowError('Для нового ролика нужен остаток окна закреплённого аккаунта не меньше 90%; '
                                      'новых модельных запросов не отправлено')
                window = windows[300]
                state = {'policy': POLICY, 'account': account['name'], 'job': str(root),
                         'started_at': time.time(), 'resets_at': window['resets_at'],
                         'deadline': window['resets_at'] or time.time() + 5 * 3600,
                         'start_used_percent': window['used_percent'], 'latest': row,
                         'checked_at': time.time(), 'reserve_percent': RESERVE,
                         'calls': [], 'status': 'running'}
                leases[account['name']] = {'job': str(root), 'until': state['deadline']}
                _save(registry, leases)
            _save(path, state)
        if state['deadline'] <= time.time():
            raise WindowError('Пятичасовое окно этого ролика закончилось; переход на следующее окно отключён')
        if state['account'] != assigned['account']:
            raise WindowError('Бюджет не соответствует закреплённому аккаунту заказа')
        account = next((a for a in configured if a['name'] == state['account']), None)
        if account is None:
            raise WindowError('Закреплённый аккаунт Claude отсутствует в конфигурации')
        access = claude_accounts._token(account)
        if not access:
            raise WindowError('Требуется восстановить вход в закреплённый аккаунт Claude')
    return account, access, root


@contextmanager
def slot(settings, env):
    """Two live calls per account, across all processes (nested script critic needs a second slot)."""
    root = Path(env['CLAUDE_RUNTIME_WINDOW_JOB'])
    name = env['CLAUDE_RUNTIME_ACCOUNT']
    directory = Path(settings['home']) / 'one-window-slots'
    directory.mkdir(parents=True, exist_ok=True)
    handles = [(directory / f'{name}-{i}.lock').open('a') for i in range(SLOTS)]
    acquired = None
    try:
        while acquired is None:
            state = _load(root / 'agent/claude-window.json')
            if state.get('status') == 'quota_stop':
                raise WindowError('Расход квоты остановлен; новые задачи этого ролика не запускаются')
            if state['deadline'] <= time.time():
                raise WindowError('Пятичасовое окно ролика закончилось в очереди')
            for stream in handles:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = stream
                    break
                except BlockingIOError:
                    pass
            if acquired is None:
                time.sleep(.2)
        _refresh(settings, root, check=True)
        yield
    finally:
        for stream in handles:
            stream.close()


def _same_window(first, second):
    # Provider reset timestamps can drift by fractions of a second between reads.
    return first is None and second is None or (
        first is not None and second is not None and abs(first-second) < 60)


def _refresh(settings, root, check=False, force=False):
    path = root / 'agent/claude-window.json'
    with _lock(path.with_suffix('.lock')):
        state = _load(path)
        if check and state.get('status') == 'quota_stop':
            raise WindowError('Квота ролика исчерпана; автоматические повторы отключены')
        if state['deadline'] <= time.time():
            if check:
                raise WindowError('Окно ролика закончилось; автоматический переход отключён')
            return state
        if force or time.time() - state['checked_at'] >= REFRESH:
            account = next(a for a in claude_accounts.accounts(settings) if a['name'] == state['account'])
            row = _read(account, state.get('latest'))
            state.update(latest=row, checked_at=time.time())
            try:
                windows = _windows(row)
                reset = windows[300]['resets_at']
                if state['resets_at'] is not None and not _same_window(reset, state['resets_at']):
                    state['status'] = 'window_changed'
                    _save(path, state)
                    raise WindowError('Claude обновил окно; продолжение в другом окне отключено')
                if reset is not None:
                    state.update(resets_at=reset, deadline=min(state['deadline'], reset))
                state['reserve_reached'] = windows[300]['remaining_percent'] <= RESERVE
            except WindowError:
                _save(path, state)
                if check:
                    raise
            _save(path, state)
        if check:
            _windows(state['latest'])
            if state.get('status') == 'window_changed':
                raise WindowError('Окно ролика уже сменилось')
        return state


def record(settings, env, summary, *, model, effort, seconds, log):
    root = Path(env['CLAUDE_RUNTIME_WINDOW_JOB'])
    path = root / 'agent/claude-window.json'
    with _lock(path.with_suffix('.lock')):
        state = _load(path)
        state['calls'].append({'at': time.time(), 'account': env['CLAUDE_RUNTIME_ACCOUNT'],
                               'model': model, 'effort': effort, 'seconds': round(seconds, 1), 'log': str(log),
                               'tokens': summary['tokens'], 'failed': summary['failed'],
                               **{k: summary[k] for k in ('primary_tokens', 'auxiliary_tokens', 'model_usage',
                                                         'model_usage_scope', 'model_usage_delta',
                                                         'usage_notes') if k in summary}})
        if summary.get('single_window_stop'):
            state['status'] = 'quota_stop'
        _save(path, state)
    return _refresh(settings, root)


def resume(settings, job):
    """An explicit panel Continue can finish saved work in a new window, recording a missed target."""
    root = owner(job)
    if root is None:
        return
    path = root / 'agent/claude-window.json'
    with _lock(path.with_suffix('.lock')):
        state = _load(path)
        if not state or state['deadline'] > time.time():
            return
        account = next(a for a in claude_accounts.accounts(settings) if a['name'] == state['account'])
        row = _read(account)
        windows = _windows(row)
        reset = windows[300]['resets_at']
        if _same_window(reset, state['resets_at']):
            raise WindowError('Квота прежнего окна ещё не обновилась')
        registry = _registry(settings)
        with _lock(registry.with_suffix('.lock')):
            leases = _load(registry)
            lease = leases.get(account['name'], {})
            if lease.get('until', 0) > time.time() and lease.get('job') != str(root):
                raise WindowError('Закреплённый аккаунт занят другим роликом; смена аккаунта отключена')
            state.setdefault('previous_windows', []).append({
                k: state[k] for k in ('resets_at', 'deadline', 'start_used_percent', 'latest')})
            state.update(resets_at=reset, deadline=reset or time.time() + 5 * 3600,
                         latest=row, checked_at=time.time(), status='running', target_missed=True,
                         start_used_percent=windows[300]['used_percent'])
            leases[account['name']] = {'job': str(root), 'until': state['deadline']}
            _save(registry, leases)
        _save(path, state)


def complete(settings, job):
    root = owner(job)
    if root is None:
        return
    if not (root / 'delivery/final.mp4').is_file():
        raise WindowError('Нет готового ролика: целевой бюджет ещё не подтверждён')
    path = root / 'agent/claude-window.json'
    if not path.exists():
        return
    state = _refresh(settings, root, force=True)
    with _lock(path.with_suffix('.lock')):
        state = _load(path)
        accounts = {c['account'] for c in state['calls']}
        ok = (accounts == {state['account']} and time.time() <= state['deadline'] and state['status'] == 'running'
              and state['latest'].get('status') == 'ok' and not state.get('target_missed'))
        state.update(status='delivered_in_one_window' if ok else 'delivered_target_not_met', finished_at=time.time())
        state['quota_used_percent'] = None
        if state['latest'].get('status') == 'ok':
            windows = {w['window_minutes']: w for w in state['latest']['windows']}
            if 300 in windows and _same_window(windows[300]['resets_at'], state['resets_at']):
                state['quota_used_percent'] = max(0, windows[300]['used_percent'] - state['start_used_percent'])
        state['within_reserve_target'] = (state['quota_used_percent'] is not None
                                          and state['quota_used_percent'] <= 100-RESERVE)
        _save(path, state)
    registry = _registry(settings)
    with _lock(registry.with_suffix('.lock')):
        leases = _load(registry)
        if leases.get(state['account'], {}).get('job') == str(root):
            leases.pop(state['account'])
            _save(registry, leases)


def scene_fingerprint(copy, rows):
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode())
    # Include source and referenced local dependencies; a repair invalidates a completed scene.
    broll = Path(copy) / 'broll'
    for path in sorted(broll.rglob('*')):
        if path.is_file() and (path == broll / 'index.html' or path.is_relative_to(broll / 'assets')):
            digest.update(str(path.relative_to(broll)).encode())
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
    return digest.hexdigest()


def scene_ready(copy, rows):
    try:
        return _load(Path(copy) / 'review/window-scene-ready.json').get('sha256') == scene_fingerprint(copy, rows)
    except (OSError, ValueError):
        return False


def scene_done(copy, rows):
    _save(Path(copy) / 'review/window-scene-ready.json', {'sha256': scene_fingerprint(copy, rows), 'at': time.time()})
