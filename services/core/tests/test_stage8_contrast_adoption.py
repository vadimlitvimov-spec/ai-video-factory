import unittest
from unittest.mock import patch
from psycopg.types.json import Jsonb
from factory.files import artifact,atomic_json
from factory.executor_patch import authorize_scene,authorize_contrast,permission,CONTRAST_SOURCE_SHA,RENDER_ALLOWED,EVENT
from factory.store import Conflict
import test_stage8_scene_adoption as scene


class ContrastAdoptionTests(unittest.TestCase):
    def setUp(self):
        scene.SceneAdoptionTests.setUp(self)
        with patch('factory.executor_patch.code_revision',return_value=CONTRAST_SOURCE_SHA):
            previous=authorize_scene(self.s,self.job,'Fixture scene repair')
        self.s.rerun(self.job,'compose','Fixture rebuild')
        with self.s.tx() as c:
            output=self.base/'scene-compose.json';atomic_json(output,{'execution':previous,'artifacts':[]})
            c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key='compose'",(Jsonb(artifact(self.base,output)),self.job))
            c.execute("UPDATE jobs SET state='paused' WHERE id=%s",(self.job,))
        v=patch('factory.executor_patch.VERSION','8.0.12');v.start();self.addCleanup(v.stop)
    def tearDown(self):scene.SceneAdoptionTests.tearDown(self)

    def test_paused_scene_repair_keeps_sources_and_excludes_paid_work(self):
        before=self.s.get(self.job)
        proof=authorize_contrast(self.s,self.job,'Readable captions on corrected scene background')
        self.assertEqual(proof,authorize_contrast(self.s,self.job,'Idempotent'))
        self.assertEqual(proof['allowed_stages'],list(RENDER_ALLOWED))
        after=self.s.get(self.job)
        self.assertEqual(before['manifest'],after['manifest']);self.assertEqual(before['stages'],after['stages'])
        self.s.rerun(self.job,'compose','Apply contrast')
        self.assertEqual(self.s.claim('contrast-fixture')['execution'],proof)

    def test_older_chain_tampering_invalidates_latest_permission(self):
        authorize_contrast(self.s,self.job,'Valid')
        with self.s.tx() as c:
            c.execute("UPDATE events SET data=jsonb_set(data,'{to_sha256}','\"changed\"') WHERE type=%s AND data->>'patch_id'='8.0.9-to-8.0.10-avatar-render-clock'",(EVENT,))
        self.assertIsNone(permission(self.s,self.s.get(self.job)))

    def test_tampered_avatar_or_running_job_cannot_adopt(self):
        p=self.base/'avatar.mp4';old=p.read_bytes();p.write_bytes(b'changed')
        with self.assertRaises(ValueError):authorize_contrast(self.s,self.job,'No')
        p.write_bytes(old)
        with self.s.tx() as c:c.execute("UPDATE jobs SET state='running' WHERE id=%s",(self.job,))
        with self.assertRaises(Conflict):authorize_contrast(self.s,self.job,'No')
