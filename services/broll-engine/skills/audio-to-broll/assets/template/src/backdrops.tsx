import React from 'react';
import {random} from 'remotion';
import {useT} from './ui';

/* Cartoon environments. A cartoon scene without a world reads as "crab on a white sheet":
 * put a pale backdrop behind it, a floor under it and let the camera parallax it (px). */

export type BackdropKind = 'warehouse' | 'office' | 'city' | 'lab' | 'server' | 'workshop';

const P = {box: ['#EADBC8', '#E3E7F0', '#DDEBE2', '#F0DFD8', '#E6E0F2'], line: '#D8D5CE', wall: '#F5F3EE', steel: '#DCDEE3', glass: '#DCEBF7', wood: '#E7D5BD', leaf: '#CFE5D2'};

const Warehouse: React.FC = () => (
	<svg width={2600} height={1000} viewBox="0 0 2600 1000">
		{[0, 1, 2].map((r) => (
			<g key={r}>
				<rect x={0} y={170 + r * 290} width={2600} height={16} fill={P.steel} />
				{Array.from({length: 15}).map((_, i) => {
					const h = 90 + random(`wh${r}${i}`) * 110, w = 110 + random(`ww${r}${i}`) * 70;
					return (
						<g key={i}>
							<rect x={30 + i * 172} y={170 + r * 290 - h} width={w} height={h} rx={8} fill={P.box[(i + r) % 5]} />
							<rect x={30 + i * 172 + w / 2 - 12} y={170 + r * 290 - h} width={24} height={h} fill="#fff" opacity={0.45} />
						</g>
					);
				})}
			</g>
		))}
		{Array.from({length: 7}).map((_, i) => <rect key={i} x={i * 430} y={0} width={18} height={1000} fill={P.steel} />)}
	</svg>
);
const Office: React.FC<{t: number}> = ({t}) => (
	<svg width={1800} height={1000} viewBox="0 0 1800 1000">
		<rect x={140} y={60} width={520} height={400} rx={14} fill={P.glass} stroke={P.line} strokeWidth={12} />
		<line x1={400} y1={60} x2={400} y2={460} stroke={P.line} strokeWidth={10} />
		{[0, 1, 2, 3].map((i) => <rect key={i} x={190 + i * 110} y={300 - i * 34} width={80} height={160 + i * 34} fill="#C9D9EC" />)}
		<circle cx={560} cy={140} r={42} fill="#FBE7B4" />
		<rect x={800} y={110} width={150} height={190} rx={6} fill="#EFE7DA" stroke={P.line} strokeWidth={8} />
		<rect x={990} y={150} width={190} height={130} rx={6} fill="#E3E7F0" stroke={P.line} strokeWidth={8} />
		<rect x={1240} y={90} width={330} height={360} rx={10} fill={P.wood} />
		{[0, 1, 2].map((r) => (
			<g key={r}>
				<rect x={1240} y={200 + r * 118} width={330} height={10} fill="#D6C2A6" />
				{[0, 1, 2, 3, 4, 5].map((i) => <rect key={i} x={1262 + i * 48} y={132 + r * 118} width={36} height={68} rx={3} fill={P.box[(i + r) % 5]} />)}
			</g>
		))}
		<rect x={0} y={640} width={1800} height={26} fill={P.wood} />
		<rect x={640} y={500} width={360} height={140} rx={10} fill={P.steel} />
		<rect x={790} y={600} width={60} height={40} fill={P.line} />
		<rect x={660} y={516} width={320} height={100} rx={6} fill="#EEF2F8" />
		{[0, 1, 2].map((i) => <rect key={i} x={680} y={534 + i * 22} width={170 + ((Math.floor(t * 2) + i) % 3) * 40} height={10} rx={5} fill="#CBD5E3" />)}
		<g transform="translate(1160 480)">
			<rect x={0} y={90} width={90} height={70} rx={10} fill={P.wood} />
			<ellipse cx={44} cy={52} rx={46} ry={56} fill={P.leaf} />
			<ellipse cx={14} cy={70} rx={28} ry={36} fill={P.leaf} />
			<ellipse cx={76} cy={72} rx={28} ry={36} fill={P.leaf} />
		</g>
	</svg>
);
const City: React.FC<{t: number}> = ({t}) => (
	<svg width={2400} height={1000} viewBox="0 0 2400 1000">
		<circle cx={1700} cy={200} r={110} fill="#FBE7B4" opacity={0.8} />
		{[[120, 170], [640, 90], [1300, 140], [1980, 110]].map(([x, y], i) => (
			<g key={i} transform={`translate(${x + Math.sin(t * 0.2 + i) * 12} ${y})`} fill="#EDF1F6"><ellipse cx={70} cy={30} rx={70} ry={28} /><ellipse cx={130} cy={22} rx={60} ry={34} /><ellipse cx={190} cy={34} rx={56} ry={24} /></g>
		))}
		{Array.from({length: 22}).map((_, i) => {
			const h = 220 + random(`ct${i}`) * 460, w = 90 + random(`cw${i}`) * 80, x = i * 112;
			return (
				<g key={i}>
					<rect x={x} y={1000 - h} width={w} height={h} fill={i % 2 ? '#E8ECF2' : '#E1E6EE'} />
					{Array.from({length: Math.floor(h / 62)}).map((_, r) => [0, 1, 2].map((c) => <rect key={`${r}${c}`} x={x + 14 + c * 26} y={1000 - h + 18 + r * 58} width={16} height={32} fill={random(`cl${i}${r}${c}`) > 0.72 ? '#FBE7B4' : '#F4F6F9'} />))}
				</g>
			);
		})}
	</svg>
);
const Lab: React.FC<{t: number}> = ({t}) => (
	<svg width={1800} height={1000} viewBox="0 0 1800 1000">
		<path d="M0 90 H620 Q660 90 660 130 V260 Q660 300 700 300 H1800" fill="none" stroke={P.steel} strokeWidth={26} />
		<path d="M0 140 H1040 Q1080 140 1080 180 V340" fill="none" stroke={P.line} strokeWidth={18} />
		{[300, 900].map((x, i) => (
			<g key={i} transform={`translate(${x} 200)`}>
				<circle cx={0} cy={0} r={62} fill="#fff" stroke={P.line} strokeWidth={10} />
				<line x1={0} y1={0} x2={Math.cos(t * 2 + i) * 44} y2={Math.sin(t * 2 + i) * 44} stroke="#E8B8A6" strokeWidth={7} strokeLinecap="round" />
			</g>
		))}
		<rect x={0} y={640} width={1800} height={22} fill={P.steel} />
		{[[160, '#DCEBF7'], [360, '#DDEBE2'], [560, '#F0DFD8'], [1180, '#E6E0F2'], [1400, '#DCEBF7'], [1600, '#F5E8C8']].map(([x, c], i) => (
			<g key={i} transform={`translate(${x} 470)`}>
				<path d="M36 0 H84 V60 L118 150 Q124 170 100 170 H20 Q-4 170 2 150 L36 60Z" fill="#fff" stroke={P.line} strokeWidth={7} />
				<path d="M18 112 H102 L116 152 Q120 164 100 164 H20 Q0 164 4 152Z" fill={c as string} />
				{[0, 1, 2].map((b) => { const ph = (t * 0.8 + b * 0.33 + i * 0.2) % 1; return <circle key={b} cx={40 + b * 22} cy={150 - ph * 60} r={6} fill="#fff" opacity={1 - ph} />; })}
			</g>
		))}
	</svg>
);
const Server: React.FC<{t: number}> = ({t}) => (
	<svg width={2200} height={1000} viewBox="0 0 2200 1000">
		{Array.from({length: 7}).map((_, i) => (
			<g key={i} transform={`translate(${40 + i * 310} 60)`}>
				<rect x={0} y={0} width={270} height={840} rx={14} fill="#E7E9EE" />
				{Array.from({length: 9}).map((_, r) => (
					<g key={r}>
						<rect x={18} y={20 + r * 90} width={234} height={74} rx={8} fill="#F4F5F8" />
						{[0, 1, 2, 3].map((l) => <circle key={l} cx={46 + l * 26} cy={57 + r * 90} r={7} fill={Math.sin(t * (3 + l) + r * 2 + i) > 0.2 ? '#A8E0BC' : '#DDE3E0'} />)}
						<rect x={166} y={50 + r * 90} width={66} height={14} rx={7} fill="#DDE0E6" />
					</g>
				))}
			</g>
		))}
	</svg>
);
const Workshop: React.FC<{t: number}> = ({t}) => (
	<svg width={1800} height={1000} viewBox="0 0 1800 1000">
		<rect x={120} y={70} width={760} height={360} rx={12} fill="#EEE9DF" />
		{Array.from({length: 11}).map((_, i) => (
			<g key={i}>
				<circle cx={160 + i * 70} cy={110} r={7} fill={P.line} />
				<rect x={153 + i * 70} y={118} width={14} height={120 + (i % 3) * 50} rx={7} fill={P.box[i % 5]} />
			</g>
		))}
		{[0, 1].map((i) => (
			<g key={i} transform={`translate(${1090 + i * 280} ${150 + i * 120}) rotate(${(t * (i ? -40 : 30)) % 360})`}>
				{Array.from({length: 8}).map((_, a) => <rect key={a} x={-16} y={-100} width={32} height={40} rx={6} fill={P.steel} transform={`rotate(${a * 45})`} />)}
				<circle r={76} fill={P.steel} /><circle r={28} fill={P.wall} />
			</g>
		))}
		<rect x={0} y={640} width={1800} height={26} fill={P.wood} />
		{[[220, 90], [340, 130], [1300, 110]].map(([x, h], i) => <rect key={i} x={x} y={640 - h} width={100} height={h} rx={8} fill={P.box[i]} />)}
	</svg>
);

/** pale world behind a cartoon scene; px = parallax shift (usually -camX * 0.3) */
export const Backdrop: React.FC<{kind: BackdropKind; y?: number; px?: number; op?: number; blur?: number; scale?: number}> = ({kind, y = 560, px = 0, op = 0.85, blur = 1.6, scale = 1}) => {
	const t = useT();
	return (
		<div style={{position: 'absolute', left: -160 + px, top: y, opacity: op, filter: blur ? `blur(${blur}px)` : undefined, transform: `scale(${scale})`, transformOrigin: '0 0', pointerEvents: 'none'}}>
			{kind === 'warehouse' ? <Warehouse /> : kind === 'office' ? <Office t={t} /> : kind === 'city' ? <City t={t} /> : kind === 'lab' ? <Lab t={t} /> : kind === 'server' ? <Server t={t} /> : <Workshop t={t} />}
		</div>
	);
};

/** floor with a soft band under it: gives the hero a place to stand */
export const Floor: React.FC<{y: number; color?: string; h?: number}> = ({y, color = '#EFEDE8', h = 500}) => (
	<>
		<div style={{position: 'absolute', left: -200, right: -200, top: y, height: h, background: `linear-gradient(${color}, #fff)`}} />
		<div style={{position: 'absolute', left: -200, right: -200, top: y - 3, height: 6, background: '#DDDAD3'}} />
	</>
);
