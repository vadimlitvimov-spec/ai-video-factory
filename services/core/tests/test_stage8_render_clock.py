"""Paid checkpoints are immutable across the isolated 25-to-30fps render repair."""
import json, threading, unittest, uuid
from unittest.mock import patch
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import artifact,atomic_json
from factory.store import Conflict
from factory.executor_patch import authorize,authorize_render,permission,RENDER_SOURCE_SHA,RENDER_ALLOWED,EVENT
from factory.media_normalize import plan
from factory.worker import work_once
import test_stage8_executor_patch as legacy


class RenderAdoptionTests(unittest.TestCase):
    def setUp(self):
        legacy.ExecutorPatchTests.setUp(self)
        with patch('factory.executor_patch.code_revision',return_value=RENDER_SOURCE_SHA):
            previous=authorize(self.s,self.job,'Fixture prior audio fix')
        self.version_patch.stop()
        self.current_version=patch('factory.executor_patch.VERSION','8.0.10')
        self.current_version.start();self.addCleanup(self.current_version.stop)
        video=self.base/'avatar.mp4';video.write_bytes(b'immutable paid avatar')
        out=self.base/'avatar.json'
        atomic_json(out,{'execution':previous,'video':artifact(self.base,video),'artifacts':[artifact(self.base,video)]})
        with self.s.tx() as c:
            c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key='avatar'",(Jsonb(artifact(self.base,out)),self.job))
            c.execute("UPDATE provider_calls SET state='succeeded',external_id='same-heygen-video' WHERE id=%s",(self.call,))
            c.execute("INSERT INTO provider_calls(id,job_id,provider,input_hash,state,external_id) VALUES(%s,%s,'elevenlabs_bridge','same-voice','succeeded','same-bridge')",(uuid.uuid4(),self.job))
    def tearDown(self):legacy.ExecutorPatchTests.tearDown(self)
    def test_repair_preserves_paid_outputs_manifest_and_calls(self):
        before=self.s.get(self.job)
        with self.s.tx() as c:calls=c.execute('SELECT * FROM provider_calls ORDER BY id').fetchall()
        adopted=authorize_render(self.s,self.job,'CFR30 derivative, source and voice time unchanged')
        self.assertEqual(adopted['allowed_stages'],list(RENDER_ALLOWED))
        self.assertNotIn('avatar',adopted['allowed_stages'])
        self.assertEqual(adopted,authorize_render(self.s,self.job,'Idempotent'))
        after=self.s.get(self.job)
        self.assertEqual(before['manifest'],after['manifest']);self.assertEqual(before['stages'],after['stages'])
        with self.s.tx() as c:self.assertEqual(calls,c.execute('SELECT * FROM provider_calls ORDER BY id').fetchall())
        revised=self.s.rerun(self.job,'compose','Render clock fix')
        self.assertEqual(set(revised['invalidated']),set(RENDER_ALLOWED))
        claim=self.s.claim('render-clock-fixture');self.assertEqual(claim['key'],'compose')
        self.assertEqual(claim['execution'],adopted)
    def test_tampered_paid_asset_is_rejected(self):
        (self.base/'avatar.mp4').write_bytes(b'changed')
        with self.assertRaises(ValueError):authorize_render(self.s,self.job,'No')
        self.assertIsNone(permission(self.s,self.s.get(self.job)))
    def test_uncertain_payment_or_incomplete_avatar_is_rejected(self):
        with self.s.tx() as c:c.execute("UPDATE provider_calls SET state='uncertain' WHERE id=%s",(self.call,))
        with self.assertRaises(Conflict):authorize_render(self.s,self.job,'No')
        with self.s.tx() as c:
            c.execute("UPDATE provider_calls SET state='succeeded' WHERE id=%s",(self.call,))
            c.execute("UPDATE stages SET state='pending' WHERE key='avatar'")
        with self.assertRaises(Conflict):authorize_render(self.s,self.job,'No')
    def test_missing_chain_or_modified_manifest_invalidates_permission(self):
        authorize_render(self.s,self.job,'Valid')
        job=self.s.get(self.job);job['manifest']['changed']=True
        self.assertIsNone(permission(self.s,job))
        with self.s.tx() as c:
            c.execute("UPDATE events SET data=jsonb_set(data,'{to_sha256}','\"changed\"') WHERE type=%s AND data->>'patch_id'='8.0.8-to-8.0.9-ready-asset'",(EVENT,))
        self.assertIsNone(permission(self.s,self.s.get(self.job)))
    def test_paid_stage_cannot_execute_under_render_only_adoption(self):
        authorize_render(self.s,self.job,'Valid')
        self.s.rerun(self.job,'avatar','Forbidden scope')
        with patch('factory.worker.handle') as handler:
            work_once(self.s,'repair-scope-fixture',threading.Event());handler.assert_not_called()
        self.assertEqual(self.s.get(self.job)['state'],'failed')


class RenderClockTests(unittest.TestCase):
    def source(self,duration=16.92):
        return {'duration_s':duration,'first_source_pts_s':0,'timestamp_uniformity_verified':True}
    def test_25fps_avatar_preserves_clock_and_only_pads_tail(self):
        p=plan(self.source(),16.9505625)
        self.assertEqual(p['frames'],509);self.assertEqual(p['speed'],1)
        self.assertAlmostEqual(p['tail_padding_s'],0.0466666667)
        self.assertNotIn('setpts',p['filter']);self.assertNotIn('atempo',p['filter'])
    def test_long_or_shifted_avatar_is_not_silently_retimed(self):
        for info in [self.source(15),dict(self.source(),first_source_pts_s=.04),dict(self.source(),timestamp_uniformity_verified=False)]:
            with self.assertRaises(ValueError):plan(info,16.95)


if __name__=='__main__':unittest.main()
