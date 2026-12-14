import {api} from './api.js';
import {esc} from './ui.js';

const valid=/^[A-Za-z0-9_-]{1,128}$/;
export function presenterFields(){
 return `<fieldset class="presenter-fields"><legend>Ведущий и голос</legend><div class="presenter-heading"><span>HeyGen + ElevenLabs</span><a href="https://app.heygen.com/avatars" target="_blank" rel="noopener noreferrer">Создать в HeyGen ↗</a></div><label>Аватар<select data-avatar-list aria-label="Аватар HeyGen"></select></label><details class="presenter-id"><summary>Указать ID образа вручную</summary><label>ID образа HeyGen<input name="avatar_id" required maxlength="128" pattern="[A-Za-z0-9_\\-]+" autocomplete="off" spellcheck="false"><small>Нужен ID готового образа (look), а не группы аватаров.</small></label></details><label>Голос ElevenLabs<select data-voice-list aria-label="Голоса ElevenLabs"></select></label><details class="presenter-id" data-voice-manual><summary>Вставить свой ID голоса</summary><label>ID голоса<input name="voice_id" required maxlength="128" pattern="[A-Za-z0-9_\\-]+" autocomplete="off" spellcheck="false"><small>Голос должен быть доступен в подключённом аккаунте ElevenLabs.</small></label></details><div class="presenter-footer"><button class="text-button" type="button" data-presenter-refresh>Обновить списки</button><span data-presenter-status role="status">Загружаем списки…</span></div></fieldset>`;
}

export function presenterValue(form){
 const avatar_id=form.elements.avatar_id.value.trim(),voice_id=form.elements.voice_id.value.trim();
 if(!valid.test(avatar_id)||!valid.test(voice_id))throw Error('Укажите корректные ID аватара и голоса.');
 return {avatar_id,voice_id};
}

export function bindPresenter(form,initial){
 const box=form.querySelector('.presenter-fields'),av=box.querySelector('[data-avatar-list]'),vs=box.querySelector('[data-voice-list]'),ai=form.elements.avatar_id,vi=form.elements.voice_id,status=box.querySelector('[data-presenter-status]'),refresh=box.querySelector('[data-presenter-refresh]');
 let avatars=[],voices=[],names={...initial},generation=0;
 const render=()=>{
  const options=(items,id,label)=>{const all=items.some(x=>x.id===id)?items:[{id,name:label||id,status:'selected'},...items];return all.filter(x=>x.id).map(x=>`<option value="${esc(x.id)}" ${x.id===id?'selected':''} ${x.status==='unavailable'?'disabled':''}>${esc(x.name)}${x.status==='unavailable'?' · недоступен для Avatar III':''}</option>`).join('');};
  av.innerHTML=options(avatars,ai.value,ai.value===names.avatar_id?names.avatar_name:ai.value);
  vs.innerHTML='<option value="">Вставить ID вручную</option>'+options(voices,vi.value,vi.value===names.voice_id?names.voice_name:vi.value);
  av.value=ai.value;vs.value=vi.value;
 };
 const set=value=>{names={...value};ai.value=value.avatar_id||'';vi.value=value.voice_id||'';render();};
 set(initial);
 av.onchange=()=>{ai.value=av.value;form.dispatchEvent(new Event('input'));};
 vs.onchange=()=>{if(vs.value)vi.value=vs.value;else{vi.value='';box.querySelector('[data-voice-manual]').open=true;vi.focus();}form.dispatchEvent(new Event('input'));};
 ai.addEventListener('change',render);vi.addEventListener('change',render);
 const load=async(force=false)=>{
  const token=++generation;refresh.disabled=true;status.textContent='Загружаем списки…';
  const results=await Promise.allSettled([api('/presenters/avatars'+(force?'?refresh=true':'')),api('/presenters/voices')]);
  if(!form.isConnected||token!==generation)return;
  const [a,v]=results.map(r=>r.status==='fulfilled'?r.value:{status:'unavailable',items:[]});
  avatars=a.items||[];voices=v.items||[];render();refresh.disabled=false;
  const notes=[];
  if(a.status!=='ok')notes.push(a.message||'Каталог HeyGen временно недоступен.');
  if(v.status!=='ok')notes.push(v.message||'Каталог голосов временно недоступен; можно указать ID.');
  status.textContent=notes.join(' ')||`${avatars.filter(x=>x.status==='available').length} аватара · ${voices.length} голосов`;
 };
 refresh.onclick=()=>load(true);load();
 return {set};
}
