"""One Antigravity (Gemini 4 Neon) answer for the agents that ran only on Codex (owner 2026-12-03: «Подарок, подпись, лента
доноров тоже на неон»): the network's ai.ask (captions, donor screening), the donor feed's cards and ranking
(/opt/video-factory-scout/tools/scout.py). The gift agent goes through claude_run (it needs its MCP tools).

engine.json → agy_roles {role: level}: a role listed there runs on gemini-4-neon-<level>; absent — Codex as before.
engine.json → agy_reserve_week: background roles (everything here) step back to Codex while less than this many percent
of the Gemini week is left — the week belongs to the videos first (one Pro account, ~3–6 % a video).
Any failure here (no sign-in, quota, a broken answer) raises AgyUnavailable: the caller falls back to Codex.

  ask(prompt, role, schema=None, images=(), cwd=..., web=False, timeout=1800) -> str | dict
"""
import json
import os
import re
import time
from pathlib import Path

import agy_run

ENGINE = Path('/opt/video-factory-own-broll/engine.json')   # read by path: the network imports the carousel's codex_run
USAGE_FRESH = 600            # seconds a usage reading counts as fresh
RESERVE_DEFAULT = 35         # percent of the Gemini week kept for the videos


class AgyUnavailable(RuntimeError):
    pass


def _engine():
    try:
        return json.loads(ENGINE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def gpt_off():
    """Owner 2026-12-03 «Всё, без запасного GPT»: engine.json → gpt_off — no Codex fallback anywhere."""
    return bool(_engine().get('gpt_off'))


def level(role):
    """The Neon level of this role, or None when the role stays on Codex (with gpt_off: agy_default_level)."""
    eng = _engine()
    value = (eng.get('agy_roles') or {}).get(role)
    if value not in ('low', 'medium', 'high', 'xhigh') and eng.get('gpt_off'):
        value = eng.get('agy_default_level') or 'medium'
    return str(value) if value in ('low', 'medium', 'high', 'xhigh') else None


def account():
    accounts = (_engine().get('claude') or {}).get('accounts') or []
    acc = next((a for a in accounts if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        raise AgyUnavailable('нет аккаунта Antigravity со входом')
    return acc


def week_left(acc):
    """Percent of the strictest weekly window left, from the last `agy usage` reading (fresh) or a new one."""
    last = Path(acc['home']) / 'usage-last.json'
    row = None
    try:
        saved = json.loads(last.read_text(encoding='utf-8'))
        if time.time() - float(saved.get('at') or 0) < USAGE_FRESH and not saved.get('exit'):
            row = {'windows': agy_run.windows_of(json.loads(saved['stdout']))}
    except (OSError, ValueError, KeyError, TypeError):
        row = None
    if row is None:
        row = agy_run.probe(acc, timeout=60)
    week = ((row or {}).get('windows') or {}).get('seven_day') or {}
    used = week.get('used')
    return None if used is None else 100.0 - float(used)


EMPTY = '(пусто)'   # 2026-12-03: Gemini refuses '' in an enum (feed-card reject: «enum[0]: cannot be empty»)


def _for_gemini(node):
    """A copy of the schema where an empty enum value is EMPTY."""
    if isinstance(node, dict):
        out = {k: _for_gemini(v) for k, v in node.items()}
        if isinstance(node.get('enum'), list):
            out['enum'] = [EMPTY if v == '' else v for v in node['enum']]
        return out
    if isinstance(node, list):
        return [_for_gemini(v) for v in node]
    return node


def _restore(node):
    """EMPTY back to '' in the answer."""
    if isinstance(node, dict):
        return {k: _restore(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_restore(v) for v in node]
    return '' if node == EMPTY else node


def ask(prompt, role, schema=None, images=(), cwd=None, web=False, timeout=1800):
    lvl = level(role)
    if not lvl:
        raise AgyUnavailable(f'{role}: роль не на Antigravity')
    acc = account()
    reserve = float(_engine().get('agy_reserve_week') or RESERVE_DEFAULT)
    guarded = _engine().get('agy_reserve_roles')   # 2026-12-03: a list — only these roles step back for the videos
    left = week_left(acc) if guarded is None or role in guarded else None
    if left is not None and left < reserve:
        raise AgyUnavailable(f'{role}: у Gemini осталось {left:.0f} % недели, меньше запаса {reserve:.0f} % для роликов')
    cwd = Path(cwd or '/tmp')
    cwd.mkdir(parents=True, exist_ok=True)
    allow = [f'read_file({cwd})']
    text = prompt
    if images:
        paths = [str(Path(p).resolve()) for p in images]
        for folder in sorted({str(Path(p).parent) for p in paths}):
            allow.append(f'read_file({folder})')
        text += ('\n\nК заданию приложены картинки ({n}). Они лежат файлами — открой и посмотри каждую, прежде чем '
                 'отвечать:\n{p}').format(n=len(paths), p='\n'.join(paths))
    if web:
        allow.append('read_url(*)')
    # Neon reaches for the terminal even for a plain answer, the fence refuses it and the answer comes back empty
    # (caption-agent probe 03.12: denied «command», response ""): say it outright
    text += ('\n\nВсё нужное уже в этом сообщении' + (' и в приложенных картинках (их открывай через read_file)' if images else '')
             + ': команды, терминал, поиск и запись файлов не нужны и запрещены — ответь сразу.')
    gschema = _for_gemini(schema) if schema is not None else None
    if schema is not None:   # Neon writes its own keys unless it sees the schema (probe 03.12: «caption» for «text»)
        text += ('\n\nОтвет — только JSON ровно по этой схеме (те же ключи), без пояснений и без ```:\n'
                 + json.dumps(gschema, ensure_ascii=False))
    settings = {'agentMode': 'accept-edits', 'enableTerminalSandbox': False, 'toolPermission': 'request-review',
                'artifactReviewPolicy': 'always-proceed', 'allowNonWorkspaceAccess': bool(images),
                'trustedWorkspaces': [str(cwd)], 'permissions': {'allow': allow}, 'disableSlashCommands': True,
                'showTips': False, 'showFeedbackSurvey': False, 'notifications': False}
    model = (_engine().get('agy') or {}).get('model_by_effort', {}).get(lvl) or f'gemini-4-neon-{lvl}'
    # 2026-12-06: no --effort — the level is in the model's name, and agy refuses the flag by chance at start (agy_run)
    args = ['-p', text, '--output-format', 'stream-json', '--disable-slash-commands', '--model', model,
            '--settings', json.dumps(settings, ensure_ascii=False)]
    if schema is not None:
        args += ['--json-schema', json.dumps(gschema, ensure_ascii=False)]
    began = time.time()
    for attempt in (1, 2):
        code, out, err = agy_run.call(args, agy_run.base_env(acc), timeout, cwd=str(cwd))
        result = {}
        for line in out.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get('event') == 'result' and isinstance(event.get('result'), dict):
                result = event['result']
        if attempt == 1 and not str(result.get('response') or '').strip() and result.get('denied_actions'):
            args[1] = text + '\n\nПрошлая попытка ушла в инструменты и была отклонена. Без инструментов: ответ сразу.'
            continue
        break
    try:
        (cwd / 'agy-answer.json').write_text(json.dumps({'role': role, 'model': model, 'exit': code,
                                                         'seconds': round(time.time() - began), 'result': result,
                                                         'stderr': err[-2000:]}, ensure_ascii=False, indent=1),
                                             encoding='utf-8')
    except OSError:
        pass
    status = str(result.get('status') or '')
    answer = str(result.get('response') or '')
    if code or status != 'SUCCESS' or not answer.strip():
        why = str(result.get('error') or err.strip()[-300:] or f'exit {code}')
        raise AgyUnavailable(f'{role}: Antigravity не ответил ({why[:300]})')
    if schema is None:
        return answer.strip()
    # the response may hold several JSON objects (an interim one, then the final): the last one with every required key
    objects, decoder, i = [], json.JSONDecoder(), 0
    while True:
        j = answer.find('{', i)
        if j < 0:
            break
        try:
            obj, end = decoder.raw_decode(answer, j)
            if isinstance(obj, dict):
                objects.append(obj)
            i = end
        except ValueError:
            i = j + 1
    required = list((schema or {}).get('required') or [])
    if isinstance(result.get('structured_output'), dict):   # agy's own schema-checked copy of the answer goes first
        objects.insert(0, result['structured_output'])
    good = [o for o in objects if all(k in o for k in required)]
    plain = [o for o in good if not (len(o) == 1 and isinstance(next(iter(o.values())), str)
                                     and next(iter(o.values())).lstrip().startswith('{'))]
    good = plain or good   # never a wrapper whose only value is the answer's JSON as a string
    if not good:
        raise AgyUnavailable(f'{role}: ответ не по схеме: {answer[:200]}')
    return _restore(good[-1])
