"""Validate and run a finite plan of independent asset captures (stdlib only).

API for ``obr assets SLUG --file broll/assets-plan.json``::

    tasks = [
        ["github-page", "SLUG", "--repo", "openai/skills", "--name", "openai-skills"],
        ["page-shot", "SLUG", "--url", "https://example.com", "--name", "example"],
        ["fetch-url", "SLUG", "--url", "https://example.com/logo.png", "--out", "logo.png"],
    ]
    report = run_batch(d, tasks, execute)

``d`` is the existing job directory returned by obr.jobdir. ``execute(argv)``
must run one child obr process with shell=False and a finite timeout, decode
its JSON, and return that dict INCLUDING its boolean ``ok``. Exceptions and
``ok: false`` results become item failures; successful results are preserved.
The callback may run concurrently and owns network/redirect policy and process
cleanup. No shell, DNS lookups, subprocesses, caches, or writes occur here.

A plan is a JSON list of 1..64 argv lists, without the executable. Only full
options are accepted, either --option value or --option=value. Validation of
the entire plan precedes ALL execution; BatchValidationError aborts an invalid
plan. validate_tasks returns a copied, normalized plan for inspection. GitHub
default names are made explicit so API redirects cannot change reserved paths.

run_batch returns {ok, total, succeeded, failed, results}; results stay in plan
order, with one-based index, normalized args, ok, and result (child JSON) or
error. A failed child JSON is retained as result alongside error. The caller
should emit this whole report even if ok is false, not discard it by raising.

Reservations cover files within THIS plan, including logs, metadata and all
possible screenshots. Separate simultaneous batches need caller coordination.
The job tree must not be changed by another writer during preflight/execution.
URL checks here are syntactic and reject known local addresses; the child must
enforce public DNS and redirect destinations at request time.
"""

import ipaddress
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

MAX_TASKS = 64
MAX_WORKERS = 4
MAX_ARGS = 32
MAX_ARG_LENGTH = 4096
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}')
OPTIONS = {
    'github-page': {'--repo', '--name'},
    'page-shot': {'--url', '--name', '--find', '--width', '--theme'},
    'fetch-url': {'--url', '--out', '--purpose'},
}
REQUIRED = {
    'github-page': {'--repo'},
    'page-shot': {'--url', '--name'},
    'fetch-url': {'--url', '--out'},
}


class BatchValidationError(ValueError):
    """Invalid plan; no tasks have been launched."""


def _url(value):
    try:
        u = urlsplit(value)
        if (u.scheme != 'https' or not value.startswith('https://') or not u.hostname
                or u.username is not None or u.password is not None or u.port == 0
                or '\\' in value or any(c.isspace() for c in value)):
            raise ValueError('expected an HTTPS URL without credentials or whitespace')
        host = u.hostname.rstrip('.').lower()
        if '%' in host or host == 'localhost' or host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('local hosts are not allowed')
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            # Numeric legacy IPv4 spellings (127.1, 2130706433, 0x7f000001)
            # can resolve locally despite not being accepted by ip_address.
            if ('.' not in host or re.fullmatch(r'[0-9.]+', host)
                    or all(re.fullmatch(r'(?:0x[0-9a-f]+|[0-9]+)', p) for p in host.split('.'))
                    or not re.fullmatch(r'[a-z0-9.-]+', host)
                    or any(not p or p.startswith('-') or p.endswith('-') for p in host.split('.'))):
                raise ValueError('expected a public DNS hostname or IP address')
        else:
            mapped = getattr(address, 'ipv4_mapped', None)
            if not address.is_global or (mapped is not None and not mapped.is_global):
                raise ValueError('non-public IP addresses are not allowed')
    except ValueError as error:
        raise BatchValidationError(f'--url: {error}') from error


def _out(value):
    # Strict portable relative paths also exclude Windows drives, UNC, ADS,
    # percent-encoded traversal, dot segments and trailing-dot aliases.
    parts = value.split('/')
    if len(value) > 240 or any(
        not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', p)
        or p.endswith('.') or re.fullmatch(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])', p.split('.')[0])
        for p in parts
    ):
        raise BatchValidationError('--out must be a safe relative path inside broll/assets')
    return 'broll/assets/' + value


def _parse(slug, task):
    if (not isinstance(task, list) or not 2 <= len(task) <= MAX_ARGS
            or not all(isinstance(a, str) and len(a) <= MAX_ARG_LENGTH
                       and not any(ord(c) < 32 or ord(c) == 127 for c in a) for a in task)):
        raise BatchValidationError(f'each task must be an argv list of 2..{MAX_ARGS} bounded strings')
    command = task[0]
    if command not in OPTIONS:
        raise BatchValidationError('only github-page, page-shot and fetch-url are allowed')
    if task[1] != slug:
        raise BatchValidationError(f'every task must use the same slug: {slug}')
    options, i = {}, 2
    while i < len(task):
        flag, equals, value = task[i].partition('=')
        if flag not in OPTIONS[command]:
            raise BatchValidationError(f'option not allowed for {command}: {flag}')
        if not equals:
            i += 1
            if i == len(task) or task[i].startswith('--'):
                raise BatchValidationError(f'missing value for {flag}')
            value = task[i]
        if flag in options and flag != '--find':
            raise BatchValidationError(f'duplicate option: {flag}')
        options.setdefault(flag, []).append(value)
        i += 1
    missing = REQUIRED[command] - options.keys()
    if missing:
        raise BatchValidationError('missing required options: ' + ', '.join(sorted(missing)))
    values = {k: v[0] for k, v in options.items()}
    if '--url' in values:
        _url(values['--url'])
    if command == 'fetch-url':
        outputs = [_out(values['--out'])]
    else:
        if command == 'github-page':
            repo = values['--repo']
            if not REPO.fullmatch(repo) or repo.split('/')[1] in ('.', '..'):
                raise BatchValidationError('--repo must be owner/repo without traversal')
            name = values.get('--name', repo.split('/')[1].lower().replace('.', '-'))
            options['--name'] = [name]
            folder, shots = 'github', ['narrow', 'wide']
        else:
            name = values['--name']
            width = values.get('--width', '500')
            if not re.fullmatch(r'[0-9]{3,4}', width) or not 360 <= int(width) <= 1440:
                raise BatchValidationError('--width must be 360..1440')
            if values.get('--theme', 'light') not in ('light', 'dark'):
                raise BatchValidationError('--theme must be light or dark')
            phrases = options.get('--find', [])
            if len(phrases) > 6 or any(not 1 <= len(p.strip()) <= 120 for p in phrases):
                raise BatchValidationError('--find accepts up to 6 phrases of 1..120 characters')
            folder, shots = 'pages', ['top'] + [f'at-{n}' for n in range(1, 7)]
        if not NAME.fullmatch(name):
            raise BatchValidationError('--name must match [a-z0-9][a-z0-9_-]{0,40}; set it explicitly if needed')
        prefix = f'broll/assets/{folder}/{name}'
        outputs = [prefix + '.json', f'logs/{command}-{name}.log']
        outputs += [f'{prefix}-{shot}{marked}.png' for shot in shots for marked in ('', '-marked')]
    argv = [command, slug]
    for flag, entries in options.items():
        for value in entries:
            # argparse otherwise mistakes a phrase beginning with '-' for an option.
            argv.extend([flag + '=' + value] if value.startswith('-') else [flag, value])
    return argv, outputs


def _check_path(d, relative):
    path = d
    for part in relative.split('/'):
        path = path / part
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise BatchValidationError(f'linked output path is not allowed: {relative}')
        if path.exists():
            if path != d / relative and not path.is_dir():
                raise BatchValidationError(f'output parent is not a directory: {relative}')
            if path == d / relative and (not path.is_file() or path.stat().st_nlink > 1):
                raise BatchValidationError(f'output must be an ordinary unlinked file: {relative}')
    if not path.resolve().is_relative_to(d):
        raise BatchValidationError(f'output escapes the job directory: {relative}')


def validate_tasks(d, tasks):
    """Return copied, normalized argv lists, or raise before any execution."""
    d = Path(d)
    slug = d.name
    if not SLUG.fullmatch(slug) or not d.is_dir() or d.is_symlink() or getattr(d, 'is_junction', lambda: False)():
        raise BatchValidationError('d must be an existing job directory with a valid slug')
    d = d.resolve()
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_TASKS:
        raise BatchValidationError(f'tasks must be a finite list of 1..{MAX_TASKS} argv lists')
    prepared, reserved = [], {}
    for index, task in enumerate(tasks, 1):
        try:
            argv, outputs = _parse(slug, task)
            for output in outputs:
                key = output.casefold()
                for other, owner in reserved.items():
                    if key == other or key.startswith(other + '/') or other.startswith(key + '/'):
                        raise BatchValidationError(f'output collision with task {owner}: {output}')
                _check_path(d, output)
                reserved[key] = index
            prepared.append(argv)
        except (ValueError, OSError, RuntimeError) as error:
            raise BatchValidationError(f'task {index}: {error}') from error
    return prepared


def run_batch(d, tasks, execute, *, max_workers=MAX_WORKERS):
    """Run a fully validated plan with 1..4 workers; retain every item outcome."""
    if type(max_workers) is not int or not 1 <= max_workers <= MAX_WORKERS:
        raise BatchValidationError(f'max_workers must be an integer in 1..{MAX_WORKERS}')
    if not callable(execute):
        raise BatchValidationError('execute must be callable')
    prepared = validate_tasks(d, tasks)

    def capture(item):
        index, args = item
        row = {'index': index, 'args': args, 'ok': False}
        try:
            result = execute(list(args))
            if not isinstance(result, dict) or type(result.get('ok')) is not bool:
                raise ValueError('execute must return child JSON with a boolean ok')
            row.update(ok=result['ok'], result=result)
            if not result['ok']:
                row['error'] = str(result.get('error') or result.get('message') or 'asset capture failed')
        except Exception as error:
            row['error'] = f'{type(error).__name__}: {error}'[:2000]
        return row

    with ThreadPoolExecutor(max_workers=min(max_workers, len(prepared)), thread_name_prefix='asset-batch') as pool:
        results = list(pool.map(capture, enumerate(prepared, 1)))
    succeeded = sum(row['ok'] for row in results)
    return {'ok': succeeded == len(results), 'total': len(results), 'succeeded': succeeded,
            'failed': len(results) - succeeded, 'results': results}
