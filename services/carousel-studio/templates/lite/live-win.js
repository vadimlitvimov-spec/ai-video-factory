/*
 * Live Windows 1.2 — локальные живые окна для HyperFrames, 1080×1920, 30 fps.
 * Подключение: assets/gsap.min.js, assets/live-win.css, assets/live-win.js.
 * Сначала await Live.ready(), затем построить DOM и ОДИН внешний paused tl.
 * Фабрики заполняют пустой div с явными width/height; не передавайте .clip.
 * Все t — абсолютные секунды внешнего tl; методы добавляют твины/sets, ничего не запускают.
 *
 * const term = Live.terminal(tl,'#term',{title:'portfolio — claude',cwd:'~/portfolio',
 *   model:'Opus 5.5 · High',version:'v2.1.4'});
 * Live.enter(tl,'#term',0,{from:'tilt'});
 * const end = term.type(.3,'npm test',{cps:40}); term.enter(end+.1);
 * term.stream(1,[{tag:'Read',text:'src/form.ts',status:'работает',doneAt:2.1},
 *   {branch:'└─',text:'12 проверок пройдено',kind:'success'}],{gap:.25});
 * term.spinner(1,2.5,'Проверяю форму');
 * const event = term.progress(1.2,{from:0,to:100,duration:1,label:'Проверки',
 *   confirmedAt:2.5,doneLabel:'Все проверки пройдены'}); // {end,confirmed,settled}
 * term.counter(1,{key:'tokens',from:0,to:2180,duration:1.5,suffix:' токенов'});
 * term.scroll(2,120); // положительный dy сдвигает содержимое вверх, накопительно
 *
 * const chat = Live.chat(tl,'#chat',{title:'Письмо клиенту',model:'Opus 5.5',
 *   letter:true,theme:'light',darkInput:false}); // theme:'dark' для целого окна
 * chat.message(0,'Напиши письмо'); chat.wait(.1,.4);
 * chat.reply(.4,'Здравствуйте! По-настоящему заботимся о вас.',{wps:12});
 * chat.strike(1.5,'Здравствуйте!'); chat.ring(1.7,'По-настоящему заботимся');
 * chat.verdict(2,'Клише в первой строке','bad'); // bad | good
 * chat.type(2.4,'Попробуй конкретнее',{cps:32}); chat.send(3.1);
 * chat.attach(3.3,{name:'design.md',meta:'3 решения · 2 КБ'}); chat.copy(3.5);
 * chat.scroll(3.4,100); // шапка и composer неподвижны
 * Live.ready() явно загружает кириллицу/латиницу Inter, Mono и Playfair ДО измерения.
 * ring/strike/select ищут точную фразу в последнем reply; {reply:0} выбирает первый.
 * Геометрия многосрочной фразы измеряется ОДИН раз, после загрузки шрифтов.
 * Не меняйте ширину/шрифт текста после построения. Нет HTML-инъекции из параметров.
 *
 * const code = Live.editor(tl,'#code',{file:'form.ts',lang:'ts',
 *   files:['form.ts','form.test.ts','style.css'],branch:'main'});
 * code.type(.2,'export function send() {\n  return false;\n}',{cps:70});
 * code.highlight(1,2); code.test(1.4,'fail','Отправка: expected true, received false');
 * code.diff(2,{remove:[2],add:[{at:2,text:'  return true;'}]});
 * code.test(2.7,'pass','Отправка работает · 12 / 12');
 * diff: строки 1-based; add.at вставляет ПЕРЕД исходной строкой (N+1 = в конец).
 * Удаления остаются красными в diff, добавления зелёными. Каждый следующий diff
 * строится из уже исправленного текста. highlight выбирает строку новой версии.
 * JS/TS/CSS/HTML — лёгкая лексическая подсветка, не компилятор и не парсер.
 *
 * Live.enter(tl,sel,t,{from:'up'|'tilt'|'stack',duration:.45}); // end seconds
 * Live.stack(tl,frontSel,t,{cards:[{title:'Черновик 01',text:'Настоящий текст',
 *   meta:'09:41 · сессия 1'}],spread:34}); // реальные задние карточки, {cards,end,settled}
 * const cur = Live.cursor(tl,'#scene',{x:700,y:1400,kind:'arrow'}); // arrow | hand | ibeam
 * cur.move(1,750,1100,{duration:.35,kind:'hand'}); // end seconds
 * cur.click(1.5,chat.nodes.send,{x:750,y:1100}); // {contact,end}; цель + кольцо
 * cur.click(2,'#disabled',{kind:'fail'}); // красный отказ + дрожь цели
 * Live.shimmer(tl,sel,t0,t1); // общий sweep по имеющемуся содержимому; конечный repeat
 * Возвращаемые nodes: el, viewport, history, input, send; у terminal также metrics/status.
 * Не меняйте/не удаляйте созданные узлы после добавления твинов. Один factory на host.
 * Прокрутка явная; для terminal.stream автоматическая прокрутка включена (autoScroll:false отключает).
 * ВАЖНО: после всех API-вызовов вызовите Live.layout() перед CUTS.apply(tl).
 * Это вычисляет прокрутку terminal по итоговой высоте метрик, после загрузки fonts.
 * Локальные fonts/; нет CDN, часов, CSS animation, таймеров, random или runtime DOM-creation.
 * Источники материала: i26a/t10a (корпус), t12/a39/t13 (composer), i28 (история),
 * a37/i29b (каретка/метки), a35/a36/w1 (ожидание и результат), w2 (контакт).
 */
(function () {
  'use strict';
  const $ = s => typeof s === 'string' ? document.querySelector(s) : s;
  const hosts = new WeakSet();
  const layoutJobs=[];
  const Live = {version:'1.2.0',layout:()=>{layoutJobs.splice(0).forEach(fn=>fn());}};
  Live.ready=async()=>{
    await Promise.all(['400 28px LiveInter','800 68px LiveInter','400 28px LiveMono','700 28px LiveMono','italic 700 36px LiveLetter'].map(f=>document.fonts.load(f,'AaЯя')));
    await document.fonts.ready;
  };
  function need(s) {const el=$(s); if(!el) throw new Error('Live: target missing: '+s); return el;}
  function node(tag, cls, text, parent) {
    const el=document.createElement(tag); if(cls) el.className=cls;
    if(text!==undefined && text!==null) el.textContent=String(text);
    if(parent) parent.appendChild(el); return el;
  }
  function svg(markup, cls) {const box=node('span',cls); box.innerHTML=markup; return box;}
  const icons = {
    crab:'<svg viewBox="0 0 80 64" shape-rendering="crispEdges"><path fill="currentColor" d="M8 8h12v12h8V8h24v12h8V8h12v24H60v8h12v12H60V40H52v16h-8V40h-8v16h-8V40h-8v12H8V40h12v-8H8z"/><path fill="#201b19" d="M28 22h8v8h-8zm16 0h8v8h-8z"/></svg>',
    mark:'<svg viewBox="0 0 48 48"><g stroke="currentColor" stroke-width="4.5" stroke-linecap="square"><path d="M24 4v40M4 24h40M10 10l28 28M10 38l28-28M16 5l16 38M5 16l38 16M5 32l38-16M16 43 32 5"/></g></svg>',
    send:'<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M16 25V7m-7 7 7-7 7 7"/></svg>',
    copy:'<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="11" y="10" width="16" height="18" rx="3"/><path d="M21 5H7a3 3 0 0 0-3 3v14"/></svg>',
    like:'<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"><path d="M11 27H5V13h6m0 14h13l3-14H18l1-8c0-3-4-4-5 0l-3 8z"/></svg>',
    retry:'<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M26 12a11 11 0 1 0 0 9M26 4v9h-9"/></svg>',
    check:'<svg viewBox="0 0 40 40" fill="none"><circle cx="20" cy="20" r="18" fill="currentColor"/><path class="lw-check-stroke" d="m11 20 6 6 13-14" stroke="#fff" stroke-width="3.3" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="36" stroke-dashoffset="36"/></svg>',
    spinner:'<svg viewBox="0 0 40 40" fill="none" stroke-width="3.5"><circle cx="20" cy="20" r="16" stroke="currentColor" opacity=".18"/><path d="M20 4a16 16 0 0 1 16 16" stroke="currentColor" stroke-linecap="round"/></svg>'
  };
  function hide(el) {el.style.opacity='0'; return el;}
  function appear(tl,el,t,d=.22,y=12) {
    tl.fromTo(el,{opacity:0,y},{opacity:1,y:0,duration:d,ease:'power3.out',immediateRender:false},t);
    return t+d;
  }
  function visible(tl,el,t,display='block') {tl.set(el,{display},t);}
  function height(el,display='block') {const old=el.style.display;el.style.display=display;const h=el.offsetHeight;el.style.display=old;return h;}
  function windowHost(sel,kind,o={}) {
    const el=need(sel); if(hosts.has(el))throw new Error('Live: host already mounted');
    if(el.matches('.clip'))throw new Error('Live: mount on a child of .clip');
    hosts.add(el);el.classList.add('lw-window','lw-'+kind);
    if(o.theme==='dark')el.classList.add('lw-dark');
    el.innerHTML='';
    const bar=node('div','lw-chrome',null,el),dots=node('div','lw-traffic',null,bar);
    ['close','minimize','expand'].forEach(k=>node('i','lw-dot lw-'+k,null,dots));
    node('div','lw-window-title',o.title||o.file||'Claude',bar);
    node('span','lw-chrome-menu','···',bar);
    return el;
  }
  function typed(tl,parent,text,t,o={}) {
    const chars=Array.from(String(text)),rate=Math.max(1,o.cps||42);
    const line=node('span','lw-typed',null,parent);
    line.style.display='none';
    const spans=chars.map(ch=>{const s=node('span','lw-char',ch,line);s.style.opacity='0';return s;});
    const initial=node('i','lw-caret',null,line);
    tl.set(line,{display:'inline'},t); tl.set(initial,{opacity:0},t+1/rate);
    spans.forEach((s,i)=>{
      tl.set(s,{opacity:1,attr:{'data-caret':'1'}},t+i/rate);
      if(i)tl.set(spans[i-1],{attr:{'data-caret':'0'}},t+i/rate);
    });
    const end=t+chars.length/rate;
    if(spans.length) {
      const last=spans[spans.length-1];
      for(let i=0;i<Math.ceil((o.hold||1.2)/.32);i++)
        tl.set(last,{attr:{'data-caret':i%2?'1':'0'}},end+i*.32);
    }
    return {el:line,spans,end,text:String(text)};
  }
  function finiteSpin(tl,el,t0,t1,period=.65) {
    tl.fromTo(el,{rotation:0},{rotation:360*(t1-t0)/period,duration:Math.max(.001,t1-t0),ease:'none',immediateRender:false},t0);
  }
  function scrollAPI(tl,history) {
    let y=0;
    return (t,dy,o={})=>{const target=y-Math.max(0,Number(dy)||0);tl.fromTo(history,{y},{y:target,duration:o.duration||.3,ease:'power3.out',immediateRender:false},t);y=target;return t+(o.duration||.3);};
  }
  function counterFrames(tl,el,t,o,fill) {
    const from=Number(o.from||0),to=Number(o.to===undefined?100:o.to),d=Math.max(.001,o.duration||1),frames=Math.max(1,Math.ceil(d*30));
    for(let i=0;i<=frames;i++){
      const v=from+(to-from)*i/frames;
      tl.set(el,{textContent:(o.prefix||'')+Math.round(v).toLocaleString('ru-RU')+(o.suffix||'')},t+d*i/frames);
      if(fill)tl.set(fill,{scaleX:Math.max(0,Math.min(1,v/100))},t+d*i/frames);
    }return t+d;
  }
  Live.terminal=function(tl,sel,o={}) {
    const el=windowHost(sel,'terminal',o);
    const brand=node('div','lw-term-brand',null,el);brand.appendChild(svg(icons.crab,'lw-crab'));
    const info=node('div','lw-brand-info',null,brand);
    node('strong','lw-brand-name','Claude Code '+(o.version||'v2.1.4'),info);
    node('div','lw-brand-model',o.model||'Opus 5.5 · High',info);
    node('div','lw-cwd',o.cwd||'~/project',info);
    const viewport=node('div','lw-term-viewport',null,el),history=node('div','lw-term-history',null,viewport);
    const status=node('div','lw-term-status',null,el),metrics=node('div','lw-metrics',null,el);
    const input=node('div','lw-term-input',null,el);node('span','lw-prompt-sign','❯',input);
    const field=node('div','lw-term-field',null,input);node('span','lw-input-hint',o.placeholder||'Введите команду…',field);
    const keys=node('div','lw-key-hints',o.keys||'shift+tab режим · esc остановить',el);
    const api={el,nodes:{el,viewport,history,input:field,status,metrics},scroll:scrollAPI(tl,history)};
    let current=null,lastStatus=null;
    const rowPlan=[];
    layoutJobs.push(()=>{
      let planned=12,scrolled=0;const positions=[];
      rowPlan.sort((a,b)=>a.t-b.t).forEach(({row,t})=>{
        planned+=height(row,'flex');
        positions.push({row,bottom:planned,expired:false});
        if(row.classList.contains('lw-log-command'))planned+=15;
        const over=Math.max(0,planned-viewport.clientHeight+20);
        if(over>scrolled){
          api.scroll(t,over-scrolled,{duration:.18});scrolled=over;
          positions.filter(p=>!p.expired&&p.bottom<over-3).forEach(p=>{
            tl.set(p.row,{opacity:0},t+.18);p.expired=true;
          });
        }
      });
    });
    const hint=field.querySelector('.lw-input-hint');
    function push(row,t) {
      row.style.display='none';visible(tl,row,t,'flex');appear(tl,row,t,.18,9);
      rowPlan.push({row,t});
    }
    api.type=(t,text,opts={})=>{
      if(current)tl.set(current.el,{display:'none'},t);
      tl.set(hint,{opacity:0},t);current=typed(tl,field,text,t,opts);return current.end;
    };
    api.enter=t=>{
      if(!current)throw new Error('Live.terminal.enter: call type first');
      const row=node('div','lw-log-command',null,history);node('span','lw-prompt-sign','❯',row);node('span','',current.text,row);
      push(row,t);tl.set(current.el,{display:'none'},t);tl.set(hint,{opacity:1},t);
      tl.fromTo(input,{borderColor:'#d97757',backgroundColor:'#3e2e2d'},{borderColor:'#45413d',backgroundColor:'#252422',duration:.34,immediateRender:false},t);
      current=null;return t+.34;
    };
    api.stream=(t,lines,opts={})=>{
      const gap=opts.gap===undefined?.16:opts.gap;
      lines.forEach((data,i)=>{
        const x=typeof data==='string'?{text:data}:data,at=t+i*gap;
        const row=node('div','lw-log-row '+(x.kind?'lw-ink-'+x.kind:''),null,history);
        if(x.branch)node('span','lw-branch',x.branch,row);
        if(x.tag)node('span','lw-log-tag lw-tag-'+(x.color||x.tag.toLowerCase()),x.tag,row);
        node('span','lw-log-text',x.text,row);
        if(x.status || x.doneAt!==undefined){
          const s=node('span','lw-row-status',x.status||o.workingLabel||'работает',row);
          if(x.doneAt!==undefined){tl.set(s,{textContent:x.doneLabel||o.rowDoneLabel||'✓ готово',color:'#8ee897'},x.doneAt);tl.fromTo(s,{opacity:.4},{opacity:1,duration:.22,immediateRender:false},x.doneAt);}
        }
        if(opts.autoScroll===false){row.style.display='none';visible(tl,row,at,'flex');appear(tl,row,at);}else push(row,at);
      });return t+Math.max(0,lines.length-1)*gap+.22;
    };
    api.spinner=(t0,t1,label)=>{
      if(lastStatus)tl.set(lastStatus,{opacity:0},t0);
      const group=hide(node('div','lw-pending',null,status));group.appendChild(svg(icons.spinner,'lw-spin'));
      node('span','',label||o.workingLabel||'Работаю…',group);appear(tl,group,t0);
      finiteSpin(tl,group.querySelector('.lw-spin'),t0,t1);
      tl.set(group,{opacity:0},t1);
      const done=hide(node('div','lw-pending lw-ink-success',null,status));done.appendChild(svg(icons.check,'lw-success-icon'));node('span','',o.doneLabel||'✓ Готово',done);
      lastStatus=done;
      appear(tl,done,t1,.26,5);tl.to(done.querySelector('path'),{attr:{'stroke-dashoffset':0},duration:.22},t1+.05);
      return {end:t1,confirmed:t1,settled:t1+.3};
    };
    api.counter=(t,opts={})=>{
      const k=opts.key||'count';let target=metrics.querySelector('[data-counter="'+k.replace(/[^a-zA-Z0-9_-]/g,'')+'"]');
      if(!target){target=hide(node('span','lw-counter',(opts.prefix||'')+Math.round(opts.from||0).toLocaleString('ru-RU')+(opts.suffix||''),metrics));target.dataset.counter=k.replace(/[^a-zA-Z0-9_-]/g,'');appear(tl,target,t,.12,0);}
      return counterFrames(tl,target,t,opts);
    };
    api.progress=(t,opts={})=>{
      const box=hide(node('div','lw-progress',null,metrics));
      const top=node('div','lw-progress-top',null,box);node('span','',opts.label||'Прогресс',top);
      const percent=node('strong','lw-percent','0%',top),rail=node('div','lw-progress-rail',null,box),fill=node('div','lw-progress-fill',null,rail);
      appear(tl,box,t);const end=counterFrames(tl,percent,t,Object.assign({suffix:'%'},opts),fill);
      const confirmed=opts.confirmedAt===undefined?end+.15:opts.confirmedAt;
      if((opts.to===undefined?100:opts.to)>=100){
        const done=hide(node('span','lw-progress-done',null,box));done.appendChild(svg(icons.check,'lw-success-icon'));node('span','',opts.doneLabel||'Проверено',done);
        tl.to(fill,{backgroundColor:'#39bd89',duration:.2},confirmed);
        tl.to(percent,{color:'#8ee897',duration:.2},confirmed);
        appear(tl,done,confirmed,.24,4);tl.to(done.querySelector('path'),{attr:{'stroke-dashoffset':0},duration:.22},confirmed+.04);
      }return {end,confirmed,settled:confirmed+.28};
    };return api;
  };
  Live.chat=function(tl,sel,o={}) {
    const el=windowHost(sel,'chat',o);
    const heading=node('div','lw-chat-heading',null,el);heading.appendChild(svg(icons.mark,'lw-claude-mark'));
    node('strong','',o.assistant||'Claude',heading);node('span','lw-chat-model',o.model||'Opus 5.5',heading);
    node('span','lw-session-state',o.sessionLabel||'личный чат',heading);
    const viewport=node('div','lw-chat-viewport',null,el),history=node('div','lw-chat-history',null,viewport);
    const composer=node('div','lw-composer'+(o.darkInput?' lw-composer-dark':''),null,el);
    const attachments=node('div','lw-attachments',null,composer),field=node('div','lw-composer-field',null,composer);
    const hint=node('span','lw-input-hint',o.placeholder||'Reply to Claude…',field);
    const toolbar=node('div','lw-composer-tools',null,composer);node('span','lw-plus','+',toolbar);
    node('span','lw-mode',o.mode||'Chat',toolbar);node('span','lw-model-select',(o.model||'Opus 5.5')+'⌄',toolbar);
    const send=node('div','lw-send',null,toolbar);send.appendChild(svg(icons.send,'lw-send-arrow'));send.appendChild(hide(svg(icons.spinner,'lw-send-loader')));
    const replies=[];let current=null;
    const api={el,nodes:{el,viewport,history,input:field,send,composer,attachments},scroll:scrollAPI(tl,history)};
    api.message=(t,text,opts={})=>{
      const row=node('div','lw-user-row',null,history);row.style.display='none';
      const bubble=hide(node('div','lw-user-bubble',text,row));visible(tl,row,t,'flex');appear(tl,bubble,t,.23,10);
      if(opts.time)node('span','lw-message-time',opts.time,bubble);return t+.23;
    };
    api.wait=(t0,t1,opts={})=>{
      const row=node('div','lw-wait',null,history);row.style.display='none';
      row.appendChild(svg(icons.mark,'lw-reply-avatar'));node('span','',opts.label||'Claude печатает',row);
      const dots=node('span','lw-wait-dots',null,row);
      for(let i=0;i<3;i++){const dot=node('i','',null,dots);const cycles=Math.max(0,Math.floor((t1-t0-i*.075)/.36)-1);
        tl.fromTo(dot,{y:0,opacity:.4},{y:-7,opacity:1,duration:.18,yoyo:true,repeat:cycles,ease:'sine.inOut',immediateRender:false},t0+i*.075);}
      visible(tl,row,t0,'flex');tl.set(row,{display:'none'},t1);return t1;
    };
    api.reply=(t,text,opts={})=>{
      const row=node('div','lw-reply',null,history);row.style.display='none';
      const meta=node('div','lw-reply-meta',null,row);meta.appendChild(svg(icons.mark,'lw-reply-avatar'));node('strong','',o.assistant||'Claude',meta);node('span','',opts.time||o.replyTime||'сейчас',meta);
      const body=node('div','lw-reply-text'+((opts.letter===undefined?o.letter:opts.letter)?' lw-letter':''),null,row);
      const chunks=String(text).match(/\S+\s*|\s+/g)||[],words=[];let offset=0;
      chunks.forEach(chunk=>{const word=node('span','lw-word',chunk,body);word.style.opacity='0';words.push({el:word,start:offset,end:offset+chunk.length});offset+=chunk.length;});
      const actions=hide(node('div','lw-reply-actions',null,row)),actionNodes=[];
      ['copy','like','retry'].forEach(k=>{const a=node('span','lw-action',null,actions);a.appendChild(svg(icons[k],'lw-action-icon'));actionNodes.push(a);});
      const actionLabel=node('span','lw-action-label',o.actionsLabel||'Повторить',actions);
      const verdicts=node('div','lw-verdicts',null,row);const rec={row,body,text:String(text),words,actions,actionNodes,actionLabel,verdicts};replies.push(rec);
      visible(tl,row,t);const wps=Math.max(1,opts.wps||12);
      words.forEach((w,i)=>tl.fromTo(w.el,{opacity:0},{opacity:1,duration:.07,ease:'none',immediateRender:false},t+i/wps));
      const end=t+words.length/wps;appear(tl,actions,end,.18,4);return end;
    };
    function record(opts={}){const rec=replies[opts.reply===undefined?replies.length-1:opts.reply];if(!rec)throw new Error('Live.chat: call reply first');return rec;}
    function phraseRects(rec,phrase) {
      const start=rec.text.indexOf(phrase);if(start<0)throw new Error('Live.chat: phrase missing: '+phrase);
      const end=start+phrase.length,first=rec.words.find(w=>w.end>start),last=rec.words.find(w=>w.end>=end);
      const old=rec.row.style.display;rec.row.style.display='block';
      const rects=[];
      rec.words.filter(w=>w.end>start&&w.start<end).forEach(w=>{
        const range=document.createRange();
        range.setStart(w.el.firstChild,Math.max(0,start-w.start));
        range.setEnd(w.el.firstChild,Math.min(w.end,end)-w.start);
        Array.from(range.getClientRects()).filter(r=>r.width>.1&&r.height>.1).forEach(r=>rects.push(r));
      });
      const base=rec.body.getBoundingClientRect(),rows=[];
      rects.forEach(r=>{let line=rows.find(l=>Math.abs(l.top-(r.top-base.top))<5);if(!line){line={left:r.left-base.left,right:r.right-base.left,top:r.top-base.top,bottom:r.bottom-base.top};rows.push(line);}else{line.left=Math.min(line.left,r.left-base.left);line.right=Math.max(line.right,r.right-base.left);line.bottom=Math.max(line.bottom,r.bottom-base.top);}});
      rec.row.style.display=old;return {rows,start,end};
    }
    api.ring=(t,phrase,opts={})=>{
      const rec=record(opts),bounds=phraseRects(rec,phrase);
      bounds.rows.forEach(r=>{
        const mark=svg('<svg viewBox="0 0 100 50" preserveAspectRatio="none"><path d="M93 15C72 -3 15 0 5 19C-9 43 67 56 94 35C106 23 98 12 85 9" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" vector-effect="non-scaling-stroke" stroke-dasharray="260" stroke-dashoffset="260"/></svg>','lw-phrase-ring');
        mark.style.cssText='left:'+(r.left-13)+'px;top:'+(r.top-5)+'px;width:'+(r.right-r.left+26)+'px;height:'+(r.bottom-r.top+11)+'px;color:'+(opts.color||'#d6384c');
        rec.body.appendChild(mark);tl.fromTo(mark.querySelector('path'),{attr:{'stroke-dashoffset':260}},{attr:{'stroke-dashoffset':0},duration:opts.duration||.3,ease:'power2.out',immediateRender:false},t);
      });return t+(opts.duration||.3);
    };
    api.strike=(t,phrase,opts={})=>{
      const rec=record(opts);phraseRects(rec,phrase).rows.forEach(r=>{
        const mark=node('i','lw-phrase-strike',null,rec.body);
        mark.style.cssText='left:'+r.left+'px;top:'+((r.top+r.bottom)/2)+'px;width:'+(r.right-r.left)+'px;background:'+(opts.color||'#d6384c');
        tl.fromTo(mark,{scaleX:0,opacity:0},{scaleX:1,opacity:1,duration:.22,ease:'power2.out',immediateRender:false},t);
      });return t+.22;
    };
    api.select=(t,phrase,opts={})=>{
      const rec=record(opts);phraseRects(rec,phrase).rows.forEach(r=>{
        const mark=node('i','lw-phrase-selection',null,rec.body);mark.style.cssText='left:'+r.left+'px;top:'+r.top+'px;width:'+(r.right-r.left)+'px;height:'+(r.bottom-r.top)+'px;background:'+(opts.color||'#f9e875');
        tl.fromTo(mark,{scaleX:0,opacity:0},{scaleX:1,opacity:.55,duration:.25,immediateRender:false},t);
        if(opts.until!==undefined)tl.to(mark,{opacity:0,duration:.15},opts.until);
      });return t+.25;
    };
    api.verdict=(t,text,kind='bad',opts={})=>{
      const rec=record(opts),flag=hide(node('div','lw-verdict lw-verdict-'+(kind==='good'?'good':'bad'),null,rec.verdicts));flag.style.display='none';
      node('span','lw-verdict-sign',kind==='good'?'✓':'×',flag);node('span','',text,flag);
      visible(tl,flag,t,'flex');appear(tl,flag,t,.24,8);return t+.24;
    };
    api.type=(t,text,opts={})=>{
      if(current)tl.set(current.el,{display:'none'},t);
      tl.set(hint,{opacity:0},t);current=typed(tl,field,text,t,opts);
      tl.to(composer,{borderColor:'#bb806b',duration:.18},t);return current.end;
    };
    api.send=(t,opts={})=>{
      if(!current)throw new Error('Live.chat.send: call type first');
      api.message(t+.09,current.text,{time:opts.time});
      tl.set(current.el,{display:'none'},t+.09);tl.set(hint,{opacity:1},t+.09);
      tl.fromTo(send,{scale:1},{scale:.9,duration:.08,yoyo:true,repeat:1,immediateRender:false},t);
      const arrow=send.querySelector('.lw-send-arrow'),loader=send.querySelector('.lw-send-loader'),end=t+(opts.loading||.55);
      tl.to(arrow,{opacity:0,scale:.6,duration:.08},t+.07);appear(tl,loader,t+.08,.1,0);
      finiteSpin(tl,loader,t+.08,end);tl.set(loader,{opacity:0},end);tl.to(arrow,{opacity:1,scale:1,duration:.12},end);
      tl.to(composer,{borderColor:'#bcb8b0',duration:.2},end);current=null;return {contact:t,end,settled:end+.2};
    };
    api.attach=(t,opts={})=>{
      const chip=hide(node('div','lw-attachment',null,attachments));chip.style.display='none';
      node('span','lw-attachment-icon','MD',chip);const text=node('div','',null,chip);
      node('strong','',opts.name||'document.md',text);node('span','',opts.meta||'Текстовый документ',text);node('span','lw-attachment-close','×',chip);
      visible(tl,chip,t,'flex');appear(tl,chip,t,.28,14);return {land:t,confirmed:t+.28,settled:t+.35};
    };
    api.copy=(t,opts={})=>{
      const rec=record(opts);tl.set(rec.actionLabel,{textContent:opts.label||'Скопировано',color:o.theme==='dark'?'#8ee897':'#188258'},t);
      tl.fromTo(rec.actionNodes[0],{scale:1},{scale:.85,duration:.08,yoyo:true,repeat:1,immediateRender:false},t);return t+.16;
    };return api;
  };
  function syntax(code,lang) {
    const re=/(\/\/[^\n]*|\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b(?:export|default|const|let|var|function|return|if|else|async|await|import|from|class|new|throw|true|false|null|undefined|interface|type|extends)\b|\b\d+(?:\.\d+)?\b|#[\da-fA-F]{3,8}\b|(?:--)?[a-zA-Z_-][\w-]*(?=\s*:)|[.#][\w-]+(?=\s*[{,])|[a-zA-Z_$][\w$-]*(?=\s*\()|<\/?[\w-]+|[{}()[\];:,<>.=+*!?-])/g;
    const out=[];let at=0,m;
    while((m=re.exec(code))){if(m.index>at)out.push({text:code.slice(at,m.index),cls:''});const x=m[0];
      let cls=/^(\/\/|\/\*|<!--)/.test(x)?'comment':/^["'\x60]/.test(x)?'string':/^(?:\d|#[\da-f])/.test(x)?'number':/^<\/?/.test(x)?'tag':/^[{}()[\];:,<>.=+*!?-]$/.test(x)?'punct':/\($/.test(code.slice(m.index+x.length).trimStart().slice(0,1))?'function':'keyword';
      if(lang==='css'&&cls==='keyword')cls=/^[.#]/.test(x)?'tag':'property';
      out.push({text:x,cls});at=re.lastIndex;
    }if(at<code.length)out.push({text:code.slice(at),cls:''});return out;
  }
  Live.editor=function(tl,sel,o={}) {
    const el=windowHost(sel,'editor',o),tabs=node('div','lw-editor-tabs',null,el);
    (o.files||[o.file||'main.ts','tests.spec.ts']).forEach((f,i)=>{const tab=node('div','lw-editor-tab'+(i===0?' lw-tab-active':''),null,tabs);node('span','lw-file-icon',/\.[jt]s/.test(f)?(o.lang||'TS').toUpperCase():/css/.test(f)?'#':'<>',tab);node('span','',f,tab);node('span','lw-tab-close','×',tab);});
    node('div','lw-editor-path',(o.path||'src')+'  ›  '+(o.file||'main.ts')+'  ›  '+(o.symbol||'function'),el);
    const viewport=node('div','lw-code-viewport',null,el),history=node('div','lw-code-history',null,viewport);
    const testPanel=node('div','lw-test-panel',null,el),footer=node('div','lw-editor-footer',null,el);
    node('span','', '⑂ '+(o.branch||'main'),footer);node('span','',o.footer||'UTF-8 · '+(o.lang||'TypeScript')+' · 2 spaces',footer);
    let source=[],pane=null,lineMap=[],lastTest=null;
    const api={el,nodes:{el,viewport,history,testPanel},scroll:scrollAPI(tl,history)};
    function build(lines,diff=false) {
      const p=node('div','lw-code-pane',null,history);p.style.display='none';const rows=[];
      lines.forEach((x,i)=>{
        const obj=typeof x==='string'?{text:x,number:i+1}:x;
        const row=node('div','lw-code-row'+(obj.kind?' lw-diff-'+obj.kind:''),null,p);
        const marker=node('span','lw-diff-sign',obj.kind==='add'?'+':obj.kind==='remove'?'−':'',row);
        node('span','lw-line-number',obj.number,row);const content=node('div','lw-code-text',null,row);
        const chars=[];syntax(obj.text,o.lang||'ts').forEach(token=>{const group=node('span',token.cls?'lw-syn-'+token.cls:'',null,content);Array.from(token.text).forEach(ch=>chars.push(node('span','lw-char',ch,group)));});
        if(!chars.length)node('span','',' ',content);
        rows.push({row,chars,number:obj.number,kind:obj.kind});
      });return {el:p,rows};
    }
    api.type=(t,code,opts={})=>{
      if(pane)tl.set(pane.el,{display:'none'},t);
      source=String(code).split('\n');pane=build(source);lineMap=pane.rows;
      visible(tl,pane.el,t);let n=0,last=null;const cps=Math.max(1,opts.cps||80);
      pane.rows.forEach(r=>{r.row.style.opacity='0';r.chars.forEach((s,j)=>{
        s.style.opacity='0';if(!j)tl.set(r.row,{opacity:1},t+n/cps);
        tl.set(s,{opacity:1,attr:{'data-caret':'1'}},t+n/cps);
        if(last)tl.set(last,{attr:{'data-caret':'0'}},t+n/cps);last=s;n++;
      });if(!r.chars.length)tl.set(r.row,{opacity:1},t+n/cps);n++;});
      const end=t+n/cps;if(last)for(let i=0;i<6;i++)tl.set(last,{attr:{'data-caret':i%2?'1':'0'}},end+i*.25);
      return end;
    };
    api.highlight=(t,line,opts={})=>{
      const r=lineMap.find(x=>x.number===line&&x.kind!=='remove');if(!r)throw new Error('Live.editor: line missing '+line);
      tl.fromTo(r.row,{boxShadow:'inset 4px 0 #ebc36a',backgroundColor:'#394155'},{boxShadow:'inset 4px 0 #ebc36a',backgroundColor:'#29364c',duration:.25,immediateRender:false},t);
      if(opts.until!==undefined)tl.to(r.row,{backgroundColor:r.kind==='add'?'#19352d':'#191d26',boxShadow:'inset 0px 0 transparent',duration:.2},opts.until);
      return t+.25;
    };
    api.diff=(t,opts={})=>{
      const remove=new Set(opts.remove||[]),adds=opts.add||[],visual=[],next=[];let num=0;
      remove.forEach(n=>{if(n<1||n>source.length)throw new Error('Live.editor.diff: invalid remove '+n);});
      adds.forEach(a=>{if(a.at<1||a.at>source.length+1)throw new Error('Live.editor.diff: invalid add.at '+a.at);});
      for(let i=1;i<=source.length+1;i++){
        adds.filter(a=>a.at===i).forEach(a=>String(a.text).split('\n').forEach(text=>{num++;next.push(text);visual.push({text,number:num,kind:'add'});}));
        if(i<=source.length){if(remove.has(i))visual.push({text:source[i-1],number:i,kind:'remove'});else{num++;next.push(source[i-1]);visual.push({text:source[i-1],number:num});}}
      }
      const old=pane;pane=build(visual,true);lineMap=pane.rows;source=next;
      if(old)tl.set(old.el,{display:'none'},t);visible(tl,pane.el,t);appear(tl,pane.el,t,.22,7);
      pane.rows.filter(r=>r.kind).forEach((r,i)=>tl.fromTo(r.row,{opacity:0,x:-14},{opacity:1,x:0,duration:.2,ease:'power2.out',immediateRender:false},t+i*.045));
      return {end:t+.25,settled:t+.3};
    };
    api.test=(t,kind,label,opts={})=>{
      if(!['fail','pass'].includes(kind))throw new Error('Live.editor.test: fail | pass');
      const panel=hide(node('div','lw-test-state lw-test-'+kind,null,testPanel));panel.style.display='none';
      node('div','lw-test-heading',opts.title||'TEST RESULTS',panel);
      const row=node('div','lw-test-result',null,panel);
      if(kind==='pass')row.appendChild(svg(icons.check,'lw-success-icon'));else node('span','lw-test-cross','×',row);
      node('strong','',kind==='pass'?(opts.status||'PASS'):(opts.status||'FAIL'),row);node('span','',label,row);
      node('div','lw-test-detail',opts.detail||(kind==='fail'?'AssertionError · исправьте проверяемую строку':'Все проверки завершены · ошибок нет'),panel);
      if(lastTest)tl.set(lastTest,{display:'none'},t);lastTest=panel;visible(tl,panel,t);appear(tl,panel,t,.25,12);
      if(kind==='pass')tl.to(panel.querySelector('path'),{attr:{'stroke-dashoffset':0},duration:.22},t+.05);
      return {confirmed:t,settled:t+.3};
    };return api;
  };
  Live.enter=(tl,sel,t,o={})=>{
    const el=need(sel),from=o.from||'tilt',d=o.duration||.45;
    tl.fromTo(el,{opacity:0,y:from==='up'?65:from==='stack'?40:25,scale:from==='stack'?.94:.985,rotation:from==='tilt'?-2.8:0,rotationX:from==='tilt'?6:0,transformPerspective:1400},
      {opacity:1,y:0,scale:1,rotation:0,rotationX:0,duration:d,ease:'power3.out',immediateRender:false},t);
    return t+d;
  };
  Live.stack=(tl,sel,t,o={})=>{
    const front=need(sel),cards=[],spread=o.spread||34;front.style.zIndex='10';
    (o.cards||[]).forEach((data,i)=>{
      const depth=(o.cards.length-i),card=node('div','lw-stack-card',null,front.parentElement);
      card.style.cssText='left:'+front.style.left+';top:'+front.style.top+';width:'+front.style.width+';height:'+front.style.height+';z-index:'+(i+1);
      const head=node('div','lw-stack-heading',null,card);node('span','lw-stack-bullet','●',head);node('strong','',data.title||'Сессия',head);node('span','',data.meta||'',head);
      const copy=node('div','lw-stack-copy',data.text||'',card);
      copy.dataset.layoutIgnore='true'; // Actual retained text is deliberately covered by the front window.
      cards.push(card);card.style.opacity='0';
      tl.fromTo(card,{opacity:0,y:70,scale:.96,rotation:0,transformOrigin:'50% 0%'},{opacity:1,y:-depth*spread,x:(i%2?-1:1)*depth*8,scale:1-depth*.026,rotation:(i%2?-1:1)*depth*.8,duration:.4,ease:'power3.out',immediateRender:false},t+i*.07);
    });return {cards,end:t+.4+cards.length*.07,settled:t+.48+cards.length*.07};
  };
  const pointers={
    arrow:'<svg viewBox="0 0 48 60"><path d="M5 4v42l12-12 10 21 9-5-11-19h17z" fill="#17191d" stroke="#fff" stroke-width="3.5" stroke-linejoin="round"/></svg>',
    hand:'<svg viewBox="0 0 48 60"><path d="M17 28V8c0-6 8-6 8 0v16c0-6 7-6 7 0v3c0-5 7-5 7 0v4c0-4 7-4 7 0v11c0 7-6 12-7 16H16c0-6-7-11-9-15L2 34c-3-6 4-10 8-5l7 8z" fill="#fff" stroke="#17191d" stroke-width="2.7" stroke-linejoin="round"/></svg>',
    ibeam:'<svg viewBox="0 0 48 60"><path d="M12 4q12-2 12 7 0-9 12-7M24 11v38M12 56q12 2 12-7 0 9 12 7M15 30h18" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"/><path d="M12 4q12-2 12 7 0-9 12-7M24 11v38M12 56q12 2 12-7 0 9 12 7M15 30h18" fill="none" stroke="#17191d" stroke-width="2.5" stroke-linecap="round"/></svg>'
  };
  Live.cursor=(tl,parent,o={})=>{
    const el=node('div','lw-cursor',null,need(parent)),forms={};
    Object.keys(pointers).forEach(k=>{forms[k]=svg(pointers[k],'lw-pointer lw-pointer-'+k);forms[k].style.opacity=k===(o.kind||'arrow')?'1':'0';el.appendChild(forms[k]);});
    tl.set(el,{x:o.x||0,y:o.y||0},0);
    const api={el,forms};
    api.kind=(t,k)=>{if(!forms[k])throw new Error('Live.cursor: arrow | hand | ibeam');Object.keys(forms).forEach(key=>tl.set(forms[key],{opacity:key===k?1:0},t));};
    api.move=(t,x,y,opts={})=>{if(opts.kind)api.kind(t,opts.kind);const d=opts.duration||.32;tl.to(el,{x,y,duration:d,ease:'power2.inOut'},t);return t+d;};
    api.click=(t,target,opts={})=>{
      const goal=need(target),contact=t; if(opts.x!==undefined)tl.set(el,{x:opts.x,y:opts.y},t);
      const ring=node('div','lw-click-ring'+(opts.kind==='fail'?' lw-click-bad':''),null,el);
      tl.fromTo(ring,{opacity:.7,scale:.3},{opacity:0,scale:1.65,duration:.32,ease:'power2.out',immediateRender:false},t);
      tl.fromTo(el,{scale:1},{scale:.84,duration:.08,repeat:1,yoyo:true,immediateRender:false},t);
      tl.fromTo(goal,{scale:1},{scale:.96,duration:.08,repeat:1,yoyo:true,immediateRender:false},t);
      if(opts.kind==='fail'){
        tl.fromTo(goal,{x:0},{x:8,duration:.045,repeat:3,yoyo:true,immediateRender:false},t+.07);
        tl.fromTo(goal,{boxShadow:'0 0 0 0 #ee3f6500'},{boxShadow:'0 0 0 3px #ee3f65',duration:.13,immediateRender:false},t+.033);
      }return {contact,end:t+.32};
    };return api;
  };
  Live.shimmer=(tl,sel,t0,t1,o={})=>{
    const el=need(sel),mask=hide(node('div','lw-shimmer-mask',null,el)),beam=node('div','lw-shimmer-beam',null,mask);
    tl.set(mask,{opacity:1},t0);
    if(o.color)beam.style.background='linear-gradient(90deg,transparent,'+o.color+',transparent)';
    const period=o.period||.8,cycles=Math.max(0,Math.ceil((t1-t0)/period)-1);
    tl.fromTo(beam,{xPercent:-160},{xPercent:220,duration:period,ease:'none',repeat:cycles,immediateRender:false},t0);
    tl.set(mask,{opacity:0},t1);return t1;
  };
  window.Live=Live;
})();
