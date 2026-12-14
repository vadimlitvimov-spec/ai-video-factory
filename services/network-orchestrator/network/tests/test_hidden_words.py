"""Key words hidden in the reel (owner 2026-11-19): a real ffmpeg on a tiny local clip, no network."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from network import common, hidden_words
from network.tests import util


@unittest.skipUnless(Path('/usr/bin/ffmpeg').is_file() and Path(hidden_words.FONT).is_file(), 'ffmpeg and font')
class HiddenWords(util.NetTest):
    def setUp(self):
        super().setUp()
        self.media = common.RELEASES / '20261013-miss-video' / 'media'
        self.media.mkdir(parents=True)
        self.video = self.media / 'video.mp4'
        subprocess.run(['/usr/bin/ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        'color=c=white:s=1080x1920:r=30:d=1', '-f', 'lavfi', '-i',
                        'anullsrc=channel_layout=stereo:sample_rate=48000', '-t', '1', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(self.video)], check=True)
        self.prepared = {'instagram:reels': {'video': str(self.video), 'cover': 'cover.jpg', 'caption': 'x'},
                         'youtube:shorts': {'video': str(self.video), 'title': 't',
                                            'tags': ['Open Generative AI', 'Kling', 'ИИ', 'нейросети для видео']}}

    def test_reel_gets_its_own_copy_and_youtube_keeps_the_clean_file(self):
        result = hidden_words.apply({'id': '20261013-miss-video'}, self.prepared)
        reel = result['instagram:reels']
        self.assertEqual(Path(reel['video']).name, 'video-ig.mp4')
        self.assertTrue(Path(reel['video']).stat().st_size > 0)
        self.assertEqual(result['youtube:shorts']['video'], str(self.video))
        self.assertEqual(reel['hidden_words'][:3], ['Open Generative AI', 'Kling', 'ИИ'])
        self.assertEqual(len(reel['hidden_words']), 10)
        self.assertEqual(sum(w.casefold() == 'ии' for w in reel['hidden_words']), 1)
        self.assertEqual(self.prepared['instagram:reels']['video'], str(self.video))  # input untouched
        mtime = Path(reel['video']).stat().st_mtime_ns
        again = hidden_words.apply({'id': '20261013-miss-video'}, self.prepared)
        self.assertEqual(Path(again['instagram:reels']['video']).stat().st_mtime_ns, mtime)  # cached

    def test_switch_off_missing_file_and_broken_ffmpeg_keep_the_item(self):
        common.write_json(common.CONFIG_FILE, {'hidden_words': False})
        self.assertIs(hidden_words.apply({}, self.prepared), self.prepared)
        common.write_json(common.CONFIG_FILE, {})
        missing = {'instagram:reels': {'video': str(self.media / 'none.mp4'), 'caption': 'x'}}
        self.assertIs(hidden_words.apply({}, missing), missing)
        with mock.patch.object(hidden_words, '_build', side_effect=subprocess.CalledProcessError(1, 'ffmpeg')):
            self.assertIs(hidden_words.apply({}, self.prepared), self.prepared)
        self.assertFalse((self.media / 'video-ig.mp4').exists())

    def test_switch_off_sends_an_already_prepared_reel_from_the_clean_file(self):
        reel = hidden_words.apply({}, self.prepared)['instagram:reels']
        self.assertEqual(hidden_words.current(reel), reel)
        common.write_json(common.CONFIG_FILE, {'hidden_words': {'enabled': False}})
        clean = hidden_words.current(reel)
        self.assertEqual(clean['video'], str(self.video))
        self.assertNotIn('hidden_words', clean)
        self.assertEqual(clean['caption'], 'x')

    def test_words_are_cleaned_deduplicated_and_limited(self):
        chosen = hidden_words.words({'youtube:shorts': {'tags': ['a"b:c', 'Claude', 'claude', 'x' * 40]}}, 4)
        self.assertEqual(chosen, ['abc', 'Claude', 'нейросети', 'ИИ'])
