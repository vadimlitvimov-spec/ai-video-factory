"""Real HTTP/PostgreSQL contracts; fixtures never invoke a paid provider."""
import copy, json, os, threading, time, uuid, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from psycopg.types.json import Jsonb
from test_stage9_studio import StudioTests
from factory.files import artifact, atomic_json, file_hash
from factory.contracts import digest
from factory.revisions import revision_graph, validate_plan, version_bundle, handle
from controlroom.workspace import NoteAction, note_action
from controlroom.maintenance import cleanup


def delivered(store, job, video=b'test-video'):
    base=store.settings.root/str(job);base.mkdir(exist_ok=True)
    media=base/'original.mp4';media.write_bytes(video);ref=artifact(base,media)
    def result(key,data,deps=None):
        p=base/'attempts'/key/uuid.uuid4().hex;p.mkdir(parents=True)
        claim={'job_id':str(job),'spec':{'key':key},'manifest':{},'payload':{},'dep_outputs':deps or {},'execution':{}}
        data=dict(data,input_hash=digest({'spec':claim['spec'],'manifest':{},'payload':{},'deps':claim['dep_outputs'],'execution':{}}))
        atomic_json(p/'input.json',claim);atomic_json(p/'result.json',data)
        return artifact(base,p/'result.json')
    shots=[{'id':'s'+str(i),'start':i,'end':i+1,'duration':1,'mode':m,'chapter':'c1','plan_index':i,'caption_y':874 if m=='S' else 1300,'caption_h':96 if m=='S' else 150} for i,m in enumerate(['A','S','V'])]
    caps=[{'text':'Тест','start':i+.1,'end':i+.8,'mode':s['mode'],'shot':s['id'],'chapter':'c1','y':s['caption_y'],'h':s['caption_h'],'font_size':84} for i,s in enumerate(shots)]
    source=result('visuals',{'source':ref,'clips':[],'script':{'beats':[{'spoken_text':'Тест'}]},'replay':False,'artifacts':[ref]})
    voice=result('voice',{'audio':ref,'artifacts':[ref]});avatar=result('avatar',{'video':ref,'artifacts':[ref]});align=result('alignment',{'alignment':ref,'artifacts':[ref]})
    root=base/'composition';root.mkdir(exist_ok=True);(root/'index.html').write_text('fixture')
    comp=result('compose',{'duration':3,'shots':shots,'captions':caps,'composition':'composition','files':[artifact(base,root/'index.html')]},{'visuals':source,'voice':voice,'avatar':avatar,'alignment':align})
    delivery=result('delivery',{'video':ref,'final_video_ready':True},{'compose':comp})
    with store.tx() as c:
        c.execute("UPDATE jobs SET state='completed' WHERE id=%s",(job,))
        c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key='delivery'",(Jsonb(delivery),job))
        store.event(c,job,'delivery','succeeded',{'output':delivery})
        version=c.execute("SELECT max(id) id FROM events WHERE job_id=%s AND stage_key='delivery'",(job,)).fetchone()['id']
    return {'version_id':version,'video_sha256':ref['sha256'],'at_seconds':1.4,'kind':'captions','body':'Уменьшить титр на 4 пикселя.'}


class WorkspaceTests(unittest.TestCase):
    setUp=StudioTests.setUp
    tearDown=StudioTests.tearDown
    login=StudioTests.login
    job=StudioTests.job
    source_file=StudioTests.source_file

    def note(self):
        job=self.job();body=delivered(self.store,job);body['request_key']=str(uuid.uuid4())
        r=self.client.post('/api/jobs/'+job+'/notes',json=body,headers=self.headers)
        self.assertEqual(r.status_code,201,r.text)
        return job,body,r.json()

    def test_exact_version_and_timestamp_binding(self):
        job,body,note=self.note();self.assertEqual(note['scene_id'],'s1')
        url=f'/api/jobs/{job}/notes'
        again=self.client.post(url,json=body,headers=self.headers);self.assertEqual(again.json(),note)
        for change,status in [({'at_seconds':3},422),({'video_sha256':'0'*64},409),({'at_seconds':-1},422),({'version_id':99999},404)]:
            bad=dict(body,request_key=str(uuid.uuid4()),**change)
            self.assertEqual(self.client.post(url,json=bad,headers=self.headers).status_code,status)
        other=self.job();self.assertEqual(self.client.get(f'/api/jobs/{other}/versions/{body["version_id"]}/review').status_code,404)
        review=self.client.get(f'/api/jobs/{job}/versions/{body["version_id"]}/review').json()
        self.assertEqual(len(review['notes']),1);self.assertEqual(review['notes'][0]['video_sha256'],body['video_sha256'])

    def test_two_tabs_and_lost_response_create_one_revision(self):
        job,body,note=self.note();action=NoteAction(request_key=uuid.uuid4(),revision=1,action='revise')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:note_action(self.studio,note['id'],action),range(2)))
        self.assertEqual(results[0],results[1]);child=results[0]['job_id']
        detail=self.studio.detail(child);self.assertEqual(str(detail['parent_job']),job)
        self.assertFalse({'voice','avatar','prevoice'} & {s['key'] for s in detail['stages']})
        bad={'request_key':str(uuid.uuid4()),'revision':1,'action':'revise'}
        self.assertEqual(self.client.post('/api/notes/'+note['id']+'/actions',json=bad,headers=self.headers).status_code,409)
        with self.store.tx() as c:
            self.assertEqual(c.execute('SELECT count(*) n FROM provider_calls').fetchone()['n'],0)
            self.assertEqual(c.execute('SELECT count(*) n FROM jobs').fetchone()['n'],2)
        self.assertEqual(file_hash(self.settings.root/job/'original.mp4'),body['video_sha256'])

    def test_dependency_history_and_media_tamper_rejected(self):
        job,body,note=self.note();base=self.settings.root/job
        comp=next((base/'attempts/compose').glob('*/input.json'));before=comp.read_bytes()
        claim=json.loads(before);claim['payload']={'changed':True};atomic_json(comp,claim)
        self.assertEqual(self.client.get(f'/api/jobs/{job}/versions/{body["version_id"]}/review').status_code,422)
        comp.write_bytes(before);(base/'original.mp4').write_bytes(b'changed')
        self.assertEqual(self.client.get(f'/api/jobs/{job}/versions/{body["version_id"]}/review').status_code,422)

    def test_seed_copies_verified_assets_without_mutating_parent(self):
        job,body,note=self.note();result=note_action(self.studio,note['id'],NoteAction(request_key=uuid.uuid4(),revision=1,action='revise'))
        child=self.store.get(result['job_id']);base=self.settings.root/str(child['id']);directory=base/'attempts/seed/test';directory.mkdir(parents=True)
        out,_=handle(self.store,dict(child,spec={'kind':'revision_seed'}),base,directory,{},threading.Event())
        copied=base/out['voice']['audio']['path'];copied.write_bytes(b'child only')
        self.assertEqual(file_hash(self.settings.root/job/'original.mp4'),body['video_sha256'])
        self.assertTrue((base/out['compose']['composition']/'index.html').is_file())

    def test_library_includes_previous_delivery_during_revision(self):
        job,_,_=self.note()
        with self.store.tx() as c:c.execute("UPDATE jobs SET state='running' WHERE id=%s",(job,))
        self.assertEqual(self.client.get('/api/jobs?state=library').json()['total'],1)

    def test_plan_scope_and_graph_cannot_create_paid_media(self):
        job,body,_=self.note()
        with self.store.tx() as c:seed,_,_=version_bundle(self.store,job,body['version_id'],c)
        note={'scene_id':'s1','kind':'captions'}
        plan={'decision':'READY','summary':'Титр','issues':[],'captions':[dict(index=1,text=None,font_size=80,y=None,outline=None)],'shots':[]}
        self.assertEqual(validate_plan(plan,seed,note)['captions'][0]['font_size'],80)
        for edit in [dict(index=0),dict(text='три слова нельзя'),dict(y=1800)]:
            bad=copy.deepcopy(plan);bad['captions'][0].update(edit)
            with self.assertRaises(ValueError):validate_plan(bad,seed,note)
        graph=revision_graph();keys={s['key'] for s in graph}
        self.assertEqual(len(keys),8);self.assertTrue(all(set(s['deps'])<=keys for s in graph))
        self.assertEqual({s['key'] for s in graph if s['kind']=='encoded_critic'},{'critic_content','critic_visual'})
        self.assertFalse(any(s['kind'] in {'voice','avatar','prevoice'} for s in graph))

    def test_preset_history_is_pinned_and_stale_update_rejected(self):
        p={'request_key':str(uuid.uuid4()),'name':'Мой формат','own_cta':'Первый CTA'}
        v1=self.client.post('/api/presets',json=p,headers=self.headers);self.assertEqual(v1.status_code,201,v1.text)
        p.update(request_key=str(uuid.uuid4()),id=v1.json()['id'],base_version=1,own_cta='Второй CTA')
        self.assertEqual(self.client.post('/api/presets',json=p,headers=self.headers).json()['version'],2)
        p['request_key']=str(uuid.uuid4());self.assertEqual(self.client.post('/api/presets',json=p,headers=self.headers).status_code,409)
        body={'request_key':str(uuid.uuid4()),'preset_id':p['id'],'preset_version':1,'donors':[{'donor_url':'https://youtu.be/7cBexZWBfOo'}]}
        r=self.client.post('/api/jobs',json=body,headers=self.headers);self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.client.post('/api/jobs',json=body,headers=self.headers).json(),r.json())
        j=self.store.get(r.json()['job_ids'][0]);self.assertEqual(j['payload']['own_cta'],'Первый CTA');self.assertEqual(j['manifest']['profile']['studio_preset']['version'],1)
        body['preset_version']=2;self.assertEqual(self.client.post('/api/jobs',json=body,headers=self.headers).status_code,409)

    def test_audio_durable_idempotent_and_edited_text_authoritative(self):
        job,body,note=self.note();path=self.settings.root/'speech.wav'
        import subprocess
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=0.4',str(path)],check=True)
        url='/api/notes/'+note['id']+'/audio'
        a=self.client.put(url,content=path.read_bytes(),headers=self.headers);self.assertEqual(a.status_code,200,a.text)
        self.assertTrue(self.client.put(url,content=path.read_bytes(),headers=self.headers).json()['reused'])
        self.assertEqual(self.client.put(url,content=b'broken',headers=self.headers).status_code,422)
        self.assertEqual(self.client.get(url).content,path.read_bytes())
        with self.store.tx() as c:c.execute("UPDATE studio_notes SET transcript='ошибка ASR',transcription_state='completed' WHERE id=%s",(note['id'],))
        action={'request_key':str(uuid.uuid4()),'revision':2,'action':'edit','body':'Верный текст'}
        self.assertEqual(self.client.post('/api/notes/'+note['id']+'/actions',json=action,headers=self.headers).status_code,200)
        with self.store.tx() as c:
            n=c.execute('SELECT * FROM studio_notes WHERE id=%s',(note['id'],)).fetchone()
            self.assertIsNone(n['transcript']);self.assertEqual(n['body'],'Верный текст');self.assertIsNotNone(n['audio'])

    def test_speech_revision_has_new_gate_and_parent_link(self):
        job=self.job();body=delivered(self.store,job);body.update(kind='speech',request_key=str(uuid.uuid4()))
        n=self.client.post('/api/jobs/'+job+'/notes',json=body,headers=self.headers).json()
        r=note_action(self.studio,n['id'],NoteAction(request_key=uuid.uuid4(),revision=1,action='revise'))
        child=self.studio.detail(r['job_id']);self.assertEqual(str(child['parent_job']),job)
        self.assertTrue({'prevoice','voice','avatar'} <= {s['key'] for s in child['stages']});self.assertFalse(r['paid_media_reused'])
        self.assertEqual(len(child['stages']),19)
        self.assertEqual([s['key'] for s in child['stages'] if s['group']=='edit'],['direction','handoff'])
        stages={s['key']:s for s in child['stages']}
        self.assertNotIn('editorial',stages)
        self.assertEqual(set(stages['prevoice']['deps']),{'visuals','visual_review'})
        self.assertIn('prevoice',stages['voice']['deps'])
        with self.store.tx() as c:
            self.assertEqual(c.execute('SELECT count(*) n FROM provider_calls').fetchone()['n'],0)
            scripts=c.execute("SELECT key,spec FROM stages WHERE job_id=%s AND spec->>'kind'='script'",(r['job_id'],)).fetchall()
            self.assertEqual([s['key'] for s in scripts],['script'])
            self.assertEqual(scripts[0]['spec']['revision_context'],['Previous script:\nТест','Requested correction:\n'+body['body']])

    def test_cleanup_never_removes_project_or_recent_uploads(self):
        job,body,_=self.note();folder=self.settings.root/'.studio-scratch';folder.mkdir()
        old=folder/'audio-old.partial';old.write_bytes(b'old');os.utime(old,(0,0))
        fresh=folder/'audio-fresh.partial';fresh.write_bytes(b'fresh')
        other=folder/'final.mp4';other.write_bytes(b'keep');os.utime(other,(0,0))
        link=folder/'audio-link.partial';link.symlink_to(self.settings.root/job/'original.mp4')
        result=cleanup(self.store);self.assertEqual(result['removed_count'],1)
        self.assertTrue(fresh.exists() and other.exists() and link.exists())
        self.assertEqual(file_hash(self.settings.root/job/'original.mp4'),body['video_sha256'])

if __name__=='__main__':unittest.main()
