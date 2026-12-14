"""CLI and timer integration without workers, credentials, or network access."""
import contextlib
import copy
import importlib.util
import io
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from network import accounts, cli, common, registry, tick
from network.tests.util import NetTest


class CLI(NetTest):
    def invoke(self, argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = cli.main(argv)
        value = output.getvalue()
        return code, json.loads(value) if value else None

    def workers(self, producer, publisher):
        modules = {'network.producer': SimpleNamespace(tick=producer),
                   'network.publisher': SimpleNamespace(tick=publisher)}
        real_import = tick.importlib.import_module
        return patch.object(tick.importlib, 'import_module',
                            side_effect=lambda name: modules[name] if name in modules else real_import(name))

    def release(self, release_id, date='2026-10-13', state='planned'):
        registry.add_release({'id': release_id, 'date': date, 'account': 'miss', 'kind': 'video',
                              'slot_at': common.iso(common.at_msk(date, '18:00')),
                              'start_at': common.iso(common.at_msk(date, '11:00')), 'state': state})

    def test_help_and_unknown_command(self):
        for argv in ([], ['--help'], ['-h'], ['help']):
            with self.subTest(argv=argv):
                code, value = self.invoke(argv)
                self.assertEqual(code, 0)
                self.assertIn('net accounts', value['usage'])
        code, value = self.invoke(['missing'])
        self.assertEqual(code, 2)
        self.assertIn('Неизвестная команда', value['error'])
        self.assertFalse(common.REGISTRY_DB.exists())

    def test_argv_defaults_to_process_arguments(self):
        with patch.object(sys, 'argv', ['net', 'status']):
            code, value = self.invoke(None)
        self.assertEqual(code, 0)
        self.assertEqual(value['date'], '2026-10-13')

    def test_all_routes_import_only_the_selected_module(self):
        cases = [
            (['plan', '--date', '2026-10-14'], 'planner', ['--date', '2026-10-14']),
            (['tick'], 'tick', []), (['monitor'], 'monitors', []),
            (['notify', 'summary'], 'notify', ['summary']),
            (['cleanup', '--apply'], 'cleanup', ['--apply']),
            (['autoreply'], 'autoreply', []), (['stats'], 'stats', []),
            (['auth', 'refresh'], 'auth', ['refresh']),
            (['donors', 'collect', '--limit', '2'], 'donor_collect', ['--limit', '2']),
            (['donors', 'screen', '--limit', '2'], 'donor_screen', ['screen', '--limit', '2']),
            (['donors', 'pick', '--date', '2026-10-14'], 'donor_screen',
             ['pick', '--date', '2026-10-14']),
        ]
        for argv, name, tail in cases:
            with self.subTest(argv=argv):
                calls = []
                module = SimpleNamespace(main=lambda args: calls.append(args) or 7)
                with patch.object(cli.importlib, 'import_module', return_value=module) as load:
                    code, value = self.invoke(argv)
                self.assertEqual(code, 7)
                self.assertIsNone(value)
                self.assertEqual(calls, [tail])
                load.assert_called_once_with('network.' + name)

    def test_invalid_subcommands_do_not_import_workers(self):
        for argv in (['donors'], ['donors', 'other'], ['accounts', 'show'],
                     ['accounts', 'other'], ['status', 'extra']):
            with self.subTest(argv=argv), patch.object(cli.importlib, 'import_module') as load:
                self.assertEqual(self.invoke(argv)[0], 2)
                load.assert_not_called()

    def test_missing_module_is_local_and_clear(self):
        failure = ModuleNotFoundError('private error text', name='network.planner')
        with patch.object(cli.importlib, 'import_module', side_effect=failure):
            code, value = self.invoke(['plan'])
            self.assertEqual(code, 1)
            self.assertIn('network.planner', value['error'])
            self.assertIn('ещё не установлен', value['error'])
            self.assertNotIn('private', value['error'])
            self.assertEqual(self.invoke(['accounts', 'list']), (0, {'accounts': []}))
            self.assertEqual(self.invoke(['status'])[0], 0)

    def test_missing_dependency_and_main(self):
        failure = ModuleNotFoundError('token=fake-sensitive', name='external')
        with patch.object(cli.importlib, 'import_module', side_effect=failure):
            code, value = self.invoke(['plan'])
        self.assertEqual(code, 1)
        self.assertIn('зависимость', value['error'])
        self.assertNotIn('sensitive', value['error'])
        with patch.object(cli.importlib, 'import_module', return_value=SimpleNamespace()):
            code, value = self.invoke(['stats'])
        self.assertEqual(code, 1)
        self.assertIn('main(argv)', value['error'])

    def test_worker_error_does_not_print_exception_text(self):
        def failed(argv):
            raise RuntimeError('token=fake-sensitive')
        with patch.object(cli.importlib, 'import_module', return_value=SimpleNamespace(main=failed)):
            code, value = self.invoke(['auth', 'refresh'])
        self.assertEqual(code, 1)
        self.assertIn('RuntimeError', value['error'])
        self.assertNotIn('sensitive', value['error'])

    def test_argparse_system_exit_becomes_return_code(self):
        def failed(argv):
            raise SystemExit(2)
        with patch.object(cli.importlib, 'import_module', return_value=SimpleNamespace(main=failed)):
            self.assertEqual(self.invoke(['plan']), (2, None))

    def test_init_pilot_valid_and_idempotent(self):
        original = copy.deepcopy(accounts.PILOT)
        code, value = self.invoke(['accounts', 'init-pilot'])
        self.assertEqual((code, value['created']), (0, True))
        self.assertEqual(accounts.load(), [original])
        self.assertEqual(accounts.validate(accounts.get('miss')), [])
        self.assertEqual(self.invoke(['accounts', 'validate'])[0], 0)
        self.account(title='Изменено владельцем', status='paused')
        before = common.ACCOUNTS_FILE.read_bytes()
        code, value = self.invoke(['accounts', 'init-pilot'])
        self.assertEqual((code, value['created']), (0, False))
        self.assertEqual(common.ACCOUNTS_FILE.read_bytes(), before)
        self.assertEqual(accounts.PILOT, original)

    def test_init_pilot_keeps_even_invalid_existing_file(self):
        common.write_text(common.ACCOUNTS_FILE, 'invalid JSON')
        self.assertFalse(self.invoke(['accounts', 'init-pilot'])[1]['created'])
        self.assertEqual(common.ACCOUNTS_FILE.read_text(), 'invalid JSON')
        self.assertEqual(self.invoke(['accounts', 'validate'])[0], 1)

    def test_init_pilot_respects_its_lock(self):
        with common.lock('accounts-init'):
            self.assertEqual(self.invoke(['accounts', 'init-pilot'])[0], 1)
        self.assertFalse(common.ACCOUNTS_FILE.exists())

    def test_accounts_list_show_validate(self):
        self.account()
        self.assertEqual(self.invoke(['accounts', 'list'])[1]['accounts'][0]['id'], 'miss')
        self.assertEqual(self.invoke(['accounts', 'show', 'miss'])[1]['nick'], 'demo_creator')
        self.assertEqual(self.invoke(['accounts', 'show', 'absent'])[0], 1)
        bad = copy.deepcopy(accounts.PILOT)
        bad['nick'] = '@bad'
        common.write_json(common.ACCOUNTS_FILE, {'accounts': [bad, bad, 'broken']})
        code, value = self.invoke(['accounts', 'validate'])
        self.assertEqual(code, 1)
        self.assertEqual(value['total'], 3)
        self.assertEqual(len(value['errors']), 3)
        self.assertIn('повторяется id аккаунта', value['errors'][1]['errors'])

    def test_validate_missing_accounts_is_an_error(self):
        self.assertEqual(self.invoke(['accounts', 'validate'])[0], 1)

    def test_status_empty_does_not_create_registry(self):
        code, value = self.invoke(['status'])
        self.assertEqual(code, 0)
        self.assertEqual(value['accounts'], [])
        self.assertEqual(value['releases'], {'total': 0, 'by_state': {}})
        self.assertEqual(value['publications']['total'], 0)
        self.assertEqual(value['events'], [])
        self.assertIsNone(value['limits'])
        self.assertFalse(common.REGISTRY_DB.exists())
        conn = registry.connect()
        conn.close()
        self.assertEqual(self.invoke(['status'])[1], value)

    def test_status_populated_and_latest_events(self):
        self.account()
        self.release('today-ready', state='ready')
        self.release('today-held', state='held')
        self.release('yesterday', date='2026-10-12', state='published')
        pid = registry.add_publication('today-ready', 'miss', 'youtube', 'shorts')
        registry.set_publication(pid, state='published', published_at=common.iso())
        registry.add_publication('today-ready', 'miss', 'instagram', 'reels')
        old = registry.add_publication('yesterday', 'miss', 'youtube', 'shorts')
        registry.set_publication(old, state='published')
        for i in range(15):
            registry.emit('example', 'Событие ' + str(i), counter=i)
        common.write_json(common.STATE / 'limits.json', {'codex': {'used_percent': 86}})
        code, value = self.invoke(['status'])
        self.assertEqual(code, 0)
        self.assertEqual(value['releases'], {'total': 2, 'by_state': {'held': 1, 'ready': 1}})
        self.assertEqual(value['publications']['by_state'], {'pending': 1, 'published': 2})
        self.assertEqual(value['publications']['today']['by_state'], {'pending': 1, 'published': 1})
        self.assertEqual(len(value['events']), 10)
        self.assertEqual([e['data']['counter'] for e in value['events']], list(range(14, 4, -1)))
        self.assertEqual(value['limits']['codex']['used_percent'], 86)

    def test_status_uses_moscow_day_at_utc_midnight_boundary(self):
        common.set_now('2026-10-12T21:05:00+00:00')
        self.release('today')
        self.release('yesterday', date='2026-10-12')
        value = self.invoke(['status'])[1]
        self.assertEqual(value['date'], '2026-10-13')
        self.assertEqual(value['releases']['total'], 1)

    def test_tick_runs_workers_in_order_with_one_clock_and_one_line(self):
        calls = []
        def producer(stamp):
            calls.append(('producer', stamp))
            return {'made': 2}
        def publisher(stamp):
            calls.append(('publisher', stamp))
            return {'published': 1}
        with self.workers(producer, publisher):
            first = self.invoke(['tick'])
            second = self.invoke(['tick'])
        self.assertEqual(first[0], 0)
        self.assertEqual(second[0], 0)
        self.assertEqual([c[0] for c in calls], ['producer', 'publisher'] * 2)
        self.assertTrue(all(c[1] == common.now() for c in calls))
        lines = (common.LOGS / 'tick.log').read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0]), first[1])

    def test_tick_busy_is_quiet_and_calls_nothing(self):
        output = io.StringIO()
        with common.lock('tick'), patch.object(tick.importlib, 'import_module') as load:
            with contextlib.redirect_stdout(output):
                code = tick.main([])
        self.assertEqual(code, 0)
        self.assertEqual(output.getvalue(), '')
        load.assert_not_called()
        self.assertFalse((common.LOGS / 'tick.log').exists())

    def test_tick_second_run_exits_immediately_while_first_worker_runs(self):
        calls = []
        def producer(stamp):
            with patch.object(tick.importlib, 'import_module') as load:
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(tick.main([]), 0)
                self.assertEqual(output.getvalue(), '')
                load.assert_not_called()
            calls.append('producer')
            return {}
        def publisher(stamp):
            calls.append('publisher')
            return {}
        with self.workers(producer, publisher):
            self.assertEqual(self.invoke(['tick'])[0], 0)
        self.assertEqual(calls, ['producer', 'publisher'])
        self.assertEqual(len((common.LOGS / 'tick.log').read_text().splitlines()), 1)

    def test_tick_worker_exceptions_are_independent_and_lock_releases(self):
        for failing in ('producer', 'publisher'):
            with self.subTest(failing=failing):
                calls = []
                def worker(name):
                    def run(stamp):
                        calls.append(name)
                        if name == failing:
                            raise RuntimeError('token=fake-sensitive')
                        return {'count': 1}
                    return run
                with self.workers(worker('producer'), worker('publisher')):
                    code, value = self.invoke(['tick'])
                self.assertEqual(code, 1)
                self.assertEqual(calls, ['producer', 'publisher'])
                self.assertFalse(value[failing]['ok'])
                self.assertNotIn('sensitive', (common.LOGS / 'tick.log').read_text())
                with common.lock('tick') as acquired:
                    self.assertTrue(acquired)

    def test_tick_missing_producer_does_not_prevent_publisher(self):
        calls = []
        def load(name):
            if name == 'network.producer':
                raise ModuleNotFoundError(name, name=name)
            return SimpleNamespace(tick=lambda stamp: calls.append(stamp) or {})
        output = io.StringIO()
        with patch.object(tick.importlib, 'import_module', side_effect=load):
            with contextlib.redirect_stdout(output):
                self.assertEqual(tick.main([]), 1)
        self.assertEqual(calls, [common.now()])
        self.assertFalse(json.loads(output.getvalue())['producer']['ok'])

    def test_tick_false_result_and_log_failure_are_failures(self):
        with self.workers(lambda stamp: {'ok': False}, lambda stamp: {}):
            self.assertEqual(self.invoke(['tick'])[0], 1)
        with self.workers(lambda stamp: {}, lambda stamp: {}), patch.object(
                tick, '_log', side_effect=OSError('fake-sensitive')):
            code, value = self.invoke(['tick'])
        self.assertEqual(code, 1)
        self.assertIn('OSError', value['log_error'])
        self.assertNotIn('sensitive', value['log_error'])

    def test_tick_rotation_keeps_previous_log(self):
        common.write_text(common.LOGS / 'tick.log', '{"old":true}\n' * 40)
        before = (common.LOGS / 'tick.log').read_bytes()
        with patch.object(tick, 'MAX_LOG_BYTES', 512), self.workers(lambda stamp: {}, lambda stamp: {}):
            self.assertEqual(self.invoke(['tick'])[0], 0)
        self.assertEqual((common.LOGS / 'tick.log.1').read_bytes(), before)
        self.assertEqual(len((common.LOGS / 'tick.log').read_text().splitlines()), 1)

    def test_tick_rejects_arguments_before_lock(self):
        with patch.object(common, 'lock') as lock:
            self.assertEqual(tick.main(['extra']), 2)
        lock.assert_not_called()

    def test_cleanup_alternates_across_month_and_year_boundaries(self):
        spec = importlib.util.spec_from_file_location('cleanup_due', common.CODE / 'deploy/cleanup_due.py')
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        for first, next_day, two_days in (
                ('2026-10-30', '2026-10-31', '2026-11-01'),
                ('2026-12-31', '2027-01-01', '2027-01-02')):
            with self.subTest(first=first):
                self.assertNotEqual(gate.due(first), gate.due(next_day))
                self.assertEqual(gate.due(first), gate.due(two_days))
        self.assertTrue(gate.due('2026-10-12'))
        common.set_now('2026-10-13T21:01:00+00:00')
        self.assertTrue(gate.due())

    def test_units_and_installed_script_permissions(self):
        names = ('tick', 'donors', 'plan', 'monitor', 'autoreply', 'stats',
                 'summary', 'cleanup', 'auth-refresh')
        for name in names:
            with self.subTest(name=name):
                service = (common.CODE / 'deploy' / ('net-' + name + '.service')).read_text()
                timer = (common.CODE / 'deploy' / ('net-' + name + '.timer')).read_text()
                self.assertIn('User=root\nGroup=factory', service)
                self.assertIn('Nice=5', service)
                self.assertIn('StandardOutput=journal', service)
                self.assertIn('Europe/Moscow', timer)
                self.assertIn('WantedBy=timers.target', timer)
                self.assertNotIn('TOKEN=', service)
        installer = (common.CODE / 'deploy/install.sh').read_text()
        self.assertIn('install -m 0755 "$source_dir/bin/net"', installer)
        self.assertTrue((common.CODE / 'bin/net').read_text().startswith('#!/usr/bin/env python3\n'))


if __name__ == '__main__':
    unittest.main()
