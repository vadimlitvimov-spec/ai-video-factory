/**
 * CRAB 1.0 — Claude pixel rig, HyperFrames + GSAP. Load gsap.min.js, then crab.js.
 * Drawing: approved Mascot 2.0, 20 × 16 grid pixels, coral #d97757.
 *
 * const tl = gsap.timeline({paused:true});
 * const c = Crab(tl, '#c1', {x:300,y:700,px:20,color:'coral',view:'front'});
 * c.view(0.4,'side-r',0.6).face(1,'happy').pose(1.2,'sit',0.2);
 * c.hold(1.2,'keyboard','r').claw(1.5,'r','grip');
 * c.view(2,'front',0.5).moveTo(2.6,480,800,0.8,{gait:'run'});
 * c.do(3.6,'jab',{side:'r',dur:0.45});
 *
 * BUILD-TIME schedulers; call in chronological order per actor/channel. All methods
 * return c. Times/durations are seconds; x/y are host top-left in parent pixels.
 * No timer, playback callback, random value, render-time DOM mutation, or own timeline.
 * Do not overlap view transitions or two actions owning the same part.
 * c.view(t,front|side-l|side-r|back|34-l|34-r,dur=.36)
 * c.face(t,normal|blink|happy|surprise|angry|tired|closed|dead|hearts)
 * c.claw(t,l|r,down|raised|punch|grip|open,dur=.16)
 * c.legs(t,stand|step|run|crouch|air|sit,dur=.16)
 * c.pose(t,stand|crouch|jump|punch|block|fall|supine|sit|headstand|victory,dur=.25)
 * c.moveTo(t,x,y,dur=.6,{gait:walk|run|hop|none,ease:'none'})
 * c.rotate(t,degrees,dur=.25) — separate pivot, accumulates with pose rotation.
 * c.squash(t,k,dur=.12) — scaleY=k, scaleX=1/k; restore with k=1.
 * c.hold(t,prop,l|r|head) replaces this slot; c.hold(t,null,slot) clears it.
 * c.say(t,text,dur=1.1); c.show(t); c.hide(t); c.color(t,color,dur=0)
 * Palette: coral blue purple green yellow red teal pink, or CSS hex.
 * Props (old): sword shield crown envelope box wrench pencil brush key magnifier
 *   cursor hat book flag.
 * Props (new): laptop keyboard trophy barbell skate rocket hammer coffee pointer
 *   dumbbell. Russian aliases, plus skateboard/cup/paintbrush, also accepted.
 *
 * Joint hierarchy exposed for action authors (all nodes are HTML divs):
 * c.el (world position) > c.parts.rotation > c.parts.gait > c.rig (pose) > c.parts.squash >
 * c.parts.body (body + c.parts.eyes + mouth + anchors.head),
 * c.parts.claws.l/r (motion, carry anchors.l/r), c.parts.legs[0..3].
 * Layout wrappers move joints during a turn; tween motion nodes only.
 * c.anchors contains sized 1px attachment divs in local grid coordinates.
 * Props are nested in anchors and follow every joint/view/pose/rotation/move.
 * c.parts.legLayouts / clawLayouts are view-owned, c.parts.bodySprites view-owned.
 * Body node includes eyes/head; eye expressions and limb sprites are prebuilt.
 * Front has the exact two square eyes and four legs; side has one visible eye,
 * four staggered legs and near/far claws. Back has shell seams and no eyes.
 *
 * Extension (assets/crab-actions/jab.js, load after crab.js, before scheduling):
 * Crab.action('jab', (c,t,o={}) => {
 *   const d=o.dur||.45, s=o.side||'r';
 *   c.claw(t,s,'raised',d*.25).claw(t+d*.25,s,'punch',d*.2)
 *    .claw(t+d*.45,s,'down',d*.55);
 * });
 * c.do(4,'jab',{side:'l'});
 * Callback executes ONCE while authoring; append only tl.set/fromTo/to.
 * Direct custom tween: c.tl.to(c.parts.claws.r,{rotation:-25,duration:.1},4);
 * Export: window.Crab; no mascot.js dependency, no CSS file required.
 */
(function(global) {
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  const COLORS={coral:'#d97757',blue:'#5a91e5',purple:'#a462d6',green:'#54be78',yellow:'#e9ba4c',red:'#e25b64',teal:'#48c1b7',pink:'#df75ae'};
  const INK={o:'currentColor',k:'#24232c',w:'#fff8e8',s:'#b4c4d3',l:'#eaf5ff',b:'#80513a',r:'#b87f52',g:'#f2c64c',h:'#ffe99a',d:'#ac7923',c:'#dc705c',p:'#a874d8',t:'#55beb2',f:'#a32946',n:'#515079',u:'#719eee'};
  const VIEWS=['front','34-r','side-r','back','side-l','34-l'];
  const EXP=['normal','blink','happy','surprise','angry','tired','closed','dead','hearts'];
  const CLAWS=['down','raised','punch','grip','open'];
  const LEGSTATES=['stand','step','run','crouch','air','sit'];
  const POSES=['stand','crouch','jump','punch','block','fall','supine','sit','headstand','victory'];
  const ACTIONS=new Map();
  const repeat=(row,n)=>Array.from({length:n},()=>row);
  const mirror=rows=>rows.map(r=>[...r].reverse().join(''));
  // Six painted views. No negative scaleX or 3D flip is used for direction.
  const BODY={
    front:repeat('..oooooooooooooooo..',12),
    '34-r':['....oooooooooooo....','....oooooooooooooo..',...repeat('....oooooooooooooo..',8),'....oooooooooooooo..','....oooooooooooo....'],
    'side-r':['.......ooooooo......','......oooooooo......',...repeat('......oooooooo......',9),'.......ooooooo......'],
    back:repeat('..oooooooooooooooo..',12)
  };
  BODY['34-l']=mirror(BODY['34-r']); BODY['side-l']=mirror(BODY['side-r']);
  const SHELL={back:['....................','....................','....................','....................','....................','....k..........k....','....k..........k....','.....kkkkkkkkkk.....','....................','....................','....................','....................'],
    '34-r':repeat('...............k....',12),'side-r':repeat('......k.............',12)};
  SHELL['34-l']=mirror(SHELL['34-r']); SHELL['side-l']=mirror(SHELL['side-r']);
  const EYES={
    normal:['....','....','.kk.','.kk.','....','....'],
    blink:['....','....','....','kkkk','....','....'],
    happy:['....','.kk.','k..k','....','....','....'],
    surprise:['.ww.','wkkw','wkkw','wkkw','.ww.','....'],
    angry:['kk..','.kk.','..kk','.kk.','....','....'],
    tired:['....','kkkk','....','.kk.','....','....'],
    closed:['....','....','....','kkkk','....','....'],
    dead:['k..k','.kk.','.kk.','k..k','....','....'],
    hearts:['.f.f.','fffff','fffff','.fff.','..f..','.....']
  };
  const CLART={
    down:['oo','oo','oo','oo','oo','oo'],
    raised:['oo.oo','oo.oo','ooooo','.ooo.','..oo.','..oo.'],
    punch:['......','oooooo','oooooo','oooooo','......','......'],
    grip:['.oooo','oo..o','ooooo','.ooo.','..oo.','..oo.'],
    open:['oo...oo','oo...oo','ooo.ooo','.ooooo.','..ooo..','...oo..']
  };
  const LEGART={
    stand:['oo..','oo..','oo..','oo..'],
    step:['oo..','.oo.','.oo.','..oo'],
    run:['oo...','.oo..','..oo.','...oo'],
    crouch:['oooo','..oo','..oo','....'],
    air:['oo..','ooo.','.ooo','..oo'],
    sit:['oo...','ooooo','.....','.....']
  };
  const LAYOUT={
    front:{cl:[[0,4],[18,4]],legs:[[2,12],[6,12],[12,12],[16,12]],eyes:[[3,0,1],[13,0,1]],head:[10,0],depth:[3,3]},
    '34-r':{cl:[[3,4],[16,4]],legs:[[5,12],[8,12],[12,12],[15,12]],eyes:[[9,0,1],[14,0,.75]],head:[10,0],depth:[0,3]},
    'side-r':{cl:[[7,4],[12,4]],legs:[[6,12],[8,12],[10,12],[12,12]],eyes:[[10,0,1]],head:[10,0],depth:[0,3]},
    back:{cl:[[18,4],[0,4]],legs:[[16,12],[12,12],[6,12],[2,12]],eyes:[],head:[10,0],depth:[0,0]},
    'side-l':{cl:[[6,4],[11,4]],legs:[[6,12],[8,12],[10,12],[11,12]],eyes:[[6,0,1]],head:[10,0],depth:[3,0]},
    '34-l':{cl:[[2,4],[15,4]],legs:[[3,12],[6,12],[10,12],[13,12]],eyes:[[2,0,.75],[7,0,1]],head:[10,0],depth:[3,0]}
  };
  const PROPS={
    sword:{grip:[3,12],rows:['...l...','..lsl..','..lsl..','..lsl..','..lsl..','..lsl..','..lsl..','..lsl..','..lsl..','..lsl..','.ggggg.','...b...','...b...','...d...']},
    shield:{grip:[3,4],rows:['.sssss.','skwwwks','skwkwks','skwwwks','skkkkks','skwwwks','.skwks.','..sss..']},
    crown:{slot:'head',grip:[6,7],rows:['g....gg....g','gh..ghhg..hg','ghgghhhhgghg','ghhhhhhhhhhg','gggggggggggg','.gcpggupcg.','.ggggggggg.']},
    envelope:{grip:[1,4],rows:['kkkkkkkkkkkk','kwwwwwwwwwwk','kwkwwwwwwkwk','kwwkwwwwkwwk','kwwwkkkkwwwk','kwwwwwwwwwwk','kwwwwwwwwwwk','kkkkkkkkkkkk']},
    box:{grip:[1,4],rows:['rrrrrrrrrr','rhhrggrhhr','rhhrggrhhr','rbbggggbbr','rrrrrrrrrr','rhhrggrhhr','rhhrggrhhr','rhhrggrhhr','rrrrrrrrrr']},
    wrench:{grip:[3,9],rows:['ss..ss','ss..ss','.ssss.','..ss..','..ss..','..ss..','..ss..','..ss..','.ssss.','.skks.','.ssss.']},
    pencil:{grip:[1,8],rows:['ccc','ccc','ggg','ghg','ghg','ghg','ghg','ghg','ghg','www','.k.']},
    brush:{grip:[3,8],rows:['..kk..','.kppk.','.kpuk.','..kk..','..ss..','..ss..','..bb..','..bb..','..bb..','..bb..','..rr..']},
    key:{grip:[3,6],rows:['.gggg.','gg..gg','gg..gg','.gggg.','..gg..','..gg..','..gggg','..gg..','..gggg']},
    magnifier:{grip:[4,9],rows:['..nnnn..','.nlllln.','nlwlllln','nlwlllln','nlllllln','.nlllln.','..nnnn..','...nn...','...nn...','...nn...','...nn...']},
    cursor:{grip:[1,7],rows:['k......','kk.....','kwk....','kwwk...','kwwwk..','kwwwwk.','kwwkkkk','kkwk...','k..kk..','...kk..']},
    hat:{slot:'head',grip:[8,5],rows:['....bbbbbbbb....','...bbbbbbbbbb...','...bbbbbbbbbb...','...rrrrrrrrrr...','bbbbbbbbbbbbbbbb']},
    book:{grip:[1,4],rows:['kkkkkkkkkk','kuuuukpppk','kullukpplk','kullukpplk','kullukpplk','kullukpplk','kuuuukpppk','kkkkkkkkkk']},
    flag:{grip:[0,10],rows:['sppppppppp','sphhhhhppp','spppppppp.','sppppppp..','spppppppp.','sppppppppp','s.........','s.........','s.........','s.........','s.........','s.........','s.........']},
    laptop:{grip:[1,9],rows:['..kkkkkkkkkk..','..kllllllllk..','..klttttttlk..','..kltlllltlk..','..klttttttlk..','..kllllllllk..','..kkkkkkkkkk..','.ssssssssssss.','ssknnnnnnnnkss','ssssssssssssss','.kkkkkkkkkkkk.']},
    keyboard:{grip:[1,2],rows:['.ssssssssssssss.','skkkkkkkkkkkkkks','skwk wk wk wk wks'.replaceAll(' ',''),'skkkkkkkkkkkkkks','.ssssssssssssss.']},
    trophy:{grip:[5,7],rows:['ggggggggggg','g.ghhhhhg.g','g.ghhhhhg.g','.gghhhhgg.','..ggggggg..','....ggg....','....ggg....','...ggggg...','..ddddddd..','..ggggggg..']},
    barbell:{grip:[10,4],rows:['.kk.............kk.','kkkk...........kkkk','kkkk...........kkkk','kkssssssssssssssskk','kkkk...........kkkk','kkkk...........kkkk','.kk.............kk.']},
    skate:{grip:[7,2],rows:['.pppppppppppppp.','pphhhhhhhhhhhhpp','.pppppppppppppp.','...ss......ss...','..kkkk....kkkk..','..kkkk....kkkk..']},
    rocket:{grip:[4,8],rows:['....c....','...ccc...','..cwwwc..','..wlllw..','..wlklw..','..wlllw..','..wwwww..','.cwwwwwc.','ccwwwwwcc','ccwwwwwcc','..kkkkk..','...ghg...','....g....']},
    hammer:{grip:[4,8],rows:['ssssssss','slllllls','ssssssss','...bb...','...bb...','...bb...','...bb...','...bb...','...bb...','...rr...']},
    coffee:{grip:[1,4],rows:['..s..s...','...s..s..','.........','wwwwwww..','wwwwwwwkk','wwwwwww.k','wwwwwwwkk','.wwwww...']},
    pointer:{grip:[1,11],rows:['.c.','.s.','.s.','.s.','.s.','.s.','.s.','.s.','.s.','.s.','.b.','.b.']},
    dumbbell:{grip:[5,3],rows:['kk.......kk','kkk.....kkk','kkssssssskk','kkk.....kkk','kk.......kk']}
  };
  const ALIASES={ноутбук:'laptop',клавиатура:'keyboard',кубок:'trophy',штанга:'barbell',скейт:'skate',ракета:'rocket',кисть:'brush',молоток:'hammer',книга:'book',кофе:'coffee',указка:'pointer',гантель:'dumbbell',skateboard:'skate',cup:'trophy',paintbrush:'brush'};
  function assertName(name,list,type){if(!list.includes(name))throw new Error('Crab: unknown '+type+' "'+name+'"; use '+list.join(', '));}
  function time(t){if(!Number.isFinite(t)||t<0)throw new Error('Crab: time must be finite and non-negative');return t;}
  function duration(d){if(!Number.isFinite(d)||d<0)throw new Error('Crab: duration must be finite and non-negative');return d;}
  function node(parent,cls,w,h){const e=document.createElement('div');e.className='crab-'+cls;e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;';e.setAttribute('data-layout-allow-overflow','true');parent.appendChild(e);return e;}
  function sprite(parent,rows,px,cls,ink=INK){
    const w=Math.max(...rows.map(r=>r.length)),e=node(parent,cls,w*px,rows.length*px);
    const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 '+w+' '+rows.length);svg.setAttribute('width','100%');svg.setAttribute('height','100%');svg.setAttribute('shape-rendering','crispEdges');svg.style.cssText='display:block;overflow:visible;shape-rendering:crispEdges';e.appendChild(svg);
    const paths={};rows.forEach((r,y)=>[...r].forEach((key,x)=>{if(key==='.')return;if(!ink[key])throw new Error('Crab: invalid pixel "'+key+'"');paths[key]=(paths[key]||'')+'M'+x+' '+y+'h1v1h-1Z';}));
    Object.entries(paths).forEach(([key,d])=>{const p=document.createElementNS(NS,'path');p.setAttribute('d',d);p.setAttribute('fill',ink[key]);svg.appendChild(p);});return e;
  }
  function Crab(tl,selector,options={}) {
    const el=typeof selector==='string'?document.querySelector(selector):selector;
    if(!el||!tl||typeof tl.set!=='function')throw new Error('Crab: timeline and host required');
    if(el.querySelector('.crab-rotation'))throw new Error('Crab: host already has a rig');
    const px=options.px??10;if(!Number.isFinite(px)||px<=0)throw new Error('Crab: px must be positive');
    let currentView=options.view||'front';
    assertName(currentView,VIEWS,'view');
    const W=20*px,H=16*px;
    el.classList.add('crab');el.style.cssText+=';position:absolute;left:0;top:0;width:'+W+'px;height:'+H+'px;overflow:visible;pointer-events:none;z-index:'+(options.zIndex??5)+';color:'+(COLORS[options.color||'coral']||options.color||COLORS.coral)+';';
    const rotation=node(el,'rotation',W,H),gaitRig=node(rotation,'gait',W,H),rig=node(gaitRig,'pose',W,H),squash=node(rig,'squash',W,H);
    [rotation,gaitRig,rig,squash].forEach(e=>e.style.transformOrigin='50% 100%');
    const body=node(squash,'body',W,12*px);body.style.zIndex=1;
    const eyes=node(body,'eyes',W,12*px),mouth=node(body,'mouth',W,12*px),head=node(body,'anchor-head',1,1);
    eyes.style.zIndex=2;mouth.style.zIndex=2;head.style.zIndex=4;
    const bodySprites={},faceViews={},faceSprites={},mouthSprites={},clawLayouts={},claws={},clawArms={},clawSprites={},anchors={head},legLayouts=[],legs=[],legSprites=[];
    VIEWS.forEach(v=>{
      const b=sprite(body,BODY[v],px,'body-sprite body-'+v);bodySprites[v]=b;
      // Subtle shell depth is painted using an integer-pixel seam; front remains flat.
      if(SHELL[v])sprite(b,SHELL[v],px,'shell',{k:'#00000018'});
      faceViews[v]=node(eyes,'eye-view-'+v,W,12*px);
      faceSprites[v]={};EXP.forEach(expr=>{
        const e=node(faceViews[v],'face face-'+v+'-'+expr,W,12*px);faceSprites[v][expr]=e;
        LAYOUT[v].eyes.forEach(([x,y,s],i)=>{const rows=expr==='angry'&&i===1?mirror(EYES[expr]):EYES[expr];const f=sprite(e,rows,px,'eye-'+i);f.style.left=x*px+'px';f.style.top=y*px+'px';if(s!==1){f.style.width=3*px+'px';}});
      });
      const m=node(mouth,'mouth-'+v,W,12*px);mouthSprites[v]=m;
      if(v!=='back'){const x=v==='side-r'?12:v==='side-l'?6:9;const f=sprite(m,['kk','kk'],px,'mouth-pixels');f.style.left=x*px+'px';f.style.top=7*px+'px';}
    });
    ['l','r'].forEach((side,i)=>{
      const layout=node(squash,'claw-layout-'+side,2*px,6*px);clawLayouts[side]=layout;
      const arm=sprite(layout,['ooooo','ooooo'],px,'claw-arm-'+side);arm.style.left='0px';arm.style.top=2*px+'px';arm.style.opacity=0;clawArms[side]=arm;
      const motion=node(layout,'claw-'+side,2*px,6*px);claws[side]=motion;
      motion.style.transformOrigin=side==='l'?'100% 35%':'0% 35%';
      clawSprites[side]={};CLAWS.forEach(st=>{
        const rows=side==='l'?mirror(CLART[st]):CLART[st];
        const e=sprite(motion,rows,px,'claw-sprite-'+st);e.style.left=(2-Math.max(...rows.map(r=>r.length)))/2*px+'px';clawSprites[side][st]=e;
      });
      const a=node(motion,'anchor-'+side,1,1);a.style.left=px+'px';a.style.top=2*px+'px';a.style.zIndex=5;anchors[side]=a;
    });
    for(let i=0;i<4;i++){
      const layout=node(squash,'leg-layout-'+i,2*px,4*px);layout.style.zIndex=0;legLayouts.push(layout);
      const motion=node(layout,'leg-'+i,2*px,4*px);motion.style.transformOrigin='50% 0%';legs.push(motion);
      const group={};LEGSTATES.forEach(st=>{const rows=i<2?mirror(LEGART[st]):LEGART[st];group[st]=sprite(motion,rows,px,'leg-sprite-'+st);group[st].style.left=(i<2?2-Math.max(...rows.map(r=>r.length)):0)*px+'px';});legSprites.push(group);
    }
    const allBody=Object.values(bodySprites),allFaces=Object.values(faceSprites).flatMap(v=>Object.values(v)),allMouth=Object.values(mouthSprites);
    const held={l:null,r:null,head:null},propNodes={l:{},r:{},head:{}};
    const set=(target,vars,t)=>tl.set(target,{...vars,immediateRender:t===0},time(t));
    const to=(target,vars,t,d=.16,ease='power2.inOut')=>{duration(d);return d===0?set(target,vars,t):tl.to(target,{...vars,duration:d,ease,immediateRender:false},time(t));};
    const initial=options.view||'front';
    set(el,{x:options.x??0,y:options.y??0,opacity:options.hidden?0:1},0);
    set(rotation,{rotation:0},0);set(gaitRig,{x:0,y:0},0);set(rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);set(squash,{scaleX:1,scaleY:1},0);
    set([body,eyes,mouth],{x:0,y:0,rotation:0},0);
    function paint(v,t){
      VIEWS.forEach(key=>{
        set(bodySprites[key],{opacity:key===v?1:0},t);
        set(faceViews[key],{opacity:key===v?1:0},t);
        set(mouthSprites[key],{opacity:key===v?1:0},t);
      });
      ['l','r'].forEach((s,i)=>set(clawLayouts[s],{zIndex:LAYOUT[v].depth[i]},t));
    }
    function layout(v,t,d){
      const l=LAYOUT[v];['l','r'].forEach((s,i)=>to(clawLayouts[s],{x:l.cl[i][0]*px,y:l.cl[i][1]*px},t,d));
      legLayouts.forEach((e,i)=>to(e,{x:l.legs[i][0]*px,y:l.legs[i][1]*px+(v.startsWith('side')&&i%2?-px:0)},t,d));
      to(head,{x:l.head[0]*px,y:l.head[1]*px},t,d);
    }
    paint(initial,0);layout(initial,0,0);
    VIEWS.forEach(v=>EXP.forEach(e=>set(faceSprites[v][e],{opacity:e==='normal'?1:0},0)));set(mouth,{opacity:0},0);
    ['l','r'].forEach(s=>{set(claws[s],{x:0,y:0,rotation:0},0);CLAWS.forEach(st=>set(clawSprites[s][st],{opacity:st==='down'?1:0},0));set(clawArms[s],{opacity:0},0);});
    legs.forEach((e,i)=>{set(e,{x:0,y:0,rotation:0},0);LEGSTATES.forEach(st=>set(legSprites[i][st],{opacity:st==='stand'?1:0},0));});
    function ensureProp(name,slot){
      if(propNodes[slot][name])return propNodes[slot][name];
      const p=PROPS[name],e=sprite(anchors[slot],p.rows,px,'prop prop-'+name+' prop-slot-'+slot);
      e.style.left=-p.grip[0]*px+'px';e.style.top=-p.grip[1]*px+'px';e.style.opacity=0;e.style.transformOrigin=p.grip[0]*px+'px '+p.grip[1]*px+'px';
      set(e,{opacity:0},0);propNodes[slot][name]=e;return e;
    }
    const api={
      el,tl,rig,px,width:W,height:H,anchors,
      parts:{rotation,gait:gaitRig,squash,body,eyes,mouth,claws,clawArms,legs,clawLayouts,legLayouts,bodySprites,faceViews,faceSprites,clawSprites,legSprites,props:propNodes},
      view(t,v,d=.36){
        time(t);duration(d);assertName(v,VIEWS,'view');
        if(v===currentView)return api;
        if(d===0){layout(v,t,0);paint(v,t);currentView=v;return api;}
        const from=VIEWS.indexOf(currentView),target=VIEWS.indexOf(v);
        let distance=(target-from+6)%6;if(distance>3)distance-=6;
        const n=Math.abs(distance),sign=Math.sign(distance),step=n?d/n:0;
        for(let j=1;j<=n;j++){const next=VIEWS[(from+sign*j+6)%6];layout(next,t+(j-1)*step,step);paint(next,t+(j-.5)*step);}
        currentView=v;return api;
      },
      face(t,expr){assertName(expr,EXP,'expression');
        // Expression and view have separate gates, so a face change also works mid-turn.
        VIEWS.forEach(v=>EXP.forEach(e=>set(faceSprites[v][e],{opacity:e===expr?1:0},t)));
        set(mouth,{opacity:expr==='surprise'?1:0},t);return api;},
      claw(t,side,st,d=.16){
        assertName(side,['l','r'],'claw');assertName(st,CLAWS,'claw state');duration(d);
        CLAWS.forEach(name=>set(clawSprites[side][name],{opacity:name===st?1:0},t));set(clawArms[side],{opacity:st==='punch'?1:0},t);
        const physicalSign=side==='l'?-1:1,sign=currentView==='back'?-physicalSign:physicalSign;
        const forward=currentView==='front'||currentView==='back'?sign:currentView.endsWith('r')?1:-1;
        set(clawArms[side],{x:forward<0?-3*px:0},t);
        const values={down:{x:0,y:0,rotation:0},raised:{x:0,y:-4*px,rotation:sign*12},punch:{x:forward*5*px,y:-px,rotation:0},grip:{x:sign*px,y:-px,rotation:0},open:{x:0,y:-2*px,rotation:sign*12}};
        to(claws[side],values[st],t,d);
        to(anchors[side],{x:0,y:st==='raised'||st==='grip'||st==='open'?-px:0},t,d);return api;
      },
      legs(t,st,d=.16){
        assertName(st,LEGSTATES,'leg state');duration(d);
        legs.forEach((e,i)=>{
          LEGSTATES.forEach(name=>set(legSprites[i][name],{opacity:name===st?1:0},t));
          const sign=i<2?-1:1;
          const v={stand:{x:0,y:0,rotation:0},step:{x:(i%2?1:-1)*px,y:i%2?-px:0,rotation:sign*8},run:{x:sign*px,y:i%2?-2*px:0,rotation:sign*18},crouch:{x:sign*px,y:0,rotation:sign*18},air:{x:sign*px,y:-px,rotation:sign*35},sit:{x:sign*px,y:0,rotation:0}}[st];
          to(e,v,t,d);
        });return api;
      },
      pose(t,name,d=.25){
        assertName(name,POSES,'pose');duration(d);
        const p={stand:[0,0,1,1,'stand','down','down'],crouch:[2,0,1.08,.8,'crouch','down','down'],jump:[-4,0,.96,1.04,'air','raised','raised'],punch:[0,-6,1,1,'step','down','punch'],block:[1,0,1.05,.9,'crouch','grip','grip'],fall:[1,65,1,1,'air','open','open'],supine:[-12,180,1,1,'air','open','open'],sit:[2,0,1, .86,'sit','grip','grip'],headstand:[-16,180,1,1,'air','raised','raised'],victory:[0,0,1,1,'stand','raised','raised']}[name];
        to(rig,{x:0,y:p[0]*px,rotation:p[1],scaleX:p[2],scaleY:p[3]},t,d);
        api.legs(t,p[4],d);api.claw(t,'l',p[5],d);api.claw(t,'r',p[6],d);
        if(name==='block'){to(claws.l,{x:5*px,y:-2*px,rotation:25},t,d);to(claws.r,{x:-5*px,y:-2*px,rotation:-25},t,d);}
        if(name==='headstand'){api.legs(t,'run',d);to(legs[0],{rotation:-55,y:-px},t,d);to(legs[3],{rotation:55,y:-px},t,d);}
        return api;
      },
      moveTo(t,x,y,d=.6,opt={}){
        time(t);duration(d);if(!Number.isFinite(x)||!Number.isFinite(y))throw new Error('Crab: x/y must be finite');
        const gait=opt.gait||'walk';assertName(gait,['walk','run','hop','none'],'gait');
        to(el,{x,y},t,d,opt.ease||'none');
        if(gait==='none'||d===0)return api;
        const step=gait==='run'?.12:gait==='hop'?.3:.22;
        api.legs(t,gait==='run'?'run':gait==='hop'?'air':'step',0);
        for(let p=0,i=0;p<d-.001;p+=step,i++){
          const len=Math.min(step,d-p),a=t+p,sign=i%2?1:-1;
          to(gaitRig,{y:-px*(gait==='hop'?4:gait==='run'?1:.4)},a,len*.5,'power2.out');
          to(gaitRig,{y:0},a+len*.5,len*.5,'power2.in');
          legs.forEach((e,j)=>{const lift=j%2===i%2;to(e,{x:sign*(j%2?1:-1)*px*(gait==='run'?1.5:.8),y:lift?-px*(gait==='run'?2:1):0,rotation:sign*(j<2?-1:1)*(gait==='run'?22:10)},a,len*.5);to(e,{x:0,y:0,rotation:0},a+len*.5,len*.5);});
        }
        api.legs(t+d,'stand',0);return api;
      },
      rotate(t,deg,d=.25){if(!Number.isFinite(deg))throw new Error('Crab: rotation must be finite');to(rotation,{rotation:deg},t,d);return api;},
      squash(t,k,d=.12){if(!Number.isFinite(k)||k<=0)throw new Error('Crab: squash factor must be positive');to(squash,{scaleY:k,scaleX:1/k},t,d);return api;},
      hold(t,prop,slot){
        if(prop!==null&&prop!==false){prop=ALIASES[prop]||prop;if(!PROPS[prop])throw new Error('Crab: unknown prop '+prop);}
        slot=slot||(prop&&PROPS[prop].slot)||'r';assertName(slot,['l','r','head'],'attachment');
        if(held[slot])set(held[slot],{opacity:0},t);
        held[slot]=prop?ensureProp(prop,slot):null;if(held[slot])set(held[slot],{opacity:1},t);return api;
      },
      say(t,text,d=1.1){
        time(t);duration(d);const e=node(el,'speech',W+8*px,4*px);
        e.style.left=-4*px+'px';e.style.top=-6*px+'px';e.style.cssText+=';display:flex;align-items:center;justify-content:center;z-index:20;background:#fff8e8;border:'+Math.max(1,px/4)+'px solid #24232c;color:#24232c;font:600 '+Math.max(16,px*1.2)+'px sans-serif;text-align:center;padding:'+px/2+'px;opacity:0;';
        e.textContent=String(text);set(e,{opacity:0},0);set(e,{opacity:1},t);set(e,{opacity:0},t+d);return api;
      },
      show(t){set(el,{opacity:1},t);return api;},hide(t){set(el,{opacity:0},t);return api;},
      color(t,value,d=0){to(el,{color:COLORS[value]||value},t,d,'none');return api;},
      do(t,name,opt={}){time(t);const fn=ACTIONS.get(name);if(!fn)throw new Error('Crab: action not registered: '+name);fn(api,t,opt);return api;}
    };
    return api;
  }
  Crab.action=function(name,fn){if(typeof name!=='string'||!name||typeof fn!=='function')throw new Error('Crab.action: name and function required');if(ACTIONS.has(name))throw new Error('Crab.action: duplicate '+name);ACTIONS.set(name,fn);return Crab;};
  Crab.names=Object.freeze({views:[...VIEWS],expressions:[...EXP],claws:[...CLAWS],legs:[...LEGSTATES],poses:[...POSES],props:Object.keys(PROPS),colors:{...COLORS}});
  Crab.drawings={body:BODY,eyes:EYES,claws:CLART,legs:LEGART,props:PROPS};
  global.Crab=Crab;
})(window);
