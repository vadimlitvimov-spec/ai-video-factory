"""Producer integration tests with real subprocesses and offline, temporary mode launchers."""
import datetime as dt
import json
import os
import shutil
import sys
import types
import unittest
from unittest.mock import Mock, patch

import network
from network import common, producer, registry
from network.tests.util import NetTest


class Producer(NetTest):
    def setUp(self):
        # The launcher stand-ins run under /usr/bin/env python3, which does not see the venv's .pth for network.
        self.enterContext(patch.dict(os.environ, {'PYTHONPATH': os.pathsep.join(
            filter(None, (str(common.CODE), os.environ.get('PYTHONPATH'))))}))
        super().setUp()
        self.account()
        binaries = self.tmp / 'producer-bins'
        shutil.copytree(common.CODE / 'network' / 'tests' / 'fixtures' / 'producer', binaries)
        for name in ('carousel.py', 'own_broll.py'):
            (binaries / name).chmod(0o755)
        os.environ['NET_CAROUSEL_BIN'] = str(binaries / 'carousel.py')
        os.environ['NET_OBR_BIN'] = str(binaries / 'own_broll.py')
        os.environ['NET_NOW'] = common.iso()
        common.reload()
        self.real_unit_active = producer._unit_active
        self.unit_patch = patch.object(producer, '_unit_active', return_value=False)
        self.units = self.enterContext(self.unit_patch)
        # topics belongs to another task; exercise its fixed contract without shipping a replacement.
        self.topics = types.ModuleType('network.topics')
        self.topics.brief = Mock(return_value='Сетевой бриф\nФакты донора; новый текст.\n')
        self.topics.conflicts = Mock(return_value=[])
        self.topics.record_from_job = Mock(return_value={'topic': 'Агенты', 'tools': ['claude']})
        self.enterContext(patch.dict(sys.modules, {'network.topics': self.topics}))
        self.enterContext(patch.object(network, 'topics', self.topics, create=True))
        self.donor_count = 0

    def advance(self, minutes=1):
        common.set_now(common.now() + dt.timedelta(minutes=minutes))
        os.environ['NET_NOW'] = common.iso()

    def fixture(self, kind, **changes):
        path = common.STATE / 'producer-fixture.json'
        config = common.read_json(path, {}) or {}
        config.setdefault(kind, {}).update(changes)
        common.write_json(path, config)

    def settings(self, **changes):
        common.write_json(common.CONFIG_FILE, changes)

    def donor(self, kind='carousel', status='used', date='2026-10-13', **changes):
        self.donor_count += 1
        donor_id = f'yt:ABC{self.donor_count:08d}'
        registry.upsert_donor({'id': donor_id, 'kind': kind, 'url': f'https://youtu.be/ABC{self.donor_count:08d}'})
        registry.set_donor(donor_id, status=status, picked_for=date, topic='ИИ', tools=['claude'], **changes)
        return registry.get_donor(donor_id)

    def release(self, kind='carousel', account='miss', date='2026-10-13', **changes):
        if account != 'miss':
            self.account(id=account, nick=account)
        donor = self.donor(kind, date=date)
        release_id = f'{date.replace("-", "")}-{account}-{kind}'
        registry.add_release({'id': release_id, 'date': date, 'account': account, 'kind': kind,
                              'slot_at': common.iso(common.at_msk(date, '12:00' if kind == 'carousel' else '18:00')),
                              'start_at': common.iso(), 'donor_id': donor['id'], **changes})
        registry.set_donor(donor['id'], used_by=release_id)
        return registry.get_release(release_id)

    def get(self, release):
        return registry.get_release(release['id'])

    def job(self, release):
        fresh = self.get(release)
        root = common.CAROUSEL_JOBS if fresh['kind'] == 'carousel' else common.OBR_JOBS
        return root / fresh['order_slug']

    def commands(self):
        path = common.STATE / 'producer-commands.jsonl'
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []

    def complete_video(self, job):
        common.write_json(job / 'delivery' / 'review.json', {'qa': {'media_gate': 'PASS', 'audio_gate': 'PASS'}})
        common.write_text(job / 'delivery' / 'final-x1.15.mp4', 'fake fast video')
        common.write_text(job / 'delivery' / 'final.mp4', 'fake original video')
        common.write_text(job / 'script' / 'narration.txt', 'Итоговый текст')

    def test_planned_to_produced_both_modes_and_command_contract(self):
        carousel = self.release()
        video = self.release('video')
        self.assertEqual(producer.tick(), {'started': 2, 'produced': 0, 'failed': 0, 'retried': 0})
        self.assertEqual(self.get(carousel)['state'], 'producing')
        self.assertEqual(self.get(video)['order_mode'], 'own-broll')
        commands = self.commands()
        by_kind = {c['kind']: c for c in commands}
        brief_path = common.RELEASES / carousel['id'] / 'brief.md'
        self.assertEqual(by_kind['carousel']['args'], ['start', registry.get_donor(carousel['donor_id'])['url'],
                         'net-' + carousel['id'], '--account', 'miss', '--brief-file', str(brief_path)])
        self.assertEqual(by_kind['carousel']['stdin'], '')
        self.assertEqual(by_kind['video']['args'], ['start', '--url', registry.get_donor(video['donor_id'])['url'],
                         '--slug', 'net-' + video['id'], '--account', 'miss', '--notes-stdin',
                         '--engine', 'gpt'])
        self.assertEqual(by_kind['video']['stdin'], '')   # owner 2026-11-24: a video order gets no network brief
        self.assertEqual(brief_path.read_text(encoding='utf-8'), self.topics.brief.return_value)
        self.assertEqual(producer.tick()['produced'], 2)
        c, v = self.get(carousel), self.get(video)
        self.assertEqual((c['state'], v['state'], c['attempts'], v['attempts']), ('produced', 'produced', 1, 1))
        self.assertEqual(c['out']['word'], 'КРАБ')
        self.assertEqual([p.rsplit('/', 1)[-1] for p in c['out']['slides']], ['slide-01.mp4', 'slide-02.mp4'])
        self.assertEqual(len(c['out']['pngs']), 2)
        self.assertEqual(v['out']['video'], str(self.job(video) / 'delivery' / 'final-x1.15.mp4'))
        self.assertEqual(v['out']['original'], str(self.job(video) / 'delivery' / 'final.mp4'))
        self.assertEqual(v['out']['script'], str(self.job(video) / 'script' / 'narration.txt'))
        for ready in (c, v):
            self.assertEqual(ready['tools'], ['claude'])
            self.assertEqual(ready['topic'], 'Агенты')
            self.assertIsNone(ready['error'])
            self.assertTrue(all(os.path.isfile(ready['out'][key]) for key in
                                (('caption', 'gift') if ready['kind'] == 'carousel' else ('video', 'original', 'script'))))
        self.assertEqual(self.topics.record_from_job.call_count, 2)
        self.assertIn('out', self.topics.record_from_job.call_args.args[0])
        self.assertEqual(producer.tick(), {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0})
        self.assertEqual(len(self.commands()), 2)

    def test_parallel_counts_starting_and_producing_separately_for_kinds(self):
        self.settings(parallel={'carousel': 2, 'video': 1})
        self.fixture('carousel', state='producing')
        self.fixture('video', state='queued')
        first = self.release()
        self.assertEqual(producer.tick()['started'], 1)
        second = self.release(account='second', state='starting')
        third = self.release(account='third')
        video = self.release('video')
        spare_video = self.release('video', account='second')
        self.assertEqual(producer.tick()['started'], 2)
        self.assertEqual(self.get(second)['state'], 'producing')
        self.assertEqual(self.get(third)['state'], 'planned')
        self.assertEqual(self.get(video)['state'], 'producing')
        self.assertEqual(self.get(spare_video)['state'], 'planned')
        # Completion frees a slot before planned orders are visited.
        data = common.read_json(self.job(first) / 'job.json')
        data['state'] = 'failed'
        common.write_json(self.job(first) / 'job.json', data)
        self.settings(parallel={'carousel': 2, 'video': 1}, retries={'resume': 0, 'fallback_donors': 0})
        result = producer.tick()
        self.assertEqual((result['failed'], result['started']), (1, 1))
        self.assertEqual(self.get(third)['state'], 'producing')

    def test_future_and_zero_capacity_do_not_start(self):
        future = self.release(start_at=common.iso(common.now() + dt.timedelta(minutes=1)))
        blocked = self.release('video')
        self.settings(parallel={'video': 0})
        self.assertEqual(producer.tick()['started'], 0)
        self.assertEqual(len(self.commands()), 0)
        self.advance()
        self.assertEqual(producer.tick()['started'], 1)
        self.assertEqual(self.get(future)['state'], 'producing')
        self.assertEqual(self.get(blocked)['state'], 'planned')

    def test_paused_account_is_skipped(self):
        release = self.release()
        self.account(status='paused')
        producer.tick()
        self.assertEqual(self.get(release)['state'], 'skipped')
        self.assertEqual(self.commands(), [])

    def test_start_errors_retry_next_ticks_then_fail_after_three(self):
        self.fixture('carousel', start_answer='error')
        self.settings(retries={'fallback_donors': 0})
        release = self.release()
        for attempts in (1, 2):
            result = producer.tick()
            self.assertEqual(result['failed'], 0)
            self.assertEqual((self.get(release)['state'], self.get(release)['attempts']), ('starting', attempts))
            self.advance()
        self.assertEqual(producer.tick()['failed'], 1)
        self.assertEqual(self.get(release)['attempts'], 3)
        self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'failed')
        events = registry.events(kind='order_failed')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'error')
        self.assertIn('Карусель 13.10 для @demo_creator не вышла:', events[0]['message'])
        producer.tick()
        self.assertEqual(len(self.commands()), 3)
        self.assertEqual(len(registry.events(kind='order_failed')), 1)

    def test_start_can_recover_on_second_try(self):
        self.fixture('video', start_answer='bad-json')
        release = self.release('video')
        producer.tick()
        self.fixture('video', start_answer='ok')
        self.advance()
        self.assertEqual(producer.tick()['started'], 1)
        self.assertEqual(self.get(release)['attempts'], 2)
        self.assertEqual(producer.tick()['produced'], 1)

    def test_start_exhaustion_can_use_reserve(self):
        self.fixture('carousel', start_answer='error')
        self.settings(retries={'fallback_donors': 1})
        release = self.release()
        reserve = self.donor(status='reserve')
        for _ in range(3):
            result = producer.tick()
            self.advance()
        self.assertEqual(result['retried'], 1)
        self.assertEqual(self.get(release)['fallbacks'], 1)
        self.assertEqual(self.get(release)['attempts'], 4)
        self.assertEqual(self.get(release)['order_slug'], 'net-' + release['id'] + '-f1')
        self.assertEqual(registry.get_donor(reserve['id'])['used_by'], release['id'])
        self.fixture('carousel', start_answer='ok')
        self.assertEqual(producer.tick()['started'], 1)
        self.assertEqual(producer.tick()['produced'], 1)

    def test_partial_start_is_adopted_after_timeout(self):
        release = self.release()
        original = producer._command

        def timed_out(args, stdin=None):
            original(args, stdin)
            raise TimeoutError('ответ потерян после создания заказа')

        with patch.object(producer, '_command', side_effect=timed_out):
            producer.tick()
        self.assertEqual(self.get(release)['state'], 'starting')
        self.assertTrue((self.job(release) / 'job.json').exists())
        self.assertEqual(producer.tick()['started'], 1)
        self.assertEqual(len(self.commands()), 1)
        self.assertEqual(producer.tick()['produced'], 1)

    def test_failure_resume_fallback_resume_failed_for_both_modes(self):
        self.settings(retries={'fallback_donors': 1})
        for kind, account in (('carousel', 'miss'), ('video', 'other')):
            with self.subTest(kind=kind):
                self.fixture(kind, state='failed')
                release = self.release(kind, account)
                reserve = self.donor(kind, status='reserve')
                self.assertEqual(producer.tick()['started'], 1)
                self.advance()
                self.assertEqual(producer.tick()['retried'], 1)
                self.advance()
                result = producer.tick()
                self.assertEqual((result['retried'], result['started']), (1, 1))
                current = self.get(release)
                self.assertEqual((current['fallbacks'], current['donor_id']), (1, reserve['id']))
                self.assertTrue(current['order_slug'].endswith('-f1'))
                self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'failed')
                self.advance()
                self.assertEqual(producer.tick()['retried'], 1)
                self.advance()
                self.assertEqual(producer.tick()['failed'], 1)
                self.assertEqual(self.get(release)['attempts'], 4)
                self.assertEqual(registry.get_donor(reserve['id'])['status'], 'failed')
                retries = [e for e in registry.events(kind='order_retry') if e['release_id'] == release['id']]
                self.assertEqual([e['data']['action'] for e in retries], ['resume', 'fallback', 'resume'])
                calls = [c for c in self.commands() if c['kind'] == kind]
                self.assertEqual([c['args'][0] for c in calls], ['start', 'resume', 'start', 'resume'])
                if kind == 'video':
                    self.assertIn('--message-stdin', calls[1]['args'])
                    self.assertIn('Продолжи', calls[1]['stdin'])

    def test_reserves_match_date_kind_conflicts_and_global_use(self):
        self.settings(retries={'resume': 0, 'fallback_donors': 1})
        self.fixture('carousel', state='failed')
        release = self.release()
        self.donor(status='reserve', date='2026-10-14', score=100)
        self.donor('video', status='reserve', score=100)
        used = self.donor(status='reserve', score=90)
        registry.set_donor(used['id'], used_by='another-release')
        used_by_release = self.donor(status='reserve', score=80)
        registry.add_release({'id': '20261014-other-carousel', 'date': '2026-10-14', 'account': 'other',
                              'kind': 'carousel', 'slot_at': common.iso(), 'start_at': common.iso(),
                              'donor_id': used_by_release['id'], 'state': 'produced'})
        conflict = self.donor(status='reserve', score=70)
        chosen = self.donor(status='reserve', score=60)
        self.topics.conflicts.side_effect = lambda account, date, kind, topic, tools, conn=None, release_id=None: (
            ['та же тема'] if topic == 'конфликт' else [])
        registry.set_donor(conflict['id'], topic='конфликт')
        producer.tick()
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['donor_id'], chosen['id'])
        self.assertEqual(registry.get_donor(conflict['id'])['status'], 'reserve')
        self.assertEqual(self.topics.conflicts.call_count, 2)

    def test_failed_resume_command_moves_to_reserve(self):
        self.fixture('video', state='failed', resume_answer='error')
        release = self.release('video')
        reserve = self.donor('video', status='reserve')
        producer.tick()
        self.advance()
        result = producer.tick()
        self.assertEqual((result['retried'], result['started']), (2, 1))
        self.assertEqual(self.get(release)['donor_id'], reserve['id'])

    def test_unchanged_failure_after_resume_gets_grace_then_fallback(self):
        self.fixture('carousel', state='failed', resume_state='keep')
        release = self.release()
        reserve = self.donor(status='reserve')
        producer.tick()
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.advance()
        self.assertEqual(producer.tick()['retried'], 0)
        self.assertEqual(self.get(release)['fallbacks'], 0)
        self.advance(10)
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['donor_id'], reserve['id'])

    def test_active_resumed_order_ignores_old_failure(self):
        self.fixture('carousel', state='failed', resume_state='keep')
        release = self.release()
        producer.tick()
        self.advance()
        producer.tick()
        self.units.return_value = True
        self.advance(20)
        self.assertEqual(producer.tick()['retried'], 0)
        self.assertEqual(self.get(release)['fallbacks'], 0)

    def test_carousel_inactive_nonfinal_fails_after_ten_minutes(self):
        self.fixture('carousel', state='producing')
        release = self.release()
        producer.tick()
        self.advance(10)
        self.assertEqual(producer.tick()['retried'], 0)
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['attempts'], 2)

    def test_active_carousel_is_not_timed_out(self):
        self.fixture('carousel', state='rendering')
        release = self.release()
        producer.tick()
        self.units.return_value = True
        self.advance(90)
        self.assertEqual(producer.tick()['retried'], 0)
        self.assertEqual(self.get(release)['state'], 'producing')

    def test_rendered_carousel_requires_complete_output(self):
        self.fixture('carousel', state='rendered')
        release = self.release()
        producer.tick()
        missing = self.job(release) / 'out' / 'slide-02.mp4'
        missing.unlink()
        self.assertEqual(producer.tick()['produced'], 0)
        common.write_text(missing, 'fake mp4')
        self.assertEqual(producer.tick()['produced'], 1)

    def test_done_carousel_without_output_is_a_failure(self):
        self.fixture('carousel', state='done')
        release = self.release()
        producer.tick()
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['state'], 'producing')

    def test_carousel_ready_can_complete_before_unit_exits(self):
        release = self.release()
        producer.tick()
        self.units.return_value = True
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(self.get(release)['state'], 'produced')

    def test_brief_failure_is_counted_and_isolated_from_another_kind(self):
        self.settings(retries={'fallback_donors': 0})
        carousel = self.release()
        video = self.release('video')
        self.topics.brief.side_effect = lambda card, kind, donor, date: (
            None if kind == 'carousel' else 'Бриф ролика')
        self.assertEqual(producer.tick()['started'], 1)
        self.assertEqual(self.get(carousel)['attempts'], 1)
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(producer.tick()['failed'], 1)
        self.assertEqual(self.get(carousel)['attempts'], 3)
        self.assertEqual(self.get(video)['state'], 'produced')
        self.assertEqual(len(self.commands()), 1)

    def test_two_default_fallbacks_get_distinct_slugs_and_exhaust(self):
        self.settings(retries={'resume': 0})
        self.fixture('carousel', state='failed')
        release = self.release()
        first = self.donor(status='reserve', score=2)
        second = self.donor(status='reserve', score=1)
        unused = self.donor(status='reserve', score=0)
        producer.tick()
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['order_slug'], 'net-' + release['id'] + '-f1')
        self.assertEqual(self.get(release)['donor_id'], first['id'])
        self.advance()
        self.assertEqual(producer.tick()['retried'], 1)
        self.assertEqual(self.get(release)['order_slug'], 'net-' + release['id'] + '-f2')
        self.assertEqual(self.get(release)['donor_id'], second['id'])
        self.advance()
        self.assertEqual(producer.tick()['failed'], 1)
        self.assertEqual(self.get(release)['fallbacks'], 2)
        self.assertEqual(registry.get_donor(unused['id'])['status'], 'reserve')

    def test_video_queue_overrides_old_exit_and_then_delivers(self):
        self.fixture('video', state='queued')
        release = self.release('video')
        producer.tick()
        job = self.job(release)
        common.write_json(job / 'agent' / 'last-exit.json', {'exit': 1, 'error': 'старый запуск'})
        self.advance(120)
        self.assertEqual(producer.tick()['retried'], 0)
        self.assertEqual(len(self.commands()), 1)
        (common.OBR_QUEUE / f'{job.name}.json').unlink()
        self.complete_video(job)
        self.assertEqual(producer.tick()['produced'], 1)

    def test_video_voice_and_limit_wait_with_active_unit_do_not_retry(self):
        self.fixture('video', state='running')
        release = self.release('video')
        producer.tick()
        common.write_json(self.job(release) / 'paid' / 'voice.json',
                          {'takes': [{'bridge_id': 'fake', 'bridge_state_at_submit': 'queued'}]})
        common.write_json(self.job(release) / 'agent' / 'limit-wait.json', {'resume_after': common.iso()})
        self.units.return_value = True
        self.advance(120)
        self.assertEqual(producer.tick()['retried'], 0)
        self.assertEqual(self.get(release)['attempts'], 1)
        self.units.return_value = False
        common.write_json(self.job(release) / 'agent' / 'last-exit.json', {'exit': 1, 'error': 'voice: не дождались'})
        self.assertEqual(producer.tick()['retried'], 1)

    def test_video_stopped_and_question_require_resume(self):
        self.fixture('video', state='stopped')
        release = self.release('video')
        producer.tick()
        self.assertEqual(producer.tick()['retried'], 1)
        other = self.release('video', 'other')
        self.fixture('video', state='running')
        producer.tick()
        common.write_text(self.job(other) / 'agent' / 'question.md', 'Что делать дальше?')
        self.assertEqual(producer.tick()['retried'], 1)

    def test_video_latest_log_error_is_detected_without_exit_file(self):
        self.fixture('video', state='running')
        release = self.release('video')
        producer.tick()
        job = self.job(release)
        common.write_text(job / 'agent' / 'run-001.jsonl', '{"type":"turn.failed","error":{"message":"старое"}}\n')
        common.write_text(job / 'agent' / 'run-002.jsonl',
                          'bad json\n[]\n{"type":"turn.failed","error":{"message":"новый сбой"}}\n')
        self.assertEqual(producer.tick()['retried'], 1)
        retry = registry.events(kind='order_retry')[0]
        self.assertEqual(retry['data']['reason'], 'новый сбой')

    def test_video_partial_delivery_or_invalid_review_does_not_produce(self):
        self.fixture('video', state='running')
        release = self.release('video')
        producer.tick()
        job = self.job(release)
        common.write_text(job / 'delivery' / 'final-x1.15.mp4', 'fake')
        self.assertEqual(producer.tick()['produced'], 0)
        common.write_text(job / 'delivery' / 'review.json', 'broken JSON')
        self.assertEqual(producer.tick()['produced'], 0)
        self.complete_video(job)
        self.assertEqual(producer.tick()['produced'], 1)

    def test_late_once_survives_resume_and_fallback(self):
        self.fixture('carousel', state='failed')
        release = self.release(slot_at=common.iso(common.now() + dt.timedelta(minutes=10)))
        self.donor(status='reserve')
        producer.tick()
        self.advance()
        producer.tick()
        self.advance()
        producer.tick()
        late = registry.events(kind='order_late')
        self.assertEqual(len(late), 1)
        self.assertEqual((late[0]['level'], late[0]['release_id']), ('warn', release['id']))
        self.assertEqual(self.get(release)['fallbacks'], 1)

    def test_produced_at_deadline_does_not_emit_late(self):
        release = self.release(slot_at=common.iso(common.now() + dt.timedelta(minutes=11)))
        producer.tick()
        self.assertEqual(registry.events(kind='order_late'), [])
        self.advance()
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(registry.events(kind='order_late'), [])
        self.assertEqual(self.get(release)['state'], 'produced')

    def test_late_planned_waiting_for_capacity(self):
        self.settings(parallel={'carousel': 0})
        release = self.release(slot_at=common.iso(common.now() + dt.timedelta(minutes=10)))
        producer.tick()
        producer.tick()
        self.assertEqual(self.get(release)['state'], 'planned')
        self.assertEqual(len(registry.events(kind='order_late')), 1)

    def test_one_topic_extraction_failure_does_not_stop_another_release(self):
        carousel = self.release()
        video = self.release('video')
        producer.tick()

        def record(release):
            if release['kind'] == 'carousel':
                raise ValueError('неполный текст')
            return {'topic': 'Голос', 'tools': ['elevenlabs']}

        self.topics.record_from_job.side_effect = record
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(self.get(video)['state'], 'produced')
        self.assertEqual(self.get(carousel)['state'], 'producing')
        self.assertIn('неполный текст', self.get(carousel)['error'])
        self.topics.record_from_job.side_effect = None
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(len(self.commands()), 2)

    # owner 2026-11-21 «проверь что с роликом»: the release of a failed order that runs again or was delivered
    def failed_release(self, kind='video', date='2026-10-13', studio=True, **changes):
        release = self.release(kind, date=date, **changes)
        slug = f'net-{release["id"]}-r1'
        registry.set_release(release['id'], state='failed', order_slug=slug, order_mode='own-broll' if kind == 'video'
                             else 'carousel', attempts=1, error='studio-cont1: 403 нужна верификация')
        job = self.job(release)
        common.write_json(job / 'job.json', {'slug': slug, 'studio_graphics': studio} if kind == 'video'
                          else {'slug': slug, 'state': 'stuck'})
        if kind == 'video':
            common.write_json(job / 'agent' / 'last-exit.json', {'exit': 1, 'error': 'studio-cont1: 403'})
        return self.get(release)

    def test_failed_release_is_followed_again_when_its_order_runs(self):
        release = self.failed_release()
        self.assertNotIn('revived', producer.tick())
        self.assertEqual(self.get(release)['state'], 'failed')
        self.units.return_value = True   # resumed outside the network
        self.assertEqual(producer.tick()['revived'], 1)
        current = self.get(release)
        self.assertEqual((current['state'], current['error']), ('producing', None))
        event = [e for e in registry.events(kind='order_retry') if e['release_id'] == release['id']][-1]
        self.assertEqual(event['data']['action'], 'revive')
        self.assertIn('снова идёт', event['message'])
        self.assertNotIn('revived', producer.tick())
        self.units.return_value = False
        self.complete_video(self.job(release))
        self.assertEqual(producer.tick()['produced'], 1)
        self.assertEqual(self.get(release)['state'], 'produced')
        self.assertEqual(self.commands(), [])   # nothing started or resumed by the network itself

    def test_failed_release_with_delivery_or_queue_is_taken_back(self):
        delivered = self.failed_release()
        self.complete_video(self.job(delivered))
        queued = self.failed_release(account='other')
        common.write_json(common.OBR_QUEUE / f'{self.job(queued).name}.json', {'slug': self.job(queued).name})
        result = producer.tick()
        self.assertEqual((result['revived'], result['produced']), (2, 1))
        self.assertEqual(self.get(delivered)['state'], 'produced')
        self.assertEqual(self.get(queued)['state'], 'producing')

    def test_failed_donor_of_the_release_is_used_again(self):
        release = self.failed_release()
        registry.set_donor(release['donor_id'], status='failed', note='сбой')
        self.complete_video(self.job(release))
        self.assertEqual(producer.tick()['revived'], 1)
        self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'used')

    def test_publisher_failure_past_slot_and_dead_order_stay_failed(self):
        published = self.failed_release()
        self.complete_video(self.job(published))
        registry.set_release(published['id'], out={'video': 'x'})   # failed while preparing the publication
        past = self.failed_release(account='other', date='2026-10-12')
        self.complete_video(self.job(past))
        trashed = self.failed_release(account='third')
        shutil.rmtree(self.job(trashed))
        self.units.return_value = True
        self.assertNotIn('revived', producer.tick())
        for release in (published, past, trashed):
            self.assertEqual(self.get(release)['state'], 'failed')

    def test_carousel_delivered_after_failure_is_taken_back(self):
        release = self.failed_release('carousel')
        job = self.job(release)
        common.write_json(job / 'job.json', {'slug': job.name, 'state': 'done'})
        common.write_json(job / 'slides.json', {'slides': [{'type': 'cover'}, {'type': 'cta', 'word': 'КРАБ'}]})
        for n in (1, 2):
            common.write_text(job / 'out' / f'slide-{n:02d}.mp4', 'fake')
            common.write_text(job / 'out' / f'slide-{n:02d}.png', 'fake')
        common.write_text(job / 'out' / 'caption.md', 'Подпись')
        common.write_text(job / 'out' / 'gift.md', 'Подарок')
        result = producer.tick()
        self.assertEqual((result['revived'], result['produced']), (1, 1))

    def test_unit_probe_uses_launcher_name_and_handles_systemd_unavailable(self):
        result = types.SimpleNamespace(stdout='activating\n')
        with patch.object(producer.subprocess, 'run', return_value=result) as run:
            self.assertTrue(self.real_unit_active('carousel', 'net-20261013-miss-carousel'))
            self.assertEqual(run.call_args.args[0][-1], 'carousel-net-20261013-miss-carousel')
            self.assertTrue(self.real_unit_active('own-broll', 'Net_ABC'))
            self.assertEqual(run.call_args.args[0][-1], 'own-broll-net-abc')
        with patch.object(producer.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertFalse(self.real_unit_active('carousel', 'net-abc'))


if __name__ == '__main__':
    unittest.main()
