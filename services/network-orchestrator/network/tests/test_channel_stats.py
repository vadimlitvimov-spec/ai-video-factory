"""Offline account-statistics tests: real registry in a sandbox, fixed clock, fake auth, HTTP and CDN."""
import datetime as dt
from types import SimpleNamespace
from unittest.mock import patch

from network import channel_stats as cs
from network import common, registry
from network.tests.util import NetTest


class ChannelStats(NetTest):
    def setUp(self):
        super().setUp()
        card = self.account()
        card['platforms']['instagram'].update(enabled=True, username='demo_account', user_id='178414000000011')
        from network import accounts
        accounts.save([card])
        self.token = {'access_token': 'fake-ig', 'api': 'instagram', 'api_version': 'v25.0',
                      'user_id': '178414000000011'}
        self.auth = SimpleNamespace(token=lambda platform, account: self.token)
        for target, value in (('_auth', {'return_value': self.auth}), ('_get', {'side_effect': self.http}),
                              ('_download', {'side_effect': lambda url: b'\xff\xd8jpeg'}),
                              ('_probe_duration', {'side_effect': self.probe})):
            p = patch.object(cs, target, **value)
            p.start()
            self.addCleanup(p.stop)
        self.calls = []
        self.blocked = False
        self.refuse = set()
        self.now = common.now()
        self.media = [
            {'id': '111', 'media_type': 'VIDEO', 'media_product_type': 'REELS', 'permalink': 'https://ig/reel/a',
             'timestamp': common.iso(self.now - dt.timedelta(hours=20)).replace('+00:00', '+0000'),
             'caption': 'Ролик', 'like_count': 3, 'comments_count': 1,
             'thumbnail_url': 'https://scontent.cdninstagram.com/a.jpg',
             'media_url': 'https://scontent.cdninstagram.com/a.mp4'},
            {'id': '222', 'media_type': 'CAROUSEL_ALBUM', 'media_product_type': 'FEED', 'permalink': 'https://ig/p/b',
             'timestamp': common.iso(self.now - dt.timedelta(days=3)), 'caption': 'Карусель',
             'like_count': 0, 'comments_count': 5, 'media_url': 'https://scontent.cdninstagram.com/b.jpg'},
        ]
        self.media_count = None
        self.probed = []

    def probe(self, url):
        self.probed.append(url)
        return 45.5

    def http(self, url, params, token):
        self.calls.append((url, dict(params or {})))
        self.assertEqual(token, 'fake-ig')
        if self.blocked:
            raise cs.ApiError(200, 'API access blocked.', 400)
        path = url.split('/v25.0/', 1)[1]
        if path == 'me':
            return {'username': 'demo_account', 'followers_count': 2, 'follows_count': 0,
                    'media_count': self.media_count if self.media_count is not None else len(self.media)}
        if path == 'me/media':
            return {'data': self.media, 'paging': {'cursors': {'after': 'x'}}}
        metrics = params['metric'].split(',')
        refused = [m for m in metrics if m in self.refuse]
        if refused:
            raise cs.ApiError(100, 'Instagram Insights Media API endpoint does not support the metrics: '
                              + ', '.join(refused) + '. Please refer to https://developers.facebook.com/docs', 400)
        if path == 'me/insights' and params['metric'] == 'follower_demographics':
            return {'data': []}
        return {'data': [{'name': m, 'total_value': {'value': 7}} for m in metrics]}

    def rows(self, sql, args=()):
        conn = cs.connect()
        try:
            return cs._rows(conn, sql, args)
        finally:
            conn.close()

    def insight_calls(self, media_id):
        return [c for c in self.calls if c[0].endswith(f'/{media_id}/insights')]

    def test_collects_profile_posts_days_and_links_publications(self):
        pid = registry.add_publication('rel-1', 'miss', 'instagram', 'reels', state='published', remote_id='111',
                                       published_at=common.iso(self.now - dt.timedelta(hours=20)))
        dm = self.tmp / 'dm-stats.json'
        common.write_json(dm, {'all_time': [{'media_id': '111', 'comments': 4, 'bot_delivered': 2,
                                             'keyword': 'скиллы'}]})
        config = common.read_json(common.CONFIG_FILE, {}) or {}
        common.write_json(common.CONFIG_FILE, {**config, 'dm_stats_file': str(dm)})
        result = cs.collect()
        self.assertTrue(result['accounts'][0]['ok'], result)
        media = {r['media_id']: r for r in self.rows('SELECT * FROM channel_media')}
        self.assertEqual(set(media), {'111', '222'})
        self.assertEqual(media['111']['publication_id'], pid)
        self.assertEqual(media['111']['metrics']['avg_watch_ms'], 7)
        self.assertEqual(media['111']['metrics']['saves'], 7)
        self.assertEqual(media['111']['metrics']['skip_rate'], 7)
        self.assertEqual(media['111']['duration'], 45.5)          # video length for «8,4 с / 18 %»
        self.assertIsNone(media['222']['duration'])               # carousels have none
        self.assertEqual(self.probed, ['https://scontent.cdninstagram.com/a.mp4'])
        self.assertEqual(media['222']['metrics']['profile_visits'], 7)
        self.assertEqual(media['111']['funnel'], {'comments': 4, 'bot_delivered': 2, 'keyword': 'скиллы'})
        self.assertEqual(media['111']['thumb'], '111.jpg')
        self.assertTrue((cs.thumbs_dir() / '222.jpg').exists())
        snap = self.rows('SELECT * FROM channel_snapshots')
        self.assertEqual(snap[0]['metrics'], {'followers': 2, 'follows': 0, 'posts': 2})
        days = self.rows('SELECT * FROM channel_days ORDER BY day DESC')
        self.assertEqual(len(days), cs.SETTLE_DAYS + 1 + cs.BACKFILL_PER_RUN)
        self.assertEqual(days[0]['day'], common.msk_date())
        self.assertEqual(days[0]['final'], 0)
        self.assertEqual(days[-1]['final'], 1)
        self.assertEqual(days[0]['metrics']['profile_views'], 7)
        state = self.rows('SELECT * FROM channel_state')[0]
        self.assertIsNone(state['error'])
        self.assertEqual(state['profile']['followers_count'], 2)
        self.assertEqual(state['demographics'], {})
        self.assertEqual(len(self.rows('SELECT * FROM channel_media_snapshots')), 2)
        common.set_now(self.now + dt.timedelta(hours=1))
        cs.collect()
        self.assertEqual(len(self.probed), 1)                     # the length is probed once, then kept
        self.assertEqual(self.rows("SELECT duration FROM channel_media WHERE media_id='111'")[0]['duration'], 45.5)

    def test_old_table_gets_duration_column(self):
        conn = registry.connect()
        conn.executescript(cs.SCHEMA.replace(', duration REAL', ''))
        conn.close()
        cs.collect()
        self.assertEqual(self.rows("SELECT duration FROM channel_media WHERE media_id='111'")[0]['duration'], 45.5)

    def test_refused_metric_is_dropped_and_remembered(self):
        self.refuse = {'profile_activity'}
        cs.collect()
        media = {r['media_id']: r for r in self.rows('SELECT * FROM channel_media')}
        self.assertNotIn('profile_activity', media['222']['metrics'])
        self.assertEqual(media['222']['metrics']['views'], 7)
        self.assertEqual(registry.kv_get('channels:refused:FEED'), ['profile_activity'])
        self.calls.clear()
        common.set_now(self.now + dt.timedelta(hours=6))
        cs.collect()
        asked = self.insight_calls('222')
        self.assertEqual(len(asked), 1)
        self.assertNotIn('profile_activity', asked[0][1]['metric'])

    def test_cadence_by_age(self):
        cs.collect()
        self.calls.clear()
        common.set_now(self.now + dt.timedelta(hours=1))
        cs.collect()
        self.assertEqual(len(self.insight_calls('111')), 1)   # 21 h old: every run
        self.assertEqual(len(self.insight_calls('222')), 0)   # 3 days old: every 6 h
        common.set_now(self.now + dt.timedelta(hours=6))
        cs.collect()
        self.assertEqual(len(self.insight_calls('222')), 1)
        self.assertEqual(len(self.rows("SELECT * FROM channel_media_snapshots WHERE media_id='111'")), 3)

    def test_fresh_post_every_15_minutes_days_hourly(self):
        self.media[0]['timestamp'] = common.iso(self.now - dt.timedelta(hours=1))
        days = lambda: [c for c in self.calls if c[0].endswith('/me/insights') and 'since' in c[1]]
        cs.collect()
        self.assertTrue(days())
        self.calls.clear()
        common.set_now(self.now + dt.timedelta(minutes=15))
        cs.collect()
        self.assertEqual(len(self.insight_calls('111')), 1)   # 1 h 15 min old: every 15-min run
        self.assertEqual(len(self.insight_calls('222')), 0)   # 3 days old: every 6 h
        self.assertEqual(days(), [])                          # account days at most hourly
        common.set_now(self.now + dt.timedelta(minutes=60))
        cs.collect()
        self.assertTrue(days())
        self.assertEqual(len(self.rows("SELECT * FROM channel_media_snapshots WHERE media_id='111'")), 3)

    def test_deleted_post_marks_publication_once_list_is_complete(self):
        pid = registry.add_publication('rel-2', 'miss', 'instagram', 'carousel', state='published', remote_id='222',
                                       published_at=common.iso(self.now - dt.timedelta(days=3)))
        cs.collect()
        gone = self.media.pop()
        self.media_count = 2                      # the profile still counts it: a short list proves nothing
        common.set_now(self.now + dt.timedelta(hours=1))
        cs.collect()
        self.assertEqual(registry.get_publication(pid)['state'], 'published')
        self.assertIsNone(self.rows("SELECT deleted_at FROM channel_media WHERE media_id='222'")[0]['deleted_at'])
        self.media_count = None
        common.set_now(self.now + dt.timedelta(hours=2))
        cs.collect()
        publication = registry.get_publication(pid)
        self.assertEqual((publication['state'], publication['error']), ('skipped', 'Пост удалён в Instagram'))
        self.assertTrue(self.rows("SELECT deleted_at FROM channel_media WHERE media_id='222'")[0]['deleted_at'])
        self.assertEqual([e['kind'] for e in registry.events()].count('post_deleted'), 1)
        self.media.append(gone)
        common.set_now(self.now + dt.timedelta(hours=3))
        cs.collect()
        self.assertIsNone(self.rows("SELECT deleted_at FROM channel_media WHERE media_id='222'")[0]['deleted_at'])

    def test_blocked_api_keeps_data_and_records_error(self):
        cs.collect()
        self.blocked = True
        common.set_now(self.now + dt.timedelta(hours=1))
        with patch('builtins.print'):
            code = cs.main([])
        self.assertEqual(code, 1)
        state = self.rows('SELECT * FROM channel_state')[0]
        self.assertIn('API access blocked', state['error'])
        self.assertEqual(state['profile']['followers_count'], 2)          # last good profile kept
        self.assertEqual(len(self.rows('SELECT * FROM channel_media')), 2)

    def test_missing_token_is_an_account_error(self):
        self.token = None
        result = cs.collect()
        self.assertFalse(result['accounts'][0]['ok'])
        self.assertIn('не подключён', self.rows('SELECT * FROM channel_state')[0]['error'])
        self.assertEqual(self.calls, [])
