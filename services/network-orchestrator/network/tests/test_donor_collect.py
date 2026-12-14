"""Donor collection fixtures and transport fakes; no YouTube or Codex calls."""
import contextlib
import copy
import datetime as dt
import io
import json
import subprocess
import urllib.error
from unittest import mock

from network import common, donor_collect, registry
from network.tests import util


class DonorCollect(util.NetTest):
    def setUp(self):
        super().setUp()
        fixtures = common.CODE / 'network/tests/fixtures/donor_collect'
        self.data = common.read_json(fixtures / 'channel.json')
        self.cid = self.data['channel_id']
        self.channel = {'url': 'https://www.youtube.com/@FixtureAI', 'lang': 'ru', 'kind': 'carousel'}
        common.write_json(common.CONFIG_FILE, {'donor_channels': [self.channel]})
        self.real_channel = donor_collect._fetch_channel
        self.channel_fetch = self.enterContext(mock.patch.object(donor_collect, '_fetch_channel',
                                                                 return_value=self.data))
        self.sleep = self.enterContext(mock.patch.object(donor_collect.time, 'sleep'))

    def test_medians_both_thresholds_and_limits(self):
        result = donor_collect.collect()
        self.assertEqual(result, {'ok': True, 'channels': 1, 'videos': 15, 'candidates': 7, 'errors': []})
        self.assertEqual({d['id'] for d in registry.donors()},
                         {'yt:fixture0001', 'yt:fixture0002', 'yt:fixture0005', 'yt:fixture0007',
                          'yt:fixture0010', 'yt:fixture0014', 'yt:fixture0015'})
        for donor in registry.donors():
            self.assertEqual((donor['channel_median_views'], donor['channel_median_likes']), (900, 90))
            self.assertEqual((donor['channel'], donor['channel_id'], donor['platform']),
                             ('@FixtureAI', self.cid, 'youtube'))
            self.assertEqual((donor['lang'], donor['kind'], donor['status']), ('ru', 'carousel', 'candidate'))
        exact = registry.get_donor('yt:fixture0002')
        self.assertEqual((exact['views'], exact['likes'], exact['duration']), (900, 90, 180))
        first = registry.get_donor('yt:fixture0001')
        self.assertEqual(first['title'], 'AI & tools')
        self.assertEqual(first['comments'], 12)
        self.assertEqual(first['url'], 'https://www.youtube.com/shorts/fixture0001')

    def test_even_sample_keeps_fractional_medians(self):
        self.data['entries'] = self.data['entries'][:2]
        self.data['entries'][0].update(view_count=100, like_count=10)
        self.data['entries'][1].update(view_count=101, like_count=11)
        self.assertEqual(donor_collect.collect()['candidates'], 1)
        donor = registry.get_donor('yt:fixture0002')
        self.assertEqual((donor['channel_median_views'], donor['channel_median_likes']), (100.5, 10.5))

    def test_age_ramp_applies_to_views_and_likes(self):
        stamp = common.now()
        for hours in (0, 1, 6, 24, 48, 71, 72, 96):
            factor = min(1, max(1, hours) / 72)
            video = {'published_at': common.iso(stamp - dt.timedelta(hours=hours)), 'duration': 60,
                     'views': 720 * factor, 'likes': 72 * factor}
            with self.subTest(hours=hours):
                self.assertTrue(donor_collect._eligible(video, stamp, 14, 720, 72))
                self.assertFalse(donor_collect._eligible({**video, 'views': video['views'] - 1},
                                                         stamp, 14, 720, 72))
                self.assertFalse(donor_collect._eligible({**video, 'likes': video['likes'] - 1},
                                                         stamp, 14, 720, 72))

    def test_max_age_override_and_explicit_clock(self):
        common.write_json(common.CONFIG_FILE, {'donor_channels': [self.channel], 'donor_max_age_days': 1})
        self.assertEqual(donor_collect.collect()['candidates'], 2)
        common.write_json(common.CONFIG_FILE, {'donor_channels': [self.channel]})
        result = donor_collect.collect(now='2026-11-13T03:00:00+00:00')
        self.assertEqual(result['candidates'], 0)
        self.assertEqual(len(registry.donors()), 2)

    def test_repeat_refreshes_all_states_without_reset(self):
        donor_collect.collect()
        ids = ['yt:fixture0001', 'yt:fixture0002', 'yt:fixture0005', 'yt:fixture0007',
               'yt:fixture0010', 'yt:fixture0014']
        states = ['screened', 'picked', 'reserve', 'used', 'rejected', 'failed']
        original = registry.get_donor(ids[0])['collected_at']
        for donor_id, state in zip(ids, states):
            registry.set_donor(donor_id, status=state, score=8, verdict='take', tools=['n8n'],
                               picked_for='2026-10-13', used_by='release-1')
        for entry in self.data['entries']:
            entry['view_count'] *= 2
            entry['like_count'] *= 2
        result = donor_collect.collect()
        self.assertEqual(result['candidates'], 1)
        self.assertEqual(len(registry.donors()), 7)
        for donor_id, state in zip(ids, states):
            donor = registry.get_donor(donor_id)
            index = int(donor_id[-4:]) - 1
            self.assertEqual((donor['views'], donor['likes']),
                             (self.data['entries'][index]['view_count'], self.data['entries'][index]['like_count']))
            self.assertEqual((donor['status'], donor['score'], donor['tools'], donor['verdict']),
                             (state, 8, ['n8n'], 'take'))
            self.assertEqual((donor['picked_for'], donor['used_by']), ('2026-10-13', 'release-1'))
        self.assertEqual(registry.get_donor(ids[0])['collected_at'], original)
        self.assertEqual(registry.get_donor(ids[0])['channel_median_views'], 1800)

    def test_known_below_bar_still_refreshes(self):
        registry.upsert_donor({'id': 'yt:fixture0003', 'url': 'https://youtu.be/fixture0003',
                               'kind': 'carousel', 'views': 1, 'likes': 1})
        registry.set_donor('yt:fixture0003', status='rejected', score=2)
        self.assertEqual(donor_collect.collect()['candidates'], 7)
        known = registry.get_donor('yt:fixture0003')
        self.assertEqual((known['views'], known['likes'], known['status'], known['score']), (1800, 89, 'rejected', 2))

    def test_release_reference_prevents_reoffering_candidate(self):
        donor_collect.collect()
        registry.add_release({'id': '20261013-miss-carousel', 'date': '2026-10-13', 'account': 'miss',
                              'kind': 'carousel', 'slot_at': '2026-10-13T09:00:00+00:00',
                              'start_at': '2026-10-13T06:00:00+00:00', 'donor_id': 'yt:fixture0001'})
        self.assertEqual(donor_collect.collect()['candidates'], 6)
        self.assertEqual(registry.get_donor('yt:fixture0001')['status'], 'candidate')
        self.assertEqual(len(registry.donors()), 7)

    def test_channel_cache_is_used_on_next_collection(self):
        donor_collect.collect()
        donor_collect.collect()
        self.assertEqual(self.channel_fetch.call_args_list,
                         [mock.call('@FixtureAI', None), mock.call('@FixtureAI', self.cid)])
        self.assertEqual(registry.kv_get('donor_collect:channel:@FixtureAI'), self.cid)
        self.assertEqual(len(registry.donors()), 7)

    def test_invalid_cache_is_resolved_again(self):
        registry.kv_set('donor_collect:channel:@FixtureAI', {'id': 'broken'})
        self.assertTrue(donor_collect.collect()['ok'])
        self.channel_fetch.assert_called_once_with('@FixtureAI', None)

    def test_error_channel_does_not_stop_following_channel(self):
        broken = {**self.channel, 'url': 'https://www.youtube.com/@BrokenAI'}
        common.write_json(common.CONFIG_FILE, {'donor_channels': [broken, self.channel]})
        self.channel_fetch.side_effect = [donor_collect.FetchError('YouTube: канал недоступен'), self.data]
        result = donor_collect.collect()
        self.assertTrue(result['ok'])
        self.assertEqual((result['channels'], result['videos'], result['candidates']), (1, 15, 7))
        self.assertEqual(result['errors'], [{'channel': '@BrokenAI', 'error': 'YouTube: канал недоступен'}])
        self.assertEqual(registry.events(kind='donor_shortage'), [])

    def test_all_failures_emit_warning_without_raw_diagnostics(self):
        self.channel_fetch.side_effect = RuntimeError('Cookie: private-value')
        result = donor_collect.collect()
        self.assertFalse(result['ok'])
        self.assertEqual((result['channels'], result['videos'], result['candidates']), (0, 0, 0))
        self.assertNotIn('private-value', json.dumps(result))
        event = registry.events(kind='donor_shortage')[0]
        self.assertEqual((event['level'], event['dedup']), ('warn', 'donor_collect:shortage'))
        self.assertEqual(event['data']['channels'], 0)

    def test_429_retries_are_bounded_and_pause(self):
        self.channel_fetch.side_effect = [
            donor_collect.FetchError('429', retryable=True),
            urllib.error.HTTPError('https://www.youtube.com/', 429, 'Too Many Requests', {}, None),
            self.data]
        self.assertEqual(donor_collect.collect()['candidates'], 7)
        self.assertEqual(self.sleep.call_args_list, [mock.call(5), mock.call(10)])
        self.assertEqual(self.channel_fetch.call_count, 3)

    def test_repeated_429_eventually_fails_channel(self):
        self.channel_fetch.side_effect = donor_collect.FetchError('429', retryable=True)
        self.assertFalse(donor_collect.collect()['ok'])
        self.assertEqual(self.channel_fetch.call_count, 3)
        self.assertEqual(self.sleep.call_args_list, [mock.call(5), mock.call(10)])

    def test_dates_and_counters_come_from_ytdlp_without_other_requests(self):
        # 2026-10-18: the Shorts RSS answers 404 from the server; yt-dlp is the only source.
        with mock.patch('urllib.request.urlopen', side_effect=AssertionError('HTTP outside yt-dlp')), \
                mock.patch('urllib.request.OpenerDirector.open', side_effect=AssertionError('HTTP outside yt-dlp')):
            self.assertEqual(donor_collect.collect()['candidates'], 7)
        donor = registry.get_donor('yt:fixture0005')
        self.assertEqual((donor['published_at'], donor['views'], donor['likes'], donor['duration']),
                         ('2026-10-12T03:00:00+00:00', 300, 30, 60))
        self.assertFalse(hasattr(donor_collect, '_fetch_rss'))

    def test_missing_metrics_are_unknown_not_zero(self):
        self.data['entries'][0]['like_count'] = None
        self.assertEqual(donor_collect.collect()['candidates'], 6)
        self.assertIsNone(registry.get_donor('yt:fixture0001'))
        for entry in self.data['entries']:
            entry['like_count'] = None
        result = donor_collect.collect()
        self.assertFalse(result['ok'])
        self.assertEqual(len(result['errors']), 1)

    def test_upload_date_fallback_and_absent_date(self):
        entry = self.data['entries'][0]
        entry.pop('timestamp')
        donor_collect.collect()
        self.assertEqual(registry.get_donor('yt:fixture0001')['published_at'], '2026-10-07T00:00:00+00:00')
        self.data['entries'][1].pop('timestamp')
        self.data['entries'][1].pop('upload_date')
        self.assertEqual(donor_collect.collect()['candidates'], 6)

    def test_sample_limit_and_duplicate_ids(self):
        self.data['entries'].insert(0, copy.deepcopy(self.data['entries'][0]))
        extra = {**self.data['entries'][1], 'id': 'fixture0016', 'view_count': 999999, 'like_count': 99999}
        self.data['entries'].append(extra)
        result = donor_collect.collect()
        self.assertEqual((result['videos'], result['candidates']), (15, 7))
        self.assertIsNone(registry.get_donor('yt:fixture0016'))

    def test_foreign_channel_routes_to_video(self):
        common.write_json(common.CONFIG_FILE, {'donor_channels': [{**self.channel, 'lang': 'es', 'kind': 'video'}]})
        self.assertEqual(donor_collect.collect()['candidates'], 7)
        self.assertTrue(all(d['kind'] == 'video' and d['lang'] == 'es' for d in registry.donors()))

    def test_empty_channels_warn(self):
        self.data['entries'] = []
        result = donor_collect.collect()
        self.assertEqual((result['channels'], result['videos'], result['candidates']), (1, 0, 0))
        self.assertEqual(registry.events(kind='donor_shortage')[0]['level'], 'warn')

    def test_invalid_channel_and_mismatched_id_are_isolated(self):
        common.write_json(common.CONFIG_FILE, {'donor_channels': [{**self.channel, 'url': 'https://example.test/@AI'}]})
        self.assertFalse(donor_collect.collect()['ok'])
        self.channel_fetch.assert_not_called()
        common.write_json(common.CONFIG_FILE, {'donor_channels': [self.channel]})
        registry.kv_set('donor_collect:channel:@FixtureAI', 'UC' + 'B' * 22)
        self.assertFalse(donor_collect.collect()['ok'])
        self.assertEqual(registry.donors(), [])

    def test_main_json_and_exit_codes(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(donor_collect.main(['collect']), 0)
        self.assertEqual(json.loads(stdout.getvalue())['candidates'], 7)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(donor_collect.main(['wrong']), 2)
        self.assertFalse(json.loads(stdout.getvalue())['ok'])
        self.channel_fetch.side_effect = donor_collect.FetchError('Нет канала')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(donor_collect.main(['collect']), 1)

    def test_ytdlp_batch_uses_private_cookies_and_runtime_paths(self):
        common.write_text(common.YT_COOKIES, '# Netscape HTTP Cookie File\n')
        seen_paths = []

        def run(cmd, **kwargs):
            self.assertEqual(cmd[0], str(common.STATE / 'fake-yt-dlp'))
            self.assertIn('--no-flat-playlist', cmd)
            self.assertIn('--skip-download', cmd)
            self.assertEqual(cmd[cmd.index('--playlist-end') + 1], '15')
            self.assertEqual(cmd[cmd.index('--retries') + 1], '0')
            self.assertFalse(kwargs.get('shell', False))
            cookie_path = common.STATE / cmd[cmd.index('--cookies') + 1]
            self.assertNotEqual(cookie_path, common.YT_COOKIES)
            self.assertEqual(cookie_path.read_text(), '# Netscape HTTP Cookie File\n')
            self.assertEqual(cookie_path.stat().st_mode & 0o777, 0o600)
            seen_paths.append(cookie_path)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(self.data), '')

        with mock.patch.object(common, 'YTDLP', common.STATE / 'fake-yt-dlp'), \
                mock.patch.object(donor_collect.subprocess, 'run', side_effect=run) as proc:
            self.assertEqual(self.real_channel('@FixtureAI')['channel_id'], self.cid)
            self.real_channel('@FixtureAI', self.cid)
        self.assertEqual(proc.call_args_list[0].args[0][-1], 'https://www.youtube.com/@FixtureAI/shorts')
        self.assertEqual(proc.call_args_list[1].args[0][-1], 'https://www.youtube.com/channel/' + self.cid + '/shorts')
        self.assertTrue(all(not path.exists() for path in seen_paths))
        self.assertEqual(common.YT_COOKIES.read_text(), '# Netscape HTTP Cookie File\n')

    def test_transport_errors_do_not_expose_stderr(self):
        common.write_text(common.YT_COOKIES, '# Netscape HTTP Cookie File\n')
        for status, stderr, retryable in ((1, 'HTTP Error 429; Cookie: private-value', True),
                                           (1, 'Sign in to confirm; Cookie: private-value', False)):
            with self.subTest(status=status, retryable=retryable), \
                    mock.patch.object(donor_collect.subprocess, 'run',
                                      return_value=subprocess.CompletedProcess([], status, '', stderr)):
                with self.assertRaises(donor_collect.FetchError) as caught:
                    self.real_channel('@FixtureAI')
                self.assertEqual(caught.exception.retryable, retryable)
                self.assertNotIn('private-value', str(caught.exception))


if __name__ == '__main__':
    import unittest
    unittest.main()
