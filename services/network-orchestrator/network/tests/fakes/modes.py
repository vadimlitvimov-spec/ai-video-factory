"""File-based carousel/own-broll doubles, without workers, paid steps or network.

Owner 2026-10-12: a carousel at 12:00 and a video at 18:00 MSK; failed
orders get one resume, then reserve donors. The dry run drives advance_all()
once per fake minute, just as a worker would update the real order folder.
MP4s are labelled placeholders: media_prep MUST be replaced in this test.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import zlib
from pathlib import Path

from network import accounts, common, registry

SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
WORD = 'разбор'
MP4 = b'FAKE MP4: dryrun placeholder; use a fake media_prep.\n'


def jobs(mode):
    return common.CAROUSEL_JOBS if mode == 'carousel' else common.OBR_JOBS


def require_sandbox(mode):
    if os.environ.get('NET_FAKE_MODES') != '1':
        raise ValueError('Поддельный режим требует NET_FAKE_MODES=1')
    required = ('NET_DATA', 'NET_CAROUSEL_JOBS' if mode == 'carousel' else 'NET_OBR_JOBS')
    if not all(os.environ.get(key) for key in required):
        raise ValueError('Поддельному режиму нужны явные временные NET_* пути')


def folder(mode, slug, exists=True):
    require_sandbox(mode)
    if not SLUG.fullmatch(slug or ''):
        raise ValueError('Некорректный slug')
    path = jobs(mode) / slug
    if exists and not (path / 'job.json').is_file():
        raise ValueError('Заказ не найден')
    return path


def write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.partial')
    temp.write_bytes(data)
    os.replace(temp, path)


def png():
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('!2I5B', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b'\x00\x44\x88\xcc')) + chunk(b'IEND', b''))


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + '\n')


def touch_clock(path):
    stamp = common.now().timestamp()
    for name in ('job.json', 'log.jsonl'):
        os.utime(path / name, (stamp, stamp))


def call_log(mode, op, slug, **data):
    append(common.DATA / 'fake-modes' / 'calls.jsonl',
           {'at': common.iso(), 'mode': mode, 'op': op, 'slug': slug, **data})


def install():
    """Copy the shebang scripts into the sandbox and make those copies executable."""
    target = common.STATE / 'fake-bin'
    target.mkdir(parents=True, exist_ok=True)
    source = common.CODE / 'network' / 'tests' / 'fakes'
    for name in ('carousel', 'own-broll'):
        shutil.copyfile(source / name, target / name)
        (target / name).chmod(0o755)
    return target


def donor_for_url(url):
    return next((d for d in registry.donors() if d['url'] == url), {})


def start(mode, args, text):
    path = folder(mode, args.slug, exists=False)
    if path.exists():
        raise ValueError('Заказ уже существует')
    donor = donor_for_url(args.url)
    card = accounts.get(args.account) or {}
    stamp = common.iso()
    topic = donor.get('topic') or 'Проверка поддельного режима'
    tools = donor.get('tools') or ['DryrunTool']
    job = {'slug': args.slug, 'url': args.url, 'account': args.account,
           'brand': {'nick': card.get('nick'), 'bio': card.get('bio')},
           'state': 'new' if mode == 'carousel' else 'producing',
           'stage': 'script', 'pipeline': 'lite', 'created': stamp,
           'created_at': stamp, 'updated_at': stamp, 'topic': topic, 'tools': tools,
           'fixture_id': donor.get('id', 'yt:fixture'), 'donor_kind': 'video'}
    if mode == 'own-broll':
        job.update(look_id=args.look_id or card.get('heygen_look_id'),
                   voice_id=args.voice_id or card.get('voice_id'))
    common.write_json(path / 'job.json', job)
    common.write_json(path / '.fake-state.json',
                      {'started_at': stamp, 'calls': 0, 'resumes': 0, 'complete': False})
    common.write_text(path / 'notes' / 'network-brief.md', text)
    if mode == 'own-broll':
        common.write_text(path / 'notes.md', text)
    append(path / 'log.jsonl', {'at': stamp, 'event': 'fake-start'})
    touch_clock(path)
    call_log(mode, 'start', args.slug, url=args.url, account=args.account, brief=text)
    result = {'ok': True, 'slug': args.slug,
              'unit': ('carousel-' if mode == 'carousel' else 'own-broll-') + args.slug}
    if mode == 'carousel':
        result['donor'] = {'ok': True, 'slug': args.slug}
    else:
        result.update(started=stamp, job_dir=str(path), free_gb=99)
    return result


def artifacts(mode, path, job):
    topic, tools = job['topic'], job['tools']
    marker = job['fixture_id']
    links = '\n'.join(f'https://example.invalid/tool/{i}' for i, _ in enumerate(tools))
    if mode == 'carousel':
        slides = [{'n': 1, 'type': 'cover', 'title': topic, 'fixture_id': marker},
                  {'n': 2, 'type': 'item', 'title': tools[0], 'text': topic},
                  {'n': 3, 'type': 'cta', 'word': WORD,
                   'title': f'Пиши «{WORD}» в комментариях'}]
        common.write_json(path / 'slides.json', {'topic': topic, 'tools': tools, 'slides': slides})
        for index in range(1, 4):
            write_bytes(path / 'out' / f'slide-{index:02d}.mp4', MP4)
            write_bytes(path / 'out' / f'slide-{index:02d}.png', png())
        common.write_text(path / 'out' / 'caption.md',
                          f'{topic}\n{tools[0]} помогает решить задачу.\n'
                          f'Пиши «{WORD}» в комментариях — пришлю ссылки.\n#ии #инструменты\n')
        common.write_text(path / 'out' / 'gift.md', f'# {topic}\n\n{links}\n')
        common.write_json(path / 'review' / 'checks.json', {'ok': True, 'errors': []})
    else:
        script = {'topic': topic, 'tools': tools, 'fixture_id': marker,
                  'title': topic, 'narration': f'{tools[0]}: {topic}. Подпишись.',
                  'beats': [{'id': 'intro', 'spoken_text': f'{tools[0]}: {topic}. Подпишись.'}]}
        common.write_json(path / 'script' / 'script.json', script)
        common.write_text(path / 'script' / 'script.md',
                          f'# {topic}\n{marker}\n{tools[0]}: {topic}. Подпишись.\n')
        common.write_text(path / 'script' / 'narration.txt',
                          f"{marker}\n{tools[0]}: {topic}. Подпишись.\n")
        common.write_text(path / 'script' / 'sources.md', links + '\n')
        write_bytes(path / 'delivery' / 'final.mp4', MP4)
        write_bytes(path / 'delivery' / 'final-x1.15.mp4', MP4)
        digest = hashlib.sha256(MP4).hexdigest()
        qa = {'video_sha256': digest, 'media_gate': 'PASS', 'audio_gate': 'PASS'}
        common.write_json(path / 'qa' / 'summary.json', qa)
        common.write_json(path / 'delivery' / 'review.json',
                          {'ok': True, 'video_sha256': digest, 'edition': None,
                           'delivered_at': common.iso(), 'created_at': job['created_at'],
                           'qa': qa, 'critics': {}, 'owner_acceptance': 'pending',
                           'speed': {'file': 'final-x1.15.mp4', 'factor': 1.15,
                                     'sha256': digest, 'source_sha256': digest}})


def advance(mode, slug):
    """One fake worker poll; readiness is reached by minutes OR enabled call count."""
    path = folder(mode, slug)
    counter = common.read_json(path / '.fake-state.json')
    job = common.read_json(path / 'job.json')
    if counter['complete'] or job['state'] in ('stuck', 'stopped'):
        return job
    counter['calls'] += 1
    elapsed = (common.now() - common.parse(counter['started_at'])).total_seconds() / 60
    minutes = int(os.environ.get('NET_FAKE_READY_MINUTES', '3'))
    calls = int(os.environ.get('NET_FAKE_READY_CALLS', '0'))
    due = elapsed >= minutes or (calls > 0 and counter['calls'] >= calls)
    if due:
        stuck = slug in os.environ.get('NET_FAKE_STUCK_SLUGS', '').split(',')
        job.update(state='stuck' if stuck else 'done', updated_at=common.iso(),
                   error='Поддельный сбой заказа' if stuck else None)
        if stuck:
            common.write_json(path / 'agent' / 'last-exit.json',
                              {'finished': common.iso(), 'exit': 1, 'error': job['error']})
        else:
            artifacts(mode, path, job)
            counter['complete'] = True
            common.write_json(path / 'agent' / 'last-exit.json',
                              {'finished': common.iso(), 'exit': 0})
        append(path / 'log.jsonl', {'at': common.iso(), 'event': 'fake-' + job['state']})
    elif job['state'] == 'new':
        job.update(state='producing', updated_at=common.iso())
    common.write_json(path / 'job.json', job)
    common.write_json(path / '.fake-state.json', counter)
    # The fake worker writes timestamps in the same clock the monitors use.
    touch_clock(path)
    return job


def advance_all():
    for mode in ('carousel', 'own-broll'):
        require_sandbox(mode)
        for path in sorted(jobs(mode).glob('*/.fake-state.json')):
            advance(mode, path.parent.name)


def resume(mode, slug, text):
    path = folder(mode, slug)
    job = common.read_json(path / 'job.json')
    counter = common.read_json(path / '.fake-state.json')
    if counter['complete']:
        raise ValueError('Заказ уже готов')
    if mode == 'own-broll' and not text.strip():
        raise ValueError('Нужно сообщение владельца')
    counter.update(started_at=common.iso(), calls=0, resumes=counter['resumes'] + 1)
    job.update(state='producing', updated_at=common.iso(), error=None)
    common.write_json(path / 'job.json', job)
    common.write_json(path / '.fake-state.json', counter)
    (path / 'agent' / 'last-exit.json').unlink(missing_ok=True)
    append(path / 'log.jsonl', {'at': common.iso(), 'event': 'fake-resume'})
    touch_clock(path)
    call_log(mode, 'resume', slug, message=text)
    return {'ok': True, 'slug': slug,
            'unit': ('carousel-' if mode == 'carousel' else 'own-broll-') + slug}


def active_units(pattern='*'):
    units = []
    for mode in ('carousel', 'own-broll'):
        for file in jobs(mode).glob('*/job.json'):
            job = common.read_json(file, {})
            name = mode + '-' + file.parent.name + '.service'
            if job.get('state') in ('new', 'producing') and fnmatch.fnmatch(name, pattern):
                units.append(name)
    return sorted(units)


def execute(mode, argv, stdin=''):
    require_sandbox(mode)
    parser = argparse.ArgumentParser(prog=mode, exit_on_error=False)
    sub = parser.add_subparsers(dest='op', required=True)
    start_parser = sub.add_parser('start')
    if mode == 'carousel':
        start_parser.add_argument('url')
        start_parser.add_argument('slug', nargs='?')
        start_parser.add_argument('--brief-file')
    else:
        start_parser.add_argument('--url', required=True)
        start_parser.add_argument('--slug')
        start_parser.add_argument('--notes-stdin', action='store_true')
        start_parser.add_argument('--look-id')
        start_parser.add_argument('--voice-id')
        start_parser.add_argument('--cta')
        # like own-broll tools/launcher.py: producer._start passes common.video_engine()
        start_parser.add_argument('--engine', choices=('gpt', 'director-claude', 'skill-claude', 'studio-claude'), default='gpt')
    start_parser.add_argument('--account')
    resume_parser = sub.add_parser('resume')
    resume_parser.add_argument('slug')
    if mode == 'own-broll':
        resume_parser.add_argument('--message-stdin', action='store_true')
    status_parser = sub.add_parser('status')
    status_parser.add_argument('slug', nargs='?' if mode == 'carousel' else None)
    sub.add_parser('list')
    sub.add_parser('pump')
    args = parser.parse_args(argv)
    if args.op == 'start':
        args.slug = args.slug or ('fake-' + common.now().strftime('%Y%m%dT%H%M%S'))
        text = (Path(args.brief_file).read_text(encoding='utf-8') if args.brief_file else '') if mode == 'carousel' else (
            stdin if args.notes_stdin else '')
        return start(mode, args, text)
    if args.op == 'resume':
        return resume(mode, args.slug, stdin if mode == 'own-broll' and args.message_stdin else '')
    if args.op in ('list', 'pump') or not args.slug:
        rows = [common.read_json(path) for path in sorted(jobs(mode).glob('*/job.json'))]
        return rows if mode == 'carousel' else {'ok': True, 'jobs': rows, 'parallel': 2, 'queued': []}
    job = advance(mode, args.slug)
    if mode == 'carousel':
        return {**job, 'unit': 'active' if job['state'] == 'producing' else 'inactive', 'events': []}
    return {'ok': True, 'slug': args.slug, 'running': job['state'] == 'producing',
            'state': job, 'queue_position': None, 'question': None,
            'last_result': {'subtype': 'error' if job['state'] == 'stuck' else 'success',
                            'is_error': job['state'] == 'stuck'}, 'report': None}


def main(mode, argv=None, stdin=None):
    argv = sys.argv[1:] if argv is None else argv
    if stdin is None:
        stdin = sys.stdin.read() if any(flag in argv for flag in ('--notes-stdin', '--message-stdin')) else ''
    try:
        result = execute(mode, argv, stdin)
        code = 0
    except (ValueError, OSError, argparse.ArgumentError) as error:
        result, code = {'ok': False, 'error': str(error)}, 1
    except SystemExit:
        result, code = {'ok': False, 'error': 'Некорректные аргументы'}, 1
    print(json.dumps(result, ensure_ascii=False))
    return code
