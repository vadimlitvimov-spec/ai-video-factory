/**
 * LivePage 1.0 — offline pages / dimensional cards, 1080×1920 @ 30 fps.
 * Requires local gsap.min.js + live-page.css. Uses ONLY the passed paused tl.
 * Mount once, schedule methods in chronological order, register main tl once.
 *
 * const gh = LivePage.github(tl, '#repo', {
 *   shot:'assets/github/frontend-design.json', theme:'light', width:940, height:1080
 * });
 * gh.enter(0).price(.8,'2 990 ₽').cross(1.6).stamp(2.2,'БЕСПЛАТНО',{color:'#238653'});
 * // ONE accent family per instance: price→cross→stamp OR star OR code→copy.
 * // Demo prices are illustrative editorial overlays, NOT the repository's price.
 * gh.events.stamp.settled; // absolute seconds, suitable for mascot reactions
 *
 * const site = LivePage.browser(tl,'#site',{url:'mira.design',title:'Мира Орлова',
 *   theme:'template', heading:'Дизайн с характером', width:940,height:1250,
 *   projects:[{title:'Тихий свет',tag:'Предметный дизайн',art:'lamp'}, ...]});
 * site.enter(4).restyle(5,'journal').scroll(5.3,260)
 *     .field(5.6,'email','mira@studio.ru').submit(6,'error').submit(7,'ok');
 * Themes: template | journal | poster | warm. Data/fields persist across skins.
 * field names: name, email, message. submit is a scripted simulation, no network.
 * scroll(t,dy,{duration:.45}) is ABSOLUTE downward document displacement.
 *
 * LivePage.card(tl,'#skill',{kind:'skill',title:'Арена',command:'/arena',
 *   subtitle:'GitHub-проект',ordinal:'ПЕРВЫЙ',illustration:'<svg ...>...</svg>'}).enter(8);
 * // illustration: trusted local HTML/SVG or DOM node; slot is api.illustration.
 * LivePage.card(tl,'#plan',{kind:'strategy',title:'Сначала план',color:'#278959',
 *   kicker:'СТРАТЕГИЯ',body:'Задача → критерии → решение',icon:'check'}).enter(12);
 * LivePage.card(tl,'#board',{kind:'counter',label:'ОСТАЛОСЬ АГЕНТОВ',value:100})
 *     .enter(8).count(9,100,1,{duration:1.4});
 * LivePage.card(tl,'#timer',{kind:'timer',label:'ВРЕМЯ НА ПРОМПТЫ',value:0})
 *     .enter(8).timer(8.5,0,207,{duration:1.2}); // seconds, renders MM:SS
 * LivePage.card(tl,'#letters',{kind:'stack',seed:17,items:[
 *   {title:'Черновик письма',body:'Привет! ...',tag:'ещё раз'},
 *   {title:'Лучший ответ',body:'Три правки для вашего заказа',tag:'победитель'}]})
 *     .enter(8).scatter(10,{keep:1,distance:420});
 *
 * Instances expose root, rig, surface, events, end. Methods chain.
 * Events carry contact/confirmed/settled (when relevant); no hidden callbacks.
 * Geometry comes from authored constants / JSON boxes, never live layout.
 * Built-in frozen metadata: frontend-design, find-skills, superpowers,
 * impeccable, claude-mem. Original JSON remains the source of truth.
 * frontend-design has a real LIGHT companion PNG captured with obr page-shot.
 * Other sources default to their actual DARK palette; no inversion / fake UI.
 * Custom shot: LivePage.registerShot(path, {repo,image,width,height,dpr,theme,
 *   boxes:{star:{x,y,w,h}},code:{x,y,w,h},star_text}); coordinates in PNG px.
 * Or pass the obr github-page JSON as registerShot(path,json) with code added
 * to json.shots.wide.boxes.code. Images/metadata must already be local.
 * Path keys are resolved synchronously from this registry: NO fetch at render.
 * Width default 940; height is the visible top-of-page viewport, full width
 * always retained. Root positioning belongs to the assembler's CSS.
 * Text >=28px except secondary texture baked into genuine GitHub screenshots.
 * LivePage owns no scene clips, clocks, audio, or external resources.
 */
(function(){
  'use strict';
  const FROZEN = {"assets/github/frontend-design.json":{"repo":"anthropics/skills","url":"https://github.com/anthropics/skills","image":"assets/github/frontend-design-wide.png","marked":"frontend-design-wide-marked.png","width":2400,"height":3000,"css_width":800,"dpr":3,"boxes":{"repo_name":{"x":48,"y":246,"w":416,"h":96,"text":"anthropics / skills"},"star":{"x":2038,"y":558,"w":314,"h":84,"text":"Star180k (180k)"},"fork":{"x":1684,"y":558,"w":330,"h":84,"text":"Fork21.3k (21.3k)"},"readme_heading":{"x":147,"y":2757,"w":1314,"h":152,"text":"Skills"},"stars_badge":null,"about":{"x":1656,"y":861,"w":672,"h":144,"text":"Public repository for Agent Skills"}},"badges":[{"x":147,"y":2601,"w":279,"h":60,"text":"skills.sh","src":"https://skills.sh/b/anthropics/skills skills.sh"}],"star_text":"180k","fork_text":"21.3k","canonical":"anthropics/skills","theme":"dark","measuredAt":"2026-10-09T01:03:21+00:00","code":{"x":1240,"y":777,"w":324,"h":96},"light":{"repo":"anthropics/skills","url":"https://github.com/anthropics/skills","image":"assets/pages/live-skills-light-top.png","marked":"frontend-design-wide-marked.png","width":1600,"height":3600,"css_width":800,"dpr":2,"boxes":{"repo_name":{"x":32,"y":164,"w":277.3333333333333,"h":64,"text":"anthropics / skills"},"star":{"x":1358.667,"y":372,"w":209.333,"h":56},"fork":{"x":1122.6666666666667,"y":372,"w":220,"h":56,"text":"Fork21.3k (21.3k)"},"readme_heading":{"x":98,"y":1838,"w":876,"h":101.33333333333333,"text":"Skills"},"stars_badge":null,"about":{"x":1104,"y":574,"w":448,"h":96,"text":"Public repository for Agent Skills"}},"badges":[{"x":147,"y":2601,"w":279,"h":60,"text":"skills.sh","src":"https://skills.sh/b/anthropics/skills skills.sh"}],"star_text":"180k","fork_text":"21.3k","canonical":"anthropics/skills","theme":"light","measuredAt":"2026-10-09T01:03:21+00:00","code":{"x":826.667,"y":516,"w":216,"h":64}}},"assets/github/find-skills.json":{"repo":"vercel-labs/skills","url":"https://github.com/vercel-labs/skills","image":"assets/github/find-skills-wide.png","marked":"find-skills-wide-marked.png","width":2400,"height":3000,"css_width":800,"dpr":3,"boxes":{"repo_name":{"x":48,"y":246,"w":425,"h":96,"text":"vercel-labs / skills"},"star":{"x":2028,"y":558,"w":324,"h":84,"text":"Star33.4k (33.4k)"},"fork":{"x":1694,"y":558,"w":310,"h":84,"text":"Fork2.9k (2.9k)"},"readme_heading":null,"stars_badge":null,"about":{"x":1656,"y":861,"w":672,"h":144,"text":"The open agent skills tool - npx skills"}},"badges":[],"star_text":"33.4k","fork_text":"2.9k","canonical":"vercel-labs/skills","theme":"dark","measuredAt":"2026-10-09T01:03:12+00:00","code":{"x":1240,"y":777,"w":324,"h":96}},"assets/github/superpowers.json":{"repo":"obra/superpowers","url":"https://github.com/obra/superpowers","image":"assets/github/superpowers-wide.png","marked":"superpowers-wide-marked.png","width":2400,"height":3000,"css_width":800,"dpr":3,"boxes":{"repo_name":{"x":48,"y":246,"w":463,"h":96,"text":"obra / superpowers"},"star":{"x":2038,"y":558,"w":314,"h":84,"text":"Star297k (297k)"},"fork":{"x":1684,"y":558,"w":330,"h":84,"text":"Fork26.5k (26.5k)"},"readme_heading":null,"stars_badge":null,"about":{"x":1656,"y":861,"w":672,"h":216,"text":"An agentic skills framework & software development methodology that works."}},"badges":[],"star_text":"297k","fork_text":"26.5k","canonical":"obra/superpowers","theme":"dark","measuredAt":"2026-10-09T01:03:11+00:00","code":{"x":1240,"y":777,"w":324,"h":96}},"assets/github/impeccable.json":{"repo":"pbakaus/impeccable","url":"https://github.com/pbakaus/impeccable","image":"assets/github/impeccable-wide.png","marked":"impeccable-wide-marked.png","width":2400,"height":3000,"css_width":800,"dpr":3,"boxes":{"repo_name":{"x":48,"y":246,"w":505,"h":96,"text":"pbakaus / impeccable"},"star":{"x":2028,"y":558,"w":324,"h":84,"text":"Star78.7k (78.7k)"},"fork":{"x":1694,"y":558,"w":310,"h":84,"text":"Fork4.7k (4.7k)"},"readme_heading":null,"stars_badge":null,"about":{"x":1656,"y":861,"w":672,"h":216,"text":"The design language that makes your AI harness better at design."}},"badges":[],"star_text":"78.7k","fork_text":"4.7k","canonical":"pbakaus/impeccable","theme":"dark","measuredAt":"2026-10-09T01:03:11+00:00","code":{"x":1240,"y":777,"w":324,"h":96}},"assets/github/claude-mem.json":{"repo":"thedotmack/claude-mem","url":"https://github.com/thedotmack/claude-mem","image":"assets/github/claude-mem-wide.png","marked":"claude-mem-wide-marked.png","width":2400,"height":3000,"css_width":800,"dpr":3,"boxes":{"repo_name":{"x":48,"y":246,"w":579,"h":96,"text":"thedotmack / claude-mem"},"star":{"x":2028,"y":558,"w":324,"h":84,"text":"Star98.5k (98.5k)"},"fork":{"x":1694,"y":558,"w":310,"h":84,"text":"Fork8.6k (8.6k)"},"readme_heading":null,"stars_badge":null,"about":{"x":1656,"y":861,"w":672,"h":720,"text":"Persistent Context Across Sessions for Every Agent – Captures everything your ag"}},"badges":[],"star_text":"98.5k","fork_text":"8.6k","canonical":"thedotmack/claude-mem","theme":"dark","measuredAt":"2026-10-09T01:03:12+00:00","code":{"x":1240,"y":777,"w":324,"h":96}}};
  const mounted = new WeakSet();
  const $ = s => typeof s === 'string' ? document.querySelector(s) : s;
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const finite = (v,name) => { if(!Number.isFinite(v)) throw new Error('LivePage: '+name+' must be finite'); return v; };
  function local(p){
    if(typeof p!=='string'||!p||/^(?:[a-z]+:|\/\/)/i.test(p))throw new Error('LivePage: local asset path required');
    return p;
  }
  function node(tag,cls,html){ const el=document.createElement(tag); el.className=cls||''; if(html!=null)el.innerHTML=html; return el; }
  function svg(path){return '<svg viewBox="0 0 48 48" fill="none" aria-hidden="true">'+path+'</svg>';}
  const icons={
    check:svg('<circle cx="24" cy="24" r="18" stroke="currentColor" stroke-width="3"/><path d="m14 24 7 7 14-15" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'),
    plan:svg('<rect x="10" y="5" width="28" height="38" rx="4" stroke="currentColor" stroke-width="3"/><path d="M17 16h14M17 24h14M17 32h9" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>'),
    scale:svg('<path d="M24 6v35M9 15h30M10 16l-7 14h14L10 16ZM38 16l-7 14h14l-7-14ZM16 41h16" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>'),
    timer:svg('<circle cx="24" cy="27" r="17" stroke="currentColor" stroke-width="3"/><path d="M24 2v7M18 2h12M36 11l4-4M24 27l7-10" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>')
  };
  function mount(tl,sel,o,kind){
    if(!tl||typeof tl.fromTo!=='function'||!tl.paused())throw new Error('LivePage: pass a paused GSAP timeline');
    const root=$(sel);if(!root)throw new Error('LivePage: target missing: '+sel);
    if(root.classList.contains('clip'))throw new Error('LivePage: mount inside a .clip, never on the clip');
    if(mounted.has(root))throw new Error('LivePage: mount target once');
    mounted.add(root);root.classList.add('lp-host','lp-'+kind);
    const width=finite(o.width||940,'width');
    root.style.width=width+'px';
    const rig=node('div','lp-rig'),surface=node('div','lp-surface');
    rig.appendChild(surface);root.appendChild(rig);
    const api={root,rig,surface,width,events:{},end:0};
    api.event=(name,t,extra={})=>{ api.events[name]=Object.assign({start:t,settled:t},extra);api.end=Math.max(api.end,api.events[name].settled); };
    api.enter=function(t,opt={}){
      finite(t,'time');const d=opt.duration||.42;
      tl.fromTo(rig,{opacity:0,y:46,scale:.94,rotationX:6,rotationY:-4,rotation:-1.4},
        {opacity:1,y:0,scale:1,rotationX:0,rotationY:0,rotation:0,duration:d,ease:'power3.out',immediateRender:false},t);
      api.event('enter',t,{settled:t+d});return api;
    };
    return api;
  }
  function chrome(title,url){
    return '<div class="lp-chrome"><div class="lp-traffic"><i></i><i></i><i></i></div>'+
      '<div class="lp-tab">'+esc(title)+'</div><span class="lp-chrome-tools">↗ ＋</span>'+
      '<div class="lp-address"><span>↔</span><span class="lp-lock">▣</span>'+esc(url)+'</div></div>';
  }
  function press(tl,targets,t){
    tl.fromTo(targets,{scale:1},{scale:.94,duration:.067,ease:'power1.in',immediateRender:false},t);
    tl.fromTo(targets,{scale:.94},{scale:1,duration:.17,ease:'power2.out',immediateRender:false},t+.067);
  }
  function normalize(key,data){
    if(!data.shots)return Object.assign({},data,{image:local(data.image)});
    const s=data.shots.wide;if(!s)throw new Error('LivePage: desktop wide shot required');
    const dir=key.slice(0,key.lastIndexOf('/')+1);
    return Object.assign({repo:data.repo||s.canonical,url:data.url,theme:'dark'},s,{
      image:local(dir+s.image),code:s.boxes.code||data.code});
  }
  const LivePage={
    version:'1.0.0',
    registerShot(key,data){local(key);FROZEN[key]=normalize(key,data);return LivePage;},
    github(tl,sel,o={}){
      const original=o.data?normalize(o.shot||'assets/github/custom.json',o.data):FROZEN[o.shot||'assets/github/frontend-design.json'];
      if(!original)throw new Error('LivePage.github: registerShot() before using '+o.shot);
      const shot=o.theme==='light'&&original.light?original.light:original;
      if(o.theme==='light'&&shot.theme!=='light')throw new Error('LivePage.github: this shot needs a real light capture');
      const api=mount(tl,sel,o,'github'),W=api.width,H=o.height||1175,s=W/shot.width;
      api.root.style.height=(H+90)+'px';api.surface.style.height=(H+90)+'px';
      api.surface.classList.add('lp-gh-'+(shot.theme||'dark'));
      api.surface.innerHTML=chrome(shot.repo,(shot.url||'https://github.com/'+shot.repo).replace('https://',''));
      const viewport=node('div','lp-gh-viewport');viewport.style.height=H+'px';
      const img=node('img','lp-gh-shot');img.src=local(shot.image);img.alt='GitHub: '+shot.repo;
      img.style.width=W+'px';img.style.height=(shot.height*s)+'px';
      // A real tall source is deliberately clipped to the repository's complete upper fold.
      img.setAttribute('data-layout-allow-overflow','true');
      viewport.appendChild(img);api.surface.appendChild(viewport);
      const accents=node('div','lp-gh-accents');viewport.appendChild(accents);
      api.image=img;api.shot=shot;
      let accent=null,priced=false,opened=false;
      function choose(which){if(accent&&accent!==which)throw new Error('LivePage.github: choose ONE accent family per page');accent=which;}
      const price=node('div','lp-price','<span class="lp-price-value"></span><i class="lp-price-strike"></i>');
      const stamp=node('div','lp-stamp');price.style.top=(H-148)+'px';stamp.style.top=(H-156)+'px';
      accents.append(price,stamp);
      const cursor=node('div','lp-pointer',svg('<path d="M3 2v35l10-10 9 17 8-4-9-16h16L3 2Z" fill="#101214" stroke="#fff" stroke-width="3" stroke-linejoin="round"/>'));
      accents.appendChild(cursor);
      const c=shot.code||(shot.boxes&&shot.boxes.code);
      const codeBox=c?{x:c.x*s,y:c.y*s,w:c.w*s,h:c.h*s}:null;
      const code=node('div','lp-code-target','<span>Code ⌄</span>');
      if(codeBox)Object.assign(code.style,{left:codeBox.x+'px',top:codeBox.y+'px',width:codeBox.w+'px',height:codeBox.h+'px'});
      accents.appendChild(code);
      const menu=node('div','lp-clone-menu','<div class="lp-clone-heading">Local <span>⌕</span></div><div class="lp-clone-tabs"><b>HTTPS</b><span>SSH</span><span>GitHub CLI</span></div><p>Clone with HTTPS</p><div class="lp-clone-row"><div class="lp-clone-url">'+esc('https://github.com/'+shot.repo+'.git')+'</div><div class="lp-copy-button">▢</div></div><div class="lp-clone-foot">Open with GitHub Desktop ↗</div><div class="lp-copied">✓ Copied!</div>');
      const menuW=Math.min(840,W-40);
      const mx=codeBox?Math.max(20,codeBox.x+codeBox.w-menuW):20,my=codeBox?codeBox.y+codeBox.h+10:300;
      Object.assign(menu.style,{left:mx+'px',top:my+'px',width:menuW+'px'});
      accents.appendChild(menu);
      tl.set([price,stamp,cursor,code,menu],{opacity:0},0);
      tl.set(price.querySelector('i'),{scaleX:0},0);
      tl.set(menu.querySelector('.lp-copied'),{opacity:0},0);
      api.price=function(t,text){
        choose('cost');if(priced)throw new Error('LivePage.github: price once per instance');priced=true;
        price.querySelector('span').textContent=String(text);
        tl.fromTo(price,{opacity:0,y:24,scale:.9,rotation:-6},{opacity:1,y:0,scale:1,rotation:-6,duration:.28,ease:'power3.out',immediateRender:false},t);
        api.event('price',t,{settled:t+.28});return api;
      };
      api.cross=function(t){
        choose('cost');if(!priced)throw new Error('LivePage.github: cross requires price');
        tl.fromTo(price.querySelector('i'),{scaleX:0},{scaleX:1,duration:.23,ease:'power2.out',immediateRender:false},t);
        api.event('cross',t,{settled:t+.23});return api;
      };
      api.stamp=function(t,text,opt={}){
        choose('cost');stamp.textContent=String(text);stamp.style.backgroundColor=opt.color||'#25864c';
        tl.fromTo(stamp,{opacity:0,scale:1.36,y:-36,rotation:-7},{opacity:1,scale:1,y:0,rotation:-7,duration:.25,ease:'power3.out',immediateRender:false},t);
        tl.to(price,{opacity:0,duration:.12,ease:'none'},t);
        tl.fromTo(api.rig,{y:0},{y:6,duration:.06,yoyo:true,repeat:1,ease:'power1.inOut',immediateRender:false},t+.08);
        api.event('stamp',t,{contact:t+.08,confirmed:t+.12,settled:t+.3});return api;
      };
      api.star=function(t){
        choose('star');const b=shot.boxes&&shot.boxes.star;if(!b)throw new Error('LivePage.github: star box missing');
        const x=b.x*s,y=b.y*s,w=b.w*s,h=b.h*s;
        const patch=node('div','lp-star-patch');
        Object.assign(patch.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
        const copy=node('img','lp-star-image');copy.setAttribute('data-layout-allow-overflow','true');copy.src=img.src;copy.alt='';copy.style.width=W+'px';
        copy.style.height=(shot.height*s)+'px';copy.style.left=-x+'px';copy.style.top=-y+'px';
        patch.appendChild(copy);accents.appendChild(patch);
        tl.set(patch,{opacity:0},0);tl.set(patch,{opacity:1},t);
        tl.fromTo(patch,{scale:1,boxShadow:'0 0 0 0px rgba(48,155,93,0)'},{scale:1.13,boxShadow:'0 0 0 7px rgba(48,155,93,.20)',duration:.13,ease:'power2.out',immediateRender:false},t);
        tl.to(patch,{scale:1,boxShadow:'0 0 0 0px rgba(48,155,93,0)',duration:.3,ease:'power2.out'},t+.13);
        api.event('star',t,{settled:t+.43});return api;
      };
      api.click=function(t,target){
        if(target!=='code')throw new Error('LivePage.github: supported click target is code');
        if(!codeBox)throw new Error('LivePage.github: supply code box in PNG coordinates');
        choose('clone');opened=true;
        tl.set(code,{opacity:1},t);
        tl.fromTo(cursor,{opacity:0,x:W*.83,y:codeBox.y+150},{opacity:1,x:codeBox.x+codeBox.w*.65,y:codeBox.y+codeBox.h*.52,duration:.32,ease:'power2.inOut',immediateRender:false},t);
        press(tl,[cursor,code],t+.32);
        tl.fromTo(menu,{opacity:0,y:-14,scale:.98},{opacity:1,y:0,scale:1,duration:.2,ease:'power3.out',immediateRender:false},t+.39);
        api.event('click',t,{contact:t+.32,confirmed:t+.39,settled:t+.59});return api;
      };
      api.copy=function(t){
        if(!opened)throw new Error('LivePage.github: copy requires click(code)');
        choose('clone');
        const btn=menu.querySelector('.lp-copy-button'),cx=mx+menuW-40,cy=my+215;
        tl.to(cursor,{x:cx,y:cy,duration:.32,ease:'power2.inOut'},t);
        press(tl,[cursor,btn],t+.32);
        tl.set(menu.querySelector('.lp-clone-url'),{backgroundColor:'#d9e7ff',color:'#155aab'},t+.34);
        tl.fromTo(menu.querySelector('.lp-copied'),{opacity:0,y:6},{opacity:1,y:0,duration:.16,ease:'power2.out',immediateRender:false},t+.41);
        tl.to(cursor,{x:cx+65,y:cy+100,duration:.3,ease:'power2.out'},t+.55);
        api.event('copy',t,{contact:t+.32,confirmed:t+.41,settled:t+.85});return api;
      };
      return api;
    },
    browser(tl,sel,o={}){
      const api=mount(tl,sel,o,'browser'),W=api.width,H=o.height||1250;
      api.root.style.height=H+'px';api.surface.style.height=H+'px';
      api.surface.innerHTML=chrome(o.title||'Мира Орлова',o.url||'mira.design');
      const viewport=node('div','lp-site-viewport');api.surface.appendChild(viewport);
      const themes=['template','journal','poster','warm'],layers={};
      const projects=o.projects||[
        {title:'Тихий свет',tag:'Предметный дизайн',art:'lamp'},
        {title:'Система форм',tag:'Визуальная айдентика',art:'orbit'},
        {title:'Дом у моря',tag:'Пространство',art:'room'}
      ];
      if(projects.length<3)throw new Error('LivePage.browser: provide at least three projects');
      const title=o.title||'Мира Орлова',heading=o.heading||'Дизайн с характером';
      themes.forEach(theme=>{
        const page=node('div','lp-page lp-theme-'+theme);
        // These full pages intentionally overlap during a theme crossfade and leave the
        // viewport during scrolling; the browser mask defines their visible rectangle.
        ['overflow','occlusion'].forEach(flag=>page.setAttribute('data-layout-allow-'+flag,'true'));
        page.style.width=W+'px';
        page.innerHTML='<nav class="lp-site-nav"><b>'+esc(title)+'</b><span>Работы &nbsp; О студии &nbsp; Контакт ↗</span></nav>'+
          '<section class="lp-site-hero"><div class="lp-hero-copy"><div class="lp-eyebrow">НЕЗАВИСИМЫЙ ДИЗАЙНЕР · МОСКВА</div><h1>'+esc(heading)+'</h1><p>Бренды, предметы и пространства, которые хочется рассматривать.</p><div class="lp-hero-note"><i></i> Открыта к новым проектам</div></div><div class="lp-hero-art"><div class="lp-art-arch"></div><div class="lp-art-orb"></div><div class="lp-art-plinth"></div><span>EST. 2024</span></div></section>'+
          '<div class="lp-section-line"><b>Избранные работы</b><span>2024 — 2026 / 03</span></div>'+
          '<div class="lp-project-grid">'+projects.slice(0,3).map((p,i)=>'<article class="lp-project lp-project-'+i+'"><div class="lp-project-art lp-art-'+esc(['lamp','orbit','room'].includes(p.art)?p.art:['lamp','orbit','room'][i])+'"><i class="lp-art-shape"></i><i class="lp-art-detail"></i><span>0'+(i+1)+'</span></div><div class="lp-project-meta"><h2>'+esc(p.title)+'</h2><p>'+esc(p.tag)+'</p></div></article>').join('')+'</div>'+
          '<section class="lp-site-contact"><div class="lp-contact-head"><h2>Давайте создадим что-то своё.</h2><p>Коротко расскажите о проекте.</p></div><div class="lp-form-grid"><label class="lp-field"><span>ВАШЕ ИМЯ</span><div data-field="name">Алексей</div></label><label class="lp-field"><span>EMAIL</span><div data-field="email">hello@studio</div></label><label class="lp-field lp-message"><span>О ПРОЕКТЕ</span><div data-field="message">Нужен сайт для новой коллекции.</div></label></div><div class="lp-form-bottom"><div class="lp-form-feedback"><span class="lp-feedback-idle">Отвечу в течение рабочего дня</span><span class="lp-feedback-error">! Укажите полный email</span><span class="lp-feedback-ok">✓ Спасибо! Заявка отправлена</span></div><div class="lp-submit"><span class="lp-submit-idle">Отправить ↗</span><span class="lp-submit-pending">Отправляю…</span><span class="lp-submit-ok">Отправлено ✓</span></div></div></section>'+
          '<footer class="lp-site-footer"><b>'+esc(title)+'</b><span>© 2026 &nbsp; Telegram ↗ &nbsp; Behance ↗</span></footer>';
        page.style.opacity=theme===(o.theme||'template')?'1':'0';
        page.dataset.submit='idle';
        page.querySelectorAll('.lp-field').forEach(field=>field.dataset.focus='false');
        viewport.appendChild(page);layers[theme]=page;
      });
      let current=o.theme||'template',scroll=0;
      if(!layers[current])throw new Error('LivePage.browser: unknown theme');
      api.layers=layers;api.viewport=viewport;
      api.restyle=function(t,theme,opt={}){
        if(!layers[theme])throw new Error('LivePage.browser: unknown theme '+theme);
        if(theme===current)return api;
        const d=opt.duration||.32;
        // Exempt only the crossfade interval: two complete versions dissolve together.
        const dissolving=[layers[current],layers[theme]].flatMap(page=>Array.from(page.querySelectorAll('b,span,h1,h2,p,.lp-eyebrow,[data-field]')));
        tl.set(dissolving,{attr:{'data-layout-allow-overlap':'true'}},t);
        tl.set(dissolving,{attr:{'data-layout-allow-overlap':'false'}},t+d);
        tl.fromTo(layers[current],{opacity:1},{opacity:0,duration:d,ease:'power2.inOut',immediateRender:false},t);
        tl.fromTo(layers[theme],{opacity:0},{opacity:1,duration:d,ease:'power2.inOut',immediateRender:false},t);
        current=theme;api.event('restyle',t,{settled:t+d});return api;
      };
      api.scroll=function(t,dy,opt={}){
        finite(dy,'scroll');const to=Math.max(0,Math.min(dy,1740-(H-90))),d=opt.duration||.4;
        tl.fromTo(Object.values(layers),{y:-scroll},{y:-to,duration:d,ease:'power2.inOut',immediateRender:false},t);
        scroll=to;api.event('scroll',t,{settled:t+d});return api;
      };
      api.field=function(t,name,value,opt={}){
        if(!['name','email','message'].includes(name))throw new Error('LivePage.browser: unsupported field '+name);
        const els=Object.values(layers).map(l=>l.querySelector('[data-field="'+name+'"]'));
        const chars=Array.from(String(value)),d=opt.duration==null?.28:opt.duration;
        const holders=els.map(e=>e.parentElement);
        tl.set(holders,{attr:{'data-focus':'true'}},t);
        tl.set(els,{textContent:''},t);
        chars.forEach((c,i)=>tl.set(els,{textContent:chars.slice(0,i+1).join('')},t+d*(i+1)/Math.max(1,chars.length)));
        tl.set(holders,{attr:{'data-focus':'false'}},t+d+.12);
        api.event('field',t,{settled:t+d+.12});return api;
      };
      api.submit=function(t,result,opt={}){
        if(!['ok','error'].includes(result))throw new Error('LivePage.browser: submit expects ok or error');
        const pages=Object.values(layers),buttons=pages.map(p=>p.querySelector('.lp-submit'));
        const delay=opt.delay==null?.28:opt.delay;
        press(tl,buttons,t);tl.set(pages,{attr:{'data-submit':'pending'}},t+.067);
        tl.set(pages,{attr:{'data-submit':result}},t+delay);
        if(result==='error'){
          const fields=pages.map(p=>p.querySelector('[data-field="email"]').parentElement);
          tl.fromTo(fields,{x:0},{x:8,duration:.05,yoyo:true,repeat:3,ease:'none',immediateRender:false},t+delay);
        }else{
          const heads=pages.map(p=>p.querySelector('.lp-feedback-ok'));
          tl.fromTo(heads,{opacity:0,y:9},{opacity:1,y:0,duration:.22,ease:'power2.out',immediateRender:false},t+delay);
        }
        api.event('submit',t,{contact:t+.067,confirmed:t+delay,settled:t+delay+.25});return api;
      };
      return api;
    },
    card(tl,sel,o={}){
      const kind=o.kind||'skill';
      if(!['skill','strategy','counter','timer','stack','document'].includes(kind))throw new Error('LivePage.card: unknown kind');
      const api=mount(tl,sel,Object.assign({width:kind==='strategy'?280:860},o),'card');
      api.root.classList.add('lp-card-'+kind);
      const W=api.width;
      if(kind==='skill'){
        api.root.style.height='440px';api.surface.style.height='440px';
        api.surface.innerHTML='<div class="lp-skill-art"><div class="lp-skill-sun"></div><div class="lp-illustration"></div></div><div class="lp-skill-copy"><div class="lp-command">'+esc(o.command||'/arena')+'</div><h2>'+esc(o.title||'Арена')+'</h2><div class="lp-skill-sub"><span>◉</span>'+esc(o.subtitle||'GitHub-проект')+'</div><div class="lp-skill-meta"><i></i> Open source · local first</div></div>';
        api.surface.querySelector('.lp-skill-sun').setAttribute('data-layout-allow-overflow','true');
        api.illustration=api.surface.querySelector('.lp-illustration');
        if(o.illustration&&typeof o.illustration==='object')api.illustration.appendChild(o.illustration);
        else api.illustration.innerHTML=o.illustration||icons.plan;
        if(o.ordinal){const ord=node('div','lp-ordinal',esc(o.ordinal));api.root.appendChild(ord);}
      }else if(kind==='strategy'){
        const color=o.color||'#278959';api.root.style.height='350px';api.surface.style.height='350px';api.surface.style.setProperty('--lp-strategy',color);
        api.surface.innerHTML='<div class="lp-strategy-head">'+esc(o.kicker||'СТРАТЕГИЯ')+'</div><div class="lp-strategy-icon">'+(icons[o.icon]||icons.check)+'</div><h2>'+esc(o.title||'Сначала план')+'</h2><p>'+esc(o.body||'Цель → критерии → решение')+'</p><div class="lp-strategy-foot">'+esc(o.meta||'01 / Подход')+'</div>';
      }else if(kind==='counter'||kind==='timer'){
        const timer=kind==='timer';api.root.style.height=(timer?190:290)+'px';api.surface.style.height=(timer?190:290)+'px';
        api.surface.innerHTML=(timer?'<div class="lp-timer-icon">'+icons.timer+'</div>':'<i class="lp-board-screw a"></i><i class="lp-board-screw b"></i>')+'<div class="lp-board-label">'+esc(o.label||(timer?'ВРЕМЯ НА ПРОМПТЫ':'ОСТАЛОСЬ АГЕНТОВ'))+'</div><div class="lp-board-number">'+(timer?formatTime(o.value||0):esc(o.value==null?100:o.value))+'</div><div class="lp-board-rail"><i></i></div>';
        const number=api.surface.querySelector('.lp-board-number'),fill=api.surface.querySelector('.lp-board-rail i');
        const initial=o.value==null?(timer?0:100):Number(o.value);
        tl.set(fill,{scaleX:timer?0:(initial===0?0:1)},0);
        function ticks(t,from,to,opt,isTimer){
          finite(from,'from');finite(to,'to');const d=opt.duration||1.2,n=Math.max(1,Math.ceil(d*30));
          for(let i=0;i<=n;i++){const p=i/n,q=opt.linear?p:1-Math.pow(1-p,2),v=from+(to-from)*q;
            tl.set(number,{textContent:isTimer?formatTime(v):String(Math.round(v))},t+d*p);
            const level=isTimer?(from===to?1:(v-from)/(to-from)):Math.abs(Math.round(v))/Math.max(1,Math.abs(from),Math.abs(to));
            tl.set(fill,{scaleX:Math.max(0,Math.min(1,level))},t+d*p);
          }
          tl.fromTo(number,{scale:.94},{scale:1,duration:d,ease:'power2.out',immediateRender:false},t);
          api.event(isTimer?'timer':'count',t,{confirmed:t+d,settled:t+d+.1});return api;
        }
        api.count=(t,from,to,opt={})=>ticks(t,from,to,opt,false);
        api.timer=(t,from,to,opt={})=>ticks(t,from,to,opt,true);
      }else if(kind==='stack'||kind==='document'){
        const items=o.items||(kind==='document'?[{title:o.title||'plan.md',body:o.body||'Задача, критерии и план проверки.',tag:o.tag||'документ'}]:[
          {title:'Письмо клиенту',body:'Привет! Хотите вырасти в десять раз…',tag:'черновик 01'},
          {title:'Ещё одна версия',body:'Коротко о нашей компании и опыте…',tag:'черновик 02'},
          {title:'Лучший ответ',body:'Три правки для вашего оформления заказа.',tag:'победитель'}]);
        if(!items.length)throw new Error('LivePage.card: stack needs documents');
        api.root.style.height='290px';api.surface.classList.add('lp-stack-base');api.surface.style.height='290px';
        const papers=items.map((item,i)=>{
          const paper=node('div','lp-paper','<div class="lp-paper-top"><div class="lp-traffic"><i></i><i></i><i></i></div><span>'+esc(item.tag||'черновик')+'</span></div><div class="lp-paper-person"><div class="lp-avatar">'+esc((item.author||'Мира').slice(0,1))+'</div><div><b>'+esc(item.author||'Мира Орлова')+'</b><span>'+esc(item.time||'Сегодня, 12:42')+'</span></div><i>↗</i></div><h2>'+esc(item.title)+'</h2><p>'+esc(item.body)+'</p><div class="lp-paper-foot">'+esc(item.file||'draft-'+String(i+1).padStart(2,'0')+'.md')+'<span>✓ сохранено</span></div>');
          // Occluded sheets and flying sheets are intentional; their own text stays intact.
          ['overlap','overflow','occlusion'].forEach(flag=>paper.setAttribute('data-layout-allow-'+flag,'true'));
          paper.querySelectorAll('*').forEach(part=>{
            part.setAttribute('data-layout-allow-overlap','true');
            part.setAttribute('data-layout-allow-occlusion','true');
          });
          paper.style.zIndex=i+1;api.surface.appendChild(paper);
          const depth=items.length-1-i;
          tl.set(paper,{x:depth*13,y:-depth*18,rotation:depth===0?0:(depth%2?-3:2),scale:1-depth*.025},0);
          return paper;
        });
        api.papers=papers;
        api.scatter=function(t,opt={}){
          const random=rng(opt.seed==null?(o.seed==null?17:o.seed):opt.seed),keep=opt.keep==null?papers.length-1:opt.keep;
          if(keep<0||keep>=papers.length)throw new Error('LivePage.card: invalid keep index');
          papers.forEach((p,i)=>{
            const depth=items.length-1-i,initial={x:depth*13,y:-depth*18,rotation:depth===0?0:(depth%2?-3:2),scale:1-depth*.025};
            if(i===keep){tl.fromTo(p,initial,{x:0,y:0,rotation:0,scale:1,duration:.48,ease:'power3.out',immediateRender:false},t+.05);return;}
            const dir=i%2?-1:1,x=dir*((opt.distance||420)*(1+random()*.35)),y=(i%2?-1:1)*(120+random()*130),rot=dir*(13+random()*16);
            tl.fromTo(p,initial,{x:x*.7,y:y-100,rotation:rot*.65,scale:.91,duration:.24,ease:'power2.out',immediateRender:false},t+i*.045);
            tl.to(p,{x,y:y+70,rotation:rot,scale:.84,opacity:0,duration:.45,ease:'power2.in'},t+.24+i*.045);
          });
          api.event('scatter',t,{release:t+.12,land:t+.53,settled:t+.69+papers.length*.045});return api;
        };
      }
      return api;
    }
  };
  function formatTime(v){const sec=Math.max(0,Math.round(v));return String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0');}
  function rng(seed){let v=seed>>>0;return()=>{v=(Math.imul(v,1664525)+1013904223)>>>0;return v/4294967296;};}
  window.LivePage=LivePage;
})();
