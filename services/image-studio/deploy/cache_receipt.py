"""Read one known Pod's container log and retain only fixed cache evidence.

No RunPod mutation, raw log text, environment value, or provider error body is
returned. Load the isolated service environment on the server before running.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

import httpx


MODELS = tuple(item["name"] for item in json.loads((Path(__file__).with_name("pins.json")).read_text(encoding="utf-8"))["models"])
RUNTIME = Path("/var/lib/video-factory-images/runtime")


def new_evidence():
    return {
        "bootstrap_started": False,
        "persistent_runtime_reused": False,
        "generation_engine_started": False,
        "bootstrap_failed": False,
        "dependency_install_start_count": 0,
        "pip_install_start_count": 0,
        "model_cached_receipt_counts": {name: 0 for name in MODELS},
        "model_full_verification_counts": {name: 0 for name in MODELS},
    }


def observe(evidence, record):
    if not isinstance(record, dict) or record.get("source") != "container":
        return
    line = record.get("line")
    if not isinstance(line, str) or len(line) > 65536:
        return
    line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line).strip()
    # Some log transports prepend an RFC3339 timestamp to the container line.
    line = re.sub(r"^\d{4}-\d{2}-\d{2}T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})\s+", "", line)
    fixed = {
        "Image generation environment: starting": "bootstrap_started",
        "Persistent runtime ready: dependency versions match; installation skipped": "persistent_runtime_reused",
        "Starting protected generation engine": "generation_engine_started",
        "Generation environment failed; deadline watchdog remains active": "bootstrap_failed",
    }
    if line in fixed:
        evidence[fixed[line]] = True
    if line == "Installing pinned runtime dependencies":
        evidence["dependency_install_start_count"] += 1
    if line.startswith("Installing collected packages:"):
        evidence["pip_install_start_count"] += 1
    for name in MODELS:
        if line == "Persistent model ready: " + name:
            evidence["model_cached_receipt_counts"][name] += 1
        if line == "Verified model: " + name:
            evidence["model_full_verification_counts"][name] += 1


def summarize(evidence):
    complete = evidence["bootstrap_started"] and evidence["generation_engine_started"]
    reused_models = all(evidence["model_cached_receipt_counts"][name] > 0 for name in MODELS)
    clean = not evidence["bootstrap_failed"] and evidence["dependency_install_start_count"] == 0 and evidence["pip_install_start_count"] == 0
    no_full_verification = not any(evidence["model_full_verification_counts"].values())
    verified = complete and reused_models and evidence["persistent_runtime_reused"] and clean and no_full_verification
    return {
        "cache_reuse_confirmed": bool(verified),
        # The exact cached-receipt branch returns before the downloader. Other
        # logs do not distinguish a full rehash from a real model download.
        "model_download_count": 0 if complete and reused_models and no_full_verification else None,
        "model_download_count_basis": "all_cached_receipt_branches" if complete and reused_models and no_full_verification else "not_determined",
        "scope": "observed_bootstrap_for_this_pod",
    }


async def read_receipt(pod_id, seconds=20):
    token = os.environ.get("RUNPOD_API_KEY")
    if not token:
        raise ValueError("RunPod credentials are not loaded")
    evidence = new_evidence()
    receipt = {"schema": 1, "pod_id": pod_id, "sampled_at": datetime.now(timezone.utc).isoformat(),
               "source": "container", "requested_tail": 1000, "http_status": None,
               "container_records_observed": 0, "stream_completion": "ended", "evidence": evidence}
    try:
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(timeout=httpx.Timeout(seconds, connect=8), trust_env=False,
                                         follow_redirects=False) as client:
                async with client.stream("GET", f"https://api.runpod.io/v2/pods/{pod_id}/logs",
                                         params={"tail": 1000, "source": "container"},
                                         headers={"Authorization": "Bearer " + token, "Accept": "text/event-stream"}) as response:
                    receipt["http_status"] = response.status_code
                    if response.status_code != 200:
                        receipt["stream_completion"] = "http_error"
                    else:
                        async for line in response.aiter_lines():
                            if not line.startswith("data:") or len(line) > 131072:
                                continue
                            try:
                                record = json.loads(line[5:])
                            except ValueError:
                                continue
                            if isinstance(record, dict) and record.get("source") == "container":
                                receipt["container_records_observed"] += 1
                                observe(evidence, record)
                                if receipt["container_records_observed"] >= 1000:
                                    receipt["stream_completion"] = "tail_limit"
                                    break
    except (TimeoutError, httpx.TimeoutException):
        receipt["stream_completion"] = "deadline"
    except httpx.HTTPError:
        receipt["stream_completion"] = "transport_error"
    receipt.update(summarize(evidence))
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pod_id")
    parser.add_argument("--output", type=Path, help="Receipt JSON inside the isolated service's runtime directory")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9]{8,30}", args.pod_id):
        parser.error("Invalid Pod id")
    output = args.output or RUNTIME / ("cache-receipt-" + args.pod_id + ".json")
    if output.is_symlink() or not output.resolve().is_relative_to(RUNTIME.resolve()):
        parser.error("Receipt must stay inside the isolated service runtime directory")
    try:
        receipt = asyncio.run(read_receipt(args.pod_id))
        temporary = output.with_name(output.name + ".new")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(receipt, file, indent=2)
                file.write("\n")
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, ValueError):
        parser.exit(1, "Cannot read or save the cache receipt; no provider details were printed.\n")
    print(json.dumps(receipt, separators=(",", ":")))
    return 0 if receipt["cache_reuse_confirmed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
