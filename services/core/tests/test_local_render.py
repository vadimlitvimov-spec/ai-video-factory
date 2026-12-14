"""No credentials or real network requests are required."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import httpx

from controlroom import local_render as renderer
from controlroom.local_render import speech


class LocalRenderTests(unittest.TestCase):
    def test_sentences_and_scene_order(self):
        parts = renderer.plan("")
        self.assertEqual(renderer.DEMO_TEXT, " ".join(line for line, _ in parts))
        self.assertEqual([motif for _, motif in parts], list(renderer.MOTIFS))
        sentence = "Этот пример длиннее одной реплики, но все слова должны остаться в исходном порядке."
        parts = renderer.plan("", [{"text": sentence, "motif": "wave"}])
        self.assertEqual(sentence, " ".join(line for line, _ in parts))
        self.assertTrue(all(len(line) <= 43 and motif == "wave" for line, motif in parts))

    def test_bad_inputs_do_not_trigger_charges(self):
        with patch.object(speech.httpx, "stream") as api, tempfile.TemporaryDirectory() as d:
            for text in ["!!!", "словo " * 300, "a" * 60, "А. " * 65]:
                with self.assertRaises(ValueError):
                    renderer.render(Path(d), text, voice_id="test")
            for scenes in [[], [{}], [{"text": "Голос", "motif": "unknown"}], [{"text": "А"}] * 25]:
                with self.assertRaises(ValueError):
                    renderer.plan("", scenes)
            api.assert_not_called()

    @patch.dict(os.environ, {"ELEVENLABS_API_KEY": "test-key"})
    def test_provider_reuses_receipt_and_does_not_retry_lost_request(self):
        with tempfile.TemporaryDirectory() as d, patch.object(speech.httpx, "stream") as api:
            api.return_value.__enter__.return_value = httpx.Response(200, json={"result": "ok"})
            for _ in range(2):
                self.assertEqual(speech._paid_response(Path(d), "Слова", "myVoice"), {"result": "ok"})
            self.assertEqual(api.call_count, 1)
            self.assertFalse(api.call_args.kwargs["follow_redirects"])
        with tempfile.TemporaryDirectory() as d, patch.object(speech.httpx, "stream") as api:
            api.side_effect = httpx.ReadTimeout("private metadata")
            for _ in range(2):
                with self.assertRaises(RuntimeError) as err:
                    speech._paid_response(Path(d), "Слова", "myVoice")
                self.assertNotIn("private metadata", str(err.exception))
            self.assertEqual(api.call_count, 1)

    def test_fails_if_voice_is_missing(self):
        fake = subprocess.CompletedProcess([], 0, stdout=json.dumps({"streams": []}))
        with patch.object(subprocess, "run", return_value=fake), self.assertRaises(RuntimeError):
            renderer._check_video(Path("missing.mp4"), 30)

    @unittest.skipUnless(all(shutil.which(x) for x in ("ffmpeg", "ffprobe", "espeak-ng")),
                         "Full Linux installation required")
    def test_offline_voice_and_mp4(self):
        stages = []
        with tempfile.TemporaryDirectory() as d, patch.object(speech.httpx, "stream") as api:
            target = renderer.render(Path(d), "Привет! Голос на месте.", progress=stages.append)
            api.assert_not_called()
            self.assertEqual(target.name, "final.mp4")
            self.assertGreater(target.stat().st_size, 5000)
            self.assertEqual(stages[-1], "Проверка MP4")
            old = target.read_bytes()
            with patch.object(renderer, "_check_video", side_effect=RuntimeError), self.assertRaises(RuntimeError):
                renderer.render(Path(d), "Другой текст.")
            self.assertEqual(target.read_bytes(), old)
