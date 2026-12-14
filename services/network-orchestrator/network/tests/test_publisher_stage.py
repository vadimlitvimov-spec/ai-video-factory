"""Upload ahead (owner 2026-11-19 «отложенная публикация… чтобы ролики выходили в срок»): fake platforms only."""
import datetime as dt
import os
import unittest
from unittest import mock

from network import accounts, common, content_plan, publisher, registry
from network.platforms import fake
from network.tests import test_publisher


class Stage(test_publisher.Publisher):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(fake.Platform, 'check_access', autospec=True, return_value={'ok': True})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(os.environ.pop, 'NET_FAKE_FAIL', None)

    def video(self):
        self.connected()
        release = self.release(kind='video')
        return release, common.parse(release['slot_at'])

    def mark(self, release, platform):
        return registry.kv_get(publisher.STAGE_KEY + str(self.publication(release, platform)['id']))

    def test_approved_video_is_uploaded_ahead_and_only_opened_at_the_slot(self):
        release, slot = self.video()
        summary = self.tick_at(slot - dt.timedelta(hours=2))
        self.assertEqual((summary['prepared'], summary['staged'], summary['published']), (1, 2, 0))
        staged_youtube, staged_instagram = self.fake_log('youtube-stage'), self.fake_log('instagram-stage')
        self.assertEqual((len(staged_youtube), len(staged_instagram)), (1, 1))
        self.assertEqual(self.fake_log('youtube'), [])
        self.assertEqual(self.fake_log('instagram'), [])
        self.assertTrue(all(p['state'] == 'pending' and p['attempts'] == 0
                            for p in registry.publications(release_id=release['id'])))
        self.assertEqual(self.mark(release, 'youtube')['video_id'], staged_youtube[0]['remote_id'])
        # A second tick in the window does not upload again.
        self.assertNotIn('staged', self.tick_at(slot - dt.timedelta(hours=1)))
        self.assertEqual(len(self.fake_log('youtube-stage')), 1)
        self.assertEqual(self.tick_at(slot)['published'], 1)
        youtube = self.publication(release, 'youtube')
        self.assertEqual((youtube['state'], youtube['remote_id']), ('published', staged_youtube[0]['remote_id']))
        self.assertEqual(youtube['published_at'], release['slot_at'])
        self.assertTrue(youtube['receipt']['staged'])
        self.assertEqual([r['remote_id'] for r in self.fake_log('youtube')], [youtube['remote_id']])
        self.assertTrue(self.fake_log('youtube')[0]['staged'])
        self.assertEqual(self.publication(release, 'instagram')['state'], 'published')
        self.assertEqual(len(self.fake_log('instagram')), 1)
        self.assertEqual(len(self.fake_log('youtube-stage')), 1)

    def test_window_starts_three_hours_and_ends_twenty_minutes_before_the_slot(self):
        release, slot = self.video()
        self.assertNotIn('staged', self.tick_at(slot - dt.timedelta(hours=3, minutes=1)))
        self.assertNotIn('staged', self.tick_at(slot - dt.timedelta(minutes=19)))
        self.assertEqual(self.fake_log('youtube-stage'), [])
        self.assertEqual(self.tick_at(slot - dt.timedelta(minutes=20))['staged'], 2)

    def test_ready_inside_the_last_twenty_minutes_uploads_at_the_slot(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(minutes=10))
        self.assertEqual(self.tick_at(slot)['published'], 1)
        self.assertEqual(self.fake_log('youtube-stage'), [])
        self.assertFalse(self.fake_log('youtube')[0].get('staged'))

    def test_unapproved_video_is_not_uploaded_ahead(self):
        common.write_json(common.CONFIG_FILE, {'require_approval': True})
        release, slot = self.video()
        registry.set_release(release['id'], donor_id='yt:d1')
        self.assertNotIn('staged', self.tick_at(slot - dt.timedelta(hours=2)))
        self.assertEqual(self.fake_log('youtube-stage'), [])
        content_plan.approve(release['id'], 'yt:d1')
        self.assertEqual(self.tick_at(slot - dt.timedelta(hours=1))['staged'], 2)

    def test_switch_off_returns_the_upload_at_the_slot(self):
        common.write_json(common.CONFIG_FILE, {'stage_ahead': False})
        release, slot = self.video()
        self.assertNotIn('staged', self.tick_at(slot - dt.timedelta(hours=2)))
        self.assertEqual(self.fake_log('youtube-stage'), [])
        self.assertEqual(self.tick_at(slot)['published'], 1)
        self.assertFalse(publisher._stage_settings({'stage_ahead': {'enabled': False}})['enabled'])
        self.assertEqual(publisher._stage_settings({'stage_ahead': {'minutes': 60}})['minutes'], 60)
        self.assertTrue(publisher._stage_settings({})['enabled'])

    def test_stopped_system_and_dry_run_never_upload_ahead(self):
        release, slot = self.video()
        with mock.patch.object(common, 'running', return_value=False):
            self.tick_at(slot - dt.timedelta(hours=2))
        os.environ['NET_DRY_RUN'] = '1'
        self.addCleanup(os.environ.pop, 'NET_DRY_RUN', None)
        self.tick_at(slot - dt.timedelta(hours=1))
        self.assertEqual(self.fake_log('youtube-stage'), [])
        self.assertEqual(self.fake_log('instagram-stage'), [])

    def test_failed_upload_ahead_is_retried_then_the_slot_uploads_the_old_way(self):
        os.environ['NET_FAKE_FAIL'] = 'youtube:stage'
        release, slot = self.video()
        self.assertEqual(self.tick_at(slot - dt.timedelta(hours=2))['staged'], 1)  # Instagram only
        mark = self.mark(release, 'youtube')
        self.assertEqual((mark['ready'], mark['tries'], mark['next_at']),
                         (False, 1, common.iso(slot - dt.timedelta(hours=1, minutes=55))))
        self.tick_at(slot - dt.timedelta(hours=1, minutes=58))  # before next_at: no new try
        self.assertEqual(self.mark(release, 'youtube')['tries'], 1)
        self.tick_at(slot - dt.timedelta(hours=1, minutes=55))
        self.assertEqual(self.mark(release, 'youtube')['tries'], 2)
        self.assertEqual(self.tick_at(slot)['published'], 1)
        youtube = self.fake_log('youtube')
        self.assertEqual(len(youtube), 1)
        self.assertFalse(youtube[0].get('staged'))
        self.assertEqual(self.publication(release, 'youtube')['state'], 'published')

    def test_remade_video_uploads_anew_and_names_the_private_copy(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        old = self.mark(release, 'youtube')['video_id']
        prepared = registry.get_release(release['id'])['prepared']
        prepared['youtube:shorts'] = dict(prepared['youtube:shorts'], title='Другой заголовок #shorts')
        registry.set_release(release['id'], prepared=prepared)
        self.assertEqual(self.tick_at(slot)['published'], 1)
        youtube = self.publication(release, 'youtube')
        self.assertNotEqual(youtube['remote_id'], old)
        self.assertEqual(youtube['receipt']['private_copy'], old)
        self.assertEqual(self.fake_log('youtube')[0]['item']['title'], 'Другой заголовок #shorts')

    def test_remade_video_inside_the_window_is_uploaded_ahead_again(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        old = self.mark(release, 'youtube')['video_id']
        prepared = registry.get_release(release['id'])['prepared']
        prepared['youtube:shorts'] = dict(prepared['youtube:shorts'], title='Новый #shorts')
        registry.set_release(release['id'], prepared=prepared)
        self.assertEqual(self.tick_at(slot - dt.timedelta(hours=1))['staged'], 1)
        mark = self.mark(release, 'youtube')
        self.assertEqual(mark['replaced'], old)
        self.assertNotEqual(mark['video_id'], old)
        self.tick_at(slot)
        self.assertEqual(self.publication(release, 'youtube')['remote_id'], mark['video_id'])
        self.assertEqual(self.publication(release, 'youtube')['receipt']['private_copy'], old)

    def test_opening_failure_backs_off_without_a_new_upload(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        video = self.mark(release, 'youtube')['video_id']
        os.environ['NET_FAKE_FAIL'] = 'youtube:go_public'
        self.tick_at(slot)
        youtube = self.publication(release, 'youtube')
        self.assertEqual((youtube['state'], youtube['attempts']), ('failed', 1))
        self.assertEqual(youtube['next_try_at'], common.iso(slot + dt.timedelta(minutes=10)))
        os.environ.pop('NET_FAKE_FAIL')
        self.tick_at(slot + dt.timedelta(minutes=10))
        youtube = self.publication(release, 'youtube')
        self.assertEqual((youtube['state'], youtube['remote_id']), ('published', video))
        self.assertEqual(len(self.fake_log('youtube-stage')), 1)
        self.assertEqual(len(self.fake_log('youtube')), 1)

    def test_refused_opening_uploads_the_old_way_at_once(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        video = self.mark(release, 'youtube')['video_id']
        os.environ['NET_FAKE_FAIL'] = 'youtube:go_public_denied'
        self.assertEqual(self.tick_at(slot)['published'], 1)
        youtube = self.publication(release, 'youtube')
        self.assertEqual(youtube['state'], 'published')
        self.assertNotEqual(youtube['remote_id'], video)
        self.assertEqual(youtube['receipt']['private_copy'], video)
        self.assertEqual(youtube['receipt']['go_public_error'], 'тестовый отказ площадки')
        self.assertFalse(self.fake_log('youtube')[0].get('staged'))

    def test_upload_ahead_stops_before_the_slot_tick(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=4))  # prepared, outside the window
        release = registry.get_release(release['id'])
        now = slot - dt.timedelta(hours=2)
        common.set_now(now)
        # The tick began so long ago that the slot is less than stop_minutes away in real time.
        started = publisher.time.monotonic() - (slot - now).total_seconds()
        self.assertEqual(publisher._stage(release, accounts.get('miss'), now, common.config(), started), 0)
        self.assertEqual(self.fake_log('youtube-stage'), [])
        self.assertEqual(publisher._stage(release, accounts.get('miss'), now, common.config(),
                                         publisher.time.monotonic()), 2)

    # owner 2026-11-20 «через запланированную публикацию чтобы ролик там на самом ютуб обработался»
    def schedules(self):
        return [(r['video_id'], r['publish_at']) for r in self.fake_log('youtube-schedule')]

    def approved_video(self):
        common.write_json(common.CONFIG_FILE, {'require_approval': True})
        release, slot = self.video()
        registry.set_release(release['id'], donor_id='yt:d1')
        content_plan.approve(release['id'], 'yt:d1')
        self.tick_at(slot - dt.timedelta(hours=2))
        return registry.get_release(release['id']), slot, self.mark(release, 'youtube')['video_id']

    def test_youtube_goes_up_scheduled_for_its_slot(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        self.assertEqual(self.fake_log('youtube-stage')[0]['item']['publish_at'], release['slot_at'])
        self.assertNotIn('publish_at', self.fake_log('instagram-stage')[0]['item'])
        mark = self.mark(release, 'youtube')
        self.assertEqual((mark['scheduled'], mark['publish_at'], mark['account']), (True, release['slot_at'], 'miss'))
        self.tick_at(slot - dt.timedelta(hours=1))
        self.assertEqual(self.schedules(), [])   # in line with its post: nothing to change
        self.assertEqual(self.tick_at(slot)['published'], 1)
        self.assertEqual(self.publication(release, 'youtube')['remote_id'], mark['video_id'])
        self.tick_at(slot + dt.timedelta(minutes=5))
        self.assertEqual(self.schedules(), [])   # its time came: never touched

    def test_schedule_off_in_config_uploads_private_without_a_time(self):
        common.write_json(common.CONFIG_FILE, {'stage_ahead': {'schedule': False}})
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        self.assertNotIn('publish_at', self.fake_log('youtube-stage')[0]['item'])
        self.assertFalse(self.mark(release, 'youtube')['scheduled'])

    def test_withdrawn_approval_takes_the_schedule_off_and_back(self):
        release, slot, video = self.approved_video()
        content_plan.approve(release['id'], 'yt:d1', on=False)
        self.tick_at(slot - dt.timedelta(hours=1, minutes=50))
        self.assertEqual(self.schedules(), [(video, None)])
        mark = self.mark(release, 'youtube')
        self.assertEqual((mark['scheduled'], mark['publish_at'], mark['off']), (False, None, True))
        self.tick_at(slot - dt.timedelta(hours=1, minutes=49))
        self.assertEqual(len(self.schedules()), 1)
        content_plan.approve(release['id'], 'yt:d1')
        self.tick_at(slot - dt.timedelta(hours=1, minutes=40))
        self.assertEqual(self.schedules()[-1], (video, release['slot_at']))
        self.assertEqual(self.mark(release, 'youtube')['scheduled'], True)

    def test_stopped_network_still_takes_a_withdrawn_schedule_off(self):
        release, slot, video = self.approved_video()
        content_plan.approve(release['id'], 'yt:d1', on=False)
        with mock.patch.object(common, 'running', return_value=False):
            self.tick_at(slot - dt.timedelta(hours=1))
        self.assertEqual(self.schedules(), [(video, None)])

    def test_moved_slot_moves_the_schedule(self):
        release, slot, video = self.approved_video()
        later = slot + dt.timedelta(hours=2)
        registry.set_release(release['id'], slot_at=common.iso(later))
        self.tick_at(slot - dt.timedelta(hours=1))
        self.assertEqual(self.schedules(), [(video, common.iso(later))])

    def test_removed_post_takes_the_schedule_off_for_good(self):
        release, slot, video = self.approved_video()
        key = publisher.STAGE_KEY + str(self.publication(release, 'youtube')['id'])
        registry.drop_publications(release['id'])
        self.tick_at(slot - dt.timedelta(hours=1))
        self.assertEqual(self.schedules(), [(video, None)])
        self.assertFalse(registry.kv_get(key).get('off'))
        self.tick_at(slot - dt.timedelta(minutes=50))
        self.assertEqual(len(self.schedules()), 1)

    def test_remade_post_takes_the_old_schedule_off_and_schedules_the_new_upload(self):
        release, slot = self.video()
        self.tick_at(slot - dt.timedelta(hours=2))
        old = self.mark(release, 'youtube')['video_id']
        prepared = registry.get_release(release['id'])['prepared']
        prepared['youtube:shorts'] = dict(prepared['youtube:shorts'], title='Новый #shorts')
        registry.set_release(release['id'], prepared=prepared)
        self.tick_at(slot - dt.timedelta(hours=1))
        mark = self.mark(release, 'youtube')
        self.assertIn((old, None), self.schedules())
        self.assertNotEqual(mark['video_id'], old)
        self.assertEqual((mark['scheduled'], mark['publish_at']), (True, release['slot_at']))
        self.assertFalse(mark.get('orphans'))

    def test_failed_schedule_change_is_retried_and_reported_once(self):
        release, slot, video = self.approved_video()
        content_plan.approve(release['id'], 'yt:d1', on=False)
        os.environ['NET_FAKE_FAIL'] = 'youtube:schedule'
        self.tick_at(slot - dt.timedelta(hours=1, minutes=50))
        mark = self.mark(release, 'youtube')
        self.assertTrue(mark['scheduled'])
        self.assertEqual(mark['next_sched_at'], common.iso(slot - dt.timedelta(hours=1, minutes=45)))
        self.assertEqual(len(registry.events(kind='publish_failed')), 1)
        os.environ.pop('NET_FAKE_FAIL')
        self.tick_at(slot - dt.timedelta(hours=1, minutes=47))
        self.assertEqual(self.schedules(), [])
        self.tick_at(slot - dt.timedelta(hours=1, minutes=45))
        self.assertEqual(self.schedules(), [(video, None)])
        self.assertIsNone(self.mark(release, 'youtube')['sched_error'])

    def test_carousel_is_not_uploaded_ahead(self):
        self.connected()
        release = self.release(kind='carousel')
        self.assertNotIn('staged', self.tick_at(common.parse(release['slot_at']) - dt.timedelta(hours=1)))
        self.assertEqual(self.fake_log('instagram-stage'), [])

    def test_adapter_exception_while_staging_never_blocks_the_release(self):
        release, slot = self.video()
        with mock.patch.object(fake.Platform, 'stage', side_effect=RuntimeError('boom')):
            summary = self.tick_at(slot - dt.timedelta(hours=2))
        self.assertNotIn('staged', summary)
        self.assertEqual(summary['failed'], 0)
        self.assertEqual(registry.get_release(release['id'])['state'], 'ready')
        self.assertEqual(self.tick_at(slot)['published'], 1)

    # owner 2026-11-27: Off Grid went up three times after two swaps in the plan — a moved post keeps its upload
    def two_made_videos(self):
        self.connected()

        def media(release, account):
            folder = common.RELEASES / release['id'] / 'media'
            common.write_text(folder / 'video.mp4', f"кадры {release['id']}")
            common.write_text(folder / 'cover.jpg', f"обложка {release['id']}")
            return {'instagram:reels': {'video': str(folder / 'video.mp4'), 'cover': str(folder / 'cover.jpg')},
                    'youtube:shorts': {'video': str(folder / 'video.mp4')}}
        self.prepare.side_effect = media
        first = common.at_msk('2026-10-13', '18:00')
        ids = []
        for rid, slot, donor in (('20261013-miss-video', first, 'yt:first0001'),
                                 ('20261013-miss-video-2', first + dt.timedelta(hours=3), 'yt:second001')):
            registry.upsert_donor({'id': donor, 'url': f'https://youtu.be/{donor[3:]}', 'kind': 'video'})
            registry.add_release({'id': rid, 'date': '2026-10-13', 'account': 'miss', 'kind': 'video',
                                  'slot_at': common.iso(slot), 'start_at': common.iso(slot - dt.timedelta(hours=3)),
                                  'state': 'produced', 'donor_id': donor, 'out': {'video': 'video.mp4'}})
            ids.append(rid)
        return ids, first

    def carry(self, a, b):
        content_plan._carry(registry.get_release(a), registry.get_release(b), f'plan:swapped:{a}:{b}')

    def test_swapped_post_keeps_its_upload_and_its_schedule_follows_the_slot(self):
        (a, b), first = self.two_made_videos()
        self.tick_at(first - dt.timedelta(hours=2))   # both prepared, the 18:00 one goes up ahead
        self.assertEqual(len(self.fake_log('youtube-stage')), 1)
        video = self.mark(registry.get_release(a), 'youtube')['video_id']
        self.carry(a, b)   # the owner drags the 18:00 post onto 21:00
        later = common.parse(registry.get_release(b)['slot_at'])
        self.tick_at(first - dt.timedelta(hours=1, minutes=50))
        self.assertEqual(self.schedules(), [(video, common.iso(later))])
        staged = self.fake_log('youtube-stage')
        self.assertEqual(len(staged), 2)   # only the post that came to 18:00 goes up: it had no upload yet
        self.assertNotEqual(staged[1]['remote_id'], video)
        self.assertTrue(staged[1]['item']['video'].endswith(f'/{a}/media/video.mp4'))
        self.assertEqual(self.mark(registry.get_release(b), 'youtube')['release'], b)
        self.tick_at(later - dt.timedelta(hours=2))   # inside 21:00's window: nothing goes up again
        self.assertEqual(len(self.fake_log('youtube-stage')), 2)
        self.tick_at(later)
        youtube = self.publication(registry.get_release(b), 'youtube')
        self.assertEqual((youtube['state'], youtube['remote_id']), ('published', video))
        self.assertNotIn('private_copy', youtube['receipt'])
        self.assertEqual(len(self.fake_log('youtube-stage')), 2)

    def test_rerendered_video_at_the_same_place_still_goes_up_anew(self):
        (a, b), first = self.two_made_videos()
        self.tick_at(first - dt.timedelta(hours=2))
        old = self.mark(registry.get_release(a), 'youtube')['video_id']
        common.write_text(common.RELEASES / a / 'media' / 'video.mp4', 'другие кадры')
        self.tick_at(first - dt.timedelta(hours=1))
        mark = self.mark(registry.get_release(a), 'youtube')
        self.assertNotEqual(mark['video_id'], old)
        self.assertEqual(mark['replaced'], old)
        self.assertIn((old, None), self.schedules())

    def test_upload_ahead_from_before_the_change_is_still_used(self):
        (a, b), first = self.two_made_videos()
        self.tick_at(first - dt.timedelta(hours=2))
        release = registry.get_release(a)
        key = publisher.STAGE_KEY + str(self.publication(release, 'youtube')['id'])
        mark = registry.kv_get(key)
        mark.pop('content')   # a mark written before 27.11
        registry.kv_set(key, mark)
        self.assertNotIn('staged', self.tick_at(first - dt.timedelta(hours=1)))
        self.tick_at(first)
        self.assertEqual(self.publication(release, 'youtube')['remote_id'], mark['video_id'])
        mine = str(common.RELEASES / a / 'media' / 'video.mp4')
        self.assertEqual([r['item']['video'] for r in self.fake_log('youtube-stage')].count(mine), 1)

    def test_content_print_ignores_where_the_file_lies(self):
        one, two = self.tmp / 'one' / 'video.mp4', self.tmp / 'two' / 'video.mp4'
        for path in (one, two):
            common.write_text(path, 'те же кадры')
        self.assertEqual(publisher._content_print({'video': str(one), 'title': 'T'}),
                         publisher._content_print({'video': str(two), 'title': 'T'}))
        self.assertNotEqual(publisher._content_print({'video': str(one), 'title': 'T'}),
                            publisher._content_print({'video': str(one), 'title': 'Другой'}))
        common.write_text(two, 'другие кадры')
        self.assertNotEqual(publisher._content_print({'video': str(one)}), publisher._content_print({'video': str(two)}))


def load_tests(loader, tests, pattern):
    """Only this module's tests: the inherited Publisher tests run in test_publisher."""
    return unittest.TestSuite(Stage(name) for name in sorted(vars(Stage)) if name.startswith('test_'))
