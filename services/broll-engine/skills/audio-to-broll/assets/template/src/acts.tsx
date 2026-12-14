import React from 'react';
import {random} from 'remotion';
import {C, MONO, useT, k, pop, mix, c01, CrabRig, HandBlock, Pix, MAG, QMARK, Asterisk, Eyes, Arm, Hands} from './ui';
import {GitLogo} from './logos';

/* ============ pixel props (same flat style as the crab) ============ */
const CROWN = ['Y..Y..Y', 'YY.Y.YY', 'YYYYYYY', 'YRYBYGY', 'YYYYYYY'];
const SCEPTER = ['.Y.', 'YRY', '.Y.', '.O.', '.O.', '.O.', '.O.', '.O.', '.O.'];
const HAT = ['..TTTTT..', '..TTTTT..', '..DDDDD..', 'TTTTTTTTT'];
const BROOM = ['..H..', '..H..', '..H..', '..H..', '..H..', '..H..', '..H..', '..H..', '.YYY.', 'YYYYY', 'YYYYY', 'Y.Y.Y'];
const TROPHY = ['YYYYYYY', 'YYYYYYY', '.YYYYY.', '..YYY..', '...Y...', '..OOO..', '.OOOOO.'];
const PALETTE = ['.PPPP.', 'PRPPYP', 'PPBPPP', 'PGPP..', '.PPP..'];
const GOLD = {Y: '#F2C230', O: '#C9961C', R: '#E5484D', B: '#3B82F6', G: '#22C55E'};
// flower painted cell by cell on the easel canvas (x, y, colour)
const FLOWER: [number, number, string][] = [
	[2, 4, '#22A355'], [2, 3, '#22A355'], [3, 3, '#22A355'], [2, 2, '#22A355'],
	[2, 1, '#F2C230'], [1, 1, '#E5484D'], [3, 1, '#E5484D'], [2, 0, '#E5484D'], [1, 0, '#E5484D'], [3, 0, '#E5484D'],
	[4, 4, '#22A355'], [4, 3, '#22A355'], [4, 2, '#F2C230'], [5, 2, '#3B82F6'], [3, 2, '#3B82F6'],
];
const TOKENS = ['</>', '{ }', 'fn', '=>', '<h1>', '+12'];

const HAMMER = ['.GGGG.', 'GGGGGG', '.GGGG.', '..HH..', '..HH..', '..HH..', '..HH..', '..HH..'];

export type Act = 'type' | 'read' | 'paint' | 'sweep' | 'inspect' | 'king' | 'wave' | 'clap' | 'trophy' | 'scratch' | 'jump' | 'stamp' | 'idle'
	| 'carry' | 'push' | 'sneak' | 'hammer' | 'peek' | 'think' | 'point';

/** Clawd performing an action. x,y = bottom centre on screen; at = start time (pop-in).
 * prop: what the crab handles (carry: on the head, push: in front, sneak: in the sack, think: in the cloud).
 * Move x over time from the scene for walking acts; the crab must change something in the frame. */
export const ClawdAct: React.FC<{
	act: Act; x: number; y: number; u: number; at?: number; s?: number; out?: number;
	walk?: boolean; flip?: boolean; glow?: string; dur?: number; point?: number; color?: string; shadow?: boolean; prop?: React.ReactNode; rate?: number; instant?: boolean;
}> = ({act, x, y, u, at = 0, s = 1, out, walk, flip, glow, dur = 2, point, color, shadow = true, prop, rate = 1, instant}) => {
	const t = useT();
	const lt = t - at;
	const p = instant ? (t >= at ? 1 : 0) : pop(t, at, 0.42, 1.7);
	const o = out === undefined ? 0 : k(t, out, out + 0.22);
	if (p <= 0 || o >= 1) return null;
	let eyes: Eyes = 'open';
	let arms: [Arm, Arm] = ['mid', 'mid'];
	let hands: Hands | undefined;
	let hideHands = false;
	let hop = 0;
	let rot = 0;
	let sq = 0;
	let walking = walk;
	const kids: React.ReactNode[] = [];
	const under: React.ReactNode[] = [];
	const U = (v: number) => v * u;
	if (glow) {
		under.push(<div key="glow" style={{position: 'absolute', left: U(-3), top: U(-3), width: U(17), height: U(14), borderRadius: '50%', background: `radial-gradient(circle, ${glow}66 0%, ${glow}00 65%)`, transform: `scale(${1 + 0.06 * Math.sin(lt * 9)})`}} />);
	}
	switch (act) {
		case 'type': {
			const tap = Math.floor(lt * 12) % 2;
			hands = {l: [1.2, 5.4 - (tap ? 0.5 : 0)], r: [8.1, 5.4 - (tap ? 0 : 0.5)]};
			hideHands = true;
			eyes = Math.floor(lt * 1.2) % 3 === 2 ? 'squint' : 'down';
			kids.push(
				<svg key="lap" width={U(10.4)} height={U(4.8)} style={{position: 'absolute', left: U(0.3), top: U(3.4), overflow: 'visible'}}>
					<rect x={U(0.7)} y={0} width={U(9)} height={U(4.1)} rx={U(0.45)} fill="#3B4250" stroke="#262B34" strokeWidth={U(0.16)} />
					<rect x={0} y={U(4.0)} width={U(10.4)} height={U(0.75)} rx={U(0.35)} fill="#8A93A3" />
				</svg>,
				<div key="logo" style={{position: 'absolute', left: U(4.6), top: U(4.7)}}><Asterisk size={U(1.8)} rot={lt * 30} /></div>,
			);
			hands.l && kids.push(<HandBlock key="hl" u={u} x={hands.l[0]} y={hands.l[1] + 2.2} color={color} />);
			hands.r && kids.push(<HandBlock key="hr" u={u} x={hands.r[0]} y={hands.r[1] + 2.2} color={color} />);
			for (let i = 0; i < 4; i++) {
				const ph = (lt * 1.6 + i / 4) % 1;
				const n = Math.floor(lt * 1.6 + i / 4);
				const tok = TOKENS[(n * 3 + i) % TOKENS.length];
				kids.push(
					<div key={'tk' + i} style={{position: 'absolute', left: U(1.5 + ((n * 7 + i * 3) % 7)), top: U(3.2 - ph * 4.2), opacity: c01(Math.sin(Math.PI * ph) * 1.6), fontFamily: MONO, fontWeight: 800, fontSize: U(0.95), color: i % 2 ? C.coral : '#22A355', background: '#fff', border: '1.5px solid #ECECF0', borderRadius: U(0.3), padding: `0 ${U(0.25)}px`, transform: `scale(${0.8 + 0.4 * Math.sin(Math.PI * ph)})`}}>{tok}</div>,
				);
			}
			break;
		}
		case 'read': {
			hands = {l: [0.1, 4.6], r: [9.2, 4.6]};
			hideHands = true;
			eyes = Math.floor(lt * 2.6) % 2 ? 'left' : 'right';
			const cyc = lt % 1.0;
			const f = cyc < 0.38 ? Math.cos(Math.PI * (cyc / 0.38)) : -1;
			const line = (x0: number, y0: number, w: number) => <rect x={U(x0)} y={U(y0)} width={U(w)} height={U(0.22)} rx={U(0.1)} fill="#C9CEDA" />;
			kids.push(
				<svg key="book" width={U(10)} height={U(4.4)} style={{position: 'absolute', left: U(0.5), top: U(3.3), overflow: 'visible'}}>
					<rect x={0} y={U(0.45)} width={U(10)} height={U(3.9)} rx={U(0.35)} fill="#1E4FB8" />
					<rect x={U(0.35)} y={0} width={U(4.5)} height={U(3.6)} rx={U(0.2)} fill="#fff" stroke="#DADDE5" strokeWidth={U(0.08)} />
					<rect x={U(5.15)} y={0} width={U(4.5)} height={U(3.6)} rx={U(0.2)} fill="#fff" stroke="#DADDE5" strokeWidth={U(0.08)} />
					{line(0.9, 0.7, 3.2)}{line(0.9, 1.3, 2.6)}{line(0.9, 1.9, 3.0)}{line(0.9, 2.5, 2.2)}
					{line(5.7, 0.7, 3.0)}{line(5.7, 1.3, 3.3)}{line(5.7, 1.9, 2.4)}{line(5.7, 2.5, 2.9)}
					<g transform={`translate(${U(5)} 0) scale(${f.toFixed(3)} 1) translate(${-U(5)} 0)`}>
						<rect x={U(5.15)} y={0} width={U(4.5)} height={U(3.6)} rx={U(0.2)} fill="#F4F6FB" stroke="#DADDE5" strokeWidth={U(0.08)} />
						{line(5.7, 0.9, 2.8)}{line(5.7, 1.5, 3.1)}
					</g>
					<rect x={U(4.88)} y={U(0.1)} width={U(0.24)} height={U(3.9)} fill="#163C8E" />
				</svg>,
			);
			kids.push(<HandBlock key="hl" u={u} x={0.1} y={4.6} color={color} />, <HandBlock key="hr" u={u} x={9.2} y={4.6} color={color} />);
			break;
		}
		case 'paint': {
			const prog = c01(lt / dur);
			const nDone = Math.floor(prog * FLOWER.length);
			const cell = FLOWER[Math.min(FLOWER.length - 1, nDone)];
			const CX = 12.2, CY = 0.6, CS = 0.82;
			const tipX = CX + 0.4 + cell[0] * CS + Math.sin(lt * 30) * 0.15, tipY = CY + 0.4 + cell[1] * CS + Math.cos(lt * 26) * 0.12;
			const armRy = 1.6 + Math.sin(lt * 10) * 0.5;
			arms = ['mid', armRy];
			eyes = Math.floor(lt * 0.7) % 4 === 3 ? 'happy' : 'right';
			kids.push(
				<svg key="easel" width={U(7)} height={U(9)} style={{position: 'absolute', left: U(11.4), top: U(-0.4), overflow: 'visible'}}>
					<path d={`M${U(1)} ${U(9)} L${U(3.3)} ${U(0.4)} L${U(5.6)} ${U(9)} M${U(3.3)} ${U(5.6)} L${U(3.3)} ${U(8.8)}`} stroke="#8A5A3B" strokeWidth={U(0.38)} strokeLinecap="round" fill="none" />
					<rect x={U(0.4)} y={U(0.6)} width={U(5.8)} height={U(4.8)} rx={U(0.2)} fill="#fff" stroke="#8A5A3B" strokeWidth={U(0.32)} />
				</svg>,
			);
			FLOWER.slice(0, nDone).forEach(([cx, cy, col], i) => {
				kids.push(<div key={'fc' + i} style={{position: 'absolute', left: U(CX + 0.4 + cx * CS), top: U(CY + 0.4 + cy * CS), width: U(CS), height: U(CS), background: col}} />);
			});
			const bx0 = U(10.6), by0 = U(armRy + 0.9), bx1 = U(tipX), by1 = U(tipY);
			const blen = Math.hypot(bx1 - bx0, by1 - by0), bang = (Math.atan2(by1 - by0, bx1 - bx0) * 180) / Math.PI;
			kids.push(
				<div key="brush" style={{position: 'absolute', left: bx0, top: by0 - U(0.16), width: blen, height: U(0.32), borderRadius: U(0.16), background: '#8A5A3B', transformOrigin: '0 50%', transform: `rotate(${bang}deg)`}} />,
				<div key="tip" style={{position: 'absolute', left: bx1 - U(0.36), top: by1 - U(0.36), width: U(0.72), height: U(0.72), borderRadius: '50%', background: cell[2], border: `${U(0.1)}px solid #fff`}} />,
				<div key="pal" style={{position: 'absolute', left: U(-4.2), top: U(2.0), transform: `rotate(${-8 + Math.sin(lt * 3) * 4}deg)`}}>
					<Pix rows={PALETTE} pal={{P: '#E8C9A0', R: '#E5484D', Y: '#F2C230', B: '#3B82F6', G: '#22A355'}} u={U(0.62)} outline={Math.round(U(0.2))} />
				</div>,
			);
			break;
		}
		case 'sweep': {
			const ang = -28 + Math.sin(lt * 7) * 24;
			hands = {l: [3.0, 3.7], r: [5.6, 4.6]};
			hideHands = true;
			eyes = 'down';
			const px = U(5.2), py = U(4.0);
			kids.push(
				<div key="broom" style={{position: 'absolute', left: px - U(1.4), top: py - U(1.2), transformOrigin: `${U(1.4)}px ${U(1.2)}px`, transform: `rotate(${ang}deg)`}}>
					<Pix rows={BROOM} pal={{H: '#8A5A3B', Y: '#E9B949'}} u={U(0.56)} outline={Math.round(U(0.18))} />
				</div>,
				<HandBlock key="hl" u={u} x={3.0} y={3.7} color={color} />,
				<HandBlock key="hr" u={u} x={5.6} y={4.6} color={color} />,
			);
			const rad = (ang * Math.PI) / 180;
			const hx = px + Math.sin(-rad) * U(5.8), hy = py + Math.cos(rad) * U(5.8);
			for (let i = 0; i < 6; i++) {
				const ph = (lt * 2.4 + i / 6) % 1;
				kids.push(<div key={'d' + i} style={{position: 'absolute', left: hx + (random('dx' + i) - 0.5) * U(4) * ph + U(2) * ph, top: hy - U(1.5) * ph, width: U(0.9) * (0.5 + ph), height: U(0.9) * (0.5 + ph), borderRadius: '50%', background: '#C9C9D0', opacity: (1 - ph) * 0.8}} />);
			}
			break;
		}
		case 'inspect': {
			const mx = 9.0 + Math.sin(lt * 2.6) * 2.6, my = 0.2 + Math.sin(lt * 5.2) * 0.5;
			arms = ['mid', 'up'];
			eyes = Math.cos(lt * 2.6) > 0 ? 'right' : 'left';
			kids.push(
				<div key="hat" style={{position: 'absolute', left: U(0.5), top: U(-3.4)}}><Pix rows={HAT} pal={{T: '#C9A77C', D: '#5B3A29'}} u={U(1.1)} outline={Math.round(U(0.3))} /></div>,
				<div key="mag" style={{position: 'absolute', left: U(mx), top: U(my - 2), transform: `rotate(${-10 + Math.sin(lt * 2.6) * 8}deg)`}}><Pix rows={MAG} pal={{K: '#2B2B2E', G: '#BFE3FF', W: '#FFFFFF', H: '#8A5A3B'}} u={U(0.85)} outline={Math.round(U(0.3))} /></div>,
			);
			break;
		}
		case 'king': {
			const pointing = point !== undefined && t > point;
			arms = ['mid', pointing ? 'up' : 'mid'];
			eyes = pointing ? 'happy' : Math.floor(lt * 1.3) % 4 === 3 ? 'blink' : 'open';
			const ang = pointing ? -55 + Math.sin(lt * 9) * 10 : -12 + Math.sin(lt * 2) * 6;
			under.push(<svg key="cape" width={U(13)} height={U(10)} style={{position: 'absolute', left: U(-1), top: U(0.6), overflow: 'visible'}}><path d={`M${U(1.3)} ${U(0.4)} L${U(11.7)} ${U(0.4)} L${U(13)} ${U(7.8)} L${U(0)} ${U(7.8)} Z`} fill="#C62D2D" /></svg>);
			kids.push(
				<svg key="ermine" width={U(9.6)} height={U(1)} style={{position: 'absolute', left: U(0.7), top: U(0.6)}}>
					<rect width={U(9.6)} height={U(0.95)} rx={U(0.3)} fill="#fff" />
					{[1, 3, 5, 7, 8.6].map((d) => <rect key={d} x={U(d)} y={U(0.3)} width={U(0.35)} height={U(0.35)} fill="#111" />)}
				</svg>,
				<div key="crown" style={{position: 'absolute', left: U(2.2), top: U(-4.6) + Math.abs(Math.sin(lt * 4)) * -U(0.3)}}><Pix rows={CROWN} pal={GOLD} u={U(0.95)} outline={Math.round(U(0.28))} /></div>,
				<div key="scep" style={{position: 'absolute', left: U(10.2), top: U(-4), transformOrigin: `${U(0.6)}px ${U(7.2)}px`, transform: `rotate(${ang}deg)`}}><Pix rows={SCEPTER} pal={GOLD} u={U(0.75)} outline={Math.round(U(0.24))} /></div>,
			);
			break;
		}
		case 'wave': {
			arms = ['mid', 0.2 + Math.abs(Math.sin(lt * 8)) * 1.8];
			eyes = 'happy';
			const w = Math.sin(lt * 8);
			kids.push(
				<svg key="wl" width={U(4)} height={U(4)} style={{position: 'absolute', left: U(10.6), top: U(-1.8), overflow: 'visible', opacity: 0.8}}>
					<path d={`M${U(1)} ${U(0.4 + w * 0.2)} q ${U(1)} ${U(1)} 0 ${U(2)}`} stroke={C.coral} strokeWidth={U(0.25)} fill="none" strokeLinecap="round" />
					<path d={`M${U(2)} ${U(0)} q ${U(1.4)} ${U(1.4)} 0 ${U(2.8)}`} stroke={C.coral} strokeWidth={U(0.25)} fill="none" strokeLinecap="round" opacity={0.6} />
				</svg>,
			);
			hop = Math.abs(Math.sin(lt * 4)) * U(0.3);
			break;
		}
		case 'clap': {
			const c = Math.abs(Math.sin(lt * 8));
			hands = {l: [3.0 - c * 1.6, 3.3], r: [6.3 + c * 1.6, 3.3]};
			eyes = 'happy';
			hop = Math.abs(Math.sin(lt * 4)) * U(0.4);
			if (c < 0.3) {
				kids.push(
					<svg key="sp" width={1} height={1} style={{position: 'absolute', left: U(5.5), top: U(3.4), overflow: 'visible'}}>
						{[-60, -20, 20, 60].map((a) => {
							const r = (a * Math.PI) / 180;
							return <line key={a} x1={Math.sin(r) * U(1.6)} y1={-Math.cos(r) * U(1.6)} x2={Math.sin(r) * U(2.8)} y2={-Math.cos(r) * U(2.8)} stroke="#F2C230" strokeWidth={U(0.3)} strokeLinecap="round" />;
						})}
					</svg>,
				);
			}
			break;
		}
		case 'trophy': {
			arms = ['up', 'up'];
			eyes = 'happy';
			hop = Math.abs(Math.sin(lt * 5)) * U(0.6);
			const b = Math.abs(Math.sin(lt * 5)) * U(0.4);
			kids.push(<div key="tr" style={{position: 'absolute', left: U(2.3), top: U(-6.6) - b}}><Pix rows={TROPHY} pal={GOLD} u={U(0.92)} outline={Math.round(U(0.28))} /></div>);
			[[-1.5, -5], [10.5, -6], [9.5, -2]].forEach(([sx, sy], i) => {
				const ph = (lt * 1.5 + i / 3) % 1;
				kids.push(<svg key={'sp' + i} width={U(1.6)} height={U(1.6)} viewBox="-12 -12 24 24" style={{position: 'absolute', left: U(sx), top: U(sy), transform: `scale(${Math.sin(Math.PI * ph)})`}}><path d="M0 -11 C1 -3 3 -1 11 0 C3 1 1 3 0 11 C-1 3 -3 1 -11 0 C-3 -1 -1 -3 0 -11z" fill="#F2C230" /></svg>);
			});
			break;
		}
		case 'scratch': {
			arms = ['mid', 0.1 + ((Math.sin(lt * 18) + 1) / 2) * 0.9];
			eyes = Math.floor(lt * 2) % 2 ? 'left' : 'up';
			rot = Math.sin(lt * 2.5) * 4;
			kids.push(<div key="q" style={{position: 'absolute', left: U(8.2), top: U(-5.4) + Math.sin(lt * 4) * U(0.3), transform: `rotate(${Math.sin(lt * 5) * 10}deg)`}}><Pix rows={QMARK} pal={{X: C.ink}} u={U(0.8)} outline={Math.round(U(0.26))} /></div>);
			break;
		}
		case 'jump': {
			hop = Math.abs(Math.sin(lt * 6.5)) * U(1.8);
			arms = ['up', 'up'];
			eyes = 'wide';
			const pl = 0.8 + 0.25 * Math.abs(Math.sin(lt * 6.5));
			kids.push(
				<svg key="burst" width={1} height={1} style={{position: 'absolute', left: U(5.5), top: U(-0.6), overflow: 'visible'}}>
					{[-70, -35, 0, 35, 70].map((a) => {
						const r = (a * Math.PI) / 180;
						return <line key={a} x1={Math.sin(r) * U(1.4) * pl} y1={-Math.cos(r) * U(1.4) * pl} x2={Math.sin(r) * U(2.9) * pl} y2={-Math.cos(r) * U(2.9) * pl} stroke={C.coral} strokeWidth={U(0.42)} strokeLinecap="round" />;
					})}
				</svg>,
			);
			break;
		}
		case 'stamp': {
			const cyc = lt % 1.0;
			const down = cyc > 0.42 && cyc < 0.62;
			const sy = down ? 3.4 : mix(0.4, 3.4, Math.max(0, Math.sin((Math.PI * cyc) / 0.42)) * (cyc < 0.42 ? 0 : 1));
			const yStamp = cyc < 0.42 ? 0.4 + (cyc / 0.42) * 0.3 : cyc < 0.62 ? 3.4 : mix(3.4, 0.4, (cyc - 0.62) / 0.38);
			const stamped = lt > 0.5;
			arms = ['mid', Math.max(0, yStamp - 0.4)];
			eyes = down ? 'squint' : stamped ? 'happy' : 'right';
			kids.push(
				<svg key="paper" width={U(6)} height={U(4)} style={{position: 'absolute', left: U(11.4), top: U(4.4), overflow: 'visible'}}>
					<rect width={U(5.8)} height={U(3.6)} rx={U(0.25)} fill="#fff" stroke="#DADDE5" strokeWidth={U(0.1)} />
					<rect x={U(0.5)} y={U(0.5)} width={U(3)} height={U(0.24)} fill="#D6D9E2" />
					{stamped ? <rect x={U(1.2)} y={U(1.0)} width={U(3.4)} height={U(2.2)} rx={U(0.4)} fill="none" stroke="#22A355" strokeWidth={U(0.3)} /> : null}
				</svg>,
			);
			if (stamped) kids.push(<div key="imp" style={{position: 'absolute', left: U(13.2), top: U(5.55)}}><GitLogo s={U(1.8)} /></div>);
			kids.push(
				<svg key="stamp" width={U(3)} height={U(4)} style={{position: 'absolute', left: U(12.9), top: U(yStamp - 1.6), overflow: 'visible'}}>
					<rect x={U(0.9)} y={0} width={U(1.2)} height={U(2)} rx={U(0.5)} fill="#3B4250" />
					<rect x={0} y={U(1.8)} width={U(3)} height={U(0.9)} rx={U(0.25)} fill="#22A355" />
				</svg>,
			);
			if (down) kids.push(<div key="ring" style={{position: 'absolute', left: U(12.2), top: U(5.4), width: U(4.4), height: U(2.2), borderRadius: '50%', border: `${U(0.18)}px solid #22A35588`, transform: `scale(${1 + (cyc - 0.42) * 3})`}} />);
			void sy;
			break;
		}
		case 'carry': {
			// something heavy on the head: arms up, knees bend on each step
			arms = ['up', 'up'];
			walking = walk ?? true;
			eyes = 'up';
			const b = Math.abs(Math.sin(lt * 10)) * U(0.28);
			kids.push(<div key="load" style={{position: 'absolute', left: U(5.5), bottom: U(8) - b, transform: 'translateX(-50%)'}}>{prop}</div>);
			break;
		}
		case 'push': {
			// leans into the object in front of it, legs running, dust behind
			rot = 9;
			arms = ['mid', 'mid'];
			walking = walk ?? true;
			eyes = Math.floor(lt * 3) % 3 === 2 ? 'squint' : 'right';
			kids.push(<div key="obj" style={{position: 'absolute', left: U(11.2), bottom: 0, transform: `rotate(${-rot}deg)`, transformOrigin: '0 100%'}}>{prop}</div>);
			for (let i = 0; i < 4; i++) {
				const ph = (lt * 2.6 + i / 4) % 1;
				kids.push(<div key={'pd' + i} style={{position: 'absolute', left: U(-0.4 - ph * 4), top: U(7.1 - ph * 1.4), width: U(0.9 + ph), height: U(0.9 + ph), borderRadius: '50%', background: '#D5D2CB', opacity: 1 - ph}} />);
			}
			break;
		}
		case 'sneak': {
			// mask over the eyes, sack on the back, tiptoe step
			arms = ['up', 'mid'];
			walking = walk ?? true;
			const look = Math.sin(lt * 3) > 0 ? 0.32 : -0.32;
			under.push(
				<div key="sack" style={{position: 'absolute', left: U(-7), top: U(-4.2)}}>
					{prop ? <div style={{position: 'absolute', left: U(2.2), top: U(-2)}}>{prop}</div> : null}
					<svg width={U(9.2)} height={U(10)} viewBox="0 0 92 100" style={{position: 'absolute', left: 0, top: 0, overflow: 'visible'}}>
						<path d="M16 22 C-2 48 -4 86 30 95 C56 101 86 94 90 62 C92 44 80 32 66 20 C50 13 30 14 16 22Z" fill="#CFAE82" stroke="#8A6A42" strokeWidth={3.4} />
						<path d="M14 22 C30 30 52 30 68 20" fill="none" stroke="#8A6A42" strokeWidth={5} strokeLinecap="round" />
						<path d="M30 60 q8 6 16 0 M42 72 q8 6 16 0" fill="none" stroke="#A98A5E" strokeWidth={3} strokeLinecap="round" />
					</svg>
				</div>,
			);
			kids.push(
				<svg key="mask" width={U(11)} height={U(4)} style={{position: 'absolute', left: 0, top: U(1), overflow: 'visible'}}>
					<path d={`M${U(0.8)} ${U(0.4)} H${U(10.2)} V${U(2.6)} H${U(0.8)} Z`} fill="#17171A" />
					<rect x={U(2.05 + look)} y={U(1)} width={U(0.95)} height={U(0.95)} fill="#fff" />
					<rect x={U(8.05 + look)} y={U(1)} width={U(0.95)} height={U(0.95)} fill="#fff" />
				</svg>,
			);
			break;
		}
		case 'hammer': {
			// two-handed swing: wind up, strike on the beat, sparks where it lands
			const cyc = (lt * 1.7 * rate) % 1;
			const strike = cyc > 0.55 && cyc < 0.75;
			const ang = cyc < 0.55 ? mix(20, -95, cyc / 0.55) : cyc < 0.68 ? mix(-95, 62, (cyc - 0.55) / 0.13) : mix(62, 20, (cyc - 0.68) / 0.32);
			arms = ['mid', cyc < 0.55 ? 'up' : 'mid'];
			eyes = strike ? 'squint' : 'right';
			sq = strike ? 0.1 : 0;
			kids.push(
				<div key="ham" style={{position: 'absolute', left: U(9.2), top: U(-2.4), transformOrigin: `${U(1.2)}px ${U(6.6)}px`, transform: `rotate(${ang}deg)`}}>
					<Pix rows={HAMMER} pal={{G: '#5A6070', H: '#8A5A3B'}} u={U(0.72)} outline={Math.round(U(0.2))} />
				</div>,
			);
			if (strike) {
				for (let i = 0; i < 6; i++) {
					const a = -0.3 - i * 0.5;
					kids.push(<div key={'sp' + i} style={{position: 'absolute', left: U(15) + Math.cos(a) * U(1.2 + (cyc - 0.55) * 18), top: U(6) + Math.sin(a) * U(1.2 + (cyc - 0.55) * 18), width: U(0.5), height: U(0.5), background: '#F2C230', transform: 'rotate(45deg)'}} />);
				}
			}
			break;
		}
		case 'peek': {
			// leans out from behind something and looks around (draw the cover on top of the crab)
			rot = Math.sin(lt * 1.8) * 7;
			hop = (0.5 + 0.5 * Math.sin(lt * 1.8)) * U(1.6);
			arms = ['down', 'down'];
			eyes = Math.sin(lt * 1.8) > 0 ? 'right' : 'left';
			break;
		}
		case 'think': {
			// thought cloud that fills with the idea (prop) after dur seconds
			arms = ['mid', 1 + Math.sin(lt * 6) * 0.3];
			eyes = lt > dur ? 'happy' : 'up';
			const cloud = pop(t, at + 0.3, 0.4);
			const idea = pop(t, at + dur, 0.4, 2.2);
			kids.push(
				<React.Fragment key="cloud">
					<div style={{position: 'absolute', left: U(9.6), top: U(-1.2), width: U(1), height: U(1), borderRadius: '50%', background: '#fff', border: '2px solid #E2E2E8', transform: `scale(${cloud})`}} />
					<div style={{position: 'absolute', left: U(11), top: U(-2.8), width: U(1.6), height: U(1.6), borderRadius: '50%', background: '#fff', border: '2px solid #E2E2E8', transform: `scale(${cloud})`}} />
					<div style={{position: 'absolute', left: U(10.5), top: U(-11.5), width: U(11), height: U(8.2), borderRadius: U(4), background: '#fff', border: '2px solid #E2E2E8', boxShadow: '0 14px 30px rgba(10,10,20,.1)', transform: `scale(${cloud})`, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
						{lt < dur ? [0, 1, 2].map((d) => <div key={d} style={{width: U(0.9), height: U(0.9), borderRadius: '50%', margin: U(0.35), background: C.coral, opacity: 0.35 + 0.65 * Math.abs(Math.sin(lt * 5 + d))}} />) : <div style={{transform: `scale(${idea})`}}>{prop}</div>}
					</div>
				</React.Fragment>,
			);
			break;
		}
		case 'point': {
			// points at something with chevrons running towards it
			arms = ['mid', 1.1];
			eyes = 'right';
			hop = Math.abs(Math.sin(lt * 5)) * U(0.25);
			[0, 1, 2].forEach((i) => {
				const ph = (lt * 1.8 + i / 3) % 1;
				kids.push(
					<svg key={'ch' + i} width={U(2)} height={U(2.4)} viewBox="0 0 20 24" style={{position: 'absolute', left: U(11.6 + ph * 5), top: U(1.2), opacity: Math.sin(Math.PI * ph)}}>
						<path d="M5 3 L15 12 L5 21" fill="none" stroke={C.coral} strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" />
					</svg>,
				);
			});
			break;
		}
		default:
			break;
	}
	return (
		<CrabRig x={x} y={y} u={u} s={s * p * (1 - 0.25 * o)} sq={sq} op={1 - o} eyes={eyes} arms={arms} hands={hands} hideHands={hideHands} walk={walking} flip={flip} rot={rot} hop={hop} under={<>{under}</>} color={color} shadow={shadow}>
			{kids}
		</CrabRig>
	);
};
