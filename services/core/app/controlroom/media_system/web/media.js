import {api,post} from '/assets/api.js';
import {esc,header,modal,closeButton,toast} from '/assets/ui.js';
import {presenterFields,bindPresenter,presenterValue} from '/assets/presenters.js';

const put=(path,body)=>api(path,{method:'PUT',body:JSON.stringify(body)});
const field=(name,label,value='',type='text')=>`<label>${label}<input name="${name}" type="${type}" value="${esc(value)}"></label>`;
const area=(name,label,value='',rows=3)=>`<label>${label}<textarea name="${name}" rows="${rows}">${esc(value)}</textarea></label>`;
const localDay=zone=>new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const time=value=>value.slice(11,16);
const onError=(form,error)=>{form.querySelector('[role=alert]').textContent=error.message;};

export async function renderMedia(main,stillCurrent=()=>true){
 if(!document.querySelector('#media-style')){const style=document.createElement('link');style.id='media-style';style.rel='stylesheet';style.href='/media-assets/media.css';document.head.append(style);}
 const overview=await api('/media/overview');if(!stillCurrent())return;
 main.innerHTML=header('ПИЛОТ · ОДИН ВЕДУЩИЙ','Медиасистема','')+`<div class="media-system">
 <section class="panel media-intro"><div><span class="media-pill">Режим черновиков</span><h2>${esc(overview.settings.name)}</h2><p>Днём — карусель, вечером — видео на другую тему. Для каждого — свой материал Telegram.</p></div><button class="button" data-config>Настроить связку</button></section>
 <div class="media-connections">${[['instagram','Instagram'],['youtube','YouTube'],['telegram','Telegram']].map(([key,label])=>`<div class="panel"><strong>${label}</strong><p>${overview.settings[key]?'Ссылка сохранена · подключение впереди':'Аккаунт пока не подключён'}</p></div>`).join('')}</div>
 <p class="media-note">Автосбор доноров, генерация каруселей и публикация пока не подключены. Здесь сохраняются темы, тексты и ссылки. Существующий цех можно запустить из карточки видео.</p>
 <section class="panel"><form class="media-day-form"><label>День по ${esc(overview.settings.timezone)}<input name="day" type="date" required value="${localDay(overview.settings.timezone)}"></label><button class="button primary">Открыть / создать план</button><span role="alert"></span></form><div class="media-days">${overview.days.map(day=>`<button class="button" data-day="${day}">${day}</button>`).join('')}</div></section>
 <div data-day-content aria-live="polite"><p class="media-note">Выберите день. Создание плана не запускает производство.</p></div></div>`;
 const root=main.querySelector('.media-system'),container=root.querySelector('[data-day-content]');
 const show=async day=>{const data=await api('/media/days/'+day);if(!root.isConnected)return;drawDay(container,data,()=>show(day));};
 root.querySelector('[data-config]').onclick=()=>settingsDialog(overview,()=>renderMedia(main,()=>root.isConnected));
 root.querySelector('form').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget,button=form.querySelector('button');button.disabled=true;try{const day=form.elements.day.value;await post('/media/days',{day});await show(day);if(!root.querySelector(`[data-day="${day}"]`)){const b=document.createElement('button');b.className='button';b.dataset.day=day;b.textContent=day;b.onclick=()=>show(day).catch(e=>toast(e.message,true));root.querySelector('.media-days').prepend(b);}}catch(e){onError(form,e);}finally{button.disabled=false;}};
 root.querySelectorAll('[data-day]').forEach(b=>b.onclick=()=>show(b.dataset.day).catch(e=>toast(e.message,true)));
 if(overview.days.length)await show(overview.days[0]);
}

function settingsDialog(overview,reload){
 const s=overview.settings;
 const el=modal(`<form class="media-system media-form"><div class="dialog-header"><h2 id="dialog-title">Связка первого ведущего</h2>${closeButton}</div><p>Ссылки можно оставить пустыми. Параметры применяются к новым дням; уже созданные планы сохраняют своего ведущего и время.</p>
 ${field('name','Название',s.name)}${field('instagram','Instagram — ссылка на профиль',s.instagram,'url')}${field('youtube','YouTube — ссылка на канал',s.youtube,'url')}${field('telegram','Telegram — ссылка на канал',s.telegram,'url')}
 <div class="media-pair">${field('carousel_time','Карусель',s.carousel_time,'time')}${field('video_time','Видео',s.video_time,'time')}</div>${field('timezone','Часовой пояс',s.timezone)}${area('audience','Для кого делаем',s.audience)}${area('donors','Каналы-доноры — по одной ссылке на строку',s.donors.join('\n'))}${presenterFields()}
 <p class="media-note">Ссылка на канал ещё не даёт доступа к публикации. Пароли и ключи здесь не вводите.</p><div class="form-error" role="alert"></div><div class="dialog-actions"><button class="button primary">Сохранить связку</button></div></form>`);
 const form=el.querySelector('form');bindPresenter(form,s.presenter);
 form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector('button.primary');button.disabled=true;try{const settings={...s};for(const name of ['name','instagram','youtube','telegram','carousel_time','video_time','timezone','audience'])settings[name]=form.elements[name].value;settings.donors=form.elements.donors.value.split('\n').map(x=>x.trim()).filter(Boolean);settings.presenter=presenterValue(form);await put('/media/settings',{revision:overview.revision,settings});el.close();await reload();toast('Связка сохранена');}catch(e){onError(form,e);}finally{button.disabled=false;}};
}

function drawDay(container,data,reload){
 container.innerHTML=`<div class="section-heading"><div><h2>План на ${esc(data.day)}</h2><p>Два материала Telegram · время плановое, публикация не включена</p></div></div><div class="media-grid">${data.items.map(d=>{
 const video=d.kind==='video',c=d.content,job=d.factory_result?.job_ids?.[0];
 return `<article class="panel media-card" data-draft="${d.id}"><div class="media-card-heading"><span class="media-pill">${video?'Видео':'Карусель'} · ${time(d.scheduled_at)}</span><span>${esc(d.profile.timezone)}</span></div><h3>${esc(c.topic||'Тема ещё не выбрана')}</h3><p>${esc(c.angle||'Добавьте отдельную тему и полезные материалы.')}</p><p class="media-note">Telegram — ${time(d.telegram_planned_at)} · ${esc(d.profile.name)}</p><p class="media-status">${job?'Передано в цех':d.handoff_pending?'Ожидает восстановления ответа цеха':d.reviewed?'Содержание проверено оператором':'Черновик'}</p>
 ${d.issues.length?`<details><summary>Что заполнить · ${d.issues.length}</summary><ul>${d.issues.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></details>`:''}
 <div class="media-actions"><button class="button" data-edit>${d.locked?'Посмотреть':'Заполнить'}</button><a class="button" href="/api/media/drafts/${d.id}/package" download>Скачать тексты</a>${!d.reviewed&&!d.issues.length?'<button class="button" data-review>Проверить материалы</button>':''}${job?`<a class="button primary" href="#/jobs/${esc(job)}">Открыть ролик</a>`:video?`<button class="button primary" data-factory ${!d.reviewed?'disabled':''}>${d.handoff_pending?'Восстановить ответ':'Создать ролик в цехе'}</button>`:''}</div>
 ${!video?'<p class="media-note">Пока сохраняем текст слайдов. Изображения карусели и адаптация для YouTube — следующий этап.</p>':''}</article>`;
 }).join('')}</div>`;
 for(const d of data.items){const card=container.querySelector(`[data-draft="${d.id}"]`);card.querySelector('[data-edit]').onclick=()=>draftDialog(d,reload);card.querySelector('[data-review]')?.addEventListener('click',()=>reviewDialog(d,reload));card.querySelector('[data-factory]')?.addEventListener('click',()=>factoryDialog(d,reload));}
}

function draftDialog(d,reload){
 const c=d.content,video=d.kind==='video';
 const el=modal(`<form class="media-system media-form"><div class="dialog-header"><h2 id="dialog-title">${video?'Видео':'Карусель'} · ${esc(d.day)}</h2>${closeButton}</div><fieldset ${d.locked?'disabled':''}>${field('topic','Тема',c.topic)}${field('source_url',video?'Ссылка на видео YouTube':'Источник материала',c.source_url,'url')}${area('angle','Что показываем и чему учим',c.angle)}${area('cta','Призыв в конце',c.cta,2)}${area('telegram_text','Текст поста Telegram',c.telegram_text,5)}
 <h3>Материалы Telegram</h3><p>Ссылка, название и краткое описание каждого обещанного материала.</p><div data-resources></div><button type="button" class="button" data-add-resource>Добавить материал</button>
 ${!video?'<h3>Слайды карусели</h3><div data-slides></div><button type="button" class="button" data-add-slide>Добавить слайд</button>':''}</fieldset>
 <div class="form-error" role="alert"></div>${d.locked?'<p>Параметры закреплены при передаче в цех.</p>':'<div class="dialog-actions"><button class="button primary">Сохранить черновик</button></div>'}</form>`);
 const form=el.querySelector('form');
 const add=(type,item={})=>{const rows=form.querySelector(`[data-${type}]`),isResource=type==='resources',max=isResource?12:10;if(rows.children.length>=max){toast(`Максимум ${max}`,true);return;}const row=document.createElement('div');row.className='media-row';row.innerHTML=isResource?`${field('title','Название',item.title)}${field('url','HTTPS-ссылка',item.url,'url')}${area('description','Описание',item.description,2)}`:`${field('title','Заголовок',item.title)}${area('text','Текст слайда',item.text,3)}`;row.innerHTML+='<button type="button" class="text-button" data-remove>Убрать</button>';row.querySelector('[data-remove]').onclick=()=>row.remove();rows.append(row);};
 c.resources.forEach(r=>add('resources',r));form.querySelector('[data-add-resource]').onclick=()=>add('resources');
 if(!video){c.slides.forEach(r=>add('slides',r));form.querySelector('[data-add-slide]').onclick=()=>add('slides');}
 form.onsubmit=async event=>{event.preventDefault();if(d.locked)return;const button=form.querySelector('button.primary');button.disabled=true;try{const content={...c};for(const name of ['topic','source_url','angle','cta','telegram_text'])content[name]=form.elements[name].value;for(const type of video?['resources']:['resources','slides'])content[type]=[...form.querySelector(`[data-${type}]`).children].map(row=>Object.fromEntries([...row.querySelectorAll('input,textarea')].map(e=>[e.name,e.value])));await put('/media/drafts/'+d.id,{revision:d.revision,content});el.close();await reload();toast('Черновик сохранён');}catch(e){onError(form,e);}finally{button.disabled=false;}};
}

function reviewDialog(d,reload){
 const el=modal(`<form class="media-system media-form"><div class="dialog-header"><h2 id="dialog-title">Проверка материалов</h2>${closeButton}</div><p>${esc(d.content.telegram_text)}</p><ul>${d.content.resources.map(r=>`<li><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.title)}</a><p>${esc(r.description)}</p></li>`).join('')}</ul><label class="media-check"><input type="checkbox" required>Проверил ссылки и пользу материалов; они соответствуют обещанию в призыве. Тема отличается от второго выпуска этого дня.</label><p>Это проверка содержания. Готовое видео пройдёт штатные проверки цеха.</p><div role="alert" class="form-error"></div><button class="button primary">Содержание проверено</button></form>`);
 const form=el.querySelector('form');form.onsubmit=async e=>{e.preventDefault();const b=form.querySelector('button.primary');b.disabled=true;try{await post(`/media/drafts/${d.id}/review`,{revision:d.revision,resources_checked:true});el.close();await reload();}catch(err){onError(form,err);}finally{b.disabled=false;}};
}

function factoryDialog(d,reload){
 const el=modal(`<form class="media-system media-form"><div class="dialog-header"><h2 id="dialog-title">${d.handoff_pending?'Восстановить ответ цеха':'Создать ролик'}</h2>${closeButton}</div><h3>${esc(d.content.topic)}</h3><p>${d.handoff_pending?'Проверим ранее переданное задание по сохранённому ключу.':'Будет создан один обычный заказ с ведущим этого плана. Цех выполняет производство, включая платные голос и аватар, по действующим правилам.'}</p><p>Публикация не запускается. Повтор кнопки использует то же задание.</p><div class="form-error" role="alert"></div><button class="button primary">${d.handoff_pending?'Восстановить':'Запустить производство'}</button></form>`);
 const form=el.querySelector('form');form.onsubmit=async e=>{e.preventDefault();const b=form.querySelector('button.primary');b.disabled=true;try{await post(`/media/drafts/${d.id}/factory`,{revision:d.revision});el.close();await reload();}catch(err){onError(form,err);b.textContent='Повторить запрос';}finally{b.disabled=false;}};
}
