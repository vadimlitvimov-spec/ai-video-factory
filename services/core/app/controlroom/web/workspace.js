import {presenterFields,bindPresenter,presenterValue} from './presenters.js';
import {api,write,newKey,pending} from './api.js';
import {esc,icon,date,bytes,badge,toast,header,modal,closeButton,empty} from './ui.js';

const stamp=s=>`${Math.floor(s/60).toString().padStart(2,'0')}:${(s%60).toFixed(2).padStart(5,'0')}`;
const kinds={captions:'Титры',visual:'Вставка и компоновка',speech:'Речь и сценарий'};
const recover=()=>{if(pending())window.dispatchEvent(new Event('ceh:recover'));};
let reviewToken=0;
const audioDB=()=>new Promise((resolve,reject)=>{const r=indexedDB.open('ceh.feedback',1);r.onupgradeneeded=()=>r.result.createObjectStore('drafts');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);});
async function audioDraft(action,value){const db=await audioDB();try{return await new Promise((resolve,reject)=>{const tx=db.transaction('drafts',action==='get'?'readonly':'readwrite'),store=tx.objectStore('drafts');const r=action==='get'?store.get('pending'):action==='put'?store.put(value,'pending'):store.delete('pending');tx.oncomplete=()=>resolve(r.result);tx.onerror=()=>reject(tx.error);});}finally{db.close();}}

async function sendAudioDraft(){
 const d=await audioDraft('get');if(!d)return;
 const note=await write(`/jobs/${d.job}/notes`,d.body);
 await api(`/notes/${note.id}/audio`,{method:'PUT',headers:{'Content-Type':d.blob.type||'application/octet-stream'},body:d.blob});
 await audioDraft('delete');toast('Запись сохранена. Распознавание идёт на сервере.');
}

export async function bindReview(job,version,refresh){
 const token=++reviewToken,host=document.querySelector('.result-column');if(!host)return;
 document.querySelector('#feedback-panel')?.remove();
 if(!version)return;
 host.insertAdjacentHTML('beforeend','<section class="panel feedback-panel" id="feedback-panel"><p class="panel-note">Загружаем сцены и замечания…</p></section>');
 const panel=document.querySelector('#feedback-panel');
 try{
  const data=await api(`/jobs/${job.id}/versions/${version.id}/review`);
  if(token!==reviewToken||!panel.isConnected)return;
  panel.innerHTML=`<div class="section-heading"><div><h2>Правки к версии ${version.number}</h2><p>Пауза → замечание → новая версия</p></div></div><div class="review-tools"><button class="button primary" id="add-note">${icon('plus',17)}Замечание на таймкоде</button><button class="button" id="compare">Сравнить версии</button></div><div class="scene-strip" aria-label="Сцены ролика">${data.shots.map((s,i)=>`<button class="scene-pill mode-${s.mode}" data-seek="${s.start}" title="${esc(s.id)} · ${stamp(s.start)}–${stamp(s.end)}">${i+1}<span>${({A:'Аватар',V:'B-roll',S:'50/50'})[s.mode]}</span></button>`).join('')}</div><div class="note-list">${data.notes.length?data.notes.map(n=>`<article class="feedback-note"><div class="note-meta"><button class="text-button mono" data-seek="${n.at_seconds}">${stamp(n.at_seconds)}</button><span>${esc(kinds[n.kind])} · ${esc(n.scene_id)}</span><span>${({open:'Открыто',in_progress:'Правка запущена',resolved:'Закрыто'})[n.state]}</span></div><p class="pre-wrap">${esc(n.body)}</p>${n.has_audio?`<audio controls preload="none" src="${n.audio_url}" aria-label="Голосовое замечание"></audio>`:''}${n.transcription_state?`<p class="transcription ${n.transcription_state==='failed'?'danger-text':''}">${n.transcription_state==='completed'?esc(n.transcript):({pending:'Запись ожидает распознавания…',running:'Распознаём запись на сервере…',failed:'Не удалось распознать. Запись сохранена — укажите замечание текстом.',edited:'Текст уточнён оператором; исходная запись сохранена.'})[n.transcription_state]||''}</p>`:''}<div class="note-actions">${n.child_job_id?`<a class="button" href="#/jobs/${n.child_job_id}">Открыть правку ${badge(n.child_state)}</a>`:n.state==='open'?`<button class="button" data-note-run="${n.id}" ${['pending','running'].includes(n.transcription_state)?'disabled':''}>Исправить</button><button class="text-button" data-note-edit="${n.id}">Изменить текст</button>`:''}<button class="text-button" data-note-state="${n.id}">${n.state==='resolved'?'Открыть снова':'Закрыть замечание'}</button></div></article>`).join(''):'<p class="panel-note">Замечаний к этой версии пока нет.</p>'}</div>`;
  panel.insertAdjacentHTML('beforeend',`<details class="source-downloads"><summary>Исходные материалы</summary><div class="note-actions">${[['source','Донор'],['voice','Озвучка'],['avatar','Аватар']].map(([k,t])=>`<a class="button" href="/api/jobs/${job.id}/versions/${version.id}/materials/${k}">${t}</a>`).join('')}</div></details>`);
  panel.querySelectorAll('[data-seek]').forEach(b=>b.onclick=()=>{const v=document.querySelector('#result-video');v.pause();v.currentTime=Number(b.dataset.seek);v.scrollIntoView({block:'center',behavior:'smooth'});});
  panel.querySelector('#add-note').onclick=()=>noteDialog(job,version,data,refresh);
  panel.querySelector('#compare').onclick=()=>compareDialog(job,version);
  panel.querySelectorAll('[data-note-run]').forEach(b=>b.onclick=()=>runNote(data.notes.find(n=>n.id===b.dataset.noteRun),refresh));
  panel.querySelectorAll('[data-note-edit]').forEach(b=>b.onclick=()=>editNote(data.notes.find(n=>n.id===b.dataset.noteEdit),refresh));
  panel.querySelectorAll('[data-note-state]').forEach(b=>b.onclick=async()=>{b.disabled=true;const n=data.notes.find(n=>n.id===b.dataset.noteState);try{await write(`/notes/${n.id}/actions`,{request_key:newKey(),revision:n.revision,action:n.state==='resolved'?'reopen':'resolve'});await refresh(false);}catch(e){toast(e.message,true);b.disabled=false;recover();}});
  const draft=await audioDraft('get');if(draft&&panel.isConnected){panel.insertAdjacentHTML('afterbegin','<div class="notice"><div><strong>Есть неотправленная аудиозапись</strong><p>Она сохранена в этом браузере.</p><button class="button" id="retry-audio">Передать запись</button></div></div>');panel.querySelector('#retry-audio').onclick=async e=>{e.target.disabled=true;try{await sendAudioDraft();await refresh(false);}catch(err){toast(err.message,true);e.target.disabled=false;}};}
 }catch(e){if(panel.isConnected)panel.innerHTML=`<div class="section-heading"><h2>Замечания</h2></div><p class="panel-note">${esc(e.message)}</p>`;}
}

function noteDialog(job,version,data,refresh){
 if(pending()){toast('Сначала восстановите ответ предыдущего действия.',true);return;}
 const video=document.querySelector('#result-video');video.pause();
 const at=Math.min(Math.max(0,video.currentTime),data.duration-1/30),scene=data.shots.find(s=>s.start<=at&&at<s.end);
 const draftKey=`ceh.note.${job.id}.${version.id}`,draft=localStorage.getItem(draftKey)||'';
 const el=modal(`<form><div class="dialog-header"><div><div class="eyebrow">ВЕРСИЯ ${version.number} · ${stamp(at)}</div><h2 id="dialog-title">Что исправить?</h2></div>${closeButton}</div><p class="form-note">Сцена ${esc(scene.id)} · ${stamp(scene.start)}–${stamp(scene.end)}. Замечание сохранится вместе с этой версией.</p><label>Область правки<select name="kind">${Object.entries(kinds).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label><label>Замечание<textarea name="body" rows="4" maxlength="3000" placeholder="Например: немного уменьшить титр в этой сцене">${esc(draft)}</textarea></label><div class="record-row"><button class="button" type="button" id="record-note">Записать голосом</button><span id="record-status" role="status">До 2 минут</span></div><audio controls id="record-preview" hidden></audio><p class="form-note" id="note-scope">Титры и оформление используют сохранённые голос и аватар.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button class="button primary" type="submit">Сохранить замечание</button></div></form>`);
 const form=el.querySelector('form'),error=el.querySelector('.form-error');let blob,recorder,stream,timer,url,key=newKey();
 form.querySelector('textarea').oninput=e=>localStorage.setItem(draftKey,e.target.value);
 form.querySelector('select').onchange=e=>{el.querySelector('#note-scope').textContent=e.target.value==='speech'?'Правка речи создаёт новый выпуск с проверкой сценария и новыми платными голосом и аватаром.':'Доступны размер, положение и опечатки титров, приближение внутри подготовленной вставки и смена компоновки. Голос и аватар сохраняются.';};
 el.querySelector('#record-note').onclick=async e=>{
  if(recorder?.state==='recording'){recorder.stop();return;}
  error.textContent='';
  try{
   if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw new Error('Запись в этом браузере недоступна. Используйте текстовое замечание.');
   if(await audioDraft('get'))throw new Error('Сначала передайте ранее сохранённую запись.');
   stream=await navigator.mediaDevices.getUserMedia({audio:true});if(!el.open){stream.getTracks().forEach(t=>t.stop());return;}
   const chunks=[];recorder=new MediaRecorder(stream);recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
   recorder.onstop=()=>{clearTimeout(timer);stream.getTracks().forEach(t=>t.stop());blob=new Blob(chunks,{type:recorder.mimeType});if(url)URL.revokeObjectURL(url);url=URL.createObjectURL(blob);const p=el.querySelector('#record-preview');p.src=url;p.hidden=false;el.querySelector('#record-note').textContent='Записать заново';el.querySelector('#record-status').textContent='Запись готова';form.querySelector('[type=submit]').disabled=false;};
   recorder.start();e.target.textContent='Остановить запись';el.querySelector('#record-status').textContent='Идёт запись…';form.querySelector('[type=submit]').disabled=true;timer=setTimeout(()=>{if(recorder.state==='recording')recorder.stop();},119000);
  }catch(err){error.textContent=err.message;}
 };
 el.addEventListener('close',()=>{clearTimeout(timer);if(recorder?.state==='recording')recorder.stop();stream?.getTracks().forEach(t=>t.stop());if(url)URL.revokeObjectURL(url);},{once:true});
 form.onsubmit=async e=>{
  e.preventDefault();const text=form.elements.body.value.trim();if(!text&&!blob){error.textContent='Напишите замечание или запишите голос.';return;}
  const button=form.querySelector('[type=submit]');button.disabled=true;
  const body={request_key:key,version_id:version.id,video_sha256:data.video_sha256,at_seconds:at,kind:form.elements.kind.value,body:text||'Голосовое замечание'};
  try{if(blob){await audioDraft('put',{job:job.id,body,blob});await sendAudioDraft();}else await write(`/jobs/${job.id}/notes`,body);localStorage.removeItem(draftKey);el.close();toast('Замечание сохранено');await refresh(false);}
  catch(err){error.textContent=err.message;button.disabled=false;if(pending())recover();else if(blob&&await audioDraft('get')){el.close();toast(err.message,true);await refresh(false);}else key=newKey();}
 };
}

function runNote(n,refresh){
 if(pending()){toast('Сначала восстановите предыдущее действие.',true);return;}
 const speech=n.kind==='speech';
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">${speech?'Пересобрать речь':'Исправить сцену'}</h2>${closeButton}</div><p class="pre-wrap">${esc(n.body)}</p>${n.transcript?`<p class="pre-wrap">${esc(n.transcript)}</p>`:''}<div class="notice"><div><strong>${speech?'Будут созданы новые голос и аватар':'Используем сохранённые голос и аватар'}</strong><p>${speech?'Новый выпуск пройдёт сценарий, проверку материалов, озвучку и монтаж. Возможны списания подключённых сервисов.':'План правки → сборка → рендер → проверка MP4 и четыре проверки качества. Исходная версия сохранится.'}</p></div></div><p class="form-note">Новая версия появится отдельным связанным заказом. Если правку нельзя применить, цех сохранит понятную причину остановки.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button class="button primary" type="submit">${speech?'Запустить выпуск с новой речью':'Запустить правку'}</button></div></form>`);
 const key=newKey();el.querySelector('form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('button[type=submit]');b.disabled=true;try{const r=await write(`/notes/${n.id}/actions`,{request_key:key,revision:n.revision,action:'revise'});el.close();location.hash='#/jobs/'+r.job_id;}catch(err){el.querySelector('.form-error').textContent=err.message;b.disabled=false;recover();}};
}

function editNote(n,refresh){
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">Уточнить замечание</h2>${closeButton}</div><label>Точный текст<textarea name="body" rows="6" maxlength="3000" required>${esc(n.transcript?[n.body==='Голосовое замечание'?'':n.body,n.transcript].filter(Boolean).join('\n'):n.body)}</textarea></label><p class="form-note">Запись сохранится; в правку пойдёт этот уточнённый текст.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button class="button primary" type="submit">Сохранить</button></div></form>`);
 const key=newKey();el.querySelector('form').onsubmit=async e=>{e.preventDefault();try{await write(`/notes/${n.id}/actions`,{request_key:key,revision:n.revision,action:'edit',body:e.target.elements.body.value});el.close();await refresh(false);}catch(err){el.querySelector('.form-error').textContent=err.message;recover();}};
}

export function compareDonor(job,version){
 const original=document.querySelector('#result-video');original?.pause();
 const source=`/api/jobs/${job.id}/versions/${version.id}/materials/source?download=false`;
 const el=modal(`<div class="dialog-header"><div><div class="eyebrow">СРАВНЕНИЕ</div><h2 id="dialog-title">Результат и донор</h2></div>${closeButton}</div><div class="compare-grid donor-compare-grid"><div><h3>Готовый ролик <span class="version-tag">v${version.number}</span></h3><video controls playsinline preload="metadata" id="donor-result" aria-label="Готовый ролик для сравнения" src="${esc(version.url)}"></video></div><div><h3>Донор</h3><video playsinline muted preload="metadata" id="donor-source" aria-label="Исходный донор для сравнения" src="${source}"></video></div></div><div class="donor-scrubber"><label for="donor-seek">Общая перемотка</label><output id="donor-time">00:00.00</output><input type="range" id="donor-seek" aria-label="Общая перемотка результата и донора" min="0" max="1" step="0.0333333333" value="0" disabled></div><div class="donor-compare-tools"><button class="button primary" id="donor-play" disabled>${icon('play',17)}Запустить оба</button><button class="button" id="donor-pause">${icon('pause',17)}Пауза</button><button class="button" id="donor-reset">${icon('retry',17)}С начала</button><label>Звук<select id="donor-sound"><option value="result">Готовый ролик</option><option value="source">Донор</option><option value="none">Без звука</option></select></label></div><p class="form-note" id="donor-status" role="status">Загружаем видео…</p><p class="form-note">Двигайте общий ползунок или перематывайте готовый ролик: донор покажет соответствующий момент. В сценах с аватаром совпадение примерное — по монтажному плану.</p><a class="text-button" href="${esc(job.donor_url)}" target="_blank" rel="noreferrer">Открыть донора на YouTube ${icon('external',14)}</a>`);
 el.classList.add('compare-dialog','donor-compare-dialog');
 const a=el.querySelector('#donor-result'),b=el.querySelector('#donor-source'),videos=[a,b],play=el.querySelector('#donor-play'),status=el.querySelector('#donor-status'),sound=el.querySelector('#donor-sound'),slider=el.querySelector('#donor-seek'),clock=el.querySelector('#donor-time');
 let data=null,raf=0,sourcePlay=null,loadFailed=false,closed=false;
 const pause=()=>{cancelAnimationFrame(raf);videos.forEach(v=>v.pause());};
 const ready=()=>{
  if(closed||!el.open||loadFailed||videos.some(v=>v.error))return;
  play.disabled=slider.disabled=!data||!videos.every(v=>v.readyState>=2);
  if(!play.disabled)status.textContent=data.alignment==='duration'?'Для этой версии часть моментов сопоставляется примерно, по длительности.':'Перемотка связана по сценам. Можно сравнивать.';
 };
 const position=()=>{
  const frame=Math.min(data.source_times.length-1,Math.max(0,Math.floor(a.currentTime*data.fps+1e-6))),shot=data.shots.find(s=>s.first<=frame&&frame<s.end);
  const target=data.source_times[frame]??a.currentTime/a.duration*b.duration;
  return {target:Math.max(0,Math.min(b.duration-.001,target)),rate:shot?.rate??b.duration/a.duration};
 };
 const sync=(force=false)=>{
  if(!data||!Number.isFinite(a.duration)||!Number.isFinite(b.duration)||closed||!el.open)return;
  const {target,rate}=position();
  slider.value=String(a.currentTime);clock.textContent=`Ролик ${stamp(a.currentTime)} / ${stamp(a.duration)} · Донор ${stamp(target)}`;
  slider.setAttribute('aria-valuetext',`Ролик ${stamp(a.currentTime)}, донор ${stamp(target)}`);
  if(force||a.paused||a.seeking||a.readyState<3||rate<=0)b.pause();
  if(Math.abs(b.currentTime-target)>(force||a.paused||rate<=0?0.002:0.12))b.currentTime=target;
  if(!force&&!a.paused&&!a.seeking&&a.readyState>=3&&rate>0){
   b.playbackRate=Math.max(.25,Math.min(4,rate*a.playbackRate));
   if(b.paused&&!sourcePlay)sourcePlay=b.play().catch(e=>{if(!closed&&el.open&&e.name!=='AbortError'){pause();status.textContent='Не удалось запустить донора. Повторите запуск.';}}).finally(()=>{sourcePlay=null;});
  }
 };
 const tick=()=>{sync();if(!closed&&el.open&&!a.paused)raf=requestAnimationFrame(tick);};
 a.addEventListener('loadedmetadata',()=>{
  slider.max=String(a.duration);slider.step=String(1/30);
  if(original&&original.currentTime<a.duration)a.currentTime=original.currentTime;
  sync(true);
 },{once:true});
 b.addEventListener('loadedmetadata',()=>sync(true));
 a.addEventListener('seeking',()=>sync(true));
 a.addEventListener('seeked',()=>sync(true));
 a.addEventListener('timeupdate',()=>{if(a.paused)sync(true);});
 a.addEventListener('play',()=>{
  if(!data||loadFailed||videos.some(v=>v.error)){pause();return;}
  cancelAnimationFrame(raf);status.textContent='Синхронное сравнение по сценам.';tick();
 });
 a.addEventListener('pause',()=>{cancelAnimationFrame(raf);b.pause();sync(true);});
 a.addEventListener('waiting',()=>b.pause());
 videos.forEach((v,i)=>{
  v.addEventListener('loadeddata',ready);v.addEventListener('canplay',ready);
  v.addEventListener('error',()=>{if(closed||!el.open)return;pause();play.disabled=slider.disabled=true;status.textContent=i?'Не удалось открыть сохранённого донора. Попробуйте открыть сравнение снова или используйте ссылку на YouTube.':'Не удалось открыть готовый ролик. Попробуйте открыть сравнение снова.';});
  v.addEventListener('volumechange',()=>{
   if(!v.muted&&v.volume>0){videos[1-i].muted=true;sound.value=i?'source':'result';}
   else if(videos.every(x=>x.muted||x.volume===0))sound.value='none';
  });
 });
 sound.onchange=()=>{a.muted=sound.value!=='result';b.muted=sound.value!=='source';if(sound.value==='result'&&a.volume===0)a.volume=1;if(sound.value==='source'&&b.volume===0)b.volume=1;};
 play.onclick=()=>{if(a.ended)a.currentTime=0;a.play().catch(()=>{if(!closed&&el.open){pause();status.textContent='Не удалось запустить сравнение. Повторите запуск.';}});};
 slider.oninput=()=>{pause();a.currentTime=Number(slider.value);sync(true);status.textContent='Оба ролика на выбранном моменте.';};
 el.querySelector('#donor-pause').onclick=()=>{pause();sync(true);status.textContent='Оба ролика на паузе.';};
 el.querySelector('#donor-reset').onclick=()=>{pause();a.currentTime=0;sync(true);status.textContent='Сравнение перемотано в начало.';};
 api(`/jobs/${job.id}/versions/${version.id}/donor-comparison`).then(value=>{
  if(closed||!el.open)return;data=value;sync(true);ready();
 }).catch(()=>{if(!closed&&el.open){loadFailed=true;pause();play.disabled=slider.disabled=true;status.textContent='Не удалось загрузить соответствие сцен. Откройте сравнение снова.';}});
 el.addEventListener('close',()=>{
  closed=true;pause();if(original?.isConnected&&Number.isFinite(a.currentTime))original.currentTime=a.currentTime;
  videos.forEach(v=>{v.removeAttribute('src');v.load();});el.classList.remove('compare-dialog','donor-compare-dialog');
 },{once:true});
}

async function compareDialog(job,version){
 try{
  document.querySelector('#result-video')?.pause();
  let options=job.versions.map(v=>({...v,label:'Этот выпуск · версия '+v.number}));
  if(job.parent_job){const parent=await api('/jobs/'+job.parent_job);options.unshift(...[...parent.versions].sort((a,b)=>Number(b.id===job.parent_version)-Number(a.id===job.parent_version)).map(v=>({...v,label:'До правки · версия '+v.number+(v.id===job.parent_version?' · исходная для этой правки':'')})));}
  for(const r of job.related_revisions||[]){if(r.state==='completed'){const child=await api('/jobs/'+r.child_job_id);options.push(...child.versions.map(v=>({...v,label:'Правка '+stamp(r.at_seconds)+' · версия '+v.number})));}}
  options=options.filter(v=>v.url!==version.url);if(!options.length){toast('Для сравнения нужна ещё одна готовая версия.');return;}
  const el=modal(`<div class="dialog-header"><h2 id="dialog-title">Сравнение версий</h2>${closeButton}</div><div class="compare-grid"><div><label>Открытая версия ${version.number}</label><video controls playsinline id="compare-a" src="${version.url}"></video></div><div><label>Сравнить с<select id="compare-choice">${options.map((v,i)=>`<option value="${i}">${esc(v.label)} · ${date(v.created_at)}</option>`).join('')}</select></label><video controls playsinline muted id="compare-b" src="${options[0].url}"></video></div></div><p class="form-note">Пауза, запуск и переход по времени слева синхронизируют правый ролик. Звук включён только слева.</p>`);
  el.classList.add('compare-dialog');const a=el.querySelector('#compare-a'),b=el.querySelector('#compare-b');
  const sync=()=>{if(Number.isFinite(b.duration))b.currentTime=Math.min(a.currentTime,b.duration);};
  a.onseeking=sync;a.onplay=()=>{sync();b.play().catch(()=>{});};a.onpause=()=>b.pause();a.onratechange=()=>b.playbackRate=a.playbackRate;
  el.querySelector('select').onchange=e=>{b.src=options[Number(e.target.value)].url;b.onloadedmetadata=()=>{sync();if(!a.paused)b.play().catch(()=>{});};};
  el.addEventListener('close',()=>{a.pause();b.pause();el.classList.remove('compare-dialog');},{once:true});
 }catch(e){toast(e.message,true);}
}

export async function presetSelector(form,draft,presenter,defaults){
 const data=await api('/presets');if(!form.isConnected)return;
 const label=document.createElement('label');label.textContent='Пресет';
 const select=document.createElement('select');select.name='preset_id';select.innerHTML='<option value="">Текущий принятый формат</option>'+data.items.map(p=>`<option value="${p.id}">${esc(p.name)} · v${p.version}</option>`).join('');label.append(select);const slot=form.querySelector('[data-preset-slot]');if(slot)slot.append(label);else form.querySelector('.dialog-header').after(label);
 select.value=draft.preset_id||'';
 select.onchange=()=>{const p=data.items.find(p=>p.id===select.value);if(p){form.elements.cta.value=p.own_cta;form.elements.notes.value=p.notes;form.dataset.presetVersion=p.version;form.dataset.presetFormat=p.format_id;presenter?.set(p.presenter||defaults);}else{presenter?.set(defaults);delete form.dataset.presetVersion;delete form.dataset.presetFormat;}form.dispatchEvent(new Event('input'));};
 if(select.value){const p=data.items.find(p=>p.id===select.value);form.dataset.presetVersion=p.version;form.dataset.presetFormat=p.format_id;if(!draft.avatar_id&&!draft.presenter)presenter?.set(p.presenter||defaults);}
}

export async function renderSettings(main,refresh){
 const [data,storage]=await Promise.all([api('/presets'),api('/storage')]);
 if(!location.hash.endsWith('/settings'))return;
 const storageOpen=main.querySelector('#storage-details')?.open;
 main.innerHTML=header('ВАШ СТИЛЬ','Пресеты','Аватар, голос и пожелания — в одном сохранённом наборе.',`<button class="button primary" id="new-preset">${icon('plus')}Новый пресет</button>`)+`<section class="panel"><div class="section-heading"><h2>Пресеты выпуска</h2><span class="count">${data.items.length}</span></div>${data.items.length?`<div class="preset-grid">${data.items.map(p=>`<article class="preset-card"><div><h3>${esc(p.name)}</h3><span class="version-tag">v${p.version}</span></div><p>${esc(p.avatar)} · ${esc(p.presenter?.voice_name||"Принятый голос")} · ×${p.voice_speed.toFixed(1)}</p><p class="pre-wrap">${esc(p.own_cta)}</p><div class="note-actions"><button class="button" data-preset-edit="${p.id}">Изменить</button><button class="text-button" data-preset-copy="${p.id}">Сохранить копию</button></div></article>`).join('')}</div>`:empty('Сохраните привычные настройки','Призыв к действию и пожелания можно применять при каждом запуске.')}</section><details class="panel info-panel space-top" id="storage-details"><summary>Хранение проектов <span class="version-tag">${storage.saved_versions} версий</span>${icon('chevron',18)}</summary><p class="panel-note">${esc(storage.policy)}</p><div class="system-list"><div><span>Свободно на сервере</span><b>${bytes(storage.disk.free)}</b></div><div><span>Последняя очистка</span><b>${storage.last_cleanup?date(storage.last_cleanup.at):'Ожидает первого запуска'}</b></div></div></details>`;
 if(storageOpen)main.querySelector('#storage-details').open=true;
 main.querySelector('#new-preset').onclick=()=>presetDialog(data,undefined,false,refresh);
 main.querySelectorAll('[data-preset-edit]').forEach(b=>b.onclick=()=>presetDialog(data,data.items.find(p=>p.id===b.dataset.presetEdit),false,refresh));
 main.querySelectorAll('[data-preset-copy]').forEach(b=>b.onclick=()=>presetDialog(data,data.items.find(p=>p.id===b.dataset.presetCopy),true,refresh));
}

function presetDialog(data,p,copy,refresh){
 const f=data.catalog.formats.find(f=>f.id===p?.format_id)||data.catalog.formats[0];
 const el=modal(`<form><div class="dialog-header"><h2 id="dialog-title">${p&&!copy?'Новая версия пресета':'Сохранить пресет'}</h2>${closeButton}</div><label>Название<input name="name" required maxlength="80" value="${esc(p?(copy?p.name+' — копия':p.name):'')}"></label><label>Формат<select name="format_id">${data.catalog.formats.map(x=>`<option value="${x.id}" ${x.id===f.id?'selected':''}>${esc(x.title)} · v${esc(x.version)}</option>`).join('')}</select></label>${presenterFields()}<label>Ваш призыв к действию<textarea name="own_cta" rows="2" required maxlength="500">${esc(p?.own_cta||'Сохрани, чтобы не потерять.')}</textarea></label><label>Пожелания<textarea name="notes" rows="3" maxlength="3000">${esc(p?.notes||'')}</textarea></label><p class="form-note">Сохранение не меняет уже созданные выпуски.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button class="button primary" type="submit">Сохранить пресет</button></div></form>`);
 const form=el.querySelector('form');const presenter=bindPresenter(form,p?.presenter||f.presenter);form.elements.format_id.onchange=()=>presenter.set(data.catalog.formats.find(x=>x.id===form.elements.format_id.value).presenter);
 const key=newKey();el.querySelector('form').onsubmit=async e=>{e.preventDefault();const b=e.target.querySelector('[type=submit]');b.disabled=true;try{await write('/presets',{request_key:key,name:form.elements.name.value,format_id:form.elements.format_id.value,own_cta:form.elements.own_cta.value,notes:form.elements.notes.value,presenter:presenterValue(form),id:p&&!copy?p.id:null,base_version:p&&!copy?p.version:0});el.close();toast('Пресет сохранён');await refresh(false);}catch(err){el.querySelector('.form-error').textContent=err.message;b.disabled=false;recover();}};
}
