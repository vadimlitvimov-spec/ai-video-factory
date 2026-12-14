"""Offline stand-in for the two launchers: commands, JSON replies and mode-shaped order files."""
import argparse
import json
import os
import sys
from pathlib import Path

from network import common


def write(path, value):
    if isinstance(value, dict):
        common.write_json(path, value)
    else:
        common.write_text(path, value)
    stamp = common.now().timestamp()
    os.utime(path, (stamp, stamp))


def order(kind, slug, state, url=None, account=None, brief=None):
    root = common.CAROUSEL_JOBS if kind == 'carousel' else common.OBR_JOBS
    job = root / slug
    old = common.read_json(job / 'job.json', {}) or {}
    old.update(slug=slug, url=url or old.get('url'), account=account or old.get('account'),
               created_at=old.get('created_at') or common.iso())
    if kind == 'carousel':
        old.update(state='done' if state == 'ready' else 'stuck' if state == 'failed' else state,
                   note='подставной сбой' if state == 'failed' else None)
    write(job / 'job.json', old)
    if brief is not None:
        write(job / 'notes' / 'network-brief.md', brief)
    if kind == 'carousel' and state in ('ready', 'rendered'):
        write(job / 'slides.json', {'slides': [{'type': 'cover', 'title': 'ИИ'}, {'type': 'cta', 'word': 'КРАБ'}]})
        for n in (1, 2):
            write(job / 'out' / f'slide-{n:02d}.mp4', 'fake mp4')
            write(job / 'out' / f'slide-{n:02d}.png', 'fake png')
        write(job / 'out' / 'caption.md', 'Подпись')
        write(job / 'out' / 'gift.md', 'Подарок')
    if kind == 'video':
        if state == 'queued':
            write(common.OBR_QUEUE / f'{slug}.json', {'slug': slug, 'kind': 'new', 'queued_at': common.iso()})
        elif state == 'ready':
            write(job / 'delivery' / 'review.json', {'qa': {'media_gate': 'PASS', 'audio_gate': 'PASS'},
                                                   'speed': {'factor': 1.15, 'file': 'final-x1.15.mp4'}})
            write(job / 'delivery' / 'final-x1.15.mp4', 'fake fast mp4')
            write(job / 'delivery' / 'final.mp4', 'fake original mp4')
            write(job / 'script' / 'narration.txt', 'Итоговый текст про Claude')
        elif state == 'failed':
            write(job / 'agent' / 'last-exit.json', {'exit': 1, 'finished': common.iso(), 'error': 'подставной сбой'})
        elif state == 'stopped':
            write(job / 'agent' / 'last-exit.json', {'exit': 0, 'finished': common.iso()})


def main(kind):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='op', required=True)
    start = commands.add_parser('start')
    if kind == 'carousel':
        start.add_argument('url')
        start.add_argument('slug')
        start.add_argument('--brief-file', required=True)
    else:
        start.add_argument('--url', required=True)
        start.add_argument('--slug', required=True)
        start.add_argument('--notes-stdin', action='store_true', required=True)
        # like own-broll tools/launcher.py: producer._start passes common.video_engine()
        start.add_argument('--engine', choices=('gpt', 'director-claude', 'skill-claude', 'studio-claude'), default='gpt')
    start.add_argument('--account', required=True)
    resume = commands.add_parser('resume')
    resume.add_argument('slug')
    if kind == 'video':
        resume.add_argument('--message-stdin', action='store_true', required=True)
    args = parser.parse_args()
    text = sys.stdin.read()
    conf = (common.read_json(common.STATE / 'producer-fixture.json', {}) or {}).get(kind, {})
    log = common.STATE / 'producer-commands.jsonl'
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps({'kind': kind, 'args': sys.argv[1:], 'stdin': text}, ensure_ascii=False) + '\n')
    answer = conf.get(args.op + '_answer', 'ok')
    if answer == 'bad-json':
        print('not JSON')
        return 0
    if answer == 'error':
        print(json.dumps({'ok': False, 'error': 'подставная ошибка запуска'}, ensure_ascii=False))
        return 1
    state = conf.get(args.op + '_state', conf.get('state', 'ready'))
    if state != 'keep':
        brief = Path(args.brief_file).read_text(encoding='utf-8') if kind == 'carousel' and args.op == 'start' else text
        order(kind, args.slug, state, getattr(args, 'url', None), getattr(args, 'account', None), brief)
    result = {'ok': True, 'slug': args.slug}
    if kind == 'video' and state == 'queued':
        result.update(queued=True, position=1)
    else:
        result['unit'] = ('carousel-' if kind == 'carousel' else 'own-broll-') + args.slug
    print(json.dumps(result))
    return 0
