import React from 'react';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, pop, mix, EO, EIO, EI, c01, Win, Cursor, Check, LockIcon, GitHubMark} from '../ui';
import {ClawdAct} from '../acts';
import {Cam, rectAt, typed} from '../motion';
import {Brand, AppImg, Shot, Flip, Label} from '../real';
import {Laptop, Tape} from './decor';
import {Img, staticFile} from 'remotion';

/* Пять сцен, переделанных после замечаний владельца 31.10.
 * Правило всех пяти: одна мысль — один крупный предмет; движение — превращение этого предмета;
 * значки и экраны настоящие (скачаны fetch_assets.py); никаких полок, пола и «чтобы не было пусто». */

/* ---------- 1. Хук 0–4.35: значок Photoshop → его бесплатная копия → живое окно, краб-воришка ---------- */
export const S1Hook: React.FC = () => {
	const t = useT();
	const flip = k(t, 1.56, 1.84, 0, 1, EIO);
	const open = k(t, 1.9, 2.3, 0, 1, EIO);
	const iconS = mix(430, 700, open);
	const win = rectAt(t, 1.9, 2.3, [325, 640, 430, 329], [40, 600, 1000, 685]);
	const pillFlip = k(t, 1.02, 1.24, 0, 1, EIO);
	const under = 1 - k(t, 1.84, 2.0);
	const title = t < 1.7 ? 'Adobe Photoshop' : 'PhotoCraft';
	const tOp = 1 - Math.sin(Math.PI * k(t, 1.58, 1.82, 0, 1));
	// «уже сделали»: значок подпрыгивает, как от удара печати
	const bounce = t > 0.64 ? Math.exp(-(t - 0.64) * 7) * Math.sin((t - 0.64) * 24) * 0.07 : 0;
	const rise = k(t, 0.3, 0.7, 0, 1, EO);
	const cx = t < 3.3 ? mix(-170, 420, c01((t - 2.5) / 0.8)) : t < 3.62 ? 420 : mix(420, 1290, EI(c01((t - 3.62) / 0.62)));
	const pill = (bg: string, fg: string, text: string) => (
		<div style={{width: 380, height: 84, borderRadius: 42, background: bg, color: fg, fontFamily: SANS, fontWeight: 800, fontSize: 38, display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 10px 26px rgba(10,10,20,.12)'}}>{text}</div>
	);
	return (
		<Scene id="s1" from={0} to={4.35} exit="whipLeft" dOut={0.3}>
			<DotGrid />
			<Cam keys={[[0, 540, 960, 0.96], [1.8, 540, 930, 1.02], [2.3, 540, 900, 1.02], [4.35, 540, 900, 1.06]]} hits={[0.64, 3.3]} amp={14}>
				{open < 1 ? (
					<div style={{position: 'absolute', left: 540 - iconS / 2, top: 840 - iconS / 2, opacity: 1 - k(t, 1.92, 2.12), transform: `translateY(${Math.sin(t * 2.2) * 6}px) scale(${mix(0.72, 1, k(t, 0, 0.42, 0, 1, EO)) * (1 + bounce)}) rotate(${bounce * -40}deg)`}}>
						<Flip p={flip} w={iconS} h={iconS} front={<Brand id="adobephotoshop" s={iconS} />} back={<AppImg src="assets/photocraft.png" s={iconS} />} />
					</div>
				) : null}
				{under > 0 ? (
					<div style={{opacity: under * rise, transform: `translateY(${(1 - rise) * 40}px)`}}>
						<div style={{position: 'absolute', left: 140, top: 1085, width: 800, textAlign: 'center', fontFamily: SANS, fontSize: 50, fontWeight: 800, color: C.ink, opacity: tOp, filter: tOp < 0.95 ? `blur(${(1 - tOp) * 8}px)` : undefined}}>{title}</div>
						<div style={{position: 'absolute', left: 350, top: 1172}}>
							<Flip p={pillFlip} w={380} h={84} axis="x" front={pill('#EEEEF2', '#55555C', 'по подписке')} back={pill(C.green, '#fff', 'бесплатно')} />
						</div>
					</div>
				) : null}
				{open > 0 ? (
					<div style={{opacity: k(t, 1.9, 2.06)}}>
						<Shot src="assets/photocraft-demo.jpg" x={win.x} y={win.y} w={win.w} aspect={1.6} title="PhotoCraft — great-wave.jpg" />
					</div>
				) : null}
				{t >= 2.5 ? <ClawdAct act="sneak" x={cx} y={1540} u={23} at={2.5} instant walk={t < 3.3 || t > 3.62} /> : null}
				<Tape x={-80} y={960} w={1260} rot={-7} at={3.3} text="ОСТОРОЖНО" />
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={2.3} lines={[{size: 46, weight: 500, color: C.lead, words: ws('С@0.00 Claude@0.14 уже@0.40 сделали@0.64 бесплатный@1.02', {1: {c: C.coral, b: 800}, 4: {c: C.green, b: 800}})}, {size: 88, words: ws('аналог@1.56 Photoshop@1.84', {1: {c: '#2F7BF5', u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('звучит@2.54 почти@3.00')}, {size: 96, words: ws('незаконно@3.30', {0: {c: C.pink, u: 'scribble'}})}]} />
		</Scene>
	);
};

/* ---------- 2. Шесть программ 11.05–17.4: настоящие значки Adobe по кругу, каждый переворачивается в свою копию ---------- */
const ADOBE6 = [
	{a: 'adobeillustrator', c: 'vectorcraft', n: 'VectorCraft'},
	{a: 'adobepremierepro', c: 'filmcraft', n: 'FilmCraft'},
	{a: 'adobelightroom', c: 'lightcraft', n: 'LightCraft'},
	{a: 'adobeaftereffects', c: 'effectcraft', n: 'EffectCraft'},
	{a: 'adobeacrobatreader', c: 'pdfcraft', n: 'PdfCraft'},
	{a: 'adobeindesign', c: 'designcraft', n: 'DesignCraft'},
];
const OFFICE3 = [
	{a: 'microsoftword', c: 'wordcraft', n: 'WordCraft'},
	{a: 'microsoftexcel', c: 'gridcraft', n: 'GridCraft'},
	{a: 'microsoftpowerpoint', c: 'deckcraft', n: 'DeckCraft'},
];
const Pair: React.FC<{a: string; c: string; n: string; s: number; at: number; flipAt: number}> = ({a, c, n, s, at, flipAt}) => {
	const t = useT();
	const p = pop(t, at, 0.4);
	if (p <= 0) return null;
	const f = k(t, flipAt, flipAt + 0.24, 0, 1, EIO);
	const badge = pop(t, flipAt + 0.2, 0.35, 2);
	const lab = k(t, flipAt + 0.15, flipAt + 0.4);
	return (
		<div style={{position: 'relative', width: s, height: s, transform: `scale(${p})`}}>
			<Flip p={f} w={s} h={s} front={<Brand id={a} s={s} />} back={<AppImg src={`assets/${c}.png`} s={s} />} />
			{badge > 0 ? <div style={{position: 'absolute', right: -s * 0.12, bottom: -s * 0.1, transform: `scale(${badge})`}}><Brand id={a} s={s * 0.36} /></div> : null}
			<div style={{position: 'absolute', left: -60, right: -60, top: s + 18, textAlign: 'center', fontFamily: SANS, fontWeight: 800, fontSize: s * 0.15, color: C.ink, opacity: lab, transform: `translateY(${(1 - lab) * 10}px)`}}>{n}</div>
		</div>
	);
};
const MsLogo: React.FC<{s: number}> = ({s}) => (
	<div style={{width: s, height: s, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: s * 0.05}}>
		{['#F25022', '#7FBA00', '#00A4EF', '#FFB900'].map((c) => <div key={c} style={{background: c}} />)}
	</div>
);
export const S2Six: React.FC = () => {
	const t = useT();
	const swap = k(t, 15.32, 15.72, 0, 1, EIO);
	const cx = 540, cy = 1020, R = 372, s = 214;
	const orbit = k(t, 11.8, 12.5, 0, 1, EO);
	const chip = pop(t, 11.24, 0.4) * (1 - k(t, 12.9, 13.1));
	const psBadge = pop(t, 12.62, 0.4, 2);
	const fox = 1 - 0.32 * k(t, 13.0, 13.4, 0, 1, EIO);
	const bump = Math.exp(-Math.max(0, t - 11.8) * 6) * Math.sin(Math.max(0, t - 11.8) * 22) * 0.06 * (t > 11.8 ? 1 : 0);
	const ms = pop(t, 16.78, 0.4);
	return (
		<Scene id="s2" from={11.05} to={17.4} exit="blur">
			<DotGrid />
			<Cam keys={[[11.05, 540, 1000, 1.04], [13.1, 540, 1000, 1.0], [17.4, 540, 1000, 1.03]]}>
				<div style={{position: 'absolute', inset: 0, transform: `translateX(${-1150 * swap}px)`, filter: swap > 0.02 && swap < 0.98 ? `blur(${Math.sin(Math.PI * swap) * 10}px)` : undefined}}>
					<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0}}>
						<circle cx={cx} cy={cy} r={R} fill="none" stroke="#E2D6CF" strokeWidth={4} strokeDasharray="14 16" strokeDashoffset={-t * 30} pathLength={1000} style={{strokeDasharray: `${orbit * 1000} 1000`}} opacity={0.9} />
					</svg>
					<div style={{position: 'absolute', left: cx - 165, top: cy - 165, transform: `scale(${fox + bump})`}}>
						<AppImg src="assets/photocraft.png" s={330} />
						{psBadge > 0 ? <div style={{position: 'absolute', right: -26, bottom: -22, transform: `scale(${psBadge})`}}><Brand id="adobephotoshop" s={104} /></div> : null}
						<div style={{position: 'absolute', left: -100, right: -100, top: 350, textAlign: 'center', fontFamily: SANS, fontWeight: 800, fontSize: 48, color: C.ink, opacity: 1 - k(t, 13.0, 13.25)}}>PhotoCraft</div>
					</div>
					{chip > 0.01 ? (
						<div style={{position: 'absolute', left: 540, top: 640, transform: `translate(-50%, 0) scale(${chip})`, display: 'flex', alignItems: 'center', gap: 16, padding: '12px 28px 12px 14px', borderRadius: 50, background: '#fff', border: '1.5px solid #E6E6EB', boxShadow: '0 10px 26px rgba(10,10,20,.1)', fontFamily: SANS, fontWeight: 700, fontSize: 34, color: C.ink, whiteSpace: 'nowrap'}}>
							<Img src={staticFile('assets/storytold.png')} style={{width: 56, height: 56, borderRadius: 28}} />
							<GitHubMark s={30} />
							github.com/storytold
						</div>
					) : null}
					{ADOBE6.map((it, i) => {
						const ang = ((-90 + i * 60) * Math.PI) / 180;
						return (
							<div key={it.a} style={{position: 'absolute', left: cx + Math.cos(ang) * R - s / 2, top: cy + Math.sin(ang) * R - s / 2}}>
								<Pair {...it} s={s} at={13.22 + i * 0.08} flipAt={13.86 + i * 0.15} />
							</div>
						);
					})}
				</div>
				<div style={{position: 'absolute', inset: 0, transform: `translateX(${1150 * (1 - swap)}px)`, filter: swap > 0.02 && swap < 0.98 ? `blur(${Math.sin(Math.PI * swap) * 10}px)` : undefined}}>
					{OFFICE3.map((it, i) => (
						<div key={it.a} style={{position: 'absolute', left: 75 + i * 335, top: 780}}>
							<Pair {...it} s={262} at={15.5 + i * 0.07} flipAt={16.36 + i * 0.13} />
						</div>
					))}
					{ms > 0 ? (
						<div style={{position: 'absolute', left: 540, top: 1250, transform: `translate(-50%, 0) scale(${ms})`, display: 'flex', alignItems: 'center', gap: 22, fontFamily: SANS, fontWeight: 700, fontSize: 64, color: '#5E5E5E', whiteSpace: 'nowrap'}}>
							<MsLogo s={84} /> Microsoft
						</div>
					) : null}
				</div>
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={13.0} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Разработчик@11.24')}, {size: 80, words: ws('не@11.80 остановился@11.94', {0: {c: C.pink}, 1: {c: C.pink}})}, {size: 46, weight: 500, color: C.lead, words: ws('на@12.50 Photoshop@12.62', {1: {c: '#2F7BF5', b: 800}})}]} />
			<Caption y={CAP} out={15.22} lines={[{size: 46, weight: 500, color: C.lead, words: ws('воссоздал@13.22 ещё@13.70', {0: {c: C.green, b: 800}})}, {size: 92, words: ws('6@14.00 программ@14.32 Adobe@14.76', {0: {c: C.coral}, 2: {c: '#FA0F00'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('а@15.42 затем@15.48 взялся@15.80 за@16.30')}, {size: 90, words: ws('Microsoft@16.40 Office@16.78', {1: {c: '#D83B01', u: 'brush'}})}]} />
		</Scene>
	);
};

/* ---------- 3. Снаружи 24.6–30.3: краб смотрит на программу снаружи и записывает, что она делает; потом та же проверка на копии ---------- */
export const S3Outside: React.FC = () => {
	const t = useT();
	const W = 960, X = 60, Y = 500, sc = W / 1200;
	const flip = k(t, 28.8, 29.22, 0, 1, EIO);
	const clone = t >= 29.01;
	// что меняют клики: кривые → светлее, вибрация → сочнее. На копии всё повторяется с нуля.
	const b1 = clone ? k(t, 29.36, 29.56) : k(t, 27.24, 27.5);
	const b2 = clone ? k(t, 29.5, 29.7) : k(t, 28.3, 28.56);
	const fx = `brightness(${1 + 0.22 * b1}) saturate(${1 + 0.7 * b2})`;
	const imgBox = {left: 69 * sc, top: 110 * sc, width: 872 * sc, height: 586 * sc};
	const curveP: [number, number] = [X + 1143 * sc, Y + 60 + 162 * sc];
	const vibP: [number, number] = [X + 1065 * sc, Y + 60 + 535 * sc];
	const path = clone
		? rectAt(t, 29.1, 29.34, [X + 560, Y + 420, 0, 0], [curveP[0], curveP[1], 0, 0])
		: t < 27.6
			? rectAt(t, 26.7, 27.12, [X + 560, Y + 420, 0, 0], [curveP[0], curveP[1], 0, 0])
			: rectAt(t, 27.7, 28.2, [curveP[0], curveP[1], 0, 0], [vibP[0], vibP[1], 0, 0]);
	const curOp = clone ? k(t, 29.05, 29.15) * (1 - k(t, 29.9, 30.1)) : k(t, 26.6, 26.75) * (1 - k(t, 28.6, 28.8));
	const face = (name: string, icon: React.ReactNode) => (
		<Win x={0} y={0} w={W} h={W / 1.6 + 60} dark title={name}>
			<Img src={staticFile('assets/photocraft-demo.jpg')} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
			<div style={{position: 'absolute', ...imgBox, backdropFilter: fx, WebkitBackdropFilter: fx}} />
			<div style={{position: 'absolute', left: W / 2 - 150 - 44, top: -46}}>{icon}</div>
		</Win>
	);
	const lock = pop(t, 25.92, 0.4, 2) * (1 - k(t, 28.7, 28.9));
	const note = (txt: string, at: number, ok: number) => (
		<div style={{display: 'flex', alignItems: 'center', gap: 14, fontFamily: SANS, fontSize: 31, fontWeight: 600, color: '#2C2C31', minHeight: 44}}>
			<div style={{width: 34, height: 34, flex: 'none', borderRadius: 10, border: `3px solid ${ok > 0 ? C.green : '#D4D4DA'}`, background: ok > 0 ? C.greenSoft : '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
				{ok > 0 ? <div style={{transform: `scale(${ok})`}}><Check s={24} /></div> : null}
			</div>
			{typed(txt, t, at, at + 0.4)}
		</div>
	);
	const card = pop(t, 26.58, 0.4);
	const ok = pop(t, 29.68, 0.4, 2.2);
	return (
		<Scene id="s3" from={24.6} to={30.3} exit="dive" origin={[540, 760]}>
			<DotGrid />
			<Cam keys={[[24.6, 540, 900, 1.0], [27.0, 560, 880, 1.04], [28.7, 540, 900, 1.02], [30.3, 540, 880, 1.05]]}>
				<div style={{position: 'absolute', left: X, top: Y, transform: `translateY(${(1 - pop(t, 24.6, 0.45)) * 60}px)`}}>
					<Flip p={flip} w={W} h={W / 1.6 + 60} front={face('Adobe Photoshop', <Brand id="adobephotoshop" s={36} shadow={false} />)} back={face('PhotoCraft', <AppImg src="assets/photocraft.png" s={36} shadow={false} />)} />
				</div>
				{lock > 0 ? (
					<div style={{position: 'absolute', left: X + W - 40, top: Y - 34, transform: `translate(-100%, 0) scale(${lock})`, transformOrigin: '100% 50%', display: 'flex', alignItems: 'center', gap: 12, padding: '12px 24px', borderRadius: 40, background: '#17181C', color: '#fff', fontFamily: SANS, fontWeight: 700, fontSize: 32, whiteSpace: 'nowrap', boxShadow: '0 10px 24px rgba(10,10,20,.25)'}}>
						<svg width={26} height={30} viewBox="0 0 26 30"><rect x={2} y={12} width={22} height={17} rx={4} fill="#FFD21F" /><path d="M7 12 V8 a6 6 0 0 1 12 0 V12" fill="none" stroke="#FFD21F" strokeWidth={3.4} /></svg>
						код закрыт
					</div>
				) : null}
				<Cursor x={path.x} y={path.y} clicks={[27.18, 28.26, 29.36]} op={curOp} />
				{t >= 25.92 && t < 28.86 ? <ClawdAct act="inspect" x={260} y={1530} u={22} at={25.92} /> : null}
				{t >= 28.86 ? <ClawdAct act="type" x={260} y={1530} u={22} at={28.86} instant /> : null}
				{card > 0 ? (
					<div style={{position: 'absolute', left: 470, top: 1270, width: 560, padding: '24px 28px', borderRadius: 26, background: '#FFFDF6', border: '2px solid #EFE6CF', boxShadow: '0 16px 36px rgba(10,10,20,.1)', transform: `scale(${card}) rotate(-1.5deg)`, transformOrigin: '0 0', display: 'flex', flexDirection: 'column', gap: 14}}>
						<div style={{fontFamily: SANS, fontSize: 26, fontWeight: 800, color: C.coral, letterSpacing: 1}}>КАК ОНА СЕБЯ ВЕДЁТ</div>
						{note('кривые вверх → светлее', 27.24, ok)}
						{t >= 28.3 ? note('вибрация → сочнее цвета', 28.3, ok) : null}
					</div>
				) : null}
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={26.42} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Всё@24.64 это@24.84 Claude@25.16 делал@25.56', {2: {c: C.coral, b: 800}})}, {size: 96, words: ws('снаружи@25.92', {0: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={28.62} lines={[{size: 46, weight: 500, color: C.lead, words: ws('изучал,@26.58 как@27.08 ведут@27.18 себя@27.42', {0: {c: C.ink, b: 800}})}, {size: 84, words: ws('настоящие@27.62 программы@28.26')}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@28.76 воспроизводил@28.92 их@29.58')}, {size: 92, words: ws('поведение@29.68', {0: {c: C.green, u: 'brush'}})}]} />
		</Scene>
	);
};

/* ---------- 4. На чём основан вывод 49.8–53.55: один большой экран восстановленного кода, доказательство и связи вызовов ---------- */
const CODE: {n: number; s: string}[] = [
	{n: 408, s: 'function onSearch(q) {'},
	{n: 409, s: '  const terms = tokenize(q)'},
	{n: 410, s: '  const hits = index.find(terms)'},
	{n: 411, s: '  return rank(hits)'},
	{n: 412, s: '}'},
	{n: 413, s: ''},
	{n: 414, s: 'function rank(hits) {'},
	{n: 415, s: '  return hits.sort(byScore)'},
	{n: 416, s: '}'},
	{n: 417, s: ''},
	{n: 418, s: 'Index.prototype.find = function (terms) {'},
	{n: 419, s: '  return terms.flatMap(w => this.map.get(w))'},
	{n: 420, s: '}'},
];
const KW = /\b(function|const|return|this)\b/g;
const paint = (s: string) => {
	const out: React.ReactNode[] = [];
	let last = 0;
	s.replace(/\b(function|const|return|this)\b|\b([A-Za-z_]+)(?=\()|(=>)/g, (m, kw, fn, ar, off) => {
		if (off > last) out.push(s.slice(last, off));
		out.push(<span key={off} style={{color: kw ? '#C792EA' : fn ? '#82AAFF' : '#89DDFF'}}>{m}</span>);
		last = off + m.length;
		return m;
	});
	if (last < s.length) out.push(s.slice(last));
	return out;
};
void KW;
export const S4Evidence: React.FC = () => {
	const t = useT();
	const X = 40, Y = 470, W = 1000, LH = 50, top0 = Y + 60 + 26;
	const lineY = (n: number) => top0 + (n - 408) * LH;
	const hl = k(t, 50.82, 51.1);
	const card = k(t, 50.9, 51.25, 0, 1, EO);
	const arc1 = k(t, 52.36, 52.75, 0, 1, EIO);
	const arc2 = k(t, 52.6, 53.0, 0, 1, EIO);
	const def = k(t, 52.7, 52.9);
	const ax = 905;
	const arrow = (y1: number, y2: number, p: number, bend: number) => {
		const d = `M ${ax} ${y1} C ${ax + bend} ${y1}, ${ax + bend} ${y2}, ${ax} ${y2}`;
		return (
			<g>
				<path d={d} fill="none" stroke="#FF8A8D" strokeWidth={6} strokeLinecap="round" pathLength={1} strokeDasharray={`${p} 1`} />
				<circle cx={ax} cy={y1} r={9} fill="#FF8A8D" />
				{p > 0.96 ? <path d={`M ${ax - 4} ${y2} l 22 -13 v 26 z`} fill="#FF8A8D" /> : null}
			</g>
		);
	};
	return (
		<Scene id="s4" from={49.8} to={53.55} enter="none" exit="whipUp">
			<div style={{position: 'absolute', inset: 0, background: '#0E0F13'}} />
			<Cam keys={[[49.8, 540, 900, 1.0], [51.2, 540, 860, 1.03], [53.55, 560, 900, 1.05]]}>
				<Win x={X} y={Y} w={W} h={13 * LH + 60 + 52} dark title="search.js — восстановлено REA">
					<div />
				</Win>
				{hl > 0 ? <div style={{position: 'absolute', left: X + 2, top: lineY(410) - 6, width: (W - 4) * hl, height: LH, background: 'rgba(217,119,87,.26)', borderLeft: `6px solid ${C.coral}`}} /> : null}
				{def > 0 ? (
					<>
						<div style={{position: 'absolute', left: X + 2, top: lineY(414) - 6, width: W - 4, height: LH, background: `rgba(126,232,168,${0.18 * def})`}} />
						<div style={{position: 'absolute', left: X + 2, top: lineY(418) - 6, width: W - 4, height: LH, background: `rgba(126,232,168,${0.18 * def})`}} />
					</>
				) : null}
				{CODE.map((l) => (
					<div key={l.n} style={{position: 'absolute', left: X + 26, top: lineY(l.n), fontFamily: MONO, fontSize: 28, lineHeight: `${LH - 12}px`, color: '#E4E6EB', whiteSpace: 'pre'}}>
						<span style={{color: '#5C6170', display: 'inline-block', width: 84}}>{l.n}</span>
						{paint(l.s)}
					</div>
				))}
				<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
					{arc1 > 0 ? arrow(lineY(410) + 18, lineY(418) + 18, arc1, 150) : null}
					{arc2 > 0 ? arrow(lineY(411) + 18, lineY(414) + 18, arc2, 90) : null}
					{[[arc1, 410, 418, 150, 52.75], [arc2, 411, 414, 90, 53.0]].map(([p, a, b, bend, done], i) =>
						p >= 1 ? (() => {
							const ph = ((t - (done as number)) * 1.6) % 1;
							const y1 = lineY(a as number) + 18, y2 = lineY(b as number) + 18, bd = bend as number;
							const u = 1 - ph;
							const x0 = ax, x1 = ax + bd;
							const px = u * u * u * x0 + 3 * u * u * ph * x1 + 3 * u * ph * ph * x1 + ph * ph * ph * x0;
							const py = u * u * u * y1 + 3 * u * u * ph * y1 + 3 * u * ph * ph * y2 + ph * ph * ph * y2;
							return <circle key={i} cx={px} cy={py} r={11} fill="#FFD27A" />;
						})() : null,
					)}
				</svg>
				{card > 0 ? (
					<div style={{position: 'absolute', left: X, top: Y + 13 * LH + 60 + 52 + 40, width: W, padding: '26px 32px', borderRadius: 26, background: '#FFFDF6', boxShadow: '0 24px 60px rgba(0,0,0,.45)', opacity: card, transform: `translateY(${(1 - card) * 60}px)`, fontFamily: SANS}}>
						<div style={{fontSize: 26, fontWeight: 800, color: C.coral, letterSpacing: 1}}>ВЫВОД</div>
						<div style={{fontSize: 44, fontWeight: 800, color: C.ink, marginTop: 6}}>Поиск идёт по готовому индексу</div>
						<div style={{display: 'flex', alignItems: 'center', gap: 12, marginTop: 14, fontFamily: MONO, fontSize: 28, color: '#6B6B73'}}>
							<div style={{width: 14, height: 14, borderRadius: 3, background: C.coral}} />
							основание: search.js, строка 410
						</div>
					</div>
				) : null}
			</Cam>
			<Caption y={CAP} out={51.72} lines={[{size: 46, weight: 500, color: '#AEB4C2', words: ws('и@49.96 показывает,@50.14')}, {size: 80, color: '#fff', words: ws('на@50.82 чём@50.96 основан@51.12 вывод@51.56', {3: {c: '#FFD27A', u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 80, color: '#fff', words: ws('код@51.96 и@52.18 связи@52.36', {0: {c: '#7EE8A8'}, 2: {c: '#FF8A8D'}})}, {size: 80, color: '#fff', words: ws('между@52.70 вызовами@52.94')}]} />
		</Scene>
	);
};

/* ---------- 5. Твой компьютер 58.55–60.75: ноутбук, на экране идёт разбор, облако зачёркнуто ---------- */
export const S5Local: React.FC = () => {
	const t = useT();
	const prog = k(t, 58.8, 60.5, 0, 1, (x) => x);
	const cloud = pop(t, 59.5, 0.4);
	const strike = k(t, 59.72, 59.9, 0, 1, EIO);
	const lines = [
		{at: 58.7, s: '$ rea analyze Notes.app'},
		{at: 58.95, s: '› open_binary      Notes.app'},
		{at: 59.2, s: '› analyze_function search'},
	];
	return (
		<Scene id="s5" from={58.55} to={60.75} enter="none" exit="blur">
			<DotGrid />
			<Cam keys={[[58.55, 540, 1000, 1.0], [60.75, 540, 980, 1.06]]} hits={[59.72]} amp={8}>
				<Laptop x={90} y={680} w={900} glow={k(t, 59.7, 60.1) * 0.6}>
					<div style={{position: 'absolute', inset: 0, padding: '34px 36px', fontFamily: MONO, fontSize: 27, color: '#D7DAE0', display: 'flex', flexDirection: 'column', gap: 14}}>
						<div style={{display: 'flex', alignItems: 'center', gap: 14, fontFamily: SANS, fontWeight: 800, fontSize: 30, color: '#fff'}}>
							<div style={{width: 30, height: 30, borderRadius: 8, background: C.coral}} />
							REA · разбор идёт на этом компьютере
						</div>
						{lines.map((l) => (t >= l.at ? <div key={l.s} style={{whiteSpace: 'pre', color: l.s.startsWith('$') ? '#fff' : '#9AA3B2'}}>{typed(l.s, t, l.at, l.at + 0.2)}</div> : null))}
						<div style={{marginTop: 'auto', height: 22, borderRadius: 11, background: '#262A33', overflow: 'hidden'}}>
							<div style={{width: `${prog * 100}%`, height: '100%', background: C.coral}} />
						</div>
					</div>
				</Laptop>
				{cloud > 0 ? (
					<div style={{position: 'absolute', left: 740, top: 500, transform: `scale(${cloud})`, opacity: 1 - 0.45 * strike}}>
						<svg width={200} height={140} viewBox="0 0 200 140">
							<path d="M50 118 h106 a36 36 0 0 0 4 -72 a52 52 0 0 0 -98 -6 a40 40 0 0 0 -12 78 z" fill="#fff" stroke="#C9CDD6" strokeWidth={5} />
							<path d="M100 98 V58 M84 72 L100 56 L116 72" fill="none" stroke="#9AA0AC" strokeWidth={7} strokeLinecap="round" strokeLinejoin="round" />
							<path d="M24 20 L176 124" stroke={C.red} strokeWidth={11} strokeLinecap="round" pathLength={1} strokeDasharray={`${strike} 1`} />
						</svg>
					</div>
				) : null}
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Сам@58.76 разбор@58.92 идёт@59.28', {1: {c: C.ink, b: 800}})}, {size: 84, words: ws('на@59.50 твоём@59.70 компьютере@60.00', {1: {c: C.coral, u: 'brush'}})}]} />
		</Scene>
	);
};
void EO; void LockIcon; void Label;
