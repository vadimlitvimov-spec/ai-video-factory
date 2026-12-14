"""Forced-command SSH transport. A dedicated key can only claim this queue's blobs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
from bridge_store import Store, sha

MAX_BLOB = 2 * 1024 ** 3


def send(obj):
    sys.stdout.buffer.write(json.dumps(obj).encode() + b'\n')
    sys.stdout.buffer.flush()


def handle(store, worker, req):
    action = req.get('action')
    if action == 'ping':
        store.ping(worker, req.get('capabilities', {}))
        return {'ok': True, 'version': 1}
    if action == 'claim':
        job = store.claim(worker, req.get('capabilities', {}))
        if job:
            # Paths remain on the server; the worker receives only opaque input indices and hashes.
            for item in job['payload'].get('inputs', []):
                item.pop('path', None)
        return {'ok': True, 'job': job}
    ident, token = req.get('id', ''), req.get('token', '')
    row = store.valid(ident, worker, token)
    if action == 'heartbeat':
        store.heartbeat(ident, worker, token, req.get('progress', ''))
        if 'capabilities' in req:
            store.ping(worker, req['capabilities'])
        return {'ok': True}
    if action == 'fail':
        store.fallback(ident, 'worker_failed:' + str(req.get('error', ''))[:200])
        return {'ok': True}
    if action == 'fetch':
        items = json.loads(row['payload'])['inputs']
        idx = req.get('index')
        if type(idx) is not int or not 0 <= idx < len(items):
            raise ValueError('bad_input_index')
        item = items[idx]
        path = Path(item['path'])
        if path.stat().st_size != item['size'] or sha(path) != item['sha256']:
            raise ValueError('input_changed')
        send({'ok': True, 'size': item['size'], 'sha256': item['sha256']})
        with path.open('rb') as f:
            for data in iter(lambda: f.read(1024 * 1024), b''):
                sys.stdout.buffer.write(data)
        return None
    if action == 'upload':
        size = req.get('size')
        if type(size) is not int or not 0 < size <= MAX_BLOB:
            raise ValueError('bad_output_size')
        folder = store.root / 'results'
        folder.mkdir(exist_ok=True)
        path = folder / (ident + '-' + uuid.uuid4().hex + '.mp4')
        h = hashlib.sha256()
        try:
            with path.open('xb') as f:
                remaining = size
                while remaining:
                    data = sys.stdin.buffer.read(min(1024 * 1024, remaining))
                    if not data:
                        raise ValueError('short_upload')
                    remaining -= len(data)
                    f.write(data)
                    h.update(data)
                f.flush()
                os.fsync(f.fileno())
            if h.hexdigest() != req.get('sha256'):
                raise ValueError('bad_output_hash')
            # The lease is rechecked after transfer: a late worker cannot overwrite a server fallback.
            result = {'path': str(path), 'size': size, 'sha256': h.hexdigest(),
                      'record': req.get('record', {}), 'worker': worker}
            store.finish(ident, worker, token, result)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return {'ok': True}
    raise ValueError('unsupported_action')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--worker', required=True)
    a = ap.parse_args()
    line = sys.stdin.buffer.readline(65537)
    if len(line) > 65536 or not line.endswith(b'\n'):
        send({'ok': False, 'error': 'invalid_header'})
        return 1
    try:
        result = handle(Store(a.root), a.worker, json.loads(line))
        if result is not None:
            send(result)
    except Exception as e:
        send({'ok': False, 'error': str(e)[:200] if isinstance(e, ValueError) else type(e).__name__})
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
