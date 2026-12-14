#!/usr/bin/env python3
"""Owner 2026-11-25: «если закреплённый аккаунт клода не отвечает или у него там ошибка (слёт, вериф, кончилась подписка
и т. д.) пусть ролик продолжается в новой сессии на другом аккаунте».

Every few minutes (account-failover.timer, root):
  1. orders the panel shows as failed («Нужна помощь»), with a Claude account bound to them;
  2. the bound account is asked once (a short request, as the limit check does — as factory): verification, a lost
     sign-in, no answer (token revoked, subscription over, a dead proxy) — while the Anthropic API itself is reachable
     from this machine — means the account broke; an account that answers means the order failed for another reason,
     and it is left for the owner as before;
  3. a broken account's order goes to another account by the owner's rules (claude_accounts.hand_away: window, week,
     a Pro account not busy; none free → the binding is released and the order waits in the queue for one), and
     «Продолжить» is pressed for it: the work goes on in NEW sessions (claude_run never resumes a session of another
     account, it starts a new one, FOREIGN_NOTE).
Each failure of an order is looked at once; an order moves at most MAX_MOVES times. state: STATE; journal: LOG.
DRY=1 — only says what it would do (asks the accounts, moves nothing). Off: settings.json → "enabled": false.

  account_failover.py            the root pass (the timer)
  account_failover.py check JOB  as factory: is the account of JOB broken (JSON)
  account_failover.py move JOB   as factory: check, and when broken hand JOB to another account (JSON)
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

HOME = Path('/var/lib/video-factory/account-failover')
STATE = HOME / 'state.json'
SETTINGS = HOME / 'settings.json'
LOG = HOME / 'failover.log'
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
MAX_MOVES = 2
RECENT_DAYS = 4
DRY = os.environ.get('DRY') == '1'
WHY = {'verification_required': 'требует верификацию', 'needs_login': 'слетел вход',
       'check_failed': 'не отвечает (вход, подписка или прокси)', 'removed': 'убран из цеха'}


def now():
    return time.strftime('%d.%m %H:%M:%S UTC', time.gmtime())


# ---------------- as factory ----------------

def _settings():
    engine = json.loads((TOOLS.parent / 'engine.json').read_text(encoding='utf-8'))
    return engine.get('claude') or {}


def _api_reachable():
    """Anthropic's API answers this machine at all (any HTTP status) — then a silent account is the account's fault."""
    try:
        urllib.request.urlopen(urllib.request.Request('https://api.anthropic.com/', method='GET'), timeout=20)
        return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError):
        return False


def check(job):
    import claude_accounts as A
    settings = _settings()
    configured = A.accounts(settings)
    names = [a['name'] for a in configured]
    root, path = A._assignment_path(settings, job)
    if not path.exists():
        return {'job': str(root), 'account': None, 'broken': False, 'why': 'аккаунт не закреплён'}
    data = json.loads(path.read_text())
    name = data.get('account')
    if name not in names:
        return {'job': str(root), 'account': name, 'broken': True, 'error': 'removed', 'why': WHY['removed']}
    account = next(a for a in configured if a['name'] == name)
    row = A.limit_readings(settings, [account], check=True, force=True).get(name) or {}
    error = row.get('error')
    if not error:
        return {'job': str(root), 'account': name, 'broken': False, 'why': 'аккаунт отвечает'}
    if error == 'check_failed' and not _api_reachable():
        return {'job': str(root), 'account': name, 'broken': False, 'why': 'нет связи с Anthropic у всего цеха'}
    return {'job': str(root), 'account': name, 'broken': True, 'error': error, 'why': WHY.get(error, error)}


def move(job):
    import claude_accounts as A
    found = check(job)
    if not found['broken']:
        return found
    handed = A.hand_away(_settings(), found['account'], [job])
    found['handed'] = next(iter(handed.values()), {})
    return found


# ---------------- as root ----------------

def as_factory(*args):
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', '/usr/bin/python3', '-B', str(Path(__file__).resolve()),
                        *args], capture_output=True, text=True, timeout=600,
                       env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory', 'LANG': 'C.UTF-8'})
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError((p.stderr or p.stdout or '').strip()[-400:] or f'exit {p.returncode}')


STORE = r'''
import json, sys, time
from pathlib import Path
from controlroom.own_broll.store import OwnBrollStore
st, out = OwnBrollStore(), []
for name in sys.argv[1:]:
    d = Path('/srv/video-factory/projects/own-broll-mode/jobs') / name
    try:
        o = st.summary(d)
    except Exception:
        continue
    if o.get('state') == 'failed' and not o.get('trashed'):
        out.append(name)
print(json.dumps(out))
'''


def failed_orders():
    """The panel's own reading (own_broll store): failed and not in the trash; recent net orders only."""
    edge = time.time() - RECENT_DAYS * 86400
    names = [d.name for d in JOBS.iterdir() if d.name.startswith('net-') and (d / 'log.jsonl').is_file()
             and (d / 'log.jsonl').stat().st_mtime > edge]
    if not names:
        return []
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', '/opt/video-factory/venv/bin/python', '-c', STORE,
                        *names], capture_output=True, text=True, timeout=300,
                       env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory', 'LANG': 'C.UTF-8',
                            'PYTHONPATH': '/opt/video-factory/app'})
    return json.loads(p.stdout.strip().splitlines()[-1])


def failure_mark(d):
    """The last «failed» line of the order: one failure is looked at once."""
    last = ''
    with open(d / 'log.jsonl', encoding='utf-8', errors='replace') as stream:
        for line in stream:
            if '"failed"' in line and '"stage"' in line:
                last = line.strip()
    return last[:400]


def load(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def say(text):
    line = f'{now()} {text}'
    print(line)
    if not DRY:
        with open(LOG, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def event(d, **fields):
    if DRY:
        return
    line = json.dumps({'at': time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()), 'step': 'account-failover', **fields},
                      ensure_ascii=False)
    with open(d / 'log.jsonl', 'a', encoding='utf-8') as stream:
        stream.write(line + '\n')


BUILD_CACHE = Path('/srv/video-factory/studio-graphics/node_modules/.cache')


def build_cache_owner():
    """25.11: сборка, запущенная от root, оставляет кэш webpack за root, и предпросмотр цеха падает с EACCES
    (Алиса 27.11). Раз в проход (root) кэш возвращается factory, отодвинутые предпросмотром копии убираются."""
    if not BUILD_CACHE.is_dir():
        return
    try:
        foreign = subprocess.run(['find', str(BUILD_CACHE), '!', '-user', 'factory', '-print', '-quit'],
                                 capture_output=True, text=True, timeout=120).stdout.strip()
        if foreign:
            subprocess.run(['chown', '-R', 'factory:factory', str(BUILD_CACHE)], timeout=300, check=False)
            say(f'кэш сборки снова у factory (был чужой файл: {foreign})')
        for stale in BUILD_CACHE.glob('webpack-stale-*'):
            if time.time() - stale.stat().st_mtime > 600:
                shutil.rmtree(stale, ignore_errors=True)
    except Exception as error:  # noqa: BLE001
        say(f'кэш сборки: {error}')


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    if not DRY:
        build_cache_owner()
    if load(SETTINGS, {}).get('enabled') is False:
        return
    import launcher
    state = load(STATE, {})
    for slug in failed_orders():
        d = JOBS / slug
        mark = failure_mark(d)
        seen = state.get(slug) or {}
        if seen.get('mark') == mark:
            continue   # this failure was looked at already
        if launcher.active(slug):
            continue
        moves = int(seen.get('moves') or 0)
        try:
            found = as_factory('check', str(d))
        except Exception as error:   # noqa: BLE001 — one order never stops the pass
            say(f'{slug}: проверка аккаунта не вышла: {error}')
            continue
        if not found.get('broken'):
            say(f'{slug}: аккаунт {found.get("account")} — {found.get("why")}; заказ остаётся владельцу')
            state[slug] = {**seen, 'mark': mark, 'checked_at': time.time(), 'verdict': found.get('why')}
            continue
        if moves >= MAX_MOVES:
            say(f'{slug}: аккаунт {found["account"]} {found["why"]}, но заказ уже переезжал {moves} раза — ждёт владельца')
            state[slug] = {**seen, 'mark': mark, 'checked_at': time.time(), 'verdict': 'предел переездов'}
            continue
        if DRY:
            say(f'DRY {slug}: аккаунт {found["account"]} {found["why"]} → перевёл бы на другой и нажал бы «Продолжить»')
            continue
        try:
            moved = as_factory('move', str(d))
        except Exception as error:   # noqa: BLE001
            say(f'{slug}: перевод не вышел: {error}')
            continue
        handed = moved.get('handed') or {}
        if not moved.get('broken') or not (handed.get('account') or handed.get('released')):
            say(f'{slug}: перевод не сделан: {json.dumps(moved, ensure_ascii=False)[:400]}')
            state[slug] = {**seen, 'mark': mark, 'checked_at': time.time(), 'verdict': 'перевод не сделан'}
            continue
        to = handed.get('account') or 'первый свободный (ждёт в очереди)'
        event(d, account_from=found['account'], account_to=handed.get('account'), why=found['why'])
        message = (f'Аккаунт Claude {found["account"]} {found["why"]}: заказ переведён на аккаунт {to} и продолжается в '
                   'новой сессии (сторож аккаунтов цеха). Продолжи заказ с того места, где он остановился, по файлам заказа: '
                   'сделанное не переделывай, платные операции не повторяй.')
        try:
            result = launcher.resume_order(slug, message)
        except Exception as error:   # noqa: BLE001
            say(f'{slug}: переведён на {to}, но «Продолжить» не нажалось: {error}')
            state[slug] = {**seen, 'mark': mark, 'moves': moves + 1, 'checked_at': time.time(), 'verdict': 'не продолжен'}
            continue
        say(f'{slug}: аккаунт {found["account"]} {found["why"]} → {to}; «Продолжить»: '
            f'{"очередь" if result.get("queued") else "запущен"}')
        state[slug] = {**seen, 'mark': mark, 'moves': moves + 1, 'checked_at': time.time(),
                       'verdict': f'{found["account"]} → {to}'}
    if not DRY:
        tmp = STATE.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, STATE)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] in ('check', 'move'):
        print(json.dumps((check if sys.argv[1] == 'check' else move)(sys.argv[2]), ensure_ascii=False))
    else:
        main()
