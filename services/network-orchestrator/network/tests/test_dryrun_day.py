"""A whole Moscow day through the public network interfaces, without the network.

Owner 2026-10-12: one carousel and one video per active account; publish at
12:00/18:00, keep disconnected accounts held, resume before using reserves.
The integration cases skip ONLY when required modules are absent. The doubles
follow the real mode artifacts, Codex schemas and all formats of each kind.
"""
import contextlib
import datetime as dt
import html
import importlib
import importlib.util
import json
import os
import socket
import subprocess
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from network import accounts, common, registry
from network.tests import util
from network.tests.fakes import modes
from network.tests.fakes.offline import Offline

REQUIRED = ('donor_screen', 'topics', 'planner', 'producer', 'publisher',
            'media_prep', 'captions', 'monitors', 'notify')
MISSING = tuple(name for name in REQUIRED if importlib.util.find_spec('network.' + name) is None)
DAY = '2026-10-13'
EVENT_LEVELS = {
    'donor_shortage': 'warn', 'order_failed': 'error', 'order_retry': 'info',
    'order_late': 'warn', 'published': 'info', 'publish_failed': 'error',
    'held_no_access': 'info', 'limit_high': 'warn', 'disk_low': 'warn',
    'order_stuck': 'warn',
}
CAROUSELS = (
    ('NotebookLM', 'Сводки PDF для учёбы'),
    ('Perplexity', 'Поиск фактов и источников'),
    ('Elicit', 'Отбор научных исследований'),
    ('Consensus', 'Проверка выводов публикаций'),
)
VIDEOS = (
    ('Runway', 'Видеомонтаж из текстового запроса'),
    ('Kling', 'Анимация портрета с движением камеры'),
    ('Luma', 'Реконструкция пространственной сцены'),
    ('Pika', 'Стилизация фрагмента мультфильма'),
)


class Sandbox(util.NetTest):
    now = '2026-10-13T00:00:00+00:00'  # 03:00 MSK

    def setUp(self):
        # Restore extra NET_* variables as well as those already handled by NetTest.
        self.addCleanup(common.reload)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        super().setUp()
        binary_dir = modes.install()
        os.environ.update({
            'NET_CAROUSEL_BIN': str(binary_dir / 'carousel'),
            'NET_OBR_BIN': str(binary_dir / 'own-broll'),
            'NET_CAROUSEL_CODE': str(common.DATA / 'fake-code' / 'carousel'),
            'NET_OBR_CODE': str(common.DATA / 'fake-code' / 'own-broll'),
            'NET_YTDLP': str(common.DATA / 'blocked-yt-dlp'),
            'NET_FAKE_MODES': '1', 'NET_FAKE_PLATFORMS': '1', 'NET_DRY_RUN': '1',
            'NET_FAKE_READY_MINUTES': '3', 'NET_FAKE_READY_CALLS': '0',
            'NET_FAKE_STUCK_SLUGS': '', 'PYTHONPATH': str(common.CODE),
        })
        common.reload()
        self.clock(common.at_msk(DAY, '03:00'))
        self.brief = common.DATA / 'fixture-brief.md'
        common.write_text(self.brief, 'Аккаунт: @dryrun. Новый разбор ИИ, не повторяй инструменты.\n')

    def clock(self, instant):
        common.set_now(instant)
        # Subprocesses see the same clock; common.set_now alone is process-local.
        os.environ['NET_NOW'] = common.iso()

    def cli(self, mode, *args, text='', expected=0):
        binary = common.CAROUSEL_BIN if mode == 'carousel' else common.OBR_BIN
        result = subprocess.run([str(binary), *args], input=text, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def start_args(self, mode, slug):
        url = 'https://youtu.be/dryc0000001'
        if mode == 'carousel':
            return ('start', url, slug, '--account', 'miss', '--brief-file', str(self.brief))
        return ('start', '--url', url, '--slug', slug, '--account', 'miss', '--notes-stdin')

    def calls(self):
        path = common.DATA / 'fake-modes' / 'calls.jsonl'
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


class FakeModes(Sandbox):
    def test_executable_modes_wait_for_fake_minutes_and_keep_brief(self):
        self.account()
        for mode in ('carousel', 'own-broll'):
            with self.subTest(mode=mode):
                self.clock(common.at_msk(DAY, '03:00'))
                slug = 'test-' + mode
                result = self.cli(mode, *self.start_args(mode, slug), text='Бриф ролика')
                self.assertTrue(result['ok'])
                self.assertEqual(result['slug'], slug)
                path = modes.folder(mode, slug)
                job = common.read_json(path / 'job.json')
                self.assertEqual(job['account'], 'miss')
                self.assertEqual(int((path / 'log.jsonl').stat().st_mtime), int(common.now().timestamp()))
                self.assertEqual(job['brand']['nick'], accounts.get('miss')['nick'])
                self.assertFalse((path / 'out' / 'caption.md').exists())
                self.assertFalse((path / 'delivery' / 'review.json').exists())
                self.clock(common.at_msk(DAY, '03:02'))
                modes.advance_all()
                self.assertFalse(common.read_json(path / '.fake-state.json')['complete'])
                self.clock(common.at_msk(DAY, '03:03'))
                modes.advance_all()
                status = self.cli(mode, 'status', slug)
                self.assertEqual((status if mode == 'carousel' else status['state'])['state'], 'done')
                counter = common.read_json(path / '.fake-state.json')
                self.assertTrue(counter['complete'])
                self.assertGreaterEqual(counter['calls'], 2)
                if mode == 'carousel':
                    self.assertEqual(len(list((path / 'out').glob('slide-*.mp4'))), 3)
                    self.assertEqual(len(list((path / 'out').glob('slide-*.png'))), 3)
                    self.assertIn('Пиши «разбор»', (path / 'out' / 'caption.md').read_text())
                    self.assertIn('https://example.invalid/', (path / 'out' / 'gift.md').read_text())
                    self.assertEqual(common.read_json(path / 'slides.json')['slides'][-1]['word'], modes.WORD)
                    self.assertEqual((path / 'notes' / 'network-brief.md').read_text(), self.brief.read_text())
                else:
                    self.assertTrue((path / 'delivery' / 'final-x1.15.mp4').is_file())
                    self.assertTrue(common.read_json(path / 'delivery' / 'review.json')['ok'])
                    self.assertTrue((path / 'script' / 'script.json').is_file())
                    self.assertTrue((path / 'script' / 'narration.txt').is_file())
                    self.assertEqual(common.read_json(path / 'delivery' / 'review.json')['qa']['media_gate'], 'PASS')
                    self.assertEqual((path / 'notes' / 'network-brief.md').read_text(), 'Бриф ролика')

    def test_poll_counter_is_persistent_across_cli_processes(self):
        os.environ.update(NET_FAKE_READY_MINUTES='999', NET_FAKE_READY_CALLS='3')
        self.cli('carousel', *self.start_args('carousel', 'test-counter'))
        for count in (1, 2, 3):
            status = self.cli('carousel', 'status', 'test-counter')
            path = modes.folder('carousel', 'test-counter')
            self.assertEqual(common.read_json(path / '.fake-state.json')['calls'], count)
            self.assertEqual(status['state'], 'done' if count == 3 else 'producing')

    def test_stuck_resume_stays_stuck_and_new_slug_can_finish(self):
        self.account()
        os.environ['NET_FAKE_STUCK_SLUGS'] = 'test-carousel-bad,test-own-broll-bad'
        for mode in ('carousel', 'own-broll'):
            with self.subTest(mode=mode):
                self.clock(common.at_msk(DAY, '03:00'))
                slug = 'test-' + mode + '-bad'
                self.cli(mode, *self.start_args(mode, slug), text='Начни разбор')
                self.clock(common.at_msk(DAY, '03:03'))
                modes.advance_all()
                path = modes.folder(mode, slug)
                self.assertEqual(common.read_json(path / 'job.json')['state'], 'stuck')
                self.assertEqual(common.read_json(path / 'agent' / 'last-exit.json')['exit'], 1)
                args = ('resume', slug) + (('--message-stdin',) if mode == 'own-broll' else ())
                self.assertTrue(self.cli(mode, *args, text='Продолжи с сохранённого состояния')['ok'])
                self.clock(common.at_msk(DAY, '03:06'))
                modes.advance_all()
                self.assertEqual(common.read_json(path / 'job.json')['state'], 'stuck')
                self.assertEqual(common.read_json(path / '.fake-state.json')['resumes'], 1)
                self.cli(mode, *self.start_args(mode, slug + '-f1'), text='Запасной донор')
                self.clock(common.at_msk(DAY, '03:09'))
                modes.advance_all()
                self.assertEqual(common.read_json(modes.folder(mode, slug + '-f1') / 'job.json')['state'], 'done')
                self.assertEqual([c['op'] for c in self.calls() if c['slug'] == slug], ['start', 'resume'])

    def test_cli_rejects_escape_duplicate_and_empty_video_resume(self):
        self.cli('carousel', *self.start_args('carousel', '../escape'), expected=1)
        self.assertFalse((common.CAROUSEL_JOBS.parent / 'escape').exists())
        self.cli('carousel', *self.start_args('carousel', 'test-duplicate'))
        self.assertFalse(self.cli('carousel', *self.start_args('carousel', 'test-duplicate'), expected=1)['ok'])
        self.cli('own-broll', *self.start_args('own-broll', 'test-no-message'))
        self.assertFalse(self.cli('own-broll', 'resume', 'test-no-message', '--message-stdin', expected=1)['ok'])

    def test_boundaries_record_attempts_even_if_the_caller_catches_them(self):
        with Offline() as offline:
            for operation in (lambda: socket.create_connection(('example.invalid', 443)),
                              lambda: subprocess.run(['curl', 'https://example.invalid'])):
                with self.assertRaises(AssertionError):
                    operation()
        self.assertEqual(len(offline.attempts), 2)


@unittest.skipUnless(not MISSING, 'Не слиты модули дневного прогона: ' + ', '.join(MISSING))
class DryRunDay(Sandbox):
    def fake_ai(self, tag, prompt, schema):
        self.ai_calls.append(tag)
        donor = next((d for d in self.seeded if d['id'] in prompt), None)
        if donor is None:
            donor = next((d for d in self.seeded if d['tools'][0] in prompt), None)
        self.assertIsNotNone(donor, f'Нет донора в материале для {tag}')
        if tag == 'topics-record':
            answer = {'topic': donor['topic'], 'tools': donor['tools']}
        elif tag == 'caption-reels':
            answer = {
                'hook': [donor['topic']],
                'body': [donor['tools'][0] + ' помогает решить задачу.',
                         'Разбираем инструмент на примере из сценария.'],
                'hashtags': ['#ии', '#инструменты', '#нейросети', '#видео'],
            }
        elif tag == 'caption-shorts':
            answer = {
                'title': donor['topic'],
                'body': [donor['tools'][0] + ' помогает решить задачу.',
                         'Разбираем инструмент на примере из сценария.'],
                'links': ['https://example.invalid/tool/0'],
                'hashtags': ['#ии', '#инструменты', '#shorts'],
                'tags': ['ИИ', donor['tools'][0]],
            }
        else:
            raise AssertionError('Неожиданный вызов Codex: ' + tag)
        # Fail on schema drift instead of hiding it by filtering extra fields.
        self.assertIsInstance(schema, dict, tag)
        self.assertEqual(set(answer), set(schema['properties']), tag)
        self.assertTrue(set(schema['required']) <= answer.keys(), tag)
        for key, field in schema['properties'].items():
            value = answer[key]
            if field['type'] == 'array':
                self.assertIsInstance(value, list, (tag, key))
                self.assertGreaterEqual(len(value), field.get('minItems', 0), (tag, key))
                if 'maxItems' in field:
                    self.assertLessEqual(len(value), field['maxItems'], (tag, key))
                self.assertEqual(field['items']['type'], 'string', (tag, key))
                self.assertTrue(all(isinstance(item, str) for item in value), (tag, key))
            else:
                self.assertEqual(field['type'], 'string', (tag, key))
                self.assertIsInstance(value, str, (tag, key))
        return answer

    def seed(self):
        self.pack('01-dryrun')
        online = self.account(id='online', nick='dryrun_online', status='live', hashtags=['#dryrun'])
        for name, platform in online['platforms'].items():
            platform['enabled'] = True
            if name == 'instagram':
                platform.update(username=online['nick'], user_id='fake-ig-user')
            else:
                platform.update(handle='dryrun_online', channel_id='fake-yt-channel')
        accounts.save([online])
        self.account(id='offline', nick='dryrun_offline', status='live', hashtags=['#dryrun'])
        common.write_json(common.CONFIG_FILE, {
            'daily': {'carousel': 2, 'video': 2, 'reserve': 2},
            'retries': {'resume': 1, 'fallback_donors': 1, 'publish': 3},
            'hidden_words': False,   # as in the live config.json; its ffmpeg is not offline
        })
        common.write_json(common.SECRETS / 'telegram.json', {'chat_id': 123456789})
        common.write_text(common.TELEGRAM_TOKEN, 'dryrun-token-not-real\n')
        self.seeded, self.ai_calls, self.bot, self.observed = [], [], [], {}
        self.in_summary = False
        for kind, choices in (('carousel', CAROUSELS), ('video', VIDEOS)):
            for index, (tool, topic) in enumerate(choices, 1):
                video_id = f"dry{'c' if kind == 'carousel' else 'v'}{index:07d}"
                donor = {'id': 'yt:' + video_id, 'url': 'https://youtu.be/' + video_id,
                         'kind': kind, 'lang': 'ru' if kind == 'carousel' else 'en',
                         'channel': 'dryrun-' + video_id, 'channel_id': 'fake-' + video_id,
                         'title': topic, 'published_at': common.iso(), 'duration': 60,
                         'views': 10000, 'likes': 500, 'comments': 20,
                         'channel_median_views': 1000, 'channel_median_likes': 100,
                         'topic': topic, 'tools': [tool]}
                registry.upsert_donor(donor)
                card = {'verdict': 'take', 'score': 10 - index / 10, 'has_voice': True,
                        'is_ad': False, 'topic': topic, 'tools': [tool],
                        'hook': topic, 'why': 'Практический разбор', 'risks': []}
                registry.set_donor(donor['id'], status='screened', verdict='take',
                                   score=card['score'], topic=topic, tools=[tool], card=card,
                                   screened_at=common.iso())
                self.seeded.append(donor)

    def prepare(self, release, account):
        """Only the media conversion boundary is doubled; captions stay real."""
        output = {}
        directory = common.RELEASES / release['id'] / 'media'
        for platform, fmt in registry.FORMATS[release['kind']]:
            key = platform + ':' + fmt
            if fmt == 'carousel':
                sources = release['out']['slides']
                self.assertEqual(len(sources), 3)
                items = []
                for index, source in enumerate(sources, 1):
                    self.assertTrue(Path(source).is_file(), source)
                    target = directory / f'slide-{index:02d}.mp4'
                    modes.write_bytes(target, Path(source).read_bytes())
                    items.append(str(target))
                cover = directory / 'cover.png'
                modes.write_bytes(cover, modes.png())
                output[key] = {'items': items, 'cover': str(cover)}
            else:
                source = Path(release['out']['video'])
                self.assertEqual(source.name, 'final-x1.15.mp4')
                self.assertTrue(source.is_file(), str(source))
                target = directory / (fmt + '.mp4')
                modes.write_bytes(target, source.read_bytes())
                output[key] = {'video': str(target)}
                if fmt == 'reels':
                    cover = directory / 'cover.png'
                    modes.write_bytes(cover, modes.png())
                    output[key]['cover'] = str(cover)
        return output

    def send(self, text, silent=False):
        plain = str(text)
        pending = registry.events(unnotified=True, levels=('warn', 'error'))
        matched = [e['id'] for e in pending if e['message'] in plain]
        self.bot.append({'at': common.iso(), 'text': text, 'silent': silent,
                         'summary': self.in_summary, 'events': matched})
        return True

    def observe(self):
        for release in registry.releases(date=DAY):
            self.assertIn(release['state'], registry.RELEASE_STATES)
            self.observed.setdefault(release['id'], set()).add(release['state'])

    def run_day(self, exhaust=False):
        self.seed()
        self.original_donors = {}
        self.failed_release = DAY.replace('-', '') + '-online-carousel'
        fault_slug = 'net-' + self.failed_release
        os.environ['NET_FAKE_STUCK_SLUGS'] = fault_slug + (',' + fault_slug + '-f1' if exhaust else '')
        begin = common.at_msk(DAY, '03:00')
        with Offline() as offline, contextlib.ExitStack() as doubles:
            modules = {name: importlib.import_module('network.' + name) for name in REQUIRED}
            doubles.enter_context(mock.patch.object(modules['media_prep'], 'prepare', side_effect=self.prepare))
            doubles.enter_context(mock.patch.object(modules['notify'], 'send', side_effect=self.send))
            for minute in range(20 * 60 + 1):
                self.clock(begin + dt.timedelta(minutes=minute))
                if minute == 120:  # 05:00 MSK
                    self.assertIsInstance(modules['donor_screen'].pick(DAY, now=common.now()), dict)
                    planned = modules['planner'].plan(DAY, now=common.now())
                    self.assertEqual(len(planned), 4)
                    self.original_donors = {r['id']: r['donor_id'] for r in registry.releases(date=DAY)}
                    self.assertEqual(len(set(self.original_donors.values())), 4)
                    modules['donor_screen'].pick(DAY, now=common.now())
                    modules['planner'].plan(DAY, now=common.now())
                    self.assertEqual(self.original_donors,
                                     {r['id']: r['donor_id'] for r in registry.releases(date=DAY)})
                modes.advance_all()
                with common.lock('tick') as acquired:
                    self.assertTrue(acquired)
                    self.assertIsInstance(modules['producer'].tick(now=common.now()), dict)
                    self.observe()
                    self.assertIsInstance(modules['publisher'].tick(now=common.now()), dict)
                    self.observe()
                if minute % 5 == 0:
                    self.assertIsInstance(modules['monitors'].run(now=common.now()), dict)
                    # Acknowledge fake delivery; notify's dry-run mode intentionally keeps its queue.
                    with mock.patch.dict(os.environ, NET_DRY_RUN='0'):
                        self.assertIsInstance(modules['notify'].flush(now=common.now()), int)
                if minute == 360:  # 09:00 MSK: info goes into the morning summary.
                    summary = modules['notify'].summary(date=DAY)
                    self.assertIsInstance(summary, str)
                    self.assertTrue(summary.strip())
                    self.in_summary = True
                    modules['notify'].send(summary, silent=True)
                    self.in_summary = False
            with mock.patch.dict(os.environ, NET_DRY_RUN='0'):
                modules['notify'].flush(now=common.now())
        self.assertEqual(offline.attempts, [], 'Перехвачены попытки сети/посторонних процессов')
        self.assertEqual(Counter(self.ai_calls), Counter({
            'topics-record': 3 if exhaust else 4, 'caption-reels': 2, 'caption-shorts': 2,
        }))
        self.assertEqual(common.msk(), '13.10 23:00')
        self.assert_day(exhaust)

    def assert_day(self, exhaust):
        releases = registry.releases(date=DAY)
        self.assertEqual(len(releases), 4)
        self.assertEqual(Counter((r['account'], r['kind']) for r in releases),
                         Counter({('online', 'carousel'): 1, ('online', 'video'): 1,
                                  ('offline', 'carousel'): 1, ('offline', 'video'): 1}))
        self.assertEqual(len({r['donor_id'] for r in releases}), 4)
        for release in releases:
            expected = 'held' if release['account'] == 'offline' else (
                'failed' if exhaust and release['id'] == self.failed_release else 'published')
            self.assertEqual(release['state'], expected, release)
            if expected != 'failed':
                self.assertIn('produced', self.observed[release['id']])
            if expected == 'published':
                self.assertIn('ready', self.observed[release['id']])
            self.assertEqual(release['slot_at'], common.iso(common.at_msk(
                DAY, '12:00' if release['kind'] == 'carousel' else '18:00')))
            if expected != 'failed':
                donor = registry.get_donor(release['donor_id'])
                self.assertEqual(donor['used_by'], release['id'])
                self.assertEqual(release['topic'], donor['topic'])
                self.assertEqual(release['tools'], donor['tools'])
                formats = {platform + ':' + fmt for platform, fmt in registry.FORMATS[release['kind']]}
                self.assertEqual(set(release['prepared']), formats)
                self.assertEqual(common.read_json(common.RELEASES / release['id'] / 'prepared.json'),
                                 release['prepared'])
        recovered = registry.get_release(self.failed_release)
        self.assertEqual(recovered['fallbacks'], 1)
        self.assertNotEqual(recovered['donor_id'], self.original_donors[self.failed_release])
        self.assertEqual(registry.get_donor(self.original_donors[self.failed_release])['status'], 'failed')
        fault_slug = 'net-' + self.failed_release
        calls = self.calls()
        self.assertEqual([c['op'] for c in calls if c['slug'] == fault_slug], ['start', 'resume'])
        self.assertEqual(sum(c['op'] == 'start' and c['slug'] == fault_slug + '-f1' for c in calls), 1)
        starts = [c for c in calls if c['op'] == 'start']
        self.assertEqual(len(starts), 5)
        self.assertEqual(len({c['url'] for c in starts}), 5, 'Донор повторился в заказах сети')
        for call in starts:
            release = next(r for r in releases if call['slug'] == 'net-' + r['id'] or (
                call['slug'].startswith('net-' + r['id'] + '-f')))
            self.assertGreaterEqual(common.parse(call['at']), common.parse(release['start_at']))
            self.assertEqual(call['account'], release['account'])
            if call['mode'] == 'carousel':
                self.assertTrue(call['brief'].strip(), call)
            else:   # owner 2026-11-24: a video order gets no network brief
                self.assertEqual(call['brief'], '', call)
        publications = registry.publications()
        expected_pairs = {('online', 'instagram', 'reels'), ('online', 'youtube', 'shorts')}
        if not exhaust:
            expected_pairs.add(('online', 'instagram', 'carousel'))
        self.assertEqual(len(publications), len(expected_pairs))
        self.assertEqual({(p['account'], p['platform'], p['format']) for p in publications}, expected_pairs)
        for publication in publications:
            release = registry.get_release(publication['release_id'])
            self.assertEqual(publication['state'], 'published', publication)
            self.assertGreaterEqual(common.parse(publication['published_at']), common.parse(release['slot_at']))
            self.assertTrue(publication['receipt']['fake'])
            self.assertTrue(publication['permalink'].startswith('https://example.invalid/'))
            item = release['prepared'][publication['platform'] + ':' + publication['format']]
            if publication['format'] == 'carousel':
                self.assertEqual(publication['word'], modes.WORD)
                self.assertIn('Пиши «разбор»', item['caption'])
                self.assertIn('#dryrun', item['caption'])
            elif publication['format'] == 'shorts':
                self.assertLessEqual(len(item['title']), 100)
                self.assertIn('https://example.invalid/', item['description'])
            else:
                self.assertIn('Телеграм', item['caption'])  # owner 12.10: the videos lead to Telegram
        logged = []
        for file in (common.DATA / 'fake-platform').glob('*.jsonl'):
            for line in file.read_text(encoding='utf-8').splitlines():
                entry = json.loads(line)
                logged.append((file.stem, entry))
                slot = '12:00' if entry['format'] == 'carousel' else '18:00'
                self.assertEqual(entry['account'], 'online')
                self.assertGreaterEqual(common.parse(entry['at']), common.at_msk(DAY, slot))
        self.assertEqual(len(logged), len(publications), 'Лишний вызов publish или нет квитанции')
        self.assertEqual(Counter(e['remote_id'] for _, e in logged),
                         Counter(p['remote_id'] for p in publications))
        events = registry.events(limit=10000)
        for event in events:
            if event['kind'] in EVENT_LEVELS:
                self.assertEqual(event['level'], EVENT_LEVELS[event['kind']], event)
        held = [e for e in events if e['kind'] == 'held_no_access']
        self.assertEqual(Counter(e['release_id'] for e in held),
                         Counter(r['id'] for r in releases if r['account'] == 'offline'))
        retries = [e for e in events if e['kind'] == 'order_retry' and e['release_id'] == self.failed_release]
        self.assertGreaterEqual(len(retries), 2)
        for kind in ('limit_high', 'disk_low'):
            self.assertTrue(any(e['kind'] == kind for e in events), 'Нет события ' + kind)
        failures = [e for e in events if e['kind'] in ('order_failed', 'publish_failed')]
        self.assertEqual([e['release_id'] for e in failures], [self.failed_release] if exhaust else [])
        sent_ids = {eid for message in self.bot if not message['summary'] for eid in message['events']}
        for event in events:
            if event['level'] in ('warn', 'error'):
                self.assertIsNotNone(event['notified_at'], event)
        self.assertTrue(any(e['kind'] == 'limit_high' and e['id'] in sent_ids for e in events))
        self.assertTrue(any(e['kind'] == 'disk_low' and e['id'] in sent_ids for e in events))
        if exhaust:
            self.assertIn(failures[0]['id'], sent_ids)
        for message in self.bot:
            if not message['summary']:
                self.assertFalse(any(e['level'] == 'info' and e['message'] in html.unescape(message['text'])
                                     for e in events))
        self.assertEqual(sum(message['summary'] for message in self.bot), 1)
        limits = common.read_json(common.STATE / 'limits.json')
        self.assertEqual(limits['codex']['used_percent'], 86)
        self.assertLess(limits['disk']['free_gb'], 15)

    def test_day_recovers_after_resume_and_reserve_donor(self):
        self.run_day()

    def test_day_reports_error_when_reserve_also_fails(self):
        self.run_day(exhaust=True)


if __name__ == '__main__':
    unittest.main()
