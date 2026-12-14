#!/usr/bin/python3
"""Donor scout (owner 2026-10-07: «режим, где агент ищет карусель и видео под донора; источники — подписки
Instagram и YouTube»). On command, fresh posts (default <= 14 days) of the server accounts' subscriptions:
YouTube Shorts -> donors for own-broll, Instagram carousels -> donors for the carousel mode.

  scout.py <run> collect-ig                       followings + last 12 posts of each (scout_ig.py; browser is up)
  scout.py <run> rest [--days 14] [--top 5]       collect-yt, select, screen en (+ ru as a fallback), rank, report
  scout.py <run> collect-yt | select | screen en|ru | rank | report | status     one step

Run as factory; `donor-scout start` (scout.sh, root) makes the run directory and brings the Instagram browser up
and down. What we already made, and what an earlier run offered, is skipped. Who reaches the agents (owner
2026-10-07/08): YouTube — every fresh short over the owner's bar (5000 views and 200 likes, YouTube only; age-
adjusted) plus smaller channels' hits (x3 their own median); Instagram — no absolute bar (another platform): text
carousels at or above the author's own median (pinned excluded), mostly-video carousels never. One Codex agent per
candidate (speech — YouTube captions, else faster-whisper — + frame sheets / all slides attached) ->
agents/<id>/card.json; one agent ranks the cards -> pick.json; report.md + cover sheets for the chat.
English first, Russian only when English gives fewer than --top good ones.
"""
import argparse
import concurrent.futures as cf
import html as htmlmod
import http.cookiejar
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, '/opt/video-factory-own-broll/tools')
import codex_run  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompts as P  # noqa: E402
import yt_tools  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = Path('/srv/video-factory/projects/donor-scout')
PROJECTS = Path('/srv/video-factory/projects')
VENV_PY = '/opt/video-factory/venv/bin/python'
CARD = {'model': 'gpt-6.1-sol', 'effort': 'high', 'agy_role': 'feed-card'}
RANK = {'model': 'gpt-6.1-sol', 'effort': 'xhigh', 'agy_role': 'feed-rank'}   # agy_role: owner 2026-12-03, Neon
YT_BAR = {'views': 5000, 'likes': 200}   # the owner's donor bar — YouTube only (owner 2026-10-08)
YT_HIT = 3.0                     # a smaller channel's short under the bar still goes if x3 its own median
IG_HIT = 1.0                     # Instagram: at or above the author's own median
VIDEO_SLIDES = 0.5               # a carousel with this share of video slides cannot be redone in our format
LIMIT = {'video:en': 150, 'video:ru': 40, 'carousel:en': 80, 'carousel:ru': 40}   # agents per kind and language
PER_AUTHOR = {'video': 99, 'carousel': 3}
ALIGN_PY = '/srv/video-factory/projects/stage5/align-venv/bin/python'
TRANSCRIBE = '/opt/video-factory/app/factory/transcribe.py'
# a cheap topic signal in the title / caption: posts without it go to the end of the queue (owner 2026-10-07:
# «вдруг там карусель из личных фоток без смысла, а шортс — чистый лайфстайл, путешествия»); the agent decides
TOPIC = re.compile(r'\b(ai|ии|gpt\w*|chatgpt|claude|gemini|llm\w*|agent\w*|агент\w*|prompt\w*|промпт\w*|нейро\w*|'
                   r'нейросет\w*|vibe ?cod\w*|вайб ?код\w*|cursor|n8n|make\.com|zapier|automat\w*|автоматиз\w*|'
                   r'midjourney|sora|veo|kling|runway|openai|anthropic|deepseek|grok|copilot|perplexity|notebooklm|'
                   r'lovable|bolt|replit|ollama|open ?source|github|mcp|codex|nano ?banana|higgsfield|elevenlabs|'
                   r'heygen|capcut|notion|chatbot\w*|бот\w*|plugin\w*|плагин\w*|skill\w*|скил\w*|api|tool\w*|'
                   r'инструмент\w*|сервис\w*|app\w*|приложени\w*|сайт\w*|website\w*|workflow\w*|код\w*|cod\w+)\b', re.I)
MIN_POSTS = 4                    # an author's median needs at least this many posts
FLOOR = {'video': 1500, 'carousel': 30}   # views / likes+comments below this are noise (unless < 1 day old)
WORKERS = 10
LIMIT_WAIT_S = 900
LOCK = threading.Lock()
YT_SEM = threading.Semaphore(2)  # YouTube requests at most two at a time (captions answer 429 to bursts)
ASR_SEM = threading.Semaphore(1) # faster-whisper takes 4 cores
NOW = time.time()


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d %H:%M')


def load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(path)


def log(run, msg):
    line = f'{now()} {msg}'
    print(line, flush=True)
    with LOCK, (run / 'scout.log').open('a', encoding='utf-8') as f:
        f.write(line + '\n')


def cyr_share(texts):
    letters = [c for c in ''.join(t or '' for t in texts) if c.isalpha()]
    return sum(1 for c in letters if 'а' <= c.lower() <= 'я' or c.lower() == 'ё') / len(letters) if letters else 0.0


def maturity(age_days):
    """Share of its eventual numbers a post has at this age: shorts and posts gather most in 2-3 days."""
    return 0.5 if age_days < 1 else 0.7 if age_days < 2 else 0.85 if age_days < 3 else 1.0


# ---------- collect ----------

IG_STREAMS = 2                   # owner 2026-10-07: two, not more (the trial account gets throttled)


def collect_ig(run):
    """scout_ig.py in the Factory venv (Playwright): followings, then profiles in IG_STREAMS tabs at once.
    A failure leaves YouTube to go on alone."""
    ig = run / 'ig'
    ig.mkdir(parents=True, exist_ok=True)
    (ig / 'error.txt').unlink(missing_ok=True)
    jobs = [('following', [])] if not (ig / 'following.json').is_file() else []
    jobs.append(('profiles', [['--shard', f'{k}/{IG_STREAMS}'] for k in range(IG_STREAMS)]))
    for step, shards in jobs:
        procs = []
        for k, extra in enumerate(shards or [[]]):
            logf = ig / (f'{step}-{k}.log' if shards else f'{step}.log')
            f = logf.open('a', encoding='utf-8')
            procs.append((logf, f, subprocess.Popen([VENV_PY, str(HERE / 'scout_ig.py'), str(run), step, *extra],
                                                    stdout=f, stderr=f, stdin=subprocess.DEVNULL)))
            if shards:
                time.sleep(4)  # the streams start apart
        errors = []
        for logf, f, p in procs:
            try:
                code = p.wait(timeout=7200)
            except subprocess.TimeoutExpired:
                p.kill()
                code = 124
            f.close()
            if code:
                tail = [l for l in logf.read_text(encoding='utf-8', errors='replace').splitlines() if l.strip()]
                errors.append((tail[-1] if tail else f'код {code}')[:300])
        if errors:
            (ig / 'error.txt').write_text(f'{step}: ' + ' | '.join(errors) + '\n', encoding='utf-8')
            log(run, f"Instagram {step}: {' | '.join(errors)}")
            if step == 'following':
                return
    log(run, f"Instagram: {len(list((ig / 'profiles').glob('*.json')))} профилей")


def subscriptions():
    tmp = Path(tempfile.mkdtemp(prefix='scout-subs-'))
    try:
        os.chmod(tmp, 0o700)
        shutil.copy(yt_tools.SESSION, tmp / 'c.txt')
        os.chmod(tmp / 'c.txt', 0o600)
        p = subprocess.run([yt_tools.YTDLP, '--ignore-config', '--js-runtimes', 'node:' + (shutil.which('node') or 'node'),
                            '--cookies', str(tmp / 'c.txt'), '--flat-playlist', '--print', '%(id)s %(title)s',
                            'https://www.youtube.com/feed/channels'], capture_output=True, text=True, timeout=600,
                           stdin=subprocess.DEVNULL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    subs = [l.split(' ', 1) for l in p.stdout.splitlines() if re.match(r'^UC[\w-]{22} ', l)]
    if not subs:
        raise SystemExit('Не прочитал подписки YouTube: ' + p.stderr.strip()[-300:])
    return subs


class Rss:
    """RSS of a channel's Shorts playlist (UUSH…): 15 newest with date, views, likes — with the session cookies
    like yt_discover (anonymous RSS from the server is often refused)."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='scout-rss-')
        os.chmod(self.tmp, 0o700)
        path = os.path.join(self.tmp, 'c.txt')
        shutil.copy(yt_tools.SESSION, path)
        jar = http.cookiejar.MozillaCookieJar(path)
        jar.load(ignore_discard=True, ignore_expires=True)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def shorts(self, cid):
        req = urllib.request.Request(f'https://www.youtube.com/feeds/videos.xml?playlist_id=UUSH{cid[2:]}',
                                     headers={'User-Agent': yt_tools.UA, 'Accept-Language': 'en-US,en;q=0.9'})
        with self.opener.open(req, timeout=30) as r:
            body = r.read().decode('utf-8', 'replace')
        items = []
        for e in body.split('<entry>')[1:]:
            def g(rx):
                m = re.search(rx, e, re.S)
                return m.group(1) if m else None
            items.append({'id': g(r'<yt:videoId>(.*?)</yt:videoId>'),
                          'title': htmlmod.unescape(g(r'<title>(.*?)</title>') or ''),
                          'published': g(r'<published>(.*?)</published>'),
                          'views': int(g(r'views="(\d+)"') or 0), 'likes': int(g(r'starRating count="(\d+)"') or 0)})
        return items

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def collect_yt(run):
    subs = subscriptions()
    rss = Rss()
    channels, shorts = [], []
    try:
        for cid, name in subs:
            row = {'id': cid, 'name': name}
            try:
                items = rss.shorts(cid)
            except Exception as e:  # noqa: BLE001
                row['error'] = str(e)[:120]
                items = []
            for x in items:
                x['ts'] = datetime.fromisoformat(x['published']).timestamp() if x.get('published') else None
            row['n'] = len(items)
            row['lang'] = 'ru' if cyr_share([name] + [x['title'] for x in items]) > 0.25 else 'en'
            if items:
                row['median_views'] = int(statistics.median(x['views'] for x in items))
                row['median_likes'] = int(statistics.median(x['likes'] for x in items))
            channels.append(row)
            shorts += [{**x, 'channel_id': cid} for x in items]
            time.sleep(1)
    finally:
        rss.close()
    dump(run / 'yt' / 'shorts.json', {'collected': now(), 'channels': channels, 'shorts': shorts})
    bad = [c['name'] for c in channels if c.get('error')]
    log(run, f'YouTube: {len(channels)} подписок, {len(shorts)} шортсов' +
        (f'; RSS не отдал: {", ".join(bad)}' if bad else ''))


# ---------- select ----------

def done(run):
    """What we already made (own-broll, the main factory, carousels) and what earlier runs offered."""
    vids, codes, offered, titles = set(), set(), set(), []
    for j in sorted((PROJECTS / 'own-broll-mode' / 'jobs').glob('*/job.json')):
        vid = (load(j, {}) or {}).get('video_id')
        if j.parent.name.startswith('selftest') or not vid or vid in vids:
            continue
        vids.add(vid)
        if vid.startswith('ig_'):   # a reel made into a video (donor feed bot, 18.10): Instagram goes by its code
            codes.add(vid[3:])
        meta = (load(j.parent / 'source' / 'metadata.json', {}) or {}).get('source_metadata') or {}
        titles.append(f"ролик: {meta.get('title') or vid}" + (f" ({meta['uploader']})" if meta.get('uploader') else ''))
    for d in PROJECTS.glob('broll-*'):
        m = re.fullmatch(r'broll-([\w-]{11})', d.name)
        if m:
            vids.add(m.group(1))
    for f in (PROJECTS / 'factory-jobs').glob('*/*.json'):
        try:
            if f.stat().st_size < 3_000_000:
                vids |= set(re.findall(r'(?:watch\?v=|shorts/|youtu\.be/)([\w-]{11})', f.read_text(errors='ignore')))
        except OSError:
            pass
    for d in sorted((PROJECTS / 'carousel-mode' / 'jobs').glob('*')):
        m = re.fullmatch(r'([\w-]+?)-\d{8}-\d{4}', d.name)
        if not m or d.name.startswith('selftest') or m.group(1) in codes:
            continue
        codes.add(m.group(1))
        meta = load(PROJECTS / 'carousel-donors' / m.group(1) / 'meta.json', {}) or {}
        titles.append('карусель: ' + (re.sub(r'\s+', ' ', meta.get('caption') or '')[:140] or m.group(1)))
    for p in ROOT.glob('runs/*/pick.json'):
        if p.parent != run:
            pick = load(p, {}) or {}
            offered |= {x['id'] for x in pick.get('videos', []) + pick.get('carousels', [])}
    return vids, codes, offered, titles


def select(run, days):
    vids, codes, offered, _ = done(run)
    skipped = {'уже сделано': 0, 'было в прошлой подборке': 0, 'ниже планки': 0, 'видео-слайды': 0}
    fresh = {'video': 0, 'carousel': 0}
    cands = []

    def keep(kind, cid, age):
        if age > days:
            return False
        fresh[kind] += 1
        if cid in (vids if kind == 'video' else codes):
            skipped['уже сделано'] += 1
            return False
        if cid in offered:
            skipped['было в прошлой подборке'] += 1
            return False
        return True

    yt = load(run / 'yt' / 'shorts.json', {}) or {}
    chans = {c['id']: c for c in yt.get('channels', [])}
    for s in yt.get('shorts', []):
        ch = chans.get(s['channel_id']) or {}
        if not s.get('ts') or ch.get('n', 0) < MIN_POSTS or not ch.get('median_views'):
            continue
        age = (NOW - s['ts']) / 86400
        if not keep('video', s['id'], age):
            continue
        m = maturity(age)
        ratio = s['views'] / max(1, ch['median_views'])
        bar = s['views'] / m >= YT_BAR['views'] and s['likes'] / m >= YT_BAR['likes']
        if not bar and not (ratio / m >= YT_HIT and s['views'] >= FLOOR['video']):
            skipped['ниже планки'] += 1
            continue
        cands.append({'kind': 'video', 'id': s['id'], 'url': f"https://www.youtube.com/shorts/{s['id']}",
                      'author': ch['name'], 'author_id': ch['id'], 'lang': ch['lang'], 'title': s['title'],
                      'published': iso(s['ts']), 'age_days': age, 'views': s['views'], 'likes': s['likes'],
                      'median_views': ch['median_views'], 'median_likes': ch['median_likes'],
                      'ratio': ratio, 'score': ratio / maturity(age)})
    for f in sorted((run / 'ig' / 'profiles').glob('*.json')):
        acc = load(f, {}) or {}
        posts = acc.get('posts') or []
        base = [p for p in posts if not p['pinned'] and p.get('likes') is not None]
        if len(base) < MIN_POSTS:
            continue
        med_l = statistics.median(p['likes'] for p in base)
        med_c = statistics.median(p['comments'] or 0 for p in base)
        lang = 'ru' if cyr_share([p['caption'] for p in posts]) > 0.25 else 'en'
        for p in base:
            if p['kind'] != 'carousel' or not p.get('taken_at'):
                continue
            age = (NOW - p['taken_at']) / 86400
            if not keep('carousel', p['code'], age):
                continue
            slides = p.get('slide_urls') or []
            if slides and sum(1 for x in slides if x.get('video')) >= VIDEO_SLIDES * len(slides):
                skipped['видео-слайды'] += 1
                continue
            eng = p['likes'] + (p['comments'] or 0)
            ratio = eng / max(1, med_l + med_c)
            if (eng < FLOOR['carousel'] and age >= 1) or ratio / maturity(age) < IG_HIT:
                skipped['ниже планки'] += 1
                continue
            first = next((l for l in (p['caption'] or '').splitlines() if l.strip()), '')
            cands.append({'kind': 'carousel', 'id': p['code'], 'url': f"https://www.instagram.com/p/{p['code']}/",
                          'author': acc['username'], 'author_id': acc['username'], 'lang': lang, 'title': first[:120],
                          'caption': p['caption'], 'published': iso(p['taken_at']), 'age_days': age,
                          'likes': p['likes'], 'comments': p['comments'] or 0, 'slides': p['slides'],
                          'median_likes': int(med_l), 'median_comments': int(med_c), 'paid': p['paid'],
                          'ratio': ratio, 'score': ratio / maturity(age), 'cover_url': p['cover_url'],
                          'slide_urls': p['slide_urls']})
    for c in cands:
        c['topic_hint'] = bool(TOPIC.search(f"{c['title']} {c.get('caption') or ''}"))
    pool = {}
    for kind in ('video', 'carousel'):
        for lang in ('en', 'ru'):
            per, out = {}, []
            for c in sorted((c for c in cands if c['kind'] == kind and c['lang'] == lang),
                            key=lambda c: (not c['topic_hint'], -c['score'])):
                if per.get(c['author_id'], 0) >= PER_AUTHOR[kind]:
                    continue
                per[c['author_id']] = per.get(c['author_id'], 0) + 1
                out.append(c)
                if len(out) >= LIMIT[f'{kind}:{lang}']:
                    break
            pool[f'{kind}:{lang}'] = out
    dump(run / 'candidates.json', {'days': days, 'fresh': fresh, 'skipped': skipped, 'eligible': len(cands),
                                   'pool': pool})
    queue = ', '.join(f"{k} {len(v)} (без признаков темы {sum(1 for c in v if not c['topic_hint'])})"
                      for k, v in pool.items())
    log(run, f"отбор: свежих роликов {fresh['video']}, каруселей {fresh['carousel']}; пропущено {skipped}; "
             f"в очереди {queue}")


# ---------- material ----------

def fetch(url, dest, headers=None):
    req = urllib.request.Request(url, headers={'User-Agent': yt_tools.UA, **(headers or {})})
    data = urllib.request.urlopen(req, timeout=60).read()
    dest.write_bytes(data)
    return len(data)


def thumb(vid, dest):
    for name in ('oardefault', 'oar2', 'hqdefault'):
        try:
            if fetch(f'https://i.ytimg.com/vi/{vid}/{name}.jpg', dest) > 3000:
                return True
        except OSError:
            continue
    dest.unlink(missing_ok=True)
    return False


def video_file(vid):
    """480p copy in the cache shared with yt_tools (research)."""
    yt_tools.CACHE.mkdir(mode=0o700, exist_ok=True)
    video = yt_tools.CACHE / f'{vid}.mp4'
    if not video.is_file():
        tools = yt_tools.Tools()
        tmp = tools._session()
        try:
            tools._ytdlp(tmp, '-f', 'bv*[height<=854]+ba/b[height<=854]/b', '--merge-output-format', 'mp4',
                         '--max-filesize', '300M', '-o', str(video), f'https://www.youtube.com/watch?v={vid}',
                         timeout=600)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return video if video.is_file() else None


def sheet(video, times, dest, cols):
    work = Path(tempfile.mkdtemp(prefix='scout-frames-'))
    try:
        n = 0
        for t in times:
            f = work / f'{n:02d}.jpg'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{t:.2f}', '-i', str(video), '-frames:v', '1',
                            '-vf', 'scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2,'
                            f"drawtext=fontfile={yt_tools.FONT}:text='{t:.1f}s':x=6:y=6:fontsize=22:fontcolor=yellow:"
                            'box=1:boxcolor=black@0.7', '-y', str(f)], timeout=60, capture_output=True)
            if f.is_file():
                n += 1
        if not n:
            return False
        cols = min(cols, n)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-framerate', '1', '-i', str(work / '%02d.jpg'),
                        '-vf', f'tile={cols}x{(n + cols - 1) // cols}:padding=6:margin=6:color=0x202020',
                        '-frames:v', '1', '-q:v', '3', '-y', str(dest)], timeout=60, capture_output=True)
        return dest.is_file()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def captions(vid):
    """Description, duration and YouTube's own captions (the video's language first) -> (meta, [[sec, text]], file).
    meta is empty when YouTube refused (429 / «not a bot» under bursts)."""
    tools = yt_tools.Tools()
    tmp = tools._session()
    try:
        p = tools._ytdlp(tmp, '--skip-download', '--write-auto-subs', '--write-subs', '--sub-langs', '.*-orig,en,ru',
                         '--sub-format', 'json3', '-J', '-o', str(tmp / 'v'), '--no-simulate',
                         f'https://www.youtube.com/watch?v={vid}')
        try:
            info = json.loads(p.stdout or 'null') or {}
        except ValueError:
            info = {}
        files = yt_tools.pick_captions(list(tmp.glob('v*.json3')), info.get('language'))
        lines = []
        if files:
            for e in json.loads(files[0].read_text(encoding='utf-8')).get('events') or []:
                t = ''.join(s.get('utf8', '') for s in e.get('segs') or []).strip()
                if t:
                    lines.append([round(e.get('tStartMs', 0) / 1000, 1), t])
        meta = {k: info.get(k) for k in ('title', 'description', 'duration', 'comment_count', 'language')} if info else {}
        if not info:
            meta['error'] = p.stderr.strip()[-200:]
        return meta, lines, files[0].name if files else None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def whisper(video, dest):
    """faster-whisper small (the Factory's transcribe.py) on the downloaded short -> [[sec, text]]."""
    with ASR_SEM:
        if not dest.is_file():
            subprocess.run([ALIGN_PY, TRANSCRIBE, str(video), str(dest)], capture_output=True, timeout=1800,
                           stdin=subprocess.DEVNULL)
    t = load(dest) or {}
    return [[round(s['start'], 1), s['text'].strip()] for s in t.get('segments') or [] if s['text'].strip()]


def duration_of(video):
    p = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(video)],
                       capture_output=True, text=True, timeout=60)
    try:
        return round(float(p.stdout.strip()), 1)
    except ValueError:
        return None


def material_video(run, c):
    d = run / 'material' / c['id']
    d.mkdir(parents=True, exist_ok=True)
    info = load(d / 'video.json')
    if info is None or not info.get('speech_lines'):
        with YT_SEM:
            meta, lines, src = captions(c['id'])
            if not meta:  # YouTube refused: once more after a pause
                time.sleep(20)
                meta, lines, src = captions(c['id'])
            video = video_file(c['id'])
            if not (d / 'cover.jpg').is_file():
                thumb(c['id'], d / 'cover.jpg')
        if not lines and video:
            lines, src = whisper(video, d / 'whisper.json'), 'распознавание речи faster-whisper'
        elif lines:
            src = f'субтитры YouTube {src}'
        info = {**meta, 'duration': meta.get('duration') or (duration_of(video) if video else None),
                'speech_lines': lines, 'speech_source': src}
        dump(d / 'video.json', info)
    if not (d / 'hook.jpg').is_file():
        video = yt_tools.CACHE / f"{c['id']}.mp4"
        if video.is_file():
            dur = float(info.get('duration') or 30)
            sheet(video, [t for t in (0.2, 0.9, 1.6, 2.4, 3.2, 4.2) if t < dur], d / 'hook.jpg', 3)
            if dur > 8:
                sheet(video, [4.5 + (dur - 5) * (i + 0.5) / 8 for i in range(8)], d / 'body.jpg', 4)
    images = [p for p in (d / 'cover.jpg', d / 'hook.jpg', d / 'body.jpg') if p.is_file()]
    return {'video': info}, images


def material_carousel(run, c):
    d = run / 'material' / c['id']
    d.mkdir(parents=True, exist_ok=True)
    images = []
    for i, s in enumerate(c.get('slide_urls') or [{'url': c.get('cover_url')}], 1):
        f = d / f'slide-{i:02d}.jpg'
        if not f.is_file() and s.get('url'):
            try:
                fetch(s['url'], f, {'User-Agent': 'Mozilla/5.0'})
            except OSError as e:
                log(run, f"{c['id']}: слайд {i} не скачался: {e}")
        if f.is_file():
            images.append(f)
    if images and not (d / 'cover.jpg').is_file():
        shutil.copy(images[0], d / 'cover.jpg')
    return {}, images[:14]


# ---------- agents ----------

def codex(workdir, prompt, images, cfg, out, schema):
    workdir.mkdir(parents=True, exist_ok=True)
    # owner 2026-12-03 («лента доноров тоже на неон»): engine.json → agy_roles; any failure there — Codex below
    if cfg.get('agy_role'):
        try:
            import agy_ask  # noqa: PLC0415 — own-broll tools are on the path (codex_run above)
            if agy_ask.level(cfg['agy_role']):
                data = agy_ask.ask(prompt, cfg['agy_role'], schema=schema, images=images, cwd=workdir)
                out.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
                s = codex_run.summarize([])
                s.update(messages=[json.dumps(data, ensure_ascii=False)], failed=False)
                return 0, s
        except Exception as error:  # noqa: BLE001
            (workdir / 'agy-fallback.txt').write_text(str(error)[:1000], encoding='utf-8')
            if codex_run.gpt_off():   # owner 2026-12-03 «Всё, без запасного GPT»: this attempt failed, no Codex
                s = codex_run.summarize([])
                s.update(failed=True, errors=[f'Antigravity: {str(error)[:300]}'])
                return 1, s
    events = workdir / 'run.jsonl'
    (workdir / 'schema.json').write_text(json.dumps(schema), encoding='utf-8')
    (workdir / 'prompt.md').write_text(prompt, encoding='utf-8')
    cmd = [str(codex_run.codex_bin()), 'exec', *codex_run.base_args(cfg['model'], cfg['effort']), '-C', str(workdir),
           '-o', str(out), '--output-schema', str(workdir / 'schema.json')]
    for image in images:
        cmd += ['--image', str(image)]
    cmd += ['--', '-']
    start = events.stat().st_size if events.is_file() else 0
    with events.open('ab') as so, (workdir / 'stderr.log').open('ab') as se:
        try:
            code = subprocess.run(cmd, input=prompt.encode('utf-8'), stdout=so, stderr=se, cwd=str(workdir),
                                  env=codex_run.env(), timeout=3600, start_new_session=True).returncode
        except subprocess.TimeoutExpired:
            code = 124
    return code, codex_run.summarize(codex_run.read_events(events, start))


def agent(run, name, workdir, prompt, images, cfg, schema):
    """One Codex answer as JSON: waits out the ChatGPT limit, 2 attempts on other failures; None if it failed."""
    out = workdir / 'answer.json'
    tokens, attempts = {}, 0
    while True:
        out.unlink(missing_ok=True)
        code, s = codex(workdir, prompt, images, cfg, out, schema)
        for k, v in (s.get('tokens') or {}).items():
            tokens[k] = tokens.get(k, 0) + v
        dump(workdir / 'tokens.json', tokens)
        if codex_run.limit_stop(s):
            log(run, f'{name}: лимит ChatGPT, жду {LIMIT_WAIT_S // 60} мин')
            time.sleep(LIMIT_WAIT_S)
            continue
        data = load(out) if code == 0 and not s.get('failed') else None
        if isinstance(data, dict):
            return data
        attempts += 1
        log(run, f"{name}: попытка {attempts} неудачна: {(s['errors'][-1] if s.get('errors') else f'код {code}')[:300]}")
        if attempts >= 2:
            return None


def tried(run, c):
    w = run / 'agents' / c['id']
    return (w / 'card.json').is_file() or (w / 'failed.txt').is_file()


def left(run, kind, lang):
    cand = load(run / 'candidates.json', {}) or {}
    return [c for c in cand.get('pool', {}).get(f'{kind}:{lang}', []) if not tried(run, c)]


def screen(run, lang, kinds=('video', 'carousel')):
    """Every candidate of the queue not tried yet (the queue is already capped by LIMIT); tried once."""
    titles = done(run)[3]
    todo = [c for k in kinds for c in left(run, k, lang)]
    log(run, f'отсмотр ({lang}, {"/".join(kinds)}): {len(todo)} кандидатов, {WORKERS} параллельно')

    def one(c):
        w = run / 'agents' / c['id']
        card = None
        try:
            material, images = (material_video if c['kind'] == 'video' else material_carousel)(run, c)
            card = agent(run, c['id'], w, P.card_prompt(c, material, titles, images), images, CARD, P.CARD_SCHEMA)
        except Exception:  # noqa: BLE001
            log(run, f"{c['id']}: ошибка\n{traceback.format_exc()[-800:]}")
        if card:
            dump(w / 'card.json', card)
            log(run, f"{c['id']} ({c['kind']}, {c['author']}): {card['verdict']} {card['score']} — {card['topic']}")
        else:
            w.mkdir(parents=True, exist_ok=True)
            (w / 'failed.txt').write_text(now() + '\n', encoding='utf-8')

    with cf.ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))


def all_cards(run):
    cand = load(run / 'candidates.json', {}) or {}
    out = []
    for items in cand.get('pool', {}).values():
        for c in items:
            card = load(run / 'agents' / c['id'] / 'card.json')
            if card:
                out.append((c, card))
    return out


def good(run, kind, lang):
    return sum(1 for c, card in all_cards(run) if c['kind'] == kind and c['lang'] == lang and card['verdict'] == 'take')


def rank(run, top):
    cards = all_cards(run)
    pick = None
    if cards:
        pick = agent(run, 'ранжир', run / 'agents' / '_rank', P.rank_prompt(cards, top, done(run)[3]), [], RANK,
                     P.RANK_SCHEMA)
    if not pick:
        if cards:
            log(run, 'ранжир не ответил — беру по оценкам отборщиков')
        pick = {'videos': [], 'carousels': [], 'comment': 'по оценкам отборщиков'}
        for kind, key in (('video', 'videos'), ('carousel', 'carousels')):
            best = sorted((x for x in cards if x[0]['kind'] == kind and x[1]['verdict'] == 'take'),
                          key=lambda x: (-x[1]['score'], x[0]['lang'] != 'en', -x[0]['score']))
            pick[key] = [{'id': c['id'], 'why': card['why']} for c, card in best]
    ids = {c['id'] for c, _ in cards}
    for key in ('videos', 'carousels'):
        pick[key] = [x for x in pick[key] if x['id'] in ids][:top]
    pick['created'] = now()
    dump(run / 'pick.json', pick)
    log(run, f"выбрано: роликов {len(pick['videos'])}, каруселей {len(pick['carousels'])}")


# ---------- report ----------

def covers(run, items, dest):
    work = Path(tempfile.mkdtemp(prefix='scout-covers-'))
    try:
        n = 0
        for i, (c, _, _) in enumerate(items, 1):
            src = run / 'material' / c['id'] / 'cover.jpg'
            f = work / f'{n:02d}.jpg'
            if not src.is_file():
                continue
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(src), '-vf',
                            'scale=400:600:force_original_aspect_ratio=decrease,pad=400:600:(ow-iw)/2:(oh-ih)/2:'
                            f"color=0x202020,drawtext=fontfile={yt_tools.FONT}:text='{i}':x=14:y=12:fontsize=64:"
                            'fontcolor=white:box=1:boxcolor=0xE4572E@0.95:boxborderw=14', '-frames:v', '1', '-y',
                            str(f)], timeout=60, capture_output=True)
            if f.is_file():
                n += 1
        if n:
            cols = min(5, n)
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-framerate', '1', '-i', str(work / '%02d.jpg'),
                            '-vf', f'tile={cols}x{(n + cols - 1) // cols}:padding=8:margin=8:color=0x202020',
                            '-frames:v', '1', '-q:v', '3', '-y', str(dest)], timeout=60, capture_output=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def report(run):
    pick = load(run / 'pick.json', {}) or {}
    cand = load(run / 'candidates.json', {}) or {}
    cards = all_cards(run)
    byid = {c['id']: (c, card) for c, card in cards}
    args = load(run / 'args.json', {}) or {}
    verdicts = {}
    for c, card in cards:
        key = f"{'ролики' if c['kind'] == 'video' else 'карусели'} {c['lang']}"
        verdicts.setdefault(key, {}).setdefault(card['verdict'], 0)
        verdicts[key][card['verdict']] += 1
    lines = [f"# Подбор доноров {run.name}",
             f"Свежесть до {cand.get('days', args.get('days'))} дн. Свежих роликов {cand.get('fresh', {}).get('video')}, "
             f"каруселей {cand.get('fresh', {}).get('carousel')}; пропущено {cand.get('skipped')}. "
             f"Отсмотрено агентами: {json.dumps(verdicts, ensure_ascii=False)}.",
             pick.get('comment') or '']
    if (run / 'ig' / 'error.txt').is_file():
        lines.append('Instagram: ' + (run / 'ig' / 'error.txt').read_text(encoding='utf-8').strip())
    for key, title, kind in (('videos', 'Ролики (YouTube)', 'video'), ('carousels', 'Карусели (Instagram)', 'carousel')):
        items = [(*byid[x['id']], x['why']) for x in pick.get(key, []) if x['id'] in byid]
        lines += ['', f'## {title}']
        if not items:
            lines.append('Ничего путного не нашлось.')
        for i, (c, card, why) in enumerate(items, 1):
            nums = (f"{c['views']:,} просм. · {c['likes']:,} лайков" if kind == 'video' else
                    f"{c['likes']:,} лайков · {c['comments']:,} комм. · {c['slides']} сл.").replace(',', ' ')
            lines += [f"**{i}. {card['topic']}**",
                      f"{c['url']} — {c['author']}{' (рус.)' if c['lang'] == 'ru' else ''}, {c['published'][:10]}, "
                      f"{nums}, ×{c['ratio']:.1f} к медиане автора",
                      f"Крючок: {card['hook']}",
                      f"{'Сценарий' if kind == 'video' else 'Текст'} {card.get('text_score', '?')}/5: "
                      f"{card.get('text_note', '')}",
                      f'Почему: {why}', f"Материал: {card['material']}"]
            if card['risks'].strip().lower().rstrip('.') not in ('нет', '-', ''):
                lines.append(f"Риски: {card['risks']}")
            lines.append('')
        if items:
            covers(run, items, run / f'covers-{key}.jpg')
    (run / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    log(run, f"отчёт: {run / 'report.md'}")


def status(run):
    print(run)
    for line in (run / 'scout.log').read_text(encoding='utf-8').splitlines()[-25:] if (run / 'scout.log').is_file() else []:
        print(' ', line)
    cand = load(run / 'candidates.json')
    if cand:
        total = sum(len(v) for v in cand['pool'].values())
        print(f'карточек {len(all_cards(run))} из {total} в очереди')
    tok = {}
    for f in (run / 'agents').glob('*/tokens.json'):
        for k, v in (load(f, {}) or {}).items():
            tok[k] = tok.get(k, 0) + v
    print('токены:', tok)
    print('готово' if (run / 'report.md').is_file() else 'идёт / не закончено')


def rest(run, days, top):
    dump(run / 'args.json', {'days': days, 'top': top, 'started': now()})
    if not (run / 'yt' / 'shorts.json').is_file():
        collect_yt(run)
    if not (run / 'candidates.json').is_file():
        select(run, days)
    screen(run, 'en')
    # Russian only for a kind where English gave fewer than `top` good ones (owner 2026-10-07)
    need = [k for k in ('video', 'carousel') if good(run, k, 'en') < top and left(run, k, 'ru')]
    if need:
        log(run, f"английских хороших меньше {top} ({', '.join(need)}) — смотрю русские")
        screen(run, 'ru', tuple(need))
    rank(run, top)
    report(run)
    log(run, 'готово')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run')
    ap.add_argument('cmd')
    ap.add_argument('arg', nargs='?')
    ap.add_argument('--days', type=int, default=14)
    ap.add_argument('--top', type=int, default=5)
    a = ap.parse_args()
    run = Path(a.run).resolve()
    if run.parent != ROOT / 'runs':
        raise SystemExit(f'Запуск — только внутри {ROOT / "runs"}')
    args = load(run / 'args.json', {}) or {}
    days, top = args.get('days', a.days), args.get('top', a.top)
    if a.cmd == 'collect-ig':
        collect_ig(run)
    elif a.cmd == 'rest':
        try:
            rest(run, a.days, a.top)
        except BaseException:
            log(run, 'сбой\n' + traceback.format_exc()[-1500:])
            raise
    elif a.cmd == 'collect-yt':
        collect_yt(run)
    elif a.cmd == 'select':
        select(run, days)
    elif a.cmd == 'screen':
        screen(run, a.arg or 'en')
    elif a.cmd == 'rank':
        rank(run, top)
    elif a.cmd == 'report':
        report(run)
    elif a.cmd == 'status':
        status(run)
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
