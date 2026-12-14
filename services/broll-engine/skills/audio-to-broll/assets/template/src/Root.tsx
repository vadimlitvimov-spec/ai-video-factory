import React from 'react';
import {Composition} from 'remotion';
import {Broll, DURATION as FS_DURATION} from './Broll';
import {Mods, MODS_DURATION} from './Mods';
import {CrabTest} from './CrabTest';
import {ActsTest} from './ActsTest';
import {KitTest} from './KitTest';
import {ExampleRea} from './example-rea/Video';
import {ExamplePs} from './example-ps/Video';

const SIZE = {width: 1080, height: 1920, fps: 30};

// Studio-level compositions: accepted reels as examples and test sheets.
// Real videos live in videos/<slug>/ with their own entry, kit copy and public folder.
export const Root: React.FC = () => (
	<>
		<Composition id="ExampleFindSkills" component={Broll} {...SIZE} durationInFrames={FS_DURATION} defaultProps={{voice: false, sfx: false}} />
		<Composition id="ExampleMods" component={Mods} {...SIZE} durationInFrames={MODS_DURATION} defaultProps={{voice: false, sfx: false}} />
		<Composition id="ExampleRea" component={ExampleRea} {...SIZE} durationInFrames={2130} />
		<Composition id="ExamplePs" component={ExamplePs} {...SIZE} durationInFrames={1830} />
		<Composition id="CrabTest" component={CrabTest} {...SIZE} durationInFrames={1} />
		<Composition id="ActsTest" component={ActsTest} {...SIZE} durationInFrames={90} />
		<Composition id="KitTest" component={KitTest} {...SIZE} durationInFrames={120} />
	</>
);
