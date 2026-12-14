// Предметы GPT из public/kit/ (заказ с job.json → gpt_props, 07.11). Мир и краб — наши: предмет получает
// такую же белую обводку-наклейку и мягкую тень, как CrabRig, поэтому стоит в одном мире с ним.
import React from 'react';
import {Img, staticFile} from 'remotion';

/** белая обводка-наклейка (o px) и мягкая тень снизу */
export const sticker = (o = 6) =>
	`drop-shadow(${o}px 0 0 #fff) drop-shadow(-${o}px 0 0 #fff) drop-shadow(0 ${o}px 0 #fff) drop-shadow(0 -${o}px 0 #fff) drop-shadow(0 ${o * 1.4}px ${o * 1.6}px rgba(40,25,20,.2))`;

/** предмет набора: x, y — левый верх в кадре 1080×1920, w — ширина на экране (высота по пропорции картинки);
 *  rot, sx, sy — поворот и сжатие вокруг origin (по умолчанию низ по центру); outline — толщина обводки, 0 — без неё */
export const Prop: React.FC<{
	src: string; x: number; y: number; w: number; rot?: number; sx?: number; sy?: number; op?: number; flip?: boolean;
	origin?: string; outline?: number; style?: React.CSSProperties;
}> = ({src, x, y, w, rot = 0, sx = 1, sy = 1, op = 1, flip = false, origin = '50% 100%', outline = 6, style}) => (
	<Img src={staticFile('kit/' + src)} style={{position: 'absolute', left: x, top: y, width: w, opacity: op, transformOrigin: origin,
		transform: `rotate(${rot}deg) scale(${(flip ? -1 : 1) * sx}, ${sy})`, filter: outline ? sticker(outline) : undefined, ...style}} />
);

/** мягкая тень на полу под стоящим предметом: x — центр, y — линия пола, w — ширина */
export const Floor: React.FC<{x: number; y: number; w: number; op?: number}> = ({x, y, w, op = 1}) => (
	<div style={{position: 'absolute', left: x - w / 2, top: y - w * 0.06, width: w, height: w * 0.12, borderRadius: '50%', opacity: op,
		background: 'rgba(40,20,10,.13)', filter: `blur(${w * 0.03}px)`}} />
);
