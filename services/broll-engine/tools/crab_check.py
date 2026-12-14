"""Size and place of the crab in a light-mode B-roll (owner 2026-10-14 on q3DoYC8oUwk: «краб огромный, заслоняет всё
на свете»). In the liked Bg5qZXxGa9E the crab was ~200 px in a narrow pocket at the right edge; the rule «V 320–480 px»
let the next animator draw it ~400 px with props over half the frame, and nothing measured it.

The crab layer alone (every other clip display:none, transparent page) is shot every 0.3 s inside each scene; the
opaque pixels of the shot give the box the crab and its props really take. Problems: the box leaves the scene's
pocket (lite-plan.json → crab.box, old plans: numbers of crab.zone), the crab is larger than CRAB_MAX, or it shows
in A (presenter full frame).

    FACTORY_PY crab_check.py <job or copy dir>   → JSON {"ok", "problems": [...], "scenes": {...}}
Runs under the Factory interpreter with Playwright (PLAYWRIGHT_BROWSERS_PATH as for page_shot.py). The bounding box
is counted in the browser on a canvas, so neither Pillow nor numpy is needed.
"""
import base64
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SCALE = 0.5            # shots at 540×960; boxes are reported in 1080×1920
STEP = 0.3             # s between samples inside a scene
EDGE = 0.35            # s skipped at both scene ends (the crab walks between pockets there)
SLACK = 40             # px the crab may leave its pocket by (a claw, a spark)
CRAB_MAX = (330, 450)  # px: the largest box of crab + props in one moment (Bg5q measured ≤ ~260×330)
ALPHA = 40

HIDE = """() => {
  for (const el of document.querySelectorAll('#root > *')) if (el.id !== 'crab-layer') el.style.display = 'none';
  for (const el of [document.documentElement, document.body, document.querySelector('#root')]) el.style.background = 'transparent';
}"""

SEEK = """(t) => { const tl = window.__timelines && window.__timelines.main; if (!tl) return false; tl.seek(t, false); return true; }"""

BOX = """async (url) => {
  const img = new Image(); img.src = url; await img.decode();
  const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, c.width, c.height).data;
  let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1, n = 0;
  for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) {
    if (d[(y * c.width + x) * 4 + 3] > %d) { n++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  }
  return n ? {x0, y0, x1: x1 + 1, y1: y1 + 1, n} : {n: 0};
}""" % ALPHA


def pocket(crab):
    """crab.box [x0, y0, x1, y1]; an older plan: the first «x … – …» and «y … – …» of the zone text."""
    box = crab.get('box')
    if isinstance(box, list) and len(box) == 4 and box[2] > box[0] and box[3] > box[1]:
        return [int(v) for v in box]
    z = crab.get('zone') or ''
    xs = re.search(r'x\s*=?\s*(\d+)\s*[–-]\s*(\d+)', z)
    ys = re.search(r'y\s*=?\s*(\d+)\s*[–-]\s*(\d+)', z)
    if xs and ys:
        return [int(xs[1]), int(ys[1]), int(xs[2]), int(ys[2])]
    return None


def samples(a, b):
    lo, hi = a + EDGE, b - EDGE
    if hi <= lo:
        return [round((a + b) / 2, 3)]
    n = max(1, int((hi - lo) / STEP) + 1)
    return [round(lo + (hi - lo) * k / max(1, n - 1), 3) if n > 1 else round(lo, 3) for k in range(n)]


def main(d):
    d = Path(d)
    plan = json.loads((d / 'script' / 'lite-plan.json').read_text(encoding='utf-8'))
    tr = json.loads((d / 'broll' / 'timing-resolved.json').read_text(encoding='utf-8'))
    index = (d / 'broll' / 'index.html').resolve()
    out = {'ok': True, 'problems': [], 'scenes': {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={'width': 1080, 'height': 1920}, device_scale_factor=SCALE)
        page = ctx.new_page()
        page.add_init_script('window.__timelines = window.__timelines || {};')
        page.goto(index.as_uri(), wait_until='load')
        for _ in range(60):  # wait_for_function polls on rAF, which this page never runs here
            if page.evaluate('() => !!(window.__timelines && window.__timelines.main)'):
                break
            page.wait_for_timeout(500)
        else:
            raise SystemExit(json.dumps({'ok': False, 'error': 'таймлайн main не появился'}, ensure_ascii=False))
        page.evaluate(HIDE)
        calc = ctx.new_page()
        for s in plan['scenes']:
            t = tr['scenes'].get(s['id'])
            if not t:
                continue
            a, b = t['start'], t['end']
            times = samples(a, b) if s['mode'] != 'A' else [round((a + b) / 2, 3)]
            union, biggest, seen = None, (0, 0), 0
            for at in times:
                page.evaluate(SEEK, at)
                png = page.screenshot(omit_background=True)
                r = calc.evaluate(BOX, 'data:image/png;base64,' + base64.b64encode(png).decode())
                if not r['n']:
                    continue
                seen += 1
                bx = [round(v / SCALE) for v in (r['x0'], r['y0'], r['x1'], r['y1'])]
                biggest = (max(biggest[0], bx[2] - bx[0]), max(biggest[1], bx[3] - bx[1]))
                union = bx if not union else [min(union[0], bx[0]), min(union[1], bx[1]),
                                              max(union[2], bx[2]), max(union[3], bx[3])]
            box = pocket(s.get('crab') or {})
            row = {'mode': s['mode'], 'samples': len(times), 'visible': seen, 'union': union,
                   'largest_wh': list(biggest), 'pocket': box}
            out['scenes'][s['id']] = row
            sid = s['id']
            if s['mode'] == 'A':
                if seen:
                    out['problems'].append(f'{sid} (A, ведущий во весь кадр): краб виден — в A его быть не должно')
                continue
            if not seen:
                # сцены-действия: S and motion none are hidden after the merge («Три мода»: the check sent the crab onto the window)
                if not (s.get('venue') and (s['mode'] == 'S' or (s.get('crab') or {}).get('motion') == 'none')):
                    out['problems'].append(f'{sid}: краба не видно ни в одном кадре сцены')
                continue
            if biggest[0] > CRAB_MAX[0] or biggest[1] > CRAB_MAX[1]:
                out['problems'].append(f'{sid}: краб с реквизитом {biggest[0]}×{biggest[1]} px — больше {CRAB_MAX[0]}×{CRAB_MAX[1]}: '
                                       'уменьши (px 10, без увеличения сцены краба) или убери широкий реквизит/клонов/второго персонажа')
            if box and (union[0] < box[0] - SLACK or union[1] < box[1] - SLACK or
                        union[2] > box[2] + SLACK or union[3] > box[3] + SLACK):
                out['problems'].append(f'{sid}: краб занимает x {union[0]}–{union[2]}, y {union[1]}–{union[3]} — выходит за '
                                       f'свой карман x {box[0]}–{box[2]}, y {box[1]}–{box[3]} (допуск {SLACK} px)')
        browser.close()
    out['ok'] = not out['problems']
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])

