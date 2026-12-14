import argparse
import json
import signal
import socket
import threading
import time
from pathlib import Path

from .config import SETTINGS
from .files import artifact, atomic_json
from .handlers import handle
from .store import LeaseLost, Store
from .graph import code_revision

RUNNING_CODE_SHA256 = code_revision()


def work_once(store, name, stopping):
    claim = store.claim(name)
    if not claim:
        return False
    base = store.settings.root / str(claim['job_id'])
    directory = base / 'attempts' / claim['spec']['key'] / claim['token']
    directory.mkdir(parents=True, exist_ok=False)
    atomic_json(base / 'manifest.json', claim['manifest'])
    atomic_json(directory / 'input.json', {k: v for k, v in claim.items() if k != 'account_home'})
    cancelled, done = threading.Event(), threading.Event()
    def heartbeat():
        while not done.wait(10):
            try:
                if stopping.is_set() or not store.heartbeat(claim['token']):
                    cancelled.set()
                    return
            except Exception:
                # Losing DB connectivity must not leave an unfenced process running.
                cancelled.set()
                return
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        execution = claim.get('execution')
        if (not execution or execution['sha256'] != RUNNING_CODE_SHA256 or
            'allowed_stages' in execution and claim['key'] not in execution['allowed_stages']):
            raise ValueError('Executor code differs from the pinned job revision; restore its release or create a new job')
        result, usage = handle(store, claim, base, directory, cancelled)
        if cancelled.is_set() or stopping.is_set():
            raise LeaseLost('Worker stopped or lease lost')
        result.update({'input_hash': claim['input_hash'], 'job_id': str(claim['job_id']), 'stage': claim['key'],
                       'execution': execution})
        output = directory / 'result.json'
        atomic_json(output, result)
        store.finish(claim['token'], artifact(base, output), usage)
        print(json.dumps({'job':str(claim['job_id']), 'stage':claim['key'], 'state':'succeeded'}), flush=True)
    except LeaseLost:
        print(json.dumps({'job':str(claim['job_id']), 'stage':claim['key'], 'state':'lease_lost'}), flush=True)
    except Exception as e:
        category = getattr(e, 'category', 'transient' if isinstance(e, (TimeoutError, ConnectionError)) else 'task')
        # Validation errors are actionable; process output never enters status responses.
        message = str(e) if isinstance(e, (ValueError, RuntimeError, TimeoutError)) else type(e).__name__
        atomic_json(directory / 'failure.json', {'category':category, 'error':message[:1200]})
        try:
            store.fail(claim['token'], message, category)
        except LeaseLost:
            pass
        print(json.dumps({'job':str(claim['job_id']), 'stage':claim['key'], 'state':'failed', 'category':category}), flush=True)
    finally:
        done.set()
        thread.join(2)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--name', default=socket.gethostname())
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    store = Store()
    while not stopping.is_set():
        try:
            worked = work_once(store, args.name, stopping)
        except Exception as e:
            print(json.dumps({'worker_error':type(e).__name__}), flush=True)
            worked = False
        if args.once:
            break
        if not worked:
            stopping.wait(3)


if __name__ == '__main__':
    main()
