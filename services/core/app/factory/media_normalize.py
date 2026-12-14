"""Derived render clock: timestamp-preserving CFR conversion, never audio retiming."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys

if __package__:
    from .media_matte import probe, sha256
else:
    from media_matte import probe, sha256


def plan(source, duration, fps=30):
    if not math.isfinite(duration) or duration <= 0 or fps != 30:
        raise ValueError('Expected positive voice duration and the 30fps composition clock')
    frames = math.ceil(duration * fps - 1e-8)
    target = frames / fps
    if abs(source['first_source_pts_s']) > 0.001 or not source['timestamp_uniformity_verified']:
        raise ValueError('Nonzero or discontinuous avatar clock requires review')
    if abs(source['duration_s'] - target) > 0.12:
        raise ValueError('Avatar/voice length differs by more than 120ms; no implicit repair')
    return {'frames':frames,'duration_s':target,'fps':fps,'speed':1.0,
            'tail_padding_s':max(0,target-source['duration_s']),
            'tail_trim_s':max(0,source['duration_s']-target),
            'filter':f'fps=fps=30:start_time=0:round=near,tpad=stop_mode=clone:stop_duration=0.12,trim=end_frame={frames}'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--duration',type=float,required=True)
    a=p.parse_args()
    if sys.platform!='linux':raise SystemExit('Media processing is server-only')
    if a.output.exists() or a.input.resolve()==a.output.resolve():raise ValueError('Preserve original media')
    original=probe(a.input);contract=plan(original,a.duration)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(a.input),'-map','0:v:0',
        '-vf',contract['filter'],'-an','-c:v','libx264','-preset','fast','-crf','10',
        '-g','30','-keyint_min','30','-sc_threshold','0','-pix_fmt','yuv420p',
        '-fps_mode','cfr','-movflags','+faststart',str(a.output)],check=True)
    encoded=probe(a.output)
    if encoded['fps']!='30' or encoded['decoded_frames']!=contract['frames']:
        raise ValueError('Derived video violates the render clock')
    if (original['width'],original['height'])!=(encoded['width'],encoded['height']):
        raise ValueError('Frame geometry changed')
    a.output.with_suffix('.normalization.json').write_text(json.dumps({
        'source_sha256':sha256(a.input),'output_sha256':sha256(a.output),'source':original,
        'output':encoded,'contract':contract,'audio_modified':False,'new_paid_generations':0},indent=2))


if __name__=='__main__':main()
