"""Every frame measured; visual changes and temporal anchors sent to the director."""
import bisect
import json
from .contracts import digest
from .files import artifact, atomic_json, read_result, verified


def choose(metrics, beats=()):
    rows = metrics['frames']; times = [r['pts'] for r in rows]; selected = {}
    def add(ident, reason):
        if 0 <= ident < len(rows): selected.setdefault(ident, set()).add(reason)
    def around(ident, reason):
        for i in range(ident-1, ident+2): add(i, reason)
    add(0, 'source_start'); add(len(rows)-1, 'source_end')
    # Brief hard cuts/flashes survive even when two changes are adjacent.
    cuts = [r['id'] for r in rows[1:] if r['mean'] >= 22 or r['changed_fraction'] >= .38]
    for ident in cuts: around(ident, 'abrupt_visual_change')
    # A local novelty spike also catches small UI/text changes against ongoing host motion.
    changes = [r['id'] for r in rows[1:] if r['local_jump'] >= 13 and r['local'] >= 18]
    groups = []
    for ident in changes:
        if groups and times[ident]-times[groups[-1][-1]] <= .12: groups[-1].append(ident)
        else: groups.append([ident])
    for group in groups:
        peak = max(group, key=lambda i: rows[i]['local_jump'])
        for ident in {group[0], peak, group[-1]}: around(ident, 'local_visual_change')
    # Inspect moving scenes through their progression, and retain sparse static safety anchors.
    anchor = 0
    for row in rows[1:]:
        moving = row['mean'] >= .7 or row['local'] >= 5
        if row['pts']-times[anchor] >= (.75 if moving else 2.):
            add(row['id'], 'motion_progress' if moving else 'static_safety_anchor'); anchor = row['id']
        if row['id'] in selected: anchor = row['id']
    for beat in beats:
        start, end = beat['source_start'], beat['source_end']
        for pts in (start, (start+end)/2, max(start, end-.05)):
            ident = min(len(rows)-1, bisect.bisect_left(times, pts))
            add(ident, 'script_beat_anchor')
    return {'selected_ids':sorted(selected), 'reasons':{str(i):sorted(selected[i]) for i in sorted(selected)},
            'detected_cut_ids':cuts, 'local_change_groups':groups,
            'scope':'all frames measured; selected changes and anchors visually reviewed; not every frame seen by AI'}


def selection(base, inspect, frames, script, cancel):
    from pathlib import Path
    from .handlers import checked
    key = digest({'manifest':inspect['all_frames'], 'method':'native_gray_blur3_diff_grid12x20_v1'})
    folder = base/'director-change-cache'/key; folder.mkdir(parents=True, exist_ok=True)
    checkpoint = folder/'checkpoint.json'
    for frame in frames: verified(base, frame['image'])
    if checkpoint.exists():
        ref = json.loads(checkpoint.read_text())['metrics']; metrics = read_result(base, ref)
    else:
        path = folder/'metrics.json'
        checked(['/srv/video-factory/projects/stage5/venv/bin/python',
                 str(Path(__file__).with_name('frame_change_metrics.py')), str(base),
                 str(verified(base, inspect['all_frames'])), str(path)], folder, 3600, cancel)
        metrics = json.loads(path.read_text()); ref = artifact(base, path)
        atomic_json(checkpoint, {'metrics':ref})
    if (metrics['source_sha256'] != inspect['source_sha256'] or metrics['measured_frames'] != len(frames) or
        [(r['id'],r['pts']) for r in metrics['frames']] != [(r['id'],r['pts']) for r in frames]):
        raise ValueError('Change measurements do not cover the exact source sequence')
    result = choose(metrics, script.get('beats', []))
    result.update(total_frames=len(frames), measured_frames=len(frames), metrics=ref,
                  selection_version=1, source_sha256=inspect['source_sha256'])
    return result
