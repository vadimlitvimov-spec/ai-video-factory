// Проверка готового ролика: node qa.mjs <video.mp4> [--ref эталон.mp4 --ref-start 20]
// Делает: контакт-лист каждые 0,5 с (<video>.sheet.jpg), спектрограмму (<video>.spectrum.png),
// считает «рывки» (межкадровый scene-score > 0.08 — по правке заказчика переходы должны быть плавными),
// громкость (LUFS, цель ≈ −16…−18) и длительность. С --ref кладёт рядом контакт-лист эталона того же шага.
import { execFileSync, spawnSync } from "node:child_process";
import { FFMPEG, FFPROBE } from "./env.mjs";

const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const v = a[0];
const base = v.replace(/\.[^.]+$/, "");
const dur = +execFileSync(FFPROBE, ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v]).toString().trim();
const rows = Math.ceil((dur * 2) / 11);
const sheet = (src, out, ss = "0", d = dur) =>
  execFileSync(FFMPEG, ["-v", "error", "-y", "-ss", String(ss), "-t", String(d), "-i", src, "-vf", `fps=2,scale=135:-1,tile=11x${rows}:padding=2:color=black`, "-frames:v", "1", out]);
sheet(v, base + ".sheet.jpg");
execFileSync(FFMPEG, ["-v", "error", "-y", "-i", v, "-lavfi", "showspectrumpic=s=1000x260:legend=0:scale=log:fscale=log", base + ".spectrum.png"]);

const meta = spawnSync(FFMPEG, ["-hide_banner", "-i", v, "-vf", "scale=180:320,select='gte(scene,0)',metadata=print:file=-", "-an", "-f", "null", "-"], { encoding: "utf8", maxBuffer: 1 << 28 }).stdout;
const sc = [...meta.matchAll(/scene_score=([\d.]+)/g)].map((m) => +m[1]);
const ts = [...meta.matchAll(/pts_time:([\d.]+)/g)].map((m) => +m[1]);
const jumps = sc.map((x, i) => [x, ts[i]]).filter(([x]) => x > 0.08);
const lufs = (spawnSync(FFMPEG, ["-hide_banner", "-i", v, "-af", "ebur128", "-f", "null", "-"], { encoding: "utf8" }).stderr.match(/I:\s+(-?[\d.]+) LUFS/g) ?? []).pop();

// Детектор «замерших слайдов»: сравниваем кадры каждые 0.5 с (90×160 RGB) — если <0.45% пикселей сдвинулись >18/255 дольше 1.5 с подряд, это мёртвый слайд!
const raw = spawnSync(FFMPEG, ["-v", "error", "-i", v, "-vf", "fps=2,scale=90:160", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], { maxBuffer: 1 << 28 }).stdout;
const fBytes = 90 * 160 * 3;
const nF = Math.floor(raw.length / fBytes);
const freezes = [];
let staticRun = 0;
let runStart = 0;
for (let i = 1; i < nF; i++) {
  const o0 = (i - 1) * fBytes;
  const o1 = i * fBytes;
  let changed = 0;
  for (let p = 0; p < fBytes; p += 3) {
    if (Math.abs(raw[o1 + p] - raw[o0 + p]) + Math.abs(raw[o1 + p + 1] - raw[o0 + p + 1]) + Math.abs(raw[o1 + p + 2] - raw[o0 + p + 2]) > 42) changed++;
  }
  const frac = changed / (90 * 160);
  if (frac < 0.0045) {
    if (staticRun === 0) runStart = (i - 1) * 0.5;
    staticRun++;
  } else {
    if (staticRun >= 3) freezes.push([runStart, (i - 1) * 0.5, staticRun * 0.5]);
    staticRun = 0;
  }
}
if (staticRun >= 3) freezes.push([runStart, (nF - 1) * 0.5, staticRun * 0.5]);

console.log(`длительность ${dur.toFixed(2)} с`);
console.log(`рывков (scene > 0.08): ${jumps.length}${jumps.length ? " → " + jumps.map(([x, t]) => `${t.toFixed(2)}с(${x.toFixed(2)})`).join(" ") : " — плавно"}`);
console.log(`макс межкадровый скачок ${Math.max(...sc).toFixed(3)}`);
console.log(`замерших кусков (≥1.5 с без события): ${freezes.length}${freezes.length ? " → " + freezes.map(([a0, a1, s]) => `${a0.toFixed(1)}–${a1.toFixed(1)}с(${s.toFixed(1)}с)`).join(" ") : " — живой ритм!"}`);
console.log(`громкость ${lufs ?? "?"}`);
console.log(`контакт-лист ${base}.sheet.jpg, спектрограмма ${base}.spectrum.png`);
const ref = opt("--ref");
if (ref) { sheet(ref, base + ".ref-sheet.jpg", opt("--ref-start", "0"), dur); console.log(`эталон ${base}.ref-sheet.jpg`); }
