"""Real PostgreSQL integration tests in disposable, isolated stage-7 schemas."""
import concurrent.futures
import dataclasses
import json
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

import psycopg
from psycopg import sql

from factory.config import Settings
from factory.contracts import Intake, digest, validate_result, youtube_url
from factory.files import artifact, atomic_json, read_result
from factory.store import Conflict, LeaseLost, Store

ROOT = Path('/opt/video-factory')


class ControlPlaneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='stage7-test-')
        self.settings = dataclasses.replace(Settings(), schema='stage7_test_' + uuid.uuid4().hex[:12], root=Path(self.temp.name))
        self.store = Store(self.settings)
        self.store.migrate(ROOT/'infra/production.sql')
        self.profile = json.loads((ROOT/'profiles/donor-adaptation/1.0.1/profile.json').read_text())
        self.store.account('primary','/not-used-by-fixture','ready', capacity=2)

    def tearDown(self):
        # Only a generated test schema is ever dropped, never production/voice_bridge.
        self.assertTrue(self.settings.schema.startswith('stage7_test_'))
        with psycopg.connect(self.settings.dsn) as c:
            c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.settings.schema)))
        self.temp.cleanup()

    def enqueue(self, count=1, key='test'):
        return self.store.enqueue([{'donor_url':'https://youtube.com/shorts/xhhwFqxA4_c'} for _ in range(count)], key, self.profile)['job_ids']

    def complete(self, claim):
        self.store.finish(claim['token'], {'path':claim['key']+'.json', 'sha256':digest(claim['key'])}, {'fixture':True})

    def test_youtube_only(self):
        expected = ('https://www.youtube.com/watch?v=xhhwFqxA4_c','xhhwFqxA4_c')
        for url in ['https://youtu.be/xhhwFqxA4_c?t=5','https://www.youtube.com/shorts/xhhwFqxA4_c','https://youtube.com/watch?v=xhhwFqxA4_c&list=foo']:
            self.assertEqual(youtube_url(url), expected)
        for url in ['https://youtube.com.evil.test/watch?v=xhhwFqxA4_c','https://youtube.com@127.0.0.1/watch?v=xhhwFqxA4_c',
                    'file:///etc/passwd','https://youtube.com/playlist?list=x','http://youtu.be/xhhwFqxA4_c','https://youtube.com:8443/watch?v=xhhwFqxA4_c']:
            with self.assertRaises(ValueError): youtube_url(url)
        with self.assertRaises(ValueError): Intake.model_validate({'topic':'some idea'})

    def test_batch_independence_idempotency_and_profile_pin(self):
        jobs = self.enqueue(3)
        self.assertEqual(len(set(jobs)), 3)
        self.assertEqual(self.enqueue(3), jobs)
        with self.assertRaises(Conflict): self.enqueue(1)
        original = self.store.get(jobs[0])['manifest']
        self.profile['voice']['speed'] = 2
        self.assertEqual(self.store.get(jobs[0])['manifest'], original)
        self.assertEqual(original['profile']['voice']['speed'], 1.0)
        self.assertEqual(original['output_kind'], 'production_plan')
        self.assertEqual(len(original['executor_sha256']), 64)

    def test_batch_order_over_ten_inputs(self):
        jobs = self.enqueue(12)
        self.assertEqual(self.enqueue(12), jobs)

    def test_atomic_batch_rollback(self):
        with self.assertRaises(ValueError):
            self.store.enqueue([{'donor_url':'https://youtu.be/xhhwFqxA4_c'},{'donor_url':'https://evil.test/a'}], 'bad', self.profile)
        self.assertEqual(self.store.listing(), [])

    def test_concurrent_claim_and_resource_cap(self):
        self.enqueue(3)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            claims = list(pool.map(self.store.claim, [f'w{i}' for i in range(8)]))
        self.assertEqual(sum(c is not None for c in claims), 1)
        winner = next(c for c in claims if c)
        self.complete(winner)
        following = self.store.claim('next')
        self.assertNotEqual(following['job_id'], winner['job_id'])

    def test_expired_lease_fencing_and_restart(self):
        self.enqueue()
        first = self.store.claim('old')
        with self.store.tx() as c:
            c.execute("UPDATE stages SET lease_until=now()-interval '1 second' WHERE token=%s", (first['token'],))
        restarted = Store(self.settings)
        second = restarted.claim('new')
        self.assertEqual(first['job_id'], second['job_id'])
        self.assertNotEqual(first['token'], second['token'])
        self.assertFalse(self.store.heartbeat(first['token']))
        with self.assertRaises(LeaseLost): self.complete(first)
        self.complete(second)
        self.assertEqual(restarted.get(first['job_id'])['stages'][0]['state'], 'succeeded')

    def test_pause_resume_cancel_fences_live_worker(self):
        job = self.enqueue()[0]
        claim = self.store.claim('worker')
        self.store.control(job, 'pause')
        self.assertFalse(self.store.heartbeat(claim['token']))
        self.assertIsNone(self.store.claim('other'))
        self.store.control(job, 'resume')
        next_claim = self.store.claim('new')
        self.store.control(job, 'cancel')
        with self.assertRaises(LeaseLost): self.complete(next_claim)
        with self.assertRaises(Conflict): self.store.control(job, 'resume')
        self.assertIsNone(self.store.claim('other'))

    def test_failed_step_retry_keeps_successful_checkpoint(self):
        job = self.enqueue()[0]
        first = self.store.claim('a'); self.complete(first)
        second = self.store.claim('b'); self.store.fail(second['token'], 'controlled failure')
        self.assertEqual(self.store.get(job)['state'], 'failed')
        self.store.control(job, 'retry')
        new = self.store.claim('c')
        self.assertEqual(new['key'], 'inspect')
        self.assertEqual(self.store.get(job)['stages'][0]['attempts'], 1)

    def test_account_failover_and_both_wait(self):
        job = self.enqueue()[0]
        self.complete(self.store.claim('a')); self.complete(self.store.claim('a'))
        self.store.account('secondary','/fixture-second','ready', capacity=1)
        first = self.store.claim('role')
        self.assertEqual(first['route'], 'primary')
        self.store.fail(first['token'], 'controlled quota', 'quota')
        second = self.store.claim('role')
        self.assertEqual(second['route'], 'secondary')
        self.store.fail(second['token'], 'controlled auth', 'auth')
        self.assertIsNone(self.store.claim('role'))
        self.assertEqual(self.store.get(job)['state'], 'waiting_account')
        self.store.account('primary','/fixture','ready')
        self.assertEqual(self.store.claim('role')['route'], 'primary')

    def test_paid_uncertainty_does_not_dispatch_twice(self):
        self.enqueue()
        first = self.store.claim('voice-wrapper-fixture')
        intent = self.store.provider_intent(first['token'], 'fixture-provider', 'same-input')
        self.store.provider_dispatch(first['token'], intent['id'])
        self.store.provider_result(intent['id'], None, uncertain=True)
        with self.store.tx() as c:
            c.execute("UPDATE stages SET lease_until=now()-interval '1 second' WHERE token=%s", (first['token'],))
        second = self.store.claim('after-crash')
        reused = self.store.provider_intent(second['token'], 'fixture-provider', 'same-input')
        self.assertEqual(reused['id'], intent['id'])
        self.assertEqual(reused['state'], 'uncertain')
        with self.assertRaises(Conflict): self.store.provider_dispatch(second['token'], reused['id'])
        self.store.provider_result(reused['id'], 'reconciled-external-id', {'file':'fixture'})
        self.assertEqual(self.store.provider_intent(second['token'], 'fixture-provider', 'same-input')['state'], 'succeeded')

    def test_artifact_corruption_and_traversal(self):
        path = self.settings.root/'source.mp4'; path.write_bytes(b'fixture video')
        child = artifact(self.settings.root, path)
        output = self.settings.root/'result.json'; atomic_json(output, {'artifacts':[child]})
        ref = artifact(self.settings.root, output)
        read_result(self.settings.root, ref)
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError): read_result(self.settings.root, ref)
        with self.assertRaises(ValueError): read_result(self.settings.root, {'path':'../secrets','sha256':'x'})

    def test_direction_rejects_donor_constant_split(self):
        script = {'beats':[{'id':str(i),'source_start':i*5,'source_end':i*5+5} for i in range(6)]}
        shots = [{'beat_id':str(i),'mode':'S','source_start':i*5,'source_end':i*5+5,'reason':'fixture'} for i in range(6)]
        data = {'rationale':'fixture','shots':shots,'cleanup_instructions':[],'uncertainties':[]}
        with self.assertRaises(ValueError): validate_result('direction', data, 30, script)
        for shot, mode in zip(shots, ['A','V','S','V','A','A']): shot['mode'] = mode
        validate_result('direction', data, 30, script)
        shots[0]['source_end'] = 7
        with self.assertRaises(ValueError): validate_result('direction', data, 30, script)

    def test_three_job_dag_to_handoff_and_usage_isolation(self):
        jobs = self.enqueue(3)
        seen = set()
        while True:
            claims = []
            for i in range(4):
                claim = self.store.claim('fixture-'+str(i))
                if claim: claims.append(claim)
            if not claims: break
            self.assertLessEqual(sum(c['resource']=='codex' for c in claims), 2)
            self.assertLessEqual(sum(c['resource']=='media' for c in claims), 1)
            for claim in claims:
                identity = (str(claim['job_id']),claim['key'])
                self.assertNotIn(identity, seen)
                seen.add(identity)
                for dep in claim['dep_outputs'].values():
                    self.assertEqual(dep['fixture_job'], str(claim['job_id']))
                self.store.finish(claim['token'], {'fixture_job':str(claim['job_id']), 'fixture_stage':claim['key']}, {'input_tokens':11,'output_tokens':7})
        self.assertEqual(len(seen), 21)
        for job in jobs:
            self.assertEqual({key for ident, key in seen if ident == job and (key == 'script' or key.startswith('writer_'))}, {'script'})
            self.assertEqual({key for ident, key in seen if ident == job and (key == 'direction' or key.startswith('director_'))}, {'direction'})
        for job in jobs:
            state = self.store.get(job)
            self.assertEqual(state['state'], 'ready_for_production')
            self.assertFalse(state['manifest']['final_video_ready'])
            self.assertTrue(all(s['attempts']==1 for s in state['stages']))
        with self.store.tx() as c:
            usage = c.execute("SELECT sum((usage->>'input_tokens')::int) n FROM attempts").fetchone()['n']
            self.assertEqual(usage, 21*11)

    def test_upstream_revision_invalidates_descendants_only(self):
        job = self.enqueue()[0]
        for _ in range(3): self.complete(self.store.claim('fixture'))
        writer = self.store.claim('fixture')
        result = self.store.rerun(job, 'audit', 'Correct source observation')
        self.assertNotIn('acquire', result['invalidated'])
        self.assertNotIn('inspect', result['invalidated'])
        self.assertIn('handoff', result['invalidated'])
        self.assertFalse(self.store.heartbeat(writer['token']))
        with self.assertRaises(LeaseLost): self.complete(writer)
        state = {s['key']:s for s in self.store.get(job)['stages']}
        self.assertEqual(state['inspect']['state'], 'succeeded')
        self.assertEqual(state['audit']['state'], 'pending')
        revised = self.store.claim('revised')
        self.assertEqual(revised['key'], 'audit')
        self.assertEqual(revised['spec']['revision_context'], ['Correct source observation'])

    def test_worker_rejects_unpinned_code_before_handler(self):
        from factory.worker import work_once
        job = self.enqueue()[0]
        with self.store.tx() as c:
            c.execute("UPDATE jobs SET manifest=jsonb_set(manifest,'{executor_sha256}',%s::jsonb) WHERE id=%s", (json.dumps('wrong-release'), job))
        work_once(self.store, 'release-fixture', threading.Event())
        result = self.store.get(job)
        self.assertEqual(result['state'], 'failed')
        self.assertIn('pinned job revision', result['error'])
        self.assertEqual(result['stages'][0]['state'], 'failed')

    def test_process_cancellation_terminates_group(self):
        import sys
        from factory.process import run
        cancel = threading.Event()
        errors = []
        directory = self.settings.root
        def execute():
            try:
                run([sys.executable,'-c',"import time; from pathlib import Path; Path('started').touch(); time.sleep(30); Path('finished').touch()"], directory, 40, cancel)
            except RuntimeError as e:
                errors.append(str(e))
        thread = threading.Thread(target=execute)
        thread.start()
        deadline = time.monotonic()+5
        while not (directory/'started').exists() and time.monotonic()<deadline: time.sleep(.05)
        self.assertTrue((directory/'started').exists())
        cancel.set()
        thread.join(8)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ['lease_lost'])
        self.assertFalse((directory/'finished').exists())


if __name__ == '__main__': unittest.main()
