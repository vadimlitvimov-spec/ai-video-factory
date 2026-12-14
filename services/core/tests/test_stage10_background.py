import json,unittest
from pathlib import Path
from unittest.mock import patch
from psycopg.types.json import Jsonb
from factory.files import artifact,atomic_json
from factory.production_contracts import validate_crops
from factory.executor_patch import authorize_background,permission,BACKGROUND_SOURCE_SHA,RENDER_ALLOWED,EVENT
from factory.store import Conflict
import test_stage8_executor_patch as fixture


class BackgroundAdoptionTests(unittest.TestCase):
    def setUp(self):
        fixture.ExecutorPatchTests.setUp(self)
        self.version_patch.stop()
        p=patch('factory.executor_patch.VERSION','8.1.1');p.start();self.addCleanup(p.stop)
        self.original['executor_sha256']=BACKGROUND_SOURCE_SHA
        self.original['software_version']='8.1.0'
        with self.s.tx() as c:
            c.execute('DELETE FROM provider_calls WHERE job_id=%s',(self.job,))
            c.execute("UPDATE jobs SET state='completed',manifest=%s,payload=payload||%s WHERE id=%s",(Jsonb(self.original),Jsonb({'revision':{'parent_job':'fixture'}}),self.job))
            for row in self.s.get(self.job)['stages']:
                p=self.base/(row['key']+'.json');atomic_json(p,{'artifacts':[],'execution':{'sha256':BACKGROUND_SOURCE_SHA}})
                c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key=%s",(Jsonb(artifact(self.base,p)),self.job,row['key']))
        p=self.base/'texture.png';p.write_bytes(b'fixture-texture')
        atomic_json(self.base/'repair.json',{'policy':'donor-texture-v1','artifacts':[artifact(self.base,p)],'clips':[]})
        self.repair=artifact(self.base,self.base/'repair.json')
    tearDown=fixture.ExecutorPatchTests.tearDown

    def test_preserves_manifest_history_and_paid_scope(self):
        before=self.s.get(self.job)
        proof=authorize_background(self.s,self.job,self.repair,'User rejects source background loss')
        self.assertEqual(proof,authorize_background(self.s,self.job,self.repair,'Again'))
        self.assertEqual(before['manifest'],self.s.get(self.job)['manifest'])
        self.assertEqual(before['stages'],self.s.get(self.job)['stages'])
        self.assertEqual(proof['allowed_stages'],list(RENDER_ALLOWED))
        self.s.rerun(self.job,'compose','Scene correction')
        self.assertEqual(self.s.claim('background-fixture')['execution'],proof)

    def test_modified_repair_or_source_cannot_be_adopted(self):
        (self.base/'texture.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):authorize_background(self.s,self.job,self.repair,'No')
        self.assertIsNone(permission(self.s,self.s.get(self.job)))

    def test_manifest_or_event_tampering_invalidates_adoption(self):
        authorize_background(self.s,self.job,self.repair,'Valid')
        with self.s.tx() as c:
            c.execute("UPDATE events SET data=jsonb_set(data,'{to_sha256}','\"wrong\"') WHERE type=%s",(EVENT,))
        self.assertIsNone(permission(self.s,self.s.get(self.job)))

    def test_new_crops_cannot_omit_background_or_distort_the_picture(self):
        c={'shot_index':0,'x':0,'y':0,'width':1080,'height':848,'preserves_action':'test','excluded_host_captions':'test'}
        args=({'crops':[c],'issues':[]},[{'mode':'S'}],1080,1920)
        with self.assertRaises(ValueError):validate_crops(*args,require_scene=True)
        c['scene']={'background_frame':0,'background_rect':[0,0,1080,180],'picture_xywh':[0,0,1080,848],'feather_y':[0,0],'rationale':'Original texture'}
        validate_crops(*args,require_scene=True)
        c['scene']['picture_xywh']=[0,0,800,848]
        with self.assertRaises(ValueError):validate_crops(*args,require_scene=True)
