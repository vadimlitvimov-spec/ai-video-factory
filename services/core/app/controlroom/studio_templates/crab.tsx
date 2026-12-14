import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'remotion';
import {C, CrabRig, Cursor, DotGrid, FolderIcon, Tile, Check, type Glyph, k, wob} from './ui';
import {Burst, Cam, Dust, Ripple, Speed} from './motion';
import type {ArtProps} from './entry';

export const accent = C.coral;
export const Background = DotGrid;
const glyph: Record<string,Glyph> = {
  layers:'image', wave:'bolt', type:'text', bars:'letter', orbit:'bolt', play:'play',
};

export function Art({shot,index,keyword,last}: ArtProps) {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const time = frame / fps;
  const length = shot.duration / fps;
  const t = frame / shot.duration;
  const jump = Math.max(0, Math.min(1, (t-.26)/.46));
  const arc = 4*jump*(1-jump);
  const dir = index%2===0 ? 1 : -1;
  const x = 515 + dir*k(t,0,.72,-220,195);
  const y = 1105;
  const color = [C.blue,C.coral,C.green,C.pink][index%4];
  const a = shot.motif;
  const reach = dir>0 ? 710 : 320;
  const land = .72 * length;
  const hit = t>=.72;
  const question = shot.line.includes('?');
  const held = t>.48;
  const tileX = reach + 160*dir*(1-k(t,.04,.47)) - 42*dir*k(t,.48,.72);
  const tileY = 759 - 45 * Math.sin(t*Math.PI) - 46*arc;
  return <Cam keys={[[0,540,960,1],[length*.58,540,943,1.055],[length,540,960,1.01]]}
    hits={[land]} amp={6}>
    <svg width={1080} height={1230} style={{position:'absolute'}}>
      <path d="M119 1105H932" stroke={C.ink} strokeWidth={6} strokeLinecap="round"/>
      <path d="M176 1124H383M715 1124H855" stroke={C.line} strokeWidth={7} strokeLinecap="round"/>
      <g transform={dir>0?'':'translate(1030,0) scale(-1,1)'}>
        {a==='orbit' && <path d="M265 856 Q455 480 725 704" fill="none" stroke={color}
          strokeWidth={7} strokeDasharray="9 16" strokeDashoffset={-t*90}/>}
        {a==='bars' && [0,1,2,3,4].map(n=>{
          const h=(66+n*55)*k(t,n*.075,n*.075+.38);
          return <rect key={n} x={159+91*n} y={1099-h} width={66} height={h} rx={7} fill={color}/>;
        })}
        {a==='wave' && Array.from({length:17},(_,j)=>{
          const h=14+80*Math.abs(Math.sin(j*.6+t*13));
          return <rect key={j} x={185+j*28} y={780-h} width={17} height={h*2} rx={9} fill={color}/>;
        })}
        {a==='play' && [0,1,2].map(n=><path key={n} d="M0 0L45 40L0 80"
          transform={'translate('+(179+n*95+t*88)+',729)'} fill="none" stroke={color}
          strokeLinecap="round" strokeLinejoin="round" strokeWidth={18}/>)}
        {a==='type' && [0,1,2].map(n=><rect key={n} x={185} y={692+n*57} width={(345-52*n)*k(t,.08*n,.08*n+.37)}
          height={24} fill={color} rx={5}/>)}
      </g>
    </svg>
    {a==='layers' && <div style={{position:'absolute', left:dir===1 ? 171 : 560, top:755,
      rotate:(-10*dir+dir*11*k(t,.28,.7))+'deg'}}><FolderIcon w={275}/></div>}
    <div style={{position:'absolute', top:419, left:109, right:143, fontSize:Math.min(99,770/keyword.length),
      fontWeight:900, textAlign:'center', letterSpacing:'-.04em', color:C.ink,
      translate:'0 '+(26*(1-k(t,0,.22)))+'px'}}>
      {keyword}
    </div>
    <Speed on={t<.53} x={x-134*dir} y={959-arc*107} dir={dir} len={92} n={4}/>
    <CrabRig x={x} y={y} u={28} walk={t<.27} hop={130*arc}
      sq={.16*Math.sin(Math.PI*k(t,.14,.27))-.1*arc+wob(time,land,.18)}
      rot={dir*(arc*7+2*Math.sin(t*7))} arms={held ? ['up','up'] : dir===1 ? ['down','mid']:['mid','down']}
      eyes={hit ? (question?'wide':'happy') : held?'up':dir===1?'right':'left'}/>
    <Dust x={x} y={y} at={land}/>
    <div style={{position:'absolute',left:tileX-77,top:tileY-77,rotate:(dir*20*(1-k(t,.2,.65)))+'deg',
      scale:1+wob(time,land,.22),filter:'drop-shadow(0 13px 10px #18192525)'}}>
      {hit&&last&&!question ? <Check s={154}/> :
        <Tile s={154} color={color} g={question?'letter':glyph[a]} letter={question?'?':keyword[0]}/>}
    </div>
    <Burst x={tileX} y={tileY} at={land} r0={95} r1={165} color={color} n={9}/>
    {a==='type' && <Cursor x={tileX+129-81*k(t,.12,.59)} y={tileY+105-61*k(t,.1,.59)}
      clicks={[land]}/>}
    {a==='wave' && <Ripple x={tileX} y={tileY} at={land} r={144} color={color}/>}
  </Cam>;
}
