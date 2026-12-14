"""How much a frame holds within a zone of the 1080×1920 frame (pure Pillow: it runs in the Factory venv without numpy).
Owner 2026-10-20 («одна хорошая на пять плохих»): the scene against the library sample it was built from (scene_check.py).

fill   — share of 40 px cells with something drawn in them (colour off the backdrop or a contour), the crab pocket left out
main   — the largest connected group of filled cells (the main object), as a share of the zone
detail — share of contour pixels (how worked-out the drawing is: a flat card has few, a scene with objects many)
A light card on the beige backdrop reads lower than a dark one — the numbers only pick scenes worth a look by eye.
"""
from PIL import Image, ImageChops, ImageFilter

ZONES = {'V': (0, 0, 1080, 1380), 'S': (0, 60, 1080, 850)}
SCALE = 4            # analysed at a quarter size
CELL = 10            # cells of 10 px at a quarter size = 40 px of the frame
COLOR_DIFF = 34      # off the backdrop colour by more than this on some channel — drawn
EDGE = 18            # contour strength (FIND_EDGES on grey) — drawn
CELL_SHARE = 0.15    # a cell with this share of drawn pixels is filled


def measure(img, mode, pocket=None):
    x0, y0, x1, y1 = ZONES[mode]
    z = img.convert('RGB').crop((x0, y0, x1, y1))
    w, h = z.width // SCALE, z.height // SCALE
    small = z.resize((w, h), Image.BILINEAR)
    colours = small.point(lambda v: v // 16 * 16).getcolors(w * h) or []
    count, bg = max(colours) if colours else (0, (255, 255, 255))
    if count < 0.15 * w * h:   # no backdrop colour at all: the whole zone is drawn (a wall of tiles)
        drawn = Image.new('L', (w, h), 255)
    else:
        r, g, b = ImageChops.difference(small, Image.new('RGB', (w, h), bg)).split()
        drawn = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > COLOR_DIFF else 0)
    edges = small.convert('L').filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > EDGE else 0)
    mask = ImageChops.lighter(drawn, edges)
    gw, gh = max(1, w // CELL), max(1, h // CELL)
    data = list(mask.resize((gw, gh), Image.BOX).getdata())
    skip = set()
    if pocket and len(pocket) == 4 and pocket[2] > pocket[0]:
        px0, py0, px1, py1 = pocket
        skip = {(i, j) for j in range(gh) for i in range(gw)
                if px0 <= x0 + (i + .5) * CELL * SCALE <= px1 and py0 <= y0 + (j + .5) * CELL * SCALE <= py1}
    full = {(i, j) for j in range(gh) for i in range(gw) if (i, j) not in skip and data[j * gw + i] >= 255 * CELL_SHARE}
    total = gw * gh - len(skip) or 1
    main, seen = 0, set()
    for c in full:   # the largest 4-connected group of filled cells
        if c in seen:
            continue
        stack, n = [c], 0
        seen.add(c)
        while stack:
            i, j = stack.pop()
            n += 1
            for nb in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if nb in full and nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        main = max(main, n)
    e = list(edges.getdata())
    return {'fill': round(len(full) / total, 3), 'main': round(main / total, 3),
            'detail': round(sum(1 for v in e if v) / len(e), 4)}
