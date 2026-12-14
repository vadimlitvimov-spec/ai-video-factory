"""Headless GPT turns of an own B-roll order through the mode's Codex (started by run-producer as factory).

    run_gpt.py <slug> new|resume <prompt-file> [--only-script]
Orders made from 2026-10-07 (job.json → script_agent) go through two agents, one after the other (owner 2026-10-07:
the text gets an agent of its own). The scriptwriter (agent-script/AGENTS.md, thread agent/script-thread.json, logs
run-<stamp>-script.jsonl) writes the text until the script critic's PASS; then the producer (agent/AGENTS.md, thread
agent/codex-thread.json, logs run-<stamp>.jsonl) makes the video from it in a thread of its own. Once the producer
has started, the order is the producer's: «Продолжить» goes to it. Older orders have the producer only.
The Codex thread is saved, so `own-broll resume` continues the same conversation; a run stopped from the panel
before that file was written is continued from the thread in its run log.
An order begun before 2026-10-04 has no thread: it continues in a new thread from the saved order state
(obr status). Before and after every turn the ChatGPT limits are read (no model call) into
agent/usage-<stamp>-<n>.json for the panel. The same thread is continued automatically when
- the turn stopped on the usage limit: after the window reset (at most 4 times; a reset more than 20 h away
  is left to «Продолжить»);
- the connection to the model broke: bounded backoff (at most 2 times);
- the agent ended its part undone (the producer without the MP4, the scriptwriter without the PASS): with a
  reminder that the turn ends only with it — the mode never stops for a question (owner 2026-10-04) — at most
  2 times; a physical impossibility (no source, no disk space, an undefined paid result) is then left in
  agent/report.md. A scriptwriter that still has no PASS hands the order over: the producer finishes the text.
--only-script stops after the scriptwriter (a trial of the text alone).
Before the scriptwriter's first turn the donor is downloaded and transcribed here (obr acquire + inspect, 2026-10-08):
in the trial on 20 Nick shorts the agent spent its first turns starting them, waiting and reading their logs. If that
fails, the scriptwriter runs them itself as before.
Owner 2026-10-12: network order notes carry the account's history and topics to avoid; orders with account
show them once as «Бриф сети (аккаунт <id>)» in place of owner wishes. Manual orders keep their original prompt.
"""
import hashlib
import json
import random
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import claude_run
import codex_run
import timing_trace

JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
MEMORY = Path('/srv/video-factory/projects/own-broll-mode/agent-memory')
LESSONS_MAX = 20_000  # characters of lessons put into the scriptwriter's first message
LONG_DONOR = 75  # owner 2026-10-08: a longer donor gets script/water.md first (the same as obr.LONG_DONOR)
# Owner 2026-10-15: «держи ориентир по времени с ускорением 1,15» — the posted video is the ×1.15 copy. The same numbers
# as obr.script_length (DELIVERY_SPEED, VOICE_PACE, VOICE_PACE_FAST, SCRIPT_LENGTH_MAX, SCRIPT_CEILING, SCRIPT_FLOOR): the
# brief names the budget.
DELIVERY_SPEED = 1.15
ACCOUNT_SPEED = {'creator-alpha': 1.08, 'creator-delta': 1.08, 'creator-gamma': 1.08, 'creator-beta': 1.08, 'miss': 1.08}
VOICE_PACES = {'demo_voice_02': (15.6, 17.3)}   # female voice; male uses 16.6 chars/s as obr.CHARS_PER_SECOND
DEFAULT_PACES = (16.6, 16.6)
LENGTH_MAX = 1.35
CEILING, CEILING_V2, FLOOR = 45, 42, 25
OPENING_V2_FROM = '2026-12-05T18:50:00+00:00'
FLOOR_ROOM = 2.0          # owner 2026-11-18: a very short donor's cap leaves the floor reachable (obr.SCRIPT_FLOOR_ROOM)
AIM = (38, 41)            # delivered seconds the brief aims at: tight pacing with zero fat
SHORTS = Path(__file__).resolve().parents[1] / 'agent-script' / 'ref' / 'shorts.md'  # Short samples for a long donor
OBR = Path(__file__).resolve().parents[1] / 'bin' / 'obr'
OBR_ENV = {'HOME': '/home/factory', 'USER': 'factory', 'LOGNAME': 'factory', 'LANG': 'C.UTF-8',
           'PATH': str(OBR.parent) + ':/usr/local/bin:/usr/bin:/bin', 'OBR_ROLE': 'script'}
LONGEST_SLEEP = 20 * 3600  # the unit lives 24 h (RuntimeMaxSec)
LIMIT_WAITS, RECONNECTS, NUDGES = 4, 5, 2   # owner 2026-11-12: 5 reconnects (was 2), each after codex_run.wait_online()
MISSING_THREAD = re.compile(r'(thread|session).{0,80}(not found|does not exist)|no (?:saved )?session found|'
                            r'no conversation found', re.I)
NUDGE = ('Ход закончился без выдачи MP4. Вопросов владельцу в режиме нет — решай сам по правилу 7 и продолжай '
         'заказ с сохранённого состояния до obr deliver. Закончить без выдачи можно только при физической '
         'невозможности из правила 7: тогда первой строкой agent/report.md «Не выдано: <причина>».')
SCRIPT_NUDGE = ('Ход закончился, а текст не сдан. Вопросов владельцу в режиме нет — решай сам и продолжай '
                'с сохранённого состояния: доведи script/script.json и сдай его командой obr script-review. '
                'Ход сценариста заканчивается только сданным текстом.')
SCRIPT_TAG = '-script'
SCRIPTWRITER = {'role': 'scriptwriter', 'mcp': 'script', 'cwd': codex_run.SCRIPT_DIR, 'thread': 'script-thread.json',
                'tag': SCRIPT_TAG, 'nudge': SCRIPT_NUDGE}
# владелец 25.11, путь Сергея: «у ники поставь сценариста как у сергея», у Марка — весь путь Сергея. Аккаунт → папка правил сценариста
# (agent-script-custom — AGENTS.md и ref/shorts.md с сервера Сергея, 11.11); аккаунта нет в файле — agent-script.
SCRIPT_BY_ACCOUNT = codex_run.CODE / 'agent-script-by-account.json'


def script_dir(d):
    """The scriptwriter's rules folder for the order's account (agent-script-by-account.json), else agent-script."""
    account = load(d / 'job.json').get('account') or ''
    name = (load(SCRIPT_BY_ACCOUNT) or {}).get(account) if account else None
    folder = codex_run.CODE / name if isinstance(name, str) and name.startswith('agent-script') else None
    return folder if folder and (folder / 'AGENTS.md').is_file() else codex_run.SCRIPT_DIR


def scriptwriter(d):
    return dict(SCRIPTWRITER, cwd=script_dir(d))
PRODUCER = {'role': 'producer', 'mcp': 'producer', 'cwd': codex_run.AGENT_DIR, 'thread': 'codex-thread.json',
            'tag': '', 'nudge': NUDGE}


def stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def iso(unix=None):
    value = datetime.now(timezone.utc) if unix is None else datetime.fromtimestamp(unix, timezone.utc)
    return value.strftime('%Y-%m-%dT%H:%M:%SZ')


def save(path, value):
    temp = path.with_name(path.name + '.partial')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    temp.replace(path)


def load(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def agent_runs(agent, who):
    """Run logs of one agent of the order: the scriptwriter's end with -script."""
    return [p for p in sorted(agent.glob('run-*.jsonl')) if p.stem.endswith(SCRIPT_TAG) == bool(who['tag'])]


def logged_thread(agent, who=PRODUCER):
    """Thread of the agent's latest run log. A stop from the panel kills the run before its thread file is written, so
    «Продолжить» used to open a new thread that re-read the whole order (order q3DoYC8oUwk, 2026-10-04: twice)."""
    for log in reversed(agent_runs(agent, who)):
        try:
            with log.open(encoding='utf-8', errors='replace') as handle:
                for line in handle:
                    if '"thread.started"' in line:
                        thread = json.loads(line).get('thread_id')
                        if thread:
                            return str(thread)
                    if '"subtype":"init"' in line.replace(' ', '') and '"session_id"' in line:  # Claude Code
                        thread = json.loads(line).get('session_id')
                        if thread:
                            return str(thread)
        except (OSError, ValueError):
            continue
    return None


def started(agent, who):
    return (agent / who['thread']).is_file() or logged_thread(agent, who) is not None


def script_passed(d):
    """The script critic passed exactly the current text (obr script-review)."""
    review, narration = load(d / 'reviews' / 'script.json'), d / 'script' / 'narration.txt'
    return review.get('decision') == 'PASS' and narration.is_file() and review.get('narration_sha256') == sha(narration)


def needs_script(d):
    """The scriptwriter goes first in orders made with it, until its text passes or the producer has started."""
    return bool(load(d / 'job.json').get('script_agent')) and not started(d / 'agent', PRODUCER) and not script_passed(d)


def continue_prompt(slug, text):
    """The order has no thread yet (begun before 2026-10-04, or it never started a turn)."""
    return (f'Заказ режима «Собственный B-roll» {slug} уже начат: каталог {JOBS / slug}. Его начинал другой агент, '
            'все материалы и состояние — в каталоге заказа. Продолжай по своим инструкциям с сохранённого состояния: '
            f'сначала obr status {slug}, прочитай job.json и, если есть, agent/report.md и agent/question-answered-*.md.\n\n'
            + text)


def prepare_source(slug, d, run=subprocess.run):
    """obr acquire + inspect for the scriptwriter, before its first turn. True when the transcript is there."""
    began, steps = time.monotonic(), {}
    if not (d / 'source' / 'transcript.txt').is_file():
        for step, timeout in (('acquire', 1200), ('inspect', 1800)):
            try:
                p = run([str(OBR), step, slug], capture_output=True, text=True, timeout=timeout, cwd=str(OBR.parents[1]),
                        env=OBR_ENV, stdin=subprocess.DEVNULL)
                steps[step] = p.returncode
            except (OSError, subprocess.TimeoutExpired) as error:
                steps[step] = type(error).__name__
            if steps[step] != 0:
                break
    ready = (d / 'source' / 'transcript.txt').is_file()
    save(d / 'agent' / 'prepare.json', {'at': iso(), 'steps': steps, 'ready': ready,
                                        'seconds': round(time.monotonic() - began, 1)})
    return ready


def lessons_text(memory=None):
    """The scriptwriter's lessons (memory script-*.md) inline in its first message: in the trial (2026-10-08) every
    text began with listing the memory and reading each lesson, one model turn apiece."""
    parts, size = [], 0
    try:
        files = sorted(Path(memory or MEMORY).glob('script-*.md'))
    except OSError:
        return ''
    for p in files:
        try:
            text = p.read_text(encoding='utf-8').strip()
        except OSError:
            continue
        if size + len(text) > LESSONS_MAX:
            parts.append(f'(остальные уроки script-*.md — в {memory or MEMORY}, прочитай их сам)')
            break
        parts.append(f'### {p.name}\n{text}')
        size += len(text)
    return '\n\n'.join(parts)


OPENING_LAST = 6   # owner 2026-11-02: the scriptwriter sees how the last releases of the network opened
SENTENCE = re.compile(r'(?<=[.!?…])\s+')


def opening_form(text):
    """The opening form of a narration (AGENTS.md step 5, «Начало ролика»), by its first sentence."""
    first = SENTENCE.split(text.strip())[0]
    if first.rstrip().endswith('?'):
        if re.match(r'(?i)почему у (одних|других|кого-то)\b', first):   # owner 2026-11-12: Maksimenko's frame
            return 'вопрос-контраст'
        if re.match(r'(?i)что будет,? если\b', first):
            return 'вопрос «что будет, если»'
        return 'боль — вопрос'
    if re.match(r'(?i)если\b', first):
        return 'боль — «если…»'
    if re.match(r'(?i)(хватит|перестань|больше не)\b', first):
        return 'боль — «хватит…»'
    return 'заявление'


def recent_narrations(slug, n):
    """The network's latest texts (by narration.txt time), newest first, this order aside."""
    rows = []
    for d in JOBS.glob('net-2026*'):
        f = d / 'script' / 'narration.txt'
        if d.name != slug and f.is_file():
            rows.append((f.stat().st_mtime, f))
    return [f for _, f in sorted(rows, reverse=True)[:n]]


def recent_openings(slug, n=OPENING_LAST):
    """The first two sentences of the network's latest texts, newest first. Owner 2026-11-19 (hit audit): the pain of
    each brief is no longer listed — «боль — не чаще раза в три выпуска» made three scriptwriters drop the pain."""
    out = []
    for f in recent_narrations(slug, n):
        text = f.read_text(encoding='utf-8')
        out.append(f'- {opening_form(text)}: «{" ".join(SENTENCE.split(text.strip())[:2])[:240]}»')
    return out


REGISTRY = Path('/srv/video-factory/network/registry.sqlite')
AUDIENCE_LAST = 8      # owner 2026-11-19 («можно чтобы стата прикладывалась»): the last published openings with numbers
TRIAL_VIEWS = 100      # Instagram's trial portion: the first snapshot with this many views
TRIAL_WAIT_H = 6       # a reel younger than this without the trial portion is not listed yet


def audience_openings(slug, n=AUDIENCE_LAST):
    """Owner 2026-11-19 (hit audit, «можно чтобы стата прикладывалась что ли»): the first sentence of the network's last
    published reels with how Instagram's first ~100 viewers met them — skip_rate (left in the first 3 s) and saves on
    the first snapshot with ≥ 100 views (registry.sqlite, read-only), and the views so far. The hit «лимит» 18.11:
    13.8 % and 5 saves of 129; the four reels of the same day 36–57 %. No registry or a broken row — no block."""
    import sqlite3
    out = []
    try:
        con = sqlite3.connect(f'file:{REGISTRY}?mode=ro', uri=True, timeout=5)
    except sqlite3.Error:
        return out
    try:
        rows = con.execute(
            "select r.date, r.account, r.order_slug, p.remote_id, coalesce(p.word, ''), p.published_at "
            "from publications p join releases r on r.id = p.release_id "
            "where p.platform = 'instagram' and p.format = 'reels' and p.remote_id is not null "
            "and p.published_at is not null and r.order_slug is not null and r.order_slug != ? "
            "order by p.published_at desc limit 60", (slug,)).fetchall()
        seen, now = set(), datetime.now(timezone.utc)
        for date, account, order, media, word, published in rows:
            if len(out) >= n or order in seen:
                continue
            seen.add(order)
            f = JOBS / order / 'script' / 'narration.txt'
            if not f.is_file():
                continue
            trial = None
            for (metrics,) in con.execute('select metrics from channel_media_snapshots where media_id = ? order by at',
                                          (media,)):
                m = json.loads(metrics or '{}')
                if (m.get('views') or 0) >= TRIAL_VIEWS:
                    trial = m
                    break
            last = con.execute('select metrics from channel_media where media_id = ?', (media,)).fetchone()
            total = f"{(json.loads(last[0] or '{}').get('views') if last else None) or 0:,}".replace(',', ' ')
            age_h = (now - datetime.fromisoformat(published)).total_seconds() / 3600
            if not trial and age_h < TRIAL_WAIT_H:
                continue
            first = SENTENCE.split(f.read_text(encoding='utf-8').strip())[0][:200]
            label = f'{date[8:10]}.{date[5:7]} {account}' + (f' «{word}»' if word else '')
            if trial:
                stat = (f'первые {trial["views"]} просмотров: пролистали {round(float(trial.get("skip_rate") or 0))} %, '
                        f'сохранили {trial.get("saves") or 0}; всего {total}')
            else:
                stat = f'до {TRIAL_VIEWS} просмотров не дошёл (всего {total})'
            out.append(f'- {label}: «{first}» — {stat}')
    except (sqlite3.Error, ValueError, TypeError, OSError):
        return out
    finally:
        con.close()
    return out


LIVE_LAST = 10   # owner 2026-11-19: «живые обороты надо сохранить и чтобы они были разные»
LIVE_WORDS = {   # the live words of AGENTS.md «Голос» and the ones the texts reach for, as patterns over lower case
    'на минуточку': r'на минуточку', 'пашет': r'\bпаш(ет|ут)\b', 'жрёт': r'\bжр[её]т\b', 'бесяче': r'\bбесяч',
    'мой любимый': r'\b(мой|моя|моё|мое) любим', 'просто вдумайся': r'просто вдумайся',
    'от сердца отрываю': r'от сердца отрыва', 'потом скажешь спасибо': r'скажешь спасибо',
    'абсолютно сумасшедшая вещь': r'абсолютно сумасшедш', 'прикинь': r'\bприкинь', 'самое интересное': r'самое интересное',
    'звучит как шутка': r'звучит как шутка', 'честно говоря': r'честно говоря', 'кстати': r'\bкстати\b',
    'буквально': r'\bбуквально\b'}


def recent_live_words(slug, n=LIVE_LAST):
    """Owner 2026-11-19: the live words stay, but differ from video to video («на минуточку» stood in 8 of 11 texts
    for 19–21.11). The live words found in two or more of the network's last n texts, most used first."""
    texts = [f.read_text(encoding='utf-8').lower() for f in recent_narrations(slug, n)]
    counts = {word: sum(1 for t in texts if re.search(pattern, t)) for word, pattern in LIVE_WORDS.items()}
    return len(texts), [f'«{word}» — в {c}' for c, word in sorted(((c, w) for w, c in counts.items() if c >= 2),
                                                                     key=lambda x: -x[0])]


def writer_examples(slug, d):
    """Optional offline retrieval. A cold/missing index must never block the script."""
    if not slug.startswith('net-') or d != JOBS / slug:
        return ''
    helper = Path(__file__).with_name('writer_rag.py')
    python = '/srv/video-factory/projects/stage5/align-venv/bin/python'
    try:
        result = subprocess.run(
            [python, '-I', '-B', str(helper), '--job', slug], timeout=6, check=True,
            env={**OBR_ENV, 'TOKENIZERS_PARALLELISM': 'false', 'OPENBLAS_NUM_THREADS': '1',
                 'OMP_NUM_THREADS': '1'}, stdin=subprocess.DEVNULL,
            capture_output=True, encoding='utf-8')
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return ''
    return result.stdout if result.stdout.startswith('Память сценариста.') and len(result.stdout) <= 1000 else ''


def scriptwriter_prompt(slug, d, prepared=False, memory=None, *, examples=''):
    job = load(d / 'job.json')
    sheets = ', '.join('source/' + p.name for p in sorted((d / 'source').glob('sheet-*.jpg')))
    seconds = float(load(d / 'source' / 'probe.json').get('duration') or 0)
    source = (f'Исходник уже скачан и распознан: source/transcript.txt, листы кадров {sheets or "source/sheet-*.jpg"}. '
              'obr acquire и inspect не повторяй. obr status, job.json и list_files новому заказу не нужны: всё нужное — '
              'в этом сообщении.\n' if prepared else '')
    shorts = ''
    speed = ACCOUNT_SPEED.get(job.get('account'), DELIVERY_SPEED)
    ceil = CEILING_V2 if str(job.get('created_at') or '') >= OPENING_V2_FROM else CEILING
    if seconds > LONG_DONOR:  # owner 2026-10-08: a long donor is raw material for a Short, not a story to retell
        source += (f'Донор длиннее {LONG_DONOR} с ({round(seconds)} с): из него делается шортс, а не пересказ. Сначала '
                   'script/water.md — суть, вода, план шортса и «не вошло» (AGENTS.md, шаг 2, «Донор длиннее 75 секунд»).\n')
        try:
            shorts = (script_dir(d) / 'ref' / 'shorts.md').read_text(encoding='utf-8').strip()
        except OSError:
            shorts = ''
        voice = ((job.get('profile') or {}).get('voice') or {}).get('voice_id')
        pace, fast = VOICE_PACES.get(voice, DEFAULT_PACES)
        source += (f'Длина: выкладывается версия ×{speed}. Весь наш текст вместе с CTA — от {FLOOR} до {ceil} с '
                   f'в выдаче (целься в ≈{round(AIM[0] * speed * pace)}–{round(AIM[1] * speed * pace)} знаков, '
                   f'диапазон ≈{round(FLOOR * speed * fast)}–{round(ceil * speed * pace)}); длину донора не догоняй. '
                   'Не влезает — самый слабый удар плана уходит в «## Не вошло», а не скороговоркой.\n')
    if 0 < seconds <= LONG_DONOR:
        voice = ((job.get('profile') or {}).get('voice') or {}).get('voice_id')
        pace, fast = VOICE_PACES.get(voice, DEFAULT_PACES)
        low, high = round(FLOOR * speed * fast), round(ceil * speed * pace)
        source += (f'Длина: выкладывается версия ×{speed}. Весь наш текст вместе с CTA — от {FLOOR} до {ceil} с в '
                   f'выдаче (зритель даёт ролику ≈20 с, лишние секунды роняют досмотр), это ≈{low}–{high} знаков речи; '
                   f'целься в ≈{round(AIM[0] * speed * pace)}–{round(AIM[1] * speed * pace)}. Длину донора не догоняй: короче донора — нормально. '
                   'Не влезает — сначала вода, потом самый слабый удар целиком, а не скороговоркой. ' +
                   (f'Донор короткий ({seconds:.0f} с): текст без главы CTA ещё и не длиннее донора больше чем на треть — '
                    f'до ≈{round(max(max(seconds * LENGTH_MAX, FLOOR) * speed * pace, FLOOR * speed * fast - len(str(job.get("own_cta") or "")) - 2 + FLOOR_ROOM * speed * pace))} знаков; obr script меряет донора до '
                    'его CTA (donor_cta_at) и без рекламы посреди (donor_skip).' if seconds * LENGTH_MAX < ceil else '') + '\n')
    openings = []  # owner 2026-11-24 («Уроки, критик, начала, стата»): no last openings of the network
    if openings:  # owner 2026-11-02: the opening forms rotate over the network; 2026-11-19: the pain is not rotated
        source += ('Как начинались последние выпуски сети, новые сверху: не повторяй их слова дословно. Первая фраза — '
                   'про зрителя; если у темы есть боль, которую узнает почти любой, — начни с неё, даже если у прошлых '
                   'выпусков тоже была боль (AGENTS.md, «Как писать», п. 1).\n'
                   + '\n'.join(openings) + '\n')
    audience = []  # owner 2026-11-24: nor their Instagram stats
    if audience:  # owner 2026-11-19 (hit audit): «можно чтобы стата прикладывалась»
        source += ('Как зрители Instagram встретили начала последних вышедших роликов сети, новые сверху (первая сотня '
                   'просмотров; «пролистали» — ушли в первые 3 секунды). Меньше 25 % и есть сохранения — начало '
                   'сработало; больше 50 % — не сработало, его построение не повторяй. Хит «лимит» 18.11: 14 % и '
                   '5 сохранений из 129.\n' + '\n'.join(audience) + '\n')
    seen_texts, live = recent_live_words(slug)
    if live and False:  # owner 2026-11-20: short rules forbid stock live words, the hint is off. owner 2026-11-19: «живые обороты надо сохранить и чтобы они были разные»
        source += (f'Живые слова, которые уже стояли в последних {seen_texts} текстах сети: {", ".join(live)}. Зритель '
                   'видит несколько наших роликов подряд: эти сейчас не бери, возьми другие из AGENTS.md или своё к '
                   'месту фразы.\n')
    lessons = ''  # owner 2026-11-24: nor the scriptwriter's lessons (agent-memory/script-*.md archived)
    notes = job.get('notes') or 'нет'
    # owner 2026-11-24 («убирай этот бриф пусть он не дается он бесполезный»): network orders get no «Бриф сети»
    # line, even an order started with one; manual orders keep the owner's wishes
    wishes = '' if job.get('account') else f'Пожелания владельца: {notes}\n'
    if ((job.get('profile') or {}).get('avatar') or {}).get('gender') == 'f':  # owner 2026-10-13: the heroine
        # 2026-10-14: «весь текст от первого лица» made the scriptwriter add sentences about herself (я нашла, я
        # разобралась, я обратила внимание, для меня это…): 1012 chars / 64.7 s against 836 / 50.2 s for the same donor.
        wishes += ('Ведущая — девушка (героиня блога): где она говорит о себе (CTA и т. п.) — в женском роде (выложила, '
                   'нашла). Фраз о себе ради этого не добавляй («я разобралась», «я обратила внимание», «для меня это…»): '
                   'каждая фраза несёт мысль донора, текст не длиннее, чем у ведущего-мужчины.\n')
    # владелец 25.11, путь Сергея: у Сергея задание сценариста несёт строки ниши (agent-script/niche-ai.md) — здесь niche-<аккаунт>.md папки правил
    niche_file = script_dir(d) / f'niche-{job.get("account") or ""}.md'
    niche = (f'Ниша и рассказчик ({script_dir(d).name}/{niche_file.name}):\n' + niche_file.read_text(encoding='utf-8').strip()
             + '\n') if job.get('account') and niche_file.is_file() else ''
    return (f'Новый заказ режима «Собственный B-roll». Ты — сценарист: ролик по твоему тексту делает другой агент.\n'
            f'slug: {slug}\nКаталог заказа: {d}\nСсылка на исходный ролик: {job.get("url")}\nCTA: {job.get("own_cta")}\n'
            + wishes + niche + source + examples +
            'Напиши сценарий по своим инструкциям (AGENTS.md), сдай его командой obr script-review '
            'и закончи коротким итогом. Вопросов владельцу нет: всё решай сам.' +
            ('\n\nТвои уроки из памяти (agent-memory/script-*.md) — целиком, отдельно их читать не нужно:\n\n' + lessons
             if lessons else '') +
            (f'\n\nОбразцы шортсов ({script_dir(d).name}/ref/shorts.md) — структура и ритм для текста из длинного донора:\n\n'
             + shorts if shorts else ''))


def handover_prompt(slug, d, kind, prompt):
    """The producer's first turn after the scriptwriter."""
    if kind == 'new':
        base = prompt
    else:
        from launcher import order_prompt
        base = order_prompt(slug) + '\n\nСообщение владельца, пришедшее во время работы сценариста:\n' + prompt
    if script_passed(d):
        note = ('Сценарий уже написал сценарист — отдельный агент, и текст прошёл независимую проверку сценария '
                '(reviews/script.json, PASS): script/script.json, script/narration.txt, script/sources.md. Снимков страниц '
                'сценарист не делает: страницы GitHub и первоисточников для кадра снимаешь ты по ссылкам и фразам из '
                f'sources.md (шаг 3). Речь не переписывай. Начни с obr status {slug}, затем шаг 2 своих инструкций.')
    else:
        note = ('Сценарий написал сценарист — отдельный агент, но PASS проверки сценария у текста нет (reviews/script.json). '
                f'Начни с obr status {slug}: сначала доведи текст — исправь замечания и obr script-review (без PASS '
                'проверка до голоса не запустится), затем шаг 2 своих инструкций.')
    water = water_spans(d)
    if water:  # KGGpiYJWXHU 8.10: the producer studied 8 big frames of the donor's ebook ad that the text had cut
        note += ('\nВ тексте нет этих отрезков донора (script/water.md, «## Вода»): ' + ', '.join(water) +
                 ' с. Их крупные кадры и строки карты донора не нужны — изучай только то, что вошло в речь.')
    note += ('\nДо вёрстки: ref/scene-plan.md → script/scene-plan.json → obr scene-plan. '
             'Все независимые источники — одним broll/assets-plan.json и obr assets; готовые материалы используй повторно.')
    return base + '\n\n' + note


def water_spans(d):
    """The «## Вода» spans of script/water.md («- 72.78–78.92: …»), merged when they touch: what the Short left out."""
    try:
        text = (d / 'script' / 'water.md').read_text(encoding='utf-8')
    except OSError:
        return []
    section = re.search(r'^## Вода\s*$(.*?)(?=^## |\Z)', text, re.M | re.S)
    spans = sorted((float(a), float(b)) for a, b in re.findall(r'^\s*[-*]\s*(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)',
                                                               section.group(1) if section else '', re.M))
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 1.0:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [f'{a:g}–{b:g}' for a, b in merged if b - a >= 3]


def command(slug, cfg, thread, who):
    if cfg.get('engine') == 'claude':  # owner 2026-10-19: the order's engine profile is a Claude one
        return claude_run.command(cfg, who['cwd'], {'obr': claude_run.obr_server(slug, who['mcp'])}, web=True,
                                  resume=thread)
    codex = str(codex_run.codex_bin(JOBS / slug))
    args = codex_run.base_args(cfg['model'], cfg['effort'], web_search='live') + codex_run.mcp_args(slug, who['mcp'])
    if thread:
        return [codex, 'exec', 'resume', *args, thread, '-']
    return [codex, 'exec', *args, '-']


def needs_nudge(slug, d):
    """An undelivered order ended its turn without the MP4 (technical selftests excepted)."""
    return not slug.startswith('selftest-') and not (d / 'delivery' / 'final.mp4').is_file()


def role_config(who, d=None):
    claude = claude_run.pick(d, who['role']) if d is not None else None
    if claude:
        return claude
    forced = codex_run.forced(d)   # 2026-11-17: job.json → gpt_override
    if forced:
        return {'engine': 'gpt', 'model': forced[0], 'effort': forced[1]}
    settings = codex_run.engine()
    cfg = settings.get(who['role']) or settings['producer']  # engine.json before 2026-10-07 had no scriptwriter
    if cfg.get('engine') != 'gpt':
        raise SystemExit('engine.json: агенты режима работают только на GPT через Codex')
    return cfg


def turns(slug, who, kind, prompt, undone, runner, limits, sleep):
    """Turns of one agent until its part is done or it has to wait for the owner's «Продолжить».
    Returns (exit code, summary, continued counts, log, why it stopped)."""
    d = JOBS / slug
    agent = d / 'agent'
    cfg = role_config(who, d)
    claude = cfg.get('engine') == 'claude'
    engine = claude_run if claude else codex_run
    if claude:
        limits = lambda: []  # noqa: E731 — Claude Code has no limit readings without a model turn
    run_stamp = stamp()
    log = agent / f'run-{run_stamp}{who["tag"]}.jsonl'
    errors = agent / f'run-{run_stamp}{who["tag"]}.stderr.log'
    thread_file = agent / who['thread']
    state = load(thread_file) if kind == 'resume' else {}
    thread, total = state.get('thread_id'), state.get('tokens_total') or {}
    recovered = False
    if kind == 'resume' and not thread:
        thread = logged_thread(agent, who)
        recovered = thread is not None
    if kind == 'resume' and not thread:
        prompt = continue_prompt(slug, prompt)
    owner_prompt = prompt
    code, summary, attempt, why = 1, None, 0, 'done'
    used = {'limit': 0, 'reconnect': 0, 'nudge': 0}
    while True:
        attempt += 1
        before, began = limits(), time.monotonic()
        offset = log.stat().st_size if log.exists() else 0
        error_offset = errors.stat().st_size if errors.exists() else 0
        with log.open('ab') as out, errors.open('ab') as err:
            try:
                if claude and kind == 'resume' and attempt == 1:
                    import claude_window
                    claude_window.resume(claude_run.settings(), d)
                execute = (lambda *a, **kw: claude_run.run(*a, runner=runner, **kw)) if claude else runner
                code = timing_trace.model_run(execute, d, who['role'], command(slug, cfg, thread, who),
                                              input=claude_run.stdin(prompt) if claude else prompt.encode('utf-8'),
                                              stdout=out, stderr=err, cwd=str(who['cwd']),
                                              env=claude_run.env(d) if claude else codex_run.env()).returncode
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:  # RuntimeError: no Claude sign-in
                code = 124 if isinstance(error, subprocess.TimeoutExpired) else 1
                err.write((type(error).__name__ + ': ' + str(error)[:1000]).encode('utf-8'))
        summary = engine.summarize(codex_run.read_events(log, offset))
        with errors.open('rb') as err:
            err.seek(max(error_offset, errors.stat().st_size - 4000))
            stderr = err.read().decode('utf-8', errors='replace')
        failure = engine.failure_kind(summary, code, stderr)
        if failure and not summary['failed']:
            summary['failed'] = True
            summary['terminal_errors'] = [stderr or f'{"Claude Code" if claude else "Codex"} exit {code}']
        if recovered and failure and not summary['turns'] and MISSING_THREAD.search(codex_run.failure_reason(summary, stderr)):
            # Codex could not continue the thread recovered from the log: fall back to a new thread once.
            recovered, thread, total = False, None, {}
            prompt = continue_prompt(slug, owner_prompt)
            continue
        recovered = False
        if summary['thread_id'] and summary['thread_id'] != thread:
            thread, total = summary['thread_id'], {}  # a new thread counts its tokens from zero
        if claude:  # Claude Code reports what this run used; the thread's total is kept by adding
            tokens = dict(summary['tokens'])
            total = {k: total.get(k, 0) + v for k, v in tokens.items()}
        else:
            # Codex reports the thread's running total: this run used the growth since the previous run.
            tokens = {k: max(0, v - total.get(k, 0)) for k, v in summary['tokens'].items()} if summary['turns'] else \
                {k: 0 for k in summary['tokens']}
            if summary['turns']:
                total = summary['tokens']
        if thread:
            save(thread_file, {'thread_id': thread, 'model': cfg['model'], 'effort': cfg['effort'], 'saved_at': iso(),
                               'tokens_total': total})
        after = limits()
        limit_stop = failure == 'limit'
        save(agent / f'usage-{run_stamp}-{attempt}.json', {
            'engine': cfg.get('engine', 'gpt'), 'agent': who['role'], 'model': cfg['model'], 'effort': cfg['effort'],
            'started_at': iso(time.time() - (time.monotonic() - began)),
            'finished_at': iso(), 'seconds': round(time.monotonic() - began, 1), 'exit': code,
            'turns': summary['turns'], 'tool_calls': summary['tool_calls'], 'tokens': tokens,
            **({k: summary[k] for k in ('primary_tokens', 'auxiliary_tokens', 'model_usage', 'model_usage_scope',
                                      'model_usage_delta', 'usage_notes')
                if k in summary} if claude else {}),
            'before': before, 'after': after, 'limit_stop': limit_stop})
        if limit_stop:
            why = 'limit'
            if used['limit'] >= LIMIT_WAITS:
                break
            used['limit'] += 1
            wait = claude_run.limit_wait_seconds(summary) if claude else codex_run.limit_wait_seconds(after)
            save(agent / 'limit-wait.json', {'waiting_for_limit_reset_s': wait, 'since': iso(),
                                             'resume_after': iso(time.time() + wait),
                                             'provider': 'Claude' if claude else 'ChatGPT'})
            if wait > LONGEST_SLEEP:
                break  # the panel shows «Продолжить» and the reset time; the unit would not live that long
            with timing_trace.span(d, 'backoff', 'usage-limit', requested_seconds=wait):
                sleep(wait)
            (agent / 'limit-wait.json').unlink(missing_ok=True)
            prompt = (f'Лимит подписки {"Claude" if claude else "ChatGPT"} восстановлен. Продолжай заказ {slug} с сохранённого состояния: сначала obr status {slug}.'
                      if thread else owner_prompt)
        elif failure:
            why = 'failed'
            if used['reconnect'] >= RECONNECTS or failure != 'transient':
                break
            used['reconnect'] += 1
            delay = min(300, 60 * 2 ** (used['reconnect'] - 1)) + random.uniform(0, 5)
            with timing_trace.span(d, 'backoff', 'provider-reconnect', requested_seconds=delay):
                sleep(delay)
                if sleep is time.sleep:  # a slow link: do not burn the retry while the provider is unreachable
                    codex_run.wait_online(url=codex_run.CLAUDE_ONLINE_URL if claude else codex_run.ONLINE_URL)
            prompt = (f'Связь с моделью прерывалась. Продолжай заказ {slug} с сохранённого состояния: сначала obr status {slug}.'
                      if thread else owner_prompt)
        elif not thread:
            why = 'no-thread'
            break
        elif undone():
            why = 'undone'
            if used['nudge'] >= NUDGES:
                break
            used['nudge'] += 1
            prompt = who['nudge']
        else:
            why = 'done'
            break
    return code or (1 if summary and summary['failed'] else 0), summary, used, log, why


def finish(agent, who, code, summary, used, log, extra=None):
    cfg = role_config(who, agent.parent)
    exit_info = {'finished': iso(), 'exit': code, 'log': str(log), 'engine': cfg.get('engine', 'gpt'), 'agent': who['role'],
                 'model': cfg['model'], 'effort': cfg['effort'], 'continued': used, **(extra or {})}
    if summary and summary['failed']:
        exit_info['error'] = codex_run.failure_reason(summary)[:1000]
    save(agent / 'last-exit.json', exit_info)
    return code


def run(slug, kind, prompt_file, only_script=False, runner=subprocess.run, limits=codex_run.rate_limits, sleep=time.sleep,
        prepare=prepare_source):
    d = JOBS / slug
    agent = d / 'agent'
    (agent / 'limit-wait.json').unlink(missing_ok=True)  # a stop during the wait left it behind
    prompt = Path(prompt_file).read_text(encoding='utf-8')
    if needs_script(d):
        SCRIPT = scriptwriter(d)
        resumed = started(agent, SCRIPT)
        if kind == 'resume' and resumed:
            first = prompt
        else:
            prepared = prepare(slug, d)
            examples = writer_examples(slug, d) if kind == 'new' and not resumed else ''
            first = scriptwriter_prompt(slug, d, prepared, examples=examples)
            if kind == 'resume':
                first += '\n\n' + prompt
        code, summary, used, log, why = turns(slug, SCRIPT, 'resume' if resumed else 'new', first,
                                              lambda: not script_passed(d), runner, limits, sleep)
        if why not in ('done', 'undone') or only_script:
            # Limit, broken connection or no thread: «Продолжить» brings the scriptwriter back.
            return finish(agent, SCRIPT, code, summary, used, log, {'script_passed': script_passed(d)})
    elif only_script:
        return 0
    if load(d / 'job.json').get('script_agent') and not started(agent, PRODUCER):
        kind, prompt = 'new', handover_prompt(slug, d, kind, prompt)
    code, summary, used, log, _ = turns(slug, PRODUCER, kind, prompt, lambda: needs_nudge(slug, d), runner, limits, sleep)
    return finish(agent, PRODUCER, code, summary, used, log)


if __name__ == '__main__':
    argv = sys.argv[1:]
    sys.exit(run(*[a for a in argv if a != '--only-script'][:3], only_script='--only-script' in argv))
