import React from 'react';
import {useCurrentFrame} from 'remotion';
import {Card, ChannelCanvas, CH, CoralBrush, springPop, UiIcon, type UiIconName} from './lib/ChannelTheme';
import type {ArtProps} from './entry';

export const accent = CH.accent;
export const Background = ChannelCanvas;
const icons: Record<string, UiIconName> = {
  orbit:'compass', type:'edit', wave:'chat', layers:'layers', bars:'zap', play:'send',
};

export function Art({shot,index,keyword,last}: ArtProps) {
  const f = useCurrentFrame();
  const t = f / shot.duration;
  const pop = springPop(f, -4, Math.min(16,shot.duration), 1.15);
  const a = shot.motif;
  const primary = [CH.accent,CH.select,CH.green][index%3];
  const turn = index%2 ? -1 : 1;
  const x = 533 + 18 * Math.sin(t*Math.PI) * turn;
  const y = 800 + 12 * Math.cos(t*Math.PI*2);
  const text = a === 'type' ? keyword.slice(0,1+Math.floor(t*2*keyword.length)) : keyword;
  return <>
    <svg width={1080} height={1240} style={{position:'absolute'}}>
      <g transform={'translate('+x+','+y+')'}>
        {a==='orbit' && [0,1,2].map(n=><g key={n} transform={'rotate('+(n*60+t*60*turn)+')'}>
          <ellipse rx={375} ry={179} fill="none" stroke="#262734" strokeWidth={4}/>
          <circle cx={375} r={n===1 ? 41 : 24} fill={n===0 ? CH.gold : primary}/>
        </g>)}
        {(a==='bars'||a==='wave') && Array.from({length:15},(_,j)=>{
          const level = a==='wave' ? .5+.5*Math.sin(t*12+j*.8) : (j+1)/15;
          const h = 175+level*455*springPop(f,-5+j*.35,14,1.15);
          return <rect key={j} x={j*52-381} y={a==='wave' ? -h/2 : 326-h}
            width={34} height={h} fill={j%3===0 ? primary : CH.ink} rx={17}/>;
        })}
        {a==='layers' && [2,1,0].map(n=><rect key={n} x={-292} y={-200} width={584} height={400}
          transform={'rotate('+ ((n-1)*(14+22*pop+6*t))+') translate(0,'+((n-1)*65)+')'}
          fill={[CH.gold,primary,CH.ink][n]} rx={45} stroke="white" strokeWidth={9}/>)}
        {a==='type' && <g transform={'rotate('+ (6-8*pop) +')'}>
          <rect x={-301} y={-290} width={602} height={580} rx={32} fill="#fff" stroke={CH.ink} strokeWidth={6}/>
          {[0,1,2,3].map(n=><rect key={n} x={-231} y={[-184,-124,126,180][n]} height={18}
            width={(n%2?282:460)*springPop(f, n*1.5-2,12)} rx={9} fill={n===0?primary:CH.line}/>)}
        </g>}
        {a==='play' && [0,1,2].map(n=><g key={n} transform={'rotate('+turn*(t*45-25)+')'}>
          <circle r={216+52*n+26*t} fill={n===0?primary:'none'} stroke={CH.ink} strokeWidth={5}
            strokeDasharray={n===0?'none':'48 16'} />
        </g>)}
      </g>
    </svg>
    <Card at={-5} x={x/1080} y={y/1920} w={.61} radius={.047} padY={.022} borderless dark={a==='type'}
      rot={turn*(7-10*pop+2*t)}>
      <div style={{fontSize:Math.min(96,553/keyword.length), fontWeight:900, textAlign:'center',
        color:a==='type' ? '#fff' : CH.ink, letterSpacing:'-.04em'}}>
        {text}{a==='type' && t < .55 ? '▏' : null}
      </div>
      <div style={{display:'grid', placeItems:'center'}}><CoralBrush at={2} width={300} color={primary}/></div>
    </Card>
    <div style={{position:'absolute',left:x+197,top:y-214,padding:26,borderRadius:'50%',
      background:last && t>.70 ? CH.green : primary,border:'10px solid white',
      rotate:(turn*(18-12*pop+8*Math.sin(t*6)))+'deg',scale:pop}}>
      <UiIcon name={last&&t>.70?'check':icons[a]} size={98} color="white"/>
    </div>
  </>;
}
