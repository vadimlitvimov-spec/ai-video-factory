import {presenterFields,bindPresenter,presenterValue} from './presenters.js';
import {api,post,write,newKey,pending} from './api.js';
import {bindReview,presetSelector,renderSettings,compareDonor} from './workspace.js';
import {esc,icon,badge,date,bytes,num,money,active,toast,header,empty,progress,modal,closeButton,states} from './ui.js';

const main=document.querySelector('#main'), network=document.querySelector('#network');
let route='', catalog, currentJob, filter='all', query='', offset=0, busy=false, pollTimer, pollDelay=5000, requestVersion=0;
let signedIn=false, startPromise, loginTimer, networkLimitsModule;
const ownBrollRoute=/^own-broll(\/[A-Za-z0-9][A-Za-z0-9_-]{2,80})?$/;
const carouselRoute=/^carousels(\/[A-Za-z0-9][A-Za-z0-9_-]{2,80})?$/;  // «Карусели», test format 2026-10-05
// «Свой B-roll» is the main mode (owner 2026-10-02): the panel opens there and «Новый ролик» leads there.
const safeRoute=raw=>{const value=String(raw||'');return /^#\/(queue|library|media|settings|costs|system|network|jobs\/[a-f0-9-]{36})$/.test(value)||ownBrollRoute.test(value.slice(2))||carouselRoute.test(value.slice(2))?value:'#/own-broll';};
const nav=[['own-broll','Свой B-roll','film'],['carousels','Карусели','copy'],['network','Сеть аккаунтов','queue'],['queue','Студия Factory','queue'],['library','Библиотека','library'],['media','Медиасистема','library'],['settings','Пресеты','settings'],['costs','Лимиты и расходы','costs'],['system','Настройки','settings']];
document.querySelector('#nav').innerHTML=nav.map(([r,t,i])=>`<a href="#/${r}" data-nav="${r}">${icon(i)}<span>${t}</span>${r==='queue'?'<span id="nav-count"></span>':''}</a>`).join('');
document.querySelector('#logout').onclick=async()=>{try{await post('/logout',{});location.reload();}catch(e){toast(e.message,true);}};
document.querySelector('#sidebar-new')?.addEventListener('click',async()=>{
 if(!signedIn){start();return;}
 (await import('/own-broll-assets/own-broll.js')).focusNewOrder();
 if(location.hash==='#/own-broll')navigate();else location.hash='#/own-broll';
});
const newButton=`<button class="button primary" data-new>${icon('plus')}Новый ролик</button>`;
const fields=()=>{try{return JSON.parse(localStorage.getItem('ceh.draft')||'{}');}catch{return {};}};
const holdNotice=items=>items?.length?`<div class="notice danger provider-hold" role="status">${icon('alert')}<div><strong>${esc(items[0].message)}</strong><p>${esc(items[0].hint)}</p>${items[0].approval_id?`<a class="button" href="/confirm/${esc(items[0].approval_id)}">Открыть подтверждение</a>`:''}</div></div>`:'';
const providerName=p=>({elevenlabs_bridge:'ElevenLabs',heygen_avatar_iii:'HeyGen · Avatar III',codex:'Codex',other:'Другое'}[p]||p);

const limitName=id=>({codex:'Codex',base_model_inference:'Базовые модели'})[id]||id||'Лимит';
function subscriptionWindowLabel(minutes){
 if(minutes===10080)return 'Недельный лимит';
 if(minutes===300)return 'Лимит на 5 часов';
 if(!Number.isFinite(minutes)||minutes<=0)return 'Лимит подписки';
 return minutes%1440===0?`Лимит · ${num(minutes/1440)} дн.`:minutes%60===0?`Лимит · ${num(minutes/60)} ч.`:`Лимит · ${num(minutes)} мин.`;
}
function subscriptionPercent(window){
 if(window.status==='unavailable'||!Number.isFinite(window.percent)||window.percent<0)return 'Нет замера';
 if(window.below_precision){const precision=Number.isFinite(window.precision_percent)&&window.precision_percent>0?window.precision_percent:1;return '<'+precision.toLocaleString('ru-RU',{maximumFractionDigits:10})+'%';}
 if(window.no_visible_change)return 'Без видимого изменения';
 if(window.percent>0&&window.percent<0.01)return '<0,01%';
 return '≈'+window.percent.toLocaleString('ru-RU',{maximumFractionDigits:2})+'%';
}
function subscriptionUsage(subscription){
 const data=subscription||{status:'unmeasured',windows:[]};
 const windows=Array.isArray(data.windows)?data.windows:[];
 const label=data.status==='measuring'?'Пока':data.status==='partial'?'частично':'';
 const note=data.note?`<p class="subscription-note">${esc(data.note)}</p>`:'';
 if(data.status==='unmeasured'||!windows.length)return `<div class="subscription-empty">${data.status==='measuring'?'Идёт замер':data.status==='unmeasured'?'Не измерялось':'Нет замера'}</div>${note}`;
 const accountKey=w=>w.account_label?`label:${w.account_label}`:`route:${w.route||'unknown'}`;
 const accounts=[...new Set(windows.map(accountKey))];
 return `${label?`<p class="subscription-status">${label}</p>`:''}${accounts.map(key=>{
  const items=windows.filter(w=>accountKey(w)===key), limits=new Set(items.map(w=>w.limit_id)), route=items[0].route||'unknown';
  const account=items[0].account_label||({primary:'Основной аккаунт',secondary:'Резервный аккаунт',unknown:'Аккаунт не определён'})[route]||'Аккаунт не определён';
  return `<div class="subscription-account">${accounts.length>1||items[0].account_label||route!=='primary'?`<p class="subscription-account-name">${esc(account)}</p>`:''}<dl class="subscription-windows">${items.map(w=>`<div><dt>${esc(subscriptionWindowLabel(w.window_minutes))}${limits.size>1?`<small>${esc(limitName(w.limit_id))}</small>`:''}</dt><dd>${esc(subscriptionPercent(w))}${w.status==='partial'&&data.status!=='partial'?'<small>частично</small>':''}</dd></div>`).join('')}</dl></div>`;
 }).join('')}${note}`;
}


async function loadAccountLimits(){
 const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),10000);
 try{return await api('/account-limits',{signal:controller.signal});}
 catch{return {unavailable:true,accounts:[]};}
 finally{clearTimeout(timeout);}
}
function accountLimitTime(value,seconds=false){
 if(value===null||value===undefined||value==='')return '';
 const parsed=new Date(seconds?value*1000:value);
 if(!Number.isFinite(parsed.getTime()))return '';
 return `<time datetime="${parsed.toISOString()}">${esc(parsed.toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'}))}</time>`;
}
function accountLimitsPanel(data){
 const accounts=Array.isArray(data?.accounts)?data.accounts:[];
 const percent=value=>value.toLocaleString('ru-RU',{maximumFractionDigits:2})+'%';
 const now=Date.now();
 const cards=accounts.map(account=>{
  const name=account.name==='primary'?'primary':account.name==='secondary'?'secondary':'unknown';
  const label=({primary:'Основной аккаунт',secondary:'Резервный аккаунт',unknown:'Аккаунт Codex'})[name];
  const state=({ready:'Подключён',needs_auth:'Нужен вход',disabled:'Отключён',cooldown:'Ожидает лимит'})[account.state]||'Состояние неизвестно';
  const stale=account.status==='stale', observed=accountLimitTime(account.observed_at), checked=accountLimitTime(account.checked_at);
  const windows=Array.isArray(account.windows)?account.windows:[], limits=new Set(windows.map(window=>window.limit_id));
  const content=windows.map(window=>{
   const reset=Number.isFinite(window.resets_at)&&window.resets_at>0?window.resets_at:null;
   const expired=reset!==null&&reset*1000<=now;
   const measured=account.status!=='unavailable'&&observed&&Number.isFinite(window.remaining_percent)&&Number.isFinite(window.used_percent)&&window.remaining_percent>=0&&window.remaining_percent<=100&&window.used_percent>=0&&window.used_percent<=100;
   const showValue=measured&&!expired;
   return `<div class="account-limit-window${stale?' is-stale':''}${expired?' is-expired':''}"><p class="account-limit-window-name">${esc(subscriptionWindowLabel(window.window_minutes))}${limits.size>1?` · ${esc(limitName(window.limit_id))}`:''}</p>${expired?'<p class="account-limit-empty">Ожидаем замер после сброса</p>':showValue?`<div class="account-limit-numbers"><strong class="account-limit-remaining">${stale?'По последнему замеру осталось':'Осталось'} ${esc(percent(window.remaining_percent))}</strong><span>Использовано ${esc(percent(window.used_percent))}</span></div><progress value="${window.remaining_percent}" max="100" aria-label="${esc(label+' · '+subscriptionWindowLabel(window.window_minutes)+' · осталось '+percent(window.remaining_percent)+(stale?' · устаревшие данные':''))}"></progress>`:'<p class="account-limit-empty">Нет замера</p>'}<p class="account-limit-reset">${reset===null?'Время сброса неизвестно':`${expired?'Сброс был':'Сброс'} · ${accountLimitTime(reset,true)}`}</p></div>`;
  }).join('');
  return `<article class="account-limit-card" data-account="${name}"><div class="account-limit-heading"><h3>${label}</h3><span>${state}</span></div>${stale?'<p class="account-limit-status">Устаревшие данные</p>':account.status==='unavailable'?'<p class="account-limit-status">Замер недоступен</p>':''}${content||'<p class="account-limit-empty">Нет замера</p>'}<p class="account-limit-observed">${observed?'Последний замер · '+observed:'Последнего замера нет'}</p>${checked&&account.status!=='ok'?`<p class="account-limit-checked">Проверено · ${checked}</p>`:''}</article>`;
 }).join('');
 return `<section class="panel account-limits-panel" aria-labelledby="account-limits-heading"><div class="section-heading"><div><h2 id="account-limits-heading">Лимиты аккаунтов</h2><p>Остаток подписки Codex. Обновляется раз в минуту.</p></div></div>${data?.unavailable?'<p class="panel-note" role="status">Лимиты аккаунтов сейчас недоступны.</p>':cards?`<div class="account-limits-grid">${cards}</div>`:'<p class="panel-note">Нет замера лимитов аккаунтов.</p>'}</section>`;
}

function connected(ok,error){
 document.querySelector('#connection').innerHTML=`<span class="dot ${ok?'online':'offline'}"></span>${ok?'Сервер подключён':'Нет связи с сервером'}`;
 document.querySelector('#freshness').textContent=ok?'Обновлено '+new Date().toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'}):'Данные могут устареть';
 if(ok){network.hidden=true;pollDelay=5000;}else{network.hidden=false;network.innerHTML=`${icon('alert')}<span>${esc(error||'Связь прервана. Производство продолжается на сервере.')}</span><button class="text-button" id="reconnect">Повторить</button>`;document.querySelector('#reconnect').onclick=()=>signedIn?refresh(false):start();pollDelay=Math.min(pollDelay*2,30000);}
}

function loginScreen(message='В этом браузере ещё не выполнен вход или срок сессии закончился. Нажмите «Войти в цех» — открытая страница и черновик сохранятся.'){
 signedIn=false;networkLimitsModule?.stopLimitMonitor();catalog=null;requestVersion++;clearTimeout(pollTimer);clearTimeout(loginTimer);
 document.querySelector('#connection').innerHTML='<span class="dot online"></span>Сервер доступен · нужен вход';
 document.querySelector('#freshness').textContent='Вход не выполнен';network.hidden=true;
 const browser=/Edg\//.test(navigator.userAgent)?'edge':/Chrome\//.test(navigator.userAgent)?'chrome':'default';
 const href='ceh-studio://open?'+new URLSearchParams({route:safeRoute(location.hash),browser});
 main.innerHTML=header('ДОСТУП К ЦЕХУ','Вход в рабочее пространство','')+`<section class="panel login-panel">${empty('Войдите в этом браузере',message,`<div class="login-actions"><a class="button primary" id="launch-login" href="${esc(href)}">${icon('external')}Войти в цех</a><button class="button" id="retry-login">Я уже вошёл</button></div>`)}<p class="login-help" id="login-help">Если браузер предложит открыть приложение «Цех», нажмите «Открыть». Если кнопка не сработала, откройте ярлык «Открыть цех» в папке проекта.</p></section>`;
 document.querySelector('#launch-login').onclick=()=>{document.querySelector('#login-help').textContent='Ожидаем вход. Разрешите браузеру открыть приложение «Цех». Эта вкладка подключится автоматически после входа в том же браузере.';};
 document.querySelector('#retry-login').onclick=start;document.querySelector('#logout').hidden=true;
 if(!document.hidden)loginTimer=setTimeout(checkLogin,5000);
}
async function checkLogin(){
 try{await api('/session');await start();}
 catch(e){if(e.status===401){if(!document.hidden)loginTimer=setTimeout(checkLogin,5000);}else startFailure(e);}
}

async function start(){
 if(startPromise)return startPromise;
 startPromise=initialize().finally(()=>{startPromise=null;if(location.hash.startsWith('#ticket='))void start();});
 return startPromise;
}
async function initialize(){
 clearTimeout(loginTimer);
 const hash=location.hash;
 if(hash.startsWith('#ticket=')){
   const params=new URLSearchParams(hash.slice(1));
   history.replaceState(null,'',location.pathname+safeRoute(params.get('next')));
   try{await post('/login',{ticket:params.get('ticket')});}catch(e){
     // An already-used entry link must not lock out a still-valid browser session.
     if(e.status!==401){if(e.status===0||e.status>=500){startFailure(e);return;}loginScreen(e.message);return;}
     try{await api('/session');}catch{loginScreen(e.message);return;}
   }
 }
 try{await api('/session');catalog=await api('/catalog');signedIn=true;document.querySelector('#logout').hidden=false;
   void import('/network-assets/limits.js').then(module=>{networkLimitsModule=module;if(signedIn)module.startLimitMonitor(()=>signedIn,()=>loginScreen());}).catch(()=>{});
   await navigate();
   const unfinished=pending();if(signedIn&&unfinished)recoverDialog(unfinished);
 }catch(e){if(e.status===401)loginScreen();else startFailure(e);}
}
function startFailure(e){
 signedIn=false;networkLimitsModule?.stopLimitMonitor();catalog=null;clearTimeout(pollTimer);connected(false,e.message);main.innerHTML=empty('Не удалось загрузить цех','Проверьте соединение. Сохранённые заказы продолжат работу.', '<button class="button" id="retry-start">Подключиться</button>');document.querySelector('#retry-start').onclick=start;
 if(!document.hidden)loginTimer=setTimeout(start,pollDelay);
}

function recoverDialog(item){
 const el=modal(`<div class="dialog-header"><div><div class="eyebrow">СВЯЗЬ ПРЕРВАЛАСЬ</div><h2 id="dialog-title">Восстановить ответ</h2></div></div><p>Последнее действие могло выполниться на сервере. Получим его результат по сохранённому ключу — второй заказ или повторная оплата не создадутся.</p><p class="muted">${date(item.at)}</p><div class="dialog-actions"><button class="button primary" id="recover">Восстановить</button></div><div class="form-error" role="alert"></div>`);
 el.querySelector('#recover').onclick=async e=>{e.currentTarget.disabled=true;try{const r=await write(item.path,item.body);el.close();toast('Ответ восстановлен');if(r.job_ids)location.hash='#/jobs/'+r.job_ids[0];else if(r.slug&&ownBrollRoute.test('own-broll/'+r.slug))location.hash='#/own-broll/'+r.slug;else await refresh(false);}catch(err){if([401,403].includes(err.status)){el.close();loginScreen('Сессия завершилась. Откройте ярлык цеха для входа; ключ последнего действия сохранён.');}else if(!pending()){el.close();toast(err.message,true);await refresh(false);}else{el.querySelector('.form-error').textContent=err.message;e.currentTarget.disabled=false;}}};
 const preventCancel=e=>e.preventDefault();el.addEventListener('cancel',preventCancel);
 el.addEventListener('close',()=>el.removeEventListener('cancel',preventCancel),{once:true});
}
window.addEventListener('ceh:network-unauthorized',()=>{if(signedIn)loginScreen();});
window.addEventListener('ceh:recover',()=>{if(pending()){document.querySelector('#modal').close();recoverDialog(pending());}});

async function navigate(){
 previewObserver?.disconnect();
 route=location.hash.slice(2)||'own-broll';clearTimeout(pollTimer);requestVersion++;currentJob=null;offset=0;
 const section=route.startsWith('jobs/')?'queue':route.startsWith('own-broll')?'own-broll':route.startsWith('carousels')?'carousels':route;
 for(const link of document.querySelectorAll('[data-nav]')){const selected=link.dataset.nav===section;link.classList.toggle('selected',selected);if(selected)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');}
 document.querySelector('#breadcrumb').textContent=nav.find(([r])=>r===section)?.[1]||'Производство';
 if(!['queue','library','media','costs','system','settings','network'].includes(route)&&!/^jobs\/[a-f0-9-]{36}$/.test(route)&&!ownBrollRoute.test(route)&&!carouselRoute.test(route)){main.innerHTML=empty('Страница не найдена','Вернитесь к производству.','<a class="button" href="#/queue">Открыть очередь</a>');return;}
 main.innerHTML='<div class="initial-loading"><span class="spinner"></span>Загружаем…</div>';
 await refresh(false);main.focus({preventScroll:true});
}
window.addEventListener('hashchange',()=>{if(location.hash.startsWith('#ticket='))start();else if(signedIn)navigate();else start();});

async function refresh(background=true){
 if(!signedIn)return;
 if(background&&(route==='media'||route==='network'||ownBrollRoute.test(route)||carouselRoute.test(route))){schedule();return;}
 if(busy||document.querySelector('#modal').open){schedule();return;}
 const version=++requestVersion, target=route;
 try{
   if(target==='queue'||target==='library'){
     const selected=target==='library'?'library':filter;
     const data=await api(`/jobs?state=${selected}&q=${encodeURIComponent(query)}&offset=${offset}`);
     if(version!==requestVersion||target!==route)return;
     renderQueue(data,target==='library',background);
   }else if(target.startsWith('jobs/')){
     const job=await api('/jobs/'+target.split('/')[1]);if(version!==requestVersion||target!==route||(background&&document.querySelector('#modal').open))return;
     // Preserve the player, focus and open sections on status-only polling.
     const signature=JSON.stringify({s:job.state,p:job.progress,frames:job.frame_review,minutes:Math.floor((job.latency?.wall_seconds||0)/60),r:job.revision,deleted:job.deleted,st:job.stages,v:job.versions.length,c:job.costs.entries.length,subscription:job.costs.subscription,feedback:job.feedback_revision,related:job.related_revisions});
     if(!background||main.dataset.signature!==signature){const open=[...main.querySelectorAll('details[open]')].map(x=>x.id);await renderJob(job);main.dataset.signature=signature;for(const id of open)document.getElementById(id)?.setAttribute('open','');}
     currentJob=job;
   }else if(target==='costs'||target==='system'){
     const [data,limits]=await Promise.all([api('/'+target),loadAccountLimits()]);
     if(version!==requestVersion||target!==route)return;
     const limitsPanel=accountLimitsPanel(limits), signature=JSON.stringify({data,limitsPanel});
     if(!background||main.dataset.signature!==signature){
      if(target==='costs')renderCosts(data,limitsPanel);else renderSystem(data,limitsPanel);
      main.dataset.signature=signature;
     }
   }else if(target==='media'){
     if(!background){
       const media=await import('/media-assets/media.js');
       if(version!==requestVersion||target!==route)return;
       await media.renderMedia(main,()=>version===requestVersion&&target===route);
     }
   }else if(ownBrollRoute.test(target)){
     if(!background){
       const own=await import('/own-broll-assets/own-broll.js');
       if(version!==requestVersion||target!==route)return;
       await own.renderOwnBroll(main,target,()=>version===requestVersion&&target===route);
     }
   }else if(carouselRoute.test(target)){
     if(!background){
       const carousel=await import('/carousel-assets/carousel.js');
       if(version!==requestVersion||target!==route)return;
       await carousel.renderCarousels(main,target,()=>version===requestVersion&&target===route);
     }
   }else if(target==='network'){
     if(!background){
       const module=await import('/network-assets/network.js');
       if(version!==requestVersion||target!==route)return;
       await module.renderNetwork(main,()=>signedIn&&version===requestVersion&&target===route);
     }
   }else if(target==='settings'){
     await renderSettings(main,refresh);
   }
   connected(true);
 }catch(e){if(version!==requestVersion)return;if(e.status===401){loginScreen();return;}if(e.status===404){main.innerHTML=empty('Заказ не найден','Проверьте ссылку или вернитесь в очередь.','<a href="#/queue" class="button">Все ролики</a>');}else connected(false,e.message);}
 finally{schedule();}
}
function schedule(){clearTimeout(pollTimer);if(signedIn&&!document.hidden)pollTimer=setTimeout(()=>refresh(true),pollDelay);}
document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(pollTimer);clearTimeout(loginTimer);}else if(signedIn)refresh(true);else start();});
window.addEventListener('focus',()=>{if(!signedIn)start();});

let previewObserver;
const previewCache=new Map();
function galleryPreviews(){
 previewObserver?.disconnect();
 const waiting=[];let inFlight=0;
 const pump=()=>{
  while(inFlight<3&&waiting.length){
   const cover=waiting.shift();if(!cover.isConnected)continue;
   inFlight++;
   const key=cover.dataset.previewJob+':'+cover.dataset.previewRevision;
   const request=previewCache.has(key)?Promise.resolve(previewCache.get(key)):api('/jobs/'+cover.dataset.previewJob).then(job=>{const version=job.versions?.[0];if(version){previewCache.set(key,version);if(previewCache.size>100)previewCache.delete(previewCache.keys().next().value);}return version;});
   request.then(version=>{
    if(!cover.isConnected||!version)return;
    const video=document.createElement('video');video.muted=true;video.playsInline=true;video.preload='metadata';video.tabIndex=-1;video.setAttribute('aria-hidden','true');
    video.addEventListener('loadeddata',()=>cover.classList.add('preview-ready'),{once:true});
    video.addEventListener('error',()=>{video.remove();cover.classList.remove('preview-ready');},{once:true});
    video.src=version.url+'#t=0.15';cover.prepend(video);
   }).catch(()=>{}).finally(()=>{inFlight--;pump();});
  }
 };
 previewObserver=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){previewObserver.unobserve(entry.target);waiting.push(entry.target);}pump();},{rootMargin:'180px'});
 main.querySelectorAll('[data-preview-job]').forEach(cover=>previewObserver.observe(cover));
}
function videoCard(job,index,library){
 const ready=!job.purge_pending&&(job.state==='completed'||library), percentage=Math.round(job.progress.done/Math.max(job.progress.total,1)*100);
 const caption=job.current.map(x=>x.title).join(' · ')||(ready?'Открыть и скачать':job.state==='paused'?'Продолжите, когда будете готовы':job.state==='failed'?'Открыть подробности':'Подготовка выпуска');
 return `<article class="video-card">${job.deleted&&!job.purge_pending?`<button class="card-delete icon-button" data-restore="${job.id}" aria-label="Восстановить: ${esc(job.title)}" title="Восстановить">${icon('retry',18)}</button>`:job.deleted?'':`<button class="card-delete icon-button" data-delete="${job.id}" aria-label="Удалить: ${esc(job.title)}" title="Удалить">${icon('trash',18)}</button>`}<a class="video-card-cover ${ready?'is-ready':''}" href="#/jobs/${job.id}" aria-label="${ready?'Смотреть':'Открыть'}: ${esc(job.title)}" ${ready?`data-preview-job="${job.id}" data-preview-revision="${job.revision}"`:''}><div class="video-card-placeholder">${icon(ready?'play':'film',34)}<span>${ready?'Готовый ролик':active(job.state)?'Создаём ролик':job.state==='paused'?'На паузе':job.state==='failed'?'Нужна правка':'Новый выпуск'}</span><span class="video-card-number">${String(index+1+offset).padStart(2,'0')}</span></div><span class="video-card-status">${badge(job.state)}</span>${ready?`<span class="video-card-play">${icon('play',20)}</span>`:''}</a><div class="video-card-content"><a href="#/jobs/${job.id}" class="video-card-title">${esc(job.title)}</a><div class="video-card-meta"><span>${date(job.created_at,true)}</span><span>${ready?'MP4':`${percentage}%`}</span></div><div class="video-card-caption">${active(job.state)?`<progress value="${job.progress.done}" max="${job.progress.total||1}" aria-label="Готовность ${percentage}%"></progress>`:''}<span>${esc(caption)}</span></div>${job.deleted?`<button class="text-button danger-text purge-card-button" data-purge="${job.id}">${icon('trash',16)}${job.purge_pending?'Завершить удаление':'Удалить навсегда'}</button>`:''}</div></article>`;
}
function renderQueue(data,library,background){
 document.querySelector('#nav-count').textContent=data.counts.active||'';
 const signature=JSON.stringify(data);
 if(background&&main.dataset.signature===signature)return;
 const focused=main.contains(document.activeElement)?document.activeElement:null, focus=focused?.id==='search', quickFocus=focused?.id==='quick-url', selection=focus?focused.selectionStart:0;
 const tabs=[['all','Все',data.counts.all],['active','В работе',data.counts.active],['completed','Готовые',data.counts.completed],['attention','Нужна правка',data.counts.attention],['paused','На паузе',data.counts.paused],['trash','Корзина',data.counts.trash||0]];
 main.innerHTML=(library?header('ВАШИ ПРОЕКТЫ','Библиотека','Готовые видео. Смотреть, скачивать, дорабатывать.',newButton):`<section class="studio-hero"><div class="studio-hero-copy"><div class="eyebrow">ВАША ВИДЕОСТУДИЯ</div><h1>Из ссылки —<br>в готовый ролик.</h1><p>Ваш ведущий. Ваш голос. Ваш стиль.</p></div><div class="studio-hero-action"><form id="quick-create"><label for="quick-url">Ссылка на видео</label><div class="quick-create-input"><input id="quick-url" name="url" type="url" required placeholder="https://youtube.com/…" aria-label="Ссылка на видео" autocomplete="off"><button class="button primary" type="submit">Продолжить ${icon('arrow',18)}</button></div><small>Аватар, голос и пожелания — на следующем шаге.</small></form></div></section>`)+holdNotice(data.provider_holds)+
 (!library?`<div class="studio-stats" aria-label="Состояние проектов"><button class="studio-stat" data-filter="active"><strong>${data.counts.active}</strong><span>в работе</span></button><button class="studio-stat" data-filter="completed"><strong>${data.counts.completed}</strong><span>готово</span></button><button class="studio-stat ${data.counts.attention?'attention':''}" data-filter="attention"><strong>${data.counts.attention}</strong><span>требуют внимания</span></button></div>`:'')+
 `<section class="panel queue-panel" aria-label="Список роликов"><div class="queue-toolbar">${!library?`<div class="tabs" role="group" aria-label="Фильтр по статусу">${tabs.map(([v,t,n])=>`<button data-filter="${v}" class="tab ${filter===v?'active':''}" aria-pressed="${filter===v}">${t}<span>${n}</span></button>`).join('')}</div>`:'<h2>Библиотека выпусков</h2>'}<label class="search">${icon('search',18)}<input type="search" id="search" placeholder="Найти ролик…" aria-label="Поиск ролика" value="${esc(query)}"></label></div>`+
 (data.items.length?`<div class="library-grid">${data.items.map((job,index)=>videoCard(job,index,library)).join('')}</div>`:empty(query?'Ничего не найдено':filter==='trash'&&!library?'Корзина пуста':library?'Готовых роликов пока нет':'Здесь будут ваши ролики',query?'Попробуйте другое название или сбросьте фильтр.':filter==='trash'&&!library?'Удалённые ролики появятся здесь.':'Добавьте ссылку, чтобы создать первый выпуск.',query||filter==='trash'&&!library?'':newButton))+
 `<div class="pagination"><span>${data.total?`${offset+1}–${Math.min(offset+data.items.length,data.total)} из ${data.total}`:'0 роликов'}</span><div><button class="icon-button" id="prev" aria-label="Предыдущая страница" ${offset===0?'disabled':''}>${icon('back',18)}</button><button class="icon-button" id="next" aria-label="Следующая страница" ${offset+data.items.length>=data.total?'disabled':''}>${icon('arrow',18)}</button></div></div></section>`;
 main.dataset.signature=signature;
 galleryPreviews();
 const quick=main.querySelector('#quick-create');if(quick){quick.elements.url.value=fields().urls?.split(/\r?\n/)[0]||'';quick.onsubmit=e=>{e.preventDefault();newDialog({...fields(),urls:quick.elements.url.value.trim()});};quick.elements.url.oninput=()=>{const draft=fields();draft.urls=quick.elements.url.value;localStorage.setItem('ceh.draft',JSON.stringify(draft));};}
 main.querySelectorAll('[data-new]').forEach(el=>el.onclick=()=>newDialog());
 main.querySelectorAll('[data-purge]').forEach(el=>el.onclick=()=>purgeDialog(data.items.find(j=>j.id===el.dataset.purge)));
 main.querySelectorAll('[data-delete],[data-restore]').forEach(el=>el.onclick=()=>deleteDialog(data.items.find(j=>j.id===(el.dataset.delete||el.dataset.restore))));
 main.querySelectorAll('[data-filter]').forEach(el=>el.onclick=()=>{filter=el.dataset.filter;offset=0;refresh(false);});
 let searchTimer;main.querySelector('#search').oninput=e=>{query=e.target.value;clearTimeout(searchTimer);searchTimer=setTimeout(()=>{offset=0;refresh(false);},300);};
 main.querySelector('#prev').onclick=()=>{offset=Math.max(0,offset-30);refresh(false);};main.querySelector('#next').onclick=()=>{offset+=30;refresh(false);};
 if(focus){const input=main.querySelector('#search');input.focus();input.setSelectionRange(selection,selection);}
 if(quickFocus)main.querySelector('#quick-url')?.focus({preventScroll:true});
}

function newDialog(prefill){
 if(pending()){recoverDialog(pending());return;}
 const d=prefill||fields(), f=catalog.formats.find(f=>f.id===d.format_id)||catalog.formats[0];
 const el=modal(`<form id="new-form"><div class="dialog-header"><div><div class="eyebrow">СОЗДАНИЕ ВИДЕО</div><h2 id="dialog-title">Новый ролик</h2></div>${closeButton}</div><div class="create-layout"><div class="create-main"><section class="create-section"><label>Ссылка на видео<textarea name="urls" rows="3" required placeholder="https://www.youtube.com/shorts/…">${esc(d.urls||d.donor_url||'')}</textarea><small>Несколько роликов — каждая ссылка с новой строки.</small></label></section><details class="advanced-options" ${d.notes?'open':''}><summary>Текст и пожелания ${icon('chevron',16)}</summary><div class="advanced-content"><label>Фраза в конце ролика<textarea name="cta" rows="2" maxlength="500" required>${esc(d.cta||d.own_cta||'Сохрани, чтобы не потерять.')}</textarea><small>Ваш призыв к действию вместо рекламы донора.</small></label><label>Пожелания <span class="optional">необязательно</span><textarea name="notes" rows="3" maxlength="3000" placeholder="Что сохранить, убрать или подчеркнуть…">${esc(d.notes||'')}</textarea></label></div></details><details class="advanced-options"><summary>Формат ролика <span class="format-chip">50/50 · 9:16</span>${icon('chevron',16)}</summary><div class="advanced-content">${catalog.formats.length>1?`<label>Формат<select name="format_id">${catalog.formats.map(x=>`<option value="${esc(x.id)}" ${x.id===f.id?'selected':''}>${esc(x.title)}</option>`).join('')}</select></label>`:''}<div class="format-summary"><div>${icon('film')}<strong>${esc(f.title)}</strong></div><p>Основная подача 50/50 · Голос ×${f.voice_speed.toFixed(1)} · Титры 1–2 слова</p></div></div></details><p class="create-caption">Цех подготовит сценарий, озвучку, ведущего и монтаж. Страницу можно закрыть после запуска.</p></div><div class="create-sidebar"><div data-preset-slot></div>${presenterFields()}</div></div><div class="create-submit"><div class="form-error" role="alert"></div><p class="form-note create-billing-note">Используются подключённые сервисы HeyGen и ElevenLabs.</p><div class="dialog-actions"><span class="draft-status">Черновик сохранится автоматически</span><button class="button primary" type="submit">Создать ролик ${icon('arrow',18)}</button></div></div></form>`);
 el.classList.add('create-dialog');el.addEventListener('close',()=>el.classList.remove('create-dialog'),{once:true});
 const form=el.querySelector('form');let key=newKey(),startBlocked=true;
 const presenter=bindPresenter(form,{...f.presenter,...(d.presenter||{}),...(d.avatar_id?{avatar_id:d.avatar_id}:{}),...(d.voice_id?{voice_id:d.voice_id}:{})});
 const presetReady=presetSelector(form,d,presenter,f.presenter);
 presetReady.catch(e=>toast(e.message,true));
 const submit=form.querySelector('[type=submit]');submit.disabled=true;
 Promise.all([api('/system'),presetReady]).then(([data])=>{if(!el.open)return;startBlocked=!!data.provider_holds?.length;submit.disabled=startBlocked;if(startBlocked)form.querySelector('.create-billing-note').insertAdjacentHTML('beforebegin',holdNotice(data.provider_holds));}).catch(()=>{if(el.open)form.querySelector('.form-error').textContent='Не удалось проверить доступ к генерации. Черновик сохранён; откройте форму после восстановления связи.';});
 form.querySelector('[name=format_id]')?.addEventListener('change',()=>{const draft=Object.fromEntries(new FormData(form));el.addEventListener('close',()=>newDialog(draft),{once:true});el.close();});
 form.oninput=()=>{const fd=new FormData(form);localStorage.setItem('ceh.draft',JSON.stringify(Object.fromEntries(fd)));};
 form.onsubmit=async e=>{e.preventDefault();if(startBlocked)return;const fd=new FormData(form),urls=fd.get('urls').split(/\r?\n/).map(x=>x.trim()).filter(Boolean),error=form.querySelector('.form-error');
   if(!urls.length||urls.length>30){error.textContent='Добавьте от 1 до 30 ссылок.';return;}
   if(new Set(urls).size!==urls.length){error.textContent='В списке есть одинаковые ссылки. Уберите повторы.';return;}
   const btn=form.querySelector('[type=submit]');btn.disabled=true;error.textContent='';busy=true;
   try{const result=await write('/jobs',{request_key:key,format_id:form.dataset.presetFormat||fd.get('format_id')||f.id,presenter:presenterValue(form),...(fd.get('preset_id')?{preset_id:fd.get('preset_id'),preset_version:Number(form.dataset.presetVersion)}:{}),donors:urls.map(url=>({donor_url:url,own_cta:fd.get('cta'),notes:fd.get('notes')}))});localStorage.removeItem('ceh.draft');el.close();toast(`Добавлено в очередь: ${result.job_ids.length}`);if(result.job_ids.length===1)location.hash='#/jobs/'+result.job_ids[0];else{filter='all';location.hash='#/queue';}busy=false;await refresh(false);}
   catch(err){error.textContent=err.message;btn.disabled=false;if(pending()){el.close();recoverDialog(pending());}else key=newKey();}finally{busy=false;}
 };
}

function purgeDialog(job){
 if(pending()){recoverDialog(pending());return;}
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">Удалить навсегда?</h2>${closeButton}</div><p><strong>${esc(job.title)}</strong></p><p>Готовые видео и рабочие файлы этого выпуска будут удалены с сервера. Восстановить их через цех будет нельзя. Запись о расходах сохранится.</p><label class="purge-confirm"><input type="checkbox" name="confirmed" required>Я понимаю, что восстановить ролик будет нельзя</label><div class="form-error" role="alert"></div><div class="dialog-actions"><button type="button" class="button" id="keep-job">Отмена</button><button type="submit" class="button danger" disabled>Удалить навсегда</button></div></form>`);
 const key=newKey(),form=el.querySelector('form'),btn=form.querySelector('[type=submit]');
 form.elements.confirmed.onchange=()=>{btn.disabled=!form.elements.confirmed.checked;};
 el.querySelector('#keep-job').onclick=()=>el.close();
 form.onsubmit=async e=>{e.preventDefault();if(!form.elements.confirmed.checked)return;btn.disabled=true;busy=true;
  const prevent=e=>e.preventDefault();el.addEventListener('cancel',prevent);el.querySelectorAll('[data-close],#keep-job,[name=confirmed]').forEach(x=>x.disabled=true);btn.textContent='Удаляем…';
  try{await write(`/jobs/${job.id}/actions`,{request_key:key,revision:job.revision,action:'purge',confirm_job_id:job.id});el.close();toast('Ролик удалён навсегда');offset=0;busy=false;if(route.startsWith('jobs/')){filter='trash';location.hash='#/queue';}else await refresh(false);}
  catch(err){el.querySelector('.form-error').textContent=err.message;btn.disabled=false;btn.textContent='Удалить навсегда';el.querySelectorAll('[data-close],#keep-job,[name=confirmed]').forEach(x=>x.disabled=false);if(pending()){el.close();recoverDialog(pending());}}finally{busy=false;el.removeEventListener('cancel',prevent);}
 };
}
function deleteDialog(job){
 if(pending()){recoverDialog(pending());return;}
 if(!job.deleted&&active(job.state)){toast('Сначала поставьте ролик на паузу на странице выпуска.',true);return;}
 const restoring=!!job.deleted;
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">${restoring?'Восстановить ролик?':'Удалить ролик?'}</h2>${closeButton}</div><p><strong>${esc(job.title)}</strong></p><p>${restoring?'Ролик вернётся в студию с прежним статусом. Производство автоматически не запускается.':'Ролик переместится в корзину и исчезнет из студии и библиотеки. Его можно восстановить. Файлы и история сохранятся; место на диске не освобождается.'}</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button type="button" class="button" id="keep-job">Отмена</button><button type="submit" class="button ${restoring?'primary':'danger'}">${restoring?'Восстановить':'Удалить в корзину'}</button></div></form>`);
 const key=newKey();el.querySelector('#keep-job').onclick=()=>el.close();
 el.querySelector('form').onsubmit=async e=>{e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;busy=true;
  try{await write(`/jobs/${job.id}/actions`,{request_key:key,revision:job.revision,action:restoring?'restore':'delete'});el.close();toast(restoring?'Ролик восстановлен':'Ролик перемещён в корзину');offset=0;busy=false;if(route.startsWith('jobs/')){filter=restoring?'all':'trash';location.hash='#/queue';}else await refresh(false);}
  catch(err){el.querySelector('.form-error').textContent=err.message;btn.disabled=false;if(pending()){el.close();recoverDialog(pending());}}finally{busy=false;}
 };
}
async function renderJob(job){
 if(job.deleted){
  main.innerHTML=`<a class="back-link" href="#/queue">${icon('back',16)}Все ролики</a>`+header('КОРЗИНА',job.title,'Ролик удалён из студии. Файлы и история сохранены.',`<button class="button primary" id="restore-job">${icon('retry')}Восстановить</button><button class="button danger" id="purge-job">Удалить навсегда</button>`);
  main.querySelector('#restore-job').onclick=()=>deleteDialog(job);
  if(job.purge_pending){main.querySelector('#restore-job').remove();main.querySelector('.page-heading p').textContent='Удаление не завершено. Продолжите, чтобы удалить оставшиеся файлы.';}
  main.querySelector('#purge-job').onclick=()=>purgeDialog(job);return;
 }

 const oldPlayer=currentJob?.id===job.id?main.querySelector('#result-video'):null;
 const oldVersion=oldPlayer?main.querySelector('#version-select')?.value:null, wasPlaying=oldPlayer&&!oldPlayer.paused;
 const groups=catalog.groups.map(g=>({...g,stages:job.stages.filter(s=>s.group===g.id)})).filter(g=>g.stages.length).map(g=>g.id==='script'&&g.stages.some(s=>s.producer_protocol==='chat-producer-v1')?{...g,title:'Создание ролика'}:g);
 const extra=job.stages.filter(s=>s.group==='other');if(extra.length)groups.push({id:'other',title:'Дополнительные шаги',stages:extra});
 const versions=job.versions, newest=versions[0];
 const actions=(active(job.state)?`<button class="button" data-action="pause">${icon('pause')}Пауза</button>`:'')+(job.state==='paused'&&job.compatible&&!job.provider_blocked?`<button class="button primary" data-action="resume">${icon('play')}Продолжить</button>`:'')+(job.state==='failed'&&job.compatible&&!job.provider_blocked?`<button class="button primary" data-action="retry">${icon('retry')}Повторить</button>`:'');
 const canUpload=job.compatible&&['failed','paused'].includes(job.state)&&job.stages.some(s=>s.key==='acquire'&&['failed','pending'].includes(s.state));
 main.innerHTML=`<a class="back-link" href="#/queue">${icon('back',16)}Все ролики</a>`+
 `<div class="detail-heading"><div><div class="eyebrow">ВЫПУСК <span class="mono">${job.id.slice(0,8).toUpperCase()}</span></div><h1>${esc(job.title)}</h1><div class="detail-meta">${badge(job.state)}<span>${date(job.created_at)}</span><a href="${esc(job.donor_url)}" target="_blank" rel="noreferrer">Открыть донора ${icon('external',14)}</a></div></div><div class="heading-actions"><button class="icon-button danger-text" id="delete-job" aria-label="Удалить ролик" title="Удалить ролик">${icon('trash')}</button>${actions}<button class="button" id="duplicate">${icon('copy')}Новый выпуск</button></div></div>`+
 (job.error?`<div class="notice danger">${icon('alert')}<div><strong>${esc(job.error.message)}</strong><p>${esc(job.error.hint)}</p></div></div>`:'')+
 (!job.compatible?'<div class="notice"><div><strong>Историческая версия производства</strong><p>Результаты доступны. Для новой сборки создайте выпуск по тому же донору.</p></div></div>':'')+
 (canUpload?`<div class="notice"><div><strong>Есть исходный файл донора?</strong><p>Если YouTube не отдаёт видео, загрузите оригинальный MP4 и продолжите этот заказ.</p><button class="button" id="upload-source">${icon('plus',16)}Загрузить исходник</button></div></div>`:'')+
 `<div class="detail-grid"><section class="production-column"><div class="panel"><div class="section-heading"><div><h2>Ход производства</h2><p>Результаты каждого шага сохраняются.${job.latency?` От запуска: ${Math.floor(job.latency.wall_seconds/60)} мин. Цель: до ${Math.ceil((Number(job.latency.target_seconds)||3600)/60)} мин.${job.latency.target_exceeded?' Время превышено.':''}`:''}</p></div><span class="large-count">${job.progress.done}<span>/${job.progress.total}</span></span></div><div class="overall-progress">${progress(job.progress)}</div><div class="pipeline">${groups.map((g,i)=>{const done=g.stages.every(s=>s.state==='succeeded'),live=g.stages.some(s=>['running','waiting_external','waiting_account'].includes(s.state)),failed=g.stages.some(s=>s.state==='failed');return `<details class="phase ${done?'done':''} ${live?'live':''} ${failed?'failed':''}" id="phase-${g.id}" ${live||failed?'open':''}><summary><span class="phase-marker">${done?icon('check',17):String(i+1).padStart(2,'0')}</span><span class="phase-title">${esc(g.title)}<small>${live?'Сейчас выполняется':failed?'Нужна правка':`${g.stages.filter(s=>s.state==='succeeded').length} из ${g.stages.length} шагов`}</small></span><span class="phase-chevron">${icon('chevron',17)}</span></summary><div class="steps">${g.stages.map(s=>`<div class="step"><span class="step-state ${s.state}">${s.state==='succeeded'?icon('check',14):s.state==='running'?'<span class="spinner small"></span>':icon('clock',14)}</span><div><strong>${esc(s.title)}</strong><small>${esc(states[s.state]||s.state)}${s.attempts>1?' · Попытка '+s.attempts:''}</small>${s.producer_protocol==='chat-producer-v1'&&s.key==='script'?'<small>Сценарий, монтаж и проверка сцен</small>':''}${s.key==='direction'&&job.frame_review?`<small class="frame-coverage">${job.frame_review.phase?.startsWith('geometry')?'Геометрия: ':'Просмотрено '}${num(job.frame_review.reviewed)} из ${num(job.frame_review.total)} ${job.frame_review.phase?.startsWith('geometry')?'примеров · точная карта '+num(job.frame_review.source_total)+' кадров':job.frame_review.scope==='selected_changes'?'отобранных кадров · сохранены все '+num(job.frame_review.source_total):'кадров'}${job.frame_review.phase==='focus'?' · спорные участки '+num(job.frame_review.focus_reviewed)+' из '+num(job.frame_review.focus_total):job.frame_review.phase==='synthesis'?' · составляется план':''}</small>`:''}${s.error?`<p>${esc(s.error.message)}</p>`:''}</div>${job.compatible&&!job.provider_blocked&&!active(job.state)&&job.state!=='cancelled'?`<button class="icon-button" data-rerun="${s.key}" aria-label="Повторить шаг: ${esc(s.title)}">${icon('retry',17)}</button>`:''}</div>`).join('')}</div></details>`;}).join('')}</div></div>`+
 `<details class="panel info-panel" id="brief"><summary>Задание на выпуск ${icon('chevron',18)}</summary><div class="info-content"><span class="field-label">ВАШ ПРИЗЫВ К ДЕЙСТВИЮ</span><p>${esc(job.own_cta)}</p><span class="field-label">ПОЖЕЛАНИЯ</span><p class="pre-wrap">${esc(job.notes||'Не указаны')}</p><span class="field-label">ВЕДУЩИЙ И ГОЛОС</span><p>${esc(job.presenter?.avatar_name||"—")} · ${esc(job.presenter?.voice_name||"—")}</p><p class="muted">HeyGen: ${esc(job.presenter?.avatar_id||"—")}<br>ElevenLabs: ${esc(job.presenter?.voice_id||"—")}</p><span class="field-label">ФОРМАТ</span><p>${esc(catalog.formats.find(f=>f.profile_id===job.profile_id)?.title||job.profile_id||'Формат выпуска')} · v${esc(job.profile_version)}${job.replay?' · Повтор принятого образца':''}</p></div></details>`+
 `<details class="panel info-panel" id="reviews"><summary>Замечания проверок <span class="count">${job.reviews.filter(r=>r.issues?.length).length}</span>${icon('chevron',18)}</summary><div class="info-content">${job.reviews.length?job.reviews.map(r=>`<div class="review"><strong>${esc(r.title)}</strong><span class="review-decision ${r.issues?.length?'issue':''}">${r.issues?.length?'Нужна правка':'Без замечаний'}</span>${r.issues?.length?`<ul>${r.issues.map(i=>`<li>${esc(typeof i==='string'?i:JSON.stringify(i))}</li>`).join('')}</ul>`:''}${r.limitations?.length?`<p class="muted">${r.limitations.map(esc).join(' ')}</p>`:''}</div>`).join(''):'<p class="muted">Результаты появятся после проверок.</p>'}</div></details>`+
 `<details class="panel info-panel" id="history"><summary>Журнал работы ${icon('chevron',18)}</summary><div class="info-content"><ol class="event-list">${job.events.filter(e=>['job_created','succeeded','attempt_failed','pause','resume','cancel','retry','revision_requested','executor_patch_authorized','provider_reviewed','repair_started','repair_applied','repair_attention','video_ready'].includes(e.type)).map(e=>`<li><time>${date(e.at)}</time><div><strong>${esc(({job_created:'Заказ создан',succeeded:e.stage+' — готово',attempt_failed:e.stage+' — попытка завершилась с замечанием',pause:'Заказ на паузе',resume:'Производство продолжено',cancel:'Заказ отменён',retry:'Повтор после ошибки',revision_requested:'Правка: '+e.stage,executor_patch_authorized:'Исполнитель обновлён, материалы сохранены',provider_reviewed:'Уточнена причина остановки HeyGen',repair_started:'Агент разбирает проблему',repair_applied:'Адресная правка применена',repair_attention:'Нужно решение по правке',video_ready:'Ролик готов'})[e.type])}</strong>${e.reason?`<p>${esc(e.reason)}</p>`:''}</div></li>`).join('')}</ol></div></details></section>`+
 `<aside class="result-column"><section class="panel result-panel"><div class="section-heading"><h2>Результат</h2>${newest?`<span class="version-tag">v${newest.number}</span>`:''}</div>${newest?`<div class="video-frame"><video controls preload="metadata" playsinline src="${newest.url}" id="result-video" aria-label="Готовый ролик"></video></div><div class="result-info"><div>${icon('check',16)}Проверенный MP4<span>${bytes(newest.bytes)}</span></div><a class="button primary full" id="download-video" href="${newest.download_url}">${icon('download')}Скачать видео</a></div>`:`<div class="video-placeholder"><div class="placeholder-frames">${icon('film',44)}</div><strong>Здесь появится ролик</strong><p>${job.state==='failed'?'Сначала исправьте замечания производства.':'После сборки и проверки готового файла.'}</p></div>`}${versions.length?`<div class="version-list"><label for="version-select">История версий</label><select id="version-select">${versions.map(v=>`<option value="${v.id}">Версия ${v.number} · ${date(v.created_at)}</option>`).join('')}</select><p class="muted">Предыдущие файлы сохраняются при правках.</p></div>`:''}</section>`+
 `<section class="panel spend-panel"><div class="section-heading"><h2>Расходы выпуска</h2><button class="icon-button" id="add-cost" aria-label="Добавить расход">${icon('plus',18)}</button></div><div class="subscription-summary"><h3>Подписка Codex</h3>${subscriptionUsage(job.costs.subscription)}</div><div class="spend-value">${Object.keys(job.costs.totals).length?Object.entries(job.costs.totals).map(([c,v])=>money(v,c)).join('<br>'):'—'}</div><p class="muted">${job.costs.unpriced_generations?`Стоимость ${job.costs.unpriced_generations} генераций ещё не внесена.`:job.costs.calls.length?'Подтверждённые списания.':'Платных запросов в этом заказе пока нет.'}</p><div class="cost-mini"><span>Запросы генерации</span><b>${job.costs.calls.length}</b></div></section>`+
 `${!['completed','ready_for_production','cancelled'].includes(job.state)?'<button class="text-button danger-text" id="cancel-job">Отменить заказ</button>':''}</aside></div>`;
 const resultColumn=main.querySelector('.result-column');main.querySelector('.detail-grid').prepend(resultColumn);
 if(newest&&job.state==='completed'){const panel=main.querySelector('.production-column > .panel'),fold=document.createElement('details');fold.id='production-details';fold.className='panel info-panel';fold.innerHTML=`<summary>Ход производства <span class="badge completed">Готово</span>${icon('chevron',18)}</summary>`;panel.before(fold);panel.classList.remove('panel');fold.append(panel);}
 const spend=main.querySelector('.spend-panel'),spendFold=document.createElement('details');spendFold.id='job-spend';spendFold.className='panel info-panel spend-panel';spendFold.innerHTML=`<summary>Расходы выпуска ${icon('chevron',18)}</summary>`;spend.before(spendFold);while(spend.firstChild)spendFold.append(spend.firstChild);spend.remove();
 main.querySelector('#delete-job').onclick=()=>deleteDialog(job);
 main.querySelector('#duplicate').onclick=()=>newDialog(job);
 main.querySelector('#upload-source')?.addEventListener('click',()=>uploadDialog(job));
 main.querySelectorAll('[data-action]').forEach(el=>el.onclick=()=>runAction(el.dataset.action,job));
 main.querySelector('#cancel-job')?.addEventListener('click',()=>cancelDialog(job));
 main.querySelectorAll('[data-rerun]').forEach(el=>el.onclick=()=>rerunDialog(job,el.dataset.rerun));
 main.querySelector('#version-select')?.addEventListener('change',e=>{const v=versions.find(v=>String(v.id)===e.target.value);main.querySelector('#result-video').src=v.url;main.querySelector('#download-video').href=v.download_url;main.querySelector('.result-panel .version-tag').textContent='v'+v.number;bindReview(job,v,refresh);});
 main.querySelector('#add-cost').onclick=()=>expenseDialog(job.id);
 if(newest){
  main.querySelector('#download-video').insertAdjacentHTML('beforebegin',`<button class="button full donor-compare-button" id="compare-donor">${icon('film',18)}Сравнить с донором</button>`);
  main.querySelector('#compare-donor').onclick=()=>compareDonor(job,versions.find(v=>String(v.id)===main.querySelector('#version-select').value)||newest);
 }
 const savedVersion=versions.find(v=>String(v.id)===oldVersion);
 if(oldPlayer&&savedVersion){main.querySelector('#result-video').replaceWith(oldPlayer);main.querySelector('#version-select').value=oldVersion;main.querySelector('#download-video').href=savedVersion.download_url;main.querySelector('.result-panel .version-tag').textContent='v'+savedVersion.number;if(wasPlaying)oldPlayer.play().catch(()=>{});}
 if(job.parent_job)main.querySelector('.back-link').insertAdjacentHTML('afterend',`<a class="back-link" href="#/jobs/${job.parent_job}">Исходная версия ${icon('back',16)}</a>`);
 await bindReview(job,savedVersion||newest,refresh);
}

function uploadDialog(job){
 const el=modal(`<form><div class="dialog-header"><div><div class="eyebrow">МАТЕРИАЛ ДОНОРА</div><h2 id="dialog-title">Загрузить исходник</h2></div>${closeButton}</div><p class="form-note">Выберите оригинальное видео для этого YouTube-донора: ${esc(job.video_id)}. До 1 ГБ и 15 минут, с исходным звуком. Ссылка и задание сохранятся.</p><label>Исходный MP4<input type="file" name="source" accept="video/mp4,.mp4" required></label><p class="form-note">После загрузки нажмите «${job.state==='paused'?'Продолжить':'Повторить'}» в заказе. Если связь прервётся, можно выбрать тот же файл снова — сохранённый исходник не дублируется.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button type="submit" class="button primary">Загрузить на сервер</button></div></form>`);
 el.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const file=el.querySelector('input').files[0],button=el.querySelector('[type=submit]'),error=el.querySelector('.form-error');
  if(!file||file.size>1024**3){error.textContent='Выберите MP4 размером до 1 ГБ.';return;}
  button.disabled=true;button.textContent='Передаём исходник…';error.textContent='';busy=true;
  try{await api('/jobs/'+job.id+'/source',{method:'PUT',headers:{'Content-Type':'video/mp4'},body:file});el.close();toast('Исходник сохранён. Можно продолжить заказ.');}
  catch(err){error.textContent=err.message;}
  finally{busy=false;button.disabled=false;button.textContent='Загрузить на сервер';await refresh(false);}
 };
}

async function runAction(action,job,more={}){
 if(busy)return;busy=true;
 try{await write('/jobs/'+job.id+'/actions',{request_key:newKey(),revision:job.revision,action,...more});toast(({pause:'Заказ поставлен на паузу',resume:'Производство продолжено',retry:'Повтор запущен',cancel:'Заказ отменён',rerun:'Правка поставлена в очередь'})[action]);document.querySelector('#modal').close();}
 catch(e){toast(e.message,true);if(pending()){document.querySelector('#modal').close();recoverDialog(pending());}}
 finally{busy=false;await refresh(false);}
}
function cancelDialog(job){const el=modal(`<div class="dialog-header"><h2 id="dialog-title">Отменить заказ?</h2>${closeButton}</div><p>Новые шаги не запустятся. Уже отправленная внешнему сервису генерация может завершиться и остаться платной. Материалы сохранятся.</p><div class="dialog-actions"><button class="button danger-button" id="confirm-cancel">Отменить заказ</button></div>`);el.querySelector('#confirm-cancel').onclick=()=>runAction('cancel',job);}
function rerunDialog(job,key){
 const stage=job.stages.find(s=>s.key===key),affected=new Set([key]);let changed=true;while(changed){changed=false;for(const s of job.stages)if(!affected.has(s.key)&&s.deps.some(d=>affected.has(d))){affected.add(s.key);changed=true;}}
 const el=modal(`<form><div class="dialog-header"><div><div class="eyebrow">ПРАВКА ВЫПУСКА</div><h2 id="dialog-title">${esc(stage.title)}</h2></div>${closeButton}</div><label>Что исправить<textarea name="reason" rows="4" required maxlength="3000" placeholder="Опишите конкретную правку…"></textarea></label><div class="notice"><div><strong>Будут повторены: ${affected.size} шагов</strong><p>${[...affected].map(k=>esc(job.stages.find(s=>s.key===k).title)).join(' → ')}</p></div></div>${affected.has('voice')||affected.has('avatar')?'<p class="form-note">Если изменятся входные материалы, может понадобиться новая платная генерация. Прежние файлы сохранятся.</p>':''}<div class="dialog-actions"><button type="submit" class="button primary">${icon('retry')}Запустить правку</button></div></form>`);
 el.querySelector('form').onsubmit=e=>{e.preventDefault();runAction('rerun',job,{stage:key,reason:new FormData(e.target).get('reason')});};
}

function renderCosts(data,limitsPanel){
 main.innerHTML=header('РЕСУРСЫ','Лимиты и расходы','Остаток подписки и затраты на каждый ролик.',`<button class="button primary" id="add-expense">${icon('plus')}Внести расход</button>`)+limitsPanel+
 `<section class="panel subscription-panel"><div class="section-heading"><div><h2>Подписка Codex · расход на ролик</h2><p>Доля каждого лимита подписки, использованная при создании ролика.</p></div></div>${data.subscription_jobs?.length?`<div class="table-scroll"><table class="subscription-jobs"><thead><tr><th scope="col">РОЛИК</th><th scope="col">РАСХОД ПОДПИСКИ</th></tr></thead><tbody>${data.subscription_jobs.map(item=>`<tr><td><a href="#/jobs/${esc(item.job_id)}"><strong>${esc(item.title||item.job_id.slice(0,8))}</strong></a></td><td>${subscriptionUsage(item.subscription)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="panel-note">Расход подписки будет показан здесь по каждому ролику.</p>'}</section>`+
 `<div class="metrics"><div class="metric"><span>Внесено по списаниям</span><strong class="money-value">${Object.keys(data.totals).length?Object.entries(data.totals).map(([c,v])=>money(v,c)).join('<br>'):'—'}</strong><small>Валюты учитываются раздельно</small></div><div class="metric"><span>Запросов генерации</span><strong>${num(data.calls.length)}</strong><small>Озвучка и аватар по всем заказам</small></div><div class="metric"><span>Без внесённой стоимости</span><strong>${num(data.unpriced_generations)}</strong><small>Ожидают подтверждённого списания</small></div></div>`+
 `<div class="notice">${icon('alert',18)}<div><strong>Стоимость не подменяется оценкой</strong><p>${esc(data.pricing_note)}</p></div></div><section class="panel"><div class="section-heading"><h2>Журнал расходов</h2><span class="muted">${data.entries.length} записей</span></div>${data.entries.length?`<div class="table-scroll"><table><thead><tr><th>ДАТА</th><th>СЕРВИС / ЗАКАЗ</th><th>ОСНОВАНИЕ</th><th>СУММА</th></tr></thead><tbody>${data.entries.map(e=>`<tr><td>${date(e.created_at)}</td><td>${esc(providerName(e.provider))}<small><a href="#/jobs/${e.job_id}">${e.job_id.slice(0,8)}</a></small></td><td>${esc(e.note)}</td><td class="nowrap">${money(e.amount,e.currency)}</td></tr>`).join('')}</tbody></table></div>`:empty('Расходы пока не внесены','Добавьте сумму из истории списаний ElevenLabs, HeyGen или другого сервиса.')}</section>`+
 `<section class="panel space-top"><div class="section-heading"><h2>Использование генераций</h2><span class="muted">По данным очереди</span></div>${data.calls.length?`<div class="table-scroll"><table><thead><tr><th>СОЗДАН</th><th>СЕРВИС</th><th>ЗАКАЗ</th><th>СОСТОЯНИЕ</th></tr></thead><tbody>${data.calls.map(c=>`<tr><td>${date(c.created_at)}</td><td>${esc(providerName(c.provider))}</td><td><a class="mono" href="#/jobs/${c.job_id}">${c.job_id.slice(0,8)}</a></td><td>${esc(({prepared:'Подготовлен',submitted:'Отправлен',uncertain:'Ожидание / сверка',succeeded:'Завершён',blocked:'Не запущен · нужен доступ'})[c.state]||c.state)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="panel-note">Платные запросы пока не отправлялись.</p>'}</section>`;
 main.querySelector('#add-expense').onclick=()=>expenseDialog();
}
async function expenseDialog(jobId){
 if(pending()){recoverDialog(pending());return;}
 let jobs;try{jobs=await api('/jobs?limit=100');if(jobId&&!jobs.items.some(j=>j.id===jobId))jobs.items.unshift(await api('/jobs/'+jobId));}catch(e){toast(e.message,true);return;}
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">Внести подтверждённый расход</h2>${closeButton}</div><label>Заказ<select name="job_id" required>${jobs.items.map(j=>`<option value="${j.id}" ${jobId===j.id?'selected':''}>${esc(j.title)} · ${j.id.slice(0,8)}</option>`).join('')}</select></label><label>Сервис<select name="provider">${['elevenlabs_bridge','heygen_avatar_iii','codex','other'].map(p=>`<option value="${p}">${esc(providerName(p))}</option>`).join('')}</select></label><div class="form-row"><label>Сумма<input name="amount" type="number" min="0.0001" max="99999999" step="0.0001" required inputmode="decimal" placeholder="0.00"></label><label>Валюта<select name="currency"><option>USD</option><option>RUB</option><option>EUR</option></select></label></div><label>Основание<input name="note" required maxlength="500" placeholder="Дата списания или номер операции"></label><p class="form-note">Укажите фактическое списание из сервиса. Запись добавляется в журнал.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button type="submit" class="button primary">Сохранить расход</button></div></form>`);
 const key=newKey();el.querySelector('form').onsubmit=async e=>{e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;try{await write('/costs',{request_key:key,...Object.fromEntries(new FormData(e.target))});el.close();toast('Расход сохранён');await refresh(false);}catch(err){el.querySelector('.form-error').textContent=err.message;btn.disabled=false;if(pending()){el.close();recoverDialog(pending());}}};
}

function renderSystem(data,limitsPanel){
 const allReady=data.services.every(s=>s.state==='ready');
 main.innerHTML=header('РАБОЧЕЕ ПРОСТРАНСТВО','Настройки','Подключения и формат ваших роликов.')+holdNotice(data.provider_holds)+limitsPanel+
 `<div class="system-grid"><section class="panel"><div class="section-heading"><h2>Состояние цеха</h2><span class="badge ${allReady?'completed':'failed'}"><span class="dot"></span>${allReady?'Готов к работе':'Требует внимания'}</span></div><div class="system-list">${data.services.map(s=>`<div><span>${esc(s.name)}</span><b class="${s.state==='ready'?'positive':'danger-text'}">${s.state==='ready'?'Работает':s.state==='unknown'?'Нет данных':'Недоступен'}</b></div>`).join('')}${data.accounts.map(a=>`<div><span>Codex · ${a.name==='primary'?'основной':'резервный'}</span><b class="${a.state==='ready'?'positive':'muted'}">${({ready:'Подключён',needs_auth:'Нужен вход',cooldown:'Ожидает лимит',disabled:'Отключён'})[a.state]||esc(a.state)}</b></div>`).join('')}</div><p class="panel-note">Проверено ${date(data.checked_at)}. Доступность сервисов генерации окончательно проверяется при выполнении заказа.</p></section><section class="panel capacity-panel"><div class="section-heading"><h2>Ресурсы производства</h2></div><div class="capacity"><strong>${data.limits.active_jobs}</strong><span>активных заказа</span></div><div class="system-list"><div><span>Параллельные роли</span><b>${data.limits.parallel_roles}</b></div><div><span>Сборка и обработка медиа</span><b>${data.limits.parallel_media}</b></div><div><span>Свободно на сервере</span><b>${bytes(data.disk.free)}</b></div></div><progress value="${data.disk.total-data.disk.free}" max="${data.disk.total}" aria-label="Использованное место"></progress></section></div>`+
 `<section class="panel format-panel"><div class="section-heading"><div><h2>Форматы производства</h2><p>Каждый заказ сохраняет версию своего формата.</p></div><span class="count">${catalog.formats.length}</span></div>${catalog.formats.map(f=>`<div class="format-card"><div class="format-art"><span>A</span><span>V</span><span>S</span></div><div class="format-copy"><div><h3>${esc(f.title)}</h3><span class="version-tag">v${esc(f.version)}</span></div><p>${esc(f.description)}</p><div class="format-facts"><span>Источник <b>YouTube</b></span><span>Ведущий <b>${esc(f.avatar)}</b></span><span>Голос <b>×${f.voice_speed.toFixed(1)}</b></span><span>Субтитры <b>1–2 слова</b></span></div></div><span class="badge completed"><span class="dot"></span>Активен</span></div>`).join('')}<div class="format-rule"><strong>Принятый монтаж</strong><p>50/50 — основная подача. Чистый аватар и B-roll используются для коротких смысловых акцентов. Сохраняются действия донора и естественный темп речи.</p></div></section>`;
}
await start();
