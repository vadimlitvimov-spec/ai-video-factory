// node storyboard.mjs [storyboard.json] [--comp ReelPreview] [--only 3,5]
// Раскадровка до монтажа: по одной картинке на сцену → out/storyboard/scene_NN.png + общий лист storyboard_sheet.jpg.
// storyboard.json: [{ "scene": 1, "frame": 42, "phrase": "…", "idea": "…", "accent": "…", "visual": "…" }]
// frame — абсолютный кадр ролика, где сцена собрана целиком (фраза и предмет на экране, акцент читается).
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";

// ffmpeg — тот, что нашёл/поставил setup.mjs (~/.kinetic-reels/config.json)
const cfgFile = path.join(os.homedir(), ".kinetic-reels", "config.json");
const FFMPEG = process.env.FFMPEG || (fs.existsSync(cfgFile) && JSON.parse(fs.readFileSync(cfgFile, "utf8")).ffmpeg) || "ffmpeg";

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const positional = args.filter((a, i) => !a.startsWith("--") && !(i > 0 && args[i - 1].startsWith("--")));
const file = path.resolve(positional[0] ?? "storyboard.json");
const comp = opt("--comp", "ReelPreview");
const only = opt("--only");

const scenes = JSON.parse(fs.readFileSync(file, "utf8")).sort((a, b) => a.scene - b.scene);
const out = path.resolve("out/storyboard");
fs.mkdirSync(out, { recursive: true });
const name = (s) => path.join(out, `scene_${String(s.scene).padStart(2, "0")}.png`);

const port = Number(process.env.REMOTION_PORT || (3400 + Math.floor(Math.random() * 500)));
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts"), publicDir: path.resolve("public") });
const composition = await selectComposition({ serveUrl, id: comp, port });
const pick = only ? new Set(only.split(",").map(Number)) : null;
for (const s of scenes) {
  if (pick && !pick.has(s.scene)) continue;
  if (!(s.frame >= 0 && s.frame < composition.durationInFrames))
    throw new Error(`сцена ${s.scene}: кадр ${s.frame} вне ролика (0…${composition.durationInFrames - 1})`);
  await renderStill({ port, composition, serveUrl, output: name(s), frame: s.frame, imageFormat: "png" });
  console.log(`сцена ${s.scene} (кадр ${s.frame}) -> ${name(s)}`);
}

// общий лист: сцены по порядку, до 4 в ряд, белые поля
const files = scenes.map(name).filter((f) => fs.existsSync(f));
const sheet = path.join(out, "storyboard_sheet.jpg");
const cell = "scale=270:-2,pad=iw+16:ih+16:8:8:white";
if (files.length === 1) {
  execFileSync(FFMPEG, ["-v", "error", "-y", "-i", files[0], "-vf", cell, sheet]);
} else if (files.length > 1) {
  const cols = Math.min(4, files.length);
  const pos = (n, unit) => (n === 0 ? "0" : Array(n).fill(unit).join("+"));
  const layout = files.map((_, i) => `${pos(i % cols, "w0")}_${pos(Math.floor(i / cols), "h0")}`).join("|");
  const filter = files.map((_, i) => `[${i}:v]${cell}[c${i}]`).join(";") +
    ";" + files.map((_, i) => `[c${i}]`).join("") + `xstack=inputs=${files.length}:layout=${layout}:fill=white`;
  execFileSync(FFMPEG, ["-v", "error", "-y", ...files.flatMap((f) => ["-i", f]), "-filter_complex", filter, "-frames:v", "1", sheet]);
}
console.log(`раскадровка: ${files.length} сцен, общий лист ${sheet}`);
