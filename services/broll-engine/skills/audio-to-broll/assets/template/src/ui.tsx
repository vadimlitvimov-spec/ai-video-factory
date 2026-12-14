import React from 'react';
import {AbsoluteFill, useCurrentFrame, Easing, random} from 'remotion';
import {loadFont as loadInter} from '@remotion/google-fonts/Inter';
import {loadFont as loadMono} from '@remotion/google-fonts/JetBrainsMono';

export const SANS = loadInter('normal', {
	weights: ['400', '500', '600', '700', '800', '900'],
	subsets: ['latin', 'cyrillic'],
}).fontFamily;
export const MONO = loadMono('normal', {
	weights: ['400', '500', '700', '800'],
	subsets: ['latin', 'cyrillic'],
}).fontFamily;

export const C = {
	ink: '#111111',
	lead: '#2B2B2B',
	grey: '#8A8A8F',
	line: '#E7E7EB',
	coral: '#D97757',
	coralSoft: '#FBEAE3',
	pink: '#E0447C',
	green: '#22A355',
	greenSoft: '#E4F6EA',
	red: '#E5484D',
	gold: '#C9A24B',
	term: '#1C1C1F',
	blue: '#3B82F6',
};

/* ---------- time helpers ---------- */
export const FPS = 30;
export const useT = () => useCurrentFrame() / FPS;
export const EO = Easing.bezier(0.16, 1, 0.3, 1);
export const EIO = Easing.bezier(0.65, 0, 0.35, 1);
export const EI = Easing.bezier(0.55, 0, 0.9, 0.3);
export const c01 = (x: number) => Math.max(0, Math.min(1, x));
export const mix = (a: number, b: number, p: number) => a + (b - a) * p;
export const k = (t: number, a: number, b: number, v0 = 0, v1 = 1, e: (x: number) => number = EO) => {
	if (b <= a) return t >= a ? v1 : v0;
	return v0 + (v1 - v0) * e(c01((t - a) / (b - a)));
};
export const backOut = (x: number, s = 1.7) => 1 + (s + 1) * Math.pow(x - 1, 3) + s * Math.pow(x - 1, 2);
export const pop = (t: number, at: number, dur = 0.4, s = 1.7) => {
	const p = c01((t - at) / dur);
	return p <= 0 ? 0 : backOut(p, s);
};
/** damped wobble after an impact, for squash & stretch */
export const wob = (t: number, at: number, amp = 0.25, freq = 18, damp = 7) =>
	t < at ? 0 : amp * Math.exp(-(t - at) * damp) * Math.cos((t - at) * freq);
/** piecewise keyframes [[t, v], ...] with easing between */
export const kf = (t: number, keys: [number, number][], e = EIO) => {
	if (t <= keys[0][0]) return keys[0][1];
	for (let i = 0; i < keys.length - 1; i++) {
		const [t0, v0] = keys[i];
		const [t1, v1] = keys[i + 1];
		if (t <= t1) return k(t, t0, t1, v0, v1, e);
	}
	return keys[keys.length - 1][1];
};

/* ---------- scene wrapper with transitions ---------- */
/* blur: calm change inside a topic · whip*: new chapter, both scenes move as one sheet ·
 * zoom/shrink: soft in/out · dive: exit flies INTO the point `origin`, enter grows out of it ·
 * iris: enter opens as a circle from `origin` */
export type Tr = 'none' | 'blur' | 'zoom' | 'shrink' | 'whipUp' | 'whipDown' | 'whipLeft' | 'whipRight' | 'dive' | 'iris';
export const Scene: React.FC<{
	id: string;
	from: number;
	to: number;
	enter?: Tr;
	exit?: Tr;
	dIn?: number;
	dOut?: number;
	drift?: number;
	origin?: [number, number];
	children: React.ReactNode;
}> = ({id, from, to, enter = 'none', exit = 'none', dIn = 0.3, dOut = 0.3, drift = 0.025, origin = [540, 960], children}) => {
	const t = useT();
	if (t < from - 1e-6 || t > to + 1e-6) return null;
	const aIn = enter === 'none' ? 0 : 1 - k(t, from, from + dIn, 0, 1, EIO);
	const aOut = exit === 'none' ? 0 : k(t, to - dOut, to, 0, 1, EIO);
	let tx = 0, ty = 0, sc = 1, op = 1, bl = 0, mbx = 0, mby = 0;
	const ap = (type: Tr, a: number, dir: -1 | 1) => {
		if (a <= 0) return;
		const v = Math.sin(Math.PI * Math.min(a, 1));
		switch (type) {
			case 'blur':
				op *= 1 - a; bl += 16 * a; sc *= 1 + 0.035 * a; break;
			case 'zoom':
				op *= 1 - a; bl += 14 * a; sc *= dir < 0 ? 1 - 0.18 * a : 1 + 0.22 * a; break;
			case 'shrink':
				op *= 1 - a; bl += 14 * a; sc *= 1 - 0.22 * a; break;
			case 'dive':
				op *= dir < 0 ? 1 - a : 1 - a * a; bl += 12 * a; sc *= dir < 0 ? 1 - 0.3 * a : 1 + 2.4 * a * a; break;
			case 'whipUp':
				ty += dir < 0 ? 1750 * a : -1750 * a; mby += 75 * v; break;
			case 'whipDown':
				ty += dir < 0 ? -1750 * a : 1750 * a; mby += 75 * v; break;
			case 'whipLeft':
				tx += dir < 0 ? 1150 * a : -1150 * a; mbx += 75 * v; break;
			case 'whipRight':
				tx += dir < 0 ? -1150 * a : 1150 * a; mbx += 75 * v; break;
		}
	};
	ap(enter, aIn, -1);
	ap(exit, aOut, 1);
	const dr = 1 + drift * c01((t - from) / Math.max(0.1, to - from));
	const fid = `mb-${id}`;
	const f: string[] = [];
	if (mbx > 0.5 || mby > 0.5) f.push(`url(#${fid})`);
	if (bl > 0.3) f.push(`blur(${bl.toFixed(2)}px)`);
	const iris = enter === 'iris' && aIn > 0 ? `circle(${Math.round((1 - aIn) * 2300)}px at ${origin[0]}px ${origin[1]}px)` : undefined;
	return (
		<>
			<svg width={0} height={0} style={{position: 'absolute'}}>
				<defs>
					<filter id={fid} x="-15%" y="-25%" width="130%" height="150%">
						<feGaussianBlur stdDeviation={`${mbx.toFixed(1)} ${mby.toFixed(1)}`} />
					</filter>
				</defs>
			</svg>
			<AbsoluteFill
				style={{
					transform: `translate(${tx}px, ${ty}px) scale(${sc})`,
					transformOrigin: `${origin[0]}px ${origin[1]}px`,
					opacity: op,
					filter: f.length ? f.join(' ') : undefined,
					clipPath: iris,
				}}
			>
				<AbsoluteFill style={{transform: `scale(${dr})`}}>{children}</AbsoluteFill>
			</AbsoluteFill>
		</>
	);
};

/** standard caption top */
export const CAP = 230;
/** white fade under the captions. Layer order of a scene: world → CapShield → Caption, so nothing covers the text */
export const CapShield: React.FC<{h?: number}> = ({h = 450}) => (
	<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: h, background: 'linear-gradient(#fff 76%, rgba(255,255,255,0))', pointerEvents: 'none'}} />
);

/* ---------- dot grid background ---------- */
export const DotGrid: React.FC<{cx?: number; cy?: number; rx?: number; ry?: number; op?: number}> = ({
	cx = 540, cy = 1000, rx = 640, ry = 820, op = 1,
}) => {
	const mask = `radial-gradient(ellipse ${rx}px ${ry}px at ${cx}px ${cy}px, #000 0%, rgba(0,0,0,.55) 45%, transparent 100%)`;
	return (
		<AbsoluteFill
			style={{
				backgroundImage: 'radial-gradient(circle, rgba(20,20,30,.16) 1.8px, transparent 2.3px)',
				backgroundSize: '27px 27px',
				backgroundPosition: '13px 13px',
				WebkitMaskImage: mask,
				maskImage: mask,
				opacity: op,
			}}
		/>
	);
};

/* ---------- kinetic captions ---------- */
export type Wd = {w: string; t: number; c?: string; u?: 'brush' | 'scribble'; uc?: string; b?: number};
export type Ln = {words: Wd[]; size: number; weight?: number; color?: string};
/** "Нужен@0 скилл@.3" -> words; style overrides by index */
export const ws = (s: string, st: Record<number, Partial<Wd>> = {}): Wd[] =>
	s.split(' ').map((tok, i) => {
		const at = tok.lastIndexOf('@');
		return {w: tok.slice(0, at).replace(/_/g, ' '), t: parseFloat(tok.slice(at + 1)), ...st[i]};
	});

export const Underline: React.FC<{kind: 'brush' | 'scribble'; color: string; p: number}> = ({kind, color, p}) => {
	const d =
		kind === 'brush'
			? 'M2 12 C 20 6, 46 15, 68 9 S 93 6, 98 8'
			: 'M3 9 C 30 3, 68 14, 97 6 M 8 16 C 38 10, 70 18, 93 12';
	const id = React.useId().replace(/:/g, '');
	return (
		<svg
			viewBox="0 0 100 20"
			preserveAspectRatio="none"
			style={{position: 'absolute', left: '-5%', width: '110%', bottom: '-0.26em', height: '0.36em', overflow: 'visible'}}
		>
			<defs>
				<clipPath id={`u${id}`}>
					<rect x={-5} y={-20} width={110 * p} height={60} />
				</clipPath>
			</defs>
			<path
				d={d}
				clipPath={`url(#u${id})`}
				fill="none"
				stroke={color}
				strokeWidth={kind === 'brush' ? 9 : 6}
				strokeLinecap="round"
				vectorEffect="non-scaling-stroke"
			/>
		</svg>
	);
};

const Word: React.FC<{wd: Wd; t: number}> = ({wd, t}) => {
	const p = k(t, wd.t - 0.05, wd.t + 0.17, 0, 1, EO);
	const pu = k(t, wd.t + 0.12, wd.t + 0.48, 0, 1, EIO);
	return (
		<span
			style={{
				position: 'relative',
				display: 'inline-block',
				opacity: p,
				transform: `translateY(${(1 - p) * 16}px)`,
				filter: p < 0.99 ? `blur(${((1 - p) * 10).toFixed(2)}px)` : undefined,
				color: wd.c,
				fontWeight: wd.b,
			}}
		>
			{wd.w}
			{wd.u ? <Underline kind={wd.u} color={wd.uc ?? wd.c ?? C.ink} p={pu} /> : null}
		</span>
	);
};

export const Caption: React.FC<{lines: Ln[]; y: number; out?: number; x?: number; w?: number}> = ({
	lines, y, out, x = 50, w = 980,
}) => {
	const t = useT();
	const po = out === undefined ? 0 : k(t, out, out + 0.2, 0, 1, EIO);
	if (po >= 1) return null;
	if (t < Math.min(...lines.flatMap((l) => l.words.map((q) => q.t))) - 0.1) return null;
	return (
		<div
			style={{
				position: 'absolute', left: x, width: w, top: y,
				display: 'flex', flexDirection: 'column', alignItems: 'center',
				opacity: 1 - po,
				filter: po > 0.01 ? `blur(${po * 14}px)` : undefined,
				transform: `translateY(${-po * 12}px)`,
			}}
		>
			{lines.map((ln, i) => (
				<div
					key={i}
					style={{
						display: 'flex', flexWrap: 'wrap', justifyContent: 'center',
						columnGap: ln.size * 0.26,
						fontFamily: SANS, fontSize: ln.size, fontWeight: ln.weight ?? 800,
						color: ln.color ?? C.ink, lineHeight: 1.12,
						letterSpacing: `${-0.025 * ln.size}px`,
						marginTop: i ? ln.size * 0.14 : 0,
					}}
				>
					{ln.words.map((wd, j) => (
						<Word key={j} wd={wd} t={t} />
					))}
				</div>
			))}
		</div>
	);
};

/* ---------- macOS windows ---------- */
const Lights: React.FC<{x?: number; y: number}> = ({x = 28, y}) => (
	<>
		{['#FF5F57', '#FEBC2E', '#28C840'].map((c, i) => (
			<div key={c} style={{position: 'absolute', left: x + i * 30 - 10, top: y - 10, width: 20, height: 20, borderRadius: 10, background: c}} />
		))}
	</>
);

export const Win: React.FC<{
	x: number; y: number; w: number; h: number;
	dark?: boolean; title?: string;
	browser?: {tab: string; url: string};
	ghost?: number; glow?: string; children?: React.ReactNode; style?: React.CSSProperties;
}> = ({x, y, w, h, dark, title, browser, ghost = 0, glow, children, style}) => {
	const barH = browser ? 120 : 60;
	return (
		<div
			style={{
				position: 'absolute', left: x, top: y, width: w, height: h,
				borderRadius: 28, overflow: 'hidden',
				background: dark ? C.term : '#fff',
				border: dark ? '1.5px solid #34343A' : '1.5px solid #E4E4E9',
				boxShadow: `0 44px 90px rgba(10,10,20,${dark ? 0.34 : 0.17}), 0 12px 30px rgba(10,10,20,.10)${glow ? `, 0 0 0 4px ${glow}, 0 0 60px ${glow}` : ''}`,
				...style,
			}}
		>
			{browser ? (
				<>
					<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: 54, background: '#ECECEF'}}>
						<Lights y={27} />
						<div style={{position: 'absolute', left: 130, top: 10, height: 44, width: 330, background: '#fff', borderRadius: '14px 14px 0 0', fontFamily: SANS, fontSize: 21, fontWeight: 600, color: '#3a3a3f', display: 'flex', alignItems: 'center', paddingLeft: 20, gap: 10}}>
							<div style={{width: 18, height: 18, borderRadius: 5, background: C.coral}} />
							{browser.tab}
						</div>
					</div>
					<div style={{position: 'absolute', left: 0, right: 0, top: 54, height: 66, background: '#fff', borderBottom: '1.5px solid #ECECEF'}}>
						<div style={{position: 'absolute', left: 26, top: 15, fontFamily: SANS, fontSize: 26, color: '#9a9aa0'}}>‹ ›</div>
						<div style={{position: 'absolute', left: 100, right: 26, top: 11, height: 44, borderRadius: 22, background: '#F1F1F4', display: 'flex', alignItems: 'center', paddingLeft: 20, gap: 12, fontFamily: SANS, fontSize: 22, color: '#55555c'}}>
							<LockIcon />
							{browser.url}
						</div>
					</div>
				</>
			) : (
				<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: barH, background: dark ? '#26262A' : '#F4F4F6', borderBottom: dark ? '1.5px solid #333338' : '1.5px solid #E8E8EC'}}>
					<Lights y={30} />
					{title ? (
						<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: barH, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 21, fontWeight: 600, color: dark ? '#8d8d95' : '#808088'}}>
							{title}
						</div>
					) : null}
				</div>
			)}
			<div style={{position: 'absolute', left: 0, right: 0, top: barH, bottom: 0}}>{children}</div>
			{ghost > 0.001 ? <div style={{position: 'absolute', inset: 0, background: dark ? '#CDCDD3' : '#E6E6EA', opacity: ghost}} /> : null}
		</div>
	);
};

export const LockIcon = () => (
	<svg width={16} height={20} viewBox="0 0 16 20">
		<rect x={1} y={8} width={14} height={11} rx={3} fill="#8a8a90" />
		<path d="M4 8 V5.5 a4 4 0 0 1 8 0 V8" fill="none" stroke="#8a8a90" strokeWidth={2.2} />
	</svg>
);

/* ---------- pixel art ---------- */
export const Pix: React.FC<{rows: string[]; pal: Record<string, string>; u: number; outline?: number; style?: React.CSSProperties}> = ({
	rows, pal, u, outline = 0, style,
}) => {
	const W = rows[0].length, H = rows.length, o = outline;
	const cells: {x: number; y: number; c: string}[] = [];
	rows.forEach((r, y) => [...r].forEach((ch, x) => { if (pal[ch]) cells.push({x, y, c: pal[ch]}); }));
	return (
		<svg width={W * u + 2 * o} height={H * u + 2 * o} viewBox={`${-o} ${-o} ${W * u + 2 * o} ${H * u + 2 * o}`} shapeRendering="crispEdges" style={{overflow: 'visible', display: 'block', ...style}}>
			{o > 0 && cells.map((c, i) => <rect key={'o' + i} x={c.x * u - o} y={c.y * u - o} width={u + 2 * o} height={u + 2 * o} rx={o * 0.9} fill="#fff" />)}
			{cells.map((c, i) => <rect key={i} x={c.x * u} y={c.y * u} width={u + 0.6} height={u + 0.6} fill={c.c} />)}
		</svg>
	);
};

/* ---------- Clawd (Claude crab) — 11×8 grid, flat coral, sticker outline ----------
 * body 9×6, arms 1×2 on the sides (slide up/down), 4 legs 1×2, eyes 1×1 squares;
 * expressions are drawn as vector shapes on top (chevrons > <, ^ ^, lines). */
export type Eyes = 'open' | 'blink' | 'squint' | 'happy' | 'left' | 'right' | 'down' | 'up' | 'wide' | 'tired';
export type Arm = 'mid' | 'up' | 'down' | number;
export const CRAB_W = 11, CRAB_H = 8;
const armY = (a: Arm) => (typeof a === 'number' ? a : a === 'up' ? 0 : a === 'down' ? 4 : 2);

const darker = (hex: string, f = 0.84) => {
	const n = parseInt(hex.slice(1), 16);
	const r = Math.round(((n >> 16) & 255) * f), g = Math.round(((n >> 8) & 255) * f), b = Math.round((n & 255) * f);
	return `rgb(${r},${g},${b})`;
};
export type Hands = {l?: [number, number]; r?: [number, number]};
export const HandBlock: React.FC<{u: number; x: number; y: number; color?: string}> = ({u, x, y, color = C.coral}) => (
	<svg width={1.7 * u} height={1.1 * u} style={{position: 'absolute', left: x * u, top: y * u, overflow: 'visible'}}>
		<rect x={0} y={0} width={1.7 * u} height={1.1 * u} rx={u * 0.2} fill={darker(color)} stroke={darker(color, 0.62)} strokeWidth={u * 0.13} />
	</svg>
);
export const Crab: React.FC<{u: number; eyes?: Eyes; arms?: [Arm, Arm]; legs?: [number, number]; outline?: boolean; shadow?: boolean; color?: string; hands?: Hands; hideHands?: boolean}> = ({
	u, eyes = 'open', arms = ['mid', 'mid'], legs = [2, 2], outline = true, shadow = true, color = C.coral, hands, hideHands,
}) => {
	const o = outline ? u * 0.4 : 0;
	// limbs first and tucked under the body, so there is no seam where they meet;
	// a side arm is replaced by a front "hand" block when the crab holds something
	const rects: [number, number, number, number][] = [
		...(hands?.l ? [] : [[0, armY(arms[0]), 1.6, 2] as [number, number, number, number]]),
		...(hands?.r ? [] : [[9.4, armY(arms[1]), 1.6, 2] as [number, number, number, number]]),
		[1, 5.5, 1, legs[0] + 0.5], [3, 5.5, 1, legs[1] + 0.5], [7, 5.5, 1, legs[0] + 0.5], [9, 5.5, 1, legs[1] + 0.5],
		[1, 0, 9, 6],
	];
	const front: [number, number][] = hideHands ? [] : ([hands?.l, hands?.r].filter(Boolean) as [number, number][]);
	const E = '#111111';
	const eye = (() => {
		const sq = (cx: number, cy: number, s = 1) => <rect key={cx} x={(cx - s / 2) * u} y={(cy - s / 2) * u} width={s * u} height={s * u} fill={E} />;
		const sw = u * 0.34;
		switch (eyes) {
			case 'squint':
				return (
					<>
						<polyline points={`${1.85 * u},${1.85 * u} ${3.05 * u},${2.5 * u} ${1.85 * u},${3.15 * u}`} fill="none" stroke={E} strokeWidth={sw} strokeLinejoin="miter" />
						<polyline points={`${9.15 * u},${1.85 * u} ${7.95 * u},${2.5 * u} ${9.15 * u},${3.15 * u}`} fill="none" stroke={E} strokeWidth={sw} strokeLinejoin="miter" />
					</>
				);
			case 'happy':
				return (
					<>
						<polyline points={`${1.8 * u},${2.95 * u} ${2.5 * u},${2.2 * u} ${3.2 * u},${2.95 * u}`} fill="none" stroke={E} strokeWidth={sw} strokeLinejoin="miter" />
						<polyline points={`${7.8 * u},${2.95 * u} ${8.5 * u},${2.2 * u} ${9.2 * u},${2.95 * u}`} fill="none" stroke={E} strokeWidth={sw} strokeLinejoin="miter" />
					</>
				);
			case 'blink':
				return (<><rect x={1.9 * u} y={2.4 * u} width={1.2 * u} height={0.28 * u} fill={E} /><rect x={7.9 * u} y={2.4 * u} width={1.2 * u} height={0.28 * u} fill={E} /></>);
			case 'tired':
				return (<><rect x={2 * u} y={2.45 * u} width={u} height={0.55 * u} fill={E} /><rect x={8 * u} y={2.45 * u} width={u} height={0.55 * u} fill={E} /></>);
			case 'wide': return <>{sq(2.5, 2.5, 1.35)}{sq(8.5, 2.5, 1.35)}</>;
			case 'left': return <>{sq(2.15, 2.5)}{sq(8.15, 2.5)}</>;
			case 'right': return <>{sq(2.85, 2.5)}{sq(8.85, 2.5)}</>;
			case 'down': return <>{sq(2.5, 2.9)}{sq(8.5, 2.9)}</>;
			case 'up': return <>{sq(2.5, 2.1)}{sq(8.5, 2.1)}</>;
			default: return <>{sq(2.5, 2.5)}{sq(8.5, 2.5)}</>;
		}
	})();
	return (
		<svg width={CRAB_W * u} height={CRAB_H * u} viewBox={`0 0 ${CRAB_W * u} ${CRAB_H * u}`} style={{overflow: 'visible', display: 'block', filter: shadow ? `drop-shadow(0 ${u * 0.18}px ${u * 0.35}px rgba(40,25,20,.22))` : undefined}}>
			{o > 0 && rects.map((r, i) => <rect key={'o' + i} x={r[0] * u - o} y={r[1] * u - o} width={r[2] * u + 2 * o} height={r[3] * u + 2 * o} rx={o * 0.9} fill="#fff" />)}
			{rects.map((r, i) => <rect key={i} x={r[0] * u} y={r[1] * u} width={r[2] * u + 0.5} height={r[3] * u + 0.5} fill={color} />)}
			{eye}
			{front.map((h, i) => <rect key={'h' + i} x={h[0] * u} y={h[1] * u} width={1.7 * u} height={1.1 * u} rx={u * 0.2} fill={darker(color)} stroke={darker(color, 0.62)} strokeWidth={u * 0.13} />)}
		</svg>
	);
};

/** crab placed by bottom-center; props (children) live in local sprite coords (px, 11u × 8u box) */
export const CrabRig: React.FC<{
	x: number; y: number; u: number; s?: number; sq?: number; rot?: number; eyes?: Eyes; op?: number;
	arms?: [Arm, Arm]; walk?: boolean; flip?: boolean; shadow?: boolean; children?: React.ReactNode; color?: string; hands?: Hands; hideHands?: boolean; under?: React.ReactNode; hop?: number;
}> = ({x, y, u, s = 1, sq = 0, rot = 0, eyes = 'open', op = 1, arms, walk, flip, shadow = true, children, color, hands, hideHands, under, hop = 0}) => {
	const t = useT();
	const W = CRAB_W * u, H = CRAB_H * u;
	const ph = Math.sin(t * Math.PI * 2 * 3.2);
	const legs: [number, number] = walk ? [2 - 0.7 * Math.max(0, ph), 2 - 0.7 * Math.max(0, -ph)] : [2, 2];
	const bob = walk ? -Math.abs(ph) * u * 0.3 : 0;
	const q = Math.max(-0.22, Math.min(0.22, sq));
	return (
		<div style={{position: 'absolute', left: x - W / 2, top: y - H, width: W, height: H, opacity: op, transformOrigin: '50% 100%', transform: `scale(${s}) rotate(${rot}deg)`}}>
			{shadow ? (
				<div style={{position: 'absolute', left: W * 0.08, width: W * 0.84, top: H - u * 0.35, height: u * 1.1, borderRadius: '50%', background: 'rgba(40,20,10,.13)', filter: `blur(${u * 0.5}px)`, transform: `scaleX(${1 + q * 0.6})`}} />
			) : null}
			<div style={{position: 'absolute', left: 0, top: bob - hop, width: W, height: H, transformOrigin: '50% 100%', transform: `scale(${(flip ? -1 : 1) * (1 + 0.45 * q)}, ${1 - q})`}}>
				{under}
				<div style={{position: 'absolute', left: 0, top: 0}}>
					<Crab u={u} eyes={eyes} arms={arms} legs={legs} shadow={false} color={color} hands={hands} hideHands={hideHands} />
				</div>
				{children}
			</div>
		</div>
	);
};

export const MAG = ['.KKK...', 'KGGGK..', 'KGWGK..', 'KGGGK..', '.KKK...', '....HH.', '.....HH'];
export const MagPix: React.FC<{u: number}> = ({u}) => (
	<Pix rows={MAG} pal={{K: '#2B2B2E', G: '#BFE3FF', W: '#FFFFFF', H: '#8A5A3B'}} u={u} outline={Math.round(u * 0.35)} />
);
export const QMARK = ['.XXX.', 'X...X', '....X', '..XX.', '..X..', '.....', '..X..'];
export const DROP = ['.B.', 'BBB', 'BBB', '.B.'];

/* ---------- Claude asterisk ---------- */
const RAYS = [1, 0.8, 0.94, 0.72, 1, 0.84, 0.95, 0.7, 0.9, 0.78, 0.98, 0.82];
export const Asterisk: React.FC<{size: number; color?: string; rot?: number; disc?: number}> = ({size, color = C.coral, rot = 0, disc = 0}) => {
	const R = size / 2;
	return (
		<svg width={size} height={size} viewBox={`${-R} ${-R} ${size} ${size}`} style={{overflow: 'visible', display: 'block'}}>
			{disc > 0 ? <circle r={R * 0.66} fill={color} opacity={disc} /> : null}
			<g transform={`rotate(${rot})`}>
				{RAYS.map((l, i) => {
					const a = (i / RAYS.length) * Math.PI * 2;
					return <line key={i} x1={0} y1={0} x2={Math.cos(a) * R * l * 0.88} y2={Math.sin(a) * R * l * 0.88} stroke={color} strokeWidth={R * 0.19} strokeLinecap="round" />;
				})}
			</g>
		</svg>
	);
};

/* ---------- cursor ---------- */
export const Cursor: React.FC<{x: number; y: number; clicks?: number[]; op?: number}> = ({x, y, clicks = [], op = 1}) => {
	const t = useT();
	let press = 1;
	const rings: React.ReactNode[] = [];
	clicks.forEach((c, i) => {
		if (t >= c - 0.06 && t < c + 0.12) press = 0.86;
		if (t >= c && t < c + 0.45) {
			const p = (t - c) / 0.45;
			rings.push(<div key={i} style={{position: 'absolute', left: -46 * EO(p), top: -46 * EO(p), width: 92 * EO(p), height: 92 * EO(p), borderRadius: '50%', background: 'rgba(60,60,70,.22)', opacity: 1 - p}} />);
		}
	});
	if (op <= 0.01) return null;
	return (
		<div style={{position: 'absolute', left: x, top: y, opacity: op}}>
			{rings}
			<svg width={44} height={60} viewBox="0 0 22 30" style={{position: 'absolute', left: -3, top: -2, transform: `scale(${press})`, transformOrigin: '0 0', filter: 'drop-shadow(0 3px 4px rgba(0,0,0,.25))'}}>
				<path d="M1.5 1.5 L1.5 24 L7.2 18.6 L11 27.2 L15 25.4 L11.3 17 L19 17 Z" fill="#111" stroke="#fff" strokeWidth={1.7} strokeLinejoin="round" />
			</svg>
		</div>
	);
};

/* ---------- rolling counter ---------- */
export const fmt = (n: number) => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
export const Odo: React.FC<{value: number; digits: number; size: number; weight?: number; color?: string; vel?: number; font?: string}> = ({
	value, digits, size, weight = 900, color = C.ink, vel = 0, font = SANS,
}) => {
	const h = size * 1.14, cw = size * 0.64;
	const cols: React.ReactNode[] = [];
	for (let i = digits - 1; i >= 0; i--) {
		const pv = value / Math.pow(10, i);
		let d: number;
		if (i === 0) d = pv % 10;
		else {
			const f = pv - Math.floor(pv);
			d = (Math.floor(pv) % 10) + c01((f - 0.88) / 0.12);
		}
		const op = i === 0 ? 1 : c01((pv - 0.6) * 2.5);
		const rate = Math.abs(vel) / Math.pow(10, i);
		const bl = Math.min(10, rate * 0.09);
		cols.push(
			<div key={i} style={{width: cw, height: h, overflow: 'hidden', position: 'relative', opacity: op}}>
				<div style={{transform: `translateY(${-d * h}px)`, filter: bl > 0.4 ? `blur(${(bl * 0.5).toFixed(2)}px)` : undefined}}>
					{[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0].map((n, j) => (
						<div key={j} style={{height: h, lineHeight: `${h}px`, textAlign: 'center'}}>{n}</div>
					))}
				</div>
			</div>,
		);
		if (i > 0 && i % 3 === 0) cols.push(<div key={'g' + i} style={{width: size * 0.2}} />);
	}
	return <div style={{display: 'flex', fontFamily: font, fontSize: size, fontWeight: weight, color, fontVariantNumeric: 'tabular-nums', letterSpacing: 0}}>{cols}</div>;
};

/* ---------- small icons ---------- */
export const Check: React.FC<{s: number; color?: string}> = ({s, color = C.green}) => (
	<svg width={s} height={s} viewBox="0 0 40 40" style={{display: 'block'}}>
		<circle cx={20} cy={20} r={19} fill={color} />
		<path d="M11 20.5 L17.5 27 L29.5 14" fill="none" stroke="#fff" strokeWidth={4.4} strokeLinecap="round" strokeLinejoin="round" />
	</svg>
);
export const GitHubMark: React.FC<{s: number; color?: string}> = ({s, color = '#111'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<path fill={color} d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" />
	</svg>
);
export const StarIcon: React.FC<{s: number; color?: string}> = ({s, color = '#E3A72F'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<path fill={color} d="M12 2.2l2.95 6.2 6.8.8-5 4.7 1.3 6.7L12 17.3l-6.05 3.3 1.3-6.7-5-4.7 6.8-.8z" />
	</svg>
);
export const DownIcon: React.FC<{s: number; color?: string}> = ({s, color = '#3B82F6'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<path d="M12 3v12m0 0l-5-5m5 5l5-5M4 20h16" fill="none" stroke={color} strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" />
	</svg>
);
export const ShieldIcon: React.FC<{s: number; color?: string}> = ({s, color = C.green}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<path d="M12 2.5l8 3.2v6c0 5-3.4 8.6-8 9.8-4.6-1.2-8-4.8-8-9.8v-6z" fill={color} />
		<path d="M8.2 12.2l2.6 2.6 5-5.2" fill="none" stroke="#fff" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" />
	</svg>
);
export const SearchIcon: React.FC<{s: number; color?: string}> = ({s, color = '#8a8a90'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<circle cx={10.5} cy={10.5} r={6.5} fill="none" stroke={color} strokeWidth={2.6} />
		<path d="M15.5 15.5L21 21" stroke={color} strokeWidth={2.8} strokeLinecap="round" />
	</svg>
);
export const FolderIcon: React.FC<{w: number}> = ({w}) => (
	<svg width={w} height={w * 0.8} viewBox="0 0 50 40" style={{display: 'block'}}>
		<path d="M3 7a4 4 0 0 1 4-4h11l5 5h20a4 4 0 0 1 4 4v3H3z" fill="#4C9BF0" />
		<rect x={3} y={11} width={44} height={26} rx={4} fill="#6BB1FA" />
	</svg>
);
export const HeartIcon: React.FC<{s: number; fill?: string; stroke?: string}> = ({s, fill = 'none', stroke = '#9a9aa0'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<path d="M12 20.5s-7.5-4.6-7.5-10.3A4.2 4.2 0 0 1 12 7.6a4.2 4.2 0 0 1 7.5 2.6c0 5.7-7.5 10.3-7.5 10.3z" fill={fill} stroke={stroke} strokeWidth={2} strokeLinejoin="round" />
	</svg>
);

/** glyph tile used for skill icons */
export type Glyph = 'play' | 'bolt' | 'text' | 'image' | 'letter';
export const Tile: React.FC<{s: number; color: string; g: Glyph; letter?: string}> = ({s, color, g, letter}) => {
	const inner = (() => {
		switch (g) {
			case 'play': return <path d="M9 6.5v11l9-5.5z" fill="#fff" />;
			case 'bolt': return <path d="M13.5 3L6 13.5h5L10 21l8-11h-5.2z" fill="#fff" />;
			case 'image': return <><rect x={4.5} y={5.5} width={15} height={13} rx={2.2} fill="none" stroke="#fff" strokeWidth={2.2} /><path d="M6.5 16.5l4-4.5 3 3 2-2 2.5 3.5z" fill="#fff" /></>;
			case 'text': return <text x={12} y={16.3} textAnchor="middle" fontFamily={SANS} fontWeight={800} fontSize={10.5} fill="#fff">Aa</text>;
			default: return <text x={12} y={16.6} textAnchor="middle" fontFamily={SANS} fontWeight={800} fontSize={12} fill="#fff">{letter}</text>;
		}
	})();
	return (
		<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block', flexShrink: 0}}>
			<rect width={24} height={24} rx={6} fill={color} />
			{inner}
		</svg>
	);
};

/* ---------- decorations ---------- */
export const Bolt: React.FC<{x1: number; y1: number; x2: number; y2: number; seed: string; op?: number}> = ({x1, y1, x2, y2, seed, op = 1}) => {
	const n = 7, dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
	const nx = -dy / len, ny = dx / len;
	let d = `M${x1} ${y1}`;
	for (let i = 1; i < n; i++) {
		const off = (random(seed + i) - 0.5) * len * 0.35;
		d += ` L${x1 + (dx * i) / n + nx * off} ${y1 + (dy * i) / n + ny * off}`;
	}
	d += ` L${x2} ${y2}`;
	return (
		<g opacity={op}>
			<path d={d} fill="none" stroke="#3E9BFF" strokeWidth={24} strokeLinecap="round" strokeLinejoin="round" opacity={0.4} style={{filter: 'blur(9px)'}} />
			<path d={d} fill="none" stroke="#7DBEFF" strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />
			<path d={d} fill="none" stroke="#fff" strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" />
		</g>
	);
};

export const Laurel: React.FC<{h: number; flip?: boolean; p?: number}> = ({h, flip, p = 1}) => {
	const leaves: React.ReactNode[] = [];
	const N = 8;
	for (let i = 0; i < N; i++) {
		const u = i / (N - 1);
		const lp = c01(p * (N + 2) - i);
		if (lp <= 0) continue;
		const a = mix(100, 20, u) * (Math.PI / 180);
		const cx = 60 + Math.cos(a) * 52, cy = 100 - Math.sin(a) * 92 + 6;
		const rot = mix(-10, -70, u);
		[-1, 1].forEach((side) => {
			leaves.push(
				<ellipse key={i + '_' + side} cx={cx + side * 9 * Math.sin(a)} cy={cy + side * 9 * Math.cos(a)} rx={15 * backOut(lp)} ry={6.5 * backOut(lp)} fill={side > 0 ? '#D9AE4E' : '#B98A2C'} transform={`rotate(${rot + side * 28} ${cx + side * 9 * Math.sin(a)} ${cy + side * 9 * Math.cos(a)})`} />,
			);
		});
	}
	return (
		<svg width={(h * 120) / 200} height={h} viewBox="0 0 120 200" style={{display: 'block', transform: flip ? 'scaleX(-1)' : undefined, overflow: 'visible'}}>
			<path d={`M 60 192 Q 18 110 62 14`} fill="none" stroke="#B98A2C" strokeWidth={4} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - c01(p * 1.3)} transform="translate(-6 0)" />
			<g transform="translate(-58 0) scale(1.05 1)">{leaves}</g>
		</svg>
	);
};

export const Medal: React.FC<{s: number}> = ({s}) => {
	const pts: string[] = [];
	for (let i = 0; i < 28; i++) {
		const a = (i / 28) * Math.PI * 2, r = i % 2 ? 40 : 46;
		pts.push(`${50 + Math.cos(a) * r},${50 + Math.sin(a) * r}`);
	}
	return (
		<svg width={s} height={s * 1.45} viewBox="0 0 100 145" style={{display: 'block', overflow: 'visible'}}>
			<path d="M30 80 L18 140 L36 128 L46 142 L52 86 Z" fill="#C2452E" />
			<path d="M70 80 L82 140 L64 128 L54 142 L48 86 Z" fill="#D9573D" />
			<polygon points={pts.join(' ')} fill={C.coral} />
			<circle cx={50} cy={50} r={33} fill="#E7B850" />
			<circle cx={50} cy={50} r={26} fill="#F3CF6E" />
			<path d="M50 34l4.6 9.6 10.4 1.2-7.6 7.2 2 10.4L50 57.3l-9.4 5.1 2-10.4-7.6-7.2 10.4-1.2z" fill="#fff" opacity={0.95} />
		</svg>
	);
};

export const Confetti: React.FC<{x: number; y: number; at: number; n?: number; seed?: string}> = ({x, y, at, n = 46, seed = 'c'}) => {
	const t = useT();
	const dt = t - at;
	if (dt < 0 || dt > 1.6) return null;
	const cols = [C.coral, '#F3CF6E', C.green, '#8B5CF6', '#3B82F6', C.pink];
	return (
		<>
			{Array.from({length: n}).map((_, i) => {
				const a = random(seed + 'a' + i) * Math.PI * 2;
				const sp = 600 + random(seed + 's' + i) * 900;
				const px = x + Math.cos(a) * sp * dt * 0.75;
				const py = y + Math.sin(a) * sp * dt * 0.75 - 300 * dt + 900 * dt * dt;
				const r = random(seed + 'r' + i) * 720 * dt;
				const w = 10 + random(seed + 'w' + i) * 10;
				return <div key={i} style={{position: 'absolute', left: px, top: py, width: w, height: w * 0.45, background: cols[i % cols.length], borderRadius: 2, transform: `rotate(${r}deg)`, opacity: c01(1.6 - dt)}} />;
			})}
		</>
	);
};

export const Sparkle: React.FC<{x: number; y: number; at: number; s?: number; color?: string}> = ({x, y, at, s = 34, color = '#F3B53F'}) => {
	const t = useT();
	const p = pop(t, at, 0.35);
	const fade = c01(1 - (t - at - 0.5) / 0.4);
	if (p <= 0 || fade <= 0) return null;
	return (
		<svg width={s} height={s} viewBox="-12 -12 24 24" style={{position: 'absolute', left: x - s / 2, top: y - s / 2, transform: `scale(${p}) rotate(${(t - at) * 90}deg)`, opacity: fade}}>
			<path d="M0 -11 C1 -3 3 -1 11 0 C3 1 1 3 0 11 C-1 3 -3 1 -11 0 C-3 -1 -1 -3 0 -11z" fill={color} />
		</svg>
	);
};
