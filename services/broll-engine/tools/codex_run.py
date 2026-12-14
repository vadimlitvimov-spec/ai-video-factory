"""Codex CLI for the own B-roll mode (it runs only on Codex): settings, the fenced command line, events, limits.

The mode has its own Codex (pinned version under /opt/video-factory-own-broll-codex) and its own ChatGPT
sign-in (CODEX_HOME /var/lib/video-factory/codex-own-broll), apart from the Factory's Codex 0.153 and its
accounts. Every run is fenced the same way: no shell, a read-only sandbox (Codex's own apply_patch cannot
write), no apps, plugins, browser, computer use, image generation, hooks or sub-agents. The producer works
only through the mode's MCP server (tools/agent_tools.py); the critic gets its material in the prompt.
Stdlib only: obr also runs under the media interpreter.
"""
import json
import os
import re
import selectors
import signal
import subprocess
import time
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
ENGINE_FILE = CODE / 'engine.json'
AGENT_DIR = CODE / 'agent'  # AGENTS.md of the producer; the run's working directory (root-owned)
SCRIPT_DIR = CODE / 'agent-script'  # AGENTS.md of the scriptwriter (owner 2026-10-07); a sibling, so neither reads the other's
DISABLED = ('shell_tool', 'unified_exec', 'apps', 'browser_use', 'browser_use_external', 'computer_use',
            'image_generation', 'plugins', 'remote_plugin', 'hooks', 'multi_agent', 'skill_search', 'tool_suggest',
            'goals')
LIMIT_TEXT = re.compile(r'usage[ _]limit|subscription[ _]limit', re.I)
NOT_LIMIT_TEXT = re.compile(r'context window|context_window|context length', re.I)
PERMANENT_TEXT = re.compile(r'\b40[0134]\b|insufficient_quota|billing|invalid[ _](api[ _]key|model)|'
                            r'authentication|unauthorized|permission denied|context[ _](window|length)', re.I)
TRANSIENT_TEXT = re.compile(r'routing discovery|error sending request|transport channel closed|network error|unreachable|broken pipe|dns error|stream disconnected|disconnected|timed out|timeout|connection (reset|closed|refused)|'
                            r'websocket.*closed|\b(?:408|429|50[0234])\b|overloaded|\bat capacity\b|temporarily unavailable|'
                            r'service unavailable|rate[ _]limit|too many requests|server_error|internal_server_error|'
                            r'error occurred while processing your request', re.I)


def engine():
    path = ENGINE_FILE if ENGINE_FILE.is_file() else (CODE / 'config' / 'engine.example.json')
    return json.loads(path.read_text(encoding='utf-8'))


# Owner 2026-11-17 («запусти … всё на астре 6,2 хай … посмотреть разницу новой модели против опуса»): one order end to
# end on another GPT model — job.json → gpt_override {"model": "gpt-6.2-astra", "effort": "high", "codex": "0.169.0"}.
# Every agent of that order (scriptwriter, critics, sources, gift, cover, the studio's three roles) runs on that model
# through that Codex version (/opt/video-factory-own-broll-codex/<codex>); Claude is not used. No key — engine.json.
def override(d):
    if d is None:
        return None
    try:
        value = json.loads((Path(d) / 'job.json').read_text(encoding='utf-8')).get('gpt_override')
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return value if isinstance(value, dict) and str(value.get('model', '')).startswith('gpt-') else None


def forced(d):
    """(model, effort) of the order's gpt_override, None without it."""
    value = override(d)
    return (str(value['model']), str(value.get('effort') or 'high')) if value else None


class GptOff(RuntimeError):
    """Owner 2026-12-03 «Всё, без запасного GPT»: engine.json → gpt_off — Codex is never started for work."""


def gpt_off():
    try:
        return bool(json.loads(Path('/opt/video-factory-own-broll/engine.json').read_text(encoding='utf-8')).get('gpt_off'))
    except (OSError, ValueError):
        return False


def codex_bin(d=None):
    if gpt_off():
        raise GptOff('GPT выключен владельцем (engine.json gpt_off): работа идёт только на Gemini')
    return _bin(d)


def _bin(d=None):
    version = (override(d) or {}).get('codex') or engine()['codex']['version']
    return Path('/opt/video-factory-own-broll-codex') / str(version) / 'node_modules' / '.bin' / 'codex'


def codex_home():
    return Path(engine()['codex']['home'])


def env():
    """Minimal environment: no other secrets reach Codex or the tools it starts."""
    return {'HOME': '/home/factory', 'USER': 'factory', 'LOGNAME': 'factory', 'LANG': 'C.UTF-8',
            'PATH': str(CODE / 'bin') + ':/usr/local/bin:/usr/bin:/bin', 'CODEX_HOME': str(codex_home())}


def base_args(model, effort, web_search='disabled'):
    """Options valid for both `codex exec` and `codex exec resume` (resume rejects -C and --sandbox:
    the working directory is the process cwd, the sandbox goes through -c, as in the Factory)."""
    args = ['--ignore-user-config', '--ignore-rules', '--skip-git-repo-check', '--model', model,
            '-c', f'model_reasoning_effort="{effort}"', '-c', 'sandbox_mode="read-only"',
            '-c', 'approval_policy="never"', '-c', f'web_search="{web_search}"',
            '-c', 'check_for_update_on_startup=false', '-c', 'agents.max_threads=1', '-c', 'agents.max_depth=0',
            '-c', 'project_doc_max_bytes=262144', '--json']
    for feature in DISABLED:
        args += ['--disable', feature]
    return args


def mcp_args(slug, role='producer'):
    """The mode's tool server for one order and agent role; every tool is pre-approved (exec never asks)."""
    tools = CODE / 'tools' / 'agent_tools.py'
    return ['-c', 'mcp_servers.obr.command="/usr/bin/python3"',
            '-c', 'mcp_servers.obr.args=' + json.dumps([str(tools), '--slug', slug, '--role', role]),
            '-c', 'mcp_servers.obr.default_tools_approval_mode="approve"',
            '-c', 'mcp_servers.obr.startup_timeout_sec=60', '-c', 'mcp_servers.obr.tool_timeout_sec=3700']


# ---------- events of `codex exec --json` ----------

def read_events(path, start=0):
    """Events written from byte offset start (one run attempt appends to the order's run log)."""
    events = []
    try:
        with open(path, 'rb') as handle:
            handle.seek(start)
            data = handle.read()
    except OSError:
        return events
    for line in data.decode('utf-8', errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def summarize(events):
    """Thread, messages, token use, tool calls and errors of one run."""
    out = {'thread_id': None, 'messages': [], 'tokens': {'input': 0, 'cached_input': 0, 'output': 0, 'reasoning': 0},
           'tool_calls': 0, 'turns': 0, 'errors': [], 'terminal_errors': [], 'failed': False}
    for event in events:
        kind = event.get('type')
        item = event.get('item') if isinstance(event.get('item'), dict) else {}
        if kind == 'thread.started' and event.get('thread_id'):
            out['thread_id'] = str(event['thread_id'])
        elif kind == 'turn.started':
            out['terminal_errors'] = []
            out['failed'] = False
        elif kind == 'item.completed' and item.get('type') == 'agent_message' and str(item.get('text', '')).strip():
            out['messages'].append(str(item['text']).strip())
        elif kind == 'item.completed' and item.get('type') in ('mcp_tool_call', 'web_search', 'file_change'):
            out['tool_calls'] += 1
        elif kind == 'item.completed' and item.get('type') == 'error':
            out['errors'].append(str(item.get('message', ''))[:1000])
        elif kind == 'turn.completed':
            out['turns'] += 1
            out['failed'] = False  # an error reported earlier (e.g. a reconnect) did not end the turn
            out['terminal_errors'] = []
            # Codex reports the thread's running total (a resumed thread includes its earlier turns).
            usage = event.get('usage') or {}
            for key, name in (('input_tokens', 'input'), ('cached_input_tokens', 'cached_input'),
                              ('output_tokens', 'output'), ('reasoning_output_tokens', 'reasoning')):
                if isinstance(usage.get(key), int):
                    out['tokens'][name] = usage[key]
        elif kind == 'turn.failed':
            out['failed'] = True
            reason = error_text(event.get('error'))
            if reason:
                out['terminal_errors'] = [reason]
                out['errors'].append(reason)
        elif kind == 'error':
            out['failed'] = True
            reason = error_text(event.get('error') or event)
            out['terminal_errors'] = [reason]
            out['errors'].append(reason)
    return out


def error_text(error):
    """Keep machine codes as well as the message; omit arbitrary provider fields."""
    if not isinstance(error, dict):
        return str(error or '')[:1000]
    return ' '.join(str(error[k]) for k in ('code', 'status', 'status_code', 'message')
                    if error.get(k) is not None)[:1000]


def failure_reason(summary, stderr=''):
    # Old callers may supply summaries without terminal_errors. Only their latest error is relevant.
    errors = summary.get('terminal_errors', summary.get('errors', [])[-1:])
    return '\n'.join(errors) or stderr[-4000:]


def failure_kind(summary, returncode=0, stderr=''):
    """Classify the terminal failure, never successful MCP text or recovered errors."""
    if not returncode and not summary.get('failed'):
        return None
    reason = failure_reason(summary, stderr)
    if PERMANENT_TEXT.search(reason):
        return 'failed'
    if LIMIT_TEXT.search(reason) and not NOT_LIMIT_TEXT.search(reason):
        return 'limit'
    return 'transient' if TRANSIENT_TEXT.search(reason) else 'failed'


ONLINE_URL = 'https://chatgpt.com/backend-api/codex/models'
CLAUDE_ONLINE_URL = 'https://api.anthropic.com/'


def wait_online(limit=1200.0, url=ONLINE_URL, sleep=time.sleep):
    """Owner 2026-11-12 («надо пофиксить, чтобы на заказах он так не лёг»): the laptop's link to the shell server slowed
    to ≈30 KB/s, every request died with «workspace routing discovery failed» and the order fell after one try. Before
    a retry wait until the provider answers quickly twice in a row (any HTTP status counts). True when it does."""
    import urllib.error
    import urllib.request
    began, good = time.monotonic(), 0
    while True:
        started = time.monotonic()
        try:
            urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=8).close()
            ok = True
        except urllib.error.HTTPError:
            ok = True  # 401/403/404: the host answered
        except Exception:  # noqa: BLE001 — DNS, TCP, TLS, timeout: not online yet
            ok = False
        good = good + 1 if ok and time.monotonic() - started < 5 else 0
        if good >= 2:
            return True
        if time.monotonic() - began >= limit:
            return False
        sleep(10)


def limit_stop(summary):
    """True if the run ended on the ChatGPT usage limit (not on the context window or another error)."""
    return failure_kind(summary) == 'limit'


# ---------- subscription limits (account/rateLimits/read; no model turn) ----------

def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def normalize(result):
    """Public window readings only: used %, window length and reset time per limit and window."""
    buckets = []
    if not isinstance(result, dict):
        return buckets
    sources = result.get('rateLimitsByLimitId')
    entries = list(sources.items()) if isinstance(sources, dict) and sources else (
        [('codex', result['rateLimits'])] if isinstance(result.get('rateLimits'), dict) else [])
    for key, value in entries:
        if not isinstance(value, dict):
            continue
        for window in ('primary', 'secondary'):
            raw = value.get(window)
            if not isinstance(raw, dict):
                continue
            used, minutes, resets = raw.get('usedPercent'), raw.get('windowDurationMins'), raw.get('resetsAt')
            if _number(used) and _number(minutes) and minutes > 0:
                buckets.append({'limit_id': str(value.get('limitId') or key)[:64], 'window': window,
                                'used_percent': used, 'window_minutes': minutes,
                                'resets_at': resets if _number(resets) else None})
    return buckets


def rate_limits(timeout=15.0):
    """Readings of the mode's ChatGPT account through a short-lived app-server; [] if unavailable."""
    deadline = time.monotonic() + timeout
    process, buffered = None, b''
    selector = selectors.DefaultSelector()
    try:
        process = subprocess.Popen([str(_bin()), 'app-server', '--listen', 'stdio://'], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env(), cwd='/tmp',
                                   start_new_session=True)
        selector.register(process.stdout, selectors.EVENT_READ)

        def send(value):
            process.stdin.write((json.dumps(value) + '\n').encode())
            process.stdin.flush()

        def reply(identifier):
            nonlocal buffered
            while True:
                while b'\n' in buffered:
                    line, buffered = buffered.split(b'\n', 1)
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(data, dict) and data.get('id') == identifier:
                        return data.get('result')
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    raise EOFError
                buffered += chunk

        send({'id': 1, 'method': 'initialize', 'params': {
            'clientInfo': {'name': 'own_broll_limits', 'version': '1'}, 'capabilities': {'experimentalApi': True}}})
        reply(1)
        send({'method': 'initialized', 'params': {}})
        send({'id': 2, 'method': 'account/rateLimits/read', 'params': {}})
        return normalize(reply(2))
    except Exception:  # provider errors may carry account context: never log their text
        return []
    finally:
        selector.close()
        if process is not None:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, AttributeError):
                    process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass


def limit_wait_seconds(buckets, now=None):
    """Until the exhausted window resets (+1 min), at least 3 min; 30 min if no window shows exhaustion."""
    now = time.time() if now is None else now
    resets = [b['resets_at'] for b in buckets if b['used_percent'] >= 100 and b.get('resets_at')]
    if not resets:
        return 1800
    return int(max(180, max(resets) - now + 60))
