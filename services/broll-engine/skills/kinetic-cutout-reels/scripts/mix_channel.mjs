// node mix_channel.mjs --video <in.mp4> --voice <voice.mp3> --out <final.mp4> [options]
//
// Студийный микшер нашего канала v4.0 (v3.0 @InsiderForce + v4.0 @pronin.media):
// 1. Вытягивает голос точно к −15.5 LUFS (с музыкой) или к −14.8 LUFS в сухом экспертном режиме (--no-music).
// 2. Сажает фирменную музыку канала (track-1111) на −27.0 LUFS (−11.5 LU под голосом), старт 0.0 с, фейд 0.1 с.
//    При --no-music музыка полностью отключается (как в 29/30 роликах @pronin.media: плотный голос + тактильные UI-SFX).
// 3. Провалы музыки (--drops / ключ "drops" в cues.json): −16 дБ, мягкий спад 0.10 с и чёткий возврат 0.06 с.
// 4. НОВИНКА v4.0 — глухие паузы музыки (--mutes / ключ "mutes" в cues.json): резкий уход в −60 дБ (фейд 0.025 с)
//    под комедийный/ударный обрыв речи на полуслове (как в #05 и #23 @pronin.media).
// 5. Упреждение переходов: whoosh сдвигается на −4 кадра (−133 мс), swipe на −2 кадра (−67 мс)
//    (отключается по cues[i].exact = true или флагом --no-anticipate).
// 6. НОВИНКА v4.0 — тактильные составные макросы из проверенных студийных WAV (без запрещённых звонов!):
//    - "typing": серия из count (по умолч. 6) нажатий key/type каждые step (2.5) кадра с живой динамикой;
//    - "drag": пара мягкий pop при захвате + чёткий snap при отпускании (dropAt / dur, по умолч. +12 кадров);
//    - "cascade": быстрая серия из count (по умолч. 4) тиков tick каждые step (3) кадра с мягким нарастанием;
//    - алиасы "slash" / "marker" -> "pen", "toggle" -> "clack", "camera" -> "shutter".
// 7. Жёсткий фильтр BANNED_SFX (ding, powerup, levelup, riser, forge, chime, notify, ping, sparkle)
//    + калибровка цеха (SFX_DB − 1.5 дБ) + лимитер alimiter=limit=0.84:level=0 (пик −1.5 dBFS) + -c:v copy.

import { execFileSync } from "node:child_process";
import path from "node:path";
import { FFMPEG, FFPROBE } from "./env.mjs";

const args = process.argv.slice(2);
const flag = (k) => args.includes(k);
const hasOpt = (k) => args.includes(k);
const opt = (k, d = null) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };

const video = opt("--video");
const voice = opt("--voice");
const out = opt("--out");
const noMusic = flag("--no-music");
const music = noMusic ? null : opt("--music");
const cuesFile = opt("--cues");
const dropsFile = opt("--drops");
const mutesFile = opt("--mutes");
const sfxDir = opt("--sfx-dir", path.resolve("public/sfx"));
const voiceTarget = Number(opt("--voice-lufs", noMusic && !hasOpt("--voice-lufs") ? "-14.8" : "-15.5"));
const musicTarget = Number(opt("--music-lufs", "-27.0"));
const noAnticipate = flag("--no-anticipate");

if (!video || !voice || !out) {
  console.error(
    "Использование: node mix_channel.mjs --video out/Reel.mp4 --voice public/audio/voice.mp3 --out final.mp4 " +
      "[--music public/audio/track-1111.mp3 | --no-music] [--cues cues.json] [--drops drops.json] [--mutes mutes.json] " +
      "[--sfx-dir public/sfx] [--voice-lufs -15.5] [--music-lufs -27.0] [--no-anticipate]"
  );
  process.exit(1);
}

const py = `
import array, json, math, re, subprocess, tempfile, wave
from pathlib import Path

FFMPEG = ${JSON.stringify(FFMPEG)}
FFPROBE = ${JSON.stringify(FFPROBE)}
VIDEO = Path(${JSON.stringify(path.resolve(video))})
VOICE = Path(${JSON.stringify(path.resolve(voice))})
OUT = Path(${JSON.stringify(path.resolve(out))})
NO_MUSIC = ${noMusic ? "True" : "False"}
MUSIC = Path(${JSON.stringify(music ? path.resolve(music) : "")}) if ${music ? "True" : "False"} else None
CUES_FILE = Path(${JSON.stringify(cuesFile ? path.resolve(cuesFile) : "")}) if ${cuesFile ? "True" : "False"} else None
DROPS_FILE = Path(${JSON.stringify(dropsFile ? path.resolve(dropsFile) : "")}) if ${dropsFile ? "True" : "False"} else None
MUTES_FILE = Path(${JSON.stringify(mutesFile ? path.resolve(mutesFile) : "")}) if ${mutesFile ? "True" : "False"} else None
SFX_DIR = Path(${JSON.stringify(path.resolve(sfxDir))})
ANTICIPATE = {} if ${noAnticipate ? "True" : "False"} else {"whoosh": 0.133, "swipe": 0.067}

BANNED = {"ding", "powerup", "levelup", "riser", "forge", "chime", "notify", "ping", "sparkle"}
ALIASES = {
    "slash": "pen",
    "marker": "pen",
    "pen_stroke": "pen",
    "toggle": "clack",
    "camera": "shutter",
}
SFX_DB = {
    "click": -12, "type": -19, "whoosh": -18, "crumble": -16, "thud": -19, "confirm": -24,
    "shutter": -16, "error": -21, "glitch": -15, "scratch": -22, "rewind": -21, "pop": -17,
    "rustle": -29, "key": -14, "impact": -16, "warn": -20, "tick": -16, "crack": -17,
    "swipe": -16, "puff": -19, "dive": -18, "snap": -17, "drawer": -21, "scan": -22,
    "buzz": -20, "deal": -18, "slide": -19, "shuffle": -20, "fan": -18, "chain": -18,
    "latch": -15, "pen": -20, "clack": -16, "paper": -22, "anvil": -19, "slime": -19, "press": -17,
}

dur = float(subprocess.check_output([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(VIDEO)], text=True).strip())
SR = 44100
tmp_files = []

def measure_lufs(p, limit_dur=None):
    cmd = [FFMPEG] + (["-t", f"{limit_dur:.3f}"] if limit_dur else []) + ["-i", str(p), "-af", "ebur128=peak=true", "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.findall(r"I:\\s*([-\\d.]+)\\s*LUFS", r.stderr)
    return float(m[-1]) if m else -20.0

def parse_ranges(raw_list):
    res = []
    for item in raw_list or []:
        if isinstance(item, list) and len(item) >= 2:
            a, b = float(item[0]) / 30.0, float(item[1]) / 30.0
            if b > a:
                res.append((a, b))
        elif isinstance(item, dict):
            a = float(item["fromSec"]) if "fromSec" in item else float(item.get("from", 0)) / 30.0
            b = float(item["toSec"]) if "toSec" in item else float(item.get("to", 0)) / 30.0
            if b > a:
                res.append((a, b))
    return res

def get_cue_sec(c):
    if "sec" in c:
        return float(c["sec"])
    raw_f = c["at"] if "at" in c else (c["frame"] if "frame" in c else c.get("f", 0))
    return float(raw_f) / 30.0

def expand_cues(raw_list):
    expanded = []
    macros = 0
    banned_cnt = 0
    for c in raw_list or []:
        if not isinstance(c, dict):
            continue
        kind = str(c.get("kind") or c.get("sound") or c.get("sfx") or "").lower().strip()
        if not kind:
            continue
        if kind in BANNED:
            banned_cnt += 1
            continue
        at_sec = get_cue_sec(c)
        base_db = c.get("db")
        exact = bool(c.get("exact", False))

        if kind == "typing":
            macros += 1
            count = max(1, int(c.get("count", 6)))
            step_sec = float(c.get("stepSec", float(c.get("step", 2.5)) / 30.0))
            vel = [0.0, -2.0, -1.0, 0.8, -1.5, -0.5]
            for i in range(count):
                k = "key" if (i % 2 == 0) else "type"
                db = (float(base_db) if base_db is not None else SFX_DB[k]) + vel[i % len(vel)]
                expanded.append({"kind": k, "sec": at_sec + i * step_sec, "db": db, "exact": True})
        elif kind == "drag":
            macros += 1
            if "dropSec" in c:
                drop_sec = float(c["dropSec"])
            elif "dropAt" in c:
                drop_sec = float(c["dropAt"]) / 30.0
            else:
                dur_f = float(c.get("dur", 12))
                drop_sec = at_sec + dur_f / 30.0
            pop_db = (float(base_db) if base_db is not None else SFX_DB["pop"]) - 2.0
            snap_db = (float(base_db) if base_db is not None else SFX_DB["snap"])
            expanded.append({"kind": "pop", "sec": at_sec, "db": pop_db, "exact": True})
            expanded.append({"kind": "snap", "sec": max(at_sec + 0.05, drop_sec), "db": snap_db, "exact": True})
        elif kind == "cascade":
            macros += 1
            count = max(1, int(c.get("count", 4)))
            step_sec = float(c.get("stepSec", float(c.get("step", 3.0)) / 30.0))
            for i in range(count):
                ramp = -3.0 + (3.0 * i / max(1, count - 1))
                db = (float(base_db) if base_db is not None else SFX_DB["tick"]) + ramp
                expanded.append({"kind": "tick", "sec": at_sec + i * step_sec, "db": db, "exact": True})
        else:
            mapped = ALIASES.get(kind, kind)
            if mapped in BANNED:
                banned_cnt += 1
                continue
            item = {"kind": mapped, "sec": at_sec, "exact": exact}
            if base_db is not None:
                item["db"] = float(base_db)
            expanded.append(item)
    return expanded, macros, banned_cnt

cues_raw = []
drops = []
mutes = []
if CUES_FILE and CUES_FILE.exists():
    loaded = json.loads(CUES_FILE.read_text(encoding="utf-8"))
    if isinstance(loaded, dict):
        cues_raw = loaded.get("cues", [])
        drops.extend(parse_ranges(loaded.get("drops", [])))
        mutes.extend(parse_ranges(loaded.get("mutes", [])))
    elif isinstance(loaded, list):
        cues_raw = loaded
if DROPS_FILE and DROPS_FILE.exists():
    drops.extend(parse_ranges(json.loads(DROPS_FILE.read_text(encoding="utf-8"))))
if MUTES_FILE and MUTES_FILE.exists():
    mutes.extend(parse_ranges(json.loads(MUTES_FILE.read_text(encoding="utf-8"))))

v_lufs = measure_lufs(VOICE)
v_gain = round(${voiceTarget} - v_lufs, 2)
mode_note = ", сухой экспертный режим --no-music" if NO_MUSIC else ""
print(f"Голос: {v_lufs} LUFS -> {v_gain:+.2f} dB (цель ${voiceTarget} LUFS{mode_note})")

inputs = ["-i", str(VIDEO), "-i", str(VOICE)]
filters = [f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={v_gain}dB,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[v]"]
buses = ["[v]"]
next_idx = 2

if NO_MUSIC:
    print("Музыка: выключена (--no-music)")
elif MUSIC and MUSIC.exists():
    m_lufs = measure_lufs(MUSIC, dur)
    m_gain = round(${musicTarget} - m_lufs, 2)
    print(f"Музыка: {m_lufs} LUFS -> {m_gain:+.2f} dB (цель ${musicTarget} LUFS, провалов: {len(drops)}, глухих пауз: {len(mutes)})")
    if drops or mutes:
        raw_m = subprocess.check_output([
            FFMPEG, "-v", "error", "-t", f"{dur:.3f}", "-i", str(MUSIC),
            "-af", f"aformat=sample_rates={SR}:channel_layouts=stereo,afade=t=in:st=0:d=0.10,afade=t=out:st={max(0.1, dur-0.65):.3f}:d=0.65,volume={m_gain}dB",
            "-f", "s16le", "-",
        ])
        ma = array.array("h")
        ma.frombytes(raw_m)
        n_frames = len(ma) // 2
        env = [1.0] * n_frames

        def apply_envelope(ranges, floor_db, in_sec, out_sec):
            duck = 10.0 ** (floor_db / 20.0)
            in_s = max(1, int(in_sec * SR))
            out_s = max(1, int(out_sec * SR))
            for a_sec, b_sec in ranges:
                a_i = max(0, int(round(a_sec * SR)))
                b_i = min(n_frames, int(round(b_sec * SR)))
                for i in range(max(0, a_i - in_s), min(n_frames, b_i + out_s)):
                    if i < a_i:
                        t = (i - (a_i - in_s)) / in_s
                        g = 1.0 + (duck - 1.0) * (0.5 - 0.5 * math.cos(math.pi * t))
                    elif i < b_i:
                        g = duck
                    else:
                        t = (i - b_i) / out_s
                        g = duck + (1.0 - duck) * (0.5 - 0.5 * math.cos(math.pi * t))
                    if g < env[i]:
                        env[i] = g

        # Провалы (−16 дБ, мягкий спад 0.10 с и чёткий возврат 0.06 с)
        apply_envelope(drops, -16.0, 0.10, 0.06)
        # Глухие паузы (−60 дБ, мгновенный безщелчковый спад/возврат 0.025 с)
        apply_envelope(mutes, -60.0, 0.025, 0.025)

        for i in range(n_frames):
            g = env[i]
            if g < 0.9999:
                ma[i * 2] = int(round(ma[i * 2] * g))
                ma[i * 2 + 1] = int(round(ma[i * 2 + 1] * g))

        tmp_m = Path(tempfile.gettempdir()) / f"kr_music_bus_{OUT.stem}.wav"
        with wave.open(str(tmp_m), "wb") as wf:
            wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
            wf.writeframes(ma.tobytes())
        tmp_files.append(tmp_m)
        inputs += ["-i", str(tmp_m)]
        filters.append(f"[{next_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{dur:.3f}[m]")
    else:
        inputs += ["-i", str(MUSIC)]
        filters.append(f"[{next_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{dur:.3f},afade=t=in:st=0:d=0.10,afade=t=out:st={max(0.1, dur-0.65):.3f}:d=0.65,volume={m_gain}dB[m]")
    buses.append("[m]")
    next_idx += 1

if cues_raw:
    expanded, macros_cnt, skipped = expand_cues(cues_raw)
    total_s = int(math.ceil(dur * SR))
    buf = [0.0] * (total_s * 2)
    cache = {}
    used = 0
    lead_shifted = 0
    for c in expanded:
        kind = c["kind"]
        if kind in BANNED:
            skipped += 1
            continue
        wav_p = SFX_DIR / f"{kind}.wav"
        if not wav_p.exists():
            continue
        if kind not in cache:
            raw = subprocess.check_output([FFMPEG, "-v", "error", "-i", str(wav_p), "-ar", str(SR), "-ac", "2", "-f", "s16le", "-"])
            a = array.array("h")
            a.frombytes(raw)
            cache[kind] = a
        db = float(c.get("db", SFX_DB.get(kind, -18))) - 1.5
        gain = 10.0 ** (db / 20.0)
        at_sec = float(c["sec"])
        if not c.get("exact", False) and kind in ANTICIPATE:
            at_sec = max(0.0, at_sec - ANTICIPATE[kind])
            lead_shifted += 1
        start = max(0, int(round(at_sec * SR))) * 2
        src = cache[kind]
        end = min(len(buf), start + len(src))
        for i in range(end - start):
            buf[start + i] += src[i] * gain
        used += 1
    if cues_raw and used == 0:
        print("ВНИМАНИЕ: в cues.json есть записи, но ни один SFX не сработал — проверь поля kind/sound и имена wav в public/sfx!")
    tmp_sfx = Path(tempfile.gettempdir()) / f"kr_sfx_bus_{OUT.stem}.wav"
    out_pcm = array.array("h", (max(-32767, min(32767, int(round(x)))) for x in buf))
    with wave.open(str(tmp_sfx), "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(out_pcm.tobytes())
    tmp_files.append(tmp_sfx)
    print(f"SFX: {used} акцентов (из {len(cues_raw)} записей, макросов: {macros_cnt}, упреждено: {lead_shifted}, отброшено запрещённых: {skipped})")
    inputs += ["-i", str(tmp_sfx)]
    filters.append(f"[{next_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{dur:.3f}[s]")
    buses.append("[s]")

filters.append(f"{''.join(buses)}amix=inputs={len(buses)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.84:attack=5:release=60:level=0[mix]")
OUT.parent.mkdir(parents=True, exist_ok=True)
r = subprocess.run([
    FFMPEG, "-y", *inputs,
    "-filter_complex", ";".join(filters),
    "-map", "0:v:0", "-map", "[mix]",
    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
    "-shortest", "-movflags", "+faststart", str(OUT),
], capture_output=True, text=True)
for tf in tmp_files:
    if tf.exists():
        tf.unlink()
if r.returncode != 0:
    print("FFmpeg error:", r.stderr[-1000:])
    raise SystemExit(r.returncode)

eb = subprocess.run([FFMPEG, "-i", str(OUT), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
fi = re.findall(r"I:\\s*([-\\d.]+)\\s*LUFS", eb.stderr)[-1]
fp = re.findall(r"Peak:\\s*([-\\d.]+)\\s*dBFS", eb.stderr)[-1]
print(f"ГОТОВО: {OUT} | I={fi} LUFS | Peak={fp} dBFS | {OUT.stat().st_size/1048576:.2f} MB")
`;

execFileSync(process.platform === "win32" ? "python" : "python3", ["-c", py], { stdio: "inherit" });
