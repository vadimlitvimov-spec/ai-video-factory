"""Owner 2026-11-25 «кнопку чтобы можно было отправить ролик полностью на переделку»: «Переделать» in the content plan."""
import subprocess
from unittest import mock

from network import common, content_plan, registry
from network.tests.test_content_plan import ContentPlan


class Remake(ContentPlan):
    def setUp(self):
        super().setUp()
        self.started = []
        run = mock.patch.object(content_plan.subprocess, 'run', side_effect=self.fake_start)
        run.start()
        self.addCleanup(run.stop)

    def fake_start(self, args, **kw):
        self.started.append(args)
        return subprocess.CompletedProcess(args, 0, 'ok', '')

    def ready_video(self):
        release = self.planned()
        slug = f'net-{self.rid}'
        common.write_json(common.OBR_JOBS / slug / 'job.json', {'slug': slug})
        common.write_text(common.RELEASES / self.rid / 'media' / 'video.mp4', 'mp4')
        registry.set_release(self.rid, kind='video', state='ready', order_slug=slug, order_mode='own-broll', prepared={'x': 1})
        registry.add_publication(self.rid, 'miss', 'instagram', 'reel', word='слово')
        content_plan.approve(self.rid, release['donor_id'])
        return release, slug

    def test_ready_video_is_made_again_with_the_same_donor(self):
        release, slug = self.ready_video()
        content_plan.remake(self.rid, release['donor_id'])
        self.assertEqual(content_plan.remaking(), {self.rid})
        out = content_plan.apply()
        self.assertEqual([x['release'] for x in out['remade']], [self.rid])
        fresh = registry.get_release(self.rid)
        self.assertEqual((fresh['state'], fresh['donor_id']), ('planned', release['donor_id']))
        self.assertNotEqual(fresh['order_slug'], slug)
        self.assertIsNone(fresh['prepared'])
        self.assertEqual(registry.publications(release_id=self.rid), [])
        self.assertFalse((common.RELEASES / self.rid / 'media').exists())
        self.assertEqual(self.calls, [[str(common.OBR_BIN), 'trash', slug]])
        self.assertNotIn(self.rid, content_plan.approvals())   # the old video's approval goes
        self.assertEqual(len(self.started), 1)
        self.assertIn('start.py', ' '.join(self.started[0]))
        self.assertEqual(self.started[0][:2], ['flock', f'{content_plan.AUTOLAUNCH}/.lock'])
        self.assertEqual(content_plan.remaking(), set())
        self.assertEqual(content_plan.apply().get('remade'), None)   # applied once

    def test_second_press_while_pending_is_one_request(self):
        release, _ = self.ready_video()
        content_plan.remake(self.rid, release['donor_id'])
        content_plan.remake(self.rid, release['donor_id'])
        self.assertEqual(len(content_plan.remakes()), 1)

    def test_published_video_is_not_remade(self):
        release, slug = self.ready_video()
        registry.set_release(self.rid, state='published')
        content_plan.remake(self.rid, release['donor_id'])
        out = content_plan.apply()
        self.assertEqual(out['refused'], [self.rid])
        self.assertEqual(registry.get_release(self.rid)['order_slug'], slug)
        self.assertEqual(self.started, [])

    def test_changed_donor_is_stale(self):
        release, slug = self.ready_video()
        content_plan.remake(self.rid, 'yt:other')
        self.assertEqual(content_plan.apply()['stale'], 1)
        self.assertEqual(registry.get_release(self.rid)['order_slug'], slug)

    def test_carousel_is_not_remade(self):
        release = self.planned()
        registry.set_release(self.rid, state='ready', order_slug=f'net-{self.rid}', order_mode='carousel')
        content_plan.remake(self.rid, release['donor_id'])
        self.assertEqual(content_plan.apply()['refused'], [self.rid])


del ContentPlan
