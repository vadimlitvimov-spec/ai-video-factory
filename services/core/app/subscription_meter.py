"""Best-effort account-limit observations around existing factory Codex calls.

Only account/rateLimits/read is requested. This module never starts a model turn,
changes factory state, or turns an unavailable measurement into zero usage.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time
from uuid import UUID, uuid4


JOBS_ROOT = Path('/srv/video-factory/projects/factory-jobs')
LEDGER_ROOT = Path('/srv/video-factory/projects/subscription-usage')
RPC_TIMEOUT = 3.0
RESET_DRIFT_SECONDS = 60
ENV_KEYS = {'PATH', 'HOME', 'LANG', 'LC_ALL', 'TMPDIR', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'CODEX_HOME'}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalize_limits(result):
    """Return only public limit measurements, never raw RPC/auth data."""
    if not isinstance(result, dict):
        return []
    sources = result.get('rateLimitsByLimitId')
    if isinstance(sources, dict) and sources:
        entries = list(sources.items())
    else:
        value = result.get('rateLimits')
        entries = [(value.get('limitId') or 'codex', value)] if isinstance(value, dict) else []
    buckets = []
    for key, value in entries:
        if not isinstance(value, dict):
            continue
        limit_id = value.get('limitId') or key
        if not isinstance(limit_id, str) or not 0 < len(limit_id) <= 128:
            continue
        for window in ('primary', 'secondary'):
            raw = value.get(window)
            if not isinstance(raw, dict):
                continue
            used, minutes, resets = (raw.get(k) for k in ('usedPercent', 'windowDurationMins', 'resetsAt'))
            valid = (_number(used) and 0 <= used <= 100 and _number(minutes)
                     and minutes > 0 and _number(resets) and resets > 0)
            buckets.append({'limit_id':limit_id, 'window':window, 'status':'ok' if valid else 'unavailable',
                            'used_percent':used if _number(used) and 0 <= used <= 100 else None,
                            'window_minutes':minutes if _number(minutes) and minutes > 0 else None,
                            'resets_at':resets if _number(resets) and resets > 0 else None})
    return buckets


def _rpc_limits(executable, env, timeout=RPC_TIMEOUT):
    """A short-lived stdio client; a single deadline includes startup and both RPCs."""
    # Reserve cleanup time inside the worker's three-second observation budget.
    deadline = time.monotonic() + max(.01, timeout-.2)
    command = [str(executable), 'app-server', '--listen', 'stdio://']
    process = None
    selector = selectors.DefaultSelector()
    buffered = b''
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        selector.register(process.stdout, selectors.EVENT_READ)

        def send(value):
            process.stdin.write((json.dumps(value)+'\n').encode())
            process.stdin.flush()

        def reply(identifier):
            nonlocal buffered
            while True:
                while b'\n' in buffered:
                    line, buffered = buffered.split(b'\n', 1)
                    data = json.loads(line)
                    if not isinstance(data, dict):
                        continue
                    if data.get('id') == identifier:
                        if data.get('error') or 'result' not in data:
                            raise RuntimeError('limit_rpc_unavailable')
                        return data['result']
                remaining = deadline-time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError('limit_rpc_timeout')
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError('limit_rpc_closed')
                buffered += chunk
                if len(buffered) > 262144:
                    raise RuntimeError('limit_rpc_oversized')

        send({'id':1, 'method':'initialize', 'params':{
            'clientInfo':{'name':'factory_subscription_meter', 'version':'1'},
            'capabilities':{'experimentalApi':True}}})
        reply(1)
        send({'method':'initialized', 'params':{}})
        send({'id':2, 'method':'account/rateLimits/read', 'params':{}})
        return reply(2)
    finally:
        selector.close()
        if process is not None:
            # No graceful five-second shutdown on the production path.
            if process.poll() is None:
                try:
                    if os.name == 'posix':
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                except ProcessLookupError:
                    pass
            try:
                process.wait(timeout=.2)
            except subprocess.TimeoutExpired:
                pass
            for stream in (process.stdin, process.stdout):
                if stream:
                    stream.close()


def _snapshot(executable, env):
    start = time.monotonic()
    try:
        buckets = normalize_limits(_rpc_limits(executable, env))
        status = 'ok' if any(b['status'] == 'ok' for b in buckets) else 'unavailable'
    except TimeoutError:
        buckets, status = [], 'timeout'
    except Exception:
        # Provider errors can contain auth context. Never log their text.
        buckets, status = [], 'unavailable'
    return {'status':status, 'observed_at':_now(), 'seconds':round(time.monotonic()-start, 3),
            'buckets':buckets}


def _identity(home):
    try:
        value = json.loads((Path(home)/'auth.json').read_text(encoding='utf-8'))
        identity = (value.get('tokens') or {}).get('account_id')
        if isinstance(identity, str) and identity:
            return hashlib.sha256(identity.encode()).hexdigest()
    except Exception:
        pass
    return None


def _target(argv, directory, env):
    if not isinstance(argv, (list, tuple)) or len(argv) < 2:
        return None
    if Path(str(argv[0])).name not in ('codex', 'codex.exe') or argv[1] != 'exec':
        return None
    if not env or not env.get('CODEX_HOME'):
        return None
    relative = Path(directory).resolve().relative_to(JOBS_ROOT.resolve())
    if len(relative.parts) < 2:
        return None
    job_id = str(UUID(relative.parts[0]))
    if job_id != relative.parts[0]:
        return None
    home = Path(env['CODEX_HOME'])
    route = {'codex-primary':'primary', 'codex-secondary':'secondary'}.get(home.name, 'unknown')
    return job_id, route, home


def _persist(path, record):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    temporary = path.with_suffix('.'+uuid4().hex+'.tmp')
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(record, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def measured_call(argv, directory, env=None):
    """Observe an existing call, preserving its exception and result unchanged.

The yielded record is private. Public projections must omit identity hashes and
must flag parallel account activity, resets, missing readings and integer
resolution; these are account changes, not itemized provider billing.
"""
    record = path = None
    try:
        target = _target(argv, directory, env)
        if target:
            job_id, route, home = target
            safe_env = {k:v for k,v in env.items() if k in ENV_KEYS}
            identifier = uuid4().hex
            path = LEDGER_ROOT/job_id/(identifier+'.json')
            identity = _identity(home)
            before = _snapshot(argv[0], safe_env)
            identity_after_read = _identity(home)
            record = {'schema_version':1, 'id':identifier, 'job_id':job_id, 'route':route,
                      'account_sha256':identity, 'account_sha256_after':None,
                      'account_changed':identity != identity_after_read,
                      'started_at':_now(), 'ended_at':None, 'call_status':'running',
                      'before':before, 'after':{'status':'pending', 'observed_at':None, 'buckets':[]}}
            _persist(path, record)
    except Exception:
        # A broken meter must not block, retry or cancel the actual request.
        record = path = None
    try:
        yield record
    except BaseException:
        if record is not None:
            record['call_status'] = 'interrupted'
        raise
    finally:
        if record is not None:
            try:
                record['ended_at'] = _now()
                record['after'] = _snapshot(argv[0], safe_env)
                record['account_sha256_after'] = _identity(home)
                record['account_changed'] = (record['account_changed'] or
                    record['account_sha256'] != record['account_sha256_after'])
                if record['call_status'] == 'running':
                    record['call_status'] = 'finished'
                _persist(path, record)
            except Exception:
                pass
