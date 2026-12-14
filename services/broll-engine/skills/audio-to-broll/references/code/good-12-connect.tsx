// Сцены, которые владелец отметил хорошими 31.10 (проба 3, 10–25 с). Код для чтения: импорты ./kit/… как в папке ролика.
// DConnect: значки Hopper → IDA → Ghidra переворачиваются, краб несёт и втыкает вилку REA.
import React from 'react';
import {Img, staticFile, random} from 'remotion';
import {Scene, DotGrid, Caption, CapShield, ws, C, CAP, SANS, MONO, useT, k, kf, pop, mix, EO, EIO, EI, c01, Win, Check, wob} from './kit/ui';
import {ClawdAct} from './kit/acts';
import {Cam, rectAt, Slap, Flash, Ripple} from './kit/motion';
import {Brand, AppImg, Flip} from './kit/real';
import {DxWin, ReaIcon, RepoChip, ClaudeHead, Asm} from './shared';

/* ---------- A. Хук 0–5.15: краб откручивает окно игры, под крышкой машинный код; байты переворачиваются в пиксели логотипа REA ---------- */
const CODE_ROWS: [string, string, string][] = [
	['00406409', '8B 45 08', 'MOV  EAX, [EBP+0x8]'],
	['0040640C', '89 45 F4', 'MOV  [EBP-0xC], EAX'],
	['0040640F', 'DB 45 F4', 'FILD [EBP-0xC]'],
	['00406415', 'DC 0D 68 00 42 00', 'FMUL [0x420068]'],
	['0040641E', 'DC 25 70 00 42 00', 'FSUB [0x420070]'],
	['00406427', 'DC 0D A0 10 42 00', 'FMUL [0x4210A0]'],
	['00406430', 'E8 57 03 01 00', 'CALL 0x41678C'],
	['0040643E', 'C3', 'RET'],
];
const DATA_ROWS: [string, string, string][] = [
	['00420068', '00 00 00 00 00 00 F9 3F', '1.5625'],
	['00420070', '00 00 00 00 00 40 7F 40', '500.0'],
	['004210A0', '00 00 00 00 00 00 F0 3F', '1.0'],
];
// логотип REA (assets/rea-logo.png, 1254×1254): берём буквы и подпись
const LG = {x: 90, y: 225, w: 1074, h: 635};
const CARD = {x: 70, y: 640, w: 940};
const CS = CARD.w / LG.w;
const CH = LG.h * CS;
const COLS = 20, ROWS = 12;
const HEX = '0123456789ABCDEF';

export const DConnect: React.FC = () => {
	const t = useT();
	const S = 460, IX = 540 - S / 2, IY = 590;
	const U = 22;
	const crabX = mix(150, 540, k(t, 10.4, 10.98, 0, 1, EIO));
	const walking = t < 10.98;
	const hop = 38 * k(t, 10.98, 11.2, 0, 1, EO);
	const crabY = 1440 - hop;
	const f1 = k(t, 12.5, 12.8, 0, 1, EIO);
	const f2 = k(t, 14.12, 14.42, 0, 1, EIO);
	const names = ['Hopper', 'IDA Pro', 'Ghidra'];
	const nameI = t < 12.65 ? 0 : t < 14.27 ? 1 : 2;
	const nameP = nameI === 0 ? 1 : nameI === 1 ? k(t, 12.65, 12.85) : k(t, 14.27, 14.47);
	const glow = k(t, 11.22, 11.4) * (1 - 0.4 * k(t, 11.6, 12.2));
	const bump = 1 + wob(t, 11.22, 0.06, 18, 8) + wob(t, 14.42, 0.05, 16, 7);
	const tag = 1 + 0.08 * Math.max(0, Math.sin((t - 11.76) * 9)) * k(t, 11.76, 11.9) * (1 - k(t, 12.2, 12.4));
	return (
		<Scene id="d" from={10.3} to={14.95} enter="whipLeft" dIn={0.3} exit="blur" dOut={0.25}>
			<DotGrid />
			<Cam keys={[[10.3, 540, 1010, 0.98], [11.3, 540, 1000, 1.0], [14.95, 540, 990, 1.03]]} hits={[11.22]} amp={10}>
				{/* краб с вилкой рисуется до значка: штыри уходят внутрь */}
				<ClawdAct act="carry" x={crabX} y={crabY} u={U} at={10.3} instant walk={walking} prop={<Plug />} />
				<div style={{position: 'absolute', left: IX, top: IY, transform: `scale(${bump})`, filter: glow > 0 ? `drop-shadow(0 0 ${40 * glow}px rgba(217,119,87,${0.7 * glow}))` : undefined}}>
					{t < 13.5 ? (
						<Flip p={f1} w={S} h={S} front={<ToolFace src="assets/hopper.png" s={S} />} back={<ToolFace src="assets/ida.png" s={S} />} />
					) : (
						<Flip p={f2} w={S} h={S} front={<ToolFace src="assets/ida.png" s={S} />} back={<ToolFace src="assets/ghidra.png" s={S} />} />
					)}
				</div>
				<div style={{position: 'absolute', left: 540, top: IY - 50, transform: `translateX(-50%) scale(${0.85 + 0.15 * nameP})`, opacity: nameP, padding: '10px 30px', borderRadius: 40, background: nameI === 2 ? '#E8442E' : C.ink, color: '#fff', fontFamily: SANS, fontWeight: 800, fontSize: 40, whiteSpace: 'nowrap'}}>{names[nameI]}</div>
				<Ripple x={540} y={IY + S} at={11.22} r={140} />
				{/* подписи к вилке и к крабу */}
				<div style={{position: 'absolute', left: crabX + 110, top: crabY - 176 - 150, fontFamily: MONO, fontWeight: 800, fontSize: 52, color: C.ink, opacity: k(t, 10.7, 10.9)}}>REA</div>
				<div style={{position: 'absolute', left: crabX + 140, top: crabY - 120, display: 'flex', alignItems: 'center', gap: 14, padding: '10px 24px 10px 12px', borderRadius: 40, background: '#fff', border: '1.5px solid #E6E6EB', boxShadow: '0 10px 26px rgba(10,10,20,.1)', fontFamily: SANS, fontWeight: 800, fontSize: 36, color: C.ink, whiteSpace: 'nowrap', transform: `scale(${tag})`, transformOrigin: '0 50%', opacity: k(t, 10.5, 10.7)}}>
					<Brand id="claude" s={52} shadow={false} /> Claude Code
				</div>
			</Cam>
			<CapShield h={440} />
			<Caption y={CAP} out={13.9} lines={[{size: 46, weight: 500, color: C.lead, words: ws('REA@10.70 подключает@11.18 Claude_Code@11.76 к@12.28', {2: {c: C.coral, b: 800}})}, {size: 78, words: ws('профессиональным@12.38')}, {size: 46, weight: 500, color: C.lead, words: ws('инструментам@13.06 анализа@13.62')}]} />
			<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('вроде@14.10')}, {size: 100, words: ws('Ghidra@14.44', {0: {c: '#E8442E', u: 'brush'}})}]} />
		</Scene>
	);
};
void AppImg; void EO; void c01; void CH;
