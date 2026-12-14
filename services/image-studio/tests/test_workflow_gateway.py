"""No GPU or network calls: protect the graph boundary and six-reference wiring."""
import copy
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.workflow import build_workflow, SIZES

os.environ["COMFY_GATEWAY_TOKEN"] = "test-only-token-which-is-not-a-live-secret"
spec = importlib.util.spec_from_file_location("tested_gateway", ROOT / "deploy/gpu_gateway.py")
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)
import httpx
from fastapi.testclient import TestClient
from PIL import Image


class WorkflowTests(unittest.TestCase):
    def reachable(self, graph):
        saved = next(key for key, node in graph.items() if node["class_type"] == "SaveImage")
        visited = set()

        def walk(key):
            if key in visited:
                return
            visited.add(key)
            for value in graph[key]["inputs"].values():
                if isinstance(value, list):
                    walk(value[0])

        walk(saved)
        return visited

    def test_every_model_builds_a_valid_graph(self):
        for model in ("qwen", "chroma", "hunyuan", "krea"):
            for quality in ("fast", "full"):
                graph = build_workflow({"prompt": "A ceramic vase", "seed": 42, "model": model, "quality": quality}, [])
                gateway.validate_graph(graph)
                self.assertEqual(set(graph), self.reachable(graph))
                self.assertEqual(sum(n["class_type"] == "KSampler" for n in graph.values()), 1)

    def test_references_reach_the_saved_image(self):
        refs = [{"name": f"ref_{i}.png", "weight": 1} for i in range(3)]
        for model in ("qwen", "hunyuan"):
            graph = build_workflow({"prompt": "The woman from image 1", "seed": 42, "model": model}, refs)
            gateway.validate_graph(graph)
            visited = self.reachable(graph)
            used = [graph[key]["inputs"]["image"] for key in visited if graph[key]["class_type"] == "LoadImage"]
            self.assertEqual(set(used), {r["name"] for r in refs})
        for model in ("chroma", "krea"):
            with self.assertRaises(ValueError):
                build_workflow({"prompt": "A forest", "model": model}, refs[:1])
        with self.assertRaises(ValueError):
            build_workflow({"prompt": "A forest"}, [f"ref_{i}.png" for i in range(4)])

    def test_loras_and_defaults(self):
        fast = build_workflow({"prompt": "A forest", "nsfw_strength": 0.8}, [])
        loras = sorted(n["inputs"]["lora_name"] for n in fast.values() if n["class_type"] == "LoraLoaderModelOnly")
        self.assertEqual(loras, ["Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors", "qwen-image-edit-plus-nsfw-lora.safetensors"])
        sampler = next(n["inputs"] for n in fast.values() if n["class_type"] == "KSampler")
        self.assertEqual((sampler["steps"], sampler["cfg"]), (8, 1.0))
        full = build_workflow({"prompt": "A forest", "quality": "full"}, [])
        self.assertFalse(any(n["class_type"] == "LoraLoaderModelOnly" for n in full.values()))
        self.assertEqual(next(n["inputs"]["steps"] for n in full.values() if n["class_type"] == "KSampler"), 40)
        krea = build_workflow({"prompt": "A forest", "model": "krea", "realism_strength": 0.8, "nsfw_strength": 1}, [])
        gateway.validate_graph(krea)
        self.assertEqual(sum(n["class_type"] == "LoraLoaderModelOnly" for n in krea.values()), 2)
        for bad in ({"model": "chroma", "nsfw_strength": 1}, {"model": "qwen", "realism_strength": 1},
                    {"model": "hunyuan", "steps": 30}, {"model": "sdxl"}):
            with self.assertRaises(ValueError):
                build_workflow({"prompt": "A forest", **bad}, [])

    def test_swap_puts_frame_first_and_keeps_its_size(self):
        graph = build_workflow({"prompt": "", "mode": "swap", "seed": 7}, [{"name": "heroine.png"}, {"name": "frame.png"}])
        gateway.validate_graph(graph)
        loads = {k: n["inputs"]["image"] for k, n in graph.items() if n["class_type"] == "LoadImage"}
        encode = next(n for n in graph.values() if n["class_type"] == "TextEncodeQwenImageEditPlus")["inputs"]
        first = graph[encode["image1"][0]]["inputs"]["image"][0]
        self.assertEqual(loads[first], "frame.png")
        self.assertTrue(encode["prompt"].startswith("head_swap:"))
        self.assertTrue(any(n["class_type"] == "VAEEncode" for n in graph.values()))
        self.assertFalse(any(n["class_type"] == "EmptySD3LatentImage" for n in graph.values()))
        loras = [n["inputs"]["lora_name"] for n in graph.values() if n["class_type"] == "LoraLoaderModelOnly"]
        self.assertIn("bfs_head_v5_2511_merged_version_rank_16_fp16.safetensors", loras)
        for bad in ({"model": "krea"}, {"model": "hunyuan"}):
            with self.assertRaises(ValueError):
                build_workflow({"prompt": "", "mode": "swap", **bad}, [{"name": "a.png"}, {"name": "b.png"}])
        with self.assertRaises(ValueError):
            build_workflow({"prompt": "", "mode": "swap"}, [{"name": "a.png"}])

    def test_dimensions_and_reproducibility(self):
        for width, height in SIZES:
            for scale in (1, 2):
                params = {"prompt": "A forest", "seed": 99, "width": width, "height": height, "upscale": scale}
                graph = build_workflow(params, [])
                gateway.validate_graph(graph)
                self.assertEqual(graph, build_workflow(params, []))

    def test_invalid_graph_inputs(self):
        for change in ({"width": 4096}, {"seed": -1}, {"cfg": float("nan")}, {"output_prefix": "../../secret"}):
            with self.assertRaises(ValueError):
                build_workflow({"prompt": "A forest", **change}, [])

    def test_gateway_rejects_foreign_models(self):
        graph = build_workflow({"prompt": "A forest", "model": "chroma"}, [])
        loader = next(k for k, n in graph.items() if n["class_type"] == "UNETLoader")
        graph[loader]["inputs"]["unet_name"] = "RealVisXL_V5.0_fp16.safetensors"
        with self.assertRaises(Exception):
            gateway.validate_graph(graph)

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(gateway.app)
        self.client.__enter__()
        self.calls = []

        def transport(request):
            self.calls.append(request)
            if request.url.path == "/object_info":
                return httpx.Response(200, json={name: {} for name in gateway.NODES})
            if request.url.path == "/upload/image":
                return httpx.Response(200, json={"name": "ref_uploaded.png", "subfolder": "", "type": "input"})
            return httpx.Response(200, json={"prompt_id": "safe-task"})

        # The lifespan owns closing this replacement; no external requests are made.
        self.client.portal.call(self.client.app.state.client.aclose)
        self.client.app.state.client = httpx.AsyncClient(base_url=gateway.BASE, transport=httpx.MockTransport(transport))
        self.headers = {"Authorization": "Bearer " + gateway.TOKEN}

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def test_auth_and_allowlist(self):
        self.assertEqual(self.client.get("/health").status_code, 401)
        self.assertFalse(self.calls)
        self.assertEqual(self.client.get("/health", headers=self.headers).json()["ready"], True)
        self.assertEqual(self.client.post("/free", headers=self.headers, json={}).status_code, 404)

    def test_controlled_prompt_and_node_rejection(self):
        graph = build_workflow({"prompt": "A landscape"}, [])
        self.assertEqual(self.client.post("/prompt", headers=self.headers, json={"prompt": graph}).status_code, 200)
        bad = copy.deepcopy(graph)
        bad["1"]["class_type"] = "ArbitraryCustomCode"
        count = len(self.calls)
        self.assertEqual(self.client.post("/prompt", headers=self.headers, json={"prompt": bad}).status_code, 400)
        self.assertEqual(len(self.calls), count)
        self.assertEqual(self.client.post("/prompt", headers=self.headers, content="broken").status_code, 400)

    def test_file_and_queue_boundaries(self):
        self.assertEqual(self.client.get("/view", headers=self.headers, params={"filename": "../secret.png"}).status_code, 400)
        self.assertEqual(self.client.get("/view", headers=self.headers, params={"filename": "x.png", "type": "input"}).status_code, 400)
        self.assertEqual(self.client.post("/queue", headers=self.headers, json={"clear": "true"}).status_code, 400)
        self.assertEqual(self.client.post("/queue", headers=self.headers, json={"clear": True}).status_code, 200)
        self.assertEqual(self.client.post("/queue", headers=self.headers, json={"delete": ["safe-task"]}).status_code, 200)

    def test_reference_decoding(self):
        image = Image.new("RGB", (100, 50), "green")
        content = io.BytesIO()
        image.save(content, "PNG")
        response = self.client.post("/upload/image", headers=self.headers, files={"image": ("unsafe-name.png", content.getvalue(), "image/png")})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'ref_', self.calls[-1].content)
        self.assertNotIn(b'unsafe-name.png', self.calls[-1].content)
        self.assertEqual(self.client.post("/upload/image", headers=self.headers, files={"image": ("x.png", b"not an image", "image/png")}).status_code, 400)

    def test_runtime_never_returns_logs_or_environment_secrets(self):
        import json
        with tempfile.TemporaryDirectory(prefix="imagegen-runtime-test-") as temporary:
            root = Path(temporary)
            (root / "bootstrap.status").write_text("running")
            (root / "bootstrap.log").write_text("SECRET_SHOULD_NOT_BE_RETURNED")
            (root / "environment.freeze.txt").write_text("numpy==2.2.6\nunknown-package @ https://secret-token@example.test/private.whl\n")
            (root / "pins.json").write_text(json.dumps({"models": []}))
            with patch.dict(os.environ, {"IMAGEGEN_ROOT": temporary, "RUNPOD_API_KEY": "SECRET_SHOULD_NOT_BE_RETURNED"}):
                self.assertEqual(self.client.get("/runtime").status_code, 401)
                response = self.client.get("/runtime", headers=self.headers)
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["bootstrap_status"], "running")
            self.assertEqual(data["environment_freeze"], "numpy==2.2.6\n")
            self.assertEqual(data["freeze_omitted_line_count"], 1)
            self.assertNotIn("SECRET", response.text)
            self.assertNotIn("secret-token", response.text)
            self.assertNotIn("example.test", response.text)


if __name__ == "__main__":
    unittest.main()
