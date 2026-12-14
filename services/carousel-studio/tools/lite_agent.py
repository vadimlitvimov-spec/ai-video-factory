"""One Codex task of the carousel light mode (2026-10-10), as in own B-roll's lite.py: the role's AGENTS.md folder is
the working directory, the role's tools come from the carousel MCP server (agent_tools.py --role), a broken connection
continues the same thread, the ChatGPT usage limit is waited out. Stdlib only.
"""
import json
import subprocess
import threading
import time
from pathlib import Path

import codex_run

SOL = ('gpt-6.1-sol', 'high')  # owner 2026-10-10: «GPT-6.1 Sol high — давай все агенты на этом режиме будут»


class Agents:
    def __init__(self, logs, log, limit=9):
        self.logs = Path(logs)
        self.logs.mkdir(parents=True, exist_ok=True)
        self.log = log  # callable(stage, **data)
        self.sem = threading.Semaphore(limit)

    def run(self, tag, prompt, role=None, slug=None, cwd=None, images=(), schema=None, timeout=3600, model=SOL,
            thread=None):
        """The task's last message and its thread (to continue it with fixes)."""
        with self.sem:
            work = Path(cwd) if cwd else self.logs / 'work' / tag
            work.mkdir(parents=True, exist_ok=True)
            first = prompt
            for attempt in range(1, 7):
                logf = self.logs / f'{tag}-{attempt}.jsonl'
                errf = logf.with_suffix('.stderr.log')
                args = codex_run.base_args(*model) + (codex_run.mcp_args(slug, role) if slug else [])
                if thread:
                    cmd = [str(codex_run.codex_bin()), 'exec', 'resume', *args]
                    for image in images:
                        cmd += ['--image', str(image)]
                    cmd += [thread, '-']
                else:
                    cmd = [str(codex_run.codex_bin()), 'exec', *args]
                    if schema:
                        sw = self.logs / 'work' / tag
                        sw.mkdir(parents=True, exist_ok=True)
                        (sw / 'schema.json').write_text(json.dumps(schema), encoding='utf-8')
                        cmd += ['--output-schema', str(sw / 'schema.json')]
                    for image in images:
                        cmd += ['--image', str(image)]
                    cmd += ['--', '-']
                began = time.monotonic()
                with logf.open('wb') as out, errf.open('wb') as err:
                    try:
                        code = subprocess.run(cmd, input=prompt.encode('utf-8'), stdout=out, stderr=err, timeout=timeout,
                                              cwd=str(work), env=codex_run.env(), start_new_session=True).returncode
                    except subprocess.TimeoutExpired:
                        code = 124
                summary = codex_run.summarize(codex_run.read_events(logf))
                stderr = errf.read_text(encoding='utf-8', errors='replace')[-4000:]
                kind = codex_run.failure_kind(summary, code, stderr)
                thread = summary['thread_id'] or thread
                self.log('agent', tag=tag, attempt=attempt, seconds=round(time.monotonic() - began),
                         tools=summary['tool_calls'], failure=kind if code != 124 else 'timeout')
                if code == 124 or (not kind and summary['messages']):
                    return (summary['messages'][-1] if summary['messages'] else ''), thread
                if kind == 'limit':
                    time.sleep(min(codex_run.limit_wait_seconds(codex_run.rate_limits()), 8 * 3600))
                elif kind == 'failed' or attempt >= 4:
                    raise RuntimeError(f'{tag}: {codex_run.failure_reason(summary, stderr)[:500]}')
                else:
                    time.sleep(30 * attempt)
                if thread:
                    images = ()
                    prompt = 'Связь прерывалась. Продолжи задание с того места и закончи его: последним сообщением выдай итог.'
                else:
                    prompt = first
        raise RuntimeError(f'{tag}: не получилось за 6 попыток')


def parallel(jobs):
    """Run callables at once; a failure of one does not stop the others (its exception is its result)."""
    results = {}

    def go(name, fn):
        try:
            results[name] = fn()
        except BaseException as e:  # noqa: BLE001
            results[name] = e

    threads = [threading.Thread(target=go, args=(n, f)) for n, f in jobs.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results
