#!/opt/video-factory/venv/bin/python
"""Build a Trial Reel variant for any finished own-broll order without modifying the main video.

Owner 2026-12-07: after a main video is finished, build a Trial Reel branch:
  1. Cut cleanly at the paragraph boundary covering >= 8.5s raw (>= 7.4s at x1.15), usually paragraphs 1+2.
  2. Scriptwriter (Antigravity Gemini 4 Neon) writes a genuinely new hook/opening that transitions smoothly
     into the first sentence of the untouched tail.
  3. ElevenLabs (via voice_bridge, idempotent paid ledger, budget reserve check) voices ONLY the new opening;
     WhisperX aligns it; two-pass loudnorm matches both halves to -15.0 LUFS and splices them in the pause.
  4. Graphics agent (Antigravity Gemini 4 Neon xhigh, isolated skill-studio/<slug>-trial) draws ONLY the new
     2-3 opening scenes (no windows in first 10s, different visual metaphor) and renders only the opening.
  5. Assembly splices [clean new opening] + [subtly unicalized tail] via a 0.27s smoothleft xfade, merges
     new+shifted SFX, mixes full seamless background music from a shifted offset, builds a slightly shifted
     tempo/pitch copy with stripped metadata, extracts a fresh cover from the new opening, and runs QA.

Output lives strictly inside <job>/trial/ (main delivery/ is never touched).
"""
import argparse
import hashlib
import json
import math
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

CODE = Path('/opt/video-factory-own-broll')
TOOLS = CODE / 'tools'
APP = Path('/opt/video-factory/app')
STUDIO = Path('/srv/video-factory/skill-studio')
SKILL = CODE / 'skills' / 'audio-to-broll'
SCRIPTS = SKILL / 'scripts'
SUBSCRIPTION_FILE = Path('/srv/video-factory/projects/voice-bridge/subscription.json')

for p in (str(TOOLS), str(APP)):
    if p not in sys.path:
        sys.path.insert(0, p)

import agy_ask
import agy_run
import obr
import skill_broll

FPS = 30
MIN_OPENING_RAW = 8.5       # raw seconds (>= 7.4s at x1.15, clears IG 6-7s visual fingerprint window)
MAX_OPENING_RAW = 18.5      # do not eat more than ~half of a 38-42s video
XFADE_FRAMES = 8            # 0.267s smoothleft transition matching Remotion whipLeft
DEFAULT_MIN_VOICE_CHARS = 2500
DEFAULT_SPEED_DELTA = 0.02  # +0.02 over account's main tempo (e.g. 1.08->1.10, 1.10->1.12): natural & shifts tail timing
DEFAULT_PITCH_SHIFT = 1.006 # +0.6% subtle pitch shift (imperceptible, breaks tail audio fingerprint)
MUSIC_OFFSET_SHIFT_S = 6.0  # shift music bed start so background waveform differs across the whole reel


def _trial_speed_for(job_dir: Path) -> float:
    account = (_read_json(job_dir / 'job.json', {}) or {}).get('account')
    paused = ((_read_json(job_dir / 'voice' / 'tighten.json', {}) or {}).get('config') or {}).get('ratio')
    own = getattr(obr, 'PAUSED_SPEED', {}).get(account) if paused else None
    base = own or getattr(obr, 'ACCOUNT_SPEED', {}).get(account) or obr.DELIVERY_SPEED
    return round(float(base) + DEFAULT_SPEED_DELTA, 2)


class BudgetHold(RuntimeError):
    """Raised when ElevenLabs or Antigravity reserve is too low for non-critical trial builds."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _own_factory(path: Path, recursive=False):
    if os.geteuid() != 0:
        return
    u = pwd.getpwnam('factory')
    if recursive and path.is_dir():
        for root, dirs, files in os.walk(path):
            try:
                os.chown(root, u.pw_uid, u.pw_gid)
            except OSError:
                pass
            for name in dirs + files:
                p = Path(root) / name
                if not p.is_symlink():
                    try:
                        os.chown(p, u.pw_uid, u.pw_gid)
                    except OSError:
                        pass
    else:
        if not path.is_symlink():
            try:
                os.chown(path, u.pw_uid, u.pw_gid)
            except OSError:
                pass


def _write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _log(trial_dir: Path, event: str, **fields):
    trial_dir.mkdir(parents=True, exist_ok=True)
    rec = {'at': _now(), 'event': event, **fields}
    with (trial_dir / 'log.jsonl').open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + '\n')


def _parse_words(path: Path):
    words = []
    for line in path.read_text(encoding='utf-8').splitlines():
        parts = line.split('\t')
        if len(parts) >= 4:
            words.append({
                'idx': int(parts[0]),
                'start': float(parts[1]),
                'end': float(parts[2]),
                'word': parts[3].strip(),
            })
    return words


def _norm_token(s: str) -> str:
    return re.sub(r'[^a-zа-яё0-9]+', '', s.lower())


def _ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
        capture_output=True, text=True, check=True, timeout=60,
    ).stdout.strip()
    return float(out)


def _summarize_original_opening(slug: str, tail_cut_s: float):
    """Extract brief comments/descriptions of original opening scenes and the first tail scene."""
    vdir = STUDIO / 'videos' / slug
    opening_desc = []
    tail_desc = []
    if not vdir.is_dir():
        return '', ''
    scene_re = re.compile(r'/\*([^*]*(?:\*(?!/)[^*]*)*)\*/\s*export const (\w+).*?<Scene\s+[^>]*from=\{([0-9.]+)\}\s+to=\{([0-9.]+)\}', re.S)
    for f in sorted(vdir.glob('scenes*.tsx')):
        txt = f.read_text(encoding='utf-8', errors='replace')
        for m in scene_re.finditer(txt):
            comment = ' '.join(line.strip(' *=') for line in m.group(1).splitlines() if line.strip(' *='))
            name, frm, to = m.group(2), float(m.group(3)), float(m.group(4))
            line = f'{name} ({frm:.2f}–{to:.2f} с): {comment[:260]}'
            if frm < tail_cut_s - 0.5:
                opening_desc.append(line)
            elif not tail_desc:
                tail_desc.append(line)
    return '\n'.join(opening_desc[:5]), '\n'.join(tail_desc[:2])


# ---------- Step 1: Cut point ----------

def find_cut_point(job_dir: Path) -> dict:
    narration_path = job_dir / 'script' / 'narration.txt'
    words_path = job_dir / 'voice' / 'words.txt'
    segs_path = job_dir / 'broll' / 'segments.json'
    broll_path = job_dir / 'broll' / 'renders' / 'broll.mp4'
    voice_path = job_dir / 'voice' / 'narration.mp3'
    for p in (narration_path, words_path, broll_path, voice_path):
        if not p.is_file():
            raise RuntimeError(f'Заказ не готов для пробного рилса — нет файла: {p.name}')

    raw_text = narration_path.read_text(encoding='utf-8').strip()
    paras = [p.strip() for p in re.split(r'\n\s*\n', raw_text) if p.strip()]
    words = _parse_words(words_path)
    segs = _read_json(segs_path, []) or []
    orig_total_s = _ffprobe_duration(voice_path)
    broll_info = obr.video_info(broll_path)

    cut_k = None
    cut_word_idx = None
    old_opening_text = ''
    tail_text = ''

    # Preferred path: paragraph boundary aligned with broll/segments.json
    if len(paras) >= 3 and len(segs) == len(paras):
        # Never cut into the last 2 paragraphs (proof + CTA)
        max_k = max(1, len(paras) - 2)
        for k in range(1, max_k + 1):
            if float(segs[k - 1]['end']) >= MIN_OPENING_RAW:
                if float(segs[k - 1]['end']) <= MAX_OPENING_RAW or k == 1:
                    cut_k = k
                    break
        if cut_k is not None:
            target_t = float(segs[cut_k]['start'])
            first_tail_tok = _norm_token(paras[cut_k].split()[0])
            # Locate the exact word index of the first word of paras[cut_k] near target_t
            best_i = None
            best_dist = 999.0
            for i, w in enumerate(words):
                if i == 0:
                    continue
                d = abs(w['start'] - target_t)
                if d < 1.2 and _norm_token(w['word']) == first_tail_tok:
                    if d < best_dist:
                        best_dist = d
                        best_i = i
            if best_i is None:
                best_i = min(range(1, len(words)), key=lambda i: abs(words[i]['start'] - target_t))
            cut_word_idx = best_i
            old_opening_text = '\n\n'.join(paras[:cut_k])
            tail_text = '\n\n'.join(paras[cut_k:])

    # Fallback: first sentence boundary >= MIN_OPENING_RAW
    if cut_word_idx is None:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', raw_text) if s.strip()]
        cum_words = 0
        chosen_s = None
        for idx, s in enumerate(sentences[:-2]):
            toks = [t for t in s.split() if _norm_token(t)]
            cum_words += len(toks)
            if cum_words < len(words) and words[cum_words - 1]['end'] >= MIN_OPENING_RAW:
                chosen_s = idx + 1
                cut_word_idx = cum_words
                break
        if cut_word_idx is None or chosen_s is None:
            raise RuntimeError('Не удалось найти чистую точку разреза после 8.5 с')
        old_opening_text = ' '.join(sentences[:chosen_s])
        tail_text = ' '.join(sentences[chosen_s:])
        cut_k = 1

    prev_end = words[cut_word_idx - 1]['end']
    next_start = words[cut_word_idx]['start']
    gap = max(0.0, next_start - prev_end)
    # Place cut safely inside the silent gap, at least 0.02s before the tail's first word starts
    mid = prev_end + gap * 0.55 if gap >= 0.04 else max(prev_end, next_start - 0.02)
    tail_cut_frame = max(1, int(math.floor(min(mid, next_start - 0.015) * FPS)))
    tail_cut_s = round(tail_cut_frame / FPS, 6)

    slug = job_dir.name
    orig_opening_scenes, tail_first_scene = _summarize_original_opening(slug, tail_cut_s)
    trial_dir = job_dir / 'trial'
    trial_dir.mkdir(parents=True, exist_ok=True)

    # Extract reference frame of the tail's first clean scene (+0.35s past transition)
    ref_t = min(broll_info['duration'] - 0.5, tail_cut_s + 0.35)
    ref_png = trial_dir / 'tail-first-frame.png'
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{ref_t:.3f}', '-i', str(broll_path),
         '-frames:v', '1', str(ref_png)],
        check=True, timeout=60,
    )

    first_tail_sentence = re.split(r'(?<=[.!?])\s+', tail_text.strip())[0]
    cut = {
        'slug': slug,
        'cut_paragraphs': cut_k,
        'cut_word_idx': cut_word_idx,
        'prev_word': words[cut_word_idx - 1]['word'],
        'prev_word_end': prev_end,
        'next_word': words[cut_word_idx]['word'],
        'next_word_start': next_start,
        'tail_cut_frame': tail_cut_frame,
        'tail_cut_s': tail_cut_s,
        'orig_voice_dur': round(orig_total_s, 3),
        'orig_broll_dur': round(broll_info['duration'], 3),
        'old_opening_text': old_opening_text,
        'old_opening_chars': len(old_opening_text),
        'tail_text': tail_text,
        'first_tail_sentence': first_tail_sentence,
        'orig_opening_scenes': orig_opening_scenes,
        'tail_first_scene': tail_first_scene,
        'tail_ref_frame': str(ref_png),
        'created_at': _now(),
    }
    _write_json(trial_dir / 'cut.json', cut)
    _log(trial_dir, 'cut', tail_cut_s=tail_cut_s, tail_cut_frame=tail_cut_frame,
         paragraphs=cut_k, old_chars=len(old_opening_text))
    return cut


# ---------- Step 2: Scriptwriter rewrite ----------

SCRIPT_SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['angle', 'opening_paragraphs', 'opening_text', 'caption_hook'],
    'properties': {
        'angle': {'type': 'string'},
        'opening_paragraphs': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 3},
        'opening_text': {'type': 'string'},
        'caption_hook': {'type': 'string'},
    },
}

BANNED_OPENERS = (
    'эти ', 'называется', 'вот ', 'сегодня я', 'в этом видео', 'привет', 'друзья',
)


def _jaccard_words(a: str, b: str) -> float:
    sa = {_norm_token(w) for w in a.split() if len(_norm_token(w)) >= 3}
    sb = {_norm_token(w) for w in b.split() if len(_norm_token(w)) >= 3}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _overlap_share(a: str, b: str) -> float:
    sa = {_norm_token(w) for w in a.split() if len(_norm_token(w)) >= 3}
    sb = {_norm_token(w) for w in b.split() if len(_norm_token(w)) >= 3}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa)


def rewrite_opening(job_dir: Path, cut: dict, *, role='trial-script') -> dict:
    trial_dir = job_dir / 'trial'
    out_json = trial_dir / 'script.json'
    out_txt = trial_dir / 'opening.txt'
    existing = _read_json(out_json)
    if existing and existing.get('cut_tail_frame') == cut['tail_cut_frame'] and out_txt.is_file():
        return existing

    sources = ''
    src_p = job_dir / 'script' / 'sources.md'
    if src_p.is_file():
        sources = src_p.read_text(encoding='utf-8', errors='replace')[:5000]
    brief = ''
    br_p = job_dir / 'script' / 'brief.md'
    if br_p.is_file():
        brief = br_p.read_text(encoding='utf-8', errors='replace')[:2500]

    old_chars = cut['old_opening_chars']
    min_chars = max(145, int(old_chars * 0.80))
    max_chars = max(230, int(old_chars * 1.15))

    base_prompt = f"""Ты — сценарист коротких вертикальных роликов (Reels / Shorts) про ИИ-инструменты.
Задача: написать ПОЛНОСТЬЮ НОВОЕ НАЧАЛО (первые ~9–12 секунд) для пробного рилса (Trial Reel) уже готового ролика.
Хвост ролика (с ~10-й секунды до конца) НЕ меняется — твоё новое начало должно логически и интонационно идеально, без шва и повторов переходить в первую фразу хвоста.

=== СТАРОЕ НАЧАЛО (его НЕ повторять и НЕ перефразировать!) ===
{cut['old_opening_text']}

=== ХВОСТ РОЛИКА (НЕ МЕНЯЕТСЯ; твоё начало стыкуется прямо с первой строкой) ===
{cut['tail_text']}

=== ФАКТЫ И ИСТОЧНИКИ РОЛИКА (не выдумывать ничего сверх этого) ===
{brief}
{sources[:3500]}

=== ЖЁСТКИЕ ПРАВИЛА ===
1. ДРУГОЙ УГОЛ ЗАХОДА: придумай свежий, живой заход (боль зрителя, бытовой контраст, неожиданная сцена, вопрос в лоб или ситуация из работы), принципиально отличающийся от старого начала.
2. ИДЕАЛЬНЫЙ СТЫК: последняя фраза твоего начала должна естественно подводить прямо к фразе: «{cut['first_tail_sentence']}». Не называй и не спойлери раньше времени то, что впервые раскрывается в этой фразе хвоста!
3. ДЛИНА: ровно от {min_chars} до {max_chars} символов (1–2 коротких абзаца, 2–4 короткие фразы для уха). Это даст ~9–12 секунд речи — достаточно, чтобы полностью перекрыть первые 7 секунд и не затянуть ролик.
4. ЯЗЫК И ГОЛОС:
   - Живая разговорная русская речь короткими фразами, как другу. Одна фраза — одна мысль.
   - ВСЕ числа пиши СЛОВАМИ по-русски («три», «пятнадцать», «двести»), НЕ цифрами — текст пойдёт в озвучку ElevenLabs.
   - Без канцелярита («является», «осуществляет», «данный»), без англицизмов-калек.
   - ЗАПРЕЩЕНО начинать с «Эти N…», «Называется…», «Вот…», «Сегодня…», «Привет…».
   - ЗАПРЕЩЕНО упоминать звёзды на GitHub в этом начале.
   - ЗАПРЕЩЕНО выдумывать факты, цифры, «я сам пользуюсь», «весь интернет гудит».
5. `caption_hook`: одна короткая цепляющая строка (45–110 символов) для первой строки подписи этого пробного рилса в Instagram под твой новый заход (без хэштегов и кавычек вокруг всей строки).

Поле `opening_text` должно быть точным объединением `opening_paragraphs` через двойной перенос строки `\\n\\n`."""

    cwd = trial_dir / 'script-work'
    cwd.mkdir(parents=True, exist_ok=True)
    _own_factory(cwd)

    feedback = ''
    last_ans = None
    for attempt in range(1, 3):
        prompt = base_prompt + (f'\n\nПРАВКА ПО ПРОШЛОЙ ПОПЫТКЕ (исправь обязательно):\n{feedback}' if feedback else '')
        ans = agy_ask.ask(prompt, role=role, schema=SCRIPT_SCHEMA, cwd=cwd, timeout=600)
        last_ans = ans
        paras = [str(p).strip() for p in (ans.get('opening_paragraphs') or []) if str(p).strip()]
        opening_text = '\n\n'.join(paras) if paras else str(ans.get('opening_text') or '').strip()
        caption_hook = str(ans.get('caption_hook') or '').strip().strip('«»"\'')
        angle = str(ans.get('angle') or '').strip()

        issues = []
        if len(opening_text) < 120:
            issues.append(f'Слишком коротко ({len(opening_text)} знаков), нужно от {min_chars} до {max_chars}.')
        if len(opening_text) > max_chars + 60:
            issues.append(f'Слишком длинно ({len(opening_text)} знаков), сократи до {max_chars}.')
        low = opening_text.lower().lstrip('«"\'—–- ')
        for ban in BANNED_OPENERS:
            if low.startswith(ban):
                issues.append(f'Нельзя начинать с «{ban.strip()}».')
        if re.search(r'\d', opening_text):
            issues.append('В тексте озвучки есть цифры — перепиши все числа словами по-русски.')
        if 'звёзд' in low or 'звезд' in low or 'github' in low:
            issues.append('Не упоминай GitHub и звёзды в первых 10 секундах.')
        sim = _jaccard_words(opening_text, cut['old_opening_text'])
        if sim > 0.50:
            issues.append(f'Слишком похоже на старое начало (совпадение слов {sim:.0%}) — сделай совсем другой заход.')
        if not issues:
            rec = {
                'angle': angle,
                'opening_paragraphs': paras or [opening_text],
                'opening_text': opening_text,
                'caption_hook': caption_hook,
                'chars': len(opening_text),
                'similarity_to_old': round(sim, 3),
                'cut_tail_frame': cut['tail_cut_frame'],
                'attempt': attempt,
                'created_at': _now(),
            }
            _write_json(out_json, rec)
            out_txt.write_text(opening_text + '\n', encoding='utf-8')
            _log(trial_dir, 'script', chars=len(opening_text), similarity=round(sim, 3), angle=angle[:120])
            return rec
        feedback = '\n'.join(f'- {x}' for x in issues)
        _log(trial_dir, 'script-retry', attempt=attempt, issues=issues)

    raise RuntimeError(f'Сценарист пробного рилса не прошёл проверку: {feedback} (последний ответ: {str(last_ans)[:200]})')


# ---------- Step 3: Voice (opening only) + Align + Seamless Splice ----------

def check_voice_budget(min_voice_chars: int = DEFAULT_MIN_VOICE_CHARS) -> dict:
    sub = _read_json(SUBSCRIPTION_FILE, {}) or {}
    limit = int(sub.get('character_limit') or 0)
    used = int(sub.get('character_count') or 0)
    left = max(0, limit - used) if limit else None
    ok = left is None or left >= min_voice_chars
    return {'ok': ok, 'left': left, 'limit': limit, 'used': used, 'min_required': min_voice_chars}


def _loudnorm_two_pass(src: Path, dst: Path, *, trim_filter: str, target_i: float = -15.0):
    """Two-pass EBU R128 loudnorm to hit exact -15.0 LUFS for seamless splice matching."""
    base_af = f'{trim_filter},' if trim_filter else ''
    p1 = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(src), '-af',
         f'{base_af}loudnorm=I={target_i}:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, text=True, check=True, timeout=300,
    )
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p1.stderr, re.S)
    if m:
        stats = json.loads(m.group(0))
        ln = (f'loudnorm=I={target_i}:TP=-1.5:LRA=11:'
              f'measured_I={stats["input_i"]}:measured_LRA={stats["input_lra"]}:'
              f'measured_TP={stats["input_tp"]}:measured_thresh={stats["input_thresh"]}:'
              f'offset={stats["target_offset"]}:linear=true')
        measured_i = float(stats['input_i'])
    else:
        ln = f'loudnorm=I={target_i}:TP=-1.5:LRA=11'
        measured_i = None
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src),
         '-af', f'{base_af}{ln},aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo',
         '-ar', '48000', '-ac', '2', str(dst)],
        check=True, timeout=300,
    )
    return measured_i


def build_voice(job_dir: Path, cut: dict, script: dict, *, force_budget=False,
                min_voice_chars=DEFAULT_MIN_VOICE_CHARS, wait=900) -> dict:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from factory.config import SETTINGS
    from factory.providers import voice_payload
    from factory.review_policy import pronunciation_map

    trial_dir = job_dir / 'trial'
    opening_txt = trial_dir / 'opening.txt'
    opening_mp3 = trial_dir / 'opening.mp3'
    align_json = trial_dir / 'opening-alignment.json'
    words_txt = trial_dir / 'opening-words.txt'
    splice_json = trial_dir / 'voice-splice.json'
    voice_master = trial_dir / 'voice-master.wav'
    ledger_path = trial_dir / 'paid-voice.json'

    text = opening_txt.read_text(encoding='utf-8').strip()
    text_sha = obr.sha(opening_txt)

    existing_splice = _read_json(splice_json)
    if (existing_splice and existing_splice.get('text_sha256') == text_sha
            and existing_splice.get('tail_cut_frame') == cut['tail_cut_frame']
            and voice_master.is_file() and words_txt.is_file() and opening_mp3.is_file()):
        return existing_splice

    # 1. Submit or reuse ElevenLabs voice take via voice_bridge
    script_json = _read_json(job_dir / 'script' / 'script.json', {}) or {}
    spoken = obr.speakable(text, pronunciation_map(script_json, obr.OWNER_SAYS))
    if len(spoken) > 1500:
        raise RuntimeError(f'Новое начало слишком длинное для озвучки: {len(spoken)} символов')
    voice_cfg = obr.job_profile(job_dir)['voice']
    payload = voice_payload(spoken, voice_cfg)
    ih = obr.digest(payload)

    with obr.Lock(trial_dir / '.voice.lock'):
        ledger = _read_json(ledger_path, {'takes': []}) or {'takes': []}
        take = next((t for t in ledger['takes'] if t.get('input_hash') == ih), None)
        if take is None:
            if not force_budget:
                budget = check_voice_budget(min_voice_chars)
                if not budget['ok']:
                    raise BudgetHold(
                        f'Мало кредитов ElevenLabs для пробного рилса: свободно {budget["left"]}, '
                        f'минимум {budget["min_required"]} (резерв под основные ролики).'
                    )
            take = {'input_hash': ih, 'text_sha256': text_sha, 'chars': len(spoken), 'requested_at': _now()}
            ledger['takes'].append(take)
            _write_json(ledger_path, ledger)
        if not take.get('bridge_id'):
            with psycopg.connect(SETTINGS.dsn, row_factory=dict_row) as db:
                row = db.execute(
                    '''INSERT INTO voice_bridge.jobs(id, input_hash, payload) VALUES(%s, %s, %s)
                       ON CONFLICT(input_hash) DO UPDATE SET input_hash=EXCLUDED.input_hash
                       RETURNING id, state''',
                    (uuid.uuid4(), ih, Jsonb(payload)),
                ).fetchone()
            take['bridge_id'] = str(row['id'])
            take['bridge_state_at_submit'] = row['state']
            _write_json(ledger_path, ledger)
            _log(trial_dir, 'voice-submit', bridge_id=take['bridge_id'], chars=len(spoken))

    deadline = time.monotonic() + wait
    while True:
        with psycopg.connect(SETTINGS.dsn, row_factory=dict_row) as db:
            row = db.execute(
                'SELECT state, result, error_code FROM voice_bridge.jobs WHERE id=%s',
                (uuid.UUID(take['bridge_id']),),
            ).fetchone()
        if row['state'] == 'needs_review':
            raise RuntimeError(obr.voice_review_text(row['error_code']))
        if row['state'] == 'succeeded':
            break
        if time.monotonic() > deadline:
            raise RuntimeError(f'Таймаут озвучки нового начала ({row["state"]}, id {take["bridge_id"]})')
        time.sleep(3)

    result = row['result']
    src_audio = Path(result.get('path') or f'/srv/video-factory/projects/voice-bridge/{take["bridge_id"]}/audio.mp3')
    if not src_audio.is_relative_to(Path('/srv/video-factory/projects/voice-bridge')) or obr.sha(src_audio) != result['sha256']:
        raise RuntimeError('Файл голосового моста не совпадает с записью')

    shutil.copyfile(src_audio, opening_mp3)
    post = obr.VOICE_POST.get(voice_cfg.get('voice_id'))
    if post:
        raw_mp3 = trial_dir / 'opening-raw.mp3'
        shutil.copyfile(src_audio, raw_mp3)
        _write_json(trial_dir / 'tighten.json', obr.tighten_pauses(raw_mp3, opening_mp3, post))

    with obr.Lock(trial_dir / '.voice.lock'):
        ledger = _read_json(ledger_path, {'takes': []})
        for t in ledger['takes']:
            if t.get('input_hash') == ih:
                t.update(state='succeeded', audio_sha256=result['sha256'], seconds=result.get('seconds'),
                         completed_at=t.get('completed_at') or _now())
        _write_json(ledger_path, ledger)

    # 2. Forced alignment of new opening
    aliases = trial_dir / 'pronunciation-aliases.json'
    _write_json(aliases, pronunciation_map(script_json, obr.OWNER_SAYS))
    subprocess.run(
        [str(obr.ALIGN_PY), str(obr.FACTORY / 'media_align.py'),
         str(opening_mp3), str(opening_txt), str(align_json), str(aliases)],
        cwd=str(trial_dir), check=True, timeout=600,
    )
    al = _read_json(align_json)
    ws = [w for w in (al.get('word_segments') or []) if 'start' in w and 'end' in w]
    if not ws:
        raise RuntimeError('Выравнивание нового начала не вернуло слов')
    words_lines = [f'{i}\t{w["start"]:.3f}\t{w["end"]:.3f}\t{w["word"]}' for i, w in enumerate(ws)]
    words_txt.write_text('\n'.join(words_lines) + '\n', encoding='utf-8')

    open_dur = _ffprobe_duration(opening_mp3)
    last_word_end = float(ws[-1]['end'])
    # Clean natural paragraph pause after the last word of the new opening, snapped to 30fps grid
    target_open_end = min(open_dur + 0.14, last_word_end + 0.16)
    join_frame = max(1, int(round(target_open_end * FPS)))
    t_join = round(join_frame / FPS, 6)

    # 3. Level-match opening and tail separately (exact -15.0 LUFS), then splice cleanly
    orig_voice = job_dir / 'voice' / 'narration.mp3'
    orig_voice_dur = _ffprobe_duration(orig_voice)
    tail_cut_frame = int(cut['tail_cut_frame'])
    tail_cut_s = round(tail_cut_frame / FPS, 6)
    orig_broll_frames = int(round(cut['orig_broll_dur'] * FPS))
    tail_frames = max(1, orig_broll_frames - tail_cut_frame)
    tail_dur = round(tail_frames / FPS, 6)
    total_frames = join_frame + tail_frames
    total_s = round(total_frames / FPS, 6)

    open_norm = trial_dir / 'opening-norm.wav'
    tail_norm = trial_dir / 'tail-norm.wav'
    fade_out_st = max(0.0, t_join - 0.020)
    open_trim = (f'atrim=start=0:end={min(open_dur, t_join):.6f},asetpts=PTS-STARTPTS,'
                 f'apad=whole_dur={t_join:.6f},atrim=duration={t_join:.6f},'
                 f'afade=t=out:st={fade_out_st:.6f}:d=0.020')
    tail_trim = (f'atrim=start={tail_cut_s:.6f},asetpts=PTS-STARTPTS,'
                 f'afade=t=in:st=0:d=0.015,'
                 f'apad=whole_dur={tail_dur:.6f},atrim=duration={tail_dur:.6f}')
    open_in_lufs = _loudnorm_two_pass(opening_mp3, open_norm, trim_filter=open_trim, target_i=-15.0)
    tail_in_lufs = _loudnorm_two_pass(orig_voice, tail_norm, trim_filter=tail_trim, target_i=-15.0)

    # Exact sample-locked concat
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(open_norm), '-i', str(tail_norm),
         '-filter_complex', f'[0:a][1:a]concat=n=2:v=0:a=1,apad=whole_dur={total_s:.6f},atrim=duration={total_s:.6f}[a]',
         '-map', '[a]', '-ar', '48000', '-ac', '2', str(voice_master)],
        check=True, timeout=300,
    )

    vsplice = {
        'text_sha256': text_sha,
        'spoken_chars': len(spoken),
        'opening_raw_dur': round(open_dur, 3),
        'opening_last_word_end': round(last_word_end, 3),
        'join_frame': join_frame,
        't_join': t_join,
        'tail_cut_frame': tail_cut_frame,
        'tail_cut_s': tail_cut_s,
        'tail_frames': tail_frames,
        'tail_dur': tail_dur,
        'total_frames': total_frames,
        'total_s': total_s,
        'orig_voice_dur': round(orig_voice_dur, 3),
        'orig_broll_dur': round(cut['orig_broll_dur'], 3),
        'opening_input_lufs': open_in_lufs,
        'tail_input_lufs': tail_in_lufs,
        'created_at': _now(),
    }
    _write_json(splice_json, vsplice)
    _log(trial_dir, 'voice-spliced', chars=len(spoken), t_join=t_join, total_s=total_s,
         open_lufs=open_in_lufs, tail_lufs=tail_in_lufs)
    return vsplice


# ---------- Step 4: Opening-only Remotion graphics ----------

def _prepare_trial_studio(job_dir: Path, cut: dict, script: dict, vsplice: dict):
    slug = job_dir.name
    trial_slug = f'{slug}-trial'
    main_v = STUDIO / 'videos' / slug
    v = STUDIO / 'videos' / trial_slug
    w = STUDIO / '.work' / trial_slug

    render_frames = int(vsplice['join_frame']) + XFADE_FRAMES
    render_s = round(render_frames / FPS, 3)

    (v / 'kit').mkdir(parents=True, exist_ok=True)
    (v / 'order').mkdir(exist_ok=True)
    (v / 'public' / 'assets' / 'order').mkdir(parents=True, exist_ok=True)

    # Copy Remotion kit + static assets
    if (main_v / 'kit').is_dir():
        shutil.copytree(main_v / 'kit', v / 'kit', dirs_exist_ok=True)
    else:
        for f in [x for x in skill_broll.KIT if x != 'craft.tsx']:
            shutil.copy2(STUDIO / 'src' / f, v / 'kit' / f)

    for sub in ('sfx', 'crabs'):
        src = (main_v / 'public' / sub) if (main_v / 'public' / sub).is_dir() else (STUDIO / 'public' / sub)
        if src.is_dir():
            shutil.copytree(src, v / 'public' / sub, dirs_exist_ok=True)

    if (main_v / 'public' / 'assets' / 'order').is_dir():
        shutil.copytree(main_v / 'public' / 'assets' / 'order', v / 'public' / 'assets' / 'order', dirs_exist_ok=True)
    else:
        for f in skill_broll.ASSETS:
            src = job_dir / 'broll' / 'assets' / f
            if src.is_dir():
                shutil.copytree(src, v / 'public' / 'assets' / 'order' / f, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns('*-marked.png', '*.prev-*', '*.ico', '*.icns'))

    # Copy already-completed разбор-эталона.md from main video so etalon.py check passes without re-reading 44 sheets
    if (main_v / 'разбор-эталона.md').is_file():
        shutil.copy2(main_v / 'разбор-эталона.md', v / 'разбор-эталона.md')
    else:
        subprocess.run([str(STUDIO / '.whisper' / 'bin' / 'python'), '-I', str(SCRIPTS / 'etalon.py'), 'init', trial_slug],
                       check=True, env={**os.environ, 'BROLL_STUDIO': str(STUDIO)}, stdout=subprocess.DEVNULL)

    # Order metadata files (new opening narration + tail ref frame)
    (v / 'order' / 'narration.txt').write_text(script['opening_text'] + '\n', encoding='utf-8')
    for fname in ('sources.md', 'assets.md'):
        src = job_dir / 'script' / fname
        if src.is_file():
            shutil.copy2(src, v / 'order' / fname)
    ref_png = Path(cut['tail_ref_frame'])
    if ref_png.is_file():
        shutil.copy2(ref_png, v / 'order' / 'tail-first-frame.png')

    shutil.copy2(job_dir / 'trial' / 'opening-words.txt', v / 'words.txt')
    # Audio padded to exact render_s
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(job_dir / 'trial' / 'opening-norm.wav'),
         '-af', f'apad=whole_dur={render_s:.6f},atrim=duration={render_s:.6f}',
         '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', str(v / 'public' / 'vo.wav')],
        check=True, timeout=120,
    )

    segs = [{'mode': 'V', 'start': 0.0, 'end': render_s}]
    (v / 'segments.json').write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding='utf-8')
    (v / 'segments.ts').write_text(
        '// Trial opening segment, voice clock.\nexport const SEGMENTS = ' + json.dumps(segs) + ';\n',
        encoding='utf-8',
    )
    (v / '.opening_v2').write_text(_now() + '\n', encoding='utf-8')
    (v / 'tsconfig.json').write_text('{"extends": "../../tsconfig.json", "include": ["./"]}\n', encoding='utf-8')
    (v / 'index.ts').write_text("import {registerRoot} from 'remotion';\nimport {Root} from './Root';\nregisterRoot(Root);\n", encoding='utf-8')
    (v / 'Root.tsx').write_text(
        f"import React from 'react';\nimport {{Composition}} from 'remotion';\nimport {{Video, DURATION}} from './Video';\n\n"
        f"export const Root: React.FC = () => (\n"
        f"\t<Composition id=\"{trial_slug}\" component={{Video}} width={{1080}} height={{1920}} fps={{30}} durationInFrames={{DURATION}} defaultProps={{{{voice: true, sfx: false, guides: true}}}} />\n"
        f");\n",
        encoding='utf-8',
    )
    if not (v / 'Video.tsx').is_file():
        (v / 'Video.tsx').write_text(
            f"import React from 'react';\nimport {{AbsoluteFill, Audio, staticFile}} from 'remotion';\n"
            f"import {{SANS}} from './kit/ui';\n\nexport const DURATION = {render_frames};\n\n"
            f"export const Video: React.FC<{{voice?: boolean; sfx?: boolean; guides?: boolean}}> = ({{voice = true}}) => (\n"
            f"\t<AbsoluteFill style={{{{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}}}>\n"
            f"\t\t{{voice ? <Audio src={{staticFile('vo.wav')}} /> : null}}\n"
            f"\t</AbsoluteFill>\n);\n",
            encoding='utf-8',
        )
    if not (v / 'раскадровка.md').is_file():
        (v / 'раскадровка.md').write_text('# Раскадровка\n', encoding='utf-8')

    # Prepare isolated workspace symlink tree (mirrors skill_broll.prepare_work)
    (STUDIO / '.work').mkdir(exist_ok=True)
    _own_factory(STUDIO / '.work')
    w.mkdir(parents=True, exist_ok=True)
    for name in skill_broll.STUDIO_LINKS:
        src = STUDIO / name
        if src.exists():
            skill_broll._ensure_link(w / name, src)
    (w / 'videos').mkdir(exist_ok=True)
    skill_broll._ensure_link(w / 'videos' / trial_slug, v)
    skill_broll.agents_md(w)

    _own_factory(v, recursive=True)
    _own_factory(w, recursive=True)
    return trial_slug, v, w, render_frames, render_s


def _run_agy_graphics(prompt: str, work: Path, trial_slug: str, log_path: Path, *,
                      model='gemini-4-neon-xhigh', conversation_id=None, timeout=2400):
    acc = agy_ask.account()
    v_real = STUDIO / 'videos' / trial_slug
    v_work = work / 'videos' / trial_slug
    allow = [
        f'command(bash {SCRIPTS}/fetch.sh)',
        f'command(bash {SCRIPTS}/order_render.sh)',
        f'command(bash {SCRIPTS}/stills.sh)',
        f'command(bash {SCRIPTS}/stills_big.sh)',
        'command(npx tsc)',
        f'read_file({SKILL})',
        f'read_file({STUDIO})',
        f'read_file({work})',
        f'read_file({work}/.agy-images)',
        'read_url(*)',
        f'write_file({v_work})',
        f'write_file({v_real})',
    ]
    settings = {
        'agentMode': 'accept-edits',
        'enableTerminalSandbox': False,
        'toolPermission': 'request-review',
        'artifactReviewPolicy': 'always-proceed',
        'allowNonWorkspaceAccess': True,
        'trustedWorkspaces': [str(work)],
        'permissions': {'allow': allow},
        'disableSlashCommands': True,
        'useG1Credits': False,
        'showTips': False,
        'showFeedbackSurvey': False,
        'notifications': False,
    }
    args = [
        str(agy_run.binary()), '-p', prompt,
        '--output-format', 'stream-json',
        '--disable-slash-commands',
        '--model', model,
        '--settings', json.dumps(settings, ensure_ascii=False),
    ]
    if conversation_id:
        args += ['--conversation', conversation_id]

    env = os.environ.copy()
    env['HOME'] = str(agy_run.agy_home(acc))
    env['BROLL_STUDIO'] = str(STUDIO)
    env['BASH_DEFAULT_TIMEOUT_MS'] = '900000'
    env['BASH_MAX_TIMEOUT_MS'] = '1200000'
    # Clean proxy/display pitfalls
    env.pop('DISPLAY', None)

    proc = subprocess.run(
        args, cwd=str(work), env=env, capture_output=True, text=True,
        timeout=timeout, **agy_run.as_factory(),
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text((proc.stdout or '') + '\n--- STDERR ---\n' + (proc.stderr or ''), encoding='utf-8')

    conv_id = conversation_id
    usage = None
    status = None
    err_text = ''
    for line in (proc.stdout or '').splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get('event') == 'result' and isinstance(ev.get('result'), dict):
            res = ev['result']
            conv_id = res.get('conversation_id') or conv_id
            status = res.get('status')
            usage = res.get('usage')
            if status != 'SUCCESS':
                err_text = str(res.get('error') or res.get('response') or status)
    if proc.returncode != 0 or (status and status != 'SUCCESS'):
        raise RuntimeError(f'Агент графики пробного завершился с ошибкой ({status or proc.returncode}): {err_text or proc.stderr[-400:]}')
    return {'conversation_id': conv_id, 'usage': usage, 'status': status}


def _check_trial_render(trial_slug: str, expected_frames: int):
    v = STUDIO / 'videos' / trial_slug
    out = STUDIO / 'out' / f'{trial_slug}.mp4'
    report = STUDIO / 'out' / f'{trial_slug}.check.json'
    scenes = [p.stat().st_mtime for p in v.glob('*.tsx')] + [p.stat().st_mtime for p in v.glob('kit/*')]
    if scenes and (not out.is_file() or out.stat().st_mtime < max(scenes)):
        subprocess.run(
            ['bash', str(SCRIPTS / 'order_render.sh'), trial_slug],
            check=False, timeout=900, cwd=str(STUDIO),
            env={**os.environ, 'BROLL_STUDIO': str(STUDIO)},
            **agy_run.as_factory(),
        )
    problems = []
    if not out.is_file():
        return [f'нет рендера out/{trial_slug}.mp4 — запусти order_render.sh {trial_slug} и исправь ошибки']
    info = obr.video_info(out)
    if (info['width'], info['height']) != (1080, 1920):
        problems.append(f'неверный размер кадра {info["width"]}x{info["height"]} вместо 1080x1920')
    if abs(info['frames'] - expected_frames) > 3:
        problems.append(f'длительность рендера {info["frames"]} кадров вместо {expected_frames} (проверь DURATION в Video.tsx)')
    data = _read_json(report, {}) or {}
    if data.get('blank'):
        problems.append('пустые кадры на секундах: ' + ', '.join(str(x) for x in data['blank'][:12]))
    if not (v / 'sfx.json').is_file():
        problems.append('нет sfx.json')
    return problems


def build_opening_graphics(job_dir: Path, cut: dict, script: dict, vsplice: dict, *, timeout=2400) -> dict:
    trial_dir = job_dir / 'trial'
    done_json = trial_dir / 'graphics-done.json'
    existing = _read_json(done_json)
    trial_slug = f'{job_dir.name}-trial'
    out_mp4 = STUDIO / 'out' / f'{trial_slug}.mp4'
    expected_frames = int(vsplice['join_frame']) + XFADE_FRAMES
    if (existing and existing.get('text_sha256') == vsplice['text_sha256']
            and existing.get('render_frames') == expected_frames and out_mp4.is_file()):
        return existing

    trial_slug, v, w, render_frames, render_s = _prepare_trial_studio(job_dir, cut, script, vsplice)
    t_join = vsplice['t_join']

    prompt = f"""Сделай графику ТОЛЬКО для нового начала (0.00–{render_s:.2f} с, ровно {render_frames} кадров @30fps) пробного рилса заказа `{trial_slug}`.
Работаешь в папке `videos/{trial_slug}` (разбор эталона уже перенесён из основного ролика, перечитывать 44 листа не нужно).

=== КОНТЕКСТ ===
- Это новое начало пробного рилса: с отметки `{t_join:.2f}` с (последние 0.27 с уходят в мягкий `whipLeft` переход) цех приклеит готовый хвост ролика.
- Текст нового начала лежит в `videos/{trial_slug}/order/narration.txt`, пословные таймкоды — в `videos/{trial_slug}/words.txt`.
- Старое начало (НЕ ПОВТОРЯТЬ его образы и композицию!):
{cut.get('orig_opening_scenes') or '(без описания — придумай полностью свежую визуальную сцену)'}
- Первая сцена хвоста, в которую войдёт наш переход на `{t_join:.2f}` с:
{cut.get('tail_first_scene') or '(посмотри кадр в order/tail-first-frame.png)'}
Открой `videos/{trial_slug}/order/tail-first-frame.png`, чтобы видеть, к какому кадру мы стыкуемся.

=== ЖЁСТКИЕ ПРАВИЛА ===
1. Вся дорожка — режим V (без ведущей). Первые 10 секунд — ТОЛЬКО выразительная мультик-история и кинетическая типографика на белом листе с точечной сеткой (`DotGrid`), с крабом `CrabRig` и крупным реквизитом. НИКАКИХ окон браузера/приложений/терминала в этом начале!
   Для просмотра папок и файлов используй `Glob` и `Read` — в `Bash` разрешены только `stills.sh`, `order_render.sh`, `fetch.sh` и `npx tsc` (команды `ls`, `cat` и др. запрещены).
2. Сделай 2–3 сочные, динамичные, ритмичные сцены (`scenesA.tsx`, подключи в `Video.tsx` с `export const DURATION = {render_frames};`). В первой секунде сразу действие и сочный крупный кадр, событие каждые ~1.2–1.5 с, никакой пустоты.
3. Последняя сцена должна длиться вплоть до `{render_s:.2f}` с с `exit="none"` (без ухода в пустой белый кадр!), потому что цех сам сделает плавный переход в хвост на `{t_join:.2f}–{render_s:.2f}` с.
4. Заполни краткую `videos/{trial_slug}/раскадровка.md` (без упоминания «образца» и без окон).
5. Запиши `videos/{trial_slug}/sfx.json` — массив `[время_сек, "имя_звука", громкость_дб]` для таймкодов `< {t_join - 0.12:.2f}` с (только звуки набора, без ping/chime/notification).
6. Проверь 4–6 ключевых секунд через `bash {SCRIPTS}/stills.sh {trial_slug} ...`, открой полученный лист глазами и исправь любые наложения/обрезы/пустоты.
7. В конце обязательно запусти `bash {SCRIPTS}/order_render.sh {trial_slug}` и убедись, что файл `out/{trial_slug}.mp4` собрался без ошибок и без пустых кадров."""

    conv_id = None
    total_usage = []
    for attempt in range(1, 4):
        log_file = trial_dir / f'graphics-agy-{attempt}.log'
        t0 = time.monotonic()
        res = _run_agy_graphics(prompt, w, trial_slug, log_file, conversation_id=conv_id, timeout=timeout)
        elapsed = round(time.monotonic() - t0, 1)
        conv_id = res.get('conversation_id') or conv_id
        if res.get('usage'):
            total_usage.append(res['usage'])
        _log(trial_dir, 'graphics-attempt', attempt=attempt, seconds=elapsed, usage=res.get('usage'))

        problems = _check_trial_render(trial_slug, render_frames)
        if not problems:
            rec = {
                'trial_slug': trial_slug,
                'text_sha256': vsplice['text_sha256'],
                'render_frames': render_frames,
                'render_s': render_s,
                'out_mp4': str(out_mp4),
                'sfx_json': str(v / 'sfx.json'),
                'attempts': attempt,
                'usage': total_usage,
                'created_at': _now(),
            }
            _write_json(done_json, rec)
            _log(trial_dir, 'graphics-done', attempts=attempt, out=str(out_mp4))
            return rec

        _log(trial_dir, 'graphics-problems', attempt=attempt, problems=problems)
        prompt = (f'Проверка рендера начала нашла проблемы, исправь и снова запусти '
                  f'`bash {SCRIPTS}/order_render.sh {trial_slug}`:\n' + '\n'.join(f'- {p}' for p in problems))

    raise RuntimeError('Графика начала пробного рилса не прошла проверку: ' + '; '.join(problems))


# ---------- Step 5: Assemble + Tail Unicalization + Music + Speed + QA ----------

def _build_merged_sfx(job_dir: Path, vsplice: dict, trial_sfx_path: Path, assets_dir: Path) -> Path | None:
    pack = obr.load(obr.SFX_PACK)['sounds']
    t_join = float(vsplice['t_join'])
    tail_cut_s = float(vsplice['tail_cut_s'])
    total_s = float(vsplice['total_s'])
    delta = t_join - tail_cut_s

    cues = []
    # New opening SFX (using exact obr.resolve_sfx level/lead/trim formula)
    raw_open = _read_json(trial_sfx_path, []) or []
    if isinstance(raw_open, dict):
        raw_open = raw_open.get('cues') or []
    for row in raw_open:
        if isinstance(row, (list, tuple)) and len(row) >= 3:
            t, s, g = float(row[0]), str(row[1]), float(row[2])
        elif isinstance(row, dict):
            t = float(row.get('time', row.get('start', -1)))
            s = str(row.get('sound', ''))
            g = float(row.get('gain_db', -2))
        else:
            continue
        if 0.0 <= t < t_join - 0.12 and s in pack and not obr.banned_sfx(s) and not s.startswith(('ping', 'chime', 'notification')):
            sp = pack[s]
            gain = max(-6.0, min(2.0, g))
            entry = float(sp.get('in', 0.0))
            start = max(0.0, t - float(sp.get('lead', 0.0)))
            default_trim = 0.9 if s.startswith('typing') else float(sp.get('trim', sp['duration'] - entry))
            trim = min(default_trim, float(sp['duration']) - entry, max(0.1, total_s - start))
            if trim >= 0.1:
                level = min(sp['target_m'] - sp['m_max'] + gain, -3.0 - sp['true_peak'])
                cues.append({
                    'sound': s, 'file': sp['file'], 'offset': round(entry, 3),
                    'trim': round(trim, 3), 'start': round(start, 3), 'gain_db': round(level, 2),
                })

    # Shifted tail SFX: prefer already-resolved broll/sfx-resolved.json, fallback to broll/sfx.json
    resolved = _read_json(job_dir / 'broll' / 'sfx-resolved.json', {}) or {}
    if resolved.get('cues'):
        for c in resolved['cues']:
            orig_st = float(c.get('start', -1))
            s = str(c.get('sound', ''))
            if orig_st >= tail_cut_s + 0.10 and s in pack and not obr.banned_sfx(s):
                new_st = round(orig_st + delta, 3)
                if t_join + 0.05 <= new_st < total_s - 0.15:
                    sp = pack[s]
                    entry = float(c.get('offset', sp.get('in', 0.0)))
                    trim = min(float(c.get('trim', sp['duration'] - entry)), max(0.1, total_s - new_st))
                    if trim >= 0.1:
                        cues.append({
                            'sound': s, 'file': sp['file'], 'offset': round(entry, 3),
                            'trim': round(trim, 3), 'start': new_st,
                            'gain_db': round(float(c.get('gain_db', sp['target_m'] - sp['m_max'])), 2),
                        })
    else:
        orig_sfx = _read_json(job_dir / 'broll' / 'sfx.json', {}) or {}
        for c in (orig_sfx.get('cues') or []):
            if 'time' not in c and 'start' not in c:
                continue
            orig_t = float(c.get('time', c.get('start', -1)))
            s = str(c.get('sound', ''))
            if orig_t >= tail_cut_s + 0.15 and s in pack and not obr.banned_sfx(s):
                sp = pack[s]
                new_st = round(max(t_join + 0.05, orig_t + delta - float(sp.get('lead', 0.0))), 3)
                if new_st < total_s - 0.15:
                    entry = float(sp.get('in', 0.0))
                    gain = max(-6.0, min(2.0, float(c.get('gain_db', -2))))
                    trim = min(float(c.get('trim') or sp.get('trim', sp['duration'] - entry)),
                               float(sp['duration']) - entry, max(0.1, total_s - new_st))
                    if trim >= 0.1:
                        level = min(sp['target_m'] - sp['m_max'] + gain, -3.0 - sp['true_peak'])
                        cues.append({
                            'sound': s, 'file': sp['file'], 'offset': round(entry, 3),
                            'trim': round(trim, 3), 'start': new_st, 'gain_db': round(level, 2),
                        })

    cues.sort(key=lambda c: c['start'])
    filtered = []
    for c in cues:
        if filtered and c['start'] - filtered[-1]['start'] < 0.45:
            continue
        filtered.append(c)

    if not filtered:
        return None
    obr.build_sfx_bus({'cues': filtered}, assets_dir, total_s)
    return assets_dir / 'sfx-bus.wav'


def _build_shifted_music(job_dir: Path, total_s: float, assets_dir: Path) -> Path | None:
    music = obr.resolve_music(job_dir)
    if not music:
        return None
    music = dict(music)
    # Shift start point inside the track loop so the entire music waveform is distinct from main
    span = float(music['loop_end']) - float(music['start'])
    if span > MUSIC_OFFSET_SHIFT_S + 2.0:
        music['start'] = round(float(music['start']) + MUSIC_OFFSET_SHIFT_S, 3)
    if music.get('drop') is not None:
        music['drop'] = None  # keep full energy from the new hook
    obr.build_music_bus(music, assets_dir, total_s, fade_in=0.25)
    return assets_dir / 'music-bus.wav'


def _measure_audio_qa(path: Path) -> dict:
    p = subprocess.run(
        ['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path),
         '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'],
        capture_output=True, text=True, check=True, timeout=180,
    )
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p.stderr, re.S)
    if not m:
        return {}
    st = json.loads(m.group(0))
    return {
        'integrated_lufs': float(st['input_i']),
        'true_peak_dbtp': float(st['input_tp']),
        'lra': float(st['input_lra']),
    }


def _build_trial_caption(job_dir: Path, script: dict, cut: dict | None = None) -> str:
    """Replace the opening hook line of the main IG caption and drop any stale old-hook recap paragraph."""
    hook = (script.get('caption_hook') or '').strip()
    orig_caption = ''
    try:
        import sqlite3
        con = sqlite3.connect('file:/srv/video-factory/network/registry.sqlite?mode=ro', uri=True, timeout=10)
        row = con.execute(
            'SELECT prepared FROM releases WHERE order_slug=? ORDER BY updated_at DESC LIMIT 1',
            (job_dir.name,),
        ).fetchone()
        con.close()
        if row and row[0]:
            prep = json.loads(row[0])
            orig_caption = ((prep.get('instagram:reels') or {}).get('caption') or '').strip()
    except Exception:
        pass

    if orig_caption:
        paras = [p.strip() for p in re.split(r'\n\s*\n', orig_caption) if p.strip()]
        if hook and paras:
            paras[0] = hook
            old_open = (cut or {}).get('old_opening_text') or ''
            if old_open and len(paras) > 2 and _overlap_share(paras[1], old_open) >= 0.30:
                paras.pop(1)
            return '\n\n'.join(paras).strip()
        return orig_caption

    # Fallback if no release row yet
    cta = ((_read_json(job_dir / 'job.json', {}) or {}).get('own_cta') or '').strip()
    return '\n\n'.join(x for x in (hook, cta) if x).strip()


def assemble_trial(job_dir: Path, cut: dict, script: dict, vsplice: dict, gfx: dict, *,
                   speed_factor: float | None = None,
                   pitch_shift: float = DEFAULT_PITCH_SHIFT) -> dict:
    if speed_factor is None:
        speed_factor = _trial_speed_for(job_dir)
    trial_dir = job_dir / 'trial'
    assets_dir = trial_dir / 'assets'
    assets_dir.mkdir(parents=True, exist_ok=True)

    t_join = float(vsplice['t_join'])
    tail_cut_s = float(vsplice['tail_cut_s'])
    tail_dur = float(vsplice['tail_dur'])
    total_s = float(vsplice['total_s'])
    xfade_s = round(XFADE_FRAMES / FPS, 6)
    open_target_s = round(t_join + xfade_s, 6)

    # 1. Splice silent video: clean new opening + subtly unicalized tail via smoothleft xfade
    opening_mp4 = Path(gfx['out_mp4'])
    orig_broll = job_dir / 'broll' / 'renders' / 'broll.mp4'
    spliced_v = trial_dir / 'trial-broll.mp4'

    # Deterministic micro-variation of tail unicalization (zoom 1.8%, subtle warmth/contrast, light film grain)
    tail_fx = 'scale=1100:1956:flags=lanczos,crop=1080:1920,eq=brightness=0.005:contrast=1.02:saturation=1.04,noise=alls=3:allf=t+u'
    vgraph = (
        f'[0:v]fps=30,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=0.5,'
        f'trim=0:{open_target_s:.6f},setpts=PTS-STARTPTS,format=yuv420p[op];'
        f'[1:v]trim=start={tail_cut_s:.6f}:duration={tail_dur:.6f},setpts=PTS-STARTPTS,'
        f'fps=30,{tail_fx},format=yuv420p[tl];'
        f'[op][tl]xfade=transition=smoothleft:duration={xfade_s:.6f}:offset={t_join:.6f},'
        f'fps=30,trim=0:{total_s:.6f},setpts=PTS-STARTPTS,format=yuv420p[v]'
    )
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(opening_mp4), '-i', str(orig_broll),
         '-filter_complex', vgraph, '-map', '[v]', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium',
         '-pix_fmt', 'yuv420p', '-r', '30', '-an', str(spliced_v)],
        check=True, timeout=600,
    )

    # 2. Pixel blank guard on spliced video (fixes edge blanks if any, fails on real blank runs)
    spliced_info = obr.video_info(spliced_v)
    wins = trial_dir / 'blank-windows.json'
    wins.write_text(json.dumps([[0, spliced_info['frames']]]), encoding='utf-8')
    fixed_v = trial_dir / 'trial-broll.fixed.mp4'
    bg = subprocess.run(
        [str(obr.MEDIA_PY), '-I', str(TOOLS / 'broll_blank.py'), str(spliced_v), str(wins), '--fix', str(fixed_v)],
        capture_output=True, text=True, timeout=600,
    )
    if bg.returncode:
        raise RuntimeError('Проверка пустых кадров пробного видео упала: ' + (bg.stderr or bg.stdout)[-300:])
    bg_res = json.loads(bg.stdout.strip().splitlines()[-1])
    if bg_res.get('left'):
        raise RuntimeError('В пробном видео остались пустые кадры на секундах: '
                           + ', '.join(f'{k / 30:.2f}' for k in bg_res['left'][:12]))
    if bg_res.get('fixed') and fixed_v.is_file():
        fixed_v.replace(spliced_v)
        _log(trial_dir, 'blank-fixed', frames=bg_res['fixed'])

    # 3. Audio mix: voice-master + ducked merged SFX + ducked shifted seamless music
    voice_master = trial_dir / 'voice-master.wav'
    sfx_bus = _build_merged_sfx(job_dir, vsplice, Path(gfx['sfx_json']), assets_dir)
    music_bus = _build_shifted_music(job_dir, total_s, assets_dir)
    narration_master = assets_dir / 'narration-master.wav'

    buses = []
    if sfx_bus and sfx_bus.is_file():
        buses.append((sfx_bus, 'sidechaincompress=threshold=0.1:ratio=2:attack=10:release=250'))
    if music_bus and music_bus.is_file():
        buses.append((music_bus, obr.MUSIC_DUCK))

    if not buses:
        shutil.copyfile(voice_master, narration_master)
    else:
        n = len(buses)
        agraph = f'[0:a]asplit={n + 1}[v]' + ''.join(f'[sc{k}]' for k in range(n)) + ';'
        for k, (_, comp) in enumerate(buses):
            agraph += f'[{k + 1}:a][sc{k}]{comp}[d{k}];'
        agraph += ('[v]' + ''.join(f'[d{k}]' for k in range(n))
                   + f'amix=inputs={n + 1}:normalize=0:duration=first,alimiter=limit={obr.MIX_LIMIT}:level=false[out]')
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(voice_master)]
        for path, _ in buses:
            cmd += ['-i', str(path)]
        cmd += ['-filter_complex', agraph, '-map', '[out]', '-ar', '48000', '-ac', '2', str(narration_master)]
        subprocess.run(cmd, check=True, timeout=300)

    # 4. Mux final.mp4 (raw speed, clean metadata)
    final_mp4 = trial_dir / 'final.mp4'
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(spliced_v), '-i', str(narration_master),
         '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy',
         '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-shortest',
         '-map_metadata', '-1', '-movflags', '+faststart', str(final_mp4)],
        check=True, timeout=300,
    )

    # 5. Speed + subtle pitch shift + clean metadata -> final-x1.15.mp4
    # (named final-x1.15.mp4 for convention; real speed is speed_factor e.g. 1.17)
    fast_mp4 = trial_dir / 'final-x1.15.mp4'
    fast_partial = trial_dir / 'final-x1.15.partial.mp4'
    fast_partial.unlink(missing_ok=True)
    tempo_comp = speed_factor / pitch_shift
    # Smooth motion-interpolated video in 2 threads (safe for WSL RAM) then mux shifted audio + strip metadata
    smooth_only = trial_dir / 'smooth-v.partial.mp4'
    smooth_only.unlink(missing_ok=True)
    log_speed = trial_dir / 'speed.log'
    sp = obr.compute_try('smooth', final_mp4, smooth_only, 'speed', 1800, log=log_speed, factor=speed_factor)
    if sp is None:
        sp = subprocess.run(
            ['/usr/bin/python3', str(obr.SMOOTH_TOOL), 'speed', '--input', str(final_mp4),
             '--output', str(smooth_only), '--factor', str(speed_factor), '--log', str(log_speed), '--jobs', '2'],
            capture_output=True, text=True, timeout=1800,
        )
    if sp.returncode == 0 and smooth_only.is_file():
        # Replace audio with subtle pitch-shifted + tempo-matched track and strip all metadata
        subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(smooth_only), '-i', str(final_mp4),
             '-filter_complex', f'[1:a]asetrate=48000*{pitch_shift:.5f},aresample=48000,atempo={tempo_comp:.6f}[a]',
             '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy',
             '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-shortest',
             '-map_metadata', '-1', '-fflags', '+bitexact', '-movflags', '+faststart', str(fast_partial)],
            check=True, timeout=300,
        )
        smooth_only.unlink(missing_ok=True)
    else:
        subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(final_mp4),
             '-filter_complex',
             f'[0:v]setpts=PTS/{speed_factor:.5f},fps=30[v];'
             f'[0:a]asetrate=48000*{pitch_shift:.5f},aresample=48000,atempo={tempo_comp:.6f}[a]',
             '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17',
             '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-color_primaries', 'bt709',
             '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv',
             '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
             '-map_metadata', '-1', '-fflags', '+bitexact', '-movflags', '+faststart', str(fast_partial)],
            check=True, timeout=600,
        )
    os.replace(fast_partial, fast_mp4)
    os.chmod(fast_mp4, 0o644)

    # 6. Fresh cover from new opening (1.5s into final-x1.15.mp4)
    cover_jpg = trial_dir / 'cover.jpg'
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '1.5', '-i', str(fast_mp4),
         '-frames:v', '1', '-q:v', '2', str(cover_jpg)],
        check=True, timeout=60,
    )

    # 7. Caption
    caption = _build_trial_caption(job_dir, script, cut)
    caption_path = trial_dir / 'caption.txt'
    caption_path.write_text(caption + '\n', encoding='utf-8')

    # 8. Visual contact sheets (opening + exact splice zone) and final QA
    fast_info = obr.video_info(fast_mp4)
    audio_qa = _measure_audio_qa(fast_mp4)
    if (fast_info['width'], fast_info['height']) != (1080, 1920) or not fast_info['audio']:
        raise RuntimeError(f'Итоговый пробный файл не прошёл проверку параметров: {fast_info}')
    if fast_info['duration'] < 15.0 or fast_info['duration'] > 85.0:
        raise RuntimeError(f'Подозрительная длина пробного видео: {fast_info["duration"]:.2f} с')
    if audio_qa and (audio_qa['integrated_lufs'] < -20.0 or audio_qa['integrated_lufs'] > -10.0):
        raise RuntimeError(f'Громкость пробного видео вне нормы: {audio_qa}')

    join_fast_s = t_join / speed_factor
    open_sheet = trial_dir / 'motion-opening.jpg'
    splice_sheet = trial_dir / 'splice-check.jpg'
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-t', f'{join_fast_s + 0.5:.2f}', '-i', str(fast_mp4),
         '-vf', 'fps=1.5,scale=270:480,tile=6x3', '-frames:v', '1', str(open_sheet)],
        check=False, timeout=120,
    )
    sp_start = max(0.0, join_fast_s - 1.2)
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{sp_start:.2f}', '-t', '3.0', '-i', str(fast_mp4),
         '-vf', 'fps=4,scale=270:480,tile=6x2', '-frames:v', '1', str(splice_sheet)],
        check=False, timeout=120,
    )

    qa = {
        'passed': True,
        'video': fast_info,
        'audio': audio_qa,
        'join_fast_s': round(join_fast_s, 3),
        'speed_factor': speed_factor,
        'pitch_shift': pitch_shift,
        'blank_fixed': bg_res.get('fixed', 0),
        'checked_at': _now(),
    }
    _write_json(trial_dir / 'qa.json', qa)

    meta = {
        'status': 'ready',
        'slug': job_dir.name,
        'account': (_read_json(job_dir / 'job.json', {}) or {}).get('account'),
        'video': str(fast_mp4),
        'raw_video': str(final_mp4),
        'cover': str(cover_jpg),
        'caption_file': str(caption_path),
        'caption': caption,
        'opening_text': script['opening_text'],
        'angle': script.get('angle'),
        'caption_hook': script.get('caption_hook'),
        'spoken_chars': vsplice['spoken_chars'],
        't_join_raw': t_join,
        't_join_fast': round(join_fast_s, 3),
        'tail_cut_s': tail_cut_s,
        'duration': round(fast_info['duration'], 3),
        'qa': qa,
        'motion_opening': str(open_sheet),
        'splice_check': str(splice_sheet),
        'created_at': _now(),
    }
    _write_json(trial_dir / 'meta.json', meta)
    # Clean heavy intermediate buffers (keep final MP4s, cover, opening.mp3, sheets, metadata)
    for tmp_p in (spliced_v, assets_dir / 'sfx-bus.wav', assets_dir / 'music-bus.wav',
                  assets_dir / 'narration-master.wav', trial_dir / 'tail-norm.wav'):
        try:
            tmp_p.unlink(missing_ok=True)
        except OSError:
            pass
    _log(trial_dir, 'assembled', duration=meta['duration'], lufs=audio_qa.get('integrated_lufs'),
         join_fast_s=meta['t_join_fast'])
    return meta


# ---------- Orchestrator ----------

def build(slug: str, *, force_budget=False, min_voice_chars=DEFAULT_MIN_VOICE_CHARS,
          stop_after=None, graphics_timeout=2400) -> dict:
    job_dir = obr.jobdir(slug)
    trial_dir = job_dir / 'trial'
    trial_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    _log(trial_dir, 'start', slug=slug, force_budget=force_budget)

    with obr.Lock(trial_dir / '.build.lock'):
        cut = find_cut_point(job_dir)
        if stop_after == 'cut':
            return {'stage': 'cut', 'cut': cut}

        script = rewrite_opening(job_dir, cut)
        if stop_after == 'script':
            return {'stage': 'script', 'cut': cut, 'script': script}

        vsplice = build_voice(job_dir, cut, script, force_budget=force_budget,
                              min_voice_chars=min_voice_chars)
        if stop_after == 'voice':
            return {'stage': 'voice', 'cut': cut, 'script': script, 'vsplice': vsplice}

        gfx = build_opening_graphics(job_dir, cut, script, vsplice, timeout=graphics_timeout)
        if stop_after == 'graphics':
            return {'stage': 'graphics', 'cut': cut, 'script': script, 'vsplice': vsplice, 'gfx': gfx}

        meta = assemble_trial(job_dir, cut, script, vsplice, gfx)
        meta['elapsed_seconds'] = round(time.monotonic() - t0, 1)
        _write_json(trial_dir / 'meta.json', meta)
        _log(trial_dir, 'done', elapsed_seconds=meta['elapsed_seconds'])
        return meta


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build a Trial Reel branch for a finished own-broll order')
    sub = ap.add_subparsers(dest='cmd', required=True)

    pb = sub.add_parser('build')
    pb.add_argument('slug')
    pb.add_argument('--force-budget', action='store_true', help='Ignore ElevenLabs reserve floor (for manual test)')
    pb.add_argument('--min-voice-chars', type=int, default=DEFAULT_MIN_VOICE_CHARS)
    pb.add_argument('--stop-after', choices=['cut', 'script', 'voice', 'graphics'])

    ps = sub.add_parser('status')
    ps.add_argument('slug')

    args = ap.parse_args(argv)
    if args.cmd == 'status':
        job_dir = obr.jobdir(args.slug)
        meta = _read_json(job_dir / 'trial' / 'meta.json')
        print(json.dumps(meta or {'status': 'none', 'slug': args.slug}, ensure_ascii=False, indent=2))
        return 0
    try:
        res = build(args.slug, force_budget=args.force_budget,
                    min_voice_chars=args.min_voice_chars, stop_after=args.stop_after)
        print(json.dumps({'ok': True, **res}, ensure_ascii=False, indent=2))
        return 0
    except BudgetHold as e:
        print(json.dumps({'ok': False, 'hold': True, 'error': str(e)}, ensure_ascii=False, indent=2))
        return 2
    except Exception as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
