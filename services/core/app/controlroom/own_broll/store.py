"""Read-only projection of own B-roll orders and mailbox requests to the root dispatcher.

The panel never starts processes itself: it drops a validated JSON request into
inbox/new and reads the dispatcher's answer from responses/. Orders, reports and
MP4s are read from the order folders; nothing here writes outside inbox/ (except card frames in its private /tmp).
"""
import json
from controlroom.network.store import start_payload
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
SLUG_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')
OWN_PRESENTERS = Path('/opt/video-factory-own-broll/presenters.json')  # our presenters: look → voice, name
EDITION = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
CHAPTER_COPY = re.compile(r'-b-')  # tools/lite.py: JOBS / f'{slug}-b-{group}'
MAIN_LOCK = threading.Lock()  # panel/*.json — the owner's marks: main version per donor, ratings
SPEED_FILE = re.compile(r'final-x\d(?:\.\d{1,2})?\.mp4')  # obr deliver's faster copy beside final.mp4
KEY = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
WINDOWS = {'five_hour': '5 часов', 'seven_day': 'Неделя', 'seven_day_opus': 'Неделя · Opus', 'seven_day_sonnet': 'Неделя · Sonnet'}
AGENT_NAMES = {'gpt-6.1-sol': 'GPT-6.1 Sol', 'gpt-6-astra': 'GPT-6 Astra', 'gpt-6-sol': 'GPT-6 Sol'}
# Owner 2026-10-31 «не могу понять ролик остановился или работает»: the lite order's real stage comes from its log.jsonl.
AGENT_LOG = re.compile(r'(.+)-(\d+)')  # agent/lite/<tag>-<attempt>.jsonl
BUSY_SECONDS = 900   # an order without a unit counts as working while its files change (a stage's log is written at least this often)
ACTIVE_STATES = {'running', 'waiting_chat', 'waiting_limit', 'queued', 'starting'}
SIDE_STAGES = {'first-sources', 'gift'}  # lite.py threads beside the main line: they never mean its current stage
START_MINUTES = 15  # a fresh order waits this long for its service; later, with no trace of a run, nothing is starting it
STALL_MINUTES = 45  # the director's model call is silent up to ~20 min, the render log moves every ~6 min
# owner 2026-11-15: a studio order's step by the phase in broll/studio-state.json (tools/studio_graphics.py)
STUDIO_STEP = {'storyboard': 'storyboard', 'storyboard-review': 'storyboard-review', 'video': 'graphics',
               'chapters': 'graphics', 'check': 'check', 'done': 'check'}
FINISH_TEXT = {'broll': 'Рендер сцен B-roll', 'assemble': 'Сборка: ведущая, титры, музыка', 'render': 'Финальный рендер',
               'qa': 'Проверка файла', 'delivery': 'Выдача и ускоренная копия'}
# owner 2026-11-23 («настрой нормально путь»): the finish of an order on the skill (tools/skill_broll.py finish)
SKILL_FINISH_TEXT = {'broll': 'Концовка цеха и склейка с картинкой скила', 'assemble': 'Сборка: аватар, титры, звуки, музыка'}
HEROINE_FINISH_TEXT = {'broll': 'Концовка «Студии»: кадры в очереди студии, склейка наплывом',
                       'assemble': 'Сборка: звуки, титры, музыка'}
# Card frames (owner 2026-10-15: «не понимаю, о чём были ролики»). The studio's PrivateTmp — rebuilt after a restart.
THUMBS = Path(os.environ.get('OWN_BROLL_THUMBS', '/tmp/own-broll-thumbs'))
THUMB_AT = 1.5  # seconds: past the first scene's entrance, the hook card is on screen
_thumb_slots = threading.BoundedSemaphore(2)  # a list of cards must not start ffmpeg per card (unit TasksMax=64)
_scans = {}


def gpt_window(bucket):
    """Id and title of a ChatGPT limit window (Codex app-server reading)."""
    minutes = bucket.get('window_minutes')
    title = {300: '5 часов', 10080: 'Неделя'}.get(minutes) or f'{round(minutes / 60)} ч'
    limit = bucket.get('limit_id') or 'codex'
    return f'gpt-{limit}-{minutes}', title + ('' if limit == 'codex' else f' · {limit}')


def gpt_deltas(before, after):
    """Window use during one GPT run from the readings before and after it; a reset in between makes the
    reading after the run a lower bound."""
    first = {(b.get('limit_id'), b.get('window_minutes')): b for b in before or []}
    out = {}
    for bucket in after or []:
        start = first.get((bucket.get('limit_id'), bucket.get('window_minutes')))
        if not start:
            continue
        key, title = gpt_window(bucket)
        reset = start.get('resets_at') != bucket.get('resets_at')
        used = bucket['used_percent'] if reset else bucket['used_percent'] - start['used_percent']
        out[key] = {'title': title, 'percent': float(used), 'resets': int(reset)}
    return out


def scan_stream(path):
    """Claude Code stream-json: subscription readings (rate_limit_event) and run results.

    Only lines that can carry them are parsed; results are cached by size and mtime.
    """
    path = Path(path)
    try:
        info = path.stat()
    except OSError:
        return None
    key = (str(path), info.st_size, info.st_mtime_ns)
    if key in _scans:
        return _scans[key]
    readings, results = [], []
    with open(path, encoding='utf-8', errors='replace') as handle:
        for line in handle:
            if 'rate_limit_event' in line:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                windows = (event.get('rate_limit_info') or {}).get('unifiedWindows') or {}
                reading = {name: (value.get('utilization'), value.get('resetsAt')) for name, value in windows.items()
                           if isinstance(value, dict) and isinstance(value.get('utilization'), (int, float))}
                if reading:
                    readings.append(reading)
            elif '"result"' in line:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get('type') == 'result':
                    results.append({'session': event.get('session_id'), 'cost': event.get('total_cost_usd') or 0,
                                    'ms': event.get('duration_ms') or 0, 'turns': event.get('num_turns') or 0})
    value = {'readings': readings, 'results': results, 'mtime': info.st_mtime}
    if len(_scans) > 500:
        _scans.clear()
    _scans[key] = value
    return value


def window_deltas(readings):
    """Sum of (last − first) utilization per window, split at every window reset."""
    out = {}
    for name in WINDOWS:
        seq = [r[name] for r in readings if name in r]
        if not seq:
            continue
        total, resets, start, last = 0.0, 0, seq[0], seq[0]
        for value in seq[1:]:
            if value[1] != last[1]:
                total += last[0] - start[0]
                resets += 1
                start = value
            last = value
        total += last[0] - start[0]
        out[name] = {'percent': round(total * 100, 1), 'resets': resets, 'last': last}
    return out


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def stamp(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return 0


def iso(unix):
    return datetime.fromtimestamp(unix, timezone.utc).isoformat() if unix else None


def agent_role(tag):
    """An agent's job in the owner's words, from its tag in tools/lite.py."""
    if tag.startswith('director-accept'):
        return 'Приёмка сцен'
    if tag.startswith('director'):
        return 'Режиссёр'
    fix = ' · правки' if re.search(r'-(fix|accept)\d+$', tag) else ''
    if tag.startswith('builder-'):
        return 'Сборщик ' + re.sub(r'-(fix|accept)\d+$', '', tag[len('builder-'):]) + fix
    if tag.startswith('crab'):
        return 'Краб' + fix
    if tag.startswith('cover'):
        return 'Обложка'
    # owner 2026-11-15: the studio's graphics (tools/studio_graphics.py) — its three roles in the owner's words
    if tag.startswith('studio-storyboard'):
        return 'Критик раскадровки'
    if tag.startswith('studio-review'):
        return 'Проверяющий ролика'
    if tag == 'studio' or tag.startswith('studio-'):
        return 'Студия' + (' · правки' if tag.startswith('studio-fix') else ' · продолжение' if tag.startswith('studio-cont')
                           else ' · глава' if tag.startswith('studio-ch') else '')
    if tag == 'skill':   # owner 2026-11-23: tools/skill_broll.py — one agent draws the whole picture on the skill
        return 'Агент скила audio-to-broll'
    return {'scout': 'Разведчик материалов', 'sources': 'Поиск первоисточников'}.get(tag, tag)


def tail_lines(path, limit=400_000):
    with open(path, 'rb') as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - limit))
        data = handle.read()
    lines = data.decode('utf-8', errors='replace').splitlines()
    return lines[1:] if size > limit else lines


class OwnBrollStore:
    def __init__(self, root=None, wait_seconds=25.0):
        self.root = Path(root or os.environ.get('OWN_BROLL_ROOT', '/srv/video-factory/projects/own-broll-mode'))
        self.jobs = self.root / 'jobs'
        self.wait_seconds = wait_seconds
        self._catalog_requested = -1e9

    # ---------- orders ----------
    def folder(self, slug):
        if not SLUG.fullmatch(slug or ''):
            raise KeyError(slug)
        d = self.jobs / slug
        if not (d / 'job.json').is_file():
            raise KeyError(slug)
        return d

    @staticmethod
    def unit(slug):
        return 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]

    def running(self, slug):
        try:
            return subprocess.run(['systemctl', 'is-active', '--quiet', self.unit(slug)], timeout=3).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def dispatcher(self):
        if os.environ.get('VF_LOCAL_MODE') == '1':
            return True
        try:
            return subprocess.run(['systemctl', 'is-active', '--quiet', 'own-broll-dispatch.path'], timeout=3).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def trashed(self):
        """Slugs in the trash (root-owned markers written by the dispatcher)."""
        return {p.stem for p in (self.root / 'trash').glob('*.json') if SLUG.fullmatch(p.stem)}

    def presenters(self, wait=True):
        """Order-form catalogs: the owner's HeyGen looks (refreshed by the dispatcher through the direct MCP
        route, at most every 5 minutes) and ElevenLabs voices published by the Windows bridge. No Codex."""
        from controlroom.presenter_selection import DEFAULT_AVATAR, DEFAULT_VOICE
        from controlroom.presenters import voices
        path = self.root / 'catalog' / 'avatars.json'
        avatars = read_json(path) or {}
        fresh = time.time() - (avatars.get('checked_unix') or 0) < 300
        if wait and not fresh and time.monotonic() - self._catalog_requested > 60:
            self._catalog_requested = time.monotonic()
            self.submit(str(uuid.uuid4()), 'avatars', {})
            avatars = read_json(path) or avatars
        default_look = next((a for a in avatars.get('items', []) if a.get('id') == DEFAULT_AVATAR), None)
        # Owner 2026-10-14 «зачем нам столько лишних голосов»: the form lists our presenters' voices (presenters.json,
        # a look brings its voice) and the accepted one, not the whole ElevenLabs library (premade + added from it)
        try:
            ours = json.loads(OWN_PRESENTERS.read_text(encoding='utf-8'))
            cards, names = ours.get('presenters') or {}, ours.get('voice_names') or {}
        except (OSError, ValueError, AttributeError):
            cards, names = {}, {}
        look_voices = {k: c['voice_id'] for k, c in cards.items() if isinstance(c, dict) and isinstance(c.get('voice_id'), str)}
        catalog = voices()
        # owner 2026-10-14: «голос героини и голос бурята» — presenters.json voice_names label them
        catalog['items'] = [dict(v, name=str(names.get(v['id']) or v['name'])[:200]) for v in catalog['items']
                            if v['id'] == DEFAULT_VOICE or v['id'] in look_voices.values() or v['id'] in names]
        return {'avatars': {'status': avatars.get('status', 'unavailable'), 'observed_at': avatars.get('observed_at'),
                            'items': [a for a in avatars.get('items', []) if isinstance(a, dict) and SLUG_ID.fullmatch(str(a.get('id', '')))],
                            'message': avatars.get('message', '')},
                'voices': catalog, 'look_voices': look_voices,
                'default': {'look_id': DEFAULT_AVATAR, 'look_name': (default_look or {}).get('name', 'бурят 2'),
                            'voice_id': DEFAULT_VOICE, 'voice_name': 'Принятый голос'}}

    def queue(self):
        """Slug → place in the launcher's queue (root-owned entries; same order as launcher.waiting)."""
        rows = []
        for path in (self.root / 'queue').glob('*.json'):
            entry = read_json(path)
            if isinstance(entry, dict) and SLUG.fullmatch(path.stem) and entry.get('slug') == path.stem:
                rows.append((entry.get('kind') != 'resume', str(entry.get('queued_at', '')), path.stem))
        return {slug: place for place, (_, _, slug) in enumerate(sorted(rows), 1)}

    def agent_log(self, d, messages=6):
        runs = sorted((d / 'agent').glob('run-*.jsonl'))
        if not runs:
            return None, []
        result, texts = None, []
        for line in tail_lines(runs[-1]):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            kind, item = event.get('type'), event.get('item') if isinstance(event.get('item'), dict) else {}
            if kind == 'result':  # Claude Code
                result = {k: event.get(k) for k in ('subtype', 'is_error', 'num_turns', 'duration_ms')}
                result['text'] = str(event.get('result') or '')[:4000]
            elif kind == 'assistant':
                for block in event.get('message', {}).get('content', []):
                    if block.get('type') == 'text' and block.get('text', '').strip():
                        texts.append(block['text'].strip()[:2000])
            elif kind == 'item.completed' and item.get('type') == 'agent_message' and str(item.get('text', '')).strip():
                texts.append(str(item['text']).strip()[:2000])  # Codex
            elif kind == 'turn.completed':
                result = {'subtype': 'success', 'is_error': False, 'num_turns': None, 'duration_ms': None,
                          'text': texts[-1][:4000] if texts else ''}
            elif kind in ('turn.failed', 'error'):
                message = (event.get('error') or {}).get('message') if kind == 'turn.failed' else event.get('message')
                result = {'subtype': 'error', 'is_error': True, 'num_turns': None, 'duration_ms': None,
                          'text': str(message or '')[:4000]}
        return result, texts[-messages:]

    @staticmethod
    def engine(d):
        """Who ran the order: 'gpt' once the GPT producer started a thread, else 'claude' (or the job's record)."""
        if (d / 'agent' / 'codex-thread.json').is_file() or any((d / 'agent').glob('usage-*.json')):
            return 'gpt'
        return (read_json(d / 'job.json', {}) or {}).get('engine') or 'claude'

    def order_agent(self, d):
        """Name of the producer that ran (or will run) the order."""
        if self.engine(d) == 'gpt':
            model = (read_json(d / 'agent' / 'codex-thread.json', {}) or {}).get('model') or \
                (read_json(d / 'job.json', {}) or {}).get('model')
            return AGENT_NAMES.get(model, model or 'GPT')
        return 'Opus 5.5'

    @staticmethod
    def decision(d, role):
        return (read_json(d / 'reviews' / f'{role}.json', {}) or {}).get('decision')

    @staticmethod
    def studio_phase(d):
        """Phase of the studio's graphics: storyboard, storyboard-review, video, chapters, check, done; None before it."""
        if (d / 'broll' / 'studio-done.json').is_file():
            return 'done'
        return (read_json(d / 'broll' / 'studio-state.json', {}) or {}).get('phase')

    def milestones(self, d):
        render = read_json(d / 'broll' / 'render.json', {}) or {}
        qa = read_json(d / 'qa' / 'summary.json', {}) or {}
        board = d / 'review' / 'storyboard'
        job = read_json(d / 'job.json', {}) or {}
        if job.get('pipeline') == 'lite' and job.get('studio_graphics'):
            # owner 2026-11-15 («а зачем нам в этом режиме эти пункты»): the studio's graphics has no director, avatar,
            # builders or montage — its steps follow the studio's phases
            phase, delivered = self.studio_phase(d), (d / 'delivery' / 'final.mp4').is_file()
            steps = [
                ('source', 'Исходник и расшифровка', (d / 'source' / 'transcript.txt').is_file()),
                ('script', 'Сценарист: текст', (d / 'script' / 'narration.txt').is_file()),
                ('script-review', 'Проверка сценария', self.decision(d, 'script') == 'PASS'),
                ('voice', 'Голос', (d / 'voice' / 'narration.mp3').is_file()),
                ('materials', 'Материалы: логотипы, страницы, вставки', (d / 'script' / 'assets.md').is_file()),
                ('storyboard', 'Студия: раскадровка', delivered or phase in ('storyboard-review', 'video', 'chapters', 'check', 'done')),
                ('storyboard-review', 'Критик раскадровки', delivered or phase in ('video', 'chapters', 'check', 'done')),
                ('graphics', 'Студия: сцены и рендер', delivered or phase in ('check', 'done')),
                ('check', 'Проверки и проверяющий ролика', delivered or phase == 'done'),
                ('delivery', 'Выдача', delivered),
            ]
            return [{'key': k, 'title': t, 'done': bool(v)} for k, t, v in steps]
        if job.get('pipeline') == 'lite' and job.get('broll_skill'):
            # owner 2026-11-23 («настрой нормально путь»): an order on the skill audio-to-broll (tools/skill_broll.py) has no
            # director's scene briefs, builders or acceptance — one agent draws the whole picture, the factory adds the ending,
            # sounds and assembly. With skill_heroine (tools/skill_heroine.py) there is no presenter either: the chapters are
            # marked by code, the heroine stands at the side, the ending is the studio's
            heroine = bool(job.get('skill_heroine'))
            steps = [
                ('source', 'Исходник и расшифровка', (d / 'source' / 'transcript.txt').is_file()),
                ('script', 'Сценарист: текст', (d / 'script' / 'narration.txt').is_file()),
                ('script-review', 'Проверка сценария', self.decision(d, 'script') == 'PASS'),
                ('voice', 'Голос', (d / 'voice' / 'narration.mp3').is_file()),
                ('materials', 'Материалы: логотипы, страницы, вставки', (d / 'script' / 'assets.md').is_file()),
                ('plan', 'Главы по голосу, без ведущей' if heroine else 'Режиссёр: места ведущей',
                 (d / 'broll' / 'lite-foundation.json').is_file()),
                *([] if heroine else [('avatar', 'Аватар', (d / 'avatar' / 'avatar-original.mp4').is_file())]),
                ('graphics', 'Агент скила: графика, краб, героиня сбоку' if heroine else 'Агент скила: графика и краб',
                 (d / 'broll' / 'skill-done.json').is_file()),
                ('broll', 'Концовка «Студии» и склейка' if heroine else 'Концовка и склейка',
                 render.get('source') == 'skill audio-to-broll' and bool(render.get('voice_bound'))),
                ('assemble', 'Сборка: звуки, титры, музыка' if heroine else 'Сборка: аватар, титры, музыка',
                 (d / 'final' / 'assemble.json').is_file()),
                ('render', 'Рендер', (d / 'final' / 'candidate.mp4').is_file()),
                ('qa', 'Проверка файла', qa.get('media_gate') == 'PASS' and qa.get('audio_gate') == 'PASS'),
                ('delivery', 'Выдача', (d / 'delivery' / 'final.mp4').is_file()),
            ]
            return [{'key': k, 'title': t, 'done': bool(v)} for k, t, v in steps]
        if job.get('pipeline') == 'lite':  # light mode (owner 2026-10-09): scene library, no lead agent
            act = job.get('scene_style') == 'act'
            built = (d / 'broll' / 'lite-build.json').is_file()
            review = d / 'review'
            steps = [
                ('source', 'Исходник и расшифровка', (d / 'source' / 'transcript.txt').is_file()),
                ('script', 'Сценарист: текст', (d / 'script' / 'narration.txt').is_file()),
                ('script-review', 'Проверка сценария', self.decision(d, 'script') == 'PASS'),
                ('voice', 'Голос', (d / 'voice' / 'narration.mp3').is_file()),
                ('materials', 'Материалы: логотипы, страницы, вставки', (d / 'script' / 'assets.md').is_file()),
                ('plan', ('Режиссёр в чате: ТЗ сцен' if job.get('director_chat') else 'Режиссёр: ТЗ сцен') if act
                 else 'Режиссёр: сцены из библиотеки', (d / 'script' / 'lite-plan.json').is_file()),
                # the avatar is paid per presenter block, so it starts only once the director's montage is known
                ('avatar', 'Аватар', (d / 'avatar' / 'avatar-original.mp4').is_file()),
                *([('graphics', 'Сборщики: сцены и краб',
                    built or (review / 'accept' / 'brief-1.json').is_file() or any(review.glob('accept-*.json'))),
                   ('accept', 'Приёмка сцен', built)] if act else
                  [('graphics', 'Графика по главам и краб', built)]),
                ('broll', 'B-roll по голосу', bool(render.get('voice_bound'))),
                ('assemble', 'Сборка: аватар, титры, музыка', (d / 'final' / 'assemble.json').is_file()),
                ('render', 'Рендер', (d / 'final' / 'candidate.mp4').is_file()),
                ('qa', 'Проверка файла', qa.get('media_gate') == 'PASS' and qa.get('audio_gate') == 'PASS'),
                ('delivery', 'Выдача', (d / 'delivery' / 'final.mp4').is_file()),
            ]
            return [{'key': k, 'title': t, 'done': bool(v)} for k, t, v in steps]
        # Orders from 2026-10-07: a separate scriptwriter agent, its text checked by the critic's role `script`.
        scriptwriter = bool((read_json(d / 'job.json', {}) or {}).get('script_agent'))
        steps = [
            ('source', 'Исходник и расшифровка', (d / 'source' / 'transcript.txt').is_file()),
            ('script', 'Сценарист: текст и проверка имён' if scriptwriter else 'Сценарий и проверка имён',
             (d / 'script' / 'narration.txt').is_file()),
            *([('script-review', 'Проверка сценария', self.decision(d, 'script') == 'PASS')] if scriptwriter else []),
            ('storyboard', 'Раскадровка B-roll', board.is_dir() and any(board.iterdir())),
            ('prevoice', 'Проверка до голоса', self.decision(d, 'prevoice') == 'PASS'),
            ('voice', 'Голос', (d / 'voice' / 'narration.mp3').is_file()),
            ('avatar', 'Аватар', (d / 'avatar' / 'avatar-original.mp4').is_file()),
            ('broll', 'B-roll по голосу', bool(render.get('voice_bound'))),
            ('assemble', 'Сборка: аватар, титры, звуки', (d / 'final' / 'assemble.json').is_file()),
            ('render', 'Рендер', (d / 'final' / 'candidate.mp4').is_file()),
            ('qa', 'Проверка файла', qa.get('media_gate') == 'PASS' and qa.get('audio_gate') == 'PASS'),
            ('critics', 'Два независимых критика', self.decision(d, 'content') == 'PASS' and self.decision(d, 'visual') == 'PASS'),
            ('delivery', 'Выдача', (d / 'delivery' / 'final.mp4').is_file()),
        ]
        return [{'key': k, 'title': t, 'done': bool(v)} for k, t, v in steps]

    @staticmethod
    def events(d):
        try:
            lines = tail_lines(d / 'log.jsonl')
        except OSError:
            return []
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def started(self, slug):
        """Unix time the order's service started: an agent log older than that belongs to a process that is gone."""
        try:
            out = subprocess.run(['systemctl', 'show', '-p', 'ActiveEnterTimestampMonotonic', '--value', self.unit(slug)],
                                 capture_output=True, text=True, timeout=3).stdout
            return time.time() - time.monotonic() + int(out.strip()) / 1e6
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return 0

    @staticmethod
    def agent_model(path, job):
        try:
            with open(path, 'rb') as handle:
                head = handle.read(4000).decode('utf-8', errors='replace')
        except OSError:
            head = ''
        if 'runtime_account' in head or '"subtype":"init"' in head:  # Claude Code's stream; Codex names no model here
            return 'Opus 5.5' if 'opus' in head.lower() else 'Claude'
        return AGENT_NAMES.get(job.get('model'), job.get('model') or 'GPT')

    def agents_now(self, d, job, events, started):
        """Agents at work: lite.py logs an agent only when it ends, so a log written since then is one still going."""
        ended = {(e.get('tag'), e.get('attempt')): stamp(e.get('at')) for e in events if e.get('stage') == 'agent'}
        rows = []
        for path in (d / 'agent' / 'lite').glob('*.jsonl'):
            match = AGENT_LOG.fullmatch(path.stem)
            if not match:
                continue
            try:
                moved = path.stat().st_mtime
            except OSError:
                continue
            if moved < started or moved <= ended.get((match[1], int(match[2])), 0) + 5:
                continue
            rows.append({'tag': match[1], 'name': agent_role(match[1]), 'model': self.agent_model(path, job),
                         'moved_at': iso(moved)})
        return sorted(rows, key=lambda r: r['name'])

    @staticmethod
    def last_move(d):
        """Newest write among the order's working files; only its top levels, this runs on every poll."""
        paths = [d / 'log.jsonl']
        for name in ('agent', 'agent/lite', 'avatar', 'broll', 'final', 'logs', 'voice'):
            try:
                paths.extend((d / name).iterdir())
            except OSError:
                pass
        newest = 0
        for path in paths:
            try:
                newest = max(newest, path.stat().st_mtime)
            except OSError:
                pass
        return newest

    @staticmethod
    def fresh(d, job):
        """Probe copies (act-test-…) have a job.json and no run: they must not read as «Запускается» forever."""
        try:
            made = max(stamp(job.get('created_at')), (d / 'job.json').stat().st_mtime)
        except OSError:
            return False
        return (time.time() - made) / 60 < START_MINUTES

    @staticmethod
    def chat_wait(d, events):
        """What the order waits for from the director's chat: {'step', 'since', 'round'} or None (tools/lite.py never logs
        the end of an acceptance wait, the verdict file is its end)."""
        wait = None
        for e in events:
            stage = e.get('stage')
            if stage == 'chat-director' and e.get('state') == 'waiting':
                wait = {'step': 'plan', 'since': e.get('at')}
            elif stage == 'chat-accept' and e.get('state') == 'waiting':
                wait = {'step': 'accept', 'since': e.get('at'), 'round': e.get('round')}
            elif stage in ('plan-done', 'failed') or (stage == 'chat-accept' and e.get('state') == 'timeout'):
                wait = None
        if wait and wait['step'] == 'accept' and (d / 'review' / 'accept' / f'verdict-{wait["round"]}.json').is_file():
            return None
        return wait

    @staticmethod
    def live_step(stage, wait, steps):
        """Key of the step the main line is on."""
        missing = [s['key'] for s in steps if not s['done']]
        if wait:
            return wait['step']
        if stage == 'script':
            return 'script' if 'script' in missing else 'script-review'
        if stage in ('gift-wait', 'voice', 'materials', 'plan'):
            return 'voice' if stage == 'gift-wait' else stage
        if stage == 'foundation' and any(s['key'] == 'plan' and not s['done'] for s in steps):
            return 'plan'   # 2026-11-23: on the skill the plan's step lasts until broll/lite-foundation.json
        if stage in ('foundation', 'graphics'):
            return 'accept' if 'graphics' not in missing and 'accept' in missing else 'graphics'
        if stage == 'finish':
            return next((k for k in missing if k in FINISH_TEXT), 'delivery')
        return missing[0] if missing else steps[-1]['key']

    def live(self, d, job, state, limit, provider, exit_info, steps):
        """What a light order is doing right now, for «Сейчас» and the steps; None while there is nothing to tell."""
        if job.get('pipeline') != 'lite' or state not in ('running', 'waiting_limit', 'question', 'failed', 'stopped'):
            return None
        events = self.events(d)
        stage, since = None, job.get('created_at')
        for e in events:
            if e.get('stage') == 'stage' and e.get('name') not in SIDE_STAGES:
                stage, since = e.get('name'), e.get('at')
        wait = self.chat_wait(d, events) if state == 'running' else None
        key = self.live_step(stage, wait, steps)
        studio = bool(job.get('studio_graphics'))
        if studio and stage in ('graphics', 'finish'):
            key = 'delivery' if stage == 'finish' else STUDIO_STEP.get(self.studio_phase(d), 'storyboard')
        step = next((s for s in steps if s['key'] == key), steps[0])
        moved = self.last_move(d)
        out = {'step': key, 'title': step['title'], 'since': since, 'moved_at': iso(moved), 'agents': [], 'background': []}
        if state != 'running':
            out['mode'] = 'waiting' if state in ('question', 'waiting_limit') else 'stopped'
            out['who'] = {'question': 'Ваш ответ', 'waiting_limit': f'Лимит {provider}'}.get(state, '')
            out['text'] = {'question': 'Агент задал вопрос и ждёт ответа.',
                           'waiting_limit': 'Лимит исчерпан, заказ продолжит сам.'}.get(state) or \
                str(exit_info.get('error') or 'Заказ остановлен и сам не продолжит.')[:1000]
            # 2026-11-26: the order repair (tools/order_repair.py) says what it does with a stopped order
            repair = read_json(d / 'repair' / 'status.json', {}) or {}
            if (state in ('failed', 'stopped') and isinstance(repair, dict) and repair.get('text')
                    and str(repair.get('at') or '') >= str(exit_info.get('finished') or '')):
                out['who'], out['text'] = 'Починщик', str(repair['text'])[:1000]
            if state == 'waiting_limit' and limit.get('resume_after'):
                out['until'] = limit['resume_after']
        elif wait:
            out.update(mode='waiting', who='Режиссёр · чат Claude', since=wait['since'])
            if key == 'plan':
                report = read_json(d / 'script' / 'lite-plan.errors.json', {}) or {}
                problems = report.get('errors') or []
                out['title'] = 'Ждёт ТЗ от режиссёра'
                out['text'] = f'Чат прислал план, проверка нашла замечаний: {len(problems)}. Заказ ждёт исправленный план.' \
                    if problems else 'Заказ стоит: пакет для режиссёра готов, а плана из чата ещё нет. ' \
                    'Пока чат режиссёра не запущен, заказ сам не продвинется.'
            else:
                out['title'] = f'Ждёт приёмку сцен, круг {wait["round"]}'
                out['text'] = 'Заказ стоит: кадры сцен готовы, чат режиссёра должен их принять. ' \
                    'Через 4 часа без ответа заказ пойдёт дальше сам.'
        else:
            agents = self.agents_now(d, job, events, self.started(d.name))
            model = AGENT_NAMES.get(job.get('model'), job.get('model') or 'GPT')
            if key == 'script':
                agents.insert(0, {'tag': 'script', 'name': 'Сценарист', 'model': model, 'moved_at': None})
            elif key == 'script-review':
                agents.insert(0, {'tag': 'script', 'name': 'Проверка сценария', 'model': model, 'moved_at': None})
            on_line = [a for a in agents if a['tag'] != 'sources']
            out['agents'] = agents
            if key == 'graphics' and len(on_line) > 1:
                models = ' и '.join(sorted({a['model'] for a in on_line}))
                out['who'] = f'Сборщики · {models} · работают: {len(on_line)}'
            elif on_line:
                out['who'] = f'{on_line[0]["name"]} · {on_line[0]["model"]}'
            elif key == 'voice':
                out['who'] = 'ElevenLabs через голосовой мост'
            else:
                out['who'] = 'Конвейер, без агента'
            out['text'] = 'Ждёт слово подарка: оно нужно до озвучки.' if stage == 'gift-wait' else \
                {**FINISH_TEXT, **(HEROINE_FINISH_TEXT if job.get('skill_heroine') else
                                   SKILL_FINISH_TEXT if job.get('broll_skill') else {})}.get(key, '') if stage == 'finish' else ''
            seen = {e.get('stage') for e in events}
            if any(e.get('name') == 'gift' for e in events if e.get('stage') == 'stage') and not seen & {'gift-done', 'gift-failed'}:
                out['background'].append('Агент подарка')
            if stage in ('graphics', 'finish') and not studio and not job.get('skill_heroine'):   # 2026-11-23: no presenter
                if not (d / 'avatar' / 'avatar-original.mp4').is_file():
                    out['background'].append('Аватар: HeyGen делает блоки ведущей')
                elif 'avatar-smooth' not in seen:
                    out['background'].append('Плавная копия ведущей')
            quiet = (time.time() - moved) / 60
            out['mode'] = 'stalled' if quiet >= STALL_MINUTES else 'working'
            if out['mode'] == 'stalled':
                out['text'] = f'Процесс запущен, но движения нет уже {round(quiet)} мин. Похоже, завис.'
        marks = {'working': 'active', 'waiting': 'waiting', 'stalled': 'stalled', 'stopped': 'stopped'}
        for s in steps:
            s['status'] = 'done' if s['done'] else 'todo'
            if s['key'] == key:
                s['status'], s['note'] = marks[out['mode']], out['who'] or out['text'][:120]
            elif s['key'] == 'avatar' and any(b.startswith('Аватар') for b in out['background']):
                s['status'], s['note'] = 'active', 'в фоне, HeyGen'
        return out

    def versions(self, d, slug):
        items = []
        original = d / 'delivery'
        candidates = [(None, 'Оригинал', original)] + [
            (p.name, 'Редакция ' + p.name, p) for p in sorted((original / 'editions').glob('*')) if EDITION.fullmatch(p.name)]
        for edition, title, folder in candidates:
            if not (folder / 'final.mp4').is_file():
                continue
            review = read_json(folder / 'review.json', {}) or {}
            query = f'?edition={edition}' if edition else ''
            items.append({'edition': edition, 'title': title, 'sha256': review.get('video_sha256'),
                          'delivered_at': review.get('delivered_at'), 'bytes': (folder / 'final.mp4').stat().st_size,
                          'url': f'/api/own-broll/orders/{slug}/video{query}',
                          'download_url': f'/api/own-broll/orders/{slug}/video{query}{"&" if query else "?"}download=true'})
            # The faster copy (owner's tempo, 2026-10-05) follows its version, so the player opens it by default.
            fast = review.get('speed') or {}
            if SPEED_FILE.fullmatch(fast.get('file') or '') and (folder / fast['file']).is_file():
                fast_query = (query + '&' if query else '?') + 'fast=true'
                items.append({'edition': edition, 'speed': fast.get('factor'), 'title': f'{title} · ×{fast.get("factor")}',
                              'sha256': fast.get('sha256'), 'delivered_at': review.get('delivered_at'),
                              'bytes': (folder / fast['file']).stat().st_size,
                              'url': f'/api/own-broll/orders/{slug}/video{fast_query}',
                              'download_url': f'/api/own-broll/orders/{slug}/video{fast_query}&download=true'})
        # The cover of tools/video_cover.py (owner 2026-10-15) belongs to the original delivery; ?v= follows the file.
        cover = original / 'cover.jpg'
        if cover.is_file():
            for item in items:
                if not item.get('edition'):
                    item['cover_url'] = f'/api/own-broll/orders/{slug}/cover?v={cover.stat().st_mtime_ns:x}'
        return items

    @staticmethod
    def thumb_source(d, versions):
        """(video, kind, cache key) of a card's frame: the newest delivered version, else the donor; None — no video yet."""
        delivered = [v for v in versions if not v.get('speed')]
        if delivered:
            edition = delivered[-1]['edition']
            path, kind, sha = (d / 'delivery' / 'editions' / edition if edition else d / 'delivery') / 'final.mp4', 'final', \
                delivered[-1].get('sha256') or ''
        else:
            path, kind, sha = d / 'source' / 'donor.mp4', 'donor', ''
        try:
            st = path.stat()
        except OSError:
            return None
        return path, kind, f'{kind}-' + (sha[:16] or f'{st.st_size:x}-{st.st_mtime_ns:x}')

    def thumb(self, slug):
        """JPEG of the card's frame, made once per video by ffmpeg into THUMBS/<slug>/<key>.jpg."""
        d = self.folder(slug)
        source = self.thumb_source(d, self.versions(d, slug))
        if not source:
            raise KeyError(slug)
        path, kind, key = source
        out = THUMBS / slug / f'{key}.jpg'
        if out.is_file():
            return out, key
        # Our finals are 9:16 with the B-roll card on top → keep the top 4:5; a donor of any shape → its centre.
        crop = 'crop=iw:min(ih\\,trunc(iw*5/4)):0:0' if kind == 'final' else 'crop=min(iw\\,trunc(ih*4/5)):min(ih\\,trunc(iw*5/4))'
        with _thumb_slots:
            if out.is_file():
                return out, key
            out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = out.with_name(f'.{key}.{threading.get_ident()}.part')
            for at in (THUMB_AT, 0):  # a video shorter than THUMB_AT → its first frame
                try:
                    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-threads', '1', '-filter_threads', '1',
                                    '-ss', str(at), '-i', str(path), '-frames:v', '1', '-vf', f'{crop},scale=432:-2',
                                    '-c:v', 'mjpeg', '-q:v', '4', '-f', 'image2', '-update', '1', str(tmp)],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                except (OSError, subprocess.TimeoutExpired):
                    break
                if tmp.is_file() and tmp.stat().st_size:
                    os.replace(tmp, out)
                    for old in out.parent.glob('*.jpg'):  # frames of replaced versions
                        if old != out:
                            old.unlink(missing_ok=True)
                    return out, key
            tmp.unlink(missing_ok=True)
        raise KeyError(slug)

    def consumption(self, d):
        """Approximate Claude subscription use of one order, like the Codex meter: window readings
        that Claude Code itself reports during the agent's runs (critics run inside them)."""
        runs = sorted((d / 'agent').glob('run-*.jsonl'))
        windows, sessions = {}, {}
        minutes = turns = measured = resets = 0
        for path in runs:
            scan = scan_stream(path)
            if not scan:
                continue
            deltas = window_deltas(scan['readings'])
            measured += bool(deltas)
            for name, value in deltas.items():
                total = windows.setdefault(name, {'percent': 0.0, 'resets': 0})
                total['percent'] = round(total['percent'] + value['percent'], 1)
                total['resets'] += value['resets']
                resets += value['resets']
            for result in scan['results']:
                minutes += result['ms'] / 60000
                turns += result['turns']
                if result['session']:
                    sessions[result['session']] = max(sessions.get(result['session'], 0), result['cost'])
        critics, critic_cost = 0, 0.0
        for path in sorted((d / 'logs').glob('critic-*.json*')):
            if path.suffix == '.jsonl':
                scan = scan_stream(path)
                cost = max((r['cost'] for r in scan['results']), default=0) if scan else 0
            else:
                cost = (read_json(path, {}) or {}).get('total_cost_usd') or 0
            critics += 1
            critic_cost += cost
        # GPT runs (Codex): ChatGPT limit readings before and after every run, written by run_gpt.py.
        claude_runs = len(runs) - len({p.name.split('-')[1] for p in (d / 'agent').glob('usage-*.json')})
        gpt_windows, tokens, gpt_runs, gpt_measured = {}, {'input': 0, 'cached_input': 0, 'output': 0}, 0, 0
        for path in sorted((d / 'agent').glob('usage-*.json')):
            usage = read_json(path, {}) or {}
            gpt_runs += 1
            minutes += (usage.get('seconds') or 0) / 60
            turns += usage.get('tool_calls') or 0
            for name in tokens:
                tokens[name] += ((usage.get('tokens') or {}).get(name) or 0)
            deltas = gpt_deltas(usage.get('before'), usage.get('after'))
            gpt_measured += bool(deltas)
            for key, value in deltas.items():
                total = gpt_windows.setdefault(key, {'title': value['title'], 'percent': 0.0, 'resets': 0})
                total['percent'] = round(total['percent'] + value['percent'], 1)
                total['resets'] += value['resets']
                resets += value['resets']
        claude_measured = measured and claude_runs > 0
        measured += gpt_measured
        status = 'unmeasured' if not measured else 'partial' if measured < max(claude_runs, 0) + gpt_runs or resets else 'measured'
        provider = 'ChatGPT' if gpt_runs and not claude_measured else 'Claude + ChatGPT' if gpt_runs else 'Claude'
        rows = [{'id': k, 'title': WINDOWS[k] + (' · Claude' if gpt_runs else ''), 'percent': v['percent'], 'resets': v['resets']}
                for k, v in windows.items()]
        rows += [{'id': k, 'title': v['title'] + (' · ChatGPT' if windows else ''), 'percent': v['percent'], 'resets': v['resets']}
                 for k, v in gpt_windows.items()]
        note = ('Оценка по показаниям лимита подписки во время работы агента (критики работают внутри неё). '
                'В окно попадает вся работа аккаунта, включая параллельные чаты и соседний заказ.')
        if sessions or critic_cost:
            note += ' Эквивалент API — оценка Claude Code, а не списание.'
        if resets:
            note += ' Был сброс окна лимита: часть расхода на границе не учтена.'
        return {'status': status, 'provider': provider, 'windows': rows,
                'agent_minutes': round(minutes), 'agent_turns': turns, 'critics': critics,
                'api_equivalent_usd': round(sum(sessions.values()) + critic_cost, 2) if (sessions or critic_cost) else None,
                'tokens': tokens if gpt_runs else None, 'note': note}

    def subscription(self):
        """Latest subscription reading of the mode: ChatGPT readings after GPT runs, or Claude Code's own."""
        latest, latest_key = None, None
        for path in self.jobs.glob('*/agent/run-*.jsonl') if self.jobs.is_dir() else []:
            scan = scan_stream(path)
            key = (scan['mtime'], path.name) if scan else None  # run-<UTC start> breaks equal mtimes
            if scan and scan['readings'] and (latest_key is None or key > latest_key):
                latest, latest_key = scan, key
        gpt, gpt_key = None, None
        for path in self.jobs.glob('*/agent/usage-*.json') if self.jobs.is_dir() else []:
            try:
                key = (path.stat().st_mtime, path.name)
            except OSError:
                continue
            if gpt_key is None or key > gpt_key:
                gpt, gpt_key = path, key
        if gpt and (latest_key is None or gpt_key[0] >= latest_key[0]):
            usage = read_json(gpt, {}) or {}
            buckets = usage.get('after') or usage.get('before') or []
            if buckets:
                observed = datetime.fromtimestamp(gpt_key[0], timezone.utc)
                return {'provider': 'ChatGPT', 'observed_at': observed.isoformat(timespec='seconds'),
                        'stale': (datetime.now(timezone.utc) - observed).total_seconds() > 900,
                        'windows': [{'id': gpt_window(b)[0], 'title': gpt_window(b)[1], 'percent': round(b['used_percent']),
                                     'resets_at': datetime.fromtimestamp(b['resets_at'], timezone.utc).isoformat(timespec='seconds')
                                     if b.get('resets_at') else None} for b in buckets]}
        if not latest:
            return None
        last = latest['readings'][-1]
        observed = datetime.fromtimestamp(latest['mtime'], timezone.utc)
        return {'provider': 'Claude', 'observed_at': observed.isoformat(timespec='seconds'),
                'stale': (datetime.now(timezone.utc) - observed).total_seconds() > 900,
                'windows': [{'id': k, 'title': WINDOWS[k], 'percent': round(v[0] * 100), 'resets_at':
                             datetime.fromtimestamp(v[1], timezone.utc).isoformat(timespec='seconds') if v[1] else None}
                            for k, v in last.items() if k in WINDOWS]}

    @staticmethod
    def busy_by_hand(d):
        """A rebuild started outside the launcher has no unit: it works while its log and stage files change."""
        now = datetime.now(timezone.utc).timestamp()
        paths = [d / 'log.jsonl', d / 'final' / 'cache', d / 'broll' / 'renders', *(d / 'logs').glob('*')]
        for path in paths:
            try:
                if now - path.stat().st_mtime < BUSY_SECONDS:
                    return True
            except OSError:
                pass
        return False

    def summary(self, d, deep=False, queue=None, trashed=None, mains=None, ratings=None):
        slug = d.name
        job = read_json(d / 'job.json', {}) or {}
        if job.get('local_format') == 'video':
            from controlroom.local_jobs import summary
            return summary(self, d, job, deep, trashed, mains, ratings)
        meta = read_json(d / 'source' / 'metadata.json', {}) or {}
        running = self.running(slug)
        place = (self.queue() if queue is None else queue).get(slug)
        in_trash = slug in (self.trashed() if trashed is None else trashed)
        profile = job.get('profile') or {}
        question = d / 'agent' / 'question.md'
        limit = read_json(d / 'agent' / 'limit-wait.json')
        exit_info = read_json(d / 'agent' / 'last-exit.json', {}) or {}
        result, texts = self.agent_log(d, 6 if deep else 1)
        steps = self.milestones(d)
        versions = self.versions(d, slug)
        by_hand = not running and not versions and not exit_info and self.busy_by_hand(d)
        if running and limit:
            state = 'waiting_limit'
        elif running or by_hand:
            state = 'running'
        elif place:
            state = 'queued'
        elif question.is_file():
            state = 'question'
        elif versions:
            state = 'completed'
        elif exit_info.get('exit') not in (None, 0) or (result or {}).get('is_error'):
            state = 'failed'
        elif result or exit_info:
            state = 'stopped'
        elif self.fresh(d, job):
            state = 'starting'
        else:
            state = 'not_started'
        current = next((s['title'] for s in steps if not s['done']), 'Готово')
        live = self.live(d, job, state, limit or {}, (limit or {}).get('provider') or
                         ('ChatGPT' if self.engine(d) == 'gpt' else 'Claude'), exit_info, steps)
        if state == 'not_started':
            current = 'Заказ не запускался'
        if live:
            current = live['title']
            if state == 'running' and live['mode'] == 'waiting':
                state = 'waiting_chat'
        if state == 'queued':  # owner 2026-11-12: why the launcher holds the video (no Claude account takes it now)
            hold = (read_json(self.root / 'queue' / f'{slug}.json', {}) or {}).get('account_wait')
            if isinstance(hold, dict) and isinstance(hold.get('reason'), str):
                current = hold['reason'][:300]
        created = job.get('created_at')
        try:
            elapsed = round((datetime.now(timezone.utc) - datetime.fromisoformat(created)).total_seconds() / 60)
        except (TypeError, ValueError):
            elapsed = None
        frame = self.thumb_source(d, versions)
        donor_title = (meta.get('source_metadata') or {}).get('title')
        # owner 2026-10-15: titles in Russian — our script's title once the scriptwriter has written it, the donor's before
        script = read_json(d / 'script' / 'script.json', {})
        own_title = script.get('title') if isinstance(script, dict) and isinstance(script.get('title'), str) else ''
        item = {'slug': slug, 'url': job.get('url'), 'video_id': job.get('video_id'),
                'title': own_title.strip() or donor_title or job.get('video_id') or slug, 'donor_title': donor_title,
                'author': (meta.get('source_metadata') or {}).get('uploader'),
                'engine': job.get('engine_profile') or 'gpt',  # owner 2026-10-19: GPT / Claude stronger / lighter
                'created_at': created, 'elapsed_minutes': elapsed, 'state': state, 'current': current, 'live': live,
                'queue_position': place if state == 'queued' else None, 'trashed': in_trash,
                'presenter': {'avatar': (profile.get('avatar') or {}).get('name') or 'бурят 2',
                              'voice': (profile.get('voice') or {}).get('name') or 'Принятый голос'},
                'progress': {'done': sum(s['done'] for s in steps), 'total': len(steps)},
                'question': question.read_text(encoding='utf-8')[:4000] if question.is_file() else None,
                'engine': self.engine(d), 'limit_resume_after': (limit or {}).get('resume_after'),
                'limit_provider': (limit or {}).get('provider') or ('ChatGPT' if self.engine(d) == 'gpt' else 'Claude'),
                'last_message': texts[-1] if texts else None, 'versions': sum(not v.get('speed') for v in versions),
                'consumption': self.consumption(d),
                # owner 2026-10-17: one card per donor — reruns and probes of an order share its video_id;
                # the list shows the main version (marked by the owner), else the newest delivered one
                'delivered_at': max((v.get('delivered_at') or '' for v in versions), default='') or None,
                'note': ' '.join(str(job.get('note_copy') or job.get('notes') or '').replace('\ufeff', '').split())[:240],
                'main': (self.mains() if mains is None else mains).get(job.get('video_id')) == slug,
                'rating': (self.ratings() if ratings is None else ratings).get(slug),
                # ?v= changes with the video: the list keeps a loaded frame only while its address is the same
                'thumb': {'url': f'/api/own-broll/orders/{slug}/thumb?v={frame[2]}', 'kind': frame[1]} if frame else None}
        if deep:
            paid = {}
            for name in ('voice', 'avatar'):
                takes = (read_json(d / 'paid' / f'{name}.json', {}) or {}).get('takes', [])
                paid[name] = {'takes': len(takes), 'succeeded': sum(t.get('state') == 'succeeded' for t in takes)}
            report = None
            for path in [d / 'delivery' / 'report.md', d / 'agent' / 'report.md']:
                if path.is_file():
                    report = path.read_text(encoding='utf-8')[:8000]
                    break
            item.update(steps=steps, versions=versions, messages=texts, result=result, paid=paid, report=report,
                        agent=self.order_agent(d),
                        notes=job.get('notes', ''), own_cta=job.get('own_cta', ''),
                        reviews={r: self.decision(d, r) for r in ('script', 'prevoice', 'content', 'visual')})
        return item

    def listing(self, trash=False):
        """Orders, or — with trash=True — the trash; the other view only counts."""
        items, queue, trashed, other = [], self.queue(), self.trashed(), 0
        mains, ratings = self.mains(), self.ratings()
        if self.jobs.is_dir():
            for path in self.jobs.glob('*/job.json'):
                slug = path.parent.name
                # owner 2026-11-17 «почему в панели не отображается что четыре ролика в работе»: a selftest order
                # stays hidden unless its folder has the marker panel-show (a trial that goes to the network)
                if not SLUG.fullmatch(slug) or (slug.startswith('selftest-') and not (path.parent / 'panel-show').exists()):
                    continue
                # lite.py's chapter copies <order>-b-<group> live in jobs/ only while the graphics are built — not orders
                if any((self.jobs / slug[:m.start()] / 'job.json').is_file() for m in CHAPTER_COPY.finditer(slug)):
                    continue
                if (slug in trashed) != trash:
                    other += 1
                    continue
                items.append(self.summary(path.parent, queue=queue, trashed=trashed, mains=mains, ratings=ratings))
        items.sort(key=lambda x: x.get('created_at') or '', reverse=True)
        # owner 2026-10-31: a version in work is the card of its donor, the delivered one comes back when it is done
        working = {}
        for x in reversed(items):
            if x.get('state') in ACTIVE_STATES and x.get('video_id'):
                working[x['video_id']] = x['slug']
        for x in items:
            if x.get('video_id') in working:
                x['main'] = x['slug'] == working[x['video_id']]
        return {'items': items, 'view': 'trash' if trash else 'orders', 'trash_count': len(items) if trash else other,
                'dispatcher': self.dispatcher(), 'subscription': self.subscription(), **self.agent()}

    def mains(self):
        """The owner's main version per donor: {video_id: slug} in panel/main.json (written by the studio)."""
        data = read_json(self.root / 'panel' / 'main.json', {})
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}

    def set_main(self, slug, on=True):
        video_id = (read_json(self.folder(slug) / 'job.json', {}) or {}).get('video_id')
        if not video_id:
            raise KeyError(slug)
        folder = self.root / 'panel'
        with MAIN_LOCK:
            data = self.mains()
            if on:
                data[video_id] = slug
            elif data.get(video_id) == slug:
                del data[video_id]
            temp = folder / 'main.json.tmp'
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(temp, folder / 'main.json')
        return {'ok': True, 'main': bool(on)}

    def ratings(self):
        """The owner's 1–10 marks of videos: {slug: score} in panel/ratings.json (written by the studio)."""
        data = read_json(self.root / 'panel' / 'ratings.json', {})
        return {k: v for k, v in data.items() if type(v) is int and 1 <= v <= 10} if isinstance(data, dict) else {}

    def set_rating(self, slug, score):
        self.folder(slug)
        folder = self.root / 'panel'
        with MAIN_LOCK:
            data = self.ratings()
            if score:
                data[slug] = int(score)
            else:
                data.pop(slug, None)
            temp = folder / 'ratings.json.tmp'
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(temp, folder / 'ratings.json')
        return {'ok': True, 'rating': data.get(slug)}

    def agent(self):
        """The mode's current producer from its engine.json (root-owned, world-readable)."""
        if os.environ.get('VF_LOCAL_MODE') == '1':
            from controlroom.local_jobs import capabilities
            return capabilities()
        settings = read_json(Path(os.environ.get('OWN_BROLL_CODE', '/opt/video-factory-own-broll')) / 'engine.json', {}) or {}
        producer = settings.get('producer') or {}
        if producer.get('engine') == 'gpt':
            return {'agent': AGENT_NAMES.get(producer.get('model'), producer.get('model') or 'GPT'), 'provider': 'ChatGPT'}
        return {'agent': 'Opus 5.5', 'provider': 'Claude'}

    def detail(self, slug):
        return self.summary(self.folder(slug), deep=True)

    def video(self, slug, edition=None, fast=False):
        d = self.folder(slug)
        if edition is not None and not EDITION.fullmatch(edition):
            raise KeyError(edition)
        folder = d / 'delivery' / 'editions' / edition if edition else d / 'delivery'
        review = read_json(folder / 'review.json', {}) or {}
        speed = review.get('speed') or {}
        if fast and not SPEED_FILE.fullmatch(speed.get('file') or ''):
            raise KeyError(slug)
        path = (folder / (speed['file'] if fast else 'final.mp4')).resolve()
        if not path.is_relative_to(d.resolve()) or not path.is_file():
            raise KeyError(slug)
        return path, (speed.get('sha256') if fast else review.get('video_sha256')) or ''

    def cover(self, slug):
        d = self.folder(slug)
        path = (d / 'delivery' / 'cover.jpg').resolve()
        if not path.is_relative_to(d.resolve()) or not path.is_file():
            raise KeyError(slug)
        return path

    # ---------- mailbox ----------
    def response(self, key):
        if not KEY.fullmatch(key or ''):
            raise KeyError(key)
        data = read_json(self.root / 'responses' / f'{key}.json')
        return data if data is not None else {'pending': True, 'request_key': key}

    def submit(self, key, op, payload):
        key = str(key)
        if not KEY.fullmatch(key):
            raise ValueError('Некорректный ключ заявки')
        payload = start_payload(op, payload)
        if os.environ.get('VF_LOCAL_MODE') == '1':
            from controlroom.local_jobs import submit
            return submit(self, key, op, payload, 'video')
        answered = read_json(self.root / 'responses' / f'{key}.json')
        if answered is not None:
            return answered
        new = self.root / 'inbox' / 'new' / f'{key}.json'
        if not new.exists():
            temp = self.root / 'inbox' / 'tmp' / f'{key}.json'
            temp.parent.mkdir(parents=True, exist_ok=True)
            new.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps({'op': op, 'request_key': key, **payload}, ensure_ascii=False), encoding='utf-8')
            os.chmod(temp, 0o640)
            os.replace(temp, new)
        deadline = time.monotonic() + self.wait_seconds
        while time.monotonic() < deadline:
            answered = read_json(self.root / 'responses' / f'{key}.json')
            if answered is not None:
                return answered
            time.sleep(0.5)
        return {'pending': True, 'request_key': key}
