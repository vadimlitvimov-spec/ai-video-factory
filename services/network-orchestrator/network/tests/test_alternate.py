"""Owner 2026-10-24 «один день карусель, один день видео»: config alternate — one format a day per account."""
import datetime as dt
import sys
import types
import unittest
from unittest import mock

import network
from network import accounts, common, donor_feed, planner, registry
from network.tests.util import NetTest


class Alternate(NetTest):
    date = '2026-10-24'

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

    def alternate(self, on=True):
        common.write_json(common.CONFIG_FILE, {'alternate': on})
        common.reload()

    def donor(self, name, kind, date):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': kind})
        registry.set_donor(donor_id, status='picked', score=10, picked_for=date, topic=f'Тема {name}',
                           tools=[f'Tool-{name}'])
        return donor_id

    def day(self, n):
        return (dt.date.fromisoformat(self.date) + dt.timedelta(days=n)).isoformat()

    def test_off_by_default_both_formats(self):
        card = self.account()
        self.assertEqual(accounts.day_kinds(card, self.date), ['carousel', 'video'])

    def test_one_account_takes_turns(self):
        self.alternate()
        card = self.account()
        kinds = [accounts.day_kinds(card, self.day(n)) for n in range(4)]
        self.assertTrue(all(len(k) == 1 for k in kinds))
        self.assertNotEqual(kinds[0], kinds[1])
        self.assertEqual(kinds[0], kinds[2])
        self.assertEqual({k[0] for k in kinds}, {'carousel', 'video'})

    def test_neighbours_start_on_different_formats_and_new_card_keeps_turns(self):
        self.alternate()
        miss = self.account()
        two = self.account(id='two', nick='two')
        before = [accounts.day_kinds(miss, self.day(n)) for n in range(3)]
        self.assertNotEqual(accounts.day_kinds(miss, self.date), accounts.day_kinds(two, self.date))
        self.account(id='three', nick='three')
        self.assertEqual([accounts.day_kinds(miss, self.day(n)) for n in range(3)], before)

    def test_one_format_schedule_is_untouched(self):
        self.alternate()
        card = self.account(schedule={'video': '18:00'})
        self.assertEqual([accounts.day_kinds(card, self.day(n)) for n in range(2)], [['video'], ['video']])

    def test_planner_and_quota_follow_the_turn(self):
        self.alternate()
        self.account()
        self.account(id='two', nick='two')
        for n in range(2):
            self.donor(f'c{n}a', 'carousel', self.date)
            self.donor(f'v{n}a', 'video', self.date)
        quota, live = donor_feed.active_quota(date=self.date)
        self.assertEqual((quota, live), ({'carousel': 1, 'video': 1}, 2))
        self.assertEqual(donor_feed.active_quota()[0], {'carousel': 2, 'video': 2})
        rows = planner.plan(self.date)
        made = sorted((r['account'], r['kind']) for r in rows if r['state'] == 'planned')
        self.assertEqual(len(made), 2)
        self.assertEqual({a for a, _ in made}, {'miss', 'two'})
        self.assertEqual({k for _, k in made}, {'carousel', 'video'})
        self.assertFalse([r for r in rows if r['state'] == 'skipped'])

    def test_free_slots_frees_the_other_format(self):
        self.account()
        a = self.donor('ca', 'carousel', self.date)
        b = self.donor('vb', 'video', self.date)
        rows = planner.plan(self.date)
        self.assertEqual(sorted(r['state'] for r in rows), ['planned', 'planned'])
        self.alternate()
        today = accounts.day_kinds(accounts.get('miss'), self.date)
        out = donor_feed.free_slots(self.date)
        self.assertEqual(out['off_day'], 1)
        left = registry.releases(date=self.date)
        self.assertEqual([r['kind'] for r in left], today)
        off_kind = 'video' if today == ['carousel'] else 'carousel'
        freed = registry.get_donor(a if off_kind == 'carousel' else b)
        self.assertEqual(freed['status'], 'screened')
        self.assertIsNone(freed['used_by'])
        # switched back: the other format is planned again
        self.alternate(False)
        registry.set_donor(freed['id'], status='picked', picked_for=self.date)
        rows = planner.plan(self.date)
        self.assertEqual(sorted(r['state'] for r in rows), ['planned', 'planned'])

    def test_variant_of_a_later_base_is_not_picked_earlier(self):
        from network import donor_screen
        self.account()
        base = self.donor('vbase', 'video', self.day(2))
        planner.plan(self.day(2))
        registry.upsert_donor({'id': base + '#v2', 'url': 'https://youtu.be/vbase', 'kind': 'video'})
        registry.set_donor(base + '#v2', status='screened', card={'variant_of': base})
        twin = registry.get_donor(base + '#v2')
        # one account: the base is its own — the variant fits nobody on any day
        self.assertTrue(donor_screen._variant_useless(twin, self.day(3), None))
        self.account(id='two', nick='two')
        self.assertTrue(donor_screen._variant_useless(twin, self.date, None))
        self.assertTrue(donor_screen._variant_useless(twin, self.day(2), None))
        self.assertFalse(donor_screen._variant_useless(twin, self.day(3), None))
        self.assertFalse(donor_screen._variant_useless(registry.get_donor(base), self.date, None))
        # both accounts already have their video that day: nobody is waiting
        self.donor('vother', 'video', self.day(3))
        self.donor('vother2', 'video', self.day(3))
        self.donor('cother', 'carousel', self.day(3))
        self.donor('cother2', 'carousel', self.day(3))
        planner.plan(self.day(3))
        self.assertTrue(donor_screen._variant_useless(twin, self.day(3), None))

    def test_variants_off_one_donor_one_account(self):
        from network import donor_screen
        self.account()
        self.account(id='two', nick='two')
        base = self.donor('vstrong', 'video', self.date)
        registry.set_donor(base, card={'source': 'manual'})
        planner.plan(self.date)
        self.assertEqual(registry.get_donor(base)['status'], 'used')
        at = common.now()
        common.write_json(common.CONFIG_FILE, {'variants': False})
        common.reload()
        with registry.tx() as conn:
            self.assertEqual(donor_feed._variants(conn, at, common.config()), 0)
        self.assertIsNone(registry.get_donor(base + '#v2'))
        common.write_json(common.CONFIG_FILE, {})
        common.reload()
        with registry.tx() as conn:
            self.assertEqual(donor_feed._variants(conn, at, common.config()), 1)
        twin = registry.get_donor(base + '#v2')
        self.assertFalse(donor_screen._variant_useless(twin, self.day(1), None))
        common.write_json(common.CONFIG_FILE, {'variants': False})
        common.reload()
        self.assertTrue(donor_screen._variant_useless(twin, self.day(1), None))

    def test_started_release_is_never_dropped(self):
        self.account()
        self.donor('ca', 'carousel', self.date)
        self.donor('vb', 'video', self.date)
        planner.plan(self.date)
        for r in registry.releases(date=self.date):
            registry.set_release(r['id'], order_slug=f'net-{r["id"]}')
        self.alternate()
        self.assertEqual(donor_feed.free_slots(self.date)['off_day'], 0)
        self.assertEqual(len(registry.releases(date=self.date)), 2)


    def pause(self, kinds, alternate=True):
        common.write_json(common.CONFIG_FILE, {'alternate': alternate, 'paused': kinds})
        common.reload()

    def test_paused_carousel_videos_every_day_from_the_date(self):
        # owner 29.10: «пока подписчиков нет — рилсы каждый день, карусели потом»; the days before stay as they were
        card = self.account()
        self.alternate()
        before = [accounts.day_kinds(card, self.day(n)) for n in range(4)]
        self.pause({'carousel': self.day(2)})
        self.assertEqual([accounts.day_kinds(card, self.day(n)) for n in range(2)], before[:2])
        self.assertEqual([accounts.day_kinds(card, self.day(n)) for n in range(2, 6)], [['video']] * 4)
        self.assertEqual(accounts.kinds(card), ['video'])
        self.assertEqual(donor_feed.active_quota()[0], {'carousel': 0, 'video': 1})
        self.assertEqual(donor_feed.active_quota(date=self.day(3))[0], {'carousel': 0, 'video': 1})
        self.pause({'carousel': self.day(2)}, alternate=False)
        self.assertEqual(accounts.day_kinds(card, self.day(1)), ['carousel', 'video'])
        self.assertEqual(accounts.day_kinds(card, self.day(2)), ['video'])

    def test_pause_frees_planned_and_empty_carousel_slots_keeps_started(self):
        self.account()
        self.account(id='two', nick='two')
        later = self.day(1)
        for date in (self.date, later):
            for n in range(2):
                self.donor(f'c{n}{date[-2:]}', 'carousel', date)
                self.donor(f'v{n}{date[-2:]}', 'video', date)
            planner.plan(date)
        started = f'{self.date.replace("-", "")}-miss-carousel'
        registry.set_release(started, order_slug=f'net-{started}', state='ready')
        empty = f'{later.replace("-", "")}-two-carousel'
        registry.set_release(empty, state='skipped', donor_id=None, error=planner.SHORTAGE_ERROR)
        self.pause({'carousel': self.date}, alternate=False)
        out = donor_feed.free_slots(self.date)
        self.assertEqual(out['off_day'], 3)
        left = {(r['date'], r['account'], r['kind']): r['state'] for r in registry.releases()}
        self.assertEqual(left[(self.date, 'miss', 'carousel')], 'ready')
        self.assertEqual(sorted(k for k in left if k[2] == 'carousel'), [(self.date, 'miss', 'carousel')])
        self.assertEqual(sum(1 for k in left if k[2] == 'video'), 4)
        freed = registry.donors(kind='carousel', status='screened')
        self.assertEqual(len(freed), 2)
        self.assertTrue(all(d['used_by'] is None for d in freed))


if __name__ == '__main__':
    unittest.main()
