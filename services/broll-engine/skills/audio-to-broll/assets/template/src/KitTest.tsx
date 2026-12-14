import React from 'react';
import {AbsoluteFill} from 'remotion';
import {SANS, Win, C} from './ui';
import {ClawdAct, Act} from './acts';
import {Term, RepoPage, Sheet, CodeView, AppShell, Thumb} from './screens';
import {Backdrop, Floor, BackdropKind} from './backdrops';
import {Crate} from './parts';
import {Cobweb, Tumble} from './props';
import {Mark} from './logos';

const NEW: Act[] = ['carry', 'push', 'sneak', 'hammer', 'peek', 'think', 'point'];
const BACKS: BackdropKind[] = ['warehouse', 'office', 'city', 'lab', 'server', 'workshop'];
const box = <Crate w={110} color={C.blue} g="letter" name="" />;

export const KitTest: React.FC = () => (
	<AbsoluteFill style={{background: '#fff', overflow: 'hidden'}}>
		{/* new crab actions */}
		{NEW.map((a, i) => (
			<React.Fragment key={a}>
				<div style={{position: 'absolute', left: 20 + (i % 4) * 268, top: 8 + Math.floor(i / 4) * 170, fontFamily: SANS, fontSize: 22, color: '#999'}}>{a}</div>
				<ClawdAct act={a} x={110 + (i % 4) * 268} y={160 + Math.floor(i / 4) * 170} u={9} at={0} prop={a === 'think' ? <span style={{fontSize: 50}}>A</span> : a === 'sneak' ? null : box} dur={0.8} />
			</React.Fragment>
		))}
		{/* backdrops */}
		{BACKS.map((b, i) => (
			<div key={b} style={{position: 'absolute', left: (i % 3) * 360, top: 350 + Math.floor(i / 3) * 210, width: 356, height: 206, overflow: 'hidden', border: '1px solid #ddd'}}>
				<Backdrop kind={b} y={0} blur={0} scale={0.3} op={1} />
				<Floor y={190} h={20} />
			</div>
		))}
		{/* screens */}
		<div style={{position: 'absolute', left: 0, top: 790, width: 1080, height: 1130, transform: 'scale(0.5)', transformOrigin: '0 0'}}>
			<Term x={20} y={20} w={960} path="~/my-app" lines={[{kind: 'user', text: 'разберись, как работает поиск'}, {kind: 'tool', name: 'rea', text: 'inspect Notes.app'}, {kind: 'sub', text: 'Analysis pass 6/11'}, {kind: 'add', text: 'export function search(q)'}, {kind: 'del', text: 'return []'}, {kind: 'ok', text: 'Готово · 3 совпадения'}]} />
			<Win x={1040} y={20} w={1040} h={1000} browser={{tab: 'storytold/gridcraft', url: 'github.com/storytold/gridcraft'}}>
				<RepoPage org="storytold" repo="gridcraft" about="Open-source spreadsheet that opens your xlsx" stars="6.9k" forks="512" commits="1,204" files={[{n: 'src', dir: true, msg: 'feat: 500 formulas', age: 'today'}, {n: 'docs', dir: true, msg: 'docs: xlsx import', age: '2 days'}, {n: 'README.md', msg: 'update readme', age: 'today'}]} hl="src" hlP={1} starOn={1} />
			</Win>
			<Win x={20} y={560} w={1000} h={520} title="GridCraft — sales.xlsx">
				<Sheet cols={['Регион', 'Q1', 'Q2', 'Итого']} colW={[260, 200, 200, 220]} rows={[['Регион', 'Q1', 'Q2', 'Итого'], ['Москва', 120400, 133800, 254200], ['Казань', 74200, 81900, 156100]]} formula="=SUM(B2:C2)" hl={[1, 3]} />
			</Win>
			<Win x={1040} y={1040} w={1040} h={520} dark title="search.ts">
				<CodeView tabs={['search.ts', 'index.ts']} lines={['export function search(query: string) {', {s: '  const tokens = tokenize(query);', kind: 'add'}, {s: '  return [];', kind: 'del'}, {s: '  const hits = index.lookup(tokens); // fast', kind: 'hl'}, '}']} />
			</Win>
			<Win x={20} y={1110} w={1000} h={500} title="Notes">
				<AppShell side={['Все заметки', 'Рецепты', 'Идеи']} accent="#E9B949" sideBg="#FFF6DC">
					<div style={{padding: 20, display: 'flex', gap: 14}}><Thumb w={220} h={150} seed={3} /><Thumb w={220} h={150} seed={5} kind="chart" /><Thumb w={220} h={150} seed={7} kind="ui" /></div>
				</AppShell>
			</Win>
		</div>
		<div style={{position: 'absolute', left: 860, top: 8, display: 'flex', gap: 10}}><Mark k="cursor" s={40} /><Mark k="gemini" s={40} /><Mark k="openai" s={40} /></div>
		<div style={{position: 'absolute', left: 980, top: 70}}><Cobweb s={80} /></div>
		<div style={{position: 'absolute', left: 980, top: 170}}><Tumble s={70} rot={30} /></div>
	</AbsoluteFill>
);
