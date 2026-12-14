"""Claude Code for the own B-roll mode (owner 2026-10-19: «добавь кнопку, где будет выбор через что делать — GPT,
Claude в двух вариантах, посильнее и полегче»). An order's job.json → engine_profile picks the agents' engine:
'gpt' (engine.json as before), 'claude-strong' or 'claude-light' (PROFILES below, per agent role).

The mode has pinned Claude Code (/opt/video-factory-own-broll-claude/<version>) and three approved sign-ins
(engine.json pool_accounts). Accounts rotate between orders only. Every role and working copy of an order
keeps its account, waiting for its quota reset and then resuming the same session. Every run is fenced like Codex: no built-in
tools (no shell, files, sub-agents; web search and fetch only where Codex had web search), no settings files,
skills or Chrome; only the mode's MCP servers, pre-approved. The token never reaches the MCP servers (env -u).
The summary has the shape of codex_run.summarize, so the callers keep their logic. Stdlib only (+ Pillow if present).
"""
import base64
import fcntl
import io
import json
import math
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import codex_run
import claude_accounts
import claude_usage
import claude_window

PROFILES = {
    # Preset builders start at medium; lite.py keeps custom/3D work and measured fixes at high.
    # owner 2026-10-19 («самая оптимальная/минимальная модель и уровень рассуждений под каждого агента»): Opus only where
    # the picture and the meaning are decided (director, builders, crab, scriptwriter); mechanical roles on Sonnet.
    'claude-strong': {
        'scriptwriter': ('claude-opus-5-5', 'high'), 'critic': ('claude-sonnet-5-5', 'high'),
        'scout': ('claude-sonnet-5-5', 'medium'), 'sources': ('claude-sonnet-5-5', 'medium'),
        'director': ('claude-opus-5-5', 'xhigh'), 'builder': ('claude-opus-5-5', 'medium'),
        'crab': ('claude-opus-5-5', 'high'), 'cover': ('claude-sonnet-5-5', 'medium'),
        'producer': ('claude-opus-5-5', 'high')},
    'claude-light': {
        'scriptwriter': ('claude-opus-5-5', 'medium'), 'critic': ('claude-sonnet-5-5', 'medium'),
        'scout': ('claude-sonnet-5-5', 'low'), 'sources': ('claude-sonnet-5-5', 'medium'),
        'director': ('claude-opus-5-5', 'high'), 'builder': ('claude-sonnet-5-5', 'medium'),
        'crab': ('claude-sonnet-5-5', 'high'), 'cover': ('claude-sonnet-5-5', 'low'),
        'producer': ('claude-sonnet-5-5', 'high')},
    # owner 2026-10-30: «подключить клод чисто на режиссерскую роль агента так как он лучше справляется с задачей чем гпт»:
    # the director alone; the script, scout, builders, crab, cover and critics stay on GPT
    'director-claude': {'director': ('claude-opus-5-5', 'high')},
    # owner 2026-11-01: places of the presenter and the whole B-roll by the skill audio-to-broll (tools/skill_broll.py)
    # owner 2026-11-23 («у нас же сценарист должен быть клод на базе студии»): the texts of the skill + heroine mode were
    # written by GPT-6 astra (this profile had no scriptwriter → engine.json); the scriptwriter on Opus as in studio-claude
    'skill-claude': {'scriptwriter': ('claude-opus-5-5', 'high'), 'director': ('claude-opus-5-5', 'high'),
                     'skill': ('claude-opus-5-5', 'high'),
                     # owner 2026-12-03 (levels per agent): the scout goes to the account too — on Antigravity it is
                     # Gemini 4 Neon medium (it was GPT-6.1 Sol xhigh, ~70 % of the GPT week)
                     'scout': ('claude-opus-5-5', 'medium')},
    # owner 2026-11-14: the graphics of the studio (tools/studio_graphics.py): the session, the storyboard critic, the reviewer
    # owner 2026-11-17 («Да, ставь» after the trial): the scriptwriter on Opus too; the critic stays GPT (another model)
    'studio-claude': {'scriptwriter': ('claude-opus-5-5', 'high'), 'studio': ('claude-opus-5-5', 'high'), 'studio-storyboard': ('claude-opus-5-5', 'high'),
                      'studio-review': ('claude-opus-5-5', 'high')},
}
LABELS = {'gpt': 'GPT (как сейчас)', 'claude-strong': 'Claude — посильнее', 'claude-light': 'Claude — полегче',
          'director-claude': 'Claude — только режиссёр',
          'skill-claude': 'Claude — графика по скилу', 'studio-claude': 'Claude — графика студии'}
DEFAULT_PROFILE = 'gpt'
MCP_TOOL_TIMEOUT_MS = 3_700_000
# The API takes up to 5 MB per image and 32 MB per request: the director gets dozens of sheets in one message.
IMAGE_MAX_BYTES, IMAGE_MAX_SIDE = 900_000, 2000
LIMIT_TEXT = re.compile(r"hit your (?:\w+[ -])*limit|usage limit|weekly limit|session limit|limit (?:will )?reset|"
                        r"limit · resets", re.I)
PERMANENT_TEXT = re.compile(r'\b40[0134]\b|invalid[ _](api[ _]key|model)|authentication|unauthorized|not logged in|'
                            r'unrecognized_model|credit balance|prompt is too long', re.I)
# owner 2026-12-06 («Да, всё»): «Eligibility check failed: Get …/userinfo: EOF» of agy when the VPN dropped for
# seconds ended the scriptwriter in 7 s with no retry; a Go «EOF» is a broken connection — wait online and retry
TRANSIENT_TEXT = re.compile(r'overloaded|\b(?:408|429|500|502|503|504|529)\b|timed? ?out|connection|network|'
                            r'temporarily unavailable|api_error|server error|ECONNRESET|socket|\bEOF\b', re.I)
RESET = re.compile(r'resets?\s+(?:at\s+)?(?:(?P<mon>[A-Z][a-z]{2})\w*\s+(?P<day>\d{1,2}),?\s+)?'
                   r'(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)\s*\((?P<tz>UTC)\)', re.I)
MONTHS = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov',
                                      'dec'), 1)}
# Only tools/studio_graphics.py sets this variable (claude_extra → env, the author's role): seconds of waiting for the
# account's limit after which the session is replaced by a new one instead of being resumed. Not set = always resume,
# as every other agent of the factory does. Trial 2026-11-16: the prompt cache lives an hour, the wait was 3 h 43 min,
# and the first request of the resumed session wrote 478 597 tokens of its memory to the cache again — 26 % of a Pro
# window by one request, then ~1 % a turn; a new session that reads the order's files starts at a tenth of that.
FRESH_AFTER = 'CLAUDE_RUNTIME_FRESH_AFTER_WAIT'
FRESH_NOTE = ('Это новая сессия вместо прежней: та остановилась на лимите аккаунта и ждала его дольше, чем живёт её кэш, — '
              'продолжать её дороже. Памяти прежней сессии у тебя нет. Прочитай журнал и файлы заказа, найди, что уже '
              'сделано, и продолжи задание с первого несделанного, не переделывая готовое. Задание прежней сессии:\n')


# ---------- which engine runs an agent ----------

def profile(d):
    """The order's engine profile (job.json → engine_profile; orders made before 2026-10-19 run on GPT)."""
    try:
        value = json.loads((Path(d) / 'job.json').read_text(encoding='utf-8')).get('engine_profile')
    except (OSError, ValueError, AttributeError):
        value = None
    if value in (None, DEFAULT_PROFILE):   # engine.json → default_profile: the factory-wide switch, nothing set = GPT
        value = codex_run.engine().get('default_profile') or DEFAULT_PROFILE
    return value if value in LABELS else DEFAULT_PROFILE


def pick(d, role):
    """{'engine': 'claude', 'model', 'effort'} for a Claude order's role, None for GPT (engine.json decides)."""
    off = codex_run.gpt_off()   # owner 2026-12-03 «Всё, без запасного GPT»: every role goes to the account (Neon)
    if codex_run.override(d) and not off:   # 2026-11-17: the order runs on one GPT model end to end (codex_run.override)
        return None
    table = PROFILES.get(profile(d)) or {}
    choice = table.get(role) or table.get('builder')
    if not choice and off:
        choice = ('claude-opus-5-5', 'high')   # on Antigravity: gemini-4-neon-high
    if not choice:
        return None
    model, effort = choice
    return {'engine': 'claude', 'model': model, 'effort': effort, 'profile': profile(d)}


def role_of(tag):
    """lite.py agent tags → roles: director, director-fix2, b-…-fix1, crab, cover-1-fix, scout, sources."""
    for role in ('director', 'skill', 'scout', 'sources', 'crab', 'cover', 'studio-storyboard', 'studio-review', 'studio'):
        if tag == role or tag.startswith(role + '-'):
            return role
    return 'builder'


# ---------- the command line ----------

def settings():
    return codex_run.engine().get('claude') or {'version': '2.1.303', 'home': '/var/lib/video-factory/claude-own-broll'}


def claude_bin():
    return Path('/opt/video-factory-own-broll-claude') / settings()['version'] / 'node_modules' / '.bin' / 'claude'


def home():
    return Path(settings()['home'])


def signed_in():
    return claude_accounts.signed_in(settings())


def token(job):
    return claude_accounts.select(settings(), job)[1]


# ---------- owner 2026-11-19: each account works with its own settings folder ----------
# Until 2026-11-19 every account of the factory worked with one shared CLAUDE_CONFIG_DIR (home()/config): one userID
# and machineID for all accounts, and every account's sessions side by side — that is how a session could be resumed
# under another account. Each account has always had its own <home>/config (its sign-in, claude_connect and the limit
# checks of claude_accounts._probe use it, with its own userID); since 2026-11-19 the work goes there too.
OWN_CONFIG = 'claude-config.json'


def _accounts_seen(root):
    """Accounts that already ran Claude for this order (runtime_account events in its agents' logs)."""
    seen = set()
    for log in (Path(root) / 'agent').glob('**/*.jsonl'):
        try:
            with open(log, 'rb') as stream:
                for line in stream:
                    if b'"runtime_account"' not in line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get('type') == 'runtime_account' and isinstance(event.get('account'), str):
                        seen.add(event['account'])
        except OSError:
            continue
    return seen


def config_dir(root, account):
    """CLAUDE_CONFIG_DIR of a call. An order that already ran Claude in the shared folder keeps it for the accounts
    that ran there — their sessions are there; that list is written once, at the order's first call with this code, in
    <order>/agent/claude-config.json. Every other account of such an order (the second part handed to another account)
    and every new order use the account's own <home>/config. engine.json → claude.own_config_dir: false returns the
    shared folder for everyone. If the order's list cannot be read or written, the shared folder, as before."""
    shared = home() / 'config'
    if settings().get('own_config_dir') is False:
        return shared
    try:
        path = Path(root) / 'agent' / OWN_CONFIG
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix('.lock'), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                data = json.loads(path.read_text())
            except (OSError, ValueError):
                data = None
            if not isinstance(data, dict) or not isinstance(data.get('shared'), list):
                data = {'shared': sorted(_accounts_seen(root)), 'at': time.time()}
                temporary = path.with_name(f'.{path.name}.{os.getpid()}')
                temporary.write_text(json.dumps(data))
                os.replace(temporary, path)
        if account['name'] in data['shared']:
            return shared
        own = Path(account['home']) / 'config'
        own.mkdir(mode=0o700, parents=True, exist_ok=True)
        return own
    except OSError:
        return shared


def env(job):
    if settings().get('enabled') is False:
        raise RuntimeError('Claude отключён: аккаунты удалены из проекта')
    out = {k: v for k, v in codex_run.env().items() if k != 'CODEX_HOME'}
    root = claude_accounts.order_root(job)
    binding = claude_window.environment(settings(), root)
    if binding:
        account, access, root = binding
        out['CLAUDE_RUNTIME_WINDOW_JOB'] = str(root)
    else:
        out.pop('CLAUDE_RUNTIME_WINDOW_JOB', None)
        account, access = claude_accounts.select(settings(), root)
    out.pop('CLAUDE_RUNTIME_RETRY_AT', None)
    out.update(CLAUDE_CONFIG_DIR=str(config_dir(root, account)), CLAUDE_CODE_OAUTH_TOKEN=access,
               CLAUDE_RUNTIME_ACCOUNT=account['name'], CLAUDE_RUNTIME_JOB=str(root), DISABLE_AUTOUPDATER='1',
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1', DISABLE_TELEMETRY='1', DISABLE_ERROR_REPORTING='1',
               MCP_TIMEOUT='60000', MCP_TOOL_TIMEOUT=str(MCP_TOOL_TIMEOUT_MS), MAX_MCP_OUTPUT_TOKENS='100000')
    for key in claude_accounts.PROXY_KEYS:   # never inherit a proxy of the shell or of another account
        out.pop(key, None)
    out.update(claude_accounts.proxy_env(account))   # owner 2026-11-17: each account through its own proxy
    if claude_accounts.is_agy(account):   # 2026-12-02: an Antigravity account runs agy (tools/agy_run.py)
        out = claude_accounts._agy().env(out, account)
    if account.get('retry_at'):
        out['CLAUDE_RUNTIME_RETRY_AT'] = str(account['retry_at'])
    return out


def _event(stream, event):
    stream.write((json.dumps(event, ensure_ascii=False) + '\n').encode('utf-8'))
    stream.flush()


def _model_label(command, run_env):
    """The model of a call for the ledger: an agy call names its own model (tools/agy_run.py)."""
    model = command[command.index('--model') + 1]
    if (run_env or {}).get('CLAUDE_RUNTIME_BACKEND') == 'agy':
        return 'agy:' + (claude_accounts._agy().model_of(model) or 'default')
    return model


def _execute_tracked(command, *, runner=None, sleep=None, **kwargs):
    began = time.monotonic()
    stream = kwargs.get('stdout')
    offset = stream.tell() if stream is not None else 0
    try:
        return _run(command, runner=runner, sleep=sleep, **kwargs)
    finally:
        # Record once per log slice, including legacy jobs and nested review subprocesses.
        # Accounting errors are visible diagnostics and never discard a completed creative result.
        if stream is not None and isinstance(getattr(stream, 'name', None), (str, Path)):
            try:
                stream.flush()
                summary = summarize(codex_run.read_events(stream.name, offset))
                run_env = kwargs['env']
                if summary['turns'] or summary['tool_calls']:
                    ledger = claude_usage.write_call(claude_accounts.order_root(run_env['CLAUDE_RUNTIME_JOB']), summary,
                        account=run_env['CLAUDE_RUNTIME_ACCOUNT'],
                        model=_model_label(command, run_env), effort=command[command.index('--effort') + 1],
                        seconds=time.monotonic() - began, log=stream.name, offset=offset, resumed='--resume' in command)
                    call = ledger['calls'][f'{Path(stream.name).resolve()}:{offset}']
                    _event(stream, {'type': 'usage_accounting', **{k: call[k] for k in (
                        'auxiliary_tokens', 'model_usage_delta', 'usage_notes')}})
            except Exception as error:  # telemetry must not discard a completed creative result
                _event(stream, {'type': 'usage_accounting_error', 'error_type': type(error).__name__})
            if (kwargs.get('env') or {}).get('CLAUDE_RUNTIME_WINDOW_JOB'):
                summary = summarize(codex_run.read_events(stream.name, offset))
                state = claude_window.record(settings(), kwargs['env'], summary,
                    model=_model_label(command, kwargs['env']), effort=command[command.index('--effort') + 1],
                    seconds=time.monotonic() - began, log=stream.name)
                _event(stream, {'type': 'window_budget', 'account': state['account'],
                    'reserve_reached': state.get('reserve_reached', False), 'deadline': state['deadline']})


def run(command, *, runner=None, sleep=None, **kwargs):
    run_env = kwargs.get('env') or {}
    if not run_env.get('CLAUDE_RUNTIME_WINDOW_JOB'):
        return _execute_tracked(command, runner=runner, sleep=sleep, **kwargs)
    try:
        with claude_window.slot(settings(), run_env):
            return _execute_tracked(command, runner=runner, sleep=sleep, **kwargs)
    except claude_window.WindowError as error:
        _event(kwargs['stdout'], {'type': 'single_window_stop', 'reason': str(error)})
        _event(kwargs['stdout'], {'type': 'result', 'is_error': True, 'subtype': 'error_during_execution',
                                 'runtime_synthetic': True, 'result': str(error)})
        return subprocess.CompletedProcess(command, 1)


def fresh_after(run_env):
    """Seconds of waiting for the limit after which the session is not resumed; 0 — always resume (FRESH_AFTER not set)."""
    try:
        value = float((run_env or {}).get(FRESH_AFTER) or 0)
    except (TypeError, ValueError):
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0


def fresh_input(original):
    """The first message of the session that replaces one stopped by the limit: FRESH_NOTE + the text of the original
    task. None (the session is resumed as before) when the task is not plain text — images would be lost."""
    try:
        content = json.loads(original.decode('utf-8'))['message']['content']
        if any(block.get('type') != 'text' for block in content):
            return None
        text = ''.join(str(block.get('text') or '') for block in content)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return stdin(FRESH_NOTE + text) if text.strip() else None


FOREIGN_NOTE = ('Это новая сессия на другом аккаунте Claude: прежний аккаунт заказа перестал работать, его сессия здесь '
                'недоступна, памяти о ней у тебя нет. Прочитай журнал и файлы заказа, найди, что уже сделано, и продолжи '
                'задание с первого несделанного, не переделывая готовое; выполненные платные операции не повторяй. '
                'Задание:\n')


def foreign_input(original):
    """The first message of the new session that replaces a session of another account: FOREIGN_NOTE + the same
    message (its text and images)."""
    try:
        data = json.loads(original.decode('utf-8'))
        content = data['message']['content']
        if not isinstance(content, list):
            content = [{'type': 'text', 'text': str(content)}]
        data['message']['content'] = [{'type': 'text', 'text': FOREIGN_NOTE}] + list(content)
        return (json.dumps(data, ensure_ascii=False) + '\n').encode('utf-8')
    except (ValueError, KeyError, TypeError, AttributeError):
        return stdin(FOREIGN_NOTE + 'продолжи задание заказа по его файлам.')


# ---------- owner 2026-11-19: a session never goes on under another account ----------
# Both verifications (14.11 «коллега 6», 16.11 «11») came right after a session was resumed with another account's
# token. Since 2026-11-19 a studio order may hand its second part to another account (studio_graphics.hand_over):
# that part starts in NEW sessions, and this registry (<order>/agent/claude-sessions.json: session → the account it
# ran on) refuses resuming any session under an account other than its own. After a hand-over a session missing from
# the registry (part 1 run by older code) counts as the first account's.
SESSIONS = 'claude-sessions.json'


def _sessions_path(job):
    return claude_accounts.order_root(job) / 'agent' / SESSIONS


def session_accounts(job):
    try:
        data = json.loads(_sessions_path(job).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def remember_sessions(job, account, events):
    """Write down the account of every session seen in these events (first account wins, never overwritten)."""
    ids = {str(e['session_id']) for e in events if isinstance(e, dict) and e.get('session_id')}
    if not ids:
        return
    path = _sessions_path(job)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix('.lock'), 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = session_accounts(job)
        fresh = {i: account for i in ids if i not in data}
        if not fresh:
            return
        data.update(fresh)
        temporary = path.with_name(f'.{path.name}.{os.getpid()}')
        temporary.write_text(json.dumps(data))
        os.replace(temporary, path)


def foreign_session(job, account, session):
    """Why `session` may not be resumed under `account`; None when it may."""
    owner = session_accounts(job).get(session)
    if owner:
        return None if owner == account else f'сессия начата на аккаунте {owner}'
    try:
        record = claude_accounts.assignment(settings(), job)
    except Exception:  # noqa: BLE001 — the account check right before this one has just read it
        record = {}
    if record.get('handed_from'):
        return f'заказ передан с аккаунта {record["handed_from"]}, а за {account} эта сессия не записана'
    return None


def _run(command, *, runner=None, sleep=None, **kwargs):
    """Keep the existing permanent account binding; new single-window orders never roll over silently."""
    runner = runner or subprocess.run
    sleep = sleep or time.sleep
    command = list(command)
    original_input = kwargs['input']
    current_env = dict(kwargs['env'])
    job, account = current_env['CLAUDE_RUNTIME_JOB'], current_env['CLAUDE_RUNTIME_ACCOUNT']
    if claude_accounts.is_agy({'name': account}) and runner is subprocess.run:
        runner = claude_accounts._agy().execute   # 2026-12-02: the same claude command, run by agy
    if claude_accounts.assignment(settings(), job)['account'] != account:
        raise RuntimeError('Аккаунт запуска не соответствует закреплению заказа Claude')
    output, errors = kwargs['stdout'], kwargs['stderr']
    session = command[command.index('--resume') + 1] if '--resume' in command else None
    if session:
        why = foreign_session(job, account, session)
        if why:   # owner 2026-11-19: never go on with a session under another account — a new session instead
            # owner 2026-11-25 («пусть ролик продолжается в новой сессии на другом аккаунте»): the order moved to this
            # account (its own one broke, tools/account_failover.py): the same task goes on in a NEW session here, the
            # old session is never resumed under this account
            at = command.index('--resume')
            del command[at:at + 2]
            kwargs['input'] = original_input = foreign_input(original_input)
            _event(kwargs['stdout'], {'type': 'fresh_session', 'reason': 'other_account', 'why': why, 'account': account,
                                      'dropped_session': session, 'at': time.time()})
            session = None
    timeout = kwargs.get('timeout', 3600)
    remaining = timeout
    while True:
        retry_at = float(current_env.get('CLAUDE_RUNTIME_RETRY_AT', 0))
        if retry_at > time.time():
            if current_env.get('CLAUDE_RUNTIME_WINDOW_JOB'):
                reason = 'Квота закреплённого аккаунта ещё не восстановилась; окно ролика не подтверждено'
                _event(output, {'type': 'single_window_stop', 'reason': reason})
                _event(output, {'type': 'result', 'is_error': True, 'subtype': 'error_during_execution',
                                'runtime_synthetic': True, 'result': reason})
                return subprocess.CompletedProcess(command, 1)
            # the studio's author only (FRESH_AFTER): after a wait longer than the cache lives, a new session with the
            # original task replaces the one that would be resumed — the same account, the same order
            limit = fresh_after(kwargs['env'])
            if limit and retry_at - time.time() > limit and '--resume' in command and '--json-schema' not in command:
                replacement = fresh_input(original_input)
                if replacement:
                    at = command.index('--resume')
                    dropped = command[at + 1]
                    del command[at:at + 2]
                    kwargs['input'], session = replacement, None
                    _event(output, {'type': 'fresh_session', 'reason': 'limit_wait', 'account': account,
                                    'wait': round(retry_at - time.time()), 'dropped_session': dropped, 'at': time.time()})
            _event(output, {'type': 'account_wait', 'account': account, 'retry_at': retry_at,
                            'session_id': session, 'at': time.time()})
            while retry_at > time.time():
                sleep(min(60, max(0, retry_at - time.time())))
            refreshed = env(job)
            if refreshed['CLAUDE_RUNTIME_ACCOUNT'] != account:
                raise RuntimeError('Закреплённый аккаунт Claude изменился; продолжение остановлено')
            # the variables an agent was started with (tools/skill_broll.py) outlive the wait for the limit
            current_env = {**{k: v for k, v in kwargs['env'].items() if k.startswith(('BROLL_', 'BASH_'))}, **refreshed}
            continue
        _event(output, {'type': 'runtime_account', 'account': account, 'at': time.time()})
        output.flush()
        errors.flush()
        start, error_start = output.tell(), errors.tell()
        call = dict(kwargs, env=current_env)
        if remaining is not None:
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            call['timeout'] = remaining
        began = time.monotonic()
        completed = runner(command, **call)
        if remaining is not None:
            remaining -= time.monotonic() - began
        output.flush()
        errors.flush()
        events = codex_run.read_events(output.name, start)
        try:
            claude_accounts.observe(settings(), account, events)
        except Exception:
            pass  # limit readings never stop the work
        try:
            remember_sessions(job, account, events)
        except Exception:
            pass  # the registry never stops the work
        summary = summarize(events)
        with open(errors.name, 'rb') as stream:
            stream.seek(max(error_start, Path(errors.name).stat().st_size - 4000))
            stderr = stream.read().decode('utf-8', errors='replace')
        if failure_kind(summary, completed.returncode, stderr) != 'limit':
            return completed
        if current_env.get('CLAUDE_RUNTIME_WINDOW_JOB'):
            _event(output, {'type': 'single_window_stop',
                'reason': 'Квота одного аккаунта исчерпана; переход на другой аккаунт или следующее окно отключён'})
            return completed
        session = summary['thread_id'] or session
        wait = limit_wait_seconds(summary)
        claude_accounts.mark_limited(settings(), account, wait)
        current_env['CLAUDE_RUNTIME_RETRY_AT'] = str(time.time() + wait)
        if session:
            if '--resume' in command:
                command[command.index('--resume') + 1] = session
            else:
                command += ['--resume', session]
            kwargs['input'] = stdin('Лимит закреплённого аккаунта восстановлен. '
                'Продолжи то же задание с сохранённого места и закончи его. Учитывай предыдущие результаты '
                'инструментов и файлы заказа; уже выполненные платные операции повторять нельзя.')
        else:
            # A refusal before any session/tool call is safe to retry with the original request.
            if summary['tool_calls']:
                return completed
            kwargs['input'] = original_input


def mcp_server(script, *args):
    """A stdio MCP server started without the sign-in token in its environment."""
    return {'type': 'stdio', 'command': '/usr/bin/env',
            'args': ['-u', 'CLAUDE_CODE_OAUTH_TOKEN', '/usr/bin/python3', str(script), *map(str, args)]}


def obr_server(slug, role='producer'):
    return mcp_server(codex_run.CODE / 'tools' / 'agent_tools.py', '--slug', slug, '--role', role)


def command(cfg, cwd, servers=None, web=False, schema=None, resume=None):
    """`claude -p` with stream-json in and out. cwd's AGENTS.md (what Codex reads by itself) joins the system prompt."""
    servers = servers or {}
    tools = list(cfg.get('tools') or (['WebSearch', 'WebFetch'] if web else []))
    args = [str(claude_bin()), '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose',
            '--model', cfg['model'], '--effort', cfg['effort'], '--tools', ','.join(tools),
            '--permission-mode', 'dontAsk', '--strict-mcp-config', '--mcp-config', json.dumps({'mcpServers': servers}),
            '--setting-sources', '', '--disable-slash-commands', '--no-chrome']
    allowed = [f'mcp__{name}' for name in servers] + list(cfg.get('allowed') or tools)
    if allowed:
        args += ['--allowedTools', ','.join(allowed)]
    # tools/studio_graphics.py: three roles share one working folder, each with its own text (cfg → rules)
    rules = Path(cfg['rules']) if cfg.get('rules') else Path(cwd) / 'AGENTS.md'
    if rules.is_file():
        args += ['--append-system-prompt-file', str(rules)]
    if schema is not None:
        args += ['--json-schema', json.dumps(schema, ensure_ascii=False)]
    if resume:
        args += ['--resume', resume]
    return args


def image_block(path):
    path = Path(path)
    data, kind = path.read_bytes(), {'.jpg': 'jpeg', '.jpeg': 'jpeg', '.webp': 'webp', '.gif': 'gif'}.get(
        path.suffix.lower(), 'png')
    if len(data) > IMAGE_MAX_BYTES:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(data)) as im:
                im = im.convert('RGB')
                im.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))  # the model sees at most ~1.6k px on the long side
                buf = io.BytesIO()
                im.save(buf, 'JPEG', quality=88)
            data, kind = buf.getvalue(), 'jpeg'
        except Exception:  # noqa: BLE001 — Pillow absent or the file unreadable: send it as it is
            pass
    return {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/' + kind,
                                        'data': base64.b64encode(data).decode('ascii')}}


def stdin(prompt, images=()):
    """One user message (text + images in order) for --input-format stream-json."""
    content = [{'type': 'text', 'text': prompt}] + [image_block(p) for p in images]
    return (json.dumps({'type': 'user', 'message': {'role': 'user', 'content': content}}, ensure_ascii=False) +
            '\n').encode('utf-8')


# ---------- events of `claude -p --output-format stream-json` ----------

def summarize(events):
    """codex_run.summarize's shape: thread = session, a turn = a result event; tokens of these runs (not running)."""
    out = {'thread_id': None, 'messages': [], 'tokens': {'input': 0, 'cached_input': 0, 'output': 0, 'reasoning': 0},
           'tool_calls': 0, 'turns': 0, 'errors': [], 'terminal_errors': [], 'failed': False, 'engine': 'claude',
           **claude_usage.empty()}
    seen_results = set()
    for event in events:
        kind = event.get('type')
        if kind == 'single_window_stop':
            out['single_window_stop'] = str(event['reason'])
        if kind == 'usage_accounting':
            claude_usage.apply_accounting(out, event)
        if kind == 'runtime_account':
            # A fresh attempt can end on a different failure (e.g. a broken connection).
            # Keep usage/history, but never classify it by the preceding account's limit.
            out.update(failed=False, terminal_errors=[], messages=[], retry_at=None)
        if event.get('session_id'):
            out['thread_id'] = str(event['session_id'])
        if kind == 'assistant':
            for block in (event.get('message') or {}).get('content') or []:
                if block.get('type') == 'text' and str(block.get('text', '')).strip():
                    out['messages'].append(str(block['text']).strip())
                elif block.get('type') == 'tool_use':
                    out['tool_calls'] += 1
        elif kind == 'result':
            identity = event.get('uuid')
            if identity and identity in seen_results:
                continue
            if identity:
                seen_results.add(identity)
            if not event.get('runtime_synthetic'):
                out['turns'] += 1
            out['retry_at'] = event.get('retry_at')
            claude_usage.result(out, event)
            if event.get('is_error') or event.get('subtype') not in (None, 'success'):
                reason = ' '.join(str(x) for x in (event.get('api_error_status'), event.get('subtype'),
                                                   event.get('result')) if x)[:1000]
                out['failed'], out['terminal_errors'] = True, [reason]
                out['errors'].append(reason)
            else:
                out['failed'], out['terminal_errors'] = False, []
                if event.get('structured_output') is not None:
                    out['messages'].append(json.dumps(event['structured_output'], ensure_ascii=False))
                elif str(event.get('result') or '').strip() and (not out['messages'] or
                                                                 out['messages'][-1] != str(event['result']).strip()):
                    out['messages'].append(str(event['result']).strip())
    return out


def failure_kind(summary, returncode=0, stderr=''):
    if summary.get('single_window_stop'):
        return 'failed'
    if not returncode and not summary.get('failed'):
        return None
    reason = codex_run.failure_reason(summary, stderr)
    if LIMIT_TEXT.search(reason):
        return 'limit'
    if PERMANENT_TEXT.search(reason):
        return 'failed'
    return 'transient' if TRANSIENT_TEXT.search(reason) or not reason.strip() else 'failed'


def limit_wait_seconds(summary, now=None):
    """Until «resets Oct 21, 6am (UTC)» / «resets 3:30pm (UTC)» (+1 min), at least 3 min; 30 min if not said."""
    now = now or datetime.now(timezone.utc)
    retry_at = summary.get('retry_at')
    if (isinstance(retry_at, (int, float)) and not isinstance(retry_at, bool)
            and math.isfinite(retry_at) and now.timestamp() < retry_at <= now.timestamp() + 32 * 86400):
        return max(60, int(retry_at - now.timestamp() + 1))
    m = RESET.search(codex_run.failure_reason(summary))
    if not m:
        return 1800
    hour = int(m['h']) % 12 + (12 if m['ap'].lower() == 'pm' else 0)
    at = now.replace(hour=hour, minute=int(m['m'] or 0), second=0, microsecond=0)
    if m['mon'] and m['mon'].lower()[:3] in MONTHS:
        at = at.replace(month=MONTHS[m['mon'].lower()[:3]], day=int(m['day']))
        if at < now - timedelta(days=180):
            at = at.replace(year=at.year + 1)
    elif at <= now:
        at += timedelta(days=1)
    return int(max(180, (at - now).total_seconds() + 60))


def usage_note(summary):
    return {'engine': 'claude', 'tokens': summary['tokens'], 'turns': summary['turns'], 'at': time.time()}
