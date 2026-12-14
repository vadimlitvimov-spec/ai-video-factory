import React from 'react';
import {random} from 'remotion';
import {C, MONO, useT, c01} from './ui';

/* Мультяшные предметы. Каждый должен узнаваться по силуэту без подписи. */

/* ---------- tumbleweed + cobweb ---------- */

export const Tumble: React.FC<{s: number; rot: number}> = ({s, rot}) => (
	<svg width={s} height={s} viewBox="-50 -50 100 100" style={{display: 'block', overflow: 'visible', transform: `rotate(${rot}deg)`}}>
		{Array.from({length: 16}).map((_, i) => {
			const a = random(`tb${i}`) * 6.28, b = a + 1.5 + random(`tc${i}`) * 2.4, r = 26 + random(`td${i}`) * 22;
			return <path key={i} d={`M${Math.cos(a) * r} ${Math.sin(a) * r} Q${Math.cos(a + 1) * 16} ${Math.sin(a + 1) * 16} ${Math.cos(b) * (r - 3)} ${Math.sin(b) * (r - 3)}`} fill="none" stroke={i % 3 ? '#A8824F' : '#C5A06B'} strokeWidth={3.2} strokeLinecap="round" />;
		})}
	</svg>
);
export const Cobweb: React.FC<{s: number; flip?: boolean; op?: number}> = ({s, flip, op = 1}) => (
	<svg width={s} height={s} viewBox="0 0 100 100" style={{display: 'block', transform: flip ? 'scaleX(-1)' : undefined, opacity: op}}>
		{[0, 22, 45, 68, 90].map((a) => {
			const r = (a * Math.PI) / 180;
			return <line key={a} x1={0} y1={0} x2={Math.cos(r) * 118} y2={Math.sin(r) * 118} stroke="#BFC1C9" strokeWidth={1.6} />;
		})}
		{[34, 60, 88].map((d) => <path key={d} d={`M${d} 0 Q${d * 0.78} ${d * 0.22} ${d * 0.92} ${d * 0.38} Q${d * 0.66} ${d * 0.42} ${d * 0.7} ${d * 0.7} Q${d * 0.42} ${d * 0.66} ${d * 0.38} ${d * 0.92} Q${d * 0.22} ${d * 0.78} 0 ${d}`} fill="none" stroke="#BFC1C9" strokeWidth={1.6} />)}
	</svg>
);

/* Копир, запечатанный ящик и цепь убраны 31.10: владелец назвал сцены с ними «дёшево собраны».
 * Предмет рисуем узнаваемым по силуэту или берём настоящий: см. real.tsx. */

/* ---------- magnifier ---------- */
export const Lens: React.FC<{r: number}> = ({r}) => (
	<svg width={r * 2 + 160} height={r * 2 + 160} viewBox={`${-r - 20} ${-r - 20} ${r * 2 + 160} ${r * 2 + 160}`} style={{overflow: 'visible', display: 'block'}}>
		<circle r={r} fill="none" stroke="#2B2B2E" strokeWidth={18} />
		<circle r={r - 11} fill="none" stroke="#fff" strokeWidth={4} opacity={0.5} />
		<line x1={r * 0.72} y1={r * 0.72} x2={r * 0.72 + 110} y2={r * 0.72 + 110} stroke="#8A5A3B" strokeWidth={30} strokeLinecap="round" />
	</svg>
);
