import { Easing, interpolate } from "remotion";

export const clamp01 = (x: number) => Math.max(0, Math.min(1, x));
export const prog = (f: number, start: number, dur: number) => clamp01((f - start) / Math.max(1, dur));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const easeOut = Easing.bezier(0.16, 1, 0.3, 1);
export const easeIn = Easing.bezier(0.55, 0, 0.9, 0.4);
export const easeInOut = Easing.bezier(0.65, 0, 0.35, 1);
export const map = (f: number, inp: number[], out: number[], ease?: (t: number) => number) =>
  interpolate(f, inp, out, { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: ease });

// детерминированный «рандом» для порядка букв и т.п.
export const rnd = (seed: number) => {
  let s = (seed * 9301 + 49297) % 233280;
  return () => (s = (s * 9301 + 49297) % 233280) / 233280;
};
export const secToF = (s: number, fps: number) => Math.round(s * fps);

// ── Темп нашего канала (быстрая подача под мужской голос ×1.08, живой отклик без вялости) ──
// Для более медленного разговорного ритма можно временно поднять slow до 1.4–1.8.
export const MOTION = { slow: 1.0, lead: 4, rise: 0.1 };
export const smooth = Easing.bezier(0.37, 0, 0.63, 1); // sine in-out — без рывка на старте и в конце
export const smoothOut = Easing.bezier(0.33, 1, 0.68, 1); // cubic out — мягкое торможение
export { Easing };
