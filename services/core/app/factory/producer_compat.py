"""Leave reviewed producer passthroughs only when a later edit needs new work."""
import copy

from psycopg.types.json import Jsonb


PROTOCOL = 'chat-producer-v1'
DOWNSTREAM = {'direction', 'handoff', 'crops', 'visuals', 'visual_review'}
MODEL_KINDS = {'direction', 'crop_plan', 'visual_review'}


def detach_for_revision(c, job, target, affected, by_key):
    """Restore real handlers after a deliberate downstream revision or repair.

    A source/script retry still belongs to the owning producer. Historical jobs
    without this protocol and their saved media are untouched. Mutate the rows
    as well as SQL so subsequent baseline/candidate edits cannot restore a stale
    passthrough marker or its model-less resource assignment.
    """
    if target not in DOWNSTREAM:
        return
    for key in sorted(affected & DOWNSTREAM):
        row = by_key[key]
        if row['spec'].get('producer_protocol') != PROTOCOL:
            continue
        spec = copy.deepcopy(row['spec'])
        spec.pop('producer_protocol')
        if spec['kind'] in MODEL_KINDS:
            spec.update(model='gpt-6-astra', effort='high', resource='codex')
        row['spec'] = spec
        row['resource'] = spec['resource']
        c.execute('UPDATE stages SET spec=%s,resource=%s WHERE job_id=%s AND key=%s',
                  (Jsonb(spec), spec['resource'], job, key))
