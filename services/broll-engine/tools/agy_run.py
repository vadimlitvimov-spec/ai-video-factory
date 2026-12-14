"""Antigravity CLI (agy) as a second engine under claude_run (owner 2026-12-02: «устанавливай антигравити и готовь
инфраструктуру под него» — Gemini 4 Neon instead of the suspended Claude accounts).

An account of engine.json → claude.pool_accounts named agy-acc-N (home /var/lib/video-factory/agy-acc-N) is an
Antigravity account. The rest of the factory does not know the difference: the account is chosen, bound to an order,
limited and shown in the panel like a Claude one (tools/claude_accounts.py asks this module for its sign-in and its
limits), and every agent still gets the usual `claude -p` command from claude_run.command. For an agy account
claude_run._run hands that command here, and this module
- turns the claude arguments into agy ones: the model (engine.json → agy.models / agy.model), the effort, the JSON
  schema, --resume → --conversation, the MCP servers → <cwd>/.agents/mcp_config.json (a per-folder lock while agy runs),
  the tool fence (--tools / --allowedTools) → --settings permissions (anything not allowed asks, and in headless mode an
  unanswered ask is refused), the role's system text (--append-system-prompt-file) → the head of the first message;
- turns the stream-json message (text + base64 images) into agy's: agy takes text only, so images become files in
  <cwd>/.agy-images that the agent is told to open;
- runs agy and writes Claude-shaped events (assistant text, tool_use / tool_result, result with usage) into the order's
  log, so claude_run.summarize / failure_kind, the usage ledger, lite and the studio work as they are.

Sign-in: bin/agy-login (a Google account with AI Pro / Ultra; agy keeps it under <home>/home, the HOME of its runs)
or <home>/gemini-api.key (Gemini API key, settings modelProvider "gemini"). <home>/login-ok.json marks a checked sign-in.
Google's terms (FAQ, 2026-12): the unmodified agy in headless mode may be called from scripts; its credentials must not
be used outside agy and one person's entitlements must not be pooled — hence one subscription account, not a pool.

State of 2026-12-02: written from Google's docs of headless mode and checked against agy 1.5.22 without a sign-in:
`-p` takes the prompt as its value (so `-p ''` with stream-json input on stdin); --settings is validated strictly
before the sign-in (an unknown key or value stops the run; agentMode takes only accept-edits / auto / plan, all of
which loosen the fence, so it is not set); the result event is {"event":"result","result":{conversation_id, status,
response, error, duration_seconds, num_turns, usage{input,output,thinking,cache_read,total}_tokens,
finished_reason}}; a missing --conversation ends at once with status ERROR. Without a sign-in agy waits for one
(«Waiting for authentication», 60 s and more) and ignores SIGTERM meanwhile — hence the sign-in check before a run and
SIGKILL after SIGTERM. Sign-ins are kept in files («file-based token storage because WSL environment detected»).
Not yet seen (needs a signed-in run): the shape of step_update events, whether the input line is read as
{"event":"user",…}, `agy usage --json`, the text of the quota error, <cwd>/.agents/mcp_config.json being read.
"""
import base64
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

import codex_run

ROOT = Path('/opt/video-factory-own-broll-agy')
DEFAULT_VERSION = '1.5.22'
PREFIX = 'agy-acc-'
LOGIN_MARK = 'login-ok.json'
API_KEY = 'gemini-api.key'
TOKEN = 'agy'                      # what claude_accounts._token hands out for a signed-in agy account (not a secret)
MCP_TIMEOUT_SECONDS = 3700         # as claude_run.MCP_TOOL_TIMEOUT_MS: renders run inside one MCP call
IMAGES = '.agy-images'
FACTORY_HOME = '/home/factory'
# a quota refusal; a per-minute rate limit (RPM/TPM) is not a quota and goes to the transient retries
QUOTA_TEXT = re.compile(r'quota|resource[ _]?exhausted|usage limit|weekly limit|limit (?:reached|exceeded)|'
                        r'out of (?:credits|usage)|exhausted', re.I)
PER_MINUTE = re.compile(r'per[ -]minute|\bRPM\b|\bTPM\b|requests per|tokens per', re.I)
NO_LOGIN = re.compile(r'authenticat|sign[ -]?in|log[ -]?in|credential|unauthori[sz]ed|\b401\b', re.I)


# ---------- configuration ----------

def config():
    try:
        value = codex_run.engine().get('agy')
    except (OSError, ValueError):
        value = None
    return value if isinstance(value, dict) else {}


def binary():
    return ROOT / str(config().get('version') or DEFAULT_VERSION) / 'agy'


def is_agy(account):
    return isinstance(account, dict) and str(account.get('name') or '').startswith(PREFIX)


def agy_home(account):
    """HOME of the account's agy runs: its sign-in, settings and saved conversations stay with the account."""
    return Path(account['home']) / 'home'


def api_key(account):
    try:
        path = Path(account['home']) / API_KEY
        if path.is_symlink() or path.stat().st_size > 512:
            return None
        return path.read_text(encoding='utf-8').strip() or None
    except OSError:
        return None


def has_login(account):
    """Signed in, checked without a request: bin/agy-login wrote its mark, or there is a Gemini API key."""
    home = Path(account['home'])
    return (home / LOGIN_MARK).is_file() or bool(api_key(account))


def _factory():
    import pwd
    return pwd.getpwnam('factory')


def as_factory():
    """subprocess arguments: agy always runs as factory, whoever calls. Its sign-in and settings live in the account's
    home, which factory owns; a caller running as root (the account watchdog, the panel's sign-in service) would leave
    root-owned files there and the orders (factory) could no longer read or renew the sign-in."""
    if os.geteuid() != 0:
        return {}
    user = _factory()
    return {'user': user.pw_uid, 'group': user.pw_gid, 'extra_groups': []}


def own(path):
    """A file or folder this module made while running as root goes to factory."""
    if os.geteuid() == 0:
        user = _factory()
        try:
            os.chown(path, user.pw_uid, user.pw_gid)
        except OSError:
            pass


def base_env(account):
    """The environment of agy for this account (used by the limit check and by the work). No per-account proxy: there
    is one Antigravity account, it goes out the way the machine does."""
    home = agy_home(account)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    own(home)
    out = {'PATH': str(codex_run.CODE / 'bin') + ':/usr/local/bin:/usr/bin:/bin', 'HOME': str(home), 'USER': 'factory',
           'LOGNAME': 'factory', 'LANG': 'C.UTF-8', 'AGY_CLI_DISABLE_AUTO_UPDATE': 'true',
           # the agent's own commands (studio scripts, npm, Remotion) keep the factory's caches
           'XDG_CACHE_HOME': FACTORY_HOME + '/.cache', 'npm_config_cache': FACTORY_HOME + '/.npm'}
    key = api_key(account)
    if key:
        out['GEMINI_API_KEY'] = key
    return out


def env(out, account):
    """claude_run.env for an agy account: no Claude token or config, agy's HOME instead."""
    out = {k: v for k, v in out.items() if k not in ('CLAUDE_CODE_OAUTH_TOKEN', 'CLAUDE_CONFIG_DIR')}
    out.update(base_env(account))
    out.update(CLAUDE_RUNTIME_BACKEND='agy', AGY_RUNTIME_HOME=str(account['home']))
    return out


# ---------- claude arguments → agy arguments ----------

VALUED = {'--input-format', '--output-format', '--model', '--effort', '--tools', '--permission-mode', '--mcp-config',
          '--setting-sources', '--allowedTools', '--append-system-prompt-file', '--json-schema', '--resume'}
BARE = {'-p', '--print', '--verbose', '--strict-mcp-config', '--disable-slash-commands', '--no-chrome',
        '--no-session-persistence'}
RULE = re.compile(r'([A-Za-z_][\w-]*)(?:\((.*)\))?', re.S)


def parse(command):
    """The options of claude_run.command (the binary first). Anything unknown stops the run: better than a fence lost."""
    options, items, at = {}, list(command)[1:], 0
    while at < len(items):
        flag = items[at]
        if flag in VALUED:
            if at + 1 >= len(items):
                raise RuntimeError(f'agy: у {flag} нет значения')
            options[flag] = items[at + 1]
            at += 2
        elif flag in BARE:
            options[flag] = True
            at += 1
        else:
            raise RuntimeError(f'agy: неизвестный параметр claude {flag!r}')
    return options


def _split(value):
    return [part.strip() for part in str(value or '').split(',') if part.strip()]


def _globbed(target):
    """Paths of a Claude file rule: /a/** and /a/* → /a; a pattern in the last part → the files that match now."""
    target = target.strip()
    for tail in ('/**', '/*'):
        if target.endswith(tail):
            return [target[:-len(tail)] or '/']
    if any(ch in target for ch in '*?['):
        import glob
        return sorted(glob.glob(target))
    return [target]


def _bash_prefix(target):
    """Bash(bash scripts/x.sh slug:*) and Bash(cmd *) → the command prefix agy matches.
    2026-12-05: agy matches whole words, Claude matches characters. The repair agent's «ffprobe /srv/video-factory/:*»
    became command(ffprobe /srv/video-factory/), which never matches «ffprobe /srv/video-factory/projects/…»: agy
    denied it and the run ended with no verdict (net-20261206-*-video-2). A wildcard rule whose last word is a folder
    prefix (ends with /) now allows the command itself."""
    target = target.strip()
    for tail in (':*', ' *', '*'):
        if target.endswith(tail):
            target = target[:-len(tail)].strip()
            words = target.split()
            if len(words) > 1 and words[-1].endswith('/'):
                target = ' '.join(words[:-1])
            return target
    return target


def permissions(tools, allowed, servers, cwd, source_cwd=None):
    """agy allow rules for what the Claude fence allowed; files of the cwd's image folder are always readable."""
    allow, outside = set(), False
    cwd = str(Path(cwd).resolve())
    tools = set(tools)
    for name in servers:
        allow.add(f'mcp({name}/*)')
    for rule in allowed:
        m = RULE.fullmatch(rule.strip())
        if not m:
            continue
        kind, target = m.group(1), m.group(2)
        if kind.startswith('mcp__'):
            parts = kind.split('__')
            allow.add(f'mcp({parts[1]}/{parts[2]})' if len(parts) > 2 and parts[2] else f'mcp({parts[1]}/*)')
        elif kind in ('WebSearch', 'WebFetch'):
            allow.add('read_url(*)')
        elif kind in ('Read', 'Glob', 'Grep', 'Write', 'Edit'):
            action = 'write_file' if kind in ('Write', 'Edit') else 'read_file'
            for path in (_globbed(target) if target else [cwd]):
                allow.add(f'{action}({path})')
                outside = outside or not (path == cwd or path.startswith(cwd + '/'))
        elif kind == 'Bash' and target:
            allow.add(f'command({_bash_prefix(target)})')
    if {'WebSearch', 'WebFetch'} & tools:
        allow.add('read_url(*)')
    allow.add(f'read_file({cwd}/{IMAGES})')
    if source_cwd:
        src = str(Path(source_cwd).resolve())
        if src != cwd:
            allow.add(f'read_file({src})')
            outside = True
    return sorted(allow), outside


def model_of(claude_model):
    cfg = config()
    models = cfg.get('models') if isinstance(cfg.get('models'), dict) else {}
    value = models.get(claude_model) or cfg.get('model')
    return str(value) if value else None


def translate(command, cwd, run_env, source_cwd=None):
    """(agy arguments, the MCP config of the folder, the system text for a new session, resumed?)"""
    options = parse(command)
    for flag, want in (('--input-format', 'stream-json'), ('--output-format', 'stream-json')):
        if options.get(flag) != want:
            raise RuntimeError(f'agy: ожидался {flag} {want}')
    servers = {}
    if options.get('--mcp-config'):
        servers = (json.loads(options['--mcp-config']) or {}).get('mcpServers') or {}
    tools = _split(options.get('--tools'))
    allowed = _split(options.get('--allowedTools'))
    allow, outside = permissions(tools, allowed, servers, cwd, source_cwd=source_cwd)
    cfg = config()
    # 2026-12-03: agy's default mode is «auto», and it runs every command in the terminal sandbox, where /usr/local/bin
    # (npx), /opt/node-* and the factory venvs are not visible: the studio's scripts fail with 127, the agent asks for
    # BypassSandbox and Google's safety pre-filter decides by chance (test-20261203-…-gemini-motion: refused, the agent
    # stopped without frames, checks and renders). accept-edits + no sandbox runs commands on the host like Claude does;
    # the fence stays — a command without an allow rule is still auto-denied in headless mode (checked 03.12).
    settings = {'agentMode': 'accept-edits', 'enableTerminalSandbox': False,
                'toolPermission': 'request-review', 'artifactReviewPolicy': 'always-proceed',
                'allowNonWorkspaceAccess': outside,
                'trustedWorkspaces': sorted({str(Path(cwd).resolve()), *((str(Path(source_cwd).resolve()),) if source_cwd else ())}),
                'permissions': {'allow': allow}, 'disableSlashCommands': True,
                'useG1Credits': cfg.get('use_credits') is True, 'showTips': False, 'showFeedbackSurvey': False,
                'notifications': False}
    if run_env.get('GEMINI_API_KEY'):
        settings['modelProvider'] = 'gemini'
    # `-p` takes the prompt as its value: an empty one, the message comes as stream-json on stdin
    args = ['-p', '', '--input-format', 'stream-json', '--output-format', 'stream-json', '--disable-slash-commands',
            '--settings', json.dumps(settings, ensure_ascii=False)]
    model = model_of(options.get('--model'))
    effort = (cfg.get('efforts') or {}).get(options.get('--effort')) or options.get('--effort')
    # 2026-12-03 (owner: levels per agent — scout medium, the rest high): agy picks the level by the model's name
    # (gemini-4-neon-medium …) and refuses --effort that differs from it («conflicts with --effort»), so the model follows
    # the role's effort through engine.json → agy.model_by_effort
    by_effort = cfg.get('model_by_effort') if isinstance(cfg.get('model_by_effort'), dict) else {}
    if effort and by_effort.get(str(effort)):
        model = str(by_effort[str(effort)])
        # 2026-12-06 (owner «Да, убирай»): the level is already in the model's name. agy 1.5.22 checks a separate
        # --effort against the model list, and when silent auth has not loaded that list yet it refuses the run
        # («--effort is not supported for model "gemini-4-neon-high"», 20 of 1295 runs since 04.12; the scriptwriter
        # does not retry and the order stopped, net-20261208-miss-video-4). Without the flag agy takes the level from
        # the name (probe 06.12: «Gemini 4 Neon (High)» / «(Medium)»)
        effort = None
    if model:
        args += ['--model', model]
    if effort:
        args += ['--effort', str(effort)]
    if options.get('--json-schema'):
        args += ['--json-schema', options['--json-schema']]
    resume = options.get('--resume')
    if resume:
        args += ['--conversation', resume]
    mcp = {'mcpServers': {name: {'command': spec['command'], 'args': [str(a) for a in spec.get('args') or []],
                                 'timeoutSeconds': MCP_TIMEOUT_SECONDS}
                          for name, spec in servers.items() if isinstance(spec, dict) and spec.get('command')}}
    rules = None
    path = options.get('--append-system-prompt-file')
    if path and not resume:
        rules = Path(path).read_text(encoding='utf-8')
    return args, mcp, rules, bool(resume)


# ---------- the message ----------

RULES_HEAD = ('Ниже — постоянные правила твоей роли в цехе (у Claude это системный текст). Соблюдай их во всей работе.\n'
              '=== ПРАВИЛА РОЛИ ===\n')
RULES_TAIL = '\n=== КОНЕЦ ПРАВИЛ ===\n\n'
IMAGES_NOTE = ('\n\nК сообщению приложены картинки ({n}). Они лежат файлами — открой и посмотри каждую, прежде чем '
               'отвечать:\n{paths}')


def message(data, cwd, rules=None):
    """Claude's stream-json user message(s) → agy's lines: text only, images saved under <cwd>/.agy-images."""
    lines = []
    folder = Path(cwd) / IMAGES
    for raw in (data or b'').decode('utf-8').splitlines():
        if not raw.strip():
            continue
        item = json.loads(raw)
        content = (item.get('message') or {}).get('content')
        if isinstance(content, str):
            content = [{'type': 'text', 'text': content}]
        texts, paths = [], []
        for block in content or []:
            if block.get('type') == 'text':
                texts.append(str(block.get('text') or ''))
            elif block.get('type') == 'image':
                source = block.get('source') or {}
                kind = str(source.get('media_type') or 'image/png').split('/')[-1].replace('jpeg', 'jpg')
                folder.mkdir(parents=True, exist_ok=True)
                own(folder)
                path = folder / f'{time.strftime("%Y%m%dT%H%M%S")}-{uuid.uuid4().hex[:8]}.{kind}'
                path.write_bytes(base64.b64decode(source.get('data') or b''))
                own(path)
                paths.append(str(path))
        text = '\n'.join(texts)
        if paths:
            text += IMAGES_NOTE.format(n=len(paths), paths='\n'.join(paths))
        if rules and not lines:
            text = RULES_HEAD + rules.strip() + RULES_TAIL + text
        lines.append(json.dumps({'event': 'user', 'message': {'role': 'user', 'content': text}}, ensure_ascii=False))
    if not lines:
        raise RuntimeError('agy: пустое сообщение')
    return ('\n'.join(lines) + '\n').encode('utf-8')


# ---------- agy events → Claude-shaped events ----------

def _count(value):
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else 0


def usage_of(usage):
    """agy usage (input/output/thinking/cache_read/total) → the fields claude_usage.normalized reads. Gemini counts the
    cached part inside the input; thinking is outside the output."""
    usage = usage if isinstance(usage, dict) else {}
    cached = _count(usage.get('cache_read_tokens'))
    thinking = _count(usage.get('thinking_tokens'))
    return {'input_tokens': max(0, _count(usage.get('input_tokens')) - cached), 'cache_read_input_tokens': cached,
            'cache_creation_input_tokens': 0, 'output_tokens': _count(usage.get('output_tokens')) + thinking,
            'output_tokens_details': {'thinking_tokens': thinking}}


class Translator:
    def __init__(self, stream, model=None):
        self.stream, self.model = stream, model
        self.session, self.texts, self.tools, self.result = None, {}, set(), None

    def emit(self, event):
        if self.session and 'session_id' not in event:
            event['session_id'] = self.session
        self.stream.write((json.dumps(event, ensure_ascii=False) + '\n').encode('utf-8'))
        self.stream.flush()

    def feed(self, raw):
        raw = raw.strip()
        if not raw:
            return
        try:
            event = json.loads(raw)
        except ValueError:
            self.emit({'type': 'agy_output', 'line': raw[:2000]})
            return
        if not isinstance(event, dict):
            return
        kind = event.get('event') or event.get('type')
        if kind == 'init':
            info = event.get('init') if isinstance(event.get('init'), dict) else {}
            self.emit({'type': 'system', 'subtype': 'init', 'engine': 'agy', 'model': info.get('model') or self.model,
                       'agy_tools': info.get('tools'), 'agy_permission_mode': info.get('permission_mode')})
        elif kind == 'step_update':
            self.step(event.get('step_update') if isinstance(event.get('step_update'), dict) else {})
        elif kind == 'result':
            self.result = event.get('result') if isinstance(event.get('result'), dict) else {}
            if self.result.get('conversation_id'):
                self.session = str(self.result['conversation_id'])
        else:
            self.emit({'type': 'agy_event', 'event': event})

    def step(self, step):
        if step.get('conversation_id'):
            self.session = str(step['conversation_id'])
        index, kind, state = step.get('step_index'), step.get('step_type'), step.get('state')
        if kind == 'agent_response':
            if step.get('text_delta'):
                self.texts[index] = self.texts.get(index, '') + str(step['text_delta'])
            if state == 'DONE':
                text = self.texts.pop(index, '').strip()
                if text:
                    self.emit({'type': 'assistant', 'message': {'role': 'assistant',
                                                                'content': [{'type': 'text', 'text': text}]}})
        elif kind == 'tool' and state == 'DONE' and index not in self.tools:
            self.tools.add(index)
            info = step.get('tool_info') if isinstance(step.get('tool_info'), dict) else {}
            ident = f'agy-{self.session}-{index}'
            error = info.get('error')
            self.emit({'type': 'assistant', 'message': {'role': 'assistant', 'content': [{
                'type': 'tool_use', 'id': ident, 'name': str(info.get('name') or step.get('tool_name') or 'tool'),
                'input': info.get('parameters') if isinstance(info.get('parameters'), dict) else {}}]}})
            output = error if error else info.get('output')
            self.emit({'type': 'user', 'message': {'role': 'user', 'content': [{
                'type': 'tool_result', 'tool_use_id': ident, 'is_error': bool(error),
                'content': (output if isinstance(output, str) else json.dumps(output, ensure_ascii=False))[:4000]}]}})
        elif kind == 'tool' and state == 'DONE':
            pass
        elif step.get('subagent_info'):
            self.emit({'type': 'agy_subagents', 'info': step['subagent_info']})

    def finish(self, returncode, stderr_tail='', limit_reset=None):
        """The closing result event, written once agy has exited (the quota check may add the reset time)."""
        for index in sorted(self.texts, key=lambda i: (i is None, i if isinstance(i, int) else 0)):
            text = self.texts[index].strip()
            if text:
                self.emit({'type': 'assistant', 'message': {'role': 'assistant',
                                                            'content': [{'type': 'text', 'text': text}]}})
        self.texts = {}
        result = self.result
        if result is None:
            reason = f'agy завершился без итога (код {returncode}): {stderr_tail.strip()[-800:]}'
            if QUOTA_TEXT.search(stderr_tail) and not PER_MINUTE.search(stderr_tail):
                reason = 'usage limit (Antigravity): ' + reason
            self.emit({'type': 'result', 'subtype': 'error_during_execution', 'is_error': True, 'engine': 'agy',
                       'runtime_synthetic': True, 'result': reason, 'uuid': uuid.uuid4().hex,
                       **({'retry_at': limit_reset} if limit_reset else {})})
            return
        status = str(result.get('status') or '')
        ok = status == 'SUCCESS' and returncode == 0
        text = result.get('response') if ok else (result.get('error') or result.get('response') or status)
        text = str(text or '')
        if not ok:
            if status == 'WAITING':
                text = f'agy ждёт подтверждения действия (WAITING), а в фоновом режиме ответить некому: {text}'
            elif QUOTA_TEXT.search(text) and not PER_MINUTE.search(text):
                text = 'usage limit (Antigravity): ' + text
        event = {'type': 'result', 'subtype': 'success' if ok else 'error_during_execution', 'is_error': not ok,
                 'engine': 'agy', 'result': text, 'uuid': uuid.uuid4().hex, 'num_turns': result.get('num_turns'),
                 'duration_ms': int(float(result.get('duration_seconds') or 0) * 1000),
                 'usage': usage_of(result.get('usage')), 'agy_status': status, 'agy_usage': result.get('usage')}
        if ok and result.get('structured_output') is not None:
            event['structured_output'] = result['structured_output']
        if limit_reset and not ok:
            event['retry_at'] = limit_reset
        self.emit(event)

    def quota_refusal(self):
        text = ''
        if self.result is not None and str(self.result.get('status') or '') != 'SUCCESS':
            text = str(self.result.get('error') or self.result.get('response') or '')
        return bool(text) and bool(QUOTA_TEXT.search(text)) and not PER_MINUTE.search(text)


# ---------- the run ----------

def _lock_path(cwd):
    return Path(cwd) / '.agents' / '.agy-run.lock'


SKIP_WORK_ENTRIES = {'.agents', '.agy-images', '.agy-run.lock', '.work', '.git'}


def _isolated_cwd(cwd, command, run_env, stdout):
    """Isolate a shared role cwd (e.g. agent-script-custom, agent-lite/scout) inside the order directory so
    parallel orders on the same account get their own .agents/mcp_config.json, .agy-run.lock and .agy-images."""
    job = run_env.get('CLAUDE_RUNTIME_JOB')
    if not job:
        return str(cwd), None
    job_dir = Path(job).resolve()
    orig = Path(cwd).resolve()
    s = str(orig)
    if s == '/tmp' or s.startswith(('/tmp/', '/var/tmp/')):
        return str(cwd), None
    if orig == job_dir or job_dir in orig.parents:
        return str(cwd), None
    if '/.work/' in s or orig.parent.name in ('videos', '.work'):
        return str(cwd), None
    if not orig.is_dir():
        return str(cwd), None
    slug_part = re.sub(r'[^A-Za-z0-9_.-]+', '-', orig.name).strip('-') or 'work'
    digest = hashlib.sha1(s.encode('utf-8')).hexdigest()[:8]
    suffix = ''
    out_name = getattr(stdout, 'name', '') or ''
    if out_name:
        out_p = Path(out_name)
        if out_p.parent.name == 'lite':
            m = re.fullmatch(r'(b-.+)-\d+', out_p.stem)
            if m:
                suffix = '-' + re.sub(r'[^A-Za-z0-9_.-]+', '-', m.group(1))
    work = job_dir / 'agent' / 'agy-work' / f'{slug_part}-{digest}{suffix}'
    if parse(command).get('--resume') and not work.exists():
        return str(cwd), None
    work.parent.mkdir(parents=True, exist_ok=True)
    own(work.parent)
    work.mkdir(exist_ok=True)
    own(work)
    want = {e.name: e for e in orig.iterdir() if e.name not in SKIP_WORK_ENTRIES and '.prev-' not in e.name}
    for existing in list(work.iterdir()):
        if existing.is_symlink() and existing.name not in want:
            existing.unlink()
    for name, target in want.items():
        link = work / name
        if link.is_symlink():
            if os.readlink(link) == str(target):
                continue
            link.unlink()
        elif link.exists():
            continue
        link.symlink_to(target)
    return str(work), s


def execute(command, *, input=None, stdout, stderr, timeout=None, cwd=None, env=None, **_ignored):
    """claude_run._run's runner for an agy account: the same arguments as subprocess.run, Claude-shaped events in
    stdout. One agy at a time per working folder (its MCP config is a file of the folder)."""
    cwd = str(cwd or os.getcwd())
    run_env = dict(env or {})
    home = run_env.get('AGY_RUNTIME_HOME')
    if not home:
        raise RuntimeError('agy: не передан аккаунт Antigravity')
    account = {'name': run_env.get('CLAUDE_RUNTIME_ACCOUNT') or Path(home).name, 'home': home}
    if not has_login(account):   # without a sign-in agy would wait for one in the browser instead of failing
        raise RuntimeError(f'agy: нет входа в {account["name"]} — bin/agy-login {account["name"]}')
    cwd, source_cwd = _isolated_cwd(cwd, command, run_env, stdout)
    args, mcp, rules, _ = translate(command, cwd, run_env, source_cwd=source_cwd)
    data = message(input, cwd, rules)
    options = parse(command)
    model = model_of(options.get('--model'))
    agents = Path(cwd) / '.agents'
    agents.mkdir(parents=True, exist_ok=True)
    own(agents)
    translator = Translator(stdout, model)
    with _lock_path(cwd).open('a') as lock:
        own(_lock_path(cwd))
        fcntl.flock(lock, fcntl.LOCK_EX)
        config_path = agents / 'mcp_config.json'
        temporary = config_path.with_name(f'.mcp_config.{os.getpid()}.json')
        temporary.write_text(json.dumps(mcp, ensure_ascii=False, indent=1), encoding='utf-8')
        own(temporary)
        os.replace(temporary, config_path)
        stderr.flush()
        error_start = stderr.tell()
        process = subprocess.Popen([str(binary()), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=stderr, cwd=cwd, env=run_env, start_new_session=True, **as_factory())
        expired = threading.Event()

        def kill():
            expired.set()
            try:
                os.killpg(process.pid, signal.SIGTERM)
                time.sleep(10)
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

        timer = threading.Timer(timeout, kill) if timeout else None
        if timer:
            timer.daemon = True
            timer.start()
        try:
            try:
                process.stdin.write(data)
                process.stdin.close()
            except BrokenPipeError:
                pass
            for line in process.stdout:
                translator.feed(line.decode('utf-8', errors='replace'))
            returncode = process.wait()
        finally:
            if timer:
                timer.cancel()
    stderr.flush()
    with open(stderr.name, 'rb') as stream:
        stream.seek(max(error_start, Path(stderr.name).stat().st_size - 4000))
        tail = stream.read().decode('utf-8', errors='replace')
    if expired.is_set():
        translator.emit({'type': 'agy_timeout', 'timeout': timeout})
        raise subprocess.TimeoutExpired(command, timeout)
    reset = None
    if translator.quota_refusal() or (translator.result is None and QUOTA_TEXT.search(tail)
                                      and not PER_MINUTE.search(tail)):
        reset = limit_reset(probe(account, timeout=60))
    translator.finish(returncode, tail, reset)
    ok = translator.result is not None and str(translator.result.get('status') or '') == 'SUCCESS'
    return subprocess.CompletedProcess(command, returncode if (returncode or not ok) else 0)


# ---------- the limits: `agy usage --json` ----------

def _epoch(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) / (1000 if value > 1e12 else 1)
    if isinstance(value, str) and value.strip():
        from datetime import datetime
        try:
            return datetime.fromisoformat(value.strip().replace('Z', '+00:00')).timestamp()
        except ValueError:
            return None
    return None


def _used(item):
    """Used percent of one quota object, whichever way agy writes it."""
    for key, scale, invert in (('used_percent', 1, False), ('usedPercent', 1, False), ('usage_percent', 1, False),
                               ('remaining_percent', 1, True), ('remainingPercent', 1, True),
                               ('utilization', 100, False), ('used_fraction', 100, False),
                               ('usedFraction', 100, False), ('remaining_fraction', 100, True),
                               ('remainingFraction', 100, True)):
        value = item.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = float(value) * scale
            return min(100.0, max(0.0, 100.0 - value if invert else value))
    used, limit = item.get('used'), item.get('limit')
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (used, limit)) and limit > 0:
        return min(100.0, max(0.0, used * 100.0 / limit))
    return None


def windows_of(data):
    """{five_hour | seven_day: {used, resets_at}} from agy's usage report: the most used window of each kind (several
    model groups → the strictest one counts)."""
    found = {}

    def walk(node, path):
        if isinstance(node, dict):
            reset = next((node[k] for k in node if 'reset' in str(k).lower()), None)
            used = _used(node)
            if used is not None:
                label = ' '.join([*path, *[str(v) for v in node.values() if isinstance(v, str)],
                                  *[str(k) for k in node]])
                kind = ('seven_day' if re.search(r'week|7d|7-day|seven', label, re.I) else
                        'five_hour' if re.search(r'5h|5-hour|five|hour|session|rolling|window', label, re.I) else None)
                if kind:
                    old = found.get(kind)
                    if old is None or used > old['used']:
                        found[kind] = {'used': used, 'resets_at': _epoch(reset)}
            for key, value in node.items():
                walk(value, path + [str(key)])
        elif isinstance(node, list):
            for value in node:
                walk(value, path)

    walk(data, [])
    return found


def call(args, env, timeout, cwd='/tmp'):
    """agy with its output captured, as factory: (exit code, stdout, stderr), 124 on timeout. On timeout its whole
    process group goes — agy ignores SIGTERM while it waits for a sign-in, and helpers holding the pipes would keep a
    plain subprocess.run waiting."""
    process = subprocess.Popen([str(binary()), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, cwd=cwd, env=env, start_new_session=True, **as_factory())
    try:
        out, err = process.communicate(timeout=timeout)
        code = process.returncode
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
        out, err = process.communicate()
        code = 124
    return code, out.decode('utf-8', errors='replace'), err.decode('utf-8', errors='replace')


def probe(account, timeout=60):
    """claude_accounts._probe for an agy account: `agy usage --json` (no model turn). Same row shape."""
    now = time.time()
    if not has_login(account):
        return {'error': 'needs_login', 'observed_at': now, 'engine': 'agy'}
    try:
        run_env = base_env(account)
    except (OSError, RuntimeError):
        return {'error': 'check_failed', 'observed_at': now, 'engine': 'agy'}
    try:
        code, out, err = call(['usage', '--json'], run_env, timeout)
    except (OSError, subprocess.SubprocessError):
        return {'error': 'check_failed', 'observed_at': now, 'engine': 'agy'}
    try:
        last = Path(account['home']) / 'usage-last.json'
        last.write_text(json.dumps(
            {'at': now, 'exit': code, 'stdout': out[-20000:], 'stderr': err[-4000:]}, ensure_ascii=False))
        own(last)
    except OSError:
        pass
    if code:
        return {'error': 'needs_login' if NO_LOGIN.search(err + out) else 'check_failed', 'observed_at': now,
                'engine': 'agy'}
    try:
        data = json.loads(out)
    except ValueError:
        return {'error': 'check_failed', 'observed_at': now, 'engine': 'agy'}
    found = windows_of(data)
    return {'windows': found, 'observed_at': now, 'source': 'check', 'quiet': not found, 'engine': 'agy'}


def limit_reset(row):
    """When the exhausted windows of a usage row start over (the latest of them); None if not known."""
    now = time.time()
    times = [w['resets_at'] for w in ((row or {}).get('windows') or {}).values()
             if isinstance(w, dict) and isinstance(w.get('resets_at'), (int, float)) and w['resets_at'] > now
             and (w.get('used') or 0) >= 99.5]
    return max(times) + 60 if times else None


def window_row(row):
    """A probe row in the shape claude_window reads from the Claude limits service."""
    if not isinstance(row, dict) or row.get('error'):
        return {'status': 'error'}
    windows = []
    for kind, minutes in (('five_hour', 300), ('seven_day', 10080)):
        window = (row.get('windows') or {}).get(kind)
        if isinstance(window, dict) and isinstance(window.get('used'), (int, float)):
            windows.append({'window_minutes': minutes, 'used_percent': round(window['used'], 1),
                            'remaining_percent': round(max(0.0, 100 - window['used']), 1),
                            'resets_at': window.get('resets_at')})
    return {'status': 'ok', 'windows': windows}
