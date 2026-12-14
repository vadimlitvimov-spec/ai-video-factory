// Пути к инструментам для всех скриптов скилла. Пишет их setup.mjs --install в ~/.kinetic-reels/config.json.
// Переопределить можно переменными окружения FFMPEG, FFPROBE, WHISPER_MODEL.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const CONFIG_DIR = path.join(os.homedir(), ".kinetic-reels");
export const CONFIG_FILE = path.join(CONFIG_DIR, "config.json");

export const readConfig = () => {
  try { return JSON.parse(fs.readFileSync(CONFIG_FILE, "utf8")); } catch { return {}; }
};
export const writeConfig = (patch) => {
  fs.mkdirSync(CONFIG_DIR, { recursive: true });
  const c = { ...readConfig(), ...patch };
  fs.writeFileSync(CONFIG_FILE, JSON.stringify(c, null, 2));
  return c;
};

const cfg = readConfig();
export const FFMPEG = process.env.FFMPEG || cfg.ffmpeg || "ffmpeg";
export const FFPROBE = process.env.FFPROBE || cfg.ffprobe || "ffprobe";
export const WHISPER_MODEL = process.env.WHISPER_MODEL || cfg.model;
