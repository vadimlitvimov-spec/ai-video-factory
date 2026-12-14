/* Accent pieces for own B-roll — see fx.css and broll/reference/fx-example.html.
   Deterministic: every change is a tween placed on the paused timeline you pass; random spreads are
   seeded, so every render draws the same frames. Times come from window.T (never absolute seconds).

   FX.pill(tl, '#s03-pill', t)                         // label under an object pops in
   FX.strike(tl, '#s01-price', t)                      // red line crosses a .strikable price
   FX.sparkle(tl, '#s04', x, y, t, {n: 16, seed: 3})   // short burst of particles around a result
   FX.klist(tl, '#c3-list', [{text: 'шрифты', t: t1}, {text: 'ЦВЕТА', t: t2, accent: true}], {seed: 7})
   FX.cta(tl, '#cta', t, {hold: 3})                    // full-screen CTA card: Telegram icon, kicker, key word, sub, orbs */
(function () {
  function rng(seed) {
    let s = (seed >>> 0) || 1;
    return () => (s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296;
  }
  const $ = sel => typeof sel === 'string' ? document.querySelector(sel) : sel;
  const FX = {};

  FX.pill = (tl, sel, t, d = .3) => {
    // No overshoot (owner 2026-10-08, HeyGen motion language): long-tail settle instead of a spring.
    tl.fromTo(sel, {opacity: 0, scale: .82, y: 12}, {opacity: 1, scale: 1, y: 0, duration: d, ease: 'power3.out'}, t);
  };

  FX.strike = (tl, sel, t, d = .32) => {
    const line = $(sel).querySelector('.fx-strike');
    if (!line) throw new Error('FX.strike: put <i class="fx-strike"></i> inside the .strikable element');
    tl.fromTo(line, {scaleX: 0}, {scaleX: 1, duration: d, ease: 'power3.inOut', immediateRender: false}, t);
  };

  FX.sparkle = (tl, sel, x, y, t, o = {}) => {
    const box = $(sel), r = rng(o.seed || 1), n = o.n || 14;
    const colors = o.colors || ['#d97757', '#f2c94c', '#141414', '#d97757'];
    for (let i = 0; i < n; i++) {
      const p = document.createElement('div');
      p.className = 'fx-spark';
      p.style.background = colors[i % colors.length];
      const size = 16 + r() * 14;
      p.style.width = p.style.height = size + 'px';
      box.appendChild(p);
      const a = (i / n) * Math.PI * 2 + r() * .5, dist = (o.radius || 230) * (.55 + r() * .6);
      gsap.set(p, {x: x - size / 2, y: y - size / 2, rotation: r() * 90});
      tl.fromTo(p, {opacity: 1, x: x - size / 2, y: y - size / 2, scale: 1},
        {x: x - size / 2 + Math.cos(a) * dist, y: y - size / 2 + Math.sin(a) * dist, rotation: '+=' + (90 + r() * 180),
         scale: .2, duration: .55 + r() * .2, ease: 'power3.out', immediateRender: false}, t);
      tl.to(p, {opacity: 0, duration: .22, immediateRender: false}, t + .4 + r() * .15);
    }
  };

  // Words slam in one by one on their own spoken words; earlier words stay. Sizes and tilts alternate.
  FX.klist = (tl, sel, items, o = {}) => {
    const box = $(sel), r = rng(o.seed || 7);
    const sizes = o.sizes || [132, 184, 150, 168];
    const top = o.top || 620, step = o.step || 190;
    items.forEach((it, i) => {
      const w = document.createElement('div');
      w.className = 'klist-word' + (it.accent ? ' accent' : '');
      w.textContent = it.text;
      w.style.fontSize = (it.size || sizes[i % sizes.length]) + 'px';
      box.appendChild(w);
      // Centred by xPercent: no layout is read at load time (the scene may still be hidden then).
      const x = (o.cx || 540) + (i % 2 ? 1 : -1) * (40 + r() * 60);
      const y = top + i * step;
      const rot = (r() - .5) * 14;
      gsap.set(w, {x, y, xPercent: -50});
      tl.fromTo(w, {opacity: 0, scale: 1.45, rotation: rot * 2.2, x, y: y - 30, xPercent: -50, filter: 'blur(8px)'},
        {opacity: 1, scale: 1, rotation: rot, x, y, xPercent: -50, filter: 'blur(0px)', duration: .26, ease: 'back.out(1.6)',
         immediateRender: false}, it.t);
    });
  };

  // The Telegram logo in its own blue (owner's choice 2026-10-05 over a coral one).
  const TG_SVG = '<svg viewBox="0 0 240 240"><defs><linearGradient id="cta-tg-g" x1="0.5" y1="0" x2="0.5" y2="1">' +
    '<stop offset="0" stop-color="#2AABEE"/><stop offset="1" stop-color="#229ED9"/></linearGradient></defs>' +
    '<circle cx="120" cy="120" r="120" fill="url(#cta-tg-g)"/><path fill="#fff" d="M53.9 117.7c35-15.2 58.3-25.3 70-30.2 ' +
    '33.3-13.9 40.3-16.3 44.8-16.4 1 0 3.2.2 4.7 1.4 1.2 1 1.5 2.3 1.7 3.3s.4 3.1.2 4.7c-1.8 19-9.6 65.1-13.6 86.3-1.7 9-5 ' +
    '12-8.2 12.3-7 .6-12.3-4.6-19-9-10.6-6.9-16.5-11.2-26.8-18-11.9-7.8-4.2-12.1 2.6-19.1 1.8-1.8 32.5-29.8 33.1-32.3.1-.3.1' +
    '-1.5-.6-2.1-.7-.6-1.7-.4-2.5-.2-1.1.2-17.9 11.4-50.6 33.5-4.8 3.3-9.1 4.9-13 4.8-4.3-.1-12.5-2.4-18.7-4.4-7.5-2.4-13.5' +
    '-3.7-13-7.9.3-2.2 3.3-4.4 8.9-6.7z"/></svg>';

  // Full-screen CTA card: Telegram icon, kicker, key word (coral, big), sub line; orbs and rings drift during the hold.
  // The icon goes into .cta-tg; a card whose words speak of Телеграм gets it even without the element.
  FX.cta = (tl, sel, t, o = {}) => {
    const box = $(sel), q = c => box.querySelector(c);
    const hold = o.hold || 3;
    let tg = q('.cta-tg');
    if (!tg && /телеграм/i.test(box.textContent)) {
      tg = document.createElement('div');
      tg.className = 'cta-tg';
      box.insertBefore(tg, q('.cta-line'));
    }
    if (tg && !tg.firstElementChild) tg.innerHTML = TG_SVG;
    if (tg) {
      tl.fromTo(tg, {opacity: .4, scale: .55, rotation: -14}, {opacity: 1, scale: 1, rotation: 0, duration: .45, ease: 'back.out(1.8)'}, t);
      tl.to(tg, {y: -14, duration: hold, ease: 'sine.inOut'}, t + .5);
    }
    // The key word fits the width by its length (no layout read): wide Cyrillic capitals ≈ .82 em.
    const key = q('.cta-key');
    if (!key.style.fontSize) key.style.fontSize = Math.min(230, Math.floor(940 / (key.textContent.trim().length * .82))) + 'px';
    // Something is on screen from the first frame after the cut: kicker and orbs start half-visible.
    tl.fromTo(q('.cta-grid'), {opacity: .3, scale: .9}, {opacity: 1, scale: 1, duration: .5, ease: 'power2.out'}, t);
    tl.fromTo(q('.cta-kicker'), {opacity: .35, y: 30, filter: 'blur(10px)'}, {opacity: 1, y: 0, filter: 'blur(0px)', duration: .35, ease: 'power3.out'}, t);
    tl.fromTo(key, {opacity: 0, scale: 1.35, filter: 'blur(14px)'}, {opacity: 1, scale: 1, filter: 'blur(0px)', duration: .38, ease: 'back.out(1.7)'}, t + .28);
    const sub = q('.cta-sub');
    if (sub) tl.fromTo(sub, {opacity: 0, y: 20}, {opacity: 1, y: 0, duration: .3, ease: 'power2.out'}, t + .7);
    box.querySelectorAll('.cta-orb, .cta-ring').forEach((e, i) => {
      tl.fromTo(e, {opacity: .5, scale: .6, rotation: -20}, {opacity: 1, scale: 1, rotation: 0, duration: .5, ease: 'back.out(1.6)'}, t + .06 * i);
      tl.to(e, {y: (i % 2 ? -1 : 1) * 26, rotation: (i % 2 ? -1 : 1) * 24, duration: hold, ease: 'sine.inOut'}, t + .6);
    });
  };

  window.FX = FX;
})();
