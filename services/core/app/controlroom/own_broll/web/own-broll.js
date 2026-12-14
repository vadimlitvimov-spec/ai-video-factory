import {api,write,newKey} from '/assets/api.js';
import {esc,icon,header,toast,empty,modal,closeButton} from '/assets/ui.js';

const STATES={starting:['queued','Запускается'],queued:['queued','В очереди'],running:['running','В работе'],waiting_limit:['waiting_external','Ждём лимит подписки'],
 question:['failed','Нужен ваш ответ'],completed:['completed','Готово'],failed:['failed','Остановлен — нужна помощь'],stopped:['paused','Остановлен']};
const badge=s=>{const [cls,label]=STATES[s]||['paused',s];return `<span class="badge ${cls}"><span class="dot"></span>${esc(label)}</span>`;};
const when=v=>v?new Date(v).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'';
const minutes=m=>m==null||m<0?'':m<60?`${m} мин`:`${Math.floor(m/60)} ч ${m%60} мин`;
const sizeMb=b=>`${(b/1024**2).toFixed(1)} МБ`;
let timer, view='orders', focusForm=false;
export function focusNewOrder(){focusForm=true;view='orders';}
const pct=v=>`${String(v).replace('.',',')}%`;
const weekOf=c=>(c?.windows||[]).find(w=>w.id==='seven_day'||/^gpt-.*-10080$/.test(w.id));
const tokensK=n=>`${Math.round((n||0)/1000).toLocaleString('ru-RU')} тыс.`;
function subscriptionBox(s){
 if(!s)return '<p class="ob-note ob-sub">Подписка: замеров ещё нет — появятся с первым заказом.</p>';
 return `<p class="ob-note ob-sub">Подписка ${esc(s.provider||'Claude')} сейчас: ${s.windows.map(w=>`<b>${esc(w.title)}</b> ${pct(w.percent)}${w.resets_at?` <span class="muted">(сброс ${esc(when(w.resets_at))})</span>`:''}`).join(' · ')} <span class="muted">— по последнему замеру ${esc(when(s.observed_at))}${s.stale?', может быть устаревшим':''}</span></p>`;
}
function usageBlock(c){
 const title=`Расход подписки ${esc(c?.provider||'')}`.trim();
 if(!c||c.status==='unmeasured')return `<section class="panel"><h2>${title}</h2><p class="ob-note">Пока нет замеров.</p></section>`;
 return `<section class="panel"><h2>${title}</h2><ul class="ob-list">${c.windows.map(w=>`<li>${esc(w.title)}: <b>≈ ${pct(w.percent)}</b>${w.resets?' <span class="muted">(через сброс окна)</span>':''}</li>`).join('')}
 <li>Агент: ${c.agent_minutes} мин работы, ${c.agent_turns} шагов</li><li>Проверок критиков: ${c.critics}</li>${c.api_equivalent_usd!=null?`<li>Эквивалент API: ≈ $${String(c.api_equivalent_usd).replace('.',',')}</li>`:''}${c.tokens?`<li>Токены GPT: ${tokensK(c.tokens.input)} на входе (из кеша ${tokensK(c.tokens.cached_input)}), ${tokensK(c.tokens.output)} на выходе</li>`:''}</ul>
 <p class="ob-note">${esc(c.note)}</p></section>`;
}

export async function renderOwnBroll(main,route,stillCurrent=()=>true){
 if(!document.querySelector('#own-broll-style')){const link=document.createElement('link');link.id='own-broll-style';link.rel='stylesheet';link.href='/own-broll-assets/own-broll.css';document.head.append(link);}
 clearTimeout(timer);
 const slug=route.split('/')[1];
 if(slug)await renderOrder(main,slug,stillCurrent);else await renderList(main,stillCurrent);
}

// Persisted, idempotent write; a slow server answer is picked up by the same request key.
async function send(path,body){
 let r=await write(path,body);
 for(let i=0;r.pending&&i<120;i++){await new Promise(x=>setTimeout(x,1500));r=await api('/own-broll/requests/'+body.request_key);}
 if(r.pending)throw Error('Сервер ещё не ответил на заявку. Обновите страницу через минуту — заявка не потеряется.');
 return r;
}

function poll(task,stillCurrent,delay=8000){
 clearTimeout(timer);
 timer=setTimeout(async()=>{
  if(!stillCurrent())return;
  const typing=[...document.querySelectorAll('.own-broll textarea, .own-broll input')].some(e=>e===document.activeElement||(e.type!=='hidden'&&e.dataset.keep!==undefined&&e.value));
  if(!document.querySelector('#modal').open&&!typing){try{await task();}catch{}}
  poll(task,stillCurrent,delay);
 },delay);
}

const queueNote=o=>o.state==='queued'&&o.queue_position?`<p class="ob-note">Очередь: ${o.queue_position}-й — стартует сам, когда освободится место</p>`:'';
const load=items=>{const n=s=>items.filter(o=>s.includes(o.state)).length,busy=n(['running','waiting_limit']),wait=n(['queued']);
 return busy||wait?`В работе: ${busy}${wait?` · в очереди: ${wait}`:''}`:'Статус обновляется автоматически';};

const presenterLine=o=>o.presenter?`Ведущий: ${esc(o.presenter.avatar)} · голос: ${esc(o.presenter.voice)}`:'';
const customPresenter=o=>o.presenter&&(o.presenter.avatar!=='бурят 2'||o.presenter.voice!=='Принятый голос');

function presenterFields(){
 return `<fieldset class="ob-presenter"><legend>Ведущий и голос</legend>
  <label>Ведущий HeyGen<select name="look_id" data-keep><option value="">бурят 2 (по умолчанию)</option></select></label>
  <label>Голос ElevenLabs<select name="voice_id" data-keep><option value="">Принятый голос (по умолчанию)</option></select></label>
  <p class="ob-note" data-presenter-status role="status">Загружаем списки…</p></fieldset>`;
}

async function loadPresenters(form,stillCurrent){
 const status=form.querySelector('[data-presenter-status]');
 try{
  const p=await api('/own-broll/presenters');if(!stillCurrent()||!form.isConnected)return;
  const looks=form.elements.look_id,voices=form.elements.voice_id;
  looks.innerHTML=`<option value="">${esc(p.default.look_name)} (по умолчанию)</option>`+p.avatars.items.filter(a=>a.id!==p.default.look_id).map(a=>`<option value="${esc(a.id)}" ${a.available?'':'disabled'}>${esc(a.name)}${a.available?'':' · не готов для Avatar III'}</option>`).join('');
  // owner 2026-10-14: only our voices; the default is the chosen look's own voice (the heroine speaks as Mishki)
  const voiceName=id=>((p.voices.items.find(v=>v.id===id)||{}).name||(id===p.default.voice_id?p.default.voice_name:id)).trim();
  const fillVoices=()=>{const own=(p.look_voices||{})[looks.value||p.default.look_id]||p.default.voice_id,keep=voices.value;
   voices.innerHTML=`<option value="">${esc(voiceName(own))} (по умолчанию)</option>`+p.voices.items.filter(v=>v.id!==own).map(v=>`<option value="${esc(v.id)}">${esc(voiceName(v.id))}</option>`).join('');
   if([...voices.options].some(o=>o.value===keep))voices.value=keep;};
  looks.onchange=fillVoices;fillVoices();
  const notes=[];
  if(p.avatars.status!=='ok')notes.push(p.avatars.message||'Список образов HeyGen сейчас недоступен — можно оставить ведущего по умолчанию.');
  if(p.voices.status!=='ok')notes.push(p.voices.message||'Список голосов сейчас недоступен — можно оставить голос по умолчанию.');
  status.textContent=notes.join(' ')||`Образов HeyGen: ${p.avatars.items.filter(a=>a.available).length} · голосов: ${p.voices.items.length}.`;
 }catch(e){if(form.isConnected)status.textContent='Списки не загрузились — заказ пойдёт с ведущим и голосом по умолчанию.';}
}

// owner 2026-10-15: a frame of the video (until delivery — of the donor) shows what the order is about
const thumb=o=>o.thumb?`<div class="ob-thumb"><img src="${esc(o.thumb.url)}" alt="" loading="lazy" decoding="async">${o.thumb.kind==='donor'?'<span>Донор</span>':''}</div>`:'';
function card(o){
 return `<a class="panel ob-card" href="#/own-broll/${esc(o.slug)}">${thumb(o)}<div class="ob-card-top">${badge(o.state)}<span class="muted">${esc(when(o.created_at))}</span></div>
 <h3 title="${esc(o.donor_title&&o.donor_title!==o.title?'Донор: '+o.donor_title:'')}">${esc(o.title)}</h3><p class="muted">${esc(o.author||'')}${o.author?' · ':''}${esc(o.video_id||'')}</p>${customPresenter(o)?`<p class="ob-note">${presenterLine(o)}</p>`:''}${o.trashed?'<p class="ob-note">В корзине — файлы сохранены</p>':''}
 <div class="progress-line"><span>${esc(o.state==='completed'?'Готово':o.current)}</span><span>${o.progress.done} / ${o.progress.total}</span></div>
 <progress max="${o.progress.total}" value="${o.progress.done}" aria-label="Готовые этапы"></progress>
 ${o.question?'<p class="ob-attention">Агент ждёт вашего ответа</p>':''}${o.state==='waiting_limit'&&o.limit_resume_after?`<p class="ob-note">Продолжит сам после ${esc(when(o.limit_resume_after))}</p>`:''}${queueNote(o)}
 ${o.versions?`<p class="ob-note">${icon('play',14)} Видео: ${o.versions}</p>`:''}${weekOf(o.consumption)?`<p class="ob-note">${esc(o.consumption.provider)}: ≈ ${pct(weekOf(o.consumption).percent)} недельного лимита</p>`:''}</a>`;
}

async function renderList(main,stillCurrent){
 const path=()=>'/own-broll/orders'+(view==='trash'?'?trash=true':'');
 const data=await api(path());if(!stillCurrent())return;
 main.innerHTML=`<div class="ob-heading">`+header(`${(data.agent||'Агент').toUpperCase()} · ЦЕЛИКОМ АВТОМАТИЧЕСКИ`,'Свой B-roll','Ссылка → готовый ролик: собственная графика в стиле Nick, монтаж 50/50, аватар в рамке и звуки.')+`</div><div class="own-broll">
 <section class="panel ob-new"><h2>Новый ролик</h2><form class="ob-form" novalidate>
  <label>Ссылка на ролик-донор YouTube<input name="url" type="url" required maxlength="500" placeholder="https://youtube.com/shorts/…" data-keep></label>
  <label data-network-account hidden>Аккаунт<select name="account" data-keep><option value="">без аккаунта — как раньше</option></select></label>
  <label>Призыв в конце<input name="cta" required maxlength="500" value="А полный разбор выложил у себя в Телеграме."></label>
  <label>Пожелания (необязательно)<textarea name="notes" rows="3" maxlength="3000" data-keep></textarea></label>
  ${presenterFields()}
  <p class="ob-note">Голос и аватар оплачиваются один раз — после независимой проверки сценария и раскадровки. Работа агента расходует лимит подписки ${esc(data.provider||'')}; если лимит кончится, заказ сам продолжится после сброса. Если места заняты другими заказами, новый встанет в очередь и стартует сам.</p>
  <div class="form-error" role="alert"></div>
  <div class="ob-actions"><button class="button primary">${icon('plus')} Создать ролик</button></div></form></section>
 ${data.dispatcher?'':'<p class="ob-warning" role="status">Сервис запуска режима сейчас недоступен — новые заказы не стартуют. Уже идущие заказы продолжаются.</p>'}
 <section><div class="section-heading"><div><h2 data-view-title></h2><p data-load></p></div><button class="button" type="button" data-view></button></div><div data-subscription></div><div data-orders></div></section></div>`;
 const root=main.querySelector('.own-broll'),list=root.querySelector('[data-orders]');
 const draw=d=>{
  const trash=view==='trash';
  root.querySelector('[data-view-title]').textContent=trash?'Корзина':'Заказы';
  root.querySelector('[data-view]').innerHTML=trash?`${icon('back',16)} К заказам`:`${icon('trash',16)} Корзина · ${d.trash_count}`;
  root.querySelector('[data-load]').textContent=trash?'Файлы заказов в корзине сохранены; их можно восстановить или удалить навсегда.':load(d.items);
  root.querySelector('[data-subscription]').innerHTML=trash?'':subscriptionBox(d.subscription);
  // The panel answers no-store and the list redraws every minute: loaded frames move into the new cards instead of reloading.
  const loaded=new Map([...list.querySelectorAll('.ob-thumb img')].map(i=>[i.getAttribute('src'),i]));
  list.innerHTML=d.items.length?`<div class="ob-grid">${d.items.map(card).join('')}</div>`:trash?empty('Корзина пуста','Удалённые заказы появятся здесь.'):empty('Пока нет заказов','Вставьте ссылку на ролик — агент сделает всё сам.');
  list.querySelectorAll('.ob-thumb img').forEach(i=>{const keep=loaded.get(i.getAttribute('src'));
   if(keep)i.replaceWith(keep);else i.addEventListener('error',()=>i.parentNode.remove());});  // CSP: no inline onerror
 };
 draw(data);let signature=JSON.stringify([data.items,data.subscription,data.trash_count]);
 root.querySelector('[data-view]').onclick=async()=>{view=view==='trash'?'orders':'trash';const d=await api(path());if(!stillCurrent())return;signature=JSON.stringify([d.items,d.subscription,d.trash_count]);draw(d);};
 const form=root.querySelector('form');
 loadPresenters(form,stillCurrent);
 void import('/network-assets/accounts.js').then(module=>{if(stillCurrent()&&form.isConnected)return module.loadAccounts(form,stillCurrent);}).catch(()=>{});
 // after the panel's own focus on <main> at the end of navigation
 if(focusForm){focusForm=false;setTimeout(()=>{if(!form.isConnected)return;form.elements.url.focus();root.querySelector('.ob-new').scrollIntoView({block:'start'});},0);}
 form.onsubmit=async event=>{
  event.preventDefault();const error=form.querySelector('[role=alert]');error.textContent='';
  const url=form.elements.url.value.trim();
  if(!/^https:\/\/((www|m)\.)?(youtube\.com|youtu\.be)\//.test(url)){error.textContent='Нужна ссылка на ролик YouTube: https://youtube.com/… или https://youtu.be/…';form.elements.url.focus();return;}
  const button=form.querySelector('button.primary');button.disabled=true;
  const body={request_key:newKey(),url,cta:form.elements.cta.value.trim()||'А полный разбор выложил у себя в Телеграме.',notes:form.elements.notes.value.trim()};
  if(form.elements.account.value)body.account=form.elements.account.value;
  if(form.elements.look_id.value)body.look_id=form.elements.look_id.value;
  if(form.elements.voice_id.value)body.voice_id=form.elements.voice_id.value;
  try{
   const r=await send('/own-broll/orders',body);
   if(r.ok===false){error.textContent=r.error||'Заказ не запущен.';return;}
   form.reset();toast(r.queued?`Заказ в очереди (${r.position}-й) — стартует сам`:'Заказ запущен — агент начал работу');location.hash='#/own-broll/'+r.slug;
  }catch(e){error.textContent=e.message;}finally{button.disabled=false;}
 };
 poll(async()=>{const d=await api(path());if(!stillCurrent())return;const s=JSON.stringify([d.items,d.subscription,d.trash_count]);if(s!==signature){signature=s;draw(d);}},stillCurrent);
}

function steps(o){
 return `<ol class="ob-steps">${o.steps.map(s=>`<li class="${s.done?'done':''}">${s.done?icon('check',16):'<span class="ob-dot"></span>'}<span>${esc(s.title)}</span></li>`).join('')}</ol>`;
}

function player(o){
 if(!o.versions.length)return `<div class="panel ob-player-empty">${icon('film',36)}<p>Видео появится после проверки и выдачи.</p></div>`;
 const v=o.versions[o.versions.length-1];
 const cover=(o.versions.find(x=>x.cover_url)||{}).cover_url;
 return `<div class="panel ob-player"><video controls playsinline preload="metadata" src="${esc(v.url)}"></video>
 <div class="ob-versions">${o.versions.map((x,i)=>`<button class="button ${x===v?'primary':''}" data-version="${i}">${esc(x.title)}</button>`).join('')}</div>
 <p class="ob-note" data-version-info>${esc(v.title)} · ${sizeMb(v.bytes)} · SHA ${esc((v.sha256||'').slice(0,12))}</p>
 <a class="button" data-download href="${esc(v.download_url)}" download>${icon('download')} Скачать MP4</a>${cover?` <a class="button" href="${esc(cover)}&download=true" download title="Обложка для Reels и Shorts">${icon('download')} Обложка</a>`:''}</div>`;
}

async function renderOrder(main,slug,stillCurrent){
 const o=await api('/own-broll/orders/'+encodeURIComponent(slug));if(!stillCurrent())return;
 draw(main,o,stillCurrent);
 let signature=JSON.stringify([o.state,o.steps,o.versions,o.question,o.messages,o.reviews,o.limit_resume_after,o.consumption]);
 poll(async()=>{const n=await api('/own-broll/orders/'+encodeURIComponent(slug));if(!stillCurrent())return;
  const s=JSON.stringify([n.state,n.steps,n.versions,n.question,n.messages,n.reviews,n.limit_resume_after,n.consumption]);
  if(s!==signature){signature=s;draw(main,n,stillCurrent);}},stillCurrent);
}

function draw(main,o,stillCurrent){
 const reviews=Object.entries(o.reviews).filter(([,v])=>v).map(([k,v])=>`<li>${esc({script:'Сценарий',prevoice:'До голоса',content:'Смысл и речь',visual:'Картинка и монтаж'}[k])}: <b class="${v==='PASS'?'ok':'warn'}">${esc(v)}</b></li>`).join('');
 const paid=['voice','avatar'].map(k=>`<li>${k==='voice'?'Голос':'Аватар'}: ${o.paid[k].succeeded?'оплачен'+(o.paid[k].takes>1?` (${o.paid[k].takes} дубля)`:''):o.paid[k].takes?'в работе':'ещё нет'}</li>`).join('');
 const canStop=!o.trashed&&['running','waiting_limit','starting','queued'].includes(o.state), canContinue=!o.trashed&&['failed','stopped'].includes(o.state);
 const canTrash=!o.trashed&&!['running','waiting_limit','starting','queued'].includes(o.state);
 main.innerHTML=`<a class="text-button ob-back" href="#/own-broll">${icon('back',16)} Все заказы</a><div class="ob-heading">`+header(`СВОЙ B-ROLL · ${(o.agent||'').toUpperCase()}`,o.title,(o.author?o.author+' · ':'')+'создан '+when(o.created_at)+(minutes(o.elapsed_minutes)?' · '+minutes(o.elapsed_minutes):''))+`</div><div class="own-broll ob-detail">
 <div class="ob-main">${player(o)}
  ${o.question?`<section class="panel ob-question"><h2>Агент ждёт вашего ответа</h2><p class="ob-pre">${esc(o.question)}</p><form class="ob-form" novalidate><label>Ваш ответ<textarea name="message" rows="3" maxlength="4000" required data-keep></textarea></label><div class="form-error" role="alert"></div><div class="ob-actions"><button class="button primary">Ответить агенту</button></div></form></section>`:''}
  ${o.report?`<section class="panel"><h2>Отчёт агента</h2><div class="ob-pre">${esc(o.report)}</div></section>`:''}
  ${o.messages.length?`<details class="panel ob-messages" id="ob-messages"><summary>Последние сообщения агента</summary>${o.messages.map(m=>`<p class="ob-pre">${esc(m)}</p>`).join('')}</details>`:''}
 </div>
 <aside class="ob-side"><section class="panel"><div class="ob-card-top">${badge(o.state)}<span class="muted">${o.progress.done} / ${o.progress.total}</span></div>
  ${o.state==='waiting_limit'&&o.limit_resume_after?`<p class="ob-note">Лимит подписки ${esc(o.limit_provider||'')} исчерпан — продолжит сам после ${esc(when(o.limit_resume_after))}.</p>`:''}${o.state==='failed'&&o.limit_resume_after?`<p class="ob-note">Лимит подписки ${esc(o.limit_provider||'')} исчерпан до ${esc(when(o.limit_resume_after))} — нажмите «Продолжить» после этого времени.</p>`:''}${queueNote(o)}
  ${steps(o)}
  ${o.trashed?'<p class="ob-note">Заказ в корзине: файлы, оплаты и история сохранены.</p>':''}
  ${canContinue?'<div class="ob-form"><label>Сообщение агенту (необязательно)<textarea name="continue_message" rows="3" maxlength="3000" data-keep data-continue-message placeholder="Что вы изменили за паузу или что поправить"></textarea></label></div>':''}
  <div class="ob-actions">${canStop?'<button class="button" data-stop>'+icon('pause',16)+(o.state==='queued'?' Убрать из очереди':' Остановить')+'</button>':''}${canContinue?'<button class="button primary" data-continue>'+icon('retry',16)+' Продолжить</button>':''}${canTrash?'<button class="button" data-trash>'+icon('trash',16)+' В корзину</button>':''}${o.trashed?'<button class="button primary" data-restore>'+icon('retry',16)+' Восстановить</button><button class="button danger" data-purge>'+icon('trash',16)+' Удалить навсегда</button>':''}</div>
  <div class="form-error" role="alert" data-action-error></div></section>
  <section class="panel"><h2>Проверки и оплата</h2><ul class="ob-list">${reviews||'<li class="muted">Проверок ещё не было</li>'}${paid}</ul>
  <p class="ob-note">${presenterLine(o)}</p>
  <p class="ob-note">Ссылка: <a href="${esc(o.url)}" target="_blank" rel="noopener noreferrer">${esc(o.url)}</a></p>
  ${o.notes?`<p class="ob-note">Пожелания: ${esc(o.notes)}</p>`:''}<p class="ob-note">CTA: ${esc(o.own_cta)}</p></section>${usageBlock(o.consumption)}</aside></div>`;
 const root=main.querySelector('.own-broll');
 const video=root.querySelector('video');
 root.querySelectorAll('[data-version]').forEach(b=>b.onclick=()=>{const v=o.versions[Number(b.dataset.version)];video.src=v.url;root.querySelectorAll('[data-version]').forEach(x=>x.classList.toggle('primary',x===b));
  root.querySelector('[data-download]').href=v.download_url;root.querySelector('[data-version-info]').textContent=`${v.title} · ${sizeMb(v.bytes)} · SHA ${(v.sha256||'').slice(0,12)}`;});
 const act=async(path,body,done)=>{const err=root.querySelector('[data-action-error]');err.textContent='';
  try{const r=await send(path,{request_key:newKey(),...body});if(r.ok===false){err.textContent=r.error||'Не выполнено.';return false;}toast(done(r));
   const n=await api('/own-broll/orders/'+encodeURIComponent(o.slug));if(stillCurrent())draw(main,n,stillCurrent);return true;}
  catch(e){err.textContent=e.message;return false;}};
 root.querySelector('[data-stop]')?.addEventListener('click',async e=>{e.currentTarget.disabled=true;await act(`/own-broll/orders/${o.slug}/stop`,{},r=>r.dequeued?'Заказ убран из очереди':'Заказ остановлен — оплаченное сохранено');});
 root.querySelector('[data-continue]')?.addEventListener('click',async e=>{e.currentTarget.disabled=true;await act(`/own-broll/orders/${o.slug}/continue`,{message:(root.querySelector('[data-continue-message]')?.value||'').trim()},r=>r.queued?'Заказ в очереди — продолжит, когда освободится место':'Агент продолжает работу');});
 root.querySelector('[data-restore]')?.addEventListener('click',async e=>{e.currentTarget.disabled=true;await act(`/own-broll/orders/${o.slug}/restore`,{},()=>'Заказ восстановлен');});
 root.querySelector('[data-trash]')?.addEventListener('click',()=>confirmDialog({title:'Переместить в корзину?',text:'Заказ пропадёт из списка. Файлы, видео, оплаты и история сохранятся — его можно восстановить.',action:'В корзину',
  run:()=>send(`/own-broll/orders/${o.slug}/trash`,{request_key:newKey()}),done:'Заказ перемещён в корзину',after:()=>{location.hash='#/own-broll';}}));
 root.querySelector('[data-purge]')?.addEventListener('click',()=>confirmDialog({title:'Удалить навсегда?',danger:true,
  text:'Видео, исходник, озвучка, аватар и рабочие файлы этого заказа будут удалены с сервера. Восстановить их будет нельзя. Сохранится короткая запись: что заказано, что оплачено и что выдано.',
  check:'Я понимаю, что восстановить ролик будет нельзя',action:'Удалить навсегда',
  run:()=>send(`/own-broll/orders/${o.slug}/purge`,{request_key:newKey(),confirm:o.slug}),done:r=>`Заказ удалён навсегда${r.freed_mb?` · освобождено ${r.freed_mb} МБ`:''}`,after:()=>{view='trash';location.hash='#/own-broll';}}));
 const form=root.querySelector('.ob-question form');
 if(form)form.onsubmit=async event=>{event.preventDefault();const message=form.elements.message.value.trim();const err=form.querySelector('[role=alert]');
  if(!message){err.textContent='Напишите ответ.';return;}const button=form.querySelector('button');button.disabled=true;
  try{const r=await send(`/own-broll/orders/${o.slug}/answer`,{request_key:newKey(),message});if(r.ok===false){err.textContent=r.error||'Ответ не отправлен.';return;}
   toast(r.queued?'Ответ отправлен — агент продолжит, когда освободится место':'Ответ отправлен — агент продолжает');const n=await api('/own-broll/orders/'+encodeURIComponent(o.slug));if(stillCurrent())draw(main,n,stillCurrent);}
  catch(e){err.textContent=e.message;}finally{button.disabled=false;}};
}

function confirmDialog({title,text,check,action,danger,run,done,after}){
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">${esc(title)}</h2>${closeButton}</div><p>${esc(text)}</p>
  ${check?`<label class="purge-confirm"><input type="checkbox" name="confirmed" required>${esc(check)}</label>`:''}<div class="form-error" role="alert"></div>
  <div class="dialog-actions"><button type="button" class="button" data-cancel>Отмена</button><button type="submit" class="button ${danger?'danger':'primary'}" ${check?'disabled':''}>${esc(action)}</button></div></form>`);
 const form=el.querySelector('form'),btn=form.querySelector('[type=submit]');
 if(check)form.elements.confirmed.onchange=()=>{btn.disabled=!form.elements.confirmed.checked;};
 el.querySelector('[data-cancel]').onclick=()=>el.close();
 form.onsubmit=async e=>{e.preventDefault();if(check&&!form.elements.confirmed.checked)return;btn.disabled=true;
  try{const r=await run();if(r.ok===false){form.querySelector('[role=alert]').textContent=r.error||'Не выполнено.';btn.disabled=false;return;}
   el.close();toast(typeof done==='function'?done(r):done);after?.();}
  catch(err){form.querySelector('[role=alert]').textContent=err.message;btn.disabled=false;}};
}
