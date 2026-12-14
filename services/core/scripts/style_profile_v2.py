"""Moving layers use explicit reviewed reading windows in place of static holds."""
from style_profile import ROOT, number, validate

VERSION = '2.0.1'


def _moving(scene, tokens, errors):
    targets = set()
    for layer in scene.get('layers', []):
        if not all(isinstance(layer.get(k), str) and layer[k].strip() for k in ('id', 'motion_owner')):
            errors.append('layer_field')
        name = layer.get('id')
        if not name or name in targets:
            errors.append('layer_id')
        targets.add(name)
    windows = scene.get('reading_windows', [])
    if not windows:
        errors.append('reading_window')
    read = set()
    for window in windows:
        target = window.get('target')
        if target not in targets:
            errors.append('reading_target')
        read.add(target)
        content = window.get('content', '')
        budget = window.get('min_read_s')
        floor = max(tokens['min_read_s'], len(content.split()) / tokens['words_per_second'])
        if not content.strip() or not number(budget) or budget < floor:
            errors.append('reading_budget')
        start, end = window.get('start_s'), window.get('end_s')
        if not (number(start) and number(end) and scene['start_s'] <= start < end <= scene['end_s']
                and number(budget) and end - start >= budget):
            errors.append('reading_time')
        if window.get('review_status') != 'approved':
            errors.append('reading_review')
    if not set(scene.get('required_reading_targets', [])).issubset(targets & read):
        errors.append('reading_missing_target')


def validate_job(job, root=ROOT):
    return validate(job, root, VERSION, _moving)
