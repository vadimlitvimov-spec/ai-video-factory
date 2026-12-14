import React from 'react';
import {Sequence, Audio, staticFile, random} from 'remotion';

export type Ev = [file: string, t: number, vol: number];

export const typing = (a: number, b: number, step: number): Ev[] => {
	const out: Ev[] = [];
	for (let x = a; x < b; x += step) out.push(['tick', x, 0.16 + random('tk' + x) * 0.1]);
	return out;
};

// times in seconds, aligned to the visual events of the storyboard (v2)
const EVENTS: Ev[] = [
	// transitions (whoosh peaks ~0.24 s after start)
	['whoosh', 3.22, 0.32], ['whoosh', 5.86, 0.18], ['whoosh', 8.18, 0.38], ['whoosh', 14.02, 0.24],
	['whoosh', 20.72, 0.28], ['whoosh', 22.0, 0.18], ['whoosh', 23.04, 0.18], ['whoosh', 24.76, 0.24],
	['whoosh', 28.56, 0.32], ['whoosh', 29.95, 0.16], ['whoosh', 33.98, 0.32], ['whoosh', 35.38, 0.16],
	['whoosh', 7.2, 0.2], ['whoosh', 19.22, 0.16], ['whoosh', 35.96, 0.16],
	// pops: things appearing
	['pop', 0.02, 0.3], ['pop', 0.3, 0.22], ['pop', 0.45, 0.2], ['pop', 0.6, 0.2], ['pop', 1.56, 0.3], ['pop', 2.84, 0.32],
	['pop', 4.45, 0.22], ['pop', 5.5, 0.26], ['pop', 7.24, 0.28], ['pop', 8.76, 0.28], ['pop', 10.06, 0.3], ['pop', 10.46, 0.26],
	['pop', 12.86, 0.26], ['pop', 13.62, 0.24], ['pop', 14.5, 0.22], ['pop', 18.45, 0.24],
	['pop', 19.36, 0.22], ['pop', 19.48, 0.2], ['pop', 19.6, 0.2], ['pop', 19.72, 0.2],
	['pop', 21.3, 0.26], ['pop', 22.26, 0.26], ['pop', 23.52, 0.26], ['pop', 23.75, 0.2], ['pop', 23.93, 0.2],
	['pop', 28.3, 0.22], ['pop', 28.48, 0.22], ['pop', 28.66, 0.22],
	['pop', 28.74, 0.22], ['pop', 28.92, 0.22], ['pop', 29.1, 0.22],
	['pop', 33.4, 0.24], ['pop', 33.5, 0.3], ['pop', 34.25, 0.22], ['pop', 35.3, 0.3], ['pop', 35.62, 0.24], ['pop', 35.92, 0.24],
	['pop', 36.3, 0.24], ['pop', 36.92, 0.3],
	// avalanche of cards landing
	['pop', 7.72, 0.14], ['pop', 7.84, 0.14], ['pop', 7.96, 0.14], ['pop', 8.08, 0.14],
	// verdicts: ✕ buzz, crate drops into the bin, ✓ ding
	['buzz', 21.72, 0.3], ['thud', 22.32, 0.4], ['buzz', 22.74, 0.3], ['thud', 23.32, 0.4],
	['ding', 24.36, 0.3],
	// clicks / enter
	['click', 9.44, 0.4], ['click', 18.26, 0.45], ['click', 25.38, 0.45], ['click', 25.62, 0.45], ['click', 25.86, 0.45], ['click', 26.1, 0.4],
	['click', 27.1, 0.45], ['click', 30.92, 0.4], ['click', 35.0, 0.45],
	// success
	['ding', 29.4, 0.26], ['ding', 33.44, 0.28],
	// typing
	...typing(13.3, 14.0, 0.065), ...typing(15.98, 18.1, 0.058), ...typing(26.16, 26.92, 0.055), ...typing(34.5, 34.84, 0.07),
];

export const Sfx: React.FC<{events?: Ev[]}> = ({events = EVENTS}) => (
	<>
		{events.map(([f, t, v], i) => (
			<Sequence key={i} from={Math.round(t * 30)} durationInFrames={24} layout="none">
				<Audio src={staticFile(`sfx/${f}.wav`)} volume={v} />
			</Sequence>
		))}
	</>
);
