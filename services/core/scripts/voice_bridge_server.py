"""Restricted SSH command: speech queue and verified audio delivery, no shell API."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

DSN = "dbname=video_factory user=factory"
PROJECTS = Path("/srv/video-factory/projects/voice-bridge")
MAX_AUDIO = 12 * 1024 * 1024
VOICE = "lEh9Qk9XtgecmVJyFoc3"
MODEL = "eleven_multilingual_v2"
CATALOG = PROJECTS / 'catalog.json'
# owner 2026-10-23: a worker named here gets no speech jobs and publishes nothing (the old laptop without ElevenLabs
# access took jobs and failed them before speech); one name per line, «#» starts a comment
BLOCKED_WORKERS = PROJECTS / 'blocked_workers.txt'


def blocked(worker):
    try:
        return worker in {line.split('#')[0].strip() for line in BLOCKED_WORKERS.read_text().splitlines()}
    except OSError:
        return False


class Rejected(Exception):
    pass


def payload_for(text):
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000:
        raise Rejected("text_length")
    return {"text": text.strip(), "voice_id": VOICE, "model_id": MODEL,
            "output_format": "mp3_44100_128", "contract_version": 1}


def digest(payload):
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public(row):
    if row is None:
        return None
    return {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in row.items()
            if k not in ("created_at", "updated_at", "lease_until")}


def enqueue(text):
    payload = payload_for(text)
    with psycopg.connect(DSN, row_factory=dict_row) as db:
        row = db.execute("""INSERT INTO voice_bridge.jobs (id,input_hash,payload)
            VALUES (%s,%s,%s) ON CONFLICT (input_hash) DO UPDATE
            SET input_hash=EXCLUDED.input_hash RETURNING *""",
            (uuid.uuid4(), digest(payload), Jsonb(payload))).fetchone()
    return public(row)


def locked_job(db, req):
    row = db.execute("SELECT * FROM voice_bridge.jobs WHERE id=%s FOR UPDATE",
                     (uuid.UUID(req["job_id"]),)).fetchone()
    if not row or row["worker_id"] != req["worker_id"] or str(row["claim_token"]) != req["claim_token"]:
        raise Rejected("stale_claim")
    return row


def publish_catalog(req):
    """Accept only display metadata from the existing authenticated SSH worker."""
    status = req.get('status')
    if status not in ('ok', 'unavailable'):
        raise Rejected('invalid_catalog_status')
    previous = {}
    if CATALOG.exists():
        previous = json.loads(CATALOG.read_text(encoding='utf-8'))
    if status == 'ok':
        supplied = req.get('items')
        if not isinstance(supplied, list) or len(supplied) > 200:
            raise Rejected('invalid_catalog_items')
        items, seen = [], set()
        for value in supplied:
            if not isinstance(value, dict):
                raise Rejected('invalid_catalog_item')
            identifier = value.get('id')
            if not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', identifier):
                raise Rejected('invalid_catalog_id')
            if identifier in seen:
                continue
            seen.add(identifier)
            preview = value.get('preview_url')
            if preview is not None:
                if not isinstance(preview, str) or len(preview) > 8192:
                    raise Rejected('invalid_catalog_preview')
                parsed = urlparse(preview)
                if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                    raise Rejected('invalid_catalog_preview')
            items.append({'id':identifier, 'name':str(value.get('name') or identifier)[:200],
                          'category':str(value.get('category') or '')[:80],
                          'preview_url':preview, 'status':'available'})
        result = {'status':'ok', 'observed_at':datetime.now(timezone.utc).isoformat(), 'items':items}
    else:
        result = {'status':'unavailable', 'observed_at':previous.get('observed_at'),
                  'items':previous.get('items', [])}
    result['checked_at'] = datetime.now(timezone.utc).isoformat()
    PROJECTS.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=PROJECTS, delete=False, mode='w', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    os.replace(temporary, CATALOG)
    return {'ok':True, 'count':len(result['items']), 'status':status}


def publish_subscription(req):
    """ElevenLabs quota counters from the authenticated Windows worker (network monitor, 2026-10-13).
    Fixed target file; only the counters are kept, never profile or billing data."""
    status = req.get('status')
    if status not in ('ok', 'unavailable'):
        raise Rejected('invalid_subscription_status')
    target = PROJECTS / 'subscription.json'
    previous = {}
    try:
        previous = json.loads(target.read_text(encoding='utf-8'))
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        pass
    stamp = datetime.now(timezone.utc).isoformat()
    if status == 'ok':
        result = {}
        for key in ('character_count', 'character_limit'):
            value = req.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise Rejected('invalid_subscription')
            result[key] = value
        reset = req.get('next_character_count_reset_unix')
        if reset is not None and (not isinstance(reset, int) or isinstance(reset, bool) or reset < 0):
            raise Rejected('invalid_subscription')
        result['next_character_count_reset_unix'] = reset
        result['reported_at'] = stamp
    else:
        result = {key: previous.get(key) for key in (
            'character_count', 'character_limit', 'next_character_count_reset_unix', 'reported_at')}
    result.update(status=status, checked_at=stamp)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=PROJECTS, delete=False, mode='w', encoding='utf-8') as handle:
            temporary = Path(handle.name)
            json.dump(result, handle, ensure_ascii=False)
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {'ok': True, 'status': status}


def save_audio(row, req):
    audio = base64.b64decode(req["audio_base64"], validate=True)
    sha = hashlib.sha256(audio).hexdigest()
    if not 100 < len(audio) <= MAX_AUDIO or sha != req["sha256"]:
        raise Rejected("audio_checksum_or_size")
    provider_id = req.get("provider_request_id", "")
    if not isinstance(provider_id, str) or len(provider_id) > 200:
        raise Rejected("invalid_provider_id")
    directory = PROJECTS / str(row["id"])
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    final = directory / "audio.mp3"
    if final.exists() and hashlib.sha256(final.read_bytes()).hexdigest() != sha:
        raise Rejected("artifact_conflict")
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".mp3", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(audio)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                                "-of", "json", str(temporary)], stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        if probe.returncode:
            raise Rejected("invalid_audio")
        info = json.loads(probe.stdout)
        streams = info["streams"]
        seconds = float(info["format"]["duration"])
        if len(streams) != 1 or streams[0]["codec_name"] != "mp3" or not 0.1 < seconds <= 300:
            raise Rejected("invalid_audio_format")
        decoded = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(temporary),
                                  "-f", "null", "-"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        if decoded.returncode:
            raise Rejected("audio_decode_failed")
        os.replace(temporary, final)
        result = {"path": str(final), "sha256": sha, "bytes": len(audio), "seconds": seconds,
                  "provider_request_id": provider_id, "full_decode": True}
        manifest = directory / "manifest.json"
        with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", encoding="utf-8") as handle:
            json.dump({"job_id": str(row["id"]), "payload": row["payload"], "result": result}, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
            manifest_temp = Path(handle.name)
        os.replace(manifest_temp, manifest)
        return result
    finally:
        temporary.unlink(missing_ok=True)


def dispatch(req):
    worker = req.get("worker_id", "")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", worker):
        raise Rejected("invalid_worker")
    action = req.get("action")
    if blocked(worker):
        if action == "claim":
            return {"ok": True, "job": None}
        if action in ("ping", "publish_catalog", "publish_subscription"):
            return {"ok": True, "protocol": 1, "blocked": True}
        raise Rejected("blocked_worker")
    with psycopg.connect(DSN, row_factory=dict_row) as db:
        db.execute("""INSERT INTO voice_bridge.workers (id) VALUES (%s)
            ON CONFLICT (id) DO UPDATE SET last_seen=now()""", (worker,))
        if action == "ping":
            return {"ok": True, "protocol": 1}
        if action == 'publish_catalog':
            return publish_catalog(req)
        if action == 'publish_subscription':
            return publish_subscription(req)
        if action == "claim":
            # One worker identity resumes its previous request. Submitted jobs never
            # expire into a new paid request, even if the computer is offline.
            row = db.execute("""SELECT * FROM voice_bridge.jobs WHERE
                (worker_id=%s AND state IN ('claimed','submitted')) OR
                state='queued' OR (state='claimed' AND lease_until<now())
                ORDER BY CASE WHEN worker_id=%s AND state IN ('claimed','submitted')
                    THEN 0 ELSE 1 END, created_at FOR UPDATE SKIP LOCKED LIMIT 1""",
                (worker, worker)).fetchone()
            if row and row["state"] != "submitted":
                # Refresh the same owner's token; fence another owner's expired lease.
                token = row["claim_token"] if row["worker_id"] == worker else uuid.uuid4()
                token = token or uuid.uuid4()
                row = db.execute("""UPDATE voice_bridge.jobs SET state='claimed',
                    worker_id=%s,claim_token=%s,lease_until=now()+interval '10 minutes',
                    attempts=attempts+CASE WHEN claim_token IS DISTINCT FROM %s THEN 1 ELSE 0 END,
                    updated_at=now() WHERE id=%s RETURNING *""",
                    (worker, token, token, row["id"])).fetchone()
            return {"ok": True, "job": public(row)}
        if action == "status":
            row = db.execute("SELECT * FROM voice_bridge.jobs WHERE id=%s", (uuid.UUID(req["job_id"]),)).fetchone()
            return {"ok": True, "job": public(row)}
        if action not in ("begin", "complete", "review", "reject_preflight"):
            raise Rejected("unknown_action")
        row = locked_job(db, req)
        if action == 'reject_preflight':
            if row['state'] != 'claimed':
                raise Rejected('invalid_state')
            code = req.get('error_code')
            if code not in ('invalid_voice_id', 'voice_unavailable', 'voice_check_failed', 'unsupported_speech_payload'):
                raise Rejected('invalid_error_code')
            row = db.execute("""UPDATE voice_bridge.jobs SET state='needs_review',
                error_code=%s,lease_until=NULL,updated_at=now() WHERE id=%s RETURNING *""",
                (code, row['id'])).fetchone()
        elif action == "begin":
            if row["state"] == "claimed":
                row = db.execute("""UPDATE voice_bridge.jobs SET state='submitted',
                    lease_until=NULL,updated_at=now() WHERE id=%s AND lease_until>now()
                    RETURNING *""", (row["id"],)).fetchone()
                if row is None:
                    raise Rejected("expired_claim")
            elif row["state"] != "submitted":
                raise Rejected("invalid_state")
        elif action == "review":
            if row["state"] != "submitted":
                raise Rejected("invalid_state")
            code = req.get("error_code", "uncertain_provider_result")
            if not re.fullmatch(r"[a-z0-9_]{1,80}", code):
                raise Rejected("invalid_error_code")
            row = db.execute("""UPDATE voice_bridge.jobs SET state='needs_review',
                error_code=%s,updated_at=now() WHERE id=%s RETURNING *""", (code, row["id"])).fetchone()
        else:
            if row["state"] == "succeeded":
                if row["result"]["sha256"] != req["sha256"]:
                    raise Rejected("artifact_conflict")
            elif row["state"] == "submitted":
                result = save_audio(row, req)
                row = db.execute("""UPDATE voice_bridge.jobs SET state='succeeded',
                    result=%s,updated_at=now() WHERE id=%s RETURNING *""", (Jsonb(result), row["id"])).fetchone()
            else:
                raise Rejected("invalid_state")
        return {"ok": True, "job": public(row)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enqueue-file", type=Path)
    args = parser.parse_args()
    if args.enqueue_file:
        print(json.dumps(enqueue(args.enqueue_file.read_text(encoding="utf-8")), ensure_ascii=False))
        return
    try:
        raw = sys.stdin.buffer.read(17 * 1024 * 1024 + 1)
        if len(raw) > 17 * 1024 * 1024:
            raise Rejected("request_too_large")
        result = dispatch(json.loads(raw))
    except Rejected as error:
        result = {"ok": False, "error": str(error)}
    except Exception:
        # Do not echo payloads, credentials, subprocess output or database details.
        result = {"ok": False, "error": "internal_or_invalid_request"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
