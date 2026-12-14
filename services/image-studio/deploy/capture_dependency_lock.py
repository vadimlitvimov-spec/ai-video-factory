"""Validate an authenticated /runtime snapshot and capture its dependency lock.

This is an offline tool: it never starts a GPU or connects to RunPod. Fetch the
snapshot through the server's existing authenticated gateway client. Credentials
and bootstrap logs must not be copied into this file or passed on the CLI.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path


PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)\Z")


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024:
        raise ValueError("Expected a JSON file of at most 512 KiB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def build_lock(snapshot, pins):
    if snapshot.get("bootstrap_status") != "running" or snapshot.get("environment_ready") is not True:
        raise ValueError("Snapshot is not from a fully installed runtime")
    if not isinstance(pins.get("image"), str) or snapshot.get("pinned_image") != pins["image"]:
        raise ValueError("Snapshot Docker image differs from pins.json")
    for component in ("comfyui", "hunyuan3"):
        observed = snapshot.get("components", {}).get(component, {})
        expected = pins.get(component, {}).get("commit")
        if not isinstance(expected, str) or observed.get("commit") != expected or observed.get("expected_commit") != expected:
            raise ValueError(f"Snapshot has an unexpected {component} revision")
    version = snapshot.get("versions", {}).get("python")
    if not isinstance(version, str) or not re.fullmatch(r"3\.\d+\.\d+", version):
        raise ValueError("Snapshot Python version is missing or invalid")
    if snapshot.get("freeze_omitted_line_count") != 0:
        raise ValueError("Snapshot omitted freeze entries; inspect them on the server before locking")
    freeze = snapshot.get("environment_freeze")
    if not isinstance(freeze, str):
        raise ValueError("Snapshot freeze is missing")
    lines = freeze.splitlines()
    if not 10 <= len(lines) <= 1000:
        raise ValueError("Snapshot freeze is empty or unexpectedly large")
    versions = {}
    for line in lines:
        match = PIN.fullmatch(line)
        if not match or canonical(match[1]) in versions:
            raise ValueError("Snapshot freeze has invalid or duplicate package entries")
        versions[canonical(match[1])] = match[2]
    for direct in pins.get("python_packages", []):
        match = PIN.fullmatch(direct)
        if not match:
            raise ValueError("pins.json must contain exact direct dependency versions")
        installed = versions.get(canonical(match[1]))
        # PEP 440: ==2.8.0 permits the base image's CUDA build 2.8.0+cu128.
        if installed is None or (installed != match[2] and not ("+" not in match[2] and installed.split("+", 1)[0] == match[2])):
            raise ValueError(f"Snapshot does not match pinned dependency: {match[1]}")
    for name, observed in snapshot.get("versions", {}).items():
        if name == "python" or observed is None:
            continue
        if versions.get(canonical(name)) != observed:
            raise ValueError(f"Snapshot package metadata differs from saved freeze: {name}")
    requirements = sorted(lines, key=lambda line: canonical(line.split("==", 1)[0]))
    return {
        "schema": 1,
        "image": pins["image"],
        "python": ".".join(version.split(".")[:2]),
        "requirements": requirements,
        "freeze_sha256": hashlib.sha256(("\n".join(requirements) + "\n").encode()).hexdigest(),
        "source": "authenticated-gateway-runtime",
    }


def write_json(path, data, mode=0o600):
    if path.is_symlink():
        raise ValueError("Refusing to replace a symbolic link")
    temporary = path.with_name(path.name + ".new")
    if temporary.exists():
        raise ValueError("Temporary output already exists")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
            json.dump(data, output, indent=2, ensure_ascii=False)
            output.write("\n")
        # Public deployment pins must stay readable by the imagegen service;
        # diagnostic snapshots retain the private default permissions.
        os.chmod(temporary, mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Saved protected GET /runtime JSON")
    parser.add_argument("--pins", type=Path, default=Path(__file__).with_name("pins.json"))
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=Path, help="Write a reviewable lock JSON without modifying pins")
    destination.add_argument("--apply", action="store_true", help="Write verified dependency_lock into pins.json")
    args = parser.parse_args()
    try:
        pins = read_json(args.pins)
        lock = build_lock(read_json(args.snapshot), pins)
        if args.apply:
            pins["dependency_lock"] = lock
            write_json(args.pins, pins, mode=0o644)
        else:
            if args.output.exists():
                raise ValueError("Output already exists")
            write_json(args.output, lock)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Cannot capture dependency lock: {error}\n")
    print(json.dumps({"status": "applied" if args.apply else "written", "packages": len(lock["requirements"]),
                      "python": lock["python"], "freeze_sha256": lock["freeze_sha256"]}))


if __name__ == "__main__":
    main()
