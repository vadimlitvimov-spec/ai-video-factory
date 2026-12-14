"""Live fault-test guards are testable without connecting to the service."""
from pathlib import Path
from contextlib import closing
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deploy.acceptance import Acceptance, GENERATION_RESERVE_SECONDS, PHASES, main


class AcceptanceGuardTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/'images.sqlite3'
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('CREATE TABLE jobs (id TEXT, prompt_id TEXT, current_index INTEGER)')
            db.execute('INSERT INTO jobs VALUES (?,?,?)',('job1',None,0))
            db.commit()
        self.runner=Acceptance.__new__(Acceptance)
        self.runner.args=SimpleNamespace(database=str(self.path))
        self.status={'gpu':{'state':'ready','allocated':True,'active_since':time.time()-60,
                            'hard_deadline':time.time()+7140,'last_used':time.time()},'jobs':[],
                     'settings':{'idle_timeout':180}}
        self.runner.status=Mock(return_value=self.status)

    def tearDown(self):
        self.directory.cleanup()

    def test_fault_phase_refuses_cold_gpu(self):
        self.status['gpu']['state']='off'
        with self.assertRaises(AssertionError): self.runner.require_warm_idle_gpu()

    def test_fault_phase_refuses_gpu_near_idle_shutdown(self):
        self.status['gpu']['last_used']=time.time()-175
        with self.assertRaises(AssertionError): self.runner.require_warm_idle_gpu()

    def test_fault_phase_refuses_existing_work(self):
        self.status['jobs']=[{'status':'generating'}]
        with self.assertRaises(AssertionError): self.runner.require_warm_idle_gpu()

    def test_manual_mode_accepts_none_idle_and_old_last_used(self):
        self.status['settings']['idle_timeout']=None
        self.status['gpu']['last_used']=time.time()-3600
        self.assertIs(self.runner.require_warm_idle_gpu(),self.status)

    def test_manual_mode_accepts_none_idle_without_last_used(self):
        self.status['settings']['idle_timeout']=None
        self.status['gpu'].pop('last_used')
        self.assertIs(self.runner.require_warm_idle_gpu(),self.status)

    def test_ready_without_allocated_resource_is_rejected(self):
        self.status['gpu']['allocated']=False
        with self.assertRaisesRegex(AssertionError,'Start GPU manually'):
            self.runner.require_allocated_gpu()

    def test_every_generation_phase_refuses_cold_gpu_before_request(self):
        self.status['gpu'].update(state='off',allocated=False)
        self.runner.call=Mock()
        for phase in PHASES:
            with self.subTest(phase=phase),self.assertRaises(AssertionError):
                getattr(self.runner,phase)()
        self.runner.call.assert_not_called()

    def test_submit_rechecks_gpu_before_each_task(self):
        self.runner.require_allocated_gpu()
        self.status['gpu'].update(state='off',allocated=False)
        self.runner.call=Mock()
        with self.assertRaises(AssertionError):
            self.runner.submit('next',{'prompt':'neutral test'})
        self.runner.call.assert_not_called()

    def test_generating_is_allowed_only_for_following_queue_submit(self):
        self.status['gpu']['state']='generating'
        with self.assertRaises(AssertionError):
            self.runner.require_allocated_gpu()
        self.assertIs(self.runner.require_allocated_gpu(allow_generating=True),self.status)

    def test_emergency_deadline_must_leave_job_and_cleanup_reserve(self):
        self.status['gpu']['hard_deadline']=time.time()+GENERATION_RESERVE_SECONDS-1
        with self.assertRaisesRegex(AssertionError,'emergency deadline'):
            self.runner.require_allocated_gpu()

    def test_deadline_falls_back_to_original_start_plus_max_runtime(self):
        self.status['gpu'].pop('hard_deadline')
        self.status['gpu']['max_runtime']=7200
        self.assertIs(self.runner.require_allocated_gpu(),self.status)
        self.status['gpu']['max_runtime']=60
        with self.assertRaisesRegex(AssertionError,'emergency deadline'):
            self.runner.require_allocated_gpu()

    def test_missing_or_nonfinite_hard_deadline_is_rejected(self):
        for value in (None,float('nan'),float('inf')):
            with self.subTest(deadline=value):
                self.status['gpu']['hard_deadline']=value
                with self.assertRaises(AssertionError): self.runner.require_allocated_gpu()

    def test_changed_gpu_session_is_rejected(self):
        self.runner.require_allocated_gpu()
        self.status['gpu']['active_since']+=1
        with self.assertRaisesRegex(AssertionError,'session changed'):
            self.runner.require_allocated_gpu()

    def test_lifecycle_and_settings_mutations_are_blocked_before_http(self):
        self.runner.client=Mock()
        for method,path in [('POST','/gpu/start'),('POST','/gpu/stop'),('PATCH','/settings')]:
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'controlled manually'):
                self.runner.call(method,path,json={})
        self.runner.client.request.assert_not_called()

    def test_removed_lifecycle_cli_phases_cannot_instantiate_runner(self):
        for phase in ('stop','restart','idle','shutdown_cancel'):
            with self.subTest(phase=phase),patch('sys.argv',['acceptance.py',phase]),patch('sys.stderr'),patch('deploy.acceptance.Acceptance') as runner:
                with self.assertRaises(SystemExit) as error: main()
                self.assertEqual(error.exception.code,2)
                runner.assert_not_called()

    def test_base_is_warm_and_keeps_duplicate_click_check(self):
        self.status['settings']['idle_timeout']=None
        self.runner.state={'jobs':{}}
        self.runner.params=Mock(return_value={'prompt':'neutral test'})
        self.runner.call=Mock(return_value={'id':'same-job','status':'queued'})
        self.runner.save=Mock()
        self.runner.wait_job=Mock(return_value={'observed_gpu_states':['generating','ready']})
        self.runner.verify_outputs=Mock()
        result=self.runner.base()
        self.assertTrue(result['idempotency'])
        self.assertFalse(result['cold_start_test'])
        self.assertEqual(result['gpu_control'],'manual')
        self.assertEqual(self.runner.call.call_count,2)
        self.assertTrue(all(call.args[:2]==('POST','/jobs') for call in self.runner.call.call_args_list))

    def test_read_only_acceptance_requires_actual_prompt_id(self):
        self.assertEqual(self.runner.accepted_prompt('job1'),(False,0))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('UPDATE jobs SET prompt_id=? WHERE id=?',('accepted','job1'))
            db.commit()
        self.assertEqual(self.runner.accepted_prompt('job1'),(True,0))

    def test_generating_status_alone_does_not_pass_active_test(self):
        generating={'gpu':{'state':'generating'},'jobs':[{'id':'job1','status':'generating'}]}
        completed={'gpu':{'state':'ready'},'jobs':[{'id':'job1','status':'completed'}]}
        self.runner.status=Mock(side_effect=[generating,completed])
        self.runner.pause=Mock()
        with self.assertRaisesRegex(AssertionError,'inconclusive'):
            self.runner.wait_active_job('job1')
        self.runner.pause.assert_called_once()


if __name__=='__main__': unittest.main()
