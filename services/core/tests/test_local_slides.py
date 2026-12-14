"""Static and animated output remains readable by the original carousel panel."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from controlroom.local_slides import MAX_CARDS, SECONDS, _cards, render_slides


class LocalSlidesTests(unittest.TestCase):
    def test_long_script_preserves_words_and_limit(self):
        narration = ("Мы проверяем карусель. " * 47).strip()
        cards = _cards({"title": "Проверка", "narration": narration, "scenes": None})
        self.assertEqual(len(cards), MAX_CARDS)
        self.assertEqual(cards[0][0], "Проверка")
        self.assertEqual(" ".join(line for line, _ in cards[1:]), narration)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "FFmpeg installation required")
    def test_carousel_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            spec = {"title": "Первая карусель", "narration": "Готово!",
                    "scenes": [{"text": "Готово!", "motif": "wave"}]}
            out = render_slides(d, spec)
            slides = json.loads((d / "slides.json").read_text(encoding="utf-8"))["slides"]
            self.assertEqual(slides[0], {"type": "cover", "lines": [{"t": "Первая карусель"}]})
            self.assertEqual(len(slides), 2)
            self.assertEqual((d / "caption.md").read_bytes(), (out / "caption.md").read_bytes())
            self.assertTrue((out / "all-slides.jpg").is_file())
            for i in [1, 2]:
                with Image.open(out / f"slide-{i:02d}.png") as png:
                    self.assertEqual(png.size, (1080, 1350))
                self.assertTrue((out / f"slide-{i:02d}.mp4").is_file())
            probe = subprocess.check_output([
                "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out / "preview-all.mp4")
            ])
            stream = json.loads(probe)["streams"][0]
            self.assertEqual((stream["width"], stream["height"]), (1080, 1350))
            self.assertAlmostEqual(float(stream["duration"]), SECONDS * len(slides), delta=0.1)
