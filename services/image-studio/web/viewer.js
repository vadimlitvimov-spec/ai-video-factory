'use strict';

// A viewer only: API writes and form changes belong to the owning page callbacks.
window.ImagePanelViewer = (() => {
  function create({ getItems, selectItem, restoreParams, useReference, localUrl, downloadUrl, formatDate, modelName }) {
    const $ = id => document.getElementById(id);
    const dialog = $('image-viewer'), stage = $('viewer-stage'), image = $('viewer-image');
    const pointers = new Map();
    let current = null, trigger = null, ready = false, loadVersion = 0, viewVersion = 0;
    let referencePending = false;
    let restoreFocusOnClose = true;
    let width = 0, height = 0, scale = 1, x = 0, y = 0, fitted = true;
    let stageWidth = 0, stageHeight = 0;
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
    const fitScale = () => Math.min(1, Math.max(1, stageWidth - 40) / width, Math.max(1, stageHeight - 40) / height);
    const minScale = () => Math.min(0.1, fitScale());
    const text = value => value === null || value === undefined || value === '' ? '—' : String(value);
    const number = value => typeof value === 'number' && Number.isFinite(value);
    const node = (tag, className, content) => {
      const result = document.createElement(tag);
      if (className) result.className = className;
      if (content !== undefined) result.textContent = content;
      return result;
    };
    const visible = target => target?.isConnected && !target.disabled && !target.closest('[hidden]') && target.getClientRects().length;

    function snapshot(job) {
      return { ...job, params: { ...job.params, references: (job.params?.references || []).map(ref => ({ ...ref })) },
        outputs: (job.outputs || []).map(output => ({ ...output })) };
    }
    function items() {
      const supplied = typeof getItems === 'function' ? getItems() : [];
      return Array.isArray(supplied) ? supplied.filter(item => item?.job?.outputs?.[item.index] && Number.isInteger(item.index)) : [];
    }
    function position(list) {
      return current ? list.findIndex(item => item.job.id === current.job.id && item.index === current.index) : -1;
    }
    function updateNavigation() {
      const list = items(), index = position(list);
      $('viewer-prev').disabled = index <= 0;
      $('viewer-next').disabled = index < 0 || index >= list.length - 1;
      $('viewer-position').textContent = current ? index >= 0 ? `${index + 1} / ${list.length}` : '1 / 1' : '';
    }
    function updateActions() {
      $('viewer-use-reference').disabled = !current || !current.url || referencePending || typeof useReference !== 'function';
      $('viewer-use-reference').textContent = referencePending ? 'Добавляем референс…' : 'Использовать как референс';
      $('viewer-reuse').disabled = !current || referencePending || typeof restoreParams !== 'function';
      $('viewer-use-reference').setAttribute('aria-busy', String(referencePending));
    }
    function actionError(message = '') {
      $('viewer-action-error').textContent = message;
      $('viewer-action-error').hidden = !message;
    }
    function updateTools() {
      $('viewer-zoom-out').disabled = !ready || scale <= minScale() + 0.00001;
      $('viewer-zoom-in').disabled = !ready || scale >= 8;
      $('viewer-fit').disabled = !ready; $('viewer-actual').disabled = !ready;
      $('viewer-fit').setAttribute('aria-pressed', String(ready && fitted));
      $('viewer-actual').setAttribute('aria-pressed', String(ready && Math.abs(scale - 1) < 0.00001));
      $('viewer-scale').textContent = ready ? `${Number((scale * 100).toFixed(1))}%` : '—';
    }
    function renderDetails() {
      if (!current) return;
      const { job, output, seed } = current, params = job.params;
      const size = width && height ? `${width} × ${height} пикс.` : output.width && output.height ? `${output.width} × ${output.height} пикс.` : '—';
      const created = output.created ?? job.created_at ?? job.created;
      const date = created != null && typeof formatDate === 'function' ? formatDate(created) : '';
      const rows = [['Модель', current.model], ['Размер', size], ['Пропорции', params.aspect], ['Формат', current.format],
        ['Seed', seed], ['Шаги', params.steps], ['CFG', params.cfg], ['Создано', date]];
      if (params.resolution) rows.push(['Увеличение', params.resolution === '2x' ? '2× · Lanczos' : 'Базовое разрешение']);
      if (params.quality) rows.push(['Режим', params.quality === 'full' ? 'Качество' : 'Быстро']);
      if (number(params.nsfw_strength) && params.nsfw_strength > 0) rows.push(['18+ LoRA', `${Math.round(params.nsfw_strength * 100)}%`]);
      if (number(params.realism_strength) && params.realism_strength > 0) rows.push(['Реализм LoRA', `${Math.round(params.realism_strength * 100)}%`]);
      if (params.negative_prompt) rows.push(['Негативный промт', params.negative_prompt]);
      $('viewer-details').replaceChildren(...rows.flatMap(([label, value]) => [node('dt', '', label), node('dd', '', text(value))]));
      $('viewer-meta').textContent = [size === '—' ? '' : size, current.format, seed === null ? '' : `Seed ${seed}`].filter(Boolean).join(' · ');
    }
    function renderReferences() {
      const references = current.job.params.references;
      if (!references.length) {
        $('viewer-refs').replaceChildren(node('p', 'viewer-empty', 'Без референсов'));
        return;
      }
      $('viewer-refs').replaceChildren(...references.map((ref, index) => {
        const figure = node('figure', 'viewer-reference');
        const preview = node('img');
        preview.alt = `Референс ${index + 1}`; preview.loading = 'lazy';
        const url = localUrl(ref.url || (ref.id ? `/api/images/references/${encodeURIComponent(ref.id)}` : ''));
        if (url) preview.src = url;
        else preview.hidden = true;
        preview.addEventListener('error', () => { preview.hidden = true; figure.classList.add('unavailable'); });
        const caption = node('figcaption', '', String(index + 1));
        figure.append(preview, caption); return figure;
      }));
    }
    function paint() {
      if (!ready) return;
      x = width * scale <= stageWidth ? (stageWidth - width * scale) / 2 : clamp(x, stageWidth - width * scale, 0);
      y = height * scale <= stageHeight ? (stageHeight - height * scale) / 2 : clamp(y, stageHeight - height * scale, 0);
      image.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
      stage.classList.toggle('can-pan', width * scale > stageWidth || height * scale > stageHeight);
      updateTools();
    }
    function fit() {
      if (!ready) return;
      fitted = true; scale = fitScale(); x = (stageWidth - width * scale) / 2; y = (stageHeight - height * scale) / 2; paint();
    }
    function zoom(next, anchorX = stageWidth / 2, anchorY = stageHeight / 2) {
      if (!ready) return;
      const nextScale = clamp(next, minScale(), 8), ratio = nextScale / scale;
      fitted = false; x = anchorX - (anchorX - x) * ratio; y = anchorY - (anchorY - y) * ratio; scale = nextScale; paint();
    }
    function clearPointers() {
      for (const id of pointers.keys()) { if (stage.hasPointerCapture(id)) stage.releasePointerCapture(id); }
      pointers.clear(); stage.classList.remove('dragging');
    }
    function loadImage() {
      if (!current || !dialog.open) return;
      const version = ++loadVersion;
      ready = false; clearPointers(); image.hidden = true; image.removeAttribute('src');
      stage.classList.remove('can-pan'); $('viewer-loading').hidden = false; $('viewer-error').hidden = true; updateTools();
      const loader = new Image();
      loader.onload = () => {
        if (version !== loadVersion || !dialog.open || !current) return;
        width = loader.naturalWidth; height = loader.naturalHeight;
        if (!width || !height) { loader.onerror(); return; }
        image.src = loader.src; image.style.width = `${width}px`; image.style.height = `${height}px`;
        image.alt = current.prompt || 'Сгенерированное изображение';
        stageWidth = stage.clientWidth; stageHeight = stage.clientHeight;
        renderDetails(); ready = true; image.hidden = false; $('viewer-loading').hidden = true; fit();
      };
      loader.onerror = () => {
        if (version !== loadVersion || !dialog.open) return;
        ready = false; image.hidden = true; $('viewer-loading').hidden = true; $('viewer-error').hidden = false; updateTools();
      };
      if (current.url) loader.src = current.url;
      else loader.onerror();
    }
    function showItem(job, index) {
      const output = job?.outputs?.[index]; if (!output) return false;
      ++viewVersion;
      const saved = snapshot(job);
      current = { job: saved, output: saved.outputs[index], index, url: localUrl(output.url), prompt: saved.params.prompt || '',
        model: (typeof modelName === 'function' ? modelName(saved.params.model || saved.model) : saved.params.model || modelName) || '—',
        format: (saved.params.format || output.name?.split('.').pop() || '').toUpperCase(), seed: output.seed ?? saved.params.seed ?? null };
      width = 0; height = 0; scale = 1; x = 0; y = 0; fitted = true;
      $('viewer-title').textContent = job.outputs.length > 1 ? `Изображение ${index + 1} из ${job.outputs.length}` : 'Просмотр изображения';
      $('viewer-prompt').textContent = current.prompt || 'Промт не сохранён';
      const download = $('viewer-download'), url = downloadUrl(output.url);
      if (url) download.href = url; else download.removeAttribute('href');
      download.download = output.name || 'image.png';
      renderDetails(); renderReferences(); updateNavigation(); updateActions(); actionError();
      if (typeof selectItem === 'function') selectItem(job, index);
      return true;
    }
    function open(job, index = 0, source) {
      if (!job?.outputs?.[index]) return;
      const wasOpen = dialog.open;
      if (!wasOpen) trigger = source || document.activeElement;
      if (!showItem(job, index)) return;
      if (!wasOpen) dialog.showModal();
      document.documentElement.classList.add('viewer-open');
      if (!wasOpen) $('viewer-close').focus({ preventScroll: true });
      loadImage();
    }
    function navigate(direction) {
      const list = items(), index = position(list);
      if (index < 0 || !list[index + direction]) { updateNavigation(); return; }
      const next = list[index + direction];
      if (showItem(next.job, next.index)) loadImage();
    }
    function finishClose() {
      if (!current && !trigger) return;
      ++loadVersion; ++viewVersion; ready = false; clearPointers(); image.hidden = true; image.removeAttribute('src');
      document.documentElement.classList.remove('viewer-open');
      const oldTrigger = trigger, jobId = current?.job.id, outputIndex = current?.index;
      const shouldRestoreFocus = restoreFocusOnClose; restoreFocusOnClose = true;
      current = null; trigger = null; actionError(); updateActions();
      if (!shouldRestoreFocus) return;
      requestAnimationFrame(() => {
        if (dialog.open) return;
        const replacement = Array.from(document.querySelectorAll('[data-viewer-job][data-output-index]'))
          .find(target => target.dataset.viewerJob === jobId && Number(target.dataset.outputIndex) === outputIndex && visible(target));
        const target = visible(oldTrigger) ? oldTrigger : replacement || [ $('preview-open'), $('refresh') ].find(visible);
        target?.focus({ preventScroll: true });
      });
    }
    function close(options = {}) {
      restoreFocusOnClose = options.restoreFocus !== false;
      if (dialog.open) dialog.close();
      finishClose();
    }
    dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
    dialog.addEventListener('close', () => { if (!dialog.open) finishClose(); });
    $('viewer-close').addEventListener('click', close);
    $('viewer-retry').addEventListener('click', loadImage);
    $('viewer-prev').addEventListener('click', () => navigate(-1));
    $('viewer-next').addEventListener('click', () => navigate(1));
    $('viewer-reuse').addEventListener('click', () => {
      if (!current || referencePending || typeof restoreParams !== 'function') return;
      const { job, index } = current; close({ restoreFocus: false }); restoreParams(job, index);
    });
    $('viewer-use-reference').addEventListener('click', async () => {
      if (!current || !current.url || referencePending || typeof useReference !== 'function') return;
      const { job, index } = current, version = viewVersion;
      referencePending = true; actionError(); updateActions();
      try {
        await useReference(job, index);
        if (dialog.open && current && version === viewVersion) {
          close({ restoreFocus: false });
          $('prompt')?.focus({ preventScroll: true });
        }
      } catch (error) {
        if (dialog.open && current && version === viewVersion) actionError(error?.message || 'Не удалось добавить изображение в референсы. Повторите попытку.');
      } finally { referencePending = false; updateActions(); }
    });
    $('viewer-zoom-in').addEventListener('click', () => zoom(scale * 1.25));
    $('viewer-zoom-out').addEventListener('click', () => zoom(scale / 1.25));
    $('viewer-fit').addEventListener('click', fit);
    $('viewer-actual').addEventListener('click', () => zoom(1));
    dialog.addEventListener('keydown', event => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"]')) return;
      if (event.key === 'ArrowLeft') navigate(-1);
      else if (event.key === 'ArrowRight') navigate(1);
      else if (!ready) return;
      else if (event.key === '+' || event.key === '=') zoom(scale * 1.25);
      else if (event.key === '-' || event.key === '−') zoom(scale / 1.25);
      else if (event.key === '0') fit();
      else if (event.key === '1') zoom(1);
      else return;
      event.preventDefault();
    });
    stage.addEventListener('wheel', event => {
      if (!dialog.open || !ready) return;
      event.preventDefault();
      const rect = stage.getBoundingClientRect();
      const delta = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? stageHeight : 1);
      zoom(scale * Math.exp(-clamp(delta, -1000, 1000) * 0.0015), event.clientX - rect.left, event.clientY - rect.top);
    }, { passive: false });
    stage.addEventListener('pointerdown', event => {
      if (!ready || event.button !== 0 || pointers.size >= 2 || event.target.closest('button')) return;
      event.preventDefault();
      const rect = stage.getBoundingClientRect();
      pointers.set(event.pointerId, { x: event.clientX - rect.left, y: event.clientY - rect.top });
      stage.setPointerCapture(event.pointerId); stage.classList.add('dragging');
    });
    stage.addEventListener('pointermove', event => {
      if (!ready || !pointers.has(event.pointerId)) return;
      event.preventDefault();
      const before = Array.from(pointers.values()), rect = stage.getBoundingClientRect();
      pointers.set(event.pointerId, { x: event.clientX - rect.left, y: event.clientY - rect.top });
      const after = Array.from(pointers.values());
      if (after.length === 1) { x += after[0].x - before[0].x; y += after[0].y - before[0].y; }
      else {
        const oldDistance = Math.hypot(before[1].x - before[0].x, before[1].y - before[0].y);
        const newDistance = Math.hypot(after[1].x - after[0].x, after[1].y - after[0].y);
        const oldCenter = { x: (before[0].x + before[1].x) / 2, y: (before[0].y + before[1].y) / 2 };
        const newCenter = { x: (after[0].x + after[1].x) / 2, y: (after[0].y + after[1].y) / 2 };
        const nextScale = clamp(scale * (oldDistance > 0 ? newDistance / oldDistance : 1), minScale(), 8), ratio = nextScale / scale;
        x = newCenter.x - (oldCenter.x - x) * ratio; y = newCenter.y - (oldCenter.y - y) * ratio; scale = nextScale;
      }
      fitted = false; paint();
    });
    function releasePointer(event) {
      pointers.delete(event.pointerId);
      if (stage.hasPointerCapture(event.pointerId)) stage.releasePointerCapture(event.pointerId);
      if (!pointers.size) stage.classList.remove('dragging');
    }
    for (const name of ['pointerup', 'pointercancel', 'lostpointercapture']) stage.addEventListener(name, releasePointer);
    image.addEventListener('dragstart', event => event.preventDefault());
    new ResizeObserver(() => {
      const nextWidth = stage.clientWidth, nextHeight = stage.clientHeight;
      if (!dialog.open || !ready || !nextWidth || !nextHeight) return;
      x += (nextWidth - stageWidth) / 2; y += (nextHeight - stageHeight) / 2;
      stageWidth = nextWidth; stageHeight = nextHeight;
      if (fitted) fit(); else paint();
    }).observe(stage);
    return { open, close, refreshNavigation: updateNavigation };
  }
  return { create };
})();
