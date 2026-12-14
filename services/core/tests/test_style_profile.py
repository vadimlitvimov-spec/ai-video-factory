import copy,importlib.util,json,unittest,tempfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('style_profile',ROOT/'scripts/style_profile.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class StyleProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.good=json.loads((ROOT/'profiles/ai-tech/1.0.0/examples/specimen-job.json').read_text(encoding='utf-8'))
    def reject(self,mutation,code):
        j=copy.deepcopy(self.good);mutation(j);self.assertIn(code,[e['code'] for e in m.validate_job(j)])
    def test_complete_specimen(self): self.assertEqual([],m.validate_job(self.good))
    def test_exact_version(self):
        with self.assertRaises(ValueError): m.load_profile('latest')
    def test_hash_tamper(self): self.reject(lambda j:j['style_profile'].update(sha256='0'*64),'profile_pin')
    def test_frozen_style_member_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);profile=ROOT/'profiles/ai-tech/1.0.0'
            lock=json.loads((profile/'profile.lock.json').read_text(encoding='utf-8'))
            self.assertTrue(lock.get('bundle'))
            for rel in list(lock['bundle'])+['profiles/ai-tech/1.0.0/profile.json','profiles/ai-tech/1.0.0/profile.lock.json']:
                dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dest)
            m.load_profile('1.0.0',root=root)
            with (root/'profiles/ai-tech/1.0.0/tokens.json').open('a',encoding='utf-8') as f:f.write('\n ')
            with self.assertRaisesRegex(ValueError,'Frozen profile member changed'):m.load_profile('1.0.0',root=root)
    def test_bundle_pin_tamper(self): self.reject(lambda j:j['style_profile'].update(bundle_sha256='0'*64),'profile_pin')
    def test_changed_object(self): self.reject(lambda j:j['scenes'][1]['proof'].update(result_object_id='B18'),'proof_identity')
    def test_waiting_is_not_result(self): self.reject(lambda j:j['scenes'][1]['proof'].update(result_state='loading'),'proof_incomplete')
    def test_synthetic_evidence(self): self.reject(lambda j:j['scenes'][1]['proof'].update(capture_kind='drawn_ui'),'proof_synthetic')
    def test_causality(self): self.reject(lambda j:j['scenes'][1]['proof'].update(event_order=['result','action']),'proof_order')
    def test_wrong_asset(self): self.reject(lambda j:j['assets'][0].update(sha256='0'*64),'asset_integrity')
    def test_missing_read_time(self): self.reject(lambda j:j['scenes'][0].update(hold_s=.3),'reading_hold')
    def test_timeline_gap(self): self.reject(lambda j:j['scenes'][1].update(start_s=10),'timeline_gap')
    def test_missing_payoff(self): self.reject(lambda j:j['promises'][0].update(payoff_scene='absent'),'promise_unpaid')
    def test_intervals_union(self): self.assertAlmostEqual(.4,m.coverage([[10,30],[20,40],[40,50],[10,30]],100))
    def test_out_of_range(self):
        with self.assertRaises(ValueError): m.coverage([[90,110]],100)
    def test_nan(self):
        with self.assertRaises(ValueError): m.coverage([[0,float('nan')]],100)
    def test_specimen_cannot_claim_production(self): self.reject(lambda j:j.update(kind='production'),'audio_gate')
    def test_four_research_sources_required(self): self.reject(lambda j:j.update(kind='production'),'research_assignment')
if __name__=='__main__':unittest.main()
