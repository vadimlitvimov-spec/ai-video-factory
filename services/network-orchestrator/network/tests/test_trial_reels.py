"""Unit tests for the Trial Reels branch (instagram trial_params, trial_reels orchestration, auto-DM registration)."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from network import common, content_plan, registry, trial_reels
from network.platforms import instagram


class TrialReelsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='test-trial-reels-'))
        self.orig = {
            'STATE': common.STATE,
            'RELEASES': common.RELEASES,
            'LOGS': common.LOGS,
            'REGISTRY_DB': common.REGISTRY_DB,
            'CONFIG_FILE': common.CONFIG_FILE,
            'ACCOUNTS_FILE': common.ACCOUNTS_FILE,
            'JOBS_ROOT': trial_reels.JOBS_ROOT,
        }
        common.STATE = self.tmp / 'state'
        common.RELEASES = self.tmp / 'releases'
        common.LOGS = self.tmp / 'logs'
        common.REGISTRY_DB = self.tmp / 'registry.sqlite'
        common.CONFIG_FILE = self.tmp / 'config.json'
        common.ACCOUNTS_FILE = self.tmp / 'accounts.json'
        trial_reels.JOBS_ROOT = self.tmp / 'jobs'
        for d in (common.STATE, common.RELEASES, common.LOGS, trial_reels.JOBS_ROOT):
            d.mkdir(parents=True, exist_ok=True)
        self.card = {
            'id': 'creator-alpha',
            'status': 'pilot',
            'nick': 'demo_creator_2',
            'platforms': {
                'instagram': {
                    'enabled': True,
                    'username': 'demo_creator_2',
                    'user_id': '178414000000012',
                    'formats': ['reels'],
                },
                'youtube': {'enabled': True, 'formats': ['shorts']},
            },
        }
        common.write_json(common.ACCOUNTS_FILE, {'accounts': [self.card]})
        common.write_json(common.CONFIG_FILE, {
            'instagram_public_media_base_url': 'https://media.example.com/root',
            'require_approval': True,
            'trial_reels': {
                'enabled': True,
                'accounts': ['creator-alpha'],
                'delay_hours': 5,
                'graduation_strategy': 'MANUAL',
                'max_parallel': 1,
                'min_voice_chars': 2500,
                'min_agy_week_pct': 10.0,
                'since_date': '2026-12-08',
            },
        })

    def tearDown(self):
        for k, v in self.orig.items():
            if k == 'JOBS_ROOT':
                trial_reels.JOBS_ROOT = v
            else:
                setattr(common, k, v)

    def _fake_media(self, rid='20261208-creator-alpha-video-1'):
        mdir = common.RELEASES / rid / 'media'
        mdir.mkdir(parents=True, exist_ok=True)
        v = mdir / 'trial-video.mp4'
        c = mdir / 'trial-cover.jpg'
        v.write_bytes(b'fake-mp4-content')
        c.write_bytes(b'fake-jpg-content')
        return str(v), str(c)

    def test_instagram_trial_reel_params_and_no_share_to_feed(self):
        v, c = self._fake_media()
        receipt = {}
        item = {'video': v, 'cover': c, 'caption': 'Новый хук\n\nПиши слово', 'graduation_strategy': 'MANUAL'}
        params = instagram._reel_params(item, Path(c), receipt, fmt='trial_reels')
        self.assertEqual(params['media_type'], 'REELS')
        self.assertNotIn('share_to_feed', params)
        self.assertEqual(params['is_ai_generated'], 'true')
        self.assertEqual(json.loads(params['trial_params']), {'graduation_strategy': 'MANUAL'})
        self.assertTrue(receipt.get('trial'))

        # Regular reels still send share_to_feed='true' and no trial_params
        reg_receipt = {}
        reg_params = instagram._reel_params(item, Path(c), reg_receipt, fmt='reels')
        self.assertEqual(reg_params['share_to_feed'], 'true')
        self.assertNotIn('trial_params', reg_params)

    def test_instagram_subcode_2207081_permanent_error(self):
        with self.assertRaises(instagram.Failure) as ctx:
            instagram._api_error({'_http_status': 400, 'error': {'code': 10, 'error_subcode': 2207081}})
        self.assertFalse(ctx.exception.retryable)
        self.assertIn('200', str(ctx.exception))

    def test_instagram_publish_trial_reels_sends_trial_params(self):
        v, c = self._fake_media()
        item = {'video': v, 'cover': c, 'caption': 'Новый хук', 'graduation_strategy': 'MANUAL'}
        creds = {'access_token': 'tok', 'user_id': '178414000000012', 'api': 'instagram'}
        calls = []

        def fake_request(method, url, *, token, params=None, **kw):
            calls.append((method, url, params))
            if url.endswith('/me'):
                return {'user_id': '178414000000012', 'username': 'demo_creator_2'}
            if url.endswith('/content_publishing_limit'):
                return {'data': [{'quota_usage': 5, 'config': {'quota_total': 50, 'quota_duration': 86400}}]}
            if url.endswith('/media'):
                return {'id': '180000000001'}
            if url.endswith('/180000000001'):
                return {'status_code': 'FINISHED'}
            if url.endswith('/media_publish'):
                return {'id': '180000000999'}
            if url.endswith('/180000000999'):
                return {'permalink': 'https://www.instagram.com/reel/TRIAL123/'}
            raise AssertionError(f'Unexpected request: {method} {url}')

        with mock.patch.object(instagram, '_token', return_value=creds), \
             mock.patch.object(instagram, '_request', side_effect=fake_request):
            res = instagram.publish('trial_reels', item, self.card)

        self.assertTrue(res['ok'])
        self.assertEqual(res['remote_id'], '180000000999')
        self.assertEqual(res['permalink'], 'https://www.instagram.com/reel/TRIAL123/')
        create_call = next(p for m, u, p in calls if u.endswith('/media'))
        self.assertNotIn('share_to_feed', create_call)
        self.assertEqual(json.loads(create_call['trial_params']), {'graduation_strategy': 'MANUAL'})

    def test_tick_disabled_does_nothing(self):
        cfg = common.config()
        cfg['trial_reels']['enabled'] = False
        common.write_json(common.CONFIG_FILE, cfg)
        res = trial_reels.tick('2026-12-08T12:00:00+00:00')
        self.assertEqual(res, {'enabled': False})

    def test_discover_delay_approval_publish_and_dm_rule(self):
        rid = '20261208-creator-alpha-video-1'
        slug = 'net-' + rid
        job = trial_reels.JOBS_ROOT / slug
        (job / 'broll' / 'renders').mkdir(parents=True)
        (job / 'voice').mkdir(parents=True)
        (job / 'broll' / 'renders' / 'broll.mp4').write_bytes(b'x')
        (job / 'voice' / 'narration.mp3').write_bytes(b'x')

        slot = '2026-12-08T06:00:00+00:00'
        with registry.tx() as conn:
            registry._insert(conn, 'releases', {
                'id': rid, 'date': '2026-12-08', 'account': 'creator-alpha', 'kind': 'video',
                'slot_at': slot, 'start_at': '2026-12-08T03:00:00+00:00', 'donor_id': 'yt:abc',
                'state': 'ready', 'order_mode': 'own-broll', 'order_slug': slug,
                'out': {'job': str(job)},
                'prepared': {'instagram:reels': {'caption': 'Старый хук\n\nПиши «рекрутер»', 'word': 'рекрутер'}},
                'created_at': slot, 'updated_at': slot,
            })

        # Discover adds pending row with +5h publish_at (11:00 UTC)
        with mock.patch.object(trial_reels, '_budgets_ok', return_value=(False, 'hold')):
            r1 = trial_reels.tick('2026-12-08T05:00:00+00:00')
        self.assertEqual(r1['discovered'], 1)
        row = trial_reels.get(rid)
        self.assertEqual(row['state'], 'pending')
        self.assertEqual(row['word'], 'рекрутер')
        self.assertEqual(row['publish_at'], '2026-12-08T11:00:00+00:00')

        # Mark ready with fake media
        v, c = self._fake_media(rid)
        trial_reels._upsert(rid, {'state': 'ready', 'video': v, 'cover': c, 'caption': 'Новый хук\n\nПиши «рекрутер»'})

        # Before approval: does NOT publish even past publish_at
        with mock.patch.object(common, 'running', return_value=True), \
             mock.patch.object(content_plan, 'approved_at', return_value=None), \
             mock.patch.object(instagram, 'publish') as m_pub:
            trial_reels.tick('2026-12-08T12:00:00+00:00')
            m_pub.assert_not_called()

        # Approved at 05:30 UTC -> effective publish_at = 06:00 + 5h = 11:00 UTC.
        # At 09:00 UTC (2h before publish_at): stages ahead, does NOT publish yet.
        approved_t = dt.datetime(2026, 12, 8, 5, 30, tzinfo=dt.timezone.utc)
        with mock.patch.object(common, 'running', return_value=True), \
             mock.patch.object(content_plan, 'approved_at', return_value=approved_t), \
             mock.patch.object(instagram, 'stage', return_value={'ok': True, 'receipt': {'ready': True, 'container_id': 'c1'}}) as m_stage, \
             mock.patch.object(instagram, 'publish') as m_pub:
            r2 = trial_reels.tick('2026-12-08T09:00:00+00:00')
            self.assertEqual(r2['staged'], 1)
            m_stage.assert_called_once()
            m_pub.assert_not_called()

        # At 11:05 UTC: publishes as trial_reels and registers auto-DM rule!
        with mock.patch.object(common, 'running', return_value=True), \
             mock.patch.object(content_plan, 'approved_at', return_value=approved_t), \
             mock.patch.object(instagram, 'publish', return_value={
                 'ok': True, 'remote_id': '180000000777',
                 'permalink': 'https://www.instagram.com/reel/TRIAL777/', 'receipt': {'trial': True},
             }) as m_pub, \
             mock.patch.object(trial_reels.dm_rules, 'register', return_value={'ok': True}) as m_dm:
            r3 = trial_reels.tick('2026-12-08T11:05:00+00:00')
            self.assertEqual(r3['published'], 1)
            m_pub.assert_called_once()
            self.assertEqual(m_pub.call_args[0][0], 'trial_reels')
            m_dm.assert_called_once()
            dm_pub_arg = m_dm.call_args[0][0]
            self.assertEqual(dm_pub_arg['remote_id'], '180000000777')
            self.assertEqual(dm_pub_arg['word'], 'рекрутер')

        final_row = trial_reels.get(rid)
        self.assertEqual(final_row['state'], 'published')
        self.assertEqual(final_row['remote_id'], '180000000777')

    def test_since_slot_at_filters_earlier_slots_same_day(self):
        cfg = common.config()
        cfg['trial_reels']['since_date'] = '2026-12-07'
        cfg['trial_reels']['since_slot_at'] = '2026-12-07T15:00:00+00:00'
        common.write_json(common.CONFIG_FILE, cfg)

        for rid, slot in [
            ('20261207-creator-alpha-video-3', '2026-12-07T12:00:00+00:00'),
            ('20261207-creator-alpha-video-4', '2026-12-07T15:00:00+00:00'),
        ]:
            slug = 'net-' + rid
            job = trial_reels.JOBS_ROOT / slug
            (job / 'broll' / 'renders').mkdir(parents=True)
            (job / 'voice').mkdir(parents=True)
            (job / 'broll' / 'renders' / 'broll.mp4').write_bytes(b'x')
            (job / 'voice' / 'narration.mp3').write_bytes(b'x')
            with registry.tx() as conn:
                registry._insert(conn, 'releases', {
                    'id': rid, 'date': '2026-12-07', 'account': 'creator-alpha', 'kind': 'video',
                    'slot_at': slot, 'start_at': slot, 'donor_id': 'yt:d',
                    'state': 'ready', 'order_mode': 'own-broll', 'order_slug': slug,
                    'out': {'job': str(job)},
                    'prepared': {'instagram:reels': {'caption': 'cap', 'word': 'слово'}},
                    'created_at': slot, 'updated_at': slot,
                })

        with mock.patch.object(trial_reels, '_budgets_ok', return_value=(False, 'hold')):
            res = trial_reels.tick('2026-12-07T11:00:00+00:00')
        self.assertEqual(res['discovered'], 1)
        self.assertIsNone(trial_reels.get('20261207-creator-alpha-video-3'))
        self.assertIsNotNone(trial_reels.get('20261207-creator-alpha-video-4'))


    def test_dynamic_parallel_fills_when_main_idle(self):
        # Without total_parallel -> uses max_parallel
        self.assertEqual(trial_reels._effective_max_parallel({'max_parallel': 2, 'total_parallel': 0}), 2)

        opts = {'max_parallel': 2, 'total_parallel': 6}
        for main_n, expected in [(4, 2), (3, 3), (2, 4), (1, 5), (0, 6), (5, 2), (None, 2)]:
            with mock.patch.object(trial_reels, '_active_main_builds', return_value=main_n):
                self.assertEqual(trial_reels._effective_max_parallel(opts), expected)

        # Verify _start_builds starts 6 when main_active=0 and 2 when main_active=4
        for i in range(7):
            rid = f'20261208-creator-alpha-video-{i}'
            slot = f'2026-12-08T0{i}:00:00+00:00'
            with registry.tx() as conn:
                registry._insert(conn, 'releases', {
                    'id': rid, 'date': '2026-12-08', 'account': 'creator-alpha', 'kind': 'video',
                    'slot_at': slot, 'start_at': slot, 'donor_id': 'yt:d',
                    'state': 'ready', 'order_mode': 'own-broll', 'order_slug': 'net-' + rid,
                    'created_at': slot, 'updated_at': slot,
                })
            trial_reels._upsert(rid, {
                'account': 'creator-alpha', 'order_slug': 'net-' + rid,
                'state': 'pending', 'publish_at': slot,
            })

        full_opts = dict(trial_reels.DEFAULTS, max_parallel=2, total_parallel=6)
        with mock.patch.object(trial_reels, '_budgets_ok', return_value=(True, 'ok')),              mock.patch.object(trial_reels, '_active_main_builds', return_value=4),              mock.patch.object(trial_reels, '_unit_active', return_value=False),              mock.patch.object(trial_reels.subprocess, 'run') as m_run:
            started, hold = trial_reels._start_builds(full_opts, common.parse('2026-12-08T00:00:00+00:00'))
            self.assertIsNone(hold)
            self.assertEqual(started, 2)
            self.assertEqual(m_run.call_count, 2)

        with mock.patch.object(trial_reels, '_budgets_ok', return_value=(True, 'ok')),              mock.patch.object(trial_reels, '_active_main_builds', return_value=0),              mock.patch.object(trial_reels, '_unit_active', return_value=False),              mock.patch.object(trial_reels.subprocess, 'run') as m_run:
            started, hold = trial_reels._start_builds(full_opts, common.parse('2026-12-08T00:00:00+00:00'))
            self.assertIsNone(hold)
            self.assertEqual(started, 4)  # 2 already building + 4 new = 6 total
            self.assertEqual(m_run.call_count, 4)

if __name__ == '__main__':
    unittest.main()
