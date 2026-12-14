"""Offline Instagram publishing tests; fixture IDs and tokens are invented."""
import copy
import io
import json
import os
import subprocess
import types
import urllib.error
from pathlib import Path
from unittest import mock

from network import auth, captions, common, media_prep
from network.platforms import instagram
from network.tests import util


class Instagram(util.NetTest):
    def setUp(self):
        super().setUp()
        self.fixture = common.read_json(common.CODE / 'network/tests/fixtures/instagram/responses.json')
        self.card = self.account()
        self.card['platforms']['instagram'].update(
            enabled=True, username='demo_creator', user_id='178414000000001')
        self.credentials = {'access_token': 'fake-secret-token', 'user_id': '178414000000001',
                            'expires_at': '2026-12-12T03:00:00+00:00', 'api': 'facebook'}
        self.tokens = mock.patch.object(instagram, '_token', return_value=self.credentials).start()
        self.addCleanup(mock.patch.stopall)
        self.calls = []
        self.responses = []
        self.http_patch = mock.patch.object(instagram, '_request', side_effect=self.recorded)
        self.http = self.http_patch.start()
        self.elapsed = 0
        mock.patch.object(instagram.time, 'monotonic', side_effect=lambda: 1000 + self.elapsed).start()
        self.sleep = mock.patch.object(instagram.time, 'sleep', side_effect=self.advance).start()
        folder = common.RELEASES / '20261013-miss-video' / 'media'
        self.video = common.write_text(folder / 'reel.mp4', 'fake media, already validated by media_prep')
        self.cover = common.write_text(folder / 'cover.jpg', 'fake JPEG, already validated by media_prep')
        self.slides = [common.write_text(folder / f'slide-{index:02}.mp4', 'fake carousel media')
                       for index in range(1, 8)]

    def advance(self, seconds):
        self.elapsed += seconds

    def recorded(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        self.assertGreater(kwargs['timeout'], 0)
        self.assertLessEqual(kwargs['timeout'], 120)
        self.assertNotIn('access_token=', url)
        if not self.responses:
            raise AssertionError(f'unexpected request: {method} {url}')
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        # Consume streamed bodies just as urllib does.
        if kwargs.get('data') is not None:
            chunks = list(kwargs['data'])
            self.assertTrue(all(0 < len(chunk) <= instagram.CHUNK_BYTES for chunk in chunks))
            self.assertEqual(sum(map(len, chunks)), int(kwargs['headers']['file_size']))
        return copy.deepcopy(response)

    def replay(self, responses):
        self.responses = copy.deepcopy(responses)

    def reel(self, **changes):
        return {'video': str(self.video), 'cover': str(self.cover), 'caption': 'ИИ #tools @demo_creator',
                **changes}

    def carousel(self, **changes):
        return {'items': list(map(str, self.slides)), 'caption': 'Слайды про ИИ #инструменты', **changes}

    def assert_contract(self, result):
        self.assertEqual(set(result), {'ok', 'remote_id', 'permalink', 'error', 'retryable', 'receipt'})
        self.assertIsInstance(result['ok'], bool)
        self.assertIsInstance(result['retryable'], bool)
        self.assertIsInstance(result['receipt'], dict)
        encoded = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(self.credentials['access_token'], encoded)
        self.assertNotIn('access_token', encoded)

    def test_facebook_prefers_page_token_for_profile_graph_and_upload(self):
        self.credentials['page_access_token'] = 'fake-page-token'
        original = copy.deepcopy(self.credentials)
        self.replay([self.fixture['profile']])
        self.assertTrue(instagram.check_access(self.card)['ok'])
        self.replay(self.fixture['reels'])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assert_contract(result)
        self.assertTrue(all(kwargs['token'] == 'fake-page-token' for _, _, kwargs in self.calls))
        upload = next(kwargs for _, url, kwargs in self.calls if 'rupload.facebook.com' in url)
        self.assertEqual(upload['headers']['Authorization'], 'OAuth fake-page-token')
        self.assertEqual(self.credentials, original)
        checkpoint = next((common.STATE / 'instagram-publish').glob('*.json')).read_text()
        for token in ('fake-page-token', 'fake-secret-token'):
            self.assertNotIn(token, checkpoint)
            self.assertNotIn(token, json.dumps(result))

    def test_facebook_empty_page_token_falls_back_to_access_token(self):
        for page_token in (None, '', '   '):
            with self.subTest(page_token=page_token):
                self.credentials['page_access_token'] = page_token
                self.replay([self.fixture['profile']])
                self.assertTrue(instagram.check_access(self.card)['ok'])
                self.assertEqual(self.calls[-1][2]['token'], 'fake-secret-token')

    def test_facebook_page_token_works_without_access_token(self):
        self.credentials['page_access_token'] = 'fake-page-token'
        for access_token in (None, '', 123):
            with self.subTest(access_token=access_token):
                self.credentials['access_token'] = access_token
                self.replay([self.fixture['profile']])
                self.assertTrue(instagram.check_access(self.card)['ok'])
                self.assertEqual(self.calls[-1][2]['token'], 'fake-page-token')

    def test_empty_or_malformed_selected_token_fails_before_api(self):
        for page_token, access_token in ((None, None), ('', ''), (' ', ' '),
                                         (123, 'valid-user'), (True, 'valid-user'),
                                         ('bad\ntoken', 'valid-user'), (' page ', 'valid-user'),
                                         (None, 'bad\rtoken'), (None, 123)):
            with self.subTest(page_token=page_token, access_token=access_token):
                self.credentials.update(page_access_token=page_token, access_token=access_token)
                result = instagram.publish('reels', self.reel(), self.card)
                self.assertFalse(result['ok'])
                self.assertFalse(result['retryable'])
                self.assertFalse(instagram.check_access(self.card)['ok'])
        self.http.assert_not_called()

    def test_page_token_error_does_not_retry_with_user_token(self):
        self.credentials['page_access_token'] = 'fake-page-token'
        self.replay([self.fixture['permission']])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][2]['token'], 'fake-page-token')

    def test_instagram_login_ignores_page_token(self):
        self.credentials.update(api='instagram', page_access_token='fake-page-token')
        self.replay([self.fixture['profile_instagram']])
        self.assertTrue(instagram.check_access(self.card)['ok'])
        self.assertEqual(self.calls[0][2]['token'], 'fake-secret-token')
        self.assertIn('graph.instagram.com', self.calls[0][1])

    def test_carousel_seven_ordered_children_parent_and_permalink(self):
        self.replay(self.fixture['carousel7'])
        result = instagram.publish('carousel', self.carousel(), self.card)
        self.assert_contract(result)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['remote_id'], '181000000000100')
        self.assertEqual(result['permalink'], 'https://www.instagram.com/p/test_carousel/')
        self.assertFalse(self.responses)
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(len(creates), 8)
        for child in creates[:7]:
            self.assertEqual(child, {'media_type': 'VIDEO', 'is_carousel_item': 'true',
                                     'upload_type': 'resumable'})
        parent = creates[-1]
        self.assertEqual(parent['media_type'], 'CAROUSEL')
        self.assertEqual(parent['caption'], self.carousel()['caption'])
        self.assertEqual(parent['children'], ','.join(str(180000000000000 + index) for index in range(7)))
        self.assertEqual(parent['is_ai_generated'], 'true')
        uploads = [url for method, url, kwargs in self.calls if 'rupload.facebook.com' in url]
        self.assertEqual(len(uploads), 7)
        self.assertEqual(self.elapsed, 120)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(self.calls[-2][2]['params'], {'creation_id': '180000000000100'})

    def test_reel_stream_upload_and_local_cover_fallback(self):
        self.replay(self.fixture['reels'])
        result = instagram.publish('reels', self.reel(thumb_offset=1000), self.card)
        self.assert_contract(result)
        self.assertTrue(result['ok'], result)
        params = self.calls[2][2]['params']
        self.assertEqual(params['media_type'], 'REELS')
        self.assertEqual(params['upload_type'], 'resumable')
        self.assertEqual(params['thumb_offset'], '1000')
        self.assertEqual(params['share_to_feed'], 'true')
        self.assertEqual(params['is_ai_generated'], 'true')
        self.assertNotIn('cover_url', params)
        self.assertEqual(result['receipt']['cover_source'], 'video_frame')
        upload = self.calls[3][2]
        self.assertEqual(upload['headers']['offset'], '0')
        self.assertEqual(upload['headers']['Authorization'], 'OAuth fake-secret-token')
        self.assertEqual(self.elapsed, 60)
        self.assertFalse(self.responses)

    def test_public_cover_is_encoded_and_wins_over_thumb_offset(self):
        common.write_json(common.CONFIG_FILE, {'instagram_public_media_base_url': 'https://cdn.example.test/releases'})
        self.replay(self.fixture['reels'])
        result = instagram.publish('reels', self.reel(thumb_offset=1000), self.card)
        self.assertTrue(result['ok'], result)
        params = self.calls[2][2]['params']
        self.assertEqual(params['cover_url'],
                         'https://cdn.example.test/releases/20261013-miss-video/media/cover.jpg')
        self.assertNotIn('thumb_offset', params)
        self.assertNotIn('cdn.example', json.dumps(result))

    def test_instagram_login_uses_urls_without_rupload(self):
        self.credentials['api'] = 'instagram'
        common.write_json(common.CONFIG_FILE, {'instagram_public_media_base_url': 'https://cdn.example.test/releases'})
        self.replay([self.fixture['profile_instagram'], self.fixture['quota'],
                     {'id': '180000000000200'}, {'status_code': 'FINISHED'},
                     {'id': '181000000000200'}, {'permalink': 'https://www.instagram.com/reel/test_reel/'}])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assertTrue(all('graph.instagram.com' in url for method, url, kwargs in self.calls))
        self.assertEqual(self.calls[0][2]['params'], {'fields': 'user_id,username'})
        self.assertIn('video_url', self.calls[2][2]['params'])
        self.assertNotIn('upload_type', self.calls[2][2]['params'])
        self.assertEqual(result['receipt']['api'], 'instagram')

    def test_carousel_picture_cover_goes_by_image_url(self):
        common.write_json(common.CONFIG_FILE, {'instagram_public_media_base_url': 'https://cdn.example.test/releases'})
        picture = common.write_text(self.slides[0].with_suffix('.jpg'), 'fake JPEG cover')
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'id': '180000000000300'}, {'status_code': 'FINISHED'},
                     {'id': '180000000000301', 'uri': 'https://rupload.facebook.com/x'}, {'success': True},
                     {'status_code': 'FINISHED'},
                     {'id': '180000000000302'}, {'status_code': 'FINISHED'},
                     {'id': '181000000000300'}, {'permalink': 'https://www.instagram.com/p/test_carousel/'}])
        result = instagram.publish('carousel', self.carousel(items=[str(picture), str(self.slides[1])]), self.card)
        self.assertTrue(result['ok'], result)
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(creates[0], {'image_url': 'https://cdn.example.test/releases/20261013-miss-video/media/'
                                                   'slide-01.jpg', 'is_carousel_item': 'true'})
        self.assertEqual(creates[1], {'media_type': 'VIDEO', 'is_carousel_item': 'true', 'upload_type': 'resumable'})
        self.assertEqual(creates[2]['children'], '180000000000300,180000000000301')
        self.assertEqual(len([url for method, url, kwargs in self.calls if 'rupload.facebook.com' in url]), 1)

    def test_carousel_picture_without_public_host_fails_before_requests(self):
        picture = common.write_text(self.slides[0].with_suffix('.jpg'), 'fake JPEG cover')
        result = instagram.publish('carousel', self.carousel(items=[str(picture), str(self.slides[1])]), self.card)
        self.assertFalse(result['ok'])
        self.http.assert_not_called()

    def test_instagram_login_without_public_host_fails_before_requests(self):
        self.credentials['api'] = 'instagram'
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertIn('публичные видео', result['error'])
        self.http.assert_not_called()

    def test_container_error_format_is_permanent(self):
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000200'},
                     {'success': True}, self.fixture['container_error']])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assert_contract(result)
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertEqual(result['receipt']['error_subcode'], 2207026)
        self.assertFalse(any(url.endswith('/media_publish') for method, url, kwargs in self.calls))

    def test_container_error_server_is_retryable(self):
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000200'},
                     {'success': True}, self.fixture['container_transient']])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(result['receipt']['retry_after_seconds'], 60)

    def test_container_error_without_code_is_read_again(self):
        # 2026-10-28: Meta's bare ERROR for a slide turned FINISHED later; one reading must not lose the post.
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000200'},
                     {'success': True}, {'status_code': 'ERROR', 'status': 'Error'},
                     {'status_code': 'FINISHED'}, {'id': '181000000000200'},
                     {'permalink': 'https://www.instagram.com/reel/test_reel/'}])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assertFalse(self.responses)

    def test_failed_carousel_slide_is_uploaded_again_on_retry(self):
        sequence = self.fixture['carousel7']
        self.replay(sequence[:14] + [{'status_code': 'ERROR', 'status': 'Error'}] * instagram.ERROR_CHECKS)
        first = instagram.publish('carousel', self.carousel(), self.card)
        self.assert_contract(first)
        self.assertFalse(first['ok'])
        self.assertTrue(first['retryable'])
        self.assertEqual(first['receipt']['container_status'], 'ERROR')
        self.assertFalse(self.responses)
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota']] + [{'status_code': 'FINISHED'}] * 3 +
                    sequence[12:])
        second = instagram.publish('carousel', self.carousel(), self.card)
        self.assertTrue(second['ok'], second)
        self.assertFalse(self.responses)
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(len(creates), 5)  # slides 4-7 and the carousel
        self.assertEqual(creates[-1]['children'],
                         ','.join(str(180000000000000 + index) for index in range(7)))

    def test_limit_is_checked_before_upload_and_has_retry_time(self):
        self.replay([self.fixture['profile'], self.fixture['limit']])
        result = instagram.publish('carousel', self.carousel(), self.card)
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(result['receipt']['retry_after_seconds'], 86400)
        self.assertEqual(result['receipt']['next_try_at'], '2026-10-14T03:00:00+00:00')
        self.assertEqual(len(self.calls), 2)

    def test_limit_error_from_media_publish_is_retryable(self):
        sequence = self.fixture['reels'][:-2] + [self.fixture['limit_error']]
        self.replay(sequence)
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(result['receipt']['error_subcode'], 2207042)
        self.assertEqual(result['receipt']['retry_after_seconds'], 86400)

    def test_expired_token_does_not_call_api(self):
        self.credentials['expires_at'] = common.iso()
        result = instagram.publish('reels', self.reel(), self.card)
        access = instagram.check_access(self.card)
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertIn('просрочен', result['error'])
        self.assertFalse(access['ok'])
        self.assertEqual(access['expires_at'], common.iso())
        self.http.assert_not_called()

    def test_dry_run_validates_without_requests_or_token_reads(self):
        self.tokens.side_effect = AssertionError('dry run must not read credentials')
        for fmt, item in [('carousel', self.carousel()), ('reels', self.reel())]:
            with self.subTest(fmt=fmt):
                result = instagram.publish(fmt, item, self.card, dry_run=True)
                self.assert_contract(result)
                self.assertTrue(result['ok'])
                self.assertTrue(result['receipt']['dry_run'])
        self.http.assert_not_called()
        self.tokens.assert_not_called()
        self.assertFalse((common.STATE / 'instagram-publish').exists())

    def test_environment_dry_run(self):
        os.environ['NET_DRY_RUN'] = '1'
        self.assertTrue(instagram.publish('reels', self.reel(), self.card)['ok'])
        self.http.assert_not_called()
        self.tokens.assert_not_called()

    def test_invalid_inputs_are_rejected_in_dry_run(self):
        missing = str(common.RELEASES / 'missing.mp4')
        cases = [
            ('unknown', self.reel()),
            ('carousel', self.carousel(items=self.slides[:1])),
            ('carousel', self.carousel(items=self.slides + self.slides)),
            ('reels', self.reel(video=missing)),
            ('reels', self.reel(video=str(self.cover))),
            ('reels', self.reel(caption='x' * 2201)),
            ('reels', self.reel(caption=' '.join(f'#тег{index}' for index in range(31)))),
            ('reels', self.reel(caption=' '.join(f'@person{index}' for index in range(21)))),
            ('reels', self.reel(caption=None)),
            ('reels', self.reel(cover=missing)),
        ]
        for fmt, item in cases:
            with self.subTest(fmt=fmt, caption=item.get('caption')):
                result = instagram.publish(fmt, item, self.card, dry_run=True)
                self.assertFalse(result['ok'], result)
                self.assertFalse(result['retryable'])
        self.http.assert_not_called()

    def test_adjacent_hashtags_are_counted(self):
        caption = ''.join(f'#tag{index}' for index in range(31))
        result = instagram.publish('reels', self.reel(caption=caption), self.card, dry_run=True)
        self.assertFalse(result['ok'])
        self.assertIn('30', result['error'])
        self.http.assert_not_called()

    def test_caption_exact_limits_unicode(self):
        item = self.reel(caption='я' * 2200)
        self.assertTrue(instagram.publish('reels', item, self.card, dry_run=True)['ok'])
        caption = ' '.join(f'#тег{index}' for index in range(30)) + ' '
        caption += ' '.join(f'@person{index}' for index in range(20))
        self.assertTrue(instagram.publish('reels', self.reel(caption=caption), self.card, dry_run=True)['ok'])

    def test_processing_has_one_total_deadline_for_all_carousel_children(self):
        progress = {'status_code': 'IN_PROGRESS'}
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000001'},
                     {'success': True}] + [progress] * 9 + [{'status_code': 'FINISHED'},
                     {'id': '180000000000002'}, {'success': True}] + [progress] * 20)
        result = instagram.publish('carousel', self.carousel(), self.card)
        self.assertFalse(result['ok'])
        self.assertTrue(result['retryable'])
        self.assertEqual(self.elapsed, 900)
        self.assertIn('15 минут', result['error'])
        self.assertEqual(result['receipt']['retry_after_seconds'], 300)
        self.assertFalse(any(url.endswith('/media_publish') for method, url, kwargs in self.calls))

    def test_checkpoint_reuses_uploaded_video_after_wait_failure(self):
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000200'},
                     {'success': True}, OSError('temporary connection issue')])
        first = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(first['retryable'])
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'], {'status_code': 'FINISHED'},
                     {'id': '181000000000200'}, {'permalink': 'https://www.instagram.com/reel/test_reel/'}])
        second = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(second['ok'], second)
        self.assertFalse(any(url.endswith('/media') or 'rupload' in url for method, url, kwargs in self.calls))

    def test_confirmed_publication_survives_permalink_failure_without_reposting(self):
        self.replay(self.fixture['reels'][:-1] + [OSError('link lookup failed')])
        first = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(first['ok'], first)
        self.assertEqual(first['remote_id'], '181000000000200')
        self.assertIsNone(first['permalink'])
        self.assertTrue(first['receipt']['permalink_pending'])
        self.calls.clear()
        self.replay([{'permalink': 'https://www.instagram.com/reel/test_reel/'}])
        second = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(second['ok'], second)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], 'GET')
        self.calls.clear()
        third = instagram.publish('reels', self.reel(), self.card)
        self.assertEqual(third['remote_id'], first['remote_id'])
        self.assertEqual(self.calls, [])

    def test_permalink_query_cannot_leak_a_token(self):
        sequence = copy.deepcopy(self.fixture['reels'])
        sequence[-1]['permalink'] += '?access_token=fake-secret-token'
        self.replay(sequence)
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assert_contract(result)
        self.assertEqual(result['permalink'], 'https://www.instagram.com/reel/test_reel/')
        checkpoints = list((common.STATE / 'instagram-publish').glob('*.json'))
        self.assertEqual(len(checkpoints), 1)
        self.assertNotIn('fake-secret-token', checkpoints[0].read_text())

    def test_confirmed_post_stays_successful_when_checkpoint_write_fails(self):
        self.replay(self.fixture['reels'])
        original = common.write_json

        def write(path, state):
            if state.get('remote_id'):
                raise OSError('disk full after confirmed post')
            return original(path, state)

        with mock.patch.object(common, 'write_json', side_effect=write):
            result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['remote_id'], '181000000000200')
        self.assertTrue(result['receipt']['checkpoint_error'])
        posts = [url for method, url, kwargs in self.calls if url.endswith('/media_publish')]
        self.assertEqual(len(posts), 1)

    def test_ambiguous_publish_does_not_create_new_containers(self):
        self.replay(self.fixture['reels'][:-2] + [OSError('timeout after send')])
        first = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(first['retryable'])
        self.assertTrue(first['receipt']['publication_uncertain'])
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'], {'status_code': 'PUBLISHED'}])
        second = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(second['ok'])
        self.assertFalse(second['retryable'])
        self.assertTrue(second['receipt']['publication_uncertain'])
        self.assertFalse(any(method == 'POST' for method, url, kwargs in self.calls))

    def test_wedged_trial_container_is_recreated_after_repeated_500_when_finished(self):
        self.credentials['api'] = 'instagram'
        common.write_json(common.CONFIG_FILE, {'instagram_public_media_base_url': 'https://cdn.example.test/releases'})
        err500 = {'_http_status': 500, 'error': {'code': 2, 'message': 'An unexpected error has occurred.'}}
        item = self.reel(graduation_strategy='MANUAL')

        # Pre-stage container C1 ahead of slot.
        self.replay([{'id': '180000000000901'}, {'status_code': 'FINISHED'}])
        staged = instagram.stage('trial_reels', item, self.card)
        self.assertTrue(staged['ok'], staged)
        self.assertTrue(staged['receipt']['ready'])

        # Attempt 1: C1 is FINISHED, media_publish returns HTTP 500 (code 2).
        self.calls.clear()
        self.replay([self.fixture['profile_instagram'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        first = instagram.publish('trial_reels', item, self.card)
        self.assertFalse(first['ok'])
        self.assertTrue(first['retryable'])
        self.assertTrue(first['receipt']['publication_uncertain'])

        # Attempt 2: C1 is still FINISHED, retries same container, HTTP 500 again (no recreate yet).
        self.calls.clear()
        self.replay([self.fixture['profile_instagram'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        second = instagram.publish('trial_reels', item, self.card)
        self.assertFalse(second['ok'])
        self.assertTrue(second['retryable'])
        self.assertFalse(any(url.endswith('/media') for method, url, _ in self.calls))

        # Attempt 3: C1 still FINISHED after 2 server errors -> recreate C2 with trial_params and publish.
        self.calls.clear()
        self.replay([self.fixture['profile_instagram'], self.fixture['quota'],
                     {'status_code': 'FINISHED'},
                     {'id': '180000000000902'}, {'status_code': 'FINISHED'},
                     {'id': '181000000000902'}, {'permalink': 'https://www.instagram.com/reel/recreated_trial/'}])
        third = instagram.publish('trial_reels', item, self.card)
        self.assertTrue(third['ok'], third)
        self.assertEqual(third['remote_id'], '181000000000902')
        self.assertEqual(third['permalink'], 'https://www.instagram.com/reel/recreated_trial/')
        self.assertTrue(third['receipt']['container_recreated'])
        self.assertEqual(third['receipt']['previous_container_id'], '180000000000901')
        self.assertEqual(third['receipt']['container_id'], '180000000000902')
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(len(creates), 1)
        self.assertEqual(json.loads(creates[0]['trial_params']), {'graduation_strategy': 'MANUAL'})
        publishes = [kwargs['params'] for method, url, kwargs in self.calls
                     if method == 'POST' and url.endswith('/media_publish')]
        self.assertEqual(publishes, [{'creation_id': '180000000000902'}])

    def test_repeated_500_never_recreates_when_container_became_published(self):
        err500 = {'_http_status': 500, 'error': {'code': 2, 'message': 'An unexpected error has occurred.'}}
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'id': '180000000000911'}, {'success': True},
                     {'status_code': 'FINISHED'}, err500])
        self.assertTrue(instagram.publish('reels', self.reel(), self.card)['retryable'])
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        self.assertTrue(instagram.publish('reels', self.reel(), self.card)['retryable'])
        # On attempt 3 Meta reports PUBLISHED -> stop without recreating or posting.
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'], {'status_code': 'PUBLISHED'}])
        third = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(third['ok'])
        self.assertFalse(third['retryable'])
        self.assertTrue(third['receipt']['publication_uncertain'])
        self.assertFalse(any(method == 'POST' for method, url, kwargs in self.calls))

    def test_wedged_container_recreate_is_capped(self):
        err500 = {'_http_status': 500, 'error': {'code': 2, 'message': 'An unexpected error has occurred.'}}
        # Attempt 1 & 2 fail on C1.
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'id': '180000000000921'}, {'success': True},
                     {'status_code': 'FINISHED'}, err500])
        self.assertFalse(instagram.publish('reels', self.reel(), self.card)['ok'])
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        self.assertFalse(instagram.publish('reels', self.reel(), self.card)['ok'])
        # Attempt 3 recreates C2, which also returns 500.
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'},
                     {'id': '180000000000922'}, {'success': True},
                     {'status_code': 'FINISHED'}, err500])
        third = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(third['ok'])
        self.assertTrue(third['receipt']['container_recreated'])
        # Attempt 4 fails on C2 again.
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        self.assertFalse(instagram.publish('reels', self.reel(), self.card)['ok'])
        # Attempt 5 must NOT create C3 (cap MAX_PUBLISH_RECREATES=1).
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, err500])
        fifth = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(fifth['ok'])
        self.assertFalse(any(url.endswith('/media') for method, url, _ in self.calls))

    def test_wedged_carousel_rebuilds_only_parent_container(self):
        err500 = {'_http_status': 500, 'error': {'code': 2, 'message': 'An unexpected error has occurred.'}}
        item = self.carousel(items=[str(self.slides[0]), str(self.slides[1])])
        # Attempt 1: upload 2 slides + parent C1, media_publish -> 500.
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'id': '180000000000931'}, {'success': True}, {'status_code': 'FINISHED'},
                     {'id': '180000000000932'}, {'success': True}, {'status_code': 'FINISHED'},
                     {'id': '180000000000939'}, {'status_code': 'FINISHED'}, err500])
        self.assertFalse(instagram.publish('carousel', item, self.card)['ok'])
        # Attempt 2: slides FINISHED, parent C1 FINISHED, media_publish -> 500.
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, {'status_code': 'FINISHED'},
                     {'status_code': 'FINISHED'}, err500])
        self.assertFalse(instagram.publish('carousel', item, self.card)['ok'])
        # Attempt 3: slides FINISHED, parent C1 FINISHED -> rebuild only parent C2 and publish.
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'],
                     {'status_code': 'FINISHED'}, {'status_code': 'FINISHED'},
                     {'status_code': 'FINISHED'},
                     {'id': '180000000000940'}, {'status_code': 'FINISHED'},
                     {'id': '181000000000940'}, {'permalink': 'https://www.instagram.com/p/rebuilt_car/'}])
        third = instagram.publish('carousel', item, self.card)
        self.assertTrue(third['ok'], third)
        self.assertTrue(third['receipt']['container_recreated'])
        self.assertEqual(third['receipt']['container_id'], '180000000000940')
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0]['media_type'], 'CAROUSEL')
        self.assertEqual(creates[0]['children'], '180000000000931,180000000000932')
        self.assertFalse(any('rupload.facebook.com' in url for _, url, _ in self.calls))

    def test_expired_container_is_recreated_on_retry(self):
        self.replay([self.fixture['profile'], self.fixture['quota'], {'id': '180000000000200'},
                     {'success': True}, {'status_code': 'EXPIRED'}])
        first = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(first['retryable'])
        self.replay(self.fixture['reels'])
        second = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(second['ok'], second)

    def test_corrupt_checkpoint_cannot_create_a_duplicate(self):
        self.replay(self.fixture['reels'])
        first = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(first['ok'])
        checkpoint = next((common.STATE / 'instagram-publish').glob('*.json'))
        common.write_text(checkpoint, '{broken json')
        self.calls.clear()
        second = instagram.publish('reels', self.reel(), self.card)
        self.assertFalse(second['ok'])
        self.assertFalse(second['retryable'])
        self.assertEqual(self.calls, [])

    def test_access_checks_identity_expiry_and_one_profile_request(self):
        self.replay([self.fixture['profile']])
        result = instagram.check_access(self.card)
        self.assertEqual(result, {'ok': True, 'error': None, 'expires_at': self.credentials['expires_at']})
        self.assertEqual(len(self.calls), 1)
        self.tokens.assert_called_with('miss')
        self.card['platforms']['instagram']['username'] = 'someone_else'
        self.replay([self.fixture['profile']])
        self.assertFalse(instagram.check_access(self.card)['ok'])

    def test_access_checks_user_id_before_api(self):
        self.card['platforms']['instagram']['user_id'] = '178414000000002'
        self.assertFalse(instagram.check_access(self.card)['ok'])
        self.http.assert_not_called()

    def test_missing_token_and_invalid_api_are_permanent(self):
        self.tokens.return_value = None
        self.assertFalse(instagram.check_access(self.card)['ok'])
        self.assertFalse(instagram.publish('reels', self.reel(), self.card)['retryable'])
        self.tokens.return_value = self.credentials
        self.credentials['api'] = 'https://attacker.example.test'
        self.assertFalse(instagram.check_access(self.card)['ok'])
        self.http.assert_not_called()

    def test_auth_interface_is_lazy_and_uses_account_id(self):
        self.tokens.side_effect = None
        mock.patch.stopall()
        auth = types.ModuleType('network.auth')
        auth.token = mock.Mock(return_value=self.credentials)
        with mock.patch.dict('sys.modules', {'network.auth': auth}):
            self.assertEqual(instagram._token('miss'), self.credentials)
        auth.token.assert_called_once_with('instagram', 'miss')

    def test_transient_and_permanent_api_errors(self):
        cases = [('server_error', True), ('permission', False), ('expired_token', False),
                 ('format_error', False), ('limit_error', True)]
        for name, retryable in cases:
            with self.subTest(name=name):
                self.replay([self.fixture[name]])
                result = instagram.publish('reels', self.reel(), self.card)
                self.assert_contract(result)
                self.assertFalse(result['ok'])
                self.assertEqual(result['retryable'], retryable)
        self.replay([OSError('https://host/?access_token=fake-secret-token')])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assert_contract(result)
        self.assertTrue(result['retryable'])

    def test_message_and_upload_uri_cannot_leak_tokens(self):
        hostile = {'_http_status': 503, 'error': {'message': 'token fake-secret-token try again'}}
        self.replay([hostile])
        self.assert_contract(instagram.publish('reels', self.reel(), self.card))
        sequence = copy.deepcopy(self.fixture['reels'])
        sequence[2]['uri'] = 'https://attacker.example.test/?token=fake-secret-token'
        self.replay(sequence)
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assert_contract(result)
        self.assertIn('rupload.facebook.com/ig-api-upload/v25.0/180000000000200', self.calls[-5][1])

    def test_local_upload_iterator_reads_bounded_blocks(self):
        content = b'x' * (instagram.CHUNK_BYTES * 2 + 13)
        handle = mock.MagicMock()
        reader = io.BytesIO(content)
        reads = []
        handle.__enter__.return_value = handle
        handle.read.side_effect = lambda size: (reads.append(size), reader.read(size))[1]
        with mock.patch.object(type(self.video), 'open', return_value=handle):
            chunks = list(instagram._chunks(self.video, len(content), 2000))
        self.assertEqual(list(map(len, chunks)), [instagram.CHUNK_BYTES, instagram.CHUNK_BYTES, 13])
        self.assertLessEqual(max(reads), instagram.CHUNK_BYTES)
        self.assertEqual(reads[-1], 1)

    def test_urllib_request_and_http_error_are_offline(self):
        self.http_patch.stop()
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"id":"180000000000001"}'
        opener = mock.Mock()
        opener.open.return_value = response
        with mock.patch.object(instagram.urllib.request, 'build_opener', return_value=opener):
            result = instagram._request('POST', 'https://graph.facebook.com/v25.0/123/media',
                                        token='fake-secret-token', params={'caption': 'ИИ #тест'}, timeout=12)
        self.assertEqual(result['id'], '180000000000001')
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'), 'Bearer fake-secret-token')
        self.assertNotIn('fake-secret-token', request.full_url)
        self.assertEqual(opener.open.call_args.kwargs['timeout'], 12)
        error = urllib.error.HTTPError('https://graph.facebook.com', 503, 'unavailable',
                                      {'Retry-After': '120'}, io.BytesIO(b'{"error":{"code":2}}'))
        opener.open.side_effect = error
        with mock.patch.object(instagram.urllib.request, 'build_opener', return_value=opener):
            result = instagram._request('GET', 'https://graph.facebook.com/v25.0/123',
                                        token='fake-secret-token', params={'fields': 'username'})
        self.assertEqual(result['_http_status'], 503)
        self.assertEqual(result['_retry_after'], 120)
        with self.assertRaises(instagram.Failure) as caught:
            instagram._api_error(result)
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(caught.exception.seconds, 120)

    def test_urllib_stream_has_content_length_and_no_redirect(self):
        self.http_patch.stop()
        chunks = iter([b'ab', b'cd'])
        opener = mock.Mock()

        def consume(request, **kwargs):
            self.assertIs(request.data, chunks)
            self.assertEqual(request.get_header('Content-length'), '4')
            self.assertEqual(b''.join(request.data), b'abcd')
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.read.return_value = b'{"success":true}'
            return response

        opener.open.side_effect = consume
        with mock.patch.object(instagram.urllib.request, 'build_opener', return_value=opener):
            result = instagram._request('POST', 'https://rupload.facebook.com/ig-api-upload/v25.0/123',
                                        token='fake-secret-token', data=chunks,
                                        headers={'Content-Length': '4', 'offset': '0', 'file_size': '4',
                                                 'Authorization': 'OAuth fake-secret-token'})
        self.assertTrue(result['success'])
        self.assertIsNone(instagram._NoRedirect().redirect_request(
            None, None, 302, 'redirect', {}, 'https://attacker.example.test'))
        with self.assertRaises(instagram.Failure):
            instagram._request('POST', 'https://attacker.example.test/upload', token='fake-secret-token')

    def test_check_access_preserves_retryable_on_transient_errors(self):
        self.replay([OSError('connection dropped')])
        res_net = instagram.check_access(self.card)
        self.assertFalse(res_net['ok'])
        self.assertTrue(res_net['retryable'])
        self.replay([self.fixture['server_error']])
        res_srv = instagram.check_access(self.card)
        self.assertFalse(res_srv['ok'])
        self.assertTrue(res_srv['retryable'])
        self.replay([self.fixture['expired_token']])
        res_exp = instagram.check_access(self.card)
        self.assertFalse(res_exp['ok'])
        self.assertFalse(res_exp['retryable'])


class InstagramPipeline(util.NetTest):
    """Real preparation and captions with small lavfi videos and fake Facebook HTTP."""

    def setUp(self):
        super().setUp()
        self.card = self.account()
        self.card['platforms']['instagram'].update(
            enabled=True, username=self.card['nick'], user_id='178414000000001')
        self.credentials = {
            'api': 'facebook', 'api_version': 'v25.0', 'user_id': '178414000000001',
            'access_token': 'fake-facebook-user', 'page_access_token': 'fake-facebook-page',
            'expires_at': None,
        }
        self.calls, self.uploads, self.responses, self.ai_calls = [], [], [], []
        token_patch = mock.patch.object(auth, 'token', return_value=self.credentials)
        self.token = token_patch.start()
        self.addCleanup(token_patch.stop)
        http_patch = mock.patch.object(instagram, '_request', side_effect=self.recorded)
        self.http = http_patch.start()
        self.addCleanup(http_patch.stop)

    def fake_ai(self, tag, prompt, schema):
        self.ai_calls.append(tag)
        if tag == 'caption-reels':
            return {'hook': ['NotebookLM помогает разобрать документ.'],
                    'body': ['Загрузи источник.', 'Проверь ответы по цитатам.'],
                    'hashtags': ['#ии', '#NotebookLM', '#документы', '#инструменты']}
        if tag == 'caption-shorts':
            return {'title': 'Как разобрать документ с NotebookLM',
                    'body': ['Загрузи источник.', 'Проверь ответы по цитатам.'],
                    'links': [], 'hashtags': ['#ии', '#NotebookLM', '#документы'],
                    'tags': ['ИИ', 'NotebookLM']}
        return super().fake_ai(tag, prompt, schema)

    def command(self, args):
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def video(self, path, size, source='testsrc'):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.command([
            media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
            '-f', 'lavfi', '-i', f'{source}=size={size}:rate=30',
            '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
            '-t', '3', '-map', '0:v:0', '-map', '1:a:0',
            '-c:v', 'libx264', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
            '-flags', '+cgop', '-g', '15', '-threads', '1',
            '-c:a', 'aac', '-b:a', '128k', '-ac', '2', '-ar', '48000',
            '-movflags', '+faststart', '-use_editlist', '0', str(path)])
        return path

    def recorded(self, method, url, **kwargs):
        self.assertEqual(kwargs['token'], 'fake-facebook-page')
        self.calls.append((method, url, kwargs))
        self.assertNotIn('access_token=', url)
        if kwargs.get('data') is not None:
            self.assertIn('rupload.facebook.com/ig-api-upload/v25.0/', url)
            self.assertEqual(kwargs['headers']['Authorization'], 'OAuth fake-facebook-page')
            chunks = list(kwargs['data'])
            self.assertTrue(all(0 < len(chunk) <= instagram.CHUNK_BYTES for chunk in chunks))
            content = b''.join(chunks)
            self.assertEqual(len(content), int(kwargs['headers']['file_size']))
            self.assertEqual(len(content), int(kwargs['headers']['Content-Length']))
            self.uploads.append(content)
        self.assertTrue(self.responses, f'unexpected request: {method} {url}')
        return self.responses.pop(0)

    def pipeline(self, release, fmt):
        media = media_prep.prepare(release, self.card)
        text = captions.build(release, self.card)
        self.assertEqual(media.keys(), text.keys())
        key = 'instagram:' + fmt
        self.assertEqual(set(text[key]), {'caption', 'word'})
        self.assertIsInstance(text[key]['caption'], str)
        self.assertEqual(set(media[key]), {'items', 'cover'} if fmt == 'carousel' else {'video', 'cover'})
        item = {**media[key], **text[key]}
        paths = item['items'] if fmt == 'carousel' else [item['video']]
        self.assertTrue(all(isinstance(path, str) for path in paths + [item['cover']]))
        path_item = dict(item, cover=Path(item['cover']))
        if fmt == 'carousel':
            path_item['items'] = list(map(Path, paths))
        else:
            path_item['video'] = Path(item['video'])
        for values in (item, path_item):
            result = instagram.publish(fmt, values, self.card, dry_run=True)
            self.assertTrue(result['ok'], result)
            self.assertTrue(result['receipt']['dry_run'])
        self.http.assert_not_called()
        self.token.assert_not_called()
        self.assertFalse((common.STATE / 'instagram-publish').exists())

        self.responses = [
            {'id': self.credentials['user_id'], 'username': self.card['nick']},
            {'data': [{'quota_usage': 0, 'config': {'quota_total': 100, 'quota_duration': 86400}}]},
        ]
        children = [str(180000000000001 + i) for i in range(len(paths))]
        for child in children:
            self.responses += [{'id': child}, {'success': True}]
            if fmt == 'carousel':
                self.responses.append({'status_code': 'FINISHED'})
        parent = '180000000000100' if fmt == 'carousel' else children[0]
        if fmt == 'carousel':
            self.responses.append({'id': parent})
        link = 'https://www.instagram.com/' + ('p' if fmt == 'carousel' else 'reel') + '/pipeline/'
        self.responses += [{'status_code': 'FINISHED'}, {'id': '181000000000100'}, {'permalink': link}]
        result = instagram.publish(fmt, item, self.card)
        self.assertEqual(set(result), {'ok', 'remote_id', 'permalink', 'error', 'retryable', 'receipt'})
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['remote_id'], '181000000000100')
        self.assertEqual(result['permalink'], link)
        self.assertIsNone(result['error'])
        self.assertFalse(result['retryable'])
        self.assertFalse(self.responses)
        self.token.assert_called_once_with('instagram', 'miss')
        self.assertEqual(self.uploads, [Path(path).read_bytes() for path in paths])
        creates = [kwargs['params'] for method, url, kwargs in self.calls
                   if method == 'POST' and url.endswith('/media')]
        self.assertEqual(creates[-1]['caption'], item['caption'])
        self.assertEqual(creates[-1]['is_ai_generated'], 'true')
        for params in creates:
            self.assertNotIn('word', params)
            self.assertNotIn('video_url', params)
            self.assertNotIn('image_url', params)
        if fmt == 'carousel':
            self.assertEqual(creates[-1]['children'], ','.join(children))
            for params in creates[:-1]:
                self.assertEqual(params, {'media_type': 'VIDEO', 'is_carousel_item': 'true',
                                          'upload_type': 'resumable'})
        else:
            self.assertNotIn('cover_url', creates[0])
            self.assertEqual(creates[0]['thumb_offset'], '0')
            self.assertEqual(result['receipt']['cover_source'], 'video_frame')
        for token in ('fake-facebook-user', 'fake-facebook-page'):
            self.assertNotIn(token, json.dumps(result))
            checkpoint = next((common.STATE / 'instagram-publish').glob('*.json'))
            self.assertNotIn(token, checkpoint.read_text())
        calls = len(self.calls)
        repeated = instagram.publish(fmt, path_item, self.card)
        self.assertTrue(repeated['ok'], repeated)
        self.assertEqual(repeated['remote_id'], result['remote_id'])
        self.assertEqual(len(self.calls), calls)
        return item

    def test_reels_media_prep_captions_dry_run_and_facebook(self):
        job = common.OBR_JOBS / 'pipeline-reels'
        video = self.video(job / 'delivery' / 'final-x1.15.mp4', '90x160')
        common.write_text(job / 'script' / 'narration.txt',
                          'NotebookLM: загрузи документ и проверь ответы по цитатам.\n')
        release = {'id': '20261013-miss-video', 'kind': 'video', 'slot_at': common.iso(),
                   'out': {'job': str(job), 'video': video}}
        item = self.pipeline(release, 'reels')
        self.assertIsNone(item['word'])
        self.assertEqual(Path(item['cover']).suffix, '.jpg')
        self.assertEqual(self.ai_calls, ['caption-reels', 'caption-shorts'])

    def test_carousel_media_prep_captions_dry_run_and_facebook(self):
        job = common.CAROUSEL_JOBS / 'pipeline-carousel'
        first = self.video(job / 'out' / 'slide-01.mp4', '96x120')
        second = self.video(job / 'out' / 'slide-02.mp4', '96x120', source='testsrc2')
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                      '-f', 'lavfi', '-i', 'color=c=red:size=96x120', '-frames:v', '1',
                      '-threads', '1', '-update', '1', str(second.with_suffix('.png'))])
        common.write_text(job / 'out' / 'caption.md', 'Напиши «ГИД», чтобы получить разбор.\n#ии\n')
        release = {'id': '20261013-miss-carousel', 'kind': 'carousel', 'slot_at': common.iso(),
                   'out': {'job': str(job), 'slides': [str(second), first]}}
        item = self.pipeline(release, 'carousel')
        self.assertEqual(item['word'], 'ГИД')
        self.assertEqual(Path(item['cover']).suffix, '.png')
        self.assertEqual([Path(path).read_bytes() for path in item['items']],
                         [second.read_bytes(), first.read_bytes()])
        self.assertEqual(self.ai_calls, [])


if __name__ == '__main__':
    import unittest
    unittest.main()
