import React from 'react';
import {random} from 'remotion';
import {C, useT, k, mix, c01, EO, EIO, EI, Asterisk} from './ui';

/* ---------- camera: every scene moves, even when the objects stand still ---------- */
export type CamKey = [t: number, x: number, y: number, s: number];
const camVal = (t: number, keys: CamKey[]) => {
	if (t <= keys[0][0]) return keys[0];
	for (let i = 0; i < keys.length - 1; i++) {
		const a = keys[i], b = keys[i + 1];
		if (t <= b[0]) {
			const p = EIO(c01((t - a[0]) / Math.max(0.001, b[0] - a[0])));
			return [t, mix(a[1], b[1], p), mix(a[2], b[2], p), mix(a[3], b[3], p)] as CamKey;
		}
	}
	return keys[keys.length - 1];
};
/** decaying shake offset after impacts at times `at` */
export const shake = (t: number, at: number[], amp = 12) => {
	let x = 0, y = 0;
	for (const a of at) {
		if (t < a || t > a + 0.5) continue;
		const d = t - a, e = amp * Math.exp(-d * 11);
		x += e * Math.sin(d * 71);
		y += e * Math.cos(d * 59);
	}
	return {x, y};
};
/** keys: [time, focusX, focusY, zoom] — the point (focusX, focusY) goes to the frame centre. Captions stay outside Cam. */
export const Cam: React.FC<{keys: CamKey[]; hits?: number[]; amp?: number; children: React.ReactNode}> = ({keys, hits = [], amp = 12, children}) => {
	const t = useT();
	const [, x, y, s] = camVal(t, keys);
	const h = shake(t, hits, amp);
	return (
		<div style={{position: 'absolute', left: 0, top: 0, width: 1080, height: 1920, transformOrigin: '0 0', transform: `translate(${540 - x * s + h.x}px, ${960 - y * s + h.y}px) scale(${s})`}}>
			{children}
		</div>
	);
};

/* ---------- reveal and life ---------- */
/** child of a list: comes in from blur with a slide, staggered by i */
export const Rise: React.FC<{at: number; i?: number; step?: number; dist?: number; dx?: number; dur?: number; style?: React.CSSProperties; children: React.ReactNode}> = ({
	at, i = 0, step = 0.07, dist = 40, dx = 0, dur = 0.34, style, children,
}) => {
	const t = useT();
	const s = at + i * step;
	const p = k(t, s, s + dur, 0, 1, EO);
	if (p <= 0) return null;
	return <div style={{...style, opacity: p, transform: `translate(${(1 - p) * dx}px, ${(1 - p) * dist}px)`, filter: p < 0.98 ? `blur(${((1 - p) * 8).toFixed(2)}px)` : undefined}}>{children}</div>;
};
/** idle life: gentle bob and tilt so nothing is ever frozen */
export const Float: React.FC<{amp?: number; speed?: number; phase?: number; tilt?: number; style?: React.CSSProperties; children: React.ReactNode}> = ({amp = 7, speed = 2.2, phase = 0, tilt = 0, style, children}) => {
	const t = useT();
	return <div style={{...style, transform: `translateY(${Math.sin(t * speed + phase) * amp}px) rotate(${Math.sin(t * speed * 0.7 + phase) * tilt}deg)`}}>{children}</div>;
};

/* ---------- impacts ---------- */
export const Flash: React.FC<{x: number; y: number; at: number; r?: number; color?: string; dur?: number}> = ({x, y, at, r = 260, color = '#FFD27A', dur = 0.32}) => {
	const t = useT();
	const p = c01((t - at) / dur);
	if (p <= 0 || p >= 1) return null;
	const R = r * (0.4 + 0.6 * EO(p));
	return <div style={{position: 'absolute', left: x - R, top: y - R, width: R * 2, height: R * 2, borderRadius: '50%', background: `radial-gradient(circle, ${color} 0%, ${color}66 35%, ${color}00 70%)`, opacity: 1 - p}} />;
};
/** comic rays around a point */
export const Burst: React.FC<{x: number; y: number; at: number; n?: number; r0?: number; r1?: number; color?: string; w?: number; dur?: number}> = ({x, y, at, n = 10, r0 = 60, r1 = 170, color = C.coral, w = 9, dur = 0.34}) => {
	const t = useT();
	const p = c01((t - at) / dur);
	if (p <= 0 || p >= 1) return null;
	const head = EO(p), tail = EI(p);
	return (
		<svg width={1} height={1} style={{position: 'absolute', left: x, top: y, overflow: 'visible'}}>
			{Array.from({length: n}).map((_, i) => {
				const a = (i / n) * Math.PI * 2 + 0.3;
				const a0 = mix(r0, r1, tail), a1 = mix(r0, r1, head);
				return <line key={i} x1={Math.cos(a) * a0} y1={Math.sin(a) * a0} x2={Math.cos(a) * a1} y2={Math.sin(a) * a1} stroke={color} strokeWidth={w} strokeLinecap="round" />;
			})}
		</svg>
	);
};
/** dust puffs where something lands */
export const Dust: React.FC<{x: number; y: number; at: number; n?: number; spread?: number; color?: string}> = ({x, y, at, n = 7, spread = 160, color = '#CFCBC4'}) => {
	const t = useT();
	const p = c01((t - at) / 0.55);
	if (p <= 0 || p >= 1) return null;
	return (
		<>
			{Array.from({length: n}).map((_, i) => {
				const dir = (i / (n - 1)) * 2 - 1, s = 26 + random(`dust${at}${i}`) * 26;
				return <div key={i} style={{position: 'absolute', left: x + dir * spread * EO(p) - s / 2, top: y - 40 * EO(p) * random(`dy${at}${i}`) - s / 2, width: s, height: s, borderRadius: '50%', background: color, opacity: (1 - p) * 0.75, transform: `scale(${0.5 + p})`}} />;
			})}
		</>
	);
};
/** ring spreading from a click or a signal */
export const Ripple: React.FC<{x: number; y: number; at: number; r?: number; color?: string; dur?: number}> = ({x, y, at, r = 90, color = C.coral, dur = 0.5}) => {
	const t = useT();
	const p = c01((t - at) / dur);
	if (p <= 0 || p >= 1) return null;
	const R = r * EO(p);
	return <div style={{position: 'absolute', left: x - R, top: y - R, width: R * 2, height: R * 2, borderRadius: '50%', border: `${Math.max(1, 6 * (1 - p))}px solid ${color}`, opacity: 1 - p}} />;
};
/** speed lines behind a moving object; dir 1 = moving right */
export const Speed: React.FC<{x: number; y: number; on: boolean; dir?: 1 | -1; color?: string; n?: number; len?: number}> = ({x, y, on, dir = 1, color = '#C9C9D1', n = 5, len = 150}) => {
	const t = useT();
	if (!on) return null;
	return (
		<>
			{Array.from({length: n}).map((_, i) => {
				const ph = (t * 3.4 + i * 0.37) % 1, yy = y + (i - (n - 1) / 2) * 24;
				return <div key={i} style={{position: 'absolute', left: x - dir * (40 + ph * 120) - (dir > 0 ? len * (1 - ph) : 0), top: yy, width: len * (1 - ph), height: 6, borderRadius: 3, background: color, opacity: 1 - ph}} />;
			})}
		</>
	);
};

/* ---------- hand-drawn marks ---------- */
export const HandCircle: React.FC<{x: number; y: number; w: number; h: number; at: number; dur?: number; color?: string; sw?: number}> = ({x, y, w, h, at, dur = 0.45, color = C.pink, sw = 7}) => {
	const t = useT();
	const p = k(t, at, at + dur, 0, 1, EIO);
	if (p <= 0) return null;
	return (
		<svg width={w} height={h} viewBox="0 0 100 60" preserveAspectRatio="none" style={{position: 'absolute', left: x, top: y, overflow: 'visible'}}>
			<path d="M58 4 C 26 0, 3 12, 3 31 C 3 50, 30 58, 54 57 C 82 56, 98 44, 97 28 C 96 11, 72 3, 42 6" fill="none" stroke={color} strokeWidth={sw} strokeLinecap="round" vectorEffect="non-scaling-stroke" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} />
		</svg>
	);
};
export const HandArrow: React.FC<{d: string; at: number; dur?: number; color?: string; sw?: number}> = ({d, at, dur = 0.4, color = C.coral, sw = 8}) => {
	const t = useT();
	const p = k(t, at, at + dur, 0, 1, EIO);
	if (p <= 0) return null;
	return (
		<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
			<defs>
				<marker id={`ah${Math.round(at * 100)}`} markerWidth={5} markerHeight={5} refX={3.4} refY={2.5} orient="auto" markerUnits="strokeWidth">
					<path d="M0.4 0.4 L3.6 2.5 L0.4 4.6" fill="none" stroke={color} strokeWidth={0.9} strokeLinecap="round" strokeLinejoin="round" />
				</marker>
			</defs>
			<path d={d} fill="none" stroke={color} strokeWidth={sw} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} markerEnd={p > 0.97 ? `url(#ah${Math.round(at * 100)})` : undefined} />
		</svg>
	);
};
/** yellow marker sweeping behind inline content */
export const Marker: React.FC<{at: number; dur?: number; color?: string; children: React.ReactNode}> = ({at, dur = 0.35, color = '#FFE066', children}) => {
	const t = useT();
	const p = k(t, at, at + dur, 0, 1, EIO);
	return <span style={{backgroundImage: `linear-gradient(${color}, ${color})`, backgroundRepeat: 'no-repeat', backgroundSize: `${p * 100}% 100%`, borderRadius: 4, padding: '0 3px'}}>{children}</span>;
};
/** sticker slapped onto the scene: lands big, settles tilted */
export const Slap: React.FC<{x: number; y: number; at: number; rot?: number; style?: React.CSSProperties; children: React.ReactNode}> = ({x, y, at, rot = -6, style, children}) => {
	const t = useT();
	const p = c01((t - at) / 0.2);
	if (p <= 0) return null;
	const s = mix(2.1, 1, EI(p)) + (t > at + 0.2 ? 0.1 * Math.exp(-(t - at - 0.2) * 9) * Math.cos((t - at - 0.2) * 28) : 0);
	return <div style={{position: 'absolute', left: x, top: y, transform: `translate(-50%, -50%) scale(${s}) rotate(${rot}deg)`, opacity: c01(p * 3), ...style}}>{children}</div>;
};

/* ---------- paths ---------- */
/** position on a thrown arc between two points */
export const arc = (t: number, a: number, b: number, from: [number, number], to: [number, number], h = 240, e: (x: number) => number = EIO) => {
	const p = e(c01((t - a) / (b - a)));
	return {x: mix(from[0], to[0], p), y: mix(from[1], to[1], p) - Math.sin(Math.PI * p) * h, p};
};
export type Rect = [x: number, y: number, w: number, h: number];
/** morph one box into another: use it to turn an object of one scene into the window of the next */
export const rectAt = (t: number, a: number, b: number, r0: Rect, r1: Rect, e: (x: number) => number = EIO) => {
	const p = e(c01((t - a) / (b - a)));
	return {x: mix(r0[0], r1[0], p), y: mix(r0[1], r1[1], p), w: mix(r0[2], r1[2], p), h: mix(r0[3], r1[3], p), p};
};
/** typed part of a string */
export const typed = (s: string, t: number, a: number, b: number) => s.slice(0, Math.ceil(s.length * c01((t - a) / (b - a))));

/* ---------- Claude asterisk wipe ---------- */
export const AsteriskWipe: React.FC<{t0: number; peak: number; t1: number; from?: [number, number]}> = ({t0, peak, t1, from = [920, 1700]}) => {
	const t = useT();
	if (t < t0 || t > t1) return null;
	const g = k(t, t0, peak, 0, 1, EI), s2 = k(t, peak, t1, 0, 1, EO);
	const sc = t < peak ? mix(0.25, 13, g) : mix(13, 0, s2);
	const x = t < peak ? mix(from[0], 540, g) : 540, y = t < peak ? mix(from[1], 960, g) : 960;
	return (
		<div style={{position: 'absolute', left: x - 150, top: y - 150, width: 300, height: 300, transform: `scale(${sc})`, filter: `blur(${Math.min(5, sc * 0.35).toFixed(2)}px)`}}>
			<Asterisk size={300} rot={t * 280} disc={c01((sc - 2) / 4)} />
		</div>
	);
};
