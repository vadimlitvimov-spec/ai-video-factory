"""The gift agent of one order (owner 2026-10-20 «отдельный агент, который формирует подарки… чтобы у него была
конкретная задача и чтобы он выполнял её качественно»; 2026-10-21 «агента подарков нужно внедрять вместе с этим: слово
должно быть готово до озвучки» — in videos, with the ending «Напиши «слово» в комментариях», tools/gift_cta.py).

run(job, mode) — the brief from the order's own files (the donor: description, caption, speech; the script if it is
already written) → one Codex task (GPT-6.1 Sol high, web search, tools/gift_tools.py, the own B-roll yt tools) that
writes a draft in <job>/gift-work → the program check (gift_check) → one round of fixes on the same thread. Passed: the
checked gift goes to <job>/gift/ (plan.json, gift.md, sources.md, gift.json) and <job>/out/gift.md (the network's
autoreply and dm_rules read it) in one step. Still not passed after the fixes: the better of the two drafts goes out
all the same (owner 2026-10-23 «после одного круга исправлений выдавать лучшую версию»), unless it has an error
gift_check calls fatal — then gift/ is not written, the reasons are in gift-work/gift.json, the ending keeps the
Telegram call. The caller may hold publishing back (publish=callable(promote)): the video waits
for the gift only until its ending line is decided.
A carousel (owner 2026-10-22 «переводи карусели на нового агента подарков»): its word and promise are the
scriptwriter's, already on the ending slide — the agent keeps them (context.json → fixed, gift_check holds it to them)
and builds the gift for that promise; carousel lite.py runs this file as a process and puts gift/gift.md into
notes/gift.md.
CLI (as factory): python3 gift_agent.py <order dir> [video|carousel]. Stdlib + own B-roll's codex_run.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLE = HERE.parent / 'role'
OBR_TOOLS = Path('/opt/video-factory-own-broll/tools')
sys.path.insert(0, str(HERE))
sys.path.append(str(OBR_TOOLS))
import codex_run  # noqa: E402  (own B-roll's: Codex binary, home, events)
import gift_check  # noqa: E402

MODEL = ('gpt-6.1-sol', 'high')
TIMEOUT = 1800          # one Codex task
INPUTS_WAIT = 1200      # the donor's description and speech come from the scriptwriter's preparation (obr inspect)
WORK = 'gift-work'
NAMES = ('plan.json', 'gift.md', 'sources.md')
REGISTRY = Path('/srv/video-factory/network/registry.sqlite')
FEED_DB = Path('/srv/video-factory/projects/donor-scout/feed/feed.sqlite')   # the donor scorer's cards (feed.py)
OBR_JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
VIDEO_INPUTS = ('script/narration.txt', 'source/metadata.json', 'source/transcript.txt', 'script/sources.md',
                'script/first-sources.md', 'source/first-sources.json', 'job.json')
CAROUSEL_INPUTS = ('slides.json', 'caption.md', 'notes/sources.md', 'notes/donor-facts.md', 'notes/donor-text.md',
                   'notes/gift-writer.md', 'donor/meta.json', 'donor/transcript.txt', 'donor/speech.txt', 'job.json')


def read(path, limit):
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return ''
    return text if len(text) <= limit else text[:limit] + f'\n… (дальше — read_file {Path(path).name})'


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def plain_e(work):
    """«ё» → «е» outside ```cmd blocks (the review 22.10: «соберёт» next to «объеме» and «полет» in one gift). Names
    and commands keep theirs; the word in plan.json is already without «ё»."""
    path = Path(work) / 'gift.md'
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return
    out, command = [], False
    for line in text.splitlines(keepends=True):
        if line.startswith('```'):
            command = not command and line[3:].strip().lower() in gift_check.CMD_TAGS
        elif not command:
            line = line.replace('ё', 'е').replace('Ё', 'Е')
        out.append(line)
    if ''.join(out) != text:
        path.write_text(''.join(out), encoding='utf-8')


def block(title, text):
    return f'\n\n## {title}\n{text}' if text else ''


def donor_meta(job):
    for name in ('source/metadata.json', 'donor/meta.json'):
        data = load(job / name)
        if isinstance(data, dict):
            return data.get('source_metadata') or data
    return {}


def slides(job):
    data = load(job / 'slides.json', {}) or {}
    rows = data.get('slides', data) if isinstance(data, dict) else data
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def ending(job):
    """A carousel's word and promise: the scriptwriter's, on the ending slide that is being drawn already."""
    row = next((row for row in reversed(slides(job)) if row.get('type') == 'cta'), {})
    word, promise = str(row.get('word') or '').strip(), str(row.get('promise') or '').strip()
    return {'word': word, 'promise': promise} if word and promise else None


def slides_text(job):
    rows = slides(job)
    out = []
    for n, row in enumerate(rows, 1):
        parts = [line.get('t', '') if isinstance(line, dict) else str(line) for line in row.get('lines') or []]
        parts += [str(row[key]) for key in ('kicker', 'title', 'text') if row.get(key)]
        body = row.get('body')
        parts += [str(b) for b in body] if isinstance(body, list) else ([str(body)] if body else [])
        if row.get('type') == 'cta':
            parts.append(f'(концовка: слово «{row.get("word")}», обещание «{row.get("promise")}» — их и выполняй)')
        out.append(f'Слайд {n} ({row.get("type")}): ' + re.sub(r'<[^>]+>', '', ' '.join(parts)))
    return '\n'.join(out)


def used_words(job):
    """Code words of the last 60 days' posts (the network's registry) and of the last week's videos' gifts."""
    words = set()
    try:
        with sqlite3.connect(f'file:{REGISTRY}?mode=ro', uri=True) as db:
            for (word,) in db.execute("SELECT DISTINCT word FROM publications WHERE word IS NOT NULL AND word != '' "
                                      "AND created_at >= ?", (time.strftime('%Y-%m-%dT%H:%M:%S',
                                                                            time.gmtime(time.time() - 60 * 86400)),)):
                words.add(str(word).lower())
    except sqlite3.Error:
        pass
    week = time.time() - 7 * 86400
    for plan in OBR_JOBS.glob('*/gift/plan.json'):
        try:
            if plan.parents[1] != job and plan.stat().st_mtime > week:
                words.add(str((load(plan, {}) or {}).get('word') or '').lower())
        except OSError:
            continue
    words.discard('')
    return sorted(words)


def donor_gift(url):
    """The donor scorer's view of the gift (feed card → points.gift: 2 — it follows from the post, 1 — to be made up,
    0 — nothing to give; gift_idea), for the brief and gift_check's «none» (owner 2026-11-20); None — no card."""
    m = re.search(r'(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/|instagram\.com/(?:reels?|p)/)([\w-]{6,})', url or '')
    if not m:
        return None
    try:
        with sqlite3.connect(f'file:{FEED_DB}?mode=ro', uri=True) as db:
            row = db.execute("SELECT card FROM items WHERE pid = ? AND card IS NOT NULL AND card != '' "
                             'ORDER BY updated DESC LIMIT 1', (m.group(1),)).fetchone()
        card = json.loads(row[0]) if row else None
    except (sqlite3.Error, ValueError, TypeError):
        return None
    points = ((card or {}).get('points') or {}).get('gift') if isinstance(card, dict) else None
    if points not in (0, 1, 2):
        return None
    return {'points': points, 'idea': str(card.get('gift_idea') or '').strip()[:300]}


def wait_inputs(job, mode, log):
    """A video's donor description and speech appear with the scriptwriter's preparation; wait, at most INPUTS_WAIT."""
    if mode != 'video':
        return
    began = time.monotonic()
    while time.monotonic() - began < INPUTS_WAIT:
        if (job / 'source' / 'metadata.json').is_file() and (
                (job / 'source' / 'transcript.txt').is_file() or (job / 'agent' / 'prepare.json').is_file()):
            return
        time.sleep(10)
    log('gift-inputs-late', waited=INPUTS_WAIT)


def context(job, mode):
    meta = donor_meta(job)
    order = load(job / 'job.json', {}) or {}
    video = job / 'source' / 'donor.mp4'
    script = load(job / 'script' / 'script.json', {}) or {}
    url = order.get('url') or meta.get('webpage_url') or meta.get('url')
    return {'mode': mode, 'slug': job.name, 'label': script.get('title') or meta.get('title') or job.name,
            'donor_url': url, 'donor_gift': donor_gift(url) if mode == 'video' else None,
            'donor_author': meta.get('uploader') or meta.get('author') or '',
            'donor_video': str(video) if mode == 'video' and video.is_file() else None,
            'donor_caption': '', 'used_words': used_words(job),
            'fixed': ending(job) if mode == 'carousel' else None}


def brief(job, info):
    video = info['mode'] != 'carousel'
    what = 'ролик' if video else 'карусель'
    if video:
        narration = read(job / 'script' / 'narration.txt', 6000)
        content = (narration + '\n\n(Последняя фраза — концовка; её заменят на «Пиши «слово» — <cta>.» из твоего plan.json: cta — под смысл этого текста.)'
                   if narration else 'Текст ролика ещё пишет сценарист: он пересказывает донора (речь ниже) — подарок '
                                     'собирай по донору.')
    else:
        content = slides_text(job)
    meta = donor_meta(job)
    donor = f'{info.get("donor_url")} — «{meta.get("title") or ""}»'
    if info.get('donor_author'):
        donor += (f', автор {info["donor_author"]}\n«{info["donor_author"]}» — блогер, у которого это увидели: в подарке '
                  'его не называй, если он не создатель того, что даришь.')
    transcript = read(job / 'source' / 'transcript.txt', 6000) or read(job / 'donor' / 'transcript.txt', 6000)
    files = [name for name in (VIDEO_INPUTS if video else CAROUSEL_INPUTS) if (job / name).is_file()]
    fixed = info.get('fixed')
    scored = info.get('donor_gift') or {}
    score = ''
    if video and scored:
        score = (f'Подарок — {scored["points"]} из 2 (2 — вытекает из ролика, 1 — придется собирать самой, 0 — дать '
                 'нечего).' + (f' Его идея: «{scored["idea"]}» — подсказка, не готовый подарок.' if scored.get('idea')
                               else ''))
    return ''.join([
        f'Заказ: {what} «{info.get("label") or info["slug"]}» ({info["slug"]}). Папка заказа: {job}. '
        'Собери к нему подарок по AGENTS.md.',
        block('Концовка карусели — уже на слайде (AGENTS.md, «Карусель»)',
              f'Слово «{fixed["word"]}», обещание «{fixed["promise"]}». Впиши их в gift/plan.json как есть и собери '
              'подарок ровно под это обещание.' if fixed else ''),
        block(f'О чём {what}', content),
        block('Черновик подарка от сценариста', 'notes/gift-writer.md — ссылки там не проверены: подсказка, где искать, '
              'не готовый подарок.' if not video and (job / 'notes' / 'gift-writer.md').is_file() else ''),
        block('Донор', donor),
        block('Оценщик донора', score),
        block('Описание донора от автора', (meta.get('description') or '').strip()[:3000]),
        block('Речь донора (распознавание)', transcript),
        block('Файл донора', f'{info["donor_video"]} — кадры: url_frames с этим путём' if info.get('donor_video') else ''),
        block('Файлы заказа (read_file)', '\n'.join(files)),
        '' if fixed else block('Слова, которые уже работают в автодиректе (не бери их)',
                               ', '.join(info.get('used_words') or []) or '—'),
        '\n\nСначала gift/plan.json, потом gift/gift.md и gift/sources.md; вызови check и исправь все errors. '
        'Последним сообщением — 3–5 строк: тип, слово, обещание, что внутри, чего не нашла.',
        '' if fixed or not video else ' Подарить объективно нечего (ролик — чистое рассуждение или объяснение) — '
                                      'AGENTS.md, «Подарка нет — none».'])


def mcp(job):
    out = []
    for name, args in (('gift', [str(HERE / 'gift_tools.py'), '--case', str(job), '--role', str(ROLE), '--work', WORK]),
                       ('yt', [str(OBR_TOOLS / 'yt_tools.py')])):
        out += ['-c', f'mcp_servers.{name}.command="/usr/bin/python3"',
                '-c', f'mcp_servers.{name}.args=' + json.dumps(args),
                '-c', f'mcp_servers.{name}.default_tools_approval_mode="approve"',
                '-c', f'mcp_servers.{name}.startup_timeout_sec=60', '-c', f'mcp_servers.{name}.tool_timeout_sec=900']
    return out


AGY_THREADS = set()   # threads Antigravity started: they continue there


def agent_agy(logs, tag, prompt, job, log, thread, level):
    """Owner 2026-12-03 («Подарок … тоже на неон»): the same task on the order's Antigravity account through claude_run
    (agy_run: MCP tools gift + yt, web, the role's AGENTS.md); a quota never waits here — the caller goes to Codex."""
    import claude_run
    servers = {'gift': claude_run.mcp_server(HERE / 'gift_tools.py', '--case', job, '--role', ROLE, '--work', WORK),
               'yt': claude_run.mcp_server(OBR_TOOLS / 'yt_tools.py')}
    cfg = {'tools': ['WebSearch', 'WebFetch'], 'model': 'claude-opus-5-5', 'effort': level}

    def no_wait(_seconds):
        raise RuntimeError('лимит Antigravity')

    off = codex_run.gpt_off()   # owner 2026-12-03 «Всё, без запасного GPT»: no Codex to go to — the quota is waited out

    for attempt in range(1, 4):
        logf = logs / f'{tag}-agy-{attempt}.jsonl'
        errf = logf.with_suffix('.stderr.log')
        run_env = claude_run.env(job)
        cmd = claude_run.command(cfg, ROLE, servers, web=True, resume=thread)
        began = time.monotonic()
        with logf.open('wb') as out, errf.open('wb') as err:
            try:
                p = claude_run.run(cmd, sleep=None if off else no_wait, input=claude_run.stdin(prompt), env=run_env, stdout=out,
                                   stderr=err, timeout=TIMEOUT, cwd=str(ROLE))
                code = p.returncode
            except subprocess.TimeoutExpired:
                code = 124
        summary = claude_run.summarize(codex_run.read_events(logf))
        kind = claude_run.failure_kind(summary, code)
        thread = summary.get('thread_id') or thread
        if thread:
            AGY_THREADS.add(thread)
        log('gift-agent', tag=tag, attempt=attempt, engine='agy', seconds=round(time.monotonic() - began),
            tools=summary.get('tool_calls'), failure=kind if code != 124 else 'timeout')
        if code == 124 or (not kind and summary.get('messages')):
            return (summary['messages'][-1] if summary.get('messages') else ''), thread, summary
        if kind in ('limit', 'failed') or attempt >= 3:
            raise RuntimeError(f'{tag}: Antigravity: {kind or "нет ответа"}')
        time.sleep(20 * attempt)
        if thread:
            prompt = 'Связь прерывалась. Продолжи задание с того места и закончи его: последним сообщением выдай итог.'
    raise RuntimeError(f'{tag}: Antigravity не ответил за 3 попытки')


def agent(logs, tag, prompt, job, log, thread=None, model=MODEL):
    """The task's last message, its thread and summary; a broken connection continues the same thread."""
    try:
        import agy_ask
        level = agy_ask.level('gift')
    except Exception:  # noqa: BLE001
        level = None
    if codex_run.gpt_off():   # owner 2026-12-03 «Всё, без запасного GPT»: a Codex thread starts over on Antigravity
        if thread is not None and thread not in AGY_THREADS:
            thread = None
        return agent_agy(logs, tag, prompt, job, log, thread, level or 'medium')
    if level and (thread is None or thread in AGY_THREADS):
        try:
            return agent_agy(logs, tag, prompt, job, log, thread, level)
        except Exception as error:  # noqa: BLE001 — a fresh task goes to Codex; an Antigravity thread cannot
            log('gift-agent', tag=tag, engine='agy', fallback=str(error)[:300])
            if thread is not None:
                raise
    for attempt in range(1, 5):
        logf = logs / f'{tag}-{attempt}.jsonl'
        errf = logf.with_suffix('.stderr.log')
        args = codex_run.base_args(*model, web_search='live') + mcp(job)
        cmd = [str(codex_run.codex_bin(job)), 'exec', 'resume', *args, thread, '-'] if thread else \
            [str(codex_run.codex_bin(job)), 'exec', *args, '--', '-']
        began = time.monotonic()
        with logf.open('wb') as out, errf.open('wb') as err:
            try:
                code = subprocess.run(cmd, input=prompt.encode('utf-8'), stdout=out, stderr=err, timeout=TIMEOUT,
                                      cwd=str(ROLE), env=codex_run.env(), start_new_session=True).returncode
            except subprocess.TimeoutExpired:
                code = 124
        summary = codex_run.summarize(codex_run.read_events(logf))
        stderr = errf.read_text(encoding='utf-8', errors='replace')[-4000:]
        kind = codex_run.failure_kind(summary, code, stderr)
        thread = summary['thread_id'] or thread
        log('gift-agent', tag=tag, attempt=attempt, seconds=round(time.monotonic() - began),
            tools=summary['tool_calls'], failure=kind if code != 124 else 'timeout')
        if code == 124 or (not kind and summary['messages']):
            return (summary['messages'][-1] if summary['messages'] else ''), thread, summary
        if kind == 'limit':
            time.sleep(min(codex_run.limit_wait_seconds(codex_run.rate_limits()), 3 * 3600))
        elif kind == 'failed' or attempt >= 3:
            raise RuntimeError(f'{tag}: {codex_run.failure_reason(summary, stderr)[:500]}')
        else:
            time.sleep(20 * attempt)
        if thread:
            prompt = 'Связь прерывалась. Продолжи задание с того места и закончи его: последним сообщением выдай итог.'
    raise RuntimeError(f'{tag}: не получилось за 4 попытки')


def promote(job, out):
    """The checked gift to gift/ and out/gift.md in one step: a reader sees either the old state or the whole new one."""
    work, gift, temp = job / WORK, job / 'gift', job / '.gift.partial'
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir()
    none = out.get('type') == gift_check.NONE   # owner 2026-11-20: no gift — only plan.json (and gift.json) go out
    for name in (('plan.json',) if none else NAMES):
        if (work / name).is_file():   # the best version may come without sources.md
            shutil.copyfile(work / name, temp / name)
    (temp / 'gift.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    (job / 'out').mkdir(exist_ok=True)
    if none:
        if gift.exists():
            shutil.rmtree(gift)
        os.replace(temp, gift)
        (job / 'out' / 'gift.md').unlink(missing_ok=True)   # the autodirect has no gift for this post
        return
    partial = job / 'out' / '.gift.md.partial'
    shutil.copyfile(work / 'gift.md', partial)
    if gift.exists():
        shutil.rmtree(gift)
    os.replace(temp, gift)
    os.replace(partial, job / 'out' / 'gift.md')


def keep(job):
    """The draft before the fixes, for best(): agent/gift/v1 (outside gift-work, which the agent writes)."""
    v1 = job / 'agent' / 'gift' / 'v1'
    shutil.rmtree(v1, ignore_errors=True)
    v1.mkdir(parents=True)
    for name in NAMES:
        if (job / WORK / name).is_file():
            shutil.copyfile(job / WORK / name, v1 / name)


def best(job, first, second):
    """Owner 2026-10-23 «после одного круга исправлений выдавать лучшую версию что получилось»: of the drafts before
    and after the fixes — the one without fatal errors (gift_check Checker.stop), then with fewer errors; a tie goes to
    the fixed one. The draft before the fixes wins → its files go back to gift-work, promote takes them from there."""
    def rank(result):
        return bool(result.get('fatal')), len(result['errors'])

    if rank(second) <= rank(first):
        return second, 2
    v1 = job / 'agent' / 'gift' / 'v1'
    for name in NAMES:
        (job / WORK / name).unlink(missing_ok=True)
        if (v1 / name).is_file():
            shutil.copyfile(v1 / name, job / WORK / name)
    return first, 1


def run(job, mode='video', log=None, publish=None, model=MODEL):
    """One order's gift; returns the result (also in gift-work/gift.json). Raises only on a broken agent run."""
    job = Path(job)
    log = log or (lambda stage, **data: None)
    logs = job / 'agent' / 'gift'
    logs.mkdir(parents=True, exist_ok=True)
    wait_inputs(job, mode, log)
    work = job / WORK
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    info = context(job, mode)
    (work / 'context.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    prompt = brief(job, info)
    (logs / 'brief.md').write_text(prompt, encoding='utf-8')
    start = time.time()
    message, thread, summary = agent(logs, 'gift', prompt, job, log, model=model)
    plan_file = work / 'plan.json'
    plan_after = round(plan_file.stat().st_mtime - start) if plan_file.is_file() else None
    plain_e(work)
    result, rounds, version, first = gift_check.check(job, WORK), 0, 1, None
    if not result['ok'] and thread:
        rounds, first = 1, result
        keep(job)
        fix = ('Программа проверила подарок и нашла ошибки: ' + '; '.join(result['errors'][:15]) +
               '. Исправь их в gift/… (сверяйся со страницами), вызови check, пока errors не пусто, и закончи итогом.')
        try:
            message, thread, summary = agent(logs, 'gift-fix', fix, job, log, thread=thread, model=model)
        except RuntimeError as e:   # a broken fix run: the draft before it may still go out
            log('gift-fix-failed', error=str(e)[:500])
        plain_e(work)
        result, version = best(job, first, gift_check.check(job, WORK))
    plan = load(plan_file, {}) or {}
    gift = read(work / 'gift.md', 100_000)
    promise = str(plan.get('promise') or '')
    out = {'slug': job.name, 'mode': mode, 'type': plan.get('type'), 'word': plan.get('word'), 'promise': promise,
           'title': plan.get('title'), 'items': plan.get('items'),
           **({'none_reason': str(plan.get('reason') or '')[:400]} if plan.get('type') == gift_check.NONE else {}),
           'hello': ('Привет! Нажми на кнопку — и я ' + promise[:1].lower() + promise[1:] + ' 👇') if promise else '',
           'links': [{'title': n, 'url': u} for n, u in gift_check.LINK.findall(gift)][:10], 'chars': len(gift),
           'ok': result['ok'] or not result['fatal'], 'clean': result['ok'], 'version': version,
           'errors_before_fix': len(first['errors']) if first else None, 'fatal': result['fatal'],
           'errors': result['errors'], 'warnings': result['warnings'],
           'check': {k: v for k, v in result.items() if k not in ('errors', 'warnings', 'fatal')},
           'seconds': round(time.time() - start), 'plan_after_s': plan_after, 'fix_rounds': rounds,
           'tool_calls': summary['tool_calls'], 'tokens': summary['tokens'], 'model': list(model),
           'final_message': message, 'published': False}
    if out['ok']:   # clean, or the best version without fatal errors
        out['published'] = True
        if publish is None:
            promote(job, out)
        else:
            out['published'] = bool(publish(lambda: promote(job, out)))
    (work / 'gift.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


if __name__ == '__main__':
    def _print(stage, **data):
        print(json.dumps({'stage': stage, **data}, ensure_ascii=False), flush=True)

    result = run(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else 'video', log=_print)
    print(json.dumps({k: v for k, v in result.items() if k != 'final_message'}, ensure_ascii=False, indent=1))
