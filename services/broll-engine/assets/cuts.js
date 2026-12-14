/* Cuts between B-roll scenes (owner 2026-10-08, chosen on the h8qy preview «LTX склейки HeyGen»; recipe —
   HeyGen hyperframes faceless-explainer/references/cut-catalog.md). The cut carries the motion: a scene does not
   grow in by itself, the old picture leaves and the new one arrives at the same speed.
   Call CUTS.apply(tl) ONCE, LAST, right before window.__timelines['main'] = tl (the skeleton already does).

   Kinds of the cut INTO a scene (default in brackets):
   - left  (most cuts): the old scene accelerates ~230 px to the left and fades by the cut (power4.in, 0.22–0.3 s);
           the new one comes from the right, the same direction, and settles (power4.out, 0.3 s, opacity .35 → 1);
   - up    (into a scene with a page/GitHub card, .ghcam): the same upwards — reads like scrolling;
   - zoom  (the first cut, hook → main part): the old picture flies at the viewer and blurs (0.2 s),
           the new one arrives from depth out of blur (.75 → 1, 0.5 s, expo.out);
   - payoff (into the CTA, .cta): the card arrives oversized and settles (1.25 → 1, blur 10 → 0);
   - none: a plain cut.
   A presenter scene (an empty clip — the avatar is put in at assembly) has no cut motion on its side.
   Override on the scene clip: <div id="s07" class="clip" data-cut="up" …> — the cut INTO that scene.

   What moves: the scene's content (wrapped here in a child .cut-w — HyperFrames: never animate the .clip
   itself) and its shot cards at the root level (found by their timed media or by show(); data-scene="s07"
   for a root-level overlay without media). Full-frame layers (style inset:0, or data-cut="stay") — blurred
   video backgrounds — stay put. UI.enter and cam.enter skip the scene-start grow where the cut carries the
   entry. Do not write CSS with a child combinator on a scene (#s07 > .x): the content sits one level deeper.
   Deterministic: reads window.T and the static DOM (inline styles only), no layout. */
(function () {
  const D = 230, EPS = .08, DIR = {left: [-1, 0], up: [0, -1]};
  const registered = {};
  let plan = null;

  const scenes = () => Object.keys(window.T.scenes).map(id => Object.assign({id}, window.T.scenes[id]))
    .sort((a, b) => a.start - b.start);
  const clip = id => document.getElementById(id);
  const empty = id => { const c = clip(id); return !c || !c.children.length; };
  const inScene = el => !!(el.parentElement && el.parentElement.closest('.clip'));
  const still = el => el.dataset.cut === 'stay' || el.style.inset === '0px' ||
    /(^|;)\s*inset\s*:\s*0(px)?\s*(;|$)/.test(el.getAttribute('style') || '');

  function getPlan() {
    if (plan) return plan;
    const list = scenes();
    plan = {};
    list.forEach(s => { plan[s.id] = {in: null, out: null}; });
    for (let i = 1; i < list.length; i++) {
      const a = list[i - 1].id, b = list[i].id, c = clip(b);
      let k = c && c.dataset.cut;
      if (!k) k = c && c.querySelector('.cta') ? 'payoff' : i === 1 ? 'zoom' : c && c.querySelector('.ghcam') ? 'up' : 'left';
      if (!['left', 'up', 'zoom', 'payoff'].includes(k)) continue;
      if (!empty(b)) plan[b].in = k;
      if (!empty(a)) plan[a].out = k;
    }
    return plan;
  }

  // Root-level shot cards of each scene: registered by show() and found by the start of their timed media.
  function shotsOf(list) {
    const root = document.querySelector('[data-composition-id="main"]') || document.getElementById('root');
    const out = {}, add = (id, el) => { if (!inScene(el) && !still(el)) (out[id] = out[id] || []).includes(el) || out[id].push(el); };
    Object.keys(registered).forEach(id => registered[id].forEach(el => add(id, el)));
    Array.from(root.children).forEach(el => {
      if (el.classList.contains('clip')) return;
      if (el.dataset.scene) return add(el.dataset.scene, el);
      const m = el.matches('[data-start]') ? el : el.querySelector('[data-start]');
      if (!m) return;
      const t = parseFloat(m.dataset.start), s = list.find(s => t >= s.start - .02 && t < s.end - .02);
      if (s) add(s.id, el);
    });
    return out;
  }

  function wrap(id) {
    const c = clip(id);
    if (!c || !c.children.length) return null;
    if (c.children.length === 1 && c.firstElementChild.classList.contains('cut-w')) return c.firstElementChild;
    const w = document.createElement('div');
    w.className = 'cut-w';
    w.style.cssText = 'position:absolute;inset:0';
    while (c.firstChild) w.appendChild(c.firstChild);
    c.appendChild(w);
    return w;
  }

  // Zooms go around the frame centre, also for a card placed by left/top.
  const origin = el => {
    const l = parseFloat(el.style.left), t = parseFloat(el.style.top);
    return el.classList.contains('cut-w') || isNaN(l) || isNaN(t) ? '540px 960px' : (540 - l) + 'px ' + (960 - t) + 'px';
  };

  function enter(tl, s, els, k) {
    if (k === 'zoom' || k === 'payoff') {
      const from = k === 'zoom' ? .75 : 1.25, b = k === 'zoom' ? 18 : 10;
      els.forEach(el => {
        gsap.set(el, {transformOrigin: origin(el)});
        tl.fromTo(el, {scale: from, filter: 'blur(' + b + 'px)', opacity: .15},
          {scale: 1, filter: 'blur(0px)', opacity: 1, duration: .5, ease: 'expo.out', immediateRender: false}, s.start);
      });
      return;
    }
    const [vx, vy] = DIR[k], p = vx ? 'x' : 'y', v = -(vx || vy) * D;
    els.forEach(el => {
      tl.fromTo(el, {[p]: v}, {[p]: 0, duration: .3, ease: 'power4.out', immediateRender: false}, s.start);
      tl.fromTo(el, {opacity: .35}, {opacity: 1, duration: .15, ease: 'power1.out', immediateRender: false}, s.start);
    });
  }

  function leave(tl, s, els, k) {
    const len = s.end - s.start;
    if (len < .7) return;
    if (k === 'zoom' || k === 'payoff') {
      const to = k === 'zoom' ? 1.2 : .8, b = k === 'zoom' ? 18 : 10, t = s.end - .2;
      els.forEach(el => {
        gsap.set(el, {transformOrigin: origin(el)});
        tl.fromTo(el, {scale: 1, filter: 'blur(0px)'}, {scale: to, filter: 'blur(' + b + 'px)', duration: .2, ease: 'power3.in', immediateRender: false}, t);
        tl.fromTo(el, {opacity: 1}, {opacity: .15, duration: .2, ease: 'none', immediateRender: false}, t);
      });
      return;
    }
    const d = len < 1.4 ? .22 : .3, f = Math.min(.2, d), [vx, vy] = DIR[k], p = vx ? 'x' : 'y';
    els.forEach(el => {
      tl.fromTo(el, {[p]: 0}, {[p]: (vx || vy) * D, duration: d, ease: 'power4.in', immediateRender: false}, s.end - d);
      tl.fromTo(el, {opacity: 1}, {opacity: 0, duration: f, ease: 'power1.in', immediateRender: false}, s.end - f);
    });
  }

  const CUTS = {};

  // show(sel, id) of the skeleton registers its card here.
  CUTS.shot = (sel, id) => {
    const el = typeof sel === 'string' ? document.querySelector(sel) : sel;
    if (el) (registered[id] = registered[id] || []).push(el);
  };

  // True if a cut carries the entry of the scene that starts at t (UI.enter / cam.enter then skip their grow).
  CUTS.carries = t => {
    const p = getPlan();
    return scenes().some(s => Math.abs(t - s.start) < EPS && p[s.id] && !!p[s.id].in);
  };

  CUTS.plan = () => JSON.parse(JSON.stringify(getPlan()));

  CUTS.apply = tl => {
    const list = scenes(), p = getPlan(), shots = shotsOf(list);
    list.forEach(s => {
      const k = p[s.id];
      if (!k || (!k.in && !k.out)) return;
      const w = wrap(s.id);
      if (!w) return;
      const els = [w].concat(shots[s.id] || []);
      if (k.in) enter(tl, s, els, k.in);
      if (k.out) leave(tl, s, els, k.out);
    });
    CUTS.applied = true;
  };

  window.CUTS = CUTS;
})();
