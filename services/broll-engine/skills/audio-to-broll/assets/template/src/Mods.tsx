import React from 'react';
import {AbsoluteFill, Audio, staticFile} from 'remotion';
import {SANS} from './ui';
import {M1, M2, M4, M5, AsteriskWipe} from './modsA';
import {M3} from './modsM3';
import {M6, M7, M8, M9} from './modsB';
import {M10, M11, M12, M13, M14, M15} from './modsC';
import {Sfx, Ev, typing} from './sfx';

export const MODS_DURATION = 1788; // 59.6 s @ 30 fps

const P = (t: number, v = 0.24): Ev => ['pop', t, v];
const W = (t: number, v = 0.28): Ev => ['whoosh', t, v];
const K = (t: number, v = 0.42): Ev => ['click', t, v];
const MODS_SFX: Ev[] = [
	// transitions
	W(2.72, 0.36), W(4.14, 0.16), W(9.1), W(10.42, 0.18), W(14.0, 0.3), W(16.78, 0.18), W(24.58), W(30.0, 0.3),
	W(40.45, 0.18), W(42.98), W(49.45, 0.18), W(51.2, 0.18), W(54.94, 0.3), W(56.4, 0.16), W(57.0, 0.16), W(16.0, 0.2),
	// hook
	P(0.05, 0.26), P(1.7, 0.14), P(1.95, 0.14), P(2.2, 0.16), P(2.22, 0.3),
	// mods snap in
	K(3.3), K(3.55), K(3.85), P(3.92, 0.32),
	// gift box: lid pops, three mod icons fly out, become tabs, carousel slides
	P(4.45, 0.2), K(4.72, 0.45), P(4.86), P(5.0), P(5.14), W(5.78, 0.16), W(6.1, 0.16), P(7.3, 0.22), W(7.56, 0.22), W(8.14, 0.22),
	// Savvy Progress
	P(9.32, 0.3), P(10.12), K(11.6, 0.5), P(12.12), P(13.3, 0.2),
	P(14.44, 0.3), P(15.08, 0.28), P(16.5, 0.2), P(16.55, 0.2), P(16.6, 0.2), P(16.65, 0.2),
	K(16.98), P(17.3, 0.16), P(17.38, 0.16), P(17.46, 0.16), P(17.54, 0.16), P(19.68, 0.2),
	['ding', 23.92, 0.2], ['ding', 24.12, 0.28], P(24.14, 0.3),
	K(25.62), K(25.84), K(26.06), K(26.32, 0.32), K(26.45, 0.32), K(26.58, 0.32), K(26.71, 0.32), K(26.84, 0.32), K(26.97, 0.32),
	P(27.82, 0.18), P(27.92, 0.18), P(28.36, 0.3), P(29.46, 0.3),
	// File Tree
	P(30.3, 0.3), P(30.95), P(33.52), P(34.9, 0.2), P(35.74), P(36.32, 0.2), P(37.24), ['ding', 37.78, 0.26], P(38.6, 0.26),
	// Replay Theater
	W(40.85, 0.22), P(41.0, 0.3), P(42.3), P(42.62, 0.3), P(44.4, 0.28), K(45.9), P(46.48), K(47.0), K(47.5),
	['thud', 50.82, 0.3], ['thud', 50.95, 0.26], ['thud', 51.1, 0.24],
	K(53.22, 0.4), P(53.64),
	// CTA
	P(55.2), K(56.08), P(56.38, 0.3), P(56.7), P(57.04), P(57.14, 0.18), P(57.24, 0.18), P(57.7), ['ding', 58.3, 0.24], P(58.32, 0.28),
	// typing
	...typing(9.8, 10.46, 0.06), ...typing(30.78, 31.26, 0.06), ...typing(41.26, 42.0, 0.06), ...typing(55.6, 55.96, 0.07),
];

export const Mods: React.FC<{voice?: boolean; sfx?: boolean}> = ({voice = true, sfx = true}) => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		<M1 />
		<M2 />
		<M3 />
		<M4 />
		<M5 />
		<M6 />
		<M7 />
		<M8 />
		<M9 />
		<M10 />
		<M11 />
		<M12 />
		<M13 />
		<M14 />
		<M15 />
		<AsteriskWipe t0={2.72} peak={3.0} t1={3.32} />
		{voice ? <Audio src={staticFile('vo11.wav')} /> : null}
		{sfx ? <Sfx events={MODS_SFX} /> : null}
	</AbsoluteFill>
);
