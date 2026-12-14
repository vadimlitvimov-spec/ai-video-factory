"""Checks a B-roll render against the presenter's plan.

S: everything below y 960 shows around the presenter or hides behind her, so that band stays calm background.
The frames right at a mode change are skipped: the composition cuts there.
Frozen seconds are counted on V and S only, A and the factory's ending hold no graphics.

usage: python order_check.py <video.mp4> <segments.json> [--ffmpeg ffmpeg] [--json out.json]
segments.json: [{"mode": "S", "start": 0.0, "end": 3.9}, ...]
needs: numpy, opencv-python-headless
"""
import argparse
import json
import subprocess
import sys

import cv2
import numpy as np

W, H, FPS = 270, 480, 15
SEAM = H // 2  # y 960
TOLERATED = 0.004  # dust and the fading dot grid
GUARD = 0.12
FROZEN = 0.0025
KERN = np.ones((3, 3), np.uint8)


def frames(path, ffmpeg):
    p = subprocess.Popen([ffmpeg, '-hide_banner', '-loglevel', 'error', '-i', path, '-vf', f'fps={FPS},scale={W}:{H}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    n = W * H * 3
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    p.wait()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('segments')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--json')
    a = ap.parse_args()
    segs = json.load(open(a.segments, encoding='utf-8'))
    end = max(s['end'] for s in segs if not s.get('ending'))

    def seg_at(t):
        return next((s for s in segs if s['start'] <= t < s['end']), None)

    bad, still, blank = {}, {}, []
    prev = None
    for i, rgb in enumerate(frames(a.video, a.ffmpeg)):
        t = i / FPS
        s = seg_at(t)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        # the factory's pixel gate stops the order on a uniform frame after the long assembly
        if s and s['mode'] == 'V' and not s.get('ending') and gray.std() < 2.5:
            blank.append(round(t, 2))
        if s and s['mode'] == 'S' and s['start'] + GUARD <= t < s['end'] - GUARD:
            low = cv2.morphologyEx(((255 - rgb[SEAM:].min(axis=2)) > 22).astype(np.uint8), cv2.MORPH_OPEN, KERN)
            share = float(low.mean())
            if share > TOLERATED:
                bad[int(t)] = max(bad.get(int(t), 0), share)
        if s and s['mode'] in 'VS' and not s.get('ending') and t < end and prev is not None:
            sec = still.setdefault(int(t), [0, 0])
            sec[1] += 1
            sec[0] += float((cv2.absdiff(gray, prev) > 12).mean()) < FROZEN
        prev = gray
    weak = {k: round(v[0] / v[1], 2) for k, v in still.items() if v[1] >= FPS // 2 and v[0] / v[1] > 0.4}
    if bad:
        print('СЛАБО  ниже y 960 в режиме S что-то стоит: ' + ', '.join(f'{s} с ({v:.1%})' for s, v in sorted(bad.items())))
    else:
        print('ок     ниже y 960 в режиме S чисто')
    if blank:
        print('СЛАБО  пустые кадры на секундах: ' + ', '.join(str(x) for x in blank[:12]))
    print('стоят больше 40 %: ' + (', '.join(f'{k} с ({v:.0%})' for k, v in sorted(weak.items())) or 'нет'))
    if a.json:
        json.dump({'zones': {str(k): v for k, v in bad.items()}, 'still': {str(k): v for k, v in weak.items()}, 'blank': blank}, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.exit(1 if bad or blank else 0)


if __name__ == '__main__':
    main()
