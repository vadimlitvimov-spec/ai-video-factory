"""Provider monitoring and Windows quota sync, without network or credentials."""
import datetime as dt
import hashlib
import importlib.util
import io
import os
import unittest
from unittest.mock import MagicMock, Mock, patch

from network import common, provider_credits as providers, registry
from network.tests.util import NetTest


WORKER = common.CODE / 'voice' / 'voice_worker.py'


def worker_module():
    spec = importlib.util.spec_from_file_location('test_voice_worker', WORKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ProviderTests(NetTest):
    def setUp(self):
        super().setUp()
        self.real_query = providers.heygen_whoami
        self.heygen = patch.object(providers, 'heygen_whoami', return_value={
            'data': {'billing_type': 'subscription', 'subscription': {'credits': {
                'premium_credits': {'remaining': 1}, 'add_on_credits': {'remaining': 1}}}}})
        self.query = self.heygen.start()
        self.addCleanup(self.heygen.stop)
        # owner 2026-11-11: ChatGPT subscription dates — no real Codex logins or network in tests
        self.real_gpt = providers._gpt
        self.gpt = patch.object(providers, '_gpt', return_value=[])
        self.gpt.start()
        self.addCleanup(self.gpt.stop)

    def advance(self, **kwargs):
        common.set_now(common.now() + dt.timedelta(**kwargs))

    def catalog(self, minutes=0, status='ok'):
        common.write_json(common.VOICE_BRIDGE / 'catalog.json', {
            'status': status, 'observed_at': common.iso(common.now() - dt.timedelta(days=3)),
            'checked_at': common.iso(common.now() - dt.timedelta(minutes=minutes)), 'items': []})

    def subscription(self, count=950, limit=1000, hours=0, **extra):
        common.write_json(common.VOICE_BRIDGE / 'subscription.json', {
            'status': 'ok', 'character_count': count, 'character_limit': limit,
            'reported_at': common.iso(common.now() - dt.timedelta(hours=hours)), **extra})

    def voice(self, slug, state=None, age_days=1, bridge_id=None, text='x' * 700):
        directory = common.OBR_JOBS / slug
        identifier = bridge_id or slug
        take = {'bridge_id': identifier, 'requested_at': common.iso(
            common.now() - dt.timedelta(days=age_days))}
        if state:
            take['state'] = state
        if state == 'succeeded':
            take.update(completed_at=take['requested_at'], audio_sha256=slug, seconds=60)
            common.write_json(common.VOICE_BRIDGE / identifier / 'manifest.json', {
                'job_id': identifier, 'payload': {'text': text}, 'result': {'seconds': 60}})
        common.write_json(directory / 'paid' / 'voice.json', {'takes': [take]})
        return directory, take

    def avatar(self, directory, age_days=1, **extra):
        common.write_json(directory / 'paid' / 'avatar.json', {'takes': [{
            'state': 'succeeded', 'video_id': directory.name,
            'created_at': common.iso(common.now() - dt.timedelta(days=age_days)), **extra}]})

    def test_heygen_plan_and_renewal_day(self):
        self.query.return_value = {'data': {'subscription': {'plan': 'pro', 'credits': {
            'premium_credits': {'remaining': 5, 'resets_at': '2026-11-30T12:23:35Z'}}}}}
        result = providers.run()
        self.assertEqual((result['heygen']['plan'], result['heygen']['renews_at']), ('pro', '2026-11-30T12:23:35Z'))
        self.assertEqual(result['gpt'], [])

    def test_gpt_subscription_one_row_per_chatgpt_account(self):
        import base64, json, tempfile
        from pathlib import Path
        def jwt(claims):
            return 'h.' + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=') + '.s'
        now = int(common.now().timestamp())
        body = {'accounts': {'acc-1': {'account': {'plan_type': 'prolite'}, 'entitlement': {
            'has_active_subscription': True, 'renews_at': '2026-12-04T14:11:00+00:00', 'cancels_at': None,
            'expires_at': '2026-12-04T20:11:00+00:00', 'is_delinquent': False},
            'last_active_subscription': {'will_renew': True}}}}
        response = MagicMock()
        response.__enter__.return_value = io.BytesIO(json.dumps(body).encode())
        with tempfile.TemporaryDirectory() as tmp:
            for name, account, exp in (('codex-a', 'acc-1', now + 3600), ('codex-b', 'acc-1', now + 7200),
                                       ('codex-c', 'acc-2', now - 3600)):
                common.write_json(Path(tmp) / name / 'auth.json', {'tokens': {
                    'account_id': account, 'access_token': jwt({'exp': exp, 'n': name}),
                    'id_token': jwt({'email': account + '@example.com'})}})
            with patch.object(providers, 'CODEX_ROOT', Path(tmp)), \
                    patch.object(providers.urllib.request, 'urlopen', return_value=response) as opened:
                rows = {r['email']: r for r in self.real_gpt(common.now())}
                again = self.real_gpt(common.now())
        self.assertEqual(opened.call_count, 1)   # one request per ChatGPT account; the expired login is not asked
        token = opened.call_args[0][0].headers['Authorization'].split(' ')[1]
        self.assertEqual(providers._claims(token)['n'], 'codex-b')   # the freshest token of the account
        first = rows['acc-1@example.com']
        self.assertEqual((first['logins'], first['plan'], first['renews_at'], first['will_renew']),
                         (['codex-a', 'codex-b'], 'prolite', '2026-12-04T14:11:00+00:00', True))
        self.assertNotIn('error', first)
        self.assertEqual(rows['acc-2@example.com']['error'], 'login_expired')
        self.assertEqual(len(again), 2)
        self.assertNotIn('access_token', json.dumps(registry.kv_get('provider_credits:gpt')))
        self.assertNotIn('h.', json.dumps(registry.kv_get('provider_credits:gpt')))

    def test_balances_days_events_and_snapshot(self):
        directory, _ = self.voice('paid', 'succeeded')
        self.avatar(directory, audio_sha256='paid')
        self.subscription()
        self.catalog()
        result = providers.run()
        self.assertEqual(result, common.read_json(common.STATE / 'providers.json'))
        self.assertEqual(result['heygen']['remaining'], 2)
        self.assertEqual(result['heygen']['per_day'], 1)
        self.assertEqual(result['heygen']['days_left'], 2)
        self.assertTrue(result['heygen']['estimated'])
        self.assertEqual(result['elevenlabs']['per_day'], 100)
        self.assertEqual(result['elevenlabs']['days_left'], .5)
        events = registry.events()
        self.assertEqual({event['kind'] for event in events}, {'heygen_low', 'elevenlabs_low'})
        self.assertTrue(all(event['level'] == 'warn' for event in events))

    def test_window_takes_dedup_and_exact_cost(self):
        directory, _ = self.voice('recent', 'succeeded')
        self.avatar(directory, credits=14)
        duplicate, _ = self.voice('duplicate', 'succeeded', bridge_id='recent')
        self.avatar(duplicate, video_id='recent', credits=14)
        old, _ = self.voice('old', 'succeeded', age_days=8)
        self.avatar(old, age_days=8, credits=700)
        future, _ = self.voice('future', 'succeeded', age_days=-1)
        self.avatar(future, age_days=-1, credits=700)
        cancelled, _ = self.voice('cancelled', 'cancelled')
        self.avatar(cancelled, state='cancelled', credits=700)
        result = providers.run()
        self.assertEqual(result['heygen']['per_day'], 2)
        self.assertEqual(result['elevenlabs']['per_day'], 100)
        self.assertFalse(result['heygen']['estimated'])
        self.assertEqual(result['voice_worker']['waiting_jobs'], 0)

    def test_rate_limit_success_and_failure(self):
        providers.run()
        self.advance(minutes=59)
        providers.run()
        self.assertEqual(self.query.call_count, 1)
        self.advance(minutes=1)
        self.query.side_effect = RuntimeError('private error with fake credentials')
        result = providers.run()
        self.assertFalse(result['heygen']['ok'])
        self.assertNotIn('private', str(result))
        providers.run()
        self.assertEqual(self.query.call_count, 2)
        self.advance(hours=1)
        providers.run()
        self.assertEqual(self.query.call_count, 3)

    def test_low_dedup_rolling_day(self):
        directory, _ = self.voice('paid', 'succeeded')
        self.avatar(directory, credits=7)
        self.subscription()
        providers.run()
        self.advance(hours=23, minutes=59)
        self.subscription()
        providers.run()
        self.assertEqual(len(registry.events(kind='heygen_low')), 1)
        self.assertEqual(len(registry.events(kind='elevenlabs_low')), 1)
        self.advance(minutes=1)
        self.subscription()
        providers.run()
        self.assertEqual(len(registry.events(kind='heygen_low')), 2)
        self.assertEqual(len(registry.events(kind='elevenlabs_low')), 2)

    def test_worker_waits_threshold_and_two_hour_dedup(self):
        self.voice('one')
        self.voice('two', 'submitted')
        self.catalog(minutes=15)
        self.assertTrue(providers.run()['voice_worker']['ok'])
        self.advance(seconds=1)
        result = providers.run()
        self.assertFalse(result['voice_worker']['ok'])
        event = registry.events(kind='voice_worker_down')[0]
        self.assertEqual(event['level'], 'error')
        self.assertIn('Ждёт 2 ролика', event['message'])
        self.advance(hours=1, minutes=59)
        providers.run()
        self.assertEqual(len(registry.events(kind='voice_worker_down')), 1)
        self.advance(minutes=1)
        providers.run()
        events = registry.events(kind='voice_worker_down')
        self.assertEqual(len(events), 2)
        self.assertNotEqual(events[0]['dedup'], events[1]['dedup'])

    def test_missing_worker_no_jobs_and_missing_worker_with_jobs(self):
        result = providers.run()
        self.assertIsNone(result['voice_worker']['last_seen'])
        self.assertFalse(registry.events(kind='voice_worker_down'))
        self.voice('waiting')
        providers.run()
        self.assertEqual(len(registry.events(kind='voice_worker_down')), 1)

    def test_completion_and_cancelled_jobs_do_not_wait(self):
        directory, take = self.voice('complete')
        common.write_json(common.VOICE_BRIDGE / 'complete' / 'manifest.json',
                          {'result': {'seconds': 12}})
        self.voice('cancelled', 'cancelled')
        self.voice('review', 'needs_review')
        self.assertEqual(providers.run()['voice_worker']['waiting_jobs'], 0)
        self.assertFalse(registry.events(kind='voice_worker_down'))

    def test_unavailable_catalog_still_proves_worker_alive(self):
        self.voice('waiting')
        self.catalog(status='unavailable')
        self.assertTrue(providers.run()['voice_worker']['ok'])
        self.assertFalse(registry.events(kind='voice_worker_down'))

    def test_legacy_catalog_mtime_and_future_timestamp(self):
        path = common.VOICE_BRIDGE / 'catalog.json'
        common.write_json(path, {'items': []})
        os.utime(path, (common.now().timestamp() - 120,) * 2)
        self.assertEqual(providers.run()['voice_worker']['age_minutes'], 2)
        self.catalog(minutes=-100)
        self.assertFalse(providers.run()['voice_worker']['ok'])

    def test_invalid_missing_stale_and_reset_subscription(self):
        self.assertFalse(providers.run()['elevenlabs']['ok'])
        self.subscription(hours=3)
        result = providers.run()['elevenlabs']
        self.assertFalse(result['ok'])
        self.assertEqual(result['remaining'], 50)
        for extra in ({'character_count': True}, {'character_limit': -1},
                      {'status': 'unavailable'}, {'next_character_count_reset_unix': 1},
                      {'next_character_count_reset_unix': 'invalid'}):
            self.subscription(**extra)
            self.assertFalse(providers.run()['elevenlabs']['ok'])
        self.assertFalse(registry.events(kind='elevenlabs_low'))

    def test_no_usage_zero_balance_and_three_day_boundary(self):
        self.query.return_value = {'remaining_credits': 0}
        self.subscription(count=1000)
        result = providers.run()
        self.assertIsNone(result['heygen']['days_left'])
        self.assertEqual(len(registry.events(kind='heygen_low')), 1)
        self.assertEqual(len(registry.events(kind='elevenlabs_low')), 1)
        directory, _ = self.voice('paid', 'succeeded')
        self.avatar(directory, credits=7)
        self.advance(hours=1)
        self.query.return_value = {'remaining_credits': 3}
        result = providers.run()
        self.assertEqual(result['heygen']['days_left'], 3)
        self.assertEqual(len(registry.events(kind='heygen_low')), 1)

    def test_unknown_wallet_is_not_credits_and_malformed_files(self):
        self.query.return_value = {'data': {'wallet': {'currency': 'usd', 'remaining_balance': 12}}}
        common.write_json(common.VOICE_BRIDGE / 'subscription.json', [])
        common.write_json(common.VOICE_BRIDGE / 'catalog.json', [])
        common.write_json(common.OBR_JOBS / 'bad' / 'paid' / 'avatar.json', {'takes': [None, 'bad']})
        result = providers.run()
        self.assertFalse(result['heygen']['ok'])
        self.assertFalse(result['elevenlabs']['ok'])
        self.assertFalse(registry.events())

    def test_narration_fallback_requires_matching_hash(self):
        directory, take = self.voice('receipt', 'succeeded', text='not used')
        (common.VOICE_BRIDGE / 'receipt' / 'manifest.json').unlink()
        raw = '  Привет!  '.encode()
        common.write_text(directory / 'script' / 'narration.txt', raw.decode())
        take['text_sha256'] = hashlib.sha256(raw).hexdigest()
        common.write_json(directory / 'paid' / 'voice.json', {'takes': [take]})
        self.assertEqual(providers.run()['elevenlabs']['per_day'], 1)
        common.write_text(directory / 'script' / 'narration.txt', 'changed')
        self.assertEqual(providers.run()['elevenlabs']['per_day'], 0)

    def test_heygen_command_only_whoami(self):
        for uid in (0, 1000):
            with patch.object(providers.os, 'geteuid', return_value=uid), patch.object(
                    providers.subprocess, 'run', return_value=Mock(
                        returncode=0, stdout=b'{"ok":true,"remaining_credits":4}')) as command:
                self.assertEqual(self.real_query()['remaining_credits'], 4)
            args = command.call_args.args[0]
            self.assertEqual(args[-2:], [str(common.OBR_CODE / 'tools' / 'heygen.py'), 'whoami'])
            if uid == 0:
                self.assertEqual(args[:4], ['runuser', '-u', 'factory', '--'])
            else:
                self.assertNotIn('runuser', args)


@unittest.skipUnless(WORKER.is_file(), 'the voice worker runs on the laptop; this install has no voice/')
class WorkerSubscriptionTests(NetTest):
    def setUp(self):
        super().setUp()
        self.module = worker_module()
        self.worker = self.module.Worker.__new__(self.module.Worker)
        self.worker.headers = Mock(return_value={'xi-api-key': 'fake'})
        self.worker.rpc = Mock(return_value={'ok': True})
        self.worker.opener = Mock()
        self.response = io.BytesIO(b'{"character_count":10,"character_limit":100,"email":"private"}')
        self.response.status = 200
        self.worker.opener.open.return_value = self.response

    def test_parser_allowlist_and_nullable_reset(self):
        value = self.module.parse_subscription({
            'character_count': 10, 'character_limit': 100,
            'next_character_count_reset_unix': 1800000000, 'invoices': ['private']})
        self.assertEqual(set(value), {'character_count', 'character_limit',
                                     'next_character_count_reset_unix'})
        self.assertEqual(value['character_count'], 10)
        value = self.module.parse_subscription({'character_count': 110, 'character_limit': 100})
        self.assertIsNone(value['next_character_count_reset_unix'])
        for data in ([], {}, {'character_count': True, 'character_limit': 100},
                     {'character_count': -1, 'character_limit': 100},
                     {'character_count': 1, 'character_limit': 100, 'next_character_count_reset_unix': 'bad'}):
            with self.assertRaises(ValueError):
                self.module.parse_subscription(data)

    def test_get_and_hourly_throttle(self):
        with patch.object(self.module.time, 'monotonic', side_effect=[0, 3599, 3600]):
            self.worker.sync_subscription()
            self.worker.sync_subscription()
            self.assertEqual(self.worker.opener.open.call_count, 1)
            self.worker.opener.open.return_value = io.BytesIO(
                b'{"character_count":20,"character_limit":100}')
            self.worker.opener.open.return_value.status = 200
            self.worker.sync_subscription()
        self.assertEqual(self.worker.opener.open.call_count, 2)
        request = self.worker.opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), 'GET')
        self.assertEqual(request.full_url, 'https://api.elevenlabs.io/v1/user/subscription')
        action = self.worker.rpc.call_args
        self.assertEqual(action.args, ('publish_subscription',))
        self.assertNotIn('email', action.kwargs)
        self.assertEqual(action.kwargs['character_count'], 20)

    def test_failures_old_server_do_not_break_speech(self):
        self.worker.opener.open.side_effect = RuntimeError('private provider message')
        self.worker.rpc.side_effect = RuntimeError('server_rejected_unknown_action')
        with self.assertLogs(level='WARNING') as logs:
            self.worker.sync_subscription(force=True)
        self.assertNotIn('private', str(logs.output))
        self.assertEqual(self.worker.rpc.call_args.kwargs, {'status': 'unavailable'})

    def test_after_job_and_idle_and_error(self):
        self.worker.sync_subscription = Mock()
        self.worker.sync_voice_catalog = Mock()
        def job():
            self.worker._subscription_job = True
            return 'succeeded'
        self.worker._step = job
        self.assertEqual(self.worker.step(), 'succeeded')
        self.worker.sync_subscription.assert_called_with(force=True)
        self.worker.sync_voice_catalog.assert_called_once()
        self.worker._step = lambda: 'idle'
        self.assertEqual(self.worker.step(), 'idle')
        self.worker.sync_subscription.assert_called_with(force=False)
        def failure():
            self.worker._subscription_job = True
            raise RuntimeError('job_failed')
        self.worker._step = failure
        with self.assertRaises(RuntimeError):
            self.worker.step()
        self.worker.sync_subscription.assert_called_with(force=True)
