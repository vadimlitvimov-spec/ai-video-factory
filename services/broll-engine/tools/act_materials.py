"""One or two sheets of an order's real material for the director of сцены-действия (owner 2026-10-30, «Три мода»: with no pictures
the director drew Filetree and Replay Theater from their description while their recordings lay in the order; 29 full
pictures had taken ~80 % of the prompt). Every recording and picture is a small cell with its file name.

    FACTORY_PY act_materials.py <job dir>  → JSON {"ok", "sheets": ["review/act-materials-1.jpg", ...], "items": N}
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLS, ROWS = 5, 4
CELL_W, CELL_H, LABEL = 380, 400, 44
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
PICTURE = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}


def items(assets):
    rows, seen = [], set()
    for p in sorted((assets / 'clips').glob('*.mp4')):
        key = re.sub(r'-m\d+$', '', p.stem)   # the moments of one long recording are one row
        if key not in seen:
            seen.add(key)
            rows.append(p)
    for folder, pattern in (('screens', '*.*'), ('github', '*-wide.png'), ('pages', '*.png'), ('chat', '*.*')):
        for p in sorted((assets / folder).glob(pattern)) if (assets / folder).is_dir() else []:
            if p.suffix.lower() in PICTURE and '-marked' not in p.stem:
                rows.append(p)
    return rows[:COLS * ROWS * 2]


def seconds(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(p)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def picture(p, t):
    """A middle frame of a recording, the top of a long page."""
    if p.suffix.lower() == '.mp4' or p.suffix.lower() == '.gif':
        out = Path(t) / (p.stem + '.png')
        at = seconds(p) / 2 if p.suffix.lower() == '.mp4' else 0
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{at:.2f}', '-i', str(p), '-frames:v', '1', str(out)],
                       timeout=60, check=True, capture_output=True)
        p = out
    im = Image.open(p).convert('RGB')
    w, h = im.size
    if h > w * 1.4:
        im = im.crop((0, 0, w, int(w * 1.4)))
    im.thumbnail((CELL_W - 8, CELL_H - LABEL - 8))
    return im


def main(d):
    d = Path(d)
    assets = d / 'broll' / 'assets'
    rows = items(assets)
    font = ImageFont.truetype(FONT, 15)
    done = []
    with tempfile.TemporaryDirectory() as t:
        for page in range(0, len(rows), COLS * ROWS):
            part = rows[page:page + COLS * ROWS]
            lines = (len(part) + COLS - 1) // COLS
            sheet = Image.new('RGB', (COLS * CELL_W, lines * CELL_H), (235, 235, 235))
            draw = ImageDraw.Draw(sheet)
            for k, p in enumerate(part):
                x, y = (k % COLS) * CELL_W, (k // COLS) * CELL_H
                try:
                    im = picture(p, t)
                except (OSError, subprocess.SubprocessError):
                    continue
                sheet.paste(im, (x + 4, y + 4))
                name = str(p.relative_to(assets))
                if p.suffix.lower() == '.mp4':
                    name += f' · {seconds(p):.1f} с'
                draw.text((x + 6, y + CELL_H - LABEL + 2), name[:46], fill=(0, 0, 0), font=font)
                draw.text((x + 6, y + CELL_H - LABEL + 21), name[46:92], fill=(0, 0, 0), font=font)
            out = d / 'review' / f'act-materials-{page // (COLS * ROWS) + 1}.jpg'
            out.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(out, quality=78)
            done.append(str(out.relative_to(d)))
    print(json.dumps({'ok': True, 'sheets': done, 'items': len(rows)}, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])
