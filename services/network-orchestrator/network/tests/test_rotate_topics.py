"""Owner 2026-11-28 «ранжировку… в 9 утра на алисе тема 1 артем тема 2 лиза тема 3, потом в 12 часов алиса тема 3
артем тема 1 лиза тема 2 и тд»: config rotate_topics_from — on a day of one donor a time the day's donors go round the
accounts (config rotate_order) time by time."""
import unittest

from network import accounts, common, content_plan, donor_feed, planner, registry
from network.tests.util import NetTest


class RotateTopics(NetTest):
    date = '2026-11-29'

    def setUp(self):
        super().setUp()
        self.account(schedule={'video': '18:00'})
        self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.account(id='three', nick='three', schedule={'video': '18:00'})
        self.config(['09:00', '12:00', '15:00'])

    def config(self, times, rotate=True):
        conf = {'video_times': {'2026-11-28': {'*': times}}, 'same_donor_from': '2026-11-27'}
        if rotate:
            conf.update(rotate_topics_from=self.date, rotate_order=['miss', 'two', 'three'])
        common.write_json(common.CONFIG_FILE, conf)
        common.reload()

    def donor(self, name, score=10):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': 'video'})
        registry.set_donor(donor_id, status='picked', score=score, verdict='take', picked_for=self.date,
                           topic=f'Тема {name}', tools=[f'Tool-{name}'])
        return donor_id

    def grid(self, rows):
        """{'HH:MM': {account: base or None}}"""
        out = {}
        for r in rows:
            if r['kind'] == 'video':
                base = donor_feed.base_of(r['donor_id']) if r['donor_id'] else None
                out.setdefault(common.msk(r['slot_at'])[-5:], {})[r['account']] = base
        return out

    def assert_no_repeats(self, grid):
        for hhmm, row in grid.items():
            held = [b for b in row.values() if b]
            self.assertEqual(len(held), len(set(held)), f'{hhmm}: one donor twice at one time')
        for account in ('miss', 'two', 'three'):
            held = [row.get(account) for row in grid.values() if row.get(account)]
            self.assertEqual(len(held), len(set(held)), f'{account}: one donor twice a day')

    def test_switch_and_quota(self):
        self.assertFalse(accounts.rotate_topics('2026-11-28'))
        self.assertTrue(accounts.rotate_topics(self.date))
        self.assertEqual(donor_feed.active_quota(date=self.date)[0]['video'], 3)
        self.config(['09:00', '12:00'])
        self.assertEqual(donor_feed.active_quota(date=self.date)[0]['video'], 3)   # three accounts — three donors
        self.config(['09:00', '12:00'], rotate=False)
        self.assertFalse(accounts.rotate_topics(self.date))
        self.assertEqual(donor_feed.active_quota(date=self.date)[0]['video'], 2)   # one donor a time, as before

    def test_owner_example(self):
        a, b, c = self.donor('a', 30), self.donor('b', 20), self.donor('c', 10)
        rows = planner.plan(self.date)
        grid = self.grid(rows)
        self.assertEqual(grid['09:00'], {'miss': a, 'two': b, 'three': c})
        self.assertEqual(grid['12:00'], {'miss': c, 'two': a, 'three': b})
        self.assertEqual(grid['15:00'], {'miss': b, 'two': c, 'three': a})
        self.assertTrue(all(r['state'] == 'planned' for r in rows if r['kind'] == 'video'))
        for base in (a, b, c):   # the donor itself once, copies for the others
            self.assertEqual(donor_feed.copy_ids(base), [f'{base}#v2', f'{base}#v3'])
        self.assertEqual(donor_feed._short(rows, 'video', self.date), 0)
        planner.plan(self.date)   # planning again changes nothing
        self.assertEqual(self.grid(registry.releases(date=self.date)), grid)
        self.assertEqual(donor_feed.copy_ids(a), [f'{a}#v2', f'{a}#v3'])

    def test_short_day_fills_later_without_moving_anything(self):
        a, b = self.donor('a', 30), self.donor('b', 20)
        rows = planner.plan(self.date)
        grid = self.grid(rows)
        self.assertEqual(grid['09:00'], {'miss': a, 'two': b, 'three': None})
        self.assertEqual(grid['12:00'], {'miss': None, 'two': a, 'three': b})
        self.assertEqual(grid['15:00'], {'miss': b, 'two': None, 'three': a})
        self.assertEqual(donor_feed._short(rows, 'video', self.date), 1)
        c = self.donor('c', 50)   # a stronger donor later takes the empty position only
        grid = self.grid(planner.plan(self.date))
        self.assertEqual(grid['09:00'], {'miss': a, 'two': b, 'three': c})
        self.assertEqual(grid['12:00'], {'miss': c, 'two': a, 'three': b})
        self.assertEqual(grid['15:00'], {'miss': b, 'two': c, 'three': a})

    def test_owner_takes_one_off_its_slot_stays_empty_all_off_next_donor(self):
        a, b, c, d = (self.donor(n, s) for n, s in (('a', 30), ('b', 20), ('c', 10), ('d', 5)))
        planner.plan(self.date)
        rel = {(r['account'], common.msk(r['slot_at'])[-5:]): r for r in registry.releases(date=self.date)}
        with registry.tx() as conn:
            content_plan.reopen(rel[('two', '12:00')], content_plan.REMOVED_NOTE, conn=conn)
        grid = self.grid(planner.plan(self.date))
        self.assertIsNone(grid['12:00']['two'])
        self.assertEqual((grid['09:00']['miss'], grid['15:00']['three']), (a, a))
        for key in (('miss', '09:00'), ('three', '15:00')):
            with registry.tx() as conn:
                content_plan.reopen(registry.get_release(rel[key]['id']), content_plan.REMOVED_NOTE, conn=conn)
        grid = self.grid(planner.plan(self.date))
        self.assertEqual(grid['09:00'], {'miss': d, 'two': b, 'three': c})
        self.assertEqual(grid['12:00'], {'miss': c, 'two': d, 'three': b})
        self.assertEqual(grid['15:00'], {'miss': b, 'two': c, 'three': d})

    def test_failed_order_takes_a_new_copy_of_its_position(self):
        a, b, c = self.donor('a', 30), self.donor('b', 20), self.donor('c', 10)
        planner.plan(self.date)
        rel = {(r['account'], common.msk(r['slot_at'])[-5:]): r for r in registry.releases(date=self.date)}
        old = rel[('three', '15:00')]
        with registry.tx() as conn:
            content_plan.reopen(old, 'заказ упал', donor_status='failed', conn=conn)
        new = registry.get_release(old['id'])
        self.assertEqual(new['state'], 'skipped')
        planner.plan(self.date)
        new = registry.get_release(old['id'])
        self.assertEqual((new['state'], donor_feed.base_of(new['donor_id'])), ('planned', a))
        self.assertNotEqual(new['donor_id'], old['donor_id'])

    def test_more_times_than_accounts(self):
        self.config(['09:00', '12:00', '15:00', '18:00'])
        ids = [self.donor(n, 40 - k) for k, n in enumerate('abcd')]
        grid = self.grid(planner.plan(self.date))
        self.assert_no_repeats(grid)
        self.assertEqual([grid[t]['miss'] for t in sorted(grid)], [ids[0], ids[3], ids[2], ids[1]])
        self.assertTrue(all(b for row in grid.values() for b in row.values()))

    def test_day_planned_one_donor_a_time_gets_no_repeats(self):
        a, b, c, d = (self.donor(n, s) for n, s in (('a', 30), ('b', 20), ('c', 10), ('d', 5)))
        self.config(['09:00', '12:00', '15:00'], rotate=False)
        planner.plan(self.date)
        self.config(['09:00', '12:00', '15:00'])
        rel = {(r['account'], common.msk(r['slot_at'])[-5:]): r for r in registry.releases(date=self.date)}
        with registry.tx() as conn:
            content_plan.reopen(rel[('two', '12:00')], 'заказ упал', donor_status='failed', conn=conn)
        grid = self.grid(planner.plan(self.date))
        held = [row['two'] for row in grid.values() if row.get('two')]
        self.assertEqual(len(held), len(set(held)))   # never the account's own donor of another time


    # owner 01.12 «почему когда я переставил донора с прошлого дня он не ушел из контент плана?»
    def test_moved_post_leaves_its_slot_empty(self):
        from unittest import mock
        a, b, c = self.donor('a', 30), self.donor('b', 20), self.donor('c', 10)
        planner.plan(self.date)
        rel = {(r['account'], common.msk(r['slot_at'])[-5:]): r for r in registry.releases(date=self.date)}
        old = rel[('two', '15:00')]   # holds a copy of c
        later = '2026-11-30'
        target = common.release_id(later, 'two', 'video', 0)
        registry.add_release({'id': target, 'date': later, 'account': 'two', 'kind': 'video',
                              'slot_at': common.iso(common.at_msk(later, '09:00')), 'start_at': common.iso(),
                              'order_mode': 'own-broll', 'donor_id': None, 'state': 'skipped',
                              'error': 'владелец: пусто'})
        with mock.patch.object(content_plan, '_mode', return_value=True):
            content_plan.swap(old['id'], old['donor_id'], target, None)
            self.assertEqual(content_plan.apply()['swapped'], 1)
        moved = registry.get_release(target)
        self.assertEqual((moved['state'], moved['donor_id']), ('planned', old['donor_id']))
        copies = donor_feed.copy_ids(c)
        grid = self.grid(planner.plan(self.date))
        self.assertIsNone(grid['15:00']['two'])   # not the same topic again
        left = registry.get_release(old['id'])
        self.assertEqual((left['state'], left['donor_id'], left['error']), ('skipped', None, content_plan.MOVED_NOTE))
        self.assertEqual(donor_feed.copy_ids(c), copies)   # no new copy made
        self.assertEqual((grid['09:00']['three'], grid['12:00']['miss']), (c, c))   # the others keep their posts


if __name__ == '__main__':
    unittest.main()
