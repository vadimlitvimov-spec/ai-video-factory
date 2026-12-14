"""Upload ahead in the adapters (owner 2026-11-19): YouTube stage()/go_public(), Instagram stage(). Offline."""
import json
import os
import unittest

from network import common
from network.platforms import instagram, youtube
from network.tests import test_platform_instagram, test_platform_youtube

API_STATUS = youtube.API + '/videos?part=status'


class YouTubeStage(test_platform_youtube.YouTube):
    def test_stage_uploads_scheduled_for_the_slot(self):
        """Owner 20.11 «через запланированную публикацию»: private with publishAt — YouTube opens it itself."""
        self.small_video()
        at = common.iso(common.now() + __import__('datetime').timedelta(hours=3))
        self.http.side_effect = self.start() + [test_platform_youtube.complete('private', publishAt=at)]
        result = youtube.stage('shorts', dict(self.item, publish_at=at), self.card)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['remote_id'], test_platform_youtube.VIDEO_ID)
        self.assertTrue(result['receipt']['ready'])
        self.assertTrue(result['receipt']['stage'])
        self.assertTrue(result['receipt']['scheduled'])
        self.assertEqual(result['receipt']['publish_at'], at)
        meta = json.loads(self.http.call_args_list[1].kwargs['body'])
        self.assertEqual((meta['status']['privacyStatus'], meta['status']['publishAt']), ('private', at))
        self.http.side_effect = AssertionError('the saved upload is returned without HTTP')
        self.assertEqual(youtube.stage('shorts', dict(self.item, publish_at=at), self.card)['remote_id'],
                         test_platform_youtube.VIDEO_ID)

    def test_stage_without_a_time_is_private_without_a_schedule(self):
        self.small_video()
        self.http.side_effect = self.start() + [test_platform_youtube.complete('private')]
        result = youtube.stage('shorts', self.item, self.card)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['receipt']['scheduled'])
        meta = json.loads(self.http.call_args_list[1].kwargs['body'])
        self.assertEqual(meta['status']['privacyStatus'], 'private')
        self.assertNotIn('publishAt', meta['status'])

    def test_stage_whose_schedule_youtube_dropped_is_not_ready(self):
        self.small_video()
        at = common.iso(common.now() + __import__('datetime').timedelta(hours=3))
        self.http.side_effect = self.start() + [test_platform_youtube.complete('private')]
        result = youtube.stage('shorts', dict(self.item, publish_at=at), self.card)
        self.assertFalse(result['ok'])
        self.assertFalse(result['receipt']['ready'])
        self.assertEqual(result['remote_id'], test_platform_youtube.VIDEO_ID)

    def listed(self, privacy='private', **status):
        return test_platform_youtube.response(200, {'items': [
            {'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': privacy, **status}}]})

    def test_schedule_sets_and_takes_off_the_time(self):
        at = common.iso(common.now() + __import__('datetime').timedelta(hours=2))
        self.http.side_effect = [self.listed(), test_platform_youtube.response(200, {
            'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'private', 'publishAt': at}})]
        result = youtube.schedule({'contains_synthetic_media': False}, self.card, test_platform_youtube.VIDEO_ID, at)
        self.assertTrue(result['ok'], result)
        call = self.http.call_args_list[1]
        self.assertEqual((call.args[0], call.args[1]), ('PUT', API_STATUS))
        self.assertEqual(json.loads(call.kwargs['body'])['status'], {
            'privacyStatus': 'private', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': False,
            'publishAt': at})
        self.assertEqual(self.quota()['general'], youtube.LIST_COST + youtube.UPDATE_COST)
        self.http.reset_mock()
        self.http.side_effect = [self.listed(publishAt=at), test_platform_youtube.response(200, {
            'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'private'}})]
        result = youtube.schedule(self.item, self.card, test_platform_youtube.VIDEO_ID, None)
        self.assertTrue(result['ok'], result)
        self.assertNotIn('publishAt', json.loads(self.http.call_args_list[1].kwargs['body'])['status'])

    def test_schedule_never_touches_a_video_that_is_out_or_gone(self):
        self.http.side_effect = [self.listed('public')]
        result = youtube.schedule(self.item, self.card, test_platform_youtube.VIDEO_ID, None)
        self.assertEqual((result['ok'], result['retryable'], result['receipt']['public']), (False, False, True))
        self.assertEqual(self.http.call_count, 1)
        self.http.reset_mock()
        self.http.side_effect = [test_platform_youtube.response(200, {'items': []})]
        result = youtube.schedule(self.item, self.card, test_platform_youtube.VIDEO_ID, None)
        self.assertTrue(result['ok'])
        self.assertTrue(result['receipt']['gone'])
        self.assertEqual(self.http.call_count, 1)

    def test_schedule_not_taken_is_a_failure(self):
        at = common.iso(common.now() + __import__('datetime').timedelta(hours=2))
        self.http.side_effect = [self.listed(), test_platform_youtube.response(200, {
            'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'private'}})]
        result = youtube.schedule(self.item, self.card, test_platform_youtube.VIDEO_ID, at)
        self.assertEqual((result['ok'], result['retryable']), (False, False))
        self.assertFalse(youtube.schedule(self.item, self.card, 'bad id/', None)['ok'])

    def test_stage_that_youtube_made_public_is_not_ready(self):
        self.small_video()
        self.http.side_effect = self.start() + [test_platform_youtube.complete('public')]
        result = youtube.stage('shorts', self.item, self.card)
        self.assertFalse(result['ok'])
        self.assertFalse(result['receipt']['ready'])

    def test_go_public_sends_the_whole_status_and_returns_the_link(self):
        self.http.side_effect = [test_platform_youtube.response(200, {
            'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'public', 'uploadStatus': 'processed'}})]
        result = youtube.go_public(dict(self.item, contains_synthetic_media=False), self.card,
                                   test_platform_youtube.VIDEO_ID)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['permalink'], 'https://www.youtube.com/shorts/' + test_platform_youtube.VIDEO_ID)
        self.assertTrue(result['receipt']['staged'])
        call = self.http.call_args_list[0]
        self.assertEqual((call.args[0], call.args[1]), ('PUT', API_STATUS))
        self.assertEqual(json.loads(call.kwargs['body']), {'id': test_platform_youtube.VIDEO_ID, 'status': {
            'privacyStatus': 'public', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': False}})
        self.assertEqual(self.quota()['general'], youtube.UPDATE_COST)
        self.assertNotIn('FAKE-ACCESS', json.dumps(result))

    def test_go_public_that_stays_private_is_a_permanent_failure(self):
        self.http.side_effect = [test_platform_youtube.response(200, {
            'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'private'}})]
        result = youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID)
        self.assertFalse(result['ok'])
        self.assertFalse(result['retryable'])
        self.assertIn('приватным', result['error'])

    def test_go_public_repeats_once_on_a_temporary_error(self):
        self.http.side_effect = [test_platform_youtube.error('backendError', 503), test_platform_youtube.response(
            200, {'id': test_platform_youtube.VIDEO_ID, 'status': {'privacyStatus': 'public'}})]
        self.assertTrue(youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID)['ok'])
        self.assertEqual(self.http.call_count, 2)
        self.http.side_effect = [test_platform_youtube.error('backendError', 503)] * 2
        result = youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID)
        self.assertEqual((result['ok'], result['retryable']), (False, True))

    def test_go_public_checks_the_id_and_dry_run_before_http(self):
        self.assertFalse(youtube.go_public(self.item, self.card, 'bad id/../')['ok'])
        self.assertFalse(youtube.go_public(self.item, self.card, None)['ok'])
        os.environ['NET_DRY_RUN'] = '1'
        self.assertTrue(youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID)['ok'])
        self.http.assert_not_called()

    def test_go_public_scheduled_already_public_skips_update_and_costs_1_unit(self):
        self.http.side_effect = [test_platform_youtube.response(200, {
            'items': [{'id': test_platform_youtube.VIDEO_ID,
                       'status': {'privacyStatus': 'public', 'uploadStatus': 'processed'}}]})]
        result = youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID, scheduled=True)
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['receipt']['scheduled_opened'])
        self.assertEqual(result['permalink'], 'https://www.youtube.com/shorts/' + test_platform_youtube.VIDEO_ID)
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.http.call_args_list[0].args[0], 'GET')
        self.assertEqual(self.quota()['general'], youtube.LIST_COST)

    def test_go_public_scheduled_still_private_falls_back_to_update(self):
        self.http.side_effect = [
            test_platform_youtube.response(200, {
                'items': [{'id': test_platform_youtube.VIDEO_ID,
                           'status': {'privacyStatus': 'private', 'uploadStatus': 'processed'}}]}),
            test_platform_youtube.response(200, {
                'id': test_platform_youtube.VIDEO_ID,
                'status': {'privacyStatus': 'public', 'uploadStatus': 'processed'}}),
        ]
        result = youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID, scheduled=True)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['receipt'].get('scheduled_opened'))
        self.assertEqual([c.args[0] for c in self.http.call_args_list], ['GET', 'PUT'])
        self.assertEqual(self.quota()['general'], youtube.LIST_COST + youtube.UPDATE_COST)

    def test_go_public_scheduled_deleted_fails_permanently_without_update(self):
        self.http.side_effect = [test_platform_youtube.response(200, {'items': []})]
        result = youtube.go_public(self.item, self.card, test_platform_youtube.VIDEO_ID, scheduled=True)
        self.assertEqual((result['ok'], result['retryable']), (False, False))
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.quota()['general'], youtube.LIST_COST)


class InstagramStage(test_platform_instagram.Instagram):
    def test_stage_uploads_without_publishing_and_publish_reuses_the_container(self):
        self.replay([{'id': '180000000000200'}, {'success': True}, {'status_code': 'IN_PROGRESS'}])
        first = instagram.stage('reels', self.reel(), self.card)
        self.assert_contract(first)
        self.assertTrue(first['ok'], first)
        self.assertFalse(first['receipt']['ready'])
        self.assertEqual(first['receipt']['container_id'], '180000000000200')
        self.assertEqual(self.calls[0][2]['params']['media_type'], 'REELS')
        self.assertFalse(any('media_publish' in url for _, url, _ in self.calls))
        self.calls.clear()
        self.replay([{'status_code': 'FINISHED'}])
        self.assertTrue(instagram.stage('reels', self.reel(), self.card)['receipt']['ready'])
        self.assertEqual(len(self.calls), 1)
        self.calls.clear()
        self.replay([self.fixture['profile'], self.fixture['quota'], {'status_code': 'FINISHED'},
                     {'id': '181000000000200'}, {'permalink': 'https://www.instagram.com/reel/test_reel/'}])
        result = instagram.publish('reels', self.reel(), self.card)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['receipt']['container_id'], '180000000000200')
        self.assertFalse(any(url.endswith('/media') or 'rupload' in url for _, url, _ in self.calls))
        self.assertFalse(self.responses)
        self.calls.clear()
        self.assertTrue(instagram.stage('reels', self.reel(), self.card)['receipt']['published'])
        self.assertEqual(self.calls, [])

    def test_stage_error_is_read_three_times_before_a_new_upload(self):
        self.replay([{'id': '180000000000200'}, {'success': True}, {'status_code': 'ERROR'}])
        self.assertFalse(instagram.stage('reels', self.reel(), self.card)['receipt']['ready'])
        for _ in range(2):
            self.replay([{'status_code': 'ERROR'}])
            self.assertFalse(instagram.stage('reels', self.reel(), self.card)['receipt']['ready'])
        self.replay([{'id': '180000000000300'}, {'success': True}, {'status_code': 'FINISHED'}])
        result = instagram.stage('reels', self.reel(), self.card)
        self.assertTrue(result['receipt']['ready'])
        self.assertEqual(result['receipt']['container_id'], '180000000000300')

    def test_expired_staged_container_is_uploaded_again(self):
        self.replay([{'id': '180000000000200'}, {'success': True}, {'status_code': 'EXPIRED'}])
        self.assertFalse(instagram.stage('reels', self.reel(), self.card)['receipt']['ready'])
        self.replay([{'id': '180000000000300'}, {'success': True}, {'status_code': 'FINISHED'}])
        self.assertEqual(instagram.stage('reels', self.reel(), self.card)['receipt']['container_id'],
                         '180000000000300')

    def test_only_reels_are_staged_and_dry_run_makes_no_requests(self):
        result = instagram.stage('carousel', self.carousel(), self.card)
        self.assertFalse(result['ok'])
        os.environ['NET_DRY_RUN'] = '1'
        self.addCleanup(os.environ.pop, 'NET_DRY_RUN', None)
        self.assertTrue(instagram.stage('reels', self.reel(), self.card)['receipt']['dry_run'])
        self.assertEqual(self.calls, [])
        self.tokens.assert_not_called()


def load_tests(loader, tests, pattern):
    """Only the tests above: the inherited platform tests run in their own modules."""
    suite = unittest.TestSuite()
    for case in (YouTubeStage, InstagramStage):
        suite.addTests(case(name) for name in sorted(vars(case)) if name.startswith('test_'))
    return suite
