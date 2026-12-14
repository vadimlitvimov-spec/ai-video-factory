"""RunPod v1, authenticated planner manager and Comfy clients.

No automatic HTTP retries on non-idempotent POSTs. All endpoints are fixed or
derived from validated pod IDs; credential values never enter exception text.
RunPod v1 retirement is currently scheduled for 2026-11-15: migrate and validate
the provider against v2 before then; do not swap API bases without schema work.
"""
from __future__ import annotations

import base64
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .models import (DEFAULT_MODEL, IDENTITY_COMPOSITE, MAX_IDENTITY_REFERENCES, MAX_REFERENCES, add_upscale, identity_prefix,
                     max_references, model_id, reference_count, flux_graph, z_image_graph)


class ProviderError(Exception):
    """Temporary provider failure; message intentionally contains no remote data."""


class ProviderRejected(ProviderError):
    """The provider or local validation definitively rejected the operation."""


class AmbiguousOperation(ProviderError):
    """A non-idempotent operation may have succeeded remotely."""


class ProviderOutdated(ProviderRejected):
    """The running pod was started with a manager that cannot take this many references."""


class UpscalerMissing(ProviderRejected):
    """The running pod has no upscale model file (booted before it was added, or its download failed)."""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never send a bearer credential to a redirected origin.
        return None


POD_ID = re.compile(r"^[a-z0-9]{8,40}$")
JOB_ID = re.compile(r"^[a-f0-9]{32}$")
PROMPT_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
MAX_RESPONSE = 64 * 1024 * 1024
MAX_IDENTITY_BYTES = 20 * 1024 * 1024


def _references(value):
    """Ordered references: legacy callers pass one value, newer ones a list (two with the heroine, else three)."""
    if value is None:
        return []
    items = list(value) if isinstance(value, (list, tuple)) else [value]
    if len(items) > MAX_REFERENCES or any(item is None for item in items):
        raise ProviderRejected()
    return items


def _reference_upload_name(job_id, index):
    return job_id + ("" if index == 0 else "-" + str(index + 1)) + ".png"


def _valid_reference_files(filenames):
    return (len(set(filenames)) == len(filenames) and all(
        isinstance(name, str) and re.fullmatch(r"personal/[a-f0-9]{32}" + ("" if index == 0 else "-" + str(index + 1)) + r"\.png", name)
        for index, name in enumerate(filenames)))


def _ssh_host_key(value):
    """Only an Ed25519 public key with the exact SSH wire representation."""
    if not isinstance(value, str) or len(value) > 200 or "\n" in value or "\r" in value:
        raise ProviderRejected()
    parts = value.split()
    if len(parts) != 2 or parts[0] != "ssh-ed25519":
        raise ProviderRejected()
    try:
        raw = base64.b64decode(parts[1], validate=True)
    except ValueError:
        raise ProviderRejected() from None
    if len(raw) != 51 or raw[:19] != b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20":
        raise ProviderRejected()
    return parts[0] + " " + parts[1]


def _ssh_file(value):
    if not isinstance(value, str) or any(char in value for char in ("\r", "\n", '"', "\x00")):
        raise ProviderRejected()
    path = Path(value)
    if not path.is_absolute() or not path.is_file():
        raise ProviderRejected()
    return path


def build_workflow(job, plan, reference_filename=None, config=None):
    """Fill a reviewed graph; model output can only supply text, never nodes.

    reference_filename is one uploaded filename or an ordered list of up to two.
    """
    try:
        selected = model_id(job)
    except ValueError:
        raise ProviderRejected() from None
    filenames = _references(reference_filename)
    if (not JOB_ID.fullmatch(str(job.get("id", ""))) or job.get("quality") != "draft"
            or any(type(job.get(k)) is not int or not 512 <= job[k] <= 2048 or job[k] % 16 for k in ("width", "height"))
            or type(job.get("seed")) is not int or not 0 <= job["seed"] < 2**53
            or not isinstance(plan, dict) or not isinstance(plan.get("prompt"), str)
            or not 1 <= len(plan["prompt"]) <= 16000 or "\x00" in plan["prompt"]
            or not _valid_reference_files(filenames) or len(filenames) > max_references(job.get("identity"))
            or type(job.get("upscale", 0)) not in (int, bool) or job.get("upscale", 0) not in (0, 1)):
        raise ProviderRejected()
    if selected in ("z_image", "flux2"):
        prompt = plan["prompt"] if plan.get("prompt_is_final") is True else review_prompt(job, plan)["prompt"]
        workflow = z_image_graph(job, prompt) if selected == "z_image" else flux_graph(job, prompt, filenames)
    else:
        workflow = _qwen_workflow(job, plan, filenames, config)
        if selected == "qwen_full":
            del workflow["153"]
            workflow["145"]["inputs"]["model"] = ["161", 0]
            if "203" in workflow:
                workflow["203"]["inputs"]["model"] = ["161", 0]
                workflow["145"]["inputs"]["model"] = ["203", 0]
            workflow["169"]["inputs"].update(steps=40, cfg=4.0)
    return add_upscale(workflow, job) if job.get("upscale") else workflow


def _choices(spec):
    """Comfy lists files as [[...]] for classic nodes and ["COMBO", {"options": [...]}] for newer ones."""
    if isinstance(spec, list) and spec:
        if isinstance(spec[0], list):
            return spec[0]
        if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list):
            return spec[1]["options"]
    return None


def _qwen_workflow(job, plan, reference_filenames=None, config=None):
    config = config or {}
    workflow_path = config.get("workflow_path") or Path(__file__).parent / "workflows" / "draft.json"
    try:
        workflow = json.loads(Path(workflow_path).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise ProviderRejected() from None
    expected = {
        "41": "LoadImage", "42": "LoadImage", "43": "FluxKontextImageScale",
        "160": "FluxKontextImageScale", "161": "UNETLoader", "162": "CLIPLoader",
        "146": "VAELoader", "153": "LoraLoaderModelOnly", "145": "ModelSamplingAuraFlow",
        "152": "CFGNorm", "151": "TextEncodeQwenImageEditPlus", "149": "TextEncodeQwenImageEditPlus",
        "147": "FluxKontextMultiReferenceLatentMethod", "148": "FluxKontextMultiReferenceLatentMethod",
        "170": "EmptySD3LatentImage", "169": "KSampler", "158": "VAEDecode", "9": "SaveImage",
    }
    if (not isinstance(workflow, dict) or set(workflow) != set(expected)
            or any(not isinstance(workflow[k], dict) or workflow[k].get("class_type") != v
                   or not isinstance(workflow[k].get("inputs"), dict) for k, v in expected.items())):
        raise ProviderRejected()
    if not JOB_ID.fullmatch(str(job.get("id", ""))) or job.get("quality") != "draft":
        raise ProviderRejected()
    if any(type(job.get(k)) is not int or not 512 <= job[k] <= 2048 or job[k] % 16 for k in ("width", "height")):
        raise ProviderRejected()
    if type(job.get("seed")) is not int or not 0 <= job["seed"] < 2**53:
        raise ProviderRejected()
    if not isinstance(plan, dict) or not isinstance(plan.get("prompt"), str) or not 1 <= len(plan["prompt"]) <= 16000:
        raise ProviderRejected()
    filenames = _references(reference_filenames)
    if not _valid_reference_files(filenames):
        raise ProviderRejected()

    workflow["170"]["inputs"].update(width=job["width"], height=job["height"], batch_size=1)
    workflow["169"]["inputs"].update(seed=job["seed"], steps=4, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0)
    workflow["9"]["inputs"]["filename_prefix"] = "personal/" + job["id"] + "/image"
    prompt = plan["prompt"] if plan.get("prompt_is_final") is True else plan["prompt"].strip()
    # Qwen-Image-Edit takes image1..image3. Two user references leave one slot for identity.
    if len(filenames) > max_references(job["identity"]):
        raise ProviderRejected()
    combined = job["identity"] and len(filenames) == MAX_IDENTITY_REFERENCES
    if job["identity"]:
        if combined:
            workflow["41"]["inputs"]["image"] = IDENTITY_COMPOSITE
            for node_id in ("42", "43"):
                del workflow[node_id]
            for node_id in ("151", "149"):
                workflow[node_id]["inputs"].pop("image2", None)
        else:
            workflow["41"]["inputs"]["image"] = "heroine_face.jpg"
            workflow["42"]["inputs"]["image"] = "heroine_sheet.jpg"
        if plan.get("prompt_is_final") is not True:
            prompt = identity_prefix(len(filenames)) + prompt
    else:
        # The fixed Lightning adapter is a generation accelerator, not an identity LoRA.
        for node_id in ("41", "42", "43", "160"):
            del workflow[node_id]
        for node_id in ("151", "149"):
            workflow[node_id]["inputs"].pop("image1", None)
            workflow[node_id]["inputs"].pop("image2", None)
            workflow[node_id]["inputs"].pop("image3", None)
    slots = (("image2", "image3") if combined else ("image3",)) if job["identity"] else ("image1", "image2", "image3")
    for index, filename in enumerate(filenames):
        load, scale = str(201 + 10 * index), str(202 + 10 * index)
        workflow[load] = {"class_type": "LoadImage", "inputs": {"image": filename}}
        workflow[scale] = {"class_type": "FluxKontextImageScale", "inputs": {"image": [load, 0]}}
        for node_id in ("151", "149"):
            workflow[node_id]["inputs"][slots[index]] = [scale, 0]
    workflow["151"]["inputs"]["prompt"] = prompt
    workflow["149"]["inputs"]["prompt"] = ""

    # A trained identity adapter must be explicitly evaluated and enabled first.
    if job["identity"] and config.get("enable_identity_lora") is True:
        lora = config.get("identity_lora_name", "")
        strength = config.get("identity_lora_strength", 0.8)
        if (config.get("lora_status") != "validated" or not re.fullmatch(r"[A-Za-z0-9_.-]+\.safetensors", lora)
                or isinstance(strength, bool) or not isinstance(strength, (int, float)) or not 0 <= strength <= 1.5):
            raise ProviderRejected()
        workflow["203"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": ["153", 0], "lora_name": lora, "strength_model": strength}}
        workflow["145"]["inputs"]["model"] = ["203", 0]
    # Every connection must refer to an extant node. No plan-controlled topology.
    for node in workflow.values():
        for value in node["inputs"].values():
            if isinstance(value, list) and (len(value) != 2 or str(value[0]) not in workflow or type(value[1]) is not int):
                raise ProviderRejected()
    return workflow


def review_prompt(job, plan):
    """Materialize the entire generation text, including identity reference roles."""
    prompt = plan["prompt"].strip()
    if model_id(job) == "z_image":
        # This change is visible in review, never made after approval.
        prompt = re.sub(r"\bno red cheek patches\b", "balanced natural facial skin tones with subtle natural color variation", prompt, flags=re.I)
        if job["identity"]:
            prompt = "h3r0ine woman, a 25-year-old adult woman. " + prompt
    elif job["identity"]:
        prompt = identity_prefix(reference_count(job)) + prompt
    if not 1 <= len(prompt) <= 16000 or "\x00" in prompt:
        raise ProviderRejected()
    return {"prompt": prompt, "prompt_is_final": True}


class RunPodProvider:
    API = "https://rest.runpod.io/v1"

    def __init__(self, config):
        self.config = dict(config)
        self.opener = build_opener(_NoRedirects())

    @property
    def configured(self):
        command = self.config.get("bootstrap_command")
        return (self.config.get("enabled") is True and bool(self.config.get("network_volume_id"))
                and bool(self.config.get("runpod_key_file"))
                and bool(self.config.get("image_name") or self.config.get("template_id"))
                and isinstance(command, list) and bool(command)
                and all(isinstance(item, str) and bool(item) for item in command))

    def _request(self, method, url, token, *, payload=None, raw=None, content_type=None, missing_ok=False, binary=False, busy_ok=False):
        headers = {"User-Agent": "Mozilla/5.0 PersonalStudio/1.0", "Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = raw
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
            content_type = "application/json"
        if content_type:
            headers["Content-Type"] = content_type
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=40) as response:
                data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise ProviderRejected()
            return data if binary else (json.loads(data) if data else {})
        except HTTPError as error:
            code = error.code
            error.close()
            if code == 404 and missing_ok:
                return None
            if code == 409 and busy_ok:
                return {"quiesced": False}
            # Proxy timeout/5xx is ambiguous for writes, even when an HTTP response arrived.
            if method == "POST" and (code >= 500 or code in (408, 429)):
                raise AmbiguousOperation() from None
            if code in (400, 401, 403, 404, 409, 413, 422):
                raise ProviderRejected() from None
            raise ProviderError() from None
        except (URLError, TimeoutError, socket.timeout, OSError, ValueError):
            if method == "POST":
                raise AmbiguousOperation() from None
            raise ProviderError() from None

    def _key(self):
        try:
            key = Path(self.config["runpod_key_file"]).read_text(encoding="utf-8").strip()
            if not key or "\n" in key or len(key) > 4096:
                raise ValueError()
            return key
        except (OSError, KeyError, ValueError):
            raise ProviderRejected() from None

    def validate_start(self):
        if not self.configured:
            raise ProviderRejected()
        self._key()
        self._bootstrap_env()
        workflow = self.config.get("workflow_path") or Path(__file__).parent / "workflows" / "draft.json"
        if not Path(workflow).is_file():
            raise ProviderRejected()

    def _bootstrap_env(self):
        values = self.config.get("bootstrap_env", {})
        allowed = {"PERSONAL_BOOTSTRAP_B64", "PERSONAL_BOOTSTRAP_SHA256", "PERSONAL_BUILD_JOBS"}
        if (not isinstance(values, dict) or set(values) - allowed
                or any(not isinstance(value, str) or not value or len(value) > 2 * 1024 * 1024 for value in values.values())):
            raise ProviderRejected()
        values = dict(values)
        if "PERSONAL_BOOTSTRAP_B64" in values or "PERSONAL_BOOTSTRAP_SHA256" in values:
            try:
                bundle = base64.b64decode(values["PERSONAL_BOOTSTRAP_B64"], validate=True)
                if hashlib.sha256(bundle).hexdigest() != values["PERSONAL_BOOTSTRAP_SHA256"]:
                    raise ValueError()
            except (KeyError, ValueError):
                raise ProviderRejected() from None
        if self.config.get("enable_ssh") is True:
            try:
                key = Path(self.config["public_key_file"]).read_text(encoding="utf-8").strip()
                if len(key) > 16384 or "\n" in key or "\r" in key:
                    raise ValueError()
                parts = key.split()
                if len(parts) < 2 or parts[0] not in ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521"):
                    raise ValueError()
                if not base64.b64decode(parts[1], validate=True):
                    raise ValueError()
                values["PUBLIC_KEY"] = key
            except (KeyError, OSError, ValueError):
                raise ProviderRejected() from None
        return values

    @staticmethod
    def _normalize_pod(pod):
        if not isinstance(pod, dict):
            raise ProviderError()
        clean = {key: pod.get(key) for key in ("id", "name", "networkVolumeId", "costPerHr", "adjustedCostPerHr", "createdAt", "desiredStatus") if key in pod}
        if not clean.get("networkVolumeId") and isinstance(pod.get("networkVolume"), dict):
            clean["networkVolumeId"] = pod["networkVolume"].get("id")
        return clean

    def create_pod(self, session):
        if not self.configured:
            raise ProviderRejected()
        command = self.config["bootstrap_command"]
        environment = self._bootstrap_env()
        environment.update(PERSONAL_POD_TOKEN=session["pod_token"], PERSONAL_SESSION_ID=session["id"])
        payload = {
            "name": session["name"], "computeType": "GPU", "cloudType": "SECURE",
            "gpuTypeIds": self.config.get("gpu_type_ids", ["NVIDIA A40"]), "gpuCount": 1,
            "gpuTypePriority": "custom", "dataCenterIds": self.config.get("data_center_ids", ["CA-MTL-1"]),
            "dataCenterPriority": "custom", "interruptible": False,
            "networkVolumeId": session["network_volume_id"], "volumeMountPath": "/workspace", "volumeInGb": 0,
            "containerDiskInGb": self.config.get("container_disk_gb", 120),
            "ports": ["8890/http"], "dockerEntrypoint": command[:1], "dockerStartCmd": command[1:],
            "env": environment,
        }
        if self.config.get("enable_ssh") is True:
            payload["ports"].append("22/tcp")
            payload["supportPublicIp"] = True
        if self.config.get("image_name"):
            payload["imageName"] = self.config["image_name"]
        else:
            payload["templateId"] = self.config["template_id"]
        pod = self._normalize_pod(self._request("POST", self.API + "/pods", self._key(), payload=payload))
        # v1 response variants sometimes omit the attached volume until a GET.
        if not pod.get("networkVolumeId") and pod.get("id"):
            pod = self.get_pod(pod["id"])
        return pod

    def find_pods(self, name):
        rows = self._request("GET", self.API + "/pods?includeNetworkVolume=true", self._key())
        if not isinstance(rows, list):
            raise ProviderError()
        return [self._normalize_pod(row) for row in rows if isinstance(row, dict) and row.get("name") == name]

    def get_pod(self, pod_id):
        if not isinstance(pod_id, str) or not POD_ID.fullmatch(pod_id):
            raise ProviderRejected()
        result = self._request("GET", self.API + "/pods/" + pod_id + "?includeNetworkVolume=true", self._key(), missing_ok=True)
        return self._normalize_pod(result) if result is not None else None

    def delete_pod(self, pod_id, *, legacy_session=None):
        adoption = self.config.get("adopt_existing_pod", {})
        manual_legacy_close = (isinstance(legacy_session, dict) and bool(legacy_session.get("legacy"))
            and bool(legacy_session.get("close_requested")) and pod_id == legacy_session.get("pod_id") == adoption.get("id")
            and legacy_session.get("name") == adoption.get("name")
            and legacy_session.get("network_volume_id") == adoption.get("network_volume_id"))
        if (not isinstance(pod_id, str) or not POD_ID.fullmatch(pod_id)
                or (pod_id in {"08rrduozg6ll0o", *self.config.get("protected_pod_ids", [])} and not manual_legacy_close)):
            raise ProviderRejected()
        self._request("DELETE", self.API + "/pods/" + pod_id, self._key(), missing_ok=True)

    @staticmethod
    def _manager(session):
        pod_id = session.get("pod_id", "")
        if not isinstance(pod_id, str) or not POD_ID.fullmatch(pod_id):
            raise ProviderRejected()
        return "https://" + pod_id + "-8890.proxy.runpod.net"

    def _pod_request(self, session, method, path, **kwargs):
        return self._request(method, self._manager(session) + path, session["pod_token"], **kwargs)

    def ready(self, session):
        try:
            health = self._pod_request(session, "GET", "/health")
        except ProviderError:
            # During image pull and bootstrap, RunPod's proxy commonly returns
            # 403/404/5xx before the manager is listening. The Store's startup
            # deadline decides when that unavailability requires attention.
            return False
        return isinstance(health, dict) and health.get("ready") is True

    def start_plan(self, session, job, reference_path):
        paths = _references(reference_path)
        reference = None
        if len(paths) == 1:
            # Unchanged single-reference payload keeps the manager's idempotency digest.
            reference = {"mime": "image/png", "base64": base64.b64encode(Path(paths[0]).read_bytes()).decode("ascii")}
        payload = {
            "job_id": job["id"], "prompt": job["prompt"], "reference": reference,
            "identity": bool(job["identity"]), "width": job["width"], "height": job["height"]}
        if len(paths) > MAX_IDENTITY_REFERENCES:
            # Pods keep the manager they booted with; older ones accept at most two.
            health = self._pod_request(session, "GET", "/health")
            if not isinstance(health, dict) or health.get("max_references", 1) < len(paths):
                raise ProviderOutdated()
        if len(paths) > 1:
            payload["references"] = [self._planner_image(path) for path in paths]
        if model_id(job) != DEFAULT_MODEL:
            payload["image_model"] = model_id(job)
        return self._pod_request(session, "POST", "/plan", payload=payload)

    @staticmethod
    def _planner_image(path):
        """The planner downsizes to 1536 px anyway; two originals could exceed the manager body cap."""
        from PIL import Image
        with Image.open(path) as picture:
            picture.load()
            picture = picture.convert("RGB")
            picture.thumbnail((1536, 1536))
            output = io.BytesIO()
            picture.save(output, format="JPEG", quality=92)
        return {"mime": "image/jpeg", "base64": base64.b64encode(output.getvalue()).decode("ascii")}

    def get_plan(self, session, job_id):
        if not JOB_ID.fullmatch(job_id):
            raise ProviderRejected()
        result = self._pod_request(session, "GET", "/plan/" + job_id, missing_ok=True)
        if result is not None and not isinstance(result, dict):
            raise ProviderError()
        return result

    def upload_reference(self, session, job_id, reference_path, index=0):
        if not JOB_ID.fullmatch(job_id) or type(index) is not int or not 0 <= index < MAX_REFERENCES:
            raise ProviderRejected()
        return self._upload_input(session, _reference_upload_name(job_id, index), Path(reference_path).read_bytes())

    def _upload_input(self, session, filename, data):
        boundary = "----PersonalStudio" + secrets.token_hex(16)
        chunks = []
        for name, value in (("type", "input"), ("subfolder", "personal"), ("overwrite", "true")):
            chunks.append(("--" + boundary + '\r\nContent-Disposition: form-data; name="' + name + '"\r\n\r\n' + value + "\r\n").encode())
        chunks.append(("--" + boundary + '\r\nContent-Disposition: form-data; name="image"; filename="' + filename + '"\r\nContent-Type: image/png\r\n\r\n').encode())
        chunks.extend((data, ("\r\n--" + boundary + "--\r\n").encode()))
        result = self._pod_request(session, "POST", "/comfy/upload/image", raw=b"".join(chunks), content_type="multipart/form-data; boundary=" + boundary)
        if not isinstance(result, dict) or result.get("name") != filename or result.get("subfolder") != "personal":
            raise ProviderRejected()
        return "personal/" + filename

    def _identity_composite(self):
        root = Path(os.environ.get("PERSONAL_STUDIO_ROOT", "/srv/video-factory/personal"))
        path = Path(self.config.get("identity_composite_path") or root / "identity" / "heroine_identity.png")
        try:
            data = path.read_bytes()
        except OSError:
            raise ProviderRejected() from None
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > MAX_IDENTITY_BYTES:
            raise ProviderRejected()
        return data

    def upload_identity(self, session):
        """Same fixed file for every job; overwriting it is idempotent."""
        filename = self._upload_input(session, IDENTITY_COMPOSITE.split("/", 1)[1], self._identity_composite())
        if filename != IDENTITY_COMPOSITE:
            raise ProviderRejected()
        return filename

    def prepare_workflow(self, session, job, plan, reference_path):
        paths = _references(reference_path)
        selected = model_id(job)
        if len(paths) > max_references(job["identity"]):
            raise ProviderRejected()
        filenames = None
        if paths and selected != "z_image":
            filenames = [self.upload_reference(session, job["id"], path, index) for index, path in enumerate(paths)]
            if job["identity"] and len(paths) == MAX_IDENTITY_REFERENCES:
                self.upload_identity(session)
        workflow = build_workflow(job, plan, filenames, self.config)
        nodes = self._pod_request(session, "GET", "/comfy/object_info")
        if not isinstance(nodes, dict) or any(node["class_type"] not in nodes for node in workflow.values()):
            raise ProviderRejected()
        for node in workflow.values():
            required = nodes[node["class_type"]].get("input", {}).get("required", {})
            for key in ("unet_name", "clip_name", "vae_name", "lora_name", "model_name"):
                if key in node["inputs"]:
                    choices = _choices(required.get(key))
                    if not choices or node["inputs"][key] not in choices:
                        raise UpscalerMissing() if node["class_type"] == "UpscaleModelLoader" else ProviderRejected()
        return workflow

    def submit_prompt(self, session, job_id, workflow):
        result = self._pod_request(session, "POST", "/comfy/prompt", payload={
            "prompt": workflow, "client_id": "personal-" + session["id"],
            "extra_data": {"personal_job_id": job_id, "personal_session_id": session["id"]}})
        prompt_id = result.get("prompt_id") if isinstance(result, dict) else None
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id):
            raise AmbiguousOperation()
        return prompt_id

    @staticmethod
    def _match_prompt(entry, job_id, session_id):
        # Comfy queue/history tuple: number, prompt_id, graph, extra_data, outputs.
        if not isinstance(entry, (list, tuple)) or len(entry) < 4 or not isinstance(entry[3], dict):
            return None
        if entry[3].get("personal_job_id") == job_id and entry[3].get("personal_session_id") == session_id:
            return str(entry[1])
        return None

    def _queue(self, session):
        queue = self._pod_request(session, "GET", "/comfy/queue")
        if not isinstance(queue, dict) or any(not isinstance(queue.get(k), list) for k in ("queue_running", "queue_pending")):
            raise ProviderError()
        return queue["queue_running"] + queue["queue_pending"]

    def find_prompt(self, session, job_id):
        entries = self._queue(session)
        history = self._pod_request(session, "GET", "/comfy/history")
        if not isinstance(history, dict):
            raise ProviderError()
        entries += [row.get("prompt") for row in history.values() if isinstance(row, dict)]
        matches = {match for row in entries if (match := self._match_prompt(row, job_id, session["id"]))}
        if len(matches) > 1:
            raise AmbiguousOperation()
        return next(iter(matches)) if matches else None

    def poll_prompt(self, session, prompt_id):
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id):
            raise ProviderRejected()
        history = self._pod_request(session, "GET", "/comfy/history/" + prompt_id)
        if not isinstance(history, dict):
            raise ProviderError()
        record = history.get(prompt_id)
        if record:
            status = record.get("status", {})
            if status.get("status_str") == "error":
                return {"status": "failed"}
            images = record.get("outputs", {}).get("9", {}).get("images", [])
            if status.get("completed") and images:
                return {"status": "complete", "outputs": images}
            if status.get("completed"):
                return {"status": "failed"}
            return {"status": "pending"}
        entries = self._queue(session)
        if any(isinstance(row, list) and len(row) > 1 and row[1] == prompt_id for row in entries):
            return {"status": "pending"}
        # Read history a second time to close the queue -> history transition race.
        history = self._pod_request(session, "GET", "/comfy/history/" + prompt_id)
        if isinstance(history, dict) and prompt_id in history:
            return {"status": "pending"}
        return {"status": "missing"}

    def download_image(self, session, output):
        if not isinstance(output, dict) or output.get("type", "output") != "output":
            raise ProviderRejected()
        filename, subfolder = output.get("filename"), output.get("subfolder", "")
        if (not isinstance(filename, str) or not filename or len(filename) > 240 or "/" in filename or "\\" in filename
                or not isinstance(subfolder, str) or "\\" in subfolder or "\x00" in filename + subfolder
                or PurePosixPath(subfolder).is_absolute() or ".." in PurePosixPath(subfolder).parts):
            raise ProviderRejected()
        return self._pod_request(session, "GET", "/comfy/view?" + urlencode({"filename": filename, "subfolder": subfolder, "type": "output"}), binary=True)

    def queue_idle(self, session):
        health = self._pod_request(session, "GET", "/health")
        if not isinstance(health, dict) or health.get("training_active") or health.get("planner_active"):
            return False
        return not self._queue(session)

    def purge_job(self, session, job):
        """Run a fixed, trusted per-job eraser on an already-owned active pod."""
        if (not isinstance(session, dict) or not isinstance(job, dict) or set(job) != {"id", "session_id"}
                or not all(isinstance(value, str) and JOB_ID.fullmatch(value)
                           for value in (session.get("id"), job.get("id"), job.get("session_id")))
                or not isinstance(session.get("pod_id"), str) or not POD_ID.fullmatch(session["pod_id"])
                or session.get("legacy") or session.get("phase") != "ready"
                or session.get("status") not in ("ready", "closing", "needs_attention")
                or session.get("network_volume_id") != self.config.get("network_volume_id")
                or not session.get("network_volume_id")
                or not re.fullmatch(r"personal-[a-f0-9]{8}-" + session["id"], str(session.get("name", "")))
                or session["pod_id"] in {"08rrduozg6ll0o", *self.config.get("protected_pod_ids", [])}):
            raise ProviderRejected()
        pod_id = session["pod_id"]
        pod = self._request("GET", self.API + "/pods/" + pod_id + "?includeNetworkVolume=true", self._key())
        normalized = self._normalize_pod(pod)
        if (normalized.get("id") != pod_id or normalized.get("name") != session["name"]
                or normalized.get("networkVolumeId") != session["network_volume_id"]
                or normalized.get("desiredStatus") != "RUNNING"):
            raise ProviderRejected()
        try:
            address = ipaddress.ip_address(pod["publicIp"])
            port = pod["portMappings"]["22"]
            if not address.is_global or type(port) is not int or not 1 <= port <= 65535:
                raise ValueError()
            private_key = _ssh_file(self.config.get("ssh_private_key_file"))
            timeout = self.config.get("ssh_timeout_seconds", 45)
            if type(timeout) is not int or not 10 <= timeout <= 120:
                raise ValueError()
            binary = self.config.get("ssh_binary", "ssh")
            if not isinstance(binary, str) or not binary or "\x00" in binary:
                raise ValueError()
            source = Path(__file__).with_name("purge_remote.py").read_text(encoding="utf-8")
            payload = {"job_id": job["id"], "original_session_id": job["session_id"],
                       "active_session_id": session["id"], "pod_id": pod_id}
            # python3 - consumes source from stdin. JSON remains a string argument
            # to a fixed helper entry point, never shell text or generated commands.
            wire = (source + "\nraise SystemExit(main(" + repr(json.dumps(payload, separators=(",", ":"))) + "))\n").encode("utf-8")
            if len(wire) > 128 * 1024:
                raise ValueError()
            try:
                health = self._pod_request(session, "GET", "/health")
            except ProviderError:
                health = {}
            key = health.get("ssh_host_key") if isinstance(health, dict) else None
            if key is not None:
                key = _ssh_host_key(key)  # A present but invalid key fails closed.
            with tempfile.TemporaryDirectory(prefix="personal-purge-", dir=self._ssh_runtime_dir()) as folder:
                if key is not None:
                    known_hosts = Path(folder) / "known_hosts"
                    alias = "personal-" + pod_id
                    known_hosts.write_text(alias + ",[" + alias + "]:" + str(port) + " " + key + "\n", encoding="ascii")
                    known_hosts.chmod(0o600)
                else:
                    known_hosts = _ssh_file(self.config.get("ssh_known_hosts_file"))
                    alias = None
                options = ["BatchMode=yes", "IdentitiesOnly=yes", "IdentityAgent=none", "StrictHostKeyChecking=yes",
                           'UserKnownHostsFile="' + known_hosts.as_posix() + '"', "GlobalKnownHostsFile=" + os.devnull,
                           "UpdateHostKeys=no", "PasswordAuthentication=no", "KbdInteractiveAuthentication=no",
                           "PreferredAuthentications=publickey", "ConnectTimeout=10", "ConnectionAttempts=1",
                           "LogLevel=ERROR", "ClearAllForwardings=yes", "RequestTTY=no"]
                if alias:
                    options.append("HostKeyAlias=" + alias)
                argv = [binary, "-F", os.devnull, "-T", "-p", str(port), "-i", str(private_key)]
                for option in options:
                    argv.extend(["-o", option])
                argv.extend(["--", "root@" + str(address), "python3", "-"])
                environment = {name: os.environ[name] for name in ("PATH", "SystemRoot", "WINDIR", "LANG", "LC_ALL") if name in os.environ}
                result = subprocess.run(argv, input=wire, capture_output=True, timeout=timeout, shell=False, env=environment)
            if result.returncode != 0 or len(result.stdout) > 4096:
                raise ProviderError()
            acknowledgement = json.loads(result.stdout)
            if not isinstance(acknowledgement, dict) or set(acknowledgement) != {"purged"} or acknowledgement["purged"] is not True:
                raise ProviderError()
            return {"purged": True}
        except (KeyError, OSError, ValueError, TypeError, subprocess.SubprocessError):
            # Do not expose SSH diagnostics, credentials, helper content or paths.
            raise ProviderError() from None

    def _ssh_runtime_dir(self):
        folder = Path(self.config.get("ssh_runtime_dir") or
                      Path(os.environ.get("PERSONAL_STUDIO_ROOT", "/srv/video-factory/personal")) / "ssh")
        if not folder.is_absolute() or any(char in str(folder) for char in ("\r", "\n", '"', "\x00")):
            raise ProviderRejected()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        return str(folder)

    def quiesce(self, session):
        # Manager atomically persists closing + holds the cross-process GPU lock.
        # Repeated quiesce is safe; it is not a paid generation/submission.
        result = self._pod_request(session, "POST", "/quiesce", payload={}, busy_ok=True)
        return isinstance(result, dict) and result.get("quiesced") is True

    def legacy_queue_idle(self, session):
        adoption = self.config.get("adopt_existing_pod", {})
        expected = "https://" + session["pod_id"] + "-8188.proxy.runpod.net"
        if adoption.get("legacy_comfy_url", "").rstrip("/") != expected:
            raise ProviderRejected()
        queue = self._request("GET", expected + "/queue", None)
        if not isinstance(queue, dict) or any(not isinstance(queue.get(k), list) for k in ("queue_running", "queue_pending")):
            raise ProviderError()
        return not queue["queue_running"] and not queue["queue_pending"]
