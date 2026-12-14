"""Real DB adoption guard: retain original manifest, checkpoints and provider intent."""
import dataclasses,json,tempfile,threading,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from factory.config import Settings
from factory.files import artifact,atomic_json
from factory.store import Store,Conflict
from factory.executor_patch import authorize,permission,SOURCE_SHA,ALLOWED,EVENT
from factory.worker import work_once


class ExecutorPatchTests(unittest.TestCase):
    def setUp(self):
        self.version_patch=patch('factory.executor_patch.VERSION','8.0.9')
        self.version_patch.start();self.addCleanup(self.version_patch.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.settings=dataclasses.replace(Settings(),schema='stage8_patch_'+uuid.uuid4().hex[:12],root=Path(self.tmp.name))
        self.s=Store(self.settings);self.s.migrate(Path('/opt/video-factory/infra/production.sql'))
        profile=json.loads(self.settings.profile.read_text())
        # These tests exercise historical adoption rules, whose pinned tail has four critics.
        with patch('factory.production_graph.CRITIC_FOCUSES',{f'critic_{i}':'Historical review' for i in range(1,5)}):
            self.job=self.s.enqueue([{'donor_url':'https://youtu.be/08lDzkR6UrA'}],'patch',profile)['job_ids'][0]
        self.base=self.settings.root/self.job;self.base.mkdir()
        j=self.s.get(self.job);self.original=dict(j['manifest'],executor_sha256=SOURCE_SHA,software_version='8.0.8')
        with self.s.tx() as c:
            c.execute("UPDATE jobs SET state='paused',manifest=%s WHERE id=%s",(Jsonb(self.original),self.job))
            for stage in j['stages']:
                if stage['key'] not in ALLOWED:
                    p=self.base/(stage['key']+'.json');atomic_json(p,{'artifacts':[],'fixture':stage['key']})
                    c.execute("UPDATE stages SET state='succeeded',output=%s WHERE job_id=%s AND key=%s",(Jsonb(artifact(self.base,p)),self.job,stage['key']))
            self.call=uuid.uuid4()
            c.execute("INSERT INTO provider_calls(id,job_id,provider,input_hash,state) VALUES(%s,%s,'heygen_avatar_iii','same-audio-intent','prepared')",(self.call,self.job))
    def tearDown(self):
        self.assertTrue(self.settings.schema.startswith('stage8_patch_'))
        with psycopg.connect(self.settings.dsn) as c:c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.settings.schema)))
        self.tmp.cleanup()
    def test_adoption_is_explicit_idempotent_and_does_not_rewrite_paid_inputs(self):
        self.assertIsNone(permission(self.s,self.s.get(self.job)))
        before=self.s.get(self.job)
        result=authorize(self.s,self.job,'Ready audio metadata contract fix; keep original voice.')
        self.assertEqual(result,authorize(self.s,self.job,'Repeat the same adoption'))
        after=self.s.get(self.job)
        self.assertEqual(before['manifest'],after['manifest'])
        self.assertEqual(before['stages'],after['stages'])
        with self.s.tx() as c:
            self.assertEqual(c.execute('SELECT count(*) n FROM events WHERE type=%s',(EVENT,)).fetchone()['n'],1)
            self.assertEqual(c.execute('SELECT id FROM provider_calls').fetchone()['id'],self.call)
        self.s.control(self.job,'resume');claim=self.s.claim('patch-fixture')
        self.assertEqual(claim['key'],'avatar')
        self.assertEqual(claim['execution']['patch_event_id'],result['patch_event_id'])
    def test_modified_checkpoint_aborts_without_authorization(self):
        (self.base/'voice.json').write_text('tampered')
        with self.assertRaises(ValueError):authorize(self.s,self.job,'Attempt')
        self.assertIsNone(permission(self.s,self.s.get(self.job)))
    def test_dispatched_provider_or_incomplete_upstream_is_rejected(self):
        with self.s.tx() as c:c.execute("UPDATE provider_calls SET state='submitted' WHERE id=%s",(self.call,))
        with self.assertRaises(Conflict):authorize(self.s,self.job,'Attempt')
        with self.s.tx() as c:
            c.execute("UPDATE provider_calls SET state='prepared' WHERE id=%s",(self.call,))
            c.execute("UPDATE stages SET state='pending' WHERE job_id=%s AND key='voice'",(self.job,))
        with self.assertRaises(Conflict):authorize(self.s,self.job,'Attempt')
    def test_changed_manifest_or_upstream_rerun_cannot_use_patch(self):
        authorize(self.s,self.job,'Attempt')
        row=self.s.get(self.job);row['manifest']['unexpected']='changed'
        self.assertIsNone(permission(self.s,row))
        self.s.rerun(self.job,'voice','Out of patch scope')
        with patch('factory.worker.handle') as handle:
            work_once(self.s,'patch-fixture',threading.Event());handle.assert_not_called()
        self.assertEqual(self.s.get(self.job)['state'],'failed')

if __name__=='__main__':unittest.main()
