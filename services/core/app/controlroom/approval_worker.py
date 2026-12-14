"""Relay native Codex prompts to the authenticated user; never approve them here."""
import json
import os
import select
import subprocess
import time
from pathlib import Path
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import atomic_json
from factory.providers import find_value
from factory.store import Store, Conflict
from .approval import get, snapshot, options

TOOL = 'create_video_from_avatar'
HOME = '/var/lib/video-factory/codex-primary'


class NativeClient:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=False)
        self.log = (directory / 'events.jsonl').open('x', encoding='utf-8')
        self.err = (directory / 'stderr.log').open('x', encoding='utf-8')
        cmd = ['codex', 'app-server', '--stdio', '-c', 'web_search="disabled"',
               '-c', 'approvals_reviewer="user"', '-c', 'mcp_servers.heygen.required=true',
               '-c', 'mcp_servers.heygen.startup_timeout_sec=60',
               '-c', 'mcp_servers.heygen.enabled_tools=["'+TOOL+'"]',
               '-c', 'mcp_servers.heygen.tools.'+TOOL+'.approval_mode="prompt"']
        for feature in ('shell_tool','unified_exec','apps','browser_use','computer_use','plugins','multi_agent'):
            cmd += ['--disable',feature]
        env = {k:v for k,v in os.environ.items() if k in {'PATH','HOME','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR'}}
        env['CODEX_HOME'] = HOME
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
                                  cwd=directory, env=env)
        self.buffer = b''
        self.sequence = 0

    def send(self, data):
        self.log.write(json.dumps({'direction':'client','data':data},ensure_ascii=False)+'\n');self.log.flush();os.fsync(self.log.fileno())
        self.p.stdin.write((json.dumps(data)+'\n').encode());self.p.stdin.flush()

    def read(self, timeout=1):
        if b'\n' not in self.buffer:
            if not select.select([self.p.stdout],[],[],timeout)[0]:return None
            chunk=os.read(self.p.stdout.fileno(),65536)
            if not chunk:raise RuntimeError('Native Codex connection closed')
            self.buffer+=chunk
        if b'\n' not in self.buffer:return None
        line,self.buffer=self.buffer.split(b'\n',1)
        data=json.loads(line)
        self.log.write(json.dumps({'direction':'server','data':data},ensure_ascii=False)+'\n');self.log.flush()
        return data

    def rpc(self, method, params, timeout=90):
        self.sequence+=1;rid='client-'+str(self.sequence)
        self.send({'id':rid,'method':method,'params':params})
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            msg=self.read()
            if not msg:continue
            if msg.get('id')==rid:
                if msg.get('error'):raise RuntimeError('Native Codex rejected '+method)
                return msg['result']
            if 'id' in msg and 'method' in msg:raise RuntimeError('Unexpected native request before generation')
        raise TimeoutError('Native Codex response timed out')

    def close(self):
        self.p.terminate()
        try:self.p.wait(timeout=5)
        except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
        self.log.close();self.err.close()


def bind_prompt(message, started, thread_id, request):
    params=message['params']
    if message['method']=='mcpServer/elicitation/request':
        meta=params.get('_meta') or {}
        matching=[item for item in started.values() if item.get('server')=='heygen'
                  and item.get('tool')==TOOL and item.get('arguments')==request]
        if (params.get('threadId')!=thread_id or params.get('serverName')!='heygen'
                or params.get('mode')!='form' or meta.get('codex_approval_kind')!='mcp_tool_call'
                or meta.get('tool_params')!=request or len(started)!=1 or len(matching)!=1
                or params.get('requestedSchema')!={'type':'object','properties':{}}):
            raise Conflict('Native elicitation does not match the saved HeyGen request')
        # The native form's accept/decline actions apply to this call only.
        # Never send the optional persist metadata, even if Codex offers it.
        result={'protocol':'elicitation','native':params,'itemId':matching[0]['id'],
                'questions':[{'id':'permission','header':'HeyGen','question':params['message'],
                  'options':[{'label':'Approve once','description':'Разрешить только этот вызов'},
                             {'label':'Decline','description':'Не запускать генерацию'}]}]}
        result['questions']=options(result)
        return result
    item=started.get(params.get('itemId'))
    if (message['method']!='item/tool/requestUserInput' or params.get('threadId')!=thread_id
            or not item or item.get('server')!='heygen' or item.get('tool')!=TOOL
            or item.get('arguments')!=request):
        raise Conflict('Native approval does not match the saved HeyGen request')
    return dict(params,questions=options(params))


def native_answer(prompt, values):
    if prompt.get('protocol')=='elicitation':
        approved=values=={'permission':['Approve once']}
        if not approved and values!={'permission':['Decline']}:
            raise Conflict('Unsupported native elicitation answer')
        return {'action':'accept' if approved else 'decline','content':{} if approved else None}
    return {'answers':{k:{'answers':v} for k,v in values.items()}}


def settle(store, row, generated, cache):
    video_id=find_value(generated,['video_id','videoId','id'])
    if not isinstance(video_id,str) or not video_id:raise Conflict('Native result has no video ID')
    receipt=cache/'generation.json'
    if receipt.exists():raise Conflict('Generation receipt already exists; reconcile it')
    atomic_json(receipt,generated)
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(row['job_id'],)).fetchone()
        call=c.execute('SELECT * FROM provider_calls WHERE id=%s FOR UPDATE',(row['call_id'],)).fetchone()
        if call['state']!='uncertain' or call['external_id']:raise Conflict('Unexpected provider state after native approval')
        c.execute("UPDATE provider_calls SET external_id=%s,result=%s,updated_at=now() WHERE id=%s",
                  (video_id,Jsonb(dict(call['result'] or {},checkpoint=str(cache.relative_to(store.settings.root/str(row['job_id']))),human_approval_id=str(row['id']))),row['call_id']))
        c.execute("UPDATE studio_approvals SET state='completed',video_id=%s,updated_at=now() WHERE id=%s",(video_id,row['id']))
        store.event(c,row['job_id'],'avatar','native_approval_completed',{'approval_id':str(row['id']),'video_id':video_id})
        # User requested completion. Resume only the failed avatar of this exact job.
        failed=c.execute("SELECT key FROM stages WHERE job_id=%s AND state='failed'",(row['job_id'],)).fetchall()
        if job['state']=='failed' and [x['key'] for x in failed]==['avatar']:
            c.execute("UPDATE stages SET state='pending',attempts=0,error=NULL,retry_at=NULL WHERE job_id=%s AND key='avatar'",(row['job_id'],))
            c.execute("UPDATE jobs SET state='queued',error=NULL,updated_at=now() WHERE id=%s",(row['job_id'],))
            store.event(c,row['job_id'],'avatar','retry',{'reason':'Native one-call approval received; resume using existing receipt','approval_id':str(row['id'])})


def run_one(store, row):
    # This worker is entered only after the authenticated user's Start POST.
    if not row['actor'] or snapshot(store,row['job_id'],row['call_id'])!=row['snapshot']:
        raise Conflict('No matching user request or preserved materials changed')
    cache=store.settings.root/str(row['job_id'])/'provider-checkpoints'/str(row['call_id'])
    directory=cache/'native-approval'/str(row['id'])
    client=NativeClient(directory)
    request=row['snapshot']['request'];started={};prompt=None;answered=False;completed=[]
    try:
        client.rpc('initialize',{'clientInfo':{'name':'video_factory_human_approval','title':'Цех: подтверждение HeyGen','version':'9.1.0'},'capabilities':{'experimentalApi':True}})
        client.send({'method':'initialized','params':{}})
        requirements=client.rpc('configRequirements/read',{})
        # Do not relax or reinterpret an administrator's approval restrictions.
        if (requirements.get('requirements') or {}).get('allowedApprovalPolicies'):
            raise Conflict('Administrator approval requirements need an administrator review')
        result=client.rpc('thread/start',{'model':'gpt-5.6-terra','cwd':str(directory),'ephemeral':True,
                 'approvalPolicy':'on-request','sandbox':'read-only',
                 'config':{'model_reasoning_effort':'low'},
                 'developerInstructions':'Discover the specified MCP tool using tool search if necessary, then call it exactly once. No other operations are authorized. Never retry.'})
        if result.get('approvalPolicy')!='on-request' or result.get('approvalsReviewer')!='user' or result.get('sandbox',{}).get('type')!='readOnly':
            raise Conflict('Native runtime did not preserve interactive user review and read-only sandbox')
        thread_id=result['thread']['id']
        inventory=client.rpc('mcpServerStatus/list',{'threadId':thread_id})
        server=next((s for s in inventory.get('data',[]) if s.get('name')=='heygen'),{})
        if server.get('runtimeStatus')!='connected' or set(server.get('tools',{}))!={TOOL}:
            raise Conflict('The native HeyGen tool is not available with the expected scope')
        client.rpc('turn/start',{'threadId':thread_id,'input':[{'type':'text','text':'Discover mcp__heygen__'+TOOL+' using tool search if needed, then call it exactly once with this exact JSON. Wait for the human to answer the native permission prompt. Never retry. No tools other than discovery and this exact HeyGen call are authorized. Return done after the tool returns. Arguments: '+json.dumps(request)}],'effort':'low'})
        deadline=time.monotonic()+3600
        while time.monotonic()<deadline:
            msg=client.read(.5)
            if msg:
                method=msg.get('method');params=msg.get('params',{})
                if method=='item/started' and params.get('item',{}).get('type')=='mcpToolCall':
                    item=params['item'];started[item['id']]=item
                    if len(started)!=1 or item.get('tool')!=TOOL or item.get('arguments')!=request:
                        raise Conflict('Unexpected MCP call; no approval may be sent')
                elif 'id' in msg and method:
                    if prompt is not None:raise Conflict('A second approval request is not allowed')
                    prompt=bind_prompt(msg,started,thread_id,request)
                    with store.tx() as c:
                        c.execute("UPDATE studio_approvals SET state='awaiting_user',prompt=%s,expires_at=now()+interval '50 minutes',updated_at=now() WHERE id=%s AND state='connecting'",(Jsonb(prompt),row['id']))
                    request_id=msg['id']
                elif method=='item/completed' and params.get('item',{}).get('type')=='mcpToolCall':
                    item=params['item'];completed.append(item)
                    if not answered or len(completed)!=1:raise Conflict('Native completion has no unique human decision')
                    if item.get('id') not in started or item.get('server')!='heygen' or item.get('tool')!=TOOL or item.get('arguments')!=request:
                        raise Conflict('Completed tool differs from the human-approved request')
                    if item.get('status')!='completed' or item.get('error') or not item.get('result'):
                        raise Conflict('Native tool did not return a successful receipt; inspect protected log')
                    value=item['result']
                    if value.get('isError'):raise Conflict('HeyGen returned an error')
                    generated=value.get('structuredContent') or value.get('structured_content')
                    if not generated:
                        for block in value.get('content',[]):
                            if block.get('type')=='text':
                                try:generated=json.loads(block['text']);break
                                except ValueError:pass
                    if not generated:raise Conflict('Native result is not structured JSON')
                    settle(store,row,generated,cache);return
                elif method=='turn/completed':raise Conflict('Native turn ended without a generation receipt')
            if prompt is not None and not answered:
                current=get(store,row['id'])
                if current['state']=='answered':
                    choices=options(prompt);values=current['answer']
                    approved=all(next(o['approves'] for o in q['options'] if o['label']==values[q['id']][0]) for q in choices)
                    if not approved:
                        client.send({'id':request_id,'result':native_answer(prompt,values)})
                        with store.tx() as c:c.execute("UPDATE studio_approvals SET state='declined',updated_at=now() WHERE id=%s",(row['id'],))
                        return
                    if snapshot(store,row['job_id'],row['call_id'])!=row['snapshot']:raise Conflict('Materials changed while the user reviewed the prompt')
                    with store.tx() as c:
                        updated=c.execute("UPDATE provider_calls SET state='uncertain',updated_at=now() WHERE id=%s AND state='blocked' AND external_id IS NULL RETURNING id",(row['call_id'],)).fetchone()
                        if not updated:raise Conflict('Provider intent changed before the human decision')
                        c.execute("UPDATE studio_approvals SET state='sending',updated_at=now() WHERE id=%s AND state='answered'",(row['id'],))
                        store.event(c,row['job_id'],'avatar','native_approval_forwarded',{'approval_id':str(row['id']),'request_sha256':digest(request)})
                    # This is the user's exact answer. No default, timeout or model approval.
                    client.send({'id':request_id,'result':native_answer(prompt,values)})
                    answered=True;deadline=time.monotonic()+300
        raise TimeoutError('Native approval expired; no automatic retry')
    finally:client.close()


def main():
    store=Store()
    # A restart must never resubmit a possibly dispatched generation.
    with store.tx() as c:
        c.execute("UPDATE studio_approvals SET state='error',error='Соединение подтверждения прервалось. Нужна сверка; повтор автоматически не отправляется.',updated_at=now() WHERE state IN ('connecting','awaiting_user','answered','sending')")
    while True:
        with store.tx() as c:
            row=c.execute("SELECT * FROM studio_approvals WHERE state='requested' ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
            if row:c.execute("UPDATE studio_approvals SET state='connecting',updated_at=now() WHERE id=%s",(row['id'],))
        if not row:time.sleep(1);continue
        try:run_one(store,row)
        except Exception as exc:
            # Detailed errors belong to the private server journal, not signed URLs in UI.
            print(type(exc).__name__+': '+str(exc),flush=True)
            with store.tx() as c:
                c.execute("UPDATE studio_approvals SET state='error',error='Запрос остановлен. Материалы сохранены; требуется сверка журнала подтверждения.',updated_at=now() WHERE id=%s AND state<>'completed'",(row['id'],))


if __name__=='__main__':main()
