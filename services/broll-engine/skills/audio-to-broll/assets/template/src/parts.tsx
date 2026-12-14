import React from 'react';
import {C, SANS, MONO, Tile, Glyph, GitHubMark, StarIcon, c01} from './ui';

/* ---------- verdict stamps ---------- */
export const Cross: React.FC<{s: number; color?: string}> = ({s, color = C.red}) => (
	<svg width={s} height={s} viewBox="0 0 40 40" style={{display: 'block'}}>
		<circle cx={20} cy={20} r={19} fill={color} />
		<path d="M13.5 13.5 L26.5 26.5 M26.5 13.5 L13.5 26.5" stroke="#fff" strokeWidth={4.6} strokeLinecap="round" />
	</svg>
);

/* ---------- skill package (cartoon crate) ---------- */
export const Crate: React.FC<{w?: number; color: string; g: Glyph; name: string; dim?: number}> = ({w = 320, color, g, name, dim = 0}) => {
	const h = w * 0.88;
	return (
		<div style={{position: 'relative', width: w, height: h}}>
			<div style={{position: 'absolute', left: 0, top: h * 0.16, width: w, height: h * 0.84, borderRadius: `0 0 ${w * 0.08}px ${w * 0.08}px`, background: '#fff', border: '2px solid #E7E7EC', boxSizing: 'border-box', boxShadow: '0 28px 54px rgba(10,10,20,.15), 0 6px 14px rgba(10,10,20,.06)', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: w * 0.05, overflow: 'hidden'}}>
				<div style={{position: 'absolute', left: w * 0.43, top: 0, width: w * 0.14, height: '30%', background: color, opacity: 0.2}} />
				<div style={{marginTop: w * 0.06}}><Tile s={w * 0.34} color={color} g={g} /></div>
				<div style={{fontFamily: MONO, fontSize: w * 0.082, fontWeight: 800, color: C.ink, letterSpacing: -0.5}}>{name}</div>
			</div>
			<div style={{position: 'absolute', left: -w * 0.045, top: 0, width: w * 1.09, height: h * 0.2, borderRadius: w * 0.06, background: color, boxShadow: 'inset 0 -7px 0 rgba(0,0,0,.13)'}} />
			<div style={{position: 'absolute', left: w * 0.43, top: 0, width: w * 0.14, height: h * 0.2, background: 'rgba(255,255,255,.38)'}} />
			{dim > 0 ? <div style={{position: 'absolute', left: -w * 0.05, right: -w * 0.05, top: 0, bottom: 0, background: '#fff', opacity: dim * 0.55, borderRadius: w * 0.06}} /> : null}
		</div>
	);
};

/* ---------- info bubble with a tail ---------- */
export const Bubble: React.FC<{w: number; children: React.ReactNode; tailX?: number; style?: React.CSSProperties}> = ({w, children, tailX, style}) => (
	<div style={{position: 'relative', width: w, background: '#fff', borderRadius: 30, border: '2px solid #ECECF0', boxShadow: '0 26px 54px rgba(10,10,20,.15)', padding: '22px 28px', boxSizing: 'border-box', ...style}}>
		{children}
		<div style={{position: 'absolute', left: (tailX ?? w / 2) - 17, bottom: -17, width: 32, height: 32, background: '#fff', borderRight: '2px solid #ECECF0', borderBottom: '2px solid #ECECF0', transform: 'rotate(45deg)'}} />
	</div>
);

/* ---------- reject bin ---------- */
export const Bin: React.FC<{w: number; h: number; front?: boolean}> = ({w, h, front}) => (
	<svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{display: 'block', overflow: 'visible'}}>
		{!front ? <polygon points={`${w * 0.02},${h * 0.06} ${w * 0.98},${h * 0.06} ${w * 0.9},${h} ${w * 0.1},${h}`} fill="#D9D9DF" /> : null}
		{front ? (
			<>
				<polygon points={`${w * 0.04},${h * 0.32} ${w * 0.96},${h * 0.32} ${w * 0.9},${h} ${w * 0.1},${h}`} fill="#ECECF0" stroke="#D3D3DA" strokeWidth={3} />
				<rect x={0} y={h * 0.24} width={w} height={h * 0.12} rx={h * 0.05} fill="#C9C9D1" />
				{[0.3, 0.5, 0.7].map((p) => <line key={p} x1={w * p} y1={h * 0.46} x2={w * p} y2={h * 0.88} stroke="#D3D3DA" strokeWidth={8} strokeLinecap="round" />)}
			</>
		) : null}
	</svg>
);

/* ---------- keyboard with key presses ---------- */
const KROWS = ['йцукенгшщзхъ', 'фывапролджэ', 'ячсмитьбю'];
export const Keyboard: React.FC<{w: number; pressed?: string; enter?: number}> = ({w, pressed, enter = 0}) => {
	const ks = (w - 60) / 12.6;
	const key = (label: string, kw: number, on: boolean, accent = false) => (
		<div key={label + kw} style={{width: kw, height: ks, borderRadius: ks * 0.2, background: on ? C.coral : accent ? '#F4F4F7' : '#fff', color: on ? '#fff' : '#55555C', boxShadow: on ? 'none' : '0 5px 0 #CDCDD4', transform: `translateY(${on ? 4 : 0}px)`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: ks * 0.36, fontWeight: 600}}>
			{label}
		</div>
	);
	const p = (pressed ?? '').toLowerCase();
	return (
		<div style={{width: w, background: '#E7E7EC', borderRadius: 36, padding: 26, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: ks * 0.17, boxShadow: '0 30px 60px rgba(10,10,20,.12)'}}>
			{KROWS.map((r, i) => (
				<div key={i} style={{display: 'flex', gap: ks * 0.15, justifyContent: 'center'}}>
					{i === 2 ? key('⇧', ks * 1.5, false, true) : null}
					{[...r].map((ch) => key(ch, ks, p === ch))}
					{i === 1 ? key('Enter', ks * 1.75, enter > 0.5, true) : null}
					{i === 2 ? key('⌫', ks * 1.5, false, true) : null}
				</div>
			))}
			<div style={{display: 'flex', gap: ks * 0.15, justifyContent: 'center'}}>
				{key('⌘', ks * 1.3, false, true)}
				{key('', ks * 6.2, p === ' ')}
				{key('⌥', ks * 1.3, false, true)}
			</div>
		</div>
	);
};

/* ---------- envelope ---------- */
export const Envelope: React.FC<{w: number}> = ({w}) => (
	<svg width={w} height={w * 0.7} viewBox="0 0 100 70" style={{display: 'block', filter: 'drop-shadow(0 6px 10px rgba(0,0,0,.15))'}}>
		<rect x={3} y={3} width={94} height={64} rx={8} fill="#fff" stroke="#E2E2E8" strokeWidth={3} />
		<path d="M6 8 L50 40 L94 8" fill="none" stroke={C.coral} strokeWidth={5} strokeLinejoin="round" />
		<circle cx={50} cy={40} r={8} fill={C.coral} />
	</svg>
);

/* ---------- GitHub repo page (vercel-labs/skills, real structure) ---------- */
const FILES: [string, boolean][] = [
	['.github', true], ['bin', true], ['docs', true], ['scripts', true], ['skills/find-skills', true],
	['src', true], ['tests', true], ['AGENTS.md', false], ['README.md', false], ['package.json', false],
];
const FolderGlyph = () => (
	<svg width={30} height={26} viewBox="0 0 16 14"><path d="M1 2.5A1.5 1.5 0 0 1 2.5 1h3.4l1.5 1.6h6.1A1.5 1.5 0 0 1 15 4.1v7.4a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 11.5z" fill="#54AEFF" /></svg>
);
const FileGlyph = () => (
	<svg width={26} height={30} viewBox="0 0 13 16"><path d="M2 1h6l4 4v9.5a.5.5 0 0 1-.5.5h-9.5a.5.5 0 0 1-.5-.5V1.5A.5.5 0 0 1 2 1z" fill="none" stroke="#7D8590" strokeWidth={1.3} /></svg>
);
export const GitHubPage: React.FC<{hl?: number}> = ({hl = 0}) => (
	<div style={{position: 'absolute', inset: 0, background: '#fff', fontFamily: SANS}}>
		<div style={{height: 78, borderBottom: '1.5px solid #E4E7EB', background: '#F6F8FA', display: 'flex', alignItems: 'center', gap: 18, padding: '0 30px'}}>
			<GitHubMark s={44} />
			<div style={{fontSize: 25, color: '#1F2328'}}>vercel-labs <span style={{color: '#8A8F98'}}>/</span> <b>skills</b></div>
			<div style={{marginLeft: 'auto', width: 220, height: 44, borderRadius: 10, border: '1.5px solid #D0D7DE', color: '#8A8F98', fontSize: 20, display: 'flex', alignItems: 'center', paddingLeft: 14}}>Type / to search</div>
		</div>
		<div style={{padding: '26px 30px 0'}}>
			<div style={{display: 'flex', alignItems: 'center', gap: 16}}>
				<div style={{width: 54, height: 54, borderRadius: 27, background: '#000', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
					<svg width={26} height={24} viewBox="0 0 26 24"><path d="M13 2 L25 22 H1 Z" fill="#fff" /></svg>
				</div>
				<div style={{fontSize: 34, color: '#0969DA'}}>vercel-labs <span style={{color: '#8A8F98'}}>/</span> <b style={{color: '#0969DA'}}>skills</b></div>
				<div style={{border: '1.5px solid #D0D7DE', borderRadius: 20, padding: '2px 14px', fontSize: 19, color: '#59636E'}}>Public</div>
			</div>
			<div style={{fontSize: 25, color: '#3a3f46', marginTop: 18}}>The open agent skills tool - npx skills</div>
			<div style={{display: 'flex', gap: 14, marginTop: 20}}>
				{[['Watch', ''], ['Fork', '3.2k'], ['Star', '37.4k']].map(([l, n]) => (
					<div key={l} style={{display: 'flex', alignItems: 'center', gap: 10, height: 50, padding: '0 16px', borderRadius: 12, border: '1.5px solid #D0D7DE', background: '#F6F8FA', fontSize: 22, fontWeight: 600, color: '#1F2328'}}>
						{l === 'Star' ? <StarIcon s={22} color="#8A8F98" /> : null}
						{l}
						{n ? <span style={{background: '#E4E7EB', borderRadius: 12, padding: '2px 10px', fontSize: 20}}>{n}</span> : null}
					</div>
				))}
				<div style={{display: 'flex', alignItems: 'center', gap: 8, marginLeft: 'auto', fontSize: 21, color: '#59636E'}}>MIT license</div>
			</div>
		</div>
		<div style={{display: 'flex', gap: 34, padding: '0 30px', marginTop: 22, borderBottom: '1.5px solid #E4E7EB', fontSize: 23, color: '#59636E'}}>
			{['Code', 'Issues', 'Pull requests', 'Actions'].map((tb, i) => (
				<div key={tb} style={{padding: '12px 0 14px', borderBottom: i === 0 ? '4px solid #FD8C73' : '4px solid transparent', color: i === 0 ? '#1F2328' : undefined, fontWeight: i === 0 ? 700 : 500}}>{tb}</div>
			))}
		</div>
		<div style={{display: 'flex', alignItems: 'center', padding: '18px 30px'}}>
			<div style={{height: 46, padding: '0 16px', borderRadius: 10, border: '1.5px solid #D0D7DE', background: '#F6F8FA', display: 'flex', alignItems: 'center', fontSize: 21, fontWeight: 600}}>main ▾</div>
			<div style={{marginLeft: 'auto', fontSize: 21, color: '#59636E', fontWeight: 600}}>600 Commits</div>
		</div>
		<div style={{margin: '0 30px', border: '1.5px solid #D0D7DE', borderRadius: 14, overflow: 'hidden'}}>
			{FILES.map(([n, dir], i) => {
				const isFS = n === 'skills/find-skills';
				const h = isFS ? hl : 0;
				return (
					<div key={n} style={{height: 64, display: 'flex', alignItems: 'center', gap: 16, padding: '0 22px', borderTop: i ? '1.5px solid #E4E7EB' : undefined, background: h > 0 ? `rgba(251,234,227,${h.toFixed(2)})` : '#fff', boxShadow: h > 0 ? `inset ${6 * h}px 0 0 ${C.coral}` : undefined}}>
						<div style={{width: 30, display: 'flex', justifyContent: 'center'}}>{dir ? <FolderGlyph /> : <FileGlyph />}</div>
						<div style={{fontSize: 24, color: '#1F2328', fontWeight: isFS && h > 0.5 ? 800 : 500, width: 330}}>{n}</div>
						<div style={{flex: 1, height: 12, borderRadius: 6, background: '#EEF0F3', maxWidth: 240 - (i % 3) * 50}} />
						<div style={{marginLeft: 'auto', fontSize: 20, color: '#8A8F98'}}>{['2 days ago', 'last week', '3 days ago'][i % 3]}</div>
					</div>
				);
			})}
		</div>
	</div>
);

export const clampP = c01;
