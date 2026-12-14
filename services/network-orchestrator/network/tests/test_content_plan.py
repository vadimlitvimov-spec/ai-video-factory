"""Owner 2026-10-24 «база что выкладывать»: the content plan — «Убрать» → a replacement, a later day's failure reopens."""
import datetime as dt
import sys
import types
import unittest
from unittest import mock

import network
from network import common, content_plan, planner, producer, registry
from network.tests.util import NetTest


class ContentPlan(NetTest):
    def setUp(self):
        super().setUp()
        self.topics = types.ModuleType('network.topics')
        self.topics.conflicts = mock.Mock(return_value=[])
        modules = mock.patch.dict(sys.modules, {'network.topics': self.topics})
        modules.start()
        self.addCleanup(modules.stop)
        package = mock.patch.object(network, 'topics', self.topics, create=True)
        package.start()
        self.addCleanup(package.stop)
        self.calls = []
        mode = mock.patch.object(content_plan, '_mode', side_effect=lambda args: self.calls.append([str(a) for a in args]) or True)
        mode.start()
        self.addCleanup(mode.stop)
        self.account(schedule={'carousel': '12:00'})
        self.date = (dt.date.fromisoformat(common.msk_date()) + dt.timedelta(days=2)).isoformat()
        self.rid = f'{self.date.replace("-", "")}-miss-carousel'

    def donor(self, name, kind='carousel'):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': kind})
        registry.set_donor(donor_id, status='picked', score=10, picked_for=self.date, topic=f'Тема {name}',
                           tools=[f'Tool-{name}'])
        return donor_id

    def planned(self):
        first = self.donor('first0001')
        planner.plan(self.date)
        release = registry.get_release(self.rid)
        self.assertEqual((release['state'], release['donor_id']), ('planned', first))
        return release

    def test_request_checks_the_ids(self):
        with self.assertRaises(ValueError):
            content_plan.request('../x', 'yt:a')
        with self.assertRaises(ValueError):
            content_plan.request(self.rid, '')
        content_plan.request(self.rid, 'yt:a')
        content_plan.request(self.rid, 'yt:a')
        self.assertEqual(len(content_plan.requests()), 1)

    def test_planned_post_is_replaced_by_the_next_donor(self):
        release = self.planned()
        content_plan.request(self.rid, release['donor_id'])
        self.assertEqual(content_plan.apply(), {'removed': 1, 'swapped': 0, 'stale': 0, 'refused': []})
        fresh = registry.get_release(self.rid)
        self.assertEqual((fresh['state'], fresh['donor_id'], fresh['error']), ('skipped', None, planner.SHORTAGE_ERROR))
        self.assertEqual(fresh['order_slug'], f'net-{self.rid}-r1')
        self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'failed')
        self.assertEqual(self.calls, [])   # no order yet — nothing to stop
        second = self.donor('second001')
        planner.plan(self.date)
        fresh = registry.get_release(self.rid)
        self.assertEqual((fresh['state'], fresh['donor_id']), ('planned', second))
        self.assertEqual(producer._slug(fresh), f'net-{self.rid}-r1')
        self.assertEqual(content_plan.apply()['removed'], 0)   # applied once; the new donor stays

    def test_ready_post_loses_its_order_publications_and_media(self):
        release = self.planned()
        slug = f'net-{self.rid}'
        common.write_json(common.CAROUSEL_JOBS / slug / 'job.json', {'slug': slug})
        common.write_text(common.RELEASES / self.rid / 'media' / 'slide-01.mp4', 'mp4')
        common.write_json(common.RELEASES / self.rid / 'prepared.json', {})
        registry.set_release(self.rid, state='ready', order_slug=slug, order_mode='carousel', prepared={'x': 1})
        registry.add_publication(self.rid, 'miss', 'instagram', 'carousel', word='слово')
        content_plan.request(self.rid, release['donor_id'])
        self.assertEqual(content_plan.apply()['removed'], 1)
        self.assertEqual(self.calls, [[str(common.CAROUSEL_BIN), 'trash', slug]])
        self.assertEqual(registry.publications(release_id=self.rid), [])
        self.assertFalse((common.RELEASES / self.rid / 'media').exists())
        self.assertFalse((common.RELEASES / self.rid / 'prepared.json').exists())
        fresh = registry.get_release(self.rid)
        self.assertIsNone(fresh['prepared'])
        self.assertNotEqual(fresh['order_slug'], slug)

    def test_producing_post_is_stopped_first(self):
        release = self.planned()
        slug = f'net-{self.rid}'
        common.write_json(common.CAROUSEL_JOBS / slug / 'job.json', {'slug': slug})
        registry.set_release(self.rid, state='producing', order_slug=slug, order_mode='carousel')
        content_plan.request(self.rid, release['donor_id'])
        content_plan.apply()
        self.assertEqual([c[1] for c in self.calls], ['stop', 'trash'])

    def test_published_or_changed_post_is_kept(self):
        release = self.planned()
        registry.set_release(self.rid, state='published')
        content_plan.request(self.rid, release['donor_id'])
        content_plan.request(self.rid, 'yt:someoneelse')
        out = content_plan.apply()
        self.assertEqual((out['removed'], out['stale'], out['refused']), (0, 1, [self.rid]))
        self.assertEqual(registry.get_release(self.rid)['state'], 'published')

    def test_later_day_failure_takes_the_next_donor(self):
        release = self.planned()
        conf = common.config()
        conf['retries'] = {'resume': 0, 'fallback_donors': 0, 'publish': 3}
        meta = {'slug': producer._slug(release), 'resumes': 0, 'start_failures': 0, 'requested_at': common.iso()}
        for n in range(content_plan.REFAIL_MAX):
            summary = {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0}
            producer._failure(registry.get_release(self.rid), meta, 'подставной сбой', None, conf, common.now(), summary)
            self.assertEqual(summary['retried'], 1)
            fresh = registry.get_release(self.rid)
            self.assertEqual((fresh['state'], fresh['donor_id']), ('skipped', None))
            self.assertTrue(content_plan.kick_path().is_file())
            registry.set_release(self.rid, state='producing', donor_id=self.donor(f'next{n:05d}'))
        self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'failed')
        summary = {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0}
        producer._failure(registry.get_release(self.rid), meta, 'подставной сбой', None, conf, common.now(), summary)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(registry.get_release(self.rid)['state'], 'failed')

    def test_todays_failure_is_unchanged(self):
        self.date = common.msk_date()
        self.rid = f'{self.date.replace("-", "")}-miss-carousel'
        self.planned()
        conf = common.config()
        conf['retries'] = {'resume': 0, 'fallback_donors': 0, 'publish': 3}
        summary = {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0}
        meta = {'slug': 'x', 'resumes': 0, 'start_failures': 0, 'requested_at': common.iso()}
        producer._failure(registry.get_release(self.rid), meta, 'сбой', None, conf, common.now(), summary)
        self.assertEqual((summary['failed'], registry.get_release(self.rid)['state']), (1, 'failed'))

    # owner 2026-10-27: «удерживаю карточку ролика… чтобы из него сделалась карусель на другом аккаунте»
    def other(self, donor_id=None, kind='video', state=None):
        rid = f'{self.date.replace("-", "")}-nika-{kind}'
        registry.add_release({'id': rid, 'date': self.date, 'account': 'nika', 'kind': kind,
                              'slot_at': common.iso(common.at_msk(self.date, '18:00')), 'start_at': common.iso(),
                              'order_mode': 'carousel' if kind == 'carousel' else 'own-broll', 'donor_id': donor_id,
                              'state': state or ('planned' if donor_id else 'skipped'),
                              'error': None if donor_id else planner.SHORTAGE_ERROR})
        if donor_id:
            registry.set_donor(donor_id, status='used', used_by=rid)
        return rid

    def test_swap_gives_each_slot_the_other_donor_in_its_own_format(self):
        release = self.planned()
        video = self.donor('video0001', kind='video')
        rid = self.other(video)
        content_plan.swap(self.rid, release['donor_id'], rid, video)
        content_plan.swap(self.rid, release['donor_id'], rid, video)
        self.assertEqual(len(content_plan.swaps()), 1)
        self.assertEqual(content_plan.apply(), {'removed': 0, 'swapped': 1, 'stale': 0, 'refused': []})
        mine, theirs = registry.get_release(self.rid), registry.get_release(rid)
        self.assertEqual((mine['kind'], mine['donor_id'], mine['state'], mine['topic']), ('carousel', video, 'planned', 'Тема video0001'))
        self.assertEqual((theirs['kind'], theirs['donor_id'], theirs['state']), ('video', release['donor_id'], 'planned'))
        self.assertEqual(registry.get_donor(video)['kind'], 'carousel')
        self.assertEqual((registry.get_donor(release['donor_id'])['kind'], registry.get_donor(release['donor_id'])['used_by']),
                         ('video', rid))
        self.assertEqual(self.calls, [])
        self.assertEqual(content_plan.apply()['swapped'], 0)   # applied once

    def test_swap_of_a_ready_post_trashes_its_order_and_makes_it_again(self):
        release = self.planned()
        slug = f'net-{self.rid}'
        common.write_json(common.CAROUSEL_JOBS / slug / 'job.json', {'slug': slug})
        common.write_text(common.RELEASES / self.rid / 'media' / 'slide-01.mp4', 'mp4')
        registry.set_release(self.rid, state='ready', order_slug=slug, order_mode='carousel', prepared={'x': 1})
        registry.add_publication(self.rid, 'miss', 'instagram', 'carousel', word='слово')
        content_plan.approve(self.rid, release['donor_id'])
        video = self.donor('video0001', kind='video')
        rid = self.other(video)
        content_plan.swap(self.rid, release['donor_id'], rid, video)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        self.assertEqual(self.calls, [[str(common.CAROUSEL_BIN), 'trash', slug]])
        fresh = registry.get_release(self.rid)
        self.assertEqual((fresh['state'], fresh['prepared']), ('planned', None))
        self.assertNotEqual(producer._slug(fresh), slug)
        self.assertEqual(registry.publications(release_id=self.rid), [])
        self.assertFalse((common.RELEASES / self.rid / 'media').exists())
        self.assertIsNone(content_plan.approved_at(fresh))

    def test_instagram_carousel_does_not_become_a_video(self):
        release = self.planned()
        registry.upsert_donor({'id': 'ig:post0001', 'url': 'https://www.instagram.com/p/post0001/', 'kind': 'carousel',
                               'platform': 'instagram'})
        registry.set_release(self.rid, donor_id='ig:post0001')
        video = self.donor('video0001', kind='video')
        rid = self.other(video)
        content_plan.swap(self.rid, 'ig:post0001', rid, video)
        out = content_plan.apply()
        self.assertEqual((out['swapped'], out['refused']), (0, [self.rid]))
        self.assertEqual(registry.get_release(rid)['donor_id'], video)
        self.assertNotEqual(release['donor_id'], None)

    def test_move_to_an_empty_slot_keeps_the_donor_and_opens_the_old_one(self):
        release = self.planned()
        rid = self.other(kind='video')
        content_plan.swap(self.rid, release['donor_id'], rid, None)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        theirs, mine = registry.get_release(rid), registry.get_release(self.rid)
        self.assertEqual((theirs['state'], theirs['donor_id']), ('planned', release['donor_id']))
        self.assertEqual((mine['state'], mine['donor_id'], mine['error']), ('skipped', None, planner.SHORTAGE_ERROR))
        self.assertEqual(registry.get_donor(release['donor_id'])['status'], 'used')
        second = self.donor('second001')
        planner.plan(self.date)
        self.assertEqual(registry.get_release(self.rid)['donor_id'], second)

    def test_changed_posts_are_not_swapped(self):
        release = self.planned()
        video = self.donor('video0001', kind='video')
        rid = self.other(video)
        content_plan.swap(self.rid, release['donor_id'], rid, 'yt:someoneelse')
        self.assertEqual(content_plan.apply()['stale'], 1)
        self.assertEqual(registry.get_release(rid)['donor_id'], video)
        with self.assertRaises(ValueError):
            content_plan.swap(self.rid, release['donor_id'], self.rid, None)

    # owner 2026-11-22 «при переносе готовый ролик ушёл в корзину… реши эту проблему»: one account, one format — the made
    # post moves with its donor
    def day(self, n):
        return (dt.date.fromisoformat(self.date) + dt.timedelta(days=n)).isoformat()

    def slot(self, date, donor_id=None):
        rid = f'{date.replace("-", "")}-miss-carousel'
        registry.add_release({'id': rid, 'date': date, 'account': 'miss', 'kind': 'carousel',
                              'slot_at': common.iso(common.at_msk(date, '12:00')), 'start_at': common.iso(),
                              'order_mode': 'carousel', 'donor_id': donor_id,
                              'state': 'planned' if donor_id else 'skipped',
                              'error': None if donor_id else planner.SHORTAGE_ERROR})
        if donor_id:
            registry.set_donor(donor_id, status='used', used_by=rid)
        return rid

    def made(self, date, name, state='ready'):
        donor = self.donor(name)
        rid = self.slot(date, donor)
        slug = f'net-{rid}'
        common.write_json(common.CAROUSEL_JOBS / slug / 'job.json', {'slug': slug})
        media = common.RELEASES / rid / 'media'
        common.write_text(media / 'slide-01.mp4', name)
        prepared = {'instagram:carousel': {'items': [str(media / 'slide-01.mp4')], 'word': name, 'caption': name}}
        common.write_json(common.RELEASES / rid / 'prepared.json', prepared)
        registry.set_release(rid, state=state, order_slug=slug, prepared=prepared, topic=f'Тема {name}',
                             out={'job': str(common.CAROUSEL_JOBS / slug)})
        registry.add_publication(rid, 'miss', 'instagram', 'carousel', word=name)
        registry.kv_set(f'producer:{rid}', {'slug': slug})
        if state == 'ready':
            content_plan.approve(rid, donor)
        return rid, donor, slug

    def items(self, rid):
        return [str(common.RELEASES / rid / 'media' / 'slide-01.mp4')]

    def test_made_posts_of_one_account_swap_with_their_donors_and_are_not_made_again(self):
        a, da, sa = self.made(self.date, 'first0001')
        b, db, sb = self.made(self.day(1), 'second001')
        content_plan.swap(a, da, b, db)
        self.assertEqual(content_plan.apply(), {'removed': 0, 'swapped': 1, 'stale': 0, 'refused': []})
        self.assertEqual(self.calls, [])   # nothing stopped, nothing in the trash
        ra, rb = registry.get_release(a), registry.get_release(b)
        self.assertEqual((ra['donor_id'], ra['state'], ra['order_slug'], ra['topic']), (db, 'ready', sb, 'Тема second001'))
        self.assertEqual((rb['donor_id'], rb['state'], rb['order_slug'], rb['topic']), (da, 'ready', sa, 'Тема first0001'))
        self.assertEqual(rb['out'], {'job': str(common.CAROUSEL_JOBS / sa)})
        self.assertEqual(rb['prepared']['instagram:carousel']['items'], self.items(b))
        self.assertEqual(ra['prepared']['instagram:carousel']['items'], self.items(a))
        self.assertEqual(common.read_json(common.RELEASES / b / 'prepared.json')['instagram:carousel']['items'], self.items(b))
        self.assertEqual((common.RELEASES / b / 'media' / 'slide-01.mp4').read_text(), 'first0001')
        self.assertEqual((common.RELEASES / a / 'media' / 'slide-01.mp4').read_text(), 'second001')
        self.assertEqual([p['word'] for p in registry.publications(release_id=b)], ['first0001'])
        self.assertEqual([p['word'] for p in registry.publications(release_id=a)], ['second001'])
        self.assertEqual((registry.get_donor(da)['used_by'], registry.get_donor(db)['used_by']), (b, a))
        self.assertEqual((registry.kv_get(f'producer:{b}'), registry.kv_get(f'producer:{a}')), ({'slug': sa}, {'slug': sb}))
        self.assertIsNotNone(content_plan.approved_at(ra))
        self.assertIsNotNone(content_plan.approved_at(rb))
        self.assertEqual(sorted(p.name for p in common.RELEASES.iterdir()), sorted([a, b]))   # no temporary folder
        self.assertEqual(content_plan.apply()['swapped'], 0)   # applied once

    def test_made_post_moved_to_an_empty_slot_of_its_account_goes_there_as_it_is(self):
        a, da, sa = self.made(self.date, 'first0001')
        b = self.slot(self.day(1))
        common.write_text(common.RELEASES / b / 'brief.md', 'old')   # what the empty slot kept of an older post
        content_plan.swap(a, da, b, None)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        self.assertEqual(self.calls, [])
        ra, rb = registry.get_release(a), registry.get_release(b)
        self.assertEqual((rb['donor_id'], rb['state'], rb['order_slug']), (da, 'ready', sa))
        self.assertEqual(rb['prepared']['instagram:carousel']['items'], self.items(b))
        self.assertEqual((ra['state'], ra['donor_id'], ra['error']), ('skipped', None, planner.SHORTAGE_ERROR))
        self.assertTrue(ra['order_slug'].startswith(f'net-{a}-r'))
        self.assertFalse((common.RELEASES / a / 'media').exists())
        self.assertEqual((common.RELEASES / b / 'media' / 'slide-01.mp4').read_text(), 'first0001')
        self.assertEqual([p['word'] for p in registry.publications(release_id=b)], ['first0001'])
        self.assertEqual(registry.publications(release_id=a), [])
        self.assertEqual((registry.get_donor(da)['status'], registry.get_donor(da)['used_by']), ('used', b))
        self.assertIsNotNone(content_plan.approved_at(rb))

    def test_made_post_swapped_with_a_planned_one_keeps_its_video(self):
        a, da, sa = self.made(self.date, 'first0001', state='producing')
        db = self.donor('second001')
        b = self.slot(self.day(1), db)
        content_plan.swap(a, da, b, db)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        self.assertEqual(self.calls, [])   # the running order is not stopped: it now makes B's post
        ra, rb = registry.get_release(a), registry.get_release(b)
        self.assertEqual((rb['donor_id'], rb['state'], producer._slug(rb)), (da, 'producing', sa))
        self.assertEqual((ra['donor_id'], ra['state'], ra['prepared']), (db, 'planned', None))
        self.assertNotEqual(producer._slug(ra), sa)
        self.assertFalse((common.CAROUSEL_JOBS / producer._slug(ra)).exists())
        self.assertFalse((common.RELEASES / a / 'media').exists())
        self.assertEqual(registry.publications(release_id=a), [])
        self.assertEqual((registry.get_donor(db)['used_by'], registry.get_donor(da)['used_by']), (a, b))

    def test_other_account_still_makes_the_post_again(self):
        a, da, sa = self.made(self.date, 'first0001')
        video = self.donor('video0001', kind='video')
        rid = self.other(video)
        content_plan.swap(a, da, rid, video)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        self.assertEqual(self.calls, [[str(common.CAROUSEL_BIN), 'trash', sa]])
        self.assertEqual(registry.get_release(rid)['state'], 'planned')

    def test_a_registry_failure_puts_the_folders_back(self):
        a, da, sa = self.made(self.date, 'first0001')
        db = self.donor('second001')
        b = self.slot(self.day(1), db)
        common.write_text(common.RELEASES / b / 'brief.md', 'b')
        content_plan.swap(a, da, b, db)
        with mock.patch.object(content_plan, '_place', side_effect=RuntimeError('сбой')):
            with self.assertRaises(RuntimeError):
                content_plan.apply()
        self.assertEqual((common.RELEASES / a / 'media' / 'slide-01.mp4').read_text(), 'first0001')
        self.assertEqual(common.read_json(common.RELEASES / a / 'prepared.json')['instagram:carousel']['items'], self.items(a))
        self.assertEqual((common.RELEASES / b / 'brief.md').read_text(), 'b')
        self.assertEqual((registry.get_release(a)['state'], registry.get_release(a)['donor_id']), ('ready', da))
        self.assertEqual([p['word'] for p in registry.publications(release_id=a)], ['first0001'])


if __name__ == '__main__':
    unittest.main()
