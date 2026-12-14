"""Planner tests: donor allocation, UTC timing, recovery and rollback, without network or real topics."""
import contextlib
import datetime as dt
import io
import json
import sys
import types
import unittest
from unittest import mock

import network
from network import common, planner, registry
from network.tests.util import NetTest


class Planner(NetTest):
    date = '2026-10-13'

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

    def donor(self, name, kind='carousel', score=10, status='picked', date=None, topic=None, tools=None):
        donor_id = f'yt:{name}'
        registry.upsert_donor({'id': donor_id, 'url': f'https://youtu.be/{name}', 'kind': kind})
        registry.set_donor(
            donor_id, status=status, score=score, picked_for=date or self.date,
            topic=topic or f'Тема {name}', tools=tools if tools is not None else [f'Tool-{name}'],
        )
        return donor_id

    def release(self, name, account='miss', kind='carousel', date=None, **fields):
        date = date or self.date
        slot_at = common.at_msk(date, '12:00' if kind == 'carousel' else '18:00')
        registry.add_release({
            'id': name, 'date': date, 'account': account, 'kind': kind,
            'slot_at': common.iso(slot_at), 'start_at': common.iso(slot_at), **fields,
        })
        return registry.get_release(name)

    def test_one_account_utc_modes_and_disconnected_platforms(self):
        self.account()
        carousel = self.donor('carousel', topic='Автоматизация', tools=['n8n', 'Claude'])
        video = self.donor('video', kind='video', topic='Монтаж', tools=['CapCut'])
        rows = planner.plan(self.date)
        self.assertEqual([r['id'] for r in rows], ['20261013-miss-carousel', '20261013-miss-video'])
        self.assertEqual([r['state'] for r in rows], ['planned', 'planned'])
        self.assertEqual([r['order_mode'] for r in rows], ['carousel', 'own-broll'])
        self.assertEqual([r['slot_at'] for r in rows], [
            '2026-10-13T09:00:00+00:00', '2026-10-13T15:00:00+00:00',
        ])
        self.assertEqual([r['start_at'] for r in rows], [
            '2026-10-13T06:00:00+00:00', '2026-10-13T08:00:00+00:00',
        ])
        self.assertEqual([r['donor_id'] for r in rows], [carousel, video])
        self.assertEqual([r['topic'] for r in rows], ['Автоматизация', 'Монтаж'])
        self.assertEqual([r['tools'] for r in rows], [['n8n', 'Claude'], ['CapCut']])
        for row in rows:
            donor = registry.get_donor(row['donor_id'])
            self.assertEqual((donor['status'], donor['used_by']), ('used', row['id']))
        self.assertEqual(registry.publications(), [])

    def order(self, ids, kind, date=None):
        """The planner's turn (owner 23.10): the card order shifted by the date, the video by one more."""
        shift = (dt.date.fromisoformat(date or self.date).toordinal() + common.KINDS.index(kind)) % len(ids)
        return list(ids[shift:]) + list(ids[:shift])

    def test_three_accounts_take_turns_at_the_best_donor(self):
        ids = ('third', 'first', 'second')
        cards = [self.account(id=account) for account in ids]
        for kind in common.KINDS:
            for number in (1, 3, 2):
                self.donor(f'{kind}{number}', kind=kind, score=number * 10)

        observed = []

        def conflicts(account, date, kind, topic, tools, conn=None, release_id=None):
            self.assertIsNotNone(conn)
            self.assertTrue(conn.in_transaction)
            observed.append((kind, account))
            if kind == 'video':
                self.assertEqual(len(registry.releases(date=date, kind='carousel', conn=conn)), 3)
            return []

        self.topics.conflicts.side_effect = conflicts
        rows = planner.plan(self.date, accounts=cards)
        self.assertEqual(len(rows), 6)
        allocated = {(r['account'], r['kind']): r['donor_id'] for r in rows}
        for kind in common.KINDS:
            for account, number in zip(self.order(ids, kind), (3, 2, 1)):
                self.assertEqual(allocated[account, kind], f'yt:{kind}{number}')
        self.assertEqual(observed, [(kind, account) for kind in common.KINDS for account in self.order(ids, kind)])
        self.assertEqual(len({r['donor_id'] for r in rows}), 6)
        # the carousel's and the video's best donors go to different accounts
        self.assertNotEqual(self.order(ids, 'carousel')[0], self.order(ids, 'video')[0])

    def test_two_accounts_alternate_the_best_donor_day_by_day(self):
        cards = [self.account(id=account, schedule={'carousel': '12:00'}) for account in ('first', 'second')]
        leaders = []
        for date in ('2026-10-13', '2026-10-14'):
            self.donor(f'best-{date}', score=20, date=date)
            self.donor(f'next-{date}', score=10, date=date)
            rows = planner.plan(date, accounts=cards)
            leaders.append(next(r['account'] for r in rows if r['donor_id'] == f'yt:best-{date}'))
        self.assertEqual(len(set(leaders)), 2)

    def test_variant_goes_to_another_account_on_a_later_day(self):
        cards = [self.account(id=account, schedule={'carousel': '12:00'}) for account in ('first', 'second')]
        base = self.donor('strong', score=12, status='used', date='2026-10-12')
        self.release('20261012-first-carousel', account='first', date='2026-10-12', donor_id=base)
        variant = self.donor('strong#v2', score=11.5)
        registry.set_donor(variant, card={'source': 'feed', 'variant_of': base})
        plain = self.donor('plain', score=5)
        rows = planner.plan(self.date, accounts=cards)
        self.assertEqual({r['account']: r['donor_id'] for r in rows}, {'second': variant, 'first': plain})

    def test_variant_waits_for_a_later_day_and_a_live_base(self):
        cards = [self.account(id=account, schedule={'carousel': '12:00'}) for account in ('first', 'second')]
        base = self.donor('strong', score=12, status='used')
        self.release('20261013-first-carousel', account='first', donor_id=base)
        variant = self.donor('strong#v2', score=11.5)
        registry.set_donor(variant, card={'source': 'feed', 'variant_of': base})
        rows = planner.plan(self.date, accounts=cards)
        self.assertEqual([r['donor_id'] for r in rows if r['account'] == 'second'], [None])
        self.assertEqual(registry.get_donor(variant)['status'], 'picked')
        registry.set_release('20261013-first-carousel', state='failed')
        orphan = self.donor('orphan#v2', score=11.5, date='2026-10-14')
        registry.set_donor(orphan, card={'source': 'feed', 'variant_of': base})
        self.assertFalse([r for r in planner.plan('2026-10-14', accounts=cards) if r['donor_id'] in (variant, orphan)])

    def test_shortage_has_warning_and_does_not_repeat_on_rerun(self):
        self.account()
        rows = planner.plan(self.date)
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row['state'], 'skipped')
            self.assertIsNone(row['donor_id'])
            self.assertEqual(row['error'], planner.SHORTAGE_ERROR)
        events = registry.events()
        self.assertEqual(len(events), 2)
        self.assertEqual({e['release_id'] for e in events}, {r['id'] for r in rows})
        for event in events:
            self.assertEqual((event['kind'], event['level'], event['account']), ('donor_shortage', 'warn', 'miss'))
            self.assertEqual(event['data']['date'], self.date)
            self.assertIn(event['data']['release_kind'], common.KINDS)
            self.assertTrue(event['dedup'])
        common.set_now('2026-10-13T10:00:00+00:00')
        self.assertEqual(planner.plan(self.date), rows)
        self.assertEqual(registry.events(), events)

    def test_three_accounts_partial_shortage(self):
        ids = ('first', 'second', 'third')
        for account in ids:
            self.account(id=account)
        self.donor('c1', score=30)
        self.donor('c2', score=20)
        self.donor('v1', kind='video')
        rows = planner.plan(self.date)
        planned = {(r['account'], r['kind']) for r in rows if r['state'] == 'planned'}
        carousels = self.order(ids, 'carousel')
        self.assertEqual(planned, {(carousels[0], 'carousel'), (carousels[1], 'carousel'),
                                   (self.order(ids, 'video')[0], 'video')})
        self.assertEqual(sum(r['state'] == 'skipped' for r in rows), 3)
        self.assertEqual(len(registry.events(kind='donor_shortage')), 3)

    def test_picked_before_reserve_and_only_requested_day(self):
        self.account(schedule={'carousel': '12:00'})
        self.donor('other-day', score=100, date='2026-10-12')
        self.donor('reserve-other-day', score=100, status='reserve', date='2026-10-14')
        self.donor('candidate', score=100, status='candidate')
        self.donor('screened', score=100, status='screened')
        self.donor('reserve', score=99, status='reserve')
        picked = self.donor('picked', score=1)
        self.assertEqual(planner.plan(self.date)[0]['donor_id'], picked)
        self.assertEqual(registry.get_donor('yt:reserve')['status'], 'reserve')

    def test_reserve_fills_missing_picked_donor(self):
        self.account(schedule={'video': '18:00'})
        reserve = self.donor('reserve', kind='video', status='reserve')
        self.assertEqual(planner.plan(self.date)[0]['donor_id'], reserve)

    def test_conflicting_video_uses_next_donor_and_sees_carousel(self):
        self.account()
        self.donor('carousel', topic='Автоматизация', tools=['n8n'])
        conflicting = self.donor('video-same', kind='video', score=20, topic='Автоматизация', tools=['n8n'])
        next_donor = self.donor('video-next', kind='video', score=10, topic='Монтаж', tools=['CapCut'])

        def conflicts(account, date, kind, topic, tools, conn=None, release_id=None):
            if kind == 'carousel':
                return []
            carousels = registry.releases(date=date, account=account, kind='carousel', conn=conn)
            self.assertEqual(len(carousels), 1)
            self.assertEqual(carousels[0]['state'], 'planned')
            return ['Тема и инструмент уже назначены.'] if topic == carousels[0]['topic'] else []

        self.topics.conflicts.side_effect = conflicts
        rows = planner.plan(self.date)
        self.assertEqual(rows[1]['donor_id'], next_donor)
        self.assertEqual(registry.get_donor(conflicting)['status'], 'picked')
        self.assertEqual(self.topics.conflicts.call_count, 3)

    def test_conflicting_donor_remains_available_to_next_account(self):
        cards = [self.account(id=account, schedule={'carousel': '12:00'}) for account in ('first', 'second')]
        best = self.donor('best', score=20, topic='Лучшая тема')
        next_donor = self.donor('next', score=10)

        def conflicts(account, date, kind, topic, tools, conn=None, release_id=None):
            return ['Повтор истории.'] if account == 'first' and topic == 'Лучшая тема' else []

        self.topics.conflicts.side_effect = conflicts
        rows = planner.plan(self.date, accounts=cards)
        self.assertEqual({r['account']: r['donor_id'] for r in rows}, {'first': next_donor, 'second': best})

    def test_all_conflicting_donors_create_shortage_without_consuming_them(self):
        self.account(schedule={'carousel': '12:00'})
        picked = self.donor('picked')
        reserve = self.donor('reserve', status='reserve')
        self.topics.conflicts.return_value = ['Повтор темы.']
        row = planner.plan(self.date)[0]
        self.assertEqual(row['state'], 'skipped')
        self.assertEqual(registry.get_donor(picked)['status'], 'picked')
        self.assertEqual(registry.get_donor(reserve)['status'], 'reserve')
        self.assertEqual(self.topics.conflicts.call_count, 2)
        self.assertEqual(len(registry.events(kind='donor_shortage')), 1)

    def test_used_donor_is_excluded_even_if_still_marked_picked(self):
        self.account(schedule={'carousel': '12:00'})
        used = self.donor('used', score=30)
        self.release('20261012-other-carousel', account='other', date='2026-10-12', donor_id=used)
        self.donor('used-status', score=20, status='used')
        available = self.donor('available', score=10)
        self.assertEqual(planner.plan(self.date)[0]['donor_id'], available)
        self.assertEqual(self.topics.conflicts.call_count, 1)

    def test_existing_orders_are_unchanged_after_schedule_and_config_changes(self):
        self.account()
        self.donor('carousel')
        self.donor('video', kind='video')
        rows = planner.plan(self.date)
        registry.set_release(rows[0]['id'], state='producing', attempts=1, order_slug='running', out={'a': 1})
        before = registry.releases(date=self.date)
        self.account(schedule={'carousel': '13:00', 'video': '20:00'})
        common.write_json(common.CONFIG_FILE, {'lead_minutes': {'carousel': 10, 'video': 20}})
        self.donor('better', score=99)
        common.set_now('2026-10-13T10:00:00+00:00')
        self.topics.conflicts.reset_mock()
        self.assertEqual(planner.plan(self.date), before)
        self.topics.conflicts.assert_not_called()
        self.assertEqual(registry.get_donor('yt:better')['status'], 'picked')

    def test_rerun_recovers_only_shortage_and_preserves_original_slot(self):
        self.account()
        self.donor('carousel')
        initial = planner.plan(self.date)
        carousel, skipped = initial
        self.account(schedule={'carousel': '13:00', 'video': '20:00'})
        video = self.donor('video', kind='video')
        common.set_now('2026-10-13T10:00:00+00:00')
        rows = planner.plan(self.date)
        self.assertEqual(rows[0], carousel)
        self.assertEqual(rows[1]['state'], 'planned')
        self.assertEqual(rows[1]['donor_id'], video)
        self.assertIsNone(rows[1]['error'])
        self.assertEqual(rows[1]['slot_at'], skipped['slot_at'])
        self.assertEqual(rows[1]['start_at'], common.iso())
        self.assertEqual(rows[1]['created_at'], skipped['created_at'])
        self.assertEqual(registry.get_donor(video)['used_by'], rows[1]['id'])
        self.assertEqual(planner.plan(self.date), rows)
        self.assertEqual(len(registry.events(kind='donor_shortage')), 1)

    def test_rerun_adds_missing_kind_and_new_account(self):
        self.account(schedule={'carousel': '12:00'})
        self.donor('first-carousel', score=20)
        original = planner.plan(self.date)[0]
        self.account()
        self.account(id='second')
        self.donor('second-carousel')
        self.donor('first-video', kind='video', score=20)
        self.donor('second-video', kind='video')
        rows = planner.plan(self.date)
        self.assertEqual(len(rows), 4)
        self.assertEqual(next(r for r in rows if r['id'] == original['id']), original)
        self.assertTrue(all(r['state'] == 'planned' for r in rows))

    def test_other_skipped_release_is_not_retried(self):
        self.account(schedule={'carousel': '12:00'})
        row = self.release('20261013-miss-carousel', state='skipped', error='Аккаунт на паузе.')
        donor = self.donor('available')
        self.assertEqual(planner.plan(self.date), [row])
        self.assertEqual(registry.get_donor(donor)['status'], 'picked')
        self.topics.conflicts.assert_not_called()

    def test_paused_accounts_and_explicit_empty_accounts_get_nothing(self):
        card = self.account(status='paused')
        donor = self.donor('available')
        self.assertEqual(planner.plan(self.date), [])
        self.assertEqual(planner.plan(self.date, accounts=[card]), [])
        self.account()
        self.assertEqual(planner.plan(self.date, accounts=[]), [])
        self.assertEqual(registry.get_donor(donor)['status'], 'picked')
        self.assertEqual(registry.events(), [])

    def test_existing_release_stays_in_snapshot_after_account_is_paused(self):
        self.account(schedule={'carousel': '12:00'})
        self.donor('carousel')
        original = planner.plan(self.date)
        self.account(status='paused')
        self.assertEqual(planner.plan(self.date), original)
        saved = common.read_json(common.PLANS / f'{self.date}.json')
        self.assertEqual(saved[0]['id'], original[0]['id'])

    def test_unsupported_timezone_emits_error_and_skips_whole_account(self):
        self.account(id='bad', timezone='UTC')
        self.account(id='good', schedule={'carousel': '12:00'})
        donor = self.donor('carousel')
        rows = planner.plan(self.date)
        self.assertEqual([(r['account'], r['donor_id']) for r in rows], [('good', donor)])
        events = registry.events()
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]['kind'], events[0]['level'], events[0]['account']),
                         ('planner_error', 'error', 'bad'))
        self.assertEqual(events[0]['data'], {'date': self.date, 'timezone': 'UTC'})
        self.assertIn('UTC', events[0]['message'])

    def test_late_explicit_clock_overrides_default_for_start_only(self):
        self.account()
        self.donor('carousel')
        self.donor('video', kind='video')
        rows = planner.plan(self.date, now=common.parse('2026-10-13T13:00:00+03:00'))
        self.assertEqual([r['start_at'] for r in rows], ['2026-10-13T10:00:00+00:00'] * 2)
        self.assertEqual([r['slot_at'] for r in rows], [
            '2026-10-13T09:00:00+00:00', '2026-10-13T15:00:00+00:00',
        ])

    def test_configured_lead_and_run_between_two_start_times(self):
        self.account()
        self.donor('carousel')
        self.donor('video', kind='video')
        common.write_json(common.CONFIG_FILE, {'lead_minutes': {'carousel': 60, 'video': 300}})
        common.set_now('2026-10-13T09:00:00+00:00')
        rows = planner.plan(self.date)
        self.assertEqual([r['start_at'] for r in rows], [
            '2026-10-13T09:00:00+00:00', '2026-10-13T10:00:00+00:00',
        ])

    def test_plan_file_has_all_releases_with_moscow_times(self):
        self.account()
        self.donor('carousel', topic='Тема для панели')
        rows = planner.plan(self.date)
        saved = common.read_json(common.PLANS / f'{self.date}.json')
        self.assertEqual(len(saved), 2)
        self.assertEqual([r['slot_msk'] for r in saved], ['13.10 12:00', '13.10 18:00'])
        self.assertEqual([r['start_msk'] for r in saved], ['13.10 09:00', '13.10 11:00'])
        for original, item in zip(rows, saved):
            self.assertEqual({key: item[key] for key in original}, original)

    def test_topic_failure_rolls_back_releases_donors_and_shortage_events(self):
        self.account(id='first')
        self.account(id='second')
        carousel = self.donor('carousel')
        video = self.donor('video', kind='video')

        def conflicts(account, date, kind, topic, tools, conn=None, release_id=None):
            if kind == 'video':
                self.assertEqual(len(registry.releases(date=date, conn=conn)), 2)
                self.assertEqual(len(registry.events(kind='donor_shortage', conn=conn)), 1)
                raise RuntimeError('topics failed')
            return []

        self.topics.conflicts.side_effect = conflicts
        with self.assertRaisesRegex(RuntimeError, 'topics failed'):
            planner.plan(self.date)
        self.assertEqual(registry.releases(), [])
        self.assertEqual(registry.events(), [])
        self.assertEqual(registry.get_donor(carousel)['status'], 'picked')
        self.assertEqual(registry.get_donor(video)['status'], 'picked')
        self.assertFalse((common.PLANS / f'{self.date}.json').exists())

    def test_plan_file_failure_rolls_back_assignment(self):
        self.account(schedule={'carousel': '12:00'})
        donor = self.donor('carousel')
        with mock.patch.object(common, 'write_json', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                planner.plan(self.date)
        self.assertEqual(registry.releases(), [])
        self.assertEqual(registry.get_donor(donor)['status'], 'picked')
        self.assertIsNone(registry.get_donor(donor)['used_by'])

    def test_main_defaults_to_moscow_date_and_prints_json(self):
        self.account(schedule={'carousel': '12:00'})
        self.donor('carousel')
        common.set_now('2026-10-12T22:00:00+00:00')
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = planner.main([])
        result = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(result['date'], self.date)
        self.assertEqual((result['planned'], result['skipped']), (1, 0))
        self.assertEqual(result['releases'][0]['id'], '20261013-miss-carousel')

    def test_main_explicit_date_and_invalid_date(self):
        self.account(schedule={'carousel': '12:00'})
        self.donor('carousel', date='2026-10-14')
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(planner.main(['--date', '2026-10-14']), 0)
        self.assertEqual(json.loads(stdout.getvalue())['date'], '2026-10-14')
        for invalid in ('2026-02-30', '20261013', '../../bad'):
            with self.subTest(date=invalid):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    self.assertEqual(planner.main(['--date', invalid]), 2)
                self.assertFalse(json.loads(stdout.getvalue())['ok'])
        self.assertEqual(len(registry.releases()), 1)


if __name__ == '__main__':
    unittest.main()
