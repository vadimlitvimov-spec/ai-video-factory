"""Heroine masks of the carousel photos (RobustVideoMatting, the Factory's matting model).

Run as factory with the stage5 interpreter (onnxruntime + PIL):
    /srv/video-factory/projects/stage5/venv/bin/python mask_photos.py <photos dir> <out dir>
    /srv/video-factory/projects/stage5/venv/bin/python mask_photos.py --tone <photos dir> <keepout.json>
For every <name>.png writes <out>/<name>-mask.png (slide coordinates 1080x1350, white = heroine) and
<out>/<name>-overlay.jpg for a look, and <out>/keepout.json: per photo the 10 px cells covered by the heroine
as row runs [y, x0, x1] (slide px, inclusive-exclusive), used by `crs preview` to refuse text and cards on her.
"""
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

MODEL = '/srv/video-factory/projects/stage5/split-rounded/rvm_mobilenetv3_fp32.onnx'
W, H, CELL, TONE_CELL = 1080, 1350, 10, 30


def cover(img):
    """The photo as the slide shows it: background-size cover, centered (no zoom)."""
    s = max(W / img.width, H / img.height)
    w, h = round(img.width * s), round(img.height * s)
    img = img.resize((w, h), Image.LANCZOS)
    x, y = (w - W) // 2, (h - H) // 2
    return img.crop((x, y, x + W, y + H))


def matte(sess, img):
    src = np.asarray(img.convert('RGB'), dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    rec = [np.zeros((1, 1, 1, 1), dtype=np.float32)] * 4
    ratio = np.array([0.4], dtype=np.float32)
    for _ in range(4):  # one still frame: let the recurrent state settle
        fgr, pha, *rec = sess.run(None, {'src': src, 'r1i': rec[0], 'r2i': rec[1], 'r3i': rec[2], 'r4i': rec[3],
                                         'downsample_ratio': ratio})
    return pha[0, 0]


def main():
    photos, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    sess = ort.InferenceSession(MODEL, providers=['CPUExecutionProvider'])
    keepout, tones = {}, {}
    for p in sorted(photos.glob('*.png')):
        img = cover(Image.open(p))
        alpha = matte(sess, img)
        mask = alpha > 0.5
        Image.fromarray((mask * 255).astype(np.uint8)).save(out / f'{p.stem}-mask.png')
        tint = np.asarray(img.convert('RGB'), dtype=np.float32)
        tint[mask] = tint[mask] * 0.45 + np.array([240, 60, 60]) * 0.55
        Image.fromarray(tint.astype(np.uint8)).resize((540, 675)).save(out / f'{p.stem}-overlay.jpg', quality=85)
        cells = mask.reshape(H // CELL, CELL, W // CELL, CELL).mean(axis=(1, 3)) > 0.15
        runs = []
        for r, row in enumerate(cells):
            c = 0
            while c < len(row):
                if row[c]:
                    start = c
                    while c < len(row) and row[c]:
                        c += 1
                    runs.append([r * CELL, start * CELL, c * CELL])
                else:
                    c += 1
        keepout[p.stem] = runs
        tones[p.stem] = tone(img)
        ys, xs = np.nonzero(mask)
        print(p.stem, 'heroine px:', int(mask.sum()), 'bbox:', [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None)
    # cats (boxes [x0, y0, x1, y1] per photo) are marked by hand: copy them over from the previous keepout.json
    (out / 'keepout.json').write_text(json.dumps({'cell': CELL, 'photos': keepout, 'tone': tones}), encoding='utf-8')


def tone(img):
    """Brightness and busyness of the background per TONE_CELL cell, row-major (45 rows x 36): `crs` looks for a calm,
    not too bright place for a paragraph on any photo (owner 6.10: «изображения будут разные, текст может гулять»)."""
    g = np.asarray(img.convert('L'), dtype=np.float32)
    busy = np.abs(np.diff(g, axis=0, prepend=g[:1])) + np.abs(np.diff(g, axis=1, prepend=g[:, :1]))
    cells = lambda a: a.reshape(H // TONE_CELL, TONE_CELL, W // TONE_CELL, TONE_CELL).mean(axis=(1, 3))
    return {'cell': TONE_CELL, 'lum': [int(v) for v in cells(g).ravel()], 'busy': [int(v) for v in cells(busy).ravel()]}


def add_tone(photos, keepout_file):
    """`--tone <photos dir> <keepout.json>`: add the tone maps to an existing keepout.json (masks and cats stay)."""
    data = json.loads(Path(keepout_file).read_text(encoding='utf-8'))
    data['tone'] = {p.stem: tone(cover(Image.open(p))) for p in sorted(Path(photos).glob('*.png')) if p.stem in data['photos']}
    Path(keepout_file).write_text(json.dumps(data), encoding='utf-8')
    print('tone:', ', '.join(data['tone']))


if __name__ == '__main__':
    if sys.argv[1] == '--tone':
        add_tone(sys.argv[2], sys.argv[3])
    else:
        main()
