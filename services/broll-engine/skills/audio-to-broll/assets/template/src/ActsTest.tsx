import React from 'react';
import {AbsoluteFill} from 'remotion';
import {SANS} from './ui';
import {ClawdAct, Act} from './acts';
import {ModIcon, AnthropicWord, GitLogo, ReactLogo, TSBadge, CSSBadge, JSONBadge, MDBadge, FigmaLogo} from './logos';

const ACTS: Act[] = ['type', 'read', 'paint', 'sweep', 'inspect', 'king', 'wave', 'clap', 'trophy', 'scratch', 'jump', 'stamp'];

export const ActsTest: React.FC = () => (
	<AbsoluteFill style={{background: '#fff'}}>
		{ACTS.map((a, i) => {
			const col = i % 3, row = Math.floor(i / 3);
			const cx = 60 + col * 340, cy = 160 + row * 400;
			return (
				<React.Fragment key={a}>
					<div style={{position: 'absolute', left: cx, top: cy - 120, fontFamily: SANS, fontSize: 26, color: '#999'}}>{a}</div>
					<ClawdAct act={a} x={cx + 100} y={cy + 230} u={14} at={0} point={a === 'king' ? 0.8 : undefined} glow={a === 'read' ? '#A78BFA' : undefined} dur={1.6} walk={a === 'sweep'} />
				</React.Fragment>
			);
		})}
		<div style={{position: 'absolute', left: 40, top: 1760, display: 'flex', gap: 24, alignItems: 'center'}}>
			<ModIcon kind="progress" s={80} />
			<ModIcon kind="flow" s={80} />
			<ModIcon kind="tree" s={80} />
			<ModIcon kind="replay" s={80} />
			<GitLogo s={60} />
			<ReactLogo s={60} />
			<TSBadge s={50} />
			<CSSBadge s={50} />
			<JSONBadge s={50} />
			<MDBadge s={50} />
			<FigmaLogo s={60} />
		</div>
		<div style={{position: 'absolute', left: 40, top: 1700}}><AnthropicWord h={40} /></div>
	</AbsoluteFill>
);
