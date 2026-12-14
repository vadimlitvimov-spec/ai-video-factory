"""Owner 2026-11-20 «оставим Алису, Нику и Лизу… с таймингами в 16 18 и 20», «на пятницу два ролика… в 17 и в 20»:
config video_times — several videos an account a day; the day's later slots are <id>-2, <id>-3."""
import sys
import types
import unittest
from unittest import mock

import network
from network import accounts, common, content_plan, donor_feed, planner, registry
from network.tests.util import NetTest


class VideoTimes(NetTest):
    date = '2026-11-21'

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

    def times(self, table):
        common.write_json(common.CONFIG_FILE, {'video_times': table})
        common.reload()

    def donor(self, name, date=None, score=10):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': 'video'})
        registry.set_donor(donor_id, status='picked', score=score, picked_for=date or self.date, topic=f'Тема {name}',
                           tools=[f'Tool-{name}'])
        return donor_id

    def test_ids_and_index(self):
        self.assertEqual(common.release_id('2026-11-21', 'miss', 'video'), '20261121-miss-video')
        self.assertEqual(common.release_id('2026-11-21', 'miss', 'video', 2), '20261121-miss-video-3')
        self.assertEqual(common.slot_index('20261121-miss-video'), 0)
        self.assertEqual(common.slot_index('20261121-miss-video-3'), 2)
        self.assertEqual(common.slot_index('20261121-creator-alpha-video-2'), 1)
        for rid in ('20261121-miss-video', '20261121-miss-video-2', '20261121-creator-alpha-video-3'):
            self.assertTrue(content_plan.RELEASE.fullmatch(rid), rid)
        self.assertFalse(content_plan.RELEASE.fullmatch('20261121-miss-video-1'))

    def test_times_follow_the_table(self):
        card = self.account(schedule={'video': '18:00'})
        two = self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.assertEqual(accounts.times(card, 'video', self.date), ['18:00'])   # no key: the card
        self.times({'2026-11-20': {'*': ['20:00', '17:00']},
                    '2026-11-21': {'miss': ['16:00', '18:00', '20:00'], '*': []}})
        self.assertEqual(accounts.times(card, 'video', '2026-11-19'), ['18:00'])   # before the first date
        self.assertEqual(accounts.times(card, 'video', '2026-11-20'), ['17:00', '20:00'])
        self.assertEqual(accounts.times(two, 'video', '2026-11-20'), ['17:00', '20:00'])
        self.assertEqual(accounts.times(card, 'video', '2026-11-25'), ['16:00', '18:00', '20:00'])
        self.assertEqual(accounts.times(two, 'video', '2026-11-25'), [])
        self.assertEqual(accounts.day_kinds(two, '2026-11-25'), [])
        self.assertEqual(accounts.day_kinds(card, '2026-11-25'), ['video'])
        self.assertEqual([rid for _, _, rid in accounts.slots(card, 'video', '2026-11-25')],
                         ['20261125-miss-video', '20261125-miss-video-2', '20261125-miss-video-3'])
        # an entry without the account and without "*" keeps the card
        self.times({'2026-11-21': {'two': ['10:00']}})
        self.assertEqual(accounts.times(card, 'video', self.date), ['18:00'])
        self.assertEqual(accounts.times(two, 'video', self.date), ['10:00'])
        # carousels are not touched
        both = self.account(id='three', nick='three')
        self.assertEqual(accounts.times(both, 'carousel', self.date), ['12:00'])

    def test_planner_makes_a_slot_per_time_round_by_round(self):
        self.account(schedule={'video': '18:00'})
        self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.account(id='off', nick='off', schedule={'video': '18:00'})
        self.times({'2026-11-21': {'*': ['16:00', '18:00', '20:00'], 'off': []}})
        quota, live = donor_feed.active_quota(date=self.date)
        self.assertEqual(quota['video'], 6)
        for n in range(4):
            self.donor(f'v{n}', score=20 - n)
        rows = {r['id']: r for r in planner.plan(self.date)}
        planned = sorted(rid for rid, r in rows.items() if r['state'] == 'planned')
        # the first round (both accounts' 16:00) and the second (18:00) take the four donors
        self.assertEqual(planned, ['20261121-miss-video', '20261121-miss-video-2',
                                   '20261121-two-video', '20261121-two-video-2'])
        self.assertEqual({rows[rid]['account'] for rid in planned}, {'miss', 'two'})
        skipped = sorted(rid for rid, r in rows.items() if r['state'] == 'skipped')
        self.assertEqual(skipped, ['20261121-miss-video-3', '20261121-two-video-3'])
        self.assertFalse([r for r in rows.values() if r['account'] == 'off'])
        self.assertEqual(common.msk(rows['20261121-miss-video']['slot_at']), '21.11 16:00')
        self.assertEqual(common.msk(rows['20261121-miss-video-2']['slot_at']), '21.11 18:00')
        self.assertEqual(common.msk(rows['20261121-two-video-3']['slot_at']), '21.11 20:00')
        # each conflict check names its own slot
        self.assertTrue(all(c.kwargs.get('release_id') for c in self.topics.conflicts.call_args_list))
        # a later donor fills the empty 20:00 slots
        self.donor('late1')
        self.donor('late2')
        rows = {r['id']: r for r in planner.plan(self.date)}
        self.assertEqual(rows['20261121-miss-video-3']['state'], 'planned')
        self.assertEqual(rows['20261121-two-video-3']['state'], 'planned')

    def test_planned_slot_follows_a_new_hour_a_ready_one_stays(self):
        self.account(schedule={'video': '18:00'})
        self.donor('a')
        rows = planner.plan(self.date)
        self.assertEqual(common.msk(rows[0]['slot_at']), '21.11 18:00')
        self.times({'2026-11-21': {'*': ['16:00', '20:00']}})
        rows = {r['id']: r for r in planner.plan(self.date)}
        self.assertEqual(common.msk(rows['20261121-miss-video']['slot_at']), '21.11 16:00')
        registry.set_release('20261121-miss-video', state='ready')
        self.times({'2026-11-21': {'*': ['15:00', '20:00']}})
        rows = {r['id']: r for r in planner.plan(self.date)}
        self.assertEqual(common.msk(rows['20261121-miss-video']['slot_at']), '21.11 16:00')

    def test_free_slots_takes_off_a_dropped_account_and_slot(self):
        self.account(schedule={'video': '18:00'})
        self.account(id='two', nick='two', schedule={'video': '18:00'})
        self.times({'2026-11-21': {'*': ['16:00', '20:00']}})
        donors = [self.donor(f'v{n}') for n in range(4)]
        planner.plan(self.date)
        self.assertEqual(len([r for r in registry.releases(date=self.date) if r['state'] == 'planned']), 4)
        self.times({'2026-11-21': {'miss': ['16:00'], '*': []}})
        out = donor_feed.free_slots(self.date)
        self.assertEqual(out['off_day'], 3)
        self.assertEqual([r['id'] for r in registry.releases(date=self.date)], ['20261121-miss-video'])
        kept = registry.get_release('20261121-miss-video')['donor_id']
        for donor_id in donors:
            donor = registry.get_donor(donor_id)
            self.assertEqual(donor['status'], 'used' if donor_id == kept else 'screened', donor_id)


class VideoTimesTopics(NetTest):
    """The real topics module: the account's other videos of the day count as a repeat, the slot itself does not."""
    date = '2026-11-21'

    def test_other_slot_of_the_day_is_a_repeat(self):
        from network import topics
        self.account(schedule={'video': '18:00'})
        registry.add_release({'id': '20261121-miss-video', 'date': self.date, 'account': 'miss', 'kind': 'video',
                              'slot_at': '2026-11-21T13:00:00+00:00', 'start_at': '2026-11-20T13:00:00+00:00',
                              'state': 'planned', 'donor_id': 'yt:x',
                              'topic': 'Скилл Remotion для монтажа', 'tools': ['Remotion'], 'order_mode': 'own-broll'})
        args = ('miss', self.date, 'video', 'Монтаж роликов в Remotion', ['Remotion'])
        self.assertEqual(topics.conflicts(*args), [])   # old call: the day's video is «the slot itself»
        self.assertTrue(topics.conflicts(*args, release_id='20261121-miss-video-2'))
        self.assertEqual(topics.conflicts(*args, release_id='20261121-miss-video'), [])


if __name__ == '__main__':
    unittest.main()
