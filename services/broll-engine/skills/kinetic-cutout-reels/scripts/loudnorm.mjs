// Громкость финала до стандарта площадок. Remotion не поднимает звук выше исходного, поэтому нормализуем после рендера.
//   node loudnorm.mjs out/Reel.mp4 [--i -17] [--out out/Reel_final.mp4]
// Видео не перекодируется (copy), звук — loudnorm до заданных LUFS, пик не выше −1,5 dBTP.
import path from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { FFMPEG } from "./env.mjs";

const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const src = path.resolve(a[0]);
const I = opt("--i", "-17");
const out = path.resolve(opt("--out", src.replace(/\.[^.]+$/, "_final.mp4")));

execFileSync(FFMPEG, ["-v", "error", "-y", "-i", src, "-c:v", "copy", "-af", `loudnorm=I=${I}:TP=-1.5:LRA=11`, "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out]);
const r = spawnSync(FFMPEG, ["-hide_banner", "-i", out, "-af", "ebur128=peak=true", "-f", "null", "-"], { encoding: "utf8" }).stderr;
const lufs = [...r.matchAll(/I:\s+(-?[\d.]+) LUFS/g)].pop()?.[1];
const peak = [...r.matchAll(/Peak:\s+(-?[\d.]+) dBFS/g)].pop()?.[1];
console.log(`громкость ${lufs ?? "?"} LUFS, пик ${peak ?? "?"} dBFS → ${out}`);
