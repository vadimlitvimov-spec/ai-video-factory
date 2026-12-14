"""Fast parallel hero-props generator on Antigravity built-in Nano Banana 2 (03.12.2026).

Generates AT MOST 3 complex physical hero props per video in PARALLEL (one isolated agy session per prop,
so pics[-1] is 100% guaranteed to be the final cleanest version of that exact prop, finishing in ~45-70s).
Strictly excludes: crabs/characters (CrabRig), full backgrounds/rooms, UI windows/screenshots, logos, text.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

IMAGES = ('.png', '.jpg', '.jpeg', '.webp')
MAX_PROPS = 3
TIMEOUT = 180

SINGLE_PROP_PROMPT = """Сгенерируй ОДНУ иллюстрацию-предмет с помощью встроенного image-generator (Nano Banana 2) по описанию ниже. Не генерируй лишних дублей, если первая картинка вышла чисто.

ОБЩИЙ СТИЛЬ (чтобы идеально сочетаться с нашим минималистичным 2D-стилем и пиксельным оранжевым крабом):
- Один крупный физический предмет по центру кадра, целиком внутри кадра с белыми полями вокруг.
- Стиль: чистый, богатый деталями современный плоский вектор / editorial 2D-иллюстрация с чётким тёмным контуром (#1A1B22), выразительными плоскими тенями и бликами, сочные аккуратные цвета. НЕ фотореализм, НЕ размытый 3D-пластик.
- Фон СТРОГО однотонный чисто-белый (#FFFFFF), БЕЗ пола, БЕЗ падающей тени на фон, БЕЗ рамок, БЕЗ текста/букв/цифр, БЕЗ персонажей и крабов.
- Без сквозных белых дырок внутри контура предмета: любые отверстия и просветы в катушках, ручках или корпусе закрашивай тёмным цветом корпуса.

ПРЕДМЕТ (`{file}`):
{prompt}

После генерации ответь одной строкой: OK"""


def cutout_white(src: Path, dst: Path, max_side: int = 768) -> bool:
    """Flood-fill remove pure-white outer background from corners, soften edge, auto-crop to crisp RGBA PNG."""
    from PIL import Image
    import numpy as np

    im = Image.open(src).convert('RGBA')
    arr = np.array(im, dtype=np.uint8)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3].astype(np.int16)

    lum = (rgb[:, :, 0] + rgb[:, :, 1] + rgb[:, :, 2]) / 3.0
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    is_bg = (lum >= 238) & (sat <= 18)

    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if is_bg[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    alpha = arr[:, :, 3].copy()
    alpha[visited] = 0

    edge = np.zeros((h, w), dtype=bool)
    edge[1:, :] |= visited[:-1, :]
    edge[:-1, :] |= visited[1:, :]
    edge[:, 1:] |= visited[:, :-1]
    edge[:, :-1] |= visited[:, 1:]
    halo = edge & (~visited) & (lum >= 215) & (sat <= 26)
    alpha[halo] = np.clip((245 - lum[halo]) * 6, 0, 255).astype(np.uint8)

    arr[:, :, 3] = alpha
    ys, xs = np.where(alpha > 20)
    if len(ys) < 100:
        return False
    if float((alpha > 20).mean()) > 0.96:
        return False

    pad = 12
    y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
    x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
    out = Image.fromarray(arr[y0:y1, x0:x1], mode='RGBA')
    if max(out.size) > max_side:
        out.thumbnail((max_side, max_side), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst, 'PNG')
    return True


def make_preview(props_dir: Path, names: list[str]) -> Path | None:
    """Render a quick dot-grid preview sheet of all generated cutout props for visual inspection."""
    from PIL import Image, ImageDraw

    valid = [n for n in names if (props_dir / n).is_file()]
    if not valid:
        return None
    cell = 420
    sheet = Image.new('RGB', (cell * len(valid), cell + 64), (250, 250, 252))
    draw = ImageDraw.Draw(sheet)
    for y in range(14, cell, 22):
        for x in range(14, cell * len(valid), 22):
            draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(215, 218, 224))
    for i, name in enumerate(valid):
        im = Image.open(props_dir / name).convert('RGBA')
        im.thumbnail((cell - 60, cell - 60), Image.LANCZOS)
        ox = i * cell + (cell - im.width) // 2
        oy = (cell - im.height) // 2
        sheet.paste(im, (ox, oy), im)
        draw.text((i * cell + 24, cell + 18), name, fill=(30, 30, 36))
    out = props_dir / '_preview.jpg'
    sheet.save(out, 'JPEG', quality=90)
    return out


def _generate_one(acc: dict, work_root: Path, props_dir: Path, spec: dict) -> str | None:
    """Run one isolated agy session for a single prop; take its final generated image (pics[-1])."""
    import agy_run

    fn = spec['file']
    stem = Path(fn).stem
    work = work_root / stem
    work.mkdir(parents=True, exist_ok=True)
    agy_run.own(work)

    prompt = SINGLE_PROP_PROMPT.format(file=fn, prompt=spec['prompt'])
    env = agy_run.base_env(acc)
    rules = {
        'agentMode': 'accept-edits',
        'enableTerminalSandbox': False,
        'toolPermission': 'request-review',
        'artifactReviewPolicy': 'always-proceed',
        'allowNonWorkspaceAccess': False,
        'trustedWorkspaces': [str(work)],
        'permissions': {'allow': [f'read_file({work})']},
        'disableSlashCommands': True,
        'showTips': False,
        'showFeedbackSurvey': False,
        'notifications': False,
    }
    cmd = [
        str(agy_run.binary()), '-p', prompt,
        '--output-format', 'stream-json',
        '--disable-slash-commands',
        '--model', 'gemini-4-neon-medium',
        '--effort', 'medium',
        '--settings', json.dumps(rules, ensure_ascii=False),
    ]
    out_log = work / 'run.jsonl'
    err_log = work / 'run.err'
    with open(out_log, 'wb') as out, open(err_log, 'wb') as err:
        p = subprocess.Popen(
            cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
            stdout=out, stderr=err, start_new_session=True, **agy_run.as_factory(),
        )
        try:
            p.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass

    cid = ''
    for line in out_log.read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get('event') == 'result' and isinstance(ev.get('result'), dict):
            cid = str(ev['result'].get('conversation_id') or '')

    folder = Path(env['HOME']) / '.gemini' / 'antigravity-cli' / 'brain' / cid
    pics = sorted(
        (x for x in folder.glob('*') if cid and x.is_file() and x.suffix.lower() in IMAGES),
        key=lambda x: x.stat().st_mtime,
    ) if cid and folder.is_dir() else []
    if not pics:
        return None
    dst = props_dir / fn
    try:
        if cutout_white(pics[-1], dst):
            agy_run.own(dst)
            return fn
    except Exception:
        return None
    return None


def generate(video_dir: Path, specs: list[dict], log_fn=None) -> list[str]:
    """Generate up to MAX_PROPS cutout hero props in parallel into video_dir/public/props/. Never raises."""
    import agy_run
    import claude_run

    specs = [s for s in (specs or []) if isinstance(s, dict) and s.get('file') and s.get('prompt')][:MAX_PROPS]
    if not specs:
        return []
    acc = next((a for a in claude_run.settings().get('accounts') or [] if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        return []

    props_dir = video_dir / 'public' / 'props'
    props_dir.mkdir(parents=True, exist_ok=True)
    work_root = video_dir / '.props-work'
    work_root.mkdir(parents=True, exist_ok=True)
    agy_run.own(props_dir)
    agy_run.own(work_root)

    clean_specs = []
    for s in specs:
        fn = ''.join(ch for ch in Path(str(s['file'])).name if ch.isalnum() or ch in '._-')
        if not fn.lower().endswith('.png'):
            fn = Path(fn).stem + '.png'
        clean_specs.append({'file': fn, 'prompt': str(s['prompt']).strip()})

    with ThreadPoolExecutor(max_workers=len(clean_specs)) as ex:
        results = list(ex.map(lambda sp: _generate_one(acc, work_root, props_dir, sp), clean_specs))
    saved = [r for r in results if r]

    prev = make_preview(props_dir, saved)
    if prev:
        agy_run.own(prev)
    if log_fn:
        log_fn('neon-props', requested=len(clean_specs), saved=saved)
    return saved
