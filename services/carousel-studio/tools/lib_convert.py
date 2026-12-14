"""The carousel insert library from the own B-roll scene library (owner 2026-10-10: «можно окна и какие-то механики
взять из режима B-roll»). One Codex agent a sample, in a lab order selftest-lib-<id> (slides 2 and 3 are the M and L
places on two photos), then everything is collected into /srv/video-factory/projects/carousel-mode/library.

    lib_convert.py prepare <id>…   lab orders (slides, places, the sample's files, frames of the original)
    lib_convert.py run <id>…       prepare + agents (LIB_AGENTS at once) + collect
    lib_convert.py collect         lab orders -> library/samples/<id>, library/media, index/catalog.md, contact sheets
Runs as factory.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_run  # noqa: E402
from lite_agent import Agents, parallel  # noqa: E402

CODE = Path(__file__).resolve().parents[1]
JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')
LIB = Path('/srv/video-factory/projects/carousel-mode/library')
# 10.10 the owner found the B-roll mechanics too heavy for a slide («перегрузка схем, мелкий текст»): the
# conversions are kept apart in library/broll; the active carousel library is the window set (library/samples)
OUT = LIB / 'broll'
OBR_LIB = Path('/srv/video-factory/projects/own-broll-mode/library')
CRS = str(CODE / 'bin' / 'crs')
LOG = LIB / 'convert.log'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def log(stage, **data):
    line = json.dumps({'at': now(), 'stage': stage, **data}, ensure_ascii=False)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(line + '\n')
    print(line, flush=True)


def crs(*args, timeout=600):
    p = subprocess.run([CRS, *args], capture_output=True, text=True, timeout=timeout, env=codex_run.env(),
                       stdin=subprocess.DEVNULL)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {'ok': False, 'error': (p.stdout + p.stderr)[-800:]}


def title(sid):
    try:
        return json.loads((OBR_LIB / 'index' / 'samples.json').read_text())[sid]['title']
    except (OSError, KeyError, ValueError):
        return sid


def prepare(sid):
    src = OBR_LIB / 'samples' / sid
    if not (src / 'index.html').is_file():
        raise RuntimeError(f'нет образца {sid}')
    slug = f'selftest-lib-{sid}'
    job = JOBS / slug
    if job.exists():
        shutil.rmtree(job)
    for d in ('inserts', 'review', 'media', 'notes', 'shots', 'out', 'agent'):
        (job / d).mkdir(parents=True)
    (job / 'job.json').write_text(json.dumps({
        'slug': slug, 'donor_kind': 'lab', 'pipeline': 'lite', 'lab_sample': sid, 'state': 'lab',
        'created': now(), 'mode': 'carousel-lab', 'donor_slides': None}, ensure_ascii=False, indent=1))
    t = title(sid)
    slides = [
        {'type': 'cover', 'lines': [{'t': 'образец', 'k': 'small'}, {'t': f'механика {sid}', 'k': 'accent'}], 'cue': 'листай'},
        {'type': 'bridge', 'kicker': 'пример', 'accent': f'механика {sid}', 'body': 'текст слайда стоит здесь, вставка — рядом',
         'photo': '03-sofa-laptop', 'card': {'kind': 'lib', 'sample': sid, 'size': 'M'}},
        {'type': 'item', 'kicker': 'тот же образец', 'accent': 'место L', 'body': 'проверка на другом фото и размере',
         'photo': '04-windowsill', 'card': {'kind': 'lib', 'sample': sid, 'size': 'L'}},
        {'type': 'cta', 'kicker': 'хочешь такой же?', 'word': 'образец', 'aside': 'в комментариях',
         'card': {'kind': 'comment', 'word': 'образец', 'reply': 'пришлю образец'}}]
    (job / 'slides.json').write_text(json.dumps({'slides': slides}, ensure_ascii=False, indent=1))
    r = crs('regions', slug)
    if not r.get('ok'):
        raise RuntimeError(f'{sid}: regions {r}')
    files = []
    if (src / 'assets').is_dir():
        for f in sorted((src / 'assets').rglob('*')):
            if f.is_file() and f.stat().st_size < 30 * 1024 ** 2:
                rel = f.relative_to(src / 'assets').as_posix()
                name = f'{sid}-' + re.sub(r'[^\w.-]+', '-', rel.replace('/', '-'))
                shutil.copy(f, job / 'media' / name)
                files.append((f'assets/{rel}', f'assets/media/{name}'))
    if (src / 'preview.mp4').is_file():
        p = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                            str(src / 'preview.mp4')], capture_output=True, text=True)
        dur = float(p.stdout.strip() or 4)
        args = []
        times = [dur * k / 7 for k in range(1, 7)]
        for t_ in times:
            args += ['-ss', f'{t_:.2f}', '-i', str(src / 'preview.mp4')]
        flt = ''.join(f'[{i}]scale=240:-2,drawtext=text=\'{t_:.1f} s\':x=8:y=8:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.5[v{i}];'
                      for i, t_ in enumerate(times))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', *args, '-filter_complex',
                        flt + ''.join(f'[v{i}]' for i in range(6)) + 'hstack=inputs=6', '-frames:v', '1', '-q:v', '3',
                        str(job / 'review' / 'orig-strip.jpg')], capture_output=True)
    return slug, t, files


def prompt(sid, slug, t, files):
    rows = '\n'.join(f'- `{a}` → `{b}`' for a, b in files) or '- (своих файлов у образца нет)'
    return (f'Образец {sid} «{t}». slug лаборатории: {slug}. Каталог: {JOBS / slug}.\n'
            f'Оригинал: {OBR_LIB / "samples" / sid}/index.html и card.md; кадры оригинала — review/orig-strip.jpg.\n'
            f'Файлы оригинала уже в заказе:\n{rows}\n'
            'Перенеси образец во вставку карусели по AGENTS.md и insert-contract.md.')


def collect():
    rows = []
    for job in sorted(JOBS.glob('selftest-lib-*')):
        sid = job.name[len('selftest-lib-'):]
        ins, card = job / 'inserts' / 's02.html', job / 'card.md'
        if not ins.is_file() or not card.is_file():
            continue
        dst = OUT / 'samples' / sid
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True)
        frag = ins.read_text(encoding='utf-8').replace(f'assets/media/{sid}-', f'assets/lib/{sid}-')
        (dst / 'insert.html').write_text(frag, encoding='utf-8')
        shutil.copy(card, dst / 'card.md')
        for f in (job / 'media').glob(f'{sid}-*'):
            if f'assets/lib/{f.name}' in frag:
                shutil.copy(f, LIB / 'media' / f.name)
        for n, size in (('02', 'm'), ('03', 'l')):
            for t_ in ('t05.0.png', 'strip.jpg'):
                f = job / 'review' / f'slide-{n}' / t_
                if f.is_file():
                    shutil.copy(f, dst / f'{size}-{t_.replace("t05.0.png", "still.png")}')
        regions = json.loads((job / 'review' / 'regions.json').read_text())
        box = regions[1]['insert']
        text = card.read_text(encoding='utf-8')
        unfit = text.lstrip().upper().startswith('НЕ ПОДХОДИТ')
        rows.append({'id': sid, 'unfit': unfit, 'box': box, 'card': text.strip()})
    OUT.joinpath('index').mkdir(parents=True, exist_ok=True)
    (OUT / 'index' / 'samples.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    index(rows, OUT)
    return rows


def index(rows, base=LIB):
    """index/catalog.md (passports) and index/sheet-NN.jpg: the inserts on their 5 s frame, 12 a sheet, numbered —
    what the director looks at."""
    import tempfile
    good = [r for r in rows if not r['unfit'] and (base / 'samples' / r['id'] / 'm-still.png').is_file()]
    (base / 'index' / 'catalog.md').write_text(
        '# Библиотека вставок карусели\n\n' + '\n\n'.join(f'## {r["id"]}\n{r["card"]}' for r in good) + '\n', encoding='utf-8')
    for old in (base / 'index').glob('sheet-*.jpg'):
        old.unlink()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for k in range(0, len(good), 12):
            part = good[k:k + 12]
            for i, r in enumerate(part):
                left, top, w, h = r['box']
                pad = 40
                x, y = max(0, left - pad), max(0, top - pad)
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(base / 'samples' / r['id'] / 'm-still.png'), '-vf',
                                f'crop={min(1080 - x, w + 2 * pad)}:{min(1350 - y, h + 2 * pad)}:{x}:{y},'
                                'scale=360:360:force_original_aspect_ratio=decrease,pad=360:380:(ow-iw)/2:20:color=0x2a211c,'
                                f"drawtext=text='{r['id']}':x=10:y=6:fontsize=30:fontcolor=white:box=1:boxcolor=0xd97757@0.9",
                                str(tmp / f't{i:02d}.png')], capture_output=True)
            for i in range(len(part), 12):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x2a211c:s=360x380', '-frames:v',
                                '1', str(tmp / f't{i:02d}.png')], capture_output=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '1', '-i', str(tmp / 't%02d.png'), '-frames:v', '1',
                            '-vf', 'tile=4x3:padding=6:color=white', '-q:v', '3',
                            str(base / 'index' / f'sheet-{k // 12 + 1:02d}.jpg')], capture_output=True)


def main():
    cmd, ids = sys.argv[1], sys.argv[2:]
    LIB.mkdir(parents=True, exist_ok=True)
    if cmd == 'prepare':
        for sid in ids:
            print(prepare(sid)[0])
        return
    if cmd == 'collect':
        rows = collect()
        print(json.dumps({'samples': len(rows), 'unfit': [r['id'] for r in rows if r['unfit']]}, ensure_ascii=False))
        return
    agents = Agents(LIB / 'agent-logs', log, limit=int(os.environ.get('LIB_AGENTS', '20')))

    import threading
    preparing = threading.Semaphore(3)  # the lab orders are made a few at a time, not 100 crs/ffmpeg at once

    def one(sid):
        with preparing:
            slug, t, files = prepare(sid)
        msg, _ = agents.run(f'lab-{sid}', prompt(sid, slug, t, files), role='lab', slug=slug,
                            cwd=CODE / 'agent-lite' / 'lab', timeout=2700)
        ok = (JOBS / slug / 'inserts' / 's02.html').is_file() and (JOBS / slug / 'card.md').is_file()
        log('sample', id=sid, ok=ok, message=(msg or '')[:300])
        return ok

    began = time.monotonic()
    log('start', ids=ids)
    results = parallel({sid: (lambda s=sid: one(s)) for sid in ids})
    log('agents-done', minutes=round((time.monotonic() - began) / 60, 1),
        failed={k: str(v)[:200] for k, v in results.items() if v is not True})
    rows = collect()
    log('collected', samples=len(rows), unfit=[r['id'] for r in rows if r['unfit']])


if __name__ == '__main__':
    main()
