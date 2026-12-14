"""YouTube contract and resumable protocol tests; fake OAuth and HTTP only."""
import copy
import io
import json
import os
import types
import urllib.error
import urllib.parse
from unittest import mock

from network import common, platforms, registry
from network.platforms import youtube
from network.tests.util import NetTest


URL = 'https://www.googleapis.com/upload/youtube/v3/videos?upload_id=fake-session'
VIDEO_ID = 'testVideo01'


def response(code=200, payload=None, headers=None):
    return code, headers or {}, payload or {}


def complete(privacy='public', **status):
    return response(201, {'id': VIDEO_ID, 'status': {'privacyStatus': privacy, **status}})


def error(reason, code=403, **headers):
    return response(code, {'error': {'errors': [{'reason': reason}], 'message': 'FAKE-SECRET'}}, headers)


class YouTube(NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account()
        self.card['platforms']['youtube'].update(enabled=True, channel_id='UCfake-channel')
        self.video = common.DATA / 'test-video.mp4'
        self.content = b'first--' * 80000 + b'end'
        self.video.write_bytes(self.content)
        self.item = {'video': str(self.video), 'title': 'Новый инструмент ИИ',
                     'description': 'Как использовать инструмент', 'tags': ['ИИ', 'AI tools']}
        self.tokens = {'access_token': 'FAKE-ACCESS', 'refresh_token': 'FAKE-REFRESH',
                       'expires_at': '2026-10-13T04:00:00+00:00',
                       'client_id': 'fake-client', 'client_secret': 'FAKE-CLIENT-SECRET'}
        self.auth = types.ModuleType('network.auth')
        self.auth.token = mock.Mock(side_effect=lambda platform, account: copy.deepcopy(self.tokens))
        self.auth.save_token = mock.Mock(side_effect=self.save_token)
        self.auth_patch = mock.patch.dict('sys.modules', {'network.auth': self.auth})
        self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)
        self.transport = youtube._request
        http_patch = mock.patch.object(youtube, '_request', side_effect=AssertionError('Unexpected HTTP'))
        self.http = http_patch.start()
        self.addCleanup(http_patch.stop)
        sleep_patch = mock.patch.object(youtube.time, 'sleep')
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)
        chunk_patch = mock.patch.object(youtube, 'CHUNK_SIZE', 256 * 1024)
        chunk_patch.start()
        self.addCleanup(chunk_patch.stop)

    def save_token(self, platform, account, data):
        self.assertEqual((platform, account), ('youtube', 'miss'))
        self.tokens = copy.deepcopy(data)

    def start(self):
        return [response(payload={'items': [{'id': 'UCfake-channel'}]}),
                response(headers={'Location': URL})]

    def small_video(self):
        self.content = b'fake-mp4'
        self.video.write_bytes(self.content)

    def publish(self, **kwargs):
        return youtube.publish('shorts', self.item, self.card, **kwargs)

    def quota(self):
        return registry.kv_get(youtube._quota_key(), {})

    def test_module_loaded_by_platform_contract(self):
        self.assertIs(platforms.get('youtube'), youtube)
        self.assertEqual(youtube.FORMATS, ('shorts',))

    def test_upload_chunks_metadata_and_receipt(self):
        chunk = youtube.CHUNK_SIZE
        self.http.side_effect = self.start() + [
            response(308, headers={'Range': f'bytes=0-{chunk - 1}'}),
            response(308, headers={'Range': f'bytes=0-{2 * chunk - 1}'}),
            complete(containsSyntheticMedia=True, selfDeclaredMadeForKids=False)]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['remote_id'], VIDEO_ID)
        self.assertEqual(result['permalink'], 'https://www.youtube.com/shorts/' + VIDEO_ID)
        calls = self.http.call_args_list
        self.assertEqual([c.args[0] for c in calls], ['GET', 'POST', 'PUT', 'PUT', 'PUT'])
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(calls[0].args[1]).query)
        self.assertEqual(query['mine'], ['true'])
        meta = json.loads(calls[1].kwargs['body'])
        self.assertEqual(meta['snippet']['title'], self.item['title'])
        self.assertEqual(meta['snippet']['tags'], ['ИИ', 'AI tools'])
        self.assertEqual(meta['snippet']['categoryId'], '28')
        self.assertEqual(meta['snippet']['defaultAudioLanguage'], 'ru')
        self.assertEqual(meta['status'], {'privacyStatus': 'public',
                                         'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': True})
        self.assertEqual(calls[1].kwargs['headers']['X-Upload-Content-Length'], str(len(self.content)))
        bodies = [c.kwargs['body'] for c in calls[2:]]
        self.assertEqual(b''.join(bodies), self.content)
        self.assertTrue(all(len(body) <= chunk for body in bodies))
        for i, c in enumerate(calls[2:]):
            begin = i * chunk
            end = begin + len(c.kwargs['body']) - 1
            self.assertEqual(c.kwargs['headers']['Content-Range'], f'bytes {begin}-{end}/{len(self.content)}')
            self.assertEqual(c.kwargs['headers']['Content-Length'], str(len(c.kwargs['body'])))
        self.assertEqual(self.quota(), {'general': 1, 'uploads': 1, 'used': 2})
        self.assertNotIn('FAKE-ACCESS', json.dumps(result))

    def test_explicit_private_upload_stays_private_and_is_cached(self):
        self.small_video()
        self.item['privacy_status'] = 'private'
        self.http.side_effect = self.start() + [complete(privacy='private', uploadStatus='uploaded',
                                                       containsSyntheticMedia=True, selfDeclaredMadeForKids=False)]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        self.assertEqual(json.loads(self.http.call_args_list[1].kwargs['body'])['status'],
                         {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': True})
        self.assertEqual(result['receipt']['video']['status']['privacyStatus'], 'private')
        self.http.reset_mock(side_effect=True)
        self.http.side_effect = AssertionError('A second upload is forbidden')
        self.assertEqual(self.publish(), result)
        self.http.assert_not_called()

    def test_private_upload_public_or_scheduled_response_is_not_success(self):
        wanted = {'privacyStatus': 'private'}
        self.assertFalse(youtube._result({'id': VIDEO_ID, 'status': {'privacyStatus': 'public'}}, wanted)['ok'])
        self.assertFalse(youtube._result({'id': VIDEO_ID, 'status': {'privacyStatus': 'private',
                         'publishAt': '2027-01-01T00:00:00Z'}}, wanted)['ok'])

    def test_unlisted_upload_accepts_only_requested_privacy(self):
        self.small_video()
        self.item['privacy_status'] = 'unlisted'
        self.http.side_effect = self.start() + [complete(privacy='unlisted')]
        self.assertTrue(self.publish()['ok'])
        self.assertEqual(json.loads(self.http.call_args_list[1].kwargs['body'])['status']['privacyStatus'], 'unlisted')

    def test_invalid_privacy_or_conflicting_schedule_rejected_before_http(self):
        for privacy in ('unknown', None, [], {}):
            self.item['privacy_status'] = privacy
            self.assertFalse(self.publish()['ok'])
        self.item.update(privacy_status='unlisted', publish_at='2027-01-01T00:00:00Z')
        self.assertFalse(self.publish()['ok'])
        self.http.assert_not_called()

    def test_connection_break_probes_partial_server_progress(self):
        chunk = youtube.CHUNK_SIZE
        accepted = 12345
        self.http.side_effect = self.start() + [
            OSError('connection dropped FAKE-SECRET'),
            response(308, headers={'Range': f'bytes=0-{accepted - 1}'}),
            response(308, headers={'Range': f'bytes=0-{accepted + chunk - 1}'}),
            response(308, headers={'Range': f'bytes=0-{accepted + 2 * chunk - 1}'}),
            complete()]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        calls = self.http.call_args_list
        self.assertEqual(calls[3].kwargs['body'], b'')
        self.assertEqual(calls[3].kwargs['headers']['Content-Range'], f'bytes */{len(self.content)}')
        self.assertEqual(calls[4].kwargs['body'], self.content[accepted:accepted + chunk])
        self.assertEqual(calls[4].kwargs['headers']['Content-Range'],
                         f'bytes {accepted}-{accepted + chunk - 1}/{len(self.content)}')
        self.assertEqual(self.quota()['uploads'], 1)

    def test_lost_final_response_probe_returns_video(self):
        self.small_video()
        self.http.side_effect = self.start() + [OSError('lost response'), complete()]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.http.call_args_list[-1].kwargs['body'], b'')
        self.assertEqual(sum(c.args[0] == 'POST' for c in self.http.call_args_list), 1)

    def test_retry_call_uses_saved_session_and_completion_is_cached(self):
        self.small_video()
        self.http.side_effect = self.start() + [error('backendError', 503)] * 4
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(self.sleep.call_count, 3)
        self.http.reset_mock()
        self.http.side_effect = [response(308), complete()]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        self.assertEqual([c.args[0] for c in self.http.call_args_list], ['PUT', 'PUT'])
        self.assertEqual(self.quota()['uploads'], 1)
        self.http.reset_mock()
        self.http.side_effect = AssertionError('Cached upload must not call HTTP')
        self.assertEqual(self.publish(), result)
        self.http.assert_not_called()

    def test_private_from_audit_is_failure_with_remote_id_and_no_duplicate(self):
        self.small_video()
        self.http.side_effect = self.start() + [complete('private')]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertIn('YouTube оставил ролик приватным: проект Google не прошёл аудит', result['error'])
        self.assertEqual(result['remote_id'], VIDEO_ID)
        self.http.reset_mock()
        self.assertEqual(self.publish(), result)
        self.http.assert_not_called()

    def test_scheduled_private_is_success_only_with_matching_publish_at(self):
        self.small_video()
        self.item['publish_at'] = '2026-10-13T18:00:00+03:00'
        at = '2026-10-13T15:00:00+00:00'
        self.http.side_effect = self.start() + [complete('private', publishAt=at)]
        result = self.publish()
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['receipt']['scheduled'])
        meta = json.loads(self.http.call_args_list[1].kwargs['body'])
        self.assertEqual(meta['status']['privacyStatus'], 'private')
        self.assertEqual(meta['status']['publishAt'], at)

    def test_schedule_not_returned_is_not_assumed_success(self):
        self.small_video()
        self.item['publish_at'] = '2026-10-13T15:00:00Z'
        self.http.side_effect = self.start() + [complete('private')]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertEqual(result['remote_id'], VIDEO_ID)

    def test_past_publish_at_accepts_public(self):
        self.small_video()
        self.item['publish_at'] = '2026-10-12T15:00:00Z'
        self.http.side_effect = self.start() + [complete()]
        self.assertTrue(self.publish()['ok'])

    def test_quota_exceeded_blocks_bucket_for_the_day(self):
        self.http.side_effect = self.start()[:1] + [error('quotaExceeded')]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertIn('00:00', result['error'])
        self.assertEqual(self.quota()['uploads'], 1)
        self.assertTrue(self.quota()['blocked']['uploads'])
        self.assertNotIn('FAKE-SECRET', json.dumps(result))
        self.http.reset_mock()
        self.assertFalse(self.publish()['ok'])
        self.http.assert_not_called()

    def test_temporary_insert_error_is_retryable_and_charged(self):
        self.http.side_effect = self.start()[:1] + [error('backendError', 503)]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(self.quota()['uploads'], 1)

    def test_permanent_and_temporary_api_errors(self):
        for reason, code, retryable in [('rateLimitExceeded', 403, True), ('backendError', 403, True),
                                        ('forbidden', 403, False), ('uploadLimitExceeded', 400, False),
                                        ('invalidTitle', 400, False), ('quotaExceeded', 503, False)]:
            with self.subTest(reason=reason):
                result = youtube._api_failure(code, error(reason, code)[2], {})
                self.assertEqual(result.retryable, retryable)
                self.assertNotIn('FAKE-SECRET', str(result))

    def test_general_quota_exceeded_blocks_access_but_not_upload_bucket(self):
        self.http.side_effect = [error('quotaExceeded')]
        result = youtube.check_access(self.card)
        self.assertFalse(result['ok'])
        self.assertTrue(self.quota()['blocked']['general'])
        self.assertNotIn('uploads', self.quota().get('blocked', {}))

    def test_local_upload_quota_rejects_before_http_or_auth(self):
        registry.kv_set(youtube._quota_key(), {'uploads': 100, 'general': 7, 'used': 107})
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertIn('100/100', result['error'])
        self.http.assert_not_called()
        self.auth.token.assert_not_called()
        self.assertEqual(self.quota()['used'], 107)

    def test_general_quota_is_separate_and_configurable(self):
        common.write_json(common.CONFIG_FILE, {'youtube_quota': {'daily_units': 1, 'upload_calls': 2}})
        self.http.side_effect = [self.start()[0]]
        self.assertTrue(youtube.check_access(self.card)['ok'])
        self.http.reset_mock()
        self.assertFalse(youtube.check_access(self.card)['ok'])
        self.http.assert_not_called()
        self.assertEqual(self.quota(), {'general': 1, 'used': 1})

    def test_quota_shared_across_accounts(self):
        youtube._quota('uploads', 99, charge=True)
        youtube._quota('uploads', 1, charge=True)
        other = copy.deepcopy(self.card)
        other['id'] = 'second'
        result = youtube.publish('shorts', self.item, other)
        self.assertFalse(result['ok'])
        self.http.assert_not_called()

    def test_quota_pacific_midnight_and_dst(self):
        for before, after, old_key, new_key in [
                ('2026-10-13T06:59:59Z', '2026-10-13T07:00:00Z', '2026-10-12', '2026-10-13'),
                ('2026-12-13T07:59:59Z', '2026-12-13T08:00:00Z', '2026-12-12', '2026-12-13')]:
            with self.subTest(before=before):
                common.set_now(before)
                self.assertEqual(youtube._quota_key(), 'youtube:quota:' + old_key)
                youtube._quota('uploads', 100, charge=True)
                common.set_now(after)
                self.assertEqual(youtube._quota_key(), 'youtube:quota:' + new_key)
                youtube._quota('uploads', 1, charge=True)
                self.assertEqual(self.quota()['uploads'], 1)

    def test_access_matches_channel_and_returns_expiry(self):
        self.http.side_effect = [self.start()[0]]
        result = youtube.check_access(self.card)
        self.assertEqual(result, {'ok': True, 'error': None, 'expires_at': self.tokens['expires_at']})
        self.assertEqual(self.quota()['general'], 1)

    def test_mismatched_channel_prevents_video_insert(self):
        self.http.side_effect = [response(payload={'items': [{'id': 'UCwrong'}]})]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertIn('не совпадает', result['error'])
        self.assertEqual(self.http.call_count, 1)
        self.assertNotIn('uploads', self.quota())

    def test_missing_channel_and_token_are_clear_failures(self):
        self.card['platforms']['youtube']['channel_id'] = None
        self.assertFalse(youtube.check_access(self.card)['ok'])
        self.http.assert_not_called()
        self.card['platforms']['youtube']['channel_id'] = 'UCfake-channel'
        self.tokens = {}
        self.assertFalse(self.publish()['ok'])
        self.http.assert_not_called()

    def test_auth_access_token_function_is_preferred(self):
        self.auth.access_token = mock.Mock(return_value='FAKE-AUTH-HELPER')
        self.assertEqual(youtube._access_token(self.card), 'FAKE-AUTH-HELPER')
        self.auth.access_token.assert_called_once_with('miss')
        self.http.assert_not_called()

    def test_auth_transport_failure_remains_retryable_without_leaking_error(self):
        self.auth.access_token = mock.Mock(side_effect=OSError('FAKE-SECRET network error'))
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertNotIn('FAKE-SECRET', json.dumps(result))
        self.http.assert_not_called()

    def test_refresh_fallback_saves_new_access_and_keeps_refresh(self):
        self.tokens['expires_at'] = '2026-10-13T03:01:00Z'
        self.http.side_effect = [response(payload={'access_token': 'FAKE-NEW', 'expires_in': 3600})]
        self.assertEqual(youtube._access_token(self.card), 'FAKE-NEW')
        self.auth.save_token.assert_called_once()
        self.assertEqual(self.tokens['refresh_token'], 'FAKE-REFRESH')
        self.assertEqual(self.tokens['expires_at'], '2026-10-13T04:00:00+00:00')
        call = self.http.call_args
        self.assertEqual(call.args, ('POST', 'https://oauth2.googleapis.com/token'))
        form = urllib.parse.parse_qs(call.kwargs['body'].decode())
        self.assertEqual(form['grant_type'], ['refresh_token'])
        self.assertEqual(self.quota(), {})

    def test_refresh_failure_does_not_expose_tokens(self):
        self.tokens['expires_at'] = '2026-10-13T02:00:00Z'
        self.http.side_effect = [response(400, {'error': 'invalid_grant', 'error_description': 'FAKE-SECRET'})]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertNotIn('FAKE-SECRET', json.dumps(result))
        self.auth.save_token.assert_not_called()

    def test_dry_run_does_not_access_http_auth_files_or_registry(self):
        for env, explicit in [(False, True), (True, False)]:
            with self.subTest(env=env):
                if env:
                    os.environ['NET_DRY_RUN'] = '1'
                with mock.patch.object(registry, 'kv_get', side_effect=AssertionError('Registry accessed')):
                    result = youtube.publish('shorts', {'video': '/missing'}, {}, dry_run=explicit)
                    self.assertTrue(result['ok'])
                self.http.assert_not_called()
                self.auth.token.assert_not_called()
        self.assertTrue(youtube.check_access({})['ok'])
        self.http.assert_not_called()

    def test_invalid_item_rejected_before_network(self):
        for changes in [{'title': 'x' * 101}, {'title': ''}, {'tags': 'wrong'},
                        {'description': 'я' * 2501}, {'publish_at': 'invalid'}, {'tags': ['x' * 501]},
                        {'video': str(common.DATA / 'missing.mp4')}]:
            with self.subTest(changes=changes):
                result = youtube.publish('shorts', {**self.item, **changes}, self.card)
                self.assertFalse(result['ok'])
                self.assertFalse(result['retryable'])
                self.http.assert_not_called()
        self.assertFalse(youtube.publish('carousel', self.item, self.card)['ok'])

    def test_expired_session_restart_is_deferred_and_charged(self):
        self.small_video()
        self.http.side_effect = self.start() + [response(404)]
        self.assertTrue(self.publish()['retryable'])
        self.http.reset_mock()
        self.http.side_effect = self.start() + [complete()]
        self.assertTrue(self.publish()['ok'])
        self.assertEqual(self.quota()['uploads'], 2)

    def test_retries_observe_retry_after_without_sleeping_for_minutes(self):
        self.small_video()
        self.http.side_effect = self.start() + [error('rateLimitExceeded', 403, **{'Retry-After': '120'})]
        result = self.publish()
        self.assertTrue(result['retryable'])
        self.assertEqual(result['receipt']['retry_after'], 120)
        self.sleep.assert_not_called()

    def test_invalid_range_does_not_skip_bytes(self):
        self.http.side_effect = self.start() + [response(308, headers={'Range': 'bytes=0-9999999'})]
        result = self.publish()
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])

    def test_no_progress_is_bounded(self):
        self.http.side_effect = self.start() + [response(308)] * 4
        self.assertTrue(self.publish()['retryable'])
        self.assertEqual(self.http.call_count, 6)

    def test_untrusted_upload_url_does_not_receive_access_token(self):
        self.http.side_effect = [self.start()[0], response(headers={'Location': 'https://evil.invalid/upload'})]
        self.assertFalse(self.publish()['ok'])
        self.assertEqual(self.http.call_count, 2)

    def test_http_transport_returns_308_as_progress_and_closes_response(self):
        headers = {'Range': 'bytes=0-7'}
        exc = urllib.error.HTTPError(URL, 308, 'Resume Incomplete', headers, io.BytesIO(b''))
        opener = mock.Mock()
        opener.open.side_effect = exc
        # Exercise the real transport under a fake urllib opener.
        with mock.patch.object(urllib.request, 'build_opener', return_value=opener):
            code, received, payload = self.transport('PUT', URL, body=b'', headers={'Content-Length': '0'})
        self.assertEqual((code, received, payload), (308, headers, {}))
        self.assertTrue(exc.fp.closed)

    def test_check_access_preserves_retryable_on_transient_errors(self):
        self.http.side_effect = [OSError('network down')]
        res = youtube.check_access(self.card)
        self.assertFalse(res['ok'])
        self.assertTrue(res['retryable'])
        from network import auth
        self.auth.access_token = mock.Mock(side_effect=auth.AuthError('temp oauth', invalid=False))
        res_auth = youtube.check_access(self.card)
        self.assertFalse(res_auth['ok'])
        self.assertTrue(res_auth['retryable'])
        self.auth.access_token = mock.Mock(side_effect=auth.AuthError('revoked', invalid=True))
        res_revoked = youtube.check_access(self.card)
        self.assertFalse(res_revoked['ok'])
        self.assertFalse(res_revoked['retryable'])

