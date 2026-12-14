// Общая анимация слайдов: фото, заголовок по словам, затем элементы по data-атрибутам.
// data-in="t" (+ data-fx="pop|fade|left|up"), data-grow="t" (+ data-from, data-dur), data-count="t" data-to,
// path[data-draw="t"] — оранжевый круг, data-on="t" — включение (фон и цвет), data-knob="t" — переключатель,
// data-zoom="k" (+ data-at) — медленный наезд на скриншот сайта.
(function(){
  const tl = gsap.timeline({paused:true});
  tl.fromTo('#photo', {scale:1.0}, {scale:1.04, duration:12, ease:'none'}, 0);
  tl.fromTo('.burn', {opacity:0}, {opacity:1, duration:.5}, 0);
  tl.fromTo('#foot', {opacity:0}, {opacity:1, duration:.4}, .05);
  tl.fromTo('.h .w', {opacity:0, y:24, filter:'blur(10px)'},
            {opacity:1, y:0, filter:'blur(0px)', duration:.4, ease:'power3.out', stagger:.1}, .15);
  if (document.querySelector('.h .br')) tl.fromTo('.h .br', {scale:.5}, {scale:1, duration:.3, ease:'back.out(2.4)', stagger:.25}, .6);
  document.querySelectorAll('[data-in]').forEach(el => {
    const t = +el.dataset.in, fx = el.dataset.fx || 'up';
    if (fx === 'pop') tl.fromTo(el, {opacity:0, scale:.86, y:24}, {opacity:1, scale:1, y:0, duration:.42, ease:'back.out(1.6)'}, t);
    else if (fx === 'fade') tl.fromTo(el, {opacity:0}, {opacity:1, duration:.35}, t);
    else if (fx === 'left') tl.fromTo(el, {opacity:0, x:-16}, {opacity:1, x:0, duration:.35, ease:'power3.out'}, t);
    else tl.fromTo(el, {opacity:0, y:16}, {opacity:1, y:0, duration:.4, ease:'power3.out'}, t);
  });
  document.querySelectorAll('[data-grow]').forEach(el => {
    tl.fromTo(el, {scaleX:+(el.dataset.from || 0)}, {scaleX:1, duration:+(el.dataset.dur || .9), ease:'power2.out'}, +el.dataset.grow);
  });
  document.querySelectorAll('[data-count]').forEach(el => {
    const o = {v:+(el.dataset.from || 0)};
    tl.to(o, {v:+el.dataset.to, duration:+(el.dataset.dur || .9), ease:'power2.out', onUpdate:() => { el.textContent = Math.round(o.v); }}, +el.dataset.count);
  });
  document.querySelectorAll('[data-on]').forEach(el => {
    tl.fromTo(el, {backgroundColor:el.dataset.offbg || 'rgba(0,0,0,0)', color:el.dataset.offc || '#555555'},
                  {backgroundColor:el.dataset.onbg || '#141414', color:el.dataset.onc || '#ffffff', duration:.2}, +el.dataset.on);
  });
  document.querySelectorAll('[data-knob]').forEach(el => {
    tl.fromTo(el, {x:0}, {x:24, duration:.25, ease:'power2.inOut'}, +el.dataset.knob);
  });
  document.querySelectorAll('[data-zoom]').forEach(el => {
    const at = +(el.dataset.at || 1.2);
    tl.fromTo(el, {scale:1}, {scale:+el.dataset.zoom, duration:12 - at, ease:'none'}, at);
  });
  document.querySelectorAll('path[data-draw]').forEach(p => {
    const L = p.getTotalLength(); p.style.strokeDasharray = L;
    tl.fromTo(p, {strokeDashoffset:L}, {strokeDashoffset:0, duration:.6, ease:'power2.inOut'}, +p.dataset.draw);
  });
  const cue = document.querySelector('#cue svg');
  if (cue) tl.to(cue, {x:9, duration:.4, ease:'sine.inOut', yoyo:true, repeat:11}, 2.2);
  // веер карточек: из стопки раскрывается в веер (data-fan="угол")
  document.querySelectorAll('[data-fan]').forEach((el, i) => {
    tl.fromTo(el, {rotation:0, x:0, opacity:0}, {rotation:+el.dataset.fan, x:+(el.dataset.dx || 0), opacity:1,
      duration:.55, ease:'back.out(1.4)'}, 1.2 + i * .12);
  });
  // слайд со своей сценой (краб): crs вставляет window.__slideExtra
  if (window.__slideExtra) window.__slideExtra(tl);
  // лёгкий режим: вставка из библиотеки и краб (inserts/sNN.html, sNN-crab.html) кладут функции в window.__extras;
  // ошибка одной не ломает слайд — crs preview / slide покажет её сборщику. Функция может быть async (await
  // Live.ready()): тогда таймлайн регистрируется, когда все дособирались
  const fail = e => (window.__insErrors = window.__insErrors || []).push(String(e && e.stack || e).slice(0, 300));
  const pending = [];
  (window.__extras || []).forEach(f => {
    try { const r = f(tl); if (r && typeof r.then === 'function') pending.push(r.catch(fail)); } catch (e) { fail(e); }
  });
  if (pending.length) Promise.all(pending).then(() => { window.__timelines['main'] = tl; });
  else window.__timelines['main'] = tl;
})();
