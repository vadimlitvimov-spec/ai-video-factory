import React from 'react';
import {SANS, EIO, k, useT} from '../ui';

/* Декорации этих сцен. Нарисованы под их фразы, в набор ролика не входят. */

/** Ноутбук: экран (children рисуются на экране) и корпус. x,y — левый верх экрана, w — ширина корпуса. */
export const Laptop: React.FC<{x: number; y: number; w: number; children?: React.ReactNode; glow?: number}> = ({x, y, w, children, glow = 0}) => {
	const sw = w * 0.86, sh = sw * 0.64, bez = sw * 0.03;
	const sx = (w - sw) / 2;
	return (
		<div style={{position: 'absolute', left: x, top: y, width: w, height: sh + w * 0.075}}>
			<div style={{position: 'absolute', left: sx, top: 0, width: sw, height: sh, borderRadius: sw * 0.035, background: '#1B1C20', boxShadow: `0 30px 70px rgba(10,10,20,.22)${glow ? `, 0 0 ${80 * glow}px rgba(217,119,87,${0.5 * glow})` : ''}`, border: '2px solid #2E3036'}}>
				<div style={{position: 'absolute', left: bez, top: bez, right: bez, bottom: bez * 1.4, borderRadius: sw * 0.012, overflow: 'hidden', background: '#0F1014'}}>{children}</div>
				<div style={{position: 'absolute', left: '50%', top: bez * 0.32, width: sw * 0.012, height: sw * 0.012, marginLeft: -sw * 0.006, borderRadius: '50%', background: '#3A3D45'}} />
			</div>
			<div style={{position: 'absolute', left: 0, top: sh - 2, width: w, height: w * 0.045, borderRadius: `0 0 ${w * 0.03}px ${w * 0.03}px`, background: 'linear-gradient(#E9EBEF, #C9CDD4 60%, #A9AEB7)', boxShadow: '0 18px 30px rgba(10,10,20,.18)'}}>
				<div style={{position: 'absolute', left: '50%', top: 0, width: w * 0.16, height: w * 0.014, marginLeft: -w * 0.08, borderRadius: `0 0 ${w * 0.012}px ${w * 0.012}px`, background: '#B7BBC3'}} />
			</div>
		</div>
	);
};

/** Лента ограждения «осторожно»: разматывается с at за 0,25 с. */
export const Tape: React.FC<{x: number; y: number; w: number; rot: number; at: number; text?: string; h?: number}> = ({x, y, w, rot, at, text = 'ОСТОРОЖНО', h = 92}) => {
	const t = useT();
	const p = k(t, at, at + 0.25, 0, 1, EIO);
	if (p <= 0) return null;
	const stripes = 'repeating-linear-gradient(-45deg, #17181C 0 22px, #FFD21F 22px 44px)';
	return (
		<div style={{position: 'absolute', left: x, top: y - h / 2, width: w, height: h, transform: `rotate(${rot}deg)`, transformOrigin: '0 50%'}}>
			<div style={{position: 'absolute', inset: 0, clipPath: `inset(0 ${(1 - p) * 100}% 0 0)`, background: '#FFD21F', boxShadow: '0 10px 24px rgba(10,10,20,.25)'}}>
				<div style={{position: 'absolute', left: 0, right: 0, top: 0, height: h * 0.16, background: stripes}} />
				<div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: h * 0.16, background: stripes}} />
				<div style={{position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'space-around', fontFamily: SANS, fontWeight: 900, fontSize: h * 0.36, color: '#17181C', letterSpacing: 2, whiteSpace: 'nowrap'}}>
					{Array.from({length: Math.max(2, Math.round(w / 420))}, (_, i) => <span key={i}>{text}</span>)}
				</div>
			</div>
		</div>
	);
};
