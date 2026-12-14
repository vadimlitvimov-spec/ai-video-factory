import React from 'react';
import {Img, staticFile, random} from 'remotion';
import {C, SANS, MONO, useT, k, pop, mix, EO, EIO, EI, c01, wob, Crab, GitHubMark, StarIcon, Asterisk, Win} from './ui';
import {AnthropicWord, ModIcon, ModKind} from './logos';

/* ---------- user-made crab illustrations (public/crabs/*.png) ---------- */
export const Sticker: React.FC<{name: string; x: number; y: number; h: number; at: number; out?: number; bob?: boolean; rot?: number; flip?: boolean}> = ({
	name, x, y, h, at, out, bob = true, rot = 0, flip,
}) => {
	const t = useT();
	const p = pop(t, at, 0.45, 1.8);
	const o = out === undefined ? 0 : k(t, out, out + 0.25, 0, 1, EIO);
	if (p <= 0 || o >= 1) return null;
	const b = bob ? Math.sin((t - at) * 5) * 6 : 0;
	const sq = wob(t, at + 0.2, 0.08, 16, 6);
	return (
		<div style={{position: 'absolute', left: x, top: y + b, height: h, transform: `translate(-50%, -100%) scale(${p * (1 - 0.3 * o) * (flip ? -1 : 1)}, ${p * (1 - 0.3 * o) * (1 - sq)}) rotate(${rot}deg)`, transformOrigin: '50% 100%', opacity: 1 - o, filter: `drop-shadow(0 12px 18px rgba(40,25,20,.22))${o > 0 ? ` blur(${(o * 8).toFixed(1)}px)` : ''}`}}>
			<Img src={staticFile(`crabs/${name}.png`)} style={{height: h, display: 'block'}} />
		</div>
	);
};

/* ---------- number badge + GitHub pill + title ---------- */
export const NumBadge: React.FC<{n: number; s?: number}> = ({n, s = 170}) => (
	<div style={{width: s, height: s, borderRadius: s / 2, background: C.coral, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: s * 0.6, fontWeight: 900, boxShadow: '0 20px 40px rgba(217,119,87,.35)'}}>{n}</div>
);
/** number badge + the mod's app icon, side by side */
export const ModTitleBadge: React.FC<{n: number; kind: ModKind; p: number; p2: number}> = ({n, kind, p, p2}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 34}}>
		<div style={{transform: `scale(${p})`}}><NumBadge n={n} s={150} /></div>
		<div style={{transform: `scale(${p2}) rotate(${(1 - Math.min(1, p2)) * -20}deg)`}}><ModIcon kind={kind} s={190} /></div>
	</div>
);
export const GhPill: React.FC<{repo: string; stars?: string; anth?: boolean}> = ({repo, stars, anth}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 14, background: '#1F2328', color: '#fff', borderRadius: 40, padding: '14px 26px 14px 16px', fontFamily: MONO, fontSize: 25, fontWeight: 700, boxShadow: '0 16px 34px rgba(10,10,20,.2)', whiteSpace: 'nowrap'}}>
		<GitHubMark s={36} color="#fff" />
		{repo}
		{stars ? <span style={{display: 'flex', alignItems: 'center', gap: 6, background: '#3A3F46', borderRadius: 20, padding: '2px 12px'}}><StarIcon s={22} />{stars}</span> : null}
		{anth ? <span style={{display: 'flex', alignItems: 'center', gap: 10, background: '#F0EEE6', borderRadius: 20, padding: '4px 16px 4px 10px'}}><Asterisk size={24} /><AnthropicWord h={20} /></span> : null}
	</div>
);
export const Typed: React.FC<{text: string; a: number; b: number; size: number; top: number}> = ({text, a, b, size, top}) => {
	const t = useT();
	const n = Math.round(c01((t - a) / (b - a)) * text.length);
	const on = t < a || t > b ? Math.floor(t * 2.4) % 2 === 0 : true;
	if (t < a - 0.25) return null;
	return (
		<div style={{position: 'absolute', left: 0, right: 0, top, display: 'flex', justifyContent: 'center', alignItems: 'center', fontFamily: MONO, fontSize: size, fontWeight: 800, color: C.ink, letterSpacing: -size * 0.03, whiteSpace: 'pre'}}>
			<span>{text.slice(0, n)}</span>
			<span style={{display: 'inline-block', width: size * 0.52, height: size * 0.97, marginLeft: 6, background: C.coral, borderRadius: 5, opacity: on ? 1 : 0}} />
		</div>
	);
};

/* ---------- wall of text bricks ---------- */
const BRICK_ROWS = 18;
export const BRICKS = Array.from({length: BRICK_ROWS}).flatMap((_, r) => {
	const out: {r: number; x: number; w: number; i: number}[] = [];
	let x = r % 2 ? -90 : -20;
	let i = 0;
	while (x < 1100) {
		const w = 170 + Math.floor(random(`bw${r}-${i}`) * 170);
		out.push({r, x, w, i});
		x += w + 12;
		i++;
	}
	return out;
});
export const TextWall: React.FC<{y0: number; build: [number, number]; crumble?: number; rowH?: number}> = ({y0, build, crumble, rowH = 62}) => {
	const t = useT();
	return (
		<>
			{BRICKS.map((b) => {
				const at = build[0] + ((BRICK_ROWS - 1 - b.r) / BRICK_ROWS) * (build[1] - build[0]) + random(`bd${b.r}-${b.i}`) * 0.08;
				const f = k(t, at, at + 0.28, 0, 1, EI);
				if (f <= 0) return null;
				const land = t > at + 0.28 ? wob(t, at + 0.28, 6, 22, 10) : 0;
				const yRest = y0 + b.r * rowH;
				let x = b.x, y = mix(-120, yRest, f) + land, rot = 0, op = 1;
				if (crumble !== undefined && t > crumble) {
					const d = t - crumble - random(`bc${b.r}-${b.i}`) * 0.25;
					if (d > 0) {
						y += 900 * d * d + 120 * d;
						x += (random(`bx${b.r}-${b.i}`) - 0.5) * 500 * d;
						rot = (random(`br${b.r}-${b.i}`) - 0.5) * 260 * d;
						op = c01(1 - d * 1.4);
					}
				}
				const red = random(`rc${b.r}-${b.i}`) < 0.12, green = !red && random(`gc${b.r}-${b.i}`) < 0.12;
				return (
					<div key={`${b.r}-${b.i}`} style={{position: 'absolute', left: x, top: y, width: b.w, height: rowH - 10, borderRadius: 12, background: red ? '#FDECEC' : green ? '#E8F7EE' : '#fff', border: '1.5px solid #E5E5EA', boxShadow: '0 6px 14px rgba(10,10,20,.07)', transform: `rotate(${rot}deg)`, opacity: op, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 7, padding: '0 14px', boxSizing: 'border-box'}}>
						<div style={{height: 8, borderRadius: 4, width: `${60 + random(`l1${b.r}-${b.i}`) * 35}%`, background: red ? '#F3A5A8' : green ? '#9EDDB5' : '#D6D6DC'}} />
						<div style={{height: 8, borderRadius: 4, width: `${35 + random(`l2${b.r}-${b.i}`) * 45}%`, background: '#E4E4E9'}} />
					</div>
				);
			})}
		</>
	);
};

/* ---------- Claude Code terminal shell ---------- */
export const TermHead: React.FC = () => (
	<div style={{position: 'absolute', left: 30, top: 24, display: 'flex', gap: 20, alignItems: 'center'}}>
		<Crab u={7} outline={false} shadow={false} />
		<div>
			<div style={{fontFamily: SANS, fontSize: 28, fontWeight: 800, color: '#fff'}}>Claude Code <span style={{color: '#77777F', fontWeight: 500, fontSize: 21}}>v2.1</span></div>
			<div style={{fontFamily: MONO, fontSize: 20, color: '#88888F', marginTop: 3}}>Opus 5.5 · ~/landing</div>
		</div>
	</div>
);
export const tl = (sz = 23, col = '#D4D4D9'): React.CSSProperties => ({fontFamily: MONO, fontSize: sz, color: col, whiteSpace: 'pre', lineHeight: '40px'});
export const Dot: React.FC<{c: string}> = ({c}) => <span style={{color: c}}>● </span>;

export const InputBox: React.FC<{y: number; text?: string; glow?: number}> = ({y, text = '', glow = 0}) => {
	const t = useT();
	return (
		<>
			<div style={{position: 'absolute', left: 30, right: 30, top: y, height: 80, borderRadius: 14, border: `2px solid ${glow > 0 ? `rgba(217,119,87,${(0.4 + 0.6 * glow).toFixed(2)})` : '#3A3A40'}`, display: 'flex', alignItems: 'center', paddingLeft: 22, boxSizing: 'border-box', fontFamily: MONO, fontSize: 24, color: '#F2F2F4', whiteSpace: 'pre'}}>
				<span style={{color: '#8A8A92'}}>{'> '}</span>{text}
				<span style={{display: 'inline-block', width: 13, height: 28, background: C.coral, marginLeft: 2, opacity: Math.floor(t * 2.4) % 2 === 0 ? 1 : 0}} />
			</div>
			<div style={{position: 'absolute', left: 32, top: y + 90, fontFamily: MONO, fontSize: 18, color: C.coral}}>▸▸ auto mode on</div>
		</>
	);
};

/* ---------- Savvy Progress strip above the prompt ---------- */
export const ProgressStrip: React.FC<{p: number; done: number; total: number; working: number; glow?: number; label?: string}> = ({p, done, total, working, glow = 0, label = 'редизайн лендинга'}) => {
	const cells = 12;
	const f = Math.round(p * cells);
	return (
		<div style={{height: 64, borderRadius: 14, background: '#26262B', border: `2px solid ${glow > 0 ? `rgba(217,119,87,${(0.35 + 0.65 * glow).toFixed(2)})` : '#34343A'}`, boxShadow: glow > 0 ? `0 0 40px rgba(217,119,87,${(0.4 * glow).toFixed(2)})` : undefined, display: 'flex', alignItems: 'center', gap: 16, padding: '0 18px', boxSizing: 'border-box', fontFamily: MONO, fontSize: 21, color: '#D4D4D9', whiteSpace: 'pre'}}>
			<span style={{color: C.coral, fontWeight: 800}}>savvy</span>
			<span style={{color: '#9A9AA2'}}>{label}</span>
			<span style={{marginLeft: 'auto', letterSpacing: 1}}>
				<span style={{color: C.coral}}>{'▰'.repeat(f)}</span>
				<span style={{color: '#4A4A52'}}>{'▱'.repeat(cells - f)}</span>
			</span>
			<span style={{color: '#fff', fontWeight: 700}}>{done}/{total}</span>
			<span style={{color: '#9A9AA2'}}>· {working} в работе</span>
		</div>
	);
};

/* ---------- puzzle piece ---------- */
export const Piece: React.FC<{label: string; color: string; nub: 'right' | 'left'; kind?: ModKind}> = ({label, color, nub, kind}) => (
	<div style={{position: 'relative', height: 96, padding: '0 30px 0 18px', gap: 14, borderRadius: 22, background: color, display: 'flex', alignItems: 'center', fontFamily: MONO, fontSize: 30, fontWeight: 800, color: '#fff', boxShadow: '0 16px 34px rgba(10,10,20,.16)'}}>
		{kind ? <div style={{background: '#fff', borderRadius: 14, padding: 3}}><ModIcon kind={kind} s={58} /></div> : null}
		{label}
		{nub === 'right' ? <div style={{position: 'absolute', right: -22, top: 30, width: 36, height: 36, borderRadius: 18, background: color}} /> : <div style={{position: 'absolute', left: -2, top: 30, width: 22, height: 36, borderRadius: '0 18px 18px 0', background: '#fff', opacity: 0.0}} />}
	</div>
);

/* ---------- agents panel ---------- */
export type Agent = {name: string; model: 'opus' | 'sonnet' | 'haiku'; step: string; cost: number; p: [number, number]; done: number};
export const MODEL_C: Record<Agent['model'], string> = {opus: '#A78BFA', sonnet: '#60A5FA', haiku: '#34D399'};
export const Spinner: React.FC<{s: number}> = ({s}) => {
	const t = useT();
	return (
		<svg width={s} height={s} viewBox="0 0 24 24" style={{transform: `rotate(${t * 360}deg)`}}>
			<circle cx={12} cy={12} r={9} fill="none" stroke="#45454C" strokeWidth={3} />
			<path d="M12 3a9 9 0 0 1 9 9" fill="none" stroke={C.coral} strokeWidth={3} strokeLinecap="round" />
		</svg>
	);
};

/* ---------- cartoon eye ---------- */
export const Eye: React.FC<{s: number; lookX: number; lookY: number; blink: number}> = ({s, lookX, lookY, blink}) => (
	<svg width={s} height={s * 0.62} viewBox="0 0 200 124" style={{display: 'block', overflow: 'visible'}}>
		<defs>
			<clipPath id="eyeclip"><path d="M8 62 Q100 -20 192 62 Q100 144 8 62Z" /></clipPath>
		</defs>
		<path d="M8 62 Q100 -20 192 62 Q100 144 8 62Z" fill="#fff" stroke="#111" strokeWidth={7} />
		<g clipPath="url(#eyeclip)">
			<circle cx={100 + lookX * 40} cy={62 + lookY * 16} r={34} fill={C.coral} />
			<circle cx={100 + lookX * 40} cy={62 + lookY * 16} r={16} fill="#111" />
			<circle cx={92 + lookX * 40} cy={52 + lookY * 16} r={6} fill="#fff" />
			<rect x={0} y={-130 + blink * 130} width={200} height={130} fill={C.coral} />
			<rect x={0} y={124 - blink * 62} width={200} height={130} fill={C.coral} />
		</g>
		<path d="M8 62 Q100 -20 192 62 Q100 144 8 62Z" fill="none" stroke="#111" strokeWidth={7} />
	</svg>
);

/* ---------- theatre curtains ---------- */
export const Curtains: React.FC<{open: number}> = ({open}) => {
	const half = (side: -1 | 1) => (
		<div style={{position: 'absolute', top: 0, bottom: 0, width: 560, left: side < 0 ? -560 * open : 520 + 560 * open, background: 'repeating-linear-gradient(90deg, #B3261E 0px, #D4372D 34px, #8E1C16 70px)', boxShadow: 'inset 0 -40px 80px rgba(0,0,0,.25)', borderRadius: side < 0 ? '0 0 60px 0' : '0 0 0 60px', transform: `skewX(${side * open * -4}deg)`}} />
	);
	return (
		<>
			{half(-1)}
			{half(1)}
			<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: 150, background: 'repeating-linear-gradient(90deg, #A02018 0px, #C83026 50px, #A02018 100px)', borderBottom: '10px solid #D9A93E', borderRadius: '0 0 50% 50% / 0 0 60px 60px', boxShadow: '0 12px 30px rgba(0,0,0,.2)'}} />
		</>
	);
};

export {Win, Asterisk};
