/* Product UI demos for own B-roll (owner 2026-10-04: the donor is the benchmark — the product is shown working
   in a detailed interface: text types, replies arrive, checks turn green, numbers count). Blocks are in ui.css,
   the example is broll/reference/ui-demo-example.html. Deterministic: every change is a tween or a set on the
   paused timeline you pass; nothing reads layout at load. Times come from window.T (S('id').start, M('mark')).

   UI.enter(tl, '#d1-win', t)                    // the main window: visible on the first frame, grows .86 → 1
                                                 // (not where the cut between scenes carries it in, cuts.js)
   UI.pop(tl, '#d1-toast', t)                    // a secondary element appears
   UI.type(tl, '#d1-text', 'Текст поста…', t)    // types letter by letter (≈ 26 chars/s); returns the end time
   UI.chip(tl, '#d1-chip', 1, t)                 // the command chip shows its variant data-i="1"
   UI.swap(tl, '#d1-post', '#d1-thread', t)      // one window changes state: old content leaves, new arrives
   UI.state(tl, '#d3-r1', 'ok', t)               // checklist row: wait → ok | bad (icon and label by CSS)
   UI.highlight(tl, '#d3-l1', t)                 // marker sweep behind a .ui-line (its .ui-hl child)
   UI.remove(tl, '#d3-l1', t, {h: 50})           // the line fades and collapses, lines below move up
   UI.resize(tl, '#d1-body', 450, 760, t)        // the window grows with its new state (with UI.swap)
   UI.fill(tl, '#d4-bar', .86, t)                // progress bar to 86 %
   UI.count(tl, '#d4-num', 0, 1284, t, .9)       // number rolls (ru-RU grouping; {suffix: ' %'})
   const cur = UI.cursor('#d1', 700, 1100)       // a pointer in the scene, at x, y
   UI.click(tl, cur, '#d1-btn', 760, 560, t)     // the pointer travels to x, y and presses the button
   UI.ring(tl, '#d2-pass', t)                    // a red ring marks the exact field/line at fault (.ui-ring; 'ok' → green)
   UI.flag(tl, '#d2-pass-flag', t)               // a callout «! Пароль в открытом виде» pops beside it (.ui-callout)
   Show, don't tell (owner 2026-10-05): the problem is marked ON the element (ring + 2–4-word callout), not
   explained by a sentence inside the window. Put the callout inside the window or beside it in the scene:
   .ui-win has overflow:hidden and cuts whatever sticks out. */
(function () {
  const $ = sel => typeof sel === 'string' ? document.querySelector(sel) : sel;
  const UI = {};

  UI.enter = (tl, sel, t, d = .36) => {
    // Where the cut between scenes carries the scene in (cuts.js, owner 2026-10-08), no grow of its own.
    if (window.CUTS && CUTS.carries(t)) return;
    tl.fromTo(sel, {scale: .86}, {scale: 1, duration: d, ease: 'power3.out'}, t);
  };

  // No overshoot (owner 2026-10-08, HeyGen motion language): long-tail settle instead of a spring.
  UI.pop = (tl, sel, t, d = .3) => {
    tl.fromTo(sel, {opacity: 0, y: 18, scale: .94}, {opacity: 1, y: 0, scale: 1, duration: d, ease: 'power3.out'}, t);
  };

  // Letters exist from the start (layout and wrapping never jump) and become visible one by one.
  // One call per DOM element, even across timelines: replacing its spans would orphan earlier tweens.
  // Use separate target elements for separate text states. Clearing a timeline does not release its target.
  const typedTargets = new WeakSet();
  UI.type = (tl, sel, text, t, o = {}) => {
    const el = $(sel), cps = o.cps || 26;
    if (!el) throw new Error('UI.type: target not found: ' + sel);
    if (typedTargets.has(el)) {
      throw new Error('UI.type: target already registered (' + (el.id ? '#' + el.id : el.tagName) +
        '); use a separate element for each text state');
    }
    typedTargets.add(el);
    el.textContent = '';
    const chars = Array.from(text).map(ch => {
      const s = document.createElement('span');
      s.textContent = ch;
      s.style.opacity = 0;
      el.appendChild(s);
      return s;
    });
    chars.forEach((s, i) => tl.set(s, {opacity: 1}, t + i / cps));
    return t + chars.length / cps;
  };

  UI.chip = (tl, sel, i, t) => {
    $(sel).querySelectorAll('[data-i]').forEach(s => {
      tl.set(s, {display: String(i) === s.dataset.i ? 'inline' : 'none'}, t);
    });
    tl.fromTo(sel, {scale: 1.12}, {scale: 1, duration: .25, ease: 'back.out(2)', immediateRender: false}, t);
  };

  UI.swap = (tl, outSel, inSel, t) => {
    gsap.set(inSel, {opacity: 0});
    tl.to(outSel, {opacity: 0, y: -36, duration: .24, ease: 'power2.in'}, t);
    tl.fromTo(inSel, {opacity: 0, y: 44}, {opacity: 1, y: 0, duration: .34, ease: 'power3.out', immediateRender: false}, t + .14);
  };

  UI.state = (tl, sel, state, t) => {
    tl.set(sel, {attr: {'data-state': state}}, t);
    tl.fromTo($(sel).querySelector('.ui-st'), {scale: .6}, {scale: 1, duration: .3, ease: 'back.out(2.4)', immediateRender: false}, t);
  };

  UI.highlight = (tl, sel, t, d = .32) => {
    tl.fromTo($(sel).querySelector('.ui-hl'), {scaleX: 0}, {scaleX: 1, duration: d, ease: 'power2.out', immediateRender: false}, t);
  };

  // The text fades first, then the line closes (clipped by .ui-line overflow) and the lines below move up.
  UI.remove = (tl, sel, t, o = {}) => {
    const d = o.d || .4;
    tl.fromTo(sel, {opacity: 1}, {opacity: 0, duration: d * .45, ease: 'power1.in', immediateRender: false}, t);
    tl.fromTo(sel, {maxHeight: o.h || 50}, {maxHeight: 0, duration: d, ease: 'power2.inOut', immediateRender: false}, t + d * .2);
  };

  // A window (or any block) changes height with its new state; pair it with UI.swap.
  UI.resize = (tl, sel, from, to, t, d = .4) => {
    tl.fromTo(sel, {height: from}, {height: to, duration: d, ease: 'power3.inOut', immediateRender: false}, t);
  };

  UI.fill = (tl, sel, frac, t, d = .8, from = 0) => {
    tl.fromTo($(sel).querySelector('.ui-fill'), {scaleX: from}, {scaleX: frac, duration: d, ease: 'power2.out', immediateRender: false}, t);
  };

  UI.count = (tl, sel, from, to, t, d = .9, o = {}) => {
    const el = $(sel), fmt = v => (o.prefix || '') + Math.round(v).toLocaleString('ru-RU') + (o.suffix || '');
    el.textContent = fmt(from);
    const p = {v: from};
    tl.to(p, {v: to, duration: d, ease: 'power2.out', onUpdate: () => { el.textContent = fmt(p.v); }}, t);
  };

  UI.cursor = (sceneSel, x, y) => {
    const c = document.createElement('div');
    c.className = 'ui-cursor';
    c.innerHTML = '<svg viewBox="0 0 64 64" width="64" height="64"><path d="M10 6 L10 50 L22 39 L31 58 L39 54 L30 36 L46 36 Z" ' +
      'fill="#141414" stroke="#fff" stroke-width="4" stroke-linejoin="round"/></svg>';
    $(sceneSel).appendChild(c);
    gsap.set(c, {x, y});
    return c;
  };

  UI.click = (tl, cursor, btnSel, x, y, t, d = .5) => {
    tl.to(cursor, {x, y, duration: d, ease: 'power2.inOut'}, t);
    tl.to(cursor, {scale: .85, duration: .08, yoyo: true, repeat: 1, ease: 'power1.inOut'}, t + d);
    tl.to(btnSel, {scale: .92, duration: .08, yoyo: true, repeat: 1, ease: 'power1.inOut'}, t + d);
    return t + d + .16;
  };

  // A callout (.ui-callout, absolutely placed next to its element) pops in; hidden before t.
  UI.flag = (tl, sel, t, d = .26) => {
    tl.fromTo(sel, {opacity: 0, scale: .6, x: -14}, {opacity: 1, scale: 1, x: 0, duration: d, ease: 'back.out(2.2)'}, t);
  };

  // The ring of a .ui-ring element lights up red (or green with kind 'ok'); transparent before t.
  UI.ring = (tl, sel, t, kind = 'bad', d = .22) => {
    const on = kind === 'ok' ? 'rgba(22,163,74,1)' : 'rgba(220,38,38,1)';
    tl.fromTo(sel, {outlineColor: 'rgba(220,38,38,0)'}, {outlineColor: on, duration: d, ease: 'power2.out'}, t);
    tl.fromTo(sel, {scale: 1}, {scale: 1.03, duration: d / 2, yoyo: true, repeat: 1, ease: 'power1.inOut', immediateRender: false}, t);
  };

  window.UI = UI;
})();
