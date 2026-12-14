"""Read-only media checks; evidence is written only in the compute pilot folder."""
from array import array
import json
import math
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, '/opt/video-factory-compute')
import compute_offload as compute

root = Path('/srv/video-factory/projects/compute-pilot-20261020')
source = Path('/srv/video-factory/projects/own-broll-mode/jobs/bHIMNW_4mlg-20261020-zamysel2')
render = root / 'full-final-laptop.mp4'
media = compute.validate(render, {'width': 1080, 'height': 1920, 'frames': 1081,
                                 'fps': 30, 'audio': True, 'uniform': True, 'duration': 36.033333})


def pcm(path):
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path),
                        '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                       capture_output=True, check=True, timeout=180)
    values = array('h')
    values.frombytes(p.stdout)
    return values


reference = pcm(source / 'final/composition/assets/narration-master.wav')
received = pcm(render)
count = min(len(reference), len(received))
energy_a = sum(v*v for v in reference[:count])
energy_b = sum(v*v for v in received[:count])
correlation = sum(a*b for a, b in zip(reference[:count], received[:count])) / math.sqrt(energy_a*energy_b)
assert correlation > .98, ('audio_does_not_match_narration', correlation)
assert abs(len(reference)-len(received))/16000 < .12, 'audio_length_mismatch'

comparison = subprocess.run(['ffmpeg', '-nostdin', '-i', str(source / 'final/candidate.mp4'),
                             '-i', str(render), '-lavfi', 'ssim', '-an', '-f', 'null', '-'],
                            capture_output=True, text=True, check=True, timeout=300)
ssim = [line for line in comparison.stderr.splitlines() if 'SSIM' in line][-1]
for label, timestamp in [('presenter', 9.5), ('split', 19.0), ('cta', 34.0)]:
    for device, path in [('server', source/'final/candidate.mp4'), ('laptop', render)]:
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', str(timestamp),
                        '-i', str(path), '-frames:v', '1', '-vf', 'scale=540:960',
                        str(root / ('full-%s-%s.jpg' % (label, device)))], check=True, timeout=90)

hashes = json.loads((root / 'source-preservation.json').read_text())
from bridge_store import sha
assert all(sha(Path(path)) == digest for path, digest in hashes.items()), 'original_project_changed'
result = {'media': media, 'narration_correlation': round(correlation, 6),
          'narration_seconds': len(reference)/16000, 'result_audio_seconds': len(received)/16000,
          'audio_rms_ratio': round(math.sqrt(energy_b/energy_a), 6), 'ssim': ssim,
          'source_files_unchanged': True}
(root / 'full-final-qa.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result), flush=True)
