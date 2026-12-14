import React from 'react';
import {AbsoluteFill} from 'remotion';
import {SANS} from '../ui';
import {S1Hook, S2Six, S3Outside, S4Evidence, S5Local} from './scenes';

// Пять сцен «Бесплатный Photoshop и REA», переделанных после замечаний владельца 31.10 (craft.md).
// Тайм-коды полного ролика: хук 0–4.35, шесть программ 11.05–17.4, снаружи 24.6–30.3, вывод 49.8–53.55, твой компьютер 58.55–60.75.
// Значки и скриншоты лежат в public/assets студии, данные значков — в src/brands.ts.
export const ExamplePs: React.FC = () => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		<S1Hook />
		<S2Six />
		<S3Outside />
		<S4Evidence />
		<S5Local />
	</AbsoluteFill>
);
