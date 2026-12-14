// Обрезает тишину и шумы (стук, щелчки, вдох) перед первым словом, чтобы хук звучал с первого кадра:
//   node voice.mjs <голос.(wav|mp3|m4a|ogg|mp4)> [--pad 0.1] [--min 0.35] [--out public/voice.wav]
// Начало речи — первый непрерывный звук длиннее --min секунд: короткие стуки и щелчки пропускаются.
// (Распознавание речи для этого не годится: whisper часто ставит первое слово на 0 с, даже если перед ним стук.)
// После обрезки запусти words.mjs на новом файле, чтобы тайминги начинались с нуля.
import fs from "node:fs";
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { FFMPEG } from "./env.mjs";

const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const src = path.resolve(a[0]);
const pad = +opt("--pad", "0.1");
const minDur = +opt("--min", "0.35");
const out = path.resolve(opt("--out", path.join(path.dirname(src), "voice.wav")));

// островки звука между паузами
const log = spawnSync(FFMPEG, ["-hide_banner", "-i", src, "-af", "silencedetect=noise=-35dB:d=0.12", "-f", "null", "-"], { encoding: "utf8" }).stderr;
const starts = [...log.matchAll(/silence_start: (-?[\d.]+)/g)].map((m) => Math.max(0, +m[1]));
const ends = [...log.matchAll(/silence_end: ([\d.]+)/g)].map((m) => +m[1]);
const dur = +(log.match(/Duration: (\d+):(\d+):([\d.]+)/)?.slice(1).reduce((s, x, i) => s + +x * [3600, 60, 1][i], 0) ?? 0);
const islands = [];
let cur = starts.length && starts[0] <= 0.02 ? null : 0; // звук с самого начала?
for (let i = 0, j = 0; i < starts.length || j < ends.length;) {
  if (cur !== null && i < starts.length && (j >= ends.length || starts[i] <= ends[j])) { islands.push([cur, starts[i]]); cur = null; i++; }
  else if (j < ends.length) { cur = ends[j]; j++; if (i < starts.length && starts[i] < cur) i++; }
  else break;
}
if (cur !== null) islands.push([cur, dur]);
// речь не только длиннее шума, но и громче: средняя громкость островка не ниже общей громкости записи − 7 дБ
// (длинный фоновый шум, гул, возня перед записью — тише голоса и отсеиваются)
const lufs = +(spawnSync(FFMPEG, ["-hide_banner", "-i", src, "-af", "ebur128", "-f", "null", "-"], { encoding: "utf8" }).stderr.match(/I:\s+(-?[\d.]+) LUFS/g)?.pop()?.match(/-?[\d.]+/)?.[0] ?? -99);
const meanDb = ([s, e]) => +(spawnSync(FFMPEG, ["-hide_banner", "-ss", String(s), "-to", String(e), "-i", src, "-af", "volumedetect", "-f", "null", "-"], { encoding: "utf8" }).stderr.match(/mean_volume: (-?[\d.]+)/)?.[1] ?? -99);
const speech = islands.find((r) => r[1] - r[0] >= minDur && meanDb(r) >= lufs - 7);
const start = Math.max(0, (speech ? speech[0] : 0) - pad);
const skipped = islands.filter(([s, e]) => speech && e <= speech[0]).length;

const tmp = out === src ? out + ".tmp.wav" : out;
execFileSync(FFMPEG, ["-v", "error", "-y", "-ss", start.toFixed(3), "-i", src, "-vn", "-ar", "48000", "-c:a", "pcm_s16le", tmp]);
if (tmp !== out) fs.renameSync(tmp, out);
console.log(`речь начинается с ${speech ? speech[0].toFixed(2) : "0.00"} с; обрезано ${start.toFixed(2)} с${skipped ? ` (пропущено коротких шумов: ${skipped})` : ""} → ${out}`);
console.log("дальше: words.mjs на этом файле, чтобы тайминги начинались с нуля");
