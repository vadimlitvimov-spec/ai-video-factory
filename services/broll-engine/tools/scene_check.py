"""Readability of light-mode B-roll scenes (owner 2026-10-14 on q3DoYC8oUwk: «слабый B-roll»): the donor shows one big
thing per shot (7,000+, 24k stars, the install command), ours showed README and article pages and diagram cards
with 12–16 px text. Nothing measured it: the light mode has no visual critic.

Each graphic scene is laid out alone (other clips display:none) at three moments; in the page the program counts the
words the viewer sees with their real size (font size × the transform scale), the page shots (assets/pages,
assets/github) with the size their text gets (≈15 css px × dpr of the shot × drawn scale) and the box of what the
scene draws (text, pictures, filled cards; not its full-frame backdrop). Problems: a wall of text, many small words,
a page shot too small to read (the owner removed the English-words limit and the check of page shots outside the
scene's `shots` 2026-10-21: real pages of the donor were turned into invented pictures), a V scene pressed to the top
with the middle empty down to the captions; a real clip painted over by plates or masks, a shown clip window with no
picture in it, a builder's own <video> or video timing changed in code (owner 2026-10-14 on xVOYn6RX5Gg); a big label
that repeats the words the voice says in the scene (the captions already write them; xVOYn6RX5Gg-fix1).

    FACTORY_PY scene_check.py <job or copy dir> [scene ids …]   → JSON {"ok", "problems": [...], "scenes": {...}}
"""
import io
import json
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

import sample_metric as SM

SMALL_PX = 22        # px on the 1080×1920 frame: smaller words are hard to read on a phone
SMALL_WORDS = 8      # more small words than this in one moment — a problem
CLIP_WINDOW_MIN = 900   # px: a real insert in a window narrower than this is unreadable on a phone (owner 16.10)
BARS_MIN = 3         # grey placeholder bars in one moment (owner 2026-10-15: «бедновато, как будто не до конца
                     # проработаны сцены» — forms, books, pages and tiles drawn as grey lines instead of words)
WALL_WORDS = 26      # more words on screen in one moment — a wall of text (pace.json warns from 20)
PAGE_TEXT_PX = 14    # body text of a page shot drawn smaller than this — the shot is a thumbnail, not material
BODY_CSS_PX = 15     # typical body text of a captured page, css px
ACT = 'act'          # сцены-действия (owner 2026-10-30): a real interface may hold more words than a card
ACT_WALL_WORDS = 60
ACT_PAGE_PX = 18     # the text of a shown picture on the frame (owner 30.10: GridCraft whole in a 900 px window)
ACT_S_BOTTOM = 960   # S: the presenter covers everything below (the trial's Agency E04, E07, E10 were cut there)
V_BOTTOM = 1150      # a V scene drawn only above this leaves the middle empty down to the captions (Bg5q: ≥ 1364;
                     # the first rerun of q3DoYC8oUwk 14.10: 1005–1100 — the main thing pressed to the top)
# Owner 2026-10-14 on xVOYn6RX5Gg: «зачем-то подписи на реальной вставке», «пустая таблица», «то ли переход, то ли хрен
# пойми что» — Russian plates over the game HUD, black masks over the real cost table, and a second <video> the builder
# retimed in code (the render never showed it: a blue empty window for ~1 s). Real footage is shown as it is.
CLIP_COVER_MAX = 0.2    # share of a clip's picture painted over by the scene (frame bars along its edge not counted)
CLIP_TEXTS_MAX = 1      # lettered elements over a clip's picture besides its frame bars (one highlight label or number)
CLIP_EMPTY_MAX = 0.5    # a clip window shown with no picture of the clip in it
# Retiming a <video> that stands in the markup does not reach the render (xVOYn6RX5Gg E06); a video created in code with
# its data-* set before it is inserted does (Bg5qZXxGa9E E05 previews, accepted) — only the first is a problem.
RUNTIME_TIMING = re.compile(r"setAttribute\(\s*['\"]data-(?:start|duration|media-start|track-index)")
# Owner 2026-10-14 on xVOYn6RX5Gg-fix1: «субтитры с подписями в B-ролах зачем-то дублировались» — «Добавь мультиплеер»,
# «Играть вместе», «Прямо в браузере» under the same spoken words. A big label (≥ LABEL_PX) made mostly of the words the
# voice says in that scene repeats the captions. A V scene whose main object is a clip window (≥ CLIP_MAIN_W wide) is not
# «pressed to the top»: the space under it is the crab's pocket, not a place for a filler label.
LABEL_PX = 56
DUP_SHARE = 0.6
CLIP_MAIN_W = 900
# Owner 2026-10-20 («одна хорошая на пять плохих»): scenes came out smaller, emptier and flatter than the library samples
# they were built from (real logos and previews turned into pictograms). The scene against its sample (sample_metric):
# when it looks weaker, its builder gets the sheet «sample | your scene» once and decides by the picture. A number alone
# does not tell good from bad (calibrated on 5 delivered videos: light cards on the beige backdrop read low) — it only
# picks the scenes worth a look. Real app windows and scenes with clips are not compared.
LIB_SAMPLES = Path('/srv/video-factory/projects/own-broll-mode/library/samples')
WINDOW_SAMPLES = {'201', '202', '203', '204', '205'}
VS_FILL, VS_MAIN, VS_DETAIL, VS_MIN_FILL = 0.7, 0.5, 0.7, 0.15


def stems(text):
    """Russian words of 4+ letters cut to 5 letters (as lite.py): «добавь» and «добавить» meet."""
    return [w[:5] for w in re.findall(r'[а-я]+', text.lower().replace('ё', 'е')) if len(w) >= 4]


def repeats_speech(label, spoken):
    words = stems(label)
    hit = [w for w in words if w in spoken]
    return bool(words) and bool(hit) and len(hit) / len(words) >= DUP_SHARE


def voice_words(d):
    """(start, word) of the voice, voice/words.txt (index, start, end, word)."""
    out, p = [], d / 'voice' / 'words.txt'
    for line in (p.read_text(encoding='utf-8').splitlines() if p.is_file() else []):
        parts = line.split(None, 3)
        if len(parts) == 4:
            try:
                out.append((float(parts[1]), parts[3]))
            except ValueError:
                pass
    return out

MEASURE = """([sid, dprs]) => {
  const vis = el => { for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.15) return false; }
    return true; };
  const inFrame = r => r.width >= 1 && r.height >= 1 && r.bottom > 0 && r.top < 1920 && r.right > 0 && r.left < 1080;
  // Text cut away by an overflow box is not seen (the digit columns of приём 210 / Number Flow, 2026-10-17)
  const clipped = (el, r) => { for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      const c = getComputedStyle(a);
      if (c.overflowX === 'visible' && c.overflowY === 'visible') continue;
      const q = a.getBoundingClientRect();
      if (r.bottom <= q.top + 1 || r.top >= q.bottom - 1 || r.right <= q.left + 1 || r.left >= q.right - 1) return true; }
    return false; };
  const roots = [...document.querySelectorAll('#root > *')].filter(e => e.id === sid || e.id.startsWith(sid + '-'));
  const out = {words: 0, small: [], pages: [], box: null, notes: [], big: [], clipw: 0, bars: []};
  const ORIG_WINDOW = '.cg-window, .cw-stage, .vsc-window, .gm-shell, .cc-stage, [data-orig-window], [data-screen]';
  const clipRe = new RegExp('^' + sid + '-clip\\\\d+$');
  const NOTE = /\\b\\d{1,2}\\.\\d{1,2}\\.\\d{4}\\b|услов\\S* пример|иллюстрац|по документац|по readme|\\breadme\\b|замер|источник|\\bblog\\b|структура по/i;
  const paints = el => { if (el.matches('img,svg,video,canvas')) return true;
    if ([...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return true;
    const cs = getComputedStyle(el), bg = cs.backgroundColor.match(/[\\d.]+/g);
    return cs.backgroundImage !== 'none' || (bg && (bg.length < 4 || parseFloat(bg[3]) > 0.1)); };
  // A grey bar standing for a line of text: an empty leaf box, 4–20 px high, at least 40 px and 4× its height wide,
  // a flat grey or beige fill, not dark (not a coloured progress fill, not a picture, not a darker prop part — a desk or a
  // laptop of a crabs scene, xVOYn6RX5Gg-fix3 E11); a real app window (WIN.*) is not ours.
  const isBar = (el, r) => {
    if (el.matches('img,svg,video,canvas,input,progress') || el.children.length || el.textContent.trim()) return false;
    if (r.height < 4 || r.height > 20 || r.width < 40 || r.width < r.height * 4) return false;
    const cs = getComputedStyle(el);
    if (cs.backgroundImage !== 'none') return false;
    const c = (cs.backgroundColor.match(/[\\d.]+/g) || []).map(Number);
    if (c.length < 3 || (c.length > 3 && c[3] < 0.15)) return false;
    const sat = Math.max(c[0], c[1], c[2]) - Math.min(c[0], c[1], c[2]), lum = (c[0] + c[1] + c[2]) / 3;
    return sat <= 48 && lum >= 85 && lum <= 245 ? Math.round(lum) : false; };
  for (const root of roots) for (const el of root.querySelectorAll('*')) {   // what the scene draws, not its backdrop
    if (el.closest('svg') && !el.matches('svg')) continue;
    const r = el.getBoundingClientRect();
    const bar = inFrame(r) && !el.closest(ORIG_WINDOW) && isBar(el, r);
    if (bar && vis(el)) out.bars.push([Math.round(r.width), Math.round(r.height), bar]);
    const clip = el.matches('video') && clipRe.test(el.id);   // the scene's own clip counts at any size (a full-screen
    if (clip && inFrame(r) && vis(el)) out.clipw = Math.max(out.clipw, Math.round(r.width));   // clip is the scene)
    if (!inFrame(r) || (r.width * r.height > 1080 * 1920 * 0.5 && !clip) || !paints(el) || !vis(el)) continue;
    const b = [Math.max(0, r.left), Math.max(0, r.top), Math.min(1080, r.right), Math.min(1920, r.bottom)];
    out.box = out.box ? [Math.min(out.box[0], b[0]), Math.min(out.box[1], b[1]), Math.max(out.box[2], b[2]),
                         Math.max(out.box[3], b[3])] : b;
  }
  for (const root of roots) {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const txt = n.textContent.replace(/\\s+/g, ' ').trim();
      const el = n.parentElement;
      // Owner 2026-10-15: «английский интерфейс только внутри оригинальных окон» — a real app window (WIN.*) is not
      // our lettering: its interface is English like the app, its small menus are the app's (ORIG_WINDOW)
      if (!txt || !el || el.closest('svg') || el.closest(ORIG_WINDOW) || !vis(el)) continue;
      const r = el.getBoundingClientRect();
      if (!inFrame(r) || clipped(el, r)) continue;
      const k = el.offsetWidth ? r.width / el.offsetWidth : 1;
      const px = parseFloat(getComputedStyle(el).fontSize) * k;
      const tokens = txt.split(' ').filter(x => /[\\p{L}\\p{N}]/u.test(x)), words = tokens.length;
      out.words += words;
      if (NOTE.test(txt)) out.notes.push(txt.slice(0, 48));
      if (px < %d && words) out.small.push([txt.slice(0, 48), Math.round(px), words]);
      if (px >= %d && words) {   // a big label: its whole block, even when animated word by word or letter by letter
        let host = el;
        while (host.parentElement && host.parentElement !== root && getComputedStyle(host).display.startsWith('inline'))
          host = host.parentElement;
        const label = host.textContent.replace(/\\s+/g, ' ').trim().slice(0, 80);
        if (!out.big.includes(label)) out.big.push(label);
      }
    }
    for (const img of root.querySelectorAll('img')) {
      const src = img.getAttribute('src') || '';
      if (!/assets\\/(pages|github|screens|chat)\\//.test(src) || !vis(img) || !img.naturalWidth) continue;
      const r = img.getBoundingClientRect();
      if (!inFrame(r)) continue;
      const name = src.split('/').pop(), dpr = dprs[name] || 2;
      out.pages.push([name, Math.round(%d * dpr * r.width / img.naturalWidth)]);
    }
    for (const im of root.querySelectorAll('image')) {   // a page shot cropped by an <svg viewBox> (fix2 E16, E18)
      const src = im.getAttribute('href') || im.getAttribute('xlink:href') || '';
      if (!/assets\\/(pages|github)\\//.test(src) || !vis(im)) continue;
      const r = im.getBoundingClientRect();
      if (!inFrame(r)) continue;
      out.pages.push([src.split('/').pop(), 99]);   // its drawn text size is not measured here, only that it is shown
    }
  }
  return out;
}""" % (SMALL_PX, LABEL_PX, BODY_CSS_PX)

# Each clip of the scene (the foundation's <video id="<scene>-clipN">, wherever the builder moved it): its picture is the
# video, its copies (same src) and the stills in its card or wrap. On a 12×12 grid over each shown picture: what the scene
# paints above it — plates, masks, labels — not counting a frame bar along its top or bottom edge (browser address bar,
# player bar: Bg5qZXxGa9E, accepted); and a shown clip window with no picture in it at all.
COVER = """([sid]) => {
  const vis = el => { for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.15) return false; }
    return true; };
  const inFrame = r => r.width >= 20 && r.height >= 20 && r.bottom > 0 && r.top < 1920 && r.right > 0 && r.left < 1080;
  const re = new RegExp('^' + sid + '-clip\\\\d+$'), out = [];
  for (const v of document.querySelectorAll('video')) {
    if (!re.test(v.id)) continue;
    const wrap = document.getElementById(v.id + '-wrap'), src = v.getAttribute('src');
    const media = new Set([v]);
    for (const box of [v.parentElement, wrap]) if (box) for (const m of box.querySelectorAll('video,img,canvas')) media.add(m);
    for (const m of document.querySelectorAll('video')) if (m.getAttribute('src') === src) media.add(m);
    const shown = [...media].filter(m => vis(m) && inFrame(m.getBoundingClientRect()));
    if (!shown.length) {
      if (wrap && vis(wrap) && inFrame(wrap.getBoundingClientRect())) out.push({clip: v.id, cover: 0, empty: 1, texts: []});
      continue;
    }
    let pts = 0, covered = 0; const texts = new Set();
    for (const m of shown) {
      const r = m.getBoundingClientRect();
      const bar = el => { for (let e = el; e && e !== document.body; e = e.parentElement) {
          const q = e.getBoundingClientRect();
          if (q.width >= 0.8 * r.width && q.height <= 0.2 * r.height &&
              (Math.abs(q.top - r.top) < 0.08 * r.height || Math.abs(q.bottom - r.bottom) < 0.08 * r.height)) return true; }
        return false; };
      for (let i = 0; i < 12; i++) for (let j = 0; j < 12; j++) {
        const x = r.left + (i + .5) * r.width / 12, y = r.top + (j + .5) * r.height / 12;
        if (x < 0 || y < 0 || x >= 1080 || y >= 1920) continue;
        let cov = false, hit = false;
        for (const el of document.elementsFromPoint(x, y)) {
          if (media.has(el)) { hit = vis(el); if (hit) break; continue; }
          if (!vis(el) || el.matches('svg') || el.contains(m)) continue;   // an svg box; containers of the picture
          if (bar(el)) continue;
          if (el.closest('svg')) { cov = true; continue; }
          const cs = getComputedStyle(el), bg = cs.backgroundColor.match(/[\\d.]+/g), q = el.getBoundingClientRect();
          const ix = Math.max(0, Math.min(q.right, r.right) - Math.max(q.left, r.left)),
                iy = Math.max(0, Math.min(q.bottom, r.bottom) - Math.max(q.top, r.top));
          const same = ix * iy / (q.width * q.height + r.width * r.height - ix * iy) >= 0.8;   // the picture's own size
          if (same && (el.matches('img,canvas') || /^url\\(/.test(cs.backgroundImage))) { hit = true; break; }   // a still of it
          if (same && !el.matches('video') && ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) &&
              (cs.backgroundImage.includes('gradient') || (bg && bg.length === 4 && parseFloat(bg[3]) < 0.75))) continue;   // a tint
          const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
          if (own) texts.add(el.textContent.replace(/\\s+/g, ' ').trim().slice(0, 32));
          if (own || el.matches('img,video,canvas') || cs.backgroundImage !== 'none' ||
              (bg && (bg.length < 4 || parseFloat(bg[3]) > 0.3))) cov = true;
        }
        if (!hit && !cov) continue;   // the picture is under something transparent here — neither shown nor covered
        pts++;
        if (cov) covered++;
      }
    }
    if (pts) out.push({clip: v.id, cover: covered / pts, empty: 0, texts: [...texts]});
  }
  return out;
}"""


def timing_in_code(html, chapters):
    """Chapter → problem text: a builder's own <video> or video timing changed in code (the render does not see it)."""
    out = {}
    for ch in chapters:
        parts = []
        for a, b in ((f'<!-- BEGIN SCENES {ch} -->', f'<!-- END SCENES {ch} -->'),
                     (f'/* BEGIN CODE {ch} */', f'/* END CODE {ch} */')):
            i, j = html.find(a), html.find(b)
            if 0 <= i < j:
                parts.append(html[i:j])
        region = '\n'.join(parts)
        own = [v for v in re.findall(r'<video\b[^>]*\bid=["\']([^"\']+)', region) if not re.fullmatch(r'E\d+-clip\d+', v)]
        bad = sorted({m.group(0)[:40] for m in RUNTIME_TIMING.finditer(region)})
        if own or bad:
            out[ch] = ((f'свои видео {", ".join(own)}' if own else '') + ('; ' if own and bad else '') +
                       (f'время видео меняется в коде ({", ".join(bad)})' if bad else ''))
    return out


def dprs(broll):
    """Image file → device pixel ratio of its shot (page_shot.py / github_page.py JSON next to it)."""
    out = {}
    for folder in ('pages', 'github'):
        for j in (broll / 'assets' / folder).glob('*.json'):
            try:
                shots = json.loads(j.read_text(encoding='utf-8')).get('shots') or {}
            except (OSError, ValueError):
                continue
            for s in shots.values():
                for f in ('image', 'marked'):
                    if isinstance(s, dict) and s.get(f) and s.get('dpr'):
                        out[Path(s[f]).name] = s['dpr']
    return out


def comparable(s):
    smp = s.get('sample') or ''
    return bool(re.fullmatch(r'\d{2,3}', smp)) and smp not in WINDOW_SAMPLES and not s.get('clips') and \
        s['mode'] in SM.ZONES and (LIB_SAMPLES / smp / 'preview.mp4').is_file()


def versus(d, s, shots):
    """The scene's frames against 3 frames of its sample at the same shares of time; a weak one gets the sheet."""
    sid, smp, mode = s['id'], s['sample'], s['mode']
    pocket = (s.get('crab') or {}).get('box')
    prev = LIB_SAMPLES / smp / 'preview.mp4'
    frames = []
    try:
        dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(prev)],
                                   capture_output=True, text=True, timeout=60).stdout.strip() or 0)
        with tempfile.TemporaryDirectory() as t:
            for k, f in enumerate((0.45, 0.75, 0.95)):
                p = Path(t) / f'{k}.png'
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{dur * f:.3f}', '-i', str(prev), '-frames:v', '1',
                                '-vf', 'scale=1080:1920', '-y', str(p)], timeout=60, check=True, capture_output=True)
                frames.append(Image.open(p).convert('RGB'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not shots or len(frames) < 3:
        return None
    a = [SM.measure(im, mode, pocket) for im in shots]
    b = [SM.measure(im, mode, pocket) for im in frames]
    med = {k: (statistics.median(r[k] for r in a), statistics.median(r[k] for r in b)) for k in ('fill', 'main', 'detail')}
    fill, main, det = (med[k][0] / max(med[k][1], 1e-3) for k in ('fill', 'main', 'detail'))
    weak = med['fill'][1] >= VS_MIN_FILL and (fill < VS_FILL or main < VS_MAIN or det < VS_DETAIL)
    res = {'metrics': {'sample': smp, 'scene': {k: v[0] for k, v in med.items()}, 'sample_frames': {k: v[1] for k, v in med.items()},
                       'ratio': [round(fill, 2), round(main, 2), round(det, 2)], 'weak': weak}}
    if not weak:
        return res
    folder = d / 'review' / 'compare'
    folder.mkdir(parents=True, exist_ok=True)
    cw, ch = 300, 533
    sheet = Image.new('RGB', (cw * 3 + 8, ch * 2 + 70), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 20)
    draw.text((8, 6), f'Сверху — образец {smp}, снизу — сцена {sid} (45 %, 75 %, конец)', fill=(255, 230, 0), font=font)
    for row, ims in enumerate((frames, shots)):
        for k, im in enumerate(ims[:3]):
            sheet.paste(im.resize((cw, ch)), (k * (cw + 4), 36 + row * (ch + 34)))
    draw.text((8, 36 + ch + 6), 'твоя сцена:', fill=(255, 230, 0), font=font)
    sheet.save(folder / f'{sid}.jpg', quality=85)
    marker = folder / f'{sid}.asked'
    if marker.exists():   # asked once: the builder has seen the sheet and decided
        return res
    marker.write_text('1', encoding='utf-8')
    res['problem'] = (f'{sid}: сцена, похоже, слабее своего образца {smp}: предметы занимают {med["fill"][0]:.0%} зоны кадра '
                      f'(в образце {med["fill"][1]:.0%}), главный предмет — {med["main"][0]:.0%} (в образце {med["main"][1]:.0%}), '
                      f'контуров и деталей — {det:.0%} от образца. Открой review/compare/{sid}.jpg (view_image): сверху три '
                      'кадра образца, снизу твоя сцена в те же доли времени. Если твоя мельче, пустее или площе — доведи до '
                      'уровня образца: та же крупность главного предмета, наполненность, объём и детали (смысл и надписи — '
                      'по заданию режиссёра). Если по картинке не слабее — ничего не меняй и так и напиши')
    return res


def main(d, only):
    d = Path(d)
    plan = json.loads((d / 'script' / 'lite-plan.json').read_text(encoding='utf-8'))
    tr = json.loads((d / 'broll' / 'timing-resolved.json').read_text(encoding='utf-8'))
    ratio = dprs(d / 'broll')
    words = voice_words(d)
    out = {'ok': True, 'problems': [], 'scenes': {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1080, 'height': 1920})
        page.add_init_script('window.__timelines = window.__timelines || {};')
        page.goto((d / 'broll' / 'index.html').resolve().as_uri(), wait_until='load')
        for _ in range(60):
            if page.evaluate('() => !!(window.__timelines && window.__timelines.main)'):
                break
            page.wait_for_timeout(500)
        else:
            raise SystemExit(json.dumps({'ok': False, 'error': 'таймлайн main не появился'}, ensure_ascii=False))
        page.wait_for_timeout(300)
        page.add_style_tag(content='* { pointer-events: auto !important; }')   # hit-test plates marked pointer-events:none
        checked = [s for s in plan['scenes'] if s['mode'] != 'A' and s.get('sample') != 'cta' and (not only or s['id'] in only)]
        html_text = (d / 'broll' / 'index.html').read_text(encoding='utf-8')
        # 18.10: regions per scene (a builder per scene); older orders — per chapter
        region = lambda s: s['id'] if f'<!-- BEGIN SCENES {s["id"]} -->' in html_text else s.get('chapter')
        coded = timing_in_code(html_text, sorted({region(s) for s in checked if region(s)}))
        for ch, what in coded.items():
            first = next(s['id'] for s in checked if region(s) == ch)
            out['problems'].append(f'{first} (глава {ch}): {what} — при сборке ролика такое видео может не отрисоваться (было: после '
                                   'стоп-кадра ~1 с пустое голубое окно). Клип сцены — только видео из обёртки '
                                   '#<сцена>-clipN-wrap, его data-* не трогай; стоп-кадр и второе видео не делай: клип '
                                   'идёт с начала сцены')
        for s in plan['scenes']:
            sid = s['id']
            if s['mode'] == 'A' or s.get('sample') == 'cta' or (only and sid not in only):
                continue
            t = tr['scenes'].get(sid)
            if not t:
                continue
            a, b = t['start'], t['end']
            page.evaluate("""(sid) => { for (const el of document.querySelectorAll('#root > *'))
                el.style.display = (el.id === sid || el.id.startsWith(sid + '-')) ? '' : 'none'; }""", sid)
            worst = {'words': 0, 'small': [], 'pages': []}
            cmp_on, shots_vs = comparable(s), []
            for at in sorted({round(a + (b - a) * 0.45, 3), round(a + (b - a) * 0.75, 3), round(max(a, b - 0.25), 3)}):
                page.evaluate('(t) => { window.__timelines.main.seek(t, false); return true; }', at)  # not the timeline itself
                m = page.evaluate(MEASURE, [sid, ratio])
                if cmp_on:
                    shots_vs.append(Image.open(io.BytesIO(page.screenshot())).convert('RGB'))
                small = sum(w for _, _, w in m['small'])
                if m['words'] > worst['words']:
                    worst['words'], worst['at_words'] = m['words'], at
                if small > sum(w for _, _, w in worst['small']):
                    worst['small'], worst['at_small'] = m['small'], at
                for name, px in m['pages']:
                    if name not in [n for n, _ in worst['pages']]:
                        worst['pages'].append([name, px])
                if m['box'] and m['box'][3] > worst.get('bottom', 0):
                    worst['bottom'], worst['box'] = round(m['box'][3]), [round(v) for v in m['box']]
                for n in m['notes']:
                    if n not in worst.setdefault('notes', []):
                        worst['notes'].append(n)
                for n in m['big']:
                    if n not in worst.setdefault('big', []):
                        worst['big'].append(n)
                worst['clipw'] = max(worst.get('clipw', 0), m['clipw'])
                if len(m.get('bars', [])) > len(worst.get('bars', [])):
                    worst['bars'], worst['at_bars'] = m['bars'], at
                for c in page.evaluate(COVER, [sid]):
                    w = worst.setdefault('clips', {}).setdefault(c['clip'], {'cover': 0, 'empty': 0, 'texts': []})
                    if c['cover'] > w['cover']:
                        w['cover'], w['at_cover'] = round(c['cover'], 2), at
                    if c['empty'] > w['empty']:
                        w['empty'], w['at_empty'] = round(c['empty'], 2), at
                    if len(c['texts']) > len(w['texts']):
                        w['texts'], w['at_texts'] = c['texts'], at
            out['scenes'][sid] = worst
            vs = versus(d, s, shots_vs) if cmp_on else None
            if vs:
                worst['vs_sample'] = vs['metrics']
                if vs.get('problem'):
                    out['problems'].append(vs['problem'])
            for wrap, c in (worst.get('clips') or {}).items():
                if c['cover'] > CLIP_COVER_MAX or len(c['texts']) > CLIP_TEXTS_MAX:
                    eg = ', '.join(f'«{t}»' for t in c['texts'][:5])
                    out['problems'].append(f'{sid}: настоящая запись #{wrap} закрыта на {round(c["cover"] * 100)} % '
                                           f'(≈{c.get("at_cover", c.get("at_texts"))} с)' + (f', поверх неё надписи: {eg}' if eg else '') +
                                           ' — запись показываем как есть (владелец 14.10: «зачем-то подписи на реальной '
                                           'вставке», «пустая таблица»): убери плашки, маски и перевод с клипа; можно одну '
                                           'подсветку или одну плашку с числом, пояснение — крупно рядом с клипом, не на нём')
                if c['empty'] > CLIP_EMPTY_MAX:
                    out['problems'].append(f'{sid}: окно клипа #{wrap} показано, а записи в нём нет на {round(c["empty"] * 100)} % '
                                           f'(≈{c["at_empty"]} с) — видно пустой фон обёртки: клип скрыт или кончился; '
                                           'покажи запись на всё время окна или убери окно')
            small = sum(w for _, _, w in worst['small'])
            act = s.get('sample') == ACT or bool(s.get('venue'))
            wall = ACT_WALL_WORDS if act else WALL_WORDS
            if worst['words'] > wall:
                out['problems'].append(f'{sid}: на экране {worst["words"]} слов одновременно (≈{worst["at_words"]} с) — стена '
                                       f'текста; оставь главное (≤{wall - 6} слов), остальное — голосом')
            if act and s['mode'] == 'S' and worst.get('bottom', 0) > ACT_S_BOTTOM + 2:
                out['problems'].append(f'{sid} (S): сцена доходит до y {worst["bottom"]}, а всё ниже y {ACT_S_BOTTOM} срежется '
                                       'нижней половиной с ведущей: окно целиком в y 400–950, с нижними скруглениями')
            if small > SMALL_WORDS:
                eg = '; '.join(f'«{t}» {px} px' for t, px, _ in worst['small'][:3])
                out['problems'].append(f'{sid}: {small} слов мельче {SMALL_PX} px (≈{worst["at_small"]} с), напр. {eg} — '
                                       f'укрупни (подписи ≥ 28 px) или убери')
            if len(worst.get('bars', [])) >= BARS_MIN:
                out['problems'].append(f'{sid}: {len(worst["bars"])} серых полосок-заглушек вместо текста (≈{worst["at_bars"]} с) — '
                                       'предмет выглядит недоделанным макетом (владелец 15.10: «бедновато, как будто не до конца '
                                       'проработаны сцены»): каждую строку сделай настоящей короткой фразой по-русски по смыслу '
                                       '(≥ 28 px) или убери её; полосы загрузки и ползунки не в счёт')
            said = {w for x, t in words if a - 0.3 <= x < b + 0.3 for w in stems(t)}
            # a scene that IS the clip (labels inside a library sample around a clip mark its parts — Bg5qZXxGa9E)
            dup = [n for n in worst.get('big', []) if repeats_speech(n, said)] if s.get('sample') == 'clip' else []
            if dup:
                out['problems'].append(f'{sid}: крупная надпись {", ".join(f"«{n}»" for n in dup[:3])} повторяет слова, которые '
                                       'в этой сцене говорит голос, — титры их уже пишут (владелец 14.10: «субтитры с '
                                       'подписями в B-ролах зачем-то дублировались»): убери её; крупно — только то, чего нет в '
                                       'речи (число, имя, итог, метка на предмете)')
            if s.get('sample') == 'clip' and 0 < worst.get('clipw', 0) < CLIP_WINDOW_MIN and not s.get('venue'):   # «Три мода»: it stretched a portrait record over its empty half
                out['problems'].append(f'{sid}: окно с записью шириной {worst["clipw"]} px — мелко, зритель не разглядит '
                                       '(владелец 16.10 о GPT-6 Astra: «вставки… толком ничего не успеваешь понять»): '
                                       'окно на всю ширину кадра, ≥ 960 px')
            if s['mode'] == 'V' and worst.get('bottom', 0) < V_BOTTOM and worst.get('clipw', 0) < CLIP_MAIN_W and \
                    s.get('venue') != 'intro':
                top = worst['box'][1] if worst.get('box') else 0
                out['problems'].append(f'{sid} (V): всё нарисованное — в y {top}–{worst.get("bottom", 0)}, ниже до титров пусто — '
                                       f'не прижимай к верху: крупнее и к центру кадра (центр главного ≈ y 700, низ сцены '
                                       f'≥ y {V_BOTTOM}, карман краба не занимай)')
            if worst.get('notes') and not act:
                eg = '; '.join(f'«{n}»' for n in worst['notes'][:4])
                out['problems'].append(f'{sid}: служебная сноска на экране: {eg} — даты, источники, «условный пример», «по '
                                       'документации» зрителю не нужны (факты проверены в сценарии): убери; подпись — только '
                                       'со смыслом, тёмная и ≥ 28 px')
            tiny = [f'{n} (текст ≈{px} px)' for n, px in worst['pages'] if px < (ACT_PAGE_PX if act else PAGE_TEXT_PX)]
            if tiny:
                out['problems'].append(f'{sid}: снимок страницы показан мелко: {", ".join(tiny)} — покажи крупно то, ради '
                                       'чего он в кадре (кнопка, число, заголовок)')
        browser.close()
    out['ok'] = not out['problems']
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1], set(sys.argv[2:]))

