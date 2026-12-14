"""The video's cover as the carousel's cards cover (owner 2026-10-22: «у нас на видео старый стиль превью, не как на
каруселях — поменяй», then «внедряй вариант А» of the preview «Обложки роликов как карусели 22.10»; the 15.10 style is
gone): a cover photo of the carousels' pool (photo-packs/_pool, the covers the owner took 20.10) filling the 9:16 frame
and moved up so the heroine stands above the text, the headline in big bold lines at the bottom on a dark band, the
subline, the crab and the blog's footer — the carousel cover inside the middle 3:4 that the Instagram profile grid shows.
The text keeps off her face, the crab off all of her.
2026-10-29 the carousel's Б1 cover (owner: «карусель обновили, а превью на видео не изменили», then «внедряй А» of
«Обложки роликов как карусели Б1 29.10»): Inter Display 900, the accent line orange, the main word under the brush, the
logos as straight tiles in a row over the headline (the turned tile on the photo is gone).

    video_cover.py <job dir> [--photo <pool photo>] [--out <file.jpg>] [--dry]

Reads script/cover.json ({"lines": [{"t", "k": line|accent} ×2–4], "aside": "…", "mark": "<words of a line>" or "",
"logos": ["<file>" ×0–3]}; before 29.10 one "logo": "<file>" — a single tile; the 15.10 lines small/big/accent are read
as three lines), writes delivery/cover.jpg + delivery/cover.json and prints one JSON line. Run with the Factory's Python
(Playwright)."""
import argparse
import base64
import hashlib
import html
import json
import re
import shutil
import struct
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
PACKS = Path('/srv/video-factory/projects/carousel-mode/photo-packs')
POOL = PACKS / '_pool'
CAROUSEL_JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')
ACCOUNTS = Path('/srv/video-factory/network/accounts.json')
TPL = Path('/opt/video-factory-carousel/templates')
FONTS, GSAP, CRAB_JS = TPL / 'common' / 'fonts', TPL / 'common' / 'gsap.min.js', TPL / 'lite' / 'crab.js'

W, H = 1080, 1920
SLIDE_W, SLIDE_H = 1080, 1350        # the carousel slide: the masks' coordinates
GRID = (240, 1680)                   # the Instagram profile grid shows the middle 3:4 of a 9:16 cover
SIDE = 64                            # the headline's margins, as on the carousel cover (cards.css .cv)
HEAD = 96                            # headline px (cards.css .cv .h)
BOTTOM = 1548                        # the text block's bottom: 100 px over the footer, as the carousel's over «листай»
FOOT_BOTTOM = 1648                   # the footer at the grid's bottom, as on the carousel slide
MIN_SCALE = .71                      # a long line shrinks the headline to this share of its size, longer is an error
                                     # (.78 of Inter Tight 700 until 29.10: Inter Display 900 is ~9 % wider, same lines)
SHIFT_MAX = 560                      # the photo moves up at most this far (the carousel's 400 px of 1350, ×1.42)
HEAD_TOP = GRID[0] + 100             # her head stays this far inside the grid when the photo moves up
FADE = 370                           # the moved photo's lower edge fades into the dark band over this height
SHADE_ABOVE = 420                    # the dark shade starts this far above the text block
TILES_MAX = 3                        # logo tiles over the headline (cards.css .cv-logos, 92 px)
CRAB_PX = 10                         # crab.js grid pixel: the crab is 20 × 16 of them
CRAB_W, CRAB_H = 20 * CRAB_PX, 16 * CRAB_PX
MARGIN = 14                          # the crab no nearer to the heroine than this
FACE_MARGIN = 24                     # the text no nearer to her face than this
HEROINE_MIN = .03                    # a photo without the heroine (a still life) is no cover
CAROUSEL_DAYS = 1                    # a place of a carousel made this recently goes to the end of the turn
LIMITS = {'line': 24, 'accent': 24, 'mark': 24}
ASIDE = 70
NICK, BIO = 'demo_creator', 'блог про ИИ-инструменты\nпростым языком'

NBSP = re.compile(r'(?<![\wЀ-ӿ])([вкусоияВКУСОИЯ]|на|за|из|не|по|до|от|но|же|ли|бы|во|со|ко|об|для|без|при|про)\s+', re.U)


class Fail(Exception):
    pass


# ---------- photos and masks ----------

def png_size(p):
    with open(p, 'rb') as f:
        head = f.read(24)
    return struct.unpack('>II', head[16:24])


def rects_of(value):
    """[l, t, r, b] or a list of them."""
    if not value:
        return []
    return [value] if isinstance(value[0], (int, float)) else list(value)


def slide_mask(photo):
    """The heroine (cell rows of the pool's keepout.json without the objects.json `clear` rects) and the kept-clear
    objects + the cat, as slide rects [l, t, r, b]; the cell size."""
    keep = json.loads((POOL / 'keepout.json').read_text(encoding='utf-8'))
    objf = POOL / 'objects.json'
    obj = json.loads(objf.read_text(encoding='utf-8')) if objf.is_file() else {}
    cell = keep['cell']
    clear = rects_of((obj.get('clear') or {}).get(photo))
    her = []
    for y, x0, x1 in keep['photos'].get(photo) or []:
        if not clear:
            her.append((x0, y, x1, y + cell))
            continue
        for x in range(x0, x1, cell):
            if not any(l <= x < r and t <= y < b for l, t, r, b in clear):
                her.append((x, y, x + cell, y + cell))
    other = rects_of((obj.get('extra') or {}).get(photo))
    other += rects_of({**keep.get('cats', {}), **(obj.get('cats') or {})}.get(photo))
    return her, [tuple(r) for r in other], cell


class Photo:
    """One pool photo filling the 9:16 cover's height, cropped at the sides around the heroine; `shift` moves it up."""

    def __init__(self, name):
        self.name, self.key = name, name
        self.file = POOL / f'{name}.png'
        self.w, self.h = png_size(self.file)
        s1 = max(SLIDE_W / self.w, SLIDE_H / self.h)          # the slide shows the photo `background: center/cover`
        self.s1, self.ox, self.oy = s1, (self.w * s1 - SLIDE_W) / 2, (self.h * s1 - SLIDE_H) / 2
        self.s2 = max(W / self.w, H / self.h)
        self.fw, self.fh = self.w * self.s2, self.h * self.s2
        her, other, cell = slide_mask(name)
        self.cell = cell * self.s2 / self.s1
        self.her = [self.full(r) for r in her]
        self.other = [self.full(r) for r in other]
        area = sum((r - l) * (b - t) for l, t, r, b in self.her)
        self.share = area / (W * H)
        self.left = self.crop_left()
        self.shift = 0

    def full(self, r):
        """A slide rect → the photo scaled to the cover's height (before the side crop)."""
        l, t, rr, b = r
        k = self.s2 / self.s1
        return ((l + self.ox) * k, (t + self.oy) * k, (rr + self.ox) * k, (b + self.oy) * k)

    def crop_left(self):
        """The heroine in the middle; all of her inside when she fits."""
        span = self.fw - W
        if not self.her or span <= 0:
            return max(0.0, span / 2)
        area = sum((r - l) * (b - t) for l, t, r, b in self.her)
        cx = sum((l + r) / 2 * (r - l) * (b - t) for l, t, r, b in self.her) / area
        left = min(max(cx - W / 2, 0), span)
        lo, hi = min(r[0] for r in self.her), max(r[2] for r in self.her)
        if hi - lo <= W - 40:
            left = min(max(left, hi - (W - 20)), lo - 20)
        return min(max(left, 0), span)

    @property
    def top(self):
        """The photo's top on the cover (negative: above the frame)."""
        return -(self.fh - H) / 2 - self.shift

    def place(self, rects):
        return [(l - self.left, t + self.top, r - self.left, b + self.top) for l, t, r, b in rects]

    def mask(self):
        """Cover rects the crab keeps off."""
        return self.place(self.her + self.other)

    def figure(self):
        """(top, bottom) of all of her on the photo before the shift."""
        ys = [r[1] for r in self.her], [r[3] for r in self.her]
        return min(ys[0]) - (self.fh - H) / 2, max(ys[1]) - (self.fh - H) / 2

    def face(self):
        """Her face as cover rects — the top band of her mask (the upper 22.5 % of her height) with one cell around,
        as the carousel's card_face: the headline lies on the dark shade over her body, never over her face."""
        top, bottom = min(r[1] for r in self.her), max(r[3] for r in self.her)
        band, c = top + (bottom - top) * .225, self.cell
        return self.place([(l - c, t - c, r + c, b + c) for l, t, r, b in self.her if t < band])


def hits(box, rects, margin=MARGIN):
    l, t, r, b = box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin
    return any(l < rr and ll < r and t < bb and tt < b for ll, tt, rr, bb in rects)


def overlap(a, b, margin=0):
    return a[0] - margin < b[2] and b[0] - margin < a[2] and a[1] - margin < b[3] and b[1] - margin < a[3]


# ---------- the turn of photos ----------

def account_card(job):
    account = job.get('account')
    if not account or not ACCOUNTS.is_file():
        return {}
    try:
        data = json.loads(ACCOUNTS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    items = data.get('accounts', data) if isinstance(data, dict) else data
    for a in items if isinstance(items, list) else items.values() if isinstance(items, dict) else []:
        if isinstance(a, dict) and a.get('id') == account:
            return a
    return {}


def pool_key(photo):
    """A cover.json photo: the pool's «pack--photo», the 15.10 covers' «pack/photo»."""
    return str(photo or '').replace('/', '--', 1)


def used_photos(jobs, skip):
    """How often each photo was a video cover (test orders and this order do not count)."""
    used = {}
    for f in jobs.glob('*/delivery/cover.json'):
        slug = f.parents[1].name
        if slug.startswith('selftest-') or slug == skip:
            continue
        try:
            p = pool_key(json.loads(f.read_text(encoding='utf-8')).get('photo'))
        except (OSError, ValueError):
            continue
        used[p] = used.get(p, 0) + 1
    return used


def recent_carousel_places():
    """Places of the carousels made within CAROUSEL_DAYS: today's video does not repeat today's carousel's place."""
    out, since = set(), time.time() - CAROUSEL_DAYS * 86400
    for f in CAROUSEL_JOBS.glob('*/job.json'):
        if f.parent.name.startswith('selftest-'):
            continue
        try:
            if f.stat().st_mtime < since:
                continue
            data = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if data.get('photo_pack') == POOL.name:
            out |= {str(data.get(k) or '').split('--')[0] for k in ('cover_photo', 'cta_photo')} - {''}
        elif isinstance(data.get('photo_pack'), str):
            out.add(data['photo_pack'])
    return out


def turn(job, d):
    """The pool's covers (owner 20.10: «бери все обложки и концовки, включай пул»): the least used photo of the least
    used place first; a place of today's carousel last."""
    slug = d.name
    pool = json.loads((POOL / 'pool.json').read_text(encoding='utf-8'))
    if POOL.name != '_pool' and not pool.get('ready'):  # a new heroine's pool before the owner's «да»
        raise Fail(f'пул фото героини {POOL.name} ещё не включён')
    places = account_card(job).get('photo_packs') or '*'
    covers = [e for e in pool.get('covers') or [] if not e.get('off') and (places == '*' or e['place'] in places)
              and (POOL / f'{e["photo"]}.png').is_file()]
    used, recent = used_photos(d.parent, slug), recent_carousel_places()
    by_place = {}
    for key, n in used.items():
        by_place[key.split('--')[0]] = by_place.get(key.split('--')[0], 0) + n
    seed = lambda k: hashlib.sha1(f'{slug}/{k}'.encode()).hexdigest()   # noqa: E731 — a stable shuffle per order
    return [e['photo'] for e in sorted(covers, key=lambda e: (e['place'] in recent, used.get(e['photo'], 0),
                                                              by_place.get(e['place'], 0), seed(e['photo'])))]


# ---------- layout ----------

def text(v):
    return NBSP.sub(lambda m: m.group(1) + '&nbsp;', html.escape(str(v), quote=False))


def words(v, cls=''):
    return ' '.join(f'<span class="w {cls}">{text(w)}</span>' for w in str(v).split())


def sub_html(v):
    """The subline: **bold** in white, as the carousel's Б1 aside."""
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text(v))


def mark_re(mark):
    return re.compile(rf'(?<![\wЀ-ӿ]){re.escape(str(mark).strip())}(?![\wЀ-ӿ])', re.I)


BRUSH_SVG = ('<svg class="brush" viewBox="0 0 400 24" preserveAspectRatio="none"><path d="M6 15C90 7 230 5 394 10"/>'
             '<path class="thin" d="M30 20C140 14 260 13 370 16"/></svg>')


def marked(value, mark, cls=''):
    """The words of value with the part equal to mark under the brush (the carousel's Б1)."""
    m = mark_re(mark).search(value) if str(mark or '').strip() else None
    if not m:
        return words(value, cls)
    before, inner, after = value[:m.start()].strip(), m.group(0), value[m.end():].strip()
    return ((words(before, cls) + ' ' if before else '') + f'<span class="u">{words(inner, cls)}{BRUSH_SVG}</span>'
            + (' ' + words(after, cls) if after else ''))


def auto_mark(lines):
    """The main word when cover.json has none: the first product name of the headline (Latin words)."""
    for x in lines:
        m = re.search(r'(?<![\wЀ-ӿ])[A-Za-z][A-Za-z0-9.+-]*(?:\s+[A-Z][A-Za-z0-9.+-]*)?', x['t'])
        if m:
            return m.group(0).rstrip('.')
    return ''


FONT_FACES = ''.join(
    f"@font-face{{font-family:IT;src:url('fonts/inter-tight-{sub}-{w}-normal.woff2') format('woff2');font-weight:{w};"
    f"unicode-range:{rng}}}"
    for w in (400, 500, 700) for sub, rng in (('cyrillic', 'U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116'),
                                              ('latin', 'U+0000-00FF,U+0131,U+0152-0153,U+2000-206F'))) + (
    "@font-face{font-family:IV;src:url('fonts/inter-opsz-cyrillic.woff2') format('woff2');font-weight:100 900;"
    "unicode-range:U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}"
    "@font-face{font-family:IV;src:url('fonts/inter-opsz-latin.woff2') format('woff2');font-weight:100 900;"
    "unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+2000-206F,U+20AC,U+2122,U+2190-2199}")

# the carousel's Б1 cover (carousel.css + cards.css 27.10), on the 9:16 frame
CSS = FONT_FACES + """
:root{--milk:#f5f0e6;--acc:#f2561d}
*{box-sizing:border-box}
html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#160e08}
body{font-family:IV,IT,sans-serif;font-optical-sizing:auto;-webkit-font-smoothing:antialiased}
#root{position:relative;width:100%;height:100%;overflow:hidden}
.photo{position:absolute;filter:brightness(.9) contrast(1.05)}
.shade{position:absolute;left:0;right:0;bottom:0;pointer-events:none;
  background:linear-gradient(180deg,rgba(22,14,8,0) 0%,rgba(22,14,8,.6) 27%,rgba(22,14,8,.9) 50%,rgba(22,14,8,.97) 100%)}
.shade.solid{background:linear-gradient(180deg,rgba(22,14,8,0) 0%,rgba(22,14,8,.55) 30%,rgba(22,14,8,.92) 55%,#160e08 75%)}
.cv{position:absolute;left:64px;right:64px}
.cv .h{position:relative;white-space:normal;font-weight:900;line-height:.98;letter-spacing:-.035em;color:var(--milk);
  text-shadow:0 2px 24px rgba(10,6,3,.35)}
.ln{display:block;width:max-content;white-space:nowrap}
.h .w{display:inline-block}
.h .ac{color:var(--acc)}
.u{position:relative;display:inline-block;white-space:nowrap}
.brush{position:absolute;left:-2%;width:104%;bottom:-.13em;height:.22em;overflow:visible;pointer-events:none}
.brush path{fill:none;stroke:var(--acc);stroke-width:8;stroke-linecap:round}
.brush path.thin{stroke-width:4}
.cv-logos{display:flex;gap:14px;margin-bottom:34px}
.cv-logos span{width:92px;height:92px;border-radius:24px;background:#fff;display:flex;align-items:center;justify-content:center;
  box-shadow:0 14px 26px -12px rgba(0,0,0,.6)}
.cv-logos span.dark{background:#1b1714}
.cv-logos img{width:62px;height:62px;object-fit:contain;border-radius:12px}
.cv-sub{margin-top:28px;font-weight:450;font-size:38px;line-height:1.2;letter-spacing:-.01em;color:rgba(255,255,255,.88);
  text-shadow:0 1px 12px rgba(10,6,3,.4)}
.cv-sub b{font-weight:750;color:#fff}
.foot{position:absolute;left:46px;right:46px;display:flex;justify-content:space-between;align-items:flex-end;
  font-family:IT,sans-serif;font-weight:400;font-size:21px;line-height:1.08;letter-spacing:-.01em;color:var(--milk);
  text-shadow:0 1px 8px rgba(0,0,0,.45)}
"""

# the logo's real mark inside its file: a square file with a small mark gets scaled up; a light mark gets a dark tile
LOGO_JS = """async (src) => {
  const img = new Image(); img.src = src; await img.decode();
  const n = 96, c = document.createElement('canvas'); c.width = c.height = n;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0, n, n);
  const d = g.getImageData(0, 0, n, n).data;
  // the mark = opaque pixels that are not white (a white plate or circle around a mark melts into the white tile);
  // a logo that is all white-ish (a white mark on transparent) needs the dark tile and is measured by its opaque pixels
  const box = () => ({l: n, t: n, r: -1, b: -1});
  const grow = (q, x, y) => { q.l = Math.min(q.l, x); q.t = Math.min(q.t, y); q.r = Math.max(q.r, x); q.b = Math.max(q.b, y); };
  const ink = box(), all = box();
  let opaque = 0, marks = 0;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const i = (y * n + x) * 4;
    if (d[i + 3] <= 128) continue;
    opaque++; grow(all, x, y);
    if (0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2] < 225) { marks++; grow(ink, x, y); }
  }
  const light = opaque > 0 && marks < opaque * 0.03;
  const q = light || marks === 0 ? all : ink;
  return {light, w: q.r < 0 ? 1 : (q.r - q.l + 1) / n, h: q.r < 0 ? 1 : (q.b - q.t + 1) / n};
}"""

# the text block as laid: each line's width, the headline's and the block's box
MEASURE_JS = """() => {
  const r = e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; };
  return {lines: [...document.querySelectorAll('.cv .ln')].map(e => e.getBoundingClientRect().width),
          head: r(document.querySelector('.cv .h')), block: r(document.querySelector('.cv'))};
}"""


def logo_scale(info):
    """The mark ≈ 62 % of the tile across its longer side, a wide low mark up to 82 % of the tile's width
    (Fish Audio's thin bars in a square file were a speck at 64 %, the preview needed ×1.6)."""
    box = 62 / 92  # the img's share of the tile (CSS .cv-logos)
    return round(min(1.8, max(1.0, min(.82 / (box * max(info['w'], .05)), .62 / (box * max(info['h'], .05))))), 2)


def block_html(lines, aside, size, bottom, mark='', tiles=()):
    """tiles: [(src, dark, scale)] — the carousel's Б1 logo tiles over the headline."""
    at = next((i for i, x in enumerate(lines) if mark and mark_re(mark).search(x['t'])), -1)
    head = ''.join(f'<span class="ln">{marked(x["t"], mark if i == at else "", "ac" if x["k"] == "accent" else "")}</span>'
                   for i, x in enumerate(lines))
    sub = f'<div class="cv-sub">{sub_html(aside)}</div>' if aside else ''
    row = ''.join(f'<span class="{"dark" if dark else ""}"><img src="{src}"'
                  + (f' style="transform:scale({scale:.2f})"' if scale > 1.01 else '') + '></span>'
                  for src, dark, scale in tiles)
    row = f'<div class="cv-logos">{row}</div>' if row else ''
    return (f'<div class="cv" style="bottom:{H - bottom}px">{row}<div class="h" style="font-size:{size}px">{head}</div>'
            f'{sub}</div>')


def foot_html(brand, bottom):
    bio = html.escape(brand['bio'], quote=False).replace('\n', '<br>')
    return (f'<div class="foot" style="bottom:{H - bottom}px"><span>{bio}</span>'
            f'<span>@{html.escape(brand["nick"], quote=False)}</span></div>')


def page(photo, block, foot, block_top, crab=None):
    fade = f'linear-gradient(180deg,#000 calc(100% - {FADE}px),transparent)'
    mask = f'-webkit-mask-image:{fade};mask-image:{fade};' if photo.shift else ''
    out = [f'<img class="photo" src="photo.png" style="left:{-photo.left:.1f}px;top:{photo.top:.1f}px;'
           f'width:{photo.fw:.1f}px;height:{photo.fh:.1f}px;{mask}">',
           f'<div class="shade{" solid" if photo.shift else ""}" style="top:{max(0, block_top - SHADE_ABOVE)}px"></div>',
           block, foot]
    script = ''
    if crab:
        out.append('<div id="crab"></div>')
        script = (f"<script src='gsap.min.js'></script><script src='crab.js'></script><script>"
                  f"const tl=gsap.timeline({{paused:true}});Crab(tl,'#crab',{{x:{crab[0]},y:{crab[1]},px:{CRAB_PX},"
                  f"color:'coral',view:'front'}});tl.seek(0.05);</script>")
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div id="root">'
            + '\n'.join(out) + f'</div>{script}</body></html>')


def load_lines(d):
    data = json.loads((d / 'script' / 'cover.json').read_text(encoding='utf-8'))
    lines = [{'t': str(l.get('t') or '').strip(), 'k': 'accent' if l.get('k') == 'accent' else 'line'}
             for l in data.get('lines') or []]   # the 15.10 small / big lines are lines too
    aside = str(data.get('aside') or '').strip()
    errors = []
    if not 2 <= len(lines) <= 4 or sum(l['k'] == 'accent' for l in lines) != 1:
        errors.append('нужно 2–4 строки, ровно одна из них accent')
    for i, l in enumerate(lines, 1):
        if not l['t']:
            errors.append(f'строка {i} пустая')
        elif len(l['t']) > LIMITS[l['k']]:
            errors.append(f'строка {i} «{l["t"]}» — {len(l["t"])} знаков, можно до {LIMITS[l["k"]]}')
    if len(aside) > ASIDE:
        errors.append(f'подпись — {len(aside)} знаков, можно до {ASIDE}')
    for i, t_ in enumerate([l['t'] for l in lines] + [aside], 1):
        if re.search(r'донор|в ролике|автор ролика', t_, re.I):
            errors.append(f'{"подпись" if i > len(lines) else f"строка {i}"}: про донора на обложке не пишем')
    # the main word under the brush: the agent's (since 29.10), else the first product name of the headline
    mark = str(data.get('mark') or '').strip() if 'mark' in data else auto_mark(lines)
    if mark and not any(mark_re(mark).search(l['t']) for l in lines):
        errors.append(f'главного слова «{mark}» нет целиком ни в одной строке')
    logos = data.get('logos') if isinstance(data.get('logos'), list) else [data.get('logo')]
    logos = [str(x) for x in logos if x]
    if len(logos) > TILES_MAX:
        errors.append(f'логотипов {len(logos)}, можно до {TILES_MAX}')
    if errors:
        raise Fail('; '.join(errors))
    return lines, aside, mark, logos


def logo_file(d, name):
    """The agent's choice: a file of the order's broll/assets/logos or of the library's kit/logos."""
    if not name:
        return None
    for base in (d / 'broll' / 'assets' / 'logos', Path('/srv/video-factory/projects/own-broll-mode/library/kit/logos')):
        p = base / Path(name).name
        if p.is_file():
            return p
    raise Fail(f'нет логотипа {name}')


def data_uri(p):
    kind = {'.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
            '.webp': 'image/webp'}.get(p.suffix.lower(), 'image/png')
    return f'data:{kind};base64,' + base64.b64encode(p.read_bytes()).decode()


def fit_photo(photo, block_top):
    """The shift that stands her above the text, as the carousel's cover_card_place: by what clears all of her, at
    most SHIFT_MAX, her head HEAD_TOP inside the frame, on the mask's cells; True when the text then keeps off her face."""
    if not photo.her:
        return False
    top, bottom = photo.figure()
    shift = max(0, min(bottom + 20 - block_top, top - HEAD_TOP, SHIFT_MAX))
    photo.shift = int(shift - shift % photo.cell)
    return not any(f[3] + FACE_MARGIN > block_top and f[0] < W - SIDE and f[2] > SIDE for f in photo.face())


def place_crab(photo, busy, block_top):
    """Standing on the headline (its logo tiles), on the dark shade (passers-by are not in the pool's masks: higher up
    he stood on a stranger's face), then the edges and anywhere above the text."""
    cands = [(x, block_top - 8 - CRAB_H) for x in range(W - 40 - CRAB_W, 39, -20)]
    low = block_top - 24 - CRAB_H
    cands += [(W - 40 - CRAB_W, y) for y in range(low, 600, -20)]                   # the right edge, low first
    cands += [(40, y) for y in range(low, 600, -20)]                                # the left edge
    cands += [(x, y) for y in range(low, GRID[0] + 20, -40) for x in range(80, W - CRAB_W - 40, 40)]
    for mask in (photo.mask(), photo.place(photo.her)):
        for x, y in cands:
            box = (x, y, x + CRAB_W, y + CRAB_H)
            on_head = box[3] == block_top - 8
            if (box[1] < GRID[0] + 20 or (box[3] > block_top - 20 and not on_head) or hits(box, mask)
                    or any(overlap(box, b, 24) for b in busy[on_head:])):
                continue
            return x, y
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('--photo')
    ap.add_argument('--out')
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    d = Path(a.job) if '/' in a.job else JOBS / a.job
    try:
        print(json.dumps(make(d, a.photo, a.out, a.dry), ensure_ascii=False))
        return 0
    except Fail as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
        return 1


def make(d, only=None, out=None, dry=False):
    global POOL
    from playwright.sync_api import sync_playwright
    job = json.loads((d / 'job.json').read_text(encoding='utf-8'))
    lines, aside, mark, logos = load_lines(d)
    card = account_card(job)
    own = card.get('photo_pool')  # owner 26.10: a new heroine's account — the covers of her own pool
    if isinstance(own, str) and re.fullmatch(r'_pool(-[a-z0-9]{2,20})?', own) and (PACKS / own / 'pool.json').is_file():
        POOL = PACKS / own
    brand = {'nick': card.get('nick') or NICK, 'bio': card.get('bio') or BIO}
    tile_paths = [logo_file(d, x) for x in logos]
    order = [pool_key(only)] if only else turn(job, d)
    bottom = BOTTOM
    work = Path(tempfile.mkdtemp(prefix='cover-', dir='/tmp'))
    try:
        shutil.copytree(FONTS, work / 'fonts')
        shutil.copy(GSAP, work / 'gsap.min.js')
        shutil.copy(CRAB_JS, work / 'crab.js')
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            pg = browser.new_page(viewport={'width': W, 'height': H})

            def show(html_):
                (work / 'p.html').write_text(html_, encoding='utf-8')
                pg.goto((work / 'p.html').as_uri())
                pg.evaluate('document.fonts.ready')

            tiles = []   # the logo tiles over the headline, as on the carousel's Б1 cover
            for p in tile_paths:
                info = pg.evaluate(LOGO_JS, data_uri(p))
                tiles.append((data_uri(p), bool(info['light']), logo_scale(info)))
            # 1. the headline as wide as the widest line allows (the carousel's data-fitw), longer is the writer's to shorten
            size = HEAD
            for _ in range(3):
                show(f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div id="root">'
                     + block_html(lines, aside, size, bottom, mark, tiles) + '</div></body></html>')
                m = pg.evaluate(MEASURE_JS)
                widest = max(m['lines'])
                if widest <= W - 2 * SIDE + .5:
                    break
                size = int(size * (W - 2 * SIDE) / widest)
            if size < HEAD * MIN_SCALE or widest > W - 2 * SIDE + .5:
                long_ = max(range(len(lines)), key=lambda i: m['lines'][i])
                raise Fail(f'строка {long_ + 1} «{lines[long_]["t"]}» не помещается в ширину кадра — сократи')
            block_top = int(m['block'][1])
            if block_top < GRID[0] + 360:
                raise Fail('текст обложки слишком высокий — сократи подпись или строку')
            # 2. the first photo of the turn where she stands above the text, her face clear of it
            chosen = None
            for name in order:
                try:
                    photo = Photo(name)
                except (OSError, ValueError, KeyError):
                    continue
                if not only and photo.share < HEROINE_MIN:
                    continue
                if fit_photo(photo, block_top) or only:
                    chosen = photo
                    break
            if not chosen:
                raise Fail('ни на одном фото пула текст не встаёт мимо лица героини — сократи строки')
            photo = chosen
            text_box = (SIDE, block_top, W - SIDE, bottom)
            crab = place_crab(photo, [text_box], block_top)
            record = {'ok': True, 'style': 'cards-b1', 'photo': photo.key, 'crop_left': round(photo.left),
                      'shift': photo.shift, 'size': size, 'block': [SIDE, block_top, W - SIDE, bottom],
                      'lines': lines, 'aside': aside, 'mark': mark, 'logos': [str(p) for p in tile_paths],
                      'logo_scale': [t[2] for t in tiles], 'crab': list(crab) if crab else None,
                      'face_clear': fit_photo(photo, block_top) if only else True,
                      'made_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
            if dry:
                browser.close()
                return record
            shutil.copy(photo.file, work / 'photo.png')
            show(page(photo, block_html(lines, aside, size, bottom, mark, tiles), foot_html(brand, FOOT_BOTTOM), block_top,
                      crab))
            pg.wait_for_timeout(250)
            target = Path(out) if out else d / 'delivery' / 'cover.jpg'
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.stem + '.tmp.jpg')
            pg.screenshot(path=str(tmp), type='jpeg', quality=92)
            browser.close()
        if tmp.stat().st_size > 8_000_000:
            raise Fail('обложка больше 8 МБ')
        tmp.replace(target)
        record['file'] = str(target)
        if not out:
            (d / 'delivery' / 'cover.json').write_text(json.dumps(record, ensure_ascii=False, indent=1) + '\n',
                                                       encoding='utf-8')
        return record
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
