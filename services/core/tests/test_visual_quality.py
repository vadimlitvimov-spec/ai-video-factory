import json, pathlib, tempfile, unittest, sys
local_tools=pathlib.Path(__file__).parent/'pipeline/tools'
sys.path.insert(0,str(local_tools if local_tools.is_dir() else pathlib.Path('/opt/video-factory-own-broll/tools')))
import visual_quality as q

def good(sid='E01'):
 return dict(id=sid,decision='PASS',observed='A concrete calculator button changes the display; the highlighted formula explains the output.',
             issues=[],fix='',**{k:4 for k in q.SCORES})

class QualityTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.d=pathlib.Path(self.tmp.name)
  for name,value in {'broll/index.html':'<html>current</html>','broll/assets/code.svg':'first',
    'broll/timing-resolved.json':json.dumps({'scenes':{'E01':{'start':0,'end':1}}}),'montage.json':'{}','voice/words.txt':'0 0 1 test',
    'script/lite-plan.json':json.dumps({'scenes':[{'id':'E01','mode':'V','sample':'donor'}]}),
    'review/scene-quality/E01.jpg':'evidence','review/donor/E01-1.jpg':'reference'}.items():
   p=self.d/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(value)
 def tearDown(self): self.tmp.cleanup()
 def approve(self):q.write_report(self.d,[good()],True,q.binding(self.d))
 def test_missing_review_blocks(self):
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_pass_with_actual_evidence(self):
  self.approve();self.assertEqual(q.require(self.d)['decision'],'PASS')
 def test_low_score_never_passes(self):
  row=good();row['meaning']=3
  q.write_report(self.d,[row],True,q.binding(self.d))
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_technical_failure_never_passes(self):
  q.write_report(self.d,[good()],False,q.binding(self.d))
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_missing_duplicate_and_unknown_scenes(self):
  for rows in ([],[good(),good()],[good('E99')]):self.assertTrue(q.validate_rows(rows,['E01']))
 def test_substantive_issue_rejects_high_scores(self):
  row=good();row['issues']=['Code replaced by three labels'];self.assertTrue(q.validate_rows([row],['E01']))
 def test_changed_asset_invalidates_even_same_size(self):
  self.approve();(self.d/'broll/assets/code.svg').write_text('other')
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_changed_plan_or_timing_invalidates(self):
  self.approve();(self.d/'broll/timing-resolved.json').write_text('{"changed":true}')
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_changed_evidence_invalidates(self):
  self.approve();(self.d/'review/scene-quality/E01.jpg').write_text('different')
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_report_cannot_be_saved_after_concurrent_edit(self):
  before=q.binding(self.d);(self.d/'broll/index.html').write_text('edit')
  with self.assertRaises(RuntimeError):q.write_report(self.d,[good()],True,before)
 def test_delivery_bound_to_video(self):
  self.approve();(self.d/'final').mkdir();v=self.d/'final/candidate.mp4';v.write_bytes(b'video')
  q.stamp_render(self.d,v,self.d/'broll/index.html');q.require_delivery(self.d,v)
  v.write_bytes(b'new video')
  with self.assertRaises(RuntimeError):q.require_delivery(self.d,v)
 def test_stale_asked_marker_has_no_effect(self):
  p=self.d/'review/compare/E01.asked';p.parent.mkdir();p.write_text('1')
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_missing_scene_evidence_blocks(self):
  p=self.d/'script/lite-plan.json';p.write_text(json.dumps({'scenes':[{'id':'E01','mode':'V'},{'id':'E02','mode':'V'}]}))
  q.write_report(self.d,[good(),good('E02')],True,q.binding(self.d))
  with self.assertRaises(RuntimeError):q.require(self.d)
 def runner(self,repair_works=False,technical_error=False):
  d=self.d
  class Fake:
   slug='test';repairs=0
   def __init__(self):self.d=d
   def measure(self,*args):return {'ok':not technical_error,'error':'capture failed' if technical_error else None,
                                  'binding':q.binding(d),'scenes':{'E01':{}}}
   def scene_sheets(self,*args):return []
   def log(self,*args,**kwargs):pass
   def agent(self,tag,*args,**kwargs):
    if tag.startswith('visual-repair'):
     self.repairs+=1
     if repair_works:(d/'broll/index.html').write_text('better actual scene')
     return 'done'
    row=good()
    if not (repair_works and self.repairs):row.update(decision='REVISE',meaning=2,issues=['Empty magnifier'])
    return json.dumps({'scenes':[row]})
  return Fake()
 def test_retries_do_not_convert_failure_to_pass(self):
  r=self.runner()
  with self.assertRaises(RuntimeError):q.review(r)
  self.assertEqual(r.repairs,2)
  with self.assertRaises(RuntimeError):q.require(self.d)
 def test_repair_requires_fresh_pass_for_modified_source(self):
  r=self.runner(repair_works=True);q.review(r)
  self.assertEqual(r.repairs,1);q.require(self.d)
 def test_capture_failure_blocks_even_after_semantic_pass(self):
  r=self.runner(repair_works=True,technical_error=True)
  with self.assertRaises(RuntimeError):q.review(r)
 def test_stale_capture_never_reaches_judge(self):
  r=self.runner();r.measure=lambda *args:{'ok':True,'binding':'old','scenes':{'E01':{}}}
  r.agent=lambda *args,**kw:self.fail('Stale pictures sent to model')
  with self.assertRaises(RuntimeError):q.review(r)
 def test_incomplete_capture_never_reaches_judge(self):
  r=self.runner();r.measure=lambda *args:{'ok':True,'binding':q.binding(self.d),'scenes':{}}
  r.agent=lambda *args,**kw:self.fail('Incomplete pictures sent to model')
  with self.assertRaises(RuntimeError):q.review(r)

class CacheTests(unittest.TestCase):
 setUp=QualityTests.setUp
 tearDown=QualityTests.tearDown
 approve=QualityTests.approve
 runner=QualityTests.runner
 def test_key_changes_with_prompt_or_pixels_or_reference(self):
  images=[self.d/'review/scene-quality/E01.jpg',self.d/'review/donor/E01-1.jpg']
  key=q.cache_key(self.d,'prompt',images)
  self.assertNotEqual(key,q.cache_key(self.d,'changed task',images))
  images[1].write_text('changed reference')
  self.assertNotEqual(key,q.cache_key(self.d,'prompt',images))
  second=q.cache_key(self.d,'prompt',images);images[0].write_text('changed screenshot')
  self.assertNotEqual(second,q.cache_key(self.d,'prompt',images))
 def test_cache_never_accepts_revise(self):
  row=good();row['decision']='REVISE';row['meaning']=3
  q.save_cached(self.d,'key',[row]);self.assertIsNone(q.cached(self.d,'key',['E01']))
 def test_cache_requires_exact_coverage(self):
  q.save_cached(self.d,'key',[good()]);self.assertIsNone(q.cached(self.d,'key',['E01','E02']))
 def test_source_bound_prior_review_can_seed_identical_inputs(self):
  self.approve();r=self.runner();measured=r.measure()
  q.seed_cache(r,measured,q.binding(self.d))
  _,_,prompt,images=next(q.review_batches(r,measured))
  self.assertEqual(q.cached(self.d,q.cache_key(self.d,prompt,images),['E01']),[good()])
 def test_stale_prior_review_cannot_seed_cache(self):
  self.approve();(self.d/'broll/index.html').write_text('changed')
  r=self.runner();q.seed_cache(r,r.measure(),q.binding(self.d))
  self.assertFalse((self.d/'review/visual-cache').exists())

 def test_changed_picture_invalidates_its_batch_only(self):
  ids=['E01','E02','E03','E04']
  (self.d/'script/lite-plan.json').write_text(json.dumps({'scenes':[{'id':sid,'mode':'V'} for sid in ids]}))
  (self.d/'broll/timing-resolved.json').write_text(json.dumps({'scenes':{sid:{'start':0,'end':1} for sid in ids}}))
  for sid in ids:(self.d/'review/scene-quality'/f'{sid}.jpg').write_text(sid)
  q.write_report(self.d,[good(sid) for sid in ids],True,q.binding(self.d))
  (self.d/'review/scene-quality/E04.jpg').write_text('fresh different frame')
  r=self.runner();measured={'ok':True,'binding':q.binding(self.d),'scenes':{sid:{} for sid in ids}}
  q.seed_cache(r,measured,q.binding(self.d))
  self.assertEqual(len(list((self.d/'review/visual-cache').glob('*.json'))),1)

if __name__=='__main__':unittest.main()
