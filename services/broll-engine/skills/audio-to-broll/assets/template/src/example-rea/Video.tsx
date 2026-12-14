import React from 'react';
import {AbsoluteFill} from 'remotion';
import {SANS} from '../ui';
import {SceneA} from './scenesA';
import {SceneB} from './scenesB';
import {SceneC1, SceneC2} from './scenesC';

// Three scenes rebuilt by craft.md on the same voiceover where the first skill run was weak.
// Timecodes are those of the full reel: A 4.05–11.35, B 17.4–24.75, C 60.5–70.55.
export const ExampleRea: React.FC = () => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		<SceneA />
		<SceneB />
		<SceneC1 />
		<SceneC2 />
	</AbsoluteFill>
);
