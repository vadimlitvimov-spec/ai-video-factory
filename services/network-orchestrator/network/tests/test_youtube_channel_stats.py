"""Offline YouTube statistics tests (owner 19.10): schedule by age, deletions, shared quota, audience.

Real registry in the sandbox, fake Google: no network, no tokens."""
import datetime as dt
from unittest.mock import patch

from network import accounts, channel_stats, common, registry
from network import youtube_channel_stats as yc
from network.platforms import youtube
from network.tests.util import NetTest

CH = 'UCM4VfOygNAl9-sEtqOHVdUg'
NEW, OLD = 'newVideo001', 'oldVideo001'


class YouTubeStats(NetTest):
    def setUp(self):
        super().setUp()
        card = self.account()
        card.setdefault('platforms', {}).setdefault('youtube', {}).update(enabled=True, handle='@mathseed', channel_id=CH)
        accounts.save([card])
        self.now = common.now().replace(microsecond=0)
        self.videos = {NEW: self.now - dt.timedelta(hours=1), OLD: self.now - dt.timedelta(days=3)}
        self.listed = [NEW, OLD]
        self.calls = []
        for target, value in (('_credentials', {'return_value': ('fake-yt', True)}),
                              ('_request', {'side_effect': self.http}), ('_cache_thumb', {'return_value': None})):
            p = patch.object(yc, target, **value)
            p.start()
            self.addCleanup(p.stop)

    def http(self, url, params, access):
        self.assertEqual(access, 'fake-yt')
        path = 'analytics' if url == yc.ANALYTICS else url[len(yc.API):]
        self.calls.append((path, dict(params)))
        if path == 'channels':
            return {'items': [{'id': CH, 'snippet': {'title': 'MATHSEED', 'customUrl': '@mathseed'},
                               'statistics': {'subscriberCount': '8', 'videoCount': '2', 'viewCount': '10'},
                               'contentDetails': {'relatedPlaylists': {'uploads': 'UU1'}}}]}
        if path == 'playlistItems':
            return {'items': [{'contentDetails': {'videoId': v}} for v in self.listed]}
        if path == 'videos':
            return {'items': [{'id': v, 'snippet': {'channelId': CH, 'title': 'Ролик ' + v,
                                                    'publishedAt': common.iso(self.videos[v]).replace('+00:00', 'Z')},
                               'statistics': {'viewCount': '5', 'likeCount': '1', 'commentCount': '0'},
                               'contentDetails': {'duration': 'PT55S'}, 'status': {'privacyStatus': 'public'}}
                              for v in params['id'].split(',') if v in self.videos]}
        dims = params.get('dimensions')
        metrics = params['metrics'].split(',')
        if dims == 'ageGroup,gender':
            return {'columnHeaders': [{'name': 'ageGroup'}, {'name': 'gender'}, {'name': 'viewerPercentage'}],
                    'rows': [['age18-24', 'male', 60.0], ['age25-34', 'female', 30.0], ['age25-34', 'male', 10.0]]}
        if dims in ('insightTrafficSourceType', 'country', 'subscribedStatus', 'deviceType', 'creatorContentType'):
            rows = {'insightTrafficSourceType': [['SHORTS', 7], ['YT_SEARCH', 3]], 'country': [['RU', 9], ['KZ', 1]],
                    'subscribedStatus': [['UNSUBSCRIBED', 8], ['SUBSCRIBED', 2]], 'deviceType': [['MOBILE', 10]],
                    'creatorContentType': [['shorts', 10]]}[dims]
            return {'columnHeaders': [{'name': dims}, {'name': 'views'}], 'rows': rows}
        if dims == 'elapsedVideoTimeRatio':
            return {'columnHeaders': [{'name': 'elapsedVideoTimeRatio'}, {'name': 'audienceWatchRatio'},
                                      {'name': 'relativeRetentionPerformance'}], 'rows': []}
        names = ([dims] if dims else []) + metrics
        return {'columnHeaders': [{'name': n} for n in names], 'rows': []}

    def run_at(self, minutes):
        self.calls.clear()
        return yc.collect_account(accounts.get('miss'), self.now + dt.timedelta(minutes=minutes))

    def rows(self, sql, args=()):
        conn = channel_stats.connect()
        try:
            return channel_stats._rows(conn, sql, args)
        finally:
            conn.close()

    def snapshots(self, video):
        return self.rows('SELECT at FROM channel_media_snapshots WHERE media_id=?', ('yt:' + video,))

    def quota_used(self):
        return int((registry.kv_get(youtube._quota_key(), {}) or {}).get('general', 0))

    def asked(self, path):
        return [c for c in self.calls if c[0] == path]

    def test_first_run_reads_everything_and_charges_quota(self):
        result = self.run_at(0)
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['full_scan'])
        self.assertEqual(result['media'], 2)
        self.assertEqual(self.quota_used(), 3)          # channels + playlistItems + videos, analytics are free
        state = self.rows("SELECT demographics FROM channel_state WHERE platform='youtube'")[0]
        audience = state['demographics']
        self.assertEqual(set(audience), {'28', 'all'})
        self.assertEqual(audience['28']['traffic'], {'SHORTS': 7, 'YT_SEARCH': 3})
        self.assertEqual(audience['28']['country'], {'RU': 9, 'KZ': 1})
        self.assertEqual(audience['28']['subscribed']['UNSUBSCRIBED'], 8)
        self.assertEqual(audience['all']['age'], {'age18-24': 60.0, 'age25-34': 40.0})
        self.assertEqual(audience['all']['gender'], {'male': 70.0, 'female': 30.0})
        self.assertEqual(audience['all']['errors'], {})

    def test_old_video_follows_the_age_schedule(self):
        self.run_at(0)
        result = self.run_at(15)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['full_scan'])
        self.assertEqual(len(self.asked('playlistItems')), 1)
        self.assertEqual(self.asked('videos')[0][1]['id'], NEW)     # the 3-day-old one waits ~6 h
        self.assertEqual(len(self.snapshots(NEW)), 2)
        self.assertEqual(len(self.snapshots(OLD)), 1)
        dims = [c[1].get('dimensions') for c in self.asked('analytics')]
        self.assertNotIn('day', dims)                                 # channel days — hourly
        self.assertNotIn('ageGroup,gender', dims)                     # audience — every 6 h
        self.run_at(6 * 60)
        self.assertEqual(len(self.snapshots(OLD)), 2)
        self.assertIn('ageGroup,gender', [c[1].get('dimensions') for c in self.asked('analytics')])

    def test_deleted_video_is_marked_only_when_youtube_confirms(self):
        self.run_at(0)
        self.listed = [NEW]                       # gone from the list, but videos.list still returns it
        self.run_at(60)
        row = self.rows("SELECT deleted_at FROM channel_media WHERE media_id=?", ('yt:' + OLD,))[0]
        self.assertIsNone(row['deleted_at'])
        del self.videos[OLD]                      # now really deleted
        result = self.run_at(120)
        self.assertEqual(result['deleted'], 1)
        row = self.rows("SELECT deleted_at FROM channel_media WHERE media_id=?", ('yt:' + OLD,))[0]
        self.assertIsNotNone(row['deleted_at'])
        result = self.run_at(180)                 # not asked again once deleted
        self.assertEqual(result['deleted'], 0)
        self.assertNotIn(OLD, ','.join(c[1]['id'] for c in self.asked('videos')))

    def test_stats_stop_before_the_publishing_reserve(self):
        registry.kv_set(youtube._quota_key(), {'general': youtube.DAILY_UNITS - yc.STATS_RESERVE})
        result = self.run_at(0)
        self.assertFalse(result['ok'])
        self.assertIn('Квота YouTube', result['error'])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.quota_used(), youtube.DAILY_UNITS - yc.STATS_RESERVE)
