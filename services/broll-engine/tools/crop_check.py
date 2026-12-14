#!/usr/bin/python3
"""Cut lines and covered text in the page camera (assets/ghcam.js) of an own-broll B-roll — before the critic.

Owner 2026-10-08 (order KGGpiYJWXHU): three of four checks before the voice went back for one more page whose
edge cut a line of text or half a button, one place per round (~4 min each). This finds every such edge at once
from the shots themselves: for each card crop (data-crop and literal cam.pan(card, [x, y, w]) calls) a card edge
cuts content when ink crosses it — text, a button, a picture — and the nearest blank rows / columns are named.
The GitHub badge on the card corner (ghcam.css: 114 px of it lie on the card) must not cover ink either.

    /usr/bin/python3 crop_check.py <broll dir>      → JSON {"problems": [...], "checked": N}
System Python: Pillow and numpy are there, the Factory venv that runs obr has neither.
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
from PIL import Image

INK = 48          # a pixel differs from the page background by more than this in some channel
BAND = 3          # px of the shot on each side of an edge
MIN_CROSS = 8     # columns (rows) where ink lies on both sides of the edge: a cut, not a touching line
GAP_ROWS = 6      # blank rows (columns) in a row that make a safe place for an edge
LINE_SHARE = 0.6  # a column (row) inked over this share of the crop is a frame line of the page, not content
LINE_NEAR = 40    # px each side of an edge: a column (row) inked through 90 % of that is a line crossing it
BADGE_ON_CARD = 114   # .ghcam-badge: 160 px at -46 px → 114 px over the card corner
BADGE_INK = 0.02      # share of ink under the badge that means it covers something


def nums(s):
    return [float(v) for v in str(s).replace(' ', '').split(',') if v != '']


class Cams(HTMLParser):
    """Roots .ghcam with their size, cards with layer size/crop and the base shot with its clip-path."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.roots, self.stack = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get('class') or '').split()
        style = a.get('style') or ''
        if tag == 'img' and self.roots and self.roots[-1]['cards'] and 'ghcam-mark' not in classes:
            card = self.roots[-1]['cards'][-1]
            if card.get('layer') and not card.get('src'):
                card['src'] = a.get('src') or ''
                m = re.search(r'clip-path\s*:\s*inset\(([^)]*)\)', style)
                card['clip'] = [float(v) for v in re.findall(r'-?[\d.]+', m.group(1))] if m else None
            return
        if tag != 'div':
            return
        if 'ghcam' in classes:
            w = re.search(r'(?<![-\w])width\s*:\s*([\d.]+)px', style)
            h = re.search(r'(?<![-\w])height\s*:\s*([\d.]+)px', style)
            self.roots.append({'id': a.get('id') or '', 'w': float(w.group(1)) if w else 0, 'h': float(h.group(1)) if h else 0,
                               'github': a.get('data-github') == 'true', 'cut_ok': 'data-cut-ok' in a, 'cards': []})
        elif 'ghcam-card' in classes and self.roots:
            self.roots[-1]['cards'].append({})
        elif 'ghcam-layer' in classes and self.roots and self.roots[-1]['cards']:
            self.roots[-1]['cards'][-1].update(layer=True, size=nums(a.get('data-size')), crop=nums(a.get('data-crop')))


def script_states(html, roots):
    """(root id, card, crop, how) for literal pans: `x = GHCam(tl, '#id' …)` then `x.pan(N, [a, b, c]`."""
    by_id = {r['id']: r for r in roots}
    out, var, nobadge = [], {}, set()
    script = ' '.join(re.findall(r'<script[^>]*>(.*?)</script>', html, re.S))
    token = re.compile(r"(\w+)\s*=\s*GHCam\(\s*\w+\s*,\s*['\"]#([\w-]+)['\"]([^)]*)\)|"
                       r"\b(\w+)\.pan\(\s*(\d+)\s*,\s*\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]")
    for m in token.finditer(script):
        if m.group(1):
            var[m.group(1)] = m.group(2)
            if re.search(r'badge\s*:\s*false', m.group(3) or ''):
                nobadge.add(m.group(2))
        elif m.group(4) in var and var[m.group(4)] in by_id:
            out.append((var[m.group(4)], int(m.group(5)), [float(m.group(k)) for k in (6, 7, 8)], 'cam.pan'))
    return out, nobadge


def gaps(blank):
    """Start/end indices of runs of at least GAP_ROWS blank lines."""
    runs, start = [], None
    for i, b in enumerate(list(blank) + [False]):
        if b and start is None:
            start = i
        elif not b and start is not None:
            if i - start >= GAP_ROWS:
                runs.append((start, i))
            start = None
    return runs


def nearest(runs, at, lo, hi):
    """The blank run closest to `at`, as the middle of that run (clamped to the shot)."""
    best = None
    for a, b in runs:
        mid = (a + b) // 2
        if lo <= mid <= hi and (best is None or abs(mid - at) < abs(best - at)):
            best = mid
    return best


class Shot:
    cache = {}

    def __init__(self, path):
        img = np.asarray(Image.open(path).convert('RGB')).astype(np.int16)
        self.h, self.w = img.shape[:2]
        self.img = img

    @classmethod
    def get(cls, path):
        if path not in cls.cache:
            cls.cache[path] = cls(path)
        return cls.cache[path]

    def ink(self, x0, y0, x1, y1):
        x0, y0, x1, y1 = (max(0, int(round(v))) for v in (x0, y0, x1, y1))
        x1, y1 = min(self.w, x1), min(self.h, y1)
        part = self.img[y0:y1, x0:x1]
        if part.size == 0:
            return np.zeros((max(0, y1 - y0), max(0, x1 - x0)), bool)
        q = (part[::4, ::4] // 8).reshape(-1, 3)   # the page background: the commonest colour (a sample is enough)
        vals, counts = np.unique(q, axis=0, return_counts=True)
        bg = vals[counts.argmax()] * 8 + 4
        return np.abs(part - bg).max(axis=2) > INK


def check_state(root, card, crop, how, problems, badge):
    size, src = card.get('size') or [], card.get('src') or ''
    if len(size) != 2 or len(crop) != 3 or not src or not root['w'] or not root['h']:
        return 0
    path = BROLL / src
    if not path.is_file():
        return 0
    shot = Shot.get(path)
    sx = shot.w / size[0]                    # data-size is the shot in its own px; a rescaled file still maps
    x, y, w = crop
    h = w * root['h'] / root['w']
    view = [x, y, x + w, y + h]              # in data-size px
    clip = card.get('clip')
    if clip:                                 # inset(top right bottom left) in the same px, CSS shorthand
        t, r, b, l = {1: lambda c: c * 4, 2: lambda c: c * 2, 3: lambda c: [c[0], c[1], c[2], c[1]]}.get(
            len(clip), lambda c: c[:4])(clip)
        vis =[max(view[0], l), max(view[1], t), min(view[2], size[0] - r), min(view[3], size[1] - b)]
    else:
        vis = view[:]
    if vis[2] <= vis[0] or vis[3] <= vis[1]:
        return 0
    X0, Y0, X1, Y1 = (v * sx for v in vis)
    ink = shot.ink(X0 - LINE_NEAR, Y0 - LINE_NEAR, X1 + LINE_NEAR, Y1 + LINE_NEAR)
    ox, oy = int(round(max(0, X0 - LINE_NEAR))), int(round(max(0, Y0 - LINE_NEAR)))
    where = f"#{root['id']} карточка {root['cards'].index(card)} ({how} [{', '.join(f'{v:g}' for v in crop)}], {Path(src).name})"
    xs, ys = slice(max(0, int(X0) - ox), int(X1) - ox), slice(max(0, int(Y0) - oy), int(Y1) - oy)
    # Frame lines of the page (table borders, a quote bar, a rule under a heading) run across the whole crop:
    # an edge may cross them, they are not text cut in half. They are left out of gaps and of crossings.
    vlines = ink[ys, :].mean(axis=0) > LINE_SHARE        # columns that are a vertical line
    hlines = ink[:, xs].mean(axis=1) > LINE_SHARE        # rows that are a horizontal line
    text_v = ink & ~vlines[None, :]
    text_h = ink & ~hlines[:, None]
    rows_blank = ~text_v[:, xs].any(axis=1)
    cols_blank = ~text_h[ys, :].any(axis=0)
    row_gaps, col_gaps = gaps(rows_blank), gaps(cols_blank)

    def cross_h(edge):                       # a horizontal edge at shot row `edge`
        e = int(round(edge)) - oy
        if e - BAND < 0 or e + BAND > ink.shape[0]:
            return 0
        near = ink[max(0, e - LINE_NEAR):e + LINE_NEAR, xs].mean(axis=0) > 0.9   # a line passing through here
        return text_v[e - BAND:e, xs].any(axis=0) & text_v[e:e + BAND, xs].any(axis=0) & ~near

    def cross_v(edge):
        e = int(round(edge)) - ox
        if e - BAND < 0 or e + BAND > ink.shape[1]:
            return 0
        near = ink[ys, max(0, e - LINE_NEAR):e + LINE_NEAR].mean(axis=1) > 0.9
        return text_h[ys, e - BAND:e].any(axis=1) & text_h[ys, e:e + BAND].any(axis=1) & ~near

    edges = [('верхний', 'y', vis[1], cross_h, row_gaps, oy), ('нижний', 'y', vis[3], cross_h, row_gaps, oy),
             ('левый', 'x', vis[0], cross_v, col_gaps, ox), ('правый', 'x', vis[2], cross_v, col_gaps, ox)]
    for name, axis, at, fn, runs, off in edges if not root['cut_ok'] else []:   # data-cut-ok: a cut on purpose
        limit = shot.h if axis == 'y' else shot.w
        if at * sx <= BAND or at * sx >= limit - BAND:   # the edge of the shot itself: nothing beyond it
            continue
        crossed = fn(at * sx)
        if isinstance(crossed, int):
            continue
        n = int(crossed.sum())
        pieces = int((np.diff(np.concatenate(([0], crossed.astype(np.int8), [0]))) == 1).sum())
        # One thin object over the edge (the end of a quote bar) is not visible; two or more (letters, both
        # borders of a button) or a wide one is a cut the critic sees.
        if n >= MIN_CROSS and (pieces >= 2 or n >= 3 * MIN_CROSS):
            safe = nearest(runs, at * sx - off, 0, ink.shape[0 if axis == 'y' else 1])
            hint = (f'ближайший просвет — {axis}≈{(safe + off) / sx:.0f}: сдвинь кадр (или закрой край clip-path) так, '
                    'чтобы край лежал в просвете' if safe is not None else
                    'просвета рядом нет: смени кадр или закрой край clip-path по ближайшему промежутку')
            problems.append({'kind': 'cut', 'where': where, 'edge': name, axis: round(at),
                             'problem': f'{name} край режет текст или элемент страницы ({n} px пересечения)',
                             'fix': hint})
    if badge:
        k = root['w'] / w                     # card px per data-size px
        under = shot.ink(X0, Y0, X0 + BADGE_ON_CARD / k * sx, Y0 + BADGE_ON_CARD / k * sx)
        if under.size and under.mean() > BADGE_INK:
            problems.append({'kind': 'badge', 'where': where, 'edge': 'значок', 'problem':
                             f'значок GitHub (угол {BADGE_ON_CARD}×{BADGE_ON_CARD} px карточки) закрывает текст страницы',
                             'fix': f'начни кадр так, чтобы левый верхний угол {BADGE_ON_CARD / k:.0f} px был пуст '
                                    '(сдвинь x/y или расширь кадр), либо GHCam(..., {badge:false})'})
    return 1


# A V frame whose largest empty band is this share of its height is laid out like S. Below the caption band
# (1410–1560) a good V frame is empty by design: 29–31 % in KGGpiYJWXHU 8.10; its chapter cards 36 %, a word
# list ending at y 1140 — 41 %, an S frame — 57–63 %.
EMPTY_SHARE = 0.40
EMPTY_DEV = 40        # a pixel of the scaled frame differs from its row's commonest colour by this: something is there


def empty_band(path):
    """The largest run of empty rows of a frame as a share of its height, and where it is (in frame px)."""
    im = Image.open(path).convert('RGB')
    small = np.asarray(im.resize((im.width // 4, im.height // 4), Image.BOX)).astype(np.int16)
    q = small // 8
    busy = np.zeros(small.shape[0], bool)
    for y in range(small.shape[0]):
        vals, counts = np.unique(q[y], axis=0, return_counts=True)
        bg = vals[counts.argmax()] * 8 + 4
        busy[y] = (np.abs(small[y] - bg).max(axis=1) > EMPTY_DEV).mean() > 0.03
    # A lone busy row is a row of the paper's dots; anything shown spans several rows.
    busy = busy & (np.roll(busy, 1) | np.roll(busy, -1))
    best, start = (0, 0, 0), None
    for y, b in enumerate(list(busy) + [True]):
        if not b and start is None:
            start = y
        elif b and start is not None:
            if y - start > best[0]:
                best = (y - start, start, y)
            start = None
    return best[0] / small.shape[0], best[1] * 4, best[2] * 4


def frames(spec):
    """[[path, label], ...] of V frames → those with a big empty band (AGENTS.md «Крупно»: V laid out like S)."""
    out = []
    for path, label in spec:
        share, y0, y1 = empty_band(path)
        if share >= EMPTY_SHARE:
            out.append({'kind': 'empty', 'where': label, 'share': round(share, 2), 'y': [y0, y1],
                        'problem': f'Однотонная зона V-кадра занимает {round(share * 100)} % высоты (y {y0}–{y1}); проверь по изображению',
                        'fix': 'эвристика не доказывает дефект: оцени назначение свободного пространства и утверждённый шаблон; правь только подтверждённую проблему'})
    return out


def main(broll):
    global BROLL
    BROLL = Path(broll)
    html = (BROLL / 'index.html').read_text(encoding='utf-8')
    parser = Cams()
    parser.feed(html)
    pans, nobadge = script_states(html, parser.roots)
    problems, checked = [], 0
    for root in parser.roots:
        for k, card in enumerate(root['cards']):
            github = root['github'] or '/github/' in (card.get('src') or '')
            badge = k == 0 and github and root['id'] not in nobadge
            checked += check_state(root, card, card.get('crop') or [], 'data-crop', problems, badge)
    by_id = {r['id']: r for r in parser.roots}
    for rid, k, crop, how in pans:
        root = by_id[rid]
        if k < len(root['cards']):
            checked += check_state(root, root['cards'][k], crop, how, problems, False)
    return {'checked': checked, 'problems': problems}


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--frames':     # crop_check.py --frames '[[path, label], ...]'
        print(json.dumps({'problems': frames(json.loads(sys.argv[2]))}, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(main(sys.argv[1]), ensure_ascii=False, indent=1))
