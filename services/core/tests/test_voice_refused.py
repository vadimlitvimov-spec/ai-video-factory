"""ElevenLabs refused the voice (HTTP 401 — credits ran out), owner 2026-12-06: a clear stop text, «Продолжить» orders
the same text again under a new bridge id. Run as factory:
PYTHONPATH=/opt/video-factory-own-broll/tools python3 -m unittest test_voice_refused"""
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import obr
import launcher


class Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeDB:
    """voice_bridge.jobs in memory: the three statements cmd_voice_retry sends."""
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        s = ' '.join(sql.split())
        if s.startswith('SELECT'):
            row = self.rows.get(params[0])
            return Result(dict(row) if row else None)
        if s.startswith('UPDATE'):
            self.rows[params[1]]['input_hash'] = params[0]
            return Result(None)
        if s.startswith('INSERT'):
            new_id, ih, payload = params
            for row in self.rows.values():
                if row['input_hash'] == ih:
                    return Result({'id': row['id'], 'state': row['state']})
            self.rows[new_id] = {'id': new_id, 'input_hash': ih, 'payload': payload.obj, 'state': 'queued',
                                 'error_code': None}
            return Result({'id': new_id, 'state': 'queued'})
        raise AssertionError(s)


class VoiceRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.jobs = Path(self.tmp.name)
        self.slug = 'net-20261208-creator-alpha-video-9'
        self.d = self.jobs / self.slug
        for sub in ('paid', 'voice'):
            (self.d / sub).mkdir(parents=True)
        (self.d / 'job.json').write_text('{}')
        (self.d / 'log.jsonl').write_text('')
        self.old = uuid.uuid4()
        self.rows = {self.old: {'id': self.old, 'input_hash': 'h' * 64, 'payload': {'text': 'x'},
                                'state': 'needs_review', 'error_code': 'provider_http_401'}}
        (self.d / 'paid' / 'voice.json').write_text(json.dumps({'takes': [
            {'input_hash': 'h' * 64, 'bridge_id': str(self.old), 'bridge_state_at_submit': 'queued'}]}))
        mock.patch.object(obr, 'JOBS', self.jobs).start()
        # the database driver and the factory settings live in /opt/video-factory/venv: stand-ins, so the suite runs
        # under the system python3 as well
        mock.patch.dict(sys.modules, {
            'psycopg': SimpleNamespace(connect=lambda *a, **k: FakeDB(self.rows)),
            'psycopg.rows': SimpleNamespace(dict_row=None),
            'psycopg.types.json': SimpleNamespace(Jsonb=lambda value: SimpleNamespace(obj=value)),
            'factory.config': SimpleNamespace(SETTINGS=SimpleNamespace(dsn='')),
        }).start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def retry(self):
        return obr.cmd_voice_retry(SimpleNamespace(slug=self.slug))

    def test_refused_take_gets_a_new_job(self):
        out = self.retry()
        self.assertEqual(len(out['retried']), 1)
        take = json.loads((self.d / 'paid' / 'voice.json').read_text())['takes'][0]
        new = uuid.UUID(take['bridge_id'])
        self.assertNotEqual(new, self.old)
        self.assertEqual(self.rows[new]['state'], 'queued')
        self.assertEqual(self.rows[new]['input_hash'], 'h' * 64)
        self.assertEqual(self.rows[new]['payload'], {'text': 'x'})
        self.assertTrue(self.rows[self.old]['input_hash'].startswith('h' * 64 + ':refused-provider_http_401-'))
        self.assertEqual(self.rows[self.old]['state'], 'needs_review')
        self.assertEqual(take['refused'][0]['bridge_id'], str(self.old))
        self.assertIn('voice-retry', (self.d / 'log.jsonl').read_text())
        # a second «Продолжить» finds the new job waiting and leaves it alone
        self.assertEqual(self.retry()['retried'], [])

    def test_ambiguous_failure_is_not_repeated(self):
        self.rows[self.old]['error_code'] = 'uncertain_provider_result'
        self.assertEqual(self.retry()['retried'], [])
        self.assertEqual(len(self.rows), 1)

    def test_voiced_order_is_left_alone(self):
        (self.d / 'voice' / 'narration.mp3').write_bytes(b'mp3')
        self.assertEqual(self.retry()['retried'], [])
        self.assertEqual(len(self.rows), 1)

    def test_half_done_retry_reuses_the_new_job(self):
        # the database got the new job, the ledger did not: the next «Продолжить» finds it instead of a duplicate
        self.rows[self.old]['input_hash'] = 'h' * 64 + ':refused-provider_http_401-20261206T100000Z'
        other = uuid.uuid4()
        self.rows[other] = {'id': other, 'input_hash': 'h' * 64, 'payload': {'text': 'x'}, 'state': 'queued',
                            'error_code': None}
        self.retry()
        take = json.loads((self.d / 'paid' / 'voice.json').read_text())['takes'][0]
        self.assertEqual(take['bridge_id'], str(other))
        self.assertEqual(len(self.rows), 2)


class StopText(unittest.TestCase):
    def test_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / 'subscription.json'
            sub.write_text(json.dumps({'character_count': 327914, 'character_limit': 327950,
                                       'next_character_count_reset_unix': 1796728311,
                                       'reported_at': '2026-12-06T09:39:20+00:00', 'status': 'ok'}))
            with mock.patch.object(obr, 'VOICE_SUBSCRIPTION', sub):
                text = obr.voice_review_text('provider_http_401')
        self.assertIn('кончились кредиты', text)
        self.assertIn('provider_http_401', text)          # order_repair.VOICE_CREDITS finds it
        self.assertIn('свободно 36 кредитов', text)
        self.assertIn('(06.12 12:39 МСК)', text)
        self.assertIn('сброс лимита 08.12 14:11 МСК', text)
        self.assertIn('«Продолжить»', text)

    def test_without_subscription(self):
        with mock.patch.object(obr, 'VOICE_SUBSCRIPTION', Path('/nonexistent/subscription.json')):
            self.assertNotIn('свободно', obr.voice_review_text('provider_http_401'))

    def test_ambiguous_keeps_the_old_text(self):
        self.assertIn('Повторно не заказывать', obr.voice_review_text('uncertain_provider_result'))


class Resume(unittest.TestCase):
    def test_resume_asks_for_the_voice_retry_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            slug = 'net-20261208-creator-alpha-video-9'
            d = Path(tmp) / slug
            (d / 'agent').mkdir(parents=True)
            (d / 'job.json').write_text('{}')
            calls = []
            with mock.patch.object(launcher, 'JOBS', Path(tmp)), \
                    mock.patch.object(launcher, 'as_factory', side_effect=lambda args, **k: calls.append(args[1:]) or {}), \
                    mock.patch.object(launcher, 'agent_started', return_value=True), \
                    mock.patch.object(launcher, 'launch', side_effect=lambda *a: calls.append(('launch', a[1])) or {}):
                launcher.resume_order(slug, 'дальше')
        self.assertEqual(calls, [['voice-retry', slug], ('launch', 'resume')])

    def test_retry_failure_does_not_stop_resume(self):
        with mock.patch.object(launcher, 'as_factory', side_effect=launcher.Fail('obr: boom')):
            self.assertIsNone(launcher.retry_refused_voice('net-20261208-creator-alpha-video-9'))


if __name__ == '__main__':
    unittest.main()
