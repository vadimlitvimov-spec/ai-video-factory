'use strict';
// Browser requests stay on the studio origin; provider credentials stay on the server.
const csrf = () => decodeURIComponent((document.cookie.split('; ').find(x => x.startsWith('factory_csrf=')) || '').split('=')[1] || '');
async function api(path, options = {}) {
  const json = options.body && !(options.body instanceof FormData);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeout || 120000);
  let response;
  try {
    response = await fetch('/api/images' + path, {
      ...options, signal: controller.signal, credentials: 'same-origin',
      headers: { 'X-CSRF-Token': csrf(), ...(json ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) },
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = response.status === 401
        ? 'Сессия Цеха не активна. Откройте Цех через ярлык запуска и обновите этот раздел.'
        : response.status === 403
          ? 'Нет доступа к разделу или устарел сеанс. Откройте Цех через ярлык запуска и обновите страницу.'
          : typeof data?.detail === 'string' ? data.detail : 'Не удалось выполнить запрос. Проверьте параметры и повторите попытку.';
      if (response.status === 401 || response.status === 403) markDisconnected(detail, true);
      throw Object.assign(new Error(detail), { status: response.status, ...(typeof data?.code === 'string' ? { code: data.code } : {}) });
    }
    if (!data || typeof data !== 'object') throw Object.assign(new Error('Сервер вернул страницу вместо данных. Откройте Цех через ярлык запуска и обновите раздел.'), { status: 502 });
    return data;
  } catch (error) {
    if (error.status !== undefined) throw error;
    throw Object.assign(new Error(error.name === 'AbortError' ? 'Сервер не ответил вовремя. Проверьте очередь перед повторной попыткой.' : 'Нет связи с сервером. Проверьте подключение.'), { status: 0 });
  } finally { clearTimeout(timeout); }
}

const $ = id => document.getElementById(id);
const state = { config: null, configAt: 0, jobs: [], recentJobs: [], olderJobs: [], historyHasMore: false, historyCursor: null, historyLoading: false, historyLoaded: false, refs: [], gpu: {}, selectedJob: null, selectedOutput: null, sending: false, uploading: 0, enhancing: false, connected: false, connectionError: '', authRequired: false, gpuBusy: false, enhance: null, original: null, replaceIndex: null, deleteId: null, pollTimer: null, refreshing: false, pendingRequest: null, historySignature: '' };
const terminalStates = new Set(['completed', 'succeeded', 'failed', 'cancelled', 'canceled', 'error']);
const isActive = job => !terminalStates.has(job.status);
const gpuNames = { off: 'GPU выключен', stopped: 'GPU выключен', disabled: 'GPU выключен', starting: 'GPU запускается', provisioning: 'GPU запускается', warming: 'GPU запускается', ready: 'GPU готов', running: 'GPU готов', generating: 'GPU генерирует', busy: 'GPU генерирует', stopping: 'GPU отключается', error: 'Ошибка GPU' };
const stageNames = { queued: 'В очереди', starting: 'Запускаем GPU', provisioning: 'Ожидаем доступную видеокарту', preparing: 'Подготавливаем генерацию', warming: 'Загружаем модель', loading: 'Загружаем модель', uploading: 'Передаём референсы', running: 'Создаём изображение', generating: 'Создаём изображение', upscaling: 'Увеличиваем разрешение', saving: 'Сохраняем результат', downloading: 'Сохраняем результат', cancelling: 'Отменяем генерацию', canceled: 'Отменено', cancelled: 'Отменено', completed: 'Готово', succeeded: 'Готово', failed: 'Не удалось создать изображение', error: 'Ошибка генерации' };
const fallbackAspects = { '1:1': [1024, 1024], '4:3': [1152, 864], '3:4': [864, 1152], '16:9': [1280, 720], '9:16': [720, 1280] };
const model = () => $('model').value;
const modelInfo = (key = model()) => state.config?.models?.[key] || null;
const modelTitle = key => key ? modelInfo(key)?.title || key : 'RealVisXL V5.0 (прежняя модель)';
const maxRefs = () => modelInfo()?.max_refs ?? state.config?.limits?.max_refs ?? 3;
// Перенос на кадр: только у моделей с swap (Qwen); фото 1 — героиня, фото 2 — кадр.
const swapOn = () => $('task-mode').value === 'swap' && Boolean(modelInfo()?.swap);
const percent = value => Number(value) > 0 ? `${Math.round(Number(value) * 100)}%` : 'Выкл.';
const fileLimit = () => state.config?.limits?.max_ref_bytes || 8 * 1024 * 1024;
const fmtDate = value => { const date = new Date(typeof value === 'number' && value < 1e12 ? value * 1000 : value); return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(date); };
const element = (tag, className, text) => { const node = document.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; };
const jsonRequest = (method, body = {}) => ({ method, body: JSON.stringify(body) });
function errorAt(id, message = '') { $(id).textContent = message; $(id).hidden = !message; }
function markDisconnected(message, authRequired = false) { state.connected = false; state.connectionError = message; state.authRequired = authRequired; errorAt('connection-error', message); renderGpu(); }
let toastTimer;
function toast(message, error = false) { clearTimeout(toastTimer); $('toast').textContent = message; $('toast').className = 'toast' + (error ? ' error' : ''); $('toast').hidden = false; toastTimer = setTimeout(() => { $('toast').hidden = true; }, error ? 7000 : 4000); }
function localUrl(value) { try { const url = new URL(value, location.origin); return url.origin === location.origin && url.pathname.startsWith('/api/images/') ? url.href : ''; } catch { return ''; } }
function downloadUrl(value) { const safe = localUrl(value); if (!safe) return ''; const url = new URL(safe); url.searchParams.set('download', 'true'); return url.href; }
function stageText(job) { return stageNames[job.stage] || (job.stage && !/^[a-z_]+$/i.test(job.stage) ? job.stage : '') || stageNames[job.status] || 'Обрабатываем задание'; }
function activeJobs() { return state.jobs.filter(isActive); }
function jobFor(id) { return state.jobs.find(job => job.id === id); }
function aspect() { return document.querySelector('input[name=aspect]:checked').value; }
function gpuAcceptsJobs() { return ['starting', 'provisioning', 'warming', 'ready', 'running', 'generating', 'busy'].includes(state.gpu.state); }
function dimensions() {
  const pair = (state.config?.aspects || fallbackAspects)[aspect()] || fallbackAspects['1:1'];
  const width = Array.isArray(pair) ? pair[0] : pair.width;
  const height = Array.isArray(pair) ? pair[1] : pair.height;
  const factor = $('resolution').value === '2x' ? 2 : 1;
  if (swapOn()) { $('dimensions').textContent = 'Размер и пропорции — как у кадра (фото 2), около 1 Мп' + (factor === 2 ? ', затем увеличение ×2' : ''); return; }
  $('dimensions').textContent = `${width * factor} × ${height * factor} пикс.` + (factor === 2 ? ` · генерация ${width} × ${height}, затем увеличение ×2 без добавления деталей` : ' · базовая генерация');
}
function updateControls() {
  const configured = Boolean(state.config?.configured);
  $('generate').disabled = !configured || !state.connected || state.sending || state.uploading > 0 || !gpuAcceptsJobs();
  $('generate-label').textContent = state.sending ? 'Добавляем в очередь…' : 'Сгенерировать';
  $('generate-hint').textContent = !state.connected && state.connectionError ? 'Восстановите соединение с Цехом, чтобы управлять GPU.'
    : ['starting', 'provisioning', 'warming'].includes(state.gpu.state) ? 'GPU запускается. Задание дождётся готовности видеокарты.'
      : state.gpu.state === 'stopping' ? 'Дождитесь отключения. Новый сеанс начинается кнопкой «Запустить GPU».'
        : gpuAcceptsJobs() ? 'После завершения работы нажмите «Отключить GPU». Пока он включён, продолжается почасовая оплата.'
          : 'Сначала нажмите «Запустить GPU».';
  const enhancerDisabled = state.config?.enhancer_configured === false;
  $('enhance').disabled = enhancerDisabled || state.enhancing || !$('prompt').value.trim() || !state.connected;
  $('enhance').textContent = enhancerDisabled ? 'Улучшатель отключён' : state.enhancing ? 'Улучшаем…' : '✧ Улучшить промт';
  $('enhance').title = state.config?.enhancer_status === 'removed' ? 'Модель улучшателя удалена с сервера' : enhancerDisabled ? 'Модель улучшателя недоступна' : '';
  $('enhance').hidden = enhancerDisabled;
  $('reference-add').disabled = state.refs.length >= maxRefs() || state.uploading > 0;
  if (!state.connected || state.sending) $('reference-add').disabled = true;
  $('reference-add').hidden = state.refs.length >= maxRefs();
  const gpuOff = ['off', 'stopped', 'disabled', undefined].includes(state.gpu.state);
  $('gpu-start').disabled = !configured || !state.connected || !(gpuOff || state.gpu.state === 'error') || state.gpuBusy;
  $('gpu-stop').disabled = !state.connected || gpuOff || state.gpu.state === 'stopping' || state.gpuBusy;
  $('history-more').disabled = state.historyLoading || !state.connected;
  $('prompt-length').textContent = `${$('prompt').value.length.toLocaleString('ru-RU')} / 2 500`;
}
function renderGpu() {
  const gpu = state.gpu;
  if (!state.connected && state.connectionError) {
    $('gpu-label').textContent = state.authRequired ? 'Требуется вход в Цех' : 'Связь со службой потеряна';
    $('gpu-message').textContent = 'Состояние GPU пока неизвестно. Восстановите соединение для ручного управления. Аварийный лимит остаётся включён.';
    $('gpu-dot').className = 'state-dot error'; updateControls(); return;
  }
  $('gpu-label').textContent = gpuNames[gpu.state] || (state.connected ? 'Проверяем состояние GPU' : 'Служба недоступна');
  $('gpu-message').textContent = gpu.message || (['off', 'stopped', 'disabled'].includes(gpu.state) ? 'Для начала работы нажмите «Запустить GPU»' : gpu.state === 'starting' ? 'Холодный запуск может занять несколько минут' : gpu.state === 'ready' ? 'Можно создавать изображения. Отключение — вручную.' : '');
  $('gpu-dot').className = 'state-dot ' + (gpu.state === 'error' ? 'error' : ['ready', 'running'].includes(gpu.state) ? 'ready' : ['starting', 'provisioning', 'warming', 'generating', 'busy', 'stopping'].includes(gpu.state) ? 'busy' : '');
  $('gpu-price').textContent = gpu.rate ? `$${Number(gpu.rate).toFixed(2)}/ч · GPU` : state.config ? `Лимит GPU: $${state.config.gpu_hourly_limit}/ч` : 'Проверяем тариф GPU';
  $('gpu-runtime-limit').textContent = gpu.max_runtime ? `Аварийный предел сессии: ${Math.round(gpu.max_runtime / 60)} мин. При достижении лимита времени или бюджета GPU освобождается.` : 'Аварийный лимит времени и бюджета остаётся включён.';
  $('gpu-budget').hidden = gpu.estimated_spend === undefined;
  $('gpu-budget').textContent = `Расход GPU ≈ $${Number(gpu.estimated_spend || 0).toFixed(2)} из $${gpu.compute_budget || state.config?.compute_budget || '—'}`;
  $('gpu-budget').title = gpu.max_runtime ? `Предел непрерывной работы GPU: ${Math.round(gpu.max_runtime / 60)} мин` : '';
  const budget = Number(gpu.compute_budget || state.config?.compute_budget || 0);
  $('gpu-meter').hidden = gpu.estimated_spend === undefined || !budget;
  $('gpu-budget-bar').style.width = `${budget ? Math.min(100, Number(gpu.estimated_spend || 0) / budget * 100) : 0}%`;
  updateControls();
}

function renderRefs() {
  $('references-count').textContent = `${state.refs.length} / ${maxRefs()}`;
  $('references').replaceChildren(...state.refs.map((ref, index) => {
    const tile = element('div', 'reference-tile' + (ref.loading ? ' uploading' : ''));
    const wrap = element('div', 'reference-image-wrap');
    const image = element('img'); image.src = ref.preview || localUrl(ref.url); image.alt = ref.name || `Референс ${index + 1}`;
    const controls = element('div', 'reference-controls');
    const replace = element('button', '', '↻'); replace.type = 'button'; replace.title = 'Заменить референс'; replace.setAttribute('aria-label', `Заменить референс ${index + 1}`); replace.disabled = ref.loading || state.uploading > 0;
    replace.addEventListener('click', () => { state.replaceIndex = index; $('reference-replace').click(); });
    const remove = element('button', '', '×'); remove.type = 'button'; remove.title = 'Убрать референс'; remove.setAttribute('aria-label', `Убрать референс ${index + 1}`); remove.disabled = ref.loading || state.uploading > 0;
    remove.addEventListener('click', () => removeRef(index));
    const label = swapOn() ? ['1 · героиня', '2 · кадр'][index] || String(index + 1) : String(index + 1);
    controls.append(replace, remove); wrap.append(image, controls, element('span', 'reference-index', label));
    tile.append(wrap); return tile;
  }));
  updateControls();
}
async function removeRef(index) {
  if (state.sending) return;
  const ref = state.refs[index]; if (!ref) return;
  if (ref.preview) URL.revokeObjectURL(ref.preview);
  state.refs.splice(index, 1); renderRefs();
  // The server retains references attached to history; unused uploads can be deleted.
  try { await api(`/references/${encodeURIComponent(ref.id)}`, { method: 'DELETE' }); }
  catch (error) { if (error.status !== 409) toast('Референс убран из выбора, но файл не удалось удалить с сервера.', true); }
}
async function uploadFiles(files, replaceIndex = null) {
  if (state.sending || state.uploading) return;
  errorAt('reference-error');
  const selected = Array.from(files);
  if (replaceIndex === null && selected.length + state.refs.length > maxRefs()) { errorAt('reference-error', `Можно использовать до ${maxRefs()} референсов. Уберите лишние файлы.`); return; }
  for (const file of selected) {
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { errorAt('reference-error', 'Поддерживаются только JPEG, PNG и WebP.'); return; }
    if (file.size > fileLimit()) { errorAt('reference-error', `Файл «${file.name}» слишком большой. Максимум — ${Math.round(fileLimit() / 1048576)} МБ.`); return; }
  }
  state.uploading += 1; updateControls();
  try {
    for (const file of selected) {
      const preview = URL.createObjectURL(file); const item = { name: file.name, preview, weight: 1, loading: true };
      const index = replaceIndex === null ? state.refs.length : replaceIndex;
      const previous = state.refs[index]; state.refs[index] = item; renderRefs();
      try {
        const form = new FormData(); form.append('file', file);
        const uploaded = await api('/references', { method: 'POST', body: form });
        Object.assign(item, uploaded, { loading: false, preview });
        if (previous?.preview) URL.revokeObjectURL(previous.preview);
        if (previous?.id) api(`/references/${encodeURIComponent(previous.id)}`, { method: 'DELETE' }).catch(() => {});
      } catch (error) {
        URL.revokeObjectURL(preview); if (previous) state.refs[index] = previous; else state.refs.splice(index, 1); throw error;
      }
      renderRefs();
    }
  } catch (error) { errorAt('reference-error', error.message); }
  finally { state.uploading -= 1; renderRefs(); }
}

function readParams() {
  // Empty steps/CFG and switched-off LoRA stay at the model defaults; the server rejects LoRA a model does not have.
  const info = modelInfo();
  return { mode: swapOn() ? 'swap' : 'generate', prompt: $('prompt').value.trim(), negative_prompt: $('negative-prompt').value.trim(), model: model(), quality: $('quality').value, aspect: aspect(), resolution: $('resolution').value, format: $('format').value, count: Number($('image-count').value), seed: $('seed').value === '' ? null : Number($('seed').value), steps: $('steps').value === '' ? null : Number($('steps').value), cfg: $('cfg').value === '' ? null : Number($('cfg').value), nsfw_strength: info?.nsfw_lora === false ? 0 : Number($('nsfw-strength').value), realism_strength: info?.realism_lora ? Number($('realism-strength').value) : 0, references: state.refs.slice(0, maxRefs()).map(ref => ({ id: ref.id })) };
}
// English with "Picture N": Qwen-Image-Edit labels reference images that way and follows English best.
const TRANSFER_PROMPT = 'Take the woman from Picture 1 and recreate the photo from Picture 2 with her. '
  + 'Keep her identity exactly as in Picture 1: the same face and facial features, skin tone, eye color, hair color, hairstyle and body proportions. '
  + 'Copy everything else from Picture 2: the exact body pose, head tilt and hand positions, the outfit, shoes and accessories, '
  + 'the facial expression and gaze direction, the camera angle, distance and framing, the background, lighting and color grading. '
  + 'Do not take the face, hair or body shape of the person in Picture 2. '
  + 'Photorealistic photo, natural skin texture, realistic anatomy and hands, sharp focus, high detail.';
function insertTransferPrompt() {
  const current = $('prompt').value;
  if (current !== TRANSFER_PROMPT) { state.original = current; $('prompt-restore').hidden = !current.trim(); }
  $('prompt').value = TRANSFER_PROMPT; clearEnhancementReview(); updateControls();
  $('prompt').focus({ preventScroll: true });
  toast(state.refs.length < 2 ? 'Промпт вставлен. Добавьте 2 фото: первым — героиню, вторым — образец позы и одежды.' : 'Промпт вставлен: фото 1 — героиня, фото 2 — образец.');
}
function renderModel() {
  const info = modelInfo(), qualities = info?.quality || { fast: {}, full: {} };
  if (!qualities[$('quality').value]) $('quality').value = 'fast';
  document.querySelectorAll('[data-seg=quality] button').forEach(button => { button.disabled = !qualities[button.dataset.value]; button.title = button.disabled ? 'У этой модели один режим' : ''; });
  const preset = qualities[$('quality').value] || {};
  $('quality-hint').textContent = preset.seconds ? `≈ ${preset.seconds} с на кадр` : '';
  $('model-note').textContent = info?.note || '';
  $('model-name').textContent = info?.title || 'Генерация';
  $('nsfw-field').hidden = info?.nsfw_lora === false; $('realism-field').hidden = !info?.realism_lora;
  $('lora-section').hidden = $('nsfw-field').hidden && $('realism-field').hidden;
  $('references-section').hidden = maxRefs() === 0;
  const swap = swapOn();
  $('task-section').hidden = !info?.swap;
  $('swap-note').hidden = !swap;
  // У Qwen перенос — отдельная задача; текстовый шаблон остаётся для моделей без неё (Hunyuan).
  $('template-transfer').hidden = maxRefs() < 2 || Boolean(info?.swap);
  $('prompt').required = !swap; $('prompt').minLength = swap ? 0 : 3;
  $('prompt').placeholder = swap ? 'Для переноса промпт не нужен' : 'Опишите героя, место, свет и настроение…';
  document.querySelector('.aspect-fieldset').disabled = swap;
  $('negative-field').hidden = swap || (Boolean(info) && !(model() === 'chroma' || (model() === 'qwen' && $('quality').value === 'full')));
  dimensions();
  if (info?.steps) { $('steps').min = info.steps[0]; $('steps').max = info.steps[1]; }
  $('steps').placeholder = preset.steps ? `Авто · ${preset.steps}` : 'Авто';
  $('cfg').placeholder = preset.cfg ? `Авто · ${String(preset.cfg).replace('.', ',')}` : 'Авто';
  $('nsfw-strength-value').textContent = percent($('nsfw-strength').value);
  $('realism-strength-value').textContent = percent($('realism-strength').value);
  window.syncSegments?.(); renderRefs();
}
function restoreParams(job, outputIndex = null) {
  if (state.sending || state.uploading) { toast('Дождитесь завершения загрузки перед заменой параметров.', true); return false; }
  const params = job.params || {};
  $('prompt').value = params.prompt || ''; $('negative-prompt').value = params.negative_prompt || '';
  const aspectInput = Array.from(document.querySelectorAll('input[name=aspect]')).find(input => input.value === params.aspect); if (aspectInput) aspectInput.checked = true;
  // Jobs made before the model switch have no model and RealVisXL steps/CFG: keep the new defaults for them.
  state.modelChosen = true;
  $('model').value = params.model && state.config?.models?.[params.model] ? params.model : state.config?.default_model || 'qwen';
  $('quality').value = params.quality || 'fast';
  $('task-mode').value = params.mode === 'swap' ? 'swap' : 'generate';
  $('steps').value = params.model ? params.steps ?? '' : ''; $('cfg').value = params.model ? params.cfg ?? '' : '';
  $('nsfw-strength').value = params.nsfw_strength ?? 0; $('realism-strength').value = params.model === 'krea' ? params.realism_strength ?? 0.8 : 0.8;
  for (const [id, key] of [['resolution', 'resolution'], ['format', 'format'], ['image-count', 'count']]) if (params[key] !== undefined) $(id).value = params[key];
  $('seed').value = params.seed ?? job.outputs?.[0]?.seed ?? '';
  if (outputIndex !== null && job.outputs?.[outputIndex]) { $('seed').value = job.outputs[outputIndex].seed ?? params.seed ?? ''; $('image-count').value = '1'; }
  state.refs.forEach(ref => { if (ref.preview) URL.revokeObjectURL(ref.preview); });
  state.refs = (params.references || []).map((ref, index) => ({ ...ref, url: ref.url || `/api/images/references/${encodeURIComponent(ref.id)}`, name: ref.name || `Референс ${index + 1}`, weight: ref.weight ?? 1 })).slice(0, maxRefs());
  state.enhance = null; state.original = null; $('enhance-review').hidden = true; $('prompt-restore').hidden = true;
  dimensions(); renderModel(); updateControls();
  if (state.refs.length) { const panel = $('references').closest('details'); if (panel) panel.open = true; }
  $('prompt').focus({ preventScroll: true });
  toast('Параметры восстановлены. Нажмите «Сгенерировать» для повтора.');
  return true;
}
async function useResultReference(job, index) {
  if (!state.connected) throw new Error('Восстановите соединение с Цехом.');
  if (state.sending || state.uploading) throw new Error('Дождитесь завершения текущей загрузки.');
  if (state.refs.length >= maxRefs()) throw new Error(`Уже выбрано ${maxRefs()} референсов. Сначала уберите один из них.`);
  const output = job.outputs?.[index], url = localUrl(output?.url);
  if (!url) throw new Error('Изображение больше недоступно.');
  state.uploading += 1; updateControls();
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch(url, { credentials: 'same-origin', signal: controller.signal });
    if (!response.ok) throw new Error('Не удалось получить изображение. Проверьте вход в Цех и доступ к файлу.');
    const type = (response.headers.get('Content-Type') || '').split(';')[0].trim();
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(type)) throw new Error('Сервер не вернул поддерживаемое изображение.');
    if (Number(response.headers.get('Content-Length')) > fileLimit()) throw new Error('Изображение превышает лимит референса 8 МБ. Скачайте и уменьшите его перед загрузкой.');
    const blob = await response.blob();
    if (blob.size > fileLimit()) throw new Error('Изображение превышает лимит референса 8 МБ. Скачайте и уменьшите его перед загрузкой.');
    clearTimeout(timer);
    const form = new FormData(); form.append('file', new File([blob], output.name || 'reference.png', { type }));
    const uploaded = await api('/references', { method: 'POST', body: form });
    if (state.refs.length >= maxRefs()) {
      api(`/references/${encodeURIComponent(uploaded.id)}`, { method: 'DELETE' }).catch(() => {});
      throw new Error('Лимит референсов достигнут. Уберите один из выбранных файлов.');
    }
    state.refs.push({ ...uploaded, name: 'Результат генерации', weight: 1 });
    const panel = $('references').closest('details'); if (panel) panel.open = true;
    renderRefs(); toast('Изображение добавлено в референсы. GPU не запускается.');
  } catch (error) {
    throw new Error(error.name === 'AbortError' ? 'Изображение не успело загрузиться. Повторите попытку.' : error.message || 'Не удалось добавить референс.');
  } finally { clearTimeout(timer); state.uploading -= 1; renderRefs(); }
}
async function generate(event) {
  event.preventDefault(); if (state.sending || state.uploading || !$('generation-form').reportValidity()) return;
  if (!state.connected || !state.config?.configured) { errorAt('form-error', 'Генерация недоступна. Проверьте подключение и состояние раздела.'); return; }
  if (!gpuAcceptsJobs()) { errorAt('form-error', 'Сначала нажмите «Запустить GPU». Генерация сама не включает видеокарту.'); return; }
  errorAt('form-error'); const params = readParams();
  if (params.mode === 'swap' && params.references.length !== 2) { errorAt('form-error', 'Для переноса нужны ровно 2 фото: первым — героиня, вторым — кадр с позой и одеждой.'); return; }
  if (params.mode !== 'swap' && params.prompt.length < 3) { errorAt('form-error', 'Опишите изображение в поле промта: хотя бы 3 символа.'); $('prompt').focus(); return; }
  const fingerprint = JSON.stringify(params);
  if (!state.pendingRequest || state.pendingRequest.fingerprint !== fingerprint) state.pendingRequest = { fingerprint, key: crypto.randomUUID() };
  state.sending = true; updateControls();
  try {
    const result = await api('/jobs', jsonRequest('POST', { ...params, idempotency_key: state.pendingRequest.key }));
    const job = result.job || result; state.selectedJob = job.id; state.selectedOutput = null; state.pendingRequest = null;
    if (job.id && !state.jobs.some(item => item.id === job.id)) state.jobs.unshift({ ...job, params: job.params || params, status: job.status || 'queued', outputs: job.outputs || [] });
    renderQueue(); renderPreview(); toast('Задание добавлено в очередь'); await refreshStatus();
  } catch (error) { errorAt('form-error', error.message); if (error.status > 0 && error.status < 500) state.pendingRequest = null; }
  finally { state.sending = false; updateControls(); }
}
async function cancelJob(id, button) {
  button.disabled = true;
  try { await api(`/jobs/${encodeURIComponent(id)}/cancel`, jsonRequest('POST')); toast('Запрошена отмена генерации'); await refreshStatus(); }
  catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
}
function renderQueue() {
  const jobs = activeJobs();
  const signature = JSON.stringify(jobs.map(job => [job.id, job.status, job.stage, job.progress, job.params?.prompt]));
  if (signature === state.queueSignature) return;
  state.queueSignature = signature;
  $('queue-section').hidden = !jobs.length; $('queue-count').textContent = `${jobs.length} ${jobs.length === 1 ? 'задание' : jobs.length < 5 ? 'задания' : 'заданий'}`;
  $('queue').replaceChildren(...jobs.map(job => {
    const row = element('div', 'queue-item'); const info = element('div', 'queue-info');
    info.append(element('p', 'queue-title', job.params?.prompt || 'Генерация изображения'), element('p', 'queue-stage', stageText(job)));
    const progress = element('div', 'queue-progress'); const fill = element('span'); const value = Number(job.progress || 0); fill.style.width = `${Math.max(0, Math.min(100, value))}%`; progress.append(fill); info.append(progress);
    const cancel = element('button', 'button button-quiet', job.status === 'cancelling' ? 'Отмена…' : 'Отменить'); cancel.type = 'button'; cancel.disabled = job.status === 'cancelling'; cancel.addEventListener('click', () => cancelJob(job.id, cancel));
    row.append(element('span', 'queue-icon', job.status === 'queued' ? '◷' : '✧'), info, cancel); return row;
  }));
}
let previewThumbnailsSignature = '';
function setPreview(job, index = 0) { state.selectedJob = job.id; state.selectedOutput = index; renderPreview(); }
function renderPreviewThumbnails(job, outputs) {
  const selected = state.selectedOutput ?? 0;
  const signature = JSON.stringify([job.id, outputs.map(output => output.url), selected]);
  if (signature === previewThumbnailsSignature) return;
  previewThumbnailsSignature = signature;
  const container = $('preview-thumbnails'), focused = document.activeElement;
  const focusedIndex = focused?.parentElement === container && focused.dataset.previewJob === String(job.id) ? Number(focused.dataset.outputIndex) : null;
  container.replaceChildren(...outputs.map((item, index) => {
    const button = element('button', index === selected ? 'selected' : ''); button.type = 'button';
    button.dataset.previewJob = job.id; button.dataset.outputIndex = String(index);
    button.setAttribute('aria-label', `Показать изображение ${index + 1}`); button.setAttribute('aria-pressed', String(index === selected));
    const image = element('img'); image.src = localUrl(item.url); image.alt = `Изображение ${index + 1}`; button.append(image);
    button.addEventListener('click', () => setPreview(job, index)); return button;
  }));
  if (focusedIndex !== null && outputs.length > 1) (container.children.item(focusedIndex) || container.children.item(selected))?.focus({ preventScroll: true });
  else if (focusedIndex !== null) $('preview-open').focus({ preventScroll: true });
}
function renderPreview() {
  const job = jobFor(state.selectedJob);
  const outputs = job?.outputs || [];
  const output = outputs[state.selectedOutput ?? 0];
  const busy = job && isActive(job) && !output;
  const failed = job && !isActive(job) && !output;
  $('preview-loading').hidden = !busy; $('preview-empty').hidden = Boolean(output || failed);
  $('preview-failure').hidden = !failed;
  if (failed) { $('preview-failure-title').textContent = stageText(job); $('preview-failure-message').textContent = job.error || 'Задание отменено. Параметры сохранены: их можно использовать для новой генерации.'; }
  $('preview-open-image').hidden = !output; $('preview-image').hidden = !output; $('preview-actions').hidden = !output; $('preview-thumbnails').hidden = outputs.length < 2;
  if (busy) { $('preview-loading-title').textContent = stageText(job); $('preview-loading-detail').textContent = job.status === 'queued' ? 'Задание ожидает своей очереди и готовности GPU.' : state.gpu.message || 'Можно продолжить работу: результат сохранится в истории.'; }
  if (output) {
    const url = localUrl(output.url); if ($('preview-image').src !== url) $('preview-image').src = url;
    $('preview-image').alt = job.params?.prompt || 'Результат генерации';
    $('preview-download').href = downloadUrl(output.url); $('preview-download').download = output.name || 'image.png';
    $('preview-prompt').textContent = job.params?.prompt || output.name || ''; $('preview-prompt').title = job.params?.prompt || '';
    $('preview-meta').textContent = [output.width && output.height ? `${output.width} × ${output.height}` : '', job.params?.format?.toUpperCase(), `Seed ${output.seed ?? job.params?.seed ?? '—'}`].filter(Boolean).join(' · ');
    renderPreviewThumbnails(job, outputs);
  } else {
    $('preview-image').removeAttribute('src');
    $('preview-meta').textContent = job && !isActive(job) ? stageText(job) : 'Пространство для вашей идеи';
    if (previewThumbnailsSignature) { $('preview-thumbnails').replaceChildren(); previewThumbnailsSignature = ''; }
  }
}
function jobOrder(a, b) { return Number(b.created_at) - Number(a.created_at) || String(b.id).localeCompare(String(a.id), 'en'); }
function mergeJobs() { const merged = new Map(state.olderJobs.map(job => [job.id, job])); state.recentJobs.forEach(job => merged.set(job.id, job)); state.jobs = Array.from(merged.values()).sort(jobOrder); }
function historyJobs() { return state.jobs.filter(job => !isActive(job) || job.outputs?.length); }
function visibleHistoryJobs() {
  const filter = $('gallery-filter').value;
  return historyJobs().filter(job => filter === 'all' || (filter === 'completed' ? ['completed', 'succeeded'].includes(job.status) : filter === 'cancelled' ? ['cancelled', 'canceled'].includes(job.status) : ['failed', 'error'].includes(job.status)));
}
function galleryItems() { return visibleHistoryJobs().flatMap(job => (job.outputs || []).map((_, index) => ({ job, index }))); }
function renderHistoryPaging() {
  $('history-paging').hidden = !state.historyHasMore;
  $('history-more').disabled = state.historyLoading || !state.connected;
  $('history-more').textContent = state.historyLoading ? 'Загружаем историю…' : 'Показать ещё';
}
async function loadMoreHistory() {
  if (state.historyLoading || !state.historyHasMore || !state.historyCursor) return;
  state.historyLoading = true; renderHistoryPaging(); errorAt('history-error');
  try {
    const query = new URLSearchParams({ before: String(state.historyCursor.before), limit: '50' });
    if (state.historyCursor.id) query.set('before_id', state.historyCursor.id);
    const page = await api('/jobs?' + query.toString());
    const merged = new Map(state.olderJobs.map(job => [job.id, job]));
    (page.jobs || []).forEach(job => merged.set(job.id, job));
    state.olderJobs = Array.from(merged.values()); state.historyLoaded = true;
    state.historyHasMore = Boolean(page.has_more);
    state.historyCursor = page.next_before == null ? null : { before: page.next_before, id: page.next_before_id };
    mergeJobs(); renderHistory(); renderPreview();
  } catch (error) { errorAt('history-error', error.message); }
  finally { state.historyLoading = false; renderHistoryPaging(); }
}
function renderHistory() {
  renderHistoryPaging();
  imageViewer.refreshNavigation?.();
  const jobs = visibleHistoryJobs(); const signature = JSON.stringify([$('gallery-filter').value, jobs.map(job => [job.id, job.status, job.error, job.outputs, job.params?.prompt])]);
  $('history-count').textContent = String(historyJobs().length);
  $('gallery-count').textContent = `${jobs.reduce((count, job) => count + (job.outputs?.length || 0), 0)} изображений`;
  if (signature === state.historySignature) return;
  state.historySignature = signature; $('history-empty').hidden = jobs.length > 0;
  $('history-empty').textContent = $('gallery-filter').value === 'all' ? 'Создайте первое изображение — оно появится здесь вместе с параметрами и промтом.' : 'В этой категории пока нет генераций.';
  const focused = document.activeElement, focusedKey = focused?.closest('[data-gallery-key]')?.dataset.galleryKey, focusedAction = focused?.dataset.action;
  $('gallery').replaceChildren(...jobs.flatMap(job => (job.outputs?.length ? job.outputs.map((output, index) => ({ output, index })) : [{ output: null, index: 0 }]).map(({ output, index }) => {
    const card = element('article', 'history-card' + (output ? '' : ' history-card-failed')); card.dataset.galleryKey = `${job.id}:${index}`;
    if (output) {
      const button = element('button', 'history-image'); button.type = 'button'; button.dataset.viewerJob = job.id; button.dataset.outputIndex = String(index); button.dataset.action = 'open';
      button.setAttribute('aria-label', `Открыть изображение ${index + 1}: ${job.params?.prompt || 'Результат генерации'}`);
      const img = element('img'); img.src = localUrl(output.url); img.alt = job.params?.prompt || 'Сгенерированное изображение'; img.loading = 'lazy';
      if (output.width && output.height) { img.width = output.width; img.height = output.height; }
      button.append(img);
      if (job.outputs.length > 1) button.append(element('span', 'image-count', `${index + 1} / ${job.outputs.length}`));
      button.addEventListener('click', () => { setPreview(job, index); imageViewer.open(job, index, button); }); card.append(button);
    } else { const failure = element('div', 'history-failure'); failure.append(element('strong', '', stageText(job)), element('p', '', job.error || 'Результат не был создан. Параметры можно использовать повторно.')); card.append(failure); }
    const body = element('div', 'history-body'); const prompt = element('p', 'history-prompt', job.params?.prompt || 'Изображение'); prompt.title = job.params?.prompt || '';
    body.append(prompt, element('p', 'history-meta', [fmtDate(job.created_at), output ? `${output.width} × ${output.height}` : job.params?.aspect, `Seed ${output?.seed ?? job.params?.seed ?? '—'}`].filter(Boolean).join(' · ')));
    const controls = element('div', 'history-controls'); const reuse = element('button', 'button button-text history-reuse', '↶ Повторить'); reuse.type = 'button'; reuse.dataset.action = 'reuse'; reuse.addEventListener('click', () => restoreParams(job, output ? index : null)); controls.append(reuse);
    if (output) {
      const download = element('a', 'button button-text', 'Скачать ↓'); download.dataset.action = 'download'; download.href = downloadUrl(output.url); download.download = output.name || 'image.png'; controls.append(download);
    }
    const remove = element('button', 'icon-button', '×'); remove.type = 'button'; remove.dataset.action = 'delete'; remove.title = 'Удалить всю генерацию'; remove.setAttribute('aria-label', 'Удалить всю генерацию'); remove.disabled = isActive(job); remove.addEventListener('click', () => { state.deleteId = job.id; errorAt('delete-dialog-error'); $('delete-dialog').showModal(); }); controls.append(remove);
    body.append(controls); card.append(body); return card;
  })));
  if (focusedKey) {
    const replacement = Array.from($('gallery').children).find(card => card.dataset.galleryKey === focusedKey);
    const target = replacement && Array.from(replacement.querySelectorAll('[data-action]')).find(button => button.dataset.action === focusedAction);
    (target || $('gallery-filter')).focus({ preventScroll: true });
  }
}

function diffPrompt(original, improved) {
  const words = new Set(original.toLocaleLowerCase().match(/[\p{L}\p{N}]+/gu) || []);
  const fragment = document.createDocumentFragment();
  improved.split(/([\p{L}\p{N}]+)/gu).forEach(part => { if (/^[\p{L}\p{N}]+$/u.test(part) && !words.has(part.toLocaleLowerCase())) fragment.append(element('mark', '', part)); else fragment.append(document.createTextNode(part)); });
  return fragment;
}
const enhanceErrorMessages = {
  enhance_disabled: 'Улучшатель промта удалён с сервера. Используйте собственный промт.',
  enhance_unsupported: 'Улучшатель не поддерживает этот запрос. Текст в поле сохранён.',
  enhance_invalid_response: 'Улучшатель вернул некорректный ответ. Текст в поле сохранён. Попробуйте ещё раз.',
  enhance_timeout: 'Улучшатель не успел обработать запрос. Текст в поле сохранён. Попробуйте ещё раз.',
  enhance_unavailable: 'Улучшатель временно недоступен. Текст в поле сохранён. Попробуйте позже.',
  enhance_busy: 'Улучшатель уже обрабатывает запрос. Подождите немного; текст в поле сохранён.',
};
const enhanceServiceTokens = new Set(['unsupported', 'reason', 'ok', 'error']);
function enhanceErrorMessage(error) {
  if (Object.hasOwn(enhanceErrorMessages, error.code)) return enhanceErrorMessages[error.code];
  // Older servers could return a bare model status in detail. Do not treat words inside a description as statuses.
  const token = typeof error.message === 'string' ? error.message.trim().toLowerCase() : '';
  if (enhanceServiceTokens.has(token)) return enhanceErrorMessages[token === 'unsupported' ? 'enhance_unsupported' : 'enhance_invalid_response'];
  return error.message || enhanceErrorMessages.enhance_unavailable;
}
function clearEnhancementReview() {
  state.enhance = null; $('enhance-review').hidden = true; $('enhance-apply').disabled = true;
  $('enhance-diff').replaceChildren(); $('enhance-original').textContent = '';
}
function onPromptInput() {
  if (state.enhance && $('prompt').value !== state.enhance.original) {
    clearEnhancementReview();
    errorAt('enhance-error', 'Промт изменён. Ваш новый текст сохранён, прежнее предложение скрыто. Запустите улучшение ещё раз.');
  }
  updateControls();
}
function applyEnhancedPrompt() {
  if (state.config?.enhancer_configured === false) { clearEnhancementReview(); updateControls(); return; }
  const proposal = state.enhance; if (!proposal) return;
  if ($('prompt').value !== proposal.original) {
    clearEnhancementReview();
    errorAt('enhance-error', 'Промт изменён после улучшения. Ваш новый текст сохранён. Запустите улучшение ещё раз.');
    updateControls(); return;
  }
  state.original = proposal.original; $('prompt').value = proposal.prompt;
  clearEnhancementReview(); errorAt('enhance-error'); $('prompt-restore').hidden = false; updateControls();
}
async function enhancePrompt() {
  if (state.config?.enhancer_configured === false) {
    clearEnhancementReview();
    if (state.config.enhancer_status === 'removed') errorAt('enhance-error');
    updateControls(); return;
  }
  if (state.enhancing) return;
  const original = $('prompt').value, prompt = original.trim();
  clearEnhancementReview(); errorAt('enhance-error');
  if (prompt.length < 3 || prompt.length > 1600) { errorAt('enhance-error', 'Улучшатель принимает от 3 до 1 600 символов. Сократите текст или используйте его для генерации без улучшения.'); return; }
  state.enhancing = true; updateControls();
  try {
    const result = await api('/enhance', jsonRequest('POST', { prompt }));
    if (state.config?.enhancer_configured === false) return;
    const improved = typeof result.prompt === 'string' ? result.prompt.trim() : '';
    if (!improved || enhanceServiceTokens.has(improved.toLowerCase())) throw Object.assign(new Error(), { code: 'enhance_invalid_response' });
    if ($('prompt').value !== original) {
      errorAt('enhance-error', 'Вы изменили промт во время улучшения. Ваш новый текст сохранён. Запустите улучшение ещё раз.'); return;
    }
    state.enhance = { original, prompt: improved }; $('enhance-original').textContent = original;
    $('enhance-diff').replaceChildren(diffPrompt(original, improved)); $('enhance-apply').disabled = false; $('enhance-review').hidden = false;
  } catch (error) {
    if (error.code === 'enhance_disabled') {
      state.config = { ...state.config, enhancer_configured: false, enhancer: null, enhancer_status: 'removed' };
      clearEnhancementReview(); errorAt('enhance-error'); toast(enhanceErrorMessage(error));
    } else if (state.config?.enhancer_status !== 'removed') errorAt('enhance-error', enhanceErrorMessage(error));
  }
  finally { state.enhancing = false; updateControls(); }
}
async function startGpu() {
  if (state.gpuBusy) return; state.gpuBusy = true; updateControls();
  try { await api('/gpu/start', jsonRequest('POST')); toast('GPU запускается. Статус обновится автоматически.'); await refreshStatus(); }
  catch (error) { toast(error.message, true); }
  finally { state.gpuBusy = false; updateControls(); }
}
function showStopDialog() {
  const hasJobs = activeJobs().length > 0; errorAt('stop-dialog-error');
  $('stop-dialog-message').textContent = hasJobs ? 'Есть активные задания. Можно завершить всю очередь и отключить GPU либо отменить задания и освободить ресурс. Завершённые результаты будут сохранены.' : 'Вычислительный ресурс будет освобождён, и его почасовая оплата прекратится. Сохранённые изображения и модели останутся доступны.';
  $('stop-drain').hidden = !hasJobs; $('stop-cancel').textContent = hasJobs ? 'Отменить задачи и отключить' : 'Отключить GPU'; $('stop-dialog').showModal();
}
async function stopGpu(mode) {
  if (state.gpuBusy) return; state.gpuBusy = true; $('stop-drain').disabled = true; $('stop-cancel').disabled = true; updateControls();
  try { await api('/gpu/stop', jsonRequest('POST', { mode })); $('stop-dialog').close(); toast(mode === 'drain' ? 'GPU отключится после сохранения всей очереди.' : 'Запрошено освобождение GPU. Дождитесь статуса «выключен».'); await refreshStatus(); }
  catch (error) { errorAt('stop-dialog-error', error.message); }
  finally { state.gpuBusy = false; $('stop-drain').disabled = false; $('stop-cancel').disabled = false; updateControls(); }
}
async function deleteJob() {
  if (!state.deleteId) return; $('delete-confirm').disabled = true;
  try {
    await api(`/jobs/${encodeURIComponent(state.deleteId)}`, { method: 'DELETE' });
    if (state.selectedJob === state.deleteId) { state.selectedJob = null; state.selectedOutput = null; }
    state.recentJobs = state.recentJobs.filter(job => job.id !== state.deleteId);
    state.olderJobs = state.olderJobs.filter(job => job.id !== state.deleteId);
    mergeJobs(); renderHistory(); renderPreview();
    $('delete-dialog').close(); state.deleteId = null; toast('Генерация удалена'); await refreshStatus();
  }
  catch (error) { errorAt('delete-dialog-error', error.message); }
  finally { $('delete-confirm').disabled = false; }
}
function acceptStatus(data) {
  state.connected = true; state.connectionError = ''; state.authRequired = false; state.gpu = data.gpu || {};
  const recent = Array.isArray(data.jobs) ? data.jobs : [];
  const recentIds = new Set(recent.map(job => job.id));
  const oldest = [...recent].sort(jobOrder).at(-1);
  if (state.historyLoaded && oldest) {
    const carried = state.recentJobs.filter(job => !recentIds.has(job.id) && jobOrder(job, oldest) > 0);
    const merged = new Map([...state.olderJobs, ...carried].map(job => [job.id, job]));
    state.olderJobs = Array.from(merged.values());
  }
  state.recentJobs = recent;
  if (data.history_has_more === false) { state.olderJobs = []; state.historyLoaded = false; }
  if (!state.historyLoaded && !state.historyLoading) {
    state.historyHasMore = Boolean(data.history_has_more);
    state.historyCursor = data.history_next_before == null ? null : { before: data.history_next_before, id: data.history_next_before_id };
  }
  mergeJobs();
  if (!state.selectedJob) { const latest = state.jobs.find(job => job.outputs?.length); if (latest) state.selectedJob = latest.id; }
  errorAt('connection-error'); renderGpu(); renderQueue(); renderHistory(); renderPreview();
}
async function refreshStatus() {
  if (state.refreshing) return;
  state.refreshing = true;
  try {
    acceptStatus(await api('/status', { timeout: 20000 }));
    if (!state.config?.configured && Date.now() - state.configAt > 30000) {
      state.configAt = Date.now();
      try { acceptConfig(await api('/config', { timeout: 20000 })); } catch (error) { errorAt('connection-error', error.message); }
    }
  }
  catch (error) { markDisconnected(error.status === 503 ? 'Служба генерации временно недоступна. Состояние задания будет проверено автоматически при восстановлении связи.' : error.message, error.status === 401 || error.status === 403); }
  finally { state.refreshing = false; }
}
async function poll() { await refreshStatus(); state.pollTimer = setTimeout(poll, document.hidden ? 10000 : 2500); }
function acceptConfig(config) {
  state.config = config; state.configAt = Date.now();
  if (!state.modelChosen && config.models?.[config.default_model]) $('model').value = config.default_model;
  $('setup-notice').hidden = Boolean(config.configured);
  $('setup-notice').textContent = config.message || 'Подключение генерации ещё настраивается. Здесь можно подготовить промт; запуск GPU станет доступен после проверки серверной конфигурации.';
  if (config.enhancer_configured === false) {
    clearEnhancementReview();
    errorAt('enhance-error', config.enhancer_status === 'removed' ? '' : 'Улучшатель промта пока не подключён. Можно использовать собственный промт.');
  }
  if (config.disk_monthly_usd) $('disk-cost-note').textContent = `После отключения GPU диск 100 GB продолжает оплачиваться: $${config.disk_monthly_usd}/мес.`;
  dimensions(); renderModel(); renderGpu();
}
async function initialize() {
  updateControls(); dimensions();
  const [config, status] = await Promise.allSettled([api('/config', { timeout: 20000 }), api('/status', { timeout: 20000 })]);
  if (config.status === 'fulfilled') {
    acceptConfig(config.value);
  } else errorAt('connection-error', config.reason.message);
  if (status.status === 'fulfilled') acceptStatus(status.value); else markDisconnected(status.reason.message, status.reason.status === 401 || status.reason.status === 403);
  updateControls(); state.pollTimer = setTimeout(poll, 2500);
}

const imageViewer = window.ImagePanelViewer.create({
  getJob: jobFor, getItems: galleryItems, selectItem: setPreview,
  restoreParams, useReference: useResultReference, localUrl, downloadUrl,
  formatDate: fmtDate, modelName: modelTitle,
});
function openSelectedImage(event) { const job = jobFor(state.selectedJob); if (job) imageViewer.open(job, state.selectedOutput ?? 0, event.currentTarget); }
$('preview-open-image').addEventListener('click', openSelectedImage);
$('preview-open').addEventListener('click', openSelectedImage);

$('generation-form').addEventListener('submit', generate);
$('prompt').addEventListener('input', onPromptInput);
$('enhance').addEventListener('click', enhancePrompt);
$('enhance-dismiss').addEventListener('click', clearEnhancementReview);
$('enhance-apply').addEventListener('click', applyEnhancedPrompt);
$('prompt-restore').addEventListener('click', () => { if (state.original !== null) $('prompt').value = state.original; clearEnhancementReview(); $('prompt-restore').hidden = true; updateControls(); });
$('reference-add').addEventListener('click', () => $('reference-input').click());
$('reference-input').addEventListener('change', event => { uploadFiles(event.target.files); event.target.value = ''; });
$('reference-replace').addEventListener('change', event => { if (event.target.files.length && state.replaceIndex !== null) uploadFiles(event.target.files, state.replaceIndex); event.target.value = ''; state.replaceIndex = null; });
for (const eventName of ['dragenter', 'dragover']) $('reference-add').addEventListener(eventName, event => { event.preventDefault(); $('reference-add').classList.add('dragging'); });
for (const eventName of ['dragleave', 'drop']) $('reference-add').addEventListener(eventName, event => { event.preventDefault(); $('reference-add').classList.remove('dragging'); if (eventName === 'drop' && !state.uploading) uploadFiles(event.dataTransfer.files); });
document.querySelectorAll('input[name=aspect]').forEach(input => input.addEventListener('change', dimensions));
$('resolution').addEventListener('change', dimensions);
$('template-transfer').addEventListener('click', insertTransferPrompt);
$('model').addEventListener('change',() => { state.modelChosen = true; renderModel(); });
$('quality').addEventListener('change', renderModel);
$('task-mode').addEventListener('change', renderModel);
$('nsfw-strength').addEventListener('input', () => { $('nsfw-strength-value').textContent = percent($('nsfw-strength').value); });
$('realism-strength').addEventListener('input', () => { $('realism-strength-value').textContent = percent($('realism-strength').value); });
$('gpu-start').addEventListener('click', startGpu);
$('gpu-stop').addEventListener('click', showStopDialog);
$('stop-drain').addEventListener('click', () => stopGpu('drain'));
$('stop-cancel').addEventListener('click', () => stopGpu('cancel'));
$('delete-confirm').addEventListener('click', deleteJob);
$('preview-reuse').addEventListener('click', () => { const job = jobFor(state.selectedJob); if (job) restoreParams(job); });
$('preview-retry').addEventListener('click', () => { const job = jobFor(state.selectedJob); if (job) restoreParams(job); });
$('refresh').addEventListener('click', async () => { $('refresh').disabled = true; await refreshStatus(); $('refresh').disabled = false; });
$('history-more').addEventListener('click', loadMoreHistory);
$('gallery-filter').addEventListener('change', renderHistory);
function applyGalleryDensity() {
  $('gallery').dataset.density = $('gallery-density').value === 'compact' ? 'compact' : 'comfortable';
  try { localStorage.setItem('imagegen-gallery-density', $('gallery').dataset.density); } catch { /* Private mode can disable preferences. */ }
}
try { const density = localStorage.getItem('imagegen-gallery-density'); if (['comfortable', 'compact'].includes(density)) $('gallery-density').value = density; } catch { /* Use the default. */ }
$('gallery-density').addEventListener('change', applyGalleryDensity); applyGalleryDensity();
new ResizeObserver(() => {
  document.documentElement.style.setProperty('--composer-height', `${Math.ceil($('generation-form').getBoundingClientRect().height)}px`);
}).observe($('generation-form'));
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshStatus(); });
initialize();
