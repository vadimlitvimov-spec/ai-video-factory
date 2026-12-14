// Помощники вставок лёгкого режима каруселей (10.10.2026). Подключены на каждом слайде после GSAP.
// Время — секунды слайда (0–12), 5 с — кадр, который станет картинкой поста.
//   InsKit.fit(el, dw, dh, {ax, ay, scale}) — вписать обёртку вставки в её место на слайде;
//   InsKit.sprite(tl, el, meta, t0, {loop, until}) — отрезок видео (crs clip) или живой страницы (crs live) в элементе:
//       meta — JSON из ответа crs (src, frames, cols, rows, fps, w, h); элементу задай размер с пропорцией w:h.
//   InsKit.type(tl, el, text, t, cps) — текст печатается с секунды t.
//   InsKit.count(tl, el, to, t, dur, {from, prefix, suffix, decimals, space}) — число растёт до `to`.
(function () {
  const $ = el => (typeof el === 'string' ? document.querySelector(el) : el);
  const END = 12;
  function need(el, who) {
    const e = $(el);
    if (!e) throw new Error('InsKit.' + who + ': нет элемента ' + el);
    return e;
  }
  window.InsKit = {
    // Вставка рисуется в своём размере dw×dh внутри обёртки (`.fit`), а та масштабируется под место вставки (#ins):
    // одна вставка встаёт и в S, и в L. Анимируй элементы ВНУТРИ обёртки, не её саму. ax/ay — прижать (0..1).
    fit(el, dw, dh, o = {}) {
      el = need(el, 'fit');
      const box = el.closest('.ins') || el.parentElement;
      const W = box.clientWidth, H = box.clientHeight;
      const k = Math.min(W / dw, H / dh) * (o.scale || 1);
      Object.assign(el.style, {position: 'absolute', width: dw + 'px', height: dh + 'px', transformOrigin: '0 0',
        left: ((W - dw * k) * (o.ax ?? .5)) + 'px', top: ((H - dh * k) * (o.ay ?? .5)) + 'px', transform: 'scale(' + k + ')'});
      return k;
    },
    sprite(tl, el, m, t0 = 0, o = {}) {
      el = need(el, 'sprite');
      if (!m || !m.src || !m.frames || !m.cols || !m.rows || !m.fps) throw new Error('InsKit.sprite: нужен JSON из crs clip/live');
      const loop = o.loop !== false, until = o.until ?? END;
      el.style.backgroundImage = 'url("' + m.src + '")';
      el.style.backgroundSize = (m.cols * 100) + '% ' + (m.rows * 100) + '%';
      el.style.backgroundRepeat = 'no-repeat';
      const show = f => {
        let i = Math.floor(f);
        i = loop ? ((i % m.frames) + m.frames) % m.frames : Math.max(0, Math.min(m.frames - 1, i));
        const x = m.cols > 1 ? (i % m.cols) / (m.cols - 1) * 100 : 0;
        const y = m.rows > 1 ? Math.floor(i / m.cols) / (m.rows - 1) * 100 : 0;
        el.style.backgroundPosition = x + '% ' + y + '%';
      };
      show(0);
      const s = {f: 0};
      tl.fromTo(s, {f: 0}, {f: (until - t0) * m.fps, duration: until - t0, ease: 'none', immediateRender: false,
                            onUpdate: () => show(s.f)}, t0);
      return el;
    },
    type(tl, el, text, t, cps = 26) {
      el = need(el, 'type');
      const s = {n: 0};
      text = String(text);
      el.textContent = '';
      tl.fromTo(s, {n: 0}, {n: text.length, duration: Math.max(.2, text.length / cps), ease: 'none', immediateRender: false,
                            onUpdate: () => { el.textContent = text.slice(0, Math.round(s.n)); }}, t);
      return t + Math.max(.2, text.length / cps);
    },
    count(tl, el, to, t, dur = 1.2, o = {}) {
      el = need(el, 'count');
      const from = o.from || 0, s = {v: from};
      const fmt = v => {
        let x = o.decimals ? v.toFixed(o.decimals).replace('.', ',') : String(Math.round(v));
        if (o.space !== false) x = x.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
        return (o.prefix || '') + x + (o.suffix || '');
      };
      el.textContent = fmt(from);
      tl.fromTo(s, {v: from}, {v: to, duration: dur, ease: 'power2.out', immediateRender: false,
                               onUpdate: () => { el.textContent = fmt(s.v); }}, t);
      return t + dur;
    }
  };
})();
