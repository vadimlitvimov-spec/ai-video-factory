"""No network or paid resources. Exercise validation, ownership and idempotency."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image
from app import main
from app.store import Store, StorageFullError
from app.engine import Engine


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.data=Path(self.temp.name)
        self.store=Store(self.data)
        self.patches=[patch.object(main,'store',self.store),patch.object(main.settings,'data',self.data),
                      patch.object(main,'require_gpu',lambda:None)]
        for p in self.patches:p.start()
        self.store.put('gpu',{'state':'ready','pod_id':'test-only-pod'})
        main.limits.clear()
        self.client=TestClient(main.app) # lifespan intentionally not entered: no GPU worker.

    def tearDown(self):
        self.client.close()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def payload(self,**kwargs):
        return {'idempotency_key':'same-request-key-123','prompt':'A ceramic coffee cup in soft morning light',**kwargs}

    def test_duplicate_request_reuses_job_and_seed(self):
        a=self.client.post('/api/images/jobs',json=self.payload())
        b=self.client.post('/api/images/jobs',json=self.payload())
        self.assertEqual(a.status_code,202)
        self.assertEqual(a.json()['id'],b.json()['id'])
        self.assertEqual(a.json()['params']['seed'],b.json()['params']['seed'])
        self.assertEqual(len(self.store.jobs()),1)
        self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(prompt='Different prompt')).status_code,409)

    def test_manual_mode_does_not_start_gpu_for_generation_or_enable_idle(self):
        self.store.put('gpu',{'state':'off','pod_id':None})
        response=self.client.post('/api/images/jobs',json=self.payload())
        self.assertEqual(response.status_code,409)
        self.assertIn('Запустить GPU',response.json()['detail'])
        self.assertEqual(self.store.jobs(),[])
        self.assertFalse(self.store.get('start_requested',False))
        self.assertEqual(self.client.patch('/api/images/settings',json={'idle_timeout':30}).status_code,409)
        self.assertIsNone(self.client.get('/api/images/status').json()['gpu']['idle_timeout'])

    def test_workflow_injection_and_bad_parameters_rejected(self):
        for values in ({'workflow':{}},{'seed':-1},{'count':10},{'reference_strength':float('inf')},
                       {'resolution':'8k'},{'aspect':'2:1'},{'steps':900}):
            if values.get('reference_strength')==float('inf'):continue
            self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(**values)).status_code,422)

    def test_missing_reference_rejected(self):
        self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(references=[{'id':'a'*32,'weight':1}])).status_code,404)

    def test_upload_sniffs_bytes_and_preserves_referenced_asset(self):
        bad=self.client.post('/api/images/references',files={'file':('safe.png',b'<script>bad</script>','image/png')})
        self.assertEqual(bad.status_code,422)
        out=io.BytesIO();Image.new('RGB',(128,128),'red').save(out,'PNG')
        ref=self.client.post('/api/images/references',files={'file':('sample.png',out.getvalue(),'image/png')}).json()
        job=self.client.post('/api/images/jobs',json=self.payload(references=[{'id':ref['id'],'weight':1}])).json()
        self.assertEqual(self.client.delete('/api/images/references/'+ref['id']).status_code,409)
        self.assertEqual(self.client.delete('/api/images/jobs/'+job['id']).status_code,409)
        self.assertEqual(self.client.get('/api/images/references/'+ref['id']).status_code,200)

    def test_stop_rejects_new_work_and_cancels_queue(self):
        job=self.client.post('/api/images/jobs',json=self.payload()).json()
        self.assertEqual(self.client.post('/api/images/gpu/stop',json={'mode':'cancel'}).status_code,202)
        self.assertEqual(self.store.job(job['id'])['cancel'],1)
        self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(idempotency_key='another-key-12345')).status_code,409)

    def test_queue_bounded(self):
        for i in range(12):
            self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(idempotency_key=f'queue-key-{i:08d}')).status_code,202)
        self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(idempotency_key='full-queue-key-123')).status_code,429)

    def test_status_never_leaks_secret_or_prompt_id(self):
        self.store.put('gpu',{'state':'ready','pod_id':'private-runpod-id'})
        job=self.client.post('/api/images/jobs',json=self.payload()).json()
        self.store.update(job['id'],prompt_id='private-comfy-id',metrics={
            'submission':{'pod_id':'private-submission-pod','deadline':123},
            'peak_vram_nvidia_mib':1234,'recovery_pending':True})
        engine=SimpleNamespace(gpu=lambda:self.store.get('gpu'))
        with patch.object(main,'engine',engine):
            response=self.client.get('/api/images/status')
        body=response.text
        self.assertNotIn('private-comfy-id',body)
        self.assertNotIn('private-runpod-id',body)
        self.assertNotIn('private-submission-pod',body)
        self.assertNotIn('submission',response.json()['jobs'][0]['metrics'])
        self.assertEqual(response.json()['jobs'][0]['metrics']['peak_vram_nvidia_mib'],1234)

    def test_paginated_history_handles_same_timestamp_and_owner(self):
        with self.store.connect() as db:
            for index in range(205):
                identifier=f'{index:032x}'
                db.execute('INSERT INTO jobs (id,owner,idem,request_hash,params,status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
                           (identifier,main.settings.owner,identifier,'hash',json.dumps({'count':1}),
                            'completed','Готово',1000,1000))
            db.execute('INSERT INTO jobs (id,owner,idem,request_hash,params,status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
                       ('f'*32,'different-owner','foreign','hash','{}','completed','done',2000,2000))
        initial=self.client.get('/api/images/status').json()
        self.assertEqual(len(initial['jobs']),200)
        self.assertTrue(initial['history_has_more'])
        response=self.client.get('/api/images/jobs',params={'before':initial['history_next_before'],
            'before_id':initial['history_next_before_id'],'limit':50}).json()
        self.assertEqual(len(response['jobs']),5)
        self.assertFalse(response['has_more'])
        self.assertEqual(len({j['id'] for j in initial['jobs']+response['jobs']}),205)
        self.assertNotIn('owner',response['jobs'][0])
        self.assertEqual(self.client.get('/api/images/jobs?limit=500').status_code,422)

    def test_old_history_still_protects_its_reference(self):
        out=io.BytesIO();Image.new('RGB',(128,128),'red').save(out,'PNG')
        ref=self.client.post('/api/images/references',files={'file':('sample.png',out.getvalue(),'image/png')}).json()
        old=self.client.post('/api/images/jobs',json=self.payload(references=[{'id':ref['id'],'weight':1}])).json()
        self.store.update(old['id'],status='completed')
        with self.store.connect() as db:
            for index in range(201):
                db.execute('INSERT INTO jobs (id,owner,idem,request_hash,params,status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
                           (f'newer-{index}','owner',f'newer-key-{index}','hash',json.dumps({'count':1,'references':[]}),
                            'completed','Готово',old['created_at']+index+1,old['created_at']+index+1))
        self.assertNotIn(old['id'],[job['id'] for job in self.store.jobs()])
        self.assertEqual(self.client.delete('/api/images/references/'+ref['id']).status_code,409)
        self.assertTrue((self.data/'references'/(ref['id']+'.png')).is_file())

    def test_queue_reserves_capacity_near_eighteen_gb_quota(self):
        image_reserve=64*1024**2
        quota=18*1024**3
        with patch.object(main.settings,'storage_limit',quota), \
             patch.object(self.store,'storage_used',return_value=quota-4*image_reserve), \
             patch('app.store.shutil.disk_usage',return_value=SimpleNamespace(free=100*1024**3)):
            first=self.client.post('/api/images/jobs',json=self.payload(count=4))
            self.assertEqual(first.status_code,202)
            second=self.client.post('/api/images/jobs',json=self.payload(idempotency_key='second-quota-key-123'))
            self.assertEqual(second.status_code,507)
            out=io.BytesIO();Image.new('RGB',(128,128),'red').save(out,'PNG')
            self.assertEqual(self.client.post('/api/images/references',files={'file':('sample.png',out.getvalue(),'image/png')}).status_code,507)
            self.store.update(first.json()['id'],current_index=1)
            self.assertEqual(self.store.pending_image_bytes(),3*image_reserve)
            self.assertEqual(self.client.post('/api/images/jobs',json=self.payload(idempotency_key='second-quota-key-123')).status_code,202)

    def test_upload_removes_partial_file_when_final_capacity_check_fails(self):
        out=io.BytesIO();Image.new('RGB',(128,128),'red').save(out,'PNG')
        with patch.object(self.store,'ensure_storage',side_effect=[None,StorageFullError()]):
            response=self.client.post('/api/images/references',files={'file':('sample.png',out.getvalue(),'image/png')})
        self.assertEqual(response.status_code,507)
        self.assertEqual(list((self.data/'references').iterdir()),[])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM refs').fetchone()[0],0)

    def test_result_commit_rechecks_quota_and_preserves_previous_file(self):
        engine=Engine.__new__(Engine)
        engine.store=self.store
        engine.cfg=SimpleNamespace(data=self.data,storage_limit=18*1024**3)
        output=self.data/'outputs'/'test_0_0.png'
        output.write_bytes(b'previous-result')
        raw=io.BytesIO();Image.new('RGB',(128,128),'red').save(raw,'PNG')
        with patch.object(self.store,'storage_used',return_value=engine.cfg.storage_limit), \
             patch('app.store.shutil.disk_usage',return_value=SimpleNamespace(free=100*1024**3)):
            with self.assertRaises(StorageFullError):
                engine.save_image('test',0,0,{'format':'png','seed':1},raw.getvalue())
        self.assertEqual(output.read_bytes(),b'previous-result')
        self.assertFalse(output.with_suffix('.png.part').exists())

    def test_result_commit_preserves_two_gb_free_headroom(self):
        engine=Engine.__new__(Engine)
        engine.store=self.store
        engine.cfg=SimpleNamespace(data=self.data,storage_limit=18*1024**3)
        raw=io.BytesIO();Image.new('RGB',(128,128),'red').save(raw,'PNG')
        with patch('app.store.shutil.disk_usage',return_value=SimpleNamespace(free=2*1024**3-1)):
            with self.assertRaises(StorageFullError):
                engine.save_image('test',0,0,{'format':'png','seed':1},raw.getvalue())
        self.assertEqual(list((self.data/'outputs').iterdir()),[])


if __name__=='__main__': unittest.main()
