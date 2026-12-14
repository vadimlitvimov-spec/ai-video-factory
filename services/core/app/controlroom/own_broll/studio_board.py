"""Owner 2026-11-15: «добавь чтобы отображалась раскадровка и показывались какие сцены сделаны (именно картинками)».

Read-only view of a studio order (tools/studio_graphics.py): the scenes of episodes/<slug>/storyboard.md, which of them
the agent marked done in PROGRESS.md, and frames of each scene. While the agent works the frames are its own checks
(out/<slug>/stills/<second>.png from still.sh); once a render exists they are cut from it (delivery removes the stills).
A delivered order lives in studio-archive/<slug>/ with the same layout. Small JPEG copies go to the panel's private /tmp.
"""
import json
import os
import re
import subprocess
import threading
from pathlib import Path

STUDIO = Path('/srv/video-factory/studio-graphics')
ARCHIVE = Path('/srv/video-factory/studio-archive')
JOBS = Path(os.environ.get('OWN_BROLL_ROOT', '/srv/video-factory/projects/own-broll-mode')) / 'jobs'
CACHE = Path(os.environ.get('OWN_BROLL_THUMBS', '/tmp/own-broll-thumbs'))
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
SECOND = re.compile(r'\d{1,3}(?:\.\d{1,3})?')
BOARD = re.compile(r'(\d{1,2}[a-zа-я]?)-(\d{1,3}(?:\.\d{1,3})?)', re.I)   # out/<slug>/board/<scene>-<second>.png (board.sh, 2026-11-16)
NUMBER = r'\d+(?:[.,]\d+)?'
SPAN = re.compile(rf'({NUMBER})\s*[–—-]\s*({NUMBER})')
SCENE_ID = re.compile(r'^\s*(?:сцена\s*)?(\d{1,2}[a-zа-я]?)\b', re.I)
WIDTH = {'s': 240, 'l': 720}
FRAMES = 4  # at most per scene
PHASES = {'storyboard': 'Пишется раскадровка', 'storyboard-review': 'Раскадровку проверяет критик',
          'video': 'Делаются сцены', 'chapters': 'Делаются сцены (по главам)', 'check': 'Проверка ролика',
          'done': 'Графика готова'}
_slots = threading.BoundedSemaphore(2)
# 2026-11-23 (владелец: «12» — шторка и у заказов скила): заказ скила audio-to-broll (job.json → broll_skill) — сцены из
# videos/<slug>/раскадровка.md агента скила (заголовки «## N. 0–2.72 «фраза» — мультик (R)», под ними «Главный…», «Цепочка…»),
# сделанные — по <Scene from={…} to={…}> в его scenes*.tsx, кадры — его проверочные stills.sh (out/stills/<slug>/fNNNN.png,
# номер кадра при 30 к/с) или его рендер out/<slug>.mp4. Время — часы голоса ×1,0, как у раскадровки скила.
SKILL = Path('/srv/video-factory/skill-studio')
# номер сцены у агентов разный: «## 1.», «## Сцена 1 —», «## A.», «## F1.», «## D+E.»; сцена — только заголовок со временем
SKILL_HEAD = re.compile(r'^#{2,3}\s*(?:сцена\s*)?([A-Za-zА-Яа-я]?\d{1,2}[a-zа-я]?(?:\+[A-Za-zА-Яа-я]?\d{0,2})*'
                        r'|[A-Za-zА-Яа-я](?:\+[A-Za-zА-Яа-я]\d{0,2})*)(?=[\s.):·—–-])\s*[.):·—–-]?\s*(.*)$', re.I)
SKILL_CODE = re.compile(r'<Scene\b[^>]*?\bfrom=\{\s*(\d+(?:\.\d+)?)\s*\}[^>]*?\bto=\{\s*(\d+(?:\.\d+)?)\s*\}', re.S)
SKILL_STILL = re.compile(r'f(\d{1,5})')
SKILL_KEPT = re.compile(r'f(\d{1,5})-([0-9a-f]{1,20})')
_skill_keeping = threading.Lock()
SKILL_PHASES = {'storyboard': 'Агент скила пишет раскадровку', 'video': 'Агент скила делает сцены',
                'check': 'Агент скила проверяет ролик', 'done': 'Графика готова'}


def _seconds(text):
    return float(text.replace(',', '.'))


def _key(scene):
    return scene.lower().translate(str.maketrans('аб', 'ab'))


def _places(slug):
    """(episode dir, out dir, mp4s) of the order: in the studio while it works, in the archive after delivery."""
    for root in (STUDIO, ARCHIVE / slug):
        episode = root / 'episodes' / slug
        if episode.is_dir():
            out = root / 'out' / slug
            return episode, out, [out / 'final.mp4', root / 'out' / f'{slug}.mp4']
    return None, None, []


def _tables(text):
    """Markdown tables of a file: [(header cells, [row cells…])]."""
    tables, current = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith('|'):
            current = None
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if all(re.fullmatch(r':?-{1,}:?', c) for c in cells if c):
            continue
        if current is None:
            current = ([c.lower() for c in cells], [])
            tables.append(current)
        else:
            current[1].append(cells)
    return tables


def _column(header, *words):
    return next((i for i, h in enumerate(header) if any(w in h for w in words)), None)


def _cell(row, index, limit=600):
    if index is None or index >= len(row):
        return ''
    return re.sub(r'\s+', ' ', row[index].replace('`', '').replace('**', '')).strip()[:limit]


def _scene(row):
    """(scene id, start, end) from the first cells: «1 (0,06–2,62)», «1 · s1 | 0,06–3,16 · w0–7», «5a», «1 / 0–3,21»."""
    match = SCENE_ID.match(row[0] if row else '')
    if not match:
        return None
    for text in row[:2]:
        span = SPAN.search(text)
        if span:
            return match.group(1), _seconds(span.group(1)), _seconds(span.group(2))
    return match.group(1), None, None


def _read(path):
    try:
        return path.read_text(encoding='utf-8')
    except OSError:
        return ''


def _storyboard(episode):
    for header, rows in _tables(_read(episode / 'storyboard.md')):
        if _column(header, 'фраз') is None:
            continue
        phrase, idea, seen = _column(header, 'фраз'), _column(header, 'метафор'), _column(header, 'видно')
        scenes = []
        for row in rows:
            found = _scene(row)
            if found:
                scenes.append({'id': found[0], 'start': found[1], 'end': found[2], 'phrase': _cell(row, phrase, 300).strip('«»"'),
                               'idea': _cell(row, idea, 300), 'seen': _cell(row, seen, 900)})
        if scenes:
            return scenes
    return []


def _progress(episode):
    """{scene key: {done, what, left, start, end}} from the scene table of PROGRESS.md."""
    marks = {}
    for header, rows in _tables(_read(episode / 'PROGRESS.md')):
        if not header or not header[0].startswith('сцена'):
            continue
        ready, what, left = _column(header, 'код готов'), _column(header, 'что в кадре'), _column(header, 'осталось')
        for row in rows:
            found = _scene(row)
            if not found:
                continue
            flag = _cell(row, ready).lower() if ready is not None else '✓'
            done = bool(re.search(r'✓|✔|\bда\b|готов|\bok\b', flag)) and not re.search(r'нет|✗|×', flag)
            marks[_key(found[0])] = {'done': done, 'what': _cell(row, what, 200), 'left': _cell(row, left, 400),
                                     'start': found[1], 'end': found[2]}
        if marks:
            break
    return marks


def _stills(out, since=0.0):
    """still.sh frames; owner 2026-11-17 («вставляются найденные материалы все подряд»): the agent's sheets of the order's
    materials, shot before the storyboard was written, are not scene frames — only stills newer than storyboard.md count."""
    folder = out / 'stills' if out else None
    found = []
    if folder and folder.is_dir():
        for path in folder.glob('*.png'):
            if SECOND.fullmatch(path.stem) and path.stat().st_mtime >= since:
                found.append((float(path.stem), path.stem))
    return sorted(found)


def _boards(out):
    """The storyboard's sketch frames by scene: {scene key: [(second, '<scene>-<second>'), …]}."""
    folder = out / 'board' if out else None
    found = {}
    if folder and folder.is_dir():
        for path in folder.glob('*.png'):
            m = BOARD.fullmatch(path.stem)
            if m:
                found.setdefault(_key(m.group(1)), []).append((float(m.group(2)), path.stem))
    return {k: sorted(v) for k, v in found.items()}


def _pick(items, count=FRAMES):
    if len(items) <= count:
        return items
    step = (len(items) - 1) / (count - 1)
    return [items[round(k * step)] for k in range(count)]


def board(slug):
    """The studio part of an order card, or {'studio': False} for any other order."""
    job = JOBS / slug / 'job.json'
    try:
        flags = json.loads(job.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise KeyError(slug)
    if not flags.get('studio_graphics'):
        return _skill_board(slug) if flags.get('broll_skill') else {'studio': False}
    state = {}
    try:
        state = json.loads((JOBS / slug / 'broll' / 'studio-state.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    episode, out, mp4s = _places(slug)
    scenes = _storyboard(episode) if episode else []
    marks = _progress(episode) if episode else {}
    if not scenes:  # a session that put the table only into PROGRESS.md
        scenes = [{'id': k, 'start': m['start'], 'end': m['end'], 'phrase': '', 'idea': '', 'seen': m['what']} for k, m in marks.items()]
    render = next((p for p in mp4s if p.is_file()), None)
    sb = episode / 'storyboard.md' if episode else None
    stills = _stills(out, sb.stat().st_mtime if sb and sb.is_file() else 0.0)
    boards = _boards(out)
    version = f'{render.stat().st_mtime_ns:x}' if render else ''
    for n, scene in enumerate(scenes):
        mark = marks.get(_key(scene['id'])) or {}
        start = scene['start'] if scene['start'] is not None else mark.get('start')
        end = scene['end'] if scene['end'] is not None else mark.get('end')
        last = n == len(scenes) - 1
        scene.update(start=start, end=end, done=bool(mark.get('done')) or (render is not None and state.get('phase') in ('check', 'done')),
                     what=mark.get('what', ''), left='' if (mark.get('left') or '').strip('— -') == '' else mark.get('left', ''))
        frames = []
        if start is not None and end is not None and end > start:
            # a done scene — from the render; an unfinished one — only the agent's own checks (the render shows a stub there)
            if render and scene['done']:
                frames = [{'src': 'final', 'at': f'{start + (end - start) * f:.2f}'} for f in (0.2, 0.5, 0.8)]
            else:
                inside = [s for s in stills if start <= s[0] < end or (last and s[0] >= start)]
                frames = [{'src': 'still', 'at': name} for _, name in _pick(inside)]
                if not frames and boards.get(_key(scene['id'])):   # the storyboard's sketches of this scene
                    frames = [{'src': 'board', 'at': name} for _, name in _pick(boards[_key(scene['id'])])]
        for frame in frames:
            stamp = version if frame['src'] == 'final' else _still_version(out, frame['at'], frame['src'])
            base = f"/api/own-broll/orders/{slug}/studio/frame?src={frame['src']}&at={frame['at']}&v={stamp}"
            frame.update(url=base + '&size=s', full=base + '&size=l')
        scene['frames'] = frames
    rounds = state.get('storyboard') or []
    reviews = state.get('review') or []
    phase = state.get('phase')
    return {'studio': True, 'phase': phase, 'phase_title': PHASES.get(phase, 'Ждёт начала графики' if not phase else phase),
            'storyboard_ready': bool(scenes), 'storyboard_rounds': len(rounds),
            'storyboard_passed': any(r.get('pass') for r in rounds),
            'review_rounds': len(reviews), 'review_passed': any(r.get('pass') for r in reviews),
            'rendered': render is not None, 'still_count': len(stills),
            'done': sum(s['done'] for s in scenes), 'total': len(scenes), 'scenes': scenes,
            'storyboard_text': _read(episode / 'storyboard.md')[:60000] if episode else ''}


def _still_version(out, at, src='still'):
    try:
        return f'{(out / ("board" if src == "board" else "stills") / f"{at}.png").stat().st_mtime_ns:x}'
    except OSError:
        return '0'


# ---------- заказ скила audio-to-broll (2026-11-23) ----------

def _is_skill(slug):
    try:
        flags = json.loads((JOBS / slug / 'job.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return bool(flags.get('broll_skill')) and not flags.get('studio_graphics')


def _skill_renders(slug):
    """Рендер графики скила (до склейки концовки) и, когда его уже нет, склеенный B-roll заказа — та же шкала голоса."""
    return [SKILL / 'out' / f'{slug}.mp4', JOBS / slug / 'broll' / 'renders' / 'broll.mp4']


def _skill_still(slug, at):
    """Проверочный кадр агента: его PNG, а когда stills.sh его уже стёр — копия в кэше панели (_skill_keep)."""
    frame_no = round(float(at) * 30)
    png = SKILL / 'out' / 'stills' / slug / f'f{frame_no:04d}.png'
    if png.is_file():
        return png
    kept = _skill_kept(slug).get(frame_no)
    return kept[1] if kept else png


def _skill_kept(slug):
    """{номер кадра: (mtime_ns исходника, путь)} — последние сохранённые копии проверочных кадров в кэше панели."""
    found = {}
    folder = CACHE / slug / 'skill-stills'
    if folder.is_dir():
        for path in folder.glob('f*-*.jpg'):
            m = SKILL_KEPT.fullmatch(path.stem)
            if m:
                frame_no, ns = int(m.group(1)), int(m.group(2), 16)
                if frame_no not in found or ns > found[frame_no][0]:
                    found[frame_no] = (ns, path)
    return found


def _skill_keep(slug):
    """stills.sh скила при каждом запуске стирает прошлые кадры; шторка хранит их копии (JPEG 720 px) в своём кэше, чтобы
    у уже снятых сцен картинки не пропадали. Фоном, один заказ за раз; сбой ничего не ломает."""
    if not _skill_keeping.acquire(blocking=False):
        return
    try:
        folder = SKILL / 'out' / 'stills' / slug
        kept, target_dir = _skill_kept(slug), CACHE / slug / 'skill-stills'
        for png in sorted(folder.glob('f*.png')) if folder.is_dir() else []:
            m = SKILL_STILL.fullmatch(png.stem)
            try:
                ns = png.stat().st_mtime_ns
            except OSError:
                continue
            if not m or (int(m.group(1)) in kept and kept[int(m.group(1))][0] >= ns):
                continue
            frame_no = int(m.group(1))
            target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            target = target_dir / f'f{frame_no:04d}-{ns:x}.jpg'
            part = target.with_name(f'.{target.name}.part')
            try:
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-threads', '1', '-i', str(png), '-frames:v', '1',
                                '-vf', 'scale=720:-2', '-c:v', 'mjpeg', '-q:v', '4', '-f', 'image2', '-update', '1', str(part)],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if part.is_file() and part.stat().st_size:
                os.replace(part, target)
                if frame_no in kept:
                    kept[frame_no][1].unlink(missing_ok=True)
                kept[frame_no] = (ns, target)
            else:
                part.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 — только витрина
        pass
    finally:
        _skill_keeping.release()


def _skill_words(video):
    """[(начало, слово)] голоса заказа (videos/<slug>/words.txt: номер⇥начало⇥конец⇥слово)."""
    rows = []
    for line in _read(video / 'words.txt').splitlines():
        cells = line.split('\t')
        if len(cells) >= 4:
            try:
                rows.append((float(cells[1]), cells[3].strip()))
            except ValueError:
                pass
    return rows


def _skill_scenes(text, words=()):
    """Сцены раскадровки скила: заголовок со временем («## 1. 0–2.72 «фраза» — мультик (R)», «## A1. Хук 0.00–3.82 · мультик»),
    под ним «Главный…» (что видно) и «Цепочка…» (идея). Фразы в «…» нет — слова голоса этого отрезка."""
    scenes, cur = [], None
    for line in text.splitlines():
        head = SKILL_HEAD.match(line.strip())
        span = SPAN.search(head.group(2).split('«')[0]) if head else None
        if head and span:
            quote = re.search(r'«(.*)»', head.group(2))
            cur = {'id': head.group(1).upper(), 'start': _seconds(span.group(1)), 'end': _seconds(span.group(2)),
                   'phrase': re.sub(r'\s+', ' ', quote.group(1)).strip()[:300] if quote else '', 'idea': '', 'seen': '', 'alt': ''}
            scenes.append(cur)
            continue
        if line.startswith('#'):
            cur = None   # «## Проверка ролика» и другие разделы без времени сцены
            continue
        if cur is None:
            continue
        item = re.sub(r'^\s*(?:[-*]|\d+\.)\s*', '', line.strip()).replace('**', '').replace('`', '')
        low = item.lower()
        if low.startswith('цепочка') and not cur['idea']:
            cur['idea'] = item.split(':', 1)[-1].strip()[:300]
        elif low.startswith('главн') and not cur['seen']:
            cur['seen'] = item.split(':', 1)[-1].strip()[:900]
        elif low.startswith(('верх', 'бок', 'низ')) and len(cur['alt']) < 900:
            cur['alt'] = (cur['alt'] + ' ' + item).strip()[:900]
    out = []
    for s in scenes:
        if s['end'] <= s['start']:
            continue
        if not s['phrase'] and words:
            s['phrase'] = ' '.join(w for t, w in words if s['start'] - 0.05 <= t < s['end'] - 0.05)[:300]
        s['seen'] = s['seen'] or s.pop('alt')
        s.pop('alt', None)
        out.append(s)
    return out


def _skill_coded(video):
    """Отрезки <Scene from={a} to={b}> в коде сцен агента (числами); сцена раскадровки сделана, если её середина внутри."""
    spans = []
    for path in video.glob('scenes*.tsx'):
        for m in SKILL_CODE.finditer(_read(path)):
            spans.append((float(m.group(1)), float(m.group(2))))
    return spans


def _skill_stills(slug, since=0.0):
    """Проверочные кадры агента — живые PNG stills.sh и сохранённые копии прежних проверок: [(секунда, 'секунда', mtime_ns)],
    снятые после раскадровки (переписанная раскадровка начинает заново)."""
    frames = {n: ns for n, (ns, _) in _skill_kept(slug).items()}
    folder = SKILL / 'out' / 'stills' / slug
    if folder.is_dir():
        for path in folder.glob('f*.png'):
            m = SKILL_STILL.fullmatch(path.stem)
            try:
                ns = path.stat().st_mtime_ns
            except OSError:
                continue
            if m and ns > frames.get(int(m.group(1)), 0):
                frames[int(m.group(1))] = ns
    return sorted((n / 30, f'{n / 30:.2f}', ns) for n, ns in frames.items() if ns / 1e9 >= since)


def _skill_board(slug):
    video = SKILL / 'videos' / slug
    storyboard = video / 'раскадровка.md'
    text = _read(storyboard)
    scenes = _skill_scenes(text, _skill_words(video))
    render = next((p for p in _skill_renders(slug) if p.is_file()), None)
    phase = ('done' if (JOBS / slug / 'broll' / 'skill-done.json').is_file() else 'check' if render and scenes
             else 'video' if scenes else 'storyboard' if video.is_dir() else None)
    if phase in ('storyboard', 'video', 'check'):   # пока агент работает — сохранить его свежие проверочные кадры
        threading.Thread(target=_skill_keep, args=(slug,), daemon=True).start()
    coded = _skill_coded(video) if video.is_dir() else []
    stills = _skill_stills(slug, storyboard.stat().st_mtime if storyboard.is_file() else 0.0)
    version = f'{render.stat().st_mtime_ns:x}' if render else ''
    for n, scene in enumerate(scenes):
        start, end, last = scene['start'], scene['end'], n == len(scenes) - 1
        middle = (start + end) / 2
        inside = [s for s in stills if start <= s[0] < end or (last and s[0] >= start)]
        # сделана: ролик отрендерен, или агент уже снимал её проверочные кадры, или её отрезок есть в <Scene from to>
        scene.update(done=phase in ('check', 'done') or bool(inside) or any(a <= middle < b for a, b in coded), what='', left='')
        if render and phase in ('check', 'done'):
            frames = [{'src': 'final', 'at': f'{start + (end - start) * f:.2f}', 'v': version} for f in (0.2, 0.5, 0.8)]
        else:
            frames = [{'src': 'still', 'at': name, 'v': f'{ns:x}'} for _, name, ns in _pick(inside)]
        for frame in frames:
            base = f"/api/own-broll/orders/{slug}/studio/frame?src={frame['src']}&at={frame['at']}&v={frame.pop('v')}"
            frame.update(url=base + '&size=s', full=base + '&size=l')
        scene['frames'] = frames
    return {'studio': True, 'skill': True, 'phase': phase,
            'phase_title': SKILL_PHASES.get(phase, 'Ждёт начала графики' if not phase else phase),
            'storyboard_ready': bool(scenes), 'storyboard_rounds': 0, 'storyboard_passed': False,
            'review_rounds': 0, 'review_passed': False, 'rendered': render is not None, 'still_count': len(stills),
            'done': sum(s['done'] for s in scenes), 'total': len(scenes), 'scenes': scenes,
            'storyboard_text': text[:60000]}


def frame(slug, src, at, size):
    """Path of a JPEG copy of one scene frame (made once per source file)."""
    if (not SLUG.fullmatch(slug) or src not in ('still', 'final', 'board') or size not in WIDTH
            or not (BOARD if src == 'board' else SECOND).fullmatch(at or '')):
        raise KeyError(slug)
    if _is_skill(slug):   # 2026-11-23: кадры заказа скила — его stills.sh и его рендер
        source = (_skill_still(slug, at) if src == 'still' else
                  next((p for p in _skill_renders(slug) if p.is_file()), None) if src == 'final' else None)
    else:
        _, out, mp4s = _places(slug)
        if src in ('still', 'board'):
            source = out / ('stills' if src == 'still' else 'board') / f'{at}.png' if out else None
        else:
            source = next((p for p in mp4s if p.is_file()), None)
    if not source or not source.is_file():
        raise KeyError(slug)
    st = source.stat()
    target = CACHE / slug / 'studio' / f'{src}-{at}-{size}-{st.st_mtime_ns:x}.jpg'
    if target.is_file():
        return target
    with _slots:
        if target.is_file():
            return target
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        part = target.with_name(f'.{target.name}.{threading.get_ident()}.part')
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-threads', '1']
        cmd += ['-ss', at, '-i', str(source)] if src == 'final' else ['-i', str(source)]
        cmd += ['-frames:v', '1', '-vf', f'scale={WIDTH[size]}:-2', '-c:v', 'mjpeg', '-q:v', '4', '-f', 'image2', '-update', '1', str(part)]
        try:
            subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if not part.is_file() or not part.stat().st_size:
            part.unlink(missing_ok=True)
            raise KeyError(slug)
        os.replace(part, target)
    return target
