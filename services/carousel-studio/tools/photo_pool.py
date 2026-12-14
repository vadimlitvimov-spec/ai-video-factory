"""The pool of covers and endings of the heroine's photos (owner 2026-10-20: «все паки объединить в один и поочерёдно
будут идти обложка и концовка»; «да, делай общий пул: обложки и концовки по очереди, из разных мест, зима с зимой; перед
включением пришли лист всех обложек и концовок с текстом»).

    photo_pool.py build <out>   photo-packs/_pool: every pool photo as <pack>--<photo>.png (a link into its pack), the
                                packs' masks merged (keepout.json, objects.json) and pool.json — the covers and the
                                endings. An ending the owner approved in its pack keeps the pack's places; another photo
                                gets them here: the question, «Пиши «слово»» and «в комментариях» on the dark shade above
                                the heroine (the photo moves down when she stands too high), the promise in a dark calm
                                place off her. Every cover and ending is built with sample texts and checked as crs
                                preview does (order selftest-pool); one that fails stays out. <out> gets the stills,
                                report.json and the owner's sheets. pool.json keeps its ready flag (new: false)
    photo_pool.py ready         pool.json ready true: new orders take their cover and ending from the pool
    photo_pool.py off <role:photo>…   role cover|cta: that entry is no longer chosen (older orders still find it)
    --pool _pool-<name>         any command on a heroine's own pool (owner 26.10, four new heroines, 15 covers + 15
                                endings each): its photos come from one pack (HEROINES), cNN = covers, eNN = endings,
                                every photo its own place, the pack's face.png is the footer's round photo

Runs as factory with the Factory interpreter (crs: Playwright; PIL for the sheets).
"""
import json
import math
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crs  # noqa: E402

from PIL import Image, ImageDraw, ImageFont, ImageStat  # noqa: E402

W, H = crs.W, crs.H
POOL = crs.POOL
# the places: the packs after the owner's review 20.10 (18 «спа» and 13 «вечер дома» are out entirely)
PLACES = ('01-apartment', '02-evening-spb', '06-gulf', '07-moscow', '08-georgia', '09-sochi', '10-karelia', '11-dacha',
          '12-sport', '14-culture-spb', '15-shopping', '16-horse-club', '19-sheregesh')
NAMES = {'01-apartment': 'Квартира', '02-evening-spb': 'Вечерний Питер', '06-gulf': 'Залив', '07-moscow': 'Москва',
         '08-georgia': 'Грузия', '09-sochi': 'Сочи', '10-karelia': 'Карелия', '11-dacha': 'Дача', '12-sport': 'Спорт',
         '14-culture-spb': 'Питер, музеи', '15-shopping': 'Шопинг', '16-horse-club': 'Конный клуб',
         '19-sheregesh': 'Шерегеш, зима'}
WINTER = {'19-sheregesh'}
# a heroine's own pool → her pack (photos cNN/eNN made as covers/endings, labels.json the owner's scene names)
HEROINES = {'_pool-vera': ('21-vera', 'Вера (блондинка)'), '_pool-liza': ('22-liza', 'Лиза (рыжая)'),
            '_pool-nika': ('23-nika', 'Ника (платиновая)'), '_pool-dasha': ('24-dasha', 'Даша (шатенка)')}
# owner 20.10, the crosses on «что можно исключить»: the swimsuit, the gym, wine, the man at the table, helmet and wine
OUT = {'10-karelia/04-chan', '12-sport/02-treadmill', '12-sport/04-split', '08-georgia/04-vino', '14-culture-spb/05-uzhin',
       '11-dacha/05-shashlyki', '19-sheregesh/05-shlem-glintvein'}
# no heroine in the frame (a hand, a view, things): neither a cover nor an ending, but a pack's approved cover or ending
# keeps that role
NO_HER = {'02-evening-spb/03-glintvein', '07-moscow/02-okno', '11-dacha/03-grib', '11-dacha/04-veranda',
          '12-sport/05-bench', '12-sport/06-wheel', '14-culture-spb/02-okno-neva', '15-shopping/04-pokupki',
          '15-shopping/05-kot', '16-horse-club/02-vid-s-sedla', '19-sheregesh/03-vid-s-podyomnika'}
# the owner's approved texts (VoiceStudio 20.10, «тексты после правок нравятся»), the longest question and promise
SAMPLE_COVER = {'type': 'cover', 'lines': [{'t': 'Бесплатная замена'}, {'t': 'ElevenLabs: хватит'},
                                           {'t': '3 секунд твоего голоса', 'k': 'accent'}],
                'aside': 'А дальше — целая книга с твоим голосом. Как это работает?', 'logo': 'voicestudio'}
SAMPLE_CTA = {'type': 'cta', 'kicker': 'Хочешь услышать, как ИИ повторит твой голос?', 'word': 'голос',
              'promise': 'Пришлю ссылки на VoiceStudio и настройку Claude Code'}
LOGO_FROM = crs.JOBS / 'yt-XxTCAnRWYfE-20261020-0919' / 'shots' / 'voicestudio-logo.png'
MAX_SHIFT = 400  # px an ending's photo may move down (the cover moves up as much)
# the top block (question, «Пиши «слово»», «в комментариях»): (left, top, size) of the question, (left, size) of the
# word — the approved ending's places first, then smaller
TOPS = (((60, 60, 46), (54, 98)), ((54, 48, 42), (48, 88)), ((48, 40, 38), (42, 78)))
PROMISE_SIZES = ((52, 440), (48, 400), (48, 360), (44, 340), (44, 300), (40, 280))


def fail(msg):
    print(json.dumps({'ok': False, 'error': msg}, ensure_ascii=False))
    sys.exit(1)


def use_pool(name):
    """Point the module (and crs) at the pool `name`: the shared _pool or a heroine's own."""
    global POOL, PLACES, NAMES
    if name != '_pool' and name not in HEROINES:
        fail(f'нет пула {name}: _pool или {", ".join(HEROINES)}')
    POOL = crs.POOL = crs.PACKS / name
    if name in HEROINES:
        pack = HEROINES[name][0]
        labels = json.loads((crs.PACKS / pack / 'labels.json').read_text(encoding='utf-8'))
        photos = sorted(json.loads((crs.PACKS / pack / 'keepout.json').read_text(encoding='utf-8'))['photos'])
        PLACES = tuple(p for p in photos if p[:1] in 'ce' and p[1:].isdigit())
        NAMES = {p: labels.get(p, p) for p in PLACES}


def collect():
    """[(pack, photo, roles, approved)] of the pool: roles ⊂ {cover, cta}; approved = the role it had in its pack."""
    out = []
    if POOL.name in HEROINES:  # her own covers and endings, each photo a place of its own
        pack = HEROINES[POOL.name][0]
        for photo in PLACES:
            if (crs.PACKS / pack / f'{photo}.png').is_file():
                out.append((pack, photo, {'cover'} if photo[0] == 'c' else {'cta'}, None, None))
        return out
    for pack in PLACES:
        d = crs.PACKS / pack
        lay = json.loads((d / 'layout.json').read_text(encoding='utf-8'))
        photos = sorted(json.loads((d / 'keepout.json').read_text(encoding='utf-8'))['photos'])
        for photo in photos:
            key = f'{pack}/{photo}'
            if key in OUT or not (d / f'{photo}.png').is_file():
                continue
            was = 'cover' if lay['cover']['photo'] == photo else 'cta' if lay['cta']['photo'] == photo else None
            roles = {'cover', 'cta'} if key not in NO_HER else {was} if was else set()
            if roles:
                out.append((pack, photo, roles, was, lay['cta'].get('lite') if was == 'cta' else None))
    return out


def merge(members):
    """The pool's folder: links to the photos, the packs' keepout.json and objects.json under the pool's names."""
    POOL.mkdir(exist_ok=True)
    keep = {'cell': None, 'photos': {}, 'tone': {}, 'cats': {}}
    objs = {'clear': {}, 'extra': {}, 'cats': {}}
    cache = {}
    for pack, photo, *_ in members:
        if pack not in cache:
            d = crs.PACKS / pack
            k = json.loads((d / 'keepout.json').read_text(encoding='utf-8'))
            o = json.loads((d / 'objects.json').read_text(encoding='utf-8')) if (d / 'objects.json').is_file() else {}
            if keep['cell'] not in (None, k['cell']):
                fail(f'{pack}: клетка маски {k["cell"]}, у других {keep["cell"]}')
            keep['cell'] = k['cell']
            cache[pack] = (k, o)
        k, o = cache[pack]
        name = f'{pack}--{photo}'
        link = POOL / f'{name}.png'
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(Path('..') / pack / f'{photo}.png')
        keep['photos'][name] = k['photos'].get(photo) or []
        if photo in (k.get('tone') or {}):
            keep['tone'][name] = k['tone'][photo]
        if photo in (k.get('cats') or {}):
            keep['cats'][name] = k['cats'][photo]
        for field in objs:
            if photo in (o.get(field) or {}):
                objs[field][name] = o[field][photo]
    (POOL / 'keepout.json').write_text(json.dumps(keep, ensure_ascii=False), encoding='utf-8')
    (POOL / 'objects.json').write_text(json.dumps(objs, ensure_ascii=False, indent=1), encoding='utf-8')
    if POOL.name in HEROINES:  # the footer's round photo: her profile picture
        shutil.copy(crs.PACKS / HEROINES[POOL.name][0] / 'face.png', POOL / 'face.png')


def moved(cells, d):
    return {(y + d, x) for y, x in cells} if d else cells


def shade_alpha(y, solid):
    """How much the ending's top shade darkens the row y (cards.css .shade-t / .shade-t.solid, 660 px high; the
    gradient runs from its lower edge up)."""
    if y >= 660:
        return 0.0
    f = 1 - y / 660
    stops = ((0, 0), (.30, .55), (.55, .92), (.75, 1.0), (1, 1.0)) if solid else ((0, 0), (.42, .62), (1, .86))
    for (p0, a0), (p1, a1) in zip(stops, stops[1:]):
        if p0 <= f <= p1:
            return a0 + (a1 - a0) * (f - p0) / max(1e-6, p1 - p0)
    return 0.0


def visible(name, shift):
    """The ending's photo as the slide shows it, in grey: cover-fit, brightness .9, drawn shift px lower with its upper
    260 px fading into the dark page, under the top shade (solid when moved) — what the white promise stands on (the
    coarse tone map missed the white curtain of the fitting room and the snow by the selfie)."""
    im = Image.open(POOL / f'{name}.png').convert('RGB')
    k = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.BILINEAR)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H)).convert('L').point(lambda v: round(v * .9))
    page = Image.new('L', (W, H), 22)
    if shift:
        mask = Image.new('L', (W, H), 255)
        mask.paste(Image.linear_gradient('L').resize((W, 260)), (0, 0))
        page.paste(im, (0, shift), mask)
    else:
        page = im
    alpha = Image.new('L', (W, H), 0)
    for y in range(660):
        alpha.paste(round(255 * shade_alpha(y, bool(shift))), (0, y, W, y + 1))
    return Image.composite(Image.new('L', (W, H), 15), page, alpha)


def tone(img, box):
    """Mean brightness and its spread (busyness) under a box of the visible ending."""
    st = ImageStat.Stat(img.crop(tuple(round(v) for v in box)))
    return st.mean[0], st.stddev[0]


def top_boxes(kl, top, ks, wl, ws):
    """Rough boxes of the question, «Пиши «слово»» and «в комментариях» (cta_card_html) with the sample texts and some
    room for a longer word."""
    big = round(ws * 1.12)
    yw = top + round(ks * 1.16)
    ya = yw + round(big * 1.02)
    return [(kl, top, min(W - 40, kl + round(.5 * ks * len(SAMPLE_CTA['kicker']))), top + round(ks * 1.12)),
            (wl, yw, min(W - 40, wl + round(.56 * big * (len(SAMPLE_CTA['word']) + 7)) + 120), yw + big),
            (wl, ya, wl + round(.27 * ws * 15) + 30, ya + round(ws * .58))]


def ending_places(name):
    """[(lite, shift, burn)] for an ending on this photo, best first: the top block where she is not (the photo moved
    down by the least that clears her head and body), the promise off her head and body — her legs are fine, the
    approved endings stand it on dark trousers —, not on the cat: dark and calm first, low first, large first."""
    cell, masks, cats = crs.keepout()
    core, _ = masks.get(name, (set(), set()))
    cat = cats.get(name)
    out = []
    for (kl, top, ks), (wl, ws) in TOPS:
        boxes = top_boxes(kl, top, ks, wl, ws)
        shift = next((d for d in range(0, MAX_SHIFT + 1, cell)
                      if all(crs.on_mask(b, cell, moved(core, d)) == 0 for b in boxes)), None)
        if shift is None:
            continue
        her = moved(core, shift)
        pet = (cat[0], cat[1] + shift, cat[2], cat[3] + shift) if cat else None
        img = visible(name, shift)
        below = max(b[3] for b in boxes) + 40
        cands = []
        for size, width in PROMISE_SIZES:
            hh = math.ceil(len(SAMPLE_CTA['promise']) * .5 * size / width) * round(size * 1.08) + 10
            low = H - 120 - hh
            for x in (40, W - 40 - width):
                for y in range(below, low + 1, 10):
                    pad = (x - 20, y - 20, x + width + 20, y + hh + 20)
                    if crs.on_mask(pad, cell, her) > 0 or (pet and crs.meet(pad, pet) > 0):
                        continue
                    lum, busy = tone(img, (x, y, x + width, y + hh))
                    # white text reads on a dark calm place; right under the question or at the bottom, not afloat
                    score = (max(0, lum - 70) * 2 + busy * 1.6 + min(y - below, low - y) * .03 + (52 - size) * 3)
                    cands.append((score, size, width, x, y, hh, lum, busy))
        cands.sort()
        seen = set()
        for score, size, width, x, y, hh, lum, busy in cands:
            key = (size, x, y // 120)
            if key in seen:
                continue
            seen.add(key)
            side = {'left': x} if x == 40 else {'right': W - x - width}
            vert = {'bottom': H - y - hh} if y + hh > H * .6 else {'top': y}
            promise = {**side, **vert, 'width': width, 'size': size}
            # a light or busy place keeps a soft shade under the promise (carousel.css .burn)
            burn = [x - 80, y - 70, width + 160, hh + 140] if lum > 100 or busy > 48 else None
            out.append(({'kicker': [kl, top, ks], 'word': [wl, ws], 'promise': promise}, shift, burn))
            if len(seen) >= 4:
                break
    return out


class Bench:
    """One slide (the cover or the ending) with the sample texts, built in the test order, shot at 5 s and checked."""

    def __init__(self, job, out):
        self.job, self.out = job, out
        self.still = crs.Stills(job, '.pool')

    def shoot(self, s, tag):
        d = self.job / 'lab' / 'pool' / tag
        crs.build_slide(self.job, [s], 1, d)
        folder = self.job / 'review' / 'pool' / tag
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        files, rects, js = self.still.times(d, folder, (crs.STILL_AT,))
        errors, warnings = crs.check([s], [rects], None)
        errors = [f'скрипт: {e}' for e in js] + errors
        png = self.out / 'stills' / f'{tag}.png'
        shutil.copy(files[0], png)
        return errors, warnings, png


def pool_account():
    """The account whose card names this pool (a heroine's), else miss."""
    try:
        cards = json.loads((Path('/srv/video-factory/network') / 'accounts.json').read_text(encoding='utf-8'))['accounts']
    except (OSError, ValueError, KeyError):
        cards = []
    return next((c['id'] for c in cards if isinstance(c, dict) and c.get('photo_pool') == POOL.name), 'miss')


def test_job():
    job = crs.JOBS / ('selftest-pool' if POOL.name == '_pool' else 'selftest-' + POOL.name.lstrip('_'))
    (job / 'shots').mkdir(parents=True, exist_ok=True)
    card = crs.read_account(pool_account())
    (job / 'job.json').write_text(json.dumps({'mode': 'carousel-test', 'state': 'new', 'layout': 'cards',
                                              'photo_pack': POOL.name, 'brand': {'nick': card['nick'], 'bio': card['bio']}},
                                             ensure_ascii=False, indent=1), encoding='utf-8')
    shutil.copy(LOGO_FROM, job / 'shots' / 'voicestudio-logo.png')
    return job


def interleave(entries):
    """Round-robin by place: on a tie of use the next order takes another place."""
    by = {}
    for e in entries:
        by.setdefault(e['place'], []).append(e)
    out, k = [], 0
    while any(by.values()):
        for place in PLACES:
            if by.get(place):
                out.append(by[place].pop(0))
        k += 1
    return out


def font(size, bold=False):
    return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if bold else ''), size)


def sheet(rows, title, prefix, path):
    """The owner's sheet: every entry's still with its number, place and photo; a yellow frame — the role it had."""
    cols, tw, th, cap, pad = 8, 250, 312, 72, 12
    n = len(rows)
    lines = math.ceil(n / cols)
    img = Image.new('RGB', (pad + cols * (tw + pad), 96 + lines * (th + cap + pad) + pad), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((pad + 4, 22), title, font=font(34, True), fill=(250, 214, 140))
    f1, f2 = font(17, True), font(15)
    for i, r in enumerate(rows):
        x = pad + (i % cols) * (tw + pad)
        y = 96 + (i // cols) * (th + cap + pad)
        im = Image.open(r['png']).convert('RGB').resize((tw, th), Image.LANCZOS)
        img.paste(im, (x, y))
        if r['was']:
            dr.rectangle((x - 3, y - 3, x + tw + 2, y + th + 2), outline=(250, 214, 140), width=4)
        caption = f'{prefix}{i + 1}. {NAMES[r["place"]]}'
        while dr.textlength(caption, font=f1) > tw and len(caption) > 4:  # a long scene name stays in its column
            caption = caption[:-2].rstrip(' ,') + '…'
        dr.text((x, y + th + 6), caption, font=f1, fill=(240, 240, 240))
        dr.text((x, y + th + 28), r['photo'].split('--')[1], font=f2, fill=(170, 170, 170))
        if r['was']:
            dr.text((x, y + th + 48), 'сейчас ' + ('обложка' if r['was'] == 'cover' else 'концовка'), font=f2,
                    fill=(250, 214, 140))
    img.save(path, quality=88)


def cmd_build(out):
    out = Path(out)
    (out / 'stills').mkdir(parents=True, exist_ok=True)
    members = collect()
    merge(members)
    crs.CARDS = True
    crs.PHOTO_DIR, crs.KEEPOUT_FILE, crs.PACK = POOL, POOL / 'keepout.json', POOL.name
    crs.keepout.cache_clear()
    crs.free_map.cache_clear()
    crs.card_face.cache_clear()
    job = test_job()
    bench = Bench(job, out)
    covers, ctas, report = [], [], {'covers': [], 'ctas': []}
    try:
        for pack, photo, roles, was, lite in members:
            name = f'{pack}--{photo}'
            base = {'photo': name, 'place': photo if POOL.name in HEROINES else pack,
                    **({'winter': True} if pack in WINTER else {})}
            if 'cover' in roles:
                crs.COVER = {'photo': name, 'burns': [], 'slots': [], 'cue': crs.COVER_CUE}
                errors, warnings, png = bench.shoot({**SAMPLE_COVER, 'photo': name}, f'cover--{name}')
                report['covers'].append({'photo': name, 'errors': errors, 'warnings': warnings,
                                         'shift': crs.cover_card_place(SAMPLE_COVER, name)[2], 'was': was == 'cover'})
                if not errors:
                    covers.append({**base, '_png': png, '_was': was == 'cover'})
            if 'cta' in roles:
                # the pack's approved places first — kept when the longest texts fit there without a warning (09's
                # question lay on her, 16's shrank to 20 px), else the places found here
                tries = ([(lite, 0, None)] if was == 'cta' else []) + ending_places(name)
                got = None
                for k, (lt, shift, burn) in enumerate(tries):
                    crs.CTA = {'photo': name, 'burns': [], 'card': None, 'lite': lt,
                               **({'shift': shift} if shift else {}), **({'burn': burn} if burn else {})}
                    tag = f'cta--{name}--{k}'
                    errors, warnings, png = bench.shoot({**SAMPLE_CTA, 'photo': name}, tag)
                    report['ctas'].append({'photo': name, 'try': k, 'lite': lt, 'shift': shift, 'burn': burn,
                                           'errors': errors, 'warnings': warnings, 'was': was == 'cta' and k == 0})
                    if errors:
                        continue
                    entry = {**base, 'lite': lt, **({'shift': shift} if shift else {}), **({'burn': burn} if burn else {}),
                             '_png': png, '_was': was == 'cta' and k == 0}
                    got = got or entry
                    if not warnings:
                        got = entry
                        break
                if got:
                    ctas.append(got)
                elif not tries:
                    report['ctas'].append({'photo': name, 'try': None, 'errors': ['вопросу нет места над героиней'],
                                           'warnings': [], 'was': False})
    finally:
        bench.still.close(keep=False)
    try:
        old = json.loads((POOL / 'pool.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        old = {}
    clean = lambda e: {k: v for k, v in e.items() if not k.startswith('_')}
    pool = {'ready': bool(old.get('ready')), 'covers': [clean(e) for e in interleave(covers)],
            'ctas': [clean(e) for e in interleave(ctas)]}
    for role in ('covers', 'ctas'):  # an entry an older order may use stays, off
        names = {e['photo'] for e in pool[role]}
        pool[role] += [{**e, 'off': True} for e in old.get(role) or [] if e['photo'] not in names]
    (POOL / 'pool.json').write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    order = lambda e: (PLACES.index(e['place']), e['photo'])
    rows_c = [{'png': e['_png'], 'place': e['place'], 'photo': e['photo'], 'was': 'cover' if e['_was'] else None}
              for e in sorted(covers, key=order)]
    rows_e = [{'png': e['_png'], 'place': e['place'], 'photo': e['photo'], 'was': 'cta' if e['_was'] else None}
              for e in sorted(ctas, key=order)]
    whose = f'— {HEROINES[POOL.name][1]}' if POOL.name in HEROINES else 'общего пула'
    sheet(rows_c, f'Обложки {whose} — {len(rows_c)} (вычеркни, какие не брать)', 'О', out / 'covers.jpg')
    sheet(rows_e, f'Концовки {whose} — {len(rows_e)} (вычеркни, какие не брать)', 'К', out / 'endings.jpg')
    (out / 'numbers.json').write_text(json.dumps({'covers': [r['photo'] for r in rows_c], 'ctas': [r['photo'] for r in rows_e]},
                                                 ensure_ascii=False, indent=1), encoding='utf-8')
    failed_c = [r['photo'] for r in report['covers'] if r['errors']]
    names_e = {e['photo'] for e in ctas}
    failed_e = sorted({r['photo'] for r in report['ctas']} - names_e)
    return {'ok': True, 'covers': len(covers), 'ctas': len(ctas), 'covers_failed': failed_c, 'ctas_failed': failed_e,
            'sheets': [str(out / 'covers.jpg'), str(out / 'endings.jpg')]}


def cmd_ready():
    pool = json.loads((POOL / 'pool.json').read_text(encoding='utf-8'))
    pool['ready'] = True
    (POOL / 'pool.json').write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'covers': sum(not e.get('off') for e in pool['covers']),
            'ctas': sum(not e.get('off') for e in pool['ctas'])}


def cmd_off(items):
    pool = json.loads((POOL / 'pool.json').read_text(encoding='utf-8'))
    done = []
    for item in items:
        role, _, name = item.partition(':')
        group = pool.get({'cover': 'covers', 'cta': 'ctas'}.get(role, ''), [])
        hit = [e for e in group if e['photo'] == name]
        if not hit:
            fail(f'нет {item}')
        for e in hit:
            e['off'] = True
        done.append(item)
    (POOL / 'pool.json').write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'off': done}


def main():
    a = sys.argv[1:]
    if a[:1] == ['--pool'] and len(a) > 2:
        use_pool(a[1])
        a = a[2:]
    if a[:1] == ['build'] and len(a) == 2:
        result = cmd_build(a[1])
    elif a == ['ready']:
        result = cmd_ready()
    elif a[:1] == ['off'] and len(a) > 1:
        result = cmd_off(a[1:])
    else:
        fail('команды: [--pool _pool-<героиня>] build <папка> | ready | off <cover|cta:фото>…')
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
