"""Run the host wizard against synthetic files only, without an installed application."""
from contextlib import redirect_stderr, redirect_stdout
import getpass
import importlib.util
import io
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings

SCRIPT = Path(__file__).resolve().parents[3] / 'scripts' / 'connect.py'
spec = importlib.util.spec_from_file_location('host_connect', SCRIPT)
connect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(connect)


class ConnectSetupTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = self.root / '.env'
        self.example = self.root / '.env.example'
        self.template = b'# local\r\nNET_DRY_RUN=1\r\nOPENAI_API_KEY=\r\nOPENAI_MODEL=\r\n'
        self.example.write_bytes(self.template)
        self.enterContext(patch.object(connect, 'ROOT', self.root))
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(redirect_stderr(self.output))

    def run_wizard(self, answers, hidden, args=()):
        with patch.object(sys, 'argv', ['connect.py', *args]), patch('builtins.input', side_effect=answers), \
                patch.object(getpass, 'getpass', side_effect=hidden) as secrets:
            code = connect.main()
        return code, secrets.call_count

    def test_create_and_update_multiple_providers_in_one_session(self):
        code, count = self.run_wizard(['1', 'writer-one', 'Gemini', 'writer-two', 'anthropic', 'writer-three',
                                       'ElevenLabs', 'voice_123', ''], ['private-key-' + str(i) for i in range(4)])
        self.assertEqual((code, count), (0, 4))
        raw = self.env.read_bytes()
        self.assertTrue(raw.startswith(b'# local\r\nNET_DRY_RUN=1\r\n'))
        self.assertNotIn(b'\n', raw.replace(b'\r\n', b''))
        for i, provider in enumerate(('OPENAI', 'GEMINI', 'ANTHROPIC', 'ELEVENLABS')):
            self.assertIn(f'{provider}_API_KEY=private-key-{i}'.encode(), raw)
        self.assertIn(b'OPENAI_MODEL=writer-one', raw)
        self.assertIn(b'GEMINI_MODEL=writer-two', raw)
        self.assertIn(b'ANTHROPIC_MODEL=writer-three', raw)
        self.assertIn(b'ELEVENLABS_DEFAULT_VOICE_ID=voice_123', raw)
        self.assertEqual(self.example.read_bytes(), self.template)
        self.assertEqual(set(self.root.iterdir()), {self.env, self.example})
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(self.env.stat().st_mode), 0o600)
        for value in ('private-key', 'writer-one', 'voice_123'):
            self.assertNotIn(value, self.output.getvalue())

    def test_keep_existing_values_and_unrelated_bytes(self):
        before = ('\ufeff# Текст\r\nexport OPENAI_API_KEY="existing" # note\r\n'
                  'OPENAI_MODEL=old  # keep\nOTHER="unrelated text"').encode()
        self.env.write_bytes(before)
        self.assertEqual(self.run_wizard(['OpenAI', 'new', '1', '', ''], ['', '  ']), (0, 2))
        self.assertEqual(self.env.read_bytes(), before.replace(b'=old ', b'=new '))
        self.assertNotIn('existing', self.output.getvalue())
        with patch.object(connect.os, 'replace') as replace:
            self.run_wizard(['1', '', ''], [''])
            replace.assert_not_called()

    def test_oauth_only_persists_app_settings(self):
        responses = ['YouTube', 'desktop.apps.googleusercontent.com', 'http://localhost:49197/',
                     'Instagram', '12345678', 'https://app.example.org/callback', '']
        self.assertEqual(self.run_wizard(responses, ['google-private', 'meta-private']), (0, 2))
        data = self.env.read_text(encoding='utf-8')
        for line in ('YOUTUBE_CLIENT_ID=desktop.apps.googleusercontent.com', 'YOUTUBE_CLIENT_SECRET=google-private',
                     'YOUTUBE_REDIRECT_URI=http://localhost:49197/', 'INSTAGRAM_CLIENT_ID=12345678',
                     'INSTAGRAM_CLIENT_SECRET=meta-private', 'INSTAGRAM_REDIRECT_URI=https://app.example.org/callback',
                     'NET_DRY_RUN=1'):
            self.assertIn(line, data.splitlines())
        self.assertNotIn('private', self.output.getvalue())

    def test_multiline_values_are_not_config_and_duplicates_are_rejected(self):
        prefix = b'OTHER="two lines\nGEMINI_MODEL=inside\n"\n'
        self.env.write_bytes(prefix + b'GEMINI_MODEL= # note\n')
        connect.update(self.root, {'GEMINI_MODEL': 'outside'})
        self.assertEqual(self.env.read_bytes(), prefix + b'GEMINI_MODEL= outside # note\n')
        duplicate = b'GEMINI_MODEL=one\nGEMINI_MODEL=two\n'
        self.env.write_bytes(duplicate)
        with self.assertRaises(connect.SetupError):
            connect.update(self.root, {'GEMINI_MODEL': 'three'})
        self.assertEqual(self.env.read_bytes(), duplicate)

    def test_reject_unsafe_values_without_writing(self):
        for key, value in (('GEMINI_API_KEY', 'a\nB=x'), ('OPENAI_MODEL', '$(whoami)'),
                           ('YOUTUBE_CLIENT_SECRET', '$' + '{OTHER}'), ('OPENAI_API_KEY', 'secret;command'),
                           ('YOUTUBE_REDIRECT_URI', 'http://other.example/'),
                           ('INSTAGRAM_REDIRECT_URI', 'http://example.org'),
                           ('INSTAGRAM_REDIRECT_URI', 'https://user@example.org'),
                           ('INSTAGRAM_REDIRECT_URI', 'https://example.org/?code=x'),
                           ('ANTHROPIC_MODEL', '../file'), ('NET_DRY_RUN', '0')):
            with self.subTest(key=key), self.assertRaises(connect.SetupError):
                connect.update(self.root, {key: value})
        self.assertFalse(self.env.exists())
        self.assertEqual(self.run_wizard(['2', '', ''], ['private-unsafe$test', '']), (0, 2))
        self.assertNotIn('private-unsafe', self.output.getvalue())
        self.assertFalse(self.env.exists())

    def test_refuse_arguments_and_unsafe_input_fallback(self):
        self.assertEqual(self.run_wizard([], [], ['private-arg']), (2, 0))

        def no_tty(prompt):
            warnings.warn('terminal not available', getpass.GetPassWarning)

        self.assertEqual(self.run_wizard(['1'], no_tty), (1, 1))
        self.assertNotIn('private-arg', self.output.getvalue())
        self.assertFalse(self.env.exists())

    def test_cancel_or_write_failure_leaves_previous_file_intact(self):
        self.env.write_bytes(self.template)
        self.assertEqual(self.run_wizard(['1', KeyboardInterrupt], ['new-private']), (1, 1))
        with patch.object(connect.os, 'replace', side_effect=OSError('private-error')):
            self.assertEqual(self.run_wizard(['1', 'model'], ['new-private']), (1, 1))
        self.assertEqual(self.env.read_bytes(), self.template)
        self.assertEqual(set(self.root.iterdir()), {self.env, self.example})
        self.assertNotIn('private', self.output.getvalue())
