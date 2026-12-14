// Процедурная фоновая музыка + звуковые эффекты (без внешних файлов и лицензий)
// Использование: node scripts/music.mjs <mood> <durationSec> <out.wav>
//               node scripts/music.mjs sfx <outDir>
import { writeWav } from "./wav.mjs";
import path from "node:path";
import fs from "node:fs";

const SR = 44100;
const midi = (m) => 440 * Math.pow(2, (m - 69) / 12);

export const MOODS = {
  // Block Story: приключенческий, бодрый, лёгкий марш
  adventure: { bpm: 112, root: 50, prog: [[0, "min"], [-2, "maj"], [-4, "maj"], [-5, "maj"]], pad: 0.22, pluck: 0.35, bass: 0.35, kick: 0.5, hat: 0.18, bright: 0.55 },
  // Luxe: тёмный кинематографичный эмбиент, медленный пульс
  cinematic: { bpm: 72, root: 45, prog: [[0, "min"], [0, "min"], [-4, "maj"], [-2, "min"]], pad: 0.5, pluck: 0.12, bass: 0.3, kick: 0.25, hat: 0, bright: 0.25 },
  // Paper: спокойный, прозрачный, фортепианный
  calm: { bpm: 84, root: 55, prog: [[0, "maj"], [-3, "min"], [-5, "maj"], [-7, "maj"]], pad: 0.3, pluck: 0.4, bass: 0.18, kick: 0, hat: 0, bright: 0.7 },
  // Riso: ретро-синт, пульсирующий
  retro: { bpm: 100, root: 48, prog: [[0, "min"], [-5, "maj"], [-7, "maj"], [-2, "min"]], pad: 0.35, pluck: 0.3, bass: 0.4, kick: 0.45, hat: 0.22, bright: 0.45 },
  // Dusk: тёплый медленный эмбиент, редкие ноты, без ударных
  dusk: { bpm: 56, root: 45, prog: [[0, "min"], [-4, "maj"], [-7, "maj"], [-2, "maj"]], pad: 0.55, pluck: 0.14, bass: 0.22, kick: 0, hat: 0, bright: 0.28 },
  // Clay: игривый, мультяшный, укулеле-подобный
  playful: { bpm: 118, root: 60, prog: [[0, "maj"], [-3, "min"], [-7, "maj"], [-5, "maj"]], pad: 0.18, pluck: 0.45, bass: 0.3, kick: 0.35, hat: 0.25, bright: 0.8 },
};

const chordNotes = (root, type) => (type === "min" ? [0, 3, 7, 10] : [0, 4, 7, 11]).map((x) => root + x);

export const renderMusic = (moodName, dur) => {
  const m = MOODS[moodName] ?? MOODS.calm;
  const n = Math.floor(dur * SR);
  const L = new Float32Array(n), R = new Float32Array(n);
  const beat = 60 / m.bpm;
  const bar = beat * 4;
  const rnd = (() => { let s = 12345; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; })();
  // пад: 3 расстроенных пилы на аккорд через one-pole lowpass
  let lpL = 0, lpR = 0;
  const alpha = 0.02 + m.bright * 0.08;
  for (let i = 0; i < n; i++) {
    const t = i / SR;
    const barIdx = Math.floor(t / bar);
    const [off, type] = m.prog[barIdx % m.prog.length];
    const notes = chordNotes(m.root + off, type);
    let s = 0;
    // pad
    if (m.pad > 0) {
      let p = 0;
      for (const nn of notes) {
        const f = midi(nn);
        for (const det of [-0.4, 0, 0.4]) { const ph = (t * (f + det)) % 1; p += (2 * ph - 1) * 0.08; }
      }
      const env = 0.8 + 0.2 * Math.sin(t * 0.7);
      s += p * m.pad * env;
    }
    // bass
    if (m.bass > 0) {
      const f = midi(m.root + off - 12);
      const g = Math.pow(0.5, (t % beat) / 0.35);
      s += (Math.sin(2 * Math.PI * f * t) * 0.8 + Math.sin(4 * Math.PI * f * t) * 0.15) * m.bass * (0.6 + 0.4 * g);
    }
    // pluck арпеджио (восьмые)
    if (m.pluck > 0) {
      const step = beat / 2;
      const k = Math.floor(t / step);
      const tt = t - k * step;
      const note = notes[[0, 2, 1, 3, 2, 0, 3, 1][k % 8]] + 12;
      const f = midi(note);
      const env = Math.exp(-tt * (6 + m.bright * 6));
      const tri = 2 * Math.abs(2 * ((t * f) % 1) - 1) - 1;
      s += tri * env * m.pluck * 0.5;
    }
    // kick
    if (m.kick > 0) {
      const tt = t % beat;
      const pitch = 48 * Math.exp(-tt * 30) + 48;
      s += Math.sin(2 * Math.PI * pitch * tt) * Math.exp(-tt * 12) * m.kick * 0.9;
    }
    // hat (на слабых восьмых)
    if (m.hat > 0) {
      const step = beat / 2;
      const tt = t % step;
      const on = Math.floor(t / step) % 2 === 1;
      if (on) s += (rnd() * 2 - 1) * Math.exp(-tt * 60) * m.hat * 0.5;
    }
    // lowpass
    lpL += alpha * (s - lpL);
    lpR += alpha * 1.05 * (s - lpR);
    // fade in/out
    const fade = Math.min(1, t / 1.5, (dur - t) / 2.5);
    L[i] = lpL * fade; R[i] = lpR * fade;
  }
  // простая стерео-реверберация (ping-pong delay)
  const d1 = Math.floor(0.231 * SR), d2 = Math.floor(0.347 * SR);
  for (let i = 0; i < n; i++) {
    if (i >= d1) L[i] += R[i - d1] * 0.28;
    if (i >= d2) R[i] += L[i - d2] * 0.28;
  }
  // нормализация к -14 dBFS peak
  let peak = 0;
  for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(L[i]), Math.abs(R[i]));
  const g = 0.45 / (peak || 1);
  for (let i = 0; i < n; i++) { L[i] *= g; R[i] *= g; }
  return [L, R];
};

export const renderSfx = (kind) => {
  const dur = kind === "whoosh" ? 0.6 : kind === "pop" ? 0.25 : kind === "ding" ? 1.2 : kind === "tick" ? 0.08 : 0.5;
  const n = Math.floor(dur * SR);
  const out = new Float32Array(n);
  let s = 7;
  const rnd = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296 * 2 - 1; };
  let bp = 0, bp2 = 0;
  for (let i = 0; i < n; i++) {
    const t = i / SR, p = t / dur;
    if (kind === "whoosh") {
      const a = 0.02 + 0.25 * Math.sin(Math.PI * p);
      bp += a * (rnd() - bp); bp2 += a * (bp - bp2);
      out[i] = (bp - bp2) * 6 * Math.sin(Math.PI * p);
    } else if (kind === "pop") {
      const f = 520 * Math.exp(-t * 18) + 160;
      out[i] = Math.sin(2 * Math.PI * f * t) * Math.exp(-t * 28);
    } else if (kind === "ding") {
      out[i] = (Math.sin(2 * Math.PI * 1760 * t) + 0.5 * Math.sin(2 * Math.PI * 3520 * t)) * Math.exp(-t * 4) * 0.5;
    } else if (kind === "thud") {
      const f = 120 * Math.exp(-t * 25) + 40;
      out[i] = Math.sin(2 * Math.PI * f * t) * Math.exp(-t * 10) + rnd() * Math.exp(-t * 60) * 0.3;
    } else if (kind === "tick") {
      out[i] = (rnd() * 0.5 + Math.sin(2 * Math.PI * 2200 * t)) * Math.exp(-t * 90);
    } else if (kind === "riser") {
      const a = 0.01 + 0.3 * p * p;
      bp += a * (rnd() - bp);
      out[i] = bp * 3 * p;
    }
  }
  let peak = 0; for (const v of out) peak = Math.max(peak, Math.abs(v));
  const g = 0.7 / (peak || 1);
  for (let i = 0; i < n; i++) out[i] *= g;
  return [out, out];
};

const isMain = process.argv[1] && path.basename(process.argv[1]) === "music.mjs";
if (isMain) {
  const [, , a, b, c] = process.argv;
  if (a === "sfx") {
    fs.mkdirSync(b, { recursive: true });
    for (const k of ["whoosh", "pop", "ding", "thud", "riser"]) writeWav(path.join(b, `${k}.wav`), 2, SR, renderSfx(k));
    console.log("sfx ->", b);
  } else {
    const [L, R] = renderMusic(a, parseFloat(b));
    writeWav(c, 2, SR, [L, R]);
    console.log("music ->", c);
  }
}
