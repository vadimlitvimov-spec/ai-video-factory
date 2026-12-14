"""Run without paid resources: python -m unittest discover -s tests -p test_runpod.py."""
from decimal import Decimal
import json
import unittest
from unittest.mock import patch

import httpx

from app.runpod import PodConfig, RunPodClient, RunPodError


GPU = "NVIDIA GeForce RTX 5090"
CONFIG = PodConfig(name="images-attempt-123", volume_id="vol-images", region="EU-RO-1",
                   gpu_id=GPU, image="pytorch/pytorch@sha256:test",
                   max_hourly_usd=Decimal("1.19"), env={"GATEWAY_TOKEN": "secret-test"})


def pod(**overrides):
    value = {"id": "pod-test", "name": CONFIG.name, "image": CONFIG.image,
             "gpu": {"id": GPU, "count": 1}, "cloud": "SECURE", "status": "PROVISIONING",
             "dataCenterId": CONFIG.region, "cost": 1.19,
             "mounts": {"network": [{"volumeId": CONFIG.volume_id, "path": "/workspace"}]}}
    value.update(overrides)
    return value


def catalog(**overrides):
    value = {"id": GPU, "secure": True, "memory": 32, "price": {"secure": 1.19},
             "dataCenters": [{"id": "EU-RO-1", "availability": "LOW"}],
             "cudaVersions": [{"version": "12.8", "available": True}]}
    value.update(overrides)
    return value


class FakeRunPod:
    def __init__(self):
        self.pods = []
        self.quote = catalog()
        self.volume = {"id": CONFIG.volume_id, "size": 150, "dataCenter": CONFIG.region, "type": "STANDARD"}
        self.created = pod()
        self.posts = []
        self.deleted = []
        self.create_timeout = False
        self.accept_timed_out = True
        self.delete_stuck = False
        self.auth = []

    def __call__(self, req):
        self.auth.append(req.headers.get("Authorization"))
        path = req.url.path
        if req.method == "GET" and path == "/v2/pods":
            return httpx.Response(200, json={"pods": list(self.pods), "pagination": {"hasNextPage": False, "nextCursor": None}})
        if req.method == "GET" and path.startswith("/v2/catalog/gpus/"):
            assert req.url.params["minCudaVersion"] == "12.8"
            assert req.url.params["cloud"] == "SECURE"
            return httpx.Response(200, json=self.quote)
        if req.method == "GET" and path == "/v2/network-volumes/vol-images":
            return httpx.Response(200, json=self.volume)
        if req.method == "POST" and path == "/v2/pods":
            self.posts.append(json.loads(req.content))
            if not self.create_timeout or self.accept_timed_out:
                self.pods.append(self.created)
            if self.create_timeout:
                raise httpx.ReadTimeout("response lost including secret-test", request=req)
            return httpx.Response(201, json=self.created)
        if req.method == "DELETE" and path == "/v2/pods/pod-test":
            self.deleted.append("pod-test")
            if not self.delete_stuck:
                self.pods = []
            return httpx.Response(204)
        if req.method == "GET" and path == "/v2/pods/pod-test":
            return httpx.Response(200, json=self.pods[0]) if self.pods else httpx.Response(404)
        raise AssertionError((req.method, str(req.url)))


class RunPodTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake = FakeRunPod()
        self.http = httpx.AsyncClient(transport=httpx.MockTransport(self.fake))
        self.client = RunPodClient("server-only-key", self.http)

    async def asyncTearDown(self):
        await self.http.aclose()

    async def test_create_one_gpu_correct_network_and_only_gateway(self):
        result = await self.client.create_pod(CONFIG)
        self.assertEqual(result["id"], "pod-test")
        request = self.fake.posts[0]
        self.assertEqual(request["gpu"]["count"], 1)
        self.assertEqual(request["gpu"]["id"], GPU)
        self.assertEqual(request["gpu"]["minCudaVersion"], "12.8")
        self.assertEqual(request["mounts"], {"network": [{"volumeId": "vol-images", "path": "/workspace"}]})
        self.assertEqual(request["ports"], ["8188/http"])
        self.assertNotIn("persistent", request["mounts"])
        self.assertTrue(all(header == "Bearer server-only-key" for header in self.fake.auth))

    async def test_gpu_decimal_limit_allows_exactly_119(self):
        await self.client.create_pod(CONFIG)
        self.assertEqual(len(self.fake.posts), 1)

    async def test_gpu_price_above_ceiling_never_posts(self):
        self.fake.quote["price"]["secure"] = 1.190001
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "price_exceeded")
        self.assertEqual(self.fake.posts, [])

    async def test_missing_region_stock_never_falls_back(self):
        self.fake.quote["dataCenters"] = [{"id": "US-TX-3", "availability": "HIGH"}]
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "gpu_unavailable")
        self.assertEqual(self.fake.posts, [])

    async def test_wrong_volume_region_never_posts(self):
        self.fake.volume["dataCenter"] = "US-TX-3"
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "invalid_volume")
        self.assertEqual(self.fake.posts, [])

    async def test_duplicate_button_adopts_same_attempt(self):
        await self.client.create_pod(CONFIG)
        second = await self.client.create_pod(CONFIG)
        self.assertEqual(second["id"], "pod-test")
        self.assertEqual(len(self.fake.posts), 1)

    async def test_post_timeout_reconciles_without_second_create(self):
        self.fake.create_timeout = True
        result = await self.client.create_pod(CONFIG)
        self.assertEqual(result["id"], "pod-test")
        self.assertEqual(len(self.fake.posts), 1)

    async def test_uncertain_post_never_retried_and_no_secret_in_error(self):
        self.fake.create_timeout = True
        self.fake.accept_timed_out = False
        with patch("app.runpod.asyncio.sleep", return_value=None):
            with self.assertRaises(RunPodError) as raised:
                await self.client.create_pod(CONFIG)
        self.assertTrue(raised.exception.ambiguous)
        self.assertEqual(raised.exception.code, "creation_uncertain")
        self.assertNotIn("secret-test", str(raised.exception))
        self.assertEqual(len(self.fake.posts), 1)

    async def test_reconcile_empty_attempt_never_creates(self):
        self.assertIsNone(await self.client.reconcile_pod(CONFIG))
        self.assertEqual(self.fake.posts, [])

    async def test_assigned_price_jump_terminates_created_pod(self):
        self.fake.created["cost"] = 1.30
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "price_exceeded")
        self.assertEqual(self.fake.deleted, ["pod-test"])
        self.assertEqual(self.fake.pods, [])

    async def test_wrong_gpu_is_terminated(self):
        self.fake.created["gpu"] = {"id": "NVIDIA H100", "count": 1}
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "configuration_mismatch")
        self.assertEqual(self.fake.deleted, ["pod-test"])

    async def test_same_name_foreign_config_is_untouched(self):
        self.fake.pods = [pod(image="somebody-elses-image")]
        with self.assertRaises(RunPodError) as raised:
            await self.client.create_pod(CONFIG)
        self.assertEqual(raised.exception.code, "deployment_collision")
        self.assertEqual(self.fake.deleted, [])
        self.assertEqual(self.fake.posts, [])

    async def test_delete_requires_provider_confirmation(self):
        self.fake.pods = [pod()]
        self.fake.delete_stuck = True
        with self.assertRaises(RunPodError) as raised:
            await self.client.delete_pod("pod-test", wait_seconds=0)
        self.assertEqual(raised.exception.code, "shutdown_unconfirmed")
        self.assertEqual(raised.exception.pod_id, "pod-test")

    async def test_delete_does_not_delete_volume(self):
        self.fake.pods = [pod()]
        await self.client.delete_pod("pod-test")
        self.assertEqual(self.fake.volume["size"], 150)
        self.assertEqual(self.fake.deleted, ["pod-test"])

    async def test_list_walks_all_pages(self):
        def pages(req):
            if req.url.params.get("cursor"):
                return httpx.Response(200, json={"pods": [{"id": "second"}], "pagination": {"hasNextPage": False}})
            return httpx.Response(200, json={"pods": [{"id": "first"}], "pagination": {"hasNextPage": True, "nextCursor": "page2"}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(pages)) as http:
            rows = await RunPodClient("key", http).list_pods()
        self.assertEqual([row["id"] for row in rows], ["first", "second"])


if __name__ == "__main__":
    unittest.main()
