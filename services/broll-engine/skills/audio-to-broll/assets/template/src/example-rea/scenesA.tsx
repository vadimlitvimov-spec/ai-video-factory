import React from 'react';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, Win, Check, SearchIcon, wob} from '../ui';
import {ClawdAct} from '../acts';
import {Burst, Dust, Flash, HandCircle, arc, shake, typed} from '../motion';
import {AppShell, Thumb} from '../screens';
import {Backdrop, Floor} from '../backdrops';
import {Cobweb, Tumble} from '../props';

/* ================= A · разобраться в функции чужого приложения и воссоздать у себя 4.05–11.35
 * cause → effect: crab finds the feature, knocks it out of the foreign app, carries it,
 * drops it into your app, then shoves the empty project out of the frame. */
const FILES = ['Отчёт.pdf', 'Макет.fig', 'Фото.png', 'Бюджет.xlsx', 'Договор.pdf', 'Видео.mp4'];

const Pill: React.FC<{w: number; text?: string; glow?: number; caret?: boolean}> = ({w, text = 'Умный поиск', glow = 0, caret}) => (
	<div style={{width: w, height: 72, borderRadius: 36, background: '#fff', border: `3px solid ${glow > 0 ? C.coral : '#7C6CF2'}`, boxShadow: glow > 0 ? `0 0 ${34 * glow}px rgba(217,119,87,.7)` : '0 10px 22px rgba(90,80,200,.2)', display: 'flex', alignItems: 'center', gap: 14, padding: '0 22px', boxSizing: 'border-box', fontFamily: SANS, fontSize: 28, fontWeight: 700, color: C.ink}}>
		<SearchIcon s={30} color="#7C6CF2" />
		{text}
		{caret ? <span style={{display: 'inline-block', width: 3, height: 30, background: C.coral}} /> : null}
		<span style={{marginLeft: 'auto', fontFamily: MONO, fontSize: 20, color: '#8A8A92', background: '#F1F1F4', borderRadius: 8, padding: '2px 10px'}}>⌘K</span>
	</div>
);
const Grid: React.FC<{n: number; seed: number; at?: number; gridTop?: number}> = ({n, seed, at, gridTop = 104}) => {
	const t = useT();
	return (
		<div style={{position: 'absolute', left: 20, top: gridTop, right: 20, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14}}>
			{FILES.slice(0, n).map((f, i) => {
				const a = at === undefined ? 1 : k(t, at + i * 0.06, at + i * 0.06 + 0.25);
				return (
					<div key={f} style={{opacity: a, transform: `translateY(${(1 - a) * 18}px)`}}>
						<Thumb w={208} h={118} seed={seed + i} kind={i % 3 === 1 ? 'ui' : i % 3 === 2 ? 'chart' : 'photo'} />
						<div style={{fontFamily: SANS, fontSize: 21, fontWeight: 600, color: '#3a3a40', marginTop: 6}}>{f}</div>
					</div>
				);
			})}
		</div>
	);
};

export const SceneA = () => {
	const t = useT();
	const hits = [6.74, 7.04, 8.62];
	const h = shake(t, hits, 10);
	const up = k(t, 9.02, 9.42, 0, 1, EIO); // foreign app leaves, yours takes its place
	const TY = mix(470, -680, up), MY = mix(1085, 470, up);
	const SEAM = MY + 4;
	const glow = k(t, 5.9, 6.1) * (1 - k(t, 7.15, 7.3));
	const loose = t > 6.74 && t < 7.24 ? Math.sin(t * 70) * 5 * k(t, 6.74, 7.2, 1, 2) : 0;
	const PILL_X = 330, PILL_W = 640;
	const PILL_Y = TY + 60 + 404 + 36; // centre of the feature inside the foreign app
	const flyUp = arc(t, 7.2, 7.5, [PILL_X + PILL_W / 2, PILL_Y], [215, 880], 120);
	const drop = arc(t, 8.34, 8.62, [880, 860], [PILL_X + PILL_W / 2, MY + 112], 90, EI);
	const landed = t >= 8.62;
	const emptyX = kf(t, [[9.1, 1180], [9.5, 250], [10.72, 250], [11.25, 1240]]);
	return (
		<Scene id="a" from={4.05} to={11.35} enter="whipLeft" exit="whipUp" dIn={0.3} dOut={0.3} drift={0.012}>
			<DotGrid cy={1000} />
			<div style={{position: 'absolute', inset: 0, transform: `translate(${h.x}px, ${h.y}px)`}}>
				{/* foreign app: full of real content from the first frame */}
				<Win x={60} y={TY} w={960} h={560} title="чужое приложение">
					<AppShell side={['Все файлы', 'Недавние', 'Избранное', 'Общие']} accent="#7C6CF2">
						<div style={{position: 'absolute', left: 20, top: 404, opacity: t < 7.2 ? 1 : 0, transform: `translateX(${loose}px)`}}><Pill w={PILL_W} glow={glow} /></div>
						{t >= 7.2 ? <div style={{position: 'absolute', left: 20, top: 404, width: PILL_W, height: 72, borderRadius: 36, border: '3px dashed #C9C9D1', boxSizing: 'border-box'}} /> : null}
						<Grid n={6} seed={11} gridTop={16} />
					</AppShell>
				</Win>
				{/* your app: alive, with one dashed slot waiting */}
				<Win x={60} y={MY} w={960} h={480} title="~/my-app — твоё приложение" glow={landed ? `rgba(34,163,85,${(0.5 * (1 - k(t, 8.9, 9.3))).toFixed(2)})` : undefined}>
					<AppShell side={['Мои файлы', 'Проекты', 'Команда']} accent={C.coral} sideBg="#FBF2EE">
						{landed ? <div style={{position: 'absolute', left: 20, top: 16}}><Pill w={PILL_W} text={typed('Договор', t, 8.8, 9.3) || 'Умный поиск'} caret={t > 8.8 && t < 9.5} /></div> : <div style={{position: 'absolute', left: 20, top: 16, width: PILL_W, height: 72, borderRadius: 36, border: `3px dashed ${C.coral}`, boxSizing: 'border-box', background: C.coralSoft, opacity: 0.75 + 0.25 * Math.sin(t * 7), display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 24, fontWeight: 700, color: C.coral}}>сюда нужна функция</div>}
						<Grid n={3} seed={31} at={landed ? 8.66 : undefined} />
						{landed ? <div style={{position: 'absolute', right: 26, bottom: 26, transform: `scale(${pop(t, 8.7, 0.4, 2)})`}}><Check s={72} /></div> : null}
					</AppShell>
				</Win>
				<HandCircle x={PILL_X - 34} y={PILL_Y - 58} w={PILL_W + 66} h={120} at={6.2} dur={0.34} color={C.pink} />
				{/* the feature in flight */}
				{t >= 7.2 && t < 7.5 ? <div style={{position: 'absolute', left: flyUp.x - PILL_W / 2, top: flyUp.y - 36, transform: `scale(${mix(1, 0.56, flyUp.p)}) rotate(${flyUp.p * 18}deg)`}}><Pill w={PILL_W} /></div> : null}
				{t >= 8.34 && t < 8.62 ? <div style={{position: 'absolute', left: drop.x - PILL_W / 2, top: drop.y - 36, transform: `scale(${mix(0.56, 1, drop.p)})`}}><Pill w={PILL_W} /></div> : null}
				<Flash x={650} y={PILL_Y} at={7.2} r={300} />
				<Burst x={650} y={PILL_Y} at={7.2} n={12} r0={190} r1={270} w={7} />
				<Flash x={650} y={MY + 112} at={8.62} r={340} color="#BDF0CE" />
				<Burst x={650} y={MY + 112} at={8.62} n={14} r0={200} r1={290} w={7} color={C.green} />
				{/* empty project: real window, really empty, with something happening in it */}
				{t > 9.1 ? (
					<Win x={emptyX} y={1085} w={780} h={480} title="~/new-project" style={{transform: `rotate(${k(t, 10.72, 11.2, 0, 5)}deg)`}}>
						<div style={{position: 'absolute', inset: 0, background: '#FBFBFC'}}>
							<div style={{position: 'absolute', right: 0, top: 0, transform: 'scaleX(-1)'}}><Cobweb s={210} /></div>
							<div style={{position: 'absolute', left: 0, bottom: 0, transform: 'rotate(180deg) scaleX(-1)'}}><Cobweb s={150} op={0.7} /></div>
							<div style={{position: 'absolute', left: 40, top: 40, fontFamily: MONO, fontSize: 28, color: '#A0A0A7'}}>0 файлов · 0 строк кода</div>
							<div style={{position: 'absolute', left: 40, top: 92, width: 16, height: 36, background: C.coral, opacity: Math.floor(t * 2.4) % 2 ? 1 : 0}} />
							<div style={{position: 'absolute', left: mix(-160, 900, c01((t - 10.2) / 0.85)), top: 250 - Math.abs(Math.sin(t * 7)) * 40}}><Tumble s={130} rot={t * 340} /></div>
						</div>
					</Win>
				) : null}
				{/* the crab drives every change above */}
				{t < 6.6 ? <ClawdAct act="inspect" x={kf(t, [[4.2, -120], [5.8, 215]], (x) => x)} y={SEAM} u={20} at={4.2} walk={t < 5.8} /> : null}
				{t >= 6.6 && t < 7.48 ? <ClawdAct act="hammer" x={215} y={SEAM} u={20} at={6.6} instant rate={2} /> : null}
				{t >= 7.48 && t < 8.34 ? (() => {
					const cx = kf(t, [[7.5, 215], [8.28, 880]], (x) => x);
					return <ClawdAct act="carry" x={cx} y={SEAM} u={20} at={7.48} instant prop={<div style={{transform: 'scale(.56)', transformOrigin: '50% 100%'}}><Pill w={PILL_W} /></div>} />;
				})() : null}
				{t >= 8.34 && t < 9.04 ? <ClawdAct act="clap" x={880} y={SEAM} u={20} at={8.34} instant /> : null}
				{t >= 9.04 && t < 10.6 ? (() => {
					const j = arc(t, 9.06, 9.62, [880, 1089], [125, 1566], 200);
					return <ClawdAct act={t < 9.62 ? 'jump' : 'scratch'} x={j.x} y={j.y} u={20} at={9.04} instant />;
				})() : null}
				{t >= 10.6 ? <ClawdAct act="push" x={emptyX - 125} y={1566} u={20} at={10.6} instant /> : null}
								<Dust x={125} y={1566} at={9.62} spread={200} />
			</div>
			<CapShield h={430} />
			<Caption y={CAP} out={6.5} lines={[{size: 46, weight: 500, color: C.lead, words: ws('А@4.12 теперь@4.52 ты@4.80 можешь@5.02 разобраться@5.28', {4: {c: C.coral, b: 800}})}, {size: 84, words: ws('в@5.78 нужной@5.90 функции@6.20', {2: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={7.56} lines={[{size: 46, weight: 500, color: C.lead, words: ws('в@6.55 нужной@6.55 функции@6.55')}, {size: 84, words: ws('чужого@6.60 приложения@6.94')}]} />
			<Caption y={CAP} out={9.0} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@7.52 воссоздать@7.74 её@8.26')}, {size: 92, words: ws('у@8.42 себя@8.64', {1: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('вместо@9.12 того,@9.44 чтобы@9.76 начинать@9.92')}, {size: 84, words: ws('с@10.30 пустого@10.42 проекта@10.70', {1: {c: C.pink, u: 'scribble'}})}]} />
		</Scene>
	);
};
void wob;
void EO;
