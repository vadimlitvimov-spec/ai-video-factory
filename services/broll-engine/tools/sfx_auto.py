"""Sound effects placed by the picture, the way Zhilnikov does it (his 20 shorts analysed 2026-10-15; owner: «звуки все
можно установить, кроме выстрела» → preview on xVOYn6RX5Gg-fix3 → «Б как у Жильникова и вжух только на крупные смены»).

One sound per visual event, no agent decides anything:
  impact      the very first frame (the picture flies in)
  whoosh      only a big change: the layout switches (presenter full screen ↔ picture ↔ half screen) and the final CTA
  pop         every element that appears inside a scene (three list rows → three pops)
  ping        «done»: an element named success/done/check appears; the Claude Code window's final line
  typing      a request is typed in a real app window (kit/win reports it through window.__sfx)
  click       a request is sent (window kits, a builder's input that submits)
Levels «as Zhilnikov» (variant Б): the short sounds are the dense «-dense» versions of the pack, ≈6–7 LU under the
voice. obr resolve_sfx/mix_sfx level, duck and check them (masking limits) at assemble.

    sfx_auto.py <job dir>   → broll/sfx.json (cues on the voice clock) + broll/sfx-auto.json (what was found); prints a summary
Runs under the Factory interpreter with Playwright (PLAYWRIGHT_BROWSERS_PATH), like scene_check.py."""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import obr  # noqa: E402

DECOR = re.compile(r'halo|ground|light|aura|surface|glow|shadow|bg|back|grid|orb|ring|spin|cable|wire|route|link|led|'
                   r'cut-w|shot|clip|map|world|stage|rig|crab', re.I)
SUCCESS = re.compile(r'success|done|check|tick|complete|ready', re.I)
SUBMIT = re.compile(r'input|prompt|composer|submit', re.I)
MIN_AREA = 20000          # px² of the 1080×1920 frame (≈140×140): LEDs and dots stay silent
MIN_GAP = 0.3             # s between two cues (obr refuses < 0.15)
POPS_PER_SCENE = 4
AFTER_CUT = 0.3           # an element appearing with a whoosh cut is covered by the whoosh
BEFORE_END = 0.25
SOUND = {  # kind → (pack sound, gain_db, trim)
    'impact': ('impact-bass-1', 4, 0.9), 'whoosh': ('whoosh-short', 0, None), 'pop': ('pop-dense', 3, None),
    'click': ('click-dense', 3, None), 'typing': ('typing-dense', 0, None)}
UNDER_PRESENTER = {'impact', 'whoosh'}   # obr: under the full-screen presenter (A) no B-roll sounds

DUMP = r"""
(sceneIds) => {
  const main = window.__timelines.main;
  const out = [], maps = new Map([[main, x => x]]);
  const ids = new Set(sceneIds);
  const sceneOf = el => { for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (!e.id) continue; if (ids.has(e.id)) return e.id; const h = e.id.split('-')[0]; if (ids.has(h)) return h; }
    return null; };
  const cls = el => (el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '').toString();
  const pick = v => { const o = {}; if (!v) return o; for (const k of ['opacity', 'autoAlpha', 'scale']) if (typeof v[k] === 'number') o[k] = v[k]; return o; };
  const els = [];
  const walk = (t, map) => {
    for (const c of t.getChildren(false, true, true)) {
      const ts = c.timeScale() || 1;
      if (c.getChildren) { const m = x => map(c.startTime() + x / ts); maps.set(c, m); walk(c, m); continue; }
      const v = c.vars || {}, el = (c.targets ? c.targets() : []).find(x => x && x.nodeType === 1);
      if (!el || el.closest('[class*="crab"],[id*="crab"],#ju-head')) continue;   // the Just User headline is silent (23.10)
      const s = map(c.startTime()), e = map(c.startTime() + c.duration() / ts);
      if (e - s < 0.05) continue;
      els.push(el);
      out.push({t: +s.toFixed(3), dur: +(e - s).toFixed(3), startAt: pick(v.startAt), to: pick(v), props: Object.keys(v).length,
                name: ((el.id || '') + ' ' + cls(el)).trim().slice(0, 80), text: (el.textContent || '').trim().slice(0, 40),
                scene: sceneOf(el)});
    }
  };
  walk(main, x => x);
  window.__sfxEls = els;
  const kit = (window.__sfx || []).map(c => ({sound: c.sound, t: +((maps.get(c.tl) || (x => x))(c.t)).toFixed(3),
                                              dur: c.dur, why: c.why, known: maps.has(c.tl)}));
  return {tweens: out, kit};
}
"""

AREA = r"""
(items) => { const tl = window.__timelines.main, res = [];
  for (const [i, at, scene] of items) {
    const host = scene && document.getElementById(scene), keep = host ? host.style.display : null;
    if (host) host.style.display = '';
    tl.seek(at, false);
    const r = window.__sfxEls[i].getBoundingClientRect();
    res.push(Math.round(Math.max(0, Math.min(r.right, 1080) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, 1920) - Math.max(r.top, 0))));
    if (host) host.style.display = keep;
  }
  return res; }
"""


def dump(d, scenes):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={'width': 1080, 'height': 1920})
        page.add_init_script('window.__timelines = window.__timelines || {};')
        page.goto(f'file://{d}/broll/index.html', wait_until='load')
        for _ in range(90):
            page.wait_for_timeout(500)
            if page.evaluate('() => !!(window.__timelines && window.__timelines.main)'):
                break
        got = page.evaluate(DUMP, list(scenes))
        tw = got['tweens']
        items = [[i, x['t'] + x['dur'] + 0.02, x['scene']] for i, x in enumerate(tw) if appears(x)]
        areas = []
        for k in range(0, len(items), 150):
            areas += page.evaluate(AREA, items[k:k + 150])
        for (i, _, _), a in zip(items, areas):
            tw[i]['area'] = a
        b.close()
    return tw, got['kit']


def appears(x):
    st, to = x['startAt'], x['to']
    o0, o1 = st.get('opacity', st.get('autoAlpha')), to.get('opacity', to.get('autoAlpha'))
    if o0 is not None and o1 is not None and o0 <= 0.4 and o1 >= 0.8:
        return True
    s0, s1 = st.get('scale'), to.get('scale')
    return s0 is not None and s1 is not None and s0 <= 0.7 and s1 >= 0.95


def layout(d, total):
    """Montage segments → [(start, end, mode)] on the voice clock."""
    segs = (obr.load(d / 'montage.json', {}) or {}).get('segments') or []
    if not segs:
        return [(0.0, total, 'V')]
    starts = list(obr.resolve(d, segs)[0]) + [total]
    return [(starts[i], starts[i + 1], s.get('mode', 'V')) for i, s in enumerate(segs)]


def plan(d):
    timing = obr.load(d / 'broll' / 'timing-resolved.json')
    scenes = sorted(timing['scenes'].items(), key=lambda kv: kv[1]['start'])
    total = timing['total']
    segs = layout(d, total)
    tw, kit = dump(d, dict(scenes))
    presenter = [(a, b) for a, b, m in segs if m == 'A']
    pack = obr.load(obr.SFX_PACK)['sounds']
    cues, found = [], {'kit': kit, 'layout': segs}

    def add(kind, t, why, dur=None):
        if not 0 <= t < total - 0.1 or any(abs(c['time'] - t) < MIN_GAP for c in cues):
            return False
        if kind not in UNDER_PRESENTER and any(a - 0.02 <= t < b for a, b in presenter):
            return False
        if kind not in SOUND:   # owner 2026-10-30: «удали звук дзинь из набора sfx» — ping is out of the set
            return
        sound, gain, trim = SOUND[kind]
        if dur is not None:
            trim = round(min(1.5, max(0.3, dur)), 2)
        # what obr resolve_sfx will play: the pack's own trim or the whole file (ping-dense 1.72 s, pop-dense 1.12 s) —
        # not 0.8 s (order 3Ev0BVJh-DU 15.10: a ping's tail ran 0.08 s under the presenter, obr assemble stopped the order)
        s = pack[sound]
        whole = s['duration'] - float(s.get('in') or 0)
        start = t - float(s.get('lead') or 0)
        length = min(float(trim or s.get('trim') or whole), whole)
        for a, _ in presenter:  # a tail must not run under the presenter
            if start < a < start + length + 0.05 and kind not in UNDER_PRESENTER:
                trim = round(a - start - 0.03, 2)
                if trim < 0.1:
                    return False
        cue = {'sound': sound, 'time': round(t, 3), 'why': why}
        if gain:
            cue['gain_db'] = gain
        if trim:
            cue['trim'] = trim
        cues.append(cue)
        return True

    add('impact', 0.0, 'удар в начале: первый кадр влетает')
    big = set()
    for (a, _, m0), (b, _, m1) in zip(segs, segs[1:]):
        if m1 != m0 and add('whoosh', b, f'вжух: смена раскладки {m0}→{m1}'):
            big.add(round(b, 2))
    last_id, last = scenes[-1]
    if add('whoosh', last['start'], f'вжух: концовка ({last_id})'):
        big.add(round(last['start'], 2))
    for c in sorted(kit, key=lambda c: c['t']):
        at_cut = any(abs(c['t'] - s['start']) < 0.15 for _, s in scenes[1:])   # a window's default end = the cut: not its sound
        if c.get('sound') in SOUND and not at_cut:
            add(c['sound'], c['t'], c.get('why') or c['sound'], c.get('dur') if c['sound'] == 'typing' else None)
    for sid, s in scenes:
        cut = round(s['start'], 2) in big or s['start'] < 0.05
        lo, hi = s['start'] + (AFTER_CUT if cut else 0.0), s['end'] - BEFORE_END
        pops = 0
        for x in sorted((x for x in tw if lo <= x['t'] <= hi), key=lambda x: x['t']):
            if appears(x) and SUCCESS.search(x['name']):
                add('ping', x['t'], f'дзинь: готово ({sid})')
            elif appears(x) and x.get('area', 0) >= MIN_AREA and not DECOR.search(x['name']) and pops < POPS_PER_SCENE:
                if add('pop', x['t'], f'поп: появилось «{(x["text"] or x["name"])[:30]}» ({sid})'):
                    pops += 1
            elif x['props'] <= 4 and not appears(x) and SUBMIT.search(x['name']) and x['dur'] < 0.6:
                add('click', x['t'], f'нажатие: запрос отправлен ({sid})')
    counts = {}
    kept = []
    for c in sorted(cues, key=lambda c: c['time']):
        counts[c['sound']] = counts.get(c['sound'], 0) + 1
        if counts[c['sound']] <= pack[c['sound']].get('max_per_video', 99):
            kept.append(c)
    return {'source': 'tools/sfx_auto.py — по событиям картинки, как у Жильникова (владелец 15.10)', 'cues': kept}, found


def main():
    d = Path(sys.argv[1])
    sfx, found = plan(d)
    obr.dump(d / 'broll' / 'sfx.json', sfx)
    obr.dump(d / 'broll' / 'sfx-auto.json', dict(found, cues=sfx['cues']))
    kinds = {}
    for c in sfx['cues']:
        kinds[c['sound']] = kinds.get(c['sound'], 0) + 1
    print(json.dumps({'ok': True, 'cues': len(sfx['cues']), 'kinds': kinds, 'kit_events': len(found['kit'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
