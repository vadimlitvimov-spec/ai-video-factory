"""Human-only bridge for a real, one-call Codex MCP approval request.

Preparing this page does not start Codex or change a provider intent. The user
starts an interactive request, then answers Codex's actual pending prompt.
"""
import json
import uuid
from datetime import datetime, timezone
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import verified, file_hash
from factory.providers import check_gate
from factory.store import Conflict
from .provider_review import record_denial


def snapshot(store, job, call_id):
    proof = record_denial(store, job, call_id)
    row = store.get(job)
    base = store.settings.root / str(job)
    outputs = {s['key']: json.loads(verified(base, s['output']).read_text())
               for s in row['stages'] if s['state'] == 'succeeded'}
    check_gate(base, outputs)
    audio = verified(base, outputs['voice']['audio'])
    cache = base / 'provider-checkpoints' / str(call_id)
    request = json.loads((cache / 'generation-intent.json').read_text())
    expected = {'avatarId': row['manifest']['profile']['avatar']['look_id'],
                'audioAssetId': request.get('audioAssetId'), 'engine': {'type': 'avatar_iii'},
                'aspectRatio': '9:16', 'resolution': '1080p', 'outputFormat': 'mp4',
                'callbackId': str(call_id), 'title': 'Factory ' + str(job)}
    if request != expected or not expected['audioAssetId']:
        raise Conflict('Saved generation request differs from the authorized format')
    if len(outputs) != 21 or outputs['voice'].get('reused') is not False:
        raise Conflict('Expected the 21 preserved steps and the new voice')
    return {'proof': proof, 'manifest_sha256': digest(row['manifest']),
            'audio_sha256': file_hash(audio), 'request': request,
            'outputs': {s['key']: s['output']['sha256'] for s in row['stages'] if s['state'] == 'succeeded'}}


def prepare(store, job, call_id):
    job, call_id = str(uuid.UUID(str(job))), str(uuid.UUID(str(call_id)))
    bound = snapshot(store, job, call_id)
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('studio-approval:' + call_id,))
        old = c.execute('SELECT * FROM studio_approvals WHERE call_id=%s ORDER BY created_at DESC LIMIT 1', (call_id,)).fetchone()
        if old:
            if old['snapshot'] != bound: raise Conflict('Saved approval snapshot changed')
            return str(old['id'])
        approval_id = str(uuid.uuid4())
        c.execute("INSERT INTO studio_approvals(id,job_id,call_id,state,snapshot) VALUES(%s,%s,%s,'ready',%s)",
                  (approval_id, job, call_id, Jsonb(bound)))
        store.event(c, job, 'avatar', 'approval_page_prepared', {'approval_id': approval_id, 'call_id': call_id})
    return approval_id


def get(store, approval_id):
    with store.tx() as c:
        row = c.execute('SELECT * FROM studio_approvals WHERE id=%s', (approval_id,)).fetchone()
    if not row: raise KeyError(approval_id)
    return row


def public(store, approval_id):
    row = get(store, approval_id)
    return {'id': str(row['id']), 'job_id': str(row['job_id']), 'state': row['state'],
            'error': row['error'], 'request': row['snapshot']['request'],
            'audio_sha256': row['snapshot']['audio_sha256'],
            'prompt': row['prompt'], 'prompt_digest': digest(row['prompt']) if row['prompt'] else None,
            'expires_at': row['expires_at'], 'video_id': row['video_id']}


def start(store, approval_id, actor):
    row = get(store, approval_id)
    if row['state'] != 'ready': return public(store, approval_id)
    if snapshot(store, row['job_id'], row['call_id']) != row['snapshot']:
        raise Conflict('Materials changed; this approval cannot start')
    with store.tx() as c:
        changed = c.execute("UPDATE studio_approvals SET state='requested',actor=%s,updated_at=now() WHERE id=%s AND state='ready' RETURNING id", (actor, approval_id)).fetchone()
        if changed:
            store.event(c, row['job_id'], 'avatar', 'interactive_approval_requested', {'approval_id': str(approval_id)})
    return public(store, approval_id)


def options(prompt):
    """Never offer a permanent or session-wide permission grant."""
    accepted = {'Accept', 'Approve', 'Approve once', 'Allow', 'Allow once', 'Yes, proceed'}
    declined = {'Decline', 'Deny', 'Cancel', 'Reject', 'No'}
    result = []
    for q in prompt.get('questions', []):
        choices = []
        for opt in q.get('options') or []:
            label = opt['label']
            normalized = label.removesuffix(' (Recommended)').strip()
            if normalized in accepted | declined:
                choices.append(dict(opt, approves=normalized in accepted))
        if not choices or not any(x['approves'] for x in choices):
            raise Conflict('Codex did not offer a supported one-call approval')
        result.append(dict(q, options=choices))
    if len(result) != 1: raise Conflict('Expected exactly one native approval question')
    return result


def answer(store, approval_id, prompt_digest, answers, actor):
    with store.tx() as c:
        row = c.execute('SELECT * FROM studio_approvals WHERE id=%s FOR UPDATE', (approval_id,)).fetchone()
        if not row: raise KeyError(approval_id)
        if row['state'] in ('answered', 'sending', 'completed') and row['answer'] == answers:
            return {'ok': True, 'state': row['state']}
        if row['state'] != 'awaiting_user' or row['expires_at'] <= datetime.now(timezone.utc):
            raise Conflict('This Codex prompt is no longer awaiting a decision')
        if digest(row['prompt']) != prompt_digest: raise Conflict('The approval prompt changed')
        questions = options(row['prompt'])
        if set(answers) != {q['id'] for q in questions}: raise Conflict('Answer does not match the native question')
        for q in questions:
            values = answers[q['id']]
            if len(values) != 1 or values[0] not in {x['label'] for x in q['options']}:
                raise Conflict('Select a one-call native approval option')
        c.execute("UPDATE studio_approvals SET state='answered',answer=%s,actor=%s,updated_at=now() WHERE id=%s", (Jsonb(answers), actor, approval_id))
        store.event(c, row['job_id'], 'avatar', 'native_approval_answered',
                    {'approval_id': str(approval_id), 'prompt_sha256': prompt_digest, 'answers': answers})
    return {'ok': True, 'state': 'answered'}
