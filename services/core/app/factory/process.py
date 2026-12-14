"""Bounded subprocesses with process-group cancellation on lease loss."""
import os
import signal
import subprocess
import time
import hashlib
from contextlib import nullcontext
from functools import lru_cache
from pathlib import Path


SUBSCRIPTION_METER_SHA256 = 'fde8acbd0c6c2ab2a67b1fa9ef5e6dd5f6e08ee9a7ae8afad02226a5dd417889'


@lru_cache(maxsize=1)
def _meter():
    try:
        path = Path(__file__).resolve().parent.parent/'subscription_meter.py'
        if hashlib.sha256(path.read_bytes()).hexdigest() != SUBSCRIPTION_METER_SHA256:
            return None
        from subscription_meter import measured_call
        return measured_call
    except Exception:
        # Accounting must never hold production hostage to a missing observer.
        return None


def run(argv, directory, timeout, cancel, stdin=None, env=None):
    observer = _meter() if argv and Path(str(argv[0])).name in {'codex', 'codex.exe'} else None
    with observer(argv, directory, env) if observer else nullcontext():
        return _run(argv, directory, timeout, cancel, stdin, env)


def _run(argv, directory, timeout, cancel, stdin=None, env=None):
    with (directory / 'process.stdout').open('wb') as out, (directory / 'process.stderr').open('wb') as err:
        p = subprocess.Popen(argv, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                             stdout=out, stderr=err, env=env, cwd=directory, start_new_session=True)
        if stdin is not None:
            p.stdin.write(stdin.encode())
            p.stdin.close()
        start = time.monotonic()
        try:
            while p.poll() is None:
                if cancel.is_set():
                    raise RuntimeError('lease_lost')
                if time.monotonic() - start > timeout:
                    raise TimeoutError('process_timeout')
                cancel.wait(.5)
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
        return p.returncode, (directory / 'process.stdout').read_text(errors='replace'), (directory / 'process.stderr').read_text(errors='replace')
