"""Manual orders on a single desktop. No root dispatcher, scheduler or account fallback."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import uuid

from . import local_script

STEPS = {
    'video': ['Сценарий', 'Озвучка', 'Сборка ролика', 'Проверка MP4', 'Выдача'],
    'carousel': ['Сценарий', 'Сборка слайдов', 'Выдача'],
}
ACTIVE = {'running', 'queued'}


class BusyError(ValueError):
    """Keep scheduled work pending when the local queue is at capacity."""


def enabled():
    return os.getenv('VF_LOCAL_MODE') == '1'


def capabilities():
    from .production_setup import options
    return {'agent': 'Локальная сборка', 'provider': 'local',
            'local': {**options(), 'writers': local_script.writers(),
                      'elevenlabs': local_script.configured('ELEVENLABS_API_KEY'),
                      'default_voice': os.getenv('ELEVENLABS_DEFAULT_VOICE_ID', '')
                      if local_script.configured('ELEVENLABS_DEFAULT_VOICE_ID') else ''}}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    t = path.with_name('.' + path.name + uuid.uuid4().hex)
    t.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    t.replace(path)


@contextmanager
def _lock(path):
    import fcntl
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _identity(pid):
    # A pid alone can point at an unrelated program after a reboot.
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] != 'Z':
            return [pid, fields[19], Path('/proc/sys/kernel/random/boot_id').read_text().strip()]
    except (OSError, IndexError):
        pass
    return None


def _active(folder):
    who = _read(folder / 'worker.json').get('id')
    return bool(who and _identity(who[0]) == who)


def _launch(folder):
    # No shell. Keep only the selected provider credentials in this job's environment.
    request = _read(folder / 'job.json')['request']
    env = {k: v for k, v in os.environ.items() if k in {
        'HOME','LANG','PATH','LD_LIBRARY_PATH','ESPEAK_DATA_PATH','PYTHONPATH','VIRTUAL_ENV',
        'PYTHONUTF8','PYTHONDONTWRITEBYTECODE','SSL_CERT_FILE','REQUESTS_CA_BUNDLE','TZ',
        'VF_STUDIO_ROOT','VF_CHROMIUM_EXECUTABLE','PLAYWRIGHT_BROWSERS_PATH','VF_WHISPER_MODEL',
        'VF_MODEL_ROOT','VF_STUDIOS','XDG_CACHE_HOME','TMPDIR'}}
    provider = request.get('writer', 'manual').upper()
    if provider.lower() in local_script.WRITERS:
        for suffix in ('_API_KEY', '_MODEL'):
            env[provider + suffix] = os.environ.get(provider + suffix, '')
    if request.get('voice_id'):
        env['ELEVENLABS_API_KEY'] = os.environ.get('ELEVENLABS_API_KEY', '')
    _save(folder / 'status.json', {'state': 'queued', 'current': 'В очереди'})
    p = subprocess.Popen([sys.executable, '-m', 'controlroom.local_jobs', str(folder.resolve())],
                         stdin=subprocess.DEVNULL, env=env, start_new_session=True)
    _save(folder / 'worker.json', {'id': _identity(p.pid)})
    threading.Thread(target=p.wait, daemon=True).start()


def _start(root, key, payload, kind):
    from .production_setup import validate_request
    local_script.validate(payload)
    validate_request(payload, kind)
    vid = ''
    if payload.get('url'):
        if kind == 'carousel' and re.fullmatch(r'https://(?:www\.)?instagram\.com/(?:[\w.]+/)?(?:p|reel)/[A-Za-z0-9_-]{5,20}/?(?:\?.*)?', payload['url']):
            payload['url'] = payload['url'].partition('?')[0]
        else:
            from factory.contracts import youtube_url
            payload['url'], vid = youtube_url(payload['url'])
    slug = 'local-' + key
    folder = root / 'jobs' / slug
    if not folder.exists():
        if sum(_active(p.parent) for p in (root / 'jobs').glob('local-*/worker.json')) >= 8:
            raise BusyError('Уже восемь активных заказов. Подождите завершения сборки.')
        folder.mkdir(parents=True)
        now = _now()
        title = payload.get('title') or (payload.get('text') or '')[:60] or 'Сценарий по ссылке'
        job = dict(local_format=kind, created=now, created_at=now, slug=slug, title=title,
                   url=payload.get('url', ''), donor_url=payload.get('url', ''), video_id=vid or slug,
                   account=payload.get('account'), author='Свой текст' if not vid else 'YouTube',
                   request=payload, engine_profile='local')
        _save(folder / 'job.json', job)
        _launch(folder)
    return {'ok': True, 'slug': slug}


def _action(store, op, payload, kind):
    folder = store.folder(payload['slug'])
    job = _read(folder / 'job.json')
    if job.get('local_format') != kind or folder.is_symlink() or not re.fullmatch(r'local-[a-f0-9-]{36}', folder.name):
        raise ValueError('Этот заказ создан другим обработчиком. Откройте его в исходном режиме.')
    root = store.root
    mark = root / 'trash' / (folder.name + '.json')
    if op == 'stop':
        who = _read(folder / 'worker.json').get('id')
        if who and _active(folder) and os.getpgid(who[0]) == who[0]:
            os.killpg(who[0], signal.SIGTERM)
            _save(folder / 'status.json', {'state': 'stopped', 'current': 'Остановлено'})
    elif _active(folder):
        raise ValueError('Дождитесь остановки заказа.')
    elif op == 'resume':
        if status(folder, job)[0] not in ('failed', 'stopped') or mark.exists():
            raise ValueError('Можно продолжить только остановленный заказ вне корзины.')
        _launch(folder)
    elif op == 'trash':
        _save(mark, {'when': _now()})
    elif op == 'restore':
        mark.unlink(missing_ok=True)
    elif op == 'purge' and mark.is_file() and payload.get('confirm') == folder.name:
        tomb = root / 'purged' / (folder.name + '.json')
        _save(tomb, {'when': _now(), 'slug': folder.name, 'title': job['title']})
        shutil.rmtree(folder)
        mark.unlink()
    else:
        raise ValueError('Недоступная операция для этого заказа.')
    return {'ok': True, 'slug': folder.name}


def submit(store, key, op, payload, kind):
    """Deduplicate writes across double clicks, lost HTTP responses and panel restarts."""
    root = store.root
    reply = root / 'responses' / (key + '.json')
    fingerprint = hashlib.sha256(json.dumps([op, payload], sort_keys=True).encode()).hexdigest()
    with _lock(root / '.manual-orders.lock'):
        saved = _read(reply)
        if saved:
            if saved.get('request_hash') != fingerprint:
                raise ValueError('Этот ключ уже использован для другой заявки.')
            return saved
        (root / 'panel').mkdir(exist_ok=True)
        result = (_start(root, key, dict(payload), kind) if op == 'start'
                  else _action(store, op, payload, kind))
        result['request_hash'] = fingerprint
        _save(reply, result)
        return result


def stages(job):
    titles = STEPS[job['local_format']]
    req = job['request']
    if not req.get('production'):
        return titles
    return (['Распознавание речи'] if req.get('transcribe') else []) + [
        'Сценарий', 'Редактура', 'Раскадровка', 'Проверка текста', *titles[1:-1],
        *(['Проверка кадров и звука'] if job['local_format'] == 'video' else []), 'Выдача']


def status(d, job):
    info = _read(d / 'status.json')
    state = info.get('state', 'queued')
    current = info.get('current', 'В очереди')
    titles = stages(job)
    if state in ACTIVE and not _active(d):
        state, current = 'stopped', 'Процесс остановлен. Нажмите «Продолжить».'
    done = len(titles) if state == 'completed' else titles.index(current) if current in titles else info.get('done', 0)
    return state, current, [{'title': title, 'key': str(i), 'done': i < done,
                            'status': 'done' if i < done else 'active' if i == done and state == 'running' else 'todo'}
                           for i, title in enumerate(titles)]


def summary(store, d, job, deep, trashed, mains, ratings):
    state, current, steps = status(d, job)
    slug, vid = d.name, job['video_id']
    versions = store.versions(d, slug)
    script = _read(d / 'script' / 'script.json')
    frame = store.thumb_source(d, versions)
    paid_voice = bool(job['request'].get('voice_id'))
    item = dict(slug=slug, url=job['url'], video_id=vid, title=script.get('title') or job['title'],
                donor_title='', author=job['author'], engine='local', created_at=job['created_at'],
                elapsed_minutes=None, state=state, current=current, live=None, queue_position=None,
                trashed=slug in (store.trashed() if trashed is None else trashed),
                presenter={'avatar':'Графика', 'voice': 'ElevenLabs' if paid_voice else 'eSpeak NG'},
                progress={'done':sum(s['done'] for s in steps), 'total':len(steps)}, question=None,
                limit_resume_after=None, limit_provider='', last_message=current, versions=len(versions),
                consumption=None, delivered_at=versions[-1]['delivered_at'] if versions else None,
                note=job['request'].get('notes',''), main=(store.mains() if mains is None else mains).get(vid) == slug,
                rating=(store.ratings() if ratings is None else ratings).get(slug),
                thumb={'url': f'/api/own-broll/orders/{slug}/thumb?v={frame[2]}', 'kind':'final'} if frame else None)
    if deep:
        count = int(paid_voice and bool(versions))
        item.update(steps=steps, versions=versions, messages=[current], report=script.get('narration'),
                    agent='Локальная сборка', notes=item['note'], own_cta=job['request'].get('cta', ''),
                    reviews={'visual':'PASS'} if versions else {},
                    paid={'voice':dict(takes=count, succeeded=count), 'avatar':dict(takes=0, succeeded=0)})
    return item


def run(d):
    job = _read(d / 'job.json')
    path = d / 'status.json'
    done = 0

    def progress(stage):
        nonlocal done
        titles = stages(job)
        if stage in titles:
            done = titles.index(stage)
        _save(path, dict(state='running', current=stage, done=done))

    try:
        # One CPU-heavy render at a time, even with multiple browser tabs.
        with _lock(d.parents[2] / '.render.lock'):
            req = job['request']
            if req.get('production'):
                from . import production_script
                if req.get('transcribe'):
                    from .production_source import transcript
                    progress('Распознавание речи')
                    req = dict(req, transcript=transcript(d, req['url'], req.get('language', 'auto')))
                spec = production_script.plan(d, req, progress)
            else:
                progress('Сценарий')
                spec = local_script.plan(d, req)
            if job['local_format'] == 'video':
                extra = {}
                if req.get('studio', 'local') == 'local':
                    from .local_render import render
                else:
                    from .studio_render import render
                    extra['studio'] = req['studio']
                out = render(d / 'work', spec['narration'], title=spec['title'], scenes=spec['scenes'],
                             voice_id=req.get('voice_id', ''), progress=progress, **extra)
                checks = {}
                if req.get('production'):
                    from .production_qa import verify
                    progress('Проверка кадров и звука')
                    checks = verify(out)
                progress('Выдача')
                delivery = d / 'delivery'
                delivery.mkdir(exist_ok=True)
                with out.open('rb') as f:
                    digest = hashlib.file_digest(f, 'sha256').hexdigest()
                out.replace(delivery / 'final.mp4')
                _save(delivery / 'review.json', {'video_sha256':digest, 'delivered_at':_now(),
                                                  'checks': checks, 'studio':req.get('studio','local')})
            else:
                from .local_slides import render_slides
                progress('Сборка слайдов')
                render_slides(d, spec)
                progress('Выдача')
            _save(path, dict(state='completed', current='Готово'))
    except (local_script.OrderError, RuntimeError, ValueError) as exc:
        _save(path, dict(state='failed', current=str(exc)[:300], done=done))
    except Exception as exc:
        _save(path, dict(state='failed', current=f'Сбой сборки ({type(exc).__name__}). Проверьте vf-doctor.', done=done))
        raise


if __name__ == '__main__':
    run(Path(sys.argv[1]))
