import React from 'react';
import {random} from 'remotion';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, wob,
	CrabRig, Crab, Tile, Glyph, Win, Odo, Cursor, MagPix, Sparkle, Check, GitHubMark, StarIcon,
	DownIcon, ShieldIcon, FolderIcon, fmt, Confetti,
} from './ui';
import {Crate, Bubble, Cross, Bin, Keyboard} from './parts';
import {CAP} from './scenesA';

/* ================= WORK · terminal + results 14.08–28.96 ================= */
const TX = 60, TW = 960, TY = 430, VIEW = 330;
export const GRID_TOP = 1080;

export const RESULTS: {n: string; d: string; color: string; g: Glyph; inst: string; st: string; m: string}[] = [
	{n: 'reels-script', d: 'сценарии для Reels и Shorts', color: '#8B5CF6', g: 'play', inst: '214K', st: '18.2k', m: '98%'},
	{n: 'hook-generator', d: 'цепляющие хуки за 3 секунды', color: '#F59E0B', g: 'bolt', inst: '96K', st: '6.1k', m: '95%'},
	{n: 'auto-captions', d: 'субтитры и титры к видео', color: '#10B981', g: 'text', inst: '71K', st: '4.3k', m: '93%'},
	{n: 'thumbnail-ideas', d: 'идеи для обложек', color: '#3B82F6', g: 'image', inst: '58K', st: '3.9k', m: '81%'},
];

const mono = (sz = 23, col = '#D4D4D9'): React.CSSProperties => ({fontFamily: MONO, fontSize: sz, color: col, whiteSpace: 'pre', lineHeight: '40px'});
const userMsg = (txt: string) => () => (
	<div style={{...mono(23, '#EDEDF0'), background: '#2D2D33', borderRadius: 10, padding: '6px 14px', display: 'inline-block', lineHeight: '36px'}}>{txt}</div>
);
const prog = (name: string, t0: number) => (t: number) => {
	const p = k(t, t0 + 0.1, t0 + 0.72, 0, 1, EIO);
	const N = 14, f = Math.round(p * N);
	return (
		<div style={mono(23, '#9A9AA2')}>
			{'  ⎿ '}{name.padEnd(16, ' ')}
			<span style={{color: C.coral}}>{'█'.repeat(f)}</span>
			<span style={{color: '#45454B'}}>{'░'.repeat(N - f)}</span>
			{p >= 1 ? <span style={{color: '#3DD68C'}}>{'  ✓ готово'}</span> : <span>{` ${String(Math.round(p * 100)).padStart(3, ' ')}%`}</span>}
		</div>
	);
};
type TL = {t: number; h: number; el: (t: number) => React.ReactNode};
const LINES: TL[] = [
	{t: 18.28, h: 60, el: userMsg('> снимаю ролики, найди скиллы для моего контента')},
	{t: 18.45, h: 42, el: () => <div style={mono()}><span style={{color: C.coral}}>● </span><b style={{color: '#fff'}}>Skill</b>(find-skills)</div>},
	{t: 18.6, h: 42, el: (t) => <div style={mono(23, '#9A9AA2')}>{'  ⎿ проверено '}<span style={{color: '#fff'}}>{fmt(k(t, 18.62, 19.3, 0, 1500000, EIO))}</span>{' скиллов…'}</div>},
	{t: 19.34, h: 42, el: () => <div style={mono()}><span style={{color: '#3DD68C'}}>● </span>Нашёл <b style={{color: '#fff'}}>4 варианта</b> под твою задачу</div>},
	{t: 27.1, h: 60, el: userMsg('> установи выбранные')},
	{t: 27.25, h: 42, el: () => <div style={mono()}><span style={{color: C.coral}}>● </span><b style={{color: '#fff'}}>Bash</b>(npx skills add reels-script +2)</div>},
	{t: 27.4, h: 42, el: prog('reels-script', 27.4)},
	{t: 27.55, h: 42, el: prog('hook-generator', 27.55)},
	{t: 27.7, h: 42, el: prog('auto-captions', 27.7)},
	{t: 28.42, h: 42, el: () => <div style={mono()}><span style={{color: '#3DD68C'}}>● </span>Готово · 3 скилла в ~/.claude/skills</div>},
];
const appearL = (t: number, l: TL) => k(t, l.t, l.t + 0.22, 0, 1, EO);
const contentH = (t: number) => LINES.reduce((s, l) => s + l.h * appearL(t, l), 0);

const A = 'снимаю ролики, ', B = 'найди скиллы для моего контента', I = 'установи выбранные';
const typed = (t: number) => {
	if (t < 15.98) return '';
	if (t < 16.64) return A.slice(0, Math.ceil((A.length * (t - 15.98)) / 0.66));
	if (t < 18.1) return A + B.slice(0, Math.ceil((B.length * (t - 16.64)) / 1.46));
	if (t < 18.27) return A + B;
	if (t < 26.16) return '';
	if (t < 26.92) return I.slice(0, Math.ceil((I.length * (t - 26.16)) / 0.76));
	if (t < 27.1) return I;
	return '';
};
const isTyping = (t: number) => (t > 15.98 && t < 18.12) || (t > 26.16 && t < 26.94);

export const ResultCard: React.FC<{r: (typeof RESULTS)[number]; sel?: number; verified?: number; matchP?: number}> = ({r, sel = 0, verified = 0, matchP = 1}) => (
	<div style={{position: 'relative', width: 470, height: 200, background: '#fff', borderRadius: 26, border: '1.5px solid #ECECF0', boxShadow: `0 20px 46px rgba(10,10,20,.12), 0 3px 10px rgba(10,10,20,.05)${sel > 0 ? `, 0 0 0 ${(4 * Math.min(1, sel)).toFixed(1)}px ${C.coral}` : ''}`, padding: 24, boxSizing: 'border-box'}}>
		<div style={{display: 'flex', alignItems: 'center', gap: 16}}>
			<Tile s={64} color={r.color} g={r.g} />
			<div style={{fontFamily: MONO, fontSize: 27, fontWeight: 800, color: C.ink, letterSpacing: -0.5}}>{r.n}</div>
		</div>
		<div style={{fontFamily: SANS, fontSize: 22, color: '#6E6E75', marginTop: 16}}>{r.d}</div>
		<div style={{display: 'flex', alignItems: 'center', gap: 22, marginTop: 14, fontFamily: MONO, fontSize: 20, color: '#7D7D85'}}>
			<span style={{display: 'flex', alignItems: 'center', gap: 6}}><DownIcon s={20} color="#8a8a92" />{r.inst}</span>
			<span style={{display: 'flex', alignItems: 'center', gap: 6}}><StarIcon s={20} />{r.st}</span>
			{verified > 0 ? (
				<span style={{display: 'flex', alignItems: 'center', gap: 6, background: C.greenSoft, color: C.green, borderRadius: 14, padding: '2px 12px', fontFamily: SANS, fontWeight: 800, transform: `scale(${verified})`}}>✓ проверен</span>
			) : null}
		</div>
		<div style={{position: 'absolute', right: 20, top: 22, background: C.coralSoft, color: C.coral, borderRadius: 16, padding: '4px 14px', fontFamily: SANS, fontSize: 21, fontWeight: 800, transform: `scale(${matchP})`}}>{r.m}</div>
		{sel > 0 ? (
			<div style={{position: 'absolute', left: -16, top: -16, transform: `scale(${sel})`}}>
				<Check s={46} color={C.coral} />
			</div>
		) : null}
	</div>
);

const CRATE_AT = [28.0, 28.18, 28.36];

export const Work = () => {
	const t = useT();
	const ch = contentH(t);
	const transH = Math.min(ch, VIEW);
	const scroll = Math.max(0, ch - VIEW);
	const winH = 360 + transH;
	const ghost = k(t, 14.12, 14.55, 1, 0, EIO);
	const tyW = kf(t, [[18.95, 520], [19.45, TY], [27.15, TY], [27.6, 520]]);
	const z = t < 23 ? k(t, 20.78, 21.1, 0, 1, EI) : 1 - k(t, 24.82, 25.14, 0, 1, EO);
	const c1x = TX + 235, c1y = GRID_TOP + 100;
	const S = mix(1, 2.7, z), px = mix(c1x, 540, z), py = mix(c1y, 960, z);
	const camOp = 1 - c01((z - 0.4) / 0.6);
	const txt = typed(t);
	const enterFlash = Math.max(1 - c01(Math.abs(t - 18.3) / 0.22), 1 - c01(Math.abs(t - 27.12) / 0.22));
	const curOn = isTyping(t) || Math.floor(t * 2.4) % 2 === 0;
	const tagP = pop(t, 19.64, 0.4) * (1 - k(t, 27.05, 27.3));
	// keyboard under the terminal while typing
	const kbIn = k(t, 14.3, 14.7), kbOut = k(t, 18.36, 18.8, 0, 1, EI);
	const lastCh = isTyping(t) ? txt.slice(-1) : '';
	const enterP = t > 18.2 && t < 18.42 ? 1 : 0;
	// crab: sits on the terminal, jumps down to the results, walks under them, then carries downloads
	const jump = k(t, 19.3, 19.62, 0, 1, EIO);
	const crabX = t < 19.3 ? 860 : t < 19.62 ? mix(860, 300, jump) : t < 25 ? kf(t, [[19.62, 300], [20.75, 760]], (x) => x) : kf(t, [[25.0, 760], [27.1, 760], [27.6, 540]]);
	const sitY = tyW + 8;
	const crabY = t < 19.3 ? sitY : t < 19.62 ? mix(sitY, 1650, jump) - Math.sin(Math.PI * jump) * 220 : 1650;
	const walking = (t > 19.62 && t < 20.75) || (t > 27.1 && t < 27.6);
	const crabEyes = t < 18.26 ? (isTyping(t) ? 'down' : 'open') : t < 19.3 ? 'happy' : t < 25.0 ? 'right' : t < 27.1 ? 'up' : 'happy';
	const hasMag = t > 18.45 && t < 25;
	const carrying = t > 27.9;
	const cur = {
		x: kf(t, [[25.0, 1000], [25.32, 300], [25.56, 790], [25.8, 300], [26.06, 560], [27.0, 560]]),
		y: kf(t, [[25.0, 1720], [25.32, GRID_TOP + 120], [25.56, GRID_TOP + 120], [25.8, GRID_TOP + 338], [26.06, TY + 60 + 138 + 188 + 14 + 42], [27.0, TY + 60 + 138 + 188 + 14 + 42]]),
	};
	return (
		<Scene id="work" from={14.08} to={28.96} enter="zoom" dIn={0.38} exit="whipUp" dOut={0.34} drift={0.015}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={15.3} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Пишешь,@14.10')}, {size: 88, words: ws('над@14.48 чем@14.58 работаешь@14.70')}]} />
			<Caption y={CAP} out={18.2} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Например:@15.36')}, {size: 88, words: ws('снимаю@15.98 ролики@16.32', {1: {c: C.coral}})}]} />
			<Caption y={CAP} out={20.76} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Он@18.24 подбирает@18.44 варианты@18.86')}, {size: 80, words: ws('именно@19.34 под@19.64 твою@19.92 задачу@20.18', {3: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={27.06} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Выбираешь@25.02 подходящие,@25.38')}, {size: 88, words: ws('просишь@26.16 их@26.48 установить@26.58', {2: {c: C.coral}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@27.12 Claude@27.48 сам@27.72', {1: {c: C.coral, b: 800}})}, {size: 96, words: ws('скачивает@28.02')}]} />
			{camOp > 0.01 ? (
				<div style={{position: 'absolute', left: 0, top: 0, width: 1080, height: 1920, transformOrigin: '0 0', transform: `translate(${px}px, ${py}px) scale(${S}) translate(${-c1x}px, ${-c1y}px)`, opacity: camOp, filter: z > 0.02 ? `blur(${(z * 9).toFixed(2)}px)` : undefined}}>
					{kbIn > 0 && kbOut < 1 ? (
						<div style={{position: 'absolute', left: TX, top: 960 + kbOut * 260 + (1 - kbIn) * 80, opacity: kbIn * (1 - kbOut)}}>
							<Keyboard w={TW} pressed={lastCh} enter={enterP} />
						</div>
					) : null}
					<Win x={TX} y={tyW} w={TW} h={winH} dark title="Claude Code — ~/content" ghost={ghost} glow={t > 27.3 && t < 28.6 ? `rgba(217,119,87,${(0.35 * k(t, 27.3, 27.5) * (1 - k(t, 28.3, 28.6))).toFixed(2)})` : undefined}>
						<div style={{position: 'absolute', left: 30, top: 26, display: 'flex', gap: 22, alignItems: 'center'}}>
							<Crab u={8} outline={false} shadow={false} />
							<div>
								<div style={{fontFamily: SANS, fontSize: 30, fontWeight: 800, color: '#fff'}}>
									Claude Code <span style={{color: '#77777F', fontWeight: 500, fontSize: 22}}>v2.1</span>
								</div>
								<div style={{fontFamily: MONO, fontSize: 21, color: '#88888F', marginTop: 4}}>Opus 5.5 · ~/content</div>
							</div>
						</div>
						<div style={{position: 'absolute', left: 30, right: 30, top: 138, height: transH, overflow: 'hidden'}}>
							<div style={{transform: `translateY(${-scroll}px)`}}>
								{LINES.map((l, i) => {
									const a = appearL(t, l);
									if (a <= 0) return null;
									return (
										<div key={i} style={{height: l.h * a, opacity: a, transform: `translateY(${(1 - a) * 10}px)`}}>
											{l.el(t)}
										</div>
									);
								})}
							</div>
						</div>
						<div style={{position: 'absolute', left: 30, right: 30, top: 138 + transH + 14, height: 84, borderRadius: 14, border: `2px solid ${enterFlash > 0 ? `rgba(217,119,87,${(0.4 + 0.6 * enterFlash).toFixed(2)})` : '#3A3A40'}`, display: 'flex', alignItems: 'center', paddingLeft: 22, boxSizing: 'border-box', fontFamily: MONO, fontSize: 25, color: '#F2F2F4', whiteSpace: 'pre'}}>
							<span style={{color: '#8A8A92'}}>{'> '}</span>
							{txt}
							<span style={{display: 'inline-block', width: 14, height: 30, background: C.coral, marginLeft: 2, opacity: curOn ? 1 : 0}} />
							{!txt && t < 15.98 ? <span style={{color: '#5A5A62', marginLeft: 10}}>опиши, над чем работаешь…</span> : null}
						</div>
						<div style={{position: 'absolute', left: 32, top: 138 + transH + 14 + 84 + 10, fontFamily: MONO, fontSize: 19, color: C.coral}}>▸▸ auto mode on</div>
					</Win>
					{tagP > 0 ? (
						<div style={{position: 'absolute', left: 0, right: 0, top: GRID_TOP - 74, display: 'flex', justifyContent: 'center', transform: `scale(${tagP})`}}>
							<div style={{display: 'flex', alignItems: 'center', gap: 12, background: C.ink, color: '#fff', borderRadius: 30, padding: '10px 24px 10px 12px', fontFamily: SANS, fontSize: 25, fontWeight: 700}}>
								<Tile s={36} color={C.coral} g="play" /> задача: ролики для соцсетей
							</div>
						</div>
					) : null}
					{RESULTS.map((r, i) => {
						const col = i % 2, row = Math.floor(i / 2);
						const x = TX + col * 490, y = GRID_TOP + row * 218;
						const ap = pop(t, 19.36 + i * 0.12, 0.5, 1.3);
						if (ap <= 0) return null;
						const selAt = [25.38, 25.62, 25.86][i];
						const sel = selAt ? pop(t, selAt, 0.32) : 0;
						const dim = i === 3 ? k(t, 25.95, 26.2, 1, 0.45) * (1 - k(t, 27.1, 27.35)) : 1;
						const fl = i < 3 ? k(t, 27.08 + i * 0.05, 27.4 + i * 0.05, 0, 1, EIO) : 0;
						const tx = mix(x, 540 - 235, fl), ty = mix(y, tyW + 220, fl);
						if (fl >= 1 || dim <= 0) return null;
						return (
							<div key={r.n} style={{position: 'absolute', left: tx, top: ty, opacity: c01(ap * 2) * dim * (1 - fl), transform: `translateY(${(1 - Math.min(1, ap)) * 50}px) scale(${Math.min(1.04, ap) * mix(1, 0.2, fl)})`, filter: ap < 0.95 ? `blur(${((1 - Math.min(1, ap)) * 8).toFixed(2)}px)` : undefined}}>
								<ResultCard r={r} sel={sel} matchP={pop(t, 19.7 + i * 0.16, 0.35)} verified={i === 0 ? pop(t, 25.1, 0.3) : 0} />
							</div>
						);
					})}
					{/* downloaded skills drop out of the terminal onto the crab */}
					{CRATE_AT.map((at, j) => {
						const f = k(t, at, at + 0.3, 0, 1, EI);
						if (f <= 0) return null;
						const r = RESULTS[j];
						const restY = 1650 - 104 - 50 - j * 92;
						const y = mix(tyW + winH - 20, restY, f) + (t > at + 0.3 ? wob(t, at + 0.3, 10, 20, 9) : 0);
						return (
							<div key={j} style={{position: 'absolute', left: 540 - 52 + (j - 1) * 6, top: y - 46, transform: `rotate(${(j - 1) * 4}deg)`}}>
								<Crate w={104} color={r.color} g={r.g} name="" />
							</div>
						);
					})}
					<CrabRig x={crabX} y={crabY} u={13} s={pop(t, 14.5, 0.45)} eyes={crabEyes as any} walk={walking} arms={carrying ? ['up', 'up'] : hasMag ? ['mid', 'up'] : t > 18.26 && t < 18.7 ? ['up', 'up'] : ['mid', 'mid']} sq={wob(t, 18.26, 0.2) + wob(t, 19.62, 0.2) + wob(t, 25.38, 0.1) + wob(t, 25.62, 0.1) + wob(t, 25.86, 0.1) + CRATE_AT.reduce((s, a) => s + wob(t, a + 0.3, 0.12), 0)}>
						{hasMag ? (
							<div style={{position: 'absolute', left: 128, top: -40, transform: `scale(${pop(t, 18.45, 0.35)}) rotate(${Math.sin(t * 4) * 8}deg)`, transformOrigin: '20% 80%'}}>
								<MagPix u={7} />
							</div>
						) : null}
					</CrabRig>
				</div>
			) : null}
			<Cursor x={cur.x} y={cur.y} clicks={[25.38, 25.62, 25.86, 26.1]} op={k(t, 25.0, 25.12) * (1 - k(t, 26.9, 27.1))} />
		</Scene>
	);
};

/* ================= INSPECT · cartoon: crab checks skills 20.86–25.12 ================= */
const CR = [
	{x: 700, name: 'free-video-tool', color: '#94A3B8', g: 'play' as Glyph, ok: false, at: 21.3, stamp: 21.72, fall: 21.98},
	{x: 1680, name: 'magic-reels-ai', color: '#A78BFA', g: 'bolt' as Glyph, ok: false, at: 22.26, stamp: 22.74, fall: 22.98},
	{x: 2660, name: 'reels-script', color: '#8B5CF6', g: 'play' as Glyph, ok: true, at: 23.52, stamp: 24.36, fall: 99},
];
const FLOOR = 1100, BIN_Y = 1290;
const camAt = (t: number) => kf(t, [[20.86, 560], [21.98, 560], [22.26, 1540], [23.02, 1540], [23.46, 2520]]);

export const Inspect = () => {
	const t = useT();
	const cam = camAt(t);
	const vel = Math.abs(camAt(t + 1 / 30) - cam) * 30;
	const mb = Math.min(30, vel / 140);
	const sx = (wx: number) => wx - cam + 540;
	const crabW = kf(t, [[20.86, 140], [21.26, 380], [22.0, 380], [22.26, 1360], [23.02, 1360], [23.46, 2340]], (x) => x);
	const walking = (t > 20.86 && t < 21.26) || (t > 22.0 && t < 22.26) || (t > 23.02 && t < 23.46);
	const shakeA = t > 21.72 && t < 21.98, shakeB = t > 22.74 && t < 22.98;
	const shake = shakeA || shakeB ? Math.sin(t * 60) * 7 : 0;
	const win = t > 24.36;
	const eyes = shakeA || shakeB ? 'squint' : win ? 'happy' : walking ? 'right' : 'right';
	const hop = win ? Math.abs(Math.sin((t - 24.36) * 9)) * 40 * c01(1 - (t - 24.36) / 0.9) : 0;
	const v3 = k(t, 23.52, 24.2, 0, 18200, EO), v3v = (k(t + 1 / 30, 23.52, 24.2, 0, 18200, EO) - v3) * 30;
	const vA = k(t, 21.3, 21.6, 0, 312, EO);
	return (
		<Scene id="inspect" from={20.86} to={25.12} enter="zoom" dIn={0.3} exit="shrink" dOut={0.3} drift={0.01}>
			<DotGrid cy={950} />
			<Caption y={CAP} out={24.8} lines={[{size: 46, weight: 500, color: C.lead, words: ws('проверяя@20.88')}]} />
			<Caption y={CAP + 64} out={22.04} lines={[{size: 88, words: ws('число@21.30 установок@21.56')}]} />
			<Caption y={CAP + 64} out={23.3} lines={[{size: 88, words: ws('репутацию@22.26 источника@22.72', {1: {c: C.green}})}]} />
			<Caption y={CAP + 64} out={24.8} lines={[{size: 88, words: ws('звёзды@23.52 на@24.40 GitHub@24.54')}]} />
			<svg width={0} height={0} style={{position: 'absolute'}}>
				<defs>
					<filter id="cammb" x="-10%" y="-10%" width="120%" height="120%">
						<feGaussianBlur stdDeviation={`${mb.toFixed(1)} 0`} />
					</filter>
				</defs>
			</svg>
			<div style={{position: 'absolute', inset: 0, filter: mb > 0.6 ? 'url(#cammb)' : undefined}}>
				{/* back shelf with many other skills (parallax) */}
				{Array.from({length: 22}).map((_, i) => {
					const wx = i * 160 - 200;
					const x = wx - cam * 0.55 + 540;
					if (x < -200 || x > 1280) return null;
					return (
						<div key={'b' + i} style={{position: 'absolute', left: x - 60, top: 860, opacity: 0.32, filter: 'blur(3px)'}}>
							<Crate w={120} color={['#C7CBD6', '#E9C2B3', '#C9D9F2', '#D5C9F2'][i % 4]} g="letter" name="" />
						</div>
					);
				})}
				<div style={{position: 'absolute', left: 0, right: 0, top: 966, height: 14, background: '#E4E4EA', opacity: 0.6, filter: 'blur(2px)'}} />
				{/* bins under rejected crates (back part) */}
				{CR.filter((c) => !c.ok).map((c) => (
					<div key={'bb' + c.name} style={{position: 'absolute', left: sx(c.x) - 160, top: BIN_Y}}>
						<Bin w={320} h={300} />
					</div>
				))}
				{/* crates */}
				{CR.map((c) => {
					const f = k(t, c.fall, c.fall + 0.42, 0, 1, EI);
					const stamp = pop(t, c.stamp, 0.38, 2.2);
					return (
						<div key={c.name} style={{position: 'absolute', left: sx(c.x) - 165, top: FLOOR - 290 + f * 470, transform: `rotate(${f * 22}deg) scale(${1 - 0.22 * f})`, transformOrigin: '50% 100%'}}>
							<Crate w={330} color={c.color} g={c.g} name={c.name} dim={!c.ok && t > c.stamp ? 0.5 : 0} />
							{stamp > 0 ? (
								<div style={{position: 'absolute', left: 100, top: 90, transform: `scale(${stamp}) rotate(-12deg)`}}>
									{c.ok ? <Check s={140} /> : <Cross s={140} />}
								</div>
							) : null}
						</div>
					);
				})}
				{/* shelf with trapdoors */}
				{[-1, 0, 1, 2, 3].map((i) => {
					const wx0 = i * 980 + 700 - 180 + 360, w = 980 - 360;
					return <div key={'s' + i} style={{position: 'absolute', left: sx(wx0) - 0, top: FLOOR, width: w, height: 34, background: '#DCDCE3', borderRadius: 8, boxShadow: 'inset 0 -8px 0 #C8C8D0'}} />;
				})}
				{CR.map((c) => {
					const open = c.ok ? 0 : k(t, c.fall - 0.05, c.fall + 0.2, 0, 1, EO) * (1 - k(t, c.fall + 0.7, c.fall + 0.95));
					return <div key={'d' + c.name} style={{position: 'absolute', left: sx(c.x) - 180, top: FLOOR, width: 360, height: 34, background: c.ok ? '#DCDCE3' : '#D3D3DB', borderRadius: 8, boxShadow: 'inset 0 -8px 0 #C2C2CB', transformOrigin: '0% 50%', transform: `rotate(${open * 80}deg)`}} />;
				})}
				{/* bins front */}
				{CR.filter((c) => !c.ok).map((c) => (
					<div key={'bf' + c.name} style={{position: 'absolute', left: sx(c.x) - 160, top: BIN_Y}}>
						<Bin w={320} h={300} front />
					</div>
				))}
				{/* bubbles */}
				{CR.map((c, i) => {
					const p = pop(t, c.at, 0.42, 1.4);
					const out = c.ok ? 0 : k(t, c.fall, c.fall + 0.25);
					if (p <= 0 || out >= 1) return null;
					const bw = c.ok ? 600 : 540;
					return (
						<div key={'q' + c.name} style={{position: 'absolute', left: sx(c.x) - bw / 2, top: c.ok ? 470 : 560, transform: `scale(${Math.min(1.03, p) * (1 - out)})`, transformOrigin: '50% 100%', opacity: c01(p * 2) * (1 - out)}}>
							<Bubble w={bw}>
								{i === 0 ? (
									<div style={{display: 'flex', alignItems: 'center', gap: 18}}>
										<div style={{width: 72, height: 72, borderRadius: 36, background: '#E8F0FE', display: 'flex', alignItems: 'center', justifyContent: 'center'}}><DownIcon s={38} /></div>
										<div>
											<div style={{fontFamily: SANS, fontSize: 52, fontWeight: 900, color: t > c.stamp ? C.red : C.ink, lineHeight: 1}}>{Math.round(vA)}</div>
											<div style={{fontFamily: SANS, fontSize: 25, color: C.grey, marginTop: 4}}>{t > c.stamp ? 'установок — мало' : 'установок'}</div>
										</div>
									</div>
								) : null}
								{i === 1 ? (
									<div style={{display: 'flex', alignItems: 'center', gap: 18}}>
										<div style={{width: 72, height: 72, borderRadius: 36, background: '#F1F1F4', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 40, fontWeight: 900, color: '#9A9AA2'}}>?</div>
										<div>
											<div style={{fontFamily: SANS, fontSize: 34, fontWeight: 800, color: t > c.stamp ? C.red : C.ink}}>автор неизвестен</div>
											<div style={{fontFamily: SANS, fontSize: 25, color: C.grey, marginTop: 4}}>{t > c.stamp ? 'репутации нет' : 'источник: ???'}</div>
										</div>
									</div>
								) : null}
								{i === 2 ? (
									<div style={{display: 'flex', flexDirection: 'column', gap: 12}}>
										{[
											{at: 23.6, icon: <DownIcon s={30} />, txt: '214 000 установок'},
											{at: 23.78, icon: <ShieldIcon s={32} />, txt: 'проверенный автор'},
										].map((r, j) => (
											<div key={j} style={{display: 'flex', alignItems: 'center', gap: 14, opacity: k(t, r.at, r.at + 0.2), transform: `translateX(${(1 - k(t, r.at, r.at + 0.25)) * -20}px)`}}>
												{r.icon}
												<div style={{fontFamily: SANS, fontSize: 30, fontWeight: 700, color: C.ink, flex: 1}}>{r.txt}</div>
												<div style={{transform: `scale(${pop(t, r.at + 0.15, 0.3)})`}}><Check s={36} /></div>
											</div>
										))}
										<div style={{display: 'flex', alignItems: 'center', gap: 14, background: '#F6F8FA', borderRadius: 18, padding: '10px 14px', border: '1.5px solid #E4E7EB'}}>
											<GitHubMark s={40} />
											<StarIcon s={34} />
											<Odo value={v3} digits={5} size={42} vel={v3v} />
											<div style={{marginLeft: 'auto', transform: `scale(${pop(t, 24.3, 0.3)})`}}><Check s={36} /></div>
										</div>
									</div>
								) : null}
							</Bubble>
						</div>
					);
				})}
				{/* inspector crab */}
				<CrabRig x={sx(crabW) + shake} y={FLOOR - hop} u={21} s={pop(t, 20.9, 0.4)} eyes={eyes as any} walk={walking} arms={win ? ['up', 'up'] : ['mid', 'up']} sq={wob(t, 21.72, 0.12) + wob(t, 22.74, 0.12)}>
					{!win ? (
						<div style={{position: 'absolute', left: 205, top: -86, transform: `rotate(${Math.sin(t * 5) * 6 - 8}deg)`, transformOrigin: '20% 85%'}}>
							<MagPix u={14} />
						</div>
					) : null}
				</CrabRig>
				<Confetti x={sx(2660)} y={760} at={24.36} n={40} seed="ins" />
				<Sparkle x={sx(2660) + 210} y={760} at={24.4} />
				<Sparkle x={sx(2660) - 200} y={800} at={24.46} s={28} color={C.green} />
			</div>
		</Scene>
	);
};

/* ================= FOLDER · crab carries skills in 28.62–30.32 ================= */
const NEW_AT = [28.74, 28.92, 29.1];
export const Folder = () => {
	const t = useT();
	const X = 110, Y = 560, W = 860, H = 600;
	const items = [
		{n: 'find-skills/', at: 0},
		{n: 'pdf-tools/', at: 0},
		{n: 'reels-script/', at: NEW_AT[0]},
		{n: 'hook-generator/', at: NEW_AT[1]},
		{n: 'auto-captions/', at: NEW_AT[2]},
	];
	const glow = k(t, 29.36, 29.6);
	const ck = pop(t, 29.4, 0.4);
	const crabX = kf(t, [[28.62, -120], [28.86, 400]], (x) => x);
	const walking = t < 28.86;
	const crabBottom = 1600, crabTop = crabBottom - 8 * 17;
	const happy = t > 29.3;
	return (
		<Scene id="folder" from={28.62} to={30.32} enter="whipUp" dIn={0.34} exit="blur" dOut={0.27}>
			<DotGrid cy={950} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@27.12 Claude@27.48 сам@27.72 скачивает@28.02', {1: {c: C.coral, b: 800}})}]} />
			<Caption y={CAP + 64} lines={[{size: 84, words: ws('добавляет@28.74 в@29.28 твою@29.36 систему@29.58', {3: {c: C.green, u: 'brush'}})}]} />
			<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 34, border: '1.5px solid #ECECF0', boxShadow: `0 44px 90px rgba(10,10,20,.15), 0 10px 28px rgba(10,10,20,.07)${glow > 0 ? `, 0 0 0 ${(4 * glow).toFixed(1)}px ${C.green}, 0 0 70px rgba(34,163,85,${(0.35 * glow).toFixed(2)})` : ''}`}}>
				<div style={{position: 'absolute', left: 40, top: 36, display: 'flex', alignItems: 'center', gap: 22}}>
					<FolderIcon w={84} />
					<div style={{fontFamily: MONO, fontSize: 38, fontWeight: 800, color: C.ink, letterSpacing: -1}}>~/.claude/skills/</div>
				</div>
				<div style={{position: 'absolute', left: 40, right: 40, top: 138, height: 2, background: '#F0F0F3'}} />
				{items.map((it, i) => {
					const isNew = it.at > 0;
					const p = isNew ? k(t, it.at + 0.12, it.at + 0.4, 0, 1, EO) : 1;
					const pill = isNew ? pop(t, it.at + 0.25, 0.35) : 0;
					return (
						<div key={i} style={{position: 'absolute', left: 44, right: 40, top: 160 + i * 82, height: 76, display: 'flex', alignItems: 'center', opacity: p, transform: `translateY(${(1 - p) * 30}px)`, filter: p < 0.98 ? `blur(${((1 - p) * 8).toFixed(2)}px)` : undefined}}>
							<span style={{fontFamily: MONO, fontSize: 32, color: '#B4B4BB', whiteSpace: 'pre'}}>{i < items.length - 1 ? '├─ ' : '└─ '}</span>
							<span style={{fontFamily: MONO, fontSize: 32, fontWeight: isNew ? 800 : 500, color: isNew ? C.ink : '#9A9AA2'}}>{it.n}</span>
							{pill > 0 ? <span style={{marginLeft: 'auto', background: C.greenSoft, color: C.green, borderRadius: 18, padding: '6px 18px', fontFamily: SANS, fontSize: 24, fontWeight: 800, transform: `scale(${pill})`}}>+ новый</span> : null}
						</div>
					);
				})}
			</div>
			{ck > 0 ? (
				<div style={{position: 'absolute', left: X + W - 58, top: Y - 58, transform: `scale(${ck})`}}>
					<Check s={116} />
				</div>
			) : null}
			<Sparkle x={X + W + 30} y={Y - 80} at={29.45} />
			<Sparkle x={X + W - 120} y={Y - 90} at={29.52} s={26} color={C.green} />
			{/* floor */}
			<div style={{position: 'absolute', left: 60, right: 60, top: crabBottom - 6, height: 12, borderRadius: 6, background: '#EDEDF1'}} />
			{/* crates carried on the head, thrown one by one into the folder */}
			{RESULTS.slice(0, 3).map((r, j) => {
				const order = 2 - j; // top crate goes first
				const at = NEW_AT[order];
				const f = k(t, at - 0.12, at + 0.2, 0, 1, EIO);
				if (f >= 1) return null;
				const hx = crabX, hy = crabTop - 50 - j * 92 + (walking ? -Math.abs(Math.sin(t * 20)) * 6 : 0);
				const tx = X + 360, ty = Y + 160 + (2 + order) * 82 + 38;
				const x = mix(hx, tx, f), y = mix(hy, ty, f) - Math.sin(Math.PI * f) * 200;
				return (
					<div key={j} style={{position: 'absolute', left: x - 52, top: y - 46, transform: `scale(${mix(1, 0.4, f)}) rotate(${(j - 1) * 4 + f * 200}deg)`, opacity: 1 - c01((f - 0.75) * 4)}}>
						<Crate w={104} color={r.color} g={r.g} name="" />
					</div>
				);
			})}
			<CrabRig x={crabX} y={crabBottom - (happy ? Math.abs(Math.sin((t - 29.3) * 10)) * 30 * c01(1 - (t - 29.3)) : 0)} u={17} eyes={happy ? 'happy' : t > 28.86 ? 'up' : 'right'} walk={walking} arms={['up', 'up']} sq={NEW_AT.reduce((s, a) => s + wob(t, a, 0.08), 0)} />
		</Scene>
	);
};
