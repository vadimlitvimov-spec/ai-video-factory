"""obr: structured server tools of the own B-roll mode (run as factory on video-factory-os).

Every command prints one JSON object: {"ok": true, ...}, {"ok": false, "error": ...}
or {"ok": false, "waiting": true, ...} (exit 0 / 1 / 3). Paid steps are fenced:
voice needs a PASS prevoice review bound to the exact narration, avatar needs that
voice, and a second paid take of either needs --approve-new-take, which the agent
may pass only after the owner's explicit consent. Factory 8.5.4 is imported
read-only; nothing here changes the Factory, its jobs or accepted results.
Top-level imports are stdlib only: the file also runs under the media interpreter.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from asset_cache import capture as cached_asset

CODE = Path(__file__).resolve().parents[1]
ROOT = Path('/srv/video-factory/projects/own-broll-mode')
JOBS = ROOT / 'jobs'
APP = Path('/opt/video-factory/app')
FACTORY = APP / 'factory'
PROFILE = Path('/opt/video-factory/profiles/donor-adaptation/3.0.0/profile.json')
FACTORY_PY = '/opt/video-factory/venv/bin/python'
MEDIA_PY = '/srv/video-factory/projects/stage5/venv/bin/python'
ALIGN_PY = '/srv/video-factory/projects/stage5/align-venv/bin/python'
SAMPLE = Path('/srv/video-factory/projects/broll-own-buryat-20260930')
# main background since 2026-10-03 — «Бумага в точку» (owner's choice; drawn by scripts/make_dotpaper_background.py)
BACKGROUND = CODE / 'assets' / 'bg-dotpaper-v1.png'
BACKGROUND_SHA = 'c85945785f211501da39838b24e9a81238b67f5b030a61c31d9409cc574029b7'
# former no.8 «Солнечные жалюзи» — only for re-runs of orders started before (their index.html uses .bg8)
LEGACY_BACKGROUND = FACTORY / 'assets' / 'sunlit-blinds-v1.png'
LEGACY_BACKGROUND_SHA = '35fe3bce97fb8f8cae4187913f58909d8208380046d56e4a250f84748d96c670'
SFX_DIR = CODE / 'assets' / 'sfx'
SFX_PACK = SFX_DIR / 'sfx-pack.json'
# Владелец 21.11: «powerup удали, чтобы он никогда не появлялся или ему подобный»; «дзынь» просил убрать 30.10, 10.11, 21.11.
# 22.11 «закрой движки»: тот же запрет, что BANNED_SFX студии (studio-graphics/src/lib/light/Sfx.tsx). Такие метки
# в broll/sfx.json выкидываются молча, в пакете их нет. Откат: /srv/video-factory/backups/no-sfx-engines-20261121T215144Z/rollback.sh
# 22.11 туда же chime, ping (с ping-dense), sparkle: владелец прослушал — «убирай все звуки … чтобы их больше не использовали».
# Откат: /srv/video-factory/backups/no-chimes-20261121T220718Z/rollback.sh
BANNED_SFX = frozenset({'riser', 'powerup', 'levelup', 'ding', 'chime', 'ping', 'sparkle'})


def banned_sfx(name):
    """Запрещённый звук или его вариант (riser-2, ding-dense …)."""
    base = str(name or '').strip().lower()
    return any(base == b or base.startswith(b + '-') for b in BANNED_SFX)


MUSIC_DIR = CODE / 'assets' / 'music'
MUSIC_PACK = MUSIC_DIR / 'music-pack.json'
# Music bed (owner's request 2026-10-02): integrated level of the full bed before ducking (voice master is
# −15 LUFS), the «drop» shape and the masking limits checked on the ducked bed. Level and limits are the
# owner's choice by ear on Laya (2026-10-02, stomps bed): −16 LUFS, closest second 3.7 LU under the voice;
# the un-ducked stomps reach −11.3 LUFS momentary, hence the pause limit.
MUSIC_TARGET_LUFS = -16.0
MUSIC_DUCK = 'sidechaincompress=threshold=0.05:ratio=2.5:attack=20:release=400'
MUSIC_PREDROP_LOWPASS = 750
MUSIC_PREDROP_DB = -4
MUSIC_UNDER_VOICE_LU = 3
# Owner 2026-10-21: track 1111 replaced the stomps, then «я бы погромче сделал ничего не слышно» → «+8 дБ» chosen by ear
# (Документы\Новая папка\Музыка 1111). A pack track may carry its own level (`bed_offset_db`) and its own rule
# (`under_voice_lu`, −5 for track 1111: in the loudest second of speech the bed may sit up to 5 LU over that second's
# voice median — such seconds are the phrase edges; on average it stays 6.5–9 LU under the voice).
# The approved bed level (owner, by ear on Laya, 2026-10-02) was set against eleven_multilingual_v2. The eleven_v4
# voice of later orders is more dynamic: at the same loudness the stomp hits came within 0–3 LU of it, and every v4
# order stopped on masking and was delivered at −5 dB (wx-AOllxnww 4.10, q3DoYC8oUwk 4.10). New v4 orders start there
# (job.json → profile.music.voice_offset_db, set at init); gain_db in music.json stays relative to this level.
MUSIC_VOICE_OFFSET_DB = {'eleven_v4': -5.0}
MUSIC_PAUSE_MAX_LUFS = -10
# Delivered tempo (owner's choice by ear 2026-10-05 on h8qy-MBDzho: ×1.2 and ×1.15 tried, ×1.15 kept). obr deliver
# writes final-x1.15.mp4 beside the checked final.mp4: picture and sound together (lips stay on the voice), atempo
# keeps the pitch and the loudness; rubberband sounded the same to the owner. The checked original is not changed.
DELIVERY_SPEED = 1.15
# owner 2026-11-27: «скорость понизим до 1,1 у марка и артема» — Марк (путь Сергея) выдаётся ×1,1 вместо ×DELIVERY_SPEED,
# под тем же именем final-x1.15.mp4 (его публикует сеть). Артём («Студия») — studio_graphics.ACCOUNT_SPEED.
# owner 2026-11-27: «наши женский голос и мужской приведем к 6,4» (слога/с, как Сергей ch4 на ×1,15). Медианы 12 последних
# заказов на ×1 (voice/words.txt, гласные / от первого до последнего слова): «бурят 2» 5,91, Mishki 5,52.
# owner 2026-11-27 («6,4 слога в секунду с паузами», «да, вноси»): Mishki keeps its pauses (VOICE_POST ratio) — a take
# tightened so (voice/tighten.json → config.ratio) is 5,34 слога/с на ×1 (12 дублей, паузы 8 %), ×1,2 → 6,4.
# A take cut the old way keeps ×1,16 of ACCOUNT_SPEED.
# owner 2026-11-28: «женский давай поставим 1,1, всё же слишком быстро идут» — Mishki ×1,1 и с паузами, и без.
PAUSED_SPEED = {}
ACCOUNT_SPEED = {'creator-alpha': 1.08, 'creator-delta': 1.08,   # «бурят 2»: 5,91 слога/с на ×1 → 6,4
                 'creator-gamma': 1.08, 'creator-beta': 1.08,
                 'miss': 1.08}   # 13.12: Ярослав («бурят 2», как остальные парни)


def delivery_speed(d):
    """Actual final delivery speed of order d (account speed once 27.11 lowered male 1.08 / female 1.1)."""
    account = (load(d / 'job.json', {}) or {}).get('account')
    paused = ((load(d / 'voice' / 'tighten.json', {}) or {}).get('config') or {}).get('ratio')
    if paused and account in PAUSED_SPEED:
        return PAUSED_SPEED[account]
    return ACCOUNT_SPEED.get(account, DELIVERY_SPEED)
DEFAULT_LOOK = 'demo_avatar_01'
# Owner 2026-10-13: the heroine gets the same rounded panel as «бурят 2» («сделай как у бурята»): her own source crop
# (X,Y,W,H, 9:8) puts head and shoulders at the same size; looks not listed keep full_frame_fit.
# Owner 2026-10-13: «героиня — одна из наших аватаров». presenters.json lists our presenters: a look there brings its
# voice (when the order names none), the gender of the first-person text, the panel crop and the close-up point.
# Looks not listed keep the profile voice, full_frame_fit and no close-up.
_presenters_file = CODE / 'presenters.json'
if not _presenters_file.is_file():
    _presenters_file = CODE / 'config' / 'presenters.example.json'
PRESENTERS = json.loads(_presenters_file.read_text(encoding='utf-8'))['presenters'] if _presenters_file.is_file() else {}
LOOK_CROPS = {k: v['crop'] for k, v in PRESENTERS.items() if v.get('crop')}
# Chars/s of the final narration for estimates (after VOICE_POST): heroine voice, test order 13.10: 1012 chars → 64.7 s.
VOICE_PACE = {'demo_voice_02': 15.6}
# The owner's near-constant CTA since 2026-10-05 (was «Сохрани, чтобы не потерять.»): only the topic may be added;
# the CTA card shows the blue Telegram icon instead of a bookmark (assets/fx.js FX.cta).
DEFAULT_CTA = 'А полный разбор выложил у себя в Телеграме.'
DEFAULT_CTA_F = 'А полный разбор выложила у себя в Телеграме.'  # presenter gender f
# Speech model of new orders (owner's choice 2026-10-02): Eleven v4 instead of the Factory profile's
# multilingual v2. v4 takes only stability and similarity; the Windows worker accepts exactly these.
# Orders created earlier keep the voice settings frozen in their job.json.
VOICE_MODEL = {'model_id': 'eleven_v4', 'settings': {'stability': 0.5, 'similarity_boost': 0.75}}
VOICE_CATALOG = Path('/srv/video-factory/projects/voice-bridge/catalog.json')  # published by the Windows worker
# Owner 2026-10-13 (heroine voice «8г»): pauses and breaths of this voice are shortened before align with smooth
# joins — silencedetect at threshold_db, the middle of each gap is cut, pad stays at both word edges, qsin crossfade.
# Other voices are untouched. The provider file stays as voice/narration-raw.mp3, the record in voice/tighten.json.
# 2026-11-27: was {'threshold_db': -42, 'keep': 0.05, 'pad': 0.03, 'xfade': 0.025, 'min_gap': 0.10} — every pause cut
# to ~0.075 s; now each pause from 0.15 s keeps 60 % of itself (at most 0.45 s): pauses 6–10 % of the speech, like Sergey
VOICE_POST = {'demo_voice_02': {'threshold_db': -35, 'keep': 0.05, 'pad': 0.03, 'xfade': 0.025, 'min_gap': 0.15,
                                       'ratio': 0.6, 'cap': 0.45}}
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
CHAPTER = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
MIN_FREE = 2 * 1024 ** 3
# Speech pace of the order voice for estimates before the voice exists: eleven_v4 «бурят 2» ×1.0 measured
# 16.6–17.1 chars/s on three takes (2026-10-03…04; 836 chars → 50.3 s). 14.5 overestimated by ~15 %.
CHARS_PER_SECOND = 16.6
HF_ALLOWED = {'diagnose', 'check', 'lint', 'snapshot', 'compare', 'timeline', 'info', 'keyframes', 'beats', 'docs',
              'catalog', 'add', 'capture', 'compositions', 'doctor', 'grade-compare', 'validate', 'inspect', 'layout'}
CAPTION_BANDS = {'S': (874, 96), 'A': (1300, 150), 'V': (1410, 150)}
BROWSERS = '/var/lib/video-factory/browsers'
# Edges of the page camera and empty V frames, measured on the shots (tools/crop_check.py; system Python has Pillow
# and numpy, the Factory venv has neither). Owner 2026-10-08, order KGGpiYJWXHU: 3 of 4 checks before the voice
# returned one more cut line per round.
CROP_CHECK = CODE / 'tools' / 'crop_check.py'
SYSTEM_PY = '/usr/bin/python3'
REPO = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}')
# Opening focus pull (owner's request 2026-10-01, like the Zhilnikov Short wJZvS5kZbxQ): Gaussian sigma
# per first frame at 1080x1920; the zoom eases from +8 % to 1 over the same frames.
INTRO_SIGMA = (16, 10, 5.5, 2.5, 0.8)
# Owner 2026-11-06 («картинка боли и крупный текст с самого первого кадра»): no focus pull — the first frame is
# sharp; `obr render` works as with --no-intro, the pull comes back with INTRO_FOCUS_PULL = True.
INTRO_FOCUS_PULL = False
# Accents on montage cuts (owner's request 2026-10-02, like the Mozg Short tVGMNT6CMS0), in our warm palette.
# flash: full-frame tint per frame from 2 frames before the cut (colour, opacity) — dark red, orange,
# near-white on the cut, then a fading coral-red over the new shot. whip: zoom and blur per frame from the cut.
ACCENTS = {
    'flash': {'max': 3, 'first': -2, 'frames': [('0x5a1610', .55), ('0xd9662b', .78), ('0xfff1dc', .9),
                                                ('0xe0702c', .55), ('0xb3341f', .3), ('0xb3341f', .12)]},
    'whip': {'max': 3, 'first': 0, 'frames': [(1.14, 14), (1.08, 8), (1.035, 3.5), (1.01, 1.2)]},
}
# Close-up of the presenter in A (Mozg alternates medium and close shots): the Factory A geometry scaled
# about a point between the eyes and the chin.
A_GEOMETRY_STYLE = 'left:-216px;top:-420px;width:1512px;height:2688px'
A_GEOMETRY_BOX = (-216, -420, 1512, 2688)  # the Factory A frame: the avatar ×1.4, source x 154–926, y 300–1671


def a_frame_box(frame):
    """presenters.json → a_frame [zoom, x, y]: the presenter's own full-screen (A) frame — the source window from
    (x, y) of 1080/zoom × 1920/zoom, stretched to the frame. Owner 2026-10-14 (heroine «как в 144p»): the Factory ×1.4
    stretches HeyGen's 1080p face; the heroine goes 1:1 ([1, 0, 0]). Returns (left, top, width, height) or None."""
    if not frame:
        return None
    z, x, y = (float(v) for v in frame)
    if not (z >= 1 and x >= 0 and y >= 0 and x + 1080 / z <= 1080.5 and y + 1920 / z <= 1920.5):
        raise Fail(f'presenters.json: a_frame {frame} выходит за кадр 1080x1920')
    return (0.0 - x * z, 0.0 - y * z, 1080 * z, 1920 * z)


FACE_RESTORE = Path('/var/lib/video-factory/face-restore')  # own venv (torch CPU) + weights/SHA256SUMS


def face_restore(d, comp, frames, restore):
    """presenters.json → restore {window}: GFPGAN v1.4 (tools/face_restore.py) on the presenter's frames (since
    2026-10-15 every presenter, A and S frames, before the compose — media_assemble). Owner 2026-10-14: the heroine looked «как в 144p» (HeyGen III smooths a photo avatar's face), picked
    «100 %» from the side-by-side trial. Only the working composition gets the restored avatar: composition-clean
    keeps HeyGen's for the Factory pixel QA, and the A frames are design windows. Cached by avatar, frames, window,
    tool and weights; ≈1,4 s per distinct frame on 8 vCPU (9 s of A ≈ 5 min)."""
    src = comp / 'assets' / 'avatar-iii.mp4'
    tool = CODE / 'tools' / 'face_restore.py'
    python, sums = FACE_RESTORE / 'venv' / 'bin' / 'python', FACE_RESTORE / 'weights' / 'SHA256SUMS'
    if not python.is_file() or not sums.is_file():
        raise Fail(f'Восстановление лица не установлено ({FACE_RESTORE})')
    key = digest({'avatar': sha(src), 'frames': frames, 'window': restore['window'], 'tool': sha(tool),
                  'weights': sums.read_text()})[:20]
    out = d / 'final' / 'cache' / f'avatar-restored-{key}.mp4'
    record = out.with_suffix('.json')
    if not (out.is_file() and record.is_file()):
        free_space()
        partial = out.with_name(out.stem + '.partial.mp4')
        remote = compute_try('face', src, partial, frames, restore['window'], 5400,
                             log=d / 'logs' / 'face-restore.log')
        if remote is not None:
            dump(record, remote)
        else:
            checked([str(python), str(tool), '--input', str(src), '--output', str(partial), '--frames', json.dumps(frames),
                     '--window', restore['window'], '--weights', str(FACE_RESTORE / 'weights'), '--workers', '8',
                     '--threads', '1', '--record', str(record)], d / 'final', 5400, d / 'logs' / 'face-restore.log',
                    what='Восстановление лица')
        expected = video_info(src)['frames']
        if load(record)['frames'] != expected or video_info(partial)['frames'] != expected:
            raise Fail(f'Восстановление лица: число кадров не совпало с аватаром ({expected})')
        os.replace(partial, out)
    temp = src.with_name('avatar-iii.restored.mp4')
    link_or_copy(out, temp)
    os.replace(temp, src)
    return load(record)
def presenter_frames(d, alignment, total):
    """Frame windows (30 fps, inclusive, ±1 frame) where the presenter is on screen: A and S segments of montage.json,
    with the cuts moved to the words as the compose moves them."""
    sys.path.insert(0, str(APP))
    from factory.media_pipeline import align_layout_cuts
    shots = build_shots(d, load(d / 'montage.json'), total)
    align_layout_cuts(shots, [w for w in alignment['word_segments'] if 'start' in w and 'end' in w])
    out, last = [], total - 1
    for s in shots:
        if s['mode'] not in ('A', 'S'):
            continue
        a, b = max(0, s['start_frame'] - 1), min(last, s['end_frame'])
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


CLOSEUP_ZOOM, CLOSEUP_CENTER = 1.28, (540, 600)


class Fail(Exception):
    pass


class Waiting(Exception):
    pass


# ---------- small helpers ----------

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.partial')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def load(path, default=None):
    path = Path(path)
    if not path.is_file():
        if default is not None:
            return default
        raise Fail('Нет файла: ' + str(path))
    return json.loads(path.read_text(encoding='utf-8'))


def jobdir(slug):
    if not SLUG.fullmatch(slug or ''):
        raise Fail('Некорректный slug')
    d = JOBS / slug
    if not (d / 'job.json').is_file():
        raise Fail('Заказ не найден: ' + slug)
    return d


def inside(base, path):
    base = Path(base).resolve()
    path = (base / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if not path.is_relative_to(base):
        raise Fail('Путь вне каталога заказа')
    return path


def add_provenance(d, records):
    """broll/provenance.json gets these records (one per path) under a lock: since 2026-10-08 page shots of one order
    may run side by side (agent_tools runs github-page / page-shot / fetch-url in parallel)."""
    import fcntl
    target = d / 'broll' / 'provenance.json'
    (d / 'logs').mkdir(exist_ok=True)
    with open(d / 'logs' / 'provenance.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prov = load(target, {'assets': []})
        paths = {r['path'] for r in records}
        prov['assets'] = [r for r in prov['assets'] if r['path'] not in paths] + records
        dump(target, prov)


def event(d, step, **data):
    with (d / 'log.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': now(), 'step': step, **data}, ensure_ascii=False, default=str) + '\n')


def media_env():
    env = {k: v for k, v in os.environ.items() if k in {'HOME', 'LANG', 'LC_ALL', 'USER', 'LOGNAME', 'TMPDIR'}}
    env.update(PYTHONPATH=str(APP), HF_HUB_OFFLINE='1',
               PATH='/usr/local/bin:/usr/bin:/bin:/opt/video-factory/venv/bin')
    return env


def run(cmd, cwd, timeout, log, env=None, stdin=None):
    """Bounded subprocess; full output goes to a log, only a tail is returned."""
    log = Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('wb') as out:
        try:
            p = subprocess.run(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, timeout=timeout,
                               env=env or media_env(), input=stdin, start_new_session=True)
            code = p.returncode
        except subprocess.TimeoutExpired:
            code = 124
    lines = log.read_text(errors='replace').splitlines()
    return code, '\n'.join(lines[-40:])


def compute_try(operation, *args, **kwargs):
    # Owner-approved pilot 2026-10-20. The unchanged server implementation remains the fallback.
    try:
        sys.path.append('/opt/video-factory-compute')
        import compute_offload
        if kwargs.get('log'):
            kwargs['log'] = Path(str(kwargs['log']) + '.compute.jsonl')
        return getattr(compute_offload, operation)(*args, **kwargs)
    except Exception:
        return None


def checked(cmd, cwd, timeout, log, env=None, what=None):
    if compute_try('checked', cmd, cwd, timeout, log=log):
        return 'compute worker: media validated and accepted'
    code, tail = run(cmd, cwd, timeout, log, env)
    if code:
        raise Fail((what or Path(cmd[0]).name) + ' завершился с кодом ' + str(code) + '; журнал ' + str(log) + '\n' + tail)
    return tail


def free_space():
    free = shutil.disk_usage('/srv').free
    if free < MIN_FREE:
        raise Fail(f'На сервере свободно {free / 1024 ** 3:.1f} ГБ (< 2 ГБ). Остановлено до решения владельца о месте на диске.')
    return round(free / 1024 ** 3, 2)


def video_info(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-count_packets', '-show_entries',
                          'stream=codec_type,width,height,avg_frame_rate,nb_read_packets:format=duration',
                          '-of', 'json', str(path)], capture_output=True, check=True, timeout=300).stdout
    data = json.loads(out)
    video = next((s for s in data['streams'] if s['codec_type'] == 'video'), None)
    if video is None:
        raise Fail('Нет видеопотока: ' + str(path))
    num, den = video['avg_frame_rate'].split('/')
    return {'width': video['width'], 'height': video['height'], 'fps': round(int(num) / int(den), 3) if int(den) else 0,
            'frames': int(video.get('nb_read_packets') or 0), 'duration': float(data['format'].get('duration') or 0),
            'audio': any(s['codec_type'] == 'audio' for s in data['streams'])}


def link_or_copy(src, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def job_profile(d):
    return load(d / 'job.json')['profile']


def frame_seconds(t):
    """A frame time for data-start/data-duration, rounded down at 6 decimals. Rounding to 4 decimals could
    land after the frame (frame 611 = 20.36666… → «20.3667»): the scene was not yet visible on its first
    frame and the B-roll showed one empty frame (order q3DoYC8oUwk, 2026-10-04)."""
    return f'{math.floor(t * 1e6 + 1e-6) / 1e6:.6f}'


def hf_version(d):
    return job_profile(d)['hyperframes_version']


# ---------- words and anchors ----------

def norm(text):
    return re.sub(r'[^\w]+', '', text.lower().replace('ё', 'е'))


HYPHEN = re.compile(r'[-‐‑]')


def parts(text):
    """Comparable pieces of a word. A hyphenated word («промпт-инъекции») is compared by its parts, so an
    anchor may end on the first one («проверяет и промпт») and the aligner may split it or not."""
    return [p for p in (norm(x) for x in HYPHEN.split(text)) if p]


def phrase_hits(words, phrase, start=0):
    """(first word, next word after the phrase) for every place where the phrase begins at a word's
    beginning, from word index start on."""
    flat = [(p, k) for k, w in enumerate(words) for p in parts(w['word'])]
    tokens = [p for t in str(phrase).split() for p in parts(t)]
    hits = []
    for j in range(len(flat) - len(tokens) + 1):
        if not tokens or flat[j][1] < start or j and flat[j - 1][1] == flat[j][1]:
            continue
        if [p for p, _ in flat[j:j + len(tokens)]] == tokens:
            hits.append((flat[j][1], flat[j + len(tokens) - 1][1] + 1))
    return hits


def timed_words(d):
    """Aligned words with start/end; the list montage and B-roll anchors index."""
    path = d / 'voice' / 'alignment.json'
    if not path.is_file():
        return None, None
    data = load(path)
    words = [w for w in data['word_segments'] if 'start' in w and 'end' in w and norm(w['word'])]
    return words, data['provenance']['duration']


def estimated_words(d):
    text = (d / 'script' / 'narration.txt').read_text(encoding='utf-8').strip()
    tokens = [t for t in text.split() if norm(t)]
    total = len(text)
    words, offset = [], 0
    for token in text.split():
        position = text.index(token, offset)
        offset = position + len(token)
        if norm(token):
            words.append({'word': token, 'start': position / CHARS_PER_SECOND, 'end': offset / CHARS_PER_SECOND})
    return words, total / CHARS_PER_SECOND


def resolve(d, items):
    """Start seconds for items with 'anchor' (phrase), 'from_word' (index) or 'at' (seconds)."""
    words, duration = timed_words(d)
    source = 'alignment'
    if words is None:
        words, duration = estimated_words(d)
        source = 'estimate'
    cursor, starts = 0, []
    for i, item in enumerate(items):
        if i == 0:
            starts.append(0.0)
            continue
        if 'anchor' in item:
            hits = phrase_hits(words, item['anchor'], cursor)
            if not hits:
                raise Fail(f'Фраза-якорь не найдена после предыдущего якоря: «{item["anchor"]}» (элемент {i})')
            found, cursor = hits[0]
            starts.append(float(words[found]['start']))
        elif 'from_word' in item:
            index = int(item['from_word'])
            if not 0 <= index < len(words):
                raise Fail('from_word вне списка слов: ' + str(index))
            cursor = index + 1
            starts.append(float(words[index]['start']))
        elif 'at' in item:
            starts.append(float(item['at']))
        else:
            raise Fail(f'Элемент {i} без anchor/from_word/at')
    for a, b in zip(starts, starts[1:]):
        if b <= a:
            raise Fail('Якоря идут не по порядку или совпадают')
    return starts, duration, source


# ---------- commands: order and source ----------

def presenter(profile, look_id=None, voice_id=None, check_look=True):
    """Avatar and voice of a new order (owner 2026-10-02, moved from Factory): the profile's «бурят 2» and
    accepted voice unless the order names others. Another look is checked in HeyGen (read only) for heygen.ENGINE;
    another voice is checked by the Windows worker before any paid request (contract v3)."""
    import heygen
    avatar, voice = dict(profile['avatar'], engine=heygen.ENGINE), dict(profile['voice'], **VOICE_MODEL)
    if look_id and look_id != avatar['look_id']:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', look_id):
            raise Fail('Некорректный ID образа HeyGen')
        if not check_look:   # 2026-11-15: «Студия» без ведущей, HeyGen не нужен (его ответ потерял supported_api_engines)
            avatar.update(look_id=look_id)
        else:
            try:
                found = heygen.look(look_id)
            except heygen.HeyGenError as error:
                raise Fail('Образ HeyGen не проверен: ' + str(error))
            if not found['available']:
                raise Fail(f'Образ «{found["name"]}» не готов или не поддерживает ' + heygen.ENGINE)
            avatar.update(look_id=look_id, name=found['name'])
    card = PRESENTERS.get(avatar['look_id']) or {}  # owner 2026-10-13: the look brings its voice and gender
    avatar['gender'] = card.get('gender', 'm')
    voice_id = voice_id or card.get('voice_id')
    if voice_id and voice_id != voice['voice_id']:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', voice_id):
            raise Fail('Некорректный ID голоса ElevenLabs')
        known = {v.get('id'): v.get('name') for v in (load(VOICE_CATALOG, {}) or {}).get('items', []) if isinstance(v, dict)}
        voice.update(voice_id=voice_id, name=str(known.get(voice_id) or voice_id)[:200])
    return avatar, voice


# Owner 2026-10-18: «В работу» of the donor feed bot works for Instagram reels too. Apify's link to a reel's video
# expires, so feed_bot.py stages the video the screening downloaded in IG_DONORS/<code>/ (reel.mp4 + meta.json; root,
# read-only for the agents) before `own-broll start`; the order's video_id is ig_<code>.
IG_URL = re.compile(r'https://(?:www\.)?instagram\.com/(?:reels?|p|tv)/([A-Za-z0-9_-]{5,64})/?(?:\?[^#]*)?')
IG_DONORS = ROOT / 'ig-donors'
IG_NOT_STAGED = 'Видео рилса не подготовлено: ролик из Instagram запускается кнопкой «В работу» в боте доноров'


def donor_url(value):
    """(canonical url, video_id) of a donor link: YouTube as before, an Instagram reel → ig_<code>."""
    m = IG_URL.fullmatch((value or '').strip())
    if m:
        return f'https://www.instagram.com/reel/{m.group(1)}/', 'ig_' + m.group(1)
    from factory.contracts import youtube_url
    return youtube_url(value)


def cmd_init(a):
    sys.path.insert(0, str(APP))
    if not SLUG.fullmatch(a.slug):
        raise Fail('Некорректный slug')
    url, video_id = donor_url(a.url)
    if video_id.startswith('ig_') and not (IG_DONORS / video_id[3:] / 'reel.mp4').is_file():
        raise Fail(IG_NOT_STAGED)
    d = JOBS / a.slug
    if d.exists():
        raise Fail('Заказ уже существует: ' + a.slug)
    profile = json.loads(PROFILE.read_text())
    avatar, voice = presenter(profile, a.look_id, a.voice_id,  # checked before the order folder exists
                              check_look=(getattr(a, 'engine', None) or 'gpt') != 'studio-claude')
    for sub in ['source', 'script', 'broll', 'voice', 'avatar', 'final', 'qa', 'reviews', 'review', 'paid',
                'logs', 'runs', 'agent', 'delivery']:
        (d / sub).mkdir(parents=True, exist_ok=True)
    notes = Path(a.notes_file).read_text(encoding='utf-8') if a.notes_file else ''
    # Owner 2026-10-07: a separate scriptwriter agent writes the text first; orders made before run as they began.
    job = {'mode': 'own-broll-v1', 'slug': a.slug, 'url': url, 'video_id': video_id, 'notes': notes[:3000],
           'own_cta': (a.cta or (DEFAULT_CTA_F if avatar.get('gender') == 'f' else DEFAULT_CTA))[:500], 'created_at': now(), 'script_agent': True, 'broll_review': True, 'review_workflow': 2,
           'session_id': a.session_id or str(uuid.uuid4()), **producer_config(),
           'profile': {'voice': voice, 'avatar': avatar,
                       'music': {'voice_offset_db': MUSIC_VOICE_OFFSET_DB.get(voice.get('model_id'), 0.0)},
                       'hyperframes_version': profile['production']['hyperframes_version']}}
    # Owner 2026-10-11: the account is informational; launcher already resolved the presenter card.
    if getattr(a, 'account', None) is not None:
        job['account'] = a.account
    # Owner 2026-10-19: the panel's engine choice — GPT, or Claude stronger / lighter (tools/claude_run.py PROFILES)
    job['engine_profile'] = getattr(a, 'engine', None) or 'gpt'
    if job['engine_profile'] == 'skill-claude':   # owner 2026-11-01: режим GPT + Claude, tools/skill_broll.py
        job.update(broll_skill=True, scene_style='act')
    if job['engine_profile'] == 'studio-claude':   # owner 2026-11-14: графика студии, tools/studio_graphics.py
        job.update(studio_graphics=True)
    elif job.get('account'):
        import kinetic_graphics   # owner 2026-12-08 («да переводи их двоих»): Антоны на kinetic v6.0
        if kinetic_graphics.for_account(job['account']):
            job.update(kinetic_graphics=True, presenter=False, cover=False, first_sources=False, sergey_path=True)
    if job['engine_profile'] in {'claude-light', 'claude-strong'}:
        job['claude_window'] = {'policy': 'single-window-v1', 'owner_slug': a.slug}
    try:  # owner 2026-10-09: the light mode on the scene library is the standard (engine.json → pipeline)
        lite = json.loads((CODE / 'engine.json').read_text(encoding='utf-8')).get('pipeline') == 'lite'
    except (OSError, ValueError):
        lite = False
    if lite:
        job.pop('review_workflow', None)
        job.update(pipeline='lite', director=True, director_since=now())
    dump(d / 'job.json', job)
    event(d, 'init', url=url)
    return {'slug': a.slug, 'dir': str(d), 'video_id': video_id, 'session_id': job['session_id']}


def reel_audio(d, dest, url):
    """25.11: Apify иногда отдаёт рилс без звука (только видеодорожка) — сценарист тогда пишет вслепую, по надписям, а
    script-review встаёт без transcript.txt. Звук рилса докачивается со страницы (yt-dlp, только аудио) и вкладывается в
    donor.mp4, кадры не трогаются. Не вышло — заказ стоит с понятной причиной, а не пишет текст без речи донора."""
    if video_info(dest)['audio']:
        return
    work = d / 'source' / 'reel-audio'
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    p = subprocess.run(['/srv/video-factory/projects/stage5/venv/bin/yt-dlp', '--ignore-config', '--no-playlist',
                        '--socket-timeout', '20', '-f', 'ba[vcodec=none]', '-o', str(work / 'a.%(ext)s'), url],
                       capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    audio = sorted(work.glob('a.*'))
    if p.returncode != 0 or not audio:
        shutil.rmtree(work, ignore_errors=True)
        raise Fail('У донора-рилса скачалось видео без звука, а звук со страницы рилса не скачался — текст без речи донора '
                   'не пишем. «Продолжить» попробует снова. yt-dlp: ' + (p.stderr or p.stdout).strip()[-300:])
    part = dest.with_name('donor.audio.mp4')
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(dest), '-i', str(audio[0]), '-map', '0:v:0', '-map', '1:a:0',
             '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-t', f"{video_info(dest)['duration']:.3f}",
             '-movflags', '+faststart', '-y', str(part)], d, 300, d / 'logs' / 'acquire-reel-audio.log', what='Звук рилса')
    if not video_info(part)['audio']:
        raise Fail('Звук рилса не вложился в donor.mp4')
    os.replace(part, dest)
    shutil.rmtree(work, ignore_errors=True)
    event(d, 'donor-audio', fixed=True)


def acquire_reel(d, code, dest, url):
    """The staged reel → source/donor.mp4 at 1080×1920 (Apify gives 720×1280): every donor so far was 1080×1920, and the
    scout's clip pixels, the full-screen insert test (lite.full_frame) and the study sheets count on that."""
    staged = IG_DONORS / code
    if not (staged / 'reel.mp4').is_file():
        raise Fail(IG_NOT_STAGED)
    card = load(staged / 'meta.json', {}) or {}
    info = video_info(staged / 'reel.mp4')
    if not 0 < info['duration'] <= 900:
        raise Fail('Нужен завершённый ролик не длиннее 15 минут')
    if (info['width'], info['height']) == (1080, 1920):
        shutil.copyfile(staged / 'reel.mp4', dest)
    else:
        part = dest.with_name('donor.part.mp4')
        checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(staged / 'reel.mp4'), '-vf',
                 'scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,'
                 'pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1', '-c:v', 'libx264', '-preset', 'fast', '-crf', '15',
                 '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart', '-y', str(part)],
                d, 900, d / 'logs' / 'acquire-reel.log', what='Рилс в 1080×1920')
        os.replace(part, dest)
    caption = str(card.get('caption') or '')
    first = next((line.strip() for line in caption.splitlines() if line.strip()), '')
    taken = card.get('taken_at')
    return 'instagram reel (бот доноров)', {
        'id': code, 'title': first[:160] or code, 'uploader': card.get('author'), 'duration': round(info['duration'], 3),
        'upload_date': time.strftime('%Y%m%d', time.gmtime(taken)) if taken else None, 'webpage_url': url,
        'description': caption[:5000], 'platform': 'instagram', 'source_size': f"{info['width']}x{info['height']}"}



def _download_curl_resumable(url, part, proxy_args):
    """Download one media stream via curl, resuming with -C - if a slow mirror times out mid-transfer."""
    for attempt in range(4):
        cmd = ['curl', '-4', '-L', '-sS', '-f', '--connect-timeout', '15', '--max-time', '120']
        if proxy_args:
            cmd += proxy_args
        if part.exists() and part.stat().st_size > 0:
            cmd += ['-C', '-']
        cmd += ['-o', str(part), url]
        before = part.stat().st_size if part.exists() else 0
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=140, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            after = part.stat().st_size if part.exists() else 0
            if after > before:
                continue
            return False
        after = part.stat().st_size if part.exists() else 0
        if p.returncode == 0 and after > 0:
            return True
        if p.returncode == 28 and after > before:
            continue
        return False
    return False


def _youtube_mn_fallback(d, common, url, dest, work):
    """Fallback when yt-dlp times out on an unreachable regional GGC: download via alternate mn hosts."""
    from urllib.parse import parse_qs, urlparse
    try:
        p = subprocess.run(common + ['-f', 'bv*[height<=1920]+ba/b[height<=1920]', '-g', url],
                           capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    urls = [line.strip() for line in p.stdout.splitlines() if line.strip().startswith('https://')]
    if not urls or len(urls) > 2:
        return False
    proxy_args = []
    for idx, tok in enumerate(common):
        if tok == '--proxy' and idx + 1 < len(common):
            proxy_args = ['--proxy', common[idx + 1]]
            break
    parts, used_hosts = [], []
    try:
        for idx, stream_url in enumerate(urls):
            parsed = urlparse(stream_url)
            mn = (parse_qs(parsed.query).get('mn') or [''])[0].split(',')
            candidates = [f'rr{n}---{host}.googlevideo.com' for host in mn[1:] if host for n in (1, 2)]
            if parsed.hostname and parsed.hostname not in candidates:
                candidates.append(parsed.hostname)
            part = work / f'fallback-{idx}.media'
            ok_host = None
            for host in candidates:
                part.unlink(missing_ok=True)
                alt_url = stream_url.replace(parsed.hostname, host, 1)
                if _download_curl_resumable(alt_url, part, proxy_args):
                    ok_host = host
                    break
            if not ok_host:
                return False
            parts.append(part)
            used_hosts.append(ok_host)
        merged = dest.with_name('donor.fallback.mp4')
        merged.unlink(missing_ok=True)
        ff = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y']
        for part in parts:
            ff += ['-i', str(part)]
        ff += ['-c', 'copy', '-movflags', '+faststart', str(merged)]
        subprocess.run(ff, capture_output=True, text=True, check=True, timeout=300, stdin=subprocess.DEVNULL)
        info = video_info(merged)
        if not 0 < info['duration'] <= 900:
            merged.unlink(missing_ok=True)
            return False
        os.replace(merged, dest)
        event(d, 'acquire-fallback', hosts=used_hosts)
        return True
    except (OSError, subprocess.SubprocessError, Fail):
        return False
    finally:
        for part in parts:
            part.unlink(missing_ok=True)


def cmd_acquire(a):
    d = jobdir(a.slug)
    job = load(d / 'job.json')
    dest = d / 'source' / 'donor.mp4'
    meta_path = d / 'source' / 'metadata.json'
    if dest.is_file() and meta_path.is_file():
        return {'reused': True, **load(meta_path)}
    free_space()
    vid = job['video_id']
    origin = None
    for other in sorted(JOBS.glob('*/source/metadata.json')):
        m = load(other)
        candidate = other.parent / 'donor.mp4'
        if m.get('video_id') == vid and candidate.is_file() and other.parent != d / 'source' and sha(candidate) == m.get('sha256'):
            if vid.startswith('ig_') and not video_info(candidate)['audio']:
                continue  # 25.11: беззвучная копия рилса из прошлого заказа (Apify без звука) — берём рилс заново, со звуком
            link_or_copy(candidate, dest)
            origin, info = 'own-broll job ' + other.parts[-3], m.get('source_metadata', {})
            break
    if origin is None and vid.startswith('ig_'):
        origin, info = acquire_reel(d, vid[3:], dest, job['url'])
        reel_audio(d, dest, job['url'])
    if origin is None:
        sys.path.insert(0, str(APP))
        from factory.store import Store
        registered = Store().source(vid)
        if registered and Path(registered['path']).is_file() and sha(registered['path']) == registered['sha256']:
            link_or_copy(registered['path'], dest)
            origin, info = 'factory registered source', registered.get('metadata') or {}
    if origin is None:
        import threading
        sys.path.insert(0, str(APP))
        from factory.donor_access import DownloadFailure, download_checked, runtime_args, session_args
        ytdlp = '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'
        work = d / 'source' / 'download'
        work.mkdir(exist_ok=True)
        cancel = threading.Event()
        with session_args() as session:
            common = [ytdlp, '--ignore-config', '--no-playlist', '--socket-timeout', '20', '--retries', '0',
                      '--fragment-retries', '0', '--sleep-requests', '2'] + runtime_args() + session
            raw = download_checked(common + ['--skip-download', '--dump-single-json', job['url']], work, 120, cancel)
            info = json.loads(raw)
            if info.get('id') != vid or not 0 < info.get('duration', 0) <= 900 or info.get('is_live'):
                raise Fail('Нужен завершённый ролик не длиннее 15 минут')
            try:
                download_checked(common + ['--max-filesize', '1G', '-f', 'bv*[height<=1920]+ba/b[height<=1920]',
                                           '--merge-output-format', 'mp4', '-o', str(dest), job['url']], work, 900, cancel)
            except DownloadFailure:
                err_log = (work / 'process.stderr').read_text(errors='replace') if (work / 'process.stderr').is_file() else ''
                if 'timed out' not in err_log.lower() or not _youtube_mn_fallback(d, common, job['url'], dest, work):
                    raise
        info = {k: info.get(k) for k in ['id', 'title', 'uploader', 'channel_id', 'duration', 'upload_date',
                                         'webpage_url', 'description']}
        origin = 'youtube download'
    if not dest.is_file():
        raise Fail('Исходник не получен')
    meta = {'video_id': vid, 'url': job['url'], 'origin': origin, 'sha256': sha(dest), 'bytes': dest.stat().st_size,
            'source_metadata': info}
    dump(meta_path, meta)
    event(d, 'acquire', origin=origin)
    return {'reused': False, **meta}


def cmd_inspect(a):
    d = jobdir(a.slug)
    src = d / 'source' / 'donor.mp4'
    if not src.is_file():
        raise Fail('Сначала obr acquire')
    out = d / 'source'
    info = video_info(src)
    if not 0 < info['duration'] <= 900:
        raise Fail('Длительность исходника вне 0..900 с')
    dump(out / 'probe.json', info)
    interval = max(1.0, info['duration'] / 60)
    for old in out.glob('sheet-*.jpg'):
        old.unlink()
    vf = (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})',"
          "scale=320:560:force_original_aspect_ratio=decrease,pad=320:600:(ow-iw)/2:0:color=0x101820,"
          "drawtext=text='%{pts\\:flt}s':fontcolor=white:fontsize=22:x=8:y=572,tile=4x4:nb_frames=16:padding=4:margin=4")
    checked(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-i', str(src), '-vf', vf, '-fps_mode', 'vfr',
             '-frames:v', '4', '-y', str(out / 'sheet-%02d.jpg')], out, 300, d / 'logs' / 'inspect-sheets.log')
    transcript = out / 'transcript.json'
    if info['audio'] and not transcript.is_file():
        checked([ALIGN_PY, str(FACTORY / 'transcribe.py'), str(src), str(transcript)], out, 900,
                d / 'logs' / 'inspect-asr.log', what='ASR')
    lines = []
    if transcript.is_file():
        for s in load(transcript)['segments']:
            lines.append(f"[{s['start']:.2f}–{s['end']:.2f}] {s['text'].strip()}")
        (out / 'transcript.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    study = build_study(d, info)
    event(d, 'inspect', duration=info['duration'])
    sheets = [str(p) for p in sorted(out.glob('sheet-*.jpg'))]
    transcript = str(out / 'transcript.txt') if lines else None
    if os.environ.get('OBR_ROLE') == 'script':
        # The scriptwriter needs the speech and what is on screen, not the canon of the picture (2026-10-08: in the
        # trial on 20 Nick shorts it opened ~20 key frames and the five canon boards per text because of the note below).
        return {'probe': info, 'sheets': sheets, 'transcript': transcript, 'segments': len(lines),
                'note': 'ASR машинный; имена сверять по первоисточникам. Что на экране — листы sheets (кадр в секунду, '
                        'у длинного ролика реже, с отметкой времени). Крупный кадр — только для спорного имени или цифры: '
                        'source/study/shots (список — source/study/cuts.json → key_frames) или obr frames --times.'}
    return {'probe': info, 'sheets': sheets, 'transcript': transcript, 'segments': len(lines),
            'study': study, 'canon': [str(p) for p in canon_files()],
            'note': 'ASR машинный; имена сверять по первоисточникам. Планка — канон Ника (canon: пять досок и замеры, '
                    'посмотри все до сценария) и монтаж донора — source/study (листы кадров с отметками времени и '
                    'склейки). Крупные кадры каждого плана донора — study.key_frames (source/study/shots): посмотри '
                    'все до карты донора, надписи и приёмы донора читаются только на них.'}


# Donor study (owner 2026-10-04: our B-roll and montage must not be weaker than the donor's): dense contact
# sheets with timestamps and the hard cuts, the benchmark for the producer and both visual critics.
STUDY_STEP_SHORT = 0.5      # seconds between frames for donors up to 90 s
STUDY_MAX_FRAMES = 180      # longer donors: evenly spread frames, at most 6 sheets of 30
CUT_SCORE = 0.12            # one measure for the donor, our final and the Nick canon (assets/nick-canon/canon.json)


def measure_cuts(video, duration):
    """Hard cuts (scene score > CUT_SCORE) and the shots between them."""
    p = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-v', 'info', '-i', str(video), '-vf',
                        f"select='gt(scene,{CUT_SCORE})',showinfo", '-an', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=900)
    cuts = []
    for t in sorted(float(x) for x in re.findall(r'pts_time:([0-9.]+)', p.stderr)):
        if not cuts or t - cuts[-1] >= 0.2:  # a flash or a whip gives several cut frames in a row: one cut
            cuts.append(round(t, 3))
    bounds = [0.0] + cuts + [round(duration, 3)]
    return cuts, [{'start': a, 'end': b, 'seconds': round(b - a, 2)} for a, b in zip(bounds, bounds[1:]) if b - a > 0.05]


def build_study(d, info=None):
    src = d / 'source' / 'donor.mp4'
    info = info or video_info(src)
    out = d / 'source' / 'study'
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    step = STUDY_STEP_SHORT if info['duration'] <= 90 else info['duration'] / STUDY_MAX_FRAMES
    vf = (f"fps=1/{step:.4f},scale=216:384:force_original_aspect_ratio=decrease,pad=216:384:(ow-iw)/2:(oh-ih)/2:color=0x101820,"
          "drawtext=text='%{pts\\:flt}':x=6:y=6:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=6x5:padding=3")
    checked(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-i', str(src), '-vf', vf, '-q:v', '3',
             '-y', str(out / 'sheet-%02d.jpg')], out, 600, d / 'logs' / 'study-sheets.log', what='Листы монтажа донора')
    cuts, shots = measure_cuts(src, info['duration'])
    keys = []
    (out / 'shots').mkdir()
    for n, t in key_times(shots):
        target = out / 'shots' / f'shot-{n:02d}-at-{t:.2f}.jpg'
        still(src, t, target, f'донор {t:.2f} с · план {n}/{len(shots)}', d / 'logs' / 'study-shots.log')
        keys.append({'shot': n, 't': t, 'file': 'shots/' + target.name})
    record = {'duration': round(info['duration'], 3), 'frame_step_s': round(step, 3), 'cuts': cuts, 'shots': shots,
              'avg_shot_s': round(info['duration'] / max(1, len(shots)), 2),
              'sheets': [p.name for p in sorted(out.glob('sheet-*.jpg'))], 'key_frames': keys,
              'note': f'Склейки — по резкой смене кадра (scene > {CUT_SCORE}), той же меркой obr qa меряет наш финал, '
                      'а canon.json — ролики Ника. Смены внутри одного интерфейса (печать, появление строк, смена '
                      'вкладки) сюда не попадают — смотри листы. shots/ — крупный кадр каждого плана (у длинного — '
                      'два): на листах кадры по 216 px, надписи и метки донора читаются только здесь.'}
    dump(out / 'cuts.json', record)
    return {k: record[k] for k in ('frame_step_s', 'avg_shot_s', 'sheets')} | {
        'cuts': len(cuts), 'dir': str(out), 'key_frames': [str(out / k['file']) for k in keys]}


# ---------- the donor large, and the donor next to ours (owner 2026-10-05) ----------
# Order q3DoYC8oUwk: the producer saw the donor only as 216-px thumbnails of the study sheets, never one frame in
# full size, and judged its storyboard alone. So the donor's red labels on fields, the crab team and the real blog
# post with the highlighted number went unnoticed. Now every donor shot has a large key frame, and `obr compare`
# puts the donor's frame and ours at the same place of the story side by side — for the producer's self-check
# and for both visual critics.

STILL_W, STILL_H, LABEL_H = 720, 1280, 56
KEY_MAX = 40
FONT = next((f for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
             if Path(f).is_file()), None)


def drawtext_label(text, color='yellow'):
    safe = str(text).replace('\\', '\\\\').replace("'", '’').replace(':', '\\:').replace('%', '\\%')
    font = f'fontfile={FONT}:' if FONT else ''
    return f"drawtext={font}text='{safe}':x=14:y=12:fontsize=30:fontcolor={color}"


def panel(label, color='yellow', pad_right=0):
    """A frame scaled into STILL_W x STILL_H under a label strip (the label covers nothing of the frame)."""
    return (f'scale={STILL_W}:{STILL_H}:force_original_aspect_ratio=decrease,'
            f'pad={STILL_W + pad_right}:{STILL_H + LABEL_H}:({STILL_W}-iw)/2:{LABEL_H}+({STILL_H}-ih)/2:color=0x101820,'
            + drawtext_label(label, color))


def still(src, t, target, label, log):
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{t:.3f}', '-i', str(src), '-frames:v', '1', '-vf', panel(label),
             '-q:v', '3', '-y', str(target)], target.parent, 120, log, what='Кадр донора')


def key_times(shots):
    """(shot number, second) — one frame late in each shot (labels and results have appeared by then), two in a long
    one; evenly thinned to KEY_MAX for long donors."""
    picks = []
    for n, s in enumerate(shots, 1):
        a, b = s['start'], s['end']
        dur = b - a
        lo, hi = a + min(0.05, dur / 2), b - min(0.1, dur / 2)
        for f in ((0.7,) if dur <= 3.0 else (0.3, 0.85)):
            picks.append((n, round(min(max(a + f * dur, lo), hi), 2)))
    if len(picks) > KEY_MAX:
        picks = [picks[int(k * len(picks) / KEY_MAX)] for k in range(KEY_MAX)]
    return picks


def story_map(d):
    """Our second → the donor's second at the same place of the story, through the beats of script.json (each beat
    names its donor range in source_refs) and their first words in our speech."""
    beats = load(d / 'script' / 'script.json').get('beats') or [{}]
    words, duration = timed_words(d)
    if words is None:
        words, duration = estimated_words(d)
    donor = load(d / 'source' / 'study' / 'cuts.json', {}) or {}
    donor_total = donor.get('duration') or video_info(d / 'source' / 'donor.mp4')['duration']
    try:
        starts = resolve(d, [{'anchor': ' '.join([w for w in str(b.get('spoken_text', '')).split() if norm(w)][:4])}
                             for b in beats])[0]
    except Fail:
        # the beats are the narration in order: share of the text is close enough to share of the time
        lengths = [len(str(b.get('spoken_text', ''))) for b in beats]
        total = sum(lengths) or 1
        starts = [duration * sum(lengths[:i]) / total for i in range(len(beats))]
    shots = donor.get('shots') or []

    def at(t):
        i = max([k for k, s in enumerate(starts) if s <= t + 1e-6] or [0])
        end = starts[i + 1] if i + 1 < len(starts) else duration
        frac = min(max((t - starts[i]) / max(end - starts[i], 1e-3), 0.0), 1.0)
        spans = [(float(r['start']), float(r['end'])) for r in (beats[i].get('source_refs') or [])
                 if isinstance(r, dict) and float(r.get('end', 0)) > float(r.get('start', 0))]
        if spans:
            pos = frac * sum(b - a for a, b in spans)
            for a, b in spans:
                if pos <= b - a:
                    dt = a + pos
                    break
                pos -= b - a
            else:
                dt = spans[-1][1]
        else:
            dt = t / max(duration, 1e-3) * donor_total
        dt = min(max(dt, 0.0), donor_total - 0.05)
        shot = next((n for n, s in enumerate(shots, 1) if s['start'] <= dt < s['end']), None)
        if shot:  # a frame right on a cut shows the next or a flash: step inside the shot
            s = shots[shot - 1]
            dt = min(max(dt, s['start'] + min(0.12, (s['end'] - s['start']) / 2)), s['end'] - min(0.12, (s['end'] - s['start']) / 2))
        return {'beat': beats[i].get('id'), 'spoken': str(beats[i].get('spoken_text', ''))[:160],
                'donor_t': round(dt, 2), 'donor_shot': shot}
    return at


def our_mode(d):
    try:
        segments = load(d / 'montage.json').get('segments') or []
        starts = resolve(d, segments)[0]
    except Exception:  # no plan yet or anchors that do not resolve: the pair is still useful without the mode
        return lambda t: '?'
    return lambda t: segments[max([k for k, s in enumerate(starts) if s <= t + 1e-6] or [0])].get('mode', '?')


STORYBOARD_FRAME = re.compile(r'frame-(\d+)-at-([0-9.]+)s\.png')


def storyboard_frames(d):
    out = []
    for p in sorted((d / 'review' / 'storyboard').glob('frame-*.png')):
        m = STORYBOARD_FRAME.fullmatch(p.name)
        if m:
            out.append((float(m.group(2)), p))
    return out


def compare_binding(d, media, source_sha, limit=None):
    inputs = ['script/script.json', 'script/narration.txt', 'montage.json', 'voice/alignment.json',
              'broll/timing-resolved.json', 'source/study/cuts.json', 'source/donor.mp4']
    return digest({'version': 1, 'media': media, 'source': source_sha, 'limit': limit,
                   'inputs': {p: sha(d / p) if (d / p).is_file() else None for p in inputs}})


def cached_outputs(d, record):
    outputs = record.get('output_sha256') or {}
    return bool(outputs) and all(inside(d, p).is_file() and sha(inside(d, p)) == h for p, h in outputs.items())


def make_pairs(d, media='storyboard', limit=None):
    """review/compare/<media>/pair-NN.jpg: the donor (left) and ours (right) at the same place of the story."""
    timing = load(d / 'broll' / 'timing-resolved.json', None)
    if not timing:
        raise Fail('Нет broll/timing-resolved.json: сначала obr retime')
    scenes = timing['scenes']
    if media == 'storyboard':
        ours = storyboard_frames(d)
        if not ours:
            raise Fail('В review/storyboard нет кадров frame-NN-at-T.png: сначала раскадровка (obr hf … snapshot)')
        source_sha = digest({p.name: sha(p) for _, p in ours})
    else:
        src = media_path(d, media)
        source_sha = sha(src)
        ours = [(round(v['start'] + min(1.2, 0.6 * v['duration']), 2), src) for v in scenes.values()]
    if limit and len(ours) > limit:
        ours = [ours[int(k * len(ours) / limit)] for k in range(limit)]
    # A limited critic set must not overwrite the full set used by the producer's self-check.
    out = d / 'review' / 'compare' / (media if limit is None else f'{media}-{limit}')
    binding = compare_binding(d, media, source_sha, limit)
    previous = load(out / 'index.json', {})
    if previous.get('cache_binding') == binding and (out / 'index.md').is_file() and cached_outputs(d, previous):
        return previous['pairs'], out
    out.mkdir(parents=True, exist_ok=True)
    at, mode_at, donor = story_map(d), our_mode(d), d / 'source' / 'donor.mp4'
    log = d / 'logs' / f'compare-{media}.log'
    pairs = []
    for n, (t, path) in enumerate(ours):
        sid = next((k for k, v in scenes.items() if v['start'] <= t < v['end']), list(scenes)[-1])
        where = at(t)
        mode = mode_at(t)
        target = out / f'pair-{n:02d}.jpg'
        ours_in = ['-i', str(path)] if path.suffix.lower() == '.png' else ['-ss', f'{t:.3f}', '-i', str(path)]
        left = panel('ДОНОР {:.1f} с'.format(where['donor_t']), 'yellow', pad_right=24)
        right = panel(f'НАШ {sid} · {mode} · {t:.1f} с', 'white')
        graph = f'[0:v]{left}[a];[1:v]{right}[b];[a][b]hstack=inputs=2'
        checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{where["donor_t"]:.3f}', '-i', str(donor), *ours_in,
                 '-filter_complex', graph, '-frames:v', '1', '-q:v', '3', '-y', str(target)], out, 120, log, what='Пара кадров')
        pairs.append({'pair': f'pair-{n:02d}', 'file': str(target.relative_to(d)), 'ours_t': t, 'scene': sid, 'mode': mode,
                      'frame': str(path.relative_to(d)), **where})
    lines = [f'# Донор ↔ наш ({media})', '',
             'Слева кадр донора, справа наш — на том же месте рассказа (по beats и их source_refs, точность ± план).',
             'Мерка — раздел «Показывай, а не объясняй» и «Реальное важнее нарисованного»: наш кадр понятен за секунду '
             'так же, как донорский? Настоящее не заменено рисунком? Не беднее и не неподвижнее?', '',
             '| пара | наша сцена | режим | наш, с | донор, с (план) | реплика |', '|---|---|---|---|---|---|']
    lines += [f'| {p["pair"]} | {p["scene"]} | {p["mode"]} | {p["ours_t"]} | {p["donor_t"]} ({p["donor_shot"]}) | '
              f'{p["spoken"][:90].replace("|", "/")} |' for p in pairs]
    (out / 'index.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    dump(out / 'index.json', {'media': media, 'source_sha256': source_sha, 'created_at': now(), 'pairs': pairs,
                              'cache_binding': binding,
                              'output_sha256': {p['file']: sha(d / p['file']) for p in pairs}})
    event(d, 'compare', media=media, pairs=len(pairs))
    return pairs, out


def page_checks(d, pairs=None):
    """What a look at the shots finds by itself (tools/crop_check.py): `cuts` — a card edge of the page camera cuts
    text or a button (prevoice-review does not start with them), `badge` — the GitHub badge covers text, `empty` — a V
    frame of the storyboard laid out like S (the last two are for the producer and the critic to weigh)."""
    out = {'cuts': [], 'badge': [], 'empty': [], 'errors': []}
    log = d / 'logs' / 'page-checks.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    from review_support import cta_scenes
    template_scenes = cta_scenes((d / 'broll' / 'index.html').read_text(encoding='utf-8')) if (d / 'broll' / 'index.html').is_file() else set()
    calls = [[str(d / 'broll')]] if (d / 'broll' / 'index.html').is_file() else []
    if pairs:
        frames = [[str(d / 'review' / 'storyboard' / Path(p['frame']).name), f'{p["pair"]} ({p["scene"]}, {p["ours_t"]} с)']
                  for p in pairs if p.get('mode') == 'V' and p.get('frame') and p.get('scene') not in template_scenes]
        if frames:
            calls.append(['--frames', json.dumps(frames, ensure_ascii=False)])
    for args in calls:
        p = None
        try:
            p = subprocess.run([SYSTEM_PY, str(CROP_CHECK), *args], capture_output=True, text=True, timeout=300)
            if p.returncode:
                raise ValueError(f'checker exit {p.returncode}')
            found = json.loads(p.stdout)['problems']
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError) as e:
            with log.open('a', encoding='utf-8') as f:
                f.write(f'{now()} {args[0][:60]} {e!r} {(p.stderr if p else "")[-2000:]}\n')
            out['errors'].append({'where': args[0][:60], 'problem': f'Автопроверка не завершилась: {e}',
                                  'fix': f'проверь {log}; отсутствие результата не означает PASS'})
            continue
        for problem in found:
            out.setdefault({'cut': 'cuts'}.get(problem['kind'], problem['kind']), []).append(problem)
    dump(d / 'review' / 'page-checks.json', {'checked_at': now(), 'checks': out,
         'cta_fullness_exempt': sorted(template_scenes),
         'scope': 'CTA освобождён только от эвристики пустоты; текст, видимость и шаблон проверяет критик.'})
    return out


def check_lines(problems):
    return [f'{i}) {p["where"]}: {p["problem"]} — {p["fix"]}' for i, p in enumerate(problems, 1)]


def cmd_compare(a):
    d = jobdir(a.slug)
    pairs, out = make_pairs(d, a.media)
    result = {'dir': str(out), 'index': str(out / 'index.md'), 'pairs': [p['file'] for p in pairs]}
    if a.media == 'storyboard':
        checks = page_checks(d, pairs)
        lines = []
        for key, title in (('cuts', 'Края камеры режут страницу — prevoice-review не запустится, пока они есть'),
                           ('badge', 'Значок GitHub закрывает текст'), ('empty', 'Проверь назначение пустой зоны V-кадра'),
                           ('errors', 'Автопроверка не завершена')):
            if checks[key]:
                lines += ['', f'## {title}', ''] + check_lines(checks[key])
        # Repeated compare must not append the same diagnostics forever or invalidate a fresh self-check.
        index = out / 'index.md'
        base = index.read_text(encoding='utf-8').split('\n# Автопроверка кадров (obr)')[0]
        updated = base + ('\n# Автопроверка кадров (obr)\n' + '\n'.join(lines) + '\n' if lines else '')
        if updated != index.read_text(encoding='utf-8'):
            index.write_text(updated, encoding='utf-8')
        result['page_checks'] = {k: check_lines(v) for k, v in checks.items() if v}
        result['page_checks_file'] = str(d / 'review' / 'page-checks.json')
        result['next'] = ('Посмотри каждую пару (read_file) и запиши review/self-check.md — строка на пару: '
                          '`pair-NN | не слабее` или `pair-NN | слабее → что переделал`. Слабые сцены переделай, '
                          'переснимай раскадровку и снова obr compare. Без свежего self-check.md prevoice-review не запустится.' +
                          (' Сначала исправь ВСЕ места из page_checks.cuts одним заходом: с ними prevoice-review не запустится.'
                           if checks['cuts'] else ''))
    import review_flow
    if a.media == 'broll':
        result['next'] = 'Пары без титров готовы. Для самопроверки и критика: obr preview → observations-broll.json → obr self-check --media broll.'
        return result
    work = review_flow.plan(sys.modules[__name__], d, a.media, review_flow.pair_entries(pairs))
    result.update(work_plan=str(d / 'review' / f'work-{a.media}.json'), pending=work['pending'], retained=work['retained'])
    result['next'] = (f'Прочитай work-{a.media}.json и обзорные листы. Подробно проверь pending и соседние сцены; '
                      f'запиши review/observations-{a.media}.json по observations-{a.media}-template.json, '
                      f'затем obr self-check {a.slug} --media {a.media}. Не повторяй просмотр принятого неизменённого материала.')
    return result


def self_check_entries(d, media):
    if media == 'broll':
        import review_preview
        preview = review_preview.current(sys.modules[__name__], d)
        if not preview:
            raise Fail('Сначала obr preview: нужен ранний просмотр текущего B-roll с настоящими титрами и голосом')
        return preview['entries']
    import review_flow
    pairs, _ = make_pairs(d, media)
    return review_flow.pair_entries(pairs)


def cmd_self_check(a):
    import review_flow
    d = jobdir(a.slug)
    return review_flow.submit(sys.modules[__name__], d, a.media, self_check_entries(d, a.media))


def cmd_preview(a):
    import review_flow
    import review_preview
    d = jobdir(a.slug)
    import scene_plan
    scene_plan.require(sys.modules[__name__], d, assets=True, timing=True, complete=True)
    preview = review_preview.current(sys.modules[__name__], d)
    if not preview:
        checked([MEDIA_PY, __file__, '_preview', a.slug], d, 900, d / 'logs' / 'preview.log', media_env(), 'Ранний просмотр')
        preview = review_preview.current(sys.modules[__name__], d)
        if not preview:
            raise Fail('Ранний просмотр не сохранил актуальный результат')
        reused = False
    else:
        reused = True
    work = review_flow.plan(sys.modules[__name__], d, 'broll', preview['entries'])
    return {k: preview[k] for k in ('binding', 'composition', 'index', 'sheets', 'captions', 'frames')} | {
        'reused': reused, 'pending': work['pending'], 'retained': work['retained'],
        'work_plan': str(d / 'review' / 'work-broll.json'),
        'next': 'Смотри листы с настоящими титрами; pending подробно, затем observations-broll.json → obr self-check --media broll → obr review --role broll.'}


def cmd_study(a):
    d = jobdir(a.slug)
    if not (d / 'source' / 'donor.mp4').is_file():
        raise Fail('Сначала obr acquire')
    return build_study(d)


def media_path(d, kind):
    paths = {'source': d / 'source' / 'donor.mp4', 'broll': d / 'broll' / 'renders' / 'broll.mp4',
             'final': d / 'final' / 'candidate.mp4', 'avatar': d / 'final' / 'composition' / 'assets' / 'avatar-iii.mp4'}
    if kind not in paths or not paths[kind].is_file():
        raise Fail('Нет медиа: ' + kind)
    return paths[kind]


def cmd_frames(a):
    d = jobdir(a.slug)
    src = media_path(d, a.media)
    out = d / 'review' / 'frames' / a.media
    out.mkdir(parents=True, exist_ok=True)
    times = [float(t) for t in a.times.split(',') if t.strip()]
    if not 1 <= len(times) <= 40:
        raise Fail('Нужно от 1 до 40 моментов')
    files = []
    for t in times:
        target = out / f'{a.media}-{t:08.3f}.png'
        crop = []
        if a.crop:
            x, y, w, h = [int(v) for v in a.crop.split(',')]
            crop = [f'crop={w}:{h}:{x}:{y}']
        vf = ','.join(crop + ["scale='min(1080,iw)':-2"])
        checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{t:.3f}', '-i', str(src), '-frames:v', '1', '-vf', vf,
                 '-y', str(target)], out, 120, d / 'logs' / 'frames.log')
        files.append(str(target))
    return {'frames': files}


def cmd_still(a):
    """A still of the donor cut to a rectangle → broll/assets/chat/<name>.jpg (owner 2026-10-17: the photo attached to a
    chat request and a picture result stand in our chat window as pictures)."""
    d = jobdir(a.slug)
    if not NAME.fullmatch(a.name):
        raise Fail('Имя кадра: a-z0-9_-')
    src = media_path(d, a.media)
    target = d / 'broll' / 'assets' / 'chat' / (a.name + '.jpg')
    target.parent.mkdir(parents=True, exist_ok=True)
    vf = []
    if a.crop:
        try:
            x, y, w, h = [int(v) for v in a.crop.split(',')]
        except ValueError:
            raise Fail('--crop X,Y,W,H — четыре целых числа (пиксели кадра)')
        vf.append(f'crop={w}:{h}:{x}:{y}')
    vf.append("scale='min(1080,iw)':-2")
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{a.at:.3f}', '-i', str(src), '-frames:v', '1', '-vf', ','.join(vf),
             '-q:v', '2', '-y', str(target)], d, 120, d / 'logs' / 'still.log')
    size = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height',
                           '-of', 'csv=p=0', str(target)], capture_output=True, text=True, timeout=30).stdout.strip()
    return {'still': 'assets/chat/' + a.name + '.jpg', 'size': size}


CLIP_EDGE_S = 0.2      # a hard cut this close to a clip's edge: the frames beyond it are a flash of the neighbouring
                       # shot (the donor's own fast cuts are ≥ 0.23 s apart — xVOYn6RX5Gg 2.7 → 2.933)
CLIP_EDGE_MARGIN = 1   # frames kept away from that cut
CLIP_CUT_DIFF = 18.0   # mean luma change between neighbouring frames (0–255) that is a cut, not motion


def clip_edges(src, start, end, crop):
    """Owner 2026-10-14 on xVOYn6RX5Gg-fix1 («как происходила обрезка, что попал сам донор»): the clip of the full-screen
    gameplay began at 2.234 s while the donor switched from «window + his face» to the game at 2.30 s — its first frame
    was his face; the cost table began at 4.0 with three frames of the game sky. A hard cut within CLIP_EDGE_S of an edge
    moves that edge inside the shot by CLIP_EDGE_MARGIN frames (on the picture the clip will show: after --crop)."""
    w, h = 48, 64
    vf = (f'crop={crop.split(",")[2]}:{crop.split(",")[3]}:{crop.split(",")[0]}:{crop.split(",")[1]},' if crop else '') + \
        f'scale={w}:{h},format=gray'
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{end - start:.3f}', '-i', str(src),
                        '-vf', vf, '-r', '30', '-f', 'rawvideo', '-'], capture_output=True, timeout=300)
    n = w * h
    frames = [p.stdout[k:k + n] for k in range(0, len(p.stdout) - n + 1, n)]
    if len(frames) < 8:
        return start, end
    diff = [sum(abs(x - y) for x, y in zip(frames[k], frames[k - 1])) / n for k in range(1, len(frames))]
    edge = max(1, round(CLIP_EDGE_S * 30))
    first = last = None
    # diff[k] — between frame k and k+1. The cut is the strongest change near the edge: the donor's own whip/blur
    # transitions between game shots around it are not cut away (owner 2026-10-15: «в моменте она ловит стоп» — taking
    # the farthest change took 0.2–0.45 s off each short game shot: 0.87 → 0.43 s)
    head = [k for k in range(min(edge, len(diff))) if diff[k] >= CLIP_CUT_DIFF]
    tail = [k for k in range(max(0, len(diff) - edge), len(diff)) if diff[k] >= CLIP_CUT_DIFF]
    if head:
        first = max(head, key=lambda k: diff[k]) + 1
    if tail:
        last = max(tail, key=lambda k: diff[k])
    a = start + ((first + CLIP_EDGE_MARGIN) / 30 if first is not None else 0)
    b = start + ((last + 1 - CLIP_EDGE_MARGIN) / 30 if last is not None else end - start)
    if b - a < 0.3:   # nothing sensible is left — keep the asked interval
        return start, end
    return round(a, 3), round(b, 3)


def cmd_clip(a):
    d = jobdir(a.slug)
    if not NAME.fullmatch(a.name):
        raise Fail('Имя клипа: a-z0-9_-')
    src = media_path(d, 'source')
    if a.end <= a.start or a.end - a.start > 60:
        raise Fail('Интервал клипа 0..60 с')
    target = d / 'broll' / 'assets' / 'clips' / (a.name + '.mp4')
    target.parent.mkdir(parents=True, exist_ok=True)
    asked = (a.start, a.end)
    a.start, a.end = clip_edges(src, a.start, a.end, a.crop)
    filters = []
    # Owner 2026-10-14 on xVOYn6RX5Gg: the scout dropped the titan smashing the wall («субтитры перекрывают тело
    # титана») and the director had it drawn by hand — «её можно было взять». The donor's subtitle band is blurred in
    # place (source pixels, before --crop) and the footage stays whole.
    if a.blur:
        size = video_info(src)
        for k, band in enumerate(a.blur):
            try:
                x, y, w, h = [int(v) for v in band.split(',')]
            except ValueError:
                raise Fail('--blur X,Y,W,H — четыре целых числа (пиксели кадра донора)')
            if w < 8 or h < 8 or x < 0 or y < 0 or x + w > size['width'] or y + h > size['height']:
                raise Fail(f'--blur {band}: прямоугольник вне кадра донора {size["width"]}×{size["height"]}')
            r = max(2, min(28, h // 2 - 1, w // 2 - 1))
            rc = max(1, min(r, h // 4 - 1, w // 4 - 1))   # chroma planes are half the size
            filters.append(f'split[m{k}][b{k}];[b{k}]crop={w}:{h}:{x}:{y},boxblur=luma_radius={r}:luma_power=3:'
                           f'chroma_radius={rc}:chroma_power=3[c{k}];[m{k}][c{k}]overlay={x}:{y}')
    if a.crop:
        x, y, w, h = [int(v) for v in a.crop.split(',')]
        filters.append(f'crop={w}:{h}:{x}:{y}')
    filters += ['scale=trunc(iw/2)*2:trunc(ih/2)*2', 'fps=30', 'format=yuv420p']
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{a.start:.3f}', '-t', f'{a.end - a.start:.3f}', '-i', str(src),
             '-vf', ','.join(filters), '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '14',
             '-movflags', '+faststart', '-y', str(target)], d, 600, d / 'logs' / f'clip-{a.name}.log')
    info = video_info(target)
    registry = load(d / 'broll' / 'clips.json', {'clips': {}})
    registry['clips'][a.name] = {'source_start': a.start, 'source_end': a.end, 'crop': a.crop,
                                 **({'blur': a.blur} if a.blur else {}),
                                 **({'asked': list(asked)} if asked != (a.start, a.end) else {}), 'sha256': sha(target),
                                 'width': info['width'], 'height': info['height'], 'frames': info['frames'],
                                 'path': 'assets/clips/' + a.name + '.mp4'}
    dump(d / 'broll' / 'clips.json', registry)
    return {'clip': registry['clips'][a.name]}

SITE_CLIP_MAX_S = 8.0
SITE_CLIP_MAX_BYTES = 300 * 1024 * 1024


def cmd_site_clip(a):
    """Owner 2026-10-20 (Prompt Motion, a gallery of Claude animations): the video showed pictograms «phone / chart»
    instead of the works themselves — the scout could cut only from the donor. A real work of the product from its
    official site (a direct public https video file that page_media found in the page code) is downloaded once into
    source/site-media and cut to broll/assets/clips/<name>.mp4, registered with origin «site» and the page it is on."""
    import ipaddress
    import socket
    import urllib.parse
    import urllib.request
    d = jobdir(a.slug)
    if not NAME.fullmatch(a.name):
        raise Fail('Имя клипа: a-z0-9_-')

    def public(url):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname:
            raise Fail('Нужна прямая https-ссылка на видеофайл (её даёт page_media): ' + url[:160])
        for *_, addr in socket.getaddrinfo(parts.hostname, parts.port or 443):
            if not ipaddress.ip_address(addr[0].split('%')[0]).is_global:
                raise Fail('Адрес не публичный: ' + parts.hostname)

    class Checked(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # every hop is checked again
            public(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    public(a.url)
    if a.page and not a.page.startswith('https://'):
        raise Fail('--page — адрес страницы работы https://…')
    cache = d / 'source' / 'site-media'
    cache.mkdir(parents=True, exist_ok=True)
    src = cache / (hashlib.sha256(a.url.encode()).hexdigest()[:20] + '.media')
    if not src.is_file():
        part = src.with_suffix('.part')
        request = urllib.request.Request(a.url, headers={'User-Agent': 'Mozilla/5.0 (video-factory own-broll site clip)'})
        try:
            with urllib.request.build_opener(Checked).open(request, timeout=60) as response, part.open('wb') as f:
                kind = (response.headers.get('Content-Type') or '').split(';')[0].strip().lower()
                if kind.startswith(('text/', 'application/json', 'application/xml')) or 'mpegurl' in kind:
                    raise Fail(f'По ссылке не видеофайл ({kind}) — нужна прямая ссылка на mp4/webm/mov/gif из page_media')
                got = 0
                while chunk := response.read(1 << 20):
                    got += len(chunk)
                    if got > SITE_CLIP_MAX_BYTES:
                        raise Fail('Файл больше 300 МБ')
                    f.write(chunk)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        part.rename(src)
    info = video_info(src)
    total = info['duration'] or 0.0
    start = max(0.0, a.start)
    end = min(a.end if a.end is not None else start + SITE_CLIP_MAX_S, start + SITE_CLIP_MAX_S, total or 1e9)
    if end - start < 0.5:
        raise Fail(f'Интервал {start:.2f}–{end:.2f} с короче 0,5 с (длина файла {total:.2f} с)')
    filters = []
    if a.crop:
        try:
            x, y, w, h = [int(v) for v in a.crop.split(',')]
        except ValueError:
            raise Fail('--crop X,Y,W,H — четыре целых числа (пиксели исходного файла)')
        if w < 64 or h < 64 or x < 0 or y < 0 or x + w > info['width'] or y + h > info['height']:
            raise Fail(f'--crop {a.crop}: вне кадра файла {info["width"]}×{info["height"]}')
        filters.append(f'crop={w}:{h}:{x}:{y}')
    filters += ["scale='min(1920,iw)':-2", 'scale=trunc(iw/2)*2:trunc(ih/2)*2', 'fps=30', 'format=yuv420p']
    target = d / 'broll' / 'assets' / 'clips' / (a.name + '.mp4')
    target.parent.mkdir(parents=True, exist_ok=True)
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{end - start:.3f}', '-i', str(src),
             '-vf', ','.join(filters), '-an', '-c:v', 'libx264', '-preset', 'medium', '-crf', '14',
             '-movflags', '+faststart', '-y', str(target)], d, 600, d / 'logs' / f'site-clip-{a.name}.log')
    out = video_info(target)
    path = 'assets/clips/' + a.name + '.mp4'
    registry = load(d / 'broll' / 'clips.json', {'clips': {}})
    # url — the page (the address in the browser frame of the scene), file — the video itself
    registry['clips'][a.name] = {'origin': 'site', 'url': a.page or a.url, 'file': a.url, 'page': a.page, 'what': a.what,
                                 'source_start': round(start, 3), 'source_end': round(start + out['duration'], 3),
                                 'crop': a.crop, 'sha256': sha(target), 'width': out['width'], 'height': out['height'],
                                 'frames': out['frames'], 'path': path}
    dump(d / 'broll' / 'clips.json', registry)
    add_provenance(d, [{'url': a.url, 'final_url': a.url, 'path': path, 'sha256': registry['clips'][a.name]['sha256'],
                        'bytes': target.stat().st_size, 'content_type': 'video/mp4', 'fetched_at': now(),
                        'purpose': 'site clip: ' + (a.what or a.page or a.url)[:200]}])
    return {'clip': registry['clips'][a.name], 'file_seconds': round(total, 2)}


@cached_asset('fetch-url')
def cmd_fetch_url(a):
    import urllib.request
    d = jobdir(a.slug)
    target = inside(d / 'broll' / 'assets', a.out)
    if not a.url.startswith('https://'):
        raise Fail('Только https')
    if target.suffix.lower() in {'.ico', '.icns'}:
        raise Fail('Формат .ico/.icns не поддерживается (Gemini API даёт 400): сохрани логотип как PNG, SVG или WebP')
    request = urllib.request.Request(a.url, headers={'User-Agent': 'Mozilla/5.0 (video-factory own-broll asset fetch)'})
    with urllib.request.urlopen(request, timeout=30) as response:
        kind = (response.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        if not (kind.startswith('image/') or kind.startswith('font/') or kind in {'application/font-woff2', 'application/octet-stream'}):
            raise Fail('Разрешены только изображения и шрифты, получено ' + kind)
        data = response.read(15 * 1024 * 1024 + 1)
        final_url = response.geturl()
    if len(data) > 15 * 1024 * 1024 or len(data) < 16:
        raise Fail('Размер файла вне 16 Б..15 МБ')
    is_ico = (kind in {'image/x-icon', 'image/vnd.microsoft.icon', 'image/icns'}
              or data[:4] in {b'\x00\x00\x01\x00', b'\x00\x00\x02\x00', b'icns'})
    if is_ico:
        if target.suffix.lower() == '.png':
            try:
                import io
                from PIL import Image
                img = Image.open(io.BytesIO(data)).convert('RGBA')
                buf = io.BytesIO()
                img.save(buf, format='PNG')
                data = buf.getvalue()
                kind = 'image/png'
            except Exception as e:
                raise Fail('Получен .ico/.icns, не удалось перевести в PNG: ' + str(e))
        else:
            raise Fail('Сервер отдал .ico/.icns (не поддерживается графикой): укажи .png для конвертации или возьми PNG/SVG/WebP')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    record = {'url': a.url, 'final_url': final_url, 'path': str(target.relative_to(d / 'broll')), 'sha256': sha(target),
              'bytes': len(data), 'content_type': kind, 'fetched_at': now(), 'purpose': a.purpose}
    add_provenance(d, [record])
    return {'asset': record}


def cmd_assets(a):
    """One finite batch of independent captures, with retained partial successes."""
    import fcntl
    from asset_batch import run_batch, BatchValidationError
    d = jobdir(a.slug)
    tasks = load(inside(d, a.file))
    (d / 'logs').mkdir(exist_ok=True)

    def execute(argv):
        if getattr(a, 'refresh', False):
            argv = [*argv, '--refresh']
        p = subprocess.run([FACTORY_PY, str(CODE / 'tools' / 'obr.py'), *argv], cwd=str(CODE),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=420)
        try:
            result = json.loads(p.stdout)
        except ValueError:
            return {'ok': False, 'error': f'Команда завершилась без JSON (exit {p.returncode}): {p.stderr[-600:]}'}
        if p.returncode and result.get('ok') is True:
            result.update(ok=False, error=f'Команда завершилась с exit {p.returncode}')
        return result

    with (d / 'logs' / 'assets-batch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Fail('Пакет материалов уже выполняется. Дождись результата этого пакета.')
        started = time.monotonic()
        try:
            result = run_batch(d, tasks, execute)
        except BatchValidationError as e:
            raise Fail(str(e))
        result['seconds'] = round(time.monotonic() - started, 2)
        target = d / 'review' / f'assets-batch-{uuid.uuid4().hex[:12]}.json'
        result['report'] = str(target)
        dump(target, result)
        dump(d / 'logs' / 'assets-batch-state.json', {'plan_sha256': sha(inside(d, a.file)), 'report': str(target),
                                                    'succeeded': result['succeeded'], 'failed': result['failed'],
                                                    'reused': sum(r.get('result', {}).get('cache', {}).get('reused', False) for r in result['results'])})
    event(d, 'assets', succeeded=result['succeeded'], failed=result['failed'], seconds=result['seconds'], report=str(target))
    result['next'] = 'Можно повторить весь план: целые свежие материалы берутся из кэша, ошибки выполняются заново. --refresh переснимает явно. Полный результат — report.'
    return result


def gh_count(n):
    """A count as GitHub prints it on the Star/Fork buttons: 999, 1k, 7.7k, 87.3k, 1.2m."""
    from decimal import Decimal, ROUND_HALF_UP
    for div, unit in ((1_000_000, 'm'), (1000, 'k')):
        if n >= div * 0.99995:
            value = Decimal(n) / div
            return str(value.quantize(Decimal('0.1'), ROUND_HALF_UP)).rstrip('0').rstrip('.') + unit
    return str(n)


def gh_matches(text, n):
    """The count on the page («297k», «296.7k», «1.2m», «999») is the API count rounded to its own precision.
    Since ~10.2026 GitHub prints «297k» on the Star button where gh_count gives «296.7k»."""
    m = re.fullmatch(r'([\d.,]+)\s*([km]?)', (text or '').strip().lower())
    if not m:
        return False
    digits, unit = m.group(1).replace(',', ''), m.group(2)
    scale = {'k': 1000, 'm': 1_000_000}.get(unit, 1)
    step = scale / 10 ** (len(digits.split('.')[1]) if '.' in digits else 0)
    return abs(float(digits) * scale - n) <= step / 2 + 1e-6


@cached_asset('github-page')
def cmd_github_page(a):
    """Live GitHub page of a repository (owner's request 2026-10-01): shown like the Zhilnikov Short
    wJZvS5kZbxQ — the real page in a rounded card, a camera over it, a marker on the name and on Star."""
    import urllib.request
    d = jobdir(a.slug)
    free_space()
    if not REPO.fullmatch(a.repo or ''):
        raise Fail('--repo owner/repo')
    request = urllib.request.Request('https://api.github.com/repos/' + a.repo,
                                     headers={'User-Agent': 'video-factory own-broll', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        api = json.load(response)
    if api.get('private') or api.get('visibility', 'public') != 'public':
        raise Fail('Репозиторий не публичный')
    repo = api['full_name']
    name = a.name or repo.split('/')[1].lower().replace('.', '-')
    if not NAME.fullmatch(name):
        raise Fail('--name: a-z0-9_-')
    out = d / 'broll' / 'assets' / 'github'
    log = d / 'logs' / f'github-page-{name}.log'
    env = dict(media_env(), PLAYWRIGHT_BROWSERS_PATH=BROWSERS)
    code, tail = run([FACTORY_PY, str(CODE / 'tools' / 'github_page.py'), repo, str(out), name], d, 240, log, env)
    if code:
        raise Fail('Снимок страницы GitHub не удался; журнал ' + str(log) + '\n' + tail)
    page = json.loads(log.read_text(encoding='utf-8').strip().splitlines()[-1])
    measured = {'stars': api['stargazers_count'], 'forks': api['forks_count'], 'measured_at': now(),
                'stars_github': gh_count(api['stargazers_count']), 'forks_github': gh_count(api['forks_count'])}
    narrow, wide = page['shots']['narrow'], page['shots']['wide']
    warnings = []
    if not narrow['boxes']['repo_name']:
        warnings.append('Имя репозитория не найдено на снимке narrow — маркер на имени недоступен')
    if not wide['boxes']['star']:
        warnings.append('Кнопка Star не найдена на снимке wide — покажи звёзды плашкой README (stars_badge)')
    elif not gh_matches(wide['star_text'], api['stargazers_count']):
        warnings.append(f'На странице {wide["star_text"]}, по API {measured["stars_github"]}: число изменилось между запросами — '
                        'в кадре и в sources.md используй число со страницы')
    record = {'repo': repo, 'url': api['html_url'], 'api': measured, 'shots': page['shots'], 'warnings': warnings}
    dump(out / (name + '.json'), record)
    records = []
    for shot in page['shots'].values():
        for key in ('image', 'marked'):
            p = out / shot[key]
            records.append({'url': api['html_url'], 'final_url': api['html_url'], 'path': str(p.relative_to(d / 'broll')),
                            'sha256': sha(p), 'bytes': p.stat().st_size, 'content_type': 'image/png',
                            'fetched_at': measured['measured_at'],
                            'purpose': f'живая страница GitHub {repo}' + (' с маркером на имени и Star' if key == 'marked' else '')})
    add_provenance(d, records)
    event(d, 'github-page', repo=repo, stars=measured['stars'])
    return {'json': str(out / (name + '.json')), 'repo': repo, 'api': measured, 'warnings': warnings,
            'shots': {k: {f: s[f] for f in ('image', 'marked', 'width', 'height', 'dpr', 'boxes', 'badges', 'star_text')}
                      for k, s in page['shots'].items()},
            'how': 'broll/reference/github-camera-example.html: ghcam.js, координаты — пиксели PNG из boxes'}


def public_url(url):
    """https to a host whose every address is public: the page browser never reaches the server or its network."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    u = urlsplit(url or '')
    if u.scheme != 'https' or not u.hostname or u.username or u.password:
        raise Fail('--url: только https://… без логина в адресе')
    try:
        addrs = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 443)}
    except OSError as e:
        raise Fail(f'Адрес {u.hostname} не разрешается: {e}')
    if not addrs or not all(ipaddress.ip_address(a.split('%')[0]).is_global for a in addrs):
        raise Fail('Адрес не публичный')
    return url


@cached_asset('page-shot')
def cmd_page_shot(a):
    """A live public page — article, docs, product site, catalog, report (owner 2026-10-05: «подтянуть реальные
    вставки и реальные интерфейсы»). The general form of github-page: the real page in a rounded card, a camera
    over it (ghcam.js) and a marker on the exact phrase the speech is about."""
    d = jobdir(a.slug)
    free_space()
    url = public_url(a.url)
    if not NAME.fullmatch(a.name or ''):
        raise Fail('--name: a-z0-9_-')
    if not 360 <= a.width <= 1440:
        raise Fail('--width 360..1440 (500 — мобильная вёрстка под вертикальный кадр, 1000–1280 — настольная)')
    phrases = a.find or []
    if len(phrases) > 6 or any(not 1 <= len(p.strip()) <= 120 for p in phrases):
        raise Fail('--find: до 6 фраз по 1–120 знаков, ровно как на странице')
    out = d / 'broll' / 'assets' / 'pages'
    log = d / 'logs' / f'page-shot-{a.name}.log'
    spec = {'url': url, 'out': str(out), 'name': a.name, 'width': a.width, 'theme': a.theme, 'find': phrases}
    env = dict(media_env(), PLAYWRIGHT_BROWSERS_PATH=BROWSERS)
    code, tail = run([FACTORY_PY, str(CODE / 'tools' / 'page_shot.py'), json.dumps(spec, ensure_ascii=False)], d, 240, log, env)
    if code:
        raise Fail('Снимок страницы не удался; журнал ' + str(log) + '\n' + tail)
    page = json.loads(log.read_text(encoding='utf-8').strip().splitlines()[-1])
    if page.get('blocked'):
        raise Fail(f'Страница не отдала содержимое ({page["blocked"]}): защита от ботов или ошибка. Проверку не обходим — '
                   'возьми другой первоисточник (зеркало, документацию, пресс-релиз) или запись экрана донора (obr clip)')
    warnings = [f'Фраза «{f["phrase"]}» не найдена: впиши её ровно как на странице (регистр и пробелы не важны)' +
                (('; на странице есть: ' + ', '.join(f'«{s}»' for s in f['near']) +
                  ' — для маркера сними снова с нужной из них')
                 if f.get('near') else '')
                for f in page['found'] if not f['count']]
    warnings += [f'Фраза «{f["phrase"]}» встречается {f["count"]} раз; маркер на первой в тексте статьи (y={f["page_y"]})'
                 for f in page['found'] if f['count'] > 1]
    if page['final_url'].split('#')[0].rstrip('/') != url.split('#')[0].rstrip('/'):
        warnings.append('Страница перенаправила на ' + page['final_url'] + ' — в sources.md пиши его')
    page['fetched_at'] = now()
    page['warnings'] = warnings
    dump(out / (a.name + '.json'), page)
    records = []
    for kind, shot in page['shots'].items():
        for key in ('image', 'marked'):
            p = out / shot[key]
            rec = {'url': url, 'final_url': page['final_url'], 'path': str(p.relative_to(d / 'broll')), 'sha256': sha(p),
                   'bytes': p.stat().st_size, 'content_type': 'image/png', 'fetched_at': page['fetched_at'],
                   'purpose': f'живая страница {page.get("title") or page.get("doc_title") or url} ({kind})' +
                              (' с маркером на ' + ', '.join(f'«{f["phrase"]}»' for f in page['found'] if f['count'])
                               if key == 'marked' else '')}
            records.append(rec)
    add_provenance(d, records)
    event(d, 'page-shot', url=url, name=a.name, found=[f['phrase'] for f in page['found'] if f['count']])
    return {'json': str(out / (a.name + '.json')), 'url': url, 'final_url': page['final_url'], 'title': page.get('title'),
            'site_name': page.get('site_name'), 'published': page.get('published'), 'warnings': warnings,
            'shots': {k: {f: s[f] for f in ('image', 'marked', 'width', 'height', 'dpr', 'page_y')} |
                      {'title': s['boxes']['title'], 'phrases': [{'phrase': p['phrase'], 'box': p['box']} for p in s['boxes']['phrases']],
                       'headings': len(s['boxes']['headings']), 'images': len(s['boxes']['images'])}
                      for k, s in page['shots'].items()},
            'how': 'broll/reference/page-camera-example.html: ghcam.js, координаты — пиксели PNG из boxes в JSON'}


# ---------- script and B-roll ----------

def normalize_pronunciations(rows):
    """pronunciations as the aligner takes them: [{word, phonetic}], a Latin word in lower case → one Cyrillic word in
    lower case. In the trial on 20 Nick shorts (2026-10-07) obr script refused 27 times over «Kling» instead of
    «kling» and twice over a {word: phonetic} dict, and the scriptwriter searched the code for the reason."""
    if isinstance(rows, dict):
        rows = [{'word': k, 'phonetic': v} for k, v in rows.items()]
    if not isinstance(rows, list):
        raise Fail('pronunciations — список [{"word": "kling", "phonetic": "клинг"}]')
    out, bad = {}, []
    for r in rows:
        word = str(r.get('word', '')).strip().lower() if isinstance(r, dict) else ''
        spoken = str(r.get('phonetic', '')).strip().lower() if isinstance(r, dict) else ''
        if not re.fullmatch('[a-z]{1,80}', word) or not (len(spoken) <= 100 and re.fullmatch('[а-яё]+(?:-[а-яё]+)*', spoken)):
            bad.append(f'{r.get("word")} → {r.get("phonetic")}' if isinstance(r, dict) else str(r)[:60])
            continue
        if out.get(word, spoken) != spoken:
            raise Fail(f'pronunciations: у «{word}» два произношения ({out[word]}, {spoken}) — оставь одно')
        out[word] = spoken
    if bad:
        raise Fail('pronunciations: word — одно латинское слово без цифр и знаков (в «GPT-6» слово «gpt»), phonetic — '
                   'кириллица без пробелов, буквы сокращения и части слитного названия — через дефис («эл-эл-эм», «фри-эл-эл-эм»). Исправь: ' + '; '.join(bad))
    return [{'word': w, 'phonetic': s} for w, s in out.items()]


# Owner 2026-10-14: ElevenLabs says «ИИ» terribly; fractions are spoken «один и пять», «два и пять».
AI_WORD = re.compile(r'(?<![А-Яа-яЁё])ИИ(?![А-Яа-яЁё])')
FRACTION = re.compile(r'\d+[.,]\d+|полтор[а-яё]*|с половиной', re.I)
# Owner 2026-10-14 («20–30 % не страшно в отличие от ×2»): the heroine's text ran 56 s delivered against the donor's 35;
# accepted texts were ×1.1–1.3 (4.10 q3DoYC8oUwk 1.24, Bg5q 1.12, q3vDqyWqqdo 1.24, net miss 1.29).
SCRIPT_LENGTH_MAX = 1.35
SCRIPT_LENGTH_FLOOR = 25   # delivered seconds a very short donor still allows (22 until 2026-11-02; = SCRIPT_FLOOR)
# Owner 2026-11-02 («не короче 25 с и не длиннее 45 секунд»), after the retention study of the 28–30.10 videos: a viewer
# gives our video ≈20 s whatever its length (39–41 s were watched 49 % on average, 69–73 s 28–36 %). The whole text with
# our CTA is SCRIPT_FLOOR–SCRIPT_CEILING delivered seconds for any donor; «не короче донора» (owner 14.10 on xVOYn6RX5Gg:
# 28.5 s delivered against the donor's 33.1) is gone. The floor is checked at the fast pace (a short text tightens to
# 17.3 chars/s), the ceiling at the average one; a donor up to LONG_DONOR still caps the text at ×SCRIPT_LENGTH_MAX.
SCRIPT_CEILING = 45   # delivered seconds (×DELIVERY_SPEED, average pace), the whole text with the CTA
SCRIPT_CEILING_V2 = 42   # owner 2026-12-05 (retention audit of 14 reels): actual account speed + <=42 s
SCRIPT_AIM_V2 = (38, 41)
OPENING_V2_FROM = '2026-12-05T18:50:00+00:00'
SCRIPT_FLOOR = 25     # delivered seconds at the fast pace, the whole text with the CTA
# Owner 2026-11-18 (Даша 19.11, donors of 10.8 and 17.7 s): the ×SCRIPT_LENGTH_MAX cap is measured at the average pace
# without our CTA chapter, the floor at the fast pace with it — under ≈18.5 s of donor no text fit both (the 10.8 s order
# failed; on the 17.7 s one the gift's line was refused and the Telegram line was voiced). A very short donor's cap is now
# at least the body the floor needs plus SCRIPT_FLOOR_ROOM s to land in — what SCRIPT_LENGTH_FLOOR meant (= SCRIPT_FLOOR).
SCRIPT_FLOOR_ROOM = 2.0
# Owner 2026-10-15 on OSIRIS (M66YZt8Jz5I): «это же часть CTA» — Nick Puru's 13 s lead-in to his own offer («think what
# this means for you… the screen with all departments of your business») came over as a thought of the donor, and the
# length check counted it in the donor, so it could not be dropped. The donor is measured up to its CTA.
DONOR_CTA_MIN = 0.4   # a CTA with its lead-in starts no earlier than 40 % of the donor
# Owner 2026-10-17 on EaLkexyGSKQ (GitHub Radar): the scriptwriter cut the AI Router ad out of the middle (29.32–40.82,
# between the second and the third project) and kept the third one, but the length check counted the donor with those
# 11.5 s — 65.6 s delivered passed against 41.5 s of the donor's own speech. script.json → donor_skip: the ad pieces cut
# out of the donor before its CTA; the donor is measured without them.
DONOR_SKIP_MAX = 0.5   # cut-out pieces take at most half of the donor before its CTA
VOICE_PACE_FAST = {'demo_voice_02': 17.3}
# Owner 2026-10-18: «для доноров длиннее 75 секунд ставь потолок 75 с вместо „не короче донора“». The trial on SUtGm-nr4Hk
# (88 s donor): the script critic asked for the donor's length and the Short grew to ≈81 s delivered. A long donor is
# raw material for a Short: no ×SCRIPT_LENGTH_MAX, the whole text with our CTA within SCRIPT_FLOOR–SCRIPT_CEILING like any
# other (its own ceiling was 75 s until 2026-11-02).


def speech_checks(text):
    bad = []
    if AI_WORD.search(text):
        bad.append(f'«ИИ» ({len(AI_WORD.findall(text))} раз) голос ElevenLabs произносит ужасно — замени по смыслу: '
                   'нейросеть, агент, модель, нейропомощник, ассистент')
    fractions = sorted({m.group(0) for m in FRACTION.finditer(text)})
    if fractions:
        bad.append('дробные числа — словами «один и пять», «два и пять», не ' + ', '.join(f'«{x}»' for x in fractions))
    if bad:
        raise Fail('Речь для голоса (владелец 14.10): ' + '; '.join(bad))


def donor_cta_at(script, donor):
    """script.json → donor_cta_at: the donor's second where its CTA starts, the lead-in to the author's offer included
    (None — the donor has no CTA). Required: the scriptwriter decides it, the script critic checks it."""
    if 'donor_cta_at' not in script:
        raise Fail('script.json: нет donor_cta_at — секунда донора по transcript.txt, с которой начинается его CTA вместе с '
                   'подводкой к предложению автора (его услуги, курс, «подумай, что это значит для тебя/твоего бизнеса», '
                   '«напиши слово»); null — у донора CTA нет (AGENTS.md, шаг 5, «CTA донора — вместе с подводкой»)')
    at = script['donor_cta_at']
    if at is None:
        return None
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        raise Fail('script.json: donor_cta_at — число секунд донора или null')
    if donor and not DONOR_CTA_MIN * donor <= at <= donor:
        raise Fail(f'script.json: donor_cta_at {at} с вне {DONOR_CTA_MIN * donor:.1f}–{donor:.1f} с донора — CTA с подводкой '
                   'не начинается раньше 40 % ролика; проверь секунду по transcript.txt (рассказ о самом продукте — ещё не CTA)')
    return float(at)


# Owner 2026-11-25 «Да, добавь»: the rule «from donor_cta_at on we take nothing» (agent-script/AGENTS.md, step 1) had no
# check, and with the script critic off (24.11) nothing caught a beat retelling the donor's CTA (Rinat's are long). Every
# chapter but ours (the last, our CTA) names donor ranges in source_refs; none may reach past the donor's CTA second.
DONOR_CTA_REF_SLACK = 1.0   # s: transcript segments end a little after the word the CTA starts on


def donor_cta_refs(beats, cta_at):
    if not cta_at:
        return
    bad = []
    for b in beats[:-1]:
        for r in b.get('source_refs') or []:
            try:
                start, end = float(r['start']), float(r['end'])
            except (KeyError, TypeError, ValueError):
                continue
            if end > cta_at + DONOR_CTA_REF_SLACK:
                bad.append(f'{b.get("id")}: {start:g}–{end:g} с ({str(r.get("what") or "").strip()[:60]})')
    if bad:
        raise Fail(f'Глава берёт донора после начала его CTA (donor_cta_at {cta_at:g} с): ' + '; '.join(bad) + '. '
                   'С этой секунды у донора призыв и подводка к его предложению — ничего оттуда не берём (AGENTS.md, шаг 1). '
                   'Убери эту мысль из текста или, если это ещё рассказ о самом продукте, а не призыв, поправь donor_cta_at '
                   'по transcript.txt.')


def donor_skip(script, donor, cta_at=None):
    """script.json → donor_skip: [{start, end, what}] — the donor's ad insertions in the middle (a sponsor, a promo code,
    a discount, another service, the author's own channel) after which it goes back to the topic. Required ([] — none):
    the scriptwriter decides it, the script critic checks it (owner 2026-10-17). Sorted (start, end) pairs."""
    if 'donor_skip' not in script:
        raise Fail('script.json: нет donor_skip — отрезки рекламы посреди донора, после которых он возвращается к теме '
                   '(спонсор, промокод, скидка, чужой сервис, свой канал): [{"start", "end", "what"}] в секундах '
                   'transcript.txt; [] — рекламы посреди нет (AGENTS.md, шаг 5, «Реклама посреди донора — отдельным отрезком»)')
    rows = script['donor_skip']
    if not isinstance(rows, list):
        raise Fail('script.json: donor_skip — список отрезков [{"start", "end", "what"}] или []')
    end_at = min(cta_at, donor) if cta_at and donor else (cta_at or donor)
    pairs = []
    for row in rows:
        start, end = (row.get('start'), row.get('end')) if isinstance(row, dict) else (None, None)
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (start, end)):
            raise Fail('script.json: donor_skip — у каждого отрезка числа start и end (секунды донора) и what')
        if not str(row.get('what') or '').strip():
            raise Fail(f'script.json: donor_skip {start}–{end} с — нужно what: что это за реклама')
        if not 0 <= start < end or (end_at and end > end_at + 0.5):
            raise Fail(f'script.json: donor_skip {start}–{end} с — отрезок внутри донора до его CTA (0–{end_at:.1f} с); '
                       'реклама в конце, после которой донор к теме не возвращается, — это donor_cta_at, а не donor_skip')
        pairs.append((float(start), float(min(end, end_at) if end_at else end)))
    pairs.sort()
    for (a0, a1), (b0, b1) in zip(pairs, pairs[1:]):
        if b0 < a1:
            raise Fail(f'script.json: donor_skip — отрезки {a0:g}–{a1:g} и {b0:g}–{b1:g} с пересекаются')
    if end_at and sum(b - a for a, b in pairs) > DONOR_SKIP_MAX * end_at:
        raise Fail(f'script.json: donor_skip вырезает больше половины донора до его CTA ({end_at:.1f} с) — это уже не '
                   'вставка; проверь по transcript.txt: рассказ о самом продукте ролика (цена, тариф, «бесплатно») — '
                   'содержание, а не реклама')
    return pairs


def is_opening_v2(d):
    job = load(d / 'job.json', {}) or {}
    return str(job.get('created_at') or '') >= OPENING_V2_FROM


def script_length(d, text, body=None, cta_at=None, skip=(), force_v2=False):
    """Delivered length of the text at the order voice's pace and account speed: orders from OPENING_V2_FROM use
    actual account speed (1.08/1.10 instead of nominal 1.15) and SCRIPT_CEILING_V2 (42 s)."""
    donor = donor_seconds(d)
    if donor <= 0:
        return None
    v2 = force_v2 or is_opening_v2(d)
    spd = delivery_speed(d) if v2 else DELIVERY_SPEED
    ceil = SCRIPT_CEILING_V2 if v2 else SCRIPT_CEILING
    voice = job_profile(d)['voice'].get('voice_id')
    pace = VOICE_PACE.get(voice, CHARS_PER_SECOND)
    fast = VOICE_PACE_FAST.get(voice, pace)
    seconds = len(text) / pace / spd
    shortest = len(text) / fast / spd
    whole = len(text)
    out = {'long_donor': donor > LONG_DONOR, 'donor_seconds': round(donor, 1), 'donor_full_seconds': round(donor, 1),
           'donor_cta_at': cta_at, 'donor_skip_seconds': 0.0, 'donor_note': '',
           'delivery_speed': round(spd, 2),
           'seconds': round(seconds, 1), 'shortest_seconds': round(shortest, 1),
           'ceiling_seconds': float(ceil), 'floor_seconds': float(SCRIPT_FLOOR),
           'cut_chars': max(0, round((seconds - ceil) * spd * pace) + 1),
           'add_chars': max(0, round((SCRIPT_FLOOR - shortest) * spd * fast) + 1)}
    if out['long_donor']:
        return out
    full = donor
    if cta_at:
        donor, text = min(cta_at, donor), body if body is not None else text
    cut = sum(max(0.0, min(b, donor) - max(a, 0.0)) for a, b in skip)
    donor -= cut
    parts = ([f'до его CTA с {cta_at:g} с'] if cta_at else []) + \
        (['без рекламы ' + ', '.join(f'{a:g}–{b:g}' for a, b in skip) + f' с (−{cut:.1f} с)'] if cut else []) + \
        (['наш текст — без главы CTA'] if cta_at else [])
    delivered = len(text) / pace / spd
    need = max(0.0, SCRIPT_FLOOR * spd * fast - (whole - len(text))) / pace / spd
    limit = max(donor * SCRIPT_LENGTH_MAX, SCRIPT_LENGTH_FLOOR, need + SCRIPT_FLOOR_ROOM)
    out.update({'donor_seconds': round(donor, 1), 'donor_full_seconds': round(full, 1), 'donor_skip_seconds': round(cut, 1),
                'donor_note': f' ({"; ".join(parts)})' if parts else '',
                'body_seconds': round(delivered, 1), 'ratio': round(delivered / donor, 2), 'limit_seconds': round(limit, 1),
                'body_cut_chars': max(0, round((delivered - limit) * spd * pace))})
    return out


# Owner 2026-11-06 (разбор удержания 05.11: в Instagram 55–70 % пролистывают за первые 3 с; у хитов боль простыми
# словами, а начала с «без готового MCP», «платишь за Cursor», «проект с GitHub» пролистали 67–75 %): the first ≈3 s
# of the copy carry no product name and no jargon, and script.json → hook_title — the pain headline of the first
# frame (lite.py hook_title) — is there. Orders created before OPENING_RULES_FROM keep the rules they were written with.
OPENING_RULES_FROM = '2026-11-05T22:36:08+00:00'
OPENING_SYLLABLES = 18   # ≈ 3 s of the ×1.15 copy at 6.1 syllables a second
OPENING_LATIN_OK = frozenset({
    'claude', 'code', 'chatgpt', 'chat', 'gpt', 'gemini', 'deepseek', 'instagram', 'reels',
    'youtube', 'shorts', 'telegram', 'whatsapp', 'google', 'tiktok', 'android', 'tv',
    'iphone', 'mac', 'macbook', 'windows', 'ios', 'excel', 'word', 'powerpoint', 'pdf',
    'github', 'anthropic', 'openai', 'microsoft', 'apple', 'meta', 'grok', 'perplexity',
    'codex', 'cursor', 'capcut', 'canva', 'photoshop', 'figma', 'notion', 'midjourney',
    'veo', 'kling', 'sora', 'runway', 'elevenlabs', 'whisper', 'blender', 'unity', 'unreal',
    'python', 'wi', 'fi', 'wifi', 'pro', 'plus', 'max', 'ultra', 'mini', 'free',
})
OPENING_JARGON = re.compile(r'(?:репозитор|промп?т|токен|терминал|консол|депло[ейяю]|'
                            r'фреймворк|опенсорс|opensource|open-source|вебхук|парсинг|'
                            r'^(?:апи|эмсипи|эсдикей|сиэлай|api|mcp|cli|sdk)$)', re.I)
OPENING_JARGON_SENT0 = re.compile(r'(?:репозитор|терминал|консол|депло[ейяю]|'
                                  r'фреймворк|опенсорс|opensource|open-source|'
                                  r'^(?:апи|эмсипи|эсдикей|сиэлай|api|mcp|cli|sdk)$)', re.I)
OPENING_JARGON_PHRASE = re.compile(r'\b(?:контекстн\w+\s+окн\w+|кодов\w+\s+баз\w+|mcp[\s-]сервер\w*)\b', re.I)
OPENING_CLICHE_PATTERNS = (
    re.compile(r'^(?:эти|вот|те\s+самые)\s+(?:\d+|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|несколько)\s+(?:[а-яё-]+\s+){0,2}(?:инструмент\w*|проект\w*|репозитори\w*|скил+\w*|плагин\w*|нейросет\w*|сайт\w*|сервис\w*|приложен\w*|функци\w*|библиотек\w*)\b', re.I),
    re.compile(r'^за\s+эти\s+\d+\s+', re.I),
    re.compile(r'^на\s+(?:гитхаб\w*|github)\s+(?:завирусил\w*|выложил\w*|наш[ёе]л\w*|появил\w*|опубликовал\w*)\b', re.I),
    re.compile(r'^(?:(?:бесплатн\w*|нов\w*|секретн\w*|свеж\w*|мощн\w*|полезн\w*|главн\w*|крут\w*)\s+){1,2}(?:скил+\w*|плагин\w*|инструмент\w*|проект\w*|репозитори\w*|скрипт\w*)\s+(?:для|с|на|который|которая|которые|поможет|позволяет)\b', re.I),
    re.compile(r'^(?:появил\w*|вышел|вышла|вышли|наш[ёе]л\w*|выложил\w*)\s+(?:(?:бесплатн\w*|нов\w*|секретн\w*|мощн\w*|крут\w*|свеж\w*)\s+){0,2}(?:скил+\w*|плагин\w*|инструмент\w*|проект\w*|репозитори\w*|сервис\w*)\b', re.I),
)
OPENING_TEASER = re.compile(r'\b(?:сейчас\s+покажу|(?:обязательно\s+)?досмотри\s+до\s+конца|смотри\s+до\s+конца|сейчас\s+разбер[её]м|в\s+этом\s+ролике\s+покажу)\b', re.I)
EARLY_CALLED = re.compile(r'^(?:а\s+|он\s+|оно\s+|она\s+|это\s+|(?:этот|эта|эту)\s+(?:проект|инструмент|сервис|скилл|плагин|репозиторий|бот|программа)\s+)?называется\b', re.I)
EARLY_DEF = re.compile(r'^это\s+[A-Za-z0-9_+-]+\s*[—–-]\s*(?:проект|инструмент|сервис|скилл|плагин|репозиторий|программа)\b', re.I)
EARLY_STARS = re.compile(r'(?:(?:гитхаб\w*|github|уже|набрал\w*|собрал\w*|больше|более|около|\d+|тысяч\w*|тыс\.?|сотн\w*)\s+зв[её]зд\w*|зв[её]зд\w*\s+(?:на\s+)?(?:гитхаб\w*|github))', re.I)
EARLY_STARS_CHARS = 210   # ≈ first 10 s of speech
HOOK_TITLE_CHARS = 32


def opening_words(text):
    return re.findall(r"[A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9+.'’-]*", text)


def word_syllables(w):
    lw = w.lower()
    if re.fullmatch(r'[0-9.,+-]+', lw):
        return max(1, 2 * len(re.findall(r'\d+', lw)))
    return max(1, len(re.findall(r'[аеёиоуыэюя]', lw)) + len(re.findall(r'[aeiouy]+', lw)))


def opening_offenders(words, extra_ok=frozenset(), jargon_rx=None):
    ok = OPENING_LATIN_OK | set(extra_ok or ())
    jrx = jargon_rx or OPENING_JARGON
    bad = []
    for w in words:
        bare = w.strip(".'’+-").lower().replace('ё', 'е')
        latin = re.findall(r'[a-z]+', bare)
        if (latin and any(x not in ok for x in latin)) or jrx.match(bare):
            bad.append(w.strip(".'’+-"))
    return bad


def opening_head(text):
    head, seen = [], 0
    for w in opening_words(text):
        if seen >= OPENING_SYLLABLES:
            break
        head.append(w)
        seen += word_syllables(w)
    return head


def _script_sentences(text):
    return [s.strip(' \t\n\r«»"\'—–-') for s in re.split(r'[.!?…]+', str(text or ''))
            if s.strip(' \t\n\r«»"\'—–-')]


def hook_title_problems(script, extra_ok=frozenset()):
    ht = script.get('hook_title')
    if not isinstance(ht, dict):
        return ['нет hook_title']
    text = re.sub(r'\s+', ' ', str(ht.get('text') or '')).strip()
    words = text.split(' ') if text else []
    norm = lambda s: re.sub(r'[^\w-]+', '', s.lower().replace('ё', 'е'))
    accent = norm(str(ht.get('accent') or ''))
    out = []
    if not 2 <= len(words) <= 5:
        out.append(f'{len(words)} слов вместо 2–5')
    if len(text) > HOOK_TITLE_CHARS:
        out.append(f'{len(text)} знаков, предел {HOOK_TITLE_CHARS}')
    if not accent or accent not in {norm(w) for w in words}:
        out.append('accent — не слово из text')
    bad = opening_offenders(words, extra_ok=extra_ok)
    if bad:
        out.append('название или жаргон: ' + ', '.join(f'«{w}»' for w in bad))
    return out


def opening_checks(d, script, beats, force=False, force_v2=False):
    job = load(d / 'job.json', {}) or {}
    created = str(job.get('created_at') or '')
    if not force and not force_v2 and created < OPENING_RULES_FROM:
        return
    v2 = force_v2 or created >= OPENING_V2_FROM
    extra_ok = frozenset()
    if v2:
        import name_check
        _, keys = name_check.tool_name(script.get('title'))
        extra_ok = frozenset(sub for k in keys for sub in re.findall(r'[a-z]+', k.lower()))
    head = opening_head(beats[0]['spoken_text'])
    bad = opening_offenders(head, extra_ok=extra_ok)
    if bad:
        if v2:
            raise Fail(f'Первые 3 секунды речи (≈{OPENING_SYLLABLES} слогов: «{" ".join(head)}») — без тяжёлого '
                       'жаргона (MCP, API, CLI, SDK, репозиторий, промпт, терминал) и без случайных неизвестных '
                       'брендов. Здесь: ' + ', '.join(f'«{w}»' for w in bad) + '. Можно известные бренды '
                       '(Claude, ChatGPT, Gemini, GitHub, Cursor и др.) и название самого инструмента из title — '
                       'но через пользу/действие на «ты», а не в отрыве.')
        raise Fail(f'Первые 3 секунды речи (≈{OPENING_SYLLABLES} слогов: «{" ".join(head)}») — без названия продукта и '
                   'жаргона (владелец 6.11.2026: в Instagram 55–70 % пролистывают за первые 3 с, начала с «MCP», '
                   '«Cursor» пролистали 67–75 %). Здесь: ' + ', '.join(f'«{w}»' for w in bad) + '. В начале '
                   'можно ассистента зрителя (Claude, Claude Code, ChatGPT, Gemini, DeepSeek) и бытовые площадки '
                   '(Instagram, Reels, YouTube, Telegram, WhatsApp, Google), GitHub, плагин, скилл; первая фраза — заявление своими '
                   'словами, название новинки — во 2–3-й фразе после сути.')
    if v2:
        body_beats = beats[:-1] if len(beats) > 1 else beats
        sents = _script_sentences(' '.join(str(b.get('spoken_text') or '') for b in body_beats))
        s0 = (_script_sentences(beats[0].get('spoken_text')) or [beats[0].get('spoken_text', '')])[0]
        bad_sent0 = opening_offenders(opening_words(s0), extra_ok=extra_ok, jargon_rx=OPENING_JARGON_SENT0)
        if bad_sent0 or OPENING_JARGON_PHRASE.search(s0):
            bad_label = ', '.join(f'«{w}»' for w in bad_sent0) if bad_sent0 else f'«{OPENING_JARGON_PHRASE.search(s0).group(0)}»'
            raise Fail(f'Первая фраза («{s0}») перегружена техническим жаргоном — убери из первого '
                       f'предложения: {bad_label}. Скажи сначала, что зритель получит или какую боль закроет.')
        for pat in OPENING_CLICHE_PATTERNS:
            if pat.search(s0):
                raise Fail(f'Шаблонное начало («{s0}») теряет 55–73 % зрителей за первые 3 с. '
                           'Замени первую фразу на живой результат, контраст, деньги/время или боль с '
                           'действием — без «Эти N бесплатных…», «На GitHub завирусились…» и «Бесплатный скилл…».')
        early_two = ' '.join(sents[:2])
        if OPENING_TEASER.search(early_two):
            raise Fail('В первых двух фразах нельзя пересказ/тизер («сейчас покажу», «смотри до конца») — '
                       'давай конкретную выгоду или механизм сразу.')
        if len(sents) > 1 and (EARLY_CALLED.search(sents[1]) or EARLY_DEF.search(sents[1])):
            raise Fail(f'Вторая фраза («{sents[1]}») — пустое введение имени/определения на 3–9 с. '
                       'После хука сразу дай боль, контраст или механизм на «ты», а имя введи позже внутри пользы.')
        early_10s = ' '.join(str(b.get('spoken_text') or '') for b in body_beats)[:EARLY_STARS_CHARS]
        if EARLY_STARS.search(early_two) or EARLY_STARS.search(early_10s):
            raise Fail('Звёзды на GitHub в первые ~10 с (0–9 с) сбрасывают зрителей — в это время дай '
                       'результат/боль/механизм, а количество звёзд перенеси во вторую половину ролика.')
    problems = hook_title_problems(script, extra_ok=extra_ok)
    if problems:
        raise Fail('script.json → hook_title — заголовок, который программа ставит крупно на первый кадр до ≈3-й '
                   'секунды: {"text": "<первая фраза, сжатая до 2–5 слов, ≤ 32 '
                   'знаков>", "accent": "<одно слово из text>"}; без тяжёлого жаргона и незнакомых названий, не оглавление. '
                   'Сейчас: ' + '; '.join(problems) + '.')


NAME_RULES_FROM = '2026-11-20T09:16:48+00:00'   # orders created before it keep the rules they were written with


def name_rules(d, script, beats):
    """Owner 2026-11-20 «мы же вроде под конец договорились показывать инструмент»: the tool's name (script.json →
    title) is said in the last chapters before the call to action — tools/name_check.py."""
    job = load(d / 'job.json', {}) or {}
    if str(job.get('created_at') or '') < NAME_RULES_FROM:
        return
    import name_check
    found = name_check.problem(script, beats)
    if found:
        name, missing = found
        raise Fail(f'Название «{name}» из script.json → title не звучит в тексте: '
                   'нет ' + ', '.join(f'«{w}»' for w in missing) + '. Владелец 20.11: «под конец договорились показывать '
                   'инструмент» — студия ставит его настоящую страницу там, где оно звучит. Назови его внутри рассказа '
                   f'латиницей, как в title ({name}), там, где зрителю нужно знать, что искать; лучше ближе к концу. '
                   'Отдельная пристёгнутая фраза — только если иначе не встаёт. Если в title не то имя, под которым инструмент ищут, '
                   'поправь title.')


def cmd_script(a):
    sys.path.insert(0, str(APP))
    from factory.media_align import unresolved_words
    from factory.review_policy import pronunciation_map
    d = jobdir(a.slug)
    script = load(d / 'script' / 'script.json')
    rows = normalize_pronunciations(script.get('pronunciations') or [])
    rows = [{'word': r['word'], 'phonetic': OWNER_SAYS.get(r['word'], r['phonetic'])} for r in rows]   # owner's word wins
    normalized = rows != script.get('pronunciations', [])
    if normalized:  # written back: obr align reads the same script.json
        script['pronunciations'] = rows
        dump(d / 'script' / 'script.json', script)
    beats = script.get('beats') or []
    if not beats:
        raise Fail('script.json: нет beats')
    ids = [b.get('id') for b in beats]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and CHAPTER.fullmatch(i) for i in ids):
        raise Fail('script.json: id глав уникальны, a-z0-9_-')
    for b in beats:
        if not str(b.get('spoken_text', '')).strip():
            raise Fail('Пустой spoken_text в ' + b['id'])
    text = '\n\n'.join(b['spoken_text'].strip() for b in beats)
    if len(text) > 2000:
        raise Fail(f'Текст {len(text)} символов; голосовой мост принимает до 2000')
    speech_checks(text)
    opening_checks(d, script, beats)
    name_rules(d, script, beats)
    cta_at = donor_cta_at(script, donor_seconds(d))
    donor_cta_refs(beats, cta_at)
    skip = donor_skip(script, donor_seconds(d), cta_at)
    length = script_length(d, text, '\n\n'.join(b['spoken_text'].strip() for b in beats[:-1]), cta_at, skip)
    if length and length['seconds'] > length['ceiling_seconds']:
        spd, ceil = length['delivery_speed'], int(round(length['ceiling_seconds']))
        raise Fail(f'Текст ≈{length["seconds"]} с в выдаче (×{spd}) вместе с CTA — потолок {ceil} с для '
                   f'любого донора (зритель даёт ролику ≈20 с, лишние секунды роняют досмотр). '
                   f'Убери ≈{length["cut_chars"]} знаков: сначала воду (фразы о себе, пересказ '
                   'того, что на экране, повторы зацепки, пояснения очевидного), а если её нет — самый слабый удар целиком'
                   + (' (перенеси его в «## Не вошло» в water.md)' if length['long_donor'] else '') +
                   ', не ужимая остальные: три раскрытых лучше пяти скороговоркой.')
    if length and length['shortest_seconds'] < length['floor_seconds']:
        spd = length['delivery_speed']
        raise Fail(f'Текст может выйти ≈{length["shortest_seconds"]} с в выдаче (×{spd}, голос после сокращения '
                   f'пауз) вместе с CTA — короче {SCRIPT_FLOOR} с (владелец 2.11). Добавь ≈{length["add_chars"]} знаков СМЫСЛА '
                   'донора: мысли и конкретику, которые выпали (его сильные утверждения о результате, детали, что зритель '
                   'получает' + ('; у длинного донора — из «## Суть» water.md' if length['long_donor'] else '') +
                   '), — не воду и не фразы о себе.')
    if length and not length['long_donor'] and length['body_seconds'] > length['limit_seconds']:
        spd = length['delivery_speed']
        raise Fail(f'Текст ≈{length["body_seconds"]} с в выдаче (×{spd}) при доноре {length["donor_seconds"]} с'
                   f'{length["donor_note"]} — ×{length["ratio"]}, предел ×{SCRIPT_LENGTH_MAX} (владелец 14.10: «20–30 % не '
                   f'страшно, ×2 — нет»). Убери ≈{length["body_cut_chars"]} знаков воды: фразы о себе, пересказ того, что на '
                   'экране, повторы зацепки, пояснения очевидного, связки; мысли и конкретику донора сохрани.')
    aliases = pronunciation_map(script)
    missing = unresolved_words(text, aliases)
    if missing:
        raise Fail('Добавь pronunciations (латиница → одно кириллическое слово) для: ' + ', '.join(missing))
    (d / 'script' / 'narration.txt').write_text(text, encoding='utf-8')
    event(d, 'script', chars=len(text))
    # The text itself comes back (2026-10-08): in the trial the scriptwriter read narration.txt after every obr script.
    result = {'narration': str(d / 'script' / 'narration.txt'), 'text': text, 'chars': len(text),
              'narration_sha256': sha(d / 'script' / 'narration.txt'),
              'estimated_seconds': round(len(text) / VOICE_PACE.get(job_profile(d)['voice'].get('voice_id'), CHARS_PER_SECOND), 1),
              'beats': [{'id': b['id'], 'chars': len(b['spoken_text'])} for b in beats]}
    if length:
        result['length'] = length
    if normalized:
        result['note'] = 'obr переписал pronunciations в script.json: строчные буквы, список {word, phonetic}'
    return result


def cmd_scene_plan(a):
    import scene_plan
    return scene_plan.prepare(sys.modules[__name__], jobdir(a.slug))


def cmd_timings(a):
    import timing_trace
    d = jobdir(a.slug)
    report = timing_trace.summarize(d)
    dump(d / 'logs' / 'timing-summary.json', report)
    return report


def cmd_bootstrap(a):
    d = jobdir(a.slug)
    import scene_plan
    scene_plan.require(sys.modules[__name__], d, assets=True)
    broll = d / 'broll'
    assets = broll / 'assets'
    (assets / 'fonts').mkdir(parents=True, exist_ok=True)
    for src, want, name in ((BACKGROUND, BACKGROUND_SHA, 'bg-main.png'),
                            (LEGACY_BACKGROUND, LEGACY_BACKGROUND_SHA, 'bg-sunlit.png')):
        if sha(src) != want:
            raise Fail('Хеш утверждённого фона изменился: ' + src.name)
        shutil.copyfile(src, assets / name)
    for font in (SAMPLE / 'assets' / 'fonts').glob('*.woff2'):
        shutil.copyfile(font, assets / 'fonts' / font.name)
    profile = json.loads(PROFILE.read_text())
    replay = profile['production']['accepted_replays']['zhilnikov-v2']
    for name in ['gsap.min.js']:
        ref = replay['composition/assets/' + name]
        if sha(ref['path']) != ref['sha256']:
            raise Fail('Общий ресурс изменился: ' + name)
        shutil.copyfile(ref['path'], assets / name)
    (broll / 'reference').mkdir(exist_ok=True)
    shutil.copyfile(SAMPLE / 'index.html', broll / 'reference' / 'approved-own-broll-v2.html')
    for name in ['shot.css', 'ghcam.css', 'ghcam.js', 'fx.css', 'fx.js', 'mascot.js', 'ui.css', 'ui.js', 'cuts.js', 'skeleton.html',
                 'github-camera-example.html', 'fx-example.html', 'mascot-example.html', 'ui-demo-example.html',
                 'show-example.html', 'page-camera-example.html']:
        shutil.copyfile(CODE / 'assets' / name, (broll / 'reference' / name) if name.endswith('.html') else (assets / name))
    if not (broll / 'index.html').exists():
        shutil.copyfile(CODE / 'assets' / 'skeleton.html', broll / 'index.html')
    dump(broll / 'hyperframes.json', {'$schema': 'https://hyperframes.heygen.com/schema/hyperframes.json',
                                      'registry': 'https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry',
                                      'paths': {'blocks': 'compositions', 'components': 'compositions/components', 'assets': 'assets'},
                                      'media': {'autoProxy': True}, 'authoringSkill': 'general-video'})
    dump(broll / 'package.json', {'name': 'own-broll-' + a.slug.lower(), 'private': True, 'type': 'module'})
    return {'broll': str(broll), 'files': sorted(str(p.relative_to(broll)) for p in broll.rglob('*') if p.is_file())}


def cuts_problem(broll, html):
    """Cuts between scenes (owner 2026-10-08): a B-roll bootstrapped with assets/cuts.js loads it and calls
    CUTS.apply(tl) last, right before window.__timelines['main'] = tl. Older orders (no cuts.js) are left alone."""
    if not (broll / 'assets' / 'cuts.js').is_file():
        return None
    if 'assets/cuts.js' not in html:
        return 'index.html не подключает assets/cuts.js (склейки между сценами): <script src="assets/cuts.js"></script> после ui.js'
    at, reg = html.rfind('CUTS.apply('), html.rfind('window.__timelines')
    if at < 0 or at > reg:
        return ("В index.html нет CUTS.apply(tl) последним вызовом перед window.__timelines['main'] = tl "
                '(склейки между сценами, ref/broll.md)')
    return None


def switch_warnings(segment_starts, modes, scene_starts):
    """Cuts into S or V that do not start a B-roll scene: right after the cut the picture would stand still
    (owner's request 2026-10-01 — like Zhilnikov, the new picture is already moving on the first frame)."""
    out = []
    for i in range(1, len(modes)):
        if modes[i] in ('S', 'V') and modes[i] != modes[i - 1]:
            t = segment_starts[i]
            if not any(abs(t - s) <= 2 / 30 + 1e-6 for s in scene_starts):
                before = max((s for s in scene_starts if s < t), default=None)
                out.append(f'{modes[i - 1]}→{modes[i]} на {t:.2f} с: новой сцены B-roll нет'
                           + (f' (текущая началась на {before:.2f} с)' if before is not None else '') +
                           ' — начни сцену на том же якоре, чтобы её вход в движении шёл сразу после склейки')
    return out


def cmd_retime(a):
    """Write scene starts/durations from broll/timing.json into index.html and its obr-timing block.
    A scene may carry `marks` — later words inside it ({"id": "w2", "anchor": "цвета"}) — resolved in
    speech order into window.T.marks.<id>, so a kinetic list or a click lands on its own spoken word."""
    d = jobdir(a.slug)
    import scene_plan
    scene_plan.require(sys.modules[__name__], d, timing=True)
    timing = load(d / 'broll' / 'timing.json')
    scenes = timing.get('scenes') or []
    if not scenes:
        raise Fail('timing.json: нет scenes')
    items, owners = [], []
    for scene in scenes:
        items.append(scene)
        owners.append(None)
        for mark in scene.get('marks') or []:
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,40}', str(mark.get('id', ''))):
                raise Fail('Некорректный id метки в сцене ' + str(scene.get('id')))
            items.append(mark)
            owners.append(scene.get('id'))
    resolved, duration, source = resolve(d, items)
    starts = [t for t, owner in zip(resolved, owners) if owner is None]
    marks = {}
    for item, t, owner in zip(items, resolved, owners):
        if owner is not None:
            if item['id'] in marks:
                raise Fail('Метка повторяется: ' + item['id'])
            marks[item['id']] = round(t * 30) / 30
    total = math.ceil(duration * 30) / 30
    index = d / 'broll' / 'index.html'
    html = index.read_text(encoding='utf-8')
    table, from_notes = {}, []
    for i, (scene, start) in enumerate(zip(scenes, starts)):
        end = starts[i + 1] if i + 1 < len(starts) else total
        start, end = round(start * 30) / 30, round(end * 30) / 30
        sid = scene['id']
        for eid in [sid] + list(scene.get('also', [])):
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,40}', eid):
                raise Fail('Некорректный id элемента: ' + eid)
            pattern = re.compile(r'<(?!!)[^>]*\bid="' + re.escape(eid) + r'"[^>]*>')
            found = pattern.findall(html)
            if len(found) != 1:
                raise Fail(f'Элемент id="{eid}" должен встречаться в index.html ровно один раз')
            tag = found[0]
            # owner 2026-10-17 (work in a chat): a clip listed with the scene may start on a later word of it —
            # data-from-mark="<mark id>" on its tag; the chat window shows the answer with the result at that moment
            s0 = start
            fm = re.search(r'\bdata-from-mark="([^"]*)"', tag) if eid != sid else None
            if fm:
                t = marks.get(fm.group(1))
                if t is not None and start <= t < end - 2 / 30:
                    s0 = t
                else:
                    from_notes.append(f'{eid}: data-from-mark «{fm.group(1)}» — нет такой метки внутри сцены {sid} '
                                      f'({start:.2f}–{end:.2f} с): запись идёт с начала сцены')
            new = re.sub(r'data-start="[^"]*"', f'data-start="{frame_seconds(s0)}"', tag)
            # 1 µs shorter: start + duration stays before the next scene's first frame even when the float sum
            # lands one ulp past it (0.1 + 1.8 → 1.9000000000000001), so no frame shows both scenes.
            new = re.sub(r'data-duration="[^"]*"', f'data-duration="{frame_seconds(end - s0 - 1e-6)}"', new)
            if 'data-start=' not in new or 'data-duration=' not in new:
                raise Fail(f'У элемента {eid} нет data-start/data-duration')
            html = html.replace(tag, new)
        table[sid] = {'start': start, 'end': end, 'duration': round(end - start, 4)}
    def full(match):
        tag = match.group(0)
        return re.sub(r'data-duration="[^"]*"', f'data-duration="{total:.4f}"', tag)
    html = re.sub(r'<[^>]*data-fullspan="true"[^>]*>', full, html)
    html = re.sub(r'<div id="root"[^>]*>', full, html, count=1)
    block = ('<script id="obr-timing">window.T=' + json.dumps({'total': total, 'source': source, 'scenes': table, 'marks': marks})
             + ';</script>')
    html, count = re.subn(r'<script id="obr-timing">.*?</script>', block, html, flags=re.S)
    if count != 1:
        raise Fail('В index.html нужен ровно один <script id="obr-timing">…</script> до кода анимаций')
    index.write_text(html, encoding='utf-8')
    dump(d / 'broll' / 'timing-resolved.json', {'source': source, 'total': total, 'scenes': table, 'marks': marks})
    warnings, seg_starts, modes, chapters = [], None, None, None
    if (d / 'montage.json').is_file():
        segments = load(d / 'montage.json').get('segments') or []
        try:
            seg_starts = [round(s * 30) / 30 for s in resolve(d, segments)[0]]
            modes = [s.get('mode') for s in segments]
            chapters = [s.get('chapter') for s in segments]
            warnings = switch_warnings(seg_starts, modes, [v['start'] for v in table.values()])
        except Fail as e:
            warnings = ['montage.json не сверен со сценами: ' + str(e)]
            seg_starts = None
    pace = pace_report(table, total, seg_starts, modes, load(d / 'source' / 'study' / 'cuts.json', {}) or None, chapters)
    shown, pace['words_by_scene'] = content_warnings(html, table, seg_starts, modes, total)
    pace['warnings'] += shown + from_notes
    cuts = cuts_problem(d / 'broll', html)
    if cuts:
        pace['warnings'].append(cuts)
    dump(d / 'broll' / 'pace.json', dict(pace, timing_source=source))  # the prevoice critic reads it
    return {'timing_source': source, 'total': total, 'scenes': table, 'marks': marks, 'switch_warnings': warnings,
            'pace': pace, 'note': 'estimate — до голоса; после obr align запусти retime снова' if source == 'estimate'
            else 'по реальным словам голоса'}


SCENE_LONG_S = 3.5      # a B-roll scene longer than this must keep moving (owner 2026-10-04: pace of the donor)
SEGMENT_LONG_S = 6.0    # an S run longer than this flattens the montage (Nick: up to 5.5 s)
V_SEGMENT_LONG_S = 10.0  # Nick: a V run of several scenes lasts up to 9.5 s
A_SEGMENT_LONG_S = 4.0  # Nick: a full-frame face is a 1–3 s insert (the address before the CTA may be longer)
AVG_SEGMENT_MAX = 4.0   # Nick: a mode run lasts 2.1–3.9 s on average

# Nick canon (owner 2026-10-04): the graphics and their techniques, the montage and the shot changes of Nick
# Automates are fixed for the mode, whatever the donor. Boards and measurements of 9 Shorts: assets/nick-canon
# (scripts/make_nick_canon.py). The limits sit just outside the 9 videos, so each of them passes.
CANON = CODE / 'assets' / 'nick-canon'
CANON_AVG_SHOT_MAX = 3.0    # Nick: a cut every 1.6–2.6 s
CANON_SHARE = {'V': (0.22, 1.0, 'графика во весь кадр 24–63 % (медиана 45 %)'),
               'S': (0.0, 0.55, 'сплит 19–53 % (медиана 30 %)'),
               'A': (0.10, 0.35, 'лицо во весь кадр 11–31 % (медиана 24 %), вставками по 1–3 с')}


DIRECTOR_SCENE_LONG_S = 8.0  # pilot of the visual director (owner 2026-10-09): an event scene develops up to ~8 s
DIRECTOR_AVG_SHOT_MAX = 4.0  # Zhilnikov's 20 Shorts: a cut every 3.4 s on average


def director_job(d):
    """An order planned by the visual director (job.json → director, pilot 2026-10-09)."""
    try:
        return bool(json.loads((Path(d) / 'job.json').read_text(encoding='utf-8')).get('director'))
    except (OSError, ValueError):
        return False


def director_rounds(d, role):
    """Checks of this role in a director's order since job.json → director_since (the pilot copy keeps the log of
    the order it was copied from)."""
    since, n = str(load(d / 'job.json', {}).get('director_since') or ''), 0
    log = d / 'log.jsonl'
    for line in log.read_text(encoding='utf-8', errors='replace').splitlines() if log.is_file() else []:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        n += e.get('step') == 'review' and e.get('role') == role and str(e.get('at', '')) >= since
    return n


def director_overrides(slug):
    """A director's order keeps its event scenes and a slower cut; every other order keeps the Nick canon."""
    global SCENE_LONG_S, CANON_AVG_SHOT_MAX
    if isinstance(slug, str) and SLUG.fullmatch(slug) and director_job(JOBS / slug):
        SCENE_LONG_S, CANON_AVG_SHOT_MAX = DIRECTOR_SCENE_LONG_S, DIRECTOR_AVG_SHOT_MAX


def canon_files():
    return sorted(CANON.glob('board-*.jpg')) + [CANON / 'canon.json']


def canon_check(avg_shot, shares=None):
    """Montage against the Nick canon: how often the picture cuts and how the time splits between A, S and V."""
    out = []
    if avg_shot > CANON_AVG_SHOT_MAX:
        out.append(f'склейка в среднем раз в {avg_shot} с, у Ника — раз в 1,6–2,6 с (канон — не реже раза в '
                   f'{CANON_AVG_SHOT_MAX:.0f} с): дели сцены по мыслям и чаще меняй план')
    for m, (lo, hi, nick) in CANON_SHARE.items() if shares else ():
        v = shares.get(m, 0)
        if not lo <= v <= hi:
            out.append(f'{m} — {v:.0%} времени, канон {lo:.0%}–{hi:.0%} (у Ника {nick})')
    return out


TEXT_WORDS_MAX = 20   # words to read in one scene (donor q3DoYC8oUwk: 3–8 labels a scene; ours had 20–75)
HEADER_RUN_MAX = 2    # visible scenes in a row that show the same window header (ours: 12 in a row)
CHROME_CLASSES = {'ui-top', 'ui-user', 'ui-tabs', 'repo-kicker', 'ghcam'}  # header, demo user, tabs, GitHub page image


def scene_text(html, ids):
    """{scene id: (words to read outside the window chrome, shows a window header)}; each scene is cut from its tag
    to the next scene tag of the file (scenes are siblings in #root)."""
    from html.parser import HTMLParser

    class Count(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.skip, self.words, self.header = [], 0, 0, False

        def handle_starttag(self, tag, attrs):
            classes = set((dict(attrs).get('class') or '').split())
            self.header |= 'ui-top' in classes
            if tag in ('img', 'br', 'hr', 'input', 'meta', 'link', 'source', 'wbr'):
                return
            chrome = tag in ('script', 'style') or bool(classes & CHROME_CLASSES)
            self.stack.append(chrome)
            self.skip += chrome

        def handle_endtag(self, tag):
            if self.stack and tag not in ('img', 'br', 'hr', 'input', 'meta', 'link', 'source', 'wbr'):
                self.skip -= self.stack.pop()

        def handle_data(self, data):
            if not self.skip:
                self.words += len(re.findall(r'[A-Za-zА-Яа-яЁё0-9][\w./@:-]*', data))

    spots = sorted((m.start(), i) for i in ids for m in [re.search(r'<div[^>]*\bid="' + re.escape(i) + r'"', html)] if m)
    out = {}
    for k, (pos, sid) in enumerate(spots):
        end = spots[k + 1][0] if k + 1 < len(spots) else html.find('<script', pos)
        count = Count()
        count.feed(html[pos:end if end > pos else len(html)])
        out[sid] = (count.words, count.header)
    return out


def content_warnings(html, table, seg_starts=None, modes=None, total=None):
    """Show, don't tell (owner 2026-10-05, after comparing q3DoYC8oUwk with its donor): too much text to read in a
    scene, and the same window header in scene after scene. Scenes hidden under the full-screen presenter are skipped."""
    hidden = []
    if seg_starts and modes:
        ends = list(seg_starts[1:]) + [total]
        hidden = [(a, b) for m, a, b in zip(modes, seg_starts, ends) if m == 'A']
    text = scene_text(html, list(table))
    visible = [sid for sid, v in sorted(table.items(), key=lambda kv: kv[1]['start'])
               if not any(a - .02 <= v['start'] and v['end'] <= b + .02 for a, b in hidden)]
    out, heavy, run = [], [], []
    for sid in visible + [None]:
        words, header = text.get(sid, (0, False)) if sid else (0, False)
        if sid and words > TEXT_WORDS_MAX:
            heavy.append(f'{sid} {words}')
        if header:
            run.append(sid)
            continue
        if len(run) > HEADER_RUN_MAX:
            out.append(f'шапка окна (ui-top) в {len(run)} сценах подряд ({", ".join(run)}): сцены сливаются в одну — '
                       'оставь шапку в первой сцене демонстрации, дальше крупно сам предмет (поле, строка, таблица, код)')
        run = []
    if heavy:
        out.append(f'много текста для чтения (слов, предел {TEXT_WORDS_MAX}): {", ".join(heavy)} — показывай, а не объясняй: '
                   'метка на элементе (UI.ring + UI.flag, 2–4 слова) вместо фразы в окне')
    return out, {sid: text[sid][0] for sid in text}


def pace_report(table, total, seg_starts=None, modes=None, donor=None, chapters=None):
    """Pace of the B-roll scenes and the montage segments against the Nick canon and the donor (owner 2026-10-04)."""
    durations = {sid: v['duration'] for sid, v in table.items()}
    out = {'scenes': len(durations), 'avg_scene_s': round(sum(durations.values()) / max(1, len(durations)), 2),
           'warnings': [f'сцена {sid} {t:.1f} с — длиннее {SCENE_LONG_S} с: раздели её или держи непрерывное действие '
                        '(печать, появление строк, счётчик, курсор) до конца' for sid, t in durations.items() if t > SCENE_LONG_S]}
    # A cut is a new scene of the B-roll or a mode switch: the same thing obr qa measures on the final.
    starts = {round(v['start'], 2) for v in table.values() if 'start' in v}
    shares = None
    if seg_starts and modes:
        ends = seg_starts[1:] + [total]
        segs = [(m, round(b - a, 2)) for m, a, b in zip(modes, seg_starts, ends)]
        out.update(segments=len(segs), avg_segment_s=round(total / max(1, len(segs)), 2),
                   mode_seconds={m: round(sum(t for x, t in segs if x == m), 2) for m in 'SVA'})
        last = chapters[-1] if chapters else None
        for i, (m, t) in enumerate(segs):
            limit = {'V': V_SEGMENT_LONG_S, 'A': A_SEGMENT_LONG_S}.get(m, SEGMENT_LONG_S)
            if m == 'A' and chapters and chapters[i] == last:
                limit = SEGMENT_LONG_S  # the address in the CTA chapter
            if t > limit:
                out['warnings'].append(f'сегмент {i} ({m}) {t:.1f} с — длиннее {limit:.0f} с: смени план раньше '
                                       '(V — продукт, заставка, цифра во весь кадр; A — короткая вставка на выводе)')
        if out['avg_segment_s'] > AVG_SEGMENT_MAX:
            out['warnings'].append(f'режим меняется в среднем раз в {out["avg_segment_s"]} с, у Ника — раз в 2,1–3,9 с')
        shares = out['mode_share'] = {m: round(out['mode_seconds'][m] / total, 2) for m in 'SVA'}
        starts |= {round(s, 2) for s in seg_starts}
    out['cuts'] = len([s for s in starts if 0 < s < total])
    out['avg_shot_s'] = round(total / (out['cuts'] + 1), 2)
    out['warnings'] += canon_check(out['avg_shot_s'], shares)
    if donor:
        out['donor'] = {'shots': len(donor.get('shots') or []), 'avg_shot_s': donor.get('avg_shot_s')}
        if out['avg_shot_s'] > 1.5 * (donor.get('avg_shot_s') or 99):
            out['warnings'].append(f'склейка у нас в среднем раз в {out["avg_shot_s"]} с, у донора — раз в '
                                   f'{donor["avg_shot_s"]} с: монтаж медленнее донора')
    return out


def cmd_hf(a):
    d = jobdir(a.slug)
    # Old library cards still mention validate. Run the supported lint in the same call.
    requested = list(a.args)
    args = ['lint', *requested[1:]] if requested[:1] == ['validate'] else requested
    if not args or (args[0] not in HF_ALLOWED and args not in (['--help'], ['-h'])):
        raise Fail('Разрешённые подкоманды hyperframes: ' + ', '.join(sorted(HF_ALLOWED)) +
                   '. Рендер B-roll — obr broll-render, финала — obr render.')
    # Keep the normalized command local: callers may reuse their argparse Namespace.
    import copy
    a = copy.copy(a)
    a.args = args
    cwd = inside(d, a.dir)
    for arg in a.args[1:]:
        # Output and input paths of the CLI (-o ../review/storyboard) stay inside the order; https links pass.
        value = arg.split('=', 1)[1] if arg.startswith('-') and '=' in arg else arg
        if value.startswith(('https://', 'http://')) or ('/' not in value and not value.startswith('.')):
            continue
        inside(d, cwd / value)
    log = d / 'logs' / f'hf-{a.args[0]}-{int(time.time())}.log'
    env = media_env()
    if a.args[0] in ('snapshot', 'diagnose') and not any(x in a.args for x in ('--help', '-h')):
        import preview_check
        preflight = preview_check.check(cwd, d / 'logs/preview-preflight.json')
        if not preflight['ok']:
            return dict(preflight, phase='javascript-preflight',
                        error='Исправь JavaScript или отсутствующие зависимости до получения кадров.')
        state_path = d / 'logs/preview-attempts.json'
        state = load(state_path, {})
        attempt = int(state.get('attempts', 0)) + (a.args[0] == 'snapshot')
        dump(state_path, {'attempts': attempt})
        if a.args[0] == 'diagnose' or attempt >= 3:
            diagnostic = subprocess.run(['/opt/video-factory/venv/bin/python', str(CODE / 'tools/preview_check.py'),
                                         str(cwd)], capture_output=True, text=True, timeout=60, cwd=str(CODE),
                                        env=dict(env, PLAYWRIGHT_BROWSERS_PATH='/var/lib/video-factory/browsers'))
            try:
                diagnosis = json.loads(diagnostic.stdout)
            except ValueError:
                diagnosis = {'ok': False, 'error': (diagnostic.stderr or diagnostic.stdout)[-1500:]}
            dump(d / 'logs/preview-diagnosis.json', diagnosis)
            if a.args[0] == 'diagnose' or not diagnosis.get('ok'):
                return dict(diagnosis, phase='runtime-diagnosis',
                            **({'error': 'Диагностика выявила причину ошибки; исправь её перед следующим snapshot.'}
                               if not diagnosis.get('ok') else {}))
    code, tail = run(['npx', '--yes', 'hyperframes@' + hf_version(d)] + a.args, cwd, a.timeout, log, env)
    return {'ok': code == 0, 'exit_code': code, 'log': str(log), 'tail': tail,
            **({'requested_command': requested[0], 'command': args[0]} if requested != args else {}),
            **({'error': f'HyperFrames {a.args[0]} завершился с кодом {code}; журнал {log}'} if code else {})}


def cmd_broll_render(a):
    d = jobdir(a.slug)
    import scene_plan
    scene_plan.require(sys.modules[__name__], d, assets=True, timing=True, complete=True)
    free_space()
    broll = d / 'broll'
    cuts = cuts_problem(broll, (broll / 'index.html').read_text(encoding='utf-8'))
    if cuts:
        raise Fail(cuts)
    renders = broll / 'renders'
    renders.mkdir(exist_ok=True)
    partial = renders / 'broll.partial.mp4'
    if partial.exists():
        partial.unlink()
    started = time.monotonic()
    checked(['npx', '--yes', 'hyperframes@' + hf_version(d), 'render', '--output', str(partial), '--fps', '30',
             '--workers', '4', '--quality', 'delivery'], broll, 3000, d / 'logs' / 'broll-render.log', what='HyperFrames render')
    info = video_info(partial)
    if (info['width'], info['height']) != (1080, 1920) or abs(info['fps'] - 30) > .01:
        raise Fail(f'B-roll должен быть 1080x1920/30, получено {info}')
    words, duration = timed_words(d)
    if duration is not None and info['frames'] < math.ceil(duration * 30 - 1e-6):
        raise Fail(f'B-roll короче голоса: {info["frames"]} кадров < {math.ceil(duration * 30)}; запусти obr retime')
    os.replace(partial, renders / 'broll.mp4')
    record = {'sha256': sha(renders / 'broll.mp4'), 'index_sha256': sha(broll / 'index.html'), **info,
              'rendered_at': now(), 'seconds': round(time.monotonic() - started, 1),
              'voice_bound': duration is not None}
    dump(broll / 'render.json', record)
    event(d, 'broll-render', seconds=record['seconds'])
    return record


# ---------- sound effects (frozen Pixabay pack, owner-approved 2026-10-01) ----------

def resolve_sfx(d):
    """broll/sfx.json → absolute, level-normalized cues on the voice clock (or None if the order has no SFX)."""
    path = d / 'broll' / 'sfx.json'
    if not path.is_file():
        return None
    pack = load(SFX_PACK)['sounds']
    cues = load(path).get('cues') or []
    timing = load(d / 'broll' / 'timing-resolved.json', {})
    if timing.get('source') != 'alignment':
        raise Fail('Звуки ставятся по реальному голосу: сначала obr align и obr retime')
    total, scenes = timing['total'], timing['scenes']
    words, _ = timed_words(d)
    out, counts = [], {}
    for i, c in enumerate(cues):
        name = c.get('sound')
        if banned_sfx(name):
            continue
        if name not in pack:
            raise Fail(f'Звук {i}: «{name}» нет в пакете ({", ".join(sorted(pack))})')
        s = pack[name]
        if 'scene' in c:
            if c['scene'] not in scenes:
                raise Fail(f'Звук {i}: сцены {c["scene"]} нет в timing-resolved.json')
            t = scenes[c['scene']]['start'] + float(c.get('at', 0))
        elif 'mark' in c:
            marks = timing.get('marks') or {}
            if c['mark'] not in marks:
                raise Fail(f'Звук {i}: метки {c["mark"]} нет в timing-resolved.json (marks сцены в timing.json)')
            t = marks[c['mark']] + float(c.get('at', 0))
        elif 'anchor' in c:
            hits = [first for first, _ in phrase_hits(words, c['anchor'])]
            nth = int(c.get('nth', 1))
            if len(hits) < nth:
                raise Fail(f'Звук {i}: фраза «{c["anchor"]}» (#{nth}) не найдена в голосе')
            t = float(words[hits[nth - 1]]['start']) + float(c.get('at', 0))
        elif 'time' in c:
            t = float(c['time'])
        else:
            raise Fail(f'Звук {i}: нужен scene(+at), mark(+at), anchor(+at) или time')
        t -= float(s.get('lead', 0))
        gain = float(c.get('gain_db', 0))
        if not -8 <= gain <= 6:
            raise Fail(f'Звук {i}: gain_db в пределах −8…+6')
        entry = float(s.get('in', 0))  # entry point inside the file (e.g. the build-up of a riser)
        trim = min(float(c.get('trim', s.get('trim', s['duration'] - entry))), s['duration'] - entry)
        if trim < 0.1:
            raise Fail(f'Звук {i}: trim ≥ 0,1 с')
        if not 0 <= t < total - 0.05:
            if -0.3 < t < 0:
                t = 0.0
            else:
                raise Fail(f'Звук {i}: время {t:.2f} с вне ролика 0…{total:.2f}')
        counts[name] = counts.get(name, 0) + 1
        # Loudness-based level (EBU R128 momentary), capped so the sound never peaks above −3 dBFS.
        level = min(s['target_m'] - s['m_max'] + gain, -3 - s['true_peak'])
        out.append({'n': i, 'sound': name, 'file': s['file'], 'start': round(t, 3), 'trim': round(trim, 3),
                    'offset': round(entry, 3),
                    'gain_db': round(level, 2), 'expected_lufs_m': round(s['m_max'] + level, 1),
                    'why': c.get('why', ''), 'scene': c.get('scene')})
    out.sort(key=lambda c: c['start'])
    # Under the full-screen presenter (A) there are no B-roll sounds except transitions and the props pop
    # (owner's rule). Before 2026-10-05 only the content critic caught a tail running into A — after a full
    # assemble, render and QA (order q3DoYC8oUwk: ping and sparkle, one more round).
    segments = load(d / 'montage.json', {}).get('segments') or []
    if segments:
        bounds = list(resolve(d, segments)[0]) + [total]
        for c in out:
            if c['sound'].startswith(('whoosh', 'impact', 'riser')):
                continue
            end = c['start'] + c['trim']
            for i, seg in enumerate(segments):
                a0, a1 = bounds[i], bounds[i + 1]
                if seg.get('mode') != 'A':
                    continue
                if c['start'] < a0 - 0.02 and end > a0 + 0.05:
                    raise Fail(f'Звук {c["n"]} «{c["sound"]}» ({c["start"]:.2f}–{end:.2f} с) заходит хвостом под полноэкранного '
                               f'ведущего (A с {a0:.2f} с): поставь ему "trim": {max(0.1, a0 - c["start"] - 0.03):.2f} '
                               'или перенеси звук')
                if a0 - 0.02 <= c['start'] < a1 and not c['sound'].startswith('pop'):
                    raise Fail(f'Звук {c["n"]} «{c["sound"]}» на {c["start"]:.2f} с — под полноэкранным ведущим (A {a0:.2f}–'
                               f'{a1:.2f} с): там звуков B-roll нет, кроме переходов и pop на props')
    for name, n in counts.items():
        if n > pack[name].get('max_per_video', 99):
            raise Fail(f'«{name}» не чаще {pack[name]["max_per_video"]} раз за ролик (сейчас {n})')
    for a, b in zip(out, out[1:]):
        if b['start'] - a['start'] < 0.15 and not {a['sound'], b['sound']} & {'riser', 'whoosh-cinematic'}:
            raise Fail(f'Звуки {a["n"]} и {b["n"]} начинаются ближе 0,15 с — слипнутся')
    warnings = []
    for k in range(len(out)):
        window = [c for c in out if out[k]['start'] <= c['start'] < out[k]['start'] + 10]
        if len(window) > 7:
            warnings.append(f'Плотно: {len(window)} звуков за 10 с с {out[k]["start"]:.1f} с — оставь значимые события')
            break
    for k in range(len(out) - 3):
        if len({c['sound'] for c in out[k:k + 4]}) == 1:
            warnings.append(f'«{out[k]["sound"]}» 4 раза подряд с {out[k]["start"]:.1f} с — однообразно')
            break
    for c in out:
        if c['sound'] == 'riser' and not any(x['sound'].startswith('impact') and abs(x['start'] - (c['start'] + c['trim'])) < .35 for x in out):
            warnings.append(f'riser на {c["start"]:.1f} с не заканчивается ударом impact-bass')
    result = {'cues': out, 'count': len(out), 'per_10s': round(len(out) / total * 10, 1), 'warnings': warnings,
              'sfx_json_sha256': sha(path)}
    dump(d / 'broll' / 'sfx-resolved.json', result)
    return result


def cmd_sfx(a):
    d = jobdir(a.slug)
    result = resolve_sfx(d)
    if result is None:
        raise Fail('Нет broll/sfx.json')
    brief = [f'{c["start"]:7.2f}  {c["sound"]:<16} ≈{c["expected_lufs_m"]} LUFS  {c["why"][:60]}' for c in result['cues']]
    return {'count': result['count'], 'per_10s': result['per_10s'], 'warnings': result['warnings'], 'cues': brief,
            'note': 'Сведение и проверка маскировки речи — в obr assemble'}


def resolve_music(d):
    """broll/music.json → the music bed plan (or None). Owner's request 2026-10-02 (Mozg Short tVGMNT6CMS0):
    a quiet bed under the voice with a «drop» on one key cut — before it the bed is quieter and low-passed,
    from it the full band (bass) comes in."""
    path = d / 'broll' / 'music.json'
    if not path.is_file():
        return None
    spec = load(path)
    tracks = load(MUSIC_PACK, {'tracks': {}}).get('tracks') or {}
    name = spec.get('track')
    if name not in tracks:
        raise Fail(f'Музыка: трека «{name}» нет в пакете ({", ".join(sorted(tracks)) or "пакет пуст"})')
    track = tracks[name]
    gain = float(spec.get('gain_db', 0))
    if not -6 <= gain <= 4:
        raise Fail('Музыка: gain_db в пределах −6…+4')
    # Frozen in job.json at init: orders made before 2026-10-05 keep their sound (their gain_db already holds −5).
    voice_offset = float((job_profile(d).get('music') or {}).get('voice_offset_db', 0.0))
    drop, how = None, spec.get('drop')
    if how and track.get('drop') is False:
        raise Fail(f'Музыка: у «{name}» дропа нет (владелец выбрал вариант без дропа) — убери drop из music.json')
    if how:
        if 'segment' in how:
            segments = load(d / 'montage.json').get('segments') or []
            i = int(how['segment'])
            if not 0 < i < len(segments):
                raise Fail('Музыка: drop.segment — номер сегмента montage.json, не первый')
            starts, _, source = resolve(d, segments)
            if source != 'alignment':
                raise Fail('Музыка сводится по реальному голосу: сначала obr align')
            drop = starts[i]
        elif 'mark' in how:
            marks = load(d / 'broll' / 'timing-resolved.json', {}).get('marks') or {}
            if how['mark'] not in marks:
                raise Fail('Музыка: метки ' + str(how['mark']) + ' нет в timing-resolved.json')
            drop = marks[how['mark']]
        else:
            raise Fail('Музыка: drop — {"segment": номер} или {"mark": id}')
    return {'track': name, 'file': track['file'], 'sha256': track['sha256'], 'gain_db': gain,
            'start': float(track.get('start') or 0), 'loop_end': float(track.get('loop_end') or track['duration']),
            'level_db': round(MUSIC_TARGET_LUFS - track['integrated_lufs'] + float(track.get('bed_offset_db', 0)) + gain
                              + voice_offset, 2), 'drop': drop,
            'voice_offset_db': voice_offset, 'bed_offset_db': float(track.get('bed_offset_db', 0)),
            'under_voice_lu': float(track.get('under_voice_lu', MUSIC_UNDER_VOICE_LU)), 'music_json_sha256': sha(path)}


def momentary(path):
    """EBU R128 momentary loudness every 100 ms: [(t, LUFS)]."""
    err = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path), '-af', 'ebur128=framelog=info',
                          '-f', 'null', '-'], capture_output=True, text=True, timeout=600).stderr
    return [(float(t), float(m)) for t, m in re.findall(r't:\s*([\d.]+)\s+TARGET:[^M]*M:\s*(-?[\d.]+)', err)]


def music_masking(voice_m, music_m, under=MUSIC_UNDER_VOICE_LU):
    """The bed must never fight the voice: during speech at least `under` LU below it (median over each second;
    the track's own rule, MUSIC_UNDER_VOICE_LU by default), in pauses not louder than MUSIC_PAUSE_MAX_LUFS."""
    rows, failures = [], []
    seconds = int(max((t for t, _ in voice_m), default=0))
    for s in range(seconds + 1):
        vv = sorted(m for t, m in voice_m if s < t <= s + 1 and m > -70)
        mm = sorted(m for t, m in music_m if s < t <= s + 1)
        if not mm:
            continue
        vm, mmax = (vv[len(vv) // 2] if vv else -120.0), mm[-1]
        speech = vm > -35
        row = {'second': s, 'voice_db': round(vm, 1), 'music_db': round(mmax, 1), 'speech': speech}
        if (speech and mmax > vm - under) or (not speech and mmax > MUSIC_PAUSE_MAX_LUFS):
            row['problem'] = 'музыка забивает речь' if speech else 'музыка слишком громкая в паузе'
            failures.append(row)
        rows.append(row)
    return rows, failures


# HyperFrames re-encodes the mixed AAC a second time and, when that encode overshoots −1 dBTP, turns the whole
# track down until it passes. Order net-20261028-creator-gamma (27.10): a master peaking at −1.7 dBTP gave a
# +2.6 dBTP glitch at 0.25 s, the whole video lost 9 dB (−24.6 LUFS) and failed audio QA. A 0.75 ceiling (was 0.84)
# keeps the loudness (−14.4 LUFS both ways) and the glitch away; restore_hf_audio covers the rest.
MIX_LIMIT = 0.75
HF_AUDIO_DROP_DB = 1.5


def mix_sfx(d, assets, total_s, lead=0.0):
    """voice-master + ducked SFX bus + ducked music bed → narration-master.wav; returns (sfx, music) reports.
    lead (2026-11-24, owner: the voice ~0.3 s after the first frame and the music): voice-master.wav already starts with
    `lead` seconds of silence; the SFX cues and the music drop move with the voice, the bed itself runs from 0."""
    sfx = resolve_sfx(d)
    music = resolve_music(d)
    if lead and sfx and sfx.get('cues'):
        sfx = dict(sfx, cues=[dict(c, start=round(c['start'] + lead, 3)) for c in sfx['cues']])
    if lead and music and music.get('drop') is not None:
        music = dict(music, drop=round(music['drop'] + lead, 3))
    voice = assets / 'voice-master.wav'
    for stale in ('sfx-bus.wav', 'sfx-ducked.wav', 'music-bus.wav', 'music-ducked.wav'):
        (assets / stale).unlink(missing_ok=True)
    if (not sfx or not sfx['cues']) and not music:
        shutil.copyfile(voice, assets / 'narration-master.wav')
        return None, None
    buses = []
    if sfx and sfx['cues']:
        build_sfx_bus(sfx, assets, total_s)
        buses.append(('sfx', 'sidechaincompress=threshold=0.1:ratio=2:attack=10:release=250'))
    if music:
        build_music_bus(music, assets, total_s, fade_in=0.1 if lead else 0.4)
        buses.append(('music', MUSIC_DUCK))
    n = len(buses)
    graph = f'[0:a]asplit={n + 1}[v]' + ''.join(f'[sc{k}]' for k in range(n)) + ';'
    for k, (_, comp) in enumerate(buses):
        graph += f'[{k + 1}:a][sc{k}]{comp}[d{k}];[d{k}]asplit=2[m{k}][o{k}];'
    graph += '[v]' + ''.join(f'[m{k}]' for k in range(n)) + f'amix=inputs={n + 1}:normalize=0:duration=first,alimiter=limit={MIX_LIMIT}:level=false[out]'
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-i', str(voice)]
    for name, _ in buses:
        cmd += ['-i', str(assets / f'{name}-bus.wav')]
    cmd += ['-filter_complex', graph, '-map', '[out]', '-ar', '48000', '-ac', '2', '-y', str(assets / 'narration-master.wav')]
    for k, (name, _) in enumerate(buses):
        cmd += ['-map', f'[o{k}]', '-ar', '48000', '-ac', '2', '-y', str(assets / f'{name}-ducked.wav')]
    subprocess.run(cmd, check=True, timeout=600)
    voice_m = momentary(voice)
    sfx_report = sfx_masking(d, sfx, voice_m, momentary(assets / 'sfx-ducked.wav'), assets) if sfx and sfx['cues'] else None
    music_report = None
    if music:
        under = music['under_voice_lu']
        rows, failures = music_masking(voice_m, momentary(assets / 'music-ducked.wav'), under)
        speech_rule = (f'минимум на {under:g} LU тише голоса' if under >= 0 else
                       f'не громче голоса больше чем на {-under:g} LU (громкость трека выбрал владелец)')
        music_report = dict(music, rows=rows, masking_failures=failures, bus_sha256=sha(assets / 'music-bus.wav'),
                            rule=f'кратковременная громкость (EBU R128 M): во время речи музыка {speech_rule}, '
                                 f'в паузе не громче {MUSIC_PAUSE_MAX_LUFS} LUFS')
        if failures:
            # The bed is ducked by the voice, so lowering it by X dB lowers every second by X dB: the level that
            # clears the loudest failure is known now (order q3DoYC8oUwk needed three assembles: 0 → −3 → −5).
            excess = max(r['music_db'] - (r['voice_db'] - under) if r['speech'] else
                         r['music_db'] - MUSIC_PAUSE_MAX_LUFS for r in failures)
            music_report['suggested_gain_db'] = round(music['gain_db'] - math.ceil(excess + 0.3), 1)
            dump(d / 'final' / 'music-masking.json', music_report)
            raise Fail('Музыка мешает речи: ' + '; '.join(f'{r["second"]}–{r["second"] + 1} с — {r["problem"]} '
                       f'(музыка {r["music_db"]}, голос {r["voice_db"]} LUFS)' for r in failures[:6])
                       + f'. Хватит gain_db {music_report["suggested_gain_db"]} (сейчас {music["gain_db"]}).')
    return sfx_report, music_report


def build_music_bus(music, assets, total_s, fade_in=0.4):
    """The bed looped/trimmed to the video, levelled to the pack target, faded in/out; before the drop it is
    quieter and low-passed, from the drop the full band comes in."""
    src = MUSIC_DIR / music['file']
    if sha(src) != music['sha256']:
        raise Fail('Файл музыкального пакета изменился: ' + music['file'])
    # From the pack's start point up to the loop end (before any fade-out tail), then looped for videos longer
    # than the bed.
    start, loop = music['start'], music['loop_end']
    af = [f'atrim=start={start:.3f}:end={loop:.3f}', 'asetpts=PTS-STARTPTS', 'aresample=48000',
          f'aloop=loop=-1:size={int((loop - start) * 48000)}',
          f'atrim=duration={total_s:.3f}', 'asetpts=PTS-STARTPTS', f'volume={music["level_db"]:.2f}dB']
    if music['drop'] is not None:
        drop = music['drop']
        af += [f"lowpass=f={MUSIC_PREDROP_LOWPASS}:enable='lt(t,{drop:.3f})'",
               f"volume={MUSIC_PREDROP_DB}dB:enable='lt(t,{drop:.3f})'"]
    fade = min(1.2, total_s / 4)
    af += [f'afade=t=in:st=0:d={fade_in:g}', f'afade=t=out:st={total_s - fade:.3f}:d={fade:.3f}',
           'aresample=48000', 'aformat=sample_fmts=fltp:channel_layouts=stereo', f'apad=whole_dur={total_s:.3f}']
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(src), '-af', ','.join(af),
                    '-t', f'{total_s:.3f}', '-ar', '48000', '-ac', '2', '-y', str(assets / 'music-bus.wav')], check=True, timeout=600)
    check_bus(assets / 'music-bus.wav', total_s, 'Музыкальная подложка')


def build_sfx_bus(sfx, assets, total_s):
    pack = load(SFX_PACK)['sounds']
    inputs, parts = [], []
    for k, c in enumerate(sfx['cues']):
        src = SFX_DIR / c['file']
        if sha(src) != pack[c['sound']]['sha256']:
            raise Fail('Файл пакета звуков изменился: ' + c['file'])
        inputs += ['-i', str(src)]
        fade = min(0.15, c['trim'] / 3)
        sound = (f'[{k}:a]atrim=start={c["offset"]:.3f}:duration={c["trim"]:.3f},asetpts=PTS-STARTPTS,'
                 f'afade=t=out:st={c["trim"] - fade:.3f}:d={fade:.3f},volume={c["gain_db"]:.2f}dB,'
                 f'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo')
        # The silence before the cue is generated and concatenated, not adelay: after atrim from an entry point
        # inside the file (whoosh-cinematic, riser) FFmpeg 6.1 adelay sometimes shifted timestamps instead of
        # writing silence (it depends on filter scheduling). As the first cue of a video that cut the whole bus
        # off at its start, so every later sound was silent; alone it moved the sound to 0 s.
        lead = int(round(c['start'] * 1000)) * 48  # whole milliseconds at 48 kHz, as adelay placed them
        if lead:
            parts += [f'anullsrc=r=48000:cl=stereo,atrim=end_sample={lead},aformat=sample_fmts=fltp:channel_layouts=stereo[z{k}]',
                      f'{sound}[s{k}]', f'[z{k}][s{k}]concat=n=2:v=0:a=1[c{k}]']
        else:
            parts.append(f'{sound}[c{k}]')
    n = len(sfx['cues'])
    mix = (''.join(f'[c{k}]' for k in range(n)) + f'amix=inputs={n}:normalize=0:duration=longest') if n > 1 else '[c0]anull'
    graph = ';'.join(parts) + ';' + mix + f',apad=whole_dur={total_s:.3f},atrim=duration={total_s:.3f}[bus]'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', *inputs, '-filter_complex', graph, '-map', '[bus]',
                    '-ar', '48000', '-ac', '2', '-y', str(assets / 'sfx-bus.wav')], check=True, timeout=600)
    check_bus(assets / 'sfx-bus.wav', total_s, 'Шина звуков')


def check_bus(path, total_s, what):
    """A bus shorter than the video silently drops every sound after its end: refuse it."""
    seconds = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                    str(path)], capture_output=True, text=True, check=True, timeout=120).stdout)
    if abs(seconds - total_s) > 0.05:
        raise Fail(f'{what} {seconds:.2f} с вместо {total_s:.2f} с — сведение оборвалось, звуки после обрыва пропали бы')


def sfx_masking(d, sfx, voice_m, sfx_m, assets):
    """Owner-approved SFX check (2026-10-01): during speech every sound ≥ 4 LU under the voice, in pauses ≤ −18 LUFS."""
    n = len(sfx['cues'])
    rows, failures = [], []
    for c in sfx['cues']:
        lo, hi = c['start'], c['start'] + max(min(c['trim'], 3.0), 0.4) + 0.4
        sv = [m for t, m in sfx_m if lo < t <= hi]
        vv = sorted(m for t, m in voice_m if lo < t <= hi and m > -70)
        sm = max(sv) if sv else -120.0
        vm = vv[len(vv) // 2] if vv else -120.0
        speech = vm > -35
        row = {'n': c['n'], 'sound': c['sound'], 'start': c['start'], 'voice_db': round(vm, 1), 'sfx_db': round(sm, 1),
               'speech': speech}
        if (speech and sm > vm - 4) or (not speech and sm > -18):
            row['problem'] = 'звук забивает речь' if speech else 'слишком громко в паузе'
            failures.append(row)
        rows.append(row)
    report = {'cues': n, 'per_10s': sfx['per_10s'], 'warnings': sfx['warnings'], 'masking_failures': failures,
              'rows': rows, 'rule': 'кратковременная громкость (EBU R128 M): во время речи звук минимум на 4 LU тише голоса '
                                    '(цель пакета ≈ 8 LU); в паузе не громче −18 LUFS',
              'bus_sha256': sha(assets / 'sfx-bus.wav'), 'sfx_json_sha256': sfx['sfx_json_sha256']}
    if failures:
        dump(d / 'final' / 'sfx-masking.json', report)
        raise Fail('Звуки мешают речи: ' + '; '.join(f'#{r["n"]} {r["sound"]} {r["start"]:.2f} с — {r["problem"]} '
                   f'(звук {r["sfx_db"]}, голос {r["voice_db"]} LUFS)' for r in failures) + '. Снизь gain_db или перенеси.')
    return report


# ---------- independent critics ----------

REVIEW_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['review_role', 'binding', 'decision', 'issues', 'limitations', 'summary'],
    'properties': {
        'review_role': {'type': 'string'}, 'binding': {'type': 'string'},
        'decision': {'type': 'string', 'enum': ['PASS', 'REVISE']},
        'issues': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['where', 'problem', 'fix', 'severity'],
            'properties': {'where': {'type': 'string'}, 'problem': {'type': 'string'}, 'fix': {'type': 'string'},
                           'severity': {'type': 'string', 'enum': ['blocker', 'major', 'minor']}}}},
        'limitations': {'type': 'array', 'items': {'type': 'string'}},
        'scores': {'anyOf': [{'type': 'null'}, {
            'type': 'object', 'additionalProperties': False,
            'required': ['clarity', 'real_material', 'variety', 'donor_parity', 'weakest'],
            'properties': {k: {'type': 'integer', 'enum': [1, 2, 3, 4, 5]} for k in ('clarity', 'real_material', 'variety', 'donor_parity')}
                          | {'weakest': {'type': 'string'}}}]},
        'summary': {'type': 'string'}}}
REVIEW_SCHEMA['required'].append('scores')
# Quality floor (owner 2026-10-05): the critics used to check rules only, and a storyboard that broke none passed even
# when it was plainly weaker than the donor. prevoice and visual also score the picture; below the floor → REVISE.
SCORE_FLOOR = 3
SCORE_NAMES = {'clarity': 'понятно за секунду без чтения', 'real_material': 'настоящий материал вместо нарисованного',
               'variety': 'разнообразие композиции и движения', 'donor_parity': 'не слабее донора и канона'}
# The scriptwriter's text (owner 2026-10-07) is scored on its own, before any B-roll is made for it.
TEXT_SCORE_NAMES = {'hook': 'крючок: конкретный байт, который держит факт', 'fidelity': 'правда: факты из источников, без выдумки и непонятных вставок из донора',
                    'speech': 'живая русская речь на слух, без оговорок', 'drive': 'энергия и удержание: каждая фраза двигает рассказ'}
ROLE_SCORES = {'prevoice': SCORE_NAMES, 'visual': SCORE_NAMES, 'broll': SCORE_NAMES, 'script': TEXT_SCORE_NAMES}


def review_schema(role, scenes=None):
    """The answer schema of one role: its own score names (none for content)."""
    schema = json.loads(json.dumps(REVIEW_SCHEMA))
    names = ROLE_SCORES.get(role)
    if names:
        scores = schema['properties']['scores']['anyOf'][1]
        scores['required'] = [*names, 'weakest']
        scores['properties'] = {k: {'type': 'integer', 'enum': [1, 2, 3, 4, 5]} for k in names} | {'weakest': {'type': 'string'}}
    import review_flow
    if role in review_flow.VISUAL_ROLES:
        schema['required'].append('coverage')
        schema['properties']['coverage'] = review_flow.coverage_schema()
        if scenes is not None:
            row = schema['properties']['coverage']['items']
            row['required'].remove('scene')
            del row['properties']['scene']
            schema['properties']['coverage'] = {'type': 'object', 'additionalProperties': False,
                                                'required': list(scenes), 'properties': {s: row for s in scenes}}
        issue = schema['properties']['issues']['items']
        issue['required'] += ['scenes', 'check']
        issue['properties'].update(scenes={'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
                                   check={'type': 'string', 'enum': list(review_flow.CHECKS)})
        if scenes is not None:
            issue['properties']['scenes']['items']['enum'] = list(scenes)
    return schema


def role_config(role):
    """Model and effort of the producer or the critic (owner 2026-10-04: the mode runs only on Codex, GPT models)."""
    import codex_run
    cfg = codex_run.engine()[role]
    if cfg.get('engine') != 'gpt' or not str(cfg.get('model', '')).startswith('gpt-'):
        raise Fail(f'engine.json: {role} работает только на GPT через Codex режима')
    return {'engine': 'gpt', 'model': cfg['model'], 'effort': cfg['effort']}


def producer_config():
    return role_config('producer')


def critic_config(d=None):
    """Owner 2026-10-19: an order with a Claude engine profile (job.json → engine_profile) has its critic on Claude too."""
    if d is not None:
        import claude_run
        claude = claude_run.pick(d, 'critic')
        if claude:
            return claude
        import codex_run
        forced = codex_run.forced(d)   # 2026-11-17: job.json → gpt_override
        if forced:
            return {'engine': 'gpt', 'model': forced[0], 'effort': forced[1]}
    return role_config('critic')


def review_rounds(d, role):
    """Earlier checks of this role in the order (log.jsonl)."""
    log, n = d / 'log.jsonl', 0
    if log.is_file():
        for line in log.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            n += e.get('step') == 'review' and e.get('role') == role
    return n


def critic(d, role, files, binding, note=''):
    import scene_plan
    plan_binding = None
    if role in ('prevoice', 'broll', 'visual') and scene_plan.enabled(sys.modules[__name__], d):
        intent = scene_plan.require(sys.modules[__name__], d, assets=True, timing=True, complete=True)
        files = [*files, d / scene_plan.REL]
        plan_binding = scene_plan.binding(sys.modules[__name__], d, intent)
    target = d / 'reviews' / (role + '.json')
    previous = load(target, {})
    from review_support import previous_issues
    import review_flow
    history = previous_issues(d, role, exclude=(role, binding))
    contract = review_flow.policy_hash()
    context = digest({'rules': sha(CRITIC_SCRIPT_RULES if role == 'script' and CRITIC_SCRIPT_RULES.is_file() else CRITIC_RULES), 'contract': contract, 'history': history, 'scene_plan': plan_binding})
    if previous.get('binding') == binding:
        if previous.get('decision') == 'REVISE' and previous.get('contract') == contract and previous.get('scene_plan_binding') == plan_binding:
            raise Fail('Этот же материал уже получил REVISE; сначала исправь замечания, повторная проверка без изменений запрещена')
        if previous.get('review_context') == context:
            return previous
    missing = [str(f) for f in files if not Path(f).is_file()]
    if missing:
        raise Fail('Нет файлов для проверки: ' + ', '.join(missing))
    cfg = critic_config(d)
    if history:
        note += ('\nРанее найденные замечания (список для перепроверки, не доказательство текущего дефекта):\n' +
                 json.dumps(history, ensure_ascii=False) + '\nПерепроверь их на текущих материалах, затем весь материал. '
                 'Не возвращай уже исправленное без нового доказательства; прежний PASS не гарантирует отсутствие регрессии.')
    scenes = list(load(d / 'broll' / 'timing-resolved.json', {}).get('scenes', {}))
    if role in review_flow.VISUAL_ROLES:
        if not scenes:
            raise Fail('Для полной проверки нужен список сцен timing-resolved.json')
        note += ('\nОбязательные сцены coverage (каждая ровно один раз): ' + json.dumps(scenes, ensure_ascii=False) +
                 '\nДля каждой проверь все шесть категорий. Каждое issue содержит scenes и check; '
                 'они соответствуют статусу issue в coverage. Не увиденное обозначай not_visible с объяснением, не pass.')
    started = time.monotonic()
    review, usage = critic_run(d, role, files, binding, note, cfg)
    if not isinstance(review, dict) or review.get('review_role') != role or not isinstance(review.get('issues'), list):
        raise Fail('Ответ критика не относится к этой роли; журналы в ' + str(d / 'logs'))
    if role in review_flow.VISUAL_ROLES:
        try:
            review_flow.validate_coverage(review, scenes)
        except (ValueError, TypeError, KeyError) as e:
            dump(d / 'logs' / f'critic-{role}-incomplete.json', review)
            raise Fail('Неполная проверка не принята: ' + str(e))
    # obr binds the answer to the exact material it sent (one ephemeral call per material). The model's copy of a
    # 64-hex string can slip (2026-10-04: a segment doubled after reconnects) — it is kept for the record only.
    if review.get('binding') != binding:
        review['binding_echo'] = review.get('binding')
    review['binding'] = binding
    scores = review.get('scores') if isinstance(review.get('scores'), dict) else None
    names = ROLE_SCORES.get(role)
    if names:
        low = {k: v for k, v in (scores or {}).items() if k in names and isinstance(v, int) and v < SCORE_FLOOR}
        for k, v in low.items():
            review['issues'].append({'where': 'оценка критика', 'severity': 'major',
                                     'problem': f'{names[k]}: {v}/5 — ниже порога {SCORE_FLOOR}',
                                     'fix': scores.get('weakest') or ('перепиши самые слабые фразы' if role == 'script' else
                                                                      'переделай самые слабые сцены по парам донор ↔ наш')})
        # Owner 2026-10-08 (trial on 4 Nick shorts): a 3 passed and the critic's ready replacements were never put
        # into the text. On the first script check a 3 sends the text back once with those replacements.
        threes = [names[k] for k, v in (scores or {}).items() if k in names and v == SCORE_FLOOR]
        if role == 'script' and threes and not review_rounds(d, role):
            review['issues'].append({'where': 'оценка критика', 'severity': 'major',
                                     'problem': ', '.join(threes) + f': {SCORE_FLOOR}/5 на первой проверке сценария — '
                                                'тройка не проходит молча (владелец 8.10.2026)',
                                     'fix': 'внеси готовые замены критика: ' + (scores.get('weakest') or
                                                                                 'самые слабые фразы из замечаний')})
        if scores is None:
            review['limitations'] = list(review.get('limitations') or []) + ['критик не поставил оценки']
    blocking = [i for i in review['issues'] if i['severity'] in ('blocker', 'major')]
    if review['decision'] == 'PASS' and blocking:
        review['decision'] = 'REVISE'
    review.update(reviewed_at=now(), engine=cfg['engine'], model=cfg['model'], effort=cfg['effort'],
                  seconds=round(time.monotonic() - started, 1), usage=usage, files=[str(f) for f in files], review_context=context,
                  contract=contract, scene_plan_binding=plan_binding)
    if previous.get('binding'):
        dump(d / 'reviews' / 'history' / f'{role}-{uuid.uuid4().hex}.json', previous)
    dump(d / 'reviews' / 'history' / f'{role}-{uuid.uuid4().hex}.json', review)
    dump(target, review)
    event(d, 'review', role=role, decision=review['decision'], scores=scores)
    return review


CRITIC_RULES = CODE / 'agent' / 'critic.md'
# owner 2026-11-17 («зачем столько правил… жесть как раздуто»): the script critic gets its own short rules, not the
# 63k characters of picture, sound and music rules of critic.md (no file = critic.md as before)
CRITIC_SCRIPT_RULES = CODE / 'agent' / 'critic-script.md'
DIRECTOR_REVIEW = CODE / 'agent' / 'ref' / 'director-review.md'  # rules of a director's order (pilot 2026-10-09)
IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.webp')
CRITIC_MAX_IMAGES = 48
STORYBOARD_MAX = 36     # + up to 6 donor sheets + 5 canon boards stay within CRITIC_MAX_IMAGES
DONOR_MAP_SECTIONS = ('## Карта донора', '## План по канону', '## Настоящий материал')
CANON_NOTE = ('Планка — канон Ника (assets/nick-canon: доски 1–4 — приёмы графики, доска 5 — ритм смен A/S/V; '
              'canon.json — замеры 9 роликов) и донор (листы source/study — его кадры с отметками времени). '
              'Раздел «Планка — канон Ника и донор».')


def critic_run(d, role, files, binding, note, cfg):
    """Codex with no tools at all: every text file goes into the prompt, every image is attached."""
    import codex_run
    import review_flow
    rules = CRITIC_SCRIPT_RULES if role == 'script' and CRITIC_SCRIPT_RULES.is_file() else CRITIC_RULES
    parts = [rules.read_text(encoding='utf-8').strip(), '', '# Задание', f'Роль проверки: {role}.',
             f'Каталог заказа: {d}', f'Привязка (верни её дословно в поле binding): {binding}',
             'Ниже — все материалы проверки целиком. Изображения приложены к этому сообщению в том порядке, '
             'в каком они перечислены. Других файлов и инструментов у тебя нет: суди по этим материалам, '
              'чего не видно — в limitations. Ответ — один JSON по схеме.']
    if director_job(d) and DIRECTOR_REVIEW.is_file():  # the director's plan is the yardstick of every scene
        parts[1:1] = ['', DIRECTOR_REVIEW.read_text(encoding='utf-8').strip()]
        plan = d / 'script' / 'visual-plan.md'
        if plan.is_file() and plan not in [Path(f) for f in files]:
            files = list(files) + [plan]
    if role in review_flow.VISUAL_ROLES:
        parts += ['\n# Единые правила при разногласии старых замечаний', review_flow.POLICY.read_text(encoding='utf-8')]
    if note:
        parts.append(note)
    images = []
    for f in map(Path, files):
        if f.suffix.lower() in IMAGE_SUFFIXES:
            images.append(f)
            parts.append(f'\n## {f} — изображение №{len(images)} (приложено)')
        else:
            text = f.read_text(encoding='utf-8', errors='replace')
            if len(text) > 150_000:
                text = text[:150_000] + '\n… обрезано'
            parts.append(f'\n## {f}\n```\n{text}\n```')
    if len(images) > CRITIC_MAX_IMAGES:
        raise Fail(f'Критику передаётся не больше {CRITIC_MAX_IMAGES} изображений, сейчас {len(images)}')
    stamp = int(time.time())
    log = d / 'logs' / f'critic-{role}-{stamp}.jsonl'
    errors = log.with_suffix('.stderr.log')
    work = d / 'logs' / f'critic-{role}-{stamp}'  # cwd without AGENTS.md; schema and answer
    work.mkdir(parents=True, exist_ok=True)
    scenes = list(load(d / 'broll' / 'timing-resolved.json', {}).get('scenes', {})) if role in review_flow.VISUAL_ROLES else None
    schema = review_schema(role, scenes)
    (work / 'schema.json').write_text(json.dumps(schema), encoding='utf-8')
    claude = cfg.get('engine') == 'claude'
    if claude:  # owner 2026-10-19: no tools at all, the same prompt, images in the message, the answer by the schema
        import claude_run
        cmd = claude_run.command(cfg, work, schema=schema)
        try:
            data, run_env = claude_run.stdin('\n'.join(parts), images), claude_run.env(d)
        except (OSError, RuntimeError) as e:
            raise Fail(f'Критик Claude не запущен: {e}')
    else:
        cmd = [str(codex_run.codex_bin(d)), 'exec', *codex_run.base_args(cfg['model'], cfg['effort']), '--ephemeral',
               '--output-schema', str(work / 'schema.json'), '-o', str(work / 'review.json')]
        for image in images:
            cmd += ['--image', str(image)]
        cmd += ['--', '-']
        data, run_env = '\n'.join(parts).encode('utf-8'), codex_run.env()
    for attempt in (1, 2, 3):  # owner 2026-11-12: a transient failure (slow link) is repeated, not failed
        with log.open('wb') as out, errors.open('wb') as err:
            try:
                import timing_trace
                execute = claude_run.run if claude else subprocess.run
                code = timing_trace.model_run(execute, d, 'critic-'+role, cmd,
                                      input=data, stdout=out, stderr=err, timeout=1800,
                                      cwd=str(work), env=run_env, start_new_session=True).returncode
            except subprocess.TimeoutExpired:
                code = 124
        summary = (claude_run if claude else codex_run).summarize(codex_run.read_events(log))
        if not (code or summary['failed']) or attempt == 3:
            break
        tail = errors.read_text(encoding='utf-8', errors='replace')[-4000:]
        if (claude_run if claude else codex_run).failure_kind(summary, code, tail) != 'transient':
            break
        codex_run.wait_online(url=codex_run.CLAUDE_ONLINE_URL if claude else codex_run.ONLINE_URL)
    if code or summary['failed']:
        reason = summary['errors'][-1][:300] if summary['errors'] else f'код {code}'
        raise Fail(f'Критик завершился ошибкой ({reason}); журнал {log}. Если это лимит '
                   f'{"Claude" if claude else "ChatGPT"} — повтори позже, материал не меняется.')
    review = load(work / 'review.json') if (work / 'review.json').is_file() else None
    if review is None and summary['messages']:
        match = re.search(r'\{.*\}', summary['messages'][-1], re.S)
        review = json.loads(match.group()) if match else None
    return review, {'tokens': summary['tokens'], 'turns': summary['turns']}

LONG_DONOR = 75  # owner 2026-10-08: a longer donor gets script/water.md — substance, water, the plan of a Short, left out


def donor_seconds(d):
    return float(load(d / 'source' / 'probe.json', {}).get('duration') or 0)


def script_files(d):
    """What the script critic sees: the text, its sources, the donor's speech and frames, the measured pages."""
    files = [d / p for p in ['script/script.json', 'script/narration.txt', 'script/sources.md', 'script/water.md',
                             'source/transcript.txt', 'source/metadata.json']]
    files += donor_sheets(d) + sorted((d / 'broll' / 'assets' / 'github').glob('*.json'))
    files += sorted((d / 'broll' / 'assets' / 'pages').glob('*.json'))
    return [f for f in files if f.is_file()]


def cmd_script_review(a):
    """Independent check of the scriptwriter's text (owner 2026-10-07), before any B-roll is made for it."""
    d = jobdir(a.slug)
    for required in ['script/script.json', 'script/sources.md', 'source/transcript.txt']:
        if not (d / required).is_file():
            raise Fail('Для проверки сценария нужен ' + required)
    seconds = donor_seconds(d)
    if seconds > LONG_DONOR and not (d / 'script' / 'water.md').is_file():
        raise Fail(f'Донор длиннее {LONG_DONOR} с ({round(seconds)} с): нужен script/water.md — суть, вода, план шортса и «не вошло» '
                   '(AGENTS.md, шаг 2, «Донор длиннее 75 секунд»)')
    written = cmd_script(a)  # the same checks as obr script; narration.txt is written from the current script.json
    files = script_files(d)
    binding = digest({str(f.relative_to(d)): sha(f) for f in files})
    if not script_critic_on():
        # owner 2026-11-24 («так критик бесполезный его удаляем»): no GPT check of the text — it goes on as the
        # scriptwriter wrote it; the obr script checks above (length, structure, sources) still apply
        review = {'review_role': 'script', 'decision': 'PASS', 'issues': [], 'critic': 'off', 'binding': binding,
                  'summary': 'Критик сценария выключен владельцем 24.11: текст принят, как его сдал сценарист.',
                  'reviewed_at': now(), 'narration_sha256': sha(d / 'script' / 'narration.txt')}
        dump(d / 'reviews' / 'script.json', review)
        event(d, 'review', role='script', decision='PASS', critic='off')
        return review
    review = critic(d, 'script', files, binding, 'Это проверка СЦЕНАРИЯ до раскадровки, голоса и аватара: '
                    'картинки ещё нет, оценивается только текст. Оценка речи на слух — по narration.txt '
                    f'(≈{written["estimated_seconds"]} с при голосе eleven_v4).' +
                    (f' Длина: весь текст с CTA в выдаче ×{written["length"]["delivery_speed"]} ≈{written["length"]["shortest_seconds"]}–'
                     f'{written["length"]["seconds"]} с, границы {SCRIPT_FLOOR}–{int(round(written["length"]["ceiling_seconds"]))} с для любого донора; '
                     '«не короче донора» больше не действует — длину донора '
                     'не требуй.' if written.get('length') else '') +
                    (f' Донор {written["length"]["donor_seconds"]} с{written["length"]["donor_note"]}, наш текст к нему '
                     f'×{written["length"]["ratio"]} (предел ×{SCRIPT_LENGTH_MAX}).'
                     if written.get('length') and not written['length']['long_donor'] else '') +
                    (f' Донор длиннее {LONG_DONOR} с ({round(seconds)} с): наш текст — шортс по плану в script/water.md, а не пересказ '
                     '(раздел «Длинный донор — шортс, а не пересказ» роли script); пережатие оценивай по плану шортса.'
                     if seconds > LONG_DONOR else ''))
    review['narration_sha256'] = sha(d / 'script' / 'narration.txt')
    dump(d / 'reviews' / 'script.json', review)
    return review


def script_critic_on():
    """Owner 2026-11-24: engine.json → script_critic false switches the text critic off (no key = on, as before)."""
    try:
        return json.loads((CODE / 'engine.json').read_text(encoding='utf-8')).get('script_critic', True) is not False
    except (OSError, ValueError):
        return True


def script_gate(d):
    """Orders made with the scriptwriter: the storyboard is checked only for a text that passed the script critic."""
    if not load(d / 'job.json', {}).get('script_agent'):
        return False
    review = load(d / 'reviews' / 'script.json', {})
    if review.get('decision') != 'PASS' or review.get('narration_sha256') != sha(d / 'script' / 'narration.txt'):
        raise Fail('Текст речи без PASS проверки сценария (obr script-review) для этого же текста: речь пишет сценарист. '
                   'Если речь пришлось исправить, сначала obr script-review, затем проверка до голоса.')
    return True


def cmd_prevoice_review(a):
    d = jobdir(a.slug)
    import scene_plan
    scene_plan.require(sys.modules[__name__], d, assets=True, timing=True, complete=True)
    for required in ['script/script.json', 'script/narration.txt', 'script/sources.md', 'script/donor-map.md', 'montage.json',
                     'broll/timing.json', 'broll/index.html']:
        if not (d / required).is_file():
            raise Fail('Для проверки до голоса нужен ' + required)
    text_checked = script_gate(d)
    plan = (d / 'script' / 'donor-map.md').read_text(encoding='utf-8')
    for heading in DONOR_MAP_SECTIONS:
        if heading not in plan:
            raise Fail(f'В script/donor-map.md нужен раздел «{heading}» (раздел «Планка — канон Ника и донор»)')
    board = [p for _, p in storyboard_frames(d)]
    if not 1 <= len(board) <= STORYBOARD_MAX:
        raise Fail(f'Нужно 1..{STORYBOARD_MAX} кадров frame-NN-at-Ts.png в review/storyboard/, сейчас {len(board)}. '
                   'Контактные листы в этот предел не входят.')
    pairs = self_check(d)
    # Owner 2026-10-08 (KGGpiYJWXHU): the critic found one cut page edge per round, ~4 min a round. obr finds them all
    # on the shots in seconds; the critic starts only when there are none.
    checks = page_checks(d, pairs['pairs'])
    if checks['errors']:
        raise Fail('Автопроверка кадров не завершена; критик не запускался. Подробности: review/page-checks.json\n' +
                   '\n'.join(check_lines(checks['errors'])))
    if checks['cuts']:
        raise Fail('Края камеры страниц режут текст или элементы — критик не запускался. Исправь ВСЁ одним заходом '
                   '(край кадра — в просвете между строками; ref/broll.md «Кадр страницы без обрезков»), затем снова '
                   'раскадровка, obr compare и self-check.md:\n' + '\n'.join(check_lines(checks['cuts'])))
    # The critic sees our storyboard inside the pairs, next to the donor at the same place of the story.
    files = [d / p for p in ['script/script.json', 'script/narration.txt', 'script/sources.md', 'script/donor-map.md',
                             'montage.json', 'broll/timing-resolved.json', 'broll/pace.json', 'source/transcript.txt',
                             'source/study/cuts.json', 'review/compare/storyboard/index.md', 'review/self-check.md']]
    files += [d / p['file'] for p in pairs['pairs']]
    files += donor_sheets(d) + sorted((d / 'broll' / 'assets' / 'github').glob('*.json'))
    files += sorted((d / 'broll' / 'assets' / 'pages').glob('*.json'))
    files = [f for f in files if f.is_file()]
    binding = digest({str(f.relative_to(d)): sha(f) for f in files} | {'canon/' + f.name: sha(f) for f in canon_files()})
    note = 'Это проверка ДО оплаты голоса и аватара. Раскадровка сделана по оценочным таймингам. ' + CANON_NOTE
    if checks['badge'] or checks['empty']:
        note += ('\nАвтопроверка obr по снимкам (обрезков краёв страниц нет; эти места взвесь сам, глядя на пары):\n' +
                 '\n'.join(check_lines(checks['badge'] + checks['empty'])))
    if text_checked:
        note += (' Текст речи уже прошёл отдельную проверку сценария (роль script, PASS для этого же текста): '
                 'раздел «Текст уже проверен» роли prevoice.')
    review = critic(d, 'prevoice', files + canon_files(), binding, note)
    review['narration_sha256'] = sha(d / 'script' / 'narration.txt')
    dump(d / 'reviews' / 'prevoice.json', review)
    return review


def self_check(d):
    """The producer's own pass over the pairs before the critic (owner 2026-10-05): fresh pairs for the current
    storyboard and a verdict line for each of them in review/self-check.md."""
    index_path = d / 'review' / 'compare' / 'storyboard' / 'index.json'
    index = load(index_path, None)
    current = digest({p.name: sha(p) for _, p in storyboard_frames(d)})
    if not index or index.get('source_sha256') != current or \
            index.get('cache_binding') != compare_binding(d, 'storyboard', current) or not cached_outputs(d, index):
        raise Fail('Пары донор ↔ наш не относятся к текущей раскадровке: запусти obr compare <slug>, посмотри все пары '
                   'и запиши review/self-check.md (раздел «Сверка с донором» в AGENTS.md)')
    check = d / 'review' / 'self-check.md'
    index_text = index_path.with_suffix('.md')
    fresh_at = max(index_path.stat().st_mtime, index_text.stat().st_mtime if index_text.is_file() else 0)
    if not check.is_file() or check.stat().st_mtime < fresh_at:
        raise Fail('Нужен review/self-check.md, записанный после последнего obr compare: строка на каждую пару — '
                   '`pair-NN | не слабее` или `pair-NN | слабее → что переделал`')
    text = check.read_text(encoding='utf-8')
    missing = [p['pair'] for p in index['pairs'] if not re.search(r'\b' + p['pair'] + r'\b', text)]
    if missing:
        raise Fail('В review/self-check.md нет строк для пар: ' + ', '.join(missing))
    import review_flow
    review_flow.require(sys.modules[__name__], d, 'storyboard', review_flow.pair_entries(index['pairs']))
    return index


def donor_sheets(d):
    """Contact sheets of the donor for the critics: the dense study (every 0.5 s, timestamps) or the inspect sheets."""
    study = sorted((d / 'source' / 'study').glob('sheet-*.jpg'))
    return study or sorted((d / 'source').glob('sheet-*.jpg'))


def final_review(d, role):
    summary = load(d / 'qa' / 'summary.json')
    candidate = d / 'final' / 'candidate.mp4'
    video_sha = sha(candidate)
    if summary.get('video_sha256') != video_sha:
        raise Fail('QA относится к другому MP4; запусти obr qa')
    if role == 'visual':
        import review_flow
        review_flow.require(sys.modules[__name__], d, 'final', self_check_entries(d, 'final'))
    common = [d / 'script' / 'script.json', d / 'qa' / 'summary.json', d / 'final' / 'assemble.json']
    if role == 'content':
        files = common + [d / 'script' / 'narration.txt', d / 'script' / 'sources.md', d / 'qa' / 'encoded-asr.txt',
                          d / 'broll' / 'provenance.json', d / 'broll' / 'sfx-resolved.json', d / 'broll' / 'timing-resolved.json',
                          SFX_PACK] + sorted((d / 'broll' / 'assets' / 'github').glob('*.json'))
        files += sorted((d / 'broll' / 'assets' / 'pages').glob('*.json'))
        files = [f for f in files if f.is_file()]
    else:
        # The benchmark (owner 2026-10-04): the Nick canon and the donor's montage next to ours.
        bench = [f for f in [d / 'script' / 'donor-map.md', d / 'source' / 'study' / 'cuts.json'] if f.is_file()]
        bench += donor_sheets(d) + canon_files()
        sheets = sorted((d / 'qa').glob('encoded-sheet-*.jpg'))
        room = CRITIC_MAX_IMAGES - len(sheets) - sum(f.suffix.lower() in IMAGE_SUFFIXES for f in bench)
        # Each scene of the final MP4 next to the donor at the same place of the story (owner 2026-10-05).
        try:
            pairs, out = make_pairs(d, 'final', limit=max(1, room))
            extra = [out / 'index.md'] + [d / p['file'] for p in pairs]
        except Fail:
            extra = sorted((d / 'review' / 'frames' / 'final').glob('*.png'))[:max(0, min(24, room))]
        files = common + sheets + extra + bench
    note = 'Проверка ЗАКОДИРОВАННОГО финального MP4. SHA-256: ' + video_sha
    if role == 'visual':
        note += '. ' + CANON_NOTE
    return critic(d, role, files, video_sha, note)


def broll_sheets(d, src):
    """review/broll-sheets: the rendered B-roll every 0.5 s with timestamps, 12 frames a sheet, for the broll critic."""
    out = d / 'review' / 'broll-sheets'
    binding = digest({'version': 1, 'video': sha(src)})
    cached = load(out / 'cache.json', {})
    if cached.get('binding') == binding and cached_outputs(d, cached):
        return [d / p for p in cached['output_sha256']]
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    vf = ("fps=2,scale=270:480,drawtext=text='%{pts\\:flt}':x=6:y=6:fontsize=20:fontcolor=yellow:box=1:"
          "boxcolor=black@0.6,tile=6x2:padding=4:margin=4")
    checked(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-i', str(src), '-vf', vf, '-q:v', '3', '-y',
             str(out / 'sheet-%02d.jpg')], out, 300, d / 'logs' / 'broll-sheets.log')
    sheets = sorted(out.glob('sheet-*.jpg'))
    dump(out / 'cache.json', {'binding': binding, 'output_sha256': {str(p.relative_to(d)): sha(p) for p in sheets}})
    return sheets


def broll_review(d):
    """Visual pre-check of the rendered B-roll BEFORE assembly (owner 2026-10-07): the graphics are judged on the
    B-roll render (~2 min a round) instead of on the final MP4 (assemble → render → QA → critic, 8–10 min a round)."""
    render = load(d / 'broll' / 'render.json', {})
    src = d / 'broll' / 'renders' / 'broll.mp4'
    if not src.is_file() or render.get('sha256') != sha(src) or render.get('index_sha256') != sha(d / 'broll' / 'index.html'):
        raise Fail('Нет свежего рендера B-roll для текущего broll/index.html: obr retime → obr broll-render')
    if not render.get('voice_bound'):
        raise Fail('B-roll отрендерен не по реальному голосу: obr retime → obr broll-render')
    import review_preview
    import review_flow
    preview = review_preview.current(sys.modules[__name__], d)
    if not preview:
        raise Fail('Перед критиком нужен obr preview: B-roll вместе с настоящими титрами и голосом')
    review_flow.require(sys.modules[__name__], d, 'broll', preview['entries'])
    sheets = [d / p for p in preview['sheets']]
    bench = [f for f in [d / 'script' / 'donor-map.md', d / 'source' / 'study' / 'cuts.json'] if f.is_file()]
    bench += donor_sheets(d) + canon_files()
    room = CRITIC_MAX_IMAGES - len(sheets) - sum(f.suffix.lower() in IMAGE_SUFFIXES for f in bench)
    if room < 1:
        raise Fail('Пакет раннего просмотра превышает лимит изображений критика; материал не усечён')
    pairs, out = make_pairs(d, 'broll', limit=max(1, room))
    files = [d / 'script' / 'script.json', d / 'broll' / 'timing-resolved.json']
    files += [f for f in [d / 'broll' / 'pace.json'] if f.is_file()]
    files += sheets + [d / preview['index'], d / preview['captions'], d / 'review' / 'self-check-broll.md',
                       out / 'index.md'] + [d / p['file'] for p in pairs] + bench
    note = ('Предпроверка B-roll ДО сборки (роль broll). SHA-256 рендера B-roll: ' + render['sha256'] + '. Ведущего, '
            'панели S с головой и финального звукового микса здесь ещё нет. На листах preflight ЕСТЬ настоящие титры '
            'по оплаченному голосу, общий генератор с финальной сборкой. Проверь их совместно с графикой, названиями '
            'и CTA сейчас; на парах compare/broll титров ещё нет. Аудио композиции не приложено к текстовой проверке; '
            'прослушивание не заявляй. '
            'Если CTA уже нарисован в B-roll, проверь его сейчас по утверждённому FX.cta; не требуй отсутствующие '
            'слои финальной сборки. Оценивай всю видимую графику B-roll. ' + CANON_NOTE)
    binding = digest({'broll': render['sha256'], 'preview': preview['binding']})
    review = critic(d, 'broll', files, binding, note)
    review.update(broll_sha256=render['sha256'], preview_binding=preview['binding'])
    dump(d / 'reviews' / 'broll.json', review)
    return review


def cmd_review(a):
    d = jobdir(a.slug)
    if a.role not in ('content', 'visual', 'broll'):
        raise Fail('role: content, visual или broll')
    if director_job(d):  # owner 2026-10-09: a director's order has no model critics after the plan
        return {'decision': 'SKIPPED', 'note': 'Критики в этом заказе отключены владельцем (9.10.2026): после obr qa '
                'сразу obr deliver; замечания самопроверки — в agent/report.md.'}
    return broll_review(d) if a.role == 'broll' else final_review(d, a.role)


# ---------- paid steps ----------

class Lock:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        import fcntl
        self.handle = open(self.path, 'w')
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Fail('Платный шаг уже выполняется другим процессом')
        return self

    def __exit__(self, *exc):
        self.handle.close()


def prevoice_gate(d):
    if director_job(d):  # light mode (owner 2026-10-09): the script critic's PASS for this very text
        script = load(d / 'reviews' / 'script.json', {})
        if script.get('decision') != 'PASS' or script.get('narration_sha256') != sha(d / 'script' / 'narration.txt'):
            raise Fail('Голос и аватар — только после PASS проверки сценария для этого же текста (obr script-review)')
        return
    review = load(d / 'reviews' / 'prevoice.json', {})
    import scene_plan
    scene_plan.gate_review(sys.modules[__name__], d, review)
    narration = d / 'script' / 'narration.txt'
    if review.get('decision') != 'PASS' or review.get('narration_sha256') != sha(narration):
        raise Fail('Голос оплачивается только после PASS независимой проверки до голоса для этого же текста (obr prevoice-review)')


def voice_worker_seen(db_connect):
    """When the Windows voice worker last polled the bridge: a silent worker (computer off, no VPN) shows in
    the waiting message instead of an endless «in the queue» (order q3DoYC8oUwk, 2026-10-04)."""
    try:
        with db_connect() as db:
            row = db.execute('SELECT id, extract(epoch FROM now() - last_seen) AS age FROM voice_bridge.workers '
                             'ORDER BY last_seen DESC LIMIT 1').fetchone()
    except Exception:
        return ''
    if not row or row['age'] is None:
        return 'Windows-воркер голоса ещё ни разу не выходил на связь. '
    minutes = float(row['age']) / 60
    if minutes < 2:
        return f'Windows-воркер {row["id"]} на связи. '
    return (f'Windows-воркер {row["id"]} последний раз на связи {minutes:.0f} мин назад — похоже, компьютер с голосом '
            'выключен или без VPN; владелец видит это в журнале. ')


def tighten_pauses(source, target, cfg):
    """Shorten pauses of a voice take with smooth joins (VOICE_POST). Writes target atomically, returns the record."""
    probe = lambda f: float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                            str(f)], capture_output=True, text=True, check=True).stdout)
    keep, pad, xf, gap = cfg['keep'], cfg['pad'], cfg['xfade'], cfg['min_gap']
    dur = probe(source)
    log = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', str(source), '-af',
                          f"silencedetect=noise={cfg['threshold_db']}dB:d={gap:.3f}", '-f', 'null', '-'],
                         capture_output=True, text=True, check=True).stderr
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', log)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
    cuts = []
    for s, e in zip(starts, ends):
        if s < 0.05 or e > dur - 0.05:
            continue
        # owner 2026-11-27 («6,4 слога в секунду с паузами», вариант на слух): with cfg ratio each pause keeps
        # ratio × its length (at most cap) instead of the flat keep — the speaker breathes like Sergey's voice
        kept = max(keep, min((e - s) * cfg['ratio'], cfg.get('cap', 1.0))) if cfg.get('ratio') else keep
        drop = (e - s) - kept - xf
        if drop <= 0.02:
            continue
        a = max(s + pad, min(s + max(pad, ((e - s) - drop) / 2), e - pad - drop))
        cuts.append((a, a + drop))
    head = max(0.0, (ends[0] if starts and ends and starts[0] < 0.05 else 0.0) - 0.08)
    tail = starts[-1] + 0.08 if starts and len(ends) == len(starts) and ends[-1] > dur - 0.05 else dur
    pieces, t = [], head
    for a, b in cuts:
        pieces.append((t, a + xf / 2))
        t = b - xf / 2
    pieces.append((t, tail))
    parts = [f'[0:a]atrim=start={a:.4f}:end={b:.4f},asetpts=PTS-STARTPTS[p{i}]' for i, (a, b) in enumerate(pieces)]
    chain, last = [], 'p0'
    for i in range(1, len(pieces)):
        chain.append(f'[{last}][p{i}]acrossfade=d={xf:.3f}:c1=qsin:c2=qsin[x{i}]')
        last = f'x{i}'
    tmp = Path(target).with_name(Path(target).stem + '.tighten.mp3')
    subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-i', str(source), '-filter_complex',
                    ';'.join(parts + chain), '-map', f'[{last}]', '-c:a', 'libmp3lame', '-b:a', '192k', str(tmp)],
                   check=True, timeout=300)
    after = probe(tmp)
    if not 0.6 * dur < after <= dur + 0.05:
        tmp.unlink(missing_ok=True)
        raise Fail(f'Сокращение пауз дало подозрительную длину: {dur:.2f} → {after:.2f} с')
    os.replace(tmp, target)
    return {'config': cfg, 'joins': len(cuts), 'gaps_found': len(starts), 'seconds_raw': round(dur, 3),
            'seconds': round(after, 3), 'raw_sha256': sha(source), 'sha256': sha(target), 'at': now()}


# Owner 2026-11-03: «бмв в озвучке би, эм, даблю, или three точка js — надо, чтобы говорил условную транскрибацию».
# ElevenLabs got narration.txt as is and read Latin words by English letters and dots as «точка». The voice now gets
# the text with every Latin word as its Cyrillic pronunciation from script.json → pronunciations (obr script requires one
# for each, the aligner already uses the same map); parts joined by . - _ / are read one by one. narration.txt, the
# captions and the alignment keep the spelling.
# Owner 2026-11-03: «API — апи вот так правильно». The owner's pronunciations win over the scriptwriter's and the
# aligner's default map (media_align.ALIASES has «эйпиай»): obr script writes them into script.json, voice and align use them.
OWNER_SAYS = {'api': 'апи',   # owner 03.11; the rest 21.11: letters apart, as Russian creators say them — a glued
              'llm': 'эл-эл-эм', 'ai': 'эй-ай', 'mcp': 'эм-си-пи', 'cli': 'си-эл-ай',   # «эльэлэм» came out accented
              'gpt': 'джи-пи-ти', 'chatgpt': 'чат-джи-пи-ти', 'openai': 'опен-эй-ай', 'sdk': 'эс-дэ-ка'}
SPEAK_RUN = re.compile(r'[A-Za-z]+(?:[.\-_/][A-Za-z0-9]+)*')


def speakable(text, aliases):
    """narration text → the text the voice reads: «BMW» → «Бэмвэ», «Three.js» → «Сри джейэс», «GPT-6» → «джипити 6»."""
    from factory.media_align import pronunciation_aliases
    known = pronunciation_aliases(aliases)

    def word(part):
        spoken = known.get(part.lower())
        if not spoken:
            return part
        return spoken[:1].upper() + spoken[1:] if part[:1].isupper() else spoken

    def run(m):
        return ' '.join(word(x) if x.isalpha() else x for x in re.split(r'[.\-_/]', m.group()))
    return SPEAK_RUN.sub(run, text)


# owner 2026-12-06 («Да, сделай»): at 12:39 МСК ElevenLabs answered 401 because the credits ran out (Марк 08.12). An HTTP
# answer means nothing was voiced or charged, so the order says so plainly and «Продолжить» (launcher.resume_order →
# obr voice-retry) orders the same text again. Ambiguous failures (uncertain_provider_result: the request may have gone
# through) keep «Повторно не заказывать».
VOICE_REFUSED = ('provider_http_401',)
VOICE_SUBSCRIPTION = Path('/srv/video-factory/projects/voice-bridge/subscription.json')


def voice_credits_note():
    """ElevenLabs credits as the voice worker last read them (it reads right after every voice job)."""
    try:
        s = load(VOICE_SUBSCRIPTION, {})
        left = int(s['character_limit']) - int(s['character_count'])
        msk = lambda t: datetime.fromtimestamp(t + 3 * 3600, timezone.utc).strftime('%d.%m %H:%M')
        note = f' По последней проверке ({msk(datetime.fromisoformat(s["reported_at"]).timestamp())} МСК) свободно {left} кредитов'
        if s.get('next_character_count_reset_unix'):
            note += f', сброс лимита {msk(int(s["next_character_count_reset_unix"]))} МСК'
        return note + '.'
    except (KeyError, TypeError, ValueError, OSError, Fail):
        return ''


def voice_review_text(code):
    """The order's stop text for a bridge job in needs_review."""
    if code in VOICE_REFUSED:
        return (f'Голос: ElevenLabs отказал ({code}) — кончились кредиты или ключ не действует. '
                'Запрос не озвучен и не оплачен.' + voice_credits_note() +
                ' Пополните ElevenLabs и нажмите «Продолжить» — голос закажется заново.')
    return 'Голосовой мост: результат требует разбора (' + str(code) + '). Повторно не заказывать; сообщить владельцу.'


def cmd_voice_retry(a):
    """«Продолжить» after a refused voice (VOICE_REFUSED: nothing voiced, nothing charged): the take gets a new bridge job
    for the same text. The refused row stays in voice_bridge.jobs with its input_hash renamed (the hash is unique); the
    Windows worker sees the new id as a new job. Anything else (succeeded, waiting, ambiguous) is left as it is."""
    sys.path.insert(0, str(APP))
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from factory.config import SETTINGS
    d = jobdir(a.slug)
    ledger_path = d / 'paid' / 'voice.json'
    if (d / 'voice' / 'narration.mp3').is_file() or not ledger_path.is_file():
        return {'retried': []}
    retried = []
    with Lock(d / 'paid' / '.voice.lock'):
        ledger = load(ledger_path, {'takes': []})
        with psycopg.connect(SETTINGS.dsn, row_factory=dict_row) as db:
            for take in ledger['takes']:
                if not take.get('bridge_id') or take.get('state') == 'succeeded':
                    continue
                old = uuid.UUID(take['bridge_id'])
                row = db.execute('SELECT id,input_hash,payload,state,error_code FROM voice_bridge.jobs WHERE id=%s FOR UPDATE',
                                 (old,)).fetchone()
                if not row or row['state'] != 'needs_review' or row['error_code'] not in VOICE_REFUSED:
                    continue
                ih = row['input_hash'].split(':')[0]
                if ':' not in row['input_hash']:
                    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
                    db.execute('UPDATE voice_bridge.jobs SET input_hash=%s,updated_at=now() WHERE id=%s',
                               (f'{ih}:refused-{row["error_code"]}-{stamp}', old))
                new = db.execute('''INSERT INTO voice_bridge.jobs(id,input_hash,payload) VALUES(%s,%s,%s)
                    ON CONFLICT(input_hash) DO UPDATE SET input_hash=EXCLUDED.input_hash RETURNING id,state''',
                                 (uuid.uuid4(), ih, Jsonb(row['payload']))).fetchone()
                take.setdefault('refused', []).append({'bridge_id': str(old), 'error_code': row['error_code'], 'retried_at': now()})
                take['bridge_id'] = str(new['id'])
                take['bridge_state_at_submit'] = new['state']
                retried.append({'old_bridge_id': str(old), 'bridge_id': str(new['id']), 'error_code': row['error_code']})
        if retried:
            dump(ledger_path, ledger)
    for r in retried:
        event(d, 'voice-retry', **r)
    return {'retried': retried}


def cmd_voice(a):
    sys.path.insert(0, str(APP))
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from factory.config import SETTINGS
    from factory.providers import voice_payload
    d = jobdir(a.slug)
    prevoice_gate(d)
    from factory.review_policy import pronunciation_map
    text = (d / 'script' / 'narration.txt').read_text(encoding='utf-8').strip()
    ledger_path = d / 'paid' / 'voice.json'
    legacy = voice_payload(text, job_profile(d)['voice'])
    if any(t.get('input_hash') == digest(legacy) for t in load(ledger_path, {'takes': []})['takes']):
        payload = legacy   # voiced before 2026-11-03 with the spelling as is: the same take, no new payment
    else:
        spoken = speakable(text, pronunciation_map(load(d / 'script' / 'script.json', {}), OWNER_SAYS))
        if len(spoken) > 2000:
            raise Fail(f'Текст для голоса с русскими произношениями — {len(spoken)} символов; голосовой мост принимает до 2000')
        payload = voice_payload(spoken, job_profile(d)['voice'])
    ih = digest(payload)
    with Lock(d / 'paid' / '.voice.lock'):
        ledger = load(ledger_path, {'takes': []})
        take = next((t for t in ledger['takes'] if t['input_hash'] == ih), None)
        if take is None and not a.approve_new_take:   # voiced before the 21.11 pronunciations: same speech text, no new payment
            take = next((t for t in reversed(ledger['takes']) if t.get('bridge_id')
                         and t.get('text_sha256') == sha(d / 'script' / 'narration.txt')), None)
        if take is None:
            if ledger['takes'] and not a.approve_new_take:
                raise Fail('Голос для этого заказа уже заказан с другим текстом. Новый дубль = повторная оплата: нужно явное согласие владельца (--approve-new-take).')
            take = {'input_hash': ih, 'text_sha256': sha(d / 'script' / 'narration.txt'), 'requested_at': now()}
            ledger['takes'].append(take)
            dump(ledger_path, ledger)
        if not take.get('bridge_id'):
            with psycopg.connect(SETTINGS.dsn, row_factory=dict_row) as db:
                row = db.execute('''INSERT INTO voice_bridge.jobs(id,input_hash,payload) VALUES(%s,%s,%s)
                    ON CONFLICT(input_hash) DO UPDATE SET input_hash=EXCLUDED.input_hash RETURNING id,state''',
                                 (uuid.uuid4(), ih, Jsonb(payload))).fetchone()
            take['bridge_id'] = str(row['id'])
            take['bridge_state_at_submit'] = row['state']
            dump(ledger_path, ledger)
            event(d, 'voice-submit', bridge_id=take['bridge_id'], existing_state=row['state'])
    deadline = time.monotonic() + a.wait
    while True:
        with psycopg.connect(SETTINGS.dsn, row_factory=dict_row) as db:
            row = db.execute('SELECT state,result,error_code FROM voice_bridge.jobs WHERE id=%s',
                             (uuid.UUID(take['bridge_id']),)).fetchone()
        if row['state'] == 'needs_review':
            raise Fail(voice_review_text(row['error_code']))
        if row['state'] == 'succeeded':
            break
        if time.monotonic() > deadline:
            raise Waiting(f'Голос в очереди Windows-моста: {row["state"]} (id {take["bridge_id"]}). '
                          + voice_worker_seen(db_connect=lambda: psycopg.connect(SETTINGS.dsn, row_factory=dict_row))
                          + 'Повтори obr voice позже; новый запрос не создаётся.')
        time.sleep(5)
    result = row['result']
    path = Path(result.get('path') or f'/srv/video-factory/projects/voice-bridge/{take["bridge_id"]}/audio.mp3')
    if not path.is_relative_to(Path('/srv/video-factory/projects/voice-bridge')) or sha(path) != result['sha256']:
        raise Fail('Файл голосового моста не совпадает с записью')
    shutil.copyfile(path, d / 'voice' / 'narration.mp3')
    post = VOICE_POST.get(job_profile(d)['voice'].get('voice_id'))
    if post:  # owner 2026-10-13: the heroine voice is tightened before align (B-roll and captions follow the new timing)
        raw = d / 'voice' / 'narration-raw.mp3'
        shutil.copyfile(path, raw)
        dump(d / 'voice' / 'tighten.json', tighten_pauses(raw, d / 'voice' / 'narration.mp3', post))
    with Lock(d / 'paid' / '.voice.lock'):
        ledger = load(ledger_path)
        for t in ledger['takes']:
            if t['input_hash'] == ih:
                t.update(state='succeeded', audio_sha256=result['sha256'], seconds=result.get('seconds'),
                         provider_request_id=result.get('provider_request_id'), completed_at=t.get('completed_at') or now())
        dump(ledger_path, ledger)
    event(d, 'voice', seconds=result.get('seconds'))
    return {'audio': str(d / 'voice' / 'narration.mp3'), 'sha256': result['sha256'], 'seconds': result.get('seconds'),
            'bridge_id': take['bridge_id'], 'reused_existing_take': take.get('bridge_state_at_submit') == 'succeeded'}


def cmd_align(a):
    sys.path.insert(0, str(APP))
    from factory.review_policy import pronunciation_map
    d = jobdir(a.slug)
    voice = d / 'voice' / 'narration.mp3'
    if not voice.is_file():
        raise Fail('Сначала obr voice')
    aliases = d / 'voice' / 'pronunciation-aliases.json'
    dump(aliases, pronunciation_map(load(d / 'script' / 'script.json'), OWNER_SAYS))
    checked([ALIGN_PY, str(FACTORY / 'media_align.py'), str(voice), str(d / 'script' / 'narration.txt'),
             str(d / 'voice' / 'alignment.json'), str(aliases)], d / 'voice', 1200, d / 'logs' / 'align.log', what='Forced alignment')
    words, duration = timed_words(d)
    lines = [f'{i}\t{w["start"]:.3f}\t{w["end"]:.3f}\t{w["word"]}' for i, w in enumerate(words)]
    (d / 'voice' / 'words.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    event(d, 'align', duration=duration)
    return {'duration': duration, 'words': len(words), 'words_file': str(d / 'voice' / 'words.txt')}


# ---------- the avatar by blocks (owner 2026-10-17) ----------
# The presenter is on screen only in A and S (20–50 % of a video), and HeyGen bills the avatar by its length. Owner 17.10:
# «идея с генерацией, где она только в кадре, очень здравая (не забывай режим 50/50)»; on the cut-together trial — «губы
# не поспевают … чтобы каждый блок начинался со стартовой фотографии», and chose «б». A light-mode order with its
# montage gets one HeyGen studio video (create_video_from_studio) with one avatar scene per presenter block: each scene
# starts from the look's photo — AVATAR_PRE s of silence, mouth closed — then the block's own words from AVATAR_LEAD
# before its first visible word to AVATAR_TAIL after its last, so no tail of another phrase reaches the lips. The scenes
# go back to their times in avatar/avatar-original.mp4 (25 fps, a frozen frame between the blocks — under the graphics,
# never on screen) with the narration as its sound, so normalize, face restore, matte, compose and the audio QA read it
# as before. Trial 62wBVzg0Owc 17.10: 24 of 38 s, 3 credits (≈ 5 for the whole voice). When a later montage shows the
# presenter outside the generated blocks (an edition), obr avatar — and obr assemble before it builds — generate only
# the missing blocks (the owner agreed to that top-up); a different voice still needs --approve-new-take.
# Owner 2026-10-24: AVATAR_PRE 0.4 → 0.8. Avatar III opens every scene with a ~0.5–0.8 s jerk back into the photo
# pose (its motion does not depend on the sound: the same curve with and without the silence); 0.4 left ~0.1–0.2 s
# of it on screen. A take is cut by the pre-roll it was generated with (take_pre), never by today's constant.
AVATAR_PRE, AVATAR_LEAD, AVATAR_TAIL, AVATAR_MERGE, AVATAR_FPS = 0.8, 0.08, 0.4, 1.0, 25
AVATAR_PRE_OLD = 0.4   # takes made before 2026-10-24 carry no 'pre': they were generated with 0.4 s


def take_pre(take):
    """The silent pre-roll this take's scenes were generated with."""
    return take.get('pre', AVATAR_PRE_OLD)


def avatar_by_blocks(d):
    """A light-mode order with its montage. An order that already has a whole-voice take (any state) keeps it."""
    if load(d / 'job.json').get('pipeline') != 'lite' or not (d / 'montage.json').is_file():
        return False
    return not any(t.get('mode') != 'blocks' for t in load(d / 'paid' / 'avatar.json', {'takes': []})['takes'])


def avatar_blocks(d):
    """The presenter blocks of the current montage in seconds on HeyGen's 25 fps grid: A and S frames (presenter_frames,
    ±1 frame) from AVATAR_LEAD before to AVATAR_TAIL after, blocks closer than AVATAR_MERGE joined."""
    alignment = load(d / 'voice' / 'alignment.json')
    if alignment['provenance']['audio_sha256'] != sha(d / 'voice' / 'narration.mp3'):
        raise Fail('Выравнивание относится к другому голосу (obr align)')
    duration = alignment['provenance']['duration']
    last = math.floor(duration * AVATAR_FPS) / AVATAR_FPS
    blocks = []
    for a, b in presenter_frames(d, alignment, math.ceil(duration * 30)):
        s = max(0.0, math.floor((a / 30 - AVATAR_LEAD) * AVATAR_FPS) / AVATAR_FPS)
        e = min(last, math.ceil(((b + 1) / 30 + AVATAR_TAIL) * AVATAR_FPS) / AVATAR_FPS)
        if blocks and s - blocks[-1][1] < AVATAR_MERGE:
            blocks[-1][1] = max(blocks[-1][1], e)
        else:
            blocks.append([s, e])
    return [[round(s, 2), round(e, 2)] for s, e in blocks], duration


def avatar_missing(blocks, takes):
    have = [p for t in takes if t.get('state') == 'succeeded' for p in t['blocks']]
    return [b for b in blocks if not any(s <= b[0] + 1e-6 and e >= b[1] - 1e-6 for s, e in have)]


def avatar_scene_sounds(d, cache, blocks, pre):
    """scene-NN.wav: `pre` s of silence (the take's AVATAR_PRE) + the block's words (48 kHz mono PCM — no mp3 padding to shift a scene)."""
    wav = cache / 'narration-48k.wav'
    if not wav.is_file():
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(d / 'voice' / 'narration.mp3'), '-ar', '48000',
                        '-ac', '1', '-c:a', 'pcm_s16le', str(wav)], check=True, timeout=300)
    files = []
    for i, (s, e) in enumerate(blocks):
        f = cache / f'scene-{i:02}.wav'
        if not f.is_file():
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(wav), '-af',
                            f'atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS,adelay={round(pre * 1000)}:all=1',
                            '-c:a', 'pcm_s16le', str(f)], check=True, timeout=300)
        files.append(f)
    return files


def avatar_locate(video, files):
    """Where every scene sound sits in the studio video's own sound (±1,5 s around the sum of the scene lengths) — only
    when HeyGen's video is not exactly the sum of the scenes. Runs under the media interpreter (numpy)."""
    import numpy as np

    def pcm(path):
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '16000', '-f', 's16le',
                              '-'], capture_output=True, check=True, timeout=300).stdout
        return np.frombuffer(raw, np.int16).astype(np.float32)
    out, starts, expected = pcm(video), [], 0.0
    for f in files:
        x = pcm(f)
        lo = max(0, int((expected - 1.5) * 16000))
        seg = out[lo:min(len(out), int((expected + 1.5) * 16000) + len(x))]
        n = 1 << int(np.ceil(np.log2(len(seg) + len(x))))
        corr = np.fft.irfft(np.fft.rfft(seg, n) * np.conj(np.fft.rfft(x, n)), n)[:len(seg) - len(x) + 1]
        start = (lo + int(np.argmax(corr))) / 16000
        starts.append(round(start, 4))
        expected = start + len(x) / 16000
    return starts


def avatar_block_take(d, a, take, cfg, ledger_path, cancel):
    """One HeyGen studio video for take['blocks']. The request is sent once (intent → receipt, as a whole-voice take);
    the video goes to avatar/<take['video']>, every scene's start is recorded and the take marked succeeded."""
    import urllib.request
    from factory.providers import find_value, ready_audio_asset
    from heygen import mcp_call
    cache = d / 'paid' / 'avatar' / take['call_id']
    cache.mkdir(parents=True, exist_ok=True)
    receipt, intent = cache / 'generation.json', cache / 'generation-intent.json'
    files = avatar_scene_sounds(d, cache, take['blocks'], take_pre(take))
    if not receipt.exists():
        if intent.exists():
            raise Fail('Генерация HeyGen уже отправлялась с неопределённым результатом (callbackId ' + take['call_id'] +
                       '). Не отправлять снова: сверить по существующему ID и сообщить владельцу.')
        assets_file = cache / 'assets-private.json'
        assets = load(assets_file, {})

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        for f in files:
            if f.name in assets:
                continue
            checksum = sha(f)
            upload = mcp_call('create_asset_upload', {'filename': f.name, 'contentType': 'audio/wav',
                                                      'sizeBytes': f.stat().st_size, 'checksumSha256': checksum},
                              cache / ('create-upload-' + f.stem), cancel)
            asset_id = find_value(upload, ['asset_id', 'assetId'])
            url = find_value(upload, ['upload_url', 'uploadUrl'])
            headers = find_value(upload, ['upload_headers', 'uploadHeaders']) or {}
            if not asset_id or not url:
                raise Fail('HeyGen не вернул данные загрузки')
            request = urllib.request.Request(url, data=f.read_bytes(), headers=headers, method='PUT')
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=120) as response:
                if response.status != 200:
                    raise Fail('Загрузка голоса в HeyGen не удалась')
            mcp_call('complete_asset_upload', {'assetId': asset_id, 'checksumSha256': checksum},
                     cache / ('complete-upload-' + f.stem), cancel)
            assets[f.name] = asset_id
            dump(assets_file, assets)
        for f in files:
            if not ready_audio_asset(mcp_call('get_asset', {'assetId': assets[f.name]}, cache / 'asset-status', cancel),
                                     assets[f.name]):
                raise Waiting('HeyGen ещё принимает аудио; повтори obr avatar позже')
        request = {'scenes': [{'type': 'avatar_video', 'input': {'type': 'avatar', 'avatar_id': cfg['look_id'],
                                                                 'audio_asset_id': assets[f.name],
                                                                 'engine': {'type': cfg.get('engine') or 'avatar_iii'}}} for f in files],
                   'aspectRatio': '9:16', 'resolution': '1080p', 'callbackId': take['call_id'],
                   'title': 'Own B-roll ' + a.slug + ' (blocks)'}
        dump(intent, request)
        event(d, 'avatar-submit', call_id=take['call_id'], blocks=len(files))
        generated = mcp_call('create_video_from_studio', request, cache / 'create-video', cancel)
        dump(receipt, generated)
    video_id = find_value(load(receipt), ['video_id', 'videoId', 'id'])
    if not video_id:
        raise Fail('В квитанции HeyGen нет ID видео')
    with Lock(d / 'paid' / '.avatar.lock'):
        ledger = load(ledger_path)
        for t in ledger['takes']:
            if t['call_id'] == take['call_id']:
                t['video_id'] = video_id
        dump(ledger_path, ledger)
    deadline = time.monotonic() + a.wait
    while True:
        state = mcp_call('get_video', {'videoId': video_id}, cache / f'video-status-{int(time.time())}', cancel)
        status = find_value(state, ['status'])
        if status == 'failed':
            raise Fail('HeyGen сообщил об ошибке генерации; ID сохранён: ' + str(video_id))
        if status == 'completed':
            break
        if time.monotonic() > deadline:
            raise Waiting(f'Аватар HeyGen {video_id}: {status}. Повтори obr avatar позже; новая генерация не создаётся.')
        time.sleep(30)
    url = find_value(state, ['video_url', 'videoUrl', 'url'])
    if not url or not url.startswith('https://'):
        raise Fail('HeyGen не вернул ссылку на видео')
    video = d / 'avatar' / take['video']
    partial = video.with_suffix('.partial.mp4')
    with urllib.request.urlopen(url, timeout=300) as response, partial.open('wb') as handle:
        shutil.copyfileobj(response, handle)
    os.replace(partial, video)
    lengths = [e - s + take_pre(take) for s, e in take['blocks']]
    if abs(video_info(video)['duration'] - sum(lengths)) <= 0.06:
        starts = [round(sum(lengths[:i]), 3) for i in range(len(lengths))]
        located = 'lengths'
    else:
        p = subprocess.run([MEDIA_PY, __file__, '_avatar_locate', str(video), *map(str, files)], capture_output=True,
                           text=True, timeout=600, env=media_env())
        if p.returncode:
            raise Fail('Не нашёл сцены в видео HeyGen: ' + (p.stderr or p.stdout)[-500:])
        starts, located = json.loads(p.stdout.strip().splitlines()[-1])['starts'], 'sound'
    with Lock(d / 'paid' / '.avatar.lock'):
        ledger = load(ledger_path)
        for t in ledger['takes']:
            if t['call_id'] == take['call_id']:
                t.update(state='succeeded', video_sha256=sha(video), scene_starts=starts, located=located,
                         completed_at=now())
        dump(ledger_path, ledger)
    event(d, 'avatar-blocks', video_id=video_id, blocks=len(files), seconds=round(sum(lengths), 2))


def avatar_rebuild(d, takes, duration, output):
    """avatar-original.mp4 from the block takes: each second of a block from the newest take that covers it, a frozen
    frame of the nearest block between the blocks, the narration as the sound. Frames of HeyGen's 25 fps throughout."""
    work = d / 'avatar' / 'work'
    work.mkdir(parents=True, exist_ok=True)
    F = AVATAR_FPS
    total = math.ceil(duration * F) + 1
    partial = output.with_suffix('.partial.mp4')
    if not any(t['blocks'] for t in takes):   # the presenter is never on screen: nothing to pay for
        checked(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=black:s=1080x1920:r={F}',
                 '-i', str(d / 'voice' / 'narration.mp3'), '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-crf', '14',
                 '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-t', f'{duration:.3f}', str(partial)],
                d, 600, d / 'logs' / 'avatar-blocks.log', what='Аватар: пустая дорожка')
        os.replace(partial, output)
        return [[0, total, False]]
    sources, pieces = [], []
    for t in takes:   # creation order: a later take wins where two overlap
        src = work / (Path(t['video']).stem + f'-{F}.mp4')
        if not src.is_file():
            checked(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(d / 'avatar' / t['video']), '-an', '-vf',
                     f'fps={F},setpts=N/{F}/TB', '-c:v', 'libx264', '-crf', '12', '-preset', 'fast', '-g', '1',
                     str(src)], d, 900, d / 'logs' / 'avatar-blocks.log', what='Аватар: кадры сцен')
        sources.append(src)
        for (s, e), st in zip(t['blocks'], t['scene_starts']):
            pieces.append((round(s * F), round(e * F), len(sources) - 1, round((st + take_pre(t)) * F)))
    segs = []   # [out_from, out_to, source, source_from]; source None = between the blocks
    edges = sorted({0, total, *(min(total, p[0]) for p in pieces), *(min(total, p[1]) for p in pieces)})
    for f0, f1 in zip(edges, edges[1:]):
        cover = [p for p in pieces if p[0] <= f0 and p[1] >= f1]
        if not cover:
            segs.append([f0, f1, None, None])
            continue
        s, e, src, sf = cover[-1]
        frm = sf + f0 - s
        if segs and segs[-1][2] == src and segs[-1][1] == f0 and segs[-1][3] + segs[-1][1] - segs[-1][0] == frm:
            segs[-1][1] = f1
        else:
            segs.append([f0, f1, src, frm])
    chains = []
    for i, (f0, f1, src, frm) in enumerate(segs):
        if src is not None:
            chains.append(f'[{src}:v]trim=start_frame={frm}:end_frame={frm + f1 - f0},setpts=PTS-STARTPTS[s{i}]')
            continue
        nxt = next((x for x in segs[i + 1:] if x[2] is not None), None)
        prv = next((x for x in reversed(segs[:i]) if x[2] is not None), None)
        src, frm = (nxt[2], nxt[3]) if nxt else (prv[2], prv[3] + prv[1] - prv[0] - 1)
        chains.append(f'[{src}:v]trim=start_frame={frm}:end_frame={frm + 1},setpts=PTS-STARTPTS,'
                      f'tpad=stop_mode=clone:stop={f1 - f0 - 1}[s{i}]')
    graph = ';'.join(chains) + ';' + ''.join(f'[s{i}]' for i in range(len(segs))) + \
        f'concat=n={len(segs)}:v=1:a=0,fps={F},format=yuv420p[v]'
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-y', *sum((['-i', str(s)] for s in sources), []),
             '-i', str(d / 'voice' / 'narration.mp3'), '-filter_complex', graph, '-map', '[v]', '-map', f'{len(sources)}:a',
             '-c:v', 'libx264', '-crf', '14', '-preset', 'medium', '-c:a', 'aac', '-b:a', '192k', '-t', f'{duration:.3f}',
             str(partial)], d, 1800, d / 'logs' / 'avatar-blocks.log', what='Аватар: сборка из сцен')
    os.replace(partial, output)
    return [s[:2] + [s[2] is not None] for s in segs]


def avatar_by_blocks_cmd(a, d):
    import threading
    voice = d / 'voice' / 'narration.mp3'
    cfg = job_profile(d)['avatar']
    audio_sha = sha(voice)
    blocks, duration = avatar_blocks(d)
    ledger_path = d / 'paid' / 'avatar.json'
    output = d / 'avatar' / 'avatar-original.mp4'
    record_path = d / 'avatar' / 'blocks.json'
    cancel = threading.Event()
    with Lock(d / 'paid' / '.avatar.lock'):
        ledger = load(ledger_path, {'takes': []})
        if any(t['audio_sha256'] != audio_sha for t in ledger['takes']) and not a.approve_new_take:
            raise Fail('Аватар для этого заказа уже заказан по другому голосу. Новый аватар = повторная оплата: нужно явное согласие владельца (--approve-new-take).')
        takes = [t for t in ledger['takes'] if t['audio_sha256'] == audio_sha]
        pending = next((t for t in takes if t.get('state') != 'succeeded'), None)
        if pending is None:
            missing = avatar_missing(blocks, takes)
            if missing:
                call_id = str(uuid.uuid4())
                pending = {'mode': 'blocks', 'input_hash': digest({'audio_sha256': audio_sha, 'avatar': cfg, 'blocks': missing,
                                                                   'pre': AVATAR_PRE, 'aspectRatio': '9:16',
                                                                   'resolution': '1080p'}),
                           'audio_sha256': audio_sha, 'blocks': missing, 'pre': AVATAR_PRE, 'video': f'blocks-{call_id[:8]}.mp4',
                           'call_id': call_id, 'created_at': now(), 'top_up': bool(takes)}
                ledger['takes'].append(pending)
                dump(ledger_path, ledger)
    if pending is not None:
        avatar_block_take(d, a, pending, cfg, ledger_path, cancel)
        return avatar_by_blocks_cmd(a, d)   # an older pending take may not cover blocks the montage added since
    # владелец 25.11, путь Сергея: без блоков ведущей журнал оплат не создаётся — пустая дорожка avatar_rebuild, HeyGen не зовётся
    takes = [t for t in load(ledger_path, {'takes': []})['takes'] if t['audio_sha256'] == audio_sha and t.get('state') == 'succeeded']
    pres = sorted({take_pre(t) for t in takes})   # one value as before, so an old order's key does not change
    key = digest({'takes': [[t['call_id'], t['video_sha256'], t['scene_starts']] for t in takes], 'audio': audio_sha,
                  'duration': duration, 'pre': pres[0] if len(pres) == 1 else (pres or AVATAR_PRE_OLD)})
    record = load(record_path, {})
    seconds = round(sum(e - s + take_pre(t) for t in takes for s, e in t['blocks']), 2)
    if record.get('key') == key and output.is_file() and sha(output) == record.get('sha256'):
        return {'video': str(output), 'sha256': record['sha256'], 'mode': 'blocks', 'blocks': blocks,
                'generated_seconds': seconds, 'reused': True}
    segments = avatar_rebuild(d, takes, duration, output)
    dump(record_path, {'key': key, 'sha256': sha(output), 'blocks': blocks, 'takes': [t['call_id'] for t in takes],
                       'generated_seconds': seconds, 'voice_seconds': round(duration, 2), 'segments': segments,
                       'built_at': now()})
    event(d, 'avatar', mode='blocks', blocks=len(blocks), generated_seconds=seconds, voice_seconds=round(duration, 2))
    return {'video': str(output), 'sha256': sha(output), 'mode': 'blocks', 'blocks': blocks, 'generated_seconds': seconds,
            'voice_seconds': round(duration, 2), 'reused': False}


def cmd_avatar(a):
    sys.path.insert(0, str(APP))
    import threading
    import urllib.request
    from factory.providers import find_value, ready_audio_asset
    from heygen import mcp_call  # direct HeyGen MCP: no Codex in the mode (owner 2026-10-02)
    d = jobdir(a.slug)
    voice = d / 'voice' / 'narration.mp3'
    if not voice.is_file():
        raise Fail('Аватар создаётся только по готовому голосу (obr voice)')
    prevoice_gate(d)
    if avatar_by_blocks(d):
        return avatar_by_blocks_cmd(a, d)
    cfg = job_profile(d)['avatar']
    audio_sha = sha(voice)
    ih = digest({'audio_sha256': audio_sha, 'avatar': cfg, 'aspectRatio': '9:16', 'resolution': '1080p'})
    ledger_path = d / 'paid' / 'avatar.json'
    cancel = threading.Event()
    output = d / 'avatar' / 'avatar-original.mp4'
    with Lock(d / 'paid' / '.avatar.lock'):
        ledger = load(ledger_path, {'takes': []})
        take = next((t for t in ledger['takes'] if t['input_hash'] == ih), None)
        if take is None:
            if ledger['takes'] and not a.approve_new_take:
                raise Fail('Аватар для этого заказа уже заказан по другому голосу. Новый аватар = повторная оплата: нужно явное согласие владельца (--approve-new-take).')
            take = {'input_hash': ih, 'audio_sha256': audio_sha, 'call_id': str(uuid.uuid4()), 'created_at': now()}
            ledger['takes'].append(take)
            dump(ledger_path, ledger)
        if take.get('state') == 'succeeded' and output.is_file() and sha(output) == take.get('video_sha256'):
            return {'video': str(output), 'sha256': take['video_sha256'], 'reused': True}
        cache = d / 'paid' / 'avatar' / take['call_id']
        cache.mkdir(parents=True, exist_ok=True)
        receipt = cache / 'generation.json'
        intent = cache / 'generation-intent.json'
        if not receipt.exists():
            if intent.exists():
                raise Fail('Генерация HeyGen уже отправлялась с неопределённым результатом (callbackId ' + take['call_id'] +
                           '). Не отправлять снова: сверить по существующему ID и сообщить владельцу.')
            upload_file = cache / 'upload-private.json'
            if upload_file.exists():
                upload = load(upload_file)
            else:
                upload = mcp_call('create_asset_upload', {'filename': 'narration.mp3', 'contentType': 'audio/mpeg',
                                                          'sizeBytes': voice.stat().st_size, 'checksumSha256': audio_sha},
                                  cache / 'create-upload', cancel)
                dump(upload_file, upload)
            asset_id = find_value(upload, ['asset_id', 'assetId'])
            url = find_value(upload, ['upload_url', 'uploadUrl'])
            headers = find_value(upload, ['upload_headers', 'uploadHeaders']) or {}
            if not asset_id or not url:
                raise Fail('HeyGen не вернул данные загрузки')
            if not (cache / 'upload-completed.json').exists():
                class NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, *args, **kwargs):
                        return None
                request = urllib.request.Request(url, data=voice.read_bytes(), headers=headers, method='PUT')
                with urllib.request.build_opener(NoRedirect()).open(request, timeout=120) as response:
                    if response.status != 200:
                        raise Fail('Загрузка голоса в HeyGen не удалась')
                completed = mcp_call('complete_asset_upload', {'assetId': asset_id, 'checksumSha256': audio_sha},
                                     cache / 'complete-upload', cancel)
                dump(cache / 'upload-completed.json', completed)
            status = mcp_call('get_asset', {'assetId': asset_id}, cache / 'asset-status', cancel)
            if not ready_audio_asset(status, asset_id):
                raise Waiting('HeyGen ещё принимает аудио; повтори obr avatar позже')
            request = {'avatarId': cfg['look_id'], 'audioAssetId': asset_id, 'engine': {'type': cfg.get('engine') or 'avatar_iii'},
                       'aspectRatio': '9:16', 'resolution': '1080p', 'outputFormat': 'mp4',
                       'callbackId': take['call_id'], 'title': 'Own B-roll ' + a.slug}
            dump(intent, request)
            event(d, 'avatar-submit', call_id=take['call_id'])
            generated = mcp_call('create_video_from_avatar', request, cache / 'create-video', cancel)
            dump(receipt, generated)
        generated = load(receipt)
        video_id = find_value(generated, ['video_id', 'videoId', 'id'])
        if not video_id:
            raise Fail('В квитанции HeyGen нет ID видео')
        take['video_id'] = video_id
        dump(ledger_path, ledger)
    deadline = time.monotonic() + a.wait
    while True:
        state = mcp_call('get_video', {'videoId': video_id}, cache / f'video-status-{int(time.time())}', cancel)
        status = find_value(state, ['status'])
        if status == 'failed':
            raise Fail('HeyGen сообщил об ошибке генерации; ID сохранён: ' + str(video_id))
        if status == 'completed':
            break
        if time.monotonic() > deadline:
            raise Waiting(f'Аватар HeyGen {video_id}: {status}. Повтори obr avatar позже; новая генерация не создаётся.')
        time.sleep(45)
    url = find_value(state, ['video_url', 'videoUrl', 'url'])
    if not url or not url.startswith('https://'):
        raise Fail('HeyGen не вернул ссылку на видео')
    partial = output.with_suffix('.partial.mp4')
    with urllib.request.urlopen(url, timeout=300) as response, partial.open('wb') as handle:
        shutil.copyfileobj(response, handle)
    os.replace(partial, output)
    with Lock(d / 'paid' / '.avatar.lock'):
        ledger = load(ledger_path)
        for t in ledger['takes']:
            if t['input_hash'] == ih:
                t.update(state='succeeded', video_sha256=sha(output), completed_at=now())
        dump(ledger_path, ledger)
    event(d, 'avatar', video_id=video_id)
    return {'video': str(output), 'sha256': sha(output), 'heygen_video_id': video_id, 'reused': False}


# ---------- montage, final composition, QA, delivery ----------

def build_shots(d, montage, total_frames):
    segments = montage.get('segments') or []
    if len(segments) < 4:
        raise Fail('montage.json: нужно не меньше 4 сегментов')
    starts, _, source = resolve(d, segments)
    if source != 'alignment':
        raise Fail('Монтаж собирается только по реальным словам голоса (obr align)')
    frames = [0] + [round(s * 30) for s in starts[1:]] + [total_frames]
    shots, seen = [], []
    for i, seg in enumerate(segments):
        mode, chapter = seg.get('mode'), seg.get('chapter')
        if mode not in ('A', 'V', 'S') or not CHAPTER.fullmatch(chapter or ''):
            raise Fail(f'Сегмент {i}: mode A/V/S и chapter a-z0-9_-')
        if seen and seen[-1] != chapter and chapter in seen:
            raise Fail(f'Глава {chapter} прерывается: главы должны идти непрерывно')
        if not seen or seen[-1] != chapter:
            seen.append(chapter)
        start, end = frames[i], frames[i + 1]
        if end - start < 9:
            raise Fail(f'Сегмент {i} короче 0,3 с')
        y, h = CAPTION_BANDS[mode]
        # Owner 2026-10-14 on xVOYn6RX5Gg-fix1: «на реальной вставке мы замылили субтитры, но наши поставили ниже — не
        # красиво». A V segment over a full-frame donor clip carries the box of its blurred donor captions (lite.py
        # foundation): our captions stand exactly on it and cover it.
        if mode == 'V' and seg.get('caption_y') is not None:
            cy, ch = int(seg['caption_y']), int(seg.get('caption_h') or h)
            if not (600 <= cy and 60 <= ch <= 300 and cy + ch <= 1700):
                raise Fail(f'Сегмент {i}: caption_y {cy} / caption_h {ch} вне кадра титров (y ≥ 600, h 60–300, низ ≤ 1700)')
            y, h = cy, ch
        shots.append({'id': f'shot{i:02}', 'chapter': chapter, 'label': chapter, 'mode': mode,
                      'start_frame': start, 'end_frame': end, 'start': start / 30, 'end': end / 30,
                      'duration': (end - start) / 30, 'source_start': start / 30, 'source_end': end / 30,
                      'plan_index': i, 'caption_y': y, 'caption_h': h, 'reason': seg.get('reason', '')})
    return shots


def backdrop_key(path):
    out = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-vf', 'crop=1080:960:0:960,scale=270:240',
                          '-f', 'md5', '-'], capture_output=True, check=True, timeout=600).stdout.decode().strip()
    return out


def cmd_assemble(a):
    import scene_plan
    d = jobdir(a.slug)
    scene_plan.require(sys.modules[__name__], d, assets=True, timing=True, complete=True)
    free_space()
    if avatar_by_blocks(d) and (d / 'voice' / 'alignment.json').is_file():
        # the presenter's blocks of this montage: an edition that shows her elsewhere gets only the missing blocks
        cmd_avatar(argparse.Namespace(slug=a.slug, wait=1500, approve_new_take=False))
    for required in ['montage.json', 'voice/alignment.json', 'voice/narration.mp3', 'avatar/avatar-original.mp4',
                     'broll/renders/broll.mp4', 'broll/render.json']:
        if not (d / required).is_file():
            raise Fail('Для сборки нужен ' + required)
    render = load(d / 'broll' / 'render.json')
    if render['sha256'] != sha(d / 'broll' / 'renders' / 'broll.mp4') or not render.get('voice_bound'):
        raise Fail('B-roll отрендерен не по реальному голосу; obr retime → obr broll-render')
    # Orders created after 2026-10-07: graphics are checked before assembly. A director's order (owner 2026-10-09)
    # has one critic, on the final.
    if load(d / 'job.json').get('broll_review') and not director_job(d):
        pre = load(d / 'reviews' / 'broll.json', {})
        scene_plan.gate_review(sys.modules[__name__], d, pre)
        import review_preview
        import review_flow
        preview = review_preview.current(sys.modules[__name__], d)
        expected = digest({'broll': render['sha256'], 'preview': preview['binding']}) if preview else None
        if pre.get('decision') != 'PASS' or not expected or pre.get('binding') != expected or pre.get('contract') != review_flow.policy_hash():
            raise Fail('Сборка — только после PASS текущего B-roll с титрами: obr preview <slug> → '
                       'observations-broll.json → obr self-check <slug> --media broll → obr review <slug> --role broll. '
                       'REVISE — исправь все названные и аналогичные места одним заходом, '
                       'obr broll-render, затем повтори эту цепочку.')
    log = d / 'logs' / 'assemble.log'
    code, tail = run([MEDIA_PY, __file__, '_assemble', a.slug], d, 7200, log, media_env())   # + face restore of A and S
    if code:
        masking = load(d / 'final' / 'sfx-masking.json', {})
        if masking.get('masking_failures'):
            raise Fail('Звуки мешают речи (final/sfx-masking.json): ' + '; '.join(
                f'#{r["n"]} {r["sound"]} {r["start"]:.2f} с — {r["problem"]} (звук {r["sfx_db"]}, голос {r["voice_db"]} LUFS)'
                for r in masking['masking_failures']) + '. Снизь gain_db или перенеси звук, затем снова obr assemble.')
        masking = load(d / 'final' / 'music-masking.json', {})
        if masking.get('masking_failures'):
            raise Fail('Музыка мешает речи (final/music-masking.json): ' + '; '.join(
                f'{r["second"]}–{r["second"] + 1} с — {r["problem"]} (музыка {r["music_db"]}, голос {r["voice_db"]} LUFS)'
                for r in masking['masking_failures'][:6]) + '. Снизь gain_db в broll/music.json'
                + (f' — хватит {masking["suggested_gain_db"]} (подложку голос приглушает, поэтому снижение складывается)'
                   if masking.get('suggested_gain_db') is not None else '') + ', затем снова obr assemble.')
        raise Fail('Сборка не удалась; журнал ' + str(log) + '\n' + tail)
    result = load(d / 'final' / 'assemble.json')
    event(d, 'assemble', shots=len(result['shots']), sfx=(result.get('sfx') or {}).get('cues', 0))
    sfx = result.get('sfx')
    return {'composition': str(d / 'final' / 'composition'), 'duration': result['duration'],
            'mode_seconds': result['mode_seconds'], 'mode_switches': result['mode_switches'],
            'captions': len(result['captions']), 'matte_reused': result['matte_reused'],
            'sfx': {'cues': sfx['cues'], 'per_10s': sfx['per_10s'], 'warnings': sfx['warnings'],
                    'closest_to_voice_lu': max((r['sfx_db'] - r['voice_db'] for r in sfx['rows'] if r['speech']), default=None),
                    'levels': [f'{r["start"]:.2f} {r["sound"]}: звук {r["sfx_db"]} / голос {r["voice_db"]} LUFS' for r in sfx['rows']]}
                   if sfx else None,
            'music': {'track': music['track'], 'drop': music['drop'], 'level_db': music['level_db'],
                      'gain_db': music.get('gain_db'), 'voice_offset_db': music.get('voice_offset_db', 0.0),
                      'closest_to_voice_lu': max((r['music_db'] - r['voice_db'] for r in music['rows'] if r['speech']), default=None)}
                     if (music := result.get('music')) else None}


CAPTION_MAX_PX = 948  # the Factory's caption fit width


def caption_width(font_path, size, text):
    """Width as rendered: the captions use font-weight 800 of the variable Manrope; measured at its default
    weight 200 (as the Factory make_captions does) a pair is ~1.5× narrower than on screen."""
    from PIL import ImageFont
    font = ImageFont.truetype(str(font_path), size)
    try:
        font.set_variation_by_axes([800])
    except (OSError, AttributeError, ValueError):
        pass
    return font.getlength(text)


def fit_captions(captions, words, font_path):
    """Two-word captions that do not fit at full size are split at the second word's onset when both halves
    keep 6 frames; anything still too wide gets a font size measured at the real weight (order q3DoYC8oUwk:
    «полностью бесплатный», «проблемы, доказательства» ran into the frame edges)."""
    timed = [w for w in words if 'start' in w and 'end' in w]
    out, split, refit = [], 0, 0
    for c in captions:
        size = 84 if c['mode'] == 'S' else 94
        parts = [dict(c)]
        tokens = c['text'].split()
        if len(tokens) == 2 and caption_width(font_path, size, c['text']) > CAPTION_MAX_PX:
            second = next((w for w in timed if c['start'] <= w['start'] < c['end'] and norm(w['word']) == norm(tokens[1])), None)
            if second is not None:
                cut = math.floor(second['start'] * 30 + 1e-7) / 30
                if round((cut - c['start']) * 30) >= 6 and round((c['end'] - cut) * 30) >= 6:
                    parts = [dict(c, text=tokens[0].strip(' ,.—:'), end=cut), dict(c, text=tokens[1].strip(' ,.—:'), start=cut)]
                    split += 1
        for p in parts:
            width = caption_width(font_path, size, p['text'])
            fitted = size if width <= CAPTION_MAX_PX else math.floor(size * CAPTION_MAX_PX / width)
            if fitted != p['font_size']:
                refit += 1
            p['font_size'] = fitted
            out.append(p)
    return out, {'split': split, 'refit': refit}


def caption_timeline(d, alignment, font, source):
    """One caption/layout generator for the early preview and the final assembly."""
    sys.path.insert(0, str(APP))
    from factory.media_pipeline import align_layout_cuts, validate_timeline, make_captions, repair_short_captions
    from factory.media_background import style_captions
    total = math.ceil(alignment['provenance']['duration'] * 30)
    shots = build_shots(d, load(d / 'montage.json'), total)
    words = [w for w in alignment['word_segments'] if 'start' in w and 'end' in w]
    align_layout_cuts(shots, words)
    validate_timeline(shots, total)
    captions = make_captions(alignment['word_segments'], shots, font)
    captions = repair_short_captions(captions, alignment['word_segments'], shots, font)
    captions, fit = fit_captions(captions, alignment['word_segments'], font)
    return shots, style_captions(source, captions), fit


def media_assemble(slug):
    """Runs under the media interpreter: factory normalize, matte, captions and compose."""
    sys.path.insert(0, str(APP))
    from factory.media_pipeline import align_layout_cuts, validate_timeline, make_captions, repair_short_captions, compose
    from factory.media_background import style_captions
    d = jobdir(slug)
    job = load(d / 'job.json')
    alignment_path = d / 'voice' / 'alignment.json'
    alignment = load(alignment_path)
    if alignment['provenance']['audio_sha256'] != sha(d / 'voice' / 'narration.mp3'):
        raise Fail('Выравнивание относится к другому голосу')
    duration = alignment['provenance']['duration']
    total = math.ceil(duration * 30)
    final = d / 'final'
    cache = final / 'cache'
    cache.mkdir(parents=True, exist_ok=True)
    comp = final / 'composition'
    if comp.exists():
        shutil.rmtree(comp)
    assets = comp / 'assets'
    assets.mkdir(parents=True)
    link_or_copy(d / 'broll' / 'renders' / 'broll.mp4', assets / 'donor-clean.mp4')
    shutil.copyfile(d / 'voice' / 'narration.mp3', assets / 'narration.mp3')
    profile = json.loads(PROFILE.read_text())
    replay = profile['production']['accepted_replays']['zhilnikov-v2']
    for name in ['Manrope.ttf', 'gsap.min.js']:
        ref = replay['composition/assets/' + name]
        if sha(ref['path']) != ref['sha256']:
            raise Fail('Общий ресурс изменился: ' + name)
        shutil.copyfile(ref['path'], assets / name)
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(assets / 'narration.mp3'), '-af',
                    'loudnorm=I=-15:TP=-1.5:LRA=11', '-ar', '48000', '-ac', '2', '-y', str(assets / 'voice-master.wav')],
                   check=True, timeout=300)
    (final / 'sfx-masking.json').unlink(missing_ok=True)
    (final / 'music-masking.json').unlink(missing_ok=True)
    sfx_report, music_report = mix_sfx(d, assets, total / 30)
    original = d / 'avatar' / 'avatar-original.mp4'
    # owner 2026-10-17: the smooth presenter (motion-drawn 30 fps); the Factory normalisation only when it fails
    normalized = smooth_avatar(d) or cache / f'avatar-iii-{sha(original)[:16]}-{total}.mp4'
    if not normalized.is_file():
        subprocess.run([MEDIA_PY, str(FACTORY / 'media_normalize.py'), '--input', str(original), '--output', str(normalized),
                        '--duration', str(duration)], check=True, timeout=900, env=media_env())
    link_or_copy(normalized, assets / 'avatar-iii.mp4')
    look = job['profile']['avatar']['look_id']
    # Owner 2026-10-15: «сделай, чтобы восстановление было на всех, и не только где она на весь экран». The avatar itself
    # is restored on every frame where the presenter is seen (A and S, ±1 frame) before the S matte and the compose, so
    # both the full-screen shots and the window under the graphics get the restored face; composition-clean carries the
    # same restored avatar, the Factory pixel QA compares like with like, and design_patch does not restore again.
    restore = (PRESENTERS.get(look) or {}).get('restore')
    face_frames = presenter_frames(d, alignment, total) if restore else []   # владелец 25.11, путь Сергея: ведущей нет в кадре — лицо не трогаем
    restored = face_restore(d, comp, face_frames, restore) if face_frames else None
    framing = ([] if look == DEFAULT_LOOK else ['--crop', LOOK_CROPS[look]] if look in LOOK_CROPS
               else ['--framing', 'full_frame_fit'])
    # The mode's copy of the Factory matte: exact backdrop frame index (the Factory one lagged a frame on some
    # frames and showed the previous scene behind the presenter after a V → S cut). Its hash is in the cache key.
    matte_tool = CODE / 'tools' / 'media_matte_obr.py'
    avatar_sha = sha(assets / 'avatar-iii.mp4')   # the restored avatar when the presenter has `restore`
    key = digest({'avatar': avatar_sha, 'backdrop_lower_half': backdrop_key(assets / 'donor-clean.mp4'), 'framing': framing,
                  'matte_tool': sha(matte_tool)})[:20]
    matte = cache / f'avatar-rounded-scene-{key}.mp4'
    reused = matte.is_file()
    if not reused and not presenter_frames(d, alignment, total):
        # владелец 25.11, путь Сергея: ведущей нет в кадре — маска не нужна, вместо неё сам B-roll
        shutil.copyfile(assets / 'donor-clean.mp4', matte)
    if not matte.is_file():
        # The presenter layers do not depend on the B-roll: after the first assemble a B-roll change only re-composites
        # them (≈ 1 min instead of ≈ 4).
        layers = ['--layers', str(cache / ('avatar-layers-' + digest({'avatar': avatar_sha, 'matte_tool': sha(matte_tool),
                                                                      **({'framing': framing} if framing else {})})[:20]))]
        # 2026-10-25: the layers also for the looks with a crop (the ResNet50 pass is ~40 min on the CPU; the laptop GPU
        # pass lands there too). Only the full-frame fit has no matte.
        subprocess.run([MEDIA_PY, str(matte_tool), '--input', str(assets / 'avatar-iii.mp4'),
                        '--output', str(matte), '--backdrop', str(assets / 'donor-clean.mp4')] + framing
                       + ([] if framing[:1] == ['--framing'] else layers),
                       check=True, timeout=7200, env=media_env())   # 2026-10-25 RVM ResNet50: ~0.9 s a frame
    link_or_copy(matte, assets / 'avatar-rounded-scene.mp4')
    shots, captions, captions_fit = caption_timeline(d, alignment, assets / 'Manrope.ttf', assets / 'donor-clean.mp4')
    caption_ju_place(d, captions)
    words = [w for w in alignment['word_segments'] if 'start' in w and 'end' in w]
    out = compose({'output_dir': str(final), 'alignment': str(alignment_path), 'duration': duration, 'replay': True,
                   'shots': shots, 'captions': captions, 'script': load(d / 'script' / 'script.json')})
    caption_style(final / 'composition')
    caption_ju(d, final / 'composition')
    design = design_patch(d, final, out['shots'], load(d / 'montage.json'), words, restored=bool(restored))
    result = {'duration': out['duration'], 'shots': out['shots'], 'captions': out['captions'], 'design': design,
              'face_restore': {k: restored.get(k) for k in ('tool', 'frames_windows', 'window_frames', 'restored_distinct',
                                                            'no_face', 'face_window', 'seconds')} if restored else None,
              'mode_seconds': {m: round(sum(s['duration'] for s in out['shots'] if s['mode'] == m), 2) for m in 'AVS'},
              'mode_switches': sum(x['mode'] != y['mode'] for x, y in zip(out['shots'], out['shots'][1:])),
              'matte_reused': reused, 'captions_fit': captions_fit, 'broll_sha256': sha(assets / 'donor-clean.mp4'),
              'voice_sha256': sha(assets / 'narration.mp3'), 'avatar_sha256': sha(assets / 'avatar-iii.mp4'),
              'master_sha256': sha(assets / 'narration-master.wav'), 'sfx': sfx_report, 'music': music_report,
              'assembled_at': now()}
    dump(final / 'assemble.json', result)


# Owner 2026-10-15 («наш шрифт очень бедно смотрится, у Ника красивее»; chose «Б» of four previews on xVOYn6RX5Gg-fix3):
# every caption in Playfair Display Italic 700 with a soft shadow instead of the outline. Applied to the Factory compose
# output before design_patch copies it to composition-clean, so the clean render and the final carry the same captions.
# Signs Playfair lacks (≈, →) fall back to Manrope. The caption fit still measures Manrope 800 — wider than this italic.
CAPTION_FONTS = ['playfair-display-cyrillic-700-italic.woff2', 'playfair-display-latin-700-italic.woff2']
CAPTION_CSS = (
    "/* obr caption style 2026-10-15 */"
    "@font-face{font-family:CapSerif;font-style:italic;font-weight:700;src:url('../assets/cap/playfair-display-cyrillic-700-italic.woff2') "
    "format('woff2');unicode-range:U+0400-04FF}"
    "@font-face{font-family:CapSerif;font-style:italic;font-weight:700;src:url('../assets/cap/playfair-display-latin-700-italic.woff2') "
    "format('woff2');unicode-range:U+0000-024F,U+2000-206F}"
    ".caption{font-family:CapSerif,Manrope;font-style:italic;font-weight:700;letter-spacing:0}"
    ".caption.light.outlined span{-webkit-text-stroke:0;text-shadow:0 3px 12px #000b,0 1px 3px #0009}"
    ".caption.ink.outlined span{-webkit-text-stroke:0}")


def caption_style(comp):
    """The owner's caption look over the Factory captions of every chapter composition (see CAPTION_CSS)."""
    (comp / 'assets' / 'cap').mkdir(exist_ok=True)
    for f in CAPTION_FONTS:
        shutil.copyfile(SAMPLE / 'assets' / 'fonts' / f, comp / 'assets' / 'cap' / f)
    for p in sorted((comp / 'compositions').glob('*.html')):
        html = p.read_text(encoding='utf-8')
        if 'obr caption style' in html or 'class="clip caption' not in html:
            continue
        if '</style>' not in html:
            raise Fail(f'{p.name}: нет <style> — стиль титров не наложить')
        temp = p.with_name(p.name + '.partial')
        temp.write_text(html.replace('</style>', CAPTION_CSS + '</style>', 1), encoding='utf-8')
        os.replace(temp, p)


# Owner 2026-10-23 («Проба 2 ок — вноси оформление Just User с ведущей в бой»): the headline at the top of the graphics
# (lite.py head_layer) replaces the captions of S and V; on the presenter (A) the captions stay, in Inter at the top
# like the headline. A V segment over a full-screen donor clip (caption_y — its blurred donor captions) keeps ours, in
# Inter, to cover them. Only for orders whose B-roll carries the look (broll/assets/justuser.css).
CAPTION_JU_FONTS = ['inter-cyrillic-wght-normal.woff2', 'inter-latin-wght-normal.woff2']
CAPTION_JU_CSS = (
    "/* obr caption ju 2026-10-23 */"
    "@font-face{font-family:JUInter;font-weight:100 900;src:url('../assets/cap/inter-cyrillic-wght-normal.woff2') "
    "format('woff2');unicode-range:U+0400-04FF}"
    "@font-face{font-family:JUInter;font-weight:100 900;src:url('../assets/cap/inter-latin-wght-normal.woff2') "
    "format('woff2');unicode-range:U+0000-024F,U+2000-206F}"
    ".caption.ju-a,.caption.ju-band{font-family:JUInter,Manrope!important;font-style:normal!important;"
    "font-weight:800!important;letter-spacing:-2px!important}"
    ".caption.ju-a span{text-shadow:0 3px 14px #0009,0 1px 3px #0008!important;font-size:.82em}"
    ".caption.ju-hide{display:none!important}")


CAPTION_JU_A_TOP = 170   # px: the presenter's captions at the top, where the headline stands over the graphics


def caption_ju_place(d, captions):
    """The presenter's (A) captions of a Just User order go to the top in the data, before compose: the composition
    draws them at c['y'] and the Factory pixel QA masks the same band (a CSS move left them outside its mask — QA FAIL,
    min PSNR 22.8 on DeuCRLHTrGs / U9JTlWEkJUY 23.10)."""
    if not (d / 'broll' / 'assets' / 'justuser.css').is_file():
        return
    for c in captions:
        if c.get('mode') == 'A':
            c['y'] = CAPTION_JU_A_TOP


def caption_ju(d, comp):
    if not (d / 'broll' / 'assets' / 'justuser.css').is_file():
        return
    segs = load(d / 'montage.json')['segments']
    starts = resolve(d, segs)[0]
    spans = [(a, b, s['mode'], s.get('caption_y') is not None) for s, a, b in zip(segs, starts, starts[1:] + [1e9])]

    def kind(t):
        for a, b, mode, band in spans:
            if a - .02 <= t < b - .02:
                return 'ju-a' if mode == 'A' else 'ju-band' if band else 'ju-hide'
        return 'ju-hide'

    (comp / 'assets' / 'cap').mkdir(exist_ok=True)
    for f in CAPTION_JU_FONTS:
        src = next(p for p in (d / 'broll' / 'assets' / 'fonts' / f, SAMPLE / 'assets' / 'fonts' / f) if p.is_file())
        shutil.copyfile(src, comp / 'assets' / 'cap' / f)
    index = (comp / 'index.html').read_text(encoding='utf-8')
    offsets = {m.group(1): float(m.group(2)) for m in re.finditer(
        r'data-composition-src="compositions/([^"]+)\.html" data-start="([0-9.]+)"', index)}
    for p in sorted((comp / 'compositions').glob('*.html')):
        html = p.read_text(encoding='utf-8')
        if 'obr caption ju' in html or 'class="clip caption' not in html:
            continue
        off = offsets.get(p.stem, 0.0)
        html = re.sub(r'class="clip caption([^"]*)" data-start="([0-9.]+)"',
                      lambda m: f'class="clip caption{m.group(1)} {kind(off + float(m.group(2)))}" data-start="{m.group(2)}"',
                      html)
        temp = p.with_name(p.name + '.partial')
        temp.write_text(html.replace('</style>', CAPTION_JU_CSS + '</style>', 1), encoding='utf-8')
        os.replace(temp, p)


def design_plan(montage):
    """Design fields of montage segments (owner's request 2026-10-02, Mozg Short tVGMNT6CMS0): `framing: close`
    on A — a closer shot of the presenter; `props` on A — up to 3 icons popping next to the face on their
    spoken words; `enter: slide` on S after V or A — the avatar panel slides up with a motion blur."""
    segments = montage.get('segments') or []
    for i, s in enumerate(segments):
        mode = s.get('mode')
        if s.get('framing') not in (None, 'close') or (s.get('framing') and mode != 'A'):
            raise Fail(f'Сегмент {i}: framing только "close" и только у A')
        if s.get('enter') not in (None, 'slide') or (s.get('enter') and (mode != 'S' or i == 0 or segments[i - 1].get('mode') == 'S')):
            raise Fail(f'Сегмент {i}: enter "slide" — только у S после V или A')
        props = s.get('props') or []
        if props and mode != 'A':
            raise Fail(f'Сегмент {i}: props — только у A (в S и V иконки рисует сам B-roll)')
        if len(props) > 3:
            raise Fail(f'Сегмент {i}: не больше 3 иконок')
        for p in props:
            icon = str(p.get('icon', ''))
            if not icon.startswith('assets/') or Path(icon).suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp', '.svg') or '..' in icon:
                raise Fail(f'Сегмент {i}: props.icon — картинка в broll/assets/ (png/jpg/webp/svg)')
            if not str(p.get('anchor', '')).strip() or p.get('side', 'left') not in ('left', 'right'):
                raise Fail(f'Сегмент {i}: props — anchor (слово речи) и side left/right')
    return segments


def word_time(words, phrase, lo, hi):
    """Start of the first occurrence of a phrase whose first word starts inside [lo, hi)."""
    for j, _ in phrase_hits(words, phrase):
        if lo - .05 <= float(words[j]['start']) < hi:
            return float(words[j]['start'])
    raise Fail(f'Фраза «{phrase}» не найдена в речи этого сегмента ({lo:.2f}–{hi:.2f} с)')


def design_patch(d, final, shots, montage, words, restored=False):
    """Applies the design fields to the composition made by the Factory compose. The untouched composition
    is kept as composition-clean: the Factory pixel QA checks its render, and obr qa proves the final equals
    it outside the returned frame windows. `restored`: the avatar was already restored before the compose
    (media_assemble, A and S frames) — its A frames are not restored a second time."""
    segments = design_plan(montage)
    comp, clean = final / 'composition', final / 'composition-clean'
    if clean.exists():
        shutil.rmtree(clean)
    presenter = PRESENTERS.get(job_profile(d)['avatar']['look_id']) or {}
    base, restore = a_frame_box(presenter.get('a_frame')), None if restored else presenter.get('restore')
    todo = [i for i, s in enumerate(segments)
            if s.get('framing') or s.get('enter') or s.get('props') or ((base or restore) and shots[i]['mode'] == 'A')]
    if not todo:
        return None
    # Media are hard links (read only); html/json are real copies, so patching comp never reaches the clean twin.
    shutil.copytree(comp, clean, copy_function=lambda s, t: shutil.copy2(s, t) if s.endswith(('.html', '.json')) else os.link(s, t))
    root = (comp / 'index.html').read_text(encoding='utf-8')
    starts = {m.group(1): float(m.group(2)) for m in re.finditer(r'<div id="(chapter\d+)"[^>]*?data-start="([\d.]+)"', root)}
    pages = {cid: (comp / 'compositions' / f'{cid}.html').read_text(encoding='utf-8') for cid in starts}
    avatars = []
    for cid, html in pages.items():
        for tag in re.findall(r'<video id="' + cid + r'-av\d+"[^>]*>', html):
            avatars.append((cid, re.search(r'id="([^"]+)"', tag).group(1), starts[cid] + float(re.search(r'data-start="([\d.]+)"', tag).group(1)), tag))
    tweens = {cid: [] for cid in starts}
    extra = {cid: [] for cid in starts}
    windows, applied = [], []
    (comp / 'assets' / 'props').mkdir(exist_ok=True)
    for i in todo:
        s, seg = shots[i], segments[i]
        t_start, t_end = s['start_frame'] / 30, s['end_frame'] / 30
        match = [a for a in avatars if abs(a[2] - t_start) < 1.5 / 30]
        if len(match) != 1:
            raise Fail(f'Сегмент {i}: аватар этого плана не найден в композиции')
        cid, eid, abs_start, tag = match[0]
        local = abs_start - starts[cid]
        if base and s['mode'] == 'A' and seg.get('framing') != 'close':
            if A_GEOMETRY_STYLE not in tag:
                raise Fail(f'Сегмент {i}: геометрия A в композиции изменилась — кадр ведущего не наложен')
            left, top, width, height = base
            style = f'position:absolute;left:{left:.1f}px;top:{top:.1f}px;width:{width:.1f}px;height:{height:.1f}px'
            pages[cid] = pages[cid].replace(tag, re.sub(r'style="[^"]*"', f'style="{style}"', tag))
            windows.append([s['start_frame'], s['end_frame'] - 1])
            applied.append({'segment': i, 'a_frame': [round(v, 1) for v in base]})
        if seg.get('framing') == 'close':
            close = (PRESENTERS.get(job_profile(d)['avatar']['look_id']) or {}).get('closeup')
            if not close:
                raise Fail(f'Сегмент {i}: крупный план для этого ведущего не настроен (presenters.json → closeup); framing close не используй')
            if A_GEOMETRY_STYLE not in tag:
                raise Fail(f'Сегмент {i}: геометрия A в композиции изменилась — крупный план не наложен')
            z, (cx, cy) = close[0], (close[1], close[2])
            left, top, width, height = base or A_GEOMETRY_BOX  # the close-up zooms the presenter's own A frame
            style = (f'position:absolute;left:{cx - (cx - left) * z:.1f}px;top:{cy - (cy - top) * z:.1f}px;'
                     f'width:{width * z:.1f}px;height:{height * z:.1f}px')
            pages[cid] = pages[cid].replace(tag, re.sub(r'style="[^"]*"', f'style="{style}"', tag))
            windows.append([s['start_frame'], s['end_frame'] - 1])
            applied.append({'segment': i, 'framing': 'close', 'zoom': z})
        if seg.get('enter') == 'slide':
            tweens[cid].append(f"tl.fromTo('#{eid}',{{y:520,filter:'blur(14px)'}},{{y:0,filter:'blur(0px)',duration:.3,"
                               f"ease:'power3.out',immediateRender:false}},{local:.4f});")
            windows.append([s['start_frame'], min(s['start_frame'] + 10, s['end_frame'] - 1)])
            applied.append({'segment': i, 'enter': 'slide'})
        for k, p in enumerate(seg.get('props') or []):
            # the icon must live at least 0.4 s inside its A segment, or it would flash on the cut
            t = word_time(words, p['anchor'], t_start, t_end - .4)
            src = inside(d / 'broll', p['icon'])
            if not src.is_file():
                raise Fail('Нет файла иконки: broll/' + p['icon'])
            name = f'{i}-{k}{src.suffix.lower()}'
            shutil.copyfile(src, comp / 'assets' / 'props' / name)
            side = p.get('side', 'left')
            same = sum(1 for q in (seg.get('props') or [])[:k] if q.get('side', 'left') == side)
            x, y = (80 if side == 'left' else 760) + same * 30, 990 + same * 150
            pid = f'{cid}-prop{i}x{k}'
            extra[cid].append(f'<div id="{pid}" style="position:absolute;left:{x}px;top:{y}px;width:240px;height:240px;border-radius:54px;'
                              f'background:#fff;box-shadow:0 18px 40px rgba(0,0,0,.35);display:flex;align-items:center;justify-content:center;'
                              f'opacity:0;z-index:6"><img src="assets/props/{name}" alt="" style="width:168px;height:168px;object-fit:contain"></div>')
            lt, le, rot = t - starts[cid], t_end - starts[cid], (-8 if side == 'left' else 8)
            tweens[cid].append(f"tl.fromTo('#{pid}',{{opacity:0,scale:.4,rotation:{rot * 2}}},{{opacity:1,scale:1,rotation:{rot},"
                               f"duration:.28,ease:'back.out(2)',immediateRender:false}},{lt:.4f});"
                               f"tl.to('#{pid}',{{y:-14,duration:{max(.3, le - lt - .5):.3f},ease:'sine.inOut',immediateRender:false}},{lt + .3:.4f});"
                               f"tl.to('#{pid}',{{opacity:0,scale:.6,duration:.15,immediateRender:false}},{max(lt + .4, le - .15):.4f});")
            windows.append([round(t * 30), s['end_frame'] - 1])
            applied.append({'segment': i, 'prop': p['icon'], 'at': round(t, 3), 'side': side})
    a_shots = [s for s in shots if s['mode'] == 'A']
    if restore and a_shots:
        last = shots[-1]['end_frame'] - 1
        windows += [w for w in ([s['start_frame'], s['end_frame'] - 1] for s in a_shots) if w not in windows]
        restored = face_restore(d, comp, [[max(0, s['start_frame'] - 1), min(last, s['end_frame'])] for s in a_shots], restore)
        applied.append({'face_restore': {k: restored.get(k) for k in ('tool', 'window_frames', 'restored_distinct', 'no_face', 'seconds')}})
    for cid, html in pages.items():
        if tweens[cid] or extra[cid]:
            closing = f'</div><script>window.__timelines["{cid}"]=gsap.timeline({{paused:true}});</script>'
            if html.count(closing) != 1:
                raise Fail(f'Глава {cid}: заводской таймлайн не найден — правки не наложены')
            html = html.replace(closing, ''.join(extra[cid]) + '</div><script>(function(){const tl=gsap.timeline({paused:true});'
                                + ''.join(tweens[cid]) + f'window.__timelines["{cid}"]=tl;}})();</script>')
        path = comp / 'compositions' / f'{cid}.html'
        temp = path.with_name(path.name + '.partial')
        temp.write_text(html, encoding='utf-8')
        os.replace(temp, path)
    return {'applied': applied, 'windows': windows}


def accent_plan(montage, shots, total_frames, intro=True):
    """Frame plan of the finishing pass. `intro`: the opening focus pull (Zhilnikov wJZvS5kZbxQ, 2026-10-01).
    `accent` on a montage segment (Mozg tVGMNT6CMS0, 2026-10-02): "flash" — a warm light leak over the cut
    into that segment, "whip" — a zoom-blur punch into it. Returns per-frame zoom/blur, per-frame tints and
    the frame windows QA must not compare against the clean sources."""
    zoom, tint, windows, accents = {}, {}, [], []
    if intro:
        n = len(INTRO_SIGMA)
        for i, s in enumerate(INTRO_SIGMA):
            zoom[i] = (1 + 0.08 * (1 - (i + 1) / (n + 1)) ** 2, s)
        windows.append([0, n - 1])
    segments = montage.get('segments') or []
    if len(segments) != len(shots):
        raise Fail('montage.json и assemble.json разошлись: запусти obr assemble')
    counts = {'flash': 0, 'whip': 0}
    for i, seg in enumerate(segments):
        kind = seg.get('accent')
        if not kind:
            continue
        if kind not in ACCENTS:
            raise Fail(f'Сегмент {i}: accent только flash или whip')
        if i == 0:
            raise Fail('accent ставится на склейку: у первого сегмента его нет (начало ролика — наводка резкости)')
        counts[kind] += 1
        if counts[kind] > ACCENTS[kind]['max']:
            raise Fail(f'accent {kind}: не больше {ACCENTS[kind]["max"]} на ролик — это акцент для ключевых мест')
        f = shots[i]['start_frame']
        spec = ACCENTS[kind]
        for k, value in enumerate(spec['frames']):
            n = f + spec['first'] + k
            if 0 <= n < total_frames:
                (tint if kind == 'flash' else zoom)[n] = value
        a, b = max(0, f + spec['first']), min(total_frames - 1, f + spec['first'] + len(spec['frames']) - 1)
        windows.append([a, b])
        accents.append({'type': kind, 'segment': i, 'cut_frame': f, 'frames': [a, b]})
    return zoom, tint, windows, accents


def finish_pass(src, dst, log, zoom, tint):
    """One near-lossless re-encode that applies the plan: each zoom/blur frame is its own one-frame branch
    laid over the base at its own timestamp, tints are full-frame boxes on single frames. Frame count,
    clock and audio stay (checked)."""
    branches = sorted(zoom)
    parts = [f'[0:v]setpts=PTS-STARTPTS,split={len(branches) + 1}[base]' + ''.join(f'[b{k}]' for k in range(len(branches))) + ';']
    last = 'base'
    for k, n in enumerate(branches):
        z, sigma = zoom[n]
        w = int(1080 * z) // 2 * 2
        parts.append(f'[b{k}]trim=start_frame={n}:end_frame={n + 1},scale={w}:-2,crop=1080:1920,gblur=sigma={sigma}[z{k}];')
        parts.append(f'[{last}][z{k}]overlay=eof_action=pass:repeatlast=0[o{k}];')
        last = f'o{k}'
    boxes = ''.join(f",drawbox=x=0:y=0:w=iw:h=ih:color={c}@{al}:t=fill:enable='eq(n,{n})'" for n, (c, al) in sorted(tint.items()))
    parts.append(f'[{last}]format=yuv420p{boxes}[v]')
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(src), '-filter_complex', ''.join(parts), '-map', '[v]', '-map', '0:a?',
             '-c:v', 'libx264', '-preset', 'slow', '-crf', '14', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
             '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
             '-r', '30', '-fps_mode', 'cfr', '-c:a', 'copy', '-movflags', '+faststart', '-y', str(dst)],
            Path(dst).parent, 1800, log, what='Наводка и акценты')
    before, after = video_info(src), video_info(dst)
    if (before['frames'], before['width'], before['height'], before['audio']) != (after['frames'], after['width'], after['height'], after['audio']):
        raise Fail(f'Наводка и акценты изменили кадры или звук: {before} → {after}')


def cmd_render(a):
    if not INTRO_FOCUS_PULL:
        a.no_intro = True   # owner 2026-11-06: the first frame is sharp
    d = jobdir(a.slug)
    free_space()
    comp = d / 'final' / 'composition'
    if not (d / 'final' / 'assemble.json').is_file() or not (comp / 'index.html').is_file():
        raise Fail('Сначала obr assemble')
    partial = d / 'final' / 'candidate.partial.mp4'
    focused = d / 'final' / 'candidate.focus.mp4'
    raw = d / 'final' / 'candidate.raw.mp4'
    for p in (partial, focused, raw):
        if p.exists():
            p.unlink()
    assembled = load(d / 'final' / 'assemble.json')
    shots, design = assembled['shots'], assembled.get('design')
    zoom, tint, windows, accents = accent_plan(load(d / 'montage.json'), shots, shots[-1]['end_frame'], not a.no_intro)
    started = time.monotonic()
    render = lambda folder, out, log: checked(['npx', '--yes', 'hyperframes@' + hf_version(d), 'render', '--output', str(out), '--fps', '30',
                                               '--workers', '4', '--quality', 'delivery'], folder, 3600, d / 'logs' / log, what='HyperFrames render')
    render(comp, partial, 'final-render.log')
    audio_fix = [restore_hf_audio(comp, partial, d / 'logs' / 'final-audio.log')]
    raw_sha = None
    if design:
        # Close-ups, icons and the panel slide live in the composition: the untouched Factory composition is
        # rendered too — the Factory pixel QA checks it, and obr qa proves the final equals it elsewhere.
        render(d / 'final' / 'composition-clean', raw, 'final-render-clean.log')
        audio_fix.append(restore_hf_audio(d / 'final' / 'composition-clean', raw, d / 'logs' / 'final-audio-clean.log'))
        raw_sha = sha(raw)
        windows = windows + design['windows']
    if zoom or tint:
        if not design:
            # The clean render is kept: the Factory pixel QA checks it, and obr qa proves the final equals it
            # outside the intentional frames.
            os.replace(partial, raw)
            raw_sha = sha(raw)
        finish_pass(raw if not design else partial, focused, d / 'logs' / 'final-finish.log', zoom, tint)
        os.replace(focused, partial)
    os.replace(partial, d / 'final' / 'candidate.mp4')
    info = video_info(d / 'final' / 'candidate.mp4')
    intro = None if a.no_intro else {'policy': 'focus-pull-v1', 'frames': len(INTRO_SIGMA), 'sigma': list(INTRO_SIGMA), 'zoom': 0.08}
    record = {'sha256': sha(d / 'final' / 'candidate.mp4'), **info, 'rendered_at': now(), 'intro': intro,
              'accents': accents, 'design': (design or {}).get('applied'), 'design_windows': windows, 'raw_sha256': raw_sha,
              'audio_restored': [x for x in audio_fix if x] or None,
              'seconds': round(time.monotonic() - started, 1)}
    dump(d / 'final' / 'render.json', record)
    event(d, 'render', seconds=record['seconds'])
    return record


def integrated_lufs(path):
    err = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path), '-map', '0:a:0', '-af', 'ebur128',
                          '-f', 'null', '-'], capture_output=True, text=True, timeout=600).stderr
    found = re.findall(r'^\s+I:\s+(-?[\d.]+) LUFS', err, re.M)
    return float(found[-1]) if found else None


def restore_hf_audio(comp, video, log):
    """HyperFrames turned the voice track down (its AAC true-peak pass, see MIX_LIMIT) → the composition's own mix,
    encoded once at its data-volume, replaces the rendered audio; frames are copied untouched."""
    m = re.search(r'<audio id="voice"[^>]*src="([^"]+)"[^>]*data-start="0"[^>]*data-volume="([\d.]+)"',
                  (comp / 'index.html').read_text(encoding='utf-8'))
    if not m:
        return None
    master, volume = comp / m.group(1), float(m.group(2))
    expected, got = integrated_lufs(master), integrated_lufs(video)
    if expected is None or got is None:
        return None
    expected += 20 * math.log10(volume)
    if expected - got <= HF_AUDIO_DROP_DB:
        return None
    fixed = video.with_name(video.stem + '.audio.mp4')
    code, tail = run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(video), '-i', str(master), '-map', '0:v:0',
                      '-map', '1:a:0', '-c:v', 'copy', '-af', f'volume={volume}', '-c:a', 'aac', '-b:a', '192k',
                      '-t', f'{video_info(video)["duration"]:.3f}', '-movflags', '+faststart', '-y', str(fixed)],
                     comp, 600, log)
    if code:
        raise Fail('Звук рендера: ffmpeg завершился с кодом ' + str(code) + '; журнал ' + str(log) + '\n' + tail)
    os.replace(fixed, video)
    return {'file': video.name, 'rendered_lufs': got, 'expected_lufs': round(expected, 1),
            'lufs': integrated_lufs(video)}


# 2026-11-03: net-20261104-miss-video — two encodes of a busy dot-grid frame matched at 35.8 dB, real design changes
# measure ~15 dB; 36 failed honest finals on compression noise
FINISH_MIN_PSNR = 30.0


def finish_identity(psnr_stdout, windows, total):
    """Per-frame PSNR of the final against the clean render (ffmpeg psnr stats) → frames outside the design
    windows that differ (a shifted or damaged frame drops far below the near-lossless re-encode, ≈48–52 dB)."""
    values = {}
    for line in psnr_stdout.splitlines():
        if line.startswith('n:'):
            n = int(line.split()[0][2:]) - 1
            v = re.search(r'psnr_avg:(\S+)', line).group(1)
            values[n] = 99.0 if v == 'inf' else float(v)
    inside = lambda n: any(a <= n <= b for a, b in windows)
    outside = {n: v for n, v in values.items() if not inside(n)}
    return {'frames_compared': len(values), 'frames_expected': total,
            'min_psnr_outside': round(min(outside.values()), 2) if outside else None,
            'changed_outside': sorted(n for n, v in outside.items() if v < FINISH_MIN_PSNR)[:20],
            'changed_inside': sorted(n for n, v in values.items() if inside(n) and v < FINISH_MIN_PSNR)}


def final_pace(video, assembled):
    """The montage of the encoded final against the Nick canon: the same cut measure as the donor study and
    canon.json, the mode shares from the assembled timeline. Not a gate: the critics and the agent judge it."""
    cuts, shots = measure_cuts(video, assembled['duration'])
    lengths = sorted(s['seconds'] for s in shots) or [0]
    total = sum(s['duration'] for s in assembled['shots']) or 1
    shares = {m: round(sum(s['duration'] for s in assembled['shots'] if s['mode'] == m) / total, 2) for m in 'SVA'}
    avg = round(assembled['duration'] / max(1, len(shots)), 2)
    return {'cuts': len(cuts), 'avg_shot_s': avg, 'median_shot_s': lengths[len(lengths) // 2],
            'longest_shot_s': lengths[-1], 'mode_share': shares, 'canon_warnings': canon_check(avg, shares),
            'canon': 'Ник, 9 Shorts: склейка раз в 1,6–2,6 с; V 24–63 %, S 19–53 %, A 11–31 % (assets/nick-canon/canon.json)',
            'measure': f'склейки — ffmpeg scene > {CUT_SCORE}, как у донора и в canon.json; доли — по final/assemble.json'}


def cmd_qa(a):
    d = jobdir(a.slug)
    candidate = d / 'final' / 'candidate.mp4'
    if not candidate.is_file():
        raise Fail('Сначала obr render')
    assembled = load(d / 'final' / 'assemble.json')
    qa = d / 'qa'
    if qa.exists():
        shutil.rmtree(qa)
    qa.mkdir()
    video_sha = sha(candidate)
    render = load(d / 'final' / 'render.json', {})
    same = render.get('sha256') == video_sha
    intro = render.get('intro') if same else None
    accents = render.get('accents') if same else None
    windows = (render.get('design_windows') or []) if same else []
    pixel_video, identity = candidate, None
    if windows:
        # The focus pull and the accents change their frames on purpose. The Factory pixel QA checks the clean
        # render made in the same run; the final must equal it outside those frames.
        raw = d / 'final' / 'candidate.raw.mp4'
        if not raw.is_file() or sha(raw) != render.get('raw_sha256'):
            raise Fail('Нет чистого рендера до наводки и акцентов (candidate.raw.mp4); запусти obr render')
        p = subprocess.run(['ffmpeg', '-nostdin', '-i', str(candidate), '-i', str(raw), '-lavfi', '[0:v][1:v]psnr=stats_file=-',
                            '-f', 'null', '-'], capture_output=True, text=True, timeout=1800)
        identity = finish_identity(p.stdout, windows, assembled['shots'][-1]['end_frame'])
        if identity['frames_compared'] != identity['frames_expected'] or identity['changed_outside']:
            raise Fail('Финал отличается от чистого рендера вне кадров наводки и акцентов: ' + json.dumps(identity))
        pixel_video = raw
    qa_comp = d / 'final' / ('composition-clean' if same and render.get('design') else 'composition')
    config = {'output_dir': str(qa), 'video': str(pixel_video), 'composition': str(qa_comp),
              'shots': assembled['shots'], 'captions': assembled['captions'],
              'duration': assembled['duration'], 'source': None, 'replay': True}
    dump(qa / 'qa-input.json', config)
    code, tail = run([MEDIA_PY, str(FACTORY / 'media_pipeline.py'), 'qa', str(qa / 'qa-input.json')], qa, 1800,
                     d / 'logs' / 'qa-media.log')
    failure = tail if code else None
    # As in the Factory: lip-sync audio is measured on the provider's original avatar file
    # (the normalized picture track carries no audio). With SFX the reference is the approved
    # voice+SFX master, so the encoded check still proves the exact intended mix and clock.
    mixed = assembled.get('sfx') or assembled.get('music')
    reference = (d / 'final' / 'composition' / 'assets' / 'narration-master.wav') if mixed else (d / 'voice' / 'narration.mp3')
    audio_config = {'output_dir': str(qa), 'video': str(candidate), 'voice': str(reference),
                    'avatar': str(d / 'avatar' / 'avatar-original.mp4')}
    dump(qa / 'audio-input.json', audio_config)
    audio_code, audio_tail = run([ALIGN_PY, str(FACTORY / 'media_pipeline.py'), 'audio_qa', str(qa / 'audio-input.json')],
                                 qa, 900, d / 'logs' / 'qa-audio.log')
    checked([ALIGN_PY, str(FACTORY / 'transcribe.py'), str(candidate), str(qa / 'encoded-asr.json')], qa, 900,
            d / 'logs' / 'qa-asr.log', what='ASR финала')
    asr = load(qa / 'encoded-asr.json')
    (qa / 'encoded-asr.txt').write_text('\n'.join(f"[{s['start']:.2f}–{s['end']:.2f}] {s['text'].strip()}"
                                                 for s in asr['segments']) + '\n', encoding='utf-8')
    measured = load(qa / 'qa-diagnostics.json', {})
    audio = load(qa / 'audio_qa-output.json', {})
    pace = final_pace(candidate, assembled)
    summary = {'video_sha256': video_sha, 'media_gate': 'PASS' if not code else 'FAIL', 'media_failure': failure,
               'audio_gate': 'PASS' if not audio_code else 'FAIL', 'audio_failure': audio_tail if audio_code else None,
               'decoded_frames': measured.get('decoded_frames'), 'blank_frames': measured.get('blank_frames'),
               'min_psnr': measured.get('min_psnr'), 'mode_seconds': measured.get('mode_seconds'),
               'mode_switches': measured.get('mode_switches'), 'caption_count': measured.get('caption_count'),
               'caption_contrast': measured.get('caption_contrast'), 'audio': audio,
               'audio_reference': 'voice+sfx/music master' if mixed else 'voice',
               'sfx': {k: v for k, v in (assembled.get('sfx') or {}).items() if k != 'rows'} or None,
               'music': {k: v for k, v in (assembled.get('music') or {}).items() if k != 'rows'} or None,
               'sheets': [str(p) for p in sorted(qa.glob('encoded-sheet-*.jpg'))], 'pace': pace,
               'intro': intro, 'accents': accents or None, 'design': render.get('design') if same else None,
               'design_windows': windows or None,
               'pixel_qa_video': 'clean render before the finishing pass' if identity else 'final',
               'finish_identity': identity,
               'scope': 'все кадры декодированы; пиксели сравнены на границах и серединах планов; выборка кадров; '
                        'звук по корреляции и ASR, без человеческого прослушивания' +
                        ('; кадры наводки резкости и акцентов (design_windows) меняются намеренно: заводская пиксельная QA '
                         'проверила чистый рендер того же запуска, а финал покадрово совпадает с ним вне этих кадров '
                         f'(мин. {identity["min_psnr_outside"]} дБ); листы QA показывают чистый рендер' if identity else '')}
    dump(qa / 'summary.json', summary)
    event(d, 'qa', media=summary['media_gate'], audio=summary['audio_gate'])
    if code or audio_code:
        raise Fail('QA не пройдена: ' + (failure or audio_tail or '')[-1500:] + '\nПодробности: ' + str(qa / 'qa-diagnostics.json'))
    compact = dict(summary, caption_contrast=sorted(summary['caption_contrast'] or [],
                   key=lambda c: c.get('background_contrast_p10') or 0)[:5],
                   audio={k: summary['audio'].get(k) for k in ('encoded', 'avatar', 'loudness')})
    compact['note'] = 'полная сводка: ' + str(qa / 'summary.json') + '; caption_contrast — 5 худших'
    return compact


def cmd_deliver(a):
    d = jobdir(a.slug)
    candidate = d / 'final' / 'candidate.mp4'
    video_sha = sha(candidate)
    summary = load(d / 'qa' / 'summary.json')
    if summary.get('video_sha256') != video_sha or summary.get('media_gate') != 'PASS' or summary.get('audio_gate') != 'PASS':
        raise Fail('Нет пройденной QA для этого MP4')
    reviews = {}
    director = director_job(d)
    for role in (() if director else ('content', 'visual')):  # owner 2026-10-09: no critic for a director's order
        r = load(d / 'reviews' / (role + '.json'), {})
        if role == 'visual':
            import scene_plan
            scene_plan.gate_review(sys.modules[__name__], d, r)
        passed = r.get('decision') == 'PASS' and all(i['severity'] == 'minor' for i in r.get('issues', []))
        # A director's order (owner 2026-10-09): at most one round of fixes after the critic of the final — its
        # second check is delivered whatever it says; the remarks go to the report.
        if director and not passed and r.get('binding') == video_sha and director_rounds(d, role) >= 2:
            passed = True
        if r.get('binding') != video_sha or not passed:
            raise Fail('Нет PASS независимого критика ' + role + ' для этого MP4')
        reviews[role] = r
    if a.edition and not NAME.fullmatch(a.edition):
        raise Fail('Имя редакции: a-z0-9_-')
    folder = d / 'delivery' / 'editions' / a.edition if a.edition else d / 'delivery'
    out = folder / 'final.mp4'
    if out.is_file() and sha(out) != video_sha:
        raise Fail('Здесь уже выдан другой MP4 — выданное не перезаписывается. Новую версию выдавай отдельной редакцией: obr deliver <slug> --edition <имя>')
    link_or_copy(candidate, out)
    if sha(out) != video_sha:
        raise Fail('Копия выдачи отличается от проверенного MP4')
    report = d / 'agent' / 'report.md'
    if report.is_file():
        shutil.copyfile(report, folder / 'report.md')
    job = load(d / 'job.json')
    # Re-delivering the same MP4 keeps its first delivery time and the owner's acceptance mark.
    previous = load(folder / 'review.json', {})
    if previous.get('video_sha256') != video_sha:
        previous = {}
    record = {'video_sha256': video_sha, 'edition': a.edition, 'delivered_at': previous.get('delivered_at') or now(),
              'qa': summary, 'critics': reviews,
              'sfx': load(d / 'broll' / 'sfx-resolved.json', {}) if (d / 'broll' / 'sfx.json').is_file() else None,
              'paid': {'voice': load(d / 'paid' / 'voice.json', {}), 'avatar': load(d / 'paid' / 'avatar.json', {})},
              'owner_acceptance': previous.get('owner_acceptance') or 'pending', 'created_at': job['created_at'],
              'speed': previous.get('speed')}
    dump(folder / 'review.json', record)
    event(d, 'deliver', sha256=video_sha, edition=a.edition)
    try:
        record['speed'] = speed_copy(d, out, record['speed'], a.edition)
    except Fail as e:
        raise Fail(f'Проверенный MP4 выдан ({out}), но копия ×{DELIVERY_SPEED} не сделана — повтори obr deliver с теми же '
                   f'аргументами (выдача не изменится).\n{e}')
    dump(folder / 'review.json', record)
    return {'final': str(out), 'sha256': video_sha, 'edition': a.edition,
            'faster': str(folder / record['speed']['file']), 'faster_sha256': record['speed']['sha256'],
            'report': str(folder / 'report.md') if report.is_file() else None}


SMOOTH_TOOL = CODE / 'tools' / 'smooth_video.py'


def smooth_avatar(d):
    """The presenter on the 30 fps composition clock drawn by motion (owner 2026-10-17: «аватар стал каким-то дёрганым»:
    the Factory normalisation repeated every 6th frame of the 25 fps HeyGen avatar). Cached by the avatar and the voice
    length; lite makes it beside the agents, assemble takes it. None → the Factory normalisation (old way)."""
    import fcntl
    alignment = load(d / 'voice' / 'alignment.json')
    total = math.ceil(alignment['provenance']['duration'] * 30)
    original = d / 'avatar' / 'avatar-original.mp4'
    cache = d / 'final' / 'cache'
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / f'avatar-iii-mci-{sha(original)[:16]}-{total}.mp4'
    if not out.is_file() and (d / 'montage.json').is_file() and not presenter_frames(d, alignment, total):
        # владелец 25.11, путь Сергея: ведущей нет в кадре — чёрная дорожка 30 к/с за секунды вместо сглаживания
        partial = out.with_name(out.stem + '.partial.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=1080x1920:r=30',
                        '-frames:v', str(total), '-c:v', 'libx264', '-crf', '14', '-pix_fmt', 'yuv420p', str(partial)],
                       check=True, timeout=300, stdin=subprocess.DEVNULL)
        os.replace(partial, out)
    with open(cache / 'avatar-smooth.lock', 'w') as lock:   # the early run and assemble never make it twice
        fcntl.flock(lock, fcntl.LOCK_EX)
        if out.is_file():
            return out
        partial = out.with_name(out.stem + '.partial.mp4')
        partial.unlink(missing_ok=True)
        p = compute_try('smooth', original, partial, 'avatar', 3600,
                        log=d / 'logs' / 'avatar-smooth.log', frames=total)
        if p is None:
            p = subprocess.run(['/usr/bin/python3', str(SMOOTH_TOOL), 'avatar', '--input', str(original), '--output', str(partial),
                                '--frames', str(total), '--log', str(d / 'logs' / 'avatar-smooth.log')],
                               capture_output=True, text=True, timeout=3600, stdin=subprocess.DEVNULL)
        if p.returncode or not partial.is_file():
            partial.unlink(missing_ok=True)
            (d / 'logs').mkdir(exist_ok=True)
            with open(d / 'logs' / 'avatar-smooth.log', 'a', encoding='utf-8') as f:
                f.write('сглаживание не вышло, будет прежняя нормализация: ' + (p.stderr or p.stdout)[-1500:] + '\n')
            return None
        os.replace(partial, out)
        return out


def cmd_avatar_smooth(a):
    d = jobdir(a.slug)
    if not (d / 'avatar' / 'avatar-original.mp4').is_file() or not (d / 'voice' / 'alignment.json').is_file():
        raise Fail('Нет аватара или выравнивания голоса')
    out = smooth_avatar(d)
    if not out:
        raise Fail('Сглаживание аватара не вышло (logs/avatar-smooth.log); сборка возьмёт прежнюю нормализацию')
    return {'avatar': str(out)}


def speed_copy(d, final, known, edition, factor=None, name=None):
    """final-x<DELIVERY_SPEED>.mp4 beside a delivered final.mp4: picture and sound sped up together. Made once per
    delivered MP4: a copy whose source, factor and bytes still match the record is kept.
    factor/name (2026-11-24, skill + heroine ×1.05): another tempo, under the name the network publishes; without them —
    ×DELIVERY_SPEED as before."""
    if not factor:
        account = (load(d / 'job.json', {}) or {}).get('account')
        paused = ((load(d / 'voice' / 'tighten.json', {}) or {}).get('config') or {}).get('ratio')
        own = PAUSED_SPEED.get(account) if paused else None
        if own or account in ACCOUNT_SPEED:   # 2026-11-27: the account's own tempo, the published name stays
            factor, name = own or ACCOUNT_SPEED[account], name or f'final-x{DELIVERY_SPEED}.mp4'
    k = factor or DELIVERY_SPEED
    out = final.with_name(name or f'final-x{k}.mp4')
    source_sha = sha(final)
    known = known or {}
    if (known.get('factor'), known.get('source_sha256'), known.get('file')) == (k, source_sha, out.name) \
            and out.is_file() and sha(out) == known.get('sha256'):
        return known
    free_space()
    src = video_info(final)
    partial = out.with_name(out.stem + '.partial.mp4')
    # owner 2026-10-17: the picture resampled by motion (tools/smooth_video.py speed), not frames dropped —
    # «аватар стал каким-то дёрганым»; the old way stays as the fallback
    partial.unlink(missing_ok=True)
    log = d / 'logs' / f'speed-{edition or "original"}.log'
    method = (f'ffmpeg ×{k}: mpdecimate (одиночные повторы) + minterpolate mci, параллельными кусками '
              '(tools/smooth_video.py); atempo (тон голоса и громкость прежние); x264 crf 17, aac 192k')
    p = compute_try('smooth', final, partial, 'speed', 3600, log=log, factor=k)
    if p is None:
        # владелец 05.12: на сервере копия в 2 потока (8 потоков minterpolate по ~1 ГБ — две копии разом съедали 18 ГБ WSL)
        p = subprocess.run(['/usr/bin/python3', str(SMOOTH_TOOL), 'speed', '--input', str(final), '--output', str(partial),
                            '--factor', str(k), '--log', str(log), '--jobs', '2'], capture_output=True, text=True, timeout=3600)
    if p.returncode or not partial.is_file():
        partial.unlink(missing_ok=True)
        method = (f'ffmpeg setpts=PTS/{k} + fps {src["fps"]:g}, atempo={k} '
                  '(тон голоса и громкость прежние); x264 crf 17, aac 192k — плавная копия не вышла: ' + (p.stderr or '')[-200:])
        checked(['ffmpeg', '-nostdin', '-hide_banner', '-y', '-i', str(final), '-filter_complex',
                 f'[0:v]setpts=PTS/{k},fps={src["fps"]:g}[v];[0:a]atempo={k}[a]',
                 '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p',
                 '-profile:v', 'high', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
                 '-color_range', 'tv', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', str(partial)],
                final.parent, 900, log, what=f'Ускорение ×{k}')
    got = video_info(partial)
    expected = src['duration'] / k
    # 2026-11-03: the smooth copy of net-20261104-creator-beta-video came out at 30.001 fps twice; hundredths are noise
    if not got['audio'] or (got['width'], got['height']) != (src['width'], src['height']) \
            or abs(got['fps'] - src['fps']) > 0.01 or abs(got['duration'] - expected) > 0.1:
        partial.unlink()
        raise Fail(f'Копия ×{k} не та: {got}, ждали {expected:.2f} с и кадр {src["width"]}x{src["height"]}')
    os.replace(partial, out)
    os.chmod(out, 0o644)
    record = {'factor': k, 'file': out.name, 'sha256': sha(out), 'source_sha256': source_sha,
              'duration': round(got['duration'], 3), 'frames': got['frames'], 'made_at': now(),
              'method': method}
    event(d, 'speed', edition=edition, factor=k, sha256=record['sha256'])
    return record


def cmd_speed(a):
    """The faster copy for a delivery made before obr deliver wrote it."""
    d = jobdir(a.slug)
    if a.edition and not NAME.fullmatch(a.edition):
        raise Fail('Имя редакции: a-z0-9_-')
    folder = d / 'delivery' / 'editions' / a.edition if a.edition else d / 'delivery'
    final, record = folder / 'final.mp4', load(folder / 'review.json', {})
    if not final.is_file() or record.get('video_sha256') != sha(final):
        raise Fail('Нет выданного MP4 с его review.json — сначала obr deliver')
    record['speed'] = speed_copy(d, final, record.get('speed'), a.edition)
    dump(folder / 'review.json', record)
    return {'faster': str(folder / record['speed']['file']), **record['speed']}


PUBLISHED_COPY = f'final-x{DELIVERY_SPEED}.mp4'   # the name network/producer.py publishes, whatever the real tempo


def delivery_gap(d):
    """2026-11-27: the laptop went down while the faster copy was being made (Лиза 27.11 video-4): delivery/final.mp4
    is there, but review.json, its speed record or final-x1.15.mp4 is not — the network sees no delivery, while a
    resumed order took final.mp4 for «done» and stopped at once. True — the delivery has to be finished."""
    dl = Path(d) / 'delivery'
    if not (dl / 'final.mp4').is_file():
        return False
    try:
        review = json.loads((dl / 'review.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return True
    return not isinstance(review, dict) or not review.get('speed') or not (dl / PUBLISHED_COPY).is_file()


# ---------- status and background runs ----------

def cmd_status(a):
    d = jobdir(a.slug)
    job = load(d / 'job.json')
    def present(rel):
        p = d / rel
        return {'sha256': sha(p)[:16], 'bytes': p.stat().st_size} if p.is_file() else None
    # Whether each review still covers the current text / MP4: after a pause the owner may have changed files
    # (order q3DoYC8oUwk, 2026-10-04: the resumed agent took an old prevoice PASS for the new text).
    narration, candidate = d / 'script' / 'narration.txt', d / 'final' / 'candidate.mp4'
    text_sha = sha(narration) if narration.is_file() else None
    video_sha = sha(candidate) if candidate.is_file() else None
    reviews, notes = {}, []
    for r in sorted((d / 'reviews').glob('*.json')):
        data = load(r)
        entry = {'decision': data.get('decision'), 'binding': str(data.get('binding'))[:16]}
        if r.stem in ('prevoice', 'script'):
            entry['for_current_text'] = data.get('narration_sha256') == text_sha
            if data.get('decision') == 'PASS' and not entry['for_current_text']:
                notes.append('Текст речи изменён после PASS до голоса: перед obr voice нужна новая obr prevoice-review.'
                             if r.stem == 'prevoice' else
                             'Текст речи изменён после PASS проверки сценария: перед obr prevoice-review нужна новая obr script-review.')
        elif r.stem in ('content', 'visual'):
            entry['for_current_mp4'] = data.get('binding') == video_sha
        elif r.stem == 'broll':
            import review_preview
            import review_flow
            try:
                preview = review_preview.current(sys.modules[__name__], d)
                expected = digest({'broll': load(d / 'broll' / 'render.json', {}).get('sha256'), 'preview': preview['binding']}) if preview else None
                entry['for_current_broll'] = bool(expected and data.get('binding') == expected and data.get('contract') == review_flow.policy_hash())
            except (OSError, KeyError):
                entry['for_current_broll'] = False
        if r.stem in ('prevoice', 'broll', 'visual'):
            import scene_plan
            try:
                scene_plan.gate_review(sys.modules[__name__], d, data)
            except Fail as e:
                for flag in ('for_current_text', 'for_current_broll', 'for_current_mp4'):
                    if flag in entry:
                        entry[flag] = False
                notes.append(str(e))
        if data.get('scores'):
            entry['scores'] = data['scores']
        reviews[r.stem] = entry
    if not (d / 'reviews' / 'prevoice.json').is_file() and storyboard_frames(d):
        try:
            self_check(d)
        except Fail as e:
            notes.append('Сверка с донором до проверки: ' + str(e))
    voice_ledger = load(d / 'paid' / 'voice.json', {})
    if voice_ledger.get('cancelled') and not voice_ledger.get('takes'):
        notes.append('В paid/voice.json есть отменённые неоплаченные заказы голоса (cancelled) — это не оплаты; '
                     'голос заказывается заново после PASS.')
    runs = {r.stem: {k: v for k, v in load(r).items() if k in ('state', 'started', 'finished', 'exit')}
            for r in (d / 'runs').glob('*.json')}
    created = datetime.fromisoformat(job['created_at'])
    return {'slug': a.slug, 'url': job['url'], 'script_agent': bool(job.get('script_agent')),
            'elapsed_minutes': round((datetime.now(timezone.utc) - created).total_seconds() / 60, 1),
            'files': {k: present(k) for k in ['source/donor.mp4', 'source/transcript.txt', 'script/script.json',
                                              'script/narration.txt', 'montage.json', 'broll/index.html', 'broll/timing.json',
                                              'broll/renders/broll.mp4', 'broll/sfx.json', 'voice/narration.mp3', 'voice/alignment.json',
                                              'avatar/avatar-original.mp4', 'final/assemble.json', 'final/candidate.mp4',
                                              'qa/summary.json', 'delivery/final.mp4', 'agent/report.md', 'agent/question.md']},
            'notes': notes,
            'paid': {'voice': voice_ledger.get('takes', []),
                     'avatar': [{k: v for k, v in t.items() if k != 'audio_sha256'} for t in load(d / 'paid' / 'avatar.json', {}).get('takes', [])]},
            'editions': sorted(p.parent.name for p in (d / 'delivery' / 'editions').glob('*/final.mp4')),
            'reviews': reviews, 'runs': runs, 'free_gb': round(shutil.disk_usage('/srv').free / 1024 ** 3, 2)}


def cmd_bg(a):
    d = jobdir(a.slug)
    step = a.argv[0]
    if step not in COMMANDS or step in ('bg', 'wait', 'init'):
        raise Fail('Фоном запускаются только шаги obr')
    runfile = d / 'runs' / (step + '.json')
    current = load(runfile, {})
    if current.get('state') == 'running' and current.get('pid') and Path(f'/proc/{current["pid"]}').exists():
        raise Fail('Шаг уже выполняется: ' + step)
    log = d / 'logs' / f'bg-{step}-{int(time.time())}.log'
    with log.open('wb') as out:
        p = subprocess.Popen([sys.executable, __file__, step, a.slug] + a.argv[1:], stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True, env=dict(os.environ, OBR_RUN=str(runfile)))
    dump(runfile, {'step': step, 'argv': a.argv, 'pid': p.pid, 'started': now(), 'log': str(log), 'state': 'running'})
    return {'step': step, 'pid': p.pid, 'log': str(log), 'next': f'obr wait {a.slug} {step}'}


def cmd_wait(a):
    d = jobdir(a.slug)
    runfile = d / 'runs' / (a.step + '.json')
    deadline = time.monotonic() + a.timeout
    while True:
        state = load(runfile, {})
        if not state:
            raise Fail('Фоновый шаг не найден: ' + a.step)
        alive = state.get('pid') and Path(f'/proc/{state["pid"]}').exists()
        if state.get('state') != 'running' or not alive:
            if state.get('state') == 'running':
                state['state'] = 'lost'
            tail = Path(state['log']).read_text(errors='replace').splitlines()[-25:] if Path(state['log']).is_file() else []
            return {**state, 'log_tail': '\n'.join(tail)}
        if time.monotonic() > deadline:
            raise Waiting(f'Шаг {a.step} ещё выполняется (pid {state["pid"]}); снова obr wait {a.slug} {a.step}')
        time.sleep(5)


def cmd_selftest(a):
    import codex_run
    checks = {'scriptwriter': role_config('scriptwriter'), 'producer': producer_config(), 'critic': critic_config()}
    checks['codex'] = subprocess.run([str(codex_run._bin()), '--version'], capture_output=True, text=True,
                                     timeout=60).stdout.strip()
    checks['codex_signed_in'] = (codex_run.codex_home() / 'auth.json').is_file()  # existence only; never read
    checks['agent_instructions'] = (codex_run.AGENT_DIR / 'AGENTS.md').is_file() and CRITIC_RULES.is_file() and all(
        (codex_run.AGENT_DIR / 'ref' / n).is_file() for n in ('canon.md', 'montage.md', 'broll.md', 'sound.md'))
    checks['scriptwriter_instructions'] = (codex_run.SCRIPT_DIR / 'AGENTS.md').is_file()
    checks['skills'] = sorted(p.parent.name for p in (CODE / 'skills').glob('*/SKILL.md'))
    checks['no_claude_files'] = not (CODE / '.claude').exists()
    canon = load(CANON / 'canon.json', {})
    checks['nick_canon'] = sorted(p.name for p in CANON.glob('board-*.jpg')) == sorted(canon.get('boards') or []) and \
        all(sha(CANON / n) == h for n, h in (canon.get('boards') or {}).items())
    checks['background_sha_ok'] = sha(BACKGROUND) == BACKGROUND_SHA and sha(LEGACY_BACKGROUND) == LEGACY_BACKGROUND_SHA
    checks['sample_fonts'] = len(list((SAMPLE / 'assets' / 'fonts').glob('*.woff2')))
    for label, py in [('factory_py', FACTORY_PY), ('media_py', MEDIA_PY), ('align_py', ALIGN_PY)]:
        probe = {'factory_py': 'import factory.providers, factory.review_policy, factory.store, psycopg',
                 'media_py': 'import factory.media_pipeline, factory.media_background, cv2, PIL',
                 'align_py': 'import numpy, scipy, faster_whisper, whisperx'}[label]
        p = subprocess.run([py, '-c', probe], capture_output=True, text=True, timeout=180, env=media_env())
        checks[label] = 'ok' if p.returncode == 0 else p.stderr.strip().splitlines()[-1:]
    sys.path.insert(0, str(APP))
    import psycopg
    from factory.config import SETTINGS
    with psycopg.connect(SETTINGS.dsn) as db:
        checks['voice_bridge_rows'] = db.execute('SELECT count(*) FROM voice_bridge.jobs').fetchone()[0]
    profile = json.loads(PROFILE.read_text())
    checks['hyperframes_version'] = profile['production']['hyperframes_version']
    checks['avatar_default'] = profile['avatar']['name']
    checks['voice_model'] = VOICE_MODEL['model_id']
    import heygen
    checks['heygen_signed_in'] = (heygen.STATE / 'oauth.json').is_file()  # direct MCP sign-in; token is not read
    checks['free_gb'] = round(shutil.disk_usage('/srv').free / 1024 ** 3, 2)
    return checks


COMMANDS = {}


def main():
    ap = argparse.ArgumentParser(prog='obr', description=__doc__)
    sub = ap.add_subparsers(dest='op', required=True)

    def add(name, fn, *args):
        p = sub.add_parser(name)
        if name not in ('selftest',):
            p.add_argument('slug')
        for spec in args:
            flags, kw = spec
            p.add_argument(*flags, **kw)
        p.set_defaults(fn=fn)
        COMMANDS[name] = fn
        return p

    add('init', cmd_init, (['--url'], {'required': True}), (['--notes-file'], {}), (['--cta'], {}), (['--session-id'], {}),
        (['--look-id'], {}), (['--voice-id'], {}), (['--account'], {}),
        (['--engine'], {'choices': ['gpt', 'claude-strong', 'claude-light', 'director-claude', 'skill-claude', 'studio-claude'], 'default': 'gpt'}))
    add('status', cmd_status)
    add('scene-plan', cmd_scene_plan)
    add('timings', cmd_timings)
    add('acquire', cmd_acquire)
    add('inspect', cmd_inspect)
    add('study', cmd_study)
    add('frames', cmd_frames, (['--times'], {'required': True}),
        (['--media'], {'default': 'source', 'choices': ['source', 'broll', 'final', 'avatar']}), (['--crop'], {}))
    add('compare', cmd_compare, (['--media'], {'default': 'storyboard', 'choices': ['storyboard', 'broll', 'final']}))
    add('clip', cmd_clip, (['--name'], {'required': True}), (['--start'], {'type': float, 'required': True}),
        (['--end'], {'type': float, 'required': True}), (['--crop'], {}), (['--blur'], {'action': 'append'}))
    add('site-clip', cmd_site_clip, (['--url'], {'required': True}), (['--name'], {'required': True}),
        (['--start'], {'type': float, 'default': 0.0}), (['--end'], {'type': float, 'default': None}),
        (['--page'], {'default': ''}), (['--crop'], {}), (['--what'], {'default': ''}))
    add('still', cmd_still, (['--at'], {'type': float, 'required': True}), (['--name'], {'required': True}), (['--crop'], {}),
        (['--media'], {'default': 'source', 'choices': ['source', 'broll', 'final', 'avatar']}))
    add('fetch-url', cmd_fetch_url, (['--url'], {'required': True}), (['--out'], {'required': True}),
        (['--purpose'], {'default': ''}), (['--refresh'], {'action': 'store_true'}))
    add('assets', cmd_assets, (['--file'], {'required': True}), (['--refresh'], {'action': 'store_true'}))
    add('github-page', cmd_github_page, (['--repo'], {'required': True}), (['--name'], {}), (['--refresh'], {'action': 'store_true'}))
    add('page-shot', cmd_page_shot, (['--url'], {'required': True}), (['--name'], {'required': True}),
        (['--find'], {'action': 'append'}), (['--width'], {'type': int, 'default': 500}),
        (['--theme'], {'default': 'light', 'choices': ['light', 'dark']}), (['--refresh'], {'action': 'store_true'}))
    add('script', cmd_script)
    add('script-review', cmd_script_review)
    add('bootstrap', cmd_bootstrap)
    add('retime', cmd_retime)
    add('hf', cmd_hf, (['--dir'], {'default': 'broll'}), (['--timeout'], {'type': int, 'default': 540}),
        (['args'], {'nargs': argparse.REMAINDER}))
    add('broll-render', cmd_broll_render)
    add('preview', cmd_preview)
    add('self-check', cmd_self_check, (['--media'], {'default': 'storyboard', 'choices': ['storyboard', 'broll', 'final']}))
    add('prevoice-review', cmd_prevoice_review)
    add('voice', cmd_voice, (['--wait'], {'type': int, 'default': 480}), (['--approve-new-take'], {'action': 'store_true'}))
    add('voice-retry', cmd_voice_retry)
    add('align', cmd_align)
    add('avatar', cmd_avatar, (['--wait'], {'type': int, 'default': 480}), (['--approve-new-take'], {'action': 'store_true'}))
    add('assemble', cmd_assemble)
    add('render', cmd_render, (['--no-intro'], {'action': 'store_true'}))
    add('qa', cmd_qa)
    add('review', cmd_review, (['--role'], {'required': True, 'choices': ['content', 'visual', 'broll']}))
    add('deliver', cmd_deliver, (['--edition'], {}))
    add('speed', cmd_speed, (['--edition'], {}))
    add('avatar-smooth', cmd_avatar_smooth)
    add('sfx', cmd_sfx)
    add('bg', cmd_bg, (['argv'], {'nargs': argparse.REMAINDER}))
    add('wait', cmd_wait, (['step'], {}), (['--timeout'], {'type': int, 'default': 540}))
    add('selftest', cmd_selftest)

    if len(sys.argv) > 2 and sys.argv[1] == '_assemble':
        media_assemble(sys.argv[2])
        return 0
    if len(sys.argv) > 3 and sys.argv[1] == '_avatar_locate':   # the avatar by blocks, under the media interpreter
        print(json.dumps({'starts': avatar_locate(Path(sys.argv[2]), [Path(x) for x in sys.argv[3:]])}))
        return 0
    if len(sys.argv) > 2 and sys.argv[1] == '_preview':
        import review_preview
        review_preview.build(sys.modules[__name__], jobdir(sys.argv[2]))
        return 0
    a = ap.parse_args()
    director_overrides(getattr(a, 'slug', None))
    if a.op == 'bg':
        a.argv = [x for x in a.argv if x != '--'] or ['']
    if a.op == 'hf' and a.args and a.args[0] == '--':
        a.args = a.args[1:]
    runfile = os.environ.get('OBR_RUN')
    started = time.monotonic()
    try:
        import contextlib
        import timing_trace
        trace = contextlib.nullcontext({}) if a.op in ('init', 'selftest') else timing_trace.span(jobdir(a.slug), 'command', a.op)
        with trace as measured:
            result = {'ok': True, **a.fn(a)}
            measured.update(outcome='ok' if result.get('ok') else 'error', reused=result.get('cache', {}).get('reused'))
        code = 0 if result.get('ok') else 1
    except Waiting as w:
        result, code = {'ok': False, 'waiting': True, 'message': str(w)}, 3
    except Fail as e:
        result, code = {'ok': False, 'error': str(e)}, 1
    except Exception as e:  # keep secrets and raw payloads out of the output
        result, code = {'ok': False, 'error': type(e).__name__ + ': ' + str(e)[:800]}, 1
    result['seconds'] = round(time.monotonic() - started, 1)
    if runfile:
        state = load(Path(runfile), {})
        state.update(state={0: 'done', 3: 'waiting'}.get(code, 'failed'), exit=code, finished=now(), result=result)
        dump(Path(runfile), state)
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == '__main__':
    sys.exit(main())
