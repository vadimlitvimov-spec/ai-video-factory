// Вырезка объекта с хромакея и обрезка по альфе: node cutout.mjs <вход.png|jpg> <выход.png> [--key 0x00FF00] [--sim 0.22] [--blend 0.06]
// Генерируй объекты на сплошном зелёном (#00FF00) фоне — см. references/assets-flow.md.
// После вырезки проверь край на белом и сером фоне: node cutout.mjs ... выводит рядом <выход>.check.jpg
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { FFMPEG, FFPROBE } from "./env.mjs";

const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const [inp, outp] = a;
const key = opt("--key", "0x0CD010"); // фактический зелёный Flow чуть темнее чистого 00FF00
const sim = opt("--sim", "0.22");
const blend = opt("--blend", "0.06");
const tmp = outp + ".tmp.png";
execFileSync(FFMPEG, ["-v", "error", "-y", "-i", inp, "-vf", `format=rgba,chromakey=${key}:${sim}:${blend},despill=type=green:mix=0.6:expand=0.1,format=rgba`, "-frames:v", "1", tmp]);
const [W, H] = execFileSync(FFPROBE, ["-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", tmp]).toString().trim().split(",").map(Number);
const px = execFileSync(FFMPEG, ["-v", "error", "-i", tmp, "-f", "rawvideo", "-pix_fmt", "rgba", "-"], { maxBuffer: 1 << 30 });
let x0 = W, y0 = H, x1 = 0, y1 = 0;
for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (px[(y * W + x) * 4 + 3] > 40) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
const p = 6;
x0 = Math.max(0, x0 - p); y0 = Math.max(0, y0 - p); x1 = Math.min(W - 1, x1 + p); y1 = Math.min(H - 1, y1 + p);
execFileSync(FFMPEG, ["-v", "error", "-y", "-i", tmp, "-vf", `crop=${x1 - x0 + 1}:${y1 - y0 + 1}:${x0}:${y0}`, outp]);
fs.rmSync(tmp);
// контроль: на белом и на тёмно-сером
execFileSync(FFMPEG, ["-v", "error", "-y", "-f", "lavfi", "-i", "color=0xFDFDFD:s=900x900", "-f", "lavfi", "-i", "color=0x2A2A2A:s=900x900", "-i", outp, "-filter_complex", "[2]split[o1][o2];[0][o1]overlay=(W-w)/2:(H-h)/2[a];[1][o2]overlay=(W-w)/2:(H-h)/2[b];[a][b]hstack,scale=1000:-1", "-frames:v", "1", outp.replace(/\.png$/i, ".check.jpg")]);
console.log(`${path.basename(outp)}: ${x1 - x0 + 1}×${y1 - y0 + 1}, проверка → ${outp.replace(/\.png$/i, ".check.jpg")}`);
