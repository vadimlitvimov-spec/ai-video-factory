"""Durable queue and billing-safety regressions; no RunPod resources are created."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.engine import Engine
from app.runpod import RunPodError
from app.store import Store


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.store = Store(self.root / "data")
        self.settings = SimpleNamespace(
            data=self.store.data, api_key="test-only", gateway_token="g" * 40,
            volume_id="image-volume", region="EU-RO-1", gpu_id="NVIDIA GeForce RTX 5090",
            image="pytorch/pytorch@sha256:pinned", hourly_limit=1.19, compute_budget=8,
            configured=True, max_runtime=7200, startup_timeout=1800, job_timeout=900,
            idle_timeout=180,
        )
        self.engine = Engine(self.settings, self.store)
        await self.engine.rp.aclose()
        self.fake_pod = {
            "id": "owned-pod", "name": "video-factory-images-v1", "status": "RUNNING",
            "image": self.settings.image, "cloud": "SECURE", "dataCenterId": "EU-RO-1",
            "cost": 1.19, "gpu": {"id": self.settings.gpu_id, "count": 1},
            "mounts": {"network": [{"volumeId": "image-volume", "path": "/workspace"}]},
        }
        self.rp = SimpleNamespace(
            list_pods=AsyncMock(return_value=[]), get_pod=AsyncMock(return_value=self.fake_pod),
            create_pod=AsyncMock(return_value=self.fake_pod),
            delete_pod=AsyncMock(), reconcile_pod=AsyncMock(return_value=None),
            aclose=AsyncMock(), verify_pod=AsyncMock(return_value=self.fake_pod),
        )
        self.engine.rp = self.rp
        deploy = self.root / "source" / "deploy"
        deploy.mkdir(parents=True)
        for name in ("gpu_gateway.py", "pins.json", "watchdog.py", "bootstrap_gpu.sh"):
            (deploy / name).write_text("# test fixture\n")
        self.root_patch = patch("app.engine.ROOT", self.root / "source")
        self.root_patch.start()

    async def asyncTearDown(self):
        await self.engine.close()
        self.root_patch.stop()
        self.directory.cleanup()

    def job(self, *, prompt_id=None, count=1):
        params = {"prompt": "A neutral still life", "references": [], "count": count,
                  "aspect": "1:1", "resolution": "1x", "format": "png", "seed": 42}
        now = time.time()
        with self.store.connect() as db:
            db.execute("""INSERT INTO jobs
                (id,owner,idem,request_hash,params,status,stage,prompt_id,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                ("job1", "factory-owner", "idem1", "hash1", json.dumps(params),
                 "generating" if prompt_id else "queued", "Test", prompt_id, now, now))
        return self.store.job("job1")

    async def test_boot_recovers_ambiguous_manual_start_with_empty_queue(self):
        # Service died after RunPod accepted POST, before pod_id reached SQLite.
        self.store.put("allocation_ambiguous", True)
        self.store.put("allocation_started", time.time() - 10)
        self.store.put("start_requested", False)
        self.engine.gpu(state="starting", pod_id=None)
        self.rp.list_pods.return_value = [self.fake_pod]
        self.rp.reconcile_pod.return_value = self.fake_pod
        self.engine.request = AsyncMock(return_value=httpx.Response(200, json={"ready": True}))

        async def end_iteration(_delay):
            self.engine.stopping = True

        with patch("app.engine.asyncio.sleep", side_effect=end_iteration):
            await self.engine.loop()
        recovered = self.engine.gpu().get("pod_id") == "owned-pod"
        released = any(call.args[0] == "owned-pod" for call in self.rp.delete_pod.await_args_list)
        self.assertTrue(recovered or released, "Accepted orphan Pod was neither adopted nor released at restart")
        self.assertEqual(self.rp.create_pod.await_count, 0)

    async def test_known_pod_id_from_create_error_is_not_lost(self):
        self.rp.create_pod.side_effect = RunPodError(
            "cleanup_required", "Cleanup failed", ambiguous=True, retryable=True, pod_id="owned-pod")
        # Only an explicit manual start may allocate a new Pod. Its failure
        # still has to preserve the accepted resource id for the Stop button.
        with self.assertRaises(RunPodError):
            await self.engine.ensure_ready()
        retained = self.engine.gpu().get("pod_id") == "owned-pod"
        released = any(call.args[0] == "owned-pod" for call in self.rp.delete_pod.await_args_list)
        self.assertTrue(retained or released, "Known paid Pod id disappeared during error handling")
        self.assertEqual(self.rp.create_pod.await_count, 1)

    async def test_job_with_gpu_off_never_creates_a_pod(self):
        job = self.job()
        self.engine.request = AsyncMock(return_value=httpx.Response(200, json={"ready": True}))
        self.engine.wait_prompt = AsyncMock(side_effect=ValueError("Test generation failure"))
        await self.engine.process(job)
        self.assertEqual(self.rp.create_pod.await_count, 0)
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertIsNone(self.engine.gpu().get("pod_id"))
        self.assertEqual(self.store.job(job["id"])["status"], "failed")
        self.assertFalse(any(call.args[1] == "/prompt" for call in self.engine.request.await_args_list))

    async def test_lost_pod_during_job_never_creates_a_replacement(self):
        job = self.job()
        self.engine.register_pod("owned-pod", time.time() - 60, 7200)
        self.rp.get_pod.return_value = None
        self.engine.request = AsyncMock(return_value=httpx.Response(200, json={"ready": True}))
        with self.assertRaises(ValueError):
            await self.engine.ensure_ready(job["id"])
        self.assertEqual(self.rp.create_pod.await_count, 0)
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertIsNone(self.engine.gpu().get("pod_id"))
        self.engine.request.assert_not_awaited()

    async def test_idle_ready_gpu_is_retained_until_manual_stop(self):
        now = time.time()
        self.engine.gpu(pod_id="owned-pod", state="ready", started_at=now - 3600,
                        last_used=now - 3600, max_runtime=7200, hard_deadline=now + 3600)
        self.store.put("idle_timeout", 30)  # An old persisted value cannot restart auto-stop.

        async def end_iteration(_delay):
            self.engine.stopping = True

        with patch("app.engine.asyncio.sleep", side_effect=end_iteration):
            await self.engine.loop()
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertEqual(self.rp.create_pod.await_count, 0)
        self.assertEqual(self.engine.gpu()["pod_id"], "owned-pod")
        self.assertEqual(self.engine.gpu()["state"], "ready")

    async def test_error_gpu_is_retained_before_hard_deadline(self):
        now = time.time()
        self.engine.gpu(pod_id="owned-pod", state="error", started_at=now - 60,
                        last_used=now - 60, max_runtime=7200, hard_deadline=now + 7140)

        async def end_iteration(_delay):
            self.engine.stopping = True

        with patch("app.engine.asyncio.sleep", side_effect=end_iteration):
            await self.engine.loop()
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertEqual(self.rp.create_pod.await_count, 0)
        self.assertEqual(self.engine.gpu()["pod_id"], "owned-pod")
        self.assertEqual(self.engine.gpu()["state"], "error")

    async def test_generation_error_keeps_gpu_for_manual_stop(self):
        job = self.job()
        self.engine.register_pod("owned-pod", time.time() - 60, 7200)
        self.engine.gpu(state="ready")
        self.engine.ensure_ready = AsyncMock()
        self.engine.request = AsyncMock(return_value=httpx.Response(200, json={"prompt_id": "failed-prompt"}))
        self.engine.wait_prompt = AsyncMock(side_effect=ValueError("Test generation failure"))
        await self.engine.process(job)
        self.assertEqual(self.store.job(job["id"])["status"], "failed")
        self.assertEqual(self.engine.gpu()["state"], "error")
        self.assertEqual(self.engine.gpu()["pod_id"], "owned-pod")
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertEqual(self.rp.create_pod.await_count, 0)

    async def test_manual_start_in_loop_allocates_once_despite_repeated_request(self):
        self.store.put("start_requested", True)
        self.engine.request = AsyncMock(return_value=httpx.Response(200, json={"ready": True}))
        iterations = 0

        async def repeat_then_finish(_delay):
            nonlocal iterations
            iterations += 1
            if iterations == 1:
                # Repeat of the manual button signal after allocation/readiness.
                self.store.put("start_requested", True)
            else:
                self.engine.stopping = True

        with patch("app.engine.asyncio.sleep", side_effect=repeat_then_finish):
            await self.engine.loop()
        self.assertEqual(self.rp.create_pod.await_count, 1)
        self.assertEqual(self.rp.delete_pod.await_count, 0)
        self.assertEqual(self.engine.gpu()["pod_id"], "owned-pod")
        self.assertEqual(self.engine.gpu()["state"], "ready")
        self.assertFalse(self.store.get("start_requested"))

    async def test_restart_resumes_manual_install_instead_of_idle_termination(self):
        # Installing for five minutes exceeds idle_timeout but not startup_timeout.
        started = time.time()-300
        self.engine.gpu(pod_id='owned-pod',state='starting',started_at=started,
                        last_used=started,max_runtime=7200,hard_deadline=started+7200)
        self.store.put('start_requested',False)
        self.engine.request=AsyncMock(return_value=httpx.Response(200,json={'ready':True}))

        async def end_iteration(_delay):
            self.engine.stopping=True

        with patch('app.engine.asyncio.sleep',side_effect=end_iteration):
            await self.engine.loop()
        self.assertEqual(self.engine.gpu()['state'],'ready')
        self.assertEqual(self.engine.gpu()['pod_id'],'owned-pod')
        self.assertEqual(self.engine.gpu()['started_at'],started)
        self.assertEqual(self.rp.create_pod.await_count,0)
        self.assertEqual(self.rp.delete_pod.await_count,0)
        self.assertEqual(self.rp.verify_pod.await_count,1)

    async def test_register_new_pod_resets_network_recovery(self):
        self.engine.recovery_checked=True
        self.engine.register_pod('new-pod',time.time(),7200)
        self.assertFalse(self.engine.recovery_checked)

    async def test_expired_session_does_not_submit_next_image(self):
        self.engine.gpu(pod_id="owned-pod", state="ready", started_at=time.time() - 100,
                        max_runtime=60, last_used=time.time())
        self.engine.ensure_ready = AsyncMock()
        submitted = []

        async def request(method, path, **kwargs):
            if path == "/prompt":
                submitted.append(kwargs)
                return httpx.Response(200, json={"prompt_id": "new-prompt"})
            if path == "/history/new-prompt":
                return httpx.Response(200, json={"new-prompt": {"status": {"completed": True}, "outputs": {}}})
            return httpx.Response(200, json={})

        self.engine.request = request
        await self.engine.process(self.job(count=2))
        self.assertEqual(submitted, [], "An image was submitted after the session runtime ceiling")

    async def test_restart_resumes_prompt_without_duplicate_submit(self):
        self.engine.gpu(pod_id="owned-pod", state="ready", started_at=time.time(),
                        max_runtime=7200, last_used=time.time())
        self.engine.ensure_ready = AsyncMock()
        submitted = []

        async def request(method, path, **kwargs):
            if path == "/prompt":
                submitted.append(kwargs)
            if path == "/history/existing-prompt":
                return httpx.Response(200, json={"existing-prompt": {
                    "status": {"completed": True},
                    "outputs": {"9": {"images": [{"filename": "saved.png", "subfolder": "", "type": "output"}]}},
                }})
            return httpx.Response(200, content=b"image fixture")

        self.engine.request = request
        self.engine.save_image = lambda *args: {"name": "job1_0_0.png"}
        await self.engine.process(self.job(prompt_id="existing-prompt"))
        self.assertEqual(submitted, [])
        self.assertEqual(self.store.job("job1")["status"], "completed")
        self.assertEqual(self.store.job("job1")["outputs"], [{"name": "job1_0_0.png"}])

    async def test_failed_delete_retains_paid_pod_for_next_attempt(self):
        self.engine.gpu(pod_id="owned-pod", state="ready")
        self.rp.delete_pod.side_effect = RunPodError("shutdown_unconfirmed", "Try again", pod_id="owned-pod")
        with self.assertRaises(RunPodError):
            await self.engine.release()
        self.assertEqual(self.engine.gpu()["pod_id"], "owned-pod")
        self.assertEqual(self.engine.gpu()["state"], "stopping")

    async def test_crash_after_prompt_acceptance_recovers_without_resubmitting(self):
        job = self.job()
        deadline = time.time()+200
        self.store.update(job['id'],metrics={'submission':{'index':0,'deadline':deadline,'state':'sending'},'recovery_pending':True})
        self.engine.gpu(pod_id="owned-pod",state="ready",started_at=time.time(),max_runtime=7200)
        self.engine.ensure_ready = AsyncMock()
        posted = []
        record = {'prompt':[0,'accepted-prompt',{}, {'imagegen_job':'job1','index':0}],
                  'status':{'completed':True},
                  'outputs':{'9':{'images':[{'filename':'job1_0_00001_.png','type':'output','subfolder':''}]}}}

        async def request(method,path,**kwargs):
            if path=='/prompt': posted.append(path)
            if path=='/history': return httpx.Response(200,json={'accepted-prompt':record})
            if path=='/queue': return httpx.Response(200,json={'queue_running':[],'queue_pending':[]})
            if path=='/history/accepted-prompt': return httpx.Response(200,json={'accepted-prompt':record})
            return httpx.Response(200,content=b'image')

        self.engine.request = request
        self.engine.save_image = lambda *args: {'name':'job1_0_0.png'}
        await self.engine.process(self.store.job('job1'))
        self.assertEqual(posted,[])
        self.assertEqual(self.store.job('job1')['status'],'completed')

    async def test_uncertain_submit_is_failed_without_second_post(self):
        job = self.job()
        self.store.update(job['id'],metrics={'submission':{'index':0,'deadline':time.time()+200,'state':'sending'}})
        self.engine.gpu(pod_id='owned-pod',state='ready',started_at=time.time(),max_runtime=7200)
        self.engine.ensure_ready = AsyncMock()
        posted = []

        async def request(method,path,**kwargs):
            if path=='/prompt': posted.append(path)
            return httpx.Response(200,json={})

        self.engine.request = request
        with patch('app.engine.asyncio.sleep',return_value=None):
            await self.engine.process(self.store.job('job1'))
        self.assertEqual(posted,[])
        self.assertEqual(self.store.job('job1')['status'],'failed')
        self.assertTrue(self.store.job('job1')['metrics']['recovery_pending'])

    async def test_persisted_image_deadline_is_not_reset_on_resume(self):
        job = self.job(prompt_id='old-prompt')
        original_deadline = time.time()-1
        self.store.update(job['id'],metrics={'submission':{'index':0,'deadline':original_deadline}})
        self.engine.gpu(pod_id='owned-pod',state='ready',started_at=time.time(),max_runtime=7200)
        self.engine.ensure_ready = AsyncMock()
        self.engine.request = AsyncMock(return_value=httpx.Response(200,json={}))
        self.engine.wait_prompt = AsyncMock(side_effect=TimeoutError())
        await self.engine.process(self.store.job('job1'))
        self.assertEqual(self.engine.wait_prompt.await_args.args[2],original_deadline)
        self.assertEqual(self.store.job('job1')['status'],'failed')

    async def test_cancel_saves_completed_network_file_before_delete(self):
        job = self.job(prompt_id='finished-prompt')
        self.store.update(job['id'],cancel=1)
        self.engine.gpu(pod_id='owned-pod',state='ready',started_at=time.time(),max_runtime=7200)
        events = []

        async def request(method,path,**kwargs):
            events.append(path)
            if path=='/outputs':
                return httpx.Response(200,json={'outputs':[{'filename':'job1_0_00001_.png','type':'output','subfolder':''}]})
            return httpx.Response(200,json={})

        def save(*args):
            events.append('saved')
            return {'name':'job1_0_0.png'}

        async def delete(_id): events.append('deleted')
        self.engine.request=request
        self.engine.save_image=save
        self.rp.delete_pod=AsyncMock(side_effect=delete)
        await self.engine.process(self.store.job('job1'))
        await self.engine.release()
        self.assertEqual(self.store.job('job1')['outputs'],[{'name':'job1_0_0.png'}])
        self.assertEqual(self.store.job('job1')['status'],'cancelled')
        self.assertLess(events.index('saved'),events.index('deleted'))


if __name__ == "__main__":
    unittest.main()
