"""Real FFmpeg regression: labelled samples retain source presentation timestamps."""
import re,subprocess,tempfile,unittest
from pathlib import Path
from factory.handlers import contact_filter, contact_command
from factory.media_pipeline import source_sample_indices,crop_sample_indices
from factory.production_contracts import CropPlan, MediaReview
from factory.contracts import SCHEMAS

class ContactTimestampTests(unittest.TestCase):
    def test_crop_sampling_keeps_endpoints_without_duplicate_one_frame_seeks(self):
        self.assertEqual(crop_sample_indices(1),[0])
        self.assertEqual(crop_sample_indices(2),[0,1])
        self.assertEqual(crop_sample_indices(10),[0,1,5,9])
        self.assertEqual(crop_sample_indices(95),[0,9,47,85,94])
        with self.assertRaises(ValueError):crop_sample_indices(0)
    def test_role_output_schemas_require_all_declared_properties(self):
        def check(node):
            if not isinstance(node,dict):return
            if node.get('type')=='object':
                self.assertEqual(set(node.get('required',[])),set(node.get('properties',{})))
                self.assertIs(node.get('additionalProperties'),False)
            for child in node.values():
                if isinstance(child,dict):check(child)
                elif isinstance(child,list):
                    for item in child:check(item)
        for model in list(SCHEMAS.values())+[CropPlan,MediaReview]:
            schema=model.model_json_schema();check(schema)
            for node in schema.get('$defs',{}).values():check(node)
    def test_short_shots_include_exact_first_and_last_original_frames(self):
        times=[n/30 for n in range(600)]
        shots=[{'mode':'S','source_start':6.233333,'source_end':6.266667},
               {'mode':'A','source_start':8.966667,'source_end':9.933333},
               {'mode':'V','source_start':13.366667,'source_end':14.9}]
        selected=source_sample_indices(shots,times)
        self.assertEqual([s['source_frame'] for s in selected],[187,401,423,446])
        self.assertEqual([s['shot_index'] for s in selected],[0,2,2,2])
        fractional=source_sample_indices([{'mode':'V','source_start':1,'source_end':1.1}],
                                         [n*1001/30000 for n in range(100)])
        self.assertEqual([s['source_frame'] for s in fractional],[30,31,32])
    def test_last_partial_sheet_is_emitted_without_cfr_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            # 20 selected samples require exactly two sheets, with a partial tail.
            cmd=contact_command('testsrc2=size=108x192:rate=30:duration=19.2',
                                Path(directory)/'sheet-%02d.jpg',1)
            cmd[cmd.index('-i'):cmd.index('-i')]=['-f','lavfi']
            p=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
            self.assertEqual(p.returncode,0,p.stderr[-2500:])
            sheets=sorted(Path(directory).glob('sheet-*.jpg'))
            self.assertEqual(len(sheets),2)
            # Four occupied tiles in the last sheet have substantially less data
            # than sixteen occupied tiles; repeated full sheets fail this check.
            self.assertLess(sheets[1].stat().st_size,sheets[0].stat().st_size*.65)

    def test_samples_start_at_zero_and_keep_fractional_original_pts(self):
        for rate in ('30','30000/1001'):
            with self.subTest(rate=rate),tempfile.TemporaryDirectory() as directory:
                vf=contact_filter(1).replace(',scale=',',showinfo,scale=',1)
                p=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-f','lavfi','-i',
                    f'testsrc2=size=108x192:rate={rate}:duration=3.2','-vf',vf,'-frames:v','1',
                    '-y',str(Path(directory)/'sheet.jpg')],capture_output=True,text=True,timeout=30)
                self.assertEqual(p.returncode,0,p.stderr[-2500:])
                times=[float(x) for x in re.findall(r'pts_time:([0-9.]+)',p.stderr)]
                self.assertGreaterEqual(len(times),4)
                self.assertEqual(times[0],0)
                if rate=='30':self.assertEqual(times[:4],[0,1,2,3])
                else:
                    self.assertAlmostEqual(times[1],1.001,places=3)
                    self.assertAlmostEqual(times[2],2.002,places=3)

if __name__=='__main__':unittest.main()
