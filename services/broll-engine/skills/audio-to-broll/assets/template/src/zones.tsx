import React from 'react';
import {useT} from './ui';
import {SEGMENTS} from '../segments';

// Where the presenter stands, from the order's montage. Times are on the voice clock.
export type Mode = 'V' | 'S' | 'A';
export type Seg = {mode: Mode; start: number; end: number};

export const modeAt = (t: number): Mode => (SEGMENTS as Seg[]).find((s) => t >= s.start && t < s.end)?.mode ?? 'V';

/** Stage per mode. S: the presenter is composited over this video below y 960, anything there shows around her. */
export const STAGE = {
	V: {x0: 80, x1: 1000, y0: 440, y1: 1600},
	S: {x0: 80, x1: 1000, y0: 440, y1: 950},
};

/** Critic stills only: what the presenter will cover. Never reaches the render (voice is on there). */
export const AvatarGuide: React.FC = () => {
	const t = useT();
	const mode = modeAt(t);
	if (mode === 'V') return null;
	if (mode === 'A') {
		return (
			<div style={{position: 'absolute', inset: 0, background: 'rgba(40,40,48,.82)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff', font: '700 64px Inter, sans-serif'}}>
				ведущая
			</div>
		);
	}
	return (
		<>
			<div style={{position: 'absolute', left: 16, right: 16, top: 1180, bottom: 0, borderRadius: '60px 60px 0 0', background: 'rgba(40,40,48,.72)'}} />
			<div style={{position: 'absolute', left: 360, width: 360, top: 1000, height: 420, borderRadius: '50% 50% 40% 40%', background: 'rgba(40,40,48,.72)'}} />
			<div style={{position: 'absolute', left: 0, right: 0, top: 960, height: 4, background: '#FF2020'}} />
		</>
	);
};
