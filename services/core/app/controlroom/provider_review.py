"""Record a proven local MCP denial without retrying or changing tool permissions."""
import json
from uuid import UUID
from psycopg.types.json import Jsonb
from factory.files import file_hash
from factory.store import Conflict

DENIAL = 'MCP tool call requires approval, but approval policy is never'
CODE = 'mcp_approval_denied'
MESSAGE = 'Запуск HeyGen требует подтверждения.'
HINT = ('Текущий режим подключения запрещает запрашивать подтверждение. '
        'Генерация ведущего не началась. Материалы и голос сохранены; '
        'для продолжения нужно восстановить разрешённый доступ к HeyGen.')


def holds(c, job=None):
    rows=c.execute("""SELECT id,job_id,provider,updated_at FROM provider_calls
        WHERE state='blocked' AND result->>'code'=%s"""+
        (' AND job_id=%s' if job else '')+' ORDER BY updated_at DESC',
        (CODE,job) if job else (CODE,)).fetchall()
    result=[]
    for row in rows:
        approval=c.execute('SELECT id,state FROM studio_approvals WHERE call_id=%s',(row['id'],)).fetchone()
        active=approval and approval['state'] in ('ready','requested','connecting','awaiting_user','answered')
        result.append(dict(row,message=MESSAGE,hint='Откройте запрос Codex и подтвердите одну генерацию ведущего. Голос уже готов.' if active else HINT,
                           approval_id=str(approval['id']) if active else None))
    return result


def error():
    return {'message':MESSAGE,'hint':HINT,'kind':'approval'}


def record_denial(store, job, call_id):
    """Administrative evidence review only. Never resets intent to prepared."""
    job,call_id=str(UUID(str(job))),str(UUID(str(call_id)))
    base=(store.settings.root/job).resolve()
    cache=base/'provider-checkpoints'/call_id
    log=cache/'create-video/process.stdout'
    intent=cache/'generation-intent.json'
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        row=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job,)).fetchone()
        call=c.execute('SELECT * FROM provider_calls WHERE id=%s AND job_id=%s FOR UPDATE',(call_id,job)).fetchone()
        if not row or not call:raise KeyError(job)
        if row['state'] not in ('failed','paused') or c.execute("SELECT 1 FROM stages WHERE job_id=%s AND state='running'",(job,)).fetchone():
            raise Conflict('Review requires a stopped job with no running attempts')
        if call['provider']!='heygen_avatar_iii' or call['external_id'] or call['state'] not in ('uncertain','blocked'):
            raise Conflict('Provider call cannot be classified as an unexecuted denial')
        if (cache/'generation.json').exists():raise Conflict('A generation receipt exists; reconcile it instead')
        for path in (log,intent):
            if not path.resolve().is_relative_to(base):raise Conflict('Evidence path escapes job')
        request=json.loads(intent.read_text())
        if request.get('callbackId')!=call_id:raise Conflict('Intent does not match provider call')
        completed=[]
        for line in log.read_text().splitlines():
            try:event=json.loads(line)
            except ValueError:continue
            item=event.get('item',{})
            if event.get('type')=='item.completed' and item.get('type')=='mcp_tool_call':completed.append(item)
        if len(completed)!=1:raise Conflict('Expected exactly one completed MCP call')
        item=completed[0]
        if item.get('tool')!='create_video_from_avatar' or item.get('status')!='failed' or (item.get('error') or {}).get('message')!=DENIAL or item.get('result'):
            raise Conflict('Evidence does not prove rejection before execution')
        proof={'code':CODE,'request_executed':False,'provider_call_id':call_id,
               'log_sha256':file_hash(log),'intent_sha256':file_hash(intent),
               'reason':MESSAGE+' '+HINT}
        if call['state']=='blocked':
            if (call['result'] or {}).get('review')!=proof:raise Conflict('Recorded evidence changed')
            return proof
        result=dict(call['result'] or {},code=CODE,request_executed=False,review=proof)
        c.execute("UPDATE provider_calls SET state='blocked',result=%s,updated_at=now() WHERE id=%s",(Jsonb(result),call_id))
        store.event(c,job,'avatar','provider_reviewed',proof)
        return proof
