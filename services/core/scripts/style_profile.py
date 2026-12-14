"""Offline validation of pinned style bundles and timed scene evidence."""
import hashlib
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.0.0'


def _path(root, name):
    """Reject absolute paths, traversal and links out of the selected bundle."""
    file = Path(name)
    if file.is_absolute() or '..' in file.parts:
        raise ValueError('Expected a relative profile path')
    path = (root / file).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('File outside profile root')
    return path


def _digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _read(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Expected an object')
    return data


def load_profile(version, root=ROOT):
    if not isinstance(version, str) or not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('An exact profile version is required')
    root = Path(root)
    prefix = f'profiles/ai-tech/{version}/'
    try:
        lock = _read(_path(root, prefix + 'profile.lock.json'))
        bundle = lock['bundle']
        if not isinstance(bundle, dict) or not {prefix + 'tokens.json', prefix + 'profile.json'} <= bundle.keys():
            raise ValueError('Incomplete frozen profile')
        for member, digest in bundle.items():
            path = _path(root, member)
            if not member.startswith(prefix) or not path.is_file() or _digest(path) != digest:
                raise ValueError('Frozen profile member changed: ' + member)
        profile = _read(_path(root, prefix + 'profile.json'))
        if profile['version'] != version:
            raise ValueError('Mismatched profile version')
        profile['tokens'] = _read(_path(root, prefix + 'tokens.json'))
        profile['pin'] = {'version': version, 'sha256': bundle[prefix + 'profile.json'],
                          'bundle_sha256': _digest(_path(root, prefix + 'profile.lock.json'))}
        return profile
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError('Invalid or missing frozen profile') from exc


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def coverage(intervals, duration):
    """Measure the union of intervals, counting overlaps once."""
    if not number(duration) or duration <= 0:
        raise ValueError('Duration must be finite and positive')
    valid = []
    for start, end in intervals:
        if not (number(start) and number(end) and 0 <= start < end <= duration):
            raise ValueError('Interval outside timeline')
        valid.append((start, end))
    covered = last = 0
    for start, end in sorted(valid):
        covered += max(0, end - max(last, start))
        last = max(end, last)
    return covered / duration


def _proof(proof, assets, production, errors):
    identity = proof.get('action_object_id')
    if not identity or identity != proof.get('result_object_id'):
        errors.append('proof_identity')
    if proof.get('result_state') != 'completed':
        errors.append('proof_incomplete')
    allowed = {'screen_recording', 'api_response'}
    if not production:
        allowed.add('fixture_trace')
    if proof.get('capture_kind') not in allowed:
        errors.append('proof_synthetic')
    if proof.get('event_order') != ['action', 'result']:
        errors.append('proof_order')
    # The log must itself be a verified asset and identify the same operation.
    try:
        log = _read(assets[proof['run_log']])
        if (log['object_id'] != identity or log['events'] != proof['event_order']
                or log['state'] != proof['result_state'] or log['kind'] != proof['capture_kind']
                or log['output'] not in assets or log['output_sha256'] != _digest(assets[log['output']])):
            errors.append('proof_log')
    except (ValueError, KeyError, OSError, TypeError):
        errors.append('proof_log')


def _production(job, assets, errors, placement_required):
    audio = job.get('audio') or {}
    if audio.get('review_status') != 'approved' or audio.get('path') not in assets:
        errors.append('audio_gate')
    sources = job.get('research_sources', [])
    if len({source for source in sources if isinstance(source, str)
            and re.fullmatch(r'https://[^/\s]+/\S+', source)}) < 4:
        errors.append('research_assignment')
    if placement_required and job.get('placement') not in ('reels', 'shorts', 'tiktok'):
        errors.append('platform_gate')


def _static(scene, tokens, errors):
    hold = scene.get('hold_s')
    if not number(hold) or not tokens['min_hold_s'] <= hold <= scene['end_s'] - scene['start_s']:
        errors.append('reading_hold')


def validate(job, root, version, check_reading):
    errors = []
    profile = load_profile(version, root)
    if job.get('style_profile') != profile['pin']:
        errors.append('profile_pin')
    assets = {}
    for entry in job.get('assets', []):
        try:
            name = entry['path']
            path = _path(Path(root), name)
            if name in assets or _digest(path) != entry['sha256']:
                raise ValueError('Asset changed')
            assets[name] = path
        except (KeyError, OSError, TypeError, ValueError):
            errors.append('asset_integrity')
    if not assets:
        errors.append('asset_integrity')
    if job.get('kind') not in ('production', 'specimen'):
        errors.append('job_kind')
    production = job.get('kind') == 'production'
    if production:
        _production(job, assets, errors, profile['placement_required'])
    end = 0
    scene_ids = set()
    proof_count = 0
    for scene in job.get('scenes', []):
        scene_id = scene.get('id')
        if not scene_id or scene_id in scene_ids:
            errors.append('scene_id')
        scene_ids.add(scene_id)
        start, stop = scene.get('start_s'), scene.get('end_s')
        if not (number(start) and number(stop) and start < stop and abs(start - end) < 1e-6):
            errors.append('timeline_gap')
            continue
        end = stop
        check_reading(scene, profile['tokens'], errors)
        if 'proof' in scene:
            _proof(scene['proof'], assets, production, errors)
            proof_count += 1
    if proof_count < profile['min_proofs']:
        errors.append('proof_missing')
    if not scene_ids or not number(job.get('duration_s')) or abs(end - job['duration_s']) > 1e-6:
        errors.append('timeline_gap')
    for promise in job.get('promises', []):
        if promise.get('payoff_scene') not in scene_ids:
            errors.append('promise_unpaid')
    return [{'code': code} for code in dict.fromkeys(errors)]


def validate_job(job, root=ROOT):
    return validate(job, root, VERSION, _static)
