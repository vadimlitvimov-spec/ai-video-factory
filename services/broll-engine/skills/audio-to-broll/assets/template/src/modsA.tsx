import React from 'react';
import {random} from 'remotion';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, wob,
	CrabRig, Crab, Win, Asterisk, Sparkle, Tile, Cursor,
} from './ui';
import {Sticker, NumBadge, GhPill, Typed, TextWall, TermHead, tl, Dot, InputBox, ProgressStrip, Piece, ModTitleBadge} from './widgets';
import {ClawdAct} from './acts';
import {AnthropicWord, ModIcon, ModKind} from './logos';

import {CAP} from './ui';
import {AsteriskWipe} from './motion';
export {CAP, AsteriskWipe};

/* ================= M1 · HOOK: wall of text 0–3.0 ================= */
const LOG = [
	['● ', 'Update', '(src/components/Hero.tsx)'], ['  ⎿ ', '', 'Updated with 12 additions and 4 removals'], ['− ', '', '<h1>Лучший сервис</h1>'], ['+ ', '', '<h1>Запуск за 5 минут</h1>'],
	['● ', 'Read', '(src/app.tsx)'], ['● ', 'Update', '(src/styles.css)'], ['  ⎿ ', '', 'Updated with 6 additions and 1 removal'], ['+ ', '', 'padding: 64px 24px;'],
	['● ', 'Update', '(src/components/Pricing.tsx)'], ['− ', '', 'price="$29" />'], ['+ ', '', 'price="$19"'], ['● ', 'Bash', '(npm run build)'],
	['  ⎿ ', '', 'built in 2.41s · 14 modules'], ['● ', 'Update', '(src/components/Footer.tsx)'], ['+ ', '', '<Footer links={links} />'], ['● ', 'Write', '(src/hooks/useTheme.ts)'],
];
export const M1 = () => {
	const t = useT();
	const s = 240 * t + 900 * t * t;
	const LH = 40, first = Math.floor(s / LH), off = s - first * LH;
	const vel = 240 + 1800 * t;
	const mb = Math.min(14, vel / 260);
	const termOut = k(t, 1.5, 1.95, 0, 1, EIO);
	return (
		<Scene id="m1" from={0} to={3.02} drift={0.02}>
			<DotGrid cy={1100} />
			<TextWall y0={540} build={[1.55, 2.55]} />
			{termOut < 1 ? (
				<div style={{position: 'absolute', inset: 0, opacity: 1 - termOut, transform: `translateY(${-termOut * 160}px) scale(${1 - 0.3 * termOut})`, filter: termOut > 0 ? `blur(${(termOut * 10).toFixed(1)}px)` : undefined}}>
					<Win x={60} y={540} w={960} h={1020} dark title="Claude Code — ~/landing" ghost={k(t, 0, 0.3, 1, 0)}>
						<TermHead />
						<svg width={0} height={0} style={{position: 'absolute'}}>
							<defs><filter id="logmb" x="-5%" y="-20%" width="110%" height="140%"><feGaussianBlur stdDeviation={`0 ${mb.toFixed(1)}`} /></filter></defs>
						</svg>
						<div style={{position: 'absolute', left: 30, right: 30, top: 130, bottom: 24, overflow: 'hidden'}}>
							<div style={{position: 'absolute', inset: 0, filter: 'url(#logmb)'}}>
								{Array.from({length: 24}).map((_, j) => {
									const L = LOG[(first + j) % LOG.length];
									const col = L[0] === '− ' ? '#FF8A8E' : L[0] === '+ ' ? '#6EE7A0' : '#D4D4D9';
									return (
										<div key={first + j} style={{position: 'absolute', top: j * LH - off, ...tl(22, col), background: L[0] === '− ' ? 'rgba(229,72,77,.14)' : L[0] === '+ ' ? 'rgba(34,197,94,.13)' : undefined, width: '100%'}}>
											<span style={{color: L[0] === '● ' ? C.coral : col}}>{L[0]}</span><b style={{color: '#fff'}}>{L[1]}</b>{L[2]}
										</div>
									);
								})}
							</div>
						</div>
					</Win>
					<CrabRig x={880} y={548} u={12} s={pop(t, 0.05, 0.4)} eyes="squint" arms={[Math.sin(t * 32) > 0 ? 'up' : 'mid', Math.sin(t * 32) > 0 ? 'mid' : 'up']} sq={Math.abs(Math.sin(t * 32)) * 0.06} />
				</div>
			) : null}
			<Caption y={CAP} lines={[
				{size: 46, weight: 500, color: C.lead, words: ws('Claude@0 Code@.28 правит@.60 файлы,@.94', {0: {c: C.coral, b: 800}, 1: {c: C.coral, b: 800}})},
				{size: 90, words: ws('а@1.50 ты@1.68 читаешь@1.82')},
				{size: 90, words: ws('стену@2.20 текста?@2.54', {0: {c: C.coral, u: 'brush'}})},
			]} />
			<ClawdAct act="scratch" x={540} y={1740} u={30} at={2.22} />
		</Scene>
	);
};

/* ================= M2 · Anthropic added mods 2.98–4.62 ================= */
export const M2 = () => {
	const t = useT();
	const WX = 110, WY = 540, WW = 860, WH = 780;
	const s1 = k(t, 3.3, 3.55, 0, 1, EO), s2 = k(t, 3.55, 3.85, 0, 1, EO), s3 = pop(t, 3.92, 0.4, 2);
	const flash = (at: number) => Math.max(0, 1 - Math.abs(t - at - 0.05) / 0.25);
	return (
		<Scene id="m2" from={2.98} to={4.62} exit="blur" dOut={0.24} drift={0.03}>
			<DotGrid cy={1000} />
			<Caption y={CAP} lines={[
				{size: 46, weight: 500, color: C.lead, words: ws('Anthropic@3.00 добавили@3.44', {0: {b: 900, c: C.ink}})},
				{size: 128, words: ws('моды@3.92', {0: {c: C.coral, u: 'brush'}})},
			]} />
			<Win x={WX} y={WY} w={WW} h={WH} dark title="Claude Code — ~/landing" glow={flash(3.55) + flash(3.85) > 0.01 ? `rgba(217,119,87,${(0.5 * Math.max(flash(3.55), flash(3.85))).toFixed(2)})` : undefined}>
				<TermHead />
				<div style={{position: 'absolute', left: 30, top: 140, width: 470}}>
					<div style={{...tl(21, '#EDEDF0'), background: '#2D2D33', borderRadius: 10, padding: '4px 12px', display: 'inline-block'}}>{'> обнови лендинг'}</div>
					<div style={tl(21)}><Dot c={C.coral} /><b style={{color: '#fff'}}>Update</b>(Hero.tsx)</div>
					<div style={tl(21, '#9A9AA2')}>{'  ⎿ +12 −4'}</div>
					<div style={tl(21)}><Dot c={C.coral} /><b style={{color: '#fff'}}>Update</b>(styles.css)</div>
				</div>
				{/* module 2: docked side pane */}
				<div style={{position: 'absolute', top: 130, bottom: 160, right: 0, width: 300, background: '#202024', borderLeft: '2px solid #34343A', transform: `translateX(${(1 - s2) * 320}px)`, padding: '18px 20px', boxSizing: 'border-box'}}>
					<div style={{...tl(18, '#77777F'), letterSpacing: 2}}>FILES</div>
					{[['▾ src', ''], ['  Hero.tsx', '#F59E0B'], ['  app.tsx', '#A78BFA'], ['  styles.css', ''], ['  Pricing.tsx', '#22C55E']].map(([n, c], i) => (
						<div key={i} style={{...tl(20, c || '#C9C9CF'), background: c ? `${c}22` : undefined, borderRadius: 8, padding: '0 8px'}}>{n}</div>
					))}
				</div>
				{/* module 1: progress strip above the prompt */}
				<div style={{position: 'absolute', left: 30, right: 30, top: 520, transform: `translateY(${(1 - s1) * -260}px)`, opacity: c01(s1 * 3)}}>
					<ProgressStrip p={0.5} done={3} total={6} working={2} glow={flash(3.55)} />
				</div>
				<InputBox y={600} />
			</Win>
			{s3 > 0 ? (
				<div style={{position: 'absolute', left: WX + WW - 230, top: WY + WH - 40, transform: `scale(${s3}) rotate(-4deg)`, background: C.coral, color: '#fff', borderRadius: 22, padding: '14px 26px', fontFamily: MONO, fontSize: 30, fontWeight: 800, boxShadow: '0 16px 30px rgba(217,119,87,.35)'}}>▶ Replay</div>
			) : null}
			<Sparkle x={WX + 40} y={WY + 500} at={3.55} />
			<Sparkle x={WX + WW - 30} y={WY + 120} at={3.85} />
			{/* Anthropic wordmark + the three mod icons flying in with their modules */}
			<div style={{position: 'absolute', left: 0, right: 0, top: 462, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 14, transform: `scale(${pop(t, 3.0, 0.4)})`}}>
				<Asterisk size={34} rot={t * 40} />
				<AnthropicWord h={30} />
			</div>
			{([['progress', WX - 40, WY + 560, 3.32], ['tree', WX + WW - 50, WY + 90, 3.6], ['replay', WX + WW - 300, WY + WH - 70, 3.92]] as [ModKind, number, number, number][]).map(([kind, x, y, at]) => (
				<div key={kind} style={{position: 'absolute', left: x, top: y, transform: `scale(${pop(t, at, 0.4, 2)}) rotate(${Math.sin(t * 3 + x) * 5}deg)`}}>
					<ModIcon kind={kind} s={92} />
				</div>
			))}
			<ClawdAct act="jump" x={540} y={1740} u={22} at={3.92} />
		</Scene>
	);
};

/* ================= M3 · three mods 4.40–9.40 ================= */
const MiniPanel = () => (
	<div style={{display: 'flex', flexDirection: 'column', gap: 12}}>
		{[0.8, 0.5, 1].map((p, i) => (
			<div key={i} style={{display: 'flex', alignItems: 'center', gap: 10}}>
				<Crab u={2.6} outline={false} shadow={false} />
				<div style={{width: 92, height: 10, borderRadius: 5, background: '#E4E4EA'}}><div style={{width: `${p * 100}%`, height: '100%', borderRadius: 5, background: p >= 1 ? C.green : C.coral}} /></div>
			</div>
		))}
	</div>
);
const MiniTree = () => (
	<div style={{display: 'flex', flexDirection: 'column', gap: 8}}>
		{[['▾ src', ''], ['  app.tsx', '#A78BFA'], ['  Hero.tsx', '#F59E0B'], ['  Footer.tsx', '#22C55E']].map(([n, c], i) => (
			<div key={i} style={{fontFamily: MONO, fontSize: 19, fontWeight: 700, color: c || '#55555C', background: c ? `${c}26` : undefined, borderRadius: 6, padding: '1px 8px', whiteSpace: 'pre'}}>{n}</div>
		))}
	</div>
);
const MiniReplay = () => (
	<div style={{display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'center'}}>
		<div style={{width: 60, height: 60, borderRadius: 30, background: C.coral, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
			<svg width={26} height={26} viewBox="0 0 24 24"><path d="M7 4l13 8-13 8z" fill="#fff" /></svg>
		</div>
		<div style={{width: 130, height: 12, borderRadius: 4, background: '#F7C6C8'}} />
		<div style={{width: 130, height: 12, borderRadius: 4, background: '#BDEACD'}} />
	</div>
);
export const MODS: {n: string; d: string; ill: React.ReactNode; kind: ModKind}[] = [
	{n: 'Savvy Progress', d: 'работа агентов: модель, прогресс, расходы', ill: <MiniPanel />, kind: 'progress'},
	{n: 'File Tree', d: 'файлы: что читает, пишет и коммитит', ill: <MiniTree />, kind: 'tree'},
	{n: 'Replay Theater', d: 'правки: повтор каждого изменения', ill: <MiniReplay />, kind: 'replay'},
];
export const M3 = () => {
	const t = useT();
	const hlAt = [6.68, 7.74, 8.32];
	const active = t < hlAt[0] ? -1 : t < hlAt[1] ? 0 : t < hlAt[2] ? 1 : 2;
	const crabX = kf(t, [[4.5, 540], [6.6, 540], [6.9, 300], [7.7, 300], [7.95, 540], [8.3, 540], [8.55, 780]]);
	const walking = (t > 6.6 && t < 6.9) || (t > 7.7 && t < 7.95) || (t > 8.3 && t < 8.55);
	return (
		<Scene id="m3" from={4.4} to={9.4} enter="blur" dIn={0.25} exit="zoom" dOut={0.3} drift={0.015}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={5.66} lines={[
				{size: 46, weight: 500, color: C.lead, words: ws('Вот@4.56')},
				{size: 92, words: ws('три@4.76 расширения@4.98', {0: {c: C.coral}})},
			]} />
			<Caption y={CAP} lines={[
				{size: 46, weight: 500, color: C.lead, words: ws('которые@5.74 показывают@5.92 тебе@6.48')},
				{size: 66, words: ws('работу@6.68 агентов,@7.00', {1: {c: active === 0 ? C.coral : undefined}})},
				{size: 66, words: ws('файлы@7.74 и@8.12 внесённые@8.32 правки@8.78')},
			]} />
			{MODS.map((m, i) => {
				const ap = pop(t, 4.76 + i * 0.22, 0.5, 1.3);
				if (ap <= 0) return null;
				const on = active === i ? k(t, hlAt[i], hlAt[i] + 0.2) : 0;
				return (
					<div key={m.n} style={{position: 'absolute', left: 70, top: 520 + i * 250, width: 940, height: 228, background: '#fff', borderRadius: 30, border: '1.5px solid #ECECF0', boxShadow: `0 24px 50px rgba(10,10,20,.12)${on > 0 ? `, 0 0 0 ${(4 * on).toFixed(1)}px ${C.coral}, 0 0 50px rgba(217,119,87,${(0.3 * on).toFixed(2)})` : ''}`, transform: `translateX(${(1 - Math.min(1, ap)) * 140}px) scale(${1 + 0.025 * on})`, opacity: c01(ap * 2), display: 'flex', alignItems: 'center', gap: 30, padding: '0 34px', boxSizing: 'border-box'}}>
						<div style={{position: 'relative', width: 210, height: 170, borderRadius: 22, background: '#F6F6F8', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0}}>
							{m.ill}
							<div style={{position: 'absolute', left: -10, top: -10, width: 44, height: 44, borderRadius: 22, background: on > 0.5 ? C.coral : C.ink, color: '#fff', fontFamily: SANS, fontWeight: 900, fontSize: 24, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{i + 1}</div>
						</div>
						<div>
							<div style={{display: 'flex', alignItems: 'center', gap: 16}}>
								<div style={{transform: `rotate(${on * Math.sin(t * 10) * 6}deg) scale(${1 + 0.1 * on})`}}><ModIcon kind={m.kind} s={64} /></div>
								<div style={{fontFamily: MONO, fontSize: 40, fontWeight: 800, color: C.ink, letterSpacing: -1}}>{m.n}</div>
							</div>
							<div style={{fontFamily: SANS, fontSize: 25, color: '#6E6E75', marginTop: 12}}>{m.d}</div>
						</div>
					</div>
				);
			})}
			<CrabRig x={crabX} y={1580} u={16} s={pop(t, 4.6, 0.4)} walk={walking} eyes={active >= 0 ? 'up' : 'open'} arms={active >= 0 ? ['mid', 'up'] : ['up', 'up']} sq={wob(t, 6.9, 0.12) + wob(t, 7.95, 0.12) + wob(t, 8.55, 0.12)} />
		</Scene>
	);
};

/* ================= M4 · title: Savvy Progress 9.20–10.80 ================= */
export const M4 = () => {
	const t = useT();
	return (
		<Scene id="m4" from={9.2} to={10.8} enter="zoom" dIn={0.28} exit="shrink" dOut={0.3} drift={0.03}>
			<DotGrid cy={950} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Первый@9.32')}]} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 410, display: 'flex', justifyContent: 'center'}}><ModTitleBadge n={1} kind="progress" p={pop(t, 9.32, 0.4, 2)} p2={pop(t, 9.8, 0.45, 2)} /></div>
			<Typed text="Savvy Progress" a={9.8} b={10.46} size={100} top={660} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 850, display: 'flex', justifyContent: 'center', transform: `scale(${pop(t, 10.1, 0.4)})`}}>
				<GhPill repo="JohnnyVizz/claude-kit" stars="316" />
			</div>
			<div style={{position: 'absolute', left: 90, right: 90, top: 1060, transform: `translateY(${(1 - k(t, 9.9, 10.3)) * 60}px)`, opacity: k(t, 9.9, 10.2)}}>
				<ProgressStrip p={k(t, 9.9, 10.8, 0.15, 0.5)} done={Math.round(k(t, 9.9, 10.8, 1, 3))} total={6} working={3} />
			</div>
			{[0, 1, 2].map((i) => (
				<CrabRig key={i} x={kf(t, [[9.2, -120 - i * 160], [10.8, 820 - i * 170]], (x) => x)} y={1500} u={11} walk eyes="right" arms={['mid', i === 0 ? 'up' : 'mid']} />
			))}
		</Scene>
	);
};

/* ================= M5 · strip above the prompt 10.55–14.40 ================= */
export const M5 = () => {
	const t = useT();
	const join = k(t, 11.2, 11.6, 0, 1, EIO);
	const stripIn = k(t, 12.12, 12.45, 0, 1, EO);
	const p = k(t, 12.48, 14.3, 0.12, 0.5);
	const arrow = k(t, 13.3, 13.65, 0, 1, EIO);
	const WY = 600;
	return (
		<Scene id="m5" from={10.55} to={14.4} enter="blur" dIn={0.28} exit="whipLeft" dOut={0.3} drift={0.015}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={11.7} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Вместе@10.74 с@11.08')}, {size: 88, words: ws('Savvy@11.22 Flow@11.52', {0: {c: '#7C6CF2'}, 1: {c: '#7C6CF2'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('он@11.74 выводит@12.12 прогресс@12.48 задачи@12.84')}, {size: 88, words: ws('над@13.26 строкой@13.36 ввода@13.74', {2: {c: C.coral, u: 'brush'}})}]} />
			{/* two puzzle pieces clicking together */}
			<div style={{position: 'absolute', top: 455, left: mix(-420, 135, k(t, 10.7, 11.2, 0, 1, EO)) + join * 26}}>
				<Piece label="Savvy Flow" color="#7C6CF2" nub="right" kind="flow" />
			</div>
			<div style={{position: 'absolute', top: 455, left: mix(1100, 520, k(t, 10.85, 11.3, 0, 1, EO)) - join * 26}}>
				<Piece label="Savvy Progress" color={C.coral} nub="left" kind="progress" />
			</div>
			<Sparkle x={540} y={445} at={11.6} />
			<Win x={60} y={WY} w={960} h={880} dark title="Claude Code — ~/landing" ghost={k(t, 10.6, 10.9, 1, 0)}>
				<TermHead />
				<div style={{position: 'absolute', left: 30, right: 30, top: 140}}>
					<div style={{...tl(22, '#EDEDF0'), background: '#2D2D33', borderRadius: 10, padding: '4px 14px', display: 'inline-block'}}>{'> редизайн лендинга: hero, тарифы, футер'}</div>
					<div style={tl()}><Dot c={C.coral} /><b style={{color: '#fff'}}>Skill</b>(savvy-flow)</div>
					<div style={tl(22, '#9A9AA2')}>{'  ⎿ план: 6 шагов · 4 помощника'}</div>
					<div style={tl()}><Dot c={'#7C6CF2'} /><b style={{color: '#fff'}}>Task</b>(hero-section) <Dot c={'#7C6CF2'} /><b style={{color: '#fff'}}>Task</b>(pricing)</div>
					<div style={tl()}><Dot c={'#7C6CF2'} /><b style={{color: '#fff'}}>Task</b>(footer) <Dot c={'#7C6CF2'} /><b style={{color: '#fff'}}>Task</b>(tests)</div>
				</div>
				<div style={{position: 'absolute', left: 30, right: 30, top: 560, opacity: stripIn, transform: `translateY(${(1 - stripIn) * 60}px)`}}>
					<ProgressStrip p={p} done={Math.round(mix(1, 3, k(t, 12.48, 14.3)))} total={6} working={4} glow={k(t, 13.26, 13.5) * (0.6 + 0.4 * Math.sin(t * 10))} />
				</div>
				<InputBox y={644} />
			</Win>
			{/* hand-drawn arrow to the strip */}
			<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
				<defs><clipPath id="arrc"><rect x={0} y={0} width={1080 * arrow} height={1920} /></clipPath></defs>
				<g clipPath="url(#arrc)" opacity={arrow > 0 ? 1 : 0}>
					<path d="M 250 1640 C 200 1560, 210 1460, 260 1360 C 290 1300, 320 1240, 330 1200" fill="none" stroke={C.coral} strokeWidth={9} strokeLinecap="round" />
					<path d="M 300 1215 L 333 1196 L 350 1232" fill="none" stroke={C.coral} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />
				</g>
			</svg>
			<CrabRig x={820} y={1650} u={15} s={pop(t, 10.9, 0.4)} eyes={t > 13.2 ? 'happy' : 'up'} arms={t > 13.26 ? ['up', 'up'] : ['mid', 'mid']} sq={wob(t, 13.26, 0.15)} />
		</Scene>
	);
};
