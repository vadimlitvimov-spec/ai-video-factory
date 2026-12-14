"""Actual PostgreSQL + HTTP tests, isolated from production and paid providers."""
import concurrent.futures
import dataclasses
import json
import tempfile
import subprocess
import unittest
import uuid
import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient
from factory.config import Settings
from factory.files import artifact, atomic_json
from factory.graph import code_revision
from factory.store import Store, Conflict
from controlroom.api import create_app, Action, Expense
from controlroom.auth import issue_ticket
from controlroom.service import Studio
from controlroom.provider_review import DENIAL, record_denial

ROOT=Path(os.environ.get('FACTORY_TEST_ROOT','/opt/video-factory'))

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='stage9-test-')
        self.settings=dataclasses.replace(Settings(),schema='stage9_test_'+uuid.uuid4().hex[:12],root=Path(self.temp.name))
        self.store=Store(self.settings);self.store.migrate(ROOT/'infra/production.sql');self.store.migrate(ROOT/'infra/controlroom.sql')
        self.studio=Studio(self.store);self.client=TestClient(create_app(self.studio))
        self.profile=json.loads(self.settings.profile.read_text())
        self.origin={'Origin':'http://testserver'}
        self.login()

    def tearDown(self):
        self.client.close()
        self.assertTrue(self.settings.schema.startswith('stage9_test_'))
        with psycopg.connect(self.settings.dsn) as c:c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.settings.schema)))
        self.temp.cleanup()

    def login(self):
        response=self.client.post('/api/login',json={'ticket':issue_ticket(self.store)},headers=self.origin)
        self.assertEqual(response.status_code,200)
        self.headers=dict(self.origin,**{'X-CSRF-Token':self.client.cookies['factory_csrf']})

    def job(self):
        return self.store.enqueue([{'donor_url':'https://youtu.be/7cBexZWBfOo'}],str(uuid.uuid4()),self.profile)['job_ids'][0]

    def act(self,job,action,**extra):
        return Action(request_key=uuid.uuid4(),revision=self.studio.detail(job)['revision'],action=action,**extra)

    def test_public_shell_and_secret_boundaries(self):
        client=TestClient(create_app(self.studio))
        for path in ['/api/jobs','/api/costs','/api/catalog','/api/system']:
            self.assertEqual(client.get(path).status_code,401)
        for path in ['/','/assets/app.js','/assets/styles.css']:
            r=client.get(path);self.assertEqual(r.status_code,200);self.assertIn("script-src 'self'",r.headers['content-security-policy'])
            self.assertNotIn('control-plane.token',r.text)
        self.assertEqual(client.get('/assets/auth.py').status_code,404)
        self.assertEqual(client.get('/health',headers={'Host':'evil.test'}).status_code,400)

    def test_ticket_single_use_expiry_and_cookie_flags(self):
        ticket=issue_ticket(self.store)
        r=self.client.post('/api/login',json={'ticket':ticket},headers=self.origin)
        self.assertEqual(r.status_code,200)
        self.assertIn('HttpOnly',r.headers['set-cookie']);self.assertIn('SameSite=strict',r.headers['set-cookie'])
        self.assertEqual(self.client.post('/api/login',json={'ticket':ticket},headers=self.origin).status_code,401)
        expired=issue_ticket(self.store)
        with self.store.tx() as c:c.execute("UPDATE studio_tickets SET expires_at=now()-interval '1 second'")
        self.assertEqual(self.client.post('/api/login',json={'ticket':expired},headers=self.origin).status_code,401)

    def test_csrf_cross_origin_and_logout(self):
        body={'request_key':str(uuid.uuid4()),'donors':[{'donor_url':'https://youtu.be/7cBexZWBfOo'}]}
        self.assertEqual(self.client.post('/api/jobs',json=body).status_code,403)
        self.assertEqual(self.client.post('/api/jobs',json=body,headers={'Origin':'https://evil.test','X-CSRF-Token':self.headers['X-CSRF-Token']}).status_code,403)
        self.assertEqual(self.client.post('/api/logout',json={},headers=self.headers).status_code,200)
        self.assertEqual(self.client.get('/api/jobs').status_code,401)

    def source_file(self,color='blue'):
        path=self.settings.root/(color+'.mp4')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
            f'color=c={color}:size=108x192:rate=10:duration=0.3','-f','lavfi','-i',
            'sine=frequency=440:duration=0.3','-c:v','libx264','-pix_fmt','yuv420p',
            '-c:a','aac','-shortest','-y',str(path)],check=True,timeout=20)
        return path.read_bytes()

    def test_upload_original_is_validated_immutable_and_repeatable(self):
        job=self.job();self.studio.action(job,self.act(job,'pause'))
        body=self.source_file();url='/api/jobs/'+job+'/source'
        self.assertEqual(self.client.put(url,content=body).status_code,403)
        first=self.client.put(url,content=body,headers=self.headers)
        self.assertEqual(first.status_code,200,first.text)
        self.assertFalse(first.json()['reused'])
        again=self.client.put(url,content=body,headers=self.headers)
        self.assertEqual(again.status_code,200,again.text);self.assertTrue(again.json()['reused'])
        other=self.client.put(url,content=self.source_file('red'),headers=self.headers)
        self.assertEqual(other.status_code,409)
        source=self.store.source('7cBexZWBfOo')
        self.assertEqual(Path(source['path']).read_bytes(),body)
        self.assertEqual(self.store.get(job)['state'],'paused')
        self.assertEqual(sum(e['type']=='source_attached' for e in self.store.events(job)),1)
        self.assertEqual(list((self.settings.root/'.uploads').iterdir()),[])
        with self.store.tx() as c:self.assertEqual(c.execute('SELECT count(*) n FROM provider_calls').fetchone()['n'],0)

    def test_upload_rejects_running_bad_and_oversized_sources(self):
        job=self.job();url='/api/jobs/'+job+'/source'
        self.assertEqual(self.client.put(url,content=b'not mp4 file',headers=self.headers).status_code,409)
        self.studio.action(job,self.act(job,'pause'))
        self.assertEqual(self.client.put(url,content=b'not mp4 file!',headers=self.headers).status_code,422)
        headers=dict(self.headers,**{'Content-Length':str(1024**3+1)})
        self.assertEqual(self.client.put(url,content=b'oversized',headers=headers).status_code,413)
        self.assertIsNone(self.store.source('7cBexZWBfOo'))
        self.assertEqual(list((self.settings.root/'.uploads').iterdir()),[])

    def test_intake_validation_and_atomic_idempotency(self):
        body={'request_key':str(uuid.uuid4()),'donors':[{'donor_url':'https://youtu.be/7cBexZWBfOo','notes':'<img src=x onerror=alert(1)>'}]}
        a=self.client.post('/api/jobs',json=body,headers=self.headers);b=self.client.post('/api/jobs',json=body,headers=self.headers)
        self.assertEqual(a.status_code,201,a.text);self.assertEqual(a.json()['job_ids'],b.json()['job_ids'])
        detail=self.client.get('/api/jobs/'+a.json()['job_ids'][0]).json()
        self.assertEqual(detail['progress'],{'done':0,'total':19})
        self.assertEqual([(s['key'],s['title']) for s in detail['stages'] if s['key'].startswith('critic_')],
                         [('critic_content','Проверка смысла и речи'),('critic_visual','Проверка картинки и монтажа')])
        script_stages=[s for s in detail['stages'] if s['group']=='script']
        self.assertEqual([(s['key'],s['title'],s['producer_protocol']) for s in script_stages],
                         [('script','Создание ролика','chat-producer-v1')])
        self.assertEqual([s['key'] for s in detail['stages'] if s['group']=='edit'],['direction','handoff'])
        self.assertNotIn('editorial',{s['key'] for s in detail['stages']})
        self.assertEqual([s['key'] for s in detail['stages'] if s['group']=='visuals'],
                         ['crops','visuals','visual_review','prevoice'])
        body['donors'].append({'donor_url':'https://evil.test/a'})
        self.assertEqual(self.client.post('/api/jobs',json=body,headers=self.headers).status_code,422)
        self.assertEqual(len(self.store.listing()),1)
        body={'request_key':str(uuid.uuid4()),'donors':[{'donor_url':'https://youtu.be/7cBexZWBfOo','accepted_replay':'zhilnikov-v2'}]}
        self.assertEqual(self.client.post('/api/jobs',json=body,headers=self.headers).status_code,422)

    def test_pause_resume_same_key_and_stale_tab(self):
        job=self.job();body=self.act(job,'pause')
        first=self.studio.action(job,body)
        self.assertEqual(first,self.studio.action(job,body));self.assertEqual(self.store.get(job)['state'],'paused')
        stale=Action(request_key=uuid.uuid4(),revision=0,action='resume')
        with self.assertRaises(Conflict):self.studio.action(job,stale)
        self.studio.action(job,self.act(job,'resume'));self.assertEqual(self.store.get(job)['state'],'queued')

    def test_concurrent_double_click_single_transaction(self):
        job=self.job();body=self.act(job,'pause')
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.studio.action(job,body),range(4)))
        self.assertTrue(all(r==results[0] for r in results))
        self.assertEqual(sum(e['type']=='pause' for e in self.store.events(job)),1)

    def test_idempotency_key_cannot_change_action(self):
        job=self.job();a=self.act(job,'pause');self.studio.action(job,a)
        changed=a.model_copy(update={'action':'cancel'})
        with self.assertRaises(Conflict):self.studio.action(job,changed)
        self.assertEqual(self.store.get(job)['state'],'paused')

    def test_historical_retry_rejected_pause_still_available(self):
        job=self.job()
        with self.store.tx() as c:c.execute("UPDATE jobs SET manifest=jsonb_set(manifest,'{executor_sha256}','\"old\"') WHERE id=%s",(job,))
        self.studio.action(job,self.act(job,'pause'))
        with self.assertRaises(Conflict):self.studio.action(job,self.act(job,'resume'))
        self.assertFalse(self.studio.detail(job)['compatible'])

    def test_rerun_invalidates_descendants_preserves_events(self):
        job=self.job();self.studio.action(job,self.act(job,'pause'))
        with self.store.tx() as c:c.execute("UPDATE stages SET state='succeeded' WHERE job_id=%s AND key IN ('acquire','inspect','audit')",(job,))
        result=self.studio.action(job,self.act(job,'rerun',stage='audit',reason='Уточнить продукт по исходному кадру'))
        self.assertIn('delivery',result['invalidated']);self.assertNotIn('acquire',result['invalidated'])
        self.assertEqual(next(s for s in self.store.get(job)['stages'] if s['key']=='acquire')['state'],'succeeded')

    def test_running_rerun_requires_pause(self):
        job=self.job()
        with self.assertRaises(Conflict):self.studio.action(job,self.act(job,'rerun',stage='script',reason='Правка'))

    def completed_version(self,job):
        base=self.settings.root/job;base.mkdir(exist_ok=True)
        video=base/(uuid.uuid4().hex+'.mp4');video.write_bytes(b'0123456789'*100)
        result=base/(uuid.uuid4().hex+'.json');atomic_json(result,{'video':artifact(base,video)})
        with self.store.tx() as c:
            self.store.event(c,job,'delivery','succeeded',{'output':artifact(base,result)})
            c.execute("UPDATE jobs SET state='completed' WHERE id=%s",(job,))
        return self.studio.detail(job)['versions'][0],video

    def test_version_history_survives_rerun_and_range_download(self):
        job=self.job();v,video=self.completed_version(job)
        r=self.client.get(v['url'],headers={'Range':'bytes=0-9'});self.assertEqual(r.status_code,206);self.assertEqual(r.content,b'0123456789')
        self.assertIn('attachment',self.client.get(v['download_url']).headers['content-disposition'])
        self.studio.action(job,self.act(job,'rerun',stage='render',reason='Проверка повторной сборки'))
        self.assertEqual(self.client.get(v['url']).status_code,200)
        v2,_=self.completed_version(job);self.assertEqual(len(self.studio.detail(job)['versions']),2);self.assertNotEqual(v2['id'],v['id'])

    def test_media_hash_tamper_unknown_and_cross_job(self):
        job=self.job();v,video=self.completed_version(job)
        other=self.job();self.assertEqual(self.client.get(v['url'].replace(job,other)).status_code,404)
        video.write_bytes(b'changed')
        self.assertEqual(self.client.get(v['url']).status_code,422)
        self.assertEqual(self.client.get('/api/jobs/'+str(uuid.uuid4())).status_code,404)

    def test_expense_precision_currency_and_retry(self):
        job=self.job();body=Expense(request_key=uuid.uuid4(),job_id=job,provider='elevenlabs_bridge',amount=Decimal('1.2345'),currency='USD',note='Подтверждённое списание теста')
        a=self.studio.add_expense(body);self.assertEqual(a,self.studio.add_expense(body))
        data=self.studio.detail(job)['costs'];self.assertEqual(data['totals']['USD'],Decimal('1.2345'));self.assertEqual(len(data['entries']),1)
        with self.assertRaises(Conflict):self.studio.add_expense(body.model_copy(update={'amount':Decimal('2')}))

    def test_unpriced_is_unknown_not_zero(self):
        job=self.job()
        with self.store.tx() as c:c.execute("INSERT INTO provider_calls(id,job_id,provider,input_hash,state) VALUES(%s,%s,'heygen_avatar_iii','fixture','submitted')",(uuid.uuid4(),job))
        data=self.studio.detail(job)['costs'];self.assertEqual(data['totals'],{});self.assertEqual(data['unpriced_generations'],1)

    def test_search_filter_pagination_and_error_projection(self):
        job=self.job();self.studio.action(job,self.act(job,'pause'));other=self.job()
        page=self.studio.listing(state='paused');self.assertEqual(page['total'],1);self.assertEqual(page['items'][0]['id'],job)
        self.assertEqual(self.studio.listing(query='7cBexZWBfOo',limit=1,offset=1)['total'],2)
        with self.store.tx() as c:c.execute("UPDATE jobs SET state='failed',error='HeyGen uncertain https://secret-upload.invalid/token' WHERE id=%s",(other,))
        out=self.client.get('/api/jobs/'+other).text;self.assertNotIn('secret-upload',out);self.assertIn('provider',out)
        with self.store.tx() as c:c.execute("UPDATE jobs SET error='Source cleanup needs revision: На 13 с ещё виден ведущий; сдвинуть B-roll до 13.367 с.' WHERE id=%s",(other,))
        self.assertIn('13.367',self.client.get('/api/jobs/'+other).json()['error']['hint'])

    def test_acquired_titles_are_searchable_and_follow_output_revision(self):
        job=self.job();base=self.settings.root/job;base.mkdir(exist_ok=True)
        for version,title in enumerate(('Каталог моделей','Новый заголовок')):
            output=base/f'metadata-{version}.json';atomic_json(output,{'metadata':{'title':title}})
            with self.store.tx() as c:c.execute("UPDATE stages SET output=%s WHERE job_id=%s AND key='acquire'",(Jsonb(artifact(base,output)),job))
            rows=self.studio.listing(query=title)['items'];self.assertEqual(len(rows),1);self.assertEqual(rows[0]['title'],title)
        self.assertEqual(self.studio.listing(query='Каталог моделей')['total'],0)

    def denied_call(self,job):
        call=str(uuid.uuid4());cache=self.settings.root/job/'provider-checkpoints'/call
        (cache/'create-video').mkdir(parents=True)
        atomic_json(cache/'generation-intent.json',{'callbackId':call,'audioAssetId':'private-asset'})
        item={'type':'mcp_tool_call','tool':'create_video_from_avatar','status':'failed','error':{'message':DENIAL},'result':None}
        log=cache/'create-video/process.stdout'
        log.write_text(json.dumps({'type':'item.completed','item':item})+'\n')
        with self.store.tx() as c:
            c.execute("UPDATE jobs SET state='failed',error='HeyGen MCP call failed' WHERE id=%s",(job,))
            c.execute("UPDATE stages SET state='failed',error='HeyGen MCP call failed' WHERE job_id=%s AND key='avatar'",(job,))
            c.execute("INSERT INTO provider_calls(id,job_id,provider,input_hash,state) VALUES(%s,%s,'heygen_avatar_iii','denied','uncertain')",(call,job))
        return call,log,item

    def test_approval_denial_review_preserves_job_and_blocks_paid_retries(self):
        job=self.job();call,log,item=self.denied_call(job);before=self.store.get(job)
        proof=record_denial(self.store,job,call)
        self.assertEqual(record_denial(self.store,job,call),proof)
        self.assertFalse(proof['request_executed'])
        after=self.store.get(job);self.assertEqual(before['manifest'],after['manifest']);self.assertEqual(before['stages'],after['stages'])
        response=self.client.get('/api/jobs/'+job);data=response.json()
        self.assertTrue(data['provider_blocked']);self.assertEqual(data['error']['kind'],'approval')
        self.assertEqual(data['costs']['calls'][0]['state'],'blocked');self.assertEqual(data['costs']['unpriced_generations'],0)
        self.assertEqual(data['costs']['totals'],{})
        self.assertNotIn('private-asset',response.text);self.assertNotIn('process.stdout',response.text)
        for action in ('retry','resume','rerun'):
            body=self.act(job,action,**({'stage':'avatar','reason':'Retry fixture'} if action=='rerun' else {}))
            self.assertEqual(self.client.post('/api/jobs/'+job+'/actions',json=body.model_dump(mode='json'),headers=self.headers).status_code,409)
        self.assertEqual(len([e for e in self.store.events(job) if e['type']=='provider_reviewed']),1)
        system=self.client.get('/api/system').json();self.assertTrue(system['provider_holds'])
        self.studio.action(job,self.act(job,'cancel'));self.assertEqual(self.store.get(job)['state'],'cancelled')

    def test_hold_prevents_new_voice_jobs_but_recovers_prior_intake(self):
        body={'request_key':str(uuid.uuid4()),'donors':[{'donor_url':'https://youtu.be/7cBexZWBfOo'}]}
        first=self.client.post('/api/jobs',json=body,headers=self.headers).json();job=first['job_ids'][0]
        call,_,_=self.denied_call(job);record_denial(self.store,job,call)
        replay=self.client.post('/api/jobs',json=body,headers=self.headers)
        self.assertEqual(replay.status_code,201);self.assertEqual(replay.json()['job_ids'],first['job_ids'])
        body['request_key']=str(uuid.uuid4())
        self.assertEqual(self.client.post('/api/jobs',json=body,headers=self.headers).status_code,409)
        self.assertEqual(len(self.store.listing()),1)

    def test_uncertain_remote_error_is_never_reclassified_as_not_executed(self):
        job=self.job();call,log,item=self.denied_call(job)
        for message in ('Connection lost',DENIAL+' later'):
            item['error']['message']=message;log.write_text(json.dumps({'type':'item.completed','item':item}))
            with self.assertRaises(Conflict):record_denial(self.store,job,call)
        item['error']['message']=DENIAL;item['result']={'video_id':'existing-video'}
        log.write_text(json.dumps({'type':'item.completed','item':item}))
        with self.assertRaises(Conflict):record_denial(self.store,job,call)
        with self.store.tx() as c:self.assertEqual(c.execute('SELECT state FROM provider_calls WHERE id=%s',(call,)).fetchone()['state'],'uncertain')

    def test_denial_review_rejects_generation_receipt_and_changed_evidence(self):
        job=self.job();call,log,item=self.denied_call(job);receipt=log.parent.parent/'generation.json'
        receipt.write_text('{}')
        with self.assertRaises(Conflict):record_denial(self.store,job,call)
        receipt.unlink();record_denial(self.store,job,call)
        log.write_text(log.read_text()+'\n')
        with self.assertRaises(Conflict):record_denial(self.store,job,call)

    def test_ui_updates_do_not_change_executor_revision(self):
        release=Path(self.temp.name)/'app';media=release/'factory';ui=release/'controlroom';media.mkdir(parents=True);ui.mkdir()
        (media/'handler.py').write_text('version = 1');(ui/'app.js').write_text('button = 1')
        with patch('factory.graph.__file__',str(media/'graph.py')):
            before=code_revision();(ui/'app.js').write_text('button = 2');self.assertEqual(before,code_revision())
            (media/'handler.py').write_text('version = 2');self.assertNotEqual(before,code_revision())

    def approval_fixture(self):
        from controlroom.approval import prepare
        job=self.job();call,log,_=self.denied_call(job);proof=record_denial(self.store,job,call)
        request={'avatarId':'fixture-avatar','audioAssetId':'fixture-audio','engine':{'type':'avatar_iii'},'callbackId':call}
        bound={'proof':proof,'request':request,'audio_sha256':'a'*64,'manifest_sha256':'b'*64,'outputs':{}}
        with patch('controlroom.approval.snapshot',return_value=bound):aid=prepare(self.store,job,call)
        return job,call,aid,bound,log

    def native_prompt(self):
        return {'itemId':'mcp-one','threadId':'thread-fixture','turnId':'turn-fixture','isBlocking':True,
          'questions':[{'id':'permission','header':'HeyGen','question':'Allow this single generation?',
            'options':[{'label':'Approve once','description':'Only this call'},
                       {'label':'Approve for this session','description':'Persistent'},
                       {'label':'Decline','description':'Do not run'}]}]}

    def test_native_approval_prepare_is_inert_and_start_is_idempotent(self):
        job,call,aid,bound,_=self.approval_fixture();url='/api/approvals/'+aid
        self.assertEqual(self.client.get(url).json()['state'],'ready')
        self.assertEqual(self.client.post(url+'/start',json={}).status_code,403)
        with patch('controlroom.approval.snapshot',return_value=bound):
            for _ in range(2):self.assertEqual(self.client.post(url+'/start',json={},headers=self.headers).status_code,200)
        with self.store.tx() as c:
            self.assertEqual(c.execute('SELECT state FROM provider_calls WHERE id=%s',(call,)).fetchone()['state'],'blocked')
            self.assertEqual(c.execute('SELECT state FROM studio_approvals WHERE id=%s',(aid,)).fetchone()['state'],'requested')
        self.assertEqual(sum(e['type']=='interactive_approval_requested' for e in self.store.events(job)),1)

    def test_native_approval_rejects_changed_inputs_before_start(self):
        _,_,aid,bound,_=self.approval_fixture()
        with patch('controlroom.approval.snapshot',return_value=dict(bound,audio_sha256='c'*64)):
            r=self.client.post('/api/approvals/'+aid+'/start',json={},headers=self.headers)
        self.assertEqual(r.status_code,409)

    def test_native_answer_is_scoped_expiring_and_never_grants_session_permission(self):
        from controlroom.approval import options
        from factory.contracts import digest
        _,_,aid,_,_=self.approval_fixture();prompt=self.native_prompt();prompt['questions']=options(prompt)
        self.assertEqual([x['label'] for x in prompt['questions'][0]['options']],['Approve once','Decline'])
        with self.store.tx() as c:c.execute("UPDATE studio_approvals SET state='awaiting_user',prompt=%s,expires_at=now()+interval '5 minutes' WHERE id=%s",(Jsonb(prompt),aid))
        url='/api/approvals/'+aid+'/answer';body={'prompt_digest':digest(prompt),'answers':{'permission':['Approve once']}}
        self.assertEqual(self.client.post(url,json=body).status_code,403)
        for bad in [dict(body,prompt_digest='0'*64),dict(body,answers={'permission':['Approve for this session']}),dict(body,answers={'other':['Approve once']})]:
            self.assertEqual(self.client.post(url,json=bad,headers=self.headers).status_code,409)
        with self.store.tx() as c:c.execute("UPDATE studio_approvals SET expires_at=now()-interval '1 second' WHERE id=%s",(aid,))
        self.assertEqual(self.client.post(url,json=body,headers=self.headers).status_code,409)
        with self.store.tx() as c:c.execute("UPDATE studio_approvals SET expires_at=now()+interval '5 minutes' WHERE id=%s",(aid,))
        for _ in range(2):self.assertEqual(self.client.post(url,json=body,headers=self.headers).status_code,200)
        with self.store.tx() as c:self.assertEqual(c.execute('SELECT count(*) n FROM events WHERE type=%s',('native_approval_answered',)).fetchone()['n'],1)

    def test_native_prompt_requires_actual_matching_tool_call(self):
        from controlroom.approval_worker import bind_prompt,TOOL
        request={'avatarId':'expected'};item={'server':'heygen','tool':TOOL,'arguments':request}
        msg={'method':'item/tool/requestUserInput','params':self.native_prompt()}
        self.assertEqual(bind_prompt(msg,{'mcp-one':item},'thread-fixture',request)['itemId'],'mcp-one')
        for started,thread,args in [({},'thread-fixture',request),({'mcp-one':item},'wrong',request),({'mcp-one':item},'thread-fixture',{'avatarId':'other'})]:
            with self.assertRaises(Conflict):bind_prompt(msg,started,thread,args)

    def test_native_worker_never_answers_on_behalf_of_user(self):
        self.run_native_fixture(False)

    def test_native_worker_forwards_real_answer_once_and_reuses_intent(self):
        self.run_native_fixture(True)

    def test_native_elicitation_is_bound_to_exact_saved_call(self):
        from controlroom.approval_worker import bind_prompt,native_answer,TOOL
        request={'avatarId':'expected'}
        item={'id':'mcp-one','server':'heygen','tool':TOOL,'arguments':request}
        params=self.native_elicitation(request)
        msg={'method':'mcpServer/elicitation/request','params':params}
        prompt=bind_prompt(msg,{'mcp-one':item},'thread-fixture',request)
        self.assertEqual(native_answer(prompt,{'permission':['Approve once']}),{'action':'accept','content':{}})
        self.assertEqual(native_answer(prompt,{'permission':['Decline']}),{'action':'decline','content':None})
        for bad in [dict(params,serverName='other'),dict(params,mode='url'),dict(params,_meta={}),dict(params,requestedSchema={'type':'object','properties':{'secret':{'type':'string'}}})]:
            with self.assertRaises(Conflict):bind_prompt(dict(msg,params=bad),{'mcp-one':item},'thread-fixture',request)
        with self.assertRaises(Conflict):native_answer(prompt,{'permission':['Approve for this session']})

    def native_elicitation(self,request):
        return {'threadId':'thread-fixture','turnId':'turn-fixture','serverName':'heygen','mode':'form',
                '_meta':{'codex_approval_kind':'mcp_tool_call','tool_params':request,'persist':['session','always']},
                'message':'Allow the heygen MCP server to run this tool?',
                'requestedSchema':{'type':'object','properties':{}}}

    def test_native_elicitation_forwards_one_call_without_persist(self):
        self.run_native_fixture(True,elicitation=True)

    def run_native_fixture(self,approve,elicitation=False):
        from controlroom.approval import get,answer
        from controlroom.approval_worker import run_one,TOOL
        from factory.contracts import digest
        from factory.files import file_hash
        job,call,aid,bound,log=self.approval_fixture();original=file_hash(log);test=self
        with self.store.tx() as c:c.execute("UPDATE studio_approvals SET state='connecting',actor='fixture-human' WHERE id=%s",(aid,))
        row=get(self.store,aid);sent=[]
        item={'type':'mcpToolCall','id':'mcp-one','server':'heygen','tool':TOOL,'arguments':bound['request']}
        class FakeNative:
            def __init__(self,directory):self.n=0
            def rpc(self,method,params):
                if method=='configRequirements/read':return {'requirements':None}
                if method=='thread/start':return {'thread':{'id':'thread-fixture'},'approvalPolicy':'on-request','approvalsReviewer':'user','sandbox':{'type':'readOnly'}}
                if method=='mcpServerStatus/list':return {'data':[{'name':'heygen','runtimeStatus':'connected','tools':{TOOL:{}}}]}
                return {}
            def send(self,data):sent.append(data)
            def close(self):pass
            def read(self,timeout):
                self.n+=1
                if self.n==1:return {'method':'item/started','params':{'item':item}}
                if self.n==2:
                    return {'id':'native-question','method':'mcpServer/elicitation/request' if elicitation else 'item/tool/requestUserInput','params':test.native_elicitation(bound['request']) if elicitation else test.native_prompt()}
                if self.n==3:
                    if not approve:raise RuntimeError('Fixture disconnect before user decision')
                    current=get(test.store,aid)
                    answer(test.store,aid,digest(current['prompt']),{'permission':['Approve once']},'fixture-human')
                    return None
                return {'method':'item/completed','params':{'item':dict(item,status='completed',result={'content':[{'type':'text','text':'{"video_id":"fixture-video"}'}]})}}
        with patch('controlroom.approval_worker.NativeClient',FakeNative),patch('controlroom.approval_worker.snapshot',return_value=bound):
            if approve:run_one(self.store,row)
            else:
                with self.assertRaises(RuntimeError):run_one(self.store,row)
        replies=[x for x in sent if x.get('id')=='native-question']
        self.assertEqual(len(replies),1 if approve else 0)
        if elicitation and approve:self.assertEqual(replies[0]['result'],{'action':'accept','content':{}})
        with self.store.tx() as c:
            provider=c.execute('SELECT * FROM provider_calls WHERE id=%s',(call,)).fetchone()
            self.assertEqual(provider['state'],'uncertain' if approve else 'blocked')
            self.assertEqual(c.execute('SELECT count(*) n FROM provider_calls WHERE job_id=%s',(job,)).fetchone()['n'],1)
        self.assertEqual(file_hash(log),original)
        self.assertEqual(get(self.store,aid)['state'],'completed' if approve else 'awaiting_user')
        self.assertEqual(self.store.get(job)['state'],'queued' if approve else 'failed')

if __name__=='__main__':unittest.main()
