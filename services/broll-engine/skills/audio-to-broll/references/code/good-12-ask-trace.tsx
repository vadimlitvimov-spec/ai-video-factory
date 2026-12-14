// Сцены, которые владелец отметил хорошими 31.10 (проба 3, 10–25 с). Код для чтения: импорты ./kit/… как в папке ролика.
// EAsk: окно игры сжимается в файл и летит в поле ввода. FTrace: тёмный мир, краб-детектив, из темноты проявляются узлы вызовов.
import React from 'react';
import {Img, staticFile} from 'remotion';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, kf, pop, mix, EO, EIO, EI, c01, Win, Cursor, Check, wob} from './kit/ui';
import {ClawdAct} from './kit/acts';
import {Cam, rectAt, typed, Slap} from './kit/motion';
import {Flip} from './kit/real';
import {ClaudeHead, Asm} from './shared';

/* ---------- E. Файл и вопрос 14.8–20.35: окно игры сжимается в файл DXBALL.EXE и ложится в поле ввода Claude Code, ты печатаешь вопрос ---------- */
export const EAsk: React.FC = () => {
	const t = useT();
	const X = 50, W = 980, Y = 980, H = 540;
	const IN = {x: X + 30, y: Y + 60 + 190, w: W - 60, h: 250};
	const G0: [number, number, number, number] = [190, 470, 700, 700 * 0.75 + 60];
	const CHIP: [number, number, number, number] = [IN.x + 20, IN.y + 20, 340, 80];
	const shrink = rectAt(t, 15.14, 15.54, G0, CHIP, EIO);
	const grab = k(t, 15.04, 15.14, 0, 1, EO) * (1 - k(t, 15.2, 15.4));
	const dropped = t >= 15.54;
	const chipP = pop(t, 15.54, 0.35, 2);
	const meta = k(t, 16.08, 16.35, 0, 1, EO);
	const q = 'как DX-Ball считает панораму звука?';
	const qA = 17.56, qB = 19.0;
	const shown = typed(q, t, qA, qB);
	const sent = 19.86;
	const flash = Math.max(0, 1 - Math.abs(t - sent) / 0.22);
	const mk = k(t, 19.22, 19.55, 0, 1, EIO);
	const cx = kf(t, [[14.86, 980], [15.04, 560], [15.54, CHIP[0] + 170], [16.0, 940]]);
	const cy = kf(t, [[14.86, 1560], [15.04, 780], [15.54, CHIP[1] + 46], [16.0, 1560]]);
	const curOp = k(t, 14.86, 14.96) * (1 - k(t, 15.85, 16.0));
	const before = q.indexOf('панораму звука');
	const after = before + 'панораму звука'.length;
	const typedPart = (s: string) => {
		if (s.length <= before) return <>{s}</>;
		const mid = s.slice(before, Math.min(after, s.length));
		return (
			<>
				{s.slice(0, before)}
				<span style={{backgroundImage: 'linear-gradient(#FFE066, #FFE066)', backgroundRepeat: 'no-repeat', backgroundSize: `${mk * 100}% 100%`, color: mk > 0.5 ? '#111' : undefined, borderRadius: 6}}>{mid}</span>
				{s.length > after ? s.slice(after) : null}
			</>
		);
	};
	const sp = shrink.p;
	const chipInner = (
		<div style={{display: 'flex', alignItems: 'center', gap: 14, height: 80, padding: '0 24px 0 12px', borderRadius: 14, background: '#2E2F36', border: '2px solid #4A4B55', whiteSpace: 'nowrap'}}>
			<div style={{width: 58, height: 58, borderRadius: 8, overflow: 'hidden', flex: 'none'}}><Img src={staticFile('assets/dxball.jpg')} style={{width: '100%', height: '100%', objectFit: 'cover'}} /></div>
			<span style={{fontFamily: MONO, fontWeight: 800, fontSize: 34, color: '#fff'}}>DXBALL.EXE</span>
			{meta > 0 ? <span style={{fontFamily: SANS, fontWeight: 600, fontSize: 29, color: '#9EA3AE', opacity: meta, marginLeft: 6}}>· собран в 1996 · без исходников</span> : null}
		</div>
	);
	return (
		<Scene id="e" from={14.8} to={20.35} enter="blur" dIn={0.25}>
			<DotGrid />
			<Cam keys={[[14.8, 540, 980, 1.0], [15.25, 540, 1000, 1.0], [15.8, 540, Y + H / 2, 1.08], [20.35, 540, Y + H / 2 + 20, 1.1]]}>
				<Win x={X} y={Y} w={W} h={H} dark title="Claude Code — ~/dx-ball" glow={flash > 0 ? `rgba(217,119,87,${(0.6 * flash).toFixed(2)})` : undefined}>
					<ClaudeHead />
					<div style={{position: 'absolute', left: 30, top: 140, fontFamily: MONO, fontSize: 26, color: '#D4D4D9', whiteSpace: 'pre'}}>
						<span style={{color: '#3DD68C'}}>● </span>REA подключён · Hopper · Ghidra · IDA
					</div>
				</Win>
				<div style={{position: 'absolute', left: IN.x, top: IN.y, width: IN.w, height: IN.h, borderRadius: 18, border: `2.5px solid ${flash > 0 || (t > 15.3 && t < 15.7) ? C.coral : '#45454D'}`, background: '#202024', boxSizing: 'border-box'}}>
					{dropped && t < sent + 0.12 ? (
						<div style={{position: 'absolute', left: 20, top: 20, transform: `scale(${chipP})`, transformOrigin: '0 50%', opacity: 1 - k(t, sent, sent + 0.12)}}>{chipInner}</div>
					) : null}
					<div style={{position: 'absolute', left: 26, top: 140, fontFamily: MONO, fontSize: 35, color: '#F2F2F4', whiteSpace: 'pre', display: 'flex', alignItems: 'center'}}>
						<span style={{color: '#8A8A92'}}>{'> '}</span>
						{t < sent ? typedPart(shown) : null}
						{t < sent ? <span style={{display: 'inline-block', width: 16, height: 38, background: C.coral, marginLeft: 3, opacity: (t > qA && t < qB) || Math.floor(t * 2.4) % 2 === 0 ? 1 : 0}} /> : null}
					</div>
				</div>
				{/* окно игры: стоит над Claude Code, потом сжимается в файл и ложится в поле ввода */}
				{!dropped ? (
					<div style={{position: 'absolute', left: shrink.x, top: shrink.y, width: shrink.w, height: shrink.h, transform: `scale(${1 + 0.03 * grab})`}}>
						<div style={{position: 'absolute', inset: 0, opacity: 1 - c01((sp - 0.55) / 0.3)}}>
							<Win x={0} y={0} w={shrink.w} h={shrink.h} dark title={sp < 0.3 ? 'DX-Ball — DXBALL.EXE' : ''}>
								<Img src={staticFile('assets/dxball.jpg')} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
							</Win>
						</div>
						{sp > 0.55 ? <div style={{position: 'absolute', left: 0, top: 0, opacity: c01((sp - 0.55) / 0.3), transform: `scale(${shrink.w / CHIP[2]})`, transformOrigin: '0 0'}}>{chipInner}</div> : null}
					</div>
				) : null}
				<Cursor x={cx} y={cy} clicks={[15.06, 15.54]} op={curOp} />
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={17.0} lines={[{size: 46, weight: 500, color: C.lead, words: ws('Ты@14.94 указываешь@15.02 файл@15.54 уже@15.86', {2: {c: C.ink, b: 800}})}, {size: 80, words: ws('собранного@16.08 приложения@16.60', {0: {u: 'brush', uc: C.coral}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('и@17.20 спрашиваешь,@17.56 как@18.26 именно@18.38 работает@18.78')}, {size: 86, words: ws('конкретная@19.22 функция@19.78', {1: {c: C.coral, u: 'brush'}})}]} />
		</Scene>
	);
};

/* ---------- F. Агент прослеживает 20.2–25.8: тёмный мир, из темноты проявляются вызывающая и вызываемая функции и связи ---------- */
type NodeD = {x: number; y: number; w: number; head: string; tag: string; lines: [string, string, string, string?][]; col: string};
const NODES: NodeD[] = [
	{x: 150, y: 480, w: 780, head: '0x411F40', tag: 'удар по кирпичу', col: '#5AA9FF', lines: [['411F5B', 'ADD', 'EAX, 0x14', '20 + 30·tile_x'], ['411F5E', 'PUSH', 'EAX'], ['411F5F', 'CALL', '0x406400']]},
	{x: 90, y: 830, w: 900, head: '0x406400', tag: 'панорама звука', col: C.coral, lines: [['406409', 'MOV', 'EAX, [EBP+0x8]', 'x'], ['406415', 'FMUL', '[0x420068]', '1.5625'], ['40641E', 'FSUB', '[0x420070]', '500.0'], ['406430', 'CALL', '0x41678C']]},
	{x: 120, y: 1290, w: 640, head: '0x41678C', tag: '__ftol', col: '#7EE8A8', lines: [['', '', 'дробное число → целое']]},
];
const LH = 50;
const nodeH = (n: NodeD) => 92 + n.lines.length * LH + 22;
const Node: React.FC<{n: NodeD; op: number; lit: number; trace?: number; tagP?: number}> = ({n, op, lit, trace = -1, tagP = 1}) => (
	<div style={{position: 'absolute', left: n.x, top: n.y, width: n.w, height: nodeH(n), borderRadius: 22, background: '#171A21', border: `2px solid ${lit > 0 ? n.col : '#2E323C'}`, boxShadow: lit > 0 ? `0 0 ${60 * lit}px ${n.col}55, 0 30px 60px rgba(0,0,0,.5)` : '0 30px 60px rgba(0,0,0,.5)', opacity: op, transform: `scale(${0.92 + 0.08 * op})`, overflow: 'hidden'}}>
		<div style={{height: 74, display: 'flex', alignItems: 'center', gap: 18, padding: '0 24px', background: '#1F232C', borderBottom: '1.5px solid #2E323C'}}>
			<div style={{width: 14, height: 14, borderRadius: 7, background: n.col}} />
			<span style={{fontFamily: MONO, fontWeight: 800, fontSize: 30, color: '#fff'}}>{n.head}</span>
			<span style={{fontFamily: SANS, fontWeight: 700, fontSize: 30, color: n.col, opacity: tagP}}>{n.tag}</span>
		</div>
		<div style={{padding: '12px 24px'}}>
			{n.lines.map(([a, op2, arg, note], i) => (
				<div key={a + i} style={{height: LH, display: 'flex', alignItems: 'center', borderRadius: 10, padding: '0 10px', background: trace >= i && trace < i + 1 ? 'rgba(255,210,122,.18)' : 'transparent', boxShadow: trace >= i && trace < i + 1 ? 'inset 5px 0 0 #FFD27A' : undefined}}>
					{a ? <Asm a={a} op={op2} arg={arg} note={note} size={27} /> : <span style={{fontFamily: SANS, fontSize: 30, fontWeight: 600, color: '#AEB4C2'}}>{arg}</span>}
				</div>
			))}
		</div>
	</div>
);
export const FTrace: React.FC = () => {
	const t = useT();
	const [n1, n2, n3] = NODES;
	const op1 = k(t, 23.4, 23.7, 0, 1, EO);
	const op3 = k(t, 24.0, 24.3, 0, 1, EO);
	const trace = t < 21.84 ? -1 : t < 23.2 ? (t - 21.84) / 0.32 : -1;
	const e1 = k(t, 23.62, 23.95, 0, 1, EIO);
	const e2 = k(t, 24.22, 24.55, 0, 1, EIO);
	const link = k(t, 25.04, 25.3);
	const lit2 = k(t, 21.84, 22.0);
	const lens = kf(t, [[20.7, 1080], [21.84, 900], [23.3, 900], [23.5, 560], [23.95, 560], [24.1, 1360], [24.9, 1360], [25.3, 980]]);
	const ex = (n: NodeD) => n.x + n.w / 2;
	const edge = (y1: number, y2: number, p: number, x: number) => (
		<g>
			<path d={`M${x} ${y1} L${x} ${mix(y1, y2, p)}`} stroke={link > 0 ? '#FFD27A' : '#59606E'} strokeWidth={link > 0 ? 7 : 5} strokeLinecap="round" />
			{p > 0.95 ? <path d={`M${x - 16} ${y2 - 18} L${x} ${y2} L${x + 16} ${y2 - 18}`} fill="none" stroke={link > 0 ? '#FFD27A' : '#59606E'} strokeWidth={link > 0 ? 7 : 5} strokeLinecap="round" strokeLinejoin="round" /> : null}
			{link > 0 ? [0, 1].map((i) => {
				const ph = ((t - 25.04) * 1.8 + i / 2) % 1;
				return <circle key={i} cx={x} cy={mix(y1, y2, ph)} r={10} fill="#FFD27A" opacity={Math.sin(Math.PI * ph)} />;
			}) : null}
		</g>
	);
	return (
		<Scene id="f" from={20.2} to={25.8} enter="iris" dIn={0.4} origin={[540, 1300]} exit="blur" dOut={0.3}>
			<div style={{position: 'absolute', inset: 0, background: '#0E0F13'}} />
			<div style={{position: 'absolute', inset: 0, backgroundImage: 'radial-gradient(circle, rgba(255,255,255,.07) 1.8px, transparent 2.3px)', backgroundSize: '27px 27px'}} />
			<Cam keys={[[20.2, 540, 1000, 1.1], [23.2, 540, 1000, 1.06], [23.6, 540, 980, 1.0], [25.8, 540, 980, 1.02]]}>
				{/* луч лупы: светлое пятно, которое идёт по коду */}
				<div style={{position: 'absolute', left: 540 - 520, top: lens - 300, width: 1040, height: 600, borderRadius: '50%', background: 'radial-gradient(ellipse, rgba(255,210,122,.16) 0%, rgba(255,210,122,0) 65%)', opacity: k(t, 20.7, 21.0)}} />
				<svg width={1080} height={1920} style={{position: 'absolute', left: 0, top: 0}}>
					{e1 > 0 ? edge(n1.y + nodeH(n1) + 6, n2.y - 8, e1, ex(n1)) : null}
					{e2 > 0 ? edge(n2.y + nodeH(n2) + 6, n3.y - 8, e2, ex(n3)) : null}
				</svg>
				{op1 > 0 ? <Node n={n1} op={op1} lit={op1 * (1 - 0.5 * k(t, 24.0, 24.3))} /> : null}
				<Node n={n2} op={1} lit={lit2} trace={trace} />
				{op3 > 0 ? <Node n={n3} op={op3} lit={op3} /> : null}
				{t >= 20.68 ? <ClawdAct act="inspect" x={895} y={1600} u={23} at={20.68} flip /> : null}
			</Cam>
			<Caption y={CAP} out={22.96} lines={[{size: 46, weight: 500, color: '#AEB4C2', words: ws('Агент@20.34 исследует@20.68 программу@21.16 и@21.68')}, {size: 78, color: '#fff', words: ws('прослеживает@21.84 её@22.42 логику@22.62', {2: {c: '#FFD27A', u: 'brush'}})}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: '#AEB4C2', words: ws('какие@23.18 части@23.40 кода@23.78 вызываются@24.00', {1: {c: '#5AA9FF', b: 800}, 2: {c: '#5AA9FF', b: 800}})}, {size: 84, color: '#fff', words: ws('и@24.64 как@24.88 они@25.04 связаны@25.26', {3: {c: '#FFD27A', u: 'brush'}})}]} />
		</Scene>
	);
};

/* ---------- G. Собрать похожую функцию 25.55–30.45: строки x86 переворачиваются в строки C, карточка становится файлом твоего проекта ---------- */
const ROWS: {asm: [string, string, string]; c: string}[] = [
	{asm: ['406409', 'MOV', 'EAX, [EBP+0x8]'], c: '    double pan = (double)x;'},
	{asm: ['406415', 'FMUL', '[0x420068]'], c: '    pan = pan * 1.5625;'},
	{asm: ['40641E', 'FSUB', '[0x420070]'], c: '    pan = pan - 500.0;'},
	{asm: ['406427', 'FMUL', '[0x4210A0]'], c: '    pan = pan * dxball_pan_scale;'},
	{asm: ['406430', 'CALL', '__ftol'], c: '    return (DxBallInt)pan;'},
];
const paintC = (s: string) => {
	const out: React.ReactNode[] = [];
	let last = 0;
	s.replace(/\b(double|return|DxBallInt)\b|(\d+\.\d+)|\b(dxball_[a-z_]+)\b/g, (m, kw, num, fn, off) => {
		if (off > last) out.push(s.slice(last, off));
		out.push(<span key={off} style={{color: kw ? '#8E44AD' : num ? '#C2410C' : '#2563EB', fontWeight: kw ? 700 : 600}}>{m}</span>);
		last = off + m.length;
		return m;
	});
	if (last < s.length) out.push(s.slice(last));
	return out;
};
