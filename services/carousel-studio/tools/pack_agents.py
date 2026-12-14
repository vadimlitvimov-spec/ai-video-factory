"""Photo packs into the carousels (owner 2026-10-12: «подключай к каруселям, напрягай агентов кодекса, чтобы сделали маски
героини и раскладку текстов, 1 агент — 1 пак»).

Per pack a test order selftest-pack-<id> with the pack's working copy in pack/ (photos, RVM masks and tone in
keepout.json, objects.json, a starter layout.json, pack.md); one Codex agent (role pack, agent-lite/pack/AGENTS.md)
lays the texts out and checks with crs packtest; the runner checks once more after it. The approved working copy goes
to photo-packs/<id>/ by `install` (then the pack is in the rotation of new orders: layout.json "ready": true).

Run as factory:  python3 pack_agents.py prep <id…> | run <limit> <id…> | status | install <id…>
"""
import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

import lite_agent

CODE = Path(__file__).resolve().parents[1]
JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')
PACKS = Path('/srv/video-factory/projects/carousel-mode/photo-packs')
LOGS = Path('/srv/video-factory/projects/carousel-mode/pack-agents')
STAGE5_PY = '/srv/video-factory/projects/stage5/venv/bin/python'
CRS = CODE / 'bin' / 'crs'
CTA_LITE = {'kicker': [60, 64, 46], 'word': [54, 100], 'promise': {'right': 44, 'bottom': 110, 'width': 440, 'size': 56}}
PROMPT = '''Пак героини «{pid}», заказ {slug}. Сделай маску «куда нельзя» и раскладку текста под каждое фото этого пака
по AGENTS.md (роль «Раскладчик фото-пака»). Фото — в {slug}/pack/, описание сцен — pack/pack.md:

{scenes}

Проверка — crs ["packtest", "{slug}"]. Пиши только pack/objects.json, pack/layout.json, report.md, notes/.
Когда packtest ok и все слайды на review/packtest/all.jpg выглядят чисто — напиши report.md и выдай итог.'''


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def log(stage, **data):
    LOGS.mkdir(parents=True, exist_ok=True)
    with (LOGS / 'log.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': now(), 'stage': stage, **data}, ensure_ascii=False) + '\n')


def slug_of(pid):
    return f'selftest-pack-{pid}'


def starter(pid, stems):
    """The same places on every photo (the first pack's): the agent makes them the photos' own."""
    cover, cta = stems[0], stems[-1]
    item = {s: {'burns': [[-160, -100, 1400, 760]], 'text': [56, 96, 84], 'body': [None, 500, 170],
                'card': [46, 900, 440, 340], 'cue': 'right:56px;bottom:96px'} for s in stems if s != cta}
    return {'pack': pid, 'ready': False,
            'cover': {'photo': cover, 'burns': [[-120, -80, 1320, 720]],
                      'slots': [[62, 98, 58], [56, 152, 100], [110, 244, 88], [396, 326, 88]], 'cue': 'right:56px;bottom:96px'},
            'item_order': [s for s in stems if s not in (cover, cta)] + [cover],
            'item': item,
            'cta': {'photo': cta, 'burns': [[-180, -140, 1440, 640]], 'card': [556, 1036, 476, 224], 'lite': CTA_LITE}}


def prep(pid):
    src = PACKS / pid
    photos = sorted(src.glob('*.png'))
    if not photos:
        raise SystemExit(f'{pid}: нет фото в {src}')
    job = JOBS / slug_of(pid)
    if job.exists():
        shutil.rmtree(job)
    pack = job / 'pack'
    pack.mkdir(parents=True)
    for p in photos:
        shutil.copy(p, pack / p.name)
    if (src / 'pack.md').is_file():
        shutil.copy(src / 'pack.md', pack / 'pack.md')
    p = subprocess.run([STAGE5_PY, str(CODE / 'tools' / 'mask_photos.py'), str(pack), str(pack / 'masks')],
                       capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f'{pid}: маски не посчитались: {p.stderr[-800:]}')
    shutil.move(str(pack / 'masks' / 'keepout.json'), str(pack / 'keepout.json'))
    (pack / 'objects.json').write_text(json.dumps({'extra': {}, 'clear': {}, 'cats': {}}, ensure_ascii=False, indent=1),
                                       encoding='utf-8')
    (pack / 'layout.json').write_text(json.dumps(starter(pid, [p.stem for p in photos]), ensure_ascii=False, indent=1),
                                      encoding='utf-8')
    for d in ('inserts', 'review', 'notes', 'agent'):
        (job / d).mkdir(exist_ok=True)
    (job / 'job.json').write_text(json.dumps({'slug': slug_of(pid), 'mode': 'carousel-pack', 'photo_pack': 'pack/',
                                              'pack_id': pid, 'state': 'new', 'created': now()},
                                             ensure_ascii=False, indent=1), encoding='utf-8')
    log('prep', pack=pid, photos=len(photos), masks=p.stdout.strip().splitlines())
    return p.stdout


def packtest(pid):
    p = subprocess.run([str(CRS), 'packtest', slug_of(pid)], capture_output=True, text=True, cwd=str(CODE))
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {'ok': False, 'error': (p.stdout + p.stderr)[-800:]}


def run(limit, pids):
    agents = lite_agent.Agents(LOGS / 'agents', log, limit=limit)

    def one(pid):
        job = JOBS / slug_of(pid)
        scenes = (job / 'pack' / 'pack.md').read_text(encoding='utf-8') if (job / 'pack' / 'pack.md').is_file() else ''
        log('agent-start', pack=pid)
        msg, thread = agents.run(f'pack-{pid}', PROMPT.format(pid=pid, slug=slug_of(pid), scenes=scenes), role='pack',
                                 slug=slug_of(pid), cwd=CODE / 'agent-lite' / 'pack', timeout=5400)
        r = packtest(pid)
        (job / 'agent' / 'result.json').write_text(json.dumps({'message': msg, 'thread': thread, 'packtest': r,
                                                              'at': now()}, ensure_ascii=False, indent=1), encoding='utf-8')
        log('agent-done', pack=pid, ok=r.get('ok'), errors=len(r.get('errors') or []), warnings=len(r.get('warnings') or []))
        return r.get('ok')

    results = lite_agent.parallel({pid: (lambda pid=pid: one(pid)) for pid in pids})
    log('run-done', results={k: (v if isinstance(v, bool) else f'{type(v).__name__}: {v}') for k, v in results.items()})


def status():
    rows = []
    for job in sorted(JOBS.glob('selftest-pack-*')):
        res = job / 'agent' / 'result.json'
        chk = job / 'review' / 'packtest' / 'checks.json'
        r = json.loads(res.read_text(encoding='utf-8')) if res.is_file() else None
        c = json.loads(chk.read_text(encoding='utf-8')) if chk.is_file() else {}
        rows.append({'pack': job.name[len('selftest-pack-'):], 'done': bool(r), 'ok': c.get('ok'),
                     'errors': len(c.get('errors') or []), 'warnings': len(c.get('warnings') or [])})
    print(json.dumps(rows, ensure_ascii=False, indent=1))


def install(pid):
    """The approved working copy into photo-packs/<id>/ (old files → photo-packs/_archive/<id>-layout-<UTC>/)."""
    job, dst = JOBS / slug_of(pid), PACKS / pid
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    old = [dst / n for n in ('layout.json', 'objects.json', 'keepout.json') if (dst / n).is_file()]
    if old:
        keep = PACKS / '_archive' / f'{pid}-layout-{stamp}'
        keep.mkdir(parents=True)
        for f in old:
            shutil.copy(f, keep / f.name)
    lay = json.loads((job / 'pack' / 'layout.json').read_text(encoding='utf-8'))
    lay['ready'] = True
    (dst / 'layout.json').write_text(json.dumps(lay, ensure_ascii=False, indent=1), encoding='utf-8')
    for n in ('objects.json', 'keepout.json'):
        shutil.copy(job / 'pack' / n, dst / n)
    if (dst / 'masks').exists():
        shutil.rmtree(dst / 'masks')
    shutil.copytree(job / 'pack' / 'masks', dst / 'masks')
    log('install', pack=pid)


def main():
    a = sys.argv[1:]
    if a and a[0] == 'prep':
        for pid in a[1:]:
            print(pid, prep(pid))
    elif a and a[0] == 'run':
        run(int(a[1]), a[2:])
    elif a and a[0] == 'status':
        status()
    elif a and a[0] == 'install':
        for pid in a[1:]:
            install(pid)
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
