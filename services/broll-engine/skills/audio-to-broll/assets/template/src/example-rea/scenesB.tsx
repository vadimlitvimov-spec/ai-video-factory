import React from 'react';
import {random} from 'remotion';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, Win, Cursor, Odo, Check} from '../ui';
import {ClawdAct} from '../acts';
import {Cam, Dust, Flash, Ripple, Slap, Burst, arc} from '../motion';
import {Sheet} from '../screens';
import {Backdrop, Floor} from '../backdrops';

/* ================= B · 500 формул, открывает твои файлы, заново не собирать 17.4–24.75
 * cause → effect: formulas pour out of the sheet into the crab's crate (counter runs with them);
 * a real file is dragged in and the table changes; camera drops to the workshop, where the crab
 * builds a table by hand and the finished one lands on top of the bricks. */
const CHIPS = ['SUM', 'XLOOKUP', 'LAMBDA', 'IF', 'LET', 'MAP', 'FILTER', 'SORT', 'UNIQUE', 'SCAN', 'REDUCE', 'VLOOKUP', 'IFS', 'BYROW', 'TEXT', 'ROUND'];
const DEMO: (string | number)[][] = [['Функция', 'Пример', 'Итог'], ['SUM', '=SUM(B2:B9)', 18420], ['XLOOKUP', '=XLOOKUP(A2,…)', 'Москва'], ['LAMBDA', '=LAMBDA(x,x*2)', 84], ['FILTER', '=FILTER(A:C,…)', 12], ['UNIQUE', '=UNIQUE(A2:A9)', 7], ['SCAN', '=SCAN(0,B2:B9,…)', 355]];
const SALES: (string | number)[][] = [['Месяц', 'Выручка', 'Заказы', 'Итог'], ['Январь', 842000, 1204, 842000], ['Февраль', 915400, 1311, 1757400], ['Март', 1104200, 1590, 2861600], ['Апрель', 1268900, 1762, 4130500], ['Май', 1195300, 1684, 5325800], ['Июнь', 1342700, 1903, 6668500]];
const FORMULAS = ['=SUM(B2:B9)', '=XLOOKUP(A2,Sheet2!A:A,B:B)', '=LAMBDA(x,x*2)(42)', '=FILTER(A:C,C:C>10)', '=UNIQUE(A2:A9)', '=SCAN(0,B2:B9,LAMBDA(a,b,a+b))'];
const COLW_D = [230, 330, 220, 0], COLW_S = [230, 240, 150, 240];
const CAM_DOWN = 1360; // workshop lives below the first screen, the camera falls into it
const FLOOR = 1566 + CAM_DOWN;

const Brick: React.FC<{i: number; x: number; y: number; t: number; hit: number}> = ({i, x, y, t, hit}) => {
	const at = 22.72 + i * 0.05;
	const a = pop(t, at, 0.22, 2);
	if (a <= 0) return null;
	const d = Math.max(0, t - hit);
	const vx = (random(`bx${i}`) - 0.5) * 900, vy = -300 - random(`by${i}`) * 500;
	const px = x + vx * d, py = y + vy * d + 1500 * d * d, rot = d * (random(`br${i}`) - 0.5) * 900;
	if (d > 0.7) return null;
	return (
		<div style={{position: 'absolute', left: px, top: py, width: 104, height: 56, background: '#fff', border: '2.5px solid #147A40', borderRadius: 6, transform: `scale(${Math.min(1.05, a)}) rotate(${rot}deg)`, opacity: c01(1.2 - d * 1.8), boxSizing: 'border-box', fontFamily: MONO, fontSize: 20, fontWeight: 700, color: '#147A40', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
			{(i * 37 + 113) % 900}
		</div>
	);
};

export const SceneB = () => {
	const t = useT();
	const HIT = 23.76;
	const nChips = CHIPS.length;
	const val = k(t, 19.46, 20.7, 0, 500, EO);
	const vel = (k(t + 1 / 30, 19.46, 20.7, 0, 500, EO) - val) * 30;
	const fi = t < 19.46 ? 0 : Math.min(FORMULAS.length - 1, Math.floor((t - 19.46) * 4.6));
	const dropF = k(t, 21.86, 22.0, 0, 1);
	const opened = t >= 21.9;
	const fileX = kf(t, [[21.02, 190], [21.8, 540]]), fileY = kf(t, [[21.02, 1320], [21.8, 800]]);
	const down = k(t, 22.44, 22.86, 0, 1, EIO);
	const cam: [number, number, number, number][] = [[17.4, 540, 960, 1], [19.3, 540, 960, 1], [19.7, 540, 985, 1.06], [20.7, 540, 985, 1.06], [21.0, 540, 960, 1.04], [22.44, 540, 960, 1], [22.86, 540, 960 + CAM_DOWN, 1], [23.72, 540, 960 + CAM_DOWN, 1.03], [24.7, 540, 960 + CAM_DOWN, 1]];
	const fall = k(t, 23.4, HIT, 0, 1, EI);
	const bounce = t > HIT ? Math.abs(Math.sin((t - HIT) * 9)) * 26 * Math.exp(-(t - HIT) * 5) : 0;
	const crate = (
		<div style={{position: 'relative', width: 300, height: 150}}>
			{Array.from({length: Math.min(nChips, Math.floor((t - 19.5) / 0.078) + 1)}).map((_, i) => (t < 19.5 ? null : <div key={i} style={{position: 'absolute', left: 14 + (i * 83) % 212, bottom: 90 + Math.floor(i / 3) * 30, background: '#E4F6EA', color: '#147A40', border: '2px solid #A5DDB8', borderRadius: 8, padding: '0 8px', fontFamily: MONO, fontSize: 18, fontWeight: 800, transform: `rotate(${(i * 47) % 24 - 12}deg)`}}>{CHIPS[i]}</div>))}
			<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 110, borderRadius: '10px 10px 18px 18px', background: '#fff', border: '3px solid #147A40', boxShadow: '0 14px 26px rgba(10,10,20,.14)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 30, fontWeight: 900, color: '#147A40'}}>формулы</div>
		</div>
	);
	return (
		<Scene id="b" from={17.4} to={24.75} enter="blur" exit="iris" dIn={0.25} dOut={0.01} drift={0}>
			<DotGrid cy={1000} op={1 - down} />
			<Cam keys={cam} hits={[HIT, 21.92]} amp={18}>
				{/* first screen */}
				<div style={{position: 'absolute', left: 60, top: 460, transform: `translateY(${t > 17.4 ? 0 : 0}px)`}}>
					<Win x={0} y={0} w={960} h={590} title={opened ? 'GridCraft — sales.xlsx' : 'GridCraft — Книга1'} glow={opened ? `rgba(34,163,85,${(0.55 * (1 - k(t, 22.05, 22.4))).toFixed(2)})` : undefined}>
						{opened ? <Sheet cols={SALES[0] as string[]} colW={COLW_S} rows={SALES} at={21.92} step={0.012} formula="=SUM(B2:B7)" hl={[3, 3]} /> : <Sheet cols={['A', 'B', 'C']} colW={COLW_D} rows={DEMO} at={17.56} step={0.018} formula={FORMULAS[fi]} hl={[Math.min(6, fi + 1), 1]} />}
					</Win>
				</div>
				{/* formulas pour out of the sheet into the crate */}
				{CHIPS.map((c, i) => {
					const a = 19.5 + i * 0.078, b = a + 0.42;
					if (t < a || t > b) return null;
					const f = arc(t, a, b, [160 + (i * 197) % 760, 1040], [540, 1260], 60 + (i % 3) * 50, EI);
					return <div key={c} style={{position: 'absolute', left: f.x - 60, top: f.y - 22, background: '#E4F6EA', color: '#147A40', border: '2px solid #A5DDB8', borderRadius: 10, padding: '2px 12px', fontFamily: MONO, fontSize: 25, fontWeight: 800, transform: `rotate(${f.p * 200}deg)`}}>{c}</div>;
				})}
				{t < 21.0 || down > 0.98 ? null : null}
				{t < 22.5 ? <ClawdAct act="carry" x={t < 20.9 ? 540 : kf(t, [[20.9, 540], [21.3, 860]], (x) => x)} y={1566} u={21} at={18.3} walk={t > 20.9 && t < 21.3} prop={crate} /> : null}
				{/* real file: dragged by the hand */}
				{t > 20.9 && t < 21.98 ? (
					<>
						<div style={{position: 'absolute', left: fileX - 100, top: fileY - 90, width: 200, height: 170, opacity: k(t, 20.9, 21.05) * (1 - dropF), transform: `scale(${mix(1, 0.7, dropF)}) rotate(${t > 21.1 ? -4 : 0}deg)`, background: '#fff', borderRadius: 20, border: '1.5px solid #E4E4E9', boxShadow: '0 26px 50px rgba(10,10,20,.2)', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8}}>
							<div style={{width: 92, height: 92, borderRadius: 16, background: '#147A40', color: '#fff', fontFamily: SANS, fontSize: 52, fontWeight: 900, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>X</div>
							<div style={{fontFamily: MONO, fontSize: 22, fontWeight: 800, color: C.ink}}>sales.xlsx</div>
						</div>
						<Cursor x={fileX + 30} y={fileY + 30} clicks={[21.1]} op={k(t, 20.9, 21.02)} />
					</>
				) : null}
				<Ripple x={540} y={800} at={21.9} r={320} color="#22A355" />
				<Flash x={540} y={760} at={21.9} r={460} color="#C9F2D8" />
				{opened && t < 22.5 ? <Slap x={820} y={500} at={22.06} rot={6}><div style={{display: 'flex', alignItems: 'center', gap: 10, background: '#fff', border: '3px solid #22A355', borderRadius: 18, padding: '8px 18px', fontFamily: SANS, fontSize: 28, fontWeight: 800, color: '#147A40'}}><Check s={34} /> xlsx открыт</div></Slap> : null}

				{/* workshop below: the camera falls into it */}
				<div style={{position: 'absolute', left: 0, top: CAM_DOWN, width: 1080, height: 1920}}>
					<Backdrop kind="workshop" y={520} op={0.85} blur={1} scale={1.15} />
					<Floor y={1566} />
				</div>
				{Array.from({length: 18}).map((_, i) => {
					const col = i % 6, row = Math.floor(i / 6);
					return <Brick key={i} i={i} t={t} hit={HIT} x={320 + col * 112} y={FLOOR - 62 - row * 62} />;
				})}
				{t < HIT - 0.1 ? <ClawdAct act="hammer" x={150} y={FLOOR} u={20} at={22.6} instant rate={2.2} /> : t < HIT + 0.46 ? <ClawdAct act="jump" x={150} y={FLOOR} u={20} at={HIT - 0.1} instant /> : <ClawdAct act="clap" x={150} y={FLOOR} u={20} at={HIT + 0.46} instant />}
				{/* the finished table lands on the half-built one */}
				{fall > 0 ? (
					<div style={{position: 'absolute', left: 300, top: mix(CAM_DOWN - 700, FLOOR - 470, fall) - bounce, transform: `rotate(${(1 - fall) * -7}deg)`}}>
						<Win x={0} y={0} w={700} h={470} title="GridCraft — sales.xlsx">
							<Sheet cols={SALES[0] as string[]} colW={[170, 190, 130, 196]} rows={SALES.slice(0, 5)} size={20} />
						</Win>
					</div>
				) : null}
				<Dust x={650} y={FLOOR} at={HIT} n={11} spread={460} />
				<Burst x={650} y={FLOOR - 220} at={HIT} n={12} r0={380} r1={470} color="#C9C4BA" w={9} />
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={19.3} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Его@17.54 аналог@17.76 Excel@18.16', {2: {c: '#147A40', b: 800}})}, {size: 84, words: ws('уже@18.54 поддерживает@18.86')}]} />
			<Caption y={CAP} out={20.66} lines={[{size: 46, weight: 500, color: C.lead, words: ws('поддерживает@19.28 больше@19.46')}]} />
			<Caption y={CAP} out={22.42} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@20.72 открывает@21.02', {1: {c: '#147A40', b: 800}})}, {size: 84, words: ws('твои@21.48 файлы@21.72 Excel@22.02', {2: {c: '#147A40', u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('так@22.64 что@22.78 таблицы@22.92')}, {size: 80, words: ws('не@23.36 нужно@23.58 собирать@23.80 заново@24.20', {0: {c: C.green}, 1: {c: C.green}, 3: {c: C.pink, u: 'scribble'}})}]} />
			{/* the counter lives in the caption slot and runs together with the chips */}
			{t > 19.4 && t < 20.7 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: CAP + 58, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 22, opacity: k(t, 19.4, 19.56) * (1 - k(t, 20.5, 20.66))}}>
					<Odo value={val} digits={3} size={112} vel={vel} />
					<span style={{fontFamily: SANS, fontSize: 84, fontWeight: 900, color: C.ink}}>формул</span>
				</div>
			) : null}
		</Scene>
	);
};
void EIO;
