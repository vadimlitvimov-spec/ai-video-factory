"""Production graphics stage on kinetic-cutout-reels v6.0 for opted-in accounts.

Owner 08.12.2026 («да переводи их двоих»): accounts listed in /opt/video-factory-own-broll/kinetic-accounts.json
(creator-gamma, creator-beta) get job.json → kinetic_graphics: true at init; every other hero keeps
tools/skill_broll.py untouched.

Contract matches tools/studio_graphics.py:
- The factory runs script → gift → voice → materials (collector into broll/assets/) → logo_alpha as usual.
- No presenter/HeyGen, no factory montage/captions/music/ending: kinetic-cutout-reels builds the full
  1080×1920 @30fps video with live collected clips/logos/GitHub/docs, editorial word-by-word typography,
  channel sound (-15.3 LUFS, drops, zero banned SFX) and custom CTA on ×1.08 voice clock + 0.3 s lead.
- Agent runs through run.agent('skill', ...) so account pool quotas, 1-video-1-account binding,
  retries, usage accounting and panel progress all work natively.
- finish(run) delivers delivery/final.mp4 + delivery/final-x1.15.mp4 (no second speed-up) + delivery/review.json.
"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

CODE = Path('/opt/video-factory-own-broll')
ACCOUNTS_FILE = CODE / 'kinetic-accounts.json'
SKILL_DIR = CODE / 'skills' / 'kinetic-cutout-reels'
STUDIO_ROOT = Path('/srv/video-factory/kinetic-studio')
HISTORY_FILE = STUDIO_ROOT / 'history_v6.json'
NODE_MODULES_SRC = Path('/srv/video-factory/skill-studio/node_modules')
PUBLISHED = 'final-x1.15.mp4'
DEFAULT_SPEED = 1.08
LEAD_SEC = 0.30
PROGRESS_LIMIT = 4 * 3600
KINETIC_MODEL = 'claude-opus-5-5'
KINETIC_EFFORT = 'xhigh'
TOOLS = ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash', 'WebSearch', 'WebFetch']
SAFE_CMDS = (
    'node', 'npx', 'python3', 'ffmpeg', 'ffprobe',
    'cp', 'mv', 'ls', 'mkdir', 'rm', 'touch',
    'cat', 'echo', 'printf', 'grep', 'rg', 'sed', 'awk',
    'head', 'tail', 'wc', 'find', 'sort', 'uniq', 'cut', 'tr',
    'stat', 'file', 'du', 'pwd', 'which', 'curl', 'bash', 'sh', 'test',
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _own(path: Path):
    if os.geteuid() != 0:
        return
    import pwd
    pw = pwd.getpwnam('factory')
    try:
        if path.is_dir():
            for root, dirs, files in os.walk(path):
                os.chown(root, pw.pw_uid, pw.pw_gid)
                for name in dirs + files:
                    p = os.path.join(root, name)
                    if not os.path.islink(p):
                        os.chown(p, pw.pw_uid, pw.pw_gid)
        elif path.exists() and not path.is_symlink():
            os.chown(path, pw.pw_uid, pw.pw_gid)
    except OSError:
        pass


def accounts() -> set:
    try:
        data = json.loads(ACCOUNTS_FILE.read_text(encoding='utf-8'))
        arr = data.get('accounts') if isinstance(data, dict) else []
        return {str(a).strip() for a in (arr or []) if str(a).strip()}
    except (OSError, ValueError, TypeError):
        return set()


def for_account(account) -> bool:
    return bool(account and str(account).strip() in accounts())


def white_dot_accounts() -> set:
    try:
        data = json.loads(ACCOUNTS_FILE.read_text(encoding='utf-8'))
        arr = data.get('white_dot_accounts') if isinstance(data, dict) else []
        return {str(a).strip() for a in (arr or []) if str(a).strip()}
    except (OSError, ValueError):
        return set()


def is_white_dot(account) -> bool:
    return bool(account and str(account).strip() in white_dot_accounts())


def enabled(run) -> bool:
    return bool((run.load('job.json', {}) or {}).get('kinetic_graphics'))


def account_of(run) -> str:
    acc = (run.load('job.json', {}) or {}).get('account')
    if acc:
        return str(acc)
    m = re.match(r'^net-\d{8}-([^-]+)-', run.slug)
    return m.group(1) if m else 'default'


def speed(run) -> float:
    import obr as O
    acc = account_of(run)
    val = (getattr(O, 'ACCOUNT_SPEED', None) or {}).get(acc)
    try:
        return float(val) if val else DEFAULT_SPEED
    except (TypeError, ValueError):
        return DEFAULT_SPEED


def work_dir(run) -> Path:
    # Contains '/.work/' so agy_run._isolated_cwd runs directly inside work_dir without symlink cloning.
    return STUDIO_ROOT / '.work' / run.slug


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _free_port(start: int = 3610, end: int = 3890) -> int:
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])


def load_history(hero: str) -> list:
    if not HISTORY_FILE.is_file():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding='utf-8'))
        return list((data.get('by_hero') or {}).get(hero) or [])[-4:]
    except (OSError, ValueError, TypeError):
        return []


def save_history_entry(hero: str, entry: dict):
    STUDIO_ROOT.mkdir(parents=True, exist_ok=True)
    _own(STUDIO_ROOT)
    lock_path = HISTORY_FILE.with_suffix('.lock')
    with lock_path.open('a') as lock:
        _own(lock_path)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding='utf-8')) if HISTORY_FILE.is_file() else {'by_hero': {}}
        except (OSError, ValueError):
            data = {'by_hero': {}}
        by_hero = data.setdefault('by_hero', {})
        arr = [x for x in (by_hero.get(hero) or []) if x.get('slug') != entry.get('slug')]
        arr.append(entry)
        by_hero[hero] = arr[-14:]
        tmp = HISTORY_FILE.with_name(f'.history_v6.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        _own(tmp)
        os.replace(tmp, HISTORY_FILE)


def probe_video(mp4: Path) -> dict:
    try:
        out = subprocess.check_output(
            [
                'ffprobe', '-v', 'error', '-show_entries',
                'stream=codec_type,width,height,r_frame_rate:format=duration',
                '-of', 'json', str(mp4),
            ],
            text=True, timeout=30,
        )
        j = json.loads(out)
        streams = j.get('streams') or []
        v = next((s for s in streams if s.get('codec_type') == 'video'), None) or {}
        has_audio = any(s.get('codec_type') == 'audio' for s in streams)
        dur = float((j.get('format') or {}).get('duration') or 0)
        fps = 30.0
        rate = str(v.get('r_frame_rate') or '30/1')
        if '/' in rate:
            a, b = rate.split('/', 1)
            if float(b):
                fps = round(float(a) / float(b), 3)
        return {
            'width': int(v.get('width') or 0),
            'height': int(v.get('height') or 0),
            'fps': fps,
            'duration': round(dur, 3),
            'audio': has_audio,
        }
    except Exception:
        return {'width': 0, 'height': 0, 'fps': 0.0, 'duration': 0.0, 'audio': False}


def _probe_clip_label(mp4: Path) -> str:
    info = probe_video(mp4)
    if not info['width']:
        return '?'
    return f"{info['width']}x{info['height']}, {info['duration']:.1f}s ({int(round(info['duration'] * 30))}f)"


def import_collected_assets(job_dir: Path, work: Path) -> dict:
    """Copy ALL real collected clips, project logos, GitHub screenshots and site/docs pages into public/collected/."""
    src_root = job_dir / 'broll' / 'assets'
    dst_root = work / 'public' / 'collected'
    dst_root.mkdir(parents=True, exist_ok=True)
    counts = {'clips': 0, 'logos': 0, 'github': 0, 'pages': 0}
    lines = ['# Реальные материалы от сборщика цеха (`public/collected/`)', '']

    clips_src = src_root / 'clips'
    lines.append('## 1. Видео-клипы сборщика (`collected/clips/` — СТРОГИЙ ФИЛЬТР: вставляй через `<RealVideoClip>` ТОЛЬКО наглядные визуальные демо; терминалы, логи и мелкий английский интерфейс ВЫКИДЫВАЙ!)')
    if clips_src.is_dir():
        clips_dst = dst_root / 'clips'
        clips_dst.mkdir(exist_ok=True)
        mp4s = []
        for f in sorted(clips_src.iterdir()):
            if f.is_file() and f.stat().st_size > 1024:
                shutil.copy2(f, clips_dst / f.name)
                if f.suffix.lower() == '.mp4':
                    mp4s.append(clips_dst / f.name)
        counts['clips'] = len(mp4s)
        if mp4s:
            for m in mp4s:
                info = _probe_clip_label(m)
                prev = [
                    f'`public/collected/clips/{p.name}`'
                    for p in (clips_dst / f'{m.stem}.first.jpg', clips_dst / f'{m.stem}.last.jpg')
                    if p.is_file()
                ]
                prev_s = (' | превью для read_file: ' + ', '.join(prev)) if prev else ''
                lines.append(f'- `collected/clips/{m.name}` ({info}){prev_s}')
        else:
            lines.append('- (видео-клипов в этом заказе сборщик не нашёл)')
    else:
        lines.append('- (папки clips в этом заказе нет)')
    lines.append('')

    logos_src = src_root / 'logos'
    lines.append('## 2. Настоящие логотипы проектов (`collected/logos/` — используй свободно через `<ProjectLogo>` или `<Img>`!)')
    if logos_src.is_dir():
        logos_dst = dst_root / 'logos'
        logos_dst.mkdir(exist_ok=True)
        for f in sorted(logos_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100 and f.suffix.lower() not in ('.ico', '.icns'):
                shutil.copy2(f, logos_dst / f.name)
                counts['logos'] += 1
                lines.append(f'- `collected/logos/{f.name}` ({f.stat().st_size // 1024} KB)')
    if counts['logos'] == 0:
        lines.append('- (готовых логотипов нет — загрузи через icons.mjs)')
    lines.append('')

    gh_src = src_root / 'github'
    lines.append('## 3. Скриншоты GitHub (`collected/github/` — ЛИМИТ: максимум 1 `<RealPagePan>` на весь ролик и НЕ раньше 10-й секунды, только один крупный якорь названия/звёзд, либо 0!)')
    if gh_src.is_dir():
        gh_dst = dst_root / 'github'
        gh_dst.mkdir(exist_ok=True)
        for f in sorted(gh_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100:
                shutil.copy2(f, gh_dst / f.name)
                if f.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'):
                    counts['github'] += 1
                    lines.append(f'- `collected/github/{f.name}` ({f.stat().st_size // 1024} KB)')
    if counts['github'] == 0:
        lines.append('- (нет готовых скринов GitHub — сними через capture.mjs)')
    lines.append('')

    pages_src = src_root / 'pages'
    lines.append('## 4. Скриншоты сайтов (`collected/pages/` — НЕ лепи в сцены окна с английскими абзацами и мелким текстом; передавай смысл своими наглядными сценами!)')
    if pages_src.is_dir():
        pages_dst = dst_root / 'pages'
        pages_dst.mkdir(exist_ok=True)
        for f in sorted(pages_src.iterdir()):
            if f.is_file() and f.stat().st_size > 100:
                shutil.copy2(f, pages_dst / f.name)
                if f.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'):
                    counts['pages'] += 1
                    lines.append(f'- `collected/pages/{f.name}` ({f.stat().st_size // 1024} KB)')
    if counts['pages'] == 0:
        lines.append('- (нет готовых скринов сайтов — сними через capture.mjs --github-site / --url)')
    lines.append('')

    (work / 'brief' / 'collected_manifest.md').write_text('\n'.join(lines), encoding='utf-8')
    return counts


def prepare_voice_and_words(job_dir: Path, work: Path, tempo: float):
    src_mp3 = job_dir / 'voice' / 'narration.mp3'
    src_words = job_dir / 'voice' / 'words.txt'
    dst_mp3 = work / 'public' / 'audio' / 'voice.mp3'
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    delay_ms = int(round(LEAD_SEC * 1000))

    subprocess.run(
        [
            'ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src_mp3),
            '-af', f'atempo={tempo},adelay={delay_ms}|{delay_ms},apad=pad_dur=0.45',
            '-ar', '44100', '-ac', '2', '-c:a', 'libmp3lame', '-b:a', '192k',
            str(dst_mp3),
        ],
        check=True, timeout=180,
    )
    dur = float(
        subprocess.check_output(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(dst_mp3)],
            text=True, timeout=30,
        ).strip()
    )
    total_frames = int(round(dur * 30.0))

    mapped = [f'# duration_sec={dur:.2f} total_frames={total_frames} fps=30 speed={tempo} delay_sec={LEAD_SEC:.2f}']
    if src_words.is_file():
        for line in src_words.read_text(encoding='utf-8').splitlines():
            parts = line.strip().split('\t')
            if len(parts) >= 4:
                try:
                    t0 = float(parts[1]) / tempo + LEAD_SEC
                    t1 = float(parts[2]) / tempo + LEAD_SEC
                    f0 = int(round(t0 * 30.0))
                    f1 = int(round(t1 * 30.0))
                    mapped.append(f'{f0:4d}..{f1:4d} ({t0:5.2f}s)  {parts[3]}')
                except ValueError:
                    continue
    (work / 'public' / 'audio' / 'words_frames.txt').write_text('\n'.join(mapped) + '\n', encoding='utf-8')
    return dur, total_frames


def prepare(run) -> dict:
    """Idempotent workspace setup under /srv/video-factory/kinetic-studio/.work/<slug>."""
    work = work_dir(run)
    meta_file = work / 'brief' / 'kinetic_meta.json'
    if (work / 'package.json').is_file() and meta_file.is_file():
        try:
            meta = json.loads(meta_file.read_text(encoding='utf-8'))
            if (work / 'public' / 'audio' / 'voice.mp3').is_file():
                return meta
        except (OSError, ValueError):
            pass

    (STUDIO_ROOT / '.work').mkdir(parents=True, exist_ok=True)
    _own(STUDIO_ROOT / '.work')
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(SKILL_DIR / 'template', work, ignore=shutil.ignore_patterns('node_modules', '*.prev-*'))
    nm = work / 'node_modules'
    # Keep the original shared studio working. New installs have their own
    # Kinetic dependencies, matched to this template's Remotion version.
    prepared = (STUDIO_ROOT / '.vf-template').is_file()
    modules = STUDIO_ROOT / 'node_modules' if prepared else NODE_MODULES_SRC
    if not (modules / 'remotion/package.json').is_file():
        raise RuntimeError('Подготовьте Remotion командой python scripts/prepare-studios.py')
    nm.symlink_to(modules, target_is_directory=True)
    if prepared:
        # Copy only generated media. Never import another order's collected materials.
        source = STUDIO_ROOT / 'public'
        for pattern in ('sfx/*.wav', 'assets/stickers/claude_star3d.png', 'audio/track-1111.mp3'):
            for asset in source.glob(pattern):
                dst = work / 'public' / asset.relative_to(source)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(asset, dst)
    (work / 'src' / 'fontManifest.ts').write_text(
        'export const LOCAL_FONTS: { key: string; family: string; file: string; weight?: string; style?: string }[] = [];\n',
        encoding='utf-8',
    )
    if is_white_dot(account_of(run)):
        theme_p = work / 'src' / 'lib' / 'ChannelTheme.tsx'
        if theme_p.is_file():
            t = theme_p.read_text(encoding='utf-8')
            t = t.replace('bg: "#F4F2EE",', 'bg: "#FFFFFF",', 1)
            t = t.replace('bgWarm: "#EFECE5",', 'bgWarm: "#F8F8FA",', 1)
            t = t.replace('soft: "#EDE9E1",', 'soft: "#F2F2F5",', 1)
            t = t.replace('line: "#E2DCD2",', 'line: "#E6E6EB",', 1)
            t = t.replace('DEFAULT_CANVAS_VARIANT: "cream" | "white" = "cream";',
                          'DEFAULT_CANVAS_VARIANT: "cream" | "white" = "white";', 1)
            theme_p.write_text(t, encoding='utf-8')
        reel_p = work / 'src' / 'Reel.tsx'
        if reel_p.is_file():
            r = reel_p.read_text(encoding='utf-8')
            r = r.replace('<ChannelCanvas grid="plus" />', '<ChannelCanvas grid="dots" variant="white" />', 1)
            reel_p.write_text(r, encoding='utf-8')

    brief_dir = work / 'brief'
    brief_dir.mkdir(exist_ok=True)
    for fn in ('narration.txt', 'sources.md', 'brief.md', 'assets.md'):
        src = run.d / 'script' / fn
        if src.is_file():
            shutil.copy2(src, brief_dir / fn)

    tempo = speed(run)
    collected = import_collected_assets(run.d, work)
    dur, total_frames = prepare_voice_and_words(run.d, work, tempo=tempo)
    meta = {
        'slug': run.slug,
        'account': account_of(run),
        'speed': tempo,
        'lead_sec': LEAD_SEC,
        'duration': round(dur, 3),
        'total_frames': total_frames,
        'collected': collected,
        'prepared_at': now(),
    }
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    _own(work)
    return meta


def extra(work: Path, port: int) -> dict:
    """claude_extra for run.agent('skill', ...) — translated cleanly by agy_run.translate()."""
    import agy_run
    import claude_run

    cfg = claude_run.settings()
    agy_homes = sorted({
        str(a['home'])
        for a in list(cfg.get('pool_accounts') or []) + list(cfg.get('accounts') or [])
        if isinstance(a, dict) and a.get('home') and agy_run.is_agy(a)
    })
    allow = [
        f'Read({SKILL_DIR}/**)',
        f'Read({work}/**)',
        f'Write({work}/**)',
        f'Edit({work}/**)',
        *[f'Read({h}/.gemini/**)' for h in agy_homes],
        'Glob',
        'Grep',
        'WebSearch',
        'WebFetch',
        *[f'Bash({cmd} *)' for cmd in SAFE_CMDS],
    ]
    return {
        'tools': TOOLS,
        'allowed': allow,
        'model': KINETIC_MODEL,
        'effort': KINETIC_EFFORT,
        'env': {
            'REMOTION_PORT': str(port),
            'REMOTION_CONCURRENCY': '2',
            'BASH_DEFAULT_TIMEOUT_MS': '900000',
            'BASH_MAX_TIMEOUT_MS': '1200000',
        },
    }


def build_prompt(run, work: Path, meta: dict) -> str:
    hero = meta['account']
    if is_white_dot(hero):
        bg_instruction = (
            '**Единый ЧИСТЫЙ БЕЛЫЙ фон в серую точку (как у краба)** в корне `<Reel>`: '
            '`<ChannelCanvas grid="dots" variant="white" />` + `<CornerWatermark opacity={0.11} size={0.4} corners={["tl", "br"]} />`. '
            'СТРОГО БЕЗ бежевого/кремового фона и без чёрных/цветных фонов всего кадра (тёмными бывают только рамки самих видео и тёмных страниц внутри кадра!).'
        )
    else:
        bg_instruction = (
            '**Единый кремовый фон канала** в корне `<Reel>`: '
            '`<ChannelCanvas grid="plus" />` (или `grid="dots"`) + `<CornerWatermark opacity={0.11} size={0.4} corners={["tl", "br"]} />`. '
            'Никаких чёрных/цветных фонов всего кадра (тёмными бывают только рамки самих видео и тёмных страниц внутри кадра!).'
        )
    dur = meta['duration']
    total_frames = meta['total_frames']
    collected = meta['collected']
    recent = load_history(hero)

    recent_note = (
        'Недавние ролики этого аккаунта (НЕ повторяй те же визуальные ходы и финал!): '
        + '; '.join(f"{r.get('slug', '?')}: {r.get('summary', '?')}" for r in recent)
        if recent
        else 'Недавних роликов v6.0 у этого аккаунта пока нет — задай сильный, оригинальный уровень!'
    )
    clips_note = (
        f"В `public/collected/clips/` лежат {collected['clips']} видео-клипов (`.mp4`) от сборщика. ОБЯЗАТЕЛЬНО осмотри их превью `*.first.jpg`/`*.last.jpg` через `read_file` и **жёстко отфильтруй**: вставляй через `<RealVideoClip>` (`<OffthreadVideo muted>`) **ТОЛЬКО** наглядную визуальную картинку (3D, анимация, вектор, эффект до/после). Если клип — это чёрный терминал, бегущие строчки логов, список задач или мелкий англоязычный интерфейс — **ВЫКИНИ его и НЕ вставляй**, передай смысл чистой понятной авторской сценой!"
        if collected.get('clips', 0) > 0
        else 'В этом заказе у сборщика нет видео-клипов — опирайся на авторские живые React/SVG-сцены с крупными студийными макро-фото, настоящие логотипы из `public/collected/logos/` и максимум 1 крупный факт-якорь (вроде шапки GitHub со звёздами после 10-й с).'
    )

    return f"""Собери готовый вертикальный ролик 1080×1920 @30fps для заказа `{run.slug}` по скилу `kinetic-cutout-reels` v6.1 (**Чистые наглядные авторские сцены БЕЗ лишних текстовых окон и нечитаемых скринов**).
Рабочая папка проекта: `{work}`
Папка скила: `{SKILL_DIR}`
Точная длительность озвучки `public/audio/voice.mp3`: **{dur:.2f} с = ровно {total_frames} кадров** (`REEL_FRAMES = {total_frames}`, `FPS = 30`).

**Собранные материалы сборщика в `public/collected/`:** видео-клипов: {collected.get('clips', 0)}, логотипов проектов: {collected.get('logos', 0)}, скринов GitHub: {collected.get('github', 0)}, страниц сайтов: {collected.get('pages', 0)}.
{clips_note}
{recent_note}

**ГЛАВНОЕ ПРАВИЛО v6.1 (против текстовых окон — обязательно соблюдай!):**
Зритель с телефона за 1–2 секунды на сцену НЕ читает мелкий английский текст в скриншотах сайтов, GitHub и тёмных терминалах — такие окна выглядят как шум и портят ролик.
- **Окна со скринами сайтов / GitHub (`<RealPagePan>`):** СТРОГО **максимум 1 окно на весь ролик** (или `0`!) и **НЕ раньше 10-й секунды (`frame >= 300`)**, длительностью ≤ 3 с, только на одном крупном факте-якоре (например, шапка GitHub с названием и звёздами крупно). В остальных сценах **НИКАКИХ** окон со скринами сайта/документации и **НИКАКИХ** фейковых чёрных окон терминала с мелким текстом!
- **Первые 10 секунд (`0..300`):** строго **0** окон, **0** скринов, **0** тёмных терминалов — только мощный понятный визуальный образ, живое действие, настоящие логотипы и крупный пословный русский текст!
- **Настоящие логотипы (`public/collected/logos/`):** используй свободно через `<ProjectLogo>` / `<Img>` — они считываются за доли секунды.

Выполни строго по шагам:

1. **Прочитай правила и ВСЕ материалы заказа:**
   - `{SKILL_DIR}/SKILL.md` и `{SKILL_DIR}/references/author-craft.md` (**главные правила v6.1!**)
   - `{work}/src/lib/MediaStage.tsx` (`RealVideoClip`, `RealPagePan`, `TextHighlight`, `ProjectLogo`), `ChannelTheme.tsx`, `Editorial.tsx`, `Transitions.tsx`
   - `{work}/brief/narration.txt` (текст речи), `{work}/brief/assets.md`, `{work}/brief/collected_manifest.md`, `{work}/brief/sources.md`, `{work}/public/audio/words_frames.txt`

2. **Осмотри материалы сборщика ГЛАЗАМИ (`read_file`) и сделай 3–4 студийных макро-фото:**
   - Открой через `read_file` логотипы `public/collected/logos/*` и превью клипов `public/collected/clips/*.first.jpg` / `*.last.jpg` (если есть). Честно отсеки все терминалы, логи и мелкий английский интерфейс!
   - **Студийные макро-фото реальных физических предметов (3–4 штуки под главные метафоры сцен — НЕ генерируй краба и НЕ подменяй стикером зрелищное живое видео продукта!):**
     - Вызови встроенного субагента `image-generator`: *«Macro commercial studio product photograph of a REAL physical <предмет>, authentic metallic/glass/paper/PCB textures, crisp studio catalog lighting, 3/4 angle, 85mm lens, centered 65% on pure solid #FFFFFF white background, NO drop shadow, NO text, STRICTLY NO cartoon, NO clay, NO cute 3D icon, NO vector»*.
     - Вырежи в стикер `node {SKILL_DIR}/scripts/sticker.mjs <файл> public/assets/stickers/<имя>_sticker.png --outline 16` и проверь глазами (`read_file`).

3. **ПРИДУМАЙ УНИКАЛЬНУЮ И ПОНЯТНУЮ РЕЖИССУРУ КАЖДОЙ СЦЕНЫ С НУЛЯ:**
   - В `src/lib/` **намеренно убраны шаблонные «кубики Лего»** — не воссоздавай один и тот же трафарет «чек → одометр → две корзины → одинаковая карточка»!
   - Передай каждую фразу речи **наглядным визуальным действием прямо в `src/Reel.tsx` (React + SVG + крупные студийные макро-фото + настоящие логотипы + отобранные визуальные видео-демо)**, чтобы зритель понял смысл за 1 секунду даже без звука и без чтения мелкого английского текста!
   - {bg_instruction}
   - **Правило 0,5 секунды (НОЛЬ мёртвых слайдов!):** каждые `15–25 кадров` (`0,5–0,8 с`) на экране обязано происходить живое событие в такт `words_frames.txt` — пословный текст (`EditorialPhrase`), физическая трансформация объектов, движение камеры, смена фазы внутри сцены!
   - **Чередуй масштаб и композицию** — никакой одинаковой полки подряд, 1 ясная главная точка внимания на каждый бит и много чистого воздуха!
   - **Призыв (CTA):** придумай **свой живой чистый 3-фазный финал** под кодовое слово из последних строк `brief/narration.txt` (без тёмных терминальных окон и списков мелкого текста!), **СТРОГО БЕЗ «в директ» / «в личку»**, безопасно выше `y = 1650`.
   - Подключи `<Audio src={{staticFile("audio/voice.mp3")}} />` в корне `<Reel>` и выставь точный `export const REEL_FRAMES = {total_frames};`.

4. **Напиши `src/Reel.tsx`, `cues.json` и `storyboard.json`, затем ПРОВЕРЬ ГЛАЗАМИ:**
   - В `storyboard.json` для каждой сцены кратко укажи `"idea"`.
   - В `cues.json` поставь 2–3 провала музыки `drops` (12–15 кадров перед главными переломами) и 38–52 студийных тактильных акцента (`whoosh`, `swipe`, `impact`, `pop`, `snap`, `click`, `confirm`, `slash`, `drag`, `typing`, `cascade` — **НОЛЬ запрещённых звонов** `ding`/`chime`/`ping`/`riser`/`powerup`!).
   - Проверь TypeScript: `node ./node_modules/typescript/bin/tsc --noEmit` (0 ошибок).
   - Отрендери раскадровку всех сцен: `node storyboard.mjs storyboard.json --comp ReelPreview`, осмотри **КАЖДЫЙ** `out/storyboard/scene_NN.png` через `read_file` и убедись, что в кадре **чисто, воздушно, нет нечитаемого английского текста, лишних окон и тёмных терминалов, а `<RealPagePan>` максимум 1 на весь ролик и не раньше 10-й с!**
   - *(Техническая памятка: файлы читай инструментами `read_file` / `grep_search` / `list_dir`, а в `run_command` вызывай напрямую одиночные команды `node ...` без цепочек `&&`.)*

5. **Собери HD-ролик, сведи звук и ПРОЙДИ ЖЁСТКИЙ FREEZE-ТЕСТ `qa.mjs`:**
   - `node render.mjs Reel`
   - `node {SKILL_DIR}/scripts/mix_channel.mjs --video out/Reel.mp4 --voice public/audio/voice.mp3 --music public/audio/track-1111.mp3 --cues cues.json --sfx-dir public/sfx --out out/final_kinetic.mp4`
   - `node {SKILL_DIR}/scripts/qa.mjs out/final_kinetic.mp4`
   - **ОБЯЗАТЕЛЬНО открой `out/final_kinetic.sheet.jpg` через `read_file` и проверь `замерших кусков (≥1.5 с без события): 0` и отсутствие засилья окон!** Если `qa.mjs` нашёл хоть 1 замерший кусок — вернись в `src/Reel.tsx`, оживи этот участок и перерендери до `0`!

В конце ответь коротко: сколько `<RealPagePan>` и `<RealVideoClip>` использовал (и почему отсеял лишние), какие 3–4 макро-фото сгенерировал, какие уникальные авторские сцены придумал, сколько замерших кусков показал `qa.mjs` (цель 0) и итоговые параметры `out/final_kinetic.mp4`.
"""


def _fallback_build(work: Path, total_frames: int, port: int):
    """If the agent finished editing Reel.tsx but stopped before render or mix, complete render + mix."""
    reel_tsx = work / 'src' / 'Reel.tsx'
    txt = reel_tsx.read_text(encoding='utf-8', errors='replace') if reel_tsx.is_file() else ''
    modified = (f'REEL_FRAMES = {total_frames}' in txt) or (len(txt) > 2500)
    if not modified:
        return
    env = {**os.environ, 'REMOTION_PORT': str(port), 'REMOTION_CONCURRENCY': '2'}
    reel_mp4 = work / 'out' / 'Reel.mp4'
    final_mp4 = work / 'out' / 'final_kinetic.mp4'
    if not reel_mp4.is_file():
        subprocess.run(['node', 'render.mjs', 'Reel'], cwd=str(work), env=env, check=False, timeout=1800)
    if reel_mp4.is_file() and not final_mp4.is_file():
        cmd = [
            'node', str(SKILL_DIR / 'scripts' / 'mix_channel.mjs'),
            '--video', 'out/Reel.mp4',
            '--voice', 'public/audio/voice.mp3',
            '--music', 'public/audio/track-1111.mp3',
            '--sfx-dir', 'public/sfx',
            '--out', 'out/final_kinetic.mp4',
        ]
        if (work / 'cues.json').is_file():
            cmd += ['--cues', 'cues.json']
        subprocess.run(cmd, cwd=str(work), env=env, check=False, timeout=600)


def count_media_tags(tsx_text: str):
    """Count actual JSX <RealPagePan> and <RealVideoClip> tags, ignoring JS/JSX comments."""
    no_block = re.sub(r'/\*.*?\*/', '', tsx_text, flags=re.S)
    no_line = re.sub(r'//[^\n]*', '', no_block)
    return (
        len(re.findall(r'<RealPagePan\b', no_line)),
        len(re.findall(r'<RealVideoClip\b', no_line)),
    )


def qa_check(work: Path, meta: dict, port: int):
    """Return (hard_errors, soft_remarks, qa_info)."""
    _fallback_build(work, meta['total_frames'], port)
    final_mp4 = work / 'out' / 'final_kinetic.mp4'
    hard, soft = [], []
    if not final_mp4.is_file():
        return ['нет out/final_kinetic.mp4 — запусти node render.mjs Reel и mix_channel.mjs'], [], {}

    info = probe_video(final_mp4)
    if (info['width'], info['height']) != (1080, 1920):
        hard.append(f"неверный размер видео {info['width']}x{info['height']}, нужен 1080x1920")
    if not info['audio']:
        hard.append('в out/final_kinetic.mp4 нет звуковой дорожки')
    if abs(info['duration'] - meta['duration']) > 1.8:
        hard.append(f"длина видео {info['duration']:.2f} с расходится с озвучкой {meta['duration']:.2f} с")

    qa = subprocess.run(
        ['node', str(SKILL_DIR / 'scripts' / 'qa.mjs'), str(final_mp4)],
        cwd=str(work), capture_output=True, text=True, timeout=300,
    )
    qa_out = (qa.stdout or '').strip()
    frozen = None
    lufs = None
    m_fr = re.search(r'замерших кусков[^:]*:\s*(\d+)', qa_out)
    if m_fr:
        frozen = int(m_fr.group(1))
        if frozen > 0:
            line = next((l for l in qa_out.splitlines() if 'замерших кусков' in l), '')
            soft.append(f'qa.mjs нашёл замершие куски ({line.strip()}) — оживи их по правилу 0,5 с и перерендери до 0')
    m_lu = re.search(r'громкость I:\s*(-?\d+(?:\.\d+)?)\s*LUFS', qa_out)
    if m_lu:
        lufs = float(m_lu.group(1))
        if not (-18.5 <= lufs <= -12.0):
            soft.append(f'громкость {lufs} LUFS вне коридора −18.5..−12.0 — пересведи через mix_channel.mjs')

    reel_txt = (work / 'src' / 'Reel.tsx').read_text(encoding='utf-8', errors='replace') if (work / 'src' / 'Reel.tsx').is_file() else ''
    rpp_count, rvc_count = count_media_tags(reel_txt)
    if rpp_count > 1:
        soft.append(
            f'в src/Reel.tsx использовано {rpp_count} окон <RealPagePan>, а лимит v6.1 — максимум 1 окно со скрином на весь ролик (и не раньше 10-й с). Убери лишние скрины и замени наглядными сценами.'
        )

    qa_info = {**info, 'frozen': frozen, 'lufs': lufs, 'real_page_pan': rpp_count, 'real_video_clip': rvc_count, 'raw': qa_out[:1200]}
    return hard, soft, qa_info


def graphics(run):
    done = run.d / 'broll' / 'kinetic-done.json'
    if done.is_file():
        return
    run.log('stage', name='graphics', engine='kinetic-v6')
    meta = prepare(run)
    work = work_dir(run)
    port = _free_port()
    cfg = extra(work, port)
    prompt, thread = build_prompt(run, work, meta), None

    hard, soft, qa_info = [], [], {}
    for attempt in range(3):
        run.agent(
            'skill-kinetic', prompt, cwd=str(work), timeout=PROGRESS_LIMIT,
            thread=thread, reuse_completed=True, claude_extra=cfg,
        )
        hard, soft, qa_info = qa_check(work, meta, port)
        if not hard and not soft:
            final_mp4 = work / 'out' / 'final_kinetic.mp4'
            done.write_text(json.dumps({
                'version': '6.1',
                'sha256': sha256_file(final_mp4),
                'work_dir': str(work),
                'speed': meta['speed'],
                'collected': meta['collected'],
                'qa': qa_info,
                'remarks': [],
                'at': now(),
            }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            run.log('kinetic-done', round=attempt + 1, frozen=qa_info.get('frozen'), lufs=qa_info.get('lufs'))
            return
        all_probs = hard + soft
        run.log('kinetic-check', round=attempt + 1, hard=hard, soft=soft)
        if attempt == 2 and not hard:
            # Valid HD video with audio exists; keep soft remarks documented without losing the donor
            final_mp4 = work / 'out' / 'final_kinetic.mp4'
            done.write_text(json.dumps({
                'version': '6.1',
                'sha256': sha256_file(final_mp4),
                'work_dir': str(work),
                'speed': meta['speed'],
                'collected': meta['collected'],
                'qa': qa_info,
                'remarks': soft,
                'with_remarks': True,
                'at': now(),
            }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            run.log('kinetic-done', round=attempt + 1, with_remarks=True, remarks=soft)
            return
        thread = run.threads.get('skill-kinetic')
        prompt = (
            'Проверка цеха нашла замечания, исправь их, пересобери `node render.mjs Reel`, '
            f'пересведи через `node {SKILL_DIR}/scripts/mix_channel.mjs` и прогони `qa.mjs`:\n- '
            + '\n- '.join(all_probs)
        )
    raise RuntimeError('графика kinetic v6 не прошла проверку: ' + '; '.join(hard + soft)[:500])


def _record_history(run, work: Path):
    try:
        ideas = []
        sb_json = work / 'storyboard.json'
        if sb_json.is_file():
            sb = json.loads(sb_json.read_text(encoding='utf-8'))
            items = sb if isinstance(sb, list) else (sb.get('scenes') or [])
            ideas = [str(it.get('idea') or it.get('visual') or '')[:90] for it in items if isinstance(it, dict)]
        save_history_entry(account_of(run), {
            'slug': run.slug,
            'ts': now(),
            'summary': ' | '.join(x for x in ideas[:5] if x)[:300],
        })
    except Exception as e:  # noqa: BLE001 — history never fails delivery
        run.log('kinetic-history', ok=False, error=str(e)[:200])


def finish(run):
    """Deliver kinetic-cutout-reels v6.0 MP4 as delivery/final.mp4 + delivery/final-x1.15.mp4 + review.json."""
    import obr as O
    dl = run.d / 'delivery'
    final, faster, rev = dl / 'final.mp4', dl / PUBLISHED, dl / 'review.json'
    if final.is_file() and faster.is_file() and rev.is_file():
        return
    run.log('stage', name='finish', engine='kinetic-v6')
    work = work_dir(run)
    video = work / 'out' / 'final_kinetic.mp4'
    if not video.is_file():
        raise RuntimeError(f'kinetic finish: нет {video}')
    info = probe_video(video)
    if (info['width'], info['height']) != (1080, 1920) or not info['audio']:
        raise RuntimeError(f'kinetic finish: некорректный MP4 {info}')

    dl.mkdir(parents=True, exist_ok=True)
    partial = dl / 'final.partial.mp4'
    shutil.copyfile(video, partial)
    os.chmod(partial, 0o644)
    os.replace(partial, final)
    O.link_or_copy(final, faster)

    sheet = work / 'out' / 'final_kinetic.sheet.jpg'
    if sheet.is_file():
        shutil.copyfile(sheet, dl / 'sheet.jpg')
        os.chmod(dl / 'sheet.jpg', 0o644)

    video_sha = sha256_file(final)
    done = run.load('broll/kinetic-done.json', {}) or {}
    job = run.load('job.json', {}) or {}
    k = float(done.get('speed') or speed(run))
    record = {
        'video_sha256': video_sha,
        'edition': None,
        'delivered_at': now(),
        'source': 'kinetic-cutout-reels-v6',
        'qa': {
            'gate': 'kinetic-v6',
            'frozen': (done.get('qa') or {}).get('frozen'),
            'lufs': (done.get('qa') or {}).get('lufs'),
            'remarks': done.get('remarks') or [],
            **info,
        },
        'sfx': None,
        'paid': {'voice': run.load('paid/voice.json', {}), 'avatar': {}},
        'owner_acceptance': 'pending',
        'created_at': job.get('created_at'),
        'speed': {
            'factor': k,
            'file': faster.name,
            'sha256': video_sha,
            'source_sha256': video_sha,
            'duration': round(info['duration'], 3),
            'made_at': now(),
            'method': f'kinetic v6: голос уже ×{k} с отступом {LEAD_SEC:.2f} с, картинка и звук сведены на скорости 1 — копия равна final.mp4',
        },
        'lead_s': LEAD_SEC,
    }
    rev.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    O.event(run.d, 'deliver', sha256=video_sha, edition=None, source='kinetic-cutout-reels-v6')
    _record_history(run, work)
    run.log('finish', step='deliver', engine='kinetic-v6', sha256=video_sha[:12], duration=info['duration'])
