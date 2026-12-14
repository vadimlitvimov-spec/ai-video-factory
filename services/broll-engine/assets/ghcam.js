/* GitHub camera — see ghcam.css and broll/reference/github-camera-example.html.
   Deterministic: every change is a tween placed on the paused timeline you pass; nothing runs on its own.
   Coordinates are pixels of the shot PNG from `obr github-page` (its JSON boxes), sizes come from the
   inline style of .ghcam, so nothing depends on layout at load time. Cards are rounded with a soft
   shadow; frame no.10 is not used in this mode (owner, 2026-10-01).

   const cam = GHCam(tl, '#gh1');        // after the markup exists, before window.__timelines['main'] = tl
   cam.enter(t)                          // card already visible on the first frame, grows .86 → 1 (not where the cut carries it in, cuts.js)
   cam.mark(card, 'name', t)             // marker sweeps left → right over that .ghcam-mark box
   cam.pan(card, [x, y, w], t)           // camera moves inside a card to another crop (scroll / zoom)
   cam.hop(card, ['mit', 'stars'], t, .35)  // yellow outline jumps over README badges
   cam.push(card, t)                     // the strip slides to another card, like a carousel
   cam.focus(card, 'n', t)               // the rest of the page dims, coral corner brackets snap around a mark
   cam.lift(card, 'n', t, 1.5)           // that piece of the page comes forward from its exact place and grows
   A shot from `obr github-page` gets the GitHub badge on the card corner by itself (pops in with cam.enter).
   The same camera serves any page from `obr page-shot` (article, docs, product site): add class `light` to
   .ghcam for a light page, see broll/reference/page-camera-example.html. */
(function () {
  const nums = s => String(s).split(',').map(Number);
  // GitHub mark (Octicons «mark-github») for the corner badge of repository cards.
  const GH_SVG = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07' +
    '.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 ' +
    '1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36' +
    '-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 ' +
    '2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 ' +
    '8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
  window.GHCam = function (tl, root, opts) {
    root = typeof root === 'string' ? document.querySelector(root) : root;
    opts = opts || {};
    const gap = opts.gap == null ? 56 : opts.gap;
    const W = parseFloat(root.style.width), H = parseFloat(root.style.height);
    if (!W || !H) throw new Error('GHCam: .ghcam needs inline width and height in px');
    const strip = root.querySelector('.ghcam-strip');
    const cards = [...root.querySelectorAll('.ghcam-card')].map((card, i) => {
      card.style.left = (i * (W + gap)) + 'px';
      const layer = card.querySelector('.ghcam-layer');
      const [iw, ih] = nums(layer.dataset.size);
      const c = {card, layer, iw, ih, dpr: +(layer.dataset.dpr || 2), vw: W, vh: H, crop: nums(layer.dataset.crop)};
      layer.style.width = iw + 'px';
      layer.style.height = ih + 'px';
      gsap.set(layer, view(c, c.crop));
      card.querySelectorAll('.ghcam-mark').forEach(m => {
        const [x, y, w, h] = nums(m.dataset.box), p = +(m.dataset.pad || 6 * c.dpr);
        m._r = {t: y - p, l: x - p, b: ih - (y + h + p), from: iw - (x - p), to: iw - (x + w + p)};
        m.style.clipPath = inset(m._r, m._r.from);
      });
      card.querySelectorAll('.ghcam-outline').forEach(o => {
        const [x, y, w, h] = nums(o.dataset.box), p = 4 * c.dpr;
        Object.assign(o.style, {left: (x - p) + 'px', top: (y - p) + 'px', width: (w + 2 * p) + 'px', height: (h + 2 * p) + 'px'});
      });
      return c;
    });
    // The GitHub badge on the card corner (owner's request 2026-10-05): added by itself when the camera shows a
    // shot from `obr github-page` (assets/github/); pages from `obr page-shot` get none unless the page is on
    // github.com and .ghcam has data-github="true" (KGGpiYJWXHU 8.10: README sections shot by page-shot). {badge: false}
    // turns it off.
    let badge = null;
    if (opts.badge !== false && (root.dataset.github === 'true' || root.querySelector('img[src*="assets/github/"]'))) {
      badge = document.createElement('div');
      badge.className = 'ghcam-badge';
      badge.innerHTML = GH_SVG;
      root.appendChild(badge);
    }
    let current = 0;
    const foci = {};
    gsap.set(strip, {x: 0});
    // Cards wait off-screen; hide them until the strip slides to them, so none peeks in at the edge.
    cards.slice(1).forEach(c => gsap.set(c.card, {autoAlpha: 0}));

    function view(c, crop) {
      const s = c.vw / crop[2];
      return {x: -crop[0] * s, y: -crop[1] * s, scale: s};
    }
    function inset(r, right) {
      return `inset(${r.t}px ${right}px ${r.b}px ${r.l}px)`;
    }
    function el(card, kind, name) {
      const e = cards[card].card.querySelector(`.ghcam-${kind}[data-${kind}="${name}"]`);
      if (!e) throw new Error(`GHCam: no .ghcam-${kind} "${name}" in card ${card}`);
      return e;
    }
    return {
      enter(t, d = .38, from = .86) {
        // Where the cut between scenes carries the card in (cuts.js, owner 2026-10-08), it does not grow by itself.
        if (!(window.CUTS && CUTS.carries(t))) tl.fromTo(root, {scale: from}, {scale: 1, duration: d, ease: 'power3.out'}, t);
        if (badge) tl.fromTo(badge, {opacity: .5, scale: .5, rotation: -25},
                             {opacity: 1, scale: 1, rotation: 0, duration: .4, ease: 'back.out(2)'}, t + .1);
      },
      mark(card, name, t, d = .38) {
        const m = el(card, 'mark', name);
        tl.fromTo(m, {clipPath: inset(m._r, m._r.from)}, {clipPath: inset(m._r, m._r.to), duration: d, ease: 'power2.inOut',
                                                           immediateRender: false}, t);
      },
      pan(card, crop, t, d = .45, ease = 'power2.inOut') {
        const c = cards[card];
        tl.fromTo(c.layer, view(c, c.crop), Object.assign(view(c, crop), {duration: d, ease, immediateRender: false}), t);
        c.crop = crop;
      },
      hop(card, names, t, step = .35) {
        const c = cards[card], s = c.vw / c.crop[2];
        names.forEach((name, i) => {
          const o = el(card, 'outline', name);
          o.style.borderWidth = (4 / s) + 'px';
          tl.fromTo(o, {opacity: 0, scale: 1.12}, {opacity: 1, scale: 1, duration: .16, ease: 'back.out(2)', immediateRender: false}, t + i * step);
          if (i < names.length - 1) tl.to(o, {opacity: 0, duration: .1, immediateRender: false}, t + (i + 1) * step);
        });
      },
      push(card, t, d = .34) {
        tl.set(cards[card].card, {autoAlpha: 1}, t);
        tl.fromTo(strip, {x: -current * (W + gap)}, {x: -card * (W + gap), duration: d, ease: 'power3.inOut', immediateRender: false}, t);
        current = card;
      },
      // Sizes of the brackets and of the lifted piece follow the crop the camera has at the moment of the call
      // (calls go in time order, like the example), so they look the same on screen at any zoom.
      focus(card, name, t, d = .28) {
        const c = cards[card], [x, y, w, h] = nums(el(card, 'mark', name).dataset.box), s = c.vw / c.crop[2], p = 6 * c.dpr;
        const f = document.createElement('div');
        f.className = 'ghcam-focus';
        Object.assign(f.style, {left: (x - p) + 'px', top: (y - p) + 'px', width: (w + 2 * p) + 'px', height: (h + 2 * p) + 'px',
                                borderRadius: (10 / s) + 'px', boxShadow: `0 0 0 ${Math.ceil(Math.max(c.iw, c.ih))}px rgba(13,17,23,.34)`});
        ['tl', 'tr', 'bl', 'br'].forEach(k => {
          const b = document.createElement('i');
          b.className = k;
          Object.assign(b.style, {width: (34 / s) + 'px', height: (34 / s) + 'px', borderWidth: (7 / s) + 'px', margin: (-9 / s) + 'px'});
          f.appendChild(b);
        });
        c.layer.appendChild(f);
        tl.fromTo(f, {opacity: 0, scale: 1.18}, {opacity: 1, scale: 1, duration: d, ease: 'back.out(2.2)', immediateRender: false}, t);
        foci[card + ':' + name] = f;
        return f;
      },
      lift(card, name, t, k = 1.5, d = .4) {
        // padding = the marker band of page-shot (4 css px) and no more, so the next word does not peek in
        const c = cards[card], m = el(card, 'mark', name), [x, y, w, h] = nums(m.dataset.box), s = c.vw / c.crop[2], p = 4 * c.dpr + 1;
        const box = document.createElement('div'), img = document.createElement('img');
        box.className = 'ghcam-lift';
        Object.assign(box.style, {left: (x - p) + 'px', top: (y - p) + 'px', width: (w + 2 * p) + 'px', height: (h + 2 * p) + 'px',
                                  borderRadius: (12 / s) + 'px', boxShadow: `0 ${16 / s}px ${40 / s}px rgba(20,24,31,.32)`});
        img.src = m.getAttribute('src');
        Object.assign(img.style, {left: (p - x) + 'px', top: (p - y) + 'px', width: c.iw + 'px', height: c.ih + 'px'});
        box.appendChild(img);
        c.layer.appendChild(box);
        tl.fromTo(box, {opacity: 0, scale: 1}, {opacity: 1, duration: .01, immediateRender: false}, t);
        tl.to(box, {scale: k, duration: d, ease: 'power3.out', immediateRender: false}, t);
        // brackets of a focus on the same place grow with it and stay around the lifted piece
        const f = foci[card + ':' + name];
        if (f) tl.to(f, {scale: k, duration: d, ease: 'power3.out', immediateRender: false}, t);
        return box;
      }
    };
  };
})();
