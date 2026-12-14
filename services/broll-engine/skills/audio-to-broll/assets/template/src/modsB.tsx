import React from 'react';
import {Img, staticFile} from 'remotion';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, wob,
	CrabRig, Crab, Win, Sparkle, Check, Cursor, Odo,
} from './ui';
import {Crate} from './parts';
import {Sticker, NumBadge, GhPill, Typed, TermHead, tl, Dot, ProgressStrip, Agent, MODEL_C, Spinner, Eye, ModTitleBadge} from './widgets';
import {ClawdAct} from './acts';
import {ModIcon, GitLogo, FileIcon, FigmaLogo, ReactLogo, TSBadge} from './logos';
import {Asterisk} from './ui';
import {CAP} from './modsA';

/* ================= M6 · cartoon: Claude splits the task 14.10–17.10 ================= */
const PARTS = [
	{n: 'hero', color: '#8B5CF6', x: 180},
	{n: 'pricing', color: '#3B82F6', x: 420},
	{n: 'footer', color: '#10B981', x: 660},
	{n: 'tests', color: '#F59E0B', x: 900},
];
export const M6 = () => {
	const t = useT();
	const big = pop(t, 15.08, 0.45);
	const shake = t > 15.84 && t < 16.02 ? Math.sin(t * 90) * 8 : 0;
	const split = k(t, 16.02, 16.5, 0, 1, EIO);
	return (
		<Scene id="m6" from={14.1} to={17.1} enter="whipLeft" dIn={0.3} exit="blur" dOut={0.28} drift={0.02}>
			<DotGrid cy={1050} />
			<Caption y={CAP} lines={[
				{size: 46, weight: 500, color: C.lead, words: ws('Когда@14.24 Claude@14.44 делит@14.78', {1: {c: C.coral, b: 800}})},
				{size: 84, words: ws('большую@15.08 задачу@15.44')},
				{size: 70, words: ws('между@15.84 помощниками@16.04', {1: {c: C.coral, u: 'brush'}})},
			]} />
			<ClawdAct act="king" x={540} y={925} u={26} at={14.44} point={15.84} />
			{big > 0 && split < 1 ? (
				<div style={{position: 'absolute', left: 540 - 190 + shake, top: 960, transform: `scale(${Math.min(1.05, big) * (1 - 0.3 * split)})`, opacity: 1 - split}}>
					<Crate w={380} color={C.coral} g="letter" name="лендинг" />
				</div>
			) : null}
			{PARTS.map((p, i) => {
				const f = k(t, 16.02 + i * 0.05, 16.5 + i * 0.05, 0, 1, EIO);
				if (f <= 0) return null;
				const land = t > 16.5 + i * 0.05 ? wob(t, 16.5 + i * 0.05, 8, 20, 9) : 0;
				const x = mix(540, p.x, f), y = mix(1120, 1468, f) - Math.sin(Math.PI * f) * 260 + land;
				return (
					<div key={p.n} style={{position: 'absolute', left: x - 75, top: y - 66, transform: `rotate(${(1 - f) * (i - 1.5) * 40}deg)`}}>
						<Crate w={150} color={p.color} g="letter" name={p.n} />
					</div>
				);
			})}
			{PARTS.map((p, i) => {
				const inX = kf(t, [[15.5, p.x < 540 ? -100 : 1180], [16.0, p.x]], (x) => x);
				const caught = t > 16.5 + i * 0.05;
				return <CrabRig key={'h' + i} x={inX} y={1640} u={10} s={pop(t, 15.5, 0.3)} walk={t < 16.0} flip={p.x > 540 && t < 16.0} eyes={caught ? 'happy' : 'up'} arms={['up', 'up']} sq={wob(t, 16.5 + i * 0.05, 0.16)} />;
			})}
		</Scene>
	);
};

/* ================= M7 · live agents panel 16.85–24.90 ================= */
const AGENTS: (Agent & {acc?: 'beret' | 'glasses'})[] = [
	{name: 'hero-section', model: 'opus', step: 'пишет Hero.tsx…', cost: 0.42, p: [0.22, 0.8], done: 99},
	{name: 'pricing', model: 'sonnet', step: 'верстает тарифы…', cost: 0.18, p: [0.3, 0.68], done: 99},
	{name: 'footer', model: 'haiku', step: 'футер готов', cost: 0.04, p: [0.5, 1], done: 23.92},
	{name: 'tests', model: 'sonnet', step: 'тесты пройдены', cost: 0.11, p: [0.4, 1], done: 24.12},
];
export const M7 = () => {
	const t = useT();
	const open = k(t, 17.05, 17.5, 0, 1, EO);
	const PX = 60, PW = 960, bottom = 1560;
	const PH = mix(110, 1040, open);
	const hlModel = k(t, 19.68, 19.85) * (1 - k(t, 20.15, 20.3));
	const hlProg = k(t, 20.2, 20.35) * (1 - k(t, 20.9, 21.05));
	const hlCost = k(t, 20.98, 21.15) * (1 - k(t, 21.85, 22.0));
	const hlWork = k(t, 23.1, 23.25) * (1 - k(t, 23.7, 23.85));
	const total = AGENTS.reduce((s, a) => s + a.cost * k(t, 17.5, 24.5, 0.2, 1), 0);
	return (
		<Scene id="m7" from={16.85} to={24.9} enter="blur" dIn={0.25} exit="zoom" dOut={0.3} drift={0.012}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={18.9} lines={[{size: 46, weight: 500, color: C.lead, words: ws('открываешь@16.98')}, {size: 76, words: ws('живую@17.42 панель@17.76 всей@18.08 команды@18.34', {1: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={21.95} lines={[{size: 46, weight: 500, color: C.lead, words: ws('У@18.96 каждого@19.06 своя@19.38')}]} />
			<Caption y={CAP + 64} out={20.1} lines={[{size: 88, words: ws('модель@19.68', {0: {c: '#8B5CF6'}})}]} />
			<Caption y={CAP + 64} out={20.7} lines={[{size: 88, words: ws('ход@20.20 работы@20.38')}]} />
			<Caption y={CAP + 64} out={21.95} lines={[{size: 88, words: ws('и@20.78 оценка@20.98 расходов@21.38', {2: {c: C.coral}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Сразу@22.08 видно,@22.40 кто@22.80 ещё@22.88 работает,@23.10', {4: {c: C.coral, b: 800}})}, {size: 84, words: ws('а@23.68 кто@23.78 уже@23.92 закончил@24.12', {3: {c: C.green, u: 'brush'}})}]} />
			{/* panel grows up out of the progress strip */}
			<div style={{position: 'absolute', left: PX, top: bottom - PH, width: PW, height: PH, borderRadius: 28, background: '#1C1C1F', border: '1.5px solid #34343A', boxShadow: '0 44px 90px rgba(10,10,20,.3)', overflow: 'hidden'}}>
				<div style={{position: 'absolute', left: 30, right: 30, top: 22, display: 'flex', alignItems: 'center', gap: 14, opacity: open}}>
					<ModIcon kind="progress" s={48} />
					<div style={{fontFamily: SANS, fontSize: 32, fontWeight: 800, color: '#fff'}}>Команда</div>
					<div style={{...tl(19, '#C9C9CF'), background: '#2C2C31', borderRadius: 14, padding: '0 12px', lineHeight: '34px'}}>4 агента</div>
					<div style={{...tl(19, C.coral), background: 'rgba(217,119,87,.15)', borderRadius: 14, padding: '0 12px', lineHeight: '34px'}}>{t < 23.92 ? 2 : t < 24.12 ? 3 : 2} в работе</div>
					<div style={{marginLeft: 'auto', fontFamily: MONO, fontSize: 30, fontWeight: 800, color: hlCost > 0.3 ? C.coral : '#fff'}}>${total.toFixed(2)}</div>
				</div>
				{AGENTS.map((a, i) => {
					const rowTop = 100 + i * 205;
					const ap = k(t, 17.3 + i * 0.08, 17.6 + i * 0.08);
					const done = t > a.done;
					const pv = done ? 1 : k(t, 17.5, 24.8, a.p[0], a.p[1], (x) => x);
					const dP = pop(t, a.done, 0.4);
					const working = !done;
					const cost = a.cost * k(t, 17.5, done ? a.done : 24.6, 0.2, 1, (x) => x);
					return (
						<div key={a.name} style={{position: 'absolute', left: 20, right: 20, top: rowTop, height: 190, borderRadius: 22, background: done ? 'rgba(34,163,85,.12)' : working && hlWork > 0 ? `rgba(217,119,87,${(0.12 * hlWork).toFixed(2)})` : '#232327', border: `2px solid ${done ? 'rgba(34,163,85,.5)' : working && hlWork > 0 ? `rgba(217,119,87,${(0.7 * hlWork).toFixed(2)})` : '#2E2E34'}`, opacity: ap, transform: `translateY(${(1 - ap) * 30}px)`, display: 'flex', alignItems: 'center', gap: 22, padding: '0 24px', boxSizing: 'border-box'}}>
							<div style={{width: 120, height: 120, borderRadius: 24, background: '#2C2C31', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0}}>
								<div style={{transform: `translateY(${working ? -Math.abs(Math.sin(t * 9 + i)) * 6 : 0}px)`}}>
									<Crab u={8} eyes={done ? 'happy' : 'squint'} arms={done ? ['up', 'up'] : [Math.sin(t * 24 + i) > 0 ? 'up' : 'mid', Math.sin(t * 24 + i) > 0 ? 'mid' : 'up']} shadow={false} />
								</div>
							</div>
							<div style={{flex: 1, minWidth: 0}}>
								<div style={{display: 'flex', alignItems: 'center', gap: 14}}>
									<div style={{fontFamily: MONO, fontSize: 28, fontWeight: 800, color: '#fff'}}>{a.name}</div>
									<div style={{display: 'flex', alignItems: 'center', gap: 6, fontFamily: MONO, fontSize: 20, fontWeight: 800, color: '#111', background: MODEL_C[a.model], borderRadius: 12, padding: '2px 12px 2px 6px', transform: `scale(${1 + 0.18 * hlModel})`, boxShadow: hlModel > 0 ? `0 0 ${24 * hlModel}px ${MODEL_C[a.model]}` : undefined}}>
										<span style={{background: '#fff', borderRadius: 10, padding: 2, display: 'flex'}}><Asterisk size={18} /></span>{a.model}
									</div>
								</div>
								<div style={{fontFamily: SANS, fontSize: 22, color: done ? '#7EE2A8' : '#9A9AA2', marginTop: 8}}>{done ? a.step : a.step}</div>
								<div style={{display: 'flex', alignItems: 'center', gap: 14, marginTop: 12}}>
									<div style={{width: 330, height: 14, borderRadius: 7, background: '#3A3A40', boxShadow: hlProg > 0 ? `0 0 ${20 * hlProg}px rgba(217,119,87,.8)` : undefined}}>
										<div style={{width: `${pv * 100}%`, height: '100%', borderRadius: 7, background: done ? C.green : C.coral}} />
									</div>
									<div style={{...tl(20, '#C9C9CF'), lineHeight: '20px'}}>{Math.round(pv * 100)}%</div>
								</div>
							</div>
							<div style={{display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 14, flexShrink: 0}}>
								<div style={{fontFamily: MONO, fontSize: 28, fontWeight: 800, color: hlCost > 0.3 ? C.coral : '#E6E6EA', transform: `scale(${1 + 0.15 * hlCost})`}}>${cost.toFixed(2)}</div>
								{done ? <div style={{transform: `scale(${dP})`}}><Check s={44} /></div> : <Spinner s={40} />}
							</div>
						</div>
					);
				})}
				<div style={{position: 'absolute', left: 30, right: 30, bottom: 22}}>
					<ProgressStrip p={k(t, 16.85, 24.8, 0.5, 0.82)} done={t < 23.92 ? 3 : t < 24.12 ? 4 : 5} total={6} working={t < 23.92 ? 4 : t < 24.12 ? 3 : 2} glow={1 - k(t, 17.0, 17.4)} />
				</div>
			</div>
			<Cursor x={kf(t, [[16.85, 900], [16.96, 520]])} y={kf(t, [[16.85, 1700], [16.96, bottom - 50]])} clicks={[16.98]} op={1 - k(t, 17.2, 17.35)} />
			<ClawdAct act="trophy" x={850} y={1760} u={15} at={24.12} />
		</Scene>
	);
};

/* ================= M8 · customise the crabs 24.70–30.40 ================= */
const SWATCH = [C.coral, '#8B5CF6', '#3B82F6', '#10B981', '#F59E0B', '#EC4899'];
const COSTUMES = ['astronaut', 'pirate', 'cowboy', 'wizard', 'ninja', 'superhero'];
const COLOR_AT = [25.62, 25.84, 26.06];
const COST_AT = [26.32, 26.45, 26.58, 26.71, 26.84, 26.97];
export const M8 = () => {
	const t = useT();
	const ed = 1 - k(t, 27.05, 27.4, 0, 1, EIO);
	const colorIdx = t < COLOR_AT[0] ? 0 : t < COLOR_AT[1] ? 1 : t < COLOR_AT[2] ? 2 : 3;
	const costIdx = COST_AT.reduce((s, a, i) => (t >= a ? i : s), -1);
	const EX = 90, EY = 520, EW = 900, EH = 860;
	const cur = (() => {
		const pts: [number, number, number][] = [
			[25.3, 1000, 1700],
			...COLOR_AT.map((a, i) => [a - 0.02, EX + 580 + (i + 1) * 70, EY + 250] as [number, number, number]),
			...COST_AT.map((a, i) => [a - 0.02, EX + 560 + (i % 3) * 100, EY + 470 + Math.floor(i / 3) * 110] as [number, number, number]),
		];
		return {x: kf(t, pts.map((p) => [p[0], p[1]] as [number, number])), y: kf(t, pts.map((p) => [p[0], p[2]] as [number, number]))};
	})();
	const slot = (at: number) => pop(t, at, 0.4);
	return (
		<Scene id="m8" from={24.7} to={30.4} enter="zoom" dIn={0.3} exit="whipUp" dOut={0.3} drift={0.015}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={27.05} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Даже@24.84 пиксельных@25.10 крабиков@25.60')}, {size: 78, words: ws('можно@26.00 переделать@26.30 под@26.76 себя@26.90', {1: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Например,@27.14 сделать@27.82')}, {size: 74, words: ws('одного@28.08 дизайнером,@28.36', {1: {c: C.pink}})}, {size: 74, words: ws('а@29.08 другого@29.14 разработчиком@29.46', {2: {c: C.blue}})}]} />
			{ed > 0.01 ? (
				<div style={{position: 'absolute', left: EX, top: EY, width: EW, height: EH, background: '#fff', borderRadius: 34, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15)', opacity: ed, transform: `scale(${mix(0.9, 1, ed)})`, filter: ed < 0.99 ? `blur(${((1 - ed) * 10).toFixed(1)}px)` : undefined}}>
					<div style={{position: 'absolute', left: 36, top: 30, fontFamily: SANS, fontSize: 32, fontWeight: 800, color: C.ink}}>Аватар агента</div>
					<div style={{position: 'absolute', left: 36, top: 76, fontFamily: MONO, fontSize: 22, color: C.grey}}>hero-section · opus</div>
					<div style={{position: 'absolute', left: 30, top: 140, width: 470, height: 680, borderRadius: 28, background: 'radial-gradient(circle at 50% 55%, #FDEDE6 0%, #F6F6F8 70%)', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
						{costIdx < 0 ? (
							<div style={{transform: `scale(${1 + wob(t, COLOR_AT[Math.max(0, colorIdx - 1)], 0.1)})`}}>
								<Crab u={30} color={SWATCH[colorIdx]} eyes={colorIdx > 0 ? 'happy' : 'open'} arms={colorIdx > 0 ? ['up', 'up'] : ['mid', 'mid']} />
							</div>
						) : (
							<div style={{transform: `scale(${pop(t, COST_AT[costIdx], 0.18, 2.4)})`}}>
								<Img src={staticFile(`crabs/${COSTUMES[costIdx]}.png`)} style={{height: 380, display: 'block', filter: 'drop-shadow(0 14px 18px rgba(40,25,20,.25))'}} />
							</div>
						)}
					</div>
					<div style={{position: 'absolute', left: 540, top: 170, fontFamily: SANS, fontSize: 26, fontWeight: 700, color: '#55555C'}}>Цвет</div>
					<div style={{position: 'absolute', left: 540, top: 220, display: 'flex', gap: 14, flexWrap: 'wrap', width: 330}}>
						{SWATCH.map((c, i) => (
							<div key={c} style={{width: 56, height: 56, borderRadius: 28, background: c, boxShadow: i === colorIdx && costIdx < 0 ? `0 0 0 5px #fff, 0 0 0 9px ${c}` : 'none'}} />
						))}
					</div>
					<div style={{position: 'absolute', left: 540, top: 390, fontFamily: SANS, fontSize: 26, fontWeight: 700, color: '#55555C'}}>Костюм</div>
					<div style={{position: 'absolute', left: 530, top: 430, display: 'grid', gridTemplateColumns: 'repeat(3, 96px)', gap: 12}}>
						{COSTUMES.map((c, i) => (
							<div key={c} style={{width: 96, height: 96, borderRadius: 20, background: '#F4F4F7', border: i === costIdx ? `4px solid ${C.coral}` : '4px solid transparent', display: 'flex', alignItems: 'center', justifyContent: 'center', boxSizing: 'border-box'}}>
								<Img src={staticFile(`crabs/${c}.png`)} style={{height: 70}} />
							</div>
						))}
					</div>
				</div>
			) : null}
			<Cursor x={cur.x} y={cur.y} clicks={[...COLOR_AT, ...COST_AT]} op={k(t, 25.3, 25.45) * (1 - k(t, 27.0, 27.15))} />
			{/* two role cards */}
			{[0, 1].map((i) => {
				const p = slot(27.82 + i * 0.1);
				if (p <= 0) return null;
				const filled = t > (i === 0 ? 28.36 : 29.46);
				const fp = pop(t, i === 0 ? 28.36 : 29.46, 0.45, 1.8);
				const col = i === 0 ? C.pink : C.blue;
				return (
					<div key={i} style={{position: 'absolute', left: 70 + i * 480, top: 560, width: 460, height: 860, borderRadius: 34, background: filled ? '#fff' : '#FAFAFB', border: filled ? `3px solid ${col}` : '3px dashed #D5D5DB', boxShadow: filled ? `0 30px 70px rgba(10,10,20,.12), 0 0 50px ${col}33` : 'none', transform: `scale(${Math.min(1.03, p)})`, opacity: c01(p * 2), display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 34}}>
						{filled ? (
							<>
								<div style={{position: 'relative', width: 460, height: 440}}>
									{i === 0 ? <ClawdAct act="paint" x={170} y={410} u={19} at={28.36} dur={1.5} /> : <ClawdAct act="type" x={230} y={410} u={31} at={29.46} />}
								</div>
								<div style={{background: col, color: '#fff', borderRadius: 24, padding: '10px 28px', fontFamily: SANS, fontSize: 36, fontWeight: 800, transform: `scale(${fp})`}}>{i === 0 ? 'дизайнер' : 'разработчик'}</div>
								<div style={{display: 'flex', alignItems: 'center', gap: 14, transform: `scale(${fp})`, fontFamily: SANS, fontSize: 24, fontWeight: 700, color: '#55555C'}}>
									{i === 0 ? (<><FigmaLogo s={46} /><span>Figma · макеты</span></>) : (<><ReactLogo s={46} /><TSBadge s={40} /><span>React · TS</span></>)}
								</div>
								<div style={{fontFamily: MONO, fontSize: 20, color: C.grey}}>{i === 0 ? 'hero-section · opus' : 'pricing · sonnet'}</div>
							</>
						) : (
							<div style={{fontFamily: SANS, fontSize: 120, fontWeight: 900, color: '#D5D5DB'}}>?</div>
						)}
					</div>
				);
			})}
			<Sparkle x={300} y={620} at={28.4} />
			<Sparkle x={790} y={620} at={29.5} color={C.blue} />
		</Scene>
	);
};

/* ================= M9 · File Tree 30.15–40.75 ================= */
const PURPLE = '#A78BFA', ORANGE = '#F59E0B', GREEN = '#22C55E';
type Row = {n: string; depth: number; dir?: boolean; key: string; hidden?: boolean};
const TREE: Row[] = [
	{n: 'src', depth: 0, dir: true, key: 'src'},
	{n: 'components', depth: 1, dir: true, key: 'comp'},
	{n: 'Hero.tsx', depth: 2, key: 'hero', hidden: true},
	{n: 'Pricing.tsx', depth: 2, key: 'pricing', hidden: true},
	{n: 'Footer.tsx', depth: 2, key: 'footer', hidden: true},
	{n: 'app.tsx', depth: 1, key: 'app'},
	{n: 'styles.css', depth: 1, key: 'styles'},
	{n: 'public', depth: 0, dir: true, key: 'public'},
	{n: 'package.json', depth: 0, key: 'pkg'},
	{n: 'README.md', depth: 0, key: 'readme'},
];
export const M9 = () => {
	const t = useT();
	const titleOut = k(t, 31.3, 31.6, 0, 1, EIO);
	const winIn = k(t, 31.4, 31.8, 0, 1, EO);
	const expand = k(t, 35.74, 36.05, 0, 1, EO);
	const shim = (a: number, b: number) => (t > a && t < b ? 0.55 + 0.45 * Math.sin((t - a) * 18) : 0) * k(t, a, a + 0.15) * (1 - k(t, b - 0.15, b));
	const glance = t > 38.5;
	const color = (key: string): [string, number] | null => {
		if (glance) {
			const g = 0.6 + 0.4 * Math.sin(t * 9 + key.length);
			if (key === 'app') return [PURPLE, g];
			if (key === 'hero') return [ORANGE, g];
			if (key === 'footer') return [GREEN, g];
			return null;
		}
		if (key === 'app') {
			if (t > 37.5) return [GREEN, shim(37.5, 38.45) || 0.35];
			if (t > 33.94) return [PURPLE, shim(33.94, 35.6) || 0.3];
		}
		if (key === 'hero') {
			if (t > 37.5) return [GREEN, shim(37.5, 38.45) || 0.35];
			if (t > 36.0) return [ORANGE, shim(36.0, 37.3) || 0.3];
		}
		return null;
	};
	const chat: [number, React.ReactNode][] = [
		[31.8, <div key="u" style={{...tl(21, '#EDEDF0'), background: '#2D2D33', borderRadius: 10, padding: '4px 12px', display: 'inline-block'}}>{'> обнови hero и цены'}</div>],
		[33.4, <div key="r" style={tl(21)}><Dot c={PURPLE} /><b style={{color: '#fff'}}>Read</b>(src/app.tsx)</div>],
		[35.74, <div key="w" style={tl(21)}><Dot c={ORANGE} /><b style={{color: '#fff'}}>Update</b>(Hero.tsx)</div>],
		[36.3, <div key="w2" style={tl(21, '#9A9AA2')}>{'  ⎿ +12 −4'}</div>],
		[37.24, <div key="c" style={{...tl(21), display: 'flex', alignItems: 'center'}}><Dot c={GREEN} /><b style={{color: '#fff'}}>Bash</b>(git commit)<span style={{marginLeft: 10}}><GitLogo s={28} /></span></div>],
	];
	let rowY = 0;
	const zoom = glance ? k(t, 38.5, 39.0, 1, 0.92, EIO) : 1;
	return (
		<Scene id="m9" from={30.15} to={40.75} enter="whipUp" dIn={0.32} exit="blur" dOut={0.28} drift={0.01}>
			<DotGrid cy={1000} />
			{/* title */}
			{titleOut < 1 ? (
				<div style={{position: 'absolute', inset: 0, opacity: 1 - titleOut, transform: `translateY(${-titleOut * 80}px)`, filter: titleOut > 0 ? `blur(${(titleOut * 10).toFixed(1)}px)` : undefined}}>
					<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Второй@30.28')}]} />
					<div style={{position: 'absolute', left: 0, right: 0, top: 410, display: 'flex', justifyContent: 'center'}}><ModTitleBadge n={2} kind="tree" p={pop(t, 30.3, 0.4, 2)} p2={pop(t, 30.7, 0.45, 2)} /></div>
					<Typed text="File Tree" a={30.78} b={31.26} size={120} top={660} />
					<div style={{position: 'absolute', left: 0, right: 0, top: 870, display: 'flex', justifyContent: 'center', transform: `scale(${pop(t, 30.95, 0.4)})`}}>
						<GhPill repo="data-goblin/claude-code-filetree" stars="335" />
					</div>
				</div>
			) : null}
			<Caption y={CAP} out={32.98} lines={[{size: 84, words: ws('дерево@31.46 файлов@31.84')}, {size: 84, words: ws('рядом@32.18 с@32.44 чатом@32.64', {2: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={35.55} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Пока@33.00 Claude@33.20 читает@33.52 файл,@33.94 тот@34.36 мерцает@34.48', {1: {c: C.coral, b: 800}})}, {size: 96, words: ws('фиолетовым@34.90', {0: {c: '#8B5CF6'}})}]} />
			<Caption y={CAP} out={36.95} lines={[{size: 46, weight: 500, color: C.lead, words: ws('при@35.62 записи@35.74')}, {size: 96, words: ws('оранжевым@36.32', {0: {c: '#EA8A0C'}})}]} />
			<Caption y={CAP} out={38.4} lines={[{size: 46, weight: 500, color: C.lead, words: ws('а@37.02 при@37.12 коммите@37.24')}, {size: 96, words: ws('зелёным@37.78', {0: {c: C.green}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Одним@38.48 взглядом@38.78 понимаешь,@39.20')}, {size: 80, words: ws('над@39.74 чем@39.88 он@40.02 работает@40.16', {3: {c: C.coral, u: 'brush'}})}]} />
			{winIn > 0 ? (
				<div style={{position: 'absolute', inset: 0, opacity: winIn, transform: `translateY(${(1 - winIn) * 120}px) scale(${zoom})`, transformOrigin: '540px 900px'}}>
					<Win x={40} y={480} w={1000} h={960} dark title="Claude Code — ~/landing">
						<div style={{position: 'absolute', left: 0, top: 0, width: 560, bottom: 0}}>
							<TermHead />
							<div style={{position: 'absolute', left: 30, right: 20, top: 140}}>
								{chat.map(([at, el]) => (t > at ? <div key={at} style={{opacity: k(t, at, at + 0.2), transform: `translateY(${(1 - k(t, at, at + 0.2)) * 10}px)`}}>{el}</div> : null))}
							</div>
						</div>
						<div style={{position: 'absolute', right: 0, top: 0, bottom: 0, width: 440, background: '#1F1F23', borderLeft: `2px solid ${t > 32.18 && t < 33.0 ? C.coral : '#34343A'}`, boxShadow: t > 32.18 && t < 33.0 ? `inset 0 0 40px rgba(217,119,87,.25)` : undefined, padding: '22px 18px', boxSizing: 'border-box'}}>
							<div style={{...tl(18, '#77777F'), letterSpacing: 3, lineHeight: '24px'}}>FILES · ~/landing</div>
							<div style={{position: 'relative', marginTop: 16}}>
								{TREE.map((r) => {
									const h = r.hidden ? 58 * expand : 58;
									const y = rowY;
									rowY += h;
									if (h < 1) return null;
									const c = color(r.key);
									const isOpen = r.key === 'comp' ? expand > 0.5 : r.dir;
									return (
										<div key={r.key} style={{position: 'absolute', left: 0, right: 0, top: y, height: 54, borderRadius: 10, background: c ? `${c[0]}${Math.round(c[1] * 0x55).toString(16).padStart(2, '0')}` : 'transparent', boxShadow: c && c[1] > 0.6 ? `0 0 24px ${c[0]}66` : undefined, display: 'flex', alignItems: 'center', paddingLeft: 12 + r.depth * 26, opacity: r.hidden ? expand : 1, gap: 10}}>
											<span style={{fontFamily: MONO, fontSize: 20, color: '#77777F', width: 18}}>{r.dir ? (isOpen ? '▾' : '▸') : ''}</span>
											{r.dir ? <svg width={26} height={22} viewBox="0 0 16 14"><path d="M1 2.5A1.5 1.5 0 0 1 2.5 1h3.4l1.5 1.6h6.1A1.5 1.5 0 0 1 15 4.1v7.4a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 11.5z" fill="#54AEFF" /></svg> : <FileIcon name={r.n} s={26} />}
											<span style={{fontFamily: MONO, fontSize: 23, fontWeight: c ? 800 : 500, color: c ? '#fff' : r.dir ? '#C9C9CF' : '#AEAEB6'}}>{r.n}</span>
											{c ? <span style={{marginLeft: 'auto', marginRight: 14, width: 14, height: 14, borderRadius: 7, background: c[0], boxShadow: `0 0 12px ${c[0]}`}} /> : null}
										</div>
									);
								})}
							</div>
						</div>
					</Win>
				</div>
			) : null}
			{/* legend + cartoon crab reacting to each action */}
			{[
				{at: 34.9, label: 'чтение', c: PURPLE},
				{at: 36.32, label: 'запись', c: ORANGE},
				{at: 37.78, label: 'коммит', c: GREEN},
			].map((l, i) => {
				const p = pop(t, l.at, 0.35);
				if (p <= 0 || glance) return null;
				return (
					<div key={l.label} style={{position: 'absolute', left: 640, top: 1490 + i * 76, transform: `scale(${p})`, transformOrigin: '0 50%', display: 'flex', alignItems: 'center', gap: 14, background: '#fff', border: '1.5px solid #ECECF0', borderRadius: 30, padding: '10px 24px', boxShadow: '0 10px 24px rgba(10,10,20,.08)', fontFamily: SANS, fontSize: 28, fontWeight: 700, color: C.ink}}>
						<span style={{width: 22, height: 22, borderRadius: 11, background: l.c, boxShadow: `0 0 14px ${l.c}`}} />{l.label}{i === 2 ? <GitLogo s={30} /> : null}
					</div>
				);
			})}
			<ClawdAct act="read" x={250} y={1720} u={19} at={33.52} out={35.6} glow={PURPLE} />
			<ClawdAct act="type" x={250} y={1720} u={19} at={35.74} out={37.1} glow={ORANGE} />
			<ClawdAct act="stamp" x={170} y={1720} u={17} at={37.24} out={38.4} glow={GREEN} />
			{glance ? (
				<div style={{position: 'absolute', left: 540 - 170, top: 1480, transform: `scale(${pop(t, 38.6, 0.4)})`}}>
					<Eye s={340} lookX={Math.sin((t - 38.6) * 3.2)} lookY={Math.cos((t - 38.6) * 2.4) * 0.5} blink={t > 39.35 && t < 39.5 ? 1 : 0} />
				</div>
			) : null}
		</Scene>
	);
};
