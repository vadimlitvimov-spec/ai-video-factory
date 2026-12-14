// Account network dashboard, Moscow schedule (owner 2026-10-11); the start/stop switch (owner 2026-10-14).
import {api,post} from '/assets/api.js';
import {esc,header,empty,toast} from '/assets/ui.js';
import {loadLimits,limitsPanel} from './limits.js';

let timer;
async function loadOverview(){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
 try{return await api('/network/overview',{signal:controller.signal});}finally{clearTimeout(timeout);}
}
const list=value=>Array.isArray(value)?value:Array.isArray(value?.releases)?value.releases:[];
const time=(value,day=false)=>{
 const date=new Date(value);
 return value&&Number.isFinite(date.getTime())?date.toLocaleString('ru-RU',{timeZone:'Europe/Moscow',...(day?{day:'numeric',month:'short'}:{}),hour:'2-digit',minute:'2-digit'}):'—';
};
const safeLink=value=>{
 try{const url=new URL(value);return ['http:','https:'].includes(url.protocol)?esc(url.href):'';}catch{return '';}
};
const labels={planned:'Запланирован',starting:'Делается',producing:'Делается',produced:'Готов · подготовка к публикации',preparing:'Готов · подготовка к публикации',ready:'Готов',publishing:'Выкладывается',published:'Выложен ✓',failed:'Не выложен',publish_failed:'Не выложен',skipped:'Не выложен',held:'Ждёт доступа к площадке'};
const tone=state=>state==='published'?'ok':['failed','publish_failed','skipped'].includes(state)?'danger':state==='held'?'warn':'info';
function publication(p){
 const name=p.platform==='instagram'?'Instagram':p.platform==='youtube'?'YouTube':p.platform||'Публикация';
 const href=safeLink(p.permalink),state={pending:'запланирована',publishing:'выкладывается',published:'выложена ✓',failed:'не выложена',skipped:'пропущена'}[p.state]||'состояние неизвестно';
 return `<li class="net-tone-${tone(p.state)}">${href?`<a href="${href}" target="_blank" rel="noopener noreferrer">${esc(name)} ↗</a>`:esc(name)} · ${esc(state)}${p.error?' — '+esc(p.error):''}</li>`;
}
function release(r,accounts){
 const account=accounts.find(a=>a.id===(r.account||r.account_id));
 const name=account?.nick?'@'+account.nick:account?.title||r.account||r.account_id||'Без аккаунта';
 const donor=typeof r.donor==='object'&&r.donor?r.donor:{};
 const href=safeLink(r.donor_url||donor.url);
 const reason=r.error||r.reason;
 return `<li class="net-release"><time>${esc(time(r.slot_at||r.slot_at_msk))}</time><div class="net-release-body"><div class="net-row"><strong>${r.kind==='carousel'?'Карусель':'Ролик'}</strong><span class="net-state net-tone-${tone(r.state)}">${esc(labels[r.state]||'Состояние неизвестно')}${['failed','publish_failed','skipped'].includes(r.state)&&!reason?' — причина не указана':''}</span></div>
 <p class="net-note">${esc(name)}${r.topic?' · '+esc(r.topic):''}</p>
 ${reason?`<p class="net-reason net-tone-${tone(r.state)}">${esc(reason)}</p>`:''}
 ${href?`<a class="net-donor" href="${href}" target="_blank" rel="noopener noreferrer">Донор ↗</a>`:r.donor_id?`<span class="net-note">Донор: ${esc(r.donor_id)}</span>`:''}
 ${list(r.publications).length?`<ul class="net-publications">${r.publications.map(publication).join('')}</ul>`:''}</div></li>`;
}
function platform(name,p){
 const connected=typeof p==='boolean'?p:p?.connected??p?.enabled??false;
 const access=connected&&p?.ok!==false&&p?.access?.ok!==false;
 return `<li><span>${name}</span><span class="net-tone-${access?'ok':'warn'}">${access?'Подключена':'Нет доступа'}</span></li>`;
}
function accountCard(a){
 const status={pilot:'Пилот',live:'Боевой',paused:'На паузе'}[a.status]||'Статус неизвестен';
 return `<article class="panel net-account"><div class="net-row"><h3>${esc(a.nick?'@'+a.nick:a.title||a.id)}</h3><span class="badge">${esc(status)}</span></div>
 ${a.title&&a.nick?`<p class="net-note">${esc(a.title)}</p>`:''}
 <ul class="net-platforms">${platform('Instagram',a.platforms?.instagram)}${platform('YouTube',a.platforms?.youtube)}</ul>
 <p class="net-note">Карусель · ${esc(a.schedule?.carousel||'12:00')} / ролик · ${esc(a.schedule?.video||'18:00')} МСК</p></article>`;
}
function dayPanel(title,items,accounts){
 const sorted=[...items].sort((a,b)=>String(a.slot_at||a.slot_at_msk||'').localeCompare(String(b.slot_at||b.slot_at_msk||'')));
 return `<section class="panel net-day"><h2>${title}</h2>${sorted.length?`<ol class="net-feed">${sorted.map(r=>release(r,accounts)).join('')}</ol>`:'<p class="net-note">Выпусков пока нет.</p>'}</section>`;
}
function systemPanel(system){
 if(!system||typeof system.running!=='boolean')return '';
 const on=system.running,since=system.changed_at?` · с ${esc(time(system.changed_at,true))} МСК`:'';
 return `<section class="panel net-system ${on?'net-system-on':'net-system-off'}"><div class="net-system-state"><span class="net-system-dot" aria-hidden="true"></span><div><h2>${on?'Система запущена':'Система остановлена'}</h2>
 <p class="net-note">${on?'Сеть сама подбирает доноров, делает карусели и ролики и выкладывает их по расписанию.':'Новые заказы, выкладка, подбор доноров и автоответ стоят. Заказы, которые уже идут, доделаются. Бот, лимиты и статистика работают.'}${since}</p></div></div>
 <button class="button ${on?'':'primary'}" type="button" data-net-switch="${on?'stop':'start'}">${on?'Остановить':'Запустить'}</button></section>`;
}
function overviewPanel(data){
 const accounts=list(data.accounts),summary=data.counts||data.summary||data.stats_7d||data.seven_days||{};
 // overview.today/yesterday are dates; the release lists live under releases.
 const today=list(data.releases?.today??data.today),yesterday=list(data.releases?.yesterday??data.yesterday);
 const count=v=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('ru-RU'):'—';
 const events=list(data.events).slice(0,30);
 return systemPanel(data.system)+`<section aria-labelledby="net-accounts-heading"><div class="net-section-heading"><h2 id="net-accounts-heading">Аккаунты</h2><p class="net-note">За 7 дней: вышло ${esc(count(summary.published))} · не вышло ${esc(count(summary.not_published??summary.failed))} · в работе ${esc(count(summary.pending))}</p></div>
 ${accounts.length?`<div class="net-accounts">${accounts.map(accountCard).join('')}</div>`:empty('Аккаунтов пока нет','Карточки появятся после настройки сети.')}</section>
 <div class="net-days">${dayPanel('Сегодня',today,accounts)}${dayPanel('Вчера',yesterday,accounts)}</div>
 <section class="panel net-events"><h2>Последние события</h2>${events.length?`<ol>${events.map(e=>`<li class="net-event net-tone-${['info','warn','error'].includes(e.level)?e.level:'info'}"><span class="net-event-level">${esc({info:'Событие',warn:'Внимание',error:'Ошибка'}[e.level]||'Событие')}</span><time>${esc(time(e.at||e.created_at,true))} МСК</time><p>${esc(e.message)}${e.account?' · '+esc(e.account):''}</p></li>`).join('')}</ol>`:'<p class="net-note">Событий пока нет.</p>'}</section>`;
}
export async function renderNetwork(main,stillCurrent=()=>true){
 clearTimeout(timer);
 if(!document.querySelector('#network-style')){
  const link=document.createElement('link');link.id='network-style';link.rel='stylesheet';link.href='/network-assets/network.css';document.head.append(link);
 }
 const results=await Promise.allSettled([loadOverview(),loadLimits()]);
 if(!stillCurrent())return;
 const unauthorized=results.find(r=>r.status==='rejected'&&r.reason.status===401);
 if(unauthorized)throw unauthorized.reason;
 main.innerHTML=header('КОНВЕЙЕР · ВРЕМЯ ПО МОСКВЕ','Сеть аккаунтов','Карусели и ролики · обновление каждые 30 секунд')+
 '<div class="network-page"><p class="net-note" data-net-refresh role="status"></p><div data-net-limits></div><div data-net-overview></div></div>';
 const root=main.querySelector('.network-page');
 let signatures={};
 const draw=values=>{
  const errors=[];
  values.forEach((r,i)=>{
   const key=i?'limits':'overview',el=root.querySelector('[data-net-'+key+']');
   if(r.status==='fulfilled'){
    const html=i?limitsPanel(r.value):overviewPanel(r.value);
    if(signatures[key]!==html){el.innerHTML=html;signatures[key]=html;}
   }else{
    errors.push(i?'Ресурсы недоступны.':'Данные сети недоступны.');
    if(!signatures[key])el.innerHTML='<section class="panel"><p class="net-note">Ожидаем данные. Повторим через 30 секунд.</p></section>';
   }
  });
  root.querySelector('[data-net-refresh]').textContent=errors.length?errors.join(' ')+(Object.keys(signatures).length?' Показаны последние полученные данные.':'')+' Повторим через 30 секунд.':'Обновлено '+time(new Date().toISOString())+' МСК';
 };
 draw(results);
 root.addEventListener('click',async event=>{
  const button=event.target.closest('[data-net-switch]');
  if(!button||button.disabled)return;
  const start=button.dataset.netSwitch==='start';
  if(!confirm(start?'Запустить сеть? Она продолжит делать и выкладывать выпуски по расписанию.':
   'Остановить сеть? Новые заказы и выкладка остановятся, текущие заказы доделаются.'))return;
  button.disabled=true;
  try{
   await post('/network/system',{running:start});
   toast(start?'Система запущена':'Система остановлена');
   const values=await Promise.allSettled([loadOverview(),loadLimits()]);
   if(stillCurrent()&&root.isConnected)draw(values);
  }catch(e){toast(e.message||'Не удалось переключить',true);button.disabled=false;}
 });
 const poll=()=>{
  timer=setTimeout(async()=>{
   if(!stillCurrent()||!root.isConnected)return;
   if(!document.hidden){
    const values=await Promise.allSettled([loadOverview(),loadLimits()]);
    if(!stillCurrent()||!root.isConnected)return;
    const auth=values.find(r=>r.status==='rejected'&&r.reason.status===401);
    if(auth){window.dispatchEvent(new Event('ceh:network-unauthorized'));return;}
    draw(values);
   }
   poll();
  },30000);
 };
 poll();
}
