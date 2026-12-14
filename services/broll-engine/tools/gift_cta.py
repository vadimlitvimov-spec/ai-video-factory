#!/usr/bin/env python3
"""The video ending «подарок за слово» (owner 2026-10-21: of five previews «вариант D самый зачётный», plus «плашку по типу
подпишись на телеграм там много чего интересного … с иконкой и красивым оформлением»).

With the gift agent's plan in the order (gift/plan.json: word, promise; gift/gift.md — the gift itself) the presenter's
last line asks for the word — «Напиши «<word>» в комментариях — <promise>.» — and the last scene is drawn by the program,
not by a builder: «Напиши «WORD»», «в комментариях — пришлю:», the beginning of the real gift (a frame of the clip or page
the gift opens with, its first prompt / command / step), the rest blurred under a lock «… — в директе», and the Telegram
plate with the blue logo of the approved Telegram ending (FX.cta, owner 2026-10-05). The previews: «Документы\\Новая
папка\\CTA подарок за слово»; the stand: /var/tmp/cc-ctagift. Without a valid plan nothing changes: the Telegram CTA and
its card FX.cta, as before.

    gift_cta.py data <order dir>                 the card's data (JSON) — what the ending would show
    gift_cta.py preview <order dir> <out dir>    a standalone 1080×1920 page of the ending for a render check
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
# the gift agent's contract (session of task 2, 21.10): one Russian word, 3–9 letters, lowercase, no «ё»; the promise
# begins with «Пришлю» and is at most 52 characters — and promises only what the gift has
WORD = re.compile(r'^[а-яе]{3,9}$')
PROMISE_MAX = 52
# owner 2026-11-18 («СТА таким же коротким, но под смысл ролика: не «пришлю всё в директ», а «пришлю в директ, как
# настроить так же»»): the gift agent's plan.json → cta, the spoken tail after «Пиши «слово» — »
CTA_TAIL = re.compile(r'^пришлю[а-яё ,-]*$')
# owner 2026-12-03 («давай слово директ уберем, оставим только пиши… пришлю…»; Instagram closed the Direct of Mark
# and Artem, the word is answered under the comment and in the bot): the spoken ask never names the Direct. A tail the
# gift agent wrote with it («пришлю в директ, как настроить так же») loses those words; the lines of the orders voiced
# before stay known (LEGACY) so their ending is still drawn.
DM_WORDS = re.compile(r'\s+в\s+директ[еа]?(?=[\s,.!]|$)')


def drop_dm(text):
    """«пришлю в директ, как настроить так же» → «пришлю, как настроить так же»; «пришлю всё в директ» → «пришлю всё»."""
    return re.sub(r'\s+,', ',', DM_WORDS.sub('', str(text or ''))).strip()
CTA_TAIL_MAX, CTA_TAIL_WORDS = 40, 7
TG_TITLE, TG_SUB = 'Подпишись на мой Телеграм', 'там много чего интересного'
# owner 2026-11-20 («если подарка объективно нормального нет и ролик чистые рассуждения или объяснения чего-то, то будет
# СТА по типу подписывайся тут много чего интересного»): the gift agent's plan.json → type «none» — the video's last line
SUBSCRIBE_LINE = 'Подписывайся — тут много чего интересного.'
LEAD = 'в комментариях — пришлю:'
# common Latin names of the promises (the voice needs a Cyrillic word for every Latin one, obr script checks it); the
# order's own pronunciations come first
COMMON_SAY = {'claude': 'клод', 'code': 'код', 'chatgpt': 'чатджипити', 'gpt': 'джипити', 'codex': 'кодекс',
              'gemini': 'джемини', 'github': 'гитхаб', 'telegram': 'телеграм', 'minecraft': 'майнкрафт',
              'obsidian': 'обсидиан', 'notion': 'ноушен', 'cursor': 'курсор', 'figma': 'фигма', 'canva': 'канва',
              'youtube': 'ютуб', 'midjourney': 'миджорни', 'sora': 'сора', 'veo': 'вео', 'kling': 'клинг', 'n8n': 'эн восемь эн',
              'skills': 'скиллс', 'agent': 'эйджент', 'mcp': 'эм си пи', 'api': 'апи', 'ai': 'эй ай'}
LATIN = re.compile(r'[A-Za-z][A-Za-z0-9+.-]*')
CMD = ('cmd', 'bash', 'sh', 'shell', 'console', 'powershell', 'zsh')


def load(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def enabled(d):
    """engine.json → gift_cta (on unless false); an order may switch it off in job.json → gift_cta: false."""
    job = load(Path(d) / 'job.json', {}) or {}
    if job.get('gift_cta') is not None:
        return bool(job['gift_cta'])
    return (load(CODE / 'engine.json', {}) or {}).get('gift_cta', True) is not False


def plan(d):
    """The gift agent's plan when it keeps the contract and the gift itself is written; None otherwise."""
    d = Path(d)
    p = load(d / 'gift' / 'plan.json')
    if not isinstance(p, dict) or not (d / 'gift' / 'gift.md').is_file():
        return None
    word = str(p.get('word') or '').strip()
    promise = re.sub(r'\s+', ' ', str(p.get('promise') or '')).strip().rstrip('.')
    if not WORD.fullmatch(word) or not promise.startswith('Пришлю') or len(promise) > PROMISE_MAX:
        return None
    return dict(p, word=word, promise=promise)


def none(d):
    """Owner 2026-11-20: the gift agent found nothing worth the word (gift/plan.json → type «none», published with its
    gift.json) — the plan; None otherwise. The video then ends with SUBSCRIBE_LINE: no word, no autodirect."""
    d = Path(d)
    p = load(d / 'gift' / 'plan.json')
    if isinstance(p, dict) and p.get('type') == 'none' and (d / 'gift' / 'gift.json').is_file():
        return p
    return None


def lc(s):
    return s[:1].lower() + s[1:]


def tail(p):
    """The gift agent's spoken tail (plan.json → cta) when it is short and Russian, without «в директ» (owner
    2026-12-03); None otherwise."""
    t = re.sub(r'\s+', ' ', str((p or {}).get('cta') or '')).strip().rstrip('.!').strip()
    t = drop_dm(t[:1].lower() + t[1:])
    if (CTA_TAIL.fullmatch(t) and 'директ' not in t and t != 'пришлю' and len(t) <= CTA_TAIL_MAX
            and len(t.replace(',', ' ').split()) <= CTA_TAIL_WORDS):
        return t
    return None


def line(p):
    """Owner 2026-11-06 (разбор удержания: the ask took 4,1 s — 11 % of the video —, ~12 % of the viewers reached it and
    left during it 3× faster than in the 5 s before; «Пиши «слово» — пришлю всё в директ»): the short ask, ~1,8 s; what
    the gift is stays in the caption and on the ending card. Owner 2026-11-18: as short, but by the video's meaning —
    the gift agent's tail («Пиши «советник» — пришлю в директ, как настроить так же»); without it the line of 06.11."""
    t = tail(p)
    return f'Пиши «{p["word"]}» — {t}.' if t else short_line(p)


def short_line(p):
    """The ask of 06.11–18.11 for every video: the fallback when the gift agent wrote no valid tail (без «в директ» с
    03.12)."""
    return f'Пиши «{p["word"]}» — пришлю всё.'


def full_line(p):
    """The ask of 21.10–05.11 («Напиши «<word>» в комментариях — <promise>.»): an order voiced with it keeps its ending."""
    return f'Напиши «{p["word"]}» в комментариях — {lc(p["promise"])}.'


def generic_line(p):
    return f'Напиши «{p["word"]}» в комментариях — пришлю всё.'


def legacy_lines(p):
    """The asks voiced before 03.12 (with «в директ»): an order voiced with one keeps its ending."""
    raw = re.sub(r'\s+', ' ', str((p or {}).get('cta') or '')).strip().rstrip('.!').strip()
    raw = raw[:1].lower() + raw[1:]
    old = [f'Пиши «{p["word"]}» — пришлю всё в директ.', f'Напиши «{p["word"]}» в комментариях — пришлю всё в директ.']
    if raw and 'директ' in raw:
        old.insert(0, f'Пиши «{p["word"]}» — {raw}.')
    return tuple(old)


def said_lines(p):
    """Every ask of the gift's word a voiced order may end with — its ending is drawn by the program for any of them."""
    return tuple(dict.fromkeys((line(p), short_line(p), full_line(p), generic_line(p), *legacy_lines(p))))


def tries(p):
    """The lines lite.gift_cta_line tries in turn until obr script accepts one: the video's own, the short, the long."""
    return tuple(dict.fromkeys((line(p), short_line(p), generic_line(p))))


def pronunciations(text, rows):
    """The order's pronunciations plus the common names for the Latin words of the CTA line (obr script refuses a Latin
    word without one)."""
    have = {str(r.get('word', '')).lower() for r in rows or []}
    add = []
    for w in LATIN.findall(text):
        k = w.lower()
        if k not in have and k in COMMON_SAY:
            add.append({'word': k, 'phonetic': COMMON_SAY[k]})
            have.add(k)
    return list(rows or []) + add


# ---------- what the gift opens with (gift/gift.md) ----------

ITEM = re.compile(r'^\s*(\d+)\.\s+(?:\[(?P<title>[^\]]+)\]\((?P<url>https?://[^)\s]+)\)|(?P<plain>[^\n]+?))'
                  r'(?:\s+[—–-]\s+(?P<label>[^\n]+))?\s*$')
BLOCK = re.compile(r'```(\w*)\n(.*?)\n```', re.S)
# the gift's marks (owner 22.10, «по строчкам со значками»: 🎁 hook, 📎 use, 👉 action, 🔒 condition, 💡 tip) are the
# bot's look, not the ending's text
MARK = re.compile(r'^(?:🎁|📎|👉|🔒|💡)\s*')


def parse_gift(md):
    """Items «N. [Название](ссылка) — ярлык» with their text and code blocks (the gift agent's format)."""
    items, cur = [], None
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = ITEM.match(ln)
        if m and not ln.startswith('    '):
            cur = {'n': int(m.group(1)), 'title': (m.group('title') or m.group('plain') or '').strip(),
                   'url': m.group('url') or '', 'label': (m.group('label') or '').strip(), 'text': [], 'blocks': []}
            items.append(cur)
        elif ln.startswith('```') and cur is not None:
            kind = ln[3:].strip()
            body = []
            i += 1
            while i < len(lines) and not lines[i].startswith('```'):
                body.append(lines[i])
                i += 1
            cur['blocks'].append({'kind': kind, 'lines': [b for b in body if b.strip()]})
        elif cur is not None and ln.strip():
            cur['text'].append(MARK.sub('', re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', ln.strip())))
        i += 1
    intro = MARK.sub('', next((ln.strip() for ln in lines if ln.strip() and not ITEM.match(ln)), ''))
    return intro, items


def cut(s, n):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    if len(s) <= n:
        return s
    s = s[:n].rsplit(' ', 1)[0].rstrip(',;:—–- ')
    return s + '…'


def domain(url):
    m = re.match(r'https?://(?:www\.)?([^/?#]+)(/[^?#]*)?', url or '')
    if not m:
        return ''
    host, path = m.group(1), (m.group(2) or '').strip('/')
    if host == 'github.com' and path:
        return 'github.com/' + '/'.join(path.split('/')[:2])
    return host


def same_page(a, b):
    na = re.sub(r'^https?://(www\.)?', '', (a or '').split('#')[0]).rstrip('/').lower()
    nb = re.sub(r'^https?://(www\.)?', '', (b or '').split('#')[0]).rstrip('/').lower()
    return bool(na) and na == nb


def frame_of(clip, out, at=.45):
    """A frame of the order's clip (ffmpeg, at this share of its length) as the teaser picture."""
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(clip)],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    try:
        t = max(0.0, float(probe.stdout.strip()) * at)
    except ValueError:
        t = 0.5
    out.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{t:.2f}', '-i', str(clip), '-frames:v', '1',
                        '-q:v', '3', str(out)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return p.returncode == 0 and out.is_file()


FACTORY_PY = '/opt/video-factory/venv/bin/python'   # Playwright (tools/page_shot.py)
BROWSERS = '/var/lib/video-factory/browsers'
ASPECT = 404 / 940    # the picture area of the window
NO_SHOT = re.compile(r'https?://(?:www\.)?(?:x\.com|twitter\.com|instagram\.com|t\.me|youtube\.com|youtu\.be|vimeo\.com)/', re.I)


def lively(img):
    """Not a blank page: the picture varies enough (a white page or a single colour is no teaser)."""
    try:
        from PIL import Image, ImageStat
        im = Image.open(img).convert('L').resize((96, 42))
        return ImageStat.Stat(im).stddev[0] > 12
    except Exception:  # noqa: BLE001 — without Pillow the picture is taken as it is
        return True


def crop_top(src, out):
    """The first screen of a page shot at the window's aspect (the window shows the top of the page)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), '-vf',
                    f'crop=iw:min(ih\\,iw*{ASPECT:.4f}):0:0', '-q:v', '3', str(out)],
                   capture_output=True, stdin=subprocess.DEVNULL)
    return out.is_file() and lively(out)


def picture(d, url, out, live=True):
    """The real picture of the gift's first link: a clip of the order cut from that page (first sources), else a shot of
    that page the materials took (provenance), else a fresh shot of it (tools/page_shot.py: logged out, no clicks, banners
    hidden). None — the teaser goes without a picture."""
    if not url:
        return None
    broll = Path(d) / 'broll'
    for c in ((load(broll / 'clips.json', {}) or {}).get('clips') or {}).values():
        if isinstance(c, dict) and c.get('path') and (same_page(c.get('page'), url) or same_page(c.get('url'), url)):
            if frame_of(broll / c['path'], out) and lively(out):
                return 'clip'
    for r in ((load(broll / 'provenance.json', {}) or {}).get('assets') or []):
        f = str(r.get('path') or '')
        if (re.search(r'\.(png|jpe?g|webp)$', f, re.I) and not re.search(r'-marked\.\w+$', f) and (broll / f).is_file()
                and (same_page(r.get('url'), url) or same_page(r.get('final_url'), url)) and crop_top(broll / f, out)):
            return 'page'
    if not live or NO_SHOT.match(url):
        return None
    shot = out.parent / 'live.jpg'
    try:
        p = subprocess.run([FACTORY_PY, '-c', LIVE_SHOT, url, str(shot)], capture_output=True, text=True, timeout=120,
                           stdin=subprocess.DEVNULL, env=dict(__import__('os').environ, PLAYWRIGHT_BROWSERS_PATH=BROWSERS))
        ok = (json.loads(p.stdout.strip().splitlines()[-1]) or {}).get('ok')
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        ok = False
    return 'live' if ok and shot.is_file() and crop_top(shot, out) else None


# A game or a service as the visitor sees it: the first screen after it has drawn itself (a WebGL game shows its menu
# seconds after «load» — page_shot's shot was an empty sky). Logged out, no clicks; only public https addresses, every
# request to a private, loopback or link-local one is aborted (as in tools/page_shot.py).
LIVE_SHOT = r'''
import ipaddress, json, socket, sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
url, out = sys.argv[1], sys.argv[2]
seen = {}
def public(host):
    if host not in seen:
        try:
            seen[host] = all(not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast)
                             for ip in (ipaddress.ip_address(i[4][0].split('%')[0]) for i in socket.getaddrinfo(host, None)))
        except (OSError, ValueError):
            seen[host] = False
    return seen[host]
u = urlsplit(url)
if u.scheme != 'https' or not public(u.hostname or ''):
    print(json.dumps({'ok': False, 'error': 'not a public https page'}))
    sys.exit(0)
with sync_playwright() as p:
    b = p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
    try:
        pg = b.new_context(viewport={'width': 1280, 'height': 720}, locale='en-US').new_page()
        host = lambda r: urlsplit(r.request.url).hostname
        pg.route('**/*', lambda r: r.continue_() if not host(r) or public(host(r)) else r.abort())
        pg.goto(url, wait_until='load', timeout=45000)
        pg.wait_for_timeout(9000)
        pg.screenshot(path=out, type='jpeg', quality=90)
    finally:
        b.close()
print(json.dumps({'ok': True}))
'''


def data(d, p=None, make_picture=True):
    """Everything the ending shows; the picture (if any) is written to broll/assets/cta/teaser.jpg."""
    d = Path(d)
    p = p or plan(d)
    if not p:
        return None
    intro, items = parse_gift((d / 'gift' / 'gift.md').read_text(encoding='utf-8'))
    first = items[0] if items else {'title': p.get('title') or '', 'url': '', 'label': '', 'text': [], 'blocks': []}
    blocks = [b for it in items for b in it['blocks'] if b['lines']]
    prompts = [b for b in blocks if b['kind'] == 'prompt']
    # what the card opens with: the first item's own block, else the first prompt of the gift, else the first item's
    # words; install commands only when the gift has nothing else
    block = next((b for b in first['blocks'] if b['lines']), None) or (prompts[0] if prompts else None)
    if block is None and not first['text']:
        block = blocks[0] if blocks else None
    kind = (block or {}).get('kind') or ''
    mono = kind in CMD
    if block:
        body = ' '.join(block['lines'])
        visible = cut(block['lines'][0], 60 if mono else 92)
        rest = cut(' '.join(block['lines'][1:]) or body, 150)
    else:
        text = ' '.join(first['text']) or intro
        visible, rest = cut(text, 92), cut(' '.join(x['title'] for x in items[1:]) or intro, 150)
    if mono:
        head = 'Команды установки'
    elif kind == 'prompt' and len(prompts) > 1:
        head = f'Запрос 1 из {len(prompts)}'
    elif kind == 'prompt':
        head = 'Промт целиком'
    else:
        head = cut(first['title'], 22) or 'Шаг 1'
    # a guide shows its steps: the first two readable, the rest under the lock (owner's pick, preview D of 21.10)
    steps = ([cut(it['title'] + (' — ' + it['label'] if it['label'] else ''), 52) for it in items[:6]]
             if p.get('type') == 'guide' and len(items) >= 2 else [])
    out = d / 'broll' / 'assets' / 'cta' / 'teaser.jpg'
    # a fresh page shot only of a thing to open (a game, a service): a docs or help page is no teaser (owner 05.10 on a
    # carousel: «справочная страница антропик — к чему?»); a repository, a prompt or a guide shows its own text
    pic = picture(d, first['url'], out, live=p.get('type') in ('game', 'service')) if make_picture else None
    video = bool(re.search(r'(x\.com|twitter\.com)/[^/]+/status|youtu\.?be|vimeo\.com|\.mp4($|\?)', first['url'] or ''))
    game = p.get('type') == 'game' and not video
    return {
        'word': p['word'], 'promise': p['promise'], 'type': p.get('type') or '', 'lead': LEAD,
        'window': ({'src': 'assets/cta/teaser.jpg', 'from': pic, 'bar': cut(domain(first['url']), 44),
                    'label': cut(first['title'], 36), 'play': video or game,
                    'play_label': 'Играть прямо в браузере' if game else ''}
                   if pic else None),
        'card': {'head': head, 'sub': cut('· ' + (p.get('title') or first['title']), 34), 'line': visible,
                 'blurred': rest, 'mono': mono, 'steps': steps,
                 'lock': ('весь гайд — по слову' if steps else
                          f'все {len(prompts)} — по слову' if kind == 'prompt' and len(prompts) > 1 else
                          'всё целиком — по слову'),
                 'items': cut(' · '.join(str(x) for x in (p.get('items') or [])[:3]), 90)},
        'tg': {'title': TG_TITLE, 'sub': TG_SUB},
    }


def plain(p):
    """The ending from the plan alone (gift.md unreadable): the word, the promise, the lock and the Telegram plate."""
    items = [str(x) for x in (p.get('items') or [])]
    return {'word': p['word'], 'promise': p['promise'], 'type': p.get('type') or '', 'lead': LEAD, 'window': None,
            'card': {'head': 'Подарок', 'sub': cut('· ' + str(p.get('title') or ''), 34), 'line': cut(p['promise'], 92),
                     'blurred': cut(' · '.join(items) or p['promise'], 150), 'mono': False, 'steps': [],
                     'lock': 'всё целиком — по слову', 'items': cut(' · '.join(items[:3]), 90)},
            'tg': {'title': TG_TITLE, 'sub': TG_SUB}}


# ---------- the scene (CSS / markup / timeline of its regions in broll/index.html) ----------

ICON = {
    'lock': ('<svg viewBox="0 0 64 64" width="1em" height="1em" style="display:inline-block;vertical-align:-.1em"><rect x="12" '
             'y="28" width="40" height="30" rx="7" fill="currentColor"/><path d="M21 28 V20 a11 11 0 0 1 22 0 V28" '
             'stroke="currentColor" stroke-width="7" fill="none"/><circle cx="32" cy="42" r="5" fill="#1d140d"/></svg>'),
    'play': ('<svg viewBox="0 0 64 64" width="100%" height="100%"><path d="M24 16 L50 32 L24 48 Z" fill="#d97757" '
             'stroke="#d97757" stroke-width="4" stroke-linejoin="round"/></svg>'),
    'star': ('<svg viewBox="0 0 64 64" width="1em" height="1em" style="display:inline-block;vertical-align:-.1em"><path d="M32 '
             '4 C 34 22 42 30 60 32 C 42 34 34 42 32 60 C 30 42 22 34 4 32 C 22 30 30 22 32 4 Z" fill="#d97757"/></svg>'),
    'arrow': ('<svg viewBox="0 0 64 64" width="100%" height="100%"><path d="M14 32 H48 M34 18 L48 32 L34 46" stroke="#fff" '
              'stroke-width="7" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'),
    # the Telegram logo in its own blue — the approved one of FX.cta (assets/fx.js)
    'tg': ('<svg viewBox="0 0 240 240" width="100%" height="100%"><defs><linearGradient id="gcta-tgg" x1="0.5" y1="0" '
           'x2="0.5" y2="1"><stop offset="0" stop-color="#2AABEE"/><stop offset="1" stop-color="#229ED9"/></linearGradient>'
           '</defs><circle cx="120" cy="120" r="120" fill="url(#gcta-tgg)"/><path fill="#fff" d="M53.9 117.7c35-15.2 58.3-25.3 '
           '70-30.2 33.3-13.9 40.3-16.3 44.8-16.4 1 0 3.2.2 4.7 1.4 1.2 1 1.5 2.3 1.7 3.3s.4 3.1.2 4.7c-1.8 19-9.6 65.1-13.6 '
           '86.3-1.7 9-5 12-8.2 12.3-7 .6-12.3-4.6-19-9-10.6-6.9-16.5-11.2-26.8-18-11.9-7.8-4.2-12.1 2.6-19.1 1.8-1.8 '
           '32.5-29.8 33.1-32.3.1-.3.1-1.5-.6-2.1-.7-.6-1.7-.4-2.5-.2-1.1.2-17.9 11.4-50.6 33.5-4.8 3.3-9.1 4.9-13 4.8-4.3-.1-'
           '12.5-2.4-18.7-4.4-7.5-2.4-13.5-3.7-13-7.9.3-2.2 3.3-4.4 8.9-6.7z"/></svg>'),
}

CSS = '''
#{r}{background:#f7f5f1;background-image:radial-gradient(rgba(29,20,13,.11) 2.2px,transparent 2.8px);background-size:38px 38px;
  font-family:Inter,sans-serif;color:#141414}
#{r} .gcta-line{position:absolute;left:0;width:1080px;text-align:center;white-space:nowrap}
#{r} .gcta-h1{font-weight:900;letter-spacing:-4px;color:#141414}
#{r} .gcta-h1 b{font-weight:900;color:#d97757}
#{r} .gcta-h2{top:252px;font-size:50px;font-weight:600;letter-spacing:-1px;color:#4a3d33}
#{r} .gcta-card{position:absolute;left:70px;width:940px;background:#fff;border-radius:30px;overflow:hidden;
  box-shadow:0 0 0 1.5px rgba(29,20,13,.06),0 30px 60px rgba(60,40,20,.16),0 6px 16px rgba(60,40,20,.08)}
#{r} .gcta-bar{position:absolute;left:0;top:0;width:940px;height:66px;background:#efe9df;display:flex;align-items:center;gap:12px;padding:0 26px}
#{r} .gcta-bar i{width:16px;height:16px;border-radius:50%;flex:none}
#{r} .gcta-url{margin-left:18px;flex:1;height:42px;border-radius:21px;background:#fff;display:flex;align-items:center;gap:10px;
  padding:0 20px;font-size:26px;font-weight:600;color:#6b5d52;white-space:nowrap;overflow:hidden}
#{r} .gcta-pic{position:absolute;left:0;top:66px;width:940px;background-size:cover;background-position:center}
#{r} .gcta-shade{position:absolute;left:0;top:66px;width:940px;background:linear-gradient(180deg,rgba(0,0,0,0) 45%,rgba(0,0,0,.4))}
#{r} .gcta-play{position:absolute;left:385px;width:170px;height:170px;border-radius:50%;background:#fff;padding:44px 38px 44px 52px;
  box-shadow:0 18px 40px rgba(0,0,0,.35)}
#{r} .gcta-chip{position:absolute;display:flex;align-items:center;gap:12px;border-radius:999px;white-space:nowrap}
#{r} .gcta-label{left:28px;bottom:24px;padding:14px 26px;background:rgba(255,255,255,.94);font-size:32px;font-weight:800;color:#1d140d}
#{r} .gcta-head{position:absolute;left:34px;display:flex;align-items:center;gap:14px;font-size:36px;font-weight:800;color:#1d140d;white-space:nowrap}
#{r} .gcta-head span{font-weight:500;color:#8a7d72;font-size:30px}
#{r} .gcta-text{position:absolute;left:34px;width:872px;font-size:35px;font-weight:500;line-height:1.32;color:#1d140d}
#{r} .gcta-blur{filter:blur(11px)}
#{r} .gcta-lockw{position:absolute;left:0;width:100%;display:flex;justify-content:center}
#{r} .gcta-lock{position:relative;padding:16px 30px;background:#1d140d;color:#f5f0e6;font-size:36px;font-weight:800;
  box-shadow:0 14px 30px rgba(0,0,0,.25)}
#{r} .gcta-get{position:absolute;left:34px;width:872px;height:190px;border-radius:24px;background:#f7f2ea;display:flex;align-items:center;
  gap:26px;padding:0 30px}
#{r} .gcta-get b{display:block;font-size:36px;font-weight:700;color:#1d140d}
#{r} .gcta-get span{font-size:31px;font-weight:500;color:#6b5d52;line-height:1.25}
#{r} .gcta-sw{width:130px;height:130px;border-radius:20px;background:linear-gradient(135deg,#f2a07c,#d97757 55%,#7d3e28);flex:none}
#{r} .gcta-mono{font-family:ui-monospace,'DejaVu Sans Mono',monospace;font-size:30px;line-height:1.55;color:#f5f0e6;white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
#{r} .gcta-text.gcta-mono{color:#1d140d}
#{r} .gcta-term{position:absolute;left:34px;width:872px;border-radius:24px;background:#1d1a17;padding:30px 34px;overflow:hidden}
#{r} .gcta-term small{display:block;font-size:26px;font-weight:700;color:#9b8e82;margin-bottom:14px}
#{r} .gcta-step{position:absolute;left:34px;width:872px;display:flex;gap:22px;align-items:center}
#{r} .gcta-step i{width:76px;height:76px;border-radius:50%;background:#d97757;color:#fff;font-size:38px;font-weight:800;font-style:normal;
  display:flex;align-items:center;justify-content:center;flex:none}
#{r} .gcta-step span{font-size:37px;font-weight:600;line-height:1.2;color:#1d140d}
#{r} .gcta-tg{position:absolute;left:70px;top:1192px;width:940px;height:165px;border-radius:40px;overflow:hidden;
  background:linear-gradient(135deg,#ffffff 0%,#f3f9fe 58%,#e4f3fc 100%);
  box-shadow:0 0 0 2px rgba(42,171,238,.30),0 26px 54px rgba(34,158,217,.24),0 6px 14px rgba(25,30,37,.08)}
#{r} .gcta-tgi{position:absolute;left:28px;top:26px;width:113px;height:113px;filter:drop-shadow(0 14px 22px rgba(34,158,217,.42))}
#{r} .gcta-tgt{position:absolute;left:166px;top:33px;font-size:45px;font-weight:800;letter-spacing:-1.4px;color:#141414;white-space:nowrap}
#{r} .gcta-tgs{position:absolute;left:168px;top:94px;font-size:34px;font-weight:500;letter-spacing:-.4px;color:#56697a;white-space:nowrap}
#{r} .gcta-go{position:absolute;right:30px;top:40px;width:86px;height:86px;border-radius:50%;padding:20px;
  background:linear-gradient(180deg,#2AABEE,#229ED9);box-shadow:0 12px 24px rgba(34,158,217,.4)}
#{r} .gcta-shine{position:absolute;top:-40%;left:0;width:170px;height:180%;transform:rotate(18deg);opacity:0;pointer-events:none;
  background:linear-gradient(90deg,rgba(255,255,255,0),rgba(255,255,255,.8),rgba(255,255,255,0))}
'''

WTOP, BROWSER_H, PC_TOP, PC_H, SINGLE_H = 330, 470, 822, 340, 835


def e(s):
    return html.escape(str(s or ''), quote=False)


def markup(r, x):
    """The ending's markup inside the scene's clip: root `#<r>` with class cta (cuts.js «payoff» enters it like FX.cta)."""
    w = x['word'].upper()
    h1 = min(112, int(1000 / ((len(w) + 9) * .66)))
    out = [f'<div id="{r}" class="cta gcta">',
           f'  <div class="gcta-line gcta-h1" style="top:{118 + (112 - h1) // 2}px;font-size:{h1}px">Напиши «<b>{e(w)}</b>»</div>',
           f'  <div class="gcta-line gcta-h2">{e(x["lead"])}</div>']
    c = x['card']
    lock = (f'<div class="gcta-lockw" style="top:{{y}}px"><div class="gcta-lock gcta-chip-lock">'
            f'{ICON["lock"]} {e(c["lock"])}</div></div>')
    win = x.get('window')
    if win:
        h = BROWSER_H
        out += [f'  <div class="gcta-card gcta-win" style="top:{WTOP}px;height:{h}px">',
                '    <div class="gcta-bar"><i style="background:#e0675d"></i><i style="background:#e9b44c"></i>'
                f'<i style="background:#67b85e"></i><div class="gcta-url">{ICON["lock"]} {e(win["bar"])}</div></div>',
                f'    <div class="gcta-pic" style="height:{h - 66}px;background-image:url(\'{win["src"]}\')"></div>',
                f'    <div class="gcta-shade" style="height:{h - 66}px"></div>']
        if win.get('play'):
            out.append(f'    <div class="gcta-play" style="top:{66 + (h - 66) // 2 - 85}px">{ICON["play"]}</div>')
        label = win.get('play_label') or win.get('label')
        if label:
            out.append(f'    <div class="gcta-chip gcta-label">{e(label)}</div>')
        out += ['  </div>',
                f'  <div class="gcta-card gcta-pc" style="top:{PC_TOP}px;height:{PC_H}px">',
                f'    <div class="gcta-head" style="top:26px">{ICON["star"]}{e(c["head"])} <span>{e(c["sub"])}</span></div>',
                f'    <div class="gcta-text{" gcta-mono" if c.get("mono") else ""}" style="top:90px">{e(c["line"])}</div>',
                f'    <div class="gcta-text gcta-blur" style="top:186px">{e(c["blurred"])}</div>',
                '    ' + lock.format(y=222),
                '  </div>']
    else:   # no real picture of the gift: one card — its beginning, the rest blurred, what you get
        out += [f'  <div class="gcta-card gcta-win" style="top:{WTOP}px;height:{SINGLE_H}px">',
                '    <div class="gcta-bar" style="height:76px;background:#f3eee6;font-size:30px;font-weight:700;color:#4a3d33;'
                f'padding:0 30px;white-space:nowrap">{ICON["star"]}&nbsp;{e(c["head"] if not c.get("steps") else "Гайд по шагам")}'
                f' {e(c["sub"])}</div>']
        if c.get('steps'):   # a guide: its steps, two readable
            for i, s in enumerate(c['steps']):
                out.append(f'    <div class="gcta-step{" gcta-blur" if i >= 2 else ""}" style="top:{110 + i * 118}px"><i>{i + 1}</i>'
                           f'<span>{e(s)}</span></div>')
            out.append('    ' + lock.format(y=470))
        elif c.get('mono'):  # commands: a terminal, the first one readable
            out += ['    <div class="gcta-term" style="top:120px;height:300px"><small>Claude Code · команды</small>',
                    f'      <div class="gcta-mono">$ {e(c["line"])}</div>',
                    f'      <div class="gcta-mono gcta-blur">$ {e(c["blurred"])}</div>',
                    f'      <div class="gcta-mono gcta-blur">$ {e(c["line"])}</div>',
                    '    </div>',
                    '    ' + lock.format(y=300)]
        else:
            out += [f'    <div class="gcta-text" style="top:108px;font-size:40px;line-height:1.36">{e(c["line"])}</div>',
                    f'    <div class="gcta-text gcta-blur" style="top:290px;font-size:40px;line-height:1.36">{e(c["blurred"])}</div>',
                    '    ' + lock.format(y=350)]
        if c.get('items') and not c.get('steps'):
            out.append(f'    <div class="gcta-get gcta-pr" style="top:600px"><div class="gcta-sw"></div><div><b>Что получишь</b>'
                       f'<span>{e(c["items"])}</span></div></div>')
        out.append('  </div>')
    out += ['  <div class="gcta-tg">',
            f'    <div class="gcta-tgi">{ICON["tg"]}</div>',
            f'    <div class="gcta-tgt">{e(x["tg"]["title"])}</div>',
            f'    <div class="gcta-tgs">{e(x["tg"]["sub"])}</div>',
            f'    <div class="gcta-go">{ICON["arrow"]}</div>',
            '    <div class="gcta-shine"></div>',
            '  </div>',
            '</div>']
    return '\n'.join(out)


def beats_of(words, start, end):
    """Times (from the scene start, ×1.0) of the ending's words: «комментариях» ends the ask, «пришлю» starts the promise."""
    rel = [(t0 - start, t1 - start, w.lower().strip('.,!?:;—«»"')) for t0, t1, w in words if start - .05 <= t0 < end]
    find = lambda pfx: next((t for t, _, w in rel if w.startswith(pfx)), None)
    return find('коммент'), find('пришл')


def words_of(d):
    """voice/words.txt: number, start, end, word (×1.0)."""
    out = []
    p = Path(d) / 'voice' / 'words.txt'
    for ln in (p.read_text(encoding='utf-8').splitlines() if p.is_file() else []):
        parts = ln.split('\t')
        if len(parts) >= 4:
            try:
                out.append((float(parts[1]), float(parts[2]), parts[3]))
            except ValueError:
                pass
    return out


def timeline(r, sid, x, dur, comments=None, promise=None):
    """The scene's tweens (the region's code; tl and S come from the page). Times follow the voice when its words are
    found, else shares of the scene; the Telegram plate keeps at least ~1.8 s on screen."""
    t2 = comments if comments is not None else min(.85, dur * .16)
    tw = t2 + .05
    tp = promise if promise is not None and promise > tw else max(tw + .6, dur * .33)
    tc = tp + .8
    tl_ = tc + .45
    tg = max(tl_ + .3, min(tc + 1.0, dur - 1.8))
    if tg > dur - 1.5:   # a short ending: the card, the lock and the plate come sooner, the plate stays ≥ 1.5 s
        tg = max(tw + .5, dur - 1.5)
        tc = min(tc, max(tw + .2, tg - .8))
        tl_ = min(tl_, max(tc + .2, tg - .35))
        tp = min(tp, max(tw + .1, tc - .3))
    js = [f"    const q = s => document.querySelector('#{r} ' + s), t0 = S('{sid}').start;",
          "    tl.fromTo(q('.gcta-h1'), {opacity:.3, y:30, filter:'blur(10px)'}, {opacity:1, y:0, filter:'blur(0px)', duration:.38, ease:'power3.out'}, t0);",
          f"    tl.fromTo(q('.gcta-h2'), {{opacity:0, y:20, filter:'blur(8px)'}}, {{opacity:1, y:0, filter:'blur(0px)', duration:.4, ease:'power3.out'}}, t0 + {t2:.2f});",
          f"    tl.fromTo(q('.gcta-win'), {{opacity:0, y:80, scale:.96}}, {{opacity:1, y:0, scale:1, duration:.5, ease:'power3.out'}}, t0 + {tw:.2f});"]
    if x.get('window'):
        js += [f"    tl.fromTo(q('.gcta-pic'), {{scale:1}}, {{scale:1.08, duration:{max(1.0, dur - tw):.2f}, ease:'none'}}, t0 + {tw:.2f});",
               f"    if (q('.gcta-play')) {{ tl.fromTo(q('.gcta-play'), {{opacity:0, scale:.4}}, {{opacity:1, scale:1, duration:.45, ease:'back.out(1.7)'}}, t0 + {tp:.2f});",
               f"      tl.to(q('.gcta-play'), {{scale:1.08, duration:.25, yoyo:true, repeat:3, ease:'sine.inOut'}}, t0 + {tp + .45:.2f}); }}",
               f"    if (q('.gcta-label')) tl.fromTo(q('.gcta-label'), {{opacity:0, y:16}}, {{opacity:1, y:0, duration:.4, ease:'power3.out'}}, t0 + {tp + .45:.2f});",
               f"    tl.fromTo(q('.gcta-pc'), {{opacity:0, y:80}}, {{opacity:1, y:0, duration:.5, ease:'power3.out'}}, t0 + {tc:.2f});"]
    else:
        js.append(f"    if (q('.gcta-pr')) tl.fromTo(q('.gcta-pr'), {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.4, ease:'power3.out'}}, t0 + {tc:.2f});")
    js += [f"    tl.fromTo(q('.gcta-chip-lock'), {{opacity:0, scale:.6}}, {{opacity:1, scale:1, duration:.45, ease:'back.out(1.7)'}}, t0 + {tl_:.2f});",
           f"    tl.fromTo(q('.gcta-tg'), {{opacity:0, y:60, scale:.96}}, {{opacity:1, y:0, scale:1, duration:.5, ease:'power3.out'}}, t0 + {tg:.2f});",
           f"    tl.fromTo(q('.gcta-tgi'), {{scale:.55, rotation:-14}}, {{scale:1, rotation:0, duration:.45, ease:'back.out(1.8)'}}, t0 + {tg + .1:.2f});",
           f"    tl.fromTo(q('.gcta-shine'), {{x:-260, opacity:1}}, {{x:1100, opacity:1, duration:.9, ease:'power2.inOut'}}, t0 + {tg + .55:.2f});",
           f"    tl.set(q('.gcta-shine'), {{opacity:0}}, t0 + {tg + 1.5:.2f});",
           f"    tl.to(q('.gcta-go'), {{x:7, duration:.22, yoyo:true, repeat:3, ease:'sine.inOut'}}, t0 + {tg + .7:.2f});"]
    return '\n'.join(js)


def regions(d, sid, start, end, x):
    """(css, markup inside the scene clip, code) for the regions «CSS/SCENES/CODE <sid>» of broll/index.html."""
    r = f'{sid}-cta'
    comments, promise = beats_of(words_of(d), start, end)
    return (CSS.replace('{r}', r).strip(), markup(r, x),
            '  {\n' + timeline(r, sid, x, end - start, comments, promise) + '\n  }')


def write_scene(index, sid, css, inner, code):
    """Put the ending into the scene's regions of a page (the builder's copy or the order's broll/index.html)."""
    page = Path(index).read_text(encoding='utf-8')
    a, b = f'/* BEGIN CSS {sid} */', f'/* END CSS {sid} */'
    i, j = page.index(a), page.index(b)
    page = page[:i + len(a)] + '\n' + css + '\n' + page[j:]
    a, b = f'<!-- BEGIN SCENES {sid} -->', f'<!-- END SCENES {sid} -->'
    i, j = page.index(a), page.index(b)
    region = page[i:j]
    m = re.search(rf'<div id="{re.escape(sid)}" class="clip"[^>]*>', region)
    if not m:
        raise ValueError(f'нет клипа сцены {sid}')
    page = page[:i] + f'{a}\n  {m.group(0)}\n' + '\n'.join('    ' + ln for ln in inner.splitlines()) + '\n  </div>\n  ' + page[j:]
    a, b = f'/* BEGIN CODE {sid} */', f'/* END CODE {sid} */'
    i, j = page.index(a), page.index(b)
    page = page[:i + len(a)] + '\n' + code + '\n  ' + page[j:]
    Path(index).write_text(page, encoding='utf-8')


def preview(d, out_dir):
    """A standalone page of the ending (the order's assets + fonts) to render without the whole video."""
    d, out_dir = Path(d), Path(out_dir)
    x = data(d)
    if not x:
        raise SystemExit('нет годного gift/plan.json и gift/gift.md')
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'assets' / 'cta').mkdir(parents=True, exist_ok=True)
    pic = d / 'broll' / 'assets' / 'cta' / 'teaser.jpg'
    if pic.is_file():
        (out_dir / 'assets' / 'cta' / 'teaser.jpg').write_bytes(pic.read_bytes())
    for f in ('gsap.min.js', 'fonts'):
        src = d / 'broll' / 'assets' / f
        if src.is_dir():
            import shutil
            shutil.copytree(src, out_dir / 'assets' / f, dirs_exist_ok=True)
        elif src.is_file():
            (out_dir / 'assets' / f).write_bytes(src.read_bytes())
    css, inner, code = regions(d, 'E99', 0.0, 5.75, x)
    page = f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1920">
<script src="assets/gsap.min.js"></script>
<style>
@font-face{{font-family:Inter;src:url('assets/fonts/inter-latin-wght-normal.woff2') format('woff2');font-weight:100 900;unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2190-21FF,U+2212,U+2215}}
@font-face{{font-family:Inter;src:url('assets/fonts/inter-cyrillic-wght-normal.woff2') format('woff2');font-weight:100 900;unicode-range:U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}}
*{{box-sizing:border-box}} html,body{{margin:0;width:1080px;height:1920px;overflow:hidden;background:#f7f5f1}}
.clip{{position:absolute;inset:0;width:100%;height:100%;overflow:hidden}} .cta{{position:absolute;inset:0;overflow:hidden}}
{css}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="5.75" data-width="1080" data-height="1920">
  <div id="E99" class="clip" data-start="0" data-duration="5.75" data-track-index="1">
{inner}
  </div>
</div>
<script>
(function(){{
  const tl = gsap.timeline({{paused:true}});
  window.T = {{scenes: {{E99: {{start: 0, end: 5.75, duration: 5.75}}}}}};
  const S = id => window.T.scenes[id];
{code}
  (window.__timelines = window.__timelines || {{}})['main'] = tl;
}})();
</script>
</body></html>
'''
    (out_dir / 'index.html').write_text(page, encoding='utf-8')
    return {'ok': True, 'page': str(out_dir / 'index.html'), 'data': x}


def main(argv):
    if len(argv) >= 2 and argv[0] == 'data':
        print(json.dumps(data(argv[1]), ensure_ascii=False, indent=1))
    elif len(argv) >= 3 and argv[0] == 'preview':
        print(json.dumps(preview(argv[1], argv[2]), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
