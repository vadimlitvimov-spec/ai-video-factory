"""Reuse bound crop evidence; keep ambiguous failures on the full repair path."""
import copy
from pathlib import Path
from .contracts import digest
from .files import file_hash, read_result, verified


def unwrap(value):
    return value.get('result', value)


def recipe_sha():
    root = Path(__file__).parent
    return digest({name:file_hash(root/name) for name in
                   ('media_pipeline.py','media_background.py','caption_cleanup.py','production_contracts.py')})


def clip_key(source, pts, shot, crop):
    return digest({'source':source['sha256'], 'pts':pts['sha256'], 'shot':shot, 'crop':crop})


def clip_artifacts(clip):
    refs = [clip[k] for k in ('file','background','background_sample','background_source','background_video') if k in clip]
    return refs + [row['file'] for row in clip.get('review_frames', [])]


def crop_corrections(review, visuals):
    """Only an exhaustive, explicit crop-only verdict is executable without diagnosis."""
    if review.get('decision') != 'REVISE' or review.get('content_decision') != 'PASS' or not review.get('issues'):
        return None
    rows = review.get('crop_corrections', [])
    if len(rows) != len(review['issues']) or sorted(r.get('issue_index', -1) for r in rows) != list(range(len(rows))):
        return None
    known = {c['shot_index'] for c in visuals['clips']}
    ids = set()
    for row in rows:
        shots = row.get('shot_indices', [])
        if (not shots or any(type(i) != int or i not in known for i in shots) or
                len(set(shots)) != len(shots) or not row.get('instruction', '').strip()):
            return None
        ids.update(shots)
    return sorted(ids)


def review_binding(src, inputs):
    return digest({'script':src['script'], 'direction':src.get('direction'),
        'source':src['source'], 'clips':src.get('clips'),
        'sheets':src['contact_sheets'], 'audit':inputs.get('audit'),
        'original':inputs.get('inspect')})


def direct_candidate(base, stages):
    by = {s['key']:s for s in stages}
    if (by.get('prevoice', {}).get('state') != 'failed' or
        not (by['prevoice'].get('error') or '').startswith('Actual-visual editorial review requires revision:') or
        any(by.get(k, {}).get('state') != 'succeeded' for k in ('crops','visuals','visual_review','audit','inspect'))):
        return None
    src = read_result(base, by['visuals']['output'])
    review = read_result(base, by['visual_review']['output'])
    inputs = {k:unwrap(read_result(base, by[k]['output'])) for k in ('audit','inspect')}
    if review.get('review_binding') != review_binding(src, inputs):
        return None
    verdict = unwrap(review)
    ids = crop_corrections(verdict, src)
    if not ids:
        return None
    instruction = '\n'.join(r['instruction'] for r in verdict['crop_corrections'])
    if len(instruction) > 3000:
        return None
    return {'shot_indices':ids, 'review':by['visual_review']['output'], 'plan':{
        'action':'revise','target_stage':'crops',
        'diagnosis':'Адресная правка по независимой проверке кадров: '+'; '.join(verdict['issues'])[:2300],
        'instruction':instruction, 'expected_checks':['Повторная проверка изменённых сцен и их стыков до голоса; неизменность остальных сцен.'],
        'frame_ids':[], 'pronunciations':[]}}


def prompt_inputs(inputs, scope):
    """Keep original shot IDs while removing unrelated text and images from a bounded patch."""
    if not scope:
        return inputs
    result = copy.deepcopy(inputs)
    shots = result['handoff']['direction']['shots']
    result['handoff']['direction'] = {'shots':[dict(shots[i], shot_index=i) for i in scope]}
    beat_ids = {shots[i]['beat_id'] for i in scope}
    result['handoff']['script'] = {'beats':[b for b in result['handoff']['script']['beats'] if b['id'] in beat_ids]}
    result['handoff'] = {k:result['handoff'][k] for k in ('direction','script')}
    result['inspect'] = {k:result['inspect'][k] for k in ('duration','width','height','contact_sheets','shot_samples')}
    if 'previous_crop_plan' in result:
        result['previous_crop_plan']['crops'] = [c for c in result['previous_crop_plan']['crops'] if c['shot_index'] in scope]
    result.pop('direction_revision', None)
    result.pop('crop_revision_baseline', None)
    result['required_shot_indices'] = scope
    return result


def reusable_visuals(base, inputs):
    binding = inputs['crops'].get('crop_revision_baseline', {})
    if not binding.get('visuals'):
        return None
    previous = read_result(base, binding['visuals'])
    handoff = inputs['handoff']
    if (previous.get('media_recipe_sha256') != recipe_sha() or
        previous.get('source') != handoff['source']['source'] or
        previous.get('script') != handoff['script']):
        return None
    for clip in previous['clips']:
        for ref in clip_artifacts(clip):verified(base, ref)
    return previous


def review_scope(base, src, inputs):
    """Reuse only a crop-only prior verdict bound to identical content and assets."""
    binding = src.get('crop_revision_baseline', {})
    if not binding.get('visuals') or not binding.get('visual_review'):
        return None
    old = read_result(base, binding['visuals'])
    report = read_result(base, binding['visual_review'])
    ids = crop_corrections(unwrap(report), old)
    if not ids or report.get('review_binding') != review_binding(old, inputs):
        return None
    if any(old.get(k) != src.get(k) for k in ('script','direction','source','media_recipe_sha256')):
        return None
    changed = {c['shot_index'] for c in src['clips'] if c['shot_index'] not in src.get('reused_shots', [])}
    if not changed or not set(ids) <= changed:
        return None
    before = {c['shot_index']:c for c in old['clips']}
    if set(before) != {c['shot_index'] for c in src['clips']}:
        return None
    if any(c != before[c['shot_index']] for c in src['clips'] if c['shot_index'] not in changed):
        return None
    # Adjacent non-A scenes let the reviewer judge palette/layout continuity.
    scope = set(changed)
    shots = src['direction']['shots']
    for i in changed:
        scope.update(n for n in (i-1,i+1) if n in before)
    return {'changed_shots':sorted(changed), 'review_shots':sorted(scope),
            'previous_review':binding['visual_review'], 'previous_verdict':unwrap(report),
            'preserved_shots':sorted(set(before)-changed)}
