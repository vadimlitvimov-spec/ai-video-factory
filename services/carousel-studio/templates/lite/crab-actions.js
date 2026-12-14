/**
 * beat-gpt v1 — one authored action, no clocks/callbacks/randomness.
 * Load after crab.js. c.do(t, 'beat-gpt', {dur:5, direction:'right'}).
 * Actual Crab 1.0 dispatch is (c,t,opts); the adapter also accepts (tl,c,t,opts).
 * Returns t+dur (Crab 1.0 c.do intentionally still returns c).
 *
 * opts: dur 3.6..10 seconds; direction right|left; x/y authored actor start,
 * step (world pixels, 0..3*c.px); robotX/robotY in the same parent coordinates;
 * robotColor CSS color (default #154f40); label exactly 3 A-Z/0-9 glyphs;
 * keepDebris (default true). Ground is y+c.height.
 * If earlier travel was scheduled, supply x/y explicitly. Owns actor view,
 * expression, claws, legs, pose, squash, rotation and world position for dur.
 * Existing held props should be cleared by the caller. Use a separate host for
 * simultaneous actions. Last build result: c.beatGPT={el,robot,debris,tEnd}.
 */
(function (global) {
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  let serial=0;
  const GLYPHS={
    A:['010','101','111','101','101'],B:['110','101','110','101','110'],
    C:['111','100','100','100','111'],D:['110','101','101','101','110'],
    E:['111','100','110','100','111'],F:['111','100','110','100','100'],
    G:['111','100','101','101','111'],H:['101','101','111','101','101'],
    I:['111','010','010','010','111'],J:['001','001','001','101','111'],
    K:['101','101','110','101','101'],L:['100','100','100','100','111'],
    M:['101','111','111','101','101'],N:['101','111','111','111','101'],
    O:['111','101','101','101','111'],P:['110','101','110','100','100'],
    Q:['111','101','101','111','001'],R:['110','101','110','101','101'],
    S:['111','100','111','001','111'],T:['111','010','010','010','010'],
    U:['101','101','101','101','111'],V:['101','101','101','101','010'],
    W:['101','101','111','111','101'],X:['101','101','010','101','101'],
    Y:['101','101','010','010','010'],Z:['111','001','010','100','111'],
    0:['111','101','101','101','111'],1:['010','110','010','010','111'],
    2:['111','001','111','100','111'],3:['111','001','111','001','111'],
    4:['101','101','111','001','001'],5:['111','100','111','001','111'],
    6:['111','100','111','101','111'],7:['111','001','010','010','010'],
    8:['111','101','111','101','111'],9:['111','101','111','001','111']
  };
  function node(parent,cls,w,h) {
    const el=document.createElement('div');
    el.className=cls;
    el.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;';
    el.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(el);
    return el;
  }
  function cellsSVG(parent,cells,w,h,p) {
    const svg=document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+h);
    svg.setAttribute('width',w*p); svg.setAttribute('height',h*p);
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='display:block;overflow:visible';
    const paths={};
    cells.forEach(([x,y,color])=>{paths[color]=(paths[color]||'')+'M'+x+' '+y+'h1v1h-1Z';});
    Object.keys(paths).forEach(color=>{
      const path=document.createElementNS(NS,'path');
      path.setAttribute('fill',color);path.setAttribute('d',paths[color]);svg.appendChild(path);
    });
    parent.appendChild(svg);
  }
  function action(tl,c,t,o) {
    const d=o.dur??5;
    if(!Number.isFinite(d)||d<3.6||d>10) throw new Error('beat-gpt: dur must be 3.6..10');
    const dir=o.direction??'right';
    if(dir!=='right'&&dir!=='left') throw new Error('beat-gpt: direction right|left');
    const label=String(o.label??'GPT').toUpperCase();
    if(!/^[A-Z0-9]{3}$/.test(label)) throw new Error('beat-gpt: label needs exactly three A-Z/0-9 glyphs');
    const p=c.px,sgn=dir==='right'?1:-1,near=sgn>0?'r':'l',far=sgn>0?'l':'r';
    const bx=o.x??Number(gsap.getProperty(c.el,'x')),by=o.y??Number(gsap.getProperty(c.el,'y'));
    const step=o.step??2*p;
    if(![bx,by,step].every(Number.isFinite)||step<0||step>3*p) throw new Error('beat-gpt: invalid x/y/step');
    const rx=o.robotX??(sgn>0?bx+step+18*p:bx-step-17*p);
    const ry=o.robotY??by-8*p;
    if(![rx,ry].every(Number.isFinite)) throw new Error('beat-gpt: robot coordinates must be finite');
    const color=o.robotColor??'#154f40';
    if(!CSS.supports('color',color)) throw new Error('beat-gpt: invalid robotColor');
    const q=d/5,A=n=>t+n*q,D=n=>n*q;
    const set=(target,vars,n)=>tl.set(target,{...vars,immediateRender:t+n*q===0},A(n));
    const tween=(target,vars,n,len,ease='power2.inOut')=>tl.to(target,{...vars,duration:D(len),ease,immediateRender:false},A(n));
    const id=++serial;
    const group=node(c.el.parentNode,'beat-gpt beat-gpt-'+id,18*p,24*p);
    group.setAttribute('data-beat-gpt-instance',String(id));
    group.style.zIndex=String((Number(c.el.style.zIndex)||5)-1);
    group.style.opacity='0';
    tl.set(group,{x:rx,y:ry,opacity:0,immediateRender:true},0);
    set(group,{opacity:1},0);
    const shadow=node(group,'beat-gpt-shadow',18*p,p);
    shadow.style.top=24*p+'px';
    shadow.style.background='rgba(29,61,49,.12)';
    shadow.style.clipPath='polygon(8% 0,92% 0,92% 25%,100% 25%,100% 75%,92% 75%,92% 100%,8% 100%,8% 75%,0 75%,0 25%,8% 25%)';
    const robot=node(group,'beat-gpt-robot',18*p,24*p);
    robot.style.transformOrigin='50% 100%';
    const debris=node(group,'beat-gpt-debris',18*p,24*p);
    debris.style.opacity='0';
    const grid=Array.from({length:24},()=>Array(18).fill(null));
    const paint=(x,y,w,h,col)=>{for(let j=y;j<y+h;j++)for(let i=x;i<x+w;i++)grid[j][i]=col;};
    const ink='#092f28',metal='#397260',light='#9ad6b8',screen='#082d29',cream='#e4f3dc';
    // Whole robot and every flying fragment use this same frozen cell map.
    paint(8,0,2,2,ink);paint(8,0,2,1,light);
    paint(5,2,9,7,ink);paint(4,3,11,5,ink);
    paint(5,3,9,5,color);paint(5,3,1,5,metal);paint(6,3,7,1,metal);
    paint(6,4,7,3,screen);paint(7,4,2,2,light);paint(11,4,2,2,light);
    paint(8,7,4,1,cream);paint(7,9,5,1,metal);
    paint(2,10,15,9,ink);paint(3,10,13,8,color);
    paint(3,10,13,1,metal);
    // A one-cell plate margin prevents the black glyphs merging into the shell.
    paint(3,11,13,7,cream);
    [...label].forEach((ch,k)=>GLYPHS[ch].forEach((row,j)=>[...row].forEach((bit,i)=>{if(bit==='1')paint(4+k*4+i,12+j,1,1,ink);})));
    paint(0,11,3,5,ink);paint(1,11,2,4,color);paint(0,15,3,3,metal);
    paint(16,11,2,5,ink);paint(16,12,1,3,color);paint(15,15,3,3,metal);
    paint(5,19,3,4,ink);paint(6,19,2,3,metal);paint(4,23,4,1,ink);
    paint(11,19,3,4,ink);paint(11,19,2,3,metal);paint(11,23,4,1,ink);
    const all=[];
    grid.forEach((row,y)=>row.forEach((col,x)=>{if(col)all.push([x,y,col]);}));
    cellsSVG(robot,all,18,24,p);

    // Expressions and cumulative pixel cracks are prebuilt, gated by timeline sets.
    const stunned=node(robot,'beat-gpt-stunned',18*p,24*p);
    const deadCells=[];
    [[7,4],[11,4]].forEach(([x,y])=>{
      for(let j=0;j<3;j++)for(let i=0;i<3;i++)deadCells.push([x+i,y+j,screen]);
      [[0,0],[2,0],[1,1],[0,2],[2,2]].forEach(([dx,dy])=>deadCells.push([x+dx,y+dy,cream]));
    });
    cellsSVG(stunned,deadCells,18,24,p);stunned.style.opacity='0';
    const cracks=[];
    const crackMaps=[
      [[5,9],[6,10],[6,11],[7,12],[7,13],[8,14],[7,15],[7,16],[6,17],[5,18]],
      [[13,3],[12,4],[12,5],[11,6],[11,7],[10,8],[10,9],[11,10],[11,11],[10,12],[9,13],[9,14],[10,15],[10,16],[11,17],[12,18]],
      [[4,13],[5,13],[6,14],[7,14],[8,15],[9,15],[10,14],[11,14],[12,13],[13,13],[14,12],[14,11]]
    ];
    crackMaps.forEach((map,k)=>{
      const el=node(robot,'beat-gpt-crack beat-gpt-crack-'+k,18*p,24*p);
      cellsSVG(el,map.map(([x,y])=>[x,y,'#f6eee0']),18,24,p);
      el.style.opacity='0';cracks.push(el);
    });

    // Contact stars are short, solid, pixel drawings. Never blur the mascot.
    const sparks=[];
    [0,1,2].forEach(k=>{
      const el=node(group,'beat-gpt-impact beat-gpt-impact-'+k,7*p,7*p);
      const coords=[[3,0],[3,1],[0,3],[1,3],[5,3],[6,3],[3,5],[3,6],[2,2],[3,2],[4,2],[2,3],[3,3],[4,3],[2,4],[3,4],[4,4]];
      cellsSVG(el,coords.map(([x,y])=>[x,y,(x===3&&y===3)?cream:'#e8bd5a']),7,7,p);
      el.style.opacity='0';sparks.push(el);
    });
    set([robot,shadow],{opacity:1,x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);
    set([debris,stunned,...cracks,...sparks],{opacity:0},0);
    // Create all fragments while authoring. No creation or mutation callbacks.
    const chunks=[];
    for(let oy=0;oy<24;oy+=3)for(let ox=0;ox<18;ox+=3){
      const cells=all.filter(([x,y])=>x>=ox&&x<ox+3&&y>=oy&&y<oy+3).map(([x,y,col])=>[x-ox,y-oy,col]);
      if(!cells.length)continue;
      const el=node(debris,'beat-gpt-chip',3*p,3*p);
      cellsSVG(el,cells,3,3,p);el.style.transformOrigin='50% 50%';
      set(el,{x:ox*p,y:oy*p,opacity:1,rotation:0,scale:1},0);
      chunks.push({el,ox,oy});
    }

    // Rig-local sockets bridge the subpixel seam when a leg rotates away from its layout.
    // They belong to this action and vanish at its end; crab.js remains untouched.
    c.parts.legs.forEach(leg=>{
      const el=node(leg,'beat-gpt-leg-socket',2*p,1.5*p);
      el.style.top=-.75*p+'px';el.style.background='currentColor';el.style.opacity='0';
      tl.set(el,{opacity:0,immediateRender:true},0);set(el,{opacity:1},0);set(el,{opacity:0},5);
    });
    set(c.el,{x:bx,y:by},0);
    c.rotate(A(0),0,0);c.pose(A(0),'stand',0);c.face(A(.12),'angry');
    c.view(A(.16),sgn>0?'34-r':'34-l',D(.28));
    c.moveTo(A(.38),bx+sgn*step,by,D(.38),{gait:'walk',ease:'none'});
    c.claw(A(.76),far,'grip',D(.12));
    const hits=[
      {prep:.80,fire:1.10,contact:1.22,recover:1.30},
      {prep:1.52,fire:1.71,contact:1.83,recover:1.97},
      {prep:2.19,fire:2.57,contact:2.70,recover:2.94}
    ];
    hits.forEach((h,k)=>{
      c.legs(A(h.prep),'crouch',D(.12));
      c.claw(A(h.prep),near,'raised',D(k===2?.22:.16));
      c.squash(A(h.prep),k===2?.84:.92,D(.14));
      tween(c.rig,{x:-sgn*p*(k===2?.8:.35),y:0,rotation:-sgn*(k===2?7:3)},h.prep,k===2?.24:.16);
      c.legs(A(h.fire),'step',D(.08));
      c.claw(A(h.fire),near,'punch',D(h.contact-h.fire));
      c.squash(A(h.fire),1.04,D(h.contact-h.fire));
      tween(c.rig,{x:sgn*p*.55,y:0,rotation:sgn*(k===2?8:4)},h.fire,h.contact-h.fire,'power4.in');
      // The robot's reaction starts only when the fist has arrived.
      set(cracks[k],{opacity:1},h.contact);
      if(k>0)set(stunned,{opacity:1},h.contact);
      tween(robot,{x:sgn*p*.65,y:0,rotation:sgn*(4+k*2),scaleX:.94,scaleY:1.02},h.contact,.08,'power3.out');
      tween(robot,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},h.contact+.08,k===2?.12:.16,'power2.out');
      const spark=sparks[k],sx=sgn>0?-p:12*p;
      set(spark,{x:sx,y:(k===2?8:10)*p,scale:k===2?1.1:.82,opacity:1},h.contact);
      tween(spark,{scale:k===2?1.5:1.1},h.contact,.10,'power2.out');
      set(spark,{opacity:0},h.contact+(k===2?.16:.13));
      c.claw(A(h.recover),near,'grip',D(.16));
      c.legs(A(h.recover),'stand',D(.14));
      c.squash(A(h.recover),1,D(.20));
      tween(c.rig,{x:0,y:0,rotation:0},h.recover,.20,'back.out(1.35)');
    });

    // Exact silhouette replacement after the final recoil has reached neutral.
    const boom=2.92;
    set(robot,{opacity:0},boom);set(debris,{opacity:1},boom);
    chunks.forEach(({el,ox,oy},i)=>{
      const startX=ox*p,startY=oy*p;
      const high=(2+((i*11)%6))*.75*p;
      const flight=.62+((i*13)%5)*.05;
      const landingX=(.75+((i*7)%13))*p;
      // At scale .55 a 3-cell tile reaches 2.325*p below its authored origin.
      const landingY=(24-2.325-((i*3)%4)*.40)*p;
      const rot=sgn*((i%7)-3)*90;
      tween(el,{x:startX+sgn*(2+(i%4))*.42*p,y:startY-high,rotation:sgn*((i%5)-2)*30,scale:.8},boom,flight*.38,'power2.out');
      tween(el,{x:landingX,y:landingY,rotation:rot,scale:.55},boom+flight*.38,flight*.62,'power2.in');
      tween(el,{y:landingY-p*.5,rotation:rot+15},boom+flight,.07,'power2.out');
      tween(el,{y:landingY,rotation:rot},boom+flight+.07,.09,'power2.in');
    });
    tween(shadow,{scaleX:1.2,opacity:.65},boom,.65);
    if(o.keepDebris===false)tween([debris,shadow],{opacity:0},4.65,.25);
    c.face(A(3.10),'surprise');
    c.face(A(3.40),'happy');
    c.view(A(3.46),'front',D(.28));

    // Two wrist flicks. Dust lives in rig anchors, so it cannot detach on a turn.
    c.claw(A(3.78),'l','open',D(.12));c.claw(A(3.78),'r','open',D(.12));
    ['l','r'].forEach((side,s)=>{
      const sign=side==='l'?-1:1;
      tween(c.parts.claws[side],{rotation:sign*32},3.91,.09,'power2.in');
      tween(c.parts.claws[side],{rotation:-sign*18},4.00,.08,'power4.out');
      tween(c.parts.claws[side],{rotation:sign*27},4.13,.09,'power2.in');
      tween(c.parts.claws[side],{rotation:-sign*12},4.22,.08,'power4.out');
      for(let i=0;i<3;i++){
        const dust=node(c.anchors[side],'beat-gpt-claw-dust',p*.5,p*.5);
        dust.style.background=i%2?metal:color;dust.style.opacity='0';
        set(dust,{x:sign*p*(i+1)*.5,y:-p,opacity:0,scale:1},0);
        set(dust,{opacity:1},4.01);
        tween(dust,{x:sign*p*(i+2)*1.3,y:p*(2+i),rotation:90*(i+1)},4.01,.35,'power2.in');
        tween(dust,{opacity:0,scale:0},4.25,.12);
      }
    });
    c.claw(A(4.36),'l','down',D(.16));c.claw(A(4.36),'r','down',D(.16));
    c.moveTo(A(4.53),bx,by,D(.32),{gait:'walk',ease:'none'});
    c.pose(A(4.85),'stand',D(.10));c.squash(A(4.85),1,D(.10));
    c.face(A(4.88),'happy');
    c.beatGPT={el:group,robot,debris,tEnd:t+d};
    return t+d;
  }
  Crab.action('beat-gpt',function(a,b,d,e){
    return a&&a.tl?action(a.tl,a,b,d||{}):action(a,b,d,e||{});
  });
})(window);
/**
 * blink — square eyes -> horizontal pixel strips -> square eyes.
 * Load after assets/crab.js and before scheduling the composition.
 *
 * c.do(t, 'blink', {dur: .25, closedFraction: .6});
 *
 * opts.dur: positive seconds for the complete open / shut / open cycle.
 * opts.closedFraction: fraction of dur held shut (0 < value < 1).
 * The open lead and open recovery each occupy half the remaining duration.
 *
 * Owns only face-sprite opacity. Does not write the mouth, view, body,
 * world position, pose, squash, claws, legs, anchors, or held props.
 * Starts and finishes with the rig's normal square eyes.
 * Schedule chronologically; do not overlap another face/eye action.
 *
 * Crab 1.0 calls actions as (c,t,opts); the adapter also accepts the
 * (tl,c,t,opts) contract. The callback returns tEnd; Crab 1.0 c.do returns c.
 * Every visual change is an explicit set on the caller's paused timeline.
 */
(function(global) {
  'use strict';
  if (!global.Crab) throw new Error('blink: load crab.js first');

  global.Crab.action('blink', (tl, c, t, opts = {}) => {
    // Normalize the existing Crab 1.0 action signature without editing the rig.
    if (tl && tl.parts && typeof c === 'number') {
      opts = t == null ? {} : t;
      t = c;
      c = tl;
      tl = c.tl;
    }
    if (!tl || typeof tl.set !== 'function' || !c || !c.parts.faceSprites) {
      throw new Error('blink: timeline and Crab face sprites required');
    }
    if (!Number.isFinite(t) || t < 0) {
      throw new RangeError('blink: start must be finite and non-negative');
    }
    if (!opts || typeof opts !== 'object' || Array.isArray(opts)) {
      throw new TypeError('blink: opts must be an object');
    }
    const dur = opts.dur ?? .25;
    const closedFraction = opts.closedFraction ?? .6;
    if (!Number.isFinite(dur) || dur <= 0) {
      throw new RangeError('blink: dur must be positive and finite');
    }
    if (!Number.isFinite(closedFraction) || closedFraction <= 0 || closedFraction >= 1) {
      throw new RangeError('blink: closedFraction must be between 0 and 1');
    }

    const lead = dur * (1 - closedFraction) / 2;
    const closeAt = t + lead;
    const openAt = closeAt + dur * closedFraction;
    const tEnd = t + dur;
    const expressions = Object.values(c.parts.faceSprites);
    const names = Object.keys(expressions[0]);

    // Painted swaps, never a crossfade or fractional-pixel eye deformation.
    // Independent view gates keep side and three-quarter views compatible.
    const paintEyes = (at, active) => {
      names.forEach(name => {
        tl.set(expressions.map(view => view[name]), {
          opacity: name === active ? 1 : 0,
          immediateRender: at === 0
        }, at);
      });
    };
    paintEyes(t, 'normal');
    paintEyes(closeAt, 'blink');
    paintEyes(openAt, 'normal');
    return tEnd;
  });
})(window);
/**
 * breakdance — joyful top-rock / floor drop / windmill / headspin / freeze.
 * Load AFTER gsap.min.js and crab.js. No crab.js changes or independent clock.
 *
 * c.do(t, 'breakdance', {
 *   dur:5.4, dir:'right', windmills:2, headspins:2, travel:1.4,
 *   confetti:true, count:32, seed:7, finish:'freeze', text:''
 * });
 * dur: seconds, >= 4; dir: right|left|1|-1; travel: stride in rig pixels.
 * windmills/headspins: integer 1..3; count: 0..64; seed: integer.
 * finish: freeze (hold inverted) | stand (recover during final 12%).
 * Optional text is a brief rig speech bubble during top-rock.
 *
 * Rig 1.0 calls action handlers as (c,t,opts), NOT (tl,c,t,opts).
 * The four-argument authoring function is exported as
 * Crab.breakdance(tl,c,t,opts) -> tEnd; the registration below is its bridge.
 * c.do still returns c (the rig's existing chaining contract).
 * Owns pose, gait, squash, views, expression, both claws and all four legs.
 * Schedule from a neutral stand; no overlapping action on these channels.
 * The host stays at its current position. Its bottom is the dance floor.
 * Confetti is a local, prebuilt sibling of the rig; all flight uses this tl.
 *
 * Confetti adapted from HyperFrames registry component "confetti"
 * (compositions/components/confetti.html): fixed index-derived particles.
 */
(function(global) {
  'use strict';
  function build(tl, c, t, opts = {}) {
    const finite = (v, fallback) => Number.isFinite(v) ? v : fallback;
    const d = Math.max(4, finite(opts.dur, 5.4));
    const dir = opts.dir === 'left' || opts.dir === -1 ? -1 : 1;
    const mills = Math.max(1, Math.min(3, Math.round(finite(opts.windmills, 2))));
    const spins = Math.max(1, Math.min(3, Math.round(finite(opts.headspins, 2))));
    const stride = Math.max(0, Math.min(2.5, finite(opts.travel, 1.4))) * c.px;
    const p = c.px, W = c.width, H = c.height, at = q => t + q*d;
    const rig = c.rig, gait = c.parts.gait;
    const tween = (node, q, len, vars, ease = 'power2.inOut') =>
      tl.to(node, {...vars, duration:len*d, ease, immediateRender:false}, at(q));
    const set = (node, q, vars) => tl.set(node, {...vars, immediateRender:at(q)===0}, at(q));
    // Pivot remains the stock bottom-center. Compensation places the rotated
    // shell's lowest corner on the host baseline. Explicit baked stops only.
    // Contact is measured from painted pixels, including the supporting palm,
    // rather than the rig's transparent 20x16 container.
    function contactY(angle, sy=1, legAngles=null, states=['raised','raised'], back=false) {
      const radians=angle*Math.PI/180, sin=Math.sin(radians), cos=Math.cos(radians);
      let bottom=-Infinity;
      const point=(x,y) => {
        const wy=H+(x-W*.5)*sin+(y-H)*sy*cos;
        bottom=Math.max(bottom,wy);
      };
      [[2*p,0],[18*p,0],[2*p,12*p],[18*p,12*p]].forEach(v=>point(...v));
      function paint(rows, x,y,rot,ox,oy,offsetX=0) {
        const r=rot*Math.PI/180, cr=Math.cos(r), sr=Math.sin(r);
        rows.forEach((row,iy)=>[...row].forEach((ink,ix)=>{
          if(ink==='.')return;
          [[ix,iy],[ix+1,iy],[ix,iy+1],[ix+1,iy+1]].forEach(v=>{
            const dx=v[0]*p+offsetX-ox,dy=v[1]*p-oy;
            point(x+ox+dx*cr-dy*sr,y+oy+dx*sr+dy*cr);
          });
        }));
      }
      states.forEach((state,i)=>{
        const raw=Crab.drawings.claws[state],rows=i?raw:raw.map(row=>[...row].reverse().join(''));
        const width=Math.max(...rows.map(r=>r.length));
        const tuck=state==='grip',raised=state==='raised';
        const onRight=back?!i:!!i;
        const x=(onRight?18:0)*p+(tuck?(onRight?-3:3)*p:0);
        const y=4*p+(raised?-4*p:state==='open'?-2*p:0);
        paint(rows,x,y,tuck?0:(i?12:-12),i?0:2*p,2.1*p,(2-width)*p*.5);
      });
      if(legAngles) legAngles.forEach((angle,i)=>{
        const raw=Crab.drawings.legs.air,rows=i<2?raw.map(row=>[...row].reverse().join('')):raw;
        const side=i<2?-1:1;
        paint(rows,(back?[16,12,6,2]:[2,6,12,16])[i]*p+side*p*.35,11.6*p,
          angle,p,0,i<2?-2*p:0);
      });
      return H-bottom;
    }
    const floorPose = (q, len, angle, sy=1, sx=1, ease='none', states=['raised','raised']) =>
      tween(rig,q,len,{x:0,y:contactY(angle,sy,null,states),rotation:angle,scaleX:sx,scaleY:sy},ease);
    const claw = (q,side,state,len=.025) => c.claw(at(q),side,state,len*d);
    const legs = (q,state,len=.025) => c.legs(at(q),state,len*d);
    const turnViews = dir>0
      ? ['front','34-r','side-r','back','side-l','34-l','front']
      : ['front','34-l','side-l','back','side-r','34-r','front'];
    function spinViews(q, len, n) {
      const count=n*6, beat=len/count;
      for(let i=0;i<count;i++) c.view(at(q+i*beat),turnViews[(i+1)%6],beat*d*.92);
    }
    function scissor(q, len, parity, amplitude=64) {
      c.parts.legs.forEach((leg,i) => {
        const side=i<2?-1:1, alternate=(i%2===parity?1:-1);
        tween(leg,q,len,{x:side*p*.35,y:-p*.4,
          rotation:-side*amplitude+alternate*16},'sine.inOut');
      });
    }

    c.pose(t,'stand',0).view(t,'front',0).face(t,'happy');
    set(gait,0,{x:0,y:0,rotation:0});
    set(c.parts.rotation,0,{rotation:0});
    c.squash(t,1,0);
    // 0..6%: a grin, crouch and inward claws gather the weight.
    c.pose(at(.01),'crouch',.035*d);
    claw(.012,'l','grip',.025); claw(.012,'r','grip',.025);
    c.squash(at(.025),.91,.02*d);
    c.pose(at(.06),'stand',.025*d);
    c.squash(at(.06),1.035,.024*d);
    c.squash(at(.084),1,.016*d);
    if(opts.text) c.say(at(.07),String(opts.text),.17*d);

    // 6..25%: four crossed top-rock steps. The body only travels with a footfall.
    for(let i=0;i<4;i++) {
      const q=.085+i*.039, beat=.039, sign=(i%2?-1:1)*dir;
      legs(q,'step',.007);
      tween(gait,q,beat*.45,{x:sign*stride,y:-p*.85},'power2.out');
      tween(gait,q+beat*.45,beat*.55,{x:0,y:0},'power2.in');
      c.parts.legs.forEach((leg,j) => {
        const lifted=j%2===i%2, side=j<2?-1:1;
        tween(leg,q,beat*.45,{x:lifted?sign*p*.8:0,
          y:lifted?-p*1.8:0,rotation:lifted?side*30:-side*6},'power2.out');
        tween(leg,q+beat*.45,beat*.55,{x:0,y:0,rotation:0},'power2.in');
      });
      claw(q,'l',sign>0?'open':'raised',.009);
      claw(q,'r',sign>0?'raised':'open',.009);
      tween(c.parts.body,q,beat*.45,{rotation:sign*7},'power2.out');
      tween(c.parts.body,q+beat*.45,beat*.55,{rotation:0},'power2.in');
    }

    // 25..37%: loaded squat -> palm plant -> shoulder roll.
    c.face(at(.25),'surprise');
    c.pose(at(.25),'crouch',.045*d);
    c.squash(at(.27),.88,.025*d);
    claw(.295,dir>0?'r':'l','open',.035);
    claw(.295,dir>0?'l':'r','raised',.035);
    legs(.295,'air',.035);
    tween(rig,.295,.035,{rotation:dir*42,y:-p*2,scaleX:1,scaleY:.84},'power2.in');
    floorPose(.33,.04,dir*90,.70,1,'power2.out');
    c.squash(at(.33),1,.035*d);
    c.face(at(.36),'happy');
    // Low shell, pumping scissor legs, two full contact rolls.
    claw(.37,'l','grip',0); claw(.37,'r','grip',0);
    tween(c.parts.claws.l,.37,.012,{x:3*p,y:0,rotation:0});
    tween(c.parts.claws.r,.37,.012,{x:-3*p,y:0,rotation:0});
    legs(.37,'air',0);
    const startAngle=dir*90, rollLen=.255, stops=mills*24;
    for(let i=0;i<stops;i++) {
      const q=.37+i*rollLen/stops, angle=startAngle+dir*360*mills*(i+1)/stops;
      const phase=(i+1)/stops*Math.PI*2*mills*2;
      const back=i%24>=6 && i%24<18;
      // Front/back shell widths match. Switch the painted frame and its joint
      // layouts together; the rig's side-turn morph would detach tucked palms.
      c.view(at(q),back?'back':'front',0);
      set(c.parts.claws.l,q,{x:(back?-3:3)*p,y:0,rotation:0});
      set(c.parts.claws.r,q,{x:(back?3:-3)*p,y:0,rotation:0});
      const legAngles=c.parts.legs.map((_,j)=>
        (back?-1:1)*(j<2?1:-1)*(60+22*Math.sin(phase+(j%2?Math.PI:0))));
      const switchView=i%24===6 || i%24===18;
      if(switchView) c.parts.legs.forEach((leg,j)=>set(leg,q,{
        x:(j<2?-1:1)*p*.35,y:-p*.4,rotation:legAngles[j]}));
      tween(rig,q,rollLen/stops,{x:0,y:contactY(angle,.70,legAngles,['grip','grip'],back),
        rotation:angle,scaleX:1,scaleY:.70},'none');
      c.parts.legs.forEach((leg,j)=>tween(leg,q,rollLen/stops,{
        x:(j<2?-1:1)*p*.35,y:-p*.4,rotation:legAngles[j]},'none'));
    }
    // At the last roll stop the actor is front-facing again.

    // 62.5..69%: the last roll plants the forehead; legs kick upward.
    const headAngle=dir*180+dir*360*mills;
    floorPose(.625,.055,headAngle,1,1,'power2.out');
    claw(.635,'l','raised',.035); claw(.635,'r','raised',.035);
    legs(.635,'run',.035);
    scissor(.67,.02,0,62);
    c.face(at(.67),'closed');

    // 69..83%: HEADSPIN uses six drawn views around a planted head.
    // No whole-body lateral rotation here: the contact point remains fixed.
    spinViews(.69,.14,spins);
    for(let i=0;i<spins*2;i++) scissor(.69+i*.14/(spins*2),.14/(spins*2),i%2,56);
    tween(c.parts.squash,.69,.07,{scaleX:1.04,scaleY:.97},'sine.inOut');
    tween(c.parts.squash,.76,.07,{scaleX:1,scaleY:1},'sine.inOut');

    // 83..89%: brake into an asymmetrical head + palm freeze.
    c.view(at(.83),'front',.025*d);
    c.face(at(.83),'happy');
    const support=dir>0?['raised','open']:['open','raised'];
    floorPose(.83,.032,headAngle+dir*17,1,1,'power2.out',support);
    floorPose(.862,.028,headAngle+dir*11,1,1,'power2.inOut',support);
    claw(.835,dir>0?'l':'r','raised',.028);
    claw(.835,dir>0?'r':'l','open',.028);
    c.parts.legs.forEach((leg,i) => {
      const pose=dir>0?[77,32,-47,-74]:[74,47,-32,-77];
      tween(leg,.835,.04,{x:0,y:-p*.3,rotation:pose[i]},'power2.out');
    });

    // World-aligned extras are children of el, not rotating art.
    // Set up once; every change of visibility and transform is on tl.
    function decor(cls,w,h) {
      const e=document.createElement('div');
      e.className=cls;
      e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;pointer-events:none;opacity:0;overflow:visible;';
      e.setAttribute('data-layout-allow-overflow','true');
      e.setAttribute('data-layout-ignore','true');
      c.el.appendChild(e); return e;
    }
    const fx=decor('crab-breakdance-fx',W,H); fx.style.zIndex='-1';
    set(fx,.865,{opacity:1});
    const palette=['#aa81da','#49bcb0','#e9b947','#d97757','#fbf7e9'];
    // Pixel dust marks the change of support, never substitutes for foot motion.
    for(let i=0;i<8;i++) {
      const chip=decor('crab-breakdance-dust',p*.45,p*.45);
      chip.style.background='#b7a2c9'; chip.style.zIndex='0';
      const side=i%2?1:-1, startX=W*.5+side*p*3, launch=.33+(i%4)*.006;
      set(chip,0,{x:startX,y:H-p*.5,opacity:0});
      tl.fromTo(chip,{x:startX,y:H-p*.5,opacity:.55,scale:1},
        {x:startX+side*p*(2+i*.2),y:H-p*(1.8+i%3),opacity:0,scale:.2,
          duration:.11*d,ease:'power2.out',immediateRender:false},at(launch));
    }

    if(opts.confetti !== false) {
      const count=Math.max(0,Math.min(64,Math.round(finite(opts.count,32))));
      const seed=Math.trunc(finite(opts.seed,7));
      const hash=n=>{const v=Math.sin(n*127.1+seed*17.7)*43758.5453;return v-Math.floor(v);};
      for(let i=0;i<count;i++) {
        const chip=document.createElement('div');
        chip.className='crab-breakdance-confetti';
        const size=p*(.3+hash(i+1)*.25);
        chip.style.cssText='position:absolute;left:0;top:0;width:'+size+'px;height:'+(size*(i%3===0?1:.55))+'px;opacity:0;background:'+palette[i%palette.length]+';';
        fx.appendChild(chip);
        const sx=W*.5+(hash(i+9)-.5)*p*5, sy=H-p*5;
        const dx=(hash(i+47)-.5)*W*1.85, up=p*(10+hash(i+23)*7);
        const q=.865+hash(i+85)*.012, flight=(1-q), rise=flight*.42;
        set(chip,0,{x:sx,y:sy,rotation:0,opacity:0});
        set(chip,q,{opacity:1});
        tl.fromTo(chip,{x:sx},{x:sx+dx,duration:flight*d,ease:'none',immediateRender:false},at(q));
        tl.fromTo(chip,{y:sy},{y:sy-up,duration:rise*d,ease:'power2.out',immediateRender:false},at(q));
        tween(chip,q+rise,flight-rise,{y:sy+p*3},'power2.in');
        tl.fromTo(chip,{rotation:0},{rotation:(i%2?-1:1)*(170+hash(i+62)*280),
          duration:flight*d,ease:'none',immediateRender:false},at(q));
        tween(chip,.975,.025,{opacity:0},'power1.in');
      }
    }
    if(opts.finish === 'stand') {
      // Rotate forward out of the freeze, catch with legs, compress and recover.
      const initialLegs=dir>0?[77,32,-47,-74]:[74,47,-32,-77];
      for(let i=0;i<12;i++) {
        const progress=(i+1)/12, q=.895+i*.055/12;
        const angle=headAngle+dir*(11+169*progress);
        const angles=initialLegs.map(v=>v*(1-progress));
        tween(rig,q,.055/12,{x:0,y:i===11?0:contactY(angle,1,angles,support),
          rotation:angle,scaleX:1,scaleY:1},'none');
        c.parts.legs.forEach((leg,j)=>tween(leg,q,.055/12,{
          x:0,y:-p*.3*(1-progress),rotation:angles[j]},'none'));
      }
      set(rig,.95,{rotation:0,x:0,y:0,scaleX:1,scaleY:1});
      legs(.95,'stand',0);
      claw(.95,'l','grip',.02); claw(.95,'r','grip',.02);
      c.squash(at(.95),.90,.012*d);
      c.squash(at(.962),1,.038*d);
      claw(.973,'l','down',.027); claw(.973,'r','down',.027);
    }
    // Freeze is deliberately held at the end. Stand mode is neutral and chainable.
    return t+d;
  }
  global.Crab.breakdance=build;
  global.Crab.action('breakdance',(c,t,opts) => build(c.tl,c,t,opts));
})(window);
/**
 * carry-box — heavy load, five planted side steps, careful deposit, forehead wipe.
 * Load after gsap.min.js and crab.js. c.do(t,'carry-box',opts) returns c (rig API).
 * Callback returns t + dur. No timers, callbacks, random values, or child timeline.
 *
 * opts:
 * dur: 4.9 seconds (>= 3.5); dir: 'right'|'left'; distance: 12*c.px (positive).
 * x/y: actor's starting top-left. Omit on a fresh rig; after prior travel pass explicitly.
 * kind: 'box'|'file'; boxColor: CSS color; text: optional short label (max 10 chars).
 * weight: 1, clamp .5..1.5; steps: 5, integer 3..8; retreat: 3*c.px (>=0).
 * marker: true; sweat: true.
 *
 * Owns position, view, face, pose, claws and legs until tEnd. Ends front/standing
 * at x + sign*(distance-retreat), y. Deposited load remains in the actor's original parent.
 * Parent must be positioned, with the same local coordinate system as c.el.
 * Initial claw slots are cleared. Do not overlap other actions on these channels.
 * Existing crab.js dispatches (c,t,opts); the four-argument form is also accepted.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const clamp = (v,a,b) => Math.max(a,Math.min(b,v));
  function node(parent, cls, w, h, z) {
    const el = document.createElement('div');
    el.className = cls;
    el.style.cssText = 'position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;z-index:'+z+';';
    el.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(el); return el;
  }
  function paint(parent, rows, p, palette) {
    const svg = document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+rows[0].length+' '+rows.length);
    svg.setAttribute('width',rows[0].length*p); svg.setAttribute('height',rows.length*p);
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='display:block;overflow:visible';
    const paths={};
    rows.forEach((row,y)=>Array.from(row).forEach((key,x)=>{
      if(key!=='.') paths[key]=(paths[key]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.keys(paths).forEach(key=>{
      const path=document.createElementNS(NS,'path');
      path.setAttribute('d',paths[key]); path.setAttribute('fill',palette[key]);
      svg.appendChild(path);
    }); parent.appendChild(svg);
  }
  Crab.action('carry-box', function carryBox(tl, c, t, opts) {
    // The supplied rig passes three arguments, unlike the proposed library signature.
    if(typeof c==='number') { const actor=tl; opts=t||{}; t=c; c=actor; tl=actor.tl; }
    const o=opts||{}, p=c.px;
    const dur=Number(o.dur??4.9);
    if(!Number.isFinite(dur)||dur<3.5) throw new Error('carry-box: dur must be >= 3.5');
    const dir=o.dir==='left'||o.dir===-1?-1:1;
    const distance=Number(o.distance??12*p);
    if(!Number.isFinite(distance)||distance<=0) throw new Error('carry-box: distance must be positive');
    const initial=tl.getChildren(false,true,false).find(tween=>tween.targets().includes(c.el)&&Number.isFinite(tween.vars.x)&&Number.isFinite(tween.vars.y));
    const x=Number(o.x??(initial?initial.vars.x:0)), y=Number(o.y??(initial?initial.vars.y:0));
    if(!Number.isFinite(x)||!Number.isFinite(y)) throw new Error('carry-box: x/y must be finite');
    const endX=x+dir*distance, groundY=y+16*p;
    const retreat=Number(o.retreat??3*p);
    if(!Number.isFinite(retreat)||retreat<0) throw new Error('carry-box: retreat must be >= 0');
    const restX=endX-dir*retreat;
    const weight=clamp(Number(o.weight)||1,.5,1.5);
    const steps=clamp(Math.round(Number(o.steps)||5),3,8);
    const A=u=>t+dur*u, D=u=>dur*u;
    const set=(el,vars,u)=>tl.set(el,{...vars,immediateRender:A(u)===0},A(u));
    const tween=(el,from,to,u,len,ease='power2.inOut')=>
      tl.fromTo(el,from,{...to,duration:D(len),ease,immediateRender:false},A(u));
    const rows=o.kind==='file'
      ? ['.kkkkkkkkkk...','.kwwwwwwwwkk..','.kwwwwwwwwkhk.','.kwwwwwwwwkhhk','.kwwwwwwwwkkkk','.kwbbbbbbwwwwk','.kwwwwwwwwwwwk','.kkkkkkkkkkkkk']
      : ['kkkkkkkkkkkkkk','kttttthhttttdk','krrrrrhhrrrrdk','krrrrrhhrrrrdk','krwwwwwwrrrrdk','krwbbbbwrrrrdk','krrrrrrrrrrrdk','kkkkkkkkkkkkkk'];
    const colors={k:'#69432e',r:o.boxColor||'#d5a36b',t:'#e8c28d',d:'#b57e4e',h:'#fff0bd',w:'#fff4dc',b:'#856344'};
    if(o.kind==='file') { colors.k='#454c72'; colors.w=o.boxColor||'#dce4fb'; colors.h='#a6b5df'; colors.b='#8a9dcf'; }
    function makeBox(parent,cls,z) {
      const box=node(parent,cls,14*p,8*p,z); box.style.transformOrigin='50% 100%';
      paint(box,o.text?rows.map(row=>row.replace(/b/g,'w')):rows,p,colors);
      if(o.text) {
        const label=node(box,'carry-box-label',6*p,1.5*p,1);
        label.style.cssText+='left:'+2*p+'px;top:'+4.3*p+'px;color:'+colors.k+';font:700 '+p*.66+'px monospace;text-align:center;white-space:nowrap;';
        label.textContent=String(o.text).slice(0,10);
      }
      return box;
    }
    // Two identical prebuilt drawings switch at exact contact. No DOM reparenting
    // during playback. The floor drawing also serves the initial pickup location.
    const carried=makeBox(c.parts.squash,'carry-box-held',2);
    const floor=makeBox(c.el.parentElement,'carry-box-ground',Number(c.el.style.zIndex||5)+1);
    const shadow=node(c.el.parentElement,'carry-box-shadow',15*p,.38*p,1);
    shadow.style.background='#67432924';
    const marker=node(c.el.parentElement,'carry-box-target',16*p,.8*p,1);
    marker.style.borderLeft=p*.25+'px solid #85a596'; marker.style.borderRight=p*.25+'px solid #85a596';
    marker.style.borderBottom=p*.25+'px solid #85a596';
    const sweat=node(c.parts.body,'carry-box-sweat',3*p,4*p,6);
    paint(sweat,['.b.','bbb','bbb','.b.'],p*.5,{b:'#69b5d4'});
    sweat.style.left=(dir>0?16:1)*p+'px'; sweat.style.top=-p+'px';
    const wipeSide=dir>0?'r':'l';
    // Articulated shoulder + hand translation is intentional, not a center spin.
    // Audit the actor bounds and inspect the wrist in snapshots; this one internal
    // joint is excluded from the generic center-of-rotation layout heuristic.
    c.parts.claws[wipeSide].setAttribute('data-layout-ignore','true');
    const cloth=node(c.anchors[wipeSide],'carry-box-cloth',3*p,2*p,7);
    cloth.style.left=-1.5*p+'px'; cloth.style.top=.5*p+'px';
    paint(cloth,['www','wss'],p,{w:'#fff8e8',s:'#c5d5db'});
    const dust=[-1,1].map(side=>{
      const e=node(c.el.parentElement,'carry-box-dust',p*.6,p*.6,8);
      e.style.background='#bea98b'; return {e,side};
    });
    // Static floor coordinates also define the pre-roll drawing. GSAP's
    // exact-zero rewind must not remove a load that is present from t=0.
    floor.style.left=(x+3*p)+'px'; floor.style.top=(y+8*p)+'px';
    shadow.style.left=(x+2.5*p)+'px'; shadow.style.top=groundY+'px';
    marker.style.left=(endX+2*p)+'px'; marker.style.top=(groundY+.35*p)+'px';
    floor.style.opacity=shadow.style.opacity=t===0?'1':'0';
    marker.style.opacity=t===0&&o.marker!==false?'1':'0';
    tl.set([carried,sweat,cloth,...dust.map(v=>v.e)],{opacity:0,immediateRender:true},0);
    if(t>0) tl.set([floor,shadow,marker],{opacity:0,immediateRender:true},0);
    set(carried,{x:3*p,y:8*p,rotation:0,scaleX:1,scaleY:1},0);
    set(floor,{x:0,y:0,rotation:0,scaleX:1,scaleY:1,opacity:1},0);
    set(shadow,{x:0,y:0,opacity:1},0);
    set(marker,{x:0,y:0,opacity:o.marker===false?0:1},0);
    c.view(t,'front',0).pose(t,'stand',0).rotate(t,0,0).squash(t,1,0);
    c.moveTo(t,x,y,0,{gait:'none'}).hold(t,null,'l').hold(t,null,'r').face(t,'normal');
    tl.set(c.parts.body,{y:0,scaleY:1,rotation:0,transformOrigin:'50% 100%'},t);

    // Reach down, brace, test the load. Feet stay on the ground.
    c.face(A(.055),'tired');
    c.squash(A(.035),.90,D(.065)).squash(A(.10),1,D(.06));
    c.legs(A(.05),'crouch',D(.07));
    ['l','r'].forEach(side=>{
      const sign=side==='l'?1:-1;
      c.claw(A(.05),side,'grip',D(.035));
      tween(c.parts.claws[side],{x:-sign*p,y:-p,rotation:0},{x:sign*3*p,y:4*p,rotation:0},.085,.075);
    });
    c.face(A(.14),'closed');
    // Pickup handoff is pixel-identical at neutral global pose.
    set(floor,{opacity:0},.16); set(shadow,{opacity:0},.16); set(carried,{opacity:1},.16);
    tween(carried,{y:8*p},{y:7.7*p},.16,.055,'power2.in');
    tween(carried,{y:7.7*p},{y:4.5*p},.215,.075,'power3.out');
    tween(c.parts.body,{y:0,scaleY:1},{y:p*.6,scaleY:.94},.16,.055);
    tween(c.parts.body,{y:p*.6,scaleY:.94},{y:0,scaleY:1},.215,.075);
    ['l','r'].forEach(side=>{
      tween(c.parts.claws[side],{y:4*p},{y:3.7*p},.16,.055,'power2.in');
      tween(c.parts.claws[side],{y:3.7*p},{y:.5*p},.215,.075,'power3.out');
    });
    c.legs(A(.235),'stand',D(.03)); c.face(A(.265),'tired');

    // Planted side gait. Root travel is canceled on each stance foot; swing feet
    // lift, pass, then land. No continuous glide and no walk-loop timer.
    const start=.29, span=.39, stepTime=span/steps, stride=dir*distance/steps;
    const legSprite=(j,name,u)=>{
      Object.entries(c.parts.legSprites[j]).forEach(([state,el])=>set(el,{opacity:state===name?1:0},u));
    };
    c.parts.legs.forEach((leg,j)=>{
      tween(leg,{x:0,y:0,rotation:0},{x:(j%2===0?1:-1)*stride/2,y:0,rotation:0},.27,.02);
    });
    let bodyAngle=0, boxAngle=0;
    for(let i=0;i<steps;i++) {
      const u=start+i*stepTime, bx=x+i*stride, sway=(i%2?1:-1)*weight;
      const extra=i===Math.floor(steps/2)?1.7:1;
      tween(c.el,{x:bx,y},{x:bx+stride,y},u,stepTime,'power1.inOut');
      c.parts.legs.forEach((leg,j)=>{
        const stance=j%2===i%2;
        legSprite(j,stance?'stand':'step',u);
        if(stance) tween(leg,{x:stride/2,y:0,rotation:0},{x:-stride/2,y:0,rotation:0},u,stepTime,'power1.inOut');
        else {
          tween(leg,{x:-stride/2,y:0,rotation:0},{x:0,y:-p*1.35,rotation:(j<2?-1:1)*16},u,stepTime*.5);
          tween(leg,{x:0,y:-p*1.35,rotation:(j<2?-1:1)*16},{x:stride/2,y:0,rotation:0},u+stepTime*.5,stepTime*.5);
        }
        legSprite(j,'stand',u+stepTime);
      });
      const old=bodyAngle;
      tween(c.parts.body,{y:0,rotation:old},{y:p*.45*extra,rotation:sway*2*extra},u,stepTime*.46);
      tween(c.parts.body,{y:p*.45*extra},{y:0},u+stepTime*.46,stepTime*.54);
      const previous=boxAngle;
      tween(carried,{y:4.5*p,rotation:previous},{y:(4.5+.5*extra)*p,rotation:sway*3*extra},u,stepTime*.56);
      tween(carried,{y:(4.5+.5*extra)*p},{y:4.5*p},u+stepTime*.56,stepTime*.44);
      ['l','r'].forEach(side=>{
        tween(c.parts.claws[side],{y:.5*p},{y:(.5+.5*extra)*p},u,stepTime*.56);
        tween(c.parts.claws[side],{y:(.5+.5*extra)*p},{y:.5*p},u+stepTime*.56,stepTime*.44);
      });
      bodyAngle=sway*2*extra; boxAngle=sway*3*extra;
      if(i===Math.floor(steps/2)) { c.face(A(u),'surprise'); c.face(A(u+stepTime*.7),'tired'); }
    }
    if(o.sweat!==false) {
      set(sweat,{opacity:1,y:0},.405);
      tween(sweat,{y:0,opacity:1},{y:p*1.2,opacity:0},.405,.12);
    }

    // Brake, then bend the knees and lower the box; its base lands exactly at
    // y + 16px-grid units, not below the floor.
    const lastSway=boxAngle;
    tween(carried,{rotation:lastSway},{rotation:0},.68,.028);
    tween(c.parts.body,{y:0,rotation:bodyAngle},{y:p*1.5,scaleY:.89,rotation:0},.68,.09);
    c.legs(A(.68),'crouch',D(.04));
    tween(carried,{y:4.5*p},{y:8*p},.708,.072,'power2.in');
    ['l','r'].forEach(side=>tween(c.parts.claws[side],{y:.5*p},{y:4*p},.708,.072,'power2.in'));
    set(carried,{opacity:0},.78);
    set(floor,{x:dir*distance,y:0,opacity:1},.78);
    set(shadow,{x:dir*distance,y:0,opacity:1},.78);
    if(o.marker!==false) set(marker,{borderColor:'#529277'},.78);
    dust.forEach(({e,side})=>{
      const dx=endX+(side<0?2:18)*p;
      set(e,{x:dx,y:groundY-p*.15,opacity:.65},.78);
      tween(e,{x:dx,y:groundY-p*.15,opacity:.65},{x:dx+side*p*1.2,y:groundY-p,opacity:0},.78,.045,'power2.out');
    });

    // Load off: unfold, glance at the destination, wipe brow, recover.
    c.face(A(.79),'closed'); c.claw(A(.79),'l','open',D(.02)).claw(A(.79),'r','open',D(.02));
    tween(c.parts.body,{y:p*1.5,scaleY:.89,rotation:0},{y:0,scaleY:1,rotation:0},.80,.05,'back.out(1.2)');
    c.legs(A(.80),'stand',D(.015));
    c.view(A(.79),dir>0?'34-r':'34-l',D(.02)).view(A(.82),'front',D(.02));
    // One lighter recovery step opens a visible gap from the deposited load.
    if(retreat>0) {
      const back=-dir*retreat;
      c.parts.legs.forEach((leg,j)=>tween(leg,{x:0,y:0,rotation:0},{x:(j%2===0?1:-1)*back/2,y:0,rotation:0},.82,.02));
      tween(c.el,{x:endX,y},{x:restX,y},.84,.04,'power1.inOut');
      c.parts.legs.forEach((leg,j)=>{
        const stance=j%2===0;
        legSprite(j,stance?'stand':'step',.84);
        if(stance) tween(leg,{x:back/2,y:0,rotation:0},{x:-back/2,y:0,rotation:0},.84,.04,'power1.inOut');
        else {
          tween(leg,{x:-back/2,y:0,rotation:0},{x:0,y:-p,rotation:(j<2?-1:1)*12},.84,.02);
          tween(leg,{x:0,y:-p,rotation:(j<2?-1:1)*12},{x:back/2,y:0,rotation:0},.86,.02);
        }
        legSprite(j,'stand',.88);
        tween(leg,{x:stance?-back/2:back/2,y:0,rotation:0},{x:0,y:0,rotation:0},.88,.02);
      });
    }
    c.claw(A(.81),'l','down',D(.05)).claw(A(.81),'r','down',D(.05));
    c.face(A(.85),'tired');
    const wipe=dir>0?'r':'l', other=wipe==='r'?'l':'r', s=wipe==='r'?-1:1;
    c.claw(A(.875),wipe,'grip',0);
    set(cloth,{opacity:1},.875);
    tween(c.parts.claws[wipe],{x:0,y:0,rotation:0},{x:s*4*p,y:-4*p,rotation:s*20},.875,.035,'power2.out');
    if(o.sweat!==false) set(sweat,{opacity:1,y:0},.85);
    c.face(A(.905),'closed');
    tween(c.parts.claws[wipe],{x:s*4*p,y:-4*p,rotation:s*20},{x:s*7*p,y:-4.3*p,rotation:s*32},.91,.035);
    set(sweat,{opacity:0},.925);
    tween(c.parts.claws[wipe],{x:s*7*p,y:-4.3*p,rotation:s*32},{x:s*4.5*p,y:-4*p,rotation:s*16},.945,.02);
    set(cloth,{opacity:0},.965);
    c.claw(A(.965),wipe,'down',D(.035)); c.claw(A(.965),other,'down',D(.035));
    c.face(A(.98),'happy');
    return t+dur;
  });
})(window);
/**
 * clone-split — one crab becomes 3–5 independently rigged workers.
 * Load after gsap.min.js and crab.js. Build-time scheduling only.
 *
 * c.do(t, 'clone-split', {
 *   dur:5.2, count:4, origin:{x:300,y:700},
 *   colors:['blue','purple','green','yellow'],
 *   tasks:['book','pencil','wrench','laptop'],
 *   targets:[{x:245,y:730},{x:835,y:730},{x:245,y:1430},{x:835,y:1430}],
 *   scale:.68, direction:1, stations:true, restore:false
 * });
 * targets = CENTER x and FOOT y, in the source host's parent coordinates.
 * origin = source TOP-LEFT at action start; required after earlier movement.
 * Defaults use the source's build-time position; no runtime position reads.
 * count includes every resulting worker: the original is hidden at the split.
 * End: workers stay at their tasks; restore:true instead clears them and shows
 * the original, neutral, at the origin. A new invocation clears the older layer.
 * c.cloneSplit = {end, actors, targets, layer, origin}; c.do itself returns c.
 *
 * The installed rig invokes action(c,t,opts), NOT action(tl,c,t,opts).
 * The adapter below accepts both contracts; build(tl,c,t,opts) returns tEnd.
 */
(function(global) {
  'use strict';
  let serial = 0;
  const NS = 'http://www.w3.org/2000/svg';
  const PALETTE = ['blue','purple','green','yellow','pink'];
  const TASKS = ['book','pencil','wrench','laptop','magnifier'];
  const finite = (n,label) => {
    if (!Number.isFinite(n)) throw new Error('clone-split: finite '+label+' required');
    return n;
  };
  function node(parent,cls,w,h) {
    const e=document.createElement('div');
    e.className=cls;
    e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;pointer-events:none;overflow:visible;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e);
    return e;
  }
  function propIcon(parent,name,unit) {
    const rows=Crab.drawings.props[name].rows;
    const w=Math.max(...rows.map(r=>r.length)),h=rows.length;
    const svg=document.createElementNS(NS,'svg');
    svg.setAttribute('width',w*unit);svg.setAttribute('height',h*unit);
    svg.setAttribute('viewBox','0 0 '+w+' '+h);
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='position:absolute;display:block;left:0;top:0;';
    const ink={k:'#24232c',w:'#fff8e8',s:'#b4c4d3',l:'#eaf5ff',b:'#80513a',r:'#b87f52',g:'#f2c64c',h:'#ffe99a',d:'#ac7923',c:'#dc705c',p:'#a874d8',t:'#55beb2',f:'#a32946',n:'#515079',u:'#719eee',o:'currentColor'};
    const paths={};
    rows.forEach((row,y)=>[...row].forEach((key,x)=>{
      if(key!=='.') paths[key]=(paths[key]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.entries(paths).forEach(([key,d])=>{
      const p=document.createElementNS(NS,'path');
      p.setAttribute('fill',ink[key]);p.setAttribute('d',d);svg.appendChild(p);
    });
    parent.appendChild(svg);
    return {el:svg,w:w*unit,h:h*unit};
  }
  function shadow(actor) {
    const e=node(actor.el,'clone-split-shadow',actor.width*.76,actor.px);
    e.style.left=actor.width*.12+'px';e.style.top=actor.height+actor.px*.25+'px';
    e.style.background='#24232c18';e.style.zIndex='-1';
    e.style.clipPath='polygon(10% 0,90% 0,90% 25%,100% 25%,100% 75%,90% 75%,90% 100%,10% 100%,10% 75%,0 75%,0 25%,10% 25%)';
    return e;
  }
  // Keep hip pivots inside the shell. The stock run sprites translate their
  // roots sideways; a narrow 3/4 shell can expose that root as a visible gap.
  // Here the full stand legs rotate/shorten at their attached top joint.
  function groundedRun(tl,a,start,x,y,dur) {
    a.moveTo(start,x,y,dur,{gait:'none',ease:'none'}).legs(start,'stand',0);
    const steps=Math.max(4,Math.round(dur/.115)),step=dur/steps,p=a.px;
    for(let k=0;k<steps;k++){
      const q=start+k*step,phase=k%2?1:-1;
      tl.to(a.parts.gait,{y:-p*.28,duration:step*.5,ease:'power1.out',immediateRender:false},q);
      tl.to(a.parts.gait,{y:0,duration:step*.5,ease:'power1.in',immediateRender:false},q+step*.5);
      a.parts.legs.forEach((leg,j)=>{
        const lift=(j+k)%2===0;
        tl.to(leg,{x:0,y:-p*.16,rotation:phase*(j<2?-1:1)*19,
          scaleY:lift?.86:1.13,duration:step*.5,ease:'power1.inOut',immediateRender:false},q);
        tl.to(leg,{x:0,y:0,rotation:0,scaleY:1,duration:step*.5,
          ease:'power1.inOut',immediateRender:false},q+step*.5);
      });
    }
    a.legs(start+dur,'stand',0);
  }
  function build(tl,c,t,o={}) {
    const d=finite(o.dur??5.2,'dur');
    if(d<2.6) throw new Error('clone-split: dur must be >= 2.6 seconds');
    const count=o.count??4;
    if(!Number.isInteger(count)||count<3||count>5) throw new Error('clone-split: count must be 3, 4 or 5');
    const scale=finite(o.scale??(count===5?.60:.68),'scale');
    if(scale<.35||scale>1) throw new Error('clone-split: scale must be .35–1');
    const direction=o.direction??1;
    if(direction!==1&&direction!==-1) throw new Error('clone-split: direction must be 1 or -1');
    const origin={
      x:finite(o.origin?.x??Number(gsap.getProperty(c.el,'x')),'origin.x'),
      y:finite(o.origin?.y??Number(gsap.getProperty(c.el,'y')),'origin.y')
    };
    const cx=origin.x+c.width/2,fy=origin.y+c.height,p=c.px;
    const offsets=count===3?[[-13,5],[0,-16],[13,5]]:
      count===4?[[-12,-15],[12,-15],[-12,14],[12,14]]:
      [[-13,-16],[13,-16],[-13,11],[13,11],[0,27]];
    if(o.targets&&(!Array.isArray(o.targets)||o.targets.length!==count))
      throw new Error('clone-split: targets length must equal count');
    const targets=(o.targets||offsets.map(([x,y])=>({x:cx+x*p,y:fy+y*p})))
      .map((v)=>({x:cx+direction*(finite(v.x,'target.x')-cx),y:finite(v.y,'target.y')}));
    const tasks=Array.from({length:count},(_,i)=>o.tasks?.[i]??TASKS[i]);
    tasks.forEach(name=>{
      if(!Crab.names.props.includes(name)) throw new Error('clone-split: unknown task prop '+name);
    });
    const colors=Array.from({length:count},(_,i)=>o.colors?.[i]??PALETTE[i]);
    const at=q=>t+d*q;
    const set=(e,v,q)=>tl.set(e,{...v,immediateRender:at(q)===0},at(q));
    const tween=(e,v,q,len,ease='power2.inOut')=>tl.to(e,{...v,duration:d*len,ease,immediateRender:false},at(q));
    const previous=c.cloneSplit;
    if(previous) tl.set(previous.layer,{opacity:0,immediateRender:false},t);
    const layer=node(c.el.parentElement,'clone-split-layer',1,1);
    layer.dataset.cloneSplit=String(++serial);
    // Source lives above the children until release, then disappears as a whole.
    c.show(t).view(t,'front',d*.025).pose(t,'stand',d*.025)
      .rotate(t,0,d*.025).squash(t,1,d*.025);
    c.moveTo(t,origin.x,origin.y,0,{gait:'none'});
    c.hold(t,null,'l').hold(t,null,'r').hold(t,null,'head');
    const mainShadow=c.cloneSplitShadow||(c.cloneSplitShadow=shadow(c));
    set(mainShadow,{opacity:1,scaleX:1},0);
    c.face(at(.025),'happy').face(at(.08),'blink');
    c.pose(at(.085),'stand',d*.055).squash(at(.10),.90,d*.04);
    c.face(at(.14),'closed').squash(at(.145),.78,d*.045);
    // The shake is on the pivot, leaving world position and feet anchored.
    [[.15,-p*.16],[.17,p*.16],[.19,-p*.12],[.21,0]].forEach(([q,x])=>tween(c.parts.rotation,{x},q,.018,'none'));
    tween(mainShadow,{scaleX:1.24},.10,.08,'power1.in');
    c.pose(at(.205),'stand',d*.025).squash(at(.205),1.16,d*.025)
      .face(at(.22),'surprise').claw(at(.205),'l','open',d*.025)
      .claw(at(.205),'r','open',d*.025);
    c.hide(at(.235));
    c.pose(at(.26),'stand',d*.03).squash(at(.26),1,d*.03).face(at(.30),'normal');
    tween(c.parts.rotation,{x:0},.26,.02);
    const actors=[];
    targets.forEach((target,i)=>{
      const host=node(layer,'clone-split-worker',c.width,c.height);
      host.dataset.worker=String(i+1);
      const a=Crab(tl,host,{x:origin.x,y:origin.y,px:p,color:colors[i],view:'front',hidden:true,zIndex:10+i});
      actors.push(a);
      const sh=shadow(a);
      tl.set(host,{scale:1,transformOrigin:'50% 100%'},0);
      tl.set(sh,{opacity:0},0);
      const hand=target.x<cx?'r':'l';
      const sign=target.x<cx?-1:1;
      // Shared silhouette at release, then distinct colored, airborne bodies.
      a.show(at(.235)).face(at(.235),'surprise');
      a.pose(at(.235),'jump',d*.02).legs(at(.235),'stand',d*.02).squash(at(.235),1.16,0);
      a.parts.legs.forEach((leg,j)=>{
        tween(leg,{x:0,y:-p*.25,rotation:(j<2?-1:1)*25,scaleY:.92},.255,.055);
      });
      const stage={x:cx+(target.x-cx)*.74,y:fy+(target.y-fy)*.62};
      a.moveTo(at(.235),stage.x-c.width/2,stage.y-c.height,d*.205,{gait:'none',ease:'power2.out'});
      tween(host,{scale},.235,.17,'power2.out');
      a.rotate(at(.235),sign*(i%2?-9:9),d*.11);
      a.squash(at(.275),1,d*.09);
      a.pose(at(.44),'stand',d*.025).squash(at(.44),.86,d*.025)
        .face(at(.44),'blink').rotate(at(.44),0,d*.04);
      set(sh,{opacity:1},.44);
      tween(a.parts.legs,{scaleY:1},.44,.025);
      a.pose(at(.475),'stand',d*.04).squash(at(.475),1,d*.04).face(at(.49),'happy');
      // A brief readable squad pose. Then a turn, anticipation, and real steps.
      a.claw(at(.505),hand,'raised',d*.025);
      a.view(at(.54),target.x===cx?'front':sign<0?'34-l':'34-r',d*.055);
      a.face(at(.565),'normal');
      a.claw(at(.57),hand,'down',d*.03);
      a.squash(at(.575),.92,d*.025).squash(at(.60),1,d*.03);
      const run=.605+i*.008,runDur=.18;
      a.rotate(at(run),sign*5,d*.025);
      groundedRun(tl,a,at(run),target.x-c.width/2,target.y-c.height,d*runDur);
      const stop=run+runDur;
      a.rotate(at(stop),-sign*7,d*.023).squash(at(stop),.88,d*.023);
      a.pose(at(stop),'stand',d*.023);
      a.view(at(stop+.025),'front',d*.04);
      a.pose(at(stop+.03),'stand',d*.035)
        .rotate(at(stop+.03),0,d*.035).squash(at(stop+.03),1,d*.035);
      const work=stop+.075;
      a.hold(at(work),tasks[i],hand).claw(at(work),hand,'grip',d*.018);
      const held=a.parts.props[hand][tasks[i]];
      tl.set(held,{scale:.58},0);
      a.face(at(work),'happy');
      const amplitude=tasks[i]==='wrench'?18:tasks[i]==='pencil'?10:5;
      // Finite task-specific joint motions. No callback, DOM writes, or clock.
      for(let j=0;j<3;j++){
        const q=work+j*.028;
        tween(a.parts.claws[hand],{rotation:sign*amplitude,y:-p*1.25},q,.012,'power1.out');
        tween(a.parts.claws[hand],{rotation:0,y:-p},q+.012,.016,'power1.inOut');
      }
      a.face(at(work+.06),'blink').face(at(work+.075),'happy');
      if(o.stations!==false){
        const station=node(layer,'clone-split-station',p*14.5,p*4.75);
        station.style.left=target.x-p*7.25+'px';
        station.style.top=target.y+p*1.25+'px';
        station.style.background='#fffaf0';
        station.style.border=p*.16+'px solid '+(Crab.names.colors[colors[i]]||colors[i]);
        station.style.boxShadow=p*.25+'px '+p*.25+'px 0 #24232c0d';
        station.style.zIndex='1';
        station.style.opacity='0';
        const icon=propIcon(station,tasks[i],p*.27);
        icon.el.style.left=p*.75+'px';icon.el.style.top=(p*4.4-icon.h)/2+'px';
        const bar=node(station,'clone-split-task-bar',p*7.8,p*.48);
        bar.style.left=p*5.3+'px';bar.style.top=p*2.65+'px';
        bar.style.background='#dedbd3';
        const fill=node(bar,'clone-split-task-fill',p*7.8,p*.48);
        fill.style.background=Crab.names.colors[colors[i]]||colors[i];
        fill.style.transformOrigin='0% 50%';
        const lines=node(station,'clone-split-task-lines',p*6.6,p*.37);
        lines.style.left=p*5.3+'px';lines.style.top=p*1.25+'px';
        lines.style.background='#24232c';
        const line2=node(station,'clone-split-task-line',p*4.8,p*.25);
        line2.style.left=p*5.3+'px';line2.style.top=p*1.90+'px';
        line2.style.background='#b7b4ac';
        set(station,{opacity:0,y:p*.8},0);set(fill,{scaleX:0},0);
        tween(station,{opacity:1,y:0},stop+.035,.04,'power2.out');
        tween(fill,{scaleX:1},work,.10,'none');
        tween(icon.el,{scale:1.08},work,.02,'power1.out');
        tween(icon.el,{scale:1},work+.02,.035,'power1.inOut');
      }
    });
    const end=t+d;
    if(o.restore){
      tl.set(layer,{opacity:0,immediateRender:false},end);
      c.show(end).pose(end,'stand',0).face(end,'normal').squash(end,1,0).rotate(end,0,0);
      tl.set(mainShadow,{scaleX:1},end);
    }
    c.cloneSplit={end,actors,targets,layer,origin};
    return end;
  }
  Crab.action('clone-split',function(first,second,third,fourth){
    return first?.tl ? build(first.tl,first,second,third||{}) : build(first,second,third,fourth||{});
  });
})(window);
/**
 * coffee — tired wait -> weighted lift -> sip/swallow -> wait -> contented sigh.
 * Load after local GSAP and crab.js. c.do(t, 'coffee', opts) is chainable.
 * opts: dur=4.8 (>=3), wait=.65 (0..dur-2.8), side='r'|'l',
 *       cupColor='#4b9485', steamColor='#9b8873', steam=true, keepCup=false.
 * The callback accepts both (tl,c,t,opts) and Crab 1.0's (c,t,opts);
 * it returns t+dur, although Crab 1.0 do() itself returns the actor.
 * Owns views, face, pose/squash, both claws, outer feet and the selected prop
 * slot for the whole interval. Call subsequent actions at t+dur or later.
 * Body does not travel; allow 11*px beyond the cup-side edge and 7*px above.
 * All drawing is prebuilt; all changing state belongs to the supplied tl.
 */
(function(global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function group(parent, name, w, h) {
    const e = document.createElement('div');
    e.className = name;
    e.style.cssText = 'position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;opacity:0;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e);
    return e;
  }
  function pixel(parent, name, rows, px, colors, angle=0, pivot=[1,4]) {
    const w = Math.max(...rows.map(r=>r.length));
    const e = group(parent, name, w*px, rows.length*px);
    const svg = document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+rows.length);
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    const art = document.createElementNS(NS,'g');
    if(angle) art.setAttribute('transform','rotate('+angle+' '+pivot[0]+' '+pivot[1]+')');
    svg.appendChild(art);
    const paths = {};
    rows.forEach((row,y)=>Array.from(row).forEach((key,x)=>{
      if(key!=='.') paths[key] = (paths[key]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.entries(paths).forEach(([key,d])=>{
      const p = document.createElementNS(NS,'path');
      p.setAttribute('d',d); p.setAttribute('fill',colors[key]);
      art.appendChild(p);
    });
    e.appendChild(svg);
    return e;
  }
  Crab.action('coffee', function(tl,c,t,opts) {
    // The distributed Crab 1.0 dispatches fn(c,t,opts), not fn(tl,c,t,opts).
    if(tl && tl.el && tl.tl) { opts=t||{}; t=c; c=tl; tl=c.tl; }
    const o = opts || {};
    const dur = o.dur ?? 4.8, wait = o.wait ?? Math.min(.65,Math.max(0,dur-2.8)), side = o.side ?? 'r';
    if(!Number.isFinite(t)||t<0) throw new Error('coffee: t must be non-negative');
    if(!Number.isFinite(dur)||dur<3) throw new Error('coffee: dur must be >= 3');
    if(!Number.isFinite(wait)||wait<0||wait>dur-2.8) throw new Error('coffee: wait must be 0..dur-2.8');
    if(side!=='r'&&side!=='l') throw new Error('coffee: side must be r or l');
    const px = c.px, s = side==='r'?1:-1, other = side==='r'?'l':'r';
    const view = side==='r'?'side-r':'side-l', three = side==='r'?'34-r':'34-l';
    const end = t+dur, k = (dur-wait)/4.15;
    // Stretch the waiting beat independently; all other beats keep their ratio.
    const at = x => t+(x<=2.55?x*k:x<3.2?2.55*k+(x-2.55)*wait/.65:(x-.65)*k+wait);
    const set = (target,vars,x) => {
      if(!target || (typeof target.length==='number'&&target.length===0)) return;
      return tl.set(target,{...vars,immediateRender:at(x)===0},at(x));
    };
    const tween = (target,vars,a,b,ease='power2.inOut') => tl.to(target,{
      ...vars,duration:at(b)-at(a),ease,immediateRender:false
    },at(a));
    const initial = e => tl.set(e,{opacity:0,immediateRender:true},0);
    const oldBones = c.el.querySelectorAll('.coffee-arm');
    const oldSmiles = c.el.querySelectorAll('.coffee-smile');
    set(oldBones,{opacity:0},0); set(oldSmiles,{opacity:0},0);

    c.view(t,'front',0);
    c.pose(t,'stand',0);
    c.face(t,'tired');
    // Crab 1.0 paints profile seams outside the two clipped corner pixels.
    // Mask those two decorative seam layers during this action only.
    const seams = ['side-r','side-l'].map(v=>c.parts.bodySprites[v].querySelector('.crab-shell'));
    set(seams,{opacity:0},0);
    set(seams,{opacity:1},4.8);
    c.hold(t,'coffee',side);
    c.claw(t,side,'grip',0);
    const prop = c.parts.props[side].coffee;
    const stock = prop.querySelector('svg');
    set(prop.querySelectorAll('.coffee-art'),{opacity:0},0);
    set(stock,{opacity:0},0);
    // Keep the native prop slot, so any later c.hold() clears this mug too.
    const mug = group(prop,'coffee-art',9*px,8*px);
    initial(mug); set(mug,{opacity:1},0);
    const rows = [
      '.........','.........','.........','bbbbbbb..',
      'kwwwwwkkk','kwchwwk.k','kwcccwkkk','.kkkkk...'
    ];
    const cupRows = s===1?rows:rows.map(r=>Array.from(r).reverse().join(''));
    const cupInk = {k:'#45392f',w:'#fff8e8',h:'#ffffff',b:'#80513a',c:o.cupColor??'#4b9485'};
    // Five prepainted tilt poses. Rotation is around the hand, with no CSS
    // rotation on the moving native slot and no render-time SVG construction.
    const cups = [0,6,13,20,26].map(angle=>{
      const e=pixel(mug,'coffee-cup',cupRows,px,cupInk,-s*angle,[s===1?1:8,4]);
      initial(e); return e;
    });
    function cupPose(x,index) { cups.forEach((e,i)=>set(e,{opacity:i===index?1:0},x)); }
    cupPose(0,0);
    cupPose(1.43,1); cupPose(1.49,2); cupPose(1.55,3); cupPose(1.61,4);
    cupPose(2.12,3); cupPose(2.2,2); cupPose(2.28,1); cupPose(2.38,0);
    set(prop,{x:s===1?0:-7*px,y:0,scale:1,rotation:0,
      transformOrigin:(s===1?1:8)*px+'px '+4*px+'px'},0);

    // A short pixel forearm joins shoulder to the lowered hand at every pose.
    const arm = pixel(c.parts.clawLayouts[side],'coffee-arm',
      ['oo','oo','oo','oo','oo','oo','oo'],px,{o:'currentColor'});
    arm.style.left='0px'; arm.style.top=2*px+'px'; arm.style.transformOrigin='50% 0%';
    arm.style.zIndex='0';
    set(c.parts.claws[side],{zIndex:1},0);
    set(c.parts.claws[side],{zIndex:0},4.8);
    initial(arm); set(arm,{opacity:1,scaleY:4/7},0);
    set(c.parts.claws[side],{x:s*px,y:5*px,rotation:0},0);
    function hand(a,b,y,rot=0,x=s) {
      tween(c.parts.claws[side],{x:x*px,y:y*px,rotation:rot},a,b);
      tween(arm,{scaleY:Math.max(.12,(y-1)/7),x:(x-s)*px*.5},a,b);
    }

    // Three repeating, staggered pixel wisps; finite, fully seekable tweens.
    if(o.steam!==false) {
      const shapes = [['.ss','ss.','.ss'],['s.','ss','.s'],['.s','ss','s.']];
      for(let i=0;i<3;i++) {
        const emitter = group(mug,'coffee-steam-emitter',2*px,3*px);
        const ex=s===1?1.4+i*1.7:6.2-i*1.7, ey=2.6, gripX=s===1?1:8;
        emitter.style.left=ex*px+'px'; emitter.style.top=ey*px+'px';
        initial(emitter); set(emitter,{opacity:1,x:0,y:0},0);
        const angle=-s*26*Math.PI/180, dx=ex-gripX, dy=ey-4;
        tween(emitter,{x:(dx*Math.cos(angle)-dy*Math.sin(angle)-dx)*px,
          y:(dx*Math.sin(angle)+dy*Math.cos(angle)-dy)*px},1.43,1.64);
        tween(emitter,{x:0,y:0},2.12,2.42);
        const wisp = pixel(emitter,'coffee-steam',shapes[i],px*.62,{s:o.steamColor??'#9b8873'});
        initial(wisp);
        const cycle=.9*k;
        for(let n=0;n<Math.ceil(dur/cycle);n++) {
          const begin=t+n*cycle+i*cycle*.22;
          if(begin>=end) break;
          const length=Math.min(cycle*.9,end-begin);
          tl.fromTo(wisp,{x:0,y:0,scale:.6,opacity:0},{
            x:(i%2?.45:-.45)*px,y:-3.5*px,scale:1.15,
            duration:length,ease:'none',immediateRender:false
          },begin);
          tl.to(wisp,{opacity:.65,duration:length*.2,ease:'power1.out',immediateRender:false},begin);
          tl.to(wisp,{opacity:0,duration:length*.36,ease:'power1.in',immediateRender:false},begin+length*.64);
        }
      }
    }

    function turn(a,b,v) {
      c.view(at(a),v,at(b)-at(a));
      const q=(b-a)/4;
      [0,2].forEach(i=>{
        tween(c.parts.legs[i],{y:-.7*px,rotation:i<2?-8:8},a,a+q,'power1.out');
        tween(c.parts.legs[i],{y:0,rotation:0},a+q,a+2*q,'power1.in');
      });
      [1,3].forEach(i=>{
        tween(c.parts.legs[i],{y:-.7*px,rotation:i<2?-8:8},a+2*q,a+3*q,'power1.out');
        tween(c.parts.legs[i],{y:0,rotation:0},a+3*q,b,'power1.in');
      });
    }
    // Preparation: sleepy glance, small dip; no movement of the world host.
    turn(.12,.62,three);
    c.face(at(.38),'blink'); c.face(at(.5),'tired');
    tween(c.parts.body,{y:.35*px},.65,.9,'power1.in');
    c.squash(at(.7),.94,at(.95)-at(.7));
    hand(.7,.95,5.7,-s*4);
    c.face(at(.94),'closed');

    // Lift turns into the cup, then the cup lags and tips against the mouth.
    turn(.95,1.36,view);
    c.squash(at(.95),1.025,at(1.4)-at(.95));
    tween(c.parts.body,{y:0},.95,1.4);
    hand(.95,1.48,3,0,1);
    tween(c.parts.body,{scaleY:1.018},1.64,1.94,'sine.inOut');

    // Swallow is a tiny downward impulse before the heavier lowering.
    c.squash(at(1.96),.975,at(2.1)-at(1.96));
    c.squash(at(2.1),1,at(2.32)-at(2.1));
    tween(c.parts.body,{scaleY:1,y:.22*px},1.96,2.1,'power1.in');
    tween(c.parts.body,{y:0},2.1,2.32);
    hand(2.2,2.55,5,0);
    turn(2.26,2.55,three);
    c.face(at(2.4),'normal');

    // Waiting for the caffeine: two restrained toe taps and an expectant blink.
    if(wait>0) {
      c.face(at(2.73),'blink'); c.face(at(2.83),'normal');
      const foot = c.parts.legs[side==='r'?3:0];
      tween(foot,{y:-.55*px,rotation:s*10},2.59,2.68,'power1.out');
      tween(foot,{y:0,rotation:0},2.68,2.78,'power1.in');
      tween(foot,{y:-.35*px,rotation:s*7},2.88,2.96,'power1.out');
      tween(foot,{y:0,rotation:0},2.96,3.08,'power1.in');
    }

    // Inhale then a long, happy exhale, aimed away from the hot cup.
    c.face(at(3.2),'closed');
    turn(3.2,3.6,'front');
    c.claw(at(3.22),other,'open',at(3.47)-at(3.22));
    c.squash(at(3.2),1.055,at(3.44)-at(3.2));
    tween(c.parts.body,{y:-.3*px},3.2,3.44,'sine.inOut');
    c.squash(at(3.44),.905,at(3.9)-at(3.44));
    tween(c.parts.body,{y:.45*px},3.44,3.9,'power2.out');
    set(c.parts.mouth,{opacity:1},3.6);
    for(let i=0;i<3;i++) {
      const breath = pixel(c.parts.body,'coffee-breath',
        i===1?['pppp','pppp']:['ppp','ppp'],px*.55,{p:'#998771'});
      breath.style.left=(s===1?8.3:10.5)*px+'px';
      breath.style.top=8*px+'px'; breath.style.zIndex='4'; initial(breath);
      const a=3.63+i*.12, b=a+.64;
      set(breath,{opacity:.85,x:0,y:0,scale:.55},a);
      tween(breath,{x:-s*(8+i)*px,y:-(.6+i*.4)*px,scale:1.25},a,b,'power1.out');
      tween(breath,{opacity:0},a+.27,b,'power1.in');
    }
    c.squash(at(3.9),1,at(4.2)-at(3.9));
    tween(c.parts.body,{y:0},3.9,4.2,'back.out(1.2)');
    c.face(at(4.08),'happy');
    const smile = pixel(c.parts.body,'coffee-smile',['k..k','.kk.'],px,{k:'#45392f'});
    smile.style.left=8*px+'px'; smile.style.top=7*px+'px'; smile.style.zIndex='3';
    initial(smile); set(smile,{opacity:1},4.08);
    c.claw(at(4.12),other,'down',at(4.38)-at(4.12));

    // Return. keepCup leaves the native slot available for a later hold(null).
    if(o.keepCup) {
      hand(4.3,4.8,-1,0);
      tween(arm,{opacity:0},4.6,4.8);
    } else {
      hand(4.3,4.58,6,0);
      tween(prop,{opacity:0},4.56,4.68,'power1.in');
      c.hold(at(4.68),null,side);
      c.claw(at(4.68),side,'down',end-at(4.68));
      tween(arm,{scaleY:0},4.68,4.8);
      set(arm,{opacity:0},4.8);
      set(stock,{opacity:1},4.8);
      set(mug,{opacity:0},4.8);
      set(prop,{rotation:0,x:0,y:0,scale:1,transformOrigin:px+'px '+4*px+'px'},4.8);
    }
    set(smile,{opacity:0},4.76);
    c.face(at(4.76),'happy');
    return end;
  });
})(window);
/**
 * crouch-up — one-grid-pixel crouch, planted feet, hold, stand.
 * Load after gsap.min.js and crab.js. c.do(t, 'crouch-up', opts).
 *
 * opts:
 *   dur: 1.25 seconds (>= .8), INCLUDING hold.
 *   hold: dur * .30 seconds (0 .. dur * .8).
 *   helmet: true; false hides this extension's helmet, leaves rig props alone.
 *   helmetColor: '#f2c64c' (CSS color).
 *   face: 'normal'; lowFace: 'tired'. face is restored at the end.
 *
 * Owns body transforms, both claw motion nodes, legs / leg sprite gates,
 * expressions and its own helmet. Starts from standing, no overlapping
 * action / gait / view transition. Does not move the actor or layout wrappers.
 * Intended / visually verified for view:'front'. Other rig layouts are
 * left intact; the custom helmet is drawn from the front.
 * A head prop can overlap the helmet: pass helmet:false for a crowned actor.
 *
 * Installed CRAB 1.0 calls fn(c,t,opts), while the requested extension
 * contract is fn(tl,c,t,opts). The adapter below accepts BOTH and returns
 * t + dur. CRAB 1.0's c.do ignores that return and continues returning c.
 */
(function (global) {
  'use strict';
  const helmets = new WeakMap();
  const NS = 'http://www.w3.org/2000/svg';

  function helmetFor(c) {
    if (helmets.has(c)) return { el: helmets.get(c), fresh: false };
    const rows = [
      '......yyyyyyyy......',
      '....yyyyyyyyyyyy....',
      '...yyyyhyyyyhyyyy...',
      '...yyyyhyyyyhyyyy...',
      '..yyyyyyyyyyyyyyyy..',
      'yyyyyyyyyyyyyyyyyyyy',
      '..dddddddddddddddd..'
    ];
    const cap = document.createElement('div');
    cap.className = 'crab-crouch-up-helmet';
    cap.style.cssText = 'position:absolute;left:' + (-10*c.px) +
      'px;top:' + (-6*c.px) + 'px;width:' + (20*c.px) +
      'px;height:' + (7*c.px) + 'px;overflow:visible;opacity:0;';
    cap.setAttribute('data-layout-allow-overflow', 'true');
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 20 7');
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.display = 'block';
    const paths = {};
    rows.forEach((row,y) => [...row].forEach((ink,x) => {
      if (ink !== '.') paths[ink] = (paths[ink] || '') + 'M' + x + ' ' + y + 'h1v1h-1Z';
    }));
    const inks = {y:'currentColor', h:'#ffe99a', d:'#ac7923'};
    Object.keys(paths).forEach(ink => {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', paths[ink]);
      path.setAttribute('fill', inks[ink]);
      svg.appendChild(path);
    });
    cap.appendChild(svg);
    c.anchors.head.appendChild(cap);
    helmets.set(c, cap);
    return { el:cap, fresh:true };
  }

  Crab.action('crouch-up', (tl, c, t, opts = {}) => {
    // Compatibility with the actual CRAB 1.0 scheduler, without editing it.
    if (tl && tl.parts) {
      opts = t || {};
      t = c;
      c = tl;
      tl = c.tl;
    }
    opts = opts || {};
    const dur = opts.dur == null ? 1.25 : opts.dur;
    const hold = opts.hold == null ? dur * .30 : opts.hold;
    if (!Number.isFinite(t) || t < 0) throw new Error('crouch-up: t must be non-negative');
    if (!Number.isFinite(dur) || dur < .8) throw new Error('crouch-up: dur must be >= .8s');
    if (!Number.isFinite(hold) || hold < 0 || hold > dur*.8)
      throw new Error('crouch-up: hold must be between 0 and dur*.8');
    const face = opts.face || 'normal', lowFace = opts.lowFace || 'tired';
    [face,lowFace].forEach(name => {
      if (!Crab.names.expressions.includes(name)) throw new Error('crouch-up: unknown face ' + name);
    });
    const p = c.px, parts = c.parts;
    // A subpixel shell edge and SVG edge can rasterize a hairline crack.
    // Extend the shin INTO the shell; bottom-origin keeps the foot planted.
    const seam = Math.min(1,p*.1)/(4*p);
    const active = (dur - hold) / .70;
    const downAt = t + active*.12;
    const kneeAt = downAt + active*.16;
    const lowAt = kneeAt + active*.08;
    const upAt = lowAt + hold;
    const straightAt = upAt + active*.20;
    const end = t + dur;
    const cap = helmetFor(c);
    const set = (target,vars,at) => tl.set(target,{...vars,immediateRender:at===0},at);
    const tween = (target,from,to,at,len,ease='power2.inOut') =>
      tl.fromTo(target,from,{...to,duration:len,ease,immediateRender:false},at);
    const standSprites = parts.legSprites.map(s => s.stand);
    const crouchSprites = parts.legSprites.map(s => s.crouch);

    // Only geometry is authored above. Every temporal state belongs to tl.
    if (cap.fresh) set(cap.el, {
      opacity:opts.helmet === false ? 0 : 1,
      color:opts.helmetColor || '#f2c64c', x:0, y:0
    },0);
    set(cap.el, {opacity:opts.helmet === false ? 0 : 1,
      color:opts.helmetColor || '#f2c64c',x:0,y:0},t);
    set(parts.body,{x:0,y:0,scaleX:1,scaleY:1},t);
    c.legs(t,'stand',0);
    c.claw(t,'l','down',0).claw(t,'r','down',0);
    set(standSprites,{scaleY:1,transformOrigin:'50% 100%'},t);
    set(crouchSprites,{scaleY:1},t);
    c.face(t,face);

    // Preparation: claws tuck inward/up before the weight drops.
    tween(parts.claws.l,{x:0,y:0},{x:p*.30,y:-p*.35},t,active*.12);
    tween(parts.claws.r,{x:0,y:0},{x:-p*.30,y:-p*.35},t,active*.12);
    c.face(t+active*.04,'blink');
    c.face(downAt,face);

    // The hip drops one grid pixel, the 4px straight shin compresses to 3px.
    // Bottom origin pins every foot at its original contact point.
    tween(parts.body,{y:0},{y:p},downAt,active*.16,'power2.in');
    tween(standSprites,{scaleY:1+seam},{scaleY:.75+seam},downAt,active*.16,'power2.in');
    tween(parts.claws.l,{x:p*.30,y:-p*.35},{x:0,y:p},downAt,active*.16,'power2.in');
    tween(parts.claws.r,{x:-p*.30,y:-p*.35},{x:0,y:p},downAt,active*.16,'power2.in');

    // Swap to the rig's orthogonal knee art. Mirrored sprite margins mean
    // the left/right motion offsets must be +2px/-2px to keep toes planted.
    parts.legs.forEach((leg,i) => {
      Object.keys(parts.legSprites[i]).forEach(name =>
        set(parts.legSprites[i][name],{opacity:name==='crouch'?1:0},kneeAt));
      set(leg,{x:(i<2?2:-2)*p,y:p,rotation:0},kneeAt);
    });
    c.face(kneeAt,lowFace);
    // Small secondary helmet impact. Body stays at exactly +1 grid pixel.
    tween(cap.el,{y:0},{y:p*.22},kneeAt,active*.025,'power1.in');
    tween(cap.el,{y:p*.22},{y:0},kneeAt+active*.025,active*.055,'power2.out');

    // Low hold is motionless: no horizontal drift or invented walk cycle.
    // Straight compressed shins take over as the knees extend.
    parts.legs.forEach((leg,i) => {
      Object.keys(parts.legSprites[i]).forEach(name =>
        set(parts.legSprites[i][name],{opacity:name==='stand'?1:0},upAt));
      set(leg,{x:0,y:0,rotation:0},upAt);
    });
    set(standSprites,{scaleY:.75+seam},upAt);
    c.face(upAt,face);
    tween(parts.body,{y:p},{y:0},upAt,active*.20,'power2.out');
    tween(standSprites,{scaleY:.75+seam},{scaleY:1+seam},upAt,active*.20,'power2.out');
    tween([parts.claws.l,parts.claws.r],{y:p},{y:0},upAt,active*.20,'power2.out');
    // Helmet springs after the shell stops; feet never leave the floor.
    tween(cap.el,{y:0},{y:-p*.25},straightAt,active*.035,'power1.out');
    tween(cap.el,{y:-p*.25},{y:0},straightAt+active*.035,active*.105,'power2.out');

    set(parts.body,{x:0,y:0,scaleX:1,scaleY:1},end);
    set([parts.claws.l,parts.claws.r],{x:0,y:0,rotation:0},end);
    set(parts.legs,{x:0,y:0,rotation:0},end);
    set(standSprites,{scaleY:1},end);
    set(cap.el,{x:0,y:0},end);
    c.face(end,face);
    return end;
  });
})(window);
/**
 * crushed-tasks — falling backlog, buried flail, two hard pulls, shake off.
 * Load after gsap.min.js and crab.js. No dependency on scene CSS or other assets.
 *
 * c.do(t, 'crushed-tasks', { dur:5.2, dir:'right', count:16,
 *   cardColor:'#fff8e8', accent:'#9274bc', text:'' });
 *
 * dur: positive seconds (recommended 4.6–6.5); dir: left/right or -1/1;
 * count: 10–22 task cards; cardColor/accent: CSS colors;
 * text: optional short caption ON the top card (max 12 code points).
 *
 * Final state: front, normal joints, happy, feet on the pile.
 * Actor world host is unchanged; c.parts.gait.y === -16*c.px.
 * The pile is local to c.el and stays visible. Owns pose, gait, rotation,
 * squash, face, view, claws and legs; do not overlap another action on them.
 * Clear carried props before scheduling this action.
 *
 * Rig 1.0 calls extensions as (c,t,opts), despite the four-argument workshop
 * contract. The registered callback accepts BOTH forms and returns tEnd.
 * c.do() itself remains chainable and discards that return (rig unchanged).
 * For a numeric end: Crab.crushedTasks.schedule(tl,c,t,opts).
 * For a later scene cut: Crab.crushedTasks.reset(tl,c,t) hides this action's
 * props and restores the gait offset to ground instantly.
 */
(function(global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const instances = new WeakMap();
  const palette = ['#9274bc','#5b9897','#d6a446','#d97757'];

  function number(v, fallback) { return Number.isFinite(v) ? v : fallback; }
  function rect(parent, x, y, w, h, color) {
    const e=document.createElementNS(NS,'rect');
    Object.entries({x,y,width:w,height:h,fill:color}).forEach(([k,v])=>e.setAttribute(k,String(v)));
    parent.appendChild(e);
  }
  function node(parent, name, w, h) {
    const e=document.createElement('div');
    e.className='crushed-tasks-'+name;
    e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;opacity:0;';
    e.setAttribute('data-layout-allow-overflow','true');
    e.setAttribute('data-layout-ignore','true');
    parent.appendChild(e);
    return e;
  }
  function card(parent, p, w, h, color, accent, name, text) {
    const e=node(parent,name,w*p,h*p);
    e.style.transformOrigin='50% 50%';
    const svg=document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+h);
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='display:block;overflow:visible;';
    e.appendChild(svg);
    // Square cut corners, ink edges, a folded corner, checkbox and task lines.
    rect(svg,.25,.5,w,h,'#302e3920');
    rect(svg,.25,0,w-.5,h,'#514d59');
    rect(svg,0,.25,w,h-.5,'#514d59');
    rect(svg,.25,.25,w-.5,h-.5,color);
    rect(svg,.25,.25,.35,h-.5,accent);
    rect(svg,w-1.25,.25,1,.8,'#e5dccd');
    rect(svg,w-1.25,1,1,.25,'#514d59');
    rect(svg,1,1,1.5,1.5,accent);
    rect(svg,1.3,1.3,.9,.9,color);
    if (!text) {
      rect(svg,3.25,1,w-5,.4,'#777382');
      rect(svg,3.25,2,w-6,.3,'#c2bbc7');
      rect(svg,1,h-1.15,w-3,.3,'#c2bbc7');
    } else {
      const label=document.createElementNS(NS,'text');
      label.setAttribute('x','3.1'); label.setAttribute('y','2');
      label.setAttribute('font-size','1.1'); label.setAttribute('fill','#302e39');
      label.textContent=text; svg.appendChild(label);
    }
    return e;
  }

  function schedule(tl, c, t, opts={}) {
    if (!tl || typeof tl.to!=='function' || !c || !c.parts) throw new Error('crushed-tasks: timeline and rig required');
    if (!Number.isFinite(t) || t<0) throw new Error('crushed-tasks: invalid start time');
    const dur=number(opts.dur,5.2);
    if (dur<=0) throw new Error('crushed-tasks: dur must be positive');
    const rate=dur/5.2, p=c.px, at=q=>t+q*rate, span=q=>q*rate;
    const dir=opts.dir==='left'||opts.dir===-1?-1:1;
    const count=Math.max(10,Math.min(22,Math.round(number(opts.count,16))));
    const fill=opts.cardColor||'#fff8e8', accent=opts.accent||'#9274bc';
    const text=Array.from(String(opts.text??'')).slice(0,12).join('');
    const set=(target,vars,q)=>tl.set(target,{...vars,immediateRender:at(q)===0},at(q));
    const to=(target,vars,q,d,ease='power2.inOut')=>tl.to(target,{...vars,duration:span(d),ease,immediateRender:false},at(q));
    const init=(target,vars)=>tl.set(target,{...vars,immediateRender:true},0);
    const layer=node(c.el,'pile',c.width,c.height); layer.style.zIndex='9';
    const extra=node(c.el,'dust',c.width,c.height); extra.style.zIndex='14';
    const reach=['l','r'].map(s=>{
      const arm=node(c.parts.clawLayouts[s],'reach-'+s,2*p,7*p);
      arm.style.background='currentColor'; arm.style.transformOrigin='50% 0%';
      arm.style.zIndex='0'; c.parts.claws[s].style.zIndex='1'; return arm;
    });
    const sticky=card(c.anchors.head,p,8,4,fill,accent,'stuck','');
    sticky.style.zIndex='12';
    const previous=instances.get(c)||[];
    previous.push({layer,extra,reach,sticky}); instances.set(c,previous);
    init([layer,extra],{opacity:0,x:0,y:0});
    init(reach,{opacity:0,scaleY:0});
    init(sticky,{opacity:0,x:-4*p,y:-2.4*p,scale:.6,rotation:-8*dir});
    set([layer,extra],{opacity:1},0);
    set(c.parts.rotation,{zIndex:5},0);

    const slots=[
      [-5,10,-8,12], [2,11,3,12], [10,11,-4,12], [17,10,8,12],
      [-3,7,-12,12], [4,8,5,12], [12,7,-6,12], [17,7,11,12],
      [-1,4,-9,12], [6,5,4,12], [13,4,8,12],
      [1,2,-7,12], [9,2,6,12], [4,1,-3,12], [3,0,4,12],
      [2,0,0,16]
    ];
    const layout=Array.from({length:count},(_,i)=>{
      if(i===count-1) return slots[15];
      const n=Math.floor(i*15/(count-1));
      const base=slots[n];
      return [base[0]+(i>=16?(i%2?.4:-.4):0),base[1],base[2],base[3]];
    });
    layout.forEach(([x,y,rot,w],i)=>{
      const sheet=card(layer,p,w,5,fill,i%4===0?accent:palette[i%4],'card-'+i,i===count-1?text:'');
      const x0=dir===1?x:20-x-w;
      init(sheet,{opacity:0,x:(x0+(i%3-1)*1.3)*p,y:-(26+i%3)*p,rotation:rot*dir-12*(i%2?1:-1)});
      const drop=.34+i*.028*16/count;
      const hit=drop+.46;
      set(sheet,{opacity:1},drop);
      to(sheet,{x:x0*p,y:y*p,rotation:rot*dir},drop,.46,'power3.in');
      to(sheet,{y:(y-.65)*p,rotation:(rot+(i%2?2:-2))*dir},hit,.09,'power2.out');
      to(sheet,{y:y*p,rotation:rot*dir},hit+.09,.14,'power2.in');
    });

    // Anticipation: eyes track the overhead load, body braces against the floor.
    c.view(at(0),'front',span(.16));
    c.face(at(.08),'normal');
    to(c.parts.eyes,{y:-.45*p},.10,.14,'power2.out');
    c.pose(at(.20),'block',span(.20));
    c.face(at(.32),'surprise');
    c.pose(at(.63),'stand',span(.12));
    c.claw(at(.64),'l','raised',span(.12));
    c.claw(at(.64),'r','raised',span(.12));
    to(c.parts.eyes,{y:0},.66,.12);

    // Impact: feet stay at the ground; compression gets there faster than recovery.
    c.face(at(.80),'closed');
    c.squash(at(.80),.62,span(.09));
    c.squash(at(.89),.68,span(.18));
    c.legs(at(.84),'air',span(.07));
    c.claw(at(.86),'l','open',span(.08));
    c.claw(at(.86),'r','open',span(.08));
    c.rotate(at(.81),-3*dir,span(.07));
    c.rotate(at(.94),2*dir,span(.10));
    c.rotate(at(1.12),0,span(.14));
    to(c.parts.gait,{y:.3*p},.80,.07,'power2.in');
    to(c.parts.gait,{y:0},.87,.12,'power2.out');
    set(sticky,{opacity:1},.93);

    // First attempt fails. Lower feet paddle; the whole pile judders, not slides.
    const shakes=[[-.18,1.43],[.14,1.50],[-.10,1.57],[.07,1.64],[0,1.72]];
    shakes.forEach(([x,q])=>to(layer,{x:x*p*dir},q,.065,'none'));
    c.legs(at(1.40),'run',span(.08));
    for(let j=0;j<4;j++) {
      c.parts.legs.forEach((leg,i)=>{
        to(leg,{rotation:(i<2?-1:1)*(j%2?32:10),y:(i%2===j%2?-1.1:0)*p},1.42+j*.105,.08,'none');
      });
    }
    to(c.parts.gait,{y:-1.7*p},1.45,.13,'power2.out');
    to(c.parts.gait,{y:0},1.58,.17,'power2.in');
    c.claw(at(1.47),'l','raised',span(.09));
    c.claw(at(1.59),'r','raised',span(.09));
    c.face(at(1.81),'tired');

    // Second attempt: face and pincers peek above the top edge and hold.
    c.squash(at(1.81),.88,span(.22));
    to(c.parts.gait,{y:-5.2*p},1.81,.22,'power2.out');
    c.legs(at(1.85),'crouch',span(.12));
    c.claw(at(1.90),'l','grip',span(.14));
    c.claw(at(1.90),'r','grip',span(.14));
    c.face(at(2.15),'angry');
    c.view(at(2.18),dir===1?'34-r':'34-l',span(.22));
    c.squash(at(2.29),1,span(.24));
    to(c.parts.gait,{y:-6*p},2.29,.30,'power2.inOut');

    // Planted pincers counter-move as the shell rises. Extension forearms
    // bridge the exposed joint; their bottom portions are hidden by the pile.
    to(c.parts.claws.l,{x:0,y:0,rotation:0},2.32,.27);
    to(c.parts.claws.r,{x:0,y:0,rotation:0},2.32,.27);
    set(reach,{opacity:1,scaleY:2/7},2.59);
    to(c.parts.gait,{y:-8*p},2.62,.22,'power3.out');
    to(c.parts.claws.l,{y:2*p},2.62,.22,'power3.out');
    to(c.parts.claws.r,{y:2*p},2.62,.22,'power3.out');
    to(reach,{scaleY:4/7},2.62,.22,'power3.out');
    to(c.parts.gait,{y:-11*p},2.97,.23,'power3.out');
    to(c.parts.claws.l,{y:5*p},2.97,.23,'power3.out');
    to(c.parts.claws.r,{y:5*p},2.97,.23,'power3.out');
    to(reach,{scaleY:1},2.97,.23,'power3.out');

    // Last heave clears the lip: a small airborne arc, then a firm top landing.
    c.face(at(3.24),'closed');
    c.squash(at(3.24),.92,span(.09));
    set(reach,{opacity:0},3.33);
    c.claw(at(3.33),'l','raised',span(.18));
    c.claw(at(3.33),'r','raised',span(.18));
    c.legs(at(3.33),'air',span(.12));
    c.squash(at(3.33),1.06,span(.17));
    to(c.parts.gait,{y:-18*p},3.33,.25,'power2.out');
    set(c.parts.rotation,{zIndex:11},3.53);
    to(c.parts.gait,{y:-16*p},3.58,.17,'power2.in');
    c.view(at(3.60),'front',span(.18));
    c.face(at(3.75),'tired');
    c.legs(at(3.75),'stand',span(.10));
    c.squash(at(3.75),.80,span(.09));
    c.squash(at(3.84),1,span(.18));
    c.claw(at(3.90),'l','down',span(.12));
    c.claw(at(3.90),'r','down',span(.12));

    // Shake, brush, flying head slip. Decaying beats return every joint to rest.
    c.face(at(4.04),'closed');
    [[-6,4.04,.08],[6,4.12,.10],[-4,4.22,.10],[3,4.32,.09],[0,4.41,.15]]
      .forEach(([r,q,d])=>c.rotate(at(q),r*dir,span(d)));
    const brush=dir===1?'r':'l', rest=dir===1?'l':'r';
    c.claw(at(4.04),brush,'raised',span(.09));
    c.claw(at(4.04),rest,'grip',span(.09));
    c.claw(at(4.23),brush,'down',span(.10));
    c.claw(at(4.38),brush,'raised',span(.08));
    c.claw(at(4.52),brush,'down',span(.14));
    c.claw(at(4.52),rest,'down',span(.14));
    to(sticky,{x:(-4+dir*7)*p,y:-7*p,rotation:dir*115},4.14,.23,'power2.out');
    to(sticky,{x:(-4+dir*12)*p,y:5*p,rotation:dir*185},4.37,.31,'power2.in');
    set(sticky,{opacity:0},4.68);
    c.face(at(4.65),'happy');
    c.face(at(4.95),'blink');
    c.face(at(5.04),'happy');

    // Fixed authored dust pool, two ballistic tween legs, no callback or RNG.
    for(let i=0;i<10;i++) {
      const mote=node(extra,'mote-'+i,(i%3?.18:.28)*p,(i%2?.18:.28)*p);
      mote.style.background=i%3?'#e6d5b9':'#d97757';
      const side=i%2?1:-1, x=(side<0?3:17)*p, y=(-14+(i%4)*1.4)*p;
      init(mote,{opacity:0,x,y,rotation:0});
      set(mote,{opacity:1},4.14+(i%3)*.035);
      to(mote,{x:x+side*(2+i%4)*p,y:y-(1+i%3)*p,rotation:side*90},4.14+(i%3)*.035,.17,'power2.out');
      to(mote,{x:x+side*(4+i%4)*p,y:y+(3+i%4)*p,rotation:side*180},4.31+(i%3)*.035,.25,'power2.in');
      to(mote,{opacity:0},4.49+(i%3)*.035,.12,'none');
    }
    return t+dur;
  }

  // Four-argument workshop signature + compatibility with the shipped rig.
  global.Crab.action('crushed-tasks', (tl,c,t,opts) => {
    if (tl && tl.parts && typeof c==='number') {
      opts=t||{}; t=c; c=tl; tl=c.tl;
    }
    return schedule(tl,c,t,opts||{});
  });
  global.Crab.crushedTasks={
    duration:opts=>number(opts&&opts.dur,5.2),
    schedule,
    reset(tl,c,t) {
      const all=instances.get(c)||[];
      all.forEach(({layer,extra,reach,sticky})=>tl.set([layer,extra,...reach,sticky],{opacity:0,immediateRender:false},t));
      tl.set(c.parts.gait,{x:0,y:0,immediateRender:false},t);
      tl.set(c.parts.rotation,{zIndex:5,immediateRender:false},t);
      return t;
    }
  };
})(window);
/**
 * drive-kart — pixel kart / overtake / dust / finish, for Crab 1.0.
 * Load GSAP, crab.js, then this file.
 * c.do(t, 'drive-kart', {
 *   dur:5.2, direction:'right', distance:230, x:170, y:980,
 *   rival:true, rivalColor:'blue', kartColor:'#e9ba4c',
 *   dust:true, finish:true, text:'', park:true
 * });
 * Uses the actual rig callback (c,t,opts); c.tl is the supplied timeline.
 * Returns t+dur from the scheduler; c.do itself deliberately returns c.
 * Local geometry scales with c.px. Native left/right paintings; no flip of rig.
 * Owns actor position, pose, squash, rotation, claws and legs for the interval.
 * Final state: parked, happy, hands on wheel. park:false removes the kart and
 * returns to standing on the same ground. An earlier drive-kart set is hidden
 * when the next one starts. No changes to crab.js, timers, callbacks or randomness.
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const prior = new WeakMap();
  const palette = Crab.names.colors;
  const color = v => palette[v] || v;
  function box(parent, cls, x, y, w, h, z=0) {
    const e = document.createElement('div');
    e.className = cls;
    e.style.cssText = 'position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;z-index:'+z+';';
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function pixels(parent, cls, rows, p, x, y, inks, dir=1, z=0) {
    const width = Math.max(...rows.map(r => r.length));
    const e = box(parent, cls, x, y, width*p, rows.length*p, z);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 '+width+' '+rows.length);
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    const paths = {};
    rows.forEach((r, yy) => [...r].forEach((key, xx) => {
      if (key === '.') return;
      const mx = dir===1 ? xx : width-1-xx;
      paths[key] = (paths[key] || '') + 'M'+mx+' '+yy+'h1v1h-1Z';
    }));
    Object.entries(paths).forEach(([key, d]) => {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', d); path.setAttribute('fill', inks[key]);
      svg.appendChild(path);
    });
    e.appendChild(svg);
    return e;
  }
  function vehicle(c, dir, paint, tl, at) {
    const p = c.px;
    const ink = {k:'#24232c', s:'#74717e', w:'#fff8e8', a:paint, h:'#ffe9a2', r:'#b77d35'};
    const kart = box(c.parts.rotation, 'dk-vehicle', 0, 0, 20*p, 19*p, 5);
    const place = (x,w) => (dir===1 ? x : 20-x-w)*p;
    // Separate seat, chassis and steering retain a readable open cockpit.
    pixels(kart,'dk-seat',['kkkk','kssk','kssk','kssk','kssk','kssk','kkkk'],p,
      place(5,4),7*p,ink,dir,0);
    pixels(kart,'dk-chassis',[
      '............................',
      'kkk.........................',
      'kak.........................',
      'kak.................kkkkkk..',
      'kaak...............kahhhhakk.',
      'kaaaakkkkkkkkkkkkkkaaaaaaaak.',
      'kaaaaaaaaaaaaaaaaaaaaaaaaaak',
      'kkkkkkkkkkkkkkkkkkkkkkkkkkkk',
      '..ssssssssssssssssssssssss..'
    ],p,-4*p,9*p,ink,dir,2);
    // Lower side panel carries a small checker badge.
    pixels(kart,'dk-badge',['kwkw','wkwk'],p*.7,place(10,2.8),14.3*p,ink,dir,3);
    const wheels = [];
    [0,20].forEach((xx,i) => {
      const tire = pixels(kart,'dk-tire dk-tire-'+i,[
        '.kkkk.','kkkkkk','kksskk','kksskk','kkkkkk','.kkkk.'
      ],p,place(xx-3,6),14*p,ink,dir,4);
      const hub = pixels(tire,'dk-hub',['sw','ks'],p,2*p,2*p,ink,1,5);
      hub.style.transformOrigin='50% 50%';
      wheels.push(hub);
    });
    const wheel = pixels(kart,'dk-steering',[
      '.kkk.','kkwkk','kwkwk','kkwkk','.kkk.'
    ],p*.8,place(18,4),10*p,ink,dir,6);
    wheel.style.transformOrigin='50% 50%';
    // Low exhaust, deliberately behind the driver.
    pixels(kart,'dk-exhaust',['sskk','sskk'],p,place(-5,4),14*p,ink,dir,1);
    c.parts.gait.style.zIndex=2;
    kart.style.opacity=at===0?'1':'0';
    tl.set(kart,{opacity:at===0?1:0,y:0},0);
    tl.set(wheels,{rotation:0},0);
    if(at>0) tl.set(kart,{opacity:1},at);
    return {kart,wheels,wheel};
  }
  Crab.action('drive-kart', (c, t, opts={}) => {
    const tl=c.tl, p=c.px;
    const d=opts.dur ?? 5.2;
    if(!Number.isFinite(d)||d<3||d>12) throw new Error('drive-kart: dur must be 3..12 seconds');
    const dir=opts.direction==='left'||opts.direction===-1 ? -1 : 1;
    const distance=opts.distance ?? 11.5*p;
    if(!Number.isFinite(distance)||distance<0) throw new Error('drive-kart: distance must be non-negative');
    const x=opts.x ?? Number(gsap.getProperty(c.el,'x'));
    const y=opts.y ?? Number(gsap.getProperty(c.el,'y'));
    if(!Number.isFinite(x)||!Number.isFinite(y)) throw new Error('drive-kart: explicit finite x/y required');
    const q=u=>t+u*d;
    const set=(target,vars,u)=>tl.set(target,{...vars,immediateRender:q(u)===0},q(u));
    const to=(target,vars,u,len,ease='power2.inOut')=>tl.to(target,{...vars,duration:len*d,ease,immediateRender:false},q(u));
    const old=prior.get(c);
    if(old) set(old,{opacity:0},0);
    const made=[];
    const kart=vehicle(c,dir,color(opts.kartColor||'yellow'),tl,t);
    made.push(kart.kart);
    prior.set(c,made);
    const hand = (actor, u, dur=.025) => {
      const pp=actor.px;
      actor.claw(q(u),'l','grip',d*dur).claw(q(u),'r','grip',d*dur);
      // Claws sit against the steering rim; layout wrappers stay view-owned.
      to(actor.parts.claws.l,{x:(dir===1?10:-3)*pp,y:2*pp,rotation:dir*-10},u,dur);
      to(actor.parts.claws.r,{x:(dir===1?3:-10)*pp,y:2*pp,rotation:dir*10},u,dur);
      set(actor.parts.clawArms[dir===1?'r':'l'],{opacity:1,x:dir===1?0:-3*pp},u);
    };
    c.hold(t,null,'l').hold(t,null,'r').hold(t,null,'head');
    c.view(t,dir===1?'34-r':'34-l',0);
    c.pose(t,'sit',d*.06).face(t,'normal').squash(t,1,0).rotate(t,0,0);
    set(c.el,{x,y},0);
    hand(c,.06,0);
    // A full path for the world host: rest, launch, chase, overtake, brake.
    const route=[
      [0,0],[.12,0],[.27,.16],[.48,.35],[.65,.84],
      [.72,1.04],[.82,1.13],[.88,1],[1,1]
    ];
    for(let i=1;i<route.length;i++) {
      const [u,b]=route[i], [a,v]=route[i-1];
      tl.fromTo(c.el,{x:x+dir*distance*v,y},
        {x:x+dir*distance*b,y,duration:(u-a)*d,
         ease:i===2?'power2.in':i===6?'power2.out':i===7?'power2.inOut':'none',
         immediateRender:false},q(a));
    }
    // Rev: shell compresses, eyes narrow, weight pushes into the seat.
    c.face(q(.035),'angry').squash(q(.045),.9,d*.045);
    c.squash(q(.09),1,d*.05);
    to(c.rig,{rotation:-dir*6},.055,.055);
    // Launch lifts the nose and pulls the driver back, then lands.
    c.rotate(q(.12),-dir*7,d*.07);
    c.rotate(q(.19),0,d*.08);
    c.squash(q(.12),1.04,d*.035).squash(q(.155),1,d*.055);
    c.face(q(.2),'happy');
    // Finite suspension travel: wheels remain on road while driver bobs.
    for(let i=0;i<11;i++) {
      const u=.27+i*.039, a=(i%3===0?.45:.22)*p;
      to(c.parts.gait,{y:-a},u,.019,'sine.out');
      to(c.parts.gait,{y:0},u+.019,.02,'sine.in');
    }
    // Lean into the pass, look sideways at the rival, grip tighter.
    c.face(q(.43),'angry');
    to(c.rig,{rotation:dir*7},.43,.05);
    c.squash(q(.46),.91,d*.035).squash(q(.495),1.02,d*.055);
    to(kart.wheel,{rotation:dir*-16},.43,.05);
    to(kart.wheel,{rotation:dir*12},.48,.05);
    to(kart.wheel,{rotation:0},.53,.04);
    c.face(q(.59),'happy');
    to(c.rig,{rotation:dir*3},.59,.06);
    c.squash(q(.65),1,d*.035);
    // Wheels spin with the changing speed; stop when the kart stops.
    kart.wheels.forEach(hub=>{
      [[.12,.27,180],[.27,.48,900],[.48,.65,1980],[.65,.72,2340],[.72,.82,2500],[.82,.88,2460]]
      .reduce((last,seg)=>{
        tl.fromTo(hub,{rotation:dir*last},{rotation:dir*seg[2],duration:(seg[1]-seg[0])*d,ease:seg[0]===.12?'power2.in':seg[0]===.72?'power2.out':'none',immediateRender:false},q(seg[0]));
        return seg[2];
      },0);
    });
    // Rival built entirely in this extension, same rig and same timeline.
    if(opts.rival!==false) {
      const rp=p*.72, lead=dir*17*p;
      const host=box(c.el.parentElement,'dk-rival',0,0,20*rp,20*rp,3);
      made.push(host);
      const rival=Crab(tl,host,{x:x+lead,y:y-10*p,px:rp,color:opts.rivalColor||'blue',view:dir===1?'34-r':'34-l',hidden:t>0,zIndex:3});
      const rv=vehicle(rival,dir,'#ccc8dd',tl,t);
      rival.show(t).pose(t,'sit',d*.06).face(t,'normal');
      hand(rival,.06,0);
      const rivalPath=[[0,0],[.27,-.5],[.48,-3],[.65,-10],[.78,-15],[.9,-16]];
      for(let i=1;i<rivalPath.length;i++){
        const [a,v]=rivalPath[i-1],[b,w]=rivalPath[i];
        tl.fromTo(host,{x:x+lead+dir*v*p,y:y-10*p},
          {x:x+lead+dir*w*p,y:y-10*p,duration:(b-a)*d,ease:'none',immediateRender:false},q(a));
      }
      rv.wheels.forEach(h=>to(h,{rotation:dir*1800},.12,.66,'none'));
      for(let i=0;i<8;i++){
        to(rival.parts.gait,{y:-rp*.22},.15+i*.07,.035,'sine.out');
        to(rival.parts.gait,{y:0},.185+i*.07,.035,'sine.in');
      }
      rival.face(q(.52),'surprise');
      rival.claw(q(.59),dir===1?'r':'l','open',d*.06);
      rival.face(q(.68),'tired');
      to(host,{opacity:0},.78,.09,'power2.in');
    }
    // Baked dust sprites, local to the kart: no emitter, random or frame callbacks.
    if(opts.dust!==false) {
      const rear=dir===1?-5*p:24*p;
      for(let i=0;i<14;i++){
        const puff=pixels(c.el,'dk-dust dk-dust-'+i,[
          '..dd..','.dwwd.','dwwwwd','.dwwd.','..dd..'
        ],p*.7,rear,15.5*p,{d:'#cdbda4',w:'#e8dcc7'},1,1);
        made.push(puff);
        set(puff,{opacity:0,x:0,y:0,scale:.3},0);
        const u=i<3?.12+i*.038:.46+(i-3)*.026;
        set(puff,{opacity:.8,x:0,y:0,scale:.35},u);
        to(puff,{x:-dir*(4+i%3)*p,y:-(1+i%4)*p,scale:1.4+i%3*.18,opacity:0},u,.16,'power2.out');
      }
      for(let i=0;i<6;i++){
        const chip=box(c.el,'dk-brake-dust',rear,16*p,p*.65,p*.65,2);
        chip.style.background=i%2?'#bbaa90':'#decdb0';
        made.push(chip);set(chip,{opacity:0,x:0,y:0,scale:.5},0);
        set(chip,{opacity:.85},.725+i*.009);
        to(chip,{x:-dir*(3+i)*p,y:-(i%3)*1.6*p,opacity:0,rotation:dir*45,scale:1.5},.725+i*.009,.15,'power2.out');
      }
    }
    // The finish passes the camera; hero clears the stripe before stopping.
    if(opts.finish!==false) {
      const finish=box(c.el.parentElement,'dk-finish',0,y-9*p,8*p,29*p,2);
      made.push(finish);
      const stripe=pixels(finish,'dk-finish-stripe',Array.from({length:26},(_,i)=>i%2?'wk':'kw'),p*.7,0,3*p,{k:'#393641',w:'#fff8e8'},1,0);
      const pole=box(finish,'dk-flag-pole',0,-2*p,p*.4,13*p,0);
      pole.style.background='#666071';
      pixels(finish,'dk-checker-flag',[
        'kkwwkkww','kkwwkkww','wwkkwwkk','wwkkwwkk','kkwwkkww','kkwwkkww'
      ],p*.8,dir===1?p*.4:-6.4*p,-2*p,{k:'#24232c',w:'#fff8e8'},dir,2);
      set(finish,{opacity:0,x:x+dir*43*p},0);
      set(finish,{opacity:1},.54);
      tl.fromTo(finish,{x:x+dir*43*p},
        {x:x+dir*1.5*p,duration:.26*d,ease:'none',immediateRender:false},q(.54));
      to(finish,{opacity:0},.9,.08);
      // A brief pair of checker pennants celebrates the crossing.
      for(let i=0;i<2;i++){
        const pennant=pixels(c.el,'dk-finish-flutter',[
          'kwkw','wkwk','kwkw'
        ],p*.55,(dir===1?19:0)*p,(2+i*3)*p,{k:'#24232c',w:'#fff8e8'},1,7);
        made.push(pennant);
        set(pennant,{opacity:0,scale:.6},0);
        set(pennant,{opacity:1},.7);
        to(pennant,{x:-dir*(2+i)*p,y:-(3+i)*p,rotation:dir*(i?30:-35),opacity:0,scale:1},.7,.12,'power2.out');
      }
    }
    // Heavy brake: the body keeps going, eyes pop, then springs back.
    c.face(q(.72),'surprise');
    c.rotate(q(.72),dir*5,d*.045).rotate(q(.765),0,d*.055);
    to(c.rig,{rotation:dir*13},.72,.045,'power2.out');
    c.squash(q(.72),.88,d*.045).squash(q(.765),1,d*.055);
    to(c.rig,{rotation:-dir*4},.765,.055,'power2.out');
    to(c.rig,{rotation:0},.82,.045);
    // One smug victory claw, second hand still on wheel.
    c.face(q(.825),'happy');
    const wave=dir===1?'l':'r';
    c.claw(q(.83),wave,'raised',d*.035);
    to(c.parts.claws[wave],{rotation:-dir*24},.865,.025);
    to(c.parts.claws[wave],{rotation:dir*8},.89,.025);
    if(opts.text) c.say(q(.82),String(opts.text),d*.16);
    hand(c,.925,.04);
    set(c.parts.gait,{y:0},.94);
    if(opts.park===false){
      to(kart.kart,{opacity:0},.93,.055);
      c.pose(q(.945),'stand',d*.055);
      to(c.el,{y:y+4*p},.945,.055);
      c.face(q(.97),'happy');
    }
    return t+d;
  });
})();
/**
 * FACEPALM — Crab 1.0 extension. Load after gsap.min.js and crab.js.
 *
 * c.do(t, 'facepalm', {
 *   dur:4.4, side:'r', shakes:3, intensity:1,
 *   error:true, errorColor:'#b6314c', endFace:'tired'
 * });
 *
 * dur: finite seconds >= 1.8 (recommended 3.5–5).
 * side: l/r, mirrored gesture. shakes: integer 1–5.
 * intensity: 0.6–1.4, scales the head shake, not the contact target.
 * error: show a local pixel error bubble; false for an existing scene trigger.
 * errorColor: CSS color of the error X. endFace: any Crab expression.
 *
 * Owns view, pose, squash, body, eyes and both claws throughout [t,t+dur].
 * Starts by settling into front/stand; host position and actor color are untouched.
 * End: front/stand, hands down, body/eyes/scale reset, chosen endFace.
 * Reserve the acting hand for this gesture (no held prop); schedule by time.
 * All helper DOM is created once during authoring, with opacity=0 until its beat.
 * Every change is on c.tl. No timer, callback, random value or extra timeline.
 *
 * Rig 1.0 calls actions with (c,t,opts), and c.do returns c. The internal
 * authoring function uses (tl,c,t,opts) and returns t+dur, as the library contract
 * requests; the registration adapter returns it too. crab.js is not modified.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function finite(value, fallback, name) {
    const n = value === undefined ? fallback : Number(value);
    if (!Number.isFinite(n)) throw new Error('facepalm: ' + name + ' must be finite');
    return n;
  }
  function helper(parent, cls, w, h, css) {
    const el = document.createElement('div');
    el.className = cls;
    el.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;pointer-events:none;opacity:0;' + (css || '');
    el.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(el);
    return el;
  }
  function errorBubble(c, color, side) {
    const p = c.px;
    const bubble = helper(c.el, 'crab-facepalm-error', 7*p, 7*p,
      'left:' + (side === 'l' ? -1 : 14)*p + 'px;top:' + -9.5*p + 'px;z-index:15;background:#fff8e8;border:' + p/8 + 'px solid #24232c;box-shadow:' + p/3 + 'px ' + p/3 + 'px 0 #24232c18;transform-origin:' + (side === 'l' ? '78%' : '22%') + ' 100%;');
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 7 7');
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    const path = document.createElementNS(NS, 'path');
    let d = '';
    ['xx.xx', '.xxx.', '..x..', '.xxx.', 'xx.xx'].forEach((row,y) => {
      [...row].forEach((v,x) => { if (v === 'x') d += 'M'+(x+1)+' '+(y+1)+'h1v1h-1Z'; });
    });
    path.setAttribute('d', d); path.setAttribute('fill', String(color));
    svg.appendChild(path); bubble.appendChild(svg);
    const tail = document.createElement('div');
    tail.style.cssText = 'position:absolute;left:' + (side === 'l' ? 5 : 1)*p + 'px;bottom:' + -p/2 + 'px;width:' + p + 'px;height:' + p/2 + 'px;background:#fff8e8;border-bottom:' + p/8 + 'px solid #24232c;border-left:' + p/8 + 'px solid #24232c;';
    bubble.appendChild(tail);
    return bubble;
  }
  function facepalm(tl, c, t, opts = {}) {
    const dur = finite(opts.dur, 4.4, 'dur');
    if (dur < 1.8) throw new Error('facepalm: dur must be >= 1.8 seconds');
    const side = opts.side === undefined ? 'r' : opts.side;
    if (!['l','r'].includes(side)) throw new Error('facepalm: side must be l or r');
    const shakes = finite(opts.shakes, 3, 'shakes');
    if (!Number.isInteger(shakes) || shakes < 1 || shakes > 5)
      throw new Error('facepalm: shakes must be an integer 1–5');
    const intensity = finite(opts.intensity, 1, 'intensity');
    if (intensity < .6 || intensity > 1.4)
      throw new Error('facepalm: intensity must be 0.6–1.4');
    const endFace = opts.endFace === undefined ? 'tired' : opts.endFace;
    if (!global.Crab.names.expressions.includes(endFace))
      throw new Error('facepalm: invalid endFace');
    const p = c.px, sign = side === 'r' ? 1 : -1;
    const other = side === 'r' ? 'l' : 'r';
    const hand = c.parts.claws[side];
    const at = u => t + u*dur;
    const set = (target, vars, u) => tl.set(target, {...vars, immediateRender:false}, at(u));
    const to = (target, vars, u, len, ease='power2.inOut') =>
      tl.to(target, {...vars, duration:len*dur, ease, immediateRender:false}, at(u));

    // A small forearm fills the connection the stock raised-claw pose lacks.
    // It is inside the rig's squash node, behind the existing open-claw sprite.
    const arm = helper(c.parts.squash, 'crab-facepalm-forearm', 8*p, 2*p,
      'z-index:2;background:currentColor;filter:brightness(.84);transform-origin:0% 50%;');
    const shoulder = side === 'r' ? 17 : 3;
    arm.style.left = shoulder*p + 'px';
    arm.style.top = 5*p + 'px';

    function reach(u, len, state, ease='power2.inOut', head={x:0,y:0,rotation:0}) {
      to(hand, {
        x:state.x*p, y:state.y*p, rotation:state.rotation,
        scaleX:state.scale || 1, scaleY:state.scale || 1
      }, u, len, ease);
      // Authored endpoint geometry, not measurements or runtime callbacks.
      const angle = head.rotation*Math.PI/180;
      const sx = 10 + (shoulder-10)*Math.cos(angle) + 6*Math.sin(angle) + head.x;
      const sy = 12 + (shoulder-10)*Math.sin(angle) - 6*Math.cos(angle) + head.y;
      const palmX = (side === 'r' ? 19 : 1) + state.x;
      const palmY = 6 + state.y;
      const dx = palmX-sx, dy = palmY-sy;
      to(arm, {
        x:(sx-shoulder)*p, y:(sy-6)*p,
        rotation:Math.atan2(dy,dx)*180/Math.PI,
        scaleX:Math.hypot(dx,dy)/8
      }, u, len, ease);
    }
    function headPose(u, len, x, rotation) {
      const y = .8;
      to(c.parts.body, {x:x*p,y:y*p,rotation}, u, len, 'sine.inOut');
      // Move the same claw with the forehead. Feet and host stay planted.
      const rad = rotation*Math.PI/180;
      const dx = (sign*1.5*(Math.cos(rad)-1) + 9.2*Math.sin(rad)) + x;
      const dy = sign*1.5*Math.sin(rad) + 9.2*(1-Math.cos(rad)) + y;
      reach(u, len, {
        x:-sign*8.1+dx, y:-3.6+dy,
        rotation:-sign*26+rotation, scale:1.3
      }, 'sine.inOut', {x,y,rotation});
    }

    // 1. Recognition: settle, notice the error, then a deliberately held stare.
    c.view(t, 'front', dur*.055);
    c.pose(t, 'stand', dur*.055);
    c.face(t, 'normal');
    set(c.parts.body, {x:0,y:0,rotation:0,transformOrigin:'50% 100%'}, 0);
    set(c.parts.eyes, {x:0,y:0}, 0);
    set(hand, {scaleX:1,scaleY:1,filter:'none'}, 0);
    set(arm, {opacity:0, x:0, y:0, rotation:side === 'r' ? 0 : 180, scaleX:.25}, 0);
    c.squash(t, 1, dur*.055);
    if (opts.error !== false) {
      const error = errorBubble(c, opts.errorColor || '#b6314c', side);
      tl.set(error, {opacity:0,scale:.6,x:0,y:0,rotation:0,immediateRender:true}, 0);
      tl.set(error, {opacity:1,immediateRender:false}, at(.07));
      to(error, {scale:1,rotation:-sign*4}, .07, .045, 'back.out(1.8)');
      to(error, {rotation:0}, .115, .035);
      to(error, {opacity:0,y:-p*.6,scale:.92}, .76, .09, 'power2.in');
    }
    c.face(at(.08), 'surprise');
    to(c.parts.eyes, {x:sign*.35*p,y:-.25*p}, .08, .025, 'power2.out');
    c.squash(at(.08), 1.035, dur*.045);
    c.squash(at(.125), 1, dur*.035);

    // 2. Wind-up: shoulders drop, claw peels outward before swinging inward.
    c.face(at(.215), 'tired');
    to(c.parts.eyes, {x:0,y:0}, .215, .025);
    c.claw(at(.22), side, 'open', 0);
    c.claw(at(.22), other, 'down', dur*.06);
    to(c.parts.body, {y:.3*p}, .22, .065, 'power2.in');
    set(arm, {opacity:1}, .22);
    set(hand, {filter:'brightness(.84)'}, .22);
    reach(.22, .065, {x:sign*.75,y:-1.7,rotation:sign*20,scale:1.12}, 'power2.out');
    reach(.285, .07, {x:-sign*7.6,y:-4.2,rotation:-sign*32,scale:1.3}, 'power3.in');

    // 3. Contact: a short compression and recoil, eyes shut under the palm.
    c.face(at(.355), 'closed');
    c.squash(at(.355), .94, dur*.025);
    to(c.parts.body, {y:.55*p}, .355, .025, 'power2.in');
    reach(.355, .025, {x:-sign*8.1,y:-3.05,rotation:-sign*26,scale:1.3}, 'power2.out',
      {x:0,y:.55,rotation:0});
    c.squash(at(.38), 1, dur*.05);
    // The resting palm stays on the forehead for a beat before shaking.

    // 4. Three diminishing 'no-no-no' shakes. The palm follows the head;
    // the opposite claw lags by one small beat. No world-position tween.
    const shakeStart = .425, shakeSpan = .29, half = shakeSpan/(shakes*2);
    // Stock forearm keeps the lagging free claw joined to the tilting shell.
    set(c.parts.clawArms[other], {opacity:1,x:other === 'l' ? 0 : -3*p}, shakeStart);
    for (let i=0; i<shakes*2; i++) {
      const u = shakeStart+i*half;
      const a = (1-i/(shakes*2)*.32)*intensity;
      const dir = (i%2 ? -1 : 1)*sign;
      headPose(u, half, dir*.65*a, dir*3.2*a);
      to(c.parts.claws[other], {rotation:-dir*7*a,y:.18*p}, u+half*.2, half*.8, 'sine.inOut');
    }
    headPose(.715, .055, 0, 0);
    to(c.parts.claws[other], {rotation:0,y:0}, .735, .04);
    set(c.parts.clawArms[other], {opacity:0}, .81);

    // 5. Sigh: hold the cover, slide the palm off, open tired eyes, settle.
    to(c.parts.body, {y:.8*p}, .77, .04, 'power2.in');
    reach(.77, .04, {x:-sign*7.9,y:-2.7,rotation:-sign*20,scale:1.3}, 'power2.in',
      {x:0,y:.8,rotation:0});
    c.face(at(.82), endFace);
    reach(.81, .065, {x:-sign*3.3,y:-.9,rotation:-sign*9,scale:1.08}, 'power2.inOut',
      {x:0,y:.55,rotation:0});
    to(c.parts.body, {y:.55*p}, .81, .065);
    to(arm, {opacity:0}, .86, .02);
    c.claw(at(.875), side, 'down', dur*.08);
    to(hand, {scaleX:1,scaleY:1}, .875, .08);
    set(hand, {filter:'none'}, .875);
    to(c.parts.body, {x:0,y:0,rotation:0}, .875, .09, 'power2.out');
    c.squash(at(.875), .975, dur*.025);
    c.squash(at(.9), 1, dur*.065);
    c.legs(at(.9), 'stand', dur*.065);
    to(c.parts.eyes, {x:0,y:0}, .9, .065);
    set(arm, {opacity:0}, 1);
    set(c.parts.body, {transformOrigin:'50% 50%'}, 1);
    return t + dur;
  }

  global.Crab.action('facepalm', (c,t,opts={}) => facepalm(c.tl,c,t,opts));
})(window);
/**
 * fight-crab — two claw fighters, duck, block, counter, grounded knockout.
 * Load after crab.js. No callbacks, timers, randomness or extra timelines.
 *
 * c.do(t, 'fight-crab', {
 *   dur:5.2, direction:'right', opponentColor:'blue', x:100, y:870,
 *   gap:23*c.px, winner:'self', stars:3, recover:false, winText:''
 * });
 *
 * x/y: authored start of SELF (supply after earlier moveTo calls).
 * gap: distance between host origins, NOT shell edges; default 23 * px.
 * opponent: optional existing Crab, sibling, same tl and px. It is positioned
 * at x +/- gap, y for this action; do not schedule another action on either rig.
 * Without opponent a hidden rig is created once at authoring time and shown at t.
 * Owned opponent remains visible at the end; hide/reuse it through c.fightCrab.
 * Repeated calls on c reuse the previous opponent and clear previous effects.
 * winner: 'self' | 'opponent'; recover: loser gets up in the final phase.
 * stars: integer 0..5. starColor: CSS color. winText: optional short speech.
 * Returns t + dur from the registered callback (Crab.do itself returns c).
 * c.fightCrab = {opponent, winner, loser, effects, start, end}.
 *
 * The shipped rig calls action(c,t,opts), not action(tl,c,t,opts).
 * The adapter below feeds its tl to the four-argument implementation.
 * Views/expressions are rig paint gates; all motion targets rig motion nodes.
 */
(function(global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function fightCrab(tl, c, t, o = {}) {
    const dur = o.dur ?? 5.2;
    if (!Number.isFinite(dur) || dur < 2.6) throw new Error('fight-crab: dur must be >= 2.6');
    const dir = o.direction === 'left' ? -1 : 1;
    if (o.direction && !['left','right'].includes(o.direction)) throw new Error('fight-crab: direction is left/right');
    if (o.winner && !['self','opponent'].includes(o.winner)) throw new Error('fight-crab: winner is self/opponent');
    const p = c.px, q = dur / 5.2;
    const A = s => t + s * q, D = d => d * q;
    const x = o.x ?? Number(gsap.getProperty(c.el, 'x'));
    const y = o.y ?? Number(gsap.getProperty(c.el, 'y'));
    const gap = o.gap ?? 23 * p;
    if (![x,y,gap].every(Number.isFinite) || gap < 21*p || gap > 25*p)
      throw new Error('fight-crab: finite x/y and gap in 21..25 pixels of rig');
    const count = o.stars ?? 3;
    if (!Number.isInteger(count) || count < 0 || count > 5) throw new Error('fight-crab: stars must be integer 0..5');
    const parent = c.el.parentElement;
    const previous=c.fightCrab;
    if(previous) {
      tl.set(previous.stars,{opacity:0,immediateRender:false},t);
      tl.set(previous.effects,{opacity:0,immediateRender:false},t);
    }
    let opponent = o.opponent || (previous && previous.opponent);
    if (opponent) {
      if (opponent === c || opponent.tl !== tl || opponent.px !== p || opponent.el.parentElement !== parent)
        throw new Error('fight-crab: opponent must be a sibling Crab on the same tl with the same px');
    } else {
      const host = document.createElement('div');
      host.className = 'fight-crab-opponent';
      parent.appendChild(host);
      opponent = Crab(tl, host, {
        x:x+dir*gap, y, px:p, color:o.opponentColor ?? 'blue',
        view:dir === 1 ? '34-l' : '34-r', hidden:true, zIndex:6
      });
    }
    const reversed = o.winner === 'opponent';
    const win = reversed ? opponent : c, lose = reversed ? c : opponent;
    const wd = reversed ? -dir : dir, ld = -wd;
    const initial = new Map([[c,x],[opponent,x+dir*gap]]);
    const wx = initial.get(win) + wd*p, lx = initial.get(lose) + ld*p;
    const near = d => d === 1 ? 'r' : 'l';
    const far = d => d === 1 ? 'l' : 'r';
    const wn = near(wd), wf = far(wd), ln = near(ld), lf = far(ld);
    const winLayer=Number(win.el.style.zIndex)||5, loseLayer=Number(lose.el.style.zIndex)||6;
    const set = (el, vars, s) => tl.set(el,{...vars,immediateRender:A(s)===0},A(s));
    const tween = (el, vars, s, d=.16, ease='power2.inOut') =>
      tl.to(el,{...vars,duration:D(d),ease,immediateRender:false},A(s));
    const R = (actor,s,d,vars,ease='power2.inOut') => tween(actor.rig,vars,s,d,ease);
    const leg = (actor,s,state,d=.12) => actor.legs(A(s),state,D(d));
    function limb(actor, side, shape, facing, s, d, vars, ease='power2.inOut') {
      Object.entries(actor.parts.clawSprites[side]).forEach(([key,el]) => set(el,{opacity:key===shape?1:0},s));
      set(actor.parts.clawArms[side],{opacity:shape==='punch'?1:0,x:facing<0?-3*p:0},s);
      tween(actor.anchors[side],{x:0,y:shape==='punch'?0:-p},s,d);
      tween(actor.parts.claws[side],{x:0,y:0,rotation:0,...vars},s,d,ease);
    }
    function stance(actor, facing, s, d=.18) {
      R(actor,s,d,{x:0,y:0,rotation:0,scaleX:1,scaleY:1});
      leg(actor,s,'stand',d);
      limb(actor,near(facing),'raised',facing,s,d,{x:-facing*p,y:-3*p,rotation:-facing*8});
      limb(actor,far(facing),'grip',facing,s,d,{x:facing*p,y:-p,rotation:facing*5});
    }
    function windup(actor, facing, s, d=.22) {
      R(actor,s,d,{x:-facing*.6*p,y:0,rotation:-facing*12,scaleX:1.04,scaleY:.92},'power2.in');
      leg(actor,s,'crouch',d);
      limb(actor,near(facing),'open',facing,s,d,{x:-facing*1.6*p,y:-4*p,rotation:-facing*28});
    }
    function punch(actor,facing,s,d=.12,high=false,reach=5+(gap/p-23)) {
      R(actor,s,d,{x:facing*.8*p,y:-.5*p,rotation:facing*4,scaleX:1,scaleY:1},'power3.in');
      leg(actor,s,'stand',d);
      limb(actor,near(facing),'punch',facing,s,d,{x:facing*reach*p,y:-(high?3:1)*p},'power3.in');
    }
    function pixel(parentNode, rows, unit, color, cls) {
      const el = document.createElement('div');
      el.className = cls;
      const w = Math.max(...rows.map(r=>r.length)), h=rows.length;
      el.style.cssText = 'position:absolute;left:0;top:0;width:'+w*unit+'px;height:'+h*unit+'px;overflow:visible;opacity:0;pointer-events:none;';
      el.setAttribute('data-layout-allow-overflow','true');
      const svg = document.createElementNS(NS,'svg');
      svg.setAttribute('viewBox','0 0 '+w+' '+h);
      svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
      svg.setAttribute('shape-rendering','crispEdges');
      const path = document.createElementNS(NS,'path');
      let data='';
      rows.forEach((r,yy)=>[...r].forEach((v,xx)=>{if(v!=='.')data+='M'+xx+' '+yy+'h1v1h-1Z';}));
      path.setAttribute('d',data); path.setAttribute('fill',color);
      svg.appendChild(path); el.appendChild(svg); parentNode.appendChild(el);
      tl.set(el,{opacity:0},0);
      return el;
    }
    const effects = document.createElement('div');
    effects.className='fight-crab-effects';
    effects.style.cssText='position:absolute;inset:0;overflow:visible;pointer-events:none;z-index:12;';
    effects.setAttribute('data-layout-ignore','true'); parent.appendChild(effects);
    function impact(s,xx,yy,big=false,color='#efbd42') {
      const rows=['....x....','..x.x.x..','...xxx...','.xxxxxxx.','xxxxxxxxx','.xxxxxxx.','...xxx...','..x.x.x..','....x....'];
      const unit=p*(big?.72:.48), n=rows.length*unit;
      const flash = pixel(effects,rows,unit,color,'fight-crab-impact');
      set(flash,{x:xx-n/2,y:yy-n/2,opacity:1,scale:.6,rotation:0},s);
      tween(flash,{scale:big?1.15:1,rotation:wd*12},s,.065,'power3.out');
      tween(flash,{scale:.65,opacity:0},s+.09,.12,'power2.in');
      for(let i=0;i<4;i++) {
        const dot=pixel(effects,['xx','xx'],p*.32,color,'fight-crab-chip');
        const sx=i%2?1:-1, sy=i<2?-1:1;
        set(dot,{x:xx,y:yy,opacity:1},s+.02);
        tween(dot,{x:xx+sx*p*(big?3.1:2),y:yy+sy*p*1.8,opacity:0},s+.02,.25,'power2.out');
      }
    }

    // Plant feet, turn painted views towards one another, build the guard.
    c.moveTo(A(0),x,y,0,{gait:'none'}).show(A(0));
    opponent.moveTo(A(0),x+dir*gap,y,0,{gait:'none'}).show(A(0));
    if (o.opponentColor) opponent.color(A(0),o.opponentColor);
    win.view(A(0),wd===1?'34-r':'34-l',0).face(A(0),'angry');
    lose.view(A(0),ld===1?'34-r':'34-l',0).face(A(0),'angry');
    [win,lose].forEach(actor=> {
      set(actor.parts.rotation,{rotation:0},0);
      set(actor.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1,transformOrigin:'50% 100%'},0);
      actor.squash(A(0),1,0);
    });
    stance(win,wd,0,.22); stance(lose,ld,0,.22);
    R(win,.24,.16,{scaleY:.92,scaleX:1.05});
    R(lose,.28,.16,{scaleY:.92,scaleX:1.05});
    win.moveTo(A(.46),wx,y,D(.34),{gait:'walk',ease:'power1.inOut'});
    lose.moveTo(A(.46),lx,y,D(.34),{gait:'walk',ease:'power1.inOut'});
    stance(win,wd,.80,.10); stance(lose,ld,.80,.10);

    // First strike whistles over the champion's very low duck.
    windup(lose,ld,.94,.20);
    R(win,1.12,.16,{x:-wd*.35*p,y:0,rotation:-wd*5,scaleX:1.07,scaleY:.55},'power3.out');
    leg(win,1.12,'crouch',.16);
    win.face(A(1.12),'surprise');
    punch(lose,ld,1.14,.12,true);
    lose.face(A(1.39),'surprise');
    stance(lose,ld,1.44,.20);
    stance(win,wd,1.58,.21);
    win.face(A(1.73),'angry'); lose.face(A(1.79),'angry');

    // Second strike: a legible two-claw block and a held contact.
    windup(lose,ld,1.88,.17);
    set(win.el,{zIndex:Math.max(winLayer,loseLayer)+2},2.00);
    R(win,2.00,.14,{x:0,y:0,rotation:wd*4,scaleX:1.04,scaleY:.88},'power2.out');
    leg(win,2.00,'crouch',.14);
    limb(win,wn,'grip',wd,2.00,.14,{x:wd*.5*p,y:-p,rotation:-wd*24});
    limb(win,wf,'grip',wd,2.00,.14,{x:wd*12*p,y:-p,rotation:wd*24});
    punch(lose,ld,2.05,.12,false,2+(gap/p-23));
    impact(2.17,wx+(wd===1?19:1)*p,y+5*p,false,'#fff8e8');
    win.squash(A(2.17),.93,D(.06));
    win.squash(A(2.23),1,D(.14));
    R(lose,2.32,.16,{x:-ld*.7*p,rotation:-ld*9},'power2.out');
    limb(lose,ln,'open',ld,2.32,.16,{x:0,y:-3*p,rotation:-ld*15});
    lose.face(A(2.32),'surprise');
    stance(win,wd,2.43,.16); stance(lose,ld,2.50,.16);
    set(win.el,{zIndex:winLayer},2.62);

    // The counter has a longer load, fast extension and immediate recoil.
    windup(win,wd,2.68,.26);
    win.squash(A(2.68),.9,D(.26));
    lose.face(A(2.87),'normal');
    punch(win,wd,2.96,.12,false);
    win.squash(A(2.96),1.06,D(.12));
    impact(3.08,lx+(wd===1?3:17)*p,y+4*p,true);
    lose.face(A(3.08),'surprise');
    lose.view(A(3.12),ld===1?'side-r':'side-l',D(.12));
    leg(lose,3.08,'air',.10);
    limb(lose,ln,'open',ld,3.08,.10,{x:0,y:0,rotation:0});
    limb(lose,lf,'open',ld,3.08,.10,{x:0,y:0,rotation:0});
    R(lose,3.08,.12,{x:wd*.8*p,y:0,rotation:wd*14,scaleX:1,scaleY:1},'power2.out');
    lose.squash(A(3.08),.84,D(.06));
    lose.squash(A(3.14),1,D(.14));
    stance(win,wd,3.25,.24);
    win.squash(A(3.08),1,D(.21));

    // Shift the pivot from feet to shell edge without changing the drawing.
    // (I - R) * delta-origin compensates the origin change at 14 degrees.
    const angle=wd*14*Math.PI/180, pivotDelta=4*p;
    set(lose.rig,{
      transformOrigin:'50% 75%',
      x:wd*.8*p+Math.sin(angle)*pivotDelta,
      y:(1-Math.cos(angle))*pivotDelta
    },3.20);
    limb(lose,lf,'open',ld,3.24,.20,{x:ld*2*p,y:0,rotation:0});
    lose.parts.legs.forEach((el,i)=>tween(el,{
      x:(i<2?(wd===1?1:3):(wd===1?-2:-1))*p,y:-p,rotation:0
    },3.24,.20));
    const fallY=0;
    R(lose,3.20,.45,{x:-wd*p,y:fallY,rotation:wd*90,scaleX:1,scaleY:1},'power2.in');
    // Short ground rebound and diminishing leg kicks sell the landing.
    R(lose,3.65,.08,{rotation:wd*84,scaleX:.97,scaleY:1.035},'power2.out');
    R(lose,3.73,.17,{rotation:wd*90,scaleX:1,scaleY:1},'power2.in');
    lose.face(A(3.65),'dead');
    tween(lose.parts.legs[0],{rotation:-18},3.91,.10,'power2.out');
    tween(lose.parts.legs[0],{rotation:0},4.01,.14);
    tween(lose.parts.legs[3],{rotation:18},4.12,.10,'power2.out');
    tween(lose.parts.legs[3],{rotation:0},4.22,.14);
    lose.face(A(4.18),'tired');

    // Champion celebrates once, then returns to a planted, relaxed stance.
    win.view(A(3.68),'front',D(.23)).face(A(3.68),'happy');
    limb(win,'l','raised',-1,3.68,.20,{x:0,y:-4*p,rotation:-12});
    limb(win,'r','raised',1,3.68,.20,{x:0,y:-4*p,rotation:12});
    leg(win,3.86,'air',.12);
    R(win,3.86,.12,{y:-p},'power2.out');
    R(win,3.98,.14,{y:0},'power2.in');
    leg(win,4.12,'stand',.10);
    limb(win,'l','down',-1,4.42,.23,{x:0,y:0,rotation:0});
    limb(win,'r','down',1,4.42,.23,{x:0,y:0,rotation:0});
    win.face(A(4.83),'blink').face(A(4.94),'happy');
    if(o.winText) win.say(A(4.14),String(o.winText),D(.94));

    // World-upright pixel stars. All ellipse samples are authored on the tl.
    const starGroup=document.createElement('div');
    starGroup.className='fight-crab-stars';
    starGroup.style.cssText='position:absolute;left:0;top:0;width:'+c.width+'px;height:'+c.height+'px;z-index:15;pointer-events:none;opacity:0;overflow:visible;';
    starGroup.setAttribute('data-layout-ignore','true'); lose.el.appendChild(starGroup);
    tl.set(starGroup,{opacity:0},0);
    const starEnd=o.recover?4.5:5.2, starStart=3.74;
    if(count) {
      set(starGroup,{opacity:1},starStart);
      const cx=(wd===1?18:2)*p, cy=5*p, unit=p*.30, size=7*unit;
      for(let i=0;i<count;i++) {
        const star=pixel(starGroup,['...x...','...x...','..xxx..','xxxxxxx','..xxx..','.xx.xx.','x.....x'],unit,o.starColor??'#e2ab28','fight-crab-star');
        const segments=32, loops=1.6;
        for(let j=0;j<=segments;j++) {
          const a=i/count*Math.PI*2+j/segments*Math.PI*2*loops;
          const vars={x:cx+Math.cos(a)*3.2*p-size/2,y:cy+Math.sin(a)*.85*p-size/2,scale:.86+.14*Math.sin(a),rotation:Math.cos(a)*12,opacity:1};
          if(j===0)set(star,vars,starStart);
          else tween(star,vars,starStart+(j-1)*(starEnd-starStart)/segments,(starEnd-starStart)/segments,'none');
        }
      }
    }
    if(o.recover) {
      tween(starGroup,{opacity:0},4.44,.13);
      lose.face(A(4.52),'tired');
      limb(lose,ln,'grip',ld,4.54,.18,{x:0,y:-p,rotation:0});
      limb(lose,lf,'grip',ld,4.54,.18,{x:0,y:-p,rotation:0});
      R(lose,4.54,.22,{x:0,y:-2*p,rotation:wd*35,scaleX:1,scaleY:.9},'power2.out');
      R(lose,4.76,.20,{x:0,y:0,rotation:0,scaleX:1,scaleY:.9},'power2.in');
      leg(lose,4.54,'crouch',.20);
      set(lose.rig,{transformOrigin:'50% 100%',y:-.4*p},4.96);
      stance(lose,ld,4.96,.24);
      lose.face(A(5.10),'normal');
    }
    c.fightCrab={opponent,winner:win,loser:lose,effects,stars:starGroup,start:t,end:t+dur};
    return t+dur;
  }
  Crab.action('fight-crab',(c,t,opts={})=>fightCrab(c.tl,c,t,opts));
})(window);
/**
 * hammer-build — three weighted hammer blows assemble a pixel website/tower.
 * Load after gsap.min.js and crab.js. c.do(t, 'hammer-build', opts).
 * opts: dur >= 3.6 (default 4.8), direction 'right'|'left',
 *       color CSS (build accent, default #48b6a5), text (0..12 chars),
 *       sparks/sweat boolean (true), keepBuild boolean (true).
 * Build footprint relative to actor host, in rig pixels:
 * right x=21..35, left x=-15..-1, y=7..16; peak sparks ±3 px.
 * All DOM is allocated once while scheduling. All motion is on c.tl.
 * Owns view, pose, both claws, face, squash and legs until t + dur.
 * Building remains attached to c.el, outside its pose/squash hierarchy.
 * A later world move of c.el carries the finished building with the actor.
 * Crab 1.0 invokes actions as (c,t,opts), so the wrapper passes c.tl below.
 */
(function (global) {
  'use strict';
  if (!global.Crab) throw new Error('hammer-build: load crab.js first');
  const NS = 'http://www.w3.org/2000/svg';
  function node(parent, name, x, y, w, h, css) {
    const e = document.createElement('div');
    e.className = 'crab-hammer-' + name;
    e.style.cssText = 'position:absolute;left:' + x + 'px;top:' + y +
      'px;width:' + w + 'px;height:' + h + 'px;overflow:visible;pointer-events:none;' + (css || '');
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function pixel(parent, rows, unit, color, name) {
    const el = node(parent, name, 0, 0, rows[0].length * unit, rows.length * unit, 'color:' + color + ';');
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + rows[0].length + ' ' + rows.length);
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    const path = document.createElementNS(NS, 'path');
    let d = '';
    rows.forEach((row, y) => [...row].forEach((v, x) => { if (v === '#') d += 'M' + x + ' ' + y + 'h1v1h-1Z'; }));
    path.setAttribute('d', d); path.setAttribute('fill', 'currentColor');
    svg.appendChild(path); el.appendChild(svg); return el;
  }
  function hammerBuild(tl, c, t, opts) {
    const o = opts || {};
    const dur = o.dur == null ? 4.8 : Number(o.dur);
    if (!Number.isFinite(dur) || dur < 3.6) throw new Error('hammer-build: dur must be >= 3.6 seconds');
    const dir = o.direction == null ? 'right' : o.direction;
    if (dir !== 'right' && dir !== 'left') throw new Error('hammer-build: direction must be right or left');
    const s = dir === 'left' ? -1 : 1, side = s > 0 ? 'r' : 'l', other = s > 0 ? 'l' : 'r';
    const p = c.px, k = dur / 4.8, at = v => t + v * k;
    const accent = o.color || '#48b6a5', ink = '#24232c', cream = '#fff8e8', g = p / 3;
    const world = node(c.el, 'world', 0, 0, 20 * p, 16 * p, 'z-index:0;opacity:0;');
    const buildX = (s > 0 ? 21 : -15) * p, buildW = 14 * p;
    const hitX = (s > 0 ? 24 : -4) * p;
    const set = (el, v, a) => tl.set(el, { ...v, immediateRender: a === 0 }, a);
    const tween = (el, v, a, d, ease) => tl.to(el, {
      ...v, duration: d * k, ease: ease || 'power2.inOut', immediateRender: false
    }, at(a));
    set(world, { opacity: 0 }, 0); set(world, { opacity: 1 }, t);
    const foot = node(world, 'plinth', buildX - g, 16 * p, buildW + 2 * g, 2 * g,
      'background:' + ink + ';box-shadow:0 ' + g + 'px 0 #24232c18;');
    const site = node(world, 'site', buildX, 0, buildW, 16 * p);
    const rows = [];
    for (let i = 0; i < 3; i++) {
      const y = (13 - i * 3) * p;
      const block = node(site, 'block block-' + i, 0, y, buildW, 3 * p,
        'background:' + ink + ';transform-origin:50% 100%;opacity:0;');
      node(block, 'rim', g, g, buildW - 2 * g, 3 * p - 2 * g, 'background:' + cream + ';');
      const raw = node(block, 'raw', 2 * g, 2 * g, buildW - 4 * g, 3 * p - 4 * g,
        'background:#e5d3b9;');
      for (let j = 0; j < 3; j++) node(raw, 'grain', (2 + j * 11) * g, g, (4 + j) * g, g,
        'background:#cbb99f;');
      const face = node(block, 'finished', g, g, buildW - 2 * g, 3 * p - 2 * g, 'opacity:0;');
      if (i === 0) {
        face.style.background = accent;
        node(face, 'button', 2 * g, 2 * g, 14 * g, 3 * g, 'background:' + cream + ';');
        node(face, 'button-mark', 4 * g, 3 * g, 8 * g, g, 'background:' + ink + ';');
        node(face, 'footer-line', 22 * g, 2 * g, 14 * g, g, 'background:' + cream + ';');
        node(face, 'footer-line', 22 * g, 4 * g, 10 * g, g, 'background:' + cream + ';');
      } else if (i === 1) {
        node(face, 'tile', 2 * g, g, 9 * g, 5 * g, 'background:#d97757;');
        node(face, 'tile-inset', 3 * g, 2 * g, 3 * g, 2 * g, 'background:' + cream + ';');
        node(face, 'body-line', 14 * g, g, 22 * g, g, 'background:' + ink + ';');
        node(face, 'body-line', 14 * g, 3 * g, 18 * g, g, 'background:#b7b2a7;');
        node(face, 'body-line', 14 * g, 5 * g, 12 * g, g, 'background:#b7b2a7;');
      } else {
        face.style.background = ink;
        ['#d97757', '#e9ba4c', accent].forEach((col, j) =>
          node(face, 'browser-dot', (2 + j * 3) * g, 2 * g, 2 * g, 2 * g, 'background:' + col + ';'));
        const bar = node(face, 'address', 13 * g, g, 24 * g, 4 * g,
          'background:' + cream + ';display:flex;align-items:center;padding-left:' + g + 'px;color:' + ink +
          ';font:bold ' + (1.9 * g) + 'px monospace;white-space:nowrap;overflow:hidden;');
        if (o.text) bar.textContent = String(o.text).slice(0, 12);
        else node(bar, 'address-line', g, 1.5 * g, 17 * g, g, 'background:#b7b2a7;');
      }
      set([block, face], { opacity: 0 }, 0);
      rows.push({ block, raw, face, y });
    }
    const success = pixel(world, ['......##','.....##.','#...##..','##.##...','.###....','..#.....'],
      g, accent, 'success');
    success.style.left = (buildX + buildW - 8 * g) + 'px';
    success.style.top = (5 * p - g) + 'px';
    set(success, { opacity: 0, scale: 0.6, y: g }, 0);
    const claw = c.parts.claws[side], arm = c.parts.clawArms[side];
    // The existing rig arm becomes a telescoping pixel forearm. Its inner end
    // remains at the shell; its outer end meets the gripping claw at every key pose.
    set(arm, { transformOrigin: '0% 50%' }, at(.36));
    function reach(a, x, y, d) {
      const dx = x + p, dy = y;
      tween(claw, { x, y, rotation: 0 }, a, d);
      tween(arm, { x: 0, y: -.9 * p, rotation: Math.atan2(dy, dx) * 180 / Math.PI,
        scaleX: Math.hypot(dx, dy) / (5 * p), opacity: 1 }, a, d);
    }
    function sparks(a, x, y, count) {
      if (o.sparks === false) return;
      const flight = [[-2.5,-2.9],[-.8,-3.7],[1.4,-3.3],[3,-2.2],[3.5,-.5],[-2.8,-.7],[.2,-2.8]];
      for (let j = 0; j < count; j++) {
        const e = pixel(world, j % 2 ? ['.#.','###','.#.'] : ['##','##'], g,
          j % 3 ? '#e9ba4c' : '#d97757', 'spark');
        e.style.left = (x - g) + 'px'; e.style.top = (y - g) + 'px';
        set(e, { opacity: 0, x: 0, y: 0, scale: 1 }, 0);
        set(e, { opacity: 1, x: 0, y: 0, scale: 1 }, at(a));
        const v = flight[j];
        tween(e, { x: v[0] * p, y: v[1] * p, rotation: s * (j % 2 ? 25 : -15) }, a, .15, 'power2.out');
        tween(e, { x: v[0] * p * 1.3, y: (v[1] + 2.5) * p, opacity: 0, scale: .3 },
          a + .15, .24, 'power2.in');
      }
    }
    c.pose(t, 'stand', 0).face(t, 'normal').view(t, s > 0 ? '34-r' : '34-l', .22 * k);
    c.hold(at(.26), 'hammer', side).claw(at(.26), side, 'grip', .08 * k);
    const hammer = c.parts.props[side].hammer;
    // Held tool rotates about its grip, deliberately away from its bounding-box center.
    // Its contact and silhouette are inspected in the phase snapshots.
    hammer.setAttribute('data-layout-ignore', 'true');
    set(hammer, { rotation: -s * 20 }, at(.26));
    c.legs(at(.28), 'step', .1 * k).legs(at(.46), 'stand', .12 * k);
    const starts = [.57, 1.55, 2.52], hits = [1.12, 2.10, 3.14];
    rows.forEach((row, i) => {
      const a = starts[i], hit = hits[i];
      const clawY = (row.y / p - 13) * p; // anchor y = 5px + clawY; head at +8px at contact.
      const arrive = i === 0 ? a - .2 : a + .10;
      const landing = i === 0 ? .22 : .16;
      set(row.block, { opacity: 1, x: s * 2 * p, y: -3 * p, rotation: -s * 6 }, at(arrive));
      tween(row.block, { x: 0, y: 0, rotation: 0 }, arrive, landing, 'power3.in');
      c.face(at(a), 'normal');
      c.claw(at(a), other, i === 2 ? 'open' : 'raised', .18 * k);
      reach(a, s * 7 * p, clawY, .25);
      tween(hammer, { rotation: -s * (i === 2 ? 48 : 30) }, a, .25, 'power2.out');
      c.rotate(at(a), -s * (i === 2 ? 5 : 3), .25 * k);
      c.squash(at(a), 1.04, .25 * k);
      // Brief held anticipation, then the head travels in a wide clockwise/counterclockwise arc.
      tween(hammer, { rotation: s * 180 }, hit - .17, .17, 'power3.in');
      c.rotate(at(hit - .17), 0, .17 * k).squash(at(hit - .17), 1, .17 * k);
      c.face(at(hit), 'blink');
      c.squash(at(hit), i === 2 ? .87 : .92, .075 * k);
      c.squash(at(hit + .075), 1.03, .12 * k).squash(at(hit + .195), 1, .16 * k);
      tween(row.block, { scaleY: .88, scaleX: 1.025 }, hit, .075, 'power1.in');
      tween(row.block, { scaleY: 1, scaleX: 1 }, hit + .075, .21, 'back.out(1.7)');
      set(row.raw, { opacity: 0 }, at(hit + .035));
      set(row.face, { opacity: 1 }, at(hit + .035));
      sparks(hit, hitX, row.y, i === 2 ? 7 : 5);
      // Recoil remains a visible held pose; unwrap rotation only while the tool is hidden.
      tween(hammer, { rotation: s * 133 }, hit + .075, .14, 'power2.out');
      tween(hammer, { rotation: s * 50 }, hit + .30, .16, 'power2.inOut');
      c.face(at(hit + .16), i === 2 ? 'surprise' : 'normal');
      c.claw(at(hit + .30), other, 'down', .14 * k);
    });
    // Comic wobble: one overenthusiastic final hit, then the header seats itself.
    tween(rows[2].block, { rotation: s * 7, x: s * .45 * p }, 3.38, .09, 'power2.out');
    tween(rows[2].block, { rotation: -s * 3, x: -s * .15 * p }, 3.47, .11, 'power2.inOut');
    tween(rows[2].block, { rotation: 0, x: 0 }, 3.58, .13, 'power2.out');
    c.face(at(3.50), 'tired');
    if (o.sweat !== false) {
      const drop = pixel(c.parts.body, ['..#..','.###.','.###.','#####','.###.','..#..'],
        g, '#5a91e5', 'sweat');
      drop.style.left = (s > 0 ? 15.2 * p : 3.2 * p) + 'px';
      drop.style.top = .3 * p + 'px';
      set(drop, { opacity: 0, scale: .4, y: -.2 * p }, 0);
      set(drop, { opacity: 1 }, at(2.76));
      tween(drop, { scale: 1, y: .3 * p }, 2.76, .18, 'power2.out');
      tween(drop, { y: 1.1 * p }, 3.12, .45, 'power1.in');
      tween(drop, { opacity: 0, scale: .5 }, 3.80, .10, 'none');
    }
    // Free the working claw, wipe the brow, then return to the neutral front rig.
    c.hold(at(3.64), null, side);
    set(hammer, { rotation: 0 }, at(3.65));
    reach(3.64, -s * 2 * p, -4.4 * p, .18);
    reach(3.82, -s * 4 * p, -4.4 * p, .11);
    reach(3.93, -s * 2.7 * p, -3.8 * p, .12);
    set(success, { opacity: 1 }, at(3.85));
    tween(success, { scale: 1, y: 0 }, 3.85, .25, 'back.out(1.8)');
    c.view(at(4.10), 'front', .28 * k).face(at(4.28), 'happy');
    tween(arm, { opacity: 0 }, 4.10, .2, 'none');
    c.pose(at(4.32), 'stand', .32 * k);
    c.rotate(at(4.32), 0, .32 * k).squash(at(4.32), 1, .32 * k);
    set(arm, { x: 0, y: 0, rotation: 0, scaleX: 1, scaleY: 1, opacity: 0,
      transformOrigin: '50% 50%' }, at(4.65));
    // Ends in the rig's ordinary neutral joints (with a happy expression).
    if (o.keepBuild === false) tween(world, { opacity: 0 }, 4.54, .26, 'power2.in');
    return t + dur;
  }
  global.Crab.action('hammer-build', (c, t, opts = {}) => hammerBuild(c.tl, c, t, opts));
})(window);
/**
 * HIGH-FIVE — two Claude crabs, 4.8 s by default, on ONE supplied timeline.
 * Load gsap.min.js > crab.js > crab-actions/high-five.js.
 *
 * c.do(t, 'high-five', {
 *   dur:4.8, direction:'right', x:-60, y:1000, centerX:540,
 *   partnerColor:'blue', jumpHeight:160, flashColor:'#ffd260'
 * });
 *
 * opts:
 * dur > 0 (recommended 3.6..6); direction right|left, or 1|-1;
 * x/y: starting host top-left, default build-time GSAP x/y;
 * centerX: clap seam, default inferred from x, px and approach;
 * approach: default 7*px, used to infer centerX when it is omitted;
 * jumpHeight: pixels, default 8*px; partnerColor: Crab color or CSS color;
 * partner: optional Crab with SAME tl, parent, px (otherwise built here);
 * flash/shadows: false to disable; flashColor: CSS color; text: optional;
 * hidePartner: true hides the partner at tEnd, default false.
 *
 * Both actors end standing, happy, bare-handed, facing front, beside the seam.
 * Props in l/r are cleared; head props remain. Owns both actors during the action.
 * c.highFive = {partner, end, contact, centerX, effects} exposes the last instance.
 * The rig's actual callback is (c,t,opts); tl is c.tl, and c.do returns c.
 * This scheduler itself returns tEnd. No callbacks/timers/random/own timeline.
 *
 * Flash envelope adapted from installed registry beat-accent:
 * sharp attack (0.06 s), expanding decay (0.28 s), local contact pulse.
 * The flash is repainted as pixels; the component's event/audio callback is unused.
 */
(function (global) {
  'use strict';
  if (!global.Crab) throw new Error('high-five: load crab.js first');
  const NS = 'http://www.w3.org/2000/svg';
  const finite = (v, fallback) => v == null ? fallback : Number(v);
  function box(parent, cls, w, h, z) {
    const n = document.createElement('div');
    n.className = cls;
    n.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;overflow:visible;pointer-events:none;z-index:' + z + ';';
    n.setAttribute('data-layout-ignore', 'true');
    parent.appendChild(n);
    return n;
  }
  function pixels(parent, rows, unit, color) {
    const svg = document.createElementNS(NS, 'svg');
    const w = Math.max(...rows.map(r => r.length));
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + rows.length);
    svg.setAttribute('width', w * unit);
    svg.setAttribute('height', rows.length * unit);
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible;';
    const paths = {};
    rows.forEach((row,y) => [...row].forEach((ch,x) => {
      if (ch !== '.') paths[ch] = (paths[ch] || '') + 'M' + x + ' ' + y + 'h1v1h-1Z';
    }));
    Object.keys(paths).forEach(ch => {
      const p = document.createElementNS(NS, 'path');
      p.setAttribute('d', paths[ch]);
      p.setAttribute('fill', ch === 'w' ? '#fffdf0' : color);
      svg.appendChild(p);
    });
    parent.appendChild(svg);
  }

  Crab.action('high-five', (c, t, opts = {}) => {
    const tl = c.tl, p = c.px, parent = c.el.parentElement;
    const dur = finite(opts.dur, 4.8), k = dur / 4.8;
    const dir = opts.direction === 'left' || opts.direction === -1 ? -1 : 1;
    const x0 = finite(opts.x, Number(gsap.getProperty(c.el, 'x')) || 0);
    const y0 = finite(opts.y, Number(gsap.getProperty(c.el, 'y')) || 0);
    const approach = finite(opts.approach, 7 * p);
    const cx = finite(opts.centerX, x0 + (dir === 1 ? 23 * p + approach : -3 * p - approach));
    const height = finite(opts.jumpHeight, 8 * p);
    if (![dur,x0,y0,approach,cx,height].every(Number.isFinite) || dur <= 0 || height <= 0 || approach < 0) {
      throw new Error('high-five: finite coordinates, dur/jumpHeight > 0 and approach >= 0 required');
    }
    if (!parent) throw new Error('high-five: actor needs a parent');
    const at = v => t + v * k;
    const set = (el, vars, a) => tl.set(el, {...vars, immediateRender:a === 0}, a);
    const to = (el, vars, a, d, ease='power2.inOut') =>
      tl.to(el, {...vars, duration:d*k, ease, immediateRender:false}, at(a));
    const peerX = 2 * cx - x0 - c.width;
    let peer = opts.partner;
    if (peer) {
      if (peer === c || peer.tl !== tl || peer.px !== p || peer.el.parentElement !== parent) {
        throw new Error('high-five: partner must be another Crab with the same timeline, parent and px');
      }
    } else {
      const host = box(parent, 'crab-high-five-partner', c.width, c.height, Number(c.el.style.zIndex) || 5);
      peer = Crab(tl, host, {x:peerX,y:y0,px:p,color:opts.partnerColor || 'blue',
        view:dir === 1 ? '34-l' : '34-r',hidden:t > 0});
    }
    const actors = [
      {c, s:dir, x:x0, inner:dir === 1 ? 'r' : 'l', outer:dir === 1 ? 'l' : 'r'},
      {c:peer, s:-dir, x:peerX, inner:dir === 1 ? 'l' : 'r', outer:dir === 1 ? 'r' : 'l'}
    ];
    const effects = [];

    // The registered actor channels are authored in chronological order.
    actors.forEach((a, index) => {
      const r = a.c, s = a.s;
      const contactX = s === 1 ? cx - 21.5*p : cx + 1.5*p;
      const stopX = contactX - s*1.5*p, landX = contactX - s*p;
      const jumpY = y0 - height;
      // Lower the whole pose a little as the crouch shortens the feet.
      // Moving the complete rig preserves the body-to-leg connection.
      const crouch = (a0,d,landing=false) => {
        r.legs(at(a0),'crouch',d*k);
        to(r.rig,{y:(landing ? .25 : .5)*p},a0,d);
      };
      r.show(t).view(t, s === 1 ? '34-r' : '34-l', 0)
        .pose(t,'stand',0).squash(t,1,0).rotate(t,0,0).face(t,'happy')
        .hold(t,null,'l').hold(t,null,'r');
      set(r.el,{x:a.x,y:y0},t);
      set(r.parts.gait,{x:0,y:0},t);
      if (index === 1 && opts.partnerColor) r.color(t,opts.partnerColor);

      // Lean into the run. moveTo supplies alternating footfalls and body bob.
      r.rotate(at(.14),s*4,.08*k);
      r.moveTo(at(.22),stopX,y0,.86*k,{gait:'run',ease:'power1.inOut'});
      r.rotate(at(1.08),0,.16*k).view(at(1.08),'front',.20*k);
      r.squash(at(1.08),.91,.10*k).squash(at(1.18),1,.12*k);
      r.claw(at(1.10),a.inner,'open',.18*k);
      r.claw(at(1.30),a.inner,'raised',.20*k);
      r.claw(at(1.30),a.outer,'grip',.18*k);
      crouch(1.30,.20);
      // Limit lateral spread: reciprocal .76 squash made the palms meet before take-off.
      to(r.parts.squash,{scaleX:1.05,scaleY:.84},1.30,.22);

      // Release from planted feet; flight on the host, not an extra pose y-offset.
      to(r.rig,{y:0},1.52,.10,'power2.out');
      r.legs(at(1.52),'air',.10*k).squash(at(1.52),1.12,.09*k)
        .squash(at(1.61),1,.24*k);
      r.claw(at(1.52),a.outer,'open',.18*k);
      to(r.el,{x:contactX,y:jumpY},1.52,.40,'power2.out');
      // Exact vertical palms meet at the seam. Existing rig arm bridges the raised stem.
      to(r.parts.claws[a.inner],{x:0,y:-6*p,rotation:0},1.52,.32,'power2.out');
      set(r.parts.clawArms[a.inner],{opacity:1,scaleX:.45,x:a.inner === 'r' ? -p : 0,y:-3*p},at(1.60));

      // Four-frame contact hold, then recoil in opposite directions.
      r.face(at(1.92),'surprise').face(at(2.04),'happy');
      r.claw(at(2.04),a.inner,'open',.14*k).claw(at(2.18),a.inner,'down',.14*k);
      r.rotate(at(2.04),-s*4,.12*k).rotate(at(2.16),0,.26*k);
      to(r.el,{x:landX,y:y0},2.04,.38,'power2.in');
      set(r.parts.clawArms[a.inner],{opacity:0,scaleX:1,x:0,y:0},at(2.18));

      // Hard landing compresses, slower recovery carries the weight.
      crouch(2.42,.08,true);
      r.face(at(2.42),'blink');
      to(r.parts.squash,{scaleX:1.08,scaleY:.82},2.42,.08);
      to(r.rig,{y:0},2.50,.17,'power2.out');
      r.squash(at(2.50),1.06,.17*k).legs(at(2.50),'stand',.17*k).face(at(2.54),'happy');
      r.squash(at(2.67),1,.12*k);
      r.claw(at(2.76),'l','raised',.18*k).claw(at(2.76),'r','raised',.18*k);

      // Two small celebratory hops; blue answers coral a little late.
      const delay = index * .10;
      const hop = (a0,h,up,down) => {
        crouch(a0,.06);
        r.squash(at(a0),.87,.06*k);
        to(r.rig,{y:0},a0+.06,.07,'power2.out');
        r.legs(at(a0+.06),'air',.07*k).squash(at(a0+.06),1.04,.08*k);
        to(r.el,{y:y0-h},a0+.06,up,'power2.out');
        r.rotate(at(a0+.06),s*3.5,up*k);
        to(r.el,{y:y0},a0+.06+up,down,'power2.in');
        r.rotate(at(a0+.06+up),0,down*k);
        r.legs(at(a0+.06+up+down),'stand',.08*k)
          .squash(at(a0+.06+up+down),.90,.06*k)
          .squash(at(a0+.12+up+down),1,.12*k);
      };
      hop(2.94+delay,2.7*p,.17,.17);
      hop(3.50+delay,3.7*p,.20,.20);
      r.claw(at(4.12),'l','down',.30*k).claw(at(4.12),'r','down',.34*k)
        .squash(at(4.16),1,.26*k).rotate(at(4.16),0,.26*k).face(at(4.44),'happy');

      if (opts.shadows !== false) {
        const sh = box(parent,'crab-high-five-shadow',12*p,1.4*p,Math.max(0,(Number(r.el.style.zIndex)||5)-1));
        sh.style.background = '#233137';
        sh.style.clipPath = 'polygon(12% 0,88% 0,88% 20%,100% 20%,100% 80%,88% 80%,88% 100%,12% 100%,12% 80%,0 80%,0 20%,12% 20%)';
        sh.style.transformOrigin = '50% 50%';
        set(sh,{x:a.x+4*p,y:y0+16*p-7,opacity:0,scaleX:1,scaleY:1},0);
        set(sh,{opacity:.15},t);
        to(sh,{x:stopX+4*p},.22,.86,'power1.inOut');
        to(sh,{x:contactX+4*p,scaleX:.65,scaleY:.65,opacity:.075},1.52,.40,'power2.out');
        to(sh,{x:landX+4*p,scaleX:1.10,scaleY:1,opacity:.18},2.04,.38,'power2.in');
        to(sh,{scaleX:1,opacity:.15},2.50,.25,'power2.out');
        [2.94+delay,3.50+delay].forEach((h0,i) => {
          const up = i ? .20 : .17;
          to(sh,{scaleX:.8,scaleY:.8,opacity:.10},h0+.06,up,'power2.out');
          to(sh,{scaleX:1,scaleY:1,opacity:.15},h0+.06+up,up,'power2.in');
        });
        effects.push(sh);
      }
    });

    if (opts.flash !== false) {
      const unit = p*.55, size = 13*unit;
      const fx = box(parent,'crab-high-five-flash',size,size,30);
      fx.style.transformOrigin = '50% 50%';
      pixels(fx,[
        '......g......','......g......','..g..ggg..g..','...gggwggg...',
        '...ggwwwgg...','..ggwwwwwgg..','gggwwwwwwwggg','..ggwwwwwgg..',
        '...ggwwwgg...','...gggwggg...','..g..ggg..g..','......g......','......g......'
      ],unit,opts.flashColor || '#ffd260');
      set(fx,{x:cx-size/2,y:y0-height-size/2,opacity:0,scale:.25},0);
      tl.fromTo(fx,{scale:.25,opacity:0},{scale:1,opacity:1,duration:.06*k,ease:'expo.out',immediateRender:false},at(1.92));
      to(fx,{scale:1.35,opacity:0},1.98,.28,'power3.out');
      const rays = [[-1,0],[1,0],[0,-1],[0,1],[-.75,-.75],[.75,-.75],[-.75,.75],[.75,.75]];
      rays.forEach(([dx,dy],i) => {
        const spark = box(parent,'crab-high-five-spark',p*.65,p*.65,29);
        spark.style.background = i%2 ? '#fffdf0' : (opts.flashColor || '#ffd260');
        set(spark,{x:cx-p*.325,y:y0-height-p*.325,opacity:0,scale:1},0);
        set(spark,{opacity:1},at(1.96));
        to(spark,{x:cx+dx*5.3*p-p*.325,y:y0-height+dy*5.3*p-p*.325,scale:.35,opacity:0},1.96,.32,'power2.out');
        effects.push(spark);
      });
      effects.push(fx);
    }
    if (opts.text) c.say(at(4.04),String(opts.text),.66*k);
    const end = t + dur;
    if (opts.hidePartner) peer.hide(end);
    c.highFive = {partner:peer,end,contact:at(1.92),centerX:cx,effects};
    return end;
  });
})(window);
/**
 * idle-sway — small, grounded front-view standby sway for Crab 1.0.
 * Load after gsap.min.js and crab.js, before scheduling.
 *
 * c.do(t, 'idle-sway', {dur:4.8, cycles:2, direction:'l',
 *                      tilt:2.4, bob:.26, squash:.008});
 *
 * dur: seconds > 0 (default 4.8).
 * cycles: complete left/right cycles, positive integer (default round(dur/2.4)).
 * direction: first lean 'l' or 'r' (default 'l').
 * tilt: degrees 0..4.5 (default 2.4).
 * bob: vertical amplitude in rig grid pixels 0..0.5 (default .26).
 * squash: fractional compression 0..0.02 (default .008).
 *
 * Requires front, standing, neutral rotation/squash/leg transforms.
 * Leaves view, face, claw sprites, held props, color and world x/y untouched.
 * Owns rotation.{x,y,rotation}, squash.{scaleX,scaleY} and leg transforms.
 * Do not overlap those channels with another action, pose or gait.
 * Ends at exactly t + dur in the neutral standing transforms.
 * The callback returns tEnd; Crab 1.0 c.do() itself still returns c.
 *
 * No runtime callbacks: contact compensation is baked into absolute fromTo
 * tweens on the caller's timeline. Foot centers remain at their rest positions.
 * Adapter accepts both requested (tl,c,t,opts) and rig 1.0 (c,t,opts) calls.
 */
(function (global) {
  'use strict';
  if (!global.Crab) throw new Error('idle-sway: load crab.js first');

  const jointCaps = new WeakMap();

  Crab.action('idle-sway', function (tl, c, t, opts) {
    if (tl && tl.parts && tl.tl) {
      const actor = tl, start = c, options = t;
      tl = actor.tl; c = actor; t = start; opts = options;
    }
    const o = opts || {};
    function number(name, fallback, min, max) {
      const value = o[name] === undefined ? fallback : o[name];
      if (!Number.isFinite(value) || value < min || value > max)
        throw new Error('idle-sway: ' + name + ' must be in ' + min + '..' + max);
      return value;
    }
    if (!tl || typeof tl.fromTo !== 'function' || !c || !c.parts)
      throw new Error('idle-sway: timeline and Crab actor required');
    if (!Number.isFinite(t) || t < 0)
      throw new Error('idle-sway: start must be finite and non-negative');

    const dur = number('dur', 4.8, 1 / 30, 600);
    const cycles = number('cycles', Math.max(1, Math.round(dur / 2.4)), 1, 250);
    if (!Number.isInteger(cycles)) throw new Error('idle-sway: cycles must be an integer');
    const direction = o.direction === undefined ? 'l' : o.direction;
    if (direction !== 'l' && direction !== 'r')
      throw new Error("idle-sway: direction must be 'l' or 'r'");
    const sign = direction === 'l' ? -1 : 1;
    const tilt = number('tilt', 2.4, 0, 4.5);
    const bob = number('bob', .26, 0, .5) * c.px;
    const squash = number('squash', .008, 0, .02);
    const period = dur / cycles;
    // Counter-rotating a square leg exposes a tiny triangular shoulder seam.
    // Coral overlap is behind the body, extends the existing leg, and is
    // visible only during this action. No rig source or sprite is changed.
    let caps = jointCaps.get(c);
    if (!caps) {
      caps = c.parts.legs.map(leg => {
        const cap = document.createElement('div');
        cap.className = 'idle-sway-joint-cap';
        cap.setAttribute('data-layout-allow-overflow', 'true');
        cap.style.cssText = 'position:absolute;left:0;top:' + (-.5 * c.px) +
          'px;width:' + (2 * c.px) + 'px;height:' + (.8 * c.px) +
          'px;background:currentColor;opacity:0;pointer-events:none';
        leg.appendChild(cap);
        return cap;
      });
      jointCaps.set(c, caps);
      tl.set(caps, {opacity:0}, 0);
    }
    tl.set(caps, {opacity:1}, t);
    const legLength = 4 * c.px;
    const footOffsets = [-7, -3, 3, 7].map(v => v * c.px);
    // time fraction, lean fraction, vertical fraction, compression fraction.
    // Small preload; left settle and recoil; center rise; right settle; return.
    const keys = [
      [0,    0,    0,    0],
      [.06, .10,  .30,  .30],
      [.23, 1,    1,    1],
      [.31, .94,  .78,  .78],
      [.50, 0,   -.32, -.45],
      [.72,-1,    .90,  .90],
      [.79,-.94,  .74,  .74],
      [1,    0,    0,    0]
    ];

    function pose(lean, vertical, compression) {
      const angle = sign * tilt * lean;
      const rad = angle * Math.PI / 180;
      const cos = Math.cos(rad), sin = Math.sin(rad);
      const y = bob * vertical;
      const k = 1 - squash * compression;
      const sx = 1 / k;
      // Inverse of rotation + bob + squash for each stationary foot center.
      // Adjust leg length and x at its shoulder, no lift, no fake walking.
      const legs = footOffsets.map(dx => {
        const localX = (cos * dx - sin * y) / sx;
        const localY = (-sin * dx - cos * y) / k;
        const length = (legLength + localY) / cos;
        return {
          x: localX - dx - length * sin,
          y: 0, rotation: -angle,
          scaleX: 1, scaleY: length / legLength
        };
      });
      return {whole:{x:0, y, rotation:angle}, shell:{scaleX:sx, scaleY:k}, legs};
    }
    function tween(target, from, to, start, length) {
      tl.fromTo(target, from, {
        ...to, force3D:false, duration:length, ease:'none', immediateRender:false
      }, start);
    }
    const rest = pose(0, 0, 0);
    tl.set(c.parts.rotation, {...rest.whole, force3D:false}, t);
    tl.set(c.parts.squash, {...rest.shell, force3D:false}, t);
    c.parts.legs.forEach((leg, i) => tl.set(leg, {...rest.legs[i], force3D:false}, t));

    for (let cycle = 0; cycle < cycles; cycle++) {
      for (let j = 1; j < keys.length; j++) {
        const a = keys[j - 1], b = keys[j];
        const segment = (b[0] - a[0]) * period;
        const steps = Math.max(4, Math.ceil(segment * 30));
        let previous = pose(a[1], a[2], a[3]);
        for (let step = 1; step <= steps; step++) {
          const u = step / steps, eased = (1 - Math.cos(Math.PI * u)) / 2;
          const mix = column => a[column] + (b[column] - a[column]) * eased;
          const next = pose(mix(1), mix(2), mix(3));
          const start = t + cycle * period + a[0] * period + (step - 1) * segment / steps;
          const length = segment / steps;
          tween(c.parts.rotation, previous.whole, next.whole, start, length);
          tween(c.parts.squash, previous.shell, next.shell, start, length);
          c.parts.legs.forEach((leg, i) => tween(leg, previous.legs[i], next.legs[i], start, length));
          previous = next;
        }
      }
    }
    // Exact neutral boundary, safe for concatenation and backwards seeking.
    const tEnd = t + dur;
    tl.set(caps, {opacity:0}, tEnd);
    tl.set(c.parts.rotation, rest.whole, tEnd);
    tl.set(c.parts.squash, rest.shell, tEnd);
    c.parts.legs.forEach((leg, i) => tl.set(leg, rest.legs[i], tEnd));
    return tEnd;
  });
})(window);
/**
 * JUGGLE — three pixel app tiles; nine alternating throws, head-catch punchline.
 * Load after assets/crab.js. Author with c.do(t, 'juggle', opts).
 *
 * opts:
 *   dur: 4.8             total seconds, finite >= 2.4
 *   direction: 'right'   first throw goes right; 'left' mirrors choreography
 *   height: 13*c.px      arc lift in parent pixels, >= 6*c.px
 *   size: 4*c.px         tile edge in parent pixels, 2*c.px .. 5*c.px
 *   spin: 0              integer complete rotations per flight, 0..2; 0 keeps glyphs readable
 *   icons: ['plane','play','music'] — EXACTLY three presets or
 *          {kind:'plane'|'play'|'music'|'chat'|'code', color:'#hex', src:'assets/local.png'}
 *          src is optional LOCAL media; glyph presets need no external assets.
 *   finish: 'hold'       'hold': relaxed hands + tile on head; 'clear': lower/fade tiles
 *
 * Owns front view, pose, both claws, legs, squash, eyes/face; feet/world stay planted.
 * Do not overlap another action on these channels. Held rig props are cleared.
 * Tiles are built ONCE under the rig's squash node; same three nodes throughout.
 * All motion is on the supplied timeline: no callback, own timeline, clock or RNG.
 * Returns t + dur from the registered callback. Crab 1.0 c.do() itself returns c.
 * Accepts BOTH Crab 1.0's (c,t,opts) and the (tl,c,t,opts) callback contract.
 * c.juggleState exposes {layer, tiles, end, finish} for build-time cleanup.
 */
(function (global) {
  'use strict';
  if (!global.Crab) throw new Error('juggle: load crab.js first');
  const NS = 'http://www.w3.org/2000/svg';
  const DEFAULTS = ['plane', 'play', 'music'];
  const COLOR = {plane:'#519fe0', play:'#e46962', music:'#66b887', chat:'#a17bd3', code:'#e6b94e'};
  const GLYPH = {
    plane: ['..........','........w.','......www.','...wwwwww.','.wwwwwww..','...wwwww..','....www...','....ww.w..','....w.....','..........'],
    play:  ['..........','...w......','...ww.....','...www....','...wwww...','...wwwww..','...wwww...','...www....','...ww.....','...w......'],
    music: ['..........','..kkkkkk..','.kk....kk.','........k.','..kkkkk...','.kk...kk..','..........','..kkkk....','..k..kk...','..........'],
    chat:  ['..........','.wwwwwwww.','.w......w.','.w.k.k.kw.','.w......w.','.wwwwwwww.','..ww......','..w.......','..........','..........'],
    code:  ['..........','...w..w...','..w....w..','.w......w.','..w....w..','...w..w...','..........','...wwww...','..........','..........']
  };
  function numeric(value, fallback, min, max, name) {
    const v = value === undefined ? fallback : value;
    if (!Number.isFinite(v) || v < min || v > max) throw new Error('juggle: invalid ' + name);
    return v;
  }
  function makeTile(parent, descriptor, size, index) {
    const o = typeof descriptor === 'string' ? {kind:descriptor} : descriptor;
    if (!o || typeof o !== 'object') throw new Error('juggle: invalid icon');
    const kind = o.kind || DEFAULTS[index];
    if (!GLYPH[kind]) throw new Error('juggle: unknown icon kind ' + kind);
    if (o.src && (/^(?:[a-z]+:|\/\/)/i.test(o.src) || o.src.includes('..'))) throw new Error('juggle: src must be a local project asset');
    const e = document.createElement('div');
    e.className = 'crab-juggle-tile crab-juggle-tile-' + index;
    e.setAttribute('data-layout-allow-overflow', 'true');
    e.style.cssText = 'position:absolute;left:' + (-size/2) + 'px;top:' + (-size/2) + 'px;width:' + size + 'px;height:' + size + 'px;transform-origin:50% 50%;opacity:0;will-change:transform;overflow:visible';
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 16 16');
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='display:block;overflow:visible';
    function path(d, fill) {
      const p = document.createElementNS(NS,'path');
      p.setAttribute('d',d); p.setAttribute('fill',fill); svg.appendChild(p);
    }
    path('M2 0H14V1H15V2H16V14H15V15H14V16H2V15H1V14H0V2H1V1H2Z','#30313a');
    path('M2 1H14V2H15V14H14V15H2V14H1V2H2Z',o.color || COLOR[kind]);
    path('M3 2H13V3H3Z','#ffffff40');
    path('M3 13H13V14H3Z','#20212b28');
    if (!o.src) {
      const paths = {};
      GLYPH[kind].forEach((row,y)=>[...row].forEach((key,x)=>{
        if (key !== '.') paths[key]=(paths[key]||'')+'M'+(x+3)+' '+(y+3)+'h1v1h-1Z';
      }));
      Object.entries(paths).forEach(([key,d])=>path(d,key==='w'?'#fff9ed':'#253931'));
    }
    e.appendChild(svg);
    if (o.src) {
      const img=document.createElement('img');
      img.src=o.src; img.alt=o.kind || 'app';
      img.style.cssText='position:absolute;left:12.5%;top:12.5%;width:75%;height:75%;object-fit:contain;image-rendering:pixelated';
      e.appendChild(img);
    }
    parent.appendChild(e);
    return e;
  }

  Crab.action('juggle', (tl, c, t, opts) => {
    // Crab 1.0 dispatches fn(api,t,opts). Adapt without changing the shared rig.
    if (tl && tl.el && typeof c === 'number') {
      opts=t; t=c; c=tl; tl=c.tl;
    }
    opts=opts || {};
    const p=c.px, d=numeric(opts.dur,4.8,2.4,60,'dur'), scale=d/4.8;
    const height=numeric(opts.height,13*p,6*p,40*p,'height');
    const size=numeric(opts.size,4*p,2*p,5*p,'size');
    const spin=numeric(opts.spin,0,0,2,'spin');
    if (!Number.isInteger(spin)) throw new Error('juggle: spin must be a whole number');
    const dir=opts.direction || 'right';
    if (!['left','right'].includes(dir)) throw new Error('juggle: direction must be left or right');
    const finish=opts.finish || 'hold';
    if (!['hold','clear'].includes(finish)) throw new Error('juggle: finish must be hold or clear');
    const specs=opts.icons || DEFAULTS;
    if (!Array.isArray(specs) || specs.length !== 3) throw new Error('juggle: exactly three icons required');
    const at=s=>t+s*scale, len=s=>s*scale;
    const X=x=>(dir==='left'?20*p-x:x);
    const side=k=>((k%2===0) === (dir==='right')?'l':'r');
    const handX=s=>(s==='l'?2:18)*p;
    const layer=document.createElement('div');
    layer.className='crab-juggle-props';
    layer.setAttribute('data-layout-allow-overflow','true');
    layer.style.cssText='position:absolute;left:0;top:0;width:'+c.width+'px;height:'+c.height+'px;overflow:visible;pointer-events:none;z-index:8;opacity:0';
    c.parts.squash.appendChild(layer);
    const tiles=specs.map((o,i)=>makeTile(layer,o,size,i));
    const previous=c.juggleState;
    if (previous) tl.set(previous.layer,{opacity:0,immediateRender:false},t);
    c.juggleState={layer,tiles,end:t+d,finish};

    const set=(e,v,s)=>tl.set(e,{...v,immediateRender:at(s)===0},at(s));
    const to=(e,v,s,dt,ease='power1.inOut')=>tl.to(e,{...v,duration:len(dt),ease,immediateRender:false},at(s));
    const motion=(s,y,a,dt)=>to(c.parts.claws[s],{x:(s==='l'?1:-1)*p,y:y*p,rotation:0},a,dt);
    const stackGap=size/p+.25;
    tl.set(layer,{opacity:0},0);
    tiles.forEach((e,i)=>tl.set(e,{x:X((i===1?18:2)*p),y:(i===0?2-stackGap:2)*p,rotation:0,opacity:0},0));
    set(layer,{opacity:1},0);
    tiles.forEach(e=>set(e,{opacity:1},0));
    c.view(t,'front',0).hold(t,null,'l').hold(t,null,'r').hold(t,null,'head');
    c.pose(t,'stand',len(.16)).face(t,'normal');
    c.claw(at(.16),'l','raised',len(.22));
    c.claw(at(.16),'r','raised',len(.22));
    motion('l',-3,.38,.15); motion('r',-3,.38,.15);
    tiles.forEach((e,i)=>{
      const offset=i===0?stackGap:0;
      to(e,{y:(-2-offset)*p},.16,.22,'power2.inOut');
      to(e,{y:(-1-offset)*p},.38,.15);
    });
    c.squash(at(.16),.89,len(.18));
    c.squash(at(.34),1.035,len(.22));
    c.squash(at(.56),1,len(.12));
    c.face(at(.42),'blink').face(at(.54),'normal');
    // Focus upward without translating the actor or its planted feet.
    to(c.parts.eyes,{y:-.35*p},.54,.12);
    // Lower spare tile follows the left stack's first wind-up and release.
    to(tiles[2],{y:-.1*p},.54,.11);
    to(tiles[2],{y:-2*p},.65,.05);
    to(tiles[2],{y:-1*p},.70,.12);

    const beat=.30, flight=.78, releases=Array.from({length:9},(_,k)=>.70+k*beat);
    releases.forEach((release,k)=>{
      const s=side(k), tile=tiles[k%3], x0=handX(s);
      const head=k===8, x1=head?10*p:handX(s==='l'?'r':'l');
      const y0=(k===0?-2-stackGap:-2)*p;
      const y1=head?-size/2:-2*p;
      const prep=k<3?release-.16:release-.22;
      if (k<3) {
        motion(s,-2.1,prep,.11);
        motion(s,-4,release-.05,.05);
        to(tile,{y:(k===0?-.1-stackGap:-.1)*p},prep,.11);
        to(tile,{y:y0},release-.05,.05);
      } else {
        const caught=release-.12;
        motion(s,-4,caught-.10,.10);
        motion(s,-2.1,caught,.08);
        motion(s,-4,release-.04,.04);
      }
      motion(s,-3,release,.12);
      // Ballistic curve baked into visible DOM tweens; no onUpdate or MotionPath dependency.
      const n=30, lift=height*(head?1.28:(k%2===0?1.54:.54));
      for (let j=0;j<n;j++) {
        const state=u=>({
          x:x0+(x1-x0)*u,
          y:y0+(y1-y0)*u-4*lift*u*(1-u),
          rotation:(s==='l'?1:-1)*360*spin*u
        });
        tl.fromTo(tile,state(j/n),{
          ...state((j+1)/n),duration:len(flight/n),ease:'none',immediateRender:false
        },at(release+flight*j/n));
      }
      const catchAt=release+flight;
      // Complete turns keep all app glyphs upright on the catch.
      set(tile,{rotation:0},catchAt);
      if (k<6) {
        const next=releases[k+3];
        to(tile,{y:-.1*p},catchAt,next-.04-catchAt);
        to(tile,{y:-2*p},next-.04,.04);
      } else if (!head) {
        const receiver=s==='l'?'r':'l';
        motion(receiver,-4,catchAt-.10,.10);
        motion(receiver,-2.1,catchAt,.10);
        motion(receiver,-3,catchAt+.10,.14);
        to(tile,{y:-.1*p},catchAt,.10);
        to(tile,{y:-1*p},catchAt+.10,.14);
      }
      c.squash(at(release),.973,len(.07));
      c.squash(at(release+.07),1,len(.13));
    });
    c.face(at(1.18),'happy').face(at(1.43),'normal');
    c.face(at(3.55),'surprise');
    const headCatch=releases[8]+flight;
    c.squash(at(headCatch),.84,len(.10));
    c.squash(at(headCatch+.10),1.055,len(.14));
    c.squash(at(headCatch+.24),1,len(.24));
    c.face(at(headCatch+.12),'blink').face(at(headCatch+.31),'happy');
    to(c.parts.eyes,{x:0,y:0},headCatch+.24,.20);
    // The app really rests on the shell; a little rocking dies before the end.
    to(tiles[2],{rotation:9},headCatch,.09);
    to(tiles[2],{rotation:-5},headCatch+.09,.12);
    to(tiles[2],{rotation:0},headCatch+.21,.20);
    if (finish==='clear') {
      // Lower all three tiles before fading; finish in the rig's neutral stand.
      to(tiles[0],{y:4*p},4.38,.20);
      to(tiles[1],{y:4*p},4.38,.20);
      to(tiles[2],{y:4*p},4.38,.20);
      to(layer,{opacity:0},4.58,.18,'power1.out');
      c.claw(at(4.38),'l','down',len(.25));
      c.claw(at(4.38),'r','down',len(.25));
      c.face(at(4.70),'normal');
    }
    return t+d;
  });
})(window);
/**
 * lift-weights — two-claw clean & press, then an increasingly absurd overhead load.
 * Load after gsap.min.js and crab.js. No other assets / styles required.
 *
 * c.do(t, 'lift-weights', {
 *   dur: 5.4, growth: 2, intensity: 1, plateColor: '#48615b',
 *   barColor: '#aebdb5', sweat: true, reset: false, text: ''
 * });
 *
 * dur >= 3 seconds; growth is 0..3 added PAIRS; intensity is .5..1.5.
 * Default finish: planted stance with all plates held overhead.
 * reset:true spends the last 20% lowering the bar to the floor and releases it.
 * Owns front view, body, both claws/anchors, all legs, and custom arm/prop nodes.
 * Start from an upright, unrotated actor; do not overlap another action on these parts.
 * Does not move c.el. World motion / direction remains the caller's responsibility.
 * Callback returns t+dur. Crab 1.0 c.do() returns c, ignoring callback return values.
 *
 * This rig's callback is (c,t,opts), whereas the library brief specifies
 * (tl,c,t,opts). The adapter below accepts BOTH without changing crab.js.
 * All geometry is created at authoring time; every change is a tween on the given tl.
 */
(function () {
  'use strict';
  Crab.action('lift-weights', (tl, c, t, opts) => {
    if (tl && tl.parts) {
      opts = t || {};
      t = c;
      c = tl;
      tl = c.tl;
    }
    opts = opts || {};
    const dur = opts.dur ?? 5.4;
    const growth = opts.growth ?? 2;
    const intensity = opts.intensity ?? 1;
    if (!Number.isFinite(dur) || dur < 3) throw new Error('lift-weights: dur must be >= 3');
    if (!Number.isInteger(growth) || growth < 0 || growth > 3) throw new Error('lift-weights: growth must be 0..3');
    if (!Number.isFinite(intensity) || intensity < .5 || intensity > 1.5) throw new Error('lift-weights: intensity must be .5..1.5');
    const p = c.px;
    const plateColor = Crab.names.colors[opts.plateColor] || opts.plateColor || '#48615b';
    const steel = opts.barColor || '#aebdb5';
    const ink = '#263b36';
    const at = s => t + s * dur;
    const set = (target, values, time) => tl.set(target, {...values, immediateRender: time === 0}, time);
    const hidden = target => set(target, {opacity: 0}, 0);
    const node = (parent, name, x, y, w, h) => {
      const e = document.createElement('div');
      e.className = 'crab-lw-' + name;
      e.style.cssText = 'position:absolute;left:' + x*p + 'px;top:' + y*p + 'px;width:' + w*p + 'px;height:' + h*p + 'px;overflow:visible;pointer-events:none;';
      e.setAttribute('data-layout-allow-overflow', 'true');
      parent.appendChild(e);
      return e;
    };
    const rect = (parent, name, x, y, w, h, color) => {
      const e = node(parent, name, x, y, w, h);
      e.style.backgroundColor = color;
      return e;
    };
    // Multiple calls on one actor remain seekable: retire the previous prop at
    // this action's start, never while constructing a future action.
    c.el.querySelectorAll('.crab-lw-instance').forEach(e => set(e, {opacity: 0}, t));
    const stage = node(c.parts.squash, 'instance', 0, 0, 20, 16);
    stage.style.zIndex = 2;
    hidden(stage);
    set(stage, {opacity: 1}, t);
    const bar = node(stage, 'bar', 0, 0, 20, 1);
    bar.style.zIndex = 4;
    bar.style.transformOrigin = '50% 50%';
    rect(bar, 'shaft-edge', -6, -.5, 32, 1, ink);
    rect(bar, 'shaft', -6, -.25, 32, .5, steel);
    rect(bar, 'shaft-light', -5.5, -.25, 31, .125, '#edf1d8');
    [0,18].forEach(x => {
      rect(bar, 'grip-band', x, -.5, 2, 1, ink);
      rect(bar, 'grip-light', x+.25, -.25, 1.5, .5, steel);
    });
    function plate(x, width, height, name) {
      const e = node(bar, name, x, -height/2, width, height);
      // Chamfered rectangular pixel plates, with a bright face and dark rim.
      rect(e, 'plate-core', 0, .5, width, height-1, ink);
      rect(e, 'plate-cap', .5, 0, Math.max(.5,width-1), height, ink);
      rect(e, 'plate-face', .5, 1, Math.max(.5,width-1), height-2, plateColor);
      rect(e, 'plate-highlight', .5, 1, .5, height-2, '#bbcfb5');
      rect(e, 'plate-hub', 0, height/2-.5, width, 1, steel);
      rect(e, 'plate-hub-dark', .5, height/2-.25, Math.max(.5,width-1), .5, ink);
      return e;
    }
    plate(-4.5, 2.5, 7, 'base-plate-l');
    plate(22, 2.5, 7, 'base-plate-r');
    const extras = [];
    for (let j=0; j<growth; j++) {
      const pair = [
        plate(-6.25-j*1.75, 1.5, 8+j, 'extra-plate-l-'+j),
        plate(24.75+j*1.75, 1.5, 8+j, 'extra-plate-r-'+j)
      ];
      pair.forEach(hidden);
      extras.push(pair);
    }
    // Telescoping pixel arms bridge the actual claw motion joints to the body.
    // Signed scaleY grows UP or DOWN from the shoulder; it cannot detach during
    // the clean when the hands cross the shoulders.
    const arms = [0,18].map(x => {
      const shoulder = rect(stage, 'shoulder', x+.25, 0, 2.5, 1.5, 'currentColor');
      if (x===18) shoulder.style.left = 17.25*p+'px';
      const tube = rect(stage, 'arm', x+.5, 0, 1, 1, 'currentColor');
      tube.style.transformOrigin = '50% 0%';
      hidden(shoulder); hidden(tube);
      return {shoulder, tube};
    });
    c.view(t, 'front', 0);
    c.pose(t, 'stand', 0);
    c.hold(t, null, 'l').hold(t, null, 'r');
    c.face(t, 'normal');
    set(c.parts.body, {transformOrigin:'50% 100%'}, t);
    c.parts.legs.forEach(e => set(e, {transformOrigin:'50% 100%'}, t));
    set([c.anchors.l,c.anchors.r], {x:0,y:-p}, t);
    set([c.parts.claws.l,c.parts.claws.r], {transformOrigin:p+'px '+p+'px'}, t);
    set(c.parts.clawArms.l, {opacity:0}, t);
    set(c.parts.clawArms.r, {opacity:0}, t);
    function grip(time, state) {
      ['l','r'].forEach(side => {
        Object.entries(c.parts.clawSprites[side]).forEach(([name,e]) => set(e,{opacity:name===state?1:0},time));
      });
    }
    grip(t, 'down');
    grip(at(.065), 'open');
    grip(at(.145), 'grip');
    set(arms.flatMap(a=>[a.tube,a.shoulder]), {opacity:1}, at(.065));
    const keys = [
      {s:0, b:0, sy:1, r:12.5, h:5},
      {s:.06, b:.15, sy:.98, r:12.5, h:6},
      {s:.145, b:2.15, sy:.9, r:12.5, angle:180},
      {s:.185, b:2.45, sy:.87, r:12.5, angle:180},
      {s:.225, b:2.55, sy:.87, r:12.3, angle:180},
      {s:.25, b:2.35, sy:.88, r:12.5, angle:180},
      {s:.335, b:1.45, sy:.93, r:8.4, angle:180, ease:'power2.inOut'},
      {s:.36, b:1.5, sy:.92, r:8.5, angle:180},
      {s:.385, b:1.4, sy:.93, r:8.3, angle:180},
      {s:.435, b:.1, sy:1.025, r:6, ease:'power3.in'},
      {s:.475, b:1.5, sy:.9, r:6.4, ease:'power2.out'},
      {s:.525, b:-.2, sy:1.025, r:-4.7, ease:'power3.out'},
      {s:.555, b:.7, sy:.95, r:-3.1, ease:'power2.in'},
      {s:.595, b:0, sy:1, r:-4, ease:'power2.out'}
    ];
    extras.forEach((pair,j) => {
      const s=.62+j*.095;
      keys.push({s,b:0,sy:1,r:-4});
      keys.push({s:s+.027,b:1.25*intensity,sy:.94,r:-4+1.6*intensity,ease:'power2.in'});
      keys.push({s:s+.068,b:0,sy:1.015,r:-4.35,ease:'power2.out'});
      keys.push({s:s+.092,b:0,sy:1,r:-4});
      pair.forEach((e,i) => {
        tl.fromTo(e,{x:(i===0?-1:1)*2.75*p,opacity:0},
          {x:0,opacity:1,duration:dur*.027,ease:'power3.in',immediateRender:false},at(s-.027));
      });
      c.face(at(s), 'surprise');
      c.face(at(s+.03), 'angry');
    });
    const holdStart=Math.max(.615, .62+(growth-1)*.095+.092);
    const holdEnd=opts.reset ? .8 : .965;
    // A finite, baked tremor. Hands, shoulder tubes and bar share each key,
    // while the feet never translate. No callbacks / timers / extra timeline.
    if (holdEnd > holdStart) {
      const count=Math.max(2, Math.floor((holdEnd-holdStart)/.025));
      for(let j=1;j<=count;j++) {
        const s=holdStart+(holdEnd-holdStart)*j/count;
        const amp=.13*intensity*(1-j/count*.72);
        keys.push({s,b:j%2?.08:0,sy:1,r:-4+(j%2?amp:-amp),ease:'none'});
      }
    }
    if (opts.reset) {
      // Escalation still completes before recovery for growth=3.
      const lowerStart=Math.max(.82,holdStart+.015);
      keys.push({s:lowerStart,b:0,sy:1,r:-4});
      keys.push({s:.93,b:1.8,sy:.91,r:8,angle:180,ease:'power2.inOut'});
      keys.push({s:.97,b:2.1,sy:.9,r:12.5-(growth?(.5+(growth-1)*.5):0),angle:180,ease:'power2.out'});
      keys.push({s:1,b:0,sy:1,r:12.5-(growth?(.5+(growth-1)*.5):0),h:5});
      grip(at(.975),'down');
      set(arms.flatMap(a=>[a.tube,a.shoulder]),{opacity:0},at(.99));
      c.face(at(.98),'happy');
    } else {
      keys.push({s:1,b:0,sy:1,r:-4});
      c.face(at(Math.max(.86,holdStart+.035)), 'happy');
    }
    c.face(at(.18),'closed');
    c.face(at(.29),'angry');
    c.face(at(.455),'surprise');
    c.face(at(.505),'closed');
    c.face(at(.595),'happy');
    keys.sort((a,b)=>a.s-b.s);
    function geometry(k) {
      const h=k.h ?? k.r;
      const shoulder=k.b+12-8*k.sy;
      return {
        body:{x:0,y:k.b*p,scaleX:1+(1-k.sy)*.22,scaleY:k.sy,rotation:0},
        leg:{x:0,y:0,rotation:0,scaleX:1,scaleY:1-k.b/4},
        clawL:{x:0,y:(h-5)*p,rotation:k.angle||0},
        clawR:{x:0,y:(h-5)*p,rotation:-(k.angle||0)},
        bar:{x:0,y:k.r*p,rotation:0},
        tube:{y:shoulder*p,scaleY:h-shoulder},
        shoulder:{y:(shoulder-.5)*p}
      };
    }
    const first=geometry(keys[0]);
    set(c.parts.body,first.body,t);
    set(c.parts.legs,first.leg,t);
    set(c.parts.claws.l,first.clawL,t);
    set(c.parts.claws.r,first.clawR,t);
    set(bar,first.bar,t);
    arms.forEach(a=>{set(a.tube,first.tube,t);set(a.shoulder,first.shoulder,t);});
    for(let j=1;j<keys.length;j++) {
      const a=keys[j-1], b=keys[j], from=geometry(a), to=geometry(b);
      const length=(b.s-a.s)*dur;
      if(length<.000001) continue;
      const tween=(target,key)=>tl.fromTo(target,from[key],{...to[key],duration:length,ease:b.ease||'power1.inOut',immediateRender:false},at(a.s));
      tween(c.parts.body,'body'); tween(c.parts.legs,'leg');
      tween(c.parts.claws.l,'clawL'); tween(c.parts.claws.r,'clawR'); tween(bar,'bar');
      arms.forEach(a=>{tween(a.tube,'tube');tween(a.shoulder,'shoulder');});
    }
    if (opts.sweat!==false) {
      const sweat=node(c.parts.body,'sweat',17.25,1.2,1,1.5);
      rect(sweat,'sweat-top',.25,0,.5,.5,'#5a91a1');
      rect(sweat,'sweat-bottom',0,.5,1,1,'#5a91a1');
      hidden(sweat);
      [.3,.54,.68,.78].forEach(s=>{
        tl.fromTo(sweat,{y:0,opacity:1},{y:2.5*p,opacity:0,duration:.075*dur,ease:'power1.in',immediateRender:false},at(s));
      });
    }
    if (opts.text) {
      c.say(at(.84),String(opts.text),dur*.16);
      const speech=c.el.querySelectorAll('.crab-speech');
      speech[speech.length-1].style.top=-13*p+'px';
    }
    if (opts.reset) set([c.anchors.l,c.anchors.r],{x:0,y:0},at(1));
    set(c.parts.body,{y:0,scaleX:1,scaleY:1,transformOrigin:'50% 50%'},at(1));
    set(c.parts.claws.l,{transformOrigin:'100% 35%'},at(1));
    set(c.parts.claws.r,{transformOrigin:'0% 35%'},at(1));
    set(c.parts.legs,{x:0,y:0,rotation:0,scaleX:1,scaleY:1,transformOrigin:'50% 0%'},at(1));
    return at(1);
  });
})();
/**
 * magnifier-search — sneak, inspect the floor/list, notice, spring, land, shuffle home.
 * Load AFTER crab.js. All DOM is created once at authoring time; every change is on tl.
 *
 * c.do(t, 'magnifier-search', {
 *   dur:4.8, direction:'r', distance:5*c.px, jump:6*c.px,
 *   surface:'floor', target:true, targetColor:'#d9a638', text:'!', keepProp:true
 * });
 * direction: r/right/l/left. Coordinates distance/jump are PARENT PIXELS.
 * dur >= 2.4 seconds. The actor returns to its original host position.
 * Owns pose, gait, squash, eyes, both claws, legs, view and the near hand prop.
 * Starts from a grounded neutral rig; do not overlap another action on these parts.
 * Leaves front/happy/stand, neutral transforms and a gripped upright magnifier
 * (keepProp:false removes it). The generated target is hidden at the end.
 *
 * Crab 1.0 invokes (c,t,opts); this callback also accepts (tl,c,t,opts).
 * Returns t + dur. Crab 1.0 c.do() itself remains chainable and returns c.
 */
(function(global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function pixel(parent, rows, unit, colors, cls) {
    const e = document.createElement('div');
    const w = Math.max(...rows.map(r => r.length)), h = rows.length;
    e.className = cls;
    e.style.cssText = 'position:absolute;left:0;top:0;width:'+w*unit+'px;height:'+h*unit+'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow','true');
    const svg = document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+h);
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.display = 'block';
    const paths = {};
    rows.forEach((row,y) => [...row].forEach((k,x) => {
      if (k === '.') return;
      paths[k] = (paths[k] || '')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.entries(paths).forEach(([k,d]) => {
      const path = document.createElementNS(NS,'path');
      path.setAttribute('d',d); path.setAttribute('fill',colors[k]);
      svg.appendChild(path);
    });
    e.appendChild(svg); parent.appendChild(e); return e;
  }
  function magnifierSearch(tl, c, t, opts) {
    if (tl && tl.el && tl.tl) { opts = t; t = c; c = tl; tl = c.tl; }
    const o = opts || {}, p = c.px, d = o.dur ?? 4.8;
    const direction = o.direction ?? 'r';
    if (!['r','right','l','left'].includes(direction)) throw new Error('magnifier-search: direction is r or l');
    const sign = direction === 'r' || direction === 'right' ? 1 : -1;
    const hand = sign > 0 ? 'r' : 'l', other = sign > 0 ? 'l' : 'r';
    const distance = o.distance ?? 5*p, jump = o.jump ?? 6*p;
    const surface = o.surface ?? 'floor';
    if (!Number.isFinite(t) || t < 0 || !Number.isFinite(d) || d < 2.4)
      throw new Error('magnifier-search: t >= 0 and dur >= 2.4 required');
    if (!Number.isFinite(distance) || distance < 0 || distance > 6*p || !Number.isFinite(jump) || jump < 0)
      throw new Error('magnifier-search: distance must be 0..6*px; jump must be non-negative');
    if (!['floor','list'].includes(surface)) throw new Error('magnifier-search: surface is floor or list');
    const at = q => t + q*d, len = q => q*d;
    const set = (e, v, q) => tl.set(e, {...v, immediateRender:false}, at(q));
    const to = (e, v, q, span, ease='power2.inOut') =>
      tl.to(e, {...v, duration:len(span), ease, immediateRender:false}, at(q));
    const gait = c.parts.gait, rig = c.rig, claw = c.parts.claws[hand];
    const eyes = c.parts.eyes, legs = c.parts.legs;
    const targetX = (sign > 0 ? 21.3*p : -1.3*p) + sign*distance;

    // A world-fixed target: host does not move, only the temporary gait wrapper does.
    const target = document.createElement('div');
    target.className = 'crab-search-target';
    target.style.cssText = 'position:absolute;left:'+targetX+'px;top:'+c.height+'px;width:1px;height:1px;z-index:0;opacity:0;overflow:visible;';
    target.setAttribute('data-layout-allow-overflow','true');
    c.el.appendChild(target);
    let key, check;
    if (surface === 'list') {
      const slip = document.createElement('div');
      slip.style.cssText = 'position:absolute;left:'+(-5*p)+'px;top:'+(-2.3*p)+'px;width:'+10*p+'px;height:'+2.4*p+'px;background:#fffdf5;border:'+p/6+'px solid #c8c4b6;box-shadow:0 '+p/5+'px 0 #dcd7cb;';
      target.appendChild(slip);
      for (let i=0;i<3;i++) {
        const row = document.createElement('div');
        row.style.cssText = 'position:absolute;left:'+p*.8+'px;top:'+(p*.35+i*p*.57)+'px;width:'+(i===2?4.5:6.6)*p+'px;height:'+p*.16+'px;background:#aaa89d;';
        slip.appendChild(row);
      }
      check = pixel(target,['....g','...gg','g.gg.','ggg..','.g...'],p*.42,{g:'#38745c'},'crab-search-check');
      check.style.left = -p+'px'; check.style.top = -2.1*p+'px'; check.style.opacity = '0';
    } else {
      key = pixel(target,global.Crab.drawings.props.key.rows,p*.40,
        {g:o.targetColor ?? '#d9a638'},'crab-search-key');
      key.style.left = -1.2*p+'px'; key.style.top = -3*p+'px';
    }
    const gleam = pixel(target,['..g..','..g..','ggggg','..g..','..g..'],p*.40,
      {g:'#9b7020'},'crab-search-gleam');
    gleam.style.left = -.9*p+'px'; gleam.style.top = -4.2*p+'px'; gleam.style.opacity='0';

    const text = String(o.text ?? '!').slice(0,8);
    let notice;
    if (text === '!') {
      notice = pixel(c.anchors.head,['kkk','kkk','kkk','kkk','kkk','...','kkk','kkk'],p*.7,
        {k:'#25242d'},'crab-search-notice');
      notice.style.left = -1.05*p+'px'; notice.style.top = -8.4*p+'px';
    } else {
      notice = document.createElement('div');
      notice.className = 'crab-search-notice';
      notice.textContent = text;
      notice.style.cssText = 'position:absolute;left:'+(-5*p)+'px;top:'+(-6*p)+'px;width:'+10*p+'px;height:'+3*p+'px;text-align:center;font:bold '+2.1*p+'px monospace;color:#25242d;white-space:nowrap;';
      c.anchors.head.appendChild(notice);
    }
    notice.style.opacity='0'; notice.style.transformOrigin='50% 100%';
    // Time-zero gates also make delayed/repeated invocations safe under reverse seek.
    tl.set([target,notice,gleam],{opacity:0,immediateRender:true},0);
    if (check) tl.set(check,{opacity:0,immediateRender:true},0);
    if (key) tl.set(key,{rotation:90,transformOrigin:'50% 50%',immediateRender:true},0);
    set(target,{opacity:o.target === false ? 0 : 1},0);

    c.view(t,sign > 0 ? '34-r' : '34-l',len(.08));
    c.face(t,'normal');
    c.claw(t,hand,'grip',len(.06)); c.claw(t,other,'down',len(.06));
    c.legs(t,'stand',len(.04));
    set(gait,{x:0,y:0},0); set(rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);
    c.squash(t,1,0);
    c.hold(t,'magnifier',hand);
    const lens = c.parts.props[hand].magnifier;
    const glass = [...lens.querySelectorAll('path')].find(e => e.getAttribute('fill') === '#eaf5ff');
    const rigDepth = c.parts.rotation.style.zIndex || 'auto';
    set(c.parts.rotation,{zIndex:2},0);
    if(glass) {
      set(glass,{opacity:1},0);
      to(glass,{opacity:.30},.07,.07);
      to(glass,{opacity:1},.61,.09);
    }
    set(lens,{rotation:0,scale:1},0);
    set(eyes,{x:0,y:0},0);
    to(lens,{scale:.82},.03,.07);
    to(rig,{scaleX:1.035,scaleY:.84},.03,.07);
    to(eyes,{x:sign*.35*p,y:1.1*p},.04,.07);
    set(c.parts.clawArms[hand],{opacity:1,x:sign > 0 ? 0 : -3*p},.07);
    to(claw,{x:sign*5.5*p,y:1.5*p,rotation:sign*180},.07,.06);
    to(lens,{rotation:sign*-10},.07,.07);

    // Planted feet counter the exact world displacement. Swing pairs lift and place.
    // Four half-steps, two pauses: movement exists only while at least two feet step.
    function walk(q, span, startX, endX) {
      c.legs(at(q),'step',0);
      const dx = (endX-startX)/4, dt=span/4;
      for (let i=0;i<4;i++) {
        const a=q+i*dt;
        const planted=legs.filter((_,j)=>j%2===i%2);
        const swinging=legs.filter((_,j)=>j%2!==i%2);
        if(i===0) {
          set(planted,{x:dx/2,y:0,rotation:0},a);
          set(swinging,{x:-dx/2,y:0,rotation:0},a);
        }
        to(gait,{x:startX+dx*(i+1)},a,dt,'none');
        to(planted,{x:-dx/2,y:0,rotation:0},a,dt,'none');
        to(swinging,{x:0,y:-.8*p,rotation:-Math.sign(dx)*9},a,dt/2,'power2.out');
        to(swinging,{x:dx/2,y:0,rotation:0},a+dt/2,dt/2,'power2.in');
      }
    }
    // Two creep bursts. Each contains a complete pair exchange.
    walk(.14,.12,0,sign*distance*.5);
    c.legs(at(.26),'stand',len(.025));
    to(lens,{rotation:sign*4},.15,.10,'sine.inOut');
    to(lens,{rotation:sign*-22},.27,.07,'sine.inOut');
    walk(.34,.12,sign*distance*.5,sign*distance);
    c.legs(at(.46),'stand',len(.025));
    to(lens,{rotation:sign*-6},.35,.11,'sine.inOut');
    c.face(at(.475),'blink');
    c.face(at(.505),'surprise');
    to(eyes,{x:0,y:0},.49,.03);
    set(gleam,{opacity:o.target === false ? 0 : 1,scale:.45},.50);
    to(gleam,{scale:1.15},.50,.055,'back.out(2)');
    to(gleam,{scale:1},.555,.04);
    if(check) set(check,{opacity:o.target === false ? 0 : 1},.505);
    set(notice,{opacity:text ? 1 : 0,scale:.35,y:.6*p},.515);
    to(notice,{scale:1.12,y:0},.515,.045,'back.out(2)');
    to(notice,{scale:1},.56,.035);
    c.claw(at(.53),other,'open',len(.05));

    // Anticipation, ballistic rise/fall, a heavy landing and one bounded recovery.
    c.squash(at(.555),.80,len(.045));
    to(rig,{scaleX:1.06,scaleY:.86},.555,.045);
    c.legs(at(.56),'crouch',len(.04));
    c.legs(at(.61),'air',len(.045));
    c.claw(at(.61),hand,'raised',len(.08));
    c.claw(at(.61),other,'raised',len(.06));
    to(lens,{rotation:0},.61,.09,'power3.out');
    c.squash(at(.61),1.10,len(.035));
    to(rig,{scaleX:.96,scaleY:1.04},.61,.055);
    to(gait,{y:-jump},.61,.09,'power2.out');
    to(gait,{y:0},.70,.07,'power2.in');
    c.face(at(.70),'happy');
    c.legs(at(.77),'crouch',len(.025));
    c.squash(at(.77),.72,len(.03));
    to(rig,{scaleX:1.05,scaleY:.93},.77,.03);
    c.squash(at(.80),1,len(.07));
    to(rig,{scaleX:1,scaleY:1,y:0,rotation:0},.80,.055);
    to(lens,{scale:1},.80,.07);
    c.claw(at(.80),hand,'grip',len(.055));
    c.claw(at(.80),other,'down',len(.055));
    c.view(at(.80),'front',len(.055));
    to(notice,{opacity:0,scale:.9},.83,.04);
    to(gleam,{opacity:0},.83,.04);
    walk(.86,.12,sign*distance,0);
    to(target,{opacity:0},.90,.08);
    c.legs(at(.98),'stand',len(.02));
    set(gait,{x:0,y:0},1);
    set(rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},1);
    set(eyes,{x:0,y:0},1);
    set(lens,{rotation:0,scale:1},1);
    set(target,{opacity:0},1);
    set(notice,{opacity:0},1);
    set(c.parts.rotation,{zIndex:rigDepth},1);
    if(o.keepProp === false) {
      c.claw(at(.98),hand,'down',len(.02));
      c.hold(at(1),null,hand);
    }
    return at(1);
  }
  global.Crab.action('magnifier-search',magnifierSearch);
  global.Crab.magnifierSearch=magnifierSearch;
})(window);
/**
 * meditate — a calm floating crab with orbiting pixel task cards.
 * Load gsap.min.js -> crab.js -> crab-actions/meditate.js.
 *
 * c.do(t, 'meditate', {
 *   dur: 5, dir: 'cw', lift: 7*c.px, bob: .45*c.px,
 *   radius: 15.25*c.px, tasks: 3, taskColor: null, nudge: true, shadow: true
 * });
 * tasks: integer 0..5, false, or an array of up to five short labels.
 * dir: 'cw' / 'ccw' (also 1 / -1). Distances are parent pixels.
 * taskColor: one CSS color / Crab palette name; default is three muted colors.
 * Default end: same world position, front view, standing, happy, empty hands.
 * Owns pose, legs, claws, face, rotation, squash and gait during [t,t+dur].
 * Call sequentially; do not overlap another action / moveTo on these channels.
 *
 * Crab 1.0 invokes action callbacks as (c,t,opts), not (tl,c,t,opts).
 * The adapter below accepts BOTH contracts without modifying crab.js.
 * The builder returns tEnd. Crab 1.0 c.do still returns c (chainable).
 * If tEnd is needed directly: Crab.meditate(c.tl,c,t,opts).
 *
 * Orbit mechanism adapted from registry locked-nucleus-orbit:
 * parent rotation + opposite child rotation. Ellipse compensation preserves
 * square pixels. Everything is prebuilt; only tl tweens/sets during playback.
 */
(function (global) {
  'use strict';
  if (!global.Crab) throw new Error('meditate: load crab.js first');
  const NS = 'http://www.w3.org/2000/svg';
  const tones = ['#8aa7c2', '#b296c4', '#84ab94', '#c5ad78', '#c28e87'];
  function number(value, fallback, min, max) {
    const n = value == null ? fallback : Number(value);
    if (!Number.isFinite(n)) throw new Error('meditate: numeric option must be finite');
    return Math.max(min, Math.min(max, n));
  }
  function div(parent, cls, w = 0, h = 0) {
    const e = document.createElement('div');
    e.className = cls;
    e.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h +
      'px;overflow:visible;pointer-events:none;transform-origin:0 0;';
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function svgElement(parent, tag, attrs) {
    const e = document.createElementNS(NS, tag);
    Object.keys(attrs).forEach(key => e.setAttribute(key, attrs[key]));
    parent.appendChild(e);
    return e;
  }
  function taskNote(parent, px, color, label, index) {
    const w = 6.5 * px, h = 4.875 * px;
    const e = div(parent, 'crab-meditate-note', w, h);
    e.style.left = -w / 2 + 'px';
    e.style.top = -h / 2 + 'px';
    e.style.transformOrigin = '50% 50%';
    const s = svgElement(e, 'svg', {
      viewBox: '0 0 24 18', width: w, height: h,
      'shape-rendering': 'crispEdges', 'aria-hidden': 'true'
    });
    s.style.cssText = 'display:block;overflow:visible';
    svgElement(s, 'path', {d: 'M2 0h20v1h1v1h1v14h-1v1h-1v1H2v-1H1v-1H0V2h1V1h1Z', fill: '#52645b'});
    svgElement(s, 'path', {d: 'M2 1h20v1h1v14h-1v1H2v-1H1V2h1Z', fill: '#fffdf7'});
    svgElement(s, 'rect', {x: 2, y: 2, width: 20, height: 3, fill: color});
    for (let row = 0; row < 2; row++) {
      const y = 7 + row * 5;
      svgElement(s, 'path', {
        d: 'M3 ' + y + 'h3v3H3Z M4 ' + (y + 1) + 'v1h1v-1Z',
        fill: '#738378', 'fill-rule': 'evenodd'
      });
      svgElement(s, 'rect', {x: 8, y: y + 1, width: row ? 8 + index % 3 : 12, height: 1, fill: '#9ba89c'});
    }
    if (label) {
      const text = div(e, 'crab-meditate-label', w - px, px * .9);
      text.style.cssText += ';left:' + px / 2 + 'px;top:' + px * .48 +
        'px;font:700 ' + Math.max(9, px * .58) + 'px monospace;line-height:' + px * .9 +
        'px;color:#24232c;white-space:nowrap;overflow:hidden;text-align:center;';
      text.textContent = String(label).slice(0, 12);
    }
    return e;
  }

  function meditate(tl, c, t, opts) {
    // Compatibility with the shipped Crab 1.0 action invocation.
    if (tl && tl.parts && tl.tl) {
      opts = t || {};
      t = c;
      c = tl;
      tl = c.tl;
    }
    opts = opts || {};
    if (!c || !c.parts || !tl || typeof tl.to !== 'function') {
      throw new Error('meditate: expected timeline and Crab rig');
    }
    if (!Number.isFinite(t) || t < 0) throw new Error('meditate: invalid start time');
    const p = c.px;
    const d = number(opts.dur, 5, 2.4, 30);
    const lift = number(opts.lift, 7 * p, 2 * p, 16 * p);
    const bob = number(opts.bob, .45 * p, 0, 1.2 * p);
    const radius = number(opts.radius, 15.25 * p, 11.5 * p, 22 * p);
    const dir = opts.dir === 'ccw' || opts.dir === -1 ? -1 : 1;
    const labels = Array.isArray(opts.tasks) ? opts.tasks.slice(0, 5) : [];
    const count = Array.isArray(opts.tasks) ? labels.length :
      opts.tasks === false ? 0 : Math.round(number(opts.tasks, 3, 0, 5));
    const nudge = opts.nudge !== false && count > 0;
    const at = u => t + u * d;
    const tween = (target, vars, u, len, ease = 'power2.inOut') =>
      tl.to(target, {...vars, duration: len * d, ease, immediateRender: false}, at(u));
    const set = (target, vars, u) => tl.set(target, {...vars, immediateRender: false}, at(u));
    const initial = (target, vars) => tl.set(target, {...vars, immediateRender: true}, 0);
    // Stock crouch adds 2*px of rig Y and puts the toes below their stand floor.
    // Correct this in the extension: pivot/scale plus rotated crouch toes remain
    // grounded at c.height. No modification of the shared rig is needed.
    const groundedCrouch = (u, len) => {
      tween(c.rig, {x: 0, y: .17 * p, rotation: 0, scaleX: 1.08, scaleY: .8}, u, len);
      c.legs(at(u), 'crouch', len * d);
      c.claw(at(u), 'l', 'down', len * d);
      c.claw(at(u), 'r', 'down', len * d);
    };
    const hover = target => {
      tween(target, {y: -lift}, .16, .18, 'power2.out');
      tween(target, {y: -lift - bob}, .34, .10, 'sine.inOut');
      tween(target, {y: -lift + bob}, .44, .14, 'sine.inOut');
      tween(target, {y: -lift}, .58, .11, 'sine.inOut');
      tween(target, {y: 0}, .74, .13, 'power2.in');
    };

    const fx = div(c.el, 'crab-meditate-fx', c.width, c.height);
    fx.setAttribute('data-layout-ignore', 'true');
    initial(fx, {opacity: 0});
    set(fx, {opacity: 1}, 0);
    set(fx, {opacity: 0}, 1);
    // A flat, stationary pixel shadow is independent of the hovering gait rig.
    if (opts.shadow !== false) {
      const shadow = div(fx, 'crab-meditate-shadow', 14 * p, 1.4 * p);
      shadow.style.left = 3 * p + 'px';
      shadow.style.top = (16 * p - .18 * p) + 'px';
      shadow.style.transformOrigin = '50% 50%';
      shadow.style.zIndex = '-1';
      const s = svgElement(shadow, 'svg', {viewBox: '0 0 28 4', width: '100%', height: '100%', 'shape-rendering': 'crispEdges'});
      svgElement(s, 'path', {d: 'M5 0h18v1h5v2h-5v1H5V3H0V1h5Z', fill: '#557566'});
      initial(shadow, {opacity: 0, scaleX: 1, scaleY: 1});
      tween(shadow, {opacity: .19}, 0, .04);
      tween(shadow, {scaleX: .63, scaleY: .72, opacity: .10}, .16, .18);
      tween(shadow, {scaleX: 1, scaleY: 1, opacity: .22}, .74, .13, 'power2.in');
      tween(shadow, {opacity: 0}, .96, .04);
    }
    // fx intentionally has no transform / stacking context. Individual orbital
    // stages can pass behind and in front of the real actor, never its eyes.
    set(c.parts.rotation, {zIndex: 4}, 0);

    const orbitIn = .22, orbitOut = .78, touch = .54;
    const travel = 248 * dir;
    const touchFrac = (touch - orbitIn) / (orbitOut - orbitIn);
    for (let i = 0; i < count; i++) {
      const ellipse = .56;
      const stage = div(fx, 'crab-meditate-orbit');
      stage.style.left = c.width / 2 + 'px';
      stage.style.top = 9.4 * p + 'px';
      const arm = div(stage, 'crab-meditate-arm');
      const anchor = div(arm, 'crab-meditate-anchor');
      const counter = div(anchor, 'crab-meditate-counter');
      const selectedColor = opts.taskColor ?
        (global.Crab.names.colors[opts.taskColor] || opts.taskColor) : tones[i];
      const note = taskNote(counter, p, selectedColor, labels[i], i);
      const a0 = -travel * touchFrac + 360 * i / Math.max(1, count);
      const a1 = a0 + travel;
      initial(stage, {scaleY: ellipse, opacity: 0, y: 0,
        zIndex: Math.sin(a0 * Math.PI / 180) >= 0 ? 6 : 1});
      initial(arm, {rotation: a0});
      initial(anchor, {x: radius, y: 0});
      initial(counter, {rotation: -a0, scaleY: 1 / ellipse});
      initial(note, {x: 0, y: 0, rotation: (i - 1) * 3, scale: .82});
      const enter = .24 + i * .014;
      tween(stage, {opacity: 1}, enter, .06, 'power2.out');
      tween(note, {scale: 1}, enter, .08, 'back.out(1.2)');
      hover(stage);
      tl.fromTo(arm, {rotation: a0},
        {rotation: a1, duration: (orbitOut - orbitIn) * d, ease: 'none', immediateRender: false}, at(orbitIn));
      tl.fromTo(counter, {rotation: -a0},
        {rotation: -a1, duration: (orbitOut - orbitIn) * d, ease: 'none', immediateRender: false}, at(orbitIn));
      // Prebaked half-plane crossings: no callbacks or render-time mutation.
      const low = Math.min(a0, a1), high = Math.max(a0, a1);
      for (let k = Math.ceil(low / 180); k * 180 < high; k++) {
        const boundary = k * 180;
        const f = (boundary - a0) / travel;
        if (f <= 0 || f >= 1) continue;
        const after = Math.sin((boundary + dir * .01) * Math.PI / 180) >= 0;
        set(stage, {zIndex: after ? 6 : 1}, orbitIn + f * (orbitOut - orbitIn));
      }
      if (i === 0 && nudge) {
        tween(note, {x: 1.8 * p, y: -.5 * p, rotation: 12 * dir}, touch, .045, 'power2.out');
        tween(note, {x: 0, y: 0, rotation: -3}, .585, .085, 'sine.inOut');
      }
      tween(stage, {opacity: 0}, .78 + i * .012, .075, 'power2.in');
    }

    // Anticipation: a small grounded exhale, then tuck into the meditation pose.
    c.view(at(0), 'front', .06 * d);
    c.hold(at(0), null, 'l').hold(at(0), null, 'r');
    c.face(at(0), 'tired');
    c.rotate(at(0), 0, .04 * d);
    groundedCrouch(0, .08);
    c.squash(at(0), .94, .08 * d);
    c.face(at(.085), 'closed');
    c.pose(at(.09), 'sit', .09 * d);
    c.squash(at(.08), 1.04, .08 * d);
    c.squash(at(.16), 1, .07 * d);
    // Tucked feet meet under the belly; each root still overlaps the shell.
    c.parts.legs.forEach((leg, i) => {
      const x = [2.5, 2.5, -2.5, -2.5][i] * p;
      tween(leg, {x, y: -.9 * p, rotation: [-8, -4, 4, 8][i]}, .18, .10);
    });
    ['l', 'r'].forEach(side => tween(c.parts.claws[side], {y: 1.8 * p}, .18, .10));
    hover(c.parts.gait);
    c.rotate(at(.34), -1.5 * dir, .10 * d);
    c.rotate(at(.44), 1.2 * dir, .14 * d);
    c.rotate(at(.58), 0, .11 * d);
    c.squash(at(.34), .982, .10 * d);
    c.squash(at(.44), 1.018, .14 * d);
    c.squash(at(.58), 1, .11 * d);
    if (nudge) {
      tween(c.parts.claws.r, {x: 2 * p, y: 1.2 * p, rotation: -12}, .505, .035, 'power2.inOut');
      tween(c.parts.claws.r, {x: p, y: 1.8 * p, rotation: 0}, .57, .08);
    }
    // Unfold in the air; feet reach the original ground before the recoil.
    c.pose(at(.79), 'stand', .08 * d);
    groundedCrouch(.87, .045);
    c.squash(at(.87), .92, .045 * d);
    c.face(at(.90), 'happy');
    c.pose(at(.915), 'stand', .085 * d);
    c.squash(at(.915), 1, .085 * d);
    set(c.parts.gait, {x: 0, y: 0}, 1);
    return t + d;
  }
  global.Crab.meditate = meditate;
  global.Crab.action('meditate', meditate);
})(window);
/**
 * PAINT — a complete canvas/easel + brush action for CRAB 1.0.
 * Load after gsap.min.js and crab.js. c.do(t, 'paint', opts).
 * opts: dur=5.2 (>=3), direction='right'|'left', x/y=start position,
 *       colors=['#5a91e5','#48b5a8','#df8062'], sunColor='#e9ba4c',
 *       canvasColor='#fff8e8', frameColor='#80513a', keepBrush=true.
 * x/y default to the rig's authored initial position. If another action moved
 * the actor before this action, pass the position at t explicitly.
 * Owns host movement, view, pose, claws, legs, squash and expression until tEnd.
 * Leaves a finished canvas and a happy standing actor facing it.
 * All DOM is built once. All changes, including paint pixels, live on c.tl.
 * CRAB 1.0 registers (c,t,opts), not (tl,c,t,opts); the inner author below
 * receives the requested four arguments. c.do itself returns the actor.
 */
(function (global) {
  'use strict';
  function paint(tl, c, t, opts) {
    const p = c.px, dur = opts.dur ?? 5.2;
    if (!Number.isFinite(dur) || dur < 3) throw new Error('paint: dur must be >= 3 seconds');
    const direction = opts.direction ?? 'right';
    if (!['right', 'left'].includes(direction)) throw new Error('paint: direction must be right or left');
    const dir = direction === 'right' ? 1 : -1, hand = dir > 0 ? 'r' : 'l', free = dir > 0 ? 'l' : 'r';
    const x = opts.x ?? Number(gsap.getProperty(c.el, 'x'));
    const y = opts.y ?? Number(gsap.getProperty(c.el, 'y'));
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error('paint: finite x/y required');
    const colors = opts.colors ?? ['#5a91e5', '#48b5a8', '#df8062'];
    if (!Array.isArray(colors) || colors.length !== 3) throw new Error('paint: colors needs three CSS colors');
    const sunColor = opts.sunColor ?? '#e9ba4c';
    const scale = dur / 5.2, at = u => t + u * scale;
    const set = (target, vars, u) => tl.set(target, {...vars, immediateRender: false}, at(u));
    const to = (target, vars, u, d, ease='power2.inOut') => tl.to(target, {...vars, duration:d*scale, ease, immediateRender:false}, at(u));
    const view = dir > 0 ? '34-r' : '34-l';
    const canvasX = dir > 0 ? x + 22*p : x - 24*p;
    const canvasY = y - 9*p, canvasW = 22*p, canvasH = 25*p;
    const parent = c.el.parentElement, stageZ=(Number(c.el.style.zIndex)||5)-1;
    const stage = document.createElement('div');
    stage.className = 'crab-paint-stage';
    stage.setAttribute('data-layout-allow-overflow', 'true');
    stage.style.cssText = 'position:absolute;left:'+canvasX+'px;top:'+canvasY+'px;width:'+canvasW+'px;height:'+canvasH+'px;pointer-events:none;z-index:'+stageZ+';opacity:0;';
    parent.appendChild(stage);
    const rect = (parent, cls, rx, ry, w, h, color) => {
      const e = document.createElement('div');
      e.className = cls;
      e.style.cssText = 'position:absolute;left:'+rx+'px;top:'+ry+'px;width:'+w+'px;height:'+h+'px;background:'+color+';';
      parent.appendChild(e); return e;
    };
    // The wooden legs are stepped rectangles, never filtered/rotated pixels.
    const wood = opts.frameColor ?? '#80513a', paper = opts.canvasColor ?? '#fff8e8';
    rect(stage,'paint-easel-shadow',1*p,24.6*p,20*p,.4*p,'#40302b20');
    [4,16].forEach((lx,i) => {
      for(let row=0; row<6; row++) {
        rect(stage,'paint-easel-leg', (lx+(i?1:-1)*Math.floor(row/2)*.5)*p,(19+row)*p,1.5*p,1.1*p,wood);
      }
    });
    rect(stage,'paint-frame-shadow',.5*p,.5*p,22*p,20*p,'#40302b20');
    rect(stage,'paint-frame',0,0,22*p,20*p,wood);
    rect(stage,'paint-frame-highlight',.5*p,.5*p,21*p,19*p,'#b87f52');
    rect(stage,'paint-paper',1*p,1*p,20*p,18*p,paper);
    rect(stage,'paint-easel-tray',-.5*p,19.5*p,23*p,1*p,wood);
    rect(stage,'paint-easel-tray-edge',0,19.5*p,22*p,.3*p,'#c5966d');
    rect(stage,'paint-easel-top',10*p,-1.5*p,2*p,1.5*p,wood);
    const marks = document.createElement('div');
    marks.className='paint-marks';
    marks.style.cssText='position:absolute;inset:0;width:100%;height:100%;';
    stage.appendChild(marks);
    const localX = logical => dir > 0 ? logical : canvasW - logical;
    const bands = [
      {from:2*p,to:14*p,cy:10*p,clawY:-4*p,at:.72,d:.62},
      {from:14*p,to:2.75*p,cy:13.5*p,clawY:-.5*p,at:1.70,d:.62},
      {from:2.75*p,to:15*p,cy:17*p,clawY:3*p,at:2.68,d:.68}
    ];
    const strokeNodes = bands.map((b,index) => {
      const group = document.createElement('div');
      group.className='paint-stroke paint-stroke-'+(index+1);
      group.setAttribute('data-paint-stroke', String(index+1));
      group.style.cssText='position:absolute;inset:0;width:100%;height:100%;';
      marks.appendChild(group);
      const n=Math.ceil(Math.abs(b.to-b.from)/(.5*p)), sign=Math.sign(b.to-b.from);
      const step=Math.abs(b.to-b.from)/n, nodes=[];
      for(let i=0; i<n; i++) {
        const a=b.from+sign*i*step, z=a+sign*step;
        const rx=Math.min(localX(a),localX(z));
        const wobble=[0,-.2,.1,0,.15,-.1][i%6]*p;
        const e=rect(group,'paint-pixel',rx,b.cy-p+wobble,step+.2*p,2*p-wobble,colors[index]);
        e.style.opacity='0'; nodes.push(e);
        tl.set(e,{opacity:0,immediateRender:t===0},0);
        set(e,{opacity:1},b.at+(i/n)*b.d);
      }
      return group;
    });
    // The final brush dab stamps a little pixel sun.
    const sun = document.createElement('div');
    sun.className='paint-sun';
    sun.setAttribute('data-paint-sun','true');
    sun.style.cssText='position:absolute;left:'+(localX(13.25*p)-2*p)+'px;top:'+4.5*p+'px;width:'+4*p+'px;height:'+4*p+'px;opacity:0;';
    marks.appendChild(sun);
    [[1,0,2,1],[0,1,4,2],[1,3,2,1]].forEach(r=>rect(sun,'paint-sun-pixel',r[0]*p,r[1]*p,r[2]*p,r[3]*p,sunColor));
    tl.set([stage,sun],{opacity:0,immediateRender:t===0},0);
    set(stage,{opacity:1},0);
    c.moveTo(t,x,y,0,{gait:'none'});
    c.view(at(.04),view,.32*scale);
    c.rotate(at(0),0,.16*scale);
    c.pose(at(0),'crouch',.12*scale);
    c.squash(at(0),.90,.12*scale);
    c.pose(at(.16),'stand',.16*scale);
    c.squash(at(.16),1,.16*scale);
    c.face(at(.12),'normal');
    c.hold(at(.14),'brush',hand);
    const brush=c.parts.props[hand].brush;
    // These are jointed sprites: hip/grip pivots deliberately travel with the
    // actor. Exclude only these nodes from the standalone-spinner layout rule.
    // Their visibility and bounds are still covered by the action motion gate.
    [brush,...c.parts.legs].forEach(e=>e.setAttribute('data-layout-ignore','true'));
    const hips=c.parts.legLayouts.map((layout)=>{
      const pad=rect(layout,'paint-hip-joint',0,-.5*p,2*p,p,'currentColor');
      pad.style.opacity='0'; tl.set(pad,{opacity:0,immediateRender:t===0},0);
      return pad;
    });
    const bristles=[...brush.querySelectorAll('path')].filter(e=>['#a874d8','#719eee'].includes(e.getAttribute('fill')));
    tl.set(brush,{rotation:0,scaleX:1,scaleY:1,immediateRender:t===0},0);
    c.claw(at(.34),hand,'grip',.16*scale);
    c.claw(at(.34),free,'grip',.16*scale);
    to(brush,{rotation:dir*90},.34,.28);
    to(c.parts.claws[hand],{y:-4*p},.50,.20);
    set(bristles,{attr:{fill:colors[0]}},.50);
    // A planted foot cycle: the hip stays joined to the shell, while foot
    // rotation cancels the linear host travel. Four angle samples approximate
    // arcsin to <1 px. The other diagonal pair swings above the floor.
    const walk = (u, fromX, endX, d) => {
      const delta=endX-fromX, travelSign=Math.sign(delta);
      const count=Math.max(1,Math.round(Math.abs(delta)/(4*p)));
      const stride=Math.abs(delta)/count, step=d/count;
      const angle=Math.asin(Math.min(.8,stride/(8*p)))*180/Math.PI;
      c.legs(at(u-.08),'stand',0);
      set(hips,{opacity:1},u-.08);
      const groundY = deg => 4*p*(1-Math.cos(deg*Math.PI/180))-p*Math.abs(Math.sin(deg*Math.PI/180));
      c.parts.legs.forEach((leg,j)=>to(leg,{rotation:(j%2?-1:1)*-travelSign*angle,y:groundY(angle),x:0},u-.08,.08));
      c.moveTo(at(u),endX,y,d*scale,{gait:'none',ease:'none'});
      for(let i=0;i<count;i++) {
        const start=u+i*step;
        c.parts.legs.forEach((leg,j)=>{
          const planted=j%2===i%2;
          for(let q=1;q<=4;q++) {
            const f=q/4;
            const footX=travelSign*stride*.5*(planted?1-2*f:2*f-1);
            const rotation=-Math.asin(footX/(4*p))*180/Math.PI;
            const lift=Math.sin(Math.PI*f), extension=groundY(rotation);
            to(leg,{rotation,y:extension+.25*p*lift-(planted?0:1.1*p*lift)},start+(q-1)*step/4,step/4,'none');
          }
        });
        to(c.parts.gait,{y:-.25*p},start,step*.5,'sine.out');
        to(c.parts.gait,{y:0},start+step*.5,step*.5,'sine.in');
      }
      c.parts.legs.forEach(leg=>to(leg,{rotation:0,y:0,x:0},u+d,.08));
      set(hips,{opacity:0},u+d+.08);
    };
    walk(.72,x,x+dir*12*p,.62);
    c.face(at(1.36),'blink');
    c.face(at(1.46),'normal');
    to(c.parts.claws[hand],{y:-.5*p},1.42,.22);
    to(brush,{rotation:dir*84},1.34,.12);
    to(brush,{rotation:dir*90},1.46,.18);
    set(bristles,{attr:{fill:colors[1]}},1.46);
    walk(1.70,x+dir*12*p,x+dir*.75*p,.62);
    to(c.parts.claws[hand],{y:3*p},2.40,.22);
    to(brush,{rotation:dir*98},2.32,.14);
    to(brush,{rotation:dir*90},2.46,.16);
    set(bristles,{attr:{fill:colors[2]}},2.46);
    walk(2.68,x+dir*.75*p,x+dir*13*p,.68);
    // Comically precise final dab. Hand stays joined to the shell throughout.
    to(c.parts.claws[hand],{y:-3.25*p},3.38,.20);
    to(brush,{rotation:dir*45},3.38,.20);
    set(bristles,{attr:{fill:sunColor}},3.38);
    to(brush,{scaleX:.88,scaleY:.88},3.60,.07,'power1.in');
    set(sun,{opacity:1},3.67);
    to(brush,{scaleX:1,scaleY:1},3.67,.11,'back.out(1.8)');
    c.face(at(3.67),'surprise');
    // Withdraw, then four quick planted backwards steps.
    c.claw(at(3.82),hand,'down',.18*scale);
    c.claw(at(3.82),free,'down',.18*scale);
    to(brush,{rotation:dir*145},3.82,.18);
    c.face(at(3.86),'normal');
    walk(3.92,x+dir*13*p,x-dir*3*p,.70);
    c.face(at(4.64),'happy');
    c.rotate(at(4.64),dir*7,.14*scale);
    c.rotate(at(4.78),0,.18*scale);
    c.squash(at(4.96),1.045,.10*scale);
    c.claw(at(4.96),free,'open',.10*scale);
    c.squash(at(5.06),1,.14*scale);
    c.claw(at(5.06),free,'down',.14*scale);
    if (opts.keepBrush === false) c.hold(at(5.20),null,hand);
    c.paint = {stage,strokes:strokeNodes,sun,end:t+dur};
    return t+dur;
  }
  Crab.action('paint',(c,t,opts={})=>paint(c.tl,c,t,opts));
})(window);
/**
 * photo-camera — deterministic camera + developed print for CRAB 1.0.
 * Load gsap.min.js → crab.js → this file; then:
 *   c.do(.5, 'photo-camera', {dur:3.6, tilt:-14, keepPhoto:true});
 *
 * opts:
 * dur        3.6 seconds (minimum 1.2; all phases scale together).
 * side       'r' (default) / 'l'; left mirrors placement, not the crab.
 * tilt       camera angle in degrees, default -14 on r / +14 on l.
 * cameraColor '#657486'; photoColor defaults to actor's currentColor.
 * photoSrc   optional LOCAL image URL; replaces the drawn crab portrait.
 * text       optional print caption, up to 20 characters.
 * photoX/Y   final top-left in actor-local pixels; defaults 10*px / -14*px.
 * photoScale 1 (0.5..1.5); keepPhoto true; endFace 'normal'.
 *
 * Owns the chosen claw, its prop slot and face for [t,t+dur].
 * Does not change view, actor position, torso, pose, legs or squash.
 * Use standing front/34-r (34-l with side:'l'); don't turn during the action.
 * The independent print is actor-local and follows c.el; no live capture.
 * Repeat calls create separate prints; use keepPhoto:false for a clean cycle.
 *
 * Callback accepts the requested (tl,c,t,opts), and adapts CRAB 1.0's
 * actual dispatcher (c,t,opts). Returns tEnd; CRAB 1.0 c.do still returns c.
 * All drawing happens at authoring time; every animated state is on tl.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function box(parent, name, w, h) {
    const e = document.createElement('div');
    e.className = 'crab-photo-' + name;
    e.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function pixels(parent, name, rows, unit, palette) {
    const w = Math.max(...rows.map(r => r.length));
    const e = box(parent, name, w * unit, rows.length * unit);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + rows.length);
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    e.appendChild(svg);
    const paths = {};
    rows.forEach((row,y) => Array.from(row).forEach((key,x) => {
      if (key === '.') return;
      paths[key] = (paths[key] || '') + 'M' + x + ' ' + y + 'h1v1h-1Z';
    }));
    Object.keys(paths).forEach(key => {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', paths[key]); path.setAttribute('fill', palette[key]);
      svg.appendChild(path);
    });
    return e;
  }
  const cameraRows = [
    '..kkkk......', '..kssk......', 'kkkkkkkkkkkk',
    'kswwsssssssk', 'kssssskkkk sk'.replace(' ', ''),
    'kssssskluksk', 'kssssskuutsk', 'kssssskkkksk',
    'kkkkkkkkkkkk'
  ];
  const portraitRows = [
    '..oooooooooooooooo..', '..oooooooooooooooo..',
    '..oooooooooooooooo..', '..ookkooooooookkoo..',
    '..okookooooookooko..', 'oooooooooooooooooooo',
    'oooooooooooooooooooo', 'oooooooooooooooooooo',
    'oooooooooooooooooooo', 'oooooooooooooooooooo',
    '..oooooooooooooooo..', '..oooooooooooooooo..',
    '..oo..oo....oo..oo..', '..oo..oo....oo..oo..',
    '..oo..oo....oo..oo..', '..oo..oo....oo..oo..'
  ];
  global.Crab.action('photo-camera', function (tl, c, t, opts) {
    // Compatibility with the unmodified CRAB 1.0 dispatcher.
    if (tl && tl.tl && tl.anchors) {
      opts = t || {}; t = c; c = tl; tl = c.tl;
    }
    const o = opts || {}, d = o.dur === undefined ? 3.6 : o.dur;
    if (!Number.isFinite(t) || t < 0 || !Number.isFinite(d) || d < 1.2)
      throw new Error('photo-camera: non-negative t and dur >= 1.2 required');
    const side = o.side || 'r';
    if (side !== 'r' && side !== 'l') throw new Error('photo-camera: side r/l required');
    const p = c.px, sign = side === 'r' ? 1 : -1;
    const tilt = o.tilt === undefined ? -14 * sign : o.tilt;
    const scale = o.photoScale === undefined ? 1 : o.photoScale;
    const targetX = o.photoX === undefined ? (side === 'r' ? 10 : 0) * p : o.photoX;
    const targetY = o.photoY === undefined ? -14 * p : o.photoY;
    if (![tilt,scale,targetX,targetY].every(Number.isFinite) || scale < .5 || scale > 1.5)
      throw new Error('photo-camera: finite geometry; photoScale 0.5..1.5 required');
    const at = u => t + u * d;
    const set = (e, v, time) => tl.set(e, {...v, immediateRender:time === 0}, time);
    const tween = (e, v, u, len, ease) =>
      tl.to(e, {...v, duration:len*d, ease:ease || 'power2.inOut', immediateRender:false}, at(u));
    const cam = box(c.anchors[side], 'camera', 12*p, 9*p);
    cam.style.left = (side === 'r' ? -p : -11*p) + 'px';
    cam.style.top = -7*p + 'px';
    cam.style.transformOrigin = (side === 'r' ? p : 11*p) + 'px ' + 7*p + 'px';
    cam.style.zIndex = '6'; cam.style.opacity = '0';
    pixels(cam, 'camera-art', cameraRows, p,
      {k:'#24232c',s:o.cameraColor || '#657486',w:'#fff8e8',l:'#d4f7f2',u:'#55beb2',t:'#398f94'});
    const shutter = box(cam, 'shutter', 2*p, p);
    shutter.style.left = 8*p + 'px'; shutter.style.top = p + 'px';
    shutter.style.background = '#e67c61';
    const flash = pixels(cam, 'flash', [
      '......g......','...g..w..g...','....wwwww....','...wwwwwww...',
      '..wwwwwwwww..','.wwwwwwwwwww.','gwwwwwwwwwwwg','.wwwwwwwwwww.',
      '..wwwwwwwww..','...wwwwwww...','....wwwww....','...g..w..g...',
      '......g......'
    ], p, {w:'#fffef4',g:'#f0cb69'});
    flash.style.left = -4.5*p + 'px'; flash.style.top = -3*p + 'px';
    flash.style.zIndex = '12'; flash.style.opacity = '0';
    flash.style.transformOrigin = '50% 50%';

    // Separate print. Its geometry is independent of the moving wrist.
    const print = box(c.el, 'print', 10*p, 12*p);
    print.style.opacity = '0'; print.style.zIndex = '15';
    print.style.perspective = 30*p + 'px'; print.style.transformOrigin = '50% 50%';
    const paper = box(print, 'paper', 10*p, 12*p);
    paper.style.background = '#fffaf0';
    paper.style.border = Math.max(1,p/10) + 'px solid #a9a18e';
    paper.style.boxShadow = p*.3 + 'px ' + p*.4 + 'px 0 rgba(36,35,44,.12)';
    paper.style.transformOrigin = '0% 50%';
    const picture = box(paper, 'picture', 8*p, 8*p);
    picture.style.left = p + 'px'; picture.style.top = p + 'px';
    picture.style.overflow = 'hidden'; picture.style.background = '#b9dfd8';
    if (o.photoSrc) {
      const img = document.createElement('img');
      img.src = String(o.photoSrc); img.alt = '';
      img.style.cssText = 'display:block;width:100%;height:100%;object-fit:cover;image-rendering:pixelated';
      picture.appendChild(img);
    } else {
      const sun = box(picture, 'sun', p, p);
      sun.style.left = 6*p + 'px'; sun.style.top = p*.5 + 'px'; sun.style.background = '#fff0a6';
      const ground = box(picture, 'ground', 8*p, 2*p);
      ground.style.top = 6*p + 'px'; ground.style.background = '#c4bc8c';
      const portrait = pixels(picture, 'portrait', portraitRows, p*.3,
        {o:o.photoColor || 'currentColor',k:'#24232c'});
      portrait.style.left = p + 'px'; portrait.style.top = 2*p + 'px';
    }
    const developer = box(picture, 'developing-cover', 8*p, 8*p);
    developer.style.background = '#fffaf0';
    if (o.text) {
      const caption = box(paper, 'caption', 8*p, 1.5*p);
      caption.style.cssText += 'left:' + p + 'px;top:' + 9.7*p + 'px;display:flex;align-items:center;justify-content:center;color:#24232c;font:bold ' + p*.6 + 'px sans-serif;text-align:center;overflow:hidden;';
      caption.textContent = Array.from(String(o.text)).slice(0,20).join('');
    } else {
      const mark = box(paper, 'mark', 3*p, p*.22);
      mark.style.left = 3.5*p + 'px'; mark.style.top = 10.5*p + 'px';
      mark.style.background = '#c6bdab';
    }
    set(cam, {opacity:0,scale:0,rotation:tilt+sign*20,x:0,y:0}, 0);
    set(flash, {opacity:0,scale:.35}, 0);
    set(print, {opacity:0,x:0,y:0,scale:.22,rotation:tilt}, 0);
    set(paper, {rotationY:72*sign}, 0);
    set(developer, {opacity:1}, 0);
    set(shutter, {y:0}, 0);

    // Preparation: wrist lifts weight; feet, shell and world position stay planted.
    c.hold(t, null, side);
    c.face(t, 'normal');
    c.claw(t, side, 'grip', d*.14);
    tween(c.parts.claws[side], {rotation:-8*sign,y:-2*p}, .14,.10,'power2.out');
    set(cam, {opacity:1}, at(.04));
    tween(cam, {scale:1,rotation:tilt}, .04,.16,'back.out(1.25)');
    c.face(at(.25), 'blink');
    c.face(at(.29), 'normal');
    // Short shutter press; a one-frame bright hold and two-frame decay at 30 fps.
    tween(shutter, {y:p*.42}, .30,.04,'power1.in');
    const flashAt = at(.34);
    set(flash, {opacity:1,scale:.8}, flashAt);
    tl.to(flash, {scale:1, duration:1/30,ease:'power1.out',immediateRender:false}, flashAt);
    tl.to(flash, {scale:1.12,opacity:0,duration:2/30,ease:'power2.out',immediateRender:false}, flashAt+1/30);
    c.face(flashAt, 'closed');
    tween(shutter, {y:0}, .34,.06,'back.out(1.4)');
    tween(cam, {rotation:tilt-sign*7,x:-sign*.35*p}, .34,.035,'power1.out');
    tween(cam, {rotation:tilt,x:0}, .375,.095,'power2.out');
    tween(c.parts.claws[side], {y:-1.6*p,rotation:-4*sign}, .34,.035,'power1.out');
    tween(c.parts.claws[side], {y:-2*p,rotation:-8*sign}, .375,.095,'power2.out');
    c.face(at(.41), 'surprise');

    // The film exits the camera, then opens into a readable separate card.
    const sourceX = (side === 'r' ? 20 : -2) * p, sourceY = -7*p;
    set(print, {opacity:1,x:sourceX,y:sourceY,scale:.22,rotation:tilt}, at(.43));
    tween(print, {x:targetX,y:targetY,scale,rotation:6*sign}, .43,.20,'power3.out');
    tween(paper, {rotationY:0}, .46,.15,'power2.out');
    tween(developer, {opacity:0}, .53,.10,'power1.out');
    c.face(at(.60), 'happy');
    // Proud hold; one blink, then the claw puts its camera away.
    c.face(at(.73), 'blink');
    c.face(at(.76), 'happy');
    c.claw(at(.84), side, 'down', d*.16);
    tween(cam, {scale:.55,opacity:0,rotation:tilt+sign*18}, .88,.12,'power2.in');
    if (o.keepPhoto === false) {
      tween(print, {opacity:0,scale:scale*.8,y:targetY+p}, .90,.10,'power2.in');
    }
    c.face(at(1), o.endFace || 'normal');
    return t + d;
  });
})(window);
/**
 * platform-jump — three weighted platformer hops, then a summit flag.
 * Load after crab.js. Example:
 * c.do(.24, 'platform-jump', {dur:4.8, x:144, y:1296, direction:'right'});
 *
 * opts: dur (seconds, default 4.8), direction ('right'|'left'),
 * x/y (host top-left AT action start; defaults to rig's initial position),
 * steps (1..5, default 3), travel (horizontal hop, default 1.2*c.width),
 * rise (platform rise, default c.height), arc (clearance above landing,
 * default .64*c.height), platformColor, capColor, flagColor,
 * platforms (true by default; false uses caller's stage), parent (DOM node),
 * stageAt (platform appearance time, default t; demo uses 0).
 * Custom route: targets:[{x,y,width?,left?},...] in host top-left coordinates.
 * Minimum dur = .65*numberOfHops + 1.1; ends grounded on the summit.
 * Return value is tEnd; Crab 1.0 do() remains chainable and ignores it.
 * c.platformJump records {start,end,landings,platforms,environment}.
 * All nodes are built once; all animation lives on the supplied timeline.
 */
(function(global){
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  function finite(v,name){if(!Number.isFinite(v))throw new Error('platform-jump: '+name+' must be finite');return v;}
  function div(parent,cls,style){
    const e=document.createElement('div');e.className=cls;
    e.style.cssText='position:absolute;pointer-events:none;'+style;
    e.setAttribute('data-layout-ignore','true');parent.appendChild(e);return e;
  }
  function perform(tl,c,t,o){
    o=o||{};
    const d=finite(o.dur??4.8,'dur'),p=c.px,W=c.width,H=c.height;
    const dir=o.direction==='left'||o.direction===-1?-1:1;
    const x0=finite(o.x??Number(gsap.getProperty(c.el,'x')),'x');
    const y0=finite(o.y??Number(gsap.getProperty(c.el,'y')),'y');
    const n=o.targets?o.targets.length:(o.steps??3);
    if(!Number.isInteger(n)||n<1||n>5)throw new Error('platform-jump: use 1..5 hops');
    if(d<.65*n+1.1)throw new Error('platform-jump: dur must be at least '+(.65*n+1.1).toFixed(2)+'s');
    const travel=finite(o.travel??W*1.2,'travel'),rise=finite(o.rise??H,'rise');
    const arc=finite(o.arc??H*.64,'arc');
    if(rise<=0||arc<=0)throw new Error('platform-jump: rise and arc must be positive');
    const targets=o.targets?o.targets.map(q=>({...q,x:finite(q.x,'target.x'),y:finite(q.y,'target.y')})):
      Array.from({length:n},(_,i)=>({x:x0+(i%2===0?dir*travel:0),y:y0-(i+1)*rise}));
    const parent=o.parent||c.el.parentElement;
    const env=div(parent,'crab-platform-jump-environment','inset:0;overflow:visible;z-index:1;');
    const states=[{x:x0,y:y0},...targets],slabs=[],shadows=[];
    const set=(node,vars,at)=>tl.set(node,{...vars,immediateRender:at===0},at);
    const tween=(node,vars,at,len,ease='power2.out')=>tl.to(node,{...vars,duration:len,ease,immediateRender:false},at);
    const stageAt=finite(o.stageAt??t,'stageAt');
    if(stageAt<0||stageAt>t)throw new Error('platform-jump: stageAt must be between 0 and t');
    set(env,{opacity:0},0);set(env,{opacity:1},stageAt);
    states.forEach((q,i)=>{
      const width=q.width??W+4*p,left=q.left??q.x-(width-W)/2;
      const slab=div(env,'crab-platform-jump-platform','left:'+left+'px;top:'+(q.y+H)+'px;width:'+width+'px;height:'+3*p+'px;overflow:visible;');
      div(slab,'platform-stone','inset:0;background:'+(o.platformColor||'#77688f')+';border-bottom:'+p/2+'px solid #493e60;box-shadow:0 '+p+'px 0 rgba(73,62,96,.09);');
      const cap=div(slab,'platform-cap','left:0;top:0;width:100%;height:'+p+'px;background:'+(i===n?'#f2cf70':o.capColor||'#d8cce9')+';border-bottom:'+p/3+'px solid rgba(255,255,255,.34);');
      for(let j=1;j<Math.floor(width/(4*p));j++){
        div(slab,'platform-seam','left:'+j*4*p+'px;top:'+p+'px;width:'+p/3+'px;height:'+p+'px;background:#493e6028;');
      }
      const shadow=div(slab,'platform-contact-shadow','left:'+(width-W*.74)/2+'px;top:'+(-p*.35)+'px;width:'+W*.74+'px;height:'+p*.5+'px;background:#2c2235;');
      set(shadow,{opacity:i===0?.17:0,scaleX:1},0);
      set(slab,{y:0,opacity:o.platforms===false?0:1},0);
      slabs.push(slab);shadows.push(shadow);
    });
    function dust(q,at,weight){
      const foot=q.y+H;
      for(let j=0;j<6;j++){
        const side=j<3?-1:1,k=j%3;
        const e=div(env,'platform-jump-dust','left:'+(q.x+W/2+side*W*.36)+'px;top:'+(foot-p*.6)+'px;width:'+p*(k===1?1.1:.7)+'px;height:'+p*.65+'px;background:'+(o.capColor||'#c8b7d8')+';z-index:3;');
        set(e,{x:0,y:0,opacity:0,scale:1},0);
        set(e,{opacity:.72},at);
        tween(e,{x:side*p*(2+k*1.2)*weight,y:-p*(.5+k*.6),scale:.45},at,d*.052,'power1.out');
        tween(e,{opacity:0},at+d*.012,d*.06,'power1.in');
      }
    }
    // Neutral rig, feet anchored at local H. Air motion belongs to world x/y.
    c.moveTo(t,x0,y0,0,{gait:'none'}).pose(t,'stand',0).rotate(t,0,0).squash(t,1,0).face(t,'normal');
    set(c.parts.gait,{x:0,y:0},t);
    c.hold(t,null,'l').hold(t,null,'r');
    const intro=d*.025,hop=d*.69/n,landings=[];
    let previous=states[0];
    for(let i=0;i<n;i++){
      const q=targets[i],begin=t+intro+i*hop;
      const prep=hop*.18,air=hop*.62,impact=hop*.08,recover=hop*.12;
      const launch=begin+prep,land=launch+air;
      const sign=q.x>=previous.x?1:-1,view=sign>0?'34-r':'34-l';
      const apexY=Math.min(previous.y,q.y)-arc*(i===n-1?1.06:1);
      const upHeight=previous.y-apexY,downHeight=q.y-apexY;
      const upRatio=Math.sqrt(upHeight)/(Math.sqrt(upHeight)+Math.sqrt(downHeight));
      const peak=launch+air*upRatio;
      c.view(begin,view,prep*.8).face(begin,i===1?'angry':'normal');
      c.squash(begin,i===n-1?.71:.77,prep*.87);
      c.claw(begin,'l','down',prep*.8).claw(begin,'r','down',prep*.8);
      // Compression -> instantaneous push -> ballistic rise/fall with constant g.
      c.squash(launch,1.16,air*.105);
      c.legs(launch,'air',air*.1);
      c.claw(launch,'l','raised',air*.15).claw(launch,'r','raised',air*.15);
      c.rotate(launch,-sign*5,air*.24);
      tween(c.el,{x:q.x},launch,air,'none');
      tween(c.el,{y:apexY},launch,air*upRatio,'power1.out');
      tween(c.el,{y:q.y},peak,air*(1-upRatio),'power1.in');
      c.squash(launch+air*.13,1,air*.23);
      c.rotate(peak,sign*5,air*(1-upRatio)*.5);
      c.face(i===1?peak-air*.14:peak,i===1?'surprise':'happy');
      if(i===1){
        // Tiny panic at the second apex: alternating claws, no extra translation.
        c.claw(peak,'l','open',air*.06).claw(peak+air*.09,'r','open',air*.06);
      }
      const contact=land-air*.15;
      c.rotate(contact,0,air*.15).legs(contact,'stand',air*.15);
      c.squash(contact,1.07,air*.15);
      tween(shadows[i],{opacity:0,scaleX:.65},launch,air*.16);
      tween(shadows[i+1],{opacity:.17,scaleX:1},contact,air*.15);
      c.face(land,'blink').squash(land,i===n-1?.70:.75,impact);
      c.claw(land,'l','down',impact+recover*.4).claw(land,'r','down',impact+recover*.4);
      // The slab and feet dip together: no foot sliding or hovering on impact.
      const dip=o.platforms===false?0:p*.35;
      tween(slabs[i+1],{y:dip},land,impact,'power1.out');
      tween(c.el,{y:q.y+dip},land,impact,'power1.out');
      tween(slabs[i+1],{y:0},land+impact,recover,'power2.out');
      tween(c.el,{y:q.y},land+impact,recover,'power2.out');
      c.squash(land+impact,1.035,recover*.62);
      c.squash(land+impact+recover*.62,1,recover*.38);
      c.face(land+impact,'happy');
      dust(q,land,i===n-1?1.2:1);
      landings.push(land);previous=q;
    }
    const victory=t+intro+n*hop,rest=t+d;
    c.view(victory,'front',d*.065).face(victory,'happy');
    c.claw(victory,'r','raised',d*.065);
    const flagAt=victory+d*.065;
    c.hold(flagAt,'flag','l').claw(flagAt,'l','grip',d*.035);
    const flag=c.parts.props.l.flag;
    // Color on tl, so two scheduled invocations can use different flag colors.
    const flagPaths=Array.from(flag.querySelectorAll('svg > path'));
    // Rig sprite keeps palette order: s (pole), p (cloth), h (highlight).
    set(flagPaths[1],{attr:{fill:o.flagColor||'#e9ba4c'}},flagAt);
    set(flagPaths[2],{attr:{fill:'#fff4c4'}},flagAt);
    c.claw(flagAt+d*.038,'l','raised',d*.048);
    c.squash(flagAt+d*.038,1.045,d*.045);
    c.squash(flagAt+d*.083,1,d*.045);
    // Heavy flag lags the arm, then two shrinking waves resolve to rest.
    const wave=flagAt+d*.038;
    set(flag,{rotation:15},flagAt);
    tween(flag,{rotation:-11},wave,d*.052,'power2.inOut');
    tween(flag,{rotation:7},wave+d*.052,d*.045,'power2.inOut');
    tween(flag,{rotation:-3},wave+d*.097,d*.043,'power2.inOut');
    tween(flag,{rotation:0},wave+d*.14,d*.03,'power2.out');
    c.claw(rest-d*.058,'r','down',d*.048);
    c.face(rest-d*.045,'blink').face(rest-d*.025,'happy');
    c.squash(rest-d*.048,1,d*.038);
    c.platformJump={start:t,end:rest,landings,platforms:states,environment:env};
    return rest;
  }
  // Crab 1.0 passes (c,t,opts); also accept the requested future (tl,c,t,opts).
  global.Crab.action('platform-jump',function(tl,c,t,opts){
    if(tl&&tl.el&&tl.tl){
      const actor=tl,at=c,options=t||{};
      return perform(actor.tl,actor,at,options);
    }
    return perform(tl,c,t,opts);
  });
})(window);
/**
 * point-chart — a pleased pixel presenter points at the peak of a growing chart.
 * Load after local gsap.min.js and crab.js. No other runtime dependency.
 *
 * c.do(t, 'point-chart', {
 *   dur:4.8, dir:'r', values:[12,18,32,28,56,100], color:'#278959',
 *   label:'', chartX:-1.25*c.px, chartY:-26*c.px,
 *   chartW:36*c.px, chartH:30*c.px, keepChart:true
 * });
 *
 * chartX/Y: offsets from the actor host; X is BEFORE left-direction reflection.
 * The board is attached to c.el, so it shares the actor's coordinate system.
 * dir:'l' paints a left-facing rig and reflects chart geometry, never the rig.
 * Default keeps the completed board; keepChart:false hides it at t+dur.
 * Owns view, face, both claws, legs, body/eyes, squash and the pointer slot.
 * Begin from a standing actor; avoid overlapping actions on these channels.
 * At t+dur: front view, standing feet, normal scale, happy face, pointer put away.
 *
 * Crab 1.0 calls extensions as (c,t,opts), not (tl,c,t,opts).
 * The adapter below passes c.tl to the four-argument implementation.
 * pointChart returns tEnd; existing c.do keeps its rig-defined chainable return.
 *
 * Chart growth adapted from the registry chart-story line recipe:
 * measured dash draw, cumulative-length dot arrivals, then translucent area.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const PALETTE = {green:'#278959',blue:'#398afa',purple:'#8552b8',coral:'#d97757',teal:'#258e89'};
  function number(v, fallback, name, positive) {
    const n = v === undefined ? fallback : Number(v);
    if (!Number.isFinite(n) || (positive && n <= 0)) throw new Error('point-chart: invalid '+name);
    return n;
  }
  function div(parent, name, x, y, w, h) {
    const el = document.createElement('div');
    el.className = name;
    el.style.cssText = 'position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;pointer-events:none;overflow:visible;';
    el.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(el);
    return el;
  }
  function svgNode(parent, name, attrs) {
    const el = document.createElementNS(NS,name);
    Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,String(v)));
    parent.appendChild(el);
    return el;
  }
  function pointChart(tl, c, t, o) {
    const p = c.px, d = number(o.dur,4.8,'dur',true);
    if (d < 2.4) throw new Error('point-chart: dur must be at least 2.4 seconds');
    if (o.dir !== undefined && o.dir !== 'r' && o.dir !== 'l') throw new Error('point-chart: dir must be r or l');
    const left = o.dir === 'l', side = left ? 'l' : 'r', free = left ? 'r' : 'l', sign = left ? -1 : 1;
    const at = f => t + d*f;
    const tween = (target,vars,f,len,ease='power2.inOut') =>
      tl.to(target,{...vars,duration:d*len,ease,immediateRender:false},at(f));
    const set = (target,vars,f) => tl.set(target,{...vars,immediateRender:t===0&&f===0},at(f));
    const raw = o.values === undefined ? [12,18,32,28,56,100] : o.values;
    if (!Array.isArray(raw) || raw.length < 2 || raw.length > 12) throw new Error('point-chart: values needs 2–12 nonnegative numbers');
    const values = raw.map(v=>number(v,0,'value'));
    if (values.some(v=>v<0) || Math.max(...values)<=0) throw new Error('point-chart: values must be nonnegative, with a positive peak');
    const max = Math.max(...values), peakIndex = values.lastIndexOf(max);
    const color = PALETTE[o.color] || o.color || PALETTE.green;
    const w = number(o.chartW,36*p,'chartW',true), h = number(o.chartH,30*p,'chartH',true);
    const canonicalX = number(o.chartX,-1.25*p,'chartX'), by = number(o.chartY,-26*p,'chartY');
    const bx = left ? c.width-canonicalX-w : canonicalX;
    const board = div(c.el,'point-chart-board',bx,by,w,h);
    board.style.cssText += ';z-index:-1;background:#fffdf6;outline:'+Math.max(2,p*.17)+'px solid #d9d4c5;box-shadow:'+p*.4+'px '+p*.5+'px 0 #24232c0e;border-radius:'+p*.4+'px;opacity:0;';
    board.setAttribute('role','img');
    board.setAttribute('aria-label','Growing chart, presenter points at its peak');
    const svg = svgNode(board,'svg',{viewBox:'0 0 '+w+' '+h,width:'100%',height:'100%','aria-hidden':'true'});
    svg.style.cssText = 'display:block;overflow:visible;';
    const X = x=>left?w-x:x, startX=w*.095, endX=w*.875, base=h*.87, top=h*.267;
    const points = values.map((v,i)=>({x:X(startX+(endX-startX)*i/(values.length-1)),y:base-v/max*(base-top)}));
    // Authored geometry and one measured SVG dash; no frame-time measurements.
    for (let i=0;i<5;i++) {
      const y = top+(base-top)*i/4;
      svgNode(svg,'path',{d:'M '+w*.065+' '+y+'H '+w*.935,fill:'none',stroke:'#e6e4d9','stroke-width':Math.max(2,p*.08)});
    }
    svgNode(svg,'path',{d:'M '+X(startX)+' '+(top-p)+'V '+base+'H '+X(endX+p*.7),fill:'none',stroke:'#969b92','stroke-width':p*.16});
    const lineD = points.map((v,i)=>(i?'L ':'M ')+v.x+' '+v.y).join(' ');
    const area = svgNode(svg,'path',{d:lineD+' L '+points[points.length-1].x+' '+base+' L '+points[0].x+' '+base+' Z',fill:color,opacity:0});
    const line = svgNode(svg,'path',{d:lineD,fill:'none',stroke:color,'stroke-width':p*.42,'stroke-linecap':'square','stroke-linejoin':'miter'});
    const length = line.getTotalLength();
    line.style.strokeDasharray = length+' '+length;
    line.style.strokeDashoffset = String(length);
    const cumulative=[0];
    for(let i=1;i<points.length;i++) cumulative.push(cumulative[i-1]+Math.hypot(points[i].x-points[i-1].x,points[i].y-points[i-1].y));
    const total=cumulative[cumulative.length-1];
    const dots = points.map((v,i)=>{
      const e=div(board,'point-chart-dot',v.x-p*.25,v.y-p*.25,p*.5,p*.5);
      e.style.cssText+=';background:'+color+';opacity:0;transform-origin:50% 50%;';
      tl.set(e,{opacity:0,scale:0},0);
      set(e,{opacity:1},.10+.28*cumulative[i]/total);
      tween(e,{scale:1},.10+.28*cumulative[i]/total,.04,'back.out(1.5)');
      return e;
    });
    const peak = points[peakIndex];
    const frame = div(board,'point-chart-peak',peak.x-p*.85,peak.y-p*.85,p*1.7,p*1.7);
    frame.style.cssText+=';border:'+p*.16+'px solid '+color+';opacity:0;transform-origin:50% 50%;';
    // Four squared glints, not random confetti.
    const glints=[[0,-2.3*p],[2.3*p,0],[0,2.3*p],[-2.3*p,0]].map(([x,y])=>{
      const e=div(board,'point-chart-glint',peak.x+x-p*.12,peak.y+y-p*.12,p*.24,p*.24);
      e.style.cssText+=';background:#d1a239;opacity:0;';
      tl.set(e,{opacity:0,scale:0},0);
      set(e,{opacity:1},.475);
      tween(e,{scale:1},.475,.04,'back.out(2)');
      tween(e,{opacity:0,scale:.3},.55,.07,'power2.in');
      return e;
    });
    if(o.label) {
      const tag=div(board,'point-chart-label',p,p*.7,w-2*p,2*p);
      tag.style.cssText+=';font:700 '+p*1.15+'px Inter,sans-serif;color:#24232c;text-align:'+(left?'left':'right')+';';
      tag.textContent=String(o.label).slice(0,28);
    }
    tl.set(board,{opacity:t===0?1:0},0);
    tl.set(frame,{opacity:0},0);
    if(t>0) set(board,{opacity:1},0);
    tween(line,{strokeDashoffset:0},.10,.28,'none');
    tween(area,{opacity:.12},.38,.07,'power1.out');
    tl.set(frame,{scale:.65},0);
    set(frame,{opacity:1},.47);
    tween(frame,{scale:1},.47,.065,'back.out(1.8)');

    // Feet stay planted throughout. Only the articulated rig reacts.
    c.pose(t,'stand',0).face(t,'normal').squash(t,1,0).rotate(t,0,0);
    set(c.parts.body,{x:0,y:0,rotation:0},0);
    set(c.parts.eyes,{x:0,y:0},0);
    c.view(at(.02),left?'34-l':'34-r',d*.09);
    c.hold(at(.07),'pointer',side);
    c.claw(at(.07),side,'grip',d*.04);
    const pointer=c.parts.props[side].pointer;
    // Reuse this actor's pointer slot on repeated calls. Extend only the metal:
    // the red cap and wooden grip keep their size instead of stretching.
    let art=pointer.querySelector('.point-chart-pointer-art');
    if(!art) {
      art=div(pointer,'point-chart-pointer-art',p,11*p,1,1);
      art.style.opacity='0';
      const shaft=div(art,'point-chart-shaft',-.22*p,-10.5*p,.44*p,10.5*p);
      shaft.style.cssText+=';background:#b4c4d3;border-right:'+p*.08+'px solid #8f9eae;transform-origin:50% 100%;';
      const cap=div(art,'point-chart-cap',-.3*p,-10.85*p,.6*p,.7*p);
      cap.style.background='#d97757';
      const grip=div(art,'point-chart-grip',-.26*p,-.45*p,.52*p,1.25*p);
      grip.style.background='#80513a';
    }
    const nativeArt=pointer.querySelector('svg');
    const shaft=art.querySelector('.point-chart-shaft'), cap=art.querySelector('.point-chart-cap');
    const pointerMove=(rotation,stretch,f,len,ease,opacity)=>{
      tween(pointer,{rotation,...(opacity===undefined?{}:{opacity})},f,len,ease);
      tween(shaft,{scaleY:stretch},f,len,ease);
      tween(cap,{y:-10.5*p*(stretch-1)},f,len,ease);
    };
    // Initialize new props at zero; each invocation resets them at its start.
    // Future invocation resets MUST NOT change the previous action under seek.
    if(!pointer.dataset.pointChartReady) {
      tl.set(pointer,{scaleX:1,scaleY:1,rotation:0},0);
      tl.set(art,{opacity:0},0);
      tl.set(shaft,{scaleY:1},0); tl.set(cap,{y:0},0);
      pointer.dataset.pointChartReady='true';
    }
    set(art,{opacity:1},.07); set(nativeArt,{opacity:0},.07);
    set(pointer,{opacity:1,scaleX:1,scaleY:1,rotation:-sign*18},.07);
    set(shaft,{scaleY:1},.07); set(cap,{y:0},.07);
    const hand={x:(left?2:18)*p,y:4*p};
    const dx=bx+peak.x-hand.x, dy=by+peak.y-hand.y;
    const reach=Math.hypot(dx,dy);
    if(dy>=-2*p || reach<=p) throw new Error('point-chart: peak must sit above the pointing claw');
    const aim=Math.atan2(dx,-dy)*180/Math.PI;
    const extension=reach/(10.5*p);

    // Follow the rise, then wind up against the pointer's inertia.
    tween(c.parts.eyes,{x:sign*p*.22,y:-p*.18},.13,.09);
    c.face(at(.29),'surprise');
    c.squash(at(.27),.89,d*.06);
    c.claw(at(.27),side,'raised',d*.06);
    pointerMove(-sign*28,1.12,.27,.06,'power2.in');
    c.squash(at(.33),1.035,d*.04);
    c.claw(at(.33),side,'grip',d*.07);
    c.squash(at(.37),1,d*.03);
    pointerMove(aim+sign*3.5,extension*1.045,.33,.105,'power3.out');
    pointerMove(aim,extension,.435,.035,'power2.inOut');
    c.face(at(.43),'happy');

    // Proud body-only nod: the pointing claw stays locked on the peak.
    tween(c.parts.body,{y:-p*.45},.48,.035,'power2.out');
    tween(c.parts.body,{y:0},.515,.05,'power2.in');
    c.claw(at(.49),free,'open',d*.06);
    c.claw(at(.58),free,'raised',d*.04);
    c.face(at(.63),'closed');
    c.face(at(.66),'happy');

    // Hold the exact peak for almost a second, then retract and pocket.
    pointerMove(sign*8,1.05,.70,.09,'power2.inOut');
    c.claw(at(.79),free,'down',d*.055);
    c.view(at(.81),'front',d*.09);
    c.claw(at(.81),side,'down',d*.09);
    pointerMove(sign*165,.65,.82,.09,'power2.in',0);
    c.hold(at(.92),null,side);
    // Restore the rig's native pointer while hidden for the next action.
    set(pointer,{rotation:0,scaleX:1,scaleY:1},.94);
    set(art,{opacity:0},.94); set(nativeArt,{opacity:1},.94);
    set(shaft,{scaleY:1},.94); set(cap,{y:0},.94);
    tween(c.parts.eyes,{x:0,y:0},.81,.07);
    c.face(at(.88),'blink').face(at(.91),'happy');
    c.legs(at(.94),'stand',0);
    if(o.keepChart===false) set(board,{opacity:0},1);
    return t+d;
  }
  global.Crab.action('point-chart',(c,t,opts={})=>pointChart(c.tl,c,t,opts));
})(window);
/**
 * push-button — walk up, wind up, press a red switch, start the machine.
 *
 * Load after gsap.min.js and crab.js. Example:
 * c.do(.2, 'push-button', {dur:4.8, dir:'r', approach:154});
 *
 * opts:
 * dur=4.8 (seconds, >=3); dir='r'|'l'; x/y=actor's start top-left;
 * approach=7*c.px (positive distance); buttonX=cap CENTER in parent pixels;
 * buttonY=y+7*c.px (unpressed TOP); buttonColor='#ee4f46';
 * activeColor='#52b887'; intensity=1 (0.6..1.4); machine=true;
 * text='' (optional short label); keep=true (keep active prop after action).
 * If prior moves are already scheduled, supply x/y explicitly.
 *
 * Returns t+dur from the registered callback. Rig 1.0 c.do itself returns c.
 * Compatible with both action callback contracts: (c,t,opts) / (tl,c,t,opts).
 * Owns view, face, body, claws, legs, rotation, squash and world position.
 * Restores a front standing crab at its NEW position. Does not clear held props.
 * Build-time DOM only; every visible change is on the caller's paused timeline.
 *
 * Impact envelope adapted from registry beat-accent; no event callbacks copied.
 */
(function(global){
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  let instance=0;
  const INK='#292834', PAPER='#fff8e9', STEEL='#c5cbd0', DIM='#868b92';
  function box(parent,cls,x,y,w,h,css=''){
    const e=document.createElement('div');
    e.className='crab-push-'+cls;
    e.style.cssText='position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;pointer-events:none;overflow:visible;'+css;
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e); return e;
  }
  function pixels(parent,cls,rows,p,color){
    const w=Math.max(...rows.map(r=>r.length));
    const e=box(parent,cls,0,0,w*p,rows.length*p,'color:'+color+';');
    const svg=document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+rows.length);
    svg.setAttribute('width','100%');svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    let d='';
    rows.forEach((r,y)=>[...r].forEach((ch,x)=>{if(ch!=='.')d+='M'+x+' '+y+'h1v1h-1Z';}));
    const a=document.createElementNS(NS,'path');a.setAttribute('d',d);a.setAttribute('fill','currentColor');
    svg.appendChild(a);e.appendChild(svg); return e;
  }
  function finite(v,fallback,name){
    const n=v===undefined?fallback:Number(v);
    if(!Number.isFinite(n))throw new Error('push-button: '+name+' must be finite');
    return n;
  }
  global.Crab.action('push-button',function(tl,c,t,opts){
    if(tl && tl.parts){opts=t||{};t=c;c=tl;tl=c.tl;}
    const o=opts||{}, p=c.px;
    const d=finite(o.dur,4.8,'dur');
    if(d<3)throw new Error('push-button: dur must be >= 3 seconds');
    if(o.dir!==undefined&&!['r','l'].includes(o.dir))throw new Error('push-button: dir must be r or l');
    const sign=o.dir==='l'?-1:1, side=sign>0?'r':'l', other=sign>0?'l':'r';
    const startX=finite(o.x,Number(gsap.getProperty(c.el,'x'))||0,'x');
    const y=finite(o.y,Number(gsap.getProperty(c.el,'y'))||0,'y');
    const approach=finite(o.approach,7*p,'approach');
    if(approach<0)throw new Error('push-button: approach must be non-negative');
    const contactOffset=sign>0?25.5*p:-5.5*p;
    const endX=o.buttonX===undefined?startX+sign*approach:finite(o.buttonX,0,'buttonX')-contactOffset;
    if(sign*(endX-startX)<0)throw new Error('push-button: button must be ahead of the crab');
    const bx=endX+contactOffset, by=finite(o.buttonY,y+7*p,'buttonY');
    const dy=by-(y+7*p), strength=Math.min(1.4,Math.max(.6,finite(o.intensity,1,'intensity')));
    const depth=p*strength, red=o.buttonColor||'#ee4f46', green=o.activeColor||'#52b887';
    const parent=c.el.parentElement, at=f=>t+d*f, len=f=>d*f;
    const set=(e,v,f)=>tl.set(e,{...v,immediateRender:t+d*f===0},at(f));
    const to=(e,v,f,dur,ease='power2.inOut')=>tl.to(e,{...v,duration:len(dur),ease,immediateRender:false},at(f));
    const fx=box(parent,'props',0,0,1,1,'opacity:0;z-index:3;');
    fx.id='crab-push-props-'+(++instance);
    fx.dataset.action='push-button';
    // Joint pivots travel with the walking actor; they are not spinning objects.
    // Ignore only these four joint wrappers in the CLI's center-spin heuristic.
    c.parts.legs.forEach(leg=>leg.setAttribute('data-layout-ignore','true'));
    fx.dataset.actionStart=String(t);fx.dataset.actionEnd=String(t+d);
    const shadow=box(fx,'button-shadow',bx-6.4*p,y+15.75*p,12.8*p,.6*p,'background:#29283420;');
    const cable=box(fx,'wire',bx-.2*p,by-10*p,.4*p,14*p,'background:'+DIM+';');
    const cableOn=box(cable,'wire-on',0,0,.4*p,14*p,'background:'+green+';opacity:0;transform-origin:50% 100%;');
    const housing=box(fx,'housing',bx-6*p,by+2*p,12*p,7*p,'background:'+INK+';');
    box(housing,'housing-face',p,p,10*p,5*p,'background:'+STEEL+';');
    box(housing,'housing-top',p,p,10*p,p,'background:'+PAPER+';');
    box(housing,'housing-base',-p,6*p,14*p,p,'background:'+INK+';');
    for(const x of [1.5,9.8])box(housing,'bolt',x*p,4.8*p,.7*p,.7*p,'background:'+DIM+';');
    const lamps=[];
    for(let i=0;i<3;i++)lamps.push(box(housing,'lamp',3.1*p+i*2.2*p,4.5*p,1.1*p,1.1*p,'background:'+DIM+';border:'+p*.16+'px solid '+INK+';'));
    const cap=box(fx,'cap',bx-5*p,by,10*p,3*p,'transform-origin:50% 100%;');
    box(cap,'cap-rim',-.5*p,p,11*p,2*p,'background:'+INK+';');
    box(cap,'cap-side',0,.5*p,10*p,2*p,'background:#a9303d;');
    box(cap,'cap-red',0,0,10*p,1.7*p,'background:'+red+';');
    box(cap,'cap-highlight',p,.35*p,6*p,.3*p,'background:#ffb099;');
    const shine=box(cap,'cap-active',0,0,10*p,1.7*p,'background:#ffdf86;opacity:0;');
    const burst=pixels(fx,'impact',[
      '.......##.......','...#...##...#...','....#..##..#....','.....######.....',
      '...##########...','....########....','################','################',
      '....########....','...##########...','.....######.....','....#..##..#....',
      '...#...##...#...','.......##.......'
    ],p,'#ffd46e');
    burst.style.left=(bx-8*p)+'px';burst.style.top=(by-6*p)+'px';burst.style.zIndex='-1';
    burst.style.opacity='0';burst.style.transformOrigin='50% 50%';
    let machine=null, gears=[],meter=[];
    if(o.machine!==false){
      const mx=sign>0?bx-15*p:bx-3*p;
      machine=box(fx,'machine',mx,by-18*p,18*p,8*p,'background:'+INK+';');
      box(machine,'machine-face',.4*p,.4*p,17.2*p,7.2*p,'background:'+PAPER+';');
      const gearRows=['..##.##..','..#####..','#########','.#######.','###...###','.#######.','#########','..#####..','..##.##..'];
      for(let i=0;i<2;i++){
        const holder=box(machine,'gear-holder',(.9+5.7*i)*p,1.5*p,5.5*p,5.5*p);
        const g=pixels(holder,'gear',gearRows,p*5.5/9,INK);
        g.id=fx.id+'-gear-'+i;
        g.style.transformOrigin='50% 50%';gears.push(g);
        box(holder,'axle',2.3*p,2.3*p,.9*p,.9*p,'background:'+DIM+';z-index:2;');
      }
      const screen=box(machine,'screen',13.2*p,1.4*p,3.6*p,5.2*p,'background:'+INK+';');
      const play=pixels(screen,'play',['#...','##..','###.','####','###.','##..','#...'],p*.45,green);
      play.style.left=p*.75+'px';play.style.top=p*.7+'px';play.style.opacity='0';
      for(let i=0;i<3;i++)meter.push(box(screen,'meter',(.4+i*.95)*p,4.2*p,.65*p,.5*p,'background:'+green+';opacity:0;'));
      set(play,{opacity:0},0);set(play,{opacity:1},.57);
      const pulse=box(fx,'pulse',bx-.5*p,by+3*p,p,p,'background:'+PAPER+';border:'+p*.16+'px solid '+green+';opacity:0;');
      set(pulse,{y:0,opacity:0},0);
      set(pulse,{opacity:1},.54);
      to(pulse,{y:-13*p},.54,.08,'none');
      set(pulse,{opacity:0},.62);
    } else cable.style.opacity='0';
    if(o.text){
      const label=box(fx,'label',bx-6*p,by+10.5*p,12*p,2*p,'color:'+INK+';font:700 '+p*1.4+'px sans-serif;text-align:center;');
      label.textContent=String(o.text);
    }
    tl.set(fx,{opacity:0},0);set(fx,{opacity:1},0);
    c.parts.body.style.transformOrigin='50% 100%';
    set(cap,{y:0},0);set(c.parts.body,{y:0,rotation:0},0);
    set([burst,shine,cableOn],{opacity:0},0);
    set(burst,{scale:.2},0);
    c.show(t).moveTo(t,startX,y,0,{gait:'none'});
    c.pose(t,'stand',0).rotate(t,0,0).squash(t,1,0).face(t,'surprise');
    c.view(t,sign>0?'34-r':'34-l',len(.075));
    c.face(at(.065),'normal');
    c.moveTo(at(.08),endX,y,len(.23),{gait:'none',ease:'none'});
    // Plant alternating pairs: backward local travel cancels the world travel.
    // Planted feet also cancel the gait bob, so they actually stay on the floor.
    c.legs(at(.08),'stand',0);
    const distance=endX-startX, steps=Math.max(1,Math.ceil(Math.abs(distance)/(1.25*p)));
    const stepSpan=.23/steps, stride=distance/steps, bob=.22*p;
    if(distance){
      for(let i=0;i<steps;i++){
        const f=.08+i*stepSpan, half=stepSpan/2;
        to(c.parts.gait,{y:-bob},f,half,'power2.out');
        to(c.parts.gait,{y:0},f+half,half,'power2.in');
        c.parts.legs.forEach((leg,j)=>{
          const planted=j%2!==i%2, x0=planted?stride/2:-stride/2;
          const x1=-x0, lift=planted?bob:bob-p;
          set(leg,{x:x0,y:0,rotation:0},f);
          to(leg,{x:x1},f,stepSpan,'none');
          to(leg,{y:lift},f,half,'power2.out');
          to(leg,{y:0},f+half,half,'power2.in');
        });
      }
    }
    c.legs(at(.31),'stand',len(.01));
    c.face(at(.315),'angry');
    c.squash(at(.32),.93,len(.06));
    to(c.parts.body,{rotation:-sign*3},.32,.065);
    c.claw(at(.34),other,'open',len(.055));
    c.claw(at(.34),side,'raised',len(.065));
    // Big readable backswing. The wrist stays over the painted shell.
    to(c.parts.claws[side],{x:-sign*.5*p,y:-5*p,rotation:-sign*22},.405,.055);
    c.face(at(.455),'closed');
    c.squash(at(.46),1,len(.04));
    to(c.parts.body,{rotation:0},.46,.04);
    c.legs(at(.46),'stand',len(.04));
    c.claw(at(.46),side,'punch',len(.04));
    if(dy)to(c.parts.claws[side],{y:-p+dy},.46,.04);
    // Contact: the fist underside and the cap share the same vertical delta.
    to(c.parts.claws[side],{y:-p+dy+depth},.50,.035,'power1.in');
    to(cap,{y:depth},.50,.035,'power1.in');
    to(c.parts.body,{y:.28*p},.50,.035,'power1.in');
    // One impact envelope from beat-accent, behind the prop; never hides the actor.
    to(burst,{scale:.92,opacity:.88},.535,.017,'expo.out');
    to(burst,{scale:1.32,opacity:0},.552,.075,'power3.out');
    set(shine,{opacity:.85},.535);to(shine,{opacity:0},.535,.095,'power3.out');
    to(cableOn,{opacity:1},.54,.025,'none');
    lamps.forEach((e,i)=>to(e,{backgroundColor:green},.55+i*.018,.012,'none'));
    meter.forEach((e,i)=>set(e,{opacity:1},.59+i*.025));
    gears.forEach((e,i)=>to(e,{rotation:(i? -1:1)*720},.57,.43,'power1.in'));
    c.face(at(.555),'surprise');
    // Let go, spring back; body recoil begins only after contact has ended.
    to(cap,{y:0},.58,.09,'back.out(2.3)');
    to(c.parts.claws[side],{y:-p+dy},.58,.025,'power2.out');
    to(c.parts.body,{y:0},.58,.04,'power2.out');
    c.claw(at(.615),side,'open',len(.04));
    c.claw(at(.615),other,'raised',len(.04));
    c.legs(at(.615),'air',len(.025));
    to(c.rig,{y:-2*p},.615,.045,'power2.out');
    c.rotate(at(.615),-sign*5,len(.045));
    to(c.rig,{y:0},.66,.06,'power2.in');
    c.legs(at(.72),'stand',len(.025));
    c.squash(at(.72),.9,len(.025));
    c.rotate(at(.72),0,len(.05));
    c.squash(at(.745),1,len(.055));
    c.legs(at(.76),'stand',len(.04));
    c.view(at(.77),'front',len(.075));
    c.face(at(.78),'happy');
    c.claw(at(.80),'l','raised',len(.04));
    c.claw(at(.80),'r','raised',len(.04));
    c.face(at(.88),'blink');c.face(at(.91),'happy');
    c.claw(at(.91),'l','down',len(.06));
    c.claw(at(.91),'r','down',len(.06));
    if(o.keep===false)set(fx,{opacity:0},1);
    return t+d;
  });
})(window);
/**
 * read-book — thick manual -> page turns -> double take -> idea.
 * Load after assets/crab.js. Build-time only; all motion uses the actor's tl.
 *
 * c.do(t, 'read-book', {
 *   dur:5.5, pages:3, side:'r', bookColor:'#6553a2',
 *   bulbColor:'#f5c84c', title:'', keepBook:true
 * });
 * dur > 0 (4.6–7s recommended); pages integer 1..5; side l/r = turning claw.
 * title is optional cover copy, max 18 chars. keepBook=false fades the closed
 * book after the return; true leaves it held. Body, face, eyes, legs, claws,
 * squash and view belong to this action until t+dur. No world translation.
 *
 * Crab 1.0 calls callbacks as (c,t,opts), not (tl,c,t,opts). This adapter
 * accepts both forms and returns t+dur. Crab 1.0 do() itself still returns c.
 * Final pose: front, planted feet, normal face, closed book held in two claws.
 * Clears previous l/r props at start. Reserve 9*px above and 3*px beside rig.
 * Helpers are built once per invocation, with hidden t=0 states; repeat calls
 * retire the previous helper at the new start. No callbacks or timers.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function node(parent, name, x, y, w, h) {
    const e = document.createElement('div');
    e.className = 'crab-read-book-' + name;
    e.style.cssText = 'position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function art(parent, name, x, y, w, h, vb, shapes) {
    const e = node(parent, name, x, y, w, h);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', vb);
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    shapes.forEach(s => {
      const q = document.createElementNS(NS, s.tag || 'rect');
      Object.entries(s).forEach(([k,v]) => { if(k !== 'tag') q.setAttribute(k, String(v)); });
      svg.appendChild(q);
    });
    e.appendChild(svg); return e;
  }
  const R = (x,y,width,height,fill) => ({x,y,width,height,fill});
  const P = (points,fill) => ({tag:'polygon',points,fill});
  function schedule(tl, c, t, opts) {
    if(tl && tl.parts && tl.tl) {
      opts=t || {}; t=c; c=tl; tl=c.tl;
    }
    opts=opts || {};
    const dur=opts.dur ?? 5.5;
    if(!Number.isFinite(dur) || dur<=0) throw new Error('read-book: dur must be positive');
    const count=opts.pages ?? 3;
    if(!Number.isInteger(count) || count<1 || count>5) throw new Error('read-book: pages must be 1..5');
    const side=opts.side || 'r';
    if(side!=='l' && side!=='r') throw new Error('read-book: side must be l/r');
    const p=c.px, at=q=>t+q*dur, len=q=>q*dur;
    const ink='#292630', paper='#fff6df', edge='#cebd95';
    const cover=opts.bookColor || '#6553a2', gold=opts.bulbColor || '#f5c84c';
    const set=(e,v,q)=>tl.set(e,{...v,immediateRender:at(q)===0},at(q));
    const to=(e,v,q,d,ease='power2.inOut')=>tl.to(e,{...v,duration:len(d),ease,immediateRender:false},at(q));
    const init=(e,v)=>tl.set(e,{...v,immediateRender:true},0);
    if(c._readBookHelper) {
      tl.set(c._readBookHelper,{opacity:0,immediateRender:false},t);
    }
    const helper=node(c.parts.squash,'helper',0,0,20*p,16*p);
    helper.style.zIndex=2; helper.style.opacity=0;
    c._readBookHelper=helper;
    init(helper,{opacity:0});
    const book=node(helper,'carrier',10*p,6.4*p,1,1);
    book.style.transformOrigin='0px '+3*p+'px';
    const closed=art(book,'closed',-3.5*p,0,7*p,6.5*p,'0 0 14 13',[
      P('0,0 13,0 13,1 14,1 14,12 13,12 13,13 0,13',ink),
      R(1,1,11,9,cover), R(2,2,1,7,'#ffffff35'),
      R(1,10,12,2,edge), R(1,10,11,1,paper), R(1,12,12,1,cover),
      R(5,3,4,1,paper), R(4,4,6,3,paper), R(5,7,4,1,paper),
      R(6,4,2,3,cover), R(5,5,4,1,cover)
    ]);
    if(opts.title) {
      const label=node(closed,'cover-title',p*.65,p*4.3,p*5.5,p*.7);
      label.textContent=String(opts.title).slice(0,18);
      label.style.cssText+='color:'+paper+';font:bold '+p*.42+'px sans-serif;text-align:center;white-space:nowrap;';
    }
    const spread=node(book,'spread',-7*p,0,14*p,6.5*p);
    const spreadArt=art(spread,'open-art',0,0,14*p,6.5*p,'0 0 28 13',[
      P('0,1 2,0 12,0 14,1 16,0 26,0 28,1 28,12 26,13 16,13 14,12 12,13 2,13 0,12',ink),
      R(1,1,12,9,paper), R(15,1,12,9,paper),
      R(1,10,12,2,edge), R(15,10,12,2,edge),
      R(1,10,12,1,paper), R(15,10,12,1,paper),
      R(1,12,12,1,cover), R(15,12,12,1,cover),
      R(13,1,2,11,cover), R(12,2,1,8,'#eadabb'), R(15,2,1,8,'#eadabb'),
      R(3,2,7,1,cover), R(3,4,8,.5,'#8b826e'), R(3,5,6,.5,'#8b826e'), R(3,6,8,.5,'#8b826e'),
      R(3,8,3,1,cover), R(7,8,3,1,'#cbb991'),
      R(18,2,6,1,cover), R(18,4,2,2,cover), R(23,7,2,2,cover),
      R(20,5,3,1,'#9d9179'), R(22,6,1,2,'#9d9179'), R(18,8,4,.5,'#8b826e'),
      R(19,10,1,3,'#d97757')
    ]);
    const diagram=art(spread,'solution',8.5*p,1.5*p,3.4*p,3.4*p,'0 0 7 7',[
      R(0,0,7,7,paper), R(1,3,1,2,'#3d876e'), R(2,4,1,2,'#3d876e'),
      R(3,3,1,2,'#3d876e'), R(4,2,1,2,'#3d876e'), R(5,1,1,2,'#3d876e')
    ]);
    // Sheets have separately painted source and destination faces; no negative scale.
    const sheets=[];
    for(let i=0;i<count;i++) {
      const make=(name,left)=>{
        const e=art(book,name,left?-7*p:0,-.2*p,7*p,5.7*p,'0 0 14 11',[
          P('0,1 1,0 13,0 14,1 14,10 13,11 1,11 0,10',edge),
          R(1,1,12,9,paper), R(3,2,7,1,cover),
          R(3,4,8,.5,'#8b826e'),R(3,5,6,.5,'#8b826e'),R(3,7,8,.5,'#8b826e'),
          R(10,9,1,1,cover)
        ]);
        e.style.transformOrigin=left?'100% 100%':'0% 100%';
        e.style.zIndex=5; e.style.opacity=0; return e;
      };
      sheets.push({source:make('sheet-source-'+i,side==='l'),dest:make('sheet-dest-'+i,side!=='l')});
    }
    const bulb=node(helper,'bulb',7*p,-8.9*p,6*p,7*p);
    bulb.style.transformOrigin='50% 100%'; bulb.style.opacity=0;
    art(bulb,'bulb-pixels',0,0,6*p,7*p,'0 0 12 14',[
      P('3,0 9,0 9,1 11,1 11,3 12,3 12,7 11,7 11,9 9,9 9,11 3,11 3,9 1,9 1,7 0,7 0,3 1,3 1,1 3,1',ink),
      P('3,1 9,1 9,2 10,2 10,3 11,3 11,7 10,7 10,8 8,8 8,10 4,10 4,8 2,8 2,7 1,7 1,3 2,3 2,2 3,2',gold),
      R(3,2,2,3,'#fff1a7'),R(4,6,1,3,ink),R(7,6,1,3,ink),R(5,6,2,1,ink),
      R(3,11,6,2,'#8f9da3'),R(4,13,4,1,ink),R(3,11,6,1,'#e3e9e8')
    ]);
    const rays=[];
    [[-2,1,1,2,0],[5,-3,2,1,0],[13,1,1,2,0],[-3,7,2,1,0],[13,7,2,1,0]].forEach((r,i)=>{
      const e=art(bulb,'ray-'+i,r[0]*p/2,r[1]*p/2,r[2]*p/2,r[3]*p/2,'0 0 '+r[2]+' '+r[3],[R(0,0,r[2],r[3],gold)]);
      rays.push(e);
    });
    init(book,{x:0,y:p*.8,rotation:5});
    init(closed,{opacity:1});init(spread,{opacity:0,scaleX:.5});
    init(diagram,{opacity:0});init(bulb,{opacity:0,scale:.1,y:p});
    sheets.forEach(s=>{init(s.source,{opacity:0,scaleX:1,y:0,rotation:0});init(s.dest,{opacity:0,scaleX:.04,y:-p*.7,rotation:0});});
    set(helper,{opacity:1},0);
    c.view(t,'front',len(.045)); c.pose(t,'stand',0); c.face(t,'normal');
    c.hold(t,null,'l'); c.hold(t,null,'r');
    c.claw(t,'l','grip',0); c.claw(t,'r','grip',0);
    set(c.parts.claws.l,{x:3*p,y:2.8*p,rotation:0},0);
    set(c.parts.claws.r,{x:-3*p,y:2.8*p,rotation:0},0);
    set(c.parts.body,{x:0,y:0,rotation:0},0); set(c.parts.eyes,{x:0,y:0},0);
    c.legs(at(.02),'stand',len(.04)); c.squash(at(.02),.92,len(.045));
    to(c.parts.claws.l,{x:3*p,y:2*p,rotation:0},.105,.045);
    to(c.parts.claws.r,{x:-3*p,y:2*p,rotation:0},.105,.045);
    to(book,{y:0,rotation:0},.07,.08);
    c.squash(at(.105),1,len(.075)); c.legs(at(.105),'stand',len(.055));
    to(c.parts.body,{y:.45*p,rotation:2},.13,.05);
    // Cover opens into the thick spread, palms separate with it.
    to(closed,{scaleX:.06},.15,.035);
    set(closed,{opacity:0},.185);set(spread,{opacity:1},.185);
    to(spread,{scaleX:1},.185,.055);
    to(c.parts.claws.l,{x:0,y:2*p,rotation:0},.185,.055);
    to(c.parts.claws.r,{x:0,y:2*p,rotation:0},.185,.055);
    // Reading gaze and visible page sweeps. One clap-like hand beat per leaf.
    const interval=.245/count, flipLen=Math.min(.07,interval*.8);
    for(let i=0;i<count;i++) {
      const q=.275+i*interval, sheet=sheets[i], sign=side==='r'?1:-1;
      to(c.parts.eyes,{x:-.35*p,y:.42*p},q-.022,.02);
      to(c.parts.eyes,{x:.35*p,y:.42*p},q,.03);
      to(c.parts.claws[side],{x:(side==='r'?-3.5:3.5)*p,y:1.8*p,rotation:-sign*5},q-.02,.02);
      set(sheet.source,{opacity:1},q);
      to(sheet.source,{scaleX:.04,y:-.7*p,rotation:-sign*7},q,flipLen*.5,'power2.in');
      set(sheet.source,{opacity:0},q+flipLen*.5);
      set(sheet.dest,{opacity:1},q+flipLen*.5);
      to(sheet.dest,{scaleX:1,y:0,rotation:0},q+flipLen*.5,flipLen*.5,'power2.out');
      set(sheet.dest,{opacity:0},q+flipLen);
      to(c.parts.claws[side],{x:0,y:2*p,rotation:0},q+flipLen*.5,.027);
      to(book,{rotation:sign*1.5,y:.13*p},q+flipLen*.5,.015);
      to(book,{rotation:0,y:0},q+flipLen*.5+.015,.025);
    }
    set(diagram,{opacity:1},.535);
    to(c.parts.eyes,{x:.2*p,y:.5*p},.535,.025);
    c.face(at(.555),'blink');c.face(at(.58),'surprise');
    // Double take: eyes freeze on the diagram, torso pulls away, book lags.
    to(c.parts.body,{y:-.6*p,rotation:-4},.58,.04,'power3.out');
    c.squash(at(.58),1.065,len(.035));
    to(book,{y:.5*p,rotation:5},.59,.035,'power2.out');
    to(c.parts.claws.l,{y:2.5*p},.59,.035);to(c.parts.claws.r,{y:2.5*p},.59,.035);
    to(c.parts.eyes,{x:0,y:0},.6,.025);
    c.squash(at(.625),.96,len(.025));c.squash(at(.65),1,len(.045));
    to(c.parts.body,{y:0,rotation:0},.625,.055);
    to(book,{y:0,rotation:0},.625,.055);
    to(c.parts.claws.l,{y:2*p},.625,.055);to(c.parts.claws.r,{y:2*p},.625,.055);
    // The penny drops. Planted feet; the turning claw pops up beside the idea.
    c.face(at(.695),'happy');
    to(bulb,{opacity:1,scale:1,y:0},.695,.055,'back.out(1.3)');
    c.claw(at(.71),side,'raised',len(.045));
    to(c.parts.claws[side],{x:side==='r'?p:-p,y:-3.5*p,rotation:side==='r'?12:-12},.755,.035);
    to(rays,{scale:1.22},.75,.05,'power2.out');
    to(rays,{scale:1},.8,.055);
    // Return: claw catches the cover, closes it, settles with its weight.
    c.claw(at(.835),side,'grip',len(.03));
    to(c.parts.claws[side],{x:0,y:2*p,rotation:0},.865,.025);
    to(spread,{scaleX:.5},.89,.035);
    set(spread,{opacity:0},.925);set(closed,{opacity:1,scaleX:.06},.925);
    to(closed,{scaleX:1},.925,.025);
    to(c.parts.claws.l,{x:3*p,y:2.5*p,rotation:0},.89,.06);
    to(c.parts.claws.r,{x:-3*p,y:2.5*p,rotation:0},.89,.06);
    to(book,{y:.5*p,rotation:0},.925,.025);
    c.squash(at(.925),.955,len(.02));
    c.squash(at(.945),1,len(.02));
    to(bulb,{opacity:0,scale:.8,y:.5*p},.935,.035);
    c.face(at(.965),'normal');
    to(c.parts.eyes,{x:0,y:0},.965,.025);
    to(c.parts.body,{x:0,y:0,rotation:0},.965,.025);
    c.squash(at(.965),1,len(.025));
    if(opts.keepBook===false) {
      to(book,{opacity:0,y:2*p},.95,.04);
      c.claw(at(.99),'l','down',len(.01));c.claw(at(.99),'r','down',len(.01));
    }
    return t+dur;
  }
  global.Crab.action('read-book',schedule);
})(window);
/**
 * rocket — board, 3–2–1, ignition, recoil, accelerated upward exit.
 * Load after crab.js. c.do(t,'rocket',{dur:4.8,dir:'right'}).
 *
 * opts: dur >= 3 (default 4.8); dir 'left'|'right' (default right);
 * boardX (default ±14*c.px), boardY (default computed saddle height),
 * rise (default 94*c.px), drift (default ±4*c.px),
 * rocketColor, smokeColor, countdown (default true).
 *
 * Owns gait/pose/squash/view/face/claws/legs and visibility for the whole interval.
 * No timers/callbacks/randomness; every drawing exists at authoring time.
 * Exit hides c and restores all local transforms at t+dur. Reuse: c.show(t+dur).
 * Current Crab 1.0 calls handlers (c,t,opts), not (tl,c,t,opts).
 * Adapter below supports either signature and returns tEnd (c.do stays chainable).
 */
(function(global){
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  function box(parent,name,w,h){
    const e=document.createElement('div');
    e.className='crab-rocket-'+name;
    e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e); return e;
  }
  function pixel(parent,name,rows,p,colors){
    const w=Math.max(...rows.map(r=>r.length)), h=rows.length;
    const e=box(parent,name,w*p,h*p), s=document.createElementNS(NS,'svg');
    s.setAttribute('viewBox','0 0 '+w+' '+h);
    s.setAttribute('width','100%'); s.setAttribute('height','100%');
    s.setAttribute('shape-rendering','crispEdges');
    s.style.cssText='display:block;overflow:visible;shape-rendering:crispEdges;';
    const paths={};
    rows.forEach((r,y)=>[...r].forEach((k,x)=>{
      if(k!=='.')paths[k]=(paths[k]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.entries(paths).forEach(([k,d])=>{
      const path=document.createElementNS(NS,'path');
      path.setAttribute('d',d); path.setAttribute('fill',colors[k]); s.appendChild(path);
    });
    e.appendChild(s); return e;
  }
  function finite(value,fallback){return Number.isFinite(value)?value:fallback;}
  function schedule(tl,c,t,o={}){
    const p=c.px,d=Math.max(3,finite(o.dur,4.8)),sign=o.dir==='left'?-1:1;
    const q=p*.78, rw=17*q,rh=28*q;
    const dx=finite(o.boardX,sign*14*p), ry=c.height-rh;
    const dy=finite(o.boardY,ry+7*q-16.28*p);
    const rx=dx+c.width/2-rw/2;
    const rise=Math.max(c.height*2,finite(o.rise,94*p));
    const drift=finite(o.drift,sign*4*p);
    const at=f=>t+d*f, len=f=>d*f, end=t+d;
    const set=(target,v,time)=>tl.set(target,{...v,immediateRender:time===0},time);
    const tween=(target,v,time,dur,ease='power2.inOut')=>tl.to(target,{...v,duration:dur,ease,immediateRender:false},time);
    const motion=c.parts.gait;
    const ship=box(c.el,'ship',rw,rh);
    ship.style.left=rx+'px';ship.style.top=ry+'px';ship.style.zIndex=2;
    ship.style.transformOrigin='50% 100%';ship.style.opacity='0';
    const grid=Array.from({length:28},()=>Array(17).fill('.'));
    const rect=(x,y,w,h,k)=>{for(let j=y;j<y+h;j++)for(let i=x;i<x+w;i++)grid[j][i]=k;};
    // Stepped nose, generous barrel, coloured stabilizers, dark nozzle.
    rect(8,0,1,1,'k');rect(7,1,3,2,'k');rect(8,1,1,2,'r');
    rect(6,3,5,2,'k');rect(7,3,3,2,'r');
    rect(5,5,7,21,'k');rect(6,5,5,3,'r');
    rect(6,8,5,17,'w');rect(10,8,1,17,'s');rect(6,9,1,14,'h');
    rect(3,7,11,1,'k');rect(4,6,2,1,'k');rect(11,6,2,1,'k');
    rect(6,12,5,6,'k');rect(7,13,3,4,'b');rect(7,13,1,2,'l');
    rect(4,20,1,6,'k');rect(3,21,1,5,'k');rect(2,22,1,4,'k');
    rect(1,23,1,3,'k');rect(0,24,1,2,'k');
    rect(3,22,2,3,'r');rect(2,23,1,2,'r');rect(1,24,1,1,'r');
    rect(12,20,1,6,'k');rect(13,21,1,5,'k');rect(14,22,1,4,'k');
    rect(15,23,1,3,'k');rect(16,24,1,2,'k');
    rect(12,22,2,3,'r');rect(14,23,1,2,'r');rect(15,24,1,1,'r');
    rect(6,26,5,2,'k');rect(7,26,3,1,'s');
    pixel(ship,'hull',grid.map(r=>r.join('')),q,{
      k:'#292733',r:o.rocketColor||'#d97757',w:'#fff9e9',h:'#fffdf4',
      s:'#c7d2d2',b:'#6a98b7',l:'#dcf2f4'
    });
    const flame=pixel(ship,'flame',[
      '.ooooooo.','.oyyyyyyo.','..yyyyy..','..ywwwy..','...www...','...ywy...',
      '...yyy...','....y....','....o....','....o....'
    ],q,{o:'#dc7150',y:'#f5be52',w:'#fff8cf'});
    flame.style.left=(rw-9*q)/2+'px';flame.style.top=(rh-q)+'px';
    flame.style.transformOrigin='50% 0%';flame.style.opacity='0';
    // Effect nodes are siblings of the moving rig: launch smoke stays on the ground.
    const smoke=box(c.el,'smoke',c.width,c.height);smoke.style.zIndex=1;
    const clouds=[];
    const cloudRows=[
      '....sss....','..sswwwss..','.swwwwwwws.','swwwwwwwwws',
      'swwwwwwwwws','.sssssssss.'
    ];
    for(let i=0;i<16;i++){
      const e=pixel(smoke,'puff-'+i,cloudRows,q*.85,{
        s:'#9dacb7',w:o.smokeColor||'#cdd8dc'
      });
      e.style.opacity='0';e.style.transformOrigin='50% 60%';clouds.push(e);
    }
    const numbers=[];
    const digitRows=[
      ['wwwww','....w','....w','wwwww','....w','....w','wwwww'],
      ['wwwww','....w','....w','wwwww','w....','w....','wwwww'],
      ['..w..','.ww..','..w..','..w..','..w..','..w..','.www.']
    ];
    digitRows.forEach((rows,i)=>{
      const e=box(c.el,'count-'+(3-i),6*p,7*p);
      e.style.left=(dx+c.width/2-3*p)+'px';e.style.top=(dy-10*p)+'px';
      e.style.zIndex=20;e.style.background='#fff9e9';
      e.style.border=(p*.25)+'px solid #292733';e.style.boxShadow=(p*.3)+'px '+(p*.3)+'px 0 #d9d5cb';
      e.style.opacity='0';e.style.transformOrigin='50% 100%';
      const n=pixel(e,'digit-'+(3-i),rows,p*.68,{w:'#292733'});
      n.style.left=1.3*p+'px';n.style.top=p+'px';numbers.push(e);
    });
    set([ship,smoke,...numbers],{opacity:0},0);
    set(flame,{opacity:0,scaleY:0,scaleX:1},0);
    set(clouds,{opacity:0,scale:0.1,x:0,y:0},0);
    set(ship,{x:0,y:0,rotation:0,scaleX:1,scaleY:1,opacity:1},t);
    set(smoke,{opacity:1},t);
    set(c.parts.rotation,{zIndex:5},t);
    set(motion,{x:0,y:0,opacity:1},t);
    c.show(t).pose(t,'stand',0).squash(t,1,0).rotate(t,0,0).face(t,'happy');
    c.view(t,sign>0?'34-r':'34-l',len(.04));
    // Anticipation: planted crouch, then a genuinely airborne boarding arc.
    c.pose(at(.035),'crouch',len(.045));
    c.squash(at(.035),.9,len(.045));
    c.face(at(.07),'normal');
    c.pose(at(.08),'jump',len(.035));
    c.squash(at(.08),1.08,len(.035));
    tween(motion,{x:dx*.52,y:dy-5*p},at(.08),len(.105),'power2.out');
    tween(motion,{x:dx,y:dy},at(.185),len(.105),'power2.in');
    c.view(at(.185),'front',len(.055));
    c.pose(at(.255),'sit',len(.035));
    c.squash(at(.29),.82,len(.025));
    c.face(at(.29),'closed');
    // Fold the stock sit feet down around the saddle instead of a flat bar.
    const legAngles=[-25,-18,18,25], legX=[2*p,p,-p,-2*p];
    c.parts.legs.forEach((leg,i)=>tween(leg,{x:legX[i],rotation:legAngles[i]},at(.29),len(.035)));
    // Impact loads the saddle; rider and ship recover on the same beat.
    tween(ship,{y:p*.5},at(.29),len(.025),'power1.in');
    tween(ship,{y:0},at(.315),len(.035),'back.out(1.8)');
    c.squash(at(.315),1,len(.035));
    c.face(at(.35),'happy');
    c.claw(at(.35),'l','raised',len(.025));
    c.claw(at(.38),'l','grip',len(.035));
    // Discrete countdown nodes, no text callbacks.
    if(o.countdown!==false)numbers.forEach((n,i)=>{
      const start=at(.37+i*.075);
      tl.fromTo(n,{opacity:1,scale:1.2,y:0},{opacity:1,scale:1,y:0,duration:len(.025),ease:'back.out(1.5)',immediateRender:false},start);
      set(n,{opacity:0},start+len(.065));
      c.face(start,i===2?'closed':'normal');
    });
    // Before ignition, grip tight and compress down into the saddle.
    c.face(at(.55),'closed');
    c.squash(at(.55),.83,len(.05));
    c.claw(at(.55),'l','grip',len(.035));
    c.claw(at(.55),'r','grip',len(.035));
    tween(motion,{y:dy+p*.6},at(.55),len(.05),'power1.in');
    tween(ship,{y:p*.6},at(.55),len(.05),'power1.in');
    tl.fromTo(flame,{opacity:0,scaleY:0,scaleX:.65},{opacity:1,scaleY:.7,scaleX:1,duration:len(.04),ease:'power2.out',immediateRender:false},at(.56));
    // Small pre-launch shudder has finite, baked positions.
    for(let i=0;i<4;i++){
      tween(ship,{x:(i%2?-1:1)*p*.16},at(.56+i*.01),len(.01),'none');
      tween(motion,{x:dx+(i%2?-1:1)*p*.16},at(.56+i*.01),len(.01),'none');
    }
    set(ship,{x:0},at(.60));
    set(motion,{x:dx},at(.60));
    // First lift is slow. Then the rocket commits and shoots beyond the upper edge.
    const lift=at(.60),accelerate=at(.70),exit=at(.91);
    tween(motion,{x:dx+drift*.08,y:dy-4*p},lift,len(.10),'power2.in');
    tween(ship,{x:drift*.08,y:-4*p},lift,len(.10),'power2.in');
    tween(motion,{x:dx+drift,y:dy-rise},accelerate,len(.21),'power2.in');
    tween(ship,{x:drift,y:-rise},accelerate,len(.21),'power2.in');
    c.face(lift,'surprise');
    c.squash(lift,1.1,len(.03));
    c.claw(lift,'l','open',len(.025));
    c.claw(lift,'r','open',len(.025));
    c.claw(at(.66),'l','grip',len(.03));
    c.claw(at(.66),'r','grip',len(.03));
    c.face(at(.69),'happy');
    c.squash(at(.69),1,len(.04));
    c.parts.legs.forEach((leg,i)=>{
      tween(leg,{rotation:legAngles[i]+(i<2?-9:9)},lift,len(.035));
      tween(leg,{rotation:legAngles[i]},at(.635),len(.04),'back.out(1.3)');
    });
    for(let i=0;i<8;i++)tween(flame,{scaleY:i%2?1.2:.95,scaleX:i%2?.92:1.08},lift+len(i*.035),len(.035),'none');
    clouds.forEach((e,i)=>{
      const side=i%2?-1:1,k=Math.floor(i/2),emit=at(.565+k*.026);
      const x0=dx+c.width/2-11*q*.85/2, y0=c.height-4*q;
      tl.fromTo(e,{x:x0,y:y0,opacity:0,scale:.22},{
        x:x0+side*(3+k*.45)*p,y:y0-p*(.4+k*.12),opacity:1,scale:1+k*.09,
        duration:len(.035),ease:'power2.out',immediateRender:false
      },emit);
      tween(e,{x:x0+side*(6+k*.45)*p,y:y0-(2+k*.32)*p,scale:1.65+k*.09},emit+len(.035),len(.20),'power2.out');
      tween(e,{opacity:0},emit+len(.19),len(.13),'power1.in');
    });
    set([motion,ship],{opacity:0},exit);
    set(flame,{opacity:0},exit);
    // Return to an ordinary, hidden actor so a later c.show()/moveTo() works.
    c.hide(end).pose(end,'stand',0).squash(end,1,0).rotate(end,0,0).face(end,'normal');
    set(motion,{x:0,y:0,opacity:1},end);
    set(c.parts.rotation,{zIndex:0},end);
    set([ship,smoke,...numbers],{opacity:0},end);
    c.rocketEnd=end;
    return end;
  }
  global.Crab.action('rocket',function(a,b,c,d){
    return a&&a.parts?schedule(a.tl,a,b,c||{}):schedule(a,b,c,d||{});
  });
})(window);
/**
 * rope-swing — descend on a thread, soft radial overshoot, damped pendulum.
 * Load AFTER gsap.min.js + crab.js. All scheduling belongs to the caller's tl.
 *
 * c.do(.3, 'rope-swing', {
 *   dur:4.6, anchorX:540, anchorY:320, length:620,
 *   startLength:80, amplitude:17, direction:'right'
 * });
 *
 * opts (parent-coordinate pixels / seconds / degrees):
 * dur 4.6 (>0); direction 'right'|'left' (first excursion);
 * anchorX/Y default to the actor's BUILD-TIME position + its head offset;
 * length 620 (>0); startLength 80 (>0, <= length);
 * amplitude 17 (0..35); overshoot 42 (0..length*.2);
 * threadColor '#596572'; threadWidth 6 (>0);
 * showAnchor true; keepThread true; keepPose false; expression 'happy'.
 *
 * keepPose=false prepares raised claws + tucked airborne legs instantaneously
 * at t; every limb then stays locked. keepPose=true preserves an existing
 * neutral, unsquashed pose. This action owns actor translation/rotation and
 * rig pose channels for [t,t+dur]. Do not overlap those channels.
 *
 * Final state: upright suspension, same locked limbs; normal world x/y
 * semantics are restored for the next action. keepThread=false removes the
 * thread at tEnd (use before a later move). No timers, callbacks or randomness.
 * Repeated non-overlapping calls and multiple actors are supported.
 *
 * Rig 1.0 invokes actions as (c,t,opts), while the factory contract names
 * (tl,c,t,opts). The adapter below accepts both and returns tEnd; Crab.do in
 * the unmodified rig remains chainable and discards that return value.
 */
(function(global) {
  'use strict';
  const assemblies = new WeakMap();

  function finite(value, fallback, name, min, max=Infinity) {
    const n = value === undefined ? fallback : value;
    if (!Number.isFinite(n) || n < min || n > max) {
      throw new Error('rope-swing: invalid ' + name);
    }
    return n;
  }

  function node(parent, className, width, height, css='') {
    const e = document.createElement('div');
    e.className = className;
    e.style.cssText = 'position:absolute;left:0;top:0;width:' + width +
      'px;height:' + height + 'px;overflow:visible;pointer-events:none;' + css;
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }

  Crab.action('rope-swing', (tl, c, t, opts={}) => {
    // Adapt to the actual Crab 1.0 callback without editing the shared rig.
    if (tl && tl.el && tl.tl) {
      const actor = tl;
      opts = t || {};
      t = c;
      c = actor;
      tl = actor.tl;
    }
    const d = finite(opts.dur, 4.6, 'dur', .1);
    finite(t, 0, 'time', 0);
    const length = finite(opts.length, 620, 'length', 1);
    const start = finite(opts.startLength, Math.min(80, length), 'startLength', 1, length);
    const amplitude = finite(opts.amplitude, 17, 'amplitude', 0, 35);
    const overshoot = finite(opts.overshoot, Math.min(42,length*.08), 'overshoot', 0, length*.2);
    const width = finite(opts.threadWidth, 6, 'threadWidth', 1);
    const direction = opts.direction ?? 'right';
    if (!['right','left'].includes(direction)) throw new Error('rope-swing: direction must be right or left');
    const sign = direction === 'right' ? -1 : 1;
    const anchorX = finite(opts.anchorX, Number(gsap.getProperty(c.el,'x')) + c.width/2, 'anchorX', -Infinity);
    const anchorY = finite(opts.anchorY, Number(gsap.getProperty(c.el,'y')) - start, 'anchorY', -Infinity);
    const ink = opts.threadColor || '#596572';
    const expression = opts.expression || 'happy';
    if (!Crab.names.expressions.includes(expression)) throw new Error('rope-swing: invalid expression');
    const end = t + d;
    const at = p => t + p*d;
    const set = (target, vars, when) => tl.set(target, {...vars, immediateRender:when===0}, when);
    const tween = (target, from, to, a, b, ease) =>
      tl.fromTo(target, from, {...to, duration:(b-a)*d, ease, immediateRender:false}, at(a));

    let assembly = assemblies.get(c);
    if (!assembly) {
      const parent = c.el.parentNode;
      const mount = node(parent, 'crab-rope-suspension', 1, 1,
        'transform-origin:0 0;z-index:' + (c.el.style.zIndex || 5) + ';');
      parent.insertBefore(mount, c.el);
      mount.appendChild(c.el); // Build-time only; identity outside action windows.
      assembly = {mount, props:[], end:0};
      assemblies.set(c, assembly);
      set(mount, {x:0,y:0,rotation:0}, 0);
    }
    if (t < assembly.end - .000001) throw new Error('rope-swing: overlapping calls on one actor');
    const mount = assembly.mount;
    assembly.props.forEach(e => set(e, {opacity:0}, t));

    const thread = node(mount, 'crab-rope-thread', width, length,
      'transform-origin:50% 0;background:' + ink + ';opacity:0;z-index:1;');
    const eyelet = node(mount.parentNode, 'crab-rope-eyelet', 36, 36,
      'background:' + ink + ';border:6px solid #fff9ed;box-shadow:0 0 0 6px ' + ink + ';opacity:0;z-index:6;');
    const knot = node(c.parts.body, 'crab-rope-knot', Math.max(14,width*2), 12,
      'background:' + ink + ';opacity:0;z-index:5;');
    knot.style.left = (c.width/2-Math.max(14,width*2)/2) + 'px';
    knot.style.top = '-8px';
    assembly.props.push(thread,eyelet,knot);
    [thread,eyelet,knot].forEach(e => set(e, {opacity:0}, 0));

    set(mount, {x:anchorX,y:anchorY,rotation:0}, t);
    set(thread, {x:-width/2,y:0,scaleY:start/length,opacity:1}, t);
    set(eyelet, {x:anchorX-18,y:anchorY-18,opacity:opts.showAnchor===false?0:1}, t);
    set(knot, {opacity:1}, t);
    set(c.el, {x:-c.width/2,y:start,opacity:1}, t);
    set(c.parts.rotation, {rotation:0}, t);
    set(c.parts.gait, {x:0,y:0}, t);
    if (!opts.keepPose) {
      c.view(t, 'front', 0);
      // Reset only the torso: pose('stand') would also schedule competing
      // neutral limb paints at the very same timestamp as the locked pose.
      set(c.rig, {x:0,y:0,rotation:0,scaleX:1,scaleY:1}, t);
      c.squash(t, 1, 0);
      c.legs(t, 'air', 0);
      c.claw(t, 'l', 'raised', 0);
      c.claw(t, 'r', 'raised', 0);
    }
    c.face(t, 'normal');

    // The rope and its head attachment share identical radial keyframes.
    // Only scaleY extends the thread; the actor keeps its pixel proportions.
    const lifted = Math.max(1,start-Math.min(18,start*.22));
    const radii = [
      [0, start],
      [.055, lifted],
      [.205, length+overshoot],
      [.28, length-overshoot*.24],
      [.36, length],
      [1, length]
    ];
    const radialEases = ['sine.inOut','power2.in','sine.out','sine.inOut','none'];
    for (let i=1;i<radii.length;i++) {
      const [a,r0] = radii[i-1], [b,r1] = radii[i];
      if (r0===r1) continue;
      tween(c.el, {y:r0}, {y:r1}, a,b,radialEases[i-1]);
      tween(thread, {scaleY:r0/length}, {scaleY:r1/length}, a,b,radialEases[i-1]);
    }

    // Pendulum extremes: common upper pivot, decreasing excursions, zero
    // angular speed at reversals, fastest passage across the bottom.
    const angles = [
      [0,0], [.055,-sign*Math.min(1.5,amplitude*.1)],
      [.34,sign*amplitude],
      [.51,-sign*amplitude*.55],
      [.68,sign*amplitude*.27],
      [.85,-sign*amplitude*.10],
      [1,0]
    ];
    for (let i=1;i<angles.length;i++) {
      const [a,r0] = angles[i-1], [b,r1] = angles[i];
      tween(mount,{rotation:r0},{rotation:r1},a,b,'sine.inOut');
    }
    c.face(at(.065),'surprise');
    c.face(at(.202),'blink');
    c.face(at(.237),'surprise');
    c.face(at(.32),expression);
    c.face(at(.58),'blink');
    c.face(at(.605),expression);

    // At angle zero these simultaneous coordinate changes are pixel-identical.
    // The identity mount restores world coordinates for c.moveTo after tEnd.
    set(mount,{x:0,y:0,rotation:0},end);
    set(c.el,{x:anchorX-c.width/2,y:anchorY+length},end);
    set(thread,{x:anchorX-width/2,y:anchorY,scaleY:1},end);
    if (opts.keepThread===false) [thread,eyelet,knot].forEach(e => set(e,{opacity:0},end));
    assembly.end=end;
    c.ropeSwing={end,thread,anchor:eyelet,knot,suspension:mount};
    return end;
  });
})(window);
/**
 * run-stop — planted running cycle, world-space pixel dust, sudden skid, recovery.
 * Load after assets/crab.js. Actual Crab 1.0 callback is (c,t,opts), tl is c.tl.
 *
 * c.do(.45,'run-stop',{dur:4.6,direction:'right',distance:504,slide:116});
 * opts:
 *   dur          4.4 seconds, >= 2.4; includes anticipation and full recovery.
 *   direction    'right'/'left' (also 'r'/'l', +1/-1).
 *   distance     positive parent-space pixels; default 22*c.px.
 *   slide        braking part of distance; default .23*distance, 0<slide<distance.
 *   fromX/fromY  optional absolute starting coordinates; omitted = scheduled position.
 *   dust         true; dustColor '#99846e'.
 *   finalView    'front'; any rig view accepted.
 *   finalFace    'happy'; any rig expression accepted.
 *   shadow       false; true adds a persistent, reusable pixel ground shadow.
 *
 * Owns world x, view, pose/skew, squash, legs, claws and face over [t,t+dur].
 * Leaves y unchanged unless fromY is passed. Ends at startX + signed distance.
 * Flat floor is actor y + c.height. FX are constructed once at authoring time.
 * All state changes are tl.set/to/fromTo; no callbacks, clocks or randomness.
 * Returns t+dur (Crab 1.0 c.do still returns c for chaining).
 */
(function(global){
  'use strict';
  const shadows = new WeakMap();
  const NS = 'http://www.w3.org/2000/svg';
  function positive(value, fallback, name){
    const n = value == null ? fallback : Number(value);
    if(!Number.isFinite(n) || n <= 0) throw new Error('run-stop: '+name+' must be positive');
    return n;
  }
  function sprite(parent, rows, unit, color, cls){
    const w = Math.max(...rows.map(r=>r.length)), h = rows.length;
    const e = document.createElement('div');
    e.className = cls;
    e.style.cssText = 'position:absolute;left:0;top:0;width:'+w*unit+'px;height:'+h*unit+'px;opacity:0;pointer-events:none;transform-origin:50% 100%;';
    e.setAttribute('data-layout-allow-overflow','true');
    e.setAttribute('data-layout-ignore','true');
    const svg = document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+h);
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    const p = document.createElementNS(NS,'path');
    let d='';
    rows.forEach((row,y)=>[...row].forEach((v,x)=>{if(v!=='.')d+='M'+x+' '+y+'h1v1h-1Z';}));
    p.setAttribute('d',d);p.setAttribute('fill',color);
    svg.appendChild(p);e.appendChild(svg);parent.appendChild(e);return e;
  }
  Crab.action('run-stop', function(c,t,o={}){
    const tl=c.tl, px=c.px;
    const dur=positive(o.dur,4.4,'dur');
    if(dur<2.4) throw new Error('run-stop: dur must be at least 2.4s');
    const direction=o.direction??'right';
    if(!['right','left','r','l',1,-1].includes(direction)) throw new Error('run-stop: direction must be right or left');
    const dir=['left','l',-1].includes(direction)?-1:1;
    const distance=positive(o.distance,22*px,'distance');
    const slide=positive(o.slide,distance*.23,'slide');
    if(slide>=distance*.65) throw new Error('run-stop: slide must be below .65*distance');
    const finalView=o.finalView??'front', finalFace=o.finalFace??'happy';
    if(!Crab.names.views.includes(finalView)) throw new Error('run-stop: unknown finalView');
    if(!Crab.names.expressions.includes(finalFace)) throw new Error('run-stop: unknown finalFace');
    const set=(e,v,a)=>tl.set(e,{...v,immediateRender:a===0},a);
    const to=(e,v,a,d,ease='power2.inOut')=>tl.to(e,{...v,duration:d,ease,immediateRender:false},a);
    const prep=dur*.10, travel=dur*.66, recoil=dur*.10, recover=dur*.14;
    const runDistance=distance-slide;
    // Acceleration is quadratic; cruise and braking have matching boundary velocity.
    const runDur=travel/(1+1.82*slide/runDistance);
    const brakeDur=travel-runDur;
    const accelDur=runDur*.18, velocity=runDistance/(runDur-.5*accelDur);
    const accelDistance=.5*velocity*accelDur;
    const run=t+prep, brake=run+runDur, stop=brake+brakeDur;
    const settle=stop+recoil, end=t+dur;
    const runView=dir>0?'34-r':'34-l';
    const runDelta=z=>{
      z=Math.max(0,Math.min(runDur,z));
      return z<accelDur?accelDistance*(z/accelDur)**2:accelDistance+velocity*(z-accelDur);
    };
    const clamp01=n=>Math.max(0,Math.min(1,n));
    const cycle=Math.max(.20,Math.min(.46,px*3.15/velocity));
    const support=.55;
    // Rig's diagonal views narrow the last body row; keep extreme hips inside it.
    const legBias=i=>px*(dir>0?(i===0?.85:i===3?-.75:0):(i===0?2.2:0));
    const sampleLeg=(r,i)=>{
      const offset=(i===0||i===3)?0:.5;
      const q=r/cycle+offset, phase=q-Math.floor(q), a=(Math.floor(q)-offset)*cycle;
      const stride=runDelta(a+support*cycle)-runDelta(a);
      if(phase<support) return {x:legBias(i)+dir*(stride*.5-(runDelta(r)-runDelta(a))),y:0,rotation:0};
      const u=clamp01((phase-support)/(1-support)), smooth=u*u*(3-2*u);
      const next=runDelta(a+cycle+support*cycle)-runDelta(a+cycle);
      return {x:legBias(i)+dir*(-stride*.5+(stride+next)*.5*smooth),y:-px*1.9*Math.sin(Math.PI*u),rotation:(i<2?-1:1)*10*Math.sin(Math.PI*u)};
    };

    ['fromX','fromY'].forEach(key=>{
      if(o[key]!=null){
        if(!Number.isFinite(Number(o[key]))) throw new Error('run-stop: '+key+' must be finite');
        set(c.el,{[key==='fromX'?'x':'y']:Number(o[key])},t);
      }
    });
    c.pose(t,'stand',0); c.rotate(t,0,0);
    set(c.parts.gait,{x:0,y:0},t);
    set(c.rig,{skewX:0},t);
    c.view(t,runView,prep*.72);
    c.face(t,'normal');
    c.claw(t,'l','grip',prep*.35);c.claw(t,'r','grip',prep*.35);
    c.squash(t,.82,prep*.60);
    to(c.rig,{skewX:dir*5},t,prep*.60);
    c.parts.legs.forEach((leg,i)=>to(leg,{x:legBias(i)},t+prep*.72,prep*.28));
    c.squash(t+prep*.60,1.04,prep*.40);
    to(c.rig,{skewX:-dir*8},t+prep*.60,prep*.40);

    // World travel is relative, so this action also composes after earlier moves.
    to(c.el,{x:'+='+dir*accelDistance},run,accelDur,'power1.in');
    to(c.el,{x:'+='+dir*(runDistance-accelDistance)},run+accelDur,runDur-accelDur,'none');
    to(c.el,{x:'+='+dir*slide},brake,brakeDur,'power1.out');
    c.face(run,'angry');
    c.legs(run,'stand',0);
    const n=Math.ceil(runDur*30), dt=runDur/n;
    c.parts.legs.forEach((leg,i)=>{
      let wasContact=null;
      for(let k=0;k<=n;k++){
        const r=k*dt, q=r/cycle+((i===0||i===3)?0:.5);
        const contact=(q-Math.floor(q))<support;
        if(contact!==wasContact){
          Object.entries(c.parts.legSprites[i]).forEach(([name,node])=>set(node,{opacity:name===(contact?'stand':'run')?1:0},run+r));
          wasContact=contact;
        }
        if(k===0)set(leg,sampleLeg(0,i),run);
        else to(leg,sampleLeg(r,i),run+(k-1)*dt,dt,'none');
      }
    });
    // Arms counter-swing; squash is rooted at the floor, keeping supports grounded.
    c.claw(run,'l','grip',0);c.claw(run,'r','grip',0);
    const halves=Math.ceil(runDur/(cycle*.5)), half=runDur/halves;
    for(let k=0;k<halves;k++){
      const a=run+k*half, odd=k%2;
      to(c.parts.claws.l,{y:-(odd?1:2.2)*px,x:dir*(odd?.35:-.25)*px,rotation:odd?-12:12},a,half,'sine.inOut');
      to(c.parts.claws.r,{y:-(odd?2.2:1)*px,x:dir*(odd?-.25:.35)*px,rotation:odd?12:-12},a,half,'sine.inOut');
      c.squash(a,odd?1.025:.965,half);
    }

    // Panic, feet forward, torso back: only this clearly braced phase slides.
    c.face(brake,'surprise');
    c.legs(brake,'stand',.06);
    c.claw(brake,'l','open',.10);c.claw(brake,'r','open',.10);
    c.squash(brake,.86,.12);
    to(c.rig,{skewX:dir*17},brake,.15,'power2.out');
    c.parts.legs.forEach((leg,i)=>{
      const x=dir<0&&i===0?1.8*px:dir>0&&i===3?-.20*px:legBias(i)+dir*(1.15+(i%2)*.20)*px;
      to(leg,{x,y:0,rotation:0},brake+.06,.09,'power2.out');
    });
    to(c.parts.claws.l,{x:dir*.6*px,y:-2.6*px,rotation:-14},brake+.10,.11);
    to(c.parts.claws.r,{x:dir*.6*px,y:-2.6*px,rotation:14},brake+.10,.11);
    c.squash(brake+brakeDur*.55,.91,brakeDur*.45);
    c.face(stop-.06,'blink');
    c.face(stop+.07,'surprise');
    // Torso overshoots forward after the soles have stopped, then rocks back.
    to(c.rig,{skewX:-dir*7},stop,recoil*.48,'power2.out');
    c.squash(stop,1.035,recoil*.48);
    to(c.rig,{skewX:dir*3},stop+recoil*.48,recoil*.52,'sine.inOut');
    c.squash(stop+recoil*.48,.985,recoil*.52);
    c.face(stop+recoil*.62,'tired');

    // One visible corrective shuffle under the final turn, then a clean stance.
    c.view(settle,finalView,recover*.62);
    c.parts.legSprites.forEach(sprites=>Object.entries(sprites).forEach(([name,node])=>set(node,{opacity:name==='stand'?1:0},settle)));
    c.parts.legs.forEach((leg,i)=>{
      const a=settle+(i%2)*recover*.22;
      to(leg,{x:legBias(i),y:-px,rotation:0},a,recover*.20,'power1.out');
      to(leg,{x:0,y:0,rotation:0},a+recover*.20,recover*.20,'power1.in');
    });
    c.claw(settle,'l','grip',recover*.24);c.claw(settle,'r','grip',recover*.24);
    to(c.rig,{skewX:0},settle,recover*.62);
    c.squash(settle,1,recover*.62);
    c.pose(settle+recover*.66,'stand',recover*.34);
    c.face(settle+recover*.68,finalFace);

    if(o.shadow){
      let shadow=shadows.get(c.el);
      if(!shadow){
        shadow=sprite(c.el,['..##########..','##############','..##########..'],px,'#3e3831','run-stop-shadow');
        shadow.style.left=3*px+'px';shadow.style.top=c.height-px*.4+'px';
        shadow.style.height=px*.65+'px';shadow.style.zIndex='-2';
        shadows.set(c.el,shadow);
      }
      set(shadow,{opacity:.10},t);
      to(shadow,{scaleX:1.10,opacity:.15},brake,.15);
      to(shadow,{scaleX:1,opacity:.10},settle,recover*.62);
    }
    if(o.dust!==false){
      // Inverse travel cancels actor movement. Born dust stays in world space.
      const field=document.createElement('div');
      field.className='run-stop-worldfx';
      field.style.cssText='position:absolute;left:0;top:0;width:'+c.width+'px;height:'+c.height+'px;z-index:-1;opacity:0;pointer-events:none;overflow:visible;';
      field.setAttribute('data-layout-allow-overflow','true');
      field.setAttribute('data-layout-ignore','true');c.el.appendChild(field);
      set(field,{opacity:1,x:0},t);
      to(field,{x:-dir*accelDistance},run,accelDur,'power1.in');
      to(field,{x:-dir*runDistance},run+accelDur,runDur-accelDur,'none');
      to(field,{x:-dir*distance},brake,brakeDur,'power1.out');
      const color=o.dustColor??'#99846e';
      // Two short scratches draw under the braced soles along the skid distance.
      for(let j=0;j<2;j++){
        const mark=sprite(field,['#'],1,color,'run-stop-skid');
        mark.style.width=slide+px*.7+'px';mark.style.height=px*.14+'px';
        mark.style.transformOrigin=dir>0?'0% 50%':'100% 50%';
        const foot=(dir>0?6.8+j*4:13.2-j*4)*px;
        set(mark,{x:(dir>0?runDistance:-distance)+foot,y:c.height-px*(.10+j*.19),scaleX:0,opacity:0},0);
        set(mark,{opacity:.38},brake);
        to(mark,{scaleX:1},brake,brakeDur,'power1.out');
        to(mark,{opacity:0},stop+recoil*.25,recoil*.75+recover,'power1.out');
      }
      const puff=(birth,delta,localX,big,index)=>{
        const unit=px*(big?.82:.36), life=dur*(big?.18:.105);
        const e=sprite(field,['...##...','..####..','.######.','########','.######.'],unit,color,'run-stop-dust');
        const x=dir*delta+localX-4*unit, y=c.height-5*unit;
        set(e,{x,y,scaleX:.55,scaleY:.55,opacity:0},0);
        tl.fromTo(e,{x,y,scaleX:.55,scaleY:.55,opacity:0},{x:x-dir*px*(big?2.2:1),y:y-px*(big?1.2:.7),scaleX:1,scaleY:1,opacity:big?.70:.43,duration:life*.28,ease:'power2.out',immediateRender:false},birth);
        to(e,{x:x-dir*px*(big?4.2:2.4),y:y-px*(big?2.4:1.5),scaleX:1.32,scaleY:1.15,opacity:0},birth+life*.28,life*.72,'power1.out');
        if(big)for(let j=0;j<3;j++){
          const chip=sprite(field,['#'],px*.26,color,'run-stop-grit');
          const cx=dir*delta+localX+(j-1)*px*.55;
          set(chip,{x:cx,y:c.height-px*.25,opacity:0},0);
          set(chip,{opacity:.7},birth);
          to(chip,{x:cx-dir*px*(1.5+j*.6),y:c.height-px*(.8+j*.32),rotation:(index+j)%2?30:-30},birth,life*.38,'power1.out');
          to(chip,{x:cx-dir*px*(2+j*.8),y:c.height-px*.22,opacity:0,rotation:0},birth+life*.38,life*.62,'power1.in');
        }
      };
      for(let r=cycle*.55,i=0;r<runDur-.08;r+=cycle*.5,i++){
        const foot=dir>0?6*px:14*px;
        puff(run+r,runDelta(r),foot,false,i);
      }
      [0,.19,.40,.64].forEach((u,i)=>{
        const delta=runDistance+slide*(1-(1-u)**2);
        puff(brake+brakeDur*u,delta,(dir>0?5.8:14.2)*px,true,i);
      });
      set(field,{opacity:0},end);
    }
    return end;
  });
})(window);
/**
 * sad-fail — hopeful pause / red error / deflate / sweat / heavy sigh / recover.
 * Load after local gsap.min.js and crab.js.
 * c.do(t, 'sad-fail', {dur:4.6, side:'r', errorColor:'#c53d4c',
 *                    sweat:true, breath:true, intensity:1, recover:true});
 *
 * dur: >= 2 seconds; recommended 3.5–5.5. side: l/r, breath and sweat side.
 * intensity: 0.6–1.35. recover:false holds the sad pose after the end.
 * Owns: front view, face, pose, body/eyes, both claws and legs for the interval.
 * Does not move the host; all four feet remain planted. Start from a free stand
 * without held props. Art is built once per invocation; all playback is on tl.
 *
 * Crab 1.0 calls actions as (c,t,opts), not (tl,c,t,opts). This adapter supports
 * both signatures, returns t+dur; c.do itself still returns c (rig contract).
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  function pixel(parent, name, rows, unit, ink, left, top) {
    const e = document.createElement('div');
    e.className = 'crab-sad-fail-fx crab-sad-fail-' + name;
    e.style.cssText = 'position:absolute;left:' + left + 'px;top:' + top +
      'px;width:' + Math.max(...rows.map(r => r.length))*unit +
      'px;height:' + rows.length*unit + 'px;overflow:visible;opacity:0;pointer-events:none;z-index:8;';
    e.setAttribute('data-layout-allow-overflow', 'true');
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + Math.max(...rows.map(r => r.length)) + ' ' + rows.length);
    svg.setAttribute('width', '100%'); svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible';
    const paths = {};
    rows.forEach((row, y) => [...row].forEach((key, x) => {
      if (key === '.') return;
      paths[key] = (paths[key] || '') + 'M' + x + ' ' + y + 'h1v1h-1Z';
    }));
    Object.keys(paths).forEach(key => {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', paths[key]); path.setAttribute('fill', ink[key]);
      svg.appendChild(path);
    });
    e.appendChild(svg); parent.appendChild(e); return e;
  }

  global.Crab.action('sad-fail', function (tlOrCrab, crabOrTime, timeOrOpts, opts) {
    const legacy = !!tlOrCrab.parts;
    const c = legacy ? tlOrCrab : crabOrTime;
    const tl = legacy ? c.tl : tlOrCrab;
    const t = legacy ? crabOrTime : timeOrOpts;
    const o = (legacy ? timeOrOpts : opts) || {};
    const d = o.dur == null ? 4.6 : Number(o.dur);
    if (!Number.isFinite(d) || d < 2) throw new Error('sad-fail: dur must be >= 2 seconds');
    const side = o.side || 'r';
    if (!['l', 'r'].includes(side)) throw new Error('sad-fail: side must be l or r');
    const rawIntensity = o.intensity == null ? 1 : Number(o.intensity);
    if (!Number.isFinite(rawIntensity)) throw new Error('sad-fail: intensity must be finite');
    const a = Math.max(.6, Math.min(1.35, rawIntensity));
    const s = side === 'r' ? 1 : -1, p = c.px;
    const end = t + d, at = u => t + u*d;
    const set = (el, v, u) => tl.set(el, {...v, immediateRender:at(u) === 0}, at(u));
    const tween = (el, from, to, u, len, ease='power2.inOut') =>
      tl.fromTo(el, from, {...to, duration:len*d, ease, immediateRender:false}, at(u));
    // Earlier sticky invocations are cleanly taken over at this action's start.
    const oldFx = [...c.el.querySelectorAll('.crab-sad-fail-fx')];
    if (oldFx.length) set(oldFx, {opacity:0}, 0);

    const badge = document.createElement('div');
    badge.className = 'crab-sad-fail-fx crab-sad-fail-error';
    badge.style.cssText = 'position:absolute;left:' + 6*p + 'px;top:' + (-10*p) +
      'px;width:' + 8*p + 'px;height:' + 8*p +
      'px;background:#fff0ef;border:' + .22*p + 'px solid #f0c4c6;box-shadow:' +
      .35*p + 'px ' + .35*p + 'px 0 #e5d8d3;opacity:0;z-index:10;transform-origin:50% 65%;';
    badge.setAttribute('data-layout-allow-overflow', 'true');
    c.el.appendChild(badge);
    const cross = pixel(badge, 'cross', [
      'rr.....rr','rrr...rrr','.rrr.rrr.','..rrrrr..','...rrr...',
      '..rrrrr..','.rrr.rrr.','rrr...rrr','rr.....rr'
    ], .62*p, {r:o.errorColor || '#c53d4c'}, .99*p, .99*p);
    cross.style.opacity = '1';

    const frown = pixel(c.parts.body, 'frown',
      ['.kkkkk.','kk...kk','k.....k'], .5*p, {k:'#24232c'}, 8.25*p, 6.6*p);
    const mouth = pixel(c.parts.body, 'sigh-mouth',
      ['.kk.','kkkk','.kk.'], .5*p, {k:'#24232c'}, 9*p, 6.6*p);
    const drop = pixel(c.parts.body, 'sweat',
      ['..b..','..b..','.bbb.','.bwb.','bbwwb','bbwwb','.bbb.'],
      .46*p, {b:'#3f98ca',w:'#d7f3fa'}, (side === 'r' ? 17.4 : .2)*p, -.9*p);
    const airBase = ['...aa....','..awwa.aa','aaawwwawa','.awwwwwwa','..aaaaaa.'];
    const airRows = side === 'r' ? airBase : airBase.map(row => [...row].reverse().join(''));
    const breathA = pixel(c.parts.body, 'breath-a', airRows, .33*p,
      {a:'#78949f',w:'#f1faf8'}, (side === 'r' ? 11.8 : 8.2-9*.33)*p, 6.9*p);
    const breathB = pixel(c.parts.body, 'breath-b', ['.aa.','awwa','awwa','.aa.'],
      .30*p, {a:'#78949f',w:'#f1faf8'}, (side === 'r' ? 11.5 : 8.5-4*.30)*p, 7.1*p);
    const fx = [badge, frown, mouth, drop, breathA, breathB];
    tl.set(fx, {opacity:0, x:0, y:0, scale:1, rotation:0, immediateRender:true}, 0);
    set(badge, {scale:.2, y:1.2*p}, 0);
    set(drop, {scale:.1}, 0);

    c.view(t, 'front', 0).pose(t, 'stand', 0).face(t, 'happy');
    set(c.parts.body, {x:0, y:0, scaleX:1, scaleY:1, rotation:0, transformOrigin:'50% 0%'}, 0);
    set(c.parts.eyes, {x:0,y:0}, 0);
    // Feet/leg-layout never translate: body squash is hinged at the leg roots.
    const body = c.parts.body;
    const pose = k => ({y:12*(1-k)*p, scaleY:k, scaleX:1+Math.max(0,1-k)*.27});
    const neutral = pose(1), hope = pose(1+.03*a), shock = pose(1+.07*a);
    const sad = pose(1-.16*a), inhale = pose(1-.105*a), exhale = pose(1-.235*a);
    tween(body, neutral, hope, 0, .10, 'power2.out');
    c.claw(at(.015), 'l', 'raised', .085*d);
    c.claw(at(.035), 'r', 'raised', .085*d);

    // The error arrives ahead of the reaction: notice, freeze, then lose weight.
    set(badge, {opacity:1}, .13);
    tween(badge, {scale:.2,y:1.2*p,rotation:-7*s},
      {scale:1,y:0,rotation:0}, .13, .075, 'back.out(1.3)');
    c.face(at(.17), 'surprise');
    tween(body, hope, shock, .17, .035, 'power2.out');
    c.claw(at(.17), 'l', 'open', .035*d);
    c.claw(at(.18), 'r', 'open', .035*d);
    c.face(at(.25), 'blink');
    c.face(at(.285), 'tired');
    tween(body, shock, sad, .265, .15, 'power3.inOut');
    tween(c.parts.eyes, {y:0}, {y:.4*a*p}, .285, .12);
    set(frown, {opacity:1}, .285);

    // Claws fall AFTER the torso starts sinking; each settles once, heavily.
    ['l','r'].forEach((claw, i) => {
      const u = .29 + i*.027;
      c.claw(at(u), claw, 'down', .07*d);
      tween(c.parts.claws[claw], {x:0,y:0,rotation:0},
        {x:0,y:1.7*a*p,rotation:(claw==='l'?-1:1)*5*a}, u+.07, .07, 'power2.in');
      tween(c.parts.claws[claw], {x:0,y:1.7*a*p,rotation:(claw==='l'?-1:1)*5*a},
        {x:0,y:1.45*a*p,rotation:(claw==='l'?-1:1)*3*a}, u+.14, .035, 'power2.out');
    });
    if (o.sweat !== false) {
      set(drop, {opacity:1}, .39);
      tween(drop, {scale:.1,y:0,x:0}, {scale:1,y:0,x:0}, .39, .07, 'back.out(1.2)');
      tween(drop, {scale:1,y:0,x:0}, {scale:1,y:1.7*a*p,x:.2*s*p}, .46, .19, 'power1.in');
      tween(drop, {opacity:1,y:1.7*a*p}, {opacity:0,y:2.3*a*p}, .65, .065, 'power2.in');
    }

    // One visible inhale, then a longer release. Air is punctuation, no text.
    tween(body, sad, inhale, .47, .09, 'power2.inOut');
    c.face(at(.555), 'closed');
    set(frown, {opacity:0}, .555); set(mouth, {opacity:1}, .555);
    tween(body, inhale, exhale, .56, .15, 'power2.out');
    if (o.breath !== false) {
      set(breathA, {opacity:.9}, .575);
      tween(breathA, {x:0,y:0,scale:.3}, {x:s*8.2*p,y:0,scale:1.55}, .575, .065, 'power2.out');
      tween(breathA, {x:s*8.2*p,y:0,scale:1.55}, {x:s*10.5*p,y:-.6*p,scale:1.8}, .64, .095, 'power1.out');
      tween(breathA, {opacity:.9}, {opacity:0}, .67, .065, 'power1.in');
      set(breathB, {opacity:.8}, .605);
      tween(breathB, {x:0,y:0,scale:.3}, {x:s*8.4*p,y:0,scale:1.25}, .605, .075, 'power2.out');
      tween(breathB, {x:s*8.4*p,y:0,scale:1.25}, {x:s*9.8*p,y:-.25*p,scale:1.4}, .68, .065, 'power1.out');
      tween(breathB, {opacity:.8}, {opacity:0}, .68, .065, 'power1.in');
    }
    set(mouth, {opacity:0}, .725); set(frown, {opacity:1}, .725);
    c.face(at(.725), 'tired');
    tween(body, exhale, sad, .725, .07, 'power2.out');

    if (o.recover !== false) {
      // Slow recovery, never a victory bounce. Finish neutral for the next action.
      tween(badge, {opacity:1,scale:1,y:0}, {opacity:0,scale:.85,y:-.5*p}, .825, .10, 'power2.in');
      tween(body, sad, neutral, .83, .15, 'power2.inOut');
      tween(c.parts.eyes, {y:.4*a*p}, {y:0}, .83, .15);
      ['l','r'].forEach(claw => {
        tween(c.parts.claws[claw],
          {x:0,y:1.45*a*p,rotation:(claw==='l'?-1:1)*3*a},
          {x:0,y:0,rotation:0}, .85, .13);
      });
      set(frown, {opacity:0}, .91); c.face(at(.91), 'blink');
      c.face(at(.95), 'normal');
      c.pose(end, 'stand', 0);
      set(body, {...neutral,x:0,rotation:0,transformOrigin:'50% 50%'}, 1);
      set(c.parts.eyes, {x:0,y:0}, 1);
      set(fx, {opacity:0}, 1);
    }
    return end;
  });
})(window);
/**
 * scan-look — looking through alternatives with a completely stationary head.
 *
 * Load after gsap.min.js and crab.js:
 *   c.do(t, 'scan-look', {dur:4.4, first:'r', amount:1, blink:true, sockets:true});
 *
 * opts:
 *   dur      seconds, >= 1.2 (default 4.4).
 *   first    'r' or 'l', screen direction of the first look (default 'r').
 *   amount   pupil excursion in rig pixels, 0.4..1 (default 1).
 *   blink    preparatory and thinking blinks (default true).
 *   sockets  show cream eye whites while scanning (default true).
 *
 * Owns ONLY the normal expression and its eye sprites during [t,t+dur].
 * Does not touch actor position, body/head, limbs, pose, squash, props or view.
 * Best read from front; 34 and side are supported, back has no visible eyes.
 * Finishes with the original normal eyes, centred. Call in chronological order.
 *
 * Crab 1.0 invokes actions as (c,t,opts), despite the four-argument brief.
 * The registered function accepts BOTH (c,t,opts) and (tl,c,t,opts), returning tEnd.
 * c.do() itself returns c (the unmodified rig's contract).
 *
 * All DOM is built once while authoring. All visible changes are on supplied tl.
 * Repeated calls reuse one cached eye layer per actor. No clocks or callbacks.
 */
(function (global) {
  'use strict';
  const cache = new WeakMap();
  const layouts = {
    front:[[3,1],[13,1]],
    '34-r':[[9,1],[14,.75]],
    'side-r':[[10,1]],
    back:[],
    'side-l':[[6,1]],
    '34-l':[[2,.75],[7,1]]
  };

  function makeEyes(c, tl) {
    if (cache.has(c)) return cache.get(c);
    const state = {layers:[], whites:[], sockets:[], pupils:[], native:[]};
    Object.keys(layouts).forEach(view => {
      const face = c.parts.faceSprites[view].normal;
      Array.from(face.children).forEach(child => {
        if (child.classList.contains('crab-eye-0') ||
            child.classList.contains('crab-eye-1')) state.native.push(child);
      });
      const layer = document.createElement('div');
      layer.className = 'crab-scan-look-layer';
      layer.style.cssText = 'position:absolute;inset:0;opacity:0;pointer-events:none;';
      face.appendChild(layer);
      state.layers.push(layer);
      layouts[view].forEach(([gx,s],i) => {
        const px = c.px*s;
        const socket = document.createElement('div');
        socket.className = 'crab-scan-look-socket';
        socket.setAttribute('data-layout-ignore','true');
        socket.style.cssText = 'position:absolute;left:'+(gx*c.px)+'px;top:'+
          ((3-s)*c.px)+'px;width:'+(4*px)+'px;height:'+(2*px)+
          'px;overflow:hidden;transform-origin:50% 50%;';
        const white = document.createElement('div');
        white.className = 'crab-scan-look-white';
        white.style.cssText = 'position:absolute;inset:0;background:#fff8e8;opacity:0;';
        const pupil = document.createElement('div');
        pupil.className = 'crab-scan-look-pupil';
        pupil.style.cssText = 'position:absolute;left:'+px+'px;top:0;width:'+
          (2*px)+'px;height:'+(2*px)+'px;background:#24232c;';
        socket.appendChild(white);
        socket.appendChild(pupil);
        layer.appendChild(socket);
        state.sockets.push(socket);
        state.whites.push(white);
        state.pupils.push({el:pupil, unit:px, index:i});
      });
    });
    tl.set(state.layers,{opacity:0},0);
    tl.set(state.whites,{opacity:0},0);
    tl.set(state.native,{opacity:1},0);
    tl.set(state.sockets,{scaleY:1},0);
    tl.set(state.pupils.map(p=>p.el),{x:0,y:0},0);
    cache.set(c,state);
    return state;
  }

  global.Crab.action('scan-look', (tl,c,t,opts={}) => {
    // Compatibility with the actual Crab 1.0 scheduler.
    if (tl && tl.parts && tl.tl) {
      const actor = tl;
      opts = t || {};
      t = c;
      c = actor;
      tl = actor.tl;
    }
    const dur = opts.dur ?? 4.4;
    const first = opts.first ?? 'r';
    const amount = opts.amount ?? 1;
    if (!Number.isFinite(t) || t < 0) throw new Error('scan-look: t must be >= 0');
    if (!Number.isFinite(dur) || dur < 1.2) throw new Error('scan-look: dur must be >= 1.2');
    if (!['l','r'].includes(first)) throw new Error('scan-look: first must be l or r');
    if (!Number.isFinite(amount) || amount < .4 || amount > 1)
      throw new Error('scan-look: amount must be in 0.4..1');
    const sign = first === 'r' ? 1 : -1;
    const eyes = makeEyes(c,tl);
    const at = q => t+q*dur;
    const set = (target,vars,q) => tl.set(target,{...vars,immediateRender:false},at(q));
    const tween = (target,from,to,q,length,ease='power2.out') =>
      tl.fromTo(target,from,{...to,duration:length*dur,ease,immediateRender:false},at(q));
    const gaze = (from,to,q,length,ease='power3.out') => {
      eyes.pupils.forEach(p => tween(p.el,
        {x:from*sign*amount*p.unit},
        {x:to*sign*amount*p.unit,snap:{x:1}},
        q,length,ease));
    };
    const blink = (q,close=.018,open=.025) => {
      tween(eyes.sockets,{scaleY:1},{scaleY:.12},q,close,'power2.in');
      tween(eyes.sockets,{scaleY:.12},{scaleY:1},q+close+.012,open,'power2.out');
    };

    c.face(t,'normal');
    set(eyes.native,{opacity:0},0);
    set(eyes.layers,{opacity:1},0);
    set(eyes.sockets,{scaleY:1},0);
    set(eyes.pupils.map(p=>p.el),{x:0,y:0},0);
    set(eyes.whites,{opacity:0},0);

    // Preparation: eyes open to reveal fixed cream sockets; body does not budge.
    if (opts.sockets !== false)
      tween(eyes.whites,{opacity:0},{opacity:1},.015,.025,'none');
    if (opts.blink !== false) blink(.045);

    // Tiny counter-move, fast saccade, soft recoil, then a meaningful reading hold.
    gaze(0,-.16,.125,.03,'power2.in');
    gaze(-.16,1,.155,.04);
    gaze(1,.82,.195,.025);
    // The long reverse movement makes the left/right comparison unmistakable.
    gaze(.82,-1,.365,.055);
    gaze(-1,-.82,.420,.03);
    // Recheck the first alternative, as if it might actually be the better one.
    if (opts.blink !== false) blink(.595,.016,.026);
    gaze(-.82,.92,.650,.045);
    gaze(.92,.84,.695,.025);
    // A last indecisive glance and the return. Holds are intentionally unequal.
    gaze(.84,-.55,.815,.035);
    gaze(-.55,0,.865,.045,'power2.inOut');
    if (opts.blink !== false) blink(.925,.013,.020);

    // Centre first, hide only the eye whites, then reveal identical native eyes.
    tween(eyes.whites,{opacity:opts.sockets === false ? 0 : 1},
      {opacity:0},.965,.035,'none');
    set(eyes.layers,{opacity:0},1);
    set(eyes.native,{opacity:1},1);
    set(eyes.sockets,{scaleY:1},1);
    return t+dur;
  });
})(window);
/**
 * sit-laptop — front-facing Claude sits behind a foreground pixel laptop.
 * Load after assets/crab.js. c.do(t, 'sit-laptop', opts).
 *
 * opts:
 *   dur: 2.2 seconds, finite >= .6 (whole action, including settling and taps).
 *   laptopColor: '#b8c3d7', CSS color for the back of the lid.
 *   logoColor: '#687798', CSS color for the small pixel badge.
 *   typing: true. False = an unhurried seated hold.
 *   taps: 4, integer 0..8. Alternating claw taps; no world translation.
 *   expression: 'happy', any Crab.names.expressions value for the final face.
 *
 * Entry: standing, front, empty claws, neutral world rotation.
 * Exit: sitting behind the open laptop. Elastic offsets return to seated rest.
 * Owns view, pose, legs, claws, face, squash and rotation during [t,t+dur].
 * Laptop lives in c.el OUTSIDE the pose hierarchy, at z-index 20.
 * c.parts.sitLaptop exposes {el,lid,base,badge} for subsequent authored tweens.
 * Node creation happens at authoring time; all visible changes are on tl.
 * Return value is t+dur. Crab 1.0 c.do itself returns c and discards this value.
 * The callback accepts both Crab 1.0 (c,t,opts) and (tl,c,t,opts) dispatch.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  function box(parent, name, x, y, w, h) {
    const el = document.createElement('div');
    el.className = 'crab-sit-laptop-' + name;
    el.style.cssText = 'position:absolute;left:' + x + 'px;top:' + y +
      'px;width:' + w + 'px;height:' + h + 'px;pointer-events:none;overflow:visible;';
    el.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(el);
    return el;
  }
  function pixels(parent, w, h, rects) {
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.cssText = 'display:block;overflow:visible;shape-rendering:crispEdges;';
    rects.forEach(([x,y,rw,rh,fill]) => {
      const r = document.createElementNS(NS, 'rect');
      r.setAttribute('x', x); r.setAttribute('y', y);
      r.setAttribute('width', rw); r.setAttribute('height', rh);
      r.setAttribute('fill', fill); svg.appendChild(r);
    });
    parent.appendChild(svg);
    return svg;
  }
  function makeLaptop(c, tl, o) {
    const p = c.px, ink = '#343d55';
    const el = box(c.el, 'root', 0, 0, c.width, c.height);
    el.style.zIndex = '20';
    el.style.opacity = '0';
    el.style.color = o.laptopColor || '#b8c3d7';
    const lid = box(el, 'lid', -2*p, 9*p, 24*p, 9*p);
    lid.style.transformOrigin = '50% 100%';
    pixels(lid, 24, 9, [
      [1,0,22,9,ink], [0,1,24,7,ink],
      [1,1,22,7,'currentColor'],
      [2,1,20,1,'#e3e9f4'], [1,2,1,5,'#d1dbed'],
      [22,2,1,5,'#8796b4'], [2,7,20,1,'#8796b4']
    ]);
    const badge = box(lid, 'badge', 10*p, 3*p, 4*p, 3*p);
    badge.style.color = o.logoColor || '#687798';
    pixels(badge,4,3,[
      [0,0,1,1,'currentColor'], [3,0,1,1,'currentColor'],
      [0,1,4,1,'currentColor'], [1,2,2,1,'currentColor']
    ]);
    const base = box(el, 'base', -3*p, 17.9*p, 26*p, 1.6*p);
    pixels(base,26,1.6,[
      [0,0,26,.75,'#dce4f0'], [1,.75,24,.85,ink],
      [9,0,8,.5,'#8796b4']
    ]);
    tl.set(el,{opacity:0},0);
    tl.set(lid,{scaleY:.04},0);
    return {el,lid,base,badge};
  }
  global.Crab.action('sit-laptop', (tl, c, t, opts = {}) => {
    // Current rig uses fn(api,t,opt); support the requested four-argument form.
    if (tl && tl.tl && typeof c === 'number') {
      opts = t || {}; t = c; c = tl; tl = c.tl;
    }
    const o = opts || {};
    const d = o.dur ?? 2.2;
    if (!Number.isFinite(d) || d < .6) throw new Error('sit-laptop: dur must be >= .6');
    if (!Number.isFinite(t) || t < 0) throw new Error('sit-laptop: invalid start time');
    const p = c.px, at = n => t + n*d;
    const expression = o.expression || 'happy';
    if (!Crab.names.expressions.includes(expression)) throw new Error('sit-laptop: invalid expression');
    const taps = o.typing === false ? 0 :
      clamp(Number.isFinite(o.taps) ? Math.round(o.taps) : 4, 0, 8);
    const lap = c.parts.sitLaptop || (c.parts.sitLaptop = makeLaptop(c,tl,o));
    const ft = (el, from, to, start, len, ease = 'power2.inOut') =>
      tl.fromTo(el, from, {...to,duration:len*d,ease,immediateRender:false},at(start));
    // Object geometry is relative to the actor, without moving its world host.
    tl.set(lap.el,{opacity:0,scale:1,color:o.laptopColor || '#b8c3d7',
      transformOrigin:'50% 121.875%'},t);
    tl.set(lap.badge,{color:o.logoColor || '#687798'},t);
    tl.set(lap.lid,{scaleY:.04},t);
    c.view(t,'front',0).pose(t,'stand',0).rotate(t,0,0).face(t,'normal');
    c.squash(t,.965,d*.08).squash(at(.08),1.018,d*.08)
      .squash(at(.16),1,d*.10);
    c.face(at(.045),'blink').face(at(.095),'normal');
    c.claw(at(.10),'l','raised',d*.14);
    c.claw(at(.14),'r','raised',d*.14);
    // Base arrives first; the opaque lid opens from its fixed lower hinge.
    tl.set(lap.el,{opacity:1},at(.16));
    ft(lap.base,{y:1.1*p},{y:0},.16,.14,'back.out(1.25)');
    ft(lap.lid,{scaleY:.04},{scaleY:1.025},.22,.31,'power2.inOut');
    ft(lap.lid,{scaleY:1.025},{scaleY:1},.53,.12,'power2.out');
    // Fold the feet as the lid reaches them, preserving initial floor contact.
    c.legs(at(.35),'crouch',d*.05);
    c.legs(at(.40),'sit',d*.13);
    ft(c.rig,{x:0,y:0,scaleX:1,scaleY:1,rotation:0},
      {x:0,y:2.5*p,scaleX:1.015,scaleY:.84,rotation:0},.28,.24,'power2.in');
    ft(c.rig,{y:2.5*p,scaleX:1.015,scaleY:.84},
      {y:1.65*p,scaleX:1,scaleY:.90},.52,.08,'power2.out');
    ft(c.rig,{y:1.65*p,scaleX:1,scaleY:.90},
      {y:2*p,scaleX:1,scaleY:.86},.60,.12,'power2.inOut');
    // Change the prebuilt claw art at the same joint, then lower to the rim.
    ['l','r'].forEach(side => {
      const sign = side === 'l' ? -1 : 1;
      Object.entries(c.parts.clawSprites[side]).forEach(([name,node]) =>
        tl.set(node,{opacity:name === 'grip' ? 1 : 0},at(.34)));
      tl.set(c.parts.clawArms[side],{opacity:0},at(.34));
      ft(c.parts.claws[side],{x:0,y:-4*p,rotation:sign*12},
        {x:-sign*1*p,y:-2.4*p,rotation:sign*6},.34,.20);
      tl.set(c.anchors[side],{x:0,y:-p},at(.34));
    });
    c.face(at(.49),'closed').face(at(.62),expression);
    // Small alternating taps keep the head and upper pincers above the screen.
    for (let i=0;i<taps;i++) {
      const start = .73 + i*(.23/taps), len = .23/taps;
      const side = i%2 ? 'r' : 'l', sign = side==='l' ? -1 : 1;
      const claw = c.parts.claws[side];
      ft(claw,{x:-sign*1*p,y:-2.4*p,rotation:sign*6},
        {x:-sign*1*p,y:-2.08*p,rotation:sign*4},start,len*.35,'power1.in');
      ft(claw,{x:-sign*1*p,y:-2.08*p,rotation:sign*4},
        {x:-sign*1*p,y:-2.4*p,rotation:sign*6},start+len*.35,len*.65,'power2.out');
    }
    c.face(at(.88),'blink').face(at(.925),expression);
    return t+d;
  });
})(window);
/**
 * SKATEBOARD — two foot pushes, a tail-pop ollie, landing, proud recovery.
 * Load after GSAP and crab.js. No CSS/dependencies, timers, callbacks or randomness.
 *
 * c.do(t, 'skateboard', {
 *   dur:4.8, direction:'right', distance:14*c.px, jumpHeight:8*c.px,
 *   x:90, y:920, boardColor:'#a874d8', wheelColor:'#24232c',
 *   endView:'front', text:''
 * });
 *
 * x/y = actor HOST top-left at action start, NOT the ground. Ground = y + 22*px.
 * For a freshly created actor x/y default to its initialized GSAP position.
 * If earlier queued moves change that position, supply x/y explicitly.
 * End: x + signed distance, original y; neutral rig, happy face, feet on board.
 * Keep this action exclusive on el/view/face/rotation/squash/claws/legs.
 * Scene must leave room for the full travel, jump and 22px-grid prop height.
 *
 * This rig's real extension ABI is (c,t,opts), rather than (tl,c,t,opts).
 * The small registration adapter below calls the four-argument implementation.
 * Implementation returns tEnd; existing c.do intentionally returns c for chaining.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const palette = {coral:'#d97757', blue:'#5a91e5', purple:'#a462d6',
    green:'#54be78', yellow:'#e9ba4c', red:'#e25b64', teal:'#48c1b7', pink:'#df75ae'};
  function number(value, fallback, min, max, label) {
    const n = value == null ? fallback : Number(value);
    if (!Number.isFinite(n) || n < min || n > max) {
      throw new Error('skateboard: invalid ' + label + ' (' + min + '..' + max + ')');
    }
    return n;
  }
  function node(parent, cls, w, h) {
    const e = document.createElement('div');
    e.className = cls;
    e.style.cssText = 'position:absolute;left:0;top:0;width:'+w+'px;height:'+h+
      'px;overflow:visible;pointer-events:none;opacity:0;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e);
    return e;
  }
  // Repaint the approved prop data, not a replacement drawing of the mascot.
  function pixels(parent, cls, rows, px, inks) {
    const w = Math.max(...rows.map(r=>r.length));
    const e = node(parent, cls, w*px, rows.length*px);
    const svg = document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+w+' '+rows.length);
    svg.setAttribute('width','100%'); svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    svg.style.cssText='display:block;overflow:visible';
    const paths={};
    rows.forEach((row,y)=>[...row].forEach((key,x)=>{
      if(key!=='.') paths[key]=(paths[key]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    const paint={};
    Object.keys(paths).forEach(key=>{
      const p=document.createElementNS(NS,'path');
      p.setAttribute('d',paths[key]); p.setAttribute('fill',inks[key]);
      svg.appendChild(p); paint[key]=p;
    });
    e.appendChild(svg);
    return {el:e,paint};
  }
  function fixtures(c,tl,start,opts) {
    if(c.__skateboard) return c.__skateboard;
    const p=c.px, root=node(c.el,'crab-skateboard-props',c.width,22*p);
    root.style.zIndex='0';
    const board=pixels(root,'crab-skateboard-board',Crab.drawings.props.skate.rows,p,
      {p:palette[opts.boardColor]||opts.boardColor||'#a874d8',h:'#ffe99a',s:'#b4c4d3',k:opts.wheelColor||'#24232c'});
    board.el.style.left=2*p+'px'; board.el.style.top=16*p+'px';
    const hubs=[4,12].map(cx=>{
      const e=node(board.el,'crab-skateboard-wheel-hub',1.2*p,1.2*p);
      e.style.left=(cx-.6)*p+'px'; e.style.top=4.4*p+'px';
      e.style.transformOrigin='50% 50%';
      const bar=node(e,'crab-skateboard-wheel-spoke',1.2*p,.25*p);
      bar.style.top=.475*p+'px'; bar.style.background='#b4c4d3'; bar.style.opacity='1';
      return e;
    });
    const shadow=node(root,'crab-skateboard-shadow',16*p,.7*p);
    shadow.style.left=2*p+'px'; shadow.style.top=21.65*p+'px';
    shadow.style.background='#423531'; shadow.style.borderRadius='50%';
    shadow.style.zIndex='-1';
    const pushRows=['....oo','....oo','...oo.','...oo.','..oo..','..oo..',
      '.oo...','.oo...','oo....','ooo...'];
    const pushes=c.parts.legs.map((leg,i)=>{
      const mirrored=i>=2;
      const rows=mirrored?pushRows.map(r=>[...r].reverse().join('')):pushRows;
      const e=pixels(leg,'crab-skateboard-push-leg',rows,p,{o:'currentColor'}).el;
      e.style.left=(mirrored?0:-4*p)+'px'; e.style.transformOrigin=(mirrored?0:4*p)+'px 0';
      return e;
    });
    const dust=[-1,1].map((sign)=>{
      const e=pixels(root,'crab-skateboard-dust',
        ['.ss.','ssss','.ss.'],p*.4,{s:'#d5c7b8'}).el;
      e.style.left=(sign<0?2:16)*p+'px'; e.style.top=21*p+'px';
      return e;
    });
    const f={root,board,hubs,shadow,pushes,dust};
    // Seed the FIRST zero-time state too: a paused nested timeline may skip
    // subsequent sets exactly at 0 until its first positive seek.
    tl.set([root,board.el,...hubs],{opacity:start===0?1:0,immediateRender:true},0);
    tl.set(shadow,{opacity:start===0?.16:0,immediateRender:true},0);
    tl.set([...pushes,...dust],{opacity:0,immediateRender:true},0);
    c.__skateboard=f;
    return f;
  }

  function skateboard(tl,c,t,opts={}) {
    const p=c.px;
    const d=number(opts.dur,4.8,2.5,12,'dur');
    const dir=opts.direction===-1||opts.direction==='left'||opts.direction==='l'?-1:1;
    if(opts.direction!=null&&![-1,1,'left','right','l','r'].includes(opts.direction))
      throw new Error('skateboard: direction must be left/right or -1/1');
    const distance=number(opts.distance,14*p,0,100*p,'distance');
    const jump=number(opts.jumpHeight,8*p,2*p,20*p,'jumpHeight');
    const x=number(opts.x,Number(gsap.getProperty(c.el,'x'))||0,-100000,100000,'x');
    const y=number(opts.y,Number(gsap.getProperty(c.el,'y'))||0,-100000,100000,'y');
    const endView=opts.endView||'front';
    if(!Crab.names.views.includes(endView)) throw new Error('skateboard: invalid endView');
    const f=fixtures(c,tl,t,opts), rear=dir>0?0:3;
    const at=u=>t+u*d;
    const set=(target,vars,u)=>tl.set(target,{...vars,immediateRender:at(u)===0},at(u));
    const tween=(target,vars,u,len,ease='power2.inOut')=>
      tl.to(target,{...vars,duration:len*d,ease,immediateRender:false},at(u));
    const legState=(state,u)=>{
      set(c.parts.legs,{scaleY:state==='crouch'?4/3:1},u);
      c.parts.legSprites.forEach(group=>Object.entries(group).forEach(([name,el])=>
        set(el,{opacity:name===state?1:0},u)));
    };
    const limbsNeutral=(u,len)=>{
      c.parts.legs.forEach(el=>tween(el,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},u,len));
    };

    c.view(t,dir>0?'34-r':'34-l',0).face(t,'happy');
    c.claw(t,'l','grip',.04*d).claw(t,'r','open',.04*d);
    c.moveTo(t,x,y,0,{gait:'none'});
    set([c.rig,c.parts.gait],{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);
    set(c.parts.rotation,{rotation:0,transformOrigin:'50% 100%'},0);
    set(c.parts.squash,{scaleX:1,scaleY:1},0);
    set(f.root,{opacity:1},0);
    set(f.board.el,{x:0,y:0,rotation:0,scaleX:1,scaleY:1,opacity:1,
      transformOrigin:(dir>0?2*p:14*p)+'px '+6*p+'px'},0);
    set(f.board.paint.p,{fill:palette[opts.boardColor]||opts.boardColor||'#a874d8'},0);
    set(f.board.paint.k,{fill:opts.wheelColor||'#24232c'},0);
    set(f.hubs,{rotation:0,opacity:1},0);
    set(f.shadow,{x:0,y:0,opacity:.16,scaleX:1,scaleY:1},0);
    set([...f.pushes,...f.dust],{opacity:0},0);
    legState('stand',0);
    set(c.parts.legs,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);

    // Accelerate only with a visible foot push. Coast on the actual skateboard.
    tween(c.el,{x:x+dir*distance*.45},.05,.30,'power1.in');
    tween(c.el,{x:x+dir*distance*.90},.35,.47,'none');
    tween(c.el,{x:x+dir*distance},.82,.15,'power2.out');
    const wheelAngle=dir*distance/(p*.7)*180/Math.PI;
    tween(f.hubs,{rotation:wheelAngle*.45},.05,.30,'power1.in');
    tween(f.hubs,{rotation:wheelAngle*.90},.35,.47,'none');
    tween(f.hubs,{rotation:wheelAngle},.82,.15,'power2.out');
    function push(start) {
      const motion=c.parts.legs[rear], sprite=f.pushes[rear];
      set(Object.values(c.parts.legSprites[rear]),{opacity:0},start);
      set(sprite,{opacity:1,scaleY:.4},start);
      tween(sprite,{scaleY:1},start,.035,'power1.in');
      // Backward movement during contact gives the foot a planted beat.
      tween(motion,{x:-dir*.8*p,rotation:0,y:0},start+.035,.035,'none');
      tween(sprite,{scaleY:.4},start+.07,.045,'power2.out');
      tween(motion,{x:0},start+.07,.045,'power2.out');
      set(sprite,{opacity:0},start+.115);
      set(c.parts.legSprites[rear].stand,{opacity:1},start+.115);
      tween(c.parts.squash,{scaleY:.93,scaleX:1/.93},start,.04,'power1.in');
      tween(c.parts.squash,{scaleY:1,scaleX:1},start+.04,.075,'back.out(1.4)');
      tween(c.parts.claws[dir>0?'r':'l'],{rotation:dir*23},start,.055);
      tween(c.parts.claws[dir>0?'r':'l'],{rotation:dir*10},start+.055,.06);
    }
    push(.07); push(.22);

    // Anticipation: knees bend, body compresses around the planted feet.
    c.face(at(.46),'angry');
    c.claw(at(.46),'l','down',.08*d).claw(at(.46),'r','down',.08*d);
    legState('crouch',.46);
    c.parts.legs.forEach((el,i)=>
      tween(el,{x:i<2?-p*.25:p*.25,y:0,rotation:0,scaleY:4/3},.46,.10,'power2.in'));
    tween(c.parts.squash,{scaleY:.78,scaleX:1/.78},.46,.10,'power2.in');

    // Tail hits the ground before flight. Board pivots on the rear wheel.
    tween(f.board.el,{rotation:-dir*24},.56,.04,'power3.in');
    c.face(at(.56),'surprise');
    c.claw(at(.56),'l','raised',.04*d).claw(at(.56),'r','raised',.04*d);
    set(c.parts.rotation,{transformOrigin:(dir>0?4*p:16*p)+'px '+22*p+'px'},.56);
    tween(c.parts.rotation,{rotation:-dir*24},.56,.04,'power3.in');
    tween(c.parts.squash,{scaleY:1.07,scaleX:1/1.07},.56,.04,'power2.out');

    // Ollie, not a flip: the same board rises, levels, and returns wheels-down.
    tween(c.el,{y:y-jump},.60,.10,'power2.out');
    tween(c.el,{y:y-jump},.70,.03,'none');
    tween(c.el,{y:y},.73,.09,'power2.in');
    // Countertranslate the shadow to keep it on the ground during the jump.
    tween(f.shadow,{y:jump,scaleX:.66,opacity:.075},.60,.10,'power2.out');
    tween(f.shadow,{y:0,scaleX:1,opacity:.16},.73,.09,'power2.in');
    tween(f.board.el,{rotation:0},.60,.10,'power2.out');
    legState('air',.60);
    c.parts.legs.forEach((el,i)=>
      tween(el,{x:i<2?-p*.25:p*.25,y:0,rotation:0,scaleY:1},.60,.07,'power2.out'));
    tween(c.parts.squash,{scaleY:.94,scaleX:1/.94},.60,.10);
    tween(c.parts.rotation,{rotation:0},.60,.10,'power2.out');
    tween(c.parts.rotation,{rotation:dir*2},.70,.03);
    c.face(at(.70),'happy');
    c.claw(at(.73),'l','open',.06*d).claw(at(.73),'r','open',.06*d);
    tween(c.parts.rotation,{rotation:0},.73,.09);
    tween(c.parts.squash,{scaleY:1,scaleX:1},.73,.09);

    // Impact: wheels already touch down; only the body absorbs the weight.
    c.face(at(.82),'closed');
    legState('crouch',.82);
    c.parts.legs.forEach((el,i)=>
      tween(el,{x:i<2?-p*.25:p*.25,y:0,rotation:0,scaleY:4/3},.82,.03,'power1.in'));
    tween(c.parts.squash,{scaleY:.72,scaleX:1/.72},.82,.03,'power1.in');
    f.dust.forEach((el,i)=>{
      set(el,{opacity:.75,x:0,y:0,scale:.65},.82);
      tween(el,{x:(i===0?-1:1)*2*p,y:-p*.5,scale:1.45,opacity:0},.82,.08,'power2.out');
    });

    // Comic wobble and recovery: claws lag behind the spring, then a proud pose.
    c.face(at(.85),'surprise');
    tween(c.parts.squash,{scaleY:1.035,scaleX:1/1.035},.85,.05,'back.out(1.6)');
    tween(c.parts.squash,{scaleY:1,scaleX:1},.90,.07,'power2.out');
    tween(c.parts.rotation,{rotation:dir*3},.85,.025);
    tween(c.parts.rotation,{rotation:-dir*2},.875,.035);
    tween(c.parts.rotation,{rotation:0},.91,.06);
    legState('stand',.85);
    limbsNeutral(.85,.08);
    c.claw(at(.85),'l','open',.04*d).claw(at(.85),'r','open',.04*d);
    tween(c.parts.claws.l,{rotation:-26},.89,.035);
    tween(c.parts.claws.r,{rotation:26},.89,.035);
    c.view(at(.94),endView,.05*d).face(at(.94),'happy');
    c.claw(at(.94),'l','down',.06*d).claw(at(.94),'r','raised',.06*d);
    if(opts.text) c.say(at(.90),String(opts.text),.10*d);
    set(c.parts.rotation,{rotation:0,transformOrigin:'50% 100%'},1);
    set(f.board.el,{rotation:0,y:0},1);
    set(f.shadow,{y:0,scaleX:1,opacity:.16},1);
    // Useful metadata for assembler agents; no render-time state is written.
    c.__skateboardEnd={time:t+d,x:x+dir*distance,y,groundY:y+22*p};
    return t+d;
  }
  Crab.action('skateboard',(c,t,opts)=>skateboard(c.tl,c,t,opts));
})(window);
/**
 * sleep-wait — wait, nod off under a pixel timer, ring, startle-hop, heavy landing.
 * Load after gsap.min.js + crab.js. All nodes are created ONCE at authoring time.
 * c.do(t, 'sleep-wait', {dur:5.4, direction:'r'});
 *
 * opts: dur >= 3.6 seconds (default 5.4); direction 'l'/'r';
 * jumpHeight in parent pixels (default 7*c.px); timer true/false;
 * timerX/timerY in parent pixels relative to c.el (default 4.8*px/-21*px);
 * timerColor (default #655282), zColor (default timerColor);
 * zzz/shadow true/false; text (default 'Z', max 8 chars, custom text uses monospace).
 *
 * Alarm cue: t + .69*dur; touchdown: t + .845*dur; final rest: t + dur.
 * Visual bell only; add a sound at the alarm cue in the host composition.
 * Owns view, face, pose, gait, body, squash, claws and legs. Start upright,
 * with empty hands; do not overlap another action on those channels.
 *
 * Rig 1.0 invokes registered callbacks as (c,t,opts), NOT (tl,c,t,opts).
 * This adapter calls schedule(tl,c,t,opts), which returns tEnd.
 * c.do itself stays fluent. Crab.sleepWaitEnd(t,opts) exposes the end to assemblers.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const INK = '#292532';
  const PAPER = '#fff8e8';
  const UPPERS = new WeakMap();
  const DIGITS = {
    3:['111','..1','111','..1','111'],
    2:['111','..1','111','1..','111'],
    1:['.1.','11.','.1.','.1.','111'],
    0:['111','1.1','1.1','1.1','111']
  };
  function duration(opts) {
    const d = opts.dur ?? 5.4;
    if (!Number.isFinite(d) || d < 3.6) throw new Error('sleep-wait: dur must be >= 3.6 seconds');
    return d;
  }
  function node(parent, name, x, y, w, h) {
    const e = document.createElement('div');
    e.className = 'crab-sleep-wait-' + name;
    e.style.cssText = 'position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e);
    return e;
  }
  function svg(parent, w, h) {
    const e = document.createElementNS(NS,'svg');
    e.setAttribute('viewBox','0 0 '+w+' '+h);
    e.setAttribute('width','100%'); e.setAttribute('height','100%');
    e.setAttribute('shape-rendering','crispEdges');
    e.style.cssText='display:block;overflow:visible';
    parent.appendChild(e);
    return e;
  }
  function path(parent, d, color) {
    const e=document.createElementNS(NS,'path');
    e.setAttribute('d',d);e.setAttribute('fill',color);parent.appendChild(e);return e;
  }
  function pixels(parent, rows, color, x=0, y=0) {
    let d='';
    rows.forEach((row,j)=>[...row].forEach((v,i)=>{
      if(v!=='.')d+='M'+(x+i)+' '+(y+j)+'h1v1h-1Z';
    }));
    return path(parent,d,color);
  }
  function schedule(tl,c,t,opts={}) {
    const d=duration(opts), p=c.px, end=t+d;
    if(opts.direction && !['l','r'].includes(opts.direction)) throw new Error('sleep-wait: direction must be l or r');
    const sign=opts.direction==='l'?-1:1, near=sign===1?'r':'l';
    const jump=opts.jumpHeight??7*p;
    if(!Number.isFinite(jump)||jump<=0)throw new Error('sleep-wait: jumpHeight must be positive');
    const accent=opts.timerColor||'#655282', zColor=opts.zColor||accent;
    // One reusable upper-body pivot keeps both claw layouts attached while nodding.
    let upper=UPPERS.get(c);
    if(!upper){
      upper=node(c.parts.squash,'upper',0,0,c.width,12*p);
      upper.style.zIndex='1';upper.style.transformOrigin='50% 100%';
      upper.appendChild(c.parts.body);
      upper.appendChild(c.parts.clawLayouts.l);upper.appendChild(c.parts.clawLayouts.r);
      UPPERS.set(c,upper);
    }
    const at=u=>t+u*d;
    const set=(target,vars,u)=>tl.set(target,{...vars,immediateRender:at(u)===0},at(u));
    const to=(target,vars,u,len,ease='power2.inOut')=>tl.to(target,{...vars,duration:len*d,ease,immediateRender:false},at(u));

    // The timer/shadow are siblings of the gait: they do not follow the jump.
    const deck=node(c.el,'props',0,0,c.width,c.height);
    deck.style.zIndex='0'; deck.style.opacity='0';
    const shadow=node(deck,'shadow',2*p,c.height-.16*p,16*p,.4*p);
    shadow.style.background='#b7a4bb';shadow.style.transformOrigin='50% 50%';
    if(opts.shadow===false)shadow.style.opacity='0';
    const clock=node(deck,'timer',opts.timerX??4.8*p,opts.timerY??-21*p,10.4*p,9.1*p);
    clock.style.transformOrigin='50% 90%';
    if(opts.timer===false)clock.style.opacity='0';
    const face=svg(clock,16,14);
    path(face,'M4 2h8v1h2v8h-2v1H4v-1H2V3h2Z',INK);
    path(face,'M4 3h8v1h1v6h-1v1H4v-1H3V4h1Z',PAPER);
    path(face,'M3 12h2v2H3Z M11 12h2v2h-2Z M7 0h2v2H7Z',INK);
    const bells=[];
    [2,10].forEach((x,i)=>{
      const e=node(clock,'bell-'+i,x*.65*p,0,4*.65*p,3*.65*p);
      e.style.transformOrigin='50% 100%';
      // Bell swings about its hinge; the generic center-spin audit does not apply.
      e.setAttribute('data-layout-ignore','true');
      const b=svg(e,4,3);
      path(b,'M1 0h2v1h1v2H0V1h1Z',accent);bells.push(e);
    });
    const digits=Object.fromEntries([3,2,1,0].map(n=>{
      const e=pixels(face,DIGITS[n],accent,6.5,4);e.style.opacity=n===3?'1':'0';return [n,e];
    }));
    const ticks=[0,1,2].map(i=>path(face,'M'+(5+i*2.2)+' 10h1.6v.65h-1.6Z',accent));
    const rays=node(clock,'rays',-2*.65*p,-.65*p,20*.65*p,12*.65*p);
    const rs=svg(rays,20,12);
    path(rs,'M0 2h1v3H0Z M1 6h2v1H1Z M2 0h1v2H2Z M19 2h1v3h-1Z M17 6h2v1h-2Z M17 0h1v2h-1Z',accent);
    rays.style.opacity='0';
    const zParent=node(c.el,'sleep',0,0,c.width,c.height);zParent.style.zIndex='12';
    const zs=[0,1,2].map(i=>{
      const e=node(zParent,'z-'+i,(sign===1?17.2+i*1.6:1.2-i*1.6)*p,(-3.2-i*1.8)*p,2.3*p,2.3*p);
      e.style.opacity='0';
      const text=String(opts.text??'Z').slice(0,8);
      if(text==='Z'){
        const s=svg(e,5,5);
        pixels(s,['11111','...1.','..1..','.1...','11111'],zColor);
      }else{
        e.textContent=text;e.style.cssText+=';font:700 '+2*p+'px monospace;color:'+zColor+';white-space:nowrap;width:'+Math.max(3,text.length*1.4)*p+'px;';
      }
      return e;
    });

    tl.set(deck,{opacity:0,immediateRender:true},0);
    tl.set(zs,{opacity:0,immediateRender:true},0);
    set(deck,{opacity:1},0);
    set(rays,{opacity:0},0);
    [3,2,1,0].forEach((n,i)=>{
      const u=[0,.245,.47,.69][i];
      if(i>0){set(Object.values(digits),{opacity:0},u);set(digits[n],{opacity:1},u);}
      if(i<3)set(ticks[i],{opacity:.22},[.245,.47,.69][i]);
    });
    // Normalize only at the action start, then schedule chronologically per channel.
    c.view(t,'front',0);c.pose(t,'stand',0);c.rotate(t,0,0);c.face(t,'normal');c.squash(t,1,0);
    set(c.parts.gait,{x:0,y:0},0);
    set(c.parts.body,{x:0,y:0,rotation:0},0);
    set(upper,{x:0,y:0,rotation:0},0);
    set(c.parts.legs,{scaleY:1},0);
    c.face(at(.055),'blink');c.face(at(.08),'normal');
    c.view(at(.1),sign===1?'34-r':'34-l',d*.07);
    c.claw(at(.17),near,'raised',d*.055);
    c.claw(at(.225),near,'down',d*.045);

    // Sit: double the two-row seated feet, preserving the shell-to-leg connection.
    c.face(at(.255),'tired');
    c.legs(at(.26),'sit',0);
    to(c.parts.legs,{scaleY:2},.26,.055);
    to(c.rig,{y:0,rotation:0,scaleX:1.015,scaleY:.86},.26,.065);
    c.claw(at(.27),'l','down',d*.045);c.claw(at(.27),'r','down',d*.045);
    // First nod catches itself. Shell moves down as it tilts, keeping leg overlap.
    c.face(at(.32),'closed');
    to(upper,{y:1.45*p,x:sign*.25*p,rotation:sign*7},.32,.055,'power2.in');
    to(c.parts.claws[near],{y:1.15*p,rotation:sign*9},.335,.045,'power2.in');
    c.face(at(.385),'normal');
    to(upper,{y:.25*p,x:0,rotation:sign*1},.385,.035,'power3.out');
    to(c.parts.claws[near],{y:0,rotation:0},.397,.033);
    c.face(at(.425),'tired');
    // Second nod wins; closed eyes, slack claw, three drifting Z glyphs.
    to(upper,{y:2.35*p,x:sign*.45*p,rotation:sign*11},.445,.085,'power2.in');
    to(c.parts.claws[near],{y:1.8*p,rotation:sign*14},.463,.075);
    c.face(at(.485),'closed');
    to(c.parts.squash,{scaleX:1.018,scaleY:.983},.54,.038,'sine.inOut');
    to(c.parts.squash,{scaleX:1,scaleY:1},.578,.038,'sine.inOut');
    to(c.parts.squash,{scaleX:1.018,scaleY:.983},.616,.038,'sine.inOut');
    to(c.parts.squash,{scaleX:1,scaleY:1},.654,.036,'sine.inOut');
    if(opts.zzz!==false)zs.forEach((e,i)=>{
      const u=.505+i*.056;
      set(e,{opacity:1,x:0,y:0,scale:.58+i*.13},u);
      to(e,{x:sign*(1.2+i*.3)*p,y:-(2.2+i*.4)*p},u,.69-u,'none');
      to(e,{opacity:0},.685,.018,'power1.out');
    });

    // The alarm precedes the reaction by ~80 ms at the default duration.
    set(rays,{opacity:1},.69);
    to(clock,{rotation:-5},.69,.012,'none');
    to(clock,{rotation:5},.702,.018,'none');
    tl.to(clock,{rotation:-5,duration:d*.018,repeat:8,yoyo:true,ease:'none',immediateRender:false},at(.72));
    to(clock,{rotation:0},.882,.022);
    bells.forEach((e,i)=>{
      to(e,{rotation:(i?1:-1)*18},.69,.012,'none');
      tl.to(e,{rotation:(i?-1:1)*18,duration:d*.018,repeat:9,yoyo:true,ease:'none',immediateRender:false},at(.702));
      to(e,{rotation:0},.882,.022);
    });
    to(rays,{opacity:0},.875,.04);
    c.face(at(.705),'surprise');
    to(upper,{y:0,x:0,rotation:0},.705,.016,'power3.out');
    c.legs(at(.711),'crouch',0);
    set(c.parts.legs,{scaleY:4/3,y:0,rotation:0},.711);
    to(c.rig,{y:0,scaleX:1.08,scaleY:.8},.711,.015);
    c.squash(at(.711),.78,d*.015);
    c.view(at(.719),'front',d*.048);
    // Snap into the airborne pose, then let gravity pull the crab back down.
    c.legs(at(.73),'air',d*.025);
    set(c.parts.legs,{scaleY:1},.73);
    c.claw(at(.73),'l','raised',d*.025);c.claw(at(.73),'r','raised',d*.025);
    to(c.rig,{y:0,scaleX:.96,scaleY:1.04},.73,.025);
    c.squash(at(.73),1.13,d*.018);
    to(c.parts.gait,{y:-jump},.73,.049,'power2.out');
    c.squash(at(.778),1,d*.018);
    to(c.parts.gait,{y:0},.779,.066,'power2.in');
    if(opts.shadow!==false){
      to(shadow,{scaleX:.62,opacity:.35},.73,.049);
      to(shadow,{scaleX:1.08,opacity:1},.779,.066);
    }
    // Contact: compression, recoil, delayed claw drop, final attentive stance.
    c.legs(at(.845),'crouch',0);
    set(c.parts.legs,{scaleY:4/3,y:0,rotation:0},.845);
    to(c.rig,{y:0,scaleX:1.08,scaleY:.8},.845,.013);
    c.squash(at(.845),.75,d*.017);
    c.claw(at(.858),'l','open',d*.017);c.claw(at(.858),'r','open',d*.017);
    c.pose(at(.875),'stand',d*.045);
    set(c.parts.legs,{scaleY:1},.875);
    c.squash(at(.875),1.045,d*.025);
    c.squash(at(.9),1,d*.036);
    c.face(at(.925),'normal');
    if(opts.shadow!==false)to(shadow,{scaleX:1},.875,.06);
    to(clock,{opacity:0},.935,.045);
    set([deck,zParent],{opacity:0},1);
    return end;
  }
  global.Crab.action('sleep-wait',(c,t,opts={})=>schedule(c.tl,c,t,opts));
  global.Crab.sleepWaitEnd=(t,opts={})=>t+duration(opts);
})(window);
/**
 * surprised — one weighted cartoon startle on CRAB 1.0.
 * Load gsap.min.js → crab.js → surprised.js.
 *
 * c.do(t, 'surprised', {
 *   dur: 3.6, direction: 'left', distance: 5*c.px, height: 4.5*c.px,
 *   eyePop: 1, marks: true, view: 'front', endFace: 'normal'
 * });
 *
 * direction = recoil direction (the unexpected thing is on the opposite side).
 * distance = 0..6*c.px parent pixels; height >= c.px; eyePop = 0.5..1.4.
 * Supported views: front, 34-l/r. Starts and ends standing in that view.
 * Owns pose, rotation, squash, gait, face, eyes, claws and legs until t+dur.
 * Actor world coordinates, colour and held props are retained.
 * Requires room for recoil + open claws + airborne eyes.
 *
 * This rig dispatches (c,t,opts), while the action-author contract uses
 * (tl,c,t,opts). The adapter below supports both without modifying crab.js.
 * Callback returns tEnd; CRAB 1.0 c.do() itself remains chainable and returns c.
 */
(function () {
  'use strict';
  Crab.action('surprised', (tl, c, t, opts = {}) => {
    if (tl && tl.parts) {
      const actor = tl;
      opts = t || {};
      t = c;
      c = actor;
      tl = c.tl;
    }
    const number = (value, fallback, name, min, max = Infinity) => {
      const n = value === undefined ? fallback : value;
      if (!Number.isFinite(n) || n < min || n > max) {
        throw new Error('surprised: invalid ' + name);
      }
      return n;
    };
    const d = number(opts.dur, 3.6, 'dur (>=1.8 seconds)', 1.8);
    const px = c.px;
    const direction = opts.direction || 'left';
    if (!['left', 'right'].includes(direction)) throw new Error('surprised: direction must be left or right');
    const sign = direction === 'left' ? -1 : 1;
    const distance = number(opts.distance, 5*px, 'distance (0..6*px)', 0, 6*px);
    const height = number(opts.height, 4.5*px, 'height', px);
    const pop = number(opts.eyePop, 1, 'eyePop (0.5..1.4)', .5, 1.4);
    const view = opts.view || 'front';
    if (!['front','34-l','34-r'].includes(view)) throw new Error('surprised: view must be front, 34-l or 34-r');
    const endFace = opts.endFace || 'normal';
    if (!Crab.names.expressions.includes(endFace)) throw new Error('surprised: invalid endFace');

    const at = f => t + f*d;
    const set = (target, vars, f) => tl.set(target, {...vars, immediateRender: at(f) === 0}, at(f));
    const to = (target, vars, f, len, ease = 'power2.inOut') =>
      tl.to(target, {...vars, duration: len*d, ease, immediateRender: false}, at(f));

    // Build once per actor, not during seeking. No timers, callbacks or randoms.
    let extra = c._surprised;
    if (!extra) {
      const svgNode = (parent, className, x, y, w, h, drawing) => {
        const node = document.createElement('div');
        node.className = className;
        node.style.cssText = 'position:absolute;left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px;pointer-events:none;overflow:visible;opacity:0;';
        node.setAttribute('data-layout-allow-overflow','true');
        node.innerHTML = drawing;
        parent.appendChild(node);
        tl.set(node, {opacity:0}, 0);
        return node;
      };
      const marks = svgNode(c.parts.body, 'crab-surprised-marks', 0, -8.5*px, c.width, 6*px,
        '<svg viewBox="0 0 20 6" width="100%" height="100%" shape-rendering="crispEdges" aria-hidden="true"><path fill="#51415e" d="M5 2h1v1h1v2H6V4H5Z M9 0h2v4H9Z M13 3h1V2h1v2h-1v1h-1Z"/></svg>');
      marks.style.zIndex = 8;
      const shadow = svgNode(c.el, 'crab-surprised-shadow', 2*px, 15.65*px, 16*px, .65*px,
        '<svg viewBox="0 0 16 1" width="100%" height="100%" shape-rendering="crispEdges" aria-hidden="true"><path fill="#51415e" d="M2 0h12v.2h2v.6h-2v.2H2V.8H0V.2h2Z"/></svg>');
      c.el.insertBefore(shadow,c.parts.rotation);
      shadow.style.zIndex = -1;
      shadow.style.transformOrigin = '50% 50%';
      // Small shoulder blocks seal the seam exposed by raised-claw rotation.
      const bridges = ['l','r'].map(side => {
        const bridge = document.createElement('div');
        bridge.className = 'crab-surprised-shoulder-'+side;
        bridge.style.cssText = 'position:absolute;left:'+(side==='l'?0:-2*px)+'px;top:0px;width:'+4*px+'px;height:'+3*px+'px;background:currentColor;opacity:0;pointer-events:none;';
        c.parts.clawLayouts[side].insertBefore(bridge,c.parts.claws[side]);
        tl.set(bridge,{opacity:0},0);
        return bridge;
      });
      // Thin upper-leg links stay behind the shell during sideways strides.
      const legLinks = c.parts.legLayouts.map((layout,i) => {
        const link = document.createElement('div');
        link.className = 'crab-surprised-leg-link';
        link.style.cssText = 'position:absolute;left:'+(i<2?2*px:0)+'px;top:'+(-.65*px)+'px;width:'+2*px+'px;height:'+px+'px;background:currentColor;opacity:0;transform-origin:0% 50%;pointer-events:none;';
        layout.insertBefore(link,layout.firstChild);
        tl.set(link,{opacity:0,x:0,scaleX:1},0);
        return link;
      });
      const eyes = Object.values(c.parts.faceSprites).flatMap(expressions =>
        Array.from(expressions.surprise.querySelectorAll('[class*="crab-eye-"]')));
      eyes.forEach(eye => {
        eye.style.transformOrigin = '50% 45%';
        tl.set(eye,{x:0,y:0,scaleX:1,scaleY:1,rotation:0},0);
      });
      extra = c._surprised = {marks, shadow, eyes, bridges, legLinks};
    }
    const {marks, shadow, eyes, bridges, legLinks} = extra;
    const p = c.parts;

    // 0–8%: a tiny blink and planted compression before the startle.
    c.view(t,view,0).face(t,'normal').rotate(t,0,0);
    c.legs(t,'stand',0).claw(t,'l','down',0).claw(t,'r','down',0);
    set(c.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);
    set(p.gait,{x:0,y:0},0);
    set(p.squash,{scaleX:1,scaleY:1},0);
    set(eyes,{x:0,y:0,scaleX:1,scaleY:1,rotation:0},0);
    set(marks,{opacity:0,x:0,y:0,scale:1},0);
    set(bridges,{opacity:0},0);
    set(legLinks,{opacity:0,x:0,scaleX:1},0);
    set(shadow,{x:0,opacity:.16,scaleX:1,scaleY:1},0);
    c.face(at(.015),'blink');
    c.legs(at(.02),'crouch',d*.06);
    c.squash(at(.02),.84,d*.06);
    to(c.rig,{y:.8*px},.02,.06,'power1.in');

    // 8–14%: eyes lead; hands follow; toes are last to leave the ground.
    c.face(at(.08),'surprise');
    eyes.forEach((eye,i) => {
      const lag = i%2 ? .012 : 0;
      to(eye,{y:-3.2*px*pop,scaleX:1.28,scaleY:1.2,rotation:(i%2?1:-1)*3},.08+lag,.055,'back.out(1.35)');
      to(eye,{y:-2.35*px*pop,scaleX:1.15,scaleY:1.1,rotation:0},.135+lag,.085,'power2.out');
      to(eye,{y:-1.4*px*pop,scaleX:1.12,scaleY:1.06},.4+lag,.07,'power2.in');
      to(eye,{y:-2*px*pop,scaleX:1.16,scaleY:1.1},.47+lag,.05,'power2.out');
      to(eye,{y:0,scaleX:1,scaleY:1,rotation:0},.57+lag,.11,'power2.inOut');
    });
    c.claw(at(.09),'l','raised',d*.065);
    c.claw(at(.102),'r','raised',d*.065);
    c.legs(at(.13),'air',d*.035);
    c.squash(at(.08),1.12,d*.06);
    to(c.rig,{y:0},.08,.06,'power2.out');
    set(bridges,{opacity:1},.09);
    if (opts.marks !== false) {
      set(marks,{opacity:1,y:px,scale:.8},.095);
      to(marks,{y:-px,scale:1},.095,.055,'power3.out');
      to(marks,{opacity:0,y:-1.5*px},.51,.07,'power2.in');
    }

    // 14–40%: a real airborne arc. Horizontal travel stops at contact.
    to(c.rig,{x:sign*distance*.78,y:-height,rotation:sign*8},.14,.12,'power2.out');
    to(c.rig,{x:sign*distance,y:0,rotation:sign*3},.26,.14,'power2.in');
    to(shadow,{x:sign*distance*.78,opacity:.055,scaleX:.72},.14,.12,'power2.out');
    to(shadow,{x:sign*distance,opacity:.2,scaleX:1.13},.26,.14,'power2.in');

    // 40–56%: contact, deep squash, small rebound, then an astonished hold.
    c.legs(at(.4),'crouch',d*.03);
    c.squash(at(.4),.73,d*.035);
    to(c.rig,{rotation:0,y:.8*px},.4,.035);
    c.squash(at(.435),1.07,d*.035);
    to(c.rig,{y:-.65*px},.435,.035,'power2.out');
    to(c.rig,{y:0},.47,.035,'power2.in');
    c.squash(at(.47),1,d*.065);
    c.legs(at(.505),'stand',d*.055);
    to(shadow,{opacity:.16,scaleX:1},.435,.1);
    c.claw(at(.54),'l','open',d*.05);
    c.claw(at(.55),'r','open',d*.05);
    c.claw(at(.61),'l','down',d*.06);
    c.claw(at(.622),'r','down',d*.06);
    set(bridges,{opacity:0},.682);

    // 66–90%: two crab sidesteps back. Stance feet counter-translate
    // against the body, while the other pair lift and swing. No glide.
    c.face(at(.69),'blink');
    c.face(at(.725),endFace);
    const stepDelta = -sign*distance/2;
    if (distance > 0) {
      c.legs(at(.66),'step',0);
      set(p.legs,{x:0,y:0,rotation:0},.66);
      set(legLinks,{opacity:1},.66);
      const linkState = x => ({x:Math.min(0,x),scaleX:1+Math.abs(x)/(2*px)});
      for (let step=0;step<2;step++) {
        const start = .66 + step*.12;
        to(c.rig,{x:sign*distance*(1-(step+1)/2)},start,.12,'none');
        to(p.gait,{y:-.28*px},start,.06,'power2.out');
        to(p.gait,{y:0},start+.06,.06,'power2.in');
        to(shadow,{x:sign*distance*(1-(step+1)/2)},start,.12,'none');
        p.legs.forEach((leg,i) => {
          const stance = i%2 === step%2;
          if (stance) {
            to(leg,{x:-stepDelta,rotation:0},start,.12,'none');
            // Cancel the body's vertical bob on each planted foot.
            to(leg,{y:.28*px},start,.06,'power2.out');
            to(leg,{y:0},start+.06,.06,'power2.in');
            to(legLinks[i],linkState(-stepDelta),start,.12,'none');
          } else {
            to(leg,{x:stepDelta,y:-1.1*px,rotation:(i<2?-1:1)*12},start,.06,'power2.out');
            to(leg,{x:0,y:0,rotation:0},start+.06,.06,'power2.in');
            to(legLinks[i],linkState(stepDelta),start,.06,'power2.out');
            to(legLinks[i],linkState(0),start+.06,.06,'power2.in');
          }
        });
      }
      // Replant the trailing support pair with an explicit lift.
      p.legs.forEach((leg,i) => {
        if (i%2 === 1) {
          to(leg,{x:0,y:-.7*px},.9,.03,'power2.out');
          to(legLinks[i],linkState(0),.9,.03,'power2.out');
          to(leg,{y:0},.93,.03,'power2.in');
        }
      });
    }
    c.legs(at(.96),'stand',d*.04);
    set(legLinks,{opacity:0,x:0,scaleX:1},.96);
    // A terminal state also makes the action safe to seek in either direction.
    set(c.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},1);
    set(p.gait,{x:0,y:0},1);
    set(p.squash,{scaleX:1,scaleY:1},1);
    set(eyes,{x:0,y:0,scaleX:1,scaleY:1,rotation:0},1);
    set(p.clawArms.l,{opacity:0},1);
    set(p.clawArms.r,{opacity:0},1);
    set(shadow,{x:0,opacity:.16,scaleX:1,scaleY:1},1);
    set(marks,{opacity:0,x:0,y:0,scale:1},1);
    set(bridges,{opacity:0},1);
    return t+d;
  });
})();
/**
 * sword-duel — self-contained arena duel for Crab 1.0.
 * Load gsap.min.js → crab.js → this file, then:
 * c.do(.25, 'sword-duel', {dur:5, direction:'right', x:120, y:980});
 *
 * opts: dur (>0, default 5; best 4.5–6), direction ('right'|'left'),
 * x/y (hero's starting host position, inferred from completed absolute tweens),
 * opponentColor ('#8b929c'), opponent (optional same-px Crab in this parent/on this timeline),
 * opponentX/Y, crown (true), sparks (true), sound (true), clangSrc (optional URL),
 * keepOpponent (true). The extension equips and owns both hand slots.
 *
 * Both participants use the original rig. Every visual change is a set/to on
 * the caller's timeline. DOM/PCM assets are built once, never during playback.
 * No timer, callback, unseeded randomness, extra timeline or negative scaleX.
 * Winner returns to start/front, retains weapons + optional crown. Opponent
 * remains defeated with dropped gear unless keepOpponent:false; sparks finish invisible.
 * c.swordDuel exposes {opponent,end,impactTimes,audio} for assembly.
 * Crab 1.0 c.do returns c; the registered callback itself returns tEnd.
 */
(function(global){
  'use strict';
  const CLANG = 'data:audio/wav;base64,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EwAVAB8AHwAXAPv/xv/I/+n/AwAbAB0AJgAZAPH/8v/8//3/7//Y/+//BAAMACYALgAmAPv/y//V/+b/9f8JABMAIwAQAPv/DAAOAAIA5f/T/+n/7/8BACgANgAtAPz/3P/n/+T/7P/7/wgAFQABAAYAIgAdAAoA5v/Y/+D/2v/6/yUANAAoAP//9f/4/+f/7P/0//3//f/w/xAALgAmABIA8P/k/9j/zf/3/xwAKAAcAAQACwAEAPD/9f/z//H/5P/l/xUALQApABwAAADw/9P/zf/4/w4AFAAMAAkAGQAKAAAABQD3/+b/z//g/xIAIQAoACMADwD5/9X/2//7//7/AAD8/woAGwAOABUAFwD8/97/xv/h/wYAEQAkACYAGAD+/+D/8f/+//H/7//v/wQAEAAQACkAJAACAN7/yv/k//f/AQAdACIAGAAAAPT/CQABAOz/5f/l//n/AAATADYAKQAHAOX/2P/p/+j/9/8UABUADwABAAoAHAAEAO//5P/f/+n/8P8WADgAJgANAPL/6//t/+H/9v8IAAMAAQABAB0AJwAKAPv/6f/b/9r/5v8XAC0AHQARAAAA/f/y/+b/+//7/+//8f8BACYAJwATAAsA8P/a/9L/5P8TABoAEgASAAsACgD5//b/AgDt/97/5P8AACQAIgAeABkA9//e/9T/6/8KAAMABgAPAA8AEAAEAAwACQDk/9b/3f/7/xcAGQAnACAA/f/n/+D/9f/+//H//f8GAAsAEQASACEADQDi/9b/2//0/wYAEgAqAB0AAQD0//P/AQD0/+f/9f/4/wEADgAgAC8ADQDp/9//3f/t//f/DQAkABIAAwACAAcACwDx/+j/7v/n//T/CgAoADIADQD2/+v/4//o/+7/CQAVAAIABAAOABgAEQD1//H/5//Z/+r/BgApACoADQAGAPj/6//q/+//BQD///L/BAAVACEAFwACAP3/4v/S/+X/AgAhABsADgASAAEA9f/y//f////q/+f/AQATACIAGwASAAYA3//U/+b//v8SAAoADwAVAAUAAgABAAMA+f/a/+H/+v8MAB4AHgAgAAsA4v/f/+v/+v8BAPz/DQAPAAYADgARAA8A9P/W/+H/8P8BABUAIAAmAAoA7P/w//T/+P/z//P/BQACAAUAGQAgABcA8//c/+X/5v/2/w0AHgAiAAUA+f8CAP3/+f/t/+//+P/x/wQAIAAnABsA9//q/+j/4P/x/wYAFgAUAP//CAAQAAcA/v/v/+//6f/j/wMAHwAnABoA///6/+z/4P/x/wAACgACAPv/EgAXAA8ABwD4/+//2//c/wEAGAA=';
  let serial = 0; // build-time IDs only; never used for motion
  const NS = 'http://www.w3.org/2000/svg';
  function div(parent, cls, w, h){
    const e=document.createElement('div');
    e.className=cls;
    e.style.cssText='position:absolute;left:0;top:0;width:'+w+'px;height:'+h+'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow','true');
    parent.appendChild(e);return e;
  }
  function pixels(parent, rows, p, inks, cls){
    const e=div(parent,cls,Math.max(...rows.map(r=>r.length))*p,rows.length*p);
    const svg=document.createElementNS(NS,'svg');
    svg.setAttribute('viewBox','0 0 '+Math.max(...rows.map(r=>r.length))+' '+rows.length);
    svg.setAttribute('width','100%');svg.setAttribute('height','100%');
    svg.setAttribute('shape-rendering','crispEdges');
    const paths={};
    rows.forEach((r,y)=>[...r].forEach((k,x)=>{
      if(k!=='.') paths[k]=(paths[k]||'')+'M'+x+' '+y+'h1v1h-1Z';
    }));
    Object.keys(paths).forEach(k=>{
      const path=document.createElementNS(NS,'path');
      path.setAttribute('d',paths[k]);path.setAttribute('fill',inks[k]);svg.appendChild(path);
    });
    e.appendChild(svg);return e;
  }
  function origin(c,t,key,fallback){
    let value=fallback, latest=-1;
    c.tl.getChildren(false,true,false).forEach(tw=>{
      const start=tw.startTime();
      if(tw.targets().includes(c.el) && start+tw.duration()<=t+.00001 &&
        start>=latest && Number.isFinite(tw.vars[key])){
        value=tw.vars[key];latest=start;
      }
    });
    return value;
  }
  Crab.action('sword-duel', function(tl,c,t,opts){
    // Native Crab 1.0 dispatcher uses (c,t,opts), four-argument dispatchers
    // may pass (tl,c,t,opts). Support both without modifying crab.js.
    if(tl && tl.el && typeof c==='number'){
      opts=t||{};t=c;c=tl;tl=c.tl;
    }
    opts=opts||{};
    const d=opts.dur??5;
    if(!Number.isFinite(d)||d<=0)throw new Error('sword-duel: dur must be positive');
    if(opts.direction && !['left','right'].includes(opts.direction))
      throw new Error('sword-duel: direction must be left or right');
    const dir=opts.direction==='left'?-1:1, p=c.px, k=d/5;
    const A=u=>t+u*k, D=u=>u*k, end=t+d;
    const x=opts.x??origin(c,t,'x',120), y=opts.y??origin(c,t,'y',980);
    const ex=opts.opponentX??x+dir*27*p, ey=opts.opponentY??y;
    const parent=c.el.parentElement, id='sword-duel-'+(++serial);
    const set=(target,vars,u)=>tl.set(target,{...vars,immediateRender:false},A(u));
    const to=(target,vars,u,len,ease='power2.inOut')=>
      tl.to(target,{...vars,duration:D(len),ease,immediateRender:false},A(u));
    const initial=(target,vars)=>tl.set(target,{...vars,immediateRender:true},0);
    let enemy=opts.opponent;
    if(enemy && (enemy===c || enemy.tl!==tl || enemy.px!==p || enemy.el.parentElement!==parent))
      throw new Error('sword-duel: opponent must be a different Crab with the same timeline, px and parent');
    if(!enemy){
      const host=div(parent,'sword-duel-opponent',20*p,16*p);host.id=id+'-opponent';
      enemy=Crab(tl,host,{x:ex,y:ey,px:p,color:opts.opponentColor||'#8b929c',
        view:dir===1?'34-l':'34-r',hidden:true,zIndex:6});
    }
    const sword=dir===1?'r':'l', shield=dir===1?'l':'r';
    const esword=dir===1?'l':'r', eshield=dir===1?'r':'l';
    const sv=dir===1?'34-r':'34-l', ev=dir===1?'34-l':'34-r';
    const fx=div(parent,'sword-duel-fx',1,1);fx.id=id+'-fx';fx.style.zIndex=20;
    const badge=pixels(enemy.parts.body,['k...k','.k.k.','..k..','.k.k.','k...k'],p*.7,
      {k:'#f6f1e7'},'sword-duel-x');
    badge.style.left=8.2*p+'px';badge.style.top=6.7*p+'px';badge.style.zIndex=4;
    initial(badge,{opacity:0});set(badge,{opacity:1},0);
    function shadow(actor){
      const s=pixels(actor.el,['..kkkkkkkkkkkkkk..','kkkkkkkkkkkkkkkkkk','..kkkkkkkkkkkkkk..'],
        p,{k:'#584725'},'sword-duel-shadow');
      s.style.top=15*p+'px';s.style.left=p+'px';s.style.zIndex=-1;
      initial(s,{opacity:.19,scaleY:.38,transformOrigin:'50% 50%'});return s;
    }
    const hs=shadow(c), os=shadow(enemy);
    function equip(actor,sw,sh,view,ox,oy){
      actor.show(A(0)).moveTo(A(0),ox,oy,0,{gait:'none'});
      actor.view(A(0),view,D(.18)).face(A(0),'angry');
      actor.rotate(A(0),0,0).squash(A(0),1,0);
      actor.hold(A(0),'sword',sw).hold(A(0),'shield',sh).hold(A(0),null,'head');
      actor.claw(A(0),sw,'grip',D(.12)).claw(A(0),sh,'grip',D(.12));
      actor.legs(A(0),'stand',D(.12));
      set(actor.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},0);
    }
    equip(c,sword,shield,sv,x,y);equip(enemy,esword,eshield,ev,ex,ey);
    const blade=c.parts.props[sword].sword, eblade=enemy.parts.props[esword].sword;
    const buckler=c.parts.props[shield].shield, ebuckler=enemy.parts.props[eshield].shield;
    const shieldX=pixels(ebuckler,['w...w','.w.w.','..w..','.w.w.','w...w'],p*.7,
      {w:'#24232c'},'sword-duel-shield-x');
    shieldX.style.left=1.75*p+'px';shieldX.style.top=2.2*p+'px';
    set(enemy.rig,{transformOrigin:'50% 50%'},0);
    initial(blade,{rotation:0});initial(eblade,{rotation:0});
    // Shields come across the shell, with hand/arm hidden beneath the body.
    // We only translate motion joints; view-layout transforms remain rig-owned.
    set(c.parts.clawLayouts[shield],{zIndex:4},.18);
    set(enemy.parts.clawLayouts[eshield],{zIndex:4},.18);
    to(c.parts.claws[shield],{x:dir*9*p,y:3*p,rotation:0},.18,.14);
    to(enemy.parts.claws[eshield],{x:-dir*9*p,y:3*p,rotation:0},.18,.14);
    to(blade,{rotation:dir*24},.18,.18);
    to(eblade,{rotation:-dir*24},.18,.18);

    // 1. Challenge: breathe down, little stamping approach, lifted guards.
    to(c.rig,{y:p,rotation:-dir*5},.36,.16);
    to(enemy.rig,{y:p,rotation:dir*5},.36,.16);
    c.moveTo(A(.52),x+dir*p,y,D(.24),{gait:'walk',ease:'power2.inOut'});
    enemy.moveTo(A(.52),ex-dir*p,ey,D(.24),{gait:'walk',ease:'power2.inOut'});
    to(c.rig,{y:0,rotation:0},.52,.24);to(enemy.rig,{y:0,rotation:0},.52,.24);

    const impacts=[1.12,2.02,2.95];
    const sounds=[];
    function hit(u,hx,hy,strong=false){
      if(opts.sparks!==false){
        const flash=pixels(fx,['...w...','...w...','.gwwwg.','wwwwwww','.gwwwg.','...w...','...w...'],
          p*.55,{w:'#fff6cf',g:'#dc8b1b'},'sword-duel-contact');
        initial(flash,{opacity:0});
        set(flash,{x:hx-1.9*p,y:hy-1.9*p,opacity:1,scale:1},u);
        to(flash,{scale:1.6,opacity:0},u,.14,'power2.out');
        // Fixed fan, individual twinned arcs; no callbacks or particle engine.
        const fan=[[-5,-5],[-2,-6],[3,-5],[6,-2],[6,2],[3,5],[-2,4],[-5,1]];
        fan.forEach(([vx,vy],i)=>{
          const chip=pixels(fx,['gg','gh'],p*.32,{g:'#e49a24',h:'#fff8da'},'sword-duel-spark');
          initial(chip,{opacity:0});
          set(chip,{x:hx,y:hy,opacity:1,rotation:i*45,scale:1},u);
          to(chip,{x:hx+vx*p*(strong?1.5:1),y:hy+vy*p},u,.15,'power2.out');
          to(chip,{y:hy+vy*p+2*p,opacity:0,scale:.25},u+.15,.16,'power2.in');
        });
        // Square echoes convey the ring of the impact without any caption.
        for(let i=0;i<2;i++){
          const ring=div(fx,'sword-duel-ring',5*p,5*p);
          ring.style.border=2+'px solid #fff7d2';ring.style.boxSizing='border-box';
          initial(ring,{opacity:0});
          set(ring,{x:hx-2.5*p,y:hy-2.5*p,opacity:.7,scale:.45},u+i*.04);
          to(ring,{scale:strong?2.3:1.6,opacity:0},u+i*.04,.25,'power2.out');
        }
      }
      if(opts.sound!==false){
        const audio=document.createElement('audio');
        audio.id=id+'-clang-'+sounds.length;audio.src=opts.clangSrc||CLANG;
        audio.setAttribute('data-start',String(A(u)));
        audio.setAttribute('data-duration','0.48');
        audio.setAttribute('data-track-index','4');
        audio.setAttribute('data-volume',strong?'.48':'.38');
        audio.setAttribute('preload','auto');
        parent.appendChild(audio);sounds.push(audio);
      }
    }

    // 2. Grey crab winds up and lunges. Coral blocks; reaction begins at contact.
    to(eblade,{rotation:dir*32},.8,.2,'power2.in');
    to(enemy.rig,{rotation:dir*9,y:p},.8,.2);
    c.face(A(.9),'surprise');
    to(c.parts.claws[shield],{x:dir*11*p,y:0,rotation:-dir*8},.9,.16);
    to(c.rig,{y:p,scaleY:.92,scaleX:1.06},.9,.16);
    enemy.moveTo(A(1),ex-dir*4*p,ey,D(.12),{gait:'run',ease:'power3.in'});
    to(eblade,{rotation:-dir*86},1,.12,'power3.in');
    to(enemy.rig,{rotation:-dir*6,y:0},1,.12);
    hit(1.12,x+(dir===1?16:4)*p,y+5*p);
    to(c.rig,{x:-dir*p,rotation:-dir*8,y:1.2*p},1.12,.07,'power1.out');
    c.squash(A(1.12),.88,D(.07));
    to(buckler,{rotation:-dir*15},1.12,.07);
    to(c.rig,{x:0,rotation:0,y:0,scaleX:1,scaleY:1},1.19,.23,'back.out(1.7)');
    to(c.parts.claws[shield],{x:dir*9*p,y:3*p,rotation:0},1.23,.23);
    c.squash(A(1.19),1,D(.23));to(buckler,{rotation:0},1.19,.23);
    enemy.moveTo(A(1.2),ex-dir*2*p,ey,D(.25),{gait:'walk',ease:'power2.out'});
    to(eblade,{rotation:-dir*24},1.2,.25);
    to(enemy.rig,{rotation:0,y:0},1.2,.25);
    c.face(A(1.42),'angry');

    // 3. Counter-cut into the opponent's shield, two-frame clang and rebound.
    to(blade,{rotation:-dir*48},1.5,.27,'power2.in');
    to(c.rig,{rotation:-dir*9,y:p},1.5,.27);
    to(c.parts.claws[sword],{y:-2*p,x:dir*p},1.5,.27);
    to(enemy.parts.claws[eshield],{x:-dir*10*p,y:0,rotation:dir*6},1.74,.14);
    c.moveTo(A(1.86),x+dir*3*p,y,D(.16),{gait:'run',ease:'power3.in'});
    to(blade,{rotation:dir*76},1.86,.16,'power3.in');
    to(c.rig,{rotation:dir*7,y:0},1.86,.16);
    hit(2.02,ex-dir*2*p+(dir===1?4:16)*p,y+5*p);
    enemy.face(A(2.02),'surprise').squash(A(2.02),.87,D(.08));
    to(enemy.rig,{x:dir*p,rotation:dir*11,y:p},2.02,.08,'power1.out');
    to(ebuckler,{rotation:dir*18},2.02,.08);
    to(blade,{rotation:dir*35},2.1,.21,'back.out(1.6)');
    to(c.rig,{rotation:0},2.1,.21);
    to(enemy.rig,{x:0,rotation:0,y:0},2.1,.25,'back.out(1.8)');
    enemy.squash(A(2.1),1,D(.25));to(ebuckler,{rotation:0},2.1,.25);
    to(enemy.parts.claws[eshield],{x:-dir*9*p,y:3*p,rotation:0},2.15,.2);
    enemy.face(A(2.36),'angry');

    // 4. A false retreat tempts grey forward; the second thrust wins.
    c.moveTo(A(2.35),x+dir*p,y,D(.2),{gait:'walk',ease:'power2.inOut'});
    to(blade,{rotation:-dir*40},2.35,.2);to(c.rig,{y:p,rotation:-dir*8},2.35,.2);
    to(eblade,{rotation:dir*42},2.46,.24,'power2.in');
    to(enemy.rig,{rotation:dir*10,y:p},2.46,.24);
    enemy.moveTo(A(2.7),ex-dir*4*p,ey,D(.25),{gait:'run',ease:'power2.in'});
    to(eblade,{rotation:-dir*68},2.7,.25,'power2.in');
    c.moveTo(A(2.78),x+dir*4*p,y,D(.17),{gait:'run',ease:'power3.in'});
    to(c.parts.claws[sword],{x:dir*3*p,y:-p},2.78,.17);
    to(blade,{rotation:dir*88},2.78,.17,'power3.in');
    to(c.rig,{y:0,rotation:dir*6},2.78,.17);
    hit(2.95,ex-dir*4*p+(dir===1?6:14)*p,y+5*p,true);
    enemy.face(A(2.95),'dead');

    // Detached copies let gear fly while the crab tumbles on its own rig.
    function drop(source,sw,startX,startY,u,isShield){
      const e=source.cloneNode(true);e.className='sword-duel-dropped';
      e.style.left='0px';e.style.top='0px';fx.appendChild(e);
      initial(e,{opacity:0});
      set(e,{x:startX,y:startY,rotation:isShield?0:-dir*68,opacity:1},u);
      to(e,{x:startX+dir*2*p,y:startY-5*p,rotation:dir*(isShield?120:80)},u,.22,'power2.out');
      to(e,{x:startX+dir*3*p,y:y+(isShield?14:12)*p,
        rotation:dir*(isShield?220:110)},u+.22,.32,'power2.in');
      to(e,{rotation:dir*(isShield?210:100),y:y+(isShield?13.8:11.8)*p},u+.54,.13,'power2.out');
    }
    drop(eblade,esword,ex-dir*4*p+(dir===1?0:18)*p,y-6*p,2.96,false);
    drop(ebuckler,eshield,ex-dir*4*p+(dir===1?2:12)*p,y+p,2.96,true);
    enemy.hold(A(2.96),null,esword).hold(A(2.96),null,eshield);
    enemy.claw(A(2.96),esword,'open',D(.1)).claw(A(2.96),eshield,'open',D(.1));
    enemy.legs(A(2.96),'air',D(.1));
    enemy.view(A(2.96),'front',D(.23));
    to(enemy.rig,{x:0,y:-3*p,rotation:dir*75,scaleX:1,scaleY:1},2.96,.19,'power2.out');
    to(enemy.rig,{y:2.56*p,rotation:dir*180,scaleY:.68,scaleX:1},3.15,.21,'power2.in');
    to(enemy.rig,{y:3.2*p,rotation:dir*184,scaleY:.6,scaleX:1.05},3.36,.08,'power1.out');
    to(enemy.rig,{y:2.56*p,rotation:dir*180,scaleY:.68,scaleX:1},3.44,.19,'back.out(1.5)');
    to(os,{scaleX:1.35,opacity:.24},3.25,.15);
    // Last feet twitch is a comic surrender, not a skating translation.
    to(enemy.parts.legs[0],{rotation:-dir*45},3.55,.1);
    to(enemy.parts.legs[0],{rotation:0},3.65,.14);
    to(enemy.parts.legs[3],{rotation:dir*35},3.75,.09);
    to(enemy.parts.legs[3],{rotation:0},3.84,.13);

    // 5. Recover, return with steps, turn to camera, crown drops and bounces.
    to(blade,{rotation:dir*24},3.08,.25);
    to(c.parts.claws[sword],{x:dir*p,y:-p},3.08,.25);
    to(c.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},3.08,.25);
    c.moveTo(A(3.38),x,y,D(.34),{gait:'walk',ease:'power2.inOut'});
    c.view(A(3.75),'front',D(.3)).face(A(3.75),'happy');
    to(c.parts.claws[shield],{x:-dir*p,y:-p,rotation:0},3.75,.3);
    to(blade,{rotation:dir*5},3.75,.3);
    if(opts.crown!==false){
      c.hold(A(4.08),'crown','head');
      const crown=c.parts.props.head.crown;
      initial(crown,{opacity:0,y:-7*p,rotation:-dir*12});
      to(crown,{y:0,rotation:0},4.08,.23,'power2.in');
      c.squash(A(4.31),.89,D(.07));
      to(crown,{y:-p,rotation:dir*7},4.31,.11,'power2.out');
      c.squash(A(4.38),1,D(.2));
      to(crown,{y:0,rotation:0},4.42,.16,'power2.in');
      to(c.rig,{y:.5*p},4.31,.07);to(c.rig,{y:0},4.38,.2,'back.out(1.7)');
    }
    // Proud sword salute, then settle fully back into a reusable standing pose.
    to(c.parts.claws[sword],{y:-3*p,rotation:dir*10},4.5,.16,'power2.out');
    to(blade,{rotation:0},4.5,.16);
    to(c.parts.claws[sword],{x:dir*p,y:-p,rotation:0},4.7,.22);
    to(c.rig,{x:0,y:0,rotation:0,scaleX:1,scaleY:1},4.7,.22);
    to(hs,{scaleX:1,opacity:.19},4.7,.22);
    if(opts.keepOpponent===false){enemy.hide(end);set(fx,{opacity:0},5);}
    c.swordDuel={opponent:enemy,end,impactTimes:impacts.map(A),audio:sounds};
    return end;
  });
})(window);
/**
 * think — scratch head → pace right/left → idea hop → neutral.
 * Load after gsap.min.js + crab.js. c.do(t, 'think', opts) returns c.
 * opts: dur=5.2 (>=3.2), dir='r'|'l', side='r'|'l' (default dir),
 *       distance=5.5*c.px (parent px; 0..8*c.px), questionColor='#5b5574',
 *       ideaColor='#d79a27', symbols=true.
 * The action callback returns t+dur. The shipped Crab 1.0 calls it as
 * (c,t,opts), so the registration below adapts that ABI to (tl,c,t,opts).
 * Owns views, face, claws, legs, rig, squash and a private local pace lane.
 * Leaves c.el's world coordinates/color/props untouched; ends front/stand.
 * DOM is created once while authoring; every visible change is on tl.
 */
(function (global) {
  'use strict';
  const Crab = global.Crab;
  if (!Crab) throw new Error('think: load crab.js first');
  const lanes = new WeakMap();
  const NS = 'http://www.w3.org/2000/svg';

  function node(parent, cls, w, h) {
    const e = document.createElement('div');
    e.className = cls;
    e.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;overflow:visible;pointer-events:none;';
    e.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(e);
    return e;
  }
  function pixels(parent, cls, rows, p, color) {
    const w = Math.max(...rows.map(r => r.length));
    const e = node(parent, cls, w * p, rows.length * p);
    e.style.color = color;
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + rows.length);
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', '100%');
    svg.setAttribute('shape-rendering', 'crispEdges');
    svg.style.display = 'block';
    const path = document.createElementNS(NS, 'path');
    let d = '';
    rows.forEach((row, y) => [...row].forEach((ch, x) => {
      if (ch !== '.') d += 'M' + x + ' ' + y + 'h1v1h-1Z';
    }));
    path.setAttribute('d', d);
    path.setAttribute('fill', 'currentColor');
    svg.appendChild(path);
    e.appendChild(svg);
    return e;
  }
  function lane(c, tl) {
    if (lanes.has(c)) return lanes.get(c);
    const e = node(c.el, 'crab-think-lane', c.width, c.height);
    e.appendChild(c.parts.rotation);
    tl.set(e, {x:0, y:0, rotation:0, opacity:1, immediateRender:true}, 0);
    lanes.set(c, e);
    return e;
  }
  function schedule(tl, c, t, o) {
    const d = o.dur == null ? 5.2 : Number(o.dur);
    const distance = o.distance == null ? 5.5 * c.px : Number(o.distance);
    const dir = o.dir == null ? 'r' : o.dir;
    const side = o.side == null ? dir : o.side;
    if (!Number.isFinite(d) || d < 3.2) throw new Error('think: dur must be >=3.2 seconds');
    if (!Number.isFinite(distance) || distance < 0 || distance > 8*c.px) throw new Error('think: distance must be between 0 and 8*c.px');
    if (!['l','r'].includes(dir) || !['l','r'].includes(side)) throw new Error('think: dir/side must be l or r');
    const p = c.px, sign = dir === 'r' ? 1 : -1, handSign = side === 'r' ? 1 : -1;
    const at = u => t + d * u;
    const move = lane(c, tl), hand = c.parts.claws[side];
    const set = (e, vars, u) => tl.set(e, {...vars, immediateRender:false}, at(u));
    const tween = (e, vars, u, length, ease='power2.inOut') =>
      tl.to(e, {...vars, duration:d*length, ease, immediateRender:false}, at(u));
    const fromTo = (e, from, to, u, length, ease='power2.inOut') =>
      tl.fromTo(e, from, {...to, duration:d*length, ease, immediateRender:false}, at(u));

    // Symbols ride the local pace lane, outside squash/turn: always readable.
    const bubble = node(move, 'crab-think-symbols', 8*p, 10*p);
    bubble.style.left = (c.width - 8*p)/2 + 'px';
    bubble.style.top = -10*p + 'px';
    bubble.style.zIndex = '20';
    const question = pixels(bubble, 'crab-think-question',
      ['.####.','##..##','....##','...##.','..##..','..##..','......','..##..','..##..'], p*.72, o.questionColor || '#5b5574');
    question.style.left = p*1.84+'px';
    question.style.top = p+'px';
    question.style.transformOrigin = '50% 85%';
    question.setAttribute('role','img'); question.setAttribute('aria-label','?');
    const idea = pixels(bubble, 'crab-think-idea',
      ['.###.','.###.','.###.','.###.','.###.','..#..','.....','.###.','.###.'], p*.82, o.ideaColor || '#d79a27');
    idea.style.left = p*1.95+'px';
    idea.style.top = p*.4+'px';
    idea.style.transformOrigin = '50% 85%';
    idea.setAttribute('role','img'); idea.setAttribute('aria-label','!');
    const rays = pixels(bubble, 'crab-think-rays',
      ['#..........#','.##......##.','............','............','............','............','............','##........##'], p*.8, o.ideaColor || '#d79a27');
    rays.style.left = -p*.8+'px'; rays.style.top = p*.3+'px';
    rays.style.transformOrigin = '50% 50%';
    const elbow = pixels(c.parts.clawLayouts[side], 'crab-think-elbow',
      side === 'r' ? ['oo..','ooo.','.ooo','..oo'] : ['..oo','.ooo','ooo.','oo..'],
      p, 'inherit');
    elbow.style.left = (side==='r' ? -2 : 0)*p+'px';
    elbow.style.top = p*.5+'px'; elbow.style.zIndex = '0';
    [question,idea,rays,elbow].forEach(e => {
      e.style.opacity = '0';
      tl.set(e,{opacity:0, immediateRender:true},0);
    });

    // A planted stance travels opposite the lane at exactly the lane speed;
    // the other pair lifts, crosses, then lands. No translation-only sliding.
    function walk(u, length, x0, x1, steps) {
      // Keep the hip inside the narrow three-quarter shell, even on a long pass.
      steps = Math.max(steps, Math.ceil(Math.abs(x1-x0)/(1.4*p))+1);
      c.legs(at(u), 'stand', 0);
      const stepU = length/steps, stride = (x1-x0)/(steps-1);
      let laneX = x0;
      for (let i=0; i<steps; i++) {
        const a = u + i*stepU;
        const nextX = laneX + stride * (i===0 || i===steps-1 ? .5 : 1);
        fromTo(move,{x:laneX},{x:nextX},a,stepU,'none');
        laneX = nextX;
        c.parts.legs.forEach((leg,j) => {
          const planted = j%2 === i%2;
          const start = i===0 ? 0 : (planted ? stride/2 : -stride/2);
          const end = i===steps-1 ? 0 : (planted ? -stride/2 : stride/2);
          const mid = (start+end)/2;
          set(leg,{x:start,y:0,rotation:0},a);
          if (planted) {
            fromTo(leg,{x:start,y:0,rotation:0},{x:end,y:0,rotation:0},a,stepU,'none');
          } else {
            fromTo(leg,{x:start,y:0,rotation:0},{x:mid,y:-p*.85,rotation:(j<2?-1:1)*9},a,stepU/2,'power1.out');
            fromTo(leg,{x:mid,y:-p*.85,rotation:(j<2?-1:1)*9},{x:end,y:0,rotation:0},a+stepU/2,stepU/2,'power1.in');
          }
        });
      }
      c.legs(at(u+length),'stand',0);
    }
    // Prepare: weight shifts into the thinking hand, eyelids narrow.
    set(move,{x:0,y:0},0);
    c.view(at(0),'front',d*.025);
    c.pose(at(0),'stand',d*.035);
    c.face(at(.025),'tired');
    const lean = -handSign*4;
    c.rotate(at(.04),lean,d*.025);
    c.squash(at(.025),.96,d*.04);
    // The shell leans, but each toe stays on the original ground plane.
    c.parts.legs.forEach((leg,i) => {
      const footX = [3,7,13,17][i]*p;
      const toeY = -Math.tan(lean*Math.PI/180)*(footX-c.width/2)/(.96*.96);
      tween(leg,{y:toeY,rotation:-lean},.04,.025);
      // Moving anatomical joints are not stationary spin decorations.
      leg.setAttribute('data-layout-ignore','true');
    });
    if (o.symbols !== false) {
      fromTo(question,{opacity:0,scale:.15,rotation:-12},{opacity:1,scale:1,rotation:0},.035,.06,'back.out(1.5)');
      tween(question,{rotation:7},.13,.06,'sine.inOut');
      tween(question,{rotation:-7},.19,.06,'sine.inOut');
      tween(question,{rotation:0},.25,.05,'sine.inOut');
    }

    // Head contact: the bridge keeps the raised wrist attached to the shell.
    c.claw(at(.065),side,'raised',d*.04);
    tween(hand,{x:-handSign*2.5*p,y:-5*p,rotation:-handSign*14},.105,.025);
    set(elbow,{opacity:1},.105);
    for (let i=0;i<3;i++) {
      const a = .13+i*.042;
      tween(hand,{x:-handSign*2.85*p,y:-5.25*p,rotation:-handSign*22},a,.021,'power1.inOut');
      tween(hand,{x:-handSign*2.5*p,y:-5*p,rotation:-handSign*14},a+.021,.021,'power1.inOut');
      c.face(at(a),'blink');
      c.face(at(a+.015),'tired');
    }
    set(elbow,{opacity:0},.266);
    c.claw(at(.266),side,'down',d*.045);
    c.rotate(at(.266),0,d*.045);
    c.parts.legs.forEach(leg => tween(leg,{y:0,rotation:0},.266,.045));
    c.squash(at(.266),1,d*.045);

    // Three legs of a short pacing loop, with stationary, weighted turns.
    c.face(at(.312),'normal');
    c.view(at(.312),'34-'+dir,d*.018);
    walk(.333,.117,0,sign*distance,4);
    c.squash(at(.45),.93,d*.014);
    c.view(at(.464),'front',d*.012);
    c.view(at(.478),'34-'+(dir==='r'?'l':'r'),d*.012);
    c.squash(at(.464),1,d*.026);
    walk(.49,.17,sign*distance,-sign*distance,6);
    c.face(at(.658),'tired');
    c.squash(at(.66),.92,d*.014);
    c.view(at(.674),'front',d*.012);
    c.view(at(.688),'34-'+dir,d*.012);
    c.squash(at(.674),1,d*.026);
    walk(.70,.07,-sign*distance,0,2);
    c.view(at(.77),'front',d*.024);

    // A thought catches: squat, sharp lift, gravity-led drop, heavy landing.
    c.face(at(.774),'blink');
    c.squash(at(.774),.83,d*.027);
    c.legs(at(.774),'stand',d*.027);
    tween(question,{opacity:0,scale:.35,rotation:15},.774,.027,'power2.in');
    c.face(at(.801),'surprise');
    c.claw(at(.801),side,'raised',d*.036);
    c.claw(at(.801),side==='r'?'l':'r','open',d*.036);
    c.legs(at(.801),'air',d*.023);
    c.squash(at(.801),1.08,d*.035);
    fromTo(move,{y:0},{y:-2.6*p},.801,.044,'power2.out');
    if (o.symbols !== false) {
      fromTo(idea,{opacity:0,scale:.15,y:p},{opacity:1,scale:1,y:0},.801,.065,'back.out(1.6)');
      fromTo(rays,{opacity:0,scale:.7},{opacity:1,scale:1.15},.815,.035,'power2.out');
      tween(rays,{opacity:0,scale:1.25},.85,.075,'power2.out');
    }
    fromTo(move,{y:-2.6*p},{y:0},.845,.046,'power2.in');
    c.face(at(.857),'happy');
    c.legs(at(.88),'stand',d*.011);
    c.squash(at(.891),.84,d*.02);
    c.squash(at(.911),1,d*.04);
    c.face(at(.957),'normal');
    c.claw(at(.957),'l','down',d*.037);
    c.claw(at(.957),'r','down',d*.037);
    tween(idea,{opacity:0,scale:.8},.972,.028,'power2.in');
    set([question,idea,rays,elbow],{opacity:0},1);
    set(move,{x:0,y:0},1);
    c.rotate(at(1),0,0);
    c.squash(at(1),1,0);
    return t+d;
  }
  Crab.action('think', (tl,c,t,opts) => {
    if (tl && tl.el) { opts=t; t=c; c=tl; tl=c.tl; }
    return schedule(tl,c,t,opts || {});
  });
})(window);
/**
 * trophy — gather a heavy cup, heave overhead, celebrate, lower and relax.
 * Load after crab.js. c.do(t, 'trophy', opts).
 * opts: dur=4.4 (>=2.8), side='r'|'l', confetti=28|false (0..48),
 * rays=true, seed=9, palette=[...], cupColor='#f2c64c',
 * rayColor='#e9ba4c', keepCup=true.
 * All positions are rig grid units; no world translation or timers.
 * Uses the installed confetti component's index-derived launch/spin pattern,
 * adapted to pixel chips with an explicit GSAP rise + gravity fall.
 *
 * Rig 1.0 calls actions as (c,t,opts), not (tl,c,t,opts).
 * The adapter accepts either signature and returns tEnd. c.do itself returns c.
 * The rig cannot reach overhead: this extension draws two connected pixel
 * forearms inside squash. Their SVG endpoints and claw tweens share an ease.
 * Arms disappear after the cup returns to the normal one-claw attachment.
 */
(function (global) {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const DEFAULT_PALETTE = ['#dc705c', '#e9ba4c', '#55beb2', '#719eee', '#a874d8'];
  function div(parent, name, w, h) {
    const el = document.createElement('div');
    el.className = 'crab-trophy-' + name;
    el.style.cssText = 'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;overflow:visible;pointer-events:none;';
    el.setAttribute('data-layout-allow-overflow', 'true');
    parent.appendChild(el);
    return el;
  }
  function schedule(tl, c, t, opts) {
    const o = opts || {};
    const d = o.dur == null ? 4.4 : Number(o.dur);
    if (!Number.isFinite(d) || d < 2.8) throw new Error('trophy: dur must be >= 2.8 seconds');
    const side = o.side || 'r';
    if (side !== 'l' && side !== 'r') throw new Error('trophy: side must be l or r');
    const count = o.confetti === false ? 0 : Math.min(48, Math.max(0, Math.floor(Number(o.confetti == null ? 28 : o.confetti) || 0)));
    const seed = Number.isFinite(Number(o.seed)) ? Number(o.seed) : 9;
    const palette = Array.isArray(o.palette) && o.palette.length ? o.palette : DEFAULT_PALETTE;
    const p = c.px, end = t + d, at = f => t + f * d;
    const set = (target, vars, f) => tl.set(target, Object.assign({}, vars, {immediateRender:false}), at(f));
    const to = (target, vars, f, span, ease) => tl.to(target, Object.assign({}, vars, {
      duration:span*d, ease:ease || 'power2.inOut', immediateRender:false
    }), at(f));
    const prep = f => at(f);
    const cupOffset = side === 'r' ? -5.5 : 4.5;
    const free = side === 'r' ? 'l' : 'r';

    // Fixed front view ensures both hands and the cup silhouette stay readable.
    c.view(t, 'front', 0).pose(t, 'stand', 0);
    c.claw(t, 'l', 'grip', 0).claw(t, 'r', 'grip', 0);
    c.hold(t, null, free).hold(t, 'trophy', side).face(t, 'normal');
    const cup = c.parts.props[side].trophy;
    const cupPaths = cup.querySelectorAll('svg path');
    // Paint changes are scheduled too, so changing a repeated call can be sought.
    set(cupPaths[0], {attr:{fill:o.cupColor || '#f2c64c'}}, 0);
    set(cup, {x:0, y:0, rotation:0, scale:1}, 0);
    set(c.parts.claws.l, {x:side === 'l' ? -p : 0, y:side === 'l' ? -p : 0, rotation:0}, 0);
    set(c.parts.claws.r, {x:side === 'r' ? p : 0, y:side === 'r' ? -p : 0, rotation:0}, 0);

    const arms = document.createElementNS(NS, 'svg');
    arms.setAttribute('viewBox', '0 0 20 16');
    arms.setAttribute('width', String(c.width)); arms.setAttribute('height', String(c.height));
    arms.setAttribute('shape-rendering', 'crispEdges');
    arms.setAttribute('data-layout-allow-overflow', 'true');
    arms.classList.add('crab-trophy-arms');
    arms.style.cssText = 'position:absolute;left:0;top:0;overflow:visible;z-index:2;opacity:0;';
    c.parts.squash.appendChild(arms);
    const paths = {};
    ['l','r'].forEach(s => {
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('fill', 'none'); path.setAttribute('stroke', 'currentColor');
      path.setAttribute('stroke-width', '2'); path.setAttribute('stroke-linecap', 'square');
      path.setAttribute('stroke-linejoin', 'miter');
      arms.appendChild(path); paths[s] = path;
    });
    // A rectilinear forearm joins shoulder -> hand. Numeric path interpolation
    // matches the claw's x/y exactly, including at intermediate seek times.
    const armPath = (s, x, y) => {
      const shoulder = s === 'l' ? 1 : 19;
      const handX = (s === 'l' ? 1 : 19) + x;
      const handY = 5 + y;
      return 'M' + shoulder + ' 6 V' + handY + ' H' + handX;
    };
    const initial = {l:[side === 'l' ? -1 : 0, side === 'l' ? -1 : 0], r:[side === 'r' ? 1 : 0, side === 'r' ? -1 : 0]};
    ['l','r'].forEach(s => set(paths[s], {attr:{d:armPath(s, initial[s][0], initial[s][1])}}, 0));
    tl.set(arms, {opacity:0}, 0);
    to(arms, {opacity:1}, .055, .045, 'none');

    function hands(f, span, l, r, ease) {
      ['l','r'].forEach(s => {
        const v = s === 'l' ? l : r;
        to(c.parts.claws[s], {x:v[0]*p, y:v[1]*p, rotation:0}, f, span, ease);
        to(paths[s], {attr:{d:armPath(s, v[0], v[1])}}, f, span, ease);
      });
    }
    function together(f, span, y, ease) { hands(f, span, [4,y], [-4,y], ease); }

    // Gather: both claws take the handles, the cup comes down to chest level.
    c.face(prep(.035), 'blink').face(prep(.065), 'normal');
    together(.065, .105, 1, 'power2.inOut');
    to(cup, {x:cupOffset*p, y:5.5*p}, .065, .105, 'power2.inOut');

    // Anticipation: planted feet, a visible loading dip, a tiny failed first pull.
    c.legs(prep(.17), 'crouch', d*.05);
    c.face(prep(.18), 'angry');
    c.squash(prep(.17), .87, d*.09);
    together(.17, .09, 3.2, 'power2.in');
    together(.26, .04, 2.4, 'power1.out');

    // Heave: slow first half, sharp last half; the base clears the whole head.
    together(.30, .045, -5, 'power2.in');
    c.face(prep(.335), 'surprise');
    c.squash(prep(.30), 1.035, d*.08);
    c.legs(prep(.30), 'stand', d*.08);
    together(.345, .05, -15.5, 'power3.out');
    c.face(prep(.395), 'happy');

    // Recoil and settle. Cup weight bends the elbows without moving the feet.
    together(.395, .055, -14.1, 'power2.inOut');
    c.squash(prep(.395), .96, d*.045);
    together(.45, .045, -14.7, 'power2.out');
    c.squash(prep(.44), 1, d*.055);

    // A proud, barely controlled wobble, then a readable victory hold.
    together(.52, .045, -14.35, 'sine.inOut');
    to(cup, {rotation:side === 'r' ? 4 : -4}, .52, .045, 'sine.inOut');
    together(.565, .045, -14.85, 'sine.inOut');
    to(cup, {rotation:side === 'r' ? -3 : 3}, .565, .045, 'sine.inOut');
    together(.61, .045, -14.7, 'sine.inOut');
    to(cup, {rotation:0}, .61, .045, 'sine.inOut');
    c.face(prep(.665), 'blink').face(prep(.685), 'happy');

    // Lower and transfer back to the native stem attachment. The extra arms
    // retire while the normal claws regain their exact rig coordinates.
    together(.73, .085, 1, 'power2.inOut');
    c.squash(prep(.76), .97, d*.055);
    c.squash(prep(.815), 1, d*.065);
    hands(.815, .085,
      side === 'l' ? [-1,-1] : [0,0],
      side === 'r' ? [1,-1] : [0,0], 'power2.inOut');
    to(cup, {x:0, y:0, rotation:0}, .815, .085, 'power2.inOut');
    to(arms, {opacity:0}, .87, .03, 'none');
    c.claw(prep(.90), free, 'down', d*.04);
    c.claw(prep(.90), side, 'grip', d*.04);
    c.legs(prep(.90), 'stand', d*.04);

    // Rays live behind the original rig, anchored to this actor in world units.
    c.parts.rotation.style.zIndex = '2';
    const rayField = div(c.el, 'rays', 1, 1);
    rayField.style.left = 10*p + 'px'; rayField.style.top = -6*p + 'px';
    rayField.style.zIndex = '0'; rayField.style.opacity = '0';
    tl.set(rayField, {opacity:0, scale:.7, rotation:0}, 0);
    if (o.rays !== false) {
      for (let i=0; i<12; i++) {
        const ray = div(rayField, 'ray', 5*p, .8*p);
        ray.style.background = o.rayColor || '#e9ba4c';
        const a = i*Math.PI/6;
        tl.set(ray, {x:Math.cos(a)*11.5*p-2.5*p, y:Math.sin(a)*11.5*p-.4*p, rotation:i*30}, 0);
      }
      to(rayField, {opacity:.7, scale:1}, .385, .085, 'power3.out');
      to(rayField, {rotation:8, scale:1.045}, .47, .23, 'sine.inOut');
      to(rayField, {opacity:0, scale:1.12}, .70, .11, 'power2.in');
    }

    // Adapted catalog confetti: fixed index launch, no callbacks or randomness.
    // Orthogonal x/y tweens produce a rise, apex, accelerating gravity fall.
    const field = div(c.el, 'confetti', 1, 1);
    field.style.left = 10*p + 'px'; field.style.top = -10*p + 'px'; field.style.zIndex = '8';
    for (let i=0; i<count; i++) {
      const chip = div(field, 'chip', p*(i%3 === 0 ? .65 : .4), p*(i%2 === 0 ? .4 : .75));
      chip.style.background = palette[i%palette.length]; chip.style.opacity = '0';
      const h = ((i*17 + seed*13)%31 +31)%31 / 31;
      const x = Math.cos((i+seed)*.83) * p*(8 + h*7);
      const peak = -p*(3.4 + ((i*7+seed)%11+11)%11*.65);
      const fall = p*(12 + h*9);
      const spin = 180 + i*37 + seed*11;
      const start = .397 + (i%7)*.003;
      const apex = start + .095 + h*.04;
      const stop = .79 + h*.055;
      tl.set(chip, {opacity:0, x:0, y:0, rotation:0, scale:1}, 0);
      set(chip, {opacity:1}, start);
      to(chip, {x, rotation:spin}, start, stop-start, 'none');
      to(chip, {y:peak}, start, apex-start, 'power2.out');
      to(chip, {y:fall}, apex, stop-apex, 'power2.in');
      to(chip, {opacity:0, scale:.15}, stop-.055, .055, 'power2.in');
    }

    // Two small pixel glints fixed to the cup, never an independent fake cup.
    const star = div(cup, 'glint', 3*p, 3*p);
    star.style.left = 7*p + 'px'; star.style.top = -.5*p + 'px';
    star.style.opacity = '0'; star.style.zIndex = '6';
    const horizontal = div(star, 'glint-h', 3*p, .65*p);
    horizontal.style.top = 1.175*p + 'px'; horizontal.style.background = '#fff8e8';
    const vertical = div(star, 'glint-v', .65*p, 3*p);
    vertical.style.left = 1.175*p + 'px'; vertical.style.background = '#fff8e8';
    tl.set(star, {opacity:0, scale:.2, rotation:0}, 0);
    to(star, {opacity:1, scale:1, rotation:0}, .46, .035, 'power2.out');
    to(star, {opacity:0, scale:.2, rotation:35}, .515, .055, 'power2.in');
    to(star, {opacity:1, scale:.7, rotation:0}, .64, .025, 'power2.out');
    to(star, {opacity:0, scale:.2, rotation:25}, .675, .04, 'power2.in');

    if (o.keepCup === false) {
      to(cup, {opacity:0}, .945, .04, 'power2.in');
      c.hold(end, null, side).claw(prep(.985), side, 'down', d*.015);
    }
    set(arms, {opacity:0}, 1);
    return end;
  }
  Crab.action('trophy', function (a, b, c, d) {
    return a && a.parts ? schedule(a.tl, a, b, c) : schedule(a, b, c, d);
  });
  // Optional direct scheduler for a caller that needs the returned tEnd.
  Crab.trophyAction = schedule;
})(window);
/**
 * typing-side — seated pixel coding, heavy Enter, swivel, wink + OK.
 * Load after local GSAP and crab.js. No other asset or stylesheet required.
 * c.do(t, 'typing-side', {
 *   dur: 5, direction: 'right', accent: '#72d9bd',
 *   code: ['function ship() {', '  crab.code();', '  build();', '  test();', '  return true;', '}', 'ship();'],
 *   wink: true, gesture: true, hideDesk: false
 * });
 *
 * dur: 3..12 seconds; every phase scales proportionally. direction: right/left.
 * code: 2..8 short strings (max 22 characters per line); no HTML is interpreted.
 * accent: CSS color; wink/gesture: booleans; hideDesk: fade PC/desk at the end; keep the supporting stool.
 *
 * Coordinates are relative to the actor's host. Furniture follows c.el, not
 * body/rotation/squash. Right footprint: x=4..40 px-grid units, y=3..23.5.
 * Left footprint: x=-20..16. Owns view, face, pose, claws/arms, legs, squash,
 * and l/r held slots for [t,t+dur]. Finish: seated, front, normal, limbs at rest.
 * Use a clear l/r claw slot. Schedule channels chronologically. Do not move
 * c.el during this action. Repeated calls build separate furniture instances;
 * hide c.typingSide.station on the timeline before reusing one actor.
 *
 * Rig 1.0 dispatches (c,t,opts), while some integrations dispatch (tl,c,t,opts).
 * This adapter supports both, and returns tEnd from the registered callback.
 * Rig 1.0 c.do itself stays chainable and discards callback return values.
 *
 * Terminal cue/reveal approach adapted from registry code-terminal-run:
 * all characters and cue times are built once; only tl tweens/sets at playback.
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const DEFAULT_CODE = ['function ship() {', '  crab.code();', '  build();', '  test();', '  return true;', '}', 'ship();'];

  Crab.action('typing-side', function (tl, c, t, opts) {
    if (!tl || typeof tl.set !== 'function') {
      opts = t || {};
      t = c;
      c = tl;
      tl = c.tl;
    }
    const o = opts || {};
    const d = Number(o.dur ?? 5);
    if (!Number.isFinite(d) || d < 3 || d > 12) throw new Error('typing-side: dur must be 3..12 seconds');
    const direction = o.direction || 'right';
    if (!['right', 'left'].includes(direction)) throw new Error('typing-side: direction must be right or left');
    const dir = direction === 'right' ? 1 : -1;
    const p = c.px, s = d / 5, at = a => t + a * s;
    const near = dir === 1 ? 'r' : 'l', far = near === 'r' ? 'l' : 'r';
    const accent = o.accent || '#72d9bd';
    const lines = (Array.isArray(o.code) ? o.code : DEFAULT_CODE).slice(0, 8).map(v => String(v).slice(0, 22));
    if (lines.length < 2) throw new Error('typing-side: code needs at least two lines');
    const set = (e, v, a) => tl.set(e, {...v, immediateRender: at(a) === 0}, at(a));
    const to = (e, v, a, len, ease = 'power2.inOut') => tl.to(e, {...v, duration:len*s, ease, immediateRender:false}, at(a));
    function box(parent, name, x, y, w, h, color) {
      const e = document.createElement('div');
      e.className = 'typing-side-' + name;
      e.style.cssText = 'position:absolute;left:'+x*p+'px;top:'+y*p+'px;width:'+w*p+'px;height:'+h*p+'px;'+(color?'background:'+color+';':'');
      e.setAttribute('data-layout-allow-overflow','true');
      parent.appendChild(e);
      return e;
    }
    const mirrorX = (x,w) => dir === 1 ? x : 20-x-w;
    const station = box(c.el,'station',0,0,40,24);
    let furnitureParent = station;
    station.style.cssText += 'z-index:1;pointer-events:none;opacity:0;overflow:visible;';
    c.parts.rotation.style.zIndex = '2';
    function furniture(name,x,y,w,h,color) { return box(furnitureParent,name,mirrorX(x,w),y,w,h,color); }
    // Quiet square-pixel stool; the actor stays seated, feet dangling.
    furniture('chair-post',8,15.5,1,8,'#374652');
    furniture('chair-leg-a',5,22.5,4,1,'#374652');
    furniture('chair-leg-b',9,22.5,4,1,'#374652');
    furniture('chair-seat-shadow',5,15,9,1,'#374652');
    furniture('chair-seat',5,14.5,9,.5,'#b6c8bd');
    // Desk remains independent of the actor's recoil.
    const deskRoot = box(station,'desk-workstation',0,0,40,24);
    furnitureParent = deskRoot;
    furniture('desk-leg-a',16,15,1,8.5,'#755442');
    furniture('desk-leg-b',37,15,1,8.5,'#755442');
    furniture('desk-front',15,14.5,25,1,'#97745b');
    furniture('desk-top',14.5,14,25.5,.5,'#ddbd91');
    furniture('monitor-neck',29,12,2,2,'#374652');
    furniture('monitor-foot',26,13.5,8,.5,'#374652');
    const monitor = furniture('monitor',23,3,16,10,'#253440');
    box(monitor,'bezel-left',0,0,.6,10,'#40515c');
    box(monitor,'bezel-top',.6,0,15.4,.6,'#50626b');
    box(monitor,'power',14.7,9.3,.4,.25,accent);
    const screen = box(monitor,'screen',1,1,14,8,'#102831');
    screen.style.overflow = 'hidden';
    box(screen,'chrome',0,0,14,.7,'#244650');
    for(let i=0;i<3;i++) box(screen,'chrome-pixel',.45+i*.55,.25,.25,.25,i===0?'#df8d78':i===1?'#e3c47e':accent);
    const code = box(screen,'code',.6,1.1,13,12);
    code.setAttribute('data-layout-ignore','true'); // Scrolling code is intentionally clipped.
    const rowStep = .88;
    const rows = lines.map((line,i) => {
      const row = box(code,'code-row',0,i*rowStep,13,rowStep);
      row.style.cssText += 'display:flex;white-space:pre;font:400 '+p*.62+'px/'+p*rowStep+'px monospace;color:'+(i%3===0?'#e7bf86':i%3===1?accent:'#d6edf1')+';';
      return Array.from(line).map(char => {
        const e = document.createElement('span');
        e.style.cssText = 'display:block;flex:0 0 '+p*.365+'px;height:'+p*rowStep+'px;opacity:0;';
        e.textContent = char;
        row.appendChild(e);
        return e;
      });
    });
    const caret = box(screen,'caret',.6,1.24,.35,.55,accent);
    const success = box(screen,'success',4.5,1.5,5,5);
    success.style.opacity = '0';
    const tickSvg = document.createElementNS(NS,'svg');
    tickSvg.setAttribute('viewBox','0 0 8 8');
    tickSvg.setAttribute('width','100%'); tickSvg.setAttribute('height','100%');
    tickSvg.setAttribute('shape-rendering','crispEdges');
    const tickPath = document.createElementNS(NS,'path');
    tickPath.setAttribute('fill',accent);
    tickPath.setAttribute('d','M6 1h2v2H6v2H4v2H2V5H0V3h2v2h2V3h2Z');
    tickSvg.appendChild(tickPath);
    success.appendChild(tickSvg);
    // Thick keys depress on the very same contact cue as the claw.
    const keyboard = furniture('keyboard',15,13,10,.95,'#35434d');
    box(keyboard,'keyboard-lip',0,.7,10,.25,'#647a84');
    const keys = [];
    for(let row=0;row<2;row++) for(let col=0;col<8;col++) {
      keys.push(box(keyboard,'key',dir===1?.35+col*1.15:10-(.35+col*1.15)-.9,.15+row*.29,.9,.23,'#d6e0dd'));
    }
    const enterKey = box(keyboard,'enter-key',dir===1?8.35:.35,.15,1.3,.52,accent);

    // One-eye wink, authored on the existing eye joint; never alters crab.js.
    const wink = box(c.parts.eyes,'wink',0,0,20,12);
    wink.style.opacity='0'; wink.style.zIndex='4';
    function eye(rows,x) {
      const svg = document.createElementNS(NS,'svg');
      svg.setAttribute('viewBox','0 0 4 6');
      svg.setAttribute('width',4*p); svg.setAttribute('height',6*p);
      svg.style.cssText='position:absolute;left:'+x*p+'px;top:0;overflow:visible;';
      svg.setAttribute('shape-rendering','crispEdges');
      let path='';
      rows.forEach((row,y)=>Array.from(row).forEach((k,x)=>{if(k==='k')path+='M'+x+' '+y+'h1v1h-1Z';}));
      svg.innerHTML='<path fill="#24232c" d="'+path+'"/>';
      wink.appendChild(svg);
    }
    eye(Crab.drawings.eyes.normal,3);
    eye(Crab.drawings.eyes.closed,13);

    // Exact neutral furniture/face state exists before the requested start.
    tl.set([station,wink,success],{opacity:0,immediateRender:t===0},0);
    tl.set(code,{y:0,opacity:1,immediateRender:t===0},0);
    set(station,{opacity:1},0);
    c.hold(at(0),null,'l').hold(at(0),null,'r');
    c.view(at(0),dir===1?'side-r':'side-l',0);
    c.face(at(0),'normal').pose(at(0),'sit',.25*s);
    c.squash(at(0),1,0);

    // Preparation: reach from the shoulders, lean into the keyboard.
    const handX = dir===1 ? {[near]:3*p,[far]:9*p} : {[near]:-3*p,[far]:-9*p};
    [far,near].forEach((side,i) => {
      c.claw(at(.28),side,'grip',.12*s);
      to(c.parts.claws[side],{x:handX[side],y:p*(i===0?.85:.65),rotation:dir*(i===0?-4:4)},.40,.14);
      const delta = handX[side]/p;
      // Wrist above, pincers below: contact is made by the claw, not its wrist.
      set(c.parts.clawSprites[side].grip,{scaleY:-1,transformOrigin:'50% 50%'},.4);
      set(c.parts.clawArms[side],{opacity:1,x:dir===1?0:(delta-1)*p,scaleX:Math.abs(delta)/5+.25,rotation:0,transformOrigin:'0% 50%'},.4);
    });
    to(c.parts.body,{x:dir*.3*p,y:.2*p,rotation:dir*2},.28,.22);

    const strokes = [.58,.79,1.01,1.23,1.42,1.62,1.84,2.03,2.23,2.43];
    const chunks = rows.flat().filter(e => e.textContent !== ' ');
    const allChars = rows.flat();
    // Spaces stay sized but are not painted. Every glyph cue shares a key impact.
    const glyphChunks = strokes.map((_,i) => chunks.slice(Math.floor(i*chunks.length/strokes.length),Math.floor((i+1)*chunks.length/strokes.length)));
    function press(side,a,index,heavy=false) {
      const hover = side===near?.65:.85;
      to(c.parts.claws[side],{y:(hover-.9)*p,rotation:dir*(side===near?7:-8)},a-.08,.07,'power2.out');
      to(c.parts.claws[side],{y:(hover+.48)*p,rotation:dir*(side===near?-3:3)},a-.01,.045,'power2.in');
      const key = heavy?enterKey:keys[(side===near?1:3)+(index%2)*8];
      to(key,{y:.12*p,backgroundColor:accent},a,.035,'none');
      to(key,{y:0,backgroundColor:heavy?accent:'#d6e0dd'},a+.035,.12,'power2.out');
      to(c.parts.claws[side],{y:hover*p,rotation:dir*(side===near?4:-4)},a+.035,.10,'back.out(1.35)');
    }
    strokes.forEach((a,i) => {
      const side = i%2===0?near:far;
      press(side,a,i);
      if (glyphChunks[i].length) {
      set(glyphChunks[i],{opacity:1},a+.025);
      const frontier = allChars.indexOf(glyphChunks[i][glyphChunks[i].length-1]);
      let row=0,col=0,n=0;
      for(let j=0;j<rows.length;j++) { if(frontier<n+rows[j].length){row=j;col=frontier-n+1;break;} n+=rows[j].length; }
      const scroll = Math.max(0,(row-4)*rowStep)*p;
      to(code,{y:-scroll},a+.025,.12,'power2.out');
      set(caret,{x:col*.365*p,y:row*rowStep*p-scroll,opacity:1},a+.025);
      }
      // Foot-fixed squash, with body recoil following the contact.
      c.squash(at(a),i%3===0?.965:.982,.045*s);
      c.squash(at(a+.045),1,.12*s);
      to(c.parts.body,{y:.42*p,rotation:dir*2.8},a,.045,'power2.in');
      to(c.parts.body,{y:.2*p,rotation:dir*2},a+.045,.12,'power2.out');
    });
    c.face(at(1.13),'blink').face(at(1.25),'normal');

    // Enter has anticipation, a heavier contact, and a clean settle.
    to(c.parts.claws[near],{x:handX[near]+dir*7.5*p,y:-1.8*p,rotation:dir*-12},2.61,.16,'power2.out');
    to(c.parts.clawArms[near],{scaleX:(Math.abs(handX[near]/p)+7.5)/5+.25,x:dir===1?0:(handX[near]/p-8.5)*p},2.61,.16);
    to(c.parts.body,{x:0,y:0,rotation:dir*-2},2.60,.17);
    to(c.parts.claws[near],{y:1.2*p,rotation:dir*6},2.78,.07,'power3.in');
    to(enterKey,{y:.16*p},2.85,.04,'none');
    to(enterKey,{y:0},2.89,.18,'back.out(1.3)');
    c.squash(at(2.85),.91,.06*s).squash(at(2.91),1,.23*s);
    to(c.parts.body,{x:dir*.4*p,y:.5*p,rotation:dir*4},2.85,.06,'power2.in');
    to(c.parts.body,{x:0,y:0,rotation:0},2.91,.24,'back.out(1.2)');
    to(c.parts.claws[near],{y:.65*p,rotation:0},2.86,.19,'power2.out');
    to(code,{opacity:.15},2.94,.14);
    set(caret,{opacity:0},2.94);
    to(success,{opacity:1,scale:1.08},2.98,.16,'power2.out');
    to(success,{scale:1},3.14,.16,'power2.out');
    c.face(at(2.99),'happy');

    // Withdraw BEFORE swiveling: no hands left at the old side-view layout.
    [far,near].forEach(side=>{
      to(c.parts.claws[side],{x:0,y:-p,rotation:0},3.16,.18);
      to(c.parts.clawArms[side],{opacity:0,scaleX:1,x:0},3.16,.18);
      set(c.parts.clawSprites[side].grip,{scaleY:1},3.34);
    });
    to(c.parts.body,{x:dir*-.35*p,y:0,rotation:dir*-3},3.18,.14);
    c.view(at(3.36),'front',.42*s);
    c.squash(at(3.36),.96,.11*s).squash(at(3.47),1,.22*s);
    // A dangling foot follows the swivel torque and falls back to rest.
    to(c.parts.legs[dir===1?3:0],{rotation:dir*16,y:-.4*p},3.36,.17);
    to(c.parts.legs[dir===1?3:0],{rotation:0,y:0},3.53,.25,'power2.out');
    to(c.parts.body,{x:0,y:0,rotation:0},3.50,.28);

    // OK is the rig's ring-shaped grip, raised next to the face.
    c.face(at(3.8),'normal');
    c.claw(at(3.8),far,'down',.18*s);
    if(o.gesture!==false) {
      c.claw(at(3.8),near,'grip',.08*s);
      to(c.parts.claws[near],{x:dir*p,y:-5.6*p,rotation:dir*-12},3.88,.20,'back.out(1.4)');
      to(c.parts.claws[near],{rotation:dir*-6},4.10,.10);
      to(c.parts.claws[near],{rotation:dir*-12},4.20,.11);
    } else c.claw(at(3.8),near,'down',.18*s);
    if(o.wink!==false) {
      set(c.parts.faceViews.front,{opacity:0},4.08);
      set(wink,{opacity:1},4.08);
      set(wink,{opacity:0},4.38);
      set(c.parts.faceViews.front,{opacity:1},4.38);
    }
    c.face(at(4.38),'happy');
    // Clear ending: gesture settles, smile eases to a neutral seated front.
    c.claw(at(4.62),near,'down',.25*s);
    c.face(at(4.87),'normal');
    to(c.parts.body,{x:0,y:0,rotation:0},4.65,.25);
    set([c.parts.clawArms.l,c.parts.clawArms.r],{opacity:0,scaleX:1,x:0,transformOrigin:'50% 50%'},4.90);
    if(o.hideDesk===true) to(deskRoot,{opacity:0},4.72,.28);
    c.typingSide = {station, desk:deskRoot, screen, keyboard, wink, end:t+d};
    return t+d;
  });
})();
/**
 * victory-dance — two weighted jumps, four toe-taps, a final hop and a quiet return.
 * Load AFTER gsap.min.js and crab.js. Author once: c.do(t, 'victory-dance', opts).
 *
 * opts: dur=4.8 (2.8..12 seconds), direction='r' ('l'/'r'/-1/1),
 *       strength=1 (.6..1.4), confetti=true, confettiCount=40 (0..64),
 *       sparks=true, shadow=true, seed=17 (uint32),
 *       palette=['#e9ba4c','#a462d6','#48c1b7','#e25b64','#5a91e5'].
 * Reserve x=-10*px..30*px, y=-18*px..18*px relative to c.el (max strength).
 * Owns view, face, rig, rotation, gait, squash, legs and both claws for [t,t+dur].
 * Starts/ends front, stand, normal, down; preserves host position, color and props.
 * All DOM is built once while authoring; ALL animation is appended to supplied tl.
 * Uses a local adaptation of the installed HyperFrames registry confetti component
 * (compositions/components/confetti.html): square particles, finite flight + gravity.
 *
 * Crab 1.0 dispatches (c,t,opts); the adapter also accepts (tl,c,t,opts).
 * The action callback returns tEnd. Crab 1.0's c.do() itself stays chainable.
 */
(function(global) {
  'use strict';
  if (!global.Crab) throw new Error('victory-dance: load crab.js first');

  function victoryDance(tl, c, t, opts = {}) {
    // Compatibility with the frozen Crab 1.0 dispatcher, without changing the rig.
    if (tl && tl.el && typeof c === 'number') {
      opts = t || {};
      t = c;
      c = tl;
      tl = c.tl;
    }
    const dur = opts.dur ?? 4.8;
    if (!Number.isFinite(dur) || dur < 2.8 || dur > 12)
      throw new RangeError('victory-dance: dur must be 2.8..12 seconds');
    if (!Number.isFinite(t) || t < 0 || !c || !tl)
      throw new TypeError('victory-dance: timeline, actor and nonnegative time required');
    const p = c.px, k = dur / 4.8, at = s => t + s*k;
    const dir = opts.direction === 'l' || opts.direction === -1 ? -1 : 1;
    const strength = Math.max(.6, Math.min(1.4, Number(opts.strength) || 1));
    const pal = Array.isArray(opts.palette) && opts.palette.length
      ? opts.palette : ['#e9ba4c','#a462d6','#48c1b7','#e25b64','#5a91e5'];
    const count = Math.max(0, Math.min(64, Math.round(opts.confettiCount ?? 40)));
    let seed = (opts.seed ?? 17) >>> 0;
    const random = () => {
      seed = (Math.imul(seed,1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    const set = (node, values, s) => tl.set(node,
      {...values, immediateRender:at(s) === 0}, at(s));
    const tween = (node, values, s, d, ease='power2.inOut') => tl.to(node,
      {...values, duration:d*k, ease, immediateRender:false}, at(s));
    function div(parent, cls, w, h) {
      const e = document.createElement('div');
      e.className = 'crab-victory-' + cls;
      e.style.cssText = 'position:absolute;left:0;top:0;width:'+w+'px;height:'+h+
        'px;pointer-events:none;overflow:visible;opacity:0;';
      e.setAttribute('data-layout-allow-overflow','true');
      e.setAttribute('data-layout-ignore','true');
      parent.appendChild(e);
      tl.set(e,{opacity:0},0);
      return e;
    }
    const fx = div(c.el, 'fx', c.width, c.height);
    fx.style.zIndex = '0';
    c.parts.rotation.style.zIndex = '2';
    set(fx, {opacity:1}, 0);
    set(fx, {opacity:0}, 4.8);

    const shadow = opts.shadow === false ? null : div(fx,'shadow',14*p,1.2*p);
    if (shadow) {
      shadow.style.left = 3*p+'px'; shadow.style.top = 15.95*p+'px';
      shadow.style.background = '#564239';
      shadow.style.clipPath = 'polygon(15% 0,85% 0,85% 20%,100% 20%,100% 80%,85% 80%,85% 100%,15% 100%,15% 80%,0 80%,0 20%,15% 20%)';
      shadow.style.transformOrigin = '50% 50%';
      set(shadow,{opacity:.16,scaleX:1,scaleY:1},0);
      tween(shadow,{opacity:0},4.58,.22,'none');
    }
    function shadowFlight(s, rise, fall, amount) {
      if (!shadow) return;
      tween(shadow,{scaleX:.6+amount*.06,scaleY:.7,opacity:.065},s,rise,'power2.out');
      tween(shadow,{scaleX:1.12,scaleY:1,opacity:.20},s+rise,fall,'power2.in');
      tween(shadow,{scaleX:1,opacity:.16},s+rise+fall,.14,'power2.out');
    }

    // Connected, fork-shaped raised claws; extra travel is limited to one pixel.
    function arms(s, d=.12, lift=0, tilt=0) {
      ['l','r'].forEach(side=>{
        Object.entries(c.parts.clawSprites[side]).forEach(([name,node])=>
          set(node,{opacity:name==='raised'?1:0},s));
        set(c.parts.clawArms[side],{opacity:0},s);
        tween(c.anchors[side],{x:0,y:-p},s,d);
      });
      tween(c.parts.claws.l,{x:0,y:-(4+lift)*p,rotation:-12-tilt},s,d);
      tween(c.parts.claws.r,{x:0,y:-(4+lift)*p,rotation:12+tilt},s,d);
    }
    // Crouch sprites are shorter than standing legs. Extend their upper joint,
    // so the ground correction below never opens a hole under the shell.
    const links=c.parts.legs.map(e=>{
      const link=div(e,'upper-link',2*p,2*p);
      link.style.top=-p+'px'; link.style.background='currentColor';
      return link;
    });
    function crouch(s,d=.2,depth=.82) {
      set(links,{opacity:1},s);
      c.squash(at(s),depth,d*k);
      // Switch only the drawing; one tween owns each joint's transform.
      c.parts.legs.forEach((e,i)=>{
        Object.entries(c.parts.legSprites[i]).forEach(([name,node])=>
          set(node,{opacity:name==='crouch'?1:0},s));
        // Crouch art is 3 pixels high: toes end at the 16-pixel ground line.
        tween(e,{x:0,y:p,rotation:0},s,d);
      });
    }
    function land(s, recovery=.2) {
      set(links,{opacity:0},s);
      c.legs(at(s),'stand',.07*k).squash(at(s),.79,.07*k);
      c.rotate(at(s),0,.07*k);
      tween(c.parts.gait,{y:0},s,.07,'none');
      c.squash(at(s+.07),1.035,(recovery-.07)*k);
      c.squash(at(s+recovery),1,.10*k);
      for (let i=0;i<6;i++) {
        const e=div(fx,'landing-pixel',.42*p,.42*p);
        e.style.background = i%2 ? '#e9ba4c' : '#bd9278';
        const sign=i<3?-1:1, n=i%3;
        set(e,{x:(10+sign*(6+n))*p,y:15.7*p,opacity:.7,scale:1},s);
        tween(e,{x:(10+sign*(7.6+n*1.2))*p,y:(15.2-n*.15)*p,
          opacity:0,scale:.3},s,.22,'power2.out');
      }
    }
    function jump(s,rise,fall,height,spin) {
      set(links,{opacity:0},s+.10);
      c.legs(at(s),'air',.10*k);
      c.squash(at(s),1.09,.11*k);
      arms(s,.12,1,9);
      tween(c.parts.gait,{y:-height*p*strength},s,rise,'power2.out');
      tween(c.parts.gait,{y:0},s+rise,fall,'power2.in');
      c.rotate(at(s),spin*dir,.15*k);
      c.rotate(at(s+rise+fall-.12),0,.12*k);
      shadowFlight(s,rise,fall,height);
    }

    // Anticipation: blink, pull claws in, compress against planted toes.
    c.view(at(0),'front',0).pose(at(0),'stand',0).rotate(at(0),0,0)
      .squash(at(0),1,0).face(at(0),'normal');
    set(c.parts.gait,{x:0,y:0},0);
    c.face(at(.10),'blink');
    crouch(.08,.24,.78);
    c.face(at(.28),'happy');
    jump(.32,.27,.33,5.4,-6);
    land(.92,.16);

    // A bigger second jump; energy reloads from the first landing.
    c.claw(at(1.10),'l','grip',.12*k).claw(at(1.10),'r','grip',.12*k);
    crouch(1.16,.22,.75);
    jump(1.38,.33,.41,8.0,7);
    land(2.12,.14);
    c.pose(at(2.32),'victory',.10*k);

    // Four weight shifts; the free pair of feet lifts, supporting feet stay down.
    for (let n=0;n<4;n++) {
      const s=2.44+n*.26, sign=(n%2?-1:1)*dir;
      c.legs(at(s),'stand',0);
      tween(c.rig,{x:sign*.32*p,rotation:sign*4},s,.10,'power2.out');
      c.parts.legs.forEach((e,i)=>{
        const support = sign<0 ? i<2 : i>=2;
        let target={x:-sign*.45*p,y:-.9*p,rotation:-sign*20};
        if (support) {
          // Inverse of the shell transform at the planted toe.
          // Standing toe = (layoutX+.5px,16px); leg pivot = (1px,12px).
          const a=sign*4*Math.PI/180, baseX=[2,6,12,16][i]*p;
          const q=baseX+.5*p-sign*.32*p-10*p;
          const footX=p-Math.cos(a)*.5*p+Math.sin(a)*4*p;
          const footY=Math.sin(a)*.5*p+Math.cos(a)*4*p;
          target={x:10*p+Math.cos(a)*q-baseX-footX,
            y:16*p-Math.sin(a)*q-12*p-footY,rotation:-sign*4};
        } else {
          set(c.parts.legSprites[i].stand,{opacity:0},s);
          set(c.parts.legSprites[i].step,{opacity:1},s);
          set(c.parts.legSprites[i].step,{opacity:0},s+.26);
          set(c.parts.legSprites[i].stand,{opacity:1},s+.26);
        }
        tween(e,target,s,.10,'power2.out');
        tween(e,{x:0,y:0,rotation:0},s+.13,.13,'power2.in');
      });
      // Alternating arm pumps lag the weight shift by one frame at 30 fps.
      const lead=sign<0?'l':'r', trail=lead==='l'?'r':'l';
      tween(c.parts.claws[lead],{y:-5*p,rotation:sign*22},s+.033,.10);
      tween(c.parts.claws[trail],{y:-3.6*p,rotation:-sign*8},s+.033,.10);
      tween(c.rig,{x:0,rotation:0},s+.13,.13,'power2.in');
    }
    // Turns happen only in flight, where no toe needs to remain planted.
    c.view(at(3.66),dir<0?'34-l':'34-r',.12*k);
    c.view(at(3.93),'front',.13*k);
    c.legs(at(3.48),'stand',0);

    // The last short hop is a punchline, then the whole rig returns to rest.
    crouch(3.48,.18,.83);
    c.face(at(3.55),'closed');
    c.face(at(3.66),'happy');
    jump(3.66,.20,.26,4.3,-4);
    land(4.12,.14);
    c.pose(at(4.38),'victory',.12*k);
    c.face(at(4.58),'blink');
    c.pose(at(4.58),'stand',.22*k).squash(at(4.58),1,.22*k)
      .rotate(at(4.58),0,.22*k);
    c.face(at(4.72),'normal');
    tween(c.parts.gait,{x:0,y:0},4.58,.22,'none');

    // Seeded finite confetti. Nodes exist before playback; no callbacks or timers.
    function confetti(s, n, originY) {
      for (let i=0;i<n;i++) {
        const e=div(fx,'confetti',(.45+random()*.20)*p,(.70+random()*.35)*p);
        e.style.background = pal[i%pal.length];
        const sign=i%2?-1:1;
        const ox=(10+sign*(6+random()*2))*p;
        const dx=sign*(2.5+random()*5)*p*strength;
        const apex=(-4-random()*4)*p*strength;
        const rotation=sign*(100+random()*180);
        const delay=i%5*.014, start=s+delay, up=.36+random()*.18;
        const down=1.10+random()*.40;
        set(e,{x:ox,y:originY*p,rotation:0,opacity:1,scaleX:1,scaleY:1},start);
        tween(e,{x:ox+dx*.56,y:originY*p+apex,rotation:rotation*.40},
          start,up,'power2.out');
        tween(e,{x:ox+dx,y:(15.7-random()*.5)*p,rotation},
          start+up,down,'power2.in');
        tween(e,{scaleX:.35},start+up*.55,.13,'sine.inOut');
        tween(e,{scaleX:1},start+up*.55+.13,.13,'sine.inOut');
        tween(e,{opacity:0},start+up+down-.18,.18,'none');
      }
    }
    if (opts.confetti !== false && count) {
      confetti(.44,Math.ceil(count*.65),-1.6);
      confetti(1.51,Math.floor(count*.35),-3);
    }

    // Pixel-cross sparks attach to actual moving claws, including every turn.
    if (opts.sparks !== false) {
      ['l','r'].forEach((side,j)=>{
        [ .48,1.59,3.82 ].forEach((s,n)=>{
          const spark=div(c.anchors[side],'spark',2.1*p,2.1*p);
          spark.style.left=(j?1.4:-2.5)*p+'px';
          spark.style.top=-3.1*p+'px'; spark.style.zIndex='10';
          spark.innerHTML='<svg viewBox="0 0 7 7" width="100%" height="100%" shape-rendering="crispEdges"><path fill="'+(n===1?'#f0b542':'#e9ba4c')+'" d="M3 0h1v2h1v1h2v1H5v1H4v2H3V5H2V4H0V3h2V2h1Z"/><path fill="#fff8e8" d="M3 3h1v1H3Z"/></svg>';
          set(spark,{opacity:1,scale:.45,rotation:0},s);
          tween(spark,{scale:1.05,rotation:j?-15:15},s,.10,'power2.out');
          tween(spark,{scale:.25,opacity:0,rotation:j?-25:25},s+.10,.16,'power2.in');
        });
      });
    }
    return t + dur;
  }
  global.Crab.action('victory-dance', victoryDance);
})(window);
/**
 * wave-hello — a planted, cheerful greeting with one hop and a claw wave.
 * Load after gsap.min.js and crab.js. Crab 1.0 calls actions as (c, t, opts),
 * so the supplied timeline is c.tl (NOT a separate first argument).
 *
 * c.do(.7, 'wave-hello', { dur:3.6, side:'r', waves:3, hop:4.4 });
 *
 * opts:
 *   dur      2.4..8 seconds; default 3.6. End = t + dur.
 *   side     'r' | 'l'; screen-right/left claw in the front view.
 *   waves    integer 1..4; default 3, decreasing amplitude.
 *   hop      2..6 rig pixels; default 4.4 (multiply by c.px for CSS pixels).
 *   smile    boolean; default true. Action-local pixel smile is removed at end.
 *   shadow   boolean; default false. Optional ground shadow stays on c.el.
 *   text     optional short greeting, at most 24 characters.
 *   endFace  'happy' | 'normal'; default 'happy'.
 *
 * Owns view, pose, squash, rotation, legs, both claws and face for [t,t+dur].
 * Turns to front, starts/ends standing. Does not change c.el x/y or its color.
 * Leave the waving claw empty. Schedule actor channels chronologically and
 * do not overlap this action with other actions/turns/walking.
 *
 * Phases, normalized:
 *   0-.15 notice + planted compression; .15-.41 hop;
 *   .28-.78 three waves (first one airborne); .41-.56 landing recoil;
 *   .78-.94 hand down + settle; .94-1 friendly final hold.
 * All DOM is prebuilt once at scheduling time. All changes are tl tweens.
 * The callback returns t+dur; Crab 1.0 c.do itself still returns the actor.
 */
(function (global) {
  'use strict';
  const extras = new WeakMap();
  const NS = 'http://www.w3.org/2000/svg';
  const clampError = (name, value, lo, hi) => {
    if (!Number.isFinite(value) || value < lo || value > hi) {
      throw new Error('wave-hello: ' + name + ' must be in ' + lo + '..' + hi);
    }
  };

  function build(c) {
    if (extras.has(c)) return extras.get(c);
    const px = c.px;
    const smile = document.createElementNS(NS, 'svg');
    smile.setAttribute('class', 'crab-wave-smile');
    smile.setAttribute('viewBox', '0 0 4 3');
    smile.setAttribute('shape-rendering', 'crispEdges');
    smile.setAttribute('aria-hidden', 'true');
    smile.style.cssText = 'position:absolute;display:block;left:' + 8*px +
      'px;top:' + 7*px + 'px;width:' + 4*px + 'px;height:' + 3*px +
      'px;overflow:visible;pointer-events:none;z-index:3;opacity:0;';
    const grin = document.createElementNS(NS, 'path');
    grin.setAttribute('fill', '#24232c');
    grin.setAttribute('d', 'M0 0h1v2H0Z M3 0h1v2H3Z M1 2h2v1H1Z');
    smile.appendChild(grin);
    c.parts.body.appendChild(smile);

    // A small shoulder bridge keeps the raised pincer connected at either
    // sweep extreme. It is attached to the view-owned layout, not the world.
    const bridges = {};
    ['l', 'r'].forEach(side => {
      const bridge = document.createElement('div');
      bridge.className = 'crab-wave-bridge-' + side;
      bridge.setAttribute('data-layout-allow-overflow', 'true');
      bridge.style.cssText = 'position:absolute;left:' +
        (side === 'l' ? -2*px : 0) + 'px;top:' + -5*px +
        'px;width:' + 4*px + 'px;height:' + 7*px +
        'px;pointer-events:none;opacity:0;transform-origin:50% 100%;';
      const arm = document.createElementNS(NS, 'svg');
      arm.setAttribute('viewBox', '0 0 4 7');
      arm.setAttribute('width', '100%');
      arm.setAttribute('height', '100%');
      arm.setAttribute('shape-rendering', 'crispEdges');
      arm.style.display = 'block';
      const paint = document.createElementNS(NS, 'path');
      const rows = ['..oo','..oo','..oo','..oo','.ooo','oooo','oo..'];
      let pixels = '';
      rows.forEach((row, y) => {
        const line = side === 'l' ? Array.from(row).reverse().join('') : row;
        Array.from(line).forEach((cell, x) => {
          if (cell === 'o') pixels += 'M'+x+' '+y+'h1v1h-1Z';
        });
      });
      paint.setAttribute('d', pixels);
      paint.setAttribute('fill', 'currentColor');
      arm.appendChild(paint);
      bridge.appendChild(arm);
      c.parts.clawLayouts[side].insertBefore(bridge, c.parts.claws[side]);
      bridges[side] = bridge;
    });

    const shadow = document.createElement('div');
    shadow.className = 'crab-wave-shadow';
    shadow.setAttribute('data-layout-ignore', 'true');
    shadow.style.cssText = 'position:absolute;left:' + 2*px + 'px;top:' +
      15.6*px + 'px;width:' + 16*px + 'px;height:' + px +
      'px;border-radius:50%;background:#75695d;pointer-events:none;opacity:0;z-index:0;';
    c.el.insertBefore(shadow, c.parts.rotation);
    c.tl.set([smile, shadow, bridges.l, bridges.r],
      {opacity:0, immediateRender:true}, 0);
    const nodes = {smile, bridges, shadow};
    extras.set(c, nodes);
    return nodes;
  }

  global.Crab.action('wave-hello', (c, t, opts = {}) => {
    const dur = opts.dur ?? 3.6;
    const side = opts.side ?? 'r';
    const waves = opts.waves ?? 3;
    const hop = opts.hop ?? 4.4;
    const endFace = opts.endFace ?? 'happy';
    clampError('dur', dur, 2.4, 8);
    clampError('hop', hop, 2, 6);
    if (!['l', 'r'].includes(side)) throw new Error('wave-hello: side is l or r');
    if (!Number.isInteger(waves) || waves < 1 || waves > 4) {
      throw new Error('wave-hello: waves is an integer in 1..4');
    }
    if (!['happy', 'normal'].includes(endFace)) {
      throw new Error('wave-hello: endFace is happy or normal');
    }
    if (opts.text != null && Array.from(String(opts.text)).length > 24) {
      throw new Error('wave-hello: text must have at most 24 characters');
    }
    const tl = c.tl, px = c.px, sign = side === 'r' ? 1 : -1;
    const other = side === 'r' ? 'l' : 'r';
    const nodes = build(c);
    const at = phase => t + dur * phase;
    const tween = (target, vars, phase, length, ease = 'power2.inOut') =>
      tl.to(target, {...vars, duration:dur*length, ease,
        immediateRender:false}, at(phase));
    const set = (target, vars, phase) =>
      tl.set(target, {...vars, immediateRender:t === 0 && phase === 0}, at(phase));

    // Notice the viewer and load the spring. Feet stay at the ground baseline.
    c.view(t, 'front', dur*.06);
    c.pose(t, 'stand', 0);
    c.rotate(t, 0, 0);
    c.squash(t, 1, 0);
    c.face(t, 'normal');
    set(nodes.smile, {opacity:0}, 0);
    set([nodes.bridges.l, nodes.bridges.r], {opacity:0, scaleY:.2}, 0);
    set(nodes.shadow, {opacity:opts.shadow ? .18 : 0, scaleX:1, scaleY:1}, 0);
    c.face(at(.055), 'blink');
    c.face(at(.105), 'normal');
    c.squash(at(.06), .84, dur*.09);

    // One parabolic hop in place: ease-out ascent, ease-in descent.
    c.face(at(.15), 'happy');
    // Fold the painted air legs without rotating their pixel columns.
    // The whole pose supplies the airborne tilt; toes do not fan into diamonds.
    c.parts.legs.forEach((leg, i) => {
      set(c.parts.legSprites[i].stand, {opacity:0}, .15);
      set(c.parts.legSprites[i].air, {opacity:1}, .15);
      tween(leg, {x:(i<2 ? -1 : 1)*px, y:-px, rotation:0}, .15, .045);
    });
    set(c.parts.clawSprites[side].down, {opacity:0}, .13);
    set(c.parts.clawSprites[side].raised, {opacity:1}, .13);
    tween(c.parts.claws[side],
      {x:2.2*sign*px, y:-7*px, rotation:36*sign}, .13, .15);
    tween(c.anchors[side], {y:-px}, .13, .15);
    // Keep the supporting hand below the eyes.
    set(c.parts.clawSprites[other].down, {opacity:0}, .15);
    set(c.parts.clawSprites[other].open, {opacity:1}, .15);
    tween(c.parts.claws[other], {x:0, y:0, rotation:-12*sign}, .15, .06);
    set(nodes.bridges[side], {opacity:1}, .13);
    tween(nodes.bridges[side], {scaleY:1}, .13, .15);
    tween(c.rig, {y:-hop*px, rotation:-4*sign}, .15, .13, 'power2.out');
    tween(c.rig, {y:0, rotation:0}, .28, .13, 'power2.in');
    c.squash(at(.15), 1.075, dur*.045);
    c.squash(at(.195), 1, dur*.085);
    if (opts.smile !== false) set(nodes.smile, {opacity:1}, .18);
    if (opts.shadow) {
      tween(nodes.shadow, {scaleX:.68, scaleY:.8, opacity:.09}, .15, .13, 'power2.out');
      tween(nodes.shadow, {scaleX:1.08, scaleY:1, opacity:.22}, .28, .13, 'power2.in');
      tween(nodes.shadow, {scaleX:1, opacity:.18}, .41, .15);
    }

    // Keep the raised physical transform while opening the fingers.
    set(c.parts.clawSprites[side].raised, {opacity:0}, .24);
    set(c.parts.clawSprites[side].open, {opacity:1}, .24);
    const cycle = .5 / waves;
    for (let i = 0; i < waves; i++) {
      const phase = .28 + cycle*i;
      const strength = 1 - .12*i;
      tween(c.parts.claws[side],
        {rotation:-24*sign*strength, y:-7*px}, phase, cycle*.5, 'sine.inOut');
      tween(c.parts.claws[side],
        {rotation:36*sign*strength, y:-7*px}, phase+cycle*.5, cycle*.5, 'sine.inOut');
    }

    // Extend the feet before contact, compress on contact, then damp the recoil.
    c.claw(at(.34), other, 'down', dur*.12);
    c.legs(at(.37), 'stand', dur*.04);
    c.squash(at(.41), .79, dur*.04);
    c.squash(at(.45), 1.045, dur*.065);
    c.squash(at(.515), 1, dur*.045);
    c.squash(at(.58), .988, dur*.05);
    c.squash(at(.63), 1.012, dur*.05);
    c.squash(at(.68), .997, dur*.05);
    c.squash(at(.73), 1, dur*.05);

    if (opts.text) {
      c.say(at(.28), String(opts.text), dur*.48);
      const bubble = c.el.querySelectorAll('.crab-speech');
      bubble[bubble.length-1].style.top = -14*px + 'px';
    }

    // Lower the open hand before changing its silhouette to the resting sprite.
    tween(c.parts.claws[side], {y:0, rotation:0}, .78, .12, 'power3.inOut');
    tween(c.parts.claws[side], {x:0}, .86, .04, 'power2.out');
    tween(nodes.bridges[side], {scaleY:.2}, .78, .12, 'power3.inOut');
    set(nodes.bridges[side], {opacity:0}, .90);
    c.claw(at(.90), side, 'down', 0);
    tween(nodes.smile, {opacity:0}, .90, .04);
    c.face(at(.94), endFace);
    set(c.rig, {x:0, y:0, rotation:0, scaleX:1, scaleY:1}, 1);
    set(c.parts.squash, {scaleX:1, scaleY:1}, 1);
    set([nodes.bridges.l, nodes.bridges.r, nodes.smile], {opacity:0}, 1);
    return t + dur;
  });
})(window);
