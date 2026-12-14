"""Side margins for phones (owner 2026-10-29: Alisa's Short on his phone had the crab and the right edge of the card
cut off; preview «Поля Shorts» → «Вноси А»). YouTube on a ~20:9 screen fills the height and crops ~50 px of the 1080
on each side; the crab lived in a pocket at x 0–250 and cards/windows reached 20–30 px from the edge.

Variant А: the crab keeps its size and steps into x 80–1000; each scene's content is shifted, or scaled about its
centre just enough, into x 80–1000; what stood beside the crab in its rows (S: the card right of it) stays beside it,
what the crab stood on stays under it. Scenes that already fit are not touched. A scene drawn on a full-frame plate (the gift ending) keeps the plate; its children
are fitted one by one. A full-frame recording is left as it is (losing its edges is harmless).

    FACTORY_PY safe_fit.py <job dir>          → JSON {"ok", "scenes": {...}, "changed": [...]}; index.html in place
    FACTORY_PY safe_fit.py <job dir> --strip  → the index without the block

Runs on the retimed index right before `obr broll-render` (lite.py finish). The block is stripped and measured anew
each time, so a second run gives the same file. Measuring: every non-A scene is shot every 0.3 s twice — its own
elements without the crab, and the crab layer alone (other root children display:none, transparent page); opaque
pixels plus the clipped rects of visible <video>/<img> give the boxes (S: only above y 960 — the presenter covers the
rest). Applying: CSS `scale`/`translate` on the scene's root elements (HyperFrames never animates a .clip, so nothing
overrides them); the crab layer follows the active scene through CSS variables tweened over 0.3 s at the boundaries;
plate children go into plate-sized wrappers (the gift ending's own tweens animate their scale).
"""
import base64
import json
import re
import sys
from pathlib import Path

SCALE = 0.5            # shots at 540×960; boxes in 1080×1920
STEP = 0.3             # s between samples inside a scene
EDGE = 0.35            # s skipped at both scene ends (cuts, the crab walking between pockets)
ALPHA = 40
L, R = 80, 1000        # the safe columns: ~50 px cut per side on a 20:9 phone + reserve for taller screens
S_BOTTOM = 960         # S: the presenter covers y 960–1920
GAP = 24               # px kept between the crab and the content beside it in its rows (the old gap, ≤ 80)
MIN_SCALE = 0.75       # below this the room beside the crab is given up: only the margins are kept

CSS_RE = re.compile(r'<style id="safe-fit">.*?</style>\n?', re.S)
JS_RE = re.compile(r'[ \t]*/\* BEGIN safe-fit \*/.*?/\* END safe-fit \*/\n?', re.S)
TL_RE = re.compile(r'\n([ \t]*)CUTS\.apply\(tl\);|\n([ \t]*)window\.__timelines\[[\'"]main[\'"]\]\s*=\s*tl;')

HIDE = """(keep) => {
  for (const el of document.querySelectorAll('#root > *')) {
    if (el.dataset.sfDisp === undefined) el.dataset.sfDisp = el.style.display || '';
    el.style.display = keep.includes(el.id) ? el.dataset.sfDisp : 'none';
  }
  for (const el of [document.documentElement, document.body, document.querySelector('#root')]) el.style.background = 'transparent';
}"""

CHILDREN = """() => [...document.querySelectorAll('#root > *')].map(el => ({
  id: el.id, left: el.offsetLeft, top: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight}))"""

SEEK = """(t) => { const tl = window.__timelines && window.__timelines.main; if (!tl) return false; tl.seek(t, false); return true; }"""

MEDIA = """(keep) => {
  const out = [];
  const eff = el => { let o = 1; for (let e = el; e && e !== document.body; e = e.parentElement) {
    const cs = getComputedStyle(e); if (cs.display === 'none' || cs.visibility === 'hidden') return 0; o *= +cs.opacity; } return o; };
  const clipped = el => { const r = el.getBoundingClientRect(); let b = [r.left, r.top, r.right, r.bottom];
    for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
      const cs = getComputedStyle(e); if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue;
      const q = e.getBoundingClientRect(); b = [Math.max(b[0], q.left), Math.max(b[1], q.top), Math.min(b[2], q.right), Math.min(b[3], q.bottom)]; }
    return b; };
  for (const id of keep) { const root = document.getElementById(id); if (!root) continue;
    for (const m of root.querySelectorAll('video, img')) { if (eff(m) < 0.05) continue;
      const b = clipped(m); if (b[2] - b[0] < 4 || b[3] - b[1] < 4) continue;
      out.push(b); }
    if (root.matches('video, img') && eff(root) >= 0.05) out.push(clipped(root)); }
  return out;
}"""

PLATE = """(sid) => {
  const scene = document.getElementById(sid);
  const full = e => e.offsetWidth >= 1070 && e.offsetHeight >= 1800;
  const media = e => e.matches('video, img') || [...e.querySelectorAll('video, img')].some(full);
  const plate = [...scene.querySelectorAll('[id]')].find(e => full(e) && e.children.length && !media(e));
  if (!plate) return null;
  const p = plate.getBoundingClientRect();
  const kids = [...plate.children].map((c, k) => {
    if (media(c) && full(c)) return null;
    let r = c.getBoundingClientRect();
    if (c.offsetWidth >= 1070) { const g = document.createRange(); g.selectNodeContents(c); r = g.getBoundingClientRect(); }
    if (r.width < 2 || r.height < 2) return null;
    return {sel: '#' + plate.id + ' > :nth-child(' + (k + 1) + ')',
            box: [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]};
  }).filter(Boolean);
  return {id: plate.id, kids, left: Math.round(p.left), top: Math.round(p.top)};
}"""

BOX = """async ([url, ymax, b0, b1]) => {
  const img = new Image(); img.src = url; await img.decode();
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, c.width, c.height).data;
  let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1, n = 0, bx0 = 1e9, bx1 = -1;
  const H = Math.min(c.height, ymax);
  for (let y = 0; y < H; y++) for (let x = 0; x < c.width; x++) {
    if (d[(y * c.width + x) * 4 + 3] > %d) { n++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (y >= b0 && y < b1) { if (x < bx0) bx0 = x; if (x > bx1) bx1 = x; } }
  }
  return n ? {x0, y0, x1: x1 + 1, y1: y1 + 1, n, band: bx1 >= 0 ? [bx0, bx1 + 1] : null} : {n: 0};
}""" % ALPHA


def strip(html):
    return JS_RE.sub('', CSS_RE.sub('', html))


def samples(a, b):
    lo, hi = a + EDGE, b - EDGE
    if hi <= lo:
        return [round((a + b) / 2, 3)]
    n = max(1, int((hi - lo) / STEP) + 1)
    return [round(lo + (hi - lo) * k / max(1, n - 1), 3) if n > 1 else round(lo, 3) for k in range(n)]


def union(a, b):
    return b if not a else [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def shoot(page, calc, keep, times, ymax, media=True, band=None):
    """Union box of what `keep` draws; with band (y0, y1) also the x extent of it inside those rows."""
    page.evaluate(HIDE, keep)
    box, bx = None, None
    b0, b1 = band or (0, 0)
    for at in times:
        page.evaluate(SEEK, at)
        png = page.screenshot(omit_background=True)
        r = calc.evaluate(BOX, ['data:image/png;base64,' + base64.b64encode(png).decode(), int(ymax * SCALE),
                                int(b0 * SCALE), int(b1 * SCALE)])
        if r['n']:
            box = union(box, [round(v / SCALE) for v in (r['x0'], r['y0'], r['x1'], r['y1'])])
            if r['band']:
                bx = union(bx, [round(r['band'][0] / SCALE), 0, round(r['band'][1] / SCALE), 0])
        if media:
            for m in page.evaluate(MEDIA, keep):
                m = [max(0, m[0]), max(0, m[1]), min(1080, m[2]), min(ymax, m[3])]
                if m[2] > m[0] and m[3] > m[1]:
                    box = union(box, [round(v) for v in m])
                    if m[1] < b1 and m[3] > b0:
                        bx = union(bx, [round(m[0]), 0, round(m[2]), 0])
    return box, bx and [bx[0], bx[2]]


def measure(d, index):
    from playwright.sync_api import sync_playwright
    plan = json.loads((d / 'script' / 'lite-plan.json').read_text(encoding='utf-8'))
    tr = json.loads((d / 'broll' / 'timing-resolved.json').read_text(encoding='utf-8'))
    scenes = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 1080, 'height': 1920}, device_scale_factor=SCALE)
        page = ctx.new_page()
        page.add_init_script('window.__timelines = window.__timelines || {};')
        page.goto(index.resolve().as_uri(), wait_until='load')
        for _ in range(60):  # wait_for_function polls on rAF, which this page never runs here
            if page.evaluate('() => !!(window.__timelines && window.__timelines.main)'):
                break
            page.wait_for_timeout(500)
        else:
            raise RuntimeError('таймлайн main не появился')
        kids = page.evaluate(CHILDREN)
        calc = ctx.new_page()
        for s in plan['scenes']:
            sid, mode = s['id'], s['mode']
            t = tr['scenes'].get(sid)
            if not t or mode == 'A':
                continue
            elems = [dict(k, full=k['id'] != sid and k['w'] >= 1070 and k['h'] >= 1800)
                     for k in kids if k['id'] == sid or k['id'].startswith(sid + '-')]
            keep = [k['id'] for k in elems if not k['full']]
            ymax = S_BOTTOM if mode == 'S' else 1920
            times = samples(t['start'], t['end'])
            crab, _ = shoot(page, calc, ['crab-layer'], times, ymax, media=False)
            box, band = shoot(page, calc, keep, times, ymax, band=crab and (crab[1], crab[3]))
            plate = None
            if box and box[0] <= 2 and box[2] >= 1078 and box[1] <= 2 and box[3] >= ymax - 2:
                page.evaluate(HIDE, keep)
                page.evaluate(SEEK, round(t['end'] - 0.4, 3))
                plate = page.evaluate(PLATE, sid)
            scenes[sid] = {'mode': mode, 'start': t['start'], 'end': t['end'], 'box': box, 'crab': crab,
                           'band': band, 'plate': plate, 'elems': elems}
        browser.close()
    return scenes


def fit_range(box, lo, hi):
    """(scale, dx, origin x) putting box x0..x1 inside lo..hi with the least change."""
    x0, x1 = box[0], box[2]
    if x0 >= lo and x1 <= hi:
        return 1.0, 0.0, 540.0
    w = x1 - x0
    if w <= hi - lo:
        return 1.0, float(lo - x0 if x0 < lo else hi - x1), 540.0
    cx = (x0 + x1) / 2
    return round((hi - lo) / w, 4), round((lo + hi) / 2 - cx, 1), round(cx, 1)


def fit_beside(box, band, crab, cdx):
    """x' = a + s·x for the content: the box inside L..R and, when the content in the crab's rows stood beside the
    crab (not under it), that part still beside the crab after it stepped in by cdx. The largest scale, then the
    smallest shift from scaling about the centre. Returns (s, dx, origin x)."""
    x0, x1 = box[0], box[2]
    s = min(1.0, (R - L) / (x1 - x0))
    lo, hi = L - s * x0, R - s * x1
    if crab and band:
        if (crab[0] + crab[2]) / 2 < 540 and band[0] >= crab[2] - 10:
            c = crab[2] + cdx + min(max(GAP, band[0] - crab[2]), 80)
            if x1 > band[0]:
                s = min(s, (R - c) / (x1 - band[0]))
            lo, hi = max(L - s * x0, c - s * band[0]), R - s * x1
        elif (crab[0] + crab[2]) / 2 >= 540 and band[1] <= crab[0] + 10:
            c = crab[0] + cdx - min(max(GAP, crab[0] - band[1]), 80)
            if band[1] > x0:
                s = min(s, (c - L) / (band[1] - x0))
            lo, hi = L - s * x0, min(R - s * x1, c - s * band[1])
    s = int(s * 10000) / 10000   # down: rounding never pushes past a margin
    cx = (x0 + x1) / 2
    a = min(max((1 - s) * cx, lo), hi) if lo <= hi else lo
    dx = round(a - (1 - s) * cx, 1)
    return (1.0, 0.0, 540.0) if s == 1.0 and abs(dx) < 0.5 else (s, dx, round(cx, 1))


def plan_scene(sc):
    """content (s, dx, ox, oy) and crab dx of one scene; None content = leave the scene as it is."""
    box, crab = sc['box'], sc['crab']
    cdx = 0.0
    if crab:
        if crab[0] < L:
            cdx = float(L - crab[0])
        elif crab[2] > R:
            cdx = float(R - crab[2])
    full = box and box[0] <= 2 and box[2] >= 1078
    if not box or sc['plate'] or full:
        return None, cdx
    s, dx, ox = fit_beside(box, sc.get('band'), crab, cdx)
    if s < MIN_SCALE:   # making room beside the crab would shrink the scene too much: fit the margins only
        s, dx, ox = fit_beside(box, None, crab, cdx)
    return (s, dx, ox, round((box[1] + box[3]) / 2, 1)), cdx


def block(scenes, has_head):
    css, frames, wraps, report = [], [], [], {}
    for sid, sc in scenes.items():
        content, cdx = plan_scene(sc)
        row = {'box': sc['box'], 'crab': sc['crab'], 'crab_dx': cdx}
        frames.append([sc['start'], cdx])
        if sc['plate']:
            pl, kids = sc['plate'], []
            for k in pl['kids']:
                b = k['box']
                ks, kdx, kox = fit_range(b, L, R)
                if ks != 1.0 or kdx != 0.0:
                    kids.append([k['sel'], ks, kdx])
                    wraps.append([k['sel'], ks, kdx, round(kox - pl['left'], 1), round((b[1] + b[3]) / 2 - pl['top'], 1)])
            row['plate'] = kids
        elif content:
            s, dx, ox, oy = content
            row.update(scale=s, dx=dx)
            if s != 1.0 or dx != 0.0:
                for k in sc['elems']:
                    if not k['full']:
                        css.append(f"#{k['id']}{{transform-origin:{ox - k['left']:.1f}px {oy - k['top']:.1f}px;"
                                   f"scale:{s};translate:{dx}px 0}}")
        else:
            row['left'] = 'full frame' if sc['box'] else 'empty'
        report[sid] = row
    css.append('#crab-layer{translate:var(--sfdx,0px) 0}')
    if has_head:   # the Just User headline: lines wrap inside the same columns
        css.append('.ju-h{left:80px!important;width:920px!important}')
    js = ['/* BEGIN safe-fit */ { // tools/safe_fit.py (owner 2026-10-29): the crab steps in with its scene',
          f'  const F = {json.dumps(frames)};',
          "  tl.set('#crab-layer', {'--sfdx': F.length ? F[0][1] + 'px' : '0px'}, 0);",
          "  for (let i = 1; i < F.length; i++) tl.to('#crab-layer', {'--sfdx': F[i][1] + 'px', duration: .3, ease: 'none'}, Math.max(0, F[i][0] - .15));",
          f'  const W = {json.dumps(wraps)};',
          "  W.map(w => [document.querySelector(w[0]), w]).forEach(([el, w]) => { if (!el) return;",
          "    const box = document.createElement('div');",
          "    box.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none;'",
          "      + 'transform-origin:' + w[3] + 'px ' + w[4] + 'px;scale:' + w[1] + ';translate:' + w[2] + 'px 0';",
          "    el.parentNode.insertBefore(box, el); box.appendChild(el); });",
          '} /* END safe-fit */']
    return '<style id="safe-fit">\n' + '\n'.join(css) + '\n</style>\n', js, report


def main(d, strip_only=False):
    d = Path(d)
    main_index = d / 'broll' / 'index.html'
    clean = strip(main_index.read_text(encoding='utf-8'))
    if strip_only:
        main_index.write_text(clean, encoding='utf-8')
        print(json.dumps({'ok': True, 'stripped': True}))
        return
    at = TL_RE.search(clean)
    if not at or '</head>' not in clean:
        print(json.dumps({'ok': False, 'error': 'нет CUTS.apply(tl)/window.__timelines или </head> — поля не ставятся'},
                         ensure_ascii=False))
        return
    tmp = d / 'broll' / '.safe-fit-measure.html'   # beside index.html: the same relative assets
    tmp.write_text(clean, encoding='utf-8')
    try:
        scenes = measure(d, tmp)
    finally:
        tmp.unlink(missing_ok=True)
    css, js, report = block(scenes, 'id="ju-head"' in clean)
    indent = at.group(1) if at.group(1) is not None else at.group(2)
    js_text = '\n'.join(indent + line for line in js) + '\n'
    html = clean[:at.start() + 1] + js_text + clean[at.start() + 1:]
    html = html.replace('</head>', css + '</head>', 1)
    main_index.write_text(html, encoding='utf-8')
    changed = sorted(k for k, v in report.items() if v.get('scale', 1.0) != 1.0 or v.get('dx', 0.0) != 0.0
                     or v.get('crab_dx') or v.get('plate'))
    print(json.dumps({'ok': True, 'changed': changed, 'scenes': report}, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1], '--strip' in sys.argv[2:])
