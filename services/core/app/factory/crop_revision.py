"""Keep the exact crop proposal available across targeted revision invalidation."""
import copy
from .contracts import digest
from .files import read_result


def pin_baseline(spec, target, by_key, base):
    if spec.get('kind') != 'crop_plan':
        return
    spec.pop('crop_revision_scope', None)
    if not target.get('output'):
        return
    previous = read_result(base, target['output'])
    previous = previous.get('result', previous)
    if not previous.get('crops'):
        return
    handoff = read_result(base, by_key['handoff']['output'])
    spec['crop_revision_baseline'] = {
        'output': target['output'], 'direction_sha256': digest(handoff['direction'])}
    if 'script' in handoff and 'source' in handoff and by_key.get('inspect', {}).get('output'):
        inspected = read_result(base, by_key['inspect']['output'])
        inspected = inspected.get('result', inspected)
        if inspected.get('source_pts'):
            spec['crop_revision_baseline'].update(direction=handoff['direction'],
                script_sha256=digest(handoff['script']), source=handoff['source']['source'],
                source_pts=inspected['source_pts'])
    for key in ('visuals', 'visual_review'):
        stage = by_key.get(key, {})
        if stage.get('state') == 'succeeded' and stage.get('output'):
            read_result(base, stage['output'])
            spec['crop_revision_baseline'][key] = stage['output']


def revision_input(spec, base, inputs):
    binding = spec.get('crop_revision_baseline')
    if not binding:
        return inputs
    # Reuse only exactly identical scenes at their original indices, with the
    # same script, source, PTS and global cleanup contract.
    if binding['direction_sha256'] != digest(inputs['handoff']['direction']):
        handoff = inputs['handoff']
        old = binding.get('direction')
        if (old and binding.get('script_sha256') == digest(handoff.get('script')) and
            binding.get('source') == handoff.get('source', {}).get('source') and
            binding.get('source_pts') == inputs.get('inspect', {}).get('source_pts') and
            old.get('cleanup_instructions') == handoff['direction'].get('cleanup_instructions')):
            previous = read_result(base, binding['output'])
            previous = previous.get('result', previous)
            shots = handoff['direction']['shots']; old_shots = old['shots']
            # Exact scene equality, including instructions, not just matching IDs.
            retained = [c for c in previous['crops'] if c['shot_index'] < min(len(shots), len(old_shots))
                        and shots[c['shot_index']] == old_shots[c['shot_index']]
                        and shots[c['shot_index']]['mode'] != 'A']
            known = {c['shot_index'] for c in retained}
            changed = [i for i,s in enumerate(shots) if s['mode'] != 'A' and i not in known]
            return dict(inputs, direction_revision={'retained_crops':retained, 'changed_shots':changed},
                        crop_revision_baseline=binding)
        return inputs
    previous = read_result(base, binding['output'])
    previous = previous.get('result', previous)
    if not previous.get('crops'):
        raise ValueError('Crop revision baseline has no crop records')
    return dict(inputs, previous_crop_plan=previous, previous_crop_plan_source=binding['output'],
                crop_revision_baseline=binding)


def producer_claim(claim, inputs):
    """A stale local instruction cannot require a baseline from another plan."""
    binding = claim['spec'].get('crop_revision_baseline')
    current = digest(inputs['handoff']['direction'])
    if (not binding or binding['direction_sha256'] == current or
            claim['spec'].get('crop_instruction_direction_sha256') == current):
        return claim
    out = copy.deepcopy(claim)
    out['spec']['revision_context'] = [x for x in out['spec'].get('revision_context', [])
        if isinstance(x, dict) and x.get('source') == 'verified_factory_learning']
    return out


def bind_crop_instruction(spec, by_key, base):
    """Distinguish a new correction from instructions for the previous direction."""
    if spec.get('kind') != 'crop_plan' or not by_key.get('handoff', {}).get('output'):
        return
    handoff = read_result(base, by_key['handoff']['output'])
    if handoff.get('direction'):
        current = digest(handoff['direction'])
        prior = spec.get('crop_instruction_direction_sha256', spec.get('crop_revision_baseline', {}).get('direction_sha256'))
        old = spec.get('revision_context', [])
        # A successful numeric baseline already contains previous corrections.
        # Failed attempts on this same plan still need their outstanding context.
        if old and (by_key.get('crops', {}).get('output') or (prior and prior != current)):
            spec.setdefault('revision_history', []).append({'superseded_by':'current_crop_baseline', 'instructions':old})
            spec['revision_context'] = [x for x in old if isinstance(x,dict) and x.get('source')=='verified_factory_learning']
        spec['crop_instruction_direction_sha256'] = current


def invalidate_crop_context(c, job, target, affected, by_key, base):
    """Keep old repairs as history, pin the current plan before an upstream edit."""
    if target == 'crops' or 'crops' not in affected:
        return
    from psycopg.types.json import Jsonb
    row = by_key['crops']; spec = copy.deepcopy(row['spec'])
    spec.pop('repair_candidate',None)
    pin_baseline(spec, row, by_key, base)
    old = spec.get('revision_context', [])
    if old:
        spec.setdefault('revision_history', []).append({'superseded_by':target, 'instructions':old})
    spec['revision_context'] = [x for x in old if isinstance(x, dict) and x.get('source') == 'verified_factory_learning']
    spec.pop('repair_frames', None)
    spec.pop('crop_instruction_direction_sha256', None)
    c.execute('UPDATE stages SET spec=%s WHERE job_id=%s AND key=%s', (Jsonb(spec), job, 'crops'))


def merge_revision(proposal, inputs):
    revision = inputs.get('direction_revision')
    if revision is None:
        return merge_patch(proposal, inputs.get('previous_crop_plan'))
    rows = proposal['crops']; ids = [r['shot_index'] for r in rows]
    if len(set(ids)) != len(ids) or set(ids) != set(revision['changed_shots']):
        raise ValueError('Direction crop patch must cover exactly the changed scenes')
    return dict(proposal, crops=sorted(copy.deepcopy(revision['retained_crops'])+rows, key=lambda r:r['shot_index']))


def merge_patch(proposal, previous):
    """Replace only returned records; omitted scenes retain the verified baseline."""
    if previous is None:
        return proposal
    originals = previous['crops']
    updates = proposal['crops']
    ids = [c['shot_index'] for c in updates]
    original_ids = [c['shot_index'] for c in originals]
    if len(set(original_ids)) != len(original_ids) or len(set(ids)) != len(ids):
        raise ValueError('Duplicate shot in crop patch or baseline')
    if not set(ids) <= set(original_ids):
        raise ValueError('Crop patch introduces an unknown shot')
    by_index = {c['shot_index']: c for c in updates}
    return dict(copy.deepcopy(proposal), crops=[copy.deepcopy(by_index.get(c['shot_index'], c)) for c in originals])
