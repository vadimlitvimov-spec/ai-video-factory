"""YouTube long-video listener, transcript condenser, and smart clip/frame extractor for «AI Factory Channel» (07.12.2026).

Stdlib only inside the network process; uses existing WSL tools:
- common.YTDLP (/srv/video-factory/projects/stage5/venv/bin/yt-dlp) + common.YT_COOKIES
- ffmpeg / ffprobe (system)
- faster-whisper + Pillow via common.FACTORY_PY (/opt/video-factory/venv/bin/python) / align-venv
- YouTube mn-mirror fallback (same trick as obr.py 06.12) to avoid Russian GGC SSL handshake timeouts.
"""
import concurrent.futures as cf
import html
import json
import math
import os
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

from network import common

YT_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')
YT_HOST_RE = re.compile(r'^(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)$', re.I)

JUNK_HOSTS = re.compile(
    r'(^|\.)(youtube\.com|youtu\.be|t\.me|telegram\.me|instagram\.com|tiktok\.com|vk\.com|ok\.ru|'
    r'facebook\.com|fb\.com|linkedin\.com|threads\.net|patreon\.com|boosty\.to|buymeacoffee\.com|'
    r'ko-fi\.com|donationalerts\.com|discord\.gg|discord\.com|twitch\.tv|spotify\.com|'
    r'podcasts\.apple\.com|music\.apple\.com|amzn\.to|amazon\.com|linktr\.ee|taplink\.cc|beacons\.ai|'
    r'calendly\.com|typeform\.com|substack\.com|skool\.com)$',
    re.I,
)
PROMO_LINE_RE = re.compile(
    r'подпис|телеграм|тг[- ]?канал|инста|донат|поддерж|сотруднич|реклам|спонсор|sponsor|merch|'
    r'follow\s+me|subscribe|newsletter|book\s+a\s+call|coaching|consult|курс[аеу]?\b|обучен|'
    r'мой\s+канал|мои\s+соц|promo\s*code|промокод|affiliate|партнёрск|скидк[аи]',
    re.I,
)
X_STATUS_RE = re.compile(r'^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/[^/\s]+/status/\d+', re.I)
GITHUB_REPO_RE = re.compile(r'^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)(?:/.*)?$', re.I)
TRACKING_PARAMS = {'si', 'fbclid', 'gclid', 'ref', 'ref_src', 'feature', 'pp', 's', 't'}

MAX_WHISPER_SECONDS = 9000  # 2.5 hours without captions
RAW_TRANSCRIPT_LIMIT = 52000
CHUNK_SIZE = 36000


def _norm_repo(url):
    m = GITHUB_REPO_RE.match(url or '')
    if not m:
        return url
    owner, repo = m.group(1), re.sub(r'\.git$', '', m.group(2), flags=re.I)
    if owner.lower() in {'features', 'topics', 'trending', 'explore', 'marketplace', 'orgs', 'sponsors', 'about', 'login', 'pricing'}:
        return url
    return f'https://github.com/{owner}/{repo}'


def _clean_url(raw):
    u = str(raw or '').strip().rstrip('.,;:!?)]»"\'')
    if not re.match(r'^https?://', u, re.I):
        return ''
    try:
        parts = urllib.parse.urlsplit(u)
    except ValueError:
        return ''
    if not parts.hostname:
        return ''
    qs = urllib.parse.parse_qsl(parts.query, keep_blank_values=False)
    kept = [(k, v) for k, v in qs if not k.lower().startswith('utm_') and k.lower() not in TRACKING_PARAMS]
    cleaned = urllib.parse.urlunsplit((parts.scheme.lower(), parts.netloc, parts.path,
                                       urllib.parse.urlencode(kept), ''))
    return _norm_repo(cleaned)


def parse_youtube_url(url):
    """Return {'video_id', 'url', 'is_shorts', 'raw_url'} for a YouTube video URL, else None."""
    raw = str(url or '').strip().rstrip('.,;:!?)]»"\'')
    if not re.match(r'^https?://', raw, re.I):
        return None
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    host = (parts.hostname or '').lower()
    if not YT_HOST_RE.match(host):
        return None
    segs = [s for s in parts.path.split('/') if s]
    vid, is_shorts = '', False
    if host.endswith('youtu.be'):
        if segs and YT_ID_RE.match(segs[0]):
            vid = segs[0]
    else:
        if segs and segs[0] == 'watch':
            v = (urllib.parse.parse_qs(parts.query).get('v') or [''])[0]
            if YT_ID_RE.match(v):
                vid = v
        elif len(segs) >= 2 and segs[0] in ('shorts', 'live', 'embed', 'v') and YT_ID_RE.match(segs[1]):
            vid = segs[1]
            is_shorts = segs[0] == 'shorts'
    if not vid:
        return None
    return {
        'video_id': vid,
        'url': f'https://www.youtube.com/watch?v={vid}',
        'is_shorts': is_shorts,
        'raw_url': raw,
    }


def extract_youtube_url(text, links=()):
    """Find the first YouTube video URL in links or raw text."""
    for u in list(links or []):
        parsed = parse_youtube_url(u)
        if parsed:
            return parsed
    for m in re.finditer(r'https?://[^\s<>"\'«»)\]]+', str(text or ''), re.I):
        parsed = parse_youtube_url(m.group(0))
        if parsed:
            return parsed
    return None


def strip_owner_note(text):
    """Remove URLs from the owner's message so any extra hint (e.g. 'вытащи только сервисы') remains."""
    cleaned = re.sub(r'https?://[^\s<>"\'«»)\]]+', ' ', str(text or ''), flags=re.I)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -—:,;')
    return cleaned[:500]


def extract_useful_links(description):
    """Extract non-promo tool/GitHub/site URLs and X status URLs from a YouTube description."""
    useful, x_links, seen = [], [], set()
    for line in str(description or '').splitlines():
        urls = re.findall(r'https?://[^\s<>"\'«»)\]]+', line, flags=re.I)
        if not urls:
            continue
        is_promo_line = bool(PROMO_LINE_RE.search(line))
        for raw in urls:
            u = _clean_url(raw)
            if not u:
                continue
            key = u.lower().rstrip('/')
            if key in seen:
                continue
            host = (urllib.parse.urlsplit(u).hostname or '').lower()
            if X_STATUS_RE.match(u):
                seen.add(key)
                if len(x_links) < 4:
                    x_links.append(u)
                continue
            if host in ('x.com', 'twitter.com', 'www.x.com', 'www.twitter.com', 'mobile.x.com'):
                continue
            if JUNK_HOSTS.search(host):
                continue
            is_gh = bool(GITHUB_REPO_RE.match(u))
            if is_promo_line and not is_gh:
                continue
            seen.add(key)
            useful.append((0 if is_gh else 1, u))
    useful.sort(key=lambda pair: pair[0])
    return [u for _, u in useful[:10]], x_links


def fmt_ts(sec):
    sec = max(0, int(round(float(sec or 0))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def _prepare_cookies(work):
    dst = Path(work) / 'cookies.txt'
    if not dst.is_file() and common.YT_COOKIES.is_file():
        shutil.copyfile(common.YT_COOKIES, dst)
        dst.chmod(0o600)
    return dst if dst.is_file() else None


def _ytdlp(work, *args, timeout=180):
    node = shutil.which('node') or ('/usr/local/bin/node' if Path('/usr/local/bin/node').is_file() else 'node')
    cmd = [
        str(common.YTDLP), '--ignore-config', '--no-playlist', '--no-progress', '--socket-timeout', '20',
        '--js-runtimes', 'node:' + node,
    ]
    ck = _prepare_cookies(work)
    if ck:
        cmd += ['--cookies', str(ck)]
    return subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)


def _clean_caption_text(s):
    s = html.unescape(re.sub(r'<[^>]+>', ' ', str(s or '')))
    s = re.sub(r'\[(?:music|applause|laughter|cheering|silence|música|musique|музыка|аплодисменты|смех)[^\]]*\]',
               '', s, flags=re.I)
    s = ' '.join(s.split()).strip()
    if not s or re.fullmatch(r'[♪♫\s.,!?-]+', s):
        return ''
    return s


def _dedup_lines(raw):
    """Deduplicate rolling YouTube captions where cue N+1 repeats or extends cue N."""
    out = []
    for stamp, text in raw:
        t = _clean_caption_text(text)
        if not t:
            continue
        try:
            sec = float(stamp)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(sec) or sec < 0:
            continue
        if out:
            prev_sec, prev = out[-1]
            if t == prev:
                continue
            # Auto-captions often emit growing prefixes or repeat the previous line at the start
            if sec - prev_sec <= 8.0:
                if t.startswith(prev) and len(t) > len(prev):
                    out[-1] = [prev_sec, t]
                    continue
                if prev.endswith(t):
                    continue
                # Strip overlapping tail/head words (e.g. rolling 2-line VTT)
                pw, tw = prev.split(), t.split()
                max_ov = min(len(pw), len(tw), 12)
                ov = 0
                for k in range(max_ov, 2, -1):
                    if [w.lower() for w in pw[-k:]] == [w.lower() for w in tw[:k]]:
                        ov = k
                        break
                if ov:
                    t = ' '.join(tw[ov:]).strip()
                    if not t:
                        continue
        out.append([round(sec, 1), t])
    return out


def _parse_json3(path):
    data = common.read_json(path, {}) or {}
    raw = []
    for ev in data.get('events') or []:
        segs = ev.get('segs') or []
        if not segs:
            continue
        txt = ''.join(str(seg.get('utf8') or '') for seg in segs)
        raw.append((float(ev.get('tStartMs') or 0) / 1000.0, txt))
    return _dedup_lines(raw)


_VTT_TIME_RE = re.compile(r'(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->')


def _parse_vtt(path):
    raw = []
    cur_sec, buf = None, []
    for line in Path(path).read_text(encoding='utf-8', errors='ignore').splitlines():
        m = _VTT_TIME_RE.match(line.strip())
        if m:
            if cur_sec is not None and buf:
                raw.append((cur_sec, ' '.join(buf)))
            h = int(m.group(1) or 0)
            cur_sec = h * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000.0
            buf = []
            continue
        s = line.strip()
        if not s:
            if cur_sec is not None and buf:
                raw.append((cur_sec, ' '.join(buf)))
                cur_sec, buf = None, []
            continue
        if cur_sec is None:
            continue
        if s.startswith(('WEBVTT', 'Kind:', 'Language:', 'NOTE')) or re.fullmatch(r'\d+', s):
            continue
        buf.append(s)
    if cur_sec is not None and buf:
        raw.append((cur_sec, ' '.join(buf)))
    return _dedup_lines(raw)


def _pick_sub_lang(meta):
    """Pick the best subtitle track: manual in original lang > manual ru/en > auto *-orig > auto meta lang."""
    meta_lang = str(meta.get('language') or '').split('-')[0].lower()
    subs = {k: v for k, v in (meta.get('subtitles') or {}).items() if k != 'live_chat' and v}
    autos = {k: v for k, v in (meta.get('automatic_captions') or {}).items() if k != 'live_chat' and v}

    def match_in(pool, prefix):
        if not prefix:
            return None
        if prefix in pool:
            return prefix
        for k in sorted(pool):
            if k.lower().split('-')[0] == prefix:
                return k
        return None

    for pref in (meta_lang, 'ru', 'en'):
        hit = match_in(subs, pref)
        if hit:
            return hit, True, hit.split('-')[0].lower()
    if subs:
        first = sorted(subs)[0]
        return first, True, first.split('-')[0].lower()

    # Automatic captions: prefer *-orig (actual spoken language)
    origs = [k for k in sorted(autos) if k.lower().endswith('-orig')]
    if origs:
        if meta_lang:
            for k in origs:
                if k.lower().split('-')[0] == meta_lang:
                    return k, False, meta_lang
        return origs[0], False, origs[0].split('-')[0].lower()
    for pref in (meta_lang, 'ru', 'en'):
        hit = match_in(autos, pref)
        if hit:
            return hit, False, hit.split('-')[0].lower()
    return None, False, meta_lang or 'en'


def _fetch_subtitles(url, meta, work):
    track, is_manual, lang = _pick_sub_lang(meta)
    work = Path(work)

    # Fast path (~0.4s): download subtitle directly from the URL already present in -J metadata.
    if track:
        pool = (meta.get('subtitles') if is_manual else meta.get('automatic_captions')) or {}
        entries = pool.get(track) or []
        for pref_ext in ('json3', 'vtt', 'srv3'):
            sub_url = next((e.get('url') for e in entries if e.get('ext') == pref_ext and e.get('url')), '')
            if not sub_url:
                continue
            dst = work / f'subs.{track}.{pref_ext}'
            try:
                p = subprocess.run(
                    ['curl', '-4', '-sS', '-L', '-o', str(dst), '-w', '%{http_code}',
                     '--connect-timeout', '8', '--max-time', '20',
                     '-H', 'User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
                     sub_url],
                    capture_output=True, text=True, timeout=25, stdin=subprocess.DEVNULL,
                )
                code_str = (p.stdout or '').strip()
                if code_str == '429':
                    dst.unlink(missing_ok=True)
                    return {'lines': [], 'source': None, 'lang': lang}  # IP rate-limited on timedtext -> straight to Whisper
                if p.returncode == 0 and code_str == '200' and dst.is_file() and dst.stat().st_size > 80:
                    lines = _parse_json3(dst) if pref_ext == 'json3' else _parse_vtt(dst)
                    if lines:
                        return {'lines': lines, 'source': f'субтитры YouTube ({track})', 'lang': lang}
            except (OSError, subprocess.SubprocessError):
                pass
            dst.unlink(missing_ok=True)

    attempts = []
    if track:
        attempts.append((track, is_manual))
    attempts.append(('.*-orig,ru,en', False))

    for spec, manual_only in attempts:
        for old in work.glob('subs.*'):
            old.unlink(missing_ok=True)
        flags = ['--skip-download', '--ignore-no-formats-error', '--write-subs']
        if not manual_only:
            flags.append('--write-auto-subs')
        flags += ['--sub-langs', spec, '--sub-format', 'json3/vtt/srt', '-o', str(work / 'subs'), '--', url]
        try:
            res = _ytdlp(work, *flags, timeout=120)
        except (OSError, subprocess.SubprocessError):
            continue
        if '429' in (res.stderr or ''):
            return {'lines': [], 'source': None, 'lang': lang}
        files = sorted(work.glob('subs.*'), key=lambda p: (
            0 if p.suffix == '.json3' else (1 if p.suffix == '.vtt' else 2),
            0 if 'orig' in p.name.lower() else 1,
            p.name,
        ))
        for f in files:
            try:
                lines = _parse_json3(f) if f.suffix == '.json3' else _parse_vtt(f)
            except Exception:  # noqa: BLE001
                lines = []
            if lines:
                code = f.name.split('.')[-2] if len(f.name.split('.')) >= 3 else lang
                detected_lang = code.split('-')[0].lower() or lang
                return {'lines': lines, 'source': f'субтитры YouTube ({code})', 'lang': detected_lang}
    return {'lines': [], 'source': None, 'lang': lang}


def _curl_probe(url, timeout=8):
    try:
        p = subprocess.run(
            ['curl', '-4', '-sS', '-L', '-o', '/dev/null', '-w', '%{http_code}',
             '-r', '0-1023', '--connect-timeout', '5', '--max-time', str(timeout), url],
            capture_output=True, text=True, timeout=timeout + 3, stdin=subprocess.DEVNULL,
        )
        return p.returncode == 0 and p.stdout.strip() in ('200', '206')
    except (OSError, subprocess.SubprocessError):
        return False


def resolve_working_stream_url(stream_url):
    """Bypass unreachable Russian GGC hosts by swapping to working mn mirrors (same trick as obr.py 06.12)."""
    if _curl_probe(stream_url, timeout=8):
        return stream_url
    parsed = urllib.parse.urlsplit(stream_url)
    mn = (urllib.parse.parse_qs(parsed.query).get('mn') or [''])[0].split(',')
    candidates = [f'rr{n}---{host}.googlevideo.com' for host in mn[1:] if host for n in (1, 2)]
    for host in candidates:
        alt = stream_url.replace(parsed.hostname or '', host, 1)
        if _curl_probe(alt, timeout=8):
            return alt
    return stream_url


def _download_curl_resumable(url, dest, max_bytes=350 * 1024 * 1024):
    dest = Path(dest)
    for _ in range(3):
        cmd = [
            'curl', '-4', '-sS', '-L', '-C', '-', '--fail',
            '--connect-timeout', '15', '--speed-limit', '10240', '--speed-time', '25',
            '--max-filesize', str(max_bytes), '--max-time', '420', '-o', str(dest), url,
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=450, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            continue
        if p.returncode == 0 and dest.is_file() and dest.stat().st_size > 16384:
            return True
        if p.returncode not in (18, 28, 56):
            break
    return False


def _fetch_whisper(url, meta, work):
    dur = float(meta.get('duration') or 0)
    if dur > MAX_WHISPER_SECONDS:
        raise RuntimeError(f'У видео длительностью {fmt_ts(dur)} нет субтитров — распознавать звук дольше 2,5 ч слишком тяжело')
    work = Path(work)
    audio_file = None
    proc = _ytdlp(work, '-f', 'ba/b', '--max-filesize', '350M', '-o', str(work / 'audio.%(ext)s'), '--', url, timeout=600)
    files = sorted(p for p in work.glob('audio.*') if p.suffix not in ('.part', '.ytdl'))
    if proc.returncode == 0 and files:
        audio_file = files[0]
    else:
        # CDN fallback: resolve working mn mirror and fetch audio via curl
        gp = _ytdlp(work, '-f', 'ba/b', '-g', '--', url, timeout=90)
        urls = [ln.strip() for ln in (gp.stdout or '').splitlines() if ln.strip().startswith('https://')]
        if urls:
            working = resolve_working_stream_url(urls[0])
            dst = work / 'audio.fallback.media'
            if _download_curl_resumable(working, dst):
                audio_file = dst
    if not audio_file or not audio_file.is_file():
        raise RuntimeError('Не удалось скачать аудиодорожку видео для распознавания речи')

    align_py = common.YTDLP.parents[2] / 'align-venv' / 'bin' / 'python'
    python = align_py if align_py.is_file() else common.FACTORY_PY
    dest = work / 'whisper.json'
    script = (
        'import json, sys; from pathlib import Path; from faster_whisper import WhisperModel; '
        'm = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=8); '
        'segs, info = m.transcribe(sys.argv[1], beam_size=1, vad_filter=True, word_timestamps=False); '
        'out = {"language": info.language, "segments": [{"start": s.start, "text": s.text} for s in segs]}; '
        'Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")'
    )
    res = subprocess.run([str(python), '-c', script, str(audio_file), str(dest)],
                         capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    if res.returncode != 0 or not dest.is_file():
        raise RuntimeError('Whisper не смог распознать речь: ' + (res.stderr or res.stdout or '')[-160:])
    data = common.read_json(dest, {}) or {}
    lines = _dedup_lines((seg.get('start', 0), seg.get('text', '')) for seg in (data.get('segments') or []))
    return {
        'lines': lines,
        'source': 'распознавание Whisper',
        'lang': str(data.get('language') or meta.get('language') or 'en').split('-')[0].lower(),
    }


def format_transcript(lines, block_sec=30):
    """Group timestamped cues into clean ~30-second blocks with [MM:SS] markers."""
    if not lines:
        return ''
    blocks, cur_start, cur_parts = [], None, []
    for sec, text in lines:
        if cur_start is None:
            cur_start = sec
        if sec - cur_start >= block_sec and cur_parts:
            blocks.append(f'[{fmt_ts(cur_start)}] ' + ' '.join(cur_parts))
            cur_start, cur_parts = sec, [text]
        else:
            cur_parts.append(text)
    if cur_parts:
        blocks.append(f'[{fmt_ts(cur_start)}] ' + ' '.join(cur_parts))
    return '\n'.join(blocks)


def fetch_video(url, work):
    """Fetch YouTube metadata, chapters, useful description links, and full timestamped speech transcript."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    proc = _ytdlp(work, '-J', '--skip-download', '--', url, timeout=120)
    if proc.returncode != 0 or not (proc.stdout or '').strip():
        err = (proc.stderr or proc.stdout or 'ошибка yt-dlp').strip().splitlines()[-1:]
        raise RuntimeError('Не удалось открыть видео на YouTube: ' + (err[0][:180] if err else 'нет ответа'))
    try:
        meta = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError('YouTube вернул битые метаданные') from None
    if meta.get('is_live'):
        raise RuntimeError('Это идущий прямой эфир — дождись записи и скинь ссылку снова')

    dur = int(round(float(meta.get('duration') or 0)))
    chapters = [
        {'start': int(round(float(c.get('start_time') or 0))), 'title': str(c.get('title') or '').strip()}
        for c in (meta.get('chapters') or []) if str(c.get('title') or '').strip()
    ]
    description = str(meta.get('description') or '')
    useful_links, x_links = extract_useful_links(description)

    speech = _fetch_subtitles(url, meta, work)
    word_count = sum(len(t.split()) for _, t in speech['lines'])
    if not speech['lines'] or (dur >= 90 and word_count < 20):
        speech = _fetch_whisper(url, meta, work)
    if not speech['lines']:
        raise RuntimeError('В этом видео не нашлось речи (ни субтитров, ни распознаваемого звука)')

    transcript = format_transcript(speech['lines'], block_sec=30)
    return {
        'video_id': str(meta.get('id') or ''),
        'url': f"https://www.youtube.com/watch?v={meta.get('id') or ''}",
        'title': str(meta.get('title') or '').strip(),
        'channel': str(meta.get('channel') or meta.get('uploader') or '').strip(),
        'duration': dur,
        'lang': speech.get('lang') or str(meta.get('language') or 'en').split('-')[0].lower(),
        'view_count': int(meta.get('view_count') or 0),
        'upload_date': str(meta.get('upload_date') or ''),
        'description': description[:5000],
        'chapters': chapters[:40],
        'useful_links': useful_links,
        'x_links': x_links,
        'speech_source': speech.get('source') or '',
        'transcript': transcript,
        'lines_count': len(speech['lines']),
    }


def condense_if_long(info, ask_text_fn):
    """Keep full transcript up to RAW_TRANSCRIPT_LIMIT chars; for 1–3h videos, condense chunks while keeping [MM:SS]."""
    transcript = info.get('transcript') or ''
    if len(transcript) <= RAW_TRANSCRIPT_LIMIT:
        return transcript

    lines = transcript.splitlines()
    chunks, cur, cur_len = [], [], 0
    for ln in lines:
        if cur and cur_len + len(ln) + 1 > CHUNK_SIZE:
            chunks.append('\n'.join(cur))
            cur, cur_len = [ln], len(ln)
        else:
            cur.append(ln)
            cur_len += len(ln) + 1
    if cur:
        chunks.append('\n'.join(cur))

    digests = []
    for idx, chunk in enumerate(chunks, 1):
        prompt = '\n'.join([
            f'Это часть {idx} из {len(chunks)} расшифровки длинного YouTube-видео «{info.get("title", "")}».',
            'Сделай плотную фактологическую выжимку этой части по-русски (до 3 500 знаков):',
            '- Выпиши ВСЕ конкретные инструменты, сервисы, модели, настройки, приёмы, шаги, цифры, команды и промпты.',
            '- Выкинь приветствия, воду, повторы, рекламу и общие рассуждения.',
            '- Обязательно сохраняй точные таймкоды [MM:SS] там, где на экране показывают наглядное демо, интерфейс, '
            'схему, таблицу или результат «до/после» (помечай словом [ЭКРАН]).',
            '- Не выдумывай ничего от себя.',
            '',
            chunk,
        ])
        part = ask_text_fn(prompt, f'yt-chunk-{idx}')
        digests.append(f'=== Часть {idx}/{len(chunks)} ===\n{part.strip()}')
    return '\n\n'.join(digests)


def get_stream_urls(url, work):
    """Resolve working direct H.264/MP4 video (<=720p) and optional audio URLs with mn-mirror CDN fallback."""
    work = Path(work)
    proc = _ytdlp(
        work, '-f',
        'bv*[height<=720][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=720][ext=mp4]+ba[ext=m4a]/'
        'b[height<=720][ext=mp4]/bv*[height<=720]+ba/b[height<=720]',
        '-g', '--', url, timeout=90,
    )
    urls = [ln.strip() for ln in (proc.stdout or '').splitlines() if ln.strip().startswith('https://')]
    if not urls:
        return None
    video_url = resolve_working_stream_url(urls[0])
    audio_url = resolve_working_stream_url(urls[1]) if len(urls) >= 2 else None
    return {'video': video_url, 'audio': audio_url}


def cut_clip(streams, start_sec, end_sec, out_mp4, keep_audio=True, url=None, work=None, max_mb=42):
    """Cut a 12–48s HD MP4 demo clip from a YouTube video without downloading the whole video."""
    out_mp4 = Path(out_mp4)
    out_mp4.unlink(missing_ok=True)
    start = max(0.0, float(start_sec))
    dur = max(12.0, min(48.0, float(end_sec) - start))

    def _ok(path):
        return path.is_file() and 80_000 < path.stat().st_size <= max_mb * 1024 * 1024

    if streams and streams.get('video'):
        cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
               '-ss', f'{start:.2f}', '-t', f'{dur:.2f}', '-i', streams['video']]
        if keep_audio and streams.get('audio'):
            cmd += ['-ss', f'{start:.2f}', '-t', f'{dur:.2f}', '-i', streams['audio'],
                    '-map', '0:v:0', '-map', '1:a:0']
        else:
            cmd += ['-map', '0:v:0']
            if keep_audio and not streams.get('audio'):
                cmd += ['-map', '0:a?']
        cmd += ['-vf', "scale='min(1280,iw)':-2", '-c:v', 'libx264', '-preset', 'veryfast',
                '-crf', '24', '-pix_fmt', 'yuv420p']
        if keep_audio:
            cmd += ['-c:a', 'aac', '-b:a', '128k']
        else:
            cmd += ['-an']
        cmd += ['-movflags', '+faststart', str(out_mp4)]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            out_mp4.unlink(missing_ok=True)
        if _ok(out_mp4):
            return out_mp4
        out_mp4.unlink(missing_ok=True)

    # Fallback via yt-dlp --download-sections
    if url and work:
        raw_out = Path(work) / 'clip-raw.mp4'
        raw_out.unlink(missing_ok=True)
        section = f'*{int(start)}-{int(start + dur)}'
        try:
            _ytdlp(
                work, '--download-sections', section, '--force-keyframes-at-cuts',
                '-f', 'bv*[height<=720]+ba/b[height<=720]', '--merge-output-format', 'mp4',
                '-o', str(raw_out), '--', url, timeout=240,
            )
            if raw_out.is_file() and raw_out.stat().st_size > 50_000:
                cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(raw_out),
                       '-vf', "scale='min(1280,iw)':-2", '-c:v', 'libx264', '-preset', 'veryfast',
                       '-crf', '24', '-pix_fmt', 'yuv420p']
                cmd += (['-c:a', 'aac', '-b:a', '128k'] if keep_audio else ['-an'])
                cmd += ['-movflags', '+faststart', str(out_mp4)]
                subprocess.run(cmd, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            out_mp4.unlink(missing_ok=True)
        finally:
            raw_out.unlink(missing_ok=True)
        if _ok(out_mp4):
            return out_mp4
        out_mp4.unlink(missing_ok=True)
    return None


def grab_frames(streams, timestamps, work, duration=0):
    """Extract up to 6 clean JPEGs at given timestamps directly from the remote video stream."""
    work = Path(work)
    if not streams or not streams.get('video'):
        return []
    seen_ts, clean_ts = [], []
    for t in timestamps or []:
        try:
            sec = float(t)
        except (TypeError, ValueError):
            continue
        if duration > 20:
            sec = max(4.0, min(float(duration) - 4.0, sec))
        else:
            sec = max(0.5, sec)
        if any(abs(sec - s) < 4.0 for s in seen_ts):
            continue
        seen_ts.append(sec)
        clean_ts.append(sec)
        if len(clean_ts) >= 6:
            break

    def _one(pair):
        idx, sec = pair
        dst = work / f'yt-cand-{idx}.jpg'
        dst.unlink(missing_ok=True)
        cmd = [
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
            '-ss', f'{sec:.2f}', '-i', streams['video'],
            '-frames:v', '1', '-vf', "scale='min(1280,iw)':-2", '-q:v', '3', str(dst),
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            dst.unlink(missing_ok=True)
            return None
        if dst.is_file() and dst.stat().st_size > 12_000:
            return {'sec': round(sec, 1), 'path': dst}
        dst.unlink(missing_ok=True)
        return None

    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        out = [r for r in pool.map(_one, enumerate(clean_ts)) if r]
    return out


def build_contact_sheet(frames, out_path):
    """Arrange 1..6 candidate frames in a crisp numbered grid (1..N) so the model can pick the best 1–3 in one call."""
    if not frames:
        return None
    out_path = Path(out_path)
    out_path.unlink(missing_ok=True)
    paths = [str(f['path']) for f in frames]
    labels = [f"{i + 1} ({fmt_ts(f['sec'])})" for i, f in enumerate(frames)]
    script = r'''
import json, math, sys
from PIL import Image, ImageDraw, ImageFont

paths = json.loads(sys.argv[1])
labels = json.loads(sys.argv[2])
out_path = sys.argv[3]
n = len(paths)
cols = 2 if n <= 4 else 3
rows = math.ceil(n / cols)
tw, th, pad = 540, 310, 12
canvas = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (24, 24, 28))
draw = ImageDraw.Draw(canvas)
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
except Exception:
    font = ImageFont.load_default()
for idx, (p, lbl) in enumerate(zip(paths, labels)):
    im = Image.open(p).convert("RGB")
    im.thumbnail((tw, th), Image.Resampling.LANCZOS)
    c, r = idx % cols, idx // cols
    x0 = pad + c * (tw + pad) + (tw - im.width) // 2
    y0 = pad + r * (th + pad) + (th - im.height) // 2
    canvas.paste(im, (x0, y0))
    bx, by = pad + c * (tw + pad) + 8, pad + r * (th + pad) + 8
    bbox = draw.textbbox((0, 0), lbl, font=font)
    bw, bh = bbox[2] - bbox[0] + 18, bbox[3] - bbox[1] + 12
    draw.rectangle([bx, by, bx + bw, by + bh], fill=(255, 90, 31))
    draw.text((bx + 9, by + 4), lbl, fill=(255, 255, 255), font=font)
canvas.save(out_path, "JPEG", quality=86)
'''
    res = subprocess.run(
        [str(common.FACTORY_PY), '-c', script, json.dumps(paths), json.dumps(labels), str(out_path)],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
    )
    if res.returncode == 0 and out_path.is_file():
        if os.geteuid() == 0:
            import grp
            os.chown(out_path, 0, grp.getgrnam('factory').gr_gid)
            os.chmod(out_path, 0o640)
        return out_path
    return None
