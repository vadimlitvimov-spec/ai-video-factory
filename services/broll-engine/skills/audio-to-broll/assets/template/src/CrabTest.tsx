import React from 'react';
import {AbsoluteFill} from 'remotion';
import {Crab, Eyes, Arm, SANS, MagPix} from './ui';

const POSES: {e: Eyes; a: [Arm, Arm]; l?: [number, number]; label: string; mag?: boolean}[] = [
	{e: 'open', a: ['mid', 'mid'], label: 'open'},
	{e: 'squint', a: ['mid', 'mid'], label: 'squint > <'},
	{e: 'happy', a: ['up', 'up'], label: 'happy, arms up'},
	{e: 'wide', a: ['mid', 'up'], label: 'wow'},
	{e: 'left', a: ['mid', 'mid'], l: [1.3, 2], label: 'walk'},
	{e: 'tired', a: ['down', 'down'], label: 'tired'},
	{e: 'down', a: ['mid', 'up'], label: 'inspect', mag: true},
	{e: 'blink', a: ['mid', 'mid'], label: 'blink'},
];

export const CrabTest: React.FC = () => (
	<AbsoluteFill style={{background: '#fff', display: 'flex', flexWrap: 'wrap', alignContent: 'flex-start', padding: 40, gap: 40}}>
		{POSES.map((p) => (
			<div key={p.label} style={{width: 470, height: 400, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 26, background: '#FAFAFA', borderRadius: 24, position: 'relative'}}>
				<div style={{position: 'relative'}}>
					<Crab u={26} eyes={p.e} arms={p.a} legs={p.l} />
					{p.mag ? <div style={{position: 'absolute', left: 250, top: -50}}><MagPix u={11} /></div> : null}
				</div>
				<div style={{fontFamily: SANS, fontSize: 28, color: '#888'}}>{p.label}</div>
			</div>
		))}
	</AbsoluteFill>
);
