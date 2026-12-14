"""Round-robin assignment of orders to Claude accounts, with permanent order affinity."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import hashlib
import json
import re
import math
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path


def _services():
    app = '/opt/video-factory/app'
    if app not in sys.path:
        sys.path.insert(0, app)
    from controlroom import claude_limit_auth, claude_limits
    return claude_limit_auth, claude_limits


AGY = 'agy-acc-'   # 2026-12-02: Antigravity accounts of the pool (tools/agy_run.py); every other account is Claude


def is_agy(account):
    return isinstance(account, dict) and str(account.get('name') or '').startswith(AGY)


def _agy():
    import agy_run   # only for an Antigravity account: the Claude paths never load it
    return agy_run


def _keep_owner(path):
    """Owner 2026-12-06 («Да, всё»): a run as root (15 tests, a manual check) rewrote account-pool.json as root 0600 and
    every order of the factory user fell on PermissionError (04.12, 05.12 23:30). A file written here keeps the owner of
    its folder, whoever writes it."""
    if os.geteuid() != 0:
        return
    try:
        folder = os.stat(os.path.dirname(os.path.abspath(path)))
        if folder.st_uid != 0 and os.lstat(path).st_uid != folder.st_uid:
            os.chown(path, folder.st_uid, folder.st_gid, follow_symlinks=False)
    except OSError:
        pass


def accounts(settings):
    if settings.get('enabled') is False:
        return []
    configured = settings.get('pool_accounts', settings.get('accounts'))
    if configured is None:
        return [{'name': 'claude-own-broll', 'home': settings['home']}]
    # Owner approved all three sign-ins; rotation is between orders only.
    allowed = {'claude-shared': '/var/lib/video-factory/claude',
               'claude-own-broll': '/var/lib/video-factory/claude-own-broll',
               'claude-third': '/var/lib/video-factory/claude-third',
               # 2026-11-03: «Коллега 3» signs in with `claude-login claude-fourth`.
               'claude-fourth': '/var/lib/video-factory/claude-fourth',
               # 2026-11-10: «Коллега 4» signs in with `claude-login claude-fifth`.
               'claude-fifth': '/var/lib/video-factory/claude-fifth'}
    # 2026-11-12: accounts added from the panel («Аккаунты Claude», tools/claude_connect.py).
    allowed.update({f'claude-acc-{i}': f'/var/lib/video-factory/claude-acc-{i}' for i in range(1, 11)})
    # 2026-12-02 (owner: «устанавливай антигравити и готовь инфраструктуру под него»): an Antigravity CLI account
    # stands in the same pool as agy-acc-N (tools/agy_run.py runs the work, its sign-in and limits)
    allowed.update({f'{AGY}{i}': f'/var/lib/video-factory/{AGY}{i}' for i in range(1, 11)})   # 03.12: до 10 Google
    if (not isinstance(configured, list) or not configured
            or any(not isinstance(a, dict) or a.get('name') not in allowed
                   or a.get('home') != allowed[a['name']] for a in configured)
            or len({a['name'] for a in configured}) != len(configured)):
        raise RuntimeError('Некорректный список рабочих аккаунтов Claude')
    return configured


def signed_in(settings):
    return any(_has_login(a) for a in accounts(settings))


def _token(account):
    if is_agy(account):   # agy keeps its own sign-in; the factory only needs to know there is one
        agy = _agy()
        return agy.TOKEN if agy.has_login(account) else None
    auth, _ = _services()
    home = Path(account['home'])
    if auth.configured(home):
        _, limits = _services()
        return auth.read_token(home, limits._opener)
    try:
        path = home / 'oauth.env'
        if path.stat().st_size > 8192:
            return None
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('CLAUDE_CODE_OAUTH_TOKEN='):
                return line.split('=', 1)[1].strip().strip('\"\'') or None
    except OSError:
        pass
    return None


@contextmanager
def _state(settings):
    path = Path(settings.get('pool_state') or Path(settings['home']) / 'account-pool.json')
    lock_path = path.with_suffix('.lock')
    if path.is_symlink() or lock_path.is_symlink():
        raise RuntimeError('Некорректный файл состояния аккаунтов Claude')
    with lock_path.open('a') as lock:
        os.chmod(lock_path, 0o600)
        _keep_owner(lock_path)
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Не удалось заблокировать выбор аккаунта Claude') from None
                time.sleep(.02)
        state = {'cooldowns': {}}
        if path.exists():
            if path.stat().st_size > 65536:
                raise RuntimeError('Некорректный файл состояния аккаунтов Claude')
            state = json.loads(path.read_text())
            if not isinstance(state, dict) or not isinstance(state.get('cooldowns'), dict):
                raise RuntimeError('Некорректный файл состояния аккаунтов Claude')
        now = time.time()
        state['cooldowns'] = {name: until for name, until in state['cooldowns'].items()
                              if isinstance(until, (int, float)) and not isinstance(until, bool)
                              and math.isfinite(until) and now < until <= now + 32 * 86400}
        yield state
        fd, temporary = tempfile.mkstemp(prefix='.account-pool-', dir=path.parent)
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(state, stream)
                stream.flush()
                os.fsync(stream.fileno())
            _keep_owner(temporary)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def mark_limited(settings, name, seconds):
    if name not in {a['name'] for a in accounts(settings)}:
        raise RuntimeError('Неизвестный аккаунт Claude')
    seconds = max(60, min(float(seconds), 31 * 86400))
    with _state(settings) as state:
        state['cooldowns'][name] = max(state['cooldowns'].get(name, 0), time.time() + seconds)


def order_root(job):
    """Working copies of one lite order share its parent assignment (including older copies)."""
    root = Path(job).resolve()
    data = json.loads((root / 'job.json').read_text())
    parent = data.get('claude_parent_job')
    if parent:
        if not isinstance(parent, str) or Path(parent).name != parent or parent in {'.', '..'}:
            raise RuntimeError('Некорректный родитель заказа Claude')
        candidate = root.parent / parent
    elif '-b-' in root.name:
        candidate = root.parent / root.name.rsplit('-b-', 1)[0]
        if not (candidate / 'job.json').is_file():
            return root
    else:
        return root
    original = json.loads((candidate / 'job.json').read_text())
    if (original.get('slug') != candidate.name or original.get('pipeline') != 'lite'
            or data.get('pipeline') != 'lite' or not root.name.startswith(candidate.name + '-b-')):
        raise RuntimeError('Некорректная рабочая копия заказа Claude')
    return candidate.resolve()


def _assignment_path(settings, job):
    root = order_root(job)
    folder = Path(settings.get('assignment_dir') or Path(settings['home']) / 'account-assignments')
    if folder.is_symlink():
        raise RuntimeError('Некорректный каталог закреплений Claude')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = hashlib.sha256(str(root).encode()).hexdigest()
    return root, folder / (key + '.json')


def _read_assignment(path, root, names):
    if path.is_symlink() or (path.exists() and path.stat().st_size > 8192):
        raise RuntimeError('Некорректное закрепление аккаунта Claude')
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get('job') != str(root) or data.get('account') not in names:
        raise RuntimeError('Закреплённый аккаунт Claude недоступен; автоматическая замена запрещена')
    return data


# ---------- remaining limits: a new video goes to the account with the most left (owner 2026-11-01) ----------
# Share of each window one video used on 01.11 (The Agency: +65 % of the 5-hour window, +6 % of the week).
VIDEO_COST = {'five_hour': 65.0, 'seven_day': 6.0}
FRESH_SECONDS = 15 * 60


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


@contextmanager
def _limits(settings, write=True):
    path = Path(settings.get('limits_state') or Path(settings['home']) / 'account-limits.json')
    lock_path = path.with_suffix('.lock')
    if path.is_symlink() or lock_path.is_symlink():
        raise RuntimeError('Некорректный файл остатков Claude')
    with lock_path.open('a') as lock:
        os.chmod(lock_path, 0o600)
        _keep_owner(lock_path)
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Не удалось заблокировать остатки Claude') from None
                time.sleep(.02)
        data = {}
        try:
            if path.exists() and path.stat().st_size <= 65536:
                data = json.loads(path.read_text())
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        yield data
        if write:
            fd, temporary = tempfile.mkstemp(prefix='.account-limits-', dir=path.parent)
            try:
                with os.fdopen(fd, 'w') as stream:
                    json.dump(data, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                _keep_owner(temporary)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)


def _windows_of(info):
    """Used percent of each window from one rate_limit_event of the CLI (utilization there is 0..1)."""
    found = {}
    unified = info.get('unifiedWindows')
    if isinstance(unified, dict):
        for kind, window in unified.items():
            if isinstance(kind, str) and isinstance(window, dict) and _number(window.get('utilization')):
                found[kind] = {'used': min(100.0, max(0.0, window['utilization'] * 100)),
                               'resets_at': window['resetsAt'] if _number(window.get('resetsAt')) else None}
    kind = info.get('rateLimitType')
    if isinstance(kind, str):
        used = 1.0 if info.get('status') == 'rejected' else info.get('utilization')
        if _number(used) and (kind not in found or info.get('status') == 'rejected'):
            found[kind] = {'used': min(100.0, max(0.0, used * 100)),
                           'resets_at': info['resetsAt'] if _number(info.get('resetsAt'))
                           else (found.get(kind) or {}).get('resets_at')}
    return found


def _readings_from(events):
    found, seen = {}, False
    for event in events:
        if (isinstance(event, dict) and event.get('type') == 'rate_limit_event'
                and isinstance(event.get('rate_limit_info'), dict)):
            seen = True
            found.update(_windows_of(event['rate_limit_info']))
    return found, seen


def observe(settings, name, events):
    """Keep the latest limits the CLI reported while working; no extra requests."""
    found, _ = _readings_from(events)
    if not found:
        return None
    with _limits(settings) as data:
        row = data.get(name) if isinstance(data.get(name), dict) else {}
        windows = dict(row.get('windows') or {})
        windows.update(found)
        data[name] = {'windows': windows, 'observed_at': time.time(), 'source': 'work'}
        return data[name]


VERIFY_URL = re.compile(r'https://portal\.anthropic\.com/verify\?org=[0-9a-f-]{36}')


def _verification(events):
    """Anthropic refuses the account until its owner passes verification (403 verification_required)."""
    for event in events:
        if not isinstance(event, dict):
            continue
        text = event.get('result') if event.get('type') == 'result' else None
        if event.get('error') == 'verification_required' or (
                isinstance(text, str) and event.get('is_error') and 'portal.anthropic.com/verify' in text):
            link = VERIFY_URL.search(json.dumps(event))
            return {'error': 'verification_required', 'url': link.group(0) if link else None,
                    'observed_at': time.time()}
    return None


PROXY_KEYS = ('HTTPS_PROXY', 'HTTP_PROXY', 'https_proxy', 'http_proxy', 'NO_PROXY', 'no_proxy', 'ALL_PROXY', 'all_proxy')


def proxy_env(account):
    """Owner 2026-11-17: every account goes out through its OWN proxy so that Anthropic does not see several accounts
    working at once from one address (the laptop leaves through the VPS 203.0.113.10). <home>/proxy.url (one line,
    http://login:password@host:port, factory 600). No file — the account goes out directly as before. A file that is
    there but unreadable or empty raises: the account must not quietly fall back to the shared address."""
    path = Path(account['home']) / 'proxy.url'
    if not path.exists():
        return {}
    url = path.read_text(encoding='utf-8').strip()
    if not url.startswith(('http://', 'https://')):
        raise RuntimeError(f'Прокси аккаунта Claude {account.get("name")}: пустой или неверный proxy.url')
    local = 'localhost,127.0.0.1,::1'
    return {'HTTPS_PROXY': url, 'HTTP_PROXY': url, 'https_proxy': url, 'http_proxy': url,
            'NO_PROXY': local, 'no_proxy': local}


def _probe(settings, account, timeout=90):
    """One short request through the CLI: the reply comes with the account's limits."""
    if is_agy(account):   # `agy usage --json`, no model turn
        return _agy().probe(account, timeout)
    token = _token(account)
    if not token:
        return {'error': 'needs_login', 'observed_at': time.time()}
    binary = (Path('/opt/video-factory-own-broll-claude') / str(settings.get('version') or '2.1.303')
              / 'node_modules' / '.bin' / 'claude')
    env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': os.environ.get('HOME') or '/home/factory',
           'LANG': 'C.UTF-8', 'CLAUDE_CONFIG_DIR': str(Path(account['home']) / 'config'),
           'CLAUDE_CODE_OAUTH_TOKEN': token, 'DISABLE_AUTOUPDATER': '1', 'DISABLE_TELEMETRY': '1',
           'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1', 'DISABLE_ERROR_REPORTING': '1'}
    try:
        env.update(proxy_env(account))
    except (OSError, RuntimeError):
        return {'error': 'check_failed', 'observed_at': time.time()}
    try:
        done = subprocess.run([str(binary), '-p', 'Ответь одним словом: да', '--model', 'haiku', '--tools', '',
                               '--output-format', 'stream-json', '--verbose', '--no-session-persistence'],
                              input=b'', stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, cwd='/tmp', env=env)
    except (OSError, subprocess.SubprocessError):
        return {'error': 'check_failed', 'observed_at': time.time()}
    events = []
    for line in done.stdout.decode('utf-8', errors='replace').splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    blocked = _verification(events)
    if blocked:
        return blocked
    found, seen = _readings_from(events)
    answered = any(isinstance(e, dict) and e.get('type') == 'result' and not e.get('is_error') for e in events)
    if not seen and not answered:
        return {'error': 'check_failed', 'observed_at': time.time()}
    # No limit event with a normal answer: every window is below the CLI's warning threshold.
    return {'windows': found, 'observed_at': time.time(), 'source': 'check', 'quiet': not seen}


def limit_readings(settings, configured, check=None, force=False, timeout=90):
    """Readings for choosing a new video's account; with limit_check, asks accounts whose reading is old."""
    now = time.time()
    with _limits(settings, write=False) as data:
        stored = {k: v for k, v in data.items() if isinstance(v, dict)}
    check = settings.get('limit_check') is True if check is None else check
    stale = [a for a in configured if check and (force or
        not _number((stored.get(a['name']) or {}).get('observed_at'))
        or now - stored[a['name']]['observed_at'] > FRESH_SECONDS or stored[a['name']].get('error'))]
    if stale:
        with ThreadPoolExecutor(max_workers=len(stale), thread_name_prefix='claude-check') as pool:
            results = list(pool.map(lambda a: _probe(settings, a, timeout), stale))
        with _limits(settings) as data:
            for account, row in zip(stale, results):
                data[account['name']] = row
            stored = {k: v for k, v in data.items() if isinstance(v, dict)}
    return stored


def score(settings, row, now=None):
    """How many videos the account can still make without waiting: the smallest over its windows.

    A window that has already started over counts as full; an account never seen near a limit counts as full.
    """
    now = time.time() if now is None else now
    row = row if isinstance(row, dict) else {}
    if row.get('error'):
        return None
    cost = dict(VIDEO_COST, **(settings.get('video_cost') or {}))
    value = min(100.0 / c for c in cost.values())
    for kind, window in (row.get('windows') or {}).items():
        if not isinstance(window, dict) or not _number(window.get('used')):
            continue
        if _number(window.get('resets_at')) and window['resets_at'] <= now:
            continue
        per_video = cost.get(kind) or (cost['seven_day'] if kind.startswith('seven_day') else cost['five_hour'])
        value = min(value, max(0.0, 100.0 - window['used']) / per_video)
    return value


def _has_login(account):
    """Signed in, checked without reading or refreshing the account's token."""
    if is_agy(account):
        return _agy().has_login(account)
    auth, _ = _services()
    home = Path(account['home'])
    return bool(auth.configured(home) or (home / 'oauth.env').is_file())


# ---------- owner 2026-11-12: which account takes a new video ----------
# «если недельный лимит меньше 5% или если пятичасовое окно меньше 80%» — the account does not take a new video;
# «один аккаунт не берет в работу сразу несколько роликов (если только он не на тарифе мах/ультра)».
# engine.json → claude.take_rules changes the numbers ("enabled": false returns the old choice by the most left);
# an account's plan is claude.pool_accounts[].plan (pro when absent).
# size: how many Pro limits the plan holds — the same video takes that many times less of its windows, so the
# two percents are divided by it. parallel: videos at once, 0 = any number.
TAKE = {'enabled': True, 'week_left_min': 5.0, 'window_left_min': 80.0,
        'plans': {'pro': {'size': 1, 'parallel': 1}, 'max': {'size': 5, 'parallel': 0},
                  'ultra': {'size': 10, 'parallel': 0}},
        # owner 2026-12-03: an Antigravity (Gemini 4 Neon) video takes ~8 % of the week and ~45 % of the 5-hour window
        # (graphics on xhigh) — its own numbers instead of the Claude ones; empty = the Claude numbers
        'agy': {'week_left_min': 8.0, 'window_left_min': 45.0}}
RECHECK_SECONDS = 15 * 60


def take_rules(settings):
    own = settings.get('take_rules') if isinstance(settings.get('take_rules'), dict) else {}
    rules = dict(TAKE, **{k: v for k, v in own.items() if k != 'plans'})
    rules['plans'] = dict(TAKE['plans'], **(own['plans'] if isinstance(own.get('plans'), dict) else {}))
    return rules


def _unit(slug):
    """The order's systemd unit, named as launcher.unit names it."""
    return 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]


def running_units():
    """Order units at work now; nothing when systemd does not answer."""
    try:
        done = subprocess.run(['systemctl', 'list-units', '--type=service', '--state=active,activating,reloading',
                               '--no-legend', '--plain', 'own-broll-*'], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.split()[0].removesuffix('.service') for line in done.stdout.splitlines() if line.strip()}


# Owner 2026-12-01 «Да, почини»: at 01:07 МСК an order failed («voice: не дождались»), its Pro account looked free,
# the queue gave it to the next video at 01:08:41 and 9 s later the order repairer went on with the failed order on
# the same account: two videos on one Pro, the 5-hour window ran out within the hour. Now a bound order that is about
# to go on keeps its account: queued, its repair agent at work (it calls Claude on the order's account), or failed
# less than PENDING_SECONDS ago (the order repairer and the account watchdog look every 5 minutes).
PENDING_SECONDS = 15 * 60


def _repair_unit(slug):
    """The repair agent's unit, named as tools/order_repair.py → repair_unit names it."""
    return 'order-repair-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:70]


def repair_units():
    """Order repair agents at work now; nothing when systemd does not answer."""
    try:
        done = subprocess.run(['systemctl', 'list-units', '--type=service', '--state=active,activating,reloading',
                               '--no-legend', '--plain', 'order-repair-*'], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.split()[0].removesuffix('.service') for line in done.stdout.splitlines() if line.strip()}


def _pending(root, now, repairs):
    """A bound order that is not running but goes on with its account soon. True — queued or being repaired (no known
    end); a moment — failed recently, it stops holding the account then; None — it does not hold it."""
    slug, base = root.name, root.parent.parent
    exit_path = root / 'agent' / 'last-exit.json'
    try:
        if (base / 'queue' / f'{slug}.json').exists() or _repair_unit(slug) in repairs:
            return True
        if not exit_path.is_file():
            return None
        changed = exit_path.stat().st_mtime
        if now - changed > PENDING_SECONDS + 60:
            return None
        if (base / 'trash' / f'{slug}.json').exists() or (root / 'agent' / 'question.md').is_file():
            return None   # in the trash, or the owner has to answer first
        info = json.loads(exit_path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or info.get('stopped_by') or info.get('exit') in (0, None):
        return None       # done, or stopped by the owner
    try:
        finished = datetime.fromisoformat(str(info.get('finished')).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError, OverflowError):
        finished = changed
    until = finished + PENDING_SECONDS
    return until if until > now else None


def videos_at_work(settings, running, skip=None, pending=True, free_at=None, repairs=None):
    """Account → how many videos bound to it are at work (skip: the order that is asking): a running order unit and,
    with pending, an order about to go on with its account (_pending). free_at, when a dict is given, gets for each
    busy account when its pending orders stop holding it — None if a running, queued or repaired order holds it.
    repairs: the repair agents' units, when the caller has asked systemd already (outside the pool lock)."""
    folder = Path(settings.get('assignment_dir') or Path(settings['home']) / 'account-assignments')
    counts, ends = {}, {}
    if folder.is_symlink() or not folder.is_dir():
        return counts
    running = set(running or ())
    now = time.time()
    if repairs is None:
        repairs = repair_units() if pending else set()
    for path in folder.glob('*.json'):
        try:
            if path.is_symlink() or path.stat().st_size > 8192:
                continue
            data = json.loads(path.read_text())
            job, name = data['job'], data['account']
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not isinstance(job, str) or not isinstance(name, str) or job == skip:
            continue
        if _unit(Path(job).name) in running:
            hold = True
        else:
            hold = _pending(Path(job), now, repairs) if pending else None
        if hold is None:
            continue
        counts[name] = counts.get(name, 0) + 1
        if hold is True:
            ends[name] = None
        elif ends.get(name, 0) is not None:
            ends[name] = max(ends.get(name, 0), hold)
    if free_at is not None:
        free_at.update(ends)
    return counts


def _plan(rules, account):
    plan = rules['plans'].get(str(account.get('plan') or 'pro').lower())
    return plan if isinstance(plan, dict) else TAKE['plans']['pro']


def refusal(settings, account, row, now, cooldown=0, at_work=0, free_at=None):
    """Why the account does not take a new video now: (reasons, when to look again); None when it takes one.

    The time is None when it depends on another video finishing or on a sign-in, not on the clock. free_at: when the
    videos that keep the account busy stop holding it, if that is known (videos_at_work → free_at).
    """
    rules = take_rules(settings)
    plan = _plan(rules, account)
    size = plan['size'] if _number(plan.get('size')) and plan['size'] > 0 else 1
    if not _has_login(account):
        return ['нет входа'], None
    row = row if isinstance(row, dict) else {}
    if row.get('error') == 'verification_required':
        return ['требуется верификация'], None  # until the account's owner passes it
    if row.get('error'):
        return ['нет ответа'], now + RECHECK_SECONDS
    reasons, times = [], []
    if _number(cooldown) and cooldown > now:
        reasons.append('ждёт сброса лимита')
        times.append(cooldown)
    for kind, window in (row.get('windows') or {}).items():
        week = isinstance(kind, str) and kind.startswith('seven_day')
        if not (week or kind == 'five_hour') or not isinstance(window, dict) or not _number(window.get('used')):
            continue
        reset = window['resets_at'] if _number(window.get('resets_at')) else None
        if reset is not None and reset <= now:
            continue  # the window has started over since the reading
        key = 'week_left_min' if week else 'window_left_min'
        own = rules.get('agy') if is_agy(account) and isinstance(rules.get('agy'), dict) else {}
        need = float(own[key] if _number(own.get(key)) else rules[key]) / size
        left = max(0.0, 100.0 - window['used'])
        if left < need:
            reasons.append(f"{'в неделе' if week else 'в окне 5 ч'} осталось {math.floor(left)} % (нужно {need:g} %)")
            times.append(reset if reset is not None else now + RECHECK_SECONDS)
    cap = plan.get('parallel')
    if _number(cap) and cap > 0 and at_work >= cap:
        reasons.append('занят другим роликом')
        times.append(free_at if _number(free_at) and free_at > now else None)
    if not reasons:
        return None
    return reasons, (None if None in times else max(times))


def _choose(settings, configured, state, readings, choice, at_work=None, waits=None, free_at=None):
    """The account with the most left; equal ones keep the old rotation order.

    With at_work (account → videos running on it) only an account that takes a new video by the owner's rules
    of 2026-11-12 is chosen, and None is returned when none does; choice then holds each refusal as text and
    waits the time to look at that account again.
    """
    names = [a['name'] for a in configured]
    cursor = state.get('last_account')
    start = (names.index(cursor) + 1) % len(names) if cursor in names else 0
    order = names[start:] + names[:start]
    strict = at_work is not None
    if len(order) == 1 and not strict:
        return order[0]
    if readings is None:
        with _limits(settings, write=False) as data:
            readings = dict(data)
    now = time.time()
    best, best_rank = (None if strict else order[0]), None
    for name in order:
        account = next(a for a in configured if a['name'] == name)
        if strict:
            verdict = refusal(settings, account, readings.get(name), now,
                              state['cooldowns'].get(name, 0), at_work.get(name, 0), (free_at or {}).get(name))
            if verdict:
                choice[name] = '; '.join(verdict[0])
                if waits is not None:
                    waits[name] = verdict[1]
                continue
        elif not _has_login(account):
            choice[name] = 'нет входа'
            continue
        value = 0.0 if state['cooldowns'].get(name, 0) > now else score(settings, readings.get(name), now)
        choice[name] = 'нет ответа' if value is None else round(value, 2)
        rank = -1.0 if value is None else value
        if best_rank is None or rank > best_rank:
            best, best_rank = name, rank
    return best


def _write_assignment(path, record):
    fd, temporary = tempfile.mkstemp(prefix='.assignment-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        _keep_owner(temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def assignment(settings, job, *, existing_account=None):
    """Persist exactly one assignment under the pool lock; quota never changes it.

    existing_account is used only to adopt an order that predates affinity, after
    checking which account ran it. New orders go to the account with the most
    left (see score); equal ones rotate. A lost credential does not reassign work.
    """
    configured = accounts(settings)
    if not configured:
        raise RuntimeError('Claude отключён: аккаунты удалены из проекта')
    names = [a['name'] for a in configured]
    root, path = _assignment_path(settings, job)
    readings = None
    if not existing_account and len(configured) > 1 and not path.exists():
        readings = limit_readings(settings, configured)  # outside the pool lock: a check may take a minute
    with _state(settings) as state:
        current = _read_assignment(path, root, names)
        if current:
            if not existing_account or current['account'] == existing_account:
                return current
            # The launcher's own choice (reserve) gives way to the owner's pin until the order's first Claude call.
            if not current.get('reserved') or (root / 'agent' / 'claude-usage.json').exists():
                raise RuntimeError('Нельзя заменить закреплённый аккаунт Claude')
        if existing_account and existing_account not in names:
            raise RuntimeError('Неизвестный аккаунт Claude')
        choice = {}
        name = existing_account or _choose(settings, configured, state, readings, choice)
        record = {'job': str(root), 'account': name, 'assigned_at': time.time()}
        if choice:
            record['choice'] = choice
        _write_assignment(path, record)
        state['last_account'] = name
        return record


def outlook(settings, job=None, running=None, timeout=90):
    """Which account takes a new video now by the rules, and why the others do not. Binds nothing."""
    configured = accounts(settings)
    running = running_units() if running is None else set(running)
    skip = str(order_root(job)) if job else None
    readings = limit_readings(settings, configured, timeout=timeout)
    repairs = repair_units()
    with _state(settings) as state:
        choice, waits, free = {}, {}, {}
        name = _choose(settings, configured, state, readings, choice, waits=waits, free_at=free,
                       at_work=videos_at_work(settings, running, skip=skip, free_at=free, repairs=repairs))
    known = [moment for moment in waits.values() if moment is not None]
    return {'account': name, 'wait': name is None, 'choice': choice,
            'retry_at': None if name else (min(known) if known else None)}


def reserve(settings, job, running=None, timeout=45):
    """The launcher's question before a video starts (tools/launcher.py → account_hold): bind the account that
    takes the video now, or say why none does and when to look again. An order that has its account keeps it."""
    configured = accounts(settings)
    if not configured:
        return {'account': None, 'wait': False, 'skip': 'Claude отключён'}
    names = [a['name'] for a in configured]
    root, path = _assignment_path(settings, job)
    with _state(settings) as state:
        current = _read_assignment(path, root, names)
    if current:
        return _kept(settings, configured, current, root, running)
    if take_rules(settings).get('enabled') is False:
        return {'account': None, 'wait': False, 'skip': 'правила выбора выключены'}
    running = running_units() if running is None else set(running)
    repairs = repair_units()                                          # outside the pool lock, like the readings
    readings = limit_readings(settings, configured, timeout=timeout)  # outside the pool lock
    with _state(settings) as state:
        current = _read_assignment(path, root, names)
        if not current:
            choice, waits, free = {}, {}, {}
            name = _choose(settings, configured, state, readings, choice, waits=waits, free_at=free,
                           at_work=videos_at_work(settings, running, skip=str(root), free_at=free, repairs=repairs))
            if name is None:
                known = [moment for moment in waits.values() if moment is not None]
                return {'account': None, 'wait': True, 'choice': choice, 'retry_at': min(known) if known else None}
            _write_assignment(path, {'job': str(root), 'account': name, 'assigned_at': time.time(),
                                     'reserved': True, 'choice': choice})
            state['last_account'] = name
            return {'account': name, 'wait': False, 'choice': choice}
    return _kept(settings, configured, current, root, running)


def _kept(settings, configured, current, root, running):
    """An order goes on with its own account, but not beside another running video on a Pro account (owner 2026-11-12:
    one video at a time on Pro). 2026-12-01: «Продолжить» of an order whose account another video took meanwhile waits
    in the queue for that video to end instead of sharing the 5-hour window with it. Only running orders count here:
    two failed orders of one account must not wait for each other."""
    name = current['account']
    answer = {'account': name, 'wait': False, 'kept': True}
    rules = take_rules(settings)
    account = next((a for a in configured if a['name'] == name), None)
    if rules.get('enabled') is False or account is None:
        return answer
    cap = _plan(rules, account).get('parallel')
    running = running_units() if running is None else set(running)
    at_work = videos_at_work(settings, running, skip=str(root), pending=False).get(name, 0)
    if _number(cap) and cap > 0 and at_work >= cap:
        return dict(answer, wait=True, choice={name: 'занят другим роликом'}, retry_at=None)
    return answer


def _fresh_studio(root, away, name):
    """The studio of a handed order starts its next step in a NEW session: no thread, and a tag with no logs of the old
    account (lite would otherwise pick a saved session of that tag up again, and claude_run would refuse it)."""
    path = root / 'broll' / 'studio-state.json'
    if path.is_symlink() or not path.is_file() or (root / 'broll' / 'studio-done.json').is_file():
        return
    st = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(st, dict):
        return
    handed = st.get('handed') if isinstance(st.get('handed'), list) else []
    handed.append({'from': away, 'to': name, 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    st.update(handed=handed, thread=None, tag=f'studio-handed{len(handed)}')
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(temporary, path)


def hand_away(settings, away, jobs, running=None, timeout=45):
    """Owner 2026-11-21, deleting an account in the panel: «пусть ролик переходит другому свободному аккаунту в новой
    сессии». Each order of `jobs` bound to `away` and not running goes to another account that takes a new video now
    by the owner's rules (refusal: window, week, a Pro account not busy). handed_from marks it: claude_run never resumes
    a session of `away` under the new account, and the studio starts its next step in a new session (_fresh_studio).
    No account free → the binding is released (kept as <key>.json.released-<time>) and the order, once queued, waits
    for a free account in the launcher (reserve). Orders bound to another account are left alone."""
    configured = accounts(settings)
    names = [a['name'] for a in configured] + [away]   # away may already be out of the pool
    others = [a for a in configured if a['name'] != away]
    running = running_units() if running is None else set(running)
    readings = limit_readings(settings, others, timeout=timeout) if others else {}   # outside the pool lock
    repairs = repair_units()
    out = {}
    with _state(settings) as state:
        for job in jobs:
            try:
                root, path = _assignment_path(settings, job)
                current = _read_assignment(path, root, names)
            except (OSError, ValueError, RuntimeError) as error:
                out[Path(job).name] = {'error': str(error)[:300]}
                continue
            if not current or current['account'] != away:
                out[root.name] = {'account': current['account'] if current else None, 'kept': True}
                continue
            if _unit(root.name) in running:
                out[root.name] = {'account': away, 'running': True}
                continue
            choice = {}
            free = {}
            name = _choose(settings, others, state, readings, choice, waits={}, free_at=free,
                           at_work=videos_at_work(settings, running, skip=str(root), free_at=free,
                                                  repairs=repairs)) if others else None
            now = time.time()
            if name:
                _write_assignment(path, {'job': str(root), 'account': name, 'assigned_at': now, 'handed_from': away,
                                         'handed_at': now, 'handed_reason': 'аккаунт удалён', 'choice': choice})
                running.add(_unit(root.name))   # the next order of this call sees the account busy with this one
                answer = {'account': name, 'handed_from': away, 'choice': choice}
            else:
                os.replace(path, path.with_name(f'{path.name}.released-{int(now)}'))
                answer = {'account': None, 'released': True, 'handed_from': away, 'choice': choice}
            try:
                _fresh_studio(root, away, name)
            except (OSError, ValueError) as error:
                answer['studio_error'] = str(error)[:300]   # the sessions guard still sends the studio to a new session
            out[root.name] = answer
    return out


def select(settings, job):
    """Return only this order's account, with that account's own quota deadline."""
    record = assignment(settings, job)
    account = next(a for a in accounts(settings) if a['name'] == record['account'])
    token = _token(account)
    if not token:
        raise RuntimeError('Закреплённый аккаунт Claude требует входа; автоматическая замена запрещена')
    _, limits = _services()
    try:
        readings = {a['name']: a for a in limits.snapshot()}
    except Exception:
        readings = {}

    with _state(settings) as state:
        now = time.time()
        row = readings.get(account['name'], {})
        windows = row.get('windows', []) if row.get('status') in {'ok', 'stale'} else []
        # Both exhausted windows must reset, not merely whichever resets first.
        reset = max([w.get('resets_at') or now + 300 for w in windows
                     if w.get('remaining_percent', 100) <= 0 and (w.get('resets_at') or now + 300) > now]
                    + [state['cooldowns'].get(account['name'], 0)])
        return (dict(account, retry_at=reset) if reset > now else account), token


def main(argv):
    """As factory, JSON to stdout: claude_accounts.py reserve <job dir> [--running unit,unit] — the launcher's call;
    claude_accounts.py outlook — who takes a new video now and why the others do not (binds nothing);
    claude_accounts.py hand_away <account> <job dir>… [--running unit,unit] — the panel's account removal
    (tools/claude_connect.py): its unfinished orders go to free accounts."""
    usage = ('usage: claude_accounts.py reserve <job dir> [--running unit,unit] | outlook | '
             'hand_away <account> <job dir>... [--running unit,unit]')
    if (not argv or argv[0] not in ('reserve', 'outlook', 'hand_away') or (argv[0] == 'reserve' and len(argv) < 2)
            or (argv[0] == 'hand_away' and len(argv) < 3)):
        raise SystemExit(usage)
    running = None
    if '--running' in argv:
        at = argv.index('--running')
        running = {name for name in argv[at + 1].split(',') if name}
        argv = argv[:at] + argv[at + 2:]
    engine = json.loads((Path(__file__).resolve().parent.parent / 'engine.json').read_text(encoding='utf-8'))
    settings = engine.get('claude') or {'version': '2.1.303', 'home': '/var/lib/video-factory/claude-own-broll'}
    if argv[0] == 'reserve':
        answer = reserve(settings, argv[1], running)
    elif argv[0] == 'hand_away':
        answer = hand_away(settings, argv[1], argv[2:], running)
    else:
        answer = outlook(settings, running=running)
    print(json.dumps(answer, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1:])
