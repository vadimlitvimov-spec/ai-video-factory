"""Integration tests against the stage-2 DB, with synthetic audio, no API calls.

Run as factory on Linux. Every created row/file is identified by a fresh UUID.
"""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import voice_bridge_server as server


class SpeechQueueTests(unittest.TestCase):
    def setUp(self):
        self.suffix = uuid.uuid4().hex
        self.workers = ["test_" + self.suffix + "_a", "test_" + self.suffix + "_b"]
        self.job = server.enqueue("Infrastructure test " + self.suffix)

    def tearDown(self):
        with server.psycopg.connect(server.DSN) as db:
            db.execute("DELETE FROM voice_bridge.jobs WHERE id=%s", (self.job["id"],))
            db.execute("DELETE FROM voice_bridge.workers WHERE id=ANY(%s)", (self.workers,))
        directory = server.PROJECTS / self.job["id"]
        if directory.exists():
            assert directory.resolve().parent == server.PROJECTS.resolve()
            shutil.rmtree(directory)

    def rpc(self, action, worker=0, **values):
        return server.dispatch({"action": action, "worker_id": self.workers[worker], **values})

    def test_offline_dedup_claim_and_paid_intent(self):
        self.assertEqual(self.job["state"], "queued")
        duplicate = server.enqueue(self.job["payload"]["text"])
        self.assertEqual(duplicate["id"], self.job["id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = list(pool.map(lambda index: self.rpc("claim", index)["job"], [0, 1]))
        self.assertEqual(sum(item is not None for item in claimed), 1)
        owner = 0 if claimed[0] else 1
        other = 1 - owner
        old = claimed[owner]
        with server.psycopg.connect(server.DSN) as db:
            db.execute("UPDATE voice_bridge.jobs SET lease_until=now()-interval '1 minute' WHERE id=%s", (self.job["id"],))
        recovered = self.rpc("claim", other)["job"]
        self.assertNotEqual(old["claim_token"], recovered["claim_token"])
        with self.assertRaises(server.Rejected):
            self.rpc("begin", owner, job_id=old["id"], claim_token=old["claim_token"])
        identity = {"job_id": recovered["id"], "claim_token": recovered["claim_token"]}
        self.rpc("begin", other, **identity)
        self.assertIsNone(self.rpc("claim", owner)["job"])
        self.assertEqual(self.rpc("claim", other)["job"]["state"], "submitted")
        self.rpc("review", other, **identity, error_code="uncertain_provider_result")
        self.assertIsNone(self.rpc("claim", other)["job"])

    def test_audio_validation_and_idempotent_delivery(self):
        claimed = self.rpc("claim")["job"]
        identity = {"job_id": claimed["id"], "claim_token": claimed["claim_token"]}
        self.rpc("begin", **identity)
        invalid = b"bad audio" * 100
        with self.assertRaises(server.Rejected):
            self.rpc("complete", **identity, audio_base64=base64.b64encode(invalid).decode(), sha256=hashlib.sha256(invalid).hexdigest())
        with tempfile.TemporaryDirectory() as directory:
            audio_path = Path(directory) / "test.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "libmp3lame", str(audio_path)], stdin=subprocess.DEVNULL, check=True)
            audio = audio_path.read_bytes()
        delivery = {**identity, "audio_base64": base64.b64encode(audio).decode(), "sha256": hashlib.sha256(audio).hexdigest()}
        first = self.rpc("complete", **delivery)["job"]
        second = self.rpc("complete", **delivery)["job"]
        self.assertEqual(first["state"], "succeeded")
        self.assertEqual(first["result"], second["result"])
        self.assertTrue(first["result"]["full_decode"])
        self.assertEqual(Path(first["result"]["path"]).read_bytes(), audio)
        with self.assertRaises(server.Rejected):
            self.rpc("complete", **{**delivery, "sha256": "0" * 64})
        self.assertIsNone(self.rpc("claim")["job"])


if __name__ == "__main__":
    with server.psycopg.connect(server.DSN) as db:
        count = db.execute("SELECT count(*) FROM voice_bridge.jobs WHERE state IN ('queued','claimed','submitted')").fetchone()[0]
    if count:
        raise SystemExit("Refusing integration tests while real jobs are pending")
    unittest.main()
