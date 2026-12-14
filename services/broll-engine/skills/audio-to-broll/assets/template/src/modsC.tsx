import React from 'react';
import {
	Scene, DotGrid, Caption, ws, C, SANS, MONO, useT, k, pop, mix, kf, EO, EIO, c01, wob,
	CrabRig, Crab, Win, Sparkle, Cursor, HeartIcon, Asterisk, Tile,
} from './ui';
import {Envelope} from './parts';
import {Sticker, NumBadge, GhPill, Typed, TextWall, TermHead, tl, Dot, InputBox, Curtains, ModTitleBadge} from './widgets';
import {ClawdAct} from './acts';
import {ModIcon, FileIcon} from './logos';
import {CAP, MODS} from './modsA';

/* ================= M10 · Replay Theater title (curtains) 40.55–43.25 ================= */
export const M10 = () => {
	const t = useT();
	const open = k(t, 40.85, 41.5, 0, 0.86, EIO);
	return (
		<Scene id="m10" from={40.55} to={43.25} enter="blur" dIn={0.25} exit="zoom" dOut={0.3} drift={0.02}>
			<DotGrid cy={1000} />
			<div style={{position: 'absolute', left: 540 - 520, top: 380, width: 1040, height: 1500, background: 'radial-gradient(ellipse 50% 60% at 50% 30%, rgba(255,214,140,.35), rgba(255,214,140,0) 70%)', opacity: open}} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Третий@40.74')}]} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 410, display: 'flex', justifyContent: 'center'}}><ModTitleBadge n={3} kind="replay" p={pop(t, 41.0, 0.4, 2)} p2={pop(t, 41.3, 0.45, 2)} /></div>
			<Typed text="Replay Theater" a={41.26} b={42.0} size={100} top={670} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 860, display: 'flex', justifyContent: 'center', transform: `scale(${pop(t, 42.3, 0.4)})`}}>
				<GhPill repo="anthropics/claude-code-playground" anth />
			</div>
			<div style={{position: 'absolute', left: 120, right: 120, top: 1580, height: 26, borderRadius: 13, background: '#E9DCC8'}} />
			<ClawdAct act="clap" x={540} y={1590} u={26} at={42.62} />
			<Sparkle x={300} y={1300} at={42.7} />
			<Sparkle x={780} y={1280} at={42.78} color={C.coral} />
			<Curtains open={open} />
		</Scene>
	);
};

/* ================= M11 · replay strip + pane 43.10–49.70 ================= */
type DL = ['ctx' | 'del' | 'add' | 'gap', string];
const STEPS: {file: string; plus: number; minus: number; lines: DL[]}[] = [
	{file: 'components/Hero.tsx', plus: 3, minus: 2, lines: [['ctx', '12  <section className="hero">'], ['del', '13  <h1>Лучший сервис</h1>'], ['add', '13  <h1>Запуск за 5 минут</h1>'], ['del', '14  <p>Мы делаем всё</p>'], ['add', '14  <p>Без кода и без боли</p>'], ['add', '15  <Button>Попробовать</Button>'], ['gap', '⋯']]},
	{file: 'src/styles.css', plus: 3, minus: 1, lines: [['ctx', '40  .hero {'], ['del', '41    padding: 24px;'], ['add', '41    padding: 64px 24px;'], ['add', '42    background: #FFF5F0;'], ['add', '43    border-radius: 32px;'], ['ctx', '44  }'], ['gap', '⋯']]},
	{file: 'components/Pricing.tsx', plus: 2, minus: 1, lines: [['ctx', ' 8  <Plan name="Pro"'], ['del', ' 9    price="$29" />'], ['add', ' 9    price="$19"'], ['add', '10    badge="хит" />'], ['ctx', '11  <Plan name="Team"'], ['gap', '… 3 more lines']]},
];
export const DiffBlock: React.FC<{lines: DL[]; hlDel: number; hlAdd: number; font?: string; size?: number}> = ({lines, hlDel, hlAdd, font = MONO, size = 23}) => (
	<div style={{display: 'flex', flexDirection: 'column', gap: 4}}>
		{lines.map(([kind, txt], i) => {
			const bg = kind === 'del' ? `rgba(229,72,77,${(0.16 + 0.22 * hlDel).toFixed(2)})` : kind === 'add' ? `rgba(34,197,94,${(0.15 + 0.22 * hlAdd).toFixed(2)})` : 'transparent';
			const col = kind === 'del' ? '#FF9A9D' : kind === 'add' ? '#7EE8A8' : kind === 'gap' ? '#6A6A72' : '#B8B8C0';
			const sign = kind === 'del' ? '−' : kind === 'add' ? '+' : ' ';
			return (
				<div key={i} style={{position: 'relative', borderRadius: 8, background: bg, padding: '6px 14px', fontFamily: font, fontSize: size, color: col, whiteSpace: 'pre-wrap', lineHeight: 1.35, boxShadow: kind === 'add' && hlAdd > 0.3 ? `0 0 ${18 * hlAdd}px rgba(34,197,94,.45)` : kind === 'del' && hlDel > 0.3 ? `0 0 ${18 * hlDel}px rgba(229,72,77,.45)` : undefined}}>
					<span style={{fontFamily: MONO, opacity: 0.8}}>{sign} </span>{txt}
					{kind === 'del' && hlDel > 0 ? <div style={{position: 'absolute', left: 40, top: '52%', height: 3, width: `${hlDel * 80}%`, background: '#FF6B70', borderRadius: 2}} /> : null}
				</div>
			);
		})}
	</div>
);
export const ReplayPane: React.FC<{step: number; total: number; file: string; plus: number; minus: number; children: React.ReactNode; tool?: string}> = ({step, total, file, plus, minus, children, tool = 'Edit'}) => (
	<div style={{position: 'absolute', inset: 0, background: '#18181B', padding: '24px 28px', boxSizing: 'border-box'}}>
		<div style={{display: 'flex', alignItems: 'center', gap: 14}}>
			<ModIcon kind="replay" s={46} />
			<div style={{fontFamily: SANS, fontSize: 28, fontWeight: 800, color: '#fff'}}>Replay Theater</div>
			<div style={{marginLeft: 'auto', ...tl(21, '#C9C9CF')}}>step <b style={{color: C.coral}}>{step}</b> of {total}</div>
		</div>
		<div style={{display: 'flex', gap: 10, marginTop: 18}}>
			{Array.from({length: total}).map((_, i) => (
				<div key={i} style={{width: 54, height: 44, borderRadius: 10, background: i + 1 === step ? C.coral : '#2C2C31', color: i + 1 === step ? '#fff' : '#8A8A92', fontFamily: MONO, fontSize: 20, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{i + 1}</div>
			))}
		</div>
		<div style={{display: 'flex', alignItems: 'center', gap: 12, marginTop: 20, ...tl(22, '#EDEDF0')}}>
			<FileIcon name={file} s={30} />
			<b>{file}</b>
			<span style={{color: '#8A8A92'}}>· {tool} ·</span>
			<span style={{color: '#7EE8A8'}}>+{plus}</span>
			<span style={{color: '#FF9A9D'}}>−{minus}</span>
		</div>
		<div style={{marginTop: 18}}>{children}</div>
	</div>
);
export const M11 = () => {
	const t = useT();
	const WX = 60, WY = 500, WW = 960, WH = 1000;
	const stripP = pop(t, 44.4, 0.42);
	const paneIn = k(t, 46.0, 46.35, 0, 1, EO);
	const step = t < 47.02 ? 1 : t < 47.52 ? 2 : 3;
	const S = STEPS[step - 1];
	const hlDel = k(t, 48.06, 48.3) * (1 - k(t, 48.8, 49.0) * 0.4);
	const hlAdd = k(t, 48.88, 49.1);
	const btnY = WY + 60 + 880;
	const cur = {
		x: kf(t, [[45.4, 1000], [45.88, 905], [46.3, 905], [46.95, 560], [47.45, 560], [49.5, 560]]),
		y: kf(t, [[45.4, 1700], [45.88, WY + 60 + 712], [46.3, WY + 60 + 712], [46.95, btnY], [47.45, btnY], [49.5, btnY]]),
	};
	return (
		<Scene id="m11" from={43.1} to={49.7} enter="zoom" dIn={0.3} exit="blur" dOut={0.25} drift={0.012}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={45.72} lines={[{size: 46, weight: 500, color: C.lead, words: ws('После@43.20 завершения@43.42 задачи@43.94')}, {size: 78, words: ws('появляется@44.40')}, {size: 78, words: ws('кнопка@44.86 повтора@45.24', {1: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP} out={47.84} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Нажимаешь@45.78 и@46.30 разбираешь@46.48')}, {size: 88, words: ws('каждую@46.96 правку@47.38')}]} />
			<Caption y={CAP} lines={[{size: 84, words: ws('что@47.90 удалено@48.06', {1: {c: C.red}})}, {size: 84, words: ws('и@48.50 что@48.72 добавлено@48.88', {2: {c: C.green, u: 'brush'}})}]} />
			<Win x={WX} y={WY} w={WW} h={WH} dark title="Claude Code — ~/landing">
				<TermHead />
				<div style={{position: 'absolute', left: 30, right: 30, top: 140}}>
					<div style={tl()}><Dot c={C.coral} /><b style={{color: '#fff'}}>Update</b>(components/Hero.tsx)</div>
					<div style={tl(22, '#9A9AA2')}>{'  ⎿ +3 −2'}</div>
					<div style={tl()}><Dot c={C.coral} /><b style={{color: '#fff'}}>Update</b>(src/styles.css)</div>
					<div style={tl(22, '#9A9AA2')}>{'  ⎿ +3 −1'}</div>
					<div style={tl()}><Dot c={C.coral} /><b style={{color: '#fff'}}>Update</b>(components/Pricing.tsx)</div>
					{t > 43.42 ? <div style={{...tl(), opacity: k(t, 43.42, 43.62)}}><Dot c={'#3DD68C'} />Готово · <b style={{color: '#fff'}}>5 правок</b> в 3 файлах</div> : null}
				</div>
				{stripP > 0 ? (
					<div style={{position: 'absolute', left: 30, right: 30, top: 690, height: 66, borderRadius: 14, background: '#26262B', border: `2px solid ${C.coral}`, boxShadow: `0 0 ${30 + 10 * Math.sin(t * 8)}px rgba(217,119,87,.4)`, display: 'flex', alignItems: 'center', gap: 14, padding: '0 10px 0 20px', ...tl(22, '#EDEDF0'), transform: `scale(${stripP})`, transformOrigin: '50% 100%'}}>
						<span style={{color: C.coral}}>▶</span> Replay: <b>5 edits</b> <span style={{color: '#8A8A92'}}>(press r)</span>
						<div style={{marginLeft: 'auto', background: C.coral, color: '#fff', borderRadius: 10, padding: '0 22px', lineHeight: '46px', fontWeight: 800, transform: `scale(${t > 45.86 && t < 45.98 ? 0.9 : 1})`}}>Replay</div>
					</div>
				) : null}
				<InputBox y={780} />
				{paneIn > 0 ? (
					<div style={{position: 'absolute', left: 0, right: 0, top: 0, bottom: 0, transform: `translateY(${(1 - paneIn) * 900}px)`}}>
						<ReplayPane step={step} total={5} file={S.file} plus={S.plus} minus={S.minus}>
							<div key={step} style={{opacity: k(t, step === 1 ? 46.2 : step === 2 ? 47.02 : 47.52, (step === 1 ? 46.2 : step === 2 ? 47.02 : 47.52) + 0.2)}}>
								<DiffBlock lines={S.lines} hlDel={hlDel} hlAdd={hlAdd} />
							</div>
						</ReplayPane>
						<div style={{position: 'absolute', left: 28, right: 28, bottom: 30, display: 'flex', gap: 16}}>
							{['◀ Prev', 'Next ▶', 'Close'].map((b, i) => (
								<div key={b} style={{flex: i === 1 ? 1.3 : 1, height: 70, borderRadius: 16, background: i === 1 ? C.coral : '#2C2C31', color: '#fff', fontFamily: SANS, fontSize: 26, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${i === 1 && ((t > 46.98 && t < 47.1) || (t > 47.48 && t < 47.6)) ? 0.92 : 1})`}}>{b}</div>
							))}
						</div>
					</div>
				) : null}
			</Win>
			<Cursor x={cur.x} y={cur.y} clicks={[45.9, 47.0, 47.5]} op={k(t, 45.4, 45.55) * (1 - k(t, 47.8, 48.0))} />
			<ClawdAct act="inspect" x={200} y={1760} u={16} at={46.48} />
		</Scene>
	);
};

/* ================= M12 · no need to re-read: the wall crumbles 49.55–51.45 ================= */
export const M12 = () => {
	const t = useT();
	const bx = kf(t, [[50.85, -220], [51.45, 760]], (x) => x);
	return (
		<Scene id="m12" from={49.55} to={51.45} enter="blur" dIn={0.25} exit="blur" dOut={0.22} drift={0.02}>
			<DotGrid cy={1000} />
			<TextWall y0={520} build={[49.5, 50.15]} crumble={50.8} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Всю@49.66 переписку@49.84 перечитывать@50.30')}, {size: 120, words: ws('не@50.80 нужно@50.94', {0: {c: C.green}, 1: {c: C.green, u: 'scribble'}})}]} />
			<ClawdAct act="sweep" x={bx} y={1740} u={24} at={50.85} walk />
		</Scene>
	);
};

/* ================= M13 · even article drafts 51.30–55.20 ================= */
const ARTICLE: DL[] = [
	['ctx', '## Моды в Claude Code'],
	['del', 'Моды позволяют много чего настроить.'],
	['add', 'Моды показывают, что делает Claude,'],
	['add', 'прямо в интерфейсе — без стены текста.'],
	['ctx', 'Вот три мода, которые я поставил первыми…'],
];
export const M13 = () => {
	const t = useT();
	const art = k(t, 53.22, 53.5, 0, 1, EIO);
	const both = k(t, 54.24, 54.5, 0, 1, EO);
	return (
		<Scene id="m13" from={51.3} to={55.2} enter="blur" dIn={0.25} exit="whipLeft" dOut={0.3} drift={0.015}>
			<DotGrid cy={1000} />
			<Caption y={CAP} out={54.06} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Причём@51.40 так@51.70 можно@51.86 разобрать@52.16')}, {size: 78, words: ws('даже@52.58 правки@52.78')}, {size: 78, words: ws('в@53.12 черновике@53.22 статьи@53.64', {1: {c: C.coral}, 2: {c: C.coral, u: 'brush'}})}]} />
			<Caption y={CAP + 60} lines={[{size: 88, words: ws('а@54.24 не@54.34 только@54.42 в@54.64 коде@54.76', {4: {c: C.coral}})}]} />
			{/* code / article toggle */}
			<div style={{position: 'absolute', left: 0, right: 0, top: 520, display: 'flex', justifyContent: 'center'}}>
				<div style={{position: 'relative', display: 'flex', background: '#EFEFF3', borderRadius: 40, padding: 8, gap: 0}}>
					<div style={{position: 'absolute', top: 8, left: 8 + art * 250, width: 250, height: 70, borderRadius: 35, background: C.coral, boxShadow: '0 8px 20px rgba(217,119,87,.35)'}} />
					{['</> код', '✎ статья'].map((l, i) => (
						<div key={l} style={{position: 'relative', width: 250, height: 70, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 28, fontWeight: 800, color: (i === 0 ? 1 - art : art) > 0.5 ? '#fff' : '#77777F'}}>{l}</div>
					))}
				</div>
			</div>
			{/* code replay (dims and slides back when the article appears) */}
			<div style={{position: 'absolute', left: 60, top: mix(640, 610, art), width: 960, height: mix(780, 300, art), borderRadius: 28, overflow: 'hidden', boxShadow: '0 30px 70px rgba(10,10,20,.25)', opacity: mix(1, 0.5 + 0.5 * both, art), transform: `scale(${mix(1, 0.94, art)})`}}>
				<ReplayPane step={1} total={5} file="components/Hero.tsx" plus={3} minus={2}>
					<DiffBlock lines={STEPS[0].lines} hlDel={0} hlAdd={both * 0.6} />
				</ReplayPane>
			</div>
			{art > 0 ? (
				<div style={{position: 'absolute', left: 60, top: mix(1500, 940, art), width: 960, height: 640, borderRadius: 28, overflow: 'hidden', boxShadow: '0 40px 80px rgba(10,10,20,.3)', opacity: art}}>
					<ReplayPane step={1} total={3} file="drafts/article.md" plus={2} minus={1}>
						<DiffBlock lines={ARTICLE} hlDel={k(t, 53.9, 54.2)} hlAdd={k(t, 54.0, 54.3)} font={SANS} size={27} />
					</ReplayPane>
				</div>
			) : null}
			<ClawdAct act="read" x={840} y={1780} u={16} at={53.64} glow="#A78BFA" />
		</Scene>
	);
};

/* ================= M14 · comments «панель» 55.00–56.70 ================= */
const CM = [
	{n: 'dima.edit', c: '#F59E0B', txt: 'панель', l: 14, tm: '2 мин'},
	{n: 'lena.ai', c: '#8B5CF6', txt: 'панель', l: 11, tm: '3 мин'},
	{n: 'kirill_dev', c: '#10B981', txt: 'панель, срочно', l: 7, tm: '5 мин'},
	{n: 'anya.reels', c: '#3B82F6', txt: 'панель', l: 4, tm: '6 мин'},
];
const Avatar: React.FC<{s: number; c: string; letter: string}> = ({s, c, letter}) => (
	<div style={{width: s, height: s, borderRadius: s / 2, background: c, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontWeight: 800, fontSize: s * 0.42, flexShrink: 0}}>{letter}</div>
);
const CommentRow: React.FC<{n: string; c: string; txt: string; l: number; tm: string; heart?: number; me?: boolean}> = ({n, c, txt, l, tm, heart = 0, me}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 20, height: 112, padding: '0 36px'}}>
		<Avatar s={64} c={c} letter={n[0].toUpperCase()} />
		<div style={{flex: 1}}>
			<div style={{fontFamily: SANS, fontSize: 23, fontWeight: 700, color: '#3a3a40'}}>{n} <span style={{fontWeight: 500, color: '#A0A0A7', marginLeft: 8}}>{tm}</span></div>
			<div style={{fontFamily: SANS, fontSize: 31, fontWeight: me ? 800 : 500, color: C.ink, marginTop: 4}}>{txt}</div>
		</div>
		<div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2}}>
			<div style={{transform: `scale(${heart > 0 ? heart : 1})`}}><HeartIcon s={30} fill={heart > 0 ? '#F0405B' : 'none'} stroke={heart > 0 ? '#F0405B' : '#A0A0A7'} /></div>
			<div style={{fontFamily: SANS, fontSize: 18, color: '#A0A0A7'}}>{l}</div>
		</div>
	</div>
);
export const M14 = () => {
	const t = useT();
	const X = 90, Y = 560, W = 900, H = 840;
	const word = 'панель';
	const nT = t < 55.6 ? 0 : Math.min(6, Math.ceil((6 * (t - 55.6)) / 0.36));
	const sent = t >= 56.12;
	const shift = 112 * k(t, 56.14, 56.4, 0, 1, EO);
	const newP = k(t, 56.14, 56.4, 0, 1, EO);
	const heart = pop(t, 56.38, 0.3, 2.4);
	return (
		<Scene id="m14" from={55.0} to={56.7} enter="whipLeft" dIn={0.3} exit="blur" dOut={0.22}>
			<DotGrid cy={1000} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Напиши@55.12')}, {size: 86, words: ws('«панель»@55.56 в@55.92 комментариях@56.06', {0: {c: C.coral, u: 'brush'}})}]} />
			<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 38, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15)', overflow: 'hidden'}}>
				<div style={{position: 'absolute', left: W / 2 - 40, top: 16, width: 80, height: 8, borderRadius: 4, background: '#D9D9DE'}} />
				<div style={{position: 'absolute', left: 0, right: 0, top: 42, textAlign: 'center', fontFamily: SANS, fontSize: 30, fontWeight: 800, color: C.ink}}>Комментарии</div>
				<div style={{position: 'absolute', left: 0, right: 0, top: 104, height: 2, background: '#F0F0F3'}} />
				<div style={{position: 'absolute', left: 0, right: 0, top: 112, height: H - 112 - 124, overflow: 'hidden'}}>
					{newP > 0 ? (
						<div style={{position: 'absolute', left: 0, right: 0, top: 6 + (newP - 1) * 40, opacity: newP, background: 'rgba(251,234,227,1)'}}>
							<CommentRow n="ты" c={C.coral} txt="панель" l={heart > 0 ? 1 : 0} tm="сейчас" heart={heart} me />
						</div>
					) : null}
					{CM.map((cm, i) => (
						<div key={i} style={{position: 'absolute', left: 0, right: 0, top: 6 + i * 112 + shift}}><CommentRow {...cm} /></div>
					))}
				</div>
				<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 124, borderTop: '2px solid #F0F0F3', display: 'flex', alignItems: 'center', gap: 18, padding: '0 30px'}}>
					<Avatar s={60} c={C.coral} letter="Т" />
					<div style={{flex: 1, height: 74, borderRadius: 37, background: '#F3F3F6', display: 'flex', alignItems: 'center', paddingLeft: 28, fontFamily: SANS, fontSize: 30, fontWeight: 600, color: C.ink}}>
						{!sent && nT > 0 ? (<>{word.slice(0, nT)}<span style={{display: 'inline-block', width: 3, height: 34, background: C.coral, marginLeft: 3}} /></>) : <span style={{color: '#A0A0A7', fontWeight: 500}}>Добавьте комментарий…</span>}
					</div>
					<div style={{width: 74, height: 74, borderRadius: 37, background: nT > 0 && !sent ? C.coral : '#E6E6EA', display: 'flex', alignItems: 'center', justifyContent: 'center', transform: `scale(${t > 56.06 && t < 56.18 ? 0.88 : 1})`}}>
						<svg width={34} height={34} viewBox="0 0 24 24"><path d="M12 19V5m0 0l-6 6m6-6l6 6" fill="none" stroke="#fff" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" /></svg>
					</div>
				</div>
			</div>
			<ClawdAct act="wave" x={240} y={1720} u={17} at={55.2} />
			<Cursor x={kf(t, [[55.65, 1020], [56.02, X + 780]])} y={kf(t, [[55.65, 1640], [56.02, Y + H - 66]])} clicks={[56.08]} op={k(t, 55.65, 55.78) * (1 - k(t, 56.4, 56.55))} />
		</Scene>
	);
};

/* ================= M15 · DM with three mods 56.55–59.60 ================= */
export const M15 = () => {
	const t = useT();
	const X = 90, Y = 560, W = 900, H = 700;
	const glow = k(t, 58.3, 58.5);
	const chip = pop(t, 58.32, 0.38);
	const crabX = kf(t, [[56.55, 1200], [56.95, 640]], (x) => x);
	const running = t < 56.95;
	const envF = k(t, 57.0, 57.28, 0, 1, EIO);
	const b = (at: number) => pop(t, at, 0.4, 1.4);
	const bubble = (at: number, top: number, child: React.ReactNode) => {
		const p = b(at);
		if (p <= 0) return null;
		return <div style={{position: 'absolute', left: 40, top, transform: `scale(${Math.min(1.03, 0.75 + 0.25 * p)})`, transformOrigin: '0% 100%', opacity: c01(p * 2), filter: p < 0.9 ? `blur(${((1 - p) * 8).toFixed(2)}px)` : undefined}}>{child}</div>;
	};
	const hump = (at: number) => (t > at && t < at + 0.36 ? Math.sin((Math.PI * (t - at)) / 0.36) : 0);
	return (
		<Scene id="m15" from={56.55} to={59.6} enter="blur" dIn={0.25} drift={0.03}>
			<DotGrid cy={1000} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Пришлю@56.62 три@57.04 мода@57.22', {1: {c: C.coral, b: 800}, 2: {c: C.coral, b: 800}})}, {size: 80, words: ws('и@57.52 установку@57.70 в@58.20 одну@58.30 строку@58.44', {2: {c: C.coral}, 3: {c: C.coral}, 4: {c: C.coral, u: 'brush'}})}]} />
			<div style={{position: 'absolute', left: X, top: Y, width: W, height: H, background: '#fff', borderRadius: 38, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15)'}}>
				<div style={{position: 'absolute', left: 36, top: 26, display: 'flex', alignItems: 'center', gap: 20}}>
					<div style={{width: 72, height: 72, borderRadius: 36, background: C.coralSoft, display: 'flex', alignItems: 'center', justifyContent: 'center'}}><Crab u={4.4} outline={false} shadow={false} /></div>
					<div>
						<div style={{fontFamily: SANS, fontSize: 29, fontWeight: 800, color: C.ink}}>Моды для Claude Code</div>
						<div style={{fontFamily: SANS, fontSize: 21, color: C.green, marginTop: 2}}>в сети</div>
					</div>
				</div>
				<div style={{position: 'absolute', left: 0, right: 0, top: 122, height: 2, background: '#F0F0F3'}} />
				{bubble(56.7, 150, <div style={{background: '#F1F1F4', borderRadius: '28px 28px 28px 8px', padding: '16px 28px', fontFamily: SANS, fontSize: 31, fontWeight: 500, color: C.ink}}>Держи, все три ↓</div>)}
				{bubble(57.04, 250, (
					<div style={{background: '#fff', border: '1.5px solid #ECECF0', boxShadow: '0 10px 26px rgba(10,10,20,.08)', borderRadius: '28px 28px 28px 8px', padding: '14px 26px', display: 'flex', flexDirection: 'column', gap: 8, width: 600}}>
						{MODS.map((m, i) => (
							<div key={m.n} style={{display: 'flex', alignItems: 'center', gap: 16, opacity: k(t, 57.04 + i * 0.1, 57.2 + i * 0.1), transform: `translateX(${(1 - k(t, 57.04 + i * 0.1, 57.24 + i * 0.1)) * -20}px)`}}>
								<ModIcon kind={m.kind} s={48} />
								<div style={{fontFamily: MONO, fontSize: 30, fontWeight: 800, color: C.ink}}>{m.n}</div>
							</div>
						))}
					</div>
				))}
				{bubble(57.7, 500, (
					<div style={{position: 'relative', background: '#18181B', borderRadius: '24px 24px 24px 8px', padding: '24px 28px', display: 'flex', alignItems: 'center', gap: 22, boxShadow: glow > 0 ? `0 0 0 ${(4 * glow).toFixed(1)}px ${C.coral}, 0 0 50px rgba(217,119,87,${(0.45 * glow).toFixed(2)})` : '0 14px 30px rgba(10,10,20,.18)'}}>
						<div style={{fontFamily: MONO, fontSize: 27, color: '#E8E8EC', whiteSpace: 'pre', display: 'flex', alignItems: 'center'}}>
							<span style={{color: '#7A7A82'}}>$ </span>claude plugin install{' '}
							<span style={{display: 'inline-block', background: '#2E2E34', borderRadius: 8, padding: '0 8px', marginLeft: 6}}><span style={{filter: 'blur(7px)', color: '#cfcfd6'}}>xxxxxxxxxxxx</span></span>
						</div>
						<svg width={34} height={34} viewBox="0 0 24 24"><rect x={8} y={8} width={12} height={12} rx={3} fill="none" stroke="#9A9AA2" strokeWidth={2} /><path d="M16 5.5V5a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h.5" fill="none" stroke="#9A9AA2" strokeWidth={2} /></svg>
						{chip > 0 ? <div style={{position: 'absolute', right: -18, top: -30, transform: `scale(${chip}) rotate(4deg)`, background: C.coral, color: '#fff', borderRadius: 16, padding: '6px 16px', fontFamily: SANS, fontSize: 24, fontWeight: 900}}>1 строка</div> : null}
					</div>
				))}
			</div>
			{envF < 1 ? (
				<div style={{position: 'absolute', left: mix(crabX - 70, 200, envF), top: mix(1360, 780, envF) - Math.sin(Math.PI * envF) * 160, transform: `scale(${mix(1, 0.5, envF)}) rotate(${envF * 30 - 8}deg)`, opacity: 1 - c01((envF - 0.8) * 5)}}>
					<Envelope w={140} />
				</div>
			) : null}
			<CrabRig x={crabX} y={1600 - (hump(58.5) + hump(58.95)) * 40} u={17} eyes={t > 58.3 ? 'happy' : running ? 'left' : 'up'} walk={running} arms={t < 57.0 ? ['up', 'up'] : t > 58.3 ? ['up', 'up'] : ['mid', 'mid']} sq={wob(t, 56.95, 0.15) + wob(t, 58.86, 0.15) + wob(t, 59.31, 0.15)} />
			<Sparkle x={930} y={1080} at={58.36} />
			<Sparkle x={150} y={1090} at={58.42} s={26} color={C.coral} />
		</Scene>
	);
};
