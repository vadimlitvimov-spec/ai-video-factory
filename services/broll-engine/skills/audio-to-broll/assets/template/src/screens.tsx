import React from 'react';
import {random} from 'remotion';
import {C, SANS, MONO, useT, k, pop, c01, EO, Win, Crab, GitHubMark, StarIcon, HeartIcon, SearchIcon, Asterisk} from './ui';
import {FileIcon} from './logos';

/* Ready-made FILLED screens. A window must read as a real product from its first frame:
 * real names, real numbers, real text. Grey skeleton blocks never stay on screen. */

const tl = (sz = 23, col = '#D4D4D9'): React.CSSProperties => ({fontFamily: MONO, fontSize: sz, color: col, whiteSpace: 'pre', lineHeight: '40px'});

/* ---------- Claude Code terminal: grows with its content, scrolls when full ---------- */
export type TLine = {at?: number; kind?: 'user' | 'tool' | 'sub' | 'ok' | 'add' | 'del' | 'plain'; name?: string; text: string};
const lineH = (l: TLine) => (l.kind === 'user' ? 60 : 42);
const appear = (t: number, l: TLine) => (l.at === undefined ? 1 : k(t, l.at, l.at + 0.2, 0, 1, EO));
const TermLine: React.FC<{l: TLine}> = ({l}) => {
	switch (l.kind) {
		case 'user': return <div style={{...tl(23, '#EDEDF0'), background: '#2D2D33', borderRadius: 10, padding: '6px 14px', display: 'inline-block', lineHeight: '36px'}}>{'> ' + l.text}</div>;
		case 'tool': return <div style={tl()}><span style={{color: C.coral}}>● </span><b style={{color: '#fff'}}>{l.name}</b>({l.text})</div>;
		case 'ok': return <div style={tl()}><span style={{color: '#3DD68C'}}>● </span>{l.text}</div>;
		case 'sub': return <div style={tl(23, '#9A9AA2')}>{'  ⎿ ' + l.text}</div>;
		case 'add': return <div style={{...tl(22, '#7EE8A8'), background: 'rgba(34,197,94,.14)', borderRadius: 6, padding: '0 10px'}}>{'+ ' + l.text}</div>;
		case 'del': return <div style={{...tl(22, '#FF9A9D'), background: 'rgba(229,72,77,.15)', borderRadius: 6, padding: '0 10px'}}>{'− ' + l.text}</div>;
		default: return <div style={tl()}>{l.text}</div>;
	}
};
/** lines without `at` are history: they are on screen from the first frame, so the terminal is never empty */
export const Term: React.FC<{
	x: number; y: number; w: number; lines: TLine[]; maxBody?: number; path?: string; model?: string; title?: string;
	input?: {text: string; a: number; b: number; sent?: number}; ghost?: number; glow?: string; hint?: string;
}> = ({x, y, w, lines, maxBody = 460, path = '~/project', model = 'Opus 5.5', title, input, ghost, glow, hint = 'опиши задачу…'}) => {
	const t = useT();
	const body = lines.reduce((s, l) => s + lineH(l) * appear(t, l), 0);
	const shown = Math.min(body, maxBody), scroll = Math.max(0, body - maxBody);
	const h = 60 + 126 + shown + 14 + 84 + 46;
	const typing = !!input && t >= input.a && (input.sent === undefined || t < input.sent);
	const txt = input && typing ? input.text.slice(0, Math.ceil(input.text.length * c01((t - input.a) / (input.b - input.a)))) : '';
	const flash = input?.sent !== undefined ? Math.max(0, 1 - Math.abs(t - input.sent) / 0.22) : 0;
	return (
		<Win x={x} y={y} w={w} h={h} dark title={title ?? `Claude Code — ${path}`} ghost={ghost} glow={glow}>
			<div style={{position: 'absolute', left: 30, top: 24, display: 'flex', gap: 20, alignItems: 'center'}}>
				<Crab u={7} outline={false} shadow={false} />
				<div>
					<div style={{fontFamily: SANS, fontSize: 28, fontWeight: 800, color: '#fff'}}>Claude Code <span style={{color: '#77777F', fontWeight: 500, fontSize: 21}}>v2.1</span></div>
					<div style={{fontFamily: MONO, fontSize: 20, color: '#88888F', marginTop: 3}}>{model} · {path}</div>
				</div>
			</div>
			<div style={{position: 'absolute', left: 30, right: 30, top: 126, height: shown, overflow: 'hidden'}}>
				<div style={{transform: `translateY(${-scroll}px)`}}>
					{lines.map((l, i) => {
						const a = appear(t, l);
						if (a <= 0) return null;
						return <div key={i} style={{height: lineH(l) * a, opacity: a, transform: `translateY(${(1 - a) * 10}px)`}}><TermLine l={l} /></div>;
					})}
				</div>
			</div>
			<div style={{position: 'absolute', left: 30, right: 30, top: 126 + shown + 14, height: 84, borderRadius: 14, border: `2px solid ${flash > 0 ? `rgba(217,119,87,${(0.4 + 0.6 * flash).toFixed(2)})` : '#3A3A40'}`, display: 'flex', alignItems: 'center', paddingLeft: 22, boxSizing: 'border-box', fontFamily: MONO, fontSize: 24, color: '#F2F2F4', whiteSpace: 'pre'}}>
				<span style={{color: '#8A8A92'}}>{'> '}</span>{txt}
				<span style={{display: 'inline-block', width: 13, height: 28, background: C.coral, marginLeft: 2, opacity: typing || Math.floor(t * 2.4) % 2 === 0 ? 1 : 0}} />
				{!txt ? <span style={{color: '#5A5A62', marginLeft: 10}}>{hint}</span> : null}
			</div>
			<div style={{position: 'absolute', left: 32, top: 126 + shown + 14 + 92, fontFamily: MONO, fontSize: 18, color: C.coral}}>▸▸ auto mode on</div>
		</Win>
	);
};

/* ---------- GitHub repository page ---------- */
export type RepoFile = {n: string; dir?: boolean; msg: string; age: string};
const FolderG = () => <svg width={30} height={26} viewBox="0 0 16 14"><path d="M1 2.5A1.5 1.5 0 0 1 2.5 1h3.4l1.5 1.6h6.1A1.5 1.5 0 0 1 15 4.1v7.4a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 11.5z" fill="#54AEFF" /></svg>;
const FileG = () => <svg width={24} height={28} viewBox="0 0 13 16"><path d="M2 1h6l4 4v9.5a.5.5 0 0 1-.5.5h-9.5a.5.5 0 0 1-.5-.5V1.5A.5.5 0 0 1 2 1z" fill="none" stroke="#7D8590" strokeWidth={1.3} /></svg>;
/** data from the real page: put the real org, repo, about, numbers and files here. starOn 0→1 lights the Star button. */
export const RepoPage: React.FC<{org: string; repo: string; about: string; stars: string; forks: string; license?: string; commits?: string; files: RepoFile[]; hl?: string; hlP?: number; starOn?: number; avatar?: React.ReactNode}> = ({
	org, repo, about, stars, forks, license = 'MIT license', commits, files, hl, hlP = 0, starOn = 0, avatar,
}) => (
	<div style={{position: 'absolute', inset: 0, background: '#fff', fontFamily: SANS}}>
		<div style={{height: 78, borderBottom: '1.5px solid #E4E7EB', background: '#F6F8FA', display: 'flex', alignItems: 'center', gap: 18, padding: '0 30px'}}>
			<GitHubMark s={44} />
			<div style={{fontSize: 25, color: '#1F2328'}}>{org} <span style={{color: '#8A8F98'}}>/</span> <b>{repo}</b></div>
			<div style={{marginLeft: 'auto', width: 220, height: 44, borderRadius: 10, border: '1.5px solid #D0D7DE', color: '#8A8F98', fontSize: 20, display: 'flex', alignItems: 'center', paddingLeft: 14}}>Type / to search</div>
		</div>
		<div style={{padding: '24px 30px 0'}}>
			<div style={{display: 'flex', alignItems: 'center', gap: 16}}>
				<div style={{width: 54, height: 54, borderRadius: 27, background: '#1F2328', overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff', fontWeight: 800, fontSize: 26}}>{avatar ?? org[0].toUpperCase()}</div>
				<div style={{fontSize: 34, color: '#0969DA'}}>{org} <span style={{color: '#8A8F98'}}>/</span> <b>{repo}</b></div>
				<div style={{border: '1.5px solid #D0D7DE', borderRadius: 20, padding: '2px 14px', fontSize: 19, color: '#59636E'}}>Public</div>
			</div>
			<div style={{fontSize: 25, color: '#3a3f46', marginTop: 16}}>{about}</div>
			<div style={{display: 'flex', gap: 14, marginTop: 18, alignItems: 'center'}}>
				{[['Watch', ''], ['Fork', forks], ['Star', stars]].map(([l, n]) => {
					const on = l === 'Star' ? starOn : 0;
					return (
						<div key={l} style={{display: 'flex', alignItems: 'center', gap: 10, height: 50, padding: '0 16px', borderRadius: 12, border: `1.5px solid ${on > 0.5 ? '#E3A72F' : '#D0D7DE'}`, background: on > 0.5 ? '#FFF8E6' : '#F6F8FA', fontSize: 22, fontWeight: 600, color: '#1F2328', transform: `scale(${1 + 0.14 * on})`}}>
							{l === 'Star' ? <StarIcon s={22} color={on > 0.5 ? '#E3A72F' : '#8A8F98'} /> : null}
							{l}
							{n ? <span style={{background: '#E4E7EB', borderRadius: 12, padding: '2px 10px', fontSize: 20}}>{n}</span> : null}
						</div>
					);
				})}
				<div style={{marginLeft: 'auto', fontSize: 21, color: '#59636E'}}>{license}</div>
			</div>
		</div>
		<div style={{display: 'flex', gap: 34, padding: '0 30px', marginTop: 18, borderBottom: '1.5px solid #E4E7EB', fontSize: 23, color: '#59636E'}}>
			{['Code', 'Issues', 'Pull requests', 'Actions'].map((tb, i) => (
				<div key={tb} style={{padding: '12px 0 14px', borderBottom: i === 0 ? '4px solid #FD8C73' : '4px solid transparent', color: i === 0 ? '#1F2328' : undefined, fontWeight: i === 0 ? 700 : 500}}>{tb}</div>
			))}
		</div>
		<div style={{display: 'flex', alignItems: 'center', padding: '14px 30px'}}>
			<div style={{height: 46, padding: '0 16px', borderRadius: 10, border: '1.5px solid #D0D7DE', background: '#F6F8FA', display: 'flex', alignItems: 'center', fontSize: 21, fontWeight: 600}}>main ▾</div>
			<div style={{marginLeft: 'auto', height: 46, padding: '0 16px', borderRadius: 10, background: '#1F883D', color: '#fff', display: 'flex', alignItems: 'center', fontSize: 21, fontWeight: 700}}>{'<> Code ▾'}</div>
			{commits ? <div style={{marginLeft: 18, fontSize: 21, color: '#59636E', fontWeight: 600}}>{commits} Commits</div> : null}
		</div>
		<div style={{margin: '0 30px', border: '1.5px solid #D0D7DE', borderRadius: 14, overflow: 'hidden'}}>
			{files.map((f, i) => {
				const h = f.n === hl ? hlP : 0;
				return (
					<div key={f.n} style={{height: 62, display: 'flex', alignItems: 'center', gap: 14, padding: '0 20px', borderTop: i ? '1.5px solid #E4E7EB' : undefined, background: h > 0 ? `rgba(251,234,227,${h.toFixed(2)})` : '#fff', boxShadow: h > 0 ? `inset ${6 * h}px 0 0 ${C.coral}` : undefined}}>
						<div style={{width: 30, display: 'flex', justifyContent: 'center'}}>{f.dir ? <FolderG /> : <FileG />}</div>
						<div style={{fontSize: 23, color: '#1F2328', fontWeight: h > 0.5 ? 800 : 500, width: 300, overflow: 'hidden', whiteSpace: 'nowrap'}}>{f.n}</div>
						<div style={{flex: 1, fontSize: 21, color: '#59636E', overflow: 'hidden', whiteSpace: 'nowrap'}}>{f.msg}</div>
						<div style={{fontSize: 20, color: '#8A8F98', marginLeft: 12}}>{f.age}</div>
					</div>
				);
			})}
		</div>
	</div>
);

/* ---------- spreadsheet ---------- */
/** rows[0] is the header. With `at` cells fill one by one; hl marks the active cell [row, col]. */
export const Sheet: React.FC<{cols: string[]; rows: (string | number)[][]; at?: number; step?: number; formula?: string; hl?: [number, number]; accent?: string; colW?: number[]; size?: number}> = ({
	cols, rows, at, step = 0.012, formula = '', hl, accent = '#147A40', colW, size = 22,
}) => {
	const t = useT();
	const cw = colW ?? cols.map(() => 150);
	return (
		<div style={{position: 'absolute', inset: 0, background: '#fff', fontFamily: SANS}}>
			<div style={{height: 56, background: accent, display: 'flex', alignItems: 'center', gap: 28, padding: '0 22px', color: '#fff', fontSize: 21, fontWeight: 600}}>
				{['Home', 'Insert', 'Formulas', 'Data', 'View'].map((m, i) => <span key={m} style={{opacity: i === 2 ? 1 : 0.75, borderBottom: i === 2 ? '3px solid #fff' : undefined, paddingBottom: 2}}>{m}</span>)}
			</div>
			<div style={{height: 56, borderBottom: '1.5px solid #E2E5E9', display: 'flex', alignItems: 'center', gap: 14, padding: '0 16px', background: '#F7F8F9'}}>
				<div style={{width: 70, height: 36, border: '1.5px solid #D5D9DE', borderRadius: 6, fontFamily: MONO, fontSize: 19, display: 'flex', alignItems: 'center', justifyContent: 'center', background: '#fff'}}>{hl ? `${String.fromCharCode(65 + hl[1])}${hl[0] + 1}` : 'A1'}</div>
				<div style={{fontFamily: 'Georgia, serif', fontStyle: 'italic', fontSize: 23, color: '#6A7078'}}>fx</div>
				<div style={{flex: 1, height: 36, border: '1.5px solid #D5D9DE', borderRadius: 6, fontFamily: MONO, fontSize: 20, display: 'flex', alignItems: 'center', paddingLeft: 12, background: '#fff', color: '#1F2328', overflow: 'hidden', whiteSpace: 'nowrap'}}>{formula}</div>
			</div>
			<div style={{display: 'flex', height: 34, background: '#EEF0F2', borderBottom: '1.5px solid #D5D9DE'}}>
				<div style={{width: 46, borderRight: '1.5px solid #D5D9DE'}} />
				{cols.map((_, c) => <div key={c} style={{width: cw[c], borderRight: '1.5px solid #D5D9DE', textAlign: 'center', fontSize: 18, lineHeight: '34px', color: '#6A7078', fontWeight: 600}}>{String.fromCharCode(65 + c)}</div>)}
			</div>
			{rows.map((row, r) => (
				<div key={r} style={{display: 'flex', height: 50, borderBottom: '1.5px solid #E7E9EC'}}>
					<div style={{width: 46, background: '#EEF0F2', borderRight: '1.5px solid #D5D9DE', textAlign: 'center', fontSize: 18, lineHeight: '50px', color: '#6A7078'}}>{r + 1}</div>
					{row.map((v, c) => {
						const a = at === undefined ? 1 : k(t, at + (r * cols.length + c) * step, at + (r * cols.length + c) * step + 0.14);
						const active = hl && hl[0] === r && hl[1] === c;
						const num = typeof v === 'number';
						return (
							<div key={c} style={{position: 'relative', width: cw[c], borderRight: '1.5px solid #E7E9EC', boxSizing: 'border-box', padding: '0 10px', fontSize: size, lineHeight: '50px', fontWeight: r === 0 ? 800 : 500, background: r === 0 ? `${accent}1F` : undefined, color: r === 0 ? accent : '#1F2328', textAlign: num ? 'right' : 'left', fontVariantNumeric: 'tabular-nums', opacity: a, whiteSpace: 'nowrap', overflow: 'hidden'}}>
								{num ? (v as number).toLocaleString('ru-RU') : v}
								{active ? <div style={{position: 'absolute', inset: -2, border: `3px solid ${accent}`}} /> : null}
							</div>
						);
					})}
				</div>
			))}
		</div>
	);
};

/* ---------- code editor ---------- */
const KW = /(\/\/.*$|#.*$|"[^"]*"|'[^']*'|`[^`]*`|\b0x[\da-f]+\b|\b\d[\d.]*\b|\b(?:const|let|var|function|return|if|else|for|of|in|import|from|export|class|async|await|new|void|float|int|def|mov|ldr|str|bl|ret|cmp|stp|ldp|adrp|add|sub)\b|\b[A-Za-z_]\w*(?=\())/g;
const tokens = (s: string) => {
	const out: React.ReactNode[] = [];
	let last = 0;
	s.replace(KW, (m, _g, i: number) => {
		out.push(s.slice(last, i));
		const col = m.startsWith('//') || m.startsWith('#') ? '#6A737D' : /^["'`]/.test(m) ? '#A5D6A7' : /^(0x|\d)/.test(m) ? '#F2B880' : /\w$/.test(m) && s[i + m.length] === '(' ? '#7FB7FF' : '#C9A7FF';
		out.push(<span key={i} style={{color: col}}>{m}</span>);
		last = i + m.length;
		return m;
	});
	out.push(s.slice(last));
	return out;
};
export type CodeLine = string | {s: string; kind?: 'add' | 'del' | 'hl'; at?: number};
/** dark editor with tabs, line numbers and syntax colours. `at`+`step`: lines type in one by one. offset scrolls by lines. */
export const CodeView: React.FC<{lines: CodeLine[]; tabs?: string[]; size?: number; at?: number; step?: number; first?: number; offset?: number}> = ({lines, tabs = ['main.ts'], size = 23, at, step = 0.08, first = 1, offset = 0}) => {
	const t = useT();
	const lh = size * 1.72;
	return (
		<div style={{position: 'absolute', inset: 0, background: '#17171A'}}>
			<div style={{height: 54, background: '#202024', display: 'flex'}}>
				{tabs.map((tb, i) => (
					<div key={tb} style={{display: 'flex', alignItems: 'center', gap: 10, padding: '0 20px', background: i === 0 ? '#17171A' : 'transparent', fontFamily: MONO, fontSize: 21, color: i === 0 ? '#EDEDF0' : '#77777F', borderTop: i === 0 ? `3px solid ${C.coral}` : '3px solid transparent'}}>
						<FileIcon name={tb} s={24} />{tb}
					</div>
				))}
			</div>
			<div style={{position: 'absolute', left: 0, right: 0, top: 66, bottom: 0, overflow: 'hidden'}}>
				<div style={{transform: `translateY(${-offset * lh}px)`}}>
					{lines.map((ln, i) => {
						const l = typeof ln === 'string' ? {s: ln} : ln;
						const when = l.at ?? (at === undefined ? undefined : at + i * step);
						const a = when === undefined ? 1 : k(t, when, when + 0.16);
						const bg = l.kind === 'add' ? 'rgba(34,197,94,.16)' : l.kind === 'del' ? 'rgba(229,72,77,.18)' : l.kind === 'hl' ? 'rgba(217,119,87,.24)' : undefined;
						return (
							<div key={i} style={{display: 'flex', height: lh, alignItems: 'center', background: a > 0 ? bg : undefined, opacity: a, boxShadow: l.kind === 'hl' ? `inset 5px 0 0 ${C.coral}` : undefined}}>
								<div style={{width: 62, textAlign: 'right', paddingRight: 18, fontFamily: MONO, fontSize: size * 0.82, color: '#55555C', flexShrink: 0}}>{first + i}</div>
								<div style={{fontFamily: MONO, fontSize: size, color: '#D4D4D9', whiteSpace: 'pre'}}>{tokens(l.s)}</div>
							</div>
						);
					})}
				</div>
			</div>
		</div>
	);
};

/* ---------- illustration instead of a grey block ---------- */
export const Thumb: React.FC<{w: number; h: number; seed?: number; kind?: 'photo' | 'chart' | 'ui'; r?: number}> = ({w, h, seed = 1, kind = 'photo', r = 14}) => {
	const hue = Math.floor(random(`th${seed}`) * 360);
	if (kind === 'chart') {
		return (
			<div style={{width: w, height: h, borderRadius: r, background: `hsl(${hue} 60% 96%)`, display: 'flex', alignItems: 'flex-end', gap: w * 0.05, padding: w * 0.08, boxSizing: 'border-box'}}>
				{[0.4, 0.65, 0.5, 0.85, 0.7, 1].map((v, i) => <div key={i} style={{flex: 1, height: `${v * 100}%`, borderRadius: 4, background: `hsl(${hue} 65% ${48 + i * 3}%)`}} />)}
			</div>
		);
	}
	if (kind === 'ui') {
		return (
			<div style={{width: w, height: h, borderRadius: r, background: `hsl(${hue} 70% 94%)`, padding: w * 0.08, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: h * 0.08}}>
				<div style={{height: h * 0.2, width: '70%', borderRadius: 5, background: `hsl(${hue} 60% 55%)`}} />
				<div style={{height: h * 0.1, width: '95%', borderRadius: 4, background: `hsl(${hue} 40% 78%)`}} />
				<div style={{height: h * 0.1, width: '80%', borderRadius: 4, background: `hsl(${hue} 40% 78%)`}} />
				<div style={{height: h * 0.22, width: '42%', borderRadius: 7, background: `hsl(${(hue + 150) % 360} 65% 55%)`, marginTop: 'auto'}} />
			</div>
		);
	}
	return (
		<svg width={w} height={h} viewBox="0 0 120 80" preserveAspectRatio="xMidYMid slice" style={{borderRadius: r, display: 'block'}}>
			<rect width={120} height={80} fill={`hsl(${hue} 70% 82%)`} />
			<circle cx={90} cy={22} r={11} fill={`hsl(${(hue + 40) % 360} 90% 72%)`} />
			<path d="M0 62 L34 30 L58 54 L80 36 L120 66 V80 H0Z" fill={`hsl(${(hue + 170) % 360} 40% 50%)`} />
			<path d="M0 72 L28 54 L60 70 L92 56 L120 74 V80 H0Z" fill={`hsl(${(hue + 170) % 360} 45% 38%)`} />
		</svg>
	);
};

/* ---------- generic product UI: sidebar + content ---------- */
export const AppShell: React.FC<{side: string[]; active?: number; accent?: string; sideBg?: string; children: React.ReactNode}> = ({side, active = 0, accent = C.blue, sideBg = '#F4F4F7', children}) => (
	<div style={{position: 'absolute', inset: 0, display: 'flex', background: '#fff'}}>
		<div style={{width: 250, background: sideBg, padding: '18px 12px', boxSizing: 'border-box', flexShrink: 0}}>
			{side.map((s, i) => (
				<div key={s} style={{height: 54, borderRadius: 12, display: 'flex', alignItems: 'center', padding: '0 14px', marginBottom: 6, background: i === active ? accent : 'transparent', color: i === active ? '#fff' : '#55555C', fontFamily: SANS, fontSize: 22, fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden'}}>{s}</div>
			))}
		</div>
		<div style={{flex: 1, position: 'relative', overflow: 'hidden'}}>{children}</div>
	</div>
);

/* ---------- Claude chat (desktop) ---------- */
export type ChatMsg = {at?: number; who: 'you' | 'claude'; text: string; card?: React.ReactNode};
export const ClaudeChat: React.FC<{msgs: ChatMsg[]; input?: string; title?: string}> = ({msgs, input = '', title = 'Чем помочь?'}) => {
	const t = useT();
	return (
		<div style={{position: 'absolute', inset: 0, background: '#FAF9F5', fontFamily: SANS, padding: '26px 30px', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 16}}>
			{!msgs.length ? <div style={{display: 'flex', alignItems: 'center', gap: 14, justifyContent: 'center', marginTop: 60, fontSize: 40, fontWeight: 500, color: '#3A3A3A', fontFamily: 'Georgia, serif'}}><Asterisk size={44} />{title}</div> : null}
			{msgs.map((m, i) => {
				const a = m.at === undefined ? 1 : k(t, m.at, m.at + 0.25);
				if (a <= 0) return null;
				return (
					<div key={i} style={{alignSelf: m.who === 'you' ? 'flex-end' : 'flex-start', maxWidth: '86%', opacity: a, transform: `translateY(${(1 - a) * 18}px)`, display: 'flex', gap: 12}}>
						{m.who === 'claude' ? <div style={{marginTop: 6}}><Asterisk size={34} rot={t * 20} /></div> : null}
						<div>
							<div style={{background: m.who === 'you' ? '#EFEBE3' : 'transparent', borderRadius: 18, padding: m.who === 'you' ? '12px 20px' : '6px 0', fontSize: 27, lineHeight: 1.35, color: '#2A2A2A'}}>{m.text}</div>
							{m.card}
						</div>
					</div>
				);
			})}
			<div style={{marginTop: 'auto', height: 86, background: '#fff', border: '1.5px solid #E5E2DA', borderRadius: 20, display: 'flex', alignItems: 'center', padding: '0 22px', fontSize: 26, color: input ? '#2A2A2A' : '#A8A49A'}}>{input || 'Напишите Claude…'}</div>
		</div>
	);
};

/* ---------- final CTA: comments panel ---------- */
const Av: React.FC<{s: number; c: string; l: string}> = ({s, c, l}) => (
	<div style={{width: s, height: s, borderRadius: s / 2, background: c, color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontWeight: 800, fontSize: s * 0.42, flexShrink: 0}}>{l}</div>
);
const Row: React.FC<{n: string; c: string; txt: string; l: number; tm: string; heart?: number; me?: boolean}> = ({n, c, txt, l, tm, heart = 0, me}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 20, height: 112, padding: '0 36px'}}>
		<Av s={64} c={c} l={n[0].toUpperCase()} />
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
/** word = what the viewer must write; a = typing start, sent = time of sending */
export const CommentsPanel: React.FC<{x: number; y: number; w?: number; h?: number; word: string; a: number; sent: number}> = ({x, y, w = 900, h = 840, word, a, sent}) => {
	const t = useT();
	const others = [
		{n: 'dima.edit', c: '#F59E0B', txt: word, l: 14, tm: '2 мин'},
		{n: 'lena.ai', c: '#8B5CF6', txt: word, l: 11, tm: '3 мин'},
		{n: 'kirill_dev', c: '#10B981', txt: `${word}, срочно`, l: 7, tm: '5 мин'},
		{n: 'anya.reels', c: '#3B82F6', txt: word, l: 4, tm: '6 мин'},
	];
	const n = t < a ? 0 : Math.min(word.length, Math.ceil((word.length * (t - a)) / Math.max(0.1, sent - a - 0.1)));
	const isSent = t >= sent;
	const P = k(t, sent, sent + 0.26);
	const heart = pop(t, sent + 0.26, 0.35, 2.4);
	return (
		<div style={{position: 'absolute', left: x, top: y, width: w, height: h, background: '#fff', borderRadius: 38, border: '1.5px solid #ECECF0', boxShadow: '0 44px 90px rgba(10,10,20,.15)', overflow: 'hidden'}}>
			<div style={{position: 'absolute', left: w / 2 - 40, top: 16, width: 80, height: 8, borderRadius: 4, background: '#D9D9DE'}} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 42, textAlign: 'center', fontFamily: SANS, fontSize: 30, fontWeight: 800, color: C.ink}}>Комментарии</div>
			<div style={{position: 'absolute', left: 0, right: 0, top: 104, height: 2, background: '#F0F0F3'}} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 112, height: h - 112 - 124, overflow: 'hidden'}}>
				{P > 0 ? <div style={{position: 'absolute', left: 0, right: 0, top: 6 + (P - 1) * 40, opacity: P, background: 'rgba(251,234,227,1)'}}><Row n="ты" c={C.coral} txt={word} l={heart > 0 ? 1 : 0} tm="сейчас" heart={heart} me /></div> : null}
				{others.map((m, i) => <div key={i} style={{position: 'absolute', left: 0, right: 0, top: 6 + i * 112 + 112 * P}}><Row {...m} /></div>)}
			</div>
			<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 124, borderTop: '2px solid #F0F0F3', display: 'flex', alignItems: 'center', gap: 18, padding: '0 30px'}}>
				<Av s={60} c={C.coral} l="Т" />
				<div style={{flex: 1, height: 74, borderRadius: 37, background: '#F3F3F6', display: 'flex', alignItems: 'center', paddingLeft: 28, fontFamily: SANS, fontSize: 30, fontWeight: 600, color: C.ink}}>
					{!isSent && n > 0 ? <>{word.slice(0, n)}<span style={{display: 'inline-block', width: 3, height: 34, background: C.coral, marginLeft: 3}} /></> : <span style={{color: '#A0A0A7', fontWeight: 500}}>Добавьте комментарий…</span>}
				</div>
				<div style={{width: 74, height: 74, borderRadius: 37, background: n > 0 && !isSent ? C.coral : '#E6E6EA', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
					<svg width={34} height={34} viewBox="0 0 24 24"><path d="M12 19V5m0 0l-6 6m6-6l6 6" fill="none" stroke="#fff" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" /></svg>
				</div>
			</div>
		</div>
	);
};

export {SearchIcon};
