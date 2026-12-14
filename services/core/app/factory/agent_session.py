"""Persistent, fenced Codex turns for the producer's structured media tools.

The model chooses actions; the caller validates and executes them. This transport
never enables a shell, credentials, arbitrary MCP tools, or paid provider calls.
"""
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import UUID, uuid4

from .codex import HTTPS_CONFIG_ARGS, RoleError, failure_category, output_schema
from .contracts import digest
from .files import atomic_json, verified
from .process import run


DISABLED = (
    'shell_tool', 'unified_exec', 'apps', 'browser_use', 'computer_use',
    'image_generation', 'plugins', 'remote_plugin', 'hooks', 'multi_agent', 'skill_search',
)


def _private_json(path, value):
    atomic_json(path, value)
    path.chmod(0o600)


def _events(stdout):
    thread_id = None
    usage = {}
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(event, dict):
            continue
        if event.get('type') == 'thread.started':
            value = event.get('thread_id')
            try:
                thread_id = str(UUID(value))
            except (ValueError, TypeError, AttributeError):
                pass
        if event.get('type') == 'turn.completed' and isinstance(event.get('usage'), dict):
            usage = event['usage']
    return thread_id, usage


def execute_turn(claim, base, directory, cancel, *, schema_type, prompt, images,
                 session_path, timeout=480):
    """Return one validated decision and usage; never retry a model turn here.

The caller supplies its complete durable producer state in every prompt so a
different account/model can start a fresh thread without losing media decisions.
Raw streams and thread metadata stay in the job's private server directory.
"""
    base, directory, session_path = Path(base).resolve(), Path(directory).resolve(), Path(session_path)
    if not session_path.is_absolute():
        raise ValueError('Producer session checkpoint must use an absolute path')
    session_path = session_path.resolve()
    if not directory.is_relative_to(base) or not session_path.is_relative_to(base):
        raise ValueError('Producer transport paths must remain inside the current job')
    if not isinstance(prompt, str) or not prompt.strip() or not 0 < timeout <= 720:
        raise ValueError('Producer turn requires a prompt and timeout within 720 seconds')
    if cancel.is_set():
        raise RuntimeError('lease_lost')
    spec = claim['spec']
    model, effort = spec['model'], spec['effort']
    account_home = claim.get('account_home')
    if not account_home or not model:
        raise RoleError('configuration', 'Producer turn requires its leased model account')
    home_hash = hashlib.sha256(str(Path(account_home).resolve()).encode()).hexdigest()
    image_paths = [verified(base, ref) for ref in images]
    schema = output_schema(schema_type)
    binding = digest({'prompt':prompt, 'images':images, 'schema':schema, 'model':model, 'effort':effort})
    directory.mkdir(parents=True, exist_ok=True)
    directory.chmod(0o700)
    response_path = directory/'validated-response.json'
    binding_path = directory/'turn-binding.json'
    # A worker can die after receiving a decision but before applying its tool.
    # Reusing the exact saved response prevents a duplicate model request.
    if response_path.exists():
        saved_binding = json.loads(binding_path.read_text(encoding='utf-8'))
        if saved_binding.get('sha256') != binding:
            raise ValueError('Saved producer turn belongs to different inputs')
        data = schema_type.model_validate(json.loads(response_path.read_text(encoding='utf-8'))).model_dump()
        return data, {'model_calls':0, 'model_seconds':0.0, 'saved_turn_reused':True}
    if binding_path.exists() and json.loads(binding_path.read_text(encoding='utf-8')).get('sha256') != binding:
        raise ValueError('Producer turn directory belongs to different inputs')

    state = json.loads(session_path.read_text(encoding='utf-8')) if session_path.exists() else {}
    # A hard worker/process kill bypasses finally. Recover the durable event
    # stream recorded before the interruption, including the first thread ID.
    if state.get('last_outcome') == 'running' and state.get('last_request'):
        prior_request = (base/state['last_request']).resolve()
        if not prior_request.is_relative_to(base):
            raise ValueError('Producer request journal escapes the current job')
        prior_stream = prior_request/'process.stdout'
        if prior_stream.exists():
            recovered_thread, _ = _events(prior_stream.read_text(encoding='utf-8', errors='replace'))
            if recovered_thread:
                state['thread_id'] = recovered_thread
        state['last_outcome'] = 'interrupted'
    previous_thread = state.get('thread_id')
    if previous_thread:
        try:
            previous_thread = str(UUID(previous_thread))
        except (ValueError, TypeError, AttributeError) as error:
            raise RoleError('configuration', 'Producer session checkpoint has an invalid thread ID') from error
    resume = bool(previous_thread and state.get('account_home_sha256') == home_hash and state.get('model') == model)
    mode = 'resume' if resume else 'new_thread_from_checkpoint' if state else 'new_thread'
    if not resume:
        history = list(state.get('previous_sessions', []))
        if previous_thread:
            history.append({k:state.get(k) for k in ('thread_id','account_home_sha256','model','turns')})
        state = {'thread_id':None, 'account_home_sha256':home_hash, 'model':model,
                 'turns':0, 'previous_sessions':history}
    state.update(last_turn_binding=binding, last_outcome='running', last_mode=mode,
                 attempts=state.get('attempts',0)+1)
    request_directory = directory/('request-'+uuid4().hex)
    request_directory.mkdir(mode=0o700)
    state['last_request'] = request_directory.relative_to(base).as_posix()
    _private_json(session_path, state)
    schema_path, final_path = request_directory/'schema.json', request_directory/'role.json'
    _private_json(schema_path, schema)
    _private_json(binding_path, {'sha256':binding, 'mode':mode, 'images':images})
    prompt_path = request_directory/'prompt.txt'
    prompt_path.write_text(prompt, encoding='utf-8')
    prompt_path.chmod(0o600)

    cmd = ['codex', 'exec']
    if resume:
        cmd += ['resume']
    cmd += ['--ignore-user-config', '--ignore-rules', '--skip-git-repo-check',
            '--model', model, '-c', 'model_reasoning_effort="'+effort+'"',
            '-c', 'web_search="disabled"', '-c', 'sandbox_mode="read-only"',
            '--json', '--output-schema', str(schema_path), '--output-last-message', str(final_path)]
    cmd += HTTPS_CONFIG_ARGS
    if not resume:
        cmd += ['--sandbox', 'read-only', '--color', 'never']
    for feature in DISABLED:
        cmd += ['--disable', feature]
    for path in image_paths:
        cmd += ['--image', str(path)]
    # Terminate image arguments before the positional session ID/stdin prompt.
    cmd += ['--'] + ([previous_thread] if resume else []) + ['-']
    env = {k:v for k,v in os.environ.items() if k in
           {'PATH','HOME','LANG','LC_ALL','TMPDIR','SSL_CERT_FILE','SSL_CERT_DIR'}}
    env['CODEX_HOME'] = str(account_home)
    started = time.monotonic()
    stdout = ''
    exit_code = None
    outcome = 'failed'
    used = {}
    try:
        exit_code, stdout, stderr = run(cmd, request_directory, timeout, cancel, stdin=prompt, env=env)
        thread_id, used = _events(stdout)
        if thread_id:
            state['thread_id'] = thread_id
        if exit_code or not final_path.is_file():
            category = failure_category(stdout+stderr, account_home)
            if category == 'configuration':
                raise RoleError(category, 'Codex configuration: invalid_json_schema; fix the producer schema')
            raise RoleError(category, f'Codex {category}; exit={exit_code}; inspect protected producer logs')
        if cancel.is_set():
            raise RuntimeError('lease_lost')
        if not state.get('thread_id'):
            raise RoleError('configuration', 'Persistent producer response omitted its thread ID')
        data = schema_type.model_validate(json.loads(final_path.read_text(encoding='utf-8'))).model_dump()
        state['turns'] = state.get('turns',0)+1
        outcome = 'succeeded'
        _private_json(response_path, data)
    finally:
        # process.run leaves partial JSONL on disk even if cancellation/timeout
        # raises. Keep the original thread instead of accidentally starting over.
        stream = request_directory/'process.stdout'
        if stream.exists():
            stdout = stream.read_text(encoding='utf-8', errors='replace')
        thread_id, parsed_usage = _events(stdout)
        if thread_id:
            state['thread_id'] = thread_id
        used = parsed_usage or used
        elapsed = round(time.monotonic()-started,3)
        state['last_outcome'] = outcome
        state['last_elapsed_seconds'] = elapsed
        _private_json(session_path, state)
        usage = dict(used, model_calls=1, model_seconds=elapsed, session_mode=mode,
                     session_resumed=resume)
        usage_record = {'usage':usage, 'model':model, 'effort':effort,
            'route':claim.get('route'), 'returncode':exit_code, 'outcome':outcome,
            'images':len(image_paths), 'wire_schema':schema_type.__name__}
        _private_json(request_directory/'usage.json', usage_record)
        _private_json(directory/'usage.json', usage_record)
        for name in ('process.stdout','process.stderr','role.json'):
            path = request_directory/name
            if path.exists():
                path.chmod(0o600)
    return data, usage
