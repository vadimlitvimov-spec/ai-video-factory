"""Offline validation of lock capture and warm-runtime version checks."""
import ast
import contextlib
import copy
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.capture_dependency_lock import build_lock, main, write_json


ROOT = Path(__file__).resolve().parents[1]


class DependencyLockTests(unittest.TestCase):
    def setUp(self):
        self.pins = json.loads((ROOT / "deploy/pins.json").read_text(encoding="utf-8"))
        lines = self.pins["python_packages"][:]
        lines[0] = "torch==2.8.0+cu128"
        self.snapshot = {
            "bootstrap_status": "running", "environment_ready": True,
            "pinned_image": self.pins["image"],
            "components": {name: {"commit": self.pins[name]["commit"], "expected_commit": self.pins[name]["commit"]}
                           for name in ("comfyui", "hunyuan3")},
            "versions": {"python": "3.11.13", "torch": "2.8.0+cu128"},
            "environment_freeze": "\n".join(lines) + "\n", "freeze_omitted_line_count": 0,
        }

    @unittest.skipIf(os.name == "nt", "Linux deployment permissions")
    def test_applied_pins_are_readable_by_service_and_snapshot_stays_private(self):
        with tempfile.TemporaryDirectory() as directory:
            pins = Path(directory) / "pins.json"
            snapshot = Path(directory) / "runtime.json"
            write_json(pins, self.pins)
            write_json(snapshot, self.snapshot)
            with patch.object(sys, "argv", ["capture_dependency_lock.py", str(snapshot), "--pins", str(pins), "--apply"]), contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertEqual(pins.stat().st_mode & 0o777, 0o644)
            self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)
            self.assertIn("dependency_lock", json.loads(pins.read_text()))

    def test_capture_preserves_cuda_version_and_requires_matching_runtime(self):
        lock = build_lock(self.snapshot, self.pins)
        self.assertEqual(lock["python"], "3.11")
        self.assertIn("torch==2.8.0+cu128", lock["requirements"])
        self.assertEqual(len(lock["requirements"]), len(self.pins["python_packages"]))
        for change in ({"pinned_image": "another-image"}, {"freeze_omitted_line_count": 1}, {"environment_ready": False}):
            with self.assertRaises(ValueError):
                build_lock({**self.snapshot, **change}, self.pins)

    def test_capture_rejects_revision_drift_version_drift_and_arbitrary_requirements(self):
        candidates = []
        candidate = copy.deepcopy(self.snapshot)
        candidate["components"]["comfyui"]["commit"] = "f" * 40
        candidates.append(candidate)
        candidate = copy.deepcopy(self.snapshot)
        candidate["environment_freeze"] = candidate["environment_freeze"].replace("numpy==2.2.6", "numpy==2.2.5")
        candidates.append(candidate)
        candidates.append({**self.snapshot, "environment_freeze": self.snapshot["environment_freeze"] + "secret @ https://private.example/\n"})
        candidates.append({**self.snapshot, "environment_freeze": self.snapshot["environment_freeze"] + "Torch==2.8.0+cu128\n"})
        for candidate in candidates:
            with self.assertRaises(ValueError):
                build_lock(candidate, self.pins)

    def test_warm_runtime_checks_actual_versions_without_invalidating_existing_marker(self):
        script = (ROOT / "deploy/bootstrap_gpu.sh").read_text(encoding="utf-8")
        match = re.search(r'cat > "\$IMAGEGEN_ROOT/check_environment.py" <<\'PY\'\n(.*?)\nPY\n', script, re.DOTALL)
        self.assertIsNotNone(match)
        code = compile(match[1], "check_environment.py", "exec")
        pins = copy.deepcopy(self.pins)
        pins["dependency_lock"] = build_lock(self.snapshot, pins)
        versions = {line.split("==")[0].lower(): line.split("==")[1] for line in pins["dependency_lock"]["requirements"]}
        with tempfile.TemporaryDirectory(prefix="imagegen-lock-test-") as directory:
            root = Path(directory)
            (root / "ComfyUI").mkdir()
            (root / "ComfyUI/requirements.txt").write_text("torch\nnumpy>=1.25\n")
            (root / "pins.json").write_text(json.dumps(pins))
            # This intentionally is the old marker; matching versions preserve it.
            (root / "environment.ready").write_text("e" * 64)

            def verify():
                output = io.StringIO()
                with patch.dict(os.environ, {"IMAGEGEN_ROOT": directory}), patch.object(sys, "argv", ["check_environment.py", "--require-ready"]), \
                     patch("importlib.metadata.version", side_effect=lambda name: versions[name.lower()]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                    exec(code, {})
                return output.getvalue().strip()

            self.assertEqual(verify(), "1")
            versions["numpy"] = "2.2.5"
            self.assertEqual(verify(), "0")
        # All embedded Python blocks must remain syntactically valid after edits.
        for block in re.findall(r"<<'PY'\n(.*?)\nPY(?:\n|$)", script, re.DOTALL):
            ast.parse(block)


if __name__ == "__main__":
    unittest.main()
