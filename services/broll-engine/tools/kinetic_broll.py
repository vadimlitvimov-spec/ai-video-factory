#!/usr/bin/env python3
"""Isolated runner for kinetic-cutout-reels v6.0 inside WSL vf (imports real collected clips/logos/GitHub/pages; never touches skill_broll.py or live releases)."""
import argparse
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/opt/video-factory-own-broll/tools")
import agy_run  # noqa: E402
import claude_run  # noqa: E402

SKILL_DIR = Path("/opt/video-factory-own-broll/skills/kinetic-cutout-reels")
STUDIO_ROOT = Path("/srv/video-factory/kinetic-studio")
HISTORY_FILE = STUDIO_ROOT / "history_v6.json"
JOBS_ROOT = Path("/srv/video-factory/projects/own-broll-mode/jobs")
NODE_MODULES_SRC = Path("/srv/video-factory/skill-studio/node_modules")


def chown_factory(path: Path):
    pw = pwd.getpwnam("factory")
    if path.is_dir():
        for root, dirs, files in os.walk(path):
            os.chown(root, pw.pw_uid, pw.pw_gid)
            for d in dirs:
                p = os.path.join(root, d)
                if not os.path.islink(p):
                    os.chown(p, pw.pw_uid, pw.pw_gid)
            for f in files:
                p = os.path.join(root, f)
                if not os.path.islink(p):
                    os.chown(p, pw.pw_uid, pw.pw_gid)
    elif path.exists() and not path.is_symlink():
        os.chown(path, pw.pw_uid, pw.pw_gid)


def hero_from_slug(slug: str) -> str:
    m = re.match(r"^net-\d{8}-([^-]+)-", slug)
    return m.group(1) if m else "default"


def load_history() -> dict:
    if not HISTORY_FILE.exists():
        return {"by_hero": {}}
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"by_hero": {}}


def save_history_entry(hero: str, entry: dict):
    data = load_history()
    by_hero = data.setdefault("by_hero", {})
    arr = [x for x in by_hero.get(hero, []) if x.get("work_name") != entry.get("work_name")]
    arr.append(entry)
    by_hero[hero] = arr[-12:]
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(HISTORY_FILE)
    chown_factory(HISTORY_FILE)


def probe_video_info(mp4: Path) -> str:
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json", str(mp4),
            ],
            text=True,
        )
        j = json.loads(out)
        st = (j.get("streams") or [{}])[0]
        dur = float((j.get("format") or {}).get("duration") or 0)
        return f"{st.get('width', '?')}x{st.get('height', '?')}, {dur:.1f}s ({int(round(dur * 30))}f)"
    except Exception:
        return "?"


def import_collected_assets(job_dir: Path, work_dir: Path) -> dict:
    """Copy ALL real collected clips, project logos, GitHub screenshots and site/docs pages into public/collected/."""
    src_root = job_dir / "broll" / "assets"
    dst_root = work_dir / "public" / "collected"
    dst_root.mkdir(parents=True, exist_ok=True)
    counts = {"clips": 0, "logos": 0, "github": 0, "pages": 0}
    lines = ["# Реальные материалы от сборщика цеха (`public/collected/`)", ""]

    # 1. Real demo videos (MP4 + preview JPGs)
    clips_src = src_root / "clips"
    lines.append("## 1. Живые видео-примеры (`collected/clips/` — вставляй через `<RealVideoClip>`!)")
    if clips_src.exists():
        clips_dst = dst_root / "clips"
        clips_dst.mkdir(exist_ok=True)
        mp4s = []
        for f in sorted(clips_src.iterdir()):
            if f.is_file() and f.stat().st_size > 1024:
                shutil.copy2(f, clips_dst / f.name)
                if f.suffix.lower() == ".mp4":
                    mp4s.append(clips_dst / f.name)
        counts["clips"] = len(mp4s)
        if mp4s:
            for m in mp4s:
                info = probe_video_info(m)
                first_jpg = clips_dst / f"{m.stem}.first.jpg"
                last_jpg = clips_dst / f"{m.stem}.last.jpg"
                prev = []
                if first_jpg.exists():
                    prev.append(f"`public/collected/clips/{first_jpg.name}`")
                if last_jpg.exists():
                    prev.append(f"`public/collected/clips/{last_jpg.name}`")
                prev_s = (" | превью для read_file: " + ", ".join(prev)) if prev else ""
                lines.append(f"- `collected/clips/{m.name}` ({info}){prev_s}")
        else:
            lines.append("- (видео-клипов в этом заказе сборщик не нашёл)")
    else:
        lines.append("- (папки clips в этом заказе нет)")
    lines.append("")

    # 2. Real project logos
    logos_src = src_root / "logos"
    lines.append("## 2. Настоящие логотипы проектов (`collected/logos/` — используй через `<ProjectLogo>` или `<Img>`!)")
    if logos_src.exists():
        logos_dst = dst_root / "logos"
        logos_dst.mkdir(exist_ok=True)
        for f in sorted(logos_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100:
                shutil.copy2(f, logos_dst / f.name)
                counts["logos"] += 1
                lines.append(f"- `collected/logos/{f.name}` ({f.stat().st_size // 1024} KB)")
    if counts["logos"] == 0:
        lines.append("- (готовых логотипов нет — загрузи через icons.mjs)")
    lines.append("")

    # 3. Real GitHub screenshots (with & without highlights)
    gh_src = src_root / "github"
    lines.append("## 3. Настоящие скриншоты GitHub (`collected/github/` — показывай через `<RealPagePan>`!)")
    if gh_src.exists():
        gh_dst = dst_root / "github"
        gh_dst.mkdir(exist_ok=True)
        for f in sorted(gh_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100:
                shutil.copy2(f, gh_dst / f.name)
                if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    counts["github"] += 1
                    lines.append(f"- `collected/github/{f.name}` ({f.stat().st_size // 1024} KB)")
    if counts["github"] == 0:
        lines.append("- (нет готовых скринов GitHub — сними через capture.mjs)")
    lines.append("")

    # 4. Real documentation & product website screenshots
    pages_src = src_root / "pages"
    lines.append("## 4. Реальные сайты и документация (`collected/pages/` — показывай через `<RealPagePan>`!)")
    if pages_src.exists():
        pages_dst = dst_root / "pages"
        pages_dst.mkdir(exist_ok=True)
        for f in sorted(pages_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100:
                shutil.copy2(f, pages_dst / f.name)
                if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    counts["pages"] += 1
                    lines.append(f"- `collected/pages/{f.name}` ({f.stat().st_size // 1024} KB)")
    if counts["pages"] == 0:
        lines.append("- (нет готовых скринов сайтов — сними через capture.mjs --github-site / --url)")
    lines.append("")

    (work_dir / "brief" / "collected_manifest.md").write_text("\n".join(lines), encoding="utf-8")
    return counts


def prepare_voice_and_words(job_dir: Path, work_dir: Path, speed: float = 1.08):
    src_mp3 = job_dir / "voice" / "narration.mp3"
    src_words = job_dir / "voice" / "words.txt"
    dst_mp3 = work_dir / "public" / "audio" / "voice.mp3"
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-i", str(src_mp3),
            "-af", f"atempo={speed},adelay=300|300,apad=pad_dur=0.45",
            "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k",
            str(dst_mp3),
        ],
        check=True,
    )
    dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst_mp3)],
            text=True,
        ).strip()
    )
    total_frames = int(round(dur * 30.0))

    mapped_lines = [f"# duration_sec={dur:.2f} total_frames={total_frames} fps=30 speed={speed} delay_sec=0.30"]
    if src_words.exists():
        for line in src_words.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split("\t")
            if len(parts) >= 4:
                try:
                    t0 = float(parts[1]) / speed + 0.30
                    t1 = float(parts[2]) / speed + 0.30
                    f0 = int(round(t0 * 30.0))
                    f1 = int(round(t1 * 30.0))
                    word = parts[3]
                    mapped_lines.append(f"{f0:4d}..{f1:4d} ({t0:5.2f}s)  {word}")
                except ValueError:
                    continue
    (work_dir / "public" / "audio" / "words_frames.txt").write_text("\n".join(mapped_lines) + "\n", encoding="utf-8")
    return dur, total_frames


def prepare_workspace(slug: str, speed: float = 1.08, work_suffix: str = ""):
    job_dir = JOBS_ROOT / slug
    if not job_dir.exists():
        raise SystemExit(f"Job not found: {job_dir}")
    work_dir = STUDIO_ROOT / f"{slug}{work_suffix}"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    shutil.copytree(SKILL_DIR / "template", work_dir)
    nm = work_dir / "node_modules"
    if nm.exists() or nm.is_symlink():
        nm.unlink()
    nm.symlink_to(NODE_MODULES_SRC)
    (work_dir / "src" / "fontManifest.ts").write_text(
        "export const LOCAL_FONTS: { key: string; family: string; file: string; weight?: string; style?: string }[] = [];\n",
        encoding="utf-8",
    )

    brief_dir = work_dir / "brief"
    brief_dir.mkdir(exist_ok=True)
    for fn in ("narration.txt", "sources.md", "brief.md", "assets.md"):
        src = job_dir / "script" / fn
        if src.exists():
            shutil.copy2(src, brief_dir / fn)

    collected_counts = import_collected_assets(job_dir, work_dir)
    dur, total_frames = prepare_voice_and_words(job_dir, work_dir, speed=speed)
    chown_factory(work_dir)
    return job_dir, work_dir, dur, total_frames, collected_counts


def build_prompt(slug: str, work_dir: Path, dur: float, total_frames: int, collected: dict, recent: list) -> str:
    recent_note = (
        "Недавние ролики этого аккаунта (НЕ повторяй те же визуальные ходы и финал!): "
        + "; ".join(f"{r.get('slug', '?')}: {r.get('summary', '?')}" for r in recent)
        if recent
        else "Недавних роликов v6.0 у этого аккаунта пока нет — задай сильный, оригинальный уровень!"
    )
    clips_note = (
        f"В `public/collected/clips/` уже лежат **{collected['clips']} реальных видео-примеров (`.mp4`)** от сборщика цеха! ОБЯЗАТЕЛЬНО осмотри их превью `*.first.jpg`/`*.last.jpg` через `read_file` и вставь лучшие живые видео в ролик через `<RealVideoClip>` (`<OffthreadVideo muted>`) как главное живое доказательство работы проектов!"
        if collected["clips"] > 0
        else "В этом заказе у сборщика нет видео-клипов — опирайся на реальные скриншоты GitHub и документации из `public/collected/github/` и `public/collected/pages/`, настоящие логотипы из `public/collected/logos/` и авторские живые React/SVG-сцены с крупными студийными фото-предметами!"
    )

    return f"""Собери готовый вертикальный ролик 1080×1920 @30fps для заказа `{slug}` по скилу `kinetic-cutout-reels` v6.0 (**Авторская режиссура с нуля + реальные видео, логотипы и скрины GitHub от сборщика**).
Рабочая папка проекта: `{work_dir}`
Папка скила: `{SKILL_DIR}`
Точная длительность озвучки `public/audio/voice.mp3`: **{dur:.2f} с = ровно {total_frames} кадров** (`REEL_FRAMES = {total_frames}`, `FPS = 30`).

**Собранные материалы сборщика в `public/collected/`:** видео-клипов: {collected['clips']}, логотипов проектов: {collected['logos']}, скринов GitHub: {collected['github']}, страниц сайтов/документации: {collected['pages']}.
{clips_note}
{recent_note}

Выполни строго по шагам:

1. **Прочитай правила и ВСЕ материалы заказа:**
   - `{SKILL_DIR}/SKILL.md` и `{SKILL_DIR}/references/author-craft.md` (**главные правила v6.0!**)
   - `{work_dir}/src/lib/MediaStage.tsx` (`RealVideoClip`, `RealPagePan`, `TextHighlight`, `ProjectLogo`), `ChannelTheme.tsx`, `Editorial.tsx`, `Transitions.tsx`
   - `{work_dir}/brief/narration.txt` (текст речи)
   - `{work_dir}/brief/assets.md` (что и под какую фразу собрал сборщик цеха!)
   - `{work_dir}/brief/collected_manifest.md` (точные пути всех файлов в `public/collected/`)
   - `{work_dir}/brief/sources.md` и `{work_dir}/public/audio/words_frames.txt` (точные кадры каждого слова!)

2. **Осмотри реальные материалы сборщика ГЛАЗАМИ (`read_file`) и дособери недостающее:**
   - Открой через `read_file` превью `public/collected/clips/*.first.jpg` / `*.last.jpg` (если есть видео), логотипы `public/collected/logos/*` и ключевые скриншоты из `public/collected/github/` и `public/collected/pages/`.
   - **Используй именно эти настоящие логотипы (`<ProjectLogo>` / `<Img>`) и настоящие скрины GitHub/документации (`<RealPagePan>` с зумом и проездом камеры на логотип, звёзды и выделенные фразы)!** Если какого-то скрина (например, крупного среза звёзд `--github-stats` или сайта `--github-site`) не хватает — досними через `node {SKILL_DIR}/scripts/capture.mjs ...`.
   - **Студийные макро-фото реальных физических предметов (2–3 штуки строго по смыслу сцен, где нет живого видео — НЕ генерируй краба и НЕ подменяй стикером реальное видео!):**
     - Вызови встроенного субагента `image-generator`: *«Macro commercial studio product photograph of a REAL physical <предмет>, authentic metallic/glass/paper/PCB textures, crisp studio catalog lighting, 3/4 angle, 85mm lens, centered 65% on pure solid #FFFFFF white background, NO drop shadow, NO text, STRICTLY NO cartoon, NO clay, NO cute 3D icon, NO vector»*.
     - Вырежи в стикер `node {SKILL_DIR}/scripts/sticker.mjs <файл> public/assets/stickers/<имя>_sticker.png --outline 16` и проверь глазами (`read_file`).

3. **ПРИДУМАЙ УНИКАЛЬНУЮ РЕЖИССУРУ КАЖДОЙ СЦЕНЫ С НУЛЯ (ГЛАВНОЕ ТРЕБОВАНИЕ v6.0!):**
   - В `src/lib/` **намеренно убраны шаблонные «кубики Лего»** — не воссоздавай один и тот же трафарет «чек → одометр → две корзины → одинаковая карточка»!
   - Для каждой фразы речи придумай **уникальное визуальное действие и взаимодействие прямо в `src/Reel.tsx` (React + SVG + реальные видео + реальные логотипы + реальные скрины GitHub/документации + крупные студийные фото)**, проходящее «Тест подмены» (сцену нельзя без переделки переставить в ролик на другую тему!).
   - **Единый кремовый фон канала** в корне `<Reel>`: `<ChannelCanvas grid="plus" />` (или `grid="dots"`) + `<CornerWatermark opacity={{0.11}} size={{0.4}} corners={{["tl", "br"]}} />`. Никаких чёрных/цветных фонов всего кадра (тёмными бывают только рамки самих видео и тёмных страниц внутри кадра!).
   - **Правило 0,5 секунды (НОЛЬ мёртвых слайдов!):** каждые `15–25 кадров` (`0,5–0,8 с`) на экране обязано происходить живое событие в такт `words_frames.txt` — пословный текст (`EditorialPhrase` или авторские слова), движение реального видео (`<RealVideoClip>`), плавный проезд/зум камеры (`<RealPagePan>` / `<Camera>`), физическая трансформация объектов, двойной пастельный `<TextHighlight>`, смена фазы внутри сцены!
   - **Чередуй масштаб и композицию** (крупное живое видео на 70–85 % ширины, асимметричные развороты с логотипом/фото, наезд камеры на выделенную цитату документации, живое взаимодействие предметов, инлайн-текст с настоящими логотипами, активный краб Clawd в действии — никакой одинаковой полки подряд!).
   - **Призыв (CTA):** придумай **свой живой 3-фазный финал** под кодовое слово из последних строк `brief/narration.txt` (используя реальные логотипы проектов или фото темы!), **СТРОГО БЕЗ «в директ» / «в личку»**, безопасно выше `y = 1650`.
   - Подключи `<Audio src={{staticFile("audio/voice.mp3")}} />` в корне `<Reel>` и выставь точный `export const REEL_FRAMES = {total_frames};`.

4. **Напиши `src/Reel.tsx`, `cues.json` и `storyboard.json`, затем ПРОВЕРЬ ГЛАЗАМИ:**
   - В `storyboard.json` для каждой сцены кратко укажи `"idea"` (в чём уникальное взаимодействие сцены и какие реальные видео/логотипы/скрины в ней работают).
   - В `cues.json` поставь 2–3 провала музыки `drops` (12–15 кадров перед главными переломами) и 38–52 студийных тактильных акцента (`whoosh`, `swipe`, `impact`, `pop`, `snap`, `click`, `confirm`, `slash`, `drag`, `typing`, `cascade` — **НОЛЬ запрещённых звонов** `ding`/`chime`/`ping`/`riser`/`powerup`!).
   - Проверь TypeScript: `node ./node_modules/typescript/bin/tsc --noEmit` (0 ошибок).
   - Отрендери раскадровку всех сцен: `node storyboard.mjs storyboard.json --comp ReelPreview`, осмотри **КАЖДЫЙ** `out/storyboard/scene_NN.png` через `read_file` и поправь любые огрехи (обрезка, нахлёст, пустой экран, отсутствие реального видео/логотипа).
   - *(Техническая памятка: файлы читай инструментами `read_file` / `grep_search` / `list_dir`, а в `run_command` вызывай напрямую одиночные команды `node ...` без цепочек `&&`.)*

5. **Собери HD-ролик, сведи звук и ПРОЙДИ ЖЁСТКИЙ FREEZE-ТЕСТ `qa.mjs`:**
   - `node render.mjs Reel`
   - `node {SKILL_DIR}/scripts/mix_channel.mjs --video out/Reel.mp4 --voice public/audio/voice.mp3 --music public/audio/track-1111.mp3 --cues cues.json --sfx-dir public/sfx --out out/final_kinetic.mp4`
   - `node {SKILL_DIR}/scripts/qa.mjs out/final_kinetic.mp4`
   - **ОБЯЗАТЕЛЬНО открой `out/final_kinetic.sheet.jpg` через `read_file` и проверь `замерших кусков (≥1.5 с без события): 0`!** Если `qa.mjs` нашёл хоть 1 замерший кусок — вернись в `src/Reel.tsx`, оживи этот участок и перерендери до `0`!

В конце ответь коротко: какие реальные видео-клипы, логотипы проектов и скрины GitHub/документации сборщика вставил, какие уникальные авторские сцены придумал с нуля, сколько замерших кусков показал `qa.mjs` (цель 0) и итоговые параметры `out/final_kinetic.mp4`.
"""


def run_order(slug: str, port: int, effort: str = "xhigh", timeout: int = 2400, work_suffix: str = ""):
    t0 = time.time()
    hero = hero_from_slug(slug)
    recent = load_history().get("by_hero", {}).get(hero, [])[-4:]
    job_dir, work_dir, dur, total_frames, collected = prepare_workspace(slug, work_suffix=work_suffix)
    print(
        f"[{slug}] Workspace ready: {work_dir} | hero={hero} | collected={collected} | voice={dur:.2f}s ({total_frames}f) | port={port}",
        flush=True,
    )

    acc = next((a for a in claude_run.settings().get("accounts") or [] if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        raise SystemExit("No signed-in agy account found in engine.json")

    env = agy_run.base_env(acc)
    env["REMOTION_PORT"] = str(port)
    env["REMOTION_CONCURRENCY"] = "2"

    agy_gemini = Path(env["HOME"]) / ".gemini"
    allow = [
        f"read_file({SKILL_DIR})",
        f"read_file({work_dir})",
        f"write_file({work_dir})",
        f"read_file({agy_gemini})",
        "read_url(*)",
        *[f"command({c})" for c in (
            "node", "npx", "python3", "ffmpeg", "ffprobe",
            "cp", "mv", "ls", "mkdir", "rm", "touch", "cd",
            "cat", "echo", "printf", "grep", "rg", "sed", "awk",
            "head", "tail", "wc", "find", "sort", "uniq", "cut", "tr", "tee", "xargs",
            "stat", "file", "du", "pwd", "which", "env", "dirname", "basename", "realpath", "readlink",
            "curl", "bash", "sh", "test", "true", "false",
        )],
    ]
    settings = {
        "agentMode": "accept-edits",
        "enableTerminalSandbox": False,
        "toolPermission": "request-review",
        "artifactReviewPolicy": "always-proceed",
        "allowNonWorkspaceAccess": True,
        "trustedWorkspaces": [str(work_dir)],
        "permissions": {"allow": allow},
        "disableSlashCommands": True,
        "useG1Credits": False,
        "showTips": False,
        "showFeedbackSurvey": False,
        "notifications": False,
    }
    model = f"gemini-4-neon-{effort}"
    prompt = build_prompt(slug, work_dir, dur, total_frames, collected, recent)
    cmd = [
        str(agy_run.binary()),
        "-p", prompt,
        "--output-format", "stream-json",
        "--disable-slash-commands",
        "--model", model,
        "--settings", json.dumps(settings, ensure_ascii=False),
    ]

    jsonl = work_dir / "agy.jsonl"
    errf = work_dir / "agy.err"
    pw = pwd.getpwnam("factory")

    def drop_privs():
        os.setsid()
        os.setgid(pw.pw_gid)
        os.setuid(pw.pw_uid)

    print(f"[{slug}] Launching agy ({model}) as user factory...", flush=True)
    with open(jsonl, "wb") as out_f, open(errf, "wb") as err_fh:
        proc = subprocess.Popen(
            cmd,
            cwd=str(work_dir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_f,
            stderr=err_fh,
            preexec_fn=drop_privs,
        )
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, 9)
            rc = 124
            print(f"[{slug}] TIMEOUT after {timeout}s!", flush=True)

    elapsed = time.time() - t0
    print(f"[{slug}] agy finished rc={rc} in {elapsed/60:.1f} min", flush=True)

    final_mp4 = work_dir / "out" / "final_kinetic.mp4"
    reel_mp4 = work_dir / "out" / "Reel.mp4"
    reel_tsx = work_dir / "src" / "Reel.tsx"
    reel_text = reel_tsx.read_text(encoding="utf-8", errors="replace") if reel_tsx.exists() else ""
    reel_modified = (f"REEL_FRAMES = {total_frames}" in reel_text) or (len(reel_text) > 2500)
    if not reel_modified:
        print(f"[{slug}] ERROR: agy did not update src/Reel.tsx! Tail of agy.err:", flush=True)
        if errf.exists():
            print(errf.read_text(errors="replace")[-1200:], flush=True)
        return 1
    if not reel_mp4.exists():
        print(f"[{slug}] Running fallback render.mjs Reel...", flush=True)
        subprocess.run(
            ["su", "-s", "/bin/bash", "factory", "-c", f"cd {work_dir} && REMOTION_PORT={port} REMOTION_CONCURRENCY=2 node render.mjs Reel"],
            check=False,
        )
    if reel_mp4.exists() and not final_mp4.exists():
        print(f"[{slug}] Running fallback mix_channel.mjs...", flush=True)
        cues_arg = "--cues cues.json" if (work_dir / "cues.json").exists() else ""
        subprocess.run(
            [
                "su", "-s", "/bin/bash", "factory", "-c",
                f"cd {work_dir} && node {SKILL_DIR}/scripts/mix_channel.mjs --video out/Reel.mp4 --voice public/audio/voice.mp3 --music public/audio/track-1111.mp3 {cues_arg} --sfx-dir public/sfx --out out/final_kinetic.mp4",
            ],
            check=False,
        )

    if final_mp4.exists():
        print(f"[{slug}] Running qa.mjs on {final_mp4}...", flush=True)
        qa = subprocess.run(
            ["su", "-s", "/bin/bash", "factory", "-c", f"node {SKILL_DIR}/scripts/qa.mjs {final_mp4}"],
            capture_output=True, text=True,
        )
        print(f"[{slug}] QA:\n{qa.stdout}", flush=True)
        if qa.stderr:
            print(f"[{slug}] QA ERR:\n{qa.stderr[-400:]}", flush=True)
        ideas = []
        sb_json = work_dir / "storyboard.json"
        if sb_json.exists():
            try:
                sb = json.loads(sb_json.read_text(encoding="utf-8"))
                items = sb if isinstance(sb, list) else sb.get("scenes") or []
                ideas = [str(it.get("idea") or it.get("mechanic") or "")[:90] for it in items if isinstance(it, dict)]
            except Exception:
                pass
        save_history_entry(hero, {
            "work_name": work_dir.name,
            "slug": slug,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "summary": " | ".join(x for x in ideas[:4] if x)[:260],
        })
        return 0
    else:
        print(f"[{slug}] ERROR: {final_mp4} was not produced! Tail of agy.err:", flush=True)
        if errf.exists():
            print(errf.read_text(errors="replace")[-1200:], flush=True)
        return 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--port", type=int, default=3510)
    ap.add_argument("--effort", default="xhigh")
    ap.add_argument("--timeout", type=int, default=2400)
    ap.add_argument("--work-suffix", default="")
    args = ap.parse_args()
    raise SystemExit(run_order(args.slug, args.port, args.effort, args.timeout, args.work_suffix))
