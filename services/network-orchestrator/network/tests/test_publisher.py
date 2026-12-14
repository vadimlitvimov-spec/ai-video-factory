"""Publisher tests: fixed clocks, local files and the fake platforms, never a network request."""
import copy
import datetime as dt
import importlib
import json
import os
import sys
import types
import unittest
from unittest import mock

from network import common, publisher, registry
from network.platforms import fake
from network.tests import util


class Publisher(util.NetTest):
    def setUp(self):
        super().setUp()
        os.environ['NET_FAKE_PLATFORMS'] = '1'
        missing = {}
        for name, function in (('network.media_prep', 'prepare'), ('network.captions', 'build')):
            try:
                importlib.import_module(name)
            except ModuleNotFoundError as exc:
                if exc.name != name:
                    raise
                module = types.ModuleType(name)
                setattr(module, function, None)
                missing[name] = module
        patcher = mock.patch.dict(sys.modules, missing)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch('network.media_prep.prepare', side_effect=self.media)
        self.prepare = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch('network.captions.build', side_effect=self.text)
        self.build = patcher.start()
        self.addCleanup(patcher.stop)

    def connected(self, instagram=True, youtube=True, **changes):
        card = self.account(**changes)
        card = copy.deepcopy(card)
        card['platforms']['instagram']['enabled'] = instagram
        card['platforms']['youtube']['enabled'] = youtube
        return self.account(**card)

    def release(self, kind='carousel', account='miss', slot=None, state='produced'):
        slot = common.parse(slot) if slot is not None else common.at_msk(
            '2026-10-13', '12:00' if kind == 'carousel' else '18:00')
        release = {'id': f'20261013-{account}-{kind}', 'date': '2026-10-13', 'account': account, 'kind': kind,
                   'slot_at': common.iso(slot), 'start_at': common.iso(slot - dt.timedelta(hours=3)),
                   'state': state, 'out': {'slides': ['slide.mp4']} if kind == 'carousel' else {'video': 'video.mp4'}}
        registry.add_release(release)
        return registry.get_release(release['id'])

    def media(self, release, account):
        self.assertEqual(release['state'], 'preparing')
        self.assertEqual(account['id'], release['account'])
        if release['kind'] == 'carousel':
            return {'instagram:carousel': {'items': ['slide.mp4'], 'cover': 'slide.png', 'caption': 'old'}}
        return {'instagram:reels': {'video': 'video.mp4', 'cover': 'cover.jpg'},
                'youtube:shorts': {'video': 'video.mp4'}}

    def text(self, release, account):
        if release['kind'] == 'carousel':
            return {'instagram:carousel': {'caption': 'Пиши «ПЛАН»', 'word': 'ПЛАН'}}
        return {'instagram:reels': {'caption': 'Подпишись', 'word': None},
                'youtube:shorts': {'title': 'Инструмент #shorts', 'description': 'Описание', 'tags': ['ИИ']}}

    def tick_at(self, when, explicit=False):
        common.set_now(when)
        return publisher.tick(common.now()) if explicit else publisher.tick()

    def publication(self, release, platform=None):
        rows = registry.publications(release_id=release['id'], platform=platform)
        self.assertEqual(len(rows), 1)
        return rows[0]

    def fake_log(self, platform):
        path = common.DATA / 'fake-platform' / f'{platform}.jsonl'
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_held_without_platforms_is_prepared_once(self):
        self.account()
        release = self.release()
        summary = publisher.tick()
        self.assertEqual(summary, {'prepared': 1, 'published': 0, 'failed': 0, 'held': 1})
        saved = registry.get_release(release['id'])
        self.assertEqual(saved['state'], 'held')
        self.assertEqual(saved['prepared']['instagram:carousel'],
                         {'items': ['slide.mp4'], 'cover': 'slide.png', 'caption': 'Пиши «ПЛАН»', 'word': 'ПЛАН'})
        self.assertEqual(common.read_json(common.RELEASES / release['id'] / 'prepared.json'), saved['prepared'])
        self.assertEqual(registry.publications(), [])
        events = registry.events(kind='held_no_access')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'info')
        self.assertEqual(events[0]['message'], 'Карусель 13.10 готова, но Instagram не подключён — не выложена')
        self.assertEqual(publisher.tick(), {'prepared': 0, 'published': 0, 'failed': 0, 'held': 0})
        self.assertEqual(len(registry.events(kind='held_no_access')), 1)
        self.assertEqual(self.prepare.call_count, 1)
        self.assertEqual(self.build.call_count, 1)

    def test_published_word_goes_to_dm_service(self):
        rules_file, service = common.DATA / 'dm' / 'network-rules.json', common.DATA / 'dm' / 'config.json'
        common.write_json(common.CONFIG_FILE, {'dm_rules_file': str(rules_file), 'dm_service_config': str(service)})
        common.write_json(service, {'accounts': [{'id': '178', 'username': 'miss', 'rules': []}]})
        gift = common.CAROUSEL_JOBS / 'job-1' / 'out' / 'gift.md'
        gift.parent.mkdir(parents=True)
        gift.write_text('**План**\nhttps://example.com/plan\n', encoding='utf-8')
        card = self.connected(youtube=False)
        card['platforms']['instagram']['user_id'] = '178'
        self.account(**card)
        release = self.release()
        registry.set_release(release['id'], order_mode='carousel', order_slug='job-1')
        with mock.patch.object(fake.Platform, 'check_access', autospec=True, return_value={'ok': True}):
            self.tick_at(release['slot_at'])
        publication = self.publication(release)
        self.assertEqual(publication['state'], 'published')
        rules = common.read_json(rules_file)['rules']
        self.assertEqual([(r['media_id'], r['keyword']) for r in rules], [(publication['remote_id'], 'ПЛАН')])
        self.assertIn('https://example.com/plan', rules[0]['reply'])
        self.assertEqual(registry.events(kind='autoreply_failed'), [])

    def test_publish_exactly_at_slot_and_never_twice(self):
        self.connected()
        release = self.release()
        with mock.patch.object(fake.Platform, 'check_access', autospec=True,
                               return_value={'ok': True}) as access:
            self.assertEqual(self.tick_at('2026-10-13T08:59:59+00:00')['prepared'], 1)
            self.assertEqual(registry.get_release(release['id'])['state'], 'ready')
            self.assertEqual(self.publication(release)['attempts'], 0)
            self.assertEqual(self.publication(release)['word'], 'ПЛАН')
            self.assertEqual(self.fake_log('instagram'), [])
            access.assert_not_called()
            self.assertEqual(self.tick_at(release['slot_at'], explicit=True)['published'], 1)
            access.assert_called_once()
        publication = self.publication(release)
        self.assertEqual((publication['state'], publication['attempts']), ('published', 1))
        self.assertEqual(publication['published_at'], release['slot_at'])
        self.assertTrue(publication['remote_id'])
        self.assertIn(publication['remote_id'], publication['permalink'])
        self.assertEqual(publication['receipt'], {'fake': True})
        receipt = common.RELEASES / release['id'] / 'receipts' / 'instagram-carousel.json'
        self.assertEqual(common.read_json(receipt), publication['receipt'])
        events = registry.events(kind='published')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'info')
        self.assertIn(publication['permalink'], events[0]['message'])
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')
        publisher.tick()
        self.assertEqual(len(self.fake_log('instagram')), 1)
        self.assertEqual(len(registry.publications()), 1)
        self.assertEqual(len(registry.events(kind='published')), 1)

    def test_waits_for_the_owners_approval_then_goes_out(self):
        from network import content_plan
        common.write_json(common.CONFIG_FILE, {'require_approval': True})
        self.connected()
        release = self.release()
        registry.set_release(release['id'], donor_id='yt:d1')
        slot = common.parse(release['slot_at'])
        summary = self.tick_at(slot)
        self.assertEqual((summary['published'], summary['waiting']), (0, 1))
        self.assertEqual(registry.get_release(release['id'])['state'], 'ready')
        self.assertEqual(self.fake_log('instagram'), [])
        self.tick_at(slot + dt.timedelta(hours=1))
        events = registry.events(kind='awaiting_approval')
        self.assertEqual((len(events), events[0]['level']), (1, 'warn'))
        common.set_now(slot + dt.timedelta(hours=7))
        content_plan.approve(release['id'], 'yt:d0')  # another donor's approval does not count
        self.assertEqual(self.tick_at(slot + dt.timedelta(hours=7))['waiting'], 1)
        content_plan.approve(release['id'], 'yt:d1')  # approved after the slot: out at once, late hours from now
        self.assertEqual(self.tick_at(slot + dt.timedelta(hours=7, minutes=1))['published'], 1)
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')
        content_plan.approve(release['id'], 'yt:d1', on=False)
        self.assertEqual(content_plan.approvals(), {})

    def test_late_up_to_six_hours_inclusive(self):
        self.connected()
        for kind, delay in (('carousel', dt.timedelta(minutes=1)), ('video', dt.timedelta(hours=6))):
            with self.subTest(kind=kind):
                release = self.release(kind=kind)
                summary = self.tick_at(common.parse(release['slot_at']) + delay)
                self.assertEqual(summary['published'], 1)
                self.assertEqual(registry.get_release(release['id'])['state'], 'published')
                self.assertTrue(all(p['state'] == 'published'
                                    for p in registry.publications(release_id=release['id'])))

    def test_too_late_skips_all_platforms_without_calls(self):
        self.connected()
        release = self.release(kind='video')
        with mock.patch.object(fake.Platform, 'publish') as publish, \
                mock.patch.object(fake.Platform, 'check_access') as access:
            summary = self.tick_at(common.parse(release['slot_at']) + dt.timedelta(hours=6, seconds=1))
            publish.assert_not_called()
            access.assert_not_called()
        self.assertEqual(summary, {'prepared': 1, 'published': 0, 'failed': 1, 'held': 0})
        self.assertEqual(registry.get_release(release['id'])['state'], 'publish_failed')
        self.assertTrue(all(p['state'] == 'skipped' and p['attempts'] == 0
                            for p in registry.publications(release_id=release['id'])))
        events = registry.events(kind='publish_failed')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'error')
        publisher.tick()
        self.assertEqual(len(registry.events(kind='publish_failed')), 1)

    def test_backoff_ten_thirty_sixty_then_success(self):
        self.connected()
        common.write_json(common.CONFIG_FILE, {'retries': {'publish': 4}})
        os.environ['NET_FAKE_FAIL'] = 'instagram:carousel'
        release = self.release()
        for at, attempt, next_at in (
                ('09:00:00', 1, '09:10:00'), ('09:10:00', 2, '09:40:00'), ('09:40:00', 3, '10:40:00')):
            with self.subTest(at=at):
                self.tick_at(f'2026-10-13T{at}+00:00')
                publication = self.publication(release)
                self.assertEqual((publication['state'], publication['attempts']), ('failed', attempt))
                self.assertEqual(publication['next_try_at'], f'2026-10-13T{next_at}+00:00')
                self.assertEqual(registry.get_release(release['id'])['state'], 'publishing')
                self.assertEqual(registry.events(kind='publish_failed'), [])
                self.tick_at(common.parse(publication['next_try_at']) - dt.timedelta(seconds=1))
                self.assertEqual(self.publication(release)['attempts'], attempt)
        os.environ.pop('NET_FAKE_FAIL')
        self.assertEqual(self.tick_at('2026-10-13T10:40:00+00:00')['published'], 1)
        publication = self.publication(release)
        self.assertEqual((publication['state'], publication['attempts'], publication['next_try_at']),
                         ('published', 4, None))
        self.assertIsNone(publication['error'])

    def test_retries_exhausted_emit_one_final_error(self):
        self.connected()
        os.environ['NET_FAKE_FAIL'] = 'instagram:carousel'
        release = self.release()
        with mock.patch.object(fake.Platform, 'check_access', autospec=True,
                               return_value={'ok': True}) as access:
            self.tick_at(release['slot_at'])
            self.tick_at('2026-10-13T09:10:00+00:00')
            summary = self.tick_at('2026-10-13T09:40:00+00:00')
            access.assert_called_once()
        self.assertEqual(summary['failed'], 1)
        publication = self.publication(release)
        self.assertEqual((publication['state'], publication['attempts'], publication['next_try_at']),
                         ('failed', 3, None))
        self.assertEqual(registry.get_release(release['id'])['state'], 'publish_failed')
        events = registry.events(kind='publish_failed')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'error')
        self.assertEqual(events[0]['message'],
                         'Instagram отказал в публикации карусели 13.10: тестовый отказ площадки')
        self.assertTrue(events[0]['dedup'])
        self.assertEqual(common.read_json(common.RELEASES / release['id'] / 'receipts' /
                                         'instagram-carousel.json'), {})
        publisher.tick()
        self.assertEqual(self.publication(release)['attempts'], 3)
        self.assertEqual(len(registry.events(kind='publish_failed')), 1)

    def test_permanent_failure_does_not_retry(self):
        self.connected()
        release = self.release()
        result = {'ok': False, 'error': 'Нет прав', 'retryable': False, 'receipt': {'code': 403}}
        with mock.patch.object(fake.Platform, 'publish', return_value=result) as publish:
            self.assertEqual(self.tick_at(release['slot_at'])['failed'], 1)
            self.tick_at('2026-10-13T10:00:00+00:00')
            publish.assert_called_once()
        self.assertEqual(self.publication(release)['attempts'], 1)
        self.assertIsNone(self.publication(release)['next_try_at'])
        self.assertIn('Нет прав', registry.events(kind='publish_failed')[0]['message'])

    def test_partial_success_waits_until_other_platform_is_resolved(self):
        self.connected()
        os.environ['NET_FAKE_FAIL'] = 'instagram:reels'
        release = self.release(kind='video')
        self.tick_at(release['slot_at'])
        self.assertEqual(self.publication(release, 'youtube')['state'], 'published')
        self.assertEqual(registry.get_release(release['id'])['state'], 'publishing')
        self.tick_at('2026-10-13T15:10:00+00:00')
        self.assertEqual(self.tick_at('2026-10-13T15:40:00+00:00')['published'], 1)
        self.assertEqual(self.publication(release, 'instagram')['state'], 'failed')
        self.assertEqual(self.publication(release, 'youtube')['attempts'], 1)
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')
        self.assertEqual(len(self.fake_log('youtube')), 1)
        self.assertEqual(len(registry.events(kind='published')), 1)
        self.assertEqual(len(registry.events(kind='publish_failed')), 1)
        self.assertEqual(common.read_json(common.RELEASES / release['id'] / 'receipts' /
                                         'youtube-shorts.json'), {'fake': True})

    def test_only_enabled_format_is_scheduled(self):
        self.connected(instagram=False, youtube=True)
        release = self.release(kind='video')
        self.tick_at(release['slot_at'])
        publications = registry.publications(release_id=release['id'])
        self.assertEqual([(p['platform'], p['format']) for p in publications], [('youtube', 'shorts')])
        self.assertEqual(set(registry.get_release(release['id'])['prepared']),
                         {'instagram:reels', 'youtube:shorts'})

    def test_preparation_failure_does_not_block_next_release(self):
        self.connected()
        bad = self.release()
        good = self.release(kind='video')
        prepare = self.media

        def fail_carousel(release, account):
            if release['kind'] == 'carousel':
                raise ValueError('Слайдов больше лимита')
            return prepare(release, account)

        self.prepare.side_effect = fail_carousel
        summary = self.tick_at(good['slot_at'])
        self.assertEqual(summary, {'prepared': 1, 'published': 1, 'failed': 1, 'held': 0})
        self.assertEqual(registry.get_release(bad['id'])['state'], 'failed')
        self.assertEqual(registry.publications(release_id=bad['id']), [])
        events = registry.events(kind='order_failed')
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]['level'], events[0]['release_id']), ('error', bad['id']))
        self.assertIn('Слайдов больше лимита', events[0]['message'])

    def test_caption_failure_and_mismatched_keys_are_preparation_errors(self):
        self.connected()
        release = self.release()
        self.build.side_effect = ValueError('Подпись длиннее 2200 знаков')
        publisher.tick()
        self.assertEqual(registry.get_release(release['id'])['state'], 'failed')
        self.assertEqual(len(registry.events(kind='order_failed')), 1)
        self.build.side_effect = None
        self.build.return_value = {}
        release = self.release(kind='video')
        publisher.tick()
        self.assertEqual(registry.get_release(release['id'])['state'], 'failed')
        self.assertEqual(len(registry.events(kind='order_failed')), 2)

    def test_adapter_exception_uses_backoff_and_other_platform_still_publishes(self):
        self.connected()
        release = self.release(kind='video')
        original = fake.Platform.publish

        def raising(adapter, fmt, item, account, **kwargs):
            if adapter.name == 'instagram':
                raise RuntimeError('Временный сбой')
            return original(adapter, fmt, item, account, **kwargs)

        with mock.patch.object(fake.Platform, 'publish', autospec=True, side_effect=raising):
            self.tick_at(release['slot_at'])
        failed = self.publication(release, 'instagram')
        self.assertEqual((failed['state'], failed['attempts'], failed['next_try_at']),
                         ('failed', 1, '2026-10-13T15:10:00+00:00'))
        self.assertEqual(self.publication(release, 'youtube')['state'], 'published')
        self.assertEqual(registry.get_release(release['id'])['state'], 'publishing')

    def test_access_cache_is_per_account_platform_and_expires_at_one_hour(self):
        common.write_json(common.CONFIG_FILE, {'stage_ahead': False})  # 2026-11-19: staging checks access an hour early
        self.connected()
        self.connected(id='second')
        first = self.release()
        self.release(account='second')
        later = self.release(kind='video', slot=common.parse(first['slot_at']) + dt.timedelta(hours=1))
        with mock.patch.object(fake.Platform, 'check_access', autospec=True,
                               return_value={'ok': True}) as access:
            self.tick_at(first['slot_at'])
            self.assertEqual(access.call_count, 2)
            self.tick_at('2026-10-13T09:59:59+00:00')
            self.assertEqual(access.call_count, 2)
            self.tick_at(later['slot_at'])
            self.assertEqual(access.call_count, 4)
        self.assertEqual(registry.kv_get('publisher:access:miss:instagram')['at'],
                         '2026-10-13T10:00:00+00:00')
        self.assertIsNotNone(registry.kv_get('publisher:access:miss:youtube'))

    def test_cached_access_failure_blocks_upload_and_is_not_rechecked(self):
        self.connected()
        carousel = self.release()
        video = self.release(kind='video', slot=carousel['slot_at'])
        with mock.patch.object(fake.Platform, 'check_access', autospec=True,
                               return_value={'ok': False, 'error': 'Токен недействителен'}) as access, \
                mock.patch.object(fake.Platform, 'publish') as publish:
            self.tick_at(carousel['slot_at'])
            publish.assert_not_called()
            self.assertEqual(access.call_count, 2)
        self.assertEqual(registry.get_release(carousel['id'])['state'], 'publish_failed')
        self.assertEqual(registry.get_release(video['id'])['state'], 'publish_failed')
        self.assertEqual(len(registry.events(kind='publish_failed')), 3)

    def test_retries_beyond_late_window_are_not_skipped(self):
        self.connected()
        os.environ['NET_FAKE_FAIL'] = 'instagram:carousel'
        release = self.release()
        self.tick_at('2026-10-13T15:00:00+00:00')
        self.assertEqual(self.publication(release)['next_try_at'], '2026-10-13T15:10:00+00:00')
        os.environ.pop('NET_FAKE_FAIL')
        self.tick_at('2026-10-13T15:10:00+00:00')
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')

    def test_dry_run_skips_access_and_passes_flag_to_adapter(self):
        self.connected()
        os.environ['NET_DRY_RUN'] = '1'
        release = self.release()
        with mock.patch.object(fake.Platform, 'check_access', side_effect=AssertionError('Network access')), \
                mock.patch.object(fake.Platform, 'publish', autospec=True,
                                  return_value={'ok': True, 'receipt': {'dry_run': True}}) as publish:
            self.tick_at(release['slot_at'])
            self.assertTrue(publish.call_args.kwargs['dry_run'])
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')
        self.assertIsNone(registry.kv_get('publisher:access:miss:instagram'))

    def test_receipt_write_error_is_recovered_without_duplicate_upload(self):
        self.connected()
        release = self.release()
        original = common.write_json

        def fail_receipt(path, data):
            if path.parent.name == 'receipts':
                raise OSError('Диск заполнен')
            return original(path, data)

        with mock.patch.object(common, 'write_json', side_effect=fail_receipt):
            self.assertEqual(self.tick_at(release['slot_at'])['failed'], 1)
        self.assertEqual(self.publication(release)['state'], 'published')
        self.assertEqual(registry.get_release(release['id'])['state'], 'publishing')
        self.assertEqual(publisher.tick()['published'], 1)
        self.assertEqual(len(self.fake_log('instagram')), 1)
        self.assertEqual(len(registry.events(kind='published')), 1)
        self.assertEqual(common.read_json(common.RELEASES / release['id'] / 'receipts' /
                                         'instagram-carousel.json'), {'fake': True})

    def test_interruption_before_first_attempt_still_checks_late_window(self):
        self.connected()
        release = self.release()
        publisher.tick()
        registry.set_release(release['id'], state='publishing')
        self.tick_at(common.parse(release['slot_at']) + dt.timedelta(hours=6, seconds=1))
        self.assertEqual(self.publication(release)['state'], 'skipped')
        self.assertEqual(self.publication(release)['attempts'], 0)
        self.assertEqual(registry.get_release(release['id'])['state'], 'publish_failed')
        self.assertEqual(self.fake_log('instagram'), [])

    def test_missing_account_after_preparation_is_a_permanent_publication_error(self):
        self.connected()
        release = self.release()
        publisher.tick()
        common.write_json(common.ACCOUNTS_FILE, {'accounts': []})
        self.assertEqual(self.tick_at(release['slot_at'])['failed'], 1)
        self.assertEqual(registry.get_release(release['id'])['state'], 'publish_failed')
        self.assertIn('Нет карточки аккаунта', registry.events(kind='publish_failed')[0]['message'])
        self.assertIsNone(self.publication(release)['next_try_at'])

    def test_interrupted_preparation_resumes_and_unknown_upload_is_not_repeated(self):
        self.connected()
        release = self.release(state='preparing')
        publisher.tick()
        self.assertEqual(registry.get_release(release['id'])['state'], 'ready')
        publication = self.publication(release)
        registry.set_release(release['id'], state='publishing')
        registry.set_publication(publication['id'], state='publishing', attempts=1)
        self.tick_at(release['slot_at'])
        self.assertEqual(self.fake_log('instagram'), [])
        self.assertEqual(registry.get_release(release['id'])['state'], 'publish_failed')
        self.assertIn('проверьте площадку', registry.events(kind='publish_failed')[0]['message'])

    def test_transient_access_failure_retries_and_is_not_cached(self):
        self.connected()
        release = self.release()
        with mock.patch.object(fake.Platform, 'check_access', autospec=True,
                               side_effect=[{'ok': False, 'error': 'Нет ответа', 'retryable': True},
                                            {'ok': True}]) as access:
            self.tick_at(release['slot_at'])
            self.assertEqual(access.call_count, 1)
            self.assertIsNone(registry.kv_get('publisher:access:miss:instagram'))
            self.assertEqual(registry.get_release(release['id'])['state'], 'publishing')
            self.assertEqual(self.publication(release)['next_try_at'], '2026-10-13T09:10:00+00:00')
            self.assertEqual(registry.events(kind='publish_failed'), [])
            self.tick_at('2026-10-13T09:10:00+00:00')
            self.assertEqual(access.call_count, 2)
        self.assertEqual(registry.get_release(release['id'])['state'], 'published')
        self.assertIsNotNone(registry.kv_get('publisher:access:miss:instagram'))


if __name__ == '__main__':
    unittest.main()
