"""One immutable native-resolution image per decoded source frame, with real PTS."""
import json
from pathlib import Path
from .files import artifact, atomic_json, verified


def extract_frames(base, directory, source, source_ref, pts, cancel):
    from .handlers import checked
    rows = pts['frames']
    if not rows:
        raise ValueError('Source contains no decoded frames')
    times = [float(r['best_effort_timestamp_time']) for r in rows]
    if any(b < a for a, b in zip(times, times[1:])):
        raise ValueError('Source presentation timestamps are not ordered')
    target = directory / 'all-frames'; target.mkdir()
    # No FPS filter, resizing, sampling or deduplication, including identical frames.
    checked(['ffmpeg', '-nostdin', '-v', 'error', '-threads', '2', '-noautorotate',
             '-i', str(source), '-map', '0:v:0', '-fps_mode', 'passthrough',
             '-start_number', '0', '-compression_level', '3', str(target/'frame-%08d.png')],
            directory, 3600, cancel)
    images = sorted(target.glob('frame-*.png'))
    if len(images) != len(rows):
        raise ValueError(f'Incomplete full-frame extraction: {len(images)}/{len(rows)}')
    frames = []
    for i, (path, pts_seconds) in enumerate(zip(images, times)):
        if path.name != f'frame-{i:08d}.png':
            raise ValueError('Source frame sequence has a gap')
        frames.append({'id': i, 'pts': pts_seconds, 'image': artifact(base, path)})
    manifest = {'version': 1, 'source_sha256': source_ref['sha256'],
                'frame_count': len(frames), 'native_resolution': True,
                'sampling': False, 'frames': frames}
    atomic_json(directory/'all-frames.json', manifest)
    return artifact(base, directory/'all-frames.json')


def load_frames(base, inspect):
    ref = inspect['all_frames']
    data = json.loads(verified(base, ref).read_text())
    if (data['source_sha256'] != inspect['source_sha256'] or
        data['frame_count'] != inspect['frame_count'] or
        len(data['frames']) != data['frame_count'] or
        not data.get('native_resolution') or data.get('sampling') is not False):
        raise ValueError('Full-frame manifest does not match the inspected source')
    if [f['id'] for f in data['frames']] != list(range(data['frame_count'])):
        raise ValueError('Full-frame manifest has missing or duplicate frame IDs')
    if any(b['pts'] < a['pts'] for a, b in zip(data['frames'], data['frames'][1:])):
        raise ValueError('Full-frame manifest timestamps are not ordered')
    return data


def frame_paths(base, inspect, ids):
    """Reuse exact verified native frames rather than decoding source prefixes."""
    if not ids or not inspect.get('all_frames'):return {}
    frames=load_frames(base,inspect)['frames']
    return {str(i):str(verified(base,frames[i]['image'])) for i in sorted(set(ids))}
