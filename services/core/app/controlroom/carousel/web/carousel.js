import {api,write,newKey} from '/assets/api.js';
import {esc,icon,header,toast,empty} from '/assets/ui.js';

// «Карусели» (test format, owner 2026-10-05): Instagram donor carousel → our carousel by the GPT producer.
const STATES={starting:['queued','Запускается'],running:['running','В работе'],waiting_limit:['waiting_external','Ждём лимит подписки'],
 completed:['completed','Готово'],failed:['failed','Остановлен — нужна помощь'],stopped:['paused','Остановлен']};
const badge=s=>{const [cls,label]=STATES[s]||['paused',s];return `<span class="badge ${cls}"><span class="dot"></span>${esc(label)}</span>`;};
const when=v=>v?new Date(v).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'';
const IG=/^https:\/\/(www\.)?instagram\.com\/([\w.]+\/)?(p|reel)\/[A-Za-z0-9_-]{5,20}/;
const YT=/^https:\/\/((www\.|m\.)?youtube\.com\/(shorts\/|live\/|watch\?([^#]*&)?v=)|youtu\.be\/)[A-Za-z0-9_-]{11}/; // a video donor (owner 2026-10-08)
const donorLine=o=>o.duration?`ролик @${esc(o.author||'')} · ${Math.round(o.duration)} с`:`@${esc(o.author||'')} · ${o.donor_slides||'?'} слайдов`;
let timer;

function styles(){
 for(const [id,href] of [['own-broll-style','/own-broll-assets/own-broll.css'],['carousel-style','/carousel-assets/carousel.css']])
  if(!document.querySelector('#'+id)){const l=document.createElement('link');l.id=id;l.rel='stylesheet';l.href=href;document.head.append(l);}
}

export async function renderCarousels(main,route,stillCurrent=()=>true){
 styles();clearTimeout(timer);
 const slug=route.split('/')[1];
 if(slug)await renderOrder(main,slug,stillCurrent);else await renderList(main,stillCurrent);
}

async function send(path,body){
 let r=await write(path,body);
 for(let i=0;r.pending&&i<120;i++){await new Promise(x=>setTimeout(x,1500));r=await api('/carousel/requests/'+body.request_key);}
 if(r.pending)throw Error('Сервер ещё не ответил на заявку. Обновите страницу через минуту — заявка не потеряется.');
 return r;
}

function poll(task,stillCurrent,delay=8000){
 clearTimeout(timer);
 timer=setTimeout(async()=>{
  if(!stillCurrent())return;
  const typing=[...document.querySelectorAll('.carousels input')].some(e=>e===document.activeElement||e.value);
  if(!document.querySelector('#modal').open&&!typing){try{await task();}catch{}}
  poll(task,stillCurrent,delay);
 },delay);
}

function card(o){
 return `<a class="panel ob-card cr-card" href="#/carousels/${esc(o.slug)}">
 <div class="cr-thumb">${o.thumb?`<img src="${esc(o.thumb)}" alt="" loading="lazy">`:icon('copy',36)}</div>
 <div class="cr-card-body"><div class="ob-card-top">${badge(o.state)}<span class="muted">${esc(when(o.created_at))}</span></div>
 <h3>${esc(o.title)}</h3><p class="muted">донор ${donorLine(o)}${o.likes!=null?` · ${o.likes} ♥`:''}${o.comments?` · ${o.comments} комм.`:''}</p>
 <div class="progress-line"><span>${esc(o.state==='completed'?'Готово':o.current)}</span><span>${o.progress.done} / ${o.progress.total}</span></div>
 <progress max="${o.progress.total}" value="${o.progress.done}" aria-label="Готовые этапы"></progress></div></a>`;
}

async function renderList(main,stillCurrent){
 const data=await api('/carousel/orders');if(!stillCurrent())return;
 main.innerHTML=`<div class="ob-heading">`+header(`${(data.models?.producer||'GPT').toUpperCase()} · ТЕСТОВЫЙ РЕЖИМ`,'Карусели','Ссылка на карусель-донора в Instagram или на ролик YouTube → наша карусель: текст по каркасу донора (у ролика — по его речи), настоящие скриншоты, утверждённый образ.')+`</div><div class="own-broll carousels">
 <section class="panel ob-new"><h2>Новая карусель</h2><form class="ob-form" novalidate>
  <label>Ссылка на карусель-донора в Instagram или на ролик YouTube<input name="url" type="url" required maxlength="500" placeholder="https://www.instagram.com/p/… или https://youtube.com/shorts/…"></label>
  <label data-network-account hidden>Аккаунт<select name="account"><option value="">без аккаунта — как раньше</option></select></label>
  <p class="ob-note">Текст пишет ${esc(data.models?.producer||'')}, проверяет ${esc(data.models?.critic||'')}. Лимит подписки ChatGPT общий со «Своим B-roll». Карусель-донор скачивается через пробный аккаунт Instagram на сервере, ролик — с YouTube с распознаванием речи (ролик длиннее 75 с — с проверкой на воду). Обычно готово за 10–20 минут.</p>
  <div class="form-error" role="alert"></div>
  <div class="ob-actions"><button class="button primary">${icon('plus')} Сделать карусель</button></div></form></section>
 ${data.dispatcher?'':'<p class="ob-warning" role="status">Сервис запуска каруселей сейчас недоступен — новые заказы не стартуют.</p>'}
 <section><div class="section-heading"><div><h2>Заказы</h2><p class="muted">Статус обновляется автоматически</p></div></div><div data-orders></div></section></div>`;
 const list=main.querySelector('[data-orders]');
 const draw=d=>{list.innerHTML=d.items.length?`<div class="ob-grid">${d.items.map(card).join('')}</div>`:empty('Пока нет каруселей','Вставьте ссылку на карусель-донора — агент сделает всё сам.');};
 draw(data);let signature=JSON.stringify(data.items);
 const form=main.querySelector('form');
 void import('/network-assets/accounts.js').then(module=>{if(stillCurrent()&&form.isConnected)return module.loadAccounts(form,stillCurrent);}).catch(()=>{});
 form.onsubmit=async event=>{
  event.preventDefault();const error=form.querySelector('[role=alert]');error.textContent='';
  const url=form.elements.url.value.trim();
  if(!IG.test(url)&&!YT.test(url)){error.textContent='Нужна ссылка на пост Instagram (https://www.instagram.com/p/…) или на ролик YouTube';form.elements.url.focus();return;}
  const button=form.querySelector('button.primary');button.disabled=true;button.innerHTML=`${icon('clock')} Скачиваем донора…`;
  try{
   const body={request_key:newKey(),url};
   if(form.elements.account.value)body.account=form.elements.account.value;
   const r=await send('/carousel/orders',body);
   if(r.ok===false){error.textContent=r.error||'Заказ не запущен.';return;}
   form.reset();toast('Карусель в работе — агент начал');location.hash='#/carousels/'+r.slug;
  }catch(e){error.textContent=e.message;}finally{button.disabled=false;button.innerHTML=`${icon('plus')} Сделать карусель`;}
 };
 poll(async()=>{const d=await api('/carousel/orders');if(!stillCurrent())return;const s=JSON.stringify(d.items);if(s!==signature){signature=s;draw(d);}},stillCurrent);
}

const steps=o=>`<ol class="ob-steps">${o.steps.map(s=>`<li class="${s.done?'done':''}">${s.done?icon('check',16):'<span class="ob-dot"></span>'}<span>${esc(s.title)}</span></li>`).join('')}</ol>`;

function gallery(o){
 if(o.slides_out.length){
  const s=o.slides_out[0];
  return `<section class="panel cr-gallery"><div class="cr-stage"><video controls playsinline loop preload="metadata" poster="${esc(s.png)}" src="${esc(s.mp4)}" data-stage></video></div>
  <div class="cr-strip">${o.slides_out.map((x,i)=>`<button class="cr-tile ${i?'':'selected'}" data-slide="${i}" aria-label="Слайд ${x.n}"><img src="${esc(x.png)}" alt=""><span>${x.n}</span></button>`).join('')}</div>
  <div class="ob-actions"><a class="button primary" href="${esc(o.zip)}" download>${icon('download')} Скачать всё (zip)</a>
   <a class="button" data-png href="${esc(s.png_download)}" download>${icon('download')} Слайд PNG</a><a class="button" data-mp4 href="${esc(s.mp4_download)}" download>${icon('download')} Слайд MP4</a>
   ${o.preview_video?`<button class="button" data-all>${icon('play')} Вся карусель подряд</button>`:''}</div>
  <p class="ob-note">Для Instagram: картинки PNG или анимированные MP4 (12 с) — по слайду. В архиве всё вместе с подписью.</p></section>`;
 }
 if(o.previews.length)return `<section class="panel"><h2>Черновые кадры</h2><p class="ob-note">Агент ещё работает — это проверочные кадры, не финал.</p><div class="cr-previews">${o.previews.map(u=>`<img src="${esc(u)}" alt="" loading="lazy">`).join('')}</div></section>`;
 return `<div class="panel ob-player-empty">${icon('copy',36)}<p>Слайды появятся, когда агент напишет текст и проверит раскладку.</p></div>`;
}

function critic(c){
 if(!c)return '';
 return `<section class="panel"><h2>Проверка другой моделью</h2><p>Вердикт: <b class="${c.verdict==='ok'?'ok':'warn'}">${c.verdict==='ok'?'принято':c.verdict==='revise'?'на доработку':esc(c.verdict||'?')}</b></p>
 <div class="cr-scores">${c.scores.map(s=>`<span class="cr-score s${esc(s.value)}"><b>${esc(s.value)}</b>${esc(s.name)}</span>`).join('')}</div>
 ${c.best?`<p class="ob-note">Лучше всего: ${esc(c.best)}</p>`:''}${c.notes.length?`<details><summary>Замечания (${c.notes.length})</summary><ul class="ob-list">${c.notes.map(n=>`<li>${esc(n)}</li>`).join('')}</ul></details>`:''}</section>`;
}

async function renderOrder(main,slug,stillCurrent){
 const o=await api('/carousel/orders/'+encodeURIComponent(slug));if(!stillCurrent())return;
 draw(main,o,stillCurrent);
 const sig=x=>JSON.stringify([x.state,x.steps,x.slides_out.length,x.previews,x.critic,x.messages.length]);
 let signature=sig(o);
 poll(async()=>{const n=await api('/carousel/orders/'+encodeURIComponent(slug));if(!stillCurrent())return;const s=sig(n);if(s!==signature){signature=s;draw(main,n,stillCurrent);}},stillCurrent);
}

function draw(main,o,stillCurrent){
 const canStop=['running','starting','waiting_limit'].includes(o.state), canContinue=['failed','stopped','waiting_limit'].includes(o.state)&&!o.running;
 main.innerHTML=`<a class="text-button ob-back" href="#/carousels">${icon('back',16)} Все карусели</a><div class="ob-heading">`+header(`КАРУСЕЛЬ · ${(o.models?.producer||'').toUpperCase()}`,o.title,`донор @${o.author||''} · создан ${when(o.created_at)}`)+`</div><div class="own-broll carousels ob-detail">
 <div class="ob-main">${gallery(o)}
  ${o.caption?`<section class="panel"><div class="cr-row"><h2>Подпись к посту</h2><button class="button" data-copy>${icon('copy',16)} Скопировать</button></div><div class="ob-pre" data-caption>${esc(o.caption)}</div></section>`:''}
  ${o.gift?`<section class="panel"><div class="cr-row"><h2>Подарок за слово</h2><button class="button" data-copy-gift>${icon('copy',16)} Скопировать</button></div><div class="ob-pre" data-gift>${esc(o.gift)}</div></section>`:''}
  ${critic(o.critic)}
  ${o.report?`<details class="panel"><summary class="cr-summary">Отчёт агента</summary><div class="ob-pre">${esc(o.report)}</div></details>`:''}
  ${o.donor_map?`<details class="panel"><summary class="cr-summary">Разбор донора</summary><div class="ob-pre">${esc(o.donor_map)}</div></details>`:''}
  ${o.messages.length?`<details class="panel"><summary class="cr-summary">Последние сообщения агента</summary>${o.messages.map(m=>`<p class="ob-pre">${esc(m)}</p>`).join('')}</details>`:''}
 </div>
 <aside class="ob-side"><section class="panel"><div class="ob-card-top">${badge(o.state)}<span class="muted">${o.progress.done} / ${o.progress.total}</span></div>
  ${o.note&&o.state!=='completed'?`<p class="ob-note">${esc(o.note)}</p>`:''}${steps(o)}
  <div class="ob-actions">${canStop?`<button class="button" data-stop>${icon('pause',16)} Остановить</button>`:''}${canContinue?`<button class="button primary" data-continue>${icon('retry',16)} Продолжить</button>`:''}</div>
  <div class="form-error" role="alert" data-action-error></div></section>
  <section class="panel"><h2>Донор</h2><a href="${esc(o.donor_url)}" target="_blank" rel="noopener noreferrer">${esc(o.donor_url)}</a>
   <p class="ob-note">${donorLine(o)}${o.likes!=null?` · ${o.likes} ♥`:''}${o.comments!=null?` · ${o.comments} комм.`:''}</p>
   <div class="cr-donor">${o.donor.map(u=>`<a href="${esc(u)}" target="_blank" rel="noopener"><img src="${esc(u)}" alt="" loading="lazy"></a>`).join('')}</div></section>
  ${o.warnings.length?`<section class="panel"><h2>Предупреждения раскладки</h2><ul class="ob-list">${o.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul></section>`:''}
  <section class="panel"><h2>Модели</h2><ul class="ob-list"><li>Текст: ${esc(o.models?.producer||'')}</li><li>Проверка: ${esc(o.models?.critic||'')}</li></ul></section>
 </aside></div>`;
 const root=main.querySelector('.carousels');
 const stage=root.querySelector('[data-stage]');
 root.querySelectorAll('[data-slide]').forEach(b=>b.onclick=()=>{const s=o.slides_out[Number(b.dataset.slide)];stage.poster=s.png;stage.src=s.mp4;stage.play().catch(()=>{});
  root.querySelectorAll('[data-slide]').forEach(x=>x.classList.toggle('selected',x===b));root.querySelector('[data-png]').href=s.png_download;root.querySelector('[data-mp4]').href=s.mp4_download;});
 root.querySelector('[data-all]')?.addEventListener('click',()=>{stage.poster='';stage.src=o.preview_video;stage.play().catch(()=>{});root.querySelectorAll('[data-slide]').forEach(x=>x.classList.remove('selected'));});
 root.querySelector('[data-copy-gift]')?.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(o.gift);toast('Подарок скопирован');}catch{toast('Не удалось скопировать — выделите текст вручную',true);}});
 root.querySelector('[data-copy]')?.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(o.caption);toast('Подпись скопирована');}catch{toast('Не удалось скопировать — выделите текст вручную',true);}});
 const act=async(path,done)=>{const err=root.querySelector('[data-action-error]');err.textContent='';
  try{const r=await send(path,{request_key:newKey()});if(r.ok===false){err.textContent=r.error||'Не выполнено.';return;}toast(done);
   const n=await api('/carousel/orders/'+encodeURIComponent(o.slug));if(stillCurrent())draw(main,n,stillCurrent);}catch(e){err.textContent=e.message;}};
 root.querySelector('[data-stop]')?.addEventListener('click',e=>{e.currentTarget.disabled=true;act(`/carousel/orders/${o.slug}/stop`,'Заказ остановлен');});
 root.querySelector('[data-continue]')?.addEventListener('click',e=>{e.currentTarget.disabled=true;act(`/carousel/orders/${o.slug}/continue`,'Агент продолжает работу');});
}
