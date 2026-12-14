import React from 'react';
import {random, Easing} from 'remotion';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, EI, c01, wob,
	CrabRig, Pix, QMARK, DROP, Tile, Glyph, Win, Odo, Cursor, Asterisk, MagPix, Bolt, Sparkle,
	SearchIcon, DownIcon, GitHubMark,
} from './ui';

export const CAP = 230;

/* ---------------- shared skill card (small) ---------------- */
export const SkillCard: React.FC<{n: string; color: string; g: Glyph; letter?: string; w?: number}> = ({n, color, g, letter, w = 290}) => (
	<div style={{width: w, height: 100, background: '#fff', borderRadius: 24, boxShadow: '0 20px 44px rgba(10,10,20,.13), 0 3px 10px rgba(10,10,20,.06)', border: '1.5px solid #EFEFF2', display: 'flex', alignItems: 'center', gap: 16, padding: '0 20px', boxSizing: 'border-box'}}>
		<Tile s={60} color={color} g={g} letter={letter} />
		<div style={{display: 'flex', flexDirection: 'column', gap: 5}}>
			<div style={{fontFamily: MONO, fontSize: 25, fontWeight: 700, color: C.ink}}>{n}</div>
			<div style={{fontFamily: MONO, fontSize: 17, color: C.grey}}>SKILL.md</div>
		</div>
	</div>
);

const POOL: {n: string; color: string; g: Glyph; letter?: string}[] = [
	{n: 'seo-audit', color: '#4F7CFF', g: 'letter', letter: 'S'},
	{n: 'pdf-tools', color: '#E5484D', g: 'letter', letter: 'P'},
	{n: 'video-edit', color: '#8B5CF6', g: 'play'},
	{n: 'excel-pro', color: '#22A355', g: 'letter', letter: 'X'},
	{n: 'copywriter', color: '#F59E0B', g: 'text'},
	{n: 'frontend', color: '#14B8A6', g: 'bolt'},
	{n: 'data-viz', color: '#EC4899', g: 'image'},
	{n: 'api-tester', color: '#0EA5E9', g: 'letter', letter: 'A'},
	{n: 'git-commit', color: '#64748B', g: 'letter', letter: 'G'},
	{n: 'brand-voice', color: '#D97757', g: 'text'},
];

/* ================= S1 · HOOK 0.00–3.62 ================= */
export const S1 = () => {
	const t = useT();
	const cx = 540, cy = 1090;
	const spin = 0.3 * t + Math.pow(Math.max(0, t - 2.2), 1.5) * 1.6;
	const cards = POOL.slice(0, 6).map((cd, i) => {
		const a = i * (Math.PI / 3) + spin - Math.PI / 2;
		const ap = pop(t, 0.2 + i * 0.07, 0.55, 1.3);
		return {cd, i, ap, x: cx + Math.cos(a) * 400 * ap, y: cy - 60 + Math.sin(a) * 350 * ap, depth: (Math.sin(a) + 1) / 2};
	});
	// far layer: blurred cards filling the frame
	const far = Array.from({length: 12}).map((_, i) => {
		const cd = POOL[(i + 3) % POOL.length];
		const x = 80 + random('fx' + i) * 920, y = 520 + random('fy' + i) * 1150;
		const ap = k(t, 0.1 + i * 0.05, 0.6 + i * 0.05);
		return {cd, i, x: x + Math.sin(t * 0.8 + i) * 14, y: y + Math.cos(t * 0.7 + i) * 12 - (1 - ap) * 80, ap, s: 0.55 + random('fs' + i) * 0.2};
	});
	const card = (c: (typeof cards)[number]) => (
		<div key={c.i} style={{position: 'absolute', left: c.x - 145, top: c.y - 50, transform: `scale(${(0.82 + 0.24 * c.depth) * Math.min(1.08, c.ap)})`, opacity: c01(c.ap * 2), filter: c.depth < 0.3 ? `blur(${((0.3 - c.depth) * 7).toFixed(2)}px)` : undefined}}>
			<SkillCard {...c.cd} />
		</div>
	);
	const eyes = t < 0.9 ? 'open' : t < 1.0 ? 'blink' : t < 1.55 ? 'open' : t < 1.85 ? 'left' : t < 2.15 ? 'right' : t < 2.8 ? 'up' : 'squint';
	const scratch = t > 1.55 && t < 2.75 ? mix(0, 0.9, (Math.sin(t * 22) + 1) / 2) : 2;
	const panic = t > 2.8;
	const q1 = pop(t, 1.56, 0.42), q2 = pop(t, 2.84, 0.45);
	const dropP = k(t, 2.36, 3.2, 0, 1, EIO);
	return (
		<Scene id="s1" from={0} to={3.62} exit="whipUp" dOut={0.34}>
			<DotGrid cy={1080} />
			{far.map((f) => (
				<div key={'f' + f.i} style={{position: 'absolute', left: f.x - 145, top: f.y - 50, transform: `scale(${f.s})`, opacity: 0.45 * f.ap, filter: 'blur(5px)'}}>
					<SkillCard {...f.cd} />
				</div>
			))}
			<Caption
				y={CAP}
				lines={[
					{size: 46, weight: 500, color: C.lead, words: ws('Нужен@0 скилл@.30 для@.58 Claude,@.76 но@1.28 непонятно,@1.52')},
					{size: 92, words: ws('какой@2.22 выбрать@2.34', {1: {c: C.coral, u: 'brush'}})},
					{size: 92, words: ws('под@2.66 задачу?@2.80')},
				]}
			/>
			{cards.filter((c) => c.depth < 0.5).map(card)}
			<CrabRig x={cx} y={cy + 110 + (panic ? -Math.abs(Math.sin(t * 16)) * 14 : Math.sin(t * 5) * 5)} u={24} s={0.6 + 0.4 * pop(t, 0, 0.45, 1.8)} sq={wob(t, 2.8, 0.18)} eyes={eyes as any} arms={[panic ? 'up' : 'mid', panic ? 'up' : scratch]}>
				{q1 > 0 ? (
					<div style={{position: 'absolute', left: 250, top: -150, transform: `scale(${q1}) rotate(${Math.sin(t * 6) * 10}deg)`}}>
						<Pix rows={QMARK} pal={{X: C.coral}} u={14} outline={5} />
					</div>
				) : null}
				{dropP > 0 && dropP < 1 ? (
					<div style={{position: 'absolute', left: -46, top: 10 + dropP * 70, opacity: 1 - dropP}}>
						<Pix rows={DROP} pal={{B: '#7CC8F8'}} u={10} outline={3} />
					</div>
				) : null}
			</CrabRig>
			{q2 > 0 ? (
				<div style={{position: 'absolute', left: cx - 330, top: cy - 340, transform: `scale(${q2}) rotate(-14deg)`}}>
					<Pix rows={QMARK} pal={{X: C.ink}} u={20} outline={6} />
				</div>
			) : null}
			{cards.filter((c) => c.depth >= 0.5).map(card)}
		</Scene>
	);
};

/* ================= S2 · CATALOG 3.28–8.44 ================= */
const NAMES = ['seo-audit', 'pdf-tools', 'frontend-design', 'sql-optimizer', 'copywriting', 'excel-analyst', 'docker-helper', 'brand-voice', 'tweet-writer', 'podcast-notes', 'figma-to-code', 'api-tester', 'security-review', 'translate-ru', 'meeting-notes', 'landing-page', 'data-viz', 'unit-tests', 'email-drafts', 'resume-builder', 'slides-maker', 'regex-wizard', 'notion-sync', 'k8s-debug', 'prompt-polish', 'git-commit', 'react-patterns', 'ux-review', 'csv-cleaner', 'invoice-gen'];
const DESCS = ['аудит сайта для поиска', 'читать и править PDF', 'дизайн интерфейсов', 'ускорить SQL-запросы', 'тексты и посты', 'анализ таблиц', 'контейнеры без боли', 'голос бренда', 'посты для X', 'конспекты подкастов', 'макет в код', 'тесты для API', 'проверка безопасности', 'перевод на русский', 'протоколы встреч', 'лендинги за час', 'графики из данных', 'юнит-тесты', 'письма клиентам', 'резюме', 'презентации', 'регулярки', 'синхрон с Notion', 'отладка k8s', 'улучшить промпт', 'коммиты по правилам', 'паттерны React', 'UX-ревью', 'чистка CSV', 'счета и инвойсы'];
const ICOLS = ['#4F7CFF', '#E5484D', '#8B5CF6', '#22A355', '#F59E0B', '#14B8A6', '#EC4899', '#0EA5E9', '#64748B', '#D97757'];

const rate = (t: number) => {
	if (t < 5.9) return 50;
	if (t < 6.3) return mix(50, 2100, EIO((t - 5.9) / 0.4));
	if (t < 7.85) return 2100;
	if (t < 8.4) return mix(2100, 220, EIO((t - 7.85) / 0.55));
	return 220;
};
const scrollAt = (t: number) => {
	let s = 0;
	const dt = 1 / 120;
	for (let x = 3.28; x < t; x += dt) s += rate(x) * dt;
	return s;
};
const catVal = (t: number) => k(t, 4.5, 5.68, 0, 1500000, Easing.bezier(0.33, 0, 0.15, 1));

/* cards that spill out of the window and bury the crab */
const PILE = Array.from({length: 16}).map((_, i) => {
	const row = i < 7 ? 0 : i < 12 ? 1 : 2;
	const inRow = row === 0 ? i : row === 1 ? i - 7 : i - 12;
	const n = row === 0 ? 7 : row === 1 ? 5 : 4;
	const tx = 150 + ((inRow + 0.5) / n) * 780 + (random('px' + i) - 0.5) * 60;
	const ty = 1680 - row * 52 + (random('py' + i) - 0.5) * 20;
	return {i, row, tx, ty, rot: (random('pr' + i) - 0.5) * 50, at: 7.3 + i * 0.035, sx: 250 + random('sx' + i) * 580, cd: POOL[i % POOL.length]};
});
const PileCard: React.FC<{p: (typeof PILE)[number]; t: number; fromY: number}> = ({p, t, fromY}) => {
	const f = k(t, p.at, p.at + 0.42, 0, 1, EI);
	if (f <= 0) return null;
	const land = t > p.at + 0.42 ? wob(t, p.at + 0.42, 10, 20, 9) : 0;
	const x = mix(p.sx, p.tx, f), y = mix(fromY, p.ty, f) - Math.sin(Math.PI * f) * 120;
	return (
		<div style={{position: 'absolute', left: x - 125, top: y - 42 + land, transform: `rotate(${mix(0, p.rot, f)}deg) scale(0.86)`}}>
			<SkillCard {...p.cd} w={250} />
		</div>
	);
};

export const S2 = () => {
	const t = useT();
	const WX = 60, WY = 580, WW = 960, WH = 880;
	const s = scrollAt(t);
	const RH = 104;
	const first = Math.floor(s / RH), off = s - first * RH;
	const lb = Math.min(16, rate(t) / 130);
	const val = catVal(t), vel = (catVal(t + 1 / 30) - val) * 30;
	const bigIn = k(t, 4.42, 4.66), bigOut = k(t, 5.84, 6.04, 0, 1, EIO);
	const crabP = pop(t, 7.2, 0.45);
	const sweat = k(t, 7.95, 8.4, 0, 1, EIO);
	const cur = {
		x: kf(t, [[6.0, 980], [6.4, 700], [7.0, 660], [7.6, 720], [8.4, 700]]),
		y: kf(t, [[6.0, 1620], [6.4, 1230], [7.0, 1290], [7.6, 1200], [8.4, 1240]]),
	};
	return (
		<Scene id="s2" from={3.28} to={8.44} enter="whipUp" dIn={0.34}>
			<DotGrid cy={1050} />
			<Caption y={CAP} out={5.84} lines={[{size: 46, weight: 500, color: C.lead, words: ws('В@3.38 каталоге@3.48 их@3.92 уже@4.04 больше@4.20')}]} />
			{bigIn > 0 && bigOut < 1 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: CAP + 60, display: 'flex', justifyContent: 'center', alignItems: 'center', opacity: bigIn * (1 - bigOut), filter: `blur(${((1 - bigIn) * 10 + bigOut * 14).toFixed(2)}px)`}}>
					<Odo value={val} digits={7} size={122} vel={vel} />
					<div style={{fontFamily: SANS, fontSize: 122, fontWeight: 900, color: C.coral, marginLeft: 6, transform: `scale(${pop(t, 5.5, 0.35)})`}}>+</div>
				</div>
			) : null}
			<Caption
				y={CAP}
				lines={[
					{size: 46, weight: 500, color: C.lead, words: ws('и@5.90 искать@6.02 подходящий@6.30 вручную@6.82')},
					{size: 92, words: ws('совсем@7.28 не@7.70 хочется@7.92', {1: {c: C.pink}, 2: {c: C.pink, u: 'scribble'}})},
				]}
			/>
			<Win x={WX} y={WY} w={WW} h={WH} browser={{tab: 'Каталог скиллов', url: 'skills · каталог · все'}}>
				<div style={{position: 'absolute', left: 30, top: 24, fontFamily: SANS, fontSize: 38, fontWeight: 800, color: C.ink, letterSpacing: -1}}>Все скиллы</div>
				<div style={{position: 'absolute', right: 30, top: 26, background: C.coralSoft, color: C.coral, borderRadius: 20, padding: '6px 18px', fontFamily: MONO, fontSize: 24, fontWeight: 800}}>
					{Math.round(val).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ')}+
				</div>
				<div style={{position: 'absolute', left: 30, right: 30, top: 92, height: 66, borderRadius: 18, background: '#F3F3F6', display: 'flex', alignItems: 'center', gap: 14, paddingLeft: 22, fontFamily: SANS, fontSize: 24, color: '#9a9aa0'}}>
					<SearchIcon s={26} /> Поиск скиллов…
				</div>
				<svg width={0} height={0} style={{position: 'absolute'}}>
					<defs>
						<filter id="lmb" x="-5%" y="-20%" width="110%" height="140%">
							<feGaussianBlur stdDeviation={`0 ${lb.toFixed(1)}`} />
						</filter>
					</defs>
				</svg>
				<div style={{position: 'absolute', left: 0, right: 0, top: 176, bottom: 0, overflow: 'hidden'}}>
					<div style={{position: 'absolute', inset: 0, filter: lb > 0.6 ? 'url(#lmb)' : undefined}}>
						{Array.from({length: 8}).map((_, j) => {
							const idx = first + j;
							const n = NAMES[idx % NAMES.length];
							return (
								<div key={idx} style={{position: 'absolute', left: 30, right: 44, top: j * RH - off, height: RH, display: 'flex', alignItems: 'center', gap: 20, borderBottom: '1.5px solid #F0F0F3'}}>
									<Tile s={60} color={ICOLS[idx % ICOLS.length]} g="letter" letter={n[0].toUpperCase()} />
									<div style={{flex: 1}}>
										<div style={{fontFamily: MONO, fontSize: 26, fontWeight: 700, color: C.ink}}>{n}</div>
										<div style={{fontFamily: SANS, fontSize: 21, color: C.grey, marginTop: 4}}>{DESCS[idx % DESCS.length]}</div>
									</div>
									<div style={{display: 'flex', alignItems: 'center', gap: 8, fontFamily: MONO, fontSize: 21, color: '#808088'}}>
										<DownIcon s={20} color="#9a9aa0" />
										{(random('i' + idx) * 90 + 2).toFixed(1)}K
									</div>
								</div>
							);
						})}
					</div>
					<div style={{position: 'absolute', right: 12, top: 12, bottom: 12, width: 8, borderRadius: 4, background: '#F1F1F4'}}>
						<div style={{position: 'absolute', left: 0, right: 0, height: 16, borderRadius: 4, background: '#B9B9C0', top: 4 + ((s / 400000) % 1) * 600}} />
					</div>
					<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 90, background: 'linear-gradient(transparent, #fff)'}} />
				</div>
			</Win>
			<Cursor x={cur.x} y={cur.y} op={k(t, 6.0, 6.15) * (1 - k(t, 7.2, 7.35))} />
			{/* crab gets buried by an avalanche of skills: back rows behind it, front row over its legs */}
			{PILE.filter((p) => p.row > 0).map((p) => <PileCard key={p.i} p={p} t={t} fromY={WY + WH - 60} />)}
			{crabP > 0 ? (
				<CrabRig x={540} y={1668} u={17} s={crabP} sq={t > 7.92 ? 0.1 + wob(t, 7.92, 0.14) : wob(t, 7.45, 0.18)} eyes={t < 7.4 ? 'wide' : 'tired'} arms={t < 7.4 ? ['up', 'up'] : ['down', 'down']}>
					{sweat > 0 && sweat < 1 ? (
						<div style={{position: 'absolute', left: 178, top: -10 + sweat * 60, opacity: 1 - sweat}}>
							<Pix rows={DROP} pal={{B: '#7CC8F8'}} u={8} outline={3} />
						</div>
					) : null}
				</CrabRig>
			) : null}
			{PILE.filter((p) => p.row === 0).map((p) => <PileCard key={p.i} p={p} t={t} fromY={WY + WH - 60} />)}
		</Scene>
	);
};

/* ================= WIPE · Claude asterisk 8.12–8.80 ================= */
export const Wipe = () => {
	const t = useT();
	if (t < 8.12 || t > 8.8) return null;
	const g = k(t, 8.12, 8.42, 0, 1, EI);
	const s2 = k(t, 8.42, 8.78, 0, 1, EO);
	const sc = t < 8.42 ? mix(0.25, 13, g) : mix(13, 0, s2);
	const x = t < 8.42 ? mix(920, 540, g) : 540;
	const y = t < 8.42 ? mix(1700, 960, g) : 960;
	const size = 300;
	return (
		<div style={{position: 'absolute', left: x - size / 2, top: y - size / 2, width: size, height: size, transform: `scale(${sc})`, filter: `blur(${Math.min(5, sc * 0.35).toFixed(2)}px)`}}>
			<Asterisk size={size} rot={t * 280} disc={c01((sc - 2) / 4)} />
		</div>
	);
};

/* ================= STAGE · delegate + Find Skills 8.40–14.42 ================= */
export const Stage = () => {
	const t = useT();
	const up = k(t, 12.84, 13.3, 0, 1, EIO);
	const power = k(t, 11.66, 11.95, 0, 1, EO) * (1 - k(t, 12.8, 13.1));
	// crab: centre stage, later steps down to the bottom of the frame
	const bx = 540, by = mix(1330, 1440, up);
	const s = mix(1 + 0.14 * power, 0.72, up) * pop(t, 8.5, 0.5, 1.6);
	const jit = power > 0.05 ? (random('j' + Math.floor(t * 30)) - 0.5) * 9 * power : 0;
	const holding = t > 10.02 && t < 10.95;
	const eyes = t < 9.2 ? 'open' : t < 9.62 ? 'left' : t < 10.06 ? 'up' : t < 11.62 ? 'happy' : t < 12.84 ? 'squint' : t > 13.72 && t < 13.82 ? 'blink' : 'up';
	const arms: any = holding ? ['up', 'up'] : power > 0.3 ? ['up', 'up'] : up > 0.5 ? ['mid', 'up'] : ['mid', 'mid'];
	const sq = wob(t, 10.06, 0.22) + wob(t, 11.66, 0.12);
	// task card dragged by the cursor onto the crab
	const cIn = pop(t, 8.76, 0.45);
	const drag = k(t, 9.5, 10.0, 0, 1, EIO);
	const absorb = k(t, 10.9, 11.28, 0, 1, EI);
	const p0 = {x: 300, y: 760}, p1 = {x: 470, y: 600}, p2 = {x: 540, y: 1042};
	const cx = (1 - drag) ** 2 * p0.x + 2 * (1 - drag) * drag * p1.x + drag ** 2 * p2.x;
	const cy = (1 - drag) ** 2 * p0.y + 2 * (1 - drag) * drag * p1.y + drag ** 2 * p2.y + (t > 10.06 ? wob(t, 10.06, 0.22) * 150 : 0) + absorb * 200;
	const curX = t < 9.42 ? kf(t, [[8.9, 900], [9.4, cx + 150]]) : cx + 150;
	const curY = t < 9.42 ? kf(t, [[8.9, 1500], [9.4, cy + 40]]) : cy + 40;
	const magP = pop(t, 10.46, 0.4);
	// title
	const chipP = pop(t, 12.86, 0.42);
	const ghP = pop(t, 13.62, 0.42);
	const title = 'Find Skills';
	const n = t < 13.3 ? 0 : t < 13.56 ? Math.ceil((4 * (t - 13.3)) / 0.26) : Math.min(11, 4 + Math.ceil((7 * (t - 13.56)) / 0.4));
	const curOn = t < 13.3 || t > 14.0 ? Math.floor(t * 2.4) % 2 === 0 : true;
	return (
		<Scene id="stage" from={8.4} to={14.42} exit="shrink" dOut={0.34}>
			<DotGrid cy={1100} />
			<div style={{position: 'absolute', left: 540 - 520, top: 1150 - 520, width: 1040, height: 1040, borderRadius: '50%', background: `radial-gradient(circle, rgba(217,119,87,${(0.1 + 0.22 * power).toFixed(3)}) 0%, rgba(217,119,87,0) 62%)`, opacity: 1 - up}} />
			<Caption
				y={CAP}
				out={10.86}
				lines={[
					{size: 46, weight: 500, color: C.lead, words: ws('Теперь@8.46 эту@8.76 работу@9.08 можно@9.34 поручить@9.64')},
					{size: 96, words: ws('самому@10.06 Claude@10.46', {1: {c: C.coral}})},
				]}
			/>
			<Caption
				y={CAP}
				out={12.8}
				lines={[
					{size: 46, weight: 500, color: C.lead, words: ws('Для@10.94 него@11.06 сделали@11.28')},
					{size: 96, words: ws('до@11.66 смешного@11.90 мощный@12.42', {0: {c: C.pink}, 1: {c: C.pink, u: 'scribble'}})},
				]}
			/>
			{power > 0.01 ? (
				<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0}}>
					{[0, 1, 2, 3, 4, 5, 6].map((i) => {
						const a = ((i * 51 + 10 + Math.floor(t * 7) * 23) * Math.PI) / 180;
						const r1 = 220, r2 = 400;
						return <Bolt key={i} seed={'b' + i + Math.floor(t * 15)} x1={540 + Math.cos(a) * r1} y1={1210 + Math.sin(a) * r1 * 0.8} x2={540 + Math.cos(a) * r2} y2={1210 + Math.sin(a) * r2 * 0.8} op={power * (random('o' + i + Math.floor(t * 15)) > 0.25 ? 1 : 0.2)} />;
					})}
				</svg>
			) : null}
			<CrabRig x={bx + jit} y={by} u={27} s={s} sq={sq} eyes={eyes as any} arms={arms}>
				{magP > 0 ? (
					<div style={{position: 'absolute', left: 300, top: -30, transform: `scale(${magP}) rotate(${Math.sin(t * 3) * 6}deg)`, transformOrigin: '20% 80%'}}>
						<MagPix u={12} />
					</div>
				) : null}
			</CrabRig>
			{cIn > 0 && absorb < 1 ? (
				<div style={{position: 'absolute', left: cx - 255, top: cy - 78, width: 510, height: 156, transform: `scale(${Math.min(1.06, cIn) * (1 - absorb) * (t > 9.42 && t < 10.06 ? 1.05 : 1)}) rotate(${mix(-7, 0, drag) + wob(t, 10.06, 6)}deg)`, opacity: 1 - absorb, background: '#fff', borderRadius: 28, boxShadow: `0 ${t > 9.42 && t < 10.06 ? 40 : 24}px ${t > 9.42 && t < 10.06 ? 70 : 54}px rgba(10,10,20,.18), 0 4px 12px rgba(10,10,20,.07)`, border: '1.5px solid #EFEFF2', display: 'flex', alignItems: 'center', gap: 22, padding: '0 26px', boxSizing: 'border-box'}}>
					<div style={{width: 96, height: 96, borderRadius: 24, background: C.coralSoft, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
						<MagPix u={9} />
					</div>
					<div>
						<div style={{fontFamily: SANS, fontSize: 36, fontWeight: 800, color: C.ink, letterSpacing: -1}}>Найти скилл</div>
						<div style={{fontFamily: MONO, fontSize: 23, color: C.grey, marginTop: 6}}>среди 1 500 000+</div>
					</div>
				</div>
			) : null}
			<Cursor x={curX} y={curY} clicks={[9.44]} op={k(t, 8.9, 9.05) * (1 - k(t, 10.06, 10.2))} />
			<Sparkle x={360} y={1030} at={10.46} />
			<Sparkle x={730} y={990} at={10.52} s={28} />
			<Sparkle x={730} y={1250} at={10.6} s={24} color={C.coral} />
			<Sparkle x={350} y={1240} at={10.66} s={30} color={C.coral} />
			{chipP > 0 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: 640, display: 'flex', justifyContent: 'center', transform: `scale(${chipP})`}}>
					<div style={{display: 'flex', alignItems: 'center', gap: 14, background: '#fff', border: '1.5px solid #ECECF0', borderRadius: 40, padding: '12px 28px 12px 18px', boxShadow: '0 10px 26px rgba(10,10,20,.08)', fontFamily: SANS, fontSize: 32, fontWeight: 700, color: C.lead}}>
						<Asterisk size={40} rot={t * 40} />
						скилл для Claude
					</div>
				</div>
			) : null}
			{t > 12.95 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: 760, display: 'flex', justifyContent: 'center', alignItems: 'center', fontFamily: MONO, fontSize: 140, fontWeight: 800, color: C.ink, letterSpacing: -4, opacity: k(t, 12.95, 13.1)}}>
					<span>{title.slice(0, n)}</span>
					<span style={{display: 'inline-block', width: 74, height: 136, marginLeft: 8, background: C.coral, borderRadius: 6, opacity: curOn ? 1 : 0}} />
				</div>
			) : null}
			{ghP > 0 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: 1000, display: 'flex', justifyContent: 'center', transform: `scale(${ghP})`}}>
					<div style={{display: 'flex', alignItems: 'center', gap: 16, background: '#1F2328', color: '#fff', borderRadius: 40, padding: '14px 30px 14px 18px', fontFamily: MONO, fontSize: 28, fontWeight: 700, boxShadow: '0 16px 34px rgba(10,10,20,.2)'}}>
						<GitHubMark s={40} color="#fff" />
						github.com/vercel-labs/skills
					</div>
				</div>
			) : null}
		</Scene>
	);
};
