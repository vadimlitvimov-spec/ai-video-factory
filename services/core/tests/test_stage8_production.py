"""Server-side regressions for production graph, prevoice and encoded release gates."""
import copy,dataclasses,json,tempfile,threading,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import psycopg
from psycopg import sql
from factory.config import Settings
from factory.contracts import Intake
from factory.graph import snapshot
from factory.store import Store,Conflict
from factory.files import artifact,atomic_json
from factory.production import delivery, critic
from factory.providers import extract_tool_response
from factory.media_pipeline import validate_timeline
from factory.production_contracts import validate_crops

ROOT=Path('/opt/video-factory')

class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name)
        self.profile=json.loads((ROOT/'profiles/donor-adaptation/2.0.0/profile.json').read_text())
    def tearDown(self):self.tmp.cleanup()
    def test_replay_cannot_use_another_donor(self):
        with self.assertRaises(ValueError):Intake(donor_url='https://youtu.be/RPgML1vBnq0',accepted_replay='zhilnikov-v2').canonical()
    def test_final_graph_has_two_independent_critics_and_real_render(self):
        for replay in [None,'zhilnikov-v2']:
            manifest=snapshot(self.profile,{'accepted_replay':replay});nodes={n['key']:n for n in manifest['graph']}
            self.assertEqual(manifest['output_kind'],'checked_mp4');self.assertFalse(manifest['final_video_ready'])
            keys={'critic_content','critic_visual'}
            self.assertEqual({k for k,n in nodes.items() if n['kind']=='encoded_critic'},keys)
            self.assertTrue(keys<=set(nodes['delivery']['deps']))
            for key in keys:
                self.assertEqual(set(nodes[key]['deps']),{'qa','compose','seed' if replay else 'visuals'})
            self.assertEqual(nodes['render']['deps'],['compose']);self.assertIn('prevoice',nodes['voice']['deps'])
            if not replay:
                self.assertEqual(len(nodes),19)
                self.assertNotIn('editorial',nodes)
                self.assertEqual([k for k,n in nodes.items() if n['kind']=='script'],['script'])
                self.assertEqual(set(nodes['script']['deps']),{'acquire','audit','inspect'})
                self.assertEqual(nodes['script']['producer_protocol'],'chat-producer-v1')
                self.assertEqual([k for k,n in nodes.items() if n['kind']=='direction'],['direction'])
                self.assertEqual(set(nodes['direction']['deps']),{'script','audit','inspect'})
                # The production graph reviews the script together with the actual crops.
                self.assertTrue(nodes['handoff']['combined_prevoice_review'])
                self.assertEqual(set(nodes['handoff']['deps']),{'acquire','script','audit','inspect','direction'})
                self.assertEqual(set(nodes['visual_review']['deps']),{'visuals','audit','inspect'})
                self.assertEqual(set(nodes['prevoice']['deps']),{'visuals','visual_review'})
                def ancestors(key):
                    return {dep for d in nodes[key]['deps'] for dep in {d} | ancestors(d)}
                self.assertTrue({'script','direction','handoff','crops','visuals','visual_review','prevoice'} <= ancestors('voice'))
            else:
                self.assertEqual(len(nodes),13)
                self.assertNotIn('script',nodes)
    def test_editorial_rejection_blocks_handoff_before_narration(self):
        from factory.handlers import handle
        path=self.base/'editorial.json'
        for decision,issues in [('NEEDS_REVISION',['Missing donor result']),
                                ('READY_FOR_PRODUCTION_REVIEW',['Wrong product name']),
                                ('NEEDS_REVISION',[])]:
            atomic_json(path,{'result':{'decision':decision,'issues':issues}})
            claim={'spec':{'kind':'handoff'},'payload':{},'dep_outputs':{'editorial':artifact(self.base,path)}}
            with self.assertRaisesRegex(ValueError,'Editorial review requires revision'):
                handle(None,claim,self.base,self.base,lambda:False)
            self.assertFalse((self.base/'narration.txt').exists())
    def test_wrong_crop_and_missing_product_fail(self):
        shots=[{'mode':'A'},{'mode':'V'}]
        crop={'shot_index':1,'x':0,'y':0,'width':1080,'height':860,'preserves_action':'product','excluded_host_captions':'bottom'}
        self.assertEqual(validate_crops({'crops':[crop],'issues':[]},shots,1080,1920)['crops'][0],
                         dict(crop,scene=None,freeze_frame=None,caption_masks=[]))
        with self.assertRaisesRegex(ValueError,'Freeze frame'):
            validate_crops({'crops':[dict(crop,freeze_frame=0)],'issues':[]},shots,1080,1920)
        with self.assertRaises(ValueError):validate_crops({'crops':[dict(crop,width=1081)],'issues':[]},shots,1080,1920)
        with self.assertRaises(ValueError):validate_crops({'crops':[],'issues':[]},shots,1080,1920)
    def test_cut_gap_and_constant_split_are_blocked(self):
        shots=[{'start_frame':i*30,'end_frame':(i+1)*30,'mode':m,'chapter':'body' if i<4 else 'cta'} for i,m in enumerate('SAVSA')]
        validate_timeline(shots,150)
        with self.assertRaises(ValueError):validate_timeline([dict(s,mode='S') for s in shots],150)
        validate_timeline([dict(s,mode=m) for s,m in zip(shots,'VAVAV')],150)
        validate_timeline([dict(s,mode=m) for s,m in zip(shots,'VVVAV')],150)  # one presenter insert at the end (06.11)
        # A presenter-free video is valid. A split or presenter still needs a real A/V switch.
        validate_timeline([dict(s,mode='V') for s in shots],150)
        for modes in ('AAAAA','VSVVV','SASAA'):
            with self.subTest(modes=modes),self.assertRaisesRegex(ValueError,'cadence'):
                validate_timeline([dict(s,mode=m) for s,m in zip(shots,modes)],150)
        for offset in (-1,1):
            with self.subTest(offset=offset),self.assertRaisesRegex(ValueError,'gap/overlap'):
                validate_timeline([dict(s,start_frame=s['start_frame']+offset) if i==2 else s
                                   for i,s in enumerate(shots)],150)
        with self.assertRaises(ValueError):validate_timeline([dict(s,start_frame=1) if i==0 else s for i,s in enumerate(shots)],150)
    def test_mcp_receipt_comes_from_tool_not_model_text(self):
        event={'type':'item.completed','item':{'type':'mcp_tool_call','tool':'get_video','result':{'content':[{'type':'text','text':'{"video_id":"actual"}'}]}}}
        self.assertEqual(extract_tool_response(json.dumps(event),'get_video')['video_id'],'actual')
        with self.assertRaises(ValueError):extract_tool_response(json.dumps({'video_id':'invented'}),'get_video')
        with self.assertRaises(ValueError):extract_tool_response(json.dumps(event)+'\n'+json.dumps(event),'get_video')
    def test_critic_rejection_or_different_encoded_sha_blocks_delivery(self):
        path=self.base/'candidate.mp4';path.write_bytes(b'fixture');ref=artifact(self.base,path)
        inputs={'render':{'video':ref},'qa':{'video':ref},'compose':{}}
        for role in ['content','visual']:
            inputs['critic_'+role]={'decision':'PASS','issues':[],'video_sha256':ref['sha256'],'review_role':role}
        cases=[]
        for key in ['critic_content','critic_visual']:
            for change in [{'decision':'REVISE','issues':['concrete defect']},{'issues':['unresolved defect']},
                           {'video_sha256':'0'*64},{'review_role':'visual' if key=='critic_content' else 'content'}]:
                bad=copy.deepcopy(inputs);bad[key].update(change);cases.append(bad)
            bad=copy.deepcopy(inputs);del bad[key];cases.append(bad)
        bad=copy.deepcopy(inputs);bad['qa']['video']=dict(ref,sha256='wrong');cases.append(bad)
        bad=copy.deepcopy(inputs);bad['critic_3']=dict(bad['critic_visual']);cases.append(bad)
        for bad in cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):delivery({},self.base,self.base,bad,threading.Event())
                self.assertFalse((self.base/'final.mp4').exists())
        def page_check(cmd,directory,*_):atomic_json(directory/'page-check.json',{'ok':True})
        with patch('factory.production.checked',side_effect=page_check):
            result,_=delivery({'payload':{}},self.base,self.base,inputs,threading.Event())
        self.assertTrue(result['final_video_ready'])
        self.assertEqual(result['video']['sha256'],ref['sha256'])

    def test_critic_rejects_wrong_role_or_video_and_runs_independently(self):
        sha='1'*64
        detail={'path':'full.png','sha256':'2'*64}
        inputs={'qa':{'video':{'sha256':sha},'contact_sheets':[],'visual_details':[{'label':'shot ORIGINAL','file':detail}]},'compose':{'shots':[],'captions':[],'duration':1},'visuals':{'script':{}}}
        for role in ['content','visual']:
            claim={'spec':{'key':'critic_'+role},'payload':{},'manifest':snapshot(self.profile)}
            good={'result':{'video_sha256':sha,'review_role':role}}
            with patch('factory.production.execute',return_value=(good,{})) as execute:
                self.assertEqual(critic(claim,self.base,self.base,inputs,threading.Event())[0],good)
                self.assertFalse(any(k.startswith('critic_') for k in execute.call_args.args[3]))
                self.assertEqual(execute.call_args.args[3]['inspect']['contact_sheets'],[detail] if role=='visual' else [])
            for change in [{'video_sha256':'2'*64},{'review_role':'visual' if role=='content' else 'content'}]:
                wrong={'result':dict(good['result'],**change)}
                with patch('factory.production.execute',return_value=(wrong,{})):
                    with self.assertRaises(ValueError):critic(claim,self.base,self.base,inputs,threading.Event())

class ProductionQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.settings=dataclasses.replace(Settings(),schema='stage8_test_'+uuid.uuid4().hex[:12],root=Path(self.tmp.name))
        self.store=Store(self.settings);self.store.migrate(ROOT/'infra/production.sql')
        self.profile=json.loads(self.settings.profile.read_text());self.store.account('primary','fixture','ready')
    def tearDown(self):
        self.assertTrue(self.settings.schema.startswith('stage8_test_'))
        with psycopg.connect(self.settings.dsn) as c:c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.settings.schema)))
        self.tmp.cleanup()
    def test_external_wait_preserves_same_job_and_does_not_exhaust_attempts(self):
        job=self.store.enqueue([{'donor_url':'https://youtu.be/xhhwFqxA4_c','accepted_replay':'zhilnikov-v2'}],'wait',self.profile)['job_ids'][0]
        c=self.store.claim('test');self.store.fail(c['token'],'existing external job','external')
        self.assertEqual(self.store.get(job)['state'],'waiting_external')
        self.assertEqual(self.store.get(job)['stages'][0]['attempts'],0)
        self.store.control(job,'pause');self.assertIsNone(self.store.claim('test'))
        self.store.control(job,'resume')
        with self.store.tx() as conn:conn.execute('UPDATE stages SET retry_at=NULL WHERE job_id=%s',(job,))
        again=self.store.claim('test');self.assertEqual(again['job_id'],c['job_id']);self.assertEqual(again['key'],c['key'])
    def test_replay_queue_only_completes_after_all_encoded_review_stages(self):
        job=self.store.enqueue([{'donor_url':'https://youtu.be/xhhwFqxA4_c','accepted_replay':'zhilnikov-v2'}],'complete',self.profile)['job_ids'][0]
        seen=[]
        while True:
            c=self.store.claim('test')
            if not c:break
            seen.append(c['key']);self.store.finish(c['token'],{'fixture':True,'stage':c['key']})
            if c['key']!='delivery':self.assertNotEqual(self.store.get(job)['state'],'completed')
        self.assertEqual(seen[-1],'delivery');self.assertEqual(self.store.get(job)['state'],'completed')

if __name__=='__main__':unittest.main()
