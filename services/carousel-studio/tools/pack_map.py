"""Maps of a photo pack for the pack agent (crs packtest, owner 2026-10-12): every photo as a slide shows it (cover crop
to 1080x1350), her mask from keepout.json (red: head and body, orange: legs), objects.json (magenta: extra, cyan: clear,
yellow: the cat or another object), the places of layout.json (green: an item's headline, paragraph and the insert's
spare place; blue: the cover's lines; violet: the ending) and a 100 px grid with its coordinates.

Run with the stage5 interpreter (PIL): pack_map.py <pack dir> <out dir> -> <out>/<photo>-map.jpg
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FOOT = 1080, 1350, 1262
CTA_LITE = {'kicker': [60, 64, 46], 'word': [54, 100], 'promise': {'right': 44, 'bottom': 110, 'width': 440, 'size': 56}}


def cover(img):
    """The photo as the slide shows it: background-size cover, centered (as tools/mask_photos.py)."""
    s = max(W / img.width, H / img.height)
    w, h = round(img.width * s), round(img.height * s)
    img = img.resize((w, h), Image.LANCZOS)
    x, y = (w - W) // 2, (h - H) // 2
    return img.crop((x, y, x + W, y + H))


def font(size):
    for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def read(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def label(d, xy, text, color, f):
    x, y = xy
    box = d.textbbox((x, y), text, font=f)
    d.rectangle([box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2], fill=(0, 0, 0, 170))
    d.text((x, y), text, font=f, fill=color)


def main():
    pack, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    keep = read(pack / 'keepout.json', {'cell': 10, 'photos': {}})
    obj = read(pack / 'objects.json', {})
    lay = read(pack / 'layout.json', {})
    cell = keep.get('cell', 10)
    f, fb = font(20), font(24)
    green, blue, violet = (70, 230, 100, 255), (90, 170, 255, 255), (200, 120, 255, 255)
    for p in sorted(pack.glob('*.png')):
        stem = p.stem
        img = cover(Image.open(p).convert('RGB')).convert('RGBA')
        ov = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        runs = keep['photos'].get(stem) or []
        if runs:
            top, bottom = min(r[0] for r in runs), max(r[0] for r in runs) + cell
            split = top + (bottom - top) * 0.5
            for y, x0, x1 in runs:
                d.rectangle([x0, y, x1 - 1, y + cell - 1], fill=(235, 40, 40, 105) if y < split else (245, 150, 30, 85))
        for l, t, r, b in (obj.get('extra') or {}).get(stem) or []:
            d.rectangle([l, t, r, b], fill=(230, 40, 230, 70), outline=(255, 70, 255, 255), width=4)
            label(d, (l + 6, t + 6), 'extra', (255, 120, 255, 255), f)
        for l, t, r, b in (obj.get('clear') or {}).get(stem) or []:
            d.rectangle([l, t, r, b], outline=(60, 230, 255, 255), width=4)
            label(d, (l + 6, t + 6), 'clear', (120, 240, 255, 255), f)
        cat = {**(keep.get('cats') or {}), **(obj.get('cats') or {})}.get(stem)
        if cat:
            d.rectangle(cat, outline=(255, 225, 40, 255), width=4)
            label(d, (cat[0] + 6, cat[1] + 6), 'cats', (255, 230, 80, 255), f)
        it = (lay.get('item') or {}).get(stem)
        if it:
            try:
                for l, t, w, h in it.get('burns') or []:
                    d.ellipse([l, t, l + w, t + h], outline=(255, 255, 255, 150), width=2)
                left, top, size = it['text']
                d.rectangle([left, top, min(W - 36, left + 560), top + 50 + size + 10], outline=green, width=3)
                label(d, (left + 6, top + 4), f'заголовок (акцент {size})', green, f)
                at, bw, bh = it['body']
                bl, bt = at if at else (left + 4, top + 50 + size + 10)
                d.rectangle([bl, bt, bl + bw, bt + bh], outline=green, width=3)
                label(d, (bl + 6, bt + 4), 'абзац 1', green, f)
                if it['card']:  # null: a text-only photo, no insert
                    cl, ct, cw, ch = it['card']
                    d.rectangle([cl, ct, cl + cw, ct + ch], outline=(60, 200, 255, 255), width=3)
                    label(d, (cl + 6, ct + 4), 'окно: запасное место', (120, 220, 255, 255), f)
                else:
                    label(d, (40, H - 200), 'без окна-вставки (card: null)', (120, 220, 255, 255), f)
                label(d, (W - 330, H - 150), 'листай: ' + str(it.get('cue')), green, f)
            except (TypeError, ValueError, KeyError) as e:
                label(d, (40, 40), f'item {stem}: ошибка в layout.json ({e})', (255, 80, 80, 255), fb)
        cov = lay.get('cover') or {}
        if cov.get('photo') == stem:
            for i, slot in enumerate(cov.get('slots') or []):
                try:
                    l, t, s = slot
                except (TypeError, ValueError):
                    continue
                d.rectangle([l, t, min(W - 36, l + round(.56 * s * 18)), t + round(s * 1.1)], outline=blue, width=3)
                label(d, (l + 6, t + 2), f'обложка: строка {i + 1} ({s})', blue, f)
        cta = lay.get('cta') or {}
        if cta.get('photo') == stem:
            cl_ = {**CTA_LITE, **(cta.get('lite') or {})}
            try:
                (kl, kt, ks), (wl, ws) = cl_['kicker'], cl_['word']
                d.rectangle([kl, kt, min(W - 36, kl + round(.5 * ks * 30)), kt + ks], outline=violet, width=3)
                label(d, (kl + 6, kt + 2), 'концовка: вопрос', violet, f)
                wt = kt + round(ks * 1.13)
                d.rectangle([wl, wt, min(W - 36, wl + round(.5 * ws * 15)), wt + round(ws * .88) + ws], outline=violet, width=3)
                label(d, (wl + 6, wt + 2), 'пиши [слово] / в комментариях', violet, f)
                pr = cl_['promise']
                ph = round(pr['size'] * 1.06 * 4)
                pl = pr['left'] if 'left' in pr else W - pr.get('right', 44) - pr['width']
                pt = pr['top'] if 'top' in pr else H - pr.get('bottom', 110) - ph
                d.rectangle([pl, pt, pl + pr['width'], pt + ph], outline=violet, width=3)
                label(d, (pl + 6, pt + 4), 'обещание (≈4 строки)', violet, f)
            except (TypeError, ValueError, KeyError) as e:
                label(d, (40, 80), f'cta: ошибка в layout.json ({e})', (255, 80, 80, 255), fb)
        for x in range(0, W + 1, 100):
            d.line([x, 0, x, H], fill=(255, 255, 255, 60), width=1)
            if x < W:
                label(d, (x + 3, 3), str(x), (255, 255, 255, 230), f)
        for y in range(100, H, 100):
            d.line([0, y, W, y], fill=(255, 255, 255, 60), width=1)
            label(d, (3, y + 3), str(y), (255, 255, 255, 230), f)
        d.rectangle([0, FOOT, W, H], fill=(0, 0, 0, 110))
        label(d, (40, FOOT + 20), 'подпись блога — сюда ничего', (255, 255, 255, 230), fb)
        label(d, (W - 300, 40), stem, (255, 255, 255, 255), fb)
        Image.alpha_composite(img, ov).convert('RGB').save(out / f'{stem}-map.jpg', quality=82)


if __name__ == '__main__':
    main()
