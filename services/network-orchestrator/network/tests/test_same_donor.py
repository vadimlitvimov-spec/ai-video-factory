"""Owner 2026-11-26 «1 донор на все аккаунты на одно время… надо на день 5 крутых донорских видео… с послезавтра»:
config same_donor_from — every account's video at one time takes one donor (the donor itself and its copies <id>#vN)."""
import unittest

from network import accounts, common, content_plan, donor_feed, donor_screen, planner, registry
from network.tests.util import NetTest


class SameDonor(NetTest):
    date = '2026-11-28'

    def setUp(self):
        super().setUp()
        self.account(schedule={'video': '18:00'})
        self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.account(id='three', nick='three', schedule={'video': '18:00'})
        common.write_json(common.CONFIG_FILE, {'video_times': {'2026-11-27': {'*': ['16:00', '20:00']},
                                                               '2026-11-28': {'*': ['09:00', '12:00']}},
                                               'same_donor_from': self.date})
        common.reload()

    def donor(self, name, date=None, score=10):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': 'video'})
        registry.set_donor(donor_id, status='picked', score=score, verdict='take', picked_for=date or self.date,
                           topic=f'Тема {name}', tools=[f'Tool-{name}'])
        return donor_id

    def by_time(self, rows):
        out = {}
        for r in rows:
            out.setdefault(common.msk(r['slot_at'])[-5:], {})[r['account']] = r
        return out

    def bases(self, rows):
        return {r['account']: donor_feed.base_of(r['donor_id']) for r in rows.values() if r['donor_id']}

    def test_switch_and_quota(self):
        self.assertFalse(accounts.same_donor('2026-11-27'))
        self.assertTrue(accounts.same_donor(self.date))
        self.assertTrue(accounts.same_donor('2026-12-03'))
        self.assertEqual(donor_feed.active_quota(date='2026-11-27')[0]['video'], 6)   # before: a donor per slot
        self.assertEqual(donor_feed.active_quota(date=self.date)[0]['video'], 2)      # a donor per time
        self.assertEqual(donor_feed.active_quota(date=self.date, slots=True)[0]['video'], 6)
        common.write_json(common.CONFIG_FILE, {'video_times': {'2026-11-28': {'*': ['09:00', '12:00']}}})
        common.reload()
        self.assertFalse(accounts.same_donor(self.date))   # no key: as before
        self.assertEqual(donor_feed.active_quota(date=self.date)[0]['video'], 6)

    def test_one_donor_a_time_on_every_account(self):
        a, b, c = self.donor('a', score=30), self.donor('b', score=20), self.donor('c', score=10)
        times = self.by_time(planner.plan(self.date))
        self.assertEqual(sorted(times), ['09:00', '12:00'])
        self.assertEqual(self.bases(times['09:00']), {'miss': a, 'two': a, 'three': a})
        self.assertEqual(self.bases(times['12:00']), {'miss': b, 'two': b, 'three': b})
        for hhmm, base in (('09:00', a), ('12:00', b)):
            ids = sorted(r['donor_id'] for r in times[hhmm].values())
            self.assertEqual(ids, [base, f'{base}#v2', f'{base}#v3'])
            self.assertTrue(all(r['state'] == 'planned' for r in times[hhmm].values()))
        copy = registry.get_donor(f'{a}#v2')
        self.assertEqual(copy['card']['variant_of'], a)
        self.assertEqual((copy['status'], copy['url'], copy['topic'], copy['tools']),
                         ('used', 'https://youtu.be/a', 'Тема a', ['Tool-a']))
        self.assertIn(copy['used_by'], {r['id'] for r in times['09:00'].values()})
        self.assertEqual(registry.get_donor(c)['status'], 'picked')   # two times — two donors
        # the brief of a copy asks for another hook
        from network import topics
        self.assertIn('## Вариант донора', topics._variant_lines(copy))
        # planning again changes nothing
        planner.plan(self.date)
        self.assertEqual(donor_feed.copy_ids(a), [f'{a}#v2', f'{a}#v3'])
        # the day's pick counts a time's donor once, its copies never go into the pool
        with registry.tx() as conn:
            choices, _ = donor_screen._day_choices(self.date, conn)
            self.assertEqual(sorted(choices['picked']['video']), [a, b, c])
            self.assertTrue(donor_screen._variant_useless(copy, self.date, conn))

    def test_days_before_keep_a_donor_per_slot(self):
        ids = [self.donor(f'v{n}', date='2026-11-27', score=20 - n) for n in range(4)]
        rows = planner.plan('2026-11-27')
        used = [r['donor_id'] for r in rows if r['donor_id']]
        self.assertEqual(sorted(used), sorted(ids))
        self.assertFalse([i for i in used if '#v' in i])

    def test_short_counts_only_times_without_donor(self):
        a = self.donor('a', score=30)
        rows = planner.plan(self.date)
        self.assertEqual(donor_feed._short(rows, 'video', self.date), 1)   # 12:00 has no donor
        self.assertEqual(self.bases(self.by_time(rows)['09:00']), {'miss': a, 'two': a, 'three': a})
        self.assertEqual(sum(1 for r in rows if donor_feed._empty(r)), 3)

    def test_owner_takes_one_off_its_slot_stays_empty_all_off_next_donor(self):
        a, b, c = self.donor('a', score=30), self.donor('b', score=20), self.donor('c', score=10)
        times = self.by_time(planner.plan(self.date))
        two = times['09:00']['two']
        with registry.tx() as conn:
            content_plan.reopen(two, content_plan.REMOVED_NOTE, conn=conn)
        times = self.by_time(planner.plan(self.date))
        self.assertEqual(times['09:00']['two']['state'], 'skipped')
        self.assertEqual(self.bases(times['09:00']), {'miss': a, 'three': a})
        for account in ('miss', 'three'):
            with registry.tx() as conn:
                content_plan.reopen(times['09:00'][account], content_plan.REMOVED_NOTE, conn=conn)
        times = self.by_time(planner.plan(self.date))
        self.assertEqual(self.bases(times['09:00']), {'miss': c, 'two': c, 'three': c})
        self.assertEqual(self.bases(times['12:00']), {'miss': b, 'two': b, 'three': b})

    def test_failed_order_takes_a_new_copy(self):
        a = self.donor('a', score=30)
        times = self.by_time(planner.plan(self.date))
        three = times['09:00']['three']
        with registry.tx() as conn:
            content_plan.reopen(three, 'заказ упал', donor_status='failed', conn=conn)
        times = self.by_time(planner.plan(self.date))
        self.assertEqual(times['09:00']['three']['state'], 'planned')
        self.assertEqual(donor_feed.base_of(times['09:00']['three']['donor_id']), a)
        self.assertNotEqual(times['09:00']['three']['donor_id'], three['donor_id'])

    def test_deleted_donor_gives_no_more_copies(self):
        a = self.donor('a', score=30)
        times = self.by_time(planner.plan(self.date))
        registry.set_release(times['09:00']['miss']['id'], state='ready')   # made before the owner deleted it
        with registry.tx() as conn:
            content_plan.reopen(registry.get_release(times['09:00']['two']['id']), 'заказ упал', donor_status=None,
                                conn=conn)
        registry.set_donor(a, status='rejected', note='удалён из базы владельцем')
        times = self.by_time(planner.plan(self.date))
        self.assertEqual(times['09:00']['two']['state'], 'skipped')


if __name__ == '__main__':
    unittest.main()
