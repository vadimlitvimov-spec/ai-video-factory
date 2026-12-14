"""Reported primary and per-model token usage; no conversion to subscription quota."""
import json
import os
import tempfile
import time
from pathlib import Path

KEYS = ('input', 'cached_input', 'output', 'reasoning')


def zero():
    return dict.fromkeys(KEYS, 0)


def count(value):
    try:
        return max(0, int(value or 0))
    except (ValueError, TypeError, OverflowError):
        return 0


def normalized(usage, model=False):
    usage = usage if isinstance(usage, dict) else {}
    cached = count(usage.get('cacheReadInputTokens' if model else 'cache_read_input_tokens'))
    return {'input': count(usage.get('inputTokens' if model else 'input_tokens')) + cached +
                    count(usage.get('cacheCreationInputTokens' if model else 'cache_creation_input_tokens')),
            'cached_input': cached,
            'output': count(usage.get('outputTokens' if model else 'output_tokens')),
            'reasoning': count(usage.get('thinkingTokens')) if model else
                         count((usage.get('output_tokens_details') or {}).get('thinking_tokens'))}


def add(target, values):
    for key in KEYS:
        target[key] += values.get(key, 0)


def empty():
    return {'primary_tokens': zero(), 'auxiliary_tokens': zero(), 'model_usage': {},
            'model_usage_scope': 'session_cumulative', 'model_usage_snapshots': [],
            'model_usage_delta': {}, 'usage_notes': []}


def result(out, event):
    primary = normalized(event.get('usage'))
    add(out['primary_tokens'], primary)
    add(out['tokens'], primary)
    models = event.get('modelUsage')
    snapshot = {}
    if isinstance(models, dict):
        for name, usage in models.items():
            if not isinstance(usage, dict):
                continue
            tokens = normalized(usage, model=True)
            snapshot[name] = {**tokens, 'web_search_requests': count(usage.get('webSearchRequests'))}
    if snapshot:
        out['model_usage'].update(snapshot)
        out['model_usage_snapshots'].append({'session_id': event.get('session_id'),
                                           'uuid': event.get('uuid'), 'models': snapshot})


def reconcile(summary, baselines, resumed=False):
    """modelUsage persists across --resume; subtract the session's last known snapshot."""
    deltas, notes = {}, list(summary.get('usage_notes', []))
    for snapshot in summary.get('model_usage_snapshots', []):
        sid, models = snapshot['session_id'], snapshot['models']
        previous = baselines.get(sid) if sid else None
        if previous is None and resumed:
            notes.append('Previous modelUsage snapshot unavailable for resumed session; primary usage retained')
        else:
            previous = previous or {}
            for name, values in models.items():
                old = previous.get(name, {})
                row = deltas.setdefault(name, {**zero(), 'web_search_requests': 0})
                if any(values.get(k, 0) < old.get(k, 0) for k in row):
                    notes.append('Model counter decreased; primary usage retained for this snapshot')
                    continue
                for key in row:
                    row[key] += values.get(key, 0) - old.get(key, 0)
        if sid:
            baselines[sid] = {**(previous or {}), **models}
    reported = zero()
    for row in deltas.values():
        add(reported, row)
    primary = summary.get('primary_tokens', summary['tokens'])
    complete = {k: max(primary[k], reported[k]) for k in KEYS}
    if deltas and any(reported[k] < primary[k] for k in KEYS):
        notes.append('Model breakdown is partial; primary usage retained where larger')
    return {'tokens': complete, 'auxiliary_tokens': {k: complete[k]-primary[k] for k in KEYS},
            'model_usage_delta': deltas, 'usage_notes': list(dict.fromkeys(notes))}


def apply_accounting(out, event):
    additional = event.get('auxiliary_tokens') or {}
    add(out['tokens'], additional)
    add(out['auxiliary_tokens'], additional)
    for name, values in (event.get('model_usage_delta') or {}).items():
        row = out['model_usage_delta'].setdefault(name, {**zero(), 'web_search_requests': 0})
        add(row, values)
        row['web_search_requests'] += values.get('web_search_requests', 0)
    for note in event.get('usage_notes') or []:
        if note not in out['usage_notes']:
            out['usage_notes'].append(note)


def fields(summary):
    return {key: summary[key] for key in empty() if key in summary}


def write_call(root, summary, *, account: str, model, effort, seconds, log, offset, resumed=False):
    """Shared order ledger for all roles, including nested critic subprocesses and retries."""
    import fcntl
    root = Path(root)
    folder = root / 'agent'
    folder.mkdir(exist_ok=True)
    path = folder / 'claude-usage.json'
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.exists() else {'version': 2, 'calls': {}, 'sessions': {}}
        # The same log slice can be reprocessed safely. A resumed slice has a new offset.
        key = f'{Path(log).resolve()}:{offset}'
        if key in data['calls']:
            return data
        actual = reconcile(summary, data.setdefault('sessions', {}), resumed=resumed)
        data['calls'][key] = {'at': time.time(), 'account': account, 'model': model, 'effort': effort,
                             'seconds': round(seconds, 1), 'log': str(log), 'offset': offset,
                             'failed': summary['failed'], **fields(summary), **actual}
        data['tokens'] = zero()
        data['primary_tokens'] = zero()
        data['auxiliary_tokens'] = zero()
        data['model_usage'] = {}
        for call in data['calls'].values():
            for field in ('tokens', 'primary_tokens', 'auxiliary_tokens'):
                add(data[field], call.get(field, {}))
            for name, usage in call.get('model_usage_delta', {}).items():
                row = data['model_usage'].setdefault(name, {**zero(), 'web_search_requests': 0})
                add(row, usage)
                row['web_search_requests'] += usage.get('web_search_requests', 0)
        data['updated_at'] = time.time()
        data['model_usage_scope'] = 'sum_of_session_deltas'
        data['quota_note'] = 'Tokens are reported usage, not subscription quota percentages. Quota is read separately.'
        fd, temp = tempfile.mkstemp(dir=folder, prefix='.claude-usage-', suffix='.json')
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=1)
                stream.write('\n')
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        return data
