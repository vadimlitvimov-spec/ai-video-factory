import React from 'react';
import {Img, staticFile} from 'remotion';
import {C, SANS, MONO, Win, c01} from './ui';
import {BRANDS} from './brands';

/* Настоящие вещи: значки брендов, скриншоты, переворот предмета.
 * Значки и картинки скачивает scripts/fetch_assets.py, по памяти их не рисуем. */

/* Адобовская плитка: тёмный фон и цветные буквы. В Simple Icons такая плитка — путь с прорезанными буквами,
 * поэтому под путь кладём цвет букв, а сам путь красим цветом фона. */
const TILE: Record<string, {bg: string; fg: string}> = {
	adobephotoshop: {bg: '#001E36', fg: '#31A8FF'},
	adobelightroom: {bg: '#001E36', fg: '#31A8FF'},
	adobelightroomclassic: {bg: '#001E36', fg: '#31A8FF'},
	adobeillustrator: {bg: '#330000', fg: '#FF9A00'},
	adobepremierepro: {bg: '#00005B', fg: '#9999FF'},
	adobeaftereffects: {bg: '#00005B', fg: '#9999FF'},
	adobeindesign: {bg: '#49021F', fg: '#FF3366'},
	adobexd: {bg: '#470137', fg: '#FF61F6'},
};
/* Знак, который в Simple Icons не плитка, а один символ: рисуем белым на цветной плитке. */
const SOLID: Record<string, string> = {
	adobeacrobatreader: '#EC1C24',
	adobe: '#FA0F00',
};

/** Значок бренда. tile — плитка приложения (Adobe), glyph — знак на белой плитке, mark — один знак без плитки.
 *  id = имя из Simple Icons, скачанное через fetch_assets.py si:<имя>. */
export const Brand: React.FC<{id: string; s: number; variant?: 'tile' | 'glyph' | 'mark'; color?: string; shadow?: boolean; style?: React.CSSProperties}> = ({
	id, s, variant, color, shadow = true, style,
}) => {
	const b = BRANDS[id];
	if (!b) {
		// не скачан: видно сразу, чтобы не ушло в рендер незамеченным
		return <div style={{width: s, height: s, borderRadius: s * 0.2, background: '#FF2D55', color: '#fff', fontFamily: MONO, fontSize: s * 0.1, display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center', ...style}}>нет {id}</div>;
	}
	const v = variant ?? (TILE[id] ? 'tile' : 'glyph');
	const sh = shadow ? `0 ${s * 0.08}px ${s * 0.2}px rgba(10,10,20,.22), 0 ${s * 0.02}px ${s * 0.05}px rgba(10,10,20,.12)` : undefined;
	if (v === 'mark') {
		return (
			<svg width={s} height={s} viewBox="0 0 24 24" style={style}>
				<path d={b.path} fill={color ?? b.hex} />
			</svg>
		);
	}
	if (v === 'tile') {
		const tc = TILE[id] ?? {bg: '#17181C', fg: b.hex};
		return (
			<div style={{width: s, height: s, borderRadius: s * 0.19, boxShadow: sh, ...style}}>
				<svg width={s} height={s} viewBox="0 0.3 24 23.4" preserveAspectRatio="none" style={{display: 'block'}}>
					<rect x={1.2} y={1.5} width={21.6} height={21} rx={3} fill={tc.fg} />
					<path d={b.path} fill={tc.bg} />
				</svg>
			</div>
		);
	}
	if (SOLID[id]) {
		return (
			<div style={{width: s, height: s, borderRadius: s * 0.22, background: SOLID[id], boxShadow: sh, display: 'flex', alignItems: 'center', justifyContent: 'center', ...style}}>
				<svg width={s * 0.6} height={s * 0.6} viewBox="0 0 24 24"><path d={b.path} fill="#fff" /></svg>
			</div>
		);
	}
	return (
		<div style={{width: s, height: s, borderRadius: s * 0.22, background: '#fff', boxShadow: sh, border: '1.5px solid #ECECF0', boxSizing: 'border-box', display: 'flex', alignItems: 'center', justifyContent: 'center', ...style}}>
			<svg width={s * 0.62} height={s * 0.62} viewBox="0 0 24 24">
				<path d={b.path} fill={color ?? b.hex} />
			</svg>
		</div>
	);
};

/** Значок-картинка приложения (PNG из репозитория, public/assets/<имя>.png). */
export const AppImg: React.FC<{src: string; s: number; shadow?: boolean; style?: React.CSSProperties}> = ({src, s, shadow = true, style}) => (
	<Img
		src={staticFile(src)}
		style={{width: s, height: s, borderRadius: s * 0.22, display: 'block', boxShadow: shadow ? `0 ${s * 0.08}px ${s * 0.2}px rgba(10,10,20,.22)` : undefined, ...style}}
	/>
);

/** Настоящий скриншот в окне. Высота считается по пропорции картинки (aspect = ширина/высота). */
export const Shot: React.FC<{src: string; x: number; y: number; w: number; aspect: number; title?: string; dark?: boolean; filter?: string; style?: React.CSSProperties; children?: React.ReactNode}> = ({
	src, x, y, w, aspect, title, dark = true, filter, style, children,
}) => (
	<Win x={x} y={y} w={w} h={w / aspect + 60} dark={dark} title={title} style={style}>
		<Img src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block', filter}} />
		{children}
	</Win>
);

/** Переворот предмета вокруг вертикальной оси: передняя сторона → задняя. p от 0 до 1.
 *  Главный приём эталона: предмет не заменяют, он превращается. */
export const Flip: React.FC<{p: number; w: number; h: number; front: React.ReactNode; back: React.ReactNode; axis?: 'y' | 'x'; style?: React.CSSProperties}> = ({
	p, w, h, front, back, axis = 'y', style,
}) => {
	const a = c01(p) * 180;
	const rot = axis === 'y' ? 'rotateY' : 'rotateX';
	const face: React.CSSProperties = {position: 'absolute', inset: 0, backfaceVisibility: 'hidden', WebkitBackfaceVisibility: 'hidden'};
	return (
		<div style={{width: w, height: h, perspective: w * 4, ...style}}>
			<div style={{position: 'absolute', inset: 0, transformStyle: 'preserve-3d', transform: `${rot}(${a}deg) scale(${1 + 0.08 * Math.sin((a / 180) * Math.PI)})`}}>
				<div style={face}>{front}</div>
				<div style={{...face, transform: `${rot}(180deg)`}}>{back}</div>
			</div>
		</div>
	);
};

/** Подпись под предметом: имя и вторая строка мельче. */
export const Label: React.FC<{x: number; y: number; w: number; title: string; sub?: string; color?: string; size?: number; op?: number}> = ({x, y, w, title, sub, color = C.ink, size = 34, op = 1}) => (
	<div style={{position: 'absolute', left: x, top: y, width: w, textAlign: 'center', fontFamily: SANS, opacity: op}}>
		<div style={{fontSize: size, fontWeight: 800, color, letterSpacing: -0.5}}>{title}</div>
		{sub ? <div style={{fontSize: size * 0.62, fontWeight: 600, color: '#8A8A93', marginTop: 4}}>{sub}</div> : null}
	</div>
);
