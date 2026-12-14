"""Owner 2026-12-02 «мы остановили пока что производство и я просил сделать так чтобы доноры которые не были использованы
переставлялись на следующие»: content_plan.carry_over — a video post still planned when its slot comes hands its donor on
to the account's next empty slot."""
import datetime as dt
import unittest
from unittest import mock

from network import common, content_plan, donor_feed, planner, registry
from network.tests.util import NetTest


class CarryOver(NetTest):
    date = '2026-11-29'
    next_day = '2026-11-30'

    def setUp(self):
        super().setUp()
        self.account(schedule={'video': '18:00'})
        self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.account(id='three', nick='three', schedule={'video': '18:00'})
        common.write_json(common.CONFIG_FILE, {
            'video_times': {'2026-11-28': {'*': ['09:00', '12:00', '15:00']}}, 'same_donor_from': '2026-11-27',
            'rotate_topics_from': self.date, 'rotate_order': ['miss', 'two', 'three']})
        common.reload()
        self.a, self.b, self.c = (self.donor(n, s) for n, s in (('a', 30), ('b', 20), ('c', 10)))
        planner.plan(self.date)
        planner.plan(self.next_day)   # no donors that day: every slot empty («Нет подходящего донора»)
        self.patcher = mock.patch.object(content_plan, '_mode', return_value=True)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        super().tearDown()

    def donor(self, name, score):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': 'video'})
        registry.set_donor(donor_id, status='picked', score=score, verdict='take', picked_for=self.date,
                           topic=f'Тема {name}', tools=[f'Tool-{name}'])
        return donor_id

    def rel(self, date, account, hhmm):
        return next(r for r in registry.releases(date=date, account=account)
                    if common.msk(r['slot_at'])[-5:] == hhmm)

    def at(self, date, hhmm):
        """A minute after the slot."""
        return common.at_msk(date, hhmm) + dt.timedelta(minutes=1)

    def grid(self, date):
        out = {}
        for r in registry.releases(date=date, kind='video'):
            out.setdefault(common.msk(r['slot_at'])[-5:], {})[r['account']] = (
                donor_feed.base_of(r['donor_id']) if r['donor_id'] else None)
        return out

    def test_passed_posts_move_to_the_next_empty_slots(self):
        before = {(r['account'], common.msk(r['slot_at'])[-5:]): r['donor_id'] for r in registry.releases(date=self.date)}
        copies = {d: donor_feed.copy_ids(d) for d in (self.a, self.b, self.c)}
        moved = content_plan.carry_over(self.at(self.date, '12:00'))
        self.assertEqual(len(moved), 6)   # 09:00 and 12:00 of three accounts; 15:00 has not come yet
        for account in ('miss', 'two', 'three'):
            for old, new in (('09:00', '09:00'), ('12:00', '12:00')):
                left = self.rel(self.date, account, old)
                self.assertEqual((left['state'], left['donor_id']), ('skipped', None))
                self.assertIn('донор перенесён на 30.11', left['error'])
                took = self.rel(self.next_day, account, new)
                self.assertEqual((took['state'], took['donor_id']), ('planned', before[(account, old)]))
            stays = self.rel(self.date, account, '15:00')
            self.assertEqual((stays['state'], stays['donor_id']), ('planned', before[(account, '15:00')]))
        self.assertEqual({d: donor_feed.copy_ids(d) for d in copies}, copies)   # the same donors, no new copies
        # the planner keeps the carried donors where they are and spreads them to no one
        planner.plan(self.next_day)
        grid = self.grid(self.next_day)
        self.assertEqual(grid['15:00'], {'miss': None, 'two': None, 'three': None})
        self.assertEqual({d: donor_feed.copy_ids(d) for d in copies}, copies)
        self.assertEqual(content_plan.carry_over(self.at(self.date, '12:00')), [])   # once

    def test_not_twice_for_the_account_nor_two_accounts_at_one_time(self):
        clash = self.rel(self.next_day, 'two', '09:00')   # another account already has miss's 09:00 donor at 09:00
        registry.set_release(clash['id'], state='planned', donor_id=self.a, error=None)
        moved = dict(content_plan.carry_over(self.at(self.date, '09:00')))
        self.assertEqual(moved[self.rel(self.date, 'miss', '09:00')['id']],
                         self.rel(self.next_day, 'miss', '12:00')['id'])

    def test_a_skipped_day_is_not_taken_and_nothing_ahead_keeps_the_post(self):
        for hhmm in ('09:00', '12:00', '15:00'):
            registry.set_release(self.rel(self.next_day, 'miss', hhmm)['id'],
                                 error='владелец 30.11: день пропущен')
        moved = content_plan.carry_over(self.at(self.date, '09:00'))
        self.assertNotIn(self.rel(self.date, 'miss', '09:00')['id'], dict(moved))
        stays = self.rel(self.date, 'miss', '09:00')
        self.assertEqual((stays['state'], stays['donor_id']), ('planned', self.a))
        self.assertTrue(any(e['kind'] == 'plan_carry_stuck' for e in registry.events()))

    def test_not_before_the_slot_and_not_a_failed_order(self):
        early = common.at_msk(self.date, '08:59')
        self.assertEqual(content_plan.carry_over(early), [])
        failed = self.rel(self.date, 'two', '09:00')
        registry.set_release(failed['id'], state='failed', error='сбой')
        moved = dict(content_plan.carry_over(self.at(self.date, '09:00')))
        self.assertNotIn(failed['id'], moved)
        self.assertEqual(registry.get_release(failed['id'])['state'], 'failed')

    # owner 05.12 «почему у нас тут пусто? хотя на следующие дни доноры расставлены»
    def next_donors(self):
        out = []
        for name, score in (('d', 30), ('e', 20), ('f', 10)):
            donor_id = f'yt:{name}'
            registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': 'video'})
            registry.set_donor(donor_id, status='picked', score=score, verdict='take', picked_for=self.next_day,
                               topic=f'Тема {name}', tools=[f'Tool-{name}'])
            out.append(donor_id)
        return out

    def test_carried_posts_do_not_fill_the_days_donors(self):
        from network import donor_screen
        content_plan.carry_over(self.at(self.date, '12:00'))   # six carried posts on 30.11 (bases a, b, c)
        with registry.tx() as conn:
            choices, selected = donor_screen._day_choices(self.next_day, conn)
        self.assertEqual((choices['picked']['video'], selected), ([], []))   # 30.11 still wants its three donors
        d, e, f = self.next_donors()
        with registry.tx() as conn:
            choices, _ = donor_screen._day_choices(self.next_day, conn)
        self.assertEqual(sorted(choices['picked']['video']), sorted([d, e, f]))

    def test_dragging_a_carried_post_away_frees_its_slot_for_the_days_donor(self):
        content_plan.carry_over(self.at(self.date, '12:00'))
        d, e, f = self.next_donors()
        planner.plan(self.next_day)
        self.assertEqual(self.grid(self.next_day)['15:00'], {'miss': e, 'two': f, 'three': d})
        old = self.rel(self.next_day, 'miss', '09:00')   # miss's carried post of 29.11 09:00 (a)
        self.assertEqual(old['donor_id'], self.a)
        later = '2026-12-01'
        target = common.release_id(later, 'miss', 'video', 0)
        registry.add_release({'id': target, 'date': later, 'account': 'miss', 'kind': 'video',
                              'slot_at': common.iso(common.at_msk(later, '09:00')), 'start_at': common.iso(),
                              'order_mode': 'own-broll', 'donor_id': None, 'state': 'skipped',
                              'error': 'владелец: пусто'})
        content_plan.swap(old['id'], old['donor_id'], target, None)
        self.assertEqual(content_plan.apply()['swapped'], 1)
        self.assertEqual(registry.get_release(target)['donor_id'], self.a)
        left = registry.get_release(old['id'])
        self.assertEqual((left['state'], left['donor_id'], left['error']), ('skipped', None, planner.SHORTAGE_ERROR))
        self.assertTrue(any('на старое место возьму следующего' in e['message'] for e in registry.events()
                            if e['kind'] == 'plan_swapped'))
        planner.plan(self.next_day)
        grid = self.grid(self.next_day)
        self.assertEqual(grid['09:00']['miss'], d)   # its position's donor (a copy of d)
        for hhmm, row in grid.items():
            held = [b for b in row.values() if b]
            self.assertEqual(len(held), len(set(held)), f'{hhmm}: one donor twice at one time')
        for account in ('miss', 'two', 'three'):
            held = [row[account] for row in grid.values() if row.get(account)]
            self.assertEqual(len(held), len(set(held)), f'{account}: one donor twice a day')


if __name__ == '__main__':
    unittest.main()
