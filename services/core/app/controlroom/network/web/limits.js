// Weekly ChatGPT usage and production resources (owner 2026-10-11).
import {api} from '/assets/api.js';
import {esc,icon} from '/assets/ui.js';

let cached,checkedAt=0,inflight,timer,generation=0;
const number=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0?v:null;
const amount=v=>number(v)===null?'нет данных':v.toLocaleString('ru-RU',{maximumFractionDigits:1});
export function limitView(data){
 const limits=data?.limits||data||{},providers=data?.providers||{};
 const codex=limits.codex||{},derived=data?.derived;
 const percent=codex.ok===false?null:number(derived?derived.weekly_percent:data?.used_percent??codex.used_percent);
 const reset=Date.parse(codex.resets_at||'');
 const hours=derived?number(derived.reset_hours):Number.isFinite(reset)?Math.max(0,Math.ceil((reset-Date.now())/3600000)):number(data?.reset_hours);
 return {percent,hours,tone:percent===null?'unknown':percent>=85?'danger':percent>=70?'warn':'ok',providers,at:limits.at||data?.at};
}
export async function loadLimits(){
 if(cached&&Date.now()-checkedAt<30000)return cached;
 if(inflight)return inflight;
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
 inflight=api('/network/limits',{signal:controller.signal}).then(data=>{cached=data;checkedAt=Date.now();return data;}).finally(()=>{clearTimeout(timeout);inflight=null;});
 return inflight;
}
const resetText=hours=>hours===null?'Время сброса неизвестно':hours===0?'Ожидаем замер после сброса':`сброс через ${hours} ч`;
const percentText=percent=>percent===null?'нет замера':amount(percent)+' %';
export function limitsPanel(data){
 const v=limitView(data),p=v.providers,h=p.heygen||{},e=p.elevenlabs||{},w=p.voice_worker||{};
 const age=number(w.age_minutes),worker=w.ok===true?'жив':w.ok===false?(age===null?'не отвечает':`молчит ${Math.floor(age)} мин`):'нет данных';
 const credit=(provider)=>provider.ok===false?'нет данных':amount(provider.remaining);
 return `<section class="panel net-resource-panel" aria-labelledby="net-limits-heading"><h2 id="net-limits-heading">Ресурсы производства</h2>
 <div class="net-resources"><div class="net-week net-tone-${v.tone}"><span>Недельный лимит ChatGPT</span><strong>${esc(percentText(v.percent))}</strong>
 ${v.percent===null?'<p class="net-note">Замер пока недоступен</p>':`<progress max="100" value="${Math.min(v.percent,100)}" aria-label="Использовано недельного лимита ChatGPT: ${esc(percentText(v.percent))}"></progress>`}
 <small>${esc(resetText(v.hours))}</small></div>
 <dl class="net-providers"><div><dt>HeyGen</dt><dd>${esc(credit(h))}${h.ok!==false&&number(h.remaining)!==null?' кредитов':''}</dd></div>
 <div><dt>ElevenLabs</dt><dd>${esc(credit(e))}${e.ok!==false&&number(e.remaining)!==null?' символов':''}</dd></div>
 <div><dt>Воркер озвучки</dt><dd class="${w.ok===false?'net-tone-danger':''}">${esc(worker)}</dd></div></dl></div>
 ${v.at?`<p class="net-note">Последний замер: ${esc(new Date(v.at).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}))} МСК</p>`:''}</section>`;
}
export function stopLimitMonitor(){
 generation++;clearTimeout(timer);cached=undefined;checkedAt=0;
 const el=document.querySelector('#network-limit');
 if(el){el.className='network-limit net-tone-unknown';el.textContent='ChatGPT · —';el.title='Недельный лимит ChatGPT: нужен вход';el.setAttribute('aria-label',el.title);}
}
export function startLimitMonitor(isSignedIn,onUnauthorized){
 clearTimeout(timer);const current=++generation;
 const update=async()=>{
  if(current!==generation||!isSignedIn())return;
  if(!document.hidden){
   const el=document.querySelector('#network-limit');
   try{
    const data=await loadLimits();if(current!==generation||!isSignedIn())return;
    const v=limitView(data);
    if(el){el.className='network-limit net-tone-'+v.tone;el.innerHTML=icon('costs',14)+`<span>ChatGPT · ${esc(percentText(v.percent))}</span>`;el.title='Недельный лимит ChatGPT: '+percentText(v.percent)+' · '+resetText(v.hours);el.setAttribute('aria-label',el.title);}
   }catch(e){
    if(current!==generation||!isSignedIn())return;
    if(e.status===401){onUnauthorized();return;}
    if(el){el.className='network-limit net-tone-unknown';el.textContent='ChatGPT · —';el.title='Недельный лимит ChatGPT: данные недоступны';el.setAttribute('aria-label',el.title);}
   }
  }
  if(current===generation&&isSignedIn())timer=setTimeout(update,30000);
 };
 void update();
}
