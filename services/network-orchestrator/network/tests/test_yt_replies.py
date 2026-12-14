"""Tests for YouTube comment replies quota reserve (2000) and 15-min poll interval."""
import datetime as dt
import unittest
from unittest import mock

from network import common, registry, yt_replies
from network.platforms import youtube as yt
from network.tests import util


class YTRepliesQuotaAndThrottle(util.NetTest):
    def setUp(self):
        super().setUp()
        common.write_json(common.CONFIG_FILE, {'youtube_replies': True})
        self.card = {
            'id': 'miss',
            'status': 'live',
            'platforms': {'youtube': {'enabled': True, 'channel_id': 'UC_TEST'}},
        }

    def _add_video(self, video_id='VID123', word='код'):
        rid = '20261207-miss-video'
        now = common.iso()
        registry.add_release({'id': rid, 'date': '2026-12-07', 'account': 'miss', 'kind': 'video',
                              'state': 'published', 'slot_at': now, 'start_at': now,
                              'order_mode': 'own-broll', 'order_slug': 'net-' + rid})
        registry.add_publication(rid, 'miss', 'youtube', 'shorts', state='published',
                                 published_at=now, remote_id=video_id, word=word)

    def test_poll_throttled_to_15_minutes_and_preview_or_force_bypasses(self):
        t0 = common.now()
        with mock.patch.object(yt_replies, 'videos', return_value={}) as vids:
            r0 = yt_replies.run(stamp=t0)
            self.assertFalse(r0.get('throttled'))
            self.assertEqual(vids.call_count, 1)

            r5 = yt_replies.run(stamp=t0 + dt.timedelta(minutes=5))
            self.assertTrue(r5.get('throttled'))
            self.assertEqual(vids.call_count, 1)

            r10 = yt_replies.run(stamp=t0 + dt.timedelta(minutes=10))
            self.assertTrue(r10.get('throttled'))
            self.assertEqual(vids.call_count, 1)

            # preview bypasses throttle and does not advance last_poll
            rp = yt_replies.run(stamp=t0 + dt.timedelta(minutes=10), preview=True)
            self.assertFalse(rp.get('throttled'))
            self.assertEqual(vids.call_count, 2)

            # force bypasses throttle
            rf = yt_replies.run(stamp=t0 + dt.timedelta(minutes=10), force=True)
            self.assertFalse(rf.get('throttled'))
            self.assertEqual(vids.call_count, 3)

            # 15 min after t0 runs normally
            r15 = yt_replies.run(stamp=t0 + dt.timedelta(minutes=15))
            self.assertFalse(r15.get('throttled'))
            self.assertEqual(vids.call_count, 4)

    def test_reserve_2000_blocks_reading_and_replying_without_losing_comments(self):
        self._add_video()
        # Used 7960 / 10000: reading (1 unit -> 7961 <= 8000) is allowed, replying (+50 -> 8011 > 8000) is deferred!
        registry.kv_set(yt._quota_key(), {'general': 7960, 'used': 7960})
        thread = {
            'id': 'TH1',
            'snippet': {
                'videoId': 'VID123',
                'canReply': True,
                'topLevelComment': {
                    'id': 'CM1',
                    'snippet': {
                        'videoId': 'VID123',
                        'publishedAt': common.iso(),
                        'authorChannelId': {'value': 'UC_VIEWER'},
                        'textOriginal': 'код',
                    },
                },
            },
            'replies': {'comments': []},
        }
        with mock.patch.object(yt_replies.accounts, 'get', return_value=self.card),              mock.patch.object(yt, '_access_token', return_value='TOK'),              mock.patch.object(yt, '_call', return_value=(200, {}, {'items': [thread]})) as api_call:
            res = yt_replies.run(force=True)
        self.assertEqual(res['matched'], 1)
        self.assertEqual(res['replied'], 0)
        self.assertEqual(res['deferred'], 1)
        # Only GET commentThreads happened, no POST comments
        self.assertEqual(api_call.call_count, 1)
        # Comment was NOT marked sending/failed, so it will be answered after quota reset
        self.assertFalse(registry.replied('yt:CM1'))

        # At 8000 / 10000 even reading is stopped before calling YouTube API
        registry.kv_set(yt._quota_key(), {'general': 8000, 'used': 8000})
        with mock.patch.object(yt_replies.accounts, 'get', return_value=self.card),              mock.patch.object(yt, '_access_token', return_value='TOK'),              mock.patch.object(yt, '_call') as api_call2:
            res2 = yt_replies.run(force=True)
        self.assertEqual(res2['failed'], 1)
        api_call2.assert_not_called()


if __name__ == '__main__':
    unittest.main()
