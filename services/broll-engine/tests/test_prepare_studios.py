"""Installer tests never run npm, touch live studio paths, or connect to a network."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/prepare-studios.py"
MODULE = importlib.util.spec_from_file_location("prepare_studios", SCRIPT)
installer = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(installer)


class TestStudios(unittest.TestCase):
    def test_assets_and_repeat(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(installer, "sounds"), patch.object(installer.subprocess, "run") as call:
            root = Path(temp)
            (root / "skill-studio").mkdir()
            installer.prepare(root)
            self.assertEqual(call.call_count, 4)
            self.assertIn("--ignore-scripts", call.call_args_list[0].args[0])
            self.assertTrue((root / "skill-studio/segments.ts").is_file())
            self.assertTrue((root / "skill-studio/.whisper/bin/python").is_file())
            self.assertEqual(len(list((root / "skill-studio/public/crabs").glob("*.png"))), 6)
            asset = root / "kinetic-studio/public/assets/stickers/claude_star3d.png"
            with Image.open(asset) as image:
                self.assertEqual(image.size, (512, 512))
            installer.prepare(root)
            self.assertEqual(call.call_count, 4)

    def test_populated_or_linked_folders_are_never_touched(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(installer.subprocess, "run") as call:
            root = Path(temp)
            (root / "skill-studio").mkdir()
            existing = root / "skill-studio/src"
            existing.write_text("owner", encoding="utf-8")
            (root / "kinetic-studio").symlink_to(root / "absent", target_is_directory=True)
            installer.prepare(root)
            self.assertEqual(existing.read_text(encoding="utf-8"), "owner")
            self.assertFalse((root / "absent").exists())
            call.assert_not_called()

    def test_partial_install_is_not_promoted(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(installer, "sounds"), patch.object(installer.subprocess, "run", side_effect=OSError):
            root = Path(temp)
            with self.assertRaises(OSError):
                installer.prepare(root)
            self.assertEqual(list(root.iterdir()), [])
