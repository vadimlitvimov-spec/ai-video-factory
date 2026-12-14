"""Exercise the local writer without credentials, network or external tools."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from controlroom import local_script as script


class LocalScriptTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.client = self.enterContext(patch.object(script.httpx, "Client"))
        self.post = self.client.return_value.__enter__.return_value.post
        self.run = self.enterContext(patch.object(script.subprocess, "run"))

    def test_writer_requests_and_saved_results(self):
        scenes = [{"text": "Первая фраза.", "motif": "wave"}, {"text": "Вторая.", "motif": "play"}]
        raw = json.dumps({"title": "Сценарий", "scenes": scenes}, ensure_ascii=False)
        cases = {
            "openai": ("https://api.openai.com/v1/chat/completions", "Authorization", "Bearer test-key",
                       {"choices": [{"message": {"content": raw}}]}),
            "gemini": ("https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent",
                       "x-goog-api-key", "test-key", {"candidates": [{"content": {"parts": [{"text": raw}]}}]}),
            "anthropic": ("https://api.anthropic.com/v1/messages", "x-api-key", "test-key",
                          {"content": [{"text": raw}]}),
        }
        for name, (url, header, auth, response) in cases.items():
            with self.subTest(writer=name):
                order = self.root / name
                order.mkdir()
                os.environ[name.upper() + "_API_KEY"] = "test-key"
                os.environ[name.upper() + "_MODEL"] = "test-model"
                payload = {"writer": name, "text": "Исходная тема"}
                script.validate(payload)
                self.post.reset_mock()
                self.post.return_value = httpx.Response(200, request=httpx.Request("POST", url), json=response)
                expected = {"title": "Сценарий", "narration": "Первая фраза. Вторая.", "scenes": scenes}
                self.assertEqual(script.plan(order, payload), expected)
                self.assertEqual(script.plan(order, payload), expected)
                self.post.assert_called_once()
                self.assertEqual(self.post.call_args.args, (url,))
                self.assertEqual(self.post.call_args.kwargs["headers"][header], auth)
                body = self.post.call_args.kwargs["json"]
                if name == "gemini":
                    prompt = body["contents"][0]["parts"][0]["text"]
                else:
                    self.assertEqual(body["model"], "test-model")
                    prompt = body["messages"][0]["content"]
                self.assertIn(payload["text"], prompt)
                saved = order / "script" / "script.json"
                self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), expected)

    def test_timeout_blocks_another_paid_request(self):
        os.environ.update(OPENAI_API_KEY="test-key", OPENAI_MODEL="test-model")
        self.post.side_effect = httpx.ReadTimeout("private details")
        payload = {"writer": "openai", "text": "Тема"}
        with self.assertRaises(script.OrderError) as error:
            script.plan(self.root, payload)
        self.assertNotIn("private details", str(error.exception))
        with self.assertRaisesRegex(script.OrderError, "уже отправлялся"):
            script.plan(self.root, payload)
        self.post.assert_called_once()
        self.assertFalse((self.root / "script" / "script.json").exists())

    def test_empty_settings_reject_paid_writers(self):
        self.assertEqual(script.writers(), [])
        for name in ("openai", "gemini", "anthropic"):
            with self.subTest(writer=name), self.assertRaises(ValueError):
                script.validate({"writer": name, "text": "Тема"})
        self.client.assert_not_called()
        self.run.assert_not_called()

    def test_manual_text_is_offline(self):
        payload = {"title": "Мой ролик", "text": "  Готовый текст.  "}
        script.validate(payload)
        self.assertEqual(script.plan(self.root, payload),
                         {"title": "Мой ролик", "narration": "Готовый текст.", "scenes": None})
        self.client.assert_not_called()
        self.run.assert_not_called()

    def test_public_description_without_download_or_account(self):
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        data = {"title": "  Название  ", "description": "Суть\nролика. https://example.org/"}
        self.run.return_value.stdout = json.dumps(data).encode()
        result = script.plan(self.root, {"url": url, "cta": "Попробуйте!"})
        self.assertEqual(result["title"], "Название")
        self.assertEqual(result["narration"], "Название. Суть ролика. Попробуйте!")
        self.run.assert_called_once()
        cmd = self.run.call_args.args[0]
        self.assertEqual(cmd[-2:], ["--", url])
        self.assertIn("--ignore-config", cmd)
        self.assertIn("--skip-download", cmd)
        self.assertFalse(any(arg.startswith("--cookies") for arg in cmd))
        self.client.assert_not_called()
