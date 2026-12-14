import React from 'react';
import {Img, staticFile} from 'remotion';
import {C, SANS, MONO, Crab, Win} from './kit/ui';

/* Общие детали ролика про REA. Всё настоящее: логотип и значок REA из morluto/rea, скриншоты DX-Ball 1996. */

/** Значок REA (favicon репозитория) на плитке. */
export const ReaIcon: React.FC<{s: number; shadow?: boolean}> = ({s, shadow = true}) => (
	<Img src={staticFile('assets/rea-favicon.svg')} style={{width: s, height: s, display: 'block', borderRadius: s * 0.16, boxShadow: shadow ? `0 ${s * 0.08}px ${s * 0.22}px rgba(10,10,20,.25)` : undefined}} />
);

/** Плашка «REA · MCP подключён» для шапки Claude Code. */
export const ReaChip: React.FC<{on?: number}> = ({on = 1}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 12, padding: '8px 18px 8px 10px', borderRadius: 30, background: '#2A2B31', border: '1.5px solid #3B3C44', fontFamily: MONO, fontSize: 22, color: '#D7DAE0', opacity: on}}>
		<ReaIcon s={34} shadow={false} />
		REA · MCP
		<div style={{width: 12, height: 12, borderRadius: 6, background: '#3DD68C', boxShadow: '0 0 10px #3DD68C'}} />
	</div>
);

/** Шапка окна Claude Code: краб, имя, модель и путь, справа плашка REA. */
export const ClaudeHead: React.FC<{path?: string; rea?: number}> = ({path = '~/dx-ball', rea = 1}) => (
	<>
		<div style={{position: 'absolute', left: 30, top: 22, display: 'flex', gap: 20, alignItems: 'center'}}>
			<Crab u={7} outline={false} shadow={false} />
			<div>
				<div style={{fontFamily: SANS, fontSize: 30, fontWeight: 800, color: '#fff'}}>Claude Code</div>
				<div style={{fontFamily: MONO, fontSize: 20, color: '#88888F', marginTop: 3}}>Opus 5.5 · {path}</div>
			</div>
		</div>
		{rea > 0 ? <div style={{position: 'absolute', right: 26, top: 34}}><ReaChip on={rea} /></div> : null}
		<div style={{position: 'absolute', left: 0, right: 0, top: 118, height: 1.5, background: '#33333A'}} />
	</>
);

/** Окно игры DX-Ball с настоящим скриншотом. h = w*0.75 + 60. */
export const DxWin: React.FC<{x: number; y: number; w: number; src?: string; title?: string; children?: React.ReactNode; style?: React.CSSProperties}> = ({x, y, w, src = 'assets/dxball.jpg', title = 'DX-Ball — DXBALL.EXE', children, style}) => (
	<Win x={x} y={y} w={w} h={w * 0.75 + 60} dark title={title} style={style}>
		<Img src={staticFile(src)} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
		{children}
	</Win>
);

/** Файл собранной программы: лист с загнутым углом, внутри миниатюра игры, плашка EXE. */
export const ExeFile: React.FC<{w: number}> = ({w}) => {
	const h = w * 1.22;
	const f = w * 0.2;
	return (
		<div style={{position: 'relative', width: w, height: h}}>
			<svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{position: 'absolute', left: 0, top: 0, overflow: 'visible', filter: 'drop-shadow(0 18px 30px rgba(10,10,20,.18))'}}>
				<path d={`M${w * 0.06} 0 H${w - f} L${w} ${f} V${h - w * 0.06} Q${w} ${h} ${w - w * 0.06} ${h} H${w * 0.06} Q0 ${h} 0 ${h - w * 0.06} V${w * 0.06} Q0 0 ${w * 0.06} 0 Z`} fill="#fff" stroke="#DCDDE3" strokeWidth={3} />
				<path d={`M${w - f} 0 V${f * 0.8} Q${w - f} ${f} ${w - f * 0.8} ${f} H${w}`} fill="#EEF0F4" stroke="#DCDDE3" strokeWidth={3} />
			</svg>
			<div style={{position: 'absolute', left: w * 0.1, top: w * 0.26, width: w * 0.8, height: w * 0.6, borderRadius: w * 0.04, overflow: 'hidden', boxShadow: 'inset 0 0 0 2px rgba(0,0,0,.2)'}}>
				<Img src={staticFile('assets/dxball.jpg')} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
			</div>
			<div style={{position: 'absolute', left: w * 0.1, top: w * 0.94, padding: `${w * 0.02}px ${w * 0.05}px`, borderRadius: w * 0.04, background: '#2F6FEB', color: '#fff', fontFamily: MONO, fontWeight: 800, fontSize: w * 0.11}}>EXE</div>
			<div style={{position: 'absolute', left: w * 0.1, top: w * 0.07, fontFamily: MONO, fontSize: w * 0.075, color: '#9A9AA2'}}>MZ·PE·i386</div>
		</div>
	);
};

/** Плашка GitHub-репозитория с аватаром и звёздами (данные со страницы morluto/rea). */
export const RepoChip: React.FC<{stars?: string}> = ({stars = '415k'}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 16, padding: '12px 28px 12px 14px', borderRadius: 50, background: '#fff', border: '1.5px solid #E6E6EB', boxShadow: '0 10px 26px rgba(10,10,20,.1)', fontFamily: SANS, fontWeight: 700, fontSize: 34, color: C.ink, whiteSpace: 'nowrap'}}>
		<Img src={staticFile('assets/morluto.png')} style={{width: 56, height: 56, borderRadius: 28}} />
		github.com/morluto/rea
		<span style={{display: 'flex', alignItems: 'center', gap: 8, color: '#9A6B00'}}>
			<svg width={30} height={30} viewBox="0 0 24 24"><path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5L2.5 9.4l6.6-.9z" fill="#E3A72F" /></svg>
			{stars}
		</span>
	</div>
);

/** Строка x86: адрес, мнемоника, операнды. */
export const Asm: React.FC<{a: string; op: string; arg: string; note?: string; size?: number; dark?: boolean}> = ({a, op, arg, note, size = 27, dark = true}) => (
	<div style={{fontFamily: MONO, fontSize: size, whiteSpace: 'pre', color: dark ? '#E4E6EB' : '#24262B'}}>
		<span style={{color: dark ? '#6C7385' : '#9A9AA2'}}>{a}  </span>
		<span style={{color: dark ? '#C792EA' : '#8E44AD', fontWeight: 700}}>{op.padEnd(5, ' ')}</span>
		{arg}
		{note ? <span style={{color: dark ? '#7EE8A8' : '#22A355'}}>{'  ; ' + note}</span> : null}
	</div>
);
