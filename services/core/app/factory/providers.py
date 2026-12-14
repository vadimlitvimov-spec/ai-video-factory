"""Preserve existing Windows speech bridge and server HeyGen MCP/OAuth routes."""
import json,os,re,shutil,urllib.request,uuid
from pathlib import Path
from psycopg.types.json import Jsonb
from .contracts import digest
from .files import artifact,atomic_json,file_hash,verified
from .process import run
from .production import source_input,replay_file,copy_ref,require_gate


class WaitingExternal(RuntimeError):
    category='external'


class ReadOnlyProviderFailure(RuntimeError):
    category='transient'


DEFAULT_VOICE_ID='demo_voice_01'


def voice_payload(text,settings):
    voice_id=settings['voice_id']
    if not isinstance(voice_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',voice_id):
        raise ValueError('Некорректный ID голоса ElevenLabs')
    # Preserve the exact legacy payload/hash for the accepted default voice.
    return {'text':text,'voice_id':voice_id,'model_id':settings['model_id'],'output_format':'mp3_44100_128',
            'voice_settings':settings['settings'],'contract_version':2 if voice_id==DEFAULT_VOICE_ID else 3}


def check_gate(base,inputs):
    gate=inputs['prevoice']
    for ref in gate['artifacts']:verified(base,ref)
    folder=(base/gate['gate_directory']).resolve()
    if not folder.is_relative_to(base.resolve()):raise ValueError('Gate path escapes job')
    require_gate(folder)
    review=json.loads((folder/'planning/editorial-review.json').read_text())
    for ref in review['reviewed_derived_assets']:verified(base,ref)
    return verified(base,gate['narration']).read_text().strip()


def voice(store,claim,base,directory,inputs,cancel):
    text=check_gate(base,inputs);src=source_input(inputs);settings=claim['manifest']['profile']['voice']
    if src['replay']:
        ref=replay_file(claim,'assets/narration.mp3',directory/'narration.mp3',base)
        return {'audio':ref,'artifacts':[ref],'reused':True,'new_paid_generations':0,'speed':1.0},{}
    if not 1<=len(text)<=2000:raise ValueError('Voice text must fit existing bridge 1..2000 characters')
    payload=voice_payload(text,settings)
    ih=digest(payload)
    # Queue creation and provider dispatch are one transaction: a restart cannot enqueue a second take.
    with store.tx() as c:
        stage=store.require_lease(c,claim['token'])
        call=c.execute("SELECT * FROM provider_calls WHERE job_id=%s AND provider='elevenlabs_bridge' AND input_hash=%s FOR UPDATE",(claim['job_id'],ih)).fetchone()
        if call is None:
            bridge=c.execute('''INSERT INTO voice_bridge.jobs(id,input_hash,payload) VALUES(%s,%s,%s)
              ON CONFLICT(input_hash) DO UPDATE SET input_hash=EXCLUDED.input_hash RETURNING *''',(uuid.uuid4(),ih,Jsonb(payload))).fetchone()
            call=c.execute("""INSERT INTO provider_calls(id,job_id,provider,input_hash,state,external_id)
              VALUES(%s,%s,'elevenlabs_bridge',%s,'submitted',%s) RETURNING *""",(uuid.uuid4(),claim['job_id'],ih,str(bridge['id']))).fetchone()
        bridge=c.execute('SELECT * FROM voice_bridge.jobs WHERE id=%s',(call['external_id'],)).fetchone()
    if bridge['state']=='needs_review':
        if bridge.get('error_code') in {'invalid_voice_id','voice_unavailable','voice_check_failed','unsupported_speech_payload'}:
            raise ValueError('Выбранный голос ElevenLabs недоступен или не прошёл проверку. Озвучка не отправлялась; проверьте ID и доступ к голосу.')
        raise ValueError('Speech provider result is uncertain; reconcile existing request, never regenerate')
    if bridge['state']!='succeeded':raise WaitingExternal('Waiting for existing Windows voice worker: '+str(bridge['id']))
    result=bridge['result'];path=Path(result['path']) if 'path' in result else Path('/srv/video-factory/projects/voice-bridge')/str(bridge['id'])/'audio.mp3'
    if not path.is_relative_to(Path('/srv/video-factory/projects/voice-bridge')) or file_hash(path)!=result['sha256']:raise ValueError('Voice bridge artifact mismatch')
    shutil.copyfile(path,directory/'narration.mp3');ref=artifact(base,directory/'narration.mp3')
    if call['state']!='succeeded':store.provider_result(call['id'],str(bridge['id']),{'audio':ref,'provider_request_id':result.get('provider_request_id')})
    return {'audio':ref,'artifacts':[ref],'reused':False,'provider_call_id':str(call['id']),'speed':1.0},{}


def extract_tool_response(events,tool):
    calls=[]
    for line in events.splitlines():
        try:event=json.loads(line)
        except ValueError:continue
        item=event.get('item',{})
        if event.get('type')=='item.completed' and item.get('type')=='mcp_tool_call' and item.get('tool')==tool:
            calls.append(item)
    if len(calls)!=1:raise ValueError('Expected one recorded HeyGen tool call; reconcile protected log')
    item=calls[0]
    if item.get('error') or item.get('status')=='failed':raise ValueError('HeyGen MCP call failed; inspect protected log')
    result=item.get('result',{})
    if result.get('isError'):raise ValueError('HeyGen returned an error')
    if result.get('structuredContent'):return result['structuredContent']
    for block in result.get('content',[]):
        if block.get('type')=='text':
            try:return json.loads(block['text'])
            except ValueError:continue
    raise ValueError('HeyGen response is not structured JSON')


def mcp_call(tool,args,directory,cancel):
    """One narrowly allowed MCP method; no shell/browser/provider credential extraction."""
    directory.mkdir(parents=True,exist_ok=True)
    prompt='Execute exactly ONE call to the HeyGen MCP tool '+tool+' with exactly this JSON. Do not retry or make any other call. You must invoke the tool; a text-only done is not a result. Return only done after the tool returns. Arguments: '+json.dumps(args,ensure_ascii=False)
    cmd=['codex','exec','--ignore-rules','--ephemeral','--skip-git-repo-check','--sandbox','read-only','--model','gpt-5.6-terra',
         '-c','model_reasoning_effort="low"','-c','web_search="disabled"','-c','mcp_servers.heygen.enabled_tools='+json.dumps([tool]),
         '-c','mcp_servers.heygen.required=true','-c','mcp_servers.heygen.startup_timeout_sec=60',
         '--disable','shell_tool','--disable','unified_exec','--disable','apps','--disable','browser_use','--disable','computer_use',
         '--disable','plugins','--disable','multi_agent','--json','-']
    env={k:v for k,v in os.environ.items() if k in {'PATH','HOME','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR'}}
    env['CODEX_HOME']='/var/lib/video-factory/codex-primary'
    readonly=tool in {'get_asset','get_video'}
    for attempt in range(3 if readonly else 1):
        folder=directory/f'read-{attempt+1}' if readonly else directory
        folder.mkdir(parents=True,exist_ok=True)
        try:
            code,out,err=run(cmd,folder,300,cancel,stdin=prompt,env=env)
            if code:raise ValueError('HeyGen MCP executor failed; reconcile existing request from protected log')
            return extract_tool_response(out,tool)
        except (ValueError,TimeoutError,ConnectionError):
            if not readonly or cancel.is_set():raise
            # Repeating these two reads cannot submit or pay for a generation.
            # Keep each protected log, and let the existing bounded transient policy
            # handle a persistent read failure. Never retry a mutating tool here.
            if attempt==2:raise ReadOnlyProviderFailure('HeyGen read-only '+tool+' failed; existing generation retained') from None


def find_value(data,keys):
    if isinstance(data,dict):
        for key in keys:
            if key in data and data[key] is not None:return data[key]
        for value in data.values():
            found=find_value(value,keys)
            if found is not None:return found
    return None


def ready_audio_asset(data, asset_id):
    """GET /assets returns finalized metadata and URL, not always a status field."""
    state = find_value(data, ['status'])
    if state in ('pending','processing','queued','uploading'):
        return False
    if state not in (None,'ready','completed'):
        raise ValueError('HeyGen audio asset has an unexpected or failed state')
    if find_value(data, ['id','asset_id','assetId']) != asset_id or find_value(data, ['type']) != 'audio':
        raise ValueError('HeyGen finalized asset identity/type differs from the uploaded voice')
    url = find_value(data, ['url','asset_url','assetUrl'])
    if not isinstance(url, str) or not url.startswith('https://'):
        raise ValueError('HeyGen finalized audio asset has no HTTPS URL')
    return True


def avatar(store,claim,base,directory,inputs,cancel):
    check_gate(base,inputs);src=source_input(inputs)
    if src['replay']:
        ref=replay_file(claim,'assets/avatar-iii.mp4',directory/'avatar-iii.mp4',base)
        return {'video':ref,'artifacts':[ref],'reused':True,'new_paid_generations':0,'engine':'avatar_iii'},{}
    voice=verified(base,inputs['voice']['audio']);cfg=claim['manifest']['profile']['avatar']
    ih=digest({'audio_sha256':file_hash(voice),'avatar':cfg,'aspectRatio':'9:16','resolution':'1080p'})
    call=store.provider_intent(claim['token'],'heygen_avatar_iii',ih)
    cache=base/'provider-checkpoints'/str(call['id']);cache.mkdir(parents=True,exist_ok=True)
    receipt=cache/'generation.json'
    if call['state']=='succeeded':
        ref=copy_ref(base,call['result']['video'],directory/'avatar-iii.mp4')
        return {'video':ref,'artifacts':[ref],'reused':True,'engine':'avatar_iii'},{}
    if call['state']=='prepared':
        # Upload is not a video-generation charge. Save each successful response before proceeding.
        upload_file=cache/'upload-private.json'
        if upload_file.exists():upload=json.loads(upload_file.read_text())
        else:
            upload=mcp_call('create_asset_upload',{'filename':'narration.mp3','contentType':'audio/mpeg','sizeBytes':voice.stat().st_size,'checksumSha256':file_hash(voice)},cache/'create-upload',cancel)
            atomic_json(upload_file,upload)
        asset_id=find_value(upload,['asset_id','assetId']);url=find_value(upload,['upload_url','uploadUrl']);headers=find_value(upload,['upload_headers','uploadHeaders']) or {}
        if not asset_id or not url:raise ValueError('HeyGen upload metadata missing')
        if not (cache/'upload-completed.json').exists():
            request=urllib.request.Request(url,data=voice.read_bytes(),headers=headers,method='PUT')
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self,*args,**kwargs):return None
            with urllib.request.build_opener(NoRedirect()).open(request,timeout=120) as response:
                if response.status!=200:raise ValueError('HeyGen signed upload failed')
            completed=mcp_call('complete_asset_upload',{'assetId':asset_id,'checksumSha256':file_hash(voice)},cache/'complete-upload',cancel)
            atomic_json(cache/'upload-completed.json',completed)
        status=mcp_call('get_asset',{'assetId':asset_id},directory/'asset-status',cancel)
        if not ready_audio_asset(status,asset_id):raise WaitingExternal('Waiting for HeyGen audio asset ingestion')
        request={'avatarId':cfg['look_id'],'audioAssetId':asset_id,'engine':{'type':'avatar_iii'},'aspectRatio':'9:16','resolution':'1080p','outputFormat':'mp4','callbackId':str(call['id']),'title':'Factory '+str(claim['job_id'])}
        atomic_json(cache/'generation-intent.json',request)
        store.provider_dispatch(claim['token'],call['id'])
        try:
            generated=mcp_call('create_video_from_avatar',request,cache/'create-video',cancel)
            atomic_json(receipt,generated)
        except Exception:
            store.provider_result(call['id'],None,{'checkpoint':str(cache.relative_to(base))},uncertain=True)
            raise
    if not receipt.exists():raise ValueError('HeyGen generation already dispatched with uncertain result; reconcile callback ID '+str(call['id'])+' before proceeding')
    generated=json.loads(receipt.read_text());video_id=find_value(generated,['video_id','videoId','id'])
    if not video_id:raise ValueError('HeyGen generation receipt has no video ID')
    # Persist the external ID even during processing, without authorizing another submission.
    store.provider_result(call['id'],video_id,{'checkpoint':str(cache.relative_to(base))},uncertain=True)
    state=mcp_call('get_video',{'videoId':video_id},directory/'video-status',cancel)
    status=find_value(state,['status'])
    if status=='failed':raise ValueError('HeyGen generation failed; retained external ID '+str(video_id))
    if status!='completed':raise WaitingExternal('Waiting for HeyGen video '+str(video_id))
    url=find_value(state,['video_url','videoUrl','url'])
    if not url or not url.startswith('https://'):raise ValueError('HeyGen completed video URL missing')
    output=cache/'avatar-iii.mp4';partial=cache/'avatar.partial.mp4'
    with urllib.request.urlopen(url,timeout=120) as response,partial.open('wb') as handle:shutil.copyfileobj(response,handle)
    partial.replace(output);ref=artifact(base,output)
    store.provider_result(call['id'],video_id,{'video':ref})
    local=copy_ref(base,ref,directory/'avatar-iii.mp4')
    return {'video':local,'artifacts':[local],'provider_call_id':str(call['id']),'engine':'avatar_iii','reused':False},{}
