import React from 'react';
import {Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, c01, wob, CrabRig, Win, Sparkle, Check, Asterisk} from './ui';
import {ClawdAct} from './acts';
import {ModIcon, FileIcon, GitLogo} from './logos';
import {tl, Spinner, ProgressStrip, MODEL_C} from './widgets';
import {CAP, MODS} from './modsA';

/* ================= M3 v2 · unboxing three mods + live preview carousel 4.40–9.40 ================= */
const ROW_X = [240, 540, 840];
const PURPLE = '#A78BFA', ORANGE = '#F59E0B', GREEN = '#22C55E';

const GiftBox: React.FC<{lid: number}> = ({lid}) => (
	<div style={{position: 'relative', width: 300, height: 260}}>
		<div style={{position: 'absolute', left: 0, top: 50, width: 300, height: 210, borderRadius: '0 0 26px 26px', background: '#fff', border: '2px solid #ECECF0', boxShadow: '0 30px 60px rgba(10,10,20,.15)', overflow: 'hidden'}}>
			<div style={{position: 'absolute', left: 120, top: 0, width: 60, height: '100%', background: C.coral}} />
		</div>
		<div style={{position: 'absolute', left: -16, top: 0, width: 332, height: 70, borderRadius: 18, background: C.coral, boxShadow: 'inset 0 -8px 0 rgba(0,0,0,.12)', transformOrigin: '20% 100%', transform: `translate(${-170 * lid}px, ${-420 * lid}px) rotate(${-38 * lid}deg)`, opacity: 1 - c01((lid - 0.7) * 3)}}>
			<div style={{position: 'absolute', left: 136, top: 0, width: 60, height: 70, background: '#fff', opacity: 0.9}} />
			<div style={{position: 'absolute', left: 92, top: -46, width: 70, height: 52, borderRadius: '50% 50% 10% 50%', border: '14px solid #fff', boxSizing: 'border-box', transform: 'rotate(-20deg)'}} />
			<div style={{position: 'absolute', left: 170, top: -46, width: 70, height: 52, borderRadius: '50% 50% 50% 10%', border: '14px solid #fff', boxSizing: 'border-box', transform: 'rotate(20deg)'}} />
		</div>
	</div>
);

/* live preview 1: agents panel */
const AGENTS = [
	{n: 'hero-section', m: 'opus' as const, p: [0.28, 0.72], cost: 0.31, done: 99},
	{n: 'pricing', m: 'sonnet' as const, p: [0.2, 0.6], cost: 0.12, done: 99},
	{n: 'tests', m: 'haiku' as const, p: [0.55, 1], cost: 0.04, done: 7.3},
];
const AgentsPreview: React.FC<{t: number}> = ({t}) => (
	<>
		<div style={{position: 'absolute', left: 28, right: 28, top: 22, display: 'flex', alignItems: 'center', gap: 14}}>
			<ModIcon kind="progress" s={48} />
			<div style={{fontFamily: SANS, fontSize: 30, fontWeight: 800, color: '#fff'}}>Команда</div>
			<div style={{...tl(19, '#C9C9CF'), background: '#2C2C31', borderRadius: 14, padding: '0 12px', lineHeight: '34px'}}>3 агента</div>
			<div style={{marginLeft: 'auto', fontFamily: MONO, fontSize: 30, fontWeight: 800, color: '#fff'}}>${AGENTS.reduce((s, a) => s + a.cost * k(t, 6.2, 9.4, 0.3, 1, (x) => x), 0).toFixed(2)}</div>
		</div>
		{AGENTS.map((a, i) => {
			const done = t > a.done;
			const pv = done ? 1 : k(t, 6.2, 9.4, a.p[0], a.p[1], (x) => x);
			return (
				<div key={a.n} style={{position: 'absolute', left: 18, right: 18, top: 96 + i * 168, height: 152, borderRadius: 22, background: done ? 'rgba(34,163,85,.13)' : '#232327', border: `2px solid ${done ? 'rgba(34,163,85,.5)' : '#2E2E34'}`, display: 'flex', alignItems: 'center', gap: 20, padding: '0 20px', boxSizing: 'border-box'}}>
					<div style={{position: 'relative', width: 116, height: 116, borderRadius: 22, background: '#2C2C31', flexShrink: 0, overflow: 'visible'}}>
						{done ? <ClawdAct act="trophy" x={58} y={108} u={6} at={a.done} shadow={false} /> : <ClawdAct act="type" x={58} y={104} u={8} at={6.2} shadow={false} />}
					</div>
					<div style={{flex: 1}}>
						<div style={{display: 'flex', alignItems: 'center', gap: 12}}>
							<div style={{fontFamily: MONO, fontSize: 27, fontWeight: 800, color: '#fff'}}>{a.n}</div>
							<div style={{display: 'flex', alignItems: 'center', gap: 6, fontFamily: MONO, fontSize: 19, fontWeight: 800, color: '#111', background: MODEL_C[a.m], borderRadius: 12, padding: '2px 12px 2px 6px'}}>
								<span style={{background: '#fff', borderRadius: 10, padding: 2, display: 'flex'}}><Asterisk size={16} /></span>{a.m}
							</div>
						</div>
						<div style={{display: 'flex', alignItems: 'center', gap: 12, marginTop: 16}}>
							<div style={{width: 360, height: 14, borderRadius: 7, background: '#3A3A40'}}><div style={{width: `${pv * 100}%`, height: '100%', borderRadius: 7, background: done ? C.green : C.coral}} /></div>
							<div style={{...tl(19, '#C9C9CF'), lineHeight: '20px'}}>{Math.round(pv * 100)}%</div>
						</div>
					</div>
					<div style={{display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 12}}>
						<div style={{fontFamily: MONO, fontSize: 26, fontWeight: 800, color: '#E6E6EA'}}>${(a.cost * (done ? 1 : k(t, 6.2, 9.4, 0.3, 1, (x) => x))).toFixed(2)}</div>
						{done ? <div style={{transform: `scale(${pop(t, a.done, 0.4)})`}}><Check s={40} /></div> : <Spinner s={38} />}
					</div>
				</div>
			);
		})}
		<div style={{position: 'absolute', left: 28, right: 28, bottom: 24}}>
			<ProgressStrip p={k(t, 6.2, 9.4, 0.35, 0.7)} done={t > 7.3 ? 3 : 2} total={6} working={t > 7.3 ? 2 : 3} />
		</div>
	</>
);

/* live preview 2: file tree */
const TREE: [string, number, boolean, string | null][] = [
	['src', 0, true, null], ['components', 1, true, null], ['Hero.tsx', 2, false, ORANGE], ['Pricing.tsx', 2, false, null], ['Footer.tsx', 2, false, GREEN],
	['app.tsx', 1, false, PURPLE], ['styles.css', 1, false, null], ['package.json', 0, false, null], ['README.md', 0, false, null],
];
const TreePreview: React.FC<{t: number}> = ({t}) => (
	<>
		<div style={{position: 'absolute', left: 28, top: 22, display: 'flex', alignItems: 'center', gap: 14}}>
			<ModIcon kind="tree" s={48} />
			<div style={{...tl(20, '#77777F'), letterSpacing: 3}}>FILES · ~/landing</div>
		</div>
		{TREE.map(([n, d, dir, col], i) => {
			const sh = col ? 0.45 + 0.4 * Math.abs(Math.sin(t * 7 + i)) : 0;
			return (
				<div key={n} style={{position: 'absolute', left: 24, right: 24, top: 96 + i * 60, height: 54, borderRadius: 10, background: col ? `${col}${Math.round(sh * 0x66).toString(16).padStart(2, '0')}` : 'transparent', boxShadow: col ? `0 0 ${20 * sh}px ${col}55` : undefined, display: 'flex', alignItems: 'center', gap: 12, paddingLeft: 16 + d * 30}}>
					<span style={{...tl(20, '#77777F'), width: 18}}>{dir ? '▾' : ''}</span>
					{dir ? <svg width={28} height={24} viewBox="0 0 16 14"><path d="M1 2.5A1.5 1.5 0 0 1 2.5 1h3.4l1.5 1.6h6.1A1.5 1.5 0 0 1 15 4.1v7.4a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 11.5z" fill="#54AEFF" /></svg> : <FileIcon name={n} s={28} />}
					<span style={{fontFamily: MONO, fontSize: 25, fontWeight: col ? 800 : 500, color: col ? '#fff' : '#AEAEB6'}}>{n}</span>
					{col ? <span style={{marginLeft: 'auto', marginRight: 16, width: 14, height: 14, borderRadius: 7, background: col, boxShadow: `0 0 12px ${col}`}} /> : null}
				</div>
			);
		})}
		<div style={{position: 'absolute', left: 28, bottom: 26, display: 'flex', gap: 12}}>
			{([['чтение', PURPLE], ['запись', ORANGE], ['коммит', GREEN]] as [string, string][]).map(([l, c], i) => (
				<div key={l} style={{display: 'flex', alignItems: 'center', gap: 8, background: '#2A2A2F', borderRadius: 20, padding: '6px 14px', fontFamily: SANS, fontSize: 21, fontWeight: 700, color: '#EDEDF0'}}>
					<span style={{width: 14, height: 14, borderRadius: 7, background: c}} />{l}{i === 2 ? <GitLogo s={22} /> : null}
				</div>
			))}
		</div>
		<ClawdAct act="read" x={800} y={668} u={8} at={7.74} glow={PURPLE} shadow={false} />
	</>
);

/* live preview 3: replay */
const ReplayPreview: React.FC<{t: number}> = ({t}) => {
	const del = k(t, 8.6, 8.85), add = k(t, 8.9, 9.15);
	const lines: ['ctx' | 'del' | 'add', string][] = [['ctx', '12  <section className="hero">'], ['del', '13  <h1>Лучший сервис</h1>'], ['add', '13  <h1>Запуск за 5 минут</h1>'], ['del', '14  <p>Мы делаем всё</p>'], ['add', '14  <p>Без кода и без боли</p>']];
	return (
		<>
			<div style={{position: 'absolute', left: 28, right: 28, top: 22, display: 'flex', alignItems: 'center', gap: 14}}>
				<ModIcon kind="replay" s={48} />
				<div style={{fontFamily: SANS, fontSize: 28, fontWeight: 800, color: '#fff'}}>Replay Theater</div>
				<div style={{marginLeft: 'auto', ...tl(21, '#C9C9CF')}}>step <b style={{color: C.coral}}>2</b> of 5</div>
			</div>
			<div style={{position: 'absolute', left: 28, top: 96, display: 'flex', gap: 10}}>
				{[1, 2, 3, 4, 5].map((n) => <div key={n} style={{width: 54, height: 44, borderRadius: 10, background: n === 2 ? C.coral : '#2C2C31', color: n === 2 ? '#fff' : '#8A8A92', fontFamily: MONO, fontSize: 20, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{n}</div>)}
			</div>
			<div style={{position: 'absolute', left: 28, top: 162, display: 'flex', alignItems: 'center', gap: 12, ...tl(22, '#EDEDF0')}}>
				<FileIcon name="Hero.tsx" s={28} /><b>components/Hero.tsx</b><span style={{color: '#8A8A92'}}>· Edit ·</span><span style={{color: '#7EE8A8'}}>+2</span><span style={{color: '#FF9A9D'}}>−2</span>
			</div>
			<div style={{position: 'absolute', left: 24, right: 24, top: 222, display: 'flex', flexDirection: 'column', gap: 6}}>
				{lines.map(([kind, txt], i) => {
					const h = kind === 'del' ? del : kind === 'add' ? add : 0;
					return (
						<div key={i} style={{position: 'relative', borderRadius: 8, padding: '8px 14px', fontFamily: MONO, fontSize: 23, whiteSpace: 'pre', background: kind === 'del' ? `rgba(229,72,77,${(0.16 + 0.25 * h).toFixed(2)})` : kind === 'add' ? `rgba(34,197,94,${(0.15 + 0.25 * h).toFixed(2)})` : 'transparent', color: kind === 'del' ? '#FF9A9D' : kind === 'add' ? '#7EE8A8' : '#B8B8C0', boxShadow: h > 0.3 ? `0 0 18px ${kind === 'del' ? 'rgba(229,72,77,.45)' : 'rgba(34,197,94,.45)'}` : undefined}}>
							{kind === 'del' ? '− ' : kind === 'add' ? '+ ' : '  '}{txt}
							{kind === 'del' ? <div style={{position: 'absolute', left: 44, top: '50%', height: 3, width: `${del * 78}%`, background: '#FF6B70'}} /> : null}
						</div>
					);
				})}
			</div>
			<div style={{position: 'absolute', left: 28, bottom: 30, display: 'flex', alignItems: 'center', gap: 14, background: '#26262B', border: `2px solid ${C.coral}`, borderRadius: 16, padding: '12px 22px', boxShadow: `0 0 ${24 + 10 * Math.sin(t * 9)}px rgba(217,119,87,.45)`, ...tl(22, '#EDEDF0')}}>
				<span style={{color: C.coral}}>▶</span> Replay: <b>5 edits</b>
			</div>
			<ClawdAct act="inspect" x={790} y={668} u={8} at={8.32} shadow={false} />
		</>
	);
};

export const M3 = () => {
	const t = useT();
	const lid = k(t, 4.7, 5.1, 0, 1, EO);
	const up = k(t, 5.8, 6.25, 0, 1, EIO);
	const cardIn = k(t, 6.12, 6.5, 0, 1, EO);
	const pos = kf(t, [[7.6, 0], [7.86, 1], [8.18, 1], [8.44, 2]]);
	const vel = Math.abs(kf(t + 1 / 30, [[7.6, 0], [7.86, 1], [8.18, 1], [8.44, 2]]) - pos) * 30;
	const mb = Math.min(28, vel * 9);
	const active = t < 6.15 ? -1 : Math.round(pos);
	const CX = 70, CY = 640, CW = 940, CH = 760;
	const crabX = t < 5.85 ? 840 : kf(t, [[5.85, 1200], [6.4, 540]], (x) => x);
	return (
		<Scene id="m3" from={4.4} to={9.4} enter="blur" dIn={0.25} exit="zoom" dOut={0.3} drift={0.012}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={5.66} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Вот@4.56')}, {size: 92, words: ws('три@4.76 расширения@4.98', {0: {c: C.coral}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('которые@5.74 показывают@5.92 тебе@6.48')}]} />
			<Caption y={CAP + 64} out={7.62} lines={[{size: 88, words: ws('работу@6.68 агентов@7.00', {1: {c: C.coral}})}]} />
			<Caption y={CAP + 64} out={8.06} lines={[{size: 88, words: ws('файлы@7.74', {0: {c: '#0E9F6E'}})}]} />
			<Caption y={CAP + 64} lines={[{size: 88, words: ws('и@8.12 внесённые@8.32 правки@8.78', {2: {c: C.red, u: 'brush'}})}]} />
			{/* gift box the mods pop out of */}
			{up < 1 ? (
				<div style={{position: 'absolute', left: 540 - 150, top: 1250 + up * 500, opacity: 1 - up, transform: `scale(${pop(t, 4.45, 0.4)})`}}>
					<GiftBox lid={lid} />
				</div>
			) : null}
			{/* the three mod icons: fly out of the box, then become tabs */}
			{MODS.map((m, i) => {
				const f = k(t, 4.76 + i * 0.14, 5.22 + i * 0.14, 0, 1, EO);
				if (f <= 0) return null;
				const x = mix(540, ROW_X[i], f), y0 = mix(1290, 830, f) - Math.sin(Math.PI * f) * 280;
				const y = mix(y0, 495, up);
				const sc = mix(0.3, 1, f) * mix(1, 100 / 190, up) * (active === i ? 1.14 : 1);
				const dim = active >= 0 && active !== i ? 0.5 : 1;
				const nameOp = k(t, 5.1 + i * 0.14, 5.35 + i * 0.14);
				return (
					<React.Fragment key={m.n}>
						<div style={{position: 'absolute', left: x - 95, top: y - 95, transform: `scale(${sc}) rotate(${(1 - f) * 200 + (active === i ? Math.sin(t * 8) * 4 : 0)}deg)`, opacity: dim}}>
							<ModIcon kind={m.kind} s={190} />
						</div>
						<div style={{position: 'absolute', left: x - 170, width: 340, top: y + mix(118, 62, up), textAlign: 'center', fontFamily: MONO, fontWeight: 800, fontSize: mix(30, 22, up), color: active === i ? C.ink : '#55555C', opacity: nameOp * dim}}>{m.n}</div>
						{active === i ? <div style={{position: 'absolute', left: x - 50, top: y + 96, width: 100, height: 6, borderRadius: 3, background: C.coral}} /> : null}
					</React.Fragment>
				);
			})}
			<Sparkle x={ROW_X[0] - 80} y={760} at={5.22} />
			<Sparkle x={ROW_X[1] + 90} y={740} at={5.36} color={C.coral} />
			<Sparkle x={ROW_X[2] + 80} y={770} at={5.5} />
			{/* live preview carousel */}
			{cardIn > 0 ? (
				<>
					<svg width={0} height={0} style={{position: 'absolute'}}><defs><filter id="carmb" x="-10%" y="-5%" width="120%" height="110%"><feGaussianBlur stdDeviation={`${mb.toFixed(1)} 0`} /></filter></defs></svg>
					<div style={{position: 'absolute', inset: 0, opacity: cardIn, transform: `translateY(${(1 - cardIn) * 90}px)`, filter: mb > 0.6 ? 'url(#carmb)' : undefined}}>
						{[0, 1, 2].map((i) => {
							const dx = (i - pos) * 1010;
							if (Math.abs(dx) > 1100) return null;
							return (
								<Win key={i} x={CX + dx} y={CY} w={CW} h={CH} dark title={['Savvy Progress — команда', 'File Tree — ~/landing', 'Replay Theater — /replay'][i]} glow={Math.round(pos) === i ? 'rgba(217,119,87,.18)' : undefined}>
									{i === 0 ? <AgentsPreview t={t} /> : i === 1 ? <TreePreview t={t} /> : <ReplayPreview t={t} />}
								</Win>
							);
						})}
					</div>
					<div style={{position: 'absolute', left: 0, right: 0, top: CY + CH + 26, display: 'flex', justifyContent: 'center', gap: 14, opacity: cardIn}}>
						{[0, 1, 2].map((i) => <div key={i} style={{width: Math.round(pos) === i ? 44 : 14, height: 14, borderRadius: 7, background: Math.round(pos) === i ? C.coral : '#D5D5DB'}} />)}
					</div>
				</>
			) : null}
			{/* crab: jumps out of excitement at the unboxing, then presents the previews */}
			{t < 5.85 ? (
				<ClawdAct act="jump" x={840} y={1500} u={16} at={4.42} />
			) : (
				<CrabRig x={crabX} y={1690} u={13} walk={t < 6.4} flip eyes={t < 6.4 ? 'left' : 'up'} arms={t < 6.4 ? ['mid', 'mid'] : ['up', 'mid']} hop={Math.max(0, wob(t, 7.74, 22, 14, 7)) + Math.max(0, wob(t, 8.32, 22, 14, 7))} />
			)}
		</Scene>
	);
};
