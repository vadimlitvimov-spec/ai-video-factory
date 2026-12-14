// Анимация слайдов-карточек (20.10.2026): как anim.js — фото, заголовок по словам, элементы по data-атрибутам, — и до
// вставок подгонка: строки заголовка обложки и концовки — в ширину (data-fitw), текст карточки — так, чтобы окну под
// ним осталось место, окно — в масштабе места (окна библиотеки рассчитаны на ~640 px шириной; на карточке они
// крупнее в k раз). Вставки меряют своё место, поэтому подгонка идёт раньше них, когда загружены шрифты.
(function(){
  const tl = gsap.timeline({paused:true});
  const has = s => document.querySelector(s);
  if (has('#photo')) tl.fromTo('#photo', {scale:1.0}, {scale:1.04, duration:12, ease:'none'}, 0);
  document.querySelectorAll('.shade-b, .shade-t, .burn').forEach(el => tl.fromTo(el, {opacity:0}, {opacity:1, duration:.5}, 0));
  if (has('#foot')) tl.fromTo('#foot', {opacity:0}, {opacity:1, duration:.4}, .05);
  // Б1 (27.10): words come quicker and the brush under the main word draws itself right after them
  if (has('.h .w')) tl.fromTo('.h .w', {opacity:0, y:16, filter:'blur(6px)'},
                              {opacity:1, y:0, filter:'blur(0px)', duration:.3, ease:'power3.out', stagger:.035}, .08);
  document.querySelectorAll('.brush path').forEach(path => {
    const len = path.getTotalLength();
    tl.fromTo(path, {strokeDasharray:len, strokeDashoffset:len}, {strokeDashoffset:0, duration:.35, ease:'power2.out'},
              path.classList.contains('thin') ? .42 : .3);
  });
  document.querySelectorAll('[data-in]').forEach(el => {
    const t = +el.dataset.in, fx = el.dataset.fx || 'up';
    if (fx === 'pop') tl.fromTo(el, {opacity:0, scale:.86, y:18}, {opacity:1, scale:1, y:0, duration:.32, ease:'back.out(1.6)'}, t);
    else if (fx === 'fade') tl.fromTo(el, {opacity:0}, {opacity:1, duration:.25}, t);
    else if (fx === 'left') tl.fromTo(el, {opacity:0, x:-14}, {opacity:1, x:0, duration:.28, ease:'power3.out'}, t);
    else tl.fromTo(el, {opacity:0, y:14}, {opacity:1, y:0, duration:.3, ease:'power3.out'}, t);
  });
  document.querySelectorAll('[data-grow]').forEach(el => {
    tl.fromTo(el, {scaleX:+(el.dataset.from || 0)}, {scaleX:1, duration:+(el.dataset.dur || .9), ease:'power2.out'}, +el.dataset.grow);
  });
  document.querySelectorAll('[data-count]').forEach(el => {
    const o = {v:+(el.dataset.from || 0)};
    tl.to(o, {v:+el.dataset.to, duration:+(el.dataset.dur || .9), ease:'power2.out', onUpdate:() => { el.textContent = Math.round(o.v); }}, +el.dataset.count);
  });
  const cue = document.querySelector('#cue svg');
  if (cue) tl.to(cue, {x:9, duration:.4, ease:'sine.inOut', yoyo:true, repeat:11}, 1.2);
  if (window.__slideExtra) window.__slideExtra(tl);

  const fitted = window.__fit = {};  // name -> [as written, fitted] px (crs reads it for the warnings)
  function fit() {
    document.querySelectorAll('[data-fitw]').forEach(el => {
      const max = +el.dataset.fitw, lines = [...el.querySelectorAll('.ln')];
      if (!lines.length) return;
      let fs = parseFloat(getComputedStyle(el).fontSize);
      const was = fs, min = Math.round(was * .55);
      while (Math.max(...lines.map(l => l.offsetWidth)) > max && fs > min) { fs -= 2; el.style.fontSize = fs + 'px'; }
      fitted[el.dataset.name || 'заголовок'] = [Math.round(was), Math.round(fs)];
    });
    const col = document.querySelector('.c-col');
    if (!col) return;
    const h = col.querySelector('.c-h'), p = col.querySelector('.c-p'), slot = col.querySelector('.c-slot');
    const h0 = h ? parseFloat(getComputedStyle(h).fontSize) : 0, p0 = p ? parseFloat(getComputedStyle(p).fontSize) : 0;
    // the window keeps at least 400 px under the text; a card without a window keeps its text inside the column. The
    // headline gives way first (80 → 70: two lines give 20 px), then the text (38 → 33), then both a little more
    const need = col.querySelector('.c-row') ? 330 : 400;  // Б1: the row under the window takes its own room
    const tight = () => slot ? slot.clientHeight < need : col.scrollHeight > col.clientHeight + 1;
    for (const [el, floor, step] of [[h, 70, 2], [p, 33, 1], [h, 62, 2], [p, 30, 1]]) {
      if (!el) continue;
      let fs = parseFloat(getComputedStyle(el).fontSize);
      while (tight() && fs > floor) { fs -= step; el.style.fontSize = fs + 'px'; }
    }
    if (h) fitted['заголовок'] = [Math.round(h0), Math.round(parseFloat(getComputedStyle(h).fontSize))];
    if (p) fitted['текст'] = [Math.round(p0), Math.round(parseFloat(getComputedStyle(p).fontSize))];
    const ins = slot && slot.querySelector('#ins');
    if (ins) {
      const W = slot.clientWidth, H = slot.clientHeight, k = Math.max(1, Math.min(1.5, W / 640));
      ins.style.width = (W / k) + 'px';
      ins.style.height = (H / k) + 'px';
      ins.style.transform = 'scale(' + k + ')';
      ins.style.transformOrigin = '0 0';
      ins.dataset.k = k.toFixed(3);
    }
  }

  // light mode: the library insert and the crab (inserts/sNN.html, sNN-crab.html) put functions into window.__extras;
  // one failing never breaks the slide — crs preview / slide shows it to the builder. A function may be async.
  const fail = e => (window.__insErrors = window.__insErrors || []).push(String(e && e.stack || e).slice(0, 300));
  document.fonts.ready.then(() => {
    try { fit(); } catch (e) { fail(e); }
    const pending = [];
    // Б1 (27.10): the library windows (their code works in #ins) play 1.8× faster on their own timeline — their own
    // times stay as written; the crab keeps the slide's pace
    const fast = gsap.timeline();
    tl.add(fast, 0);
    fast.timeScale(1.8);
    (window.__extras || []).forEach(f => {
      try {
        const r = f(/#ins\b/.test(String(f)) ? fast : tl);
        if (r && typeof r.then === 'function') pending.push(r.catch(fail));
      } catch (e) { fail(e); }
    });
    if (pending.length) Promise.all(pending).then(() => { window.__timelines['main'] = tl; });
    else window.__timelines['main'] = tl;
  });
})();
