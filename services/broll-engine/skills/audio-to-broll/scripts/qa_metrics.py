"""Objective check of a rendered reel against the accepted ones.

Only measures that really separated good reels from a weak one are kept:
                               Find Skills v2   Mods v3   weak REA v1
  seconds with a big hero          42 %          31 %        6 %
  frozen frames                     6 %          10 %       13 %
  longest frozen stretch            0.4 s         0.4 s      0.67 s
  blank seconds in a row            -             2          3 and 2

Fill and edge density did NOT separate them, so they are not used: a frame can be full
of pixels and still be empty of meaning. This script cannot see grey placeholders or a
dead idea. It only points at seconds to look at; the owner's eye is the judge.

usage: python qa_metrics.py <video.mp4> [--ffmpeg ffmpeg] [--fps 15] [--json out.json]
needs: numpy, opencv-python-headless (both are in the studio's python venv)
"""
import argparse
import json
import subprocess
import sys

import cv2
import numpy as np

W, H = 270, 480
TOP, BOTTOM = int(H * 0.10), int(H * 0.88)  # above the Reels UI, below the status zone
CORAL = np.array([217, 119, 87])
BIG_HERO = 0.012  # share of the frame ≈ crab with u >= 19
BLANK_FILL = 0.06
FROZEN = 0.0025


def frames(path, ffmpeg, fps):
    p = subprocess.Popen([ffmpeg, '-hide_banner', '-loglevel', 'error', '-i', path, '-vf', f'fps={fps},scale={W}:{H}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    n = W * H * 3
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    p.wait()


def analyse(path, ffmpeg, fps):
    fill, hero, motion = [], [], []
    prev = None
    kern = np.ones((3, 3), np.uint8)
    for rgb in frames(path, ffmpeg, fps):
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        nonwhite = cv2.morphologyEx(((255 - rgb.min(axis=2)) > 22).astype(np.uint8), cv2.MORPH_OPEN, kern)
        fill.append(float(nonwhite[TOP:BOTTOM].mean()))
        coral = (np.abs(rgb.astype(int) - CORAL).max(axis=2) < 26).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(coral, connectivity=8)
        hero.append(float(st[1:, cv2.CC_STAT_AREA].max() / (W * H)) if n > 1 else 0.0)
        motion.append(0.0 if prev is None else float((cv2.absdiff(gray, prev) > 12).mean()))
        prev = gray
    return np.array(fill), np.array(hero), np.array(motion)


def runs(secs):
    out, s = [], None
    for i, on in enumerate(secs):
        if on and s is None:
            s = i
        if not on and s is not None:
            out.append((s, i))
            s = None
    if s is not None:
        out.append((s, len(secs)))
    return out


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--fps', type=int, default=15)
    ap.add_argument('--json')
    a = ap.parse_args()
    fill, hero, motion = analyse(a.video, a.ffmpeg, a.fps)
    if len(fill) < a.fps:
        sys.exit(f'не удалось прочитать видео: {a.video}')
    fps = a.fps
    n = len(fill) // fps
    sec_hero = np.array([hero[i * fps:(i + 1) * fps].max() for i in range(n)])
    sec_fill = np.array([fill[i * fps:(i + 1) * fps].mean() for i in range(n)])
    frozen = motion < FROZEN
    longest = cur = 0
    for f in frozen:
        cur = cur + 1 if f else 0
        longest = max(longest, cur)
    hero_share = float((sec_hero > BIG_HERO).mean())
    still = float(frozen.mean())
    long_s = longest / fps
    blank = [r for r in runs(sec_fill < BLANK_FILL) if r[1] - r[0] >= 2]
    no_hero = [r for r in runs(sec_hero <= BIG_HERO) if r[1] - r[0] >= 9]

    def row(name, val, ok, ref):
        print(f"{'ок   ' if ok else 'СЛАБО'}  {name:30s} {val:>8s}   (принятые: {ref})")

    print('проверка против принятых роликов:')
    row('секунд с крупным героем', f'{hero_share:.0%}', hero_share >= 0.25, '31–42 %, слабый 6 %')
    row('застывших кадров', f'{still:.0%}', still <= 0.10, '6–10 %, слабый 13 %')
    row('самая долгая заморозка', f'{long_s:.2f} с', long_s <= 0.5, '0,4 с, слабый 0,67 с')
    row('белых провалов', str(len(blank)), not blank, 'нет или один короткий')
    if blank:
        print('  смотри глазами, почти пустой кадр: ' + ', '.join(f'{s}–{e} с' for s, e in blank))
    if no_hero:
        print('  смотри глазами, долго без крупного героя: ' + ', '.join(f'{s}–{e} с' for s, e in no_hero))
    print('цифры только показывают, куда смотреть. Заглушки и мёртвые сцены они не видят.')
    if a.json:
        json.dump({'hero_share': hero_share, 'still': still, 'longest_still': long_s, 'blank': blank, 'no_hero': no_hero}, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
