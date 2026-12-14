"""No-network provider reconciliation and frame-boundary regressions."""
import json,tempfile,threading,unittest,uuid
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
from factory.files import artifact,atomic_json
from factory.production import require_gate
from factory.providers import avatar,WaitingExternal,ready_audio_asset
from factory.media_pipeline import compose,timed_shots,caption_runs,make_captions
from factory.contracts import Intake


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name)
        self.call={'id':uuid.uuid4(),'state':'prepared'}
        self.submissions=0
        owner=self
        class Store:
            def provider_intent(self,*args):return dict(owner.call)
            def provider_dispatch(self,*args):
                owner.submissions+=1;owner.call['state']='submitted'
            def provider_result(self,identity,external,result,uncertain=False):
                owner.call.update(state='uncertain' if uncertain else 'succeeded',result=result,external_id=external)
        self.store=Store()
        self.claim={'job_id':uuid.uuid4(),'token':'lease','manifest':{'profile':{'avatar':{'look_id':'accepted'}}}}
        voice=self.base/'voice.mp3';voice.write_bytes(b'voice')
        self.inputs={'voice':{'audio':artifact(self.base,voice)},'visuals':{'replay':False}}
        self.cache=self.base/'provider-checkpoints'/str(self.call['id']);self.cache.mkdir(parents=True)
        atomic_json(self.cache/'upload-private.json',{'asset_id':'existing-audio','upload_url':'https://unused.invalid'})
        atomic_json(self.cache/'upload-completed.json',{'completed':True})
    def tearDown(self):self.tmp.cleanup()
    def attempt(self,name):
        directory=self.base/name;directory.mkdir()
        return avatar(self.store,self.claim,self.base,directory,self.inputs,threading.Event())
    def test_pending_generation_polled_without_second_submit(self):
        calls=[]
        def mcp(tool,args,*rest):
            calls.append(tool)
            if tool=='get_asset':return {'id':'existing-audio','type':'audio','url':'https://fixture.invalid/voice.mp3'}
            if tool=='create_video_from_avatar':return {'video_id':'one-paid-video'}
            if tool=='get_video':return {'status':'processing'}
            raise AssertionError(tool)
        with patch('factory.providers.check_gate'),patch('factory.providers.mcp_call',side_effect=mcp):
            with self.assertRaises(WaitingExternal):self.attempt('first')
            with self.assertRaises(WaitingExternal):self.attempt('resume')
        self.assertEqual(self.submissions,1)
        self.assertEqual(calls,['get_asset','create_video_from_avatar','get_video','get_video'])
    def test_lost_generation_receipt_is_not_regenerated(self):
        self.call['state']='submitted'
        with patch('factory.providers.check_gate'),patch('factory.providers.mcp_call') as mcp:
            with self.assertRaisesRegex(ValueError,'uncertain result'):self.attempt('lost')
            mcp.assert_not_called()
        self.assertEqual(self.submissions,0)
    def test_network_drop_after_dispatch_keeps_uncertain_intent(self):
        with patch('factory.providers.check_gate'),patch('factory.providers.mcp_call',side_effect=[{'id':'existing-audio','type':'audio','url':'https://fixture.invalid/voice.mp3'},ConnectionError('lost')]):
            with self.assertRaises(ConnectionError):self.attempt('dropped')
        self.assertEqual(self.call['state'],'uncertain');self.assertEqual(self.submissions,1)
        with patch('factory.providers.check_gate'),patch('factory.providers.mcp_call') as mcp:
            with self.assertRaises(ValueError):self.attempt('retry')
            mcp.assert_not_called()
    def test_missing_prevoice_contract_is_recordable_failure(self):
        with self.assertRaises(ValueError):require_gate(self.base)
    def test_finalized_metadata_without_status_and_processing_are_distinct(self):
        self.assertTrue(ready_audio_asset({'id':'voice','type':'audio','url':'https://fixture.invalid/a'},'voice'))
        self.assertFalse(ready_audio_asset({'id':'voice','status':'processing'},'voice'))
        for bad in [{'id':'other','type':'audio','url':'https://fixture.invalid/a'},
                    {'id':'voice','type':'video','url':'https://fixture.invalid/a'},
                    {'id':'voice','type':'audio'}, {'status':'failed'}]:
            with self.assertRaises(ValueError):ready_audio_asset(bad,'voice')


class BoundaryTests(unittest.TestCase):
    def test_fractional_word_onset_does_not_leave_first_encoded_frame_blank(self):
        class Font:
            def getlength(self,text):return len(text)*30
        shot={'id':'post','chapter':'post','mode':'V','start':70/30,'end':148/30,'caption_y':1410,'caption_h':150}
        words=[{'word':'Higgsfield','start':2.341,'end':2.742},{'word':'открыл','start':2.8,'end':3.1}]
        # Patch only font measurement; exercise actual caption times and speech data.
        with patch.dict('sys.modules',{'PIL':SimpleNamespace(ImageFont=SimpleNamespace(truetype=lambda *a:Font()))}):
            caps=make_captions(words,[shot],'fixture-font')
        self.assertEqual(caps[0]['start'],70/30)
        self.assertEqual(words[0]['start'],2.341)
        self.assertTrue(all(abs(c['start']*30-round(c['start']*30))<1e-7 for c in caps))
    def test_replay_request_uses_actual_accepted_spoken_cta(self):
        data=Intake(donor_url='https://youtu.be/xhhwFqxA4_c',accepted_replay='zhilnikov-v2').canonical()
        self.assertEqual(data['own_cta'],'Сохрани подборку. Ссылки на все пять сайтов — в описании.')
    def test_same_layout_cut_does_not_split_caption_window(self):
        shots=[{'id':str(i),'chapter':'body','mode':m,'caption_y':1410,'caption_h':150,'start':a,'end':b}
               for i,(a,b,m) in enumerate([(18.6,19.666,'V'),(19.666,20.766,'V'),(20.766,22,'V'),(22,23,'A')])]
        runs=caption_runs(shots)
        self.assertEqual([(s['start'],s['end']) for s in runs],[(18.6,22),(22,23)])
    def test_global_scene_times_preserve_actual_frame_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'composition').mkdir()
            alignment=root/'alignment.json';alignment.write_text('{}')
            boundaries=[0,219,334,515,662,839,919];modes='SVASVA'
            shots=[{'id':str(i),'chapter':str(i),'label':'','mode':modes[i],
                    'start':a/30,'end':b/30,'duration':(b-a)/30,'start_frame':a,'end_frame':b}
                   for i,(a,b) in enumerate(zip(boundaries,boundaries[1:]))]
            compose({'output_dir':tmp,'alignment':str(alignment),'duration':919/30,'replay':True,'shots':shots,'captions':[]})
            markup=(root/'composition/index.html').read_text()
            self.assertIn('data-start="17.166666666666668"',markup)
            self.assertIn('data-start="22.066666666666666"',markup)
    def test_equal_planned_shots_keep_separate_crop_indices(self):
        script={'beats':[{'id':'body','spoken_text':'Тело ролика здесь.'},{'id':'cta','spoken_text':'Сохрани сейчас.'}]}
        row={'beat_id':'body','mode':'S','source_start':0,'source_end':1}
        rows=[row,dict(row),dict(row,mode='A'),dict(row,mode='V'),dict(row),dict(row,beat_id='cta',mode='A')]
        words=[{'word':w,'start':i*.2,'end':i*.2+.1} for i,w in enumerate(['Тело','ролика','здесь.'])]
        words += [{'word':'Сохрани','start':5,'end':5.5},{'word':'сейчас.','start':5.5,'end':5.9}]
        shots=timed_shots({'duration':6,'script':script,'direction':{'shots':rows}},{'word_segments':words})
        self.assertEqual([s['plan_index'] for s in shots],list(range(6)))


if __name__=='__main__':unittest.main()
