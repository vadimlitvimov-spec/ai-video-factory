// Тайминги слов из голоса пользователя:
//   node words.mjs <voice.(wav|mp3|m4a)> [--lang ru] [--model путь/к/ggml.bin] [--fps 30]
// Выход рядом с голосом: <имя>.words.json — [{w, s, e, f}] (f = кадр начала слова),
//                         <имя>.phrases.json — фразы по паузам [{s, e, f, text}].
// ffmpeg с whisper и модель ставит setup.mjs --install (пути в ~/.kinetic-reels/config.json); можно переопределить --model / WHISPER_MODEL.
// Windows: whisper.cpp не открывает модель по пути с кириллицей — положи её (или жёсткую ссылку) в ASCII-папку.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync, spawnSync } from "node:child_process";
import { FFMPEG, FFPROBE, WHISPER_MODEL } from "./env.mjs";

const a = process.argv.slice(2);
const opt = (k, d) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : d; };
const voice = path.resolve(a[0]);
const lang = opt("--lang", "ru");
const fps = +opt("--fps", "30");
const model = opt("--model", WHISPER_MODEL);
if (!model || !fs.existsSync(model)) {
  console.error("Нет модели whisper. Запусти node <skill>/scripts/setup.mjs <проект> — он покажет, чего не хватает, и с --install скачает модель сам.");
  process.exit(1);
}
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "words-"));
const wav = path.join(tmp, "a16.wav");
execFileSync(FFMPEG, ["-v", "error", "-y", "-i", voice, "-ac", "1", "-ar", "16000", wav]);

// путь модели внутри графа фильтров: двойное экранирование двоеточия (уровень графа + уровень опций)
const esc = (p) => p.replace(/\\/g, "/").replace(/:/g, "\\\\:");
const run = (maxLen, dst) =>
  execFileSync(FFMPEG, ["-v", "error", "-y", "-i", "a16.wav", "-af", `whisper=model=${esc(path.resolve(model))}:language=${lang}:queue=30${maxLen ? ":max_len=1" : ""}:format=srt:destination=${dst}`, "-f", "null", "-"], { cwd: tmp });
run(true, "tok.srt"); // мелкие куски с таймингом (могут резать слово на части)
run(false, "seg.srt"); // фразы с правильными пробелами

const t = (h, m, s, ms) => +h * 3600 + +m * 60 + +s + +ms / 1000;
const srt = (f) =>
  fs.readFileSync(path.join(tmp, f), "utf8").trim().split(/\r?\n\r?\n/).map((b) => {
    const l = b.split(/\r?\n/);
    const m = l[1].match(/(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)/);
    return { w: l.slice(2).join(" ").trim(), s: t(...m.slice(1, 5)), e: t(...m.slice(5, 9)) };
  }).filter((x) => x.w);
const norm = (x) => x.toLowerCase().replace(/[^a-zа-яёіїєґ0-9]/gi, "");

// посимвольная карта времени: каждой букве — время её куска; слова фраз ищем в карте по порядку
const chars = [];
for (const k of srt("tok.srt")) for (const c of norm(k.w)) chars.push({ c, s: k.s, e: k.e });
const words = [];
let pos = 0;
for (const seg of srt("seg.srt")) {
  for (const raw of seg.w.split(/\s+/).filter(Boolean)) {
    const n = norm(raw);
    if (!n) { if (words.length) words[words.length - 1].w += raw; continue; }
    let i = pos;
    const lim = Math.min(chars.length, pos + 60);
    while (i < lim && chars.slice(i, i + n.length).map((x) => x.c).join("") !== n) i++;
    if (i >= lim) { const prev = words.at(-1); const s = Math.max(prev ? prev.e : seg.s, seg.s); words.push({ w: raw, s, e: s + 0.25, guess: true }); continue; }
    words.push({ w: raw, s: chars[i].s, e: chars[i + n.length - 1].e });
    pos = i + n.length;
  }
}

// фразы по паузам ≥0.18 с: начало фразы по звуку точнее, чем у whisper
const log = spawnSync(FFMPEG, ["-hide_banner", "-i", wav, "-af", "silencedetect=noise=-38dB:d=0.18", "-f", "null", "-"], { encoding: "utf8" }).stderr;
const ends = [...log.matchAll(/silence_end: ([0-9.]+)/g)].map((m) => +m[1]);
const starts = [...log.matchAll(/silence_start: ([0-9.]+)/g)].map((m) => +m[1]);
const dur = +execFileSync(FFPROBE, ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav]).toString().trim();
const onsets = starts[0] !== undefined && starts[0] < 0.01 ? ends : [0, ...ends];
const phrases = [];
for (const s of onsets) {
  const e = starts.find((x) => x > s + 0.05) ?? dur;
  const ws = words.filter((w) => w.s >= s - 0.35 && w.s < e - 0.05 && !w.used);
  if (!ws.length) continue;
  ws.forEach((w) => (w.used = true));
  // сдвигаем слова фразы так, чтобы первое совпало с реальным началом звука
  const shift = s - ws[0].s;
  if (Math.abs(shift) < 0.6) ws.forEach((w) => { w.s = Math.max(s, w.s + shift); w.e += shift; });
  phrases.push({ s: +s.toFixed(3), e: +e.toFixed(3), f: Math.round(s * fps), text: ws.map((w) => w.w).join(" ") });
}

// слова с одинаковым временем (whisper склеил) — раскладываем пропорционально длине до следующего слова
for (let i = 0; i < words.length; ) {
  let j = i + 1;
  while (j < words.length && words[j].s - words[i].s < 0.04) j++;
  if (j - i > 1) {
    const end = j < words.length ? words[j].s : words[j - 1].e;
    const lens = words.slice(i, j).map((w) => Math.max(1, norm(w.w).length));
    const total = lens.reduce((x, y) => x + y, 0);
    let acc = 0;
    for (let k = i; k < j; k++) { words[k].s = words[i].s + ((end - words[i].s) * acc) / total; acc += lens[k - i]; }
  }
  i = j;
}
const out = words.map((w) => ({ w: w.w, s: +w.s.toFixed(3), e: +w.e.toFixed(3), f: Math.round(w.s * fps), ...(w.guess ? { guess: true } : {}) }));
const base = voice.replace(/\.[^.]+$/, "");
fs.writeFileSync(base + ".words.json", JSON.stringify(out, null, 1));
fs.writeFileSync(base + ".phrases.json", JSON.stringify(phrases, null, 1));
console.log(`длительность ${dur.toFixed(2)} с = ${Math.ceil(dur * fps)} кадров @${fps}`);
for (const p of phrases) console.log(`  фраза [кадр ${p.f}] ${p.text}`);
console.log("слова:", out.map((x) => `${x.w}(${x.f}${x.guess ? "?" : ""})`).join(" "));
console.log("→", base + ".words.json", base + ".phrases.json");
