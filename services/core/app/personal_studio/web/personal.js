import {api, write, pending, newKey} from '/assets/api.js';
import {esc, icon, header, toast, modal} from '/assets/ui.js';

const SESSION = {starting:'GPU запускается',ready:'GPU включён',legacy:'GPU включён · текущая сессия',closing:'Завершаем сессию',closed:'GPU выключен',needs_attention:'Нужна проверка GPU'};
const JOB = {queued:'В очереди',planning:'Готовим промпт',review:'В очереди',generating:'Создаём изображение',saving:'Сохраняем оригинал',complete:'Готово',cancelled:'Отменено при завершении',failed:'Не получилось',needs_attention:'Нужна проверка',deleting:'Удаляем изображение'};
const MAX_BYTES = 20 * 1024 * 1024;
const DRAFT_KEY = 'ceh.personal.draft';
const REFERENCE_PROMPT = 'Создай новое изображение по референсу: сохрани композицию, позу и визуальный стиль.';
const MAX_REFERENCES = 3;
const MAX_IDENTITY_REFERENCES = 2;
const IDENTITY_LIMIT = 'С нашей героиней можно не больше двух референсов: уберите один или снимите галочку «Наша героиня».';
const REFERENCE_ID = /^[A-Za-z0-9_-]{1,96}$/;
// "-up": after generation the frame is upscaled to twice its width × height.
const SIZES = [['1104x1472','Портрет · 3:4'],['1024x1024','Квадрат · 1:1'],['1472x1104','Альбом · 4:3'],['1008x1792','Сторис · 9:16'],['1008x1792-up','Сторис · 9:16 · апскейл ×2']];
const sizeValue = job => `${job.width}x${job.height}${job.upscale ? '-up' : ''}`;
let disposeCurrent = null;

function styles() {
  if (document.querySelector('#personal-style')) return;
  const link = document.createElement('link');
  link.id = 'personal-style'; link.rel = 'stylesheet'; link.href = '/personal-assets/personal.css';
  document.head.append(link);
}
function stamp(value) {
  if (!value) return 0;
  return typeof value === 'number' ? value * 1000 : Date.parse(value);
}
function when(value) {
  const time = stamp(value);
  return Number.isFinite(time) && time ? new Date(time).toLocaleString('ru-RU', {day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}) : '';
}
function money(value) {
  return new Intl.NumberFormat('ru-RU',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:3}).format(value);
}
function loadDraft() {
  try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY) || '{}') || {}; } catch { return {}; }
}
const imageUrl = id => '/api/personal/jobs/' + encodeURIComponent(id) + '/image';
const referenceUrl = id => '/api/personal/references/' + encodeURIComponent(id);
const jobReferences = job => Array.isArray(job.reference_ids) && job.reference_ids.length ? job.reference_ids : job.reference_id ? [job.reference_id] : [];
function draftReferences(draft) {
  const items = Array.isArray(draft.references) ? draft.references : draft.reference_id ? [{id:draft.reference_id,filename:draft.reference_name}] : [];
  return items.filter(item => typeof item?.id === 'string' && REFERENCE_ID.test(item.id)).slice(0,MAX_REFERENCES)
    .map(item => ({id:item.id,filename:typeof item.filename === 'string' && item.filename ? item.filename : 'Референс'}));
}

function card(job) {
  const complete = job.status === 'complete';
  const title = job.title || job.prompt || 'Новое изображение';
  const failed = ['failed','needs_attention'].includes(job.status);
  return `<article class="ps-card" data-job="${esc(job.id)}">
    <div class="ps-picture">${complete ? `<a href="${esc(imageUrl(job.id))}" target="_blank" rel="noopener" aria-label="Открыть оригинал: ${esc(title)}"><img src="${esc(imageUrl(job.id))}" loading="lazy" alt="${esc(title)}"></a>` : `<div class="ps-placeholder">${icon(failed ? 'alert' : 'clock',28)}<span>${esc(JOB[job.status] || 'Обрабатываем задание')}</span>${job.message ? `<small>${esc(job.message)}</small>` : ''}</div>`}</div>
    <div class="ps-card-copy"><div class="ps-card-meta"><span class="ps-job-state ${complete ? 'is-complete' : failed ? 'is-attention' : ''}">${esc(JOB[job.status] || 'В работе')}</span><time>${esc(when(job.created_at))}</time></div>
      <h3 title="${esc(title)}">${esc(title)}</h3><p class="ps-card-details">${esc(job.image_model_name || 'Qwen Lightning')} · ${job.upscale ? `${Number(job.width) * 2 || ''} × ${Number(job.height) * 2 || ''} · апскейл` : `${Number(job.width) || ''} × ${Number(job.height) || ''}`}${job.identity ? ' · Наша героиня' : ''}</p>
      ${complete ? `<div class="ps-card-actions"><button class="button" type="button" data-refine="${esc(job.id)}">${icon('retry',15)} Доработать</button><a class="button ps-download" href="${esc(imageUrl(job.id))}?download=true" download aria-label="Скачать оригинал">${icon('download',16)}<span>Скачать</span></a></div>` : ''}
      ${job.planned_prompt ? `<button class="button ps-open-prompt" type="button" data-review="${esc(job.id)}">Посмотреть промпт</button>` : ''}
      ${['complete','failed'].includes(job.status) ? `<button class="text-button ps-delete" type="button" data-delete="${esc(job.id)}" aria-label="Удалить: ${esc(title)}">${icon('trash',14)} Удалить</button>` : ''}
    </div></article>`;
}

export async function renderPersonal(main, isCurrent = () => true) {
  disposeCurrent?.();
  styles();
  let disposed = false, timer = null, controller = null, state = null, busy = false, signature = '', references = [], deleteDialog = null;
  let reviewId = null, editorSignature = '';
  const current = () => !disposed && isCurrent();
  const cleanup = () => { disposed = true; clearTimeout(timer); controller?.abort(); if (deleteDialog?.open) deleteDialog.close(); window.removeEventListener('hashchange', navigation); };
  const navigation = () => { if (!isCurrent() || !location.hash.startsWith('#/personal')) cleanup(); };
  disposeCurrent = cleanup;
  window.addEventListener('hashchange', navigation);
  const draft = loadDraft();
  references = draftReferences(draft);
  main.innerHTML = `<div class="personal-studio">${header('ТОЛЬКО ДЛЯ ВАС','Личная студия','Опишите сцену или добавьте картинку, которую хотите повторить.')}
    <section class="ps-session" aria-label="Сессия GPU"><div data-session aria-live="polite"><span class="ps-indicator"></span><strong>Проверяем состояние…</strong></div><div class="ps-session-actions"><button class="button" data-start type="button" disabled>Включить GPU</button><button class="button" data-finish type="button" disabled>Завершить сессию</button></div><p class="ps-session-note">GPU работает, пока вы не нажмёте «Завершить сессию». Закрытие вкладки его не выключает.</p></section>
    <div class="ps-recovery" data-recovery hidden></div><p class="ps-connection" data-connection role="status"></p>
    <div class="ps-layout"><section class="ps-compose panel"><h2>Что создаём?</h2><form data-form>
      <label class="ps-label" for="ps-prompt">Описание сцены<textarea id="ps-prompt" name="prompt" rows="6" maxlength="8000" placeholder="Образ, поза, окружение, свет… Можно писать обычными словами.">${esc(typeof draft.prompt === 'string' ? draft.prompt : '')}</textarea></label>
      <label class="ps-label ps-model" for="ps-model">Модель изображения<select id="ps-model" name="image_model" aria-describedby="ps-model-note"><option value="qwen_lightning">Qwen Lightning</option></select><small id="ps-model-note" data-model-note></small></label>
      <div class="ps-reference" data-reference></div><label class="ps-upload" for="ps-file" data-upload>${icon('plus',18)}<span data-upload-label>Добавить референс</span><span class="ps-file-types">PNG, JPEG, WebP · до 20 МБ · до трёх, с героиней — до двух</span><input class="sr-only" id="ps-file" type="file" accept="image/png,image/jpeg,image/webp" multiple></label>
      <div class="ps-options"><label class="ps-identity"><input type="checkbox" name="identity" ${draft.identity === false ? '' : 'checked'}><span>Наша героиня<small>Сохранять её внешность</small></span></label><label class="ps-size">Кадр<select name="size">${SIZES.map(([value,label]) => `<option value="${value}">${label}</option>`).join('')}</select></label></div>
      <p class="ps-identity-note" data-identity-note></p><div class="ps-form-error" data-error role="alert"></div>
      <button class="button primary ps-generate" type="submit" disabled>${icon('plus',18)} Создать изображение</button><p class="ps-hint" data-generate-hint>Qwen подготовит промпт, затем автоматически начнётся генерация.</p>
    </form></section><section class="ps-results" aria-label="Ваши изображения"><div class="ps-results-heading"><h2>Ваши изображения <span data-count></span></h2><span>Оригиналы сохраняются</span></div><div class="ps-gallery" data-gallery><div class="ps-empty">${icon('film',32)}<h3>Здесь появятся ваши изображения</h3><p>Создайте первое по описанию или референсу.</p></div></div></section></div>
    <section class="ps-review panel" data-review-panel aria-labelledby="ps-review-title">
      <div class="ps-review-heading"><div><h2 id="ps-review-title">Промпт изображения</h2></div><span class="ps-job-state" data-review-state role="status"></span></div>
      <p class="ps-review-intro">Здесь можно посмотреть текст, который используется для генерации.</p>
      <label class="ps-label ps-review-choice" data-review-choice hidden>Задание<select data-review-select aria-label="Промпт задания"></select></label>
      <div class="ps-review-context" data-review-context hidden></div>
      <p class="ps-review-empty" data-review-empty role="status">Промпт появится после подготовки изображения.</p>
      <div data-review-form hidden><label class="ps-label" for="ps-ready-prompt">Промпт для изображения<textarea id="ps-ready-prompt" rows="8" maxlength="16000" spellcheck="false" readonly></textarea></label></div>
    </section></div>`;
  const root = main.querySelector('.personal-studio');
  const form = root.querySelector('[data-form]');
  // Qwen takes three images: all three are free without the heroine, one is hers with her.
  const limit = () => form.elements.identity.checked ? MAX_IDENTITY_REFERENCES : MAX_REFERENCES;
  const error = root.querySelector('[data-error]');
  const fileInput = root.querySelector('#ps-file');
  const startButton = root.querySelector('[data-start]');
  const finishButton = root.querySelector('[data-finish]');
  const generateButton = form.querySelector('[type=submit]');
  const reviewPanel = root.querySelector('[data-review-panel]');
  const reviewForm = root.querySelector('[data-review-form]');
  const reviewSelect = root.querySelector('[data-review-select]');
  const readyPrompt = root.querySelector('#ps-ready-prompt');
  const reviewJob = () => state?.jobs?.find(job => job.id === reviewId);
  let selectedModel = typeof draft.image_model === 'string' ? draft.image_model : 'qwen_lightning';
  let modelSignature = '';
  if (SIZES.some(([value]) => value === draft.size)) form.elements.size.value = draft.size;

  function saveDraft() {
    try { sessionStorage.setItem(DRAFT_KEY,JSON.stringify({prompt:form.elements.prompt.value,identity:form.elements.identity.checked,size:form.elements.size.value,image_model:selectedModel,references})); } catch { /* Draft persistence is optional. */ }
  }
  function drawModels() {
    const models = state?.runtime?.image_models || [{id:'qwen_lightning',name:'Qwen Lightning',description:'Быстрый вариант Qwen · 4 шага.'}];
    const next = JSON.stringify(models);
    if (next !== modelSignature) {
      modelSignature = next;
      form.elements.image_model.innerHTML = models.map(model => `<option value="${esc(model.id)}">${esc(model.name)}</option>`).join('');
    }
    if (!models.some(model => model.id === selectedModel)) selectedModel = models.find(model => model.id === state?.runtime?.default_image_model)?.id || models[0]?.id || '';
    form.elements.image_model.value = selectedModel;
    root.querySelector('[data-model-note]').textContent = models.find(model => model.id === selectedModel)?.description || '';
  }
  function drawReference() {
    const several = references.length > 1;
    root.querySelector('[data-reference]').innerHTML = references.map((item,index) => `<div class="ps-reference-image"><img src="${esc(referenceUrl(item.id))}" alt="Референс ${index+1} для новой сцены"><div>${several ? `<strong>Референс ${index+1}</strong><small title="${esc(item.filename)}">${esc(item.filename)}</small>` : `<strong>${esc(item.filename)}</strong><small>Сюжет, поза и стиль из этой картинки</small>`}</div><button type="button" class="icon-button" data-remove-reference="${index}" aria-label="Убрать референс ${index+1}">${icon('close',18)}</button></div>`).join('')
      + (references.length > limit() ? `<p class="ps-reference-note is-warning">${IDENTITY_LIMIT}</p>`
        : several ? `<p class="ps-reference-note">Напишите в описании, что взять из каждого: например, «поза и место из референса 1, наряд из референса 2${references.length > 2 ? ', фон из референса 3' : ''}».</p>` : '');
    root.querySelector('[data-upload]').hidden = references.length >= limit();
    root.querySelector('[data-upload-label]').textContent = ['Добавить референс','Добавить второй референс','Добавить третий референс'][references.length] || 'Добавить референс';
  }
  function drawReview() {
    const jobs = (state?.jobs || []).filter(job => job.status !== 'deleting' && (job.planned_prompt || ['queued','planning'].includes(job.status)));
    if (!jobs.some(job => job.id === reviewId)) reviewId = (jobs.find(job => job.status === 'review') || jobs[0])?.id || null;
    const job = reviewJob();
    const options = jobs.map(item => `<option value="${esc(item.id)}">${esc(JOB[item.status] || 'В работе')} · ${esc(item.title || item.prompt || 'По референсу')}</option>`).join('');
    if (reviewSelect.innerHTML !== options) reviewSelect.innerHTML = options;
    reviewSelect.value = reviewId || '';
    root.querySelector('[data-review-choice]').hidden = jobs.length <= 1;
    const hasPrompt = !!job?.planned_prompt;
    reviewForm.hidden = !hasPrompt;
    const empty = root.querySelector('[data-review-empty]');
    empty.hidden = hasPrompt;
    empty.textContent = job ? 'Qwen готовит промпт. Генерация начнётся автоматически.' : 'Промпт появится после подготовки изображения.';
    root.querySelector('[data-review-state]').textContent = job ? JOB[job.status] || '' : '';
    const context = root.querySelector('[data-review-context]');
    context.hidden = !job;
    const next = job ? `${job.id}:${job.status}:${job.planned_prompt || ''}` : '';
    if (next !== editorSignature) {
      editorSignature = next;
      const refs = job ? jobReferences(job) : [];
      context.innerHTML = job ? `${refs.length ? `<div class="ps-review-refs">${refs.map((id,index) => `<img src="${esc(referenceUrl(id))}" alt="${refs.length > 1 ? `Референс ${index+1}` : 'Референс'} этого задания">`).join('')}</div>` : ''}<div><strong>Ваш запрос</strong><p>${esc(job.prompt || 'Изображение по референсу')}</p><small>${esc(job.image_model_name || 'Qwen Lightning')} · ${Number(job.width)} × ${Number(job.height)} · ${job.identity ? 'Наша героиня' : 'Без привязки к героине'}</small></div>` : '';
      readyPrompt.value = job?.planned_prompt || '';
    }
  }
  function openReview(id) {
    reviewId = id; drawReview(); controls();
    reviewPanel.scrollIntoView({behavior:'smooth',block:'start'});
  }
  function recovery() {
    const item = pending();
    const personal = item?.path?.startsWith('/personal/');
    const el = root.querySelector('[data-recovery]');
    el.hidden = !item;
    if (personal) el.innerHTML = `<span>Ответ на предыдущее действие ещё не получен. Восстановите его, чтобы продолжить.</span><button type="button" class="button" data-retry-pending ${busy ? 'disabled' : ''}>Восстановить ответ</button>`;
    else if (item) el.innerHTML = `<span>В цеху осталось действие без ответа. Восстановите его, чтобы продолжить.</span><button type="button" class="button" data-recover-global>Восстановить ответ</button>`;
    return !!item;
  }
  function controls() {
    if (!current()) return;
    const status = state?.session?.status;
    const configured = state?.runtime?.configured === true;
    const waiting = recovery();
    const active = status && status !== 'closed';
    startButton.hidden = !!active;
    finishButton.hidden = !active;
    startButton.disabled = busy || waiting || !state || !configured;
    finishButton.disabled = busy || waiting || !state || status === 'closing';
    finishButton.textContent = status === 'closing' ? 'Сохраняем и выключаем…' : 'Завершить сессию';
    generateButton.disabled = busy || waiting || !state || !configured || ['legacy','closing','needs_attention'].includes(status);
    fileInput.disabled = busy || references.length >= limit();
    form.elements.image_model.disabled = busy || !state;
    root.querySelectorAll('[data-refine],[data-remove-reference]').forEach(button => { button.disabled = busy; });
    root.querySelectorAll('[data-delete]').forEach(button => { button.disabled = busy || waiting; });
    generateButton.innerHTML = busy ? `${icon('clock',18)} Отправляем…` : `${icon('plus',18)} Создать изображение`;
    readyPrompt.disabled = busy || waiting;
    reviewSelect.disabled = busy;
    const hint = root.querySelector('[data-generate-hint]');
    hint.textContent = !state ? 'Проверяем готовность студии…' : status === 'legacy' ? 'Текущая сессия ComfyUI. Чтобы подключить Qwen, завершите её и начните новую.' : status === 'closing' ? 'Сначала сохраним текущую генерацию и выключим GPU. После этого можно начать новую сессию.' : status === 'needs_attention' ? 'Нужна проверка состояния GPU. Новые задания временно недоступны.' : !configured ? 'Студия пока настраивается. Генерация станет доступна после подключения GPU.' : waiting ? 'Сначала восстановите ответ предыдущего действия.' : !active ? 'GPU включится, Qwen подготовит промпт и начнётся генерация.' : 'Qwen подготовит промпт, затем автоматически начнётся генерация.';
    const lora = state?.runtime?.lora_status;
    const identityNote = ['ready','enabled','validated'].includes(lora) ? 'Образ героини подключён.' : 'Внешность героини задают её фотографии.';
    root.querySelector('[data-identity-note]').textContent = !form.elements.identity.checked ? 'Внешность нашей героини не будет добавляться.' : selectedModel === 'z_image' ? 'Образ героини задаёт обученная LoRA.' : references.length >= MAX_IDENTITY_REFERENCES ? 'С двумя референсами внешность героини задаёт склейка её лица и листа.' : ['flux2','qwen_full'].includes(selectedModel) ? 'Внешность героини задают её фотографии.' : identityNote;
  }
  function drawSession() {
    const session = state?.session;
    const status = session?.status || 'closed';
    const rawRate = session?.cost_per_hour;
    const rate = rawRate === null || rawRate === undefined || rawRate === '' ? NaN : Number(rawRate);
    const start = stamp(session?.started_at);
    const end = stamp(session?.closed_at) || (status === 'closed' ? 0 : Date.now());
    const billed = Number.isFinite(rate) && rate >= 0 && start > 0 && end >= start;
    const cost = billed ? `<span class="ps-cost">≈ ${money((end-start)/3600000*rate)} за GPU <small>${money(rate)}/ч</small></span>` : Number.isFinite(rate) ? `<span class="ps-cost">${money(rate)}/ч за GPU</span>` : '';
    const message = status === 'legacy' ? 'Текущая сессия ComfyUI. Чтобы подключить Qwen, завершите её и начните новую.' : session?.message;
    root.querySelector('[data-session]').innerHTML = `<span class="ps-indicator is-${esc(status)}"></span><div><strong>${esc(SESSION[status] || 'Проверяем GPU')}</strong>${message ? `<small>${esc(message)}</small>` : ''}</div>${cost}`;
    const note = root.querySelector('.ps-session-note');
    note.textContent = status === 'closing' ? 'Текущая генерация завершится, оригиналы сохранятся, затем GPU выключится. Задания, которые ещё не начали генерироваться, отменены.' : 'GPU работает, пока вы не нажмёте «Завершить сессию». Закрытие вкладки его не выключает.';
    if (session) note.textContent += ' Сумма приблизительная, без хранения данных.';
    if (session && !Number.isFinite(rate)) note.textContent += ' Тариф GPU пока не получен.';
  }
  function draw(data) {
    state = data;
    drawModels();
    drawSession();
    const jobs = Array.isArray(data.jobs) ? data.jobs : [];
    const next = JSON.stringify(jobs);
    if (next !== signature) {
      signature = next;
      root.querySelector('[data-count]').textContent = jobs.length ? `(${jobs.length})` : '';
      root.querySelector('[data-gallery]').innerHTML = jobs.length ? jobs.map(card).join('') : `<div class="ps-empty">${icon('film',32)}<h3>Здесь появятся ваши изображения</h3><p>Создайте первое по описанию или референсу.</p></div>`;
    }
    drawReview(); controls();
  }
  async function refresh() {
    if (!current()) return;
    controller?.abort();
    const request = new AbortController(); controller = request;
    try {
      const data = await api('/personal/state',{signal:request.signal});
      if (current() && controller === request) { draw(data); root.querySelector('[data-connection]').textContent = ''; }
    } catch (e) {
      if (e.name !== 'AbortError' && current()) { root.querySelector('[data-connection]').textContent = e.message + ' Уже принятые задания и GPU продолжают работать.'; controls(); }
    }
  }
  function schedule() {
    clearTimeout(timer);
    if (!current()) return;
    timer = setTimeout(async () => { if (!current()) return; await refresh(); schedule(); },5000);
  }
  async function action(fn, message, targetError = error) {
    if (busy || !current()) return;
    busy = true; error.textContent = ''; targetError.textContent = ''; controls();
    try { await fn(); if (current()) { saveDraft(); if (message) toast(message); await refresh(); } }
    catch (e) { if (current()) targetError.textContent = e.message; }
    finally { busy = false; if (current()) controls(); }
  }
  async function upload(file, filename, replace = false) {
    if (!file.size || file.size > MAX_BYTES) throw Error('Выберите изображение размером до 20 МБ.');
    if (!['image/png','image/jpeg','image/webp'].includes(file.type)) throw Error('Подойдут PNG, JPEG или WebP.');
    const result = await api('/personal/references',{method:'PUT',headers:{'Content-Type':file.type,'X-Filename':encodeURIComponent(filename || 'reference.png')},body:file});
    if (!current()) return;
    const item = {id:result.id,filename:filename || 'Референс'};
    references = replace ? [item] : [...references,item].slice(-MAX_REFERENCES);
    drawReference(); saveDraft();
  }
  function confirmDelete(job) {
    if (busy || pending() || !['complete','failed'].includes(job.status)) return;
    const requestKey = newKey();
    const dialog = modal(`<div class="dialog-header"><h2 id="dialog-title">Удалить навсегда?</h2></div><p id="ps-delete-description">Оригинал и запись этого изображения в студии будут удалены без возможности восстановления. Скачанные копии на вашем компьютере останутся.</p><p class="ps-delete-title">${esc(job.title || job.prompt || 'Изображение')}</p><div class="dialog-actions"><button type="button" class="button" data-cancel-delete autofocus>Отмена</button><button type="button" class="button danger-button" data-confirm-delete>Удалить навсегда</button></div><p class="form-error" data-delete-error role="alert"></p>`);
    deleteDialog = dialog;
    dialog.classList.add('ps-delete-dialog');
    dialog.setAttribute('aria-describedby','ps-delete-description');
    dialog.setAttribute('aria-labelledby','dialog-title');
    const cancel = dialog.querySelector('[data-cancel-delete]');
    const confirm = dialog.querySelector('[data-confirm-delete]');
    const message = dialog.querySelector('[data-delete-error]');
    let sending = false;
    const preventCancel = event => { if (sending) event.preventDefault(); };
    dialog.addEventListener('cancel',preventCancel);
    dialog.addEventListener('close',() => {
      dialog.classList.remove('ps-delete-dialog');
      dialog.removeAttribute('aria-describedby');
      dialog.removeEventListener('cancel',preventCancel);
      if (deleteDialog === dialog) deleteDialog = null;
    },{once:true});
    cancel.addEventListener('click',() => { if (!sending) dialog.close(); });
    cancel.focus();
    confirm.addEventListener('click',async () => {
      if (sending || busy || !current()) return;
      const latest = state?.jobs?.find(item => item.id === job.id);
      if (!latest || !['complete','failed'].includes(latest.status)) { message.textContent = 'Состояние изображения изменилось. Закройте окно и обновите список.'; return; }
      sending = true; busy = true; cancel.disabled = true; confirm.disabled = true;
      confirm.textContent = 'Удаляем…'; message.textContent = ''; error.textContent = ''; controls();
      try {
        await write('/personal/jobs/' + encodeURIComponent(job.id) + '/delete',{request_key:requestKey});
        if (!current()) return;
        if (deleteDialog === dialog && dialog.open) dialog.close();
        toast('Удаление изображения принято.');
        await refresh();
      } catch (e) {
        if (!current()) return;
        if (pending()) {
          if (deleteDialog === dialog && dialog.open) dialog.close();
          error.textContent = e.message;
        } else message.textContent = e.message;
      } finally {
        sending = false; busy = false;
        if (current()) {
          if (deleteDialog === dialog && dialog.open) { cancel.disabled = false; confirm.disabled = false; confirm.textContent = 'Удалить навсегда'; }
          controls();
        }
      }
    });
  }
  form.addEventListener('input', event => { if (event.target === form.elements.prompt) error.textContent = ''; saveDraft(); controls(); });
  form.addEventListener('change', () => { selectedModel = form.elements.image_model.value; drawModels(); drawReference(); saveDraft(); controls(); });
  fileInput.addEventListener('change', () => {
    const files = Array.from(fileInput.files || []);
    const room = limit() - references.length;
    fileInput.value = '';
    if (!files.length || room <= 0) return;
    void action(async () => {
      for (const file of files.slice(0,room)) await upload(file,file.name);
      if (files.length > room) throw Error((form.elements.identity.checked ? 'С нашей героиней можно добавить не больше двух референсов, без неё — трёх.' : 'Можно добавить не больше трёх референсов.') + ' Лишние картинки не загружены.');
    });
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (generateButton.disabled) return;
    const prompt = form.elements.prompt.value.trim();
    if (!prompt && !references.length) { error.textContent = 'Опишите сцену или добавьте референс.'; form.elements.prompt.focus(); return; }
    if (references.length > limit()) { error.textContent = IDENTITY_LIMIT; return; }
    if (!prompt && references.length > 1) { error.textContent = 'Для нескольких референсов напишите, что взять из каждого: например, «поза из референса 1, наряд из референса 2».'; form.elements.prompt.focus(); return; }
    const size = form.elements.size.value;
    const [width,height] = size.replace(/-up$/,'').split('x').map(Number);
    const body = {request_key:newKey(),prompt:prompt || REFERENCE_PROMPT,reference_ids:references.map(item => item.id),width,height,identity:form.elements.identity.checked,quality:'draft',image_model:selectedModel};
    // Older requests keep their exact body; the flag is sent only when it is on.
    if (size.endsWith('-up')) body.upscale = true;
    void action(async () => { const job = await write('/personal/jobs',body); reviewId = job.id; },'Задание добавлено. Готовим изображение.');
  });
  reviewSelect.addEventListener('change',() => openReview(reviewSelect.value));
  root.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button || button.disabled) return;
    if (button.hasAttribute('data-review')) openReview(button.dataset.review);
    if (button.hasAttribute('data-start')) void action(() => write('/personal/session/start',{request_key:newKey()}),'Запускаем GPU.');
    if (button.hasAttribute('data-finish')) void action(() => write('/personal/session/finish',{request_key:newKey()}),'Сессия завершается. Сначала сохраним изображения.');
    if (button.hasAttribute('data-retry-pending')) {
      const item = pending();
      if (item?.path?.startsWith('/personal/')) void action(() => write(item.path,item.body),'Ответ восстановлен.');
    }
    if (button.hasAttribute('data-recover-global')) window.dispatchEvent(new Event('ceh:recover'));
    if (button.hasAttribute('data-remove-reference')) {
      const index = Number(button.dataset.removeReference);
      references = references.filter((_,position) => position !== index);
      drawReference(); saveDraft(); controls();
    }
    if (button.hasAttribute('data-delete')) {
      const job = state?.jobs?.find(item => item.id === button.dataset.delete);
      if (job) confirmDelete(job);
    }
    if (button.hasAttribute('data-refine')) {
      const job = state?.jobs?.find(item => item.id === button.dataset.refine);
      if (!job || job.status !== 'complete') return;
      void action(async () => {
        const response = await fetch(imageUrl(job.id),{credentials:'same-origin'});
        if (!response.ok) throw Error('Не удалось загрузить оригинал для доработки.');
        let blob = await response.blob();
        if (job.upscale) {
          // An upscaled original can exceed the 20 MB reference limit; the generator rescales references anyway.
          const bitmap = await createImageBitmap(blob);
          const canvas = document.createElement('canvas');
          canvas.width = Number(job.width); canvas.height = Number(job.height);
          canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
          bitmap.close();
          blob = await new Promise((resolve,reject) => canvas.toBlob(value => value ? resolve(value) : reject(Error('Не удалось подготовить изображение для доработки.')),'image/png'));
        }
        await upload(blob,'Доработка изображения.png',true);
        if (!current()) return;
        form.elements.prompt.value = '';
        form.elements.prompt.placeholder = 'Что изменить в этом изображении?';
        form.elements.identity.checked = job.identity !== false;
        selectedModel = job.image_model || 'qwen_lightning';
        form.elements.image_model.value = selectedModel;
        drawModels();
        const size = sizeValue(job);
        if (SIZES.some(([value]) => value === size)) form.elements.size.value = size;
        saveDraft(); form.elements.prompt.focus(); form.scrollIntoView({behavior:'smooth',block:'start'});
      },'Изображение добавлено как референс. Опишите изменения.');
    }
  });
  drawReference(); controls(); await refresh(); schedule();
  return cleanup;
}
