// Готовит всё для монтажа сам — пользователю ничего ставить руками не нужно.
//   node setup.mjs <папка-проекта>            — проверка: что есть, чего не хватает (ничего не скачивает)
//   node setup.mjs <папка-проекта> --install  — ставит/скачивает недостающее (спроси пользователя один раз перед этим)
//   [--model turbo|full|small]    модель распознавания речи (по умолчанию turbo, 0,6 ГБ — хорошо понимает русский)
//   [--no-npm]                    не запускать npm install
// Что делает: 1) ffmpeg ≥ 8 с фильтром whisper (находит или ставит: Windows — winget, macOS — brew);
// 2) модель whisper (ggml) в папку с путём латиницей; 3) копирует template/ и ставит npm-зависимости;
// 4) находит в системе шрифты из базы и копирует в public/fonts, пишет src/fontManifest.ts.
// Лицензионные шрифты (SF Pro, Fatal) в скилл не вложены — берутся только с компьютера пользователя.
// Пути к ffmpeg и модели сохраняются в ~/.kinetic-reels/config.json — их берут words.mjs, qa.mjs, cutout.mjs, storyboard.mjs.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { once } from "node:events";
import { execSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { CONFIG_DIR, CONFIG_FILE, readConfig, writeConfig } from "./env.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const tpl = path.resolve(here, "../template");
const argv = process.argv.slice(2);
const opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const dest = path.resolve(argv.find((a, i) => !a.startsWith("--") && !(i > 0 && argv[i - 1] === "--model")) ?? "reel");
const install = argv.includes("--install");
const noNpm = argv.includes("--no-npm") || argv.includes("--no-install");
const win = process.platform === "win32", mac = process.platform === "darwin";

// turbo — сжатая large-v3-turbo (q5_0): почти та же точность на русском, в 3 раза меньше полной
const MODELS = {
  turbo: { file: "ggml-large-v3-turbo-q5_0.bin", size: "0,6 ГБ" },
  full: { file: "ggml-large-v3-turbo.bin", size: "1,6 ГБ" },
  small: { file: "ggml-small.bin", size: "0,5 ГБ" },
};
const modelKey = opt("--model", "turbo");
if (!MODELS[modelKey]) { console.error(`неизвестная модель ${modelKey}: turbo | full | small`); process.exit(1); }

// ── 0. Node ─────────────────────────────────────────────────────────────
const nodeMajor = +process.versions.node.split(".")[0];
if (nodeMajor < 18) {
  console.error(`Node ${process.versions.node} слишком старый, нужен ≥ 18. Обнови: ${win ? "winget install -e --id OpenJS.NodeJS.LTS" : mac ? "brew install node" : "через пакетный менеджер / nodejs.org"}`);
  process.exit(1);
}

// ── 1. ffmpeg с whisper ─────────────────────────────────────────────────
const probe = (bin) => {
  const r = spawnSync(bin, ["-hide_banner", "-filters"], { encoding: "utf8" });
  if (r.error || !r.stdout) return null;
  return { bin, whisper: /^\s*\S+\s+whisper\s/m.test(r.stdout) };
};
const findWingetFfmpeg = () => {
  const base = path.join(process.env.LOCALAPPDATA ?? "", "Microsoft", "WinGet");
  const out = [path.join(base, "Links", "ffmpeg.exe")];
  const pk = path.join(base, "Packages");
  if (fs.existsSync(pk)) for (const d of fs.readdirSync(pk).filter((n) => /^Gyan\.FFmpeg/i.test(n))) {
    const walk = (p, depth) => {
      if (depth > 3 || !fs.existsSync(p)) return;
      for (const e of fs.readdirSync(p, { withFileTypes: true })) {
        const q = path.join(p, e.name);
        if (e.isDirectory()) walk(q, depth + 1);
        else if (e.name.toLowerCase() === "ffmpeg.exe") out.push(q);
      }
    };
    walk(path.join(pk, d), 0);
  }
  return out;
};
const findFfmpeg = () => {
  const cands = [readConfig().ffmpeg, "ffmpeg", ...(win ? findWingetFfmpeg() : []), ...(mac ? ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"] : [])].filter(Boolean);
  let any = null;
  for (const c of cands) {
    const p = probe(c);
    if (p?.whisper) return p;
    any ??= p;
  }
  return any;
};
const sibling = (ff, name) => (path.isAbsolute(ff) ? path.join(path.dirname(ff), name + (win ? ".exe" : "")) : name);

// ── 2. модель whisper — путь только латиницей (whisper.cpp на Windows не открывает кириллицу) ──
const ascii = (p) => /^[\x20-\x7E]*$/.test(p);
const modelDir = () => {
  const d = path.join(CONFIG_DIR, "models");
  return !win || ascii(d) ? d : "C:\\kinetic-reels\\models";
};
const modelPath = () => {
  const saved = readConfig().model;
  if (saved && fs.existsSync(saved)) return saved;
  const p = path.join(modelDir(), MODELS[modelKey].file);
  return fs.existsSync(p) ? p : null;
};
const download = async (url, file) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const res = await fetch(url, { redirect: "follow" });
  if (!res.ok || !res.body) throw new Error(`скачивание ${url}: HTTP ${res.status}`);
  const total = +(res.headers.get("content-length") ?? 0);
  const part = file + ".part";
  const ws = fs.createWriteStream(part);
  let got = 0, shown = -10;
  for await (const chunk of res.body) {
    if (!ws.write(chunk)) await once(ws, "drain");
    got += chunk.length;
    const pct = total ? Math.floor((got / total) * 100) : 0;
    if (total && pct >= shown + 10) { shown = pct; console.log(`  … ${pct}% (${(got / 1e9).toFixed(2)} ГБ)`); }
  }
  await new Promise((r) => ws.end(r));
  fs.renameSync(part, file);
};

// ── проверка ────────────────────────────────────────────────────────────
let ff = findFfmpeg();
let model = modelPath();
const projectReady = fs.existsSync(path.join(dest, "package.json"));
const modulesReady = fs.existsSync(path.join(dest, "node_modules"));
const missing = [];
if (!ff?.whisper) missing.push(ff ? `ffmpeg с фильтром whisper (сейчас ${ff.bin} без него) — установка ${win ? "через winget (Gyan.FFmpeg)" : mac ? "через brew" : "пакетным менеджером"}` : `ffmpeg ≥ 8 с whisper — установка ${win ? "через winget (Gyan.FFmpeg)" : mac ? "через brew" : "пакетным менеджером"}`);
if (!model) missing.push(`модель распознавания речи ${MODELS[modelKey].file} (${MODELS[modelKey].size}) с huggingface.co → ${modelDir()}`);
if (!noNpm && !modulesReady) missing.push("библиотеки Remotion (npm install, ~300 МБ)");

console.log(`Node ${process.versions.node} ✓`);
console.log(ff?.whisper ? `ffmpeg ✓ ${ff.bin}` : "ffmpeg ✗");
console.log(model ? `модель ✓ ${model}` : "модель ✗");
if (missing.length && !install) {
  console.log("\nНе хватает:\n" + missing.map((m) => "  • " + m).join("\n"));
  console.log(`\nСпроси пользователя один раз, можно ли поставить и скачать это, и запусти:\n  node "${fileURLToPath(import.meta.url)}" "${dest}" --install${modelKey !== "turbo" ? " --model " + modelKey : ""}`);
  process.exit(2);
}

// ── установка ───────────────────────────────────────────────────────────
if (!ff?.whisper) {
  console.log("ставлю ffmpeg …");
  const cmd = win
    ? ["winget", ["install", "-e", "--id", "Gyan.FFmpeg", "--accept-source-agreements", "--accept-package-agreements", "--silent"]]
    : mac ? ["brew", ["install", "ffmpeg"]] : ["sudo", ["-n", "apt-get", "install", "-y", "ffmpeg"]];
  const r = spawnSync(cmd[0], cmd[1], { stdio: "inherit" });
  if (r.error?.code === "ENOENT") {
    console.error(win
      ? "Нет winget. Он ставится вместе с «Установщик приложений» (App Installer) из Microsoft Store — попроси пользователя открыть Store и обновить его, потом повтори."
      : mac ? "Нет Homebrew. Его установка требует пароль пользователя: попроси его выполнить команду с brew.sh, потом повтори."
        : "Не удалось поставить ffmpeg автоматически (нужен sudo). Попроси пользователя установить ffmpeg ≥ 8 со сборкой whisper.");
    process.exit(3);
  }
  ff = findFfmpeg();
  if (!ff?.whisper) {
    console.error(`ffmpeg установлен (${ff?.bin ?? "?"}), но без фильтра whisper. Нужна сборка ffmpeg ≥ 8 с --enable-whisper (на Windows — Gyan full build). Найди такую сборку для этой системы и укажи путь в ${CONFIG_FILE} ("ffmpeg": "…").`);
    process.exit(3);
  }
}
writeConfig({ ffmpeg: ff.bin, ffprobe: sibling(ff.bin, "ffprobe") });

if (!model) {
  const file = path.join(modelDir(), MODELS[modelKey].file);
  console.log(`скачиваю модель ${MODELS[modelKey].file} (${MODELS[modelKey].size}) → ${file}`);
  await download(`https://huggingface.co/ggerganov/whisper.cpp/resolve/main/${MODELS[modelKey].file}`, file);
  model = file;
}
writeConfig({ model });

// ── проект ──────────────────────────────────────────────────────────────
// Безопасное рекурсивное копирование (Node 22 fs.cpSync на Windows падает с 0xC0000409 на симлинках с кириллицей)
const copyTree = (src, dst) => {
  fs.mkdirSync(dst, { recursive: true });
  for (const e of fs.readdirSync(src, { withFileTypes: true })) {
    const s = path.join(src, e.name);
    const d = path.join(dst, e.name);
    if (e.isDirectory()) copyTree(s, d);
    else fs.copyFileSync(s, d);
  }
};
if (!projectReady) {
  copyTree(tpl, dest);
  console.log("шаблон →", dest);
} else console.log("проект уже есть, обновляю зависимости и шрифты:", dest);

if (!noNpm && !fs.existsSync(path.join(dest, "node_modules"))) {
  console.log("npm install …");
  execSync(win ? "npm.cmd install --no-audit --no-fund" : "npm install --no-audit --no-fund", { cwd: dest, stdio: "inherit" });
}

// ── шрифты из системы ───────────────────────────────────────────────────
const home = os.homedir();
const dirs = win
  ? ["C:\\Windows\\Fonts", path.join(process.env.LOCALAPPDATA ?? "", "Microsoft", "Windows", "Fonts")]
  : mac
    ? ["/System/Library/Fonts", "/Library/Fonts", path.join(home, "Library/Fonts")]
    : ["/usr/share/fonts", "/usr/local/share/fonts", path.join(home, ".fonts"), path.join(home, ".local/share/fonts")];
const files = [];
const walk = (d, depth = 0) => {
  if (!fs.existsSync(d) || depth > 3) return;
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p, depth + 1);
    else if (/\.(ttf|otf)$/i.test(e.name)) files.push(p);
  }
};
dirs.forEach((d) => walk(d));

// ключ базы → шаблон имени файла, вес. Первый найденный файл побеждает.
const WANT = [
  { key: "sfPro", family: "SF Pro Display Local", re: /sf[-_ ]?pro[-_ ]?display[-_ ]?(regular)?\.(otf|ttf)$/i, weight: "400" },
  { key: "fatal", family: "Fatal Local", re: /fatal.*\.(otf|ttf)$/i, weight: "700" },
  { key: "bebasCyr", family: "Bebas Neue Cyrillic Local", re: /bebas[-_ ]?neue[-_ ]?cyrillic\.(otf|ttf)$/i, weight: "400" },
  { key: "anton", family: "Anton Local", re: /^anton(-regular)?\.(otf|ttf)$/i, weight: "400" },
  { key: "sloop", family: "Sloop Script Local", re: /sloop.*\.(otf|ttf)$/i, weight: "400" },
  { key: "segoeScript", family: "Segoe Script Local", re: /segoe[-_ ]?script[-_ ]?bold\.(otf|ttf)$|segoescb\.ttf$/i, weight: "700" },
  { key: "arial", family: "Arial Local", re: /^arial\.ttf$/i, weight: "400" },
  { key: "arialBold", family: "Arial Bold Local", re: /^(arialbd|arial[-_ ]?bold)\.ttf$/i, weight: "700" },
];
const outDir = path.join(dest, "public", "fonts");
fs.mkdirSync(outDir, { recursive: true });
const manifest = [];
for (const w of WANT) {
  const f = files.find((p) => w.re.test(path.basename(p)));
  if (!f) { console.log(`  — ${w.key}: не найден, будет открытый аналог`); continue; }
  const name = path.basename(f).replace(/[^\w.\-() ]/g, "_");
  fs.copyFileSync(f, path.join(outDir, name));
  manifest.push({ key: w.key, family: w.family, file: name, weight: w.weight });
  console.log(`  ✓ ${w.key}: ${f}`);
}
fs.writeFileSync(
  path.join(dest, "src", "fontManifest.ts"),
  `// Сгенерировано scripts/setup.mjs (${new Date().toISOString().slice(0, 10)})\nexport const LOCAL_FONTS: { key: string; family: string; file: string; weight?: string; style?: string }[] = ${JSON.stringify(manifest, null, 2)};\n`,
);
console.log(`\nготово. ffmpeg: ${ff.bin}\nмодель: ${model}\nшрифтов из системы: ${manifest.length}. Проверка: node render.mjs FontSpecimen`);
