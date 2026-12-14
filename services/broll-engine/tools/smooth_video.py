#!/usr/bin/env python3
"""Smooth presenter motion (owner 2026-10-17: «аватар стал каким-то дёрганым» → «ставь сглаживание для обеих версий, с
параллельной обработкой»). The HeyGen avatar is 25 fps; the composition clock is 30 — the Factory normalisation repeats
every 6th frame (a 5-frames-then-stop judder), and the ×1.15 copy then dropped frames on top (steps 5/11/16).
Here missing frames are drawn by motion (ffmpeg minterpolate, motion-compensated) instead of repeated or dropped.
The work is cut into chunks with 0.6 s of context on each side and run in parallel; the chunks are cut on exact output
frames and joined without re-encoding.

    smooth_video.py avatar --input avatar-original.mp4 --output avatar-iii.mp4 --frames N
        25 → 30 fps on the composition clock: exactly N frames, the tail held on the last frame (as the Factory clock).
    smooth_video.py speed --input final.mp4 --output final-x1.15.mp4 --factor 1.15
        picture and sound sped up together; the picture resampled by motion (isolated repeated frames dropped first).
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MCI = os.environ.get('SMOOTH_MCI') or 'minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1'
DEDUP = 'mpdecimate=hi=64*6:lo=64*2:frac=0.1:max=1'   # a single repeated frame only: static holds are not drained
PAD = 0.6
AVATAR_ENC = ['-c:v', 'libx264', '-preset', 'fast', '-crf', '10', '-g', '30', '-keyint_min', '30', '-sc_threshold', '0',
              '-pix_fmt', 'yuv420p']
FINAL_ENC = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
             '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv']


def probe(p):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                          'stream=r_frame_rate,nb_read_packets,width,height,start_time:format=duration', '-of', 'json', str(p)],
                         capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, check=True).stdout
    d = json.loads(out)
    st, fmt = d['streams'][0], d['format']
    num, den = (int(x) for x in st['r_frame_rate'].split('/'))
    return {'fps': num / den, 'frames': int(st.get('nb_read_packets') or 0), 'width': st['width'], 'height': st['height'],
            'start': float(st.get('start_time') or 0), 'duration': float(fmt['duration'])}


def uniform(p, frames):
    """Every frame 1/30 s after the previous one, exactly rames of them, the file rames/30 s long."""
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'frame=best_effort_timestamp_time',
                          '-of', 'csv=p=0', str(p)], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL).stdout
    t = [float(x.split(',')[0]) for x in out.split() if x.split(',')[0].strip()]
    steps = [b - a for a, b in zip(t, t[1:])]
    bad = [i + 1 for i, x in enumerate(steps) if abs(x - 1 / 30) > 0.002]
    if len(t) != frames or bad or abs(t[0]) > 0.002 or abs(probe(p)['duration'] - frames / 30) > 0.02:
        raise RuntimeError(f'неровные метки времени: кадров {len(t)} из {frames}, неровные шаги {bad[:5]}, '
                           f'длительность {probe(p)["duration"]:.3f} с против {frames / 30:.3f} с')


def run(cmd, log):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, stdin=subprocess.DEVNULL)
    if p.returncode:
        log.write(' '.join(cmd) + '\n' + p.stderr[-3000:] + '\n')
        raise RuntimeError(p.stderr[-800:])
    return p


def chunks(total, jobs):
    """Output frame ranges, ≥ 3 s each so the context stays small against the work."""
    n = max(1, min(jobs, total // 90))
    edges = [round(total * i / n) for i in range(n + 1)]
    return list(zip(edges, edges[1:]))


def smooth(src, out, frames_out, factor, pre, enc, jobs, log):
    info = probe(src)
    fps_in = info['fps']
    tmp = Path(tempfile.mkdtemp(prefix='smooth-', dir=str(out.parent)))
    try:
        parts = chunks(frames_out, jobs)

        def one(k):
            s, e = parts[k]
            t_start, t_end = s / 30 * factor, e / 30 * factor          # input seconds this chunk shows
            t0 = math.floor(max(0.0, t_start - PAD) * fps_in) / fps_in  # on the input frame grid: its first frame is t0
            t1 = min(info['duration'], t_end + PAD)
            skip = round((s / 30 - t0 / factor) * 30)                   # output frames before s in this chunk
            vf = ','.join([*pre, f'setpts=(PTS-STARTPTS)/{factor}', MCI, 'tpad=stop_mode=clone:stop_duration=1',
                           f'trim=start_frame={skip}:end_frame={skip + e - s}',
                           # strictly by frame number: the tail clones of tpad came 0.1 s after the last drawn frame
                           # (62.70 → 62.80) and face_restore, reading by time, counted 2 frames more (17.10)
                           'setpts=N/(30*TB)'])
            part = tmp / f'part-{k:03d}.mp4'
            run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', f'{t0:.6f}', '-t', f'{t1 - t0:.6f}', '-i', str(src),
                 '-map', '0:v:0', '-vf', vf, '-an', '-fps_mode', 'passthrough', '-frames:v', str(e - s), *enc, '-threads', '2',
                 str(part)], log)
            got = probe(part)['frames']
            if got != e - s:
                raise RuntimeError(f'кусок {k}: {got} кадров вместо {e - s}')
            return part

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            files = list(pool.map(one, range(len(parts))))
        listing = tmp / 'list.txt'
        listing.write_text(''.join(f"file '{f.name}'\n" for f in files))
        joined = tmp / 'joined.mp4'
        run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy',
             '-movflags', '+faststart', str(joined)], log)
        return joined, tmp, info
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=['avatar', 'speed'])
    ap.add_argument('--input', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--frames', type=int)
    ap.add_argument('--factor', type=float, default=1.15)
    ap.add_argument('--jobs', type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument('--log', type=Path)
    a = ap.parse_args()
    log = open(a.log, 'a', encoding='utf-8') if a.log else sys.stderr
    if a.output.exists():
        raise SystemExit('выход уже есть: ' + str(a.output))
    if a.mode == 'avatar':
        info = probe(a.input)
        if abs(info['start']) > 0.001:
            raise SystemExit('часы аватара начинаются не с нуля')
        if abs(info['duration'] - a.frames / 30) > 0.12:   # the Factory contract: no implicit repair of the length
            raise SystemExit(f'длина аватара {info["duration"]:.3f} с против {a.frames / 30:.3f} с голоса')
        joined, tmp, _ = smooth(a.input, a.output, a.frames, 1.0, [], AVATAR_ENC, a.jobs, log)
        try:
            got = probe(joined)
            uniform(joined, a.frames)
            if got['frames'] != a.frames or (got['width'], got['height']) != (info['width'], info['height']):
                raise SystemExit(f'аватар после сглаживания не тот: {got}')
            os.replace(joined, a.output)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print(json.dumps({'frames': a.frames, 'method': 'minterpolate mci 25→30, параллельно', 'jobs': a.jobs}))
    else:
        info = probe(a.input)
        frames_out = round(info['duration'] / a.factor * 30)
        joined, tmp, _ = smooth(a.input, a.output, frames_out, a.factor, [DEDUP], FINAL_ENC, a.jobs, log)
        try:
            uniform(joined, frames_out)
            run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(joined), '-i', str(a.input), '-filter_complex',
                 f'[1:a]atempo={a.factor}[a]', '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                 '-ar', '48000', '-shortest', '-movflags', '+faststart', str(a.output)], log)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        print(json.dumps({'frames': frames_out, 'method': f'×{a.factor}: mpdecimate (одиночные повторы) + minterpolate mci, '
                                                         'параллельно', 'jobs': a.jobs}))


if __name__ == '__main__':
    main()
