"""No-network crash recovery tests: a submitted request is never paid twice."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from voice_worker import Worker


class WorkerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        config = Path(self.directory.name) / "config.json"
        config.write_text(json.dumps({"state_dir": self.directory.name}))
        self.worker = Worker(config)
        self.job = {"id": "test-job", "input_hash": "abc", "claim_token": "token", "state": "submitted"}
        self.calls = []
        self.generations = 0
        def rpc(action, **values):
            self.calls.append(action)
            return {"job": self.job if action == "claim" else {"result": {"ok": True}}}
        def generate(*args):
            self.generations += 1
            raise AssertionError("No repeated generation allowed")
        self.worker.rpc = rpc
        self.worker.generate = generate

    def tearDown(self):
        self.directory.cleanup()

    def test_lost_receipt_waits_for_review(self):
        self.assertEqual(self.worker.step(), "needs_review")
        self.assertEqual(self.generations, 0)
        self.assertEqual(self.calls, ["claim", "review"])

    def test_interrupted_request_not_resent(self):
        self.worker.journal("test-job", {"input_hash": "abc", "state": "request_started"})
        self.assertEqual(self.worker.step(), "needs_review")
        self.assertEqual(self.generations, 0)

    def test_upload_failure_reuses_saved_audio(self):
        audio = b"saved audio returned by provider"
        (self.worker.state / "test-job.mp3").write_bytes(audio)
        self.worker.journal("test-job", {"input_hash": "abc", "state": "audio_ready", "sha256": hashlib.sha256(audio).hexdigest()})
        original = self.worker.rpc
        def fail_upload(action, **values):
            if action == "complete":
                raise RuntimeError("connection_lost")
            return original(action, **values)
        self.worker.rpc = fail_upload
        with self.assertRaises(RuntimeError):
            self.worker.step()
        self.worker.rpc = original
        self.assertEqual(self.worker.step(), "succeeded")
        self.assertEqual(self.generations, 0)


class VoiceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        config = Path(self.directory.name) / 'config.json'
        config.write_text(json.dumps({'state_dir': self.directory.name, 'voice_id': 'accepted-voice'}))
        self.worker = Worker(config)
        self.worker.headers = Mock(return_value={'Content-Type': 'application/json'})
        self.worker.opener = MagicMock()
        response = self.worker.opener.open.return_value.__enter__.return_value
        response.status = 200
        response.headers = {'request-id': 'recorded-request'}
        response.read.return_value = b'recorded-audio' * 20
        self.settings = {'stability': 0.5, 'similarity_boost': 0.75, 'style': 0.5,
                         'speed': 1.0, 'use_speaker_boost': True}
        self.payload = {'text': 'Тест принятого голоса.', 'voice_id': 'accepted-voice',
                        'model_id': 'eleven_multilingual_v2', 'output_format': 'mp3_44100_128',
                        'contract_version': 2, 'voice_settings': self.settings}

    def tearDown(self):
        self.directory.cleanup()

    def test_exact_settings_sent_once_and_receipt_saved(self):
        self.worker.generate({'id': 'settings-test', 'payload': self.payload}, {'input_hash': 'sha'})
        self.worker.opener.open.assert_called_once()
        request = self.worker.opener.open.call_args.args[0]
        self.assertEqual(json.loads(request.data)['voice_settings'], self.settings)
        self.assertEqual(self.worker.journal('settings-test')['provider_request_id'], 'recorded-request')

    def test_unknown_contract_or_retiming_never_calls_provider(self):
        for payload in [dict(self.payload, contract_version=3),
                        dict(self.payload, voice_settings=dict(self.settings, speed=1.1))]:
            with self.assertRaises(RuntimeError):
                self.worker.generate({'id': 'invalid', 'payload': payload}, {})
        self.worker.opener.open.assert_not_called()
        self.worker.headers.assert_not_called()

    def test_legacy_contract_keeps_previous_body(self):
        self.worker.generate({'id': 'legacy', 'payload': dict(self.payload, contract_version=1)}, {})
        request = self.worker.opener.open.call_args.args[0]
        self.assertNotIn('voice_settings', json.loads(request.data))

    def test_eleven_v4_sends_only_frozen_settings(self):
        v4 = {'stability': 0.5, 'similarity_boost': 0.75}
        self.worker.generate({'id': 'v4', 'payload': dict(self.payload, model_id='eleven_v4', voice_settings=v4)},
                             {'input_hash': 'sha'})
        self.worker.opener.open.assert_called_once()
        body = json.loads(self.worker.opener.open.call_args.args[0].data)
        self.assertEqual(body['model_id'], 'eleven_v4')
        self.assertEqual(body['voice_settings'], v4)

    def test_eleven_v4_rejects_other_settings_or_legacy_contract(self):
        v4 = {'stability': 0.5, 'similarity_boost': 0.75}
        for payload in [dict(self.payload, model_id='eleven_v4', voice_settings=self.settings),
                        dict(self.payload, model_id='eleven_v4', voice_settings=dict(v4, stability=1.5)),
                        dict(self.payload, model_id='eleven_v4', voice_settings=dict(v4, stability=True)),
                        dict(self.payload, model_id='eleven_v4', voice_settings=v4, contract_version=1),
                        dict(self.payload, model_id='eleven_v3', voice_settings=v4)]:
            with self.assertRaises(RuntimeError):
                self.worker.generate({'id': 'invalid', 'payload': payload}, {})
        self.worker.opener.open.assert_not_called()


class PayloadRejectionTests(unittest.TestCase):
    """A payload the worker cannot send closes the server job instead of failing locally forever."""
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        config = Path(self.directory.name) / 'config.json'
        config.write_text(json.dumps({'state_dir': self.directory.name, 'voice_id': 'accepted-voice'}))
        self.worker = Worker(config)
        self.calls = []
        self.payload = {'text': 'Тест.', 'voice_id': 'accepted-voice', 'model_id': 'eleven_v5',
                        'output_format': 'mp3_44100_128', 'contract_version': 2,
                        'voice_settings': {'stability': 0.5, 'similarity_boost': 0.75}}
        def rpc(action, **values):
            self.calls.append((action, values.get('error_code')))
            return {'job': self.job} if action == 'claim' else {'ok': True}
        self.worker.rpc = rpc
        self.worker.generate = Mock(side_effect=AssertionError('No provider request allowed'))

    def tearDown(self):
        self.directory.cleanup()

    def test_claimed_job_is_rejected_before_begin(self):
        self.job = {'id': 'bad', 'input_hash': 'h', 'claim_token': 't', 'state': 'claimed', 'payload': self.payload}
        self.assertEqual(self.worker.step(), 'voice_unavailable')
        self.assertEqual(self.calls, [('claim', None), ('reject_preflight', 'unsupported_speech_payload')])
        self.assertEqual(self.worker.journal('bad')['state'], 'preflight_rejected')

    def test_job_begun_by_older_worker_is_closed_by_review(self):
        self.job = {'id': 'old', 'input_hash': 'h', 'claim_token': 't', 'state': 'submitted', 'payload': self.payload}
        self.worker.journal('old', {'state': 'prepared', 'input_hash': 'h', 'error_code': 'missing_local_receipt'})
        self.assertEqual(self.worker.step(), 'voice_unavailable')
        self.assertEqual(self.calls, [('claim', None), ('review', 'unsupported_speech_payload')])
        self.worker.generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
