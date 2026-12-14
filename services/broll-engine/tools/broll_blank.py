"""Uniform frames of the B-roll where the final shows it full screen (V), measured as the factory's final pixel gate does
(media_pipeline.qa: gray 180x320, std < 2). A short run right at the edge of a V block means the scene starts or ends a
frame off the assembly's cut; with --fix such frames take the nearest picture of the same block.

usage: python broll_blank.py <video.mp4> <windows.json> [--fix out.mp4] [--ffmpeg ffmpeg]
windows.json: [[first_frame, end_frame], ...] — the V blocks of the assembly (obr.build_shots), end exclusive
prints JSON: {"frames": n, "blank": [...], "fixed": {"frame": source}, "left": [...]}
"""
import argparse
import json
import subprocess
import sys

import cv2

EDGE = 3   # frames: longer runs are the scene's own fault, the agent must redraw them


def flat(f):
    return cv2.cvtColor(cv2.resize(f, (180, 320)), cv2.COLOR_BGR2GRAY).std() < 2


def read(path):
    cap = cv2.VideoCapture(path)
    while True:
        ok, f = cap.read()
        if not ok:
            break
        yield f
    cap.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('windows')
    ap.add_argument('--fix')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    a = ap.parse_args()
    wins = json.load(open(a.windows, encoding='utf-8'))
    marks = [flat(f) for f in read(a.video)]
    n = len(marks)
    fixed, left = {}, []
    for s, e in wins:
        e = min(e, n)
        i = s
        while i < e and marks[i]:
            i += 1
        j = e
        while j > i and marks[j - 1]:
            j -= 1
        head, tail = list(range(s, i)), list(range(j, e))
        if head and i < e and len(head) <= EDGE:
            fixed.update({k: i for k in head})
        else:
            left += head
        if tail and len(tail) <= EDGE:
            fixed.update({k: j - 1 for k in tail})
        else:
            left += tail
        left += [k for k in range(i, j) if marks[k]]
    blank = sorted(set(left) | set(fixed))
    if fixed and a.fix:
        need = set(fixed.values())
        src = {k: f for k, f in enumerate(read(a.video)) if k in need}
        cap = cv2.VideoCapture(a.video)
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        enc = subprocess.Popen([a.ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}',
                                '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium', '-pix_fmt', 'yuv420p',
                                '-r', '30', '-an', a.fix], stdin=subprocess.PIPE)
        for k, f in enumerate(read(a.video)):
            enc.stdin.write((src[fixed[k]] if k in fixed else f).tobytes())
        enc.stdin.close()
        if enc.wait():
            sys.exit('ffmpeg failed')
    print(json.dumps({'frames': n, 'blank': blank, 'fixed': {str(k): v for k, v in sorted(fixed.items())}, 'left': sorted(left)}))


if __name__ == '__main__':
    main()
