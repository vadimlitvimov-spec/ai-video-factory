"""Paid-request guard checks. No network calls or generations."""
import unittest,sys,json,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from stage5_heygen_request import prepare

class RequestGuardTests(unittest.TestCase):
    def setUp(self):
        self.config=json.loads((ROOT/'infra/media-prototype.json').read_text(encoding='utf-8'))
        self.intent=json.loads((ROOT/'artifacts/stage-5/revision-2/evidence/heygen-intent.json').read_text(encoding='utf-8'))
    def request(self,config=None,sha=None,asset=None):
        i=self.intent
        return prepare(config or self.config,ROOT/'artifacts/stage-5/revision-2/assets/narration.mp3',sha or i['audio_sha256'],asset if asset is not None else i['audio_asset_id'],i['callback_id'],i['title'])
    def test_exact_completed_request(self):
        r=self.request();self.assertEqual(r['engine'],{'type':'avatar_iii'});self.assertEqual(r['avatarId'],self.intent['avatar_id']);self.assertNotIn('text',r)
    def test_reject_other_engine(self):
        for engine in ['avatar_iv','avatar_v','auto','']:
            c=copy.deepcopy(self.config);c['heygen']['engine']=engine
            with self.subTest(engine=engine),self.assertRaises(ValueError):self.request(c)
    def test_reject_fallback(self):
        self.config['heygen']['automatic_engine_fallback']=True
        with self.assertRaises(ValueError):self.request()
    def test_reject_other_presenter(self):
        self.config['heygen']['avatar_id']='third-in-list'
        with self.assertRaises(ValueError):self.request()
    def test_reject_other_billing_route(self):
        self.config['heygen']['route']='api_wallet'
        with self.assertRaises(ValueError):self.request()
    def test_reject_text_to_speech_substitution(self):
        self.config['heygen']['external_audio_required']=False
        with self.assertRaises(ValueError):self.request()
    def test_reject_changed_audio(self):
        with self.assertRaises(ValueError):self.request(sha='0'*64)
    def test_reject_missing_uploaded_asset(self):
        with self.assertRaises(ValueError):self.request(asset='')
    def test_reject_slowed_or_sped_generation(self):
        for speed in [.9,1.1]:
            self.config['voice']['source_settings']['speed']=speed
            with self.subTest(speed=speed),self.assertRaises(ValueError):self.request()
    def test_reject_post_tempo(self):
        for speed in [.8,1.2]:
            self.config['voice']['prototype_post_tempo']=speed
            with self.subTest(speed=speed),self.assertRaises(ValueError):self.request()

if __name__=='__main__':unittest.main()
