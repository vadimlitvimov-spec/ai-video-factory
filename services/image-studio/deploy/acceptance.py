#!/usr/bin/env python3
"""Opt-in acceptance on a GPU already started manually by the owner.

Run on the project server, using its venv, one phase at a time. No credentials
are needed: the isolated service's loopback API is the only target. This script
does not run on import. Preserve --state between phases. JSON-lines go to stdout.
Generation consumes the current GPU budget. This script never starts, stops,
restarts, deletes a GPU, or changes its automatic shutdown settings.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import io
import json
import math
import os
from pathlib import Path
import statistics
import sqlite3
import sys
import time
from urllib.parse import urlparse
import uuid

import httpx
from PIL import Image, ImageDraw, ImageStat

PROMPT = (
    "Photorealistic studio still life of an ivory ceramic coffee cup and saucer "
    "on a pale oak table, a small matte ceramic vase beside it, soft daylight "
    "from the left, natural ceramic texture, gentle realistic shadows, neutral "
    "background, balanced composition, professional product photography, no text."
)
REFERENCE_PROMPT = (
    "Photorealistic tabletop still life of simple ceramic objects. Combine the "
    "shapes and muted color palette of the reference images in one coherent "
    "composition, matte ceramic textures, soft side window light, natural "
    "shadows on a wooden table, neutral background, no people, no text."
)
TERMINAL = {"completed", "cancelled", "failed"}
PHASES = ("base", "queue", "active_cancel", "refs", "sizes", "upscale")
GENERATION_RESERVE_SECONDS = 900 + 120


def emit(event, **data):
    print(json.dumps({"timestamp": time.time(), "event": event, **data}, ensure_ascii=False), flush=True)


class Acceptance:
    def __init__(self, args):
        self.args = args
        parsed = urlparse(args.base_url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("This script only targets the local isolated service")
        self.api = args.base_url.rstrip("/") + "/api/images"
        self.client = httpx.Client(timeout=httpx.Timeout(175, connect=5), trust_env=False)
        self.path = Path(args.state)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.state = json.loads(self.path.read_text()) if self.path.exists() else {
            "run_id": uuid.uuid4().hex[:16], "created_at": time.time(), "jobs": {}, "references": [], "phases": {}, "results": {}}
        self.deadline = time.monotonic() + args.timeout
        self.last_status = None
        self.config = self.call("GET", "/config")
        self.save()

    def save(self):
        temporary = self.path.with_suffix(".new")
        temporary.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(temporary, 0o600)
        temporary.replace(self.path)

    def call(self, method, path, **kwargs):
        if method.upper() not in {'GET', 'HEAD'} and (path.startswith('/gpu/') or path == '/settings'):
            raise ValueError('GPU lifecycle and settings are controlled manually, never by acceptance phases')
        response = self.client.request(method, self.api + path, **kwargs)
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "API request failed")
            except ValueError:
                detail = "API request failed"
            raise RuntimeError(f"{method} {path}: HTTP {response.status_code}: {detail}")
        return response.json()

    def status(self):
        status = self.call("GET", "/status")
        selected = {key: status["gpu"].get(key) for key in ("state", "message", "estimated_spend", "idle_timeout")}
        active = [{key: job.get(key) for key in ("id", "status", "stage", "progress")} for job in status["jobs"] if job["id"] in self.state["jobs"].values()]
        key = json.dumps({"state": selected["state"], "jobs": active}, sort_keys=True)
        if key != self.last_status:
            emit("status", gpu=selected, jobs=active)
            self.last_status = key
        return status

    def pause(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError('Acceptance phase deadline exceeded; inspect tasks and use the UI GPU off button manually if needed')
        time.sleep(min(self.args.poll, max(0, self.deadline - time.monotonic())))

    def params(self, label, **overrides):
        return {"idempotency_key": f"acceptance_{self.state['run_id']}_{label}", "prompt": PROMPT,
                "aspect": "1:1", "resolution": "base", "format": "png", "count": 1,
                "seed": 472819, "steps": 20, "cfg": 5.5, "references": [], "reference_strength": 0.65,
                **overrides}

    def submit(self, label, body=None):
        body = body or self.params(label)
        self.require_allocated_gpu(allow_generating=True)
        job = self.call("POST", "/jobs", json=body)
        if label in self.state["jobs"] and self.state["jobs"][label] != job["id"]:
            raise AssertionError("Idempotent resubmission changed the task id")
        self.state["jobs"][label] = job["id"]
        self.save()
        emit("submitted", label=label, job_id=job["id"], status=job["status"])
        return job

    def wait_job(self, job_id, expected="completed"):
        seen_states = []
        while True:
            status = self.status()
            if status["gpu"]["state"] not in seen_states:
                seen_states.append(status["gpu"]["state"])
            job = next((job for job in status["jobs"] if job["id"] == job_id), None)
            if job is None:
                raise AssertionError("Created task is missing from history")
            if job["status"] in TERMINAL:
                if job["status"] != expected:
                    raise AssertionError(f"Task {job_id}: {job['status']}; expected {expected}; {job.get('error') or ''}")
                job["observed_gpu_states"] = seen_states
                return job
            self.pause()

    def verify_outputs(self, job, expected_count=None):
        params = job["params"]
        expected_count = params["count"] if expected_count is None else expected_count
        assert len(job["outputs"]) == expected_count, "Incorrect result count"
        dimensions = self.config["aspects"][params["aspect"]]
        scale = 2 if params["resolution"] == "2x" else 1
        expected_dimensions = [value * scale for value in dimensions]
        expected_format = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}[params["format"]]
        verified = []
        for output in job["outputs"]:
            assert output["url"].startswith("/api/images/files/"), "Unexpected result URL"
            response = self.client.get(self.args.base_url.rstrip("/") + output["url"])
            response.raise_for_status()
            data = response.content
            checksum = hashlib.sha256(data).hexdigest()
            assert checksum == output["sha256"], "Saved file checksum mismatch"
            with Image.open(io.BytesIO(data)) as image:
                assert image.format == expected_format, "Incorrect file format"
                image.load()
                assert list(image.size) == expected_dimensions, "Incorrect image dimensions"
                deviation = statistics.mean(ImageStat.Stat(image.convert("RGB")).stddev)
                assert deviation > 2, "Result appears empty or nearly uniform"
                pixel_hash = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
            verified.append({"name": output["name"], "url": output["url"], "bytes": len(data), "dimensions": expected_dimensions,
                             "format": expected_format, "sha256": checksum, "pixel_sha256": pixel_hash, "pixel_stddev": round(deviation, 3)})
        self.state["results"][job["id"]] = verified
        self.save()
        emit("outputs_verified", job_id=job["id"], outputs=verified, metrics=job.get("metrics", {}))
        return verified

    def saved_files_survive(self):
        checked = 0
        for results in self.state["results"].values():
            for output in results:
                response = self.client.get(self.args.base_url.rstrip("/") + output["url"])
                response.raise_for_status()
                assert hashlib.sha256(response.content).hexdigest() == output["sha256"], "Result changed after GPU release"
                checked += 1
        assert checked, "There are no saved results to check"
        emit("persistent_results_verified", count=checked)
        return checked

    def base(self):
        before = self.require_allocated_gpu(require_idle=True)
        body = self.params("base")
        started = time.monotonic()
        # Two simultaneous button clicks must create exactly one task.
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(lambda _: self.call("POST", "/jobs", json=body), range(2)))
        assert answers[0]["id"] == answers[1]["id"], "Duplicate clicks created two tasks"
        self.state["jobs"]["base"] = answers[0]["id"]
        self.save()
        job = self.wait_job(answers[0]["id"])
        self.verify_outputs(job)
        return {"idempotency": True, "initial_gpu_state": before["gpu"]["state"],
                "observed_gpu_states": job["observed_gpu_states"], "elapsed_seconds": round(time.monotonic() - started, 2),
                "cold_start_test": False, "gpu_control": "manual"}

    def queue(self):
        self.require_allocated_gpu(require_idle=True)
        first = self.submit("queue_landscape", self.params("queue_landscape", aspect="16:9", format="jpeg", steps=32))
        second = self.submit("queue_cancel", self.params("queue_cancel", aspect="3:4", format="webp"))
        second_initial = second["status"]
        self.call("POST", f"/jobs/{second['id']}/cancel", json={})
        cancelled = self.wait_job(second["id"], expected="cancelled")
        assert not cancelled["outputs"], "Queued cancellation unexpectedly produced a result"
        completed = self.wait_job(first["id"])
        self.verify_outputs(completed)
        return {"first_job": first["id"], "cancelled_job": second["id"], "cancelled_initial_state": second_initial}

    def require_allocated_gpu(self, *, allow_generating=False, require_idle=False):
        """Check each phase and submit; the service also fences concurrent manual stops."""
        status = self.status()
        gpu = status['gpu']
        allowed = {'ready', 'generating'} if allow_generating else {'ready'}
        assert gpu.get('state') in allowed and gpu.get('allocated') is True, 'Start GPU manually in the UI and wait until ready; this script never starts a GPU'
        if require_idle:
            assert not any(job['status'] not in TERMINAL for job in status['jobs']), 'Wait for all existing tasks before starting an acceptance phase'
        started = gpu.get('active_since')
        assert isinstance(started, (int, float)) and math.isfinite(started), 'Current GPU session start is unknown'
        original = getattr(self, 'gpu_session_started', None)
        assert original is None or original == started, 'GPU session changed during this phase; no task was submitted to the replacement session'
        hard_deadline = gpu.get('hard_deadline')
        if hard_deadline is None:
            runtime = gpu.get('max_runtime')
            assert isinstance(runtime, (int, float)) and math.isfinite(runtime), 'GPU hard deadline is unavailable'
            hard_deadline = started + runtime
        assert isinstance(hard_deadline, (int, float)) and math.isfinite(hard_deadline), 'GPU hard deadline is invalid'
        assert hard_deadline - time.time() > GENERATION_RESERVE_SECONDS, 'Too little GPU time remains before the emergency deadline; no new task was submitted'
        # Manual mode reports None: old last_used must not reject a manually
        # kept GPU. Keep the guard when reading a previous service version.
        idle = status.get('settings', {}).get('idle_timeout')
        if idle is not None:
            last_used = gpu.get('last_used')
            assert last_used is not None and time.time()-last_used < idle-15, 'GPU is too close to automatic idle shutdown'
        self.gpu_session_started = started
        return status

    def require_warm_idle_gpu(self):
        """Active cancellation proves prompt acceptance from the read-only DB."""
        status = self.require_allocated_gpu(require_idle=True)
        assert Path(self.args.database).is_file(), 'Read-only task database is required to prove ComfyUI accepted the task'
        return status

    def accepted_prompt(self, job_id):
        # Read only the isolated section's database. The public API correctly
        # hides prompt_id; status=generating alone is set before the POST and
        # therefore does not prove an active-generation cancellation was tested.
        uri = Path(self.args.database).resolve().as_uri()+'?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            row = db.execute('SELECT prompt_id,current_index FROM jobs WHERE id=?',(job_id,)).fetchone()
        return bool(row and row[0]), int(row[1]) if row else None

    def wait_active_job(self, job_id):
        while True:
            status = self.status()
            job = next((job for job in status['jobs'] if job['id']==job_id),None)
            assert job is not None, 'Created task vanished'
            accepted,index = self.accepted_prompt(job_id)
            if job['status']=='generating' and status['gpu']['state']=='generating' and accepted:
                emit('active_generation_observed',job_id=job_id,accepted_by_comfyui=True,
                     current_index=index,completed_outputs_before_cancel=len(job['outputs']),
                     metrics=job.get('metrics',{}))
                return job
            if job['status'] in TERMINAL:
                raise AssertionError('Task finished before an accepted active generation was observed; cancellation test is inconclusive, no automatic paid retry')
            self.pause()

    def verify_cancelled_outputs(self,job):
        assert job['status']=='cancelled', 'The cancellation did not take effect'
        assert len(job['outputs']) < job['params']['count'], 'All outputs finished before cancellation; test is inconclusive'
        # Any completed image must remain a valid, downloadable project file.
        self.verify_outputs(job,expected_count=len(job['outputs']))

    def active_cancel(self):
        before = self.require_warm_idle_gpu()
        original_start = before['gpu'].get('active_since')
        task = self.submit('active_cancel',self.params('active_cancel',steps=60,count=2))
        observed = self.wait_active_job(task['id'])
        started = time.monotonic()
        self.call('POST',f"/jobs/{task['id']}/cancel",json={})
        cancelled = self.wait_job(task['id'],expected='cancelled')
        self.verify_cancelled_outputs(cancelled)
        while True:
            status = self.status()
            if status['gpu']['state']=='ready':
                break
            assert status['gpu']['state'] not in {'off','error'}, 'Cancelling one task unexpectedly stopped the GPU or left it in error'
            self.pause()
        assert status['gpu'].get('active_since')==original_start, 'GPU session changed during cancellation'
        checked = self.saved_files_survive()
        return {'job_id':task['id'],'accepted_by_comfyui':True,'status_at_cancel':observed['status'],
                'cancel_to_terminal_seconds':round(time.monotonic()-started,2),
                'outputs_saved':len(cancelled['outputs']),'gpu_after':'ready','same_gpu_session':True,
                'saved_results_checked':checked}

    def fixtures(self):
        for ref in self.state["references"]:
            response = self.client.get(self.api + "/references/" + ref["id"])
            response.raise_for_status()
        if len(self.state["references"]) == 6:
            return self.state["references"]
        directory = self.path.parent / "acceptance-fixtures"
        directory.mkdir(exist_ok=True)
        colors = ["#d5bdb0", "#9da89c", "#a4b6c5", "#d4c898", "#a7a4b5", "#c99783"]
        refs = list(self.state["references"])
        for index in range(len(refs), 6):
            color = colors[index]
            image = Image.new("RGB", (640, 640), "#e4dfd6")
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 425, 640, 640), fill="#bca78b")
            draw.ellipse((135, 400, 515, 485), fill="#9e8b75")
            if index == 0:  # cup and handle
                draw.rounded_rectangle((190, 240, 390, 440), radius=35, fill=color)
                draw.ellipse((210, 225, 370, 270), fill="#eee9df", outline="#988578", width=7)
                draw.arc((335, 275, 460, 400), -90, 90, fill=color, width=30)
            elif index == 1:  # vase
                draw.polygon([(275, 175), (365, 175), (350, 275), (425, 365), (395, 445), (245, 445), (215, 365), (290, 275)], fill=color)
                draw.ellipse((275, 165, 365, 190), fill="#7d887c")
            elif index == 2:  # sphere
                draw.ellipse((205, 215, 435, 445), fill=color)
                draw.ellipse((245, 245, 315, 300), fill="#c7d2db")
            elif index == 3:  # cylinder
                draw.rectangle((220, 220, 420, 420), fill=color)
                draw.ellipse((220, 385, 420, 455), fill=color)
                draw.ellipse((220, 185, 420, 255), fill="#e5ddbb")
            elif index == 4:  # cube
                draw.polygon([(195, 260), (340, 210), (455, 290), (310, 340)], fill="#c4c0d0")
                draw.polygon([(195, 260), (310, 340), (310, 465), (195, 385)], fill=color)
                draw.polygon([(310, 340), (455, 290), (455, 415), (310, 465)], fill="#8b879b")
            else:  # bowl
                draw.pieslice((170, 220, 470, 470), 0, 180, fill=color)
                draw.ellipse((170, 290, 470, 360), fill="#ead0bf", outline=color, width=14)
            path = directory / f"neutral-reference-{index + 1}.png"
            image.save(path)
            uploaded = self.call("POST", "/references", files={"file": (path.name, path.read_bytes(), "image/png")})
            refs.append({"id": uploaded["id"], "weight": [0.5, 0.65, 0.8, 1.0, 1.15, 1.3][index]})
            self.state["references"] = refs
            self.save()
        self.state["references"] = refs
        self.save()
        return refs

    def refs(self):
        self.require_allocated_gpu(require_idle=True)
        refs = self.fixtures()
        submitted = self.submit("six_refs", self.params("six_refs", prompt=REFERENCE_PROMPT, references=refs, steps=32))
        job = self.wait_job(submitted["id"])
        assert job["params"]["references"] == refs and len(refs) == 6, "Reference list or influence values changed"
        self.verify_outputs(job)
        peak = job.get("metrics", {}).get("peak_vram_observed_bytes", 0)
        assert peak > 0, "Generation succeeded, but no VRAM observation was recorded"
        return {"job_id": job["id"], "reference_count": 6, "metrics": job["metrics"]}

    def sizes(self):
        self.require_allocated_gpu(require_idle=True)
        jobs = []
        formats = ["png", "jpeg", "webp", "png", "jpeg"]
        for index, aspect in enumerate(("1:1", "4:3", "3:4", "16:9", "9:16")):
            label = "size_" + aspect.replace(":", "_")
            job = self.wait_job(self.submit(label, self.params(label, aspect=aspect, format=formats[index]))["id"])
            results = self.verify_outputs(job)
            jobs.append({"aspect": aspect, "job_id": job["id"], "format": formats[index], "dimensions": results[0]["dimensions"]})
        repeated = self.wait_job(self.submit("repeat_seed", self.params("repeat_seed"))["id"])
        repeated_result = self.verify_outputs(repeated)[0]
        baseline = self.state["results"][self.state["jobs"]["size_1_1"]][0]
        comparison = {"file_equal": baseline["sha256"] == repeated_result["sha256"],
                      "pixels_equal": baseline["pixel_sha256"] == repeated_result["pixel_sha256"]}
        if self.args.strict_seed:
            assert comparison["pixels_equal"], "Identical seed and parameters produced different pixels"
        emit("seed_comparison", **comparison, note="Bitwise identity is observed evidence, not a promise across hardware/runtime changes")
        return {"sizes": jobs, "seed_comparison": comparison}

    def upscale(self):
        self.require_allocated_gpu(require_idle=True)
        job = self.wait_job(self.submit("upscale", self.params("upscale", resolution="2x"))["id"])
        self.verify_outputs(job)
        return {"job_id": job["id"], "method": "Lanczos 2x, no detail synthesis", "dimensions": [2048, 2048]}

    def run(self):
        if self.state["phases"].get(self.args.phase, {}).get("ok"):
            emit("phase_already_completed", phase=self.args.phase, result=self.state["phases"][self.args.phase],
                 note="No generation was repeated. Older records without gpu_control=manual remain historical evidence of the previous mode.")
            self.client.close()
            return
        emit("phase_started", phase=self.args.phase, run_id=self.state["run_id"], timeout_seconds=self.args.timeout)
        started = time.monotonic()
        try:
            result = getattr(self, self.args.phase)()
            record = {"ok": True, "gpu_control": "manual", "elapsed_seconds": round(time.monotonic() - started, 2), **result}
            self.state["phases"][self.args.phase] = record
            self.save()
            emit("phase_completed", phase=self.args.phase, **record)
        except Exception as error:
            self.state["phases"][self.args.phase] = {"ok": False, "error": str(error), "elapsed_seconds": round(time.monotonic() - started, 2)}
            self.save()
            emit("phase_failed", phase=self.args.phase, error=str(error),
                 note="Inspect tasks and use the UI GPU off button manually if needed. This script does not release GPU. Emergency time/budget protections remain enabled; idle shutdown is disabled.")
            raise
        finally:
            self.client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    parser.add_argument("--base-url", default="http://127.0.0.1:8895")
    parser.add_argument("--state", default=str(Path(os.getenv("IMAGES_DATA", "/var/lib/video-factory-images")) / "runtime/acceptance.json"))
    parser.add_argument("--database", default=str(Path(os.getenv("IMAGES_DATA", "/var/lib/video-factory-images")) / "images.sqlite3"),
                        help="Read-only isolated task DB; used by fault phases to confirm prompt acceptance")
    parser.add_argument("--timeout", type=int, default=2400, help="Total phase deadline in seconds; GPU must already be ready")
    parser.add_argument("--poll", type=float, default=2)
    parser.add_argument("--strict-seed", action="store_true", help="Fail sizes phase if repeated seed changes decoded pixels")
    args = parser.parse_args()
    if not 10 <= args.timeout <= 2400 or not 1 <= args.poll <= 10:
        parser.error("Use timeout 10..2400 seconds and poll 1..10 seconds")
    try:
        Acceptance(args).run()
    except Exception as error:
        emit("acceptance_exit", ok=False, error=str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
