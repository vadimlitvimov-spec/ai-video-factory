"""Carousel mode, test format (owner 2026-10-05): our carousel on the skeleton of a donor carousel, in the approved
look (trial laya6ab / vibe5: heroine photos, Inter Tight right on the photo, real site screenshots in a browser card).

    crs new <slug> <instagram-url>   donor slides + meta into the order (the Instagram browser must be running:
                                     the launcher starts it)
    crs new <slug> <youtube-url>     a video donor (owner 2026-10-08): the order at once, the video comes with fetch
    crs fetch <slug>                 the video donor: speech, time-stamped frame sheets and meta (tools/yt_fetch.py);
                                     the speech is also notes/donor-text.md. run.py calls it first (minutes for a long
                                     video — not inside the panel's mailbox)
    crs frame <slug> <seconds>       one large frame of the video donor -> donor/frames/frame-<t>.jpg
    crs status <slug>
    crs shot <slug> <key> <url> [x,y,w,h]   real screenshot of a public page -> shots/<key>-card.jpg (+ -top.png,
                                     -grid.jpg with ready crops), optionally only a part of the first screen (the
                                     product's interface); a crop of a page shot before is cut from its saved screen
    crs logo <slug> <key> <url>      the tool's real logo from its site -> shots/<key>-logo.png
    crs preview <slug>               slides.json -> fitted slides, stills, checks (review/preview/, review/checks.json)
    crs render <slug>                HyperFrames render of the checked slides -> out/
  light mode (owner 2026-10-10: «по такой же структуре, как лёгкий режим»; the slides are published as mp4):
    crs regions <slug>               the photo of every slide and the place (box) of its library insert -> slides.json,
                                     review/regions.json (run by lite.py after the director's plan)
    crs slide <slug> <n>             one slide with its insert (inserts/sNN.html) and crab (inserts/sNN-crab.html),
                                     stills at several moments + the checks of that slide (builders run it in parallel)
    crs clip <slug> <key> <start> <end> [x,y,w,h] [video-url]   a few seconds of the donor video (or of a public
                                     video file) as a sprite the insert plays -> media/<key>-clip.jpg/.json
    crs live <slug> <key> <url> [x,y,w,h]   a few seconds of a live page as a sprite -> media/<key>-live.jpg/.json

Cards (owner 2026-10-20, «да внедряй вариант 1»): a new order (job.json layout "cards") has the heroine's photo only on
the cover (the headline big at the bottom on a dark shade, the AI niche's news card) and the ending; the slides between
are cream cards of the blog — number, the tool, the headline, up to three paragraphs and the window in all the room under
them (templates/cards.css, anim-cards.js); `crs regions` measures that room. Older orders keep the photo layout.
The agent writes only text (slides.json); positions come from LAYOUTS, one per photo, taken from the slides the owner
approved. Owner 2026-10-11: each account supplies its own nick, bio and photo packs; new accepts
--account ID and --brief-file PATH, while orders without brand keep the approved HTML unchanged.
preview refuses text or a card on the heroine (her mask, tools/mask_photos.py), text off the frame or on
other text. Runs as factory under the Factory interpreter (Playwright). Prints one JSON object.
"""
import argparse
import base64
import concurrent.futures
import datetime
import functools
import hashlib
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

CODE = Path(__file__).resolve().parents[1]
TPL = CODE / 'templates'
JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')
DONORS = Path('/srv/video-factory/projects/carousel-donors')
BROWSERS = '/var/lib/video-factory/browsers'
FACTORY_PY = '/opt/video-factory/venv/bin/python'
# photo packs of the heroine (owner 2026-10-12: «подключай к каруселям»): a pack = its photos + keepout.json (masks and
# tone, tools/mask_photos.py) + objects.json (extra/clear rects, the cat or another object) + layout.json (the places
# below for its photos); job.json photo_pack picks one, an order without it keeps the first pack (templates/photos)
PACKS = Path('/srv/video-factory/projects/carousel-mode/photo-packs')
# the pool of covers and endings (owner 20.10: «все паки объединить в один и поочерёдно будут идти обложка и концовка»,
# «из разных мест, зима с зимой»): photo-packs/_pool holds every pool photo as <pack>--<photo>.png (a link into its pack)
# with the packs' masks merged, and pool.json — the covers and the endings, each with its place (the pack) and winter, an
# ending with its text places (lite, tools/photo_pool.py). A new order gets the least used cover and ending (job.json
# cover_photo, cta_photo) while pool.json is ready; the packs stay for older orders
POOL = PACKS / '_pool'
# owner 26.10, four new heroines: an account card's photo_pool names its heroine's own pool (photo-packs/_pool-<name>,
# her covers and endings only, tools/photo_pool.py --pool); a card without it keeps the shared _pool of the first heroine
POOL_NAME = re.compile(r'_pool(-[a-z0-9]{2,20})?')
PHOTO_DIR, KEEPOUT_FILE = TPL / 'photos', TPL / 'keepout.json'
STAGE5_PY = '/srv/video-factory/projects/stage5/venv/bin/python'  # PIL + numpy + onnxruntime (masks, pack maps)
HYPERFRAMES = 'hyperframes@0.8.61'
# slides rendered at once × Chrome workers each: 8.10 on the 8 cores 7 slides took 116 s one by one with 4 workers,
# 89 s four at once with 2 (frames the same: PSNR inf / 50 dB)
RENDER_SLIDES, RENDER_WORKERS = 4, '2'
# owner 28.10 «как у Кирилла» (@kirill.leeks: slides of 10 s, built by ~1.5 s, then still; the cover a picture),
# variant Б of the preview: the 12 s render plays ×1.4 (built by 1.4–1.9 s instead of 2–2.6), the finished slide stays
# still up to SLIDE_S; the cover goes out as slide-01.jpg (its mp4 stays for the panel). Was 27.10: 12 s + 30 s still
SLIDE_S, PACE = 12, 1.4
W, H = 1080, 1350
SAFE = (24, 24, W - 24, 1262)  # everything but the footer stays inside; the footer text starts at ~1272
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
ACCOUNT = re.compile(r'[a-z0-9][a-z0-9-]{1,31}')
BRIEF_MAX_BYTES = 64 * 1024
YOUTUBE = re.compile(r'^https://(?:(?:www\.|m\.)?youtube\.com/(?:shorts/|live/|watch\?(?:[^#]*&)?v=)|youtu\.be/)'
                     r'([A-Za-z0-9_-]{11})(?:[/?&#].*)?$')  # the same as tools/yt_fetch.py
VIDEO_MAX_SLIDES = 10  # a video has no slides to count: cover + bridge + one slide a point of substance + ending
WATER_SECONDS = 75     # owner 2026-10-08: «проверку на воду, если ролик дольше 75 секунд»
# light mode (2026-10-10): inserts from the carousel library (adapted from the own B-roll scene library), the crab rig
LIB = Path('/srv/video-factory/projects/carousel-mode/library')
LITE_TPL = TPL / 'lite'  # crab.js, crab-actions.js, live-win/live-page, ins-kit.js
# owner 10.10: «такие большие оконные вставки нам не нужны… а это окошко грамотно, аккуратно вписывается» (~400×300);
# L stays only for old plans and means M
INS_SIZES = {'S': ((400, 300), (380, 280), (420, 260), (360, 260)),
             'M': ((460, 380), (440, 360), (480, 320), (420, 340), (400, 300))}
# a prompt window may be large (owner 10.10, «7 промптов»: «окно могло бы быть больше, чтобы раскрыть промпт»)
INS_SIZES['L'] = ((520, 560), (500, 520), (480, 480), (460, 440), (440, 400))
SLIDE_TIMES = (1.4, 2.8, 5.0, 9.0)            # s: stills of one slide for its builder (5.0 = the published still)
CRAB_TIMES = (1.5, 3.0, 5.0, 7.0, 9.0, 11.0)  # s: where the crab is checked against the heroine and the text
MEDIA_REF = re.compile(r'assets/(media|lib)/([A-Za-z0-9][\w.-]{0,120})')
CLIP_MAX_S, CLIP_FRAMES, CLIP_COLS, CLIP_FRAME = 6.0, 72, 8, 640
CLIP_MIN_S = 1.0  # owner 10.10: «фрагмент в 1–1,5 секунды — не такая проблема, просто если есть возможность — до 3–4 секунд»
os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', BROWSERS)  # the Factory's browsers, not ~/.cache

# ---------- layouts (slide px), from the approved slides ----------
# item: text = left, top, accent size; body = (left, top) or None (under the title), width, max height;
# card = left, top, width, max height; cue = css position.
ITEM = {
    # body heights grew 5.10 with the 34 px text (owner: «шрифт маленький, тяжело читать»), down to the heroine's head
    # the second paragraph has no place here: `spot()` finds it on the photo (owner 6.10: «текст может разбиваться
    # на несколько абзацев в разных местах… изображения будут разные, так что текст может гулять»)
    '03-sofa-laptop': {'burns': [(-200, -120, 1060, 760), (560, 1000, 640, 420)], 'text': (54, 96, 86),
                       'body': (None, 500, 200), 'card': (608, 330, 440, 520), 'cue': 'right:56px;bottom:96px'},
    '02-kitchen-tea': {'burns': [(-260, 820, 1180, 700), (600, 1060, 620, 380)], 'text': (54, 904, 76),
                       'body': (None, 520, 150), 'card': (44, 44, 510, 460), 'cue': 'right:56px;bottom:96px'},
    '04-windowsill': {'burns': [(300, -100, 900, 760), (560, 640, 700, 420)], 'text': (448, 96, 86),
                      'body': (None, 560, 150), 'card': (36, 110, 400, 360), 'cue': 'right:48px;top:820px'},
    '05-notebook-rug': {'burns': [(-220, -150, 1520, 640), (500, 150, 760, 520), (540, 960, 640, 420)],
                        'text': (54, 92, 80), 'body': ((648, 300), 400, 230), 'card': (636, 948, 404, 300),
                        'cue': 'right:48px;top:560px'},
    '01-table-laptop': {'burns': [(-120, -80, 1320, 760), (-160, 860, 760, 520)], 'text': (56, 98, 86),
                        'body': (None, 560, 170), 'card': (46, 946, 440, 316), 'cue': 'right:56px;bottom:96px'},
}
ITEM_ORDER = ['03-sofa-laptop', '02-kitchen-tea', '04-windowsill', '05-notebook-rug', '01-table-laptop']
COVER = {'photo': '01-table-laptop', 'burns': [(-120, -80, 1320, 720), (560, 1020, 620, 360)],
         'slots': [(62, 98, 58), (56, 152, 100), (110, 244, 88), (396, 326, 88)], 'cue': 'right:56px;bottom:96px'}
CTA = {'photo': '06-cat-in-arms', 'burns': [(-180, -140, 1440, 640), (480, 1000, 700, 420)],
       'card': (556, 1036, 476, 224)}  # a 3-line reply at the 5.10 font sizes is ~210 px; the footer starts at 1272
CARD_KINDS = {'site', 'note', 'prompt', 'claude', 'telegram', 'comment', 'beforeafter', 'chat', 'fan', 'handoff', 'lib'}
# 5.10 owner on DZ0HbGwift1: «слов много, а практичного результата мало», «текст до сих пор мелкий» — body 170 → 90
LIMITS = {'kicker': 30, 'accent': 22, 'title': 30, 'body': 90, 'result': 45, 'cue': 20, 'aside': 70, 'line': 26, 'word': 14}
HELP_PAGE = re.compile(r'(^|\.)(support|help|docs|developer|developers|learn)\.|/(docs|help|articles?|support|kb|faq)(/|$)', re.I)
GENERIC_LATIN = {'ai', 'api', 'ok', 'pdf', 'url', 'crm', 'seo', 'smm', 'ui', 'ux', 'it', 'vpn', 'gpt', 'llm', 'faq',
                 'diy', 'kpi', 'roi', 'pro', 'web', 'app', 'apps', 'bot', 'chat', 'prompt', 'mvp', 'b2b', 'b2c', 'id'}
BODY_TYPES = ('item', 'bridge')  # bridge = slide 2, the hook opened up (owner's examples 5.10); drawn like an item
# the light ending (owner 10.10, variant Б) on the cat-in-arms photo; a pack's layout.json may move it (cta.lite)
CTA_LITE = {'kicker': [60, 64, 46], 'word': [54, 100], 'promise': {'right': 44, 'bottom': 110, 'width': 440, 'size': 56}}
PACK = None  # the pack the layouts above come from (None = the first pack)
# cards (owner 2026-10-20 «да внедряй вариант 1»; the AI niche: «первая — фотография с текстом внизу, остальное — просто
# карточки»): the heroine on the cover and the ending, cream cards of the blog inside, the window under the text in all
# the room left. job.json layout "cards" (new orders); orders without it keep the photo layout byte for byte
CARDS = False
CARD_CRAB = (620, 1182, 7)   # a card's crab stands in the footer, between the nickname and «листай» (x, y, px)
# owner 20.10: «намного содержательнее посты могут быть, места больше, где можно развернуться» — up to 3 paragraphs;
# 27.10 style Б1 (owner after @kirill.leeks: «нет огромного конспекта», «берём Б1»): a tag over the headline, the
# headline in two short lines (kicker — the name or the step, accent — what it gives), the main word under a brush
# (mark), one or two sentences under it; the window and the row under it show the rest
CARD_LIMITS = {'kicker': 24, 'accent': 26, 'line': 24, 'body': 170, 'tag': 16, 'mark': 26}
CARD_BODY_TOTAL = 190        # chars of a card's paragraphs together
CARD_SLOT_MIN = 380          # px: the window's place under the text
CARD_SLOT_MIN_ROW = 320      # px: … when the row stands under the window
ROW_MAX = 4
CARD_TEXT_BOTTOM = 1160      # px: a card's text ends above the footer
COVER_CUE = 'right:58px;bottom:96px'


def use_pack(job, data):
    """The order's photo pack: job.json photo_pack = a pack under photo-packs/, or "pack/" = the pack agent's working
    copy in the order; none = the first pack. Every crs command loads one order, so the layouts are swapped once."""
    global ITEM, ITEM_ORDER, COVER, CTA, PHOTO_DIR, KEEPOUT_FILE, PACK
    pack = (data or {}).get('photo_pack')
    if not pack or pack == PACK:
        return
    if isinstance(pack, str) and POOL_NAME.fullmatch(pack):  # a pool: the order's own cover and ending (a cards order)
        try:
            pool = json.loads((PACKS / pack / 'pool.json').read_text(encoding='utf-8'))
            cover = next(e for e in pool['covers'] if e['photo'] == data.get('cover_photo'))
            cta = next(e for e in pool['ctas'] if e['photo'] == data.get('cta_photo'))
        except (OSError, ValueError, KeyError, StopIteration) as e:
            raise Fail(f'пул фото: нет обложки {data.get("cover_photo")} или концовки {data.get("cta_photo")} ({e!r})')
        ITEM, ITEM_ORDER = {}, []
        COVER = {'photo': cover['photo'], 'burns': [], 'slots': [], 'cue': COVER_CUE}
        CTA = {'photo': cta['photo'], 'burns': [], 'card': None, **{k: cta[k] for k in ('lite', 'shift', 'burn') if k in cta}}
        d = PACKS / pack
    else:
        d = job / 'pack' if pack == 'pack/' else PACKS / pack
        try:
            lay = json.loads((d / 'layout.json').read_text(encoding='utf-8'))
            ITEM, ITEM_ORDER, COVER, CTA = lay['item'], lay['item_order'], lay['cover'], lay['cta']
        except (OSError, ValueError, KeyError) as e:
            raise Fail(f'фото-пак {pack}: layout.json не читается или без item/item_order/cover/cta ({e})')
    PHOTO_DIR, KEEPOUT_FILE, PACK = d, d / 'keepout.json', pack
    keepout.cache_clear()
    free_map.cache_clear()
    card_face.cache_clear()


def next_pool(packs='*', name=POOL.name):
    """(cover, ending) of the pool `name` for a new order, None while pool.json is not ready: the least used cover (of
    the least used place on a tie), then the least used ending from another place — a winter cover only with a winter
    ending and back (owner 20.10: «обложки и концовки по очереди, из разных мест, зима с зимой»). Orders of a pack count
    with its cover and ending (the shared pool only); packs limits the places to the account's list."""
    try:
        pool = json.loads((PACKS / name / 'pool.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not pool.get('ready'):
        return None
    mine = lambda e: not e.get('off') and (packs == '*' or e['place'] in packs)
    covers, ctas = [e for e in pool['covers'] if mine(e)], [e for e in pool['ctas'] if mine(e)]
    used, places, lays = {}, {}, {}
    for f in JOBS.glob('*/job.json'):
        if f.parent.name.startswith('selftest-'):  # test orders do not count
            continue
        try:
            data = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        pack = data.get('photo_pack')
        if pack == name:
            pair = (data.get('cover_photo'), data.get('cta_photo'))
        elif name == POOL.name and isinstance(pack, str) and pack != 'pack/' and not POOL_NAME.fullmatch(pack):
            if pack not in lays:
                try:
                    lay = json.loads((PACKS / pack / 'layout.json').read_text(encoding='utf-8'))
                    lays[pack] = (f'{pack}--{lay["cover"]["photo"]}', f'{pack}--{lay["cta"]["photo"]}')
                except (OSError, ValueError, KeyError, TypeError):
                    lays[pack] = ()
            pair = lays[pack]
        else:
            continue
        for p in pair:
            if isinstance(p, str):
                used[p] = used.get(p, 0) + 1
                places[p.split('--')[0]] = places.get(p.split('--')[0], 0) + 1
    rank = lambda group: lambda e: (used.get(e['photo'], 0), places.get(e['place'], 0), group.index(e))
    for cover in sorted(covers, key=rank(covers)):
        winter = bool(cover.get('winter'))
        pair = [e for e in ctas if bool(e.get('winter')) == winter and e['photo'] != cover['photo']
                and (winter or e['place'] != cover['place'])]
        if pair:
            return cover['photo'], min(pair, key=rank(ctas))['photo']
    return None


def next_pack(packs='*'):
    """The least used ready pack, then by name; packs limits the choice to the account's list."""
    ready = []
    for f in sorted(PACKS.glob('*/layout.json')):
        if packs != '*' and f.parent.name not in packs:
            continue
        try:
            if json.loads(f.read_text(encoding='utf-8')).get('ready'):
                ready.append(f.parent.name)
        except (OSError, ValueError):
            continue
    if not ready:
        return None
    used = dict.fromkeys(ready, 0)
    for f in JOBS.glob('*/job.json'):
        if f.parent.name.startswith('selftest-'):  # test orders do not count
            continue
        try:
            pack = json.loads(f.read_text(encoding='utf-8')).get('photo_pack')
        except (OSError, ValueError):
            continue
        if pack in used:
            used[pack] += 1
    return min(ready, key=lambda p: (used[p], p))

HEAD = '''<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=1080, height=1350">
<title>{title}</title>
<script src="assets/gsap.min.js"></script>
<script src="assets/mascot.js"></script>
<link rel="stylesheet" href="assets/carousel.css">
{extra}</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="12" data-width="1080" data-height="1350">
  <div id="slide" class="clip" data-start="0" data-duration="12" data-track-index="0">
    <div id="photo" class="photo"></div>
'''
TAIL = '''    <div id="foot" class="foot"><span>блог про ИИ-инструменты<br>простым языком</span><span>@demo_creator</span></div>
  </div>
</div>
<script>
{anim}
</script>
</body>
</html>
'''
ARROW = ('<svg width="40" height="22" viewBox="0 0 46 24"><path d="M2 12h40M31 3l11 9-11 9" fill="none" stroke="#f3e9a6" '
         'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>')
# a cards slide: the cream card instead of the photo (CARDS)
HEAD_CARD = HEAD.replace('class="clip" data-start', 'class="clip card-slide" data-start').replace(
    '    <div id="photo" class="photo"></div>\n', '    <div class="bg"></div>\n')
ARROW_DARK = ARROW.replace('#f3e9a6', '#d9661c')
TG_ICON = ('<svg class="tgi" viewBox="0 0 240 240"><circle cx="120" cy="120" r="120" fill="#2aabee"/><path d="M54 117l114-44c5-2 '
           '10 1 8 9l-19 92c-1 6-5 8-11 5l-29-22-14 14c-2 2-3 3-6 3l2-30 55-50c2-2 0-3-3-1l-68 43-29-9c-6-2-6-6 1-9z" fill="#fff"/></svg>')
MARK_OK = ('<span class="ic ok"><svg width="14" height="12" viewBox="0 0 14 12"><path d="M2 6.5l3.5 3.5L12 2" fill="none" '
           'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></span>')
MARK_NO = ('<span class="ic no"><svg width="12" height="12" viewBox="0 0 12 12"><path d="M2 2l8 8M10 2l-8 8" '
           'stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></span>')
MARK_DOT = '<span class="ic dot">•</span>'
CL_PLUS = ('<svg width="27" height="27" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14" fill="none" stroke="#0b0b0b" '
           'stroke-width="1.6" stroke-linecap="round"/></svg>')
CL_CHEVRON = ('<svg width="16" height="16" viewBox="0 0 24 24"><path d="M6 9l6 6 6-6" fill="none" stroke="#898781" '
              'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
CL_SEND = ('<svg width="25" height="25" viewBox="0 0 24 24"><path d="M12 19V5M5.5 11.5L12 5l6.5 6.5" fill="none" '
           'stroke="#fff" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/></svg>')


class Fail(Exception):
    pass


class Args(argparse.ArgumentParser):
    def error(self, message):
        raise Fail('неверные аргументы: ' + message)


def parse_new(argv):
    ap = Args(prog='crs new', add_help=False, allow_abbrev=False)
    ap.add_argument('slug')
    ap.add_argument('url')
    ap.add_argument('--account')
    ap.add_argument('--brief-file')
    return vars(ap.parse_args(argv))


def read_account(account):
    """Read only the account card; crs has its own interpreter, without the network package."""
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        raise Fail('аккаунт: 2–32 знака, строчные латинские буквы, цифры и дефис')
    path = Path(os.environ.get('NET_DATA', '/srv/video-factory/network')) / 'accounts.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        raise Fail(f'не читается карточка аккаунта {account}: accounts.json ({e})')
    if not isinstance(data, dict) or not isinstance(data.get('accounts'), list):
        raise Fail('accounts.json: нужен объект со списком accounts')
    card = next((c for c in data['accounts'] if isinstance(c, dict) and c.get('id') == account), None)
    if card is None:
        raise Fail(f'нет аккаунта {account} в accounts.json')
    if card.get('status') == 'paused':
        raise Fail(f'аккаунт {account} на паузе')
    if card.get('status') not in ('pilot', 'live'):
        raise Fail(f'аккаунт {account}: status должен быть pilot или live')
    if not isinstance(card.get('nick'), str) or not re.fullmatch(r'[A-Za-z0-9._]{1,30}', card['nick']):
        raise Fail(f'аккаунт {account}: нужен nick без @')
    if not isinstance(card.get('bio'), str) or not card['bio'].strip():
        raise Fail(f'аккаунт {account}: нужна строка bio для подвала')
    packs = card.get('photo_packs')
    if packs != '*' and not (isinstance(packs, list) and packs and all(isinstance(p, str) for p in packs)):
        raise Fail(f'аккаунт {account}: photo_packs должен быть "*" или списком id паков')
    own = card.get('photo_pool')
    if own is not None and not (isinstance(own, str) and POOL_NAME.fullmatch(own) and (PACKS / own / 'pool.json').is_file()):
        raise Fail(f'аккаунт {account}: photo_pool — пул героини _pool-<имя> с pool.json')
    return card


def new_options(account=None, brief_file=None):
    """Validate new flags before downloading or creating an order; keep the brief's exact bytes."""
    card = read_account(account) if account is not None else None
    brief = None
    if brief_file is not None:
        try:
            path = Path(brief_file)
            if not path.is_absolute():
                raise Fail('бриф: нужен абсолютный путь --brief-file')
            if not path.is_file():
                raise Fail('бриф: нужен обычный файл --brief-file')
            with path.open('rb') as f:
                brief = f.read(BRIEF_MAX_BYTES + 1)
        except (OSError, ValueError, TypeError) as e:
            raise Fail(f'бриф не читается: {e}')
        if len(brief) > BRIEF_MAX_BYTES:
            raise Fail('бриф больше 64 КБ')
    name = (card or {}).get('photo_pool') or POOL.name  # owner 26.10: a new heroine's account — her own pool
    pool = next_pool(card['photo_packs'] if card else '*', name)
    if pool:  # owner 20.10: the cover and the ending from the pool
        pack = name
        extra = {'photo_pack': pack, 'cover_photo': pool[0], 'cta_photo': pool[1], 'layout': 'cards'}
    elif name != POOL.name:  # never the first heroine's packs on another heroine's account
        raise Fail(f'аккаунт {account}: пул фото героини {name} ещё не включён (photo_pool.py --pool {name} ready)')
    else:
        pack = next_pack(card['photo_packs']) if card else next_pack()
        extra = {'photo_pack': pack, 'layout': 'cards'}  # owner 20.10: new orders are cards (CARDS)
    if card:
        if pack is None:
            raise Fail(f'аккаунт {account}: нет готовых фото-паков из photo_packs')
        extra.update(account=account, brand={'nick': card['nick'], 'bio': card['bio']})
    return extra, brief


def save_brief(job, brief):
    if brief is None:
        return
    notes = job / 'notes'
    notes.mkdir(exist_ok=True)
    tmp = notes / '.network-brief.md.partial'
    tmp.write_bytes(brief)
    tmp.replace(notes / 'network-brief.md')


def job_brand(job):
    path = job / 'job.json'
    return json.loads(path.read_text(encoding='utf-8')).get('brand') if path.is_file() else None


def tail_html(data, animation):
    """The legacy tail stays byte-identical; escape the snapshot and turn bio newlines into breaks."""
    rendered = TAIL.format(anim=animation)
    brand = (data or {}).get('brand')
    if not brand:
        return rendered
    bio = html.escape(brand['bio'], quote=False).replace('\n', '<br>')
    nick = html.escape(brand['nick'], quote=False)
    footer = f'    <div id="foot" class="foot"><span>{bio}</span><span>@{nick}</span></div>'
    return rendered.replace(TAIL.splitlines()[0], footer, 1)


def out(value, code=0):
    print(json.dumps(value, ensure_ascii=False, indent=1))
    sys.exit(code)


def job_dir(slug):
    if not SLUG.fullmatch(slug or ''):
        raise Fail('неверный slug')
    return JOBS / slug


def log(job, event, **data):
    with (job / 'log.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                            'event': event, **data}, ensure_ascii=False) + '\n')


def load_job(slug):
    global CARDS
    job = job_dir(slug)
    if not (job / 'job.json').is_file():
        raise Fail(f'нет заказа {slug}')
    data = json.loads((job / 'job.json').read_text(encoding='utf-8'))
    CARDS = data.get('layout') == 'cards'  # every crs command loads one order: its layout is set once
    use_pack(job, data)
    return job, data


def save_job(job, data):
    tmp = job / '.job.json.partial'
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(job / 'job.json')


def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)


def ffmpeg(*args):
    p = run(['ffmpeg', '-v', 'error', '-y', *args])
    if p.returncode:
        raise Fail('ffmpeg: ' + p.stderr.strip()[-600:])


# ---------- text ----------
NBSP_WORDS = re.compile(r'(?<![\wЀ-ӿ])([вкусоияВКУСОИЯ]|на|за|из|не|по|до|от|но|же|ли|бы|во|со|ко|об|для|без|при|про)\s+', re.U)


def text(value, rich=False):
    """Escaped text; rich keeps <b>…</b> and <br>. Short words stick to the next one (as on the approved slides)."""
    value = str(value or '').strip()
    s = html.escape(value, quote=False)
    if rich:
        s = re.sub(r'&lt;(/?)b&gt;', r'<\1b>', s)
        s = re.sub(r'&lt;br\s*/?&gt;', '<br>', s)
    s = NBSP_WORDS.sub(lambda m: m.group(1) + '&nbsp;', s)
    return s


def words(value, cls):
    return ' '.join(f'<span class="w {cls}">{text(w)}</span>' if cls else f'<span class="w">{text(w)}</span>'
                    for w in str(value).split())


def accent(value):
    return f'<span class="w br">[</span> {words(value, "bi")} <span class="w br">]</span>'


def h(name, left, top, size, inner, maxw=None, right=None):
    pos = f'right:{right}px' if right is not None else f'left:{left}px'
    maxw = maxw or (W - 40 - (left if right is None else right))
    return (f'    <div class="h" data-chk="text" data-name="{name}" data-fit="{name}" data-maxw="{maxw}" '
            f'style="{pos};top:{top}px;font-size:{size}px">{inner}</div>\n')


def burns(rects):
    return ''.join(f'    <div class="burn" style="left:{l}px;top:{t}px;width:{w}px;height:{hh}px"></div>\n'
                   for l, t, w, hh in rects)


def cue(value, pos, at=2.8, size=34):
    if not value:
        return ''
    return (f'    <div id="cue" class="cue" data-chk="text" data-name="подводка" style="{pos};font-size:{size}px" '
            f'data-in="{at}" data-fx="left">{text(value)}\n      {ARROW}</div>\n')


# ---------- cards ----------
def fan_icon(title):
    t = (title or '').lower()
    if 'рилс' in t or 'reel' in t or 'видео' in t:
        return ('<span class="fic" style="background:#141414"><svg viewBox="0 0 24 24" width="30" height="30">'
                '<path d="M8 5v14l11-7z" fill="#fff"/></svg></span>')
    if 'карусел' in t or 'слайд' in t:
        return ('<span class="fic" style="background:#d97757"><svg viewBox="0 0 24 24" width="30" height="30">'
                '<rect x="3" y="5" width="13" height="14" rx="2" fill="#fff"/><rect x="18" y="7" width="3" height="10" rx="1" '
                'fill="#fff" opacity=".6"/></svg></span>')
    if 'telegram' in t or 'телеграм' in t or 'пост' in t:
        return '<span class="fic" style="background:none">' + TG_ICON.replace('class="tgi"', 'width="56" height="56"') + '</span>'
    return '<span class="fic" style="background:#f3e9a6"><svg viewBox="0 0 24 24" width="28" height="28"><circle cx="12" cy="12" r="5" fill="#141414"/></svg></span>'


def card_html(card, left, top, width, maxh, job):
    kind = card.get('kind')
    common = f'data-chk="card" data-name="карточка" data-maxh="{maxh}" style="left:{left}px;top:{top}px;width:{width}px'
    if kind == 'site':
        key = card.get('shot', '')
        if not (job / 'shots' / f'{key}-card.jpg').is_file():
            raise Fail(f'нет скриншота {key}: сначала crs shot {job.name} {key} <url>')
        label = card.get('label') or urllib.parse.urlsplit(card.get('url', '')).hostname or key
        label = re.sub(r'^www\.', '', label)
        return (f'    <div class="site" {common}" data-in="1.0" data-fx="pop">\n'
                f'      <div class="bar"><i></i><i></i><i></i><b>{text(label)}</b></div>\n'
                f'      <div class="view"><img src="assets/shot-{key}.jpg" data-zoom="1.07" data-at="1.4"></div>\n'
                f'    </div>\n')
    if kind == 'note':
        rows = card.get('rows') or []
        parts = []
        for i, r in enumerate(rows):
            if not r.get('t') and r.get('s'):  # the main words go big: the agent hid the donor's steps in grey «s» (6.10)
                r = {**r, 't': r['s'], 's': ''}
            mark = {'ok': MARK_OK, 'no': MARK_NO, 'num': f'<span class="ic dot" style="font-size:19px;font-weight:800">{i + 1}</span>'}.get(
                r.get('mark'), MARK_DOT)
            sub = f'<div class="sub">{text(r.get("s"), True)}</div>' if r.get('s') else ''
            parts.append(f'      <div class="row" style="align-items:flex-start" data-in="{1.3 + .3 * i:.1f}" data-fx="left">{mark}'
                         f'<div><div style="font-size:1em;font-weight:700;line-height:1.2">{text(r.get("t"), True)}</div>{sub}</div></div>\n')
        body = '      <div class="sep"></div>\n'.join(parts)
        # the rows' size is fitted to the card place (FIT_JS): 6.10 the agent tore «справа» and «триггеры» out of
        # the donor's steps into the text to make 4 steps fit
        return (f'    <div class="ui" data-fit="карточка" {common};padding:16px 18px;font-size:27px" data-in="1.0" data-fx="pop">\n'
                f'      <div class="meta" style="margin-bottom:12px"><b>{text(card.get("title"))}</b>'
                + (f' · {text(card.get("meta"))}' if card.get('meta') else '') + '</div>\n' + body + '    </div>\n')
    if kind == 'claude':  # the claude.ai prompt box, rebuilt from its own measurements on 6.10 (light theme), ×1.6
        body = re.sub(r'\[([^\[\]]{1,60})\]', r'<span class="ph">\1</span>', text(card.get('text'), True))
        return (f'    <div class="cl" {common}" data-in="1.0" data-fx="pop">\n'
                f'      <div class="cl-in">{body}</div>\n'
                f'      <div class="cl-bar"><span class="cl-ico">{CL_PLUS}</span><span class="cl-sp"></span>'
                f'<span class="cl-model">{text(card.get("model") or "Opus 5.5")}{CL_CHEVRON}</span>'
                f'<span class="cl-send">{CL_SEND}</span></div>\n    </div>\n')
    if kind == 'prompt':  # [what to fill in] stands out, like the donors' prompts (DduNyxADVAM, 6.10)
        body = re.sub(r'\[([^\[\]]{1,60})\]', r'<span class="ph">\1</span>', text(card.get('text'), True))
        return (f'    <div class="ui" {common};padding:16px 18px" data-in="1.0" data-fx="pop">\n'
                f'      <div class="meta"><b>{text(card.get("title") or "промпт")}</b> · скопируй</div>\n'
                f'      <div class="prompt">{body}</div>\n    </div>\n')
    if kind == 'telegram':
        return (f'    <div class="ui" {common};padding:18px 20px" data-in="1.25" data-fx="pop">\n'
                f'      <div style="display:flex;gap:16px;align-items:center">{TG_ICON}\n'
                f'        <div style="flex:1"><div class="ttl" style="font-size:26px">{text(card.get("title"))}</div>'
                f'<div class="sub" style="font-size:21px">{text(card.get("sub"))}</div></div>\n      </div>\n    </div>\n')
    if kind == 'fan':  # formats fanned like playing cards (owner's idea 5.10: «три вставки веером как карты»)
        items = (card.get('items') or [])[:3]
        cw, ch = round(width * .37), round(width * .37 * 1.35)  # narrow and spread: the top card hid the others' text
        box_h = ch + 44
        angles = {1: [0], 2: [-7, 7], 3: [-10, 0, 10]}[max(1, len(items))]
        shifts = {1: [0], 2: [-.2, .2], 3: [-.31, 0, .31]}[max(1, len(items))]
        cards = []
        for i, it in enumerate(items):
            z = 3 if angles[i] == 0 else 1
            cards.append(f'      <div class="fan-card" data-fan="{angles[i]}" data-dx="{round(width * shifts[i])}" '
                         f'style="left:{(width - cw) // 2}px;top:20px;width:{cw}px;height:{ch}px;z-index:{z}">'
                         f'{fan_icon(it.get("t", ""))}<b>{text(it.get("t"))}</b><span>{text(it.get("s"), True)}</span></div>\n')
        return (f'    <div class="fan" data-chk="card" data-name="карточка" data-maxh="{maxh}" '
                f'style="left:{left}px;top:{top}px;width:{width}px;height:{box_h}px">\n' + ''.join(cards) + '    </div>\n')
    if kind == 'handoff':  # the pixel Claude crab carries a card into an app (owner's idea 5.10: «краб переносит карточку в Notion»)
        rows = (card.get('rows') or [])[:2]
        row_h, head_h, lane_h = 44, 40, 92  # compact: fits the 300 px card places with 2 rows
        new_y = 14 + head_h + len(rows) * row_h
        lane_y = new_y + row_h + 6
        fly_x1 = width - 32 - 150
        doc = '<span class="hdoc"></span>'
        body = ''.join(f'      <div class="hand-row">{doc}{text(r, True)}</div>\n' for r in rows)
        return (f'    <div class="ui hand" {common};padding:14px 16px" data-in="1.0" data-fx="pop">\n'
                f'      <div class="hand-head"><span class="nlogo">{text((card.get("app") or "N")[:1])}</span><b>{text(card.get("app") or "Notion")}</b>'
                f' · {text(card.get("title") or "идеи")}</div>\n{body}'
                f'      <div class="hand-row new" data-in="2.55" data-fx="pop">{doc}{text(card.get("item"), True)}</div>\n'
                f'      <div class="hand-lane" style="height:{lane_h}px"></div>\n'
                f'      <div class="hand-fly" id="fly" style="left:16px;top:{lane_y - 34}px">{text(card.get("item"), True)}</div>\n'
                f'      <div id="mascot"></div>\n    </div>\n'
                f'    <script>window.__slideExtra = function (tl) {{\n'
                f'      const m = Mascot(tl, "#mascot", {{x: 16, y: {lane_y + 10}, px: 5}});\n'
                f'      m.walk(1.25, {16 + fly_x1}, 1.1);\n'
                f'      tl.fromTo("#fly", {{x: 0}}, {{x: {fly_x1}, duration: 1.1, ease: "none", immediateRender: false}}, 1.25);\n'
                f'      tl.to("#fly", {{y: {new_y - lane_y + 34}, x: 0, opacity: 0, duration: .35, ease: "power2.in"}}, 2.35);\n'
                f'      m.pose(2.6, "cheer"); m.hop(2.65); m.pose(3.2, "idle"); m.alive(3.2, 11.6);\n'
                f'    }};</script>\n')
    if kind == 'chat':  # what you type and what you get: the practical result in the app's own shape (5.10)
        return (f'    <div class="ui chat" {common};padding:14px 16px" data-in="1.0" data-fx="pop">\n'
                f'      <div class="meta"><b>{text(card.get("app") or "Claude")}</b> · {text(card.get("meta") or "пример")}</div>\n'
                f'      <div class="ask" data-in="1.5" data-fx="left">{text(card.get("ask"), True)}</div>\n'
                f'      <div class="answer" data-in="2.1">{text(card.get("answer"), True)}</div>\n    </div>\n')
    if kind == 'beforeafter':
        rows = lambda items: ''.join(f'<li>{text(x, True)}</li>' for x in (items or [])[:3])
        return (f'    <div class="ui ba" {common};padding:16px 18px" data-in="1.0" data-fx="pop">\n'
                + (f'      <div class="ba-metric">{text(card.get("metric"))}</div>\n' if card.get('metric') else '')
                + f'      <div class="ba-col was"><b>было</b><ul>{rows(card.get("before"))}</ul></div>\n'
                f'      <div class="ba-col now" data-in="1.7" data-fx="left"><b>стало</b><ul>{rows(card.get("after"))}</ul></div>\n'
                '    </div>\n')
    if kind == 'comment':
        reply = card.get('reply')
        nick = html.escape((job_brand(job) or {}).get('nick', 'demo_creator'), quote=False)
        return (f'    <div class="ui" {common};padding:16px 18px" data-in="1.25" data-fx="pop">\n'
                f'      <div style="display:flex;gap:12px;align-items:flex-start"><div class="av" style="background:#c7b29c">Т</div>'
                f'<div style="flex:1"><div class="meta"><b>твой_ник</b> · только что</div>'
                f'<div style="font-size:30px;margin-top:3px">{text(card.get("word"))}</div></div></div>\n'
                + (f'      <div style="display:flex;gap:10px;margin:12px 0 0 56px" data-in="2.0"><img src="assets/face.png" '
                   f'style="flex:none;width:34px;height:34px;border-radius:50%;object-fit:cover"><div><div class="meta" '
                   f'style="font-size:18px"><b>{nick}</b> · автор</div><div style="font-size:24px;line-height:1.25;'
                   f'margin-top:2px">{text(reply, True)}</div></div></div>\n' if reply else '') + '    </div>\n')
    raise Fail(f'неизвестная карточка {kind}; можно: {", ".join(sorted(CARD_KINDS))}')


# ---------- slides ----------
def item_blocks(s, lay):
    """Rough boxes of the headline, the first paragraph and the card (before rendering): what the second paragraph
    has to keep clear of."""
    left, top, size = lay['text']
    y = top + 50 + size + 10 + (68 if s.get('title') else 0)
    head = (left, top, min(W - 36, left + 8 + max(26 * len(str(s.get('kicker') or '')),
                                                 round(.56 * size * len(str(s.get('accent') or ''))) + size,
                                                 25 * len(str(s.get('title') or '')))), y)
    (at, bw, bh) = lay['body']
    bl, bt = at if at else (left + 4, y)
    ps = paras(s)
    blocks = [head, (bl, bt, bl + bw, bt + (min(bh, para_h(ps[0], bw)) if ps else 0))]
    card = s.get('card')
    if isinstance(card, dict) and card.get('kind') == 'lib':  # light mode: the insert's own place (crs regions)
        if card.get('box'):
            l, t, w, h_ = card['box']
            blocks.append((l, t, l + w, t + h_))
    elif card and lay.get('card'):
        cl, ct, cw, ch = lay['card']
        blocks.append((cl, ct, cl + cw, ct + min(ch, card_need(s['card']) + 20)))
    return tuple(blocks)


def item_html(s, n, job):
    lay = ITEM[s['photo']]
    left, top, size = lay['text']
    maxw = W - 36 - left
    out_ = burns(lay['burns'])
    y = top
    if s.get('kicker'):
        out_ += h('надпись', left + 4, y, 52, words(s['kicker'], 'rg'), maxw)
    y += 50
    out_ += h('акцент', left, y, size, accent(s['accent']), maxw)
    y += size + 10
    if s.get('title'):
        out_ += h('название', left + 4, y, 50, '<span class="w lt">→</span> ' + words(s['title'], ''), maxw)
        y += 68
    (at, bw, bh) = lay['body']
    ps = paras(s)
    bl, bt = at if at else (left + 4, y)
    cue_css = lay['cue']
    taken = list(item_blocks(s, lay))
    if len(ps) > 1:
        busy = item_blocks(s, lay)
        place = spot(s['photo'], ps[1], busy, busy[1])
        if place is None:  # nowhere free: one paragraph after the other, the checks then ask to shorten
            ps = ['<br>'.join(ps)]
        else:
            l2, t2, w2, h2 = place
            taken.append((l2, t2, l2 + w2, t2 + para_h(ps[1], w2)))
            out_ += burns([(l2 - 140, t2 - 100, w2 + 280, para_h(ps[1], w2) + 200)])  # the same soft shade as the text places
            out_ += (f'    <div class="p" data-chk="text" data-name="абзац 2" data-fit="абзац 2" data-maxh="{h2}" '
                     f'style="left:{l2}px;top:{t2}px;width:{w2}px;font-size:38px" data-in="1.6">{text(ps[1], True)}</div>\n')
            cue_css = cue_after(cue_css, busy[1], (l2, t2, l2 + w2, t2 + para_h(ps[1], w2)), busy[2:])
    if ps or s.get('result'):
        inner = text(ps[0], True) if ps else ''
        if s.get('result'):  # «Результат: …» of the owner's examples (course blocks), one line under the text
            inner += ('<br>' if inner else '') + f'<span class="res">результат: {text(s["result"], True)}</span>'
        out_ += (f'    <div class="p" data-chk="text" data-name="текст" data-fit="текст" data-maxh="{bh}" '
                 f'style="left:{bl}px;top:{bt}px;width:{bw}px;font-size:38px" data-in=".9">{inner}</div>\n')
    if (s.get('card') or {}).get('kind') == 'lib':
        out_ += ins_html(s, n, job)
    elif s.get('card') and lay.get('card'):
        cl, ct, cw, ch = lay['card']
        out_ += card_html(s['card'], cl, ct, cw, ch, job)
    if s.get('logo'):  # next to the headline
        head = taken[0]
        out_ += logo_html(s['logo'], s['photo'], taken + [cue_box(cue_css)], (min(W - 48 - LOGO, head[2] + 24), head[1]), job)
    # owner 10.10: «вопросы возле стрелки — в текстовый блок, а где стрелка — просто надпись „листай“, как на обложке»
    out_ += cue('листай' if lite(job) else s.get('cue'), cue_css)
    return out_


def cover_html(s, job):
    lay = COVER
    out_ = burns(lay['burns'])
    lines = s['lines']
    taken = []
    for i, line in enumerate(lines):
        left, top, size = lay['slots'][i]
        kind = line.get('k', 'big')
        inner = accent(line['t']) if kind == 'accent' else words(line['t'], 'rg' if kind == 'small' else '')
        px = size if kind != 'small' else 58
        out_ += h(f'строка {i + 1}', left, top, px, inner)
        taken.append((left, top, min(W - 36, left + round(.56 * px * len(line['t'])) + (px if kind == 'accent' else 0)),
                      top + round(px * 1.1)))
    left, top, size = lay['slots'][len(lines) - 1]
    if s.get('aside'):
        aleft = max(lay['slots'][len(lines) - 1][0], 300)
        out_ += (f'    <div class="aside" data-chk="text" data-name="пояснение" style="left:{aleft + 4}px;top:{top + size}px" '
                 f'data-in="1.2">{text(s["aside"], True)}</div>\n')
        taken.append((aleft, top + size, W - 36, top + size + 50 * (1 + len(re.sub(r'<[^>]+>', '', s['aside'])) // 34)))
    busy = taken + [cue_box(lay['cue'])]
    lib = (s.get('card') or {}).get('kind') == 'lib'
    if lib:  # light mode: a library insert by the headline (the product's screen, the tool's intro card…)
        out_ += ins_html(s, 1, job)
        if s['card'].get('box'):
            l, t, w, h_ = s['card']['box']
            busy.append((l, t, l + w, t + h_))
    shot = (cover_shot_html(s['shot'], s.get('label') or s['shot'], s['photo'], busy, (W - 48 - 400, taken[-1][3] + 30), job)
            if s.get('shot') and not lib else '')
    if shot:  # «эти сферы взорвали интернет»: the thing itself, as the donor's first seconds show it (8.10)
        out_ += shot
    elif s.get('logo'):  # under the headline on the right, like the donors' tile next to the heroine
        out_ += logo_html(s['logo'], s['photo'], busy, (W - 48 - LOGO, taken[-1][3] + 40), job)
    out_ += cue(s.get('cue') or 'листай', lay['cue'], 1.5, 44)
    return out_


def image_size(path):
    p = run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0',
             str(path)])
    w, h = (int(v) for v in p.stdout.strip().split(',')[:2])
    return w, h


def cover_shot_html(key, label, photo, busy, anchor, job):
    """The product's real screen on the cover in a browser card (owner 8.10 chose it over a sticker), in a free place
    near the headline (place()); '' when none is free."""
    src = job / 'shots' / f'{key}-card.jpg'
    if not src.is_file():
        raise Fail(f'нет скриншота {key}: сначала crs shot {job.name} {key} <url>')
    w0, h0 = image_size(src)
    r = place(photo, tuple((w, round(w * h0 / w0) + 38) for w in (440, 400, 360, 320)), tuple(busy), anchor,  # + the bar
              SAFE[1] + 12)
    if not r:
        return ''
    left, top, w, h = r
    return (f'    <div class="site" data-chk="card" data-name="снимок" style="left:{left}px;top:{top}px;width:{w}px;'
            f'height:{h}px" data-in="1.0" data-fx="pop">\n'
            f'      <div class="bar"><i></i><i></i><i></i><b>{text(label)}</b></div>\n'
            f'      <div class="view"><img src="assets/shot-{key}.jpg" data-zoom="1.07" data-at="1.4"></div>\n'
            f'    </div>\n')


def cta_html(s, job):
    lay = CTA
    out_ = burns(lay['burns'])
    if lite(job):  # owner 10.10 (variant Б): no comment card — «пиши [слово] / в комментариях» in one style and the
        # promise as a white column on the dark trousers, where the card was; the head leaves ~290 px for the top lines
        # a pack moves these to its own ending photo (layout.json cta.lite); the first pack keeps the approved places
        cl = {**CTA_LITE, **(lay.get('lite') or {})}
        (kl, top, ks), (wl, ws) = cl['kicker'], cl['word']
        kicker = str(s.get('kicker') or '')
        if kicker:
            out_ += h('надпись', kl, top, ks, words(kicker, 'rg'))
            top += round(ks * 1.13)
        out_ += h('акцент', wl, top, ws, '<span class="w">пиши</span> ' + accent(s.get('word') or ''))
        out_ += h('в комментариях', wl, top + round(ws * .88), ws, words('в комментариях', ''))
        if s.get('promise'):
            p = cl['promise']
            pos = ';'.join(f'{k}:{p[k]}px' for k in ('left', 'right', 'top', 'bottom') if k in p)
            out_ += (f'    <div class="h" data-chk="text" data-name="обещание" style="{pos};width:{p["width"]}px;'
                     f'font-size:{p["size"]}px;white-space:normal;line-height:1.06">{words(s["promise"], "rg")}</div>\n')
        return out_
    kicker = str(s.get('kicker') or '')
    two = len(kicker) > 34  # owner 6.10: «а хочешь больше разобраться в каждом и определиться, какой тебе нужен?»
    if kicker and not two:
        out_ += h('надпись', 60, 96, 56, words(kicker, 'rg'))
    elif kicker:  # a question in two lines above «пиши [ слово ]»
        out_ += (f'    <div class="h" data-chk="text" data-name="надпись" style="left:60px;top:96px;width:960px;'
                 f'font-size:50px;white-space:normal;line-height:1.02">{words(kicker, "rg")}</div>\n')
    y = 150 + (54 if two else 0)  # the heroine's hair starts ~300 px down on the cat-in-arms photo
    if s.get('word'):  # «пиши [ слово ]» — the approved a6 ending and the owner's keyword CTAs
        out_ += h('акцент', 54, y, 96 if two else 108, '<span class="w">пиши</span> ' + accent(s['word']))
    else:
        out_ += h('акцент', 54, y, 96, accent(s['accent']))
    if s.get('aside'):
        out_ += h('пояснение', None, y + (96 if two else 108), 46, f'<span class="w lt">{text(s["aside"])}</span>', W - 100, right=44)
    if s.get('card'):
        cl, ct, cw, ch = lay['card']
        out_ += card_html(s['card'], cl, ct, cw, ch, job)
    return out_


# ---------- cards (CARDS, owner 2026-10-20) ----------
@functools.lru_cache(None)
def card_face(photo):
    """The heroine's face on a photo — the top band of her mask (the upper 45 % of her upper half) with one cell of
    margin: the cards cover lays its headline on the dark shade over her body, never over her face. The pack's "extra"
    rects are not used here: the pack agents marked passers-by, columns and parts of her body with them (pack 14's cover
    would have no free line at all). (cells, box, figure) — box None when she is not on the photo; figure = (top, bottom)
    of her whole mask."""
    data = json.loads(KEEPOUT_FILE.read_text(encoding='utf-8'))
    objects = KEEPOUT_FILE.parent / 'objects.json'
    obj = json.loads(objects.read_text(encoding='utf-8')) if objects.is_file() else {}
    cell = data['cell']
    clear = (obj.get('clear') or {}).get(photo) or []
    cells = [(y, x) for y, x0, x1 in data['photos'].get(photo) or [] for x in range(x0, x1, cell)
             if not any(l <= x < r and t <= y < b for l, t, r, b in clear)]
    face, fig = set(), None
    if cells:
        top, bottom = min(y for y, _ in cells), max(y for y, _ in cells) + cell
        band = top + (bottom - top) * .225
        face = {(y + dy, x + dx) for y, x in cells if y < band for dy in (-cell, 0, cell) for dx in (-cell, 0, cell)}
        fig = (top, bottom)
    if not face:
        return frozenset(), None, None
    ys, xs = [y for y, _ in face], [x for _, x in face]
    return frozenset(face), (min(xs), min(ys), max(xs) + cell, max(ys) + cell), fig


def cover_card_place(s, photo):
    """Where the cards cover's headline goes: 'low' — at the bottom on the dark shade (the niche's news card the owner
    described); the photo moves up so the heroine stands above the text (owner 20.10: «где лицо героини я бы подтягивал
    вверх/вниз, чтобы текст на ней не был»): by what clears all of her, at most 400 px, her head ≥ 120 px under the top,
    on the mask's cell grid; a dark band is left under the text. 'high' (text at the top, photo in place) only when even
    the moved photo leaves the face under the text. (where, rough box, shift px)."""
    lines = s.get('lines') or []
    aside = re.sub(r'<[^>]+>', '', str(s.get('aside') or ''))
    hh = round(len(lines) * 96 * .98) + ((28 + 46 * max(1, math.ceil(len(aside) * 20 / (W - 128)))) if aside else 0)
    hh += 126 if s.get('logos') else 0  # Б1: the tools' logo tiles over the headline
    _, face, fig = card_face(photo)
    low = (64, H - 176 - hh, W - 64, H - 176)
    if face is None:
        return 'low', low, 0
    shift = max(0, min(fig[1] + 20 - low[1], fig[0] - 120, 400))
    shift -= shift % keepout()[0]
    if face[3] - shift + 24 <= low[1]:
        return 'low', low, shift
    high = (64, 84, W - 64, 84 + hh)
    if high[3] + 24 <= face[1]:
        return 'high', high, 0
    return 'low', low, shift  # neither is clear of the face: the check says so (a shorter headline goes lower)


def cover_card_html(s, job):
    """The cards cover: the heroine's photo, a dark shade, the headline in big bold lines (the accent line in butter),
    the subline, the tool's logo tile in a free place and «листай»."""
    where, box, shift = cover_card_place(s, s['photo'])
    mark = str(s.get('mark') or '')
    at = next((i for i, x in enumerate(s.get('lines') or []) if mark and mark_re(mark).search(str(x.get('t') or ''))), -1)
    lines = ''.join(f'<span class="ln">{marked(x["t"], mark if i == at else "", "ac" if x.get("k") == "accent" else "")}</span>'
                    for i, x in enumerate(s.get('lines') or []))
    sub = (f'<div class="cv-sub" data-chk="text" data-name="пояснение" data-in=".6">{text(s["aside"], True)}</div>'
           if s.get('aside') else '')
    tiles = ''.join(f'<span class="{"dark" if logo_light(job / "shots" / f"{k}-logo.png") else ""}" data-in="{.45 + .08 * i:.2f}" '
                    f'data-fx="pop"><img src="assets/logo-{k}.png"></span>'
                    for i, k in enumerate(s.get('logos') or []) if (job / 'shots' / f'{k}-logo.png').is_file())
    tiles = f'<div class="cv-logos" data-chk="card" data-name="логотипы">{tiles}</div>' if tiles else ''
    out_ = ''
    if shift:  # the photo moved up: its lower edge fades into the dark band under the headline
        fade = 'linear-gradient(180deg,#000 calc(100% - 260px),transparent)'
        out_ += (f'    <style>#photo{{top:-{shift}px;bottom:{shift}px;-webkit-mask-image:{fade};mask-image:{fade}}}'
                 '</style>\n')
    out_ += (f'    <div class="shade-{"b" if where == "low" else "t"}{" solid" if shift else ""}"></div>\n'
             f'    <div class="cv {where}">{tiles}<div class="h" data-chk="text" data-name="заголовок" data-fitw="{W - 128}">{lines}'
             f'</div>{sub}</div>\n')
    if s.get('logo') and not tiles:
        anchor = (W - 48 - LOGO, 112) if where == 'low' else (W - 48 - LOGO, box[3] + 40)
        out_ += logo_html(s['logo'], s['photo'], (box, cue_box(COVER_CUE)), anchor, job, shift)
    return out_ + cue(s.get('cue') or 'листай', COVER_CUE, .9, 42)


def cta_card_html(s, job):
    """The cards ending: a shade from above; the question, «Пиши «слово»» and «в комментариях» in the pack's places for
    the ending (cta.lite), bold like the cover; the promise — the pack's white paragraph (owner 10.10, variant Б)."""
    cl = {**CTA_LITE, **(CTA.get('lite') or {})}
    (kl, top, ks), (wl, ws) = cl['kicker'], cl['word']
    shift = CTA.get('shift') or 0
    out_ = ''
    if shift:  # a pool ending (tools/photo_pool.py): the photo moved down, the question stays off the heroine; its upper
        # edge fades into a dark band under the text — the cover's way, upside down
        fade = 'linear-gradient(0deg,#000 calc(100% - 260px),transparent)'
        out_ += (f'    <style>#photo{{top:{shift}px;bottom:-{shift}px;-webkit-mask-image:{fade};mask-image:{fade}}}'
                 '</style>\n')
    out_ += f'    <div class="shade-t{" solid" if shift else ""}"></div>\n'
    if CTA.get('burn'):  # the pool ending's promise on a light place: a soft shade under it
        out_ += burns([CTA['burn']])
    kicker = str(s.get('kicker') or '')
    if kicker:
        out_ += (f'    <div class="h ct ct-q" data-chk="text" data-name="надпись" data-fitw="{W - kl - 40}" '
                 f'style="left:{kl}px;top:{top}px;font-size:{ks}px"><span class="ln">{words(kicker, "")}</span></div>\n')
        top += round(ks * 1.16)
    # Б1 (27.10): «Пиши в комментариях» with the brush, then the word on the orange plate — about the height the big
    # «Пиши «слово»» + «в комментариях» took, so the packs' places still hold
    line = round(ws * .7)
    out_ += (f'    <div class="h ct ct-w" data-chk="text" data-name="в комментариях" data-fitw="{W - wl - 40}" '
             f'style="left:{wl}px;top:{top}px;font-size:{line}px"><span class="ln"><span class="w">Пиши</span> '
             f'<span class="u"><span class="w">в</span> <span class="w">комментариях</span>{BRUSH_SVG}</span></span></div>\n')
    top += round(line * 1.26)
    # the plate as big as the preview's (≈ 1.2 of the pack's word size) but ending 30 px above the heroine's face
    _, face, _ = card_face(s['photo']) if s.get('photo') else (None, None, None)
    room = (face[1] + shift - 30 - top) if face else H
    big = max(round(ws * .7), min(round(ws * 1.2), round(room / 1.3)))
    out_ += (f'    <div class="ct-plate" data-chk="text" data-name="акцент" data-in=".5" data-fx="pop" '
             f'style="left:{wl}px;top:{top}px;font-size:{big}px">«{text(s.get("word") or "")}»</div>\n')
    if s.get('promise'):
        p = cl['promise']
        pos = ';'.join(f'{k}:{p[k]}px' for k in ('left', 'right', 'top', 'bottom') if k in p)
        out_ += (f'    <div class="ct ct-p" data-chk="text" data-name="обещание" data-in=".9" style="{pos};'
                 f'width:{p["width"] + 60}px;font-size:{round(p["size"] * .8)}px">{text(s["promise"], True)}</div>\n')
    return out_


def tool_name(s):
    """The tool of a card's logo as the slide writes it («mirofish» → «MiroFish»); '' when the slide does not name it."""
    key = re.sub(r'[^a-z0-9]', '', str(s.get('logo') or '').lower())
    if not key:
        return ''
    said = re.sub(r'<[^>]+>', ' ', ' '.join(str(s.get(k) or '') for k in ('kicker', 'accent', 'title')) + ' '
                  + ' '.join(paras(s)))
    toks = re.findall(r'[A-Za-z0-9][A-Za-z0-9.+-]*', said)
    for size in (1, 2, 3):
        for i in range(len(toks) - size + 1):
            name = ' '.join(toks[i:i + size]).rstrip('.')
            if re.sub(r'[^a-z0-9]', '', name.lower()) == key:
                return name
    return ''


def card_body_html(s, n, job, total):
    """A cards slide (bridge / item): the number and the tool on top; the tag, the headline in two lines (Б1 27.10: the
    kicker — the name or the step, the accent — what it gives, both near-black, the main word under the brush), one or
    two sentences; then the window in all the room left — the library insert, or a dashed place until the director
    decides (a slide whose see says «нет окна» keeps its text in the middle) — and the row under it. No photo."""
    ps = paras(s)
    card = s.get('card') or {}
    lib = card.get('kind') == 'lib'
    # until the director's plan (crs regions writes review/regions.json) a slide keeps a place for its window unless its
    # see says «нет окна»; after it only a slide with a window has one
    planned = (job / 'review' / 'regions.json').is_file()
    window = lib or (not planned and not re.match(r'\s*нет\s+окна', str(s.get('see') or ''), re.I))
    tool = ''
    if s.get('logo'):
        logo = job / 'shots' / f'{s["logo"]}-logo.png'
        if not logo.is_file():
            raise Fail(f'нет логотипа {s["logo"]}: сначала crs logo {job.name} {s["logo"]} https://<сайт инструмента>')
        tool = (f'<span class="c-tool{" dark" if logo_light(logo) else ""}" data-chk="card" data-name="логотип" '
                f'data-in=".15" data-fx="fade"><img src="assets/logo-{s["logo"]}.png">{text(tool_name(s))}</span>')
    mark, kick = mark_of(s), str(s.get('kicker') or '')
    in_kick = bool(mark) and bool(mark_re(mark).search(kick))
    head = ((f'<span class="c-l">{marked(kick, mark if in_kick else "")}</span>' if kick.strip() else '')
            + f'<span class="c-l">{marked(s.get("accent") or "", "" if in_kick else mark, "ac")}</span>')
    out_ = (f'    <div class="c-top"><span class="c-num" data-in=".05" data-fx="fade">{n:02d} / {total:02d}</span>{tool}</div>\n'
            f'    <div class="c-col{"" if window or s.get("row") else " no-ins"}">\n')
    if s.get('tag'):
        out_ += f'      <span class="c-tag" data-chk="text" data-name="метка" data-in=".05" data-fx="fade">{text(s["tag"])}</span>\n'
    out_ += f'      <div class="h c-h" data-chk="text" data-name="заголовок">{head}</div>\n'
    if s.get('title'):
        out_ += f'      <div class="c-title" data-chk="text" data-name="название" data-in=".35">→ {text(s["title"])}</div>\n'
    rows = [f'<p data-chk="text" data-name="абзац {k}" data-in="{.4 + .25 * (k - 1):.2f}">{text(p, True)}</p>'
            for k, p in enumerate(ps, 1)]
    if s.get('result'):
        rows.append(f'<p data-chk="text" data-name="результат" data-in="{.4 + .25 * len(ps):.2f}"><span class="res">'
                    f'результат: {text(s["result"], True)}</span></p>')
    if rows:
        out_ += '      <div class="c-p">' + ''.join(rows) + '</div>\n'
    if lib:
        f = job / 'inserts' / f's{n:02d}.html'
        inner = (f.read_text(encoding='utf-8') if f.is_file() else
                 f'<div class="ins-empty">окно {html.escape(str(card.get("sample") or ""))}</div>')
        out_ += (f'      <div class="c-slot">\n    <div id="ins" class="ins c-ins" data-chk="card" data-name="вставка" '
                 f'data-ins="{n}">\n{inner}\n    </div>\n      </div>\n')
    elif window:
        out_ += '      <div class="c-slot empty" data-chk="card" data-name="место окна">здесь будет окно</div>\n'
    if s.get('row'):
        out_ += row_html(s['row'], .75)
    return out_ + '    </div>\n'


BRUSH_SVG = ('<svg class="brush" viewBox="0 0 400 24" preserveAspectRatio="none"><path d="M6 15C90 7 230 5 394 10"/>'
             '<path class="thin" d="M30 20C140 14 260 13 370 16"/></svg>')
ROW_ARROW = ('<svg viewBox="0 0 48 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" '
             'stroke-linejoin="round"><path d="M3 15c10-9 24-9 38-2"/><path d="m35 8 7 5-8 4"/></svg>')
# the row's line icons (lucide shapes, 24-unit box) — the director names them in the plan (agent-lite/director.md)
ICONS = {
    'globe': '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    'file': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
    'zap': '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
    'palette': '<circle cx="13.5" cy="6.5" r="1"/><circle cx="17.5" cy="10.5" r="1"/><circle cx="8.5" cy="7.5" r="1"/><circle cx="6.5" cy="12.5" r="1"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.93 0 1.65-.75 1.65-1.69 0-.44-.18-.84-.44-1.13-.29-.29-.44-.65-.44-1.13a1.64 1.64 0 0 1 1.67-1.67h2c3.05 0 5.55-2.5 5.55-5.55C21.97 6.01 17.46 2 12 2z"/>',
    'chat': '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    'tool': '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    'eye': '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    'loop': '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
    'store': '<path d="m2 7 4.41-4.41A2 2 0 0 1 7.83 2h8.34a2 2 0 0 1 1.42.59L22 7"/><path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><path d="M2 7h20"/>',
    'spark': '<path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z"/>',
    'search': '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    'table': '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
    'mail': '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
    'calendar': '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    'code': '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
    'image': '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.09-3.09a2 2 0 0 0-2.82 0L6 21"/>',
    'video': '<path d="m22 8-6 4 6 4V8Z"/><rect x="2" y="6" width="14" height="12" rx="2"/>',
    'user': '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    'check': '<circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/>',
    'clock': '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    'folder': '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    'phone': '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/>',
    'money': '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/>',
    'chart': '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
    'lock': '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    'star': '<path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8-6.2-3.2-6.2 3.2L7 14.2 2 9.3l6.9-1z"/>',
}


def icon_svg(name):
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round">{ICONS.get(name) or ICONS["spark"]}</svg>')


def mark_re(mark):
    return re.compile(rf'(?<![\wЀ-ӿ]){re.escape(str(mark).strip())}(?![\wЀ-ӿ])', re.I)


def marked(value, mark, cls=''):
    """The words of value with the part equal to mark (whole words, case aside) under the brush (Б1)."""
    value = str(value or '')
    m = mark_re(mark).search(value) if str(mark or '').strip() else None
    if not m:
        return words(value, cls) if value.strip() else ''
    before, inner, after = value[:m.start()].strip(), m.group(0), value[m.end():].strip()
    return ((words(before, cls) + ' ' if before else '') + f'<span class="u">{words(inner, cls)}{BRUSH_SVG}</span>'
            + (' ' + words(after, cls) if after else ''))


def mark_of(s):
    """The slide's main word: its mark, else the whole kicker when it is short (the name of the tool or the step)."""
    if s.get('mark'):
        return str(s['mark'])
    k = str(s.get('kicker') or '').strip()
    return k if k and len(k) <= 24 else ''


def row_html(items, at):
    """The row under the window (Б1): «задача → инструмент → результат», nodes with line icons or logos, one may be
    the hot one (orange)."""
    out = []
    for i, it in enumerate(items[:ROW_MAX]):
        if i:
            out.append(f'<span class="c-arr" data-in="{at + .12 * i - .06:.2f}" data-fx="fade">{ROW_ARROW}</span>')
        inner = f'<img src="assets/logo-{it["logo"]}.png">' if it.get('logo') else icon_svg(it.get('icon'))
        out.append(f'<div class="c-node{" hot" if it.get("hot") else ""}" data-in="{at + .12 * i:.2f}" data-fx="pop">'
                   f'<div class="c-nb">{inner}</div><span>{text(it.get("label"))}</span></div>')
    return '      <div class="c-row">' + ''.join(out) + '</div>\n'


def card_tail(job, animation):
    """A card's footer: the heroine's round photo, the account's nick and bio, «листай» — and the slide's script."""
    brand = job_brand(job) or {}
    nick = html.escape(brand.get('nick') or 'demo_creator', quote=False)
    bio = html.escape(' '.join(str(brand.get('bio') or 'блог про ИИ-инструменты простым языком').split()), quote=False)
    foot = (f'    <div id="foot" class="c-foot"><img class="c-ava" src="assets/face.png"><div class="c-who" data-chk="foot" '
            f'data-name="ник"><b>@{nick}</b><span>{bio}</span></div><div id="cue" class="c-cue" data-chk="foot" '
            f'data-name="листай">листай {ARROW_DARK}</div></div>')
    return TAIL.format(anim=animation).replace(TAIL.splitlines()[0], foot, 1)


def anim_cards():
    return (TPL / 'anim-cards.js').read_text(encoding='utf-8')


CRAB_PAIR = re.compile(r'\bx\s*:\s*(-?\d+(?:\.\d+)?)\s*,\s*y\s*:\s*(-?\d+(?:\.\d+)?)')


def crab_to(page, nx, ny, px):
    """A crab file moved to (nx, ny) at px: the Crab() place and size are set, every other point of its motion (clone
    targets, origins) moves and scales with it and stays in the footer's band — a card's crab stands in the footer
    whatever the builder wrote."""
    m = re.search(r'Crab\([^{]*\{([^}]*)\}', page)
    p0 = CRAB_PAIR.search(m.group(1)) if m else None
    if not p0:
        return page
    k0 = re.search(r'\bpx\s*:\s*(\d+(?:\.\d+)?)', m.group(1))
    ox, oy, k = float(p0.group(1)), float(p0.group(2)), px / float(k0.group(1)) if k0 else 1.0

    def moved(q):
        x, y = nx + (float(q.group(1)) - ox) * k, ny + (float(q.group(2)) - oy) * k
        return f'x: {round(min(max(x, 430), 900))}, y: {round(min(max(y, ny - 30), ny + 30))}'
    page = CRAB_PAIR.sub(moved, page)
    if k0:
        return re.sub(r'(Crab\([^{]*\{[^}]*?\bpx\s*:\s*)\d+(?:\.\d+)?', rf'\g<1>{px}', page, count=1)
    return re.sub(r'(Crab\([^{]*\{)', rf'\g<1>px: {px}, ', page, count=1)


def paras(s):
    """The slide's text paragraphs: body is a string or a list of up to two (the second goes to another free place)."""
    body = s.get('body')
    items = body if isinstance(body, list) else [body]
    return [str(x) for x in items if x]


def card_need(card):
    """Rough card height (px) at ~420 px width, to give the tallest card the photo with the most room."""
    if not isinstance(card, dict):
        return 0

    def lines(s, per):
        s = str(s or '')
        return (-(-len(re.sub(r'<[^>]+>', '', s)) // per) + s.count('<br>')) if s else 0

    kind = card.get('kind')
    if kind == 'note':
        rows = [r for r in card.get('rows') or [] if isinstance(r, dict)]
        return 50 + sum(14 + 33 * max(1, lines(r.get('t') or r.get('s'), 24)) + 26 * lines(r.get('s') if r.get('t') else '', 32)
                        for r in rows)
    if kind == 'chat':  # calibrated 6.10: 51 + 73 chars measured 347 px on the 404 px place
        return 90 + 34 * (lines(card.get('ask'), 20) + lines(card.get('answer'), 22))
    if kind == 'prompt':
        return 60 + 30 * lines(card.get('text'), 28)
    if kind == 'claude':  # 150 chars measured 6–7 lines at 400 px (6.10)
        return 110 + 36 * lines(card.get('text'), 24)
    if kind == 'beforeafter':  # 1 + 3 rows measured 306 px
        return 150 + 40 * (len(card.get('before') or []) + len(card.get('after') or []))
    if kind == 'lib':
        return card['box'][3] if card.get('box') else INS_SIZES.get(card.get('size'), INS_SIZES['M'])[-1][1]
    return 280  # site, fan, handoff, telegram


def validate(spec):
    """Shape and limits of slides.json; fills in photos. Returns the list of slides."""
    slides = spec.get('slides') if isinstance(spec, dict) else None
    if not isinstance(slides, list) or not 3 <= len(slides) <= 12:
        raise Fail('slides.json: нужен {"slides": [...]} из 3–12 слайдов')
    if slides[0].get('type') != 'cover' or slides[-1].get('type') != 'cta':
        raise Fail('первый слайд — cover, последний — cta')
    problems = []
    # items without a photo get the least used item photos, cover's table last (order DeCtEfsitoQ: the table
    # chosen by the agent for one item came back for another and stood three times, the kitchen never)
    used = {p: 0 for p in ITEM_ORDER}
    if COVER['photo'] in used:  # a pack's cover photo need not be an item photo too (12.10: a close selfie)
        used[COVER['photo']] += 1
    for s in slides:
        if s.get('type') in BODY_TYPES and s.get('photo') in used:
            used[s['photo']] += 1
    def photo_at(j):  # the cover's and the ending's photos are the layout's own
        t = slides[j].get('type')
        return COVER['photo'] if t == 'cover' else CTA['photo'] if t == 'cta' else slides[j].get('photo')

    # owner 12.10 «чтобы две фотки одинаковые подряд не шли»: a photo equal to a neighbour's (the ending's too) is chosen anew
    clash = lambda i: any(photo_at(j) == slides[i].get('photo') for j in (i - 1, i + 1) if 0 <= j < len(slides))
    # the biggest card picks first, a photo with room for it (6.10: 4 donor steps landed on the windowsill's 360 px)
    for i in sorted(range(len(slides)), key=lambda i: -card_need(slides[i].get('card'))):
        s = slides[i]
        if CARDS:  # a card has no photo (owner 20.10)
            if s.get('type') in BODY_TYPES:
                s['photo'] = None
            continue
        if s.get('type') in BODY_TYPES and (s.get('photo') not in ITEM or clash(i)):
            if s.get('photo') in used:
                used[s['photo']] -= 1
            # never the same photo as the neighbours (selftest 5.10: bridge and item 1 both on the sofa)
            near = {photo_at(j) for j in (i - 1, i + 1) if 0 <= j < len(slides)}
            if (s.get('card') or {}).get('kind') == 'lib':  # light mode: a photo with a free place for the insert
                short = lambda p: 0 if ins_place(s, p) else 500
            else:
                short = lambda p: max(0, card_need(s.get('card')) - (ITEM[p]['card'] or (0, 0, 0, 0))[3])
            ps = paras(s)  # two paragraphs: a photo with a free place for the second one (the kitchen's text is at the bottom)
            nowhere = lambda p: len(ps) > 1 and spot(p, ps[1], item_blocks(s, ITEM[p]), item_blocks(s, ITEM[p])[1]) is None
            s['photo'] = min(ITEM_ORDER, key=lambda p: (p in near, short(p) > 0, nowhere(p), used[p], short(p),
                                                        ITEM_ORDER.index(p)))
            used[s['photo']] += 1
    limits = {**LIMITS, **CARD_LIMITS} if CARDS else LIMITS
    for n, s in enumerate(slides, 1):
        t = s.get('type')
        where = f'слайд {n}'
        if t == 'cover':
            if n != 1:
                problems.append(f'{where}: cover только первым')
            lines = s.get('lines') or []
            if not 2 <= len(lines) <= 4 or not all(isinstance(x, dict) and x.get('t') for x in lines):
                problems.append(f'{where}: lines — 2–4 строки {{"t": текст, "k": small|big|accent}}')
            for x in lines:
                if len(str(x.get('t', ''))) > limits['line']:
                    problems.append(f'{where}: строка «{x.get("t")}» длиннее {limits["line"]} знаков')
            s['photo'] = COVER['photo']
        elif t == 'cta':
            if n != len(slides):
                problems.append(f'{where}: cta только последним')
            s['photo'] = CTA['photo']
        elif t == 'item':
            pass  # photo assigned above
        elif t == 'bridge':
            if n != 2:
                problems.append(f'{where}: bridge (раскрытие крючка) только вторым слайдом')
        else:
            problems.append(f'{where}: type — cover, bridge, item или cta')
            continue
        if t in BODY_TYPES and not s.get('accent'):
            problems.append(f'{where}: нужен accent (главные 1–3 слова)')
        if t == 'cta' and not (s.get('accent') or s.get('word')):
            problems.append(f'{where}: концовке нужен word (слово в комментарии) или accent')
        body = s.get('body')
        most = 3 if CARDS else 2
        if isinstance(body, list) and not (1 <= len(body) <= most and all(isinstance(x, str) for x in body)):
            problems.append(f'{where}: body — строка или список из 1–{most} абзацев')
        total = sum(len(re.sub(r'<[^>]+>', '', p)) for p in paras(s))
        if CARDS and t in BODY_TYPES and total > CARD_BODY_TOTAL:
            problems.append(f'{where}: в абзацах вместе {total} знаков, на карточке — до {CARD_BODY_TOTAL}: убери воду или '
                            'повтор, второстепенные цифры и пункты — в content окна')
        ps = paras(s)
        first = re.sub(r'<[^>]+>', '', ps[0]).strip() if len(ps) > 1 else ''
        if first and not re.search(r'[.,;:!?…—–)»]$', first):  # owner 6.10: «нужно научиться» / «создавать скиллы…» — криво
            problems.append(f'{where}: первый абзац обрывается посреди фразы («…{first[-30:]}») — абзацы стоят в разных '
                            'местах кадра: дели на конце предложения или мысли (точка, запятая, двоеточие, тире)')
        for field, limit in limits.items():
            if t == 'cta' and field == 'kicker':
                limit = 70  # the closing question may take two lines (owner 6.10)
            for value in (paras(s) if field == 'body' else [s.get(field)]):
                value = re.sub(r'<[^>]+>', '', str(value or ''))
                if field != 'line' and len(value) > limit:
                    problems.append(f'{where}: {field} длиннее {limit} знаков ({len(value)})' +
                                    (' — раздели на абзацы: "body": ["…", "…"]' if field == 'body' and CARDS else
                                     ' — раздели на два абзаца: "body": ["…", "…"]' if field == 'body' else ''))
        card = s.get('card')
        if card is not None and (not isinstance(card, dict) or card.get('kind') not in CARD_KINDS):
            problems.append(f'{where}: card.kind — {", ".join(sorted(CARD_KINDS))}')
        if t == 'cover' and card and card.get('kind') != 'lib':
            problems.append(f'{where}: на обложке карточки нет')
        if isinstance(card, dict) and card.get('kind') == 'lib':
            if not isinstance(card.get('sample'), str) or card.get('size') not in INS_SIZES:
                problems.append(f'{where}: lib — нужны sample (образец библиотеки) и size S|M|L')
            box = card.get('box')
            if box is not None and not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, int) for v in box)):
                problems.append(f'{where}: lib.box — [left, top, width, height] в px (ставит crs regions)')
        if isinstance(card, dict) and card.get('kind') == 'comment' and len(str(card.get('reply') or '')) > 70:
            # 6.10: 72–82 chars made four lines (252 > 224 px) over the blog's footer
            problems.append(f'{where}: card.reply длиннее 70 знаков — карточка не влезет над подписью блога')
        if isinstance(card, dict) and card.get('kind') == 'chat':
            if not card.get('ask') or not card.get('answer'):
                problems.append(f'{where}: chat — нужны ask (что пишешь) и answer (что получаешь)')
            elif len(str(card['ask'])) > 70 or len(str(card['answer'])) > 90:
                problems.append(f'{where}: chat — ask до 70 знаков, answer до 90 (крупный шрифт)')
        if isinstance(card, dict) and card.get('kind') == 'claude' and len(str(card.get('text') or '')) > 180:
            problems.append(f'{where}: claude — промпт в окне до 180 знаков (суть); полный — в подарок')
        if isinstance(card, dict) and card.get('kind') == 'prompt' and len(str(card.get('text') or '')) > 160:
            problems.append(f'{where}: prompt — текст до 160 знаков (крупный шрифт); полный промпт — в подарок')
        if isinstance(card, dict) and card.get('kind') == 'fan':
            items = card.get('items') or []
            if not 2 <= len(items) <= 3 or not all(isinstance(x, dict) and x.get('t') for x in items):
                problems.append(f'{where}: fan — 2–3 карточки {{"t": название, "s": пояснение}}')
        if isinstance(card, dict) and card.get('kind') == 'handoff':
            if not card.get('item') or len(card.get('rows') or []) > 2:
                problems.append(f'{where}: handoff — нужен item (что краб переносит), rows — до 2 уже лежащих строк')
    if CARDS:  # Б1 (27.10): the cover shows the tools of the carousel — the logos the director gave the slides, in order
        seen = []
        for x in slides:
            if x.get('type') in BODY_TYPES and x.get('logo') and x['logo'] not in seen:
                seen.append(x['logo'])
        if len(seen) >= 2:
            slides[0]['logos'] = seen[:5]
        else:
            slides[0].pop('logos', None)
        for n, x in enumerate(slides, 1):
            m = str(x.get('mark') or '').strip()
            said = ' '.join(str(v or '') for v in [x.get('kicker'), x.get('accent')] + [y.get('t') for y in x.get('lines') or []])
            if m and not mark_re(m).search(said):
                problems.append(f'слайд {n}: mark «{m}» — слово или слова из заголовка (kicker / accent или строки обложки) '
                                'целиком, их подчеркнёт мазок')
            row = x.get('row')
            if row is not None and (not isinstance(row, list) or len(row) > ROW_MAX or not all(
                    isinstance(i, dict) and str(i.get('label') or '').strip() and len(str(i['label'])) <= 14 for i in row)):
                problems.append(f'слайд {n}: row — до {ROW_MAX} узлов {{"icon" | "logo", "label" до 14 знаков, "hot"}}')
    if problems:
        raise Fail('slides.json: ' + '; '.join(problems))
    return slides


PERSONAL = re.compile(r'(?<![\wЀ-ӿ])(ты|тебе|тебя|тобой|твой|твоя|твоё|твое|твои|твоих|твоим|я|мне|меня|мой|моя|'
                      r'вы|вас|вам|ваш|ваша|ваши|этот|эта|это|эти|этих|этого)(?![\wЀ-ӿ])', re.I)
CONTENTS = re.compile(r'с чего начать|\d+\s+шаг\w*\s+от|от идеи до|пошагов|инструкция по|гайд по|всё о|все о', re.I)


def cover_warnings(slides):
    """Owner's hook formulas (2026-10-05): a cover talks to one person and hides the answer; a table of contents
    («мини-продукт с ии / с чего начать? / 4 шага / от идеи до ссылки») was the weakest part of the first test."""
    cover = next((s for s in slides if s.get('type') == 'cover'), None)
    if not cover:
        return []
    words = ' '.join(str(x.get('t', '')) for x in cover.get('lines', [])) + ' ' + re.sub(r'<[^>]+>', ' ', str(cover.get('aside') or ''))
    out = []
    if not PERSONAL.search(words) and not re.search(r'[Ѐ-ӿ]{2,}(ешь|ишь|ёшь)(?![Ѐ-ӿ])', words, re.I):
        # «не вывозишь?» is «ты» too (owner's cover 5.10)
        out.append('обложка: нет «ты», голоса читателя или скрытого «это/этот» — проверь формулу крючка (AGENTS.md)')
    if CONTENTS.search(words):
        out.append('обложка похожа на оглавление («с чего начать», «N шагов от…») — нужен байт, а не заголовок')
    if re.search(r'(?<![\wЀ-ӿ])(этот|эта|эти)(?![\wЀ-ӿ])', words, re.I) and not cover.get('shot'):
        # 8.10 Thinking Orbs: «эти сферы взорвали интернет» over the heroine and a small logo tile, no spheres
        out.append('обложка «этот / эти X»: если X — инструмент или его результат, покажи его — "shot": "<key>" '
                   '(crs shot его экрана крупно), как первые секунды донора (AGENTS.md, «Обложка»)')
    if len(slides) > 3 and slides[1].get('type') != 'bridge':
        out.append('слайд 2 не раскрывает крючок (type bridge): обещание + факт + «и вот N …» или карта пунктов')
    end = slides[-1]
    if end.get('type') == 'cta' and not end.get('word'):
        out.append('концовка без слова в комментариях (word) — владелец рассылает материал по теме за слово')
    if end.get('type') == 'cta' and end.get('word') and '?' not in str(end.get('kicker') or ''):
        out.append('концовка: над словом нужен короткий вопрос («хочешь настроить Dots под себя?», «не знаешь, какой '
                   'агент взять?»)')
    if end.get('type') == 'cta':  # 6.10: «шаблон инструкций контент-агенту» под карусель-сравнение агентов
        gift = ' '.join(str(x or '') for x in (end.get('kicker'), (end.get('card') or {}).get('reply'),
                                                  end.get('promise'))).lower()
        body = ' '.join(' '.join(slide_texts(s)) for s in slides[1:-1]).lower()
        if 'шаблон' in gift and 'инструкц' in gift and 'инструкц' not in body:
            out.append('концовка: подарок «шаблон инструкций», а карусель не про инструкции — подарок должен продолжать '
                       'вывод слайдов (настройка победителя, промпт-подборщик, чек-лист выбора), см. «Концовка»')
    return out


def insert_warnings(slides):
    """Owner 5.10 on DZ0HbGwift1: «вставки везде одинаковые… справочная страница антропик вообще к чему? реальные
    вставки желательны, но они должны быть релевантные»."""
    out, kinds, marks = [], [], []
    for n, s in enumerate(slides, 1):
        card = s.get('card') or {}
        # a library insert is its sample (the director's plan keeps samples and families from repeating)
        kinds.append('lib:' + str(card.get('sample')) if card.get('kind') == 'lib' else card.get('kind'))
        marks.append({r.get('mark') for r in card.get('rows') or [] if isinstance(r, dict)} if card.get('kind') == 'note' else set())
        if card.get('kind') == 'site':
            u = urllib.parse.urlsplit(card.get('url', ''))
            if HELP_PAGE.search((u.hostname or '') + u.path):
                out.append(f'слайд {n}: скриншот справки или документации — вставка не по делу; покажи сам продукт '
                           '(главная, страница функции с интерфейсом) или возьми chat / prompt / beforeafter')
    for n in range(1, len(kinds)):
        # 5 sites in a row is the «N сервисов» type; ✓ and × lists side by side are a pair (donor DZVMxxMCeqs, owner 6.10)
        pair = kinds[n] == 'note' and marks[n] != marks[n - 1] and {'ok', 'no'} & (marks[n] | marks[n - 1])
        # «N промптов» (donor DduNyxADVAM, owner 6.10) is a row of prompt cards like «N сервисов» is a row of sites
        if (kinds[n] and kinds[n] == kinds[n - 1] and kinds[n] not in ('site', 'prompt', 'claude') and not pair
                and not str(kinds[n]).startswith('lib:')):  # light mode: a row of the same window is fine (owner 10.10)
            out.append(f'слайды {n} и {n + 1}: одинаковые карточки «{kinds[n]}» подряд — разнообразь вставки')
    # owner 6.10: «если есть возможность вставить — лучше вставлять, как минимум логотип»
    seen = ' '.join(re.sub(r'<[^>]+>', ' ', ' '.join([str(s.get(f) or '') for f in ('kicker', 'accent', 'title')]
                                                      + paras(s) + [str(x.get('t', '')) for x in s.get('lines') or []]))
                    for s in slides)
    tools = sorted({w for w in re.findall(r'(?<![\w.])[A-Za-z][A-Za-z0-9+.-]*[A-Za-z0-9]', seen)
                    if w.lower() not in GENERIC_LATIN}, key=seen.find)
    if tools and not any(s.get('logo') for s in slides):
        out.append(f'в карусели есть инструменты ({", ".join(tools[:4])}), а настоящего логотипа нет — crs logo <slug> '
                   '<key> https://сайт-инструмента и "logo": "<key>" на обложку или слайд инструмента')
    if kinds.count('note') > 2:
        out.append(f'карточек note: {kinds.count("note")} — выглядят одинаково; возьми chat, prompt, beforeafter, site')
    return out


VERBATIM = 6  # owner 6.10: «подряд не идёт больше 5–6 слов как у донора» — the sense and frame the donor's, words ours


def norm_words(value):
    return re.findall(r'[0-9a-zа-я]+', re.sub(r'<[^>]+>', ' ', str(value or '')).lower().replace('ё', 'е'))


def slide_texts(s):
    """What a slide says, in reading order: the phrase (headline + paragraphs) and every card text."""
    if s.get('type') == 'cover':
        main = [x.get('t', '') for x in s.get('lines') or []] + [s.get('aside')]
    else:
        main = [s.get('kicker'), s.get('accent'), s.get('title')] + paras(s) + [s.get('word'), s.get('promise')]
    card = s.get('card') or {}
    parts = [' '.join(str(x or '') for x in main)]
    for r in card.get('rows') or []:
        parts.append(f'{r.get("t", "")} {r.get("s", "")}' if isinstance(r, dict) else str(r))
    for it in card.get('items') or []:
        parts.append(f'{it.get("t", "")} {it.get("s", "")}' if isinstance(it, dict) else str(it))
    parts += [str(card.get(k) or '') for k in ('title', 'text', 'ask', 'answer', 'reply', 'item', 'metric')]
    parts += [str(x) for x in (card.get('before') or []) + (card.get('after') or [])]
    return [p for p in parts if p.strip()]


def verbatim_errors(job, slides):
    """Runs of VERBATIM+ words as in the donor (notes/donor-text.md without the visual notes): an Instagram copyright
    report needs the author's own wording; the facts, advice and the frame stay the donor's."""
    # a video donor's speech also comes from donor/speech.txt (crs new), which the agent cannot rewrite
    srcs = [f for f in (job / 'notes' / 'donor-text.md', job / 'donor' / 'speech.txt') if f.is_file()]
    if not srcs:
        return []
    lines = [l for f in srcs for l in f.read_text(encoding='utf-8').splitlines()
             if not re.match(r'\s*(#|визуал|видим|транскрипц)', l, re.I)]
    donor = norm_words(' '.join(lines))
    grams = {tuple(donor[i:i + VERBATIM]) for i in range(len(donor) - VERBATIM + 1)}
    out = []
    for n, s in enumerate(slides, 1):
        runs = []
        for part in slide_texts(s):
            w, i = norm_words(part), 0
            while i <= len(w) - VERBATIM:
                if tuple(w[i:i + VERBATIM]) not in grams:
                    i += 1
                    continue
                j = i + VERBATIM
                while j < len(w) and tuple(w[j - VERBATIM + 1:j + 1]) in grams:
                    j += 1
                runs.append(f'«{" ".join(w[i:j])}» ({j - i})')
                i = j
        if runs:
            out.append(f'слайд {n}: слова подряд как у донора — {"; ".join(runs[:4])}. Перескажи своими словами: смысл, '
                       f'факты, числа и порядок мыслей те же, подряд не больше {VERBATIM - 1} слов донора')
    return out


LATIN_RUN = re.compile(r'\b[A-Za-z][\w+.-]*(?:\s+[A-Za-z][\w+.-]*){2,}')
CANCELLARY = re.compile(r'(?<![Ѐ-ӿ])(вводн\w*|данн(ый|ая|ое|ые)|являетс\w*|осуществ\w*|функционал\w*|позволяет)(?![Ѐ-ӿ])', re.I)
WORD = re.compile(r'[\wЀ-ӿ]{4,}')


def text_warnings(slides):
    """Owner 6.10 on DZYPMWVk9BF («погано»): English interface in the text, «вводные», a card repeating the slide."""
    out, titles = [], {}
    for n, s in enumerate(slides, 1):
        visible = ' '.join(re.sub(r'<[^>]+>', ' ', str(s.get(f) or '')) for f in ('kicker', 'accent', 'result', 'aside'))
        visible += ' ' + re.sub(r'<[^>]+>', ' ', ' '.join(paras(s)))
        title = str(s.get('title') or '').strip()
        if title:  # 6.10: «это изолированная [папка] → Claude Projects» and the same «→ Claude Projects» two slides later
            if title.lower() in titles:
                out.append(f'слайд {n}: название «{title}» уже было на слайде {titles[title.lower()]} — второй раз не нужно')
            titles.setdefault(title.lower(), n)
            if title.lower() in visible.lower():
                out.append(f'слайд {n}: «{title}» уже есть во фразе — title не нужен')
            elif re.match(r'(это|он|она|оно)(?![Ѐ-ӿ])', str(s.get('kicker') or '').strip(), re.I):
                out.append(f'слайд {n}: «{s["kicker"]}…» — а что это? Название идёт после акцента и читается задом '
                           f'наперёд: начни надпись с него («{title} — это»), а title убери')
        m = LATIN_RUN.search(visible)
        if m:
            out.append(f'слайд {n}: английский интерфейс в тексте («{m.group(0)}») — в тексте по-русски, кнопки в карточку')
        c = CANCELLARY.search(visible)
        if c:
            out.append(f'слайд {n}: канцелярит «{c.group(0)}» — скажи проще')
        acc = str(s.get('accent') or '').strip()
        if acc and re.search(r'^[,:;—–-]|[,:;—–-]$', acc):
            out.append(f'слайд {n}: в акценте знак препинания по краю («{acc}») — режь фразу по паузе или перестрой её')
        # 8.10 Thinking Orbs: «почти любое приложение ✓ / привычный стиль ✓» under «подходят почти любому
        # приложению… не выбиваются из стиля» passed — the words differed by case; stems of rows and fan items now
        card = s.get('card') or {}
        card_text = ' '.join(f'{x.get("t", "")} {x.get("s", "")}' for x in (card.get('rows') or []) + (card.get('items') or [])
                             if isinstance(x, dict))
        card_stems = stems(card_text)
        shared = card_stems & stems(' '.join([str(s.get(f) or '') for f in ('kicker', 'accent', 'title')] + paras(s)))
        # slide 2's map of the points is an approved repeat (owner's examples 5.10, example-prompts.json)
        if s.get('type') != 'bridge' and len(card_stems) >= 3 and len(shared) / len(card_stems) >= .5:
            out.append(f'слайд {n}: карточка повторяет текст слайда — поставь то, чего в тексте нет: что донор показывает '
                       'на экране (надписи, цифры, сервисы, интерфейс) или живой пример (AGENTS.md, «Вставки»)')
    return out


PROSE_SIGNS = re.compile(r'[;<>]|/\s?(?:мес|год|нед|день|mo|month|yr)\w*', re.I)
# owner 10.10: «текст, который поймёт только нейронка» (README, «введи /provider») — commands and jargon live in the window
JARGON = re.compile(r'(?<![\w/.])(?:README|CLI|SDK|репозитори\w*|деплой\w*|фреймворк\w*|провайдер\w*)(?![\w])'
                    r'|(?<![\w/:.])/[a-z][\w-]{2,}', re.I)
TWO_DASHES = re.compile(r'\s[—–]\s[^.!?—–]{2,70}\s[—–]\s')
# owner 10.10 (№14 «В ролике человек за день закрыл…» — «что это такое, человек в ролике?»): the carousel is the
# heroine's own voice, never a retelling of the donor video. Narrow on purpose (owner: «чтобы он всё подряд не убирал»):
# «субтитры в ролике» or «монтаж видео» are content, not a retelling
RETELL = re.compile(r'(?:\b[вВ] (?:этом |том |одном |оригинальном )?(?:ролике|видео|шортсе)[,]? (?:человек|автор|парень|девушка|'
                    r'блогер|он|она|рассказ\w*|показ\w*|говор\w*|объясня\w*))|(?:\bавтор\w* (?:ролика|видео|канала|шортса))|'
                    r'(?:\b(?:я )?(?:увидел|увидела|посмотрел|посмотрела|нашёл|нашла|нашел) (?:ролик|видео))|'
                    r'(?:\bчеловек (?:рассказал|показал|в ролике|в видео))', re.I)


STOP6 = {'можно', 'можешь', 'котор', 'сразу', 'очень', 'через', 'после', 'чтобы', 'этого', 'своей', 'своих', 'твоей',
         'твоих', 'нужно', 'больше', 'меньше', 'только', 'просто', 'здесь', 'потом', 'сейчас', 'также', 'тоже', 'когда',
         'нужен', 'нужна', 'будет', 'будут', 'всего', 'всему', 'каждо', 'другие', 'других', 'другой', 'есть', 'этот'}


def ru_stems(text):
    words = re.findall(r'[а-яё]{5,}', html.unescape(re.sub(r'<[^>]+>', ' ', str(text or ''))).lower().replace('ё', 'е'))
    return {w[:6] if len(w) >= 6 else w for w in words} - STOP6


def repeat_errors(slides):
    """Owner 10.10 «тафтология»: a word of the accent again in the slide's text («монтаж [бесплатный]» + «бесплатную
    замену») is an error; the same thought on three and more slides is a warning (the editor says it once)."""
    errors, warnings, seen = [], [], {}
    for n, s in enumerate(slides, 1):
        if s.get('type') not in BODY_TYPES:
            continue
        acc = ru_stems(s.get('accent'))
        body = ru_stems(' '.join(paras(s)) + ' ' + str(s.get('kicker') or ''))
        both = sorted(acc & body)
        if both:
            errors.append(f'слайд {n}: тавтология — «{", ".join(x + "…" for x in both)}» и в акценте, и в тексте; скажи '
                          'мысль один раз (examples.md)')
        for st in ru_stems(' '.join(paras(s)) + ' ' + str(s.get('accent') or '')):
            seen.setdefault(st, set()).add(n)
    for st, where in sorted(seen.items()):
        if len(where) >= 3:
            warnings.append(f'«{st}…» повторяется на слайдах {", ".join(map(str, sorted(where)))} — одна мысль звучит один '
                            'раз за карусель')
    return errors, warnings


def size_errors(slides, video):
    """Owner 10.10 (OpenCut, 9 slides): «вместо того чтобы дать самый сок и сделать в 5 слайдов — растянуто за уши».
    A video carousel has at most 8 slides; one product (its name heads 3+ item slides) — at most 6."""
    if not video:
        return []
    names = {}
    items = [s for s in slides if s.get('type') in BODY_TYPES]
    for s in items:
        for w in set(re.findall(r'[A-Za-z][A-Za-z0-9.+-]{2,}', ' '.join(str(s.get(k) or '') for k in ('kicker', 'accent', 'title')))):
            names[w.lower()] = names.get(w.lower(), 0) + 1
    top = max(names.items(), key=lambda kv: kv[1], default=('', 0))
    if top[1] >= 3 and top[1] >= 0.6 * len(items) and len(slides) > 6:
        return [f'слайдов {len(slides)} про один продукт ({top[0]}) — только сок: 5–6 слайдов, связанные мысли объедини, '
                'повторы и мелочи выкинь (AGENTS.md, «Только сок»)']
    if len(slides) > 8:
        return [f'слайдов {len(slides)} — не больше 8: только сок, по слайду на инструмент подборки (AGENTS.md, «Только сок»)']
    return []


def prose_errors(slides):
    """Light mode (owner 10.10: «какой-то текст рубленный выходит»): a paragraph is whole sentences — it starts with a
    capital, has no «;» or signs instead of words, no explanation squeezed between two dashes."""
    out = []
    for n, s in enumerate(slides, 1):
        heads = [s.get('kicker'), s.get('accent'), s.get('aside')] + [x.get('t') for x in s.get('lines') or []]
        for h in heads:  # the headline and the cover too: no jargon there either
            j = JARGON.search(html.unescape(re.sub(r'<[^>]+>', '', str(h or ''))))
            if j:
                out.append(f'слайд {n}: в заголовке «{j.group(0)}» — скажи по-человечески (examples.md)')
        if s.get('type') not in BODY_TYPES:
            continue
        for k, para in enumerate(paras(s), 1):
            plain = html.unescape(re.sub(r'<[^>]+>', '', para)).strip()
            where = f'слайд {n}, абзац {k}'
            first = next((ch for ch in plain if ch.isalpha()), '')
            if re.fullmatch(r'[а-яё]', first or 'A'):
                out.append(f'{where} начинается со строчной («{plain[:32]}…») — абзац начинается с целого предложения '
                           '(AGENTS.md, «Раскладка фразы на слайд»)')
            m = PROSE_SIGNS.search(plain)
            if m:
                out.append(f'{where}: «{m.group(0)}» — пиши словами («$100 в месяц», «больше 4000»), без «;» '
                           '(AGENTS.md, «Живой текст»)')
            j = JARGON.search(plain)
            if j:
                out.append(f'{where}: «{j.group(0)}» поймёт только нейронка — скажи по-человечески, что это даёт; команды, '
                           'файлы и кнопки — только в окне (examples.md, пункты 2–4)')
            r = RETELL.search(plain)
            if r:
                out.append(f'{where}: «{r.group(0)}» — карусель говорит голосом героини, а не пересказывает ролик (examples.md, 18)')
            if TWO_DASHES.search(' ' + plain + ' '):
                out.append(f'{where}: пояснение между двумя тире рвёт фразу — вынеси его в отдельную короткую фразу или '
                           'возьми слово проще (AGENTS.md, «Живой текст»)')
    return out


PROMISE = re.compile(r'(пришлю|вышлю|скину|отправлю)\b', re.I)


def cta_errors(slides):
    """Light mode ending (owner 10.10: «плашка внизу не нравится»; «так намного легче выполнять обещанный подарок»):
    no comment card — a one-line question, «пиши [слово] / в комментариях» and what comes for the word (links, prompts)."""
    s, n, out = slides[-1], len(slides), []
    if s.get('card'):
        out.append(f'слайд {n}: на концовке нет карточки-комментария — убери "card"; что придёт за слово, пиши в "promise" '
                   '(AGENTS.md, «Концовка»)')
    if not s.get('word'):
        out.append(f'слайд {n}: нужен "word" — слово, которое пишут в комментариях')
    promise = re.sub(r'<[^>]+>', '', str(s.get('promise') or '')).strip()
    if not promise:
        out.append(f'слайд {n}: нужен "promise" — что пришлёшь за слово, до 52 знаков: «Пришлю ссылки на репозиторий и '
                   'демо MiroFish» (AGENTS.md, «Концовка»)')
    elif not PROMISE.match(promise):
        out.append(f'слайд {n}: "promise" начинается с «Пришлю …» — что именно придёт за слово')
    elif len(promise) > 52:
        out.append(f'слайд {n}: "promise" длиннее 52 знаков ({len(promise)}) — это три строки абзаца; подробности — в '
                   'notes/gift.md')
    kicker = re.sub(r'<[^>]+>', '', str(s.get('kicker') or '')).strip()
    if len(kicker) > 44:
        out.append(f'слайд {n}: вопрос концовки длиннее 44 знаков ({len(kicker)}) — одна строка над головой героини')
    return out


# owner 20.10 on the first cards carousels («а по самому тексту — он цепляет? чтобы люди дальше смотрели»): the hook was
# in the subline under «С этими 3 запросами / Claude возьмёт на себя / больше твоих дел», no slide pulled to the next,
# «Salesforce или Snowflake» from an American donor, repository names as headlines («geo-seo-claude проверит…»)
COVER_TEMPLATE = re.compile(r'^\s*с\s+(?:этими|этим|этой|этих)(?![Ѐ-ӿ])', re.I)
BRIDGE = re.compile(r'\?|…|следующ|дальше|а ещё|а еще|но это не вс|покажу|листай|впереди|ещё один|еще один|а вот|'
                    r'в конце|а теперь|что будет', re.I)
UNKNOWN_BRANDS = ('Salesforce', 'Snowflake', 'HubSpot', 'Calendly', 'Zapier', 'Stripe', 'Mailchimp', 'Zendesk',
                  'Intercom', 'Pipedrive', 'QuickBooks', 'Gusto', 'Klaviyo', 'Asana', 'Airtable', 'ClickUp', 'Monday.com')
REPO_NAME = re.compile(r'(?<![\w.-])[a-z0-9]+(?:[-_][a-z0-9]+)+(?![\w-])')


def card_text_errors(slides):
    """Cards (owner 20.10): the hook in the cover's own lines, not «С этими N …»; every point but the last ends with a
    bridge to the next slide (a question or a teaser); helper services unknown in Russia said by what they do; no
    repository name as a slide's headline."""
    plain = lambda v: html.unescape(re.sub(r'<[^>]+>', '', str(v or ''))).strip()
    out = []
    cover = ' '.join(plain(x.get('t')) for x in slides[0].get('lines') or [])
    if COVER_TEMPLATE.match(cover):
        out.append('слайд 1: обложка по шаблону «С этими N…» — крючок прямо в строках обложки: результат, число, '
                   '«бесплатно» или знакомый бренд, подпись только добивает (AGENTS.md, «Обложка»)')
    # 27.10 style Б1: a card is one or two short sentences — the bridge to the next slide is no longer required
    topic = cover.lower()
    for n, s in enumerate(slides, 1):
        said = ' '.join(plain(v) for v in [s.get('kicker'), s.get('accent'), s.get('title'), s.get('aside'),
                                           s.get('promise')] + paras(s) + [x.get('t') for x in s.get('lines') or []])
        for brand in UNKNOWN_BRANDS:
            if brand.lower() not in topic and re.search(rf'(?<![\w]){re.escape(brand)}(?![\w])', said, re.I):
                out.append(f'слайд {n}: «{brand}» в России мало кто знает — скажи, что он делает («CRM», «таблица '
                           'продаж», «оплата картой»), без названия (AGENTS.md, «Примеры — из нашей жизни»)')
        if s.get('type') in BODY_TYPES:
            m = next((m for m in REPO_NAME.finditer(plain(f'{s.get("kicker") or ""} {s.get("accent") or ""}'))
                      if len(m.group(0)) >= 8), None)
            if m:
                out.append(f'слайд {n}: в заголовке «{m.group(0)}» — так пишут репозиторий; назови по-человечески, что '
                           'это или что делает («навык для SEO»), имя покажет окно (AGENTS.md, «Раскладка фразы на слайд»)')
    return out


STOP_STEMS = {'можн', 'тебя', 'тебе', 'твой', 'твое', 'твои', 'свой', 'свое', 'свои', 'этот', 'этих', 'чтоб', 'есть',
              'даже', 'очен', 'когд', 'если', 'того', 'всег', 'толь', 'сраз', 'нужн', 'прос'}


def stems(value):
    """Crude Russian stems (first 4 letters of the words of 4+): «стиль»/«стиля», «плавное»/«плавно» meet."""
    words = WORD.findall(re.sub(r'<[^>]+>', ' ', str(value or '')).lower().replace('ё', 'е'))
    return {w[:4] for w in words} - STOP_STEMS


def anim():
    return (TPL / 'anim.js').read_text(encoding='utf-8')


def build(job, slides, sizes=None):
    """build/sNN/index.html + assets for every slide; sizes = fitted font sizes from preview."""
    root = job / 'build'
    if root.exists():
        shutil.rmtree(root)
    for n in range(1, len(slides) + 1):
        build_slide(job, slides, n, root / f's{n:02d}', sizes)
    return root


# ---------- light mode: library inserts, the crab, live sprites (owner 2026-10-10) ----------
LITE_HEAD = ('<link rel="stylesheet" href="assets/live-win.css">\n<link rel="stylesheet" href="assets/live-page.css">\n'
             '<link rel="stylesheet" href="assets/lite.css">\n<script src="assets/live-win.js"></script>\n'
             '<script src="assets/live-page.js"></script>\n<script src="assets/crab.js"></script>\n'
             '<script src="assets/crab-actions.js"></script>\n<script src="assets/ins-kit.js"></script>\n')


def lite(job):
    """A light-mode order: its inserts are HTML fragments in inserts/ (lite.py makes the folder)."""
    return (job / 'inserts').is_dir()


def cover_busy(s):
    """Rough boxes of the cover's lines, aside and cue (as cover_html places them)."""
    lay, lines, taken = COVER, s.get('lines') or [], []
    for i, line in enumerate(lines[:len(COVER['slots'])]):
        left, top, size = lay['slots'][i]
        kind = line.get('k', 'big')
        px = size if kind != 'small' else 58
        taken.append((left, top, min(W - 36, left + round(.56 * px * len(str(line.get('t', '')))) + (px if kind == 'accent' else 0)),
                      top + round(px * 1.1)))
    if lines and s.get('aside'):
        left, top, size = lay['slots'][min(len(lines), len(COVER['slots'])) - 1]
        aleft = max(left, 300)
        taken.append((aleft, top + size, W - 36, top + size + 50 * (1 + len(re.sub(r'<[^>]+>', '', s['aside'])) // 34)))
    return tuple(taken) + (cue_box(lay['cue']),)


def ins_place(s, photo):
    """(left, top, w, h) of the slide's library insert on `photo`, or None: off the heroine, the text and the cue, a
    size of its class (first preferred); a slide of two paragraphs keeps a free place for the second one."""
    card = s.get('card') or {}
    sizes = INS_SIZES.get(card.get('size'), INS_SIZES['M'])
    ps = paras(s)
    if s.get('type') == 'cover':
        busy = cover_busy(s)
        anchor = (W - 48 - sizes[0][0], (busy[-2][3] if len(busy) > 1 else 300) + 30)
    else:
        lay = ITEM[photo]
        if not lay.get('card'):  # 12.10 owner on a busy photo: «текст поверх аккуратно, без вставки» — "card": null
            return None
        busy = item_blocks({**s, 'card': None}, lay) + (cue_box(lay['cue']),)
        anchor = (lay['card'][0], lay['card'][1])
    low = s.get('type') != 'cover' and max(b[3] for b in busy[:2]) < H * .5
    if low:  # 10.10 «пустой низ на кадре с подоконником»: the layout's top card place no longer pulls the window up
        anchor = (anchor[0], SAFE[3])
    for i in range(len(sizes)):
        r = place(photo, tuple(sizes[i:]), tuple(busy), anchor, SAFE[1] + 12, low)
        if r is None:
            break
        if s.get('type') in BODY_TYPES and len(ps) > 1:
            box = (r[0], r[1], r[0] + r[2], r[1] + r[3])
            if spot(photo, ps[1], tuple(busy[:2]) + (box,), busy[1]) is None:
                continue
        return r
    if s.get('type') in BODY_TYPES and card.get('size') == 'S':
        # the layout's own card place (approved over the heroine's knees, a6/vibe5) when no calmer place is free
        cl, ct, cw, ch = ITEM[photo]['card']
        fm = free_map(photo)  # 12.10 photo packs: an agent's card place may lie on the heroine or a protected object
        box = (cl, ct, cl + cw, ct + ch)
        if (not any(meet((cl - 12, ct - 12, cl + cw + 12, ct + ch + 12), b) for b in busy)
                and box_mean(fm['core'], fm['cell'], box) <= .03
                and (len(ps) < 2 or spot(photo, ps[1], tuple(busy[:2]) + (box,), busy[1]) is not None)):
            return (cl, ct, cw, ch)
    return None


def ins_html(s, n, job):
    """The slide's library insert: the builder's fragment (inserts/sNN.html) in its place; a dashed place until then."""
    card = s['card']
    if not card.get('box'):
        raise Fail(f'слайд {n}: у вставки нет места — сначала crs regions {job.name}')
    l, t, w, h_ = card['box']
    f = job / 'inserts' / f's{n:02d}.html'
    inner = (f.read_text(encoding='utf-8') if f.is_file() else
             f'<div class="ins-empty">место вставки {w}×{h_}<br>образец {html.escape(str(card.get("sample") or ""))}</div>')
    return (f'    <div id="ins" class="ins" data-chk="card" data-name="вставка" data-ins="{n}" '
            f'style="left:{l}px;top:{t}px;width:{w}px;height:{h_}px">\n{inner}\n    </div>\n')


def crab_html(job, n, at=None):
    """The slide's crab (inserts/sNN-crab.html, slide coordinates) above everything but the blog's footer; a card's crab
    (at = (x, y, px)) is moved to its place in the footer."""
    f = job / 'inserts' / f's{n:02d}-crab.html'
    if not f.is_file():
        return ''
    page = f.read_text(encoding='utf-8')
    return f'    <div id="crab-zone" class="crab-zone">\n{crab_to(page, *at) if at else page}\n    </div>\n'


def copy_media(job, page, d):
    """Files a fragment refers to: assets/media/<f> from the order's media/ or shots/, assets/lib/<f> from the library."""
    for kind, name in set(MEDIA_REF.findall(page)):
        dest = d / 'assets' / kind / name
        if dest.is_file():
            continue
        src = next((p for p in ((job / 'media' / name, job / 'shots' / name) if kind == 'media' else (LIB / 'media' / name,))
                    if p.is_file()), None)
        if src is None:
            raise Fail(f'вставка ссылается на assets/{kind}/{name}, а такого файла нет'
                       + (' (media/ и shots/ заказа)' if kind == 'media' else ' (library/media)'))
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dest)


def build_slide(job, slides, n, d, sizes=None):
    """d/index.html + assets of slide n; sizes = fitted font sizes from preview."""
    s = slides[n - 1]
    if d.exists():
        shutil.rmtree(d)
    (d / 'assets').mkdir(parents=True)
    shutil.copytree(TPL / 'common', d / 'assets', dirs_exist_ok=True)
    shutil.copy(TPL / 'carousel.css', d / 'assets' / 'carousel.css')
    face = PHOTO_DIR / 'face.png' if CARDS and (PHOTO_DIR / 'face.png').is_file() else TPL / 'photos' / 'face.png'
    shutil.copy(face, d / 'assets' / 'face.png')
    if s.get('photo') or not CARDS:  # a card has no photo
        shutil.copy(PHOTO_DIR / f'{s["photo"]}.png', d / 'assets' / 'photo.png')
    card = s.get('card') or {}
    if card.get('kind') == 'site':
        shutil.copy(job / 'shots' / f'{card["shot"]}-card.jpg', d / 'assets' / f'shot-{card["shot"]}.jpg')
    if s.get('type') == 'cover' and s.get('shot') and (job / 'shots' / f'{s["shot"]}-card.jpg').is_file():
        shutil.copy(job / 'shots' / f'{s["shot"]}-card.jpg', d / 'assets' / f'shot-{s["shot"]}.jpg')
    if s.get('logo') and (job / 'shots' / f'{s["logo"]}-logo.png').is_file():
        shutil.copy(job / 'shots' / f'{s["logo"]}-logo.png', d / 'assets' / f'logo-{s["logo"]}.png')
    for k in list(s.get('logos') or []) + [it.get('logo') for it in s.get('row') or [] if it.get('logo')]:
        if (job / 'shots' / f'{k}-logo.png').is_file():  # Б1: the cover's tiles and the row's logos
            shutil.copy(job / 'shots' / f'{k}-logo.png', d / 'assets' / f'logo-{k}.png')
    extra = ''
    if lite(job):
        shutil.copytree(LITE_TPL, d / 'assets', dirs_exist_ok=True)
        extra = LITE_HEAD
    t = s['type']
    if CARDS:  # owner 20.10: the heroine on the cover and the ending, cards inside
        shutil.copy(TPL / 'cards.css', d / 'assets' / 'cards.css')
        extra += '<link rel="stylesheet" href="assets/cards.css">\n'
        if t in BODY_TYPES:
            body = card_body_html(s, n, job, len(slides)) + crab_html(job, n, CARD_CRAB)
            page = HEAD_CARD.format(title=f'{job.name} {n}', extra=extra) + body + card_tail(job, anim_cards())
        else:
            body = (cover_card_html(s, job) if t == 'cover' else cta_card_html(s, job)) + crab_html(job, n)
            page = HEAD.format(title=f'{job.name} {n}', extra=extra) + body + tail_html({'brand': job_brand(job)}, anim_cards())
    else:
        body = cover_html(s, job) if t == 'cover' else cta_html(s, job) if t == 'cta' else item_html(s, n, job)
        body += crab_html(job, n)
        page = HEAD.format(title=f'{job.name} {n}', extra=extra) + body + tail_html({'brand': job_brand(job)}, anim())
    for name, (_, px) in ((sizes or {}).get(str(n)) or {}).items():  # every data-fit element states its font-size
        page = re.sub(rf'(data-fit="{re.escape(name)}"[^>]*?font-size:)\d+(px)', rf'\g<1>{px}\g<2>', page, count=1)
    try:
        copy_media(job, page, d)
    except Fail as e:
        raise Fail(f'слайд {n}: {e}')
    (d / 'index.html').write_text(page, encoding='utf-8')


# ---------- checks ----------
FIT_JS = '''async () => {
  await document.fonts.ready;
  const sizes = {};  // name -> [as written, fitted]
  for (const el of document.querySelectorAll('[data-maxw]')) {
    let fs = parseFloat(getComputedStyle(el).fontSize); const was = fs, min = fs * 0.62;
    while (el.getBoundingClientRect().width > +el.dataset.maxw && fs > min) { fs -= 2; el.style.fontSize = fs + 'px'; }
    sizes[el.dataset.fit] = [Math.round(was), Math.round(fs)];
  }
  for (const el of document.querySelectorAll('.p[data-maxh]')) {
    let fs = parseFloat(getComputedStyle(el).fontSize); const was = fs;
    while (el.getBoundingClientRect().height > +el.dataset.maxh && fs > 30) { fs -= 1; el.style.fontSize = fs + 'px'; }
    sizes[el.dataset.fit] = [Math.round(was), Math.round(fs)];
  }
  for (const el of document.querySelectorAll('.ui[data-fit][data-maxh]')) {  // a card: layout height, not the pop-in scale
    let fs = parseFloat(getComputedStyle(el).fontSize); const was = fs;
    while (el.offsetHeight > +el.dataset.maxh && fs > 21) { fs -= 1; el.style.fontSize = fs + 'px'; }
    sizes[el.dataset.fit] = [Math.round(was), Math.round(fs)];
  }
  return sizes;
}'''
RECTS_JS = '''() => {
  const out = [];
  for (const el of document.querySelectorAll('[data-chk]')) {
    if (el.dataset.chk === 'crab') continue;  // the crab is measured at several moments (CRAB_JS)
    const box = el.getBoundingClientRect();
    let lines = [];
    if (el.dataset.chk === 'text' && !el.classList.contains('h') && !el.classList.contains('cue')) {
      // multi-line text: the ink of every line; glyph boxes are taller than the line, trim them a little
      const r = document.createRange(); r.selectNodeContents(el);
      lines = [...r.getClientRects()].filter(q => q.width > 2 && q.height > 2)
        .map(q => [q.left, q.top + q.height * 0.12, q.right, q.bottom - q.height * 0.12]);
    }  // a headline line (.h, line-height .86) and the cue are measured by their own box
    let ink = null;
    if (el.classList.contains('ins')) {  // a library insert: what is visible of it, wherever it reaches
      let l = 1e9, t = 1e9, r = -1e9, b = -1e9;
      for (const c of el.querySelectorAll('*')) {
        if (c.closest('[data-chk="crab"]')) continue;
        let op = 1, hidden = false, clip = null;
        for (let a = c; a && a !== el.parentElement; a = a.parentElement) {
          const cs = getComputedStyle(a);
          if (cs.display === 'none' || cs.visibility === 'hidden') { hidden = true; break; }
          op *= +cs.opacity;
          if (a !== c && cs.overflow !== 'visible') {  // a clipped part (a glare inside a screen) is not visible ink
            const r = a.getBoundingClientRect();
            clip = clip ? [Math.max(clip[0], r.left), Math.max(clip[1], r.top), Math.min(clip[2], r.right), Math.min(clip[3], r.bottom)]
                        : [r.left, r.top, r.right, r.bottom];
          }
        }
        if (hidden || op < 0.06) continue;
        const b0 = c.getBoundingClientRect();
        const q = clip ? {left: Math.max(b0.left, clip[0]), top: Math.max(b0.top, clip[1]), right: Math.min(b0.right, clip[2]),
                          bottom: Math.min(b0.bottom, clip[3])} : b0;
        q.width = q.right - q.left; q.height = q.bottom - q.top;
        if (q.width < 3 || q.height < 3) continue;
        l = Math.min(l, q.left); t = Math.min(t, q.top); r = Math.max(r, q.right); b = Math.max(b, q.bottom);
      }
      if (r > l) ink = [l, t, r, b];
    }
    out.push({kind: el.dataset.chk, name: el.dataset.name, box: [box.left, box.top, box.right, box.bottom],
              lines, ink, maxh: +(el.dataset.maxh || 0), fs: parseFloat(getComputedStyle(el).fontSize)});
  }
  return out;
}'''
CRAB_JS = '''() => {
  const out = [];
  for (const el of document.querySelectorAll('[data-chk="crab"]')) {
    let op = 1, hidden = false;
    for (let a = el; a; a = a.parentElement) {
      const cs = getComputedStyle(a);
      if (cs.display === 'none' || cs.visibility === 'hidden') { hidden = true; break; }
      op *= +cs.opacity;
    }
    const q = el.getBoundingClientRect();
    if (hidden || op < 0.2 || q.width < 4) continue;
    out.push({kind: 'crab', name: el.dataset.name || 'краб', box: [q.left, q.top, q.right, q.bottom], lines: [], maxh: 0});
  }
  return out;
}'''


@functools.lru_cache(None)
def keepout():
    """Heroine cells per photo, split into the core (head and body, upper half of her height) and the legs:
    the owner approved cards over her knees (slides a6, vibe5 5–7) but not text or cards on her (vibe5 4–5)."""
    # a pack's objects.json (next to keepout.json, owner 12.10) corrects the mask by rects [left, top, right, bottom]:
    # "clear" — not her (a false mask), "extra" — kept clear like her head and body (another face, the horse, the thing
    # the photo is about), "cats" — one object the crab and the text keep off (the cat of the first pack)
    data = json.loads(KEEPOUT_FILE.read_text(encoding='utf-8'))
    objects = KEEPOUT_FILE.parent / 'objects.json'
    obj = json.loads(objects.read_text(encoding='utf-8')) if objects.is_file() else {}
    cell, masks = data['cell'], {}

    def inside(y, x, rects):
        return any(l <= x < r and t <= y < b for l, t, r, b in rects)

    for photo in set(data['photos']) | set(obj.get('extra') or {}):
        clear = (obj.get('clear') or {}).get(photo) or []
        cells = [(y, x) for y, x0, x1 in data['photos'].get(photo) or [] for x in range(x0, x1, cell)
                 if not inside(y, x, clear)]
        core, legs = set(), set()
        if cells:
            top, bottom = min(y for y, _ in cells), max(y for y, _ in cells) + cell
            split = top + (bottom - top) * 0.5
            for y, x in cells:
                for dy in (-cell, 0, cell):  # one cell of margin around her
                    for dx in (-cell, 0, cell):
                        (core if y < split else legs).add((y + dy, x + dx))
        for l, t, r, b in (obj.get('extra') or {}).get(photo) or []:
            for y in range(int(t // cell) * cell, int(b), cell):
                for x in range(int(l // cell) * cell, int(r), cell):
                    core.add((y, x))
        masks[photo] = (core, legs - core)
    return cell, masks, {**data.get('cats', {}), **(obj.get('cats') or {})}


def on_mask(rect, cell, cells):
    l, t, r, b = rect
    if r <= l or b <= t:
        return 0.0
    hit = total = 0
    for y in range(int(t // cell) * cell, int(b), cell):
        for x in range(int(l // cell) * cell, int(r), cell):
            ix = max(0, min(r, x + cell) - max(l, x)) * max(0, min(b, y + cell) - max(t, y))
            total += ix
            if (y, x) in cells:
                hit += ix
    return hit / total if total else 0.0


def meet(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


# ---------- a free place for a paragraph, on any photo ----------
def para_h(value, width):
    """Height of a 38 px paragraph (measured 6.10: ~22 px a letter with the word wrap, 46 px a line)."""
    chars = len(re.sub(r'<[^>]+>', '', str(value or '')))
    return math.ceil(chars * 22 / width * 1.15) * 46 + 8


def integral(grid):
    s = [[0] * (len(grid[0]) + 1) for _ in range(len(grid) + 1)]
    for y, row in enumerate(grid):
        run = 0
        for x, v in enumerate(row):
            run += v
            s[y + 1][x + 1] = s[y][x + 1] + run
    return s


def box_mean(s, cell, rect):
    """Mean of a cell grid (summed-area table s) over a slide rect."""
    y0, x0 = max(0, int(rect[1] // cell)), max(0, int(rect[0] // cell))
    y1, x1 = min(len(s) - 1, math.ceil(rect[3] / cell)), min(len(s[0]) - 1, math.ceil(rect[2] / cell))
    n = (y1 - y0) * (x1 - x0)
    return (s[y1][x1] - s[y0][x1] - s[y1][x0] + s[y0][x0]) / n if n > 0 else 0.0


@functools.lru_cache(None)
def free_map(photo):
    """Heroine (core, legs), cat and background tone of a photo as summed-area tables."""
    cell, masks, cats = keepout()
    core, legs = masks.get(photo, (set(), set()))
    rows, cols = H // cell, W // cell
    grid = lambda cells: integral([[1 if (r * cell, c * cell) in cells else 0 for c in range(cols)] for r in range(rows)])
    tone = json.loads(KEEPOUT_FILE.read_text(encoding='utf-8')).get('tone', {}).get(photo)
    if tone:
        tc = tone['cell']
        tw = W // tc
        lum = integral([tone['lum'][r * tw:(r + 1) * tw] for r in range(H // tc)])
        busy = integral([tone['busy'][r * tw:(r + 1) * tw] for r in range(H // tc)])
    else:
        tc, lum, busy = cell, grid(set()), grid(set())
    return {'cell': cell, 'core': grid(core), 'legs': grid(legs), 'cat': cats.get(photo), 'tc': tc, 'lum': lum, 'busy': busy}


@functools.lru_cache(None)
def place(photo, sizes, busy, anchor, min_top, low=False, skip=None):
    """The best free (left, top, w, h) of `sizes` ((w, h), … — first preferred): off the heroine and the cat, off the
    other blocks (`busy`), on a calm and not too bright background, close to `anchor` (x, y), not above min_top.
    `skip(r)` rules a box out. None if no place. Any photo: the heroine mask and the tone map come from tools/mask_photos.py."""
    fm = free_map(photo)
    best = None
    for w, h in sizes:
        for top in range(min_top, SAFE[3] - h + 1, 12):
            for left in range(SAFE[0] + 12, SAFE[2] - 12 - w + 1, 12):
                r = (left, top, left + w, top + h)
                if any(meet((left - 24, top - 24, left + w + 24, top + h + 24), b) for b in busy):
                    continue
                if skip and skip(r):
                    continue
                if box_mean(fm['core'], fm['cell'], r) > 0 or (fm['cat'] and meet(r, fm['cat'])):
                    continue
                legs = box_mean(fm['legs'], fm['cell'], r)
                if legs > .3:
                    continue
                score = (max(0, box_mean(fm['lum'], fm['tc'], r) - 150) * 2 + box_mean(fm['busy'], fm['tc'], r) * 1.2
                         + legs * 150 + (abs(left - anchor[0]) + max(0, top - anchor[1])) * .08 + (sizes[0][0] - w) * .1)
                if low:  # owner 10.10 «верх заполнен, а низ пустует»: the text is high — the window goes into the free low part
                    score += (SAFE[3] - (top + h)) * .06
                if best is None or score < best[0]:
                    best = (score, left, top, w, h)
    return best[1:] if best else None


def spot(photo, para, busy, after):
    """(left, top, width, max height) for a paragraph that continues the block `after`."""
    # 12.10 photo packs: a paragraph to the left of the first one and above its end is read first — not there
    r = place(photo, tuple((w, para_h(para, w)) for w in (480, 440, 400, 360, 320)), busy, (after[0], after[3]), after[1] + 30,
              skip=lambda b: b[2] <= after[0] and b[1] < after[3])
    return (r[0], r[1], r[2], min(r[3] + 46, SAFE[3] - r[1])) if r else None


LOGO = 150  # the logo tile, px


def logo_html(key, photo, busy, anchor, job, shift=0):
    """A white tile with the tool's real logo, slightly turned, in a free place near `anchor` (donors' n8n tile).
    shift: the photo is drawn that many px higher (the cards cover) — the free place is found on the photo itself."""
    if not (job / 'shots' / f'{key}-logo.png').is_file():
        raise Fail(f'нет логотипа {key}: сначала crs logo {job.name} {key} https://<сайт инструмента>')
    # owner 10.10 «иконок почему-то нет»: a smaller tile rather than none when the photo is tight
    if shift:
        busy = [(l, t + shift, r_, b + shift) for l, t, r_, b in busy]
        anchor = (anchor[0], anchor[1] + shift)
    r = place(photo, ((LOGO, LOGO), (124, 124), (104, 104)), tuple(busy), anchor, SAFE[1] + 12 + shift)
    if not r:
        return ''
    r = (r[0], r[1] - shift, r[2], r[3])
    # 10.10 Pomelli: a white logo vanished on the white tile (five empty tiles) — a light logo gets a dark tile
    dark = ' style="background:#1b1714"' if logo_light(job / 'shots' / f'{key}-logo.png') else ''
    return (f'    <div class="logo-tile" data-chk="card" data-name="логотип" style="left:{r[0]}px;top:{r[1]}px;'
            f'width:{r[2]}px;height:{r[3]}px" data-in="1.1" data-fx="pop"><span class="lt"{dark}>'
            f'<img src="assets/logo-{key}.png"></span></div>\n')


@functools.lru_cache(None)
def logo_light(path):
    """True when the visible pixels of a logo are light (mean luminance > 215 of 255): it needs a dark tile."""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-vf', 'scale=48:48,format=rgba',
                        '-f', 'rawvideo', '-'], capture_output=True)
    data = p.stdout
    lum, n = 0.0, 0
    for i in range(0, len(data) - 3, 4):
        r, g, b, a = data[i], data[i + 1], data[i + 2], data[i + 3]
        if a > 128:
            lum += 0.2126 * r + 0.7152 * g + 0.0722 * b
            n += 1
    return bool(n) and lum / n > 215


def cue_box(css):
    """Rough box of the cue placed by its css (right + top or bottom)."""
    num = lambda k: int(re.search(rf'{k}:(\d+)px', css).group(1)) if re.search(rf'{k}:(\d+)px', css) else None
    right = num('right')
    top = num('top') if num('top') is not None else H - (num('bottom') or 96) - 50
    return (W - (right or 56) - 380, top, W - (right or 56), top + 50)


def cue_after(css, first, second, others):
    """The cue reads after the last paragraph: moved under the second one if it sat on it or between the two."""
    box = cue_box(css)
    if not (meet(box, (second[0] - 10, second[1] - 10, second[2] + 10, second[3] + 10)) or first[1] < box[1] < second[1]):
        return css
    new = (second[2] - 380, second[3] + 18, second[2], second[3] + 68)
    if new[3] > SAFE[3] or any(meet(new, o) for o in others):
        return css
    return f'right:{W - second[2]}px;top:{second[3] + 18}px'


def check(slides, measured, shrink=None, first=1):
    cell, masks, cats = keepout()
    errors, warnings = [], []
    for n, (s, items) in enumerate(zip(slides, measured), first):
        (core, legs), cat = masks.get(s['photo'], (set(), set())), cats.get(s['photo'])
        tcore, tlegs = core, legs  # what the text keeps off
        if CARDS and s.get('type') == 'cover':  # the headline lies on the dark shade over her body; a face stays clear
            shift = cover_card_place(s, s['photo'])[2]  # the photo is drawn that much higher: so are her masks
            up = lambda cells: {(y - shift, x) for y, x in cells}
            core, legs = up(core), up(legs)
            tcore, tlegs = up(card_face(s['photo'])[0]), set()
            if cat:
                cat = (cat[0], cat[1] - shift, cat[2], cat[3] - shift)
        elif CARDS and s.get('type') == 'cta' and CTA.get('shift'):  # a pool ending's photo is drawn lower
            shift = CTA['shift']
            core, legs = {(y + shift, x) for y, x in core}, {(y + shift, x) for y, x in legs}
            tcore, tlegs = core, legs
            if cat:
                cat = (cat[0], cat[1] + shift, cat[2], cat[3] + shift)
        where = f'слайд {n}'
        fits = [i for i in items if i['kind'] == 'fit']  # the page's own fitting (anim-cards.js)
        foots = [i for i in items if i['kind'] == 'foot']  # a card's footer: the nick and «листай» (the crab keeps off)
        items = [i for i in items if i['kind'] not in ('fit', 'foot')]
        for f_ in fits:
            if f_['now'] < f_['was'] * 0.8:
                warnings.append(f'{where}: «{f_["name"]}» не влезал, шрифт уменьшен с {f_["was"]} до {f_["now"]} px — лучше короче')
            elif f_['name'] == 'текст' and f_['now'] < 34:
                warnings.append(f'{where}: текст карточки ужат до {f_["now"]} px, чтобы осталось место окну — короче на фразу '
                                'читался бы крупнее')
        if CARDS and s.get('type') in BODY_TYPES:
            chars = sum(len(re.sub(r'<[^>]+>', '', p)) for p in paras(s))
            for i in items:
                need = CARD_SLOT_MIN_ROW if s.get('row') else CARD_SLOT_MIN
                if i['kind'] == 'card' and i['name'] in ('вставка', 'место окна') and i['box'][3] - i['box'][1] < need:
                    errors.append(f'{where}: окну под текстом тесно ({round(i["box"][3] - i["box"][1])} px, нужно от '
                                  f'{need}) — сократи абзацы (сейчас {chars} знаков) или, если показывать нечего, '
                                  'see «нет окна»')
            reach = max((q[3] for i in items if i['kind'] == 'text' for q in (i['lines'] or [i['box']])), default=0)
            if reach > CARD_TEXT_BOTTOM:
                errors.append(f'{where}: текст не помещается на слайд (доходит до {round(reach)} px из {CARD_TEXT_BOTTOM}) — '
                              'сократи абзацы')
        texts = [(i, q) for i in items if i['kind'] == 'text' for q in (i['lines'] or [i['box']])]
        crabs = [i for i in items if i['kind'] == 'crab']
        items = [i for i in items if i['kind'] != 'crab']
        cards = []
        for i in items:  # a library insert is checked by what is visible of it (it may reach out of its place)
            if i['kind'] != 'card':
                continue
            if i.get('ink'):
                l, t, r, b = i['box']
                spill = max(l - i['ink'][0], t - i['ink'][1], i['ink'][2] - r, i['ink'][3] - b)
                if spill > 40:
                    warnings.append(f'{where}: вставка вылезает за своё место на {round(spill)} px')
                i = {**i, 'box': i['ink']}
            cards.append(i)
        hits = {}  # the crab may sit on the insert, never on the heroine (all of her — owner 10.10), the cat or the text
        for c in crabs:
            b = c['box']
            if on_mask(b, cell, core) > 0.03 or on_mask(b, cell, legs) > 0.08:
                hits.setdefault('героиню', []).append(c.get('t'))
            if cat and meet(b, cat) > 0.1 * max(1, (b[2] - b[0]) * (b[3] - b[1])):
                hits.setdefault('кота', []).append(c.get('t'))
            for i, q in texts:
                if meet(q, c['box']) > 600:
                    hits.setdefault(f'«{i["name"]}»', []).append(c.get('t'))
            for i in foots:
                if meet(i['box'], b) > 600:
                    hits.setdefault(f'«{i["name"]}» в подвале', []).append(c.get('t'))
            for i in items:  # the logo tile stays visible (pilot 10.10: the crab sat on it twice)
                if i['kind'] == 'card' and i['name'] == 'логотип':
                    lb = i['box']
                    if meet(lb, b) > 0.12 * max(1, (lb[2] - lb[0]) * (lb[3] - lb[1])):
                        hits.setdefault('логотип', []).append(c.get('t'))
        for what, ts in hits.items():
            when = ', '.join(f'{t:g}' for t in sorted(set(t for t in ts if t is not None)))
            errors.append(f'{where}: краб закрывает {what} (на {when} с) — уведи его в свободное место кадра')
        # how to shorten, said here: 8.10 the agent went to read the mode's code to learn what «310 > 300 px» needs
        kind = (s.get('card') or {}).get('kind')
        how = (' — снимок высокий для этого места: crop шире или ниже (меньше h)' if kind == 'site' else
               ' — сократи' if kind in ('fan', 'handoff', 'telegram') else
               ' — шрифт карточки уже уменьшен до предела: убери строку или укороти пункты')
        for i in items:
            l, t, r, b = i['box']
            over = max(SAFE[0] - l, SAFE[1] - t, r - SAFE[2], b - SAFE[3])
            if over > 1:
                errors.append(f'{where}: «{i["name"]}» выходит за кадр или на подпись блога внизу (на {round(over)} px) '
                              '— сократи')
            if i['maxh'] and b - t > i['maxh'] + 2:
                errors.append(f'{where}: «{i["name"]}» выше отведённого места ({round(b - t)} > {i["maxh"]} px)'
                              + (how if i['name'] == 'карточка' else ' — сократи'))
        for i, q in texts:
            share, low = on_mask(q, cell, tcore), on_mask(q, cell, tlegs)
            if share > 0.02:
                errors.append(f'{where}: «{i["name"]}» лежит на героине ({share:.0%} строки) — сократи строку'
                              if tcore is core else
                              f'{where}: «{i["name"]}» закрывает лицо героини ({share:.0%} строки) — сократи заголовок '
                              'на строку или подпись: тогда он не дойдёт до лица')
            elif low > 0.10 and i['name'] != 'обещание':  # the ending's promise stands on the dark trousers by design
                warnings.append(f'{where}: «{i["name"]}» заходит на ноги героини ({low:.0%} строки)')
            if cat and meet(q, cat) > 0.15 * (q[2] - q[0]) * (q[3] - q[1]):
                warnings.append(f'{where}: «{i["name"]}» заходит на кота')
        for c in cards:
            share, low = on_mask(c['box'], cell, core), on_mask(c['box'], cell, legs)
            if share > 0.03:
                errors.append(f'{where}: карточка закрывает героиню ({share:.0%} площади)')
            elif share > 0.01:
                warnings.append(f'{where}: карточка задевает героиню ({share:.0%} площади)')
            # cards over her knees are the approved layouts (a6, vibe5): not reported
            for i, q in texts:
                if meet(q, c['box']) > 30:
                    errors.append(f'{where}: «{i["name"]}» налезает на карточку')
        for a in range(len(texts)):
            for b_ in range(a + 1, len(texts)):
                (ia, qa), (ib, qb) = texts[a], texts[b_]
                if ia is not ib and meet(qa, qb) > 30:
                    errors.append(f'{where}: «{ia["name"]}» и «{ib["name"]}» налезают друг на друга')
        for name, (was, now) in (shrink or {}).get(str(n), {}).items():
            if now < was * 0.8:
                warnings.append(f'{where}: «{name}» не влезал, шрифт уменьшен с {was} до {now} px — лучше короче')
    return sorted(set(errors), key=errors.index), sorted(set(warnings), key=warnings.index)


STILL_AT = 5.0  # s: the moment of the slide the stills show


def build_key(d):
    """Everything a built slide's still depends on: its page, every asset it loads and the measuring code."""
    h = hashlib.sha1((FIT_JS + RECTS_JS + CRAB_JS + str(STILL_AT) + str(CRAB_TIMES)).encode('utf-8'))
    for p in sorted(d.rglob('*')):
        if p.is_file() and p.name != 'render.log':
            h.update(p.relative_to(d).as_posix().encode('utf-8') + b'\0')
            h.update(p.read_bytes())
    return h.hexdigest()[:24]


class Stills:
    """Fit (first pass) and shoot + measure (second pass) the built slides. A slide built exactly as at the last
    preview comes from review/.stills (8.10 HUTnQc: 9 previews an order at ~10 s each, mostly re-shooting slides
    nobody changed); one browser serves both passes and starts only for a changed slide."""

    def __init__(self, job, name='.stills'):
        self.dir = job / 'review' / name  # a builder's `crs slide` keeps its own cache: they run in parallel
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            self.old = json.loads((self.dir / 'cache.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.old = {}
        self.new, self.shot = {}, 0
        self.pw = self.browser = self.page = None
        self.js = []  # script errors of the page open now (a builder's fragment)

    def open(self, d):
        if self.page is None:
            self.pw = sync_playwright().start()
            self.browser = self.pw.chromium.launch()
            self.page = self.browser.new_page(viewport={'width': W, 'height': H})
            self.page.add_init_script('window.__timelines = {}; window.__insErrors = [];')
            self.page.on('pageerror', lambda e: self.js.append(str(e)[:300]))
        self.js = []
        self.page.goto((d / 'index.html').as_uri(), wait_until='load')
        self.page.wait_for_function('window.__timelines.main !== undefined', timeout=20000)
        return self.page

    def measure(self, page):
        """Boxes at STILL_AT, the crab at CRAB_TIMES, script errors: what check() and the builders need."""
        rects = page.evaluate(RECTS_JS)
        # a cards page fits its headlines and text itself (anim-cards.js): check() warns about a large shrink
        rects += [{'kind': 'fit', 'name': k, 'was': v[0], 'now': v[1]}
                  for k, v in (page.evaluate('() => window.__fit || {}') or {}).items()]
        if page.evaluate('() => !!document.querySelector(\'[data-chk="crab"]\')'):
            for t in CRAB_TIMES:
                page.evaluate(f'() => {{ window.__timelines.main.seek({t}, false); return true; }}')
                rects += [{**c, 't': t} for c in page.evaluate(CRAB_JS)]
            page.evaluate(f'() => {{ window.__timelines.main.seek({STILL_AT}, false); return true; }}')
        js = self.js + page.evaluate('() => window.__insErrors || []')
        return rects, sorted(set(js), key=js.index)

    def times(self, d, folder, times):
        """One slide at several moments (a builder's `crs slide`): folder/tN.N.png, the boxes and script errors."""
        page = self.open(d)
        page.evaluate('document.fonts.ready.then(() => true)')
        files = []
        for t in times:
            page.evaluate(f'() => {{ window.__timelines.main.seek({t}, false); return true; }}')
            page.wait_for_timeout(150)
            files.append(folder / f't{t:04.1f}.png')
            page.screenshot(path=str(files[-1]))
        page.evaluate(f'() => {{ window.__timelines.main.seek({STILL_AT}, false); return true; }}')
        return files, *self.measure(page)

    def fit(self, root, count):
        sizes = {}
        for n in range(1, count + 1):
            key = 'fit-' + build_key(root / f's{n:02d}')
            got = self.old.get(key)
            if got is None:
                got = self.open(root / f's{n:02d}').evaluate(FIT_JS)
            self.new[key] = got
            sizes[str(n)] = json.loads(json.dumps(got))  # the caller evens paragraph sizes in place
        return sizes

    def shoot(self, root, count, folder):
        measured, js = [], {}
        for n in range(1, count + 1):
            key = 'shot-' + build_key(root / f's{n:02d}')
            png = self.dir / f'{key}.png'
            got = self.old.get(key)
            if isinstance(got, list):  # a cache of before the light mode: boxes only
                got = {'rects': got, 'js': []}
            if got is None or not png.is_file():
                page = self.open(root / f's{n:02d}')
                page.evaluate('document.fonts.ready.then(() => true)')
                page.evaluate(f'() => {{ window.__timelines.main.seek({STILL_AT}, false); return true; }}')  # seek() returns the timeline
                page.wait_for_timeout(200)
                page.screenshot(path=str(png))
                rects, errs = self.measure(page)
                got = {'rects': rects, 'js': errs}
                self.shot += 1
            shutil.copy(png, folder / f'slide-{n:02d}.png')
            self.new[key] = got
            measured.append(got['rects'])
            if got['js']:
                js[n] = got['js']
        self.js_errors = js
        return measured

    def close(self, keep=True):
        if self.browser:
            self.browser.close()
        if self.pw:
            self.pw.stop()
        if not keep:
            return
        for p in self.dir.glob('shot-*.png'):  # the cache holds the last preview only
            if p.stem not in self.new:
                p.unlink()
        (self.dir / 'cache.json').write_text(json.dumps(self.new, ensure_ascii=False), encoding='utf-8')


def sheet(folder, count, name):
    cols = min(4, count)
    rows = -(-count // cols)
    ffmpeg('-framerate', '1', '-start_number', '1', '-i', str(folder / 'slide-%02d.png'), '-frames:v', '1',
           '-vf', f'scale=540:-1,tile={cols}x{rows}:color=white', '-q:v', '2', str(folder / name))


# ---------- commands ----------
def new_video(slug, url, account=None, brief_file=None):
    """The order of a video donor, at once: the download and the speech take minutes, run.py does them (crs fetch)."""
    job = job_dir(slug)
    if (job / 'job.json').exists():
        raise Fail(f'заказ {slug} уже есть')
    extra, brief = new_options(account, brief_file)
    video = YOUTUBE.match(url or '')
    if not video:
        raise Fail('нужна ссылка на ролик YouTube')
    vid = video.group(1)
    for d in ('donor', 'notes', 'shots', 'review', 'out', 'agent'):
        (job / d).mkdir(parents=True, exist_ok=True)
    save_brief(job, brief)
    save_job(job, {'slug': slug, 'donor_url': f'https://www.youtube.com/watch?v={vid}', 'donor_code': vid,
                   'donor_kind': 'video', 'author': None, 'donor_slides': None,
                   'created': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                   'state': 'new', 'mode': 'carousel-test', **extra})
    log(job, 'order', code=vid, kind='video')
    return {'ok': True, 'slug': slug, 'donor': vid, 'kind': 'video', 'next': 'crs fetch'}


def cmd_fetch(slug):
    """Video donor: the speech is the donor's text (notes/donor-text.md, and donor/speech.txt for the verbatim check,
    which the agent cannot write), the frame sheets show what it shows on screen."""
    job, data = load_job(slug)
    if data.get('donor_kind') != 'video':
        raise Fail('crs fetch — только для донора-ролика')
    if (job / 'donor' / 'meta.json').is_file() and (job / 'donor' / 'speech.txt').is_file():
        return {'ok': True, 'slug': slug, 'reused': True}
    p = run([FACTORY_PY, str(CODE / 'tools' / 'yt_fetch.py'), data['donor_url']], timeout=3600)
    try:
        meta = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        meta = {'ok': False, 'error': (p.stdout + p.stderr).strip()[-800:]}
    if not meta.get('ok'):
        raise Fail('YouTube: ' + str(meta.get('error'))[:800])
    src = Path(meta['dir'])
    for name in ['transcript.txt', 'speech.txt', 'sheet.jpg'] + meta['sheets'] + ['meta.json']:  # meta last: «скачан»
        shutil.copy(src / name, job / 'donor' / name)
    desc ='\n'.join(l for l in str(meta.get('description') or '').splitlines() if l.strip())
    (job / 'notes' / 'donor-text.md').write_text(
        f'# Донор — ролик «{meta.get("title")}» ({meta.get("author")}, {round(meta["duration"])} с), речь как распознана\n'
        '# Записал crs new: сверка «подряд не больше 5 слов донора» идёт по этой речи и по donor/speech.txt\n\n'
        + (src / 'transcript.txt').read_text(encoding='utf-8')
        + (f'\n# Описание ролика\n{desc}\n' if desc else ''), encoding='utf-8')
    _, data = load_job(slug)  # run.py may have changed the state meanwhile
    data.update(author=meta.get('author'), title=meta.get('title'), duration=meta['duration'], views=meta.get('views'),
                likes=meta.get('likes'), comments=meta.get('comments'))
    save_job(job, data)
    log(job, 'donor', code=meta['id'], kind='video', duration=meta['duration'], reused=meta.get('reused'))
    return {'ok': True, 'slug': slug, 'donor': meta['id'], 'kind': 'video', 'author': meta.get('author'),
            'title': meta.get('title'), 'duration': meta['duration'], 'water_check': meta['duration'] > WATER_SECONDS}


def cmd_frame(slug, seconds):
    """A large frame of the video donor at a moment: a prompt, a name or an interface too small on the sheets."""
    job, data = load_job(slug)
    if data.get('donor_kind') != 'video':
        raise Fail('crs frame — только для донора-ролика')
    try:
        t = float(seconds)
    except ValueError:
        raise Fail('секунды числом, например 12.5')
    meta = json.loads((job / 'donor' / 'meta.json').read_text(encoding='utf-8'))
    if not 0 <= t <= meta['duration']:
        raise Fail(f'момент вне ролика (0–{meta["duration"]} с)')
    target = job / 'donor' / 'frames' / f'frame-{t:07.2f}.jpg'
    target.parent.mkdir(exist_ok=True)
    ffmpeg('-ss', f'{t:.2f}', '-i', meta['video'], '-frames:v', '1', '-vf', "scale='min(1080,iw)':-2", '-q:v', '2', str(target))
    return {'ok': True, 'frame': target.relative_to(job).as_posix(), 'note': 'посмотри картинку read_file'}


def cmd_new(slug, url, account=None, brief_file=None):
    job = job_dir(slug)
    if (job / 'job.json').exists():
        raise Fail(f'заказ {slug} уже есть')
    if YOUTUBE.match(url or ''):
        return new_video(slug, url, account, brief_file)
    m = re.search(r'instagram\.com/(?:[\w.]+/)?(?:p|reel)/([A-Za-z0-9_-]{5,20})', url or '')
    if not m:
        raise Fail('нужна ссылка на пост Instagram: https://www.instagram.com/p/<код>/')
    extra, brief = new_options(account, brief_file)
    code = m.group(1)
    src = DONORS / code
    if not (src / 'meta.json').is_file():  # a donor fetched once is reused
        p = run([FACTORY_PY, str(CODE / 'tools' / 'ig_fetch.py'), 'post', f'https://www.instagram.com/p/{code}/'], timeout=300)
        if p.returncode:
            raise Fail('Instagram: ' + (p.stdout + p.stderr).strip()[-800:])
    meta = json.loads((src / 'meta.json').read_text(encoding='utf-8'))
    if any(x.get('video') for x in meta['slides']):
        log_note = 'в доноре есть видео-слайды: берём их обложки'
    else:
        log_note = ''
    (job / 'donor').mkdir(parents=True)
    for x in meta['slides']:
        shutil.copy(src / x['file'], job / 'donor' / x['file'])
    shutil.copy(src / 'meta.json', job / 'donor' / 'meta.json')
    n = len(meta['slides'])
    ffmpeg('-framerate', '1', '-start_number', '1', '-i', str(job / 'donor' / 'slide-%02d.jpg'), '-frames:v', '1',
           '-vf', f'scale=360:-1,tile={min(n, 6)}x{-(-n // 6)}:padding=6:margin=6:color=white', '-q:v', '3',
           str(job / 'donor' / 'sheet.jpg'))
    for d in ('shots', 'review', 'out', 'agent'):
        (job / d).mkdir(exist_ok=True)
    save_brief(job, brief)
    save_job(job, {'slug': slug, 'donor_url': f'https://www.instagram.com/p/{code}/', 'donor_code': code,
                   'author': meta['author'], 'donor_slides': n, 'likes': meta.get('likes'),
                   'comments': meta.get('comments'), 'created': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                   'state': 'new', 'mode': 'carousel-test', **extra})
    log(job, 'donor', code=code, slides=n, note=log_note)
    return {'ok': True, 'slug': slug, 'donor': code, 'author': meta['author'], 'slides': n, 'note': log_note}


def cmd_status(slug):
    job, data = load_job(slug)
    checks = job / 'review' / 'checks.json'
    data['files'] = sorted(p.relative_to(job).as_posix() for p in job.rglob('*')
                           if p.is_file() and not p.relative_to(job).as_posix().startswith(('build/', 'agent/run')))[:200]
    if checks.is_file():
        data['checks'] = json.loads(checks.read_text(encoding='utf-8'))
    return data


SCREEN_REUSE = 1800  # s: a crop of a page shot within half an hour is cut from its saved first screen, no reload
CROP_MIN = .15


def crop_box(crop):
    """"x,y,w,h" (fractions of the first screen) -> (box, widened). 8.10 (HUTnQc): a height of 0.105 was refused and
    cost the agent a round — a narrow side is widened around its centre instead."""
    try:
        box = [float(v) for v in crop.split(',')]
    except ValueError:
        box = []
    if len(box) != 4 or not all(0 <= v <= 1 for v in box) or box[2] <= 0 or box[3] <= 0:
        raise Fail('crop — "x,y,w,h" долями первого экрана (0..1): например "0.39,0.21,0.5,0.54"')
    widened = False
    for at, size in ((0, 2), (1, 3)):
        if box[size] < CROP_MIN:
            box[at] = min(max(0.0, box[at] + box[size] / 2 - CROP_MIN / 2), 1 - CROP_MIN)
            box[size], widened = CROP_MIN, True
        box[at] = min(box[at], 1 - CROP_MIN)
        box[size] = min(box[size], 1 - box[at])
    return box, widened


def crop_candidates(page):
    """Ready crops of the big pictures, players and canvases of the first screen (page_shot's boxes, image px at DPR 2):
    8.10 the agent guessed crops of the Thinking Orbs demo three times."""
    boxes = ((page.get('shots') or {}).get('top') or {}).get('boxes') or {}
    out = []
    for r, close in [(r, False) for r in boxes.get('images') or []] + [(r, True) for r in boxes.get('visuals') or []]:
        x, y, w, h = r['x'] / 2880, r['y'] / 1800, r['w'] / 2880, r['h'] / 1800
        if x >= .9 or y >= .9 or (not close and w * h < .02):  # off the first screen or a small icon
            continue
        if close:  # a small live demo with its label beside it: 0.2 x 0.16 around it
            x, y, w, h = x + w / 2 - .1, y + h / 2 - .08, .2, .16
        else:
            x, y, w, h = x - .02, y - .02, w + .04, h + .04
        x, y = min(max(0.0, x), .85), min(max(0.0, y), .85)
        try:
            box, _ = crop_box(f'{x},{y},{max(.01, min(w, 1 - x))},{max(.01, min(h, 1 - y))}')
        except Fail:
            continue
        if any(meet((box[0], box[1], box[0] + box[2], box[1] + box[3]), (c[0], c[1], c[0] + c[2], c[1] + c[3]))
               > .6 * box[2] * box[3] for c, _, _ in out):
            continue
        out.append((box, (r.get('text') or '').strip()[:40], close))
    out.sort(key=lambda c: (c[2], -c[0][2] * c[0][3]))
    return [{'crop': ','.join(f'{v:.2f}' for v in box),
             'what': ('крупно: живое демо (canvas/видео)' if close else text or 'картинка / холст / видео')}
            for box, text, close in out[:6]]


def crop_grid(src, dst, candidates):
    """The first screen with a 0.1 grid and the numbered candidates: a crop chosen once, not guessed."""
    f = ['crop=iw:min(ih\\,1800):0:0', 'scale=1440:-2', 'drawgrid=w=144:h=90:t=1:c=0xff2d55@0.5']
    for i in range(1, 10):
        f += [f"drawtext=text='{i / 10:.1f}':x={144 * i + 3}:y=3:fontsize=20:fontcolor=white:box=1:boxcolor=0xff2d55@0.85",
              f"drawtext=text='{i / 10:.1f}':x=3:y={90 * i + 3}:fontsize=20:fontcolor=white:box=1:boxcolor=0xff2d55@0.85"]
    for n, c in enumerate(candidates, 1):
        x, y, w, h = (float(v) for v in c['crop'].split(','))
        f += [f'drawbox=x={x * 1440:.0f}:y={y * 900:.0f}:w={w * 1440:.0f}:h={h * 900:.0f}:color=0x00c853@0.95:t=4',
              f"drawtext=text='{n}':x={x * 1440 + 8:.0f}:y={y * 900 + 8:.0f}:fontsize=34:fontcolor=white:box=1:"
              'boxcolor=0x00c853@0.95:boxborderw=6']
    ffmpeg('-i', str(src), '-vf', ','.join(f), '-q:v', '4', str(dst))


def cmd_shot(slug, key, url, crop=None):
    """crop = "x,y,w,h" — the part of the first screen (fractions 0..1) the card shows: the product's interface, not
    the whole landing (owner 6.10 on n8n: «почему не показан визуальный реальный конструктор как в доноре?»).
    Every shot keeps the page's first screen without floating bars (shots/.screens): a crop of the same page within
    SCREEN_REUSE is cut from it at once, and the answer gives ready crops and a grid to choose from."""
    job, _ = load_job(slug)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,40}', key or ''):
        raise Fail('key — латиница в нижнем регистре, цифры и дефис: например magicpatterns')
    parts = urllib.parse.urlsplit(url or '')
    if parts.scheme != 'https' or not parts.hostname:
        raise Fail('нужен https-адрес публичной страницы')
    box, widened = crop_box(crop) if crop else (None, False)
    shots = job / 'shots'
    screens = shots / '.screens'
    screens.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
    clean, saved = screens / f'{tag}-clean.png', screens / f'{tag}.json'
    reused = bool(box) and clean.is_file() and saved.is_file() and time.time() - clean.stat().st_mtime < SCREEN_REUSE
    if reused:
        page = json.loads(saved.read_text(encoding='utf-8'))
    else:
        spec = {'url': url, 'name': key, 'width': 1440, 'theme': 'light', 'find': [], 'out': str(shots),
                'hide_fixed': bool(box), 'settle_ms': 6000 if box else 0,  # a cropped interface: no floating menu, drawn
                'clean': str(clean)}
        try:  # page_shot gives up on a frozen page itself (75 s); this is the last guard
            p = run([FACTORY_PY, str(CODE / 'tools' / 'page_shot.py'), json.dumps(spec)], timeout=120,
                    env={'PLAYWRIGHT_BROWSERS_PATH': BROWSERS, 'HOME': '/home/factory', 'PATH': '/usr/local/bin:/usr/bin:/bin'})
        except subprocess.TimeoutExpired:
            raise Fail('страница не снялась за 2 минуты (тяжёлая или зависает) — сними другую страницу сайта (обзор, '
                       'галерея, картинка из документации) или нарисуй карточку тем, что донор показывает на экране')
        if p.returncode:
            raise Fail('страница не снялась: ' + (p.stdout + p.stderr).strip()[-600:])
        try:
            shot = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            shot = {}
        if shot.get('blocked'):
            raise Fail(f'страница не снялась: {shot["blocked"]} — сними другую страницу сайта (обзор, галерея, картинка '
                       'из документации) или нарисуй карточку тем, что донор показывает на экране')
        page = {'url': url, 'final_url': shot.get('final_url'), 'title': shot.get('title') or shot.get('doc_title'),
                'candidates': crop_candidates(shot)}
        saved.write_text(json.dumps(page, ensure_ascii=False), encoding='utf-8')
    if box:  # the screenshot is 1440 px wide at DPR 2: the first screen is 2880 x 1800
        region = f'crop={round(2880 * box[2])}:{round(1800 * box[3])}:{round(2880 * box[0])}:{round(1800 * box[1])}'
        src = clean if clean.is_file() else shots / f'{key}-top.png'
    else:
        region, src = 'crop=2880:1800:0:0', shots / f'{key}-top.png'
    ffmpeg('-i', str(src), '-vf', f'{region},scale=1000:-2', '-q:v', '2', str(shots / f'{key}-card.jpg'))
    if clean.is_file():
        crop_grid(clean, shots / f'{key}-grid.jpg', page.get('candidates') or [])
    log(job, 'shot', key=key, url=url, crop=crop, reused=reused)
    result = {'ok': True, 'card': f'shots/{key}-card.jpg'}
    final = page.get('final_url')
    if final and final.rstrip('/') != url.rstrip('/'):
        result['moved'] = f'страница открылась как {final} — снят этот адрес; проверь, что это нужный продукт'
    if page.get('title'):
        result['title'] = page['title']
    if box:
        result['crop'] = ','.join(f'{v:.2f}' for v in box) + (' (узкая сторона расширена до 0.15)' if widened else '')
        result['reused'] = reused
    if clean.is_file():
        result['grid'] = f'shots/{key}-grid.jpg'
        result['candidates'] = page.get('candidates') or []
    result['note'] = ('посмотри карточку: баннер, пусто или стена «докажи, что не бот» — другая страница сайта или '
                      'карточка note. Интерфейс мелко — crop "x,y,w,h" (доли первого экрана): возьми готовый из '
                      'candidates или выбери по grid (первый экран с сеткой 0.1 и номерами кандидатов) — с первого раза. '
                      'Crop той же страницы режется из сохранённого первого экрана без новой загрузки. В слайде карточка '
                      '400–510 px шириной: надписи интерфейса читаются при crop шириной 0.15–0.35')
    return result


LOGO_JS = '''() => [...document.querySelectorAll('link[rel~="icon"], link[rel="apple-touch-icon"], link[rel="shortcut icon"], link[rel="mask-icon"]')]
  .map(l => ({href: l.href, rel: l.rel, sizes: l.getAttribute('sizes') || '', type: l.type || ''}))'''


TRIM_JS = '''async (src) => {
  const img = new Image(); img.src = src; await img.decode();
  const svg = src.startsWith('data:image/svg');  // vector: drawn big, not at its nominal 32 px
  const w = svg ? 512 : img.naturalWidth, h = svg ? 512 : img.naturalHeight;
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0, w, h);
  const d = g.getImageData(0, 0, w, h).data;
  const px = (x, y) => { const i = (y * w + x) * 4; return [d[i], d[i + 1], d[i + 2], d[i + 3]]; };
  const bg = px(0, 0);  // the icon's own background (or transparency)
  const mark = (x, y) => { const p = px(x, y); if (p[3] < 30) return false; if (bg[3] < 30) return true;
    return Math.abs(p[0] - bg[0]) + Math.abs(p[1] - bg[1]) + Math.abs(p[2] - bg[2]) > 60; };
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (mark(x, y)) {
    if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y; }
  if (x1 < 0) return null;
  const solid = bg[3] >= 30 && (bg[0] + bg[1] + bg[2]) < 600;  // a coloured badge (Telegram's circle): keep it whole
  if (solid) { x0 = 0; y0 = 0; x1 = w - 1; y1 = h - 1; }
  const s = Math.max(x1 - x0, y1 - y0) + 1, cx = (x0 + x1 + 1) / 2, cy = (y0 + y1 + 1) / 2;
  const o = document.createElement('canvas'); o.width = o.height = 512;
  const og = o.getContext('2d'); og.imageSmoothingQuality = 'high';
  if (!solid) {  // the light background goes: the tile is white anyway
    const k = g.getImageData(0, 0, w, h); for (let i = 0; i < k.data.length; i += 4) {
      const dist = Math.abs(k.data[i] - bg[0]) + Math.abs(k.data[i + 1] - bg[1]) + Math.abs(k.data[i + 2] - bg[2]);
      if (bg[3] >= 30 && dist <= 60) k.data[i + 3] = 0; }
    g.putImageData(k, 0, 0); }
  og.drawImage(c, cx - s / 2, cy - s / 2, s, s, 0, 0, 512, 512);
  return o.toDataURL('image/png');
}'''


def cmd_logo(slug, key, url):
    """The tool's real logo from its own site (the icons the site declares, else /favicon.ico) -> shots/<key>-logo.png:
    shown as a white tile on a slide (`"logo": "<key>"`), like the donors' n8n tile (owner 6.10: «почему нет
    реального ярлыка n8n»)."""
    job, _ = load_job(slug)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,40}', key or ''):
        raise Fail('key — латиница в нижнем регистре, цифры и дефис: например n8n')
    parts = urllib.parse.urlsplit(url or '')
    if parts.scheme != 'https' or not parts.hostname:
        raise Fail('нужен https-адрес сайта инструмента')
    import ipaddress
    import socket
    for info in socket.getaddrinfo(parts.hostname, 443):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise Fail('адрес не публичный')
    shots = job / 'shots'
    shots.mkdir(exist_ok=True)
    best = None  # (rank, bytes, ext)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 800})
        page.goto(f'https://{parts.hostname}/', wait_until='load', timeout=45000)
        links = page.evaluate(LOGO_JS) + [{'href': f'https://{parts.hostname}/apple-touch-icon.png', 'rel': 'apple-touch-icon',
                                            'sizes': '180x180', 'type': ''},
                                           {'href': f'https://{parts.hostname}/favicon.ico', 'rel': 'icon', 'sizes': '', 'type': ''}]
        for link in links:
            href = link['href']
            if not href.startswith('https://') or link['rel'] == 'mask-icon':  # mask icons are one-colour silhouettes
                continue
            try:
                r = page.request.get(href, timeout=20000)
            except Exception:
                continue
            body, ctype = r.body() if r.ok else b'', r.headers.get('content-type', '')
            if len(body) < 100:
                continue
            if body[:8] == b'\x89PNG\r\n\x1a\n':
                ext, size = 'png', int.from_bytes(body[16:20], 'big')
            elif b'<svg' in body[:2000]:
                ext, size = 'svg', 512
            elif body[:4] == b'\x00\x00\x01\x00' or 'icon' in ctype:
                ext, size = 'ico', 64
            else:
                continue
            if best is None or size > best[0]:
                best = (size, body, ext)
        browser.close()
    if not best:
        raise Fail('на сайте не нашлось иконки — возьми скриншот страницы (crs shot) или обойдись без логотипа')
    raw = shots / f'{key}-logo-src.{best[2]}'
    raw.write_bytes(best[1])
    out_ = shots / f'{key}-logo.png'
    if best[2] == 'ico':
        ffmpeg('-i', str(raw), str(out_))
        src = 'data:image/png;base64,' + base64.b64encode(out_.read_bytes()).decode()
    else:
        src = f'data:image/{"svg+xml" if best[2] == "svg" else "png"};base64,' + base64.b64encode(best[1]).decode()
    with sync_playwright() as p:  # the mark itself, without the icon's own margins and background (6.10: n8n's was small)
        browser = p.chromium.launch()
        page = browser.new_page()
        trimmed = page.evaluate(TRIM_JS, src)
        browser.close()
    if not trimmed:
        raise Fail('иконка пустая — обойдись без логотипа')
    out_.write_bytes(base64.b64decode(trimmed.split(',', 1)[1]))
    log(job, 'logo', key=key, url=url, size=best[0], ext=best[2])
    return {'ok': True, 'logo': f'shots/{key}-logo.png', 'size': best[0],
            'note': 'посмотри картинку: если иконка мутная (меньше 64 px) или это не логотип — обойдись без неё'}


NOT_FOR_VIEWERS = re.compile(r'донор|donor', re.I)  # pilot 10.10: «Manus / по донору», «Оговорка донора» in an insert


BADGE_OK = re.compile(r'^(★|☆|\$|€|₽|\d|бесплатн|free).{0,17}$', re.I)  # the window's plate: stars, a price, «Бесплатно»


def fragment_errors(job, n):
    """What a viewer must never read in a slide's insert or crab: the donor (we never name it)."""
    out = []
    for f in (job / 'inserts' / f's{n:02d}.html', job / 'inserts' / f's{n:02d}-crab.html'):
        if f.is_file():
            text = re.sub(r'/\*.*?\*/|<!--.*?-->|(?<!:)//[^\n]*', ' ', f.read_text(encoding='utf-8'), flags=re.S)
            if NOT_FOR_VIEWERS.search(text):
                out.append(f'слайд {n}: во вставке слово «донор» — зрителю донора не называем, замени подпись по смыслу')
                break
            if re.search(r'["\'>][^"\'<>]*\bREADME\b', text):  # a visible label (10.10 «README: планы» in a window)
                out.append(f'слайд {n}: во вставке «README» — подписчику это непонятно, подпиши по-человечески')
                break
            # owner 10.10 (OpenCut «gh repo clone»): «вставка к чему вообще, как её должен понять обыкновенный зритель»
            if re.search(r'command\s*:\s*[\'"]\s*(?:git|gh|npm|npx|pip3?|brew|curl|cd|python3?|node|docker|yarn|pnpm|uv)\b', text):
                out.append(f'слайд {n}: во вставке команда разработчика — обычный зритель её не поймёт; покажи настоящий '
                           'экран продукта или другое окно')
                break
    ins = job / 'inserts' / f's{n:02d}.html'
    m = ins.is_file() and re.search(r'\bfocus\s*:\s*\[([^\]]*)\]', ins.read_text(encoding='utf-8'))
    if m:  # owner 27.10: buttons / an input / a slider without the product's name — «вообще не понятные вставки»
        try:
            fx, fy, fw, fh = (float(v) for v in m.group(1).split(','))
        except ValueError:
            fx, fy, fw, fh = 0, 1, 0, 0
        if fy > .15 or fw < .5:
            out.append(f'слайд {n}: окно сайта приближает кусок без названия (focus y={fy:g}, w={fw:g}) — покажи верх '
                       'первого экрана с логотипом/названием и заголовком: y ≤ 0.15, w ≥ 0.5, или focus: null')
        elif fx < -.005 or fy < -.005 or fx + fw > 1.005 or fy + fh > 1.005:  # 27.10 rinna: [-0.18, 0, 1.36, 1]
            out.append(f'слайд {n}: focus выходит за снимок ([{fx:g}, {fy:g}, {fw:g}, {fh:g}]) — x, y ≥ 0, x + w ≤ 1, '
                       'y + h ≤ 1, или focus: null')
    b_ = ins.is_file() and re.search(r"\bbadge\s*:\s*'([^']*)'", ins.read_text(encoding='utf-8'))
    if b_ and b_.group(1).strip() and not BADGE_OK.match(b_.group(1).strip()):  # 27.10 «CLOVA Note β закрыт 31.07.2025»
        out.append(f'слайд {n}: на плашке «{b_.group(1).strip()}» — плашка только для звёзд («★ 55 тыс.»), цены или '
                   '«Бесплатно»; подписи и пояснения на окно не ставим — badge: \'\'')
    out += window_errors(job, n, ins.read_text(encoding='utf-8') if ins.is_file() else '')
    crab = job / 'inserts' / f's{n:02d}-crab.html'
    if crab.is_file() and re.search(r'<img|assets/media/|assets/lib/', crab.read_text(encoding='utf-8')):
        # pilot 10.10: a builder hung two logos by the body text from the crab's file — clutter the owner rejected
        out.append(f'слайд {n}: в файле краба только краб (без картинок и логотипов) — убери лишнее из s{n:02d}-crab.html')
    return out


def window_errors(job, n, html):
    """Owner 28.10: «так сильно промт не стоит сокращать — лучше уменьшить шрифт, но не терять основу»; «вставки должны
    быть понятными, а не просто строка не пойми чего» — a shortened prompt, repositories' names in tiles, a planned clip
    left out of the window."""
    out = []
    if not html:
        return out
    try:
        slide = json.loads((job / 'slides.json').read_text(encoding='utf-8'))['slides'][n - 1]
    except (OSError, ValueError, KeyError, IndexError):
        slide = {}
    content = str(slide.get('content') or '')
    asked = re.search(r'Запрос:\s*«(.+?)»', content, re.S)  # «запрос → ответ»: the request is the prompt
    prompt = asked.group(1) if asked else content if 'wp-in' in html else ''
    block = re.search(r'const P = \{.*?\n\s*\};', html, re.S)
    if prompt and block and re.search(r'wp-in|wc-ask|wl-', html):  # the prompt, chat and list windows
        shown = ' '.join(x for x in re.findall(r""""((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'""", block.group())
                         for x in x if not re.match(r'(assets/|https?:|#)', x))
        size = lambda t: len(re.sub(r'[^a-zа-яё0-9]+', '', str(t).lower()))
        a, b = size(shown), size(prompt)
        if a < .85 * b:
            out.append(f'слайд {n}: промпт в окне сокращён ({a} из {b} знаков content) — text = content слайда дословно и '
                       'целиком; шрифт окна сам уменьшится (владелец 28.10: «так сильно промт не стоит сокращать»)')
    if 'wt2-grid' in html and re.search(r"""\bt"?\s*:\s*["'][^"']*?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+""", html):
        out.append(f'слайд {n}: в плитках окна названия репозиториев — «строка не пойми чего» (владелец 28.10); покажи '
                   'проект: карточка w-github с его отрезком (clip), два проекта — w-pair')
    try:
        row = next(r for r in json.loads((job / 'review' / 'lite-plan.json').read_text(encoding='utf-8'))['slides']
                   if r.get('n') == n)
    except (OSError, ValueError, KeyError, StopIteration):
        row = {}
    clips = [k for k in row.get('media') or [] if (job / 'media' / f'{k}-clip.jpg').is_file()]
    if clips and ('wg-name' in html or 'wt2-grid' in html) and not re.search(r'-(?:clip|live)\.jpg', html):
        out.append(f'слайд {n}: в плане у окна отрезок {", ".join(clips)}, а в окне его нет — поставь clip (JSON из '
                   'materials/assets.md): окно с одними названиями непонятно (владелец 28.10)')
    return out


def heroine_box(photo):
    """Rough box of the heroine (head and body) on a photo, for the builders' crab and insert plans."""
    cell, masks, _ = keepout()
    core, legs = masks.get(photo, (set(), set()))
    whole = core | legs  # all of her: the crab never stands on her (owner 10.10)
    if not whole:
        return None
    ys, xs = [y for y, _ in whole], [x for _, x in whole]
    return [min(xs), min(ys), max(xs) + cell, max(ys) + cell]


INS_JS = '''() => {
  const i = document.querySelector('#ins') || document.querySelector('.c-slot');
  if (!i) return null;
  const r = i.getBoundingClientRect();
  return {box: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
          design: [Math.round(i.clientWidth), Math.round(i.clientHeight)]};
}'''


def regions_cards(job):
    """Cards: no photo to choose for a card; its window takes what the text leaves under it — the slides are built and
    measured in the browser after the page's own fitting -> slides.json (card.box on the slide, card.design — the place
    the window's code lays out in) and review/regions.json for the builders (the crab's place in the footer too)."""
    spec = json.loads((job / 'slides.json').read_text(encoding='utf-8'))
    slides = validate(spec)
    for s in slides:
        if (s.get('card') or {}).get('kind') == 'lib':
            s['card'].pop('box', None)
            s['card'].pop('design', None)
    root = job / 'lab' / 'regions'
    if root.exists():
        shutil.rmtree(root)
    for n in range(1, len(slides) + 1):
        build_slide(job, slides, n, root / f's{n:02d}')
    still = Stills(job, '.regions')
    got = {}
    try:
        for n in range(1, len(slides) + 1):
            page = still.open(root / f's{n:02d}')
            page.evaluate(f'() => {{ window.__timelines.main.seek({STILL_AT}, false); return true; }}')
            got[n] = (page.evaluate(RECTS_JS), page.evaluate(INS_JS))
    finally:
        still.close(keep=False)
    rows, dropped = [], []
    for n, s in enumerate(slides, 1):
        rects, ins = got[n]
        card = s.get('card') or {}
        lib = card.get('kind') == 'lib'
        if lib and not (ins and ins['box'][3] >= 300):
            dropped.append(f'слайд {n}: окну нет места под текстом — слайд без него')
            s.pop('card')
            lib = False
        elif lib:
            card['box'], card['design'] = ins['box'], ins['design']
        body = s['type'] in BODY_TYPES
        # the cover's photo is drawn higher, a pool ending's lower
        up = (cover_card_place(s, s['photo'])[2] if s['type'] == 'cover' else
              -(CTA.get('shift') or 0) if s['type'] == 'cta' else 0)
        her = None if body else heroine_box(s['photo'])
        cat = None if body else keepout()[2].get(s['photo'])
        her, cat = ([v[0], v[1] - up, v[2], v[3] - up] if v and up else v for v in (her, cat))
        rows.append({'n': n, 'type': s['type'], 'photo': None if body else s['photo'],
                     'insert': card['box'] if lib else None, 'design': card['design'] if lib else None,
                     'sample': card.get('sample') if lib else None,
                     'heroine': her, 'cat': cat,
                     'text': [[round(v) for v in r['box']] for r in rects if r['kind'] == 'text'],
                     'crab': dict(zip(('x', 'y', 'px'), CARD_CRAB)) if body else None})
    for s in slides:  # the cover's and the ending's photos are the layout's own; a card has none
        s.pop('photo', None)
    tmp = job / '.slides.json.partial'
    tmp.write_text(json.dumps({**spec, 'slides': slides}, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(job / 'slides.json')
    (job / 'review').mkdir(exist_ok=True)
    (job / 'review' / 'regions.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    log(job, 'regions', slides=len(slides), cards=True, dropped=len(dropped))
    return {'ok': True, 'regions': rows, 'smaller': [], 'changed': [], 'dropped': dropped}


def cmd_regions(slug):
    """Light mode, after the director's plan: every slide's photo and the place of its library insert are fixed in
    slides.json (the photos the scriptwriter's clean preview used stay where the insert fits; a smaller insert first,
    another photo only when none fits), review/regions.json lists them for the builders."""
    job, data = load_job(slug)
    if CARDS:
        return regions_cards(job)
    spec = json.loads((job / 'slides.json').read_text(encoding='utf-8'))
    slides = spec.get('slides') or []
    old = (json.loads((job / 'review' / 'checks.json').read_text(encoding='utf-8')).get('photos') or []
           if (job / 'review' / 'checks.json').is_file() else [])
    changed, smaller = [], []
    for i, s in enumerate(slides):
        if s.get('type') in BODY_TYPES and s.get('photo') not in ITEM and i < len(old) and old[i] in ITEM:
            s['photo'] = old[i]
        card = s.get('card') or {}
        if card.get('kind') != 'lib':
            continue
        card.pop('box', None)
        if s.get('type') not in BODY_TYPES or s.get('photo') not in ITEM or ins_place(s, s['photo']):
            continue
        for size in ('M', 'S'):
            if 'SML'.index(size) < 'SML'.index(card.get('size', 'M')) and ins_place({**s, 'card': {**card, 'size': size}}, s['photo']):
                smaller.append(f'слайд {i + 1}: {card.get("size")} → {size}')
                card['size'] = size
                break
        else:
            changed.append(f'слайд {i + 1}: на фото {s["photo"]} нет места под вставку — фото сменится')
            s.pop('photo')
    slides = validate(spec)
    rows, dropped = [], []
    for n, s in enumerate(slides, 1):
        card = s.get('card') or {}
        if card.get('kind') == 'lib':
            r = ins_place(s, s['photo']) or ins_place({**s, 'card': {**card, 'size': 'S'}}, s['photo'])
            if r:
                card['box'] = list(r)
            else:
                dropped.append(f'слайд {n}: вставке нигде нет места — слайд без неё')
                s.pop('card')
        rows.append({'n': n, 'type': s['type'], 'photo': s['photo'], 'insert': s.get('card', {}).get('box') if
                     (s.get('card') or {}).get('kind') == 'lib' else None, 'sample': (s.get('card') or {}).get('sample'),
                     'heroine': heroine_box(s['photo']), 'cat': keepout()[2].get(s['photo']),
                     'text': [list(b) for b in (cover_busy(s)[:-1] if s['type'] == 'cover' else
                                                item_blocks({**s, 'card': None}, ITEM[s['photo']])
                                                if s['type'] in BODY_TYPES else ())]})
    for s in slides:  # cover and ending photos are the layout's own
        if s['type'] not in BODY_TYPES:
            s.pop('photo', None)
    tmp = job / '.slides.json.partial'
    tmp.write_text(json.dumps({**spec, 'slides': slides}, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(job / 'slides.json')
    (job / 'review').mkdir(exist_ok=True)
    (job / 'review' / 'regions.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    log(job, 'regions', slides=len(slides), changed=len(changed), smaller=len(smaller), dropped=len(dropped))
    return {'ok': True, 'regions': rows, 'smaller': smaller, 'changed': changed, 'dropped': dropped}


def strip(files, target, width=360):
    """The stills of one slide side by side (what a builder looks at in one picture)."""
    args = []
    for f in files:
        args += ['-i', str(f)]
    ffmpeg(*args, '-filter_complex', ''.join(f'[{i}]scale={width}:-2[v{i}];' for i in range(len(files)))
           + ''.join(f'[v{i}]' for i in range(len(files))) + f'hstack=inputs={len(files)}', '-q:v', '3', str(target))


def cmd_slide(slug, n):
    """One slide as it will be published, for its builder: built in lab/, fitted, shot at SLIDE_TIMES
    (review/slide-NN/tN.N.png and strip.jpg) and checked (the heroine, the text, the crab, script errors)."""
    job, data = load_job(slug)
    slides = validate(json.loads((job / 'slides.json').read_text(encoding='utf-8')))
    try:
        n = int(n)
    except ValueError:
        raise Fail('номер слайда числом')
    if not 1 <= n <= len(slides):
        raise Fail(f'слайдов {len(slides)}')
    d = job / 'lab' / f's{n:02d}'
    folder = job / 'review' / f'slide-{n:02d}'
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    still = Stills(job, f'.stills-s{n:02d}')
    try:
        build_slide(job, slides, n, d)
        got = still.open(d).evaluate(FIT_JS)
        sizes = {str(n): got}
        if 'текст' in got and 'абзац 2' in got:
            got['текст'][1] = got['абзац 2'][1] = min(got['текст'][1], got['абзац 2'][1])
        build_slide(job, slides, n, d, sizes)
        files, rects, js = still.times(d, folder, SLIDE_TIMES)
    finally:
        still.close(keep=False)
    errors, warnings = check([slides[n - 1]], [rects], {str(n): got}, first=n)
    errors = [f'слайд {n}: ошибка скрипта — {e}' for e in js] + fragment_errors(job, n) + errors
    strip(files, folder / 'strip.jpg')
    log(job, 'slide', n=n, ok=not errors, errors=len(errors))
    return {'ok': not errors, 'slide': n, 'errors': errors, 'warnings': warnings,
            'stills': [f.relative_to(job).as_posix() for f in files], 'strip': (folder / 'strip.jpg').relative_to(job).as_posix(),
            'look': f'review/slide-{n:02d}/strip.jpg — моменты {", ".join(f"{t:g} с" for t in SLIDE_TIMES)} '
                    f'(5 с — опубликованная картинка); крупно — tN.N.png'}


def fetch_video(url, target):
    """A public video or gif file (≤ 80 MB) for a clip: the product's own demo from its site or README."""
    import ipaddress
    import socket
    import urllib.request
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise Fail('нужна http(s)-ссылка на видео или gif')
    for info in socket.getaddrinfo(parts.hostname, None):
        if not ipaddress.ip_address(info[4][0].split('%')[0]).is_global:
            raise Fail('локальные адреса недоступны')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (carousel clip)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        kind = r.headers.get('Content-Type', '')
        if not (kind.startswith(('video/', 'image/gif')) or re.search(r'\.(mp4|webm|mov|gif)(\?|$)', url, re.I)):
            raise Fail(f'по ссылке не видео ({kind or "?"}) — нужна прямая ссылка на .mp4/.webm/.gif')
        data = r.read(80 * 1024 ** 2 + 1)
    if len(data) > 80 * 1024 ** 2:
        raise Fail('видео больше 80 МБ')
    target.write_bytes(data)
    return target


def sprite_meta(path, key, kind):
    return {'src': f'assets/media/{path.name}', **json.loads(path.with_suffix('.json').read_text(encoding='utf-8')),
            'key': key, 'kind': kind}


def cmd_clip(slug, key, start, end, *rest):
    """A few seconds of the donor video (or of a public video file) as a sprite the insert plays (owner 10.10: «показана
    работа процесса или фрагмент реальной вставки — в карусели в виде окон»): media/<key>-clip.jpg (+ .json, first
    frame -first.jpg, six frames -strip.jpg to look at)."""
    job, data = load_job(slug)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,40}', key):
        raise Fail('key — латиница/цифры/дефис')
    try:
        t0, t1 = float(start), float(end)
    except ValueError:
        raise Fail('начало и конец — секунды числом')
    dur = t1 - t0
    if not CLIP_MIN_S <= dur <= CLIP_MAX_S:
        raise Fail(f'отрезок {CLIP_MIN_S:g}–{CLIP_MAX_S:g} с; если в ролике есть — бери 3–4 с')
    crop, url = None, None
    for a in rest:
        if a.startswith(('http://', 'https://')):
            url = a
        else:
            crop = a
    media = job / 'media'
    media.mkdir(exist_ok=True)
    if url:
        src = fetch_video(url, media / f'.src-{key}')
        origin = url
    else:
        meta = json.loads((job / 'donor' / 'meta.json').read_text(encoding='utf-8')) if (job / 'donor' / 'meta.json').is_file() else {}
        if not meta.get('video') or not Path(meta['video']).is_file():
            raise Fail('у заказа нет ролика-донора: дай ссылку на видео продукта (последним аргументом)')
        if t1 > meta['duration'] + .1:
            raise Fail(f'ролик {meta["duration"]:.1f} с')
        src = Path(meta['video'])
        origin = f'донор {t0:g}–{t1:g} с'
    vf = []
    if crop:
        try:
            x, y, w, h_ = (float(v) for v in crop.split(','))
        except ValueError:
            raise Fail('crop — "x,y,w,h" доли кадра 0..1')
        if not (0 <= x < 1 and 0 <= y < 1 and .1 <= w <= 1 and .1 <= h_ <= 1 and x + w <= 1.001 and y + h_ <= 1.001):
            raise Fail('crop вне кадра или меньше 0.1')
        vf.append(f'crop=iw*{w}:ih*{h_}:iw*{x}:ih*{y}')
    fps = min(15.0, CLIP_FRAMES / dur)
    vf += [f'fps={fps:.3f}', f"scale='if(gt(iw,ih),{CLIP_FRAME},-2)':'if(gt(iw,ih),-2,{CLIP_FRAME})'"]
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        ffmpeg('-ss', f'{t0:.3f}', '-t', f'{dur:.3f}', '-i', str(src), '-vf', ','.join(vf), '-q:v', '3', str(tmp / 'f%03d.jpg'))
        frames = sorted(tmp.glob('f*.jpg'))[:CLIP_FRAMES]
        if len(frames) < 4:
            raise Fail('из отрезка не вышло кадров')
        n = len(frames)
        rows = -(-n // CLIP_COLS)
        ffmpeg('-framerate', '1', '-i', str(tmp / 'f%03d.jpg'), '-frames:v', '1', '-vf',
               f'tile={CLIP_COLS}x{rows}', '-q:v', '3', str(media / f'{key}-clip.jpg'))
        shutil.copy(frames[0], media / f'{key}-clip-first.jpg')
        pick = [frames[round(i * (n - 1) / 5)] for i in range(6)]
        strip(pick, media / f'{key}-clip-strip.jpg', 240)
        w, h_ = image_size(frames[0])
    (media / f'{key}-clip.json').write_text(json.dumps(
        {'frames': n, 'cols': CLIP_COLS, 'rows': rows, 'fps': round(n / dur, 3), 'seconds': round(dur, 2), 'w': w, 'h': h_,
         'from': origin, 'crop': crop}), encoding='utf-8')
    if url:
        (media / f'.src-{key}').unlink(missing_ok=True)
    log(job, 'clip', key=key, frames=n, origin=origin)
    return {'ok': True, **sprite_meta(media / f'{key}-clip.jpg', key, 'clip'),
            'look': f'media/{key}-clip-strip.jpg — шесть кадров отрезка; первый кадр — media/{key}-clip-first.jpg',
            'use': f'InsKit.sprite(tl, "<селектор>", <этот JSON>, <секунда старта>) — окно проигрывает отрезок по кругу'}


def cmd_live(slug, key, url, crop=None):
    """A few seconds of a live public page as a sprite (tools/page_live.py, 8.10 stand): media/<key>-live.jpg/.json."""
    job, data = load_job(slug)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,40}', key):
        raise Fail('key — латиница/цифры/дефис')
    box = None
    if crop:
        try:
            box = [float(v) for v in crop.split(',')]
        except ValueError:
            raise Fail('crop — "x,y,w,h" доли первого экрана')
    media = job / 'media'
    media.mkdir(exist_ok=True)
    p = run([FACTORY_PY, str(CODE / 'tools' / 'page_live.py'), json.dumps(
        {'url': url, 'out': str(media), 'name': key, 'crop': box, 'seconds': 4, 'fps': 12})], timeout=150)
    try:
        res = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise Fail('страница не записалась: ' + (p.stdout + p.stderr).strip()[-400:])
    if not res.get('ok'):
        return {'ok': False, **res, 'note': 'страница не движется или закрыта — возьми crs shot (картинка) или clip'}
    meta = json.loads((media / f'{key}-live.json').read_text(encoding='utf-8'))
    w, h_ = image_size(media / f'{key}-card.jpg')
    meta.update(w=760, h=round(760 * h_ / w))
    (media / f'{key}-live.json').write_text(json.dumps(meta), encoding='utf-8')
    log(job, 'live', key=key, url=url)
    return {'ok': True, **sprite_meta(media / f'{key}-live.jpg', key, 'live'),
            'look': f'media/{key}-card.jpg — первый кадр', 'use': 'InsKit.sprite(tl, "<селектор>", <этот JSON>, <секунда>)'}


def cmd_preview(slug):
    job, data = load_job(slug)
    spec_file = job / 'slides.json'
    if not spec_file.is_file():
        raise Fail('нет slides.json')
    try:
        spec = json.loads(spec_file.read_text(encoding='utf-8'))
    except ValueError as e:
        raise Fail(f'slides.json не читается как JSON: {e}')
    slides = validate(spec)
    prev = job / 'review' / 'preview'
    if prev.exists():
        shutil.rmtree(prev)
    prev.mkdir(parents=True)
    root = build(job, slides)
    still = Stills(job)
    ok = False
    try:
        sizes = still.fit(root, len(slides))
        for v in sizes.values():  # both paragraphs of a slide in one size
            if 'текст' in v and 'абзац 2' in v:
                v['текст'][1] = v['абзац 2'][1] = min(v['текст'][1], v['абзац 2'][1])
        root = build(job, slides, sizes)
        measured = still.shoot(root, len(slides), prev)
        ok = True
    finally:
        still.close(keep=ok)
    errors, warnings = check(slides, measured, sizes)
    warnings = cover_warnings(slides) + insert_warnings(slides) + text_warnings(slides) + warnings
    errors = verbatim_errors(job, slides) + errors
    for n, errs in sorted(getattr(still, 'js_errors', {}).items()):  # a builder's fragment broke the slide's script
        errors.append(f'слайд {n}: ошибка скрипта вставки или краба — ' + ' | '.join(errs[:3]))
    light = lite(job)
    if light:
        rep_e, rep_w = repeat_errors(slides)
        errors = (size_errors(slides, data.get('donor_kind') == 'video') + prose_errors(slides) + cta_errors(slides)
                  + (card_text_errors(slides) if CARDS else []) + rep_e + errors)
        warnings = rep_w + warnings
        for n in range(1, len(slides) + 1):
            errors += fragment_errors(job, n)
    if light:  # screens, logos and cards are the director's and builders' (the scriptwriter only says what to show)
        warnings = [w for w in warnings if '"shot"' not in w and 'настоящего логотипа нет' not in w
                    and not w.startswith('карточек note')]
    # files still to write: 8.10 the agent re-ran preview only to clear «нет notes/gift.md» — they are listed apart
    todo = []
    donor_n = data.get('donor_slides')
    if data.get('donor_kind') == 'video':
        # a video has no slides: one point of its substance = one slide, nothing stretched (owner 6.10: «зачем растягивать»)
        if len(slides) > VIDEO_MAX_SLIDES:
            errors.insert(0, f'слайдов {len(slides)}, для ролика — не больше {VIDEO_MAX_SLIDES}: одна мысль сути — один '
                             'слайд; лишнее сведи или оставь то, что обещает крючок ролика (AGENTS.md, «Донор — ролик»)')
        if (data.get('duration') or 0) > WATER_SECONDS and not (job / 'notes' / 'water.md').is_file():
            todo.append(f'ролик длиннее {WATER_SECONDS} с — нужен notes/water.md: суть и вода с отрезками времени '
                        '(AGENTS.md, «Донор — ролик»)')
    if donor_n and len(slides) > donor_n:  # owner 6.10: «у донора 5 слайдов, у нас 6 — зачем растягивать»
        errors.insert(0, f'слайдов {len(slides)}, у донора {donor_n}: слайд донора = наш слайд — сведи лишние, не растягивай')
    elif donor_n and len(slides) < donor_n - 1:
        warnings.insert(0, f'слайдов {len(slides)}, у донора {donor_n} — не потерян ли слайд донора?')
    for n, s in enumerate(slides, 1):
        if light:  # the light mode: the scriptwriter writes the text, the inserts come from the director and builders
            if (s.get('card') or {}).get('kind') == 'lib' and not (job / 'inserts' / f's{n:02d}.html').is_file():
                todo.append(f'слайд {n}: вставку ещё не собрали (inserts/s{n:02d}.html)')
            page_ = (root / f's{n:02d}' / 'index.html').read_text(encoding='utf-8')
            if s.get('logo') and 'data-name="логотип"' not in page_ and 'data-name="логотипы"' not in page_:
                warnings.append(f'слайд {n}: логотипу «{s["logo"]}» не нашлось свободного места')
        elif s.get('type') in BODY_TYPES and not s.get('card'):  # 6.10 the critic had the inserts of 3 slides removed
            warnings.append(f'слайд {n}: без вставки — поставь карточку по смыслу слайда донора')
    if not (job / 'notes' / 'donor-facts.md').is_file():
        todo.insert(0, 'нет notes/donor-facts.md — выпиши ключевые факты и советы донора и сверь, что все перенесены')
    if slides[0].get('shot') and 'data-name="снимок"' not in (root / 's01' / 'index.html').read_text(encoding='utf-8'):
        warnings.insert(0, f'обложка: экрану «{slides[0]["shot"]}» не нашлось свободного места у заголовка — crop ниже '
                           '(меньше h) или шире; пока на обложке логотип')
    author = str(data.get('author') or '').lower()
    if author and author in json.dumps(spec, ensure_ascii=False).lower():
        warnings.insert(0, f'в карусели упомянут донор «{author}» — карусель рассказывает героиня, донора не называем')
    if not (job / 'notes' / 'gift.md').is_file():
        todo.insert(0, 'нет notes/gift.md — то, что обещано в promise, готовым к отправке: ссылки (название, что это, '
                       'адрес) или промпты целиком (AGENTS.md, «Концовка»)' if light else
                       'нет notes/gift.md — напиши сам подарок целиком, готовым к отправке (AGENTS.md, «Подарок»)')
    if not (job / 'notes' / 'draft.md').is_file():
        todo.insert(0, 'нет notes/draft.md — сначала живой текст по фразе на слайд, потом раскладка (AGENTS.md, шаг 4)')
    sheet(prev, len(slides), 'all.jpg')
    result = {'ok': not errors, 'slides': len(slides), 'errors': errors, 'warnings': warnings,
              'photos': [s['photo'] for s in slides],
              'look': 'review/preview/all.jpg — все слайды; slide-NN.png — только если на all.jpg не разобрать'}
    if todo:
        result['todo'] = todo
        result['todo_note'] = 'todo — файлы, которые осталось написать; ради них preview не перезапускай'
    (job / 'review' / 'checks.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    data['state'] = 'preview-ok' if not errors else 'preview-errors'
    save_job(job, data)
    log(job, 'preview', ok=not errors, errors=len(errors), warnings=len(warnings), todo=len(todo),
        shot=still.shot, cached=len(slides) - still.shot)
    return result


PACKTEST = TPL / 'packtest.json'  # sample texts of the pack test: the lengths of an approved carousel (MiroFish 10/10)


def cmd_packtest(slug):
    """The pack agent's check (owner 12.10: «маски героини и раскладку текстов… 1 агент — 1 пак»): the order's working
    pack (job.json photo_pack "pack/") with sample texts — the cover, every item photo with two paragraphs and a middle
    insert and with one paragraph and a small one, the ending — built and checked as preview does; review/packtest/all.jpg
    and a map of every photo (her mask, objects, the layout's places, a 100 px grid) for the coordinates."""
    job, data = load_job(slug)
    if data.get('photo_pack') != 'pack/':
        raise Fail('packtest — для заказа с рабочей копией пака (job.json photo_pack = "pack/")')
    problems = []
    for p in dict.fromkeys([COVER.get('photo'), CTA.get('photo'), *ITEM_ORDER]):
        if not p or not (PHOTO_DIR / f'{p}.png').is_file():
            problems.append(f'нет фото pack/{p}.png')
    for p in ITEM_ORDER:
        for k in ('burns', 'text', 'body', 'card', 'cue'):
            if k not in (ITEM.get(p) or {}):
                problems.append(f'item.{p}: нет {k}')
    for k in ('photo', 'burns', 'slots', 'cue'):
        if k not in COVER:
            problems.append(f'cover: нет {k}')
    if len(COVER.get('slots') or []) < 4:
        problems.append('cover.slots — 4 места строк [left, top, size]')
    for k in ('photo', 'burns'):
        if k not in CTA:
            problems.append(f'cta: нет {k}')
    if not 1 <= len(ITEM_ORDER) <= 6:
        problems.append('item_order — от 1 до 6 фото')
    if problems:
        raise Fail('layout.json: ' + '; '.join(problems))
    sample = json.loads(PACKTEST.read_text(encoding='utf-8'))
    # every photo with two paragraphs first, then with one while the 12 slides allow; as in a carousel, no photo twice
    # in a row, the cover's and the ending's included (owner 12.10 «чтобы две фотки одинаковые подряд не шли»)
    seq = []
    for k in range(len(ITEM_ORDER)):
        order = ITEM_ORDER[k:] + ITEM_ORDER[:k]
        seq = [(kind, p) for kind in ('two', 'one') for p in order][:10]
        photos = [COVER['photo']] + [p for _, p in seq] + [CTA['photo']]
        if all(a != b for a, b in zip(photos, photos[1:])):
            break
    items = []
    for kind, p in seq:
        s = {**json.loads(json.dumps(sample[kind])), 'photo': p}
        if not ITEM[p].get('card'):  # a text-only photo ("card": null): no insert; two paragraphs where the second fits
            s.pop('card', None)
            busy = item_blocks(s, ITEM[p])
            if len(paras(s)) > 1 and spot(p, paras(s)[1], busy, busy[1]) is None:
                s = {**json.loads(json.dumps(sample['one'])), 'photo': p}
                s.pop('card', None)
        items.append(s)
    slides = [json.loads(json.dumps(sample['cover']))] + items + [json.loads(json.dumps(sample['cta']))]
    errors, warnings = [], []
    for n, s in enumerate(slides, 1):
        card = s.get('card') or {}
        if card.get('kind') == 'lib':
            r = ins_place(s, s['photo'])
            if not r and card['size'] != 'S':
                r = ins_place({**s, 'card': {**card, 'size': 'S'}}, s['photo'])
                if r:
                    warnings.append(f'слайд {n} ({s["photo"]}): окну {card["size"]} нет места, встало S')
                    card['size'] = 'S'
            if r:
                card['box'] = list(r)
            else:
                errors.append(f'слайд {n} ({s["photo"]}): окну вставки нет места даже размера S — освободи место '
                              '(текст выше или ниже, card — запасное место окна)')
                s.pop('card')
        ps = paras(s)
        if s.get('type') in BODY_TYPES and len(ps) > 1:
            busy = item_blocks(s, ITEM[s['photo']])
            if spot(s['photo'], ps[1], busy, busy[1]) is None:
                errors.append(f'слайд {n} ({s["photo"]}): второму абзацу нет свободного места на фото')
    slides = validate({'slides': slides})
    (job / 'inserts').mkdir(exist_ok=True)
    prev = job / 'review' / 'packtest'
    if prev.exists():
        shutil.rmtree(prev)
    prev.mkdir(parents=True)
    root = build(job, slides)
    still = Stills(job, '.packtest')
    ok = False
    try:
        sizes = still.fit(root, len(slides))
        for v in sizes.values():
            if 'текст' in v and 'абзац 2' in v:
                v['текст'][1] = v['абзац 2'][1] = min(v['текст'][1], v['абзац 2'][1])
        root = build(job, slides, sizes)
        measured = still.shoot(root, len(slides), prev)
        ok = True
    finally:
        still.close(keep=ok)
    e2, w2 = check(slides, measured, sizes)
    errors += e2
    warnings += w2
    # light text on a bright part of the photo as the slide shows it: the tone map (mask_photos) darkened by the photo's
    # filter (brightness .9) and the `burns` shades of the built slide (carousel.css: .62 in the middle, .36 at 52%, 0
    # at the edge) — the first agents saw these warnings stay on slides their shades had made readable
    for n, (s, items_) in enumerate(zip(slides, measured), 1):
        fm = free_map(s['photo'])
        page = (root / f's{n:02d}' / 'index.html').read_text(encoding='utf-8')
        shades = [tuple(int(v) for v in m) for m in
                  re.findall(r'class="burn" style="left:(-?\d+)px;top:(-?\d+)px;width:(\d+)px;height:(\d+)px"', page)]

        def seen(q):
            x, y = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
            lum = box_mean(fm['lum'], fm['tc'], q) * .9
            for l, t, w, h_ in shades:
                d = math.hypot((x - l - w / 2) / max(1, w / 2), (y - t - h_ / 2) / max(1, h_ / 2))
                a = (.62 - .26 * d / .52) if d <= .52 else (.36 * (1 - (d - .52) / .48)) if d < 1 else 0
                lum = lum * (1 - a) + 15 * a
            return lum
        for i in items_:
            if i['kind'] != 'text':
                continue
            lum = max((seen(q) for q in (i['lines'] or [i['box']])), default=0)
            if lum > 150:
                warnings.append(f'слайд {n} ({s["photo"]}): «{i["name"]}» на светлом месте (яркость под текстом с учётом '
                                f'теней {lum:.0f} из 255) — тень burns гуще или ближе к тексту, или другое место')
    sheet(prev, len(slides), 'all.jpg')
    p = run([STAGE5_PY, str(CODE / 'tools' / 'pack_map.py'), str(PHOTO_DIR), str(prev / 'maps')], timeout=300)
    if p.returncode:
        warnings.append('карты фото не нарисовались: ' + (p.stdout + p.stderr).strip()[-300:])
    errors, warnings = list(dict.fromkeys(errors)), list(dict.fromkeys(warnings))
    result = {'ok': not errors, 'slides': len(slides), 'errors': errors, 'warnings': warnings,
              'photos': [s['photo'] for s in slides],
              'look': 'review/packtest/all.jpg — все тестовые слайды; review/packtest/slide-NN.png — один крупно; '
                      'review/packtest/maps/<фото>-map.jpg — маска, объекты, места раскладки и сетка 100 px'}
    (prev / 'checks.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    log(job, 'packtest', ok=not errors, errors=len(errors), warnings=len(warnings))
    return result


def hold(path):
    """The slide's 12 s animation ×PACE, its last frame held up to SLIDE_S."""
    tmp = path.with_name('.hold-' + path.name)
    ffmpeg('-i', str(path), '-vf', f'setpts=PTS/{PACE},fps=30,tpad=stop_mode=clone:stop_duration={SLIDE_S}',
           '-t', str(SLIDE_S), '-c:v', 'libx264', '-crf', '18', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-an',
           '-movflags', '+faststart', str(tmp))
    os.replace(tmp, path)


def gift_source(job):
    """notes/gift.md — or the gift agent's checked gift/gift.md while its word and promise are the ending slide's (owner
    27.10: a rework ran the writer again and its own gift went to the bot instead of the agent's)."""
    notes, agent = job / 'notes' / 'gift.md', job / 'gift' / 'gift.md'
    try:
        done = json.loads((job / 'notes' / 'gift-check.json').read_text(encoding='utf-8'))
        plan = json.loads((job / 'gift' / 'plan.json').read_text(encoding='utf-8'))
        rows = json.loads((job / 'slides.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return notes
    rows = rows.get('slides', []) if isinstance(rows, dict) else rows
    row = next((r for r in reversed(rows or []) if isinstance(r, dict) and r.get('type') == 'cta'), {})
    if done.get('agent') == 'new' and agent.is_file() and row.get('word') and (
            plan.get('word'), plan.get('promise')) == (row.get('word'), row.get('promise')):
        return agent
    return notes


def cmd_render(slug):
    job, data = load_job(slug)
    checks = job / 'review' / 'checks.json'
    if not checks.is_file() or not json.loads(checks.read_text(encoding='utf-8')).get('ok'):
        raise Fail('сначала чистый crs preview')
    slides = validate(json.loads((job / 'slides.json').read_text(encoding='utf-8')))
    result = cmd_preview(slug)  # the same text as the checked stills, freshly built
    if not result['ok']:
        raise Fail('preview нашёл ошибки: ' + '; '.join(result['errors'][:5]))
    missing = [x for x in result.get('todo', []) if 'вставку ещё не собрали' in x]
    if missing:
        raise Fail('; '.join(missing))
    outd = job / 'out'
    if outd.exists():
        shutil.rmtree(outd)
    outd.mkdir()
    env = {'HOME': '/home/factory', 'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8'}

    def one(n):
        d = job / 'build' / f's{n:02d}'
        p = run(['npx', '--yes', HYPERFRAMES, 'render', '--output', str(outd / f'slide-{n:02d}.mp4'), '--fps', '30',
                 '--workers', RENDER_WORKERS, '--quality', 'delivery'], cwd=str(d), env=env, timeout=1800)
        (d / 'render.log').write_text(p.stdout + p.stderr, encoding='utf-8')
        if p.returncode or not (outd / f'slide-{n:02d}.mp4').is_file():
            return n
        hold(outd / f'slide-{n:02d}.mp4')
        ffmpeg('-ss', '5', '-i', str(outd / f'slide-{n:02d}.mp4'), '-frames:v', '1', str(outd / f'slide-{n:02d}.png'))
        if n == 1:  # the cover goes out as a picture (the network publishes slide-01.jpg instead of the video)
            ffmpeg('-i', str(outd / 'slide-01.png'), '-q:v', '2', str(outd / 'slide-01.jpg'))
        ffmpeg('-i', str(outd / f'slide-{n:02d}.mp4'), '-t', '4.5', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
               '-an', str(outd / f'.part-{n}.mp4'))  # its piece of preview-all.mp4
        return None

    with concurrent.futures.ThreadPoolExecutor(RENDER_SLIDES) as pool:
        failed = [n for n in pool.map(one, range(1, len(slides) + 1)) if n]
    if failed:
        raise Fail(f'не собрались слайды {failed}: см. build/sNN/render.log')
    sheet(outd, len(slides), 'all-slides.jpg')
    parts = [outd / f'.part-{n}.mp4' for n in range(1, len(slides) + 1)]
    (outd / '.parts.txt').write_text(''.join(f"file '{p.name}'\n" for p in parts), encoding='utf-8')
    ffmpeg('-f', 'concat', '-safe', '0', '-i', str(outd / '.parts.txt'), '-c', 'copy', str(outd / 'preview-all.mp4'))
    for p in parts + [outd / '.parts.txt']:
        p.unlink()
    if (job / 'caption.md').is_file():
        shutil.copy(job / 'caption.md', outd / 'caption.md')
    if gift_source(job).is_file():  # what the owner sends to those who wrote the word
        shutil.copy(gift_source(job), outd / 'gift.md')
    data['state'] = 'rendered'
    save_job(job, data)
    log(job, 'render', slides=len(slides))
    return {'ok': True, 'out': str(outd), 'slides': len(slides)}


def main():
    a = sys.argv[1:]
    try:
        if not a:
            raise Fail('команды: new, status, shot, logo, frame, preview, render, regions, slide, clip, live')
        if a[0] == 'new':
            out(cmd_new(**parse_new(a[1:])))
        if a[0] == 'fetch' and len(a) == 2:
            out(cmd_fetch(a[1]))
        if a[0] == 'frame' and len(a) == 3:
            out(cmd_frame(a[1], a[2]))
        if a[0] == 'status' and len(a) == 2:
            out(cmd_status(a[1]))
        if a[0] == 'shot' and len(a) in (4, 5):
            out(cmd_shot(*a[1:]))
        if a[0] == 'logo' and len(a) == 4:
            out(cmd_logo(a[1], a[2], a[3]))
        if a[0] == 'preview' and len(a) == 2:
            r = cmd_preview(a[1])
            out(r, 0 if r['ok'] else 3)
        if a[0] == 'render' and len(a) == 2:
            out(cmd_render(a[1]))
        if a[0] == 'regions' and len(a) == 2:
            out(cmd_regions(a[1]))
        if a[0] == 'slide' and len(a) == 3:
            r = cmd_slide(a[1], a[2])
            out(r, 0 if r['ok'] else 3)
        if a[0] == 'clip' and 5 <= len(a) <= 7:
            out(cmd_clip(*a[1:]))
        if a[0] == 'live' and len(a) in (4, 5):
            out(cmd_live(*a[1:]))
        if a[0] == 'packtest' and len(a) == 2:
            r = cmd_packtest(a[1])
            out(r, 0 if r['ok'] else 3)
        raise Fail('неизвестная команда или аргументы: ' + ' '.join(a))
    except Fail as e:
        out({'ok': False, 'error': str(e)}, 1)


if __name__ == '__main__':
    main()
