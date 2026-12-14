import json,unittest
from unittest.mock import patch
from psycopg.types.json import Jsonb
from factory.files import artifact,atomic_json
from factory.executor_patch import authorize_render,authorize_scene,permission,SCENE_SOURCE_SHA,RENDER_ALLOWED,EVENT
from factory.store import Conflict
import test_stage8_render_clock as clock


class SceneAdoptionTests(unittest.TestCase):
    def setUp(self):
        clock.RenderAdoptionTests.setUp(self)
        with patch('factory.executor_patch.code_revision',return_value=SCENE_SOURCE_SHA):
            previous=authorize_render(self.s,self.job,'Fixture previous render repair')
        self.current_version.stop()
        version=patch('factory.executor_patch.VERSION','8.0.11');version.start();self.addCleanup(version.stop)
        with self.s.tx() as c:
            for key in RENDER_ALLOWED:
                output=self.base/(key+'.json');atomic_json(output,{'execution':previous,'artifacts':[]})
                c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key=%s",(Jsonb(artifact(self.base,output)),self.job,key))
            c.execute("UPDATE jobs SET state='completed' WHERE id=%s",(self.job,))
    def tearDown(self):clock.RenderAdoptionTests.tearDown(self)

    def test_completed_delivery_and_paid_checkpoints_preserved_before_explicit_rerun(self):
        before=self.s.get(self.job)
        with self.s.tx() as c:calls=c.execute('SELECT * FROM provider_calls ORDER BY id').fetchall()
        adopted=authorize_scene(self.s,self.job,'User reports a hard split-background boundary')
        self.assertEqual(adopted['allowed_stages'],list(RENDER_ALLOWED))
        self.assertEqual(adopted,authorize_scene(self.s,self.job,'Idempotent'))
        after=self.s.get(self.job)
        self.assertEqual(before['manifest'],after['manifest']);self.assertEqual(before['stages'],after['stages'])
        with self.s.tx() as c:self.assertEqual(calls,c.execute('SELECT * FROM provider_calls ORDER BY id').fetchall())
        revised=self.s.rerun(self.job,'compose','Scene join correction')
        self.assertEqual(set(revised['invalidated']),set(RENDER_ALLOWED))
        claim=self.s.claim('scene-repair-fixture');self.assertEqual(claim['key'],'compose')
        self.assertEqual(claim['execution'],adopted)
        self.assertTrue((self.base/'delivery.json').is_file())

    def test_tampered_paid_source_or_completed_output_is_rejected(self):
        for name in ['avatar.mp4','delivery.json']:
            original=(self.base/name).read_bytes();(self.base/name).write_bytes(b'changed')
            with self.assertRaises(ValueError):authorize_scene(self.s,self.job,'No')
            (self.base/name).write_bytes(original)

    def test_full_adoption_chain_is_validated(self):
        authorize_scene(self.s,self.job,'Valid')
        with self.s.tx() as c:
            c.execute("UPDATE events SET data=jsonb_set(data,'{to_sha256}','\"changed\"') WHERE type=%s AND data->>'patch_id'='8.0.8-to-8.0.9-ready-asset'",(EVENT,))
        self.assertIsNone(permission(self.s,self.s.get(self.job)))

    def test_uncompleted_job_or_unreconciled_payment_rejected(self):
        with self.s.tx() as c:c.execute("UPDATE jobs SET state='paused' WHERE id=%s",(self.job,))
        with self.assertRaises(Conflict):authorize_scene(self.s,self.job,'No')
        with self.s.tx() as c:
            c.execute("UPDATE jobs SET state='completed' WHERE id=%s",(self.job,))
            c.execute("UPDATE provider_calls SET state='uncertain' WHERE id=%s",(self.call,))
        with self.assertRaises(Conflict):authorize_scene(self.s,self.job,'No')
