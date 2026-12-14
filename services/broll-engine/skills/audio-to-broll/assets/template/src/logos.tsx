import React from 'react';
import {C, SANS, MONO} from './ui';

/* Brand / tech marks drawn as simple vector shapes (for explainer use). */

export const AnthropicWord: React.FC<{h: number; color?: string}> = ({h, color = '#191919'}) => (
	<div style={{fontFamily: SANS, fontSize: h, fontWeight: 700, letterSpacing: `${h * 0.14}px`, color, lineHeight: 1, whiteSpace: 'nowrap'}}>ANTHROP\C</div>
);

export const GitLogo: React.FC<{s: number}> = ({s}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block'}}>
		<rect x={3.5} y={3.5} width={17} height={17} rx={3} fill="#F05033" transform="rotate(45 12 12)" />
		<path d="M9.4 7.6 L9.4 16.2 M9.4 9.6 L14.6 12.6" stroke="#fff" strokeWidth={1.7} strokeLinecap="round" fill="none" />
		<circle cx={9.4} cy={7.4} r={1.7} fill="#fff" />
		<circle cx={9.4} cy={16.6} r={1.7} fill="#fff" />
		<circle cx={14.9} cy={12.8} r={1.7} fill="#fff" />
	</svg>
);

export const ReactLogo: React.FC<{s: number; color?: string}> = ({s, color = '#61DAFB'}) => (
	<svg width={s} height={s} viewBox="-12 -12 24 24" style={{display: 'block'}}>
		{[0, 60, 120].map((a) => <ellipse key={a} rx={10.5} ry={4} fill="none" stroke={color} strokeWidth={1.4} transform={`rotate(${a})`} />)}
		<circle r={2.1} fill={color} />
	</svg>
);

const Badge: React.FC<{s: number; bg: string; fg?: string; label: string; fs?: number}> = ({s, bg, fg = '#fff', label, fs = 0.42}) => (
	<div style={{width: s, height: s, borderRadius: s * 0.2, background: bg, color: fg, display: 'flex', alignItems: 'flex-end', justifyContent: 'flex-end', padding: s * 0.1, boxSizing: 'border-box', fontFamily: SANS, fontWeight: 900, fontSize: s * fs, lineHeight: 1, flexShrink: 0}}>{label}</div>
);
export const TSBadge: React.FC<{s: number}> = ({s}) => <Badge s={s} bg="#3178C6" label="TS" />;
export const CSSBadge: React.FC<{s: number}> = ({s}) => <Badge s={s} bg="#663399" label="CSS" fs={0.3} />;
export const JSONBadge: React.FC<{s: number}> = ({s}) => <Badge s={s} bg="#F5C542" fg="#3A2E05" label="{ }" fs={0.36} />;
export const MDBadge: React.FC<{s: number}> = ({s}) => <Badge s={s} bg="#2B3137" label="M↓" fs={0.34} />;

/** file-type icon chosen by extension */
export const FileIcon: React.FC<{name: string; s: number}> = ({name, s}) => {
	if (name.endsWith('.tsx')) return <ReactLogo s={s} />;
	if (name.endsWith('.ts')) return <TSBadge s={s} />;
	if (name.endsWith('.css')) return <CSSBadge s={s} />;
	if (name.endsWith('.json')) return <JSONBadge s={s} />;
	if (name.endsWith('.md')) return <MDBadge s={s} />;
	return null;
};

export const FigmaLogo: React.FC<{s: number}> = ({s}) => (
	<svg width={s * 0.66} height={s} viewBox="0 0 38 57" style={{display: 'block'}}>
		<path d="M19 0H9.5a9.5 9.5 0 0 0 0 19H19z" fill="#F24E1E" />
		<path d="M19 0h9.5a9.5 9.5 0 0 1 0 19H19z" fill="#FF7262" />
		<path d="M19 19H9.5a9.5 9.5 0 0 0 0 19H19z" fill="#A259FF" />
		<circle cx={28.5} cy={28.5} r={9.5} fill="#1ABCFE" />
		<path d="M9.5 38H19v9.5A9.5 9.5 0 1 1 9.5 38z" fill="#0ACF83" />
	</svg>
);

/* ---------- mod icons (app-icon style badges for the three mods + Savvy Flow) ---------- */
export type ModKind = 'progress' | 'flow' | 'tree' | 'replay';
const MOD_BG: Record<ModKind, [string, string]> = {
	progress: ['#F0956F', '#C9583A'],
	flow: ['#9A8CFF', '#5B4BE0'],
	tree: ['#3BD49A', '#0E9F6E'],
	replay: ['#E5544B', '#9E1F18'],
};
export const ModIcon: React.FC<{kind: ModKind; s: number}> = ({kind, s}) => {
	const [a, b] = MOD_BG[kind];
	const id = `mg-${kind}`;
	return (
		<svg width={s} height={s} viewBox="0 0 48 48" style={{display: 'block', flexShrink: 0, filter: `drop-shadow(0 ${s * 0.06}px ${s * 0.12}px rgba(10,10,20,.22))`}}>
			<defs>
				<linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
					<stop offset="0" stopColor={a} />
					<stop offset="1" stopColor={b} />
				</linearGradient>
			</defs>
			<rect width={48} height={48} rx={12} fill={`url(#${id})`} />
			<rect x={2} y={2} width={44} height={22} rx={10} fill="#fff" opacity={0.12} />
			{kind === 'progress' ? (
				<>
					<circle cx={24} cy={24} r={13} fill="none" stroke="#fff" strokeOpacity={0.3} strokeWidth={5} />
					<path d="M24 11 A13 13 0 1 1 11.6 28" fill="none" stroke="#fff" strokeWidth={5} strokeLinecap="round" />
					<path d="M19 24.5l3.6 3.6L29.5 21" fill="none" stroke="#fff" strokeWidth={3.2} strokeLinecap="round" strokeLinejoin="round" />
				</>
			) : null}
			{kind === 'flow' ? (
				<>
					<circle cx={13} cy={15} r={4.5} fill="#fff" />
					<circle cx={35} cy={15} r={4.5} fill="#fff" opacity={0.85} />
					<circle cx={24} cy={34} r={4.5} fill="#fff" opacity={0.85} />
					<path d="M17.5 15h12 M15 19l7 11 M33 19l-7 11" stroke="#fff" strokeWidth={2.6} strokeLinecap="round" />
				</>
			) : null}
			{kind === 'tree' ? (
				<>
					<rect x={10} y={9} width={9} height={7} rx={2} fill="#fff" />
					<path d="M14.5 16v20 M14.5 23h9 M14.5 33h9" stroke="#fff" strokeWidth={2.6} strokeLinecap="round" fill="none" />
					<rect x={25} y={19.5} width={13} height={7} rx={2} fill="#fff" opacity={0.9} />
					<rect x={25} y={29.5} width={13} height={7} rx={2} fill="#fff" opacity={0.9} />
				</>
			) : null}
			{kind === 'replay' ? (
				<>
					<path d="M6 8 Q12 26 9 42 L4 42 L4 8z M42 8 Q36 26 39 42 L44 42 L44 8z" fill="#fff" opacity={0.28} />
					<path d="M19 15 L33 24 L19 33z" fill="#fff" />
					<path d="M13.5 30 A11.5 11.5 0 1 0 14 17" fill="none" stroke="#fff" strokeWidth={2.4} strokeLinecap="round" opacity={0.85} />
				</>
			) : null}
		</svg>
	);
};

export const ModChip: React.FC<{kind: ModKind; label: string; s?: number}> = ({kind, label, s = 40}) => (
	<div style={{display: 'flex', alignItems: 'center', gap: 12}}>
		<ModIcon kind={kind} s={s} />
		<span style={{fontFamily: MONO, fontWeight: 800, fontSize: s * 0.7, color: C.ink}}>{label}</span>
	</div>
);

/* ---------- real brand marks (monochrome paths) ---------- */
const MARKS = {
	adobe: 'M13.966 22.624l-1.69-4.281H8.122l3.892-9.144 5.662 13.425zM8.884 1.376H0v21.248zm15.116 0h-8.884L24 22.624Z',
	cursor: 'M11.503.131 1.891 5.678a.84.84 0 0 0-.42.726v11.188c0 .3.162.575.42.724l9.609 5.55a1 1 0 0 0 .998 0l9.61-5.55a.84.84 0 0 0 .42-.724V6.404a.84.84 0 0 0-.42-.726L12.497.131a1.01 1.01 0 0 0-.996 0M2.657 6.338h18.55c.263 0 .43.287.297.515L12.23 22.918c-.062.107-.229.064-.229-.06V12.335a.59.59 0 0 0-.295-.51l-9.11-5.257c-.109-.063-.064-.23.061-.23',
	gemini: 'M11.04 19.32Q12 21.51 12 24q0-2.49.93-4.68.96-2.19 2.58-3.81t3.81-2.55Q21.51 12 24 12q-2.49 0-4.68-.93a12.3 12.3 0 0 1-3.81-2.58 12.3 12.3 0 0 1-2.58-3.81Q12 2.49 12 0q0 2.49-.96 4.68-.93 2.19-2.55 3.81a12.3 12.3 0 0 1-3.81 2.58Q2.49 12 0 12q2.49 0 4.68.96 2.19.93 3.81 2.55t2.55 3.81',
	x: 'M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z',
	openai: 'M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z',
	rea: 'M9 7h7.5c5 0 7.5 2.3 7.5 6.2 0 2.8-1.4 4.7-4 5.6L25 25h-5l-4.5-5.8H13V25H9zm4 3.5v5.2h3.5c2.3 0 3.5-.8 3.5-2.6s-1.2-2.6-3.5-2.6z',
};
export const Mark: React.FC<{k: keyof typeof MARKS; s: number; color?: string}> = ({k: name, s, color = '#111'}) => (
	<svg width={s} height={s} viewBox="0 0 24 24" style={{display: 'block', flexShrink: 0}}><path d={MARKS[name]} fill={color} /></svg>
);
/** the REA favicon, as published on rea.tools */
