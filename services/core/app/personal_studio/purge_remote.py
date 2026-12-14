"""Trusted stdin helper for deleting one terminal personal-studio job.

Standalone stdlib only. Production paths/HTTP origin are constants; JSON supplies
UUIDs and expected pod identity, never paths or executable instructions.
"""
from __future__ import annotations
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import time
import urllib.error
import urllib.request

ROOT = Path("/workspace/personal-studio")
SESSION_DESCRIPTOR = Path("/run/personal-studio/session.json")
HEX_ID = re.compile(r"^[a-f0-9]{32}$")
POD_ID = re.compile(r"^[a-z0-9]{8,40}$")
PROMPT_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
MAX_RESPONSE = 64 * 1024 * 1024


class PurgeError(Exception):
    def __init__(self, code="purge_unavailable"):
        super().__init__(code)
        self.code = code


def validate_payload(value):
    fields = {"job_id", "original_session_id", "active_session_id", "pod_id"}
    if not isinstance(value, dict) or set(value) != fields:
        raise PurgeError("invalid_request")
    for key in ("job_id", "original_session_id", "active_session_id"):
        if not isinstance(value[key], str) or not HEX_ID.fullmatch(value[key]):
            raise PurgeError("invalid_request")
    if not isinstance(value["pod_id"], str) or not POD_ID.fullmatch(value["pod_id"]):
        raise PurgeError("invalid_request")
    return value


def assert_no_links(path):
    """Reject links in every existing component, including a missing leaf's parents."""
    path = Path(path).absolute()
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(info.st_mode):
            raise PurgeError("unsafe_path")


def paths_for(root, session_id, job_id):
    if not HEX_ID.fullmatch(session_id) or not HEX_ID.fullmatch(job_id):
        raise PurgeError("invalid_request")
    root = Path(root).absolute()
    paths = {
        "output": root / "sessions" / session_id / "output" / "personal" / job_id,
        "input": root / "sessions" / session_id / "input" / "personal" / (job_id + ".png"),
        "input2": root / "sessions" / session_id / "input" / "personal" / (job_id + "-2.png"),
        "input3": root / "sessions" / session_id / "input" / "personal" / (job_id + "-3.png"),
        "database": root / "sessions" / session_id / "manager" / "jobs.sqlite3",
    }
    for path in paths.values():
        assert_no_links(path)
        if not path.resolve().is_relative_to(root.resolve()):
            raise PurgeError("unsafe_path")
    for suffix in ("-journal", "-wal", "-shm"):
        assert_no_links(Path(str(paths["database"]) + suffix))
    return paths


def validate_tree(path, counter=None, depth=0):
    counter = counter if counter is not None else [0]
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    counter[0] += 1
    if depth > 16 or counter[0] > 4096:
        raise PurgeError("job_tree_too_large")
    if stat.S_ISLNK(info.st_mode):
        raise PurgeError("unsafe_path")
    if stat.S_ISDIR(info.st_mode):
        for child in path.iterdir():
            validate_tree(child, counter, depth + 1)
    elif not stat.S_ISREG(info.st_mode):
        raise PurgeError("unsafe_path")


def _open_dir(path):
    """Pin each Linux directory component with O_NOFOLLOW before deletion."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    path = Path(path).absolute()
    descriptor = os.open(path.anchor, flags)
    try:
        for part in path.parts[1:]:
            following = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = following
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def _remove_at(parent, name, directory, depth=0):
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or depth > 16:
        raise PurgeError("unsafe_path")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise PurgeError("unsafe_path")
        child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            with os.scandir(child) as entries:
                names = [entry.name for entry in entries]
            if len(names) > 4096:
                raise PurgeError("job_tree_too_large")
            for item in names:
                entry_info = os.stat(item, dir_fd=child, follow_symlinks=False)
                _remove_at(child, item, stat.S_ISDIR(entry_info.st_mode), depth + 1)
        finally:
            os.close(child)
        os.rmdir(name, dir_fd=parent)
    else:
        if not stat.S_ISREG(info.st_mode):
            raise PurgeError("unsafe_path")
        os.unlink(name, dir_fd=parent)


def remove_owned(path, root, directory):
    path, root = Path(path).absolute(), Path(root).absolute()
    assert_no_links(path)
    if not path.resolve().is_relative_to(root.resolve()) or path == root:
        raise PurgeError("unsafe_path")
    if not path.exists():
        return
    if os.name == "posix":
        try:
            parent = _open_dir(path.parent)
        except FileNotFoundError:
            return
        try:
            _remove_at(parent, path.name, directory)
        finally:
            os.close(parent)
    else:
        # Portable offline tests. Production pods always take the fd-based path.
        validate_tree(path)
        if directory:
            if not path.is_dir():
                raise PurgeError("unsafe_path")
            for child in path.iterdir():
                remove_owned(child, root, child.is_dir())
            path.rmdir()
        else:
            if not path.is_file():
                raise PurgeError("unsafe_path")
            path.unlink()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise PurgeError("comfy_unavailable")


class Comfy:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, path, payload=None):
        if path not in ("/queue", "/history"):
            raise PurgeError("invalid_request")
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request("http://127.0.0.1:8188" + path, data=body,
            headers={"User-Agent": "Mozilla/5.0 PersonalStudioPurge/1.0", "Content-Type": "application/json"},
            method="POST" if payload is not None else "GET")
        try:
            with self.opener.open(request, timeout=8) as response:
                data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise PurgeError("comfy_unavailable")
            return json.loads(data) if data else {}
        except (OSError, ValueError, urllib.error.URLError):
            raise PurgeError("comfy_unavailable") from None


def _prefix_matches(value, job_id):
    if not isinstance(value, str) or "\\" in value or "\x00" in value:
        return False
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        return False
    return len(path.parts) >= 2 and path.parts[:2] == ("personal", job_id)


def _graph_matches(entry, job_id):
    if not isinstance(entry, (list, tuple)) or len(entry) < 3 or not isinstance(entry[2], dict):
        return False
    return any(isinstance(node, dict) and node.get("class_type") == "SaveImage"
               and isinstance(node.get("inputs"), dict) and _prefix_matches(node["inputs"].get("filename_prefix"), job_id)
               for node in entry[2].values())


def matches_job(entry, job_id, original_session_id, active_session_id, outputs=None, active_check=False):
    metadata = entry[3] if isinstance(entry, (list, tuple)) and len(entry) > 3 and isinstance(entry[3], dict) else {}
    if metadata.get("personal_job_id") == job_id:
        if active_check:
            return True
        session = metadata.get("personal_session_id")
        if session == original_session_id or (session is None and original_session_id == active_session_id):
            return True
        # Conflicting explicit ownership must never be overridden by a filename.
        return False
    if not active_check and (metadata.get("personal_job_id") is not None
            or metadata.get("personal_session_id") not in (None, original_session_id)):
        return False
    if original_session_id != active_session_id and not active_check:
        return False
    if _graph_matches(entry, job_id):
        return True
    if isinstance(outputs, dict):
        for value in outputs.values():
            if not isinstance(value, dict) or not isinstance(value.get("images"), list):
                continue
            for image in value["images"]:
                if isinstance(image, dict) and image.get("type", "output") == "output" and _prefix_matches(image.get("subfolder"), job_id):
                    return True
    return False


def check_queue(comfy, payload):
    value = comfy.request("/queue")
    if not isinstance(value, dict) or any(not isinstance(value.get(key), list) for key in ("queue_running", "queue_pending")):
        raise PurgeError("comfy_unavailable")
    if any(matches_job(entry, payload["job_id"], payload["original_session_id"], payload["active_session_id"], active_check=True)
           for entry in value["queue_running"] + value["queue_pending"]):
        raise PurgeError("job_active")


def locked_gpu_owner(root):
    """Read an existing lease without creating, changing or releasing it."""
    lock_path, owner_path = root / "gpu.lock", root / "gpu-owner.json"
    assert_no_links(lock_path)
    assert_no_links(owner_path)
    if not lock_path.exists():
        return None
    if os.name != "posix":
        raise PurgeError("gpu_lease_unavailable")
    import fcntl
    # RunPod's network filesystem implements flock through record locks, whose
    # exclusive mode requires a writable fd. Never create/truncate/write the file.
    descriptor = os.open(lock_path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                if not owner_path.is_file() or owner_path.stat().st_size > 8192:
                    raise ValueError()
                value = json.loads(owner_path.read_text())
                if not isinstance(value, dict) or value.get("kind") not in ("comfy", "planner", "training", "closing"):
                    raise ValueError()
                return value
            except (OSError, ValueError):
                raise PurgeError("gpu_lease_unavailable") from None
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        return None
    finally:
        os.close(descriptor)


def check_target_lease(root, payload):
    owner = locked_gpu_owner(root)
    if owner and owner["kind"] in ("comfy", "planner") and owner.get("id") == payload["job_id"]:
        # Comfy may be finished while manager still needs its history to reconcile
        # an ambiguous submission. Keep that evidence until manager releases it.
        raise PurgeError("job_active")


def erase_plan(database, job_id):
    """One-row transaction: never import/instantiate manager.Jobs or alter peers."""
    if not database.exists():
        return
    assert_no_links(database)
    info = database.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PurgeError("unsafe_path")
    try:
        connection = sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=3)
        try:
            after = database.lstat()
            if stat.S_ISLNK(after.st_mode) or (info.st_dev, info.st_ino) != (after.st_dev, after.st_ino):
                raise PurgeError("unsafe_path")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(jobs)")}
            required = {"job_id", "digest", "payload", "status", "result", "error", "created", "updated"}
            if not required.issubset(columns):
                raise PurgeError("manager_schema_unavailable")
            connection.execute("PRAGMA secure_delete=ON")
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row and row[0] not in ("complete", "failed"):
                raise PurgeError("job_active")
            if row:
                connection.execute("UPDATE jobs SET digest='deleted',payload='{}',status='failed',result=NULL,error='job_deleted',created=0,updated=? WHERE job_id=?",
                                   (int(time.time()), job_id))
            else:
                connection.execute("INSERT INTO jobs(job_id,digest,payload,status,result,error,created,updated) VALUES(?,'deleted','{}','failed',NULL,'job_deleted',0,?)",
                                   (job_id, int(time.time())))
            connection.commit()
        finally:
            connection.close()
    except sqlite3.Error:
        raise PurgeError("manager_database_busy") from None


def purge(payload, *, root=ROOT, descriptor_path=SESSION_DESCRIPTOR, comfy=None):
    payload = validate_payload(payload)
    root = Path(root).absolute()
    descriptor_path = Path(descriptor_path)
    assert_no_links(descriptor_path)
    if not descriptor_path.is_file() or descriptor_path.stat().st_size > 8192:
        raise PurgeError("runtime_identity_mismatch")
    try:
        descriptor = json.loads(descriptor_path.read_text())
    except (OSError, ValueError):
        raise PurgeError("runtime_identity_mismatch") from None
    if not isinstance(descriptor, dict) or descriptor.get("session_id") != payload["active_session_id"] or descriptor.get("pod_id") != payload["pod_id"] or descriptor.get("root") != str(root):
        raise PurgeError("runtime_identity_mismatch")
    paths = paths_for(root, payload["original_session_id"], payload["job_id"])
    validate_tree(paths["output"])
    for key in ("input", "input2", "input3"):
        validate_tree(paths[key])
    if ((paths["output"].exists() and not paths["output"].is_dir())
            or any(paths[key].exists() and not paths[key].is_file() for key in ("input", "input2", "input3"))):
        raise PurgeError("unsafe_path")
    comfy = comfy or Comfy()
    check_queue(comfy, payload)
    check_target_lease(root, payload)
    history = comfy.request("/history")
    if not isinstance(history, dict):
        raise PurgeError("comfy_unavailable")
    prompt_ids = []
    for prompt_id, record in history.items():
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id) or not isinstance(record, dict):
            continue
        if matches_job(record.get("prompt"), payload["job_id"], payload["original_session_id"], payload["active_session_id"], record.get("outputs")):
            prompt_ids.append(prompt_id)
    # This transaction is brief; another job's inference and planner state stay intact.
    erase_plan(paths["database"], payload["job_id"])
    check_queue(comfy, payload)
    check_target_lease(root, payload)
    if prompt_ids:
        comfy.request("/history", {"delete": prompt_ids})
        remaining = comfy.request("/history")
        if not isinstance(remaining, dict) or any(key in remaining for key in prompt_ids):
            raise PurgeError("history_delete_pending")
    remove_owned(paths["output"], root, True)
    remove_owned(paths["input"], root, False)
    remove_owned(paths["input2"], root, False)
    remove_owned(paths["input3"], root, False)
    return {"purged": True}


def main(payload_json):
    """Invoked by the trusted SSH stdin wrapper; print no paths/content/secrets."""
    try:
        value = purge(json.loads(payload_json))
        print(json.dumps(value), flush=True)
        return 0
    except PurgeError as error:
        print(json.dumps({"purged": False, "error": error.code}), flush=True)
        return 2
    except Exception:
        print(json.dumps({"purged": False, "error": "purge_unavailable"}), flush=True)
        return 2
