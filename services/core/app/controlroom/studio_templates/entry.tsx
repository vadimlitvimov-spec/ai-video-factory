import React from 'react';
import {AbsoluteFill, Composition, registerRoot, Sequence, useCurrentFrame} from 'remotion';
import order from './timeline.json';
import {Art, Background, accent} from './scene';

export type Shot = (typeof order.scenes)[number];
export type ArtProps = {shot: Shot, index: number, keyword: string, last: boolean};

// Use a real number if present. Otherwise pick a content word from this phrase.
function focus(line: string) {
  const words = line.match(/[\p{L}\d]+(?:[.,-][\p{L}\d]+)*%?/gu) || [];
  return words.find(w => /\d/.test(w) && w.length <= 10) ||
    words.reduce((a, b) => a.length >= b.length ? a : b, '').slice(0, 15);
}

function Caption({shot}: {shot: Shot}) {
  const frame = useCurrentFrame();
  let chars = 0;
  return <div style={{
    position:'absolute', left:100, right:110, top:1215, height:355, display:'flex',
    justifyContent:'center', alignItems:'center', textAlign:'center',
  }}>
    <div style={{
      fontSize:shot.line.length > 33 ? 65 : shot.line.length > 20 ? 76 : 88,
      fontWeight:800, letterSpacing:'-0.045em', lineHeight:1.12,
      overflowWrap:'anywhere', textWrap:'balance', width:'100%',
      translate:'0 ' + (22 * Math.exp(-frame / 3)) + 'px',
    }}>
      {shot.line.split(' ').map((word,i) => {
        const at = chars / shot.line.length;
        chars += word.length + 1;
        const spoken = frame >= at * shot.duration * .80;
        return <span key={i} style={{color:spoken ? '#181923' : '#888784'}}>{word} </span>;
      })}
    </div>
  </div>;
}

function Progress() {
  const frame = useCurrentFrame();
  return <div style={{position:'absolute', left:136, right:136, top:1630, display:'flex', gap:4}}>
    {order.scenes.map(({start,duration},i) => <div key={i} style={{
      flexGrow:duration, height:7, background:'#dcdad6', borderRadius:10, overflow:'hidden',
    }}>
      <div style={{background:accent, width:100*Math.min(1,Math.max(0,(frame-start+1)/duration))+'%',height:'100%'}}/>
    </div>)}
  </div>;
}

function Film() {
  return <AbsoluteFill style={{fontFamily:'DejaVu Sans, sans-serif', color:'#181923', background:'#fff'}}>
    <Background/>
    <div style={{position:'absolute', top:165, left:115, right:115, height:217,
      display:'grid', placeItems:'center', fontWeight:700, textAlign:'center',
      fontSize:order.title.length>55 ? 34 : 43, lineHeight:1.15,
      textWrap:'balance', overflowWrap:'anywhere', color:'#46464c'}}>
      {order.title}
    </div>
    {order.scenes.map((shot, i) => <Sequence key={i} name={shot.line}
      from={shot.start} durationInFrames={shot.duration}>
      <Art shot={shot} index={i} keyword={focus(shot.line)} last={i===order.scenes.length-1}/>
      <Caption shot={shot}/>
    </Sequence>)}
    <Progress/>
  </AbsoluteFill>;
}

registerRoot(() => <Composition id="FactoryCut" component={Film} width={1080} height={1920}
  fps={order.fps} durationInFrames={order.frames}/>);
