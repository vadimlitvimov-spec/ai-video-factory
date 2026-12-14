/* The pixel Claude crab mascot (owner's request 2026-10-02: «как оригинальный маскот краба Claude», as in the
   Mozg Short tVGMNT6CMS0 and Nick's videos): a flat coral block, two small square eyes, side claws and four
   legs; it walks through scenes and acts with props. Drawn as SVG rectangles, crisp at any size;
   deterministic: every change is a tween or set on the paused timeline you pass.
   Markup: <div id="m1"></div> inside a scene; see reference/mascot-example.html.

   const m = Mascot(tl, '#m1', {x: 820, y: 640, px: 10});   // x, y: top-left on the scene; px: grid pixel (10 → 200 x 160 px)
   m.walk(t, toX, dur)            // walk cycle while moving to toX (faces the direction of travel)
   m.pose(t, 'idle'|'point'|'cheer'|'blink')
   m.prop(t, 'hat'|'magnifier'|'cursor', true|false)
   m.hop(t)                       // a small jump (joy, landing on a result)
   m.say(t, 'текст', dur)         // a pill speech bubble above the head
   m.alive(t0, t1)                // breathing and blinking during a hold
   m.show(t) / m.hide(t)          // pop in / out on the spot */
(function () {
  const PAL = {o: '#d97757', k: '#141414', w: '#ffffff', b: '#3a2a20', r: '#6b4a2e', n: '#3b3779', l: '#f4f7ff'};
  // The crab on a 10 x 8 unit grid, doubled to 20 x 16 so eyes can blink and legs can step.
  const UNIT = [
    '.oooooooo.',
    '.okooooko.',
    'oooooooooo',
    'oooooooooo',
    'oooooooooo',
    '.oooooooo.',
    '.o.o..o.o.',
    '.o.o..o.o.'];
  const twice = rows => rows.flatMap(r => { const w = [...r].map(c => c + c).join(''); return [w, w]; });
  const edit = (rows, f) => rows.map((r, y) => [...r].map((c, x) => f(c, x, y)).join(''));
  const BODY = {idle: twice(UNIT)};
  // eyes are at rows 2-3, cols 4-5 and 14-15: a blink keeps only their lower half
  BODY.blink = edit(BODY.idle, (c, x, y) => (y === 2 && c === 'k') ? 'o' : c);
  // legs at cols 2-3, 6-7, 12-13, 16-17 (rows 12-15): alternate pairs lift by one row
  const lift = pair => edit(BODY.idle, (c, x, y) => (y === 15 && pair.some(p => x === p || x === p + 1)) ? '.' : c);
  BODY.walk1 = lift([2, 12]);
  BODY.walk2 = lift([6, 16]);
  // point: the right claw reaches out
  BODY.point = edit(BODY.idle, (c, x, y) => c).map((r, y) => (y >= 4 && y <= 7) ? r + 'oooo' : r);
  // cheer: claws a little higher and happy ^ ^ eyes
  BODY.cheer = edit(BODY.idle, (c, x, y) => {
    const side = x <= 1 || x >= 18;
    if (side && (y === 8 || y === 9)) return '.';
    if (side && (y === 2 || y === 3)) return 'o';
    const eye = (x >= 3 && x <= 6) || (x >= 13 && x <= 16);
    if (eye && y === 2) return (x === 4 || x === 5 || x === 14 || x === 15) ? 'k' : 'o';
    if (eye && y === 3) return (x === 3 || x === 6 || x === 13 || x === 16) ? 'k' : 'o';
    return c;
  });
  const PROPS = {
    hat: {dx: 2, dy: -5, rows: ['....bbbbbbbb....', '...bbbbbbbbbb...', '...bbbbbbbbbb...', '...rrrrrrrrrr...', 'bbbbbbbbbbbbbbbb']},
    magnifier: {dx: 19, dy: -5, rows: ['.nnnn.', 'nlllln', 'nlllln', 'nlllln', 'nlllln', '.nnnn.', '..nn..', '..nn..', '..nn..']},
    cursor: {dx: 21, dy: 5, rows: ['k......', 'kk.....', 'kwk....', 'kwwk...', 'kwwwk..', 'kwwwwk.', 'kwwkkkk', 'kkwk...', 'k..kk..', '...kk..']},
  };
  const SVGNS = 'http://www.w3.org/2000/svg';
  function draw(rows, px) {
    const g = document.createElementNS(SVGNS, 'g');
    rows.forEach((row, y) => [...row].forEach((c, x) => {
      if (c === '.') return;
      const col = PAL[c];
      const r = document.createElementNS(SVGNS, 'rect');
      r.setAttribute('x', x * px); r.setAttribute('y', y * px);
      r.setAttribute('width', px + .5); r.setAttribute('height', px + .5);
      r.setAttribute('fill', col);
      g.appendChild(r);
    }));
    return g;
  }

  window.Mascot = function (tl, sel, o) {
    const box = typeof sel === 'string' ? document.querySelector(sel) : sel;
    const px = o.px || 10, W = 20 * px, H = 16 * px;
    let x = o.x || 0, facing = 1;
    const y0 = o.y || 0;
    box.style.position = 'absolute';
    box.style.zIndex = 5;  // above sparkles and labels of its scene
    box.style.left = '0px'; box.style.top = '0px';
    box.style.width = W + 'px'; box.style.height = H + 'px';
    const flip = document.createElement('div');
    flip.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:50% 100%`;
    box.appendChild(flip);
    const svg = document.createElementNS(SVGNS, 'svg');
    // room around the body for the reaching claw, the magnifier, the cursor and the hat
    svg.setAttribute('width', W + 10 * px); svg.setAttribute('height', H + 6 * px);
    svg.setAttribute('viewBox', `${-2 * px} ${-6 * px} ${W + 10 * px} ${H + 6 * px}`);
    svg.style.cssText = `position:absolute;left:${-2 * px}px;top:${-6 * px}px;overflow:visible;shape-rendering:crispEdges`;
    flip.appendChild(svg);
    const poses = {};
    Object.keys(BODY).forEach(k => { poses[k] = draw(BODY[k], px); poses[k].style.opacity = k === 'idle' ? 1 : 0; svg.appendChild(poses[k]); });
    const props = {};
    Object.keys(PROPS).forEach(k => {
      // the outer group holds the place; GSAP animates only the inner one (it rewrites the transform attribute)
      const p = PROPS[k], place = document.createElementNS(SVGNS, 'g'), g = draw(p.rows, px);
      place.setAttribute('transform', `translate(${p.dx * px},${p.dy * px})`);
      g.style.opacity = 0;
      place.appendChild(g);
      svg.appendChild(place);
      props[k] = g;
    });
    gsap.set(box, {x, y: y0});

    const setPose = (t, name) => Object.keys(poses).forEach(k => tl.set(poses[k], {opacity: k === name ? 1 : 0}, t));
    const api = {
      pose(t, name) {
        if (!poses[name]) throw new Error('Mascot: no pose ' + name);
        setPose(t, name);
      },
      walk(t, toX, dur = .9) {
        const dir = toX >= x ? 1 : -1;
        if (dir !== facing) { tl.set(flip, {scaleX: dir}, t); facing = dir; }
        for (let s = 0, i = 0; s < dur - .01; s += .12, i++) setPose(t + s, i % 2 ? 'walk2' : 'walk1');
        tl.fromTo(box, {x}, {x: toX, duration: dur, ease: 'none', immediateRender: false}, t);
        for (let s = 0, i = 0; s < dur - .01; s += .12, i++)
          tl.set(flip, {y: i % 2 ? -px * .5 : 0}, t + s);
        tl.set(flip, {y: 0}, t + dur);
        setPose(t + dur, 'idle');
        x = toX;
      },
      prop(t, name, on = true) {
        if (!props[name]) throw new Error('Mascot: no prop ' + name);
        if (on) tl.fromTo(props[name], {opacity: 0, y: -px * 2}, {opacity: 1, y: 0, duration: .18, ease: 'back.out(2)', immediateRender: false}, t);
        else tl.to(props[name], {opacity: 0, duration: .12, immediateRender: false}, t);
      },
      hop(t, h = 3) {
        tl.to(flip, {y: -px * h, duration: .14, ease: 'power2.out', immediateRender: false}, t);
        tl.to(flip, {y: 0, duration: .16, ease: 'bounce.out', immediateRender: false}, t + .14);
      },
      say(t, text, dur = 1.2) {
        // One bubble per line with its text fixed at build time (no textContent changes on the timeline).
        const bubble = document.createElement('div');
        bubble.className = 'mascot-say';
        bubble.textContent = text;
        bubble.style.cssText = `position:absolute;left:${W / 2}px;bottom:${H + 7 * px + 8}px;opacity:0`;
        box.appendChild(bubble);
        gsap.set(bubble, {xPercent: -50});
        tl.fromTo(bubble, {opacity: 0, scale: .7, y: 10}, {opacity: 1, scale: 1, y: 0, duration: .2, ease: 'back.out(2)', immediateRender: false}, t);
        tl.to(bubble, {opacity: 0, duration: .15, immediateRender: false}, t + dur);
      },
      alive(t0, t1) {
        for (let s = t0, i = 0; s < t1 - .3; s += .5, i++) {
          tl.to(flip, {scaleY: i % 2 ? 1 : .96, duration: .5, ease: 'sine.inOut', immediateRender: false}, s);
          if (i % 5 === 3) { setPose(s + .2, 'blink'); setPose(s + .32, 'idle'); }
        }
        tl.set(flip, {scaleY: 1}, t1);
      },
      show(t) { tl.fromTo(box, {opacity: 0, scale: .4}, {opacity: 1, scale: 1, duration: .24, ease: 'back.out(2.4)', immediateRender: false}, t); },
      hide(t) { tl.to(box, {opacity: 0, scale: .4, duration: .16, ease: 'power2.in', immediateRender: false}, t); },
    };
    return api;
  };
})();
