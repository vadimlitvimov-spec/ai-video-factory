import React from 'react';
import {Easing} from 'remotion';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, c01, wob,
	CrabRig, Crab, Odo, Cursor, MagPix, Sparkle, Laurel, Medal, Confetti, HeartIcon, Win,
} from './ui';
import {GitHubPage, Envelope} from './parts';
import {CAP} from './scenesA';

/* ================= INSTALLS · real GitHub + 4.1M 30.05–34.36 ================= */
const instE = Easing.bezier(0.25, 0.1, 0.2, 1);
const instV = (t: number) => k(t, 31.84, 33.3, 0, 4100000, instE);

export const Installs = () => {
	const t = useT();
	const v = instV(t), vel = (instV(t + 1 / 30) - v) * 30;
	const pe = instE(c01((t - 31.84) / (33.3 - 31.84)));
	const numIn = k(t, 31.7, 31.92);
	const lp = k(t, 31.84, 32.7, 0, 1, EO);
	// GitHub page: in, highlight find-skills, then recede into the background
	const ghIn = k(t, 30.05, 30.45, 0, 1, EO);
	const back = k(t, 31.3, 31.8, 0, 1, EIO);
	const hl = k(t, 30.66, 30.9);
	const punch = k(t, 30.95, 31.3, 0, 1, EIO) * (1 - back);
	const rowY = 470 + 120 + 78 + 26 + 54 + 18 + 70 + 22 + 50 + 70 + 4 * 64 + 32; // approx centre of find-skills row
	const curX = kf(t, [[30.25, 980], [30.62, 420], [31.2, 420]]);
	const curY = kf(t, [[30.25, 1700], [30.62, rowY + 14], [31.2, rowY + 14]]);
	// chart
	const X = 90, Y = 790, W = 900, H = 560;
	const px0 = 80, px1 = 840, py0 = 140, py1 = 470;
	const f = (u: number) => Math.pow(u, 2.7) * (4.1 / 4.5);
	const pts: string[] = [];
	for (let i = 0; i <= 64; i++) {
		const u = (i / 64) * pe;
		pts.push(`${px0 + (px1 - px0) * u},${py1 - (py1 - py0) * f(u)}`);
	}
	const endX = px0 + (px1 - px0) * pe, endY = py1 - (py1 - py0) * f(pe);
	const chartIn = k(t, 31.55, 31.95, 0, 1, EO);
	const gp = k(t, 31.7, 32.4, 0, 1, EIO);
	const grey = (g: (u: number) => number) => {
		const a: string[] = [];
		for (let i = 0; i <= 40; i++) {
			const u = (i / 40) * gp;
			a.push(`${px0 + (px1 - px0) * u},${py1 - (py1 - py0) * g(u)}`);
		}
		return a.join(' ');
	};
	return (
		<Scene id="inst" from={30.05} to={34.36} enter="blur" dIn={0.3} exit="whipLeft" dOut={0.3}>
			<DotGrid cy={900} />
			{/* real GitHub repo page */}
			<div style={{position: 'absolute', inset: 0, opacity: ghIn * mix(1, 0.32, back), filter: back > 0.01 ? `blur(${(back * 7).toFixed(2)}px)` : undefined, transformOrigin: `420px ${rowY}px`, transform: `translateY(${(1 - ghIn) * 80}px) scale(${mix(1, 1.18, punch) * mix(1, 0.94, back)})`}}>
				<Win x={40} y={470} w={1000} h={1190} browser={{tab: 'vercel-labs/skills', url: 'github.com/vercel-labs/skills'}}>
					<GitHubPage hl={hl} />
				</Win>
				<Cursor x={curX} y={curY} clicks={[30.92]} op={k(t, 30.25, 30.4) * (1 - k(t, 31.25, 31.4))} />
			</div>
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('А@30.08 у@30.18 самого@30.30 Find_Skills@30.60 уже@31.28 около@31.52', {3: {b: 900, c: C.ink}})}]} />
			{numIn > 0 ? (
				<div style={{position: 'absolute', left: 0, right: 0, top: 318, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 6, opacity: numIn, filter: numIn < 0.98 ? `blur(${((1 - numIn) * 10).toFixed(2)}px)` : undefined}}>
					<div style={{marginTop: 10}}><Laurel h={210} p={lp} /></div>
					<Odo value={v} digits={7} size={128} vel={vel} />
					<div style={{marginTop: 10}}><Laurel h={210} p={lp} flip /></div>
				</div>
			) : null}
			<Caption y={556} lines={[{size: 64, words: ws('установок@33.44')}]} />
			{pop(t, 33.5, 0.45) > 0 ? (
				<div style={{position: 'absolute', left: 735, top: 535, transform: `scale(${pop(t, 33.5, 0.45)}) rotate(${12 + wob(t, 33.5, 14, 12, 5)}deg)`}}>
					<Medal s={92} />
				</div>
			) : null}
			{chartIn > 0 ? (
				<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 34, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.18), 0 10px 28px rgba(10,10,20,.08)', transform: `translateY(${(1 - chartIn) * 120}px)`, opacity: chartIn}}>
					<div style={{position: 'absolute', left: 36, top: 30, display: 'flex', alignItems: 'center', gap: 18}}>
						<div style={{width: 70, height: 70, borderRadius: 18, background: C.coralSoft, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
							<MagPix u={6} />
						</div>
						<div>
							<div style={{fontFamily: MONO, fontSize: 32, fontWeight: 800, color: C.ink}}>find-skills</div>
							<div style={{fontFamily: MONO, fontSize: 20, color: C.grey, marginTop: 2}}>vercel-labs/skills</div>
						</div>
					</div>
					<div style={{position: 'absolute', right: 40, top: 50, fontFamily: SANS, fontSize: 24, color: C.grey}}>установки</div>
					<svg width={W} height={H} style={{position: 'absolute', left: 0, top: 0}}>
						<defs>
							<linearGradient id="ar" x1="0" y1="0" x2="0" y2="1">
								<stop offset="0" stopColor={C.coral} stopOpacity={0.28} />
								<stop offset="1" stopColor={C.coral} stopOpacity={0} />
							</linearGradient>
						</defs>
						{[0, 1, 2, 3, 4].map((i) => {
							const y = py1 - ((py1 - py0) * i) / 4.5;
							return (
								<g key={i}>
									<line x1={px0} x2={px1} y1={y} y2={y} stroke="#EFEFF2" strokeWidth={2} />
									<text x={px0 - 14} y={y + 7} textAnchor="end" fontFamily={MONO} fontSize={19} fill="#A5A5AC">{i === 0 ? '0' : `${i}M`}</text>
								</g>
							);
						})}
						<polyline points={grey((u) => 0.1 * Math.pow(u, 1.4))} fill="none" stroke="#C9C9D0" strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" />
						<polyline points={grey((u) => 0.05 * u)} fill="none" stroke="#DADAE0" strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" />
						{pe > 0.001 ? (
							<>
								<polygon points={`${px0},${py1} ${pts.join(' ')} ${endX},${py1}`} fill="url(#ar)" />
								<polyline points={pts.join(' ')} fill="none" stroke={C.coral} strokeWidth={8} strokeLinecap="round" strokeLinejoin="round" />
								<circle cx={endX} cy={endY} r={22} fill={C.coral} opacity={0.22} />
								<circle cx={endX} cy={endY} r={11} fill={C.coral} stroke="#fff" strokeWidth={4} />
							</>
						) : null}
						<text x={px0} y={py1 + 46} fontFamily={SANS} fontSize={21} fill="#A5A5AC">запуск</text>
						<text x={px1} y={py1 + 46} textAnchor="end" fontFamily={SANS} fontSize={21} fill="#A5A5AC">сейчас</text>
					</svg>
					{pop(t, 33.3, 0.35) > 0 ? (
						<div style={{position: 'absolute', left: endX - 130, top: endY - 92, transform: `scale(${pop(t, 33.3, 0.35)})`, transformOrigin: '100% 100%', background: C.coral, color: '#fff', borderRadius: 18, padding: '8px 18px', fontFamily: SANS, fontSize: 30, fontWeight: 900}}>4,1M</div>
					) : null}
				</div>
			) : null}
			{/* crab cheers below the chart */}
			{pop(t, 33.4, 0.4) > 0 ? <CrabRig x={250} y={1560} u={15} s={pop(t, 33.4, 0.4)} eyes="happy" arms={['up', 'up']} sq={wob(t, 33.4, 0.18)} /> : null}
			<Confetti x={540} y={420} at={33.44} />
		</Scene>
	);
};

/* ================= COMMENTS · «поиск» 34.06–35.74 ================= */
const CM = [
	{n: 'dima.edit', c: '#F59E0B', txt: 'поиск', l: 12, tm: '3 мин'},
	{n: 'lena.ai', c: '#8B5CF6', txt: 'поиск', l: 9, tm: '4 мин'},
	{n: 'kirill_dev', c: '#10B981', txt: 'поиск, жду', l: 6, tm: '6 мин'},
	{n: 'anya.reels', c: '#3B82F6', txt: 'поиск', l: 4, tm: '7 мин'},
];
const Avatar: React.FC<{s: number; c: string; letter: string}> = ({s, c, letter}) => (
	<div style={{width: s, height: s, borderRadius: s / 2, background: c, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontWeight: 800, fontSize: s * 0.42, flexShrink: 0}}>{letter}</div>
);
const CommentRow: React.FC<{n: string; c: string; txt: string; l: number; tm: string; heart?: number; me?: boolean}> = ({n, c, txt, l, tm, heart = 0, me}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 20, height: 112, padding: '0 36px'}}>
		<Avatar s={64} c={c} letter={n[0].toUpperCase()} />
		<div style={{flex: 1}}>
			<div style={{fontFamily: SANS, fontSize: 23, fontWeight: 700, color: '#3a3a40'}}>
				{n} <span style={{fontWeight: 500, color: '#A0A0A7', marginLeft: 8}}>{tm}</span>
			</div>
			<div style={{fontFamily: SANS, fontSize: 31, fontWeight: me ? 800 : 500, color: C.ink, marginTop: 4}}>{txt}</div>
		</div>
		<div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2}}>
			<div style={{transform: `scale(${heart > 0 ? heart : 1})`}}>
				<HeartIcon s={30} fill={heart > 0 ? '#F0405B' : 'none'} stroke={heart > 0 ? '#F0405B' : '#A0A0A7'} />
			</div>
			<div style={{fontFamily: SANS, fontSize: 18, color: '#A0A0A7'}}>{l}</div>
		</div>
	</div>
);

export const Comments = () => {
	const t = useT();
	const X = 90, Y = 560, W = 900, H = 840;
	const word = 'поиск';
	const nT = t < 34.5 ? 0 : Math.min(5, Math.ceil((5 * (t - 34.5)) / 0.34));
	const sent = t >= 35.03;
	const shift = 112 * k(t, 35.04, 35.3, 0, 1, EO);
	const newP = k(t, 35.04, 35.3, 0, 1, EO);
	const heart = pop(t, 35.3, 0.35, 2.4);
	const cx = kf(t, [[34.6, 1020], [34.95, X + 780]]);
	const cy = kf(t, [[34.6, 1640], [34.95, Y + H - 66]]);
	const wave = Math.sin(t * 14) > 0 ? 'up' : 'mid';
	return (
		<Scene id="cm" from={34.06} to={35.74} enter="whipLeft" dIn={0.3} exit="blur" dOut={0.26}>
			<DotGrid cy={1000} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Напиши@34.08')}, {size: 86, words: ws('«поиск»@34.46 в@34.86 комментариях@34.94', {0: {c: C.coral, u: 'brush'}})}]} />
			<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 38, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15), 0 10px 28px rgba(10,10,20,.06)', overflow: 'hidden'}}>
				<div style={{position: 'absolute', left: W / 2 - 40, top: 16, width: 80, height: 8, borderRadius: 4, background: '#D9D9DE'}} />
				<div style={{position: 'absolute', left: 0, right: 0, top: 42, textAlign: 'center', fontFamily: SANS, fontSize: 30, fontWeight: 800, color: C.ink}}>Комментарии</div>
				<div style={{position: 'absolute', left: 0, right: 0, top: 104, height: 2, background: '#F0F0F3'}} />
				<div style={{position: 'absolute', left: 0, right: 0, top: 112, height: H - 112 - 124, overflow: 'hidden'}}>
					{newP > 0 ? (
						<div style={{position: 'absolute', left: 0, right: 0, top: 6 + (newP - 1) * 40, opacity: newP, background: `rgba(251,234,227,${(1 - k(t, 35.5, 35.74)).toFixed(2)})`}}>
							<CommentRow n="ты" c={C.coral} txt="поиск" l={heart > 0 ? 1 : 0} tm="сейчас" heart={heart} me />
						</div>
					) : null}
					{CM.map((cm, i) => (
						<div key={i} style={{position: 'absolute', left: 0, right: 0, top: 6 + i * 112 + shift}}>
							<CommentRow {...cm} />
						</div>
					))}
				</div>
				<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 124, borderTop: '2px solid #F0F0F3', display: 'flex', alignItems: 'center', gap: 18, padding: '0 30px'}}>
					<Avatar s={60} c={C.coral} letter="Т" />
					<div style={{flex: 1, height: 74, borderRadius: 37, background: '#F3F3F6', display: 'flex', alignItems: 'center', paddingLeft: 28, fontFamily: SANS, fontSize: 30, fontWeight: 600, color: C.ink}}>
						{!sent && nT > 0 ? (
							<>
								{word.slice(0, nT)}
								<span style={{display: 'inline-block', width: 3, height: 34, background: C.coral, marginLeft: 3}} />
							</>
						) : (
							<span style={{color: '#A0A0A7', fontWeight: 500}}>Добавьте комментарий…</span>
						)}
					</div>
					<div style={{width: 74, height: 74, borderRadius: 37, background: nT > 0 && !sent ? C.coral : '#E6E6EA', display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${t > 34.98 && t < 35.1 ? 0.88 : 1})`}}>
						<svg width={34} height={34} viewBox="0 0 24 24"><path d="M12 19V5m0 0l-6 6m6-6l6 6" fill="none" stroke="#fff" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" /></svg>
					</div>
				</div>
			</div>
			<CrabRig x={250} y={1600} u={15} s={pop(t, 34.25, 0.4)} eyes={t > 35.3 ? 'happy' : 'up'} arms={['mid', wave]} sq={wob(t, 35.3, 0.15)} />
			<Cursor x={cx} y={cy} clicks={[35.0]} op={k(t, 34.6, 34.72) * (1 - k(t, 35.35, 35.5))} />
		</Scene>
	);
};

/* ================= DM · one-line install 35.47–38.34 ================= */
export const DM = () => {
	const t = useT();
	const X = 90, Y = 590, W = 900, H = 640;
	const b = (at: number) => pop(t, at, 0.4, 1.4);
	const glow = k(t, 36.88, 37.1);
	const chip = pop(t, 36.92, 0.38);
	// courier crab runs in with an envelope, posts it, then celebrates
	const crabX = kf(t, [[35.47, 1200], [35.9, 640]], (x) => x);
	const running = t < 35.9;
	const envF = k(t, 36.0, 36.28, 0, 1, EIO);
	const bubble = (at: number, top: number, child: React.ReactNode) => {
		const p = b(at);
		if (p <= 0) return null;
		return (
			<div style={{position: 'absolute', left: 40, top, transform: `scale(${Math.min(1.03, 0.75 + 0.25 * p)})`, transformOrigin: '0% 100%', opacity: c01(p * 2), filter: p < 0.9 ? `blur(${((1 - p) * 8).toFixed(2)}px)` : undefined}}>
				{child}
			</div>
		);
	};
	const hump = (at: number) => (t > at && t < at + 0.36 ? Math.sin((Math.PI * (t - at)) / 0.36) : 0);
	return (
		<Scene id="dm" from={35.47} to={38.34} enter="blur" dIn={0.3} drift={0.03}>
			<DotGrid cy={1000} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Пришлю@35.54 скилл@35.86')}, {size: 80, words: ws('и@36.18 установку@36.30 в@36.78 одну@36.88 строку@37.04', {2: {c: C.coral}, 3: {c: C.coral}, 4: {c: C.coral, u: 'brush'}})}]} />
			<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 38, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15), 0 10px 28px rgba(10,10,20,.06)'}}>
				<div style={{position: 'absolute', left: 36, top: 26, display: 'flex', alignItems: 'center', gap: 20}}>
					<div style={{width: 72, height: 72, borderRadius: 36, background: C.coralSoft, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
						<Crab u={4.4} outline={false} shadow={false} />
					</div>
					<div>
						<div style={{fontFamily: SANS, fontSize: 29, fontWeight: 800, color: C.ink}}>Скиллы для Claude</div>
						<div style={{fontFamily: SANS, fontSize: 21, color: C.green, marginTop: 2}}>в сети</div>
					</div>
				</div>
				<div style={{position: 'absolute', left: 0, right: 0, top: 122, height: 2, background: '#F0F0F3'}} />
				{bubble(35.62, 160, <div style={{background: '#F1F1F4', borderRadius: '28px 28px 28px 8px', padding: '18px 28px', fontFamily: SANS, fontSize: 31, fontWeight: 500, color: C.ink}}>Держи, как обещал ↓</div>)}
				{bubble(
					35.92,
					272,
					<div style={{background: '#fff', border: '1.5px solid #ECECF0', boxShadow: '0 10px 26px rgba(10,10,20,.08)', borderRadius: '28px 28px 28px 8px', padding: '20px 30px 20px 20px', display: 'flex', alignItems: 'center', gap: 20}}>
						<div style={{width: 86, height: 86, borderRadius: 22, background: C.coralSoft, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
							<MagPix u={7} />
						</div>
						<div>
							<div style={{fontFamily: MONO, fontSize: 32, fontWeight: 800, color: C.ink}}>find-skills</div>
							<div style={{fontFamily: SANS, fontSize: 22, color: C.grey, marginTop: 4}}>скилл для Claude · 4,1M установок</div>
						</div>
					</div>,
				)}
				{bubble(
					36.3,
					430,
					<div style={{position: 'relative', background: '#18181B', borderRadius: '24px 24px 24px 8px', padding: '24px 28px', display: 'flex', alignItems: 'center', gap: 22, boxShadow: glow > 0 ? `0 0 0 ${(4 * glow).toFixed(1)}px ${C.coral}, 0 0 50px rgba(217,119,87,${(0.45 * glow).toFixed(2)})` : '0 14px 30px rgba(10,10,20,.18)'}}>
						<div style={{fontFamily: MONO, fontSize: 27, color: '#E8E8EC', whiteSpace: 'pre', display: 'flex', alignItems: 'center'}}>
							<span style={{color: '#7A7A82'}}>$ </span>npx skills add{' '}
							<span style={{display: 'inline-block', background: '#2E2E34', borderRadius: 8, padding: '0 8px', margin: '0 6px'}}>
								<span style={{filter: 'blur(7px)', color: '#cfcfd6'}}>xxxxxxx/xxxxx</span>
							</span>
							<span style={{color: C.coral}}>find-skills</span>
						</div>
						<svg width={34} height={34} viewBox="0 0 24 24">
							<rect x={8} y={8} width={12} height={12} rx={3} fill="none" stroke="#9A9AA2" strokeWidth={2} />
							<path d="M16 5.5V5a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h.5" fill="none" stroke="#9A9AA2" strokeWidth={2} />
						</svg>
						{chip > 0 ? (
							<div style={{position: 'absolute', right: -18, top: -30, transform: `scale(${chip}) rotate(4deg)`, background: C.coral, color: '#fff', borderRadius: 16, padding: '6px 16px', fontFamily: SANS, fontSize: 24, fontWeight: 900}}>1 строка</div>
						) : null}
					</div>,
				)}
				{t > 37.3 ? <div style={{position: 'absolute', left: 44, top: 560, fontFamily: SANS, fontSize: 20, color: '#A0A0A7', opacity: k(t, 37.3, 37.5)}}>только что</div> : null}
			</div>
			{/* envelope flies from the crab into the chat */}
			{envF < 1 ? (
				<div style={{position: 'absolute', left: mix(crabX - 70, 200, envF), top: mix(1300, 760, envF) - Math.sin(Math.PI * envF) * 160, transform: `scale(${mix(1, 0.5, envF)}) rotate(${envF * 30 - 8}deg)`, opacity: 1 - c01((envF - 0.8) * 5)}}>
					<Envelope w={140} />
				</div>
			) : null}
			<CrabRig x={crabX} y={1560 - (hump(37.15) + hump(37.6)) * 40} u={17} eyes={t > 36.9 ? 'happy' : running ? 'left' : 'up'} walk={running} arms={t < 36.0 ? ['up', 'up'] : t > 36.9 ? ['up', 'up'] : ['mid', 'mid']} sq={wob(t, 35.9, 0.15) + wob(t, 37.51, 0.15) + wob(t, 37.96, 0.15)} />
			<Sparkle x={930} y={1000} at={36.95} />
			<Sparkle x={150} y={1010} at={37.02} s={26} color={C.coral} />
		</Scene>
	);
};
