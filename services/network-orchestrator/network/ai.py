"""One Codex question for the network (donor screening, topics, captions): the carousel mode's Codex and ChatGPT
sign-in (codex_run of /opt/video-factory-carousel), fenced the same way — no shell, read-only sandbox, no tools —
the material goes in the prompt and in images, the answer is JSON by a schema. Run from root, Codex itself runs as
factory (its sign-in is factory's). The usage limit is waited out, a broken connection retried.

Tests never reach Codex: ai.set_fake(fn) answers instead (fn(tag, prompt, schema) -> dict | str).
"""
import json
import os
import re
import subprocess
import sys
import time
import uuid

from network import common

SOL = ('gpt-6.1-sol', 'high')  # owner 2026-10-10: the light-mode agents run on GPT-6.1 Sol high
_fake = None


def set_fake(fn):
    global _fake
    _fake = fn


def _codex_run():
    tools = str(common.CAROUSEL_CODE / 'tools')
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import codex_run  # noqa: E402 — the carousel mode's settings, events and limits
    return codex_run


def ask(prompt, schema=None, images=(), model=SOL, tag='ai', timeout=1800, web_search=False):
    """The answer: a dict when a schema is given (parsed JSON), else the last message text."""
    if _fake is not None:
        return _fake(tag, prompt, schema)
    cr = _codex_run()
    logs = common.LOGS / 'ai'
    logs.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%dT%H%M%S')
    # parallel callers (donor screening) share the second and the pid: a random suffix keeps their folders apart
    work = logs / f'{tag}-{stamp}-{os.getpid()}-{uuid.uuid4().hex[:6]}'
    work.mkdir(parents=True, exist_ok=True)
    args = cr.base_args(*model, web_search='live' if web_search else 'disabled')
    # 2026-12-03 gpt_off: the command is only built here (codex_bin would refuse); Codex runs only without gpt_off
    cmd = [str(cr._bin() if cr.gpt_off() else cr.codex_bin()), 'exec', *args]
    if schema:
        (work / 'schema.json').write_text(json.dumps(schema), encoding='utf-8')
        cmd += ['--output-schema', str(work / 'schema.json')]
    for image in images:
        cmd += ['--image', str(image)]
    cmd += ['--', '-']
    if os.geteuid() == 0:  # the sign-in and the sessions belong to factory, and Codex reads the schema as factory
        cmd = ['/usr/sbin/runuser', '-u', 'factory', '--'] + cmd
        for path in (logs, work, *work.iterdir()):
            os.chown(path, *_factory_ids())
    # owner 2026-12-03 («подпись, лента доноров тоже на неон»): a role listed in own-broll engine.json → agy_roles
    # answers on Antigravity (Gemini 4 Neon); any failure there — Codex below, as before
    agy_ask = _agy()
    off = cr.gpt_off()   # owner 2026-12-03 «Всё, без запасного GPT»: Neon only, retried, then the error — never Codex
    if off and (agy_ask is None or not agy_ask.level(tag)):
        raise RuntimeError(f'{tag}: GPT выключен, а Antigravity недоступен')
    if agy_ask is not None and agy_ask.level(tag):
        for attempt in range(1, (4 if off else 1) + 1):
            try:
                answer = agy_ask.ask(prompt, tag, schema=schema, images=images, cwd=work, web=web_search, timeout=timeout)
                (work / 'engine.txt').write_text('agy', encoding='utf-8')
                return answer
            except Exception as error:  # noqa: BLE001
                (work / 'agy-fallback.txt').write_text(str(error)[:1000], encoding='utf-8')
                if not off:
                    break
                if attempt >= 4 or 'меньше запаса' in str(error):
                    raise RuntimeError(f'{tag}: Antigravity: {str(error)[:400]}')
                time.sleep(60 * attempt)
    if off:   # never reached: with gpt_off every tag has a Neon level and the loop above returns or raises
        raise RuntimeError(f'{tag}: GPT выключен')
    for attempt in range(1, 6):
        logf = work / f'run-{attempt}.jsonl'
        errf = work / f'run-{attempt}.stderr.log'
        with open(logf, 'wb') as out, open(errf, 'wb') as err:
            try:
                code = subprocess.run(cmd, input=prompt.encode('utf-8'), stdout=out, stderr=err,
                                      timeout=timeout, cwd=str(work), env=cr.env(), start_new_session=True).returncode
            except subprocess.TimeoutExpired:
                code = 124
        summary = cr.summarize(cr.read_events(logf))
        kind = cr.failure_kind(summary, code, errf.read_text(encoding='utf-8', errors='replace')[-4000:])
        if code == 0 and not kind and summary['messages']:
            text = summary['messages'][-1]
            if not schema:
                return text
            match = re.search(r'\{.*\}', text, re.S)
            if match:
                try:
                    return json.loads(match.group())
                except ValueError:
                    pass
            kind = 'transient'  # an answer outside the schema: ask again
        if kind == 'limit':
            time.sleep(min(_limit_wait(cr), 6 * 3600))
        elif kind == 'failed' and attempt >= 2:
            stderr = errf.read_text(encoding='utf-8', errors='replace')[-4000:]
            raise RuntimeError(f'{tag}: {cr.failure_reason(summary, stderr)[:400]}')
        else:
            time.sleep(20 * attempt)
    raise RuntimeError(f'{tag}: Codex не ответил за 5 попыток')


def _agy():
    """tools/agy_ask.py of the own B-roll mode, or None."""
    tools = '/opt/video-factory-own-broll/tools'
    try:
        if tools not in sys.path:
            sys.path.append(tools)   # appended: the carousel's codex_run keeps its place in front
        import agy_ask  # noqa: E402
        return agy_ask
    except Exception:  # noqa: BLE001
        return None


def _limit_wait(cr):
    """Until the weekly window resets. As root never start Codex's app-server here (it would leave root-owned files in
    factory's CODEX_HOME): the monitors' last reading (state/limits.json) tells the reset time."""
    if os.geteuid() != 0:
        return cr.limit_wait_seconds(cr.rate_limits())
    codex = (common.read_json(common.STATE / 'limits.json', {}) or {}).get('codex') or {}
    try:
        reset = common.parse(codex['resets_at'])
        return int(max(180, (reset - common.now()).total_seconds() + 60))
    except (KeyError, TypeError, ValueError):
        return 1800


def _factory_ids():
    import pwd
    user = pwd.getpwnam('factory')
    return user.pw_uid, user.pw_gid
