"""Read-only projection of carousel-mode orders and the mailbox to its root dispatcher (test format, 2026-10-05).

Same pattern as own B-roll's store: the panel never starts processes itself. It drops a validated JSON request
into inbox/new and reads the dispatcher's answer from responses/. Orders, slides and MP4s are read from the
order folders (/srv/video-factory/projects/carousel-mode/jobs); nothing here writes outside inbox/.
"""
import json
from controlroom.network.store import start_payload
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path

ROOT = Path('/srv/video-factory/projects/carousel-mode')
ENGINE = Path('/opt/video-factory-carousel/engine.json')
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
KEY = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
FILES = re.compile(r'out/(?:slide-\d{2}\.(?:png|mp4)|all-slides\.jpg|preview-all\.mp4|caption\.md|gift\.md)'
                   r'|review/preview/(?:slide-\d{2}\.png|all\.jpg)|donor/(?:slide-\d{2}\.jpg|sheet(?:-\d{2})?\.jpg)'
                   r'|shots/[a-z0-9-]+-card\.jpg')  # donor/sheet-NN.jpg: a video donor's frames (2026-10-08)
MEDIA = {'.png': 'image/png', '.jpg': 'image/jpeg', '.mp4': 'video/mp4', '.md': 'text/markdown; charset=utf-8'}
PANEL_STATE = {'new': 'starting', 'producing': 'running', 'revising': 'running', 'preview-ok': 'running',
               'preview-errors': 'running', 'rendering': 'running', 'rendered': 'running', 'done': 'completed',
               'stuck': 'failed', 'render-failed': 'failed', 'limit': 'waiting_limit', 'stopped': 'stopped',
               'fetching': 'running', 'editing': 'running', 'planning': 'running', 'building': 'running',
               'checking': 'running', 'paused': 'stopped'}
MODEL_NAMES = {'gpt-6.1-sol': 'GPT-6.1 Sol', 'gpt-6-astra': 'GPT-6 Astra', 'gpt-6-sol': 'GPT-6 Sol', 'gpt-6-luna': 'GPT-6 Luna'}
SCORES = {'hook': 'Обложка', 'clarity': 'Понятность', 'concrete': 'Конкретика', 'voice': 'Язык',
          'donor_parity': 'Каркас донора', 'honesty': 'Честность', 'visual': 'Картинка'}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def read_text(path, limit=20_000):
    try:
        return Path(path).read_text(encoding='utf-8')[:limit]
    except OSError:
        return ''


STEPS = [
    ('Донор скачан', lambda d: (d / 'donor' / 'meta.json').is_file()),
    ('Разбор донора и проверка фактов', lambda d: (d / 'donor-map.md').is_file()),
    ('Текст и скриншоты', lambda d: (d / 'slides.json').is_file()),
    ('Раскладка проверена', lambda d: (read_json(d / 'review' / 'checks.json') or {}).get('ok') is True),
    ('Проверка другой моделью', lambda d: (d / 'review' / 'critic.json').is_file()),
    ('Слайды собраны', lambda d: (d / 'out' / 'all-slides.jpg').is_file()),
]
# the light mode (owner 2026-10-10): scriptwriter → editor → director → builders, no critic
STEPS_LITE = [
    ('Донор скачан', lambda d: (d / 'donor' / 'meta.json').is_file()),
    ('Текст (сценарист)', lambda d: (d / 'review' / 'lite-written.json').is_file()),
    ('Редактор', lambda d: (d / 'review' / 'lite-edited.json').is_file()),
    ('Материалы: логотипы, экраны, отрезки', lambda d: (d / 'materials' / 'assets.md').is_file()),
    ('План окон и краба', lambda d: (d / 'review' / 'lite-plan.json').is_file()),
    ('Окна и краб собраны', lambda d: any((d / 'inserts').glob('s*-crab.html'))),
    ('Слайды собраны', lambda d: (d / 'out' / 'all-slides.jpg').is_file()),
]


class _Pipe:
    """Write end of a streamed zip: zipfile sees an unseekable stream and writes data descriptors."""
    def __init__(self):
        self.chunks, self.size = [], 0

    def write(self, data):
        self.chunks.append(bytes(data))
        self.size += len(data)
        return len(data)

    def tell(self):
        return self.size

    def flush(self):
        pass

    def drain(self):
        out = b''.join(self.chunks)
        self.chunks.clear()
        return out


class CarouselStore:
    def __init__(self, root=ROOT, wait_seconds=25.0):
        self.root = Path(root)
        self.wait_seconds = wait_seconds

    def folder(self, slug):
        if not SLUG.fullmatch(slug or '') or not (self.root / 'jobs' / slug / 'job.json').is_file():
            raise KeyError(slug)
        return self.root / 'jobs' / slug

    @staticmethod
    def running(slug):
        try:
            out = subprocess.run(['systemctl', 'is-active', f'carousel-{slug}'], capture_output=True, text=True,
                                 timeout=5).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return False
        return out in ('active', 'activating')

    @staticmethod
    def dispatcher():
        if os.environ.get('VF_LOCAL_MODE') == '1':
            return True
        try:
            return subprocess.run(['systemctl', 'is-active', 'carousel-dispatch.path'], capture_output=True, text=True,
                                  timeout=5).stdout.strip() == 'active'
        except (OSError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def models():
        if os.environ.get('VF_LOCAL_MODE') == '1':
            return {'producer': 'По тексту или через API', 'critic': 'Локальная проверка'}
        e = read_json(ENGINE, {}) or {}
        name = lambda r: (lambda m: f'{MODEL_NAMES.get(m.get("model"), m.get("model"))} · {m.get("effort")}')(e.get(r) or {})
        if e.get('pipeline') == 'lite':  # light mode: no critic
            return {'producer': 'GPT-6.1 Sol · high (все агенты: сценарист, редактор, режиссёр, сборщики)',
                    'critic': 'нет — без проверяющих'}
        return {'producer': name('producer'), 'critic': name('critic')}

    def trashed(self):
        """Slugs in the trash (owner 2026-10-19; root-owned markers written by the dispatcher)."""
        return {p.stem for p in (self.root / 'trash').glob('*.json') if SLUG.fullmatch(p.stem)}

    def url(self, slug, rel, download=False):
        p = self.root / 'jobs' / slug / rel
        try:
            v = int(p.stat().st_mtime)
        except OSError:
            return None
        return f'/api/carousel/orders/{slug}/file?path={rel}&v={v}' + ('&download=1' if download else '')

    def summary(self, d, trashed=None):
        job = read_json(d / 'job.json', {}) or {}
        raw = job.get('state', 'new')
        state = PANEL_STATE.get(raw, 'running')
        if state in ('running', 'starting') and not self.running(d.name):
            fresh = time.time() - (d / 'job.json').stat().st_mtime < 120
            state = 'starting' if raw == 'new' and fresh else 'failed'
        steps = [{'title': t, 'done': bool(f(d))} for t, f in (STEPS_LITE if job.get('pipeline') == 'lite' else STEPS)]
        done = sum(s['done'] for s in steps)
        spec = read_json(d / 'slides.json', {}) or {}
        cover = next((s for s in spec.get('slides', []) if isinstance(s, dict) and s.get('type') == 'cover'), None)
        title = ' '.join(x.get('t', '') for x in (cover or {}).get('lines', []) if isinstance(x, dict)).strip()
        thumb = next((self.url(d.name, r) for r in ('out/slide-01.png', 'review/preview/slide-01.png', 'donor/slide-01.jpg',
                                                    'donor/sheet.jpg') if (d / r).is_file()), None)
        video = job.get('donor_kind') == 'video'  # owner 2026-10-08: a carousel from a video
        fallback = f'Карусель по ролику @{job.get("author", "")}' if video else f'Карусель по @{job.get("author", "")}'
        if job.get('local_format') == 'carousel':
            from controlroom.local_jobs import status
            state, current, steps = status(d, job)
            title = job['title']
            done = sum(s['done'] for s in steps)
        else:
            current = next((s['title'] for s in steps if not s['done']), 'Готово')
        return {'slug': d.name, 'state': state, 'raw_state': raw, 'title': title or fallback,
                'donor_kind': job.get('donor_kind') or 'carousel', 'duration': job.get('duration') if video else None,
                'author': job.get('author'), 'donor_url': job.get('donor_url'), 'donor_slides': job.get('donor_slides'),
                'likes': job.get('likes'), 'comments': job.get('comments'), 'created_at': job.get('created'),
                'note': job.get('note'), 'steps': steps, 'progress': {'done': done, 'total': len(steps)},
                'current': current, 'thumb': thumb,
                'slides': len(spec.get('slides', [])) or None,
                'trashed': d.name in (self.trashed() if trashed is None else trashed)}

    def listing(self, trash=False):
        """Orders, or — with trash=True — the trash; the other view only counts (as own B-roll's)."""
        jobs = sorted((p.parent for p in (self.root / 'jobs').glob('*/job.json')),
                      key=lambda d: (read_json(d / 'job.json', {}) or {}).get('created', ''), reverse=True)
        trashed, items, other = self.trashed(), [], 0
        for d in jobs:
            # .purging-<slug>: an order being deleted for good
            if d.name.startswith('selftest') or not SLUG.fullmatch(d.name):
                continue
            if (d.name in trashed) != trash:
                other += 1
                continue
            items.append(self.summary(d, trashed))
        from controlroom.local_jobs import enabled, capabilities
        return {'items': items, 'local': capabilities()['local'] if enabled() else None,
                'view': 'trash' if trash else 'orders', 'trash_count': len(items) if trash else other,
                'dispatcher': self.dispatcher(), 'models': self.models()}

    def messages(self, d, limit=4):
        path = d / 'agent' / 'run-producer.jsonl'
        if not path.is_file() and (d / 'agent' / 'lite').is_dir():  # light mode: the scriptwriter's and editor's notes
            for name in ('editor-1.jsonl', 'writer-1.jsonl'):
                if (d / 'agent' / 'lite' / name).is_file():
                    path = d / 'agent' / 'lite' / name
                    break
        try:
            with open(path, 'rb') as f:
                f.seek(max(0, path.stat().st_size - 600_000))
                data = f.read().decode('utf-8', errors='replace')
        except OSError:
            return []
        out = []
        for line in data.splitlines():
            if '"agent_message"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            item = e.get('item') or {}
            if e.get('type') == 'item.completed' and item.get('type') == 'agent_message' and item.get('text'):
                out.append(str(item['text'])[:3000])
        return out[-limit:]

    def detail(self, slug):
        d = self.folder(slug)
        o = self.summary(d)
        critic = read_json(d / 'review' / 'critic.json')
        if isinstance(critic, dict):
            critic = {'verdict': critic.get('verdict'), 'best': critic.get('best'), 'notes': critic.get('notes') or [],
                      'scores': [{'name': SCORES.get(k, k), 'value': v} for k, v in (critic.get('scores') or {}).items()]}
        checks = read_json(d / 'review' / 'checks.json') or {}
        n = len(list((d / 'donor').glob('slide-*.jpg')))
        sheets = sorted(p.name for p in (d / 'donor').glob('sheet-[0-9][0-9].jpg'))  # a video donor's frames
        out_slides = sorted((d / 'out').glob('slide-*.png'))
        slides = [{'n': i, 'png': self.url(slug, f'out/slide-{i:02d}.png'), 'mp4': self.url(slug, f'out/slide-{i:02d}.mp4'),
                   'png_download': self.url(slug, f'out/slide-{i:02d}.png', True),
                   'mp4_download': self.url(slug, f'out/slide-{i:02d}.mp4', True)}
                  for i in range(1, len(out_slides) + 1)]
        previews = [] if slides else [self.url(slug, p.relative_to(d).as_posix())
                                      for p in sorted((d / 'review' / 'preview').glob('slide-*.png'))]
        o.update(critic=critic, warnings=checks.get('warnings') or [], errors=checks.get('errors') or [],
                 caption=read_text(d / 'caption.md', 5000), gift=read_text(d / 'notes' / 'gift.md', 20000), report=read_text(d / 'report.md'),
                 donor_map=read_text(d / 'donor-map.md'), messages=self.messages(d), models=self.models(),
                 slides_out=slides, previews=previews, preview_video=self.url(slug, 'out/preview-all.mp4'),
                 donor=[self.url(slug, f'donor/slide-{i:02d}.jpg') for i in range(1, n + 1)]
                 + [self.url(slug, f'donor/{s}') for s in sheets],
                 zip=f'/api/carousel/orders/{slug}/zip' if slides else None,
                 running=self.running(slug))
        return o

    def file(self, slug, rel):
        if not FILES.fullmatch(rel or ''):
            raise KeyError(rel)
        path = self.folder(slug) / rel
        if not path.is_file():
            raise KeyError(rel)
        return path, MEDIA[path.suffix]

    def zip_stream(self, slug):
        out = self.folder(slug) / 'out'
        files = sorted(p for p in out.iterdir() if p.is_file() and not p.name.startswith('.'))
        pipe = _Pipe()
        with zipfile.ZipFile(pipe, 'w', zipfile.ZIP_DEFLATED) as z:
            for p in files:
                info = zipfile.ZipInfo(p.name, time.localtime(p.stat().st_mtime)[:6])
                info.compress_type = zipfile.ZIP_DEFLATED  # stored + data descriptor confuses some unzippers
                info._compresslevel = 1
                with z.open(info, 'w', force_zip64=True) as w, p.open('rb') as f:
                    while chunk := f.read(1 << 20):
                        w.write(chunk)
                        if pipe.size and pipe.chunks:
                            yield pipe.drain()
                yield pipe.drain()
        yield pipe.drain()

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
            return submit(self, key, op, payload, 'carousel')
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
