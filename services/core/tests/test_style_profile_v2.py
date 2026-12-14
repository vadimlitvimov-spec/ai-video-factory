import copy,importlib.util,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('style_profile_v2',ROOT/'scripts/style_profile_v2.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class V2ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.good=json.loads((ROOT/'profiles/ai-tech/2.0.1/examples/specimen-job.json').read_text(encoding='utf8'))
    def reject(self,mutation,code):
        j=copy.deepcopy(self.good);mutation(j);self.assertIn(code,[e['code'] for e in m.validate_job(j)])
    def test_complete_specimen(self):self.assertEqual([],m.validate_job(self.good))
    def test_continued_motion_does_not_require_static_hold(self):
        j=copy.deepcopy(self.good)
        for s in j['scenes']:s['hold_s']=0
        self.assertEqual([],m.validate_job(j))
    def test_pin(self):self.reject(lambda j:j['style_profile'].update(bundle_sha256='0'*64),'profile_pin')
    def test_missing_window(self):self.reject(lambda j:j['scenes'][0].update(reading_windows=[]),'reading_window')
    def test_undeclared_target(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(target='missing'),'reading_target')
    def test_insufficient_window(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(end_s=1.1),'reading_time')
    def test_beyond_cut(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(end_s=9),'reading_time')
    def test_nan(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(start_s=float('nan')),'reading_time')
    def test_floor(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(min_read_s=.1),'reading_budget')
    def test_long_text(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(content='word '*60),'reading_budget')
    def test_review_not_declaration(self):self.reject(lambda j:j['scenes'][0]['reading_windows'][0].update(review_status='declared'),'reading_review')
    def test_required_target(self):self.reject(lambda j:j['scenes'][0]['required_reading_targets'].append('missing'),'reading_missing_target')
    def test_layer_motion_owner(self):self.reject(lambda j:j['scenes'][0]['layers'][0].pop('motion_owner'),'layer_field')
    def test_duplicate_layer(self):self.reject(lambda j:j['scenes'][0]['layers'].append(j['scenes'][0]['layers'][0]),'layer_id')
    def test_changed_object(self):self.reject(lambda j:j['scenes'][5]['proof'].update(result_object_id='other'),'proof_identity')
    def test_incomplete_result(self):self.reject(lambda j:j['scenes'][5]['proof'].update(result_state='loading'),'proof_incomplete')
    def test_drawn_proof(self):self.reject(lambda j:j['scenes'][5]['proof'].update(capture_kind='drawn_ui'),'proof_synthetic')
    def test_no_log(self):self.reject(lambda j:j['scenes'][5]['proof'].update(run_log='absent.json'),'proof_log')
    def test_causality(self):self.reject(lambda j:j['scenes'][5]['proof'].update(event_order=['result','action']),'proof_order')
    def test_changed_asset(self):self.reject(lambda j:j['assets'][0].update(sha256='0'*64),'asset_integrity')
    def test_timeline_gap(self):self.reject(lambda j:j['scenes'][1].update(start_s=2.5),'timeline_gap')
    def test_production_needs_placement(self):self.reject(lambda j:j.update(kind='production'),'platform_gate')
    def test_production_needs_voice_review(self):self.reject(lambda j:j.update(kind='production'),'audio_gate')
    def test_production_needs_research(self):self.reject(lambda j:j.update(kind='production'),'research_assignment')
if __name__=='__main__':unittest.main()
