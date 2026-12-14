"""Offline statistics tests: real registry, fixed clock, fake auth and HTTP."""
import contextlib
import datetime as dt
import io
import json
import os
from types import SimpleNamespace
import urllib.error
from unittest.mock import patch

from network import common, registry, stats
from network.tests.util import NetTest


class Stats(NetTest):
    def setUp(self):
        super().setUp()
        self.account()
        self.credentials = {
            'instagram': {'access_token': 'fake-ig', 'api': 'instagram'},
            'youtube': {'access_token': 'fake-yt', 'scope': stats.YT_ANALYTICS_SCOPE},
        }
        self.auth = SimpleNamespace(token=lambda platform, account: self.credentials.get(platform),
                                    access_token=lambda account: 'fake-refreshed')
        self.calls = []
        self.start = common.now()
        self.auth_patch = patch.object(stats, '_auth', return_value=self.auth)
        self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)
        self.http_patch = patch.object(stats, '_request', side_effect=self.http)
        self.http_mock = self.http_patch.start()
        self.addCleanup(self.http_patch.stop)

    def publication(self, platform='instagram', fmt='carousel', age=1, account='miss', **changes):
        remote_id = changes.pop('remote_id', f'remote-{len(registry.publications()) + 1}')
        return registry.add_publication(f'release-{remote_id}', account, platform, fmt, state='published',
            remote_id=remote_id, published_at=common.iso(common.now() - dt.timedelta(hours=age)),
            permalink=f'https://example.test/{remote_id}', **changes)

    def http(self, url, params=None, *, access_token):
        self.calls.append((url, params, access_token))
        if 'youtube/v3/videos' in url:
            return {'items': [{'id': remote_id, 'statistics': {
                'viewCount': '120', 'likeCount': '8', 'commentCount': '3'}}
                for remote_id in params['id'].split(',')]}
        if 'youtubeanalytics' in url:
            return {'columnHeaders': [{'name': n} for n in (
                    'video', 'averageViewPercentage', 'averageViewDuration', 'shares')],
                    'rows': [[rid, 85.5, 25.25, 2] for rid in params['filters'][7:].split(',')]}
        values = {'views': 100, 'reach': 80, 'likes': 6, 'comments': 4,
                  'saved': 3, 'shares': 2, 'total_interactions': 15,
                  'ig_reels_avg_watch_time': 14500, 'ig_reels_video_view_total_time': 320000}
        return {'data': [{'name': name, 'period': 'lifetime', 'values': [{'value': values[name]}]}
                         for name in params['metric'].split(',')],
                'paging': {'next': 'https://example.test/?access_token=fake-ig'}}

    def test_checkpoints_and_repeated_collection(self):
        pid = self.publication(age=0)
        for hour in (0.99, 1, 2, 23.99, 24, 25, 71.99, 72, 167.99, 168, 192, 192.01):
            common.set_now(self.start + dt.timedelta(hours=hour))
            stats.collect()
            count = sum(hour >= mark for mark in stats.CHECKPOINTS)
            self.assertEqual(len(registry.stats(pid)), count)
            count_before = len(self.calls)
            self.assertEqual(stats.collect()['snapshots'], 0)
            self.assertEqual(len(self.calls), count_before)
        snapshots = registry.stats(pid)
        self.assertEqual([s['age_hours'] for s in snapshots], [1, 24, 72, 168])
        self.assertEqual([s['metrics']['checkpoints'] for s in snapshots], [[1], [24], [72], [168]])

    def test_overdue_marks_share_one_real_observation(self):
        pid = self.publication(age=170)
        result = stats.collect()
        self.assertEqual((result['snapshots'], result['checkpoints']), (1, 4))
        snapshot = registry.stats(pid)[0]
        self.assertEqual(snapshot['age_hours'], 170)
        self.assertEqual(snapshot['metrics']['checkpoints'], [1, 24, 72, 168])
        self.assertEqual(stats.collect()['snapshots'], 0)
        self.assertEqual(len(self.calls), 1)

    def test_age_cutoff_and_publication_state(self):
        old = self.publication(age=192.01)
        edge = self.publication(age=192)
        future = self.publication(age=-2)
        unpublished = self.publication(age=24)
        registry.set_publication(unpublished, state='failed')
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(len(registry.stats(edge)), 1)
        for pid in (old, future, unpublished):
            self.assertEqual(registry.stats(pid), [])

    def test_instagram_carousel_and_reel_metrics(self):
        carousel = self.publication()
        reel = self.publication(fmt='reels')
        result = stats.collect()
        self.assertEqual(result['errors'], [])
        for pid in (carousel, reel):
            metrics = registry.stats(pid)[0]['metrics']
            self.assertEqual([metrics[k] for k in ('views', 'reach', 'likes', 'comments', 'saves', 'shares')],
                             [100, 80, 6, 4, 3, 2])
            self.assertEqual(metrics['total_interactions'], 15)
            self.assertIsNone(metrics['avg_view_percent'])
            self.assertNotIn('fake-ig', json.dumps(metrics))
        self.assertNotIn('ig_reels_avg_watch_time', self.calls[0][1]['metric'])
        self.assertIn('ig_reels_avg_watch_time', self.calls[1][1]['metric'])
        reel_metrics = registry.stats(reel)[0]['metrics']
        self.assertEqual(reel_metrics['ig_reels_avg_watch_time'], 14500)
        self.assertEqual(reel_metrics['ig_reels_video_view_total_time'], 320000)
        self.assertIn('graph.instagram.com/v25.0/', self.calls[0][0])

    def test_facebook_carousel_and_reel_insights(self):
        self.credentials['instagram'] = {
            'api': 'facebook', 'api_version': 'v25.0', 'user_id': 'fake-ig-account',
            'page_id': 'fake-page', 'access_token': 'fake-facebook-user',
            'page_access_token': 'fake-facebook-page',
            'scopes': ['instagram_basic', 'instagram_manage_insights', 'pages_read_engagement'],
        }
        carousel = self.publication(remote_id='fake-carousel-parent')
        reel = self.publication(fmt='reels', remote_id='fake-reel')
        result = stats.collect()
        self.assertEqual((result['snapshots'], result['errors']), (2, []))
        expected = list(stats.IG_METRICS)
        for pid, remote_id, names in (
                (carousel, 'fake-carousel-parent', expected),
                (reel, 'fake-reel', expected + [
                    'ig_reels_avg_watch_time', 'ig_reels_video_view_total_time'])):
            call = next(c for c in self.calls if remote_id in c[0])
            self.assertEqual(call, (
                f'https://graph.facebook.com/v25.0/{remote_id}/insights',
                {'metric': ','.join(names)}, 'fake-facebook-user'))
            metrics = registry.stats(pid)[0]['metrics']
            self.assertEqual([metrics[k] for k in (
                'views', 'reach', 'likes', 'comments', 'saves', 'shares', 'total_interactions')],
                [100, 80, 6, 4, 3, 2, 15])
            self.assertIsNone(metrics['avg_view_percent'])
            self.assertNotIn('paging', metrics['raw']['insights'])
            saved = json.dumps(metrics)
            for secret in ('fake-facebook-user', 'fake-facebook-page', 'fake-ig'):
                self.assertNotIn(secret, saved)
        metrics = registry.stats(reel)[0]['metrics']
        self.assertEqual(metrics['ig_reels_avg_watch_time'], 14500)
        self.assertEqual(metrics['ig_reels_video_view_total_time'], 320000)
        self.assertEqual(stats.collect()['snapshots'], 0)
        self.assertEqual(len(self.calls), 2)

    def test_facebook_uses_token_api_version_before_config(self):
        self.publication()
        self.credentials['instagram'].update(api='facebook', api_version='v24.0')
        common.write_json(common.DATA / 'config.json', {'instagram_api_version': 'v25.0'})
        self.assertEqual(stats.collect()['errors'], [])
        self.assertIn('graph.facebook.com/v24.0/', self.calls[0][0])

    def test_facebook_without_token_version_keeps_config_fallback(self):
        self.publication()
        self.credentials['instagram']['api'] = 'facebook'
        common.write_json(common.DATA / 'config.json', {'instagram_api_version': 'v24.0'})
        self.assertEqual(stats.collect()['errors'], [])
        self.assertIn('graph.facebook.com/v24.0/', self.calls[0][0])

    def test_facebook_invalid_token_version_makes_no_request(self):
        pid = self.publication()
        self.credentials['instagram'].update(api='facebook', api_version='v25.0/other')
        result = stats.collect()
        self.assertEqual(len(result['errors']), 1)
        self.assertEqual(self.calls, [])
        self.assertEqual(registry.stats(pid), [])

    def test_facebook_page_token_does_not_replace_required_user_token(self):
        pid = self.publication()
        self.credentials['instagram'] = {
            'api': 'facebook', 'page_access_token': 'fake-facebook-page',
        }
        result = stats.collect()
        self.assertEqual(len(result['errors']), 1)
        self.assertNotIn('fake-facebook-page', json.dumps(result))
        self.assertEqual(self.calls, [])
        self.assertEqual(registry.stats(pid), [])

    def test_facebook_error_is_safe_and_instagram_login_still_collects(self):
        facebook = self.publication(account='miss', remote_id='facebook-post')
        instagram = self.publication(account='other', remote_id='instagram-post')
        self.auth.token = lambda platform, account: (
            {'api': 'facebook', 'access_token': 'fake-facebook-user',
             'page_access_token': 'fake-facebook-page'} if account == 'miss'
            else self.credentials[platform])
        def respond(url, params=None, *, access_token):
            if 'graph.facebook.com' in url:
                raise RuntimeError('fake-facebook-user fake-facebook-page')
            return self.http(url, params, access_token=access_token)
        self.http_mock.side_effect = respond
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(result['errors'][0]['publication_id'], facebook)
        self.assertNotIn('fake-facebook', json.dumps(result))
        self.assertEqual(registry.stats(facebook), [])
        self.assertEqual(registry.stats(instagram)[0]['metrics']['views'], 100)
        self.assertIn('graph.instagram.com/v25.0/instagram-post/insights', self.calls[0][0])
        self.http_mock.side_effect = self.http
        self.assertEqual(stats.collect()['snapshots'], 1)

    def test_instagram_total_value_and_unavailable_metrics(self):
        pid = self.publication()
        self.http_mock.side_effect = None
        self.http_mock.return_value = {'data': [
            {'name': 'saved', 'total_value': {'value': 0}},
            {'name': 'views', 'values': []},
            {'name': 'reach', 'total_value': {'value': 5}},
        ]}
        stats.collect()
        metrics = registry.stats(pid)[0]['metrics']
        self.assertEqual(metrics['saves'], 0)
        self.assertEqual(metrics['reach'], 5)
        self.assertIsNone(metrics['views'])
        self.assertIsNone(metrics['likes'])

    def test_empty_insights_do_not_become_zero(self):
        pid = self.publication()
        self.http_mock.side_effect = None
        self.http_mock.return_value = {'data': []}
        stats.collect()
        self.assertIsNone(registry.stats(pid)[0]['metrics']['views'])

    def test_word_comments_count_only_sent_replies(self):
        pid = self.publication()
        other = self.publication()
        for comment, status, publication in (
                ('one', 'sent', pid), ('two', 'sent', pid), ('three', 'failed', pid),
                ('four', 'pending', pid), ('five', 'sent', other)):
            registry.add_reply(comment, 'instagram', status, publication_id=publication)
        stats.collect()
        self.assertEqual(registry.stats(pid)[0]['metrics']['word_comments'], 2)
        self.assertEqual(registry.stats(other)[0]['metrics']['word_comments'], 1)

    def test_youtube_batches_at_most_fifty_ids(self):
        pids = [self.publication('youtube', 'shorts', remote_id=f'vid-{i}') for i in range(51)]
        result = stats.collect()
        data_calls = [c for c in self.calls if 'youtube/v3/videos' in c[0]]
        self.assertEqual([len(c[1]['id'].split(',')) for c in data_calls], [50, 1])
        self.assertEqual(result['youtube_requests'], 2)
        self.assertEqual(result['youtube_analytics_requests'], 2)
        self.assertEqual(result['snapshots'], 51)
        self.assertNotIn('maxResults', data_calls[0][1])
        self.assertEqual(data_calls[0][2], 'fake-refreshed')
        for pid in pids:
            metrics = registry.stats(pid)[0]['metrics']
            self.assertEqual((metrics['views'], metrics['likes'], metrics['comments']), (120, 8, 3))
            self.assertEqual(metrics['avg_view_percent'], 85.5)
            self.assertEqual(metrics['avg_watch_seconds'], 25.25)
            self.assertEqual(metrics['shares'], 2)
            self.assertIsNone(metrics['saves'])
            self.assertIsNone(metrics['reach'])
            self.assertEqual(len(metrics['raw']['analytics']['rows']), 1)
        count = len(self.calls)
        self.assertEqual(stats.collect()['snapshots'], 0)
        self.assertEqual(len(self.calls), count)

    def test_youtube_accounts_do_not_share_batches(self):
        self.publication('youtube', 'shorts', account='miss', remote_id='a')
        self.publication('youtube', 'shorts', account='other', remote_id='b')
        self.auth.access_token = lambda account: 'fake-' + account
        stats.collect()
        calls = [c for c in self.calls if 'youtube/v3/videos' in c[0]]
        self.assertEqual([(c[1]['id'], c[2]) for c in calls], [('a', 'fake-miss'), ('b', 'fake-other')])

    def test_youtube_calls_access_token_once_for_account_for_both_apis(self):
        self.publication('youtube', 'shorts', remote_id='one')
        self.publication('youtube', 'shorts', remote_id='two')
        with patch.object(self.auth, 'access_token', return_value='fake-new-yt') as access:
            result = stats.collect()
        access.assert_called_once_with('miss')
        self.assertEqual((result['snapshots'], result['errors']), (2, []))
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(all(call[2] == 'fake-new-yt' for call in self.calls))
        self.assertEqual(self.credentials['youtube']['access_token'], 'fake-yt')

    def test_youtube_refresh_failure_does_not_use_stale_token(self):
        pid = self.publication('youtube', 'shorts')
        with patch.object(self.auth, 'access_token', side_effect=RuntimeError('fake-yt secret')) as access:
            result = stats.collect()
        access.assert_called_once_with('miss')
        self.assertEqual(len(result['errors']), 1)
        self.assertNotIn('fake-yt', json.dumps(result))
        self.assertEqual(self.calls, [])
        self.assertEqual(registry.stats(pid), [])

    def test_analytics_uses_pacific_dates_and_video_dimension(self):
        common.set_now('2026-10-13T03:00:00+00:00')
        self.publication('youtube', 'shorts', age=24)
        stats.collect()
        params = next(c[1] for c in self.calls if 'youtubeanalytics' in c[0])
        self.assertEqual((params['startDate'], params['endDate']), ('2026-10-11', '2026-10-12'))
        self.assertEqual(params['dimensions'], 'video')
        self.assertEqual(params['ids'], 'channel==MINE')

    def test_missing_analytics_scope_keeps_data_statistics(self):
        pid = self.publication('youtube', 'shorts')
        self.credentials['youtube']['scope'] = 'https://www.googleapis.com/auth/youtube.readonly'
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(result['youtube_analytics_requests'], 0)
        metrics = registry.stats(pid)[0]['metrics']
        self.assertEqual(metrics['views'], 120)
        self.assertIsNone(metrics['avg_view_percent'])

    def test_analytics_failure_does_not_lose_primary_metrics(self):
        pid = self.publication('youtube', 'shorts')
        def respond(url, params=None, *, access_token):
            if 'youtubeanalytics' in url:
                raise RuntimeError('fake-refreshed must never appear in output')
            return self.http(url, params, access_token=access_token)
        self.http_mock.side_effect = respond
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(len(result['warnings']), 1)
        self.assertEqual(result['errors'], [])
        self.assertNotIn('fake-refreshed', json.dumps(result))
        self.assertEqual(registry.stats(pid)[0]['metrics']['views'], 120)

    def test_empty_analytics_rows_leave_unknown_values(self):
        pid = self.publication('youtube', 'shorts')
        def respond(url, params=None, *, access_token):
            data = self.http(url, params, access_token=access_token)
            if 'youtubeanalytics' in url:
                data['rows'] = []
            return data
        self.http_mock.side_effect = respond
        stats.collect()
        self.assertIsNone(registry.stats(pid)[0]['metrics']['avg_view_percent'])

    def test_one_instagram_error_does_not_stop_other_posts_and_retries(self):
        bad = self.publication(remote_id='bad')
        good = self.publication(remote_id='good')
        yt = self.publication('youtube', 'shorts')
        def respond(url, params=None, *, access_token):
            if '/bad/' in url:
                raise RuntimeError('fake-ig secret')
            return self.http(url, params, access_token=access_token)
        self.http_mock.side_effect = respond
        result = stats.collect()
        self.assertEqual(result['snapshots'], 2)
        self.assertEqual(result['errors'][0]['publication_id'], bad)
        self.assertNotIn('fake-ig', json.dumps(result))
        self.assertEqual(registry.stats(bad), [])
        for pid in (good, yt):
            self.assertEqual(len(registry.stats(pid)), 1)
        self.http_mock.side_effect = self.http
        self.assertEqual(stats.collect()['snapshots'], 1)

    def test_missing_youtube_video_does_not_stop_others(self):
        missing = self.publication('youtube', 'shorts', remote_id='missing')
        good = self.publication('youtube', 'shorts', remote_id='good')
        def respond(url, params=None, *, access_token):
            data = self.http(url, params, access_token=access_token)
            if 'youtube/v3/videos' in url:
                data['items'] = [data['items'][1], {'no-id': 'malformed'}]
            return data
        self.http_mock.side_effect = respond
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(result['errors'][0]['publication_id'], missing)
        self.assertEqual(registry.stats(missing), [])
        self.assertEqual(len(registry.stats(good)), 1)

    def test_invalid_time_and_missing_id_are_isolated(self):
        broken = self.publication()
        no_id = self.publication()
        good = self.publication()
        registry.set_publication(broken, published_at='bad date')
        registry.set_publication(no_id, remote_id=None)
        result = stats.collect()
        self.assertEqual(result['snapshots'], 1)
        self.assertEqual(len(result['errors']), 2)
        self.assertEqual(len(registry.stats(good)), 1)

    def test_missing_auth_is_reported_without_crashing(self):
        pid = self.publication()
        self.credentials['instagram'] = None
        result = stats.collect()
        self.assertEqual(len(result['errors']), 1)
        self.assertEqual(registry.stats(pid), [])
        self.assertEqual(self.calls, [])

    def test_legacy_snapshot_closes_previous_checkpoints(self):
        pid = self.publication(age=25)
        registry.add_stats(pid, {'views': 10}, age_hours=24.5)
        self.assertEqual(stats.collect()['snapshots'], 0)
        self.assertEqual(self.calls, [])

    def test_dry_run_and_lock_do_not_request_or_write_snapshots(self):
        pid = self.publication()
        os.environ['NET_DRY_RUN'] = '1'
        self.assertTrue(stats.collect()['dry_run'])
        os.environ.pop('NET_DRY_RUN')
        with common.lock('stats'):
            self.assertTrue(stats.collect()['locked'])
        self.assertEqual(registry.stats(pid), [])
        self.assertEqual(self.calls, [])

    def test_report_latest_snapshots_window_and_unknown_saves(self):
        high = self.publication(age=24, remote_id='high')
        low = self.publication(age=2, remote_id='low')
        other = self.publication('youtube', 'shorts', account='other', remote_id='yt')
        old = self.publication(age=169, remote_id='old')
        future = self.publication(age=-1, remote_id='future')
        unsampled = self.publication(remote_id='unsampled')
        invalid = self.publication(remote_id='invalid')
        registry.set_publication(invalid, published_at='invalid date')
        registry.add_stats(high, {'views': 1, 'saves': 1}, 1)
        common.set_now(self.start + dt.timedelta(seconds=1))
        registry.add_stats(high, {'views': 100, 'saves': 0}, 24)
        registry.add_stats(low, {'views': 5, 'saves': 8}, 2)
        registry.add_stats(other, {'views': 10, 'saves': None}, 1)
        registry.add_stats(old, {'views': 99999, 'saves': 999}, 168)
        registry.add_stats(future, {'views': 99998, 'saves': 998}, 1)
        text = stats.report()
        self.assertIn('Мисс — пилот', text)
        views = next(line for line in text.splitlines() if 'Мисс — пилот | Просмотры' in line)
        saves = next(line for line in text.splitlines() if 'Мисс — пилот | Сохранения' in line)
        self.assertLess(views.index('/high'), views.index('/low'))
        self.assertLess(saves.index('/low'), saves.index('/high'))
        self.assertIn('(0)', saves)
        self.assertIn('| other | Сохранения | нет данных | нет данных |', text)
        for name in ('old', 'future', 'unsampled'):
            self.assertNotIn('example.test/' + name, text)
        self.assertEqual(self.calls, [])
        with self.assertRaises(ValueError):
            stats.report(0)

    def test_report_without_posts_and_cli_json(self):
        self.assertIn('постов нет', stats.report())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(stats.main(['report']), 0)
        self.assertIn('постов нет', json.loads(out.getvalue())['report'])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(stats.main([]), 0)
        self.assertEqual(json.loads(out.getvalue())['snapshots'], 0)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(stats.main(['bad']), 2)

    def test_numeric_values_preserve_unknown_and_large_percent(self):
        for value in (None, True, 'not a number', -1, 'NaN', 'inf'):
            self.assertIsNone(stats._number(value))
        self.assertEqual(stats._number('0'), 0)
        self.assertEqual(stats._number(120.5), 120.5)


class HttpBoundary(NetTest):
    def test_bearer_header_and_safe_http_error(self):
        response = io.StringIO('{"data": []}')
        with patch.object(stats.urllib.request, 'urlopen', return_value=response) as http:
            self.assertEqual(stats._request('https://example.test/insights', {'metric': 'views,likes'},
                                           access_token='fake-secret'), {'data': []})
        request = http.call_args.args[0]
        self.assertNotIn('fake-secret', request.full_url)
        self.assertEqual(request.get_header('Authorization'), 'Bearer fake-secret')
        self.assertEqual(http.call_args.kwargs['timeout'], 30)
        error = urllib.error.HTTPError('https://example.test/?access_token=fake-secret', 403,
                                      'fake-secret', {}, None)
        with patch.object(stats.urllib.request, 'urlopen', side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                stats._request('https://example.test', access_token='fake-secret')
        self.assertEqual(str(caught.exception), 'API: HTTP 403')
