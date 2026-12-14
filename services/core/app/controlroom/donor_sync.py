"""Read-only comparison coordinates from one immutable delivered composition."""
import json
import math
from pathlib import Path
from factory.files import verified


def comparison(base, bundle, video):
    comp = bundle['compose']
    source = bundle['visuals']['source']
    verified(base, source)
    fps = 30  # The delivered composition contract, including historical releases.
    duration = comp['duration']
    count = round(duration * fps)
    times = [None] * count
    shots = []
    for shot in comp['shots']:
        first, end = round(shot['start'] * fps), round(shot['end'] * fps)
        start, stop = shot.get('source_start'), shot.get('source_end')
        if isinstance(start, (int, float)) and isinstance(stop, (int, float)) and 0 <= start < stop:
            for n in range(max(0, first), min(count, end)):
                times[n] = start + (stop - start) * (n - first) / (end - first)
        shots.append({'id': shot['id'], 'first': first, 'end': end})
    frame_ref = next((r for r in comp.get('files', []) if Path(r['path']).name == 'source-frame-map.json'), None)
    mapped = 0
    if frame_ref:
        rows = json.loads(verified(base, frame_ref).read_text())
        for row in rows:
            n, t = row['output_frame'], row.get('source_time')
            if t is not None:
                if not isinstance(n, int) or not 0 <= n < count or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0:
                    raise ValueError('Некорректная карта кадров сохранённой версии.')
                times[n] = t
                mapped += 1
    for shot in shots:
        first, last = shot['first'], shot['end'] - 1
        shot['rate'] = ((times[last] - times[first]) / ((last - first) / fps)
                        if 0 <= first < last < count and times[first] is not None and times[last] is not None else None)
    return {'video_sha256': video['sha256'], 'source_sha256': source['sha256'],
            'fps': fps, 'duration': duration, 'shots': shots, 'source_times': times,
            'alignment': 'duration' if None in times else 'frames' if mapped else 'scenes'}
