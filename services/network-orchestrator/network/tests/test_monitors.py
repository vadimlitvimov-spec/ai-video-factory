"""Monitor checks use fake readings and local order files; no app-server or systemctl."""
import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import types
import unittest
from unittest.mock import patch

from network import common, monitors, registry
from network.tests import util


class Monitors(util.NetTest):
    def setUp(self):
        super().setUp()
        self.start = common.now()
        self.rate = self.enter(patch.object(monitors, 'rate_limits', return_value=self.reading(84)))
        self.units = self.enter(patch.object(monitors, 'systemctl', return_value=''))
        self.disk = self.enter(patch.object(monitors, 'df', return_value=self.disk_text(99)))
        self.addCleanup(self.stack.close)

    def enter(self, manager):
        if not hasattr(self, 'stack'):
            self.stack = contextlib.ExitStack()
        return self.stack.enter_context(manager)

    def reading(self, used, reset='2026-10-19T00:00:00+00:00'):
        return [{'limit_id': 'codex', 'window': 'secondary', 'used_percent': used,
                 'window_minutes': 10080, 'resets_at': common.parse(reset).timestamp()}]

    def disk_text(self, free):
        return f"1B-blocks Avail Use%\n{200 * 1024 ** 3} {int(free * 1024 ** 3)} 48%\n"

    def advance(self, minutes):
        common.set_now(self.start + dt.timedelta(minutes=minutes))

    def events(self, kind):
        return registry.events(kind=kind)

    def job(self, mode, slug, age=41, running=True):
        root = common.CAROUSEL_JOBS if mode == 'carousel' else common.OBR_JOBS
        folder = root / slug
        common.write_json(folder / 'job.json', {'state': 'working'})
        common.write_text(folder / 'log.jsonl', '{}\n')
        modified = common.now().timestamp() - age * 60
        os.utime(folder / 'log.jsonl', (modified, modified))
        if running:
            prefix = 'carousel-' if mode == 'carousel' else 'own-broll-'
            unit_slug = slug if mode == 'carousel' else monitors.re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]
            self.units.return_value += prefix + unit_slug + '.service loaded active running Order\n'
        return folder

    def test_threshold_repeat_and_new_window(self):
        snapshot = monitors.run()
        self.assertTrue(snapshot['codex']['ok'])
        self.assertEqual(self.events('limit_high'), [])
        self.rate.return_value = self.reading(86)
        self.advance(10)
        snapshot = monitors.run()
        events = self.events('limit_high')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'warn')
        self.assertEqual(events[0]['dedup'], 'limit_high:2026-10-19T00:00:00+00:00')
        self.assertIn('86 %, сброс 19.10 в 03:00', events[0]['message'])
        self.advance(20)
        monitors.run()
        self.assertEqual(len(self.events('limit_high')), 1)
        self.rate.return_value = self.reading(86, '2026-10-26T00:00:00+00:00')
        self.advance(30)
        monitors.run()
        self.assertEqual(len(self.events('limit_high')), 2)
        self.assertEqual(common.read_json(common.STATE / 'limits.json')['codex']['resets_at'],
                         '2026-10-26T00:00:00+00:00')

    def test_95_percent_is_a_second_warning_once(self):
        self.rate.return_value = self.reading(85)
        monitors.run()
        self.rate.return_value = self.reading(95)
        self.advance(10)
        monitors.run()
        self.advance(20)
        monitors.run()
        events = self.events('limit_high')
        self.assertEqual(len(events), 2)
        self.assertTrue(events[1]['dedup'].endswith(':95'))

    def test_configured_warning_threshold(self):
        common.write_json(common.CONFIG_FILE, {'limit_warn_percent': 90})
        self.rate.return_value = self.reading(86)
        monitors.run()
        self.assertEqual(self.events('limit_high'), [])
        self.rate.return_value = self.reading(90)
        self.advance(10)
        monitors.run()
        self.assertEqual(len(self.events('limit_high')), 1)

    def test_ten_minute_cache_uses_attempt_not_snapshot_time(self):
        first = monitors.run()
        self.rate.return_value = self.reading(90)
        for minutes in (5, 9.99):
            self.advance(minutes)
            result = monitors.run()
            self.assertEqual(result['codex'], first['codex'])
            self.assertEqual(self.rate.call_count, 1)
            self.assertEqual(result['at'], common.iso())
        self.advance(10)
        self.assertEqual(monitors.run()['codex']['used_percent'], 90)
        self.assertEqual(self.rate.call_count, 2)

    def test_failed_polls_are_cached_and_three_failures_warn(self):
        self.rate.return_value = []
        for minute in (0, 5, 10, 15):
            self.advance(minute)
            self.assertFalse(monitors.run()['codex']['ok'])
        self.assertEqual(self.rate.call_count, 2)
        self.assertEqual(self.events('limit_unavailable'), [])
        for minute in (20, 25, 30):
            self.advance(minute)
            monitors.run()
        self.assertEqual(self.rate.call_count, 4)
        self.assertEqual(len(self.events('limit_unavailable')), 1)

    def test_failed_poll_keeps_last_reading_and_recovery_resets_streak(self):
        monitors.run()
        self.rate.side_effect = RuntimeError('private provider error')
        self.advance(10)
        result = monitors.run()
        self.assertEqual(result['codex']['used_percent'], 84)
        self.assertFalse(result['codex']['ok'])
        self.assertEqual(self.events('limit_high'), [])
        self.rate.side_effect = None
        self.advance(20)
        self.assertTrue(monitors.run()['codex']['ok'])
        self.rate.return_value = []
        for minute in (30, 40):
            self.advance(minute)
            monitors.run()
        self.assertEqual(self.events('limit_unavailable'), [])
        self.advance(50)
        monitors.run()
        self.assertEqual(len(self.events('limit_unavailable')), 1)

    def test_weekly_window_only_and_malformed_readings(self):
        buckets = self.reading(84) + [
            {'used_percent': 100, 'window_minutes': 300, 'resets_at': 1},
            {'used_percent': '99', 'window_minutes': 10080},
            {'used_percent': float('nan'), 'window_minutes': 10080},
            {'used_percent': True, 'window_minutes': 10080},
            {'used_percent': 101, 'window_minutes': 10080}, None,
        ]
        self.rate.return_value = buckets
        self.assertEqual(monitors.run()['codex']['used_percent'], 84)
        self.assertEqual(self.events('limit_high'), [])
        self.assertIsNone(monitors._weekly([buckets[1]]))

    def test_disk_threshold_and_daily_dedup(self):
        self.disk.return_value = self.disk_text(15)
        monitors.run()
        self.assertEqual(self.events('disk_low'), [])
        self.disk.return_value = self.disk_text(14)
        self.assertEqual(monitors.run()['disk']['free_gb'], 14)
        monitors.run()
        self.assertEqual(len(self.events('disk_low')), 1)
        self.advance(24 * 60)
        monitors.run()
        self.assertEqual(len(self.events('disk_low')), 2)

    def test_disk_config_and_unavailable_reading(self):
        common.write_json(common.CONFIG_FILE, {'disk_warn_gb': 100})
        monitors.run()
        self.assertEqual(len(self.events('disk_low')), 1)
        self.disk.side_effect = subprocess.CalledProcessError(1, ['df'])
        result = monitors.run()
        self.assertIsNone(result['disk']['free_gb'])
        self.assertFalse(result['disk']['ok'])
        self.assertEqual(len(self.events('disk_low')), 1)

    def test_counts_include_manual_orders_but_not_dispatch_or_duplicates(self):
        self.job('carousel', 'manual-carousel', age=80)
        self.job('own-broll', 'manual-video', age=80)
        self.units.return_value += (
            'own-broll-dispatch.service loaded active running Dispatch\n'
            'own-broll-manual-video.service loaded active running Duplicate\n'
        )
        common.write_json(common.OBR_QUEUE / 'net-queued.json', {'slug': 'net-queued'})
        common.write_json(common.OBR_QUEUE / 'broken.json', {'slug': 'different'})
        common.write_text(common.OBR_QUEUE / 'bad-json.json', '{')
        result = monitors.run()['orders']
        self.assertEqual((result['carousel_running'], result['video_running'], result['video_queued']),
                         (1, 1, 1))
        self.assertEqual(result['stuck'], [])

    def test_stuck_by_log_mtime_only_running_network_orders(self):
        self.job('carousel', 'net-stuck', age=52)
        self.job('own-broll', 'net-video', age=41)
        self.job('carousel', 'net-boundary', age=40)
        self.job('carousel', 'net-recent', age=39)
        self.job('carousel', 'net-idle', age=90, running=False)
        self.job('carousel', 'manual-stuck', age=90)
        result = monitors.run()['orders']
        self.assertEqual(result['stuck'], [
            {'mode': 'carousel', 'slug': 'net-stuck', 'minutes': 52.0},
            {'mode': 'own-broll', 'slug': 'net-video', 'minutes': 41.0},
        ])
        self.assertEqual(len(self.events('order_stuck')), 2)
        monitors.run()
        self.assertEqual(len(self.events('order_stuck')), 2)

    def test_waiting_voice_ledger_is_not_stuck(self):
        folder = self.job('own-broll', 'net-voice', age=90)
        common.write_json(folder / 'paid' / 'voice.json', {
            'takes': [{'bridge_id': 'fake-id', 'requested_at': common.iso()}],
        })
        self.assertEqual(monitors.run()['orders']['stuck'], [])
        self.assertEqual(self.events('order_stuck'), [])
        common.write_text(folder / 'voice' / 'narration.mp3', 'fake audio')
        self.assertEqual(len(monitors.run()['orders']['stuck']), 1)

    def test_completed_old_take_does_not_hide_a_stuck_order(self):
        folder = self.job('own-broll', 'net-old-voice', age=90)
        common.write_json(folder / 'paid' / 'voice.json', {
            'takes': [{'bridge_id': 'old-id', 'state': 'succeeded', 'completed_at': common.iso()}],
        })
        self.assertEqual(len(monitors.run()['orders']['stuck']), 1)

    def test_failed_voice_requests_do_not_hide_a_stuck_order(self):
        folder = self.job('own-broll', 'net-failed-voice', age=90)
        for state in ('failed', 'needs_review', 'succeeded'):
            common.write_json(folder / 'paid' / 'voice.json', {
                'takes': [{'bridge_id': 'fake-id', 'bridge_state_at_submit': state}],
            })
            self.assertEqual(len(monitors.run()['orders']['stuck']), 1)
        self.assertEqual(len(self.events('order_stuck')), 1)

    def test_explicit_waiting_voice_state(self):
        folder = self.job('own-broll', 'net-wait', age=90)
        common.write_json(folder / 'job.json', {'state': 'waiting_voice'})
        self.assertEqual(monitors.run()['orders']['stuck'], [])

    def test_missing_log_uses_job_file_age(self):
        folder = self.job('carousel', 'net-no-log', age=90)
        (folder / 'log.jsonl').unlink()
        modified = common.now().timestamp() - 50 * 60
        os.utime(folder / 'job.json', (modified, modified))
        self.assertEqual(monitors.run()['orders']['stuck'][0]['minutes'], 50)

    def test_systemctl_failure_still_writes_snapshot(self):
        self.units.side_effect = OSError('unavailable')
        result = monitors.run()
        self.assertIsNone(result['orders']['carousel_running'])
        self.assertFalse(result['orders']['ok'])
        self.assertEqual(common.read_json(common.STATE / 'limits.json'), result)

    def test_explicit_now_sets_snapshot_and_age(self):
        self.job('carousel', 'net-explicit', age=39)
        stamp = common.now() + dt.timedelta(minutes=2)
        result = monitors.run(now=stamp)
        self.assertEqual(result['at'], common.iso(stamp))
        self.assertEqual(result['orders']['stuck'][0]['minutes'], 41)

    def test_main_runs_both_monitors_in_order_and_prints_json(self):
        calls = []
        provider = types.SimpleNamespace(run=lambda: calls.append('providers') or {'ok': True})
        with patch.object(monitors, 'run', side_effect=lambda: calls.append('monitors') or {'at': 'fake'}), \
                patch.object(monitors.importlib, 'import_module', return_value=provider), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(monitors.main([]), 0)
        self.assertEqual(calls, ['monitors', 'providers'])
        self.assertEqual(json.loads(output.getvalue()),
                         {'monitors': {'at': 'fake'}, 'provider_credits': {'ok': True}})

    def test_main_missing_optional_module(self):
        with patch.object(monitors.importlib, 'import_module',
                          side_effect=ModuleNotFoundError(name='network.provider_credits')), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(monitors.main([]), 0)
        self.assertFalse(json.loads(output.getvalue())['provider_credits']['available'])

    def test_main_does_not_hide_provider_dependency_errors(self):
        with patch.object(monitors.importlib, 'import_module',
                          side_effect=ModuleNotFoundError(name='missing_dependency')):
            with self.assertRaises(ModuleNotFoundError):
                monitors.main([])


class SystemWrappers(util.NetTest):
    def test_rate_limits_drops_to_factory_and_uses_common_path(self):
        # Call the real wrapper with only the process mocked.
        with patch.object(monitors.os, 'geteuid', return_value=0), \
                patch.object(monitors.subprocess, 'run',
                             return_value=types.SimpleNamespace(returncode=0, stdout='[]')) as run:
            self.assertEqual(monitors.rate_limits(), [])
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:5], ['/usr/sbin/runuser', '-u', 'factory', '--', monitors.sys.executable])
        self.assertEqual(cmd[-1], str(common.CAROUSEL_CODE / 'tools'))
        self.assertIn('codex_run.rate_limits()', cmd[-2])
        self.assertEqual(run.call_args.kwargs['env']['HOME'], '/home/factory')
        self.assertFalse(run.call_args.kwargs.get('shell', False))

    def test_nonroot_rate_limits_and_process_errors(self):
        with patch.object(monitors.os, 'geteuid', return_value=1000), \
                patch.object(monitors.subprocess, 'run',
                             return_value=types.SimpleNamespace(returncode=0, stdout='[{"fake": 1}]')) as run:
            self.assertEqual(monitors.rate_limits(), [{'fake': 1}])
        self.assertEqual(run.call_args.args[0][0], monitors.sys.executable)
        for failure in (OSError('fake'), subprocess.TimeoutExpired(['fake'], 25)):
            with patch.object(monitors.subprocess, 'run', side_effect=failure):
                self.assertEqual(monitors.rate_limits(), [])
        with patch.object(monitors.subprocess, 'run',
                          return_value=types.SimpleNamespace(returncode=0, stdout='invalid')):
            self.assertEqual(monitors.rate_limits(), [])

    def test_systemctl_and_df_commands(self):
        with patch.object(monitors.subprocess, 'run',
                          return_value=types.SimpleNamespace(stdout='fake')) as run:
            self.assertEqual(monitors.systemctl(), 'fake')
            cmd = run.call_args.args[0]
            self.assertIn('--state=active,activating,reloading', cmd)
            self.assertEqual(cmd[-2:], ['carousel-*', 'own-broll-*'])
            self.assertEqual(monitors.df(), 'fake')
            self.assertEqual(run.call_args.args[0], ['df', '-B1', '--output=size,avail,pcent', '/srv'])


if __name__ == '__main__':
    unittest.main()
