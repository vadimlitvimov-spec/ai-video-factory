import React from 'react';
import {AbsoluteFill, Audio, staticFile} from 'remotion';
import {SANS} from './ui';
import {S1, S2, Wipe, Stage} from './scenesA';
import {Work, Inspect, Folder} from './scenesB';
import {Installs, Comments, DM} from './scenesC';
import {Sfx} from './sfx';

export const DURATION = 1150; // 38.33 s @ 30 fps

export const Broll: React.FC<{voice?: boolean; sfx?: boolean}> = ({voice = true, sfx = true}) => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		<S1 />
		<S2 />
		<Stage />
		<Work />
		<Inspect />
		<Folder />
		<Installs />
		<Comments />
		<DM />
		<Wipe />
		{voice ? <Audio src={staticFile('vo.mp3')} /> : null}
		{sfx ? <Sfx /> : null}
	</AbsoluteFill>
);
