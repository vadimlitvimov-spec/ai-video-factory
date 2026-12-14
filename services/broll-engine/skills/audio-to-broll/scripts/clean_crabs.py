"""Prepare user-made crab illustrations (AI-generated PNGs) for the video.

Drops stray pixel specks around the figure, trims the empty margin and
downscales to 640 px, so the picture can be used with <Sticker name=...>.

usage: python clean_crabs.py <out_dir> <png or folder> [<png or folder> ...]
       the output file name is the source name without a leading "NN-" index
needs: pip install pillow opencv-python-headless numpy
"""
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


def clean(src: Path, dst_dir: Path) -> None:
    im = np.array(Image.open(src).convert('RGBA'))
    mask = (im[:, :, 3] > 40).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    removed = 0
    if n > 1:
        areas = stats[1:, cv2.CC_STAT_AREA]
        keep = np.zeros(n, dtype=bool)
        keep[1:] = areas >= areas.max() * 0.004  # specks are tiny compared to body and props
        removed = int((~keep[1:]).sum())
        im[~keep[labels]] = 0
    im[im[:, :, 3] < 40] = 0  # faint haze around edges
    ys, xs = np.nonzero(im[:, :, 3])
    if len(ys) == 0:
        print(f'skip (empty): {src.name}')
        return
    pad = 8
    crop = im[max(0, ys.min() - pad):ys.max() + 1 + pad, max(0, xs.min() - pad):xs.max() + 1 + pad]
    img = Image.fromarray(crop)
    scale = 640 / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    name = re.sub(r'^\d+[-_]', '', src.stem)
    img.save(dst_dir / f'{name}.png', optimize=True)
    print(f'{name:14s} {img.width}x{img.height}  specks removed: {removed}')


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for arg in sys.argv[2:]:
        p = Path(arg)
        files = sorted(p.rglob('*.png')) if p.is_dir() else [p]
        for f in files:
            clean(f, out)


if __name__ == '__main__':
    main()
