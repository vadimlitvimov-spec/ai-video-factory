// Render chosen frames to PNG with a single bundle (fast visual QA).
// usage: node stills.mjs --comp=<id> [--entry=src/index.ts] [--public=public] [--out=out/stills/<id>] [--scale=0.5] frame frame ...
import {bundle} from '@remotion/bundler';
import {renderStill, selectComposition} from '@remotion/renderer';
import path from 'node:path';
import fs from 'node:fs';

const args = process.argv.slice(2);
const opt = (name, def) => {
	const a = args.find((x) => x.startsWith(`--${name}=`));
	return a ? a.split('=').slice(1).join('=') : def;
};
const id = opt('comp');
if (!id) {
	console.error('pass --comp=<composition id>');
	process.exit(1);
}
const outDir = opt('out', `out/stills/${id}`);
const scale = Number(opt('scale', '0.5'));
const frames = args.filter((a) => !a.startsWith('--')).map(Number);
fs.mkdirSync(outDir, {recursive: true});
const serveUrl = await bundle({entryPoint: path.resolve(opt('entry', 'src/index.ts')), publicDir: path.resolve(opt('public', 'public'))});
const props = {voice: false, sfx: false};
const comp = await selectComposition({serveUrl, id, inputProps: props});
for (const f of frames) {
	const frame = Math.min(f, comp.durationInFrames - 1);
	await renderStill({composition: comp, serveUrl, frame, output: `${outDir}/f${String(frame).padStart(4, '0')}.png`, inputProps: props, scale});
	console.log('ok', frame);
}
