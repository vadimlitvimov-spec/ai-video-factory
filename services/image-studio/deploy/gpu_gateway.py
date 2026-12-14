"""Small authenticated boundary; ComfyUI itself only listens on loopback."""
import asyncio
import hashlib
import hmac
import io
import importlib.metadata
import json
import math
import os
import platform
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.responses import JSONResponse, Response
from PIL import Image, ImageOps, UnidentifiedImageError

TOKEN = os.environ.get("COMFY_GATEWAY_TOKEN", "")
if len(TOKEN) < 32:
    raise RuntimeError("COMFY_GATEWAY_TOKEN must be at least 32 characters")
BASE = "http://127.0.0.1:8189"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,160}\Z")
ID = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")
MAX_BODY = 12 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 16_777_216
STARTED = time.time()
VRAM = {"current_vram_mb": None, "peak_vram_mb": None, "total_vram_mb": None}
NODES = {
    "UNETLoader": {"unet_name", "weight_dtype"}, "CLIPLoader": {"clip_name", "type", "device"},
    "VAELoader": {"vae_name"}, "LoraLoaderModelOnly": {"model", "lora_name", "strength_model"},
    "ModelSamplingAuraFlow": {"model", "shift"}, "CFGNorm": {"model", "strength"},
    "T5TokenizerOptions": {"clip", "min_padding", "min_length"},
    "CLIPTextEncode": {"clip", "text"}, "LoadImage": {"image"}, "FluxKontextImageScale": {"image"},
    "TextEncodeQwenImageEditPlus": {"clip", "prompt", "vae", "image1", "image2", "image3"},
    "FluxKontextMultiReferenceLatentMethod": {"conditioning", "reference_latents_method"},
    "EmptySD3LatentImage": {"width", "height", "batch_size"}, "EmptyLatentImage": {"width", "height", "batch_size"},
    "ConditioningZeroOut": {"conditioning"},
    "HunyuanImage3ModelLoader": {"model"}, "HunyuanImage3VAELoader": {"vae_name"}, "CLIPVisionLoader": {"clip_name"},
    "HunyuanImage3TextEncode": {"model", "prompt", "width", "height"},
    "HunyuanImage3ImageEncode": {"model", "vae", "clip_vision", "prompt", "width", "height", "vit_strength",
                                 "latent_strength", "reference_vit_padding", "images.image_1", "images.image_2", "images.image_3"},
    "HunyuanImage3Guidance": {"conditioning", "guidance_scale"},
    "HunyuanImage3EmptyLatent": {"width", "height", "batch_size"},
    "KSampler": {"model", "positive", "negative", "latent_image", "seed", "steps", "cfg", "sampler_name", "scheduler", "denoise"},
    "VAEDecode": {"samples", "vae"}, "VAEEncode": {"pixels", "vae"},
    "ImageScaleBy": {"image", "upscale_method", "scale_by"},
    "SaveImage": {"images", "filename_prefix"},
}
# Loader -> (input, allowed files). Anything else on the network volume is unreachable.
FILES = {
    "UNETLoader": ("unet_name", {"qwen_image_edit_2511_fp8mixed.safetensors", "Chroma1-HD.safetensors",
                                 "krea2_turbo_fp8_scaled.safetensors"}),
    "CLIPLoader": ("clip_name", {"qwen_2.5_vl_7b_fp8_scaled.safetensors", "t5xxl_fp8_e4m3fn_scaled.safetensors",
                                 "qwen3vl_4b_fp8_scaled.safetensors"}),
    "VAELoader": ("vae_name", {"qwen_image_vae.safetensors", "ae.safetensors"}),
    "LoraLoaderModelOnly": ("lora_name", {"Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors",
                                          "qwen-image-edit-plus-nsfw-lora.safetensors", "krea2_realism_lora.safetensors",
                                          "krea2_turbo_18plus_v2_r128.safetensors",
                                          "bfs_head_v5_2511_merged_version_rank_16_fp16.safetensors"}),
    "HunyuanImage3ModelLoader": ("model", {"hunyuan_image_3_instruct_distil_w4a8.safetensors"}),
    "HunyuanImage3VAELoader": ("vae_name", {"hunyuan_image_3_vae_fp16.safetensors"}),
    "CLIPVisionLoader": ("clip_name", {"hunyuan_image_3_instruct_distil_siglip2_so400m_naflex.safetensors"}),
}
SIZES = {(1024, 1024), (1152, 864), (864, 1152), (1280, 720), (720, 1280)}


@asynccontextmanager
async def lifespan(app):
    app.state.client = httpx.AsyncClient(base_url=BASE, timeout=httpx.Timeout(120, connect=3), trust_env=False)
    sampler = asyncio.create_task(sample_vram())
    yield
    sampler.cancel()
    try:
        await sampler
    except asyncio.CancelledError:
        pass
    await app.state.client.aclose()


async def sample_vram():
    while True:
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                "nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            output, _ = await asyncio.wait_for(process.communicate(), timeout=3)
            used, total = [int(value.strip()) for value in output.decode().splitlines()[0].split(",")]
            VRAM.update(current_vram_mb=used, total_vram_mb=total, peak_vram_mb=max(used, VRAM["peak_vram_mb"] or 0))
        except (OSError, ValueError, IndexError, asyncio.TimeoutError):
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
        except asyncio.CancelledError:
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
            raise
        await asyncio.sleep(1)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def authenticate(request, call_next):
    supplied = request.headers.get("authorization", "")
    if not hmac.compare_digest(supplied.encode(), ("Bearer " + TOKEN).encode()):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    try:
        if int(request.headers.get("content-length", "0")) > MAX_BODY:
            return JSONResponse({"detail": "Request too large"}, status_code=413)
    except ValueError:
        return JSONResponse({"detail": "Invalid content length"}, status_code=400)
    # Reject bodies without a known size so multipart spooling cannot fill the disk.
    if request.method == "POST" and (request.headers.get("transfer-encoding") or "content-length" not in request.headers):
        return JSONResponse({"detail": "Content-Length required"}, status_code=411)
    try:
        return await call_next(request)
    except httpx.HTTPError:
        return JSONResponse({"detail": "Generation engine unavailable"}, status_code=503)


async def engine(request, method, path, **kwargs):
    response = await request.app.state.client.request(method, path, **kwargs)
    if response.status_code >= 500:
        raise HTTPException(502, "Generation engine error")
    if len(response.content) > 100 * 1024 * 1024:
        raise HTTPException(502, "Engine response too large")
    return response


def json_response(response):
    return Response(response.content, status_code=response.status_code, media_type="application/json")


def numeric(inputs, key, lo, hi):
    value = inputs.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
        raise HTTPException(400, "Invalid workflow parameter")


def validate_graph(graph):
    if not isinstance(graph, dict) or not 5 <= len(graph) <= 80:
        raise HTTPException(400, "Invalid workflow")
    counts = {}
    for key, node in graph.items():
        if not isinstance(key, str) or not key.isdigit() or not isinstance(node, dict) or set(node) - {"class_type", "inputs", "_meta"}:
            raise HTTPException(400, "Invalid workflow node")
        kind, inputs = node.get("class_type"), node.get("inputs")
        if not isinstance(kind, str) or kind not in NODES or not isinstance(inputs, dict) or set(inputs) - NODES[kind]:
            raise HTTPException(400, "Workflow node not allowed")
        counts[kind] = counts.get(kind, 0) + 1
        for value in inputs.values():
            if isinstance(value, list):
                if len(value) != 2 or not isinstance(value[0], str) or value[0] not in graph or type(value[1]) is not int or not 0 <= value[1] <= 2:
                    raise HTTPException(400, "Invalid workflow link")
            elif isinstance(value, (dict, tuple)) or value is None:
                raise HTTPException(400, "Invalid workflow input")
        if kind in FILES:
            key, allowed = FILES[kind]
            if inputs.get(key) not in allowed:
                raise HTTPException(400, "Model file not allowed")
        if kind == "UNETLoader" and inputs.get("weight_dtype") != "default":
            raise HTTPException(400, "Unsupported model precision")
        if kind == "CLIPLoader" and (inputs.get("type") not in {"qwen_image", "chroma", "krea2"} or inputs.get("device", "default") != "default"):
            raise HTTPException(400, "Unsupported text encoder")
        if kind in {"LoadImage", "SaveImage"}:
            name = inputs.get("image" if kind == "LoadImage" else "filename_prefix")
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise HTTPException(400, "Invalid image name")
        for key in ("text", "prompt"):
            if key in inputs and (not isinstance(inputs[key], str) or len(inputs[key]) > 6000):
                raise HTTPException(400, "Prompt too long")
        if kind in {"EmptySD3LatentImage", "EmptyLatentImage", "HunyuanImage3EmptyLatent", "HunyuanImage3TextEncode", "HunyuanImage3ImageEncode"}:
            if (inputs.get("width"), inputs.get("height")) not in SIZES or inputs.get("batch_size", 1) != 1:
                raise HTTPException(400, "Unsupported base size")
        if kind == "LoraLoaderModelOnly":
            numeric(inputs, "strength_model", 0.05, 1.5)
        if kind == "ModelSamplingAuraFlow":
            numeric(inputs, "shift", 1, 3.1)
        if kind == "CFGNorm":
            numeric(inputs, "strength", 1, 1)
        if kind == "T5TokenizerOptions" and (inputs.get("min_padding") != 0 or inputs.get("min_length") != 0):
            raise HTTPException(400, "Unsupported tokenizer settings")
        if kind == "FluxKontextMultiReferenceLatentMethod" and inputs.get("reference_latents_method") != "index_timestep_zero":
            raise HTTPException(400, "Unsupported reference method")
        if kind == "HunyuanImage3ImageEncode":
            numeric(inputs, "vit_strength", 1, 1)
            numeric(inputs, "latent_strength", 1, 1)
        if kind == "HunyuanImage3Guidance":
            numeric(inputs, "guidance_scale", 1, 5)
        if kind == "KSampler":
            numeric(inputs, "steps", 4, 60)
            numeric(inputs, "cfg", 1, 10)
            numeric(inputs, "seed", 0, 2**63 - 1)
            if inputs.get("sampler_name") != "euler" or inputs.get("scheduler") not in {"simple", "beta"} or inputs.get("denoise") != 1:
                raise HTTPException(400, "Unsupported sampling")
        if kind == "ImageScaleBy" and (inputs.get("upscale_method") != "lanczos" or inputs.get("scale_by") != 2):
            raise HTTPException(400, "Unsupported enlargement")
    for kind in {"KSampler", "SaveImage", "VAEDecode"}:
        if counts.get(kind) != 1:
            raise HTTPException(400, "Invalid workflow structure")
    if counts.get("LoadImage", 0) > 3 or counts.get("ImageScaleBy", 0) > 1 or counts.get("LoraLoaderModelOnly", 0) > 3 or counts.get("VAEEncode", 0) > 1:
        raise HTTPException(400, "Invalid reference count")


async def read_json(request):
    try:
        return await request.json()
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid JSON")


@app.get("/health")
async def health(request: Request):
    try:
        stats = await engine(request, "GET", "/system_stats")
        nodes = await engine(request, "GET", "/object_info")
        ready = stats.status_code == 200 and nodes.status_code == 200 and set(NODES) <= set(nodes.json())
        return {"ready": ready, "status": "ready" if ready else "starting", "uptime_seconds": int(time.time() - STARTED)}
    except (httpx.HTTPError, HTTPException, ValueError):
        return JSONResponse({"ready": False, "status": "starting"}, status_code=503)


@app.post("/prompt")
async def prompt(request: Request):
    if int(request.headers.get("content-length", 0)) > 128 * 1024:
        raise HTTPException(413, "Workflow too large")
    body = await read_json(request)
    if not isinstance(body, dict) or set(body) - {"prompt", "client_id", "extra_data"}:
        raise HTTPException(400, "Invalid prompt request")
    validate_graph(body.get("prompt"))
    if "client_id" in body and (not isinstance(body["client_id"], str) or not ID.fullmatch(body["client_id"])):
        raise HTTPException(400, "Invalid client id")
    if "extra_data" in body:
        metadata = body["extra_data"]
        if not isinstance(metadata, dict) or set(metadata) != {"imagegen_job", "index"} or not isinstance(metadata["imagegen_job"], str) or not ID.fullmatch(metadata["imagegen_job"]) or type(metadata["index"]) is not int or not 0 <= metadata["index"] <= 3:
            raise HTTPException(400, "Invalid task metadata")
    return json_response(await engine(request, "POST", "/prompt", json=body))


@app.get("/history")
async def recent_history(request: Request):
    return json_response(await engine(request, "GET", "/history", params={"max_items": 100}))


@app.get("/history/{prompt_id}")
async def history(prompt_id: str, request: Request):
    if not ID.fullmatch(prompt_id):
        raise HTTPException(400, "Invalid task id")
    return json_response(await engine(request, "GET", "/history/" + prompt_id))


@app.get("/view")
async def view(request: Request, filename: str, subfolder: str = "", type: str = "output"):
    if not NAME.fullmatch(filename) or subfolder or type != "output" or not filename.lower().endswith(".png"):
        raise HTTPException(400, "Invalid output name")
    response = await engine(request, "GET", "/view", params={"filename": filename, "subfolder": "", "type": "output"})
    return Response(response.content, status_code=response.status_code, media_type="image/png")


@app.post("/upload/image")
async def upload(request: Request, image: UploadFile = File(...)):
    data = await image.read(MAX_BODY + 1)
    if len(data) > MAX_BODY or image.content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(400, "Invalid reference image")
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in {"PNG", "JPEG", "WEBP"} or getattr(source, "n_frames", 1) != 1 or source.width * source.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("unsupported image")
            source.load()
            source = ImageOps.exif_transpose(source).convert("RGB")
            # Qwen and Hunyuan read the reference at its own aspect ratio; only cap the size.
            source.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            source.save(buffer, "PNG")
            normalized = buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "Cannot read reference image")
    name = "ref_" + hashlib.sha256(normalized).hexdigest() + ".png"
    return json_response(await engine(request, "POST", "/upload/image", files={"image": (name, normalized, "image/png")}, data={"overwrite": "true", "type": "input"}))


@app.get("/queue")
async def queue(request: Request):
    return json_response(await engine(request, "GET", "/queue"))


@app.post("/queue")
async def delete_queue(request: Request):
    body = await read_json(request)
    if isinstance(body, dict) and set(body) == {"clear"} and body["clear"] is True:
        return json_response(await engine(request, "POST", "/queue", json={"clear": True}))
    ids = body.get("delete") if isinstance(body, dict) else None
    if not isinstance(ids, list) or len(ids) > 20 or any(not isinstance(value, str) or not ID.fullmatch(value) for value in ids) or set(body) != {"delete"}:
        raise HTTPException(400, "Only deletion of explicit queued tasks is allowed")
    return json_response(await engine(request, "POST", "/queue", json={"delete": ids}))


@app.post("/interrupt")
async def interrupt(request: Request):
    return json_response(await engine(request, "POST", "/interrupt", json={}))


@app.get("/system_stats")
async def system_stats(request: Request):
    return json_response(await engine(request, "GET", "/system_stats"))


@app.get("/object_info")
async def object_info(request: Request):
    return json_response(await engine(request, "GET", "/object_info"))


@app.get("/metrics")
async def metrics():
    return {**VRAM, "sample_interval_seconds": 1, "uptime_seconds": int(time.time() - STARTED)}


@app.get("/outputs")
async def output_manifest():
    directory = Path(os.environ.get("IMAGEGEN_ROOT", "/workspace/imagegen")) / "outputs"
    entries = []
    if directory.is_dir():
        for file in directory.iterdir():
            if file.is_file() and not file.is_symlink() and NAME.fullmatch(file.name) and file.suffix == ".png":
                stat = file.stat()
                entries.append({"filename": file.name, "subfolder": "", "type": "output", "bytes": stat.st_size, "mtime": stat.st_mtime})
    entries.sort(key=lambda item: item["mtime"], reverse=True)
    return {"outputs": entries[:200]}


@app.get("/runtime")
async def runtime():
    """Only diagnostics with an explicit schema; never environment values or log text."""
    root = Path(os.environ.get("IMAGEGEN_ROOT", "/workspace/imagegen"))
    package_line = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9][A-Za-z0-9.!+_-]*\Z")
    checksum = re.compile(r"[a-f0-9]{64}\Z")

    def small_text(path, limit=512 * 1024):
        try:
            if path.is_symlink() or path.stat().st_size > limit:
                return ""
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return ""

    def json_file(path):
        try:
            data = json.loads(small_text(path))
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    pins = json_file(root / "pins.json")
    freeze_text = small_text(root / "environment.freeze.txt")
    lines = [line.strip() for line in freeze_text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    # Direct URLs, editable paths and comments are intentionally excluded; these
    # could contain credentials or unrelated host paths in a modified environment.
    freeze = sorted(line for line in lines if package_line.fullmatch(line))
    resolved_direct_references = 0
    for line in lines:
        direct = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*) @ ", line)
        if direct:
            try:
                resolved = direct[1] + "==" + importlib.metadata.version(direct[1])
                if package_line.fullmatch(resolved):
                    freeze.append(resolved)
                    resolved_direct_references += 1
            except importlib.metadata.PackageNotFoundError:
                pass
    freeze.sort()
    versions = {"python": platform.python_version()}
    for name in ("torch", "torchvision", "torchaudio", "numpy", "Pillow", "fastapi", "uvicorn", "httpx", "transformers"):
        try:
            value = importlib.metadata.version(name)
            versions[name] = value if re.fullmatch(r"[A-Za-z0-9.!+_-]{1,100}", value) else None
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    status = small_text(root / "bootstrap.status", 64).strip()
    if status not in {"starting", "running", "failed"}:
        status = "unknown"
    components = {}
    for name, directory in (("comfyui", "ComfyUI"), ("hunyuan3", "ComfyUI/custom_nodes/ComfyUI-HunyuanImage3")):
        head = small_text(root / directory / ".git/HEAD", 128).strip()
        expected = pins.get(name, {}).get("commit")
        components[name] = {
            "commit": head if re.fullmatch(r"[a-f0-9]{40}", head) else None,
            "expected_commit": expected if isinstance(expected, str) and re.fullmatch(r"[a-f0-9]{40}", expected) else None,
        }
    models = []
    for item in pins.get("models", []):
        if not isinstance(item, dict):
            continue
        destination = item.get("destination", "")
        if not isinstance(destination, str) or not re.fullmatch(r"(?:diffusion_models|text_encoders|vae|loras|clip_vision)/[A-Za-z0-9_.-]{1,180}", destination):
            continue
        path = root / "ComfyUI/models" / destination
        receipt = json_file(path.with_suffix(path.suffix + ".verified.json"))
        try:
            stat = path.stat() if not path.is_symlink() else None
        except OSError:
            stat = None
        expected_sha = item.get("sha256")
        receipt_sha = receipt.get("sha256")
        expected_sha = expected_sha if isinstance(expected_sha, str) and checksum.fullmatch(expected_sha) else None
        receipt_sha = receipt_sha if isinstance(receipt_sha, str) and checksum.fullmatch(receipt_sha) else None
        expected_size = item.get("bytes") if type(item.get("bytes")) is int else None
        models.append({"file": destination, "expected_sha256": expected_sha, "verified_sha256": receipt_sha,
                       "expected_bytes": expected_size, "actual_bytes": stat.st_size if stat else None,
                       "verification": "cached_sha256_receipt",
                       "receipt_matches_file": bool(stat and expected_sha and expected_sha == receipt_sha and
                                                    stat.st_size == expected_size == receipt.get("size") and
                                                    stat.st_mtime_ns == receipt.get("mtime_ns"))})
    environment_signature = small_text(root / "environment.ready", 80).strip()
    image = pins.get("image")
    image = image if isinstance(image, str) and re.fullmatch(r"[A-Za-z0-9/_.:-]+@sha256:[a-f0-9]{64}", image) else None
    return {"bootstrap_status": status, "versions": versions, "components": components,
            "pinned_image": image,
            "environment_ready": bool(checksum.fullmatch(environment_signature)),
            "environment_signature": environment_signature if checksum.fullmatch(environment_signature) else None,
            "environment_freeze": "\n".join(freeze) + ("\n" if freeze else ""),
            "freeze_omitted_line_count": len(lines) - len(freeze),
            "freeze_direct_references_resolved_to_versions": resolved_direct_references, "models": models}
