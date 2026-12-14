"""Paid-request guard checks. No network calls or generations."""
import unittest,sys,copy,hashlib,tempfile,wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from stage5_heygen_request import prepare

class RequestGuardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.audio = Path(folder.name) / 'tone.wav'
        with wave.open(str(self.audio), 'wb') as sound:
            sound.setparams((1, 2, 8000, 0, 'NONE', 'uncompressed'))
            sound.writeframes((b'\x00\x10' * 10 + b'\x00\xf0' * 10) * 40)
        self.intent = {'avatar_id': 'example-presenter', 'audio_asset_id': 'example-upload',
                       'audio_sha256': hashlib.sha256(self.audio.read_bytes()).hexdigest(),
                       'callback_id': 'example-job', 'title': 'Audio fixture'}
        self.config = {
            'approved_intent': self.intent.copy(),
            'heygen': {'engine': 'avatar_iii', 'automatic_engine_fallback': False,
                       'avatar_id': self.intent['avatar_id'], 'route': 'mcp', 'external_audio_required': True},
            'voice': {'source_settings': {'speed': 1}, 'prototype_post_tempo': 1},
        }
    def request(self,config=None,sha=None,asset=None):
        i=self.intent
        return prepare(config or self.config,self.audio,sha or i['audio_sha256'],asset if asset is not None else i['audio_asset_id'],i['callback_id'],i['title'])
    def test_reject_modified_file(self):
        self.audio.write_bytes(self.audio.read_bytes() + b'changed')
        with self.assertRaises(ValueError): self.request()
    def test_reject_swapped_upload(self):
        with self.assertRaises(ValueError): self.request(asset='different-asset')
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
