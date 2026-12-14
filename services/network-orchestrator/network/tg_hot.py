"""«Форсится» — the channel's posts about what is pushed right now (owner 2026-12-01).

The owner rated 76 Russian AI channels: only Нейродвиж, solo.vlad and «Точки над ИИ» got a plus — short, with a video or
a picture, alive, no selling; his second model is «Рофлы с Волк Стрит» («кратко и по делу + мемасы, видео под новость»).
Then: «новость/репозиторий прям должны форситься и быть актуальными», «можно мем или картинку типа скриншота новости
(как пруф) или скрин гитхаба — качественно, красиво, — или если найдёшь видос к теме».

collect()  — t.me/s of the hot channels (fresh posts: lift, links, video), GitHub Trending (stars today), the Hacker News
             front page → DATA/channel/hot_radar.json
pick()     — the model groups the pool into stories, the program scores them (how many channels carry it, the best lift,
             stars today, HN points) and keeps the fresh, pushed ones not told yet
plan_one() — the best story becomes an `extra` post of the rubric «hot»: it waits for «Одобрить» like a link post (or goes
             at once with channel.hot.auto)
make()     — the story's material (its posts, the source page, the repo) → the author by channel_role/hot.md → program
             checks and one fix round → the visual: the source post's video, else a screenshot in a clean browser frame
             (a GitHub repo as is, any other page must hook the model), else text only

Stdlib only (runs as root through `net channel …`); the visual is drawn by channel_cover.py in FACTORY_PY.
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from network import ai, common, registry
from network import tg_channel as ch

X_SEARCH_MJS = Path(__file__).with_name('x_search') / 'bird-search.mjs'
X_AUTH_MARKERS = ('could not authenticate', 'http 401', 'http 403', '"code":32', 'no twitter credentials')

HOT_DEFAULTS = {
    'enabled': True,   # the rhythm below runs only while the channel itself is enabled
    'auto': False,     # True: a made post goes out at once, without «Одобрить»
    # 06.12: owner switched radar to X (Twitter) only — TG channels and GitHub Trending removed from auto radar
    'sources': ['x'],
    'channels': [],
    'x_cookies_file': '/var/lib/video-factory/network-secrets/x-cookies.json',
    'x_per_query': 25,
    'x_pause_sec': 1.5,
    'x_queries': [
        {
            'tag': 'official', 'lang': 'en', 'min_likes': 150,
            'q': '(from:AnthropicAI OR from:OpenAI OR from:GoogleDeepMind OR from:claudeai OR '
                 'from:Alibaba_Qwen OR from:deepseek_ai OR from:cursor_ai OR from:karpathy OR from:bcherny OR '
                 'from:rowancheung OR from:krea_ai OR from:fal OR from:runwayml OR from:Kling_ai OR '
                 'from:midjourney OR from:huggingface OR from:levelsio OR from:simonw OR from:sama OR '
                 'from:demishassabis) min_faves:150 -filter:retweets -filter:replies',
        },
        {
            'tag': 'video', 'lang': 'en', 'min_likes': 300,
            'q': '(Claude OR ChatGPT OR Anthropic OR OpenAI OR "Gemini 4" OR "Google Gemini" OR Antigravity OR '
                 'Sora OR Kling OR Veo OR Seedance OR Runway OR Midjourney OR Flux OR Qwen OR DeepSeek OR '
                 '"AI animation" OR "AI video" OR "vibe coding" OR "humanoid robot") '
                 'filter:native_video min_faves:300 -filter:retweets -filter:replies lang:en',
        },
        {
            'tag': 'viral_media', 'lang': 'en', 'min_likes': 800,
            'q': '(Claude OR "Claude Code" OR Anthropic OR ChatGPT OR OpenAI OR "Gemini 4" OR "Google Gemini" OR '
                 'Cursor OR "vibe coding" OR LLM) filter:media min_faves:800 -filter:retweets -filter:replies lang:en',
        },
        {
            'tag': 'tools', 'lang': 'en', 'min_likes': 300,
            'q': '("Claude Code" OR "Claude skill" OR "vibe coding" OR "vibe coded" OR "built with Claude" OR '
                 '"built with Gemini" OR "AI agent" OR "MCP server" OR '
                 '("github.com" (AI OR Claude OR LLM OR agent OR Gemini OR Qwen))) '
                 'min_faves:300 -filter:retweets -filter:replies lang:en -osint',
        },
        {
            'tag': 'ru', 'lang': 'ru', 'min_likes': 50,
            'q': '(нейросеть OR нейросети OR нейронка OR ChatGPT OR Claude OR "Gemini 4" OR Qwen OR DeepSeek OR '
                 'вайбкодинг OR вайбкод) min_faves:50 -filter:retweets -filter:replies lang:ru',
        },
    ],
    'fresh_hours': 36,         # a story whose newest mention is older is not news any more
    'every_hours': 1,          # the rhythm: a new post at most this often…
    'window': ['09:00', '22:00'],  # …in these Moscow hours…
    'per_day': 10,             # …and at most this many a day
    'radar_minutes': 60,       # the radar is collected again when older
    'slots': ['12:00', '16:00', '20:00'],  # 01.12 «пул на 12 16 20»: one post of the 👍 pool at each (МСК)
    'pool_news_hours': 48,  # a news post waiting in the pool longer is old — dropped (finds wait)
    'repo_per_day': 0,       # 06.12: GitHub Trending removed from radar; X repos still work organically
    'brain': 'claude',       # 01.12: stories, video search and picture checks by Claude; 'gpt' — ai.ask as before
    'writer': 'claude',      # 01.12: one Claude text with its crabs; 'panel' — the old GPT+Claude variants and GPT editor
    'animated_emoji': True,  # 01.12 «краб с мемами»: Claude crabs + one meme face at the closer (emoji_palette.json)
    'video_max_mb': 45,
    'video_max_seconds': 240,
}
LENGTH = (90, 750)
YT_LENGTH = (700, 1750)
ROLE_FILE = ch.ROLE / 'hot.md'
YT_ROLE_FILE = ch.ROLE / 'youtube.md'
PALETTE_FILE = ch.ROLE / 'emoji_palette.json'
GITHUB_REPO = re.compile(r'^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)/?(?:[#?].*)?$', re.I)
NO_SHOT_HOSTS = re.compile(r'(^|\.)(x\.com|twitter\.com|t\.me|telegram\.me|reddit\.com|youtube\.com|youtu\.be|'
                           r'instagram\.com|tiktok\.com|facebook\.com|vk\.com|linkedin\.com|threads\.net)$', re.I)


def hset():
    cfg = json.loads(json.dumps(HOT_DEFAULTS))
    cfg.update(ch.settings().get('hot') or {})
    return cfg


def radar_path():
    return ch.root() / 'hot_radar.json'


# ---------- collect ----------

class _Feed(HTMLParser):
    """t.me/s/<name>: each message's text, views, date, links, first photo and video (the embeddable ones)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.cur, self.depth, self.text_depth, self.cap = [], None, 0, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get('class') or ''
        if tag == 'div':
            self.depth += 1
            if 'tgme_widget_message ' in cls + ' ' and a.get('data-post'):
                self.cur = {'post': a['data-post'], 'text': '', 'views': '', 'date': None, 'links': [], 'video': None,
                            'photo': None, 'duration': '', 'forwarded': False}
                self.items.append(self.cur)
            elif self.cur is not None and 'tgme_widget_message_text' in cls and self.text_depth is None:
                self.text_depth = self.depth
            elif self.cur is not None and 'tgme_widget_message_forwarded_from' in cls:
                self.cur['forwarded'] = True
            return
        if self.cur is None:
            return
        if 'tgme_widget_message_video_thumb' in cls and not self.cur.get('thumb'):
            m = re.search(r"background-image:url\('([^']+)'\)", a.get('style') or '')
            if m:
                self.cur['thumb'] = m.group(1)  # a video too big for the web page still shows its frame
        if tag == 'a':
            href = a.get('href') or ''
            if 'tgme_widget_message_photo_wrap' in cls and not self.cur['photo']:
                m = re.search(r"background-image:url\('([^']+)'\)", a.get('style') or '')
                if m:
                    self.cur['photo'] = m.group(1)
            if href.startswith('http') and (self.text_depth or 'tgme_widget_message_link_preview' in cls):
                self.cur['links'].append(href)
        elif tag == 'video' and a.get('src') and not self.cur['video']:
            self.cur['video'] = a['src']
        elif tag == 'span' and 'tgme_widget_message_views' in cls:
            self.cap = 'views'
        elif tag == 'time' and a.get('datetime') and not self.cur['date']:
            self.cur['date'] = a['datetime']
        elif tag == 'time' and 'message_video_duration' in cls:
            self.cap = 'duration'
        elif tag == 'br' and self.text_depth:
            self.cur['text'] += '\n'

    def handle_endtag(self, tag):
        if tag == 'div':
            if self.text_depth == self.depth:
                self.text_depth = None
            self.depth -= 1
        elif tag in ('span', 'time'):
            self.cap = None

    def handle_data(self, data):
        if self.cur is None:
            return
        if self.cap == 'views':
            self.cur['views'] += data.strip()
        elif self.cap == 'duration':
            self.cur['duration'] += data.strip()
        elif self.text_depth:
            self.cur['text'] += data


def _seconds(text):
    parts = [int(x) for x in re.findall(r'\d+', text or '')]
    total = 0
    for x in parts:
        total = total * 60 + x
    return total


def _hours(iso, now):
    try:
        return (now - common.parse(iso)).total_seconds() / 3600
    except (TypeError, ValueError):
        return 9999.0


def _tg(name, now, fresh_hours):
    page = _Feed()
    page.feed(ch._fetch(f'https://t.me/s/{urllib.parse.quote(name)}'))
    rows = [x for x in page.items if x.get('date') and ch._views(x['views'])]
    base = [ch._views(x['views']) for x in rows if 6 <= _hours(x['date'], now) <= 24 * 7]
    median = statistics.median(base) if len(base) >= 3 else (statistics.median(ch._views(x['views']) for x in rows) if rows else 0)
    out = []
    for x in rows:
        age = _hours(x['date'], now)
        if age > fresh_hours:
            continue
        views = ch._views(x['views'])
        text = re.sub(r'\n{3,}', '\n\n', x['text']).strip()
        if len(text) < 25 and not x['video']:
            continue
        lift = views / median if median else 0
        # a fresh post is still gathering its views: count it against the share of a day it has had
        lift_adj = lift / max(0.4, min(1.0, age / 18))
        links = []
        for link in x['links']:
            link = link.rstrip('.,;:)')
            if not re.match(r'https?://(t\.me|telegram\.me)/', link) and link not in links:
                links.append(link)
        out.append({'channel': name, 'url': f"https://t.me/{x['post']}", 'date': x['date'], 'age_h': round(age, 1),
                    'views': views, 'lift': round(lift, 2), 'lift_adj': round(lift_adj, 2), 'text': text[:1500],
                    'links': links[:6], 'video': x['video'], 'duration': _seconds(x['duration']),
                    'photo': x['photo'], 'thumb': x.get('thumb'), 'forwarded': x['forwarded']})
    return out


def _github():
    page = ch._fetch('https://github.com/trending?since=daily', timeout=30)
    out = []
    for art in page.split('<article class="Box-row')[1:]:
        name = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([^"/]+/[^"/]+)"', art)
        if not name:
            continue
        desc = re.search(r'<p class="[^"]*">\s*(.*?)\s*</p>', art, re.S)
        today = re.search(r'([\d,]+) stars? today', art)
        total = re.search(r'href="/[^"]+/stargazers"[^>]*>.*?</svg>\s*([\d,]+)', art, re.S)
        lang = re.search(r'itemprop="programmingLanguage">([^<]+)<', art)

        def clean(s):
            return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()
        out.append({'repo': name.group(1), 'url': f'https://github.com/{name.group(1)}', 'desc': clean(desc.group(1) if desc else '')[:300],
                    'stars_today': int(today.group(1).replace(',', '')) if today else 0,
                    'stars': int(total.group(1).replace(',', '')) if total else 0, 'lang': (lang.group(1) if lang else '')})
    return out


def _hn():
    data = json.loads(ch._fetch('https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=40', timeout=30))
    out = []
    for x in data.get('hits') or []:
        out.append({'title': x.get('title') or '', 'url': x.get('url') or f"https://news.ycombinator.com/item?id={x.get('objectID')}",
                    'points': int(x.get('points') or 0), 'comments': int(x.get('num_comments') or 0),
                    'date': x.get('created_at') or ''})
    return out


_X_SKIP_URL = re.compile(r'^https?://(?:www\.|mobile\.)?(?:x\.com|twitter\.com|t\.co|t\.me|telegram\.me)/', re.I)


def _x_date(raw):
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(str(raw))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (TypeError, ValueError, OverflowError):
        return None


def _clean_x_text(text):
    t = re.sub(r'https?://t\.co/\S+', '', str(text or ''))
    t = re.sub(r'[ \t]+\n', '\n', t)
    return re.sub(r'\n{3,}', '\n\n', t).strip()


def _extract_x_links(urls):
    out = []
    for u in urls or []:
        u = _norm_repo(str(u or '').strip().rstrip('.,;:)'))
        if u and re.match(r'^https?://', u, re.I) and not _X_SKIP_URL.match(u):
            if not any(_key(u) == _key(x) for x in out):
                out.append(u)
    return out[:6]


def _extract_x_media(media_list):
    video, duration, photos, thumb = None, 0.0, [], None
    for m in media_list or []:
        mtype = (m.get('type') or '').lower()
        if mtype in ('video', 'animated_gif'):
            if not video and m.get('videoUrl'):
                video = m['videoUrl']
                duration = round(float(m.get('durationMs') or 0) / 1000.0, 1)
            if not thumb and m.get('url'):
                thumb = m['url']
        elif mtype == 'photo' and m.get('url'):
            if m['url'] not in photos:
                photos.append(m['url'])
    return video, duration, photos[:3], (photos[0] if photos else thumb)


def _parse_x_tweet(raw, tag, lang, now, fresh_hours):
    tid = str(raw.get('id') or '').strip()
    author_obj = raw.get('author') or {}
    author = str(author_obj.get('username') or '').strip()
    if not tid or not author:
        return None
    iso_date = _x_date(raw.get('createdAt'))
    age = _hours(iso_date, now) if iso_date else 0.0
    if age > fresh_hours or age < -2.0:
        return None
    text = _clean_x_text(raw.get('text') or '')
    quote = raw.get('quotedTweet') if isinstance(raw.get('quotedTweet'), dict) else None
    q_author = str(((quote or {}).get('author') or {}).get('username') or '').strip()
    q_text = _clean_x_text((quote or {}).get('text') or '') if quote else ''
    video, duration, photos, photo = _extract_x_media(raw.get('media'))
    if quote and not video and not photos:
        qv, qd, qph, qp = _extract_x_media(quote.get('media'))
        video, duration, photos, photo = qv, qd, qph, qp
    links = _extract_x_links(list(raw.get('urls') or []) + list((quote or {}).get('urls') or []))
    if not text and not q_text and not video and not photos:
        return None
    return {
        'id': tid,
        'author': author,
        'author_name': str(author_obj.get('name') or author).strip(),
        'url': f'https://x.com/{author}/status/{tid}',
        'date': iso_date or common.iso(now),
        'age_h': round(max(age, 0.0), 1),
        'likes': int(raw.get('likeCount') or 0),
        'retweets': int(raw.get('retweetCount') or 0),
        'replies': int(raw.get('replyCount') or 0),
        'bookmarks': int(raw.get('bookmarkCount') or 0),
        'views': int(raw.get('views') or 0),
        'bucket': tag,
        'lang': lang,
        'text': text[:1800],
        'quote_author': q_author,
        'quote_text': q_text[:600],
        'links': links,
        'video': video,
        'duration': duration,
        'photos': photos,
        'photo': photo,
    }


def _x_collect(cfg, now):
    cpath = Path(str(cfg.get('x_cookies_file') or '/var/lib/video-factory/network-secrets/x-cookies.json'))
    if not cpath.is_file():
        raise RuntimeError('Нет файла сессии X — нужно подключить куки входа в X')
    creds = json.loads(cpath.read_text(encoding='utf-8'))
    auth_token = str(creds.get('auth_token') or '').strip()
    ct0 = str(creds.get('ct0') or '').strip()
    if not auth_token or not ct0:
        raise RuntimeError('Файл сессии X пустой — нужно обновить куки входа в X')
    if not X_SEARCH_MJS.is_file():
        raise RuntimeError('Клиент поиска X не найден в цехе')
    env = {
        'PATH': os.environ.get('PATH', '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'),
        'HOME': os.environ.get('HOME', '/root'),
        'LANG': os.environ.get('LANG', 'C.UTF-8'),
        'AUTH_TOKEN': auth_token,
        'CT0': ct0,
        'LAST30DAYS_DISABLE_BROWSER_COOKIES': '1',
    }
    fresh_hours = float(cfg.get('fresh_hours') or 36)
    since = (now - dt.timedelta(hours=fresh_hours + 12)).strftime('%Y-%m-%d')
    per_query = int(cfg.get('x_per_query') or 25)
    pause = float(cfg.get('x_pause_sec') or 1.5)
    queries = list(cfg.get('x_queries') or [])
    items, errors, seen, auth_errs = [], [], set(), 0
    for idx, qspec in enumerate(queries):
        tag = str(qspec.get('tag') or f'q{idx}')
        lang = str(qspec.get('lang') or 'en')
        q = str(qspec.get('q') or '').strip()
        if not q:
            continue
        if 'since:' not in q:
            q = f'{q} since:{since}'
        if idx > 0 and pause > 0:
            time.sleep(pause)
        try:
            r = subprocess.run(['node', str(X_SEARCH_MJS), q, '--count', str(per_query), '--json'],
                               env=env, capture_output=True, text=True, timeout=60)
        except Exception as exc:  # noqa: BLE001
            errors.append(f'x:{tag}: {type(exc).__name__}')
            continue
        err_blob = (r.stderr or r.stdout or '').lower()
        if r.returncode != 0:
            if any(m in err_blob for m in X_AUTH_MARKERS):
                auth_errs += 1
            errors.append(f'x:{tag}: {(r.stderr or r.stdout or f"rc={r.returncode}").strip()[:140]}')
            continue
        try:
            payload = json.loads(r.stdout or '[]')
        except ValueError:
            errors.append(f'x:{tag}: не JSON от X')
            continue
        if isinstance(payload, dict) and payload.get('error'):
            em = str(payload.get('error'))
            if any(m in em.lower() for m in X_AUTH_MARKERS):
                auth_errs += 1
            errors.append(f'x:{tag}: {em[:140]}')
            continue
        rows = payload if isinstance(payload, list) else (payload.get('items') or payload.get('tweets') or [])
        for raw in rows:
            parsed = _parse_x_tweet(raw, tag, lang, now, fresh_hours)
            if not parsed or parsed['id'] in seen:
                continue
            seen.add(parsed['id'])
            items.append(parsed)
    return items, errors, (auth_errs > 0 and not items)


def _fetch_x_status(url):
    '''Fetch one X post through open fxtwitter API (no login needed) — for manual X links sent to the bot.'''
    m = X_STATUS.match(url or '')
    if not m:
        return None
    data = json.loads(ch._fetch(f'https://api.fxtwitter.com/status/{m.group(1)}', timeout=30))
    tweet = data.get('tweet') or {}
    if not tweet:
        return None
    author_obj = tweet.get('author') or {}
    author = str(author_obj.get('screen_name') or '').strip()
    quote = tweet.get('quote') if isinstance(tweet.get('quote'), dict) else None
    q_author = str(((quote or {}).get('author') or {}).get('screen_name') or '').strip()
    q_text = _clean_x_text((quote or {}).get('text') or '') if quote else ''
    videos, duration, photos = [], 0.0, []
    for t in (tweet, quote or {}):
        media = t.get('media') or {}
        for v in media.get('videos') or []:
            urls = [v.get('url')] + [x.get('url') for x in sorted(v.get('variants') or v.get('formats') or [],
                                                                    key=lambda x: -(x.get('bitrate') or 0))
                                     if 'mp4' in (x.get('container') or x.get('content_type') or x.get('url') or '')]
            for u in urls:
                if u and u not in videos:
                    videos.append(u)
            if not duration and v.get('duration'):
                duration = round(float(v.get('duration') or 0), 1)
        for ph in media.get('photos') or []:
            if ph.get('url') and ph['url'] not in photos:
                photos.append(ph['url'])
    raw_urls = []
    for t in (tweet, quote or {}):
        for f in ((t.get('raw_text') or {}).get('facets') or []):
            if f.get('replacement'):
                raw_urls.append(f['replacement'])
            elif f.get('original') and str(f['original']).startswith('http'):
                raw_urls.append(f['original'])
        raw_urls += re.findall(r'https?://[^\s<>"\'«»)\]]+', str(t.get('text') or ''))
    links = _extract_x_links(raw_urls)
    tid = str(tweet.get('id') or m.group(1))
    return {
        'id': tid,
        'author': author or 'x',
        'author_name': str(author_obj.get('name') or author or 'X').strip(),
        'url': f'https://x.com/{author}/status/{tid}' if author else url,
        'date': _x_date(tweet.get('created_at')) or common.iso(),
        'age_h': 0.0,
        'likes': int(tweet.get('likes') or 0),
        'retweets': int(tweet.get('retweets') or 0),
        'replies': int(tweet.get('replies') or 0),
        'bookmarks': int(tweet.get('bookmarks') or 0),
        'views': int(tweet.get('views') or 0),
        'bucket': 'repost',
        'lang': str(tweet.get('lang') or 'en'),
        'text': _clean_x_text(tweet.get('text') or '')[:1800],
        'quote_author': q_author,
        'quote_text': q_text[:600],
        'links': links,
        'video': videos[0] if videos else None,
        'duration': duration,
        'photos': photos[:3],
        'photo': photos[0] if photos else None,
    }


def collect(force=False):
    '''The pool of what is pushed now; kept radar_minutes (the picker and every post of the hour share it).'''
    cfg = hset()
    sources = [str(s).lower() for s in (cfg.get('sources') or ['x'])]
    old = common.read_json(radar_path(), {}) or {}
    now = common.now()
    if (not force and old.get('at') and _hours(old['at'], now) * 60 < float(cfg['radar_minutes'])
            and (old.get('sources') == sources or ('x' not in sources and old.get('tg')))):
        return old
    data = {'at': common.iso(now), 'sources': sources, 'x': [], 'tg': [], 'github': [], 'hn': [], 'errors': []}
    if 'x' in sources:
        x_items, x_errs, auth_failed = _x_collect(cfg, now)
        data['x'] = x_items
        data['errors'] += x_errs
        if auth_failed:
            raise RuntimeError('Сессия X не принята — нужно обновить куки входа в X')
        if not x_items and x_errs and sources == ['x']:
            raise RuntimeError('Радар X не ответил: ' + '; '.join(x_errs)[:220])
    channels = list(cfg.get('channels') or [])
    if 'tg' in sources and channels:
        def _one_tg(name):
            return _tg(name, now, float(cfg['fresh_hours']))
        with cf.ThreadPoolExecutor(max_workers=16) as pool:
            futs = [(name, pool.submit(_one_tg, name)) for name in channels]
            for name, fut in futs:
                try:
                    data['tg'] += fut.result()
                except Exception as exc:  # noqa: BLE001 — one channel down never stops the radar
                    data['errors'].append(f'{name}: {type(exc).__name__}')
    for key, fn in (('github', _github), ('hn', _hn)):
        if key not in sources:
            continue
        try:
            data[key] = fn()
        except Exception as exc:  # noqa: BLE001
            data['errors'].append(f'{key}: {type(exc).__name__}: {str(exc)[:120]}')
    common.write_json(radar_path(), data)
    return data


# ---------- pick ----------

STR = {'type': 'string'}
INT = {'type': 'integer'}
IDS = {'type': 'array', 'items': STR}
PICK_SCHEMA = ch._schema({'stories': {'type': 'array', 'items': ch._schema({
    'title': STR, 'kind': {'type': 'string', 'enum': ['news', 'repo', 'tool', 'fun']},
    'x': IDS, 'tg': IDS, 'gh': IDS, 'hn': IDS,
    'primary_url': STR, 'video_url': STR, 'why': STR, 'fun': INT, 'fits': INT})}})


def _key(url):
    m = GITHUB_REPO.match(url or '')
    if m:
        return f'github.com/{m.group(1)}/{m.group(2)}'.lower()
    return re.sub(r'^https?://(www\.)?|[/?#]+$', '', (url or '').split('#')[0], flags=re.I).lower()


def used():
    """Stories told or in the making (hot posts of the last 5 days) — never twice."""
    out = []
    for p in ch.posts():
        if p.get('rubric') != 'hot' or p['state'] == 'skipped' and not p.get('text'):
            continue
        if _hours(p.get('created_at'), common.now()) > 24 * 5:
            continue
        story = p.get('story') or {}
        out.append({'title': story.get('title') or p.get('topic') or '', 'keys': story.get('keys') or [], 'id': p['id']})
    return out


def _x_rank(item):
    likes = int(item.get('likes') or 0)
    if item.get('lang') == 'ru':
        likes *= 6
    elif item.get('bucket') == 'official':
        likes *= 2
    media_bonus = 2.0 if item.get('video') else (1.3 if item.get('photo') else 0.7)
    return likes * media_bonus + int(item.get('retweets') or 0) * 3 + int(item.get('bookmarks') or 0) * 1.5


def _pick_prompt(data, told):
    x_items = data.get('x') or []
    tg_items = data.get('tg') or []
    gh_items = data.get('github') or []
    hn_items = data.get('hn') or []
    x_only = bool(x_items) and not tg_items
    intro = (
        'Ниже залетевшие посты из X (Twitter) за последние ~36 часов про нейросети, ИИ-демки, инструменты и смешные '
        'истории/мемы (указаны ♥ лайки, ↻ репосты, 🔖 закладки, 👁 просмотры и тип медиа). Сгруппируй их в истории '
        '(одна история = одно событие, релиз, инструмент или смешной ролик; разные твиты об одном и том же — это одна '
        'история) и верни 15–20 лучших историй для нашего канала (чтобы уверенно собрать до 10 постов): баланс громких '
        'новостей, вау-видео/демок, полезных находок и смешного/мемов про ИИ.'
        if x_only else
        'Ниже всё, что за последние сутки залетело в источниках радара. Сгруппируй это в истории (одна история = одно '
        'событие, один репозиторий или один инструмент) и верни 15–20 лучших историй для нашего канала.'
    )
    lines = ['Ты — редактор Телеграм-канала «AI Factory Channel» про нейросети для обычных людей (не программистов): '
             'ChatGPT, Claude, Gemini, ИИ-сервисы, вайбкодинг, бесплатные находки, вирусные ИИ-видео и смешные истории про ИИ. '
             'Стиль канала — как у Нейродвижа и «Рофлов»: коротко, живо, с видео или понятной картинкой.',
             '', intro,
             '', '## Что берём',
             '- то, что реально залетело: сотни и тысячи лайков/репостов/закладок в X, живое видео-демо, громкий анонс '
             'официального аккаунта (Anthropic, OpenAI, Google DeepMind, Qwen, Kling, Runway и др.) или русская находка;',
             '- то, что интересно нашему читателю: новая фича ChatGPT/Claude/Gemini/Qwen/Flux/Veo/Kling/Seedance, '
             'бесплатный сервис или инструмент, который можно потрогать, живой пример вайбкодинга, смешной сбой нейросети, '
             'вирусное ИИ-видео или жизненный мем про ИИ;',
             '- предпочтение постам, у которых ЕСТЬ [ВИДЕО] или яркое [ФОТО] — каналу нужен визуал, посты без картинки не '
             'выходят. Твит со ссылкой на GitHub-репозиторий берём, если им реально пользуется обычный человек или вайбкодер '
             '(не серверная инфраструктура/библиотеки).',
             '', '## Что не берём',
             '- инфобизнес и кликбейт про заработок («how Claude Code can make you $62,000/month», «comment X and I will '
             'DM you», прогревы на курсы, треды-зазывалки, вакансии, розыгрыши);',
             '- крипта, биткоин, акции, трейдинг, ставки, политика, война, религия, OSINT, споры про политиков;',
             '- криминал, полиция, суды, мошенники, жёлтая хроника, абстрактная теория криптографии без инструмента;',
             '- пустые текстовые мнения без новости/демо/видео (просто «Claude is amazing!» без факта и без картинки);',
             '- узкое для ML-учёных (сухие бенчмарки, токенизаторы, MLOps) без понятного вау-эффекта;',
             '- английские мемы-картинки, где вся шутка держится на длинной английской переписке, которую читатель без '
             'английского не поймёт (а вот вирусные видео-мемы и визуальные шутки, понятные после 1–2 русских строк, — берём!);',
             '- советы, как обойти блокировки сервисов;',
             '- то, что уже было у нас (список ниже — проверяй по смыслу, а не только по ссылке).',
             '', '## Что вернуть по каждой истории',
             '- title: суть по-русски в 4–10 словах;',
             '- kind: news (новость/релиз), repo (репозиторий GitHub), tool (сервис/инструмент/демо), fun (смешное/мем/вирусное видео);',
             '- x, tg, gh, hn: номера пунктов из списков ниже (X…, T…, G…, H…), которые про эту историю; пусто — [];',
             '- primary_url: внешняя ссылка на продукт/статью/GitHub из твита (если есть); если внешней ссылки нет — оставь '
             'URL главного твита X или ""; не t.me;',
             '- video_url: URL твита X с видео (x.com/автор/status/…), если у истории есть видео; иначе "";',
             '- why: почему это залетело и почему зайдёт нашему читателю — одна фраза;',
             '- fun: 0–3, насколько это вау/смешно/полезно для обычного человека;',
             '- fits: 0–3, насколько это наша тема (3 — прямо про нейросети для людей).']
    if told:
        lines += ['', '## Уже было у нас — не бери', *('- ' + t['title'] for t in told if t['title'])]
    if x_items:
        lines += ['', '## Залетевшие посты X (Twitter) за последние сутки']
        by_bucket = {}
        for i, item in enumerate(x_items):
            by_bucket.setdefault(item.get('bucket') or 'x', []).append((i, item))
        picked_idx = set()
        for bucket_rows in by_bucket.values():
            bucket_rows.sort(key=lambda r: -_x_rank(r[1]))
            for i, _ in bucket_rows[:28]:
                picked_idx.add(i)
        ordered = sorted(picked_idx, key=lambda i: -_x_rank(x_items[i]))[:130]
        for i in ordered:
            it = x_items[i]
            if it.get('video'):
                media = f"[ВИДЕО {int(it.get('duration') or 0)}с]"
            elif it.get('photos'):
                media = f"[ФОТО×{len(it['photos'])}]"
            elif it.get('photo'):
                media = '[ФОТО]'
            else:
                media = '[ТЕКСТ]'
            snippet = re.sub(r'\s+', ' ', it.get('text') or '')[:260]
            qpart = f" | цитата @{it['quote_author']}: {re.sub(r'\s+', ' ', it['quote_text'])[:140]}" if it.get('quote_text') else ''
            lpart = (' | ссылки: ' + ' '.join(it['links'][:3])) if it.get('links') else ''
            views_k = f"{it['views'] // 1000}K" if (it.get('views') or 0) >= 1000 else str(it.get('views') or 0)
            lines.append(
                f"X{i} | @{it['author']} | {it.get('lang', 'en').upper()} | {it.get('bucket', 'x')} | {it['age_h']}ч | "
                f"♥{it['likes']} ↻{it['retweets']} 🔖{it.get('bookmarks', 0)} 👁{views_k} | {media} | {snippet}{qpart}{lpart}"
            )
    if tg_items:
        lines += ['', '## Посты русских ИИ-каналов за сутки']
        ranked = sorted(range(len(tg_items)), key=lambda i: -tg_items[i]['lift_adj'])[:120]
        for i in ranked:
            x = tg_items[i]
            media = f"видео {x['duration']}с" if x['video'] else ('фото' if x['photo'] else 'текст')
            snippet = re.sub(r'\s+', ' ', x['text'])[:260]
            extra = (' ссылки: ' + ' '.join(x['links'][:3])) if x['links'] else ''
            lines.append(f"T{i} | @{x['channel']} | {x['age_h']}ч | {x['views']} пр | ×{x['lift_adj']} | {media} | {snippet}{extra}")
    if gh_items:
        lines += ['', '## GitHub Trending за сегодня (звёзд за день)']
        for i, g in enumerate(gh_items):
            lines.append(f"G{i} | {g['repo']} | +{g['stars_today']} ★ (всего {g['stars']}) | {g['lang']} | {g['desc']} | {g['url']}")
    if hn_items:
        lines += ['', '## Главная Hacker News']
        for i, h in enumerate(hn_items):
            lines.append(f"H{i} | {h['points']} очк | {h['comments']} комм | {h['title']} | {h['url']}")
    return '\n'.join(lines)


def _items(ids, prefix, pool):
    out = []
    for x in ids or []:
        m = re.fullmatch(prefix + r'(\d+)', str(x).strip())
        if m and int(m.group(1)) < len(pool):
            out.append(pool[int(m.group(1))])
    return out


def _ai(prompt, schema, tag, images=(), web=False, pid='hot'):
    """Owner 01.12: «на Claude переводим отбор новостей и проверку картинок» — the factory's Claude answers JSON by the
    schema (pictures and web search when asked); channel.hot.brain 'gpt' brings ai.ask back."""
    if hset().get('brain', 'claude') != 'claude':
        return ai.ask(prompt, schema=schema, images=list(images), tag=tag, web_search=web)
    answer = ch.ask_claude(prompt + '\n\nОтветь только JSON без пояснений, строго по этой JSON-схеме:\n'
                           + json.dumps(schema, ensure_ascii=False), f'{pid}-{tag}', images=images, web=web)
    m = re.search(r'\{.*\}', answer, re.S)
    if not m:
        raise RuntimeError(f'Claude ответил не JSON ({tag}): ' + answer[:200])
    return json.loads(m.group())


def pick(data=None, keep_all=False):
    """Scored stories, best first: supports X radar (and legacy TG/GH/HN); only pushed, fresh and untold unless keep_all."""
    data = data or collect()
    cfg = hset()
    told = used()
    told_keys = {k for t in told for k in t['keys']}
    answer = _ai(_pick_prompt(data, told), PICK_SCHEMA, 'channel-hot-pick', web=False, pid='radar')
    out = []
    for s in answer.get('stories') or []:
        xs = _items(s.get('x'), 'X', data.get('x') or [])
        tg = _items(s.get('tg'), 'T', data.get('tg') or [])
        gh = _items(s.get('gh'), 'G', data.get('github') or [])
        hn = _items(s.get('hn'), 'H', data.get('hn') or [])
        primary = _norm_repo((s.get('primary_url') or '').strip())
        seen_gh = {_key(g['url']) for g in gh}
        for u in [primary] + [u for x in xs for u in (x.get('links') or [])]:
            m = GITHUB_REPO.match(u or '')
            if m and _key(u) not in seen_gh:
                seen_gh.add(_key(u))
                gh.append({'repo': f'{m.group(1)}/{m.group(2)}', 'url': f'https://github.com/{m.group(1)}/{m.group(2)}',
                           'desc': '', 'stars': 0, 'stars_today': 0, 'lang': ''})
        if not primary:
            ext_links = [u for x in xs for u in (x.get('links') or [])]
            primary = next((u for u in ext_links if GITHUB_REPO.match(u)), '') or (ext_links[0] if ext_links else (
                xs[0]['url'] if xs else ''))
        video_url = (s.get('video_url') or '').strip()
        if not video_url:
            v_tw = max((x for x in xs if x.get('video')), key=lambda r: r.get('likes') or 0, default=None)
            if v_tw:
                video_url = v_tw['url']
        channels = sorted({x['channel'] for x in tg})
        lift = max([x['lift_adj'] for x in tg] or [0])
        stars = max([g['stars_today'] for g in gh] or [0])
        points = max([h['points'] for h in hn] or [0])
        likes = max([int(x.get('likes') or 0) for x in xs] or [0])
        retweets = max([int(x.get('retweets') or 0) for x in xs] or [0])
        bookmarks = max([int(x.get('bookmarks') or 0) for x in xs] or [0])
        views = max([int(x.get('views') or 0) for x in xs] or [0])
        has_video = any(x.get('video') for x in xs) or any(x.get('video') for x in tg)
        has_photo = any(x.get('photos') or x.get('photo') for x in xs) or any(x.get('photo') for x in tg)
        ages = ([x['age_h'] for x in xs] + [x['age_h'] for x in tg]
                + [_hours(h['date'], common.now()) for h in hn if h.get('date')])
        age = min(ages) if ages else (0.0 if gh else 9999.0)
        fun, fits = int(s.get('fun') or 0), int(s.get('fits') or 0)
        key_urls = ([primary] + [g['url'] for g in gh] + [x['url'] for x in xs]
                    + [u for x in xs for u in (x.get('links') or [])[:2]])
        keys = sorted({_key(u) for u in key_urls if u})
        x_pushed = bool(xs) and (
            likes >= 300
            or len(xs) >= 2
            or any(x.get('lang') == 'ru' and int(x.get('likes') or 0) >= 50 for x in xs)
            or any(x.get('bucket') == 'official' and int(x.get('likes') or 0) >= 150 for x in xs)
        )
        pushed = x_pushed or len(channels) >= 2 or lift >= 1.6 or stars >= 300 or points >= 150
        if xs:
            likes_pts = max(0.0, min(math.log10(max(likes, 1)) - 1.5, 3.0))
            rt_pts = min(retweets / 250.0, 1.5)
            bm_pts = min(bookmarks / 400.0, 1.0)
            multi_pts = 1.2 * min(max(len(xs) - 1, 0), 3)
            media_pts = 1.2 if has_video else (0.4 if has_photo else -0.8)
            score = round(likes_pts + rt_pts + bm_pts + multi_pts + media_pts + 0.8 * fun + 0.9 * fits, 2)
        else:
            score = round(1.6 * len(channels) + min(lift, 3) + min(stars / 400, 3) + min(points / 150, 2.5)
                          + 0.7 * fun + 0.8 * fits, 2)
        story = {'title': s.get('title') or '', 'kind': s.get('kind'), 'why': s.get('why') or '', 'primary_url': primary,
                 'video_url': video_url, 'score': score, 'channels': channels, 'lift': round(lift, 2),
                 'stars_today': stars, 'points': points, 'likes': likes, 'retweets': retweets,
                 'bookmarks': bookmarks, 'views': views, 'age_h': round(age, 1), 'pushed': pushed, 'fun': fun,
                 'fits': fits, 'x': xs, 'tg': tg, 'gh': gh, 'hn': hn, 'keys': keys, 'at': data.get('at')}
        story['told'] = bool(told_keys & set(keys))
        if keep_all or (pushed and fits >= 3 and age <= float(cfg['fresh_hours']) and not story['told']):
            out.append(story)
    out.sort(key=lambda x: -x['score'])
    return out


# ---------- a post of a story ----------

def plan_one(story):
    """The story as a planned `extra` post (its slot = now: «Одобрить» sends it at once, as a link post)."""
    when = common.now()
    for _ in range(120):
        date, hhmm = common.msk_date(when), common.parse(when).astimezone(common.MSK).strftime('%H:%M')
        pid = f"{date.replace('-', '')}-{hhmm.replace(':', '')}"
        if not (ch.post_dir(pid) / 'post.json').exists():
            break
        when += dt.timedelta(minutes=1)
    else:
        raise RuntimeError('Нет свободной минуты для поста')
    source = story.get('primary_url') or (story.get('yt_info') or {}).get('url') or next((g['url'] for g in story['gh']), '') or \
        next((x['url'] for x in (story.get('x') or [])), '') or next((x['url'] for x in story['tg']), '')
    post = {'id': pid, 'date': date, 'time': hhmm, 'slot_at': common.iso(common.now()), 'rubric': 'hot',
            'rubric_used': None, 'state': 'planned', 'version': 0, 'attempts': 0, 'created_at': common.iso(),
            'extra': True, 'source_url': source or None, 'story': story, 'topic': story['title']}
    if story.get('youtube'):
        yi = story.get('yt_info') or {}
        ch._log(post, f"YouTube-разбор: {story['title']} ({yi.get('duration', 0)} с, {yi.get('speech_source') or 'речь'})")
    elif story.get('x'):
        ch._log(post, f"форсится (X): {story['title']} (♥{story.get('likes', 0)}, ↻{story.get('retweets', 0)}, "
                      f"👁{story.get('views', 0)})")
    else:
        ch._log(post, f"форсится: {story['title']} (каналов {len(story['channels'])}, ×{story['lift']}, "
                      f"★+{story['stars_today']}, HN {story['points']})")
    return ch.save(post)


def _read(url, limit):
    try:
        got = ch.read_link(url, limit=limit)
        return (got.get('title') or '') + '\n' + (got.get('text') or '')
    except Exception as exc:  # noqa: BLE001 — a page that doesn't open: the story's posts are enough
        return f'(страница не открылась: {type(exc).__name__})'


def material(post):
    """Everything the post may take a fact, a number or a link from — read once (a rewrite reuses it)."""
    story = post['story']
    old = post.get('runs') or {}
    if old.get('material') and old.get('story_at') == story.get('at'):
        return old
    parts, links = [], []
    if story.get('youtube'):
        from network import tg_youtube as yt_mod
        yi = story.get('yt_info') or {}
        head = [
            f"Исходное YouTube-видео (автора и канал в тексте НЕ упоминать, пишем как наш пост):",
            f"Название: {yi.get('title') or story.get('title') or ''}",
            f"Длительность: {yt_mod.fmt_ts(yi.get('duration') or 0)}; язык речи: {yi.get('lang') or 'неизвестен'}; "
            f"источник речи: {yi.get('speech_source') or 'субтитры'}",
        ]
        if story.get('owner_note'):
            head.append(f"Пожелание владельца (ОБЯЗАТЕЛЬНО учесть): {story['owner_note']}")
        if yi.get('chapters'):
            ch_lines = [f"[{yt_mod.fmt_ts(c['start'])}] {c['title']}" for c in yi['chapters'][:25]]
            head.append('Главы видео:\n' + '\n'.join(ch_lines))
        parts.append('\n'.join(head))
        for g in story.get('gh') or []:
            parts.append(f"Репозиторий из описания {g['url']}\nREADME:\n{_read(g['url'], 3500)}")
        yt_urls = list(story.get('yt_useful_urls') or [])
        for u in yt_urls[:3]:
            if not GITHUB_REPO.match(u) and not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(u).hostname or ''):
                parts.append(f'Страница по ссылке из описания {u}:\n{_read(u, 2500)}')
        digest = story.get('yt_digest') or yi.get('transcript') or ''
        parts.append('Полная расшифровка / выжимка речи из видео:\n' + digest)
        allowed = []
        for u in yt_urls:
            if u and re.match(r'https?://', u) and not _X_SKIP_URL.match(u) and \
                    not any(_key(u) == _key(a) for a in allowed):
                allowed.append(u)
        return {'material': '\n\n'.join(parts), 'links': allowed[:8], 'story_at': story.get('at'),
                'source_url': post.get('source_url') or ''}
    if story.get('repost'):
        src_note = f" (переслано из «{story['repost_from']}» — источник в тексте не упоминать)" if story.get('repost_from') else ''
        parts.append(f"Исходный пост{src_note}:\n{story.get('repost_text') or '(текста нет, смотри вложенное фото/видео)'}")
        for u in (story.get('repost_links') or [])[:4]:
            if GITHUB_REPO.match(u) or not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(u).hostname or ''):
                parts.append(f'Страница по ссылке {u}:\n{_read(u, 4000)}')
        links += list(story.get('repost_links') or [])
    for x in sorted(story.get('x') or [], key=lambda r: -int(r.get('likes') or 0))[:6]:
        m_desc = (f"видео {int(x.get('duration') or 0)}с" if x.get('video')
                  else (f"фото ({len(x.get('photos') or [])} шт.)" if x.get('photos') else 'текст'))
        q_part = f"\nЦитируемый твит @{x['quote_author']}: {x['quote_text']}" if x.get('quote_text') else ''
        parts.append(
            f"Пост в X (@{x['author']}, {str(x.get('date') or '')[:16]}, ♥{x.get('likes', 0)} лайков, "
            f"↻{x.get('retweets', 0)} репостов, 👁{x.get('views', 0)} просмотров, {m_desc}):\n{x.get('text') or ''}{q_part}"
        )
        links += list(x.get('links') or [])
    for x in sorted(story['tg'], key=lambda r: -r['lift_adj'])[:6]:
        parts.append(f"Пост @{x['channel']} ({x['date'][:16]}, просмотров {x['views']}):\n{x['text']}")
        links += x['links']
    for g in story['gh'][:2]:
        parts.append(f"Репозиторий {g['url']} — {g['desc']} (звёзд всего {g['stars']}, за сегодня +{g['stars_today']}, "
                     f"язык {g['lang']})\nREADME:\n{_read(g['url'], 4000)}")
        links.append(g['url'])
    for h in story['hn'][:2]:
        parts.append(f"Hacker News: «{h['title']}» — {h['points']} очков, {h['comments']} комментариев, {h['url']}")
        links.append(h['url'])
    primary = story.get('primary_url') or ''
    if primary and not GITHUB_REPO.match(primary) and not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(primary).hostname or ''):
        parts.append(f'Первоисточник {primary}:\n{_read(primary, 5000)}')
    if primary:
        links.insert(0, primary)
    allowed = []
    for u in links:
        if u and re.match(r'https?://', u) and not _X_SKIP_URL.match(u) and \
                not any(_key(u) == _key(a) for a in allowed):
            allowed.append(u)
    return {'material': '\n\n'.join(parts), 'links': allowed[:8], 'story_at': story.get('at'),
            'source_url': post.get('source_url') or ''}


POST_SCHEMA = ch._schema({'text': STR})
VARIANTS_SCHEMA = ch._schema({'variants': {'type': 'array', 'items': ch._schema({'text': STR})}})
EDITOR_SCHEMA = ch._schema({'best': INT, 'unclear': {'type': 'array', 'items': STR}, 'flat': STR, 'why': STR})


def _recent_hot(post):
    return [p for p in ch.posts() if p['id'] != post['id'] and p.get('rubric') == 'hot' and p.get('text')
            and p['state'] in ('ready', 'publishing', 'published')][-6:]


def _author_prompt(post, runs, fixes=None, draft=None, single=False, has_images=False):
    """Three variants at first (different hooks, closers and emoji); a fix round asks for one text."""
    story = post['story']
    is_yt = bool(story.get('youtube'))
    rules = (YT_ROLE_FILE if is_yt and YT_ROLE_FILE.is_file() else ROLE_FILE).read_text(encoding='utf-8')
    recent = _recent_hot(post)
    is_repost = bool(story.get('repost'))
    links_block = [('- ' + u) for u in runs['links']] if runs['links'] else ['- ссылок нет (не придумывай и не вставляй никакие URL)']
    if story.get('x'):
        why_stats = (f"Почему это сейчас форсится в X: {story['why']} "
                     f"(♥{story.get('likes', 0)} лайков, ↻{story.get('retweets', 0)} репостов, 👁{story.get('views', 0)} просмотров)")
    else:
        why_stats = (f"Почему это сейчас форсится: {story['why']} (пишут каналы: {', '.join('@' + c for c in story['channels']) or 'нет'}; "
                     f"рост поста ×{story['lift']}; звёзд на GitHub за день +{story['stars_today']}; Hacker News {story['points']})")
    lines = [rules, '',
             (f"# Задание: написать развёрнутый прикладной пост по YouTube-видео — «{story['title']}»"
              if is_yt else (f"# Задание: переписать пересланный пост в стиле «AI Factory Channel» — «{story['title']}»"
              if is_repost else f"# Задание: пост про историю «{story['title']}»")),
             *([] if (is_repost or is_yt) else [why_stats]),
             *(['', '## Пожелание владельца к этому разбору (ОБЯЗАТЕЛЬНО выполни)', story['owner_note']]
               if is_yt and story.get('owner_note') else []),
             *(['К заданию приложено изображение (фото или 3 кадра из видео к этому посту из X) — посмотри на него глазами, '
                'чтобы точно передать, что происходит в кадре, и не выдумывать сюжет. Никаких чужих @никнеймов и ссылок на X в тексте!']
               if has_images else []),
             *(['Это находка (репозиторий, программа или сервис) — пиши по разделу «Находка» выше: первая фраза — что '
                'получает читатель, глаголом на «мы», с названием; ссылка-призыв с шуткой — концовка.']
               if story.get('kind') in ('repo', 'tool') and not is_yt else []),
             *(['', '## Режим: репост (правило владельца 02.12)',
                '- Перепиши пост КАК НАШ СОБСТВЕННЫЙ пост для «AI Factory Channel» по всем правилам выше.',
                '- Запрещено писать от первого лица единственного числа («я», «мой», «у меня», «мне»): переделывай от лица канала («мы») или прямо про инструмент/событие.',
                '- Запрещено ссылаться на автора или чужой канал («автор пишет», «по его словам», «в канале X рассказали», чужие @никнеймы и ссылки t.me).',
                '- Выброси чужую рекламу, призывы подписаться на другой паблик и реферальные хвосты.',
                '- Оставь суть, факты и полезные ссылки только из списка ниже; если ссылок нет — пиши без ссылок.']
               if is_repost else []),
             '', '## Материалы — единственный источник фактов, цифр и названий', runs['material'],
             '', '## Ссылки, которые можно поставить в пост (и только их)', *links_block]
    if recent:
        lines += ['', '## Наши последние посты — не повторяй их первые фразы, концовки и шутки',
                  *('- ' + p['text'].replace('\n', ' / ')[:220] for p in recent)]
        emoji = sorted({e for p in recent[-4:] for e in ch._EMOJI.findall(p['text'])})
        if emoji:
            lines += [f"Эти эмодзи уже стояли в последних постах — возьми другие: {' '.join(emoji)}"]
    cfg = ch.settings()
    lines += ['', '## Что сейчас есть в канале',
              '- комментарии: ' + ('открыты' if cfg['comments'] else 'нет — не зови в комментарии'),
              '- реакции: ' + (('можно только эти: ' + ' '.join(cfg['reaction_emoji'])) if cfg['reactions'] and
                               cfg['reaction_emoji'] else 'выключены — не зови ставить реакции')]
    if post.get('wish'):
        lines += ['', '## Пожелание владельца — выполни', post['wish']]
    if draft:
        lines += ['', '## Твой прошлый вариант', draft.get('text', '')]
    if single:  # Claude alone: the crab list and the JSON form follow (claude_write)
        if fixes:
            lines += ['', '## Что исправить', *('- ' + f for f in fixes)]
    elif fixes:
        lines += ['', '## Что исправить', *('- ' + f for f in fixes), '', 'Верни JSON: text — исправленный пост.']
    else:
        lines += ['', 'Напиши 3 разных варианта поста: разные первые фразы (разные заходы из приёмов выше), разные '
                      'концовки и разные эмодзи. Верни JSON: variants — три объекта с полем text.']
    return '\n'.join(lines)


def _editor_prompt(post, runs, variants):
    recent = _recent_hot(post)
    lines = ['Ты — главный редактор Телеграм-канала «AI Factory Channel». Образцы подачи — Нейродвиж и «Рофлы с Волк '
             'Стрит»: коротко, живым разговорным языком, первая фраза — сама новость с крючком, в конце короткая реакция.',
             'Читатель — обычный человек, который только начал пользоваться нейросетями: не программист и английского не '
             'знает. Он должен понять пост с первого прочтения, ничего не гугля.',
             'Владелец про наши прошлые посты: «немного сухо, не по-человечески». Сухость — такой же брак, как непонятность.',
             '', '## Выбери лучший вариант — он должен пройти оба первых пункта',
             '1. Понятность новичку: нет слов и оборотов, которые он не поймёт (термины, англицизмы без объяснения, '
             'названия технологий вместо сути).',
             '2. Живость: звучит как пост Нейродвижа — есть оценка и эмоция («до нереального уровня», «жесть»), у новости '
             'есть герой и маленькая драма («нейросеть очень старалась, но сошла с ума»), сочная деталь из материалов, '
             'уверенный тон без оговорок («по описанию», «обещают», «пока в теории» — сухо), концовка — короткая смешная '
             'реакция или отсылка, а не мораль и не натужная шутка («Осталось только…», «Кажется, кто-то…»).',
             '3. Не повторяет первые фразы, концовки и эмодзи наших последних постов и не копирует фразы чужих постов.',
             *(['4. Это находка (репозиторий, программа, сервис). Лучший — тот, где с первых слов ясно, что получает '
                'читатель и что это за штука: глагол на «мы» («Нарезаем…», «Превращаем…», «Клонируем…») или «у платного X '
                'появился бесплатный конкурент»; дальше — как этим пользоваться; концовка — ссылка-призыв с шуткой '
                '(«Забираем — здесь»). Заход через обращение к профессии («Авторы подкастов, обстановка:») и рассказ, '
                'как трудится программа, — хуже. Владелец про такой пост: «описание такое се».']
               if (post.get('story') or {}).get('kind') in ('repo', 'tool') else []),
             '', '## Факты для сверки', runs['material'][:6000]]
    if recent:
        lines += ['', '## Наши последние посты', *('- ' + p['text'].replace('\n', ' / ')[:220] for p in recent)]
    lines += ['', '## Варианты']
    for i, v in enumerate(variants, 1):
        lines += [f'--- {i} ---', v]
    lines += ['', f'Верни JSON: best — номер лучшего варианта (1–{len(variants)}); unclear — слова и обороты лучшего варианта, которые '
                  'новичок не поймёт (пусто, если всё понятно); flat — что в лучшем варианте сухо, скучно, шаблонно или '
                  'натужно и как оживить: где не хватает оценки, героя, детали, где лишняя оговорка (пусто, только если '
                  'пост уже звучит как Нейродвиж); why — одной фразой, почему он лучший.']
    return '\n'.join(lines)


BANNED = [x for x in ch.BANNED if 'сохран' not in x[1]]  # «Сохраняем и используем» над списком промптов — можно
# 01.12 the owner: «человеку должно быть всё понятно» — the words a novice stumbles over (the editor catches the rest)
JARGON = re.compile(r'\b(api|open[- ]?source|опенсорс\w*|бенчмарк\w*|инференс\w*|токенизатор\w*|эмбеддинг\w*|'
                    r'mcp|cli|sdk|llm|moe|pbr|high[- ]?poly|лоу[- ]?поли|хай[- ]?поли|фреймворк\w*|деплой\w*|'
                    r'постквантов\w*|решётк\w+|криптоанализ\w*)\b', re.I)


# 01.12 «у нас немного сухо»: the hedges that made it so — one per post at most
HEDGES = re.compile(r'по описанию|по словам|обещают|обещает|пишут, что|по оценке|по данным|судя по|пока только в теории|'
                    r'пока в теории|якобы|как утверждают|заявляют', re.I)


def _copied(text):
    """A run of 5 words that stands in one of hot.md's sample posts (the samples are for manner, not for lines)."""
    def words(s):
        return re.findall(r'[а-яёa-z0-9]+', s.lower().replace('ё', 'е'))
    samples = ' | '.join(re.findall(r'«([^»]{20,})»', ROLE_FILE.read_text(encoding='utf-8')))
    shingles = {' '.join(w[i:i + 5]) for part in samples.split(' | ') for w in [words(part)] for i in range(len(w) - 4)}
    mine = words(text)
    for i in range(len(mine) - 4):
        run = ' '.join(mine[i:i + 5])
        if run in shingles:
            return run
    return ''


YT_META_LEAK = re.compile(
    r'в этом видео|в этом ролике|в новом видео|автор видео|автор ролика|ведущий рассказал|'
    r'блогер показал|блогер рассказал|на ютубе рассказали|вышло видео|в выпуске рассказали', re.I
)
YT_FIRST_PERSON = re.compile(r'(?<![а-яёa-z])(я|мой|моя|моё|мои|у меня|мне)(?![а-яёa-z])', re.I)

# 10.12 owner: anti-AI writing rules (humanizer / Wikipedia Signs of AI writing)
AI_DASH = re.compile(r'—|(?<!\d)–(?!\d)')
AI_BOLD_LIST = re.compile(r'(?m)^\s*(?:[-*•]|\d+[.)])\s+\*\*[^*\n]{2,60}\*\*\s*[:.—–-]?')
AI_CONTRAST = re.compile(
    r'(?<![а-яёa-z])(?:это\s+не\s+просто|не\s+просто\s+\S+(?:\s+\S+){0,4},\s*а(?![а-яёa-z])|'
    r'дело\s+не\s+только\s+в(?![а-яёa-z])|речь\s+не\s+только\s+о(?![а-яёa-z])|'
    r'не\s+только\s+в\s+\S+,\s*(?:но\s+и|а)(?![а-яёa-z]))', re.I
)
AI_CLICHE = re.compile(
    r'(?<![а-яёa-z])(?:меняет\s+правила\s+игры|настоящий\s+прорыв|ключевая\s+фишка|'
    r'открывает\s+новую\s+эру|в\s+современном\s+мире\s+ии)(?![а-яёa-z])', re.I
)


def check(post, runs, draft):
    text = (draft.get('text') or '').strip()
    if not text:
        return ['Текст пустой.']
    out = []
    is_yt = bool((post.get('story') or {}).get('youtube'))
    lo, hi = YT_LENGTH if is_yt else LENGTH
    if not lo <= len(text) <= hi:
        hint = 'обычно 950–1 450' if is_yt else 'обычно 150–500'
        out.append(f'Длина {len(text)} знаков, нужно {lo}–{hi} ({hint}).')
    cfg = ch.settings()
    banned = list(BANNED)
    if not cfg.get('comments'):
        banned.append((re.compile(r'коммент', re.I), 'призыв в комментарии (их в канале нет)'))
    if not cfg.get('reactions'):
        banned.append((re.compile(r'реакци|\bлайк', re.I), 'призыв к реакциям (они выключены)'))
    for rx, name in banned:
        if rx.search(text):
            out.append(f'Убери {name}.')
    words = sorted({m.group(0) for m in JARGON.finditer(re.sub(r'\[[^\]]*\]\([^)]*\)|https?://\S+', ' ', text))})
    if words:
        out.append('Новичок не поймёт: ' + ', '.join(words) + ' — скажи простыми словами, что это и зачем.')
    hedges = HEDGES.findall(text)
    if len(hedges) > 1:
        out.append('Сухо: оговорок «' + '», «'.join(hedges[:4]) + '» больше одной — говори уверенно, оставь максимум одну.')
    copied = _copied(text)
    if copied:
        out.append(f'Фраза «{copied}» взята из чужого поста-образца — напиши своими словами.')
    emoji = len(ch._EMOJI.findall(text))
    max_emoji = 6 if is_yt else 4
    if emoji > max_emoji:
        out.append(f'Больше {max_emoji} эмодзи — оставь 2–4.')
    elif emoji < 2 and len(text) > 140:
        out.append('Эмодзи мало: поставь второй — после концовки (первый — после первой фразы).')
    max_bold_marks = 4
    if text.count('**') > max_bold_marks:
        out.append('Жирного слишком много: оставь максимум одну-две фразы (обычно первую строку) без жирных ярлычков.')
    body_prose = re.sub(r'```.*?```|`[^`\n]+`|\]\(https?://[^)\s]+\)|https?://\S+', ' ', text, flags=re.S)
    if AI_DASH.search(body_prose):
        out.append('Убери длинные тире («—» / «–»): замени на точки, запятые, двоеточие или разбей на короткие предложения.')
    if len(AI_BOLD_LIST.findall(body_prose)) >= 2:
        out.append('Убери жирные ярлычки в пунктах списка («- **Название.** ...»): пиши обычные короткие пункты через «- » без жирного.')
    m_ctr = AI_CONTRAST.search(body_prose)
    if m_ctr:
        out.append(f'Убери ИИ-шаблон «{m_ctr.group(0)}»: скажи суть прямо, без противопоставления «не X, а Y».')
    m_cl = AI_CLICHE.search(body_prose)
    if m_cl:
        out.append(f'Убери рекламный штамп «{m_cl.group(0)}»: напиши проще, живым разговорным языком.')
    if is_yt:
        m_leak = YT_META_LEAK.search(text)
        if m_leak:
            out.append(f'Убери отсылку к видео «{m_leak.group(0)}» — пиши как наш собственный пост канала.')
        plain_no_quotes = re.sub(r'```.*?```|«[^»]*»|"[^"]*"', ' ', text, flags=re.S)
        m_fp = YT_FIRST_PERSON.search(plain_no_quotes)
        if m_fp:
            out.append(f'Убери первое лицо «{m_fp.group(0)}» — пиши от лица канала («мы») или прямо про инструмент.')
    mat = runs['material'] + '\n' + '\n'.join(runs['links'])
    for m in re.finditer(r'\]\((https?://[^)\s]+)\)', text):
        if not any(_key(m.group(1)) == _key(u) for u in runs['links']):
            out.append(f'Ссылка {m.group(1)} не из разрешённых.')
    bare = re.sub(r'\]\(https?://[^)\s]+\)', ']', text)
    for m in ch._URL.finditer(bare):
        host = re.sub(r'^https?://', '', m.group().lower()).split('/')[0]
        if host and host not in mat.lower():
            out.append(f'Ссылка {m.group()} не из материалов.')
    for m in re.finditer(r'(?<![\w.])@[A-Za-z0-9_]{3,}|(?:https?://)?(?:t\.me|telegram\.me)/\S+', text, re.I):
        out.append(f'Убери чужое упоминание/ссылку {m.group()} — пиши от имени нашего канала.')
    if not is_yt:  # YouTube speech captions spell out many numbers as words («тридцать», «twenty»)
        known = ch._numbers(mat)
        flat = '|'.join(sorted(known))
        body = re.sub(r'```.*?```', ' ', bare, flags=re.S)
        for number in ch._numbers(body):
            if len(re.sub(r'\D', '', number)) >= 2 and number not in known and number not in flat:
                out.append(f'Число {number} не из материалов — убери или возьми точное.')
    return out


def _claude_variants(prompt, post):
    """The same task through the factory's Claude (own-broll engine): its Russian may be livelier — the editor decides."""
    answer = ch.ask_claude(prompt + '\n\nОтветь только JSON без пояснений: {"variants": [{"text": "..."}, ...]}', post['id'])
    m = re.search(r'\{.*\}', answer, re.S)
    data = json.loads(m.group()) if m else {}
    return [str(v.get('text') or '').strip() for v in data.get('variants') or [] if str(v.get('text') or '').strip()]


EMOJI_SCHEMA = ch._schema({'text': STR})


def add_emoji(post, text):
    """Owner 01.12 «а почему только один эмодзи?»: a second (third) emoji where the rules put it, the words untouched."""
    recent = sorted({e for p in _recent_hot(post)[-4:] for e in ch._EMOJI.findall(p['text'])})
    answer = ai.ask('\n'.join([
        'Расставь эмодзи в посте Телеграм-канала, как у Нейродвижа: обычно 2 — после первой фразы и после концовки, можно '
        'третий перед ссылкой. Уже стоящие эмодзи можно оставить или заменить. Эмодзи — живая реакция, разные и неожиданные '
        'к месту (😮 😁 😂 😔 😎 😊 😈 🤨 😠 🫠 🤡 💀 🗿 👀 🙃 😏 👉); 🤯 и 🔥 не ставь.',
        *([f"Эти уже были в последних постах — возьми другие: {' '.join(recent)}"] if recent else []),
        'СЛОВА, ПОРЯДОК, ЗНАКИ И ССЫЛКИ НЕ МЕНЯЙ — только эмодзи. Верни JSON: text — пост с эмодзи.', '', text]),
        schema=EMOJI_SCHEMA, tag='channel-hot-emoji')
    new = str(answer.get('text') or '').strip()

    def bare(s):
        return re.sub(r'\s+', '', ch._EMOJI.sub('', s.replace('️', '')))
    if new and bare(new) == bare(text) and 2 <= len(ch._EMOJI.findall(new)) <= 4:
        return new
    return text


DRESS_SCHEMA = ch._schema({'picks': {'type': 'array', 'items': ch._schema({'n': {'type': 'integer'}, 'id': STR, 'why': STR})}})


def palette():
    try:
        return json.loads(PALETTE_FILE.read_text(encoding='utf-8')).get('emoji') or []
    except (OSError, ValueError):
        return []


def _dress_prompt(text, marks, pal, recent, again=False):
    """Owner 01.12: «оставляем крабов, только они прикольные» — the palette is crabs only now; memes (v2, Нейродвиж's
    frequent faces) are spoken of only if they come back into emoji_palette.json."""
    crabs = [e for e in pal if e['kind'] == 'crab']
    memes = sorted((e for e in pal if e['kind'] == 'meme'), key=lambda e: -int(e.get('count') or 0))
    numbered, last = [], 0
    for k, m in enumerate(marks, 1):
        numbered.append(text[last:m.start()] + f'[E{k}:{m.group()}]')
        last = m.end()
    numbered.append(text[last:])
    meme_rules = [
        '- Мемы — только из списка ниже: это то, что чаще всего ставит Нейродвиж, и ставь их так же, как он. Сверяйся с его '
        'фразами-примерами: похожая фраза — тот же мем. Счётчик — сколько раз он ставил его за 600 постов.',
        '- В посте хотя бы один краб.'] if memes else []
    meme_list = ['', 'Мемы Нейродвижа (id | что нарисовано | сколько раз | где обычно | его фразы перед этим эмодзи):',
                 *[f"{e['id']} | {e['pic']} | {e.get('count')} | {e.get('where')} | " + ' ‖ '.join(e.get('examples') or [])
                   for e in memes]] if memes else []
    return '\n'.join([
        'Подбери анимированные эмодзи к посту Телеграм-канала «AI Factory Channel» про нейросети.',
        'В тексте эмодзи помечены [E1:😮], [E2:🗿]… Для каждой метки выбери один id из списка крабов Клода' +
        (' или мемов.' if memes else '.'),
        '- Краб показывает то же чувство или предмет, что и фраза перед ним. Смотри на «что нарисовано», а не на значок.',
        *meme_rules,
        '- Два одинаковых id в посте не ставь.',
        *([f"- Эти крабы стояли в последних постах — бери другие, если есть не хуже: {', '.join(recent)}"] if recent else []),
        *(['- В прошлый раз в посте не было ни одного краба — так нельзя.'] if again and memes else []),
        '', 'Крабы (id | что нарисовано | когда ставить):',
        *[f"{e['id']} | {e['pic']} | {e['use']}" for e in crabs],
        *meme_list,
        '', 'Пост:', ''.join(numbered), '',
        'Верни JSON: picks — по одному на каждую метку: n — номер метки, id — из списка, why — пара слов почему.'])


def dress_emoji(post, text):
    """Owner 01.12 «краб с мемами», then «подбирать нормально не можешь — посмотри, какие чаще всего в Рофлах и Нейродвиже;
    с крабом всё ок»: each emoji gets a Claude crab by its meaning or one of Нейродвиж's own frequent meme faces, picked
    by his own lines as examples; at least one crab a post. Words stay; a chosen emoji's character becomes the palette's
    own (what a reader sees if Telegram drops the animated one). Sets post['tg_emoji'] = {text, ids, why}; returns the text."""
    pal = palette()
    marks = list(ch._EMOJI.finditer(text or ''))
    if not pal or not marks or not hset().get('animated_emoji'):
        post.pop('tg_emoji', None)
        return text
    by_id = {e['id']: e for e in pal}
    recent = sorted({i for p in _recent_hot(post)[-4:] for i in ((p.get('tg_emoji') or {}).get('ids') or [])
                     if i and (by_id.get(i) or {}).get('kind') == 'crab'})
    for again in (False, True):
        prompt = _dress_prompt(text, marks, pal, recent, again)
        if hset().get('writer') == 'claude':
            answer = _claude_json(prompt + '\n\nОтветь только JSON без пояснений: {"picks": [{"n": 1, "id": "...", '
                                  '"why": "..."}]}', post)
        else:
            answer = ai.ask(prompt, schema=DRESS_SCHEMA, tag='channel-hot-dress')
        chosen, why = {}, {}
        for pk in answer.get('picks') or []:
            n, cid = int(pk.get('n') or 0), str(pk.get('id') or '')
            if 1 <= n <= len(marks) and cid in by_id and cid not in chosen.values() and n not in chosen:
                chosen[n], why[n] = cid, str(pk.get('why') or '')[:80]
        if any(by_id[c]['kind'] == 'crab' for c in chosen.values()):
            break
    out, ids, last = [], [], 0
    for k, m in enumerate(marks, 1):
        cid = chosen.get(k)
        end = m.end() + (1 if cid and text[m.end():m.end() + 1] == '\ufe0f' else 0)
        out.append(text[last:m.start()] + (by_id[cid]['alt'] if cid else m.group()))
        ids.append(cid)
        last = end
    out.append(text[last:])
    new = ''.join(out)
    post['tg_emoji'] = {'text': new, 'ids': ids,
                        'why': [f"{by_id[c]['kind']} {by_id[c]['pack']}#{by_id[c]['n']} {by_id[c]['pic']} — {why.get(k, '')}"
                                if c else None for k, c in enumerate(ids, 1)]}
    return new


def dress_safe(post, text):
    try:
        return dress_emoji(post, text)
    except Exception as exc:  # noqa: BLE001 — plain emoji are a fine fallback
        post.pop('tg_emoji', None)
        post.setdefault('author_errors', []).append(f'эмодзи: {str(exc)[:160]}')
        return text


def _claude_json(prompt, post, images=()):
    answer = ch.ask_claude(prompt, post['id'], images=images)
    m = re.search(r'\{.*\}', answer, re.S)
    if not m:
        raise RuntimeError('Claude ответил не JSON: ' + answer[:200])
    return json.loads(m.group())


def _prepare_writer_images(post):
    '''For X posts with video/photo (especially short captions & memes), give the writer a visual preview so it sees the actual frame.'''
    story = post.get('story') or {}
    xs = story.get('x') or []
    if not xs:
        return []
    combined_len = sum(len(x.get('text') or '') + len(x.get('quote_text') or '') for x in xs)
    if combined_len >= 320 and story.get('kind') != 'fun' and not story.get('repost'):
        return []
    folder = ch.post_dir(post['id'])
    out = folder / 'x-preview.jpg'
    tmp_vid = folder / 'x-preview.mp4'
    tmp_src = folder / 'x-preview.src'
    out.unlink(missing_ok=True)
    try:
        top = sorted(xs, key=lambda r: -int(r.get('likes') or 0))
        vid_url = next((x.get('video') for x in top if x.get('video')), None)
        if vid_url:
            _download(vid_url, tmp_vid, int(hset().get('video_max_mb') or 45) * 1024 * 1024)
            w, _, seconds = _probe(tmp_vid)
            if w and seconds > 0.3:
                step = max(seconds / 4, 0.5)
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(tmp_vid),
                                '-vf', f'fps=1/{step:.2f},scale=480:-2,tile=3x1',
                                '-frames:v', '1', '-q:v', '4', str(out)], capture_output=True, timeout=90, check=True)
        if not out.is_file():
            ph_url = next((u for x in top for u in (x.get('photos') or ([x['photo']] if x.get('photo') else []))), None)
            if ph_url:
                _download(ph_url, tmp_src, 10 * 1024 * 1024)
                _normalize_photo(tmp_src, out, min_w=240, min_h=160)
        if out.is_file():
            if os.geteuid() == 0:
                import grp
                os.chown(out, 0, grp.getgrnam('factory').gr_gid)
                os.chmod(out, 0o640)
            return [out]
    except Exception:  # noqa: BLE001 — text-only writing still works
        out.unlink(missing_ok=True)
    finally:
        tmp_vid.unlink(missing_ok=True)
        tmp_src.unlink(missing_ok=True)
    return []


def _crab_block(post):
    crabs = [e for e in palette() if e['kind'] == 'crab']
    recent = sorted({i for p in _recent_hot(post)[-4:] for i in ((p.get('tg_emoji') or {}).get('ids') or []) if i})
    return '\n'.join([
        '## Эмодзи — анимированные крабы Клода',
        'Каждый эмодзи поста станет анимированным крабом Клода (владелец: «краб всегда кайфовый»). Ставь эмодзи там, ' +
        ('где велят правила выше (обычно 2–3: после первой фразы, опционально в середине и в концовке), '
         if (post.get('story') or {}).get('youtube') else
         'где велят правила выше (обычно 2: после первой фразы и в концовке), ') +
        'и к каждому выбери краба из списка по тому, '
        'что нарисовано: краб показывает то же чувство или предмет, что фраза перед ним. В текст ставь значок этого краба.',
        '- Два одинаковых краба в посте не ставь.',
        *([f"- Эти крабы стояли в последних постах — бери других, если есть не хуже: {', '.join(recent)}"] if recent else []),
        '', 'Крабы (id | значок | что нарисовано | когда ставить):',
        *[f"{e['id']} | {e['alt']} | {e['pic']} | {e['use']}" for e in crabs],
        '', 'Ответь только JSON без пояснений: {"text": "пост", "emoji": ["id краба к 1-му эмодзи текста", '
            '"id ко 2-му", …]} — id в том порядке, в каком эмодзи стоят в тексте.'])


def _apply_crabs(post, text, ids):
    """Claude's crabs onto its text: the k-th emoji gets the k-th id (a palette crab, not repeated); its character becomes
    the crab's own. Sets post['tg_emoji'] like dress_emoji; returns the text."""
    by_id = {e['id']: e for e in palette() if e['kind'] == 'crab'}
    if not by_id or not hset().get('animated_emoji'):
        post.pop('tg_emoji', None)
        return text
    out, chosen, used, last = [], [], set(), 0
    for k, m in enumerate(ch._EMOJI.finditer(text)):
        cid = str(ids[k]) if k < len(ids) and ids[k] else ''
        e = by_id.get(cid) if cid not in used else None
        end = m.end() + (1 if e and text[m.end():m.end() + 1] == '\ufe0f' else 0)
        out.append(text[last:m.start()] + (e['alt'] if e else m.group()))
        chosen.append(cid if e else None)
        used.add(cid)
        last = end
    out.append(text[last:])
    new = ''.join(out)
    post['tg_emoji'] = {'text': new, 'ids': chosen,
                        'why': [f"crab #{by_id[c]['n']} {by_id[c]['pic']}" if c else None for c in chosen]}
    return new


def claude_write(post, runs):
    """Owner 01.12: «просто Claude делает один раз текст и сам выбирает эмодзи». One call: the post and its crabs.
    Program checks (length, links and numbers only from the materials, jargon, hedges) — a hard problem goes back to
    Claude once; the emoji count alone never does."""
    soft = lambda found: [x for x in found if not x.startswith('Эмодзи мало')]  # noqa: E731
    w_imgs = _prepare_writer_images(post)
    try:
        answer = _claude_json(_author_prompt(post, runs, single=True, has_images=bool(w_imgs)) + '\n\n' + _crab_block(post),
                              post, images=w_imgs)
        text, ids = str(answer.get('text') or '').strip(), list(answer.get('emoji') or [])
        first = text
        problems = soft(check(post, runs, {'text': text}))
        if problems:
            answer = _claude_json(_author_prompt(post, runs, fixes=problems, draft={'text': text}, single=True,
                                                 has_images=bool(w_imgs)) + '\n\n' + _crab_block(post), post, images=w_imgs)
            text, ids = str(answer.get('text') or '').strip(), list(answer.get('emoji') or [])
            left = soft(check(post, runs, {'text': text}))
            if left:
                raise RuntimeError('Пост не прошёл проверки: ' + '; '.join(left)[:400])
    finally:
        for img in w_imgs:
            try:
                Path(img).unlink(missing_ok=True)
            except OSError:
                pass
    post['editor'] = {'best': 1, 'author': 'claude', 'why': 'один текст Claude, без редактора',
                      'unclear': [], 'flat': '', 'fixed': problems,
                      'variants': [{'by': 'claude', 'text': first}] + ([{'by': 'claude-fix', 'text': text}] if problems else [])}
    return _apply_crabs(post, text, ids)


def write(post, runs):
    """The text: Claude alone (channel.hot.writer 'claude', default since 01.12) or the old panel ('panel')."""
    if hset().get('writer') == 'claude':
        return claude_write(post, runs)
    return dress_safe(post, write_panel(post, runs))


def write_panel(post, runs):
    """Variants from the authors (GPT, and Claude when channel.hot.authors has it) → the editor picks one blind and names
    what a novice won't get or what is flat → one fix round → program checks (a variant that passes wins over a fix
    that doesn't)."""
    prompt = _author_prompt(post, runs)
    variants, by = [], []
    for author in hset().get('authors') or ['gpt', 'claude']:
        try:
            if author == 'claude':
                got = _claude_variants(prompt, post)[:3]
            else:
                answer = ai.ask(prompt, schema=VARIANTS_SCHEMA, tag='channel-hot-author', model=ch.AUTHOR)
                got = [str(v.get('text') or '').strip() for v in answer.get('variants') or []
                       if str(v.get('text') or '').strip()][:3]
        except Exception as exc:  # noqa: BLE001 — one author down, the other still writes
            post.setdefault('author_errors', []).append(f'{author}: {str(exc)[:160]}')
            got = []
        variants += got
        by += [author] * len(got)
    if not variants:
        raise RuntimeError('Автор не дал ни одного варианта')
    pick_ = ai.ask(_editor_prompt(post, runs, variants), schema=EDITOR_SCHEMA, tag='channel-hot-editor')
    best = min(max(int(pick_.get('best') or 1), 1), len(variants)) - 1
    order = [best] + [i for i in range(len(variants)) if i != best]
    draft = {'text': variants[best]}
    problems = check(post, runs, draft)
    fixes = list(problems)
    if pick_.get('unclear'):
        fixes.append('Новичок не поймёт: ' + ', '.join(pick_['unclear'][:6]) + ' — скажи проще, без этих слов.')
    if (pick_.get('flat') or '').strip():
        fixes.append('Оживи: ' + pick_['flat'].strip()[:300])
    post['editor'] = {'best': best + 1, 'author': by[best], 'why': pick_.get('why'), 'unclear': pick_.get('unclear'),
                      'flat': pick_.get('flat'), 'variants': [{'by': b, 'text': v} for b, v in zip(by, variants)]}
    def emoji_ok(text):  # the emoji count alone never sinks a good text: the emoji pass adds them
        if len(ch._EMOJI.findall(text)) >= 2 or len(text) <= 140:
            return text
        return add_emoji(post, text)
    soft = lambda found: [p for p in found if not p.startswith('Эмодзи мало')]  # noqa: E731
    if fixes:
        second = ai.ask(_author_prompt(post, runs, fixes=fixes, draft=draft), schema=POST_SCHEMA,
                        tag='channel-hot-author-fix', model=ch.AUTHOR)
        if not soft(check(post, runs, second)):
            return emoji_ok(second['text'].strip())
    if not soft(problems):
        return emoji_ok(draft['text'])
    for i in order[1:]:
        if not soft(check(post, runs, {'text': variants[i]})):
            return emoji_ok(variants[i])
    raise RuntimeError('Пост не прошёл проверки: ' + '; '.join(problems)[:400])


# ---------- the visual ----------

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'
X_STATUS = re.compile(r'https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/\w+/status(?:es)?/(\d+)', re.I)
VIDEO_LINK = re.compile(r'https://github\.com/user-attachments/assets/[0-9a-f-]{36}|'
                        r'https?://[^"\'\s<>()\\]+?\.mp4(?:\?[^"\'\s<>()\\]*)?', re.I)
CLEAR_SCHEMA = ch._schema({'verdict': {'type': 'string', 'enum': ['ok', 'bad']}, 'why': STR})
FIND_SCHEMA = ch._schema({'urls': {'type': 'array', 'items': STR}})


BOT_UA = 'AIVideoFactoryChannel/0.1 (Telegram channel picture search; python-urllib)'


TRANSIENT = ('name resolution', 'Не нашёл сайт', 'timed out', 'Connection reset', 'EOF occurred', 'Temporary failure')


def _download(url, path, limit):
    """The file; a passing network error (DNS, reset, timeout) is tried 3 times."""
    import time
    for attempt in range(3):
        try:
            return _download_once(url, path, limit)
        except Exception as exc:  # noqa: BLE001
            if attempt == 2 or not any(t in str(exc) for t in TRANSIENT):
                raise
            time.sleep(4)


def _download_once(url, path, limit):
    host = urllib.parse.urlsplit(url).hostname
    ch._public_host(host)  # never into the factory's own network
    agent = BOT_UA if (host or '').endswith(('wikimedia.org', 'wikipedia.org')) else UA
    request = urllib.request.Request(url, headers={'User-Agent': agent})
    with urllib.request.urlopen(request, timeout=60) as r, open(path, 'wb') as f:
        got = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            got += len(chunk)
            if got > limit:
                raise RuntimeError('файл больше лимита')
            f.write(chunk)


def _probe(path):
    probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'stream=width,height:format=duration', '-of', 'json', str(path)],
                           capture_output=True, text=True, timeout=60)
    info = json.loads(probe.stdout or '{}')
    stream = (info.get('streams') or [{}])[0]
    return int(stream.get('width') or 0), int(stream.get('height') or 0), float((info.get('format') or {}).get('duration') or 0)


def _x_videos(url):
    """The mp4s of a post in X through the open fxtwitter API (best quality first, smaller variants after)."""
    m = X_STATUS.match(url or '')
    if not m:
        return []
    data = json.loads(ch._fetch(f'https://api.fxtwitter.com/status/{m.group(1)}', timeout=30))
    tweet = data.get('tweet') or {}
    out = []
    for t in (tweet, tweet.get('quote') or {}):
        for v in ((t.get('media') or {}).get('videos') or []):
            urls = [v.get('url')] + [x.get('url') for x in sorted(v.get('variants') or v.get('formats') or [],
                                                                    key=lambda x: -(x.get('bitrate') or 0))
                                     if 'mp4' in (x.get('container') or x.get('content_type') or x.get('url') or '')]
            out += [u for u in urls if u and u not in out]
    return out


def _page_videos(url):
    """Videos a page carries: og:video, <video>/<source> mp4, GitHub README attachments and mp4 links."""
    if re.search(r'\.mp4(\?|$)', urllib.parse.urlsplit(url).path + '?', re.I):
        return [url]  # the link is the video itself
    try:
        page = ch._fetch_page(url)
    except Exception:  # noqa: BLE001
        return []
    found = re.findall(r'<meta[^>]+(?:property|name)="og:video(?::secure_url|:url)?"[^>]+content="([^"]+)"', page)
    found += re.findall(r'<(?:video|source)[^>]+src="([^"]+)"', page)
    found += VIDEO_LINK.findall(page)
    out = []
    for u in found:
        u = urllib.parse.urljoin(url, html.unescape(u))
        if re.match(r'https?://', u) and ('.mp4' in u.lower() or 'user-attachments/assets' in u) and u not in out:
            out.append(u)
    return out[:6]


def _find_video_urls(post):
    """No video in the story's own posts: the model searches where the news' video was first shown."""
    story = post['story']
    if 'video_found' in story:
        return story['video_found']
    try:
        answer = _ai('\n'.join([
            'Найди, где выложено видео к этой новости: пост в X (x.com/автор/status/…) официального аккаунта компании, '
            'продукта или автора, где ролик встроен в пост, или страница с роликом (страница продукта, анонс, README).',
            f"Новость: {story['title']}. {story['why']}",
            f"Первоисточник: {story.get('primary_url') or 'нет'}",
            'Ссылки из постов про неё: ' + ' '.join(sorted(
                {u for x in story['tg'] for u in x['links']} | {u for x in (story.get('x') or []) for u in (x.get('links') or [])}
            )[:12]),
            'Проверь поиском, что ссылка существует и что видео там именно про эту новость. Не t.me и не YouTube. '
            'Верни urls — до 3 ссылок, лучшая первой; не нашёл — [].']),
            FIND_SCHEMA, 'channel-hot-video', web=True, pid=post['id'])
        urls = [u.strip() for u in answer.get('urls') or [] if re.match(r'https?://', str(u or '').strip())][:3]
    except Exception:  # noqa: BLE001
        urls = []
    story['video_found'] = urls
    return urls


def _video_sources(post, runs, extra=()):
    """(video url, where it came from), best first: X tweets' direct videos, TG posts, X URLs via fxtwitter, source pages."""
    story = post['story']
    out = [(x['video'], x['url']) for x in sorted(story.get('x') or [], key=lambda r: -int(r.get('likes') or 0)) if x.get('video')]
    out += [(x['video'], x['url']) for x in sorted(story['tg'], key=lambda r: -r['lift_adj']) if x.get('video')]
    pages = ([story.get('video_url') or ''] + [x['url'] for x in (story.get('x') or [])]
             + list(story.get('repost_links') or []) + list(extra)
             + [u for x in story['tg'] for u in x['links']] + runs['links']
             + [g['url'] for g in story['gh']] + [story.get('primary_url') or ''])
    seen = set()
    for u in pages:
        if not u or u in seen or re.match(r'https?://(t\.me|telegram\.me)/', u):
            continue
        seen.add(u)
        if GITHUB_REPO.match(u):
            continue  # 01.12: a README's videos are samples of the output (a podcast with subtitles), not the program
        try:
            found = _x_videos(u) if X_STATUS.match(u) else _page_videos(u) if (
                u in (story.get('video_url'), story.get('primary_url')) or u in extra) else []
        except Exception:  # noqa: BLE001 — one source down, the next one
            found = []
        out += [(v, u) for v in found]
    return out


def _validate_video(post, out, origin):
    cfg = hset()
    folder = ch.post_dir(post['id'])
    width, height, seconds = _probe(out)
    if not width or seconds <= 0.5 or seconds > int(cfg['video_max_seconds']):
        raise RuntimeError('не видео, слишком короткое или длинное')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(min(1.0, seconds / 3)), '-i', str(out), '-frames:v', '1',
                    '-q:v', '3', str(folder / 'cover.jpg')], capture_output=True, timeout=60, check=True)
    strip = folder / 'frames.jpg'
    step = max(seconds / 4, 0.5)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(out), '-vf', f'fps=1/{step:.2f},scale=480:-2,tile=3x1',
                    '-frames:v', '1', '-q:v', '4', str(strip)], capture_output=True, timeout=90, check=True)
    good, why = _judge_clear(post, strip, 'три кадра из видео к посту')
    strip.unlink(missing_ok=True)
    if not good:
        raise RuntimeError('непонятно новичку: ' + why)
    return {'type': 'video', 'file': 'video.mp4', 'from': origin, 'width': width, 'height': height,
            'duration': round(seconds, 1)}


def _try_video(post, src, origin):
    cfg = hset()
    folder = ch.post_dir(post['id'])
    out = folder / 'video.mp4'
    try:
        _download(src, out, int(cfg['video_max_mb']) * 1024 * 1024)
        return _validate_video(post, out, origin)
    except Exception as exc:  # noqa: BLE001
        out.unlink(missing_ok=True)
        post.setdefault('visual_rejects', []).append({'url': origin, 'why': 'видео: ' + str(exc)[:140]})
        return None


def _video(post, runs):
    """The owner 01.12: «по-хорошему надо искать видео — для Hy3D в пабликах несколько раз видел». Telegram's web page
    leaves out a big video, so the story's video is looked for where it was first shown too (X, the repo, the page),
    and, if none of those has it, the model searches for it."""
    tried = set()
    for extra in ((), None):
        sources = _video_sources(post, runs, _find_video_urls(post) if extra is None else ())
        for src, origin in sources:
            if src in tried:
                continue
            tried.add(src)
            media = _try_video(post, src, origin)
            if media:
                return media
            if len(tried) >= 8:
                return None
    return None


def _judge_clear(post, path, what):
    """Owner 01.12 on an English article as the proof: «человеку должно быть всё понятно, а тут обычный человек ничего
    не поймёт». The picture must read at a glance for a novice who has no English."""
    if os.environ.get('NET_CHANNEL_NO_JUDGE'):
        return True, ''
    try:
        if os.geteuid() == 0:  # Codex runs as factory: the file must be readable by its group
            import grp
            os.chown(path, 0, grp.getgrnam('factory').gr_gid)
            os.chmod(path, 0o640)
        answer = _ai('\n'.join([
            'Человек, который не знает английского и только начал пользоваться нейросетями, листает Телеграм и видит пост '
            f'с этой картинкой ({what}). Текст поста:', post.get('text') or post['story']['title'], '',
            'ok — если с первого взгляда понятно, что на картинке, и она цепляет: продукт или его интерфейс крупно, результат '
            'работы (картинка, 3D-модель, кадр из видео), человек из новости, мем, скриншот на '
            'русском, верх страницы GitHub с названием проекта.',
            'bad — голый логотип или название продукта на однотонном или пустом фоне (это заглушка, владелец: «это '
            'заглушка»), стена текста, статья или документ (особенно на английском), таблица или график без понятного смысла, '
            'мелкий непонятный интерфейс, реклама, баннер поверх страницы, ошибка, не по теме поста; чужой водяной знак '
            'или брендинг другого канала или паблика (t.me/…, @канал, логотип паблика, их фирменная плашка-заголовок) — '
            'это чужая картинка, её нельзя; субтитры или надписи на китайском или другом непонятном языке крупно; '
            'кадры из полиции, судов, ЧП, криминальных сводок и фото с заблюренными/замазанными лицами; для кадров видео — '
            'если в ролике нет ни интерфейса программы, ни названия/логотипа продукта из поста, а просто крутится '
            '3D-сцена, мультик или заставка (например, снежный шар, пейзаж, объект), о которых НИЧЕГО не написано в '
            'тексте поста — читатель сам не должен догадываться, при чём тут этот кадр; для мема или скриншота из X — '
            'если вся шутка держится на длинном английском тексте или переписке, которую читатель без английского не '
            'прочтёт, это bad (а визуальная шутка, кадр из видео или 1–5 слов с объяснением в русском тексте поста — ok).',
            'Верни verdict и why — одной короткой фразой по-русски.']),
            CLEAR_SCHEMA, 'channel-hot-clear', images=[path], pid=post['id'])
        return answer.get('verdict') == 'ok', str(answer.get('why') or '')[:200]
    except Exception as exc:  # noqa: BLE001
        return False, f'проверка не ответила: {str(exc)[:120]}'


DOC_LIKE = re.compile(r'/(document|documentation|docs?|api|reference|guide|manual)(/|$|\?)', re.I)


def _shot_urls(post, runs, repo_only=False):
    """Pages for the proof, best first: the repo, the primary source, then the other links; docs last."""
    story = post['story']
    found = [g['url'] for g in story['gh']] + [story.get('primary_url') or ''] + runs['links']  # repo_only keeps repos
    out = []
    for u in found:
        host = (urllib.parse.urlsplit(u).hostname or '').lower()
        if not u or NO_SHOT_HOSTS.search(host) or not (GITHUB_REPO.match(u) or ch.shot_url_ok(u)):
            continue
        if repo_only and not GITHUB_REPO.match(u):
            continue
        if not any(_key(u) == _key(x) for x in out):
            out.append(u)
    out.sort(key=lambda u: bool(DOC_LIKE.search(urllib.parse.urlsplit(u).path)))
    return out[:4]


def _proof(post, runs, repo_only=False):
    """A screenshot of the source in a clean browser frame: a GitHub repo as is (the owner approved its look on 18.11),
    any other page only if a novice gets it at a glance."""
    folder = ch.post_dir(post['id'])
    for url in _shot_urls(post, runs, repo_only):
        shot = ch.take_shot(post, url, judge=False)
        if not shot:
            post.setdefault('shot_rejects', []).append({'url': url, 'why': 'скриншот не снялся'})
            continue
        if not GITHUB_REPO.match(url):
            good, why = _judge_clear(post, shot, 'скриншот страницы-источника')
            if not good:
                shot.unlink(missing_ok=True)
                post.setdefault('shot_rejects', []).append({'url': url, 'why': 'непонятно новичку: ' + why})
                continue
        spec = folder / 'proof.json'
        common.write_json(spec, {'proof': True, 'shot': str(shot),
                                 'host': re.sub(r'^https?://(www\.)?', '', url).rstrip('/')[:90]})
        env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '/var/lib/video-factory/browsers'}
        result = subprocess.run([str(common.FACTORY_PY), '-I', str(Path(ch.__file__).with_name('channel_cover.py')),
                                 str(spec), str(folder / 'cover.jpg')], capture_output=True, text=True, timeout=180, env=env)
        if result.returncode or not (folder / 'cover.jpg').is_file():
            post.setdefault('visual_rejects', []).append({'url': url, 'why': (result.stdout + result.stderr)[-160:]})
            continue
        return {'type': 'photo', 'file': 'cover.jpg', 'from': url}
    return None

def _compose_github_card(post, media, extra):
    """Owner 10.12: GitHub repo screenshot + project art/screenshot in a white Apple-style card at bottom-right.
    Consumes the first clean image from extra so it isn't duplicated as a second photo; falls back cleanly on error."""
    if not media or media.get('type') != 'photo' or not GITHUB_REPO.match(media.get('from') or '') or not extra:
        return media, extra
    folder = ch.post_dir(post['id'])
    shot = folder / 'shot.png'
    card_item = extra[0]
    card_file = folder / (card_item.get('file') or '')
    if not shot.is_file() or not card_file.is_file():
        return media, extra
    spec = folder / 'github_card.json'
    out_tmp = folder / 'cover-apple.jpg'
    common.write_json(spec, {'github_card': True, 'shot': str(shot), 'card': str(card_file)})
    env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '/var/lib/video-factory/browsers'}
    result = subprocess.run([str(common.FACTORY_PY), '-I', str(Path(ch.__file__).with_name('channel_cover.py')),
                             str(spec), str(out_tmp)], capture_output=True, text=True, timeout=180, env=env)
    if result.returncode or not out_tmp.is_file():
        out_tmp.unlink(missing_ok=True)
        post.setdefault('visual_rejects', []).append({'url': card_item.get('from') or '',
                                                      'why': 'apple-card: ' + (result.stdout + result.stderr)[-160:]})
        return media, extra
    out_tmp.replace(folder / 'cover.jpg')
    card_file.unlink(missing_ok=True)
    updated = {**media, 'github_card': True, 'card_from': card_item.get('from') or ''}
    return updated, extra[1:]



def _source_picture(post):
    """The picture of one of the story's posts (X tweets' original photos or TG posts) — if a novice gets it at a glance."""
    folder = ch.post_dir(post['id'])
    story = post['story']
    candidates = []
    for x in sorted(story.get('x') or [], key=lambda r: -int(r.get('likes') or 0)):
        for ph in (x.get('photos') or []):
            candidates.append((ph, x['url']))
    for x in sorted(story['tg'], key=lambda r: -r['lift_adj']):
        u = x.get('photo') or x.get('thumb')
        if u:
            candidates.append((u, x['url']))
    seen = set()
    for url, origin in candidates:
        if not url or url in seen:
            continue
        seen.add(url)
        out = folder / 'cover.jpg'
        raw = out.with_suffix('.src')
        try:
            _download(url, raw, 10 * 1024 * 1024)
            _normalize_photo(raw, out, min_w=420, min_h=240)
            good, why = _judge_clear(post, out, 'картинка из поста-источника')
            if not good:
                raise RuntimeError('непонятно новичку: ' + why)
            return {'type': 'photo', 'file': 'cover.jpg', 'from': origin, 'source_picture': True}
        except Exception as exc:  # noqa: BLE001
            out.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': origin, 'why': 'картинка: ' + str(exc)[:160]})
        finally:
            raw.unlink(missing_ok=True)
        if len(seen) >= 5:
            break
    return None


CARD_SCHEMA = ch._schema({'title': STR, 'queries': {'type': 'array', 'items': STR}})
PHOTO_SCHEMA = ch._schema({'verdict': {'type': 'string', 'enum': ['ok', 'bad']}, 'why': STR})
RU_MONTHS = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября',
             'декабря')
OG_IMAGE = re.compile(r'<meta[^>]+(?:property|name)="(?:og:image(?::url|:secure_url)?|twitter:image(?::src)?)"[^>]+'
                      r'content="([^"]+)"', re.I)


def _og_images(url):
    """The picture a page shares in social networks (og:image / twitter:image) — an article's own news photo."""
    try:
        page = ch._fetch_page(url)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for u in OG_IMAGE.findall(page):
        u = urllib.parse.urljoin(url, html.unescape(u))
        # the Guardian draws its logo over the shared picture and signs the resized link: the original photo instead
        u = re.sub(r'^https://i\.guim\.co\.uk/img/media/([^?]+)\?.*$', r'https://media.guim.co.uk/\1', u)
        if re.match(r'https?://', u) and u not in out:
            out.append(u)
    return out[:2]


def _x_photos(url):
    m = X_STATUS.match(url or '')
    if not m:
        return []
    data = json.loads(ch._fetch(f'https://api.fxtwitter.com/status/{m.group(1)}', timeout=30))
    tweet = data.get('tweet') or {}
    return [p['url'] for p in ((tweet.get('media') or {}).get('photos') or []) if p.get('url')][:2]


def _commons(query):
    """Free photos of Wikimedia Commons (companies, people, products) by the query, 1280 px wide."""
    api = ('https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6&gsrlimit=6&prop=imageinfo'
           '&iiprop=url|size|mime&iiurlwidth=1280&format=json&gsrsearch=' + urllib.parse.quote(query))
    request = urllib.request.Request(api, headers={'User-Agent': BOT_UA})  # Wikimedia refuses browser-like agents
    with urllib.request.urlopen(request, timeout=30) as r:
        data = json.loads(r.read().decode('utf-8'))
    out = []
    for page in sorted(((data.get('query') or {}).get('pages') or {}).values(), key=lambda p: p.get('index', 99)):
        info = (page.get('imageinfo') or [{}])[0]
        if info.get('mime') in ('image/jpeg', 'image/png', 'image/webp') and int(info.get('width') or 0) >= 900:
            out.append(info.get('thumburl') or info.get('url'))
    return [u for u in out if u][:3]


def _judge_photo(post, path, title):
    """The card is «как у двача»: a headline over a real photo. A bare logo or a wall of text is a stub — not wanted."""
    if os.environ.get('NET_CHANNEL_NO_JUDGE'):
        return True, ''
    try:
        if os.geteuid() == 0:
            import grp
            os.chown(path, 0, grp.getgrnam('factory').gr_gid)
            os.chmod(path, 0o640)
        answer = _ai('\n'.join([
            'Это фото для новостной карточки Телеграм-канала: сверху заголовок, под ним фото — как у Двача. Заголовок: '
            f'«{title}». Текст поста: {post.get("text") or post["story"]["title"]}',
            'ok — настоящая фотография или яркая картинка прямо по теме новости: компания, о которой новость (здание, '
            'вывеска, офис, сцена презентации), человек из новости, продукт, его интерфейс или результат работы, событие.',
            'bad — голый логотип на пустом фоне или схема (это заглушка), стена текста, скриншот статьи, график, чужой '
            'водяной знак или брендинг другого паблика, случайная картинка не по теме, мелкое или размытое; вывеска, '
            'здание или логотип другой компании — партнёра или площадки, а не той, чей продукт в новости (новость про '
            'Claude в Google Docs — вывеска Google не годится, владелец: «а с гуглом я бы не взял»); кадры из полиции, '
            'судов, ЧП и фото с заблюренными/замазанными лицами.',
            'Верни verdict и why — одной короткой фразой по-русски.']),
            PHOTO_SCHEMA, 'channel-hot-photo', images=[path], pid=post['id'])
        return answer.get('verdict') == 'ok', str(answer.get('why') or '')[:200]
    except Exception as exc:  # noqa: BLE001
        return False, f'проверка не ответила: {str(exc)[:120]}'


def _card(post, runs):
    """Owner 01.12 on a headline over a blurred page: «это заглушка, а их вообще не должно быть — сравни с тем же двачом».
    So the card is a news card with a real photo: the headline in plain Russian and the date on white with an accent bar,
    the photo below — the article's own picture, a photo of an X post or a free photo of Wikimedia Commons. No real photo
    — no card (the post goes as text)."""
    folder = ch.post_dir(post['id'])
    story = post['story']
    try:
        answer = _ai('\n'.join([
            'Нужна новостная карточка к посту Телеграм-канала про нейросети для обычных людей — как у Двача: жирный '
            'заголовок сверху, под ним настоящее фото по теме.',
            '- title: заголовок карточки, 50–110 знаков, живой и громкий, как новостной заголовок Двача, но простыми '
            'словами — его должен понять человек, который только начал пользоваться нейросетями; без эмодзи и кавычек; '
            'не повторяй первую фразу поста дословно; только факты из поста;',
            '- queries: 2–4 поисковых запроса на английском для Wikimedia Commons, чтобы найти настоящее фото по теме: '
            'человек из новости, офис или вывеска компании, продукт (например «Dario Amodei», «Anthropic office», '
            '«Tencent headquarters»); не логотипы.',
            '', 'Пост:', post.get('text') or story['title']]), CARD_SCHEMA, 'channel-hot-card', pid=post['id'])
    except Exception as exc:  # noqa: BLE001
        post.setdefault('visual_rejects', []).append({'url': '', 'why': f'карточка: {str(exc)[:140]}'})
        return None
    title = str(answer.get('title') or '').strip().strip('«»"')
    if not title:
        return None
    pages = [u for u in [story.get('primary_url') or ''] + runs['links'] if u and not X_STATUS.match(u)
             and not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(u).hostname or '')][:4]
    xs = [u for u in [story.get('video_url') or ''] + [x['url'] for x in (story.get('x') or [])]
          + list(story.get('repost_links') or []) + [link for x in story['tg'] for link in x['links']] + runs['links']
          if X_STATUS.match(u or '')][:4]
    queries = [str(q) for q in answer.get('queries') or []][:4]
    candidates = []
    for fn, args in ((_og_images, pages), (_x_photos, xs), (_commons, queries)):
        for arg in args:
            try:
                candidates += [(u, fn.__name__.strip('_')) for u in fn(arg)]
            except Exception as exc:  # noqa: BLE001
                post.setdefault('visual_rejects', []).append({'url': arg, 'why': f'поиск фото: {str(exc)[:120]}'})
    post['card_queries'] = queries
    seen, tried = set(), 0
    for url, kind in candidates:
        if url in seen or tried >= 7:
            continue
        seen.add(url)
        tried += 1
        ext = re.sub(r'[^a-z]', '', (urllib.parse.urlsplit(url).path.rsplit('.', 1)[-1] or 'jpg').lower())[:4]
        photo = folder / f"card-photo.{ext if ext in ('jpg', 'jpeg', 'png', 'webp') else 'jpg'}"
        try:
            _download(url, photo, 12 * 1024 * 1024)
            width, height, _ = _probe(photo)
            if width < 600 or height < 300:
                raise RuntimeError('фото слишком маленькое')
            good, why = _judge_photo(post, photo, title)
            if not good:
                raise RuntimeError('не годится: ' + why)
        except Exception as exc:  # noqa: BLE001
            photo.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': url, 'why': f'фото ({kind}): ' + str(exc)[:160]})
            continue
        day = common.parse(common.now()).astimezone(common.MSK)
        spec = folder / 'card.json'
        common.write_json(spec, {'news': True, 'title': title, 'photo': str(photo),
                                 'date': f'{day.day} {RU_MONTHS[day.month - 1]} {day.year}'})
        env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '/var/lib/video-factory/browsers'}
        result = subprocess.run([str(common.FACTORY_PY), '-I', str(Path(ch.__file__).with_name('channel_cover.py')),
                                 str(spec), str(folder / 'cover.jpg')], capture_output=True, text=True, timeout=180, env=env)
        if result.returncode or not (folder / 'cover.jpg').is_file():
            post.setdefault('visual_rejects', []).append({'url': url, 'why': (result.stdout + result.stderr)[-160:]})
            return None
        return {'type': 'photo', 'file': 'cover.jpg', 'from': url, 'card': title}
    return None


README_IMG = re.compile(r'<img[^>]+src="([^"]+)"', re.I)
README_SKIP = re.compile(r'shields\.io|badge|trendshift|avatars\.githubusercontent|\.svg(\?|$)|/ad/|sponsor|logo|icon|'
                         r'banner|download-button|star-history|contrib|qr|wechat|discord|avatar|profile_images|crowdin', re.I)
LIVE_HINT = re.compile(r'screen|shot|demo|preview|example|gallery|ui|app|result|before|after|\.gif', re.I)


def _readme_images(repo_url):
    """Pictures of a repo's README in their order, as absolute links (the page is read as a visitor sees it)."""
    page = ch._fetch(repo_url)
    start = page.find('markdown-body')
    out = []
    for src in README_IMG.findall(page[start:start + 600000] if start >= 0 else ''):
        u = urllib.parse.urljoin(repo_url + '/', html.unescape(src))
        if '/blob/' in u:
            u = u.replace('/blob/', '/raw/', 1)
        if README_SKIP.search(u) or u in out:
            continue
        out.append(u)
    return out


IMG_SRC = re.compile(r'<img[^>]+?\s(?:data-src|src)="([^"]+)"', re.I)
IMG_EXT = re.compile(r'\.(png|jpe?g|webp|gif)$', re.I)


def _expand_pictures(link):
    """A direct picture as is; a page → its shared picture and its own pictures in order (logos, icons, avatars out)."""
    if IMG_EXT.search(urllib.parse.urlsplit(link).path):
        return [link]
    try:
        page = ch._fetch_page(link)
    except Exception as exc:  # noqa: BLE001 — a picture without an extension (Google's store screenshots)
        if 'image/' in str(exc):
            return [link]
        raise
    out = []
    for u in OG_IMAGE.findall(page) + IMG_SRC.findall(page):
        u = urllib.parse.urljoin(link, html.unescape(u))
        if re.match(r'https?://', u) and not README_SKIP.search(u) and u not in out:
            out.append(u)
    return out[:8]


def _web_images(post, want, key):
    """Owner 01.12 «вот такие посты без ничего не понятны» / «а тут чисто один гитхаб»: the model searches the web for
    the product's own pictures — its site, the announcement, a store page, a help article with screenshots."""
    story = post['story']
    found = story.setdefault('pictures_found', {})
    if key in found:
        return found[key]
    try:
        answer = _ai('\n'.join([
            f'Найди в интернете картинки к посту Телеграм-канала про нейросети для обычных людей. Нужно: {want}.',
            f"Новость: {story['title']}. {story['why']}",
            f"Первоисточник: {story.get('primary_url') or 'нет'}",
            'Текст поста:', post.get('text') or '', '',
            'Где искать: официальный сайт или блог продукта, анонс компании, страница в магазине (Google Workspace '
            'Marketplace, Chrome Web Store, App Store, Google Play), справка или документация со скриншотами, обзор в СМИ.',
            'Подходит: интерфейс крупно, результат работы, фото продукта или человека из новости; надписи на английском или '
            'русском. Не подходит: логотипы, иконки, аватарки, баннеры, схемы, стена текста, интерфейс на китайском.',
            'Проверь поиском, что ссылка существует и картинка там про этот продукт. Верни urls — до 5 ссылок, лучшая '
            'первой: прямые ссылки на картинки (png, jpg, webp) или страницы, где эти картинки есть; не t.me, не YouTube, '
            'не x.com. Не нашёл — [].']),
            FIND_SCHEMA, 'channel-hot-picture', web=True, pid=post['id'])
    except Exception as exc:  # noqa: BLE001 — not kept: the next try searches again
        post.setdefault('visual_rejects', []).append({'url': '', 'why': f'поиск картинок: {str(exc)[:140]}'})
        return []
    urls = [str(u).strip() for u in answer.get('urls') or [] if re.match(r'https?://', str(u or '').strip())]
    urls = [u for u in urls if not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(u).hostname or '')][:5]
    found[key] = urls
    return urls


def _normalize_photo(raw, out, min_w=560, min_h=300):
    from PIL import Image
    with Image.open(raw) as im:
        im.seek(0)  # a GIF or an animated WebP: its first frame
        if im.width < min_w or im.height < min_h:
            raise RuntimeError('слишком маленькая')
        rgb = im.convert('RGB')
        rgb.thumbnail((1600, 1600))
        rgb.save(out, 'JPEG', quality=90)
    if os.geteuid() == 0:
        import grp
        os.chown(out, 0, grp.getgrnam('factory').gr_gid)
        os.chmod(out, 0o640)


def _repost_video(post):
    folder = ch.post_dir(post['id'])
    for rel in post['story'].get('repost_videos') or []:
        src = folder / Path(rel).name
        if not src.is_file():
            continue
        out = folder / 'video.mp4'
        try:
            shutil.copyfile(src, out)
            return _validate_video(post, out, 'пересланный пост')
        except Exception as exc:  # noqa: BLE001
            out.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': rel, 'why': 'видео: ' + str(exc)[:140]})
    return None


def _repost_photos(post, names=('cover.jpg', 'extra-0.jpg', 'extra-1.jpg')):
    folder = ch.post_dir(post['id'])
    passed = []
    for rel in post['story'].get('repost_photos') or []:
        if len(passed) >= len(names):
            break
        src = folder / Path(rel).name
        if not src.is_file():
            continue
        target = folder / names[len(passed)]
        try:
            _normalize_photo(src, target, min_w=400, min_h=240)
            good, why = _judge_clear(post, target, 'картинка из пересланного поста')
            if not good:
                raise RuntimeError('непонятно новичку: ' + why)
            passed.append({'type': 'photo', 'file': target.name, 'from': 'repost'})
        except Exception as exc:  # noqa: BLE001
            target.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': rel, 'why': 'картинка: ' + str(exc)[:140]})
    return passed


def _repost_video_thumb(post):
    """When a forwarded video >20 MB could not be downloaded or found online: grab its frame from t.me/s or Bot API thumb."""
    folder = ch.post_dir(post['id'])
    story = post['story']
    tg_url = (story.get('repost_tg_url') or '').strip()
    m = re.match(r'^https?://(?:t\.me|telegram\.me)/([A-Za-z0-9_]+)/(\d+)$', tg_url, re.I)
    if m:
        name, num = m.group(1), m.group(2)
        try:
            page = _Feed()
            page.feed(ch._fetch(f'https://t.me/s/{urllib.parse.quote(name)}?before={int(num) + 1}'))
            hit = next((y for y in page.items if y['post'].lower() == f'{name}/{num}'.lower()), None)
            turl = (hit or {}).get('thumb') or (hit or {}).get('photo')
            if turl:
                out = folder / 'cover.jpg'
                raw = out.with_suffix('.src')
                try:
                    _download(turl, raw, 8 * 1024 * 1024)
                    _normalize_photo(raw, out, min_w=240, min_h=100)
                    good, why = _judge_clear(post, out, 'стоп-кадр видео из пересланного поста')
                    if not good:
                        raise RuntimeError('непонятно новичку: ' + why)
                    return {'type': 'photo', 'file': 'cover.jpg', 'from': tg_url, 'video_thumb': True}
                finally:
                    raw.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            (folder / 'cover.jpg').unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': tg_url, 'why': 'кадр видео: ' + str(exc)[:140]})
    for rel in story.get('repost_vthumbs') or []:
        src_p = folder / Path(rel).name
        if not src_p.is_file():
            continue
        out = folder / 'cover.jpg'
        try:
            _normalize_photo(src_p, out, min_w=240, min_h=100)
            good, why = _judge_clear(post, out, 'превью видео из пересланного поста')
            if not good:
                raise RuntimeError('непонятно новичку: ' + why)
            return {'type': 'photo', 'file': 'cover.jpg', 'from': 'repost', 'video_thumb': True}
        except Exception as exc:  # noqa: BLE001
            out.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': rel, 'why': 'превью: ' + str(exc)[:140]})
    return None


def _repost_media(post):
    """Media attached to a forwarded post: keep/validate clean video or up to 3 photos; fall back if rejected."""
    vid = _repost_video(post)
    if vid:
        return vid, []
    photos = _repost_photos(post)
    if photos:
        return photos[0], photos[1:]
    return None, []


def _take_pictures(post, links, names, what, tries=6, by_name=False, pages=True, skip=()):
    """Pictures by their links as JPEG files `names` (in the post's folder, in order), each one a novice gets at a glance.
    A page link gives its pictures (pages=True). by_name: the judge down — README screenshots by their file name."""
    from PIL import Image
    folder = ch.post_dir(post['id'])
    found, tried, judge_down, seen = [], 0, False, set(skip)
    for link in links:
        try:
            pictures = _expand_pictures(link) if pages else [link]
        except Exception as exc:  # noqa: BLE001
            post.setdefault('visual_rejects', []).append({'url': link, 'why': f'страница: {str(exc)[:120]}'})
            continue
        for url in pictures:
            if len(found) >= len(names) or tried >= tries:
                return found
            if url in seen:
                continue
            seen.add(url)
            tried += 1
            out = folder / names[len(found)]
            raw = out.with_suffix('.src')
            try:
                _download(url, raw, 12 * 1024 * 1024)
                _normalize_photo(raw, out, min_w=560, min_h=300)
                if judge_down:
                    good, why = by_name and bool(LIVE_HINT.search(url)), 'проверка не ответила'
                else:
                    good, why = _judge_clear(post, out, what)
                    if not good and why.startswith('проверка не ответила'):
                        judge_down = True
                        good = by_name and bool(LIVE_HINT.search(url))
                if not good:
                    raise RuntimeError('непонятно новичку: ' + why)
                found.append({'type': 'photo', 'file': out.name, 'from': url})
            except Exception as exc:  # noqa: BLE001
                out.unlink(missing_ok=True)
                post.setdefault('visual_rejects', []).append({'url': url, 'why': f'{what[:40]}: ' + str(exc)[:140]})
            finally:
                raw.unlink(missing_ok=True)
    return found


def _live_examples(post, runs, limit=2, skip=()):
    """Owner 01.12 «прикреплять ещё 1–2 примера каких-нибудь живых»: screenshots or demo frames from the find's README,
    as JPEG files extra-<k>.jpg, each one a novice gets at a glance; README has none (a Chinese interface, avatars) —
    the product's pictures from the web («а тут чисто один гитхаб»)."""
    folder = ch.post_dir(post['id'])
    for old in folder.glob('extra-*'):
        old.unlink(missing_ok=True)
    story = post['story']
    repos = [g['url'] for g in story['gh']] + [u for u in [story.get('primary_url') or ''] + runs['links'] if GITHUB_REPO.match(u)]
    seen, readme = set(), []
    for repo in repos:
        m = GITHUB_REPO.match(repo)
        key = f'{m.group(1)}/{m.group(2)}'.lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            readme += [u for u in _readme_images(f'https://github.com/{m.group(1)}/{m.group(2)}') if u not in readme]
        except Exception as exc:  # noqa: BLE001
            post.setdefault('visual_rejects', []).append({'url': repo, 'why': f'README: {str(exc)[:120]}'})
    readme.sort(key=lambda u: not LIVE_HINT.search(u))  # screenshots and demos first, README order kept within
    names = [f'extra-{k}.jpg' for k in range(limit)]
    found = _take_pictures(post, readme, names, 'пример работы программы из её описания на GitHub', by_name=True,
                           pages=False, skip=skip)
    if len(found) < limit:
        web = _web_images(post, 'живые примеры работы: скриншоты интерфейса крупно или результат работы программы',
                          'examples')
        found += _take_pictures(post, web, names[len(found):], 'пример работы программы из интернета',
                                skip=set(skip) | set(readme) | {f['from'] for f in found})
    return found


def _web_cover(post, runs):
    """Nothing in the story's posts and no real photo for a card: the product's own picture from the web (its site, the
    announcement, a store page) — the interface or the result, judged like any cover. Owner 01.12: a post as text only —
    «такие посты без ничего не понятны»."""
    links = _web_images(post, 'главная картинка поста: интерфейс продукта крупно или результат его работы; для новости '
                              'про людей или компанию — их настоящее фото', 'cover')
    got = _take_pictures(post, links, ['cover.jpg'], 'картинка по теме поста из интернета')
    return dict(got[0], web=True) if got else None



YT_X_QUERIES_SCHEMA = ch._schema({'queries': {'type': 'array', 'items': STR}})
_CJK_RE = re.compile(r'[\u4e00-\u9fff\u3040-\u30ff]')


def _yt_x_queries(post, runs):
    """Build 2-3 crisp English X search queries for finding demo videos/photos of the tools/topics in a YouTube post."""
    story = post['story']
    plan = story.get('yt_plan') or {}
    saved = [str(q).strip() for q in (plan.get('x_queries') or []) if str(q).strip()]
    if saved:
        return saved[:3]
    try:
        ans = _ai('\n'.join([
            'Придумай 3 коротких точных поисковых запроса для X (Twitter) на английском, чтобы найти НАГЛЯДНОЕ ДЕМО-ВИДЕО '
            'или скриншоты по теме этого поста (названия главных инструментов, моделей или GitHub-репозиториев из поста).',
            'Правила запросов:',
            '- НЕ добавляй filter:native_video, filter:images, -filter:retweets, since: — программа добавит фильтры сама.',
            '- Запрос 1 — самый точный по главному инструменту/репозиторию (например: "Lemo Opuscar" OR "lemo-opuscar").',
            '- Запрос 2 — по второму главному инструменту (например: ("blender mcp" OR "mcp-for-blender") Claude).',
            '- Запрос 3 — чуть шире по теме результата (например: "Claude Code" (Blender OR animation OR 3D)).',
            '', 'Тема:', story.get('title') or '',
            'Ссылки из поста:', '\n'.join(runs.get('links') or []) or 'нет',
            '', 'Текст поста:', (post.get('text') or '')[:1400],
        ]), YT_X_QUERIES_SCHEMA, 'channel-yt-x-queries', pid=post['id'])
        queries = [str(q).strip() for q in (ans.get('queries') or []) if str(q).strip()][:3]
    except Exception:  # noqa: BLE001
        queries = []
    if queries:
        plan['x_queries'] = queries
        story['yt_plan'] = plan
    return queries


def _search_x_media(queries, kind='video', count=8):
    """Search X via bird-search.mjs for native demo videos or photos; returns [(media_url, tweet_url, likes, is_cjk)]."""
    cfg = hset()
    cpath = Path(str(cfg.get('x_cookies_file') or '/var/lib/video-factory/network-secrets/x-cookies.json'))
    if not cpath.is_file() or not X_SEARCH_MJS.is_file():
        return []
    try:
        creds = json.loads(cpath.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    auth_token = str(creds.get('auth_token') or '').strip()
    ct0 = str(creds.get('ct0') or '').strip()
    if not auth_token or not ct0:
        return []
    env = {
        'PATH': os.environ.get('PATH', '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'),
        'HOME': os.environ.get('HOME', '/root'),
        'LANG': 'C.UTF-8',
        'AUTH_TOKEN': auth_token,
        'CT0': ct0,
        'LAST30DAYS_DISABLE_BROWSER_COOKIES': '1',
    }
    media_filter = 'filter:native_video' if kind == 'video' else 'filter:images'
    found, seen_media = [], set()
    for idx, raw_q in enumerate(list(queries or [])[:3]):
        q = re.sub(r'\b-?filter:\S+|\bsince:\S+', ' ', str(raw_q or '')).strip()
        if not q:
            continue
        full_q = f'{q} {media_filter} -filter:retweets -filter:replies'
        if idx > 0:
            time.sleep(1.2)
        try:
            r = subprocess.run(['node', str(X_SEARCH_MJS), full_q, '--count', str(count), '--json'],
                               env=env, capture_output=True, text=True, timeout=45)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0:
            continue
        try:
            payload = json.loads(r.stdout or '[]')
        except ValueError:
            continue
        rows = payload if isinstance(payload, list) else (payload.get('items') or payload.get('tweets') or [])
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            vid, photos, _, _ = _extract_x_media(raw.get('media') or [])
            author = ((raw.get('author') or {}).get('username') or '').strip()
            tid = str(raw.get('id') or '').strip()
            t_url = f'https://x.com/{author}/status/{tid}' if author and tid else 'https://x.com'
            likes = int(raw.get('likeCount') or 0)
            txt = str(raw.get('text') or '')
            cjk = len(_CJK_RE.findall(txt)) >= 6
            urls = [vid] if (kind == 'video' and vid) else (photos[:2] if kind == 'photo' else [])
            for mu in urls:
                if mu and mu not in seen_media:
                    seen_media.add(mu)
                    found.append((mu, t_url, likes, cjk))
    # Prefer non-CJK tweets (less chance of Chinese hardcoded captions) and higher likes first
    found.sort(key=lambda row: (row[3], -row[2]))
    return found


YT_VID_PICK_SCHEMA = ch._schema({'best': INT, 'why': STR})


def _build_video_comparison_sheet(cands, out_path):
    """Stack 3-frame preview strips of up to 6 candidate videos vertically with clear numbered labels."""
    if not cands:
        return None
    out_path = Path(out_path)
    out_path.unlink(missing_ok=True)
    rows_meta = [{'strip': str(c['strip']), 'label': c['label']} for c in cands]
    script = r"""
import json, sys
from PIL import Image, ImageDraw, ImageFont

items = json.loads(sys.argv[1])
out_path = sys.argv[2]
imgs = [Image.open(it['strip']).convert('RGB') for it in items]
target_w = 1140
pad = 12
header_h = 34
scaled = []
for im in imgs:
    h = max(120, int(round(im.height * (target_w / max(im.width, 1)))))
    scaled.append(im.resize((target_w, h), Image.Resampling.LANCZOS))
total_h = pad + sum(im.height + header_h + pad for im in scaled)
canvas = Image.new('RGB', (target_w + 2 * pad, total_h), (20, 20, 24))
draw = ImageDraw.Draw(canvas)
try:
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 22)
except Exception:
    font = ImageFont.load_default()
y = pad
for it, im in zip(items, scaled):
    draw.rectangle([pad, y, pad + target_w, y + header_h], fill=(255, 90, 31))
    draw.text((pad + 10, y + 4), it['label'][:95], fill=(255, 255, 255), font=font)
    y += header_h
    canvas.paste(im, (pad, y))
    y += im.height + pad
canvas.save(out_path, 'JPEG', quality=86)
"""
    res = subprocess.run(
        [str(common.FACTORY_PY), '-c', script, json.dumps(rows_meta, ensure_ascii=False), str(out_path)],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
    )
    if res.returncode == 0 and out_path.is_file():
        if os.geteuid() == 0:
            import grp
            os.chown(out_path, 0, grp.getgrnam('factory').gr_gid)
            os.chmod(out_path, 0o640)
        return out_path
    return None


def _choose_best_net_video(post, sheet_path, cands):
    """Compare up to 6 candidate demo videos side-by-side in one vision call and pick the most scroll-stopping one."""
    if os.environ.get('NET_CHANNEL_NO_JUDGE'):
        return 1, 'no-judge'
    desc_lines = [f"{i}. {c['label']} — {c.get('caption') or ''}" for i, c in enumerate(cands, 1)]
    try:
        ans = _ai('\n'.join([
            f'На картинке сверху вниз показаны {len(cands)} видео-кандидата (по 3 кадра из каждого, с оранжевой шапкой 1..{len(cands)}) '
            'для прикладного поста Телеграм-канала про нейросети.',
            'Текст поста:', (post.get('text') or post['story']['title'])[:1400], '',
            'Список кандидатов:', *desc_lines, '',
            'Твоя задача — выбрать ОДНО САМОЕ ЗРЕЛИЩНОЕ, КРАСИВОЕ И ЦЕПЛЯЮЩЕЕ видео, от которого читатель в Телеграме '
            'остановит скролл и захочет прочитать пост!',
            'Критерии выбора:',
            '- Высший приоритет — «ВАУ»-визуал по теме поста: сочная 3D-графика, киношная/динамичная анимация, '
            'впечатляющий результат работы нейросети, красивый живой интерфейс или сравнение «до/после».',
            '- Избегай и НЕ выбирай скучные варианты, если есть зрелищнее: сухие чёрно-белые слайды/типографику, '
            'голый текст на белом фоне, статичные таблицы, однообразный экран кода.',
            '- ЖЁСТКО ЗАПРЕЩЕНО выбирать (брак): «говорящую голову» блогера на камеру / интервью / подкаст; '
            'крупные китайские/иероглифические надписи или субтитры; чужой водяной знак или брендинг паблика '
            '(t.me/..., @канал); рекламу; видео явно не про тему поста.',
            f'- Верни JSON: best — номер победителя от 1 до {len(cands)} (или 0, если ВСЕ кандидаты скучные/брак) '
            'и why — короткой фразой по-русски, почему именно это видео самое сильное.',
        ]), YT_VID_PICK_SCHEMA, 'channel-yt-vidpick', images=[sheet_path], pid=post['id'])
        best = int(ans.get('best') or 0)
        why = str(ans.get('why') or '')[:220]
        if 1 <= best <= len(cands):
            return best, why
        return 0, why
    except Exception as exc:  # noqa: BLE001
        post.setdefault('visual_rejects', []).append({'url': '', 'why': f'отбор видео: {str(exc)[:140]}'})
        return 0, ''


def _prepare_net_video_candidates(post, raw_cands, work_dir, max_keep=6):
    """Download top candidate videos in parallel and make 3-frame preview strips for side-by-side comparison."""
    cfg = hset()
    max_bytes = int(cfg['video_max_mb']) * 1024 * 1024
    max_sec = int(cfg['video_max_seconds'])
    work_dir = Path(work_dir)

    def _prep(pair):
        idx, item = pair
        mp4 = work_dir / f'cand-{idx}.mp4'
        strip = work_dir / f'strip-{idx}.jpg'
        try:
            _download(item['src'], mp4, max_bytes)
            w, h, sec = _probe(mp4)
            if not w or sec < 3.0 or sec > max_sec:
                raise RuntimeError('неверная длина')
            step = max(sec / 4.0, 0.5)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mp4),
                            '-vf', f'fps=1/{step:.2f},scale=380:-2,tile=3x1',
                            '-frames:v', '1', '-q:v', '4', str(strip)],
                           capture_output=True, timeout=75, check=True)
            if not strip.is_file() or strip.stat().st_size < 4000:
                raise RuntimeError('пустой кадр')
            return {
                **item, 'mp4': mp4, 'strip': strip,
                'width': w, 'height': h, 'duration': round(sec, 1),
            }
        except Exception as exc:  # noqa: BLE001
            mp4.unlink(missing_ok=True)
            strip.unlink(missing_ok=True)
            post.setdefault('visual_rejects', []).append({'url': item['origin'], 'why': f'кандидат видео: {str(exc)[:120]}'})
            return None

    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        ready = [r for r in pool.map(_prep, enumerate(raw_cands[:max_keep + 2])) if r]
    for k, c in enumerate(ready[:max_keep], 1):
        likes_s = f" · ♥{c['likes']}" if c.get('likes') else ''
        c['label'] = f"#{k} ({c['tag']}{likes_s} · {c['duration']:.0f}с · {c['width']}x{c['height']})"
    return ready[:max_keep]


def _visual_youtube(post, runs):
    """Find the MOST EYE-CATCHING demo video or clean photo FROM THE WEB (viral X demos + GitHub/site, side-by-side).

    Owner 07.12: never clip YouTube itself (no author face/voice); compare multiple network videos and pick the most
    visually impressive one instead of settling for the first dry README clip.
    """
    import tempfile

    folder = ch.post_dir(post['id'])
    story = post['story']
    repo = bool(story.get('gh')) or any(GITHUB_REPO.match(u or '') for u in runs.get('links') or [])
    x_queries = _yt_x_queries(post, runs)
    media, extra = None, []

    # Collect diverse candidate pool: viral X videos FIRST (up to 4) + description/GitHub demos (up to 2)
    pool_raw, seen_src = [], set()

    def _add(src, origin, tag, likes=0, caption=''):
        if src and src not in seen_src:
            seen_src.add(src)
            pool_raw.append({'src': src, 'origin': origin, 'tag': tag, 'likes': int(likes or 0),
                             'caption': re.sub(r'\s+', ' ', str(caption or '')).strip()[:120]})

    # 1. Explicit X posts from description
    for x in (story.get('x') or []):
        if x.get('video'):
            _add(x['video'], x['url'], 'X-описание', x.get('likes') or 0, x.get('text') or '')

    # 2. Live search on X (viral demo videos ranked by non-CJK + likes)
    if x_queries:
        for mu, t_url, likes, _ in _search_x_media(x_queries, kind='video', count=8)[:5]:
            _add(mu, t_url, 'X', likes)

    # 3. Official demo videos on pages & GitHub READMEs from description (up to 2 so X viral demos aren't drowned out)
    gh_added = 0
    for u in list(runs.get('links') or [])[:6]:
        if gh_added >= 2:
            break
        if X_STATUS.match(u):
            try:
                for vu in _x_videos(u)[:1]:
                    _add(vu, u, 'X')
            except Exception:  # noqa: BLE001
                pass
        elif not NO_SHOT_HOSTS.search(urllib.parse.urlsplit(u).hostname or ''):
            for vu in _page_videos(u)[:2]:
                if gh_added >= 2:
                    break
                host = re.sub(r'^www\.', '', urllib.parse.urlsplit(u).hostname or 'сайт')
                _add(vu, u, host)
                gh_added += 1

    # 4. If pool is thin (<2), supplement via web search (_find_video_urls, excluding YouTube/t.me)
    if len(pool_raw) < 2:
        story.pop('video_found', None)
        for found_url in _find_video_urls(post):
            if re.search(r'youtube\.com|youtu\.be|t\.me', found_url, re.I):
                continue
            vids = _x_videos(found_url) if X_STATUS.match(found_url) else _page_videos(found_url)
            for vu in vids[:2]:
                _add(vu, found_url, 'web')

    # Tournament compare up to 6 candidates side-by-side and pick the most visually impressive one
    if pool_raw:
        with tempfile.TemporaryDirectory(prefix='yt-vidcmp-', dir=folder) as tmp:
            ready = _prepare_net_video_candidates(post, pool_raw, tmp, max_keep=6)
            if ready:
                sheet = _build_video_comparison_sheet(ready, Path(tmp) / 'cmp.jpg')
                if sheet:
                    best_idx, why = _choose_best_net_video(post, sheet, ready)
                    post['yt_video_pick'] = {
                        'picked': best_idx, 'why': why,
                        'candidates': [c['label'] + ' ' + c['origin'] for c in ready],
                    }
                    if best_idx:
                        win = ready[best_idx - 1]
                        out_mp4 = folder / 'video.mp4'
                        shutil.copy2(win['mp4'], out_mp4)
                        subprocess.run(
                            ['ffmpeg', '-v', 'error', '-y', '-ss', f"{min(1.5, win['duration'] / 3):.2f}",
                             '-i', str(out_mp4), '-frames:v', '1', '-q:v', '3', str(folder / 'cover.jpg')],
                            capture_output=True, timeout=60, check=True,
                        )
                        media = {
                            'type': 'video', 'file': 'video.mp4', 'from': win['origin'],
                            'width': win['width'], 'height': win['height'], 'duration': win['duration'],
                            'net_video': True, 'x_likes': win.get('likes') or 0, 'pick_why': why,
                        }

    # 5. If no eye-catching video passed: clean photos/screenshots FROM THE WEB (1-3 photos)
    if not media:
        if repo:
            media = _proof(post, runs, repo_only=True)
            if media:
                try:
                    extra = _live_examples(post, runs, limit=1, skip={media['from']})
                except Exception as exc:  # noqa: BLE001
                    post.setdefault('visual_rejects', []).append({'url': '', 'why': f'примеры: {str(exc)[:140]}'})
                if extra:
                    media, extra = _compose_github_card(post, media, extra)

        if not media and x_queries:
            x_photos = _search_x_media(x_queries, kind='photo', count=8)[:8]
            picked = []
            for ph_url, origin, _, _ in x_photos:
                if len(picked) >= 3:
                    break
                fname = 'cover.jpg' if not picked else f'extra-{len(picked) - 1}.jpg'
                out_p = folder / fname
                raw_p = out_p.with_suffix('.src')
                try:
                    _download(ph_url, raw_p, 12 * 1024 * 1024)
                    _normalize_photo(raw_p, out_p, min_w=520, min_h=280)
                    good, why = _judge_clear(post, out_p, 'картинка из X по теме поста')
                    if not good:
                        raise RuntimeError('не подошла: ' + why)
                    picked.append({'type': 'photo', 'file': fname, 'from': origin})
                except Exception as exc:  # noqa: BLE001
                    out_p.unlink(missing_ok=True)
                    post.setdefault('visual_rejects', []).append({'url': origin, 'why': f'фото X: {str(exc)[:140]}'})
                finally:
                    raw_p.unlink(missing_ok=True)
            if picked:
                media, extra = picked[0], picked[1:]

        if not media:
            media = _web_cover(post, runs) or _proof(post, runs) or _card(post, runs)

    if os.geteuid() == 0:
        import grp
        gid = grp.getgrnam('factory').gr_gid
        for fpath in ([folder / n for n in ('video.mp4', 'cover.jpg')] + list(folder.glob('extra-*'))):
            if fpath.is_file():
                os.chown(fpath, 0, gid)
                os.chmod(fpath, 0o640)
    post['media'] = media
    post['media_extra'] = extra
    post['has_cover'] = bool(media)
    post['shot_url'] = media['from'] if media and media['type'] == 'photo' else None
    return media

def visual(post, runs):
    """A video first; then a repo's GitHub page; then a picture of the story's posts; then a news card with a real
    photo (как у двача); then the product's picture from the web; then a source page a novice gets. None — the post is
    not ready (owner 01.12: «такие посты без ничего не понятны»); never a stub."""
    folder = ch.post_dir(post['id'])
    for path in ([folder / n for n in ('video.mp4', 'cover.jpg', 'shot.png')]
                 + list(folder.glob('card-photo.*')) + list(folder.glob('extra-*'))):
        path.unlink(missing_ok=True)
    post['visual_rejects'], post['shot_rejects'] = [], []
    if (post.get('story') or {}).get('youtube'):
        return _visual_youtube(post, runs)
    repo = post['story']['gh'] or any(GITHUB_REPO.match(u or '') for u in [post['story'].get('primary_url')] + runs['links'])
    is_repost = bool(post['story'].get('repost'))
    if is_repost and repo:
        # Owner 04.12: when forwarding/sending a GitHub repo, capture its GitHub page first (after any clean attached video)
        media = _repost_video(post)
        preset_extra = []
        if not media:
            media = _proof(post, runs, repo_only=True)
            if not media:
                photos = _repost_photos(post)
                media, preset_extra = (photos[0], photos[1:]) if photos else (None, [])
    else:
        media, preset_extra = _repost_media(post) if is_repost else (None, [])
    if not media:
        media = _video(post, runs)
        if not media and repo:  # 01.12 Patchy: a repo from the channels' posts is a repo too — its GitHub page, not a logo
            media = _proof(post, runs, repo_only=True)
        if is_repost and not media:
            media = _repost_video_thumb(post)
        if post['story'].get('kind') == 'tool':  # a product: its interface tells more than a news card (01.12 Workspace)
            media = media or _source_picture(post) or _web_cover(post, runs) or _card(post, runs) or _proof(post, runs)
        media = media or _source_picture(post) or _card(post, runs) or _web_cover(post, runs) or _proof(post, runs)
    is_gh_cover = bool(media and media['type'] == 'photo' and GITHUB_REPO.match(media.get('from') or ''))
    is_find = post['story'].get('kind') in ('repo', 'tool') or repo
    if is_gh_cover:
        # Owner 10.12: prefer clean project art/screenshot from README/web for the Apple card on top of GitHub,
        # falling back to forwarded photos if README has none. Avoids duplicating the image in an album.
        card_cands = []
        try:
            card_cands = _live_examples(post, runs, limit=1, skip={media['from']})
        except Exception as exc:  # noqa: BLE001
            post.setdefault('visual_rejects', []).append({'url': '', 'why': f'примеры: {str(exc)[:140]}'})
        if card_cands:
            media, preset_extra = _compose_github_card(post, media, card_cands)
        elif is_repost:
            preset_extra = _repost_photos(post, names=('extra-0.jpg', 'extra-1.jpg'))
            if preset_extra:
                media, preset_extra = _compose_github_card(post, media, preset_extra)
    elif media and media['type'] == 'photo' and is_find and not preset_extra and media.get('from') != 'repost':
        try:
            preset_extra = _live_examples(post, runs, skip={media['from']})
        except Exception as exc:  # noqa: BLE001 — the post goes with its one picture
            post.setdefault('visual_rejects', []).append({'url': '', 'why': f'примеры: {str(exc)[:140]}'})
    post['media'] = media
    post['media_extra'] = preset_extra
    post['has_cover'] = bool(media)
    post['shot_url'] = media['from'] if media and media['type'] == 'photo' else None
    return media


def make(post):
    """Material → the text → the visual. Raises if no text passes the checks or no picture a novice gets was found
    (owner 01.12: «такие посты без ничего не понятны») — then the text is kept, the next try looks for the picture."""
    if post.get('picture_wait') and post.get('text') and post.get('runs'):
        runs, text = post['runs'], post['text']
    else:
        runs = material(post)
        text = write(post, runs)
    story = post['story']
    facts = [{'fact': f"@{x['author']}: {x['text'][:100]}", 'source': x['url']} for x in (story.get('x') or [])[:4]]
    facts += [{'fact': f"@{x['channel']}: {x['text'][:100]}", 'source': x['url']} for x in story['tg'][:4]]
    facts += [{'fact': g['desc'][:100] or g['repo'], 'source': g['url']} for g in story['gh'][:2]]
    if story.get('youtube') and story.get('yt_info'):
        yi = story['yt_info']
        facts.insert(0, {'fact': f"YouTube ({yi.get('duration', 0)} с): {yi.get('title') or story['title']}",
                         'source': yi.get('url') or ''})
    if story.get('primary_url'):
        facts.insert(0, {'fact': story['title'], 'source': story['primary_url']})
    post.update(topic=story['title'], angle=story['why'], brief={'facts': facts}, runs=runs, text=text,
                cover_title='', cover_mark='', problems=[])
    visual(post, runs)
    if not post.get('media'):
        post['picture_wait'] = True
        raise RuntimeError('нет понятной картинки — без картинки пост не выпускаю')
    post.pop('picture_wait', None)
    return post


NEWS_KINDS = ('news', 'fun')


def _pool_slots():
    return sorted(str(s) for s in hset().get('slots') or ['12:00', '16:00', '20:00'])


def _waiting():
    """The 👍 pool: passed, ready, not given a slot yet — news first in the order passed, then the finds."""
    out = [p for p in ch.posts() if p.get('rubric') == 'hot' and p.get('pool') and p.get('owner_vote') == 'yes'
           and p.get('state') == 'ready' and not p.get('pool_slot')]
    return sorted(out, key=lambda p: ((p.get('story') or {}).get('kind') not in NEWS_KINDS, p.get('voted_at') or ''))


def _too_old(post, at):
    if (post.get('story') or {}).get('kind') not in NEWS_KINDS:
        return False
    made = common.parse(post.get('made_at') or post.get('created_at'))
    return at - made > dt.timedelta(hours=float(hset().get('pool_news_hours') or 48))


def _used_slots():
    return {p.get('pool_slot') for p in ch.posts() if p.get('rubric') == 'hot' and p.get('pool_slot')}


def _slot_times(now, days=14):
    """The pool's times from now on: today's current one while its hour lasts, then the next ones."""
    first = dt.date.fromisoformat(common.msk_date(now))
    for k in range(days):
        d = first + dt.timedelta(days=k)
        for s in _pool_slots():
            hh, mm = (int(x) for x in s.split(':'))
            at = dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=common.MSK)
            if at + dt.timedelta(hours=1) > now:
                yield at


def pool_forecast(now=None):
    """{post id: the expected time} if nobody votes again."""
    now = now or common.now()
    used, out = _used_slots(), {}
    queue = _waiting()
    for at in _slot_times(now):
        if not queue:
            break
        if common.iso(at) in used:
            continue
        while queue and _too_old(queue[0], at):
            queue.pop(0)
        if queue:
            out[queue.pop(0)['id']] = at
    return out


def pool_pick(now=None):
    """The tick: at 12:00 / 16:00 / 20:00 (within the hour after) the first post of the pool gets the time and goes
    out through publish_due; a news post waiting too long leaves the pool as skipped."""
    now = now or common.now()
    with common.lock('channel-vote', wait=True):
        used = _used_slots()
        for at in _slot_times(now, days=1):
            if at > now or common.iso(at) in used:
                continue
            for post in _waiting():
                if _too_old(post, at):
                    post.update(state='skipped', error='Новость устарела, пока ждала в пуле')
                    post.pop('pool', None)
                    ch._log(post, 'ушёл из пула: новость устарела')
                    ch.save(post)
                    continue
                day = at.astimezone(common.MSK)
                post.update(slot_at=common.iso(at), date=day.date().isoformat(), time=day.strftime('%H:%M'),
                            pool_slot=common.iso(at), scheduled=True)
                ch._log(post, f'из пула: выходит {day:%d.%m} в {day:%H:%M} МСК')
                ch.save(post)
                return post['id']
    return None


def _free_slot(post):
    """The next time of channel.hot.slots (МСК) no other post the owner passed holds, from now on."""
    slots = sorted(str(s) for s in hset().get('slots') or ['12:00', '16:00', '20:00'])
    taken = set()
    for p in ch.posts():
        if p.get('rubric') == 'hot' and p['id'] != post['id'] and p.get('owner_vote') == 'yes' and \
                p.get('state') in ('ready', 'publishing', 'published'):
            try:
                taken.add(common.parse(p['slot_at']))
            except (KeyError, TypeError, ValueError):
                pass
    now = common.now()
    first = dt.date.fromisoformat(common.msk_date())
    for k in range(14):
        d = first + dt.timedelta(days=k)
        for s in slots:
            hh, mm = (int(x) for x in s.split(':'))
            at = dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=common.MSK)
            if at - now >= dt.timedelta(minutes=20) and at not in taken:
                return at
    raise RuntimeError('нет свободного времени на две недели вперёд')


def _vote_log(post, vote):
    """The owner's 👍 / 👎 with the story — what he takes and what not, for the picking later."""
    path = ch.post_dir(post['id']).parent.parent / 'votes.jsonl'
    story = post.get('story') or {}
    line = {'at': common.iso(), 'id': post['id'], 'vote': vote, 'kind': story.get('kind'), 'title': story.get('title'),
            'topic': post.get('topic'), 'media': (post.get('media') or {}).get('type'),
            'extra': len(post.get('media_extra') or []), 'text': (post.get('text') or '')[:400]}
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(line, ensure_ascii=False) + '\n')


def refresh(post):
    """The story's posts read again (a video or picture the first radar didn't keep) — for `hot-remake`."""
    story = post['story']
    for x in story['tg']:
        name, num = x['channel'], x['url'].rsplit('/', 1)[-1]
        try:
            page = _Feed()
            page.feed(ch._fetch(f'https://t.me/s/{urllib.parse.quote(name)}?before={int(num) + 1}'))
            for y in page.items:
                if y['post'].lower() == f'{name}/{num}'.lower():
                    x.update(video=y['video'], photo=y['photo'], thumb=y.get('thumb'), duration=_seconds(y['duration']))
        except Exception:  # noqa: BLE001
            pass
    story.pop('video_found', None)
    return post


# ---------- the rhythm ----------

def due(now=None):
    """Is it time for the next hot post: the channel and hot are on, inside the window, every_hours since the last one,
    fewer than per_day today."""
    cfg, base = hset(), ch.settings()
    if not (base.get('enabled') and cfg.get('enabled')):
        return False
    now = now or common.now()
    hhmm = common.parse(now).astimezone(common.MSK).strftime('%H:%M')
    if not cfg['window'][0] <= hhmm <= cfg['window'][1]:
        return False
    today = common.msk_date(now)
    mine = [p for p in ch.posts() if p.get('rubric') == 'hot']
    if sum(1 for p in mine if p['date'] == today and p['state'] != 'skipped') >= int(cfg['per_day']):
        return False
    if any(p['state'] in ('planned', 'making') for p in mine):
        return False
    last = max((common.parse(p['created_at']) for p in mine if p.get('created_at')), default=None)
    return not last or now - last >= dt.timedelta(hours=float(cfg['every_hours']))


_GH_SKIP = {'topics', 'trending', 'explore', 'orgs', 'users', 'settings', 'marketplace', 'sponsors',
            'features', 'collections', 'events', 'search', 'login', 'signup'}


def _norm_repo(u):
    m = re.match(r'^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)(?:[/?#].*)?$', u, re.I)
    if m and m.group(1).lower() not in _GH_SKIP:
        name = m.group(2).removesuffix('.git')
        if name:
            return f'https://github.com/{m.group(1)}/{name}'
    return u


def repost(payload):
    """Rewrite a post forwarded by the owner, keep/pick visual, save ready, and send DM preview."""
    raw_text = (payload.get('text') or '').strip()
    links = []
    for u in payload.get('links') or []:
        u = _norm_repo(str(u or '').strip().rstrip('.,;:)'))
        if u and re.match(r'https?://', u) and not re.match(r'https?://(t\.me|telegram\.me)/', u, re.I):
            if not any(_key(u) == _key(x) for x in links):
                links.append(u)
    in_photos = [Path(p) for p in (payload.get('photos') or []) if p and Path(p).is_file()]
    in_videos = [Path(v) for v in (payload.get('videos') or []) if v and Path(v).is_file()]
    in_thumbs = [Path(t) for t in (payload.get('thumb_photos') or []) if t and Path(t).is_file()]
    if not raw_text and not links and not in_photos and not in_videos:
        raise RuntimeError('В сообщении нет текста, ссылок и медиа')
    x_posts = []
    for u in list(links):
        if X_STATUS.match(u) and len(x_posts) < 2:
            try:
                tw = _fetch_x_status(u)
                if tw:
                    x_posts.append(tw)
                    for eu in tw.get('links') or []:
                        if not any(_key(eu) == _key(x) for x in links):
                            links.append(eu)
            except Exception:  # noqa: BLE001 — fallback to raw text/links if fxtwitter fails
                pass
    bare_text = re.sub(r'https?://\S+|@[A-Za-z0-9_]+', '', raw_text).strip()
    if any(X_STATUS.match(u) for u in links) and not x_posts and not bare_text and not in_photos and not in_videos:
        raise RuntimeError('Не удалось прочитать пост из X — проверь, что ссылка открытая и рабочая')
    ext_links = [u for u in links if not X_STATUS.match(u)]
    primary = next((u for u in ext_links if GITHUB_REPO.match(u)), '') or (ext_links[0] if ext_links else (links[0] if links else ''))
    src_title = (payload.get('from_title') or '').strip()
    first_line = re.sub(r'\s+', ' ', re.sub(r'https?://\S+|@[A-Za-z0-9_]+', '', raw_text)).strip()[:80]
    if not first_line and x_posts:
        first_line = re.sub(r'\s+', ' ', x_posts[0].get('text') or '').strip()[:80]
    repo_m = GITHUB_REPO.match(primary) if primary else None
    title = first_line or (f'Репозиторий {repo_m.group(1)}/{repo_m.group(2)}' if repo_m else (
        f'Пост из X (@{x_posts[0]["author"]})' if x_posts else (f'Пост из {src_title}' if src_title else 'Пересланный пост')))
    gh = [{'repo': f'{m.group(1)}/{m.group(2)}', 'url': u, 'desc': '', 'stars': 0, 'stars_today': 0, 'lang': ''}
          for u in ext_links[:2] if (m := GITHUB_REPO.match(u))]
    kind = 'repo' if gh else ('tool' if ext_links else 'news')
    video_url = next((x['url'] for x in x_posts if x.get('video')), '')
    story = {
        'title': title,
        'kind': kind,
        'why': 'Переслано владельцем для репоста',
        'primary_url': primary,
        'video_url': video_url,
        'score': 99.0,
        'channels': [],
        'lift': 1.0,
        'stars_today': 0,
        'points': 0,
        'likes': max([int(x.get('likes') or 0) for x in x_posts] or [0]),
        'retweets': max([int(x.get('retweets') or 0) for x in x_posts] or [0]),
        'views': max([int(x.get('views') or 0) for x in x_posts] or [0]),
        'age_h': 0.0,
        'pushed': True,
        'fun': 3,
        'fits': 3,
        'x': x_posts,
        'tg': [],
        'gh': gh,
        'hn': [],
        'keys': sorted({_key(u) for u in links}),
        'at': common.iso(),
        'repost': True,
        'repost_from': src_title,
        'repost_text': raw_text[:4000],
        'repost_tg_url': str(payload.get('source_tg_url') or '').strip(),
        'repost_links': links[:8],
        'repost_photos': [],
        'repost_videos': [],
        'repost_vthumbs': [],
    }
    post = plan_one(story)
    folder = ch.post_dir(post['id'])
    import grp
    gid = grp.getgrnam('factory').gr_gid
    for k, src_v in enumerate(in_videos[:1]):
        dst = folder / f'inbox-video-{k}.mp4'
        shutil.copy2(src_v, dst)
        if os.geteuid() == 0:
            os.chown(dst, 0, gid)
            os.chmod(dst, 0o640)
        story['repost_videos'].append(dst.name)
    for k, src_p in enumerate(in_photos[:3]):
        ext = src_p.suffix if src_p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp') else '.jpg'
        dst = folder / f'inbox-photo-{k}{ext}'
        shutil.copy2(src_p, dst)
        if os.geteuid() == 0:
            os.chown(dst, 0, gid)
            os.chmod(dst, 0o640)
        story['repost_photos'].append(dst.name)
    for k, src_t in enumerate(in_thumbs[:1]):
        dst = folder / f'inbox-vthumb-{k}.jpg'
        shutil.copy2(src_t, dst)
        if os.geteuid() == 0:
            os.chown(dst, 0, gid)
            os.chmod(dst, 0o640)
        story['repost_vthumbs'].append(dst.name)
    ch.save(post)
    with common.lock('channel-make', wait=True):
        post = ch.produce(only=post['id'])
    if post.get('state') != 'ready':
        post.update(state='skipped')
        ch.save(post)
    return post


YT_PLAN_SCHEMA = ch._schema({
    'title': STR,
    'useful_urls': {'type': 'array', 'items': STR},
    'x_queries': {'type': 'array', 'items': STR},
})


def _plan_youtube(info, digest, owner_note):
    """Analyze a YouTube transcript once: clean title, relevant description URLs, and 2-3 X search queries for demos."""
    from network import tg_youtube as yt_mod
    dur = int(info.get('duration') or 0)
    ch_lines = [f"[{yt_mod.fmt_ts(c['start'])}] {c['title']}" for c in (info.get('chapters') or [])[:30]]
    u_lines = [f'- {u}' for u in (info.get('useful_links') or [])] or ['- ссылок нет']
    prompt = '\n'.join([
        'Проанализируй расшифровку YouTube-видео для прикладного поста Телеграм-канала про нейросети.',
        f"Название видео: {info.get('title') or ''}",
        f"Длительность: {dur} с ({yt_mod.fmt_ts(dur)}); язык речи: {info.get('lang') or 'en'}",
        *([f'Пожелание владельца: {owner_note}'] if owner_note else []),
        *(['', 'Главы:', *ch_lines] if ch_lines else []),
        '', 'Ссылки из описания видео:', *u_lines,
        '', 'Расшифровка / выжимка:', digest[:48000],
        '', 'Верни JSON:',
        '- title: короткая прикладная тема поста по-русски (35–85 знаков, без кликбейта и без упоминания ютубера).',
        '- useful_urls: подмножество ссылок СТРОГО из списка выше, которые реально полезны читателю по теме поста '
        '(убери рекламу, спонсоров, курсы и лишний шум; максимум 6 ссылок).',
        '- x_queries: 3 коротких поисковых запроса для X (Twitter) на английском, чтобы найти в сети НАГЛЯДНОЕ '
        'ДЕМО-ВИДЕО или скриншоты главных инструментов/результатов из этого поста. НЕ пиши filter:/since: — программа '
        'подставит их сама. Пример: ["\"Lemo Opuscar\" OR \"lemo-opuscar\"", "(\"blender mcp\" OR \"mcp-for-blender\") Claude", '
        '"\"Claude Code\" (Blender OR animation OR 3D)"].',
    ])
    pid = 'yt-' + (info.get('video_id') or 'plan')
    ans = _ai(prompt, YT_PLAN_SCHEMA, 'channel-yt-plan', pid=pid)
    allowed_set = {u.lower().rstrip('/'): u for u in (info.get('useful_links') or [])}
    clean_urls = []
    for u in (ans.get('useful_urls') or []):
        k = str(u or '').strip().lower().rstrip('/')
        if k in allowed_set and allowed_set[k] not in clean_urls:
            clean_urls.append(allowed_set[k])
    if not clean_urls and info.get('useful_links'):
        clean_urls = list(info['useful_links'])[:6]
    x_queries = [str(q).strip() for q in (ans.get('x_queries') or []) if str(q).strip()][:3]
    return {
        'title': str(ans.get('title') or info.get('title') or 'YouTube-разбор').strip()[:100],
        'useful_urls': clean_urls[:6],
        'x_queries': x_queries,
    }

def youtube_post(payload):
    """Listen to a YouTube video, write a practical expanded post, extract best video/photo, and send DM preview."""
    import tempfile
    from network import tg_youtube as yt_mod

    raw_url = str(payload.get('url') or '').strip()
    parsed = yt_mod.parse_youtube_url(raw_url)
    if not parsed:
        raise RuntimeError('Это не похоже на ссылку видео YouTube')
    owner_note = str(payload.get('note') or '').strip()[:500]

    with tempfile.TemporaryDirectory(prefix='ch-yt-') as tmp:
        info = yt_mod.fetch_video(parsed['url'], Path(tmp))

    pid_hint = 'yt-' + (info.get('video_id') or 'video')
    digest = yt_mod.condense_if_long(info, lambda prompt, tag: ch.ask_claude(prompt, f'{pid_hint}-{tag}'))
    plan = _plan_youtube(info, digest, owner_note)

    x_posts = []
    for xu in (info.get('x_links') or [])[:2]:
        try:
            tw = _fetch_x_status(xu)
            if tw:
                x_posts.append(tw)
        except Exception:  # noqa: BLE001
            pass

    useful_urls = list(plan.get('useful_urls') or [])
    gh = [{'repo': f'{m.group(1)}/{m.group(2)}', 'url': u, 'desc': '', 'stars': 0, 'stars_today': 0, 'lang': ''}
          for u in useful_urls[:2] if (m := GITHUB_REPO.match(u))]
    primary = next((u for u in useful_urls if GITHUB_REPO.match(u)), '') or (useful_urls[0] if useful_urls else '')

    story = {
        'title': plan['title'],
        'kind': 'repo' if gh else ('tool' if useful_urls else 'news'),
        'why': 'Разбор длинного YouTube-видео по запросу владельца',
        'primary_url': primary,
        'video_url': next((x['url'] for x in x_posts if x.get('video')), ''),
        'score': 99.0,
        'channels': [],
        'lift': 1.0,
        'stars_today': 0,
        'points': 0,
        'likes': 0,
        'retweets': 0,
        'views': info.get('view_count') or 0,
        'age_h': 0.0,
        'pushed': True,
        'fun': 3,
        'fits': 3,
        'x': x_posts,
        'tg': [],
        'gh': gh,
        'hn': [],
        'keys': sorted({_key(u) for u in [info['url']] + useful_urls}),
        'at': common.iso(),
        'youtube': True,
        'owner_note': owner_note,
        'yt_info': {k: v for k, v in info.items() if k != 'transcript'},
        'yt_digest': digest,
        'yt_plan': plan,
        'yt_useful_urls': useful_urls,
    }
    post = plan_one(story)
    with common.lock('channel-make', wait=True):
        post = ch.produce(only=post['id'])
    if post.get('state') != 'ready':
        post.update(state='skipped')
        ch.save(post)
    return post


def maybe_plan():
    """The make unit's step before producing: when due, collect, pick and plan the best fresh untold story."""
    if not due():
        return None
    try:
        stories = pick(collect())
    except Exception as exc:  # noqa: BLE001
        registry.emit('channel_failed', f'Канал «Форсится»: радар не собрался: {str(exc)[:200]}', level='warn',
                      dedup='channel:hot:radar:' + common.msk_date())
        return None
    if not stories:
        return None
    # 01.12 «по GitHub надо оставить»: while today has fewer GitHub finds than repo_per_day, a pushed find goes first
    today = common.msk_date()
    finds = sum(1 for p in ch.posts() if p.get('rubric') == 'hot' and p.get('date') == today and p['state'] != 'skipped'
                and (p.get('story') or {}).get('kind') == 'repo')
    repos = [x for x in stories if x['kind'] == 'repo']
    if repos and finds < int(hset().get('repo_per_day') or 0):
        return plan_one(repos[0])
    return plan_one(stories[0])


def main(argv):
    """net channel hot-radar | hot [N] — the radar's stories now; N posts made now (whatever the channel's switch)."""
    if argv and argv[0] == 'hot-radar':
        data = collect(force=True)
        stories = pick(data, keep_all=True)
        return common.say({'ok': True, 'at': data['at'],
                           'pool': {'x': len(data.get('x') or []), 'tg': len(data.get('tg') or []),
                                    'github': len(data.get('github') or []), 'hn': len(data.get('hn') or [])},
                           'errors': data['errors'],
                           'stories': [{k: s.get(k) for k in ('title', 'kind', 'score', 'pushed', 'told', 'likes',
                                                              'retweets', 'views', 'bookmarks', 'channels', 'lift',
                                                              'stars_today', 'points', 'age_h', 'fun', 'fits',
                                                              'primary_url', 'video_url', 'why')} for s in stories]})
    if len(argv) == 2 and argv[0] == 'hot-repost':
        payload = json.loads(Path(argv[1]).read_text(encoding='utf-8'))
        post = repost(payload)
        return common.say({'ok': post.get('state') == 'ready', 'id': post.get('id'), 'state': post.get('state'),
                           'topic': post.get('topic'), 'error': post.get('error'),
                           'media': (post.get('media') or {}).get('type'), 'len': len(post.get('text') or ''),
                           'sent_me_at': post.get('sent_me_at'), 'preview_msgs': post.get('preview_msgs')})
    if len(argv) == 2 and argv[0] == 'hot-youtube':
        payload = json.loads(Path(argv[1]).read_text(encoding='utf-8'))
        post = youtube_post(payload)
        m = post.get('media') or {}
        yi = (post.get('story') or {}).get('yt_info') or {}
        return common.say({'ok': post.get('state') == 'ready', 'id': post.get('id'), 'state': post.get('state'),
                           'topic': post.get('topic'), 'error': post.get('error'),
                           'media': m.get('type'), 'media_extra': len(post.get('media_extra') or []),
                           'yt_clip': m.get('yt_clip'), 'yt_frame': m.get('yt_frame'),
                           'duration': yi.get('duration'), 'speech_source': yi.get('speech_source'),
                           'len': len(post.get('text') or ''),
                           'sent_me_at': post.get('sent_me_at'), 'preview_msgs': post.get('preview_msgs')})
    if argv and argv[0] == 'hot':
        n = int(argv[1]) if len(argv) > 1 else 10
        stories = pick(collect())
        chosen = []  # balanced mix first (news, fun, tool, repo), then rest by score
        for kind in ('news', 'fun', 'tool', 'repo'):
            hit = next((s for s in stories if s['kind'] == kind and s not in chosen), None)
            if hit:
                chosen.append(hit)
        chosen += [s for s in stories if s not in chosen]
        made, ready_n = [], 0
        for story in chosen[:max(n + 5, n)]:
            if ready_n >= n:
                break
            post = plan_one(story)
            with common.lock('channel-make', wait=True):
                post = ch.produce(only=post['id'])
            if post.get('state') == 'ready':
                ready_n += 1
            else:
                post.update(state='skipped')
                ch.save(post)
            made.append({k: post.get(k) for k in ('id', 'state', 'topic', 'error')} |
                        {'media': (post.get('media') or {}).get('type'), 'len': len(post.get('text') or '')})
        return common.say({'ok': True, 'made': made, 'ready': ready_n, 'candidates': len(stories)})
    if len(argv) == 2 and argv[0] == 'hot-remake':  # the post again from its story: text and picture (a trial of the rules)
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or not post.get('story'):
                return common.say({'ok': False, 'error': 'Нет такого поста «Форсится»'}, 2)
            refresh(post)
            post.update(state='planned', runs=None, error=None, attempts=0)
            ch._log(post, 'пересобираю по новым правилам')
            ch.save(post)
            post = ch.produce(only=post['id'])
        return common.say({'ok': post['state'] == 'ready', 'id': post['id'], 'state': post['state'], 'error': post.get('error'),
                           'text': post.get('text'), 'media': post.get('media'), 'editor': {k: (post.get('editor') or {}).get(k)
                                                                                            for k in ('best', 'why', 'unclear', 'flat')},
                           'video_found': post['story'].get('video_found'), 'visual_rejects': post.get('visual_rejects'),
                           'shot_rejects': post.get('shot_rejects')})
    if len(argv) == 2 and argv[0] == 'hot-text':  # the text again by today's rules, the found video or picture kept
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or not post.get('story'):
                return common.say({'ok': False, 'error': 'Нет такого поста «Форсится»'}, 2)
            runs = post.get('runs') or material(post)
            post['author_errors'] = []
            post.update(text=write(post, runs), runs=runs, version=int(post.get('version') or 0) + 1)
            ch._log(post, 'текст переписан по новым правилам')
            ch.save(post)
        ed = post.get('editor') or {}
        return common.say({'ok': True, 'id': post['id'], 'text': post['text'], 'author': ed.get('author'), 'why': ed.get('why'),
                           'flat': ed.get('flat'), 'unclear': ed.get('unclear'), 'variants': ed.get('variants'),
                           'author_errors': post.get('author_errors')})
    if len(argv) == 2 and argv[0] == 'hot-emoji':  # emoji where the rules put them, the words untouched
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or not post.get('text'):
                return common.say({'ok': False, 'error': 'Нет такого готового поста «Форсится»'}, 2)
            new = dress_safe(post, post['text'] if hset().get('writer') == 'claude' else add_emoji(post, post['text']))
            changed = new != post['text']
            post.update(text=new, version=int(post.get('version') or 0) + 1)
            ch._log(post, 'эмодзи расставлены')
            ch.save(post)
        return common.say({'ok': True, 'id': post['id'], 'changed': changed, 'text': post['text'],
                           'animated': (post.get('tg_emoji') or {}).get('why')})
    if len(argv) == 2 and argv[0] == 'hot-dress':  # only the animated emoji chosen again (crabs + a meme at the closer)
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or not post.get('text'):
                return common.say({'ok': False, 'error': 'Нет такого готового поста «Форсится»'}, 2)
            post.update(text=dress_emoji(post, post['text']), version=int(post.get('version') or 0) + 1)
            ch._log(post, 'анимированные эмодзи подобраны')
            ch.save(post)
        return common.say({'ok': True, 'id': post['id'], 'text': post['text'], 'animated': (post.get('tg_emoji') or {}).get('why')})
    if len(argv) == 3 and argv[0] == 'hot-vote' and argv[2] in ('yes', 'no'):  # the owner's 👍 / 👎 in the bot
        with common.lock('channel-vote', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot':
                return common.say({'ok': False, 'error': 'Нет такого поста «Форсится»'}, 2)
            if post.get('state') in ('published', 'publishing'):
                return common.say({'ok': False, 'error': 'Пост уже вышел'}, 2)
            when = None
            if argv[2] == 'yes':
                if post.get('state') != 'ready' or not post.get('media'):
                    return common.say({'ok': False, 'error': 'Пост не готов или без картинки'}, 2)
                if post.get('owner_vote') != 'yes':
                    post.update(owner_vote='yes', voted_at=common.iso(), pool=True, warned=False)
                    post.pop('pool_slot', None)
                    post.pop('scheduled', None)
                ch.save(post)
                ch.approve(post['id'], post['version'])
                at = pool_forecast().get(post['id'])
                day = at.astimezone(common.MSK) if at else None
                when = f'~{day:%d.%m} в {day:%H:%M}' if day else 'в пуле'
                ch._log(post, f'владелец 👍: в пуле, выйдет {when} МСК')
                ch.save(post)
            else:
                if post.get('state') == 'ready':
                    ch.approve(post['id'], post['version'], on=False)
                post.pop('scheduled', None)
                post.pop('pool', None)
                post.pop('pool_slot', None)
                delete_ids = list(post.get('preview_msgs') or [])
                post['preview_msgs'] = []
                post.update(owner_vote='no', voted_at=common.iso(), state='skipped', error='Отклонён владельцем (👎)')
                ch._log(post, 'владелец 👎: не прошёл (удалён)')
                ch.save(post)
            _vote_log(post, argv[2])
        out = {'ok': True, 'id': post['id'], 'vote': argv[2], 'when': when, 'topic': post.get('topic')}
        if argv[2] == 'no':
            out['delete_ids'] = delete_ids
        return common.say(out)
    if len(argv) in (3, 4) and argv[0] == 'hot-at':  # a chosen post out at its own time (Moscow), approved
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or post.get('state') != 'ready':
                return common.say({'ok': False, 'error': 'Нет такого готового поста «Форсится»'}, 2)
            if argv[2] == 'off':
                ch.approve(post['id'], post['version'], on=False)
                post.pop('scheduled', None)
                ch._log(post, 'время выхода снято')
                ch.save(post)
                return common.say({'ok': True, 'id': post['id'], 'scheduled': None})
            day = argv[3] if len(argv) == 4 else (dt.date.fromisoformat(common.msk_date()) + dt.timedelta(days=1)).isoformat()
            hh, mm = (int(x) for x in argv[2].split(':'))
            at = dt.datetime.fromisoformat(day).replace(hour=hh, minute=mm, tzinfo=common.MSK)
            if at <= common.now():
                return common.say({'ok': False, 'error': f'{day} {argv[2]} по Москве уже прошло'}, 2)
            post.update(slot_at=common.iso(at), date=day, time=f'{hh:02d}:{mm:02d}', scheduled=True, warned=False)
            ch._log(post, f'выйдет {day} в {hh:02d}:{mm:02d} МСК')
            ch.save(post)
            ch.approve(post['id'], post['version'])
        return common.say({'ok': True, 'id': post['id'], 'slot_at': post['slot_at'], 'topic': post.get('topic')})
    if len(argv) == 2 and argv[0] == 'hot-visual':  # the picture of a ready post again (after a fix of the visual)
        with common.lock('channel-make', wait=True):
            post = ch.load(argv[1])
            if not isinstance(post, dict) or post.get('rubric') != 'hot' or not post.get('runs'):
                return common.say({'ok': False, 'error': 'Нет такого готового поста «Форсится»'}, 2)
            media = visual(post, post['runs'])
            if media:
                if post.pop('picture_wait', None):  # it waited for its picture: ready now
                    post.update(state='ready', error=None, made_at=common.iso())
                ch._log(post, 'картинка пересобрана')
            else:  # 01.12 «такие посты без ничего не понятны»: without a picture the post is not ready
                post.update(state='planned', picture_wait=True, attempts=0, error='нет понятной картинки')
                ch._log(post, 'картинка не нашлась — пост не готов')
            ch.save(post)
        return common.say({'ok': True, 'media': media, 'shot_rejects': post.get('shot_rejects'),
                           'visual_rejects': post.get('visual_rejects')})
    return common.say({'ok': False, 'error': 'net channel hot-radar | hot [N] | hot-remake <id> | hot-text <id> | hot-emoji <id> | hot-dress <id> | hot-visual <id>'}, 2)
