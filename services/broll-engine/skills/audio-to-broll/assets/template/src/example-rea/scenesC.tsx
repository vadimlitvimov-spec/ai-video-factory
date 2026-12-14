import React from 'react';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, Win, Crab, Asterisk, Sparkle, Check} from '../ui';
import {ClawdAct} from '../acts';
import {Cam, CamKey, Float, Flash, Burst, Ripple, Dust, HandCircle, Slap, arc} from '../motion';
import {Thumb} from '../screens';
import {Backdrop, Floor} from '../backdrops';
import {Mark} from '../logos';

/* ================= C1 · работает с Claude Code, Cursor, Codex 60.5–65.25
 * camera darts to each agent as its cable plugs into the REA hub; data then flows along all cables. */
const HUB: [number, number] = [540, 1030];
const AGENTS = [
	{n: 'Claude Code', at: 61.68, x: 60, y: 570, logo: <Asterisk size={78} />},
	{n: 'Cursor', at: 62.42, x: 590, y: 570, logo: <Mark k="cursor" s={74} />},
	{n: 'Codex', at: 63.02, x: 60, y: 1270, logo: <Mark k="openai" s={74} />},
	{n: '+ другие агенты', at: 63.64, x: 590, y: 1270, logo: <Mark k="gemini" s={74} color="#4285F4" />},
];
const CARD_W = 430, CARD_H = 170;

export const SceneC1 = () => {
	const t = useT();
	const cam: CamKey[] = [[60.5, 540, 1000, 1], [61.5, 540, 1000, 1], [61.8, 440, 965, 1.09], [62.3, 440, 965, 1.09], [62.56, 640, 965, 1.09], [62.9, 640, 965, 1.09], [63.16, 440, 1075, 1.09], [63.5, 440, 1075, 1.09], [63.78, 640, 1075, 1.09], [64.2, 640, 1075, 1.09], [64.6, 540, 1020, 1]];
	const pulse = 1 + 0.04 * Math.sin(t * 8);
	const connected = AGENTS.filter((a) => t > a.at + 0.3).length;
	return (
		<Scene id="c1" from={60.5} to={65.25} enter="blur" exit="whipLeft" dIn={0.25} dOut={0.3} drift={0}>
			<DotGrid cy={1000} />
			<Cam keys={cam} hits={AGENTS.map((a) => a.at + 0.26)} amp={7}>
				{/* cables with data running along them */}
				<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
					{AGENTS.map((a, i) => {
						const sx = a.x + CARD_W / 2, sy = a.y + (i < 2 ? CARD_H : 0);
						const d = `M${sx} ${sy} C ${sx} ${(sy + HUB[1]) / 2}, ${HUB[0]} ${(sy + HUB[1]) / 2}, ${HUB[0]} ${HUB[1]}`;
						const p = k(t, a.at, a.at + 0.26, 0, 1, EIO);
						if (p <= 0) return null;
						return (
							<g key={a.n}>
								<path d={d} fill="none" stroke="#3A3A42" strokeWidth={11} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} />
								{p >= 1 ? <path d={d} fill="none" stroke={C.coral} strokeWidth={9} strokeLinecap="round" pathLength={1} strokeDasharray="0.05 0.2" strokeDashoffset={-t * 0.9} /> : null}
							</g>
						);
					})}
				</svg>
				{/* hub */}
				<div style={{position: 'absolute', left: HUB[0] - 130, top: HUB[1] - 130, width: 260, height: 260, borderRadius: 56, background: '#141416', boxShadow: `0 30px 60px rgba(10,10,20,.35), 0 0 ${30 + connected * 26}px rgba(217,119,87,${(0.18 * connected).toFixed(2)})`, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', transform: `scale(${pop(t, 60.62, 0.4, 2) * pulse})`}}>
					<div style={{fontFamily: SANS, fontSize: 130, fontWeight: 900, color: '#fff', lineHeight: 1}}>R</div>
					<div style={{fontFamily: MONO, fontSize: 25, fontWeight: 800, color: '#AEAEB6', marginTop: 6}}>REA · MCP</div>
				</div>
				{AGENTS.map((a) => <Ripple key={a.n} x={HUB[0]} y={HUB[1]} at={a.at + 0.26} r={260} />)}
				{AGENTS.map((a) => <Flash key={a.n} x={HUB[0]} y={HUB[1]} at={a.at + 0.26} r={240} color="#FFC9A8" />)}
				{/* agent cards */}
				{AGENTS.map((a, i) => {
					const ap = pop(t, a.at - 0.12, 0.42, 1.5);
					if (ap <= 0) return null;
					const on = t > a.at + 0.3;
					return (
						<Float key={a.n} amp={5} speed={2.4} phase={i} style={{position: 'absolute', left: a.x, top: a.y}}>
							<div style={{position: 'relative', width: CARD_W, height: CARD_H, background: '#fff', borderRadius: 30, border: `3px solid ${on ? C.green : '#ECECF0'}`, boxShadow: '0 26px 54px rgba(10,10,20,.16)', display: 'flex', alignItems: 'center', gap: 20, padding: '0 24px', boxSizing: 'border-box', transform: `scale(${Math.min(1.06, ap)})`}}>
								{a.logo}
								<div>
									<div style={{fontFamily: SANS, fontSize: i === 3 ? 28 : 36, fontWeight: 800, color: C.ink, whiteSpace: 'nowrap'}}>{a.n}</div>
									<div style={{fontFamily: MONO, fontSize: 21, color: on ? C.green : C.grey, marginTop: 6}}>{on ? '● подключён' : 'подключение…'}</div>
								</div>
								{on ? <div style={{position: 'absolute', right: -16, top: -16, transform: `scale(${pop(t, a.at + 0.3, 0.3, 2.2)})`}}><Check s={52} /></div> : null}
							</div>
						</Float>
					);
				})}
				{/* crab on the hub catches every cable */}
				<ClawdAct act={t > 64.3 ? 'trophy' : 'point'} x={540} y={HUB[1] - 130} u={16} at={60.8} flip={t > 62.3 && t < 62.96 ? false : t > 61.5 && t < 62.3 ? true : t > 62.96 && t < 63.5} />
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={63.42} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Инструмент@60.62 работает@61.00 с@61.46')}]} />
			{AGENTS.slice(0, 3).map((a, i) => <Caption key={a.n} y={CAP + 64} out={[62.36, 62.96, 63.42][i]} lines={[{size: 88, words: ws(`${a.n.replace(' ', '_')}@${a.at}`, {0: {c: i === 0 ? C.coral : C.ink}})}]} />)}
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@63.46 другими@63.64')}, {size: 84, words: ws('агентами@64.02 для@64.44 кода@64.60', {2: {c: C.coral, u: 'brush'}})}]} />
		</Scene>
	);
};

/* ================= C2 · у конкурента появится фишка: исследовать и сделать свою 65.0–70.55
 * crab sneaks in, x-ray lens opens the new feature, it falls apart into layers,
 * the layers drop into your window and turn your colour. */
const LAYERS = [['интерфейс', '#60A5FA'], ['логика', '#A78BFA'], ['данные', '#34D399']];

const Feature: React.FC<{color: string; label: string; w?: number}> = ({color, label, w = 360}) => (
	<div style={{width: w, height: 150, borderRadius: 24, background: `linear-gradient(135deg, ${color}, ${color}CC)`, color: '#fff', padding: '18px 22px', boxSizing: 'border-box', fontFamily: SANS, boxShadow: '0 20px 40px rgba(10,10,20,.2)'}}>
		<div style={{fontSize: 34, fontWeight: 900}}>{label}</div>
		<div style={{height: 12, width: '80%', borderRadius: 6, background: 'rgba(255,255,255,.55)', marginTop: 14}} />
		<div style={{height: 12, width: '56%', borderRadius: 6, background: 'rgba(255,255,255,.4)', marginTop: 10}} />
	</div>
);
const Fence: React.FC<{y: number}> = ({y}) => (
	<div style={{position: 'absolute', left: -40, right: -40, top: y, height: 190, display: 'flex', gap: 14}}>
		<div style={{position: 'absolute', left: 0, right: 0, top: 90, height: 26, background: '#F4F2EC', border: '2px solid #E4E1D8'}} />
		{Array.from({length: 16}).map((_, i) => <div key={i} style={{width: 62, height: 190, background: '#FBFAF6', border: '2px solid #E4E1D8', borderRadius: '31px 31px 0 0', position: 'relative'}} />)}
	</div>
);

export const SceneC2 = () => {
	const t = useT();
	const lens = kf(t, [[68.3, 330], [68.9, 590], [69.1, 470]]);
	const lensOn = k(t, 68.26, 68.4) * (1 - k(t, 69.1, 69.26));
	const split = k(t, 69.08, 69.42, 0, 1, EO);
	const dropAt = (i: number) => 69.64 + i * 0.1;
	const newCard = pop(t, 66.42, 0.4, 2);
	const FX = 610, FY = 720; // feature on the competitor's page
	const OWN = {x: 500, y: 1200};
	const mine = pop(t, 70.14, 0.34, 2);
	return (
		<Scene id="c2" from={65.0} to={70.55} enter="whipLeft" exit="whipUp" dIn={0.3} dOut={0.28} drift={0.012}>
			<DotGrid cy={1000} />
			<Floor y={1600} />
			{/* competitor page: a believable product, not grey boxes */}
			<Win x={60} y={480} w={960} h={560} browser={{tab: 'Planora — конкурент', url: 'planora.app'}}>
				<div style={{position: 'absolute', inset: 0, background: '#fff', fontFamily: SANS}}>
					<div style={{display: 'flex', alignItems: 'center', gap: 24, padding: '16px 28px', borderBottom: '1.5px solid #F0F0F3', fontSize: 23, fontWeight: 600, color: '#55555C'}}>
						<div style={{width: 42, height: 42, borderRadius: 12, background: '#111', color: '#fff', fontWeight: 900, fontSize: 24, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>P</div>
						<span style={{color: C.ink, fontWeight: 800}}>Planora</span><span>Продукт</span><span>Цены</span><span>Блог</span>
						<div style={{marginLeft: 'auto', background: '#111', color: '#fff', borderRadius: 12, padding: '8px 18px'}}>Начать</div>
					</div>
					<div style={{position: 'absolute', left: 28, top: 100, width: 470}}>
						<div style={{fontSize: 46, fontWeight: 900, color: C.ink, lineHeight: 1.1, letterSpacing: -1}}>Планы команды в одном месте</div>
						<div style={{fontSize: 24, color: '#6E6E75', marginTop: 12}}>Задачи, сроки, отчёты</div>
						<div style={{display: 'flex', gap: 12, marginTop: 20}}><Thumb w={140} h={110} seed={21} /><Thumb w={140} h={110} seed={22} kind="chart" /><Thumb w={140} h={110} seed={23} kind="ui" /></div>
					</div>
				</div>
			</Win>
			{/* the new feature appears on their page */}
			{newCard > 0 && split < 1 ? (
				<div style={{position: 'absolute', left: FX, top: FY, transform: `scale(${newCard})`, opacity: 1 - split}}>
					<Feature color="#7C6CF2" label="AI-поиск" />
					<div style={{position: 'absolute', right: -14, top: -20, background: C.pink, color: '#fff', borderRadius: 14, padding: '4px 14px', fontFamily: SANS, fontSize: 24, fontWeight: 900, transform: `rotate(6deg) scale(${pop(t, 66.6, 0.3, 2.4)})`}}>NEW</div>
				</div>
			) : null}
			<Sparkle x={FX + 390} y={FY - 30} at={66.6} />
			<Sparkle x={FX - 30} y={FY + 160} at={66.7} s={26} color={C.pink} />
			<HandCircle x={FX - 34} y={FY - 40} w={430} h={230} at={67.48} dur={0.36} />
			{/* x-ray lens: inside the circle the code is visible */}
			{lensOn > 0 ? (
				<div style={{position: 'absolute', left: FX + lens - 240 - 130 - 180 + 180, top: FY + 75 - 130, width: 260, height: 260, opacity: lensOn}}>
					<div style={{position: 'absolute', inset: 0, borderRadius: '50%', overflow: 'hidden', background: '#0D0F14', border: '12px solid #2B2B2E', boxSizing: 'border-box', fontFamily: MONO, fontSize: 19, color: '#7EE8A8', padding: '46px 22px', lineHeight: 1.45, boxShadow: '0 0 40px rgba(126,232,168,.5)'}}>
						{'tokenize(q)\nindex.find()\nrank(hits)\nreturn top'.split('\n').map((s) => <div key={s}>{s}</div>)}
					</div>
					<div style={{position: 'absolute', left: 214, top: 214, width: 30, height: 120, borderRadius: 14, background: '#8A5A3B', transform: 'rotate(-45deg)', transformOrigin: '50% 0'}} />
				</div>
			) : null}
			{/* exploded view, then the layers fall into your window */}
			{LAYERS.map(([n, c], i) => {
				if (split <= 0) return null;
				const lx = FX + 10 + i * 18, ly = FY - 10 + i * mix(0, 96, split);
				const f = arc(t, dropAt(i), dropAt(i) + 0.3, [lx, ly], [OWN.x + 60, OWN.y + 130 + i * 56], 70, EI);
				const fp = t < dropAt(i) ? 0 : f.p;
				if (t > dropAt(i) + 0.3) return null;
				return (
					<div key={n} style={{position: 'absolute', left: mix(lx, f.x, fp ? 1 : 0), top: mix(ly, f.y, fp ? 1 : 0), width: 340, height: 84, borderRadius: 16, background: c, color: '#fff', fontFamily: SANS, fontSize: 32, fontWeight: 800, display: 'flex', alignItems: 'center', paddingLeft: 24, boxSizing: 'border-box', boxShadow: '0 14px 28px rgba(10,10,20,.22)', transform: `skewY(${-6 * (1 - fp)}deg) scale(${mix(1, 0.86, fp)})`}}>{n}</div>
				);
			})}
			<Fence y={1400} />
			{/* your window takes the layers and turns your colour */}
			<Win x={OWN.x} y={mix(2000, OWN.y, k(t, 68.8, 69.3, 0, 1, EO))} w={520} h={380} title="~/my-app" glow={t > 70.14 ? `rgba(217,119,87,${(0.5 * (1 - k(t, 70.2, 70.5))).toFixed(2)})` : undefined}>
				<div style={{position: 'absolute', inset: 0, background: '#FFF9F6'}}>
					<div style={{position: 'absolute', left: 20, top: 14, fontFamily: MONO, fontSize: 21, color: C.grey}}>src/features/search</div>
					{LAYERS.map(([n], i) => {
						const a = k(t, dropAt(i) + 0.26, dropAt(i) + 0.36);
						return <div key={n} style={{position: 'absolute', left: 20, right: 20, top: 56 + i * 80, height: 68, borderRadius: 14, opacity: a, background: t > 70.14 ? C.coral : LAYERS[i][1], color: '#fff', fontFamily: SANS, fontSize: 28, fontWeight: 800, display: 'flex', alignItems: 'center', paddingLeft: 20, transform: `scale(${1 + 0.05 * (1 - a)})`}}>{n}</div>;
					})}
				</div>
			</Win>
			{mine > 0 ? <Slap x={760} y={1190} at={70.14} rot={-5}><div style={{background: C.coral, color: '#fff', borderRadius: 16, padding: '8px 22px', fontFamily: SANS, fontSize: 30, fontWeight: 900}}>своя версия</div></Slap> : null}
			<Burst x={760} y={1380} at={70.14} n={12} r0={300} r1={370} w={7} />
			{/* crab behind the fence, then on the ladder of the story */}
			{t < 68.1 ? <ClawdAct act="sneak" x={kf(t, [[65.1, -120], [66.9, 260]], (x) => x)} y={1600} u={22} at={65.1} instant walk={t < 66.9} /> : null}
			{t >= 68.1 && t < 69.6 ? <ClawdAct act="inspect" x={230} y={1600} u={22} at={68.1} instant /> : null}
			{t >= 69.6 ? <ClawdAct act="hammer" x={200} y={1600} u={22} at={69.6} instant rate={2} /> : null}
			<Dust x={760} y={1560} at={70.14} spread={300} />
			<CapShield h={440} />
			<Caption y={CAP} out={66.82} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Так@65.10 что,@65.34 когда@65.66 у@65.82')}, {size: 88, words: ws('конкурента@65.94 появится@66.42', {0: {c: C.pink}})}]} />
			<Caption y={CAP} out={68.1} lines={[{size: 46, weight: 500, color: C.lead, words: ws('появится@66.86 нужная@66.90 тебе@67.26')}, {size: 92, words: ws('фишка@67.48', {0: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={69.6} lines={[{size: 46, weight: 500, color: C.lead, words: ws('можно@68.16 исследовать@68.40', {1: {c: C.coral, b: 800}})}, {size: 88, words: ws('её@68.92 устройство@69.08')}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@69.64')}, {size: 92, words: ws('сделать@69.84 свою@70.12', {1: {c: C.coral, u: 'brush'}})}]} />
		</Scene>
	);
};
void Crab;
void mix;
void EIO;
void c01;
void Flash;
